# Tasks: AIE-1644 — tool-name mapping

Each task: test-writer writes failing tests first, then implementer makes them pass; `make check` green before the next.

- [ ] **T1 — `wenchang.tool_names` module** (US1, US2). New module with `TOOL_NAMES`, `TOOL_NAME_RULE`, `resolve_tool_names`, `render_tool_names`; `wenchang.tools.TOOL_NAMES` re-exported from it (same object).
- [ ] **T2 — error messages** (US5 AC5.1–AC5.4). `WenchangError.render_message`; `FileQuotaExceededError` advice rendered separately from its location.
- [ ] **T3 — tool layer and schemas** (US4, AC5.5). `tool_descriptions(..., tool_names=)`, `MemoryTools`/`bind_tools` `tool_names`, observer tool name, `render_error(..., tool_names=)`, `tool_schemas(..., tool_names=)`; update `test_tool_descriptions_is_exported_with_signature`.
- [ ] **T4 — prompts** (US3, AC4.4 preamble part). `build_memory_prompt(..., tool_names=)`, `tool_preambles(slots, tool_names)`.
- [ ] **T5 — MCP** (US6, AC4.4). `memory_instructions`, `mcp_tool_descriptions`, `register_memory_tools`/`build_server` `tool_names`, prefix-as-mapping, both-passed rejection, warning; update the two listed `test_mcp_server.py` tests.
- [ ] **T6 — no-default-name guard** (US7). Cross-surface test with the Mixpanel and all-seven mappings plus the source scan.
- [ ] **T7 — docs**. ARCHITECTURE.md, ADR 0053, CHANGELOG `[Unreleased]`, README, site-src, regenerate site, review-pr.md.
