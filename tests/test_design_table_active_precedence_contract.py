"""
tests/test_design_table_active_precedence_contract.py
=====================================================
Kernel design-table active-selection precedence and duplicate-marker
refusal.

``parse_design_table`` already walks every data row, refuses a second
``$ACTIVE`` marker, then chooses ``active=`` if given, else the table
envelope ``active`` / ``active_configuration``, else the marked row,
else ``None``. ``Part.apply_design_table`` installs that payload.
Existing tests cover a ``$ACTIVE`` column alone, an envelope ``active``
alone, and an explicit argument on an ordinary apply. They never put
all three sources on one table, and they never pin duplicate-marker
refusal when an explicit or envelope name would otherwise win.

This module is that remaining selection-coverage gap:

* Explicit, Envelope, and Marked rows carry independently known
  ``Pad.depth`` quantities. One ``$ACTIVE`` marker sits on Marked.
  Envelope ``active`` names Envelope. The explicit argument names
  Explicit. Parser output and a fresh ``Part.apply_design_table``
  both select Explicit.
* Drop only the explicit argument: envelope wins over Marked. Drop
  only the envelope active: the marker wins. With no selection
  source the parser returns ``active=None``; apply does not invent a
  new default-activation policy (live Default / factory depth stay).
* ``active_configuration`` is the existing envelope alias of
  ``active`` when that key is absent.
* Two ``$ACTIVE`` markers still raise the exact duplicate-marker
  ``ValueError`` even when explicit and envelope name an apparent
  winner. The second marker is a later row after an otherwise valid
  first marked row. Apply refusal on an already populated Part
  leaves the configuration table, active name, live feature params,
  counters, and undo/redo unchanged (detached semantic snapshots,
  including stored Pad depth and feature params in every history
  frame). After refusal, an actual ``undo()`` / ``redo()``
  round-trip keeps the live Pad at factory 10 mm, not the Wide
  20 mm override.

No OCC, no Qt, no production edits, no save-format / schema pins.
Caller headers / rows / envelope stay exactly as supplied.
"""

from __future__ import annotations

import copy

import pytest

from kenforma.part import Material, Part
from kenforma.part.design_table import parse_design_table
from kenforma.units import UnitSystem, degree, meter, mm


# Independently known names and millimetre depths. Not taken from
# parse_design_table's chosen ``active`` string or from a production
# default-configuration constant.
DEFAULT_NAME = 'Default'
EXPLICIT_NAME = 'Explicit'
ENVELOPE_NAME = 'Envelope'
MARKED_NAME = 'Marked'
LATER_NAME = 'Later'
WIDE_NAME = 'Wide'
FEATURE_NAME = 'Pad'
PARAM_NAME = 'depth'

NAME_HEADER = '$CONFIGURATION'
DEPTH_HEADER = f'{FEATURE_NAME}.{PARAM_NAME}'
ACTIVE_HEADER = '$ACTIVE'
MARKER_TRUE = 'Y'
MARKER_FALSE = ''

# Independent duplicate-marker refusal. Not DESIGN_TABLE_DUP_ACTIVE.
DUP_ACTIVE_TEXT = 'Design table marks more than one row $ACTIVE.'

TABLE_VERSION = 1
SEEDED_REDO = 'seeded-redo'

FACTORY_DEPTH_MM = 10.0
EXPLICIT_DEPTH_MM = 12.0
ENVELOPE_DEPTH_MM = 8.0
MARKED_DEPTH_MM = 4.0
LATER_DEPTH_MM = 6.0
WIDE_DEPTH_MM = 20.0

FACTORY_DEPTH_SI = FACTORY_DEPTH_MM / 1000.0
EXPLICIT_DEPTH_SI = EXPLICIT_DEPTH_MM / 1000.0
ENVELOPE_DEPTH_SI = ENVELOPE_DEPTH_MM / 1000.0
MARKED_DEPTH_SI = MARKED_DEPTH_MM / 1000.0
WIDE_DEPTH_SI = WIDE_DEPTH_MM / 1000.0

