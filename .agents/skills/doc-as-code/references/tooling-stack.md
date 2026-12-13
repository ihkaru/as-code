# SOTA Tooling & Accuracy-First Tiered Stack (Dec 2026)

Choose tools by **accuracy requirements first**, using **progressive escalation** so heavy AI/VLM models only run on pages that actually need them.

## 1. Document Extraction (`docs/`) — Tiered Routing

| Tier | Tool | Best For | Speed & Footprint | License / Notes |
|---|---|---|---|---|
| **Tier 0 (Zero-Dep)** | `pdftotext -layout` + `clean_page_text()` | Clean digital-native PDFs with zero pip deps | ~85 ms for 86 pages (~20 MiB RAM, measured) | Poppler; pair with `check_text_quality.py` (~144 ms / 236 pages) |
| **Tier 1 (Fast Python)** | `PyMuPDF4LLM` | High-speed digital PDFs with basic columns | Sub-second on CPU | AGPL/Commercial; lacks native OCR |
| **Tier 2 (CPU All-Rounder)** | **Docling** (IBM) | Complex multi-column layouts, tables, DOCX/PPTX, CPU-only OCR | Seconds–minutes on CPU | **MIT**; outputs lossless `DoclingDocument` JSON + MCP support |
| **Tier 3 (Max Accuracy)** | **MinerU** (MinerU2.5 VLM) | Dense tables, math/LaTeX, tricky scans (OmniDocBench leader) | GPU recommended | AGPL/Apache components; best for `escalate_vlm` pages |
| **Tier 3b (Batch GPU)** | **Marker** (Surya) | High-throughput batch PDF-to-Markdown | ~100+ pages/sec on H100 | GPL-3.0 + RAIL-M commercial revenue limit |
| **Office Generalist** | **MarkItDown** (Microsoft) | Quick Word/PPTX/Excel-to-Markdown | Instant | MIT; weak on complex PDF tables |

**Recommended Pattern:** Run Tier 0/1 across all pages -> run `check_text_quality.py` -> escalate **only** `needs_repair` / `escalate_vlm` pages (typically <10% of corpus) to **Docling**, **MinerU**, or direct VLM image inspection -> save fixes as `corpus/patches/<doc-id>/page-<N>.md`.

## 2. Tabular & Spreadsheet Extraction (`tables/`)

- **Fast Read-Only Values:** **`fastexcel`** or **`python-calamine`** (Rust `calamine` + zero-copy Apache Arrow for **Polars** / `pandas(..., engine="calamine")`). ~5–15x faster than `openpyxl` with a fraction of the RAM.
- **Formula Preservation:** **`openpyxl`** (or stdlib `zipfile` XML `<f>` extraction) — required when cell formulas (`Sheet!Cell`) must be captured in `datapackage.json`, because `calamine` reads values only.
- **Analytical Queries:** **`DuckDB`** for vectorized SQL across extracted CSV/Parquet tables.

## 3. Rules & Decision Engine (`rules/`)

- **Decision Tables & Graphs:** **GoRules `zen-engine`** (Rust core with PyO3 Python bindings, JDM format, `first`/`collect` hit policies, microsecond evaluation).
- **Schema & Validation:** **`pydantic` v2** (`pydantic-core` Rust) or **`CUE`**; **`orjson`** for fast JSON serialization.
- **Authorization / ABAC Guardrails:** **AWS `Cedar`** (Rust) or **OPA/Rego (Wasm)**.

## 4. Python Environment & Execution

- Prefer **`uv`** (Astral) for fast virtualenvs (`uv run`), keeping the core CLI and quality gate **zero-dependency** on Python stdlib while placing heavy SOTA parsers (`docling`, `fastexcel`, `zen-engine`) in optional dependency groups.
