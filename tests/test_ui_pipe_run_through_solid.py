"""
tests/test_ui_pipe_run_through_solid.py
=======================================
Pipe Run… OK-through-solid warning (#4630 FU7, l39_643).

Pins: a straight leg whose pipe (centreline grown by OD/2) enters the
part's solid box, the same obstacle Auto-route routes around, shows
THROUGH_SOLID as a warning in warning ink; OK stays enabled and still
writes the run (warning, not refusal: no success-to-error); a kept
port inside the grown box gets THROUGH_SOLID_PORT (no Auto-route
offer); Auto-route is offered only when its fill would clear the
warning; a leg whose skin only touches the box (Auto-route's OD/2
fallback) and every Auto-route fill of far ports are clear; every kept port inside
the grown box is named in one note; guide-only parts and a missing
part never warn; the warning names the first crossing leg and leads a
duplicate-name note on its own line. No display marker.
"""

from __future__ import annotations

import os
import re

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

from ._qt import require_editor_qt  # noqa: E402

require_editor_qt()

import pytest  # noqa: E402

import kenforma.ui.product_pipe_run as M  # noqa: E402

from .test_ui_pipe_run_auto_route import (  # noqa: E402,F401
    BOX,
    FAR_PORTS,
    PORTS,
    TWO_FAR,
    _assert_neutral_ink,
    _assert_warning_ink,
    _button,
    _pad_part,
    _seed_rows,
    _set_rows,
)
from .test_ui_product_pipe_run_dialog import (  # noqa: E402,F401
    SOURCE as GUIDE_ONLY,
    _count_writes,
    _load,
    _open,
    _settle,
    _teardown,
    qapp,
    window,
)

# Pad is 0..40 x 0..40 x 0..8 mm; NPS 2 OD/2 = 30.16 mm.
HALF_OD_2_MM = 0.5 * 2.375 * 25.4
# Start inside OD/2, end far: Auto-route keeps only point 1 close.
ONE_PORT = (('-30', '20', '4'), ('-60', '20', '4'),
            ('500', '20', '4'), ('400', '20', '4'))
THROUGH_SOLID_12 = (
    "Points 1 to 2 run through the part's box, so the pipe "
    'may cut the part. Click Auto-route to go around it, or move the '
    'points.')
PORT_CLOSE_1 = (
    "Point 1 is closer to the part than the pipe's radius (30.16 mm), "
    'so the pipe cuts the part there. Move point 1 at least 0.17 mm '
    'further from the part.')
PORTS_BOTH = (
    "Points 1 and 6 are closer to the part than the pipe's radius "
    '(30.16 mm), so the pipe cuts the part there. Move point 1 at least '
    '0.17 mm and point 6 at least 0.17 mm further from the part.')


def _spec(rows, nps=2.0, part=None, name=''):
    spec, error, field = M.validate(rows, nps, 40, 'LR', '', name, 'mm',
                                    part=part)
    assert spec is not None, error
    return spec, error


