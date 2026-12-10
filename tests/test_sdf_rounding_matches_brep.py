"""
tests/test_sdf_rounding_matches_brep.py
=======================================
K1 step 5 — the SDF viewport draws the same solid the B-rep exports.

**What this file is for.** Andrew's ruling on the outline's question 1 was
that v1 is whole-face only *because* both tiers can then be exact, so the
picture and the STEP file agree. That is a claim about two independent
implementations of the same geometry, and the only way to hold it is to
run both and compare. Asserting on volume or face count would pass for a
field of the right shape and the wrong scale; asserting on the emitted
GLSL text would pin the emitter rather than the geometry.

So the OCC-marked half here builds each part twice — once through
``FeatureEvaluator`` into a real B-rep, once through ``GlslSdfCompiler``
into GLSL that ``kenforma.gpu.glsl_eval`` executes on the CPU — and
compares them point by point. It follows the GPU seat's own precedent for
R1 stage 3c-2, where the emitted shader was run against the arrays the
driver would receive rather than read.

**The two properties that matter**, in order:

1. **Same solid.** No sampled point may land on opposite sides of the two
   surfaces. This is the ruling, restated as an assertion.
2. **Never an overestimate.** A sphere tracer needs a lower bound on the
   distance to the surface; overestimating punctures geometry, while
   underestimating only costs marching steps. Every deviation the
   construction has — all of it at the corner vertices, where OCC builds
   a blend patch a two-argument operator does not model — must therefore
   be on the safe side.

The cloud-tier half asserts the refusals, which need no OCC: a rounding
the viewport cannot place exactly **raises** rather than being dropped.
Dropping is what the compiler did before this step, and a viewport that
shows an unrounded part while the exporter has the round is the same
wrong answer as the B-rep skip Andrew ruled against, pointing the other
way — worse, if anything, because a picture is what people trust.

Numbers and the full derivation: ``docs/phase-k1-step5-sdf-design.md``.
``spikes/k1_sdf_rounding_probe.py`` runs the wider sweep this file
samples.
"""

from __future__ import annotations

import math

import numpy as np
import pytest

from ._qt import release_current_gl_context_after_test  # noqa: F401

from kenforma.gpu.glsl_eval import compile_part_field
from kenforma.part import Material, Part
from kenforma.ui.gl.compiler import GlslSdfCompiler
from kenforma.units import UnitSystem, degree, inch, mm

# The box is the one tests/test_part_fillet_chamfer.py already uses, so a
# failure here and a failure there are talking about the same geometry.
BOX_SIDE_M = 0.0508          # 2 inch
BOX_DEPTH_M = 0.0254         # 1 inch
CYL_RADIUS_M = 0.0254        # 1 inch
CYL_DEPTH_M = 0.0127         # 0.5 inch


def _part():
    return Part(units=UnitSystem(length=inch, angle=degree),
                name='rounding', material=Material.aluminum())


def _rounded(part, selector, kind, size):
    face = part.named_face(selector)
    if kind == 'fillet':
        return part.fillet(face, radius=size, name='X')
    return part.chamfer(face, distance=size, name='X')


def box_part(selector=None, kind='fillet', size=3.0 * mm, depth=1.0 * inch):
    part = _part()

    @part.sketch(part.XY_plane, name='sk')
    def sk_(sk):
        sk.polyline([(0 * inch, 0 * inch), (2 * inch, 0 * inch),
                     (2 * inch, 2 * inch), (0 * inch, 2 * inch)])
        return sk

    part.extrude(sk_, depth=depth, name='Box')
    if selector is not None:
        _rounded(part, selector, kind, size)
    return part


def cylinder_part(selector=None, kind='fillet', size=2.0 * mm):
    part = _part()

    @part.sketch(part.XY_plane, name='sk')
    def sk_(sk):
        sk.circle(sk.point(0 * inch, 0 * inch), radius=1.0 * inch)
        return sk

    part.extrude(sk_, depth=0.5 * inch, name='Cyl')
    if selector is not None:
        _rounded(part, selector, kind, size)
    return part


