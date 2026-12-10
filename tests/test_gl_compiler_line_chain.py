"""
tests/test_gl_compiler_line_chain.py
====================================
A profile spelled as separate ``sk.line`` calls is read as the profile.

`tests/test_bracket_is_not_filletable.py` measured the defect: the
emitter drew a constrained-line outline as *the bounding box of its
sketch*, and so refused to round one at all — `FeatureBuildError`, "as
the bounding box of its sketch". For the bracket's rectangle the box and
the profile coincide, which is why nothing ever looked wrong; the
emitter simply could not know they coincided.

Re-spelling `flange_profile` as one `sk.polyline` was rejected as the
fix: `SketchPolyline` holds points and not segments, so there is nothing
for `sk.length` to constrain, and the flagship example would lose its
two draggable dimensions (that file's
`test_it_loses_the_two_draggable_dimensions`). So the emitter reads the
chain instead.

**Nothing shipped moves.** All four line-only sketches in `examples/`
are axis-aligned rectangles, which take `sdf_box` exactly as they did
before; the emitted GLSL of all 54 shipped parts is byte-identical
across this change. What is new is that a rounding on one is no longer
refused, and that a *non*-rectangular chain is drawn as itself rather
than as its bounding box.
"""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pytest

from kenforma.part import Material, Part
from kenforma.runner import KenformaRunner
from kenforma.ui.gl.compiler import (
    GlslSdfCompiler, axis_aligned_rectangle, closed_line_chain,
)
from kenforma.units import UnitSystem, mm

RECTANGLE = [(0, 0), (30, 0), (30, 20), (0, 20)]
L_SHAPE = [(0, 0), (30, 0), (30, 10), (10, 10), (10, 20), (0, 20)]
BOWTIE = [(0, 0), (30, 0), (0, 20), (30, 20)]


def _part(corners, *, spelling='lines', close=True, depth_mm=5.0):
    """One extruded profile, spelled as a line chain or as a polyline."""
    part = Part(name='chain_probe', units=UnitSystem('mm', 'degree'),
                material=Material.aluminum())

    @part.sketch(part.XY_plane)
    def profile(sk):
        if spelling == 'polyline':
            # Not closed explicitly: the emitter wraps with `% n`, and
            # repeating the first point emits a zero-length edge.
            sk.polyline([(x * mm, y * mm) for x, y in corners])
            return sk
        pts = [sk.point(x * mm, y * mm) for x, y in corners]
        n = len(pts) if close else len(pts) - 1
        for i in range(n):
            sk.line(pts[i], pts[(i + 1) % len(pts)])
        return sk

    part.extrude(profile, depth=depth_mm * mm, name='E')
    return part


def _sketch(part):
    return next(f.params['sketch'] for f in part.features
                if f.kind == 'sketch')


# ── reading the chain ────────────────────────────────────────────────────────

