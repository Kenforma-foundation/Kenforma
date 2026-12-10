"""
tests/test_design_table_output_contract.py
=========================================
Kernel design-table getter determinism, container detachment, and CSV
quoting.

``Part.design_table()`` already delegates to ``emit_design_table``, and
``design_table_to_csv`` already writes RFC-style CSV with LF
terminators. Existing ``tests/test_part_design_table.py`` pins
round-trip membership, ordinary CSV apply, and angle-unit preservation.
This module is the remaining static output-coverage gap:

* the full header is ``$CONFIGURATION``, then lexically sorted
  parameter columns, then lexically sorted ``$STATE@...`` columns —
  two groups, not one sort of the whole header and not override
  insertion order
* configuration rows keep existing configuration order (not
  alphabetical names) and preserve the current active value
* caller-owned ``headers`` / ``rows`` containers and replaced scalar
  cells do not write back into the live configurations, overrides,
  feature params, suppression, active selection, or history
* CSV quoting recovers commas, quotes, Unicode, and an internal
  newline in a legal configuration name; the standard library reader
  sees the authored records; reapply uses the existing design-table
  API without mutating the source part or the emitted table

No OCC, no Qt, no file-format change. Production
``kenforma/part/design_table.py``, ``kenforma/part/_configurations.py``,
and existing design-table tests stay read-only. Parser numeric/locale
rejection is already covered and is not re-tested here.
"""

from __future__ import annotations

import csv
import io

import pytest

from kenforma.part import Material, Part
from kenforma.part.design_table import design_table_to_csv
from kenforma.units import UnitSystem, degree, meter, mm


# Independently known table shape. Not taken from emit_design_table's
# sort-then-concatenate walk, and not the override insertion order.
EXPECTED_VERSION = 1
NAME_HEADER = '$CONFIGURATION'
PARAM_HEADERS = (
    'Hole.depth',
    'Pad.depth',
    'Pad.symmetric',
    'Row.count',
)
STATE_HEADERS = (
    '$STATE@Hole',
    '$STATE@Row',
)
EXPECTED_HEADERS = (NAME_HEADER, *PARAM_HEADERS, *STATE_HEADERS)

# Configuration insertion order is Default, Zulu, Alpha — reverse of
# alphabetical Alpha / Default / Zulu.
# Independent literal (Decision 5): not DEFAULT_CONFIGURATION_NAME.
# Mutating that production constant to 'Factory' must fail these tests.
DEFAULT_NAME = 'Default'
ZULU_NAME = 'Zulu'
ALPHA_NAME = 'Alpha'
EXPECTED_ROW_NAMES = (DEFAULT_NAME, ZULU_NAME, ALPHA_NAME)
ACTIVE_NAME = ZULU_NAME
SEEDED_REDO = 'seeded-redo'

# Zulu overrides. SI depths are millimetres / 1000.
FACTORY_PAD_DEPTH_SI = 0.010
FACTORY_ROW_COUNT = 3
ZULU_PAD_DEPTH_SI = 0.004
ZULU_HOLE_DEPTH_SI = 0.006
ZULU_ROW_COUNT = 5
ZULU_SYMMETRIC = True
ZULU_HOLE_SUPPRESSED = True
ZULU_ROW_SUPPRESSED = False
ALPHA_PAD_DEPTH_SI = 0.020
ALPHA_HOLE_DEPTH_SI = 0.008
ALPHA_ROW_COUNT = 2
ALPHA_SYMMETRIC = False
ALPHA_HOLE_SUPPRESSED = False
ALPHA_ROW_SUPPRESSED = True

# Legal configuration name: comma, quote, Unicode, internal newline.
# require_configuration_name strips only leading/trailing whitespace.
QUOTED_NAME = 'Wide, "Ø-slot"\nline two'
# Independent RFC 4180 fragment. Not produced by design_table_to_csv.
QUOTED_NAME_CSV_FRAGMENT = '"Wide, ""Ø-slot""\nline two"'

