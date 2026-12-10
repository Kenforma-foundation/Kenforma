"""
tests/test_fillet_variable.py
=============================
``Part.fillet_variable`` — multi-point ``(u, r)`` law on one named
edge. Authoring, refusal (state unchanged, including auto-names),
and save/load round-trip. B-rep volume is
``tests/test_fillet_variable_occ.py``.
"""

from __future__ import annotations

import pickle

import pytest

from kenforma.geometry._propagation import UNBUILT_FEATURE_KINDS
from kenforma.geometry.format_spec import SHIPPED_FEATURE_KINDS
from kenforma.part import (
    PART_READER_FILLET_VARIABLE,
    PART_READER_VERSION,
    Material,
    Part,
    _PUBLIC_PART_METHODS,
    dump_min_reader,
    require_min_reader,
)
from kenforma.part._fillet_variable import (
    KIND, MALFORMED_STATION, NEEDS_EDGE, NEEDS_RADII, PREFIX, RADIUS_POSITIVE,
    RADIUS_QUANTITY, STALE_EDGE_HINT, U_RANGE, stale_edge_message,
)
from kenforma.units import UnitSystem, degree, mm

_STALE_AUTHORING = (
    "Part.fillet_variable cannot use 'Box.top.edge_0': "
    "it is not an edge on the solid now. "
    "Fillet a different edge, or apply this variable-radius fillet "
    "before any other fillet or chamfer on the same edge."
)
_STALE_EVALUATE = (
    "'Var': Part.fillet_variable cannot use 'Box.top.edge_0': "
    "it is not an edge on the solid now. "
    "Fillet a different edge, or apply this variable-radius fillet "
    "before any other fillet or chamfer on the same edge."
)
_STALE_STEP = f'Feature evaluation failed: {_STALE_EVALUATE}'


_SOURCE = """\
from kenforma.part import Material, Part
from kenforma.units import UnitSystem, degree, mm

part = Part(name='block',
            units=UnitSystem(length=mm, angle=degree),
            material=Material.aluminum())

@part.sketch(part.XY_plane, name='outline')
def outline(sk):
    sk.polyline([(0 * mm, 0 * mm), (20 * mm, 0 * mm),
                 (20 * mm, 20 * mm), (0 * mm, 20 * mm)])
    return sk

part.extrude(outline, depth=20 * mm, name='Box')
part.fillet_variable(
    'Box.top.edge_0',
    radii=[(0.0, 2*mm), (0.5, 4*mm), (1.0, 2*mm)],
    name='VarRail',
)
"""


def _cube():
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

    part.extrude(outline, depth=20 * mm, name='Box')
    return part


def _snapshot(part):
    from kenforma.geometry import part_geometry_hash

    part._ensure_face_registry()
    store = part._face_registry
    aliases = ()
    if store is not None and hasattr(store, 'aliases'):
        aliases = tuple(sorted(store.aliases().items()))
    return {
        'n_features': part.n_features,
        'names': [node.name for node in part.features],
        'counters': dict(part._counters),
        'bodies': [(node.name, node.kind) for node in part.features],
        'name_map': tuple(sorted(
            f.identifier for f in part.named_faces())),
        'propagation': tuple(sorted(
            f.identifier for f in part.all_named_faces())),
        'aliases': aliases,
        'hash': part_geometry_hash(part),
    }


class TestTheKindIsShipped:
    def test_it_is_a_public_part_method(self):
        assert 'fillet_variable' in _PUBLIC_PART_METHODS

    def test_it_is_not_unbuilt(self):
        assert KIND not in UNBUILT_FEATURE_KINDS
        assert KIND in SHIPPED_FEATURE_KINDS

    def test_the_evaluator_handles_it_before_the_stub_branch(self):
        from kenforma.features import get_feature
        from kenforma.geometry.format_spec import step_export_source
        source = step_export_source()
        for k in ('fillet', 'chamfer', 'fillet_variable'):
            spec = get_feature(k)
            assert spec is not None and spec.occ_eval is not None
        assert 'build_variable_radius_fillet' in source