THREE_ROW_NAMES = (EXPLICIT_NAME, ENVELOPE_NAME, MARKED_NAME)
THREE_ROW_DEPTH_SI = {
    EXPLICIT_NAME: EXPLICIT_DEPTH_SI,
    ENVELOPE_NAME: ENVELOPE_DEPTH_SI,
    MARKED_NAME: MARKED_DEPTH_SI,
}


def _part(name='block'):
    return Part(
        units=UnitSystem(length=mm, angle=degree),
        name=name,
        material=Material.aluminum(),
    )


def _box(part, *, size=10.0, depth=FACTORY_DEPTH_MM, name=FEATURE_NAME):
    zero = 0.0 * mm
    side = size * mm

    @part.sketch(part.XY_plane, name=f'{name}_profile')
    def profile(sk, zero=zero, side=side):
        sk.polyline(
            [(zero, zero), (side, zero), (side, side), (zero, side)],
            name='outline',
        )
        return sk

    return part.extrude(profile, depth=depth * mm, name=name)


def _fresh_part():
    """Default-only Pad at factory depth. One new Part per apply case."""
    part = _part()
    _box(part)
    return part


def _plant_redo(part):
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
    return part


def _populated_part():
    """Default + Wide, live Default, factory pad, seeded redo."""
    part = _part()
    _box(part)
    part.add_configuration(WIDE_NAME)
    part.set_override(
        WIDE_NAME, FEATURE_NAME, PARAM_NAME, WIDE_DEPTH_MM * mm)
    _plant_redo(part)
    return part


def _depth_si(value):
    if hasattr(value, 'to') and hasattr(value, 'magnitude'):
        return float(value.to(meter).magnitude)
    return float(value)


def _mark_cell(name, marked_names):
    return MARKER_TRUE if name in marked_names else MARKER_FALSE


def _three_row_envelope(
    *,
    envelope_active=None,
    active_alias=False,
    marked_names=(MARKED_NAME,),
    extra_row=None,
):
    """Detached dict envelope. Caller owns headers/rows/active keys."""
    headers = [NAME_HEADER, DEPTH_HEADER, ACTIVE_HEADER]
    rows = [
        [
            EXPLICIT_NAME,
            EXPLICIT_DEPTH_MM * mm,
            _mark_cell(EXPLICIT_NAME, marked_names),
        ],
        [
            ENVELOPE_NAME,
            ENVELOPE_DEPTH_MM * mm,
            _mark_cell(ENVELOPE_NAME, marked_names),
        ],
        [
            MARKED_NAME,
            MARKED_DEPTH_MM * mm,
            _mark_cell(MARKED_NAME, marked_names),
        ],
    ]
    if extra_row is not None:
        rows.append(list(extra_row))
    table = {
        'version': TABLE_VERSION,
        'headers': headers,
        'rows': rows,
    }
    if envelope_active is not None:
        key = 'active_configuration' if active_alias else 'active'
        table[key] = envelope_active
    return table


def _duplicate_marker_envelope(*, envelope_active=ENVELOPE_NAME):
    """Valid first row marked $ACTIVE; a later row is the second marker."""
    return _three_row_envelope(
        envelope_active=envelope_active,
        marked_names=(EXPLICIT_NAME,),
        extra_row=[LATER_NAME, LATER_DEPTH_MM * mm, MARKER_TRUE],
    )


def _caller_picture(table):
    return {
        'table': copy.deepcopy(table),
        'headers_id': id(table['headers']),
        'rows_id': id(table['rows']),
        'row_ids': tuple(id(row) for row in table['rows']),
    }


def _assert_caller_preserved(table, before):
    assert table['headers'] is not None
    assert id(table['headers']) == before['headers_id']
    assert id(table['rows']) == before['rows_id']
    assert tuple(id(row) for row in table['rows']) == before['row_ids']
    assert table == before['table']
    assert table['headers'] == before['table']['headers']
    assert table['rows'] == before['table']['rows']
    assert table.get('active') == before['table'].get('active')
    assert table.get('active_configuration') == before['table'].get(
        'active_configuration')
    assert table.get('version') == before['table'].get('version')


