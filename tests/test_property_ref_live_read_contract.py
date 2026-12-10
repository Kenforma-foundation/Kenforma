"""Retained PropertyRef read delegates across value and unit replacement.

``Part.prop`` already returns a live :class:`~kenforma.part._properties.PropertyRef`
whose ``quantity``, ``magnitude``, ``units``, ``dimensionality``,
``to``, ``to_base_units``, ``resolve_for``, ``require_dimension``, and
``repr`` look up the current table. Existing
``tests/test_part_prop_link.py`` checks ``ref.name`` and
``ref.to(mm).magnitude`` across an mm-to-mm ``set_prop``.
``tests/test_property_load_refusal_contract.py`` covers load errors,
no-write history, and linked-sketch rebinding.

This module pins the remaining retained-handle read protocol:

* one handle observes mm → inch and degree → radian ``set_prop``
  replacements, including stored magnitude/unit and converted
  physical values
* display ``UnitSystem`` preferences do not rewrite those stored
  delegates
* known length/angle ``require_dimension`` kinds and ``resolve_for``
  accept matching quantities and refuse mismatches with the current
  independent TypeError sentences; a retained handle's resolver is
  not a first-call cache across ``set_prop``, codec load, or
  clear/recreate
* an unlinked retained handle re-classifies length → angle and
  angle → length on ``set_prop`` rather than caching the first
  dimension; ``resolve_for`` matches the current table cell by value
* a current-format codec load, the current-format clear envelope, and
  a later ``set_prop`` recreation are visible through that same handle
* getters, ``repr``, and refused unknown-name reads leave the table,
  authoring counters, and undo/redo untouched

No OCC, no solver, no sketch constraints, no save-format or public-API
change. Quantity cells use the existing codec. Messages are independent
literals, not production formatters. ``quantity()`` returns the stored
Quantity today; these tests do not invent a copy contract and do not
treat ``ito()`` as an edit path.
"""

from __future__ import annotations

import math

import pytest

from kenforma.part import Material, Part
from kenforma.part._properties import PropertyRef
from kenforma.part.configuration import encode_override_value
from kenforma.units import UnitSystem, degree, inch, mm, radian


# Independent physical oracles. International inch; radian from π.
MM_PER_INCH = 25.4
M_PER_MM = 0.001
M_PER_INCH = MM_PER_INCH * M_PER_MM
RAD_PER_DEGREE = math.pi / 180.0
DEGREE_PER_RADIAN = 180.0 / math.pi

SEED_WIDTH_MM = 20.0
REPLACEMENT_WIDTH_INCH = 1.0
CODEC_WIDTH_INCH = 2.0
RECREATED_WIDTH_MM = 12.0
SEED_TILT_DEG = 90.0
REPLACEMENT_TILT_RAD = 1.0
RECLASS_WIDTH_DEG = 45.0
RECLASS_TILT_MM = 8.0

WIDTH_UNKNOWN = "Unknown part property 'Width'."
TILT_UNKNOWN = "Unknown part property 'Tilt'."
WIDTH_LENGTH_FOR_ANGLE = (
    "Property 'Width' is a length; an angle dimension requires an "
    "angle Quantity (e.g. 45 * degree)."
)
TILT_ANGLE_FOR_LENGTH = (
    "Property 'Tilt' is an angle; a length dimension requires a "
    "length Quantity (e.g. 20 * mm)."
)
WIDTH_ANGLE_FOR_LENGTH = (
    "Property 'Width' is an angle; a length dimension requires a "
    "length Quantity (e.g. 20 * mm)."
)
TILT_LENGTH_FOR_ANGLE = (
    "Property 'Tilt' is a length; an angle dimension requires an "
    "angle Quantity (e.g. 45 * degree)."
)

# Current known mapping. Not imported from production DIMENSION_NEED.
# Unknown kinds are not a policy this module invents.
LENGTH_DIMENSION_KINDS = (
    'length',
    'distance',
    'radius',
    'length_difference',
    'above',
    'left_of',
    'taller',
    'inside',
)
ANGLE_DIMENSION_KINDS = (
    'angle',
    'start_angle',
    'sweep_angle',
)

