# Human-in-the-Loop (HITL) Review Checklist

Use this **3-Tier Progressive Disclosure** review sequence so a human reviewer can audit an entire `doc-as-code` repository in minutes with minimal cognitive load.

## 0. Mandatory Agent Self-Review Loop (Before Human Handoff)
Before requesting human review, the agent MUST resolve all deterministic issues itself:
- [ ] Run `doctor --fix --json` to sync the SQLite index, visual map, and review briefing.
- [ ] Run golden scenario tests (`tests/`) and confirm 100% pass.

## 1. Tier 1 — 5-Second Executive Verdict & Noise Cap
Read only the top verdict card of `REVIEW.md` first:
- [ ] Check overall status (`pass` vs `warn` vs `fail`) and Fast-Lane auto-pass count.
- [ ] Surface **at most 3–5 high-signal findings** at Tier 1; aggregate clean docs into a single pass metric to prevent decision fatigue.

## 1b. Portable & Complete Review Briefing Rules
When generating `REVIEW.md` or any human review summary:
- **Never Truncate References:** Render *all* `source_refs` for every rule/prediction—never slice (e.g., `[:2]`).
- **Dual Links (Canonical + Physical):** Pair each canonical Markdown anchor link (`[doc.md#anchor](docs/...)`) with its physical raw source link (`[Source.pdf](corpus/raw/...)`) so reviewers can inspect either with `Ctrl+Click`.
- **Inline Linkification & Deterministic Gate:** Convert document names/aliases (`id`, `aliases`, or `<Kind ... Num/Year>`) mentioned inside action prose into clickable relative Markdown links. `validate` / `doctor` MUST fail with `UNLINKED_DOC_MENTION` if any known document mention remains plain text in `REVIEW.md`.
- **Portable Relative Paths Only:** Never emit absolute paths or `file://` URIs in committed Markdown briefings so links work on any machine after `git clone`.

## 2. Tier 2 — Visual Map, Scenarios & Exceptions (`<details>`)
Inspect only what needs judgment:
- [ ] **Visual Audit (`visual-map.md`):** Confirm `supersedes`, `parent_refs`, process transitions, and policy triggers match domain reality.
- [ ] **Scenarios & Counterfactuals (`predict` / `eval`):** Verify active outcomes and counterfactual negative tests.
- [ ] **Citation Spot-Check (`get <doc#anchor>`):** Spot-check high-urgency excerpts, `page`/`cell` provenance, and conditional exceptions ("unless", "except", "kecuali").
- [ ] **Exception Triage Lanes:**
  - *Fast Lane:* Clean native-text docs passing quality gate & tests (skip manual reading).
  - *Focused Review Lane:* Exact flagged OCR pages, Excel formula workbooks (`datapackage.json`), and `needs_harmonization` docs.
  - *Gap Lane:* Dangling external references (`gaps --json`) and gated links in the manifest.

## 3. Tier 3 — Attestation, Waivers & Feedback Loop
Record final accountability at the bottom of `REVIEW.md`:
- [ ] Record **Reviewer / Date / Decision** (`Approved` | `Approved with Waiver` | `Changes Requested`).
- [ ] Log any temporarily accepted warnings/gaps with an expiry/follow-up owner.
- [ ] **Correction-to-Test Feedback Loop:** Whenever a human corrects an extracted fact, anchor, or rule outcome, fix the source and add a **golden test** in `tests/` so it never regresses.
