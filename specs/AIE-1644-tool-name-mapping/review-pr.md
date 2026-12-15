# PR Review: AIE-1644 — Render tool names in rules and descriptions with adopter-chosen names

## What changed & why

The prompt, tool descriptions, and error advice told the model to call tools by their default names (`read_file`, `append_line`, ...). An adopter that registers other names (Mixpanel: `memory_read_file` and so on) sent the model to tools that did not exist, and `tool_prefix` renamed the tools without touching any text. Now one `tool_names` mapping (default name to registered name, unmapped tools keep defaults) flows through every renderer, and the text names the tools the adopter registered. Default output is byte-identical.

**API change.** New dependency-free `wenchang.tool_names` (`TOOL_NAMES`, `resolve_tool_names`, `prefixed_tool_names`, `render_tool_names`, rule texts). Keyword-only `tool_names=None` on `MemoryTools`, `bind_tools`, `tool_descriptions`, `tool_schemas`, `render_error`, `build_memory_prompt`, `tool_preambles`, `memory_instructions`, `mcp_tool_descriptions`, `register_memory_tools`, `build_server`. New `WenchangError.render_message(*, tool_names=None)`. `ToolSchema.name` and `ToolCallRecord.tool` carry the mapped name.

## Key decisions (ADR 0053)

- **Default text is the template.** Rendered in one `re.sub` pass over whole identifiers (boundary `[A-Za-z0-9_-]`), so `write_file` inside `memory_write_file` is untouched and swaps work. Deviates from the issue's literal "templates" wording: docstrings, `BODY` constants, and `help()` stay readable finished text.
- **Only library-owned text is rendered.** Slots, `product`, error `detail`, paths, and arguments are never rewritten.
- **`tool_prefix` is shorthand** for `prefixed_tool_names(prefix)`, so text now names prefixed tools too (behavior change for prefix users). Passing both raises `ValueError`.
- **Trusted resolved mapping** skips the 64-char rule on composed names, so long valid prefixes keep working.
- **Observer** records the mapped name; bare method name when no mapping.
- **Stale prompt warning:** `register_memory_tools` logs a WARNING when its `prompt` names a renamed tool by default name.

## Acceptance criteria → tests

Files: `T` = `tests/test_tool_names.py`, `R` = `tests/test_tool_names_rendering.py`, `M` = `tests/test_mcp_tool_names.py`, `G` = `tests/test_tool_names_guard.py`.