class TestPartFilletVariable:
    def test_it_registers_the_feature(self):
        part = _cube()
        node = part.fillet_variable(
            'Box.top.edge_0',
            radii=[(0.0, 2 * mm), (0.5, 4 * mm), (1.0, 2 * mm)],
            name='VarRail',
        )
        assert node.kind == KIND
        assert node.name == 'VarRail'
        assert node.method == 'fillet_variable'
        assert node.params['selector'] == 'Box.top.edge_0'
        assert node.params['selectors'] == ['Box.top.edge_0']
        assert node.params['selector_kind'] == 'edge'
        assert node.params['whole_face'] is False
        assert node.params['radii'][0][0] == pytest.approx(0.0)
        assert node.params['radii'][0][1] == pytest.approx(0.002)
        assert node.params['radii'][1][0] == pytest.approx(0.5)
        assert node.params['radii'][1][1] == pytest.approx(0.004)
        assert node.params['radii'][2][0] == pytest.approx(1.0)
        assert node.params['radii'][2][1] == pytest.approx(0.002)
        assert part.get_feature('VarRail') is node

    def test_auto_name_is_filletvar1(self):
        part = _cube()
        node = part.fillet_variable(
            'Box.top.edge_0',
            radii=[(0.0, 2 * mm), (1.0, 3 * mm)],
        )
        assert node.name == f'{PREFIX}1'
        assert part._counters.get(PREFIX, 0) == 1

    def test_positional_radii_match_the_keyword_form(self):
        part = _cube()
        node = part.fillet_variable(
            'Box.top.edge_0',
            [(0.0, 2 * mm), (1.0, 3 * mm)],
            name='Pos',
        )
        assert node.params['radii'][0][1] == pytest.approx(0.002)
        assert node.params['radii'][1][1] == pytest.approx(0.003)


class TestRefusalsLeaveStateUnchanged:
    def _refuse(self, part, **kwargs):
        before = _snapshot(part)
        with pytest.raises((TypeError, ValueError, KeyError)):
            part.fillet_variable(**kwargs)
        assert _snapshot(part) == before
        later = part.fillet_variable(
            'Box.top.edge_0',
            radii=[(0.0, 2 * mm), (1.0, 3 * mm)],
        )
        assert later.name == f'{PREFIX}1'

    def test_missing_radii(self):
        part = _cube()
        before = _snapshot(part)
        with pytest.raises(TypeError) as caught:
            part.fillet_variable('Box.top.edge_0')
        assert str(caught.value) == NEEDS_RADII
        assert _snapshot(part) == before

    def test_one_station(self):
        part = _cube()
        before = _snapshot(part)
        with pytest.raises(TypeError) as caught:
            part.fillet_variable(
                'Box.top.edge_0', radii=[(0.0, 2 * mm)])
        assert str(caught.value) == NEEDS_RADII
        assert _snapshot(part) == before

    def test_whole_face_is_refused(self):
        part = _cube()
        before = _snapshot(part)
        with pytest.raises(TypeError) as caught:
            part.fillet_variable(
                'Box.top',
                radii=[(0.0, 2 * mm), (1.0, 3 * mm)],
            )
        assert str(caught.value) == NEEDS_EDGE
        assert _snapshot(part) == before

    def test_a_collection_is_refused(self):
        part = _cube()
        before = _snapshot(part)
        with pytest.raises(TypeError) as caught:
            part.fillet_variable(
                ['Box.top.edge_0', 'Box.top.edge_1'],
                radii=[(0.0, 2 * mm), (1.0, 3 * mm)],
            )
        assert str(caught.value) == NEEDS_EDGE
        assert _snapshot(part) == before

    def test_bare_radius_is_refused(self):
        part = _cube()
        before = _snapshot(part)
        with pytest.raises(TypeError) as caught:
            part.fillet_variable(
                'Box.top.edge_0',
                radii=[(0.0, 2.0), (1.0, 3.0)],
            )
        assert RADIUS_QUANTITY in str(caught.value)
        assert _snapshot(part) == before

    def test_nonpositive_radius_is_refused(self):
        part = _cube()
        before = _snapshot(part)
        with pytest.raises(ValueError) as caught:
            part.fillet_variable(
                'Box.top.edge_0',
                radii=[(0.0, 2 * mm), (1.0, 0 * mm)],
            )
        assert str(caught.value) == RADIUS_POSITIVE
        assert _snapshot(part) == before

    def test_u_outside_unit_interval_is_refused(self):
        part = _cube()
        before = _snapshot(part)
        with pytest.raises(ValueError) as caught:
            part.fillet_variable(
                'Box.top.edge_0',
                radii=[(0.0, 2 * mm), (1.5, 3 * mm)],
            )
        assert str(caught.value) == U_RANGE
        assert _snapshot(part) == before

    def test_unsorted_u_is_refused(self):
        part = _cube()
        before = _snapshot(part)
        with pytest.raises(ValueError) as caught:
            part.fillet_variable(
                'Box.top.edge_0',
                radii=[(0.0, 2 * mm), (1.0, 3 * mm), (0.5, 4 * mm)],
            )
        assert str(caught.value) == U_RANGE
        assert _snapshot(part) == before

    def test_missing_endpoints_are_refused(self):
        part = _cube()
        before = _snapshot(part)
        with pytest.raises(ValueError) as caught:
            part.fillet_variable(
                'Box.top.edge_0',
                radii=[(0.2, 2 * mm), (0.8, 3 * mm)],
            )
        assert str(caught.value) == U_RANGE
        assert _snapshot(part) == before

    def test_a_refused_unnamed_call_leaves_auto_name_unused(self):
        part = _cube()
        assert part._counters.get(PREFIX, 0) == 0
        with pytest.raises(TypeError):
            part.fillet_variable('Box.top', radii=[(0.0, 2 * mm), (1.0, 3 * mm)])
        assert part._counters.get(PREFIX, 0) == 0
        assert part.n_features == 2  # sketch + extrude
        node = part.fillet_variable(
            'Box.top.edge_0',
            radii=[(0.0, 2 * mm), (1.0, 3 * mm)],
        )
        assert node.name == f'{PREFIX}1'

    def test_out_of_range_edge_index_is_refused(self):
        part = _cube()
        edges = part.named_face('Box.top').edges
        if not edges:
            pytest.skip('needs OCC to count face edges')
        before = _snapshot(part)
        with pytest.raises(ValueError) as caught:
            part.fillet_variable(
                'Box.top.edge_99',
                radii=[(0.0, 2 * mm), (1.0, 3 * mm)],
            )
        assert 'out of range' in str(caught.value)
        assert 'Part.fillet_variable' in str(caught.value)
        assert _snapshot(part) == before

    def test_malformed_stations_are_not_dropped(self):
        from kenforma.export._step.errors import FeatureBuildError
        from kenforma.export._step.fillet_variable import stations_mm

        with pytest.raises(FeatureBuildError) as caught:
            stations_mm({'radii': [[0.0, 0.001], 'bad']})
        assert 'malformed' in str(caught.value).lower() or 'station' in str(
            caught.value)
        assert MALFORMED_STATION.split(' each')[0] in str(caught.value) or (
            'radii station' in str(caught.value))


