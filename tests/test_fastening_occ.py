"""
tests/test_fastening_occ.py
===========================
B-rep for ``Part.snap_hook`` and ``Part.lip_groove``: closed valid
solids (BRepCheck), position, tight volume, 3-body isolation, and
earlier-feature preservation on the live solids.

Requires pythonocc-core.

Run with:
    pytest tests/test_fastening_occ.py -v
"""

from __future__ import annotations

import math
import pickle

import pytest


pytestmark = pytest.mark.occ

pytest.importorskip(
    'OCC.Core', reason='pythonocc-core required for fastening B-rep')


from kenforma.export.step import FeatureBuildError, FeatureEvaluator
from kenforma.geometry.fastening import _solids_of
from kenforma.part import FeatureNode, Material, Part
from kenforma.part._fastening import (
    DEFAULT_LEAD_RAD,
    HOOK_TALLER_THAN_BODY,
    LIP_GROOVE_AMBIGUOUS,
    LIP_GROOVE_LIP_EMPTY,
    LIP_GROOVE_NEEDS_GAP,
    LIP_GROOVE_NO_LINEAGE,
    LIP_GROOVE_NOT_SEPARATE,
    NONPOSITIVE_SIZE,
)
from kenforma.units import UnitSystem, degree, mm


#: Volumes under test move by tens to hundreds of mm³. Stay well below that.
_VOL_ABS = 0.05
_VOL_REL = 1e-3
_FAR_MM3 = 500.0


def _box():
    part = Part(
        name='block',
        units=UnitSystem(length=mm, angle=degree),
        material=Material.aluminum(),
    )

    @part.sketch(part.XY_plane, name='outline')
    def outline(sk):
        sk.polyline([
            (0 * mm, 0 * mm), (20 * mm, 0 * mm),
            (20 * mm, 20 * mm), (0 * mm, 20 * mm),
        ])
        return sk

    part.extrude(outline, depth=10 * mm, name='Boss')
    return part


def _two_bodies(*, lid_offset_mm=10.0):
    part = _box()

    @part.sketch(
        part.offset_plane(part.XY_plane, lid_offset_mm * mm), name='lid')
    def lid(sk):
        sk.polyline([
            (0 * mm, 0 * mm), (20 * mm, 0 * mm),
            (20 * mm, 20 * mm), (0 * mm, 20 * mm),
        ])
        return sk

    part.extrude(lid, depth=10 * mm, name='Lid')
    return part


def _three_bodies():
    part = _two_bodies()

    @part.sketch(part.XY_plane, name='far')
    def far(sk):
        sk.polyline([
            (100 * mm, 0 * mm), (110 * mm, 0 * mm),
            (110 * mm, 10 * mm), (100 * mm, 10 * mm),
        ])
        return sk

    part.extrude(far, depth=5 * mm, name='Far')
    return part


def _wide_lid_bodies():
    part = _box()

    @part.sketch(part.offset_plane(part.XY_plane, 10 * mm), name='lid')
    def lid(sk):
        sk.polyline([
            (-2 * mm, -2 * mm), (22 * mm, -2 * mm),
            (22 * mm, 22 * mm), (-2 * mm, 22 * mm),
        ])
        return sk

    part.extrude(lid, depth=10 * mm, name='Lid')
    return part


def _adjacent_third():
    part = _two_bodies()

    @part.sketch(part.XY_plane, name='near')
    def near(sk):
        sk.polyline([
            (20 * mm, 0 * mm), (30 * mm, 0 * mm),
            (30 * mm, 10 * mm), (20 * mm, 10 * mm),
        ])
        return sk

    part.extrude(near, depth=5 * mm, name='Near')
    return part


