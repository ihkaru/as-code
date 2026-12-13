---
name: doc-as-code
description: >-
  Maps heterogeneous, non-standardized documents (regulations, policies, SOPs,
  technical guidelines, decrees, contracts, and spreadsheets) into lossless,
  version-controlled as-code representations with deterministic rules, visual
  maps, and agent-ready CLI contracts. Use when converting, structuring,
  auditing, predicting policy/rule impacts, or building CLI/agent tooling over
  unstructured or tabular documents. Do NOT use for simple PDF merge/split,
  form filling, or general coding unrelated to document-to-code mapping.
license: MIT
compatibility: Python 3.10+; optional pdftotext/pdftoppm, Docling, MinerU, fastexcel, or zen-engine.
---

# Document-to-Code (`doc-as-code`)

Transforms heterogeneous, non-standardized documents into a **lossless, verifiable, and predictive as-code** repository for both humans and autonomous agents.

## Core Principles

1. **Lossless Canonical Source:** Preserve original wording, native section numbering, and spreadsheet formulas. Every addressable unit gets a stable anchor ID.
2. **Bidirectional Traceability:** Every executable rule, decision table, or prediction MUST include `source_ref` pointing back to its canonical anchor.
3. **Strict Separation of Layers:**
   - `docs/` — Canonical Markdown + YAML frontmatter (human & LLM readable).
   - `tables/` — Extracted CSV/JSON + Frictionless/LinkML schema (preserving formulas & multi-row headers).
   - `processes/` — State-machine business process workflows (`states[]`, `owner`, `sla_hours`, `blocking_condition`, `source_refs`).
   - `rules/` — Declarative rules / DMN-style decision tables (`source_ref` required).
   - `tests/` — Golden scenario tests verifying rule outcomes and citations.
4. **Scalability & Incremental Indexing:** Use an embedded SQLite WAL + FTS5 + bitemporal index (`.ascode/index.db`) with content-hash incremental upserts for fast search and point-in-time queries across large corpora.
5. **Agent-Ready CLI:** All tooling must support `--json`, non-interactive `--input -`, visual graph export (`visualize`), gap detection (`gaps`), and deterministic exit codes.

## Workflow

### Step 1: Inventory & Classify Raw Corpus
Run the corpus inspector script on any raw document directory to catalog file types, sizes, hashes, and spreadsheet sheet names:
```bash
python3 .agents/skills/doc-as-code/scripts/inspect_corpus.py <raw-dir> --json
```
Classify each source into universal document archetypes:
- `normative` — Binding rules, laws, contracts, charters, or standards.
- `procedural` — Technical guidelines, SOPs, runbooks, or manuals.
- `directive` — Decisions, decrees, memos, official letters, or approvals.
- `tabular` — Spreadsheets, matrices, registries, or data catalogs.

### Step 2: Extract to Lossless Canonical Format (Smart Tiered Routing)
Read [format-spec.md](./references/format-spec.md) for YAML frontmatter and anchor conventions, and [tooling-stack.md](./references/tooling-stack.md) for accuracy/speed trade-offs.
First, detect the smartest available local backends:
```bash
python3 .agents/skills/doc-as-code/scripts/route_backends.py --json
```
- **Documents (PDF, DOCX, HTML, TXT):** Always use **4-Pass progressive escalation**:
  1. **Pass 1 (Layout/Fast-Path):** Run `PyMuPDF4LLM` or `pdftotext -layout` preserving native structural hierarchy (`Bab`/`Pasal`/`Diktum` or `Article`/`Section`/`Step`) as Markdown headings with `<a id="..."></a>` anchors and `<!-- page: N -->` markers.
  2. **Pass 2 (Deterministic Cleanup):** Strip repeating headers/footers/watermarks, normalize margin padding, fix hyphenation, and fix unambiguous OCR numeric/year glyphs (`O↔0`, `l/I/L↔1` in 4-digit years and `Pasal`/`Nomor` tokens) before touching any LLM.
  3. **Pass 3 (Unsupervised Quality Gate):** Run `check_text_quality.py` across all extracted pages (filtering form-fill rules and valid unit/calendar suffixes):
     ```bash
     python3 .agents/skills/doc-as-code/scripts/check_text_quality.py <docs-dir> --json
     ```
  4. **Pass 4 (Surgical VLM/LLM Patch + Diff Guardrail):** Escalate **only** flagged pages (`needs_repair` / `escalate_vlm`) to **Docling**, **MinerU**, or direct VLM image inspection (`pdftoppm` + vision). Store repaired pages as **surgical patch overlays** (`corpus/patches/<doc-id>/page-<N>.md`) and verify with `verify_patch_diff.py` so numbers and facts are never hallucinated.
