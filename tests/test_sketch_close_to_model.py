"""Close sketch to model — ``sk.close_to_model(edges)``, refusals, save."""

from __future__ import annotations

import json
import pickle
from pathlib import Path
from types import SimpleNamespace
import re

import pytest

from kenforma.export.sketch_loops import classify_sketch_profile, closed_profile_loops
from kenforma.geometry.hashing import _sketch_entities
from kenforma.geometry.reference import ReferenceGeometryError
from kenforma.part import (
    PART_READER_INFINITE_LINE,
    Material,
    Part,
    dump_min_reader,
    require_min_reader,
)
from kenforma.sketch import CloseToModelError, Sketch
from kenforma.sketch._close_to_model import (
    MSG_ALREADY,
    MSG_AMBIGUOUS,
    MSG_DOES_NOT_CLOSE,
    MSG_EMPTY,
    MSG_KIND,
    MSG_STALE,
    MSG_UNRESOLVED,
    SKETCH_CLOSE_TO_MODEL_FORMAT,
    owning_part,
    restore_close_to_model,
)
from kenforma.units import UnitSystem, mm


FIXTURE = (
    Path(__file__).parent / 'fixtures' / 'sketch_infinite_line'
    / 'pre_infinite.json'
)


def _sketch():
    return Sketch(units=UnitSystem('mm', 'degree'))


def _u(sk):
    a = sk.point(0 * mm, 0 * mm, name='A')
    b = sk.point(10 * mm, 0 * mm, name='B')
    c = sk.point(10 * mm, 10 * mm, name='C')
    d = sk.point(0 * mm, 10 * mm, name='D')
    sk.line(a, b, name='AB')
    sk.line(b, c, name='BC')
    sk.line(c, d, name='CD')
    return a, b, c, d


def _edge(ident, start, end, kind='line', **extra):
    data = dict(
        identifier=ident,
        kind=kind,
        start=start,
        end=end,
        midpoint=None,
        center=None,
        axis=None,
        radius=None,
        planar=True,
        closed=False,
    )
    data.update(extra)
    return SimpleNamespace(**data)


def _circle_edge(ident, center, radius, axis=(0.0, 0.0, 1.0)):
    return _edge(
        ident, center, center, kind='circle',
        center=center, axis=axis, radius=radius, closed=True,
    )


def _closed_square(sk):
    a, b, c, d = _u(sk)
    sk.line(d, a, name='DA')
    return a, b, c, d


def _sketch_named(part, name):
    node = next(
        f for f in part._features
        if f.kind == 'sketch' and f.name == name
    )
    return (node.params or {}).get('sketch')


def _register_state(part):
    index = part._feature_index
    return (
        tuple((f.name, f.kind) for f in part._features),
        len(part._undo_stack),
        tuple(index),
        tuple(sorted((getattr(index, '_by_name', {}) or {}).keys())),
        getattr(part, '_face_registry_dirty', None),
        id(getattr(part, '_face_registry_store', None)),
        tuple(
            (id(getattr(f, '_owning_part_ref', None)), type(f.params).__name__)
            for f in part._features
        ),
        tuple(sorted(f.identifier for f in part.named_faces())),
    )


class _EdgePart:
    def __init__(self, *edges):
        self._edges = {edge.identifier: edge for edge in edges}

    def named_edge(self, ident):
        try:
            return self._edges[ident]
        except KeyError as exc:
            raise KeyError(ident) from exc

    def named_face(self, ident):
        raise KeyError(ident)


