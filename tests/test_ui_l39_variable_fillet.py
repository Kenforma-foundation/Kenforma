"""
Ctrl+K Variable Size Fillet\u2026 (l39_659) for the shipped ``Part.fillet_variable``
on a real KenformaMainWindow (no GL). Pins: discovery and palette parity, edge
seeded from the real ``window.selection``, plain refusals with OK off, debounced
kernel check, one-write / one-undo round trip, Cancel / Esc, mnemonics, font
refit and DPI 144 / 533x533 fit cells (relaunched via ``L39_659_CHILD``).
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

import kenforma.ui.product_variable_fillet as M  # noqa: E402
from kenforma.units import mm  # noqa: E402
import kenforma.ui.product_variable_fillet_dialog as D  # noqa: E402

REPO = Path(__file__).resolve().parents[1]
CMD_MODULE = 'kenforma.ui.product_commands.cmd_87_variable_fillet'
CHILD = 'L39_659_CHILD'
TITLE = 'Variable Size Fillet\u2026'
LEADS = ('variable', 'variable fillet', 'variable size', 'variable radius',
         'radius law')
KEEP_FILLET = ('fi', 'fil', 'fill', 'fille', 'fillet')
# Main's top-1 for these moves to second place: the new title starts
# with 'v...' (alphabetical tie on title-start) or holds 'size' / 'able'.
# 'bl' left this list with l39_668: Insert Block… now leads it on main
# (title substring, sorted before Variable Size Fillet…).
# 'le s' is still listed (l39_668 pin) but the parity test skips it:
# Style Spline… (l39_672) now leads that query.
MOVED = ('v', 'va', 'var', 'vari', 'varia', 'ari', 'aria', 'abl', 'able',
         'ble', 'siz', 'size', 'ize', 'e fi', 'e fil', 'e fill',
         'e fille', 'e fillet', 'e si', 'le s')
EDGE = 'Box.top.edge_0'
SOURCE = """\
from kenforma.units import mm
from kenforma.part import Part

part = Part(name='block')


@part.sketch(part.XY_plane, name='Base')
def base(sk):
    sk.polyline([(0 * mm, 0 * mm), (20 * mm, 0 * mm),
                 (20 * mm, 20 * mm), (0 * mm, 20 * mm)])
    return sk


part.extrude(base, depth=20 * mm, name='Box')
"""
LINE = ("part.fillet_variable('Box.top.edge_0', radii=[(0.0, 2.0 * mm), "
        "(0.5, 4.0 * mm), (1.0, 2.0 * mm)])")
DEJAVU_CONF = """\
<?xml version="1.0"?>
<!DOCTYPE fontconfig SYSTEM "urn:fontconfig:fonts.dtd">
<fontconfig>
  <dir>/usr/share/fonts/truetype/dejavu</dir>
  <cachedir>/tmp/fc-dejavu-only-l39-659</cachedir>
  <alias><family>sans-serif</family>
    <prefer><family>DejaVu Sans</family></prefer></alias>
  <alias><family>serif</family>
    <prefer><family>DejaVu Serif</family></prefer></alias>
  <alias><family>monospace</family>
    <prefer><family>DejaVu Sans Mono</family></prefer></alias>
