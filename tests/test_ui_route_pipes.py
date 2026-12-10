"""
tests/test_ui_route_pipes.py
============================
Ctrl+K Route Pipes… in parts (l39_655; Andrew 2026-11-30 12:40 CT
"Recs": a table of lines, ``route_lines`` with the host bbox, N frozen
pipe_run lines in one undo).

Pins: one discovered part-only row that is top-1 for 'route pipes'
(Pipe Run… stays top-1 for 'pipe run' / 'pipe route'); Qt-free import
and bind; NPS 2 Sch 40 preselected (not the first row) and one line
seeded from the real window part's box; live cell / direction / bend
refusals keep OK off; OK routes every line, is one write and one undo
and adds N sweeps whose frozen points clear the part box and each
other; routing refusals (a port inside the box, ports on top of each
other, no route) leave the source unchanged and keep the form open;
Cancel / Esc write nothing; assembly disabled; unique mnemonics;
13 -> 26 -> 13 px live == fresh on box and DejaVu fonts; DPI 144 /
533x533 note >= heightForWidth and buttons clear of the body with the
frame parked, plus live-grow cells. DPI 144 and DejaVu cells relaunch
this file's own node. No display marker.
"""

from __future__ import annotations

import inspect
import os
import re
import subprocess
import sys
from types import SimpleNamespace

import pytest

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

from ._qt import require_editor_qt  # noqa: E402

require_editor_qt()

from PyQt6.QtCore import QRect, Qt  # noqa: E402
from PyQt6.QtGui import QFont, QFontMetrics, QKeySequence, QScreen  # noqa: E402
from PyQt6.QtTest import QTest  # noqa: E402
from PyQt6.QtWidgets import QFormLayout, QLabel, QPushButton  # noqa: E402

from kenforma.ui.primary_chrome import COMMAND_REGISTRY, filter_commands  # noqa: E402

import kenforma.ui.product_pipe_run as PR  # noqa: E402
import kenforma.ui.product_route_pipes as M  # noqa: E402
from kenforma.ui.product_route_pipes_dialog import (  # noqa: E402
    RoutePipesDialog,
    open_route_pipes_dialog,
)

from .test_ui_pipe_run_auto_route import BOX  # noqa: E402
from .test_ui_product_pipe_run_dialog import (  # noqa: E402,F401
    REPO,
    SOURCE as GUIDE_ONLY,
    _alias_dejavu,
    _assert_buttons_clear_of_body,
    _assert_frame_and_buttons_on_screen,
    _assert_note_reaches_hfw,
    _chrome,
    _count_writes,
    _dejavu,
    _discovered,
    _load,
    _park_bottom,
    _park_bottom_right,
    _plain,
    _process_dpi,
    _relaunch,
    _settle,
    _teardown,
    qapp,
    window,
)

DIALOG = 'kenforma.ui.product_route_pipes_dialog'
CMD_MODULE = 'kenforma.ui.product_commands.cmd_85_route_pipes'
PAD_BOX_SI = ((0.0, 0.0, 0.0), (0.04, 0.04, 0.008))


def _open(window, qapp):
    dialog = open_route_pipes_dialog(window)
    assert isinstance(dialog, RoutePipesDialog)
    _settle(qapp, 6)
    return dialog


def _set_row(dialog, qapp, row, cells):
    while dialog._points.rowCount() <= row:
        dialog._add.click()
        _settle(qapp, 2)
    for col, text in enumerate(cells):
        dialog._points.item(row, col).setText(text)
    _settle(qapp, 4)


def _sweeps(window):
    return [f.name for f in window._last_part.features if f.kind == 'sweep']


def _calls(text):
    return re.findall(r'^part\.pipe_run\(.*\)$', text, re.M)


def _points_of(call):
    nums = re.findall(
        r'\((-?[0-9.e+-]+) \* mm, (-?[0-9.e+-]+) \* mm, '
        r'(-?[0-9.e+-]+) \* mm\)', call)
    return [tuple(float(v) * 1e-3 for v in p) for p in nums]


def _seg_box(a, b, half):
    return (tuple(min(a[k], b[k]) - half for k in range(3)),
            tuple(max(a[k], b[k]) + half for k in range(3)))


