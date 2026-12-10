"""
tests/test_ui_l39_sketch_pattern.py
===================================
Ctrl+K Linear Sketch Pattern… / Polar Sketch Pattern… — typed forms
over the shipped ``linear_pattern_entities`` /
``circular_pattern_entities`` API (no API change).

Pins: two commands on one backend; a lone construction line beside
other picks is the linear direction; a lone point beside other picks
is the polar centre; Skip copies / Reverse / 2–100 count; plain live
refusals keep OK off; a live ghost on the sketch overlay preview
layer; one undo step; Cancel / Esc write nothing; unique mnemonics;
13 -> 26 -> 13 px live == fresh on box and DejaVu fonts; DPI 144 /
533x533 note-clip and live-grow cells.

Real KenformaMainWindow at 1400x900 (no GL). DPI 144 and DejaVu-only
cells relaunch this file's own node in a subprocess
(``L39_318_CHILD``). No display marker. No widget grabs.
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
    QApplication, QCheckBox, QDialog, QDialogButtonBox, QLabel, QWidget,
)

from kenforma.ui.mainwindow import KenformaMainWindow  # noqa: E402
from ._ui_window import closing, without_gl  # noqa: E402

try:
    from kenforma.ui.product_sketch_pattern import (  # noqa: E402
        ASSEMBLY_REFUSAL,
        AXIS_X,
        CIRCULAR,
        COUNT_MAX,
        KERNEL_PLAIN,
        KEY_CIRCULAR,
        KEY_LINEAR,
        LINEAR,
        LINEAR_KEYWORDS,
        CIRCULAR_KEYWORDS,
        NEED_COUNT,
        NEGATIVE_SPACING,
        NO_SKETCH,
        NOTHING_SELECTED,
        ORIGIN,
        REVERSE_LABEL,
        SKIP_ALL,
        SKIP_BAD,
        SKIP_RANGE,
        SKIP_TWICE,
        STALE,
        TITLE_CIRCULAR,
        TITLE_LINEAR,
        ZERO_SPACING,
        ANGLE_RANGE,
        NEED_ANGLE,
        bind_circular,
        bind_linear,
        circular_readback,
        linear_readback,
        parse_count,
        parse_skip,
        parse_spacing,
        refusal_strings,
        sketch_command_enabled,
        sketch_disabled_reason,
    )
    from kenforma.ui.product_sketch_pattern_dialog import (  # noqa: E402
        open_sketch_pattern,
    )
    _API = True
except ImportError:
    _API = False

REPO = Path(__file__).resolve().parents[1]
DIALOG = 'kenforma.ui.product_sketch_pattern_dialog'
CMD_MODULE = 'kenforma.ui.product_commands.cmd_74_sketch_pattern'
CHILD = 'L39_318_CHILD'

NAMED = """\
from kenforma.units import mm
from kenforma.part import Part

part = Part(name='plate')

@part.sketch(part.XY_plane)
def sketch(sk):
    A = sk.point(0.0 * mm, 0.0 * mm, name='A')
    B = sk.point(10.0 * mm, 0.0 * mm, name='B')
    L1 = sk.line(A, B)
    O = sk.point(0.0 * mm, 20.0 * mm, name='O')
    C1 = sk.circle(O, 3.0 * mm)
    P = sk.point(50.0 * mm, 0.0 * mm, name='P')
    Q = sk.point(50.0 * mm, 10.0 * mm, name='Q')
    L2 = sk.line(P, Q)
    CL = sk.construction(L2)
    return sk
"""

INCH = NAMED.replace(
    'from kenforma.units import mm', 'from kenforma.units import inch'
).replace(' * mm', ' * inch')

DEJAVU_CONF = """\
<?xml version="1.0"?>
<!DOCTYPE fontconfig SYSTEM "urn:fontconfig:fonts.dtd">
<fontconfig>
  <dir>/usr/share/fonts/truetype/dejavu</dir>
  <cachedir>/tmp/fc-dejavu-only-l39-318</cachedir>
