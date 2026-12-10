"""
tests/test_rib_occ.py
=====================
B-rep for ``Part.rib``: a closed valid solid, the L-bracket gusset
volume in both direction modes, and a clear error when the profile
does not reach a face.

Requires pythonocc-core.

Run with:
    pytest tests/test_rib_occ.py -v
"""

from __future__ import annotations

import math
import re

import pytest


pytestmark = pytest.mark.occ

pytest.importorskip('OCC.Core', reason='pythonocc-core required for rib B-rep')


from kenforma.export._step.rib import ONE_SIDE_NORMAL_JOIN
from kenforma.export.step import FeatureBuildError, FeatureEvaluator, RibBuildError
from kenforma.part import Material, Part
from kenforma.part.rib import NO_REACH
from kenforma.units import UnitSystem, degree, mm


# L-bracket: 40×40×8 base + 8×40×32 upright above it.
# Triangle (20,8)–(8,8)–(8,20): area 72 mm². Mid-plane T=4 mm → 288 mm³.
_L_VOLUME_MM3 = 40.0 * 40.0 * 8.0 + 8.0 * 40.0 * 32.0
_GUSSET_AREA_MM2 = 0.5 * 12.0 * 12.0
_GUSSET_T_MM = 4.0
_PARALLEL_ADD_MM3 = _GUSSET_AREA_MM2 * _GUSSET_T_MM
# Asymmetric parallel: (30,8)–(8,8)–(8,14). Area 66 mm² × T=4 → 264 mm³.
_ASYM_PARALLEL_ADD_MM3 = 0.5 * 22.0 * 6.0 * _GUSSET_T_MM
# Normal-mode blade: T × profile length × Y-span of the L.
_NORMAL_T_MM = 2.0
_NORMAL_ADD_MM3 = _NORMAL_T_MM * 12.0 * math.sqrt(2.0) * 40.0
# Midplane strip clips a (T/2)²/2 triangle into each L wall × Y-span.
_NORMAL_WALL_CLIP_MM3 = (_NORMAL_T_MM ** 2 / 4.0) * 40.0
_NORMAL_NET_MM3 = _NORMAL_ADD_MM3 - _NORMAL_WALL_CLIP_MM3
# One-side flip=True puts the whole T on −thick_dir (into the L).
# Each end clips a right triangle of legs T, so clip = T² × Y-span.
_ONE_SIDE_TOWARD_CLIP_MM3 = (_NORMAL_T_MM ** 2) * 40.0
_ONE_SIDE_TOWARD_NET_MM3 = _NORMAL_ADD_MM3 - _ONE_SIDE_TOWARD_CLIP_MM3


def _normal_net_mm3(y_span: float, t: float = _NORMAL_T_MM) -> float:
    """Open-space blade minus the two midplane wall-clip triangles."""
    blade = t * 12.0 * math.sqrt(2.0) * y_span
    clip = (t ** 2 / 4.0) * y_span
    return blade - clip


def _l_bracket(*, rib=False, direction='parallel', thickness_mm=4.0):
    part = Part(
        name='bracket',
        units=UnitSystem(length=mm, angle=degree),
        material=Material.aluminum(),
    )

    @part.sketch(part.XY_plane, name='base')
    def base(sk):
        sk.polyline([
            (0 * mm, 0 * mm), (40 * mm, 0 * mm),
            (40 * mm, 40 * mm), (0 * mm, 40 * mm),
        ])
        return sk

    part.extrude(base, depth=8 * mm, name='Base')

    @part.sketch(part.XY_plane, name='upright')
    def upright(sk):
        sk.polyline([
            (0 * mm, 0 * mm), (8 * mm, 0 * mm),
            (8 * mm, 40 * mm), (0 * mm, 40 * mm),
        ])
        return sk

    part.extrude(upright, depth=40 * mm, name='Upright')

    if not rib:
        return part

    if direction == 'parallel':
        plane = part.offset_plane(part.XZ_plane, offset=20 * mm)
    else:
        plane = part.XZ_plane

    @part.sketch(plane, name='rib_profile')
    def rib_profile(sk):
        a = sk.point(20 * mm, 8 * mm)
        b = sk.point(8 * mm, 20 * mm)
        sk.line(a, b)
        return sk

    part.rib(
        rib_profile,
        thickness=thickness_mm * mm,
        thickness_side='midplane',
        direction=direction,
        name='Gusset',
    )
    return part