class TestSaveLoad:
    def test_pickle_round_trip_keeps_params(self):
        part = _cube()
        part.fillet_variable(
            'Box.top.edge_0',
            radii=[(0.0, 2 * mm), (0.5, 4 * mm), (1.0, 2 * mm)],
            name='VarRail',
        )
        loaded = pickle.loads(pickle.dumps(part))
        node = loaded.get_feature('VarRail')
        assert node.kind == KIND
        assert node.method == 'fillet_variable'
        assert node.params['radii'][1][0] == pytest.approx(0.5)
        assert node.params['radii'][1][1] == pytest.approx(0.004)

    def test_save_and_reload_round_trips(self, tmp_path):
        from kenforma.units import execute_kenforma_source

        path = tmp_path / 'var.kenforma'
        path.write_text(_SOURCE, encoding='utf-8')
        first = execute_kenforma_source(path.read_text(encoding='utf-8'))
        part = first['part']
        node = part.get_feature('VarRail')
        assert node.kind == KIND
        assert node.params['radii'][1] == [pytest.approx(0.5), pytest.approx(0.004)]
        again = execute_kenforma_source(path.read_text(encoding='utf-8'))
        reloaded = again['part'].get_feature('VarRail')
        assert reloaded.kind == node.kind
        assert dict(reloaded.params) == dict(node.params)

    def test_to_dict_round_trips_kind(self):
        part = _cube()
        part.fillet_variable(
            'Box.top.edge_0',
            radii=[(0.0, 2 * mm), (1.0, 3 * mm)],
            name='VarRail',
        )
        dumped = part.to_dict()
        kinds = [feature['kind'] for feature in dumped['features']]
        assert KIND in kinds
        var = next(f for f in dumped['features'] if f['kind'] == KIND)
        assert 'radii' in var['params']

    def test_two_builds_hash_the_same(self):
        from kenforma.geometry import part_geometry_hash

        def _hashed():
            part = _cube()
            part.fillet_variable(
                'Box.top.edge_0',
                radii=[(0.0, 2 * mm), (0.5, 4 * mm), (1.0, 2 * mm)],
                name='VarRail',
            )
            return part_geometry_hash(part)

        assert _hashed() == _hashed()

    def test_moving_a_station_moves_the_hash(self):
        from kenforma.geometry import part_geometry_hash

        a = _cube()
        a.fillet_variable(
            'Box.top.edge_0',
            radii=[(0.0, 2 * mm), (0.5, 4 * mm), (1.0, 2 * mm)],
            name='VarRail',
        )
        b = _cube()
        b.fillet_variable(
            'Box.top.edge_0',
            radii=[(0.0, 2 * mm), (0.5, 5 * mm), (1.0, 2 * mm)],
            name='VarRail',
        )
        assert part_geometry_hash(a) != part_geometry_hash(b)

    def test_dump_writes_min_reader_8(self):
        plain = _cube()
        assert dump_min_reader(plain) is None
        assert 'min_reader' not in plain.to_dict()
        part = _cube()
        part.fillet_variable(
            'Box.top.edge_0',
            radii=[(0.0, 2 * mm), (1.0, 3 * mm)],
            name='VarRail',
        )
        dumped = part.to_dict()
        assert PART_READER_FILLET_VARIABLE == PART_READER_VERSION == 8
        assert dump_min_reader(part) == PART_READER_FILLET_VARIABLE
        assert dumped['min_reader'] == PART_READER_FILLET_VARIABLE
        require_min_reader(dumped)
        kinds = [feature['kind'] for feature in dumped['features']]
        assert KIND in kinds

    def test_old_reader_refuses_fillet_variable_dump(self, monkeypatch):
        from kenforma.geometry.reference import ReferenceGeometryError
        import kenforma.part as part_mod

        part = _cube()
        part.fillet_variable(
            'Box.top.edge_0',
            radii=[(0.0, 2 * mm), (1.0, 3 * mm)],
            name='VarRail',
        )
        dumped = part.to_dict()
        monkeypatch.setattr(part_mod, 'PART_READER_VERSION', 7)
        with pytest.raises(ReferenceGeometryError) as caught:
            require_min_reader(dumped)
        assert caught.value.code == 'min_reader'


