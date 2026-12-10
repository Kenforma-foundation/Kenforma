"""
tests/test_ui_l39_sketch_blocks.py
==================================
Ctrl+K Make Block… / Insert Block… — typed forms over the shipped
``Sketch.block`` / ``Sketch.insert_block`` API (#3636, no API change).

Pins: two commands on one module (cmd_90); Make Block names the real
sketch selection, a lone point beside other picks is the insertion
point (a non-first preselect); Insert Block seeds the block holding
the picks (a non-first preselect) and X / Y from a lone picked point;
plain live refusals keep OK off; a build-only run of the edited file
before the write; one undo step; a mangled write is rolled back;
Cancel / Esc write nothing; unique mnemonics; 13 -> 26 -> 13 px live
== fresh on box and DejaVu fonts; DPI 144 / 533x533 note-clip and
live-grow cells; palette top-1 moves pinned.

Real KenformaMainWindow at 1400x900 (no GL). DPI 144 and DejaVu-only
cells relaunch this file's own node in a subprocess
(``L39_668_CHILD``). No display marker. No widget grabs.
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
    QApplication, QDialog, QDialogButtonBox, QLabel, QWidget,
)

from kenforma.ui.mainwindow import KenformaMainWindow  # noqa: E402
from ._ui_window import closing, without_gl  # noqa: E402

try:
    import kenforma.ui.product_sketch_blocks as SB  # noqa: E402
    from kenforma.ui.product_sketch_blocks import (  # noqa: E402
        ASSEMBLY_REFUSAL,
        COINCIDENT,
        INSERT_KEYWORDS,
        KEY_INSERT,
        KEY_MAKE,
        MAKE_KEYWORDS,
        NAME_TAKEN,
        NEED_ANGLE,
        NEED_AT,
        NEED_NAME,
        NEED_X,
        NO_BLOCKS,
        NO_SKETCH,
        NOT_BUILT,
        NOT_CHANGED,
        NOTHING_SELECTED,
        ORIGIN,
        STALE,
        TITLE_INSERT,
        TITLE_MAKE,
        bind_insert,
        bind_make,
        parse_angle,
        parse_coordinate,
        parse_name,
        refusal_strings,
        sketch_disabled_reason,
    )
    from kenforma.ui.product_sketch_blocks_dialog import (  # noqa: E402
        open_insert_block,
        open_make_block,
    )
    _API = True
except ImportError:
    _API = False

REPO = Path(__file__).resolve().parents[1]
DIALOG = 'kenforma.ui.product_sketch_blocks_dialog'
CMD_MODULE = 'kenforma.ui.product_commands.cmd_90_sketch_blocks'
CHILD = 'L39_668_CHILD'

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
    return sk

profile = sketch()
"""

BLOCKS = NAMED.replace(
    '    return sk\n',
    "    sk.block([L1, C1], name='Bolt')\n"
    "    sk.block([L2], name='Rail', insertion=(50.0 * mm, 0.0 * mm))\n"
    '    return sk\n')

INCH = BLOCKS.replace(
    'from kenforma.units import mm', 'from kenforma.units import inch'
).replace(' * mm', ' * inch')

TWIN = NAMED.replace(
    "    P = sk.point(50.0 * mm, 0.0 * mm, name='P')\n",
    "    P = sk.point(50.0 * mm, 0.0 * mm, name='P')\n"
    "    P2 = sk.point(50.0 * mm, 0.0 * mm, name='P2')\n")

DEJAVU_CONF = """\
<?xml version="1.0"?>
<!DOCTYPE fontconfig SYSTEM "urn:fontconfig:fonts.dtd">
<fontconfig>
  <dir>/usr/share/fonts/truetype/dejavu</dir>
  <cachedir>/tmp/fc-dejavu-only-l39-668</cachedir>
</fontconfig>
"""


def _require_api():
    assert _API, 'Make Block… / Insert Block… are missing on this pin'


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
        conf = Path('/tmp/l39-668-dejavu.conf')
        conf.write_text(DEJAVU_CONF, encoding='utf-8')
        Path('/tmp/fc-dejavu-only-l39-668').mkdir(parents=True, exist_ok=True)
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
    for field in dialog._body_fields():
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
    settings_file = tmp_path / 'l39-sketch-blocks.ini'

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