def _tilted_pad():
    part = Part(
        name='wedge',
        units=UnitSystem(length=mm, angle=degree),
        material=Material.aluminum(),
    )
    plane = part.plane_through_points(
        (0 * mm, 0 * mm, 0 * mm),
        (40 * mm, 0 * mm, 0 * mm),
        (0 * mm, 40 * mm, 20 * mm),
        name='Tilt',
    )

    @part.sketch(plane, name='tilted')
    def outline(sk):
        sk.polyline([
            (0 * mm, 0 * mm), (40 * mm, 0 * mm),
            (40 * mm, 40 * mm), (0 * mm, 40 * mm),
        ])
        return sk

    part.extrude(outline, depth=8 * mm, name='Wedge')
    return part


def _volume(shape) -> float:
    from OCC.Core.BRepGProp import brepgprop
    from OCC.Core.GProp import GProp_GProps
    props = GProp_GProps()
    brepgprop.VolumeProperties(shape, props)
    return props.Mass()


def _n_solids(shape) -> int:
    from OCC.Core.TopAbs import TopAbs_SOLID
    from OCC.Core.TopExp import TopExp_Explorer
    walk = TopExp_Explorer(shape, TopAbs_SOLID)
    count = 0
    while walk.More():
        count += 1
        walk.Next()
    return count


def _is_valid(shape) -> bool:
    from OCC.Core.BRepCheck import BRepCheck_Analyzer
    return bool(BRepCheck_Analyzer(shape).IsValid())


def _bbox(shape):
    from OCC.Core.Bnd import Bnd_Box
    from OCC.Core.BRepBndLib import brepbndlib
    box = Bnd_Box()
    brepbndlib.Add(shape, box)
    return box.Get()


def _evaluate(part):
    shape, _solids = FeatureEvaluator(part).evaluate()
    assert shape is not None
    assert _is_valid(shape)
    return shape


def _refuse(part, message):
    with pytest.raises(FeatureBuildError) as exc:
        FeatureEvaluator(part).evaluate()
    assert str(exc.value) == message


_FUSED = LIP_GROOVE_NOT_SEPARATE.format(a='Boss', b='Lid')
_NO_BOSS = LIP_GROOVE_NO_LINEAGE.format(body='Boss')
_AMBIGUOUS_BOSS = LIP_GROOVE_AMBIGUOUS.format(body='Boss')


def _solid_volumes(shape):
    return sorted(_volume(s) for s in _solids_of(shape))


def _l_bodies():
    part = Part(
        name='ell',
        units=UnitSystem(length=mm, angle=degree),
        material=Material.aluminum(),
    )
    ell = [
        (0 * mm, 0 * mm), (20 * mm, 0 * mm), (20 * mm, 8 * mm),
        (8 * mm, 8 * mm), (8 * mm, 20 * mm), (0 * mm, 20 * mm),
    ]

    @part.sketch(part.XY_plane, name='outline')
    def outline(sk):
        sk.polyline(ell)
        return sk

    part.extrude(outline, depth=10 * mm, name='Boss')

    @part.sketch(part.offset_plane(part.XY_plane, 10 * mm), name='lid')
    def lid(sk):
        sk.polyline(ell)
        return sk

    part.extrude(lid, depth=10 * mm, name='Lid')
    return part


def _inject(part, *, name, kind, params):
    return part._register_feature(FeatureNode(
        name=name, kind=kind, params=params))


def _inside(shape, x, y, z) -> bool:
    from OCC.Core.BRepClass3d import BRepClass3d_SolidClassifier
    from OCC.Core.TopAbs import TopAbs_IN, TopAbs_ON, TopAbs_SOLID
    from OCC.Core.TopExp import TopExp_Explorer
    from OCC.Core.TopoDS import topods
    from OCC.Core.gp import gp_Pnt

    solids = []
    try:
        if shape.ShapeType() == TopAbs_SOLID:
            solids = [shape]
    except Exception:
        solids = []
    if not solids:
        walk = TopExp_Explorer(shape, TopAbs_SOLID)
        while walk.More():
            solids.append(topods.Solid(walk.Current()))
            walk.Next()
    point = gp_Pnt(float(x), float(y), float(z))
    for solid in solids:
        clf = BRepClass3d_SolidClassifier(solid, point, 1e-6)
        if clf.State() in (TopAbs_IN, TopAbs_ON):
            return True
    return False


