"""
tests/test_ui_l39_insert_fastener.py
====================================
Ctrl+K Insert Fastener… (l39_639) for the shipped
``Assembly.insert_fastener`` on a real KenformaMainWindow (no GL).

Pins: one discovered row (Assembly group) whose palette queries leave
main's top-1 unchanged except 'as' and 'fas'..'fastener' (Insert
Fastener… now leads; main's leader is second), and no 'bod' / 'body'
keyword; Qt-free import and bind; Component lists the inserted parts
that carry a hole and Hole their bore holes in feature order; both seed
from the first pick in the real ``window.selection`` that lies on a
hole (a non-first component and hole are preselected); Size defaults to
the hole's own size and Length to the shortest catalogue length through
the grip; every refusal is plain copy (no kernel wording, no API name)
with OK off, and OK is on exactly when the kernel call on a copy
succeeds and its seat mates settle; a washer greys Length; a second
fastener in the same hole says what it stacks on; OK is one write, one
undo step, and a failed rebuild or unsettled seat rolls back with a
plain reason; Cancel / Esc write nothing; unique mnemonics; 13 -> 26 ->
13 px and 26 -> 13 -> 26 px live size equals a fresh open; a stale
QLabel.sizeHint does not hold the lock; labels stay unclipped at
26 px; DPI 144 / 533x533
note-reaches-hfw, buttons clear of the body and live-grow cells; every
visible form QLabel's contentsRect covers its text advance; at 26 px
the ready note fits without a scrollbar. DPI
144 and DejaVu-only cells relaunch this file's own node
(``L39_639_CHILD``). No display marker.
"""


from __future__ import annotations

import copy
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

from PyQt6.QtCore import QEvent, QRect, QSize, Qt  # noqa: E402
from PyQt6.QtGui import QFont, QFontMetrics, QKeySequence, QPalette, QScreen  # noqa: E402
from PyQt6.QtTest import QTest  # noqa: E402
from PyQt6.QtWidgets import (  # noqa: E402
    QApplication, QDialog, QDialogButtonBox, QLabel, QPushButton,
)

from kenforma.ui.mainwindow import KenformaMainWindow  # noqa: E402
from ._ui_window import closing, without_gl  # noqa: E402

import kenforma.ui.product_insert_fastener as M  # noqa: E402
from kenforma.ui.product_insert_fastener_dialog import (  # noqa: E402
    open_insert_fastener_dialog,
)

REPO = Path(__file__).resolve().parents[1]
DIALOG = 'kenforma.ui.product_insert_fastener_dialog'
CMD_MODULE = 'kenforma.ui.product_commands.cmd_83_insert_fastener'
CHILD = 'L39_639_CHILD'
# Main had no fastener command; these queries now lead with it.
LEADS = ('insert fas', 'insert fastener', 'insert_fastener', 'socket head',
         'button head', 'washer', 'wa', 'hea')
# Main's top-1 was Mark as datum… ('as') and Bolt… ('fas'..);
# Insert Fastener… leads now and main's leader is second.
MOVED = ('as', 'fas', 'fast', 'fasten', 'fastener')

PLATE = """\
from kenforma.color import ColorRegistry
from kenforma.part import Material, Part
from kenforma.units import UnitSystem, mm

part = Part(
    name='plate',
    units=UnitSystem('mm', 'degree'),
    material=Material.aluminum(),
    registry=ColorRegistry(),
)

@part.sketch(part.XY_plane)
def plate_profile(sk):
    sk.polyline([
        (0 * mm, 0 * mm),
        (60 * mm, 0 * mm),
        (60 * mm, 40 * mm),
        (0 * mm, 40 * mm),
    ], name='outline')
    return sk

part.extrude(plate_profile, depth=10 * mm, name='Slab')
top = part.offset_plane(part.XY_plane, offset=10 * mm)
part.hole(
    plane=top, center=(15 * mm, 20 * mm),
    kind='counterbore', size='M3', through=True, name='H1',
)
part.hole(
    plane=top, center=(45 * mm, 20 * mm),
    kind='counterbore', size='M5', through=True, name='H2',
)
"""
# A part with no hole: never listed.
BLANK = PLATE.split('top = part.offset_plane(')[0]

ASM = """\
from kenforma.assembly import Assembly
from kenforma.units import UnitSystem

asm = Assembly(name='jig', units=UnitSystem('mm', 'degree'))
plate = asm.insert('plate.kenforma', name='plate')
plate.fixed()
asm.mate_fixed(plate)
blank = asm.insert('blank.kenforma', name='blank')
lid = asm.insert('plate.kenforma', name='lid')
"""
ROWS = (('plate', 'plate', ('H1', 'H2')), ('lid', 'lid', ('H1', 'H2')))
SCREW_LINE = ("asm.insert_fastener('ISO4762', size='M5', length=8, "
              "hole=(lid, 'H2'))")

