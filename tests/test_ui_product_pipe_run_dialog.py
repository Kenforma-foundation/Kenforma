"""
tests/test_ui_product_pipe_run_dialog.py
========================================
Ctrl+K Pipe Run… form (l39_615) on a real KenformaMainWindow (no GL).

Pins: one discovered row whose palette queries leave main's top-1
unchanged; Qt-free import and bind; NPS 2 Sch 40 preselected (not the
first row) with points seeded from the window's part; every size and
schedule listed; live refusals are the kernel's plain copy with OK
off; the bend radius greys the elbow; OK is one write and one undo
and rebuilds a sweep; Cancel / Esc write nothing; unique mnemonics;
13 -> 26 -> 13 px live == fresh on box and DejaVu fonts; DPI 144 /
533x533 note-clip and live-grow cells. DPI 144 and DejaVu-only cells
relaunch this file's own node (``L39_615_CHILD``). No display marker.
"""

from __future__ import annotations

import os
import re
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

from kenforma.ui.primary_chrome import COMMAND_REGISTRY, filter_commands  # noqa: E402
from kenforma.ui.product_command_loader import (  # noqa: E402
    _clear_product_command_cache,
    discover_product_commands,
)

from ._qt import require_editor_qt  # noqa: E402

require_editor_qt()

from PyQt6.QtCore import QEvent, QRect, Qt  # noqa: E402
from PyQt6.QtGui import QFont, QKeySequence, QPalette, QScreen  # noqa: E402
from PyQt6.QtTest import QTest  # noqa: E402
from PyQt6.QtWidgets import (  # noqa: E402
    QApplication, QDialog, QDialogButtonBox, QLabel, QPushButton,
)

from kenforma.ui.mainwindow import KenformaMainWindow  # noqa: E402
from ._ui_window import closing, without_gl  # noqa: E402

import kenforma.ui.product_pipe_run as M  # noqa: E402
from kenforma.ui.product_pipe_run_dialog import (  # noqa: E402
    ELBOW_OVERRIDDEN,
    open_pipe_run_dialog,
)

REPO = Path(__file__).resolve().parents[1]
DIALOG = 'kenforma.ui.product_pipe_run_dialog'
CMD_MODULE = 'kenforma.ui.product_commands.cmd_75_pipe_run'
CHILD = 'L39_615_CHILD'

SOURCE = """\
from kenforma.units import mm
from kenforma.part import Part

part = Part(name='plant')
part.polyline_path([(0 * mm, 0 * mm, 0 * mm), (120 * mm, 0 * mm, 0 * mm)],
                   name='Guide')
"""

DEJAVU_CONF = """\
<?xml version="1.0"?>
<!DOCTYPE fontconfig SYSTEM "urn:fontconfig:fonts.dtd">
<fontconfig>
  <dir>/usr/share/fonts/truetype/dejavu</dir>
  <cachedir>/tmp/fc-dejavu-only-l39-615-alias</cachedir>
  <alias>
    <family>sans-serif</family>
    <prefer><family>DejaVu Sans</family></prefer>
  </alias>
  <alias>
    <family>serif</family>
    <prefer><family>DejaVu Serif</family></prefer>
  </alias>
  <alias>
    <family>monospace</family>
    <prefer><family>DejaVu Sans Mono</family></prefer>
  </alias>
</fontconfig>
"""


def _plain(text: str) -> None:
    for bad in ('Part.', 'pipe_run', 'RouteError', 'elbow_radius:',
                'fillet_route:', 'Execution error:', 'Traceback'):
        assert bad not in (text or ''), text


def _settle(qapp, n: int = 5):
    for _ in range(n):
        qapp.processEvents()


def _chrome(qapp, font_spec):
    from kenforma.ui.app import application_stylesheet
    from kenforma.ui.theme import PALETTE_A, set_current_theme
    set_current_theme(PALETTE_A, settings=None)
    sheet = application_stylesheet(PALETTE_A)
    assert 'font-size: 13px;' in sheet
    font = QFont(qapp.font().family())
    if font_spec.endswith('px'):
        font.setPixelSize(int(font_spec[:-2]))
    else:
        font.setPointSize(int(font_spec[:-2]))
    qapp.setFont(font)
    qapp.setStyleSheet(sheet.replace('font-size: 13px;',
                                     f'font-size: {font_spec};'))
    _settle(qapp)


def _process_dpi():
    return int(os.environ.get('QT_FONT_DPI') or '96')


def _dejavu() -> bool:
    return bool(os.environ.get('FONTCONFIG_FILE'))


def _alias_dejavu() -> bool:
    path = os.environ.get('FONTCONFIG_FILE') or ''
    return path.endswith('l39-615-dejavu.conf')


