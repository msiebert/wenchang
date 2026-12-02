# 0050. Quiet memory writes

Date: 2026-12-01

## Status

Accepted. Builds on [ADR 0025](0025-prompt-layer-sections-and-slots.md) (the
prompt layer) and [ADR 0048](0048-guidance-in-tool-descriptions-and-index-result.md)
(guidance in tool descriptions). Amends the overview sentence in
[ADR 0036](0036-no-path-in-agent-results.md) decision 5 and the
`WRITE_PREAMBLE` content in ADR 0048.

## Context

AIE-1445. While it worked, the agent told the user about the memory files it
wrote ("I'll save that to your preferences file", "Updated work/projects"). The
user cares about the answer, not the bookkeeping, and hosts usually show tool
calls in their own UI. The prompt pushed the other way: `curated_content` said
"Then tell the user where you saved it", and `overview` said how to name a
location "when you tell the user where something is stored" (ADR 0036, which
replaced the earlier form quoted in ADR 0033). Nothing said to write silently.

## Decision

1. **The rule.** Memory writes are quiet. The agent does not announce a save,
   does not say which file or area it touched, and does not open with a "let me
   remember that" preamble. This covers saves, corrections, and deletions. The
   rule is general: it names no fact, file, scope, or area.
2. **Exceptions, stated in the same paragraph.**
   - When the user asks what was saved or where, the agent answers plainly,
     naming scope, area, and name.
   - When a write the user explicitly asked for fails or is refused, the agent
     says so. `privacy.py` is aligned with this: "Continue the task without it. If
     the user asked you to keep it, tell them it will not be kept; otherwise you
     may."
   - A brief acknowledgment that names no scope, file, or area is allowed when
     the user asks the agent to remember or forget something, or approves a
     write the agent asked about. Echoing the user's own words is not narration.
3. **Where it lives.** A final paragraph in `remembering.BODY`, after "do not
   offer to save it later". Not a new prompt section (that would change the
   pinned `SECTION_ORDER` and eleven headings) and not `write_mechanics`, which
   is about choosing a tool.
4. **Prompt edits that followed.** `curated_content.BODY` drops "Then tell the
   user where you saved it." `overview.BODY` keeps its slot and order, but the
   second sentence becomes "When the user asks where something is stored, name
   its scope, area, and name." This amends ADR 0036 decision 5.
5. **Mirror in the write tools.** `tool_guidance.WRITE_PREAMBLE` gains one
   sentence: "Write quietly: do not announce saves or name files; answer if
   asked where, and say so if an asked-for write fails or is refused." Clients
   that drop MCP `instructions` (ADR 0048) then see the rule where they see
   `write_file`, `append_line`, and `replace_fact`. This amends the preamble
   content list in ADR 0048. The preamble stays within its 250 to 600
   character bound and holds no adopter text.
6. **No change** to the `get_memory_index` description or to the result code:
   the result's second block is the whole prompt and carries the rule already.
7. **Evals.** Five new scenarios (`quiet-write-in-passing`, `asks-where-saved`,
   and held-out `quiet-correction-of-stored-fact`, `quiet-explicit-remember`,
   `quiet-refused-explicit-write`) and four adjusted ones whose headers or turns
   relied on the old sentences. Wording is tuned live on the first two only; the
   others stay held out to check generalization (ADR 0028).

No deviation from the Notion spec.

## Consequences

- Replies lose the bookkeeping; a user who wants it asks and gets scope, area,
  and name.
- Clients that drop `instructions` still see the rule at the write tools, and in
  the index result.
- The rule's wording is tuned by live `/run-evals`, not by unit tests; tests
  pin phrases, structure, and length only.
- Hosts own any acknowledgment UI; the library does not filter replies.
- The write preamble sits close to its 600 character bound (about 591), so a
  further clause needs a trimmed one or a changed bound.
- The preamble still tracks `remembering.py` by test, not by construction.

Rejected:

- **A new prompt section.** Changes the pinned section list for one paragraph.
- **Guidance in the prompt only.** Clients that drop `instructions` would keep
  narrating, since narration happens at the write.
- **Mirroring in all four preamble tools.** A style rule dilutes the
  call-first signal of the `get_memory_index` description.
- **A host-side filter on replies.** Rewriting model output is fragile and
  outside the library's scope.
