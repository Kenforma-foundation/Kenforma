"""A14: link a sketch dimension to a part custom property.

``sk.constrain(sk.distance(a, b) == part.prop('Width'))``.
The table is a save-format extension: old dumps omit
``property_format`` / ``properties`` and load as empty.
"""

from __future__ import annotations

import json
import math
import pickle
import re
from pathlib import Path

import pytest

from kenforma.geometry.hashing import GEOMETRY_HASH_VERSION, part_geometry_hash
from kenforma.part import Material, Part
from kenforma.part._properties import (
    PROPERTY_FORMAT,
    PROPERTY_FORMAT_UNSUPPORTED,
    PROPERTY_NOT_NUMERIC,
    PROPERTY_UNIT_MISMATCH_ANGLE,
    PROPERTY_UNIT_MISMATCH_LENGTH,
    UNKNOWN_PROPERTY,
    PropertyRef,
    apply_sketch_property_links,
    require_property_format,
)
from kenforma.sketch import Sketch, SketchPlane
from kenforma.solver import ConstraintSolver, ConstraintSystemStatus
from kenforma.units import UnitSystem, degree, mm

FIXTURES = Path(__file__).parent / 'fixtures' / 'part_properties'


def _part(name='block'):
    return Part(
        units=UnitSystem(length=mm, angle=degree),
        name=name,
        material=Material.aluminum(),
    )


def _linked_distance(part, width=20.0 * mm, seed=10.0 * mm, name='profile'):
    part.set_prop('Width', width)
    zero = 0.0 * mm

    @part.sketch(part.XY_plane, name=name)
    def profile(sk, zero=zero, seed=seed):
        a = sk.point(zero, zero, name='A')
        b = sk.point(seed, zero, name='B')
        line = sk.line(a, b, name='AB')
        sk.constrain(
            sk.fixed_point(a),
            sk.horizontal(line),
            sk.distance(a, b) == part.prop('Width'),
        )
        return sk

    return profile()


def _solve(sketch):
    result = ConstraintSolver().solve(sketch)
    assert result.converged, result.summary()
    assert result.system_status is ConstraintSystemStatus.WELL_CONSTRAINED
    return result


def test_link_solves_to_property_value():
    part = _part()
    sketch = _linked_distance(part, width=20.0 * mm, seed=10.0 * mm)
    result = _solve(sketch)
    x, y = result.positions['B']
    assert math.hypot(x - 0.020, y) <= 1e-9


def test_property_change_propagates():
    part = _part()
    sketch = _linked_distance(part, width=20.0 * mm, seed=10.0 * mm)
    first = _solve(sketch)
    assert math.hypot(first.positions['B'][0] - 0.020, first.positions['B'][1]) <= 1e-9

    part.set_prop('Width', 35.0 * mm)
    second = _solve(sketch)
    assert math.hypot(second.positions['B'][0] - 0.035, second.positions['B'][1]) <= 1e-9


def test_set_prop_re_solves_linked_sketch():
    part = _part()
    sketch = _linked_distance(part, width=20.0 * mm, seed=10.0 * mm)
    _solve(sketch)
    part.set_prop('Width', 40.0 * mm)
    again = ConstraintSolver().solve(sketch)
    assert again.converged
    assert math.hypot(again.positions['B'][0] - 0.040, again.positions['B'][1]) <= 1e-9


def test_length_link_solves():
    part = _part()
    part.set_prop('Width', 25.0 * mm)
    zero = 0.0 * mm

    @part.sketch(part.XY_plane)
    def profile(sk):
        a = sk.point(zero, zero, name='A')
        b = sk.point(8.0 * mm, zero, name='B')
        line = sk.line(a, b, name='AB')
        sk.constrain(
            sk.fixed_point(a),
            sk.horizontal(line),
            sk.length(line) == part.prop('Width'),
        )
        return sk

    result = _solve(profile())
    assert math.hypot(result.positions['B'][0] - 0.025, result.positions['B'][1]) <= 1e-9