# Independently known CSV cells for non-quantity scalars (bool / count /
# suppression). Quantity millimetre cells are recovered via SI after
# apply rather than Pint pretty-print spelling.
CSV_TRUE = 'true'
CSV_FALSE = 'false'
CSV_SUPPRESSED = 'S'
CSV_UNSUPPRESSED = 'U'
CSV_ZULU_COUNT = '5'
CSV_ALPHA_COUNT = '2'


def _part(name='block'):
    return Part(
        units=UnitSystem(length=mm, angle=degree),
        name=name,
        material=Material.aluminum(),
    )


def _box(part, *, size=10.0, depth=10.0, name='Pad', hole=False):
    """Minimal Pad (+ optional Hole) matching existing design-table tests."""
    zero = 0.0 * mm
    side = size * mm

    @part.sketch(part.XY_plane, name=f'{name}_profile')
    def profile(sk, zero=zero, side=side):
        sk.polyline(
            [(zero, zero), (side, zero), (side, side), (zero, side)],
            name='outline',
        )
        return sk

    pad = part.extrude(profile, depth=depth * mm, name=name)
    hole_feat = None
    if hole:
        r = 2.0 * mm

        @part.sketch(part.XY_plane, name=f'{name}_hole')
        def hole_profile(sk, r=r):
            o = sk.point(5.0 * mm, 5.0 * mm, name='O')
            sk.circle(o, radius=r, name='C')
            return sk

        hole_feat = part.cut_extrude(hole_profile, depth=depth * mm, name='Hole')
    return pad, hole_feat


def _geometry(part):
    """Pad, Hole, and a linear pattern — three named features, four params."""
    pad, hole = _box(part, depth=10.0, hole=True)
    row = part.pattern_linear(
        pad, direction='+X', spacing=10 * mm, count=FACTORY_ROW_COUNT, name='Row')
    return pad, hole, row


def _apply_overrides(part, name, items, suppress_items):
    """Apply (feature, param, value) then suppression in the given order."""
    for feature, param, value in items:
        part.set_override(name, feature, param, value)
    for feature, suppressed in suppress_items:
        part.set_configuration_suppressed(name, feature, suppressed)


def _zulu_param_items(order):
    # Lexical param headers: Hole.depth, Pad.depth, Pad.symmetric, Row.count
    forward = (
        ('Hole', 'depth', ZULU_HOLE_DEPTH_SI * 1000 * mm),
        ('Pad', 'depth', ZULU_PAD_DEPTH_SI * 1000 * mm),
        ('Pad', 'symmetric', ZULU_SYMMETRIC),
        ('Row', 'count', ZULU_ROW_COUNT),
    )
    return forward if order == 'lexical' else tuple(reversed(forward))


def _zulu_suppress_items(order):
    # Lexical state headers: $STATE@Hole, $STATE@Row
    forward = (
        ('Hole', ZULU_HOLE_SUPPRESSED),
        ('Row', ZULU_ROW_SUPPRESSED),
    )
    return forward if order == 'lexical' else tuple(reversed(forward))


def _alpha_param_items(order):
    forward = (
        ('Hole', 'depth', ALPHA_HOLE_DEPTH_SI * 1000 * mm),
        ('Pad', 'depth', ALPHA_PAD_DEPTH_SI * 1000 * mm),
        ('Pad', 'symmetric', ALPHA_SYMMETRIC),
        ('Row', 'count', ALPHA_ROW_COUNT),
    )
    return forward if order == 'lexical' else tuple(reversed(forward))


def _alpha_suppress_items(order):
    forward = (
        ('Hole', ALPHA_HOLE_SUPPRESSED),
        ('Row', ALPHA_ROW_SUPPRESSED),
    )
    return forward if order == 'lexical' else tuple(reversed(forward))


