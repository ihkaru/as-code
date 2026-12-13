# AGENTS.md

Repository instructions for AI coding agents and human reviewers working in `as-code`.

## Architecture
- `docs/` — Lossless canonical Markdown with YAML frontmatter, `<!-- page: N -->` markers, and `<a id="..."></a>` anchors.
- `tables/` — Extracted UTF-8 CSV sheets and Frictionless `datapackage.json` (preserving Excel formulas).
- `processes/` — State-machine business process workflows (`states[]`, `owner`, `sla_hours`, `blocking_condition`, `source_refs`).
- `rules/` — Declarative decision tables and predictive policy rules with required `source_ref`s.
- `.ascode/index.db` — Gitignored SQLite WAL + FTS5 + bitemporal graph cache for fast search and point-in-time queries.
- `reports/` — Auto-generated visual maps (`visual-map.md`).
- `REVIEW.md` — Single-entry human review briefing.

## Agent-Ready CLI (`./ascode`)
Always prefer `./ascode` over ad-hoc file grepping:
- Diagnose full environment, index, quality, gaps & hygiene: `./ascode doctor --json` (or `--fix --json` to auto-heal index/maps)
- Discover capabilities on demand: `./ascode schema --json`
- Incremental SQLite FTS5/bitemporal index & search: `./ascode index --json` and `./ascode search "<query>" --as-of YYYY-MM-DD --json`
- Detect dangling citations / external gaps: `./ascode gaps --json`
- Predict workflow blockers & next policy actions: `./ascode predict [--as-of YYYY-MM-DD] --json`
- Fetch verbatim anchor + PDF page: `./ascode get "<doc-id>#<anchor>" --json`
- Trace regulation hierarchy: `./ascode trace <doc-id> --json`
- Refresh visual map & review briefing: `./ascode visualize --out reports/visual-map.md` and `./ascode review --out REVIEW.md`

## Verification Gate
Before finishing any change to `docs/`, `tables/`, `processes/`, `rules/`, or `.agents/skills/`, run:
```bash
./ascode validate --json && python3 -m unittest discover -s tests -v
```