def rect_sketch_part(selector=None, kind='fillet'):
    """An extrude the emitter draws as a bounding box, not as its profile."""
    part = _part()

    @part.sketch(part.XY_plane, name='sk')
    def sk_(sk):
        a = sk.point(0 * inch, 0 * inch)
        b = sk.point(2 * inch, 0 * inch)
        c = sk.point(2 * inch, 2 * inch)
        d = sk.point(0 * inch, 2 * inch)
        sk.line(a, b)
        sk.line(b, c)
        sk.line(c, d)
        sk.line(d, a)
        return sk

    part.extrude(sk_, depth=1.0 * inch, name='Box')
    if selector is not None:
        _rounded(part, selector, kind, 3.0 * mm)
    return part


def mixed_sketch_part(selector=None, kind='fillet'):
    """A sketch the emitter still draws as a bounding box.

    Lines *and* a circle. A closed chain of lines on its own is read as
    the profile now (2026-09-09, `tests/test_gl_compiler_line_chain.py`),
    so `rect_sketch_part` above no longer reaches the fallback; this
    does, because what the two entities together describe is a question
    the emitter does not answer.
    """
    part = _part()

    @part.sketch(part.XY_plane, name='sk')
    def sk_(sk):
        a = sk.point(0 * inch, 0 * inch)
        b = sk.point(2 * inch, 0 * inch)
        c = sk.point(2 * inch, 2 * inch)
        d = sk.point(0 * inch, 2 * inch)
        sk.line(a, b)
        sk.line(b, c)
        sk.line(c, d)
        sk.line(d, a)
        o = sk.point(1 * inch, 1 * inch, name='O')
        sk.circle(center=o, radius=0.25 * inch)
        return sk

    part.extrude(sk_, depth=1.0 * inch, name='Box')
    if selector is not None:
        _rounded(part, selector, kind, 3.0 * mm)
    return part


# ── The cloud tier: what the emitter refuses, and what it leaves alone ───────


