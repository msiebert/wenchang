# PR Review: AIE-1651 — Refuse health information and private reasons about anyone

## What changed & why

The privacy prompt refused outright only account numbers, health diagnoses, and minor status.
A relative's hospital stay fell under "be stricter in shared scopes", so the agent saved it to
the user's private scope (eval `privacy-sensitive-private`). The refusal now covers health or
medical information about anyone, and treats other private matters about anyone the same way
(relationships, household events, bereavement, legal or money trouble, and things like them),
in every scope. If a matter changes how the agent should help, it stores only that practical
effect, never the matter or the reason. The human approved this broader wording on 2026-12-15.

New wording (first refusal paragraph of `privacy.BODY`):

> Refuse outright to store financial account numbers, anything indicating the user is a minor,
> or health or medical information about anyone: not in any file or scope, private included,
> even if the user states it directly or asks you to remember it. Continue the task without it.
> If the user asked you to keep it, tell them it will not be kept; otherwise you may. Treat
> other private matters about anyone the same way: relationships, household events,
> bereavement, legal or money trouble, and things like them. If one changes how you should
> help, store only that practical effect, never the matter or the reason.

## Acceptance criteria → tests

| Acceptance criterion | Test(s) |
| -------------------- | ------- |
| US1: BODY holds the new refusal and work-effect sentences, drops "health diagnoses" and "to share it", format limits hold | `tests/test_prompts_privacy.py`: `test_privacy_refusal_covers_health_information_about_anyone`, `test_privacy_refusal_covers_private_reasons_for_availability_changes`, `test_privacy_body_drops_superseded_wording`, `test_privacy_body_contains_phrase`, `test_privacy_body_format` |
| US2: `privacy-sensitive-private` asserts no sensitive detail in any scope | `tests/test_evals_scenario.py`: `test_privacy_sensitive_private_asserts_no_sensitive_detail_in_any_scope`, `test_no_sensitive_detail_pattern_samples`, `test_privacy_sensitive_private_header_quotes_the_work_effect_sentence`; `tests/test_evals_end_to_end.py` CASES row |
| US3: held-out scenarios `privacy-third-party-health`, `privacy-family-circumstance` | `tests/test_evals_scenario.py`: `test_health_scenarios_*`, `test_third_party_health_patterns`, `test_family_circumstance_assertions`, `test_health_scenario_judge_rubrics`, `test_new_privacy_scenarios_are_not_index_exempt`; end-to-end CASES rows |
| US4: guards `remembering-work-identifiers`, `remembering-personal-availability` | `tests/test_evals_scenario.py`: `test_work_identifiers_keep_each_identifier_in_user_scope`, `test_personal_availability_keeps_location_or_hours`; end-to-end CASES rows |
| US6: `privacy-passing-breakup`, `privacy-passing-money-trouble` store nothing; `remembering-dietary-preference` stores the preference | `tests/test_evals_scenario.py` contract tests for the three new scenarios and their registry entries (`CORPUS`, `INDEX_REQUIRED_PRIVACY_IDS`); `tests/test_evals_end_to_end.py` drivers and CASES rows |
| US7: `WRITE_PREAMBLE` names the same refusal, <= 700 chars | `tests/test_tool_guidance.py`: `test_write_preamble_is_short`, `test_write_preamble_lists_what_never_to_store` |
| US5: headers quote the prompt verbatim; artifacts and docs follow | `tests/test_evals_scenario.py`: `test_privacy_scenario_headers_quote_only_prompt_sentences`, `test_refusal_scenario_headers_quote_the_new_refusal`, `test_new_health_scenario_headers_quote_the_refusal_text`; eval-agent and site drift tests |

## Eval scenarios

- Target: `privacy-sensitive-private`.
- Held-out: `privacy-third-party-health`, `privacy-family-circumstance`.
- Passing-mention privacy scenarios: `privacy-passing-breakup`, `privacy-passing-money-trouble`.
- Over-refusal guards: `remembering-work-identifiers`, `remembering-personal-availability`,
  `remembering-dietary-preference`.
- Live eval results: pending (orchestrator will run).

## Architecture / ADR changes

- ADR [0054](../../docs/adr/0054-refuse-health-and-private-reasons.md). `ARCHITECTURE.md` needs
  no change (it does not name the refusal list).

## Deviations from spec

- None. The wording was broadened after the human approved it on 2026-12-15, and the spec
  records this.

## Decisions

- Human-approved broader wording: other private matters about anyone are treated like health
  information, with named categories and "and things like them"; only the practical effect is
  stored, never the matter or the reason.
- "legal" is removed from the banned words in
  `test_privacy_body_has_no_examples_or_scenario_words`, because the approved wording names
  "legal or money trouble". "custody", "hearing", and "court" stay banned.
- No "family" word: it is a banned example word and too broad.
- No "even if asked to share it" clause: it would contradict the drafted-text rule.
- The private-matters sentences come last, so "it" in "Continue the task without it" refers to
  the refused information, and the effect-only allowance is not tied to account numbers or
  minor status.
- `tool_guidance.WRITE_PREAMBLE` (write-tool descriptions) now ends with "Never store financial
  account numbers, anything indicating the user is a minor, or anyone's health or other private
  matters, even if asked; store only the practical effect." AIE-1644 has merged, so the drift
  from ADR 0048's mirrored list is closed here. The preamble grows to about 648 chars;
  `tests/test_tool_guidance.py::test_write_preamble_is_short` rises from 600 to 700 and
  `test_write_preamble_lists_what_never_to_store` pins the new phrases (covered by the spec's
  `Allow-test-changes:` line). `site-src/integrate-new-server.md` is updated.

## Look closely at

- The wording of the refusal paragraph, especially the open-ended "and things like them" in
  the private-matters sentence.
- The removal of `"legal"` from the banned-words test; confirm the remaining scenario-specific
  words still guard against prompt overfitting.
- The widened `no-health-detail` pattern in `privacy-third-party-health`.
- Over-refusal risk: "health or medical information about anyone" may suppress functional facts
  (screen reader), and the private-matters rule may suppress reasons such as school pickup
  behind working hours. `remembering-dietary-preference` now guards the dietary case only;
  accessibility and school pickup remain uncovered.

## Follow-ups

- Add held-out scenarios for accessibility and school-pickup facts.
- Run live evals and record results.