def test_angle_link_solves():
    part = _part()
    part.set_prop('Tilt', 90.0 * degree)
    zero = 0.0 * mm

    @part.sketch(part.XY_plane)
    def profile(sk):
        o = sk.point(zero, zero, name='O')
        a = sk.point(10.0 * mm, zero, name='A')
        b = sk.point(10.0 * mm, 4.0 * mm, name='B')
        la = sk.line(o, a, name='OA')
        lb = sk.line(o, b, name='OB')
        sk.constrain(
            sk.fixed_point(o),
            sk.horizontal(la),
            sk.length(la) == 10.0 * mm,
            sk.length(lb) == 10.0 * mm,
            sk.angle(la, lb) == part.prop('Tilt'),
        )
        return sk

    result = _solve(profile())
    x, y = result.positions['B']
    assert math.hypot(x, y - 0.010) <= 1e-7


def _exact(exc, message):
    return pytest.raises(exc, match='^' + re.escape(message) + '$')


def test_unknown_property_refused():
    part = _part()
    with _exact(ValueError, UNKNOWN_PROPERTY.format(name='Width')):
        part.prop('Width')


def test_non_numeric_value_refused():
    part = _part()
    with _exact(TypeError, PROPERTY_NOT_NUMERIC.format(name='Width', got='str')):
        part.set_prop('Width', 'wide')


def test_bare_number_refused():
    part = _part()
    with _exact(TypeError, PROPERTY_NOT_NUMERIC.format(name='Width', got='int')):
        part.set_prop('Width', 20)


def test_unit_mismatch_angle_on_distance():
    part = _part()
    part.set_prop('Tilt', 45.0 * degree)
    zero = 0.0 * mm

    @part.sketch(part.XY_plane)
    def profile(sk):
        a = sk.point(zero, zero, name='A')
        b = sk.point(10.0 * mm, zero, name='B')
        with _exact(TypeError, PROPERTY_UNIT_MISMATCH_LENGTH.format(name='Tilt')):
            sk.constrain(sk.distance(a, b) == part.prop('Tilt'))
        return sk

    profile()


def test_unit_mismatch_length_on_angle():
    part = _part()
    part.set_prop('Width', 20.0 * mm)
    zero = 0.0 * mm

    @part.sketch(part.XY_plane)
    def profile(sk):
        o = sk.point(zero, zero, name='O')
        a = sk.point(10.0 * mm, zero, name='A')
        b = sk.point(zero, 10.0 * mm, name='B')
        la = sk.line(o, a, name='OA')
        lb = sk.line(o, b, name='OB')
        with _exact(TypeError, PROPERTY_UNIT_MISMATCH_ANGLE.format(name='Width')):
            sk.constrain(sk.angle(la, lb) == part.prop('Width'))
        return sk

    profile()


def test_set_prop_refuses_unit_change_that_breaks_a_link():
    part = _part()
    _linked_distance(part)
    with _exact(TypeError, PROPERTY_UNIT_MISMATCH_LENGTH.format(name='Width')):
        part.set_prop('Width', 45.0 * degree)
    assert part.prop('Width').to(mm).magnitude == pytest.approx(20.0)


def test_prop_is_a_live_ref():
    part = _part()
    part.set_prop('Width', 20.0 * mm)
    ref = part.prop('Width')
    assert isinstance(ref, PropertyRef)
    assert ref.name == 'Width'
    assert ref.to(mm).magnitude == pytest.approx(20.0)
    part.set_prop('Width', 12.0 * mm)
    assert ref.to(mm).magnitude == pytest.approx(12.0)


def test_pickle_roundtrip_keeps_link():
    part = _part()
    _linked_distance(part, width=20.0 * mm)
    loaded = pickle.loads(pickle.dumps(part))
    assert loaded.prop('Width').to(mm).magnitude == pytest.approx(20.0)
    node = next(n for n in loaded.features if n.kind == 'sketch')
    restored = node.params['sketch']
    result = _solve(restored)
    assert math.hypot(result.positions['B'][0] - 0.020, result.positions['B'][1]) <= 1e-9
    loaded.set_prop('Width', 30.0 * mm)
    moved = _solve(restored)
    assert math.hypot(moved.positions['B'][0] - 0.030, moved.positions['B'][1]) <= 1e-9