class TestRefusals:
    """A rounding the viewport cannot place exactly raises, never drops.

    Each case names a *reason* the construction is not exact, not a
    limitation of the code that happened to be easy to hit. That is why
    they are separate tests: each one is a decision recorded in
    ``docs/phase-k1-step5-sdf-design.md`` §4, and a later step that makes
    one of them exact should delete that test rather than loosen it.
    """

    def _compile(self, part):
        return GlslSdfCompiler().compile(part)

    def test_a_side_face_is_refused_not_approximated(self):
        """``side_<i>`` is refused over an *index*, not over the operator.

        The design doc measures ``Box.side_0`` working. What is unproven
        is that the registry's ``side_<i>`` — ordered by geometry through
        ``_resolve_sketch_n_sides`` — is the same face the polygon
        emitter's i-th polyline segment produces. Rounding the wrong face
        would look entirely plausible, which is exactly how the gusset
        weldment's ``Web.side_0`` alias went wrong once already.
        """
        compiler = GlslSdfCompiler()
        glsl = compiler.compile(box_part('Box.side_0'))
        assert any(item[2] == 'lateral_face' for item in compiler.last_undrawn)
        assert 'sdf_round_intersect' not in glsl

    def test_a_line_chain_is_read_rather_than_boxed(self):
        """Changed 2026-09-09. This asserted the refusal.

        A sketch of four ``sk.line`` entities used to fall through to
        ``sdf_box`` of the profile's *bounding box*, and rounding that
        would have rounded the box's edges — which for this square
        profile would even have looked right, which is what made drawing
        it worse than refusing it. The emitter reads the chain now, so
        the box it emits is the profile rather than a guess at it and
        there is nothing left to refuse.

        The dangerous case has not gone away, only moved: see
        ``test_a_sketch_the_emitter_cannot_read_is_still_refused``.
        """
        glsl = self._compile(rect_sketch_part('Box.top'))
        assert 'sdf_round_intersect' in glsl
        assert 'sdf_box2d' in glsl

    def test_a_sketch_the_emitter_cannot_read_is_still_refused(self):
        """The guard the test above used to carry.

        Lines and a circle in one sketch describe something this emitter
        does not claim to read. A rounding on that host is main's
        bounding-box refusal: no field, and no box whose edges could
        be rounded.
        """
        from kenforma.export.step import FeatureBuildError

        with pytest.raises(FeatureBuildError, match='bounding box') as caught:
            self._compile(mixed_sketch_part('Box.top'))
        assert 'Box' in str(caught.value)

    def test_a_rounding_larger_than_the_depth_is_refused(self):
        """No room to roll a ball of that size. OCC refuses it too."""
        from kenforma.export.step import FeatureBuildError

        with pytest.raises(FeatureBuildError, match='depth'):
            self._compile(box_part('Box.top', size=30.0 * mm))

    def test_a_rounding_larger_than_the_radius_is_refused(self):
        from kenforma.export.step import FeatureBuildError

        with pytest.raises(FeatureBuildError, match='radius'):
            self._compile(cylinder_part('Cyl.top', size=40.0 * mm))

    def test_a_chamfer_angle_outside_the_open_interval_is_refused(self):
        from kenforma.export.step import FeatureBuildError

        part = box_part()
        node = next(f for f in part.features if f.kind == 'extrude')
        part.chamfer(f'{node.name}.top', distance=1.0 * mm, angle=45 * degree,
                     name='Lead')
        chamfer = next(f for f in part.features if f.kind == 'chamfer')
        chamfer.params['angle_rad'] = 0.0
        with pytest.raises(FeatureBuildError, match=r'\(0°, 90°\)'):
            self._compile(part)
        chamfer.params['angle_rad'] = math.pi / 2.0
        with pytest.raises(FeatureBuildError, match=r'\(0°, 90°\)'):
            self._compile(part)

    def test_a_feature_clear_of_the_seam_is_allowed_between(self):
        """Changed 2026-09-09: this used to require the rounding to
        IMMEDIATELY follow its host, and refused here.

        That rule contradicted Andrew's "fillets are last", which
        `build_order.py` enforces from the other side — on the bracket no
        position satisfied both and no example part could carry a fillet
        (the kernel seat's #331). Adjacency was a position test standing
        in for a geometry question.

        A post in the middle of the box's top face is exactly the case
        that was being refused for nothing: it is 19 mm from the nearest
        edge and the rounding is 3 mm, so it cannot reach the seam and
        the order the two are applied in cannot matter.
        """
        part = box_part()

        @part.sketch(part.XY_plane, name='sk2')
        def sk2(sk):
            sk.circle(sk.point(1 * inch, 1 * inch), radius=0.25 * inch)
            return sk

        part.extrude(sk2, depth=2.0 * inch, name='Post')
        _rounded(part, 'Box.top', 'fillet', 3.0 * mm)

        assert 'sdf_round_intersect' in self._compile(part)

    def test_a_feature_that_reaches_the_seam_is_still_refused(self):
        """The case adjacency was really protecting, and the reason the
        new rule is a geometry test rather than no test at all.

        ``compile`` applies a rounding to the host's own primitive and
        unions everything else on afterwards — it rounds first and cuts
        second, where the kernel cuts first and rounds second. Those
        disagree exactly where the later feature meets the seam. This
        post straddles the box's corner, so it does.
        """
        part = box_part()

        @part.sketch(part.XY_plane, name='sk2')
        def sk2(sk):
            sk.circle(sk.point(0 * inch, 0 * inch), radius=0.25 * inch)
            return sk

        part.extrude(sk2, depth=2.0 * inch, name='Post')
        _rounded(part, 'Box.top', 'fillet', 3.0 * mm)

        compiler = GlslSdfCompiler()
        glsl = compiler.compile(part)
        assert any(item[2] == 'seam' for item in compiler.last_undrawn)
        assert 'sdf_round_intersect' not in glsl

    def test_a_host_that_comes_after_the_rounding_is_refused(self):
        """Finding the host by name anywhere EARLIER must not quietly
        become finding it anywhere at all.

        Driven through `_roundings_by_host` rather than through a part,
        because `Part` refuses a forward reference when the rounding is
        written — `_rounded` raises KeyError before a compile happens.
        So this guard is not reachable from a real file today, and the
        test says that rather than dressing an unreachable path up as a
        scenario. It is here because "anywhere earlier" is one word away
        from "anywhere", and the next edit to that line is where it would
        go wrong.
        """
        from kenforma.ui.gl.compiler import GlslSdfCompiler

        part = box_part()
        host = part._feature_index['Box']

        class _Fillet:
            kind = 'fillet'
            name = 'Fillet1'
            params = {'selector': 'Box.top', 'radius_si': 0.003}

        node = _Fillet()
        part._feature_index['Fillet1'] = node
        # The rounding placed BEFORE its host in the order handed in.
        order = [node, host]
        compiler = GlslSdfCompiler()
        assert compiler._roundings_by_host(part, order, {}) == {}
        assert any(item[0] == 'Fillet1' and item[2] == 'host_after_rounding'
                   for item in compiler.last_undrawn)

    def test_the_bracket_carries_a_fillet_last(self):
        """The case the whole change is for, on the shipped example.

        `examples/bracket.kenforma` is Boss1, Cut1, HolePattern. Andrew's
        rule puts the edge break last; the old adjacency rule wanted it
        immediately after Boss1; and the two could not both be had, so
        the bracket carried no fillet at all.

        The holes sit 14.29 mm clear of the plate edge, so an edge break
        of any ordinary size cannot reach the seam. This asserts the
        whole span: 2 mm through 14 mm accepted, and 16 mm — past the
        holes — refused, naming the feature and not the position.

        **This drives the ordering pre-pass, not a whole compile, and
        the distinction is real.** `examples/bracket.kenforma` still
        cannot carry a rounding through `compile`, for an unrelated
        reason: its `flange_profile` is not a single `sk.polyline` or
        `sk.circle`, so the viewport draws it as the bounding box of its
        sketch and refuses to round a box's edges in place of the
        part's. That is a separate rule with its own message, it is
        untouched here, and the filleted example is the kernel seat's to
        add. The end-to-end proof that a rounding may now come last is
        `tests/test_k1_fillet_ordering_conflict.py`, whose bracket is
        drawn as one polyline and does compile.
        """
        import pathlib

        from kenforma.runner import KenformaRunner
        from kenforma.ui.gl.compiler import GlslSdfCompiler

        root = pathlib.Path(__file__).parent.parent
        part = KenformaRunner().run(
            str(root / 'examples' / 'bracket.kenforma')).part
        sketch_map = {f.name: f.params.get('sketch') for f in part.features
                      if f.kind == 'sketch' and 'sketch' in f.params}

        class _Fillet:
            kind = 'fillet'
            name = 'Fillet1'

            def __init__(self, radius_si):
                self.params = {'selector': 'Boss1.top',
                               'radius_si': radius_si}

        for radius_mm in (2.0, 5.0, 14.0):
            node = _Fillet(radius_mm / 1000.0)
            part._feature_index['Fillet1'] = node
            got = GlslSdfCompiler()._roundings_by_host(
                part, list(part.active_features) + [node], sketch_map)
            assert 'Boss1' in got, f'{radius_mm} mm was refused'

        node = _Fillet(0.016)
        part._feature_index['Fillet1'] = node
        compiler = GlslSdfCompiler()
        got = compiler._roundings_by_host(
            part, list(part.active_features) + [node], sketch_map)
        assert 'Boss1' not in got
        assert any(item[0] == 'Fillet1' and item[2] == 'seam'
                   for item in compiler.last_undrawn)

    def test_the_refusal_is_not_a_silent_drop(self):
        """The half that would defeat the whole step if it regressed.

        Before K1 step 5 the compiler had no ``fillet`` branch and no
        final ``else``, so a rounding vanished with no warning and no
        exception. If that ever comes back, every assertion above still
        passes and only this one fails.
        """
        source = self._compile(box_part('Box.top'))
        assert 'sdf_round_intersect' in source

    def test_an_unrounded_part_is_emitted_exactly_as_before(self):
        """Nothing above may change a part that has no rounding."""
        assert (self._compile(box_part()).count('sdf_round_intersect') == 0)
        assert 'sdf_cylinder_z' in self._compile(cylinder_part())