def _sit(window, qapp, source=None) -> dict:
    window._editor.setText(NAMED if source is None else source)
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


def _open(window, qapp, kind='make'):
    _require_api()
    opener = open_make_block if kind == 'make' else open_insert_block
    dialog = opener(window)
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
    window._l39_668_gl = gl
    return gl._overlay




def _call_lines(text: str, fn: str) -> list:
    return [ln.strip() for ln in text.splitlines()
            if ln.strip().startswith(fn)]


# ── literals / parsing (no window) ───────────────────────────────────────

class TestLiterals:
    def test_titles_keys_and_copy(self):
        _require_api()
        assert (KEY_MAKE, KEY_INSERT) == (
            'sketch_make_block', 'sketch_insert_block')
        assert (TITLE_MAKE, TITLE_INSERT) == ('Make Block…', 'Insert Block…')
        assert 'insert block' in INSERT_KEYWORDS
        assert 'make block' in MAKE_KEYWORDS
        for text in refusal_strings():
            _plain(text)

    def test_parse_name_coordinate_angle(self):
        _require_api()
        assert parse_name('  Bolt  ') == ('Bolt', '')
        assert parse_name('') == (None, NEED_NAME)
        assert parse_name('   ') == (None, NEED_NAME)
        assert parse_name('Bolt', ('Bolt',)) == (
            None, NAME_TAKEN.format(name='Bolt'))
        assert parse_coordinate('-12.5', 'mm', NEED_X) == (
            pytest.approx(-0.0125), '')
        assert parse_coordinate('0', 'mm', NEED_X) == (0.0, '')
        assert parse_coordinate('2', 'inch', NEED_X) == (
            pytest.approx(0.0508), '')
        for bad in ('', 'abc', 'nan', 'inf'):
            assert parse_coordinate(bad, 'mm', NEED_X) == (None, NEED_X), bad
        assert parse_angle('-30') == (-30.0, '')
        assert parse_angle('0') == (0.0, '')
        for bad in ('', 'x', 'nan'):
            assert parse_angle(bad) == (None, NEED_ANGLE), bad

    def test_blocks_are_read_from_the_sitting_function(self):
        _require_api()
        import ast
        tree = ast.parse(BLOCKS)
        func = [n for n in tree.body if isinstance(n, ast.FunctionDef)][0]
        found = SB.blocks_in_function(func)
        assert [(b.name, b.members) for b in found] == [
            ('Bolt', ('L1', 'C1')), ('Rail', ('L2',))]


# ── discovery / gates / palette ──────────────────────────────────────────

#: Every prefix of the two titles and five keywords whose top-1 changes
#: from main aa62f07b (Planner r1528p_ scan, 75 queries). Three move off
#: an existing row (Lead ruling item); the rest had no result on main.
TOP1_MOVES = {
    'bl': ('Variable Size Fillet…', TITLE_INSERT if _API else ''),
    'm': ('Mark as datum…', TITLE_MAKE if _API else ''),
    'ma': ('Mark as datum…', TITLE_MAKE if _API else ''),
}


def _prefixes() -> list:
    out = set()
    for words in (TITLE_MAKE.rstrip('…'), TITLE_INSERT.rstrip('…'),
                  *MAKE_KEYWORDS, *INSERT_KEYWORDS):
        words = words.lower()
        for i in range(1, len(words) + 1):
            query = words[:i].rstrip()
            if query:
                out.add(query)
    return sorted(out)


