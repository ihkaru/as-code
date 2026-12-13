#!/usr/bin/env python3
"""Agent-ready CLI for doc-as-code: scalable SQLite FTS5/bitemporal index, processes, rules, gaps, visualize, review, validate."""

import argparse
import hashlib
import json
import re
import sqlite3
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DOCS_DIR = ROOT / "docs"
TABLES_DIR = ROOT / "tables"
RULES_DIR = ROOT / "rules"
PROCESSES_DIR = ROOT / "processes"
INDEX_DB = ROOT / ".ascode" / "index.db"


def parse_frontmatter(md_path: Path) -> tuple[dict, str]:
    text = md_path.read_text(encoding="utf-8")
    if not text.startswith("---\n"):
        return {}, text
    end = text.find("\n---\n", 4)
    if end == -1:
        return {}, text
    fm_block = text[4:end]
    body = text[end + 5 :]
    meta: dict = {}
    current_list_key = None
    for line in fm_block.splitlines():
        if line.startswith("  - ") and current_list_key:
            meta[current_list_key].append(line[4:].strip().strip('"'))
            continue
        current_list_key = None
        if ":" in line:
            k, v = line.split(":", 1)
            k = k.strip()
            v = v.strip()
            if v == "[]":
                meta[k] = []
            elif v == "":
                meta[k] = []
                current_list_key = k
            else:
                meta[k] = v.strip('"')
    return meta, body


def load_all_docs() -> dict[str, dict]:
    docs = {}
    if not DOCS_DIR.exists():
        return docs
    for p in sorted(DOCS_DIR.rglob("*.md")):
        meta, body = parse_frontmatter(p)
        doc_id = meta.get("id", p.stem)
        anchors = re.findall(r'<a id="([^"]+)"></a>', body)
        docs[doc_id] = {
            "id": doc_id,
            "path": str(p.relative_to(ROOT)),
            "meta": meta,
            "anchors": anchors,
            "body": body,
        }
    return docs


def load_processes() -> list[dict]:
    if not PROCESSES_DIR.exists():
        return []
    return [json.loads(p.read_text(encoding="utf-8")) for p in sorted(PROCESSES_DIR.glob("*.json"))]


def load_rules() -> dict[str, dict]:
    if not RULES_DIR.exists():
        return {}
    out = {}
    for p in sorted(RULES_DIR.glob("*.json")):
        data = json.loads(p.read_text(encoding="utf-8"))
        out[data.get("rule_id", p.stem)] = data
    return out


def extract_anchor_slice(body: str, anchor: str | None) -> tuple[str, int | None]:
    if not anchor:
        pages = re.findall(r"<!-- page: (\d+) -->", body)
        return " ".join(body.strip().split())[:260], (int(pages[0]) if pages else None)
    pattern = re.compile(rf'<a id="{re.escape(anchor)}"></a>(.*?)(?=\n##|\n###|\Z)', re.S)
    m = pattern.search(body)
    if not m:
        return "", None
    excerpt = " ".join(m.group(1).strip().split())[:260]
    before = body[: m.start()]
    pages = re.findall(r"<!-- page: (\d+) -->", before)
    page_num = int(pages[-1]) if pages else None
    return excerpt, page_num


def resolve_ref(ref: str, docs: dict[str, dict]) -> tuple[bool, dict | None]:
    if "#" in ref:
        path_part, anchor = ref.split("#", 1)
    else:
        path_part, anchor = ref, None
    target = (ROOT / path_part).resolve()
    if not target.is_relative_to(ROOT.resolve()) or not target.exists():
        return False, None
    for doc in docs.values():
        if doc["path"] == path_part:
            if anchor and anchor not in doc["anchors"]:
                return False, None
            excerpt, page_num = extract_anchor_slice(doc["body"], anchor)
            cit = {"source_ref": ref, "doc_id": doc["id"], "excerpt": excerpt}
            if page_num is not None:
                cit["page"] = page_num
            return True, cit
    return True, {"source_ref": ref, "excerpt": ""}


def emit(payload: dict, as_json: bool, code: int = 0) -> int:
    print(json.dumps(payload, indent=2, ensure_ascii=False))
    return code


