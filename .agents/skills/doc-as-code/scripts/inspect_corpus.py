#!/usr/bin/env python3
"""Domain-agnostic deterministic corpus inventory helper for doc-as-code."""

import argparse
import hashlib
import json
import sys
import zipfile
import xml.etree.ElementTree as ET
from pathlib import Path


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def inspect_xlsx_sheets(path: Path) -> list[str]:
    """Read sheet names from an .xlsx archive without external dependencies."""
    try:
        with zipfile.ZipFile(path, "r") as zf:
            if "xl/workbook.xml" not in zf.namelist():
                return []
            root = ET.fromstring(zf.read("xl/workbook.xml"))
            ns = {"main": "http://schemas.openxmlformats.org/spreadsheetml/2006/main"}
            return [
                el.attrib.get("name", "")
                for el in root.findall(".//main:sheet", ns)
                if el.attrib.get("name")
            ]
    except Exception:
        return []


def classify_file(path: Path) -> str:
    """Classify file into domain-agnostic archetypes by format and generic cues."""
    ext = path.suffix.lower()
    if ext in {".xlsx", ".xls", ".csv", ".ods", ".tsv"}:
        return "tabular"
    if ext in {".json", ".yaml", ".yml", ".toml", ".xml"}:
        return "structured"
    name = path.name.lower()
    if any(k in name for k in ("policy", "statute", "law", "contract", "charter", "uu-", "pp-", "perpres-", "perda-", "perbup-", "pergub-")):
        return "normative"
    if any(k in name for k in ("sop", "guide", "guideline", "manual", "runbook", "juknis", "perban-", "permen-")):
        return "procedural"
    if any(k in name for k in ("decree", "memo", "order", "decision", "sk-", "letter", "surat", "lampiran")):
        return "directive"
    return "document"


def scan_corpus(root: Path) -> dict:
    files = []
    for p in sorted(root.rglob("*")):
        if not p.is_file():
            continue
        entry = {
            "path": str(p),
            "name": p.name,
            "ext": p.suffix.lower(),
            "size_bytes": p.stat().st_size,
            "kind": classify_file(p),
            "sha256": sha256_file(p),
        }
        if p.suffix.lower() == ".xlsx":
            entry["sheets"] = inspect_xlsx_sheets(p)
        files.append(entry)
    return {"ok": True, "root": str(root), "count": len(files), "files": files}


def main() -> int:
    parser = argparse.ArgumentParser(description="Inspect raw corpus files.")
    parser.add_argument("path", type=Path, help="Directory to scan")
    parser.add_argument("--json", action="store_true", help="Emit JSON output")
    args = parser.parse_args()

    if not args.path.exists():
        err = {"ok": False, "error": {"code": "NOT_FOUND", "message": f"Path not found: {args.path}"}}
        print(json.dumps(err, indent=2) if args.json else err["error"]["message"], file=sys.stderr)
        return 1

    result = scan_corpus(args.path)
    if args.json:
        print(json.dumps(result, indent=2))
    else:
        print(f"Found {result['count']} files in {result['root']}:")
        for f in result["files"]:
            extra = f" (sheets: {', '.join(f['sheets'])})" if "sheets" in f else ""
            print(f"  - [{f['kind']}] {f['path']} ({f['size_bytes']} B){extra}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
