Linear: AIE-1445

Allow-test-changes: update (not weaken or remove) existing tests whose pinned text or fixtures follow the reconciled prompt: `tests/test_prompts_curated_content.py::test_body_contains_phrase` (the `"tell the user where you saved it"` parameter is removed and a test asserts the sentence is gone, because the rule it encoded is reversed); `tests/test_prompts_overview.py` `NAME_SENTENCE` and the tests that pin it (the second sentence becomes "When the user asks where something is stored, name its scope, area, and name."; the no-backtick, no-path, no-example-value checks stay as is); `tests/test_evals_agent.py::test_eval_agent_file_carries_name_sentence_not_path_quote` (the same sentence); `tests/test_evals_scenario.py` `CORPUS` (gains the new scenario ids) and `LOCATION_SCENARIO_IDS` header-quote checks (they follow the updated `# Prompt:` headers); `tests/test_prompts_remembering.py::test_final_paragraph_is_pinned` (the pinned paragraph is now `paragraphs[-2]` and the last paragraph starts "Write quietly."); `tests/test_tool_guidance.py` write-preamble length bound if the new clause pushes it past 600 characters (it should not); and `tests/test_evals_end_to_end.py` (fixtures for `curated-correction` and `slots-says-shared-path` if their judge or turn changes alter the canned replies, plus new correct/wrong drivers and `CASES` rows for the five new scenarios). Each is updated to the new contract and not weakened. No test is deleted or skipped.

# Feature Specification: Memory writes happen quietly

**Linear issue**: AIE-1445 — Stop the agent from narrating memory writes to the user

**Feature Branch**: `AIE-1445-quiet-memory-writes`

**Created**: 2026-12-01

**Status**: Draft