def _overlap(p, q):
    return all(p[0][k] < q[1][k] and q[0][k] < p[1][k] for k in range(3))


def refusal_strings():
    return (
        M.POINT_INVALID.format(row=12, end='start', unit='mm'),
        M.DIR_INVALID.format(row=12, end='end'),
        M.NO_LINES,
        PR.BEND_INVALID.format(unit='mm'),
        M.ROUTE_TOO_CLOSE.format(
            row=12, end='start',
            radius=PR.route_text(
                0.5 * PR._od_radius_si(
                    2.0, 40, 'LR', None, PR.si_per_unit('mm'))[0]
                / PR.si_per_unit('mm')),
            unit='mm'),
        M.ROUTE_NO_ROUTE.format(row=12),
        M.ROUTE_PORTS_CLASH.format(row=11, other=12),
        M.ROUTE_UNBUILDABLE.format(row=12, why=M.validate(
            (('0, 0, 0', '+X', '300, 0, 0', '-X'),), 2.0, 40, 'LR', '10',
            '', 'mm')[1]),
        M.READY.format(n='12 lines'),
    )


# ── discovery / hygiene ─────────────────────────────────────────────────

class TestDiscovery:
    def test_one_row(self):
        found = {cmd.spec.key: cmd for cmd in _discovered()}
        row = found[M.KEY_ROUTE_PIPES]
        assert row.spec.title == 'Route Pipes\u2026'
        assert row.spec.group == 'Features'
        assert row.spec.contexts == frozenset(('part',))
        assert row.origin.endswith('.cmd_85_route_pipes')

    def test_palette_top1_and_pipe_run_kept(self):
        specs = [row.spec for row in _discovered()] + list(COMMAND_REGISTRY)
        main = [s for s in specs if s.key != M.KEY_ROUTE_PIPES]
        for query in ('route pipes', 'route pipe', 'pipe routing',
                      'route lines', 'auto route pipes', 'routing'):
            titles = [r.title for r in filter_commands(query, specs)]
            assert titles and titles[0] == M.TITLE_ROUTE_PIPES, (
                query, titles[:3])
        # 'route pipe' is the new title's own prefix; Pipe Run… is next.
        titles = [r.title for r in filter_commands('route pipe', specs)]
        assert titles[:2] == [M.TITLE_ROUTE_PIPES, PR.TITLE_PIPE_RUN]
        for query in ('pipe run', 'pipe route', 'pipe', 'piping', 'elbow',
                      'r', 'ro', 'pi', 'sweep', 'path', 'tube'):
            before = [r.title for r in filter_commands(query, main)]
            after = [r.title for r in filter_commands(query, specs)]
            if before:
                assert after and after[0] == before[0], (
                    query, before[:3], after[:3])

    def test_disabled_reasons(self, window, qapp):
        row = {c.spec.key: c for c in _discovered()}[M.KEY_ROUTE_PIPES]
        window._editor.setText('')
        _settle(qapp)
        assert row.disabled_reason(window) == M.NO_SOURCE_REASON
        assert row.spec.enabled(window) is False
        writes = _count_writes(window)
        assert open_route_pipes_dialog(window) is None
        assert writes == []
        _load(window, qapp, BOX)
        assert row.disabled_reason(window) == ''
        assert row.spec.enabled(window) is True
        asm = SimpleNamespace(_mate_result=SimpleNamespace(assembly=object()))
        assert M.disabled_reason(asm) == M.ASSEMBLY_REASON
        refused = M.apply_route_pipes_to_window(asm, None)
        assert str(refused) == M.ASSEMBLY_REASON


class TestImportHygiene:
    def test_subprocess_import_leaves_dialog_and_qtwidgets_out(self):
        script = (
            'import sys\n'
            f'import {CMD_MODULE} as cmd\n'
            f'assert {DIALOG!r} not in sys.modules\n'
            "assert 'PyQt6.QtWidgets' not in sys.modules\n"
            'rows = cmd.PRODUCT_COMMANDS\n'
            'assert len(rows) == 1\n'
            f'assert {DIALOG!r} not in sys.modules\n'
            'print("ok")\n'
        )
        proc = subprocess.run(
            [sys.executable, '-c', script], check=False,
            capture_output=True, text=True, cwd=str(REPO))
        assert proc.returncode == 0, proc.stdout + proc.stderr
        assert proc.stdout.strip() == 'ok'

    def test_bind_does_not_import_dialog(self):
        saved = sys.modules.pop(DIALOG, None)
        try:
            assert callable(M.bind_route_pipes(SimpleNamespace()))
            assert DIALOG not in sys.modules
        finally:
            if saved is not None:
                sys.modules[DIALOG] = saved