class TestDiscovery:
    def test_two_rows_one_module(self):
        _require_api()
        found = {cmd.spec.key: cmd for cmd in _discovered()}
        for key, title in ((KEY_MAKE, TITLE_MAKE), (KEY_INSERT, TITLE_INSERT)):
            assert key in found, f'{title} is missing on this pin'
            spec = found[key].spec
            assert spec.title == title
            assert spec.group == 'Sketch'
            assert spec.contexts == frozenset(('part',))
            assert found[key].origin.endswith('.cmd_90_sketch_blocks')

    def test_palette_top1_moves_for_every_prefix(self):
        _require_api()
        new = [row.spec for row in _discovered()] + list(COMMAND_REGISTRY)
        old = [s for s in new if s.title not in (TITLE_MAKE, TITLE_INSERT)]
        moved = {}
        for query in _prefixes():
            before = filter_commands(query, old)
            after = filter_commands(query, new)
            was = before[0].title if before else None
            now = after[0].title if after else None
            if was != now:
                assert now in (TITLE_MAKE, TITLE_INSERT), (query, was, now)
                if was is not None:
                    moved[query] = (was, now)
        assert moved == TOP1_MOVES
        for query, title in (('make block', TITLE_MAKE),
                             ('insert block', TITLE_INSERT),
                             ('place block', TITLE_INSERT),
                             ('sketch block', TITLE_MAKE)):
            rows = filter_commands(query, new)
            assert rows and rows[0].title == title, (query, rows[:3])

    def test_disabled_until_sketch_and_insert_until_a_block(
            self, window, qapp):
        _require_api()
        window._editor.setText(NAMED)
        _settle(qapp)
        found = {cmd.spec.key: cmd for cmd in _discovered()}
        for key in (KEY_MAKE, KEY_INSERT):
            assert found[key].disabled_reason(window) == NO_SKETCH
            assert found[key].spec.enabled(window) is False
        writes = _count_writes(window)
        assert open_make_block(window) is None
        assert open_insert_block(window) is None
        assert writes == []
        _sit(window, qapp)
        assert found[KEY_MAKE].disabled_reason(window) == ''
        assert found[KEY_MAKE].spec.enabled(window) is True
        assert found[KEY_INSERT].disabled_reason(window) == NO_BLOCKS
        assert found[KEY_INSERT].spec.enabled(window) is False
        assert open_insert_block(window) is None
        _sit(window, qapp, BLOCKS)
        assert found[KEY_INSERT].disabled_reason(window) == ''
        assert found[KEY_INSERT].spec.enabled(window) is True
        asm = SimpleNamespace(
            _mate_result=SimpleNamespace(assembly=object()),
            _viewport=SimpleNamespace(sketch_plane=object()))
        assert sketch_disabled_reason(asm) == ASSEMBLY_REFUSAL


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
            assert callable(bind_make(SimpleNamespace()))
            assert callable(bind_insert(SimpleNamespace()))
            assert DIALOG not in sys.modules
        finally:
            if saved is not None:
                sys.modules[DIALOG] = saved


# ── Make Block ───────────────────────────────────────────────────────────

