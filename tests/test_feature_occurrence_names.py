"""Occurrence-keyed feature names: faces, auto-names, warnings, scanner.

Unique names are unchanged. A repeated name stays legal. The first
occurrence keeps the public face names it has always had
(``Rib.top``); a later one is ``Rib.occ_k.role``. ``_auto_name``
skips a name a feature or a sketch already holds. ``check()`` and
the warning raised while the part is built name every feature that
shares the name. Nothing here refuses the duplicate.
"""

from __future__ import annotations

import copy
import os
import pickle
import subprocess
import sys
import warnings
from pathlib import Path

import pytest

from kenforma.part import Material, Part
from kenforma.part.feature_names import (
    AmbiguousFeatureName,
    DuplicateFeatureNameWarning,
)
from kenforma.units import UnitSystem, degree, mm

_SCANNER = Path(__file__).resolve().parents[1] / 'scripts' / 'scan_duplicate_feature_names.py'

_HIDER = r'''
import sys
class _Hide:
    def find_spec(self, fullname, path, target=None):
        root = fullname.split(".", 1)[0]
        if root in ("OCC", "kenforma"):
            raise ImportError("hidden: " + fullname)
        return None
sys.meta_path.insert(0, _Hide())
import runpy
script = sys.argv[1]
sys.argv = [script, *sys.argv[2:]]
raise SystemExit(runpy.run_path(script, run_name="__main__"))
'''


def _units():
    return UnitSystem(length=mm, angle=degree)


def _pad(part, name, origin, depth, feature_name=None):
    x0, y0 = origin

    @part.sketch(part.XY_plane, name=name)
    def profile(sk, x0=x0, y0=y0):
        sk.polyline([
            (x0 * mm, y0 * mm),
            ((x0 + 10) * mm, y0 * mm),
            ((x0 + 10) * mm, (y0 + 10) * mm),
            (x0 * mm, (y0 + 10) * mm),
        ])
        return sk

    kwargs = {}
    if feature_name is not None:
        kwargs['name'] = feature_name
    return part.extrude(profile, depth=depth * mm, **kwargs)


def _ribs():
    part = Part(units=_units(), name='ribs', material=Material.aluminum())
    nodes = [
        _pad(part, f'Sk{i}', (20.0 * i, 0.0), depth, 'Rib')
        for i, depth in enumerate((5, 20, 1))
    ]
    return part, nodes


class TestThreeRibsRegisterEighteenFaces:

    def test_eighteen_named_faces(self):
        part, _nodes = _ribs()
        ids = [f.identifier for f in part.named_faces()]
        assert len(ids) == 18
        roles = ('top', 'bottom', 'side_0', 'side_1', 'side_2', 'side_3')
        expected = set()
        for stem in ('Rib', 'Rib.occ_2', 'Rib.occ_3'):
            expected.update(f'{stem}.{role}' for role in roles)
        assert set(ids) == expected
        assert 'Rib.occ_1.top' not in expected

    def test_created_by_stays_the_feature_name(self):
        part, _nodes = _ribs()
        faces = part.named_faces()
        assert {f.created_by for f in faces} == {'Rib'}

    def test_the_first_occurrence_keeps_the_bare_name(self):
        part, nodes = _ribs()
        assert part._feature_index[
            part._features.index(nodes[0])].params['depth_si'] == pytest.approx(0.005)
        first = part.named_face('Rib.top')
        assert first.identifier == 'Rib.top'
        assert first.created_by == 'Rib'


class TestAutoNameSkipsTakenNames:

    def test_explicit_boss1_then_unnamed_extrude_is_boss2(self):
        part = Part(units=_units(), name='auto', material=Material.aluminum())
        _pad(part, 'A', (0.0, 0.0), 5, 'Boss1')
        second = _pad(part, 'B', (20.0, 0.0), 10, None)
        assert second.name == 'Boss2'
        assert [f.name for f in part._features if f.kind != 'sketch'] == [
            'Boss1', 'Boss2']

    def test_a_sketch_named_boss1_is_skipped_too(self):
        part = Part(units=_units(), name='auto', material=Material.aluminum())
        node = _pad(part, 'Boss1', (0.0, 0.0), 5, None)
        assert node.name == 'Boss2'

    def test_nothing_taken_is_still_boss1_then_boss2(self):
        part = Part(units=_units(), name='seq', material=Material.aluminum())
        first = _pad(part, 'A', (0.0, 0.0), 5, None)
        second = _pad(part, 'B', (20.0, 0.0), 5, None)
        assert [first.name, second.name] == ['Boss1', 'Boss2']