def _seed_configured_part(*, override_order='reversed'):
    """Default + Zulu + Alpha with distinct overrides.

    ``override_order='reversed'`` inserts override keys opposite the
    eventual lexical column order. ``'lexical'`` inserts in header
    order. Both are semantically the same table.
    """
    part = _part()
    _geometry(part)
    part.add_configuration(ZULU_NAME)
    part.add_configuration(ALPHA_NAME)
    _apply_overrides(
        part, ZULU_NAME,
        _zulu_param_items(override_order),
        _zulu_suppress_items(override_order),
    )
    _apply_overrides(
        part, ALPHA_NAME,
        _alpha_param_items(override_order),
        _alpha_suppress_items(override_order),
    )
    part.set_active_configuration(ZULU_NAME)
    _plant_redo(part)
    return part


def _seed_quoted_name_part():
    """Same geometry, plus a configuration whose name needs CSV quoting."""
    part = _part()
    _geometry(part)
    part.add_configuration(QUOTED_NAME)
    part.add_configuration(ZULU_NAME)
    _apply_overrides(
        part, QUOTED_NAME,
        _zulu_param_items('reversed'),
        _zulu_suppress_items('reversed'),
    )
    _apply_overrides(
        part, ZULU_NAME,
        _alpha_param_items('reversed'),
        _alpha_suppress_items('reversed'),
    )
    part.set_active_configuration(QUOTED_NAME)
    _plant_redo(part)
    return part


def _plant_redo(part):
    """Leave a real redo entry the getter must not clear or rewrite."""
    names_before = part.configurations
    active_before = part.active_configuration
    with part.undo_group(SEEDED_REDO):
        part.add_configuration('Scratch')
    assert part.configurations == names_before + ('Scratch',)
    assert part.undo() is True
    assert part.configurations == names_before
    assert part.active_configuration == active_before
    assert part.redo_history == (SEEDED_REDO,)
    assert part.can_redo is True
    assert len(part._redo_stack) == 1
    assert part._undo_stack
    return part


def _si_length(value):
    if value is None:
        return None
    return float(value.to(meter).magnitude)


def _row_by_name(emitted, name):
    for row in emitted['rows']:
        if row[0] == name:
            return row
    raise AssertionError(f'no design-table row named {name!r}')


def _header_index(emitted, header):
    headers = emitted['headers']
    assert header in headers
    return headers.index(header)


def _cell(emitted, config_name, header):
    return _row_by_name(emitted, config_name)[_header_index(emitted, header)]


def _counters_copy(counters):
    """Independent mapping copy. Do not store the live snapshot dict."""
    return dict(counters or {})


def _snap_contents(snap):
    """Copied snapshot counters/values. Not aliases of the live dicts."""
    if not isinstance(snap, dict):
        return snap
    features = snap.get('features') or ()
    return {
        'counters': _counters_copy(snap.get('counters')),
        'rollback_index': snap.get('rollback_index'),
        'z_stack': snap.get('z_stack'),
        'n_features': len(features),
        'active_configuration': snap.get('active_configuration'),
        'next_config_id': snap.get('next_config_id'),
    }


def _history_picture(part):
    undo = tuple(part._undo_stack)
    redo = tuple(part._redo_stack)
    return {
        'undo': part.undo_history,
        'redo': part.redo_history,
        'can_undo': part.can_undo,
        'can_redo': part.can_redo,
        'undo_ids': tuple(id(snap) for snap in undo),
        'redo_ids': tuple(id(snap) for snap in redo),
        'undo_n': len(undo),
        'redo_n': len(redo),
        'undo_snaps': tuple(_snap_contents(snap) for snap in undo),
        'redo_snaps': tuple(_snap_contents(snap) for snap in redo),
        'dirty': bool(part._undo_group_dirty),
        'in_group': part.in_undo_group,
    }