class TestMake:
    def test_lone_point_beside_others_is_the_insertion_point(
            self, window, qapp):
        by = _sit(window, qapp)
        _pick(window, by, 'L1', 'C1', 'P')
        dialog = _open(window, qapp)
        try:
            assert dialog.chosen() == 'P'
            assert dialog._insertion.currentIndex() >= 1   # not first
            assert dialog._entities.text() == 'L1, C1'
            assert dialog._name.text() == 'Block1'
            assert dialog._note.text() == (
                "Block 'Block1' will hold L1, C1, with its insertion point "
                'at P (50, 0 mm). OK adds it to the sketch (one undo step).')
            writes = _count_writes(window)
            dialog._ok.click()
            _settle(qapp)
            assert len(writes) == 1
            assert _call_lines(window._editor.text(), 'sk.block(') == [
                "sk.block([L1, C1], name='Block1', "
                'insertion=(50.0 * mm, 0.0 * mm))']
        finally:
            _teardown(dialog)

    def test_origin_insertion_takes_the_point_back(self, window, qapp):
        by = _sit(window, qapp)
        _pick(window, by, 'L1', 'P')
        dialog = _open(window, qapp)
        try:
            dialog._insertion.setCurrentIndex(
                dialog._insertion.findData(ORIGIN))
            _settle(qapp)
            assert dialog._entities.text() == 'L1, P'
            dialog._name.setText('Pin')
            _settle(qapp)
            dialog._ok.click()
            _settle(qapp)
            assert _call_lines(window._editor.text(), 'sk.block(') == [
                "sk.block([L1, P], name='Pin')"]
        finally:
            _teardown(dialog)

    def test_name_taken_and_empty_keep_ok_off(self, window, qapp):
        by = _sit(window, qapp, BLOCKS)
        _pick(window, by, 'L2')
        writes = _count_writes(window)
        dialog = _open(window, qapp)
        try:
            assert dialog._name.text() == 'Block1'
            assert dialog._ok.isEnabled()
            _type(dialog, qapp, dialog._name, 'Bolt')
            assert dialog._error == NAME_TAKEN.format(name='Bolt')
            assert not dialog._ok.isEnabled()
            _type(dialog, qapp, dialog._name, '  ')
            assert dialog._error == NEED_NAME
            assert not dialog._ok.isEnabled()
            dialog._ok.click()
            _settle(qapp)
            assert writes == []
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

    def test_coincident_points_are_refused_in_plain_words(
            self, window, qapp):
        by = _sit(window, qapp, TWIN)
        _pick(window, by, 'P', 'P2')
        dialog = _open(window, qapp)
        try:
            dialog._insertion.setCurrentIndex(
                dialog._insertion.findData(ORIGIN))
            _settle(qapp)
            assert dialog._entities.text() == 'P, P2'
            assert dialog._error == COINCIDENT
            _plain(dialog._error)
            assert not dialog._ok.isEnabled()
        finally:
            _teardown(dialog)

    def test_inch_file_writes_inch(self, window, qapp):
        by = _sit(window, qapp, INCH)
        _pick(window, by, 'L1', 'Q')
        dialog = _open(window, qapp)
        try:
            assert dialog._insertion.currentText() == 'Q (50, 10 in)'
            dialog._ok.click()
            _settle(qapp)
            assert _call_lines(window._editor.text(), 'sk.block(') [-1] == (
                "sk.block([L1], name='Block1', "
                'insertion=(50.0 * inch, 10.0 * inch))')
        finally:
            _teardown(dialog)


# ── Insert Block ─────────────────────────────────────────────────────────

class TestInsert:
    def test_picked_member_seeds_the_later_block(self, window, qapp):
        by = _sit(window, qapp, BLOCKS)
        _pick(window, by, 'L2')
        dialog = _open(window, qapp, 'insert')
        try:
            assert dialog.chosen() == 'Rail'
            assert dialog._block.currentIndex() == 1   # not first
            assert dialog._error == NEED_AT
            assert not dialog._ok.isEnabled()
        finally:
            _teardown(dialog)

    def test_lone_point_seeds_x_and_y_and_writes(
            self, window, qapp, monkeypatch):
        by = _sit(window, qapp, BLOCKS)
        overlay = _install_overlay(window, monkeypatch)
        _pick(window, by, 'L1', 'Q')
        dialog = _open(window, qapp, 'insert')
        try:
            assert dialog.chosen() == 'Bolt'
            assert (dialog._x.text(), dialog._y.text()) == ('50', '10')
            assert dialog._ok.isEnabled()
            ghost = overlay.linked_preview
            assert ghost and min(x for c in ghost for x, _y in c) > 0.04
            _type(dialog, qapp, dialog._angle, '45')
            assert dialog._note.text() == (
                "Places one copy of 'Bolt' with its insertion point at "
                '(50, 10) mm, turned 45°. OK adds it to the sketch (one '
                'undo step).')
            writes = _count_writes(window)
            dialog._ok.click()
            _settle(qapp)
            assert len(writes) == 1
            text = window._editor.text()
            assert _call_lines(text, 'sk.insert_block(') == [
                "sk.insert_block('Bolt', at=(50.0 * mm, 10.0 * mm), "
                'angle=45.0 * degree)']
            assert text.count('degree') == 2   # import once + the call
        finally:
            _teardown(dialog)
        assert overlay.linked_preview == ()

    def test_zero_angle_is_left_out(self, window, qapp):
        by = _sit(window, qapp, BLOCKS)
        _pick(window, by, 'L2')
        dialog = _open(window, qapp, 'insert')
        try:
            _type(dialog, qapp, dialog._x, '-20')
            _type(dialog, qapp, dialog._y, '5')
            dialog._ok.click()
            _settle(qapp)
            text = window._editor.text()
            assert _call_lines(text, 'sk.insert_block(') == [
                "sk.insert_block('Rail', at=(-20.0 * mm, 5.0 * mm))"]
            assert 'degree' not in text
        finally:
            _teardown(dialog)

    @pytest.mark.parametrize('field,typed,note', [
        ('_x', 'abc', 'Enter X for where the block goes.'),
        ('_y', '', 'Enter Y for where the block goes.'),
        ('_angle', 'nan', 'Enter an angle in degrees, or 0.'),
    ])
    def test_refusals_keep_ok_off(self, window, qapp, field, typed, note):
        by = _sit(window, qapp, BLOCKS)
        _pick(window, by, 'L1', 'Q')
        writes = _count_writes(window)
        dialog = _open(window, qapp, 'insert')
        try:
            assert dialog._ok.isEnabled()
            _type(dialog, qapp, getattr(dialog, field), typed)
            assert dialog._error == note
            _plain(dialog._error)
            assert not dialog._ok.isEnabled()
            dialog._ok.click()
            _settle(qapp)
            assert writes == []
        finally:
            _teardown(dialog)

    def test_inserted_copy_builds(self, window, qapp):
        from kenforma.ui.product_symmetric_mate import _verify_edited_source
        by = _sit(window, qapp, BLOCKS)
        _pick(window, by, 'L1', 'Q')
        dialog = _open(window, qapp, 'insert')
        try:
            dialog._ok.click()
            _settle(qapp)
        finally:
            _teardown(dialog)
        result = _verify_edited_source(window._editor.text(), use_cache=False)
        assert result.success, result.errors
        sk = result.namespace['profile']
        inst = sk._block_instances
        assert len(inst) == 1 and inst[0].definition.name == 'Bolt'
        assert inst[0].at_si == pytest.approx((0.05, 0.01))