def sync_sqlite_index(docs: dict[str, dict]) -> dict:
    """Incrementally update SQLite WAL + FTS5 + bitemporal graph index using SHA-256 hashes."""
    INDEX_DB.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(INDEX_DB)
    cur = conn.cursor()
    cur.executescript(
        """
        PRAGMA journal_mode = WAL;
        PRAGMA synchronous = NORMAL;
        CREATE TABLE IF NOT EXISTS doc_nodes (
            node_id TEXT PRIMARY KEY,
            doc_id TEXT NOT NULL,
            doc_path TEXT NOT NULL,
            anchor TEXT,
            title TEXT,
            scope TEXT,
            status TEXT,
            page_num INTEGER,
            valid_from TEXT NOT NULL,
            valid_to TEXT,
            content TEXT NOT NULL,
            content_hash TEXT NOT NULL
        );
        CREATE INDEX IF NOT EXISTS idx_doc_nodes_temporal ON doc_nodes(doc_id, valid_from, valid_to);
        CREATE TABLE IF NOT EXISTS doc_edges (
            source_id TEXT NOT NULL,
            target_id TEXT NOT NULL,
            relation_type TEXT NOT NULL,
            effective_from TEXT NOT NULL,
            PRIMARY KEY (source_id, target_id, relation_type, effective_from)
        );
        CREATE VIRTUAL TABLE IF NOT EXISTS doc_fts USING fts5(node_id UNINDEXED, doc_id, anchor, content);
        """
    )

    superseded_by: dict[str, str] = {}
    for d in docs.values():
        eff = d["meta"].get("effective_date", "1970-01-01")
        for sup in d["meta"].get("supersedes", []):
            if sup not in superseded_by or eff < superseded_by[sup]:
                superseded_by[sup] = eff

    stats = {"inserted": 0, "updated": 0, "unchanged": 0, "edges": 0}
    active_nodes: set[str] = set()

    for doc in docs.values():
        doc_id = doc["id"]
        eff_date = doc["meta"].get("effective_date", "1970-01-01")
        valid_to = superseded_by.get(doc_id)
        scope = doc["meta"].get("scope", doc["meta"].get("jurisdiction", "default"))
        status = doc["meta"].get("status", "active")
        title = doc["meta"].get("title", doc_id)

        targets: list[str | None] = list(doc["anchors"]) if doc["anchors"] else [None]
        for anc in targets:
            node_id = f"{doc_id}#{anc}" if anc else doc_id
            active_nodes.add(node_id)
            excerpt, page_num = extract_anchor_slice(doc["body"], anc)
            raw_key = f"{doc['path']}|{title}|{scope}|{status}|{eff_date}|{valid_to}|{page_num}|{excerpt}"
            h = hashlib.sha256(raw_key.encode("utf-8")).hexdigest()

            cur.execute("SELECT content_hash FROM doc_nodes WHERE node_id = ?", (node_id,))
            row = cur.fetchone()
            if row and row[0] == h:
                stats["unchanged"] += 1
                continue

            cur.execute(
                """
                INSERT INTO doc_nodes (node_id, doc_id, doc_path, anchor, title, scope, status, page_num, valid_from, valid_to, content, content_hash)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(node_id) DO UPDATE SET
                    doc_path=excluded.doc_path, anchor=excluded.anchor, title=excluded.title,
                    scope=excluded.scope, status=excluded.status, page_num=excluded.page_num,
                    valid_from=excluded.valid_from, valid_to=excluded.valid_to,
                    content=excluded.content, content_hash=excluded.content_hash
                """,
                (node_id, doc_id, doc["path"], anc or "", title, scope, status, page_num, eff_date, valid_to, excerpt, h),
            )
            cur.execute("DELETE FROM doc_fts WHERE node_id = ?", (node_id,))
            cur.execute("INSERT INTO doc_fts (node_id, doc_id, anchor, content) VALUES (?, ?, ?, ?)", (node_id, doc_id, anc or "", f"{title} {excerpt}"))
            stats["updated" if row else "inserted"] += 1

        for sup in doc["meta"].get("supersedes", []):
            cur.execute(
                "INSERT OR IGNORE INTO doc_edges (source_id, target_id, relation_type, effective_from) VALUES (?, ?, 'SUPERSEDES', ?)",
                (doc_id, sup, eff_date),
            )
            stats["edges"] += 1
        for par in doc["meta"].get("parent_refs", []):
            cur.execute(
                "INSERT OR IGNORE INTO doc_edges (source_id, target_id, relation_type, effective_from) VALUES (?, ?, 'DERIVES_FROM', ?)",
                (doc_id, par, eff_date),
            )
            stats["edges"] += 1

    # Remove stale nodes no longer in docs/
    cur.execute("SELECT node_id FROM doc_nodes")
    for (nid,) in cur.fetchall():
        if nid not in active_nodes:
            cur.execute("DELETE FROM doc_nodes WHERE node_id = ?", (nid,))
            cur.execute("DELETE FROM doc_fts WHERE node_id = ?", (nid,))

    conn.commit()
    conn.close()
    stats["total_nodes"] = len(active_nodes)
    return stats