UNIT_MM = 'mm'
UNIT_INCH = 'in'
UNIT_METER = 'm'
UNIT_DEG = 'deg'
UNIT_RAD = 'rad'
LENGTH_DIMENSIONALITY = '[length]'
# Pint treats degree/radian as dimensionless. Do not invent [angle].
ANGLE_DIMENSIONALITY = 'dimensionless'

WIDTH_REPR = "PropertyRef('Width')"
TILT_REPR = "PropertyRef('Tilt')"
SEEDED_UNDO = 'seeded-undo'
SEEDED_REDO = 'seeded-redo'
CURRENT_PROPERTY_FORMAT = 1


def _part(name='block', *, length=mm, angle=degree):
    return Part(
        units=UnitSystem(length=length, angle=angle),
        name=name,
        material=Material.aluminum(),
    )


def _qty_scalars(qty):
    """Detached (magnitude, pretty-unit). Not a Quantity alias."""
    return (float(qty.magnitude), f'{qty.units:~P}')


def _table_scalars(part):
    table = part.property_table()
    return {name: _qty_scalars(qty) for name, qty in table.items()}


def _counters_copy(counters):
    return dict(counters or {})


def _history_snap_picture(snap):
    if not isinstance(snap, dict):
        return snap
    return {
        'kind': snap.get('kind'),
        'keys': tuple(sorted(snap)),
        'counters': _counters_copy(snap.get('counters')),
    }


def _newest_snap(stack):
    if not stack:
        return None
    return stack[-1]


def _picture(part):
    features = tuple(part.features)
    undo_top = _newest_snap(part._undo_stack)
    redo_top = _newest_snap(part._redo_stack)
    return {
        'table': _table_scalars(part),
        'table_id': id(part._properties),
        'table_keys': tuple(part.property_table()),
        'n': part.n_features,
        'list_id': id(part._features),
        'ids': tuple(id(node) for node in features),
        'order': tuple(
            (getattr(node, 'name', None), getattr(node, 'kind', None))
            for node in features
        ),
        'counters': _counters_copy(part._counters),
        'undo': part.undo_history,
        'redo': part.redo_history,
        'can_undo': part.can_undo,
        'can_redo': part.can_redo,
        'undo_ids': tuple(id(snap) for snap in part._undo_stack),
        'redo_ids': tuple(id(snap) for snap in part._redo_stack),
        'undo_list_id': id(part._undo_stack),
        'redo_list_id': id(part._redo_stack),
        'undo_n': len(part._undo_stack),
        'redo_n': len(part._redo_stack),
        'undo_top': _history_snap_picture(undo_top),
        'redo_top': _history_snap_picture(redo_top),
        'undo_top_id': None if undo_top is None else id(undo_top),
        'redo_top_id': None if redo_top is None else id(redo_top),
        'name': part.name,
        'units_length': f'{part.units.length:~P}',
        'units_angle': f'{part.units.angle:~P}',
        'material_name': part.material.name,
    }


def _assert_picture(part, before):
    after = _picture(part)
    assert after == before
    assert after['counters'] is not part._counters
    assert before['counters'] is not part._counters
    undo_top = _newest_snap(part._undo_stack)
    redo_top = _newest_snap(part._redo_stack)
    assert undo_top is not None
    assert redo_top is not None
    assert before['undo_top']['counters'] is not undo_top.get('counters')
    assert after['undo_top']['counters'] is not undo_top.get('counters')
    assert before['redo_top']['counters'] is not redo_top.get('counters')
    assert after['redo_top']['counters'] is not redo_top.get('counters')
    assert after['undo_top_id'] == id(undo_top)
    assert after['redo_top_id'] == id(redo_top)


def _plant_history(part):
    """Seed undo/redo so an empty-stack no-op cannot pass as unchanged."""
    undo_sentinel = {
        'counters': _counters_copy(part._counters),
        'kind': SEEDED_UNDO,
    }
    redo_sentinel = {
        'counters': _counters_copy(part._counters),
        'kind': SEEDED_REDO,
    }
    part._undo_stack.append(undo_sentinel)
    part._undo_labels.append(SEEDED_UNDO)
    part._redo_stack.append(redo_sentinel)
    part._redo_labels.append(SEEDED_REDO)
    assert part.undo_history == (SEEDED_UNDO,)
    assert part.redo_history == (SEEDED_REDO,)
    assert part.can_undo is True
    assert part.can_redo is True
    assert part._undo_stack[-1] is undo_sentinel
    assert part._redo_stack[-1] is redo_sentinel
    return undo_sentinel, redo_sentinel


