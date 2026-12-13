# Peta Visual Regulasi & Prediksi Kebijakan

```mermaid
flowchart LR
  subgraph Docs["Document Hierarchy"]
    ascode_governance["ascode-governance\n(normative | active)"]
    extraction_pipeline["extraction-pipeline\n(procedural | active)"]
  end
  ascode_governance --> extraction_pipeline
  subgraph Policies["Predictive Policy Actions"]
    ACT_REPAIR_OCR_PAGES["P1: ACT-REPAIR-OCR-PAGES\n[high]"]
  extraction_pipeline ==> ACT_REPAIR_OCR_PAGES
    ACT_FIX_UNRESOLVED_REFS["P2: ACT-FIX-UNRESOLVED-REFS\n[high]"]
  ascode_governance ==> ACT_FIX_UNRESOLVED_REFS
    ACT_REFRESH_REVIEW_BRIEFING["P3: ACT-REFRESH-REVIEW-BRIEFING\n[medium]"]
  ascode_governance ==> ACT_REFRESH_REVIEW_BRIEFING
  end
```