# ── one undo step, preflight, rollback, stale ───────────────────────────

class TestWrite:
    @pytest.mark.parametrize('kind', ['make', 'insert'])
    def test_one_undo_restores_the_file(self, window, qapp, kind):
        by = _sit(window, qapp, BLOCKS)
        _pick(window, by, 'L1', 'Q')
        before = window._editor.text()
        dialog = _open(window, qapp, kind)
        try:
            assert dialog._ok.isEnabled()
            dialog._ok.click()
            _settle(qapp)
            assert window._editor.text() != before
            window._undo()
            _settle(qapp, 8)
            assert window._editor.text() == before
        finally:
            _teardown(dialog)

    @pytest.mark.parametrize('kind', ['make', 'insert'])
    def test_build_failure_writes_nothing(
            self, window, qapp, monkeypatch, kind):
        import kenforma.ui.product_symmetric_mate as sym
        by = _sit(window, qapp, BLOCKS)
        _pick(window, by, 'L1', 'Q')
        before = window._editor.text()
        seen = []

        def failing(text, **kwargs):
            seen.append((text, kwargs.get('use_cache')))
            return SimpleNamespace(
                success=False,
                errors=['Execution error: sk.block() needs two distinct '
                        'points for a 3-DOF rigid body; these points '
                        'coincide.'])

        monkeypatch.setattr(sym, '_verify_edited_source', failing)
        writes = _count_writes(window)
        dialog = _open(window, qapp, kind)
        try:
            dialog._ok.click()
            _settle(qapp)
            assert len(seen) == 1 and seen[0][1] is True
            assert ('sk.block(' if kind == 'make'
                    else 'sk.insert_block(') in seen[0][0].split(
                        "name='Rail'")[-1]
            assert writes == []
            assert window._editor.text() == before
            assert dialog._error == COINCIDENT
            assert dialog.isVisible()
        finally:
            _teardown(dialog)

    def test_unknown_build_error_is_plain(self, window, qapp, monkeypatch):
        import kenforma.ui.product_symmetric_mate as sym
        by = _sit(window, qapp, BLOCKS)
        _pick(window, by, 'L1', 'Q')
        monkeypatch.setattr(
            sym, '_verify_edited_source',
            lambda text, **k: SimpleNamespace(
                success=False, errors=['Execution error: boom in sk.x()']))
        dialog = _open(window, qapp, 'insert')
        try:
            dialog._ok.click()
            _settle(qapp)
            assert dialog._error == NOT_BUILT.format(what='copy')
            _plain(dialog._error)
        finally:
            _teardown(dialog)

    def test_mangled_write_is_rolled_back(self, window, qapp, monkeypatch):
        by = _sit(window, qapp, BLOCKS)
        _pick(window, by, 'L1', 'Q')
        before = window._editor.text()
        real = window._apply_text_source_edit

        def mangled(edit):
            real(SB.SourceEdit(
                text=edit.text + '# torn\n', call_line=edit.call_line,
                summary=edit.summary, base=edit.base))

        monkeypatch.setattr(window, '_apply_text_source_edit', mangled)
        dialog = _open(window, qapp, 'insert')
        try:
            dialog._ok.click()
            _settle(qapp, 8)
            assert window._editor.text() == before
            assert dialog._error == NOT_CHANGED
            assert dialog.isVisible()
        finally:
            _teardown(dialog)

    @pytest.mark.parametrize('kind', ['make', 'insert'])
    def test_stale_file_refused_on_ok(self, window, qapp, kind):
        by = _sit(window, qapp, BLOCKS)
        _pick(window, by, 'L1', 'Q')
        dialog = _open(window, qapp, kind)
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
            title = TITLE_MAKE if kind == 'make' else TITLE_INSERT
            assert dialog._error == STALE.format(title=title.rstrip('…'))
        finally:
            _teardown(dialog)


