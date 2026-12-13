# Human-in-the-Loop (HITL) Review Checklist

Use this top-down review sequence so a human reviewer can audit an entire `doc-as-code` repository in minutes without reading raw PDFs from cover to cover.

## 1. Automated Gate First (0s manual reading)
Confirm all deterministic checks pass before human review begins:
- [ ] `validate --json` returns `"ok": true` (frontmatter schemas valid, zero broken `source_ref`s, all `source_file`s present, and all links in generated review briefings are valid relative paths).
- [ ] `check_text_quality.py <docs-dir> --json` has been run to surface any `needs_repair` / `escalate_vlm` pages (OCR typos, weird symbols, layout collapse).
- [ ] Golden scenario test suite passes (`tests/`).
- [ ] **Repository Hygiene Gate:** `git ls-files` / `git diff --cached --name-only` contains zero unintended domain/raw files (`corpus/raw/`, `corpus/patches/`, `sandbox/` stay gitignored in framework repos).

## 1b. Portable & Complete Review Briefing Rules
When generating `REVIEW.md` or any human review summary:
- **Never Truncate References:** Render *all* `source_refs` for every rule/prediction—never slice (e.g., `[:2]`).
- **Dual Links (Canonical + Physical):** Pair each canonical Markdown anchor link (`[doc.md#anchor](docs/...)`) with its physical raw source link (`[Source.pdf](corpus/raw/...)`) so reviewers can inspect either with `Ctrl+Click`.
- **Inline Linkification:** Convert document names/aliases mentioned inside action prose into clickable relative Markdown links.
- **Portable Relative Paths Only:** Never emit absolute paths or `file://` URIs in committed Markdown briefings so links work on any machine after `git clone`.

## 2. Visual Big-Picture Audit (`visualize`)
Inspect the generated Mermaid diagram (`visual-map.md`):
- [ ] **Hierarchy & Supersession:** `supersedes` and `parent_refs` edges match domain reality.
- [ ] **Rule Triggers:** Every policy/action node connects to the expected source documents.

## 3. Scenario & Prediction Audit (`predict` / `eval`)
Review behavior through concrete input → output pairs rather than raw JSON:
- [ ] **Active Scenarios:** Predicted actions, priorities, and owners make sense for the current state.
- [ ] **Counterfactuals:** Test cases prove that inactive/pre-effective-date or gap-free states do *not* false-trigger.

## 4. Citation Spot-Check (`get <doc#anchor>`)
For high-urgency or high-risk rules only:
- [ ] Inspect the returned `citations[].excerpt` and `page` / `cell_range` provenance.
- [ ] Verify conditional exceptions ("unless", "except", "kecuali") are not lost.

## 5. Triaged Raw Inspection (Exception-Only)
Route documents into three review lanes instead of reviewing everything equally:
- **Fast Lane (Auto-Pass):** Native-text PDFs with passing `validate` and golden tests.
- **Focused Review Lane:** Scanned/OCR PDFs, complex multi-sheet Excel formulas (`datapackage.json`), and rules marked `needs_harmonization`.
- **Exception / Gap Lane:** Missing, restricted, or `404` external links logged in the corpus manifest.

## 6. Correction-to-Test Feedback Loop
Whenever a human reviewer corrects an extracted fact, anchor, or rule outcome:
1. Fix the canonical doc or rule.
2. Add the corrected case as a new **golden test** in `tests/` so the mistake can never regress.