- **Spreadsheets (XLSX, XLS, CSV):** Use `fastexcel` / `python-calamine` (when installed) for fast value extraction and `openpyxl` / stdlib XML for formula extraction into clean UTF-8 CSVs under `tables/<workbook-id>/` + `datapackage.json` (`Sheet!Cell` formulas).
- **Rules Engine:** Prefer GoRules `zen-engine` (Rust PyO3) for high-volume JDM decision tables when installed, or the zero-dependency JSON evaluator with `source_ref` citations.
- **Missing / Gated Sources & Controlled External Discovery:** Run `gaps` detection to find dangling `parent_refs` / `supersedes` or unmapped external norms referenced by local docs. Record missing sources in a manifest, search only authoritative/official portals for candidates, and require human verification before ingesting external files into `corpus/raw/`.

### Step 3: Map Business Processes, Executable Rules & Predictions
- Model end-to-end **business processes** under `processes/` as declarative state machines (`states[]`, `owner`, `sla_hours`, `gate_rule_ref`, `blocking_condition`, `next_states`, `source_refs`) so predictions reflect *where* an entity is in the workflow and *what blocks the next stage*.
- Extract conditional logic ("if ... then ...", "unless / except ...", thresholds, deadlines, state transitions) into `rules/` with explicit `effective_date`, `scope`, `priority` (for *defeasibility* when specific rules override general ones), and `source_ref`.
- Convert spreadsheet logic matrices into DMN-style decision tables with explicit `hit_policy` (`UNIQUE`, `FIRST`, `PRIORITY`, or `COLLECT` for multi-action prediction).
- Combine `processes/` + `rules/` + temporal validity (`as_of_date`) so `predict` deterministically outputs current stage, bottlenecks, and prioritized next actions with verbatim citations.

### Step 4: Expose, Visualize & Validate via Agent-Ready CLI
Read [cli-contract.md](./references/cli-contract.md) before building or updating CLI commands.
Verify accuracy across four gates:
1. **Schema & Reference Integrity (`validate`):** Every Markdown doc has valid frontmatter, every `source_file` exists, every `source_ref` resolves to an existing anchor in `docs/`, and all links in generated review briefings are valid relative paths.
2. **Visual Audit (`visualize`):** Export a Mermaid dependency/decision graph so domain experts can visually verify hierarchies and rule triggers.
3. **Golden Scenario Tests (`tests/`):** Assert expected outputs and citations on real and counterfactual inputs.
4. **Agent Contract:** Confirm all CLI subcommands emit valid JSON under `--json` with zero ANSI codes or interactive prompts.
5. **Pre-Push Domain Hygiene:** In framework/template repositories, keep `corpus/raw/`, `corpus/patches/`, and `sandbox/` gitignored by default. Before any `git commit` or `git push`, inspect `git diff --cached --name-only` and `git ls-files` to ensure no private or domain-specific corpora leak into version control.

### Step 5: Agent Self-Review & 3-Tier Human Audit Handoff
Read [review-checklist.md](./references/review-checklist.md) and **always run an automated self-review loop first** (`doctor --fix --json` + `tests/`) so technical errors are resolved before human review.
Then present a **3-Tier Progressive Disclosure briefing** (`REVIEW.md`) using **portable relative paths**, **untruncated dual links** (canonical anchor + physical source file), and **noise capping** (summarize clean Fast-Lane docs into a single aggregate count; surface at most 3–5 high-impact findings at Tier 1):
1. **Tier 1 (5-Second Verdict & Triage):** Overall health (`doctor`), Fast-Lane pass count vs. items requiring human attention.
2. **Tier 2 (Evidence & Exceptions):** Active workflow stages, predictive actions with citations, flagged OCR pages, dangling gaps, `needs_harmonization` docs, and formula-bearing spreadsheets.
3. **Tier 3 (Verification & Sign-Off):** Runnable CLI verification commands and a Human Attestation / Waiver Sign-Off block.
