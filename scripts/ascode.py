#!/usr/bin/env python3
"""Agent-ready CLI for doc-as-code: inspect, get, trace, eval, predict, validate."""

import argparse
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DOCS_DIR = ROOT / "docs"
TABLES_DIR = ROOT / "tables"
RULES_DIR = ROOT / "rules"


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
            excerpt = ""
            page_num = None
            if anchor:
                pattern = re.compile(rf'<a id="{re.escape(anchor)}"></a>(.*?)(?=\n##|\n###|\Z)', re.S)
                m = pattern.search(doc["body"])
                if m:
                    excerpt = " ".join(m.group(1).strip().split())[:260]
                    before = doc["body"][: m.start()]
                    pages = re.findall(r"<!-- page: (\d+) -->", before)
                    if pages:
                        page_num = int(pages[-1])
            cit = {"source_ref": ref, "doc_id": doc["id"], "excerpt": excerpt}
            if page_num is not None:
                cit["page"] = page_num
            return True, cit
    return True, {"source_ref": ref, "excerpt": ""}


def emit(payload: dict, as_json: bool, code: int = 0) -> int:
    if as_json:
        print(json.dumps(payload, indent=2, ensure_ascii=False))
    else:
        print(json.dumps(payload, indent=2, ensure_ascii=False))
    return code


def cmd_inspect(args: argparse.Namespace) -> int:
    docs = load_all_docs()
    tables = [
        json.loads(p.read_text(encoding="utf-8"))
        for p in sorted(TABLES_DIR.glob("*/datapackage.json"))
    ]
    rules = [
        json.loads(p.read_text(encoding="utf-8"))
        for p in sorted(RULES_DIR.glob("*.json"))
    ]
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
        "tables": [
            {
                "name": t["name"],
                "sheets": [r["source_sheet"] for r in t["resources"]],
            }
            for t in tables
        ],
        "rules": [{"rule_id": r["rule_id"], "title": r.get("title")} for r in rules],
    }
    return emit({"ok": True, "command": "inspect", "data": data, "citations": []}, args.json)


def cmd_get(args: argparse.Namespace) -> int:
    docs = load_all_docs()
    ref = args.ref
    if "#" in ref:
        doc_or_path, anchor = ref.split("#", 1)
    else:
        doc_or_path, anchor = ref, None

    doc = docs.get(doc_or_path)
    if not doc:
        for d in docs.values():
            if d["path"] == doc_or_path:
                doc = d
                break
    if not doc:
        return emit(
            {"ok": False, "error": {"code": "NOT_FOUND", "message": f"Document not found: {doc_or_path}"}},
            args.json,
            code=3,
        )

    if anchor and anchor not in doc["anchors"]:
        return emit(
            {"ok": False, "error": {"code": "ANCHOR_NOT_FOUND", "message": f"Anchor '{anchor}' not in {doc['id']}"}},
            args.json,
            code=3,
        )

    full_ref = f"{doc['path']}#{anchor}" if anchor else doc["path"]
    _, cit = resolve_ref(full_ref, docs)
    return emit(
        {
            "ok": True,
            "command": "get",
            "data": {"id": doc["id"], "meta": doc["meta"], "anchor": anchor, "anchors_available": doc["anchors"][:20]},
            "citations": [cit] if cit else [],
        },
        args.json,
    )


def cmd_trace(args: argparse.Namespace) -> int:
    docs = load_all_docs()
    doc = docs.get(args.doc_id)
    if not doc:
        return emit(
            {"ok": False, "error": {"code": "NOT_FOUND", "message": f"Unknown doc_id: {args.doc_id}"}},
            args.json,
            code=3,
        )
    children = [
        d["id"]
        for d in docs.values()
        if args.doc_id in d["meta"].get("parent_refs", []) or args.doc_id in d["meta"].get("supersedes", [])
    ]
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
                field = key[:-4]
                if float(payload.get(field, 0)) < float(target_val):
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
    roadmaps = []
    for p in sorted(RULES_DIR.glob("*.json")):
        data = json.loads(p.read_text(encoding="utf-8"))
        if "policies" in data:
            roadmaps.append(data)
    return roadmaps


