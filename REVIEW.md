# Review Briefing (`doc-as-code`)

3-Tier Progressive Disclosure briefing for human audit. All links use portable relative paths (`Ctrl+Click`).

## Tier 1 — 5-Second Executive Verdict

| Metric | Value |
|---|---|
| **Verdict** | **READY FOR FAST SIGN-OFF** |
| **Fast Lane (Auto-Passed)** | `2/2` clean canonical docs, `1` process(es), `0` table package(s) |
| **Focused Review Queue** | `0` doc(s) w/ flagged OCR pages (`0` pages), `0` harmonization doc(s), `0` external gap(s) |
| **Visual Map** | [reports/visual-map.md](reports/visual-map.md) |
| **Corpus Manifest** | [corpus/MANIFEST.md](corpus/MANIFEST.md) |

## Tier 2 — Processes, Policy Predictions & Exceptions

### Business Process Stages

| Process | Stage | Owner | SLA (h) | Remediation Policy | Source |
|---|---|---|---:|---|---|
| `doc-as-code-lifecycle` | `1. ingest_and_clean` | Ingestion Maintainer | 1 | `-` | [extraction-pipeline.md#sec-1](docs/spec/extraction-pipeline.md#sec-1) |
| `doc-as-code-lifecycle` | `2. quality_triage` | Ingestion Maintainer | 4 | `ACT-REPAIR-OCR-PAGES` | [extraction-pipeline.md#sec-2](docs/spec/extraction-pipeline.md#sec-2), [extraction-pipeline.md#sec-3](docs/spec/extraction-pipeline.md#sec-3) |
| `doc-as-code-lifecycle` | `3. rule_and_gap_mapping` | Rule Author | 8 | `ACT-FIX-UNRESOLVED-REFS` | [ascode-governance.md#sec-2](docs/spec/ascode-governance.md#sec-2) |
| `doc-as-code-lifecycle` | `4. human_review_release` | Repository Reviewer | 2 | `ACT-REFRESH-REVIEW-BRIEFING` | [ascode-governance.md#sec-3](docs/spec/ascode-governance.md#sec-3) |

### Predictive Policy Actions

| Priority | Policy ID | Urgency | Action | Canonical & Physical Sources |
|---|---|---|---|---|
| P1 | `ACT-REPAIR-OCR-PAGES` | high | Render flagged pages from raw PDFs and store surgical repairs in corpus/patches/<doc-id>/page-<N>.md. | [extraction-pipeline.md#sec-2](docs/spec/extraction-pipeline.md#sec-2) ([SKILL.md](.agents/skills/doc-as-code/SKILL.md))<br>[extraction-pipeline.md#sec-3](docs/spec/extraction-pipeline.md#sec-3) |
| P2 | `ACT-FIX-UNRESOLVED-REFS` | high | Resolve every broken source_ref in rules/ against canonical <a id="..."></a> anchors in docs/. | [ascode-governance.md#sec-1](docs/spec/ascode-governance.md#sec-1) ([AGENTS.md](AGENTS.md))<br>[ascode-governance.md#sec-2](docs/spec/ascode-governance.md#sec-2) |
| P3 | `ACT-REFRESH-REVIEW-BRIEFING` | medium | Regenerate REVIEW.md and reports/visual-map.md with portable relative links and run golden tests. | [ascode-governance.md#sec-3](docs/spec/ascode-governance.md#sec-3) ([AGENTS.md](AGENTS.md)) |

<details>
<summary><strong>Focused Exception Details (OCR Pages, Harmonization, Spreadsheets & Gaps)</strong></summary>

- **Needs Harmonization:** None
- **Spreadsheets:** None
- **Flagged OCR Pages:** None (`0` pages flagged)
- **Dangling External Refs:** None

</details>

## Tier 3 — Verification & Human Sign-Off

```bash
./ascode doctor --strict --json
./ascode search "Repository" --json
./ascode get "ascode-governance#sec-1" --json
./ascode gaps --json
./ascode predict --json
python3 -m unittest discover -s tests -v
```

| Reviewer | Date | Decision | Scope / Waiver Notes |
|---|---|---|---|
| _pending_ | _YYYY-MM-DD_ | `Pending` / `Approved` / `Approved with Waiver` | _Notes or temporary warning waivers_ |
