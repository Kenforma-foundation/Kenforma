# The three shipped sheets, before and after the view-frame fix

For Andrew, per the lead's request: the seat can measure a sheet but not
read one, so here are the pictures. Rendered from `drawings/*.kendraw`
through the SVG backend and rasterised at 1300 px wide.

**`*_before.png`** is `main` at `0d3d7eb`. **`*_after.png`** is the same
drawing with `_to_sheet` (the reflection) and `screen_right` / `VIEW_UP`
(the alignment) in place, and the annotation positions moved to follow
their features. See `docs/drawing-view-frame-2026-09-07.md`.

| pair | what to look at |
|---|---|
| `coffee_mug` | **The mug is lying on its side in the "before".** Its `front` view had world Z — the mug's own axis — running across the sheet instead of up it. It stands upright in the "after", handle to the left, bore and finger hole as hidden lines, and the 66.040 handle length becomes a vertical dimension where it was a horizontal one |
| `bracket` | The plate mirrors. The outline is not symmetric, so the change is visible: the holes and the two spacing dimensions swap between the top and bottom of the view |
| `bracket_gdt` | The same mirror, and this is the **released** sheet. Datums **B** (`Boss1.side_3`) and **C** (`Boss1.side_0`) are opposite faces of the plate, so a reflection draws each against the wrong edge and the position tolerance is read from the wrong datum feature |

## One thing these do not fix, and it is on the released sheet

In **both** `bracket_gdt` images, datums **A** and **B** terminate at the
same point in the middle of the plate, with leaders crossing the view
diagonally and crossing each other. Neither points at a face.

`Boss1.bottom` is back-facing in a top view, so it resolves through the
D5.3 NamedEdge fallback; its region spans the whole outline, and
`DatumFeatureSymbol` puts the leader at the region's centroid — the view
centre. Y14.5 wants a datum feature symbol on the feature's edge or its
extension line, and a leader to the middle of a part points at nothing.

That is a separate defect from the frame, the frame work neither caused
nor fixed it, and it is unowned. It is raised on PR #115.