def _relaunch(nodeid, *, dpi=None, dejavu=False, timeout: int = 300):
    env = os.environ.copy()
    if dpi is None:
        env.pop('QT_FONT_DPI', None)
    else:
        env['QT_FONT_DPI'] = str(dpi)
    env['QT_QPA_PLATFORM'] = os.environ.get('QT_QPA_PLATFORM') or 'offscreen'
    env['PYTHONDONTWRITEBYTECODE'] = '1'
    env[CHILD] = '1'
    if dejavu:
        conf = Path('/tmp/l39-615-dejavu.conf')
        conf.write_text(DEJAVU_CONF, encoding='utf-8')
        Path('/tmp/fc-dejavu-only-l39-615-alias').mkdir(parents=True, exist_ok=True)
        env['FONTCONFIG_FILE'] = str(conf)
    else:
        env.pop('FONTCONFIG_FILE', None)
    proc = subprocess.run(
        [sys.executable, '-m', 'pytest', '-q', '--tb=short',
         '-p', 'no:cacheprovider', '-p', 'no:randomly', '-p', 'no:xdist',
         '-p', 'no:pytestqt', '-o', 'addopts=', nodeid],
        cwd=str(REPO), env=env, capture_output=True, text=True,
        timeout=timeout)
    out = (proc.stdout + proc.stderr)[-4000:]
    assert proc.returncode == 0, out
    assert re.search(r'^1 passed in [0-9.]+s', proc.stdout, re.M), out


def _teardown(dialog) -> None:
    if dialog is None:
        return
    try:
        dialog.close()
        dialog.deleteLater()
    except RuntimeError:
        pass
    QApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete.value)
    app = QApplication.instance()
    if app is not None:
        app.processEvents()


def _count_writes(window):
    writes = []
    real = window._replace_feature_source

    def wrapped(*a, **k):
        writes.append(a)
        return real(*a, **k)

    window._replace_feature_source = wrapped
    return writes


def _discovered():
    _clear_product_command_cache()
    return discover_product_commands(force=True)


def _mapped_rect(widget, host):
    top = widget.mapTo(host, widget.rect().topLeft())
    return QRect(top, widget.size())


def _assert_buttons_clear_of_body(dialog):
    box = dialog.findChild(QDialogButtonBox)
    box_r = _mapped_rect(box, dialog)
    scroll = dialog._note_scroll
    assert scroll is not None
    note_r = _mapped_rect(scroll, dialog)
    if int(scroll.height()) > 1:
        assert box_r.intersected(note_r).isEmpty(), (
            box_r.getRect(), note_r.getRect())
    body = getattr(dialog, '_body_scroll', None)
    if body is not None:
        # Scrolled form: the viewport is the body; fields scroll in it.
        body_r = _mapped_rect(body, dialog)
        assert box_r.intersected(body_r).isEmpty(), (
            box_r.getRect(), body_r.getRect())
        first_r = _mapped_rect(dialog._name, dialog)
        assert body_r.intersects(first_r), (
            body_r.getRect(), first_r.getRect())
        return
    for field in (dialog._points, dialog._bend, dialog._nps,
                  dialog._add, dialog._remove):
        f = _mapped_rect(field, dialog)
        assert box_r.intersected(f).isEmpty(), (box_r.getRect(), f.getRect())


def _assert_frame_and_buttons_on_screen(dialog):
    available = dialog.screen().availableGeometry()
    assert available.contains(dialog.frameGeometry()), (
        dialog.frameGeometry().getRect(), available.getRect())
    for widget in (dialog._ok, dialog._cancel):
        corner = widget.mapToGlobal(widget.rect().topLeft())
        assert available.contains(QRect(corner, widget.size())), (
            widget.objectName(), corner, widget.size(), available.getRect(),
            dialog.frameGeometry().getRect())
        assert widget.isVisible()
    body = getattr(dialog, '_body_scroll', None)
    if body is not None:
        assert int(body.minimumHeight()) <= int(body.maximumHeight()), (
            body.minimumHeight(), body.maximumHeight())


def _park_bottom_right(dialog, qapp):
    available = dialog.screen().availableGeometry()
    frame = dialog.frameGeometry()
    x = available.x() + available.width() - frame.width()
    y = available.y() + available.height() - frame.height()
    dialog.move(max(available.x(), x), max(available.y(), y))
    _settle(qapp, 4)