def _live_picture(part):
    names = part.configurations
    overrides = {name: part.configuration_overrides(name) for name in names}
    return {
        'names': names,
        'active': part.active_configuration,
        'overrides': overrides,
        'pad_depth': part.get_feature('Pad').params['depth_si'],
        'hole_depth': part.get_feature('Hole').params['depth_si'],
        'symmetric': part.get_feature('Pad').params['symmetric'],
        'count': part.get_feature('Row').params['count'],
        'hole_suppressed': part.get_feature('Hole').suppressed,
        'row_suppressed': part.get_feature('Row').suppressed,
        'history': _history_picture(part),
        'config_ids': tuple(id(cfg) for cfg in part._configurations),
    }


def _assert_live_unchanged(part, before):
    after = _live_picture(part)
    assert after['names'] == before['names']
    assert after['active'] == before['active']
    assert after['overrides'] == before['overrides']
    assert after['pad_depth'] == pytest.approx(before['pad_depth'])
    assert after['hole_depth'] == pytest.approx(before['hole_depth'])
    assert after['symmetric'] is before['symmetric']
    assert after['count'] == before['count']
    assert after['hole_suppressed'] is before['hole_suppressed']
    assert after['row_suppressed'] is before['row_suppressed']
    assert after['history'] == before['history']
    assert after['config_ids'] == before['config_ids']
    assert before['history']['redo_n'] > 0
    assert after['history']['redo_n'] == before['history']['redo_n']
    assert after['history']['redo_ids'] == before['history']['redo_ids']
    assert part._undo_stack
    assert part._redo_stack
    undo_top = part._undo_stack[-1]
    redo_top = part._redo_stack[-1]
    # Copies, not aliases: writing 999 into the newest undo snapshot's
    # counters must not be mirrored in the pictured mapping.
    assert before['history']['undo_snaps'][-1]['counters'] is not undo_top.get(
        'counters')
    assert after['history']['undo_snaps'][-1]['counters'] is not undo_top.get(
        'counters')
    assert before['history']['redo_snaps'][-1]['counters'] is not redo_top.get(
        'counters')
    assert after['history']['redo_snaps'][-1]['counters'] is not redo_top.get(
        'counters')


def _freeze_table(table):
    return {
        'version': table['version'],
        'active': table['active'],
        'headers': list(table['headers']),
        'rows': [list(row) for row in table['rows']],
    }


def _assert_table_equal(got, expected):
    assert got['version'] == expected['version']
    assert got['active'] == expected['active']
    assert list(got['headers']) == list(expected['headers'])
    assert len(got['rows']) == len(expected['rows'])
    for got_row, expected_row in zip(got['rows'], expected['rows']):
        assert len(got_row) == len(expected_row)
        for got_cell, expected_cell in zip(got_row, expected_row):
            if hasattr(expected_cell, 'to') and hasattr(got_cell, 'to'):
                assert _si_length(got_cell) == pytest.approx(
                    _si_length(expected_cell))
            else:
                assert got_cell == expected_cell


def _assert_zulu_live(part):
    assert part.active_configuration == ACTIVE_NAME
    assert part.get_feature('Pad').params['depth_si'] == pytest.approx(
        ZULU_PAD_DEPTH_SI)
    assert part.get_feature('Hole').params['depth_si'] == pytest.approx(
        ZULU_HOLE_DEPTH_SI)
    assert part.get_feature('Pad').params['symmetric'] is ZULU_SYMMETRIC
    assert part.get_feature('Row').params['count'] == ZULU_ROW_COUNT
    assert part.get_feature('Hole').suppressed is ZULU_HOLE_SUPPRESSED
    assert part.get_feature('Row').suppressed is ZULU_ROW_SUPPRESSED


