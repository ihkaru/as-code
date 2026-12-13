#!/usr/bin/env python3
"""Structural & evals validator for an Agent Skill directory (agentskills.io spec)."""

import argparse
import json
import re
import sys
from pathlib import Path


def parse_skill_frontmatter(text: str) -> tuple[dict, str]:
    if not text.startswith("---\n"):
        return {}, text
    end = text.find("\n---\n", 4)
    if end == -1:
        return {}, text
    block = text[4:end]
    body = text[end + 5 :]
    meta: dict[str, str] = {}
    cur_key = None
    multiline: list[str] = []

    def flush() -> None:
        nonlocal cur_key, multiline
        if cur_key is not None:
            meta[cur_key] = " ".join(multiline).strip()
            cur_key = None
            multiline = []

    for line in block.splitlines():
        if line.startswith("  ") and cur_key is not None:
            multiline.append(line.strip())
            continue
        flush()
        if ":" in line:
            k, v = line.split(":", 1)
            k = k.strip()
            v = v.strip()
            if v in (">-", "|", ">", "|-"):
                cur_key = k
                multiline = []
            else:
                meta[k] = v.strip('"').strip("'")
    flush()
    return meta, body


def validate_skill(skill_dir: Path) -> dict:
    errors: list[dict] = []
    skill_md = skill_dir / "SKILL.md"
    if not skill_md.exists():
        return {"ok": False, "errors": [{"code": "MISSING_SKILL_MD", "path": str(skill_md)}]}

    text = skill_md.read_text(encoding="utf-8")
    lines_count = len(text.splitlines())
    if lines_count > 500:
        errors.append({"code": "SKILL_TOO_LONG", "lines": lines_count, "max_lines": 500})

    meta, body = parse_skill_frontmatter(text)
    name = meta.get("name", "")
    desc = meta.get("description", "")

    if not re.match(r"^[a-z0-9][a-z0-9-]{0,63}$", name):
        errors.append({"code": "INVALID_SKILL_NAME", "name": name})
    if name != skill_dir.name:
        errors.append({"code": "NAME_DIR_MISMATCH", "name": name, "dir": skill_dir.name})
    if not desc or len(desc) > 1024:
        errors.append({"code": "INVALID_DESCRIPTION_LENGTH", "length": len(desc)})
    if "not use" not in desc.lower() and "do not" not in desc.lower():
        errors.append({"code": "MISSING_NEGATIVE_TRIGGERS", "message": "Description should state when NOT to use the skill."})

    # Verify all relative markdown links inside SKILL.md and references/*.md
    md_files = [skill_md] + sorted((skill_dir / "references").glob("*.md"))
    links_checked = 0
    for md in md_files:
        content = md.read_text(encoding="utf-8")
        # Strip fenced code blocks and inline code spans so illustrative examples aren't treated as live links
        stripped = re.sub(r"```.*?```", "", content, flags=re.S)
        stripped = re.sub(r"`[^`]+`", "", stripped)
        for _, target in re.findall(r"\[([^\]]+)\]\(([^)]+)\)", stripped):
            if target.startswith(("http://", "https://", "#")):
                continue
            links_checked += 1
            path_part = target.split("#", 1)[0]
            resolved = (md.parent / path_part).resolve()
            if not resolved.exists():
                errors.append({"code": "BROKEN_SKILL_LINK", "file": str(md), "target": target})

    # Validate evals/evals.json if present
    evals_path = skill_dir / "evals" / "evals.json"
    eval_stats = {}
    if evals_path.exists():
        evals = json.loads(evals_path.read_text(encoding="utf-8"))
        pos = evals.get("trigger_evals", {}).get("positive", [])
        neg = evals.get("trigger_evals", {}).get("negative", [])
        beh = evals.get("evals", [])
        if not pos or not neg:
            errors.append({"code": "INCOMPLETE_TRIGGER_EVALS", "positive": len(pos), "negative": len(neg)})
        eval_stats = {"positive_triggers": len(pos), "negative_triggers": len(neg), "behavioral_evals": len(beh)}
    else:
        errors.append({"code": "MISSING_EVALS_JSON", "path": str(evals_path)})

    return {
        "ok": len(errors) == 0,
        "skill": name,
        "lines": lines_count,
        "description_length": len(desc),
        "links_checked": links_checked,
        "evals": eval_stats,
        "errors": errors,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Validate Agent Skill structure and evals.")
    parser.add_argument("skill_dir", type=Path, help="Path to skill directory")
    parser.add_argument("--json", action="store_true", help="Emit JSON output")
    args = parser.parse_args()

    res = validate_skill(args.skill_dir)
    if args.json:
        print(json.dumps(res, indent=2))
    else:
        print(f"Skill '{res.get('skill', args.skill_dir.name)}': {'OK' if res['ok'] else 'FAILED'} ({len(res['errors'])} errors)")
    return 0 if res["ok"] else 2


if __name__ == "__main__":
    raise SystemExit(main())