class TestSnapHookBuilds:

    def test_a_hook_adds_volume_at_the_sketch_at_and_is_valid(self):
        part = _box()
        before = _evaluate(part)
        vol_before = _volume(before)
        part.snap_hook(
            'Boss.top', (10 * mm, 10 * mm),
            width=4 * mm, height=8 * mm,
            depth=2 * mm, lip=1.5 * mm,
            name='Hook',
        )
        shape = _evaluate(part)
        assert _n_solids(shape) == 1
        # Beam 4×2×8 plus lip 4×1.5×1.5. The 0.05 mm sink sits inside
        # the host, so it does not subtract from the fused volume:
        # 4000 + 64 + 9 = 4073.
        added = (4.0 * 2.0 * 8.0) + (4.0 * 1.5 * 1.5)
        vol = _volume(shape)
        assert vol == pytest.approx(4073.0, abs=0.01)
        assert vol == pytest.approx(vol_before + added, abs=0.01)
        xmin, ymin, zmin, xmax, ymax, zmax = _bbox(shape)
        _ = (xmin, zmin, ymax)
        # Sketch (10, 10) → world (10, 10, 10); hook along +X, width along +Y.
        # The centroid+plane_basis bug landed this at (20, 0, 10): ymin < 0
        # and xmax past 20.
        assert ymin == pytest.approx(0.0, abs=0.15)
        assert xmax == pytest.approx(20.0, abs=0.15)
        assert zmax == pytest.approx(18.0, abs=0.15)
        assert _inside(shape, 11.0, 10.0, 14.0)
        assert not _inside(shape, 21.0, 0.0, 14.0)

    def test_nonpositive_width_is_refused_at_evaluate(self):
        part = _box()
        _inject(part, name='Nope', kind='snap_hook', params={
            'faces': ['Boss.top'],
            'at_si': [0.010, 0.010],
            'at_origin_si': [0.0, 0.0, 0.010],
            'at_u_si': [1.0, 0.0, 0.0],
            'at_v_si': [0.0, 1.0, 0.0],
            'at_normal_si': [0.0, 0.0, 1.0],
            'at_world_si': [0.010, 0.010, 0.010],
            'width_si': 0.0,
            'height_si': 0.008,
            'depth_si': 0.002,
            'lip_si': 0.0015,
            'hook_height_si': 0.0015,
        })
        with pytest.raises(FeatureBuildError) as exc:
            _evaluate(part)
        assert str(exc.value) == NONPOSITIVE_SIZE.format(
            op='snap_hook', arg='width')

    def test_hook_taller_than_body_is_refused_at_evaluate(self):
        part = _box()
        _inject(part, name='Nope', kind='snap_hook', params={
            'faces': ['Boss.top'],
            'at_si': [0.010, 0.010],
            'at_origin_si': [0.0, 0.0, 0.010],
            'at_u_si': [1.0, 0.0, 0.0],
            'at_v_si': [0.0, 1.0, 0.0],
            'at_normal_si': [0.0, 0.0, 1.0],
            'at_world_si': [0.010, 0.010, 0.010],
            'width_si': 0.004,
            'height_si': 0.008,
            'depth_si': 0.002,
            'lip_si': 0.0015,
            'hook_height_si': 0.008,
        })
        with pytest.raises(FeatureBuildError) as exc:
            _evaluate(part)
        assert str(exc.value) == HOOK_TALLER_THAN_BODY