def _assert_header_contract(emitted):
    headers = list(emitted['headers'])
    assert headers == list(EXPECTED_HEADERS)
    assert headers[0] == NAME_HEADER
    n_params = len(PARAM_HEADERS)
    param_cols = headers[1:1 + n_params]
    state_cols = headers[1 + n_params:]
    assert param_cols == list(PARAM_HEADERS)
    assert state_cols == list(STATE_HEADERS)
    # Two groups: params sorted, states sorted, but the concatenated
    # header is not a single lexical sort ($STATE@ sorts before Hole.).
    assert headers != [NAME_HEADER, *sorted(headers[1:])]
    assert param_cols == sorted(param_cols)
    assert state_cols == sorted(state_cols)


def test_design_table_header_groups_are_deterministic():
    reversed_part = _seed_configured_part(override_order='reversed')
    lexical_part = _seed_configured_part(override_order='lexical')

    first = reversed_part.design_table()
    second = reversed_part.design_table()
    other = lexical_part.design_table()

    assert first['version'] == EXPECTED_VERSION
    _assert_header_contract(first)
    _assert_header_contract(second)
    _assert_header_contract(other)

    assert list(first['headers']) == list(second['headers'])
    assert list(first['headers']) == list(other['headers'])
    _assert_table_equal(first, second)
    _assert_table_equal(first, other)

    # Insertion order of override keys is not the column order.
    reversed_keys = [header for feature, header, _ in (
        ('Row', 'Row.count', None),
        ('Pad', 'Pad.symmetric', None),
        ('Pad', 'Pad.depth', None),
        ('Hole', 'Hole.depth', None),
    )]
    assert list(first['headers'][1:5]) != reversed_keys
    assert list(first['headers'][1:5]) == list(PARAM_HEADERS)


def test_configuration_row_order_and_active_are_preserved():
    part = _seed_configured_part(override_order='reversed')
    emitted = part.design_table()
    names = tuple(row[0] for row in emitted['rows'])

    assert names == EXPECTED_ROW_NAMES
    assert names != tuple(sorted(EXPECTED_ROW_NAMES))
    assert emitted['active'] == ACTIVE_NAME
    assert part.active_configuration == ACTIVE_NAME
    _assert_zulu_live(part)

    # Default keeps factory values (empty override row); Zulu / Alpha
    # keep their distinct SI depths, bool, count, and suppression.
    assert _cell(emitted, DEFAULT_NAME, 'Pad.depth') is None
    assert _cell(emitted, DEFAULT_NAME, 'Hole.depth') is None
    assert _cell(emitted, DEFAULT_NAME, 'Pad.symmetric') is None
    assert _cell(emitted, DEFAULT_NAME, 'Row.count') is None
    assert _cell(emitted, DEFAULT_NAME, '$STATE@Hole') is None
    assert _cell(emitted, DEFAULT_NAME, '$STATE@Row') is None

    assert _si_length(_cell(emitted, ZULU_NAME, 'Pad.depth')) == pytest.approx(
        ZULU_PAD_DEPTH_SI)
    assert _si_length(_cell(emitted, ZULU_NAME, 'Hole.depth')) == pytest.approx(
        ZULU_HOLE_DEPTH_SI)
    assert _cell(emitted, ZULU_NAME, 'Pad.symmetric') is ZULU_SYMMETRIC
    assert _cell(emitted, ZULU_NAME, 'Row.count') == ZULU_ROW_COUNT
    assert _cell(emitted, ZULU_NAME, '$STATE@Hole') == CSV_SUPPRESSED
    assert _cell(emitted, ZULU_NAME, '$STATE@Row') == CSV_UNSUPPRESSED

    assert _si_length(_cell(emitted, ALPHA_NAME, 'Pad.depth')) == pytest.approx(
        ALPHA_PAD_DEPTH_SI)
    assert _si_length(_cell(emitted, ALPHA_NAME, 'Hole.depth')) == pytest.approx(
        ALPHA_HOLE_DEPTH_SI)
    assert _cell(emitted, ALPHA_NAME, 'Pad.symmetric') is ALPHA_SYMMETRIC
    assert _cell(emitted, ALPHA_NAME, 'Row.count') == ALPHA_ROW_COUNT
    assert _cell(emitted, ALPHA_NAME, '$STATE@Hole') == CSV_UNSUPPRESSED
    assert _cell(emitted, ALPHA_NAME, '$STATE@Row') == CSV_SUPPRESSED

    again = part.design_table()
    assert tuple(row[0] for row in again['rows']) == EXPECTED_ROW_NAMES
    assert again['active'] == ACTIVE_NAME


