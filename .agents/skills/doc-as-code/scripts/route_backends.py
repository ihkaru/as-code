#!/usr/bin/env python3
"""Detect installed extraction/rule backends and recommend the smartest available pipeline."""

import argparse
import importlib.util
import json
import shutil


def has_pkg(name: str) -> bool:
    return importlib.util.find_spec(name) is not None


def has_bin(name: str) -> bool:
    return shutil.which(name) is not None


def detect_stack() -> dict:
    pdf_fast = "pymupdf4llm" if has_pkg("pymupdf4llm") else ("pdftotext" if has_bin("pdftotext") else "none")
    pdf_escalate = (
        "mineru" if has_pkg("magic_pdf") or has_bin("mineru")
        else ("docling" if has_pkg("docling") else "vlm_image_patch")
    )
    excel_values = (
        "fastexcel" if has_pkg("fastexcel")
        else ("python_calamine" if has_pkg("python_calamine") else "stdlib_xml")
    )
    excel_formulas = "openpyxl" if has_pkg("openpyxl") else "stdlib_xml"
    rules_engine = "zen_engine" if has_pkg("zen_engine") else "stdlib_json_eval"

    return {
        "ok": True,
        "recommended_pipeline": {
            "pdf_fast_path": pdf_fast,
            "quality_gate": "check_text_quality.py",
            "pdf_escalation": pdf_escalate,
            "excel_values": excel_values,
            "excel_formulas": excel_formulas,
            "rules_engine": rules_engine,
        },
        "available": {
            "pdftotext": has_bin("pdftotext"),
            "pdftoppm": has_bin("pdftoppm"),
            "pymupdf4llm": has_pkg("pymupdf4llm"),
            "docling": has_pkg("docling"),
            "mineru": has_pkg("magic_pdf") or has_bin("mineru"),
            "fastexcel": has_pkg("fastexcel"),
            "python_calamine": has_pkg("python_calamine"),
            "openpyxl": has_pkg("openpyxl"),
            "zen_engine": has_pkg("zen_engine"),
            "duckdb": has_pkg("duckdb") or has_bin("duckdb"),
        },
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Detect optimal available doc-as-code backends.")
    parser.add_argument("--json", action="store_true", help="Emit JSON output")
    args = parser.parse_args()

    res = detect_stack()
    if args.json:
        print(json.dumps(res, indent=2))
    else:
        p = res["recommended_pipeline"]
        print("Smart Pipeline Selection:")
        for k, v in p.items():
            print(f"  - {k}: {v}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
