"""
tests/test_boolean_validate_occ.py
==================================
#2812: product booleans refuse an invalid or volume-inconsistent solid.

Smooth ThruSections of three offset rectangles overshoots its end
sections. Fusing that loft with a 21 mm³ block used to return the
block (21.000 mm³) with no error. ``_fuse`` / ``_cut`` / ``_common``
now BRepCheck the result and check volume against the operands, and
raise :class:`FeatureBuildError`.

A well-behaved 2/3/4-section loft on a coplanar box still fuses.

What is not
-----------
* Changing ThruSections parametrization (#2814).
* Re-pinning volumes (#2813) or the #2785 station inset.
"""

from __future__ import annotations

import pytest

pytestmark = pytest.mark.occ

pytest.importorskip('OCC.Core', reason='pythonocc-core required')

from kenforma.export.step import FeatureBuildError
from kenforma.part import Material, Part
from kenforma.units import UnitSystem, mm


def _force_pairwise_pattern(monkeypatch):
    """Skip the multi-tool attempt so drop tests hit pairwise ``_fuse_parallel``."""
    monkeypatch.setattr(
        'kenforma.export._pattern_boolean.try_multitool_boolean',
        lambda *args, **kwargs: None,
    )


def _rect(sk, cx_mm, cy_mm=0.0, width_mm=2.0, height_mm=1.0):
    hx = width_mm / 2.0
    hy = height_mm / 2.0
    sk.polyline([
        ((cx_mm - hx) * mm, (cy_mm - hy) * mm),
        ((cx_mm + hx) * mm, (cy_mm - hy) * mm),
        ((cx_mm + hx) * mm, (cy_mm + hy) * mm),
        ((cx_mm - hx) * mm, (cy_mm + hy) * mm),
    ])
    return sk


def _block_21(part, name='Block'):
    """3 mm × 7 mm × 1 mm = 21 mm³, on the XY plane, centred at the origin."""

    @part.sketch(part.XY_plane, name=f'{name}_sk')
    def profile(sk):
        return _rect(sk, 0.0, 0.0, 3.0, 7.0)

    return part.extrude(profile, depth=1.0 * mm, name=name)


def _loft_rectangles(part, centres_x, name='Loft',
                     width_mm=2.0, height_mm=1.0):
    """Rectangles at z = 0, 1, … centred at the given x."""
    sketches = []
    for index, cx in enumerate(centres_x):
        plane = (part.XY_plane if index == 0
                 else part.offset_plane(part.XY_plane, offset=index * mm))

        def _draw(sk, cx=cx):
            return _rect(sk, cx, 0.0, width_mm, height_mm)

        sketches.append(part.sketch(plane, name=f'{name}_s{index}')(_draw))
    return part.loft(*sketches, name=name)


def _loft_solid(centres_x, *, width_mm=2.0, height_mm=2.0, name='Loft'):
    """Evaluate a lone loft of rectangles at the given x stations."""
    from kenforma.export.step import FeatureEvaluator

    part = Part(
        name=f'{name}_part',
        units=UnitSystem('mm', 'degree'),
        material=Material.aluminum(),
    )
    _loft_rectangles(
        part, centres_x, name=name, width_mm=width_mm, height_mm=height_mm)
    return FeatureEvaluator(part).evaluate()[1][0]


def _has_triangulation(shape):
    """True when any face of ``shape`` already has a triangulation."""
    from OCC.Core.BRep import BRep_Tool
    from OCC.Core.TopAbs import TopAbs_FACE
    from OCC.Core.TopExp import TopExp_Explorer
    from OCC.Core.TopLoc import TopLoc_Location
    from OCC.Core.TopoDS import topods

    walk = TopExp_Explorer(shape, TopAbs_FACE)
    while walk.More():
        face = topods.Face(walk.Current())
        walk.Next()
        location = TopLoc_Location()
        if BRep_Tool.Triangulation(face, location) is not None:
            return True
    return False


def three_rectangle_repro():
    """Issue #2812: offset 2×1 mm sections at z=0,1,2 fused with 21 mm³."""
    part = Part(
        name='loft_overshoot_repro',
        units=UnitSystem('mm', 'degree'),
        material=Material.aluminum(),
    )
    _block_21(part)
    _loft_rectangles(part, (0.0, 10.0, 11.0))
    return part


def coplanar_loft_on_box(n_sections):
    """Same 2×1 mm footprint at each station, fused with the 21 mm³ block."""
    part = Part(
        name=f'coplanar_loft_{n_sections}',
        units=UnitSystem('mm', 'degree'),
        material=Material.aluminum(),
    )
    _block_21(part)
    _loft_rectangles(part, tuple(0.0 for _ in range(n_sections)))
    return part


def _evaluate(part):
    pytest.importorskip('OCC.Core', reason='needs the OCC evaluator')
    from kenforma.export.step import FeatureEvaluator

    evaluator = FeatureEvaluator(part)
    return evaluator.evaluate(), list(evaluator.warnings)


def _volume(solid):
    from OCC.Core.BRepGProp import brepgprop
    from OCC.Core.GProp import GProp_GProps

    props = GProp_GProps()
    brepgprop.VolumeProperties(solid, props)
    return float(props.Mass())


class TestOffsetLoftFuseRefuses:
    """On main the fuse returns 21.000 mm³. Head must raise."""

    def test_three_rectangle_repro_raises_feature_build_error(self):
        from kenforma.export.step import FeatureBuildError

        with pytest.raises(FeatureBuildError) as caught:
            _evaluate(three_rectangle_repro())
        message = str(caught.value)
        assert 'boolean' in message.lower()
        assert (
            'invalid' in message.lower()
            or 'dropped' in message.lower()
            or 'volume' in message.lower()
            or 'smaller' in message.lower()
        )


class TestCoplanarLoftStillFuses:
    """A well-behaved loft on a coplanar box is still a real fuse."""

    @pytest.mark.parametrize('n_sections', (2, 3, 4))
    def test_stacked_rectangles_fuse_with_the_block(self, n_sections):
        from OCC.Core.BRepCheck import BRepCheck_Analyzer

        (_compound, solids), warnings = _evaluate(
            coplanar_loft_on_box(n_sections))
        assert len(solids) == 1
        volume = _volume(solids[0])
        # Two sections sit at z=0 and z=1, so the loft is inside the
        # 1 mm block (containment, volume stays 21). Three and four
        # sections continue past z=1 and add material.
        assert volume >= 21.0
        if n_sections >= 3:
            assert volume > 21.0
        assert BRepCheck_Analyzer(solids[0]).IsValid()
        assert not any('boolean' in w.lower() and 'skip' in w.lower()
                       for w in warnings)


def _box(x, y, z, dx, dy, dz):
    from OCC.Core.BRepPrimAPI import BRepPrimAPI_MakeBox
    from OCC.Core.gp import gp_Pnt

    return BRepPrimAPI_MakeBox(gp_Pnt(x, y, z), dx, dy, dz).Shape()


def _hub_and_blades():
    """Hub r=20 plus 4 blades r=15–40 (each 25×4×5 = 500 mm³)."""
    import math

    from OCC.Core.BRepBuilderAPI import BRepBuilderAPI_Transform
    from OCC.Core.BRepPrimAPI import (
        BRepPrimAPI_MakeBox, BRepPrimAPI_MakeCylinder,
    )
    from OCC.Core.gp import gp_Ax1, gp_Ax2, gp_Dir, gp_Pnt, gp_Trsf

    hub = BRepPrimAPI_MakeCylinder(
        gp_Ax2(gp_Pnt(0.0, 0.0, 0.0), gp_Dir(0.0, 0.0, 1.0)),
        20.0, 5.0,
    ).Shape()
    seed = BRepPrimAPI_MakeBox(
        gp_Pnt(15.0, -2.0, 0.0), 25.0, 4.0, 5.0,
    ).Shape()
    clones = []
    for index in range(4):
        trsf = gp_Trsf()
        if index:
            trsf.SetRotation(
                gp_Ax1(gp_Pnt(0.0, 0.0, 0.0), gp_Dir(0.0, 0.0, 1.0)),
                index * math.pi / 2.0,
            )
        clones.append(BRepBuilderAPI_Transform(seed, trsf, True).Shape())
    ev = _evaluator()
    intact = hub
    for clone in clones:
        intact = ev._fuse(intact, clone)
    return hub, clones, intact


def _cut_from_solid(solid, origin, dx, dy, dz):
    from OCC.Core.BRepAlgoAPI import BRepAlgoAPI_Cut
    from OCC.Core.BRepPrimAPI import BRepPrimAPI_MakeBox
    from OCC.Core.gp import gp_Pnt

    cutter = BRepPrimAPI_MakeBox(gp_Pnt(*origin), dx, dy, dz).Shape()
    cut = BRepAlgoAPI_Cut(solid, cutter)
    cut.Build()
    return cut.Shape()


def _hub_blades_through_slot():
    """Hub r=20 plus 4 blades; blade 0 slotted at x 28–32 (80 mm³ / 16 %)."""
    hub, clones, intact = _hub_and_blades()
    slotted = _cut_from_solid(intact, (28.0, -2.2, -0.1), 4.0, 4.4, 5.2)
    return hub, clones, intact, slotted


def _evaluator():
    from kenforma.export.step import FeatureEvaluator

    part = Part(
        name='fuse_drop_probe',
        units=UnitSystem('mm', 'degree'),
        material=Material.aluminum(),
    )
    return FeatureEvaluator(part)


def _ngon_prism(radius, height, n=48):
    """Regular n-gon prism on +Z. Face product with a box is heavy."""
    import math

    from OCC.Core.BRepBuilderAPI import (
        BRepBuilderAPI_MakeFace,
        BRepBuilderAPI_MakePolygon,
    )
    from OCC.Core.BRepPrimAPI import BRepPrimAPI_MakePrism
    from OCC.Core.gp import gp_Pnt, gp_Vec

    poly = BRepBuilderAPI_MakePolygon()
    for i in range(n):
        ang = 2.0 * math.pi * i / n
        poly.Add(gp_Pnt(radius * math.cos(ang), radius * math.sin(ang), 0.0))
    poly.Close()
    face = BRepBuilderAPI_MakeFace(poly.Wire()).Face()
    return BRepPrimAPI_MakePrism(face, gp_Vec(0.0, 0.0, height)).Shape()


def _rotate_z(shape, angle_deg):
    import math

    from OCC.Core.BRepBuilderAPI import BRepBuilderAPI_Transform
    from OCC.Core.gp import gp_Ax1, gp_Dir, gp_Pnt, gp_Trsf

    trsf = gp_Trsf()
    trsf.SetRotation(
        gp_Ax1(gp_Pnt(0.0, 0.0, 0.0), gp_Dir(0.0, 0.0, 1.0)),
        math.radians(angle_deg),
    )
    return BRepBuilderAPI_Transform(shape, trsf, True).Shape(), trsf


def _translate(shape, dx, dy, dz=0.0):
    from OCC.Core.BRepBuilderAPI import BRepBuilderAPI_Transform
    from OCC.Core.gp import gp_Trsf, gp_Vec

    trsf = gp_Trsf()
    trsf.SetTranslation(gp_Vec(dx, dy, dz))
    return BRepBuilderAPI_Transform(shape, trsf, True).Shape()


def _rooted_blade(angle_deg=0.0, r0=15.0, r1=40.0, thick=4.0, height=5.0):
    """Hub r=20 plus a 500 mm³ blade box from r=15 to r=40 (5 mm root)."""
    hub = _ngon_prism(20.0, 8.0)
    blade, trsf = _rotate_z(_box(r0, -thick / 2.0, 0.0, r1 - r0, thick, height), angle_deg)
    return hub, blade, trsf