# ── pure logic ─────────────────────────────────────────────────────────

class TestLogic:
    def test_parse_cells_and_directions(self):
        assert M.parse_point_text('1, 2.5 3') == (1.0, 2.5, 3.0)
        assert M.parse_point_text('1, 2') is None
        assert M.parse_direction('x') == '+X'
        assert M.parse_direction(' -z ') == '-Z'
        assert M.parse_direction('+Q') is None
        rows = (('0,0,0', '+X', '300,0,0', 'up'),)
        assert M.parse_lines(rows, 'mm') == (
            (), M.DIR_INVALID.format(row=1, end='end'))

    def test_validate_is_live_kernel_copy(self):
        spec, error = M.validate((), 2.0, 40, 'LR', '', '', 'mm')
        assert spec is None and error == M.NO_LINES
        spec, error = M.validate(
            (('0, 0, 0', '+X', '300, 0, 0', '-X'),), 2.0, 40, 'LR', '10',
            '', 'mm')
        assert spec is None and 'under half the pipe OD' in error
        _plain(error)

    def test_route_without_part_clears_each_other(self):
        rows = (('0, 0, 0', '+X', '600, 400, 300', '-X'),
                ('0, 300, 0', '+X', '600, 700, 300', '-X'))
        spec, error = M.validate(rows, 2.0, 40, 'LR', '', 'L', 'mm')
        assert not error
        runs, note, why = M.route(spec, None)
        assert not why and len(runs) == 2
        assert [r.name for r in runs] == ['L1', 'L2']
        assert note == M.ROUTED.format(n='2 lines', gap='5', unit='mm')
        assert runs[0].points[0] == (0.0, 0.0, 0.0)
        assert runs[1].points[-1] == (600.0, 700.0, 300.0)

    def test_too_close_copy_is_pinned(self):
        assert M.ROUTE_TOO_CLOSE == (
            "Line {row}: the {end} point is within the pipe's radius "
            "({radius} {unit}) of the part's box. " + M.UNCHANGED)

    def test_port_within_pipe_radius_of_box(self):
        part = SimpleNamespace(
            bbox_si=lambda: ((0.0, 0.0, 0.0), (0.04, 0.04, 0.008)))
        spec, error = M.validate(
            (('-10, 20, 4', '+X', '300, 20, 4', '-X'),),
            2.0, 40, 'LR', '', '', 'mm')
        assert spec is not None and not error
        runs, _note, why = M.route(spec, part)
        od_si, _ = PR._od_radius_si(2.0, 40, 'LR', None, PR.si_per_unit('mm'))
        expect = M.ROUTE_TOO_CLOSE.format(
            row=1, end='start',
            radius=PR.route_text(0.5 * od_si / PR.si_per_unit('mm')),
            unit='mm')
        assert runs == () and why == expect
        _plain(why)

    def test_route_error_copy_is_one_based_and_plain(self):
        from kenforma.routing.weldment import RouteError
        err = RouteError('route_lines: line 1: route_line: no orthogonal '
                         'route clears the obstacles.', code='no_route')
        assert M._route_error_copy(err) == M.ROUTE_NO_ROUTE.format(row=2)
        err = RouteError("route_lines: line 0: a port sits within line 1's "
                         'port stub and pipe; move the ports apart.',
                         code='point')
        assert M._route_error_copy(err) == M.ROUTE_PORTS_CLASH.format(
            row=1, other=2)
        for text in refusal_strings():
            _plain(text)

    def test_falls_back_to_no_gap_only_after_no_route(self, monkeypatch):
        from kenforma.routing import router as R
        from kenforma.routing.weldment import RouteError
        real = R.route_lines
        gaps = []

        def fake(lines, **kw):
            gaps.append(kw['gap_si'])
            if kw['gap_si'] > 0:
                raise RouteError('route_lines: line 0: no route.',
                                 code='no_route')
            return real(lines, **kw)

        monkeypatch.setattr(R, 'route_lines', fake)
        spec, _ = M.validate((('0, 0, 0', '+X', '600, 400, 0', '-X'),),
                             2.0, 40, 'LR', '', '', 'mm')
        runs, note, why = M.route(spec, None)
        assert gaps == [0.005, 0.0] and not why and len(runs) == 1
        assert note == M.ROUTED_TOUCHING.format(n='1 line', gap='5',
                                                unit='mm')

        def clash(lines, **kw):
            gaps.append(kw['gap_si'])
            raise RouteError("route_lines: line 0: a port sits within line "
                             "1's port stub and pipe; move the ports apart.",
                             code='point')

        gaps.clear()
        monkeypatch.setattr(R, 'route_lines', clash)
        runs, note, why = M.route(spec, None)
        assert gaps == [0.005] and runs == ()
        assert why == M.ROUTE_PORTS_CLASH.format(row=1, other=2)


