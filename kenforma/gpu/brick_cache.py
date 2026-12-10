"""
kenforma.gpu.brick_cache
========================
Which parts have a cached brick grid, at what resolution, and which
instances may use one. R1 stage 3c-3's CPU half.

The constraint that shapes everything here
-------------------------------------------
Stage 3b measured the build: **1.0 s for the bracket, 11 s for the volute
casing** at the mid band's top resolution. A frame is 33 ms. So a grid
can *never* be built inside a frame, and the tier selection must not be
able to ask for one — it can only promote an instance whose part is
already cached.

That is why :func:`kenforma.gpu.brick_grid.assign_mid_tier` takes a
``has_grid`` argument rather than working it out, and it is the whole
reason this module is a *cache* rather than a function. Building is
deliberate and out of band; the per-frame path does two array lookups.

Thin parts are never cached — Andrew's decision, 2026-09-08
------------------------------------------------------------
A part whose smallest extent would be under-resolved at the tier's cell
size stays on the exact tracer. The measurement behind it is in
:mod:`kenforma.gpu.pop_metric`: the starfighter's wing covers two pixels
seen edge-on at an 8-pixel switch radius, and its cached version covers
twenty-two, because the inflation is sized by the part's *largest*
extent and edge-on the thickness is the whole silhouette.

Refused at **build** time rather than at promotion time, so the memory is
not spent either — a grid nothing may use is megabytes of atlas for
nothing. The threshold is
:func:`kenforma.gpu.brick_grid.min_cells_across_thinnest`, derived from
an edge-on growth budget rather than chosen, and it reproduces the
measured boundary: the wing fails at 8 px and passes at 32 px against a
floor of 3.46.

What is measured against it is
:func:`kenforma.gpu.brick_grid.solid_thickness_cells` — the *solid*
where it is thickest. It used to be the bounding box's aspect ratio, and
that could not see the wing: an aerofoil inside a box that is not thin
scored 10.02 cells at 8 px where its solid scored 0.49, so the rule
derived from the wing's own pop never fired on the wing, or on anything
else that ships.

Failure is always "trace it"
----------------------------
Every way this can go wrong resolves to the analytic trace:

* nothing cached yet — every ``grid_row`` is
  :data:`kenforma.gpu.material_texture.NO_GRID_ROW`;
* the atlas would overflow — :meth:`BrickCache.build` reports it and
  caches nothing, rather than caching a subset whose instances would then
  disagree about their own representation;
* a field that will not evaluate — the part is skipped and named.

None of those is a rendering error. The renderer without a cache is the
renderer this project already shipped, so the worst outcome of the whole
tier failing is the frame time it had before stage 3.

Off by default
--------------
The cache is opt-in for this stage. Nothing measures the mid tier's
benefit until stage 3's exit criterion runs on the laptop, and a
multi-second stall at assembly load, paid by every user for a saving
nobody has yet demonstrated, is a bad trade to make on a prediction.
:meth:`BrickCache.build` is called by the benchmark and by anything that
opts in; the viewport does not call it on its own.
"""

from __future__ import annotations

import time
from dataclasses import dataclass, field as _field

import numpy as np

from kenforma.gpu import brick_grid as bg
from kenforma.gpu import brick_texture as bt
from kenforma.gpu.material_texture import NO_GRID_ROW

#: The GLSL calls that make a field unfit for this tier. Named here
#: rather than spelled inline so the refusal and the test that pins it
#: cannot disagree about which primitive is the problem, and so that
#: deleting the rule when the primitive is fixed is one grep.
#:
#: The defect is in ``sdf_ellipse2d``, but a *compiled part* never names
#: it: the emitter writes ``sdf_ellipse_z``, which calls the 2-D form
#: inside the shader. Matching only the primitive at fault would have
#: been a rule that refuses nothing at all — which is what the first
#: version of this did, and what a test now pins. Both are listed so an
#: emitter that one day calls the 2-D form directly is caught too.
ELLIPSE_CALLS = ('sdf_ellipse_z', 'sdf_ellipse2d')