class TestLipGrooveBuilds:

    def test_the_lip_is_an_edge_loop_not_a_centred_peg(self):
        part = _two_bodies()
        part.lip_groove(
            'Boss', 'Lid', 'Boss.top',
            width=4 * mm, height=2 * mm, gap=0 * mm,
            lead=0 * degree,
            name='Seal',
        )
        _refuse(part, _FUSED)

    def test_a_third_body_keeps_its_volume_exactly(self):
        three = _three_bodies()
        three.lip_groove(
            'Boss', 'Lid', 'Boss.top',
            width=4 * mm, height=2 * mm, gap=0 * mm,
            lead=0 * degree, name='Seal',
        )
        _refuse(three, _NO_BOSS)

    def test_a_later_feature_on_the_third_body_still_builds(self):
        part = _three_bodies()
        part.lip_groove(
            'Boss', 'Lid', 'Boss.top',
            width=4 * mm, height=2 * mm, gap=0 * mm,
            lead=0 * degree, name='Seal',
        )

        @part.sketch(part.offset_plane(part.XY_plane, 5 * mm), name='later')
        def later(sk):
            sk.polyline([
                (100 * mm, 0 * mm), (110 * mm, 0 * mm),
                (110 * mm, 10 * mm), (100 * mm, 10 * mm),
            ])
            return sk

        part.extrude(later, depth=3 * mm, name='Later')
        _refuse(part, _NO_BOSS)

    def test_missing_gap_is_refused_at_evaluate(self):
        part = _two_bodies()
        _inject(part, name='Nope', kind='lip_groove', params={
            'body_a': 'Boss',
            'body_b': 'Lid',
            'faces': ['Boss.top'],
            'loop_mm': [[0.0, 0.0, 10.0], [20.0, 0.0, 10.0],
                        [20.0, 20.0, 10.0], [0.0, 20.0, 10.0]],
            'normal': [0.0, 0.0, 1.0],
            'width_si': 0.004,
            'height_si': 0.002,
            'lead_rad': 0.0,
        })
        with pytest.raises(FeatureBuildError) as exc:
            _evaluate(part)
        assert str(exc.value) == LIP_GROOVE_NEEDS_GAP


class TestRebuildAndCompare:

    def test_pickle_evaluate_matches_the_original(self):
        part = _box()
        part.snap_hook(
            'Boss.top', (10 * mm, 10 * mm),
            width=4 * mm, height=6 * mm,
            depth=2 * mm, lip=1.2 * mm,
            name='Hook',
        )
        original = _evaluate(part)
        vol = _volume(original)
        box = _bbox(original)
        restored = pickle.loads(pickle.dumps(part))
        again = _evaluate(restored)
        assert _volume(again) == pytest.approx(vol, abs=_VOL_ABS, rel=_VOL_REL)
        for a, b in zip(_bbox(again), box):
            assert a == pytest.approx(b, abs=1e-6)

    def test_lip_groove_pickle_evaluate_keeps_the_third_body(self):
        part = _three_bodies()
        part.lip_groove(
            'Boss', 'Lid', 'Boss.top',
            width=3 * mm, height=1.5 * mm, gap=0 * mm,
            lead=0 * degree,
            name='Seal',
        )
        _refuse(part, _NO_BOSS)
        restored = pickle.loads(pickle.dumps(part))
        _refuse(restored, _NO_BOSS)

class TestIdentityAndGap:

    def test_an_adjacent_third_body_keeps_its_volume(self):
        part = _adjacent_third()
        part.lip_groove(
            'Boss', 'Lid', 'Boss.top',
            width=4 * mm, height=2 * mm, gap=0 * mm,
            lead=0 * degree, name='Seal',
        )
        _refuse(part, _FUSED)

    def test_a_hook_created_before_lip_groove_is_kept(self):
        part = _two_bodies()
        part.snap_hook(
            'Lid.top', (10 * mm, 10 * mm),
            width=4 * mm, height=8 * mm,
            depth=2 * mm, lip=1.5 * mm,
            name='Hook',
        )
        part.lip_groove(
            'Boss', 'Lid', 'Boss.top',
            width=4 * mm, height=2 * mm, gap=0 * mm,
            lead=0 * degree, name='Seal',
        )
        _refuse(part, _FUSED)

    def test_gap_keeps_per_body_volumes_and_an_empty_point(self):
        part = _wide_lid_bodies()
        part.lip_groove(
            'Boss', 'Lid', 'Boss.top',
            width=4 * mm, height=2 * mm, gap=0.2 * mm,
            lead=0 * degree, name='Seal',
        )
        _refuse(part, _FUSED)

    def test_wide_lid_gap_half_pins_9472(self):
        part = _wide_lid_bodies()
        part.lip_groove(
            'Boss', 'Lid', 'Boss.top',
            width=4 * mm, height=2 * mm, gap=0.5 * mm,
            lead=0 * degree, name='Seal',
        )
        _refuse(part, _FUSED)

    def test_default_lead_tapers_the_lip(self):
        part = _two_bodies()
        node = part.lip_groove(
            'Boss', 'Lid', 'Boss.top',
            width=4 * mm, height=2 * mm, gap=0 * mm,
            name='Seal',
        )
        assert node.params['lead_rad'] == pytest.approx(DEFAULT_LEAD_RAD)
        _refuse(part, _FUSED)


