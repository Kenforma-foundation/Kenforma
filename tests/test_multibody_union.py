"""
tests/test_multibody_union.py
=============================
``Part.union(..., merge=False)`` keeps separate solids.

``merge=True`` is still ``BRepAlgoAPI_Fuse`` (overlap removed).
``merge=False`` builds a ``TopoDS_Compound`` with no fuse: volume
is the operand sum, overlapping material is not removed, and STEP
writes one solid per operand. ``params['merge']`` is the existing
key; the feature kind stays ``union``.

What is in this slice
---------------------
* Two disjoint 10 mm cubes → 2 solids, 2000 mm³.
* A 5 mm-overlap pair → 2 solids, 2000 mm³ (overlap kept).
* ``merge=True`` of that pair is still 1500 mm³.
* STEP round-trip: 2 solids, 2000 ± 1e-3 mm³.
* Save/load keeps ``merge is False``; ``to_dict`` keys unchanged.
* Every follow-on feature after ``merge=False`` raises
  ``FeatureBuildError`` with ``multi-body union`` (one central
  guard: additive, cut/hollow, pattern/mirror, face ops,
  Difference / Intersection / ``merge=True`` union).
* The tracker is one assignment per feature (O(n) walk) and
  resets on every kind, not only booleans.
* ``_compound_shapes`` refuses a None or single operand.
* Fewer than two bodies still raises the existing ``ValueError``.

What is not
-----------
* Bodies panel / per-body colour or material / a body-select API.
* ``smooth_union``.
* A new feature kind or a new format key.
"""

from __future__ import annotations

import pickle

import pytest

from kenforma.part import FeatureNode, Material, Part
from kenforma.units import UnitSystem, degree, mm

#: Every solid-mutating kind ``_apply_feature_kind`` dispatches.
#: Sketches / helix / polyline_path never reach the guard.
_FOLLOW_ON_KINDS = (
    'extrude', 'cut_extrude', 'revolve', 'sweep', 'loft',
    'fillet', 'chamfer', 'shell', 'rib', 'thicken',
    'offset_face', 'delete_face', 'move_face', 'rotate_face',
    'draft',
    'pattern_linear', 'pattern_circular', 'mirror',
    'difference', 'intersection',
    'import_step', 'import_iges',
    'smooth_union',
)


_CUBE_MM = 10.0
_CUBE_MM3 = _CUBE_MM ** 3
_PAIR_MM3 = 2.0 * _CUBE_MM3
_OVERLAP_MM = 5.0
_FUSED_OVERLAP_MM3 = _PAIR_MM3 - (_OVERLAP_MM * _CUBE_MM * _CUBE_MM)


def _part(name='multibody'):
    return Part(
        units=UnitSystem(length=mm, angle=degree),
        name=name,
        material=Material.aluminum(),
    )


def _cube(part, name, origin, size=_CUBE_MM, depth=_CUBE_MM):
    ox, oy = origin

    @part.sketch(part.XY_plane, name=f'{name}_sk')
    def box(sk):
        sk.polyline([
            (ox * mm, oy * mm),
            ((ox + size) * mm, oy * mm),
            ((ox + size) * mm, (oy + size) * mm),
            (ox * mm, (oy + size) * mm),
        ])
        return sk

    return part.extrude(box, depth=depth * mm, name=name)


def _pair(*, merge, origin_b, name='multibody'):
    part = _part(name)
    a = _cube(part, 'A', (0.0, 0.0))
    b = _cube(part, 'B', origin_b)
    part.union(a, b, merge=merge, name='Join')
    return part


def disjoint_pair(*, merge=False):
    return _pair(merge=merge, origin_b=(20.0, 0.0), name='disjoint')


def overlap_pair(*, merge=False):
    return _pair(merge=merge, origin_b=(_OVERLAP_MM, 0.0), name='overlap')


# ── API, no OpenCASCADE ──────────────────────────────────────────────────────


