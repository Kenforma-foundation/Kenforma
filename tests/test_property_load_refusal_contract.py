"""Populated property-table load refusals and legacy no-ops.

``Part.load_properties`` already restores a current-format table only
after every name and Quantity cell validates, and it treats a missing
legacy envelope as a no-op. Existing ``tests/test_part_prop_link.py``
covers ordinary roundtrip, an old payload on an empty Part, and a
future format using a production-derived message.
``tests/test_part_property_position_writeback.py`` covers
``set_prop`` / solver failure, not load rejection on a populated
linked Part.

This module pins that remaining public-load contract:

* independent exact diagnostics for future/non-convertible format,
  a list container, a non-string name, and a non-Quantity cell
* those name/value refusals after an otherwise valid replacement
  entry, so a progressive write cannot pass
* ``None``, ``{}``, and a nonempty old dump with neither
  ``property_format`` nor ``properties`` leave a live table and
  links alone (not the current-format missing-``properties`` clear)
* a valid correction rebinds existing references to the new
  Quantity without inventing an interactive undo step

No OCC. Messages are independent literals, not production formatters.
Input Quantity cells use the current codec. No new version strictness,
solver policy, or save-format change is claimed.
"""

from __future__ import annotations

import copy
from contextlib import contextmanager

import pytest

from kenforma.part import Material, Part
from kenforma.part.configuration import encode_override_value
from kenforma.units import UnitSystem, degree, mm


FORMAT_2_REFUSAL = (
    'Property table format 2 is not supported (expected 1).'
)
FORMAT_FUTURE_REFUSAL = (
    "Property table format 'future' is not supported (expected 1)."
)
FORMAT_LIST_REFUSAL = (
    'Property table format list is not supported (expected 1).'
)
NAME_INT_REFUSAL = (
    'Part.set_prop() requires a property name string, got int.'
)
WIDTH_NOTE_REFUSAL = (
    "Part.set_prop('Width', ...) requires a numeric Quantity "
    "(length or angle, e.g. 20 * mm), got str."
)
SEED_WIDTH_MM = 20.0
SEED_ANGLE_DEG = 45.0
SEED_POINT_MM = 10.0
REPLACEMENT_WIDTH_MM = 35.0
REPLACEMENT_ANGLE_DEG = 30.0
OTHER_LENGTH_MM = 12.0
SEEDED_REDO = 'seeded-redo'
_SKIP_POINTS = frozenset({'origin', 'sk.origin'})


def _part(name='block'):
    return Part(
        units=UnitSystem(length=mm, angle=degree),
        name=name,
        material=Material.aluminum(),
    )


def _encode_length_mm(magnitude):
    return encode_override_value(float(magnitude) * mm)


def _encode_angle_deg(magnitude):
    return encode_override_value(float(magnitude) * degree)


def _qty_scalars(qty):
    return (float(qty.magnitude), f'{qty.units:~P}')


def _table_scalars(part):
    table = part.property_table()
    return {name: _qty_scalars(qty) for name, qty in table.items()}


def _point_xy(sketch):
    return {
        name: (float(pt.x), float(pt.y))
        for name, pt in sketch._points.items()
        if name not in _SKIP_POINTS
    }


def _profile_sketch(part):
    return part.get_feature('profile').params['sketch']


def _linked_distance_expr(sketch):
    for expr in sketch._constraints:
        value = getattr(expr, 'value', None)
        if getattr(value, 'is_part_property', False):
            return expr
    raise AssertionError('seeded sketch has no property-linked dimension')


def _constraint_picture(sketch):
    rows = []
    for expr in sketch._constraints:
        value = getattr(expr, 'value', None)
        rhs = getattr(expr, 'rhs', None)
        if getattr(value, 'is_part_property', False):
            value_row = ('property', value.name, id(value))
        else:
            value_row = (type(value).__name__, id(value))
        if getattr(rhs, 'is_part_property', False):
            rhs_row = ('property', rhs.name, id(rhs))
        elif rhs is None:
            rhs_row = None
        else:
            rhs_row = (type(rhs).__name__, id(rhs))
        rows.append((expr.kind, id(expr), value_row, rhs_row))
    return tuple(rows)


def _owned_container_ids(obj):
    found = []

    def walk(value):
        if isinstance(value, dict):
            found.append(id(value))
            for item in value.values():
                walk(item)
        elif isinstance(value, list):
            found.append(id(value))
            for item in value:
                walk(item)

    walk(obj)
    return found


def _counters_copy(counters):
    """Independent mapping copy. Do not store the live dict."""
    return dict(counters or {})