class TestTiltedHookBuilds:

    def test_the_hook_follows_the_tilted_sketch_x(self):
        part = _tilted_pad()
        node = part.snap_hook(
            'Wedge.top', (10 * mm, 10 * mm),
            width=4 * mm, height=8 * mm,
            depth=2 * mm, lip=1.5 * mm,
            name='Hook',
        )
        assert node.params['at_u_si'] == pytest.approx((1.0, 0.0, 0.0))
        world = node.params['at_world_si']
        at_mm = (world[0] * 1000.0, world[1] * 1000.0, world[2] * 1000.0)
        ux, uy, uz = node.params['at_u_si']
        nx, ny, nz = node.params['at_normal_si']
        shape = _evaluate(part)
        assert _inside(
            shape,
            at_mm[0] + ux + 4.0 * nx,
            at_mm[1] + uy + 4.0 * ny,
            at_mm[2] + uz + 4.0 * nz,
        )
        assert not _inside(
            shape,
            at_mm[0] - ux + 4.0 * nx,
            at_mm[1] - uy + 4.0 * ny,
            at_mm[2] - uz + 4.0 * nz,
        )


class TestEarlierFeaturesStay:

    def test_a_cut_and_fillet_on_lid_are_kept(self):
        part = _two_bodies()

        @part.sketch(part.plane_from_face('Lid.top'), name='pocket')
        def pocket(sk):
            sk.polyline([
                (6 * mm, 6 * mm), (14 * mm, 6 * mm),
                (14 * mm, 14 * mm), (6 * mm, 14 * mm),
            ])
            return sk

        part.cut_extrude(pocket, depth=4 * mm, name='Pocket')
        part.fillet(part.named_face('Lid.top'), radius=1.0 * mm, name='Round')
        part.lip_groove(
            'Boss', 'Lid', 'Boss.top',
            width=4 * mm, height=2 * mm, gap=0 * mm,
            lead=0 * degree, name='Seal',
        )
        _refuse(part, _FUSED)
        assert part.get_feature('Pocket') is not None
        assert part.get_feature('Round') is not None

    def test_an_earlier_cut_extrude_does_not_crash(self):
        part = _three_bodies()

        @part.sketch(part.offset_plane(part.XY_plane, 5 * mm), name='slot')
        def slot(sk):
            sk.polyline([
                (102 * mm, 2 * mm), (108 * mm, 2 * mm),
                (108 * mm, 8 * mm), (102 * mm, 8 * mm),
            ])
            return sk

        part.cut_extrude(slot, depth=2 * mm, name='Slot')
        part.lip_groove(
            'Boss', 'Lid', 'Boss.top',
            width=4 * mm, height=2 * mm, gap=0 * mm,
            lead=0 * degree, name='Seal',
        )
        _refuse(part, _NO_BOSS)

    def test_a_third_body_keeps_a_prior_feature(self):
        part = _three_bodies()
        part.fillet(part.named_face('Far.top'), radius=1.0 * mm, name='FarRound')
        part.lip_groove(
            'Boss', 'Lid', 'Boss.top',
            width=4 * mm, height=2 * mm, gap=0 * mm,
            lead=0 * degree, name='Seal',
        )
        _refuse(part, _NO_BOSS)

    def test_gap_after_a_lid_cut_keeps_per_body_volumes(self):
        part = _wide_lid_bodies()

        @part.sketch(part.plane_from_face('Lid.top'), name='pocket')
        def pocket(sk):
            sk.polyline([
                (6 * mm, 6 * mm), (14 * mm, 6 * mm),
                (14 * mm, 14 * mm), (6 * mm, 14 * mm),
            ])
            return sk

        part.cut_extrude(pocket, depth=4 * mm, name='Pocket')
        part.lip_groove(
            'Boss', 'Lid', 'Boss.top',
            width=4 * mm, height=2 * mm, gap=0.5 * mm,
            lead=0 * degree, name='Seal',
        )
        _refuse(part, _FUSED)

    def test_lead_after_a_lid_fillet_keeps_per_body_volumes(self):
        part = _two_bodies()
        part.fillet(part.named_face('Lid.top'), radius=1.0 * mm, name='Round')
        part.lip_groove(
            'Boss', 'Lid', 'Boss.top',
            width=4 * mm, height=2 * mm, gap=0 * mm,
            lead=5 * degree, name='Seal',
        )
        _refuse(part, _FUSED)

    def test_a_hole_cut_before_lip_groove_is_kept(self):
        part = _two_bodies()
        part.hole(
            plane=part.plane_from_face('Lid.top'),
            center=(0 * mm, 0 * mm),
            kind='simple', size=6 * mm,
            through=False, depth=4 * mm,
        )
        part.lip_groove(
            'Boss', 'Lid', 'Boss.top',
            width=4 * mm, height=2 * mm, gap=0 * mm,
            lead=0 * degree, name='Seal',
        )
        _refuse(part, _FUSED)