def cmd_index(args: argparse.Namespace) -> int:
    docs = load_all_docs()
    stats = sync_sqlite_index(docs)
    return emit({"ok": True, "command": "index", "data": {"db_path": str(INDEX_DB.relative_to(ROOT)), **stats}, "citations": []}, args.json)


def cmd_search(args: argparse.Namespace) -> int:
    docs = load_all_docs()
    sync_sqlite_index(docs)
    conn = sqlite3.connect(INDEX_DB)
    cur = conn.cursor()
    as_of = args.as_of or "9999-12-31"
    try:
        cur.execute(
            """
            SELECT n.node_id, n.doc_id, n.doc_path, n.anchor, n.page_num, n.valid_from, n.valid_to, n.content
            FROM doc_fts f
            JOIN doc_nodes n ON f.node_id = n.node_id
            WHERE doc_fts MATCH ?
              AND ? BETWEEN n.valid_from AND COALESCE(n.valid_to, '9999-12-31')
            LIMIT ?
            """,
            (args.query, as_of, args.limit),
        )
        rows = cur.fetchall()
    except sqlite3.OperationalError as exc:
        conn.close()
        return emit({"ok": False, "error": {"code": "INVALID_QUERY", "message": str(exc)}}, args.json, code=2)
    conn.close()

    hits = []
    cits = []
    for nid, did, dpath, anc, pnum, vfrom, vto, content in rows:
        ref = f"{dpath}#{anc}" if anc else dpath
        hits.append({"node_id": nid, "doc_id": did, "source_ref": ref, "page": pnum, "valid_from": vfrom, "valid_to": vto, "excerpt": content})
        cits.append({"source_ref": ref, "doc_id": did, "excerpt": content, **({"page": pnum} if pnum else {})})
    return emit({"ok": True, "command": "search", "data": {"query": args.query, "as_of": args.as_of, "count": len(hits), "hits": hits}, "citations": cits}, args.json)


def cmd_gaps(args: argparse.Namespace) -> int:
    docs = load_all_docs()
    rules = load_rules()
    processes = load_processes()

    missing_docs: list[dict] = []
    seen: set[tuple[str, str, str]] = set()
    for doc in docs.values():
        for rel_type in ("parent_refs", "supersedes"):
            for target_id in doc["meta"].get(rel_type, []):
                if target_id not in docs and (doc["id"], rel_type, target_id) not in seen:
                    seen.add((doc["id"], rel_type, target_id))
                    missing_docs.append({
                        "referenced_by": doc["id"],
                        "relation": rel_type,
                        "missing_doc_id": target_id,
                        "discovery_hint": f"Search authoritative portal for '{target_id}' and ingest into corpus/raw/ after human verification.",
                    })

    missing_rules: list[dict] = []
    for proc in processes:
        for st in proc.get("states", []):
            gref = st.get("gate_rule_ref")
            if gref and gref not in rules:
                missing_rules.append({"process_id": proc["process_id"], "state_id": st["state_id"], "missing_rule_id": gref})

    return emit(
        {
            "ok": True,
            "command": "gaps",
            "data": {
                "missing_external_docs_count": len(missing_docs),
                "missing_external_docs": missing_docs,
                "missing_rules_count": len(missing_rules),
                "missing_rules": missing_rules,
            },
            "citations": [],
        },
        args.json,
    )


def cmd_inspect(args: argparse.Namespace) -> int:
    docs = load_all_docs()
    tables = [json.loads(p.read_text(encoding="utf-8")) for p in sorted(TABLES_DIR.glob("*/datapackage.json"))] if TABLES_DIR.exists() else []
    rules = load_rules()
    processes = load_processes()
    data = {
        "docs": [
            {
                "id": d["id"],
                "path": d["path"],
                "type": d["meta"].get("type"),
                "status": d["meta"].get("status"),
                "effective_date": d["meta"].get("effective_date"),
                "anchor_count": len(d["anchors"]),
            }
            for d in docs.values()
        ],
        "tables": [{"name": t["name"], "sheets": [r["source_sheet"] for r in t["resources"]]} for t in tables],
        "processes": [{"process_id": p["process_id"], "title": p.get("title"), "states": len(p.get("states", []))} for p in processes],
        "rules": [{"rule_id": rid, "title": r.get("title")} for rid, r in rules.items()],
    }
    return emit({"ok": True, "command": "inspect", "data": data, "citations": []}, args.json)