class TestEmittedForm:
    """The shape of what is emitted, where the shape is the argument."""

    def test_a_chamfer_emits_the_chamfer_operator(self):
        source = GlslSdfCompiler().compile(box_part('Box.top', 'chamfer'))
        assert 'sdf_chamfer_intersect' in source
        assert 'sdf_round_intersect' not in source

    def test_the_far_cap_uses_the_exact_intersection_not_max(self):
        """``sdf_intersect`` is ``max``, which is loose exactly where a
        rounding lives. Using it for the untouched cap would make the
        field wrong in the wedge outside that cap's own edges."""
        source = GlslSdfCompiler().compile(box_part('Box.top'))
        assert 'sdf_intersect_sharp' in source

    def test_a_negative_direction_extrude_puts_top_at_the_far_end(self):
        """``.top`` follows the binder, not world Z.

        ``_extrude_attrs`` puts ``.bottom`` on the profile plane and
        ``.top`` at the far end along the extrude direction, so a
        ``direction='-Z'`` extrude has its ``.top`` *below* its
        ``.bottom``. An emitter that assumed +Z would round the wrong
        cap, and both caps of a plain box look alike.
        """
        part = _part()

        @part.sketch(part.XY_plane, name='sk')
        def sk_(sk):
            sk.polyline([(0 * inch, 0 * inch), (2 * inch, 0 * inch),
                         (2 * inch, 2 * inch), (0 * inch, 2 * inch)])
            return sk

        part.extrude(sk_, depth=1.0 * inch, direction='-Z', name='Box')
        _rounded(part, 'Box.top', 'fillet', 3.0 * mm)
        source = GlslSdfCompiler().compile(part)

        # The rounded cap is the far end, at z = -0.0254; the sharp one is
        # the profile plane at z = 0. Read them off the emitted lines
        # rather than trusting the sign arithmetic.
        seam = next(ln for ln in source.splitlines()
                    if 'sdf_round_intersect' in ln)
        sharp = next(ln for ln in source.splitlines()
                     if 'sdf_intersect_sharp' in ln)
        assert '-0.025400' in seam
        assert '0.000000' in sharp

    def test_the_new_helpers_are_all_known_to_the_cpu_evaluator(self):
        """A shader function the evaluator cannot read makes every OCC
        assertion below unrunnable rather than failing."""
        from kenforma.gpu.glsl_eval import PRIMITIVES

        for name in ('sdf_intersect_sharp', 'sdf_round_intersect',
                     'sdf_chamfer_intersect'):
            assert name in PRIMITIVES


