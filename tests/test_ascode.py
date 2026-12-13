#!/usr/bin/env python3
"""Golden scenario tests for scalable, process-aware doc-as-code CLI and skill."""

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
    def test_validate_self_mapped_docs_processes_and_refs(self) -> None:
        code, res = run_cli("validate", "--json")
        self.assertEqual(code, 0)
        self.assertTrue(res["ok"])
        self.assertEqual(res["data"]["docs_validated"], 2)
        self.assertEqual(res["data"]["processes_validated"], 1)
        self.assertGreaterEqual(res["data"]["source_refs_verified"], 15)

    def test_incremental_sqlite_index_and_bitemporal_search(self) -> None:
        code1, res1 = run_cli("index", "--force", "--json")
        self.assertEqual(code1, 0)
        self.assertGreaterEqual(res1["data"]["total_nodes"], 6)

        # Second run must hit the mtime_ns fast-path without re-reading files
        code2, res2 = run_cli("index", "--json")
        self.assertEqual(code2, 0)
        self.assertEqual(res2["data"]["inserted"], 0)
        self.assertEqual(res2["data"]["updated"], 0)
        self.assertEqual(res2["data"]["skipped_mtime"], 2)

        # FTS5 active search
        code_s, res_s = run_cli("search", "quality", "--as-of", "2026-12-13", "--json")
        self.assertEqual(code_s, 0)
        self.assertGreaterEqual(res_s["data"]["count"], 1)

        # Point-in-time before effective_date returns 0 hits
        code_old, res_old = run_cli("search", "quality", "--as-of", "2025-01-01", "--json")
        self.assertEqual(code_old, 0)
        self.assertEqual(res_old["data"]["count"], 0)

    def test_doctor_fix_and_strict(self) -> None:
        code, res = run_cli("doctor", "--fix", "--strict", "--json")
        self.assertEqual(code, 0, res)
        self.assertEqual(res["status"], "pass")
        check_ids = {c["id"] for c in res["data"]["checks"]}
        self.assertTrue(
            {
                "python_runtime",
                "extraction_backends",
                "sqlite_index_freshness",
                "integrity_validation",
                "extraction_quality_gate",
                "corpus_completeness_gaps",
                "agent_skill_health",
                "git_hygiene",
            }.issubset(check_ids)
        )

    def test_gaps_and_trace(self) -> None:
        code_g, res_g = run_cli("gaps", "--json")
        self.assertEqual(code_g, 0)
        self.assertEqual(res_g["data"]["missing_external_docs_count"], 0)
        self.assertEqual(res_g["data"]["missing_rules_count"], 0)

        code_t, res_t = run_cli("trace", "ascode-governance", "--json")
        self.assertEqual(code_t, 0)
        self.assertIn("extraction-pipeline", res_t["data"]["referenced_by"])

    def test_get_verbatim_anchor(self) -> None:
        code, res = run_cli("get", "ascode-governance#sec-2", "--json")
        self.assertEqual(code, 0)
        self.assertEqual(res["data"]["anchor"], "sec-2")
        self.assertEqual(res["citations"][0]["page"], 1)
        self.assertIn("source_ref", res["citations"][0]["excerpt"])

    def test_eval_quality_gate_boundaries(self) -> None:
        for score, expected in [(95, "clean"), (72, "needs_repair"), (40, "escalate_vlm")]:
            code, res = run_cli("eval", "--rule", "quality-gate", "--input", "-", "--json", stdin_data={"quality_score": score})
            self.assertEqual(code, 0)
            self.assertEqual(res["data"]["status"], expected)

    def test_predict_process_and_temporal_counterfactual(self) -> None:
        code, res = run_cli("predict", "--json")
        self.assertEqual(code, 0)
        actions = [a["policy_id"] for a in res["data"]["next_policy_actions"]]
        self.assertEqual(actions, ["ACT-REPAIR-OCR-PAGES", "ACT-REFRESH-REVIEW-BRIEFING"])
        wf = res["data"]["process_workflows"][0]
        self.assertEqual(wf["current_stage"], "quality_triage")
        self.assertEqual(wf["blocked_count"], 2)

        # Counterfactual pre-effective-date
        code_old, res_old = run_cli("predict", "--as-of", "2025-01-01", "--json")
        self.assertEqual(code_old, 0)
        self.assertEqual(res_old["data"]["next_policy_actions"], [])
        self.assertEqual(res_old["data"]["process_workflows"], [])

    def test_visualize_schema_and_review(self) -> None:
        code_vis, res_vis = run_cli("visualize", "--json")
        self.assertEqual(code_vis, 0)
        mermaid = res_vis["data"]["mermaid"]
        self.assertIn("ascode_governance", mermaid)
        self.assertIn("doc_as_code_lifecycle_quality_triage", mermaid)
        self.assertIn("ACT_REPAIR_OCR_PAGES", mermaid)

        code_sch, res_sch = run_cli("schema", "search", "--json")
        self.assertEqual(code_sch, 0)
        self.assertIn("search", res_sch["data"])

        code_rev, res_rev = run_cli("review", "--json")
        self.assertEqual(code_rev, 0)
        md = res_rev["data"]["markdown"]
        self.assertIn("Tier 1 — 5-Second Executive Verdict", md)
        self.assertIn("Business Process Stages", md)
        self.assertIn("Tier 3 — Verification & Human Sign-Off", md)
        self.assertIn("docs/spec/extraction-pipeline.md#sec-2", md)

    def test_skill_validator_and_helpers(self) -> None:
        skill_dir = ROOT / ".agents" / "skills" / "doc-as-code"
        for script, arg in [
            ("validate_skill.py", str(skill_dir)),
            ("route_backends.py", None),
            ("check_text_quality.py", str(ROOT / "docs")),
        ]:
            cmd = [sys.executable, str(skill_dir / "scripts" / script)]
            if arg:
                cmd.append(arg)
            cmd.append("--json")
            proc = subprocess.run(cmd, capture_output=True, text=True)
            self.assertEqual(proc.returncode, 0, proc.stderr)
            self.assertTrue(json.loads(proc.stdout)["ok"])

    def test_reject_path_traversal_ref(self) -> None:
        code, res = run_cli("get", "../../etc/passwd", "--json")
        self.assertEqual(code, 3)
        self.assertFalse(res["ok"])

    def test_custom_root_flag(self) -> None:
        code, res = run_cli("--root", str(ROOT), "validate", "--json")
        self.assertEqual(code, 0)
        self.assertEqual(res["data"]["docs_validated"], 2)

    def test_unlinked_mention_auto_linkified_and_gated(self) -> None:
        sys.path.insert(0, str(ROOT / "scripts"))
        import ascode  # noqa: E402

        fake_docs = {
            "policy-12-2026": {"id": "policy-12-2026", "path": "docs/policy-12-2026.md", "meta": {"aliases": ["Retention Policy"]}},
        }
        pats = ascode._doc_mention_patterns(fake_docs)
        linked = ascode._linkify_mentions("Update Policy 12/2026 and Retention Policy now.", pats)
        self.assertIn("[Policy 12/2026](docs/policy-12-2026.md)", linked)
        self.assertIn("[Retention Policy](docs/policy-12-2026.md)", linked)
        self.assertEqual(ascode._find_unlinked_mentions(linked, pats), [])
        self.assertEqual(len(ascode._find_unlinked_mentions("Plain Policy 12/2026 text", pats)), 1)

    def test_quality_gate_false_positives_and_diff_guardrail(self) -> None:
        skill_scripts = ROOT / ".agents" / "skills" / "doc-as-code" / "scripts"
        sys.path.insert(0, str(skill_scripts))
        import check_text_quality  # noqa: E402
        import verify_patch_diff  # noqa: E402

        form_page = "Tahun 1439H / 2018M\nNama: ________________________\nAlamat: ......................"
        res_q = check_text_quality.score_page(form_page)
        self.assertEqual(res_q["status"], "clean")

        res_ok = verify_patch_diff.verify_patch("Tahun 2Ol9 Pasal2O9", "Tahun 2019 Pasal 209")
        self.assertTrue(res_ok["ok"])
        self.assertEqual(res_ok["dropped_numbers"], [])

        res_bad = verify_patch_diff.verify_patch("Pasal 10 tahun 2026 nilai 5000", "Completely rewritten text")
        self.assertFalse(res_bad["ok"])
        self.assertTrue(len(res_bad["dropped_numbers"]) > 0)


if __name__ == "__main__":
    unittest.main()
