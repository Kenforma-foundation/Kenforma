"""Live convert: persist the source edge and re-derive on rebuild.

A13. ``sk.convert(part.edge(...), live=True)`` writes the source
identifier. ``live=False`` (default) stays fixed geometry. Old
``to_dict`` dumps without ``convert_format`` load unchanged.
"""

from __future__ import annotations

import json
import pickle
from pathlib import Path
from types import SimpleNamespace

import pytest

from kenforma.geometry.hashing import part_geometry_hash
from kenforma.part import Material, Part
from kenforma.sketch import (
    ConvertError,
    ConvertSource,
    LIVE_CONVERT_SOURCE_MISSING,
    SKETCH_CONVERT_FORMAT,
    Sketch,
    SketchLine,
    SketchPlane,
)
from kenforma.sketch._convert import live_convert_entities, rebuild_live_converts
from kenforma.units import UnitSystem, degree, mm


_FIXTURE = (
    Path(__file__).resolve().parent
    / 'fixtures' / 'sketch_convert' / 'pre_live_convert.json')

_MISSING = "Cannot convert 'Face3.E2': the source edge is missing."


def _units():
    return UnitSystem(length=mm, angle=degree)


def _part(name='live'):
    return Part(
        name=name,
        units=_units(),
        material=Material.aluminum(),
    )


def _xz_sketch():
    return Sketch(plane=SketchPlane.XZ, units=_units(), name='converted')


def _top_edge(z_m, ident='Face3.E2'):
    return ConvertSource(
        ident, 'line',
        (0.0, 0.0, z_m), (0.02, 0.0, z_m),
    )


def _host(edge):
    edges = {edge.identifier: edge}

    def named_edge(ident):
        if ident not in edges:
            raise KeyError(ident)
        return edges[ident]

    host = SimpleNamespace(named_edge=named_edge, edges=edges)
    return host


def _converted_line(sketch):
    lines = [e for e in sketch.entities if isinstance(e, SketchLine)]
    assert len(lines) == 1
    return lines[0]


class TestLiterals:
    def test_missing_source_string_is_exact(self):
        assert LIVE_CONVERT_SOURCE_MISSING == (
            "Cannot convert '{ident}': the source edge is missing.")
        assert LIVE_CONVERT_SOURCE_MISSING.format(ident='Face3.E2') == _MISSING
        assert SKETCH_CONVERT_FORMAT == 1


class TestLiveFalseDefault:
    def test_default_is_not_live_and_to_dict_omits_source(self):
        sk = _xz_sketch()
        entity = sk.convert(_top_edge(0.005))
        assert entity.convert_live is False
        assert entity.convert_source is None
        payload = sk.to_dict()
        assert 'convert_format' not in payload
        line = next(e for e in payload['entities'] if e['type'] == 'line')
        assert 'convert_source' not in line
        assert 'live' not in line

    def test_live_false_hash_matches_hand_built(self):
        def hand():
            part = _part('hand')

            @part.sketch(part.XZ_plane)
            def profile(sk):
                a = sk.point(0.0 * mm, 5.0 * mm)
                b = sk.point(20.0 * mm, 5.0 * mm)
                sk.line(a, b)
                sk.constrain(sk.fixed_point(a), sk.fixed_point(b))
                return sk

            part.extrude(profile, depth=2.0 * mm, name='Boss')
            return part

        def converted():
            part = _part('conv')

            @part.sketch(part.XZ_plane)
            def profile(sk):
                sk.convert(_top_edge(0.005), live=False)
                return sk

            part.extrude(profile, depth=2.0 * mm, name='Boss')
            return part

        assert part_geometry_hash(hand()) == part_geometry_hash(converted())


class TestSaveLoad:
    def test_round_trip_preserves_the_link(self):
        sk = _xz_sketch()
        host = _host(_top_edge(0.005))
        sk._part = host
        sk.convert(_top_edge(0.005), live=True)
        payload = sk.to_dict()
        assert payload['convert_format'] == SKETCH_CONVERT_FORMAT
        line = next(e for e in payload['entities'] if e['type'] == 'line')
        assert line['convert_source'] == 'Face3.E2'
        assert line['live'] is True

        loaded = Sketch.from_dict(payload, units=_units())
        entity = _converted_line(loaded)
        assert entity.convert_live is True
        assert entity.convert_source == 'Face3.E2'
        assert live_convert_entities(loaded)
        assert entity.start.y == pytest.approx(0.005, abs=1e-12)
        assert entity.end.x == pytest.approx(0.02, abs=1e-12)

        host.edges['Face3.E2'] = _top_edge(0.012)
        rebuild_live_converts(loaded, host)
        assert entity.start.y == pytest.approx(0.012, abs=1e-12)

    def test_pickle_preserves_the_link(self):
        sk = _xz_sketch()
        sk.convert(_top_edge(0.005), live=True)
        cloned = pickle.loads(pickle.dumps(sk))
        entity = _converted_line(cloned)
        assert entity.convert_live is True
        assert entity.convert_source == 'Face3.E2'