def cmd_predict(args: argparse.Namespace) -> int:
    docs = load_all_docs()
    default_state = {
        "scope": "repo-self",
        "as_of_date": "2026-12-13",
        "has_flagged_ocr_pages": True,
        "has_broken_source_refs": False,
        "review_briefing_stale": True,
    }
    try:
        state = read_input_json(args.input, default_state)
    except json.JSONDecodeError as exc:
        return emit({"ok": False, "error": {"code": "INVALID_JSON", "message": str(exc)}}, args.json, code=2)

    predictions = []
    citations = []
    seen_refs: set[str] = set()

    for roadmap in load_policy_roadmaps():
        for pol in sorted(roadmap["policies"], key=lambda x: x["priority"]):
            cond = pol["when"]
            matched = True
            for key, expected in cond.items():
                if key == "as_of_date_gte":
                    if state.get("as_of_date", "") < expected:
                        matched = False
                        break
                elif key == "gap_indicator":
                    if expected not in state.get("gap_indicators", []):
                        matched = False
                        break
                elif state.get(key) != expected:
                    matched = False
                    break

            if matched:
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

    return emit(
        {
            "ok": True,
            "command": "predict",
            "data": {
                "scope": state.get("scope", state.get("jurisdiction", "default")),
                "as_of_date": state.get("as_of_date"),
                "next_policy_actions": predictions,
            },
            "citations": citations,
        },
        args.json,
    )


def cmd_validate(args: argparse.Namespace) -> int:
    docs = load_all_docs()
    required_fm = {"id", "type", "title", "jurisdiction", "effective_date", "status", "source_file", "source_sha256"}
    errors = []

    for doc in docs.values():
        missing = sorted(required_fm - set(doc["meta"].keys()))
        if missing:
            errors.append({"file": doc["path"], "code": "MISSING_FRONTMATTER", "missing": missing})
        src_file = doc["meta"].get("source_file")
        if src_file and not (ROOT / src_file).exists():
            errors.append({"file": doc["path"], "code": "MISSING_SOURCE_FILE", "source_file": src_file})

    checked_refs = 0
    all_rule_refs: list[str] = []
    for rule_path in sorted(RULES_DIR.glob("*.json")):
        rule = json.loads(rule_path.read_text(encoding="utf-8"))
        refs = []
        if "source_ref" in rule:
            refs.append(rule["source_ref"])
        for row in rule.get("rows", []):
            if "source_ref" in row:
                refs.append(row["source_ref"])
        for pol in rule.get("policies", []):
            refs.extend(pol.get("source_refs", []))
        all_rule_refs.extend(refs)
        for ref in refs:
            checked_refs += 1
            ok, _ = resolve_ref(ref, docs)
            if not ok:
                errors.append({"file": str(rule_path.relative_to(ROOT)), "code": "BROKEN_SOURCE_REF", "ref": ref})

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
            "data": {"docs_validated": len(docs), "source_refs_verified": checked_refs, "review_links_verified": checked_links},
            "citations": [],
        },
        args.json,
    )


def _mermaid_id(raw: str) -> str:
    return re.sub(r"[^a-zA-Z0-9_]", "_", raw)


