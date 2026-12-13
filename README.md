# as-code

> **Turn unstructured regulations, SOPs, decrees, and spreadsheets into deterministic, citation-backed predictions—without losing a single detail.**

[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)
[![Python 3.10+](https://img.shields.io/badge/Python-3.10%2B-3776AB.svg)](https://www.python.org/)
[![Agent Ready](https://img.shields.io/badge/Agent--Ready-CLI%20%2B%20SKILL.md-10B981.svg)](AGENTS.md)

Unstructured PDFs, scanned decrees, and formula-heavy Excel workbooks make policy impact hard to trace and slow to predict. **`as-code`** (`doc-as-code`) is a domain-agnostic framework, **Agent Skill**, and **zero-dependency CLI** that maps heterogeneous documents into version-controlled Markdown, structured tables, and executable rules so humans and AI agents can **predict what action or policy applies next in milliseconds—with verbatim clause and page citations**.

---

## How It Works (In Action)

```mermaid
flowchart LR
  Raw["Heterogeneous Corpus<br/>(Laws, SOPs, Decrees, XLSX)"] --> Router["Smart Tiered Extraction<br/>(Fast-Path + Formula XML)"]
  Router --> Gate{"Unsupervised<br/>Quality Gate"}
  Gate -- "clean (>=85)" --> Docs["docs/<br/>Canonical MD + Anchors"]
  Gate -- "flagged (<85)" --> Patch["corpus/patches/<br/>Surgical VLM Overlay"] --> Docs
  Router --> Tables["tables/<br/>CSV + datapackage.json"]
  Docs --> Index[(".ascode/index.db<br/>SQLite FTS5 + Bitemporal")]
  Docs --> Proc["processes/<br/>State-Machine Workflows"]
  Tables --> Rules["rules/<br/>Decision Tables & Roadmaps"]
  Proc --> Rules
  Index --> CLI["./ascode CLI<br/>predict · search · gaps · get"]
  Rules --> CLI
  CLI --> Review["REVIEW.md & visual-map.md<br/>(Top-Down Human Audit)"]
```

### Real Output: `./ascode predict --json`

Instead of guessing from raw prose, querying current state returns **prioritized next actions** grounded in verifiable `source_refs` and page numbers:

```json
{
  "ok": true,
  "command": "predict",
  "data": {
    "scope": "repo-self",
    "as_of_date": "2026-12-13",
    "next_policy_actions": [
      {
        "policy_id": "ACT-REPAIR-OCR-PAGES",
        "priority": 1,
        "urgency": "high",
        "action": "Render flagged pages from raw PDFs and store surgical repairs in corpus/patches/<doc-id>/page-<N>.md.",
        "owner": "Ingestion Maintainer",
        "source_refs": [
          "docs/spec/extraction-pipeline.md#sec-2",
          "docs/spec/extraction-pipeline.md#sec-3"
        ]
      }
    ]
  },
  "citations": [
    {
      "source_ref": "docs/spec/extraction-pipeline.md#sec-2",
      "doc_id": "extraction-pipeline",
      "excerpt": "Score each extracted page from 0 to 100 using noise ratio, OCR anomaly density, and whitespace bloat...",
      "page": 1
    }
  ]
}
```

---

## Core Capabilities

| Challenge | How `as-code` Solves It | Artifact |
|---|---|---|
| **Loss of legal/procedural detail** | Preserves exact wording, `<!-- page: N -->` provenance, and `<a id="..."></a>` anchors | [`docs/`](docs/spec/ascode-governance.md) |
| **OCR typos & broken scans** | Fast-path + unsupervised quality gate (`~144 ms / 236 pages`) flags only bad pages for surgical `corpus/patches/` | [`check_text_quality.py`](.agents/skills/doc-as-code/scripts/check_text_quality.py) |
| **Hidden Excel formulas** | Extracts clean UTF-8 CSVs alongside Frictionless `datapackage.json` preserving `Sheet!Cell` formulas | [`tables/`](.agents/skills/doc-as-code/references/format-spec.md) |
| **Complex multi-step workflows** | Models end-to-end business processes (`processes/`) with owners, SLAs, and blocking conditions | [`doc-lifecycle.json`](processes/doc-lifecycle.json) |
| **Scaling to 1,000+ docs** | Incremental SHA-256 SQLite WAL + FTS5 + bitemporal index (`--as-of YYYY-MM-DD`) | [`./ascode index` / `search`](scripts/ascode.py) |
| **Missing / external references** | Detects dangling `parent_refs` & `supersedes` (`gaps`) to guide controlled web discovery | [`./ascode gaps`](scripts/ascode.py) |
| **Slow policy/impact prediction** | Combines active workflow states (`processes/`) + rules (`rules/`) with mandatory `source_ref`s | [`repo-readiness-roadmap.json`](rules/repo-readiness-roadmap.json) |
| **Hard-to-audit changes** | Auto-generated Mermaid dependency maps + single-page `REVIEW.md` with portable relative links | [`REVIEW.md`](REVIEW.md), [`visual-map.md`](reports/visual-map.md) |
| **AI agent context bloat** | `./ascode schema --json` progressive introspection + domain-agnostic `SKILL.md` | [`AGENTS.md`](AGENTS.md), [`SKILL.md`](.agents/skills/doc-as-code/SKILL.md) |

---

## Self-Hosted by Design

Before mapping any external corpus, **`as-code` maps itself**:
- Its own governance & extraction rules live in [`docs/spec/ascode-governance.md`](docs/spec/ascode-governance.md) and [`docs/spec/extraction-pipeline.md`](docs/spec/extraction-pipeline.md).
- Its own quality thresholds and readiness rules live in [`rules/quality-gate.json`](rules/quality-gate.json) and [`rules/repo-readiness-roadmap.json`](rules/repo-readiness-roadmap.json).
- Local domain corpora (`corpus/raw/`, `corpus/patches/`, `sandbox/`) are **gitignored by default** so private or domain-specific files never leak into the framework repository.

---

## Quickstart

Requires **Python 3.10+** (zero external `pip` dependencies for the core CLI, quality gate, and tests).

```bash
# 0. Run full diagnostics & auto-heal stale index/maps
./ascode doctor --fix --json

# 1. Discover CLI capabilities on demand (progressive disclosure)
./ascode schema --json

# 2. Validate frontmatter, source files, anchor refs, and REVIEW.md links
./ascode validate --json

# 3. Build incremental SQLite FTS5/bitemporal index & search point-in-time
./ascode index --json
./ascode search "bitemporal OR quality" --as-of 2026-12-13 --json

# 4. Detect dangling citations / missing external sources
./ascode gaps --json

# 5. Predict current workflow blockers & prioritized next actions
./ascode predict --json

# 4. Evaluate a decision table deterministically
./ascode eval --rule quality-gate --input '{"quality_score": 72}' --json

# 5. Fetch a verbatim section + page provenance, or trace document hierarchy
./ascode get "ascode-governance#sec-2" --json
./ascode trace ascode-governance --json

# 6. Refresh visual dependency map & single-entry human review briefing
./ascode visualize --out reports/visual-map.md
./ascode review --out REVIEW.md

# 7. Run golden scenario tests
python3 -m unittest discover -s tests -v
```

### Mapping Your Own Documents

```bash
# 1. Detect the smartest available extraction/rule backends on your machine
python3 .agents/skills/doc-as-code/scripts/route_backends.py --json

# 2. Inventory & classify raw files (PDF, DOCX, XLSX, CSV)
python3 .agents/skills/doc-as-code/scripts/inspect_corpus.py path/to/raw --json

# 3. Gate extracted Markdown pages for OCR/layout anomalies before mapping rules
python3 .agents/skills/doc-as-code/scripts/check_text_quality.py docs --json
```

---

## Performance & Scaling Architecture

- **Zero-Dependency Fast Core:** The CLI runs on pure Python stdlib with an embedded **SQLite WAL + FTS5 + bitemporal index** (`.ascode/index.db`). An `os.scandir()` + `(mtime_ns, size_bytes)` cache skips unchanged files completely without re-reading or re-hashing, keeping `search`, `get`, `trace`, and `predict` in the ~80–90 ms range (including Python interpreter startup).
- **Scaling to 10,000+ Docs / Heavy Scans:** Upgrade extraction backends progressively via `route_backends.py` (`PyMuPDF4LLM`, `Docling`, `MinerU`, `fastexcel`/`calamine`, GoRules `zen-engine`). For sub-5 ms CLI startup at massive scale, the SQLite schema (`file_cache`, `doc_nodes`, `doc_edges`, `doc_fts`) maps 1:1 to a native Rust binary (`clap` + `rusqlite` + `jwalk`/`rayon`).

---

## For Humans vs. For AI Agents

- **Human Reviewers:** Start at **[REVIEW.md](REVIEW.md)** for a top-down, `Ctrl+Click` audit briefing linking directly to visual maps, policy predictions, and canonical sources.
- **AI Coding Agents:** Read **[AGENTS.md](AGENTS.md)** and load the **[`doc-as-code`](.agents/skills/doc-as-code/SKILL.md)** skill for behavioral rules, SOTA backend selection ([tooling-stack.md](.agents/skills/doc-as-code/references/tooling-stack.md)), and verification gates.

## License

[MIT](LICENSE)