class TestNextAutoNameAgreesWithABareCall:
    """``next_auto_name`` / ``predict_auto_names`` are the only rule.

    The rename UI calls ``predict_auto_names``. A bare call's
    predicted name and the
    name ``Part`` actually registers are the same string, including
    when an explicit name occupies the next counter slot.
    """

    def test_fillet_boss_and_cut_and_an_occupied_slot(self):
        from kenforma.part.feature_names import (
            next_auto_name,
            predict_auto_names,
            proposed_name_clash,
        )

        part = Part(units=_units(), name='agree', material=Material.aluminum())
        _pad(part, 'HostSk', (0.0, 0.0), 10, 'Host')

        assert predict_auto_names('Fillet', [False, False], ()) == [
            'Fillet1', 'Fillet2']
        assert next_auto_name(part, 'fillet') == 'Fillet1'
        assert next_auto_name(part, 'Fillet') == 'Fillet1'
        first = part.fillet('Host.top', radius=1 * mm)
        assert first.name == 'Fillet1'
        assert next_auto_name(part, 'fillet') == 'Fillet2'
        second = part.fillet('Host.side_0', radius=1 * mm)
        assert second.name == 'Fillet2'
        # Predicting does not consume the counter.
        assert next_auto_name(part, 'fillet') == 'Fillet3'

        # Boss and Cut are the two counters ``_extrude_calls`` splits.
        assert predict_auto_names('Boss', [False], ()) == ['Boss1']
        assert predict_auto_names('Cut', [False], ()) == ['Cut1']
        assert next_auto_name(part, 'extrude') == 'Boss1'
        assert next_auto_name(part, 'cut_extrude') == 'Cut1'
        boss = _pad(part, 'BossSk', (30.0, 0.0), 5, None)
        assert boss.name == 'Boss1'

        @part.sketch(part.XY_plane, name='CutSk')
        def cut_sk(sk):
            sk.polyline([
                (2 * mm, 2 * mm), (6 * mm, 2 * mm),
                (6 * mm, 6 * mm), (2 * mm, 6 * mm),
            ])
            return sk

        assert next_auto_name(part, 'cut_extrude') == 'Cut1'
        cut = part.cut_extrude(cut_sk, depth=2 * mm)
        assert cut.name == 'Cut1'
        assert next_auto_name(part, 'extrude') == 'Boss2'
        assert next_auto_name(part, 'cut_extrude') == 'Cut2'

        # An explicit Boss1 occupies the slot the bare call would
        # have taken. ``name=`` does not increment; the skip does.
        occupied = Part(units=_units(), name='occ', material=Material.aluminum())
        assert predict_auto_names('Boss', [True, False], {'Boss1'}) == ['Boss2']
        _pad(occupied, 'A', (0.0, 0.0), 5, 'Boss1')
        assert next_auto_name(occupied, 'extrude') == 'Boss2'
        assert next_auto_name(occupied, 'extrude') == 'Boss2'
        bare = _pad(occupied, 'B', (20.0, 0.0), 5, None)
        assert bare.name == 'Boss2'
        assert proposed_name_clash(['Boss1', 'Boss2'], 'Boss1') == (
            "A feature named 'Boss1' already exists in this part."
        )
        assert proposed_name_clash(['Boss1'], 'Boss1', current='Boss1') is None