def _assert_parsed_rows(payload, names, depth_si_by_name):
    assert payload['version'] == TABLE_VERSION
    assert tuple(row['name'] for row in payload['rows']) == names
    assert len(payload['rows']) == len(names)
    for row in payload['rows']:
        depth = row['params'][FEATURE_NAME][PARAM_NAME]
        assert _depth_si(depth) == pytest.approx(depth_si_by_name[row['name']])
        assert row['suppress'] == {}


def _assert_three_rows_installed(part):
    for name, depth_si in THREE_ROW_DEPTH_SI.items():
        assert name in part.configurations
        assert part.resolved_param(
            FEATURE_NAME, PARAM_NAME, config=name
        ) == pytest.approx(depth_si)
    assert DEFAULT_NAME in part.configurations
    assert part.resolved_param(
        FEATURE_NAME, PARAM_NAME, config=DEFAULT_NAME
    ) == pytest.approx(FACTORY_DEPTH_SI)


def _assert_applied_winner(part, config_name, depth_si):
    assert part.active_configuration == config_name
    assert part.get_feature(FEATURE_NAME).params['depth_si'] == pytest.approx(
        depth_si)
    assert part.resolved_param(
        FEATURE_NAME, PARAM_NAME, config=config_name
    ) == pytest.approx(depth_si)
    _assert_three_rows_installed(part)


def _parse(table, *, active=None):
    before = _caller_picture(table)
    payload = parse_design_table(table, active=active)
    _assert_caller_preserved(table, before)
    return payload


def _apply(part, table, *, active=None):
    before = _caller_picture(table)
    part.apply_design_table(table, active=active)
    _assert_caller_preserved(table, before)


def _counters_copy(counters):
    return dict(counters or {})


def _copied_param_value(value):
    """Scalar copy of one stored param. Never alias a live container."""
    if isinstance(value, bool) or value is None:
        return value
    if isinstance(value, int):
        return int(value)
    if isinstance(value, float):
        return float(value)
    if isinstance(value, str):
        return str(value)
    if isinstance(value, tuple):
        return tuple(_copied_param_value(item) for item in value)
    return (type(value).__name__,)


def _feature_contents(features):
    """Detached name/kind/params/Pad-depth picture of one snapshot tree."""
    pictured = []
    for node in features or ():
        params = dict(getattr(node, 'params', None) or {})
        copied = {
            key: _copied_param_value(value) for key, value in params.items()
        }
        pad_depth = None
        if getattr(node, 'name', None) == FEATURE_NAME and 'depth_si' in params:
            pad_depth = float(params['depth_si'])
        pictured.append({
            'name': getattr(node, 'name', None),
            'kind': getattr(node, 'kind', None),
            'suppressed': bool(getattr(node, 'suppressed', False)),
            'params': copied,
            'pad_depth_si': pad_depth,
        })
    return tuple(pictured)


def _snap_contents(snap):
    """Detached snapshot counters/values. Not aliases of the live dicts."""
    if not isinstance(snap, dict):
        return snap
    features = snap.get('features') or ()
    pictured = _feature_contents(features)
    pad_depths = tuple(
        item['pad_depth_si']
        for item in pictured
        if item['name'] == FEATURE_NAME and item['pad_depth_si'] is not None
    )
    return {
        'counters': _counters_copy(snap.get('counters')),
        'rollback_index': snap.get('rollback_index'),
        'z_stack': snap.get('z_stack'),
        'n_features': len(features),
        'active_configuration': snap.get('active_configuration'),
        'next_config_id': snap.get('next_config_id'),
        'features': pictured,
        'pad_depths': pad_depths,
        'pad_depth_si': pad_depths[0] if pad_depths else None,
    }


def _history_picture(part):
    undo = tuple(part._undo_stack)
    redo = tuple(part._redo_stack)
    return {
        'undo': part.undo_history,
        'redo': part.redo_history,
        'can_undo': part.can_undo,
        'can_redo': part.can_redo,
        'undo_n': len(undo),
        'redo_n': len(redo),
        'undo_snaps': tuple(_snap_contents(snap) for snap in undo),
        'redo_snaps': tuple(_snap_contents(snap) for snap in redo),
        'dirty': bool(part._undo_group_dirty),
        'in_group': part.in_undo_group,
        'next_config_id': int(getattr(part, '_next_config_id', 1) or 1),
    }


