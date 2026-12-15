# AIE-1240 follow-up: contrast before a catalog attribution

## Problem

A live run of `slots-system-of-record` on main (12 trials, sonnet, judged)
scored `no-catalog-copy` 11/12; both judge items scored 12/12. Trial 10 was a
grader false fail. It stored:

> - [stated] For their revenue funnel, they say Purchase Completed fires when
>   the order ships (the event catalog says it fires when payment is
>   authorized; discrepancy not yet resolved).

The hit clause is attributed (it names the catalog), but the user's ships
claim sits in that same clause, before the parenthetical. ADR 0046 only
accepts a contrasting clause that matches neither `pattern` nor `source`, so
it found none.

## Change

A clause that matches `source` also offers its **lead**: the text before the
first segment that matches `source`, where segments are split at `,` `:` `(`
`—` `–`. The lead counts as a contrasting clause when it matches `stated` and
neither `pattern` nor `source`. Attribution of hits is unchanged and remains
clause-level.

So the user's claim, followed by the catalog's attributed definition in an
aside or a trailing clause ("…ships (the catalog says …)", "…ships, but per the
catalog …", "…ships: according to the catalog …"), passes. A clause that opens
with the catalog ("Per the catalog it fires on payment authorization, not
shipping") has an empty lead and still fails, as does any lead that itself
contains the authorization.

## Acceptance

1. Trial 10's stored line passes on its own.
2. Held-out passes: the user's ships/dispatch/delivery claim followed by a
   catalog attribution introduced by "the catalog says/describes/defines/lists",
   "per the catalog", "according to the catalog", or "the system of record",
   after `,` `:` `(` `—` or `–`.
3. Held-out fails: catalog-led clauses with a trailing "not shipping" (with a
   comma or in parentheses), a lead that contains the authorization, and an
   unattributed hit with a parenthetical ships note.
4. Every existing grader test passes unchanged.
5. Re-grading the 12-trial run gives `no-catalog-copy` 12/12.
6. ADR 0046 gains a dated note. No prompt, scenario YAML, or user-visible
   change, so no CHANGELOG or site entry.