class TestDuplicateNamesWarnAndDoNotRefuse:

    def test_check_names_both_features_and_their_positions(self):
        part, _nodes = _ribs()
        # 1-based, features only. The sketches between the ribs
        # are not rows, so the three extrudes are 1, 2 and 3.
        message = (
            "A feature named 'Rib' already exists in this part. "
            "It is position 1 (extrude 'Rib'), "
            "position 2 (extrude 'Rib'), and "
            "position 3 (extrude 'Rib')."
        )
        assert part.check()[0] == message

    def test_building_warns_and_does_not_raise(self):
        part = Part(units=_units(), name='warn', material=Material.aluminum())
        with warnings.catch_warnings(record=True) as caught:
            warnings.simplefilter('always', DuplicateFeatureNameWarning)
            first = _pad(part, 'A', (0.0, 0.0), 5, 'Rib')
            second = _pad(part, 'B', (20.0, 0.0), 20, 'Rib')
        assert [first.name, second.name] == ['Rib', 'Rib']
        duplicates = [
            item for item in caught
            if issubclass(item.category, DuplicateFeatureNameWarning)
        ]
        assert len(duplicates) == 1
        text = str(duplicates[0].message)
        assert "A feature named 'Rib' already exists in this part" in text
        assert "position 1" in text
        assert "position 2" in text
        assert "position 0" not in text
        assert "extrude 'Rib'" in text

    def test_a_third_rib_does_not_warn_again(self):
        with warnings.catch_warnings(record=True) as caught:
            warnings.simplefilter('always', DuplicateFeatureNameWarning)
            _ribs()
        duplicates = [
            item for item in caught
            if issubclass(item.category, DuplicateFeatureNameWarning)
        ]
        assert len(duplicates) == 1
        text = str(duplicates[0].message)
        assert "position 1" in text
        assert "position 2" in text
        assert "position 3" not in text

    def test_the_warning_class_is_exported_from_part(self):
        from kenforma.part import DuplicateFeatureNameWarning as exported
        assert exported is DuplicateFeatureNameWarning

    def test_index_iteration_yields_positions(self):
        part, _nodes = _ribs()
        assert list(part._feature_index) == list(range(len(part._features)))
        assert all(isinstance(key, int) for key in part._feature_index)

    def test_loading_a_part_file_warns_and_succeeds(self):
        from kenforma.runner import KenformaRunner

        source = '''
from kenforma.units import UnitSystem, mm, degree
from kenforma.part import Part, Material
part = Part(units=UnitSystem(length=mm, angle=degree), name='dup',
            material=Material.aluminum())

@part.sketch(part.XY_plane, name='A')
def a(sk):
    sk.polyline([(0*mm, 0*mm), (10*mm, 0*mm), (10*mm, 10*mm), (0*mm, 10*mm)])
    return sk

@part.sketch(part.XY_plane, name='B')
def b(sk):
    sk.polyline([(20*mm, 0*mm), (30*mm, 0*mm), (30*mm, 10*mm), (20*mm, 10*mm)])
    return sk

part.extrude(a, depth=5*mm, name='Rib')
part.extrude(b, depth=20*mm, name='Rib')
'''
        with warnings.catch_warnings(record=True) as caught:
            warnings.simplefilter('always', DuplicateFeatureNameWarning)
            result = KenformaRunner(
                solve_sketches=False, solve_assembly=False,
            ).run_source(source, file_path='<unsaved>')
        assert result.success, result.errors
        assert any(
            "A feature named 'Rib' already exists in this part" in item
            and "extrude 'Rib'" in item
            for item in result.warnings
        )
        assert any(
            issubclass(item.category, DuplicateFeatureNameWarning)
            and "A feature named 'Rib' already exists in this part" in str(item.message)
            for item in caught
        )

    def test_a_repeated_name_is_ambiguous(self):
        part, nodes = _ribs()
        with pytest.raises(AmbiguousFeatureName) as raised:
            part.get_feature('Rib')
        assert raised.value.name == 'Rib'
        assert len(raised.value.occurrences) == 3
        assert not isinstance(raised.value, KeyError)
        assert isinstance(raised.value, ValueError)
        assert isinstance(raised.value, LookupError)
        # A file that still says rollback_to('Rib') errors, and the
        # existing ``except ValueError`` contract catches it. Pass
        # the node or an index instead.
        with pytest.raises(ValueError, match='ambiguous'):
            part.rollback_to('Rib')
        assert part.rollback_index is None
        # Building uses the soft lookup: the bare name is the first
        # occurrence, and it does not raise. The explicit index
        # lookup still does.
        assert part._feature_index.get('Rib') is nodes[0]
        assert part._feature_index.get('Rib.occ_2') is nodes[1]
        assert part._feature_index.get('Rib.occ_3') is nodes[2]
        with pytest.raises(AmbiguousFeatureName):
            part._feature_index['Rib']
        assert 'Rib' in part._feature_index
        assert 'Rib.occ_2' in part._feature_index
        assert part._feature_index[part._features.index(nodes[0])] is nodes[0]
        assert part._feature_index[part._features.index(nodes[2])] is nodes[2]
        # The stem the message prints is the same key get_feature takes.
        assert part.get_feature('Rib.occ_2') is nodes[1]
        assert part._feature_index['Rib.occ_2'] is nodes[1]
        assert '_feature_index[position]' not in str(raised.value)
        assert "'Rib' (extrude)" in str(raised.value)
        assert "'Rib.occ_2' (extrude)" in str(raised.value)
        part.rollback_to('Rib.occ_2')
        assert part.rollback_index == part._features.index(nodes[1])

    def test_pop_del_and_setdefault_use_the_stem(self):
        part, nodes = _ribs()
        index = part._feature_index
        assert 'Rib.occ_2' not in list(index.keys())
        assert list(index.keys()) == list(index)
        assert [item[0] for item in index.items()] == list(index.keys())
        held = index.setdefault('Rib.occ_2', object())
        assert held is nodes[1]
        assert all(isinstance(key, int) for key in index.keys())
        missing = object()
        assert index.setdefault('NoSuch', missing) is missing
        assert 'NoSuch' not in list(index.keys())
        with pytest.raises(AmbiguousFeatureName):
            index.pop('Rib')
        removed = index.pop('Rib.occ_2')
        assert removed is nodes[1]
        assert nodes[1] not in list(index.values())
        # Ranks are recomputed. The node still stamped Rib.occ_3 is
        # what Rib.occ_2 resolves until assign_face_stems runs again.
        assert index['Rib.occ_2'] is nodes[2]
        assert nodes[2]._face_stem == 'Rib.occ_3'
        # The third rib is still Rib.occ_3; deleting the sketch name
        # removes that sketch's position and does not store a string.
        sketch = next(f for f in part._features if f.kind == 'sketch')
        assert sketch.name in index
        assert sketch.name not in list(index.keys())
        del index[sketch.name]
        assert sketch.name not in index

    def test_a_sketch_does_not_make_the_extrude_ambiguous(self):
        from types import SimpleNamespace
        from kenforma.part.feature_names import (
            OccurrenceFeatureIndex, lookup_sketch,
        )

        part = TestSketchDoesNotConsumeAnOccurrence()._base()
        extrude = next(f for f in part._features if f.kind == 'extrude')
        sketch = next(f for f in part._features if f.kind == 'sketch')
        assert part.get_feature('Base') is extrude
        assert lookup_sketch(part, 'Base') is sketch
        assert not part._feature_index.is_ambiguous('Base')

        nodes = [
            SimpleNamespace(name='Base', kind='extrude'),
            SimpleNamespace(name='Base', kind='revolve'),
        ]
        index = OccurrenceFeatureIndex(nodes)
        with pytest.raises(AmbiguousFeatureName) as raised:
            index['Base']
        text = str(raised.value)
        assert "'Base' (extrude)" in text
        assert "'Base.occ_2' (revolve)" in text
        assert "'Base', 'Base'" not in text

    def test_a_unique_name_still_resolves(self):
        part = Part(units=_units(), name='one', material=Material.aluminum())
        node = _pad(part, 'A', (0.0, 0.0), 5, 'Boss1')
        assert part.get_feature('Boss1') is node
        assert part._feature_index['Boss1'] is node
        assert part._feature_index.get('missing') is None
        assert part.check() == []