def _params_picture(node):
    """Scalar values plus identity of non-scalars (Sketch, planes).

    Sketch.__eq__ is not value equality; storing object ids avoids
    deepcopying handles and does not go through that operator.
    """
    items = []
    params = getattr(node, 'params', None) or {}
    for key, value in params.items():
        if value is None or type(value) in (bool, int, float, str):
            items.append((key, value))
        else:
            items.append((key, type(value).__name__, id(value)))
    return tuple(items)


def _history_snap_picture(snap):
    """Copied snapshot contents, including counters. Not aliases."""
    if not isinstance(snap, dict):
        return snap
    counters = snap.get('counters')
    features = snap.get('features') or ()
    return {
        'counters': _counters_copy(counters),
        'rollback_index': snap.get('rollback_index'),
        'z_stack': snap.get('z_stack'),
        'kind': snap.get('kind'),
        'n_features': len(features),
        'feature_ids': tuple(id(node) for node in features),
        'order': tuple(
            (getattr(node, 'name', None), getattr(node, 'kind', None))
            for node in features
        ),
        'statuses': tuple(getattr(node, 'status', None) for node in features),
        'params': tuple(_params_picture(node) for node in features),
        'keys': tuple(sorted(snap)),
    }


def _newest_snap(stack):
    if not stack:
        return None
    return stack[-1]