def cmd_get(args: argparse.Namespace) -> int:
    docs = load_all_docs()
    ref = args.ref
    doc_or_path, anchor = ref.split("#", 1) if "#" in ref else (ref, None)

    doc = docs.get(doc_or_path) or next((d for d in docs.values() if d["path"] == doc_or_path), None)
    if not doc:
        return emit({"ok": False, "error": {"code": "NOT_FOUND", "message": f"Document not found: {doc_or_path}"}}, args.json, code=3)
    if anchor and anchor not in doc["anchors"]:
        return emit({"ok": False, "error": {"code": "ANCHOR_NOT_FOUND", "message": f"Anchor '{anchor}' not in {doc['id']}"}}, args.json, code=3)

    full_ref = f"{doc['path']}#{anchor}" if anchor else doc["path"]
    _, cit = resolve_ref(full_ref, docs)
    return emit(
        {"ok": True, "command": "get", "data": {"id": doc["id"], "meta": doc["meta"], "anchor": anchor, "anchors_available": doc["anchors"][:20]}, "citations": [cit] if cit else []},
        args.json,
    )


def cmd_trace(args: argparse.Namespace) -> int:
    docs = load_all_docs()
    doc = docs.get(args.doc_id)
    if not doc:
        return emit({"ok": False, "error": {"code": "NOT_FOUND", "message": f"Unknown doc_id: {args.doc_id}"}}, args.json, code=3)
    children = [d["id"] for d in docs.values() if args.doc_id in d["meta"].get("parent_refs", []) or args.doc_id in d["meta"].get("supersedes", [])]
    return emit(
        {
            "ok": True,
            "command": "trace",
            "data": {
                "id": doc["id"],
                "title": doc["meta"].get("title"),
                "status": doc["meta"].get("status"),
                "effective_date": doc["meta"].get("effective_date"),
                "supersedes": doc["meta"].get("supersedes", []),
                "parent_refs": doc["meta"].get("parent_refs", []),
                "referenced_by": children,
            },
            "citations": [{"source_ref": doc["path"], "excerpt": doc["meta"].get("title", "")}],
        },
        args.json,
    )


def read_input_json(arg_val: str | None, default_payload: dict) -> dict:
    if not arg_val:
        return default_payload
    raw = sys.stdin.read() if arg_val == "-" else arg_val
    return json.loads(raw)


def eval_decision_rule(rule_id: str, payload: dict, docs: dict[str, dict]) -> tuple[dict, list[dict]]:
    rule_path = RULES_DIR / f"{rule_id}.json"
    if not rule_path.exists():
        raise KeyError(f"Unknown rule: {rule_id}")
    rule = json.loads(rule_path.read_text(encoding="utf-8"))
    for row in rule.get("rows", []):
        cond = row.get("when", {})
        matched = True
        for key, target_val in cond.items():
            if key.endswith("_gte"):
                if float(payload.get(key[:-4], 0)) < float(target_val):
                    matched = False
                    break
            elif payload.get(key) != target_val:
                matched = False
                break
        if matched:
            _, cit = resolve_ref(row["source_ref"], docs)
            return row["then"], [cit] if cit else []
    return {}, []


def cmd_eval(args: argparse.Namespace) -> int:
    docs = load_all_docs()
    try:
        payload = read_input_json(args.input, {"quality_score": 90})
    except json.JSONDecodeError as exc:
        return emit({"ok": False, "error": {"code": "INVALID_JSON", "message": str(exc)}}, args.json, code=2)

    try:
        res, cits = eval_decision_rule(args.rule, payload, docs)
    except KeyError as exc:
        return emit({"ok": False, "error": {"code": "UNKNOWN_RULE", "message": str(exc)}}, args.json, code=2)

    return emit({"ok": True, "command": "eval", "data": {**payload, **res}, "citations": cits}, args.json)


def load_policy_roadmaps() -> list[dict]:
    return [r for r in load_rules().values() if "policies" in r]


def _match_condition(cond: dict, state: dict) -> bool:
    for key, expected in cond.items():
        if key == "as_of_date_gte":
            if state.get("as_of_date", "") < expected:
                return False
        elif key == "gap_indicator":
            if expected not in state.get("gap_indicators", []):
                return False
        elif state.get(key) != expected:
            return False
    return True


