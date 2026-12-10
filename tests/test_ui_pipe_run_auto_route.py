"""
tests/test_ui_pipe_run_auto_route.py
====================================
Pipe Run… Auto-route button (l39_632, Lead 2 ruling on Option A).

Pins: the button is 'Auto-route' with a tooltip naming the obstacle
(the part's solid bounding box) and is not a default button; a click
fills the point table from ``route_line`` (first and last points are
the ports, the first and last legs set their directions, the only
obstacle is ``part.bbox_si()`` grown by half the pipe OD plus a 5 mm
wall gap, the bend
radius field wins over the elbow) and writes nothing until OK, which
is one write and one undo; exactly 2 points use the dominant axis so
the default table is not refused as off-axis; every refusal (no
solid, no part, off-axis first or last leg, a port inside the bbox,
a port too close to turn, no route with a next step, a route the run
cannot build, a bad cell) is plain copy in the warning ink and leaves
every cell as it was, with no straight-line fallback; a successful
fill uses the normal note ink and names how many points it filled
(and how many typed middle points it replaced); the solid-aware seed
is stored and recomputed on NPS / schedule / elbow / bend while the
table still equals that seed, then locked after a typed edit or a
fill; NPS 1/8–3/8 keep two rows and name the B16.9 catalog; refill
blocks signals and fits the table height; routed cells keep 9
decimals, not 6 significant digits. No display marker.
"""

from __future__ import annotations

import os
import re

import pytest

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

from ._qt import require_editor_qt  # noqa: E402

require_editor_qt()

from PyQt6.QtWidgets import QPushButton  # noqa: E402

import kenforma.ui.product_pipe_run as M  # noqa: E402
from kenforma.routing import router as R  # noqa: E402
from kenforma.routing.weldment import RouteError  # noqa: E402

from .test_ui_product_pipe_run_dialog import (  # noqa: E402,F401
    SOURCE as GUIDE_ONLY,
    _count_writes,
    _load,
    _open,
    _set_cell,
    _settle,
    _teardown,
    qapp,
    window,
)

BOX = """\
from kenforma.units import mm
from kenforma.part import Part

part = Part(name='plant')
zero = 0 * mm
side = 40 * mm


@part.sketch(part.XY_plane, name='pad_profile')
def pad_profile(sk):
    sk.polyline(
        [(zero, zero), (side, zero), (side, side), (zero, side)],
        name='outline',
    )
    return sk


part.extrude(pad_profile, depth=8.0 * mm, name='Pad')
"""

# Start port at x=-30 facing -X, end port at x=70 facing +X: the
# straight line between them runs through the 40 x 40 x 8 mm pad.
PORTS = (('-30', '20', '4'), ('-60', '20', '4'),
         ('100', '20', '4'), ('70', '20', '4'))
# Far enough that OD/2 + bend radius is not the reason a route fails.
FAR_PORTS = (('-300', '20', '4'), ('-400', '20', '4'),
             ('500', '20', '4'), ('400', '20', '4'))
TWO_FAR = (('-300', '20', '4'), ('340', '20', '4'))
TWO_OFF = (('-300', '20', '4'), ('340', '20', '10'))
INSIDE = (('20', '20', '4'), ('-60', '20', '4'),
          ('100', '20', '4'), ('70', '20', '4'))


def _plain(text: str) -> None:
    for bad in ('route_line', 'RouteError', 'Part.', 'pipe_run',
                'Traceback', 'Execution error:'):
        assert bad not in (text or ''), text


def _note_copy(dialog) -> str:
    """Plain status copy: the warning line, else the label / tooltip."""
    return (dialog.warning_line()
            or dialog._note.toolTip()
            or dialog._note.text())


def _assert_warning_ink(dialog) -> None:
    from kenforma.ui.product_clear_dialog_base import theme_colors
    from kenforma.ui.product_name_warning import warning_ink
    line = dialog.warning_line()
    assert line, dialog._note.text()
    ink = warning_ink(dialog)
    text = dialog._note.text()
    assert text.startswith(
        f'<span style="color:{ink}; font-weight:600;">'), text
    sheet = dialog._note.styleSheet()
    assert theme_colors()['subtext'].lower() in sheet.lower(), sheet


def _assert_neutral_ink(dialog) -> None:
    from kenforma.ui.product_clear_dialog_base import theme_colors
    assert dialog.warning_line() == ''
    assert getattr(dialog, '_note_informational', False)
    sheet = dialog._note.styleSheet()
    assert theme_colors()['subtext'].lower() in sheet.lower(), sheet
    assert 'font-weight: 400' in sheet, sheet


def _set_rows(dialog, qapp, rows) -> None:
    table = dialog._points
    table.blockSignals(True)
    try:
        table.setRowCount(0)
        for texts in rows:
            dialog._append_row(tuple(texts))
    finally:
        table.blockSignals(False)
    dialog._fit_points_height()
    dialog._refresh_validity()
    _settle(qapp, 4)


def _expected(part, rows, *, nps=2, schedule=40, radius_mm=None):
    from kenforma.pipe import pipe_size
    from kenforma.routing.weldment import elbow_radius
    pipe = pipe_size(nps, schedule)
    radius = (radius_mm * 0.001 if radius_mm is not None
              else elbow_radius(pipe.nominal, 'LR') * 0.0254)
    pts = [tuple(float(v) * 0.001 for v in r) for r in rows]

    def axis(a, b):
        d = [q - p for p, q in zip(a, b)]
        k = [i for i, v in enumerate(d) if v][0]
        out = [0.0, 0.0, 0.0]
        out[k] = 1.0 if d[k] > 0 else -1.0
        return tuple(out)

    if len(pts) == 2:
        start_dir = M._dominant_axis(pts[0], pts[1])
        end_dir = tuple(-c for c in start_dir)
    else:
        start_dir = axis(pts[0], pts[1])
        end_dir = axis(pts[-1], pts[-2])
    spec = R.route_line(pts[0], start_dir, pts[-1], end_dir,
                        radius_si=radius,
                        obstacles_si=(part.bbox_si(),),
                        clearance_si=0.5 * float(pipe.OD) * 0.0254 + 0.005)
    return tuple(tuple(M.route_text(v / 0.001) for v in p)
                 for p in spec.points_si)


def _seed_rows(part, nps, elbow='LR', bend=''):
    seed = M.auto_route_seed(part, float(nps), 40, elbow, bend, 'mm')
    assert seed is not None
    return tuple(tuple(f'{v:g}' for v in p) for p in seed)


