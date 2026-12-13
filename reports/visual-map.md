# Visual Map: Documents, Processes & Predictive Policies

```mermaid
flowchart LR
  subgraph Docs["Document Hierarchy"]
    ascode_governance["ascode-governance\n(normative | active)"]
    extraction_pipeline["extraction-pipeline\n(procedural | active)"]
  end
  ascode_governance --> extraction_pipeline
  subgraph Processes["Business Process States"]
    doc_as_code_lifecycle_ingest_and_clean["1. ingest_and_clean\n(Ingestion Maintainer)"]
    doc_as_code_lifecycle_quality_triage["2. quality_triage\n(Ingestion Maintainer)"]
    doc_as_code_lifecycle_rule_and_gap_mapping["3. rule_and_gap_mapping\n(Rule Author)"]
    doc_as_code_lifecycle_human_review_release["4. human_review_release\n(Repository Reviewer)"]
  end
  doc_as_code_lifecycle_ingest_and_clean --> doc_as_code_lifecycle_quality_triage
  doc_as_code_lifecycle_quality_triage --> doc_as_code_lifecycle_rule_and_gap_mapping
  doc_as_code_lifecycle_quality_triage -. "blocked by" .-> ACT_REPAIR_OCR_PAGES
  doc_as_code_lifecycle_rule_and_gap_mapping --> doc_as_code_lifecycle_human_review_release
  doc_as_code_lifecycle_rule_and_gap_mapping -. "blocked by" .-> ACT_FIX_UNRESOLVED_REFS
  doc_as_code_lifecycle_human_review_release -. "blocked by" .-> ACT_REFRESH_REVIEW_BRIEFING
  subgraph Policies["Predictive Policy Actions"]
    ACT_REPAIR_OCR_PAGES["P1: ACT-REPAIR-OCR-PAGES\n[high]"]
  extraction_pipeline ==> ACT_REPAIR_OCR_PAGES
    ACT_FIX_UNRESOLVED_REFS["P2: ACT-FIX-UNRESOLVED-REFS\n[high]"]
  ascode_governance ==> ACT_FIX_UNRESOLVED_REFS
    ACT_REFRESH_REVIEW_BRIEFING["P3: ACT-REFRESH-REVIEW-BRIEFING\n[medium]"]
  ascode_governance ==> ACT_REFRESH_REVIEW_BRIEFING
  end
```