def _picture(part):
    sketch = _profile_sketch(part)
    expr = _linked_distance_expr(sketch)
    linked = expr.value
    features = tuple(part.features)
    table = part.property_table()
    undo_top = _newest_snap(part._undo_stack)
    redo_top = _newest_snap(part._redo_stack)
    return {
        'table': _table_scalars(part),
        'table_id': id(part._properties),
        'table_keys': tuple(table),
        'width_mm': float(part.prop('Width').to(mm).magnitude),
        'angle_deg': float(part.prop('Angle').to(degree).magnitude),
        'width_units': f'{part.prop("Width").units:~P}',
        'angle_units': f'{part.prop("Angle").units:~P}',
        'width_name': part.prop('Width').name,
        'angle_name': part.prop('Angle').name,
        'linked_id': id(linked),
        'linked_name': linked.name,
        'linked_part': linked._part,
        'linked_mm': float(linked.to(mm).magnitude),
        'expr_id': id(expr),
        'expr_kind': expr.kind,
        'constraints': _constraint_picture(sketch),
        'points': _point_xy(sketch),
        'sketch_id': id(sketch),
        'n': part.n_features,
        'list_id': id(part._features),
        'ids': tuple(id(node) for node in features),
        'order': tuple((node.name, node.kind) for node in features),
        'statuses': tuple(node.status for node in features),
        'params': tuple(_params_picture(node) for node in features),
        'param_ids': tuple(id(node.params) for node in features),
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
    assert after['statuses'] == before['statuses']
    assert after['params'] == before['params']
    features = tuple(part.features)
    assert tuple(node.status for node in features) == before['statuses']
    assert tuple(_params_picture(node) for node in features) == before['params']
    sketch = _profile_sketch(part)
    expr = _linked_distance_expr(sketch)
    assert expr is sketch._constraints[
        [row[1] for row in before['constraints']].index(before['expr_id'])
    ]
    assert expr.value is not None
    assert id(expr.value) == before['linked_id']
    assert expr.value._part is part
    assert expr.value.name == 'Width'
    assert float(expr.value.to(mm).magnitude) == pytest.approx(SEED_WIDTH_MM)
    assert float(part.prop('Width').to(mm).magnitude) == pytest.approx(
        SEED_WIDTH_MM)
    assert float(part.prop('Angle').to(degree).magnitude) == pytest.approx(
        SEED_ANGLE_DEG)
    assert part.property_table().keys() == {'Width', 'Angle'}


def _assert_seeded_links(part):
    assert float(part.prop('Width').to(mm).magnitude) == pytest.approx(
        SEED_WIDTH_MM)
    assert float(part.prop('Angle').to(degree).magnitude) == pytest.approx(
        SEED_ANGLE_DEG)
    sketch = _profile_sketch(part)
    expr = _linked_distance_expr(sketch)
    assert expr.kind == 'distance'
    assert expr.value.name == 'Width'
    assert expr.value._part is part
    point_b = _point_xy(sketch)['B']
    assert point_b[0] == pytest.approx(SEED_POINT_MM / 1000.0)
    assert point_b[1] == pytest.approx(0.0)


def _plant_redo_sentinel(part):
    """Fill redo without a second-feature undo.

    PropertyRef on the linked sketch cycles through Part, so
    ``undo()`` of a later feature deepcopy-crashes on an unfinished
    FeatureNode. A freeze or display-state undo would take that same
    cyclic route. Plant a controlled sentinel so an early
    ``_redo_stack.clear()`` cannot pass as an empty-stack no-op.
    Identity and length of the redo list are still pictured; the
    sentinel makes length a real check.
    """
    sentinel = {
        'counters': _counters_copy(part._counters),
        'features': [],
        'kind': SEEDED_REDO,
    }
    part._redo_stack.append(sentinel)
    part._redo_labels.append(SEEDED_REDO)
    assert part.redo_history == (SEEDED_REDO,)
    assert part.can_redo is True
    assert len(part._redo_stack) == 1
    assert part._redo_stack[-1] is sentinel
    return sentinel


def _populated_part():
    """Width, Angle, a named distance link, undo from sketch, seeded redo."""
    part = _part()
    part.set_prop('Width', SEED_WIDTH_MM * mm)
    part.set_prop('Angle', SEED_ANGLE_DEG * degree)
    zero = 0.0 * mm
    seed = SEED_POINT_MM * mm

    @part.sketch(part.XY_plane, name='profile')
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

    profile()
    assert part.undo_history != ()
    assert part.can_undo is True
    _plant_redo_sentinel(part)
    _assert_seeded_links(part)
    return part


@contextmanager
def _record_history_and_rebind(part, *, forbid=True):
    """Record (and optionally refuse) history push / property rebind."""
    pushes = []
    rebinds = []
    original_push = part._push_undo
    original_rebind = part._rebind_property_refs

    def _push():
        pushes.append(True)
        if forbid:
            raise AssertionError(
                'property load refusal/no-op must not push history')
        return original_push()

    def _rebind():
        rebinds.append(True)
        if forbid:
            raise AssertionError(
                'property load refusal/no-op must not rebind refs')
        return original_rebind()

    part._push_undo = _push
    part._rebind_property_refs = _rebind
    try:
        yield {'pushes': pushes, 'rebinds': rebinds}
    finally:
        part._push_undo = original_push
        part._rebind_property_refs = original_rebind


def _current_format(properties):
    return {'property_format': 1, 'properties': properties}


def _format_2_payload():
    return {'property_format': 2, 'properties': {}}


def _format_future_payload():
    return {'property_format': 'future'}


def _list_properties_payload():
    return _current_format([])


def _int_name_payload():
    return _current_format({3: _encode_length_mm(OTHER_LENGTH_MM)})


def _width_note_payload():
    return _current_format({'Width': 'ordinary note'})


def _later_int_name_payload():
    return _current_format({
        'Width': _encode_length_mm(REPLACEMENT_WIDTH_MM),
        3: _encode_length_mm(OTHER_LENGTH_MM),
    })


def _later_width_note_payload():
    return _current_format({
        'Angle': _encode_angle_deg(REPLACEMENT_ANGLE_DEG),
        'Width': 'ordinary note',
    })


def _valid_correction_payload():
    return _current_format({
        'Width': _encode_length_mm(REPLACEMENT_WIDTH_MM),
        'Angle': _encode_angle_deg(REPLACEMENT_ANGLE_DEG),
    })


def _legacy_dump_payload():
    payload = _part(name='legacy-dump').to_dict()
    assert 'property_format' not in payload
    assert 'properties' not in payload
    assert payload
    return payload


def _refuse_load(part, payload, before, exc_type, message):
    snapshot = copy.deepcopy(payload)
    owned_ids = _owned_container_ids(payload)
    with _record_history_and_rebind(part, forbid=True) as spy:
        with pytest.raises(exc_type) as caught:
            part.load_properties(payload)
    assert type(caught.value) is exc_type
    assert str(caught.value) == message
    assert spy['pushes'] == []
    assert spy['rebinds'] == []
    assert payload == snapshot
    assert _owned_container_ids(payload) == owned_ids
    _assert_picture(part, before)
    _assert_seeded_links(part)
    return caught


def _bad_message_cases():
    return (
        pytest.param(
            _format_2_payload, ValueError, FORMAT_2_REFUSAL,
            id='format-2'),
        pytest.param(
            _format_future_payload, ValueError, FORMAT_FUTURE_REFUSAL,
            id='format-future'),
        pytest.param(
            _list_properties_payload, ValueError, FORMAT_LIST_REFUSAL,
            id='properties-list'),
        pytest.param(
            _int_name_payload, TypeError, NAME_INT_REFUSAL,
            id='int-name'),
        pytest.param(
            _width_note_payload, TypeError, WIDTH_NOTE_REFUSAL,
            id='width-ordinary-note'),
    )


def _later_bad_cases():
    return (
        pytest.param(
            _later_int_name_payload, TypeError, NAME_INT_REFUSAL,
            id='later-int-name'),
        pytest.param(
            _later_width_note_payload, TypeError, WIDTH_NOTE_REFUSAL,
            id='later-width-ordinary-note'),
    )


@pytest.mark.parametrize('factory, exc_type, message', _bad_message_cases())
def test_bad_property_load_messages_preserve_populated_state(
        factory, exc_type, message):
    part = _populated_part()
    before = _picture(part)
    payload = factory()
    _refuse_load(part, payload, before, exc_type, message)


@pytest.mark.parametrize('factory, exc_type, message', _later_bad_cases())
def test_later_bad_entry_is_atomic(factory, exc_type, message):
    part = _populated_part()
    before = _picture(part)
    payload = factory()
    first_name, first_stored = next(iter(payload['properties'].items()))
    assert first_name in {'Width', 'Angle'}
    assert isinstance(first_stored, dict)
    _refuse_load(part, payload, before, exc_type, message)
    table = part.property_table()
    assert float(table['Width'].to(mm).magnitude) != pytest.approx(
        REPLACEMENT_WIDTH_MM)
    assert float(table['Angle'].to(degree).magnitude) != pytest.approx(
        REPLACEMENT_ANGLE_DEG)
    assert 3 not in table
    assert 'ordinary note' not in table.values()


@pytest.mark.parametrize(
    'factory',
    [
        pytest.param(lambda: None, id='none'),
        pytest.param(lambda: {}, id='empty-dict'),
        pytest.param(_legacy_dump_payload, id='nonempty-legacy-dump'),
    ],
)
def test_legacy_payload_preserves_live_properties(factory):
    part = _populated_part()
    before = _picture(part)
    payload = factory()
    snapshot = copy.deepcopy(payload)
    owned_ids = _owned_container_ids(payload)
    with _record_history_and_rebind(part, forbid=True) as spy:
        part.load_properties(payload)
    assert spy['pushes'] == []
    assert spy['rebinds'] == []
    assert payload == snapshot
    assert _owned_container_ids(payload) == owned_ids
    _assert_picture(part, before)
    _assert_seeded_links(part)


def test_valid_correction_rebinds_existing_reference():
    part = _populated_part()
    before = _picture(part)
    payload = _valid_correction_payload()
    snapshot = copy.deepcopy(payload)
    owned_ids = _owned_container_ids(payload)
    sketch = _profile_sketch(part)
    linked = _linked_distance_expr(sketch).value

    with _record_history_and_rebind(part, forbid=False) as spy:
        part.load_properties(payload)

    assert payload == snapshot
    assert _owned_container_ids(payload) == owned_ids
    assert spy['pushes'] == []
    # Cardinality only: refs already point at this Part, so a no-op
    # rebind body is equivalent for this fixture (not owner repair).
    assert spy['rebinds'] == [True]
    assert linked is _linked_distance_expr(_profile_sketch(part)).value
    assert linked._part is part
    assert linked.name == 'Width'
    assert float(linked.to(mm).magnitude) == pytest.approx(
        REPLACEMENT_WIDTH_MM)
    assert float(part.prop('Width').to(mm).magnitude) == pytest.approx(
        REPLACEMENT_WIDTH_MM)
    assert float(part.prop('Angle').to(degree).magnitude) == pytest.approx(
        REPLACEMENT_ANGLE_DEG)
    assert f'{part.prop("Width").units:~P}' == 'mm'
    table = part.property_table()
    assert tuple(table) == ('Width', 'Angle')
    assert float(table['Width'].to(mm).magnitude) == pytest.approx(
        REPLACEMENT_WIDTH_MM)
    assert float(table['Angle'].to(degree).magnitude) == pytest.approx(
        REPLACEMENT_ANGLE_DEG)
    after = _picture(part)
    assert after['points'] == before['points']
    assert after['constraints'] == before['constraints']
    assert after['linked_id'] == before['linked_id']
    assert after['expr_id'] == before['expr_id']
    assert after['ids'] == before['ids']
    assert after['order'] == before['order']
    assert after['sketch_id'] == before['sketch_id']
    assert after['undo'] == before['undo']
    assert after['redo'] == before['redo']
    assert after['can_undo'] is before['can_undo']
    assert after['can_redo'] is before['can_redo']
    assert after['undo_ids'] == before['undo_ids']
    assert after['redo_ids'] == before['redo_ids']
    assert after['undo_list_id'] == before['undo_list_id']
    assert after['redo_list_id'] == before['redo_list_id']
    assert after['undo_n'] == before['undo_n']
    assert after['redo_n'] == before['redo_n']
    assert after['counters'] == before['counters']
    assert after['statuses'] == before['statuses']
    assert after['params'] == before['params']
    assert after['undo_top'] == before['undo_top']
    assert after['redo_top'] == before['redo_top']
    assert after['width_mm'] == pytest.approx(REPLACEMENT_WIDTH_MM)
    assert after['angle_deg'] == pytest.approx(REPLACEMENT_ANGLE_DEG)
    assert after['linked_mm'] == pytest.approx(REPLACEMENT_WIDTH_MM)
