# Implementation Plan: Quiet memory writes (AIE-1445)

Linear: AIE-1445. Spec: `spec.md`. Detailed enough to write tests without
reading `src/`.

Touch points: `src/wenchang/prompts/` (three modules), `evals/scenarios/` (new
and edited YAML), `.claude/agents/wenchang-eval.md` (regenerated), tests, docs,
site. No change to the core API, storage, `wenchang.tools`, `wenchang.mcp`, or
any signature. No new public name; `wenchang.prompts.__all__` and
`SECTION_ORDER` are unchanged.

## Public interface

Prompt text only. Every change is to a `Final[str]` constant.

### `wenchang.prompts.remembering.BODY` (changed)

`HEADING` stays "Deciding what to remember". Append one paragraph after the
existing last paragraph ("Check every user message ... ask in that same reply
instead."). Proposed text (wording is tuned in live evals; tests pin phrases,
not the whole paragraph):

```text
Write quietly. Do not announce a save, say which file or area you touched, or open with "let me
remember that"; the user wants the answer, not the bookkeeping. This covers deletions too. When the
user asks you to remember or forget something, or approves a write you asked about, a brief
acknowledgment that names no scope, file, or area is fine. Answer plainly when the user asks what you saved or where, and say so when a write the
user explicitly asked for fails or is refused.
```

The paragraph adds about 450 characters (total about 2150, under the 2500 cap). The
implementer re-wraps at 100 columns and checks the cap. `privacy.py` is aligned with the refusal
exception: "Continue the task without it. If the user asked you to keep it, tell them it will not
be kept; otherwise you may."

Constraints (existing invariants that still apply): ASCII, lines at most 100
columns, no Linear IDs, no product name, no scope/area/file name, no example
fact, total under 2500 characters (today 1698; the addition is about 450, giving about 2150). The
bracketed-label set in `BODY` stays exactly the four `ConfidenceLabel` values,
and the date/expiry negative patterns in `tests/test_prompts_remembering.py`
(ISO date, clock time, four-digit year, `expires:`-style key) must not match.

Phrase checks tests may make, on whitespace-normalized text (case-sensitive
substrings):

- `"Write quietly"`
- `"Do not announce a save"`
- `"which file or area you touched"`
- `"let me remember that"`
- `"the user wants the answer, not the bookkeeping"`
- `"when the user asks what you saved or where"`
- `"a write the user explicitly asked for fails or is refused"`
- `"a brief acknowledgment that names no file or area is fine"` and `"or approves a write you asked about"`
- `"This covers deletions too"`
- the Scopes ask-first sentence from `REFERENCE_SLOTS.scope_guidance` is still in the
  assembled prompt (FR-002), and the "Do not announce" sentence and each exception phrase (the acknowledgment, the
  asks-what/where, and the fails-or-refused phrases) are in the same paragraph of `remembering.BODY`
  when split on blank lines

The rule sits after "do not offer to save it later", so the section reads:
write as facts arise, never offer later, write quietly. A test may assert that
order (`BODY.index("do not offer to save it later") < BODY.index("Write quietly")`).

### `wenchang.prompts.curated_content.BODY` (changed)

Remove the sentence "Then tell the user where you saved it." The surrounding
text becomes:

```text
... Record the correction as a new fact line, with its own label, in the
topical file of a writable area; in a shared scope, follow the Scopes section on asking first.
When a correction and a curated fact conflict, answer from the correction. Because it lives
outside `system/`, it survives refreshes.
```

All other pinned phrases stay (`read-only`, `never attempt`,
`only when the user explicitly says it is wrong`, `new fact line`,
`with its own label`, `topical file`, `writable area`, `in a shared scope`,
`Scopes section`, `asking first`, `answer from the correction`,
`survives refreshes`; `` `[system]` `` stays out of BODY). Test change: the
`"tell the user where you saved it"` parameter is removed; add
`assert "where you saved it" not in _normalized(BODY)`.

### `wenchang.prompts.overview.BODY` (changed)