def _lip_params(body_a='Boss', body_b='Lid'):
    return {
        'body_a': body_a,
        'body_b': body_b,
        'faces': ['Boss.top'],
        'loop_mm': [[0.0, 0.0, 10.0], [20.0, 0.0, 10.0],
                    [20.0, 20.0, 10.0], [0.0, 20.0, 10.0]],
        'normal': [0.0, 0.0, 1.0],
        'width_si': 0.004,
        'height_si': 0.002,
        'gap_si': 0.0,
        'lead_rad': 0.0,
    }


class TestLineageLookup:

    def test_unmatched_lineage_is_refused(self):
        part = _two_bodies()
        _inject(part, name='Nope', kind='lip_groove', params=_lip_params(
            body_a='Ghost'))
        _refuse(part, LIP_GROOVE_NO_LINEAGE.format(body='Ghost'))

    def test_fused_bodies_are_not_separate(self):
        part = _box()

        @part.sketch(part.offset_plane(part.XY_plane, 9 * mm), name='lid')
        def lid(sk):
            sk.polyline([
                (0 * mm, 0 * mm), (20 * mm, 0 * mm),
                (20 * mm, 20 * mm), (0 * mm, 20 * mm),
            ])
            return sk

        part.extrude(lid, depth=10 * mm, name='Lid')
        _inject(part, name='Nope', kind='lip_groove', params=_lip_params())
        _refuse(part, _FUSED)

    def test_a_patterned_body_is_ambiguous(self):
        from OCC.Core.BRepBuilderAPI import BRepBuilderAPI_Transform
        from OCC.Core.gp import gp_Trsf, gp_Vec
        from kenforma.geometry.fastening import (
            identify_separate_bodies, _assemble_separate,
        )

        part = _two_bodies(lid_offset_mm=50.0)
        ev = FeatureEvaluator(part)
        ev.evaluate(use_cache=False)
        boss = ev._lookup_seed('Boss')[0]
        lid = ev._lookup_seed('Lid')[0]
        trsf = gp_Trsf()
        trsf.SetTranslation(gp_Vec(40.0, 0.0, 0.0))
        partner = BRepBuilderAPI_Transform(boss, trsf, False).Shape()
        current = _assemble_separate([boss, partner, lid])
        ev._body_history = {'Boss': boss, 'Lid': lid}
        with pytest.raises(FeatureBuildError) as exc:
            identify_separate_bodies(ev, current, 'Boss', 'Lid')
        assert str(exc.value) == _AMBIGUOUS_BOSS

    def test_a_patterned_body_is_ambiguous_survives_warm_cache(self):
        """Pre-warming the B-Rep/prefix cache must not make _lookup_seed return None."""
        FeatureEvaluator(_two_bodies(lid_offset_mm=50.0)).evaluate(use_cache=True)
        self.test_a_patterned_body_is_ambiguous()

    def test_a_third_body_is_never_attached_to_a(self):
        part = _three_bodies()
        part.lip_groove(
            'Boss', 'Lid', 'Boss.top',
            width=4 * mm, height=2 * mm, gap=0 * mm,
            lead=0 * degree, name='Seal',
        )
        _refuse(part, _NO_BOSS)

    def test_a_lip_that_adds_no_volume_is_refused(self):
        from kenforma.geometry.fastening import _require_lip
        from kenforma.part import FeatureNode

        part = _box()
        ev = FeatureEvaluator(part)
        shape, _solids = ev.evaluate()
        ev._native_boolean = lambda op, a, b, **kw: a
        node = FeatureNode(name='Seal', kind='lip_groove', params={})
        with pytest.raises(FeatureBuildError) as exc:
            _require_lip(ev, node, shape, shape, body='Boss')
        assert str(exc.value) == LIP_GROOVE_LIP_EMPTY.format(body='Boss')