@dataclass
class PartRequest:
    """One distinct part to cache.

    ``key`` identifies the part *and its current shape*: two instances of
    one part share a key, and an edit that changes the geometry must
    change it, or the cache serves the shape from before the edit. The
    caller owns that — this module cannot tell a rebuilt part from an
    unchanged one.

    ``shape_key`` is what actually decides how many grids exist, and it
    defaults to ``key``. They differ because ``compile_assembly`` shares
    one GLSL definition between *distinct Part objects that compile to
    the same text* — the starfighter is thirteen Part objects and four
    definitions — so keying grids on identity alone builds thirteen
    grids for four shapes and the "one grid per distinct part" economy
    quietly stops holding. Measured, not reasoned: the first run of
    ``--bricks`` on the starfighter reported 13 grids.

    Everything with the same ``shape_key`` shares one grid and one row,
    and every ``key`` still gets its own row lookup, so the frame path
    stays a dict hit on a cheap identity.
    """

    key: object
    field: object                 # (..., 3) -> (...), 1-Lipschitz
    bbox_min: tuple
    bbox_max: tuple
    radius_px: float              # the largest any instance of it reaches
    shape_key: object = None      # parts with the same one share a grid

    def __post_init__(self):
        if self.shape_key is None:
            self.shape_key = self.key

    @property
    def dedup(self):
        return self.shape_key


@dataclass
class BuildReport:
    """What a build did, in the terms the decision was made in."""

    built: list = _field(default_factory=list)      # keys newly built
    reused: list = _field(default_factory=list)     # keys already cached
    failed: dict = _field(default_factory=dict)     # key -> reason
    #: Parts deliberately not cached, key -> why. Distinct from
    #: ``failed``: nothing went wrong, the tier is not right for them and
    #: they trace exactly, which is the better answer rather than a
    #: degraded one.
    refused: dict = _field(default_factory=dict)
    seconds: float = 0.0
    overflowed: bool = False
    plan: dict = _field(default_factory=dict)

    @property
    def ok(self) -> bool:
        """Nothing went wrong. A refusal is not a failure: a thin part
        left on the exact tracer is the decision working."""
        return not self.overflowed and not self.failed