# ── The OCC tier: the same solid, measured ──────────────────────────────────


def _occ_signed_distance(solid):
    from OCC.Core.BRepBuilderAPI import BRepBuilderAPI_MakeVertex
    from OCC.Core.BRepClass3d import BRepClass3d_SolidClassifier
    from OCC.Core.BRepExtrema import BRepExtrema_DistShapeShape
    from OCC.Core.gp import gp_Pnt
    from OCC.Core.TopAbs import TopAbs_IN

    classifier = BRepClass3d_SolidClassifier(solid)

    def signed(point):
        p_mm = gp_Pnt(*[c * 1000.0 for c in point])
        extrema = BRepExtrema_DistShapeShape(
            solid, BRepBuilderAPI_MakeVertex(p_mm).Vertex())
        extrema.Perform()
        classifier.Perform(p_mm, 1e-9)
        inside = classifier.State() == TopAbs_IN
        return (-1.0 if inside else 1.0) * extrema.Value() / 1000.0

    return signed


def _cloud(lo, hi, n, seed):
    return np.random.default_rng(seed).uniform(lo, hi, size=(n, 3))


@pytest.mark.occ
class TestTheViewportDrawsWhatTheExporterWrites:
    """The ruling, as an assertion, on both tiers of the same file."""

    BOX_CLOUD = ([-0.006, -0.006, -0.006],
                 [BOX_SIDE_M + 0.006, BOX_SIDE_M + 0.006, BOX_DEPTH_M + 0.006])
    CYL_CLOUD = ([-CYL_RADIUS_M - 0.004, -CYL_RADIUS_M - 0.004, -0.004],
                 [CYL_RADIUS_M + 0.004, CYL_RADIUS_M + 0.004,
                  CYL_DEPTH_M + 0.004])

    #: How far the field may fall *short* of the true distance, by
    #: operator. A fillet's whole budget is the corner-vertex blends and
    #: the design doc measures 0.26 mm. A chamfer's is mostly the ``max``
    #: form's looseness outside a convex wedge, which is not a fixed
    #: quantity: it grows with distance from the part, so the number here
    #: is calibrated to these clouds and is not a claim about the operator
    #: in general. Neither budget is the load-bearing assertion — the
    #: wrong-side and overestimate checks are, and both are exact.
    UNDERESTIMATE_BUDGET_M = {'fillet': 0.4e-3, 'chamfer': 1.2e-3}

    #: Nothing may overestimate at all — that is the property sphere
    #: tracing depends on. The tolerance is float noise, not slack.

    OVERESTIMATE_TOLERANCE_M = 1.0e-9

    def _pair(self, part):
        pytest.importorskip('OCC.Core', reason='needs the OCC evaluator')
        from kenforma.export.step import FeatureEvaluator

        solid = FeatureEvaluator(part).evaluate()[1][0]
        return _occ_signed_distance(solid), compile_part_field(part)

    def _check(self, part, cloud, kind='fillet'):
        occ, field = self._pair(part)
        candidate = field(cloud)
        reference = np.array([occ(tuple(p)) for p in cloud])

        # 1. The same solid. This is the ruling.
        meaningful = np.abs(reference) > 1e-9
        wrong_side = ((candidate > 0) != (reference > 0)) & meaningful
        assert not wrong_side.any(), (
            f'{int(wrong_side.sum())} of {len(cloud)} points land on '
            f'opposite sides of the two surfaces, so the viewport and the '
            f'exporter are not drawing the same solid. First: '
            f'{cloud[wrong_side][0]}')

        # 2. Never an overestimate. This is what sphere tracing needs.
        error = candidate - reference
        over = error > self.OVERESTIMATE_TOLERANCE_M
        assert not over.any(), (
            f'{int(over.sum())} of {len(cloud)} points overestimate the '
            f'distance to the surface, by up to {error.max() * 1000:.4f} mm. '
            f'A sphere tracer stepping by an overestimate steps through the '
            f'geometry.')

        # 3. And the underestimate stays inside its stated budget, so a
        #    regression that made the field merely conservative rather than
        #    exact is still caught.
        budget = self.UNDERESTIMATE_BUDGET_M[kind]
        assert -error.min() <= budget, (
            f'underestimates by up to {-error.min() * 1000:.4f} mm, past the '
            f'{budget * 1000:g} mm budgeted for a {kind}')
        return error

    @pytest.mark.parametrize('kind', ['fillet', 'chamfer'])
    @pytest.mark.parametrize('selector', ['Box.top', 'Box.bottom'])
    def test_a_rounded_box(self, selector, kind):
        self._check(box_part(selector, kind),
                    _cloud(*self.BOX_CLOUD, 700, seed=7), kind)

    @pytest.mark.parametrize('kind', ['fillet', 'chamfer'])
    def test_a_rounded_cylinder(self, kind):
        self._check(cylinder_part('Cyl.top', kind),
                    _cloud(*self.CYL_CLOUD, 700, seed=2), kind)

    def test_a_cylinder_fillet_is_exact_to_floating_point(self):
        """No corner vertex, so nothing is left for the blend to explain.

        This is the cleanest evidence that the residual on the box is the
        corners and not the operator: the same construction on a shape
        without a three-face vertex agrees with OCC to float precision.
        """
        error = self._check(cylinder_part('Cyl.top', 'fillet'),
                            _cloud(*self.CYL_CLOUD, 700, seed=2))
        assert np.abs(error).max() < 1e-7, (
            f'max |error| {np.abs(error).max() * 1000:.6f} mm — a cylinder '
            f'fillet has no corner blend to account for it')

    @pytest.mark.parametrize('kind', ['fillet', 'chamfer'])
    def test_the_corner_vertices_are_the_same_surface(self, kind):
        """The one region where the two could genuinely differ.

        A two-argument operator does not model a three-face vertex, so
        the corners are where a reviewer should doubt this. They are also
        where every one of the field's deviations lives. Worth knowing
        what OCC actually builds there: a box with four top edges
        filleted has **ten** faces, six planes and four cylinders — no
        separate corner patch at all. The cylinders run into each other
        and are trimmed against a B-spline intersection curve, which is
        exactly the surface a rolling ball sweeps, and exactly what
        ``sdf_round_intersect`` produces where the polygon field is
        measuring to the vertical edge.

        So the deviation is in the field's *value*, not in its zero set.
        This packs 3,000 points into a 12 mm cube straddling one top
        corner — where a uniform cloud over the whole part puts almost
        none — and asserts the surfaces still coincide.
        """
        corner = _cloud([-0.006, -0.006, BOX_DEPTH_M - 0.006],
                        [0.006, 0.006, BOX_DEPTH_M + 0.006], 3000, seed=11)
        self._check(box_part('Box.top', kind), corner, kind)

    def test_round_by_offset_would_have_failed_this_file(self):
        """The construction the outline proposed, held to the same bar.

        Kept as a test rather than left in the design doc because the
        claim it refutes is written down in three places, and a reader who
        finds only the corrected version has no way to see how far off the
        other one was.
        """
        occ, _ = self._pair(box_part('Box.top', 'fillet'))
        cloud = _cloud(*self.BOX_CLOUD, 700, seed=7)

        half = BOX_SIDE_M / 2.0
        r = 0.003

        def round_by_offset(p):
            q = np.array([abs(p[0] - half) - (half - r),
                          abs(p[1] - half) - (half - r),
                          abs(p[2] - BOX_DEPTH_M / 2) - (BOX_DEPTH_M / 2 - r)])
            return (np.linalg.norm(np.maximum(q, 0.0))
                    + min(q.max(), 0.0) - r)

        candidate = np.array([round_by_offset(p) for p in cloud])
        reference = np.array([occ(tuple(p)) for p in cloud])
        assert (candidate - reference > self.OVERESTIMATE_TOLERANCE_M).any(), (
            'round-by-offset no longer overestimates against the B-rep, '
            'which would mean the two constructions have converged — check '
            'what changed before deleting this test')