def _volume(shape) -> float:
    from OCC.Core.BRepGProp import brepgprop
    from OCC.Core.GProp import GProp_GProps
    props = GProp_GProps()
    brepgprop.VolumeProperties(shape, props)
    return props.Mass()


def _is_valid(shape) -> bool:
    from OCC.Core.BRepCheck import BRepCheck_Analyzer
    return bool(BRepCheck_Analyzer(shape).IsValid())


def _is_closed(shape) -> bool:
    from OCC.Core.BRep import BRep_Tool
    from OCC.Core.TopAbs import TopAbs_SHELL
    from OCC.Core.TopExp import TopExp_Explorer
    walk = TopExp_Explorer(shape, TopAbs_SHELL)
    while walk.More():
        if not BRep_Tool.IsClosed(walk.Current()):
            return False
        walk.Next()
    return True


def _solid_count(shape) -> int:
    from OCC.Core.TopAbs import TopAbs_SOLID
    from OCC.Core.TopExp import TopExp_Explorer
    from OCC.Core.TopTools import TopTools_IndexedMapOfShape

    seen = TopTools_IndexedMapOfShape()
    walk = TopExp_Explorer(shape, TopAbs_SOLID)
    while walk.More():
        seen.Add(walk.Current())
        walk.Next()
    return int(seen.Size())


def _evaluate(part):
    shape, _solids = FeatureEvaluator(part).evaluate()
    assert shape is not None
    return shape


def _centroid(shape):
    from OCC.Core.BRepGProp import brepgprop
    from OCC.Core.GProp import GProp_GProps
    props = GProp_GProps()
    brepgprop.VolumeProperties(shape, props)
    point = props.CentreOfMass()
    return (point.X(), point.Y(), point.Z())


def _added_centroid(bare, ribbed):
    """Centroid of the volume the rib added, from the two solids."""
    bare_v, ribbed_v = _volume(bare), _volume(ribbed)
    added = ribbed_v - bare_v
    assert added > 1.0
    bare_c, ribbed_c = _centroid(bare), _centroid(ribbed)
    return tuple(
        (ribbed_v * ribbed_c[i] - bare_v * bare_c[i]) / added
        for i in range(3)
    )


def _point_in_solid(shape, point) -> bool:
    from OCC.Core.BRepClass3d import BRepClass3d_SolidClassifier
    from OCC.Core.TopAbs import TopAbs_IN, TopAbs_ON
    from OCC.Core.gp import gp_Pnt

    clf = BRepClass3d_SolidClassifier(shape)
    clf.Perform(
        gp_Pnt(float(point[0]), float(point[1]), float(point[2])),
        1e-7,
    )
    return clf.State() in (TopAbs_IN, TopAbs_ON)