def _encode_qty(qty):
    return encode_override_value(qty)


def _current_format(properties):
    return {
        'property_format': CURRENT_PROPERTY_FORMAT,
        'properties': properties,
    }


def _clear_envelope():
    """Current-format missing-``properties`` clear. Not a legacy no-op."""
    return {'property_format': CURRENT_PROPERTY_FORMAT}


def _refuse(call, exc_type, message):
    with pytest.raises(exc_type) as caught:
        call()
    assert type(caught.value) is exc_type
    assert str(caught.value) == message
    return caught


def _assert_length_resolve(ref, part, *, magnitude, unit_text):
    """Live ``resolve_for`` / ``require_dimension`` for a length cell.

    Exact stored magnitude and pretty-unit, not a cached first Quantity.
    """
    stored = part.property_table()['Width']
    resolved = ref.resolve_for('length')
    assert resolved == stored
    assert float(resolved.magnitude) == float(magnitude)
    assert f'{resolved.units:~P}' == unit_text
    assert _qty_scalars(resolved) == (float(magnitude), unit_text)
    assert ref.require_dimension('distance') is None
    _refuse(
        lambda: ref.resolve_for('angle'),
        TypeError,
        WIDTH_LENGTH_FOR_ANGLE,
    )
    _refuse(
        lambda: ref.require_dimension('angle'),
        TypeError,
        WIDTH_LENGTH_FOR_ANGLE,
    )


def _assert_angle_resolve(ref, part, *, magnitude, unit_text):
    """Live ``resolve_for`` / ``require_dimension`` for an angle cell."""
    stored = part.property_table()['Tilt']
    resolved = ref.resolve_for('angle')
    assert resolved == stored
    assert float(resolved.magnitude) == float(magnitude)
    assert f'{resolved.units:~P}' == unit_text
    assert _qty_scalars(resolved) == (float(magnitude), unit_text)
    assert ref.require_dimension('angle') is None
    _refuse(
        lambda: ref.resolve_for('length'),
        TypeError,
        TILT_ANGLE_FOR_LENGTH,
    )
    _refuse(
        lambda: ref.require_dimension('distance'),
        TypeError,
        TILT_ANGLE_FOR_LENGTH,
    )


def _assert_width_handle(ref):
    assert isinstance(ref, PropertyRef)
    assert ref.name == 'Width'
    assert ref.is_part_property is True
    assert repr(ref) == WIDTH_REPR


def _assert_tilt_handle(ref):
    assert isinstance(ref, PropertyRef)
    assert ref.name == 'Tilt'
    assert ref.is_part_property is True
    assert repr(ref) == TILT_REPR


def _assert_length_reads(
        ref, part, *, magnitude, unit_text, mm_mag, inch_mag, meter_mag):
    """Stored delegates plus converted physical values for a length cell."""
    _assert_width_handle(ref)
    stored = part.property_table()['Width']
    qty = ref.quantity()
    assert qty is stored
    assert float(qty.magnitude) == pytest.approx(magnitude)
    assert f'{qty.units:~P}' == unit_text
    assert float(ref.magnitude) == pytest.approx(magnitude)
    assert f'{ref.units:~P}' == unit_text
    assert str(ref.dimensionality) == LENGTH_DIMENSIONALITY
    assert qty.check('[length]') is True

    to_mm = ref.to(mm)
    to_in = ref.to(inch)
    to_base = ref.to_base_units()
    assert to_mm is not qty
    assert to_in is not qty
    assert to_base is not qty
    assert float(to_mm.magnitude) == pytest.approx(mm_mag)
    assert f'{to_mm.units:~P}' == UNIT_MM
    assert to_mm.check('[length]') is True
    assert float(to_in.magnitude) == pytest.approx(inch_mag)
    assert f'{to_in.units:~P}' == UNIT_INCH
    assert to_in.check('[length]') is True
    assert float(to_base.magnitude) == pytest.approx(meter_mag)
    assert f'{to_base.units:~P}' == UNIT_METER
    assert to_base.check('[length]') is True
    assert _qty_scalars(stored) == (float(magnitude), unit_text)
    _assert_length_resolve(ref, part, magnitude=magnitude, unit_text=unit_text)