def _four_rooted_blades():
    blades = []
    trsfs = []
    for ang in (0.0, 90.0, 180.0, 270.0):
        _h, blade, trsf = _rooted_blade(ang)
        blades.append(blade)
        trsfs.append(trsf)
    return blades, trsfs


def _short_blade(angle_deg, lost_len_mm, r0=15.0, thick=4.0, height=5.0):
    """Blade whose tip is shorter by ``lost_len_mm`` (8 % = 2 mm, 40 % = 10 mm)."""
    remaining = 25.0 - lost_len_mm
    return _rotate_z(_box(r0, -thick / 2.0, 0.0, remaining, thick, height), angle_deg)[0]


def _fuse_many_shapes(shapes):
    from OCC.Core.BRepAlgoAPI import BRepAlgoAPI_Fuse

    result = shapes[0]
    for extra in shapes[1:]:
        fused = BRepAlgoAPI_Fuse(result, extra)
        fused.Build()
        result = fused.Shape()
    return result


def _concave_seed(kind):
    """KR-A concave / thin tools, rooted at x=15 like the 25 mm blade."""
    from OCC.Core.BRepAlgoAPI import BRepAlgoAPI_Cut, BRepAlgoAPI_Fuse
    from OCC.Core.BRepPrimAPI import BRepPrimAPI_MakeTorus
    from OCC.Core.gp import gp_Ax2, gp_Dir, gp_Pnt

    if kind == 'L':
        a = _box(15.0, -2.0, 0.0, 25.0, 4.0, 5.0)
        b = _box(15.0, -2.0, 0.0, 4.0, 12.0, 5.0)
        op = BRepAlgoAPI_Fuse(a, b)
        op.Build()
        return op.Shape()
    if kind == 'U':
        return _cut_from_solid(
            _box(15.0, -4.0, 0.0, 25.0, 8.0, 5.0),
            (20.0, -2.0, -0.1), 15.0, 4.0, 5.2)
    if kind == 'C':
        return _cut_from_solid(
            _box(15.0, -4.0, 0.0, 25.0, 8.0, 5.0),
            (18.0, -4.1, 1.0), 19.0, 6.0, 3.0)
    if kind == 'groove':
        return _cut_from_solid(
            _box(15.0, -2.0, 0.0, 25.0, 4.0, 5.0),
            (22.0, -2.1, 2.0), 6.0, 4.2, 3.0)
    if kind == 'hollow':
        return _cut_from_solid(
            _box(15.0, -3.0, 0.0, 20.0, 6.0, 5.0),
            (17.0, -1.5, 1.0), 16.0, 3.0, 3.0)
    if kind == 'fork':
        return _cut_from_solid(
            _box(15.0, -3.0, 0.0, 25.0, 6.0, 5.0),
            (20.0, -1.0, -0.1), 20.0, 2.0, 5.2)
    if kind == 'torus':
        return BRepPrimAPI_MakeTorus(
            gp_Ax2(gp_Pnt(30.0, 0.0, 2.5), gp_Dir(0.0, 0.0, 1.0)),
            8.0, 2.0,
        ).Shape()
    if kind == 'plate_thin_z':
        return _box(15.0, -2.0, 0.0, 25.0, 4.0, 0.01)
    if kind == 'plate_thin_y':
        return _box(15.0, 0.0, 0.0, 25.0, 0.01, 5.0)
    raise ValueError(kind)


def _four_copies_on_hub(seed):
    """Hub r=20 plus four Z-rotations of ``seed``."""
    import math

    from OCC.Core.BRepBuilderAPI import BRepBuilderAPI_Transform
    from OCC.Core.BRepPrimAPI import BRepPrimAPI_MakeCylinder
    from OCC.Core.gp import gp_Ax1, gp_Ax2, gp_Dir, gp_Pnt, gp_Trsf

    hub = BRepPrimAPI_MakeCylinder(
        gp_Ax2(gp_Pnt(0.0, 0.0, 0.0), gp_Dir(0.0, 0.0, 1.0)),
        20.0, 5.0,
    ).Shape()
    clones = []
    for index in range(4):
        trsf = gp_Trsf()
        if index:
            trsf.SetRotation(
                gp_Ax1(gp_Pnt(0.0, 0.0, 0.0), gp_Dir(0.0, 0.0, 1.0)),
                index * math.pi / 2.0,
            )
        clones.append(BRepBuilderAPI_Transform(seed, trsf, True).Shape())
    ev = _evaluator()
    intact = hub
    for clone in clones:
        intact = ev._fuse(intact, clone)
    return hub, clones, intact


def _wide_chord_blades():
    """Hub plus four 25×40×5 pads at 90°. Sibling AABBs overlap."""
    return _four_copies_on_hub(_box(15.0, -20.0, 0.0, 25.0, 40.0, 5.0))


def _hub_and_one_blade():
    """Hub r=20 plus the unrotated 25×4×5 blade."""
    hub, clones, _four = _hub_and_blades()
    ev = _evaluator()
    intact = ev._fuse(hub, clones[0])
    return hub, clones[0], intact


def _touching_row_on_plate(count=4):
    """Plate plus a linear row of 10 mm cubes that share faces."""
    plate = _box(0.0, 0.0, 0.0, float(count) * 10.0 + 4.0, 16.0, 5.0)
    clones = [
        _box(2.0 + float(i) * 10.0, 3.0, 2.0, 10.0, 10.0, 10.0)
        for i in range(count)
    ]
    ev = _evaluator()
    intact = plate
    for clone in clones:
        intact = ev._fuse(intact, clone)
    return plate, clones, intact


def _two_different_tools_on_plate():
    """Plate plus two tools with different plate caps (KR-A B3).

    Tool A cap 500 mm³, tool B cap 200 mm³, V_B = 1000 mm³. Reusing
    A's cap for B under-counts expected added by 300 mm³ = 30 % of B.
    """
    plate = _box(0.0, 0.0, 0.0, 50.0, 30.0, 10.0)
    tool_a = _box(0.0, 0.0, 8.75, 20.0, 20.0, 20.0)
    tool_b = _box(25.0, 0.0, 8.0, 10.0, 10.0, 10.0)
    ev = _evaluator()
    intact = ev._fuse(ev._fuse(plate, tool_a), tool_b)
    return plate, tool_a, tool_b, intact


