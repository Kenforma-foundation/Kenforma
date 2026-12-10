# The first shipped drawing carrying a weld symbol

**Rendered 2026-09-08** on `main` at `5b8e082`. `sheet.png` is the **emitted
SVG** parsed back and plotted — views, leaders, symbols and text read from the
file the backend wrote.

---

## Why it took four rounds

`WeldSymbol` shipped in D5.9. Every hand-off since has said the same thing: no
shipped drawing carried one, so its four-backend coverage lived only in
`tests/test_drawing_weld.py` and the drawings sweep never touched it. The fix
was never to relax the standard — putting a weld symbol on the aluminium
bracket or the ceramic mug would have been a **false instruction on a real
drawing**, which is the one thing this package is most careful not to do. It
was to want a welded part, and the kernel seat built one:
`examples/gusset_weldment.kenforma` (#244).

| | before | after |
|---|---|---|
| shipped `.kendraw` files | 4 | **5** |
| carrying a weld symbol | 0 | **1** |
| weld symbols exercised by the sweep | 0 | 2, across all four backends |

## What the sheet says

Two symbols for three joints, because A2.4 says so:

| joint | symbol |
|---|---|
| corner, web to base plate | **V-groove, arrow side**, 1/2, GMAW |
| gusset to base and web | **fillet, BOTH sides**, 1/4, GMAW — *one* callout |

A fillet welded on both sides of a member is a symbol below *and* above the
reference line, not two symbols. Drawing it twice would read as two separate
weld operations on one joint.

The **groove type is the drawing's call and says so**. The part file says
"groove weld" and stops, which is right — which groove is a fabrication
decision, not a modelling one. A single-V is the ordinary full-penetration prep
for a 1/2 in corner joint, and the tail carries the process so a shop reads it
against its own WPS.

All three datums the part declares are shown — A and B off the front view, C
off the right. A sheet drawing two of three would leave a reader wondering
whether the third exists.

## Three things the renders caught

1. **Leaders diagonally across the whole part.** The first layout placed the
   callouts in clear sheet space and let the leaders find their joints, which
   is exactly the failure `bracket.kendraw`'s own comments warn about. Fixed by
   measuring every anchor's sheet position first and placing each symbol beside
   its joint.
2. **A diagonal "dimension" that was a rotated square across the view.**
   `Base.bottom` → `Web.top` looks like an overall height and is not: their
   centroids are 82 mm apart in x. Replaced with `Base.bottom` → `Base.top`,
   whose centroids share x = 128.65 exactly, giving a true vertical 12.700
   ±0.500. Measured, not assumed — most of this part's faces raise
   `UnboundFaceError` for `endpoint(at='centroid')` in that view, which is the
   resolution path being honest rather than guessing.
3. **The rasteriser, twice.** It first ignored view geometry entirely (M/L
   paths inside a transformed group) and reported an empty sheet, then read
   text with an attribute-order-dependent regex and reported empty datum boxes.
   Both were the *picture* being wrong about a correct sheet — recorded because
   a wrong picture is convincing, and the fix each time was to check the SVG's
   own text rather than trust the plot.

## Where the groove weld's arrow lands, and why that is right

Not at the corner. `WebInner` is edge-on in the front view, and the
leader-attachment rule returns an edge-on region's centroid unchanged rather
than casting a ray to a hull boundary — a line's own points are already on the
feature. So the arrow lands at mid-height of the web's inner face. That is
correct under A2.4, which asks the arrow to identify the **joint**, not to mark
a spot along it: the weld runs the full seam and the symbol says so. Stated
because a reader expecting the arrow at the corner would otherwise read the
placement as a mistake.

## Classification, measured

`gusset_weldment.kendraw` builds **without** OpenCASCADE, so it joins
`bracket` and `bracket_gdt` in `KENDRAWS_PURE` rather than the B-rep-gated set
with `coffee_mug` and `starfighter_wing`. Its faces are edge-on too, but a weld
or datum symbol takes `view.face(...)`, which resolves at render rather than at
module scope.

That was established by blocking every `OCC` import with a `find_spec`
meta-path finder and running each of the five files. **`find_module` will not
do it** — the protocol was removed in Python 3.12, so a finder written that way
silently blocks nothing and cheerfully reports all five as pure, which is what
the first attempt did.