def _assert_duplicate_warning(dialog, host):
    text = dialog._note.text()
    assert "Another feature is already named 'Guide'" in text, text
    assert 'OK will still add this run' in text, text
    assert 'OD ' in text and 'bend radius' in text, text
    n_feat = len(list(getattr(host, '_features', None) or ()))
    positions = [int(n) for n in re.findall(r'position (\d+)', text)]
    assert positions and max(positions) <= n_feat, (positions, n_feat, text)
    assert not re.search(r'\b[a-z]+(?:_[a-z]+)+\b', text), text
    sheet = dialog._note.styleSheet()
    from kenforma.ui.product_clear_dialog_base import theme_colors
    from kenforma.ui.product_name_warning import warning_ink
    # The label keeps the neutral note sheet; only the warning line is
    # painted (amber, 600), and the line after it keeps the neutral ink.
    assert theme_colors()['subtext'].lower() in sheet.lower(), sheet
    assert 'font-weight: 400' in sheet, sheet
    line = dialog.warning_line()
    assert line.startswith('Another feature is already named'), line
    ink = warning_ink(dialog)
    head, sep, rest = text.partition('</span><br>')
    assert sep and head.startswith(
        f'<span style="color:{ink}; font-weight:600;">'), text
    assert 'OK will still add' in head and '<span' not in rest, text
    assert line in dialog._note.toolTip(), dialog._note.toolTip()
    assert dialog._ok.isEnabled()


def _assert_two_points_rows_visible(dialog):
    table = dialog._points
    floor = dialog._points_two_row_floor()
    assert int(table.height()) >= floor, (table.height(), floor)
    assert int(table.minimumHeight()) >= floor, (table.minimumHeight(), floor)
    header = int(table.horizontalHeader().height()
                 or table.horizontalHeader().sizeHint().height())
    row_h = int(table.rowHeight(0) or 1)
    data_h = max(0, int(table.height()) - header)
    assert data_h >= 2 * row_h - 2, (data_h, row_h, table.height(), header)


def _assert_note_reaches_hfw(dialog):
    note = dialog._note
    assert note.text(), 'expected a note'
    hfw = int(note.heightForWidth(max(int(note.width()), 1)) or 0)
    inner = dialog._note_scroll.widget()
    content_h = max(int(inner.height()), int(inner.minimumHeight()))
    assert int(note.height()) >= hfw or content_h >= hfw, (
        note.height(), content_h, hfw, note.text())
    assert int(note.maximumHeight()) >= hfw
    available = dialog.screen().availableGeometry()
    scroll = dialog._note_scroll
    top = scroll.mapToGlobal(scroll.rect().topLeft())
    assert available.contains(QRect(top, scroll.size()))


def _park_bottom(dialog, qapp):
    available = dialog.screen().availableGeometry()
    frame = dialog.frameGeometry()
    dy = (available.y() + available.height()) - (frame.y() + frame.height())
    if dy:
        dialog.move(dialog.x(), dialog.y() + dy)
    _settle(qapp, 4)


@pytest.fixture(scope='module')
def qapp():
    yield QApplication.instance() or QApplication([])


@pytest.fixture
def window(qapp, tmp_path, monkeypatch):
    settings_file = tmp_path / 'l39-pipe-run.ini'

    def _settings(self):
        from PyQt6.QtCore import QSettings
        return QSettings(str(settings_file), QSettings.Format.IniFormat)

    monkeypatch.setattr(KenformaMainWindow, '_settings', _settings)
    monkeypatch.setattr(QDialog, 'exec', lambda self: (self.show(), 0)[1])
    saved = (qapp.styleSheet(), QPalette(qapp.palette()), QFont(qapp.font()))
    try:
        from kenforma.ui.theme import current_theme
        theme = current_theme()
    except Exception:
        theme = None
    with without_gl():
        built = KenformaMainWindow()
    built.resize(1400, 900)
    built.show()
    built._auto_run_cb.setChecked(False)
    qapp.processEvents()
    yield built
    closing(built, destroy=True)
    if theme is not None:
        from kenforma.ui.theme import set_current_theme
        set_current_theme(theme, settings=None)
    qapp.setStyleSheet(saved[0])
    qapp.setPalette(saved[1])
    qapp.setFont(saved[2])
    qapp.processEvents()


def _load(window, qapp, source=SOURCE):
    window._editor.setText(source)
    window._run_now_after_edit()
    _settle(qapp, 6)
    assert window._last_part is not None
    return window._last_part


def _open(window, qapp):
    dialog = open_pipe_run_dialog(window)
    assert dialog is not None
    _settle(qapp, 6)
    return dialog


def _set_cell(dialog, qapp, row, col, text):
    dialog._points.item(row, col).setText(text)
    _settle(qapp, 4)


def _sweeps(window):
    part = window._last_part
    return [f.name for f in part.features if f.kind == 'sweep']