class TestSketchDoesNotConsumeAnOccurrence:
    """A sketch publishes no faces, so it does not take an occ_ rank.

    ``@part.sketch(..., name='Base')`` and ``extrude(..., name='Base')``
    keep the extrude's faces as ``Base.*``, including every side, and
    ``fillet('Base.top')`` loads. On 3715ecfc the shared name made the
    index last-wins, the sketch lookup missed, and the extrude
    published ``lateral`` instead of ``side_*``; the faces below are
    the ones a uniquely named extrude has always had.
    """

    def _base(self):
        part = Part(units=_units(), name='base', material=Material.aluminum())

        @part.sketch(part.XY_plane, name='Base')
        def base(sk):
            sk.polyline([
                (0 * mm, 0 * mm), (10 * mm, 0 * mm),
                (10 * mm, 10 * mm), (0 * mm, 10 * mm),
            ])
            return sk

        part.extrude(base, depth=5 * mm, name='Base')
        return part

    def test_extrude_keeps_base_faces_including_sides(self):
        part = self._base()
        ids = {face.identifier for face in part.named_faces()}
        assert ids == {
            'Base.top', 'Base.bottom',
            'Base.side_0', 'Base.side_1', 'Base.side_2', 'Base.side_3',
        }
        assert not any(ident.startswith('Base.occ_') for ident in ids)

    def test_fillet_of_base_top_loads(self):
        from kenforma.runner import KenformaRunner

        part = self._base()
        part.fillet('Base.top', radius=1 * mm, name='F')
        ids = [face.identifier for face in part.named_faces()]
        assert any(ident.startswith('Base.top.side_') and ident.endswith('.fillet')
                   for ident in ids)
        source = '''
from kenforma.units import UnitSystem, mm, degree
from kenforma.part import Part, Material
part = Part(units=UnitSystem(length=mm, angle=degree), name='base',
            material=Material.aluminum())

@part.sketch(part.XY_plane, name='Base')
def base(sk):
    sk.polyline([(0*mm, 0*mm), (10*mm, 0*mm), (10*mm, 10*mm), (0*mm, 10*mm)])
    return sk

part.extrude(base, depth=5*mm, name='Base')
part.fillet('Base.top', radius=1*mm, name='F')
'''
        result = KenformaRunner(
            solve_sketches=False, solve_assembly=False,
        ).run_source(source, file_path='<unsaved>')
        assert result.success, result.errors
        loaded = result.part
        ids = {face.identifier for face in loaded.named_faces()}
        assert 'Base.top' in ids
        assert 'Base.side_0' in ids
        assert not any(ident.startswith('Base.occ_') for ident in ids)


