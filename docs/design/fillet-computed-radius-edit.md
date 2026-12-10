# Editing computed fillet radii — scope note

Seat: Kernel / UI. Status: **scope only**. Lead decides later.
Refs #2989, QA A1 on #3001 (comment 5939864581).

`#3001` correctly refuses an edited computed pair. Lead confirmed
that refusal. The shipped example
[`examples/variable_radius_fillet.kenforma`](../../examples/variable_radius_fillet.kenforma)
uses `radius=(R_START, R_END)`. Edit Feature shows Start 1 / End 3,
and OK with a new start leaves the source unchanged:

`VarRail's radius= is computed, not a length: (R_START, R_END)`

This note is not an implementation. It records what a later change
would have to settle.

## What editing would need

1. **Show the expression or constant name.** The form today fills
   start/end from the evaluated stamps (`radius_si` /
   `radius_end_si`). The author sees `1` and `3`, not `R_START` and
   `R_END`. An edit path must show the source tokens, or both the
   tokens and the current values.
2. **Edit the constant vs override.** Changing the start from 1 to 2
   could write `R_START = 2.0 * mm` (one assignment, every use
   moves) or flatten the call to `radius=(2.0 * mm, R_END)` (this
   feature only). Those are different products.
3. **Undo semantics.** Today's literal rewrite is one `SourceEdit`
   and one Ctrl+Z. Editing a named constant is a second span, maybe
   a second file. Override is one span on the call. Mixed pairs
   (`(R_START, 3.0 * mm)`) need a per-end rule.
4. **Refusal message.** Keep the current sentence when the user
   edits a computed end and the product still refuses. If override
   or constant-edit ships, the sentence applies only to expressions
   that still cannot be written (`w/4`, a call, a mixed unit).

## Options

| Option | What OK writes | Undo | Risk |
|---|---|---|---|
| **A. Keep the refusal** (today) | Nothing | n/a | Honest; QA A1's acceptance step 1 does not match the shipped example |
| **B. Override the call** | `radius=(2.0 * mm, 3.0 * mm)` or `(2.0 * mm, R_END)` | One Ctrl+Z on the call | Loses the named constant on that feature |
| **C. Edit the constant** | `R_START = 2.0 * mm` | One Ctrl+Z on the assignment, or two if both ends move | Other uses of `R_START` change; need a unique binding |
| **D. Show-only** | Nothing; fields read-only when computed | n/a | No surprise write; still not QA's written step 1 |

## Recommendation

**A until Lead picks a product.** The refusal is the right default:
the file stays the source of truth, and flattening `R_START` on OK
is a silent authoring change. If Edit Feature should drive the
shipped example, **D** (show `R_START` / `R_END`, leave them
read-only, point at the assignment) is the smallest honest step.
**B** or **C** need a Lead call on override vs constant-edit and
on the exact refusal sentence for a leftover expression.

No code in this follow-up implements B–D.
