"""sk.replace_entity — rematch, save format, refusals, hashes."""

from __future__ import annotations

import copy
import hashlib
import json
import math
import pickle

import pytest

from kenforma.geometry.hashing import part_geometry_hash
from kenforma.part import (
    PART_READER_REPLACE, dump_min_reader, require_min_reader,
)
from kenforma.runner import KenformaRunner
from kenforma.sketch import (
    MSG_ALIAS_CYCLE,
    MSG_ALIAS_NEW,
    MSG_DEGENERATE,
    MSG_FORMAT,
    MSG_FORMAT_INT,
    MSG_FORMAT_REQUIRED,
    MSG_KIND,
    MSG_MISSING_NEW,
    MSG_MISSING_OLD,
    MSG_OFF_CIRCLE,
    MSG_ORIGIN,
    MSG_ORIGIN_NEW,
    MSG_RECORD,
    MSG_SAME,
    MSG_TYPE,
    MSG_WRAPS,
    ReplaceError,
    SKETCH_REPLACE_FORMAT,
    Sketch,
    SketchArc,
    SketchLine,
)
from kenforma.sketch._unresolved import (
    is_unresolved_operand,
    placeholder_for_unresolved_name,
)
from kenforma.solver import ConstraintSolver
from kenforma.units import Q_, UnitSystem, degree, meter, mm
from tests.test_geometry_hash import EXAMPLE_HASHES


def _dict_hash(payload) -> str:
    return hashlib.sha256(
        json.dumps(payload, sort_keys=True, default=str).encode(),
    ).hexdigest()


def _durable(payload) -> dict:
    """Keys ``from_dict`` restores. ``n_constraints`` is a live count."""
    return {
        key: payload[key]
        for key in (
            'name', 'plane', 'entities', 'replace_format', 'replacements',
        )
        if key in payload
    }


def _authored_arc(sk, center, start, end, name):
    radius = math.hypot(start.x - center.x, start.y - center.y)
    arc = SketchArc(
        center, Q_(radius, meter), 0.0 * degree, 90.0 * degree,
        name=name, registry=sk._registry, units=sk._units,
        start=start, end=end,
    )
    sk._arcs[name] = arc
    sk._entities.append(arc)
    return arc


def _sketch():
    return Sketch(units=UnitSystem('mm', 'degree'))


def _square(sk, name=''):
    a = sk.point(0.0 * mm, 0.0 * mm, name=f'{name}A')
    b = sk.point(10.0 * mm, 0.0 * mm, name=f'{name}B')
    c = sk.point(10.0 * mm, 10.0 * mm, name=f'{name}C')
    d = sk.point(0.0 * mm, 10.0 * mm, name=f'{name}D')
    lines = [
        sk.line(a, b, name=f'{name}AB'),
        sk.line(b, c, name=f'{name}BC'),
        sk.line(c, d, name=f'{name}CD'),
        sk.line(d, a, name=f'{name}DA'),
    ]
    return [a, b, c, d, *lines]


class TestPinnedStrings:
    def test_refusal_literals(self):
        assert MSG_DEGENERATE == (
            'sk.replace_entity() would produce a zero-length line or arc.'
        )
        assert MSG_OFF_CIRCLE == (
            'sk.replace_entity() would move an arc end off its circle.'
        )
        assert MSG_WRAPS == (
            'sk.replace_entity() cannot replace an entity with a '
            'wrapper of itself.'
        )
        assert MSG_FORMAT_REQUIRED == 'replacements requires replace_format.'
        assert MSG_RECORD == 'replacements record is malformed.'
        assert MSG_ALIAS_NEW == (
            'replacements names a new entity that is not on this sketch.'
        )
        assert MSG_ALIAS_CYCLE == 'replacements chain contains a cycle.'
        assert MSG_KIND == (
            'sk.replace_entity() old and new must be the same kind.'
        )