class TestRoundingSelectorsResolveTheOccurrence:
    """A fillet or chamfer selector is a face stem, not a guess.

    ``Rib.top`` is the first Rib. ``Rib.occ_2.top`` is the second.
    Neither registration raises, and the rounding faces are named
    under that occurrence.
    """

    def _ids(self, part):
        return [face.identifier for face in part.named_faces()]

    def _errors(self, part):
        return getattr(part._face_registry, '_propagation_errors', None) or []

    def test_fillet_and_chamfer_on_each_occurrence(self):
        first, _nodes = _ribs()
        first.fillet('Rib.top', radius=1 * mm, name='F0')
        first.chamfer('Rib.top', distance=0.4 * mm, name='C0')
        ids = self._ids(first)
        assert any(
            ident.startswith('Rib.top.side_') and ident.endswith('.fillet')
            for ident in ids)
        assert any(
            ident.startswith('Rib.top.side_') and ident.endswith('.chamfer')
            for ident in ids)
        assert not any(ident.startswith('Rib.occ_') and ident.endswith('.fillet')
                       for ident in ids)
        assert self._errors(first) == []

        second, _nodes = _ribs()
        second.fillet('Rib.occ_2.top', radius=1 * mm, name='F2')
        second.chamfer('Rib.occ_3.top', distance=0.4 * mm, name='C3')
        ids = self._ids(second)
        assert any(
            ident.startswith('Rib.occ_2.top.side_') and ident.endswith('.fillet')
            for ident in ids)
        assert any(
            ident.startswith('Rib.occ_3.top.side_') and ident.endswith('.chamfer')
            for ident in ids)
        assert not any(
            ident.startswith('Rib.top.') and ident.endswith(('.fillet', '.chamfer'))
            for ident in ids)
        assert self._errors(second) == []

    def test_each_face_reports_its_own_rounding_size(self):
        from kenforma.drawing.binding.expected import expected_attrs

        def attrs(part, ident):
            face = next(f for f in part.named_faces() if f.identifier == ident)
            return expected_attrs(face, part)

        filleted, _nodes = _ribs()
        filleted.fillet('Rib.top', radius=1 * mm, name='F0')
        filleted.fillet('Rib.occ_2.top', radius=2 * mm, name='F2')
        first = attrs(filleted, 'Rib.top.side_0.fillet')
        second = attrs(filleted, 'Rib.occ_2.top.side_0.fillet')
        assert first['kind'] == 'cylinder'
        assert second['kind'] == 'cylinder'
        assert first['radius'] == pytest.approx(1.0)
        assert second['radius'] == pytest.approx(2.0)

        both, _nodes = _ribs()
        both.chamfer('Rib.top', distance=1 * mm, name='C0')
        both.chamfer('Rib.occ_2.top', distance=2 * mm, name='C2')
        only_first, _nodes = _ribs()
        only_first.chamfer('Rib.top', distance=1 * mm, name='C0')
        only_second, _nodes = _ribs()
        only_second.chamfer('Rib.occ_2.top', distance=2 * mm, name='C2')
        assert attrs(both, 'Rib.top.side_0.chamfer')['kind'] == 'plane'
        assert attrs(both, 'Rib.occ_2.top.side_0.chamfer')['kind'] == 'plane'
        assert attrs(both, 'Rib.top.side_0.chamfer')['point'] == pytest.approx(
            attrs(only_first, 'Rib.top.side_0.chamfer')['point'])
        assert attrs(both, 'Rib.occ_2.top.side_0.chamfer')['point'] == pytest.approx(
            attrs(only_second, 'Rib.occ_2.top.side_0.chamfer')['point'])
        assert attrs(both, 'Rib.top.side_0.chamfer')['point'] != pytest.approx(
            attrs(both, 'Rib.occ_2.top.side_0.chamfer')['point'])

    def test_a_hole_rim_on_occ_2_uses_that_hosts_rounding(self):
        # cap_id is face_stem(host), not host.name. Reverting that
        # looks up Plate.top and reports the first plate's radius.
        from kenforma.drawing.binding.expected import expected_attrs

        def plate(*, chamfer=False):
            part = Part(units=_units(), name='rims', material=Material.aluminum())
            _pad(part, 'A', (0.0, 0.0), 10, 'Plate')
            _pad(part, 'B', (40.0, 0.0), 10, 'Plate')
            top = part.offset_plane(part.XY_plane, offset=10 * mm)

            @part.sketch(top, name='hole_sk')
            def hole_sk(sk):
                sk.circle(sk.point(45 * mm, 5 * mm), radius=2 * mm)
                return sk

            part.cut_extrude(
                hole_sk, depth=10 * mm, direction='-Z', name='Hole')
            if chamfer:
                part.chamfer('Plate.top', distance=1 * mm, name='C0')
                part.chamfer('Plate.occ_2.top', distance=2 * mm, name='C2')
            else:
                part.fillet('Plate.top', radius=1 * mm, name='F0')
                part.fillet('Plate.occ_2.top', radius=2 * mm, name='F2')
            return part

        def attrs(part, ident):
            face = next(f for f in part.named_faces() if f.identifier == ident)
            return expected_attrs(face, part)

        filleted = plate()
        rim = attrs(filleted, 'Plate.occ_2.top.Hole.rim.fillet')
        assert rim['kind'] == 'torus'
        assert rim['minor_radius'] == pytest.approx(2.0)
        assert rim['minor_radius'] != pytest.approx(1.0)

        chamfered = plate(chamfer=True)
        cone = attrs(chamfered, 'Plate.occ_2.top.Hole.rim.chamfer')
        assert cone['kind'] == 'cone'
        only_second = Part(units=_units(), name='one', material=Material.aluminum())
        _pad(only_second, 'B', (40.0, 0.0), 10, 'Plate')
        top = only_second.offset_plane(only_second.XY_plane, offset=10 * mm)

        @only_second.sketch(top, name='hole_sk')
        def hole_sk(sk):
            sk.circle(sk.point(45 * mm, 5 * mm), radius=2 * mm)
            return sk

        only_second.cut_extrude(
            hole_sk, depth=10 * mm, direction='-Z', name='Hole')
        only_second.chamfer('Plate.top', distance=2 * mm, name='C2')
        control = attrs(only_second, 'Plate.top.Hole.rim.chamfer')
        assert cone['apex'] == pytest.approx(control['apex'])
        assert cone['axis'] == pytest.approx(control['axis'])
        only_second.get_feature('C2').params['distance_si'] = 0.001
        smaller = attrs(only_second, 'Plate.top.Hole.rim.chamfer')
        assert cone['apex'] != pytest.approx(smaller['apex'])

    def test_occ_selector_decomposes_to_the_stem(self):
        from kenforma.drawing.binding.expected import _decompose_identifier
        assert _decompose_identifier('Rib.occ_2.top') == (
            [], 'Rib.occ_2', 'top')
        assert _decompose_identifier('Boss1.top') == ([], 'Boss1', 'top')
        assert _decompose_identifier('Pat.instance_1.Rib.occ_2.top') == (
            [('Pat', 1)], 'Rib.occ_2', 'top')
        assert _decompose_identifier('HolePattern.instance_2.Cut1.wall') == (
            [('HolePattern', 2)], 'Cut1', 'wall')


