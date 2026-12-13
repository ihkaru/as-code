# Review Briefing (`doc-as-code`)

Single-entry, top-down human review briefing. All links use portable relative paths (`Ctrl+Click`).

## 1. Automated Status & Visual Map
- **Validated Canonical Docs:** `2` file(s) in [docs/](docs)
- **Business Processes:** `1` workflow(s) in [processes/](processes)
- **Visual Dependency Map (Mermaid):** [reports/visual-map.md](reports/visual-map.md)

## 2. Business Process Stages

| Process | Stage | Owner | SLA (h) | Remediation Policy | Source |
|---|---|---|---:|---|---|
| `doc-as-code-lifecycle` | `1. ingest_and_clean` | Ingestion Maintainer | 1 | `-` | [extraction-pipeline.md#sec-1](docs/spec/extraction-pipeline.md#sec-1) |
| `doc-as-code-lifecycle` | `2. quality_triage` | Ingestion Maintainer | 4 | `ACT-REPAIR-OCR-PAGES` | [extraction-pipeline.md#sec-2](docs/spec/extraction-pipeline.md#sec-2), [extraction-pipeline.md#sec-3](docs/spec/extraction-pipeline.md#sec-3) |
| `doc-as-code-lifecycle` | `3. rule_and_gap_mapping` | Rule Author | 8 | `ACT-FIX-UNRESOLVED-REFS` | [ascode-governance.md#sec-2](docs/spec/ascode-governance.md#sec-2) |
| `doc-as-code-lifecycle` | `4. human_review_release` | Repository Reviewer | 2 | `ACT-REFRESH-REVIEW-BRIEFING` | [ascode-governance.md#sec-3](docs/spec/ascode-governance.md#sec-3) |

## 3. Predictive Policy Actions

| Priority | Policy ID | Urgency | Action | Canonical & Physical Sources |
|---|---|---|---|---|
| P1 | `ACT-REPAIR-OCR-PAGES` | high | Render flagged pages from raw PDFs and store surgical repairs in corpus/patches/<doc-id>/page-<N>.md. | [extraction-pipeline.md#sec-2](docs/spec/extraction-pipeline.md#sec-2) ([SKILL.md](.agents/skills/doc-as-code/SKILL.md))<br>[extraction-pipeline.md#sec-3](docs/spec/extraction-pipeline.md#sec-3) |
| P2 | `ACT-FIX-UNRESOLVED-REFS` | high | Resolve every broken source_ref in rules/ against canonical <a id="..."></a> anchors in docs/. | [ascode-governance.md#sec-1](docs/spec/ascode-governance.md#sec-1) ([AGENTS.md](AGENTS.md))<br>[ascode-governance.md#sec-2](docs/spec/ascode-governance.md#sec-2) |
| P3 | `ACT-REFRESH-REVIEW-BRIEFING` | medium | Regenerate REVIEW.md and reports/visual-map.md with portable relative links and run golden tests. | [ascode-governance.md#sec-3](docs/spec/ascode-governance.md#sec-3) ([AGENTS.md](AGENTS.md)) |

## 4. Focused Review Lane
- **Documents needing harmonization:** None

## 5. Quick Verification Commands
```bash
./ascode doctor --json
./ascode validate --json
./ascode search "bitemporal OR quality" --json
./ascode gaps --json
./ascode predict --json
python3 -m unittest discover -s tests -v
```