def _assert_angle_reads(
        ref, part, *, magnitude, unit_text, degree_mag, radian_mag):
    """Stored delegates plus converted physical values for an angle cell.

    Pint angle dimensionality is dimensionless. These assertions use
    unit compatibility and conversion, not a custom ``[angle]`` dimension.
    """
    _assert_tilt_handle(ref)
    stored = part.property_table()['Tilt']
    qty = ref.quantity()
    assert qty is stored
    assert float(qty.magnitude) == pytest.approx(magnitude)
    assert f'{qty.units:~P}' == unit_text
    assert float(ref.magnitude) == pytest.approx(magnitude)
    assert f'{ref.units:~P}' == unit_text
    assert str(ref.dimensionality) == ANGLE_DIMENSIONALITY
    assert qty.check('[length]') is False

    to_deg = ref.to(degree)
    to_rad = ref.to(radian)
    to_base = ref.to_base_units()
    assert to_deg is not qty
    assert to_rad is not qty
    assert to_base is not qty
    assert float(to_deg.magnitude) == pytest.approx(degree_mag)
    assert f'{to_deg.units:~P}' == UNIT_DEG
    assert float(to_rad.magnitude) == pytest.approx(radian_mag)
    assert f'{to_rad.units:~P}' == UNIT_RAD
    assert float(to_base.magnitude) == pytest.approx(radian_mag)
    assert f'{to_base.units:~P}' == UNIT_RAD
    assert _qty_scalars(stored) == (float(magnitude), unit_text)
    _assert_angle_resolve(ref, part, magnitude=magnitude, unit_text=unit_text)


def _exercise_length_getters(ref):
    ref.quantity()
    ref.magnitude
    ref.units
    ref.dimensionality
    ref.to(mm)
    ref.to(inch)
    ref.to_base_units()
    repr(ref)


def _exercise_angle_getters(ref):
    ref.quantity()
    ref.magnitude
    ref.units
    ref.dimensionality
    ref.to(degree)
    ref.to(radian)
    ref.to_base_units()
    repr(ref)


def _exercise_unknown_reads(ref):
    _refuse(ref.quantity, ValueError, WIDTH_UNKNOWN)
    _refuse(lambda: ref.to(mm), ValueError, WIDTH_UNKNOWN)
    _refuse(ref.to_base_units, ValueError, WIDTH_UNKNOWN)
    _refuse(lambda: ref.magnitude, ValueError, WIDTH_UNKNOWN)
    _refuse(lambda: ref.units, ValueError, WIDTH_UNKNOWN)
    _refuse(lambda: ref.dimensionality, ValueError, WIDTH_UNKNOWN)
    _refuse(lambda: ref.resolve_for('length'), ValueError, WIDTH_UNKNOWN)
    _refuse(
        lambda: ref.require_dimension('distance'),
        ValueError,
        WIDTH_UNKNOWN,
    )
    assert repr(ref) == WIDTH_REPR