class TestRibBrep:

    def test_l_bracket_without_rib_has_the_analytic_volume(self):
        shape = _evaluate(_l_bracket(rib=False))
        assert _volume(shape) == pytest.approx(_L_VOLUME_MM3, abs=1e-3)

    def test_parallel_gusset_is_a_closed_valid_solid(self):
        shape = _evaluate(_l_bracket(rib=True, direction='parallel'))
        assert _is_valid(shape)
        assert _is_closed(shape)

    def test_parallel_gusset_adds_the_triangle_volume(self):
        bare = _evaluate(_l_bracket(rib=False))
        ribbed = _evaluate(_l_bracket(rib=True, direction='parallel'))
        delta = _volume(ribbed) - _volume(bare)
        assert delta == pytest.approx(_PARALLEL_ADD_MM3, abs=1.0)
        assert _volume(ribbed) == pytest.approx(
            _L_VOLUME_MM3 + _PARALLEL_ADD_MM3, abs=1.0)

    def test_an_asymmetric_parallel_gusset_keeps_the_triangle(self):
        """B10: a non-45° profile must not lose the tip to a centroid ray."""
        part = _l_bracket(rib=False)
        bare = _evaluate(part)
        plane = part.offset_plane(part.XZ_plane, offset=20 * mm)

        @part.sketch(plane, name='rib_profile')
        def rib_profile(sk):
            a = sk.point(30 * mm, 8 * mm)
            b = sk.point(8 * mm, 14 * mm)
            sk.line(a, b)
            return sk

        part.rib(
            rib_profile, thickness=4 * mm,
            thickness_side='midplane', direction='parallel',
            name='Gusset',
        )
        ribbed = _evaluate(part)
        assert _volume(ribbed) - _volume(bare) == pytest.approx(
            _ASYM_PARALLEL_ADD_MM3, abs=1.0)

    def test_normal_gusset_is_a_closed_valid_solid_and_adds_volume(self):
        bare = _evaluate(_l_bracket(rib=False))
        ribbed = _evaluate(_l_bracket(
            rib=True, direction='normal', thickness_mm=2.0))
        assert _is_valid(ribbed)
        assert _is_closed(ribbed)
        delta = _volume(ribbed) - _volume(bare)
        assert delta == pytest.approx(_NORMAL_NET_MM3, abs=1.0)

    def test_a_profile_that_reaches_only_one_face_is_a_clear_error(self):
        part = _l_bracket(rib=False)
        plane = part.offset_plane(part.XZ_plane, offset=20 * mm)

        @part.sketch(plane, name='short')
        def short(sk):
            a = sk.point(20 * mm, 8 * mm)
            b = sk.point(12 * mm, 14 * mm)
            sk.line(a, b)
            return sk

        part.rib(
            short, thickness=4 * mm,
            thickness_side='midplane', direction='parallel',
            name='Short',
        )
        with pytest.raises(FeatureBuildError, match='does not reach a face'):
            FeatureEvaluator(part).evaluate()

    def test_one_side_and_flip_are_the_same_volume(self):
        bare = _evaluate(_l_bracket(rib=False))

        def _one(*, flip):
            part = _l_bracket(rib=False)
            mid = part.offset_plane(part.XZ_plane, offset=20 * mm)

            @part.sketch(mid, name='rib_profile')
            def rib_profile(sk):
                a = sk.point(20 * mm, 8 * mm)
                b = sk.point(8 * mm, 20 * mm)
                sk.line(a, b)
                return sk

            part.rib(
                rib_profile, thickness=4 * mm,
                thickness_side='one', flip=flip, name='Gusset',
            )
            return _evaluate(part)

        a = _one(flip=False)
        b = _one(flip=True)
        assert _is_valid(a) and _is_valid(b)
        delta_a = _volume(a) - _volume(bare)
        delta_b = _volume(b) - _volume(bare)
        assert delta_a == pytest.approx(_PARALLEL_ADD_MM3, abs=1.0)
        assert delta_b == pytest.approx(_PARALLEL_ADD_MM3, abs=1.0)
        # The L is ~80× the rib. Whole-solid cy moves ~0.05 mm; the
        # added-material centroid must move by about the thickness.
        ca = _added_centroid(bare, a)
        cb = _added_centroid(bare, b)
        assert abs(ca[1] - cb[1]) > 2.0

    def test_normal_one_side_still_builds_when_flipped(self):
        match = re.escape(ONE_SIDE_NORMAL_JOIN.format(name='Web'))
        bare = _evaluate(_l_bracket(rib=False))

        def _web(*, flip):
            part = _l_bracket(rib=False)
            mid = part.offset_plane(part.XZ_plane, offset=20 * mm)

            @part.sketch(mid, name='rib_profile')
            def rib_profile(sk):
                a = sk.point(20 * mm, 8 * mm)
                b = sk.point(8 * mm, 20 * mm)
                sk.line(a, b)
                return sk

            part.rib(
                rib_profile, thickness=2 * mm,
                thickness_side='one', direction='normal',
                flip=flip, name='Web',
            )
            return FeatureEvaluator(part).evaluate()

        with pytest.raises(RibBuildError, match=match):
            _web(flip=False)
        shape, _solids = _web(flip=True)
        assert _solid_count(shape) == 1
        assert _is_valid(shape) and _is_closed(shape)
        delta = _volume(shape) - _volume(bare)
        assert delta > 50.0
        # T × 12√2 × 40 − T² × 40 = 1357.645 − 160 = 1197.645 mm³.
        assert delta == pytest.approx(_ONE_SIDE_TOWARD_NET_MM3, abs=1.0)

    def test_stored_both_is_twice_midplane(self):
        bare = _evaluate(_l_bracket(rib=False))
        mid = _evaluate(_l_bracket(rib=True, direction='parallel',
                                  thickness_mm=4.0))
        part = _l_bracket(rib=False)
        plane = part.offset_plane(part.XZ_plane, offset=20 * mm)

        @part.sketch(plane, name='rib_profile')
        def rib_profile(sk):
            a = sk.point(20 * mm, 8 * mm)
            b = sk.point(8 * mm, 20 * mm)
            sk.line(a, b)
            return sk

        part.rib(
            rib_profile, thickness=4 * mm,
            thickness_side='both', name='Gusset',
        )
        both = _evaluate(part)
        mid_delta = _volume(mid) - _volume(bare)
        both_delta = _volume(both) - _volume(bare)
        assert mid_delta == pytest.approx(_PARALLEL_ADD_MM3, abs=1.0)
        assert both_delta == pytest.approx(2.0 * _PARALLEL_ADD_MM3, abs=2.0)

    def test_a_far_wall_on_the_thickness_axis_keeps_authored_t(self):
        """A lid along +Y must not thicken a parallel gusset (B8)."""
        part = Part(
            name='channel',
            units=UnitSystem(length=mm, angle=degree),
            material=Material.aluminum(),
        )

        @part.sketch(part.XY_plane, name='base')
        def base(sk):
            sk.polyline([
                (0 * mm, 0 * mm), (40 * mm, 0 * mm),
                (40 * mm, 100 * mm), (0 * mm, 100 * mm),
            ])
            return sk

        part.extrude(base, depth=8 * mm, name='Base')

        @part.sketch(part.XY_plane, name='upright')
        def upright(sk):
            sk.polyline([
                (0 * mm, 0 * mm), (8 * mm, 0 * mm),
                (8 * mm, 100 * mm), (0 * mm, 100 * mm),
            ])
            return sk

        part.extrude(upright, depth=40 * mm, name='Upright')

        @part.sketch(part.XY_plane, name='lid')
        def lid(sk):
            sk.polyline([
                (0 * mm, 92 * mm), (40 * mm, 92 * mm),
                (40 * mm, 100 * mm), (0 * mm, 100 * mm),
            ])
            return sk

        part.extrude(lid, depth=40 * mm, name='Lid')
        bare = _evaluate(part)
        plane = part.offset_plane(part.XZ_plane, offset=20 * mm)

        @part.sketch(plane, name='rib_profile')
        def rib_profile(sk):
            a = sk.point(20 * mm, 8 * mm)
            b = sk.point(8 * mm, 20 * mm)
            sk.line(a, b)
            return sk

        part.rib(
            rib_profile, thickness=4 * mm,
            thickness_side='midplane', direction='parallel',
            name='Gusset',
        )
        ribbed = _evaluate(part)
        assert _volume(ribbed) - _volume(bare) == pytest.approx(
            _PARALLEL_ADD_MM3, abs=1.0)

    def test_a_far_wall_on_the_thickness_axis_keeps_normal_t(self):
        """A plate along +X must not thicken a normal gusset (B8).

        The plate is a second solid, so the fuse cannot join at T.
        Refuse with the same clear message rather than a compound.
        """
        part = _l_bracket(rib=False)

        @part.sketch(part.XY_plane, name='far')
        def far(sk):
            sk.polyline([
                (92 * mm, 0 * mm), (100 * mm, 0 * mm),
                (100 * mm, 40 * mm), (92 * mm, 40 * mm),
            ])
            return sk

        part.extrude(far, depth=40 * mm, name='FarWall')

        @part.sketch(part.XZ_plane, name='rib_profile')
        def rib_profile(sk):
            a = sk.point(20 * mm, 8 * mm)
            b = sk.point(8 * mm, 20 * mm)
            sk.line(a, b)
            return sk

        part.rib(
            rib_profile, thickness=2 * mm,
            thickness_side='midplane', direction='normal',
            name='Gusset',
        )
        match = re.escape(ONE_SIDE_NORMAL_JOIN.format(name='Gusset'))
        with pytest.raises(RibBuildError, match=match):
            FeatureEvaluator(part).evaluate()

    def test_a_notched_body_does_not_fill_open_space(self):
        """A step along +Y must not let a normal rib cross the gap (B9)."""
        part = Part(
            name='notched',
            units=UnitSystem(length=mm, angle=degree),
            material=Material.aluminum(),
        )

        @part.sketch(part.XY_plane, name='base')
        def base(sk):
            sk.polyline([
                (0 * mm, 0 * mm), (40 * mm, 0 * mm),
                (40 * mm, 20 * mm), (0 * mm, 20 * mm),
            ])
            return sk

        part.extrude(base, depth=8 * mm, name='Base')

        @part.sketch(part.XY_plane, name='upright')
        def upright(sk):
            sk.polyline([
                (0 * mm, 0 * mm), (8 * mm, 0 * mm),
                (8 * mm, 20 * mm), (0 * mm, 20 * mm),
            ])
            return sk

        part.extrude(upright, depth=40 * mm, name='Upright')

        @part.sketch(part.XY_plane, name='step')
        def step(sk):
            sk.polyline([
                (0 * mm, 20 * mm), (40 * mm, 20 * mm),
                (40 * mm, 80 * mm), (0 * mm, 80 * mm),
            ])
            return sk

        part.extrude(step, depth=40 * mm, name='Step')

        @part.sketch(part.XY_plane, name='far_base')
        def far_base(sk):
            sk.polyline([
                (0 * mm, 80 * mm), (40 * mm, 80 * mm),
                (40 * mm, 100 * mm), (0 * mm, 100 * mm),
            ])
            return sk

        part.extrude(far_base, depth=8 * mm, name='FarBase')

        @part.sketch(part.XY_plane, name='far_upright')
        def far_upright(sk):
            sk.polyline([
                (0 * mm, 80 * mm), (8 * mm, 80 * mm),
                (8 * mm, 100 * mm), (0 * mm, 100 * mm),
            ])
            return sk

        part.extrude(far_upright, depth=40 * mm, name='FarUpright')
        bare = _evaluate(part)
        plane = part.offset_plane(part.XZ_plane, offset=10 * mm)

        @part.sketch(plane, name='rib_profile')
        def rib_profile(sk):
            a = sk.point(20 * mm, 8 * mm)
            b = sk.point(8 * mm, 20 * mm)
            sk.line(a, b)
            return sk

        part.rib(
            rib_profile, thickness=2 * mm,
            thickness_side='midplane', direction='normal',
            name='Web',
        )
        ribbed = _evaluate(part)
        assert _volume(ribbed) - _volume(bare) == pytest.approx(
            _normal_net_mm3(20.0), abs=1.0)
        assert not _point_in_solid(ribbed, (14.0, 90.0, 14.0))

    def test_a_degenerate_profile_is_a_clear_error(self):
        part = _l_bracket(rib=False)
        plane = part.offset_plane(part.XZ_plane, offset=20 * mm)

        @part.sketch(plane, name='dot')
        def dot(sk):
            a = sk.point(20 * mm, 8 * mm)
            b = sk.point(20 * mm, 8 * mm)
            sk.line(a, b)
            return sk

        try:
            part.rib(dot, thickness=4 * mm, name='Dot')
        except ValueError:
            return
        with pytest.raises(FeatureBuildError, match=(
                r'could not be built|degenerat|no path|thicken')):
            FeatureEvaluator(part).evaluate()

    def test_a_concave_body_fills_by_ray(self):
        part = Part(
            name='channel',
            units=UnitSystem(length=mm, angle=degree),
            material=Material.aluminum(),
        )

        @part.sketch(part.XY_plane, name='back')
        def back(sk):
            sk.polyline([
                (0 * mm, 0 * mm), (8 * mm, 0 * mm),
                (8 * mm, 40 * mm), (0 * mm, 40 * mm),
            ])
            return sk

        part.extrude(back, depth=40 * mm, name='Back')

        @part.sketch(part.XY_plane, name='bottom')
        def bottom(sk):
            sk.polyline([
                (0 * mm, 0 * mm), (40 * mm, 0 * mm),
                (40 * mm, 8 * mm), (0 * mm, 8 * mm),
            ])
            return sk

        part.extrude(bottom, depth=40 * mm, name='BottomArm')

        @part.sketch(part.XY_plane, name='top')
        def top(sk):
            sk.polyline([
                (0 * mm, 32 * mm), (40 * mm, 32 * mm),
                (40 * mm, 40 * mm), (0 * mm, 40 * mm),
            ])
            return sk

        part.extrude(top, depth=40 * mm, name='TopArm')
        mid = part.offset_plane(part.YZ_plane, offset=20 * mm)

        @part.sketch(mid, name='rib_profile')
        def rib_profile(sk):
            a = sk.point(8 * mm, 0 * mm)
            b = sk.point(32 * mm, 0 * mm)
            sk.line(a, b)
            return sk

        part.rib(
            rib_profile, thickness=4 * mm,
            thickness_side='midplane', direction='parallel',
            name='Web',
        )
        ribbed = _evaluate(part)
        assert _is_valid(ribbed)
        pads = 8.0 * 40.0 * 40.0 + 2.0 * 32.0 * 8.0 * 40.0
        assert _volume(ribbed) > pads

    def test_two_builds_match_volume_and_face_count(self):
        from OCC.Core.TopAbs import TopAbs_FACE
        from OCC.Core.TopExp import TopExp_Explorer

        def _faces(shape) -> int:
            n = 0
            walk = TopExp_Explorer(shape, TopAbs_FACE)
            while walk.More():
                n += 1
                walk.Next()
            return n

        a = _evaluate(_l_bracket(rib=True, direction='parallel'))
        b = _evaluate(_l_bracket(rib=True, direction='parallel'))
        assert _volume(a) == pytest.approx(_volume(b), abs=1e-6)
        assert _faces(a) == _faces(b)

    def test_save_reload_keeps_the_brep_volume(self, tmp_path):
        from kenforma.units import execute_kenforma_source

        source = (
            "from kenforma.part import Material, Part\n"
            "from kenforma.units import UnitSystem, degree, mm\n"
            "part = Part(name='bracket',\n"
            "            units=UnitSystem(length=mm, angle=degree),\n"
            "            material=Material.aluminum())\n"
            "@part.sketch(part.XY_plane, name='base')\n"
            "def base(sk):\n"
            "    sk.polyline([(0 * mm, 0 * mm), (40 * mm, 0 * mm),\n"
            "                 (40 * mm, 40 * mm), (0 * mm, 40 * mm)])\n"
            "    return sk\n"
            "part.extrude(base, depth=8 * mm, name='Base')\n"
            "@part.sketch(part.XY_plane, name='upright')\n"
            "def upright(sk):\n"
            "    sk.polyline([(0 * mm, 0 * mm), (8 * mm, 0 * mm),\n"
            "                 (8 * mm, 40 * mm), (0 * mm, 40 * mm)])\n"
            "    return sk\n"
            "part.extrude(upright, depth=40 * mm, name='Upright')\n"
            "mid = part.offset_plane(part.XZ_plane, offset=20 * mm)\n"
            "@part.sketch(mid, name='rib_profile')\n"
            "def rib_profile(sk):\n"
            "    a = sk.point(20 * mm, 8 * mm)\n"
            "    b = sk.point(8 * mm, 20 * mm)\n"
            "    sk.line(a, b)\n"
            "    return sk\n"
            "part.rib(rib_profile, thickness=4 * mm, name='Gusset')\n"
        )
        path = tmp_path / 'gusset.kenforma'
        path.write_text(source, encoding='utf-8')
        first = execute_kenforma_source(path.read_text(encoding='utf-8'))['part']
        vol_a = _volume(_evaluate(first))
        reload_path = tmp_path / 'gusset_reload.kenforma'
        reload_path.write_text(path.read_text(encoding='utf-8'), encoding='utf-8')
        loaded = execute_kenforma_source(
            reload_path.read_text(encoding='utf-8'))['part']
        vol_b = _volume(_evaluate(loaded))
        assert vol_a == pytest.approx(vol_b, abs=1e-6)
        assert loaded.get_feature('Gusset').params['thickness_si'] == (
            pytest.approx(0.004))

    def test_a_profile_that_does_not_reach_a_face_is_a_clear_error(self):
        part = Part(
            name='miss',
            units=UnitSystem(length=mm, angle=degree),
            material=Material.aluminum(),
        )

        @part.sketch(part.XY_plane, name='box')
        def box(sk):
            sk.polyline([
                (0 * mm, 0 * mm), (20 * mm, 0 * mm),
                (20 * mm, 20 * mm), (0 * mm, 20 * mm),
            ])
            return sk

        part.extrude(box, depth=20 * mm, name='Boss')
        high = part.offset_plane(part.XY_plane, offset=50 * mm)

        @part.sketch(high, name='floating')
        def floating(sk):
            a = sk.point(5 * mm, 5 * mm)
            b = sk.point(15 * mm, 5 * mm)
            sk.line(a, b)
            return sk

        part.rib(
            floating, thickness=2 * mm,
            thickness_side='midplane', direction='parallel',
            name='Miss',
        )
        with pytest.raises(FeatureBuildError, match='does not reach a face'):
            FeatureEvaluator(part).evaluate()
        assert 'does not reach' in NO_REACH