def refusal_strings():
    """Every refusal the form can show: its own two plus the kernel's."""
    out = [M.POINT_INVALID.format(row=12, axis='Z', unit='mm'),
           M.BEND_INVALID.format(unit='mm')]
    l3 = (('0', '0', '0'), ('300', '0', '0'), ('300', '200', '0'))
    for rows, nps, sched, elbow, bend in (
            ((('0', '0', '0'), ('50', '0', '0'), ('50', '50', '0')),
             2.0, 40, 'LR', ''),
            ((('0', '0', '0'), ('300', '0', '0')), 0.125, 40, 'LR', ''),
            ((('0', '0', '0'), ('300', '0', '0')), 0.75, 40, 'SR', ''),
            (l3, 2.0, 40, 'LR', '10'),
            ((('0', '0', '0'), ('0', '0', '0')), 2.0, 40, 'LR', ''),
            ((('0', '0', '0'), ('300', '0', '0'), ('100', '0', '0')),
             2.0, 40, 'LR', '')):
        spec, error, field = M.validate(rows, nps, sched, elbow, bend, '',
                                        'mm')
        assert spec is None and field == 'run' and error
        out.append(error)
    # l39_632 Auto-route refusals share the same note pins.
    out += [M.AUTO_ROUTE_NO_PART, M.AUTO_ROUTE_NO_SOLID,
            M.AUTO_ROUTE_AXIS.format(leg='first', a=1, b=2, port='start'),
            M.AUTO_ROUTE_AXIS.format(leg='last', a=11, b=12, port='end'),
            M.AUTO_ROUTE_NO_ROUTE.format(last=12),
            M.AUTO_ROUTE_UNBUILDABLE.format(why=out[2]),
            M.AUTO_ROUTE_INSIDE.format(k=1),
            M.AUTO_ROUTE_TOO_CLOSE.format(k=12),
            M.AUTO_ROUTE_FILLED.format(n=12),
            (M.AUTO_ROUTE_FILLED.format(n=12)
             + ' ' + M.AUTO_ROUTE_REPLACED.format(m=10)),
            M.AUTO_ROUTE_REPLACED_ONE,
            M.AUTO_ROUTE_REFILLED.format(n=12),
            M.AUTO_ROUTE_REFILLED_SCHEDULE.format(n=12),
            M.AUTO_ROUTE_REFILLED_ELBOW.format(n=12),
            M.AUTO_ROUTE_UNCHANGED_SCHEDULE,
            (M.auto_route_no_gap(0.0) + '\n'
             + M.AUTO_ROUTE_FILLED.format(n=12)),
            (M.auto_route_no_gap(0.0029) + '\n'
             + M.AUTO_ROUTE_FILLED.format(n=12)),
            (M.auto_route_no_gap(-0.002) + '\n'
             + M.AUTO_ROUTE_FILLED.format(n=12)),
            (M.ELBOW_SIZE_COPY.format(nps='3/8', kind='short', lo='1')
             + ' ' + M.AUTO_ROUTE_KEPT)]
    return tuple(out)


def warning_notes():
    """Warning-led notes (OK stays on): first line in warning ink."""
    summary = 'NPS 1/2 Sch 40: OD 21.34 mm, bend radius 1000 mm.'
    filled = (M.AUTO_ROUTE_FILLED.format(n=12)
              + ' ' + M.AUTO_ROUTE_REPLACED.format(m=10))
    port = M.THROUGH_SOLID_PORT.format(n=1, r=30.16, d=0.17)
    both = M.THROUGH_SOLID_PORTS.format(a=1, b=6, r=30.16, da=0.17, db=0.17)
    return (M.auto_route_no_gap(0.0029) + '\n' + filled,
            M.auto_route_no_gap(-0.002) + '\n'
            + M.AUTO_ROUTE_REFILLED.format(n=12),
            M.THROUGH_SOLID.format(a=11, b=12) + '\n' + summary,
            port + '\n' + summary,
            both + '\n' + filled,
            M.THROUGH_SOLID.format(a=1, b=2) + '\n'
            + 'A feature named Pad is already in the tree.'
            + '\n' + summary)


# ── discovery / hygiene ─────────────────────────────────────────────────

