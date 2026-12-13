# Review Briefing (`doc-as-code`)

Single-entry, top-down human review briefing. All links use portable relative paths (`Ctrl+Click`).

## 1. Automated Status & Visual Map
- **Validated Canonical Docs:** `2` file(s) in [docs/](docs)
- **Visual Dependency Map (Mermaid):** [reports/visual-map.md](reports/visual-map.md)

## 2. Predictive Policy Actions

| Priority | Policy ID | Urgency | Action | Canonical & Physical Sources |
|---|---|---|---|---|
| P1 | `ACT-REPAIR-OCR-PAGES` | high | Render flagged pages from raw PDFs and store surgical repairs in corpus/patches/<doc-id>/page-<N>.md. | [extraction-pipeline.md#sec-2](docs/spec/extraction-pipeline.md#sec-2) ([SKILL.md](.agents/skills/doc-as-code/SKILL.md))<br>[extraction-pipeline.md#sec-3](docs/spec/extraction-pipeline.md#sec-3) |
| P2 | `ACT-FIX-UNRESOLVED-REFS` | high | Resolve every broken source_ref in rules/ against canonical <a id="..."></a> anchors in docs/. | [ascode-governance.md#sec-1](docs/spec/ascode-governance.md#sec-1) ([AGENTS.md](AGENTS.md))<br>[ascode-governance.md#sec-2](docs/spec/ascode-governance.md#sec-2) |
| P3 | `ACT-REFRESH-REVIEW-BRIEFING` | medium | Regenerate REVIEW.md and reports/visual-map.md with portable relative links and run golden tests. | [ascode-governance.md#sec-3](docs/spec/ascode-governance.md#sec-3) ([AGENTS.md](AGENTS.md)) |

## 3. Focused Review Lane
- **Documents needing harmonization:** None

## 4. Quick Verification Commands
```bash
./ascode validate --json
./ascode predict --json
./ascode get "ascode-governance#sec-2" --json
python3 -m unittest discover -s tests -v
```