class TestCloseToModel:
    def test_closes_an_open_u(self):
        sk = _sketch()
        _u(sk)
        with pytest.raises(Exception, match='open'):
            closed_profile_loops(sk, feature='Pad')
        edge = _edge('Pad.top.edge_3', (0.0, 0.01, 0.0), (0.0, 0.0, 0.0))
        added = sk.close_to_model([edge])
        assert added
        assert sk._close_to_model_edges == ['Pad.top.edge_3']
        faces = classify_sketch_profile(sk, feature='Pad')
        assert len(faces) == 1
        assert faces[0].holes == ()

    def test_empty_is_refused(self):
        sk = _sketch()
        with pytest.raises(CloseToModelError, match=re.escape(MSG_EMPTY)):
            sk.close_to_model([])
        with pytest.raises(CloseToModelError, match=re.escape(MSG_EMPTY)):
            sk.close_to_model(None)

    def test_unresolved_string_is_refused(self):
        sk = _sketch()
        with pytest.raises(
            CloseToModelError,
            match=re.escape(MSG_UNRESOLVED.format(ident='Pad.top.edge_0')),
        ):
            sk.close_to_model(['Pad.top.edge_0'])

    def test_unsupported_kind_is_refused(self):
        sk = _sketch()
        _u(sk)
        edge = _edge(
            'Pad.top.edge_9', (0.0, 0.0, 0.0), (0.01, 0.0, 0.0), kind='spline',
        )
        with pytest.raises(
            CloseToModelError,
            match=re.escape(MSG_KIND.format(ident='Pad.top.edge_9')),
        ):
            sk.close_to_model([edge])
        assert sk._close_to_model_edges == []
        assert 'close_to_model' not in sk.to_dict()

    def test_edges_that_do_not_close_are_rolled_back(self):
        sk = _sketch()
        _u(sk)
        n_lines = len(sk._lines)
        edge = _edge('Pad.top.edge_x', (0.04, 0.04, 0.0), (0.05, 0.04, 0.0))
        with pytest.raises(CloseToModelError, match=re.escape(MSG_DOES_NOT_CLOSE)):
            sk.close_to_model([edge])
        assert len(sk._lines) == n_lines
        assert sk._close_to_model_edges == []

    def test_second_call_is_refused(self):
        sk = _sketch()
        _u(sk)
        edge = _edge('Pad.top.edge_3', (0.0, 0.01, 0.0), (0.0, 0.0, 0.0))
        sk.close_to_model([edge])
        with pytest.raises(CloseToModelError, match=re.escape(MSG_ALREADY)):
            sk.close_to_model([edge])

    def test_to_dict_omits_key_when_unset(self):
        sk = _sketch()
        _u(sk)
        dumped = sk.to_dict()
        assert 'close_to_model' not in dumped
        assert 'close_to_model_format' not in dumped

    def test_to_dict_round_trip(self):
        sk = _sketch()
        _u(sk)
        edge = _edge('Pad.top.edge_3', (0.0, 0.01, 0.0), (0.0, 0.0, 0.0))
        sk.close_to_model([edge])
        dumped = sk.to_dict()
        assert dumped['close_to_model_format'] == SKETCH_CLOSE_TO_MODEL_FORMAT
        assert dumped['close_to_model'] == ['Pad.top.edge_3']
        loaded = Sketch.from_dict(dumped, units=UnitSystem('mm', 'degree'))
        assert loaded._close_to_model_edges == ['Pad.top.edge_3']
        faces = classify_sketch_profile(loaded, feature='Pad')
        assert len(faces) == 1

    def test_old_dump_loads_without_close_to_model(self):
        payload = json.loads(FIXTURE.read_text(encoding='utf-8'))
        assert 'close_to_model' not in payload
        loaded = Sketch.from_dict(payload, units=UnitSystem('mm', 'degree'))
        assert loaded._close_to_model_edges == []
        assert 'close_to_model' not in loaded.to_dict()

    def test_newer_format_is_refused(self):
        payload = json.loads(FIXTURE.read_text(encoding='utf-8'))
        payload['close_to_model_format'] = SKETCH_CLOSE_TO_MODEL_FORMAT + 1
        with pytest.raises(CloseToModelError, match='close_to_model_format'):
            Sketch.from_dict(payload)

    def test_already_closed_rectangle_is_refused(self):
        sk = _sketch()
        _closed_square(sk)
        before = sk.to_dict()
        counters = dict(sk._counters)
        edge = _edge('Pad.top.edge_x', (0.04, 0.04, 0.0), (0.05, 0.04, 0.0))
        with pytest.raises(CloseToModelError, match=re.escape(MSG_ALREADY)):
            sk.close_to_model([edge])
        assert sk.to_dict() == before
        assert sk._counters == counters

    def test_preexisting_loop_does_not_accept_unrelated_edges(self):
        sk = _sketch()
        _closed_square(sk)
        e = sk.point(20 * mm, 0 * mm, name='E')
        f = sk.point(30 * mm, 0 * mm, name='F')
        g = sk.point(30 * mm, 10 * mm, name='G')
        sk.line(e, f, name='EF')
        sk.line(f, g, name='FG')
        n_lines = len(sk._lines)
        before = sk.to_dict()
        counters = dict(sk._counters)
        edge = _edge('Pad.top.edge_x', (0.04, 0.04, 0.0), (0.05, 0.04, 0.0))
        with pytest.raises(CloseToModelError, match=re.escape(MSG_DOES_NOT_CLOSE)):
            sk.close_to_model([edge])
        assert len(sk._lines) == n_lines
        assert sk.to_dict() == before
        assert sk._counters == counters

    def test_open_u_plus_disjoint_circle_is_refused(self):
        sk = _sketch()
        _u(sk)
        n_lines = len(sk._lines)
        n_circles = len(sk._circles)
        before = sk.to_dict()
        counters = dict(sk._counters)
        circle = _circle_edge(
            'Boss.top.edge_0', (0.04, 0.04, 0.0), 0.005,
        )
        with pytest.raises(CloseToModelError, match=re.escape(MSG_DOES_NOT_CLOSE)):
            sk.close_to_model([circle])
        assert len(sk._lines) == n_lines
        assert len(sk._circles) == n_circles
        assert sk.to_dict() == before
        assert sk._counters == counters

    def test_ambiguous_join_is_refused(self):
        sk = _sketch()
        _u(sk)
        sk.point(0 * mm, 10 * mm, name='D2')
        before = sk.to_dict()
        counters = dict(sk._counters)
        edge = _edge('Pad.top.edge_3', (0.0, 0.01, 0.0), (0.0, 0.0, 0.0))
        with pytest.raises(CloseToModelError, match=re.escape(MSG_AMBIGUOUS)):
            sk.close_to_model([edge])
        assert sk.to_dict() == before
        assert sk._counters == counters

    def test_refusal_leaves_to_dict_and_counters_unchanged(self):
        sk = _sketch()
        _u(sk)
        before = sk.to_dict()
        counters = dict(sk._counters)
        registry = set(sk._registry._registry)
        edge = _edge('Pad.top.edge_x', (0.04, 0.04, 0.0), (0.05, 0.04, 0.0))
        with pytest.raises(CloseToModelError, match=re.escape(MSG_DOES_NOT_CLOSE)):
            sk.close_to_model([edge])
        assert sk.to_dict() == before
        assert sk._counters == counters
        assert set(sk._registry._registry) == registry
        extra = sk.point(20 * mm, 20 * mm)
        assert extra.name == 'P0'

    def test_restore_reprojects_matching_edges(self):
        sk = _sketch()
        _u(sk)
        edge = _edge('Pad.top.edge_3', (0.0, 0.01, 0.0), (0.0, 0.0, 0.0))
        sk.close_to_model([edge])
        dumped = sk.to_dict()
        loaded = Sketch.from_dict(dumped, units=UnitSystem('mm', 'degree'))
        loaded._part_ref = lambda: _EdgePart(edge)
        restore_close_to_model(loaded, dumped)
        assert loaded._close_to_model_edges == ['Pad.top.edge_3']
        faces = classify_sketch_profile(loaded, feature='Pad')
        assert len(faces) == 1

    def test_restore_refuses_missing_or_changed_edges(self):
        sk = _sketch()
        _u(sk)
        edge = _edge('Pad.top.edge_3', (0.0, 0.01, 0.0), (0.0, 0.0, 0.0))
        sk.close_to_model([edge])
        dumped = sk.to_dict()
        loaded = Sketch.from_dict(dumped, units=UnitSystem('mm', 'degree'))
        loaded._part_ref = lambda: _EdgePart()
        with pytest.raises(CloseToModelError, match=re.escape(MSG_STALE)):
            restore_close_to_model(loaded, dumped)
        moved = _edge('Pad.top.edge_3', (0.0, 0.02, 0.0), (0.0, 0.0, 0.0))
        loaded._part_ref = lambda: _EdgePart(moved)
        with pytest.raises(CloseToModelError, match=re.escape(MSG_STALE)):
            restore_close_to_model(loaded, dumped)
        assert loaded._close_to_model_edges == ['Pad.top.edge_3']

    def test_part_pickle_load_sets_part_ref(self):
        part = Part(
            name='closer',
            units=UnitSystem('mm', 'degree'),
            material=Material.aluminum(),
        )
        edge = _edge('Pad.top.edge_3', (0.0, 0.01, 0.0), (0.0, 0.0, 0.0))

        @part.sketch(part.XY_plane, name='lid')
        def lid(sk):
            _u(sk)
            sk.close_to_model([edge])
            return sk

        lid()
        loaded = pickle.loads(pickle.dumps(part))
        assert owning_part(_sketch_named(loaded, 'lid')) is loaded

    def test_part_save_edit_reload_rebuild_refuses_stale_copy(self):
        """No hand-set ``_part_ref``. Build, save, edit, reload, rebuild."""
        part = Part(
            name='closer',
            units=UnitSystem('mm', 'degree'),
            material=Material.aluminum(),
        )
        edge = _edge('Pad.top.edge_3', (0.0, 0.01, 0.0), (0.0, 0.0, 0.0))

        @part.sketch(part.XY_plane, name='lid')
        def lid(sk):
            _u(sk)
            sk.close_to_model([edge])
            return sk

        lid()
        saved = pickle.dumps(_sketch_named(part, 'lid'))
        assert owning_part(pickle.loads(saved)) is None

        moved = _edge('Pad.top.edge_3', (0.0, 0.02, 0.0), (0.0, 0.0, 0.0))
        edited = Part(
            name='grown',
            units=UnitSystem('mm', 'degree'),
            material=Material.aluminum(),
        )

        def named_edge(ident, _edge=moved):
            if ident == _edge.identifier:
                return _edge
            raise KeyError(ident)

        edited.named_edge = named_edge

        @edited.sketch(edited.XY_plane, name='lid')
        def lid_reloaded(sk):
            return pickle.loads(saved)

        before = _register_state(edited)
        with pytest.raises(CloseToModelError, match=re.escape(MSG_STALE)):
            lid_reloaded()
        assert _register_state(edited) == before
        names = [f.name for f in edited._features]
        assert 'lid' not in names
        assert 'Lid' not in names
        assert owning_part(pickle.loads(saved)) is None

    def test_close_to_model_writes_min_reader_3(self):
        part = Part(
            name='closer',
            units=UnitSystem('mm', 'degree'),
            material=Material.aluminum(),
        )

        @part.sketch(part.XY_plane)
        def profile(sk):
            _u(sk)
            sk.close_to_model([
                _edge('Pad.top.edge_3', (0.0, 0.01, 0.0), (0.0, 0.0, 0.0)),
            ])
            return sk

        profile()
        assert dump_min_reader(part) == PART_READER_INFINITE_LINE
        dumped = part.to_dict()
        assert dumped['min_reader'] == PART_READER_INFINITE_LINE
        require_min_reader(dumped)

    def test_plain_sketch_omits_min_reader(self):
        part = Part(
            name='plain',
            units=UnitSystem('mm', 'degree'),
            material=Material.aluminum(),
        )

        @part.sketch(part.XY_plane)
        def profile(sk):
            _u(sk)
            return sk

        profile()
        assert dump_min_reader(part) is None
        assert 'min_reader' not in part.to_dict()

    def test_old_reader_refuses_close_to_model_dump(self, monkeypatch):
        part = Part(
            name='closer',
            units=UnitSystem('mm', 'degree'),
            material=Material.aluminum(),
        )

        @part.sketch(part.XY_plane)
        def profile(sk):
            _u(sk)
            sk.close_to_model([
                _edge('Pad.top.edge_3', (0.0, 0.01, 0.0), (0.0, 0.0, 0.0)),
            ])
            return sk

        profile()
        dumped = part.to_dict()
        import kenforma.part as part_mod
        monkeypatch.setattr(part_mod, 'PART_READER_VERSION', 2)
        with pytest.raises(ReferenceGeometryError) as caught:
            require_min_reader(dumped)
        assert caught.value.code == 'min_reader'

    def test_hash_appends_only_when_set(self):
        open_sk = _sketch()
        _u(open_sk)
        before = _sketch_entities(open_sk, where='t')
        sk = _sketch()
        _u(sk)
        sk.close_to_model([
            _edge('Pad.top.edge_3', (0.0, 0.01, 0.0), (0.0, 0.0, 0.0)),
        ])
        after = _sketch_entities(sk, where='t')
        extra = [line for line in after if line.startswith('close_to_model|')]
        assert extra == ['close_to_model|Pad.top.edge_3']
        assert all(not line.startswith('close_to_model|') for line in before)