class TestDiscovery:
    def test_one_row(self):
        found = {cmd.spec.key: cmd for cmd in _discovered()}
        row = found[M.KEY_PIPE_RUN]
        assert row.spec.title == M.TITLE_PIPE_RUN
        assert row.spec.group == 'Features'
        assert row.spec.contexts == frozenset(('part',))
        assert row.origin.endswith('.cmd_75_pipe_run')

    def test_palette_top1_and_main_parity(self):
        rows = _discovered()
        specs = [row.spec for row in rows] + list(COMMAND_REGISTRY)
        main = [s for s in specs if s.key != M.KEY_PIPE_RUN]
        # 'route pipe' is Route Pipes…'s own title prefix (l39_655).
        for query in ('pipe run', 'pipe route'):
            titles = [r.title for r in filter_commands(query, specs)]
            assert titles and titles[0] == M.TITLE_PIPE_RUN, (query, titles[:3])
        for query in ('pipe', 'flange', 'pipe flange', 'run', 'route',
                      'sweep', 'path', 'elbow', 'bend', 'weld', 'tube',
                      'pip', 'pi', 'r', 'ru'):
            before = [r.title for r in filter_commands(query, main)]
            after = [r.title for r in filter_commands(query, specs)]
            if before:
                assert after and after[0] == before[0], (
                    query, before[:3], after[:3])

    def test_disabled_reasons(self, window, qapp):
        found = {cmd.spec.key: cmd for cmd in _discovered()}
        row = found[M.KEY_PIPE_RUN]
        window._editor.setText('')
        _settle(qapp)
        assert row.disabled_reason(window) == M.NO_SOURCE_REASON
        assert row.spec.enabled(window) is False
        writes = _count_writes(window)
        assert open_pipe_run_dialog(window) is None
        assert writes == []
        _load(window, qapp)
        assert row.disabled_reason(window) == ''
        assert row.spec.enabled(window) is True
        asm = SimpleNamespace(_mate_result=SimpleNamespace(assembly=object()))
        assert M.disabled_reason(asm) == M.ASSEMBLY_REASON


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
            assert callable(M.bind_pipe_run(SimpleNamespace()))
            assert DIALOG not in sys.modules
        finally:
            if saved is not None:
                sys.modules[DIALOG] = saved


# ── seed / combos / live ─────────────────────────────────────────────────

class TestSeed:
    def test_preselect_and_seed_from_window_part(self, window, qapp):
        from kenforma.ui.sweep_dialog import polyline_seed
        part = _load(window, qapp)
        dialog = _open(window, qapp)
        try:
            assert dialog._nps.currentIndex() > 0
            assert dialog._nps.currentData() == 2.0
            assert dialog._nps.currentText() == 'NPS 2'
            assert dialog._schedule.currentIndex() > 0
            assert dialog._schedule.currentData() == 40
            assert dialog._elbow.currentData() == 'LR'
            seed = polyline_seed(part, 'mm')
            assert dialog._rows() == tuple(
                tuple(f'{v:g}' for v in p) for p in seed)
            assert dialog._name.placeholderText() == 'PipeRun1'
            assert dialog._ok.isEnabled()
            assert dialog._note.text().startswith('NPS 2 Sch 40: OD ')
            assert not dialog._remove.isEnabled()
        finally:
            _teardown(dialog)


class TestCombos:
    def test_every_size_and_schedule(self, window, qapp):
        _load(window, qapp)
        dialog = _open(window, qapp)
        try:
            sizes = [dialog._nps.itemData(i)
                     for i in range(dialog._nps.count())]
            assert tuple(sizes) == M.nps_values()
            seen = set()
            for i in range(dialog._nps.count()):
                dialog._nps.setCurrentIndex(i)
                _settle(qapp, 2)
                listed = tuple(dialog._schedule.itemData(j)
                               for j in range(dialog._schedule.count()))
                assert listed == M.schedules_for(sizes[i])
                seen |= {(sizes[i], s) for s in listed}
            from kenforma.pipe import _TABLE
            assert seen == {(float(n), s) for n, s in _TABLE}
        finally:
            _teardown(dialog)

    def test_schedule_kept_or_falls_back_to_40(self, window, qapp):
        _load(window, qapp)
        dialog = _open(window, qapp)
        try:
            dialog._schedule.setCurrentIndex(
                dialog._schedule.findText('XXS'))
            dialog._nps.setCurrentIndex(dialog._nps.findData(4.0))
            _settle(qapp, 2)
            assert dialog._schedule.currentData() == 'XXS'
            dialog._nps.setCurrentIndex(dialog._nps.findData(14.0))
            _settle(qapp, 2)
            assert 'XXS' not in M.schedules_for(14.0)
            assert dialog._schedule.currentData() == 40
        finally:
            _teardown(dialog)