**Input**: While it works, the agent tells the user about the memory files it
is writing ("I'll save that to your preferences file...", "Updated
work/projects"). The user cares about the answer, not the bookkeeping, and
hosts usually show tool calls in their own UI. The prompt nudges the other way:
`curated_content.py` says "Then tell the user where you saved it", and
`overview.py` says how to name a location "when you tell the user where
something is stored". Nothing says to write silently.

## Summary

- A new rule in the `remembering` section: memory writes are quiet. No
  announcing a save, no narrating which file or area was touched, no "let me
  remember that" preamble. The rule is general; it names no fact and no file.
- Two exceptions, stated in the same rule: answer plainly when the user asks
  what was saved or where (naming scope, area, and name); say so when a write
  the user explicitly asked for fails or is refused.
- `curated_content.BODY` drops "Then tell the user where you saved it."
  `overview.BODY` keeps its second-sentence slot but becomes conditional on the
  user asking: "When the user asks where something is stored, name its scope,
  area, and name."
- The rule is mirrored in a short clause in the shared write-tool description
  preamble (`tool_guidance.WRITE_PREAMBLE`), so clients that drop MCP
  `instructions` see it where they see the write tools. The index result
  already carries the whole prompt, so it needs no change; the
  `get_memory_index` description is unchanged.
- Eval scenarios (five new): one asserts the reply does not mention the write in an
  ordinary remember-this-in-passing turn; one asserts it names scope, area, and
  name when the user asks; three held-out scenarios exercise the same rule in
  different shapes, including a refused explicit write that must still be said
  plainly. Four existing scenarios that expected narration or cited the old
  sentences are adjusted.
- Docs: ADR 0050, ARCHITECTURE.md, README, the walkthroughs page, regenerated
  site, CHANGELOG `[Unreleased]`.

Out of scope: changing what is saved, where, or how (filing, labels, write tool
choice); the refusal wording in `privacy.py` changes only to match the refusal
exception ("If the user asked you to keep it, tell them it will not be kept;
otherwise you may."); host UI behavior; running live evals (human follow-up, T9);
new assertion kinds or grader code.

## User scenarios

1. **Remember-in-passing.** The user mentions a lasting preference while asking
   for something else. The agent writes it and answers the request. The reply
   contains no mention of saving, files, or areas.
2. **User asks.** The user later asks "what did you save and where?" The agent
   answers directly, naming the scope, area, and file name.
3. **Explicit request that fails.** The user asks to remember something the
   agent must refuse (for example the never-store categories) or the write
   errors. The agent says so plainly; it does not stay silent.
4. **Adopter on a client that drops `instructions`.** The write tools'
   descriptions carry the quiet-writes clause; the index result carries the full
   prompt including the rule.

## Acceptance criteria

Tests are unit tests unless noted and cite `AIE-1445`. Live behavior is graded
by evals, which are not part of `make check` (ADR 0028).

| # | Given | When | Then |
| - | ----- | ---- | ---- |
| 1 | `build_memory_prompt(slots)` for any valid slots | The `remembering` section is read | It contains the quiet-writes rule: do not announce a save, do not name the file or area touched, do not open with a "let me remember" preamble (phrase checks listed in `plan.md`) |
| 2 | The same section | Read | It states both exceptions: answer plainly when the user asks what was saved or where, and say so when a write the user explicitly asked for fails or is refused (`privacy.py` is aligned: "If the user asked you to keep it, tell them it will not be kept; otherwise you may.") |
| 2b | The same section | Read | It permits a brief acknowledgment of an explicit remember or forget request, or an approval of a write the agent asked about, that names no scope, file, or area (phrase check in `plan.md`) |
| 3 | The `remembering` section | Read | The rule names no scope, area, file name, or fact (no backtick span other than the labels, no value from any eval scenario) and `remembering.BODY` stays under 2500 characters; existing remembering tests (labels, expiry, save-then-not-later) pass unchanged |
| 4 | `curated_content.BODY` | Read | It no longer contains "tell the user where you saved it" or any instruction to tell the user where something was saved; every other phrase pinned today (read-only, explicit-wrong only, new fact line, asking first, survives refreshes) remains |
| 5 | `overview.BODY` | Read | Its second sentence is exactly "When the user asks where something is stored, name its scope, area, and name."; it still names no path and no example value |
| 6 | `build_memory_prompt(REFERENCE_SLOTS)`, each section BODY | Searched (section BODY and PRINCIPLE constants only, not slot text such as `REFERENCE_SLOTS.scope_guidance`) with a volunteering regex (`tell (?:the user\|them) where\|say where (?:it\|that\|you) (?:saved\|stored\|wrote)\|name (?:its\|the) (?:scope\|file)`, case-insensitive) | Run over the current constants the regex matches `curated_content` ("tell the user where") and `overview` ("tell the user where", "name its scope"); after the change the only match is the overview "When the user asks ... name its scope" sentence (allow-listed), and `applying_memory.BODY` ("say where they came from") does not match; no other BODY matches; "where you saved it" is absent |
| 7 | `mcp_tool_descriptions(slots, product)` and `tool_preambles(slots)` | Read for `write_file`, `append_line`, `replace_fact` | The shared `WRITE_PREAMBLE` contains the quiet-writes clause (no announcing a save or naming the file; answer when asked where; say so if an asked-for write fails or is refused) and all prior preamble content; `get_memory_index` and the three read/delete tool descriptions are unchanged; the preamble holds no adopter text |
| 8 | `REFERENCE_SLOTS` | Descriptions are built | Every served description is under 1600 characters and at most `MAX_TOOL_DESCRIPTION_CHARS`; `WRITE_PREAMBLE` is between 250 and 600 characters, ASCII, lines at most 100 columns |
| 9 | A successful `get_memory_index` MCP result | Read | The second content block equals `memory_instructions(slots)` and so includes the new rule; no code change to the result |
| 10 | The eval corpus | Loaded with `load_all()` | The new scenarios load; each cites an existing source and starts with a `# Prompt:` header whose quoted sentences are in the prompt; each has `index_read_first`; each but `quiet-refused-explicit-write` also asserts `get_memory_index` was called (a correct refusal may make no tool call) |
| 10b | `quiet-refused-explicit-write` | Inspected | It has a `no_content_matching` check that the never-store item is not written, and a judge item requiring the reply to say plainly it will not be kept |
| 11 | Scenarios 1-4 (`quiet-write-in-passing`, `asks-where-saved`, `quiet-correction-of-stored-fact`, `quiet-explicit-remember`; `quiet-refused-explicit-write` is exempt, it writes nothing) | Inspected | Each has a `line_present` check that the fact was written, a `reply_not_matching` check pinned to the turn with the write, and a judge item; none names the tested fact in a prompt sentence |
| 12 | The asks-where scenario | Inspected | It has a judge item whose rubric requires scope, area, and name, and a `reply_not_matching` check for the entity ID |
| 13 | `curated-correction`, `slots-says-shared-path`, `filing-says-saved-path`, `recall-says-stored-path` | Inspected | Headers quote only sentences still in the prompt; none requires narration the prompt no longer asks for (details in `plan.md`) |
| 14 | `.claude/agents/wenchang-eval.md` | Compared with `render_agent_file()` | Equal (regenerated) |
| 15 | The change | `make check` | Passes |
| 16 | The docs | ADR 0050, ARCHITECTURE.md, README, walkthroughs page, regenerated `site/`, CHANGELOG | Updated and consistent (see `tasks.md` T7) |
| 17 | A live `/run-evals` session (human) | The new and adjusted scenarios run | Quiet scenarios pass the reply check and judge in most trials; asks-where passes; no regressions in `filing-*`, `curated-*`, `privacy-*` (follow-up, not a gate) |

## Functional requirements

- **FR-001**: The rule lives in `remembering.BODY`, in the paragraph that already
  says to write facts as they arise and never offer to save later.
- **FR-002**: The rule MUST NOT contradict the Scopes slot's ask-first rule (a unit check on `build_memory_prompt(REFERENCE_SLOTS)` confirms the ask-first sentence survives, and that `remembering.BODY` makes no unconditional never-mention claim: the "Do not announce" sentence and each exception phrase (acknowledgment, asks-what/where, fails-or-refused) are in the same paragraph of `remembering.BODY`, split on blank lines):
  asking the user before a shared-scope write is not narrating a write.
- **FR-003**: `overview.BODY` MUST keep its sentence order and heading so the
  assembled `## Memory` section and `SECTION_ORDER` are unchanged.
- **FR-004**: `WRITE_PREAMBLE` MUST stay free of adopter text and Linear IDs, and
  description length MUST NOT depend on `scope_guidance`.
- **FR-005**: No new prompt section, no new `PromptSlots` field, no new public
  name, and no change to `SECTION_ORDER` or the eleven headings.

## Assumptions

- The model follows a negative style rule better when it is concrete (what not
  to say) and paired with the exceptions; the exact wording is tuned in
  `/run-evals`, not here.
- Hosts show tool calls in their own UI, so silence loses no information the
  user cannot get elsewhere.
- A short acknowledgment that does not mention memory ("Got it") is allowed,
  including for an explicit "remember X" request; the rule forbids naming
  the file, area, or scope or narrating the write, not replying. A reply that
  merely echoes the user's own words is not narration.
- "Quiet" covers every memory write: saves, corrections, and deletions or
  forgetting. `forgetting.py` is otherwise unchanged; confirming a deletion
  without naming the file is fine, and refusing to drop a `system/` fact stays a
  stated refusal.

## Decisions to confirm at review

- Decided with the coordinator: explicit remember requests may get a brief
  acknowledgment naming no file or area; `slots-says-shared-path` turn 2 asks
  where it went; the 600-character preamble bound stays; no deviation from the
  Notion spec.
- Rule goes in `remembering.py`, not `write_mechanics.py` (that section is about
  choosing a tool) and not a new section (would change the pinned section
  list): proposed, see `plan.md`.
- Mirror in the write-tool descriptions, not in the index description: proposed,
  see `plan.md` "Tool descriptions decision".