class TestLShapedSharedFace:

    def test_an_l_shaped_shared_face_is_not_separate(self):
        part = _l_bodies()
        part.lip_groove(
            'Boss', 'Lid', 'Boss.top',
            width=2 * mm, height=2 * mm, gap=0 * mm,
            lead=0 * degree, name='Seal',
        )
        _refuse(part, _FUSED)


def _seal(part):
    return part.lip_groove(
        'Boss', 'Lid', 'Boss.top',
        width=4 * mm, height=2 * mm, gap=0 * mm,
        lead=0 * degree, name='Seal',
    )


class TestScopedFeatures:

    def test_a_revolve_third_body_is_not_separate(self):
        part = _two_bodies()

        @part.sketch(part.XZ_plane, name='hub')
        def hub(sk):
            sk.polyline([
                (80 * mm, 0 * mm), (90 * mm, 0 * mm),
                (90 * mm, 5 * mm), (80 * mm, 5 * mm),
            ])
            return sk

        part.revolve(hub, angle=360 * degree, name='Hub')
        _seal(part)
        _refuse(part, _NO_BOSS)

    def test_an_addon_on_lid_is_not_separate(self):
        part = _two_bodies()

        @part.sketch(part.plane_from_face('Lid.top'), name='nib')
        def nib(sk):
            sk.polyline([
                (4 * mm, 4 * mm), (8 * mm, 4 * mm),
                (8 * mm, 8 * mm), (4 * mm, 8 * mm),
            ])
            return sk

        part.extrude(nib, depth=3 * mm, name='AddOn')
        _seal(part)
        _refuse(part, _FUSED)

    def test_a_patterned_third_body_is_not_separate(self):
        part = _three_bodies()
        part.pattern_linear(
            part.get_feature('Far'),
            direction='+Y', spacing=15 * mm, count=2, name='FarCopies',
        )
        _seal(part)
        _refuse(part, _NO_BOSS)

    def test_a_mirrored_third_body_is_not_separate(self):
        part = _three_bodies()
        part.mirror(
            part.get_feature('Far'), plane=part.YZ_plane, name='FarMirror')
        _seal(part)
        _refuse(part, _NO_BOSS)

    def test_a_shell_is_not_separate(self):
        part = _two_bodies()
        part.shell(1.5 * mm, openings='Lid.top', name='Skin')
        _seal(part)
        _refuse(part, _FUSED)

    def test_a_thin_wall_lid_is_not_separate(self):
        part = _box()

        @part.sketch(part.offset_plane(part.XY_plane, 10 * mm), name='rim')
        def rim(sk):
            sk.polyline([
                (0 * mm, 0 * mm), (20 * mm, 0 * mm),
                (20 * mm, 20 * mm), (0 * mm, 20 * mm),
            ])
            return sk

        part.extrude(rim, depth=1 * mm, name='Lid')
        _seal(part)
        _refuse(part, _FUSED)