class TestLive:
    def test_cell_refusal_keeps_ok_off(self, window, qapp):
        _load(window, qapp)
        dialog = _open(window, qapp)
        try:
            _set_cell(dialog, qapp, 1, 2, 'abc')
            assert not dialog._ok.isEnabled()
            assert dialog._note.text() == M.POINT_INVALID.format(
                row=2, axis='Z', unit='mm')
        finally:
            _teardown(dialog)

    def test_kernel_refusal_is_plain_and_ok_off(self, window, qapp):
        _load(window, qapp)
        dialog = _open(window, qapp)
        try:
            dialog._add.click()
            _settle(qapp, 4)
            assert dialog._remove.isEnabled()
            _set_cell(dialog, qapp, 1, 0, '50')
            _set_cell(dialog, qapp, 1, 2, '0')
            _set_cell(dialog, qapp, 2, 0, '50')
            _set_cell(dialog, qapp, 2, 1, '50')
            _set_cell(dialog, qapp, 2, 2, '0')
            assert not dialog._ok.isEnabled()
            text = dialog._note.text()
            assert text.startswith('Leg 1 is 50.000 mm'), text
            _plain(text)
            dialog._nps.setCurrentIndex(dialog._nps.findData(0.5))
            _settle(qapp, 4)
            assert dialog._ok.isEnabled(), dialog._note.text()
        finally:
            _teardown(dialog)

    def test_bend_radius_greys_the_elbow(self, window, qapp):
        _load(window, qapp)
        dialog = _open(window, qapp)
        try:
            assert dialog._elbow.isEnabled()
            dialog._bend.setText('10')
            _settle(qapp, 4)
            assert not dialog._elbow.isEnabled()
            assert dialog._elbow.toolTip() == ELBOW_OVERRIDDEN
            assert not dialog._ok.isEnabled()
            assert 'under half the pipe OD' in dialog._note.text()
            _plain(dialog._note.text())
            dialog._bend.setText('')
            _settle(qapp, 4)
            assert dialog._elbow.isEnabled() and dialog._ok.isEnabled()
        finally:
            _teardown(dialog)

    def test_taken_name_refused(self, window, qapp):
        # Flipped: 'Guide' is a polyline_path, not a pipe run. The form
        # warns from the host part and keeps Insert; the summary stays.
        part = _load(window, qapp)
        dialog = _open(window, qapp)
        try:
            dialog._name.setText('Guide')
            _settle(qapp, 4)
            _assert_duplicate_warning(dialog, part)
            _plain(dialog._note.text())
            dialog._name.setText('Supply')
            _settle(qapp, 4)
            assert dialog._ok.isEnabled()
            assert dialog._note.text().startswith('NPS 2 Sch 40:')
            assert 'font-weight: 400' in dialog._note.styleSheet()
        finally:
            _teardown(dialog)

    def test_duplicate_run_name_refused(self, window, qapp):
        source = SOURCE + (
            'from kenforma.pipe import pipe_size\n'
            'part.pipe_run([(0 * mm, 0 * mm, 0 * mm), '
            '(300 * mm, 0 * mm, 0 * mm), '
            '(300 * mm, 200 * mm, 0 * mm)], pipe_size(2, 40), name=\'Run\')\n')
        part = _load(window, qapp, source)
        dialog = _open(window, qapp)
        try:
            while dialog._points.rowCount() < 3:
                dialog._add.click()
                _settle(qapp, 2)
            for row, vals in enumerate(
                    (('0', '0', '0'), ('300', '0', '0'), ('300', '200', '0'))):
                for col, text in enumerate(vals):
                    dialog._points.item(row, col).setText(text)
            dialog._name.setText('Run')
            _settle(qapp, 4)
            assert not dialog._ok.isEnabled(), dialog._note.text()
            rows = tuple(
                tuple(dialog._points.item(r, c).text() for c in range(3))
                for r in range(dialog._points.rowCount()))
            spec, error, field = M.validate(
                rows, 2.0, 40, 'LR', '', 'Run', 'mm', part=part)
            assert spec is None and field == 'run'
            assert dialog._note.text() == error
            import copy
            import warnings
            from kenforma.pipe import pipe_size
            from kenforma.units import mm
            scratch = copy.deepcopy(part)
            try:
                with warnings.catch_warnings():
                    warnings.simplefilter('ignore')
                    scratch.pipe_run(
                        [(0 * mm, 0 * mm, 0 * mm),
                         (300 * mm, 0 * mm, 0 * mm),
                         (300 * mm, 200 * mm, 0 * mm)],
                        pipe_size(2, 40), name='Run')
            except Exception as exc:  # noqa: BLE001
                assert error == M.plain_copy(exc)
            else:
                raise AssertionError('direct pipe_run accepted duplicate Run')
        finally:
            _teardown(dialog)


# ── write / cancel ─────────────────────────────────────────────────────