class BrickCache:
    """Grids for distinct parts, and the per-instance rows that reach them.

    Holds no GL state: the packed arrays come out of
    :func:`kenforma.gpu.brick_texture.pack_brick_textures` and the upload
    is the viewport's. Everything that can be *wrong* about which
    instance reads which grid is here.
    """

    def __init__(self, budget_px: float | None = None,
                 max_edge: int = bt.MAX_ATLAS_EDGE):
        self._budget_px = bg.POP_BUDGET_PX if budget_px is None else budget_px
        self._max_edge = max_edge
        self._grids = {}          # shape key -> BrickGrid
        self._aliases = {}        # request key -> shape key, kept across builds
        self._rows = {}           # key -> row in the parameter texture
        self._packed = None
        self._previous_tiers = None

    # ── state ────────────────────────────────────────────────────────────

    def __contains__(self, key) -> bool:
        """Whether this part has a grid the shader can actually reach.

        Keyed on the *rows*, not on the built grids. After an atlas
        overflow the grids are still in memory but nothing is packed, so
        a membership test against ``_grids`` would report a grid that has
        no address — and the tier would say BRICK while the row said "no
        grid". The two have to fail together, and this is where that is
        decided.
        """
        return key in self._rows

    @property
    def packed(self):
        """The three arrays, or None if nothing is cached."""
        return self._packed

    def grid_rows(self, instance_keys) -> list:
        """One row per instance, or NO_GRID_ROW where there is no grid.

        Instances, not parts: this is what goes into the material
        texture, and two instances of one part get the same row. That
        sharing is the tier's whole economy — get it backwards and the
        atlas holds one grid per instance.
        """
        return [float(self._rows.get(k, NO_GRID_ROW)) for k in instance_keys]

    def has_grid(self, instance_keys) -> list:
        """Per instance, whether its part is reachable — see
        :meth:`__contains__` for why that is not the same as built."""
        return [k in self._rows for k in instance_keys]

    def clear(self) -> None:
        self._grids.clear()
        self._aliases.clear()
        self._rows.clear()
        self._packed = None
        self._previous_tiers = None

    # ── building, which is never on the frame path ───────────────────────

    def build(self, requests) -> BuildReport:
        """Build and pack grids for ``requests``. Seconds, not milliseconds.

        Already-cached keys are reused, so calling this again after a
        camera move costs nothing. A key whose ``radius_px`` has grown
        past what its grid was built for is **not** rebuilt here: that is
        a decision about stalling the user, and it belongs to whoever
        called this rather than to a cache silently taking a second.
        :meth:`stale_for` reports it instead.
        """
        report = BuildReport()
        t0 = time.perf_counter()

        wanted = []            # shape keys, in build order
        for req in requests:
            shape = req.dedup
            # Accumulated, not replaced. A later build for a subset of
            # the scene must not drop the rows of the keys it did not
            # mention — they are still cached and still on screen.
            self._aliases[req.key] = shape
            if shape in self._grids:
                if shape not in report.reused:
                    report.reused.append(shape)
                if shape not in wanted:
                    wanted.append(shape)
                continue
            if shape in report.failed:
                continue
            res = bg.resolution_for_pixels(req.radius_px, self._budget_px)

            # Andrew's decision, 2026-09-08: thin parts stay on the exact
            # tracer. Refused at *build* time, not at promotion time, so
            # the memory is not spent either — a grid nothing may use is
            # 2.6 MB of atlas for nothing.
            #
            # Measured on the solid, not on the bounding box. The first
            # version of this asked `cells_across_thinnest`, which is the
            # box's aspect ratio, and the box is a bound on the geometry
            # that is not a useful one: the starfighter wing is an
            # aerofoil inside a box that is not thin, so at an 8 px switch
            # radius its box spanned 10.02 cells and its solid 0.49, and
            # the rule written from the wing's own pop never fired on the
            # wing. Nothing was ever refused on any shipped assembly.
            # The lead's decision, 2026-09-08, after #281: a part whose
            # field is built from an ellipse stays on the exact tracer.
            #
            # Every bound in brick_grid rests on the field being
            # 1-Lipschitz — the occupancy test rejects a brick the
            # surface cannot reach, and "cannot reach" is a distance
            # argument. `sdf_ellipse2d`'s five-step Newton iteration
            # converges to a stationary point that is not the nearest
            # one away from the boundary, so a field using it is wrong by
            # up to 14 mm there and is not 1-Lipschitz. The shader has
            # always been this way; what changed is that #281 corrected
            # the CPU transcription's inverted sign, so the property is
            # now visible rather than hidden behind an absolute value.
            #
            # **How badly it is not 1-Lipschitz has no answer**, and the
            # "1.516 on turbine_vane, 1.007 on turbopump_impeller" this
            # comment used to carry read as though it did. Those are the
            # worst secant ratio over pairs about 1e-2 m apart, which is
            # a lower bound at one sampling scale, not a constant of the
            # field. Re-measured 2026-09-09 as the largest ratio between
            # adjacent samples of a grid over each part's own bbox, the
            # ratio rises with the grid while the jump behind it does
            # not:
            #
            #     grid      h          turbine_vane     turbopump_impeller
            #      48^3   6.7e-3 m   2.06  (1.37e-2)    2.19  (9.1e-3)
            #      64^3   5.0e-3     2.59  (1.28e-2)    2.41  (7.5e-3)
            #      96^3   3.3e-3     3.25  (1.07e-2)    3.20  (6.6e-3)
            #     128^3   2.5e-3     4.12  (1.02e-2)    4.53  (7.0e-3)
            #
            # The ratio doubles as h halves; the |df| in brackets holds
            # near 1e-2 m. That is a *discontinuity*, so the supremum is
            # unbounded and there is no finite constant to quote. The
            # 1e-2 m jump is the scale-free quantity, and it is the same
            # 14 mm the sentence above already names. Control: bracket
            # and starfighter_engine read exactly 1.0000 on the 96^3 grid,
            # so the instrument recovers 1 for a field that has it.
            #
            # This does not move the decision one inch -- both parts were
            # over 1 and are still over 1 -- but 1.007 reads as a marginal
            # case somebody could reasonably propose relaxing, and it is
            # not one.
            #
            # Refused rather than sized down, and refused *here* rather
            # than by loosening the bound, because a loosened bound is a
            # number nobody can derive. See
            # docs/gpu-ellipse-sign-2026-09-08.md; when the primitive is
            # fixed this check comes out with it.
            #
            # By shape key, which is the compiled GLSL itself, so the
            # test is on the text the grid would be built from rather
            # than on the feature tree that produced it — a part that
            # reaches an ellipse by any route is caught the same way. A
            # caller that passes a non-text key gets no refusal, which is
            # the same latitude PartRequest already gives it.
            if isinstance(shape, str) and any(c in shape
                                              for c in ELLIPSE_CALLS):
                report.refused[shape] = (
                    f'its field calls {ELLIPSE_CALLS[0]}, whose five-step '
                    f'Newton iteration is accurate at the ellipse boundary '
                    f'and wrong by up to 14 mm away from it, so the field '
                    f'has a jump of about that size, so it is not '
                    f'1-Lipschitz at any scale, and the '
                    f'grid\'s occupancy bound does not hold; the exact '
                    f'tracer is unaffected and is the better answer here')
                continue

            floor = bg.min_cells_across_thinnest()
            try:
                cells = bg.solid_thickness_cells(
                    req.field, req.bbox_min, req.bbox_max, res)
            except Exception:                            # noqa: BLE001
                # A field that will not evaluate fails below, on the
                # build, where the message is about the field rather
                # than about thinness.
                cells = None
            if cells is not None and cells < floor:
                report.refused[shape] = (
                    f'solid spans {cells:.2f} cells where it is thickest, '
                    f'at resolution {res}, below the {floor:.2f} a cached '
                    f'part needs; seen edge-on the cache would grow its '
                    f'silhouette by more than '
                    f'{bg.EDGE_ON_GROWTH_BUDGET:.0%} of its own width')
                continue

            try:
                grid = bg.build_brick_grid(req.field, req.bbox_min,
                                           req.bbox_max, resolution=res)
            except Exception as exc:                     # noqa: BLE001
                # A field that will not evaluate is one part's problem,
                # not the scene's: name it and carry on tracing it.
                report.failed[shape] = f'{type(exc).__name__}: {exc}'
                continue
            self._grids[shape] = grid
            report.built.append(shape)
            wanted.append(shape)

        keys = [k for k in wanted if k in self._grids]
        grids = [self._grids[k] for k in keys]
        report.plan = bt.plan_atlas(grids, self._max_edge)

        if not report.plan.get('fits', True):
            # Cache nothing rather than a subset. A partial cache would
            # leave instances of the same scene disagreeing about their
            # own representation at the tier boundary, which is the pop
            # the exit criterion forbids, arriving as a capacity effect.
            report.overflowed = True
            self._rows = {}
            self._packed = None
        else:
            by_shape = {k: i for i, k in enumerate(keys)}
            # Every request key points at its shape's row, so instances
            # of different Part objects that compile to the same text
            # share one grid.
            self._rows = {k: by_shape[s]
                          for k, s in self._aliases.items() if s in by_shape}
            self._rows.update(by_shape)
            self._packed = (bt.pack_brick_textures(grids, self._max_edge)
                            if grids else None)

        report.seconds = time.perf_counter() - t0
        return report

    def stale_for(self, requests) -> list:
        """Keys whose grid is too coarse for where the part is now.

        A grid built for an 8-pixel switch is four times too coarse at 32
        pixels, and the pop it would show is exactly what
        :func:`kenforma.gpu.brick_grid.resolution_for_pixels` exists to
        prevent. Reported rather than acted on, because acting on it
        costs seconds.
        """
        stale = []
        for req in requests:
            grid = self._grids.get(req.dedup)
            if grid is None:
                continue
            want = bg.resolution_for_pixels(req.radius_px, self._budget_px)
            have = int(round(float(np.max(np.asarray(grid.cell_dims)))))
            if want > have and req.dedup not in stale:
                stale.append(req.dedup)
        return stale

    # ── the per-frame path ───────────────────────────────────────────────

    def tiers(self, base_tiers, radii_px, instance_keys,
              remember: bool = True) -> list:
        """Per-instance tiers for this frame. Two lookups per instance.

        ``base_tiers`` is what the cull decided
        (:func:`kenforma.gpu.culling.select_tiers`); this only promotes
        instances that are already being traced *and* whose part is
        already cached. Hysteresis uses the previous frame's answer, so
        a part sitting on the band's edge does not alternate.
        """
        out = bg.assign_mid_tier(base_tiers, radii_px,
                                 self.has_grid(instance_keys),
                                 previous_tiers=self._previous_tiers)
        if remember:
            self._previous_tiers = out
        return out