class TestDroppedOperandStillRefused:
    """A fuse that returns only the largest body must still refuse."""

    def test_fuse_that_drops_a_small_operand_is_refused(self):
        from kenforma.export.step import FeatureBuildError

        large = _box(0.0, 0.0, 0.0, 10.0, 10.0, 10.0)
        small = _box(30.0, 0.0, 0.0, 2.0, 2.0, 2.0)
        with pytest.raises(FeatureBuildError) as caught:
            _evaluator()._validate_boolean_result('fuse', large, large, small)
        message = str(caught.value)
        assert 'silently dropped an operand' in message
        assert '8.000 mm3' in message

    def test_contained_small_operand_does_not_call_common(self, monkeypatch):
        """Cheap inclusion must accept a box inside the result.

        The NGV vanes are this case: result ≈ largest, small tool
        sits in the body. Common of the result with the largest
        operand is the waste this path removes. Hub+blade drops
        grow the solid and use the volume gate instead.
        """
        from kenforma.export.step import FeatureEvaluator

        def boom(_a, _b):
            raise AssertionError('Common should not run for a contained tool')

        monkeypatch.setattr(FeatureEvaluator, '_raw_common', staticmethod(boom))
        large = _box(0.0, 0.0, 0.0, 10.0, 10.0, 10.0)
        small = _box(2.0, 2.0, 2.0, 2.0, 2.0, 2.0)
        _evaluator()._validate_boolean_result('fuse', large, large, small)

    def test_dense_samples_run_on_contained_one_operand(self, monkeypatch):
        """N3: 1-operand no-growth, box inside → dense samples run."""
        from kenforma.export.step import FeatureEvaluator

        dense = {'n': 0}
        real = FeatureEvaluator._dense_interior_sample_points

        def spy(self, shape):
            dense['n'] += 1
            return real(self, shape)

        monkeypatch.setattr(
            FeatureEvaluator, '_dense_interior_sample_points', spy)
        large = _box(0.0, 0.0, 0.0, 10.0, 10.0, 10.0)
        small = _box(2.0, 2.0, 2.0, 2.0, 2.0, 2.0)
        _evaluator()._validate_boolean_result('fuse', large, large, small)
        assert dense['n'] >= 1

    def test_dense_samples_skipped_when_box_is_outside(self, monkeypatch):
        """N3: KR-A S1 — box fail skips the 42 classifications."""
        from kenforma.export.step import FeatureBuildError, FeatureEvaluator

        def boom(self, _shape):
            raise AssertionError('dense should not run when box is outside')

        monkeypatch.setattr(
            FeatureEvaluator, '_dense_interior_sample_points', boom)
        large = _box(0.0, 0.0, 0.0, 10.0, 10.0, 10.0)
        small = _box(8.0, 4.0, 4.0, 8.0, 2.0, 2.0)
        with pytest.raises(FeatureBuildError) as caught:
            _evaluator()._validate_boolean_result(
                'fuse', large, large, small)
        assert 'silently dropped an operand' in str(caught.value)

    def test_mostly_embedded_operand_with_a_tip_outside_is_refused(self):
        """A small box mostly inside the large one, tip sticking out.

        The result is only the large box, so the tip was dropped.
        The 8×2×2 box runs x 8 to 16; its centroid is at x=12,
        outside the 10³ body.
        """
        from kenforma.export.step import FeatureBuildError

        large = _box(0.0, 0.0, 0.0, 10.0, 10.0, 10.0)
        small = _box(8.0, 4.0, 4.0, 8.0, 2.0, 2.0)
        with pytest.raises(FeatureBuildError) as caught:
            _evaluator()._validate_boolean_result('fuse', large, large, small)
        assert 'silently dropped an operand' in str(caught.value)

    def test_half_millimetre_tip_outside_is_refused(self):
        """8×2×2 box from x=2.5, tip 0.5 mm past a 10³ result.

        Pulled samples all classify IN (the tip vertex is pulled to
        x=9.7). Raw vertices and the operand bbox do not sit inside
        the result, so Common must still refuse. Main refuses this
        (retained 30 + 1.6 < 32).
        """
        from kenforma.export.step import FeatureBuildError

        large = _box(0.0, 0.0, 0.0, 10.0, 10.0, 10.0)
        small = _box(2.5, 4.0, 4.0, 8.0, 2.0, 2.0)
        with pytest.raises(FeatureBuildError) as caught:
            _evaluator()._validate_boolean_result('fuse', large, large, small)
        assert 'silently dropped an operand' in str(caught.value)

    def test_dropped_disjoint_sibling_is_refused(self):
        """Three disjoint tools; result grew by two. The third must refuse.

        Growth from the kept siblings used to skip the dropped one:
        ``v_result − largest >= each tool`` was true for every copy.
        """
        from kenforma.export.step import FeatureBuildError

        large = _box(0.0, 0.0, 0.0, 10.0, 10.0, 10.0)
        a = _box(20.0, 0.0, 0.0, 2.0, 2.0, 2.0)
        b = _box(30.0, 0.0, 0.0, 2.0, 2.0, 2.0)
        c = _box(40.0, 0.0, 0.0, 2.0, 2.0, 2.0)
        ev = _evaluator()
        kept = ev._fuse(ev._fuse(large, a), b)
        with pytest.raises(FeatureBuildError) as caught:
            ev._validate_boolean_result('fuse', kept, large, a, b, c)
        assert 'silently dropped an operand' in str(caught.value)

    def test_bulging_lofted_operand_is_refused(self):
        """Lofted operand at original x=6; 24 % drop must refuse.

        Result: 4×4 mm ThruSections at x=0, 8, 0. Add() xmax is 18 mm
        (control-point hull); AddOptimal(..., False, False) xmax is
        10 mm. Operand: 2×2 mm sections at x=0, 6, 0. Its Add() box
        reaches x=13 — inside the old result box, outside the
        optimal one. End-section vertices classify ON and the tight
        AABB sits inside; Common retains ~6 of 8 mm³. The cheap
        path must refuse (mesh-on-Copy OUT, same order as #3004).
        Pin stays at x=6; do not move it outward.
        """
        from kenforma.export.step import FeatureBuildError, FeatureEvaluator

        result_part = Part(
            name='lofted_result',
            units=UnitSystem('mm', 'degree'),
            material=Material.aluminum(),
        )
        _loft_rectangles(
            result_part, (0.0, 8.0, 0.0), name='Result',
            width_mm=4.0, height_mm=4.0)
        result = FeatureEvaluator(result_part).evaluate()[1][0]

        op_part = Part(
            name='lofted_operand',
            units=UnitSystem('mm', 'degree'),
            material=Material.aluminum(),
        )
        _loft_rectangles(
            op_part, (0.0, 6.0, 0.0), name='Operand',
            width_mm=2.0, height_mm=2.0)
        operand = FeatureEvaluator(op_part).evaluate()[1][0]

        ev = _evaluator()
        add_box = ev._bbox_corners_mm(result, optimal=False)
        opt_box = ev._bbox_corners_mm(result, optimal=True)
        op_box = ev._bbox_corners_mm(operand, optimal=False)
        assert ev._bbox_inside(op_box, add_box)
        assert not ev._bbox_inside(op_box, opt_box)

        assert not _has_triangulation(operand)
        assert not _has_triangulation(result)
        volume_before = _volume(operand)
        with pytest.raises(FeatureBuildError) as caught:
            ev._validate_boolean_result('fuse', result, result, operand)
        assert 'silently dropped an operand' in str(caught.value)
        assert not _has_triangulation(operand)
        assert not _has_triangulation(result)
        assert _volume(operand) == pytest.approx(volume_before)
        assert _volume(operand) == pytest.approx(8.0, abs=1e-3)

    def test_drop_check_meshes_a_copy_not_the_operand(self):
        """QA A2 from #2994: the operand is never meshed, only a copy.

        The x=6 loft bulge is the mesh-before-accept path. After the
        drop-check the operand still has no triangulation and the
        same volume.
        """
        from kenforma.export.step import FeatureBuildError

        result = _loft_solid(
            (0.0, 8.0, 0.0), width_mm=4.0, height_mm=4.0, name='Result')
        operand = _loft_solid(
            (0.0, 6.0, 0.0), width_mm=2.0, height_mm=2.0, name='Operand')
        ev = _evaluator()
        assert not _has_triangulation(operand)
        volume_before = _volume(operand)
        with pytest.raises(FeatureBuildError) as caught:
            ev._validate_boolean_result('fuse', result, result, operand)
        assert 'silently dropped an operand' in str(caught.value)
        assert not _has_triangulation(operand)
        assert _volume(operand) == pytest.approx(volume_before)
        assert _volume(operand) == pytest.approx(8.0, abs=1e-3)

    def test_notched_result_dropped_corner_is_refused(self):
        """Corner notch: samples IN and the AABB sits inside.

        Result is a 10³ box minus x 8–10, y 0–2, z 0–2. Operand
        ``_box(2, 0.5, 0.5, 6.6, 1, 1)`` has its far vertices in the
        notch; pulled samples stay IN (x 7.94). Vertices are OUT, so
        box-accept must not fire; Common refuses.
        """
        from OCC.Core.BRepAlgoAPI import BRepAlgoAPI_Cut
        from kenforma.export.step import FeatureBuildError

        large = _box(0.0, 0.0, 0.0, 10.0, 10.0, 10.0)
        notch = _box(8.0, 0.0, 0.0, 2.0, 2.0, 2.0)
        cut = BRepAlgoAPI_Cut(large, notch)
        cut.Build()
        result = cut.Shape()
        small = _box(2.0, 0.5, 0.5, 6.6, 1.0, 1.0)
        ev = _evaluator()
        samples = ev._interior_sample_points(small)
        assert samples
        assert all(state == 'in' for state in ev._classify_points(
            result, samples))
        assert ev._bbox_inside(
            ev._bbox_corners_mm(small), ev._bbox_corners_mm(result))
        vertex_states = ev._classify_points(
            result, ev._raw_vertices(small))
        assert any(state == 'out' for state in vertex_states)
        with pytest.raises(FeatureBuildError) as caught:
            ev._validate_boolean_result('fuse', result, result, small)
        assert 'silently dropped an operand' in str(caught.value)

    def test_contained_loft_add_hull_accepts_without_common(self, monkeypatch):
        """Add() hull pokes past; AddOptimal sits inside. No Common.

        A 4×4 loft at x=0, 8, 0 is geometrically inside a box cut
        to the tight AABB plus a millimetre. The control-point hull
        does not sit inside that box; the tight box does. (A 2×2
        loft of the same stations has no interior IN sample.)
        """
        from kenforma.export.step import FeatureEvaluator
        from OCC.Core.BRepPrimAPI import BRepPrimAPI_MakeBox
        from OCC.Core.gp import gp_Pnt

        def boom(_a, _b):
            raise AssertionError('Common should not run for a tight-box accept')

        monkeypatch.setattr(FeatureEvaluator, '_raw_common', staticmethod(boom))
        operand = _loft_solid((0.0, 8.0, 0.0), width_mm=4.0, height_mm=4.0)
        ev = _evaluator()
        add = ev._bbox_corners_mm(operand, optimal=False)
        opt = ev._bbox_corners_mm(operand)
        pad = 1.0
        result = BRepPrimAPI_MakeBox(
            gp_Pnt(opt[0] - pad, opt[1] - pad, opt[2] - pad),
            (opt[3] - opt[0]) + 2.0 * pad,
            (opt[4] - opt[1]) + 2.0 * pad,
            (opt[5] - opt[2]) + 2.0 * pad,
        ).Shape()
        result_opt = ev._bbox_corners_mm(result)
        assert ev._bbox_inside(opt, result_opt)
        assert not ev._bbox_inside(add, result_opt)
        ev._validate_boolean_result('fuse', result, result, operand)

    def test_bbox_only_overshoot_is_refused(self, monkeypatch):
        """Samples and vertices forced IN; only the tight box fails.

        ``_classify_points`` returns all ``'in'``, so the bulge loft
        is not caught by samples, vertices or mesh. The box test
        does not accept; Common refuses.
        """
        from kenforma.export.step import FeatureBuildError, FeatureEvaluator

        result = _loft_solid(
            (0.0, 8.0, 0.0), width_mm=4.0, height_mm=4.0)
        operand = _loft_solid(
            (0.0, 12.0, 0.0), width_mm=2.0, height_mm=2.0)
        ev = _evaluator()
        assert not ev._bbox_inside(
            ev._bbox_corners_mm(operand), ev._bbox_corners_mm(result))

        def all_in(self, solid, points, *, classifier=None):
            return ['in'] * len(points)

        monkeypatch.setattr(FeatureEvaluator, '_classify_points', all_in)
        commons = {'n': 0}
        real_common = FeatureEvaluator._raw_common

        def spy(a, b):
            commons['n'] += 1
            return real_common(a, b)

        monkeypatch.setattr(FeatureEvaluator, '_raw_common', staticmethod(spy))
        with pytest.raises(FeatureBuildError) as caught:
            ev._validate_boolean_result('fuse', result, result, operand)
        assert 'silently dropped an operand' in str(caught.value)
        assert commons['n'] >= 1
        assert not _has_triangulation(operand)

    def test_failed_raw_common_probe_names_the_probe(self, monkeypatch):
        """A failed inclusion Common is not reported as a dropped operand."""
        from kenforma.export.step import FeatureEvaluator

        def failed(_a, _b):
            return None

        monkeypatch.setattr(
            FeatureEvaluator, '_raw_common', staticmethod(failed))
        monkeypatch.setattr(
            FeatureEvaluator, '_bbox_inside', lambda *_a, **_k: False)
        large = _box(0.0, 0.0, 0.0, 10.0, 10.0, 10.0)
        small = _box(2.0, 2.0, 2.0, 2.0, 2.0, 2.0)
        with pytest.raises(FeatureBuildError) as caught:
            _evaluator()._validate_boolean_result('fuse', large, large, small)
        message = str(caught.value)
        assert 'inclusion Common probe failed' in message
        assert 'silently dropped an operand' not in message
        assert '8.000 mm3' in message

    def test_largest_operand_is_never_commoned(self, monkeypatch):
        """Largest operand cannot be dropped; skip its inclusion Common."""
        from kenforma.export.step import FeatureEvaluator

        large = _box(0.0, 0.0, 0.0, 10.0, 10.0, 10.0)
        small = _box(2.0, 2.0, 2.0, 2.0, 2.0, 2.0)
        commons = []
        real_common = FeatureEvaluator._raw_common

        def spy(a, b):
            commons.append(b)
            return real_common(a, b)

        monkeypatch.setattr(FeatureEvaluator, '_raw_common', staticmethod(spy))
        monkeypatch.setattr(
            FeatureEvaluator, '_bbox_inside', lambda *_a, **_k: False)
        ev = _evaluator()
        ev._validate_boolean_result('fuse', large, large, small)
        assert commons
        for operand in commons:
            assert not operand.IsSame(large)

    def test_native_cut_volume_bounds_stay_feature_build_error(self):
        """Native cut bounds still raise FeatureBuildError, not Boolean."""
        from kenforma.export.step import BooleanBuildError

        base = _box(0.0, 0.0, 0.0, 10.0, 10.0, 10.0)
        tool = _box(0.0, 0.0, 0.0, 2.0, 2.0, 2.0)
        huge = _box(0.0, 0.0, 0.0, 20.0, 20.0, 20.0)
        with pytest.raises(FeatureBuildError) as caught:
            _evaluator()._validate_boolean_result('cut', huge, base, tool)
        assert type(caught.value) is FeatureBuildError
        assert not isinstance(caught.value, BooleanBuildError)
        assert 'larger than the base' in str(caught.value)

    def test_heavy_mesh_out_inside_box_skips_common(self, monkeypatch):
        """Heavy + COM OUT of base + vertices/AABB: cheap True, no mesh.

        A contained pad whose COM sits in the base is not this
        path (buried-pad pin). The rooted blade's COM is outside
        the hub. The x=6 bulge is not heavy and still meshes.
        """
        from kenforma.export.step import FeatureEvaluator

        hub, blade, trsf = _rooted_blade()
        ev = _evaluator()
        result = ev._fuse(hub, blade)

        def boom(_a, _b):
            raise AssertionError(
                'Common must not run when the heavy shortcut holds')

        def mesh_boom(self, shape):
            raise AssertionError(
                'mesh must not run when the heavy shortcut holds')

        monkeypatch.setattr(FeatureEvaluator, '_raw_common', staticmethod(boom))
        monkeypatch.setattr(
            FeatureEvaluator, '_operand_mesh_points', mesh_boom)
        monkeypatch.setattr(
            FeatureEvaluator, '_inclusion_common_heavy',
            lambda self, result, operand: True)
        ev._validate_boolean_result(
            'fuse', result, hub, blade, placements=[trsf])
        cheap = ev._operand_inside_result(
            result, blade, base=hub)
        assert cheap is True, cheap

    def test_light_mesh_out_still_commons(self, monkeypatch):
        """Mesh OUT on a pair under the face cap still asks Common.

        The x=6 bulge is this path. Skipping Common whenever mesh
        is OUT would accept that 24 % drop.
        """
        from kenforma.export.step import FeatureEvaluator

        large = _box(0.0, 0.0, 0.0, 10.0, 10.0, 10.0)
        small = _box(2.0, 2.0, 2.0, 2.0, 2.0, 2.0)
        ev = _evaluator()
        assert not ev._inclusion_common_heavy(large, small)
        commons = {'n': 0}
        real_common = FeatureEvaluator._raw_common

        def spy(a, b):
            commons['n'] += 1
            return real_common(a, b)

        monkeypatch.setattr(FeatureEvaluator, '_raw_common', staticmethod(spy))
        monkeypatch.setattr(
            FeatureEvaluator, '_operand_mesh_points',
            lambda self, shape: [(20.0, 20.0, 20.0)])
        cheap = ev._operand_inside_result(large, small)
        assert cheap is False, cheap
        ev._validate_boolean_result('fuse', large, large, small)
        assert commons['n'] >= 1

    def test_overshooting_box_with_nodes_in_runs_common(self, monkeypatch):
        """Contained box, tight-box accept forced off: Common runs.

        Mesh nodes of a box inside the result are IN. Mesh is
        refuse-only, so it must not accept. The operand keeps no
        triangulation.
        """
        from kenforma.export.step import FeatureEvaluator

        large = _box(0.0, 0.0, 0.0, 10.0, 10.0, 10.0)
        small = _box(2.0, 2.0, 2.0, 2.0, 2.0, 2.0)
        ev = _evaluator()
        commons = {'n': 0}
        real_common = FeatureEvaluator._raw_common

        def spy(a, b):
            commons['n'] += 1
            return real_common(a, b)

        monkeypatch.setattr(FeatureEvaluator, '_raw_common', staticmethod(spy))
        monkeypatch.setattr(
            FeatureEvaluator, '_bbox_inside', lambda *a, **k: False)
        ev._validate_boolean_result('fuse', large, large, small)
        assert commons['n'] >= 1
        assert not _has_triangulation(small)

    def test_forty_percent_lost_blade_is_refused(self):
        """KR-A 5507399924: tip lost past r=30, COM still IN, refuse.

        Hub r=20, four 500 mm³ blades r=15–40. Result keeps blade 0
        only to r=30 (200 mm³ / 40 % gone). COM of the full blade
        sits in the stump. Vertices at the tip are OUT, so the
        heavy shortcut must not accept.
        """
        from kenforma.export.step import FeatureBuildError

        hub = _ngon_prism(20.0, 8.0)
        blades = []
        trsfs = []
        for ang in (0.0, 90.0, 180.0, 270.0):
            _h, blade, trsf = _rooted_blade(ang)
            blades.append(blade)
            trsfs.append(trsf)
        stump, _ = _rotate_z(_box(15.0, -2.0, 0.0, 15.0, 4.0, 5.0), 0.0)
        result = _fuse_many_shapes([hub, stump, blades[1], blades[2], blades[3]])
        ev = _evaluator()
        assert ev._inclusion_common_heavy(result, blades[0])
        result_keys = ev._result_vertex_keys(result)
        lost_tip = [
            point for point in ev._raw_vertices(blades[0])
            if ev._vertex_key_mm(point) not in result_keys
        ]
        assert lost_tip, 'lost tip must stay unmatched so classify runs'
        cheap = ev._operand_inside_result(result, blades[0], base=hub)
        assert cheap is not True, cheap
        with pytest.raises(FeatureBuildError) as caught:
            ev._validate_boolean_result(
                'fuse', result, hub, *blades, placements=trsfs)
        assert 'silently dropped an operand' in str(caught.value)

    def test_buried_pad_drop_is_refused(self):
        """60 % buried pad, fuse returns the base: COM IN is not enough."""
        from kenforma.export.step import FeatureBuildError

        base = _ngon_prism(20.0, 10.0)
        pad = _box(10.0, -2.0, 2.0, 16.0, 4.0, 4.0)
        ev = _evaluator()
        assert ev._inclusion_common_heavy(base, pad)
        cheap = ev._operand_inside_result(base, pad, base=base)
        assert cheap is not True, cheap
        with pytest.raises(FeatureBuildError) as caught:
            ev._validate_boolean_result('fuse', base, base, pad)
        assert 'silently dropped an operand' in str(caught.value)

    def test_overlapping_copy_drop_is_refused(self):
        """Dropped copy whose COM sits in a neighbour must still refuse."""
        from kenforma.export.step import FeatureBuildError

        hub = _ngon_prism(20.0, 8.0)
        kept, tr_kept = _rotate_z(_box(15.0, -4.0, 0.0, 25.0, 8.0, 5.0), 0.0)
        dropped, tr_drop = _rotate_z(_box(15.0, -2.0, 0.0, 25.0, 4.0, 5.0), 20.0)
        result = _fuse_many_shapes([hub, kept])
        ev = _evaluator()
        assert ev._inclusion_common_heavy(result, dropped)
        cheap = ev._operand_inside_result(result, dropped, base=hub)
        assert cheap is not True, cheap
        with pytest.raises(FeatureBuildError) as caught:
            ev._validate_boolean_result(
                'fuse', result, hub, kept, dropped,
                placements=[tr_kept, tr_drop])
        assert 'silently dropped an operand' in str(caught.value)

    def test_stale_overlap_dropped_copy_is_refused_through_volumes(self):
        """QA2 A2 / KR-A B5: a different-hub overlap must not skip a drop.

        An earlier one-tool fuse records seed∩hub overlap on this
        evaluator. A later 4-copy fuse on a disjoint hub, with one
        copy 8 % short, still has growth ≥ Σ(V − that overlap).
        ``_validate_boolean_volumes`` must refuse.
        """
        from kenforma.export.step import FeatureBuildError

        blades, trsfs = _four_rooted_blades()
        ev = _evaluator()
        seed_hub = _ngon_prism(20.0, 8.0)
        ev._fuse(seed_hub, blades[0])
        recorded = ev._fuse_tool_overlap
        assert recorded is not None
        overlap, rec_vol, rec_key = recorded
        assert rec_key is not None
        assert rec_vol == pytest.approx(500.0, rel=1e-3)
        assert overlap > 1.0

        far_hub = _box(100.0, -20.0, -4.0, 40.0, 40.0, 16.0)
        stump = _short_blade(0.0, 2.0)
        result = _fuse_many_shapes([far_hub, stump, blades[1], blades[2], blades[3]])
        assert far_hub is not seed_hub
        assert ev._hub_overlap_key(far_hub) != rec_key
        growth = ev._cached_solid_volume(result) - ev._cached_solid_volume(far_hub)
        smaller = [ev._cached_solid_volume(b) for b in blades]
        assert ev._fuse_growth_covers(
            growth, smaller, 1e-3, hub=far_hub) is False
        live = [far_hub, *blades]
        with pytest.raises(FeatureBuildError) as caught:
            ev._validate_boolean_volumes('fuse', result, live)
        assert 'silently dropped an operand' in str(caught.value)

    @pytest.mark.parametrize('offset_mm, lost_len_mm', [
        (3.0, 2.0),
        (3.0, 10.0),
        (6.0, 2.0),
        (6.0, 10.0),
    ])
    def test_offset_hub_tip_loss_is_refused(self, offset_mm, lost_len_mm):
        """KR-A B5: offset hub 3/6 mm must not hide 8 % or 40 % tip loss."""
        from kenforma.export.step import FeatureBuildError

        blades, trsfs = _four_rooted_blades()
        hub = _translate(_ngon_prism(20.0, 8.0), offset_mm, 0.0)
        ev = _evaluator()
        ev._fuse(hub, blades[0])
        stump = _short_blade(0.0, lost_len_mm)
        result = _fuse_many_shapes(
            [hub, stump, blades[1], blades[2], blades[3]])
        with pytest.raises(FeatureBuildError) as caught:
            ev._validate_boolean_result(
                'fuse', result, hub, *blades, placements=trsfs)
        assert 'silently dropped an operand' in str(caught.value)

    @pytest.mark.parametrize('dx, dy, dz', [
        (14.0, 3.0, 0.7),
        (16.0, 3.5, 1.3),
    ])
    def test_skin_patch_drop_is_refused(self, dx, dy, dz):
        """KR-A B6: a face skin patch that touches no vertex must refuse.

        14×3×0.7 ≈ 29 mm³ (5.8 % of 500) and 16×3.5×1.3 ≈ 73 mm³
        (14.6 %). Vertices, COM and AABB still pass; face-inset
        samples or Common must not.
        """
        from OCC.Core.BRepAlgoAPI import BRepAlgoAPI_Cut
        from kenforma.export.step import FeatureBuildError

        hub, blade, trsf = _rooted_blade()
        ev = _evaluator()
        fused = ev._fuse(hub, blade)
        patch = _box(20.0, -dy / 2.0, 5.0 - dz, dx, dy, dz + 0.2)
        cut = BRepAlgoAPI_Cut(fused, patch)
        cut.Build()
        damaged = cut.Shape()
        lost = ev._cached_solid_volume(fused) - ev._cached_solid_volume(damaged)
        assert lost > 0.05 * ev._cached_solid_volume(blade)
        fused_keys = ev._result_vertex_keys(fused)
        blade_on_fused = [
            point for point in ev._raw_vertices(blade)
            if ev._vertex_key_mm(point) in fused_keys
        ]
        assert blade_on_fused, 'rooted blade still contributes vertices'
        damaged_keys = ev._result_vertex_keys(damaged)
        lost_vertex = [
            point for point in blade_on_fused
            if ev._vertex_key_mm(point) not in damaged_keys
        ]
        assert not lost_vertex, 'patch must miss every vertex the fuse kept'
        assert ev._inclusion_common_heavy(damaged, blade)
        cheap = ev._operand_inside_result(damaged, blade, base=hub)
        assert cheap is not True, cheap
        with pytest.raises(FeatureBuildError) as caught:
            ev._validate_boolean_result(
                'fuse', damaged, hub, blade, placements=[trsf])
        assert 'silently dropped an operand' in str(caught.value)

    def test_cached_com_matches_rotated_and_mirrored_copies(self):
        """``_cached_com`` matches ``_volume_com`` within 1e-6 mm."""
        import math

        from OCC.Core.gp import gp_Ax1, gp_Ax2, gp_Dir, gp_Pnt, gp_Trsf
        from kenforma.export.step import _FuseCallCache

        ev = _evaluator()
        seed = _box(15.0, -2.0, 0.0, 25.0, 4.0, 5.0)
        copies = [seed]
        trsfs = [gp_Trsf()]
        for i in range(1, 12):
            tr = gp_Trsf()
            tr.SetRotation(
                gp_Ax1(gp_Pnt(0.0, 0.0, 0.0), gp_Dir(0.0, 0.0, 1.0)),
                i * math.tau / 12.0)
            copies.append(_rotate_z(seed, i * 30.0)[0])
            trsfs.append(tr)
        ev._fuse_call_cache = _FuseCallCache(tools=copies, placements=trsfs)
        try:
            for shape in copies:
                cached = ev._cached_com(shape)
                _vol, fresh = ev._volume_com(shape)
                assert cached is not None and fresh is not None
                assert max(abs(a - b) for a, b in zip(cached, fresh)) < 1e-6
        finally:
            ev._fuse_call_cache.clear()
            ev._fuse_call_cache = None

        mirror = gp_Trsf()
        mirror.SetMirror(gp_Ax2(gp_Pnt(0.0, 0.0, 0.0), gp_Dir(1.0, 0.0, 0.0)))
        from OCC.Core.BRepBuilderAPI import BRepBuilderAPI_Transform
        mirrored = BRepBuilderAPI_Transform(seed, mirror, True).Shape()
        ev._fuse_call_cache = _FuseCallCache(
            tools=[seed, mirrored], placements=[gp_Trsf(), mirror])
        try:
            for shape in (seed, mirrored):
                cached = ev._cached_com(shape)
                _vol, fresh = ev._volume_com(shape)
                assert cached is not None and fresh is not None
                assert max(abs(a - b) for a, b in zip(cached, fresh)) < 1e-6
        finally:
            ev._fuse_call_cache.clear()
            ev._fuse_call_cache = None

    def test_concave_groove_dropped_operand_is_refused(self):
        """10³ box with a groove; operand crosses the pocket.

        Result is the box minus x 6–7, y 0–10, z 5–10. Operand
        ``_box(1, 4, 6, 8, 2, 2)`` (32 mm³) has ~4 mm³ in the
        groove. Sparse samples, vertices and the AABB all sit
        inside; dense AABB-axis samples through the COM hit the
        pocket (#3430 / #2995) so cheap is False and Common
        retains 28 + 1.6 < 32 and refuses.
        """
        from OCC.Core.BRepAlgoAPI import BRepAlgoAPI_Cut
        from kenforma.export.step import FeatureBuildError

        large = _box(0.0, 0.0, 0.0, 10.0, 10.0, 10.0)
        groove = _box(6.0, 0.0, 5.0, 1.0, 10.0, 5.0)
        cut = BRepAlgoAPI_Cut(large, groove)
        cut.Build()
        result = cut.Shape()
        small = _box(1.0, 4.0, 6.0, 8.0, 2.0, 2.0)
        ev = _evaluator()
        samples = ev._interior_sample_points(small)
        assert samples
        assert all(state == 'in' for state in ev._classify_points(
            result, samples))
        dense = ev._dense_interior_sample_points(small)
        assert dense
        assert any(state == 'out' for state in ev._classify_points(
            result, dense))
        with pytest.raises(FeatureBuildError) as caught:
            ev._validate_boolean_result('fuse', result, result, small)
        assert 'silently dropped an operand' in str(caught.value)

    def test_intact_rooted_blades_still_accept(self):
        """Volume conservation must not fall back on a valid 4-copy fuse."""
        hub, clones, intact = _hub_and_blades()
        _evaluator()._validate_boolean_result(
            'fuse', intact, hub, *clones)

    def test_through_slot_copy_drop_is_refused(self):
        """#3430: 16 % through-slot at r=28–32 on a 500 mm³ blade.

        Hub cylinder r=20 plus four rooted blades r=15–40. Cutting
        x 28–32 through blade 0 drops 80 mm³ (16 %). Sparse
        samples / vertices / AABB can still sit inside (cheap True);
        volume mismatch falls back to Common, which refuses.
        """
        from kenforma.export.step import FeatureBuildError

        hub, clones, intact, slotted = _hub_blades_through_slot()
        ev = _evaluator()
        blade = clones[0]
        blade_vol = _volume(blade)
        drop = _volume(intact) - _volume(slotted)
        assert blade_vol == pytest.approx(500.0, abs=1e-3)
        assert drop == pytest.approx(80.0, abs=1e-3)
        assert drop / blade_vol == pytest.approx(0.16, abs=1e-3)

        samples = ev._interior_sample_points(blade)
        assert samples
        assert all(state == 'in' for state in ev._classify_points(
            slotted, samples))
        vertex_states = ev._classify_points(
            slotted, ev._raw_vertices(blade))
        assert vertex_states
        assert all(state in ('in', 'on') for state in vertex_states)
        assert ev._bbox_inside(
            ev._bbox_corners_mm(blade), ev._bbox_corners_mm(slotted))

        with pytest.raises(FeatureBuildError) as caught:
            ev._validate_boolean_result('fuse', slotted, hub, *clones)
        assert 'silently dropped an operand' in str(caught.value)

    def test_off_axis_rebate_copy_drop_is_refused(self):
        """KR-A B1: 18.4 % rebate off the three COM axis lines.

        Rebate x 27.6–37.3, y 0.1–2, full z on blade 0. Cheap
        inclusion stays True; volume mismatch falls back to Common,
        which refuses.
        """
        from kenforma.export.step import FeatureBuildError

        hub, clones, intact = _hub_and_blades()
        damaged = _cut_from_solid(
            intact, (27.6, 0.1, -0.1), 9.7, 1.9, 5.2)
        ev = _evaluator()
        drop = _volume(intact) - _volume(damaged)
        assert drop / 500.0 == pytest.approx(0.184, abs=0.01)
        assert ev._operand_inside_result(damaged, clones[0]) is True
        with pytest.raises(FeatureBuildError) as caught:
            ev._validate_boolean_result('fuse', damaged, hub, *clones)
        assert 'silently dropped an operand' in str(caught.value)

    def test_skeleton_rebate_copy_drop_is_refused(self):
        """KR-A B1: 64.6 % skeleton, four rebates off the COM lines."""
        from kenforma.export.step import FeatureBuildError

        hub, clones, intact = _hub_and_blades()
        damaged = intact
        for origin in (
                (27.6, 0.1, -0.1),
                (15.2, 0.1, -0.1),
                (27.6, -2.0, -0.1),
                (15.2, -2.0, -0.1),
        ):
            damaged = _cut_from_solid(damaged, origin, 8.5, 1.9, 5.2)
        ev = _evaluator()
        drop = _volume(intact) - _volume(damaged)
        assert drop / 500.0 == pytest.approx(0.646, abs=0.05)
        with pytest.raises(FeatureBuildError) as caught:
            ev._validate_boolean_result('fuse', damaged, hub, *clones)
        assert 'silently dropped an operand' in str(caught.value)

    def test_narrow_off_line_slot_copy_drop_is_refused(self):
        """KR-A B1: 1.5 mm (6 %) slot between dense samples at 28.33 and 30."""
        from kenforma.export.step import FeatureBuildError

        hub, clones, intact = _hub_and_blades()
        damaged = _cut_from_solid(
            intact, (28.4, -2.2, -0.1), 1.5, 4.4, 5.2)
        ev = _evaluator()
        drop = _volume(intact) - _volume(damaged)
        assert drop / 500.0 == pytest.approx(0.06, abs=0.005)
        assert ev._operand_inside_result(damaged, clones[0]) is True
        with pytest.raises(FeatureBuildError) as caught:
            ev._validate_boolean_result('fuse', damaged, hub, *clones)
        assert 'silently dropped an operand' in str(caught.value)

    def test_through_slot_without_volume_identity_is_the_main_hole(
            self, monkeypatch):
        """Kill: claiming volume is conserved restores main's accept.

        Pins a known-bad accept on purpose. The 18.4 % rebate misses
        the sample lines, so cheap True skips Common once the
        volume gate is forced True.
        """
        from kenforma.export.step import FeatureEvaluator

        monkeypatch.setattr(
            FeatureEvaluator, '_pattern_copy_volume_conserved',
            lambda *a, **k: True)
        hub, clones, intact = _hub_and_blades()
        damaged = _cut_from_solid(
            intact, (27.6, 0.1, -0.1), 9.7, 1.9, 5.2)
        ev = _evaluator()
        assert ev._operand_inside_result(damaged, clones[0]) is True
        ev._validate_boolean_result('fuse', damaged, hub, *clones)

    def test_volume_mismatch_skips_cheap_samples(self, monkeypatch):
        """Lead 2 B2: a mismatch must not classify 42 dense points."""
        from kenforma.export.step import FeatureBuildError, FeatureEvaluator

        cheap = {'n': 0}
        real = FeatureEvaluator._operand_inside_result

        def spy(self, *args, **kwargs):
            cheap['n'] += 1
            return real(self, *args, **kwargs)

        hub, clones, intact = _hub_and_blades()
        damaged = _cut_from_solid(
            intact, (27.6, 0.1, -0.1), 9.7, 1.9, 5.2)
        monkeypatch.setattr(
            FeatureEvaluator, '_operand_inside_result', spy)
        with pytest.raises(FeatureBuildError):
            _evaluator()._validate_boolean_result(
                'fuse', damaged, hub, *clones)
        assert cheap['n'] == 0

    @pytest.mark.parametrize('kind', (
        'L', 'U', 'C', 'groove', 'hollow', 'fork', 'torus',
        'plate_thin_z', 'plate_thin_y',
    ))
    def test_concave_and_thin_copies_stay_on_the_cheap_skip(
            self, kind, monkeypatch):
        """KR-A / Lead 2: valid concave and 0.01 mm plates skip Common."""
        from kenforma.export.step import FeatureEvaluator

        commons = {'n': 0}
        cheap = {'n': 0}
        real_common = FeatureEvaluator._inclusion_retained_volume
        real_cheap = FeatureEvaluator._operand_inside_result

        def spy_common(self, *args, **kwargs):
            commons['n'] += 1
            return real_common(self, *args, **kwargs)

        def spy_cheap(self, *args, **kwargs):
            cheap['n'] += 1
            return real_cheap(self, *args, **kwargs)

        hub, clones, intact = _four_copies_on_hub(_concave_seed(kind))
        monkeypatch.setattr(
            FeatureEvaluator, '_inclusion_retained_volume', spy_common)
        monkeypatch.setattr(
            FeatureEvaluator, '_operand_inside_result', spy_cheap)
        _evaluator()._validate_boolean_result(
            'fuse', intact, hub, *clones)
        assert commons['n'] == 0
        assert cheap['n'] == 0

    def test_four_copy_returns_base_is_refused(self):
        """N2: 4-copy fixture, result is only the hub."""
        from kenforma.export.step import FeatureBuildError

        hub, clones, _intact = _hub_and_blades()
        with pytest.raises(FeatureBuildError) as caught:
            _evaluator()._validate_boolean_result(
                'fuse', hub, hub, *clones)
        assert 'silently dropped an operand' in str(caught.value)

    def test_whole_copy_drop_on_disjoint_blades_is_refused(self):
        """N2: omitting one 4-copy blade refuses (shortfall ≫ gate)."""
        from kenforma.export.step import FeatureBuildError

        hub, clones, _intact = _hub_and_blades()
        ev = _evaluator()
        missing = hub
        for clone in clones[1:]:
            missing = ev._fuse(missing, clone)
        with pytest.raises(FeatureBuildError) as caught:
            ev._validate_boolean_result('fuse', missing, hub, *clones)
        assert 'silently dropped an operand' in str(caught.value)

    def test_overlapping_sibling_whole_copy_drop_is_refused(self):
        """Lead 2 A1: overlapping copies, a fully dropped copy refuses.

        Wide-chord 90° pads share volume. The group Fuse of the
        four pads is larger than the three that remain, so the
        volume gate is a mismatch (``False``) and Common refuses.
        """
        from kenforma.export._boolean_confirm import _aabbs_overlap
        from kenforma.export.step import FeatureBuildError

        hub, clones, _intact = _wide_chord_blades()
        ev = _evaluator()
        boxes = [ev._bbox_corners_mm(op) for op in clones]
        assert any(
            _aabbs_overlap(boxes[i], boxes[j])
            for i in range(len(boxes))
            for j in range(i + 1, len(boxes))
        )
        missing = hub
        for clone in clones[1:]:
            missing = ev._fuse(missing, clone)
        vols = [ev._cached_solid_volume(s) for s in (hub, *clones)]
        v_result = ev._cached_solid_volume(missing)
        tol = ev._boolean_volume_tol(v_result, *vols)
        assert ev._pattern_copy_volume_conserved(
            missing, [hub, *clones], vols, 0, v_result, tol) is False
        with pytest.raises(FeatureBuildError) as caught:
            ev._validate_boolean_result('fuse', missing, hub, *clones)
        assert 'silently dropped an operand' in str(caught.value)

    def test_overlapping_sibling_through_slot_is_refused(self):
        """Lead 2 A1: on-axis 16% slot in an overlapping pattern refuses.

        Cheap without dense still classifies IN (Round 1's hole).
        The group volume gate is a mismatch, so Common refuses.
        """
        from kenforma.export._boolean_confirm import _aabbs_overlap
        from kenforma.export.step import FeatureBuildError

        hub, clones, intact = _wide_chord_blades()
        slotted = _cut_from_solid(
            intact, (28.0, -20.2, -0.1), 4.0, 40.4, 5.2)
        ev = _evaluator()
        blade = clones[0]
        drop = _volume(intact) - _volume(slotted)
        assert drop / _volume(blade) == pytest.approx(0.16, abs=0.02)
        assert ev._operand_inside_result(slotted, blade, dense=False) is True
        boxes = [ev._bbox_corners_mm(op) for op in clones]
        assert any(
            _aabbs_overlap(boxes[i], boxes[j])
            for i in range(len(boxes))
            for j in range(i + 1, len(boxes))
        )
        with pytest.raises(FeatureBuildError) as caught:
            ev._validate_boolean_result('fuse', slotted, hub, *clones)
        assert 'silently dropped an operand' in str(caught.value)

    def test_overlapping_through_slot_is_refused_when_union_probe_fails(
            self, monkeypatch):
        """QA2 A1: dense fallback on 2+ overlapping copies still refuses.

        Group Fuse returns None, so conserved is None and
        ``use_dense`` must stay True. Cheap without dense is IN on
        this 16 % slot (Round 1's hole); dense OUT then Common
        refuses. Mutant ``use_dense = conserved is None and
        len(smaller_vols) < 2`` accepts.
        """
        from kenforma.export._boolean_confirm import _aabbs_overlap
        from kenforma.export.step import FeatureBuildError, FeatureEvaluator

        hub, clones, intact = _wide_chord_blades()
        slotted = _cut_from_solid(
            intact, (28.0, -20.2, -0.1), 4.0, 40.4, 5.2)
        ev = _evaluator()
        blade = clones[0]
        drop = _volume(intact) - _volume(slotted)
        assert drop / _volume(blade) == pytest.approx(0.16, abs=0.02)
        assert ev._operand_inside_result(slotted, blade, dense=False) is True
        assert ev._operand_inside_result(slotted, blade, dense=True) is False
        boxes = [ev._bbox_corners_mm(op) for op in clones]
        assert any(
            _aabbs_overlap(boxes[i], boxes[j])
            for i in range(len(boxes))
            for j in range(i + 1, len(boxes))
        )
        monkeypatch.setattr(
            FeatureEvaluator, '_fuse_copy_group', lambda *a, **k: None)
        with pytest.raises(FeatureBuildError) as caught:
            _evaluator()._validate_boolean_result(
                'fuse', slotted, hub, *clones)
        assert 'silently dropped an operand' in str(caught.value)

    def test_overlapping_offline_slot_is_refused(self):
        """Lead 2 A1: 1.5 mm (6 %) off-line slot, overlapping copies.

        Same gap as the disjoint 1.5 mm pin, on wide-chord pads.
        The group volume gate sees the shortfall; Common refuses.
        """
        from kenforma.export._boolean_confirm import _aabbs_overlap
        from kenforma.export.step import FeatureBuildError

        hub, clones, intact = _wide_chord_blades()
        slotted = _cut_from_solid(
            intact, (28.4, -20.2, -0.1), 1.5, 40.4, 5.2)
        ev = _evaluator()
        blade = clones[0]
        drop = _volume(intact) - _volume(slotted)
        assert drop / _volume(blade) == pytest.approx(0.06, abs=0.01)
        assert ev._operand_inside_result(slotted, blade, dense=True) is True
        boxes = [ev._bbox_corners_mm(op) for op in clones]
        assert any(
            _aabbs_overlap(boxes[i], boxes[j])
            for i in range(len(boxes))
            for j in range(i + 1, len(boxes))
        )
        with pytest.raises(FeatureBuildError) as caught:
            ev._validate_boolean_result('fuse', slotted, hub, *clones)
        assert 'silently dropped an operand' in str(caught.value)

    def test_overlapping_offline_slot_is_refused_when_union_probe_fails(
            self, monkeypatch):
        """#3463: group probe None → Common; 1.5 mm off-line slot refuses.

        Wide-chord pads overlap. Cheap and dense are both IN (the
        #3457 xfail). The failed-probe guard is a mismatch, so
        Common refuses. Mutant that restores ``None`` (dense
        fallback) accepts: cheap is True, validate does not raise.
        """
        from kenforma.export._boolean_confirm import _aabbs_overlap
        from kenforma.export.step import FeatureBuildError, FeatureEvaluator

        hub, clones, intact = _wide_chord_blades()
        slotted = _cut_from_solid(
            intact, (28.4, -20.2, -0.1), 1.5, 40.4, 5.2)
        ev = _evaluator()
        blade = clones[0]
        drop = _volume(intact) - _volume(slotted)
        assert drop / _volume(blade) == pytest.approx(0.06, abs=0.01)
        assert ev._operand_inside_result(slotted, blade, dense=False) is True
        assert ev._operand_inside_result(slotted, blade, dense=True) is True
        boxes = [ev._bbox_corners_mm(op) for op in clones]
        assert any(
            _aabbs_overlap(boxes[i], boxes[j])
            for i in range(len(boxes))
            for j in range(i + 1, len(boxes))
        )
        monkeypatch.setattr(
            FeatureEvaluator, '_fuse_copy_group', lambda *a, **k: None)
        ev = _evaluator()
        vols = [ev._cached_solid_volume(s) for s in (hub, *clones)]
        v_result = ev._cached_solid_volume(slotted)
        tol = ev._boolean_volume_tol(v_result, *vols)
        assert ev._pattern_copy_volume_conserved(
            slotted, [hub, *clones], vols, 0, v_result, tol) is False
        with pytest.raises(FeatureBuildError) as caught:
            ev._validate_boolean_result('fuse', slotted, hub, *clones)
        assert 'silently dropped an operand' in str(caught.value)

    def test_overlapping_offline_slot_without_probe_guard_is_the_main_hole(
            self, monkeypatch):
        """Mutant: failed group probe as None accepts the 1.5 mm slot.

        Pins that the new guard is what closes #3463. Forcing
        conserved to None (main / #3457 fallback) keeps dense,
        which is IN, and validate accepts.
        """
        from kenforma.export.step import FeatureEvaluator

        monkeypatch.setattr(
            FeatureEvaluator, '_pattern_copy_volume_conserved',
            lambda *a, **k: None)
        hub, clones, intact = _wide_chord_blades()
        slotted = _cut_from_solid(
            intact, (28.4, -20.2, -0.1), 1.5, 40.4, 5.2)
        ev = _evaluator()
        assert ev._operand_inside_result(
            slotted, clones[0], dense=True) is True
        ev._validate_boolean_result('fuse', slotted, hub, *clones)

    def test_overlapping_skeleton_is_refused_when_union_probe_fails(
            self, monkeypatch):
        """#3463 / KR-A S1: 64.6 %-class loss, overlapping, probe None."""
        from kenforma.export._boolean_confirm import _aabbs_overlap
        from kenforma.export.step import FeatureBuildError, FeatureEvaluator

        hub, clones, intact = _wide_chord_blades()
        damaged = intact
        for origin in (
                (20.0, -18.0, -0.1),
                (20.0, 2.0, -0.1),
                (28.0, -18.0, -0.1),
                (28.0, 2.0, -0.1),
        ):
            damaged = _cut_from_solid(damaged, origin, 10.0, 16.0, 5.2)
        ev = _evaluator()
        blade = clones[0]
        drop = _volume(intact) - _volume(damaged)
        assert drop / _volume(blade) >= 0.18
        boxes = [ev._bbox_corners_mm(op) for op in clones]
        assert any(
            _aabbs_overlap(boxes[i], boxes[j])
            for i in range(len(boxes))
            for j in range(i + 1, len(boxes))
        )
        monkeypatch.setattr(
            FeatureEvaluator, '_fuse_copy_group', lambda *a, **k: None)
        ev = _evaluator()
        vols = [ev._cached_solid_volume(s) for s in (hub, *clones)]
        v_result = ev._cached_solid_volume(damaged)
        tol = ev._boolean_volume_tol(v_result, *vols)
        assert ev._pattern_copy_volume_conserved(
            damaged, [hub, *clones], vols, 0, v_result, tol) is False
        with pytest.raises(FeatureBuildError) as caught:
            ev._validate_boolean_result('fuse', damaged, hub, *clones)
        assert 'silently dropped an operand' in str(caught.value)

    def test_overlapping_intact_copies_still_accept(self):
        """Valid overlapping 4-pad fuse is conserved (group Fuse)."""
        hub, clones, intact = _wide_chord_blades()
        ev = _evaluator()
        vols = [ev._cached_solid_volume(s) for s in (hub, *clones)]
        v_result = ev._cached_solid_volume(intact)
        tol = ev._boolean_volume_tol(v_result, *vols)
        assert ev._pattern_copy_volume_conserved(
            intact, [hub, *clones], vols, 0, v_result, tol) is True
        ev._validate_boolean_result('fuse', intact, hub, *clones)

    def test_touching_row_through_slot_is_refused(self):
        """Lead 2 (a): touching faces are not volumetric sibling overlap.

        Four 10 mm cubes share faces on a plate. A 16 % through-slot
        on the first cube must refuse; a 0.5 mm gap already did.
        """
        from kenforma.export._boolean_confirm import _aabbs_overlap
        from kenforma.export.step import FeatureBuildError

        plate, clones, intact = _touching_row_on_plate()
        ev = _evaluator()
        boxes = [ev._bbox_corners_mm(op) for op in clones]
        assert _aabbs_overlap(boxes[0], boxes[1])
        assert ev._common_volume(clones[0], clones[1]) <= 1e-3
        slotted = _cut_from_solid(
            intact, (3.2, 2.9, 1.9), 1.6, 10.2, 10.2)
        drop = _volume(intact) - _volume(slotted)
        assert drop / 1000.0 == pytest.approx(0.16, abs=0.02)
        with pytest.raises(FeatureBuildError) as caught:
            ev._validate_boolean_result('fuse', slotted, plate, *clones)
        assert 'silently dropped an operand' in str(caught.value)

    def test_two_tool_cap_reuse_drop_is_refused(self):
        """Lead 2 (b): 30 % loss on a second tool must not match A's cap."""
        from kenforma.export.step import FeatureBuildError

        plate, tool_a, tool_b, intact = _two_different_tools_on_plate()
        damaged = _cut_from_solid(
            intact, (25.0, 0.0, 8.0), 3.0, 10.0, 10.0)
        ev = _evaluator()
        drop = _volume(intact) - _volume(damaged)
        assert drop / 1000.0 == pytest.approx(0.30, abs=0.02)
        cap_a = ev._common_volume(tool_a, plate)
        cap_b = ev._common_volume(tool_b, plate)
        assert cap_a - cap_b == pytest.approx(drop, abs=1.0)
        with pytest.raises(FeatureBuildError) as caught:
            ev._validate_boolean_result(
                'fuse', damaged, plate, tool_a, tool_b)
        assert 'silently dropped an operand' in str(caught.value)

    def test_one_operand_quadrant_rebate_is_refused(self):
        """Lead 2 (c): two-body fuse, 18.4 % rebate, volume gate."""
        from kenforma.export.step import FeatureBuildError

        hub, blade, intact = _hub_and_one_blade()
        damaged = _cut_from_solid(
            intact, (27.6, 0.1, -0.1), 9.7, 1.9, 5.2)
        ev = _evaluator()
        drop = _volume(intact) - _volume(damaged)
        assert drop / 500.0 == pytest.approx(0.184, abs=0.01)
        with pytest.raises(FeatureBuildError) as caught:
            ev._validate_boolean_result('fuse', damaged, hub, blade)
        assert 'silently dropped an operand' in str(caught.value)

    def test_one_operand_skeleton_rebate_is_refused(self):
        """Lead 2 (c): two-body fuse, 64.6 % skeleton, volume gate."""
        from kenforma.export.step import FeatureBuildError

        hub, blade, intact = _hub_and_one_blade()
        damaged = intact
        for origin in (
                (27.6, 0.1, -0.1),
                (15.2, 0.1, -0.1),
                (27.6, -2.0, -0.1),
                (15.2, -2.0, -0.1),
        ):
            damaged = _cut_from_solid(damaged, origin, 8.5, 1.9, 5.2)
        ev = _evaluator()
        drop = _volume(intact) - _volume(damaged)
        assert drop / 500.0 == pytest.approx(0.646, abs=0.05)
        with pytest.raises(FeatureBuildError) as caught:
            ev._validate_boolean_result('fuse', damaged, hub, blade)
        assert 'silently dropped an operand' in str(caught.value)

    def test_one_operand_narrow_slot_is_refused(self):
        """Lead 2 (c): two-body fuse, 1.5 mm (6 %) slot, volume gate."""
        from kenforma.export.step import FeatureBuildError

        hub, blade, intact = _hub_and_one_blade()
        damaged = _cut_from_solid(
            intact, (28.4, -2.2, -0.1), 1.5, 4.4, 5.2)
        ev = _evaluator()
        drop = _volume(intact) - _volume(damaged)
        assert drop / 500.0 == pytest.approx(0.06, abs=0.005)
        with pytest.raises(FeatureBuildError) as caught:
            ev._validate_boolean_result('fuse', damaged, hub, blade)
        assert 'silently dropped an operand' in str(caught.value)

    def _damage_for_cap_pin(self, intact, kind):
        """KR-A B1 off-line kinds whose cheap+dense path is IN."""
        if kind == 'slot_1_5':
            return _cut_from_solid(
                intact, (28.4, -2.2, -0.1), 1.5, 4.4, 5.2), 0.06
        if kind == 'quadrant':
            return _cut_from_solid(
                intact, (27.6, 0.1, -0.1), 9.7, 1.9, 5.2), 0.184
        raise ValueError(kind)

    @pytest.mark.parametrize('n_copies,kind', (
        (4, 'slot_1_5'),
        (4, 'quadrant'),
        (1, 'slot_1_5'),
        (1, 'quadrant'),
    ))
    def test_failed_cap_common_refuses_offline_drops(
            self, n_copies, kind, monkeypatch):
        """KR-A B1: copy∩base Common None → Common; off-line drops refuse.

        AABB-disjoint blades take the per-copy cap. Forcing that
        Common to fail used to keep dense samples and accept the
        1.5 mm slot (6 %) and the 18.4 % quadrant. Mutant
        ``return None`` on cap failure accepts those again.
        """
        from kenforma.export.step import FeatureBuildError, FeatureEvaluator

        if n_copies == 1:
            hub, blade, intact = _hub_and_one_blade()
            live = [hub, blade]
        else:
            hub, clones, intact = _hub_and_blades()
            live = [hub, *clones]
        damaged, ratio = self._damage_for_cap_pin(intact, kind)
        ev = _evaluator()
        drop = _volume(intact) - _volume(damaged)
        assert drop / 500.0 == pytest.approx(ratio, abs=0.03)
        blade0 = live[1]
        assert ev._operand_inside_result(
            damaged, blade0, dense=True) is True
        monkeypatch.setattr(
            FeatureEvaluator, '_common_volume', lambda *a, **k: None)
        ev = _evaluator()
        vols = [ev._cached_solid_volume(s) for s in live]
        v_result = ev._cached_solid_volume(damaged)
        tol = ev._boolean_volume_tol(v_result, *vols)
        assert ev._pattern_copy_volume_conserved(
            damaged, live, vols, 0, v_result, tol) is False
        with pytest.raises(FeatureBuildError) as caught:
            ev._validate_boolean_result('fuse', damaged, *live)
        assert 'silently dropped an operand' in str(caught.value)

    def test_failed_cap_common_without_guard_is_the_main_hole(
            self, monkeypatch):
        """Mutant: failed cap Common as None accepts the 1.5 mm slot."""
        from kenforma.export.step import FeatureEvaluator

        hub, clones, intact = _hub_and_blades()
        damaged = _cut_from_solid(
            intact, (28.4, -2.2, -0.1), 1.5, 4.4, 5.2)
        monkeypatch.setattr(
            FeatureEvaluator, '_common_volume', lambda *a, **k: None)
        monkeypatch.setattr(
            FeatureEvaluator, '_added_volume_shortfall',
            lambda *a, **k: None)
        ev = _evaluator()
        assert ev._operand_inside_result(
            damaged, clones[0], dense=True) is True
        ev._validate_boolean_result('fuse', damaged, hub, *clones)