def cmd_predict(args: argparse.Namespace) -> int:
    docs = load_all_docs()
    default_state = {
        "scope": "repo-self",
        "as_of_date": args.as_of or "2026-12-13",
        "has_flagged_ocr_pages": True,
        "has_broken_source_refs": False,
        "review_briefing_stale": True,
    }
    try:
        state = read_input_json(args.input, default_state)
    except json.JSONDecodeError as exc:
        return emit({"ok": False, "error": {"code": "INVALID_JSON", "message": str(exc)}}, args.json, code=2)

    if args.as_of:
        state["as_of_date"] = args.as_of
    as_of = state.get("as_of_date", "9999-12-31")

    predictions = []
    citations = []
    seen_refs: set[str] = set()

    for roadmap in load_policy_roadmaps():
        if roadmap.get("effective_date", "1970-01-01") > as_of:
            continue
        for pol in sorted(roadmap["policies"], key=lambda x: x["priority"]):
            if _match_condition(pol["when"], state):
                predictions.append({
                    "policy_id": pol["policy_id"],
                    "priority": pol["priority"],
                    "category": pol["category"],
                    **pol["prediction"],
                    "source_refs": pol["source_refs"],
                })
                for ref in pol["source_refs"]:
                    if ref not in seen_refs:
                        ok, cit = resolve_ref(ref, docs)
                        if ok and cit:
                            citations.append(cit)
                            seen_refs.add(ref)

    process_status = []
    for proc in load_processes():
        if proc.get("effective_date", "1970-01-01") > as_of:
            continue
        blocked_stages = []
        current_stage = None
        for st in sorted(proc.get("states", []), key=lambda s: s["order"]):
            blk = st.get("blocking_condition")
            if blk and _match_condition(blk, state):
                blocked_stages.append({
                    "state_id": st["state_id"],
                    "title": st["title"],
                    "owner": st.get("owner"),
                    "sla_hours": st.get("sla_hours"),
                    "remediation_policy_id": st.get("remediation_policy_id"),
                })
                if current_stage is None:
                    current_stage = st["state_id"]
        if current_stage is None and proc.get("states"):
            current_stage = proc["states"][-1]["state_id"]
        process_status.append({
            "process_id": proc["process_id"],
            "current_stage": current_stage,
            "blocked_count": len(blocked_stages),
            "blocked_stages": blocked_stages,
        })

    return emit(
        {
            "ok": True,
            "command": "predict",
            "data": {
                "scope": state.get("scope", state.get("jurisdiction", "default")),
                "as_of_date": as_of,
                "process_workflows": process_status,
                "next_policy_actions": predictions,
            },
            "citations": citations,
        },
        args.json,
    )


def cmd_validate(args: argparse.Namespace) -> int:
    docs = load_all_docs()
    rules = load_rules()
    processes = load_processes()
    required_fm = {"id", "type", "title", "effective_date", "status", "source_file", "source_sha256"}
    errors = []

    for doc in docs.values():
        missing = sorted(required_fm - set(doc["meta"].keys()))
        if missing:
            errors.append({"file": doc["path"], "code": "MISSING_FRONTMATTER", "missing": missing})
        src_file = doc["meta"].get("source_file")
        if src_file and not (ROOT / src_file).exists():
            errors.append({"file": doc["path"], "code": "MISSING_SOURCE_FILE", "source_file": src_file})

    checked_refs = 0
    for rid, rule in rules.items():
        refs = ([rule["source_ref"]] if "source_ref" in rule else [])
        for row in rule.get("rows", []):
            if "source_ref" in row:
                refs.append(row["source_ref"])
        for pol in rule.get("policies", []):
            refs.extend(pol.get("source_refs", []))
        for ref in refs:
            checked_refs += 1
            ok, _ = resolve_ref(ref, docs)
            if not ok:
                errors.append({"file": f"rules/{rid}.json", "code": "BROKEN_SOURCE_REF", "ref": ref})

    for proc in processes:
        pid = proc.get("process_id", "unknown")
        refs = ([proc["source_ref"]] if "source_ref" in proc else [])
        for st in proc.get("states", []):
            refs.extend(st.get("source_refs", []))
            gref = st.get("gate_rule_ref")
            if gref and gref not in rules:
                errors.append({"file": f"processes/{pid}.json", "code": "BROKEN_GATE_RULE_REF", "gate_rule_ref": gref})
        for ref in refs:
            checked_refs += 1
            ok, _ = resolve_ref(ref, docs)
            if not ok:
                errors.append({"file": f"processes/{pid}.json", "code": "BROKEN_SOURCE_REF", "ref": ref})

    review_path = ROOT / "REVIEW.md"
    checked_links = 0
    if review_path.exists():
        review_text = review_path.read_text(encoding="utf-8")
        for _, target in re.findall(r"\[([^\]]+)\]\(([^)]+)\)", review_text):
            if target.startswith(("http://", "https://")):
                continue
            checked_links += 1
            if target.startswith(("/", "file://")):
                errors.append({"file": "REVIEW.md", "code": "NON_RELATIVE_LINK", "target": target})
                continue
            path_part = target.split("#", 1)[0]
            if not (ROOT / path_part).exists():
                errors.append({"file": "REVIEW.md", "code": "BROKEN_REVIEW_LINK", "target": target})
                continue
            if "#" in target:
                ok, _ = resolve_ref(target, docs)
                if not ok:
                    errors.append({"file": "REVIEW.md", "code": "BROKEN_REVIEW_ANCHOR", "target": target})

    if errors:
        return emit({"ok": False, "command": "validate", "errors": errors}, args.json, code=3)
    return emit(
        {
            "ok": True,
            "command": "validate",
            "data": {"docs_validated": len(docs), "processes_validated": len(processes), "source_refs_verified": checked_refs, "review_links_verified": checked_links},
            "citations": [],
        },
        args.json,
    )


