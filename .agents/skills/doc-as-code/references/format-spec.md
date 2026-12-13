# Format Specification (`doc-as-code`)

Domain-agnostic specification for storing heterogeneous documents losslessly as code.

## 1. Canonical Document (`docs/<category>/<doc-id>.md`)

Every document uses YAML frontmatter + structured Markdown:

```yaml
---
id: "policy-retention-2026"
type: "normative"             # normative | procedural | directive | record
title: "Enterprise Data Retention Policy 2026"
aliases:                      # optional short citations auto-linked in briefings
  - "Retention Policy 2026"
scope: "org-global"           # domain, org, or jurisdiction identifier
effective_date: "2026-01-01"
status: "active"              # active | amended | superseded | needs_harmonization | draft
supersedes:
  - "policy-retention-2022"
parent_refs: []
source_file: "corpus/raw/policies/Data-Retention-2026.pdf"
source_sha256: "<sha256>"
---
```

### Anchor Convention
Assign deterministic, lowercase kebab-case `<a id="..."></a>` anchors to every addressable unit according to the document's native structure:
- Legal / Policy: `art-1`, `sec-2-1`, `cl-3-a` (or native terms like `pasal-1`, `diktum-kesatu`)
- Procedural / SOP: `step-1`, `checklist-2`, `appendix-a`
- Letters / Decisions: `decision-1`, `finding-2`, `attachment-1`

Example:
```markdown
### Section 4: Retention Windows <a id="sec-4"></a>

1. <a id="sec-4-1"></a>Audit logs MUST be retained for 365 days...
```

## 2. Tabular & Spreadsheet (`tables/<workbook-id>/`)

Never rely on binary `.xlsx` files for Git diffs or agent queries. Decompose each workbook into:
- `<sheet-slug>.csv` — Clean UTF-8 CSV data.
- `datapackage.json` — Frictionless Data Package descriptor (`source_sheet`, `row_count`, `col_count`, `formula_count`, and extracted cell `formulas` with `Sheet!Cell` provenance so calculation logic is preserved).

### Page & Cell Provenance
- **PDFs:** Preserve page boundaries with `<!-- page: N -->` markers so citations can pinpoint exact page numbers.
- **Surgical OCR/VLM Patch Overlays:** When scanned pages fail the quality gate, render the flagged page from the raw PDF and save the verified transcription at `corpus/patches/<doc-id>/page-<N>.md`. The extractor applies patches automatically before anchor generation, keeping `corpus/raw/` immutable and re-extraction idempotent.
- **Spreadsheets:** Record formula cell coordinates (e.g., `Details!L2`) in `datapackage.json` and rule `provenance` metadata.

## 3. Executable Rules (`rules/<rule-set>.json`)

Inspired by Catala, L4, and DMN:

```json
{
  "rule_id": "retention-tier-eval",
  "hit_policy": "FIRST",
  "effective_date": "2026-01-01",
  "scope": "org-global",
  "source_ref": "docs/policies/policy-retention-2026.md#sec-4",
  "inputs": [
    { "name": "data_class", "type": "string" }
  ],
  "outputs": [
    { "name": "retention_days", "type": "number" }
  ],
  "rows": [
    {
      "priority": 1,
      "when": { "data_class": "audit" },
      "then": { "retention_days": 365 },
      "source_ref": "docs/policies/policy-retention-2026.md#sec-4-1"
    }
  ]
}

## 4. Business Processes (`processes/<workflow-id>.json`)

State-machine representation inspired by Serverless Workflow and BPMN+DMN:

```json
{
  "process_id": "approval-workflow",
  "title": "Standard Review & Approval Process",
  "scope": "org-global",
  "effective_date": "2026-01-01",
  "source_ref": "docs/policies/policy-retention-2026.md#sec-4",
  "states": [
    {
      "state_id": "intake",
      "order": 1,
      "title": "Intake & Validation",
      "owner": "Operations Lead",
      "sla_hours": 24,
      "gate_rule_ref": "retention-tier-eval",
      "blocking_condition": { "missing_metadata": true },
      "source_refs": ["docs/policies/policy-retention-2026.md#sec-4-1"],
      "next_states": ["approval"]
    }
  ]
}
```

## 5. Embedded Bitemporal & FTS5 Index (`.ascode/index.db`)
- Store `doc_nodes` (`node_id`, `doc_id`, `anchor`, `valid_from`, `valid_to`, `content_hash`), `doc_edges` (`CITES`, `SUPERSEDES`, `PARENT_OF`), and `doc_fts` (`FTS5`) in SQLite WAL mode for incremental updates and millisecond search across thousands of documents.
```