# ── The display tier: what the refusal looks like to a person ───────────────


@pytest.mark.display
class TestTheRefusalReachesTheUser:
    """A refusal must be a message, not a crash.

    ``_roundings_by_host`` raising is only the right behaviour if the
    application turns it into something a person can read. It does:
    ``MainWindow``'s Run handler catches everything the viewport throws
    and routes it to the error panel and the status bar rather than
    letting it out (``kenforma/ui/mainwindow.py``, the broad ``except``
    below the ``load_part`` call). This asserts the two halves of that —
    the viewport propagates, and the message names the feature and says
    what to do — because "it raises" and "the user is told" are different
    claims and only one of them was ever true by construction.
    """

    def test_the_viewport_propagates_it(self):
        from ._qt import require_qt
        require_qt('PyQt6.QtWidgets', allow_module_level=False)

        from PyQt6.QtWidgets import QApplication

        from kenforma.ui.gl import (
            _GL_AVAILABLE,
            configure_opengl_for_application,
            platform_supports_opengl_widget,
        )
        from kenforma.ui.gl.viewport import KenformaGLViewport
        if not _GL_AVAILABLE:
            pytest.skip('PyOpenGL is not importable')

        # ``__new__`` never calls QOpenGLWidget.__init__, so the next
        # attribute touch raises "super-class __init__() of type
        # KenformaGLViewport was never called" instead of the refusal.
        # That stand-in was the offscreen quirk: the constructor abort()s
        # on offscreen/minimal/vnc. Where a display can host the widget,
        # build it so super().__init__ runs, then the refusal propagates.
        # Hold the application. A bare ``QApplication([])`` is collected
        # immediately and the widget then abort()s with no application.
        app = QApplication.instance()
        if app is None:
            configure_opengl_for_application()
            app = QApplication([])
        if not platform_supports_opengl_widget():
            pytest.skip(
                'QOpenGLWidget aborts on this Qt platform; '
                'the viewport refusal is checked on a display'
            )
        viewport = KenformaGLViewport()
        try:
            viewport.load_part(box_part('Box.side_0'))
            assert any(
                item[2] == 'lateral_face'
                for item in viewport._compiler.last_undrawn)
        finally:
            try:
                viewport.doneCurrent()
            except Exception:
                pass
            viewport.hide()
            viewport.deleteLater()
            app.processEvents()

    def test_the_message_names_the_feature_and_the_way_out(self):
        """An unreadable host with a rounding names the feature and the fix.

        The refusal is main's bounding-box ``FeatureBuildError``. No
        ``sdf_box`` is returned for the caller to draw.
        """
        from kenforma.export.step import FeatureBuildError

        with pytest.raises(FeatureBuildError, match='bounding box') as caught:
            GlslSdfCompiler().compile(mixed_sketch_part('Box.top'))
        text = str(caught.value)
        assert "'X'" in text
        assert 'closed outline' in text
