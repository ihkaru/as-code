#!/usr/bin/env python3
"""Pass 4 Diff-Based & Numeric Preservation Guardrail for OCR/VLM patch overlays."""

import argparse
import difflib
import json
import re
import sys
from pathlib import Path


def _norm_ocr_digits(tok: str) -> str:
    return tok.translate(str.maketrans({"O": "0", "o": "0", "I": "1", "l": "1", "L": "1"}))


def _extract_numbers(text: str) -> list[str]:
    return [_norm_ocr_digits(m.group(0)) for m in re.finditer(r"\b[0-9][0-9OoIlL.,/-]*\b", text)]


def verify_patch(raw_text: str, patched_text: str, max_change_ratio: float = 0.45) -> dict:
    raw_norm = " ".join(raw_text.split())
    patch_norm = " ".join(patched_text.split())
    similarity = difflib.SequenceMatcher(None, raw_norm, patch_norm).ratio()
    change_ratio = round(1.0 - similarity, 4)

    raw_nums = set(_extract_numbers(raw_text))
    patch_nums = set(_extract_numbers(patched_text))
    added_nums = sorted(patch_nums - raw_nums)
    dropped_nums = sorted(raw_nums - patch_nums)

    warnings = []
    if change_ratio > max_change_ratio:
        warnings.append(f"High edit distance ({change_ratio} > {max_change_ratio}); verify against source image.")
    if dropped_nums:
        warnings.append(f"Numbers present in raw text were altered/dropped: {dropped_nums[:8]}")

    ok = change_ratio <= max_change_ratio
    return {
        "ok": ok,
        "similarity": round(similarity, 4),
        "change_ratio": change_ratio,
        "max_change_ratio": max_change_ratio,
        "added_numbers": added_nums[:10],
        "dropped_numbers": dropped_nums[:10],
        "warnings": warnings,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Verify OCR/VLM patch diff and numeric integrity.")
    parser.add_argument("raw_file", type=Path, help="Raw extracted page/text file")
    parser.add_argument("patch_file", type=Path, help="Repaired patch file")
    parser.add_argument("--max-change-ratio", type=float, default=0.45)
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()

    for p in (args.raw_file, args.patch_file):
        if not p.exists():
            err = {"ok": False, "error": {"code": "NOT_FOUND", "message": f"Missing file: {p}"}}
            print(json.dumps(err, indent=2) if args.json else err["error"]["message"], file=sys.stderr)
            return 1

    res = verify_patch(
        args.raw_file.read_text(encoding="utf-8"),
        args.patch_file.read_text(encoding="utf-8"),
        max_change_ratio=args.max_change_ratio,
    )
    if args.json:
        print(json.dumps(res, indent=2))
    else:
        print(f"Patch check: ok={res['ok']} similarity={res['similarity']} warnings={len(res['warnings'])}")
    return 0 if res["ok"] else 2


if __name__ == "__main__":
    raise SystemExit(main())
