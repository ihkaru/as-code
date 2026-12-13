# Agent-Ready CLI Contract

All CLI tools built with `doc-as-code` MUST follow these rules so autonomous agents can invoke them reliably in any domain.

## 1. Output & Formatting
- **Explicit JSON Flag (`--json`)**: Emit a single valid JSON object to `stdout`. Disable ANSI colors, spinners, and progress bars.
- **Errors to `stderr`**: When `--json` is set, emit structured error JSON (`{"ok": false, "error": {"code": "...", "message": "..."}}`) and exit non-zero.
- **No Interactive Prompts**: Never block on `stdin` prompts. Accept flags or `--input -` (JSON via stdin).

## 2. Standard Response Envelope
```json
{
  "ok": true,
  "command": "eval",
  "data": {},
  "citations": [
    {
      "source_ref": "docs/policies/policy-retention-2026.md#sec-4-1",
      "excerpt": "..."
    }
  ],
  "warnings": []
}
```

## 3. Standard Subcommands
- `inspect` — Inventory documents, anchors, tables, and rules.
- `get <anchor-ref>` — Return exact canonical text + metadata for `doc-id#anchor`.
- `trace <doc-id>` — Show parent/child/supersession graph for a document.
- `eval --rule <rule-id> --input -` — Evaluate a decision table deterministically with `citations`.
- `predict --input -` — Evaluate current state against policy/action rules to output prioritized next steps with `citations`.
- `visualize [--out <path>]` — Render dependency and policy-trigger graphs (e.g., Mermaid) for human audit.
- `review [--out <path>]` — Generate a portable, relative-linked human review briefing with complete (untruncated) canonical and physical source links.
- `validate` — Verify all frontmatter schemas, physical `source_file` existence, `source_ref` anchor resolution, and relative-link integrity in generated review briefings.

## 4. Exit Codes
- `0`: Success
- `1`: General / runtime error
- `2`: Validation or schema error (agent should self-correct input)
- `3`: Missing reference / unresolved `source_ref`