def _mermaid_id(raw: str) -> str:
    return re.sub(r"[^a-zA-Z0-9_]", "_", raw)


def cmd_visualize(args: argparse.Namespace) -> int:
    docs = load_all_docs()
    roadmaps = load_policy_roadmaps()
    processes = load_processes()

    lines = ["flowchart LR"]
    lines.append("  subgraph Docs[\"Document Hierarchy\"]")
    for doc in docs.values():
        nid = _mermaid_id(doc["id"])
        status = doc["meta"].get("status", "")
        lines.append(f'    {nid}["{doc["id"]}\\n({doc["meta"].get("type", "")} | {status})"]')
    lines.append("  end")

    for doc in docs.values():
        nid = _mermaid_id(doc["id"])
        for sup in doc["meta"].get("supersedes", []):
            lines.append(f'  {nid} -. "supersedes" .-> {_mermaid_id(sup)}["{sup}\\n(superseded)"]')
        for par in doc["meta"].get("parent_refs", []):
            lines.append(f'  {_mermaid_id(par)} --> {nid}')

    if processes:
        lines.append("  subgraph Processes[\"Business Process States\"]")
        for proc in processes:
            for st in sorted(proc.get("states", []), key=lambda s: s["order"]):
                sid = _mermaid_id(f"{proc['process_id']}_{st['state_id']}")
                lines.append(f'    {sid}["{st["order"]}. {st["state_id"]}\\n({st.get("owner", "")})"]')
        lines.append("  end")
        for proc in processes:
            for st in sorted(proc.get("states", []), key=lambda s: s["order"]):
                sid = _mermaid_id(f"{proc['process_id']}_{st['state_id']}")
                for nxt in st.get("next_states", []):
                    lines.append(f'  {sid} --> {_mermaid_id(f"{proc["process_id"]}_{nxt}")}')
                if st.get("remediation_policy_id"):
                    lines.append(f'  {sid} -. "blocked by" .-> {_mermaid_id(st["remediation_policy_id"])}')

    lines.append("  subgraph Policies[\"Predictive Policy Actions\"]")
    seen_edges: set[tuple[str, str]] = set()
    for roadmap in roadmaps:
        for pol in sorted(roadmap["policies"], key=lambda x: x["priority"]):
            pid = _mermaid_id(pol["policy_id"])
            lines.append(f'    {pid}["P{pol["priority"]}: {pol["policy_id"]}\\n[{pol["prediction"]["urgency"]}]"]')
            for ref in pol["source_refs"]:
                doc_path = ref.split("#", 1)[0]
                for doc in docs.values():
                    if doc["path"] == doc_path:
                        edge = (_mermaid_id(doc["id"]), pid)
                        if edge not in seen_edges:
                            seen_edges.add(edge)
                            lines.append(f'  {edge[0]} ==> {edge[1]}')
                        break
    lines.append("  end")

    mermaid_src = "\n".join(lines)
    if args.out:
        out_path = ROOT / args.out
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(f"# Visual Map: Documents, Processes & Predictive Policies\n\n```mermaid\n{mermaid_src}\n```\n", encoding="utf-8")

    if args.json:
        return emit({"ok": True, "command": "visualize", "data": {"format": "mermaid", "mermaid": mermaid_src, "written_to": args.out}, "citations": []}, True)
    print(mermaid_src)
    return 0