# ── cancel / mnemonics / first show ──────────────────────────────────────

class TestCancel:
    @pytest.mark.parametrize('kind', ['make', 'insert'])
    @pytest.mark.parametrize('how', ['click', 'escape'])
    def test_cancel_writes_nothing_and_clears_ghost(
            self, window, qapp, monkeypatch, how, kind):
        by = _sit(window, qapp, BLOCKS)
        overlay = _install_overlay(window, monkeypatch)
        _pick(window, by, 'L1', 'Q')
        before = window._editor.text()
        writes = _count_writes(window)
        dialog = _open(window, qapp, kind)
        try:
            assert dialog._ok.isEnabled()
            if kind == 'insert':
                assert overlay.linked_preview
            if how == 'click':
                dialog._cancel.click()
            else:
                QTest.keyClick(dialog, Qt.Key.Key_Escape)
            _settle(qapp)
            assert window._editor.text() == before
            assert writes == []
            assert not overlay.linked_preview
        finally:
            _teardown(dialog)


class TestMnemonics:
    @pytest.mark.parametrize('kind,want', [('make', 3), ('insert', 4)])
    def test_unique(self, window, qapp, kind, want):
        by = _sit(window, qapp, BLOCKS)
        _pick(window, by, 'L1')
        dialog = _open(window, qapp, kind)
        try:
            texts = [lb.text() for lb in dialog.findChildren(QLabel)
                     if lb.buddy() is not None]
            texts += [dialog._ok.text(), dialog._cancel.text()]
            keys = []
            for text in texts:
                seq = QKeySequence.mnemonic(text)
                if not seq.isEmpty():
                    keys.append(seq.toString())
            assert len(keys) >= want, texts
            assert len(keys) == len(set(keys)), texts
        finally:
            _teardown(dialog)

    @pytest.mark.parametrize('kind,most', [('make', 3), ('insert', 3)])
    def test_at_most_four_form_rows(self, window, qapp, kind, most):
        from PyQt6.QtWidgets import QFormLayout
        by = _sit(window, qapp, BLOCKS)
        _pick(window, by, 'L1')
        dialog = _open(window, qapp, kind)
        try:
            form = dialog.findChild(QFormLayout)
            assert form is not None and form.rowCount() == most <= 4
        finally:
            _teardown(dialog)


class TestFirstShow:
    @pytest.mark.parametrize('kind', ['make', 'insert'])
    def test_readback_does_not_overlap_buttons(self, window, qapp, kind):
        by = _sit(window, qapp, BLOCKS)
        _pick(window, by, 'L1', 'Q')
        dialog = _open(window, qapp, kind)
        try:
            _settle(qapp, 8)
            assert dialog._note.text()
            _assert_buttons_clear_of_body(dialog)
        finally:
            _teardown(dialog)


