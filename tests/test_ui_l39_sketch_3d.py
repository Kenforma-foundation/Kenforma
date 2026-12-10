"""
Ctrl+K 3D Sketch\u2026 (l39_670, slice 1) for the shipped ``Part.sketch_3d`` on a
real KenformaMainWindow (no GL). Pins: discovery and palette parity, points
seeded from reference points in the real ``window.selection`` (non-first
pick), plain live refusals with OK off, the kernel build / solve / path check,
one-write / one-undo round trip for a locked line chain and a spline, Cancel /
Esc, mnemonics, font refit and DPI 144 / 533x533 fit cells (relaunched via
``L39_670_CHILD``).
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

from PyQt6.QtCore import QEvent, QPoint, QRect, Qt  # noqa: E402
from PyQt6.QtGui import QFont, QKeySequence, QPalette, QScreen  # noqa: E402
from PyQt6.QtTest import QTest  # noqa: E402
from PyQt6.QtWidgets import (  # noqa: E402
    QApplication, QDialog, QDialogButtonBox, QLabel, QPushButton,
)

from kenforma.ui.mainwindow import KenformaMainWindow  # noqa: E402
from ._ui_window import closing, without_gl  # noqa: E402

import kenforma.ui.product_sketch_3d as M  # noqa: E402
import kenforma.ui.product_sketch_3d_dialog as D  # noqa: E402

REPO = Path(__file__).resolve().parents[1]
CMD_MODULE = 'kenforma.ui.product_commands.cmd_92_sketch_3d'
CHILD = 'L39_670_CHILD'
TITLE = '3D Sketch\u2026'
LEADS = ('3d', '3d sketch', '3d line', '3d spline', 'space curve')
KEEP = (('sketch', 'Pick a Face'), ('sk', 'Pick a Face'),
        ('sweep', 'Sweep\u2026'), ('line', 'Line'), ('curve', 'Face Curves\u2026'),
        ('spline', 'Style Spline\u2026'))
# Main's top-1 for these moves to second place: '3d' was 'Sheet | 3D';
# 'd sk...' / 'ket...' / 'etc...' / 'tc...' were 'Derived Sketch\u2026' (the
# new title's 'D Sketch' word-starts beat its mid-word hits); 'et' was
# 'Cosmetic Thread\u2026'; 'spa' (from 'space curve') was 'Vent\u2026'.
# '3d sk' ... '3d sketch' were 'Swept Boss Along 3D Sketch\u2026' (l39_675,
# which also names 3D Sketch); 3D Sketch\u2026 still leads them.
MOVED = ('3d', '3d s', '3d sk', '3d ske', '3d sket', '3d sketc', '3d sketch',
         'd s', 'd sk', 'd ske', 'd sket', 'd sketc', 'd sketch',
         'et', 'etc', 'etch', 'ket', 'ketc', 'ketch', 'spa', 'tc', 'tch')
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
part.reference_point(face='Box.top', name='RP1')
part.reference_point(face='Box.bottom', name='RP2')
"""
BLOCK = """\
sketch3d1 = part.sketch_3d(name='Sketch3D1')
sketch3d1_points = [sketch3d1.point(xyz) for xyz in [
    (0.0 * mm, 0.0 * mm, 0.0 * mm),
    (20.0 * mm, 0.0 * mm, 0.0 * mm),
    (20.0 * mm, 0.0 * mm, 20.0 * mm),
]]
sketch3d1_lines = [sketch3d1.line(a, b)
                   for a, b in zip(sketch3d1_points, sketch3d1_points[1:])]
sketch3d1.constrain(
    sketch3d1.parallel_to_axis(sketch3d1_lines[0], 'X'),
    sketch3d1.parallel_to_axis(sketch3d1_lines[1], 'Z'),
)
"""
SPLINE_BLOCK = """\
path = part.sketch_3d(name='Path')
path.spline([
    (0.0 * mm, 0.0 * mm, 0.0 * mm),
    (10.0 * mm, 5.0 * mm, 0.0 * mm),
    (20.0 * mm, 0.0 * mm, 10.0 * mm),
])
"""
SEED_ROWS = (('0', '0', '0'), ('20', '0', '0'), ('20', '0', '20'))
DEJAVU_CONF = """\
<?xml version="1.0"?>
<!DOCTYPE fontconfig SYSTEM "urn:fontconfig:fonts.dtd">
<fontconfig>
  <dir>/usr/share/fonts/truetype/dejavu</dir>
  <cachedir>/tmp/fc-dejavu-only-l39-670</cachedir>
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
    for bad in ('Part.', 'sketch_3d', 'sk3.', 'parallel_to_axis',
                'Traceback', 'Error:', 'OVERCONSTRAINED'):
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
    if font_spec.endswith('pt'):
        font.setPointSize(int(font_spec[:-2]))
    else:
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
        conf = Path('/tmp/l39-670-dejavu.conf')
        conf.write_text(DEJAVU_CONF, encoding='utf-8')
        Path('/tmp/fc-dejavu-only-l39-670').mkdir(parents=True, exist_ok=True)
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
    grid = getattr(dialog, '_grid_scroll', None) or dialog._grid_host
    parts = [grid, dialog._add, dialog._remove,
             dialog._name, dialog._kind]
    if int(dialog._note_scroll.height()) > 1:
        parts.append(dialog._note_scroll)
    body = getattr(dialog, '_body_scroll', None)
    for widget in ([body] if body is not None else parts):
        r = _rect(widget, dialog)
        assert box.intersected(r).isEmpty(), (box.getRect(), r.getRect())


def _assert_no_sideways_scroll(dialog):
    for scroll in (getattr(dialog, '_body_scroll', None),
                   getattr(dialog, '_grid_scroll', None)):
        if scroll is None:
            continue
        bar = scroll.horizontalScrollBar()
        assert int(bar.maximum()) == 0, (
            bar.maximum(), scroll.viewport().width(), scroll.objectName())
        assert not bar.isVisible() or int(bar.maximum()) == 0


def _assert_note_inside_frame(dialog):
    host = dialog.rect()
    note = dialog._note_scroll
    r = _rect(note, dialog)
    assert host.contains(r), (host.getRect(), r.getRect(), dialog._note.text())
    for button in (dialog._ok, dialog._cancel):
        br = _rect(button, dialog)
        assert host.contains(br), (host.getRect(), br.getRect())


def _row_global_rect(fields, combo):
    r = None
    widgets = list(fields) + ([combo] if combo.isVisible() else [])
    for widget in widgets:
        wr = QRect(widget.mapToGlobal(widget.rect().topLeft()), widget.size())
        r = wr if r is None else r.united(wr)
    return r


def _complete_rows_visible(dialog) -> int:
    vp = dialog._grid_scroll.viewport()
    vp_rect = QRect(vp.mapToGlobal(QPoint(0, 0)), vp.size())
    n = 0
    for fields, combo in dialog._rows:
        r = _row_global_rect(fields, combo)
        if r is not None and vp_rect.contains(r):
            n += 1
    return n


def _assert_three_complete_rows(dialog):
    n = _complete_rows_visible(dialog)
    want = min(3, len(dialog._rows))
    vp = dialog._grid_scroll.viewport()
    budget = max(int(dialog._grid_scroll.height()), int(vp.height()), 1)
    can = dialog._complete_rows_that_fit(budget)
    assert n >= min(want, can), (
        n, want, can, vp.height(), budget,
        dialog._grid_scroll.minimumHeight(),
        [(_row_global_rect(*row).getRect() if row else None)
         for row in dialog._rows[:5]])
    assert n >= 1


def _assert_last_row_in_viewport(dialog):
    fields, combo = dialog._rows[-1]
    r = _row_global_rect(fields, combo)
    vp = dialog._grid_scroll.viewport()
    vp_rect = QRect(vp.mapToGlobal(QPoint(0, 0)), vp.size())
    bar = dialog._grid_scroll.verticalScrollBar()
    assert vp_rect.contains(r), (
        r.getRect(), vp_rect.getRect(), int(bar.value()), int(bar.maximum()))
    if int(bar.maximum()) > 0:
        assert int(bar.value()) > 0, (int(bar.value()), int(bar.maximum()))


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


def _park_bottom_right(dialog, qapp):
    available = dialog.screen().availableGeometry()
    frame = dialog.frameGeometry()
    dialog.move(
        dialog.x() + (available.x() + available.width()) - (
            frame.x() + frame.width()),
        dialog.y() + (available.y() + available.height()) - (
            frame.y() + frame.height()))
    _settle(qapp, 4)


@pytest.fixture(scope='module')
def qapp():
    yield QApplication.instance() or QApplication([])


@pytest.fixture
def window(qapp, tmp_path, monkeypatch):
    settings_file = tmp_path / 'l39-sketch-3d.ini'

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


def _open(window, qapp, picks=()):
    window.selection.clear()
    for i, ident in enumerate(picks):
        (window.selection.replace if i == 0 else window.selection.add)(
            None, ident)
    _settle(qapp)
    dialog = D.open_sketch_3d_dialog(window)
    assert dialog is not None
    _settle(qapp, 6)
    return dialog


def _set_rows(dialog, qapp, rows, locks=None):
    while len(dialog._rows) < len(rows):
        dialog.add_point()
    while len(dialog._rows) > len(rows):
        dialog.remove_point()
    for texts, (fields, _combo) in zip(rows, dialog._rows):
        for text, field in zip(texts, fields):
            field.setText(text)
    for axis, (_fields, combo) in zip(locks or (), dialog._rows[1:]):
        combo.setCurrentIndex(combo.findData(axis))
    _settle(qapp, 4)



def _ns(source):
    ns: dict = {}
    exec(compile(source, '<l39_670>', 'exec'), ns)
    return ns['part']


LIVE_REFUSALS = (
    (dict(name=''), M.NEED_NAME),
    (dict(name='Box'),
     "There is already a feature called 'Box'. Type another name."),
    (dict(rows=(('0', '0', '0'), ('two', '0', '0'))),
     'X on point 2 must be a number in mm.'),
    (dict(rows=(('0', '0', '0'),)), M.TOO_FEW_LINES),
    (dict(rows=(('0', '0', '0'), ('20', '0', '0')), kind=M.SPLINE),
     M.TOO_FEW_SPLINE),
    (dict(rows=(('0', '0', '0'), ('20', '0', '0'), ('20', '0', '0'))),
     'Points 2 and 3 are in the same place. Move one of them or remove it.'),
    (dict(rows=(('0', '0', '0'), ('20', '1', '2')), locks=('X',)),
     'Line 1 is locked along X, but its ends differ in Y and Z. Make them '
     'match, or set its lock to Free.'),
)
APPLY_REFUSALS = (M.UNCHANGED, M.NO_PART, M.ASSEMBLY_REFUSAL, M.NEED_RUN,
                  M.NOT_SOLVED, M.SAME_PLACE_KERNEL,
                  str(M.Refusal(M.NOT_SOLVED, M.UNCHANGED)))


def every_refusal():
    return tuple(dict.fromkeys(
        [text for _case, text in LIVE_REFUSALS] + list(APPLY_REFUSALS)))


def _set_case(dialog, qapp, case):
    dialog._name.setText(case.get('name', 'Sketch3D1'))
    kind = case.get('kind', M.LINES)
    dialog._kind.setCurrentIndex(dialog._kind.findData(kind))
    _set_rows(dialog, qapp, case.get('rows', SEED_ROWS),
              case.get('locks', ('X', 'Z')))


# -- discovery / hygiene -----------------------------------------------------

class TestDiscovery:
    def test_one_row(self):
        row = {c.spec.key: c for c in _discovered()}[M.KEY_SKETCH_3D]
        assert row.spec.title == TITLE
        assert row.spec.group == 'Sketch'
        assert row.spec.contexts == frozenset(('part',))
        assert row.origin.endswith('.cmd_92_sketch_3d')
        assert M.KEY_SKETCH_3D not in {s.key for s in COMMAND_REGISTRY}

    def test_palette_top1_and_main_parity(self):
        specs = [r.spec for r in _discovered()] + list(COMMAND_REGISTRY)
        main = [s for s in specs if s.key != M.KEY_SKETCH_3D]
        for query in LEADS:
            top = [r.title for r in filter_commands(query, specs)]
            assert top[0] == TITLE, (query, top[:3])
        for query, keep in KEEP:
            top = [r.title for r in filter_commands(query, specs)]
            assert top[0] == keep, (query, top[:3])
        title = TITLE.rstrip('\u2026').lower()
        queries = {title[:i].strip() for i in range(1, len(title) + 1)}
        for text in (title,) + M.SKETCH_3D_KEYWORDS:
            queries |= {text[i:j].strip() for i in range(len(text))
                        for j in range(i + 1, len(text) + 1)}
        changed = set()
        for query in sorted(queries - {''}):
            before = [r.title for r in filter_commands(query, main)]
            after = [r.title for r in filter_commands(query, specs)]
            if before and after[0] != before[0]:
                assert after[:2] == [TITLE, before[0]], (query, after[:3])
                changed.add(query)
        assert changed == set(MOVED), sorted(changed ^ set(MOVED))

    def test_disabled_reasons(self, window, qapp):
        row = {c.spec.key: c for c in _discovered()}[M.KEY_SKETCH_3D]
        _load(window, qapp)
        assert row.disabled_reason(window) == ''
        assert row.spec.enabled(window) is True
        asm = SimpleNamespace(_mate_result=SimpleNamespace(assembly=object()))
        assert M.sketch_3d_disabled_reason(asm) == M.ASSEMBLY_REFUSAL
        assert M.sketch_3d_disabled_reason(None) == M.NEED_RUN
        writes = _count_writes(window)
        window._last_part = None
        assert row.disabled_reason(window) == M.NEED_RUN
        assert D.open_sketch_3d_dialog(window) is None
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
    def test_block_lines_mm_inch_and_spline(self):
        spec = M.Sketch3DSpec('Sketch3D1', M.LINES, (
            (0.0, 0.0, 0.0), (20.0, 0.0, 0.0), (20.0, 0.0, 20.0)), ('X', 'Z'))
        assert M.format_sketch_3d_block('part', spec) == BLOCK.splitlines()
        inch = M.Sketch3DSpec('Rail', M.LINES, (
            (0.0, 0.0, 0.0), (1.5, 0.0, 0.0)), ('',), 'inch')
        assert M.format_sketch_3d_block('part', inch) == [
            "rail = part.sketch_3d(name='Rail')",
            'rail_points = [rail.point(xyz) for xyz in [',
            '    (0.0 * inch, 0.0 * inch, 0.0 * inch),',
            '    (1.5 * inch, 0.0 * inch, 0.0 * inch),',
            ']]',
            'rail_lines = [rail.line(a, b)',
            '              for a, b in zip(rail_points, rail_points[1:])]']
        spline = M.Sketch3DSpec('Path', M.SPLINE, (
            (0.0, 0.0, 0.0), (10.0, 5.0, 0.0), (20.0, 0.0, 10.0)), ())
        assert M.format_sketch_3d_block('part', spline) == (
            SPLINE_BLOCK.splitlines())

    def test_names_and_insertion_point(self):
        part = _ns(SOURCE)
        assert M.next_name(part, SOURCE) == 'Sketch3D1'
        pending = SOURCE + "s = part.sketch_3d(name='Sketch3D1')\n"
        assert 'Sketch3D1' in M.taken_names(part, pending)
        assert M.next_name(part, pending) == 'Sketch3D2'
        assert M.variable_for('Sketch3D1', 'sketch3d1 = 1\n') == 'sketch3d1_2'
        assert M.variable_for('3D path', '') == 'sketch3d_3d_path'
        two = SOURCE + BLOCK + 'print(sketch3d1_lines)\n'
        spec = M.Sketch3DSpec('Path', M.SPLINE, (
            (0.0, 0.0, 0.0), (10.0, 5.0, 0.0), (20.0, 0.0, 10.0)), ())
        edit = M.apply_sketch_3d(two, spec, check=False)
        assert edit.text == two + SPLINE_BLOCK, edit.text
        assert edit.call_line == len(two.splitlines()) + 1

    def test_kernel_copy_is_plain(self):
        assert M.plain_copy(ValueError(
            "3D sketch 'S' has not converged (status=X); cannot build a "
            "sweep path.")) == M.NOT_SOLVED
        assert M.plain_copy(ValueError(
            "sk3.spline 'S0' has coincident consecutive points.")) == (
            M.SAME_PLACE_KERNEL)
        assert M.plain_copy(ValueError(
            "sk3.line 'L0' is a zero-length line.")) == M.SAME_PLACE_KERNEL
        part = _ns(SOURCE)
        spec, error = M.validate_sketch_3d(
            'Sketch3D1', M.LINES, SEED_ROWS, ('X', 'Z'))
        assert error == '' and M.preflight_sketch_3d(part, spec) == ''
        assert M.preflight_sketch_3d(None, spec) == M.NEED_RUN
        assert [f.kind for f in part._features].count('sketch_3d') == 0


# -- seed / live -------------------------------------------------------------

class TestSeed:
    def test_non_first_reference_picks_seed_points(self, window, qapp):
        _load(window, qapp)
        dialog = _open(window, qapp, picks=('Box.top', 'RP2', 'RP1'))
        try:
            assert dialog.point_texts() == (('10', '10', '0'),
                                            ('10', '10', '20'))
            assert dialog.lock_values() == ('',)
            assert dialog._picked_label.text() == (
                'RP2, RP1\n'
                'Ignored: Box.top (only picked reference points become '
                'points).')
            assert dialog._ok.isEnabled(), dialog._note.text()
            assert dialog._note.text().endswith('\n' + D.COPIED)
        finally:
            _teardown(dialog)

    def test_one_pick_and_no_pick(self, window, qapp):
        _load(window, qapp)
        dialog = _open(window, qapp, picks=('RP1',))
        try:
            assert dialog.point_texts() == (('10', '10', '20'),
                                            ('30', '10', '20'))
            assert dialog.lock_values() == ('X',)
        finally:
            _teardown(dialog)
        dialog = _open(window, qapp)
        try:
            assert dialog._name.text() == 'Sketch3D1'
            assert dialog.point_texts() == SEED_ROWS
            assert dialog.lock_values() == ('X', 'Z')
            assert dialog._picked_label.text() == D.NONE_PICKED
            assert dialog._note.text() == (
                'Adds 3D sketch Sketch3D1: 3 points joined by 2 lines, 2 '
                'locked along an axis.\n' + D.NOT_DRAWN)
        finally:
            _teardown(dialog)


class TestLive:
    def test_every_refusal_keeps_ok_off(self, window, qapp):
        _load(window, qapp)
        dialog = _open(window, qapp)
        try:
            assert dialog._ok.isEnabled(), dialog._note.text()
            for case, text in LIVE_REFUSALS:
                _set_case(dialog, qapp, case)
                assert dialog._note.text() == text, case
                assert not dialog._ok.isEnabled()
                _plain(dialog._note.text())
                _set_case(dialog, qapp, {})
                assert dialog._ok.isEnabled(), dialog._note.text()
        finally:
            _teardown(dialog)

    def test_kernel_refusal_keeps_ok_off(self, window, qapp, monkeypatch):
        _load(window, qapp)
        calls = []
        monkeypatch.setattr(D, 'preflight_sketch_3d',
                            lambda *a: calls.append(a) or M.NOT_SOLVED)
        dialog = _open(window, qapp)
        try:
            assert dialog._note.text() == M.NOT_SOLVED
            assert not dialog._ok.isEnabled()
            n = len(calls)
            dialog._name.setText('Sketch3D1')
            assert len(calls) == n  # cached per spec
        finally:
            _teardown(dialog)

    def test_type_switch_and_rows(self, window, qapp):
        _load(window, qapp)
        dialog = _open(window, qapp)
        try:
            locks = [combo for _f, combo in dialog._rows]
            assert [c.isVisible() for c in locks] == [False, True, True]
            dialog._kind.setCurrentIndex(dialog._kind.findData(M.SPLINE))
            _settle(qapp, 4)
            assert not any(c.isVisible() for c in locks)
            assert not dialog._lock_head.isVisible()
            assert dialog._note.text() == (
                'Adds 3D sketch Sketch3D1: one spline through 3 points.\n'
                + D.NOT_DRAWN)
            dialog._kind.setCurrentIndex(dialog._kind.findData(M.LINES))
            dialog.add_point()
            assert dialog.point_texts()[-1] == ('20', '0', '40')
            assert dialog.lock_values() == ('X', 'Z', 'Z')
            dialog.remove_point()
            dialog.remove_point()
            dialog.remove_point()
            assert dialog.point_texts() == (('0', '0', '0'),)
            assert not dialog._remove.isEnabled()
            assert dialog._note.text() == M.TOO_FEW_LINES
        finally:
            _teardown(dialog)

    def test_remove_clicks_focused_row(self, window, qapp):
        _load(window, qapp)
        dialog = _open(window, qapp)
        try:
            assert dialog.point_texts() == SEED_ROWS
            dialog._rows[1][0][0].setFocus()
            _settle(qapp, 4)
            QTest.mouseClick(dialog._remove, Qt.MouseButton.LeftButton)
            _settle(qapp, 4)
            assert dialog.point_texts() == (
                ('0', '0', '0'), ('20', '0', '20'))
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
            assert text == before.rstrip('\n') + '\n' + BLOCK, text
            node = window._last_part._features[-1]
            assert (node.kind, node.name) == ('sketch_3d', 'Sketch3D1')
            sk3 = node.params['sketch']
            assert sk3.n_constraints == 2
            flat = [c for xyz in sk3.path_points_si() for c in xyz]
            assert flat == pytest.approx(
                [0.0, 0.0, 0.0, 0.02, 0.0, 0.0, 0.02, 0.0, 0.02], abs=1e-12)
            window._undo()
            _settle(qapp, 8)
            assert window._editor.text() == before
        finally:
            _teardown(dialog)

    def test_ok_spline(self, window, qapp):
        _load(window, qapp)
        before = window._editor.text()
        dialog = _open(window, qapp)
        try:
            _set_case(dialog, qapp, dict(
                name='Path', kind=M.SPLINE,
                rows=(('0', '0', '0'), ('10', '5', '0'), ('20', '0', '10'))))
            assert dialog._ok.isEnabled(), dialog._note.text()
            dialog._ok.click()
            _settle(qapp, 8)
            assert window._editor.text() == (
                before.rstrip('\n') + '\n' + SPLINE_BLOCK)
            sk3 = window._last_part._features[-1].params['sketch']
            assert len(sk3.path_points_si()) == 3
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
        dialog = _open(window, qapp)
        try:
            texts = [lb.text() for lb in dialog.findChildren(QLabel)
                     if lb.buddy() is not None]
            texts += [b.text() for b in dialog.findChildren(QPushButton)]
            keys = [QKeySequence.mnemonic(t).toString() for t in texts]
            keys = [k for k in keys if k]
            assert len(keys) >= 5 and len(keys) == len(set(keys)), texts
        finally:
            _teardown(dialog)


# -- typography / on-screen ----------------------------------------------------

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

    fresh_13, fresh_26 = fresh('13px'), fresh('26px')
    _chrome(qapp, '13px')
    dialog = _open(window, qapp)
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
        _assert_no_sideways_scroll(dialog)
        if live_grow:
            available = dialog.screen().availableGeometry()
            frame = dialog.frameGeometry()
            margin = max(0, min(60, available.height() - frame.height() - 40))
            dialog.move(dialog.x(), dialog.y() - margin)
            _settle(qapp, 4)
            bottom = dialog.frameGeometry().bottom()
            ok_y = dialog._ok.mapToGlobal(dialog._ok.rect().topLeft()).y()
            _set_case(dialog, qapp, LIVE_REFUSALS[6][0])
            assert dialog._note.text() == LIVE_REFUSALS[6][1]
            assert not dialog._ok.isEnabled()
            assert dialog.frameGeometry().bottom() == bottom
            assert dialog._ok.mapToGlobal(
                dialog._ok.rect().topLeft()).y() == ok_y
            _assert_on_screen(dialog)
            _assert_buttons_clear(dialog)
            _assert_note_reaches_hfw(dialog)
            dialog.add_point()
            _settle(qapp, 6)
            assert dialog.frameGeometry().bottom() == bottom
            _assert_on_screen(dialog)
            _assert_buttons_clear(dialog)
            return
        long_note = ' '.join([M.NOT_SOLVED] * 12)
        for text in every_refusal() + (long_note,):
            _park_bottom(dialog, qapp)
            dialog.set_status(text)
            _settle(qapp, 6)
            _assert_on_screen(dialog)
            _assert_note_reaches_hfw(dialog)
            _assert_buttons_clear(dialog)
        _park_bottom(dialog, qapp)
        dialog.add_point()
        _settle(qapp, 6)
        _assert_on_screen(dialog)
        _assert_buttons_clear(dialog)
    finally:
        _teardown(dialog)
        _chrome(qapp, '13px')


def _on_533_15(window, qapp, monkeypatch, font_spec):
    monkeypatch.setattr(
        QScreen, 'availableGeometry', lambda self: QRect(0, 0, 533, 533))
    _load(window, qapp)
    _chrome(qapp, font_spec)
    dialog = _open(window, qapp)
    try:
        _settle(qapp, 8)
        _park_bottom_right(dialog, qapp)
        assert len(dialog._rows) == 3
        _assert_three_complete_rows(dialog)
        long_note = ' '.join([M.NOT_SOLVED] * 12)
        dialog.set_status(long_note)
        _settle(qapp, 6)
        _park_bottom_right(dialog, qapp)
        _assert_three_complete_rows(dialog)
        _assert_note_inside_frame(dialog)
        _assert_buttons_clear(dialog)
        _assert_on_screen(dialog)
        while len(dialog._rows) < 15:
            dialog.add_point()
            _settle(qapp, 8)
            _assert_last_row_in_viewport(dialog)
        _park_bottom_right(dialog, qapp)
        assert int(dialog.minimumSizeHint().height()) <= 533, (
            dialog.minimumSizeHint().height(), font_spec, _dpi())
        _assert_three_complete_rows(dialog)
        dialog.set_status(long_note)
        _settle(qapp, 6)
        _park_bottom_right(dialog, qapp)
        _assert_three_complete_rows(dialog)
        _assert_note_inside_frame(dialog)
        _assert_note_reaches_hfw(dialog)
        _assert_buttons_clear(dialog)
        _assert_on_screen(dialog)
        _assert_no_sideways_scroll(dialog)
    finally:
        _teardown(dialog)
        _chrome(qapp, '13px')


def _on_533_15_mouse_remove(window, qapp, monkeypatch, font_spec):
    monkeypatch.setattr(
        QScreen, 'availableGeometry', lambda self: QRect(0, 0, 533, 533))
    _load(window, qapp)
    _chrome(qapp, font_spec)
    dialog = _open(window, qapp)
    try:
        _settle(qapp, 8)
        while len(dialog._rows) < 15:
            dialog.add_point()
        _settle(qapp, 8)
        _park_bottom_right(dialog, qapp)
        _settle(qapp, 6)
        sc = dialog._grid_scroll
        row_h = dialog._rows[0][0][0].height()
        vp = sc.viewport().height()
        vmax = sc.verticalScrollBar().maximum()
        last = dialog._rows[-1][0][0]
        top = last.mapTo(sc.viewport(), last.rect().topLeft()).y()
        assert vp >= row_h, (vp, row_h, font_spec, _dpi())
        assert vmax > 0
        assert 0 <= top <= vp - row_h + 2, (top, vp, row_h)
        _assert_buttons_clear(dialog)
        _assert_on_screen(dialog)
        dialog._rows[4][0][0].setFocus()
        _settle(qapp, 4)
        want = dialog.point_texts()[:4] + dialog.point_texts()[5:]
        QTest.mouseClick(dialog._remove, Qt.MouseButton.LeftButton)
        _settle(qapp, 8)
        assert dialog.point_texts() == want
        _assert_buttons_clear(dialog)
        _assert_on_screen(dialog)
        _assert_note_inside_frame(dialog)
        _assert_no_sideways_scroll(dialog)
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

    @pytest.mark.parametrize('font_spec', ['13px', '14pt', '26px'])
    @pytest.mark.parametrize('dpi', [96, 144])
    def test_533_15_points(self, window, qapp, monkeypatch, request,
                           font_spec, dpi):
        if _dpi() != dpi:
            _relaunch(request.node.nodeid, dpi=dpi)
            return
        _on_533_15(window, qapp, monkeypatch, font_spec)

    @pytest.mark.parametrize('font_spec', ['13px', '26px'])
    @pytest.mark.parametrize('dpi', [96, 144])
    def test_533_15_mouse_remove(self, window, qapp, monkeypatch, request,
                                 font_spec, dpi):
        if _dpi() != dpi:
            _relaunch(request.node.nodeid, dpi=dpi)
            return
        _on_533_15_mouse_remove(window, qapp, monkeypatch, font_spec)
