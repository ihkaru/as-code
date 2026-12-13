#!/usr/bin/env python3
"""Agent-ready CLI for doc-as-code: mtime-cached SQLite FTS5/bitemporal index, doctor, processes, rules, gaps."""

import argparse
import hashlib
import importlib.util
import json
import os
import re
import shutil
import sqlite3
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
ROOT = Path(os.environ["ASCODE_ROOT"]).resolve() if "ASCODE_ROOT" in os.environ else REPO_ROOT
DOCS_DIR = ROOT / "docs"
TABLES_DIR = ROOT / "tables"
RULES_DIR = ROOT / "rules"
PROCESSES_DIR = ROOT / "processes"
SKILL_DIR = (ROOT / ".agents" / "skills" / "doc-as-code") if (ROOT / ".agents" / "skills" / "doc-as-code").exists() else (REPO_ROOT / ".agents" / "skills" / "doc-as-code")
INDEX_DB = ROOT / ".ascode" / "index.db"


def set_root(new_root: Path) -> None:
    global ROOT, DOCS_DIR, TABLES_DIR, RULES_DIR, PROCESSES_DIR, SKILL_DIR, INDEX_DB
    ROOT = new_root.resolve()
    DOCS_DIR = ROOT / "docs"
    TABLES_DIR = ROOT / "tables"
    RULES_DIR = ROOT / "rules"
    PROCESSES_DIR = ROOT / "processes"
    local_skill = ROOT / ".agents" / "skills" / "doc-as-code"
    SKILL_DIR = local_skill if local_skill.exists() else (REPO_ROOT / ".agents" / "skills" / "doc-as-code")
    INDEX_DB = ROOT / ".ascode" / "index.db"

REQUIRED_FRONTMATTER = {"id", "type", "title", "effective_date", "status", "source_file", "source_sha256"}
FORBIDDEN_TRACKED_PREFIXES = ("corpus/raw/", "corpus/patches/", "sandbox/", ".ascode/")


def emit(payload: dict, code: int = 0) -> int:
    print(json.dumps(payload, indent=2, ensure_ascii=False))
    return code


def err_payload(command: str, code: str, message: str, next_steps: list[dict] | None = None, retryable: bool = False) -> dict:
    err: dict = {"code": code, "message": message, "retryable": retryable}
    if next_steps:
        err["next_steps"] = next_steps
    return {"ok": False, "command": command, "error": err}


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
            k, v = k.strip(), v.strip()
            if v == "[]":
                meta[k] = []
            elif v == "":
                meta[k] = []
                current_list_key = k
            else:
                meta[k] = v.strip('"')
    return meta, body


def _scan_markdown_files(directory: Path) -> list[tuple[Path, str, int, int]]:
    """Fast os.scandir traversal returning (abs_path, rel_path, mtime_ns, size_bytes)."""
    results: list[tuple[Path, str, int, int]] = []
    if not directory.exists():
        return results

    def _walk(cur: Path) -> None:
        with os.scandir(cur) as it:
            entries = sorted(it, key=lambda e: e.name)
        for entry in entries:
            if entry.is_dir(follow_symlinks=False):
                _walk(Path(entry.path))
            elif entry.is_file(follow_symlinks=False) and entry.name.endswith(".md"):
                st = entry.stat(follow_symlinks=False)
                p = Path(entry.path)
                results.append((p, str(p.relative_to(ROOT)), st.st_mtime_ns, st.st_size))

    _walk(directory)
    return results


def _load_json_files(directory: Path) -> list[tuple[str, dict]]:
    if not directory.exists():
        return []
    out = []
    with os.scandir(directory) as it:
        for entry in sorted(it, key=lambda e: e.name):
            if entry.is_file() and entry.name.endswith(".json"):
                out.append((entry.name[:-5], json.loads(Path(entry.path).read_text(encoding="utf-8"))))
    return out


def load_rules() -> dict[str, dict]:
    return {data.get("rule_id", stem): data for stem, data in _load_json_files(RULES_DIR)}


def load_processes() -> list[dict]:
    return [data for _, data in _load_json_files(PROCESSES_DIR)]


def extract_anchor_slice(body: str, anchor: str | None) -> tuple[str, int | None]:
    if not anchor:
        pages = re.findall(r"<!-- page: (\d+) -->", body)
        return " ".join(body.strip().split())[:260], (int(pages[0]) if pages else None)
    pattern = re.compile(rf'<a id="{re.escape(anchor)}"></a>(.*?)(?=\n##|\n###|\Z)', re.S)
    m = pattern.search(body)
    if not m:
        return "", None
    excerpt = " ".join(m.group(1).strip().split())[:260]
    pages = re.findall(r"<!-- page: (\d+) -->", body[: m.start()])
    return excerpt, (int(pages[-1]) if pages else None)


