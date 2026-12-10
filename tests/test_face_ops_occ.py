"""
tests/test_face_ops_occ.py
==========================
B-rep for ``Part.thicken``, ``Part.offset_face``, and
``Part.delete_face``: closed valid solids and analytic volumes.

Requires pythonocc-core.

Run with:
    pytest tests/test_face_ops_occ.py -v
"""

from __future__ import annotations

import pytest


pytestmark = pytest.mark.occ

pytest.importorskip('OCC.Core', reason='pythonocc-core required for face-ops B-rep')


from kenforma.export.step import FeatureBuildError, FeatureEvaluator
from kenforma.part import FeatureNode, Material, Part
from kenforma.part.face_ops import (
    DELETE_WOULD_OPEN, FACE_THICKEN_OUTWARD_ONLY, NO_BODY_THICKEN_FACE,
    NOT_PLANAR, OFFSET_UNCHANGED, THICKEN_UNCHANGED,
)
from kenforma.units import UnitSystem, degree, mm


_BOX_MM = 10.0
_BOX_MM3 = _BOX_MM ** 3
_SLAB_MM = 2.0
_SLAB_MM3 = _BOX_MM * _BOX_MM * _SLAB_MM
_CHAMFER_MM = 1.0
# 45° chamfer on one 10 mm edge: triangular prism 0.5 * 1 * 1 * 10.
_CHAMFER_MM3 = 0.5 * _CHAMFER_MM * _CHAMFER_MM * _BOX_MM


def _box(*, thicken=None, offset=None, chamfer=False, delete_chamfer=False):
    part = Part(
        name='block',
        units=UnitSystem(length=mm, angle=degree),
        material=Material.aluminum(),
    )

    @part.sketch(part.XY_plane, name='outline')
    def outline(sk):
        sk.polyline([
            (0 * mm, 0 * mm), (10 * mm, 0 * mm),
            (10 * mm, 10 * mm), (0 * mm, 10 * mm),
        ])
        return sk

    part.extrude(outline, depth=10 * mm, name='Boss')
    if chamfer:
        part.chamfer('Boss.top.edge_0', distance=1 * mm, name='TopChamfer')
    if delete_chamfer:
        ids = [
            face.identifier for face in part.named_faces()
            if '.chamfer' in face.identifier
        ]
        assert ids, 'chamfer did not name a face to delete'
        part.delete_face(ids, name='Unchamfer')
    if thicken == 'sketch':
        @part.sketch(part.XY_plane, name='sheet')
        def sheet(sk):
            sk.polyline([
                (20 * mm, 0 * mm), (30 * mm, 0 * mm),
                (30 * mm, 10 * mm), (20 * mm, 10 * mm),
            ])
            return sk

        part.thicken(sheet, 2 * mm, name='Plate')
    elif thicken == 'face':
        part.thicken('Boss.top', 2 * mm, name='Coat')
    if offset is not None:
        part.offset_face('Boss.top', offset * mm, name='Raise')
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


def _bbox(shape):
    from OCC.Core.Bnd import Bnd_Box
    from OCC.Core.BRepBndLib import brepbndlib

    box = Bnd_Box()
    brepbndlib.Add(shape, box)
    return box.Get()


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


def _evaluate(part):
    shape, _solids = FeatureEvaluator(part).evaluate()
    assert shape is not None
    return shape


def _sheet(*, side='one', thickness=2.0, thickness2=None, flip=False,
           name='Plate'):
    """A lone 10×10 mm sheet thickened into a slab."""
    part = Part(
        name='sheet',
        units=UnitSystem(length=mm, angle=degree),
        material=Material.aluminum(),
    )

    @part.sketch(part.XY_plane, name='sheet')
    def sheet(sk):
        sk.polyline([
            (0 * mm, 0 * mm), (10 * mm, 0 * mm),
            (10 * mm, 10 * mm), (0 * mm, 10 * mm),
        ])
        return sk

    kwargs = {'side': side, 'name': name, 'flip': flip}
    if thickness2 is not None:
        kwargs['thickness2'] = thickness2 * mm
    part.thicken(sheet, thickness * mm, **kwargs)
    return part


def _inject(part, *, name, kind, params):
    """Register a face-op node without the authoring guards."""
    return part._register_feature(FeatureNode(
        name=name, kind=kind, params=params))


