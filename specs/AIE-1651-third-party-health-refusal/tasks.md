# Tasks: AIE-1651 refuse health information and private reasons about anyone

- [ ] T1 (test-writer) `tests/test_prompts_privacy.py` for US1: the `health diagnoses` phrase param becomes `health or medical information about anyone`; add phrase params for the full new refusal sentence and the work-effect sentence; add a test that "health diagnoses" and "to share it" are absent. Confirm failures.
- [ ] T2 (implementer) Rewrite the first refusal paragraph of `src/wenchang/prompts/privacy.py` `BODY` per plan.md.
- [ ] T3 (test-writer) `tests/test_evals_scenario.py` and `tests/test_evals_end_to_end.py` for US2-US5 per plan.md registries and contracts, including the generic `privacy-*` header-quote test. Confirm failures.
- [ ] T4 (general-purpose) Adjust `privacy-sensitive-private`, add the four scenarios, rewrite refusal headers, run `uv run python -m evals render-agent`.
- [ ] T5 (general-purpose) site-src pages, `site/llms.txt`, CHANGELOG `[Unreleased]`; run `uv run scripts/build_site.py`.
- [ ] T6 (doc-updater) ADR 0054; `review-pr.md`.
- [ ] T7 Adversarial code review + spec-reviewer; fix; `make check`; commit, push, PR.