def _init_schema(cur: sqlite3.Cursor) -> None:
    cur.executescript(
        """
        PRAGMA journal_mode = WAL;
        PRAGMA synchronous = NORMAL;
        CREATE TABLE IF NOT EXISTS file_cache (
            doc_path TEXT PRIMARY KEY,
            doc_id TEXT NOT NULL,
            mtime_ns INTEGER NOT NULL,
            size_bytes INTEGER NOT NULL,
            meta_json TEXT NOT NULL,
            anchors_json TEXT NOT NULL
        );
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
        CREATE INDEX IF NOT EXISTS idx_doc_nodes_path ON doc_nodes(doc_path, anchor);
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


def _open_db() -> sqlite3.Connection:
    INDEX_DB.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(INDEX_DB)
    _init_schema(conn.cursor())
    return conn


def sync_sqlite_index(force: bool = False) -> dict:
    """Incrementally sync .ascode/index.db using (mtime_ns, size_bytes) fast-path + SHA-256."""
    conn = _open_db()
    cur = conn.cursor()

    scanned = _scan_markdown_files(DOCS_DIR)
    cur.execute("SELECT doc_path, doc_id, mtime_ns, size_bytes, meta_json FROM file_cache")
    cached_files = {row[0]: row[1:] for row in cur.fetchall()}

    stats = {"inserted": 0, "updated": 0, "unchanged": 0, "skipped_mtime": 0, "removed": 0, "edges": 0}
    seen_paths: set[str] = set()
    changed_docs: list[tuple[Path, str, int, int, dict, str, list[str]]] = []
    all_metas: dict[str, dict] = {}

    for abs_path, rel_path, mtime_ns, size_bytes in scanned:
        seen_paths.add(rel_path)
        prev = cached_files.get(rel_path)
        if not force and prev and prev[1] == mtime_ns and prev[2] == size_bytes:
            stats["skipped_mtime"] += 1
            meta = json.loads(prev[3])
            all_metas[meta.get("id", abs_path.stem)] = meta
            continue

        meta, body = parse_frontmatter(abs_path)
        doc_id = meta.get("id", abs_path.stem)
        anchors = re.findall(r'<a id="([^"]+)"></a>', body)
        all_metas[doc_id] = meta
        changed_docs.append((abs_path, rel_path, mtime_ns, size_bytes, meta, body, anchors))

    # Remove deleted files
    for stale_path in set(cached_files.keys()) - seen_paths:
        stale_doc_id = cached_files[stale_path][0]
        cur.execute("SELECT node_id FROM doc_nodes WHERE doc_path = ?", (stale_path,))
        for (nid,) in cur.fetchall():
            cur.execute("DELETE FROM doc_fts WHERE node_id = ?", (nid,))
        cur.execute("DELETE FROM doc_nodes WHERE doc_path = ?", (stale_path,))
        cur.execute("DELETE FROM doc_edges WHERE source_id = ?", (stale_doc_id,))
        cur.execute("DELETE FROM file_cache WHERE doc_path = ?", (stale_path,))
        stats["removed"] += 1

    # Recompute supersession temporal bounds if any file changed or removed
    if changed_docs or stats["removed"]:
        superseded_by: dict[str, str] = {}
        for meta in all_metas.values():
            eff = meta.get("effective_date", "1970-01-01")
            for sup in meta.get("supersedes", []):
                if sup not in superseded_by or eff < superseded_by[sup]:
                    superseded_by[sup] = eff

        for _, rel_path, mtime_ns, size_bytes, meta, body, anchors in changed_docs:
            doc_id = meta.get("id", Path(rel_path).stem)
            eff_date = meta.get("effective_date", "1970-01-01")
            valid_to = superseded_by.get(doc_id)
            scope = meta.get("scope", meta.get("jurisdiction", "default"))
            status = meta.get("status", "active")
            title = meta.get("title", doc_id)

            cur.execute(
                """
                INSERT INTO file_cache (doc_path, doc_id, mtime_ns, size_bytes, meta_json, anchors_json)
                VALUES (?, ?, ?, ?, ?, ?)
                ON CONFLICT(doc_path) DO UPDATE SET
                    doc_id=excluded.doc_id, mtime_ns=excluded.mtime_ns, size_bytes=excluded.size_bytes,
                    meta_json=excluded.meta_json, anchors_json=excluded.anchors_json
                """,
                (rel_path, doc_id, mtime_ns, size_bytes, json.dumps(meta), json.dumps(anchors)),
            )

            targets: list[str | None] = list(anchors) if anchors else [None]
            active_doc_nodes: set[str] = set()
            for anc in targets:
                node_id = f"{doc_id}#{anc}" if anc else doc_id
                active_doc_nodes.add(node_id)
                excerpt, page_num = extract_anchor_slice(body, anc)
                raw_key = f"{rel_path}|{title}|{scope}|{status}|{eff_date}|{valid_to}|{page_num}|{excerpt}"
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
                    (node_id, doc_id, rel_path, anc or "", title, scope, status, page_num, eff_date, valid_to, excerpt, h),
                )
                cur.execute("DELETE FROM doc_fts WHERE node_id = ?", (node_id,))
                cur.execute("INSERT INTO doc_fts (node_id, doc_id, anchor, content) VALUES (?, ?, ?, ?)", (node_id, doc_id, anc or "", f"{title} {excerpt}"))
                stats["updated" if row else "inserted"] += 1

            cur.execute("SELECT node_id FROM doc_nodes WHERE doc_path = ?", (rel_path,))
            for (nid,) in cur.fetchall():
                if nid not in active_doc_nodes:
                    cur.execute("DELETE FROM doc_nodes WHERE node_id = ?", (nid,))
                    cur.execute("DELETE FROM doc_fts WHERE node_id = ?", (nid,))

            cur.execute("DELETE FROM doc_edges WHERE source_id = ?", (doc_id,))
            for sup in meta.get("supersedes", []):
                cur.execute(
                    "INSERT OR IGNORE INTO doc_edges (source_id, target_id, relation_type, effective_from) VALUES (?, ?, 'SUPERSEDES', ?)",
                    (doc_id, sup, eff_date),
                )
                stats["edges"] += 1
            for par in meta.get("parent_refs", []):
                cur.execute(
                    "INSERT OR IGNORE INTO doc_edges (source_id, target_id, relation_type, effective_from) VALUES (?, ?, 'DERIVES_FROM', ?)",
                    (doc_id, par, eff_date),
                )
                stats["edges"] += 1

        # Refresh valid_to for existing docs superseded by newly changed docs
        for sup_id, sup_date in superseded_by.items():
            cur.execute("UPDATE doc_nodes SET valid_to = ? WHERE doc_id = ? AND (valid_to IS NULL OR valid_to != ?)", (sup_date, sup_id, sup_date))

    cur.execute("SELECT COUNT(*) FROM doc_nodes")
    stats["total_nodes"] = cur.fetchone()[0]
    conn.commit()
    conn.close()
    return stats


def is_index_fresh() -> bool:
    if not INDEX_DB.exists():
        return False
    conn = sqlite3.connect(INDEX_DB)
    cur = conn.cursor()
    try:
        cur.execute("SELECT doc_path, mtime_ns, size_bytes FROM file_cache")
        cached = {r[0]: (r[1], r[2]) for r in cur.fetchall()}
    except sqlite3.Error:
        conn.close()
        return False
    conn.close()
    scanned = _scan_markdown_files(DOCS_DIR)
    if len(scanned) != len(cached):
        return False
    return all(cached.get(rel) == (mt, sz) for _, rel, mt, sz in scanned)


def _load_docs_indexed() -> dict[str, dict]:
    """Ensure SQLite mtime-cached index is fresh and return lightweight doc metadata map."""
    sync_sqlite_index()
    conn = sqlite3.connect(INDEX_DB)
    cur = conn.cursor()
    cur.execute("SELECT doc_path, doc_id, meta_json, anchors_json FROM file_cache ORDER BY doc_id")
    docs = {}
    for doc_path, doc_id, meta_json, anchors_json in cur.fetchall():
        docs[doc_id] = {
            "id": doc_id,
            "path": doc_path,
            "meta": json.loads(meta_json),
            "anchors": json.loads(anchors_json),
        }
    conn.close()
    return docs


def resolve_ref_indexed(ref: str, cur: sqlite3.Cursor | None = None) -> tuple[bool, dict | None]:
    path_part, anchor = ref.split("#", 1) if "#" in ref else (ref, None)
    target = (ROOT / path_part).resolve()
    if not target.is_relative_to(ROOT.resolve()) or not target.exists():
        return False, None

    own_conn = None
    if cur is None:
        sync_sqlite_index()
        own_conn = sqlite3.connect(INDEX_DB)
        cur = own_conn.cursor()

    if anchor:
        cur.execute("SELECT doc_id, page_num, content FROM doc_nodes WHERE doc_path = ? AND anchor = ? LIMIT 1", (path_part, anchor))
    else:
        cur.execute("SELECT doc_id, page_num, content FROM doc_nodes WHERE doc_path = ? LIMIT 1", (path_part,))
    row = cur.fetchone()
    if own_conn:
        own_conn.close()

    if row:
        doc_id, page_num, content = row
        cit = {"source_ref": ref, "doc_id": doc_id, "excerpt": content}
        if page_num is not None:
            cit["page"] = page_num
        return True, cit

    if anchor:
        return False, None
    return True, {"source_ref": ref, "excerpt": ""}


def cmd_index(args: argparse.Namespace) -> int:
    stats = sync_sqlite_index(force=args.force)
    return emit({"ok": True, "command": "index", "data": {"db_path": str(INDEX_DB.relative_to(ROOT)), **stats}, "citations": []})


def cmd_search(args: argparse.Namespace) -> int:
    sync_sqlite_index()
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
        return emit(err_payload("search", "INVALID_QUERY", str(exc)), code=2)
    conn.close()

    hits, cits = [], []
    for nid, did, dpath, anc, pnum, vfrom, vto, content in rows:
        ref = f"{dpath}#{anc}" if anc else dpath
        hits.append({"node_id": nid, "doc_id": did, "source_ref": ref, "page": pnum, "valid_from": vfrom, "valid_to": vto, "excerpt": content})
        cits.append({"source_ref": ref, "doc_id": did, "excerpt": content, **({"page": pnum} if pnum else {})})
    return emit({"ok": True, "command": "search", "data": {"query": args.query, "as_of": args.as_of, "count": len(hits), "hits": hits}, "citations": cits})


def _compute_gaps(docs: dict[str, dict], rules: dict[str, dict], processes: list[dict]) -> dict:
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
    return {
        "missing_external_docs_count": len(missing_docs),
        "missing_external_docs": missing_docs,
        "missing_rules_count": len(missing_rules),
        "missing_rules": missing_rules,
    }


def cmd_gaps(args: argparse.Namespace) -> int:
    docs = _load_docs_indexed()
    return emit({"ok": True, "command": "gaps", "data": _compute_gaps(docs, load_rules(), load_processes()), "citations": []})


def cmd_inspect(args: argparse.Namespace) -> int:
    docs = _load_docs_indexed()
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
    return emit({"ok": True, "command": "inspect", "data": data, "citations": []})


def cmd_get(args: argparse.Namespace) -> int:
    sync_sqlite_index()
    ref = args.ref
    doc_or_path, anchor = ref.split("#", 1) if "#" in ref else (ref, None)

    conn = sqlite3.connect(INDEX_DB)
    cur = conn.cursor()
    cur.execute("SELECT doc_path, doc_id, meta_json, anchors_json FROM file_cache WHERE doc_id = ? OR doc_path = ? LIMIT 1", (doc_or_path, doc_or_path))
    row = cur.fetchone()
    if not row:
        conn.close()
        return emit(err_payload("get", "NOT_FOUND", f"Document not found: {doc_or_path}"), code=3)

    doc_path, doc_id, meta_json, anchors_json = row
    anchors = json.loads(anchors_json)
    if anchor and anchor not in anchors:
        conn.close()
        return emit(err_payload("get", "ANCHOR_NOT_FOUND", f"Anchor '{anchor}' not in {doc_id}"), code=3)

    full_ref = f"{doc_path}#{anchor}" if anchor else doc_path
    _, cit = resolve_ref_indexed(full_ref, cur)
    conn.close()
    return emit({"ok": True, "command": "get", "data": {"id": doc_id, "meta": json.loads(meta_json), "anchor": anchor, "anchors_available": anchors[:20]}, "citations": [cit] if cit else []})


def cmd_trace(args: argparse.Namespace) -> int:
    sync_sqlite_index()
    conn = sqlite3.connect(INDEX_DB)
    cur = conn.cursor()
    cur.execute("SELECT doc_path, meta_json FROM file_cache WHERE doc_id = ? LIMIT 1", (args.doc_id,))
    row = cur.fetchone()
    if not row:
        conn.close()
        return emit(err_payload("trace", "NOT_FOUND", f"Unknown doc_id: {args.doc_id}"), code=3)

    doc_path, meta_json = row
    meta = json.loads(meta_json)
    cur.execute("SELECT DISTINCT source_id FROM doc_edges WHERE target_id = ? ORDER BY source_id", (args.doc_id,))
    children = [r[0] for r in cur.fetchall()]
    conn.close()
    return emit(
        {
            "ok": True,
            "command": "trace",
            "data": {
                "id": args.doc_id,
                "title": meta.get("title"),
                "status": meta.get("status"),
                "effective_date": meta.get("effective_date"),
                "supersedes": meta.get("supersedes", []),
                "parent_refs": meta.get("parent_refs", []),
                "referenced_by": children,
            },
            "citations": [{"source_ref": doc_path, "excerpt": meta.get("title", "")}],
        }
    )


def read_input_json(arg_val: str | None, default_payload: dict) -> dict:
    if not arg_val:
        return default_payload
    return json.loads(sys.stdin.read() if arg_val == "-" else arg_val)


def eval_decision_rule(rule_id: str, payload: dict) -> tuple[dict, list[dict]]:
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
            _, cit = resolve_ref_indexed(row["source_ref"])
            return row["then"], [cit] if cit else []
    return {}, []


def cmd_eval(args: argparse.Namespace) -> int:
    try:
        payload = read_input_json(args.input, {"quality_score": 90})
    except json.JSONDecodeError as exc:
        return emit(err_payload("eval", "INVALID_JSON", str(exc)), code=2)

    try:
        res, cits = eval_decision_rule(args.rule, payload)
    except KeyError as exc:
        return emit(err_payload("eval", "UNKNOWN_RULE", str(exc)), code=2)

    return emit({"ok": True, "command": "eval", "data": {**payload, **res}, "citations": cits})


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
    sync_sqlite_index()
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
        return emit(err_payload("predict", "INVALID_JSON", str(exc)), code=2)

    if args.as_of:
        state["as_of_date"] = args.as_of
    as_of = state.get("as_of_date", "9999-12-31")

    predictions, citations = [], []
    seen_refs: set[str] = set()
    conn = sqlite3.connect(INDEX_DB)
    cur = conn.cursor()

    for roadmap in [r for r in load_rules().values() if "policies" in r]:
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
                        ok, cit = resolve_ref_indexed(ref, cur)
                        if ok and cit:
                            citations.append(cit)
                            seen_refs.add(ref)
    conn.close()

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
        }
    )


def _doc_mention_patterns(docs: dict[str, dict]) -> list[tuple[re.Pattern, dict]]:
    """Build domain-agnostic regex patterns matching doc IDs, explicit aliases, and <Kind ... Num/Year> citations."""
    patterns: list[tuple[re.Pattern, dict]] = []
    for doc in docs.values():
        for alias in doc["meta"].get("aliases", []):
            if alias:
                patterns.append((re.compile(rf"(?<!\w){re.escape(alias)}(?!\w)"), doc))
        m = re.match(r"^([a-z]+)(?:-[a-z0-9]+)*-(\d+)-(\d{4})$", doc["id"])
        if m:
            kind, num, year = m.groups()
            pat = re.compile(rf"\b{re.escape(kind)}(?:\s+[A-Za-z0-9.-]+){{0,3}}\s+{num}/{year}\b", re.I)
            patterns.append((pat, doc))
        patterns.append((re.compile(rf"(?<![\w/-]){re.escape(doc['id'])}(?![\w/-])"), doc))
    return patterns


def _linkify_mentions(text: str, patterns: list[tuple[re.Pattern, dict]]) -> str:
    """Replace unlinked document mentions in plain prose segments with relative Markdown links."""
    tokens = re.split(r"(\[[^\]]+\]\([^)]+\)|`[^`]+`)", text)
    out: list[str] = []
    for idx, seg in enumerate(tokens):
        if idx % 2 == 1:
            out.append(seg)
            continue
        for pat, doc in patterns:
            # Re-split each pass so newly created [...] (...) links aren't double-wrapped
            sub_tokens = re.split(r"(\[[^\]]+\]\([^)]+\))", seg)
            rebuilt = []
            for s_idx, sub in enumerate(sub_tokens):
                if s_idx % 2 == 1:
                    rebuilt.append(sub)
                else:
                    rebuilt.append(pat.sub(lambda m, p=doc["path"]: f"[{m.group(0)}]({p})", sub))
            seg = "".join(rebuilt)
        out.append(seg)
    return "".join(out)


def _find_unlinked_mentions(text: str, patterns: list[tuple[re.Pattern, dict]]) -> list[dict]:
    """Detect any plain-text document mention that should have been a clickable Markdown link."""
    hits: list[dict] = []
    tokens = re.split(r"(\[[^\]]+\]\([^)]+\)|`[^`]+`)", text)
    for idx, seg in enumerate(tokens):
        if idx % 2 == 1:
            continue
        for pat, doc in patterns:
            for m in pat.finditer(seg):
                hits.append({"mention": m.group(0), "expected_target": doc["path"]})
    return hits


def _run_validation() -> dict:
    docs = _load_docs_indexed()
    rules = load_rules()
    processes = load_processes()
    errors = []

    conn = sqlite3.connect(INDEX_DB)
    cur = conn.cursor()

    for doc in docs.values():
        missing = sorted(REQUIRED_FRONTMATTER - set(doc["meta"].keys()))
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
            ok, _ = resolve_ref_indexed(ref, cur)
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
            ok, _ = resolve_ref_indexed(ref, cur)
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
            resolved = (ROOT / path_part).resolve()
            if not resolved.is_relative_to(ROOT.resolve()) or not resolved.exists():
                errors.append({"file": "REVIEW.md", "code": "BROKEN_REVIEW_LINK", "target": target})
                continue
            if "#" in target:
                ok, _ = resolve_ref_indexed(target, cur)
                if not ok:
                    errors.append({"file": "REVIEW.md", "code": "BROKEN_REVIEW_ANCHOR", "target": target})

        # Gate: ensure document mentions inside Action cells of REVIEW.md are clickable links
        patterns = _doc_mention_patterns(docs)
        for line in review_text.splitlines():
            if line.startswith("| P") and "|" in line:
                cols = [c.strip() for c in line.strip("|").split("|")]
                if len(cols) >= 4:
                    for hit in _find_unlinked_mentions(cols[3], patterns):
                        errors.append({"file": "REVIEW.md", "code": "UNLINKED_DOC_MENTION", **hit})

    conn.close()
    return {
        "ok": len(errors) == 0,
        "docs_validated": len(docs),
        "processes_validated": len(processes),
        "source_refs_verified": checked_refs,
        "review_links_verified": checked_links,
        "errors": errors,
    }


def cmd_validate(args: argparse.Namespace) -> int:
    res = _run_validation()
    if not res["ok"]:
        return emit({"ok": False, "command": "validate", "errors": res["errors"]}, code=3)
    res.pop("errors", None)
    return emit({"ok": True, "command": "validate", "data": {k: v for k, v in res.items() if k != "ok"}, "citations": []})


def _mermaid_id(raw: str) -> str:
    return re.sub(r"[^a-zA-Z0-9_]", "_", raw)


def _build_visual_mermaid() -> str:
    docs = _load_docs_indexed()
    roadmaps = [r for r in load_rules().values() if "policies" in r]
    processes = load_processes()

    lines = ["flowchart LR", "  subgraph Docs[\"Document Hierarchy\"]"]
    for doc in docs.values():
        nid = _mermaid_id(doc["id"])
        lines.append(f'    {nid}["{doc["id"]}\\n({doc["meta"].get("type", "")} | {doc["meta"].get("status", "")})"]')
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
    return "\n".join(lines)


def cmd_visualize(args: argparse.Namespace) -> int:
    mermaid_src = _build_visual_mermaid()
    if args.out:
        out_path = ROOT / args.out
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(f"# Visual Map: Documents, Processes & Predictive Policies\n\n```mermaid\n{mermaid_src}\n```\n", encoding="utf-8")

    if args.json:
        return emit({"ok": True, "command": "visualize", "data": {"format": "mermaid", "mermaid": mermaid_src, "written_to": args.out}, "citations": []})
    print(mermaid_src)
    return 0


def _build_review_markdown() -> str:
    docs = _load_docs_indexed()
    rules = load_rules()
    roadmaps = [r for r in rules.values() if "policies" in r]
    processes = load_processes()
    docs_by_path = {d["path"]: d for d in docs.values()}
    gaps = _compute_gaps(docs, rules, processes)

    # Run quality gate on docs/ if present
    q_reports: list[dict] = []
    flagged_total = 0
    if DOCS_DIR.exists():
        q_proc = subprocess.run(
            [sys.executable, str(SKILL_DIR / "scripts" / "check_text_quality.py"), str(DOCS_DIR), "--json"],
            capture_output=True,
            text=True,
        )
        if q_proc.returncode == 0:
            q_data = json.loads(q_proc.stdout)
            q_reports = q_data.get("reports", [])
            flagged_total = q_data.get("flagged_pages_total", 0)

    clean_docs = sum(1 for r in q_reports if r.get("flagged_pages_count", 0) == 0)
    flagged_docs = [r for r in q_reports if r.get("flagged_pages_count", 0) > 0]
    harm_docs = [d for d in docs.values() if d["meta"].get("status") == "needs_harmonization"]
    tables = []
    if TABLES_DIR.exists():
        for pkg_path in sorted(TABLES_DIR.glob("*/datapackage.json")):
            pkg = json.loads(pkg_path.read_text(encoding="utf-8"))
            formulas = sum(r.get("formula_count", 0) for r in pkg.get("resources", []))
            tables.append((pkg_path, pkg, formulas))

    # Build dynamic sample commands tailored to the current workspace
    first_doc = next(iter(docs.values()), None)
    sample_ref = f"{first_doc['id']}#{first_doc['anchors'][0]}" if first_doc and first_doc["anchors"] else (first_doc["id"] if first_doc else "<doc-id>")
    sample_word = next((w for w in re.findall(r"[A-Za-z]{5,}", first_doc["meta"].get("title", "")) if w.lower() not in {"untuk", "tentang", "nomor", "tahun"}), "data") if first_doc else "policy"

    mention_patterns = _doc_mention_patterns(docs)

    def linkify_action(text: str) -> str:
        return _linkify_mentions(text, mention_patterns)

    attention_count = len(flagged_docs) + len(harm_docs) + gaps["missing_external_docs_count"] + gaps["missing_rules_count"]
    verdict = "READY FOR FAST SIGN-OFF" if attention_count == 0 else f"NEEDS FOCUSED REVIEW ({attention_count} exception item(s))"

    lines = [
        "# Review Briefing (`doc-as-code`)",
        "",
        "3-Tier Progressive Disclosure briefing for human audit. All links use portable relative paths (`Ctrl+Click`).",
        "",
        "## Tier 1 — 5-Second Executive Verdict",
        "",
        "| Metric | Value |",
        "|---|---|",
        f"| **Verdict** | **{verdict}** |",
        f"| **Fast Lane (Auto-Passed)** | `{clean_docs}/{len(docs)}` clean canonical docs, `{len(processes)}` process(es), `{len(tables)}` table package(s) |",
        f"| **Focused Review Queue** | `{len(flagged_docs)}` doc(s) w/ flagged OCR pages (`{flagged_total}` pages), `{len(harm_docs)}` harmonization doc(s), `{gaps['missing_external_docs_count']}` external gap(s) |",
        f"| **Visual Map** | [reports/visual-map.md](reports/visual-map.md) |",
    ]
    if (ROOT / "corpus" / "MANIFEST.md").exists():
        lines.append("| **Corpus Manifest** | [corpus/MANIFEST.md](corpus/MANIFEST.md) |")

    # Cap Tier-1 top highlights to max 5 items to prevent decision fatigue
    highlights: list[str] = []
    for d in harm_docs[:2]:
        highlights.append(f"**Harmonization:** [{d['id']}.md]({d['path']}) (`status: needs_harmonization`)")
    for r in flagged_docs[:2]:
        rel_doc = str(Path(r["file"]).resolve().relative_to(ROOT.resolve()))
        pnums = ", ".join(str(p["page"]) for p in r.get("flagged_pages", [])[:5])
        highlights.append(f"**OCR Check:** [{Path(rel_doc).name}]({rel_doc}) ({r['flagged_pages_count']} flagged page(s): p.{pnums})")
    for g in gaps["missing_external_docs"][:2]:
        highlights.append(f"**External Gap:** `{g['missing_doc_id']}` (referenced via `{g['relation']}` by `{g['referenced_by']}`)")

    if highlights:
        lines.extend(["", "**Top High-Signal Findings (capped at 5):**"])
        for h in highlights[:5]:
            lines.append(f"- {h}")

    lines.extend([
        "",
        "## Tier 2 — Processes, Policy Predictions & Exceptions",
        "",
        "### Business Process Stages",
        "",
        "| Process | Stage | Owner | SLA (h) | Remediation Policy | Source |",
        "|---|---|---|---:|---|---|",
    ])
    for proc in processes:
        for st in sorted(proc.get("states", []), key=lambda s: s["order"]):
            src_links = ", ".join(f"[{Path(r.split('#', 1)[0]).name}#{r.split('#', 1)[1]}]({r})" if "#" in r else f"[{Path(r).name}]({r})" for r in st.get("source_refs", []))
            lines.append(f"| `{proc['process_id']}` | `{st['order']}. {st['state_id']}` | {st.get('owner', '-')} | {st.get('sla_hours', '-')} | `{st.get('remediation_policy_id', '-')}` | {src_links} |")

    lines.extend([
        "",
        "### Predictive Policy Actions",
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

    lines.extend([
        "",
        "<details>",
        "<summary><strong>Focused Exception Details (OCR Pages, Harmonization, Spreadsheets & Gaps)</strong></summary>",
        "",
    ])
    harm_links = [
        f"[{d['id']}.md]({d['path']})" + (f" ([{Path(d['meta']['source_file']).name}]({d['meta']['source_file']}))" if d["meta"].get("source_file") and (ROOT / d["meta"]["source_file"]).exists() else "")
        for d in harm_docs
    ]
    lines.append(f"- **Needs Harmonization:** {', '.join(harm_links) or 'None'}")

    if tables:
        for pkg_path, pkg, formulas in tables:
            rel_pkg = str(pkg_path.relative_to(ROOT))
            raw_xl = pkg.get("source_file", "")
            raw_link = f" ([{Path(raw_xl).name}]({raw_xl}))" if raw_xl and (ROOT / raw_xl).exists() else ""
            lines.append(f"- **Spreadsheet:** [{pkg['name']}/datapackage.json]({rel_pkg}){raw_link} — `{len(pkg.get('resources', []))}` sheet(s), `{formulas}` formula(s)")
    else:
        lines.append("- **Spreadsheets:** None")

    if flagged_docs:
        for r in flagged_docs:
            rel_doc = str(Path(r["file"]).resolve().relative_to(ROOT.resolve()))
            pnums = ", ".join(str(p["page"]) for p in r.get("flagged_pages", []))
            lines.append(f"- **Flagged OCR Pages:** [{rel_doc}]({rel_doc}) — pages: `{pnums}`")
    else:
        lines.append("- **Flagged OCR Pages:** None (`0` pages flagged)")

    if gaps["missing_external_docs"]:
        for g in gaps["missing_external_docs"]:
            lines.append(f"- **Dangling External Ref:** `{g['missing_doc_id']}` (`{g['relation']}` from `{g['referenced_by']}`)")
    else:
        lines.append("- **Dangling External Refs:** None")
    lines.extend(["", "</details>", ""])

    lines.extend([
        "## Tier 3 — Verification & Human Sign-Off",
        "",
        "```bash",
        "./ascode doctor --strict --json",
        f"./ascode search \"{sample_word}\" --json",
        f"./ascode get \"{sample_ref}\" --json",
        "./ascode gaps --json",
        "./ascode predict --json",
        "python3 -m unittest discover -s tests -v",
        "```",
        "",
        "| Reviewer | Date | Decision | Scope / Waiver Notes |",
        "|---|---|---|---|",
        "| _pending_ | _YYYY-MM-DD_ | `Pending` / `Approved` / `Approved with Waiver` | _Notes or temporary warning waivers_ |",
        "",
    ])
    return "\n".join(lines)


def cmd_review(args: argparse.Namespace) -> int:
    md = _build_review_markdown()
    if args.out:
        (ROOT / args.out).write_text(md, encoding="utf-8")

    if args.json:
        return emit({"ok": True, "command": "review", "data": {"written_to": args.out, "markdown": md}, "citations": []})
    print(md)
    return 0


def cmd_doctor(args: argparse.Namespace) -> int:
    fixed_actions: list[str] = []
    if args.fix:
        sync_sqlite_index()
        fixed_actions.append("synced_sqlite_index")
        vis_path = ROOT / "reports" / "visual-map.md"
        vis_path.parent.mkdir(parents=True, exist_ok=True)
        vis_path.write_text(f"# Visual Map: Documents, Processes & Predictive Policies\n\n```mermaid\n{_build_visual_mermaid()}\n```\n", encoding="utf-8")
        fixed_actions.append("refreshed_visual_map")
        (ROOT / "REVIEW.md").write_text(_build_review_markdown(), encoding="utf-8")
        fixed_actions.append("refreshed_review_briefing")

    checks: list[dict] = []

    # 1. Python runtime
    py_ok = sys.version_info >= (3, 10)
    checks.append({
        "id": "python_runtime",
        "name": "Python Runtime >= 3.10",
        "status": "pass" if py_ok else "fail",
        "message": f"Python {sys.version_info.major}.{sys.version_info.minor}.{sys.version_info.micro}",
        **({} if py_ok else {
            "error": {"code": "ERR_PYTHON_VERSION", "retryable": False},
            "next_steps": [{"actor": "user", "instruction": "Install Python 3.10 or newer."}],
        }),
    })

    # 2. Extraction & SOTA Backends
    has_pdftotext = shutil.which("pdftotext") is not None
    has_pdftoppm = shutil.which("pdftoppm") is not None
    sota_installed = [p for p in ("pymupdf4llm", "docling", "fastexcel", "zen_engine") if importlib.util.find_spec(p) is not None]
    if has_pdftotext and has_pdftoppm:
        checks.append({
            "id": "extraction_backends",
            "name": "PDF Extraction & VLM Render Backends",
            "status": "pass",
            "message": f"pdftotext + pdftoppm available; optional SOTA: {sota_installed or 'none (zero-dep mode)'}",
        })
    else:
        checks.append({
            "id": "extraction_backends",
            "name": "PDF Extraction & VLM Render Backends",
            "status": "warn",
            "message": f"pdftotext={has_pdftotext}, pdftoppm={has_pdftoppm}",
            "error": {"code": "WARN_PDF_TOOLS_MISSING", "retryable": True},
            "next_steps": [{"actor": "user", "instruction": "Install poppler-utils (pdftotext/pdftoppm) for PDF extraction."}],
        })

    # 3. SQLite Index Freshness
    fresh = is_index_fresh()
    checks.append({
        "id": "sqlite_index_freshness",
        "name": "SQLite WAL + FTS5 Index Freshness",
        "status": "pass" if fresh else "warn",
        "message": "Index is fresh and mtime-synced." if fresh else "Index missing or stale relative to docs/.",
        **({} if fresh else {
            "error": {"code": "WARN_INDEX_STALE", "retryable": True},
            "next_steps": [{"actor": "agent", "instruction": "Run './ascode doctor --fix --json' or './ascode index --json'."}],
        }),
    })

    # 4. Integrity Validation (schemas, processes, source_refs, REVIEW.md links)
    val = _run_validation()
    checks.append({
        "id": "integrity_validation",
        "name": "Schemas, Processes, Anchors & Review Links",
        "status": "pass" if val["ok"] else "fail",
        "message": f"docs={val['docs_validated']}, processes={val['processes_validated']}, refs={val['source_refs_verified']}, review_links={val['review_links_verified']}",
        **({} if val["ok"] else {
            "error": {"code": "ERR_VALIDATION_FAILED", "retryable": True, "details": val["errors"][:5]},
            "next_steps": [{"actor": "agent", "instruction": "Run './ascode validate --json' and fix broken refs/frontmatter."}],
        }),
    })

    # 5. OCR / Extraction Quality Gate
    q_script = SKILL_DIR / "scripts" / "check_text_quality.py"
    q_proc = subprocess.run([sys.executable, str(q_script), str(DOCS_DIR), "--json"], capture_output=True, text=True)
    if q_proc.returncode == 0:
        q_data = json.loads(q_proc.stdout)
        flagged = q_data.get("flagged_pages_total", 0)
        checks.append({
            "id": "extraction_quality_gate",
            "name": "Unsupervised OCR/Text Quality Gate",
            "status": "pass" if flagged == 0 else "warn",
            "message": f"checked={q_data['files_checked']} files, flagged_pages={flagged}",
            **({} if flagged == 0 else {
                "error": {"code": "WARN_OCR_FLAGGED_PAGES", "retryable": True},
                "next_steps": [{"actor": "agent", "instruction": "Inspect flagged pages and create surgical patches under corpus/patches/<doc-id>/page-<N>.md."}],
            }),
        })

    # 6. Corpus Completeness & Dangling Gaps
    gap_res = _compute_gaps(_load_docs_indexed(), load_rules(), load_processes())
    g_count = gap_res["missing_external_docs_count"] + gap_res["missing_rules_count"]
    checks.append({
        "id": "corpus_completeness_gaps",
        "name": "Dangling Citations & External Gaps",
        "status": "pass" if g_count == 0 else "warn",
        "message": f"missing_external_docs={gap_res['missing_external_docs_count']}, missing_rules={gap_res['missing_rules_count']}",
        **({} if g_count == 0 else {
            "error": {"code": "WARN_DANGLING_GAPS", "retryable": True},
            "next_steps": [
                {"actor": "agent", "instruction": "Run './ascode gaps --json' to list missing external sources and discovery hints."},
                {"actor": "user", "instruction": "Verify official source candidates before ingesting into corpus/raw/."},
            ],
        }),
    })

    # 7. Agent Skill Structural Health
    v_script = SKILL_DIR / "scripts" / "validate_skill.py"
    v_proc = subprocess.run([sys.executable, str(v_script), str(SKILL_DIR), "--json"], capture_output=True, text=True)
    v_ok = v_proc.returncode == 0
    checks.append({
        "id": "agent_skill_health",
        "name": "Agent Skill Spec & Evals Integrity",
        "status": "pass" if v_ok else "fail",
        "message": "Skill frontmatter, relative links, and evals.json valid." if v_ok else "Skill validation failed.",
        **({} if v_ok else {
            "error": {"code": "ERR_SKILL_INVALID", "retryable": True},
            "next_steps": [{"actor": "agent", "instruction": "Run validate_skill.py on .agents/skills/doc-as-code --json and fix reported errors."}],
        }),
    })

    # 8. Git Repository Hygiene
    if (ROOT / ".git").exists() and shutil.which("git"):
        g_proc = subprocess.run(["git", "-C", str(ROOT), "ls-files"], capture_output=True, text=True)
        leaked = [f for f in g_proc.stdout.splitlines() if f.startswith(FORBIDDEN_TRACKED_PREFIXES)]
        checks.append({
            "id": "git_hygiene",
            "name": "Repository Hygiene (No Raw/Sandbox Leaks)",
            "status": "pass" if not leaked else "fail",
            "message": "No gitignored corpus/sandbox artifacts tracked." if not leaked else f"Tracked forbidden paths: {leaked[:5]}",
            **({} if not leaked else {
                "error": {"code": "ERR_HYGIENE_LEAK", "retryable": True},
                "next_steps": [{"actor": "agent", "instruction": "Untrack leaked domain/cache paths via git rm --cached and check .gitignore."}],
            }),
        })
    else:
        checks.append({
            "id": "git_hygiene",
            "name": "Repository Hygiene (No Raw/Sandbox Leaks)",
            "status": "pass",
            "message": "Isolated non-git workspace (gitignored from parent repo).",
        })

    fails = sum(1 for c in checks if c["status"] == "fail")
    warns = sum(1 for c in checks if c["status"] == "warn")
    overall_status = "fail" if fails > 0 or (args.strict and warns > 0) else ("warn" if warns > 0 else "pass")
    exit_code = 2 if (fails > 0 or (args.strict and warns > 0)) else 0

    return emit(
        {
            "ok": exit_code == 0,
            "command": "doctor",
            "status": overall_status,
            "summary": f"Doctor completed with {fails} failure(s) and {warns} warning(s).",
            "timestamp": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "data": {"fixed": fixed_actions, "checks": checks},
            "citations": [],
        },
        code=exit_code,
    )


COMMAND_SCHEMAS = {
    "doctor": {"args": [], "flags": ["--fix", "--strict", "--json"], "description": "Run agent-ready environment, index, quality, gap, skill, and hygiene diagnostics."},
    "inspect": {"args": [], "flags": ["--json"], "description": "Inventory canonical docs, tables, processes, and rules."},
    "index": {"args": [], "flags": ["--force", "--json"], "description": "Incrementally update SQLite WAL + FTS5 + bitemporal index with mtime cache."},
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
                err_payload(
                    "schema",
                    "UNKNOWN_COMMAND",
                    f"Unknown command: {args.target}",
                    next_steps=[{"actor": "agent", "instruction": "Run './ascode schema --json' to list valid commands."}],
                ),
                code=2,
            )
        return emit({"ok": True, "command": "schema", "data": {args.target: COMMAND_SCHEMAS[args.target]}, "citations": []})
    return emit({"ok": True, "command": "schema", "data": {"commands": COMMAND_SCHEMAS}, "citations": []})


def main() -> int:
    parser = argparse.ArgumentParser(description="Agent-ready CLI for doc-as-code.")
    parser.add_argument("--root", type=Path, help="Workspace root directory (defaults to repo root or $ASCODE_ROOT)")
    sub = parser.add_subparsers(dest="cmd", required=True)

    for name in ("inspect", "validate", "gaps"):
        p = sub.add_parser(name)
        p.add_argument("--json", action="store_true")

    p_doc = sub.add_parser("doctor")
    p_doc.add_argument("--fix", action="store_true", help="Auto-fix safe deterministic issues (index, visual map, review briefing)")
    p_doc.add_argument("--strict", action="store_true", help="Treat warnings as failures")
    p_doc.add_argument("--json", action="store_true")

    p_idx = sub.add_parser("index")
    p_idx.add_argument("--force", action="store_true", help="Force re-hash even if mtime/size match")
    p_idx.add_argument("--json", action="store_true")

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
    if args.root:
        set_root(args.root)
    handlers = {
        "doctor": cmd_doctor,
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