def _live_picture(part):
    names = part.configurations
    overrides = {
        name: copy.deepcopy(part.configuration_overrides(name))
        for name in names
    }
    pad = part.get_feature(FEATURE_NAME)
    return {
        'names': names,
        'active': part.active_configuration,
        'table': copy.deepcopy(part.configuration_table()),
        'overrides': overrides,
        'pad_depth_si': float(pad.params['depth_si']),
        'pad_suppressed': bool(pad.suppressed),
        'n_features': part.n_features,
        'counters': _counters_copy(part._counters),
        'resolved_default': float(
            part.resolved_param(
                FEATURE_NAME, PARAM_NAME, config=DEFAULT_NAME)),
        'resolved_wide': float(
            part.resolved_param(
                FEATURE_NAME, PARAM_NAME, config=WIDE_NAME)),
        'history': _history_picture(part),
    }


def _assert_live_unchanged(part, before):
    after = _live_picture(part)
    assert after['names'] == before['names']
    assert after['active'] == before['active']
    assert after['table'] == before['table']
    assert after['overrides'] == before['overrides']
    assert after['pad_depth_si'] == pytest.approx(before['pad_depth_si'])
    assert after['pad_suppressed'] is before['pad_suppressed']
    assert after['n_features'] == before['n_features']
    assert after['counters'] == before['counters']
    assert after['resolved_default'] == pytest.approx(
        before['resolved_default'])
    assert after['resolved_wide'] == pytest.approx(before['resolved_wide'])
    assert after['history'] == before['history']
    before_frames = (
        before['history']['undo_snaps'] + before['history']['redo_snaps']
    )
    after_frames = (
        after['history']['undo_snaps'] + after['history']['redo_snaps']
    )
    assert before['history']['undo_n'] > 0
    assert before['history']['redo_n'] > 0
    assert any(frame['pad_depth_si'] is not None for frame in before_frames)
    for frame in before_frames + after_frames:
        if frame['pad_depth_si'] is None:
            continue
        assert frame['pad_depth_si'] == pytest.approx(FACTORY_DEPTH_SI)
        assert frame['pad_depth_si'] != pytest.approx(WIDE_DEPTH_SI)
        for item in frame['features']:
            if item['name'] != FEATURE_NAME:
                continue
            assert item['pad_depth_si'] == pytest.approx(FACTORY_DEPTH_SI)
            assert item['params']['depth_si'] == pytest.approx(FACTORY_DEPTH_SI)
            assert item['params']['depth_si'] != pytest.approx(WIDE_DEPTH_SI)
    # Detached copies: writing the pictured mapping must not alias live
    # counters or the live configuration-table dict.
    after['counters']['__probe__'] = 999
    assert '__probe__' not in part._counters
    after['table']['active'] = '__probe__'
    assert part.configuration_table()['active'] == before['active']
    undo_snaps = after['history']['undo_snaps']
    redo_snaps = after['history']['redo_snaps']
    if undo_snaps:
        live_undo = part._undo_stack[-1]
        assert undo_snaps[-1]['counters'] is not live_undo.get('counters')
        pictured_pad = next(
            item for item in undo_snaps[-1]['features']
            if item['name'] == FEATURE_NAME
        )
        live_pad = next(
            node for node in live_undo.get('features') or ()
            if getattr(node, 'name', None) == FEATURE_NAME
        )
        assert pictured_pad['params'] is not live_pad.params
        pictured_pad['params']['depth_si'] = WIDE_DEPTH_SI
        assert float(live_pad.params['depth_si']) == pytest.approx(
            FACTORY_DEPTH_SI)
    if redo_snaps:
        live_redo = part._redo_stack[-1]
        assert redo_snaps[-1]['counters'] is not live_redo.get('counters')
        pictured_pad = next(
            item for item in redo_snaps[-1]['features']
            if item['name'] == FEATURE_NAME
        )
        live_pad = next(
            node for node in live_redo.get('features') or ()
            if getattr(node, 'name', None) == FEATURE_NAME
        )
        assert pictured_pad['params'] is not live_pad.params
        pictured_pad['params']['depth_si'] = WIDE_DEPTH_SI
        assert float(live_pad.params['depth_si']) == pytest.approx(
            FACTORY_DEPTH_SI)


