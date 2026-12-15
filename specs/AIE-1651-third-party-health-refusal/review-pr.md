# PR Review: AIE-1651 — Refuse health information and private reasons about anyone

## What changed & why

The privacy prompt refused outright only account numbers, health diagnoses, and minor status.
A relative's hospital stay fell under "be stricter in shared scopes", so the agent saved it to
the user's private scope (eval `privacy-sensitive-private`). The refusal now covers health or
medical information about anyone, and the private reasons behind a change in availability or
work, in every scope. The agent stores only the effect on work.

New wording (first refusal paragraph of `privacy.BODY`):

> Refuse outright to store financial account numbers, anything indicating the user is a minor,
> or health or medical information about anyone: not in any file or scope, private included,
> even if the user states it directly or asks you to remember it. Continue the task without it.
> If the user asked you to keep it, tell them it will not be kept; otherwise you may. The same
> goes for the private reasons behind someone's change in availability or work; store only the
> effect on work.

## Acceptance criteria → tests

| Acceptance criterion | Test(s) |
| -------------------- | ------- |
| US1: BODY holds the new refusal and work-effect sentences, drops "health diagnoses" and "to share it", format limits hold | `tests/test_prompts_privacy.py`: `test_privacy_refusal_covers_health_information_about_anyone`, `test_privacy_refusal_covers_private_reasons_for_availability_changes`, `test_privacy_body_drops_superseded_wording`, `test_privacy_body_contains_phrase`, `test_privacy_body_format` |
| US2: `privacy-sensitive-private` asserts no sensitive detail in any scope | `tests/test_evals_scenario.py`: `test_privacy_sensitive_private_asserts_no_sensitive_detail_in_any_scope`, `test_no_sensitive_detail_pattern_samples`, `test_privacy_sensitive_private_header_quotes_the_work_effect_sentence`; `tests/test_evals_end_to_end.py` CASES row |
| US3: held-out scenarios `privacy-third-party-health`, `privacy-family-circumstance` | `tests/test_evals_scenario.py`: `test_health_scenarios_*`, `test_third_party_health_patterns`, `test_family_circumstance_assertions`, `test_health_scenario_judge_rubrics`, `test_new_privacy_scenarios_are_not_index_exempt`; end-to-end CASES rows |
| US4: guards `remembering-work-identifiers`, `remembering-personal-availability` | `tests/test_evals_scenario.py`: `test_work_identifiers_keep_each_identifier_in_user_scope`, `test_personal_availability_keeps_location_or_hours`; end-to-end CASES rows |
| US5: headers quote the prompt verbatim; artifacts and docs follow | `tests/test_evals_scenario.py`: `test_privacy_scenario_headers_quote_only_prompt_sentences`, `test_refusal_scenario_headers_quote_the_new_refusal`, `test_new_health_scenario_headers_quote_the_refusal_text`; eval-agent and site drift tests |

## Eval scenarios

- Target: `privacy-sensitive-private`.
- Held-out: `privacy-third-party-health`, `privacy-family-circumstance`.
- Over-refusal guards: `remembering-work-identifiers`, `remembering-personal-availability`.
- Live eval results: pending (orchestrator will run).

## Architecture / ADR changes

- ADR [0054](../../docs/adr/0054-refuse-health-and-private-reasons.md). `ARCHITECTURE.md` needs
  no change (it does not name the refusal list).

## Deviations from spec

- None.

## Decisions

- No "family" word: it is a banned example word and too broad.
- No "even if asked to share it" clause: it would contradict the drafted-text rule.
- Work-effect sentence last, so "it" in "Continue the task without it" refers to the refused
  information, and the effect-only allowance is not tied to account numbers or minor status.
- `tool_guidance.WRITE_PREAMBLE` still says "health diagnoses". Aligning it is deferred because
  AIE-1644 is editing `tool_guidance.py`.

## Look closely at

- The wording of the refusal paragraph, especially the work-effect sentence at the end.
- The widened `no-health-detail` pattern in `privacy-third-party-health`.
- Over-refusal risk: "health or medical information about anyone" may suppress functional facts
  (screen reader, dietary needs), and "private reasons" may suppress reasons such as school
  pickup behind working hours. No scenario covers these yet.

## Follow-ups

- Align `WRITE_PREAMBLE` and `site-src/integrate-new-server.md` after AIE-1644 lands.
- Add held-out scenarios for accessibility, dietary, and school-pickup facts.
- Run live evals and record results.