class TestUnionMergeFalseApi:

    def test_fewer_than_two_bodies_raises_the_existing_error(self):
        part = _part()
        a = _cube(part, 'A', (0.0, 0.0))
        with pytest.raises(ValueError, match='at least two solid bodies'):
            part.union(a, name='Bad')

    def test_merge_false_keeps_the_existing_param_keys(self):
        merged = disjoint_pair(merge=True)
        split = disjoint_pair(merge=False)
        true_node = merged._feature_index['Join']
        false_node = split._feature_index['Join']
        assert false_node.params['merge'] is False
        assert true_node.params['merge'] is True
        assert set(false_node.params) == set(true_node.params) == {
            'bodies', 'merge',
        }
        assert set(false_node.to_dict()) == set(true_node.to_dict())
        assert set(split.to_dict()) == set(merged.to_dict())
        assert set(false_node.to_dict()['params']) == set(
            true_node.to_dict()['params'])

    def test_pickle_round_trip_keeps_merge_false(self):
        part = disjoint_pair(merge=False)
        loaded = pickle.loads(pickle.dumps(part))
        node = loaded._feature_index['Join']
        assert node.kind == 'union'
        assert node.params['merge'] is False
        assert node.params['bodies'] == ['A', 'B']
        assert set(node.params) == {'bodies', 'merge'}
        assert set(node.to_dict()) == set(
            part._feature_index['Join'].to_dict())

    def test_evaluator_compounds_without_the_old_refusal(self):
        from kenforma.geometry.format_spec import step_export_source

        source = step_export_source()
        assert 'def _compound_union(' in source
        assert 'def _note_applied_feature(' in source
        assert "params.get('merge') is False" in source
        assert '_require_not_multibody_union' in source
        assert '_SINGLE_SOLID_FEATURE_KINDS' not in source
        assert '_accumulator_is_multibody_union' not in source
        assert 'This slice builds one fused solid' not in source
        assert 'multi-body union (merge=False)' in source
        assert 'a None or single ' in source
        assert 'silently dropped' in source

    def test_tracker_resets_on_every_feature_not_only_booleans(self):
        from kenforma.export.step import FeatureEvaluator

        ev = FeatureEvaluator.__new__(FeatureEvaluator)
        ev._multibody_union = True
        ev._note_applied_feature(FeatureNode(
            name='Pad', kind='extrude', params={}))
        assert ev._multibody_union is False
        ev._note_applied_feature(FeatureNode(
            name='Join', kind='union', params={'merge': False}))
        assert ev._multibody_union is True
        ev._note_applied_feature(FeatureNode(
            name='Fuse', kind='union', params={'merge': True}))
        assert ev._multibody_union is False
        ev._note_applied_feature(FeatureNode(
            name='Join', kind='union', params={'merge': False}))
        ev._note_applied_feature(FeatureNode(
            name='Meet', kind='intersection', params={}))
        assert ev._multibody_union is False
        ev._note_applied_feature(FeatureNode(
            name='Join', kind='union', params={'merge': False}))
        ev._note_applied_feature(FeatureNode(
            name='Round', kind='fillet', params={}))
        assert ev._multibody_union is False

    def test_compound_shapes_refuses_none_or_a_single_operand(self):
        from kenforma.export.step import FeatureBuildError, FeatureEvaluator

        with pytest.raises(FeatureBuildError, match='None or single'):
            FeatureEvaluator._compound_shapes([])
        with pytest.raises(FeatureBuildError, match='None or single'):
            FeatureEvaluator._compound_shapes([object()])
        with pytest.raises(FeatureBuildError, match='None or single'):
            FeatureEvaluator._compound_shapes([None, object()])
        with pytest.raises(FeatureBuildError, match='None or single'):
            FeatureEvaluator._compound_shapes([object(), None])


# ── Against the solid OpenCASCADE actually builds ────────────────────────────