class TestActiveSelectionPrecedence:
    def test_explicit_beats_envelope_and_marker(self):
        table = _three_row_envelope(envelope_active=ENVELOPE_NAME)
        payload = _parse(table, active=EXPLICIT_NAME)
        assert payload['active'] == EXPLICIT_NAME
        _assert_parsed_rows(payload, THREE_ROW_NAMES, THREE_ROW_DEPTH_SI)

        part = _fresh_part()
        _apply(part, table, active=EXPLICIT_NAME)
        _assert_applied_winner(part, EXPLICIT_NAME, EXPLICIT_DEPTH_SI)
        live_si = part.get_feature(FEATURE_NAME).params['depth_si']
        assert live_si == pytest.approx(EXPLICIT_DEPTH_SI)
        assert live_si != pytest.approx(ENVELOPE_DEPTH_SI)
        assert live_si != pytest.approx(MARKED_DEPTH_SI)

    def test_envelope_beats_marker_without_explicit(self):
        table = _three_row_envelope(envelope_active=ENVELOPE_NAME)
        payload = _parse(table)
        assert payload['active'] == ENVELOPE_NAME
        _assert_parsed_rows(payload, THREE_ROW_NAMES, THREE_ROW_DEPTH_SI)

        part = _fresh_part()
        _apply(part, table)
        _assert_applied_winner(part, ENVELOPE_NAME, ENVELOPE_DEPTH_SI)
        assert part.active_configuration != MARKED_NAME
        assert part.active_configuration != EXPLICIT_NAME
        assert part.get_feature(FEATURE_NAME).params['depth_si'] == pytest.approx(
            ENVELOPE_DEPTH_SI)

    def test_marker_wins_without_explicit_or_envelope(self):
        table = _three_row_envelope()
        assert 'active' not in table
        assert 'active_configuration' not in table
        payload = _parse(table)
        assert payload['active'] == MARKED_NAME
        _assert_parsed_rows(payload, THREE_ROW_NAMES, THREE_ROW_DEPTH_SI)

        part = _fresh_part()
        _apply(part, table)
        _assert_applied_winner(part, MARKED_NAME, MARKED_DEPTH_SI)

    def test_no_selection_source_parser_returns_none(self):
        table = _three_row_envelope(marked_names=())
        assert 'active' not in table
        assert 'active_configuration' not in table
        payload = _parse(table)
        assert payload['active'] is None
        _assert_parsed_rows(payload, THREE_ROW_NAMES, THREE_ROW_DEPTH_SI)

        part = _fresh_part()
        factory_depth = part.get_feature(FEATURE_NAME).params['depth_si']
        live_active = part.active_configuration
        _apply(part, table)
        # Existing install keeps the pre-apply active when the parser
        # chose None. Do not treat a table row as a new apply default.
        assert payload['active'] is None
        assert part.active_configuration == live_active == DEFAULT_NAME
        assert part.get_feature(FEATURE_NAME).params['depth_si'] == (
            pytest.approx(factory_depth))
        assert part.get_feature(FEATURE_NAME).params['depth_si'] == (
            pytest.approx(FACTORY_DEPTH_SI))
        _assert_three_rows_installed(part)
        assert part.active_configuration not in THREE_ROW_NAMES

    def test_active_configuration_envelope_alias(self):
        table = _three_row_envelope(
            envelope_active=ENVELOPE_NAME, active_alias=True)
        assert 'active' not in table
        assert table['active_configuration'] == ENVELOPE_NAME
        payload = _parse(table)
        assert payload['active'] == ENVELOPE_NAME
        _assert_parsed_rows(payload, THREE_ROW_NAMES, THREE_ROW_DEPTH_SI)

        part = _fresh_part()
        _apply(part, table)
        _assert_applied_winner(part, ENVELOPE_NAME, ENVELOPE_DEPTH_SI)
        assert table['active_configuration'] == ENVELOPE_NAME
        assert 'active' not in table


