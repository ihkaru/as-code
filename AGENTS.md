# AGENTS.md

Repository instructions for AI coding agents and human reviewers working in `as-code`.

## Architecture
- `corpus/raw/` — Immutable source PDFs and Excel workbooks (do not edit).
- `docs/` — Lossless canonical Markdown with YAML frontmatter, `<!-- page: N -->` markers, and `<a id="..."></a>` anchors.
- `tables/` — Extracted UTF-8 CSV sheets and Frictionless `datapackage.json` (preserving Excel formulas).
- `rules/` — Declarative decision tables and predictive policy rules with required `source_ref`s.
- `reports/` — Auto-generated visual maps (`visual-map.md`).
- `REVIEW.md` — Single-entry human review briefing.

## Agent-Ready CLI (`./ascode`)
Always prefer `./ascode` over ad-hoc file grepping when querying rules, citations, or predictions:
- Discover capabilities on demand: `./ascode schema --json`
- Validate schemas & `source_ref` integrity: `./ascode validate --json`
- Predict next policy actions: `./ascode predict --json`
- Fetch verbatim anchor + PDF page: `./ascode get "<doc-id>#<anchor>" --json`
- Trace regulation hierarchy: `./ascode trace <doc-id> --json`
- Refresh visual map & review briefing: `./ascode visualize --out reports/visual-map.md` and `./ascode review --out REVIEW.md`

## Verification Gate
Before finishing any change to `docs/`, `tables/`, or `rules/`, run:
```bash
./ascode validate --json && python3 -m unittest discover -s tests -v
```