def _button(dialog):
    found = [b for b in dialog.findChildren(QPushButton)
             if b.objectName() == 'PipeRunDialogAutoRoute']
    assert len(found) == 1
    return found[0]


def _set_nps(dialog, qapp, nps) -> None:
    index = dialog._nps.findData(float(nps))
    assert index >= 0, nps
    dialog._nps.setCurrentIndex(index)
    _settle(qapp, 4)


class TestButton:
    def test_name_tooltip_not_default(self, window, qapp):
        _load(window, qapp, BOX)
        dialog = _open(window, qapp)
        try:
            button = _button(dialog)
            assert button.text().replace('&', '') == 'Auto-route'
            assert "solid bounding box" in button.toolTip()
            assert 'only obstacle' in button.toolTip()
            assert '2nd' in button.toolTip()
            assert 'second-to-last' in button.toolTip()
            assert 'turn directions' in button.toolTip()
            assert 'nothing is written until OK' in button.toolTip()
            assert not button.isDefault() and not button.autoDefault()
        finally:
            _teardown(dialog)


class TestRoute:
    def test_fills_table_then_ok_is_one_write_one_undo(self, window, qapp):
        part = _load(window, qapp, BOX)
        before = window._editor.text()
        writes = _count_writes(window)
        dialog = _open(window, qapp)
        try:
            _set_rows(dialog, qapp, PORTS)
            want = _expected(part, PORTS)
            assert len(want) > 2
            _button(dialog).click()
            _settle(qapp, 6)
            assert dialog._rows() == want
            assert dialog._rows()[0] == ('-30', '20', '4')
            assert dialog._rows()[-1] == ('70', '20', '4')
            assert dialog._ok.isEnabled(), _note_copy(dialog)
            assert writes == [] and window._editor.text() == before
            close = (
                "Points 1 and 6 are closer to the part than the pipe's "
                'radius (30.16 mm), so the pipe cuts the part there. Move '
                'point 1 at least 0.17 mm and point 6 at least 0.17 mm '
                'further from the part.')
            assert dialog.warning_line() == close
            tip = dialog._note.toolTip()
            assert M.AUTO_ROUTE_FILLED.format(n=len(want)) in tip
            assert M.AUTO_ROUTE_REPLACED.format(m=2) in tip
            assert 'restores' not in tip, tip
            _assert_warning_ink(dialog)
            _set_cell(dialog, qapp, 1, 0, dialog._rows()[1][0])
            dialog._name.setText('Bypass')
            _settle(qapp, 4)
            dialog._ok.click()
            _settle(qapp, 8)
            assert len(writes) == 1, dialog._note.text()
            text = window._editor.text()
            assert re.search(r"part\.pipe_run\(\[.*\], pipe_size\(2, 40\), "
                             r"name='Bypass'\)$", text, re.M), text
            window._undo()
            _settle(qapp, 8)
            assert window._editor.text() == before
        finally:
            _teardown(dialog)

    def test_rows_stay_editable_after_route(self, window, qapp):
        _load(window, qapp, BOX)
        dialog = _open(window, qapp)
        try:
            _set_rows(dialog, qapp, PORTS)
            _button(dialog).click()
            _settle(qapp, 6)
            _set_cell(dialog, qapp, 1, 2, 'abc')
            assert not dialog._ok.isEnabled()
            assert dialog.warning_line() == ''
            assert dialog._note.text() == M.POINT_INVALID.format(
                row=2, axis='Z', unit='mm')
            assert not getattr(dialog, '_note_informational', True)
        finally:
            _teardown(dialog)

    def test_router_sees_bbox_half_od_gap_and_bend_field(self, monkeypatch):
        from kenforma.pipe import pipe_size
        from kenforma.part import Part
        from kenforma.units import mm
        part = Part(name='p')

        @part.sketch(part.XY_plane, name='s')
        def s(sk):
            z, a = 0 * mm, 40 * mm
            sk.polyline([(z, z), (a, z), (a, a), (z, a)], name='o')
            return sk
        part.extrude(s, depth=8.0 * mm, name='Pad')
        seen = {}
        real = R.route_line

        def spy(*a, **k):
            seen.update(k)
            return real(*a, **k)
        monkeypatch.setattr(R, 'route_line', spy)
        rows, error = M.auto_route(PORTS, 2.0, 40, 'LR', '60', 'mm',
                                   part=part)
        assert error == '' and rows
        assert seen['obstacles_si'] == (part.bbox_si(),)
        assert seen['clearance_si'] == pytest.approx(
            0.5 * float(pipe_size(2, 40).OD) * 0.0254 + 0.005)
        assert seen['radius_si'] == pytest.approx(0.060)
        assert rows == _expected(part, PORTS, radius_mm=60)

    def test_two_points_use_dominant_axis(self, monkeypatch):
        from kenforma.part import Part
        from kenforma.units import mm
        part = Part(name='p')

        @part.sketch(part.XY_plane, name='s')
        def s(sk):
            z, a = 0 * mm, 40 * mm
            sk.polyline([(z, z), (a, z), (a, a), (z, a)], name='o')
            return sk
        part.extrude(s, depth=8.0 * mm, name='Pad')
        seen = {}
        real = R.route_line

        def spy(*a, **k):
            seen['args'] = a
            seen.update(k)
            return real(*a, **k)
        monkeypatch.setattr(R, 'route_line', spy)
        rows, error = M.auto_route(TWO_OFF, 2.0, 40, 'LR', '', 'mm',
                                   part=part)
        assert error == '' and rows, error
        assert seen['args'][1] == (1.0, 0.0, 0.0)
        assert seen['args'][3] == (-1.0, 0.0, 0.0)
        assert rows == _expected(part, TWO_OFF)

    def test_auto_route_seed_offset_is_half_od_plus_two_r(self):
        from kenforma.pipe import pipe_size
        from kenforma.part import Part
        from kenforma.routing.weldment import elbow_radius
        from kenforma.units import mm
        part = Part(name='p')

        @part.sketch(part.XY_plane, name='s')
        def s(sk):
            z, a = 0 * mm, 40 * mm
            sk.polyline([(z, z), (a, z), (a, a), (z, a)], name='o')
            return sk
        part.extrude(s, depth=8.0 * mm, name='Pad')
        seed = M.auto_route_seed(part, 2.0, 40, 'LR', '', 'mm')
        assert seed is not None
        lo, hi = part.bbox_si()
        pipe = pipe_size(2, 40)
        offset = (0.5 * float(pipe.OD) * 0.0254
                  + 2.0 * elbow_radius(pipe.nominal, 'LR') * 0.0254)
        assert seed[0][0] * 0.001 == pytest.approx(lo[0] - offset)
        assert seed[1][0] * 0.001 == pytest.approx(hi[0] + offset)
        assert seed[0][1] * 0.001 == pytest.approx(0.5 * (lo[1] + hi[1]))
        assert seed[0][2] * 0.001 == pytest.approx(0.5 * (lo[2] + hi[2]))
        assert M.auto_route_seed(None, 2.0, 40, 'LR', '', 'mm') is None

    def test_default_table_first_click_fills(self, window, qapp):
        part = _load(window, qapp, BOX)
        dialog = _open(window, qapp)
        try:
            seed = M.auto_route_seed(part, 2.0, 40, 'LR', '', 'mm')
            assert seed is not None
            assert dialog._rows() == tuple(
                tuple(f'{v:g}' for v in p) for p in seed)
            assert dialog._rows()[0][0] != '0'
            assert len(dialog._rows()) == 2
            _button(dialog).click()
            _settle(qapp, 6)
            text = _note_copy(dialog)
            assert 'Auto-route filled' in text, text
            assert dialog._points.rowCount() > 2
            assert dialog._ok.isEnabled()
            _assert_neutral_ink(dialog)
        finally:
            _teardown(dialog)

    def test_nps_6_then_24_first_click_fills(self, window, qapp):
        part = _load(window, qapp, BOX)
        dialog = _open(window, qapp)
        try:
            seed2 = dialog._rows()
            _set_nps(dialog, qapp, 6.0)
            seed6 = dialog._rows()
            assert seed6 != seed2
            want6 = M.auto_route_seed(part, 6.0, dialog._schedule.currentData(),
                                      'LR', '', 'mm')
            assert seed6 == tuple(tuple(f'{v:g}' for v in p) for p in want6)
            _set_nps(dialog, qapp, 24.0)
            seed24 = dialog._rows()
            assert seed24 != seed6
            want24 = M.auto_route_seed(
                part, 24.0, dialog._schedule.currentData(), 'LR', '', 'mm')
            assert seed24 == tuple(
                tuple(f'{v:g}' for v in p) for p in want24)
            _button(dialog).click()
            _settle(qapp, 6)
            text = _note_copy(dialog)
            assert 'Auto-route filled' in text, text
            assert dialog._ok.isEnabled()
            _assert_neutral_ink(dialog)
        finally:
            _teardown(dialog)

    def test_edited_seed_survives_nps_change(self, window, qapp):
        _load(window, qapp, BOX)
        dialog = _open(window, qapp)
        try:
            _set_cell(dialog, qapp, 0, 0, dialog._rows()[0][0] + '1')
            kept = dialog._rows()
            _set_nps(dialog, qapp, 6.0)
            assert dialog._rows() == kept
            _set_nps(dialog, qapp, 24.0)
            assert dialog._rows() == kept
        finally:
            _teardown(dialog)

    @pytest.mark.parametrize('nps', [0.125, 0.25, 0.375])
    def test_small_nps_first_click_is_actionable(self, window, qapp, nps):
        _load(window, qapp, BOX)
        dialog = _open(window, qapp)
        try:
            _set_nps(dialog, qapp, nps)
            kept = dialog._rows()
            assert len(kept) == 2
            _button(dialog).click()
            _settle(qapp, 6)
            text = _note_copy(dialog)
            assert dialog._rows() == kept
            _plain(text)
            _assert_warning_ink(dialog)
            assert text.endswith(M.AUTO_ROUTE_KEPT), text
            assert 'has no ASME B16.9' in text, text
            assert 'Pick an NPS from 1/2 to 24' in text, text
            assert 'long-radius elbow' in text, text
        finally:
            _teardown(dialog)

    def test_elbow_change_reseeds_until_edit(self, window, qapp):
        part = _load(window, qapp, BOX)
        dialog = _open(window, qapp)
        try:
            seed_lr = dialog._rows()
            index = dialog._elbow.findData('SR')
            assert index >= 0
            dialog._elbow.setCurrentIndex(index)
            _settle(qapp, 4)
            seed_sr = dialog._rows()
            assert seed_sr != seed_lr
            want = M.auto_route_seed(part, 2.0, 40, 'SR', '', 'mm')
            assert seed_sr == tuple(tuple(f'{v:g}' for v in p) for p in want)
        finally:
            _teardown(dialog)

    def test_auto_route_fill_then_nps_refills(self, window, qapp):
        part = _load(window, qapp, BOX)
        dialog = _open(window, qapp)
        try:
            _button(dialog).click()
            _settle(qapp, 6)
            filled = dialog._rows()
            assert 'Auto-route filled' in _note_copy(dialog)
            assert len(filled) > 2
            _set_nps(dialog, qapp, 6.0)
            seed6 = _seed_rows(part, 6.0)
            want, error = M.auto_route(seed6, 6.0, 40, 'LR', '', 'mm',
                                       part=part)
            assert error == '' and want
            assert dialog._rows() == want != filled
            assert _note_copy(dialog) == M.AUTO_ROUTE_REFILLED.format(
                n=len(want))
            assert 'for the new pipe size.' in _note_copy(dialog)
            _assert_neutral_ink(dialog)
        finally:
            _teardown(dialog)

    def test_back_to_back_nps_refills(self, window, qapp):
        # #4642 QA2 MED: a refill keeps the table an app-made fill, so
        # NPS 2 -> 4 -> 6 refills twice (from_seed's 'or bool(refill)').
        part = _load(window, qapp, BOX)
        dialog = _open(window, qapp)
        try:
            _set_nps(dialog, qapp, 2.0)
            _button(dialog).click()
            _settle(qapp, 6)
            prev = dialog._rows()
            assert 'Auto-route filled' in _note_copy(dialog)
            for nps in (4.0, 6.0):
                _set_nps(dialog, qapp, nps)
                want, error = M.auto_route(
                    _seed_rows(part, nps), nps, 40, 'LR', '', 'mm',
                    part=part)
                assert error == '' and want
                assert dialog._rows() == want != prev, nps
                assert _note_copy(dialog) == M.AUTO_ROUTE_REFILLED.format(
                    n=len(want)), nps
                assert dialog._ok.isEnabled()
                prev = want
        finally:
            _teardown(dialog)

    def test_replaced_one_middle_point_is_singular(self, window, qapp):
        _load(window, qapp, BOX)
        dialog = _open(window, qapp)
        try:
            _set_rows(dialog, qapp, (
                ('-300', '20', '4'), ('-400', '20', '4'),
                ('400', '20', '4')))
            _button(dialog).click()
            _settle(qapp, 6)
            text = _note_copy(dialog)
            assert M.AUTO_ROUTE_REPLACED_ONE in text, text
            assert 'typed middle points' not in text, text
            assert 'restores' not in text, text
            _assert_neutral_ink(dialog)
            assert dialog._ok.isEnabled()
        finally:
            _teardown(dialog)

    def test_two_far_points_fill(self, window, qapp):
        part = _load(window, qapp, BOX)
        dialog = _open(window, qapp)
        try:
            _set_rows(dialog, qapp, TWO_FAR)
            want = _expected(part, TWO_FAR)
            _button(dialog).click()
            _settle(qapp, 6)
            assert dialog._rows() == want
            text = _note_copy(dialog)
            assert text == M.AUTO_ROUTE_FILLED.format(n=len(want)), text
            assert 'no room for a' not in text
            assert M.AUTO_ROUTE_REPLACED.format(m=0) not in text
            _assert_neutral_ink(dialog)
            assert dialog._ok.isEnabled()
        finally:
            _teardown(dialog)

    def test_refill_blocks_signals(self, window, qapp, monkeypatch):
        _load(window, qapp, BOX)
        dialog = _open(window, qapp)
        try:
            _set_rows(dialog, qapp, PORTS)
            calls = {'n': 0}
            orig = dialog._refresh_validity_body

            def spy(*a, **k):
                calls['n'] += 1
                return orig(*a, **k)
            monkeypatch.setattr(dialog, '_refresh_validity_body', spy)
            _button(dialog).click()
            _settle(qapp, 6)
            assert len(dialog._rows()) > 2
            assert calls['n'] == 1, calls
        finally:
            _teardown(dialog)

    def test_refill_fits_height(self, window, qapp):
        _load(window, qapp, BOX)
        dialog = _open(window, qapp)
        try:
            _set_rows(dialog, qapp, PORTS)
            before = int(dialog._points.height())
            rows_before = dialog._points.rowCount()
            _button(dialog).click()
            _settle(qapp, 6)
            assert dialog._points.rowCount() > rows_before
            assert int(dialog._points.height()) > before
            floor = dialog._points_two_row_floor()
            assert int(dialog._points.minimumHeight()) >= floor
        finally:
            _teardown(dialog)


