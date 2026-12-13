#!/usr/bin/env python3
"""Domain-agnostic OCR/PDF-to-Markdown quality gate (zero external dependencies)."""

import argparse
import json
import re
import sys
from pathlib import Path

OCR_ANOMALY_PATTERNS = [
    re.compile(r"\b[A-Za-z]*[0-9]+[A-Za-z]+[A-Za-z0-9]*\b"),   # digit-letter mix like 1'ingkat, l2l, 2O
    re.compile(r"\b[A-Za-z]+['`][A-Za-z]+\b"),                  # stray apostrophe inside word
    re.compile(r"\b(?:rn[aeiou]|mern[bcdfghjklmnpqrstvwxyz])", re.I),  # OCR rn->m confusion without false-positives on English 'patterns'/'government'
    re.compile(r"[\ufffd\x00-\x08\x0b\x0c\x0e-\x1f]"),         # replacement / control chars
    re.compile(r"(.)\1{4,}"),                                   # 5+ repeated chars
]

IGNORE_MIXED_TOKEN = re.compile(
    r"^(?:pasal-\d+|bab-[ivx]+|uu-\d+|pp-\d+|sk-\d+|l\d+-\d+|\d+(?:st|nd|rd|th|[hm]|kb|mb|gb|mib|ms|kg|cm|mm|km|ha|hz))$",
    re.I,
)
FORM_FILL_RULE = re.compile(r"[._…]{5,}")


def score_page(text: str) -> dict:
    # Mask intentional form fill-in lines (____, ....., ………) before checking repetition loops
    eval_text = FORM_FILL_RULE.sub(" ", text)
    total_chars = max(1, len(eval_text))
    non_ascii_weird = sum(1 for ch in eval_text if ord(ch) == 0xFFFD or (ord(ch) < 32 and ch not in "\n\r\t"))
    punct_chars = sum(1 for ch in eval_text if ch in "~|^`\\")
    alnum_chars = sum(1 for ch in eval_text if ch.isalnum())

    anomalies = []
    for pat in OCR_ANOMALY_PATTERNS:
        for m in pat.finditer(eval_text):
            tok = m.group(0)
            if not IGNORE_MIXED_TOKEN.match(tok):
                anomalies.append(tok)

    lines = [ln for ln in eval_text.splitlines() if ln.strip()]
    excessive_pad_lines = sum(1 for ln in lines if "     " in ln)
    pad_ratio = excessive_pad_lines / max(1, len(lines))
    noise_ratio = (non_ascii_weird + punct_chars) / total_chars
    alnum_ratio = alnum_chars / total_chars

    penalty = min(60, len(anomalies) * 4) + int(noise_ratio * 200) + int(pad_ratio * 25)
    if alnum_ratio < 0.45 and total_chars > 100:
        penalty += 15
    score = max(0, 100 - penalty)

    status = "clean" if score >= 85 else ("needs_repair" if score >= 60 else "escalate_vlm")
    return {
        "score": score,
        "status": status,
        "anomaly_count": len(anomalies),
        "anomaly_samples": list(dict.fromkeys(anomalies))[:8],
        "noise_ratio": round(noise_ratio, 4),
        "excessive_pad_ratio": round(pad_ratio, 3),
    }


def check_file(md_path: Path) -> dict:
    raw = md_path.read_text(encoding="utf-8")
    chunks = re.split(r"<!-- page: (\d+) -->", raw)
    pages = []
    page_scores = []
    if len(chunks) > 1:
        for i in range(1, len(chunks), 2):
            pnum = int(chunks[i])
            ptext = chunks[i + 1] if i + 1 < len(chunks) else ""
            res = score_page(ptext)
            page_scores.append(res["score"])
            if res["status"] != "clean":
                pages.append({"page": pnum, **res})
        total_pages = (len(chunks) - 1) // 2
    else:
        res = score_page(raw)
        page_scores.append(res["score"])
        total_pages = 1
        if res["status"] != "clean":
            pages.append({"page": 1, **res})

    avg_score = round(sum(page_scores) / max(1, len(page_scores)))
    overall_status = "clean" if avg_score >= 85 and not pages else ("needs_repair" if avg_score >= 60 else "escalate_vlm")
    return {
        "file": str(md_path),
        "total_pages": total_pages,
        "overall_score": avg_score,
        "overall_status": overall_status,
        "flagged_pages_count": len(pages),
        "flagged_pages": pages[:15],
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Check OCR/extraction quality of Markdown files.")
    parser.add_argument("path", type=Path, help="Markdown file or directory")
    parser.add_argument("--json", action="store_true", help="Emit JSON output")
    args = parser.parse_args()

    if not args.path.exists():
        err = {"ok": False, "error": {"code": "NOT_FOUND", "message": f"Path not found: {args.path}"}}
        print(json.dumps(err, indent=2) if args.json else err["error"]["message"], file=sys.stderr)
        return 1

    targets = [args.path] if args.path.is_file() else sorted(args.path.rglob("*.md"))
    reports = [check_file(p) for p in targets]
    flagged_total = sum(r["flagged_pages_count"] for r in reports)
    payload = {"ok": True, "files_checked": len(reports), "flagged_pages_total": flagged_total, "reports": reports}

    if args.json:
        print(json.dumps(payload, indent=2, ensure_ascii=False))
    else:
        for r in reports:
            print(f"[{r['overall_status']}] {r['file']} (score={r['overall_score']}, flagged_pages={r['flagged_pages_count']}/{r['total_pages']})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