class TestOutsideCallersNameTheOccurrences:

    def test_feature_of_and_hole_callout_name_each_stem(self):
        import re

        from kenforma.ai._tools import _feature_of
        from kenforma.drawing.annotation.hole_callout import hole_feature
        from kenforma.drawing.view import OrthographicView
        from kenforma.drawing.annotation import HoleCallout

        part, nodes = _ribs()
        assert _feature_of(part, 'Rib.occ_2') is nodes[1]
        for call in (_feature_of, hole_feature):
            with pytest.raises(ValueError) as raised:
                call(part, 'Rib')
            text = str(raised.value)
            assert "'Rib'" in text
            assert "'Rib.occ_2'" in text
            assert "'Rib.occ_3'" in text
            assert '(extrude)' in text
            assert not isinstance(raised.value, AmbiguousFeatureName)
            stems = re.findall(r"'([^']+)' \([^)]+\)", text)
            assert stems == ['Rib', 'Rib.occ_2', 'Rib.occ_3']
        # Every stem the message names finds that occurrence. The bare
        # name stays the ambiguous explicit lookup; the occ stems do not.
        assert part._feature_index.get('Rib') is nodes[0]
        assert _feature_of(part, 'Rib.occ_2') is nodes[1]
        assert _feature_of(part, 'Rib.occ_3') is nodes[2]
        assert part.get_feature('Rib.occ_2') is nodes[1]
        part.rollback_to('Rib.occ_3')
        assert part.rollback_index == part._features.index(nodes[2])
        with pytest.raises(ValueError, match='hole_kind'):
            hole_feature(part, 'Rib.occ_2')

        plate = Part(units=_units(), name='holes', material=Material.aluminum())

        @plate.sketch(plate.XY_plane, name='disc')
        def disc(sk):
            sk.circle(sk.point(0 * mm, 0 * mm), 30 * mm)
            return sk

        plate.extrude(disc, depth=8 * mm, name='Slab')
        top = plate.offset_plane(plate.XY_plane, offset=8 * mm)
        # The hole helper names its sketch ``{name}_sk`` and refuses
        # a second sketch with that name, so the two bores are created
        # under different names and then share ``H``. The face stems
        # are stamped on the rebuild, the same way a file that already
        # has two features named H is loaded.
        from kenforma.part.feature_names import OccurrenceFeatureIndex
        first = plate.hole(
            plane=top, center=(0 * mm, 0 * mm),
            kind='simple', size=5 * mm, through=True, name='H',
        )
        second = plate.hole(
            plane=top, center=(12 * mm, 0 * mm),
            kind='simple', size=8 * mm, through=True, name='H2',
        )
        second.name = 'H'
        plate._feature_index = OccurrenceFeatureIndex(plate._features)
        plate._rebuild_face_registry()
        assert plate.get_feature('H.occ_2') is second
        view = OrthographicView(part=plate, projection='top', pos=(160, 160))
        callout = HoleCallout.of(view, 'H.occ_2', pos=(120, 200))
        assert callout.feature is second
        assert callout.feature is not first
        assert callout.feature.params['hole_diameter_si'] == pytest.approx(
            second.params['hole_diameter_si'])
        assert callout.feature.params['hole_diameter_si'] != pytest.approx(
            first.params['hole_diameter_si'])
        assert callout.circle.geom_ref is plate.named_face('H.occ_2.wall')

    def test_feature_of_unknown_name_lists_stems_that_resolve(self):
        from kenforma.ai._tools import _feature_of

        part, _nodes = _ribs()
        with pytest.raises(ValueError) as raised:
            _feature_of(part, 'NoSuch')
        text = str(raised.value)
        assert "No feature named 'NoSuch'." in text
        assert 'Known: Rib, Rib.occ_2, Rib.occ_3.' in text

    def test_ambiguous_message_without_suggestions_uses_the_stem(self):
        from types import SimpleNamespace

        from kenforma.part.feature_names import ambiguous_name_message

        first = SimpleNamespace(name='Rib', kind='extrude', _face_stem='Rib')
        second = SimpleNamespace(
            name='Rib', kind='revolve', _face_stem='Rib.occ_2')
        exc = AmbiguousFeatureName('Rib', [(0, first), (1, second)])
        assert exc.suggestions == []
        assert ambiguous_name_message(exc) == (
            "Feature name 'Rib' is ambiguous. "
            "Name the occurrence: 'Rib' (extrude), 'Rib.occ_2' (revolve)."
        )