# ── typography / on-screen ───────────────────────────────────────────────

def _live_equals_fresh(window, qapp, kind):
    by = _sit(window, qapp, BLOCKS)
    _pick(window, by, 'L1', 'Q')

    def fresh(font_spec):
        _chrome(qapp, font_spec)
        dialog = _open(window, qapp, kind)
        try:
            _settle(qapp, 8)
            return dialog.size()
        finally:
            _teardown(dialog)

    fresh_13 = fresh('13px')
    fresh_26 = fresh('26px')
    _chrome(qapp, '13px')
    dialog = _open(window, qapp, kind)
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
    @pytest.mark.parametrize('kind', ['make', 'insert'])
    def test_live_13_26_13_this_cell(self, window, qapp, kind):
        _require_api()
        _live_equals_fresh(window, qapp, kind)

    @pytest.mark.parametrize('kind', ['make', 'insert'])
    def test_live_13_26_13_dejavu(self, window, qapp, request, kind):
        _require_api()
        if not _dejavu():
            _relaunch(request.node.nodeid, dpi=_process_dpi(), dejavu=True)
            return
        _live_equals_fresh(window, qapp, kind)


LONG_NAME = 'Bracket outline left-hand mounting plate ' * 4


def _on_533(window, qapp, monkeypatch, kind, *, live_grow=False):
    monkeypatch.setattr(
        QScreen, 'availableGeometry', lambda self: QRect(0, 0, 533, 533))
    by = _sit(window, qapp, BLOCKS)
    _pick(window, by, 'L1', 'C1', 'Q')
    _chrome(qapp, '26px')
    dialog = _open(window, qapp, kind)
    try:
        _settle(qapp, 8)
        available = dialog.screen().availableGeometry()
        assert (available.width(), available.height()) == (533, 533)
        _park_bottom(dialog, qapp)
        _assert_note_reaches_hfw(dialog)
        _assert_buttons_clear_of_body(dialog)
        _assert_frame_and_buttons_on_screen(dialog)
        if live_grow:
            if kind == 'make':
                dialog._name.setText(LONG_NAME.strip())
            else:
                dialog._x.setText('-123456.789')
                dialog._y.setText('98765.4321')
                dialog._angle.setText('-123.456')
            _settle(qapp, 8)
            assert dialog._ok.isEnabled()
            _park_bottom(dialog, qapp)
            _assert_note_reaches_hfw(dialog)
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
    @pytest.mark.parametrize('kind', ['make', 'insert'])
    def test_notes_stay_inside_available_box(
            self, window, qapp, monkeypatch, request, kind):
        _require_api()
        if _process_dpi() != 144 or _dejavu():
            _relaunch(request.node.nodeid, dpi=144)
            return
        _on_533(window, qapp, monkeypatch, kind, live_grow=False)

    @pytest.mark.parametrize('kind', ['make', 'insert'])
    def test_notes_stay_inside_available_dejavu(
            self, window, qapp, monkeypatch, request, kind):
        _require_api()
        if _process_dpi() != 144 or not _dejavu():
            _relaunch(request.node.nodeid, dpi=144, dejavu=True)
            return
        _on_533(window, qapp, monkeypatch, kind, live_grow=False)


class TestLiveGrow:
    @pytest.mark.parametrize('kind', ['make', 'insert'])
    def test_live_grow_box_dpi144(
            self, window, qapp, monkeypatch, request, kind):
        _require_api()
        if _process_dpi() != 144 or _dejavu():
            _relaunch(request.node.nodeid, dpi=144)
            return
        _on_533(window, qapp, monkeypatch, kind, live_grow=True)

    @pytest.mark.parametrize('kind', ['make', 'insert'])
    def test_live_grow_dejavu_dpi144(
            self, window, qapp, monkeypatch, request, kind):
        _require_api()
        if _process_dpi() != 144 or not _dejavu():
            _relaunch(request.node.nodeid, dpi=144, dejavu=True)
            return
        _on_533(window, qapp, monkeypatch, kind, live_grow=True)