# ── the form ─────────────────────────────────────────────────────────────

class TestSeed:
    def test_preselect_and_seed_from_window_part(self, window, qapp):
        part = _load(window, qapp, BOX)
        dialog = _open(window, qapp)
        try:
            assert dialog._nps.currentIndex() > 0
            assert dialog._nps.currentData() == 2.0
            assert dialog._schedule.currentIndex() > 0
            assert dialog._schedule.currentData() == 40
            seed = PR.auto_route_seed(part, 2.0, 40, 'LR', '', 'mm')
            assert seed is not None
            assert dialog._rows() == ((M.point_text(seed[0]), '+X',
                                       M.point_text(seed[1]), '-X'),)
            assert dialog._points.columnCount() == 4
            assert not dialog._route.isVisible()
            assert not dialog._remove.isEnabled()
            assert dialog._name.placeholderText() == 'PipeRun<n>'
            assert dialog._ok.isEnabled()
            assert dialog._note.text() == M.READY.format(n='1 line')
        finally:
            _teardown(dialog)

    def test_add_line_moves_clear_and_remove_keeps_one(self, window, qapp):
        _load(window, qapp, BOX)
        dialog = _open(window, qapp)
        try:
            first = dialog._rows()[0]
            dialog._add.click()
            _settle(qapp, 4)
            rows = dialog._rows()
            assert len(rows) == 2 and dialog._remove.isEnabled()
            a = M.parse_point_text(first[0])
            b = M.parse_point_text(rows[1][0])
            assert (a[0], a[2]) == (b[0], b[2]) and b[1] > a[1]
            assert dialog._note.text() == M.READY.format(n='2 lines')
            dialog._remove.click()
            _settle(qapp, 4)
            assert dialog._rows() == (first,)
            assert not dialog._remove.isEnabled()
        finally:
            _teardown(dialog)


class TestLive:
    @pytest.mark.parametrize('col,text,expect', [
        (0, 'abc', M.POINT_INVALID.format(row=1, end='start', unit='mm')),
        (1, 'up', M.DIR_INVALID.format(row=1, end='start')),
        (2, '1, 2', M.POINT_INVALID.format(row=1, end='end', unit='mm')),
        (3, '', M.DIR_INVALID.format(row=1, end='end')),
    ])
    def test_cell_refusal_keeps_ok_off(self, window, qapp, col, text, expect):
        _load(window, qapp, BOX)
        dialog = _open(window, qapp)
        try:
            dialog._points.item(0, col).setText(text)
            _settle(qapp, 4)
            assert not dialog._ok.isEnabled()
            assert dialog._note.text() == expect
        finally:
            _teardown(dialog)

    def test_kernel_bend_refusal_plain_and_ok_off(self, window, qapp):
        _load(window, qapp, BOX)
        dialog = _open(window, qapp)
        try:
            dialog._bend.setText('10')
            _settle(qapp, 4)
            assert not dialog._ok.isEnabled()
            assert 'under half the pipe OD' in dialog._note.text()
            _plain(dialog._note.text())
            assert not dialog._elbow.isEnabled()
            dialog._bend.setText('')
            _settle(qapp, 4)
            assert dialog._ok.isEnabled() and dialog._elbow.isEnabled()
        finally:
            _teardown(dialog)