</fontconfig>
"""


def _require_api():
    assert _API, 'Linear / Polar Sketch Pattern… are missing on this pin'


def _plain(text: str) -> None:
    body = text or ''
    for bad in ('sk.', 'SketchTransformError', 'linear_pattern_entities',
                'circular_pattern_entities', 'Execution error:', 'Traceback'):
        assert bad not in body, body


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
        conf = Path('/tmp/l39-318-dejavu.conf')
        conf.write_text(DEJAVU_CONF, encoding='utf-8')
        Path('/tmp/fc-dejavu-only-l39-318').mkdir(parents=True, exist_ok=True)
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
    # A skipped child also exits 0; the pin must really have run.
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
    real = window._apply_text_source_edit

    def wrapped(*a, **k):
        writes.append(a)
        return real(*a, **k)

    window._apply_text_source_edit = wrapped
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
    r = _mapped_rect(scroll, dialog)
    assert box_r.intersected(r).isEmpty(), (box_r.getRect(), r.getRect())
    for field in (dialog._count, dialog._reference):
        f = _mapped_rect(field, dialog)
        assert box_r.intersected(f).isEmpty(), (box_r.getRect(), f.getRect())


def _assert_frame_and_buttons_on_screen(dialog):
    available = dialog.screen().availableGeometry()
    assert available.contains(dialog.frameGeometry()), (
        dialog.frameGeometry().getRect(), available.getRect())
    for widget in (dialog._ok, dialog._cancel):
        corner = widget.mapToGlobal(widget.rect().topLeft())
        assert available.contains(QRect(corner, widget.size()))
        assert widget.isVisible()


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
    settings_file = tmp_path / 'l39-sketch-pattern.ini'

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


def _sit(window, qapp, source=NAMED) -> dict:
    window._editor.setText(source)
    window._sketch_on_standard('xy')
    _settle(qapp, 6)
    assert window._viewport.sketch_plane is not None
    by = {}
    for entity in window._viewport._overlay_entities:
        name = str(getattr(entity, 'name', '') or '')
        if name:
            by.setdefault(name, entity)
    return by


def _pick(window, by, *names):
    window._viewport.set_selected_overlay_lines(tuple(by[n] for n in names))


def _open(window, qapp, kind=LINEAR if _API else 'linear'):
    _require_api()
    dialog = open_sketch_pattern(window, kind)
    assert dialog is not None
    _settle(qapp, 6)
    return dialog


def _type(dialog, qapp, field, text):
    field.setText(text)
    _settle(qapp, 4)


def _call_line(text: str, fn: str) -> str:
    lines = [ln.strip() for ln in text.splitlines() if ln.strip().startswith(fn)]
    assert len(lines) == 1, lines
    return lines[0]


def _install_overlay(window, monkeypatch):
    """A real SketchOverlay behind the GL-less viewport (no GL context)."""
    from kenforma.ui.sketch_overlay import SketchOverlay

    gl = QWidget()
    gl._overlay = SketchOverlay()
    monkeypatch.setattr(window._viewport, '_gl_widget', gl, raising=False)
    window._l39_318_gl = gl
    return gl._overlay


# ── literals / parsing (no window) ───────────────────────────────────────

class TestLiterals:
    def test_titles_keys_and_copy(self):
        _require_api()
        assert (KEY_LINEAR, KEY_CIRCULAR) == (
            'sketch_linear_pattern', 'sketch_circular_pattern')
        assert (TITLE_LINEAR, TITLE_CIRCULAR) == (
            'Linear Sketch Pattern…', 'Polar Sketch Pattern…')
        assert COUNT_MAX == 100
        assert '100' in NEED_COUNT
        assert 'Reverse direction' in NEGATIVE_SPACING
        assert REVERSE_LABEL.replace('&', '') == 'Reverse direction'
        for words in LINEAR_KEYWORDS + CIRCULAR_KEYWORDS:
            assert words not in ('linear pattern', 'circular pattern')
        for text in refusal_strings():
            _plain(text)

    def test_count_cap_and_spacing(self):
        _require_api()
        assert parse_count('100') == (100, '')
        assert parse_count('2') == (2, '')
        for bad in ('1', '101', '0', '', '2.5', '-3', 'ten'):
            assert parse_count(bad) == (None, NEED_COUNT), bad
        assert parse_spacing('10', 'mm') == (pytest.approx(0.01), '')
        assert parse_spacing('-10', 'mm') == (None, NEGATIVE_SPACING)
        assert parse_spacing('0', 'mm') == (None, ZERO_SPACING)
        for bad in ('', 'abc', 'nan', 'inf'):
            assert parse_spacing(bad, 'mm')[0] is None, bad

    def test_skip_parse_and_readback(self):
        _require_api()
        assert parse_skip('', 6) == ((), '')
        assert parse_skip('  ', 6) == ((), '')
        assert parse_skip('5, 2', 6) == ((2, 5), '')
        assert parse_skip('2 5;3', 6) == ((2, 3, 5), '')
        assert parse_skip('0', 6) == (None, SKIP_RANGE.format(n=0, last=5))
        assert parse_skip('6', 6) == (None, SKIP_RANGE.format(n=6, last=5))
        assert parse_skip('2, 2', 6) == (None, SKIP_TWICE.format(n=2))
        for bad in ('a', '2.5', '-1', '2,,x'):
            assert parse_skip(bad, 6) == (None, SKIP_BAD), bad
        assert parse_skip('1,2,3,4,5', 6) == (None, SKIP_ALL)
        assert linear_readback(6, (2, 5)) == 'Makes copies 1, 3, 4 (3 of 5).'
        assert linear_readback(6) == 'Makes copies 1–5 (5 of 5).'
        assert linear_readback(2) == 'Makes copy 1 (1 of 1).'
        assert linear_readback(8, (4,)) == 'Makes copies 1–3, 5–7 (6 of 7).'
        assert circular_readback(4, 360.0) == 'Makes 3 copies, one every 90°.'
        assert circular_readback(5, 90.0) == (
            'Makes 4 copies, 22.5° apart, the last at 90°.')


# ── discovery / gates ────────────────────────────────────────────────────

class TestDiscovery:
    def test_two_rows_one_module(self):
        _require_api()
        found = {cmd.spec.key: cmd for cmd in _discovered()}
        for key, title in ((KEY_LINEAR, TITLE_LINEAR),
                           (KEY_CIRCULAR, TITLE_CIRCULAR)):
            assert key in found, f'{title} is missing on this pin'
            spec = found[key].spec
            assert spec.title == title
            assert spec.group == 'Sketch'
            assert spec.contexts == frozenset(('part',))
            assert found[key].origin.endswith('.cmd_74_sketch_pattern')

    def test_palette_top1_and_no_bare_claim(self):
        _require_api()
        specs = [row.spec for row in _discovered()] + list(COMMAND_REGISTRY)
        for query, title in (
                ('linear sketch pattern', TITLE_LINEAR),
                ('circular sketch pattern', TITLE_CIRCULAR),
                ('polar sketch pattern', TITLE_CIRCULAR)):
            rows = filter_commands(query, specs)
            assert rows and rows[0].title == title, (query, rows[:3])
        component_linear = 'Component Linear Pattern…'
        component_circular = 'Component Circular Pattern…'
        # Palette parity with main (Lead 2, 20:44 CT): the circular row is
        # titled 'Polar Sketch Pattern…' so 'pat' stays on 'Hour path'
        # (p3970/p3971) and every query below keeps main's top-1. A later
        # title change that steals one of these fails here.
        for query, title in (
                ('pat', 'Hour path'),
                ('pattern', component_linear),
                ('patt', component_linear),
                ('circular', component_circular),
                ('linear pattern', component_linear),
                ('circular pattern', component_circular),
                ('polar pattern', component_circular),
                ('linear', component_linear),
                ('polar', component_circular),
                ('array', component_linear),
                ('repeat', component_linear)):
            titles = [row.title for row in filter_commands(query, specs)]
            assert titles and titles[0] == title, (query, titles[:3])
        for query in ('linear pattern', 'circular pattern', 'polar pattern'):
            titles = [row.title for row in filter_commands(query, specs)]
            assert TITLE_LINEAR not in titles, (query, titles)
            assert TITLE_CIRCULAR not in titles, (query, titles)
        titles = [row.title for row in filter_commands('sketch pattern', specs)]
        assert set(titles[:2]) == {TITLE_LINEAR, TITLE_CIRCULAR}, titles

    def test_disabled_until_sketch(self, window, qapp):
        _require_api()
        window._editor.setText(NAMED)
        _settle(qapp)
        found = {cmd.spec.key: cmd for cmd in _discovered()}
        for key in (KEY_LINEAR, KEY_CIRCULAR):
            assert found[key].disabled_reason(window) == NO_SKETCH
            assert found[key].spec.enabled(window) is False
        writes = _count_writes(window)
        assert open_sketch_pattern(window, LINEAR) is None
        assert writes == []
        _sit(window, qapp)
        for key in (KEY_LINEAR, KEY_CIRCULAR):
            assert found[key].disabled_reason(window) == ''
            assert found[key].spec.enabled(window) is True
        asm = SimpleNamespace(
            _mate_result=SimpleNamespace(assembly=object()),
            _viewport=SimpleNamespace(sketch_plane=object()))
        assert sketch_disabled_reason(asm) == ASSEMBLY_REFUSAL
        assert sketch_command_enabled(asm) is False


class TestImportHygiene:
    def test_subprocess_import_leaves_dialog_and_qtwidgets_out(self):
        _require_api()
        script = (
            'import sys\n'
            f'import {CMD_MODULE} as cmd\n'
            f'assert {DIALOG!r} not in sys.modules\n'
            "assert 'PyQt6.QtWidgets' not in sys.modules\n"
            'rows = cmd.PRODUCT_COMMANDS\n'
            'assert len(rows) == 2\n'
            f'assert {DIALOG!r} not in sys.modules\n'
            'print("ok")\n'
        )
        proc = subprocess.run(
            [sys.executable, '-c', script], check=False,
            capture_output=True, text=True, cwd=str(REPO))
        assert proc.returncode == 0, proc.stdout + proc.stderr
        assert proc.stdout.strip() == 'ok'

    def test_bind_does_not_import_dialog(self):
        _require_api()
        saved = sys.modules.pop(DIALOG, None)
        try:
            assert callable(bind_linear(SimpleNamespace()))
            assert callable(bind_circular(SimpleNamespace()))
            assert DIALOG not in sys.modules
        finally:
            if saved is not None:
                sys.modules[DIALOG] = saved


# ── preselect (ruling 1) ─────────────────────────────────────────────────

class TestPreselect:
    def test_lone_centerline_beside_others_is_the_direction(self, window, qapp):
        by = _sit(window, qapp)
        _pick(window, by, 'L1', 'C1', 'CL')
        dialog = _open(window, qapp)
        try:
            assert dialog.chosen() == 'CL'
            assert dialog._reference.currentIndex() >= 2   # not first
            assert 'construction' in dialog._reference.currentText()
            assert dialog._entities.text() == 'L1, C1'
            writes = _count_writes(window)
            dialog._ok.click()
            _settle(qapp)
            assert len(writes) == 1
            assert _call_line(window._editor.text(), 'linear_pattern_entities') == (
                'linear_pattern_entities(sk, [L1, C1], CL, 3, 10.0 * mm)')
        finally:
            _teardown(dialog)

    def test_changing_the_direction_copies_the_centerline(self, window, qapp):
        by = _sit(window, qapp)
        _pick(window, by, 'L1', 'C1', 'CL')
        dialog = _open(window, qapp)
        try:
            dialog._reference.setCurrentIndex(
                dialog._reference.findData(AXIS_X))
            _settle(qapp)
            assert dialog._entities.text() == 'L1, C1, L2'  # the written name (#4334 UI r767_ LOW)
            dialog._ok.click()
            _settle(qapp)
            assert _call_line(window._editor.text(), 'linear_pattern_entities') == (
                'linear_pattern_entities(sk, [L1, C1, L2], (1, 0), 3, 10.0 * mm)')
        finally:
            _teardown(dialog)

    def test_only_centerlines_are_the_copies(self, window, qapp):
        by = _sit(window, qapp)
        _pick(window, by, 'CL')
        dialog = _open(window, qapp)
        try:
            assert dialog.chosen() == AXIS_X
            assert dialog._entities.text() == 'L2'  # the written name (#4334 UI r767_ LOW)
            assert dialog._ok.isEnabled()
        finally:
            _teardown(dialog)

    def test_lone_point_beside_others_is_the_centre(self, window, qapp):
        by = _sit(window, qapp)
        _pick(window, by, 'L1', 'P')
        dialog = _open(window, qapp, CIRCULAR)
        try:
            assert dialog.chosen() == 'P'
            assert dialog._reference.currentIndex() >= 1   # not first
            assert dialog._entities.text() == 'L1'
            dialog._reference.setCurrentIndex(dialog._reference.findData(ORIGIN))
            _settle(qapp)
            assert dialog._entities.text() == 'L1, P'
        finally:
            _teardown(dialog)

    def test_only_points_are_the_copies(self, window, qapp):
        by = _sit(window, qapp)
        _pick(window, by, 'A', 'B')
        dialog = _open(window, qapp, CIRCULAR)
        try:
            assert dialog.chosen() == ORIGIN
            assert dialog._entities.text() == 'A, B'
        finally:
            _teardown(dialog)

    def test_a_lone_point_alone_is_the_copy(self, window, qapp):
        by = _sit(window, qapp)
        _pick(window, by, 'Q')
        dialog = _open(window, qapp, CIRCULAR)
        try:
            assert dialog.chosen() == ORIGIN
            assert dialog._entities.text() == 'Q'
            assert dialog._ok.isEnabled()
            writes = _count_writes(window)
            dialog._ok.click()
            _settle(qapp)
            assert len(writes) == 1
            assert _call_line(
                window._editor.text(), 'circular_pattern_entities') == (
                'circular_pattern_entities(sk, [Q], sk.origin, 4, '
                '360.0 * degree)')
        finally:
            _teardown(dialog)

    def test_nothing_selected_keeps_ok_off(self, window, qapp):
        _sit(window, qapp)
        window._viewport.set_selected_overlay_lines(())
        dialog = _open(window, qapp)
        try:
            assert dialog._error == NOTHING_SELECTED
            assert not dialog._ok.isEnabled()
        finally:
            _teardown(dialog)


# ── linear: skip, cap, reverse, write ────────────────────────────────────

class TestLinear:
    def test_skip_readback_and_write(self, window, qapp):
        by = _sit(window, qapp)
        _pick(window, by, 'L1')
        dialog = _open(window, qapp)
        try:
            _type(dialog, qapp, dialog._count, '6')
            _type(dialog, qapp, dialog._skip, '2, 5')
            assert dialog._note.text() == 'Makes copies 1, 3, 4 (3 of 5).'
            assert dialog._error == ''
            assert dialog._ok.isEnabled()
            writes = _count_writes(window)
            dialog._ok.click()
            _settle(qapp)
            assert len(writes) == 1
            assert _call_line(window._editor.text(), 'linear_pattern_entities') == (
                'linear_pattern_entities(sk, [L1], (1, 0), 6, 10.0 * mm, '
                'skip=(2, 5))')
        finally:
            _teardown(dialog)

    @pytest.mark.parametrize('typed,note', [
        ('9', 'There is no copy 9; the copies are numbered 1 to 5.'),
        ('0', 'There is no copy 0; the copies are numbered 1 to 5.'),
        ('3, 3', 'Copy 3 is listed twice in Skip copies.'),
        ('two', 'Skip copies takes copy numbers separated by commas, like 2, 5.'),
        ('1 2 3 4 5', 'Every copy is skipped; leave at least one.'),
    ])
    def test_skip_refusals_keep_ok_off(self, window, qapp, typed, note):
        by = _sit(window, qapp)
        _pick(window, by, 'L1')
        dialog = _open(window, qapp)
        try:
            _type(dialog, qapp, dialog._count, '6')
            _type(dialog, qapp, dialog._skip, typed)
            assert dialog._error == note
            assert not dialog._ok.isEnabled()
            _type(dialog, qapp, dialog._skip, '')
            assert dialog._note.text() == 'Makes copies 1–5 (5 of 5).'
            assert dialog._ok.isEnabled()
        finally:
            _teardown(dialog)

    def test_count_cap_named(self, window, qapp):
        by = _sit(window, qapp)
        _pick(window, by, 'L1')
        dialog = _open(window, qapp)
        try:
            _type(dialog, qapp, dialog._count, '101')
            assert dialog._error == NEED_COUNT and '100' in dialog._error
            assert not dialog._ok.isEnabled()
            _type(dialog, qapp, dialog._count, '100')
            assert dialog._note.text() == 'Makes copies 1–99 (99 of 99).'
            assert dialog._ok.isEnabled()
        finally:
            _teardown(dialog)

    def test_negative_spacing_points_at_reverse(self, window, qapp):
        by = _sit(window, qapp)
        _pick(window, by, 'L1')
        writes = _count_writes(window)
        dialog = _open(window, qapp)
        try:
            _type(dialog, qapp, dialog._spacing, '-10')
            assert dialog._error == NEGATIVE_SPACING
            assert not dialog._ok.isEnabled()
            dialog._ok.click()
            _settle(qapp)
            assert writes == []
        finally:
            _teardown(dialog)

    def test_reverse_writes_negative_spacing_and_flips_ghost(
            self, window, qapp, monkeypatch):
        by = _sit(window, qapp)
        overlay = _install_overlay(window, monkeypatch)
        _pick(window, by, 'L1')
        dialog = _open(window, qapp)
        try:
            ahead = overlay.linked_preview
            assert ahead and min(x for c in ahead for x, _y in c) >= 0.0
            dialog._reverse.setChecked(True)
            _settle(qapp)
            back = overlay.linked_preview
            assert back and min(x for c in back for x, _y in c) < 0.0
            assert dialog._ok.isEnabled()
            dialog._ok.click()
            _settle(qapp)
            assert _call_line(window._editor.text(), 'linear_pattern_entities') == (
                'linear_pattern_entities(sk, [L1], (1, 0), 3, -10.0 * mm)')
        finally:
            _teardown(dialog)
        assert overlay.linked_preview == ()

    def test_inch_file(self, window, qapp):
        by = _sit(window, qapp, INCH)
        _pick(window, by, 'L1')
        dialog = _open(window, qapp)
        try:
            assert dialog._spacing.text() == '0.5'
            label = [lb.text() for lb in dialog.findChildren(QLabel)
                     if lb.buddy() is dialog._spacing]
            assert label == ['&Spacing (in)']
            dialog._ok.click()
            _settle(qapp)
            assert _call_line(window._editor.text(), 'linear_pattern_entities') == (
                'linear_pattern_entities(sk, [L1], (1, 0), 3, 0.5 * inch)')
        finally:
            _teardown(dialog)

    def test_stale_file_refused_on_ok(self, window, qapp):
        by = _sit(window, qapp)
        _pick(window, by, 'L1')
        dialog = _open(window, qapp)
        try:
            assert dialog._ok.isEnabled()
            changed = window._editor.text() + '\n# edited\n'
            window._editor.setText(changed)
            _settle(qapp)
            writes = _count_writes(window)
            dialog._ok.click()
            _settle(qapp)
            assert writes == []
            assert window._editor.text() == changed
            assert dialog._error == STALE.format(title='Linear Sketch Pattern')
            assert dialog.isVisible()
        finally:
            _teardown(dialog)


# ── circular ─────────────────────────────────────────────────────────────

class TestCircular:
    def test_readback_and_write(self, window, qapp):
        by = _sit(window, qapp)
        _pick(window, by, 'L1', 'P')
        dialog = _open(window, qapp, CIRCULAR)
        try:
            assert dialog._note.text() == 'Makes 3 copies, one every 90°.'
            writes = _count_writes(window)
            dialog._ok.click()
            _settle(qapp)
            assert len(writes) == 1
            text = window._editor.text()
            assert _call_line(text, 'circular_pattern_entities') == (
                'circular_pattern_entities(sk, [L1], P, 4, 360.0 * degree)')
            assert 'import circular_pattern_entities' in text
        finally:
            _teardown(dialog)

    def test_kernel_coincident_refusal_is_plain(self, window, qapp):
        by = _sit(window, qapp)
        _pick(window, by, 'C1', 'O')
        dialog = _open(window, qapp, CIRCULAR)
        try:
            assert dialog.chosen() == 'O'
            assert dialog._error == KERNEL_PLAIN['coincident_copy']
            _plain(dialog._error)
            assert not dialog._ok.isEnabled()
        finally:
            _teardown(dialog)

    @pytest.mark.parametrize('typed', ['0', '400', 'nan', ''])
    def test_angle_refusals(self, window, qapp, typed):
        by = _sit(window, qapp)
        _pick(window, by, 'L1', 'P')
        dialog = _open(window, qapp, CIRCULAR)
        try:
            _type(dialog, qapp, dialog._angle, typed)
            assert dialog._error
            assert dialog._error in (ANGLE_RANGE, NEED_ANGLE)
            assert not dialog._ok.isEnabled()
        finally:
            _teardown(dialog)


# ── cancel / mnemonics / first show ──────────────────────────────────────

class TestCancel:
    @pytest.mark.parametrize('how', ['click', 'escape'])
    def test_cancel_writes_nothing_and_clears_ghost(
            self, window, qapp, monkeypatch, how):
        by = _sit(window, qapp)
        overlay = _install_overlay(window, monkeypatch)
        _pick(window, by, 'L1', 'C1')
        before = window._editor.text()
        writes = _count_writes(window)
        dialog = _open(window, qapp)
        try:
            assert overlay.linked_preview
            if how == 'click':
                dialog._cancel.click()
            else:
                QTest.keyClick(dialog, Qt.Key.Key_Escape)
            _settle(qapp)
            assert window._editor.text() == before
            assert writes == []
            assert overlay.linked_preview == ()
        finally:
            _teardown(dialog)


class TestMnemonics:
    @pytest.mark.parametrize('kind', ['linear', 'circular'])
    def test_unique(self, window, qapp, kind):
        by = _sit(window, qapp)
        _pick(window, by, 'L1')
        dialog = _open(window, qapp, kind)
        try:
            texts = [lb.text() for lb in dialog.findChildren(QLabel)
                     if lb.buddy() is not None]
            texts += [cb.text() for cb in dialog.findChildren(QCheckBox)]
            texts += [dialog._ok.text(), dialog._cancel.text()]
            keys = []
            for text in texts:
                seq = QKeySequence.mnemonic(text)
                if not seq.isEmpty():
                    keys.append(seq.toString())
            assert len(keys) >= (5 if kind == 'linear' else 3), texts
            assert len(keys) == len(set(keys)), texts
        finally:
            _teardown(dialog)


class TestFirstShow:
    def test_readback_does_not_overlap_buttons(self, window, qapp):
        by = _sit(window, qapp)
        _pick(window, by, 'L1')
        dialog = _open(window, qapp)
        try:
            _settle(qapp, 8)
            assert dialog._note.text()
            _assert_buttons_clear_of_body(dialog)
        finally:
            _teardown(dialog)


# ── typography / on-screen ───────────────────────────────────────────────

def _live_equals_fresh(window, qapp):
    by = _sit(window, qapp)
    _pick(window, by, 'L1', 'C1')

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
        _require_api()
        _live_equals_fresh(window, qapp)

    def test_live_13_26_13_dejavu(self, window, qapp, request):
        _require_api()
        if not _dejavu():
            _relaunch(request.node.nodeid, dpi=_process_dpi(), dejavu=True)
            return
        _live_equals_fresh(window, qapp)


def _on_533(window, qapp, monkeypatch, *, live_grow=False):
    monkeypatch.setattr(
        QScreen, 'availableGeometry', lambda self: QRect(0, 0, 533, 533))
    by = _sit(window, qapp)
    _pick(window, by, 'L1', 'C1')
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
            dialog._count.setText('100')
            dialog._skip.setText(', '.join(str(n) for n in range(2, 99, 2)))
            _settle(qapp, 8)
            assert dialog._note.text() == linear_readback(
                100, tuple(range(2, 99, 2)))
            _park_bottom(dialog, qapp)
            _assert_note_reaches_hfw(dialog)
            _assert_buttons_clear_of_body(dialog)
            _assert_frame_and_buttons_on_screen(dialog)
            assert dialog._ok.isEnabled()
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
        _require_api()
        if _process_dpi() != 144 or _dejavu():
            _relaunch(request.node.nodeid, dpi=144)
            return
        _on_533(window, qapp, monkeypatch, live_grow=False)

    def test_notes_stay_inside_available_dejavu(
            self, window, qapp, monkeypatch, request):
        _require_api()
        if _process_dpi() != 144 or not _dejavu():
            _relaunch(request.node.nodeid, dpi=144, dejavu=True)
            return
        _on_533(window, qapp, monkeypatch, live_grow=False)


class TestLiveGrow:
    def test_live_grow_box_dpi144(self, window, qapp, monkeypatch, request):
        _require_api()
        if _process_dpi() != 144 or _dejavu():
            _relaunch(request.node.nodeid, dpi=144)
            return
        _on_533(window, qapp, monkeypatch, live_grow=True)

    def test_live_grow_dejavu_dpi144(self, window, qapp, monkeypatch, request):
        _require_api()
        if _process_dpi() != 144 or not _dejavu():
            _relaunch(request.node.nodeid, dpi=144, dejavu=True)
            return
        _on_533(window, qapp, monkeypatch, live_grow=True)


class TestUnnamedPick:
    """r741_ pin: an unnamed pick is named, then copied (ghost == write)."""

    UNNAMED = NAMED.replace(
        '    CL = sk.construction(L2)\n',
        '    CL = sk.construction(L2)\n    sk.line(B, Q)\n')

    @pytest.mark.parametrize('with_named', [True, False])
    def test_unnamed_pick_is_named_and_copied(
            self, window, qapp, with_named):
        by = _sit(window, qapp, self.UNNAMED)
        bare = [e for e in window._viewport._overlay_entities
                if type(e).__name__ == 'OverlayLine'
                and not str(getattr(e, 'name', '') or '')]
        assert len(bare) == 1
        picks = ((by['L1'],) if with_named else ()) + (bare[0],)
        window._viewport.set_selected_overlay_lines(picks)
        dialog = _open(window, qapp)
        try:
            listed = 'L1, L2_2' if with_named else 'L2_2'
            assert dialog._entities.text() == listed
            assert dialog._ok.isEnabled()
            writes = _count_writes(window)
            dialog._ok.click()
            _settle(qapp)
            assert len(writes) == 1
            text = window._editor.text()
            assert 'L2_2 = sk.line(B, Q)' in text
            call_listed = '[L1, L2_2]' if with_named else '[L2_2]'
            assert _call_line(text, 'linear_pattern_entities') == (
                f'linear_pattern_entities(sk, {call_listed}, (1, 0), 3, 10.0 * mm)')
        finally:
            _teardown(dialog)


class TestRefusedPick:
    """#4334 UXC r768_ MED: a pick the write cannot name stays listed,
    the note says why in Pattern words, OK is off, nothing is written.

    Mutants this class kills (Planner r772_, each alone): R1
    _refresh_validity ignores refused (OK stays on); R2 copies_naming
    drops a refused pick from the labels; R3 emit_pattern returns the
    raw Construction refusal; R4 the note is always the one-pick form;
    R5 emit_pattern skips the refused check; O1 the origin label reads
    sk.origin; A1 an alias pick reads its alias name, not the written
    name.
    """

    PAREN = NAMED.replace(
        '    CL = sk.construction(L2)\n',
        '    CL = sk.construction(L2)\n    (sk.line(B, Q))\n')
    PAREN2 = NAMED.replace(
        '    CL = sk.construction(L2)\n',
        '    CL = sk.construction(L2)\n    (sk.line(B, Q))\n'
        '    (sk.line(A, Q))\n')

    @staticmethod
    def _bare(window):
        return [e for e in window._viewport._overlay_entities
                if type(e).__name__ == 'OverlayLine'
                and not str(getattr(e, 'name', '') or '')]

    @pytest.mark.parametrize('with_named', [True, False])
    def test_refused_pick_is_listed_and_ok_is_off(
            self, window, qapp, with_named):
        from kenforma.ui.picking import Refusal
        from kenforma.ui.product_sketch_pattern import UNNAMEABLE_ONE
        by = _sit(window, qapp, self.PAREN)
        bare = self._bare(window)
        assert len(bare) == 1
        picks = ((by['L1'],) if with_named else ()) + (bare[0],)
        window._viewport.set_selected_overlay_lines(picks)
        before = window._editor.text()
        dialog = _open(window, qapp)
        try:
            listed = 'L1, unnamed line' if with_named else 'unnamed line'
            assert dialog._entities.text() == listed
            want = UNNAMEABLE_ONE.format(
                kind='line', title=TITLE_LINEAR.rstrip('…'))
            assert want == (
                "One picked line can't be named automatically. Cancel, "
                'give it a name in the file, then run Linear Sketch '
                'Pattern again.')
            assert dialog._note.text() == want
            assert not dialog._ok.isEnabled()
            _plain(dialog._note.text())
            writes = _count_writes(window)
            _type(dialog, qapp, dialog._count, '5')
            assert not dialog._ok.isEnabled()
            assert dialog._entities.text() == listed
            refused = dialog._apply({
                'copies': tuple(picks), 'reference': dialog._chosen_entity(), 'count': 5,
                'spacing_si': 0.01, 'skip': (), 'angle_deg': None})
            assert isinstance(refused, Refusal)
            assert str(refused.message) == want
            assert writes == []
            assert window._editor.text() == before
        finally:
            _teardown(dialog)
        assert window._editor.text() == before

    def test_two_refused_picks_are_counted(self, window, qapp):
        from kenforma.ui.product_sketch_pattern import UNNAMEABLE_MANY
        by = _sit(window, qapp, self.PAREN2)
        bare = self._bare(window)
        assert len(bare) == 2
        window._viewport.set_selected_overlay_lines(
            (by['L1'],) + tuple(bare))
        dialog = _open(window, qapp)
        try:
            assert dialog._entities.text() == (
                'L1, unnamed line, unnamed line')
            assert dialog._note.text() == UNNAMEABLE_MANY.format(
                n=2, title=TITLE_LINEAR.rstrip('…'))
            assert not dialog._ok.isEnabled()
        finally:
            _teardown(dialog)

    def test_named_picks_still_write_beside_the_paren_line(
            self, window, qapp):
        by = _sit(window, qapp, self.PAREN)
        _pick(window, by, 'L1')
        dialog = _open(window, qapp)
        try:
            assert dialog._entities.text() == 'L1'
            assert dialog._ok.isEnabled()
            writes = _count_writes(window)
            dialog._ok.click()
            _settle(qapp)
            assert len(writes) == 1
            assert _call_line(
                window._editor.text(), 'linear_pattern_entities') == (
                'linear_pattern_entities(sk, [L1], (1, 0), 3, 10.0 * mm)')
        finally:
            _teardown(dialog)

    def test_origin_pick_reads_origin_and_writes_sk_origin(
            self, window, qapp):
        by = _sit(window, qapp)
        _pick(window, by, 'L1', 'origin')
        dialog = _open(window, qapp)
        try:
            assert dialog._entities.text() == 'L1, Origin'
            assert dialog._ok.isEnabled()
            dialog._ok.click()
            _settle(qapp)
            assert _call_line(
                window._editor.text(), 'linear_pattern_entities') == (
                'linear_pattern_entities(sk, [L1, sk.origin], (1, 0), 3, '
                '10.0 * mm)')
        finally:
            _teardown(dialog)

    def test_alias_pick_reads_the_written_name(self, window, qapp):
        by = _sit(window, qapp)
        _pick(window, by, 'CL')
        dialog = _open(window, qapp)
        try:
            assert dialog._entities.text() == 'L2'
            assert dialog._ok.isEnabled()
            dialog._ok.click()
            _settle(qapp)
            assert _call_line(
                window._editor.text(), 'linear_pattern_entities') == (
                'linear_pattern_entities(sk, [L2], (1, 0), 3, 10.0 * mm)')
        finally:
            _teardown(dialog)