class TestReplaceKeepsDownstream:
    def test_length_moves_to_the_replacement(self):
        sk = _sketch()
        a, b, c, d, ab, bc, cd, da = _square(sk)
        extra = sk.line(a, b, name='AB2')
        sk.constrain(sk.length(ab) == 10.0 * mm)
        before = sk.n_constraints
        got = sk.replace_entity(ab, extra)
        assert got is extra
        assert ab not in sk.entities
        assert extra in sk.entities
        assert sk.get_entity('AB') is extra
        assert sk.get_entity('AB2') is extra
        expr = sk.constraints[0]
        assert expr.kind == 'length'
        assert expr.lhs is extra
        assert sk.n_constraints == before
        assert sk.constraint_report[0].action == 'reanchored'
        assert sk.constraint_report[0].results == (extra,)

    def test_point_replace_updates_line_ends(self):
        sk = _sketch()
        a = sk.point(0.0 * mm, 0.0 * mm, name='A')
        b = sk.point(10.0 * mm, 0.0 * mm, name='B')
        c = sk.point(4.0 * mm, 0.0 * mm, name='C')
        line = sk.line(a, b, name='L')
        sk.replace_entity(a, c)
        assert line.start is c
        assert sk.get_entity('A') is c
        assert a not in sk.entities

    def test_construction_wrapper_follows(self):
        sk = _sketch()
        a, b, c, d, ab, bc, cd, da = _square(sk)
        extra = sk.line(a, b, name='AB2')
        wrap = sk.construction(ab, name='CL')
        sk.replace_entity(ab, extra)
        assert wrap.underlying is extra

    def test_name_form_and_unresolved_repair(self):
        sk = _sketch()
        a = sk.point(0.0 * mm, 0.0 * mm, name='A')
        b = sk.point(10.0 * mm, 0.0 * mm, name='B')
        c = sk.point(0.0 * mm, 6.0 * mm, name='C')
        d = sk.point(8.0 * mm, 6.0 * mm, name='D')
        l1 = sk.line(a, b, name='L1')
        l3 = sk.line(c, d, name='L3')
        placeholder = placeholder_for_unresolved_name('L3ghost')
        sk.constrain(sk.parallel(l1, placeholder))
        assert is_unresolved_operand(sk.constraints[0].rhs)
        sk.replace_entity(placeholder, l3)
        assert sk.constraints[0].rhs is l3
        assert sk.constraint_report[0].action == 'repaired'
        result = ConstraintSolver().solve(sk)
        assert result.converged

    def test_block_table_follows(self):
        sk = _sketch()
        ents = _square(sk)
        extra = sk.line(ents[0], ents[1], name='AB2')
        blk = sk.block(ents, name='B', insertion=(0 * mm, 0 * mm))
        sk.replace_entity(ents[4], extra)
        assert extra in blk.entities
        assert ents[4] not in blk.entities


