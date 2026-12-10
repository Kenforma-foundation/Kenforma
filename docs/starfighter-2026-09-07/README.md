# The starfighter, before and after the fidelity pass

2026-09-07. Andrew's verdict on the shipped showcase was "pretty crappy":
four parts, thirteen features, mostly straight extrudes and cuts, so it
read as boxes and tubes. These eight sheets are what changed.

Each is one **isometric** view of one part, rendered through the drawings
pipeline (`draw_kendraw_file`, so real HLR against the OCC solid — not a
preview). No dimensions and no annotations: the only question these
answer is what the part looks like, and anything else on the sheet is
noise.

| part | before | after |
|---|---|---|
| hull | `starfighter_fuselage_before.svg` | `starfighter_fuselage_after.svg` |
| wing | `starfighter_wing_before.svg` | `starfighter_wing_after.svg` |
| nacelle | `starfighter_engine_before.svg` | `starfighter_engine_after.svg` |
| cannon | `starfighter_cannon_before.svg` | `starfighter_cannon_after.svg` |

**The cannon pair is deliberately identical** (three bytes apart, and the
three bytes are the word in the title block). It already read as a gun,
and every profile segment spent on it costs four times over in the
assembly, so it was left alone. A pair that differs nowhere is the
evidence for that, not an oversight.

## What to look at

- **Hull** — the nose. It was a cone necked down through a straight
  chamfer; it is now a tangent ogive, tangent to the barrel at the join
  so nothing has to fillet it. Then the canopy: it was a flat-topped
  blister shaped in plan and perfectly flat in the side view, which is
  the view that decides whether it reads as a canopy. It is now shaped
  in the side view — raked windscreen, level crown, spine fairing
  tapering aft.
- **Wing** — the leading edge breaks at a kink instead of running
  straight root to tip, and a strake stands off the upper surface
  inboard.
- **Nacelle** — a bell nozzle at the exhaust and a rolled intake lip,
  where both ends were single straight chamfers.

## Two things these images show that are not the parts' fault

1. **The sheet's `scale=` does not scale the view.** `Sheet.C(scale='1:4')`
   and `Sheet.C(scale='1:8')` render byte-identical geometry and differ
   only in the title block text. So a sheet can state a scale it is not
   drawn at. These sheets say `1:1` on E paper for that reason — it is
   the label least likely to mislead, not a measured claim. Raised for
   the drawings seat; not fixed here.
2. **The ogive's chords are visible** as bands across the nose. That is
   the sampling, and it is a deliberate cost.

## What it costs to draw

The GLSL compiler inlines one `_sdPolygonEdge` call per profile segment
per fragment, so profile segments are the render budget — the finding
`docs/gpu-frame-time-2026-09-07.md` reaches from the other direction
("the cost is profile complexity, not feature count").

Measured on the **assembly's own** compiled shader, which is the number
that matters — one hull but four of everything else:

| | before | after |
|---|---|---|
| `_sdPolygonEdge` calls | 122 | 161 |
| `sdf_*` calls | 94 | 98 |
| compiled SDF | 25 403 ch, 509 lines | 29 857 ch, 580 lines |

That is **1.32× the polygon edges**. Frame time does not follow it
linearly: the GPU seat measured `t ∝ ops^1.49` from two points, which
puts this at roughly **1.5×** — around 210 ms against the 140 ms the
assembly ran at before, if the exponent holds. It is a two-point fit, so
treat the number as an order and the direction as reliable.

**That is a real cost and it is Andrew's to accept or refuse.** The knobs,
with their assembly-wide edge cost, most expensive first:

| knob | edges | what is lost by turning it down |
|---|---|---|
| wing strake (one extrude) | 16 | the wing's silhouette stops changing along the span |
| hull ogive `NOSE_SEGMENTS` 10 → 7 | 3 | visible faceting on the nose |
| wing planform kink | 4 | back to a plain trapezoid |
| canopy side profile | ~8 | back to a flat-topped blister |

The per-wing items cost four times over; the hull's cost once, which is
why the ogive is the best value on the ship and the strake the dearest.
The nacelle's bell and lip are already down to two chords each for that
reason.

## Regenerating

Needs OpenCASCADE. For each part, write a one-view `.kendraw` beside a
checkout of the part file:

```python
d = Drawing(sheet=Sheet.E(scale='1:1'), metadata=DrawingMetadata(...))
part = d.load_part(__file__, 'starfighter_fuselage.kenforma')
d.view(OrthographicView(part=part, projection='iso', pos=(560, 430)))
```

then `draw_kendraw_file(src, out=...)`. The "before" column is the same
thing run against `git show <rev>:examples/<part>.kenforma`, where `<rev>`
is any commit before this pass.