class TestWrite:
    def test_one_write_one_undo_n_runs_clear(self, window, qapp):
        _load(window, qapp, BOX)
        before = window._editor.text()
        writes = _count_writes(window)
        dialog = _open(window, qapp)
        try:
            dialog._add.click()
            _settle(qapp, 4)
            dialog._name.setText('Line')
            _settle(qapp, 4)
            assert dialog._ok.isEnabled(), dialog._note.text()
            dialog._ok.click()
            _settle(qapp, 8)
            assert len(writes) == 1, dialog._note.text()
            assert not dialog.isVisible()
            text = window._editor.text()
            assert text.count('from kenforma.pipe import pipe_size') == 1
            calls = _calls(text)
            assert len(calls) == 2
            assert calls[0].endswith("pipe_size(2, 40), name='Line1')")
            assert calls[1].endswith("pipe_size(2, 40), name='Line2')")
            assert {'Line1', 'Line2'} <= set(_sweeps(window))
            # Frozen numbers, routed around the pad and each other.
            od_half = 0.5 * 2.375 * 0.0254
            segs = []
            for call in calls:
                pts = _points_of(call)
                assert len(pts) >= 2
                segs.append([_seg_box(a, b, od_half)
                             for a, b in zip(pts, pts[1:])])
            for run in segs:
                for box in run:
                    assert not _overlap(box, PAD_BOX_SI), box
            for p in segs[0]:
                for q in segs[1]:
                    assert not _overlap(p, q), (p, q)
            window._undo()
            _settle(qapp, 8)
            assert window._editor.text() == before
        finally:
            _teardown(dialog)

    def test_routed_note_reaches_status_bar(self, window, qapp, monkeypatch):
        _load(window, qapp, BOX)
        shown = []
        monkeypatch.setattr(window._statusbar, 'show_message',
                            lambda msg, **k: shown.append(msg))
        dialog = _open(window, qapp)
        try:
            dialog._ok.click()
            _settle(qapp, 8)
            assert M.ROUTED.format(n='1 line', gap='5', unit='mm') in shown
        finally:
            _teardown(dialog)

    @pytest.mark.parametrize('case', ['inside', 'clash', 'no_route'])
    def test_route_refusal_writes_nothing(self, window, qapp, monkeypatch,
                                          case):
        _load(window, qapp, BOX)
        before = window._editor.text()
        writes = _count_writes(window)
        dialog = _open(window, qapp)
        try:
            if case == 'inside':
                _set_row(dialog, qapp, 0, ('20, 20, 4', '+X',
                                           '300, 20, 4', '-X'))
                od_si, _ = PR._od_radius_si(
                    2.0, 40, 'LR', None, PR.si_per_unit('mm'))
                expect = M.ROUTE_TOO_CLOSE.format(
                    row=1, end='start',
                    radius=PR.route_text(
                        0.5 * od_si / PR.si_per_unit('mm')),
                    unit='mm')
            elif case == 'clash':
                row = dialog._rows()[0]
                _set_row(dialog, qapp, 1, row)
                expect = M.ROUTE_PORTS_CLASH.format(row=1, other=2)
            else:
                from kenforma.routing import router as R
                from kenforma.routing.weldment import RouteError

                def none(lines, **kw):
                    raise RouteError('route_lines: line 0: none.',
                                     code='no_route')
                monkeypatch.setattr(R, 'route_lines', none)
                expect = M.ROUTE_NO_ROUTE.format(row=1)
            assert dialog._ok.isEnabled(), dialog._note.text()
            dialog._ok.click()
            _settle(qapp, 8)
            assert writes == []
            assert window._editor.text() == before
            assert dialog.isVisible()
            note = dialog._error or dialog._note.text()
            assert note.replace('\n', ' ').startswith(expect[:40]), note
            _plain(note)
        finally:
            _teardown(dialog)

    @pytest.mark.parametrize('how', ['click', 'escape'])
    def test_cancel_writes_nothing(self, window, qapp, how):
        _load(window, qapp, BOX)
        before = window._editor.text()
        writes = _count_writes(window)
        dialog = _open(window, qapp)
        try:
            dialog._add.click()
            _settle(qapp, 4)
            if how == 'click':
                dialog._cancel.click()
            else:
                QTest.keyClick(dialog, Qt.Key.Key_Escape)
            _settle(qapp)
            assert window._editor.text() == before
            assert writes == []
        finally:
            _teardown(dialog)