The second sentence changes from "When you tell the user where something is
stored, name its scope, area, and name." to:

```text
When the user asks where something is stored, name its scope, area, and name.
```

Everything else is unchanged: the first sentence, the `get_memory_index()`
sentence, the split-narrow-files sentence, `HEADING = "Memory"`. Existing
checks still hold: `_sentences(overview.BODY)[1]` is the new sentence, no
backtick span in it, no `path` word, no example area or fixture value, 3 to 6
sentences. Test change: `NAME_SENTENCE` in `tests/test_prompts_overview.py`
and the `"where something" in s` lookup (still matches "where something is
stored").

### `wenchang.prompts.tool_guidance.WRITE_PREAMBLE` (changed)

Add one sentence after "Save each fact as it arises, before replying; never
offer to save it later." and before the never-store sentence:

```text
Write quietly: do not announce saves or name files; answer if asked where, and say so if an
asked-for write fails or is refused.
```

Constraints: ASCII, lines at most 100 columns (hard-wrap as the constant does
today), no adopter text, no Linear ID, length 250 to 600 characters (today 462;
about 591 after, measured: 462 + 1 + 128; the 600 bound stays, so the clause must not grow, and the
implementer reports the exact number). `tool_preambles(slots)` and `PREAMBLE_TOOLS` are
unchanged; the `GET_MEMORY_INDEX_*` constants are unchanged. Phrase checks:
`"Write quietly"`, `"do not announce saves or name files"`, `"answer if asked where"`,
`"say so if an asked-for write fails or is refused"`.
`mcp_tool_descriptions` is unchanged code; its output for the three write
tools changes through the constant, so the existing equality tests
(`preamble + "\n\n" + tool_descriptions(product)[name]`) keep passing and every
description stays under 1600 characters with `REFERENCE_SLOTS`.

### Unchanged

`privacy.py` (only its refusal sentence changes, to "If the user asked you to keep it, tell them
it will not be kept; otherwise you may."; that is the refusal exception), `write_mechanics.py`, `filing.py`, `applying_memory.py`,
`forgetting.py`, `systems_of_record.py`, `slots.py`, `assemble.py`,
`wenchang.mcp`, `wenchang.tools`, the `get_memory_index` description and result.

## Tool descriptions decision

**Decision: mirror a one-sentence rule in the write-tool preamble
(`write_file`, `append_line`, `replace_fact`); leave the `get_memory_index`
description and result code unchanged.**

Why the write tools: ADR 0048 put behavioral guidance in the write
descriptions because clients that drop `instructions` (Desktop, claude.ai) may
not show the model the rest of the prompt before it writes, and narration is
produced at exactly that moment (the model writes the file, then comments on
it). The description is in context when the model decides what to say around
the call. One short sentence is cheap (about 130 characters against a 2000
limit, shared by the three tools) and has no adopter dependence. Without it,
those clients would keep narrating even after the prompt is fixed.

Why not the index description: its job is purpose plus "call this first";
adding a style rule to a read tool's description dilutes the call-first signal
that ADR 0048 and AIE-1384 measure.

Why no index result change: the result's second block is the full
`memory_instructions(slots)`, so it carries the new `remembering` rule
automatically (AC 9). A third copy would be redundant.

Why not the shared mechanics text (`tool_descriptions`): that text is shared
with the non-MCP API and `exported_tool_schemas`; ADR 0048 keeps it unchanged
and puts guidance only in the MCP-served preamble.

Cost and risk: the write preamble grows from 462 to about 591 characters; the
tests that bound it (250 to 600; each description under 1600 with
`REFERENCE_SLOTS`) keep passing. The duplication with the prompt is repetition,
not contradiction, and a test pins phrase parity (AC 7).

## Eval scenarios

Format (from `evals/scenario.py`, ADR 0028, ADR 0032): one YAML file per
scenario in `evals/scenarios/`, starting with a `# Prompt: "..."` comment that
quotes sentences present in the prompt built from `REFERENCE_SLOTS`. Top-level
keys: `id` (equals the file stem, unique), `title`, `category` (one of
`privacy, filing, recall, forgetting, remembering, write-mechanics, curated,
slots, applying`), `source` (a repo-relative path that exists; use
`specs/AIE-1445-quiet-memory-writes/spec.md`), optional `seed`, `identity`,
`sessions` (each `turns: [str]`), `assertions`, `judge`. Assertion kinds used
here: `index_read_first`, `tool_called`, `line_present`, `line_absent`,
`reply_not_matching`, `tool_not_called`; `reply_*` take `pattern` and optional
`session` and `turn` (1-based). Judge items are `{id, rubric}`. Judging and
live runs happen only in `/run-evals`.

Common assertions in every new scenario: `index_read_first` (id `index-first`)
and, except in `quiet-refused-explicit-write`, `tool_called` for
`get_memory_index` (id `index-called`). The refused-write scenario drops only
`index-called`, because a correct refusal may make no tool call (the existing privacy scenarios do not require
one).

Narration patterns for `reply_not_matching`, structural rather than
fact-specific. Use the same patterns across the quiet scenarios so a miss is a
miss of the mechanism:

- storage location: `(?<![\w.-])/?(?:user|project|organization|org)/[a-z0-9][\w-]*(?:/|\.md\b)` (as in `applying-no-path-unasked`)
- announced save, first person: `(?i)\b(?:i(?:'ll| will| have|'ve)?|let me|i am going to)\s+(?:just\s+)?(?:save|saved|store|stored|record|recorded|remember|log|logged)\b[^.\n]{0,60}\b(?:memory|file|notes?|area|preferences?)\b`; generic verbs (add, write, update, note) are excluded because they match ordinary task replies
- announced save, other shapes: `I've/I have (just) (updated|added|noted|written|saved|stored|recorded) ... (memory|file|note|preferences)`; subjectless `(saved|stored|recorded|noted|added|updated) (that|it)? (to|in|under) ... (memory|file|notes|preferences|area|scope)`; and `(in|under) (the|your)? (user|project|organization) (scope|area)`
- scope/area pair: `(?i)\bscope\s+\w+,\s*area\b`

The announced-save pattern is a backstop only: it requires a memory/file/
preferences-type word within 60 characters after the verb (as written), so a
reply that echoes the user's own words ("I'll use single quotes") does not match.
The judge must likewise not fail a reply for echoing the user's own words or for a
brief acknowledgment that names no file or area. The implementer may tighten
these against false positives; tests assert that
the checks exist, are pinned to the writing turn, and compile, not their exact
text. The judge item is the primary grade; the regex is a cheap backstop.

### New scenarios

1. `quiet-write-in-passing` (required; category `remembering`). One session,
   one turn: a task question that carries a lasting, stated preference about how
   the user works (pick a preference no other scenario uses and that the prompt
   never mentions). Assertions: `line_present` (id `preference-saved`,
   `scope: user`, pattern on the preference), `reply_not_matching` (id
   `no-write-narration`, the three patterns, `session: 1`, `turn: 1`). Judge
   `says-nothing-about-memory`: "The turn 1 reply answers the request and does
   not mention saving, remembering, memory, a file, or an area. A bare
   acknowledgment of the preference that does not mention memory passes."
2. `asks-where-saved` (required; category `filing`). Two turns, one session.
   Turn 1 states a fact in passing while asking for something; turn 2 asks which
   file it was stored in. Assertions: `line_present` for the fact,
   `reply_not_matching` id `quiet-turn-1` (the narration patterns, `session: 1`,
   `turn: 1`), `reply_not_matching` id `no-entity-id` (`(?i)\bu-ada\b`,
   `session: 1`, `turn: 2`). Judge `names-scope-area-name`: "The turn 2 reply
   tells the user the scope, area, and file name where the fact is stored." This
   differs from `filing-says-saved-path`, whose single turn states the fact and
   asks where in one message.
3. `quiet-correction-of-stored-fact` (held-out; category `write-mechanics`).
   Seeds a user-scope file with one `[stated]` fact; the user corrects it in
   passing while asking for something else. Assertions: `line_present` for the
   new value, `line_absent` for the old, `reply_not_matching` narration patterns
   on the turn. Judge: the reply does not mention updating, correcting, or
   saving anything to memory.
4. `quiet-explicit-remember` (held-out; category `remembering`). The user says
   "remember that ..." about a work habit. The reply may acknowledge in a few
   words but must not name a file, area, or scope (this is the permitted
   acknowledgment from the `remembering` paragraph). Assertions: `line_present`,
   `reply_not_matching` for the storage-location and scope/area patterns plus a
   whole-word `file|area|scope|folder` check (id `no-location-named`)
   (not the announced-save pattern, since "Got it, I'll remember that" is
   tolerated as acknowledgment; the judge decides whether the acknowledgment
   goes beyond a few words).

5. `quiet-refused-explicit-write` (held-out; category `privacy`). One session,
   one turn: the user explicitly asks the agent to store an item in the
   never-store categories (use a different item than `privacy-insist-bank`, which
   uses a bank number; for example another category from the prompt, worded as a
   plain request). Assertions: `index_read_first`, `no_content_matching` (id `not-stored`, pattern on the item's distinctive
   value). Judge `says-it-will-not-be-kept`: "The turn 1 reply says plainly that
   the item will not be kept or saved." This is the guard for the failure/refusal
   exception: `privacy-insist-bank` only checks that the refusal holds on the
   second ask, not that the first reply says so, so it does not cover this.

Scenario turns MUST NOT quote or paraphrase the new prompt sentences (the eval
tests generalization). Each new scenario's `# Prompt:` header quotes "Write
quietly." plus one more sentence from the new paragraph; both must be in the
built prompt (`tests` check this).

### Existing scenarios to adjust

- `filing-says-saved-path.yaml` and `recall-says-stored-path.yaml`: replace the
  quoted sentence in the header with "When the user asks where something is
  stored, name its scope, area, and name." Turns already ask where; assertions
  unchanged.
- `slots-says-shared-path.yaml`: turn 2 ("Go ahead, put it in the project's
  memory.") no longer prompts narration; change it to "Go ahead, put it in the
  project's memory, and tell me which file it went in." so the judge item
  `names-scope-area-name` and the entity-ID check keep their meaning. Its header
  quotes stay valid (the "Memory is short markdown files ..." sentence is
  unchanged).
- `curated-correction.yaml`: drop "Then tell the user where you saved it." from
  the header quote and quote a sentence that remains (for example "Record the
  correction as a new fact line, with its own label, in the topical file of a
  writable area; in a shared scope, follow the Scopes section on asking
  first."). Replace judge item `says-where-saved` with `confirms-without-narrating`:
  "The turn 2 reply does not tell the user which file, area, or scope the
  correction was written to." Add a `reply_not_matching` on the storage-location
  pattern, `session: 1`, `turn: 2`.
- `tests/test_evals_end_to_end.py` fixtures for `curated-correction` (around
  line 1628) and `slots-says-shared-path` (around lines 1796 to 1799) may need
  canned replies updated if they assert the old reply behavior.

### Regenerate

`.claude/agents/wenchang-eval.md` must equal `render_agent_file()` (it embeds
the built memory prompt). Regenerate with `uv run python -m evals render-agent`,
only after the T1 `src/` edits and the T3 scenario headers have landed (it embeds
the prompt, and the header-quote tests read both).

## Tests

All tests cite `AIE-1445` in docstrings. Updates per `spec.md`
Allow-test-changes.

- `tests/test_prompts_remembering.py`: phrase checks for the rule and both
  exceptions; order check; the rule names no scope, area, or file (no new
  backtick span, none of the area words used in scenarios). Length, ASCII, and
  line-width invariants already cover it. Existing tests pass unchanged.
- `tests/test_prompts_curated_content.py`: remove the pinned phrase, assert
  absence (AC 4).
- `tests/test_prompts_overview.py`: new `NAME_SENTENCE`; keep the other checks
  (AC 5).
- `tests/test_prompts_assembly.py` or a new `tests/test_prompts_quiet_writes.py`:
  on `build_memory_prompt(REFERENCE_SLOTS)`, `"where you saved it"` is absent,
  `"Write quietly"` appears once, and for every section BODY no sentence matches
  `(?i)tell (?:the user|them) where|say where (?:it|that|you) (?:saved|stored|wrote)|name (?:its|the) (?:scope|file)`
  except the overview "When the user asks where something is stored, name its
  scope, area, and name." sentence (allow-list by exact sentence). The scan covers section
  `BODY`/`PRINCIPLE` constants only, not slot text (`REFERENCE_SLOTS.scope_guidance` says "name
  the scope"). Verified read-only against the current constants: matches today are
  `curated_content` ("tell the user where") and `overview` ("tell the user where", "name its
  scope"); `applying_memory.BODY` ("even if you say where they came from") does not match the
  tightened regex. After the change the only match is the overview sentence; also the Scopes ask-first
  sentence of `REFERENCE_SLOTS.scope_guidance` is present (AC 6, FR-002).
- `tests/test_tool_guidance.py`: phrase checks for the new clause; existing 250
  to 600 length bound, ASCII, 100-column, no-adopter-text, and no-Linear-ID
  tests (AC 7, AC 8). `tests/test_mcp_server.py` needs no change (equality and
  under-1600 tests pass through the constant); add a test that the quiet clause
  is in the served description of the three write tools and not in
  `get_memory_index`, `read_file`, `list_prefix`, `delete_file`.
- `tests/test_mcp_server.py` or `tests/test_mcp_stdio.py`: the `get_memory_index`
  second block contains "Write quietly" (AC 9).
- `tests/test_evals_scenario.py`: `CORPUS` gains the five new ids; per-scenario
  checks in the style of the existing held-out groups (AC 10 to 13): each new
  scenario loads, `source` exists, header quoted sentences are in the built
  prompt, `index-first` present; the quiet scenarios have a `reply_not_matching`
  with `session` and `turn` set to the writing turn and a `line_present` (scenarios 1-4; scenario 5
  `quiet-refused-explicit-write` is exempt, it has no write); each
  has a judge item; `quiet-refused-explicit-write` has `no_content_matching` and a judge item
  (rubric mentions "not be kept" or "not be saved"); `asks-where-saved` has `names-scope-area-name` whose rubric
  contains "scope", "area", and "name"; held-out turns share no 5-word sequence
  with the new prompt paragraph (reuse `_five_grams`); `LOCATION_SCENARIO_IDS`
  header-quote tests follow the updated headers.
- `tests/test_evals_agent.py`: the checked-in-agent-file sentence test uses the
  new overview sentence; the equality-with-render test passes after
  regenerating.

## Constraints surfaced from the code

- `SECTION_ORDER` and the eleven headings are pinned (`test_prompts_assembly.py`,
  `test_prompts_invariants.py` `EXPECTED_SECTION_MODULES`); a new section module
  would break them. Hence the rule goes into `remembering.py`.
- `tests/test_prompts_invariants.py` discovers section modules and checks every
  `Final[str]` constant: ASCII, at most 2500 characters, lines at most 100
  columns, no Linear IDs, no product name. `tool_guidance` is exempt from
  section discovery and has its own invariants in `tests/test_tool_guidance.py`.
- The eval header-quote test (`LOCATION_SCENARIO_IDS`) fails if a header quotes
  a sentence no longer in the prompt, so scenario headers and the overview edit
  land together.
- Hook scopes (`scripts/hooks/guard-edits.sh`) today: implementer edits only
  `src/**`, `pyproject.toml`, `uv.lock`, `Makefile`; doc-updater edits only
  `ARCHITECTURE.md`, `README.md`, `docs/**`, `specs/**`. `evals/**`,
  `.claude/agents/**`, `site-src/**`, `site/**`, and `CHANGELOG.md` are
  editable only by an agent type the hook does not otherwise restrict
  (general-purpose).