class TestThickenBrep:

    def test_box_without_thicken_has_the_analytic_volume(self):
        shape = _evaluate(_box())
        assert _volume(shape) == pytest.approx(_BOX_MM3, abs=1e-3)

    def test_sketch_thicken_is_a_closed_valid_solid(self):
        shape = _evaluate(_box(thicken='sketch'))
        assert _is_valid(shape)
        assert _is_closed(shape)

    def test_sketch_thicken_adds_the_plate_volume(self):
        bare = _evaluate(_box())
        plated = _evaluate(_box(thicken='sketch'))
        delta = _volume(plated) - _volume(bare)
        assert delta == pytest.approx(_SLAB_MM3, abs=1e-2)
        assert _volume(plated) == pytest.approx(
            _BOX_MM3 + _SLAB_MM3, abs=1e-2)

    def test_face_thicken_is_a_closed_valid_solid(self):
        shape = _evaluate(_box(thicken='face'))
        assert _is_valid(shape)
        assert _is_closed(shape)

    def test_face_thicken_adds_the_slab_volume(self):
        bare = _evaluate(_box())
        coated = _evaluate(_box(thicken='face'))
        delta = _volume(coated) - _volume(bare)
        assert delta == pytest.approx(_SLAB_MM3, abs=1e-1)
        assert _volume(coated) == pytest.approx(
            _BOX_MM3 + _SLAB_MM3, abs=1e-1)

    def test_sketch_midplane_has_the_analytic_volume(self):
        # Midplane: total T, split T/2 each side. A 10×10 sheet at T=2
        # is the same 200 mm³ slab as one-side T=2. z ∈ [−1, 1].
        part = _sheet(side='midplane', thickness=2.0)
        shape = _evaluate(part)
        assert _is_valid(shape)
        assert _is_closed(shape)
        assert _volume(shape) == pytest.approx(_SLAB_MM3, abs=1e-2)
        xmin, ymin, zmin, xmax, ymax, zmax = _bbox(shape)
        assert zmin == pytest.approx(-1.0, abs=1e-2)
        assert zmax == pytest.approx(1.0, abs=1e-2)
        assert xmin == pytest.approx(0.0, abs=1e-2)
        assert xmax == pytest.approx(10.0, abs=1e-2)

    def test_sketch_both_defaults_t2_to_t(self):
        # Both with T2 defaulting to T: T + T = 2T. 10×10 at T=2 is 400.
        # z ∈ [−2, 2].
        part = _sheet(side='both', thickness=2.0)
        shape = _evaluate(part)
        assert _is_valid(shape)
        assert _is_closed(shape)
        assert _volume(shape) == pytest.approx(2.0 * _SLAB_MM3, abs=1e-2)
        _xmin, _ymin, zmin, _xmax, _ymax, zmax = _bbox(shape)
        assert zmin == pytest.approx(-2.0, abs=1e-2)
        assert zmax == pytest.approx(2.0, abs=1e-2)

    def test_sketch_both_takes_t_and_t2(self):
        # Both T=2 first side, T2=3 second: 10×10×5 = 500 mm³.
        # z ∈ [−3, 2].
        part = _sheet(side='both', thickness=2.0, thickness2=3.0)
        shape = _evaluate(part)
        assert _is_valid(shape)
        assert _is_closed(shape)
        assert _volume(shape) == pytest.approx(500.0, abs=1e-2)
        _xmin, _ymin, zmin, _xmax, _ymax, zmax = _bbox(shape)
        assert zmin == pytest.approx(-3.0, abs=1e-2)
        assert zmax == pytest.approx(2.0, abs=1e-2)

    def test_sketch_both_flip_swaps_the_throws(self):
        # Flip swaps T and T2: z ∈ [−2, 3].
        part = _sheet(side='both', thickness=2.0, thickness2=3.0, flip=True)
        shape = _evaluate(part)
        assert _is_valid(shape)
        assert _is_closed(shape)
        assert _volume(shape) == pytest.approx(500.0, abs=1e-2)
        _xmin, _ymin, zmin, _xmax, _ymax, zmax = _bbox(shape)
        assert zmin == pytest.approx(-2.0, abs=1e-2)
        assert zmax == pytest.approx(3.0, abs=1e-2)

    def test_sketch_one_side_flip_grows_against_the_normal(self):
        part = _sheet(side='one', thickness=2.0, flip=True)
        shape = _evaluate(part)
        assert _volume(shape) == pytest.approx(_SLAB_MM3, abs=1e-2)
        _xmin, _ymin, zmin, _xmax, _ymax, zmax = _bbox(shape)
        assert zmin == pytest.approx(-2.0, abs=1e-2)
        assert zmax == pytest.approx(0.0, abs=1e-2)

    def test_a_nonplanar_face_is_a_clear_error(self):
        part = Part(
            name='disc',
            units=UnitSystem(length=mm, angle=degree),
            material=Material.aluminum(),
        )

        @part.sketch(part.XY_plane, name='disc')
        def disc(sk):
            o = sk.point(0 * mm, 0 * mm, name='O')
            sk.circle(o, radius=5 * mm, name='outer')
            return sk

        part.extrude(disc, depth=10 * mm, name='Boss')
        part.thicken('Boss.lateral', 1 * mm, name='Coat')
        with pytest.raises(FeatureBuildError, match='planar'):
            FeatureEvaluator(part).evaluate()
        assert 'planar' in NOT_PLANAR

    def test_flip_on_a_solid_face_is_refused_at_build(self):
        part = _box()
        _inject(part, name='Inward', kind='thicken', params={
            'faces': ['Boss.top'],
            'thickness_si': 0.002,
            'side': 'one',
            'flip': True,
        })
        with pytest.raises(FeatureBuildError, match='only adds outward') as exc:
            FeatureEvaluator(part).evaluate()
        assert str(exc.value) == FACE_THICKEN_OUTWARD_ONLY.format(
            name='Inward')

    def test_midplane_on_a_solid_face_is_refused_at_build(self):
        part = _box()
        _inject(part, name='Mid', kind='thicken', params={
            'faces': ['Boss.top'],
            'thickness_si': 0.002,
            'side': 'midplane',
            'flip': False,
        })
        with pytest.raises(FeatureBuildError, match='only adds outward'):
            FeatureEvaluator(part).evaluate()

    def test_both_on_a_solid_face_is_refused_at_build(self):
        part = _box()
        _inject(part, name='Both', kind='thicken', params={
            'faces': ['Boss.top'],
            'thickness_si': 0.002,
            'side': 'both',
            'flip': False,
            'thickness2_si': 0.002,
        })
        with pytest.raises(FeatureBuildError, match='only adds outward'):
            FeatureEvaluator(part).evaluate()

    def test_a_face_thicken_without_a_body_is_a_clear_error(self):
        part = Part(
            name='empty',
            units=UnitSystem(length=mm, angle=degree),
            material=Material.aluminum(),
        )
        _inject(part, name='Coat', kind='thicken', params={
            'faces': ['Ghost.top'],
            'thickness_si': 0.002,
            'side': 'one',
            'flip': False,
        })
        with pytest.raises(FeatureBuildError, match='existing solid') as exc:
            FeatureEvaluator(part).evaluate()
        assert str(exc.value) == NO_BODY_THICKEN_FACE.format(name='Coat')
        assert NO_BODY_THICKEN_FACE == (
            "'{name}': thicken of a face needs an existing solid. "
            "Add a pad or imported body first, or thicken a sketch.")

    def test_an_unchanged_face_thicken_is_a_clear_error(self):
        # Zero-length inward slab fused with the host is a no-op.
        part = _box()
        _inject(part, name='Noop', kind='thicken', params={
            'faces': ['Boss.top'],
            'thickness_si': 1e-15,
            'side': 'one',
            'flip': False,
        })
        with pytest.raises(FeatureBuildError) as exc:
            FeatureEvaluator(part).evaluate()
        text = str(exc.value)
        assert 'unchanged' in text or 'zero' in text or 'positive' in text
        assert THICKEN_UNCHANGED