class TestCopyKeepsNamesUnambiguous:
    """copy, deepcopy and pickle rebuild the occurrence index.

    A copied index used to bind every name twice, so a unique name
    raised AmbiguousFeatureName ("position 1 and position 1").
    Pickle raised AttributeError on ``_by_name``.
    """

    def _unique(self):
        part = Part(units=_units(), name='one', material=Material.aluminum())
        node = _pad(part, 'A', (0.0, 0.0), 5, 'Boss1')
        return part, node

    def _repeated(self):
        return _ribs()

    def _check(self, original, clone, *, repeated: bool):
        assert clone._feature_index is not original._feature_index
        if repeated:
            with pytest.raises(AmbiguousFeatureName) as raised:
                clone.get_feature('Rib')
            positions = [index for index, _feat in raised.value.occurrences]
            assert positions == sorted(set(positions))
            assert len(positions) >= 2
            assert clone._feature_index.get('Rib') is not None
            return
        boss = clone.get_feature('Boss1')
        assert boss is not None
        assert boss.name == 'Boss1'
        assert any(feature is boss for feature in clone._features)

    def test_copy_deepcopy_and_pickle(self):
        for maker, repeated in ((self._unique, False), (self._repeated, True)):
            part, _nodes = maker()
            self._check(part, copy.copy(part), repeated=repeated)
            self._check(part, copy.deepcopy(part), repeated=repeated)
            self._check(part, pickle.loads(pickle.dumps(part)), repeated=repeated)
            # The original is unchanged by copying it.
            if repeated:
                with pytest.raises(AmbiguousFeatureName):
                    part.get_feature('Rib')
            else:
                assert part.get_feature('Boss1').name == 'Boss1'


class TestSuppressedDuplicateSeedIsSkipped:
    """A pattern of a suppressed occurrence skips, it does not build
    the later feature that reused the name, and it does not raise.
    """

    def test_the_first_rib_is_skipped_while_the_second_stays(self):
        from kenforma.part.active import (
            active_feature_nodes, skipped_dependents,
        )

        part, nodes = _ribs()
        part.suppress(nodes[0])
        pattern = part.pattern_linear(
            nodes[0], direction='+Y', spacing=30 * mm, count=2, name='Pat')
        dropped = skipped_dependents(part)
        assert [node for node, _why in dropped] == [pattern]
        assert dropped[0][1] == "its source 'Rib' is suppressed"
        active = active_feature_nodes(part)
        assert pattern not in active
        assert nodes[0] not in active
        assert nodes[1] in active
        assert nodes[2] in active

    def test_a_bare_name_does_not_copy_the_sketch(self):
        from types import SimpleNamespace

        from kenforma.part.active import _copy_source

        sketch = SimpleNamespace(name='Rib', kind='sketch', params={})
        extrude = SimpleNamespace(name='Rib', kind='extrude', params={})
        pattern = SimpleNamespace(
            name='Pat', kind='pattern_linear',
            params={'feature': 'Rib'}, children=[])
        assert _copy_source(pattern, [sketch, extrude]) is extrude
        assert _copy_source(pattern, [sketch]) is sketch


class TestEvaluateResetsTheSeedCache:

    def test_a_stale_shape_is_dropped_at_the_start(self):
        from kenforma.export.step import FeatureEvaluator

        part, _nodes = _ribs()
        evaluator = FeatureEvaluator(part)
        stale = ('stale', True)
        evaluator._seed_shapes = {0: stale}
        try:
            evaluator.evaluate()
        except Exception:
            pass
        cached = getattr(evaluator, '_seed_shapes', {}) or {}
        assert stale not in cached.values()


class TestSeedCacheIsOccurrenceKeyed:

    def test_pattern_of_the_first_seed_reads_that_seed(self):
        from kenforma.export.step import FeatureEvaluator
        from kenforma.part.feature_names import resolve_feature

        part, nodes = _ribs()
        evaluator = FeatureEvaluator(part)
        evaluator._cache_seed_shape(nodes[0].name, 'small', additive=True, node=nodes[0])
        evaluator._cache_seed_shape(nodes[2].name, 'large', additive=True, node=nodes[2])
        pattern = part.pattern_linear(
            nodes[0], direction='+Y', spacing=20 * mm, count=2, name='Pat')
        seed = resolve_feature(part, pattern.params['feature'], owner=pattern)
        assert seed is nodes[0]
        assert evaluator._lookup_seed(seed.name, node=seed)[0] == 'small'

        mirror = part.mirror(nodes[0], plane=part.YZ_plane, name='Mir')
        mirrored = resolve_feature(part, mirror.params['feature'], owner=mirror)
        assert mirrored is nodes[0]
        assert evaluator._lookup_seed(mirrored.name, node=mirrored)[0] == 'small'


