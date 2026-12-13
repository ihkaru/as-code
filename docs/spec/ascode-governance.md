---
id: "ascode-governance"
type: "normative"
title: "as-code Repository Governance and Traceability Specification"
jurisdiction: "repo-self"
effective_date: "2026-12-13"
status: "active"
supersedes: []
parent_refs: []
source_file: "AGENTS.md"
source_sha256: "self-hosted"
---

# as-code Repository Governance and Traceability Specification

<!-- page: 1 -->

## Section 1: Lossless Canonical Source <a id="sec-1"></a>

Every unstructured or semi-structured source document MUST be represented in `docs/` as Markdown with YAML frontmatter, `<!-- page: N -->` markers, and deterministic `<a id="..."></a>` anchors without discarding original wording.

## Section 2: Bidirectional Citation Integrity <a id="sec-2"></a>

Every executable rule, decision table, or predictive policy action in `rules/` MUST declare `source_ref` (or `source_refs`) resolving to an existing canonical document and anchor in `docs/`.

## Section 3: Portable Human Review Briefing <a id="sec-3"></a>

Generated review briefings (`REVIEW.md`) MUST use portable relative paths, avoid truncating `source_refs`, and pass deterministic link validation before release.