COMMAND_SCHEMAS = {
    "inspect": {"args": [], "flags": ["--json"], "description": "Inventory canonical docs, tables, processes, and rules."},
    "index": {"args": [], "flags": ["--json"], "description": "Incrementally update SQLite WAL + FTS5 + bitemporal index."},
    "search": {"args": ["<query>"], "flags": ["--as-of YYYY-MM-DD", "--limit N", "--json"], "description": "Full-text FTS5 search with point-in-time filtering."},
    "get": {"args": ["<doc-id>#<anchor>"], "flags": ["--json"], "description": "Fetch exact metadata, excerpt, and PDF page provenance."},
    "trace": {"args": ["<doc-id>"], "flags": ["--json"], "description": "Trace supersedes, parent_refs, and referenced_by graph."},
    "gaps": {"args": [], "flags": ["--json"], "description": "Detect dangling citations and missing external sources."},
    "eval": {"args": [], "flags": ["--rule <id>", "--input <json|->", "--json"], "description": "Evaluate a decision table deterministically."},
    "predict": {"args": [], "flags": ["--as-of YYYY-MM-DD", "--input <json|->", "--json"], "description": "Evaluate business processes + rules to predict blockers and next actions."},
    "visualize": {"args": [], "flags": ["--out <path>", "--json"], "description": "Render Mermaid document, process, and policy graph."},
    "validate": {"args": [], "flags": ["--json"], "description": "Validate schemas, processes, source_refs, and REVIEW.md links."},
    "review": {"args": [], "flags": ["--out <path>", "--json"], "description": "Generate human-ready triaged review briefing."},
    "schema": {"args": ["[command]"], "flags": ["--json"], "description": "On-demand schema introspection for progressive disclosure."},
}


def cmd_schema(args: argparse.Namespace) -> int:
    if args.target:
        if args.target not in COMMAND_SCHEMAS:
            return emit(
                {"ok": False, "error": {"code": "UNKNOWN_COMMAND", "message": f"Unknown command: {args.target}", "next_steps": "Run './ascode schema --json' to list valid commands."}},
                args.json,
                code=2,
            )
        return emit({"ok": True, "command": "schema", "data": {args.target: COMMAND_SCHEMAS[args.target]}, "citations": []}, args.json)
    return emit({"ok": True, "command": "schema", "data": {"commands": COMMAND_SCHEMAS}, "citations": []}, args.json)


