"""Infinite line — ``sk.infinite_line(p, dir)``, refusals, save, hashes."""

from __future__ import annotations

import copy
import json
import pickle
from pathlib import Path
import re

import pytest

from kenforma.export.sketch_loops import closed_profile_loops
from kenforma.geometry.hashing import _sketch_entities
from kenforma.geometry.reference import ReferenceGeometryError
from kenforma.part import (
    PART_READER_INFINITE_LINE,
    Material,
    Part,
    dump_min_reader,
    require_min_reader,
)
from kenforma.sketch import (
    InfiniteLineError,
    Sketch,
    SketchInfiniteLine,
)
from kenforma.sketch._infinite_line import MSG_DIR, MSG_DIR_COMPONENT, MSG_ZERO
from kenforma.units import UnitSystem, mm


FIXTURE = (
    Path(__file__).parent / 'fixtures' / 'sketch_infinite_line'
    / 'pre_infinite.json'
)


def _sketch():
    return Sketch(units=UnitSystem('mm', 'degree'))


class TestInfiniteLine:
    def test_returns_infinite_line(self):
        sk = _sketch()
        p = sk.point(0 * mm, 0 * mm, name='P')
        line = sk.infinite_line(p, (1 * mm, 0 * mm), name='IL')
        assert isinstance(line, SketchInfiniteLine)
        assert line.point is p
        assert line.dir_si == pytest.approx((0.001, 0.0))
        assert sk.get_entity('IL') is line
        assert 'IL' in sk._infinite_lines
        assert 'IL' not in sk._lines

    def test_is_not_a_profile_edge(self):
        sk = _sketch()
        p = sk.point(0 * mm, 0 * mm, name='P')
        sk.infinite_line(p, (10 * mm, 0 * mm))
        with pytest.raises(Exception, match='no closed profile loop'):
            closed_profile_loops(sk, feature='Pad')

    def test_point_must_be_a_sketch_point(self):
        sk = _sketch()
        with pytest.raises(TypeError, match='sk.infinite_line'):
            sk.infinite_line((0 * mm, 0 * mm), (1 * mm, 0 * mm))

    def test_dir_must_be_length_quantities(self):
        sk = _sketch()
        p = sk.point(0 * mm, 0 * mm, name='P')
        with pytest.raises(TypeError, match=re.escape(MSG_DIR.format(got='int'))):
            sk.infinite_line(p, 1)
        with pytest.raises(
            TypeError,
            match=re.escape(MSG_DIR_COMPONENT.format(name='dx', got='float')),
        ):
            sk.infinite_line(p, (1.0, 0 * mm))

    def test_zero_direction_is_refused(self):
        sk = _sketch()
        p = sk.point(0 * mm, 0 * mm, name='P')
        with pytest.raises(InfiniteLineError, match=re.escape(MSG_ZERO)):
            sk.infinite_line(p, (0 * mm, 0 * mm))

    def test_to_dict_round_trip(self):
        sk = _sketch()
        p = sk.point(2 * mm, 3 * mm, name='P')
        sk.infinite_line(p, (4 * mm, 5 * mm), name='IL')
        dumped = sk.to_dict()
        kinds = [e['type'] for e in dumped['entities']]
        assert 'infinite_line' in kinds
        rec = next(e for e in dumped['entities'] if e['type'] == 'infinite_line')
        assert rec['point'] == 'P'
        assert rec['dir_si'] == pytest.approx([0.004, 0.005])
        loaded = Sketch.from_dict(dumped, units=UnitSystem('mm', 'degree'))
        clone = loaded.get_entity('IL')
        assert isinstance(clone, SketchInfiniteLine)
        assert clone.dir_si == pytest.approx((0.004, 0.005))
        assert clone.point.name == 'P'
        assert 'close_to_model' not in dumped

    def test_old_dump_loads_without_infinite_line(self):
        payload = json.loads(FIXTURE.read_text(encoding='utf-8'))
        assert not any(
            rec.get('type') == 'infinite_line'
            for rec in payload['entities']
        )
        loaded = Sketch.from_dict(payload, units=UnitSystem('mm', 'degree'))
        assert loaded._infinite_lines == {}
        assert 'close_to_model' not in loaded.to_dict()
        assert loaded.get_entity('A') is not None

    def test_pickle_and_deepcopy(self):
        sk = _sketch()
        p = sk.point(0 * mm, 0 * mm, name='P')
        line = sk.infinite_line(p, (1 * mm, 0 * mm), name='IL')
        clone = pickle.loads(pickle.dumps(line))
        assert clone.to_dict()['type'] == 'infinite_line'
        deep = copy.deepcopy(sk)
        assert deep.get_entity('IL').dir_si == pytest.approx(line.dir_si)

    def test_infinite_line_writes_min_reader_3(self):
        part = Part(
            name='rail',
            units=UnitSystem('mm', 'degree'),
            material=Material.aluminum(),
        )

        @part.sketch(part.XY_plane)
        def profile(sk):
            p = sk.point(0 * mm, 0 * mm, name='P')
            sk.infinite_line(p, (1 * mm, 0 * mm), name='IL')
            return sk

        profile()
        assert dump_min_reader(part) == PART_READER_INFINITE_LINE
        dumped = part.to_dict()
        assert dumped['min_reader'] == PART_READER_INFINITE_LINE
        require_min_reader(dumped)

    def test_old_reader_refuses_infinite_line_dump(self, monkeypatch):
        part = Part(
            name='rail',
            units=UnitSystem('mm', 'degree'),
            material=Material.aluminum(),
        )

        @part.sketch(part.XY_plane)
        def profile(sk):
            p = sk.point(0 * mm, 0 * mm, name='P')
            sk.infinite_line(p, (1 * mm, 0 * mm), name='IL')
            return sk

        profile()
        dumped = part.to_dict()
        import kenforma.part as part_mod
        monkeypatch.setattr(part_mod, 'PART_READER_VERSION', 2)
        with pytest.raises(ReferenceGeometryError) as caught:
            require_min_reader(dumped)
        assert caught.value.code == 'min_reader'

    def test_hash_appends_only_when_present(self):
        empty = _sketch()
        empty.point(0 * mm, 0 * mm, name='P')
        before = _sketch_entities(empty, where='t')
        sk = _sketch()
        p = sk.point(0 * mm, 0 * mm, name='P')
        sk.infinite_line(p, (1 * mm, 0 * mm), name='IL')
        after = _sketch_entities(sk, where='t')
        extra = [line for line in after if line.startswith('infinite_line|')]
        assert extra
        assert all(not line.startswith('infinite_line|') for line in before)