def test_retained_width_ref_reads_mm_to_inch_via_set_prop():
    part = _part()
    part.set_prop('Width', SEED_WIDTH_MM * mm)
    _plant_history(part)
    ref = part.prop('Width')
    held = id(ref)
    before = _picture(part)

    _assert_length_reads(
        ref, part,
        magnitude=SEED_WIDTH_MM,
        unit_text=UNIT_MM,
        mm_mag=SEED_WIDTH_MM,
        inch_mag=SEED_WIDTH_MM / MM_PER_INCH,
        meter_mag=SEED_WIDTH_MM * M_PER_MM,
    )
    _exercise_length_getters(ref)
    _assert_picture(part, before)
    assert id(ref) == held
    assert part.prop('Width') is not ref

    part.set_prop('Width', REPLACEMENT_WIDTH_INCH * inch)
    assert id(ref) == held
    after_write = _picture(part)
    assert after_write['table'] == {
        'Width': (float(REPLACEMENT_WIDTH_INCH), UNIT_INCH),
    }
    assert after_write['table_id'] == before['table_id']
    assert after_write['undo'] == before['undo']
    assert after_write['redo'] == before['redo']
    assert after_write['can_undo'] is before['can_undo']
    assert after_write['can_redo'] is before['can_redo']
    assert after_write['undo_ids'] == before['undo_ids']
    assert after_write['redo_ids'] == before['redo_ids']
    assert after_write['n'] == before['n']
    assert after_write['counters'] == before['counters']

    _assert_length_reads(
        ref, part,
        magnitude=REPLACEMENT_WIDTH_INCH,
        unit_text=UNIT_INCH,
        mm_mag=REPLACEMENT_WIDTH_INCH * MM_PER_INCH,
        inch_mag=REPLACEMENT_WIDTH_INCH,
        meter_mag=REPLACEMENT_WIDTH_INCH * M_PER_INCH,
    )
    _exercise_length_getters(ref)
    _assert_picture(part, after_write)
    assert id(ref) == held


def test_retained_tilt_ref_reads_degree_to_radian_via_set_prop():
    part = _part()
    part.set_prop('Tilt', SEED_TILT_DEG * degree)
    _plant_history(part)
    ref = part.prop('Tilt')
    held = id(ref)
    before = _picture(part)

    _assert_angle_reads(
        ref, part,
        magnitude=SEED_TILT_DEG,
        unit_text=UNIT_DEG,
        degree_mag=SEED_TILT_DEG,
        radian_mag=SEED_TILT_DEG * RAD_PER_DEGREE,
    )
    _exercise_angle_getters(ref)
    _assert_picture(part, before)
    assert id(ref) == held
    assert part.prop('Tilt') is not ref

    part.set_prop('Tilt', REPLACEMENT_TILT_RAD * radian)
    assert id(ref) == held
    after_write = _picture(part)
    assert after_write['table'] == {
        'Tilt': (float(REPLACEMENT_TILT_RAD), UNIT_RAD),
    }
    assert after_write['table_id'] == before['table_id']
    assert after_write['undo'] == before['undo']
    assert after_write['redo'] == before['redo']
    assert after_write['n'] == before['n']

    _assert_angle_reads(
        ref, part,
        magnitude=REPLACEMENT_TILT_RAD,
        unit_text=UNIT_RAD,
        degree_mag=REPLACEMENT_TILT_RAD * DEGREE_PER_RADIAN,
        radian_mag=REPLACEMENT_TILT_RAD,
    )
    _exercise_angle_getters(ref)
    _assert_picture(part, after_write)
    assert id(ref) == held


def test_display_unit_system_does_not_change_stored_delegates():
    part = _part(length=mm, angle=degree)
    part.set_prop('Width', SEED_WIDTH_MM * mm)
    part.set_prop('Tilt', SEED_TILT_DEG * degree)
    _plant_history(part)
    width = part.prop('Width')
    tilt = part.prop('Tilt')
    held_width = id(width)
    held_tilt = id(tilt)
    before = _picture(part)
    assert before['units_length'] == UNIT_MM
    assert before['units_angle'] == UNIT_DEG

    part._units = UnitSystem(length=inch, angle=radian)
    assert f'{part.units.length:~P}' == UNIT_INCH
    assert f'{part.units.angle:~P}' == UNIT_RAD
    assert id(width) == held_width
    assert id(tilt) == held_tilt

    _assert_length_reads(
        width, part,
        magnitude=SEED_WIDTH_MM,
        unit_text=UNIT_MM,
        mm_mag=SEED_WIDTH_MM,
        inch_mag=SEED_WIDTH_MM / MM_PER_INCH,
        meter_mag=SEED_WIDTH_MM * M_PER_MM,
    )
    _assert_angle_reads(
        tilt, part,
        magnitude=SEED_TILT_DEG,
        unit_text=UNIT_DEG,
        degree_mag=SEED_TILT_DEG,
        radian_mag=SEED_TILT_DEG * RAD_PER_DEGREE,
    )
    after = _picture(part)
    assert after['table'] == before['table']
    assert after['table_id'] == before['table_id']
    assert after['undo'] == before['undo']
    assert after['redo'] == before['redo']
    assert after['n'] == before['n']
    assert after['counters'] == before['counters']
    assert after['units_length'] == UNIT_INCH
    assert after['units_angle'] == UNIT_RAD