def cmd_review(args: argparse.Namespace) -> int:
    docs = load_all_docs()
    roadmaps = load_policy_roadmaps()
    processes = load_processes()
    docs_by_path = {d["path"]: d for d in docs.values()}

    def linkify_action(text: str) -> str:
        for doc in docs.values():
            if doc["id"] in text:
                text = text.replace(doc["id"], f"[{doc['id']}]({doc['path']})")
        return text

    lines = [
        "# Review Briefing (`doc-as-code`)",
        "",
        "Single-entry, top-down human review briefing. All links use portable relative paths (`Ctrl+Click`).",
        "",
        "## 1. Automated Status & Visual Map",
        f"- **Validated Canonical Docs:** `{len(docs)}` file(s) in [docs/](docs)",
        f"- **Business Processes:** `{len(processes)}` workflow(s) in [processes/](processes)",
        "- **Visual Dependency Map (Mermaid):** [reports/visual-map.md](reports/visual-map.md)",
        "",
        "## 2. Business Process Stages",
        "",
        "| Process | Stage | Owner | SLA (h) | Remediation Policy | Source |",
        "|---|---|---|---:|---|---|",
    ]
    for proc in processes:
        for st in sorted(proc.get("states", []), key=lambda s: s["order"]):
            src_links = ", ".join(f"[{Path(r.split('#', 1)[0]).name}#{r.split('#', 1)[1]}]({r})" if "#" in r else f"[{Path(r).name}]({r})" for r in st.get("source_refs", []))
            lines.append(f"| `{proc['process_id']}` | `{st['order']}. {st['state_id']}` | {st.get('owner', '-')} | {st.get('sla_hours', '-')} | `{st.get('remediation_policy_id', '-')}` | {src_links} |")

    lines.extend([
        "",
        "## 3. Predictive Policy Actions",
        "",
        "| Priority | Policy ID | Urgency | Action | Canonical & Physical Sources |",
        "|---|---|---|---|---|",
    ])
    for roadmap in roadmaps:
        for pol in sorted(roadmap["policies"], key=lambda x: x["priority"]):
            ref_links = []
            seen_raw: set[str] = set()
            for r in pol["source_refs"]:
                doc_path = r.split("#", 1)[0]
                label = Path(doc_path).name + (f"#{r.split('#', 1)[1]}" if "#" in r else "")
                link_pair = f"[{label}]({r})"
                doc_obj = docs_by_path.get(doc_path)
                if doc_obj and doc_obj["meta"].get("source_file"):
                    raw_path = doc_obj["meta"]["source_file"]
                    if raw_path not in seen_raw and (ROOT / raw_path).exists():
                        seen_raw.add(raw_path)
                        link_pair += f" ([{Path(raw_path).name}]({raw_path}))"
                ref_links.append(link_pair)
            lines.append(f"| P{pol['priority']} | `{pol['policy_id']}` | {pol['prediction']['urgency']} | {linkify_action(pol['prediction']['action'])} | {'<br>'.join(ref_links)} |")

    harm_links = [
        f"[{d['id']}.md]({d['path']})" + (f" ([{Path(d['meta']['source_file']).name}]({d['meta']['source_file']}))" if d["meta"].get("source_file") and (ROOT / d["meta"]["source_file"]).exists() else "")
        for d in docs.values()
        if d["meta"].get("status") == "needs_harmonization"
    ]

    lines.extend([
        "",
        "## 4. Focused Review Lane",
        f"- **Documents needing harmonization:** {', '.join(harm_links) or 'None'}",
        "",
        "## 5. Quick Verification Commands",
        "```bash",
        "./ascode validate --json",
        "./ascode index --json",
        "./ascode search \"bitemporal OR quality\" --json",
        "./ascode gaps --json",
        "./ascode predict --json",
        "python3 -m unittest discover -s tests -v",
        "```",
        "",
    ])
    md = "\n".join(lines)
    if args.out:
        (ROOT / args.out).write_text(md, encoding="utf-8")

    if args.json:
        return emit({"ok": True, "command": "review", "data": {"written_to": args.out, "markdown": md}, "citations": []}, True)
    print(md)
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="Agent-ready CLI for doc-as-code.")
    sub = parser.add_subparsers(dest="cmd", required=True)

    for name in ("inspect", "validate", "index", "gaps"):
        p = sub.add_parser(name)
        p.add_argument("--json", action="store_true")

    p_search = sub.add_parser("search")
    p_search.add_argument("query")
    p_search.add_argument("--as-of", help="Point-in-time ISO date (YYYY-MM-DD)")
    p_search.add_argument("--limit", type=int, default=10)
    p_search.add_argument("--json", action="store_true")

    p_vis = sub.add_parser("visualize")
    p_vis.add_argument("--out", help="Optional Markdown file path to write Mermaid diagram")
    p_vis.add_argument("--json", action="store_true")

    p_rev = sub.add_parser("review")
    p_rev.add_argument("--out", help="Optional Markdown file path to write review briefing")
    p_rev.add_argument("--json", action="store_true")

    p_sch = sub.add_parser("schema")
    p_sch.add_argument("target", nargs="?", help="Optional subcommand name")
    p_sch.add_argument("--json", action="store_true")

    p_get = sub.add_parser("get")
    p_get.add_argument("ref")
    p_get.add_argument("--json", action="store_true")

    p_trace = sub.add_parser("trace")
    p_trace.add_argument("doc_id")
    p_trace.add_argument("--json", action="store_true")

    p_eval = sub.add_parser("eval")
    p_eval.add_argument("--rule", required=True)
    p_eval.add_argument("--input")
    p_eval.add_argument("--json", action="store_true")

    p_pred = sub.add_parser("predict")
    p_pred.add_argument("--as-of", help="Point-in-time ISO date (YYYY-MM-DD)")
    p_pred.add_argument("--input")
    p_pred.add_argument("--json", action="store_true")

    args = parser.parse_args()
    handlers = {
        "inspect": cmd_inspect,
        "index": cmd_index,
        "search": cmd_search,
        "get": cmd_get,
        "trace": cmd_trace,
        "gaps": cmd_gaps,
        "eval": cmd_eval,
        "predict": cmd_predict,
        "validate": cmd_validate,
        "visualize": cmd_visualize,
        "review": cmd_review,
        "schema": cmd_schema,
    }
    return handlers[args.cmd](args)


if __name__ == "__main__":
    raise SystemExit(main())