| Criterion | Test(s) |
| --------- | ------- |
| US1 (AC1.1-1.8): mapping validation | `T::test_resolve_defaults`, `test_resolve_partial_mapping_keeps_defaults_in_order`, `test_resolve_is_unaffected_by_later_mutation`, `test_resolve_rejects_non_mapping`, `test_resolve_rejects_non_str_key`, `test_resolve_rejects_non_str_value`, `test_resolve_normalizes_str_subclasses`, `test_resolve_rejects_unknown_key`, `test_resolve_rejects_invalid_value`, `test_resolve_accepts_valid_value`, `test_resolve_rejects_shared_names`, `test_resolve_allows_mapping_to_own_default_and_swaps`, `test_resolve_raises_type_errors_before_value_errors`, `test_resolve_reads_items_once` |
| US2 (AC2.1-2.4): rendering primitive | `T::test_render_replaces_whole_identifiers`, `test_render_leaves_non_whole_identifiers`, `test_render_swap_is_a_single_pass`, `test_render_none_and_defaults_return_text_unchanged`, `test_render_invalid_mapping_raises_like_resolve` |
| US3 (AC3.1-3.4): prompts | `R::test_prompt_without_renames_is_byte_identical`, `test_prompt_with_all_seven_renamed_names_the_mapped_tools`, `test_prompt_has_no_default_name_of_a_renamed_tool`, `test_slot_text_naming_a_tool_is_inserted_unchanged`, `test_build_memory_prompt_slots_stays_positional_only`, `test_tool_names_is_keyword_only_everywhere`, `test_prompt_invalid_mapping_raises` |
| US4 (AC4.1-4.6): descriptions, schemas, `MemoryTools` | `R::test_descriptions_without_renames_are_unchanged`, `test_descriptions_rendered_with_mapping`, `test_index_description_names_mapped_read_and_list`, `test_product_text_naming_a_tool_is_inserted_unchanged`, `test_mcp_descriptions_rendered_with_mapping`, `test_mcp_write_preamble_names_the_mapped_index_tool`, `test_mcp_descriptions_insert_purpose_unchanged`, `test_tool_schemas_use_mapped_names_and_descriptions`, `test_memory_tools_exposes_resolved_mapping_and_descriptions`, `test_memory_tools_invalid_mapping_raises_at_construction`, `test_bind_tools_forwards_tool_names`, `test_bind_tools_validates_mapping_before_the_resolver_runs` |
| US5 (AC5.1-5.5): errors | `R::test_render_message_without_mapping_equals_message`, `test_transient_guidance_names_the_mapped_append_tool`, `test_quota_advice_names_only_the_mapped_tools`, `test_quota_location_text_is_not_rewritten`, `test_agent_derived_detail_is_not_rewritten`, `test_render_error_message_is_render_message`, `test_render_error_without_mapping_is_unchanged`, `test_render_error_non_wenchang_error_renders_as_today` |
| US6 (AC6.1-6.7): MCP registration | `M::test_build_server_registers_mapped_names`, `test_build_server_descriptions_equal_mcp_tool_descriptions`, `test_each_mapped_tool_calls_the_right_operation`, `test_instructions_resource_and_index_block_use_the_mapping`, `test_served_quota_error_names_the_mapped_tools`, `test_tool_prefix_behaves_like_the_uniform_mapping`, `test_both_prefix_and_tool_names_is_rejected`, `test_invalid_tool_names_raise_before_registration`, `test_register_warns_when_prompt_names_renamed_tools_by_default`, `test_register_does_not_warn_with_a_matching_prompt`, `test_register_rejects_a_mapped_name_that_collides` |
| US7 (AC7.1-7.2): no default name remains; guard | `R::test_no_default_name_remains_on_any_non_mcp_surface`, `M::test_no_default_name_remains_over_mcp`, `G::test_every_tool_naming_string_is_rendered_or_allowlisted`, `test_scanner_flags_a_new_unrouted_string` |
| US8 (revisions) | AC8.1 `T::test_prefixed_tool_names_accepts_64_character_prefix`, `M::test_64_character_prefix_works_end_to_end`; AC8.2 `T::test_render_hyphenated_mapped_name_is_not_rematched`; AC8.3 `R::test_render_error_invalid_mapping_raises`, `test_render_error_falls_back_when_render_message_raises`; AC8.4 `R::test_render_message_takes_tool_names_by_keyword_only`, `test_tool_preambles_takes_tool_names_by_keyword_only`; AC8.5 `M::test_prefix_checks_precede_tool_names_checks`; AC8.6 `R::test_purpose_survives_in_overview_and_index_preamble`; AC8.7 `R::test_observer_tool_is_bare_method_name_without_mapping`, `test_observer_tool_is_the_mapped_name`; AC8.8 `G::test_scan_finds_the_known_rendered_sources`, `test_allowlist_entries_are_not_stale`; AC8.9 `M::test_description_limit_is_checked_on_the_rendered_text` |

## Existing tests updated (not weakened)

Authorized by `Allow-test-changes` in spec.md.

- `tests/test_tools_descriptions.py` (signature test): parameters now `["product", "tool_names"]`, keyword-only.
- `tests/test_mcp_server.py`: with `tool_prefix`, served descriptions and the index prompt block now equal the renderers called with the prefix mapping (text now names prefixed tools).
- `tests/test_tools.py`, `tests/test_prompts_invariants.py`: allowlist the dependency-free `wenchang.tool_names` import; stubs accept the new keyword.

## Architecture / ADR changes

- New [ADR 0053](../../docs/adr/0053-tool-name-mapping.md).
- `ARCHITECTURE.md`: new `tool_names` module, mapping flow through prompts/tools/errors/mcp, prompts-layer import allowance, `tool_prefix` semantics.
- Also touched: glossary, README, CHANGELOG (already in the diff), `site-src/` reference, integrate, and prompts pages, and the regenerated `site/`.

## Deviations from spec

- Deviates from the issue's literal "templates" wording (default text rendered as the template); see ADR 0053. The spec itself matches the implementation.

## Look closely at

- `src/wenchang/tool_names.py`: the validation order, the identifier boundary regex, and the trusted-mapping path.
- `render_error` fallbacks: it must never hide an invalid mapping as "internal error".
- `src/wenchang/mcp.py`: argument order (prefix checks, then `tool_names` resolution, then the both-given error) and the warning scan.
- The `tool_prefix` behavior change for existing users (text now names prefixed tools).
- The AST guard's allowlist reasons in `tests/test_tool_names_guard.py`.

## Follow-ups

- `evals/arm.py` `rename_index_tool` could use `render_tool_names`.
- Composed prefix names can exceed 64 characters, which some LLM APIs reject; not checked here by design.
- No live eval needed: default text is byte-identical.
