# The rest of the Y14.36M surface-texture fields

**Rendered 2026-09-08** on `main` at `2ebbf76`. `fields.png` is the **emitted
SVG** parsed back and plotted — lines, circles and text read from the file — so
what is shown is what a backend wrote.

---

## Before and after

| | before | after |
|---|---|---|
| fields on `SurfaceFinish` | 4 — roughness, process, lay, allowance | **8** — plus cutoff, other-roughness, waviness (height and spacing) |
| all-around circle | no | **yes**, at the kink |
| circles a backend can draw | 1 (no-removal) | 2, through one collector |
| tests | 27 | **56** |

## Where they go

```
                  waviness height-spacing
                  roughness  process
    allowance ___/‾‾‾‾‾‾‾‾‾‾‾‾‾‾‾‾‾‾‾‾‾‾‾
             \ /  lay  cutoff  other roughness
              V
```

`fields.png` walks the six cases left to right, top to bottom: a bare Ra callout
(what `drawings/bracket.kendraw` ships), the D5 field set, the two new fields
below the line, waviness, the all-around circle, and a no-removal symbol
carrying both circles at once.

## The disclaimer, and why it matters more here

The module has always said its field *placement* is a layout choice this seat
has not checked against the text of Y14.36M. That was worth saying for four
fields and is worth saying louder for eight, because **on this symbol position
is the field name.** Nothing is labelled: a reader knows `0.8` is a sampling
length rather than a roughness by where it sits. A value in the wrong position
is not untidy — it is a different requirement.

Two consequences, both deliberate:

- a value that would be ambiguous carries its own name, `other_roughness='Rz
  6.3'` rather than `'6.3'`. Writing the parameter into the string is the
  author's call and the module will not add one for them;
- `waviness_height` and `waviness_spacing` are two fields, not one string,
  because they are two quantities. They are joined by the standard's own hyphen,
  and only when there are two — a lone height followed by a dash reads as a
  range whose other end went missing.

**This placement is the thing to route for a decision.** Everything else here is
internal consistency, which the tests pin; the positions themselves want
somebody with the standard open.

## Two things the render caught

1. **The all-around circle drawn through the roughness value.** The circle sits
   *on* the kink that everything hung off the line is measured from, so at the
   old spacing it struck the number out. Text and line now both start clear of
   it. → `test_the_text_clears_it`, `test_the_line_grows_by_what_the_text_moved`.

2. **The extension line stopping short of the row below it.** It was sized from
   the upper row alone, which was correct while nothing but a one-character lay
   symbol sat below. A cutoff and an other-roughness value make the lower row
   the wider one easily, and a line drawn under half a value is a line drawn
   under half a value. → `test_the_line_is_long_enough_for_the_lower_row`.

## Nothing that shipped moves

`TestNothingThatShippedMoves` is the class that matters: adding any of the new
fields leaves all four D5 fields at exactly their old coordinates, and leaves
the symbol itself — apex, both legs, the removal bar — untouched. The one
exception is asserted rather than discovered: `all_around=True` does shift the
row text, because the circle sits on the kink they are measured from.

All four shipped drawings render **byte-identical SVG** before and after.
