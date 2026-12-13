#!/usr/bin/env python3
"""Golden scenario tests for domain-agnostic doc-as-code CLI and self-mapped specs."""

import json
import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CLI = [sys.executable, str(ROOT / "scripts" / "ascode.py")]


def run_cli(*args: str, stdin_data: dict | None = None) -> tuple[int, dict]:
    proc = subprocess.run(
        [*CLI, *args],
        input=json.dumps(stdin_data) if stdin_data is not None else None,
        capture_output=True,
        text=True,
    )
    return proc.returncode, json.loads(proc.stdout)


class TestAsCodeCLI(unittest.TestCase):
    def test_validate_self_mapped_docs_and_refs(self) -> None:
        code, res = run_cli("validate", "--json")
        self.assertEqual(code, 0)
        self.assertTrue(res["ok"])
        self.assertEqual(res["data"]["docs_validated"], 2)
        self.assertGreaterEqual(res["data"]["source_refs_verified"], 10)

    def test_trace_self_mapped_hierarchy(self) -> None:
        code, res = run_cli("trace", "ascode-governance", "--json")
        self.assertEqual(code, 0)
        self.assertIn("extraction-pipeline", res["data"]["referenced_by"])

    def test_get_verbatim_anchor(self) -> None:
        code, res = run_cli("get", "ascode-governance#sec-2", "--json")
        self.assertEqual(code, 0)
        self.assertEqual(res["data"]["anchor"], "sec-2")
        self.assertEqual(res["citations"][0]["page"], 1)
        self.assertIn("source_ref", res["citations"][0]["excerpt"])

    def test_eval_quality_gate_boundaries(self) -> None:
        cases = [
            (95, "clean"),
            (72, "needs_repair"),
            (40, "escalate_vlm"),
        ]
        for score, expected in cases:
            code, res = run_cli("eval", "--rule", "quality-gate", "--input", "-", "--json", stdin_data={"quality_score": score})
            self.assertEqual(code, 0)
            self.assertEqual(res["data"]["status"], expected)
            self.assertTrue(len(res["citations"]) >= 1)

    def test_predict_repo_readiness_default(self) -> None:
        code, res = run_cli("predict", "--json")
        self.assertEqual(code, 0)
        actions = [a["policy_id"] for a in res["data"]["next_policy_actions"]]
        self.assertEqual(actions, ["ACT-REPAIR-OCR-PAGES", "ACT-REFRESH-REVIEW-BRIEFING"])
        self.assertGreaterEqual(len(res["citations"]), 2)

    def test_predict_counterfactual_clean_repo(self) -> None:
        state = {
            "scope": "repo-self",
            "as_of_date": "2026-12-13",
            "has_flagged_ocr_pages": False,
            "has_broken_source_refs": False,
            "review_briefing_stale": False,
        }
        code, res = run_cli("predict", "--input", "-", "--json", stdin_data=state)
        self.assertEqual(code, 0)
        self.assertEqual(res["data"]["next_policy_actions"], [])

    def test_visualize_schema_and_review(self) -> None:
        code_vis, res_vis = run_cli("visualize", "--json")
        self.assertEqual(code_vis, 0)
        self.assertIn("ascode_governance", res_vis["data"]["mermaid"])
        self.assertIn("ACT_REPAIR_OCR_PAGES", res_vis["data"]["mermaid"])

        code_sch, res_sch = run_cli("schema", "predict", "--json")
        self.assertEqual(code_sch, 0)
        self.assertIn("predict", res_sch["data"])

        code_rev, res_rev = run_cli("review", "--json")
        self.assertEqual(code_rev, 0)
        self.assertIn("ACT-REPAIR-OCR-PAGES", res_rev["data"]["markdown"])
        self.assertIn("docs/spec/extraction-pipeline.md#sec-2", res_rev["data"]["markdown"])


if __name__ == "__main__":
    unittest.main()