def _refused(window, qapp, source, rows, want, monkeypatch=None,
             patch=None):
    _load(window, qapp, source)
    writes = _count_writes(window)
    dialog = _open(window, qapp)
    try:
        if rows is not None:
            _set_rows(dialog, qapp, rows)
        if patch is not None:
            monkeypatch.setattr(R, 'route_line', patch)
        kept = dialog._rows()
        ok = dialog._ok.isEnabled()
        _button(dialog).click()
        _settle(qapp, 6)
        assert dialog._rows() == kept
        assert dialog._ok.isEnabled() == ok
        assert writes == []
        text = _note_copy(dialog)
        _plain(text)
        if callable(want):
            want(text)
        else:
            assert text == want, text
        assert text.endswith(M.AUTO_ROUTE_KEPT)
        _assert_warning_ink(dialog)
    finally:
        _teardown(dialog)


class TestRefusals:
    def test_no_solid(self, window, qapp):
        _refused(window, qapp, GUIDE_ONLY,
                 (('0', '0', '0'), ('300', '0', '0')),
                 M.AUTO_ROUTE_NO_SOLID)

    def test_first_leg_off_axis(self, window, qapp):
        _refused(window, qapp, BOX,
                 (('-30', '20', '4'), ('-60', '30', '4'),
                  ('100', '20', '4'), ('70', '20', '4')),
                 M.AUTO_ROUTE_AXIS.format(leg='first', a=1, b=2,
                                          port='start'))

    def test_last_leg_off_axis(self, window, qapp):
        _refused(window, qapp, BOX,
                 (('-30', '20', '4'), ('-60', '20', '4'),
                  ('100', '20', '9'), ('70', '20', '4')),
                 M.AUTO_ROUTE_AXIS.format(leg='last', a=3, b=4,
                                          port='end'))

    def test_repeated_port_point_is_off_axis(self, window, qapp):
        _refused(window, qapp, BOX,
                 (('-30', '20', '4'), ('-30', '20', '4'),
                  ('100', '20', '4'), ('70', '20', '4')),
                 M.AUTO_ROUTE_AXIS.format(leg='first', a=1, b=2,
                                          port='start'))

    def test_bad_cell(self, window, qapp):
        rows = list(PORTS)
        rows[2] = ('100', 'x', '4')
        _refused(window, qapp, BOX, rows,
                 M.POINT_INVALID.format(row=3, axis='Y', unit='mm')
                 + ' ' + M.AUTO_ROUTE_KEPT)

    @pytest.mark.parametrize('code', ['no_route', 'search_limit'])
    def test_no_route_no_straight_fallback(self, window, qapp,
                                           monkeypatch, code):
        def none(*a, **k):
            raise RouteError('route_line: no route found.', code=code)
        _refused(window, qapp, BOX, FAR_PORTS,
                 M.AUTO_ROUTE_NO_ROUTE.format(last=4), monkeypatch, none)

    def test_other_router_refusal_is_plain(self, window, qapp,
                                           monkeypatch):
        def bad(*a, **k):
            raise RouteError('route_line: radius_si must be positive.',
                             code='radius')
        _refused(window, qapp, BOX, PORTS,
                 'Radius_si must be positive. ' + M.AUTO_ROUTE_KEPT,
                 monkeypatch, bad)

    def test_unbuildable_route_keeps_table(self, window, qapp,
                                           monkeypatch):
        def short(*a, **k):
            return R.RouteSpec(((-0.03, 0.02, 0.004), (-0.031, 0.02, 0.004),
                                (-0.031, 0.021, 0.004)), 0.05, 0.002, 1)

        def check(text):
            assert text.startswith('Auto-route found a route the pipe run '
                                   'cannot build: '), text
        _refused(window, qapp, BOX, PORTS, check, monkeypatch, short)

    def test_no_part(self):
        rows, error = M.auto_route(PORTS, 2.0, 40, 'LR', '', 'mm',
                                   part=None)
        assert rows == () and error == M.AUTO_ROUTE_NO_PART

    def test_port_inside_bbox(self, window, qapp):
        _refused(window, qapp, BOX, INSIDE, M.AUTO_ROUTE_INSIDE.format(k=1))

    def test_end_port_inside_bbox(self, window, qapp):
        rows = (('-30', '20', '4'), ('-60', '20', '4'),
                ('100', '20', '4'), ('20', '20', '4'))
        _refused(window, qapp, BOX, rows, M.AUTO_ROUTE_INSIDE.format(k=4))

    @pytest.mark.parametrize('code', ['no_route', 'search_limit'])
    def test_too_close_names_the_port(self, window, qapp, monkeypatch, code):
        def none(*a, **k):
            raise RouteError('route_line: no route found.', code=code)
        _refused(window, qapp, BOX, PORTS,
                 M.AUTO_ROUTE_TOO_CLOSE.format(k=1), monkeypatch, none)

    def test_too_close_names_the_end_port(self, window, qapp, monkeypatch):
        def none(*a, **k):
            raise RouteError('route_line: no route found.', code='no_route')
        rows = (('-300', '20', '4'), ('-400', '20', '4'),
                ('100', '20', '4'), ('70', '20', '4'))
        _refused(window, qapp, BOX, rows,
                 M.AUTO_ROUTE_TOO_CLOSE.format(k=4), monkeypatch, none)

    def test_too_close_limit_is_half_od_plus_radius(self, monkeypatch):
        from kenforma.pipe import pipe_size
        from kenforma.part import Part
        from kenforma.routing.weldment import elbow_radius
        from kenforma.units import mm
        part = Part(name='p')

        @part.sketch(part.XY_plane, name='s')
        def s(sk):
            z, a = 0 * mm, 40 * mm
            sk.polyline([(z, z), (a, z), (a, a), (z, a)], name='o')
            return sk
        part.extrude(s, depth=8.0 * mm, name='Pad')
        pipe = pipe_size(2, 40)
        limit_mm = (0.5 * float(pipe.OD) * 0.0254
                    + elbow_radius(pipe.nominal, 'LR') * 0.0254) * 1000

        def none(*a, **k):
            raise RouteError('route_line: no route found.', code='no_route')
        monkeypatch.setattr(R, 'route_line', none)

        def four(x0):
            return ((f'{x0:g}', '20', '4'), (f'{x0 - 50:g}', '20', '4'),
                    ('500', '20', '4'), ('400', '20', '4'))

        inside = four(-(limit_mm * 0.5))
        rows, error = M.auto_route(inside, 2.0, 40, 'LR', '', 'mm',
                                   part=part)
        assert rows == () and error == M.AUTO_ROUTE_TOO_CLOSE.format(k=1)
        outside = four(-(limit_mm + 20))
        rows, error = M.auto_route(outside, 2.0, 40, 'LR', '', 'mm',
                                   part=part)
        assert rows == () and error == M.AUTO_ROUTE_NO_ROUTE.format(last=4)

    def test_no_route_names_point_numbers(self, window, qapp, monkeypatch):
        def none(*a, **k):
            raise RouteError('route_line: no route found.', code='no_route')
        want = M.AUTO_ROUTE_NO_ROUTE.format(last=4)
        assert 'point 1' in want and 'point 4' in want
        assert 'Move point' in want
        _refused(window, qapp, BOX, FAR_PORTS, want, monkeypatch, none)


