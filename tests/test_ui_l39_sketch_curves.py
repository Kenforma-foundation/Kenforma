"""
tests/test_ui_l39_sketch_curves.py
==================================
Ctrl+K Style Spline… and Pierce… — typed forms over the shipped
``Sketch.style_spline`` (#3625) and ``Sketch.pierce`` (#3633), no API
change.

Pins: two commands on one module (cmd_93); Style Spline seeds its
control-point table from the real sketch picks (a non-first pick), shows
at most five rows and scrolls, and a new row scrolls into view; Pierce
seeds the point from the picked point and the edge from the picked model
edges (a non-first pick that crosses the sketch); plain live refusals keep
OK off; a build-only run of the edited file before the write; one undo
step; a mangled write is rolled back; Cancel / Esc write nothing and clear
the ghost; unique mnemonics; 13 -> 26 -> 13 px live == fresh on box and
DejaVu fonts; DPI 144 / 533x533 note and table cells; palette top-1 moves
pinned.

Real KenformaMainWindow at 1400x900 (no GL). DPI 144 and DejaVu-only
cells relaunch this file's own node in a subprocess
(``L39_672_CHILD``). No display marker. One-line QLabel painted text is
pinned by grab (full text, one line) at 13 px and 26 px; numeric cells
are grabbed with multi-digit values at 26 px.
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
from PyQt6.QtGui import QFont, QImage, QKeySequence, QPalette, QScreen  # noqa: E402
from PyQt6.QtTest import QTest  # noqa: E402
from PyQt6.QtWidgets import (  # noqa: E402
    QApplication, QDialog, QDialogButtonBox, QFormLayout, QLabel, QWidget,
)

from kenforma.ui.mainwindow import KenformaMainWindow  # noqa: E402
from ._ui_window import closing, without_gl  # noqa: E402

try:
    import kenforma.ui.product_sketch_curves as SC  # noqa: E402
    import kenforma.ui.product_sketch_curves_dialog as SD  # noqa: E402
    _API = True
except ImportError:
    _API = False

REPO = Path(__file__).resolve().parents[1]
CMD_MODULE = 'kenforma.ui.product_commands.cmd_93_sketch_curves'
CHILD = 'L39_672_CHILD'
STYLE_TITLE = 'Style Spline\u2026'
PIERCE_TITLE = 'Pierce\u2026'

# Main's top-1 for these moves to the new rows (second place keeps main's
# leader): 'ier' was 'Insert face id', 'pie' was 'Linear Sketch Pattern\u2026',
# 'e sp' was 'Sweep\u2026', 'le s' was 'Variable Size Fillet\u2026'.
MOVED = {
    'e sp': ('Sweep\u2026', STYLE_TITLE),
    'le s': ('Variable Size Fillet\u2026', STYLE_TITLE),
    'ier': ('Insert face id', PIERCE_TITLE),
    'pie': ('Linear Sketch Pattern\u2026', PIERCE_TITLE),
}
# cmd_92 (3D Sketch) is on main (#4667). It stays in this list so the
# acked four-query MOVED table is unchanged; 'spline' is pinned in
# LEADS here and as KEEP on test_ui_l39_sketch_3d.py. Extra queries
# that 3D Sketch now cedes ('spline', 'splin', 'pline', 'plin'; 'e sp'
# second place is 3D Sketch… not Sweep…) are listed in the PR body.
OPEN_SIBLINGS = ('cmd_89_', 'cmd_91_', 'cmd_92_', 'cmd_94_')
LEADS = (('style spline', STYLE_TITLE), ('style', STYLE_TITLE),
         ('spline', STYLE_TITLE), ('bezier curve', STYLE_TITLE),
         ('control polygon', STYLE_TITLE), ('pierce', PIERCE_TITLE),
         ('pierce relation', PIERCE_TITLE))
KEEP = (('sketch', 'Pick a Face'), ('sk', 'Pick a Face'),
        ('curve', 'Face Curves\u2026'), ('relation', 'Add Relations Automatically'))

STYLE_SRC = """\
from kenforma.units import mm
from kenforma.part import Part

part = Part(name='plate')

@part.sketch(part.XY_plane)
def sketch(sk):
    A = sk.point(0.0 * mm, 0.0 * mm, name='A')
    B = sk.point(10.0 * mm, 0.0 * mm, name='B')
    L1 = sk.line(A, B)
    C = sk.point(20.0 * mm, 15.0 * mm, name='C')
    D = sk.point(35.0 * mm, 15.0 * mm, name='D')
    E = sk.point(45.0 * mm, 0.0 * mm, name='E')
    return sk

profile = sketch()
"""
STYLE_NAMED = STYLE_SRC.replace(
    '    return sk\n',
    "    sk.style_spline([(0.0 * mm, 5.0 * mm), (5.0 * mm, 9.0 * mm),\n"
    "                     (9.0 * mm, 9.0 * mm), (12.0 * mm, 5.0 * mm)],\n"
    "                    degree=3, name='SS1')\n"
    "    sk.style_spline([(0.0 * mm, 8.0 * mm), (5.0 * mm, 12.0 * mm),\n"
    "                     (9.0 * mm, 12.0 * mm), (12.0 * mm, 8.0 * mm)])\n"
    '    return sk\n')
STYLE_INCH = STYLE_SRC.replace(
    'from kenforma.units import mm', 'from kenforma.units import inch'
).replace(' * mm', ' * inch')
PIERCE_SRC = """\
from kenforma.units import mm
from kenforma.part import Part

part = Part(name='plate')

@part.sketch(part.XY_plane, name='Base')
def base(sk):
    a = sk.point(-10.0 * mm, -10.0 * mm, name='a')
    b = sk.point(10.0 * mm, -10.0 * mm, name='b')
    c = sk.point(10.0 * mm, 10.0 * mm, name='c')
    d = sk.point(-10.0 * mm, 10.0 * mm, name='d')
    sk.line(a, b)
    sk.line(b, c)
    sk.line(c, d)
    sk.line(d, a)
    return sk

profile = base()
part.extrude(profile, depth=20.0 * mm, name='Box')

@part.sketch(part.XZ_plane, name='Cut')
def cut(sk):
    P = sk.point(3.0 * mm, 4.0 * mm, name='P')
    Q = sk.point(-6.0 * mm, 12.0 * mm, name='Q')
    return sk