class TestMnemonics:
    def test_unique(self, window, qapp):
        _load(window, qapp, BOX)
        dialog = _open(window, qapp)
        try:
            texts = [lb.text() for lb in dialog.findChildren(QLabel)
                     if lb.buddy() is not None]
            texts += [b.text() for b in dialog.findChildren(QPushButton)
                      if b.isVisibleTo(dialog)]
            assert 'Na&me prefix' in texts and '&Lines (mm)' in texts
            assert 'A&dd line' in texts and '&Remove line' in texts
            keys = []
            for text in texts:
                seq = QKeySequence.mnemonic(text)
                if not seq.isEmpty():
                    keys.append(seq.toString())
            assert len(keys) >= 8, texts
            assert len(keys) == len(set(keys)), texts
        finally:
            _teardown(dialog)


def _assert_line_columns_readable(dialog):
    table = dialog._points
    for form in dialog.findChildren(QFormLayout):
        assert form.labelForField(table) is None
        assert form.labelForField(table.parentWidget()) is None
    cell_fm = QFontMetrics(table.font())
    header = table.horizontalHeader()
    header_fm = QFontMetrics(header.font())
    for col in (0, 2):
        text = table.item(0, col).text()
        assert table.columnWidth(col) >= cell_fm.horizontalAdvance(text), (
            col, text, table.columnWidth(col),
            cell_fm.horizontalAdvance(text))
    for col in range(table.columnCount()):
        text = table.horizontalHeaderItem(col).text()
        assert table.columnWidth(col) >= header_fm.horizontalAdvance(text), (
            col, text, table.columnWidth(col),
            header_fm.horizontalAdvance(text))


def _column_sum(dialog):
    table = dialog._points
    return sum(int(table.columnWidth(c)) for c in range(table.columnCount()))


def _fm_column_widths(dialog):
    table = dialog._points
    header = table.horizontalHeader()
    cell_fm = QFontMetrics(table.font())
    header_fm = QFontMetrics(header.font())
    needed = []
    for col in range(table.columnCount()):
        width = 1
        item = table.horizontalHeaderItem(col)
        if item is not None:
            width = max(width, int(header_fm.horizontalAdvance(item.text())))
        for row in range(table.rowCount()):
            cell = table.item(row, col)
            if cell is not None:
                width = max(width, int(cell_fm.horizontalAdvance(cell.text())))
        needed.append(width)
    return needed


def _screen_has_room_for_table(dialog):
    needed = _fm_column_widths(dialog)
    need = dialog._table_need_width(needed) + int(dialog._dialog_pad())
    available = dialog.screen().availableGeometry()
    frame = dialog.frameGeometry()
    chrome_w = max(0, int(frame.width()) - int(dialog.width()))
    return need + chrome_w <= int(available.width())


def _hscroll_max(dialog):
    bar = dialog._points.horizontalScrollBar()
    return 0 if bar is None else int(bar.maximum())