def test_getter_containers_are_detached():
    part = _seed_configured_part(override_order='reversed')
    before_live = _live_picture(part)
    emitted = part.design_table()
    frozen = _freeze_table(emitted)
    name_cell = emitted['rows'][0][0]
    count_cell = _cell(emitted, ZULU_NAME, 'Row.count')
    state_cell = _cell(emitted, ZULU_NAME, '$STATE@Hole')

    emitted['headers'].append('mutated-column')
    emitted['headers'][0] = 'NOT_CONFIGURATION'
    emitted['rows'].append(['extra-row'])
    emitted['rows'][0][0] = 'mutated-name'
    zulu_row = _row_by_name(emitted, ZULU_NAME)
    count_index = _header_index(emitted, 'Row.count')
    zulu_row[count_index] = 99
    zulu_row[_header_index(emitted, '$STATE@Hole')] = 'U'
    zulu_row[_header_index(emitted, 'Pad.symmetric')] = False

    assert name_cell == DEFAULT_NAME
    assert count_cell == ZULU_ROW_COUNT
    assert state_cell == CSV_SUPPRESSED
    _assert_live_unchanged(part, before_live)

    fresh = part.design_table()
    assert fresh['headers'] is not emitted['headers']
    assert fresh['rows'] is not emitted['rows']
    assert fresh['rows'][0] is not emitted['rows'][0]
    _assert_table_equal(fresh, frozen)
    _assert_header_contract(fresh)
    assert tuple(row[0] for row in fresh['rows']) == EXPECTED_ROW_NAMES
    assert fresh['active'] == ACTIVE_NAME
    _assert_live_unchanged(part, before_live)
    _assert_zulu_live(part)
    assert part.resolved_param(
        'Pad', 'depth', config=ZULU_NAME) == pytest.approx(ZULU_PAD_DEPTH_SI)
    assert part.resolved_suppressed(
        'Hole', config=ZULU_NAME) is ZULU_HOLE_SUPPRESSED


def _read_csv_records(text):
    reader = csv.reader(io.StringIO(text))
    return [list(row) for row in reader]