class TestPatternFuseMatchesSequential:
    """The product pattern path matches a sequential ``_fuse`` fold."""

    def test_pattern_fuse_matches_sequential_volume(self, monkeypatch):
        from kenforma.export.step import FeatureEvaluator

        part = _ring_of_pads(count=4)
        product = _volume(FeatureEvaluator(part).evaluate()[1][0])

        def sequential(self, base, tools):
            result = base
            for tool in tools:
                result = FeatureEvaluator._fuse(self, result, tool)
            return result

        monkeypatch.setattr(FeatureEvaluator, '_fuse_many', sequential)
        sequential_volume = _volume(FeatureEvaluator(part).evaluate()[1][0])
        assert product == pytest.approx(sequential_volume, abs=1e-3)

    def test_disjoint_clone_hub_union_does_not_common_the_ring(
            self, monkeypatch):
        """Clone-first hub union must not Common the whole ring.

        hardware-full 38339717589 hung in
        ``_fuse(hub, ring)`` → ``_raw_common(wheel, 11 blades)``.
        Inclusion is per clone after a volume-only hub union.
        """
        from kenforma.export._boolean_confirm import _confirm_face_count
        from kenforma.export.step import FeatureEvaluator

        products = []
        real = FeatureEvaluator._raw_common

        def spy(a, b):
            products.append(
                _confirm_face_count(a) * _confirm_face_count(b))
            return real(a, b)

        monkeypatch.setattr(FeatureEvaluator, '_raw_common', staticmethod(spy))
        FeatureEvaluator(_ring_of_pads(count=4)).evaluate()
        assert all(p <= 200 for p in products), products

    def test_overlapping_blade_like_fuse_matches_sequential_volume(
            self, monkeypatch):
        """Thin overlapping tools on a hub: product vs old sequential.

        The pads overlap each other and the hub. The sequential
        fold is pairwise ``_fuse`` with no ``SetRunParallel``.
        """
        from kenforma.export.step import FeatureEvaluator
        from OCC.Core.TopAbs import TopAbs_FACE
        from OCC.Core.TopExp import TopExp_Explorer
        from OCC.Core.TopTools import TopTools_IndexedMapOfShape

        def _faces(solid):
            found, walk = TopTools_IndexedMapOfShape(), TopExp_Explorer(
                solid, TopAbs_FACE)
            while walk.More():
                found.Add(walk.Current())
                walk.Next()
            return found.Size()

        part = _overlapping_blades_on_hub()
        product_solid = FeatureEvaluator(part).evaluate()[1][0]
        product = _volume(product_solid)

        def sequential(self, base, tools):
            result = base
            for tool in tools:
                result = FeatureEvaluator._fuse(self, result, tool)
            return result

        monkeypatch.setattr(FeatureEvaluator, '_fuse_many', sequential)
        sequential_solid = FeatureEvaluator(part).evaluate()[1][0]
        sequential_volume = _volume(sequential_solid)
        assert product == pytest.approx(sequential_volume, abs=1e-3)
        assert _faces(product_solid) == _faces(sequential_solid)

    def test_fuse_first_copy_only_is_refused(self, monkeypatch):
        """4-pad ring: fuse only the first patterned copy, then refuse.

        Hub 2000 mm³ + seed pad 100 + three copies is 2400 mm³. Fusing
        only the first copy would leave 2200 mm³. Product ``_fuse_many``
        must refuse.
        """
        from kenforma.export.step import FeatureBuildError, FeatureEvaluator

        _force_pairwise_pattern(monkeypatch)
        seen = {'n': 0}
        real = FeatureEvaluator._fuse_parallel

        def first_copy_only(self, base, new):
            seen['n'] += 1
            if seen['n'] > 1:
                return base
            return real(self, base, new)

        monkeypatch.setattr(FeatureEvaluator, '_fuse_parallel', first_copy_only)
        with pytest.raises(FeatureBuildError) as caught:
            FeatureEvaluator(_ring_of_pads(4)).evaluate()
        assert 'silently dropped an operand' in str(caught.value)

    def test_fuse_parallel_second_call_drops_copy_1_is_refused(
            self, monkeypatch):
        """Second pairwise fuse drops the last ring tool; post-fold refuses.

        The 4-pad ring is AABB-disjoint, so copies fuse among
        themselves first (two ``_fuse_parallel`` calls), then one
        hub union. Skipping the last ring tool leaves a 100 mm³
        copy out of the fold. Pairwise volume still passes
        (equal copy volumes); the post-fold inclusion check
        refuses the drop.
        """
        from kenforma.export.step import FeatureBuildError, FeatureEvaluator

        _force_pairwise_pattern(monkeypatch)
        real = FeatureEvaluator._fuse_parallel
        seen = {'n': 0}

        def second_drops_last_ring_tool(self, base, new):
            seen['n'] += 1
            if seen['n'] == 2:
                return base
            return real(self, base, new)

        monkeypatch.setattr(
            FeatureEvaluator, '_fuse_parallel', second_drops_last_ring_tool)
        with pytest.raises(FeatureBuildError) as caught:
            FeatureEvaluator(_ring_of_pads(4)).evaluate()
        assert 'silently dropped an operand' in str(caught.value)
        assert seen['n'] == 2

    @pytest.mark.parametrize(
        'skip_1based',
        (2, -2),
        ids=('copy_2', 'second_to_last'),
    )
    def test_six_pad_ring_drops_copy_2_and_second_to_last_is_refused(
            self, monkeypatch, skip_1based):
        """6-pad ring: drop copy 2, and drop the second-to-last copy.

        Hub 2000 mm³ + seed pad 100 + five copies is 2600 mm³. The
        4-pad first-copy-only pin cannot see QA's Y3 (no inverse in
        the copy-to-copy transform) or Y4 (unmoved seed samples):
        those land on another pad that is still present. ``copy_2``
        is the case that kills Y3 and Y4. ``second_to_last`` does
        not: it still guards a later-copy drop that the first-copy
        pin would miss, but the mutants keep refusing that skip.
        """
        from kenforma.export.step import FeatureBuildError, FeatureEvaluator

        _force_pairwise_pattern(monkeypatch)
        n_clones = 5
        n_ring = n_clones - 1
        skip = skip_1based if skip_1based > 0 else n_ring + skip_1based + 1
        seen = {'n': 0}
        real = FeatureEvaluator._fuse_parallel

        def skip_named_copy(self, base, new):
            seen['n'] += 1
            if seen['n'] == skip:
                return base
            return real(self, base, new)

        monkeypatch.setattr(FeatureEvaluator, '_fuse_parallel', skip_named_copy)
        with pytest.raises(FeatureBuildError) as caught:
            FeatureEvaluator(_ring_of_pads(6)).evaluate()
        assert 'silently dropped an operand' in str(caught.value)
        assert seen['n'] == n_ring

    def test_mirrored_pattern_builds_and_drop_is_refused(self):
        """Kernel N1: a mirrored pad still builds; a mirrored drop refuses.

        The dropped pad sits at x −22..−20, outside ``large ∪ kept``,
        so the refuse does not depend on whether the mirror placement
        is reused. This pins "a mirrored drop refuses", not the
        fallback.
        """
        from OCC.Core.gp import gp_Ax2, gp_Dir, gp_Pnt, gp_Trsf
        from kenforma.export.step import FeatureBuildError, FeatureEvaluator

        part = _mirrored_pad()
        solid = FeatureEvaluator(part).evaluate()[1][0]
        assert _volume(solid) == pytest.approx(2200.0, abs=1e-3)

        large = _box(0.0, 0.0, 0.0, 10.0, 10.0, 10.0)
        kept = _box(20.0, 0.0, 0.0, 2.0, 2.0, 2.0)
        dropped = _box(-20.0, 0.0, 0.0, 2.0, 2.0, 2.0)
        ev = _evaluator()
        result = ev._fuse(large, kept)
        identity = gp_Trsf()
        mirror = gp_Trsf()
        mirror.SetMirror(gp_Ax2(gp_Pnt(0.0, 0.0, 0.0), gp_Dir(1.0, 0.0, 0.0)))
        with pytest.raises(FeatureBuildError) as caught:
            ev._validate_boolean_result(
                'fuse', result, large, kept, dropped,
                placements=[identity, mirror])
        assert 'silently dropped an operand' in str(caught.value)

    def test_composed_pattern_builds_and_later_drop_is_refused(
            self, monkeypatch):
        """Kernel N1: a linear-of-circular pattern still builds.

        Nested placements compose to ``gp_CompoundTrsf`` with scale 1.
        That is rigid, so sample reuse stays on. Flatten re-fuses the
        inner row's extra pad, which already sits in ``base``; identity
        must not reuse that copy∩base cap for the outer angles.
        Dropping fuse call 2 must still refuse.
        """
        from kenforma.export.step import FeatureBuildError, FeatureEvaluator

        part = _composed_pads()
        solid = FeatureEvaluator(part).evaluate()[1][0]
        assert _volume(solid) == pytest.approx(2600.0, abs=1e-3)

        _force_pairwise_pattern(monkeypatch)
        real_many = FeatureEvaluator._fuse_many
        real_par = FeatureEvaluator._fuse_parallel
        outer = {'on': False, 'n': 0}

        def wrap_many(self, base, tools):
            # The inner linear row is a single clone (one ``_fuse``).
            # The outer flatten fuses four ring tools onto the first
            # clone. Drop copy 2 of that family.
            if len(tools) >= 4:
                outer['on'] = True
                outer['n'] = 0
                try:
                    return real_many(self, base, tools)
                finally:
                    outer['on'] = False
            return real_many(self, base, tools)

        def skip_copy_2(self, base, new):
            if outer['on']:
                outer['n'] += 1
                if outer['n'] == 2:
                    return base
            return real_par(self, base, new)

        monkeypatch.setattr(FeatureEvaluator, '_fuse_many', wrap_many)
        monkeypatch.setattr(FeatureEvaluator, '_fuse_parallel', skip_copy_2)
        with pytest.raises(FeatureBuildError) as caught:
            FeatureEvaluator(_composed_pads()).evaluate()
        assert 'silently dropped an operand' in str(caught.value)
        assert outer['n'] == 4

    def test_mirror_and_scale_placements_do_not_reuse(self):
        """Reuse returns ``None`` for a mirror or a uniform scale."""
        from OCC.Core.gp import gp_Ax2, gp_Dir, gp_Pnt, gp_Trsf
        from kenforma.export.step import (
            _FuseCallCache,
            _placement_is_rigid,
        )

        identity = gp_Trsf()
        mirror = gp_Trsf()
        mirror.SetMirror(gp_Ax2(gp_Pnt(0.0, 0.0, 0.0), gp_Dir(1.0, 0.0, 0.0)))
        scale = gp_Trsf()
        scale.SetScale(gp_Pnt(0.0, 0.0, 0.0), 2.0)
        rotation = gp_Trsf()
        from OCC.Core.gp import gp_Ax1
        rotation.SetRotation(
            gp_Ax1(gp_Pnt(0.0, 0.0, 0.0), gp_Dir(0.0, 0.0, 1.0)),
            1.0471975511965976)
        translation = gp_Trsf()
        from OCC.Core.gp import gp_Vec
        translation.SetTranslation(gp_Vec(10.0, 0.0, 0.0))
        composed = rotation.Multiplied(translation)
        # Kernel B1: a composed mirror or scale is CompoundTrsf (form 7)
        # with ScaleFactor −1 or 2. The form set does not contain 7, so
        # only the ScaleFactor line refuses reuse. On 8.0.1,
        # mirror.Multiplied(translation) stays Ax2Mirror (5) and
        # scale.Multiplied(translation) stays Scale (6); the opposite
        # multiply order (and rotation∘scale) is the compound case.
        compound_mirror = translation.Multiplied(mirror)
        compound_scale = rotation.Multiplied(scale)
        assert not _placement_is_rigid(mirror.Multiplied(translation))
        assert not _placement_is_rigid(scale.Multiplied(translation))
        assert int(compound_mirror.Form()) == 7
        assert int(compound_scale.Form()) == 7
        assert not _placement_is_rigid(compound_mirror)
        assert not _placement_is_rigid(compound_scale)

        assert _placement_is_rigid(identity)
        assert _placement_is_rigid(rotation)
        assert _placement_is_rigid(translation)
        assert _placement_is_rigid(composed)
        assert not _placement_is_rigid(mirror)
        assert not _placement_is_rigid(scale)
        assert not _placement_is_rigid(object())

        seed = _box(25.0, 8.0, 0.0, 5.0, 4.0, 5.0)
        other = _box(0.0, 8.0, 0.0, 5.0, 4.0, 5.0)
        mirrored = _FuseCallCache(
            tools=[seed, other], placements=[identity, mirror])
        assert mirrored.relative_trsf(other) is None
        scaled = _FuseCallCache(
            tools=[seed, other], placements=[identity, scale])
        assert scaled.relative_trsf(other) is None
        nested = _FuseCallCache(
            tools=[seed, other], placements=[identity, composed])
        rel = nested.relative_trsf(other)
        assert rel is not None
        assert _placement_is_rigid(rel)
        for extra in (
                mirror.Multiplied(translation),
                scale.Multiplied(translation),
                compound_mirror,
                compound_scale,
        ):
            cache = _FuseCallCache(
                tools=[seed, other], placements=[identity, extra])
            assert cache.relative_trsf(other) is None

    def test_relative_trsf_requires_rigid_placements(self):
        """Deleting the rigidity guard from ``relative_trsf`` fails."""
        import inspect

        from kenforma.export.step import _FuseCallCache

        source = inspect.getsource(_FuseCallCache.relative_trsf)
        assert '_placement_is_rigid' in source

    def test_fuse_parallel_calls_validate(self):
        """``_fuse_parallel`` validates via ``_native_boolean``.

        A second ``_validate_boolean_result`` here re-ran
        VolumeProperties on every pattern fuse (QA2 NEW3). The
        inspect pin follows the real call.
        """
        import inspect

        from kenforma.export.step import FeatureEvaluator

        source = inspect.getsource(FeatureEvaluator._fuse_parallel)
        assert '_native_boolean' in source
        assert '_validate_boolean_result' not in source
        native = inspect.getsource(FeatureEvaluator._native_boolean)
        assert '_validate_boolean_result' in native