class TestOffsetFaceBrep:

    def test_outward_offset_adds_the_slab_volume(self):
        bare = _evaluate(_box())
        raised = _evaluate(_box(offset=2.0))
        assert _is_valid(raised)
        assert _is_closed(raised)
        delta = _volume(raised) - _volume(bare)
        assert delta == pytest.approx(_SLAB_MM3, abs=1e-1)
        assert _volume(raised) == pytest.approx(
            _BOX_MM3 + _SLAB_MM3, abs=1e-1)

    def test_inward_offset_removes_the_slab_volume(self):
        bare = _evaluate(_box())
        inset = _evaluate(_box(offset=-2.0))
        assert _is_valid(inset)
        assert _is_closed(inset)
        delta = _volume(bare) - _volume(inset)
        assert delta == pytest.approx(_SLAB_MM3, abs=1e-1)
        assert _volume(inset) == pytest.approx(
            _BOX_MM3 - _SLAB_MM3, abs=1e-1)

    def test_a_nonplanar_offset_is_a_clear_error(self):
        part = Part(
            name='disc',
            units=UnitSystem(length=mm, angle=degree),
            material=Material.aluminum(),
        )

        @part.sketch(part.XY_plane, name='disc')
        def disc(sk):
            o = sk.point(0 * mm, 0 * mm, name='O')
            sk.circle(o, radius=5 * mm, name='outer')
            return sk

        part.extrude(disc, depth=10 * mm, name='Boss')
        part.offset_face('Boss.lateral', 1 * mm, name='Grow')
        with pytest.raises(FeatureBuildError, match='planar'):
            FeatureEvaluator(part).evaluate()

    def test_an_unchanged_offset_is_a_clear_error(self):
        part = _box()
        _inject(part, name='Raise', kind='offset_face', params={
            'faces': ['Boss.top'],
            'distance_si': -1e-12,
        })
        with pytest.raises(FeatureBuildError, match='unchanged') as exc:
            FeatureEvaluator(part).evaluate()
        assert 'unchanged' in OFFSET_UNCHANGED
        assert 'Raise' in str(exc.value)

    def test_a_collapse_offset_is_a_clear_error(self):
        part = _box()
        part.offset_face('Boss.top', -10 * mm, name='Collapse')
        with pytest.raises(FeatureBuildError):
            FeatureEvaluator(part).evaluate()