class TestWrite:
    def test_one_write_one_undo_and_a_sweep(self, window, qapp):
        _load(window, qapp)
        before = window._editor.text()
        writes = _count_writes(window)
        dialog = _open(window, qapp)
        try:
            dialog._add.click()
            _settle(qapp, 4)
            for col, text in enumerate(('0', '0', '0')):
                _set_cell(dialog, qapp, 0, col, text)
            for col, text in enumerate(('300', '0', '0')):
                _set_cell(dialog, qapp, 1, col, text)
            for col, text in enumerate(('300', '300', '0')):
                _set_cell(dialog, qapp, 2, col, text)
            dialog._name.setText('Supply')
            _settle(qapp, 4)
            assert dialog._ok.isEnabled(), dialog._note.text()
            dialog._ok.click()
            _settle(qapp, 8)
            assert len(writes) == 1, (dialog._note.text(), dialog.isVisible(), dialog._ok.isEnabled())
            text = window._editor.text()
            assert text.count('from kenforma.pipe import pipe_size') == 1
            assert re.search(
                r"part\.pipe_run\(\[.*\], pipe_size\(2, 40\), "
                r"name='Supply'\)$", text, re.M), text
            assert 'Supply' in _sweeps(window)
            window._undo()
            _settle(qapp, 8)
            assert window._editor.text() == before
        finally:
            _teardown(dialog)

    @pytest.mark.parametrize('how', ['click', 'escape'])
    def test_cancel_writes_nothing(self, window, qapp, how):
        _load(window, qapp)
        before = window._editor.text()
        writes = _count_writes(window)
        dialog = _open(window, qapp)
        try:
            dialog._bend.setText('200')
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
        _load(window, qapp)
        dialog = _open(window, qapp)
        try:
            texts = [lb.text() for lb in dialog.findChildren(QLabel)
                     if lb.buddy() is not None]
            texts += [b.text() for b in dialog.findChildren(QPushButton)]
            keys = []
            for text in texts:
                seq = QKeySequence.mnemonic(text)
                if not seq.isEmpty():
                    keys.append(seq.toString())
            assert len(keys) >= 8, texts
            assert len(keys) == len(set(keys)), texts
        finally:
            _teardown(dialog)


class TestFirstShow:
    def test_note_does_not_overlap_buttons(self, window, qapp):
        _load(window, qapp)
        dialog = _open(window, qapp)
        try:
            _settle(qapp, 8)
            assert dialog._note.text()
            _assert_buttons_clear_of_body(dialog)
        finally:
            _teardown(dialog)


# ── typography / on-screen ───────────────────────────────────────────────

def _live_equals_fresh(window, qapp):
    _load(window, qapp)

    def fresh(font_spec):
        _chrome(qapp, font_spec)
        dialog = _open(window, qapp)
        try:
            _settle(qapp, 8)
            return dialog.size()
        finally:
            _teardown(dialog)

    fresh_13 = fresh('13px')
    fresh_26 = fresh('26px')
    _chrome(qapp, '13px')
    dialog = _open(window, qapp)
    try:
        _settle(qapp, 8)
        _chrome(qapp, '26px')
        _settle(qapp, 8)
        assert dialog.width() == fresh_26.width(), (
            f'after 13 -> 26 px is {dialog.width()}x{dialog.height()}; '
            f'a fresh 26 px open is {fresh_26.width()}x{fresh_26.height()}')
        _chrome(qapp, '13px')
        _settle(qapp, 8)
        assert dialog.size() == fresh_13, (
            f'after 13 -> 26 -> 13 px is '
            f'{dialog.width()}x{dialog.height()}; a fresh 13 px open is '
            f'{fresh_13.width()}x{fresh_13.height()}')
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
    _load(window, qapp)
    _chrome(qapp, '26px')
    dialog = _open(window, qapp)
    try:
        _settle(qapp, 8)
        available = dialog.screen().availableGeometry()
        assert (available.width(), available.height()) == (533, 533)
        _park_bottom(dialog, qapp)
        _assert_note_reaches_hfw(dialog)
        _assert_buttons_clear_of_body(dialog)
        _assert_frame_and_buttons_on_screen(dialog)
        if live_grow:
            dialog._bend.setText('10')
            _settle(qapp, 8)
            assert 'under half the pipe OD' in dialog._note.text()
            _park_bottom(dialog, qapp)
            _assert_note_reaches_hfw(dialog)
            _assert_buttons_clear_of_body(dialog)
            _assert_frame_and_buttons_on_screen(dialog)
            assert not dialog._ok.isEnabled()
            for _ in range(3):
                dialog._add.click()
                _settle(qapp, 4)
            _park_bottom(dialog, qapp)
            _assert_buttons_clear_of_body(dialog)
            _assert_frame_and_buttons_on_screen(dialog)
        else:
            for text in refusal_strings():
                dialog.set_status(text)
                _park_bottom(dialog, qapp)
                _settle(qapp, 4)
                _plain(dialog._error or dialog._note.text())
                _assert_note_reaches_hfw(dialog)
                _assert_buttons_clear_of_body(dialog)
                _assert_frame_and_buttons_on_screen(dialog)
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