class TestRefusalsLeaveSketch:
    def test_same_entity(self):
        sk = _sketch()
        a, b, *_rest, ab = _square(sk)[:5]
        n = sk.n_entities
        with pytest.raises(ReplaceError) as caught:
            sk.replace_entity(ab, ab)
        assert str(caught.value) == MSG_SAME
        assert sk.n_entities == n
        assert 'replace_format' not in sk.to_dict()

    def test_kind_mismatch(self):
        sk = _sketch()
        a = sk.point(0.0 * mm, 0.0 * mm, name='A')
        b = sk.point(10.0 * mm, 0.0 * mm, name='B')
        line = sk.line(a, b, name='L')
        n = sk.n_entities
        with pytest.raises(ReplaceError) as caught:
            sk.replace_entity(line, a)
        assert str(caught.value) == MSG_KIND
        assert sk.n_entities == n

    def test_origin(self):
        sk = _sketch()
        a = sk.point(1.0 * mm, 0.0 * mm, name='A')
        with pytest.raises(ReplaceError) as caught:
            sk.replace_entity(sk.origin, a)
        assert str(caught.value) == MSG_ORIGIN
        with pytest.raises(ReplaceError) as caught:
            sk.replace_entity(a, sk.origin)
        assert str(caught.value) == MSG_ORIGIN_NEW

    def test_missing_and_type(self):
        sk = _sketch()
        other = _sketch()
        a = other.point(0.0 * mm, 0.0 * mm, name='A')
        b = other.point(4.0 * mm, 0.0 * mm, name='B')
        foreign = other.line(a, b, name='L')
        here_a = sk.point(0.0 * mm, 0.0 * mm, name='A')
        here_b = sk.point(4.0 * mm, 0.0 * mm, name='B')
        here = sk.line(here_a, here_b, name='L')
        with pytest.raises(ReplaceError) as caught:
            sk.replace_entity(foreign, here)
        assert str(caught.value) == MSG_MISSING_OLD
        with pytest.raises(ReplaceError) as caught:
            sk.replace_entity(here, foreign)
        assert str(caught.value) == MSG_MISSING_NEW
        with pytest.raises(ReplaceError) as caught:
            sk.replace_entity('nope', here)
        assert str(caught.value) == MSG_MISSING_OLD
        with pytest.raises(TypeError) as caught:
            sk.replace_entity(1, here)
        assert str(caught.value) == MSG_TYPE

    def test_zero_length_line_is_refused(self):
        sk = _sketch()
        a = sk.point(0.0 * mm, 0.0 * mm, name='A')
        b = sk.point(10.0 * mm, 0.0 * mm, name='B')
        line = sk.line(a, b, name='L')
        dumped = sk.to_dict()
        n = sk.n_entities
        with pytest.raises(ReplaceError) as caught:
            sk.replace_entity(a, b)
        assert str(caught.value) == MSG_DEGENERATE
        assert line.start is a
        assert line.end is b
        assert sk.n_entities == n
        assert sk.to_dict() == dumped

    def test_near_zero_length_uses_absolute_tolerance(self):
        sk = _sketch()
        a = sk.point(0.0 * mm, 0.0 * mm, name='A')
        b = sk.point(10.0 * mm, 0.0 * mm, name='B')
        near = sk.point(0.5e-6 * mm, 0.0 * mm, name='Near')
        line = sk.line(a, b, name='L')
        dumped = sk.to_dict()
        with pytest.raises(ReplaceError) as caught:
            sk.replace_entity(b, near)
        assert str(caught.value) == MSG_DEGENERATE
        assert line.end is b
        assert sk.to_dict() == dumped

    def test_arc_end_off_circle_is_refused(self):
        sk = _sketch()
        center = sk.point(0.0 * mm, 0.0 * mm, name='C')
        start = sk.point(10.0 * mm, 0.0 * mm, name='S')
        end = sk.point(0.0 * mm, 10.0 * mm, name='E')
        off = sk.point(20.0 * mm, 0.0 * mm, name='Off')
        arc = _authored_arc(sk, center, start, end, 'A')
        dumped = sk.to_dict()
        with pytest.raises(ReplaceError) as caught:
            sk.replace_entity(start, off)
        assert str(caught.value) == MSG_OFF_CIRCLE
        assert arc.start is start
        assert sk.to_dict() == dumped

    def test_construction_wrapper_of_self_is_refused(self):
        sk = _sketch()
        a, b, c, d, ab, bc, cd, da = _square(sk)
        wrap = sk.construction(ab, name='CL')
        dumped = sk.to_dict()
        n = sk.n_entities
        with pytest.raises(ReplaceError) as caught:
            sk.replace_entity(ab, wrap)
        assert str(caught.value) == MSG_WRAPS
        assert wrap.underlying is ab
        assert ab in sk.entities
        assert sk.n_entities == n
        assert sk.to_dict() == dumped
        with pytest.raises(ReplaceError) as caught:
            sk.replace_entity(wrap, ab)
        assert str(caught.value) == MSG_WRAPS
        assert sk.to_dict() == dumped

    def test_unresolved_repair_requires_same_kind(self):
        sk = _sketch()
        a = sk.point(0.0 * mm, 0.0 * mm, name='A')
        b = sk.point(10.0 * mm, 0.0 * mm, name='B')
        c = sk.point(0.0 * mm, 6.0 * mm, name='C')
        l1 = sk.line(a, b, name='L1')
        placeholder = placeholder_for_unresolved_name('L3ghost')
        sk.constrain(sk.parallel(l1, placeholder))
        dumped = sk.to_dict()
        with pytest.raises(ReplaceError) as caught:
            sk.replace_entity(placeholder, c)
        assert str(caught.value) == MSG_KIND
        assert is_unresolved_operand(sk.constraints[0].rhs)
        assert sk.to_dict() == dumped