class TestClosedLineChain:

    def test_a_rectangle_is_read_in_walk_order(self):
        pts, why = closed_line_chain(_sketch(_part(RECTANGLE)))
        assert why is None
        assert len(pts) == 4
        # Walk order, not input order, and the first point need not be
        # the first one drawn — so compare as a cycle.
        want = [(x / 1000, y / 1000) for x, y in RECTANGLE]
        rotations = [want[i:] + want[:i] for i in range(4)]
        rotations += [list(reversed(r)) for r in rotations]
        assert any(np.allclose(pts, r) for r in rotations), pts

    def test_an_l_shape_is_read_too(self):
        pts, why = closed_line_chain(_sketch(_part(L_SHAPE)))
        assert why is None and len(pts) == 6

    def test_an_open_chain_is_refused_with_a_reason(self):
        pts, why = closed_line_chain(
            _sketch(_part(L_SHAPE, close=False)))
        assert pts is None
        assert 'do not form one simple loop' in why

    def test_a_self_crossing_outline_is_refused_with_a_reason(self):
        """A bow tie: closed, every corner degree 2, and not a profile.
        Caught by the crossing test rather than by the walk."""
        pts, why = closed_line_chain(_sketch(_part(BOWTIE)))
        assert pts is None
        assert 'crosses itself' in why

    def test_two_lines_cannot_close_anything(self):
        pts, why = closed_line_chain(
            _sketch(_part([(0, 0), (10, 0), (10, 10)], close=False)))
        assert pts is None and 'cannot close' in why

    def test_a_sketch_with_no_lines_says_so(self):
        pts, why = closed_line_chain(_sketch(_part(RECTANGLE,
                                                   spelling='polyline')))
        assert pts is None and 'no lines' in why

    def test_a_touching_construction_centerline_is_not_a_profile_edge(self):
        """#3162: Mirror workflow. The kernel ignores ``sk.construction``.

        Four profile lines plus a centerline that shares two opposite
        sides used to fail as ``5 lines meet at 4 distinct points``.
        """
        part = Part(name='centerline_probe', units=UnitSystem('mm', 'degree'),
                    material=Material.aluminum())

        @part.sketch(part.XY_plane)
        def profile(sk):
            a = sk.point(0 * mm, 0 * mm)
            b = sk.point(40 * mm, 0 * mm)
            c = sk.point(40 * mm, 40 * mm)
            d = sk.point(0 * mm, 40 * mm)
            sk.line(a, b)
            sk.line(b, c)
            sk.line(c, d)
            sk.line(d, a)
            axis = sk.line(sk.point(0 * mm, 20 * mm),
                           sk.point(40 * mm, 20 * mm), name='axis')
            sk.construction(axis, name='CL')
            return sk

        part.extrude(profile, depth=10 * mm, name='Pad')
        pts, why = closed_line_chain(_sketch(part))
        assert why is None, why
        assert len(pts) == 4

    def test_construction_only_lines_never_form_a_profile(self):
        part = Part(name='cl_only', units=UnitSystem('mm', 'degree'),
                    material=Material.aluminum())

        @part.sketch(part.XY_plane)
        def profile(sk):
            pts = [sk.point(x * mm, y * mm)
                   for x, y in ((0, 0), (20, 0), (20, 20), (0, 20))]
            for i in range(4):
                line = sk.line(pts[i], pts[(i + 1) % 4], name=f'L{i}')
                sk.construction(line, name=f'CL{i}')
            return sk

        part.extrude(profile, depth=5 * mm, name='Pad')
        pts, why = closed_line_chain(_sketch(part))
        assert pts is None
        assert why is not None and 'no lines' in why

    def test_a_branched_non_construction_chain_is_still_refused(self):
        part = Part(name='branch', units=UnitSystem('mm', 'degree'),
                    material=Material.aluminum())

        @part.sketch(part.XY_plane)
        def profile(sk):
            a = sk.point(0 * mm, 0 * mm)
            b = sk.point(30 * mm, 0 * mm)
            c = sk.point(30 * mm, 20 * mm)
            d = sk.point(0 * mm, 20 * mm)
            sk.line(a, b)
            sk.line(b, c)
            sk.line(c, d)
            sk.line(d, a)
            sk.line(b, sk.point(40 * mm, 10 * mm))
            return sk

        part.extrude(profile, depth=5 * mm, name='Pad')
        pts, why = closed_line_chain(_sketch(part))
        assert pts is None
        assert why is not None
        assert ('meet at' in why) or ('meeting' in why) or ('open' in why)

    def test_corners_are_matched_by_position_not_identity(self):
        """A solved sketch closes to the solver's tolerance, and two
        coincident points constrained together are two objects. Matching
        on `SketchPoint` identity would read the shipped bracket as four
        separate segments."""
        part = KenformaRunner().run(
            str(Path(__file__).parent.parent / 'examples'
                / 'bracket.kenforma')).part
        sk = next(f.params['sketch'] for f in part.features
                  if f.kind == 'sketch' and f.name == 'flange_profile')
        pts, why = closed_line_chain(sk)
        assert why is None and len(pts) == 4


class TestAxisAlignedRectangle:

    def test_a_rectangle_gives_its_centre_and_half_extents(self):
        pts, _ = closed_line_chain(_sketch(_part(RECTANGLE)))
        cx, cy, hw, hh = axis_aligned_rectangle(pts)
        assert (cx, cy, hw, hh) == pytest.approx(
            (0.015, 0.010, 0.015, 0.010), rel=1e-12)

    def test_an_l_shape_is_not_one(self):
        pts, _ = closed_line_chain(_sketch(_part(L_SHAPE)))
        assert axis_aligned_rectangle(pts) is None

    def test_a_rotated_rectangle_is_not_one(self):
        """It is still a rectangle; it is not an *axis-aligned* one, and
        `sdf_box` without a rotation would be the wrong solid."""
        pts, _ = closed_line_chain(
            _sketch(_part([(10, 0), (30, 10), (20, 30), (0, 20)])))
        assert axis_aligned_rectangle(pts) is None

    def test_a_trapezoid_is_not_one(self):
        pts, _ = closed_line_chain(
            _sketch(_part([(0, 0), (30, 0), (25, 20), (5, 20)])))
        assert axis_aligned_rectangle(pts) is None