class _ZeroContourBuilder:
    """Contour() == 0. Indexed reads must not run — they SIGSEGV in OCC."""

    def __init__(self):
        self.nbedges_calls = []
        self.edge_calls = []
        self.set_radius_calls = []

    def Contour(self, _edge):
        return 0

    def NbEdges(self, index):
        self.nbedges_calls.append(index)
        raise AssertionError(f'NbEdges({index})')

    def Edge(self, contour, index):
        self.edge_calls.append((contour, index))
        raise AssertionError(f'Edge({contour}, {index})')

    def SetRadius(self, *args):
        self.set_radius_calls.append(args)
        raise AssertionError(f'SetRadius{args}')


class TestContourIndexGuard:
    """X-1: never index BRepFilletAPI below 1 when Contour is 0."""

    def test_stale_edge_message_names_the_hint(self):
        text = stale_edge_message('Box.top.edge_0')
        assert STALE_EDGE_HINT == (
            'Fillet a different edge, or apply this variable-radius fillet '
            'before any other fillet or chamfer on the same edge.'
        )
        assert text == _STALE_AUTHORING
        assert 'prior fillet' not in text
        assert 'consumed' not in text
        assert 'Start of the law' not in text

    def test_stale_sentence_is_the_neutral_evaluate_line(self):
        from kenforma.export._step.fillet_variable import stale_sentence

        text = stale_sentence('Var', 'Box.top.edge_0', edge=object())
        assert text == _STALE_EVALUATE
        assert f'Feature evaluation failed: {text}' == _STALE_STEP
        assert 'Start of the law' not in text
        assert 'prior fillet' not in text
        assert 'consumed' not in text
        assert 'a prior fillet already consumed it' not in text

    def test_zero_contour_never_calls_nbedges_or_edge(self):
        from kenforma.export._step.fillet_variable import (
            fillet_contour_edge, fillet_contour_index, fillet_contour_n_edges,
        )

        builder = _ZeroContourBuilder()
        edge = object()
        assert fillet_contour_index(builder, edge) == 0
        assert fillet_contour_n_edges(builder, edge) == 0
        assert fillet_contour_edge(builder, edge, 1) is None
        assert fillet_contour_edge(builder, edge, 0) is None
        assert builder.nbedges_calls == []
        assert builder.edge_calls == []
        assert builder.set_radius_calls == []
