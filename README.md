# as-code

> **Lossless Document-to-Code (`doc-as-code`)** — A domain-agnostic framework, Agent Skill, and agent-ready CLI for mapping heterogeneous, non-standardized documents (laws, technical guidelines, decrees, SOPs, and Excel workbooks) into version-controlled Markdown, structured tables, executable rules, and visual maps without losing critical details.

[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)

## Self-Hosted by Design

Before mapping any external corpus, **`as-code` maps itself**:
- Its own governance & traceability specification lives in [`docs/spec/ascode-governance.md`](docs/spec/ascode-governance.md) and [`docs/spec/extraction-pipeline.md`](docs/spec/extraction-pipeline.md).
- Its own quality gate and repository readiness rules live in [`rules/quality-gate.json`](rules/quality-gate.json) and [`rules/repo-readiness-roadmap.json`](rules/repo-readiness-roadmap.json).
- Its own visual dependency map and human review briefing are generated from those specs into [`reports/visual-map.md`](reports/visual-map.md) and [`REVIEW.md`](REVIEW.md).

Local raw corpora (`corpus/raw/`, `corpus/patches/`, `sandbox/`) are **gitignored by default** so domain-specific or sensitive files never leak into the framework repository.

---

## Core Architecture

1. **Lossless Canonical Layer (`docs/`):** Source documents represented as Markdown + YAML frontmatter with `<!-- page: N -->` provenance and stable `<a id="..."></a>` anchors. Scanned pages failing the quality gate are repaired via surgical VLM/OCR patch overlays (`corpus/patches/<doc-id>/page-<N>.md`) while keeping `corpus/raw/` immutable.
2. **Tabular Layer (`tables/`):** Spreadsheets decomposed into UTF-8 CSVs + Frictionless `datapackage.json` descriptors preserving cell formulas (`Sheet!Cell`).
3. **Executable & Predictive Rules (`rules/`):** Declarative DMN-style decision tables (`eval`) and forward-looking policy/action rules (`predict`) where every rule carries verifiable `source_ref` citations.
4. **Agent-Ready CLI (`./ascode`):** Zero-dependency Python CLI supporting `--json`, `schema` introspection (progressive disclosure), `predict`, `eval`, `trace`, `get`, `visualize`, `review`, and `validate`.
5. **Domain-Agnostic Agent Skill (`.agents/skills/doc-as-code/`):** Reusable skill package for AI coding agents (`SKILL.md`, `references/`, `inspect_corpus.py`, `check_text_quality.py`).

---

## Repository Layout

```text
.
├── ascode                          # Executable agent-ready CLI entrypoint
├── AGENTS.md                       # Behavioral instructions for AI coding agents
├── REVIEW.md                       # Single-entry human review briefing (relative links)
├── .agents/skills/doc-as-code/     # Domain-agnostic Agent Skill (SKILL.md + scripts + refs)
├── docs/spec/                      # Self-mapped canonical specs (add your domain docs under docs/)
├── rules/                          # Decision tables & predictive action rules
├── tables/                         # Extracted CSVs + Frictionless datapackage.json
├── reports/visual-map.md           # Auto-generated Mermaid hierarchy & policy-trigger map
├── scripts/                        # Extraction, CLI implementation, and CI workflow template
└── tests/                          # Golden scenario test suite
```

---

## Quickstart

Requires **Python 3.10+** (zero external pip dependencies for core CLI, quality gate, and tests; `pdftotext` when extracting local PDFs).

```bash
# 1. Discover CLI capabilities on demand
./ascode schema --json

# 2. Validate frontmatter, physical source files, anchor refs, and REVIEW.md links
./ascode validate --json

# 3. Evaluate a decision table (e.g., quality-gate)
./ascode eval --rule quality-gate --input '{"quality_score": 72}' --json

# 4. Predict prioritized next actions with verbatim citations & page numbers
./ascode predict --json

# 5. Fetch a verbatim section + page provenance
./ascode get "ascode-governance#sec-2" --json

# 6. Trace document hierarchy
./ascode trace ascode-governance --json

# 7. Refresh visual map & human review briefing
./ascode visualize --out reports/visual-map.md
./ascode review --out REVIEW.md
```

### Mapping Your Own Documents

```bash
# 1. Inventory & classify your raw directory (PDF, DOCX, XLSX, CSV)
python3 .agents/skills/doc-as-code/scripts/inspect_corpus.py path/to/raw --json

# 2. Run unsupervised OCR/extraction quality gate on extracted Markdown
python3 .agents/skills/doc-as-code/scripts/check_text_quality.py docs --json

# 3. Run golden scenario test suite
python3 -m unittest discover -s tests -v
```

---

## Human Review Entry Point

Open **[REVIEW.md](REVIEW.md)** for a single-page, top-down audit briefing with portable relative links to canonical Markdown anchors and source files.

## License

[MIT](LICENSE)
