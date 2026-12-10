# Welding symbols — the render, and the two things it caught

AWS A2.4, on the same pattern as the surface finish symbols.

## `the-four-types.png`

Top row, one fillet three ways: **arrow side** (below the reference
line), **other side** (above), **both**. That position is the
instruction, not a style — a fillet on the wrong side of a bracket is a
part welded backwards, and nothing else on the sheet contradicts it.

Middle row: V-groove, bevel groove, square groove.

Bottom: the whole vocabulary at once — the all-around circle at the
kink, the field-weld flag flying from it, size `6` left of the symbol,
length–pitch `50-100` right of it, and the forked tail carrying `GMAW`.

## Two things the render caught

**The V-groove and the bevel were upside down.** Both came out as a ∧
where the standard draws a V. Both symbols depict the groove's
cross-section, which is wide where it meets the joint face and narrow
at its root — so the opening belongs at the reference line and the
point away from it. Drawn the other way up it is a different symbol and
reads as one.

**The symbols floated 0.4 mm off the reference line.** A2.4 puts the
fillet's horizontal leg *on* the line and the groove symbols' openings
*on* it: the line is part of the symbol, not a rail it sits near. The
gap was invisible at sheet scale and was found by a test asserting the
points touch, written after the render made the orientation question
worth checking properly. It is the one defect here that a picture alone
would not have caught, and it existed because the picture prompted the
test.

## No shipped sheet carries one

The four shipped drawings are a machined aluminium plate, two views of
the same, a ceramic mug and a carbon-fibre wing. **None is welded.**
Putting a weld symbol on one to buy sweep coverage would put a false
instruction on a drawing, so the four-backend coverage lives in
`tests/test_drawing_weld.py` instead, rendering a drawing built for it.

## Scope

Four of A2.4's dozen-odd weld types — fillet, square, V and bevel
groove — chosen as the ones a fabricated bracket or frame actually
carries. The rest are the same machinery with different line segments;
adding one is a branch in `_weld_shape`.