</fontconfig>
"""


def _has_occ() -> bool:
    try:
        import OCC.Core.BRepBuilderAPI  # noqa: F401
    except Exception:
        return False
    return True


def _plain(text: str) -> None:
    for bad in ('Part.', 'fillet_variable', "'FilletVar", 'radii=',
                'Traceback', 'Error:'):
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
    font.setPixelSize(int(font_spec[:-2]))
    qapp.setFont(font)
    qapp.setStyleSheet(sheet.replace('font-size: 13px;',
                                     f'font-size: {font_spec};'))
    _settle(qapp)


def _dpi():
    return int(os.environ.get('QT_FONT_DPI') or '96')


def _dejavu() -> bool:
    return bool(os.environ.get('FONTCONFIG_FILE'))


def _relaunch(nodeid, *, dpi=None, dejavu=False, timeout: int = 400):
    env = os.environ.copy()
    env.pop('QT_FONT_DPI', None)
    if dpi is not None:
        env['QT_FONT_DPI'] = str(dpi)
    env['QT_QPA_PLATFORM'] = os.environ.get('QT_QPA_PLATFORM') or 'offscreen'
    env['PYTHONDONTWRITEBYTECODE'] = '1'
    env[CHILD] = '1'
    env.pop('FONTCONFIG_FILE', None)
    if dejavu:
        conf = Path('/tmp/l39-659-dejavu.conf')
        conf.write_text(DEJAVU_CONF, encoding='utf-8')
        Path('/tmp/fc-dejavu-only-l39-659').mkdir(parents=True, exist_ok=True)
        env['FONTCONFIG_FILE'] = str(conf)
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
    QApplication.instance().processEvents()


def _count_writes(window):
    writes, real = [], window._replace_feature_source

    def wrapped(*a, **k):
        writes.append(a)
        return real(*a, **k)

    window._replace_feature_source = wrapped
    return writes


def _discovered():
    _clear_product_command_cache()
    return discover_product_commands(force=True)


def _rect(widget, host):
    return QRect(widget.mapTo(host, widget.rect().topLeft()), widget.size())


def _assert_buttons_clear(dialog):
    box = _rect(dialog.findChild(QDialogButtonBox), dialog)
    parts = [dialog._grid_host, dialog._add, dialog._remove]
    if int(dialog._note_scroll.height()) > 1:
        parts.append(dialog._note_scroll)
    body = getattr(dialog, '_body_scroll', None)
    for widget in ([body] if body is not None else parts):
        r = _rect(widget, dialog)
        assert box.intersected(r).isEmpty(), (box.getRect(), r.getRect())


def _assert_on_screen(dialog):
    available = dialog.screen().availableGeometry()
    assert available.contains(dialog.frameGeometry()), (
        dialog.frameGeometry().getRect(), available.getRect())
    for button in (dialog._ok, dialog._cancel):
        corner = button.mapToGlobal(button.rect().topLeft())
        assert available.contains(QRect(corner, button.size()))
        assert button.isVisible()


def _assert_note_reaches_hfw(dialog):
    note = dialog._note
    assert note.text()
    hfw = int(note.heightForWidth(max(int(note.width()), 1)) or 0)
    inner = dialog._note_scroll.widget()
    content_h = max(int(inner.height()), int(inner.minimumHeight()))
    assert int(note.height()) >= hfw or content_h >= hfw, (
        note.height(), content_h, hfw, note.text())
    assert int(note.maximumHeight()) >= hfw


def _park_bottom(dialog, qapp):
    available = dialog.screen().availableGeometry()
    frame = dialog.frameGeometry()
    dialog.move(dialog.x(), dialog.y() + (
        available.y() + available.height()) - (frame.y() + frame.height()))
    _settle(qapp, 4)


@pytest.fixture(scope='module')
def qapp():
    yield QApplication.instance() or QApplication([])


@pytest.fixture
def window(qapp, tmp_path, monkeypatch):
    settings_file = tmp_path / 'l39-variable-fillet.ini'

    def _settings(self):
        from PyQt6.QtCore import QSettings
        return QSettings(str(settings_file), QSettings.Format.IniFormat)

    monkeypatch.setattr(KenformaMainWindow, '_settings', _settings)
    monkeypatch.setattr(QDialog, 'exec', lambda self: (self.show(), 0)[1])
    saved = (qapp.styleSheet(), QPalette(qapp.palette()), QFont(qapp.font()))
    from kenforma.ui.theme import current_theme, set_current_theme
    theme = current_theme()
    with without_gl():
        built = KenformaMainWindow()
    built.resize(1400, 900)
    built.show()
    built._auto_run_cb.setChecked(False)
    qapp.processEvents()
    yield built
    closing(built, destroy=True)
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


def _open(window, qapp, picks=(EDGE,), check=True):
    window.selection.clear()
    for i, ident in enumerate(picks):
        (window.selection.replace if i == 0 else window.selection.add)(
            None, ident)
    _settle(qapp)
    dialog = D.open_variable_fillet_dialog(window)
    assert dialog is not None
    _settle(qapp, 6)
    if check:
        dialog.flush_check()
        _settle(qapp, 4)
    return dialog


def _set_rows(dialog, qapp, rows):
    while len(dialog._rows) < len(rows):
        dialog.add_station()
    while len(dialog._rows) > len(rows):
        dialog.remove_station()
    for (u, r), (fu, fr) in zip(rows, dialog._rows):
        fu.setText(u)
        fr.setText(r)
    _settle(qapp, 4)


def _volume(part) -> float:
    from OCC.Core.BRepGProp import brepgprop
    from OCC.Core.GProp import GProp_GProps
    from kenforma.export.step import FeatureEvaluator
    shape, _ = FeatureEvaluator(part, posed=False).evaluate()
    props = GProp_GProps()
    brepgprop.VolumeProperties(shape, props, 1e-7)
    return props.Mass()


def _ns(source):
    ns: dict = {}
    exec(compile(source, '<l39_659>', 'exec'), ns)
    return ns['part']


TOO_LARGE_ROWS = (('0', '2'), ('0.5', '40'), ('1', '2'))
LIVE_REFUSALS = (
    ((('0', '2'),), M.TOO_FEW),
    ((('0', '2'), ('0.5', '3'), ('0.5', '2'), ('1', '2')),
     'Positions must increase down the table: row 3 is not more than row 2.'),
    ((('0', '2'), ('0.6', '3'), ('0.4', '2'), ('1', '2')),
     'Positions must increase down the table: row 3 is not more than row 2.'),
    ((('0', '2'), ('0.5', '0'), ('1', '2')),
     'Radius on row 2 must be more than 0 mm.'),
    ((('0', '2'), ('0.5', '-1'), ('1', '2')),
     'Radius on row 2 must be more than 0 mm.'),
    ((('0.1', '2'), ('1', '2')),
     'The first position must be 0 and the last must be 1.'),
    ((('0', '2'), ('1.5', '2')),
     'Position on row 2 must be a number from 0 to 1.'),
    ((('0', 'two'), ('1', '2')), 'Radius on row 1 must be a number in mm.'),
)
APPLY_REFUSALS = (M.UNCHANGED, M.NO_PART, M.ASSEMBLY_REFUSAL, M.NEED_RUN,
                  str(M.Refusal(M.TOO_LARGE, M.UNCHANGED)))


def every_refusal():
    return tuple(dict.fromkeys(
        [text for _rows, text in LIVE_REFUSALS]
        + [M.NEED_EDGE, M.TOO_LARGE, M.CLOSED, M.TANGENT, D.CHECKING]
        + list(APPLY_REFUSALS)))


# -- discovery / hygiene -----------------------------------------------------

class TestDiscovery:
    def test_one_row(self):
        row = {c.spec.key: c for c in _discovered()}[M.KEY_VARIABLE_FILLET]
        assert row.spec.title == TITLE
        assert row.spec.group == 'Features'
        assert row.spec.contexts == frozenset(('part',))
        assert row.origin.endswith('.cmd_87_variable_fillet')

    def test_palette_top1_and_main_parity(self):
        # Style Spline… (l39_672) takes only 'le s' from this row by
        # title substring; skip that query. The rest of the table still
        # includes cmd_93.
        specs = [r.spec for r in _discovered()] + list(COMMAND_REGISTRY)
        main = [s for s in specs if s.key != M.KEY_VARIABLE_FILLET]
        for query in LEADS:
            top = [r.title for r in filter_commands(query, specs)]
            assert top[0] == TITLE, (query, top[:3])
        for query in KEEP_FILLET:
            top = [r.title for r in filter_commands(query, specs)]
            assert top[0] == 'Fillet\u2026', (query, top[:3])
        title = TITLE.rstrip('\u2026').lower()
        queries = {title[:i].strip() for i in range(1, len(title) + 1)}
        for text in (title,) + M.VARIABLE_FILLET_KEYWORDS:
            queries |= {text[i:j].strip() for i in range(len(text))
                        for j in range(i + 1, len(text) + 1)}
        skip = {'le s'}
        changed = set()
        for query in sorted(queries - {''} - skip):
            before = [r.title for r in filter_commands(query, main)]
            after = [r.title for r in filter_commands(query, specs)]
            if before and after[0] != before[0]:
                assert after[:2] == [TITLE, before[0]], (query, after[:3])
                changed.add(query)
        expect = set(MOVED) - skip
        assert changed == expect, sorted(changed ^ expect)

    def test_disabled_reasons(self, window, qapp):
        row = {c.spec.key: c for c in _discovered()}[M.KEY_VARIABLE_FILLET]
        _load(window, qapp)
        assert row.disabled_reason(window) == ''
        assert row.spec.enabled(window) is True
        asm = SimpleNamespace(_mate_result=SimpleNamespace(assembly=object()))
        assert M.variable_fillet_disabled_reason(asm) == M.ASSEMBLY_REFUSAL
        assert M.variable_fillet_disabled_reason(None) == M.NEED_RUN
        writes = _count_writes(window)
        window._last_part = None
        assert row.disabled_reason(window) == M.NEED_RUN
        assert D.open_variable_fillet_dialog(window) is None
        assert writes == []

    def test_import_is_qt_and_occ_free(self):
        script = (
            'import sys\n'
            f'import {CMD_MODULE} as cmd\n'
            "assert 'PyQt6.QtWidgets' not in sys.modules\n"
            'assert len(cmd.PRODUCT_COMMANDS) == 1\n'
            f'assert {D.__name__!r} not in sys.modules\n'
            "assert not any(m.startswith('OCC') for m in sys.modules)\n"
            'print("ok")\n')
        proc = subprocess.run([sys.executable, '-c', script], cwd=str(REPO),
                              capture_output=True, text=True, timeout=120,
                              env={**os.environ, 'PYTHONPATH': str(REPO)})
        assert proc.returncode == 0 and proc.stdout.strip() == 'ok', (
            proc.stdout + proc.stderr)


# -- model -------------------------------------------------------------------

class TestModel:
    def test_line_mm_and_inch(self):
        spec = M.VariableFilletSpec(EDGE, ((0.0, 2.0), (0.5, 4.0), (1.0, 2.0)))
        assert M.format_variable_fillet_call('part', spec) == LINE
        inch = M.VariableFilletSpec(EDGE, ((0.0, 0.1), (1.0, 0.25)), 'inch')
        assert M.format_variable_fillet_call('part', inch) == (
            "part.fillet_variable('Box.top.edge_0', radii=[(0.0, 0.1 * inch),"
            " (1.0, 0.25 * inch)])")

    def test_kernel_copy_is_plain(self):
        from kenforma.part import _fillet_variable as K
        assert M.plain_copy(ValueError(K.RADIUS_TOO_LARGE)) == M.TOO_LARGE
        assert M.plain_copy(ValueError(K.CLOSED_EDGE)) == M.CLOSED
        assert M.plain_copy(ValueError(K.TANGENT_CHAIN)) == M.TANGENT
        text = M.plain_copy(ValueError("'FilletVar1': " + K.U_RANGE))
        assert text.startswith('Station parameters must be numbers'), text


# -- seed / live -------------------------------------------------------------

class TestSeed:
    def test_non_first_pick_seeds_the_edge(self, window, qapp):
        _load(window, qapp)
        dialog = _open(window, qapp, picks=('Box.top', 'Box.top.edge_2',
                                            'Box.top.edge_1'), check=False)
        try:
            assert dialog._edge == 'Box.top.edge_2'
            assert dialog._edge_label.text() == (
                'Box.top.edge_2\n'
                'Ignored: Box.top (only the first picked edge is used).\n'
                'Ignored: Box.top.edge_1 (only the first picked edge is used).')
            assert dialog.station_texts() == (('0', '2'), ('0.5', '4'),
                                              ('1', '2'))
        finally:
            _teardown(dialog)


class TestLive:
    def test_debounced_ready_note(self, window, qapp, monkeypatch):
        _load(window, qapp)
        calls = []
        real = D.preflight_variable_fillet
        monkeypatch.setattr(D, 'preflight_variable_fillet',
                            lambda *a: calls.append(a) or real(*a))
        dialog = _open(window, qapp, check=False)
        try:
            assert dialog._note.text() == D.CHECKING
            assert not dialog._ok.isEnabled()
            for text in ('3', '3.5', '4'):
                dialog._rows[1][1].setText(text)
                _settle(qapp, 2)
            assert calls == []
            QTest.qWait(D.DEBOUNCE_MS + 300)
            _settle(qapp, 4)
            assert len(calls) == 1
            assert dialog._ok.isEnabled(), dialog._note.text()
            assert dialog._note.text() == (
                'Rounds Box.top.edge_0 through 3 stations, radius 2 to 4 mm.\n'
                + D.NOT_DRAWN + '\n' + D.READER_8)
            assert '"not drawn"' in D.NOT_DRAWN and 'STEP' in D.NOT_DRAWN
            assert 'format 8' in D.READER_8
        finally:
            _teardown(dialog)

    def test_every_refusal_keeps_ok_off(self, window, qapp):
        _load(window, qapp)
        dialog = _open(window, qapp)
        try:
            assert dialog._ok.isEnabled(), dialog._note.text()
            for rows, text in LIVE_REFUSALS:
                _set_rows(dialog, qapp, rows)
                assert dialog._note.text() == text
                assert not dialog._ok.isEnabled()
            if _has_occ():
                _set_rows(dialog, qapp, TOO_LARGE_ROWS)
                dialog.flush_check()
                assert dialog._note.text() == M.TOO_LARGE
                assert not dialog._ok.isEnabled()
                _plain(dialog._note.text())
        finally:
            _teardown(dialog)
        dialog = _open(window, qapp, picks=('Box.top',))
        try:
            assert dialog._note.text() == M.NEED_EDGE
            assert not dialog._ok.isEnabled()
        finally:
            _teardown(dialog)

    def test_add_remove_rows(self, window, qapp):
        _load(window, qapp)
        dialog = _open(window, qapp, check=False)
        try:
            dialog.add_station()
            assert dialog.station_texts() == (
                ('0', '2'), ('0.5', '4'), ('0.75', '3'), ('1', '2'))
            dialog.remove_station()
            dialog.remove_station()
            assert dialog.station_texts() == (('0', '2'), ('1', '2'))
            dialog.remove_station()
            assert dialog.station_texts() == (('0', '2'),)
            assert not dialog._remove.isEnabled()
            assert dialog._note.text() == M.TOO_FEW
        finally:
            _teardown(dialog)


# -- commit ------------------------------------------------------------------

class TestCommit:
    def test_ok_one_write_round_trips_and_undoes(self, window, qapp):
        _load(window, qapp)
        before = window._editor.text()
        writes = _count_writes(window)
        dialog = _open(window, qapp)
        try:
            assert dialog._ok.isEnabled(), dialog._note.text()
            dialog._ok.click()
            _settle(qapp, 8)
            assert len(writes) == 1
            text = window._editor.text()
            assert text == before.rstrip('\n') + '\n' + LINE + '\n', text
            node = window._last_part._features[-1]
            assert node.kind == 'fillet_variable'
            assert node.params['radii'] == [[0.0, 0.002], [0.5, 0.004],
                                            [1.0, 0.002]]
            if _has_occ():
                direct = _ns(SOURCE)
                direct.fillet_variable(EDGE, radii=[
                    (0.0, 2 * mm), (0.5, 4 * mm), (1.0, 2 * mm)])
                written = _volume(_ns(text))
                assert written < _volume(_ns(SOURCE))
                assert written == pytest.approx(_volume(direct), rel=1e-9)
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
            assert dialog._ok.isEnabled()
            if how == 'click':
                dialog._cancel.click()
            else:
                QTest.keyClick(dialog, Qt.Key.Key_Escape)
            _settle(qapp)
            assert window._editor.text() == before and writes == []
        finally:
            _teardown(dialog)

    def test_mnemonics_unique(self, window, qapp):
        _load(window, qapp)
        dialog = _open(window, qapp, check=False)
        try:
            texts = [lb.text() for lb in dialog.findChildren(QLabel)
                     if lb.buddy() is not None]
            texts += [b.text() for b in dialog.findChildren(QPushButton)]
            keys = [QKeySequence.mnemonic(t).toString() for t in texts]
            keys = [k for k in keys if k]
            assert len(keys) >= 3 and len(keys) == len(set(keys)), texts
        finally:
            _teardown(dialog)


# -- typography / on-screen ----------------------------------------------------

def _live_equals_fresh(window, qapp):
    _load(window, qapp)

    def fresh(font_spec):
        _chrome(qapp, font_spec)
        dialog = _open(window, qapp, check=True)
        try:
            _settle(qapp, 8)
            return dialog.size()
        finally:
            _teardown(dialog)

    fresh_13, fresh_26 = fresh('13px'), fresh('26px')
    _chrome(qapp, '13px')
    dialog = _open(window, qapp, check=True)
    try:
        _settle(qapp, 8)
        _chrome(qapp, '26px')
        _settle(qapp, 8)
        assert dialog.width() == fresh_26.width(), (dialog.size(), fresh_26)
        _chrome(qapp, '13px')
        _settle(qapp, 8)
        assert dialog.size() == fresh_13, (dialog.size(), fresh_13)
    finally:
        _teardown(dialog)
        _chrome(qapp, '13px')


class TestTypography:
    @pytest.mark.parametrize('dejavu', [False, True])
    def test_live_13_26_13(self, window, qapp, request, dejavu):
        if dejavu != _dejavu():
            _relaunch(request.node.nodeid, dpi=_dpi(), dejavu=dejavu)
            return
        _live_equals_fresh(window, qapp)


def _on_533(window, qapp, monkeypatch, *, live_grow=False):
    monkeypatch.setattr(
        QScreen, 'availableGeometry', lambda self: QRect(0, 0, 533, 533))
    _load(window, qapp)
    _chrome(qapp, '26px')
    dialog = _open(window, qapp)
    try:
        _settle(qapp, 8)
        _park_bottom(dialog, qapp)
        _assert_note_reaches_hfw(dialog)
        _assert_buttons_clear(dialog)
        _assert_on_screen(dialog)
        if live_grow:
            # Leave room above for the note to grow into, when there is any.
            available = dialog.screen().availableGeometry()
            frame = dialog.frameGeometry()
            margin = max(0, min(60, available.height() - frame.height() - 40))
            dialog.move(dialog.x(), dialog.y() - margin)
            _settle(qapp, 4)
            bottom = dialog.frameGeometry().bottom()
            ok_y = dialog._ok.mapToGlobal(dialog._ok.rect().topLeft()).y()
            _set_rows(dialog, qapp, LIVE_REFUSALS[3][0])
            assert dialog._note.text() == LIVE_REFUSALS[3][1]
            assert not dialog._ok.isEnabled()
            assert dialog.frameGeometry().bottom() == bottom
            assert dialog._ok.mapToGlobal(
                dialog._ok.rect().topLeft()).y() == ok_y
            _assert_on_screen(dialog)
            _assert_buttons_clear(dialog)
            _assert_note_reaches_hfw(dialog)
            dialog.add_station()
            _settle(qapp, 6)
            assert dialog.frameGeometry().bottom() == bottom
            _assert_on_screen(dialog)
            _assert_buttons_clear(dialog)
            return
        long_note = ' '.join([M.TANGENT] * 12)
        for text in every_refusal() + (long_note,):
            _park_bottom(dialog, qapp)
            dialog.set_status(text)
            _settle(qapp, 6)
            # Re-clamped after the note grew, without a re-park.
            _assert_on_screen(dialog)
            _assert_note_reaches_hfw(dialog)
            _assert_buttons_clear(dialog)
        _park_bottom(dialog, qapp)
        dialog.add_station()
        _settle(qapp, 6)
        _assert_on_screen(dialog)
        _assert_buttons_clear(dialog)
    finally:
        _teardown(dialog)
        _chrome(qapp, '13px')


class TestOnScreen:
    @pytest.mark.parametrize('live_grow', [False, True])
    @pytest.mark.parametrize('dejavu', [False, True])
    def test_533_dpi144(self, window, qapp, monkeypatch, request, dejavu,
                        live_grow):
        if _dpi() != 144 or dejavu != _dejavu():
            _relaunch(request.node.nodeid, dpi=144, dejavu=dejavu)
            return
        _on_533(window, qapp, monkeypatch, live_grow=live_grow)