# ── what the compiler emits ──────────────────────────────────────────────────

@pytest.fixture(scope='module')
def bracket_src():
    return (Path(__file__).parent.parent / 'examples'
            / 'bracket.kenforma').read_text(encoding='utf-8')


class TestTheBracketIsFilletableNow:
    """The case this exists for."""

    def _build(self, tmp_path, src, fillet=None):
        if fillet:
            src += (f"\npart.fillet(part.named_face({fillet!r}), "
                    f"radius=0.0625 * inch, name='EdgeBreak')\n")
        path = tmp_path / 'probe.kenforma'
        path.write_text(src, encoding='utf-8')
        result = KenformaRunner().run(str(path))
        assert result.success, result.errors
        return result.part

    def test_flange_profile_still_compiles_to_sdf_box(self, tmp_path,
                                                      bracket_src):
        """Unchanged output, for the reason that matters: the rectangle
        the chain describes *is* the sketch's bounding box, so reading
        it properly emits exactly what guessing it emitted."""
        glsl = GlslSdfCompiler().compile(self._build(tmp_path, bracket_src))
        assert glsl.count('sdf_box(') == 1
        assert glsl.count('_sdPolygonEdge') == 0

    def test_a_top_fillet_now_emits_a_rounding(self, tmp_path, bracket_src):
        """Was `FeatureBuildError`, 'as the bounding box of its sketch'."""
        glsl = GlslSdfCompiler().compile(
            self._build(tmp_path, bracket_src, fillet='Boss1.top'))
        assert 'sdf_round_intersect' in glsl
        assert 'sdf_box2d' in glsl, (
            'the lateral field should be the exact rectangle, not a '
            'polygon walk over its four edges')

    def test_a_lateral_face_is_still_refused(self, tmp_path, bracket_src):
        """Reading the profile does not make `side_1` roundable. That
        refusal is about which face, not about the spelling. OCC builds
        the solid, so the viewport draws the host sharp."""
        compiler = GlslSdfCompiler()
        glsl = compiler.compile(
            self._build(tmp_path, bracket_src, fillet='Boss1.side_1'))
        assert any(item[0] == 'EdgeBreak' and item[2] == 'lateral_face'
                   for item in compiler.last_undrawn)
        assert 'sdf_round_intersect' not in glsl


class TestTheTwoSpellingsAgree:
    """The invariant worth having: what the emitter produces depends on
    the profile, not on how it was typed."""

    def test_a_non_rectangle_compiles_to_identical_glsl(self):
        """Both go through the polygon path, so this is textual."""
        lines = GlslSdfCompiler().compile(_part(L_SHAPE))
        poly = GlslSdfCompiler().compile(
            _part(L_SHAPE, spelling='polyline'))
        assert lines == poly

    def test_a_rectangle_compiles_to_the_same_field(self):
        """Here the two differ in *form* on purpose — the chain takes
        `sdf_box`, the polyline keeps its polygon walk (see the module
        docstring for why that is not changed here). Text cannot be the
        test, so the field is: both are exact for a rectangle, so they
        must agree to float noise.
        """
        from kenforma.gpu.glsl_eval import compile_field

        lines = GlslSdfCompiler().compile(_part(RECTANGLE))
        poly = GlslSdfCompiler().compile(
            _part(RECTANGLE, spelling='polyline'))
        assert lines != poly and 'sdf_box(' in lines
        assert '_sdPolygonEdge' in poly

        rng = np.random.default_rng(20260909)
        pts = np.column_stack([rng.uniform(-0.01, 0.04, 4000),
                               rng.uniform(-0.01, 0.03, 4000),
                               rng.uniform(-0.01, 0.02, 4000)])
        a, b = compile_field(lines)(pts), compile_field(poly)(pts)
        assert np.abs(a - b).max() < 1e-12
        assert not (np.sign(a) != np.sign(b)).any()