def _short_leg_rows(dialog, qapp):
    while dialog._points.rowCount() < 3:
        dialog._add.click()
        _settle(qapp, 2)
    for row, vals in enumerate(
            (('0', '0', '0'), ('50', '0', '0'), ('50', '50', '0'))):
        for col, text in enumerate(vals):
            dialog._points.item(row, col).setText(text)
    _settle(qapp, 4)


def _restore_seed_rows(dialog, qapp):
    dialog._name.setText('')
    dialog._bend.setText('')
    while dialog._points.rowCount() < 2:
        dialog._add.click()
        _settle(qapp, 2)
    while dialog._points.rowCount() > 2:
        dialog._points.setCurrentCell(dialog._points.rowCount() - 1, 0)
        dialog._remove.click()
        _settle(qapp, 2)
    for row, vals in enumerate((('0', '0', '0'), ('40', '0', '15'))):
        if row < dialog._points.rowCount():
            for col, text in enumerate(vals):
                dialog._points.item(row, col).setText(text)
    _settle(qapp, 4)


def _park_every_note(window, qapp, monkeypatch, font_spec):
    monkeypatch.setattr(
        QScreen, 'availableGeometry', lambda self: QRect(0, 0, 533, 533))
    part = _load(window, qapp)
    _chrome(qapp, font_spec)
    dialog = _open(window, qapp)
    try:
        _settle(qapp, 8)
        available = dialog.screen().availableGeometry()
        assert (available.width(), available.height()) == (533, 533)

        def after():
            _settle(qapp, 8)
            _assert_frame_and_buttons_on_screen(dialog)
            _assert_buttons_clear_of_body(dialog)

        _park_bottom_right(dialog, qapp)
        dialog._name.setText('Guide')
        after()
        _assert_duplicate_warning(dialog, part)
        dialog._name.setText('')
        _settle(qapp, 4)

        _park_bottom_right(dialog, qapp)
        dialog._bend.setText('10')
        after()
        assert 'under half the pipe OD' in dialog._note.text()
        dialog._bend.setText('')
        _settle(qapp, 4)

        _park_bottom_right(dialog, qapp)
        dialog._bend.setText('abc')
        after()
        assert dialog._note.text() == M.BEND_INVALID.format(unit='mm')
        dialog._bend.setText('')
        _settle(qapp, 4)

        _park_bottom_right(dialog, qapp)
        _short_leg_rows(dialog, qapp)
        after()
        assert 'Leg' in dialog._note.text() or 'leg' in dialog._note.text()
        _restore_seed_rows(dialog, qapp)

        for text in refusal_strings():
            _park_bottom_right(dialog, qapp)
            dialog.set_status(text)
            after()
            _plain(dialog._error or dialog._note.text())
        # Warning-led notes (#4642 UXC MED, l39_643) fit in warning ink.
        for text in warning_notes():
            _park_bottom_right(dialog, qapp)
            dialog.set_status(text, informational=True,
                              warning=text.split('\n', 1)[0])
            after()
            _assert_note_reaches_hfw(dialog)
            assert dialog.warning_line() == text.split('\n', 1)[0]
            _plain(dialog._note.toolTip() or text)
    finally:
        _teardown(dialog)
        _chrome(qapp, '13px')


class TestParkBottomRight:
    @pytest.mark.parametrize('font_spec', ['13px', '14pt', '26px'])
    def test_every_note_this_cell(self, window, qapp, monkeypatch, font_spec):
        _park_every_note(window, qapp, monkeypatch, font_spec)

    @pytest.mark.parametrize('font_spec', ['13px', '14pt', '26px'])
    def test_every_note_dpi144(self, window, qapp, monkeypatch, request,
                               font_spec):
        if _process_dpi() != 144:
            _relaunch(request.node.nodeid, dpi=144, dejavu=_dejavu())
            return
        _park_every_note(window, qapp, monkeypatch, font_spec)


class TestPointsTable:
    def test_two_data_rows_at_26px_dpi144(
            self, window, qapp, monkeypatch, request):
        if _process_dpi() != 144:
            _relaunch(request.node.nodeid, dpi=144, dejavu=_dejavu())
            return
        monkeypatch.setattr(
            QScreen, 'availableGeometry', lambda self: QRect(0, 0, 533, 533))
        part = _load(window, qapp)
        _chrome(qapp, '26px')
        dialog = _open(window, qapp)
        try:
            _settle(qapp, 8)
            _park_bottom_right(dialog, qapp)
            dialog._name.setText('Guide')
            _settle(qapp, 8)
            _assert_duplicate_warning(dialog, part)
            _assert_two_points_rows_visible(dialog)
            _assert_frame_and_buttons_on_screen(dialog)
        finally:
            _teardown(dialog)
            _chrome(qapp, '13px')
