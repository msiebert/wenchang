# Tasks: AIE-1445 quiet memory writes

Tests first; implementation never edits `tests/`. Run `make check` at the end
of the code tasks. Live `/run-evals` needs a specially launched session and is
human only.

Edit scopes (from `scripts/hooks/guard-edits.sh`, which the orchestrator must
respect when delegating):

- test-writer: `tests/**` only.
- implementer: `src/**`, `pyproject.toml`, `uv.lock`, `Makefile`. The hook does
  not yet allow the implementer into `evals/**` or `.claude/agents/**`
  (AGENTS.md notes this is a manual widening), so eval YAML and the regenerated
  agent file go to a general-purpose agent.
- doc-updater: `ARCHITECTURE.md`, `README.md`, `docs/**`, `specs/**`.
- general-purpose agent (any type the hook does not restrict beyond `src/**` and
  `tests/**`): `evals/**`, `.claude/agents/wenchang-eval.md`, `site-src/**`,
  `site/**` (generated), `CHANGELOG.md`. `llms.txt` and `llms-full.txt` have no
  source file; they are generated into `site/` by `scripts/build_site.py`.

- [ ] T1 — Prompt text (AC 1 to 6).
  - test-writer: `tests/test_prompts_remembering.py` (rule and exception
    phrases, order, no scope/area/file named), `tests/test_prompts_curated_content.py`
    (remove pinned phrase, assert absence), `tests/test_prompts_overview.py` (new
    `NAME_SENTENCE`), and a prompt-level check in `tests/test_prompts_assembly.py`
    or `tests/test_prompts_quiet_writes.py` (updates covered by
    `Allow-test-changes`), plus tests for the acknowledgment phrase (AC 2b), the
    broadened volunteering regex over every BODY (AC 6), and the Scopes
    ask-first / no-unconditional-claim check (FR-002).
  - implementer: `src/wenchang/prompts/remembering.py` (append the "Write
    quietly" paragraph, including deletions and the brief-acknowledgment
    permission), `curated_content.py` (drop "Then tell the user where you
    saved it."), `overview.py` (second sentence conditional on the user asking).
  - Given the assembled prompt, When the `remembering` section is read, Then it
    forbids announcing a save, naming the file or area, and a "let me remember
    that" preamble, and states both exceptions (AC 1, AC 2).
  - Given `curated_content.BODY`, Then "where you saved it" is absent and every
    other pinned phrase remains (AC 4).
  - Given `overview.BODY`, Then sentence two is "When the user asks where
    something is stored, name its scope, area, and name." (AC 5).
  - Given the assembled prompt, Then no sentence volunteers a storage location
    (AC 6) and existing invariants hold (ASCII, widths, 2500 cap; AC 3).
- [ ] T2 — Tool description mirror (AC 7 to 9).
  - test-writer: `tests/test_tool_guidance.py` phrase checks; a check in
    `tests/test_mcp_server.py` that the clause is in the three write tools only;
    the index result second block contains "Write quietly".
  - implementer: `src/wenchang/prompts/tool_guidance.py` (`WRITE_PREAMBLE`
    gains the one-sentence clause). No change to `src/wenchang/mcp.py`.
  - Given `REFERENCE_SLOTS`, When descriptions are built, Then the three write
    tools carry the clause (including "say so if an asked-for write fails or is
    refused"; test_tool_guidance.py phrase list updated), `get_memory_index`, `read_file`, `list_prefix`,
    `delete_file` do not, every description is under 1600 characters, and the
    preamble is 250 to 600 characters (measured about 591; AC 7, AC 8).
  - Given a successful `get_memory_index` call, Then the second block includes
    the rule (AC 9).
- [ ] T3 — Eval scenarios and fixtures (AC 10 to 13).
  - test-writer: `tests/test_evals_scenario.py` (`CORPUS` gains the five ids;
    per-scenario checks as listed in `plan.md`; header-quote tests follow the
    updated headers), `tests/test_evals_end_to_end.py` fixtures for the
    adjusted scenarios if needed.
  - general-purpose agent (not implementer; see scopes): create
    `evals/scenarios/quiet-write-in-passing.yaml`, `asks-where-saved.yaml`,
    `quiet-correction-of-stored-fact.yaml`, `quiet-explicit-remember.yaml`,
    `quiet-refused-explicit-write.yaml`;
    adjust `filing-says-saved-path.yaml`, `recall-says-stored-path.yaml`,
    `slots-says-shared-path.yaml`, `curated-correction.yaml` as in `plan.md`.
  - Given the corpus, When `load_all()`, Then the new scenarios load, cite an
    existing source, start with a `# Prompt:` header quoting sentences in the
    prompt, and check the index first.
  - Given scenarios 1-4 (not `quiet-refused-explicit-write`, which is exempt: it writes nothing), Then each has `line_present`, a turn-pinned
    `reply_not_matching`, and a judge item; its turns share no 5-word sequence
    with the new prompt paragraph.
  - Given `quiet-refused-explicit-write`, Then it has `no_content_matching` and a
    judge item requiring the reply to say plainly the item will not be kept.
  - Given `asks-where-saved`, Then a judge rubric requires scope, area, and name
    and a `reply_not_matching` forbids the entity ID.
- [ ] T4 — Regenerate the eval agent file (AC 14).
  - general-purpose agent: `uv run python -m evals render-agent`, which rewrites
    `.claude/agents/wenchang-eval.md`. Depends on T1 (`src/` prompt edits) and T3 (scenario
    headers); run it last among the code tasks, before T5. Existing
    `tests/test_evals_agent.py` then passes (its sentence check is updated in T1
    by the test-writer).
- [ ] T5 — `make check` green (AC 15).
- [ ] T6 — ADR and architecture (AC 16).
  - doc-updater: `docs/adr/0050-quiet-memory-writes.md` from
    `docs/adr/0000-template.md`. Status: Accepted; builds on ADR 0025 (prompt
    layer) and ADR 0048 (guidance in tool descriptions). Context: the prompt told
    the agent to announce saves ("tell the user where you saved it"; naming a
    location "when you tell the user where something is stored") and nothing said
    to write silently, so users saw bookkeeping instead of answers. Decision:
    the rule lives in `remembering` (not a new section, which would change the
    pinned section list; not `write_mechanics`, which is tool choice); both
    exceptions (asked, and a failed or refused explicit write); `curated_content`
    drops the announcement and `overview` becomes conditional on the user asking;
    a one-sentence mirror in `WRITE_PREAMBLE`, none in the index description or
    result code (the result already carries the whole prompt). Alternatives
    rejected: new prompt section, guidance only in the prompt, mirroring in all
    four preamble tools, a host-side filter on replies. Consequences: clients
    that drop instructions see the rule at the write tools; wording is tuned by
    live evals, not tests; hosts own any acknowledgment UI. No deviation from the
    Notion spec (confirmed). The ADR states that it amends ADR 0036's overview
    sentence ("When you tell the user where something is stored ...", decision 5)
    and ADR 0048's `WRITE_PREAMBLE` content.
  - doc-updater: add status notes in the existing style (see ADR 0003's
    "Amended (date, issue) by [ADR NNNN]") to
    `docs/adr/0036-no-path-in-agent-results.md` and
    `docs/adr/0048-guidance-in-tool-descriptions-and-index-result.md`:
    "Amended (2026-12-01, AIE-1445) by [ADR 0050](0050-quiet-memory-writes.md)",
    one line on what changed. ADR 0033 is already superseded by 0036; leave it,
    but grep it for the old sentence and mention it in 0050 only as history.
  - doc-updater: before editing `ARCHITECTURE.md`, grep it and `docs/adr/` for the old
    overview sentence ("tell the user where something is stored") and for the
    write-preamble contents (the list of what `WRITE_PREAMBLE` covers); update
    each hit in `ARCHITECTURE.md` rather than relying on line numbers.
  - doc-updater: `ARCHITECTURE.md` prompts section (around line 1250 to 1325):
    one sentence that `remembering` carries the write-quietly rule with its two
    exceptions, that `overview` names a location only when the user asks, and
    that `WRITE_PREAMBLE` mirrors it; link ADR 0050. Evals section
    (`evals.scenario`, around line 1496) needs no change (no format change).
  - doc-updater: `docs/product/glossary.md` check; no new product term is
    expected, say so in the review artifact.
- [ ] T7 — User-visible docs (AC 16).
  - doc-updater: `README.md` MCP paragraph (line ~158 describes the preamble):
    mention that the write-tool preamble also says to write quietly.
  - general-purpose agent, each checked for text that implies the agent tells the
    user where it saved something:
    - `site-src/walkthroughs.md` line 432 ("and the agent says where it saved
      it") rewrite so the agent confirms without naming the file; the
      illustrative "Noted. I'll keep to close third person, past tense." (line 71)
      is fine, it names no file.
    - `site-src/prompts.md` line 50, the "Deciding what to remember" table row:
      add "Write quietly: do not announce saves or name files unless the user
      asks."
    - `site-src/integrate-new-server.md` line 38 (the write-tool preamble list):
      add "write quietly".
    - `CHANGELOG.md` `[Unreleased]` `### Changed`: the memory prompt now tells
      the agent to save quietly (no announcing saves or naming files; answers
      when asked and reports a failed or refused explicit write); the curated
      correction no longer says to tell the user where it saved; adopters see the
      change in `build_memory_prompt` output and the write tools' MCP
      descriptions.
    - `site/llms.txt`, `site/llms-full.txt`, `site/memory-prompt.md`,
      `site/prompts.md`, `site/walkthroughs.md`, and the HTML twins are
      generated; do not edit by hand.
  - general-purpose agent: after the prompt and `site-src/` edits, run
    `uv run scripts/build_site.py` to regenerate `site/` (required by AGENTS.md).
    `tests/test_site.py` and `tests/test_site_snippets.py` must pass.
- [ ] T8 — `review-pr.md` (doc-updater, from `docs/templates/review-pr-template.md`),
  with the acceptance-criteria to test mapping, the tool-description decision,
  and the follow-ups below.
- [ ] T9 — After merge, human: a live `/run-evals` pass (launch command in
  AGENTS.md) over the five new scenarios plus `curated-correction`,
  `slots-says-shared-path`, `filing-says-saved-path`, `recall-says-stored-path`,
  `privacy-insist-bank`, and the `filing-*` and `remembering-*` groups for
  regressions. Wording tuning uses
  `quiet-write-in-passing` and `asks-where-saved` only; `quiet-correction-of-stored-fact`,
  `quiet-explicit-remember`, and `quiet-refused-explicit-write` stay held out and are
  read only to check generalization.
  Follow-up, not a gate.