def _ring_of_pads(count):
    """A hub plus ``count`` pads on a circular pattern about Z."""
    part = Part(
        name='pattern_fuse_probe',
        units=UnitSystem('mm', 'degree'),
        material=Material.aluminum(),
    )

    @part.sketch(part.XY_plane, name='hub_sk')
    def hub_sk(sk):
        sk.polyline([
            (0.0 * mm, 0.0 * mm),
            (20.0 * mm, 0.0 * mm),
            (20.0 * mm, 20.0 * mm),
            (0.0 * mm, 20.0 * mm),
        ])
        return sk

    part.extrude(hub_sk, depth=5.0 * mm, name='Hub')

    @part.sketch(part.XY_plane, name='pad_sk')
    def pad_sk(sk):
        sk.polyline([
            (25.0 * mm, 8.0 * mm),
            (30.0 * mm, 8.0 * mm),
            (30.0 * mm, 12.0 * mm),
            (25.0 * mm, 12.0 * mm),
        ])
        return sk

    pad = part.extrude(pad_sk, depth=5.0 * mm, name='Pad')
    part.pattern_circular(pad, axis=part.axis.Z, count=count, name='Pads')
    return part


def _mirrored_pad():
    """A hub plus one pad mirrored across YZ (two pads, 2200 mm³)."""
    part = Part(
        name='mirror_fuse_probe',
        units=UnitSystem('mm', 'degree'),
        material=Material.aluminum(),
    )

    @part.sketch(part.XY_plane, name='hub_sk')
    def hub_sk(sk):
        sk.polyline([
            (0.0 * mm, 0.0 * mm),
            (20.0 * mm, 0.0 * mm),
            (20.0 * mm, 20.0 * mm),
            (0.0 * mm, 20.0 * mm),
        ])
        return sk

    part.extrude(hub_sk, depth=5.0 * mm, name='Hub')

    @part.sketch(part.XY_plane, name='pad_sk')
    def pad_sk(sk):
        sk.polyline([
            (25.0 * mm, 8.0 * mm),
            (30.0 * mm, 8.0 * mm),
            (30.0 * mm, 12.0 * mm),
            (25.0 * mm, 12.0 * mm),
        ])
        return sk

    pad = part.extrude(pad_sk, depth=5.0 * mm, name='Pad')
    part.mirror(pad, plane=part.YZ_plane, name='PadMirror')
    return part


