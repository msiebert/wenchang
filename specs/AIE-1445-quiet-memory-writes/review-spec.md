# Spec Review: AIE-1445 — Quiet memory writes

## What & why

The agent narrates the memory files it writes ("saved to your preferences file"). The prompt even asks it to, in `curated_content.py` and `overview.py`. The change adds a "write quietly" rule with two exceptions (asked what/where; an explicitly requested write fails or is refused), removes the contradicting instructions, and mirrors the rule in the write-tool descriptions. Prompt text and eval scenarios only; no API change.

## Acceptance criteria

| # | Given | When | Then |
| - | ----- | ---- | ---- |
| 1-3 | `remembering` section | Read | Rule, both exceptions, brief acknowledgment allowed (2b), names no scope/area/file, under 2500 chars |
| 4-6 | curated and overview bodies, whole prompt | Read and regex-scanned | No "tell the user where you saved it"; overview names location only when asked; no section BODY (slot text excluded) matches the volunteering regex except the overview sentence |
| 7-9 | write-tool preamble, index result | Read | Preamble carries the clause incl. failure exception, 250-600 chars (about 591); index block includes the rule |
| 10-13 | Eval corpus | Loaded | Five new scenarios and four adjusted ones load, header quotes valid, turn-pinned reply checks, judge items |
| 14-17 | agent file, `make check`, docs | Regenerated and run | Agent file matches render; check passes; ADR 0050, ARCHITECTURE, README, site, CHANGELOG updated; live evals are a human follow-up |

## Key design decisions

| Decision | Alternatives rejected | Why |
| -------- | ---------------------- | --- |
| Rule in `remembering.py` | New section; `write_mechanics` | Pinned section list; that section is tool choice |
| One-sentence mirror in `WRITE_PREAMBLE` only | Index description; index result; mechanics text | Write tools are in view at write time; result already has the full prompt; mechanics text is shared with non-MCP |
| Overview sentence becomes conditional on the user asking | Delete it | Keeps sentence slot and the asks-where behavior |
| Judge primary, regex backstop | Regex only | Narration phrasing is open-ended |

## Files/modules to be touched

- `src/wenchang/prompts/{remembering,curated_content,overview,tool_guidance}.py`
- `evals/scenarios/` (5 new, 4 adjusted), `.claude/agents/wenchang-eval.md` (regenerated)
- `tests/` prompt, tool-guidance, eval-scenario, eval-agent tests
- ADR 0050 (amends 0036 and 0048, with notes added to both), ARCHITECTURE.md, README, site-src pages, CHANGELOG, regenerated `site/`

## Open questions / assumptions

- Brief acknowledgment of explicit remember requests is allowed, naming no file or area (decided).
- Preamble length 591 of 600 leaves no headroom (bound stays, decided).
- Hook does not let the implementer edit `evals/**`; a general-purpose agent does it.

## Risks

- Models may over-correct into never confirming or into hiding failed writes; the refusal scenario and judge cover that.
- Wording tuned on two scenarios may not generalize; three held-out scenarios check it.
- ADR 0036 and 0048 amendments must stay consistent with 0050.