def test_resolve_for_and_require_dimension_known_kinds():
    part = _part()
    part.set_prop('Width', SEED_WIDTH_MM * mm)
    part.set_prop('Tilt', SEED_TILT_DEG * degree)
    _plant_history(part)
    width = part.prop('Width')
    tilt = part.prop('Tilt')
    held_width = id(width)
    held_tilt = id(tilt)
    before = _picture(part)

    stored_width = width.quantity()
    stored_tilt = tilt.quantity()
    assert width.resolve_for('length') is stored_width
    assert tilt.resolve_for('angle') is stored_tilt
    _refuse(
        lambda: width.resolve_for('angle'),
        TypeError,
        WIDTH_LENGTH_FOR_ANGLE,
    )
    _refuse(
        lambda: tilt.resolve_for('length'),
        TypeError,
        TILT_ANGLE_FOR_LENGTH,
    )

    for kind in LENGTH_DIMENSION_KINDS:
        assert width.require_dimension(kind) is None
        _refuse(
            lambda kind=kind: tilt.require_dimension(kind),
            TypeError,
            TILT_ANGLE_FOR_LENGTH,
        )
    for kind in ANGLE_DIMENSION_KINDS:
        assert tilt.require_dimension(kind) is None
        _refuse(
            lambda kind=kind: width.require_dimension(kind),
            TypeError,
            WIDTH_LENGTH_FOR_ANGLE,
        )

    _exercise_length_getters(width)
    _exercise_angle_getters(tilt)
    _assert_picture(part, before)
    assert id(width) == held_width
    assert id(tilt) == held_tilt
    _assert_length_reads(
        width, part,
        magnitude=SEED_WIDTH_MM,
        unit_text=UNIT_MM,
        mm_mag=SEED_WIDTH_MM,
        inch_mag=SEED_WIDTH_MM / MM_PER_INCH,
        meter_mag=SEED_WIDTH_MM * M_PER_MM,
    )
    _assert_angle_reads(
        tilt, part,
        magnitude=SEED_TILT_DEG,
        unit_text=UNIT_DEG,
        degree_mag=SEED_TILT_DEG,
        radian_mag=SEED_TILT_DEG * RAD_PER_DEGREE,
    )


def test_retained_ref_observes_codec_replacement_clear_and_recreate():
    part = _part()
    part.set_prop('Width', SEED_WIDTH_MM * mm)
    _plant_history(part)
    ref = part.prop('Width')
    held = id(ref)
    before = _picture(part)
    _assert_length_reads(
        ref, part,
        magnitude=SEED_WIDTH_MM,
        unit_text=UNIT_MM,
        mm_mag=SEED_WIDTH_MM,
        inch_mag=SEED_WIDTH_MM / MM_PER_INCH,
        meter_mag=SEED_WIDTH_MM * M_PER_MM,
    )

    payload = _current_format({
        'Width': _encode_qty(CODEC_WIDTH_INCH * inch),
    })
    part.load_properties(payload)
    assert id(ref) == held
    after_load = _picture(part)
    assert after_load['table'] == {
        'Width': (float(CODEC_WIDTH_INCH), UNIT_INCH),
    }
    assert after_load['undo'] == before['undo']
    assert after_load['redo'] == before['redo']
    assert after_load['can_undo'] is before['can_undo']
    assert after_load['can_redo'] is before['can_redo']
    assert after_load['undo_ids'] == before['undo_ids']
    assert after_load['redo_ids'] == before['redo_ids']
    assert after_load['n'] == before['n']
    assert after_load['counters'] == before['counters']

    _assert_length_reads(
        ref, part,
        magnitude=CODEC_WIDTH_INCH,
        unit_text=UNIT_INCH,
        mm_mag=CODEC_WIDTH_INCH * MM_PER_INCH,
        inch_mag=CODEC_WIDTH_INCH,
        meter_mag=CODEC_WIDTH_INCH * M_PER_INCH,
    )
    _exercise_length_getters(ref)
    _assert_picture(part, after_load)

    part.load_properties(_clear_envelope())
    assert id(ref) == held
    after_clear = _picture(part)
    assert after_clear['table'] == {}
    assert after_clear['table_keys'] == ()
    assert after_clear['undo'] == before['undo']
    assert after_clear['redo'] == before['redo']
    assert after_clear['n'] == before['n']
    _exercise_unknown_reads(ref)
    _assert_picture(part, after_clear)
    assert repr(ref) == WIDTH_REPR

    part.set_prop('Width', RECREATED_WIDTH_MM * mm)
    assert id(ref) == held
    after_recreate = _picture(part)
    assert after_recreate['table'] == {
        'Width': (float(RECREATED_WIDTH_MM), UNIT_MM),
    }
    assert after_recreate['undo'] == before['undo']
    assert after_recreate['redo'] == before['redo']
    _assert_length_reads(
        ref, part,
        magnitude=RECREATED_WIDTH_MM,
        unit_text=UNIT_MM,
        mm_mag=RECREATED_WIDTH_MM,
        inch_mag=RECREATED_WIDTH_MM / MM_PER_INCH,
        meter_mag=RECREATED_WIDTH_MM * M_PER_MM,
    )
    _exercise_length_getters(ref)
    _assert_picture(part, after_recreate)
    assert id(ref) == held