def test_old_pickle_without_properties_loads():
    part = _part()
    state = dict(part.__dict__)
    state.pop('_properties', None)
    loaded = Part.__new__(Part)
    loaded.__setstate__(state)
    assert loaded.property_table() == {}
    with _exact(ValueError, UNKNOWN_PROPERTY.format(name='Width')):
        loaded.prop('Width')
    loaded.set_prop('Width', 5.0 * mm)
    assert loaded.prop('Width').to(mm).magnitude == pytest.approx(5.0)


def test_to_dict_omits_properties_when_empty():
    part = _part(name='pre_prop')
    dumped = part.to_dict()
    assert 'property_format' not in dumped
    assert 'properties' not in dumped
    assert set(dumped) == {
        'active_configuration',
        'configuration_table',
        'configurations',
        'features',
        'material',
        'n_features',
        'name',
    }


def test_to_dict_load_properties_roundtrip():
    part = _part()
    part.set_prop('Width', 20.0 * mm)
    part.set_prop('Tilt', 45.0 * degree)
    dumped = part.to_dict()
    assert dumped['property_format'] == PROPERTY_FORMAT
    assert 'Width' in dumped['properties']
    payload = json.loads(json.dumps(dumped))
    other = _part(name='restored')
    other.load_properties(payload)
    assert other.prop('Width').to(mm).magnitude == pytest.approx(20.0)
    assert other.prop('Tilt').to(degree).magnitude == pytest.approx(45.0)


def test_old_to_dict_fixture_loads():
    payload = json.loads(
        (FIXTURES / 'pre_prop_part.json').read_text(encoding='utf-8'))
    assert 'property_format' not in payload
    assert 'properties' not in payload
    part = _part(name='from_old')
    part.load_properties(payload)
    assert part.property_table() == {}
    assert require_property_format(payload) == 0


def test_future_property_format_refused():
    part = _part()
    with _exact(ValueError, PROPERTY_FORMAT_UNSUPPORTED.format(got=2)):
        part.load_properties({'property_format': 2, 'properties': {}})


def test_sketch_to_dict_omits_links_when_empty():
    sketch = Sketch(
        plane=SketchPlane.XY,
        units=UnitSystem('mm', 'degree'),
        name='profile',
    )
    dumped = sketch.to_dict()
    assert dumped == json.loads(
        (FIXTURES / 'pre_prop_sketch.json').read_text(encoding='utf-8'))
    assert 'property_format' not in dumped
    assert 'property_links' not in dumped


def test_sketch_to_dict_writes_property_links():
    part = _part()
    sketch = _linked_distance(part)
    dumped = sketch.to_dict()
    assert dumped['property_format'] == PROPERTY_FORMAT
    assert dumped['property_links'] == [{'index': 2, 'name': 'Width'}]
    clone = _part(name='clone')
    clone.set_prop('Width', 20.0 * mm)
    other = _linked_distance(clone, name='other')
    for expr in other._constraints:
        if getattr(expr.value, 'is_part_property', False):
            expr.value = None
    apply_sketch_property_links(other, dumped, clone)
    result = _solve(other)
    assert math.hypot(result.positions['B'][0] - 0.020, result.positions['B'][1]) <= 1e-9


def test_sketch_future_property_format_refused():
    sketch = Sketch(plane=SketchPlane.XY, units=UnitSystem('mm', 'degree'))
    part = _part()
    part.set_prop('Width', 20.0 * mm)
    with _exact(ValueError, PROPERTY_FORMAT_UNSUPPORTED.format(got=9)):
        apply_sketch_property_links(
            sketch,
            {'property_format': 9, 'property_links': []},
            part,
        )


def test_existing_hashes_unchanged_without_properties():
    assert GEOMETRY_HASH_VERSION == 1
    part = _part(name='hash_box')
    zero = 0.0 * mm
    side = 10.0 * mm

    @part.sketch(part.XY_plane)
    def profile(sk):
        sk.polyline(
            [(zero, zero), (side, zero), (side, side), (zero, side)],
            name='outline',
        )
        return sk

    part.extrude(profile, depth=5.0 * mm, name='Pad')
    dumped = part.to_dict()
    assert 'properties' not in dumped
    assert 'property_format' not in dumped
    digest = part_geometry_hash(part)
    assert digest.startswith('sha256:')
    clone = pickle.loads(pickle.dumps(part))
    assert part_geometry_hash(clone) == digest