def cmd_visualize(args: argparse.Namespace) -> int:
    docs = load_all_docs()
    roadmaps = load_policy_roadmaps()

    lines = ["flowchart LR"]
    lines.append("  subgraph Docs[\"Document Hierarchy\"]")
    for doc in docs.values():
        nid = _mermaid_id(doc["id"])
        status = doc["meta"].get("status", "")
        label = f"{doc['id']}\\n({doc['meta'].get('type', '')} | {status})"
        lines.append(f'    {nid}["{label}"]')
    lines.append("  end")

    for doc in docs.values():
        nid = _mermaid_id(doc["id"])
        for sup in doc["meta"].get("supersedes", []):
            sid = _mermaid_id(sup)
            lines.append(f'  {nid} -. "supersedes" .-> {sid}["{sup}\\n(superseded)"]')
        for par in doc["meta"].get("parent_refs", []):
            pid = _mermaid_id(par)
            lines.append(f'  {pid} --> {nid}')

    lines.append("  subgraph Policies[\"Predictive Policy Actions\"]")
    seen_edges: set[tuple[str, str]] = set()
    for roadmap in roadmaps:
        for pol in sorted(roadmap["policies"], key=lambda x: x["priority"]):
            pid = _mermaid_id(pol["policy_id"])
            urg = pol["prediction"]["urgency"]
            lines.append(f'    {pid}["P{pol["priority"]}: {pol["policy_id"]}\\n[{urg}]"]')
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
        out_path.write_text(f"# Peta Visual Regulasi & Prediksi Kebijakan\n\n```mermaid\n{mermaid_src}\n```\n", encoding="utf-8")

    if args.json:
        return emit(
            {"ok": True, "command": "visualize", "data": {"format": "mermaid", "mermaid": mermaid_src, "written_to": args.out}, "citations": []},
            True,
        )
    print(mermaid_src)
    return 0


COMMAND_SCHEMAS = {
    "inspect": {"args": [], "flags": ["--json"], "description": "Inventory canonical docs, tables, and rules."},
    "get": {"args": ["<doc-id>#<anchor>"], "flags": ["--json"], "description": "Fetch exact metadata, excerpt, and PDF page provenance."},
    "trace": {"args": ["<doc-id>"], "flags": ["--json"], "description": "Trace supersedes, parent_refs, and referenced_by graph."},
    "eval": {"args": [], "flags": ["--rule <id>", "--input <json|->", "--json"], "description": "Evaluate a decision table deterministically."},
    "predict": {"args": [], "flags": ["--input <json|->", "--json"], "description": "Predict prioritized policy actions with citations."},
    "visualize": {"args": [], "flags": ["--out <path>", "--json"], "description": "Render Mermaid hierarchy and policy-trigger graph."},
    "validate": {"args": [], "flags": ["--json"], "description": "Validate frontmatter schemas and all source_ref anchors."},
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
        "- **Visual Dependency Map (Mermaid):** [reports/visual-map.md](reports/visual-map.md)",
        "",
        "## 2. Predictive Policy Actions",
        "",
        "| Priority | Policy ID | Urgency | Action | Canonical & Physical Sources |",
        "|---|---|---|---|---|",
    ]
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

    harm_links = []
    for d in docs.values():
        if d["meta"].get("status") == "needs_harmonization":
            raw_path = d["meta"].get("source_file", "")
            raw_link = f" ([{Path(raw_path).name}]({raw_path}))" if raw_path and (ROOT / raw_path).exists() else ""
            harm_links.append(f"[{d['id']}.md]({d['path']}){raw_link}")

    lines.extend([
        "",
        "## 3. Focused Review Lane",
        f"- **Documents needing harmonization:** {', '.join(harm_links) or 'None'}",
        "",
        "## 4. Quick Verification Commands",
        "```bash",
        "./ascode validate --json",
        "./ascode predict --json",
        "./ascode get \"ascode-governance#sec-2\" --json",
        "python3 -m unittest discover -s tests -v",
        "```",
        "",
    ])
    md = "\n".join(lines)
    if args.out:
        out_path = ROOT / args.out
        out_path.write_text(md, encoding="utf-8")

    if args.json:
        return emit({"ok": True, "command": "review", "data": {"written_to": args.out, "markdown": md}, "citations": []}, True)
    print(md)
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="Agent-ready CLI for doc-as-code.")
    sub = parser.add_subparsers(dest="cmd", required=True)

    for name in ("inspect", "validate"):
        p = sub.add_parser(name)
        p.add_argument("--json", action="store_true")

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
    p_pred.add_argument("--input")
    p_pred.add_argument("--json", action="store_true")

    args = parser.parse_args()
    handlers = {
        "inspect": cmd_inspect,
        "get": cmd_get,
        "trace": cmd_trace,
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