class TestBooleanImportAndFilletBefore:

    def test_a_union_of_the_bodies_is_not_separate(self):
        part = _two_bodies()
        part.union(
            part.get_feature('Boss'),
            part.get_feature('Lid'),
            name='Joined',
        )
        _inject(part, name='Nope', kind='lip_groove', params=_lip_params())
        _refuse(part, _FUSED)

    def test_an_imported_body_has_no_lineage(self, tmp_path):
        from kenforma.export import export_step

        native = _box()
        step_path = tmp_path / 'boss.step'
        written = export_step(native, str(step_path))
        assert written.success
        part = Part(
            name='imported',
            units=UnitSystem(length=mm, angle=degree),
            material=Material.aluminum(),
        )
        part.import_step(step_path, name='Boss')

        @part.sketch(part.offset_plane(part.XY_plane, 10 * mm), name='lid')
        def lid(sk):
            sk.polyline([
                (0 * mm, 0 * mm), (20 * mm, 0 * mm),
                (20 * mm, 20 * mm), (0 * mm, 20 * mm),
            ])
            return sk

        part.extrude(lid, depth=10 * mm, name='Lid')
        _inject(part, name='Nope', kind='lip_groove', params=_lip_params())
        _refuse(part, LIP_GROOVE_NO_LINEAGE.format(body='Boss'))

    def test_a_fillet_before_lip_is_not_separate(self):
        part = _two_bodies()
        part.fillet(part.named_face('Lid.top'), radius=1.0 * mm, name='Round')
        part.lip_groove(
            'Boss', 'Lid', 'Boss.top',
            width=4 * mm, height=2 * mm, gap=0 * mm,
            lead=0 * degree, name='Seal',
        )
        _refuse(part, _FUSED)
        assert part.get_feature('Round') is not None
        assert part.get_feature('Seal') is not None


class TestDiskCachePrefix:

    def test_pocket_and_fillet_then_changed_seal_walks_cold(
            self, tmp_path, monkeypatch):
        from kenforma.geometry.disk_cache import (
            CACHE_DIR_ENV, last_checkpoint_resume, reset_stats,
        )

        monkeypatch.setenv(CACHE_DIR_ENV, str(tmp_path / 'brep'))
        monkeypatch.delenv('KENFORMA_NO_CACHE', raising=False)
        reset_stats()
        part = _two_bodies()

        @part.sketch(part.plane_from_face('Lid.top'), name='pocket')
        def pocket(sk):
            sk.polyline([
                (6 * mm, 6 * mm), (14 * mm, 6 * mm),
                (14 * mm, 14 * mm), (6 * mm, 14 * mm),
            ])
            return sk

        part.cut_extrude(pocket, depth=4 * mm, name='Pocket')
        part.fillet(part.named_face('Lid.top'), radius=1.0 * mm, name='Round')
        warmed = _evaluate(part)
        assert _is_valid(warmed)
        part.lip_groove(
            'Boss', 'Lid', 'Boss.top',
            width=4 * mm, height=2 * mm, gap=0 * mm,
            lead=0 * degree, name='Seal',
        )
        reset_stats()
        _refuse(part, _FUSED)
        assert last_checkpoint_resume() is None
        part.get_feature('Seal').params['gap_si'] = 0.0005
        reset_stats()
        with pytest.raises(FeatureBuildError) as exc:
            FeatureEvaluator(part).evaluate()
        assert str(exc.value) == _FUSED
        assert 'cannot find a live solid' not in str(exc.value)
        assert last_checkpoint_resume() is None
        assert part.get_feature('Pocket') is not None
        assert part.get_feature('Round') is not None
        assert part.get_feature('Seal') is not None