class TestColumnFit:
    def test_fitting_mark_is_set(self):
        src = inspect.getsource(RoutePipesDialog._fit_column_widths)
        assert 'self._fitting = True' in src, src
        src_h = inspect.getsource(RoutePipesDialog._sync_height_to_table)
        assert 'self._fitting = True' in src_h, src_h

    def test_home_refit_path_has_no_posted_timer(self):
        for name in ('_mark_font_refit', '_clear_font_refit',
                     '_take_first_home'):
            src = inspect.getsource(getattr(RoutePipesDialog, name))
            assert 'singleShot' not in src, (name, src)
            assert 'QTimer(' not in src, (name, src)

    def test_viewport_room_subtracts_vheader_once(self):
        src = inspect.getsource(RoutePipesDialog._viewport_room)
        assert 'from_dialog' in src
        assert '- vhw - frame' in src
        assert 'min(int(vp), int(from_dialog))' in src
        assert 'vp - vhw' not in src.replace(' ', '')

    @pytest.mark.parametrize('font_spec', ['13px', '14pt', '26px'])
    def test_seed_and_headers_fit(self, window, qapp, font_spec):
        _load(window, qapp, BOX)
        _chrome(qapp, font_spec)
        dialog = _open(window, qapp)
        try:
            _settle(qapp, 8)
            _assert_line_columns_readable(dialog)
            if _screen_has_room_for_table(dialog):
                vp = int(dialog._points.viewport().width())
                assert _column_sum(dialog) == vp, (
                    font_spec, _column_sum(dialog), vp, dialog.width())
                assert _hscroll_max(dialog) == 0, (
                    font_spec, _hscroll_max(dialog), dialog.width())
        finally:
            _teardown(dialog)
            _chrome(qapp, '13px')

    def test_typed_cell_refits_column(self, window, qapp):
        _load(window, qapp, BOX)
        _chrome(qapp, '13px')
        dialog = _open(window, qapp)
        try:
            _settle(qapp, 8)
            long_text = '99999.9999, 99999.9999, 99999.9999'
            dialog._points.item(0, 0).setText(long_text)
            _settle(qapp, 4)
            fm = QFontMetrics(dialog._points.font())
            assert dialog._points.columnWidth(0) >= fm.horizontalAdvance(
                long_text), (
                dialog._points.columnWidth(0),
                fm.horizontalAdvance(long_text))
        finally:
            _teardown(dialog)

    def test_narrow_533_scrolls_only_at_26px(self, window, qapp, monkeypatch):
        monkeypatch.setattr(
            QScreen, 'availableGeometry',
            lambda self: QRect(0, 0, 533, 533))
        _load(window, qapp, BOX)
        _chrome(qapp, '13px')
        dialog = _open(window, qapp)
        try:
            _settle(qapp, 8)
            available = dialog.screen().availableGeometry()
            assert (available.width(), available.height()) == (533, 533)
            _assert_line_columns_readable(dialog)
            _assert_frame_and_buttons_on_screen(dialog)
            assert _hscroll_max(dialog) == 0, (
                _hscroll_max(dialog), dialog.width())
        finally:
            _teardown(dialog)
            _chrome(qapp, '13px')

        _chrome(qapp, '26px')
        dialog = _open(window, qapp)
        try:
            _settle(qapp, 8)
            available = dialog.screen().availableGeometry()
            assert (available.width(), available.height()) == (533, 533)
            _assert_line_columns_readable(dialog)
            _assert_frame_and_buttons_on_screen(dialog)
            assert available.contains(dialog.frameGeometry()), (
                dialog.frameGeometry().getRect(), available.getRect())
            assert _hscroll_max(dialog) > 0, (
                _column_sum(dialog),
                dialog._points.viewport().width(), dialog.width())
        finally:
            _teardown(dialog)
            _chrome(qapp, '13px')


# ── typography / on-screen ───────────────────────────────────────────────

def _live_equals_fresh(window, qapp):
    _load(window, qapp, BOX)

    def fresh(font_spec):
        _chrome(qapp, font_spec)
        dialog = _open(window, qapp)
        try:
            _settle(qapp, 8)
            cols = tuple(int(dialog._points.columnWidth(c))
                         for c in range(dialog._points.columnCount()))
            return dialog.size(), cols
        finally:
            _teardown(dialog)

    fresh_13, cols_13 = fresh('13px')
    fresh_26, cols_26 = fresh('26px')
    _chrome(qapp, '13px')
    dialog = _open(window, qapp)
    try:
        _settle(qapp, 8)
        _chrome(qapp, '26px')
        _settle(qapp, 8)
        assert dialog.width() == fresh_26.width(), (
            dialog.size(), fresh_26)
        live_26 = tuple(int(dialog._points.columnWidth(c))
                        for c in range(dialog._points.columnCount()))
        assert all(abs(a - b) <= 2 for a, b in zip(live_26, cols_26)), (
            live_26, cols_26)
        _chrome(qapp, '13px')
        _settle(qapp, 8)
        assert dialog.size() == fresh_13, (dialog.size(), fresh_13)
        live_13 = tuple(int(dialog._points.columnWidth(c))
                        for c in range(dialog._points.columnCount()))
        assert all(abs(a - b) <= 2 for a, b in zip(live_13, cols_13)), (
            live_13, cols_13)
        assert live_13 != cols_26, (live_13, cols_26)
    finally:
        _teardown(dialog)
        _chrome(qapp, '13px')