class TestModel:
    def test_seed_crosses_first_leg(self):
        part = _pad_part()
        rows = _seed_rows(part, 2)
        spec, error = _spec(rows, part=part)
        assert error == M.THROUGH_SOLID.format(a=1, b=2) == THROUGH_SOLID_12
        assert M.through_solid_note(spec, part) == error

    def test_names_first_crossing_leg(self):
        part = _pad_part()
        rows = (('-300', '20', '200'), ('-300', '20', '4'),
                ('300', '20', '4'), ('300', '20', '200'))
        spec, error = _spec(rows, part=part)
        assert error == M.THROUGH_SOLID.format(a=2, b=3)

    # TWO_FAR itself warns (straight through the pad); its fill does not.
    @pytest.mark.parametrize('rows', [FAR_PORTS, TWO_FAR])
    def test_auto_route_fill_is_clear(self, rows):
        part = _pad_part()
        filled, extra = M.auto_route(rows, 2.0, 40, 'LR', '', 'mm',
                                     part=part)
        assert filled and extra == ''
        spec, error = _spec(filled, part=part)
        assert error == ''

    def test_port_within_half_od_still_warns_after_fill(self):
        # PORTS starts at x=-30 mm and ends at x=70 mm, both inside
        # NPS 2 OD/2 (30.16 mm) of the pad: Auto-route keeps both, so
        # the fill still cuts and names every kept port.
        part = _pad_part()
        filled, extra = M.auto_route(PORTS, 2.0, 40, 'LR', '', 'mm',
                                     part=part)
        assert filled and filled[0] == ('-30', '20', '4')
        assert filled[-1] == ('70', '20', '4')
        assert len(filled) == 6
        spec, error = _spec(filled, part=part)
        assert error == PORTS_BOTH == M.through_solid_note(spec, part)
        assert 'Auto-route' not in error
        assert 'Click Auto-route' not in error

    def test_one_close_port_names_only_that_point(self):
        part = _pad_part()
        filled, extra = M.auto_route(ONE_PORT, 2.0, 40, 'LR', '', 'mm',
                                     part=part)
        assert filled and filled[0] == ('-30', '20', '4')
        assert filled[-1] == ('400', '20', '4')
        spec, error = _spec(filled, part=part)
        assert error == PORT_CLOSE_1 == M.through_solid_note(spec, part)
        assert 'Point 6' not in error
        assert 'Auto-route' not in error

    def test_corner_port_move_copy_clears(self):
        # Euclidean AABB distance at (-25, -25) under-reports the move
        # as 0.01 mm; the axis exit of the grown box is ~5.16 mm.
        part = _pad_part()
        rows = (('-25', '-25', '4'), ('-25', '200', '4'))
        spec, error = _spec(rows, part=part)
        assert 'at least 0.01 mm' not in error
        m = re.search(r'Move point 1 at least ([0-9.]+) mm', error)
        assert m, error
        need = float(m.group(1))
        assert need == pytest.approx(HALF_OD_2_MM - 25.0, abs=0.011)
        moved = ((f'{-25.0 - need!r}', '-25', '4'),
                 (f'{-25.0 - need!r}', '200', '4'))
        _spec2, after = _spec(moved, part=part)
        assert after == '', after

    def test_corner_ports_both_ends_use_axis_exit(self):
        # (-25,-25)→(60,60): Euclidean said 0.01 / 1.88 mm; axis exit
        # of the grown box is 5.17 / 10.17 mm.
        part = _pad_part()
        rows = (('-25', '-25', '4'), ('60', '60', '4'))
        spec, error = _spec(rows, part=part)
        assert error == M.THROUGH_SOLID_PORTS.format(
            a=1, b=2, r=HALF_OD_2_MM, da=5.17, db=10.17)
        assert '0.01 mm' not in error and '1.88 mm' not in error
        assert M.through_solid_note(spec, part) == error

    def test_skin_touching_box_is_clear_inside_warns(self):
        part = _pad_part()
        y = 40.0 + HALF_OD_2_MM
        touch = (('-300', f'{y!r}', '4'), ('300', f'{y!r}', '4'))
        spec, error = _spec(touch, part=part)
        assert error == ''
        inside = (('-300', f'{y - 0.01!r}', '4'),
                  ('300', f'{y - 0.01!r}', '4'))
        spec, error = _spec(inside, part=part)
        assert error == M.THROUGH_SOLID.format(a=1, b=2)

    def test_open_box_face_and_edge_are_clear(self):
        lo, hi = (0.0, 0.0, 0.0), (1.0, 1.0, 1.0)
        # Axis-parallel legs lying on a face or edge do not enter.
        assert not M._segment_crosses_box((-1, 1.0, 0.5), (2, 1.0, 0.5),
                                          lo, hi)
        assert not M._segment_crosses_box((0.5, 0.0, -1), (0.5, 0.0, 2),
                                          lo, hi)
        assert M._segment_crosses_box((-1, 0.5, 0.5), (2, 0.5, 0.5),
                                      lo, hi)
        # A slanted leg that only grazes a corner does not enter.
        assert not M._segment_crosses_box((-1, 1, 0.5), (1, 3, 0.5),
                                          lo, hi)

    def test_od_grows_with_nps(self):
        part = _pad_part()
        rows = (('-300', '60', '4'), ('300', '60', '4'))
        assert _spec(rows, nps=1.0, part=part)[1] == ''
        assert _spec(rows, nps=2.0, part=part)[1] == (
            M.THROUGH_SOLID.format(a=1, b=2))

    def test_no_part_or_guide_only_never_warns(self, window, qapp):
        rows = (('-300', '20', '4'), ('300', '20', '4'))
        assert _spec(rows)[1] == ''
        guide = _load(window, qapp, GUIDE_ONLY)
        assert M._solid_box_si(guide) is None
        assert _spec(rows, part=guide)[1] == ''

    def test_leads_duplicate_name_note(self, window, qapp):
        part = _load(window, qapp, BOX)
        rows = _seed_rows(part, 2)
        spec, error = _spec(rows, part=part, name='Pad')
        dup = M.duplicate_name_note(part, 'Pad')
        assert dup and error == (
            M.THROUGH_SOLID.format(a=1, b=2) + '\n' + dup)

    def test_copy_is_plain(self):
        text = M.THROUGH_SOLID.format(a=1, b=2)
        # Literal: a 'may cut' → 'may hit' reword of THROUGH_SOLID fails.
        assert text == THROUGH_SOLID_12
        assert 'may cut' in text and 'may hit' not in text
        assert "the part's box" in text and 'Auto-route' in text
        assert 'bounding box' not in text
        assert not re.search(r'\b[a-z]+(?:_[a-z]+)+\b', text), text
        for bad in ('bbox', 'OD/2', 'route_line', 'Part.'):
            assert bad not in text
        assert PORT_CLOSE_1 == M.THROUGH_SOLID_PORT.format(
            n=1, r=30.16, d=0.17)
        assert PORTS_BOTH == M.THROUGH_SOLID_PORTS.format(
            a=1, b=6, r=30.16, da=0.17, db=0.17)
        assert 'Auto-route' not in PORT_CLOSE_1 + PORTS_BOTH
        assert 'bounding box' not in PORTS_BOTH
        assert not re.search(r'\b[a-z]+(?:_[a-z]+)+\b', PORTS_BOTH)

    def test_auto_route_offer_only_when_fill_clears(self):
        part = _pad_part()
        for rows in (_seed_rows(part, 2), TWO_FAR):
            filled, extra = M.auto_route(rows, 2.0, 40, 'LR', '', 'mm',
                                         part=part)
            assert filled and extra == ''
            assert _spec(filled, part=part)[1] == ''
            error = _spec(rows, part=part)[1]
            assert 'Click Auto-route to go around it' in error, rows
        filled, extra = M.auto_route(PORTS, 2.0, 40, 'LR', '', 'mm',
                                     part=part)
        assert filled and extra == ''
        error = _spec(filled, part=part)[1]
        assert error == PORTS_BOTH
        assert 'Auto-route' not in error