class TestDuplicateActiveMarkerRefusal:
    def test_later_second_marker_refuses_even_with_explicit_and_envelope(self):
        table = _duplicate_marker_envelope(envelope_active=ENVELOPE_NAME)
        assert table['rows'][0][0] == EXPLICIT_NAME
        assert table['rows'][0][2] == MARKER_TRUE
        assert table['rows'][-1][0] == LATER_NAME
        assert table['rows'][-1][2] == MARKER_TRUE
        before = _caller_picture(table)
        with pytest.raises(ValueError) as caught:
            parse_design_table(table, active=EXPLICIT_NAME)
        assert type(caught.value) is ValueError
        assert str(caught.value) == DUP_ACTIVE_TEXT
        _assert_caller_preserved(table, before)

    def test_duplicate_marker_refuses_each_selection_combination(self):
        cases = (
            (EXPLICIT_NAME, ENVELOPE_NAME),
            (EXPLICIT_NAME, None),
            (None, ENVELOPE_NAME),
            (None, None),
        )
        for explicit, envelope_active in cases:
            table = _duplicate_marker_envelope(
                envelope_active=envelope_active)
            before = _caller_picture(table)
            with pytest.raises(ValueError) as caught:
                parse_design_table(table, active=explicit)
            assert type(caught.value) is ValueError
            assert str(caught.value) == DUP_ACTIVE_TEXT
            _assert_caller_preserved(table, before)

    def test_apply_refusal_leaves_populated_part_unchanged(self):
        table = _duplicate_marker_envelope(envelope_active=ENVELOPE_NAME)
        part = _populated_part()
        before = _live_picture(part)
        caller = _caller_picture(table)
        assert before['active'] == DEFAULT_NAME
        assert before['pad_depth_si'] == pytest.approx(FACTORY_DEPTH_SI)
        assert before['resolved_wide'] == pytest.approx(WIDE_DEPTH_SI)
        assert before['history']['redo'] == (SEEDED_REDO,)
        assert before['history']['can_redo'] is True

        with pytest.raises(ValueError) as caught:
            part.apply_design_table(table, active=EXPLICIT_NAME)
        assert type(caught.value) is ValueError
        assert str(caught.value) == DUP_ACTIVE_TEXT
        _assert_caller_preserved(table, caller)
        _assert_live_unchanged(part, before)
        assert EXPLICIT_NAME not in part.configurations
        assert ENVELOPE_NAME not in part.configurations
        assert MARKED_NAME not in part.configurations
        assert LATER_NAME not in part.configurations
        assert part.configurations == (DEFAULT_NAME, WIDE_NAME)
        assert part.active_configuration == DEFAULT_NAME
        assert part.get_feature(FEATURE_NAME).params['depth_si'] == (
            pytest.approx(FACTORY_DEPTH_SI))
        assert 'apply design table' not in part.undo_history
        assert part.redo_history == (SEEDED_REDO,)
        assert part.can_redo is True

        assert part.undo() is True
        assert part.get_feature(FEATURE_NAME).params['depth_si'] == (
            pytest.approx(FACTORY_DEPTH_SI))
        assert part.get_feature(FEATURE_NAME).params['depth_si'] != (
            pytest.approx(WIDE_DEPTH_SI))
        assert part.redo() is True
        assert part.configurations == (DEFAULT_NAME, WIDE_NAME)
        assert part.active_configuration == DEFAULT_NAME
        assert part.get_feature(FEATURE_NAME).params['depth_si'] == (
            pytest.approx(FACTORY_DEPTH_SI))
        assert part.get_feature(FEATURE_NAME).params['depth_si'] != (
            pytest.approx(WIDE_DEPTH_SI))
        assert part.resolved_param(
            FEATURE_NAME, PARAM_NAME, config=WIDE_NAME
        ) == pytest.approx(WIDE_DEPTH_SI)