class TestRebuild:
    def test_upstream_depth_edit_moves_live_entity(self):
        part = _part()

        @part.sketch(part.XY_plane)
        def pad(sk):
            sk.polyline([
                (0.0 * mm, 0.0 * mm),
                (20.0 * mm, 0.0 * mm),
                (20.0 * mm, 10.0 * mm),
                (0.0 * mm, 10.0 * mm),
            ])
            return sk

        part.extrude(pad, depth=5.0 * mm, name='Pad')

        def _edge(ident):
            z = float(part.get_feature('Pad').params['depth_si'])
            return _top_edge(z, ident)

        part.resolve_convert_source = _edge

        @part.sketch(part.XZ_plane)
        def converted(sk):
            sk.convert(_edge('Face3.E2'), live=True)
            return sk

        sk = converted()
        line = _converted_line(sk)
        assert line.convert_source == 'Face3.E2'
        assert line.start.y == pytest.approx(0.005, abs=1e-12)

        part.get_feature('Pad').params['depth_si'] = 0.012
        part._rebuild_face_registry()
        assert line.start.y == pytest.approx(0.012, abs=1e-12)
        assert line.end.y == pytest.approx(0.012, abs=1e-12)

    def test_live_false_stays_put_after_rebuild(self):
        part = _part()

        @part.sketch(part.XY_plane)
        def pad(sk):
            sk.polyline([
                (0.0 * mm, 0.0 * mm),
                (20.0 * mm, 0.0 * mm),
                (20.0 * mm, 10.0 * mm),
                (0.0 * mm, 10.0 * mm),
            ])
            return sk

        part.extrude(pad, depth=5.0 * mm, name='Pad')

        def _edge(ident):
            z = float(part.get_feature('Pad').params['depth_si'])
            return _top_edge(z, ident)

        part.resolve_convert_source = _edge

        @part.sketch(part.XZ_plane)
        def converted(sk):
            sk.convert(_edge('Face3.E2'), live=False)
            return sk

        line = _converted_line(converted())
        part.get_feature('Pad').params['depth_si'] = 0.012
        part._rebuild_face_registry()
        assert line.start.y == pytest.approx(0.005, abs=1e-12)


class TestMissingSource:
    def test_missing_source_is_exact_refusal(self):
        sk = _xz_sketch()
        host = _host(_top_edge(0.005))
        sk._part = host
        sk.convert(_top_edge(0.005), live=True)
        host.edges.clear()
        with pytest.raises(ConvertError) as caught:
            rebuild_live_converts(sk, host)
        assert str(caught.value) == _MISSING

    def test_convert_of_unknown_identifier_is_the_same_refusal(self):
        sk = _xz_sketch()
        sk._part = _host(_top_edge(0.005, ident='Other.edge_0'))
        with pytest.raises(ConvertError) as caught:
            sk.convert('Face3.E2', live=True)
        assert str(caught.value) == _MISSING

    def test_missing_source_does_not_keep_a_stale_success(self):
        sk = _xz_sketch()
        host = _host(_top_edge(0.005))
        sk._part = host
        line = sk.convert(_top_edge(0.005), live=True)
        before = (line.start.y, line.end.y)
        host.edges.clear()
        with pytest.raises(ConvertError):
            rebuild_live_converts(sk, host)
        assert (line.start.y, line.end.y) == before
        assert line.convert_live is True


class TestOldFormat:
    def test_old_format_fixture_loads(self):
        raw = _FIXTURE.read_text(encoding='utf-8')
        payload = json.loads(raw)
        assert 'convert_format' not in payload
        assert 'min_reader' not in payload
        for rec in payload['entities']:
            assert 'live' not in rec
            assert 'convert_source' not in rec
        sk = Sketch.from_dict(payload, units=_units())
        assert live_convert_entities(sk) == []
        line = _converted_line(sk)
        assert line.convert_live is False
        assert line.start.x == pytest.approx(0.0, abs=1e-12)
        assert line.end.x == pytest.approx(0.02, abs=1e-12)
        assert 'convert_format' not in sk.to_dict()

    def test_newer_convert_format_is_refused(self):
        payload = json.loads(_FIXTURE.read_text(encoding='utf-8'))
        payload['convert_format'] = SKETCH_CONVERT_FORMAT + 1
        with pytest.raises(ConvertError, match='convert_format'):
            Sketch.from_dict(payload, units=_units())


class TestPartEdge:
    def test_edge_is_named_edge(self):
        part = _part()
        with pytest.raises(ValueError, match='Not an edge identifier'):
            part.edge('Face3.E2')
        with pytest.raises(ValueError, match='Not an edge identifier'):
            part.named_edge('Face3.E2')