class TestDialog:
    def test_seed_warns_ok_still_writes(self, window, qapp):
        part = _load(window, qapp, BOX)
        writes = _count_writes(window)
        dialog = _open(window, qapp)
        try:
            assert dialog._rows() == _seed_rows(part, 2)
            assert dialog.warning_line() == M.THROUGH_SOLID.format(a=1, b=2)
            _assert_warning_ink(dialog)
            assert 'OD ' in dialog._note.toolTip() or 'OD ' in (
                dialog._note.text())
            assert dialog._ok.isEnabled()
            dialog._ok.click()
            _settle(qapp, 8)
            assert len(writes) == 1
            assert 'part.pipe_run(' in window._editor.text()
        finally:
            _teardown(dialog)

    def test_auto_route_clears_warning(self, window, qapp):
        _load(window, qapp, BOX)
        dialog = _open(window, qapp)
        try:
            assert dialog.warning_line()
            _button(dialog).click()
            _settle(qapp, 6)
            assert M.THROUGH_SOLID.split('{')[0] not in (
                dialog._note.toolTip() + dialog._note.text())
            _assert_neutral_ink(dialog)
            dialog._refresh_validity()
            _settle(qapp, 4)
            assert dialog.warning_line() == ''
            assert dialog._ok.isEnabled()
        finally:
            _teardown(dialog)

    def test_typed_clear_leg_drops_warning(self, window, qapp):
        _load(window, qapp, BOX)
        dialog = _open(window, qapp)
        try:
            _set_rows(dialog, qapp, (('-300', '200', '4'), ('300', '200', '4')))
            assert dialog.warning_line() == ''
            _set_rows(dialog, qapp, TWO_FAR)
            assert dialog.warning_line() == M.THROUGH_SOLID.format(a=1, b=2)
            assert dialog._ok.isEnabled()
        finally:
            _teardown(dialog)

    def test_close_port_does_not_offer_auto_route(self, window, qapp):
        _load(window, qapp, BOX)
        dialog = _open(window, qapp)
        try:
            _set_rows(dialog, qapp, PORTS)
            _button(dialog).click()
            _settle(qapp, 6)
            assert dialog.warning_line() == PORTS_BOTH
            assert 'Click Auto-route' not in dialog.warning_line()
            tip = dialog._note.toolTip()
            assert tip.startswith(PORTS_BOTH + '\n')
            assert M.AUTO_ROUTE_FILLED.format(n=6) in tip
            assert M.AUTO_ROUTE_REPLACED.format(m=2) in tip
            _assert_warning_ink(dialog)
            _button(dialog).click()
            _settle(qapp, 6)
            assert dialog.warning_line() == PORTS_BOTH
            tip = dialog._note.toolTip()
            assert M.AUTO_ROUTE_FILLED.format(n=6) in tip
            assert M.AUTO_ROUTE_REPLACED.format(m=4) in tip
            assert dialog._ok.isEnabled()
        finally:
            _teardown(dialog)