class TestTypography:
    def test_live_13_26_13_this_cell(self, window, qapp):
        _live_equals_fresh(window, qapp)

    def test_live_13_26_13_dejavu(self, window, qapp, request):
        if not _alias_dejavu():
            _relaunch(request.node.nodeid, dpi=_process_dpi(), dejavu=True)
            return
        from PyQt6.QtGui import QFontInfo
        assert QFontInfo(QFont('sans-serif')).family() == 'DejaVu Sans'
        _live_equals_fresh(window, qapp)


def _on_533(window, qapp, monkeypatch, *, live_grow=False):
    monkeypatch.setattr(
        QScreen, 'availableGeometry', lambda self: QRect(0, 0, 533, 533))
    _load(window, qapp, BOX)
    _chrome(qapp, '26px')
    dialog = _open(window, qapp)
    try:
        _settle(qapp, 8)
        available = dialog.screen().availableGeometry()
        assert (available.width(), available.height()) == (533, 533)

        def check():
            _park_bottom(dialog, qapp)
            _assert_note_reaches_hfw(dialog)
            _assert_buttons_clear_of_body(dialog)
            _assert_frame_and_buttons_on_screen(dialog)

        check()
        if live_grow:
            dialog._bend.setText('10')
            _settle(qapp, 8)
            assert 'under half the pipe OD' in dialog._note.text()
            check()
            assert not dialog._ok.isEnabled()
            dialog._bend.setText('')
            _settle(qapp, 4)
            for _ in range(3):
                dialog._add.click()
                _settle(qapp, 4)
            _park_bottom(dialog, qapp)
            _assert_buttons_clear_of_body(dialog)
            _assert_frame_and_buttons_on_screen(dialog)
        else:
            for text in refusal_strings():
                dialog.set_status(text)
                _settle(qapp, 4)
                _plain(dialog._error or dialog._note.text())
                check()
            for text in refusal_strings():
                _park_bottom_right(dialog, qapp)
                dialog.set_status(text)
                _settle(qapp, 8)
                _assert_frame_and_buttons_on_screen(dialog)
                _assert_buttons_clear_of_body(dialog)
    finally:
        _teardown(dialog)
        _chrome(qapp, '13px')


class TestOnScreen:
    def test_notes_stay_inside_available_box(
            self, window, qapp, monkeypatch, request):
        if _process_dpi() != 144 or _dejavu():
            _relaunch(request.node.nodeid, dpi=144)
            return
        _on_533(window, qapp, monkeypatch, live_grow=False)

    def test_notes_stay_inside_available_dejavu(
            self, window, qapp, monkeypatch, request):
        if _process_dpi() != 144 or not _dejavu():
            _relaunch(request.node.nodeid, dpi=144, dejavu=True)
            return
        _on_533(window, qapp, monkeypatch, live_grow=False)


class TestLiveGrow:
    def test_live_grow_box_dpi144(self, window, qapp, monkeypatch, request):
        if _process_dpi() != 144 or _dejavu():
            _relaunch(request.node.nodeid, dpi=144)
            return
        _on_533(window, qapp, monkeypatch, live_grow=True)

    def test_live_grow_dejavu_dpi144(self, window, qapp, monkeypatch, request):
        if _process_dpi() != 144 or not _dejavu():
            _relaunch(request.node.nodeid, dpi=144, dejavu=True)
            return
        _on_533(window, qapp, monkeypatch, live_grow=True)


class TestFontRefitGuard:
    def test_26px_guard_clears_so_drag_and_screen_refit_record(
            self, window, qapp):
        _load(window, qapp, BOX)
        _chrome(qapp, '13px')
        dialog = _open(window, qapp)
        try:
            _settle(qapp, 8)
            _chrome(qapp, '26px')
            _settle(qapp, 8)
            assert not dialog._font_refitting
            dialog._user_width = None
            dialog.windowHandle().resize(
                dialog.width() + 60, dialog.height())
            _settle(qapp, 8)
            assert dialog._user_width is not None
            dialog._screen_key = None
            dialog._refit_for_screen()
            assert dialog._screen_key is not None
        finally:
            _teardown(dialog)
            _chrome(qapp, '13px')
