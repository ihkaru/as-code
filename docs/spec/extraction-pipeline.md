---
id: "extraction-pipeline"
type: "procedural"
title: "Document Extraction, Quality Gate, and Surgical Repair Procedure"
jurisdiction: "repo-self"
effective_date: "2026-12-13"
status: "active"
supersedes: []
parent_refs:
  - "ascode-governance"
source_file: ".agents/skills/doc-as-code/SKILL.md"
source_sha256: "self-hosted"
---

# Document Extraction, Quality Gate, and Surgical Repair Procedure

<!-- page: 1 -->

## Section 1: Deterministic Cleanup <a id="sec-1"></a>

Before running any LLM or VLM repair, strip repeating headers/footers, normalize excessive horizontal margin padding, and merge hyphenated line breaks deterministically.

## Section 2: Unsupervised Quality Gate <a id="sec-2"></a>

Score each extracted page from `0` to `100` using noise ratio, OCR anomaly density, and whitespace bloat. Pages scoring `>= 85` are `clean`; `60–84` are `needs_repair`; `< 60` are `escalate_vlm`.

## Section 3: Surgical Patch Overlays <a id="sec-3"></a>

Store VLM/OCR-repaired pages as `corpus/patches/<doc-id>/page-<N>.md` so raw source files remain immutable and re-extraction stays idempotent.