DEJAVU_CONF = """\
<?xml version="1.0"?>
<!DOCTYPE fontconfig SYSTEM "urn:fontconfig:fonts.dtd">
<fontconfig>
  <dir>/usr/share/fonts/truetype/dejavu</dir>
  <cachedir>/tmp/fc-dejavu-only-l39-639</cachedir>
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
    for bad in ('insert_fastener', 'Instance ', 'already exists in assembly',
                'outer diameter', 'head diameter', 'exceeds', 'hole=(',
                'Execution error:', 'Traceback', 'ISO4762', 'ISO7089'):
        assert bad not in (text or ''), (bad, text)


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


def _has_occ() -> bool:
    try:
        import OCC.Core.BRepBuilderAPI  # noqa: F401
    except Exception:
        return False
    return True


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
        conf = Path('/tmp/l39-639-dejavu.conf')
        conf.write_text(DEJAVU_CONF, encoding='utf-8')
        Path('/tmp/fc-dejavu-only-l39-639').mkdir(parents=True, exist_ok=True)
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
        body_r = _mapped_rect(body, dialog)
        assert box_r.intersected(body_r).isEmpty(), (
            box_r.getRect(), body_r.getRect())
        first_r = _mapped_rect(dialog._inst_combo, dialog)
        assert body_r.intersects(first_r), (
            body_r.getRect(), first_r.getRect())
        return
    for field in (dialog._inst_combo, dialog._hole_combo, dialog._std_combo,
                  dialog._size_combo, dialog._length_combo, dialog._name):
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


def _assert_labels_unclipped(dialog):
    """Every visible form QLabel fits its text (UXC r1 HIGH)."""
    from PyQt6.QtWidgets import QAbstractButton, QComboBox

    for label in dialog.findChildren(QLabel):
        if not label.isVisible():
            continue
        if label is getattr(dialog, '_note', None):
            continue
        text = str(label.text() or '')
        if not text.strip():
            continue
        parent = label.parentWidget()
        if isinstance(parent, (QComboBox, QAbstractButton)):
            continue
        shown = text.replace('&', '', 1)
        advance = int(label.fontMetrics().horizontalAdvance(shown))
        width = int(label.contentsRect().width())
        assert width >= advance, (
            shown, width, advance, label.font().pixelSize(),
            label.font().pointSizeF(), dialog.size().width())


def _assert_ready_note_no_scrollbar(dialog):
    """Ready note at 26 px: viewport covers hfw, no 3 px bar (UXC r1 LOW)."""
    scroll = dialog._note_scroll
    note = dialog._note
    assert note is not None and note.text()
    bar = scroll.verticalScrollBar()
    assert bar is None or not bar.isVisible() or int(bar.maximum()) <= 0, (
        int(note.height()),
        int(scroll.viewport().height()) if scroll.viewport() else 0,
        int(bar.maximum()) if bar is not None else None,
        note.text())
    needed = int(dialog.note_needed_height() or 0)
    vp_h = int(scroll.viewport().height()) if scroll.viewport() else 0
    assert vp_h >= needed, (vp_h, needed, note.text())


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
    settings_file = tmp_path / 'l39-insert-fastener.ini'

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
    viewport = built._viewport
    viewport.load_part = lambda *a, **k: None
    viewport.load_assembly = lambda *a, **k: None
    built._auto_run_cb.setChecked(False)
    built._l39_tmp = tmp_path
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


def _write(folder: Path, asm: str = ASM) -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    (folder / 'plate.kenforma').write_text(PLATE, encoding='utf-8')
    (folder / 'blank.kenforma').write_text(BLANK, encoding='utf-8')
    dest = folder / 'jig.kenforma'
    dest.write_text(asm, encoding='utf-8')
    return dest


def _load(window, qapp, asm: str = ASM, sub: str = 'asm'):
    dest = _write(window._l39_tmp / sub, asm)
    window._load_file(dest)
    _settle(qapp, 8)
    if M.current_assembly(window) is None:
        window._run_now_after_edit()
        _settle(qapp, 8)
    assembly = M.current_assembly(window)
    assert assembly is not None
    return assembly


def _instances(window):
    return [i.name for i in M.current_assembly(window).instances]


def _preselect(window, picks):
    window.selection.clear()
    for i, (inst, face) in enumerate(picks):
        if i == 0:
            window.selection.replace(inst, face)
        else:
            window.selection.add(inst, face)


def _open(window, qapp, picks=(('lid', 'H2.wall'),)):
    _preselect(window, picks)
    _settle(qapp)
    dialog = open_insert_fastener_dialog(window)
    assert dialog is not None
    _settle(qapp, 6)
    return dialog


def _set(dialog, qapp, inst=None, hole=None, std=None, size=None,
         length=None, name=None):
    if inst is not None:
        dialog._inst_combo.setCurrentIndex(dialog._inst_combo.findData(inst))
    if hole is not None:
        dialog._hole_combo.setCurrentIndex(dialog._hole_combo.findData(hole))
    if std is not None:
        dialog._std_combo.setCurrentIndex(dialog._std_combo.findData(std))
    if size is not None:
        dialog._size_combo.setCurrentIndex(dialog._size_combo.findData(size))
    if length is not None:
        dialog._length_combo.setCurrentIndex(
            dialog._length_combo.findData(float(length)))
    if name is not None:
        dialog._name.setText(name)
    _settle(qapp, 4)


def _spec(inst='lid', hole='H2', std='ISO4762', size='M5', length=8.0,
          name=''):
    return M.InsertFastenerSpec(inst, hole, std, size,
                                None if M.is_washer(std) else length, name)


def _kernel(assembly, spec):
    """'' when the real call on a copy succeeds and the seat settles."""
    from kenforma.assembly.solver import solve_assembly
    clone = copy.deepcopy(assembly)
    kwargs = {'size': spec.size, 'hole': (clone.get_instance(spec.instance),
                                          spec.hole)}
    if spec.length is not None:
        kwargs['length'] = spec.length
    if spec.name:
        kwargs['name'] = spec.name
    try:
        inst = clone.insert_fastener(spec.standard, **kwargs)
    except Exception as exc:
        return str(exc) or type(exc).__name__, ''
    solve = solve_assembly(clone)
    return ('' if solve.converged else 'unsettled'), inst.name


KERNEL_CASES = (
    _spec(),
    _spec('plate', 'H1', 'ISO4762', 'M3', 8),
    _spec('plate', 'H1', 'ISO7089', 'M3'),     # washer 7 mm > 6.5 mm bore
    _spec('plate', 'H1', 'ISO7092', 'M3'),
    _spec('plate', 'H1', 'ISO7380', 'M5', 8),  # head wider than the bore
    _spec('plate', 'H1', 'ISO4762', 'M6', 10),
    _spec('lid', 'H1', 'ISO4762', 'M3', 30),
    _spec(name='plate'),                       # name taken
    _spec(name='lid_screw'),
)


def refusal_strings():
    """Every refusal the form can show, with sample values."""
    out = [M.ASSEMBLY_ONLY, M.NEED_RUN, M.NO_HOLE, M.NEED_HOLE, M.BAD_NAME,
           M.NAME_TAKEN.format(name='plate'),
           M.NOT_SETTLED.format(name='iso4762_1', inst='lid', hole='H2'),
           M.NOT_SETTLED_AFTER.format(name='iso4762_1', inst='lid',
                                      hole='H2'),
           M.NOT_WRITTEN.format(error='the editor rejected the write'),
           M.UNCHANGED.format(error='rebuild failed'),
           M.plain_copy('ISO7089 M3 washer outer diameter 7 mm exceeds H1 '
                        'counterbore diameter 6.5 mm.'),
           M.plain_copy('ISO7380 M5 head diameter 9.5 mm exceeds H1 '
                        'counterbore diameter 6.5 mm.')]
    return tuple(dict.fromkeys(out))


# ── discovery / hygiene ─────────────────────────────────────────────────

class TestDiscovery:
    def test_one_row(self):
        found = {cmd.spec.key: cmd for cmd in _discovered()}
        row = found[M.KEY_INSERT_FASTENER]
        assert row.spec.title == M.TITLE_INSERT_FASTENER
        assert row.spec.group == 'Assembly'
        assert row.spec.contexts == frozenset(('assembly',))
        assert row.origin.endswith('.cmd_83_insert_fastener')
        text = ' '.join((row.spec.title, row.spec.key) + tuple(
            row.spec.keywords)).lower()
        # Sibling body / mate / hole commands own these prefixes.
        for owned in ('bod', 'mate', 'hole', 'iso', 'bolt'):
            assert owned not in text, (owned, text)

    def test_palette_top1_and_main_parity(self):
        rows = _discovered()
        specs = [row.spec for row in rows] + list(COMMAND_REGISTRY)
        main = [s for s in specs if s.key != M.KEY_INSERT_FASTENER]
        for query in LEADS + MOVED:
            titles = [r.title for r in filter_commands(query, specs)]
            assert titles and titles[0] == M.TITLE_INSERT_FASTENER, (
                query, titles[:3])
        for query in MOVED:
            before = [r.title for r in filter_commands(query, main)]
            after = [r.title for r in filter_commands(query, specs)]
            assert before and after[1] == before[0], (query, before[:3])
        # Order-agnostic for 'bod' / 'body': whatever main ranks there,
        # this row is absent and main's own order is untouched.
        for query in ('bod', 'body'):
            before = [r.title for r in filter_commands(query, main)]
            after = [r.title for r in filter_commands(query, specs)]
            assert M.TITLE_INSERT_FASTENER not in after
            assert after == before, (query, before[:3], after[:3])
        for query in ('i', 'in', 'ins', 'inse', 'insert', 'f', 'fa', 'b',
                      'bo', 'bolt', 'm', 'ma', 'mate', 'h', 'ho', 'hole', 's',
                      'sc', 'screw', 'cap screw', 'c', 'ca', 'cap', 'he', 'so', 'w', 'n',
                      'nu', 'nut', 'thread', 'component', 'mark', 'datum',
                      'mount', 'boss', 'iso', 'tap', 'counterbore', 'a'):
            before = [r.title for r in filter_commands(query, main)]
            after = [r.title for r in filter_commands(query, specs)]
            if before:
                assert after and after[0] == before[0], (
                    query, before[:3], after[:3])

    def test_disabled_reasons(self, window, qapp):
        found = {cmd.spec.key: cmd for cmd in _discovered()}
        row = found[M.KEY_INSERT_FASTENER]
        assert M.insert_fastener_disabled_reason(None) == M.ASSEMBLY_ONLY
        assert 'insert that part into this assembly first' in M.NO_HOLE
        assert 'with its own variable first' not in M.NO_HOLE
        part_window = SimpleNamespace(_mate_result=None)
        assert M.insert_fastener_disabled_reason(part_window) == (
            M.ASSEMBLY_ONLY)
        _load(window, qapp)
        assert row.disabled_reason(window) == ''
        assert row.spec.enabled(window) is True
        holeless = ASM.replace("'plate.kenforma'", "'blank.kenforma'")
        _load(window, qapp, holeless, sub='holeless')
        writes = _count_writes(window)
        assert row.disabled_reason(window) == M.NO_HOLE
        assert open_insert_fastener_dialog(window) is None
        assert writes == []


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
            "assert not any(m.startswith('OCC') for m in sys.modules)\n"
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
            assert callable(M.bind_insert_fastener(SimpleNamespace()))
            assert DIALOG not in sys.modules
        finally:
            if saved is not None:
                sys.modules[DIALOG] = saved


# ── model / parity ──────────────────────────────────────────────────────

class TestModel:
    def test_rows_and_catalogue(self, window, qapp):
        assembly = _load(window, qapp)
        # blank has no hole and is not listed; order is insert order.
        assert M.component_rows(window) == ROWS
        plate = assembly.get_instance('plate').part
        assert M.hole_names(plate) == ('H1', 'H2')
        assert M.standards() == ('ISO4762', 'ISO7380', 'ISO7089', 'ISO7092')
        assert 'M8' in M.sizes_for('ISO4762')
        assert 'M8' not in M.sizes_for('ISO7380')
        assert M.lengths_for('ISO7089', 'M3') == ()
        assert M.lengths_for('ISO4762', 'M3') == (
            5.0, 6.0, 8.0, 10.0, 12.0, 16.0, 20.0, 25.0, 30.0)
        assert M.default_size('ISO4762', plate, 'H1') == 'M3'
        assert M.default_size('ISO4762', plate, 'H2') == 'M5'
        # Grip is the depth below the counterbore: 10 mm less its depth.
        grip = M.grip_mm(plate, 'H1')
        assert 0.0 < grip < 10.0
        length = M.default_length('ISO4762', 'M3', plate, 'H1')
        assert length >= grip
        assert all(v < grip for v in M.lengths_for('ISO4762', 'M3')
                   if v < length)
        assert M.default_length('ISO7089', 'M3', plate, 'H1') is None

    def test_seed_rules(self):
        rows = ROWS
        assert M.seed_from_selection([], rows) == (0, 0)
        assert M.seed_from_selection(None, rows) == (0, 0)
        assert M.seed_from_selection([('lid', 'H2.wall')], ()) == (-1, -1)
        assert M.seed_from_selection([('lid', 'H2.wall')], rows) == (1, 1)
        assert M.seed_from_selection(
            [('plate', 'H2_counterbore.counterbore_floor')], rows) == (0, 1)
        # Off-hole pick on a listed component seeds the component only;
        # a later pick on a hole wins.
        assert M.seed_from_selection([('lid', 'Slab.top')], rows) == (1, 0)
        assert M.seed_from_selection(
            [('lid', 'Slab.top'), ('plate', 'H2.bore')], rows) == (0, 1)
        # Unlisted components are skipped.
        assert M.seed_from_selection(
            [('blank', 'Slab.top'), ('lid', 'H1.wall')], rows) == (1, 0)

    def test_validate_fields(self):
        ok, err = M.validate_insert_fastener(
            instance='lid', hole='H2', standard='ISO4762', size='M5',
            length=8, name='')
        assert err == '' and ok == _spec()
        washer, err = M.validate_insert_fastener(
            instance='lid', hole='H2', standard='ISO7089', size='M5',
            length=8)
        assert err == '' and washer.length is None
        for kwargs in ({'instance': ''}, {'hole': ''}, {'standard': 'DIN1'},
                       {'size': 'M99'}, {'length': 7}, {'length': 'x'}):
            base = dict(instance='lid', hole='H2', standard='ISO4762',
                        size='M5', length=8)
            base.update(kwargs)
            assert M.validate_insert_fastener(**base) == (None, M.NEED_HOLE)
        for bad in ('9a', 'a b', 'a-b', 'é'):
            assert M.validate_insert_fastener(
                instance='lid', hole='H2', standard='ISO4762', size='M5',
                length=8, name=bad) == (None, M.BAD_NAME), bad

    def test_emit(self):
        assert M.format_insert_fastener_call(_spec(), 'lid') == SCREW_LINE
        assert M.format_insert_fastener_call(
            _spec(std='ISO7092', size='M5', name='w1'), 'lid', host='a') == (
            "a.insert_fastener('ISO7092', size='M5', hole=(lid, 'H2'), "
            "name='w1')")
        assert M.format_insert_fastener_call(
            _spec(length=2.5), 'lid').count('length=2.5') == 1
        edit = M.plan_insert_fastener(ASM, _spec())
        assert edit.text == ASM + SCREW_LINE + '\n'
        assert edit.call_line == ASM.count('\n') + 1
        assert edit.summary == M.ADDED_LINE.format(
            call=SCREW_LINE, lineno=edit.call_line)

    def test_plain_copy(self):
        assert M.plain_copy(
            'ISO7089 M3 washer outer diameter 7 mm exceeds H1 counterbore '
            'diameter 6.5 mm.') == M.TOO_WIDE_WASHER.format(
            std='ISO 7089', size='M3', d2='7', hole='H1', dia='6.5')
        assert M.plain_copy(
            'ISO7380 M5 head diameter 9.5 mm exceeds H1 counterbore '
            'diameter 6.5 mm.') == M.TOO_WIDE_HEAD.format(
            std='ISO 7380', size='M5', dk='9.5', hole='H1', dia='6.5')
        assert M.plain_copy("Instance 'plate' already exists in assembly.") == (
            M.NAME_TAKEN.format(name='plate'))
        for text in refusal_strings():
            _plain(text)

    def test_ok_iff_kernel_accepts(self, window, qapp):
        assembly = _load(window, qapp)
        seen = set()
        for spec in KERNEL_CASES:
            error, kname = _kernel(assembly, spec)
            refusal, name, _below = M.preflight_insert_fastener(
                assembly, spec)
            assert (refusal == '') == (error == ''), (spec, error, refusal)
            seen.add(bool(refusal))
            if not refusal:
                assert name == kname, (spec, name, kname)
            else:
                _plain(refusal)
        assert seen == {True, False}
        # The preflight never touches the live assembly.
        assert _instances(window) == ['plate', 'blank', 'lid']

    def test_did_not_settle(self):
        good = SimpleNamespace(converged=True, residuals={
            'f_concentric': 1e-9, 'f_sense': 0.0, 'f_seated': 1e-8})
        assert not M.did_not_settle(good, 'f')
        assert M.did_not_settle(None, 'f')
        assert M.did_not_settle(SimpleNamespace(converged=False,
                                                residuals={}), 'f')
        for mate in ('f_concentric', 'f_sense', 'f_seated'):
            bad = dict(good.residuals)
            bad[mate] = 1e-3
            assert M.did_not_settle(SimpleNamespace(converged=True,
                                                    residuals=bad), 'f')
            missing = dict(good.residuals)
            del missing[mate]
            assert M.did_not_settle(SimpleNamespace(converged=True,
                                                    residuals=missing), 'f')

    def test_ready_note(self):
        assert M.ready_note(_spec(), 'iso4762_1') == (
            "Seats an ISO 4762 M5\u00d78 mm screw as iso4762_1 in lid's "
            'hole H2, on the hole axis with its head out, so it moves '
            'with lid.')
        assert M.ready_note(_spec(std='ISO7092'), 'w', 'iso4762_1') == (
            "Seats an ISO 7092 M5 washer as w in lid's hole H2, on top of "
            'iso4762_1, on the hole axis, so it moves with lid.')
        _plain(M.ready_note(_spec(), 'iso4762_1'))


# ── seed / live ─────────────────────────────────────────────────────────

class TestSeed:
    def test_seeds_non_first_component_and_hole(self, window, qapp):
        _load(window, qapp)
        dialog = _open(window, qapp, picks=(('lid', 'H2.wall'),))
        try:
            assert dialog.chosen_instance() == 'lid'
            assert dialog.chosen_hole() == 'H2'
            assert dialog.chosen_standard() == 'ISO4762'
            assert dialog.chosen_size() == 'M5'
            assert dialog.chosen_length() == 8.0
            assert dialog._ok.isEnabled(), dialog._note.text()
            assert dialog._note.text() == M.ready_note(_spec(), 'iso4762_1')
        finally:
            _teardown(dialog)

    def test_seed_from_counterbore_and_skips_unlisted(self, window, qapp):
        _load(window, qapp)
        dialog = _open(window, qapp, picks=(
            ('blank', 'Slab.top'), ('plate', 'H2_counterbore.counterbore')))
        try:
            assert (dialog.chosen_instance(), dialog.chosen_hole()) == (
                'plate', 'H2')
        finally:
            _teardown(dialog)

    def test_fresh_form(self, window, qapp):
        _load(window, qapp)
        dialog = _open(window, qapp, picks=())
        try:
            assert [dialog._inst_combo.itemData(i) for i in range(
                dialog._inst_combo.count())] == ['plate', 'lid']
            assert [dialog._hole_combo.itemData(i) for i in range(
                dialog._hole_combo.count())] == ['H1', 'H2']
            assert [dialog._std_combo.itemText(i) for i in range(4)] == [
                M.standard_text(s) for s in M.standards()]
            assert (dialog.chosen_instance(), dialog.chosen_hole(),
                    dialog.chosen_size()) == ('plate', 'H1', 'M3')
            assert dialog._name.placeholderText() == 'automatic'
            assert dialog._ok.isEnabled(), dialog._note.text()
        finally:
            _teardown(dialog)


class TestLive:
    def test_cascades_follow_every_field(self, window, qapp):
        assembly = _load(window, qapp)
        dialog = _open(window, qapp)
        try:
            _set(dialog, qapp, hole='H1')
            assert dialog.chosen_size() == 'M3'
            plate = assembly.get_instance('lid').part
            assert dialog.chosen_length() == M.default_length(
                'ISO4762', 'M3', plate, 'H1')
            _set(dialog, qapp, std='ISO7380')
            sizes = [dialog._size_combo.itemData(i)
                     for i in range(dialog._size_combo.count())]
            assert sizes == list(M.sizes_for('ISO7380'))
            _set(dialog, qapp, std='ISO7092')
            assert not dialog._length_combo.isEnabled()
            assert dialog._length_combo.currentText() == 'none (washer)'
            assert dialog.chosen_length() is None
            assert dialog._ok.isEnabled(), dialog._note.text()
            assert 'washer' in dialog._note.text()
            _set(dialog, qapp, std='ISO4762')
            assert dialog._length_combo.isEnabled()
            assert dialog._ok.isEnabled(), dialog._note.text()
            _set(dialog, qapp, size='M4')
            lengths = [dialog._length_combo.itemData(i)
                      for i in range(dialog._length_combo.count())]
            assert lengths == list(M.lengths_for('ISO4762', 'M4'))
        finally:
            _teardown(dialog)

    def test_refusals_plain_with_ok_off(self, window, qapp):
        _load(window, qapp)
        writes = _count_writes(window)
        dialog = _open(window, qapp, picks=(('plate', 'H1.wall'),))
        try:
            _set(dialog, qapp, std='ISO7089')
            assert not dialog._ok.isEnabled()
            assert dialog._note.text() == M.TOO_WIDE_WASHER.format(
                std='ISO 7089', size='M3', d2='7', hole='H1', dia='6.5')
            _set(dialog, qapp, std='ISO7380', size='M5')
            assert not dialog._ok.isEnabled()
            assert dialog._note.text().startswith('An ISO 7380 M5 head is ')
            _plain(dialog._note.text())
            _set(dialog, qapp, std='ISO4762', size='M3')
            assert dialog._ok.isEnabled()
            _set(dialog, qapp, name='9 bad')
            assert not dialog._ok.isEnabled()
            assert dialog._note.text() == M.BAD_NAME
            _set(dialog, qapp, name='lid')
            assert not dialog._ok.isEnabled()
            assert dialog._note.text() == M.NAME_TAKEN.format(name='lid')
            _set(dialog, qapp, name='cap1')
            assert dialog._ok.isEnabled()
            assert ' as cap1 ' in dialog._note.text()
            assert writes == []
        finally:
            _teardown(dialog)

    def test_second_fastener_says_what_it_stacks_on(self, window, qapp):
        asm = ASM + "asm.insert_fastener('ISO7092', size='M5', " \
                    "hole=(lid, 'H2'))\n"
        _load(window, qapp, asm, sub='stack')
        dialog = _open(window, qapp)
        try:
            assert dialog._ok.isEnabled(), dialog._note.text()
            assert dialog._note.text() == M.ready_note(
                _spec(), 'iso4762_1', 'iso7092_1')
        finally:
            _teardown(dialog)


# ── commit ─────────────────────────────────────────────────────────────

class TestCommit:
    def test_ok_one_write_one_undo(self, window, qapp):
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
            assert text.rstrip().endswith(SCREW_LINE), text
            assert text.count('insert_fastener(') == 1
            assert _instances(window)[-1] == 'iso4762_1'
            solve = M.current_assembly(window)._last_solve
            assert not M.did_not_settle(solve, 'iso4762_1')
            window._undo()
            _settle(qapp, 8)
            assert window._editor.text() == before
        finally:
            _teardown(dialog)

    def test_ok_named_washer(self, window, qapp):
        _load(window, qapp)
        writes = _count_writes(window)
        dialog = _open(window, qapp, picks=(('plate', 'H1.wall'),))
        try:
            _set(dialog, qapp, std='ISO7092', name='w1')
            dialog._ok.click()
            _settle(qapp, 8)
            assert len(writes) == 1
            assert re.search(
                r"^asm\.insert_fastener\('ISO7092', size='M3', "
                r"hole=\(plate, 'H1'\), name='w1'\)$",
                window._editor.text(), re.M), window._editor.text()
            assert 'w1' in _instances(window)
        finally:
            _teardown(dialog)

    def test_rebuild_failure_rolls_back_with_plain_reason(
            self, window, qapp, monkeypatch):
        _load(window, qapp)
        before = window._editor.text()
        outcome = SimpleNamespace(should_roll_back=True,
                                  message='rebuild failed.')
        monkeypatch.setattr(M, 'run_after_edit', lambda w: outcome)
        refused = M.apply_insert_fastener_to_window(window, _spec())
        _settle(qapp, 8)
        assert isinstance(refused, M.Refusal)
        assert str(refused) == M.UNCHANGED.format(error='rebuild failed')
        _plain(str(refused))
        assert window._editor.text() == before
        assert 'iso4762_1' not in _instances(window)

    def test_unsettled_seat_rolls_back(self, window, qapp, monkeypatch):
        _load(window, qapp)
        before = window._editor.text()
        real = M.did_not_settle
        calls = []

        def second_fails(solve, name):
            calls.append(name)
            return True if len(calls) > 1 else real(solve, name)

        monkeypatch.setattr(M, 'did_not_settle', second_fails)
        refused = M.apply_insert_fastener_to_window(window, _spec())
        _settle(qapp, 8)
        assert isinstance(refused, M.Refusal)
        assert str(refused) == M.NOT_SETTLED_AFTER.format(
            name='iso4762_1', inst='lid', hole='H2')
        assert window._editor.text() == before

    def test_refused_spec_writes_nothing(self, window, qapp):
        _load(window, qapp)
        before = window._editor.text()
        writes = _count_writes(window)
        refused = M.apply_insert_fastener_to_window(
            window, _spec('plate', 'H1', 'ISO7089', 'M3'))
        assert isinstance(refused, M.Refusal)
        assert str(refused).startswith('An ISO 7089 M3 washer is 7 mm')
        assert writes == [] and window._editor.text() == before

    @pytest.mark.parametrize('how', ['click', 'escape'])
    def test_cancel_writes_nothing(self, window, qapp, how):
        _load(window, qapp)
        before = window._editor.text()
        writes = _count_writes(window)
        dialog = _open(window, qapp)
        try:
            _set(dialog, qapp, name='cap1')
            assert dialog._ok.isEnabled()
            if how == 'click':
                dialog._cancel.click()
            else:
                QTest.keyClick(dialog, Qt.Key.Key_Escape)
            _settle(qapp)
            assert window._editor.text() == before
            assert writes == []
            assert _instances(window) == ['plate', 'blank', 'lid']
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
            assert len(keys) >= 6, texts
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

def _live_equals_fresh(window, qapp, sequence=('13px', '26px', '13px')):
    _load(window, qapp)

    def fresh(font_spec):
        _chrome(qapp, font_spec)
        dialog = _open(window, qapp)
        try:
            _settle(qapp, 8)
            return dialog.size()
        finally:
            _teardown(dialog)

    sizes = {spec: fresh(spec) for spec in ('13px', '26px')}
    path = []
    _chrome(qapp, sequence[0])
    dialog = _open(window, qapp)
    try:
        _settle(qapp, 8)
        path.append(sequence[0])
        for spec in sequence[1:]:
            _chrome(qapp, spec)
            _settle(qapp, 8)
            path.append(spec)
            want = sizes[spec]
            assert dialog.size() == want, (
                f'after {" -> ".join(path)} is '
                f'{dialog.width()}x{dialog.height()}; a fresh {spec} open is '
                f'{want.width()}x{want.height()}')
            if spec == '26px':
                _assert_labels_unclipped(dialog)
                length = next(
                    (lb for lb in dialog.findChildren(QLabel)
                     if str(lb.text() or '').replace('&', '', 1)
                     == 'Length (mm)'),
                    None)
                assert length is not None
                advance = int(QFontMetrics(length.font()).horizontalAdvance(
                    'Length (mm)'))
                assert int(length.minimumWidth()) >= advance, (
                    length.minimumWidth(), advance, dialog.font().pixelSize())
    finally:
        _teardown(dialog)
        _chrome(qapp, '13px')


class TestTypography:
    def test_live_13_26_13_this_cell(self, window, qapp):
        _live_equals_fresh(window, qapp)

    def test_live_13_26_13_dejavu(self, window, qapp, request):
        if not _dejavu():
            _relaunch(request.node.nodeid, dpi=_process_dpi(), dejavu=True)
            return
        _live_equals_fresh(window, qapp)

    def test_live_26_13_26_this_cell(self, window, qapp):
        _live_equals_fresh(window, qapp, sequence=('26px', '13px', '26px'))

    def test_live_26_13_26_dejavu(self, window, qapp, request):
        if not _dejavu():
            _relaunch(request.node.nodeid, dpi=_process_dpi(), dejavu=True)
            return
        _live_equals_fresh(window, qapp, sequence=('26px', '13px', '26px'))

    def test_lock_ignores_stale_size_hint(self, window, qapp, monkeypatch):
        """sizeHint may still report 26 px after a live shrink; lock must not."""
        _load(window, qapp)
        _chrome(qapp, '13px')
        dialog = _open(window, qapp)
        try:
            _settle(qapp, 8)
            stale = 409
            real = QLabel.sizeHint

            def wide(self):
                hint = real(self)
                return QSize(stale, int(hint.height()))

            monkeypatch.setattr(QLabel, 'sizeHint', wide)
            dialog._lock_form_label_widths()
            locked = []
            for label in dialog.findChildren(QLabel):
                if label is getattr(dialog, '_note', None):
                    continue
                if label.buddy() is None:
                    continue
                shown = str(label.text() or '').replace('&', '', 1)
                if not shown:
                    continue
                advance = int(QFontMetrics(label.font()).horizontalAdvance(
                    shown))
                margins = label.contentsMargins()
                need = advance + int(margins.left()) + int(margins.right())
                got = int(label.minimumWidth())
                locked.append((shown, got, need))
                assert got == need, (shown, got, need, stale)
                assert got < stale, (shown, got, stale)
            assert locked
        finally:
            _teardown(dialog)
            _chrome(qapp, '13px')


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
        _assert_labels_unclipped(dialog)
        _assert_ready_note_no_scrollbar(dialog)
        _assert_buttons_clear_of_body(dialog)
        _assert_frame_and_buttons_on_screen(dialog)
        if live_grow:
            # Grows upward: the bottom edge (and OK / Cancel) stay put.
            frame = dialog.frameGeometry()
            margin = max(0, min(60, available.height() - frame.height() - 40))
            dialog.move(dialog.x(), dialog.y() + (
                available.y() + available.height() - margin) - (
                frame.y() + frame.height()))
            _settle(qapp, 4)
            bottom = dialog.frameGeometry().bottom()
            ok_y = dialog._ok.mapToGlobal(dialog._ok.rect().topLeft()).y()
            # A field change re-fits the note and keeps the bottom edge,
            # then a refusal grows the note upward.
            _set(dialog, qapp, hole='H1')
            assert dialog._ok.isEnabled()
            assert dialog.frameGeometry().bottom() == bottom
            held = dialog.frameGeometry()
            dialog._anchored_bottom = held.y() + held.height()
            try:
                dialog.set_status(refusal_strings()[-1])
                dialog._keep_bottom_edge()
            finally:
                dialog._anchored_bottom = None
            _settle(qapp, 8)
            assert dialog.frameGeometry().bottom() == bottom
            assert dialog._ok.mapToGlobal(
                dialog._ok.rect().topLeft()).y() == ok_y
            _park_bottom(dialog, qapp)
            _assert_note_reaches_hfw(dialog)
            _assert_labels_unclipped(dialog)
            _assert_buttons_clear_of_body(dialog)
            _assert_frame_and_buttons_on_screen(dialog)
        else:
            long_note = ' '.join([refusal_strings()[-1]] * 12)
            summary = M.ready_note(
                _spec(std='ISO7092', name='a_rather_long_washer_name'),
                'a_rather_long_washer_name', 'iso4762_1')
            for text in refusal_strings() + (summary, long_note):
                dialog.set_status(text)
                _park_bottom_right(dialog, qapp)
                _settle(qapp, 4)
                _plain(dialog._error or dialog._note.text())
                _assert_note_reaches_hfw(dialog)
                _assert_labels_unclipped(dialog)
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


def _park_every_note(window, qapp, monkeypatch, font_spec):
    monkeypatch.setattr(
        QScreen, 'availableGeometry', lambda self: QRect(0, 0, 533, 533))
    _load(window, qapp)
    _chrome(qapp, font_spec)
    dialog = _open(window, qapp)
    try:
        _settle(qapp, 8)

        def after():
            _settle(qapp, 8)
            _assert_frame_and_buttons_on_screen(dialog)
            _assert_note_reaches_hfw(dialog)
            _assert_labels_unclipped(dialog)
            if (font_spec == '26px' and dialog._ok.isEnabled()
                    and str(dialog._note.text() or '').startswith('Seats ')):
                _assert_ready_note_no_scrollbar(dialog)
            _assert_buttons_clear_of_body(dialog)

        # Every live note the fields can produce, parked bottom-right.
        for fields in ({'inst': 'plate', 'hole': 'H1', 'std': 'ISO7089'},
                       {'std': 'ISO7380', 'size': 'M5'},
                       {'std': 'ISO4762', 'size': 'M3'},
                       {'name': '9 bad'}, {'name': 'lid'}, {'name': ''},
                       {'std': 'ISO7092'}, {'inst': 'lid', 'hole': 'H2'}):
            _park_bottom_right(dialog, qapp)
            _set(dialog, qapp, **fields)
            after()
            _plain(dialog._note.text())
        long_note = ' '.join([refusal_strings()[-1]] * 12)
        for text in refusal_strings() + (long_note,):
            _park_bottom_right(dialog, qapp)
            dialog.set_status(text)
            after()
            _plain(dialog._error or dialog._note.text())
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