section = cut()
"""
#: Fake edges (no OpenCASCADE): ident -> (start, end) in mm, world.
FAKE = {
    'Box.bottom.edge_0': ((10.0, -10.0, 0.0), (10.0, 10.0, 0.0)),   # crosses y=0
    'Box.top.edge_1': ((-10.0, -10.0, 20.0), (-10.0, 10.0, 20.0)),  # crosses y=0
    'Box.side.edge_2': ((10.0, -10.0, 0.0), (10.0, -10.0, 20.0)),   # parallel
    'Box.top.edge_3': ((0.0, 5.0, 0.0), (0.0, 9.0, 0.0)),           # misses
}
CROSS_UV = {'Box.bottom.edge_0': (0.010, 0.0), 'Box.top.edge_1': (-0.010, 0.020)}


def _require_api():
    assert _API, 'Style Spline… / Pierce… are missing on this pin'


def _has_occ() -> bool:
    try:
        import OCC.Core.BRepBuilderAPI  # noqa: F401
    except Exception:
        return False
    return True


def _plain(text: str) -> None:
    body = text or ''
    for bad in ('sk.', 'PierceError', 'ValueError', 'Execution error:',
                'Traceback', 'style_spline', 'named_edge', 'ConstraintExpr'):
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


def _fontconfig_file() -> str:
    conf = REPO / 'ci' / 'probe' / 'dejavu-only.conf'
    Path('/tmp/kf-probe-fc-dejavu').mkdir(parents=True, exist_ok=True)
    return str(conf)


def _cell_ready(dpi: int) -> bool:
    """True when this process is the FONTCONFIG_FILE child at *dpi*."""
    return _process_dpi() == dpi and bool(os.environ.get('FONTCONFIG_FILE'))


def _relaunch(nodeid, *, dpi=None, dejavu=False, timeout: int = 300):  # noqa: ARG001
    env = os.environ.copy()
    if dpi is None:
        env.pop('QT_FONT_DPI', None)
    else:
        env['QT_FONT_DPI'] = str(dpi)
    env['QT_QPA_PLATFORM'] = os.environ.get('QT_QPA_PLATFORM') or 'offscreen'
    env['PYTHONDONTWRITEBYTECODE'] = '1'
    env[CHILD] = '1'
    # Every relaunch / DPI-144 cell uses the hardware runner's DejaVu set.
    env['FONTCONFIG_FILE'] = _fontconfig_file()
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
    return QRect(widget.mapTo(host, widget.rect().topLeft()), widget.size())


def _assert_buttons_clear_of_body(dialog):
    box = _mapped_rect(dialog.findChild(QDialogButtonBox), dialog)
    parts = [dialog._note_scroll] + list(dialog._body_fields())
    for widget in parts:
        r = _mapped_rect(widget, dialog)
        assert box.intersected(r).isEmpty(), (box.getRect(), r.getRect())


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
    settings_file = tmp_path / 'l39-sketch-curves.ini'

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


def _sit(window, qapp, source=None, plane='xy', run=False) -> dict:
    window._editor.setText(STYLE_SRC if source is None else source)
    if run:
        window._run_now_after_edit()
        _settle(qapp, 6)
        assert window._last_part is not None
    window._sketch_on_standard(plane)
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


def _fake_edges(window, edges=FAKE):
    """Name fake straight edges on the run part (no OpenCASCADE)."""
    part = window._last_part

    def named_edge(ident, _edges=edges):
        if ident not in _edges:
            raise KeyError(ident)
        start, end = _edges[ident]
        return SimpleNamespace(
            identifier=ident, start=start, end=end,
            frame=lambda: SimpleNamespace(kind='line'))

    part.named_edge = named_edge
    return part


def _pick_edges(window, *idents):
    window._selected_edge_identifiers = tuple(idents)
    window._selected_edge_identifier = idents[0] if idents else ''


def _open(window, qapp, kind='style'):
    _require_api()
    opener = SD.open_style_spline if kind == 'style' else SD.open_pierce
    dialog = opener(window)
    assert dialog is not None
    _settle(qapp, 6)
    return dialog


def _call_lines(text: str, fn: str) -> list:
    return [ln.strip() for ln in text.splitlines()
            if ln.strip().startswith(fn)]


def _install_overlay(window, monkeypatch):
    """A real SketchOverlay behind the GL-less viewport (no GL context)."""
    from kenforma.ui.sketch_overlay import SketchOverlay

    gl = QWidget()
    gl._overlay = SketchOverlay()
    monkeypatch.setattr(window._viewport, '_gl_widget', gl, raising=False)
    window._l39_672_gl = gl
    return gl._overlay


def _set_rows(dialog, qapp, rows):
    while len(dialog._rows) < len(rows):
        dialog.add_point()
    while len(dialog._rows) > len(rows):
        dialog.remove_point()
    for texts, fields in zip(rows, dialog._rows):
        for text, field in zip(texts, fields):
            field.setText(text)
    _settle(qapp, 4)


GOOD = (('0', '0'), ('10', '20'), ('30', '20'), ('40', '0'))


def _complete_rows(table) -> int:
    """Rows whose whole rect is inside the table viewport."""
    view = table.viewport().rect()
    count = 0
    for row in range(table.rowCount()):
        y = table.rowViewportPosition(row)
        h = table.rowHeight(row)
        if y >= 0 and y + h <= view.height():
            count += 1
    return count


# ── literals / parsing (no window) ───────────────────────────────────────

class TestLiterals:
    def test_titles_keys_and_copy(self):
        _require_api()
        assert SC.TITLE_STYLE == STYLE_TITLE
        assert SC.TITLE_PIERCE == PIERCE_TITLE
        assert (SC.KEY_STYLE, SC.KEY_PIERCE) == (
            'sketch_style_spline', 'sketch_pierce')
        assert SC.TABLE_ROWS == 5 and SC.DEGREES == (3, 5, 7)
        assert SC.NAME_FLOOR_SAMPLE == 'guide_rail'
        assert len(SC.NAME_FLOOR_SAMPLE) == 10
        assert SC.STEP_SHORT.startswith('STEP export refuses')
        assert '\u200b' not in SC.wrap_note_name('SS1')
        assert '\u200b' in SC.wrap_note_name('bracket_outline_left_hand')
        for text in SC.refusal_strings():
            _plain(text)
            assert text.strip() == text and '  ' not in text

    def test_parse_cell_and_name(self):
        _require_api()
        assert SC.parse_cell('12.5', 'mm', 'X', 2) == (0.0125, '')
        assert SC.parse_cell('', 'mm', 'Y', 3) == (None, 'Type Y on point 3.')
        value, note = SC.parse_cell('abc', 'mm', 'X', 2)
        assert value is None and 'X on point 2' in note
        assert SC.parse_cell('1,5', 'mm', 'X', 1)[0] is None
        assert SC.parse_cell('nan', 'mm', 'X', 1)[0] is None
        assert SC.parse_cell('1', 'inch', 'X', 1)[0] == pytest.approx(0.0254)
        assert SC.parse_name('  SS9 ', ('SS1',)) == ('SS9', '')
        assert SC.parse_name('', ())[0] is None
        assert SC.parse_name('SS1', ('SS1',))[1] == SC.NAME_TAKEN.format(
            name='SS1')

    def test_names_read_from_the_sitting_function(self):
        _require_api()
        placed = SimpleNamespace(
            kind='plane', identifier='XY', frame=None, handle=None)
        assert SC.default_style_name(()) == 'SS1'
        assert SC.default_style_name(('SS1', 'SS2')) == 'SS3'
        # The unnamed call takes the kernel's own auto name SS0.
        got = SC.style_spline_names(STYLE_NAMED, placed)
        assert set(got) == {'SS1', 'SS0'}

    def test_validate_style_order_and_kernel(self):
        _require_api()
        rows = [('0', '0'), ('1', '1'), ('2', '1'), ('3', '0')]
        spec, note = SC.validate_style(rows, 3, 'S', 'mm')
        assert note == '' and spec.degree == 3 and len(spec.points_si) == 4
        assert SC.validate_style(rows[:3], 3, 'S', 'mm')[1] == SC.TOO_FEW.format(
            degree=3, need=4, have=3)
        assert SC.validate_style(rows, 5, 'S', 'mm')[1] == SC.TOO_FEW.format(
            degree=5, need=6, have=4)
        twin = [('0', '0'), ('1', '1'), ('1', '1'), ('3', '0')]
        assert SC.validate_style(twin, 3, 'S', 'mm')[1] == SC.SAME_PLACE.format(
            a=2, b=3)
        many = [(str(i), str(i % 3)) for i in range(SC.MAX_POINTS + 1)]
        assert SC.validate_style(many, 3, 'S', 'mm')[1] == SC.TOO_MANY.format(
            most=SC.MAX_POINTS)
        made = SC.dry_style_spline(spec.points_si, 3, 'S')
        assert made.name == 'S' and made.degree == 3

    def test_kernel_refusals_become_plain_words(self):
        _require_api()
        err = ValueError(
            "Execution error: sk.style_spline 'S' has coincident "
            'consecutive control points.')
        assert SC._plain_style_error(err) == SC.SAME_PLACE_KERNEL
        err = ValueError("Style spline 'S' already exists in sketch")
        assert SC._plain_style_error(err, name='S') == SC.NAME_TAKEN.format(
            name='S')
        assert SC._plain_style_error(ValueError('boom')) == ''


# ── discovery / palette / hygiene ────────────────────────────────────────

def _sweep_queries() -> list:
    out = set()
    for words in (STYLE_TITLE.rstrip('\u2026'), PIERCE_TITLE.rstrip('\u2026'),
                  *SC.STYLE_KEYWORDS, *SC.PIERCE_KEYWORDS):
        words = words.lower()
        for i in range(len(words)):
            for j in range(i + 1, len(words) + 1):
                query = words[i:j].strip()
                if query:
                    out.add(query)
    return sorted(out)


class TestDiscovery:
    def test_two_rows_one_module(self):
        _require_api()
        found = {cmd.spec.key: cmd for cmd in _discovered()}
        for key, title in ((SC.KEY_STYLE, STYLE_TITLE),
                           (SC.KEY_PIERCE, PIERCE_TITLE)):
            assert key in found, f'{title} is missing on this pin'
            spec = found[key].spec
            assert spec.title == title
            assert spec.group == 'Sketch'
            assert spec.contexts == frozenset(('part',))
            assert found[key].origin.endswith('.cmd_93_sketch_curves')
            assert key not in {s.key for s in COMMAND_REGISTRY}

    def test_palette_leads_and_main_parity(self):
        _require_api()
        specs = [r.spec for r in _discovered()] + list(COMMAND_REGISTRY)
        for query, title in LEADS:
            top = [r.title for r in filter_commands(query, specs)]
            assert top[0] == title, (query, top[:3])
        for query, keep in KEEP:
            top = [r.title for r in filter_commands(query, specs)]
            assert top[0] == keep, (query, top[:3])

    def test_palette_sweep_moves_exactly_the_moved_table(self):
        _require_api()
        # The sibling commands open when this was cut (cmd_89 / 91 / 92 /
        # 94) are left out so MOVED is measured against main alone, and
        # does not change with the order they merge in; each of them pins
        # what it moves itself.
        rows = [r for r in _discovered()
                if not r.origin.rsplit('.', 1)[-1].startswith(OPEN_SIBLINGS)]
        new = [r.spec for r in rows] + list(COMMAND_REGISTRY)
        old = [s for s in new if s.title not in (STYLE_TITLE, PIERCE_TITLE)]
        moved = {}
        for query in _sweep_queries():
            before = filter_commands(query, old)
            after = filter_commands(query, new)
            if before and after[0].title != before[0].title:
                assert after[0].title in (STYLE_TITLE, PIERCE_TITLE), query
                assert after[1].title == before[0].title, (query, after[:3])
                moved[query] = (before[0].title, after[0].title)
        assert moved == MOVED

    def test_gates_by_context(self, window, qapp):
        _require_api()
        found = {cmd.spec.key: cmd for cmd in _discovered()}
        style, pierce = found[SC.KEY_STYLE], found[SC.KEY_PIERCE]
        window._editor.setText(PIERCE_SRC)
        _settle(qapp)
        for row in (style, pierce):
            assert row.disabled_reason(window) == SC.NO_SKETCH
            assert row.spec.enabled(window) is False
        writes = _count_writes(window)
        assert SD.open_style_spline(window) is None
        assert SD.open_pierce(window) is None
        assert writes == []
        _sit(window, qapp, PIERCE_SRC, 'xz')           # sketch, file not run
        window._last_part = None
        assert style.disabled_reason(window) == ''
        assert style.spec.enabled(window) is True
        assert pierce.disabled_reason(window) == SC.NEED_RUN
        assert pierce.spec.enabled(window) is False
        _sit(window, qapp, PIERCE_SRC, 'xz', run=True)
        assert pierce.disabled_reason(window) == ''
        assert pierce.spec.enabled(window) is True
        _sit(window, qapp, STYLE_SRC.replace(
            "    A = sk.point(0.0 * mm, 0.0 * mm, name='A')\n", '').replace(
            "    B = sk.point(10.0 * mm, 0.0 * mm, name='B')\n", '').replace(
            '    L1 = sk.line(A, B)\n', '').replace(
            "    C = sk.point(20.0 * mm, 15.0 * mm, name='C')\n", '').replace(
            "    D = sk.point(35.0 * mm, 15.0 * mm, name='D')\n", '').replace(
            "    E = sk.point(45.0 * mm, 0.0 * mm, name='E')\n", ''),
            run=True)
        assert pierce.disabled_reason(window) == SC.NO_POINTS
        asm = SimpleNamespace(
            _mate_result=SimpleNamespace(assembly=object()),
            _viewport=SimpleNamespace(sketch_plane=object()))
        assert SC.sketch_disabled_reason(asm) == SC.ASSEMBLY_REFUSAL
        assert SC.pierce_disabled_reason(asm) == SC.ASSEMBLY_REFUSAL
        assert SC.sketch_disabled_reason(None) == SC.ASSEMBLY_REFUSAL


class TestImportHygiene:
    def test_subprocess_import_leaves_dialog_qtwidgets_and_occ_out(self):
        _require_api()
        script = (
            'import sys\n'
            f'import {CMD_MODULE} as cmd\n'
            "assert 'PyQt6.QtWidgets' not in sys.modules\n"
            'assert len(cmd.PRODUCT_COMMANDS) == 2\n'
            "assert 'kenforma.ui.product_sketch_curves_dialog' "
            'not in sys.modules\n'
            "assert not any(m.startswith('OCC') for m in sys.modules)\n"
            'print("ok")\n')
        proc = subprocess.run([sys.executable, '-c', script], cwd=str(REPO),
                              capture_output=True, text=True, timeout=120,
                              env={**os.environ, 'PYTHONPATH': str(REPO)})
        assert proc.returncode == 0 and proc.stdout.strip() == 'ok', (
            proc.stdout + proc.stderr)

    def test_bind_does_not_import_dialog(self):
        _require_api()
        sys.modules.pop('kenforma.ui.product_sketch_curves_dialog', None)
        SC.bind_style(SimpleNamespace())
        SC.bind_pierce(SimpleNamespace())
        # bind() hands back a closure and imports nothing.
        assert 'kenforma.ui.product_sketch_curves_dialog' not in sys.modules
        import importlib
        importlib.import_module('kenforma.ui.product_sketch_curves_dialog')


# ── Style Spline ─────────────────────────────────────────────────────────

class TestStyleSeed:
    def test_non_first_pick_seeds_points_in_pick_order(self, window, qapp):
        by = _sit(window, qapp)
        # The first pick is a line: ignored. Points follow in pick order.
        _pick(window, by, 'L1', 'E', 'C', 'D', 'B')
        dialog = _open(window, qapp)
        try:
            assert dialog.row_texts() == (
                ('45', '0'), ('20', '15'), ('35', '15'), ('10', '0'))
            assert dialog._ok.isEnabled()
            assert SC.COPIED_NOTE in dialog._note.text()
            assert dialog._name.text() == 'SS1'
            assert dialog.degree() == 3
        finally:
            _teardown(dialog)

    def test_no_pick_opens_with_empty_rows_and_ok_off(self, window, qapp):
        by = _sit(window, qapp)
        _pick(window, by, 'L1')
        dialog = _open(window, qapp)
        try:
            assert len(dialog._rows) == 4
            assert dialog.row_texts() == (('', ''),) * 4
            assert not dialog._ok.isEnabled()
            assert dialog._error == SC.NEED_CELL.format(axis='X', n=1)
            assert SC.COPIED_NOTE not in dialog._note.text()
        finally:
            _teardown(dialog)

    def test_default_name_skips_names_in_the_file(self, window, qapp):
        _sit(window, qapp, STYLE_NAMED)
        dialog = _open(window, qapp)
        try:
            assert dialog._name.text() == 'SS2'
            dialog._name.setText('SS1')
            _settle(qapp)
            assert not dialog._ok.isEnabled()
            assert dialog._error == SC.NAME_TAKEN.format(name='SS1')
            dialog._name.setText('SS0')
            _settle(qapp)
            assert dialog._error == SC.NAME_TAKEN.format(name='SS0')
        finally:
            _teardown(dialog)


LIVE = (
    (dict(name=''), SC.NEED_NAME),
    (dict(name='SS7', rows=(('0', '0'), ('1', 'x'), ('2', '1'), ('3', '0'))),
     'Y on point 2 must be a number in mm.'),
    (dict(rows=(('0', '0'), ('1', ''), ('2', '1'), ('3', '0'))),
     'Type Y on point 2.'),
    (dict(rows=(('0', '0'), ('1', '1'), ('1', '1'), ('3', '0'))),
     'Points 2 and 3 are in the same place. Move one of them or remove it.'),
    (dict(rows=(('0', '0'), ('1', '1'), ('2', '1'))),
     'A degree 3 style spline needs at least 4 points; this has 3.'),
    (dict(rows=GOOD, degree=5),
     'A degree 5 style spline needs at least 6 points; this has 4.'),
)


class TestStyleLive:
    @pytest.mark.parametrize('case,note', LIVE)
    def test_refusal_keeps_ok_off_and_recovers(self, window, qapp, case, note):
        by = _sit(window, qapp)
        _pick(window, by, 'B', 'C', 'D', 'E')
        dialog = _open(window, qapp)
        try:
            assert dialog._ok.isEnabled()
            dialog._name.setText(case.get('name', 'SS7'))
            if 'degree' in case:
                dialog._degree.setCurrentIndex(
                    dialog._degree.findData(case['degree']))
                while len(dialog._rows) > len(case['rows']):
                    dialog.remove_point()
            _set_rows(dialog, qapp, case.get('rows', GOOD))
            assert not dialog._ok.isEnabled(), dialog._note.text()
            assert dialog._error == note
            _plain(dialog._error)
            dialog._name.setText('SS7')
            _set_rows(dialog, qapp, GOOD)
            if case.get('degree'):
                dialog._degree.setCurrentIndex(dialog._degree.findData(3))
            _set_rows(dialog, qapp, GOOD)
            assert dialog._ok.isEnabled(), dialog._error
        finally:
            _teardown(dialog)

    def test_kernel_refusal_keeps_ok_off_and_is_plain(
            self, window, qapp, monkeypatch):
        import kenforma.sketch as ks
        by = _sit(window, qapp)
        _pick(window, by, 'B', 'C', 'D', 'E')
        dialog = _open(window, qapp)
        try:
            assert dialog._ok.isEnabled()
            calls = []

            def refuse(self, points, degree=3, name=None):
                calls.append((len(points), degree, name))
                raise ValueError('Execution error: boom in the kernel')

            monkeypatch.setattr(ks.Sketch, 'style_spline', refuse)
            dialog._name.setText('SS5')
            _settle(qapp)
            assert calls and calls[-1] == (4, 3, 'SS5')
            assert not dialog._ok.isEnabled()
            assert dialog._error == SC.NOT_BUILT.format(what='spline')
            _plain(dialog._error)
        finally:
            _teardown(dialog)

    def test_the_kernel_runs_on_a_throwaway_sketch(self, window, qapp):
        by = _sit(window, qapp)
        _pick(window, by, 'B', 'C', 'D', 'E')
        dialog = _open(window, qapp)
        try:
            ns: dict = {}
            exec(compile(window._editor.text(), '<l39_672>', 'exec'), ns)
            before = (len(ns['profile']._entities),
                      len(ns['profile']._style_splines))
            made = SC.dry_style_spline(
                ((0.0, 0.0), (0.01, 0.01), (0.02, 0.01), (0.03, 0.0)),
                3, 'SS1')
            assert made.name == 'SS1'
            assert (len(ns['profile']._entities),
                    len(ns['profile']._style_splines)) == before
            assert window._editor.text() == dialog._base
        finally:
            _teardown(dialog)

    def test_degree_pads_rows_and_never_drops_them(self, window, qapp):
        by = _sit(window, qapp)
        _pick(window, by, 'B', 'C', 'D', 'E')
        dialog = _open(window, qapp)
        try:
            dialog._degree.setCurrentIndex(dialog._degree.findData(7))
            _settle(qapp)
            assert len(dialog._rows) == 8
            assert dialog.row_texts()[:4] == (
                ('10', '0'), ('20', '15'), ('35', '15'), ('45', '0'))
            assert not dialog._ok.isEnabled()
            assert dialog._error == 'Type X on point 5.'
            dialog._degree.setCurrentIndex(dialog._degree.findData(3))
            _settle(qapp)
            assert len(dialog._rows) == 8
        finally:
            _teardown(dialog)

    def test_ready_note_is_plain_and_carries_step_and_span_facts(
            self, window, qapp):
        by = _sit(window, qapp)
        _pick(window, by, 'B', 'C', 'D', 'E')
        dialog = _open(window, qapp)
        try:
            text = dialog._note.text()
            _plain(text)
            assert text.startswith("Adds style spline 'SS1': degree 3 "
                                   'through 4 control points, 1 span.')
            assert SC.STEP_NOTE not in text
            assert dialog._step_line.isVisible()
            assert dialog._step_line.text() == SC.STEP_SHORT
            assert SC.STEP_NOTE in dialog._ok.toolTip()
            _set_rows(dialog, qapp, GOOD + (('50', '10'),))
            assert 'through 5 control points, 2 spans.' in dialog._note.text()
        finally:
            _teardown(dialog)

    def test_ghost_shows_curve_and_polygon_then_clears(
            self, window, qapp, monkeypatch):
        by = _sit(window, qapp)
        overlay = _install_overlay(window, monkeypatch)
        _pick(window, by, 'B', 'C', 'D', 'E')
        dialog = _open(window, qapp)
        try:
            curve, polygon = overlay.linked_preview
            assert len(polygon) == 4 and len(curve) > 8
            assert polygon[0] == pytest.approx((0.010, 0.0))
            assert curve[0] == pytest.approx(polygon[0])
            assert curve[-1] == pytest.approx(polygon[-1])
            dialog._name.setText('')
            _settle(qapp)
            assert not overlay.linked_preview
        finally:
            _teardown(dialog)
        assert not overlay.linked_preview


class TestStyleTable:
    def _open_with(self, window, qapp, n):
        by = _sit(window, qapp)
        _pick(window, by, 'B', 'C', 'D', 'E')
        dialog = _open(window, qapp)
        while len(dialog._rows) < n:
            dialog.add_point()
        _settle(qapp, 8)
        return dialog

    def test_table_shows_five_rows_then_scrolls(self, window, qapp):
        dialog = self._open_with(window, qapp, 4)
        try:
            table = dialog._table
            assert _complete_rows(table) == 4
            h4 = table.height()
            for n in (5, 6, 9, 24):
                while len(dialog._rows) < n:
                    dialog.add_point()
                _settle(qapp, 8)
                assert _complete_rows(table) == 5, n
                assert table.height() >= h4
            assert table.height() == dialog._table.height()
            assert table.verticalScrollBar().maximum() > 0
            assert table.horizontalScrollBar().maximum() == 0
            height_5 = table.height()
            dialog.add_point()                            # at MAX_POINTS
            assert len(dialog._rows) == SC.MAX_POINTS
            assert not dialog._add.isEnabled()
            assert table.height() == height_5
        finally:
            _teardown(dialog)

    def test_add_scrolls_the_new_row_into_view(self, window, qapp):
        dialog = self._open_with(window, qapp, 4)
        try:
            table = dialog._table
            for n in range(5, 13):
                dialog.add_point()
                _settle(qapp, 8)
                row = n - 1
                top = table.rowViewportPosition(row)
                assert top >= 0 and top + table.rowHeight(row) <= (
                    table.viewport().height()), (n, top)
                assert table.verticalScrollBar().value() > 0 or n <= 5
        finally:
            _teardown(dialog)

    def test_remove_keeps_numbers_and_one_row(self, window, qapp):
        dialog = self._open_with(window, qapp, 6)
        try:
            dialog._rows[2][0].setFocus()
            _settle(qapp)
            dialog.remove_point()
            assert len(dialog._rows) == 5
            labels = [dialog._table.verticalHeaderItem(i).text()
                      for i in range(5)]
            assert labels == ['1', '2', '3', '4', '5']
            assert dialog._rows[2][0].text() == '45'     # D went, E slid up
            while len(dialog._rows) > 1:
                dialog.remove_point()
            assert len(dialog._rows) == 1
            assert not dialog._remove.isEnabled()
            dialog.remove_point()
            assert len(dialog._rows) == 1
        finally:
            _teardown(dialog)


class TestStyleWrite:
    def test_ok_writes_one_call_one_undo_and_it_builds(self, window, qapp):
        by = _sit(window, qapp)
        _pick(window, by, 'B', 'C', 'D', 'E')
        before = window._editor.text()
        writes = _count_writes(window)
        dialog = _open(window, qapp)
        try:
            assert dialog._ok.isEnabled()
            dialog._ok.click()
            _settle(qapp, 8)
            assert len(writes) == 1
            text = window._editor.text()
            assert text.replace(
                "    sk.style_spline([\n"
                "        (10.0 * mm, 0.0 * mm),\n"
                "        (20.0 * mm, 15.0 * mm),\n"
                "        (35.0 * mm, 15.0 * mm),\n"
                "        (45.0 * mm, 0.0 * mm),\n"
                "    ], degree=3, name='SS1')\n", '') == before
            assert "], degree=3, name='SS1')" in text
            ns: dict = {}
            exec(compile(text, '<l39_672>', 'exec'), ns)
            sketch = ns['profile']
            spline = sketch._style_splines['SS1']
            assert spline.degree == 3 and spline.n_points == 4
            assert [tuple(round(float(v), 9) for v in p)
                    for p in spline.poles_si()] == [
                (0.010, 0.0), (0.020, 0.015), (0.035, 0.015), (0.045, 0.0)]
            window._undo()
            _settle(qapp, 8)
            assert window._editor.text() == before
        finally:
            _teardown(dialog)

    def test_typed_points_degree_five_and_inch(self, window, qapp):
        by = _sit(window, qapp, STYLE_INCH)
        _pick(window, by, 'L1')
        dialog = _open(window, qapp)
        try:
            dialog._degree.setCurrentIndex(dialog._degree.findData(5))
            dialog._name.setText('Rail')
            rows = tuple((str(i), str(i % 2 + 1)) for i in range(7))
            _set_rows(dialog, qapp, rows)
            assert dialog._ok.isEnabled(), dialog._error
            assert 'through 7 control points, 2 spans.' in dialog._note.text()
            dialog._ok.click()
            _settle(qapp, 8)
            text = window._editor.text()
            assert '(0.0 * inch, 1.0 * inch),' in text
            assert '(6.0 * inch, 1.0 * inch),' in text
            assert '], degree=5, name=\'Rail\')' in text
            ns: dict = {}
            exec(compile(text, '<l39_672>', 'exec'), ns)
            assert ns['profile']._style_splines['Rail'].n_points == 7
        finally:
            _teardown(dialog)

    def test_second_spline_in_the_same_sketch(self, window, qapp):
        by = _sit(window, qapp, STYLE_NAMED)
        _pick(window, by, 'B', 'C', 'D', 'E')
        dialog = _open(window, qapp)
        try:
            assert dialog._name.text() == 'SS2'
            dialog._ok.click()
            _settle(qapp, 8)
            text = window._editor.text()
            assert len(_call_lines(text, 'sk.style_spline(')) == 3
            ns: dict = {}
            exec(compile(text, '<l39_672>', 'exec'), ns)
            assert set(ns['profile']._style_splines) >= {'SS1', 'SS2'}
        finally:
            _teardown(dialog)

    def test_write_refuses_a_name_the_file_already_holds(self, window, qapp):
        from kenforma.ui.picking import Refusal
        _sit(window, qapp, STYLE_NAMED)
        before = window._editor.text()
        writes = _count_writes(window)
        for taken in ('SS1', 'SS0'):          # literal name, unnamed call
            spec = SC.StyleSpec(taken, 3, (
                (0.0, 0.0), (0.01, 0.02), (0.02, 0.02), (0.03, 0.0)))
            refused = SC.apply_style_to_window(window, spec)
            assert isinstance(refused, Refusal), taken
            assert SC.NAME_TAKEN.format(name=taken) in str(refused)
        assert writes == [] and window._editor.text() == before

    def test_build_failure_writes_nothing(self, window, qapp, monkeypatch):
        import kenforma.ui.product_symmetric_mate as sym
        by = _sit(window, qapp)
        _pick(window, by, 'B', 'C', 'D', 'E')
        before = window._editor.text()
        seen = []

        def failing(text, **kwargs):
            seen.append((text, kwargs.get('use_cache')))
            return SimpleNamespace(
                success=False, errors=['Execution error: boom in sk.x()'])

        monkeypatch.setattr(sym, '_verify_edited_source', failing)
        writes = _count_writes(window)
        dialog = _open(window, qapp)
        try:
            dialog._ok.click()
            _settle(qapp)
            assert len(seen) == 1 and seen[0][1] is True
            assert 'sk.style_spline(' in seen[0][0]
            assert writes == []
            assert window._editor.text() == before
            assert dialog._error == SC.NOT_BUILT.format(what='spline')
            _plain(dialog._error)
            assert dialog.isVisible()
        finally:
            _teardown(dialog)

    def test_mangled_write_is_rolled_back(self, window, qapp, monkeypatch):
        by = _sit(window, qapp)
        _pick(window, by, 'B', 'C', 'D', 'E')
        before = window._editor.text()
        real = window._apply_text_source_edit

        def mangled(edit):
            real(SC.SourceEdit(
                text=edit.text + '# torn\n', call_line=edit.call_line,
                summary=edit.summary, base=edit.base))

        monkeypatch.setattr(window, '_apply_text_source_edit', mangled)
        dialog = _open(window, qapp)
        try:
            dialog._ok.click()
            _settle(qapp, 8)
            assert window._editor.text() == before
            assert dialog._error == SC.NOT_CHANGED
            assert dialog.isVisible()
        finally:
            _teardown(dialog)

    def test_stale_file_refused_on_ok(self, window, qapp):
        by = _sit(window, qapp)
        _pick(window, by, 'B', 'C', 'D', 'E')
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
            assert dialog._error == SC.STALE.format(title='Style Spline')
        finally:
            _teardown(dialog)


# ── Pierce ───────────────────────────────────────────────────────────────

def _sit_pierce(window, qapp, *picks, edges=('Box.bottom.edge_0',)):
    by = _sit(window, qapp, PIERCE_SRC, 'xz', run=True)
    _fake_edges(window)
    _pick(window, by, *picks)
    _pick_edges(window, *edges)
    return by


class TestPierceSeed:
    def test_picked_point_and_first_crossing_edge_seed_the_form(
            self, window, qapp):
        # Picks: a parallel edge first, then one that misses, then a crossing
        # edge. The first edge that crosses this sketch seeds the field.
        _sit_pierce(window, qapp, 'Q', edges=(
            'Box.side.edge_2', 'Box.top.edge_3', 'Box.top.edge_1',
            'Box.bottom.edge_0'))
        dialog = _open(window, qapp, 'pierce')
        try:
            assert dialog.chosen_point() == 'Q'
            assert dialog._edge.text() == 'Box.top.edge_1'
            assert dialog._ok.isEnabled(), dialog._error
            assert dialog._note.text() == (
                "Pins 'Q' to where 'Box.top.edge_1' crosses this sketch, at "
                '(-10, 20) mm. OK adds the relation (one undo step).')
        finally:
            _teardown(dialog)

    def test_no_pick_defaults_to_the_first_point_and_an_empty_edge(
            self, window, qapp):
        _sit_pierce(window, qapp, edges=())
        dialog = _open(window, qapp, 'pierce')
        try:
            assert dialog.chosen_point() == 'P'
            assert dialog._edge.text() == ''
            assert not dialog._ok.isEnabled()
            assert dialog._error == SC.NEED_EDGE
            names = [dialog._point.itemData(i)
                     for i in range(dialog._point.count())]
            assert names == ['P', 'Q']
            assert dialog._point.itemText(0) == 'P (3, 4 mm)'
        finally:
            _teardown(dialog)

    def test_only_unusable_edges_seed_the_first_and_say_why(
            self, window, qapp):
        _sit_pierce(window, qapp, 'P', edges=(
            'Box.side.edge_2', 'Box.top.edge_3'))
        dialog = _open(window, qapp, 'pierce')
        try:
            assert dialog._edge.text() == 'Box.side.edge_2'
            assert dialog._error == SC.EDGE_PARALLEL.format(
                edge='Box.side.edge_2')
            assert not dialog._ok.isEnabled()
        finally:
            _teardown(dialog)

    def test_a_face_pick_is_not_an_edge(self, window, qapp):
        _sit_pierce(window, qapp, 'P', edges=())
        window.selection.clear()
        window.selection.replace(None, 'Box.top')
        _settle(qapp)
        assert SC.picked_edges(window) == ()
        dialog = _open(window, qapp, 'pierce')
        try:
            assert dialog._edge.text() == ''
        finally:
            _teardown(dialog)


PIERCE_LIVE = (
    ('Box.bottom.edge_0', 'P', ''),
    ('', 'P', SC.NEED_EDGE),
    ('Box.top', 'P', SC.NOT_AN_EDGE.format(text='Box.top')),
    ('Box.top.edge_9', 'P', SC.EDGE_GONE.format(edge='Box.top.edge_9')),
    ('Box.side.edge_2', 'P', SC.EDGE_PARALLEL.format(edge='Box.side.edge_2')),
    ('Box.top.edge_3', 'P', SC.EDGE_MISSES.format(edge='Box.top.edge_3')),
)


class TestPierceLive:
    @pytest.mark.parametrize('edge,point,note', PIERCE_LIVE)
    def test_refusal_keeps_ok_off_and_recovers(
            self, window, qapp, edge, point, note):
        _sit_pierce(window, qapp, 'P', edges=('Box.top.edge_1',))
        dialog = _open(window, qapp, 'pierce')
        try:
            assert dialog._ok.isEnabled()
            dialog._edge.setText(edge)
            _settle(qapp)
            if note:
                assert not dialog._ok.isEnabled()
                assert dialog._error == note
                _plain(dialog._error)
                dialog._edge.setText('Box.top.edge_1')
                _settle(qapp)
            assert dialog._ok.isEnabled(), dialog._error
        finally:
            _teardown(dialog)

    def test_fixed_and_already_pierced_points_are_refused(self, window, qapp):
        src = PIERCE_SRC.replace(
            "    Q = sk.point(-6.0 * mm, 12.0 * mm, name='Q')\n",
            "    Q = sk.point(-6.0 * mm, 12.0 * mm, name='Q')\n"
            "    sk.constrain(sk.fixed_point(P))\n"
            "    sk.constrain(sk.pierce(Q, 'Box.top.edge_1'))\n")
        by = _sit(window, qapp, src, 'xz', run=True)
        _fake_edges(window)
        _pick(window, by, 'P')
        _pick_edges(window, 'Box.bottom.edge_0')
        dialog = _open(window, qapp, 'pierce')
        try:
            assert dialog._error == SC.POINT_FIXED.format(name='P')
            assert not dialog._ok.isEnabled()
            dialog._point.setCurrentIndex(dialog._point.findData('Q'))
            _settle(qapp)
            assert dialog._error == SC.POINT_PIERCED.format(name='Q')
            assert not dialog._ok.isEnabled()
        finally:
            _teardown(dialog)

    def test_nearest_crossing_is_the_one_the_point_is_near(
            self, window, qapp):
        # An edge that crosses twice: the hit nearest the point is used,
        # exactly as the kernel does (not a refusal).
        _sit_pierce(window, qapp, 'P', edges=())
        part = window._last_part
        real = part.named_edge

        def loop(ident):
            if ident != 'Box.top.edge_5':
                return real(ident)
            start, end = (0.0, -10.0, 0.0), (0.0, 10.0, 0.0)
            return SimpleNamespace(
                identifier=ident, start=start, end=end, midpoint=(0, 0, 0),
                frame=lambda: SimpleNamespace(
                    kind='circle', point=(0.0, 0.0, 0.0),
                    axis=(0.0, 0.0, 1.0), radius=0.0))

        part.named_edge = loop
        spec, error = SC.validate_pierce(
            window, 'P', 'Box.bottom.edge_0')
        assert error == '' and spec.uv_si == pytest.approx((0.010, 0.0))
        assert spec.point == 'P' and spec.edge == 'Box.bottom.edge_0'

    def test_readback_uses_the_file_unit(self, window, qapp):
        src = PIERCE_SRC.replace(
            'from kenforma.units import mm', 'from kenforma.units import inch'
        ).replace(' * mm', ' * inch')
        by = _sit(window, qapp, src, 'xz', run=True)
        _fake_edges(window, {'Box.bottom.edge_0': (
            (25.4, -10.0, 0.0), (25.4, 10.0, 0.0))})
        _pick(window, by, 'P')
        _pick_edges(window, 'Box.bottom.edge_0')
        dialog = _open(window, qapp, 'pierce')
        try:
            assert dialog._note.text() == (
                "Pins 'P' to where 'Box.bottom.edge_0' crosses this sketch, "
                'at (1, 0) in. OK adds the relation (one undo step).')
        finally:
            _teardown(dialog)

    def test_a_sketch_off_the_standard_planes_is_refused_plainly(self):
        _require_api()
        got = SC.dry_pierce(SimpleNamespace(), SimpleNamespace(
            kind='plane', identifier='nope', frame=None), 'Box.top.edge_0')
        assert str(got) == SC.NO_FRAME


@pytest.mark.skipif(not _has_occ(), reason='pythonocc-core required')
class TestPierceWriteOcc:
    """Real edges of a real solid: the edited file builds and solves."""

    def _crossing_edge(self, part):
        for face in part.named_faces():
            try:
                edges = list(face.edges)
            except Exception:
                continue
            for edge in edges:
                frame = edge.frame()
                if frame is None or not frame.is_line:
                    continue
                s = [v * 1e-3 for v in edge.start]
                e = [v * 1e-3 for v in edge.end]
                if (abs(s[0] - e[0]) < 1e-6 and abs(s[2] - e[2]) < 1e-6
                        and abs(s[1] - e[1]) > 1e-6 and s[0] > 0
                        and s[2] < 1e-6):
                    return edge.identifier
        raise AssertionError('no edge along Y at x>0, z=0')

    def test_ok_pins_the_point_one_undo_and_it_solves(self, window, qapp):
        by = _sit(window, qapp, PIERCE_SRC, 'xz', run=True)
        edge = self._crossing_edge(window._last_part)
        _pick(window, by, 'P')
        _pick_edges(window, edge)
        before = window._editor.text()
        writes = _count_writes(window)
        dialog = _open(window, qapp, 'pierce')
        try:
            assert dialog._ok.isEnabled(), dialog._error
            dialog._ok.click()
            _settle(qapp, 10)
            assert len(writes) == 1
            text = window._editor.text()
            assert _call_lines(text, 'sk.constrain(sk.pierce(') == [
                f"sk.constrain(sk.pierce(P, {edge!r}))"]
            assert text.replace(
                f"    sk.constrain(sk.pierce(P, {edge!r}))\n", '') == before
            ns: dict = {}
            exec(compile(text, '<l39_672>', 'exec'), ns)
            from kenforma.solver import ConstraintSolver
            sketch = ns['part'].get_feature('Cut').params['sketch']
            result = ConstraintSolver().solve(sketch)
            assert result.converged, result.summary()
            assert result.positions['P'] == pytest.approx(
                (0.010, 0.0), abs=1e-6)
            window._undo()
            _settle(qapp, 8)
            assert window._editor.text() == before
        finally:
            _teardown(dialog)

    def test_an_edge_that_does_not_exist_is_refused_before_any_write(
            self, window, qapp):
        by = _sit(window, qapp, PIERCE_SRC, 'xz', run=True)
        _pick(window, by, 'P')
        _pick_edges(window, 'Box.top.edge_99')
        writes = _count_writes(window)
        dialog = _open(window, qapp, 'pierce')
        try:
            assert dialog._error == SC.EDGE_GONE.format(edge='Box.top.edge_99')
            assert not dialog._ok.isEnabled()
            assert writes == []
        finally:
            _teardown(dialog)


class TestPierceUnboundPoint:
    def test_a_point_the_file_does_not_bind_is_not_offered(
            self, window, qapp):
        src = PIERCE_SRC.replace(
            "P = sk.point(3.0 * mm, 4.0 * mm, name='P')",
            "sk.point(3.0 * mm, 4.0 * mm, name='Free')").replace(
            "Q = sk.point(", "pt = sk.point(").replace("name='Q')", "name='Top')")
        _sit(window, qapp, src, 'xz', run=True)
        names = [str(p.name) for p in SC.named_points(window)]
        assert names == ['pt'], names


class TestPierceWrite:
    def test_emit_is_one_constrain_line_before_the_return(self):
        _require_api()
        placed = SimpleNamespace(
            kind='plane', identifier='XZ', frame=None, handle=None)
        spec = SC.PierceSpec('P', 'Box.bottom.edge_0', (0.01, 0.0))
        edit = SC.emit_pierce(PIERCE_SRC, placed, spec)
        assert not isinstance(edit, SC.Refusal), edit
        lines = edit.text.splitlines()
        i = lines.index(
            "    sk.constrain(sk.pierce(P, 'Box.bottom.edge_0'))")
        assert lines[i + 1] == '    return sk'
        assert edit.call_line == i + 1
        assert edit.text.replace(
            "    sk.constrain(sk.pierce(P, 'Box.bottom.edge_0'))\n",
            '') == PIERCE_SRC

    def test_build_failure_maps_kernel_words_to_plain(
            self, window, qapp, monkeypatch):
        import kenforma.ui.product_symmetric_mate as sym
        _sit_pierce(window, qapp, 'P', edges=('Box.bottom.edge_0',))
        before = window._editor.text()
        cases = (
            ("sk.pierce: edge reference 'Box.bottom.edge_0' cannot be "
             'resolved', SC.EDGE_GONE.format(edge='Box.bottom.edge_0')),
            ('sk.pierce: curve is parallel to the sketch plane',
             SC.EDGE_PARALLEL.format(edge='Box.bottom.edge_0')),
            ('sk.pierce: curve does not cross the sketch plane',
             SC.EDGE_MISSES.format(edge='Box.bottom.edge_0')),
            ('Execution error: boom', SC.NOT_BUILT.format(what='relation')),
        )
        dialog = _open(window, qapp, 'pierce')
        try:
            writes = _count_writes(window)
            for raw, plain in cases:
                monkeypatch.setattr(
                    sym, '_verify_edited_source',
                    lambda text, _raw=raw, **k: SimpleNamespace(
                        success=False, errors=[_raw]))
                dialog._ok.click()
                _settle(qapp)
                assert dialog._error == plain
                _plain(dialog._error)
                assert writes == [] and window._editor.text() == before
        finally:
            _teardown(dialog)

    def test_stale_file_refused_on_ok(self, window, qapp):
        _sit_pierce(window, qapp, 'P', edges=('Box.bottom.edge_0',))
        dialog = _open(window, qapp, 'pierce')
        try:
            assert dialog._ok.isEnabled()
            changed = window._editor.text() + '\n# edited\n'
            window._editor.setText(changed)
            _settle(qapp)
            writes = _count_writes(window)
            dialog._ok.click()
            _settle(qapp)
            assert writes == [] and window._editor.text() == changed
            assert dialog._error == SC.STALE.format(title='Pierce')
        finally:
            _teardown(dialog)


# ── cancel / mnemonics / first show ──────────────────────────────────────

def _open_kind(window, qapp, kind):
    if kind == 'style':
        by = _sit(window, qapp)
        _pick(window, by, 'B', 'C', 'D', 'E')
    else:
        _sit_pierce(window, qapp, 'P', edges=('Box.bottom.edge_0',))
    return _open(window, qapp, kind)


class TestCancel:
    @pytest.mark.parametrize('kind', ['style', 'pierce'])
    @pytest.mark.parametrize('how', ['click', 'escape'])
    def test_cancel_writes_nothing_and_clears_ghost(
            self, window, qapp, monkeypatch, how, kind):
        overlay = _install_overlay(window, monkeypatch)
        before_kind = kind
        dialog = _open_kind(window, qapp, kind)
        before = window._editor.text()
        writes = _count_writes(window)
        try:
            assert dialog._ok.isEnabled()
            if before_kind == 'style':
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
    @pytest.mark.parametrize('kind,want', [('style', 5), ('pierce', 2)])
    def test_unique(self, window, qapp, kind, want):
        dialog = _open_kind(window, qapp, kind)
        try:
            texts = [lb.text() for lb in dialog.findChildren(QLabel)
                     if lb.buddy() is not None]
            if kind == 'style':
                texts += [dialog._add.text(), dialog._remove.text()]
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

    @pytest.mark.parametrize('kind,rows', [('style', 2), ('pierce', 2)])
    def test_at_most_four_form_rows(self, window, qapp, kind, rows):
        dialog = _open_kind(window, qapp, kind)
        try:
            form = dialog.findChild(QFormLayout)
            assert form is not None and form.rowCount() == rows <= 4
        finally:
            _teardown(dialog)


class TestFirstShow:
    @pytest.mark.parametrize('kind', ['style', 'pierce'])
    def test_readback_does_not_overlap_buttons(self, window, qapp, kind):
        dialog = _open_kind(window, qapp, kind)
        try:
            _settle(qapp, 8)
            assert dialog._note.text()
            _assert_buttons_clear_of_body(dialog)
        finally:
            _teardown(dialog)


# ── typography / on-screen ───────────────────────────────────────────────

def _live_equals_fresh(window, qapp, kind):
    def fresh(font_spec):
        _chrome(qapp, font_spec)
        dialog = _open_kind(window, qapp, kind)
        try:
            _settle(qapp, 8)
            return dialog.size()
        finally:
            _teardown(dialog)

    fresh_13 = fresh('13px')
    fresh_26 = fresh('26px')
    _chrome(qapp, '13px')
    dialog = _open_kind(window, qapp, kind)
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
        if kind == 'style':
            assert _complete_rows(dialog._table) == 4
    finally:
        _teardown(dialog)
        _chrome(qapp, '13px')


class TestTypography:
    @pytest.mark.parametrize('kind', ['style', 'pierce'])
    def test_live_13_26_13_this_cell(self, window, qapp, kind):
        _require_api()
        _live_equals_fresh(window, qapp, kind)

    @pytest.mark.parametrize('kind', ['style', 'pierce'])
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
    _chrome(qapp, '26px')
    dialog = _open_kind(window, qapp, kind)
    try:
        _settle(qapp, 8)
        available = dialog.screen().availableGeometry()
        assert (available.width(), available.height()) == (533, 533)
        _park_bottom(dialog, qapp)
        _assert_note_reaches_hfw(dialog)
        _assert_buttons_clear_of_body(dialog)
        _assert_frame_and_buttons_on_screen(dialog)
        if kind == 'style':
            _assert_step_line_on_screen(dialog)
        if live_grow:
            if kind == 'style':
                dialog._name.setText(LONG_NAME.strip())
            else:
                dialog._edge.setText('Bracket.outer_wall.edge_12')
                dialog._edge.setText('Box.bottom.edge_0')
            _settle(qapp, 8)
            if kind == 'style':
                assert dialog._ok.isEnabled()
            _park_bottom(dialog, qapp)
            _assert_note_reaches_hfw(dialog)
            _assert_buttons_clear_of_body(dialog)
            _assert_frame_and_buttons_on_screen(dialog)
            if kind == 'style':
                _assert_step_line_on_screen(dialog)
        else:
            for text in SC.refusal_strings():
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
    @pytest.mark.parametrize('kind', ['style', 'pierce'])
    def test_notes_stay_inside_available_box(
            self, window, qapp, monkeypatch, request, kind):
        _require_api()
        if not _cell_ready(144):
            _relaunch(request.node.nodeid, dpi=144)
            return
        _on_533(window, qapp, monkeypatch, kind, live_grow=False)

    @pytest.mark.parametrize('kind', ['style', 'pierce'])
    def test_notes_stay_inside_available_dejavu(
            self, window, qapp, monkeypatch, request, kind):
        _require_api()
        if not _cell_ready(144):
            _relaunch(request.node.nodeid, dpi=144, dejavu=True)
            return
        _on_533(window, qapp, monkeypatch, kind, live_grow=False)


class TestLiveGrow:
    @pytest.mark.parametrize('kind', ['style', 'pierce'])
    def test_live_grow_box_dpi144(
            self, window, qapp, monkeypatch, request, kind):
        _require_api()
        if not _cell_ready(144):
            _relaunch(request.node.nodeid, dpi=144)
            return
        _on_533(window, qapp, monkeypatch, kind, live_grow=True)

    @pytest.mark.parametrize('kind', ['style', 'pierce'])
    def test_live_grow_dejavu_dpi144(
            self, window, qapp, monkeypatch, request, kind):
        _require_api()
        if not _cell_ready(144):
            _relaunch(request.node.nodeid, dpi=144, dejavu=True)
            return
        _on_533(window, qapp, monkeypatch, kind, live_grow=True)


# The NEW dialog rule (#4667): a growable table is capped and the frame stays
# on screen with five or more rows at 26 px, DPI 144 and 533x533.

TABLE_COUNTS = (4, 5, 6, 12, SC.MAX_POINTS if _API else 24)


def _table_cell(window, qapp, monkeypatch, font_spec, *, long_note=False):
    monkeypatch.setattr(
        QScreen, 'availableGeometry', lambda self: QRect(0, 0, 533, 533))
    by = _sit(window, qapp)
    _pick(window, by, 'B', 'C', 'D', 'E')
    _chrome(qapp, font_spec)
    dialog = _open(window, qapp)
    try:
        for count in TABLE_COUNTS:
            while len(dialog._rows) < count:
                dialog.add_point()
                _settle(qapp, 6)
                row = len(dialog._rows) - 1
                table = dialog._table
                top = table.rowViewportPosition(row)
                assert 0 <= top and top + table.rowHeight(row) <= (
                    table.viewport().height()), (count, top)
            _settle(qapp, 8)
            if long_note:
                dialog._name.setText(LONG_NAME.strip())
                _settle(qapp, 6)
            _park_bottom(dialog, qapp)
            _assert_note_reaches_hfw(dialog)
            _assert_buttons_clear_of_body(dialog)
            _assert_frame_and_buttons_on_screen(dialog)
            table = dialog._table
            assert table.horizontalScrollBar().maximum() == 0
            body = getattr(dialog, '_body_scroll', None)
            if body is not None:
                assert body.horizontalScrollBar().maximum() == 0
            shown = _complete_rows(table)
            assert shown >= 3, (font_spec, count, shown, table.height())
            assert shown <= SC.TABLE_ROWS
            if count > SC.TABLE_ROWS and not long_note:
                assert shown == SC.TABLE_ROWS, (font_spec, count, shown)
                assert table.verticalScrollBar().maximum() > 0
    finally:
        _teardown(dialog)
        _chrome(qapp, '13px')


class TestTableOnScreen:
    @pytest.mark.parametrize('font', ['13px', '26px', '14pt'])
    @pytest.mark.parametrize('long_note', [False, True])
    def test_533_dpi144_box(self, window, qapp, monkeypatch, request,
                            font, long_note):
        _require_api()
        if not _cell_ready(144):
            _relaunch(request.node.nodeid, dpi=144)
            return
        _table_cell(window, qapp, monkeypatch, font, long_note=long_note)

    @pytest.mark.parametrize('font', ['26px'])
    def test_533_dpi144_dejavu(self, window, qapp, monkeypatch, request, font):
        _require_api()
        if not _cell_ready(144):
            _relaunch(request.node.nodeid, dpi=144, dejavu=True)
            return
        _table_cell(window, qapp, monkeypatch, font)

    @pytest.mark.parametrize('font', ['13px', '26px'])
    def test_533_dpi96_box(self, window, qapp, monkeypatch, request, font):
        _require_api()
        if not _cell_ready(96):
            _relaunch(request.node.nodeid, dpi=96)
            return
        _table_cell(window, qapp, monkeypatch, font)


# ── painted text (Lead 2: grab one-line QLabels, not heightForWidth) ─────

def _ink_bbox(image):
    """Bounding box of non-background pixels, or None if the grab is empty."""
    w, h = image.width(), image.height()
    if w <= 0 or h <= 0:
        return None
    bg = image.pixel(0, 0)
    minx, miny, maxx, maxy = w, h, -1, -1
    for y in range(h):
        for x in range(w):
            if image.pixel(x, y) != bg:
                if x < minx:
                    minx = x
                if y < miny:
                    miny = y
                if x > maxx:
                    maxx = x
                if y > maxy:
                    maxy = y
    if maxx < 0:
        return None
    return minx, miny, maxx - minx + 1, maxy - miny + 1


def _grab_ink_logical(widget):
    """Ink bbox of ``widget.grab()`` in logical pixels (HiDPI-safe)."""
    pix = widget.grab()
    assert not pix.isNull()
    img = pix.toImage().convertToFormat(QImage.Format.Format_ARGB32)
    bbox = _ink_bbox(img)
    assert bbox is not None, 'grab has no ink'
    _x, _y, bw, bh = bbox
    dpr = float(pix.devicePixelRatio() or widget.devicePixelRatio() or 1.0)
    return bw / dpr, bh / dpr, dpr


def _assert_grabbed_one_line(widget, expected: str) -> None:
    """Pin that ``expected`` paints as one unclipped line on ``widget``."""
    shown = expected.replace('&', '')
    assert widget.text().replace('&', '') == shown, (widget.text(), expected)
    bw, bh, _dpr = _grab_ink_logical(widget)
    fm = widget.fontMetrics()
    advance = fm.horizontalAdvance(shown)
    assert bh <= fm.height() + fm.descent() + 8, (shown, bh, fm.height())
    assert bw >= max(1, int(advance * 0.65)), (shown, bw, advance)
    assert widget.width() >= advance - 2 or bw >= advance - 4, (
        shown, widget.width(), advance, bw)


def _one_line_labels(dialog):
    return [lb for lb in dialog.findChildren(QLabel)
            if lb.buddy() is not None and lb.isVisible()]


def _assert_step_line_on_screen(dialog) -> None:
    line = dialog._step_line
    assert line is not None and line.isVisible()
    assert line.text() == SC.STEP_SHORT
    available = dialog.screen().availableGeometry()
    top = line.mapToGlobal(line.rect().topLeft())
    assert available.contains(QRect(top, line.size())), (
        QRect(top, line.size()).getRect(), available.getRect())
    hfw = int(line.heightForWidth(max(int(line.width()), 1)) or 0)
    assert int(line.height()) >= hfw
    box = _mapped_rect(dialog.findChild(QDialogButtonBox), dialog)
    r = _mapped_rect(line, dialog)
    assert box.intersected(r).isEmpty(), (box.getRect(), r.getRect())
    # Readback is first in the note; STEP honesty lives on this line,
    # not repeated in the scroller.
    assert dialog._note.text().startswith('Adds style spline')
    assert SC.STEP_NOTE not in dialog._note.text()
    assert int(dialog._note_scroll.verticalScrollBar().value()) == 0


class TestPaintedGrab:
    @pytest.mark.parametrize('font', ['13px', '26px'])
    @pytest.mark.parametrize('kind', ['style', 'pierce'])
    def test_one_line_qlabels_full_text(self, window, qapp, kind, font):
        _require_api()
        _chrome(qapp, font)
        dialog = _open_kind(window, qapp, kind)
        try:
            _settle(qapp, 8)
            labels = _one_line_labels(dialog)
            assert labels, kind
            for label in labels:
                assert not label.wordWrap(), label.text()
                _assert_grabbed_one_line(label, label.text())
        finally:
            _teardown(dialog)
            _chrome(qapp, '13px')

    def test_numeric_cells_multi_digit_at_26px(self, window, qapp):
        _require_api()
        _chrome(qapp, '26px')
        dialog = _open_kind(window, qapp, 'style')
        try:
            rows = (('12.75', '35.5'), ('108.25', '0.125'),
                    ('-42.5', '99.75'), ('250.5', '-18.25'))
            _set_rows(dialog, qapp, rows)
            _settle(qapp, 8)
            for texts, fields in zip(rows, dialog._rows):
                for text, field in zip(texts, fields):
                    assert field.text() == text
                    bw, bh, _dpr = _grab_ink_logical(field)
                    fm = field.fontMetrics()
                    advance = fm.horizontalAdvance(text)
                    assert 0 < bh <= field.height() + 2, (text, bh, field.height())
                    assert bw >= max(1, int(advance * 0.65)), (text, bw, advance)
                    assert field.width() >= advance - 2 or bw >= advance - 4, (
                        text, field.width(), advance, bw)
        finally:
            _teardown(dialog)
            _chrome(qapp, '13px')


TEN_CHAR_NAME = 'guide_rail'


def _name_grab_cell(window, qapp, monkeypatch, font, screen):
    if screen == '533':
        monkeypatch.setattr(
            QScreen, 'availableGeometry', lambda self: QRect(0, 0, 533, 533))
    _chrome(qapp, font)
    dialog = _open_kind(window, qapp, 'style')
    try:
        dialog._name.setText(TEN_CHAR_NAME)
        _settle(qapp, 8)
        if screen == '533':
            available = dialog.screen().availableGeometry()
            assert (available.width(), available.height()) == (533, 533)
            _park_bottom(dialog, qapp)
            _assert_frame_and_buttons_on_screen(dialog)
        name, degree = dialog._name, dialog._degree
        assert name.text() == TEN_CHAR_NAME
        assert len(TEN_CHAR_NAME) == 10
        fm = name.fontMetrics()
        advance = fm.horizontalAdvance(TEN_CHAR_NAME)
        assert name.width() >= advance - 2, (
            font, screen, name.width(), advance, degree.width())
        assert degree.width() < name.width(), (
            font, screen, degree.width(), name.width())
        bw, bh, _dpr = _grab_ink_logical(name)
        # QLineEdit chrome (padding + frame) is in the grab; pin one
        # line of ink inside the field, wide enough for all 10 glyphs.
        assert 0 < bh <= name.height() + 2, (TEN_CHAR_NAME, bh, name.height())
        assert name.height() <= fm.lineSpacing() * 2 + 12, (
            TEN_CHAR_NAME, name.height(), fm.lineSpacing())
        assert bw >= max(1, int(advance * 0.65)), (TEN_CHAR_NAME, bw, advance)
        assert name.width() >= advance - 2 or bw >= advance - 4, (
            TEN_CHAR_NAME, name.width(), advance, bw)
    finally:
        _teardown(dialog)
        _chrome(qapp, '13px')


class TestNameFieldGrab:
    """Name stretches; Degree sizes to contents; 10-char name paints fully."""

    @pytest.mark.parametrize('font', ['13px', '14pt', '20px', '26px'])
    @pytest.mark.parametrize('screen', ['default', '533'])
    def test_ten_char_name_dpi96(self, window, qapp, monkeypatch, request,
                                 font, screen):
        _require_api()
        if not _cell_ready(96):
            _relaunch(request.node.nodeid, dpi=96)
            return
        _name_grab_cell(window, qapp, monkeypatch, font, screen)

    @pytest.mark.parametrize('font', ['13px', '14pt', '20px', '26px'])
    @pytest.mark.parametrize('screen', ['default', '533'])
    def test_ten_char_name_dpi144(self, window, qapp, monkeypatch, request,
                                  font, screen):
        _require_api()
        if not _cell_ready(144):
            _relaunch(request.node.nodeid, dpi=144)
            return
        _name_grab_cell(window, qapp, monkeypatch, font, screen)


THIRTY_SIX = 'abcdefghijklmnopqrstuvwxyz0123456789'


def _long_name_row_cell(window, qapp, monkeypatch, font):
    assert len(THIRTY_SIX) == 36
    monkeypatch.setattr(
        QScreen, 'availableGeometry', lambda self: QRect(0, 0, 533, 533))
    _chrome(qapp, font)
    dialog = _open_kind(window, qapp, 'style')
    try:
        _settle(qapp, 8)
        available = dialog.screen().availableGeometry()
        assert (available.width(), available.height()) == (533, 533)
        before = dialog.width()
        dialog._name.setText(THIRTY_SIX)
        _settle(qapp, 8)
        assert dialog.width() == before, (
            font, before, dialog.width())
        name_r = _mapped_rect(dialog._name, dialog)
        deg_r = _mapped_rect(dialog._degree, dialog)
        lab_r = _mapped_rect(dialog._degree_label, dialog)
        box = dialog.rect()
        assert name_r.intersected(deg_r).isEmpty(), (
            font, name_r.getRect(), deg_r.getRect())
        assert name_r.intersected(lab_r).isEmpty(), (
            font, name_r.getRect(), lab_r.getRect())
        assert name_r.right() <= box.right(), (
            font, name_r.getRect(), box.getRect())
        assert deg_r.right() <= box.right(), (
            font, deg_r.getRect(), box.getRect())
        assert lab_r.right() <= box.right(), (
            font, lab_r.getRect(), box.getRect())
        assert '\u200b' in dialog._note.text()
        assert SC.STEP_NOTE not in dialog._note.text()
    finally:
        _teardown(dialog)
        _chrome(qapp, '13px')


class TestLongNameRow:
    """Long typed names scroll inside Name; Degree stays on the row."""

    @pytest.mark.parametrize('font', ['14pt', '20px', '26px'])
    def test_36_char_name_533_dpi96(self, window, qapp, monkeypatch, request,
                                    font):
        _require_api()
        if not _cell_ready(96):
            _relaunch(request.node.nodeid, dpi=96)
            return
        _long_name_row_cell(window, qapp, monkeypatch, font)

    @pytest.mark.parametrize('font', ['14pt', '20px', '26px'])
    def test_36_char_name_533_dpi144(self, window, qapp, monkeypatch, request,
                                     font):
        _require_api()
        if not _cell_ready(144):
            _relaunch(request.node.nodeid, dpi=144)
            return
        _long_name_row_cell(window, qapp, monkeypatch, font)