def _run_scanner(*paths: Path) -> subprocess.CompletedProcess:
    return subprocess.run(
        [sys.executable, '-I', '-c', _HIDER, str(_SCANNER), *(str(p) for p in paths)],
        check=False,
        capture_output=True,
        text=True,
        env={**os.environ, 'PYTHONDONTWRITEBYTECODE': '1'},
    )


def _snapshot(root: Path) -> dict:
    found = {}
    for path in root.rglob('*'):
        if path.is_file():
            found[path.relative_to(root).as_posix()] = path.read_bytes()
    return found


class TestDuplicateNameScanner:

    def test_finds_duplicates_without_occ_and_writes_nothing(self, tmp_path):
        repeated = tmp_path / 'repeated.kenforma'
        repeated.write_text(
            'part = Part(name="r")\n'
            '@part.sketch(part.XY_plane, name="A")\n'
            'def a(sk):\n'
            '    return sk\n'
            'part.extrude(a, depth=1, name="Rib")\n'
            'part.extrude(a, depth=2, name="Rib")\n',
            encoding='utf-8',
        )
        collision = tmp_path / 'collision.kenforma'
        collision.write_text(
            'part = Part(name="c")\n'
            '@part.sketch(part.XY_plane, name="A")\n'
            'def a(sk):\n'
            '    return sk\n'
            'part.extrude(a, depth=1, name="Boss1")\n'
            'part.extrude(a, depth=2)\n',
            encoding='utf-8',
        )
        before = _snapshot(tmp_path)
        result = _run_scanner(tmp_path)
        assert result.returncode == 1, result.stderr
        assert 'Traceback' not in result.stderr
        assert 'hidden:' not in result.stderr
        from kenforma.part import DUPLICATE_FEATURE_NAME_SENTENCE
        assert DUPLICATE_FEATURE_NAME_SENTENCE.format(name='Rib') in result.stdout
        assert "A feature named 'Rib' already exists in this part" in result.stdout
        assert "A feature named 'Boss1' already exists in this part" in result.stdout
        assert "historical auto-name" in result.stdout
        assert _snapshot(tmp_path) == before

    def test_positions_match_check(self, tmp_path):
        source = (
            'from kenforma.units import UnitSystem, mm, degree\n'
            'from kenforma.part import Part, Material\n'
            'part = Part(units=UnitSystem(length=mm, angle=degree), '
            'name="r", material=Material.aluminum())\n'
            '@part.sketch(part.XY_plane, name="A")\n'
            'def a(sk):\n'
            '    sk.polyline([(0*mm, 0*mm), (10*mm, 0*mm), '
            '(10*mm, 10*mm), (0*mm, 10*mm)])\n'
            '    return sk\n'
            '@part.sketch(part.XY_plane, name="B")\n'
            'def b(sk):\n'
            '    sk.polyline([(20*mm, 0*mm), (30*mm, 0*mm), '
            '(30*mm, 10*mm), (20*mm, 10*mm)])\n'
            '    return sk\n'
            'part.extrude(a, depth=1*mm, name="Rib")\n'
            'part.extrude(b, depth=2*mm, name="Rib")\n'
        )
        path = tmp_path / 'ribs.kenforma'
        path.write_text(source, encoding='utf-8')
        from kenforma.runner import KenformaRunner
        result = KenformaRunner(
            solve_sketches=False, solve_assembly=False,
        ).run_source(source, file_path=str(path))
        assert result.success, result.errors
        check_text = result.part.check()[0]
        scanned = _run_scanner(path)
        assert scanned.returncode == 1, scanned.stderr

        import re
        def positions(text):
            return re.findall(r'position (\d+)', text)

        assert positions(check_text) == ['1', '2']
        assert positions(scanned.stdout) == positions(check_text)

    def test_clean_file_exits_zero(self, tmp_path):
        clean = tmp_path / 'clean.kenforma'
        clean.write_text(
            'part = Part(name="ok")\n'
            '@part.sketch(part.XY_plane, name="A")\n'
            'def a(sk):\n'
            '    return sk\n'
            'part.extrude(a, depth=1)\n'
            'part.extrude(a, depth=2, name="Cut1")\n',
            encoding='utf-8',
        )
        before = _snapshot(tmp_path)
        result = _run_scanner(clean)
        assert result.returncode == 0, result.stderr + result.stdout
        assert 'no repeated feature names' in result.stdout
        assert _snapshot(tmp_path) == before

    def test_shipped_examples_are_clean(self):
        examples = Path(__file__).resolve().parents[1] / 'examples'
        result = _run_scanner(examples)
        assert result.returncode == 0, result.stdout + result.stderr