class TestConstructionIsNotAProfileEdge:
    """#3162: the compiler's chain walk matches the kernel."""

    def test_a_closed_profile_plus_centerline_is_drawn(self):
        part = Part(name='centerline_drawn', units=UnitSystem('mm', 'degree'),
                    material=Material.aluminum())

        @part.sketch(part.XY_plane)
        def profile(sk):
            a = sk.point(0 * mm, 0 * mm)
            b = sk.point(40 * mm, 0 * mm)
            c = sk.point(40 * mm, 40 * mm)
            d = sk.point(0 * mm, 40 * mm)
            sk.line(a, b)
            sk.line(b, c)
            sk.line(c, d)
            sk.line(d, a)
            axis = sk.line(sk.point(0 * mm, 20 * mm),
                           sk.point(40 * mm, 20 * mm), name='axis')
            sk.construction(axis, name='CL')
            return sk

        part.extrude(profile, depth=10 * mm, name='Pad')
        compiler = GlslSdfCompiler()
        glsl = compiler.compile(part)
        assert compiler.last_undrawn == []
        assert 'Not drawn' not in ''.join(
            f'Not drawn: {n} ({k}): {r}' for n, k, r in compiler.last_undrawn)
        assert 'sdf_box(' in glsl or '_sdPolygonEdge' in glsl


class TestAnUnreadableOutlineIsStillRefused:

    def _rounded(self, corners, close=True):
        part = _part(corners, close=close, depth_mm=20.0)
        extrude = next(f for f in part.features if f.kind == 'extrude')
        part.fillet(part.named_face(f'{extrude.name}.top'),
                    radius=1.0 * mm, name='R')
        return part

    def test_an_open_outline_names_what_is_wrong_with_it(self):
        """An open chain with a rounding is main's bounding-box refusal.

        The message names the separate lines. No ``sdf_box`` is emitted.
        """
        from kenforma.export.step import FeatureBuildError
        with pytest.raises(FeatureBuildError) as caught:
            GlslSdfCompiler().compile(self._rounded(L_SHAPE, close=False))
        text = str(caught.value)
        assert 'bounding box' in text
        assert 'drawn as separate lines' in text
        assert 'do not form one simple loop' in text

    def test_two_lines_with_a_rounding_name_the_open_chain(self):
        """The #2654 open-chain half. It stays a raise, not a box."""
        from kenforma.export.step import FeatureBuildError
        part = _part([(0, 0), (20, 0), (20, 10)], close=False, depth_mm=8.0)
        extrude = next(f for f in part.features if f.kind == 'extrude')
        part.fillet(part.named_face(f'{extrude.name}.top'),
                    radius=1.0 * mm, name='R')
        with pytest.raises(FeatureBuildError) as caught:
            GlslSdfCompiler().compile(part)
        text = str(caught.value)
        assert 'bounding box' in text
        assert 'drawn as separate lines' in text
        assert 'cannot close' in text

    def test_the_advice_no_longer_says_only_polyline_or_circle(self):
        """A bowtie is not one simple loop, so a rounding on it raises.

        The way out still includes a closed chain of ``sk.line`` calls,
        which is a profile this emitter reads. No box is drawn.
        """
        from kenforma.export.step import FeatureBuildError
        with pytest.raises(FeatureBuildError) as caught:
            GlslSdfCompiler().compile(self._rounded(BOWTIE))
        text = str(caught.value)
        assert 'bounding box' in text
        assert 'closed chain of sk.line' in text
        assert 'crosses itself' in text


class TestTheShippedPartsDoNotMove:
    """Measured across `examples/` while writing this: the emitted GLSL
    of all 54 parts is byte-identical across the change, because all four
    line-only sketches are axis-aligned rectangles. Pinned here for the
    two that would be cheapest to break."""

    @pytest.mark.parametrize('example,expect_box', [
        ('bracket', True),
        ('mount_plate', True),
    ])
    def test_a_line_only_rectangle_still_emits_one_box_and_no_polygon(
            self, example, expect_box):
        part = KenformaRunner().run(
            str(Path(__file__).parent.parent / 'examples'
                / f'{example}.kenforma')).part
        glsl = GlslSdfCompiler().compile(part)
        assert ('sdf_box(' in glsl) is expect_box
        assert '_sdPolygonEdge' not in glsl