def _composed_pads():
    """Hub plus a circular pattern of a 2-pad linear row (2600 mm³)."""
    part = Part(
        name='composed_fuse_probe',
        units=UnitSystem('mm', 'degree'),
        material=Material.aluminum(),
    )

    @part.sketch(part.XY_plane, name='hub_sk')
    def hub_sk(sk):
        sk.polyline([
            (0.0 * mm, 0.0 * mm),
            (20.0 * mm, 0.0 * mm),
            (20.0 * mm, 20.0 * mm),
            (0.0 * mm, 20.0 * mm),
        ])
        return sk

    part.extrude(hub_sk, depth=5.0 * mm, name='Hub')

    @part.sketch(part.XY_plane, name='pad_sk')
    def pad_sk(sk):
        sk.polyline([
            (25.0 * mm, 8.0 * mm),
            (30.0 * mm, 8.0 * mm),
            (30.0 * mm, 12.0 * mm),
            (25.0 * mm, 12.0 * mm),
        ])
        return sk

    pad = part.extrude(pad_sk, depth=5.0 * mm, name='Pad')
    row = part.pattern_linear(
        pad, direction='+Y', spacing=15.0 * mm, count=2, name='Row')
    part.pattern_circular(row, axis=part.axis.Z, count=3, name='Ring')
    return part


