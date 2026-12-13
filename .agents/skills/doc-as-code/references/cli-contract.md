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
- `doctor [--fix] [--strict]` — Run environment, index freshness, validation, quality gate, gap, skill, and hygiene diagnostics (`pass`/`warn`/`fail` + `next_steps`).
- `inspect` — Inventory documents, anchors, tables, processes, and rules.
- `index [--force]` — Incrementally build/update the SQLite WAL + FTS5 + bitemporal index (`.ascode/index.db`) using `(mtime_ns, size)` caching.
- `search <query> [--as-of YYYY-MM-DD]` — Full-text FTS5 search across all indexed clauses with point-in-time filtering.
- `get <anchor-ref>` — Return exact canonical text + metadata for `doc-id#anchor`.
- `trace <doc-id>` — Show parent/child/supersession graph for a document.
- `gaps` — Detect dangling `parent_refs` / `supersedes` / missing external sources and emit discovery hints.
- `eval --rule <rule-id> --input -` — Evaluate a decision table deterministically with `citations`.
- `predict [--as-of YYYY-MM-DD] --input -` — Evaluate active business processes (`processes/`) + rules (`rules/`) + temporal validity to output current stage, bottlenecks, and prioritized next steps with `citations`.
- `visualize [--out <path>]` — Render dependency, process-flow, and policy-trigger graphs (Mermaid) for human audit.
- `review [--out <path>]` — Generate a portable, relative-linked human review briefing with complete (untruncated) canonical and physical source links.
- `validate` — Verify all frontmatter schemas, `processes/` links, physical `source_file` existence, `source_ref` anchor resolution, and relative-link integrity in generated review briefings.

## 4. Exit Codes
- `0`: Success
- `1`: General / runtime error
- `2`: Validation or schema error (agent should self-correct input)
- `3`: Missing reference / unresolved `source_ref`