class TestDeleteFaceBrep:

    def test_chamfer_then_delete_restores_the_box_volume(self):
        bare = _evaluate(_box())
        chamfered = _evaluate(_box(chamfer=True))
        restored = _evaluate(_box(chamfer=True, delete_chamfer=True))
        assert _volume(chamfered) == pytest.approx(
            _BOX_MM3 - _CHAMFER_MM3, abs=1e-2)
        assert _is_valid(restored)
        assert _is_closed(restored)
        assert _volume(restored) == pytest.approx(_volume(bare), abs=1e-2)
        assert _volume(restored) == pytest.approx(_BOX_MM3, abs=1e-2)

    def test_deleting_a_box_face_without_heal_is_a_clear_error(self):
        # Hard refuse in this slice. Fill-then-refuse is a follow-up.
        part = _box()
        part.delete_face('Boss.top', name='Open')
        with pytest.raises(FeatureBuildError) as exc:
            FeatureEvaluator(part).evaluate()
        assert str(exc.value) == DELETE_WOULD_OPEN.format(face='Boss.top')
        assert DELETE_WOULD_OPEN.format(face='Boss.top') == (
            'Deleting Boss.top would open the body; Delete Face only '
            'removes faces its neighbours can close over — use Shell '
            'to open a face.')

    def test_deleting_a_box_side_without_heal_is_a_clear_error(self):
        part = _box()
        part.delete_face('Boss.side_0', name='Open')
        with pytest.raises(FeatureBuildError) as exc:
            FeatureEvaluator(part).evaluate()
        assert str(exc.value) == DELETE_WOULD_OPEN.format(face='Boss.side_0')

    def test_deleting_an_unknown_face_at_build_is_a_clear_error(self):
        part = _box()
        _inject(part, name='Open', kind='delete_face', params={
            'faces': ['NoSuch.top'],
        })
        with pytest.raises(FeatureBuildError, match='NoSuch'):
            FeatureEvaluator(part).evaluate()

    def test_deleting_an_inactive_face_at_build_is_a_clear_error(self):
        part = _box()
        part.thicken('Boss.top', 2 * mm, name='Coat')
        _inject(part, name='Open', kind='delete_face', params={
            'faces': ['Boss.top'],
        })
        with pytest.raises(FeatureBuildError):
            FeatureEvaluator(part).evaluate()