def test_getters_repr_and_refused_reads_leave_part_state():
    part = _part()
    part.set_prop('Width', SEED_WIDTH_MM * mm)
    part.set_prop('Tilt', SEED_TILT_DEG * degree)
    _plant_history(part)
    width = part.prop('Width')
    tilt = part.prop('Tilt')
    held_width = id(width)
    held_tilt = id(tilt)
    before = _picture(part)

    _exercise_length_getters(width)
    _exercise_angle_getters(tilt)
    width.resolve_for('length')
    tilt.resolve_for('angle')
    width.require_dimension('distance')
    tilt.require_dimension('angle')
    repr(width)
    repr(tilt)
    _assert_picture(part, before)
    assert id(width) == held_width
    assert id(tilt) == held_tilt

    part.load_properties(_clear_envelope())
    cleared = _picture(part)
    assert cleared['table'] == {}
    _exercise_unknown_reads(width)
    _refuse(lambda: width.resolve_for('length'), ValueError, WIDTH_UNKNOWN)
    _refuse(
        lambda: width.require_dimension('distance'),
        ValueError,
        WIDTH_UNKNOWN,
    )
    _assert_picture(part, cleared)
    assert id(width) == held_width
    assert id(tilt) == held_tilt
    assert repr(tilt) == TILT_REPR
    _refuse(tilt.quantity, ValueError, TILT_UNKNOWN)
    _assert_picture(part, cleared)


def test_retained_resolve_for_and_require_dimension_stay_live():
    """Retained-handle resolver is not a first-call cache.

    Prime ``resolve_for`` / ``require_dimension`` on the seed values,
    then require the same objects to return the fresh table cell after
    (a) mm→inch and degree→radian ``set_prop``, (b) a current-format
    codec reload, and (c) clear then recreate.
    """
    part = _part()
    part.set_prop('Width', SEED_WIDTH_MM * mm)
    part.set_prop('Tilt', SEED_TILT_DEG * degree)
    _plant_history(part)
    width = part.prop('Width')
    tilt = part.prop('Tilt')
    held_width = id(width)
    held_tilt = id(tilt)

    _assert_length_resolve(
        width, part, magnitude=SEED_WIDTH_MM, unit_text=UNIT_MM)
    _assert_angle_resolve(
        tilt, part, magnitude=SEED_TILT_DEG, unit_text=UNIT_DEG)

    # (a) property replacement on the retained handles.
    part.set_prop('Width', REPLACEMENT_WIDTH_INCH * inch)
    part.set_prop('Tilt', REPLACEMENT_TILT_RAD * radian)
    assert id(width) == held_width
    assert id(tilt) == held_tilt
    _assert_length_resolve(
        width, part,
        magnitude=REPLACEMENT_WIDTH_INCH,
        unit_text=UNIT_INCH,
    )
    _assert_angle_resolve(
        tilt, part,
        magnitude=REPLACEMENT_TILT_RAD,
        unit_text=UNIT_RAD,
    )

    # (b) codec reload replaces the table; same handles.
    payload = _current_format({
        'Width': _encode_qty(CODEC_WIDTH_INCH * inch),
        'Tilt': _encode_qty(SEED_TILT_DEG * degree),
    })
    part.load_properties(payload)
    assert id(width) == held_width
    assert id(tilt) == held_tilt
    _assert_length_resolve(
        width, part,
        magnitude=CODEC_WIDTH_INCH,
        unit_text=UNIT_INCH,
    )
    _assert_angle_resolve(
        tilt, part, magnitude=SEED_TILT_DEG, unit_text=UNIT_DEG)

    # (c) current-format clear, then recreate Width on the same handle.
    part.load_properties(_clear_envelope())
    assert id(width) == held_width
    _refuse(lambda: width.resolve_for('length'), ValueError, WIDTH_UNKNOWN)
    _refuse(
        lambda: width.require_dimension('distance'),
        ValueError,
        WIDTH_UNKNOWN,
    )
    _refuse(lambda: tilt.resolve_for('angle'), ValueError, TILT_UNKNOWN)
    _refuse(
        lambda: tilt.require_dimension('angle'),
        ValueError,
        TILT_UNKNOWN,
    )

    part.set_prop('Width', RECREATED_WIDTH_MM * mm)
    assert id(width) == held_width
    _assert_length_resolve(
        width, part,
        magnitude=RECREATED_WIDTH_MM,
        unit_text=UNIT_MM,
    )