@pytest.mark.occ
class TestUnionMergeFalseBuilds:

    def setup_method(self):
        pytest.importorskip(
            'OCC.Core', reason='pythonocc-core required for STEP evaluate')

    def _evaluate(self, part):
        from kenforma.export.step import FeatureEvaluator

        compound, solids = FeatureEvaluator(part).evaluate()
        return compound, solids

    def _n_solids(self, shape):
        from kenforma.export.step import FeatureEvaluator

        return FeatureEvaluator._imported_shape_solid_count(shape)

    def _volume(self, shape):
        from OCC.Core.BRepGProp import brepgprop
        from OCC.Core.GProp import GProp_GProps

        props = GProp_GProps()
        brepgprop.VolumeProperties(shape, props)
        return float(props.Mass())

    def _body(self, part):
        _compound, solids = self._evaluate(part)
        assert len(solids) == 1
        return solids[0]

    def test_disjoint_cubes_are_two_solids_and_the_sum(self):
        solid = self._body(disjoint_pair(merge=False))
        assert self._n_solids(solid) == 2
        assert self._volume(solid) == pytest.approx(_PAIR_MM3, abs=1e-3)

    def test_overlap_pair_keeps_two_solids_and_the_sum(self):
        solid = self._body(overlap_pair(merge=False))
        assert self._n_solids(solid) == 2
        assert self._volume(solid) == pytest.approx(_PAIR_MM3, abs=1e-3)

    def test_merge_true_overlap_is_still_the_fused_volume(self):
        solid = self._body(overlap_pair(merge=True))
        assert self._n_solids(solid) == 1
        assert self._volume(solid) == pytest.approx(
            _FUSED_OVERLAP_MM3, abs=1e-3)

    def test_step_round_trip_writes_two_solids(self, tmp_path):
        from kenforma.export.step import export_step
        from kenforma.geometry.step_import import read_step_compound

        part = disjoint_pair(merge=False)
        path = tmp_path / 'multibody.step'
        result = export_step(part, path)
        assert result.success, result.errors
        assert path.exists() and path.stat().st_size > 0
        reread, _n = read_step_compound(path)
        assert self._n_solids(reread) == 2
        assert self._volume(reread) == pytest.approx(_PAIR_MM3, abs=1e-3)

    def _refuse(self, part, kind):
        from kenforma.export.step import FeatureBuildError, FeatureEvaluator

        with pytest.raises(FeatureBuildError, match='multi-body union') as caught:
            FeatureEvaluator(part).evaluate()
        message = str(caught.value)
        assert kind in message
        assert 'needs one solid' in message
        assert 'merge=False' in message
        assert 'Use merge=True' in message
        return message

    def test_fillet_on_multibody_raises(self):
        part = disjoint_pair(merge=False)
        part.fillet(part.named_face('A.top'), radius=1.0 * mm, name='Round')
        self._refuse(part, 'fillet')

    @pytest.mark.parametrize('kind', _FOLLOW_ON_KINDS)
    def test_every_follow_on_kind_is_refused(self, kind):
        part = disjoint_pair(merge=False)
        part._register_feature(FeatureNode(
            name='Follow', kind=kind, params={}))
        self._refuse(part, kind)

    def test_merge_true_union_of_the_compound_is_refused(self):
        part = disjoint_pair(merge=False)
        part.union(
            part._feature_index['Join'], part._feature_index['A'],
            merge=True, name='Fuse')
        self._refuse(part, 'union')

    def test_a_second_merge_false_union_is_refused(self):
        part = disjoint_pair(merge=False)
        part.union(
            part._feature_index['Join'], part._feature_index['A'],
            merge=False, name='Again')
        self._refuse(part, 'union')

    def test_intersection_of_the_compound_is_refused(self):
        part = disjoint_pair(merge=False)
        part.intersection(
            part._feature_index['Join'], part._feature_index['B'],
            name='Meet')
        self._refuse(part, 'intersection')

    def test_additive_extrude_does_not_silently_fuse(self):
        part = disjoint_pair(merge=False)
        _cube(part, 'C', (40.0, 0.0))
        self._refuse(part, 'extrude')

    def test_cut_extrude_on_the_compound_is_refused(self):
        part = disjoint_pair(merge=False)

        @part.sketch(part.XY_plane, name='cut_sk')
        def cut_sk(sk):
            sk.polyline([
                (1.0 * mm, 1.0 * mm), (3.0 * mm, 1.0 * mm),
                (3.0 * mm, 3.0 * mm), (1.0 * mm, 3.0 * mm),
            ])
            return sk

        part.cut_extrude(cut_sk, depth=10.0 * mm, name='Hole')
        self._refuse(part, 'cut_extrude')

    def test_pattern_and_mirror_are_refused(self):
        part = disjoint_pair(merge=False)
        seed = part._feature_index['A']
        part.pattern_linear(
            seed, direction='+X', spacing=20.0 * mm, count=2, name='Pat')
        self._refuse(part, 'pattern_linear')

        part = disjoint_pair(merge=False)
        part.mirror(
            part._feature_index['A'], plane=part.YZ_plane, name='Mir')
        self._refuse(part, 'mirror')