def _overlapping_blades_on_hub():
    """Hub plus six wide pads on a circular pattern about Z.

    The name is historical. Neighbours never touch (each pad spans
    about 12.8° to 61.4°; copies are 60° apart). Only some copies
    overlap the hub.
    """
    part = Part(
        name='overlapping_blades',
        units=UnitSystem('mm', 'degree'),
        material=Material.aluminum(),
    )

    @part.sketch(part.XY_plane, name='hub_sk')
    def hub_sk(sk):
        sk.polyline([
            (0.0 * mm, 0.0 * mm),
            (16.0 * mm, 0.0 * mm),
            (16.0 * mm, 16.0 * mm),
            (0.0 * mm, 16.0 * mm),
        ])
        return sk

    part.extrude(hub_sk, depth=4.0 * mm, name='Hub')

    @part.sketch(part.XY_plane, name='blade_sk')
    def blade_sk(sk):
        sk.polyline([
            (6.0 * mm, 5.0 * mm),
            (22.0 * mm, 5.0 * mm),
            (22.0 * mm, 11.0 * mm),
            (6.0 * mm, 11.0 * mm),
        ])
        return sk

    blade = part.extrude(blade_sk, depth=4.0 * mm, name='Blade')
    part.pattern_circular(blade, axis=part.axis.Z, count=6, name='Blades')
    return part