def test_csv_quotes_unicode_and_internal_newline_names():
    part = _seed_quoted_name_part()
    emitted = part.design_table()
    csv_text = design_table_to_csv(emitted)

    assert csv_text.endswith('\n')
    assert '\r' not in csv_text
    assert QUOTED_NAME_CSV_FRAGMENT in csv_text
    # Interior quote is doubled in the serialized form (RFC 4180).
    assert '""Ø-slot""' in csv_text

    records = _read_csv_records(csv_text)
    assert len(records) == 1 + 3  # header + Default, quoted, Zulu
    # An internal newline adds a physical line; csv.reader still yields
    # one logical row per configuration, no spurious extra records.
    physical_lines = csv_text.split('\n')
    assert physical_lines[-1] == ''
    assert len(physical_lines) - 1 > len(records)
    assert records[0] == list(EXPECTED_HEADERS)
    recovered_names = [row[0] for row in records[1:]]
    assert recovered_names == [
        DEFAULT_NAME, QUOTED_NAME, ZULU_NAME,
    ]
    assert recovered_names[1] == QUOTED_NAME
    assert '\n' in recovered_names[1]
    assert '"' in recovered_names[1]
    assert ',' in recovered_names[1]
    assert 'Ø' in recovered_names[1]

    quoted_row = records[2]
    name_i = records[0].index(NAME_HEADER)
    count_i = records[0].index('Row.count')
    symmetric_i = records[0].index('Pad.symmetric')
    hole_state_i = records[0].index('$STATE@Hole')
    row_state_i = records[0].index('$STATE@Row')
    assert quoted_row[name_i] == QUOTED_NAME
    assert quoted_row[count_i] == CSV_ZULU_COUNT
    assert quoted_row[symmetric_i] == CSV_TRUE
    assert quoted_row[hole_state_i] == CSV_SUPPRESSED
    assert quoted_row[row_state_i] == CSV_UNSUPPRESSED

    zulu_row = records[3]
    assert zulu_row[name_i] == ZULU_NAME
    assert zulu_row[count_i] == CSV_ALPHA_COUNT
    assert zulu_row[symmetric_i] == CSV_FALSE
    assert zulu_row[hole_state_i] == CSV_UNSUPPRESSED
    assert zulu_row[row_state_i] == CSV_SUPPRESSED

    default_row = records[1]
    assert default_row[name_i] == DEFAULT_NAME
    for header in PARAM_HEADERS + STATE_HEADERS:
        assert default_row[records[0].index(header)] == ''


def test_csv_output_reapplies_without_mutating_source_part():
    source = _seed_quoted_name_part()
    before_live = _live_picture(source)
    emitted = source.design_table()
    frozen = _freeze_table(emitted)
    before_after_get = _live_picture(source)
    _assert_live_unchanged(source, before_live)

    csv_text = design_table_to_csv(emitted)
    _assert_table_equal(emitted, frozen)
    _assert_live_unchanged(source, before_after_get)
    assert QUOTED_NAME_CSV_FRAGMENT in csv_text

    target = _part()
    _geometry(target)
    assert target.configurations == (DEFAULT_NAME,)
    target.design_table(csv_text, active=QUOTED_NAME)

    assert target.configurations == (
        DEFAULT_NAME, QUOTED_NAME, ZULU_NAME)
    assert target.active_configuration == QUOTED_NAME
    assert target.get_feature('Pad').params['depth_si'] == pytest.approx(
        ZULU_PAD_DEPTH_SI)
    assert target.get_feature('Hole').params['depth_si'] == pytest.approx(
        ZULU_HOLE_DEPTH_SI)
    assert target.get_feature('Pad').params['symmetric'] is ZULU_SYMMETRIC
    assert target.get_feature('Row').params['count'] == ZULU_ROW_COUNT
    assert target.get_feature('Hole').suppressed is ZULU_HOLE_SUPPRESSED
    assert target.get_feature('Row').suppressed is ZULU_ROW_SUPPRESSED
    assert target.resolved_param(
        'Pad', 'depth', config=ZULU_NAME) == pytest.approx(ALPHA_PAD_DEPTH_SI)
    assert target.resolved_suppressed(
        'Row', config=ZULU_NAME) is ALPHA_ROW_SUPPRESSED
    assert target.resolved_param(
        'Pad', 'depth', config=DEFAULT_NAME
    ) == pytest.approx(FACTORY_PAD_DEPTH_SI)
    assert target.resolved_suppressed(
        'Hole', config=DEFAULT_NAME) is False

    # Source getter / CSV creation did not grow undo or dirty the part,
    # and did not rewrite the emitted table the CSV was built from.
    _assert_live_unchanged(source, before_live)
    _assert_table_equal(emitted, frozen)
    assert source.active_configuration == QUOTED_NAME
    assert source.get_feature('Pad').params['depth_si'] == pytest.approx(
        ZULU_PAD_DEPTH_SI)
    assert source.undo_history == before_live['history']['undo']
    assert source._undo_group_dirty is False
    assert target.undo_history[-1] == 'apply design table'
    assert target.undo_history != source.undo_history