def test_retained_width_ref_reclassifies_length_to_angle():
    """Unlinked Width handle re-classifies; first length read is not a cache."""
    part = _part()
    part.set_prop('Width', SEED_WIDTH_MM * mm)
    w = part.prop('Width')
    held = id(w)
    _assert_width_handle(w)
    w.resolve_for('length')
    w.require_dimension('distance')
    assert id(w) == held

    part.set_prop('Width', RECLASS_WIDTH_DEG * degree)
    assert id(w) == held
    stored = part.property_table()['Width']
    resolved = w.resolve_for('angle')
    assert resolved == stored
    assert float(resolved.magnitude) == float(RECLASS_WIDTH_DEG)
    assert f'{resolved.units:~P}' == UNIT_DEG
    assert _qty_scalars(resolved) == (float(RECLASS_WIDTH_DEG), UNIT_DEG)
    assert w.require_dimension('angle') is None
    _refuse(
        lambda: w.resolve_for('length'),
        TypeError,
        WIDTH_ANGLE_FOR_LENGTH,
    )
    _refuse(
        lambda: w.require_dimension('distance'),
        TypeError,
        WIDTH_ANGLE_FOR_LENGTH,
    )
    assert _table_scalars(part) == {
        'Width': (float(RECLASS_WIDTH_DEG), UNIT_DEG),
    }
    assert id(w) == held


def test_retained_tilt_ref_reclassifies_angle_to_length():
    """Unlinked Tilt handle re-classifies; first angle read is not a cache."""
    part = _part()
    part.set_prop('Tilt', SEED_TILT_DEG * degree)
    t = part.prop('Tilt')
    held = id(t)
    _assert_tilt_handle(t)
    t.resolve_for('angle')
    t.require_dimension('angle')
    assert id(t) == held

    part.set_prop('Tilt', RECLASS_TILT_MM * mm)
    assert id(t) == held
    stored = part.property_table()['Tilt']
    resolved = t.resolve_for('length')
    assert resolved == stored
    assert float(resolved.magnitude) == float(RECLASS_TILT_MM)
    assert f'{resolved.units:~P}' == UNIT_MM
    assert _qty_scalars(resolved) == (float(RECLASS_TILT_MM), UNIT_MM)
    assert t.require_dimension('distance') is None
    _refuse(
        lambda: t.resolve_for('angle'),
        TypeError,
        TILT_LENGTH_FOR_ANGLE,
    )
    _refuse(
        lambda: t.require_dimension('angle'),
        TypeError,
        TILT_LENGTH_FOR_ANGLE,
    )
    assert _table_scalars(part) == {
        'Tilt': (float(RECLASS_TILT_MM), UNIT_MM),
    }
    assert id(t) == held