class TestSaveLoad:
    def test_plain_dump_omits_replace_keys(self):
        sk = _sketch()
        _square(sk)
        dumped = sk.to_dict()
        assert 'replace_format' not in dumped
        assert 'replacements' not in dumped
        loaded = Sketch.from_dict(dumped, units=UnitSystem('mm', 'degree'))
        assert 'replace_format' not in loaded.to_dict()
        assert loaded.to_dict()['entities'] == dumped['entities']

    def test_round_trip_keeps_ops(self):
        sk = _sketch()
        a, b, c, d, ab, bc, cd, da = _square(sk)
        extra = sk.line(a, b, name='AB2')
        sk.replace_entity(ab, extra)
        dumped = sk.to_dict()
        assert dumped['replace_format'] == SKETCH_REPLACE_FORMAT
        assert dumped['replacements'] == [{'old': 'AB', 'new': 'AB2'}]
        loaded = Sketch.from_dict(dumped, units=UnitSystem('mm', 'degree'))
        assert loaded.get_entity('AB') is loaded.get_entity('AB2')
        assert isinstance(loaded.get_entity('AB2'), SketchLine)
        again = loaded.to_dict()
        assert again['replacements'] == dumped['replacements']
        assert again['entities'] == dumped['entities']

    def test_newer_replace_format_is_refused(self):
        sk = _sketch()
        _square(sk)
        payload = sk.to_dict()
        payload['replace_format'] = SKETCH_REPLACE_FORMAT + 1
        with pytest.raises(ReplaceError) as caught:
            Sketch.from_dict(payload)
        assert str(caught.value) == MSG_FORMAT.format(
            reader=SKETCH_REPLACE_FORMAT,
            needed=SKETCH_REPLACE_FORMAT + 1,
        )

    def test_replacements_require_strict_format(self):
        sk = _sketch()
        a, b, c, d, ab, bc, cd, da = _square(sk)
        extra = sk.line(a, b, name='AB2')
        sk.replace_entity(ab, extra)
        base = sk.to_dict()
        missing = dict(base)
        missing.pop('replace_format')
        with pytest.raises(ReplaceError) as caught:
            Sketch.from_dict(missing)
        assert str(caught.value) == MSG_FORMAT_REQUIRED
        for raw in (True, 1.9, '1', 0, -1):
            payload = dict(base)
            payload['replace_format'] = raw
            with pytest.raises(ReplaceError) as caught:
                Sketch.from_dict(payload)
            if isinstance(raw, int) and not isinstance(raw, bool):
                assert str(caught.value) == MSG_FORMAT.format(
                    reader=SKETCH_REPLACE_FORMAT, needed=raw,
                )
            else:
                assert str(caught.value) == MSG_FORMAT_INT.format(raw=raw)

    def test_malformed_replacement_records_are_refused(self):
        sk = _sketch()
        a, b, c, d, ab, bc, cd, da = _square(sk)
        extra = sk.line(a, b, name='AB2')
        sk.replace_entity(ab, extra)
        base = sk.to_dict()
        for rec in (
            'AB',
            {'old': '', 'new': 'AB2'},
            {'old': 'AB', 'new': ''},
            {'old': 1, 'new': 'AB2'},
            {'old': 'AB', 'new': None},
            {'new': 'AB2'},
        ):
            payload = dict(base)
            payload['replacements'] = [rec]
            with pytest.raises(ReplaceError) as caught:
                Sketch.from_dict(payload)
            assert str(caught.value) == MSG_RECORD
        payload = dict(base)
        payload['replacements'] = {'old': 'AB', 'new': 'AB2'}
        with pytest.raises(ReplaceError) as caught:
            Sketch.from_dict(payload)
        assert str(caught.value) == MSG_RECORD

    def test_dangling_alias_new_is_refused(self):
        sk = _sketch()
        a, b, c, d, ab, bc, cd, da = _square(sk)
        extra = sk.line(a, b, name='AB2')
        sk.replace_entity(ab, extra)
        payload = sk.to_dict()
        payload['replacements'] = [{'old': 'AB', 'new': 'nope'}]
        with pytest.raises(ReplaceError) as caught:
            Sketch.from_dict(payload)
        assert str(caught.value) == MSG_ALIAS_NEW

    def test_chained_replace_round_trip(self):
        sk = _sketch()
        a, b, c, d, ab, bc, cd, da = _square(sk)
        ab2 = sk.line(a, b, name='AB2')
        ab3 = sk.line(a, b, name='AB3')
        sk.replace_entity(ab, ab2)
        sk.replace_entity(ab2, ab3)
        assert sk.get_entity('AB') is ab3
        assert sk.get_entity('AB2') is ab3
        dumped = json.loads(json.dumps(sk.to_dict()))
        assert dumped['replacements'] == [
            {'old': 'AB', 'new': 'AB2'},
            {'old': 'AB2', 'new': 'AB3'},
        ]
        loaded = Sketch.from_dict(dumped, units=UnitSystem('mm', 'degree'))
        assert loaded.get_entity('AB') is loaded.get_entity('AB3')
        assert loaded.get_entity('AB2') is loaded.get_entity('AB3')
        assert isinstance(loaded.get_entity('AB3'), SketchLine)
        assert _durable(loaded.to_dict()) == _durable(sk.to_dict())
        assert _dict_hash(_durable(loaded.to_dict())) == _dict_hash(
            _durable(sk.to_dict()),
        )

    def test_replacement_cycle_is_refused(self):
        sk = _sketch()
        _square(sk)
        payload = sk.to_dict()
        payload['replace_format'] = SKETCH_REPLACE_FORMAT
        payload['replacements'] = [
            {'old': 'Ghost1', 'new': 'Ghost2'},
            {'old': 'Ghost2', 'new': 'Ghost1'},
        ]
        with pytest.raises(ReplaceError) as caught:
            Sketch.from_dict(payload)
        assert str(caught.value) == MSG_ALIAS_CYCLE
        assert 'replace_format' not in sk.to_dict()

    def test_pickle_and_deepcopy(self):
        sk = _sketch()
        a, b, c, d, ab, bc, cd, da = _square(sk)
        extra = sk.line(a, b, name='AB2')
        sk.replace_entity(ab, extra)
        cloned = pickle.loads(pickle.dumps(sk))
        assert cloned.get_entity('AB') is cloned.get_entity('AB2')
        deep = copy.deepcopy(sk)
        assert deep._replace_ops == sk._replace_ops

    def test_source_round_trip_keeps_hash(self):
        source = """\
from kenforma.part import Material, Part
from kenforma.units import UnitSystem, mm
part = Part(name='pad', units=UnitSystem('mm', 'degree'),
            material=Material.aluminum())
@part.sketch(part.XY_plane)
def profile(sk):
    a = sk.point(0 * mm, 0 * mm, name='A')
    b = sk.point(10 * mm, 0 * mm, name='B')
    c = sk.point(10 * mm, 10 * mm, name='C')
    d = sk.point(0 * mm, 10 * mm, name='D')
    ab = sk.line(a, b, name='AB')
    sk.line(b, c, name='BC')
    sk.line(c, d, name='CD')
    sk.line(d, a, name='DA')
    extra = sk.line(a, b, name='AB2')
    sk.constrain(sk.length(ab) == 10 * mm)
    sk.replace_entity(ab, extra)
    return sk
part.extrude(profile, depth=3 * mm, name='Pad')
"""
        first = KenformaRunner().run_source(source, file_path='pad.kenforma')
        second = KenformaRunner().run_source(source, file_path='pad.kenforma')
        assert first.part is not None and second.part is not None
        assert first.part.geometry_hash == second.part.geometry_hash
        sk = first.part.features[0].params['sketch']
        assert sk.get_entity('AB') is sk.get_entity('AB2')
        dumped = json.loads(json.dumps(sk.to_dict()))
        loaded = Sketch.from_dict(dumped, units=UnitSystem('mm', 'degree'))
        assert _durable(loaded.to_dict()) == _durable(sk.to_dict())
        assert _dict_hash(_durable(loaded.to_dict())) == _dict_hash(
            _durable(sk.to_dict()),
        )
        assert [
            (expr.kind, getattr(expr.lhs, 'name', None))
            for expr in sk.constraints
        ] == [
            (expr.kind, getattr(expr.lhs, 'name', None))
            for expr in second.part.features[0].params['sketch'].constraints
        ]

    def test_replace_changes_hash_via_to_dict(self):
        sk = _sketch()
        a, b, c, d, ab, bc, cd, da = _square(sk)
        extra = sk.line(a, b, name='AB2')
        sk.constrain(sk.length(ab) == 10.0 * mm)
        before = sk.to_dict()
        before_hash = _dict_hash(before)
        sk.replace_entity(ab, extra)
        after = sk.to_dict()
        assert _dict_hash(after) != before_hash
        assert after['replacements'] == [{'old': 'AB', 'new': 'AB2'}]
        loaded = Sketch.from_dict(
            json.loads(json.dumps(after)), units=UnitSystem('mm', 'degree'),
        )
        assert _dict_hash(_durable(loaded.to_dict())) == _dict_hash(
            _durable(after),
        )

    def test_replace_writes_min_reader(self):
        from kenforma.geometry.reference import ReferenceGeometryError
        from kenforma.part import Material, Part

        part = Part(
            name='pad',
            units=UnitSystem('mm', 'degree'),
            material=Material.aluminum(),
        )

        @part.sketch(part.XY_plane)
        def profile(sk):
            a, b, c, d, ab, bc, cd, da = _square(sk)
            extra = sk.line(a, b, name='AB2')
            sk.replace_entity(ab, extra)
            return sk

        part.extrude(profile, depth=3 * mm, name='Pad')
        assert dump_min_reader(part) == PART_READER_REPLACE
        dumped = part.to_dict()
        assert dumped['min_reader'] == PART_READER_REPLACE
        require_min_reader(dumped)
        import kenforma.part as part_mod
        previous = part_mod.PART_READER_VERSION
        try:
            part_mod.PART_READER_VERSION = 2
            with pytest.raises(ReferenceGeometryError) as caught:
                require_min_reader(dumped)
            assert caught.value.code == 'min_reader'
        finally:
            part_mod.PART_READER_VERSION = previous
        plain = Part(
            name='plain',
            units=UnitSystem('mm', 'degree'),
            material=Material.aluminum(),
        )

        @plain.sketch(plain.XY_plane)
        def box(sk):
            _square(sk)
            return sk

        assert dump_min_reader(plain) is None
        assert 'min_reader' not in plain.to_dict()


class TestExistingHashesUnchanged:
    @pytest.mark.parametrize('name', (
        'first_hour', 'filleted_block', 'cut_plate', 'open_box',
    ))
    def test_shipped_example_hash(self, name):
        result = KenformaRunner().run(f'examples/{name}.kenforma')
        assert result.part is not None, result.errors
        assert part_geometry_hash(result.part) == EXAMPLE_HASHES[name]


class TestJsonRoundTrip:
    def test_json_dump_matches_to_dict(self):
        sk = _sketch()
        a, b, c, d, ab, bc, cd, da = _square(sk)
        extra = sk.line(a, b, name='AB2')
        sk.replace_entity(ab, extra)
        dumped = sk.to_dict()
        text = json.dumps(dumped, sort_keys=True)
        loaded = Sketch.from_dict(
            json.loads(text), units=UnitSystem('mm', 'degree'),
        )
        assert loaded.to_dict()['replacements'] == dumped['replacements']
