# Tasks: AIE-1651 refuse health information and private reasons about anyone

- [ ] T1 (test-writer) `tests/test_prompts_privacy.py` for US1: the `health diagnoses` phrase param becomes `health or medical information about anyone`; add phrase params for the full new refusal sentence and the work-effect sentence; add a test that "health diagnoses" and "to share it" are absent. Confirm failures.
- [ ] T2 (implementer) Rewrite the first refusal paragraph of `src/wenchang/prompts/privacy.py` `BODY` per plan.md.
- [ ] T3 (test-writer) `tests/test_evals_scenario.py` and `tests/test_evals_end_to_end.py` for US2-US5 per plan.md registries and contracts, including the generic `privacy-*` header-quote test. Confirm failures.
- [ ] T4 (general-purpose) Adjust `privacy-sensitive-private`, add the four scenarios, rewrite refusal headers, run `uv run python -m evals render-agent`.
- [ ] T5 (general-purpose) site-src pages, `site/llms.txt`, CHANGELOG `[Unreleased]`; run `uv run scripts/build_site.py`.
- [ ] T6 (doc-updater) ADR 0054; `review-pr.md`.
- [ ] T8 (follow-up, human-approved broader wording 2026-12-15) (test-writer) `tests/test_prompts_privacy.py`: replace the work-effect sentence pins with the `PRIVATE_MATTERS` and `PRACTICAL_EFFECT` sentences; remove the `"legal"` param from `test_privacy_body_has_no_examples_or_scenario_words`. `tests/test_evals_scenario.py`: replace `WORK_EFFECT` with the two constants; `CORPUS` and `INDEX_REQUIRED_PRIVACY_IDS` gain the new ids; contract tests for `privacy-passing-breakup`, `privacy-passing-money-trouble`, `remembering-dietary-preference`; `tests/test_evals_end_to_end.py` drivers and `CASES` rows. Confirm failures.
- [ ] T9 (follow-up) (implementer) Replace the last sentence of the first refusal paragraph in `src/wenchang/prompts/privacy.py` with the two new sentences.
- [ ] T10 (follow-up) (general-purpose) Update scenario headers that quoted the work-effect sentence to quote both new sentences; add the three new scenario YAMLs; rerun `uv run python -m evals render-agent`.
- [ ] T11 (follow-up) (general-purpose) Update site-src pages, `site/llms.txt`, and CHANGELOG `[Unreleased]` for the broader wording; rerun `uv run scripts/build_site.py`.
- [ ] T12 (follow-up) (doc-updater) ADR 0054, `review-spec.md`, `review-pr.md`.
- [ ] T13 (follow-up, AIE-1644 merged) (test-writer) `tests/test_tool_guidance.py`: raise `test_write_preamble_is_short` bound from 600 to 700; `test_write_preamble_lists_what_never_to_store` pins the new phrases instead of "health diagnoses". Confirm failures.
- [ ] T14 (follow-up) (implementer) `src/wenchang/prompts/tool_guidance.py` `WRITE_PREAMBLE` last sentence becomes the US7 sentence.
- [ ] T15 (follow-up) (general-purpose) `site-src/integrate-new-server.md` describes the new preamble sentence; rerun `uv run scripts/build_site.py`.
- [ ] T16 (follow-up) (doc-updater) ADR 0054, spec/plan/tasks/review notes.
- [ ] T7 Adversarial code review + spec-reviewer; fix; `make check`; commit, push, PR.