class TestRouteText:
    @pytest.mark.parametrize('value,text', [
        (1234.5678, '1234.5678'), (-0.0, '0'), (68.1, '68.1'),
        (0.1 + 0.2, '0.3'), (-1e-12, '0'), (96.2000000001, '96.2')])
    def test_cells(self, value, text):
        assert M.route_text(value) == text

    def test_inch_file(self):
        from kenforma.part import Part
        from kenforma.units import inch
        part = Part(name='p')

        @part.sketch(part.XY_plane, name='s')
        def s(sk):
            z, a = 0 * inch, 2 * inch
            sk.polyline([(z, z), (a, z), (a, a), (z, a)], name='o')
            return sk
        part.extrude(s, depth=0.5 * inch, name='Pad')
        rows = (('-1', '1', '0.25'), ('-3', '1', '0.25'),
                ('5', '1', '0.25'), ('3', '1', '0.25'))
        out, error = M.auto_route(rows, 1.0, 40, 'LR', '', 'inch',
                                  part=part)
        assert error == '', error
        assert out[0] == ('-1', '1', '0.25')
        assert out[-1] == ('3', '1', '0.25')
        spec, err, _f = M.validate(out, 1.0, 40, 'LR', '', '', 'inch')
        assert spec is not None, err


# -- l39_641: #4630 follow-ups (QA2 FU1-FU6, UXC FU MEDs) -----------------

REFILL_NPS = (3.5, 4.0, 5.0, 6.0, 8.0, 10.0, 12.0, 14.0, 16.0, 18.0,
              20.0, 24.0)


def _pad_part():
    from kenforma.part import Part
    from kenforma.units import mm
    part = Part(name='p')

    @part.sketch(part.XY_plane, name='s')
    def s(sk):
        z, a = 0 * mm, 40 * mm
        sk.polyline([(z, z), (a, z), (a, a), (z, a)], name='o')
        return sk
    part.extrude(s, depth=8.0 * mm, name='Pad')
    return part


def _polyline_gap_si(rows, box, steps=400):
    """Smallest distance from the routed centreline to ``box``, metres."""
    pts = [tuple(float(v) * 0.001 for v in r) for r in rows]
    best = float('inf')
    for a, b in zip(pts, pts[1:]):
        for i in range(steps + 1):
            t = i / steps
            p = tuple(x + (y - x) * t for x, y in zip(a, b))
            best = min(best, M._aabb_distance_si(p, box))
    return best


class TestFollowUps:
    """FU1: fill from the seed, then a size change, routes again on the
    new seed (QA2 saw NPS 3.5-24 refuse 'too close' on app-placed
    ports). FU2: the B16.9 size refusal names the combo's fraction and
    gives a next step. FU3: a 5 mm wall gap. FU4-FU6: lock, strict
    inside and bend-reseed pins."""

    @pytest.mark.parametrize('nps', REFILL_NPS)
    def test_fill_then_size_change_then_click_fills(self, window, qapp,
                                                    nps):
        part = _load(window, qapp, BOX)
        dialog = _open(window, qapp)
        try:
            _button(dialog).click()
            _settle(qapp, 6)
            assert len(dialog._rows()) > 2
            _set_nps(dialog, qapp, nps)
            refilled = dialog._rows()
            assert len(refilled) > 2, _note_copy(dialog)
            assert refilled[0] == _seed_rows(part, nps)[0]
            assert dialog._ok.isEnabled(), _note_copy(dialog)
            _button(dialog).click()
            _settle(qapp, 6)
            text = _note_copy(dialog)
            assert text.startswith('Auto-route filled'), text
            assert 'too close' not in text
            assert dialog._rows() == refilled
            assert dialog._ok.isEnabled(), text
        finally:
            _teardown(dialog)

    def test_elbow_change_after_fill_refill(self, window, qapp):
        part = _load(window, qapp, BOX)
        dialog = _open(window, qapp)
        try:
            _button(dialog).click()
            _settle(qapp, 6)
            dialog._elbow.setCurrentIndex(dialog._elbow.findData('SR'))
            _settle(qapp, 4)
            want, extra = M.auto_route(_seed_rows(part, 2.0, 'SR'), 2.0,
                                       40, 'SR', '', 'mm', part=part)
            assert extra == '' and dialog._rows() == want
            assert _note_copy(dialog) == M.AUTO_ROUTE_REFILLED_ELBOW.format(
                n=len(want))
            assert 'for the new elbow.' in _note_copy(dialog)
        finally:
            _teardown(dialog)

    def test_schedule_change_after_fill_unchanged(self, window, qapp):
        _load(window, qapp, BOX)
        dialog = _open(window, qapp)
        try:
            _button(dialog).click()
            _settle(qapp, 6)
            filled = dialog._rows()
            keep = dialog._schedule.currentData()
            other = next(i for i in range(dialog._schedule.count())
                         if dialog._schedule.itemData(i) != keep)
            dialog._schedule.setCurrentIndex(other)
            _settle(qapp, 4)
            assert dialog._rows() == filled
            assert _note_copy(dialog) == M.AUTO_ROUTE_UNCHANGED_SCHEDULE
            assert 'filled again' not in _note_copy(dialog)
        finally:
            _teardown(dialog)

    def test_fill_from_typed_ports_then_nps_keeps_table(self, window,
                                                        qapp):
        _load(window, qapp, BOX)
        dialog = _open(window, qapp)
        try:
            _set_rows(dialog, qapp, FAR_PORTS)
            dialog._lock_seed()
            _button(dialog).click()
            _settle(qapp, 6)
            filled = dialog._rows()
            assert len(filled) > 2
            _set_nps(dialog, qapp, 6.0)
            assert dialog._rows() == filled
        finally:
            _teardown(dialog)

    def test_fill_then_edit_then_nps_keeps_table(self, window, qapp):
        _load(window, qapp, BOX)
        dialog = _open(window, qapp)
        try:
            _button(dialog).click()
            _settle(qapp, 6)
            _set_cell(dialog, qapp, 1, 2, dialog._rows()[1][2] + '1')
            kept = dialog._rows()
            _set_nps(dialog, qapp, 6.0)
            assert dialog._rows() == kept
        finally:
            _teardown(dialog)

    def test_bend_keystroke_after_fill_does_not_route(self, window, qapp,
                                                      monkeypatch):
        _load(window, qapp, BOX)
        dialog = _open(window, qapp)
        try:
            _button(dialog).click()
            _settle(qapp, 6)
            filled = dialog._rows()
            calls = []
            real = R.route_line

            def spy(*a, **k):
                calls.append(1)
                return real(*a, **k)
            monkeypatch.setattr(R, 'route_line', spy)
            dialog._bend.setText('150')
            _settle(qapp, 4)
            assert calls == []
            assert dialog._rows() == filled
        finally:
            _teardown(dialog)

    @pytest.mark.parametrize('nps,kind,elbow,want', [
        (0.125, 'long', 'LR', 'NPS 1/8 has no ASME B16.9 long-radius '
         'elbow. Pick an NPS from 1/2 to 24, or type a Bend radius.'),
        (0.375, 'long', 'LR', 'NPS 3/8 has no ASME B16.9 long-radius '
         'elbow. Pick an NPS from 1/2 to 24, or type a Bend radius.'),
        (0.75, 'short', 'SR', 'NPS 3/4 has no ASME B16.9 short-radius '
         'elbow. Pick an NPS from 1 to 24, or type a Bend radius.'),
    ])
    def test_elbow_size_copy(self, nps, kind, elbow, want):
        from kenforma.routing.weldment import elbow_radius
        with pytest.raises(RouteError) as info:
            elbow_radius(nps, elbow)
        assert M.plain_copy(info.value) == want

    def test_small_nps_note_uses_fraction(self, window, qapp):
        _load(window, qapp, BOX)
        dialog = _open(window, qapp)
        try:
            _set_nps(dialog, qapp, 0.125)
            _button(dialog).click()
            _settle(qapp, 6)
            text = _note_copy(dialog)
            assert text.startswith('NPS 1/8 has no ASME B16.9'), text
            assert 'Pick an NPS from 1/2 to 24, or type a Bend radius.' in text
            assert '0.125' not in text
        finally:
            _teardown(dialog)

    def test_small_nps_with_bend_radius_fills(self, window, qapp):
        _load(window, qapp, BOX)
        dialog = _open(window, qapp)
        try:
            _set_nps(dialog, qapp, 0.125)
            dialog._bend.setText('20')
            _settle(qapp, 4)
            _button(dialog).click()
            _settle(qapp, 6)
            text = _note_copy(dialog)
            assert text.startswith('Auto-route filled'), text
        finally:
            _teardown(dialog)

    @pytest.mark.parametrize('nps', [1.0, 2.0, 6.0])
    def test_wall_gap(self, nps):
        from kenforma.pipe import pipe_size
        part = _pad_part()
        od = float(pipe_size(nps, 40).OD) * 0.0254
        rows, extra = M.auto_route(FAR_PORTS, nps, 40, 'LR', '', 'mm',
                                   part=part)
        assert extra == '' and rows
        assert 'no room for a' not in extra
        gap = _polyline_gap_si(rows, part.bbox_si()) - 0.5 * od
        assert gap >= 0.005 - 1e-9, gap
        assert M.AUTO_ROUTE_WALL_GAP_SI == 0.005

    def test_tooltip_names_the_gap(self):
        assert '5 mm gap' in M.AUTO_ROUTE_TOOLTIP

    def test_edit_then_revert_stays_locked(self, window, qapp):
        _load(window, qapp, BOX)
        dialog = _open(window, qapp)
        try:
            seed = dialog._rows()
            _set_cell(dialog, qapp, 0, 0, seed[0][0] + '1')
            _set_cell(dialog, qapp, 0, 0, seed[0][0])
            assert dialog._rows() == seed
            _set_nps(dialog, qapp, 6.0)
            assert dialog._rows() == seed
        finally:
            _teardown(dialog)

    def test_port_on_bbox_face_is_not_inside(self, monkeypatch):
        part = _pad_part()

        def none(*a, **k):
            raise RouteError('route_line: no route found.', code='no_route')
        monkeypatch.setattr(R, 'route_line', none)
        on_face = (('0', '20', '4'), ('-50', '20', '4'),
                   ('500', '20', '4'), ('400', '20', '4'))
        rows, error = M.auto_route(on_face, 2.0, 40, 'LR', '', 'mm',
                                   part=part)
        assert rows == ()
        assert error == M.AUTO_ROUTE_TOO_CLOSE.format(k=1)

    @pytest.mark.parametrize('bend', ['60', '150', '1000'])
    def test_seed_follows_bend_field(self, window, qapp, bend):
        part = _load(window, qapp, BOX)
        dialog = _open(window, qapp)
        try:
            before = dialog._rows()
            dialog._bend.setText(bend)
            _settle(qapp, 4)
            assert dialog._rows() == _seed_rows(part, 2.0, bend=bend)
            assert dialog._rows() != before
        finally:
            _teardown(dialog)

    def test_no_room_for_gap_routes_as_before(self, monkeypatch):
        from kenforma.pipe import pipe_size
        part = _pad_part()
        half_od = 0.5 * float(pipe_size(2, 40).OD) * 0.0254
        real = R.route_line
        seen = []

        def spy(*a, **k):
            seen.append(k['clearance_si'])
            if k['clearance_si'] > half_od + 1e-9:
                raise RouteError('route_line: no route found.',
                                 code='no_route')
            return real(*a, **k)
        monkeypatch.setattr(R, 'route_line', spy)
        rows, extra = M.auto_route(FAR_PORTS, 2.0, 40, 'LR', '', 'mm',
                                   part=part)
        assert extra == ''
        assert seen == [pytest.approx(half_od + 0.005),
                        pytest.approx(half_od)]
        want = R.route_line(
            tuple(float(v) * 0.001 for v in FAR_PORTS[0]),
            (-1.0, 0.0, 0.0),
            tuple(float(v) * 0.001 for v in FAR_PORTS[-1]),
            (1.0, 0.0, 0.0),
            radius_si=_lr_radius_si(2),
            obstacles_si=(part.bbox_si(),), clearance_si=half_od)
        assert rows == tuple(tuple(M.route_text(v / 0.001) for v in p)
                             for p in want.points_si)
        skin = M._pipe_skin_gap_si(
            want.points_si, _lr_radius_si(2), 2 * half_od, part.bbox_si())
        assert skin >= M.AUTO_ROUTE_WALL_GAP_SI - 1e-9, skin

    def test_unbuildable_gap_route_routes_as_before(self, monkeypatch):
        from kenforma.pipe import pipe_size
        part = _pad_part()
        half_od = 0.5 * float(pipe_size(2, 40).OD) * 0.0254
        real = R.route_line

        class Bad:
            points_si = ((0.0, 0.0, 0.0), (0.0, 0.0, 0.0))

        def spy(*a, **k):
            if k['clearance_si'] > half_od + 1e-9:
                return Bad()
            return real(*a, **k)
        monkeypatch.setattr(R, 'route_line', spy)
        rows, extra = M.auto_route(FAR_PORTS, 2.0, 40, 'LR', '', 'mm',
                                   part=part)
        assert extra == '' and len(rows) > 2
        assert rows[0] == ('-300', '20', '4')

    def test_no_gap_copy_uses_wall_gap_si_and_measured_clearance(
            self, monkeypatch):
        assert M.AUTO_ROUTE_WALL_GAP_SI == 0.005
        assert M.auto_route_no_gap(0.006) == ''
        assert M.auto_route_no_gap(0.005) == ''
        assert M.auto_route_no_gap(0.0) == (
            'There is no room for a 5 mm gap; the pipe touches '
            "the part's box.")
        assert M.auto_route_no_gap(0.0029) == (
            'There is no room for a 5 mm gap; the pipe passes '
            "2.9 mm from the part's box.")
        monkeypatch.setattr(M, 'AUTO_ROUTE_WALL_GAP_SI', 0.003)
        assert M.auto_route_no_gap(0.0) == (
            'There is no room for a 3 mm gap; the pipe touches '
            "the part's box.")
        assert M.auto_route_no_gap(0.004) == ''
        assert M.auto_route_no_gap(0.002) == (
            'There is no room for a 3 mm gap; the pipe passes '
            "2.0 mm from the part's box.")

    @pytest.mark.parametrize('skin', [-0.0001, -0.002, -1.0])
    def test_negative_gap_says_cuts_into(self, skin):
        # #4642 UXC LOW: fillet arcs can bring the skin inside the box;
        # the note never prints a negative distance or 'touches'.
        text = M.auto_route_no_gap(skin)
        assert text == (
            'There is no room for a 5 mm gap; the pipe cuts into '
            "the part's box.")
        assert '-' not in text and 'touches' not in text

    @pytest.mark.parametrize('skin', [-0.00004, 0.0, 0.00004])
    def test_near_zero_gap_still_touches(self, skin):
        assert M.auto_route_no_gap(skin) == M.AUTO_ROUTE_NO_GAP_TOUCHES.format(
            gap=5)

    @pytest.mark.parametrize('skin,dist', [
        (0.00495, '4.9'), (0.004999, '4.9'), (0.0049999999, '4.9'),
        (0.0029, '2.9'), (0.002, '2.0'),
    ])
    def test_passes_rounds_down_below_the_gap(self, skin, dist):
        # #4642 QA2 NIT: 4.95-5 mm never reads 'passes 5.0 mm'.
        text = M.auto_route_no_gap(skin)
        assert f'passes {dist} mm' in text, text
        assert 'passes 5.0 mm' not in text

    def test_fallback_far_ports_have_no_note(self, window, qapp,
                                             monkeypatch):
        from kenforma.pipe import pipe_size
        part = _load(window, qapp, BOX)
        half_od = 0.5 * float(pipe_size(2, 40).OD) * 0.0254
        real = R.route_line

        def spy(*a, **k):
            if k['clearance_si'] > half_od + 1e-9:
                raise RouteError('route_line: no route found.',
                                 code='no_route')
            return real(*a, **k)
        monkeypatch.setattr(R, 'route_line', spy)
        rows, extra = M.auto_route(TWO_FAR, 2.0, 40, 'LR', '', 'mm',
                                   part=part)
        assert extra == '' and rows
        dialog = _open(window, qapp)
        try:
            _set_rows(dialog, qapp, TWO_FAR)
            dialog._lock_seed()
            _button(dialog).click()
            _settle(qapp, 6)
            text = _note_copy(dialog)
            assert text == M.AUTO_ROUTE_FILLED.format(n=len(rows))
            assert 'no room for a' not in text
            assert dialog._rows() == rows
            _assert_neutral_ink(dialog)
            assert dialog._ok.isEnabled()
        finally:
            _teardown(dialog)

    def test_fallback_close_ports_name_measured_gap(self, window, qapp,
                                                    monkeypatch):
        from kenforma.pipe import pipe_size
        part = _load(window, qapp, BOX)
        nps = 2.0
        od = float(pipe_size(nps, 40).OD) * 0.0254
        half_od = 0.5 * od
        d_mm = (half_od + 0.002) * 1000
        close = ((f'{-d_mm:g}', '20', '4'), (f'{-d_mm - 30:g}', '20', '4'),
                 (f'{40 + d_mm + 30:g}', '20', '4'),
                 (f'{40 + d_mm:g}', '20', '4'))
        real = R.route_line

        def spy(*a, **k):
            if k['clearance_si'] > half_od + 1e-9:
                raise RouteError('route_line: no route found.',
                                 code='no_route')
            return real(*a, **k)
        monkeypatch.setattr(R, 'route_line', spy)
        rows, extra = M.auto_route(close, nps, 40, 'LR', '', 'mm',
                                   part=part)
        assert rows and extra
        pts = [tuple(float(v) * 0.001 for v in r) for r in rows]
        skin = M._pipe_skin_gap_si(
            pts, _lr_radius_si(nps), od, part.bbox_si())
        assert extra == M.auto_route_no_gap(skin)
        assert skin < M.AUTO_ROUTE_WALL_GAP_SI
        assert 'passes' in extra and 'touches' not in extra
        dialog = _open(window, qapp)
        try:
            _set_rows(dialog, qapp, close)
            dialog._lock_seed()
            _button(dialog).click()
            _settle(qapp, 6)
            # #4642 UXC MED: the measured-gap note leads in warning
            # ink; the fill line follows in the neutral ink.
            assert dialog.warning_line() == extra
            assert dialog._note.toolTip().startswith(
                extra + '\n' + M.AUTO_ROUTE_FILLED.format(n=len(rows)))
            _assert_warning_ink(dialog)
            assert dialog._ok.isEnabled()
            # l39_643: the fallback's straight legs keep OD/2, so the
            # through-solid warning stays off after the fill.
            tip = dialog._note.toolTip()
            assert 'run through the part' not in tip
            assert 'cuts the part there' not in tip
        finally:
            _teardown(dialog)

    @pytest.mark.parametrize('bend,nps', [
        ('60', 24.0), ('60', 12.0), ('40', 8.0),
    ])
    def test_refill_refusal_keeps_the_fill(self, window, qapp, bend, nps):
        _load(window, qapp, BOX)
        dialog = _open(window, qapp)
        try:
            dialog._bend.setText(bend)
            _settle(qapp, 4)
            _button(dialog).click()
            _settle(qapp, 6)
            filled = dialog._rows()
            assert len(filled) > 2
            _set_nps(dialog, qapp, nps)
            assert dialog._rows() == filled
            text = _note_copy(dialog)
            assert M.AUTO_ROUTE_KEPT in text, text
            assert 'were not changed' in text, text
            assert len(dialog._rows()) == len(filled)
            # #4642 UI MED: the refusal re-checks OK against the kept
            # table instead of leaving it as it was mid-refill.
            spec, _err, _field = dialog._parsed()
            assert dialog._ok.isEnabled() == (spec is not None)
        finally:
            _teardown(dialog)

    def test_port_just_beyond_too_close_still_routes(self):
        from kenforma.pipe import pipe_size
        from kenforma.routing.weldment import elbow_radius
        part = _pad_part()
        nps = 2.0
        od = float(pipe_size(nps, 40).OD) * 0.0254
        radius = elbow_radius(nps, 'LR') * 0.0254
        d_mm = (0.5 * od + radius + 0.002) * 1000
        rows_in = ((f'{-d_mm:g}', '20', '4'), (f'{-d_mm - 50:g}', '20', '4'),
                   (f'{40 + d_mm + 50:g}', '20', '4'),
                   (f'{40 + d_mm:g}', '20', '4'))
        rows, extra = M.auto_route(rows_in, nps, 40, 'LR', '', 'mm',
                                   part=part)
        assert rows, extra
        assert 'too close' not in extra

    @pytest.mark.parametrize('delta_mm,too_close', [
        (2.0, False), (-2.0, True),
    ])
    def test_failed_route_hits_the_too_close_boundary(
            self, monkeypatch, delta_mm, too_close):
        # #4642 QA2 LOW: force the router to fail so the OD/2 + R
        # too-close check itself runs on both sides of its boundary.
        from kenforma.pipe import pipe_size
        from kenforma.routing.weldment import elbow_radius
        part = _pad_part()
        nps = 2.0
        od = float(pipe_size(nps, 40).OD) * 0.0254
        radius = elbow_radius(nps, 'LR') * 0.0254
        d_mm = (0.5 * od + radius) * 1000 + delta_mm
        rows_in = ((f'{-d_mm:g}', '20', '4'), (f'{-d_mm - 50:g}', '20', '4'),
                   (f'{40 + 400:g}', '20', '4'),
                   (f'{40 + 300:g}', '20', '4'))

        def refuse(*_a, **_k):
            raise RouteError('route_line: no route found.', code='no_route')
        monkeypatch.setattr(R, 'route_line', refuse)
        rows, extra = M.auto_route(rows_in, nps, 40, 'LR', '', 'mm',
                                   part=part)
        assert rows == ()
        if too_close:
            assert extra == M.AUTO_ROUTE_TOO_CLOSE.format(k=1)
        else:
            assert extra == M.AUTO_ROUTE_NO_ROUTE.format(last=4)


def _lr_radius_si(nps):
    from kenforma.pipe import pipe_size
    from kenforma.routing.weldment import elbow_radius
    return elbow_radius(pipe_size(nps, 40).nominal, 'LR') * 0.0254
