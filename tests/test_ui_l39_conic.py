"""
tests/test_ui_l39_conic.py
==========================
Ctrl+K Conic… / Parabola… — typed forms over the shipped
``Sketch.conic`` / ``Sketch.parabola`` API (no API change).

Pins (UXC ruling on l39_280, applied to l39_281): two commands on one
backend; seed from the real ``viewport.selected_overlay_lines`` in pick
order (non-first preselect); derived defaults never open in a refusal
state; a picked row shows the name plus an Unlink button; parabola
ends are signed axis distances that land on the curve;
plain live refusals keep OK off and focus the named field; rho 0.01–0.99
step 0.05 with the exact 0.5 Parabolic label; a live ghost on the sketch
overlay preview layer; one undo step; Cancel / Esc write nothing;
unique mnemonics; 13 -> 26 -> 13 px live == fresh on box and DejaVu
fonts; DPI 144 / 533x533 note-clip and live-grow cells.

Real KenformaMainWindow at 1400x900 (no GL). DPI 144 and DejaVu-only
cells relaunch this file's own node in a subprocess. No display marker.
"""

from __future__ import annotations

import math
import os
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

from kenforma.runner import KenformaRunner  # noqa: E402
from kenforma.sketch._conic import point_on_parabola  # noqa: E402
from kenforma.ui.picking import Refusal  # noqa: E402
from kenforma.ui.primary_chrome import COMMAND_REGISTRY, filter_commands  # noqa: E402
from kenforma.ui.product_command_loader import (  # noqa: E402
    _clear_product_command_cache,
    discover_product_commands,
)
from kenforma.ui.sketch_on_plane import place_on_standard  # noqa: E402

from ._qt import require_editor_qt  # noqa: E402

require_editor_qt()

from PyQt6.QtCore import QEvent, QRect, Qt  # noqa: E402
from PyQt6.QtGui import (  # noqa: E402
    QFont, QGuiApplication, QKeySequence, QPalette, QScreen, QTextDocument)
from PyQt6.QtTest import QTest  # noqa: E402
from PyQt6.QtWidgets import (  # noqa: E402
    QApplication, QDialogButtonBox, QLabel, QLineEdit, QToolTip, QWidget,
)

from kenforma.ui.mainwindow import KenformaMainWindow  # noqa: E402
from ._ui_window import closing, without_gl  # noqa: E402

try:
    from kenforma.ui.product_conic import (  # noqa: E402
        CONIC_COLLINEAR,
        CONIC_SAME_ENDS,
        EXTRA_PICKS_CONIC,
        EXTRA_PICKS_PARABOLA,
        KEY_CONIC,
        KEY_PARABOLA,
        NO_SKETCH,
        PARABOLA_SAME_ENDS,
        PARABOLA_SAME_FOCUS,
        PARABOLA_SIGN_HINT,
        RHO_TOOLTIP,
        TITLE_CONIC,
        TITLE_PARABOLA,
        bind_conic,
        need_number,
        refusal_strings,
    )
    from kenforma.ui.product_conic_dialog import (  # noqa: E402
        _DIALOG_MIN_WIDTH, open_conic, open_parabola,
    )
    from kenforma.ui.sketch_emit import (  # noqa: E402
        apply_conic,
        apply_parabola,
        parabola_end_points,
        picked_point_reference,
    )
    _API = True
except ImportError:
    _API = False
    CONIC_COLLINEAR = "The apex can't sit on the straight line through start and end."
    CONIC_SAME_ENDS = 'Start and end must be different points.'
    EXTRA_PICKS_CONIC = ''
    EXTRA_PICKS_PARABOLA = (
        'Parabola ends are set by distance; extra picked points are not used.')
    KEY_CONIC = 'sketch_conic'
    KEY_PARABOLA = 'sketch_parabola'
    NO_SKETCH = 'Open a sketch first.'
    PARABOLA_SAME_ENDS = 'Start and end distances must be different.'
    PARABOLA_SAME_FOCUS = ''
    PARABOLA_SIGN_HINT = ''
    RHO_TOOLTIP = (
        'How full the shoulder is: low hugs the straight line from start '
        'to end, high hugs the apex.')
    TITLE_CONIC = 'Conic…'
    TITLE_PARABOLA = 'Parabola…'
    bind_conic = need_number = refusal_strings = None
    open_conic = open_parabola = None
    _DIALOG_MIN_WIDTH = 420
    apply_conic = apply_parabola = parabola_end_points = None
    picked_point_reference = None


REPO = Path(__file__).resolve().parents[1]
DIALOG = 'kenforma.ui.product_conic_dialog'
CMD_MODULE = 'kenforma.ui.product_commands.cmd_72_conic'
IN = 0.0254

NAMED = """\
from kenforma.units import inch
from kenforma.part import Part

part = Part(name='plate')

@part.sketch(part.XY_plane)
def sketch(sk):
    A = sk.point(0.0 * inch, 0.0 * inch, name='A')
    B = sk.point(1.0 * inch, 0.0 * inch, name='B')
    C = sk.point(1.0 * inch, 0.5 * inch, name='C')
    L1 = sk.line(A, B)
    return sk
"""

DEJAVU_CONF = """\
<?xml version="1.0"?>
<!DOCTYPE fontconfig SYSTEM "urn:fontconfig:fonts.dtd">
<fontconfig>
  <dir>/usr/share/fonts/truetype/dejavu</dir>
  <cachedir>/tmp/fc-dejavu-only-l39-281</cachedir>
</fontconfig>
"""


def _require_api():
    assert _API, 'Conic… / Parabola… are missing on this pin'


# ── harness ──────────────────────────────────────────────────────────────

def _settle(qapp, n: int = 5):
    for _ in range(n):
        qapp.processEvents()


def _chrome(qapp, font_spec, palette=None):
    from kenforma.ui.app import application_stylesheet
    from kenforma.ui.theme import PALETTE_A, set_current_theme
    pal = palette or PALETTE_A
    set_current_theme(pal, settings=None)
    sheet = application_stylesheet(pal)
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
    env['KENFORMA_L39_281_CHILD'] = '1'
    if dejavu:
        conf = Path('/tmp/l39-281-dejavu.conf')
        conf.write_text(DEJAVU_CONF, encoding='utf-8')
        Path('/tmp/fc-dejavu-only-l39-281').mkdir(parents=True, exist_ok=True)
        env['FONTCONFIG_FILE'] = str(conf)
    else:
        env.pop('FONTCONFIG_FILE', None)
    proc = subprocess.run(
        [sys.executable, '-m', 'pytest', '-q', '--tb=short',
         '-p', 'no:cacheprovider', '-p', 'no:randomly', '-p', 'no:xdist',
         '-o', 'addopts=', nodeid],
        cwd=str(REPO), env=env, capture_output=True, text=True,
        timeout=timeout)
    assert proc.returncode == 0, (proc.stdout + proc.stderr)[-4000:]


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


@pytest.fixture(scope='module')
def qapp():
    yield QApplication.instance() or QApplication([])


@pytest.fixture
def window(qapp, tmp_path, monkeypatch):
    settings_file = tmp_path / 'l39-conic.ini'

    def _settings(self):
        from PyQt6.QtCore import QSettings
        return QSettings(str(settings_file), QSettings.Format.IniFormat)

    monkeypatch.setattr(KenformaMainWindow, '_settings', _settings)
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


def _sketch(window, qapp, source=NAMED):
    window._editor.setText(source)
    window._sketch_on_standard('xy')
    _settle(qapp, 6)
    assert window._viewport.sketch_plane is not None
    return {getattr(e, 'name', None): e
            for e in window._viewport._overlay_entities}


def _pick(window, qapp, *names):
    ents = {getattr(e, 'name', None): e
            for e in window._viewport._overlay_entities}
    window._viewport.set_selected_overlay_lines(tuple(ents[n] for n in names))
    _settle(qapp, 2)
    assert [e.name for e in window._viewport.selected_overlay_lines] == list(names)


def _open(window, qapp, kind='conic'):
    _require_api()
    dialog = (open_conic if kind == 'conic' else open_parabola)(window)
    assert dialog is not None
    _settle(qapp, 6)
    return dialog


def _count_writes(window):
    writes = []
    real = window._apply_text_source_edit

    def wrapped(*a, **k):
        writes.append(a)
        return real(*a, **k)

    window._apply_text_source_edit = wrapped
    return writes


class RecordingOverlay:
    def __init__(self):
        self.previews = []

    def set_offset_preview(self, chains):
        self.previews.append(tuple(chains or ()))

    def __getattr__(self, name):
        return lambda *a, **k: None


class StubGL(QWidget):
    def __init__(self):
        super().__init__()
        self._overlay = RecordingOverlay()


def _discovered():
    _clear_product_command_cache()
    return discover_product_commands(force=True)


def _run_ok(source: str):
    result = KenformaRunner().run_source(source, '<unsaved>')
    assert result.success, list(result.errors or [])
    return result


def _plain(text: str) -> None:
    body = text or ''
    for bad in ('sk.', 'conic(', 'parabola(', 'Sketch.', 'rho=', 'SketchPoint'):
        assert bad not in body, body


def _mapped_rect(widget, host):
    top = widget.mapTo(host, widget.rect().topLeft())
    return QRect(top, widget.size())


def _assert_buttons_clear_of_body(dialog):
    box = dialog.findChild(QDialogButtonBox)
    box_r = _mapped_rect(box, dialog)
    body_scroll = getattr(dialog, '_body_scroll', None)
    if body_scroll is not None:
        r = _mapped_rect(body_scroll, dialog)
        assert box_r.intersected(r).isEmpty(), (box_r.getRect(), r.getRect())
        return
    for widget in dialog._body_widgets():
        if not widget.isVisible():
            continue
        r = _mapped_rect(widget, dialog)
        assert box_r.intersected(r).isEmpty(), (box_r.getRect(), r.getRect())
    scroll = dialog._note_scroll
    if int(scroll.height()) > 1:
        r = _mapped_rect(scroll, dialog)
        assert box_r.intersected(r).isEmpty(), (box_r.getRect(), r.getRect())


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


def _park_bottom_right(dialog, qapp):
    available = dialog.screen().availableGeometry()
    frame = dialog.frameGeometry()
    dx = (available.x() + available.width()) - (frame.x() + frame.width())
    dy = (available.y() + available.height()) - (frame.y() + frame.height())
    if dx or dy:
        dialog.move(dialog.x() + dx, dialog.y() + dy)
    _settle(qapp, 4)


def _uv(row):
    return (float(row.x.text()) * IN, float(row.y.text()) * IN)


# ── discovery / import hygiene ───────────────────────────────────────────

class TestDiscovery:
    def test_two_rows_one_module(self):
        _require_api()
        found = {cmd.spec.key: cmd for cmd in _discovered()}
        for key, title in ((KEY_CONIC, TITLE_CONIC), (KEY_PARABOLA, TITLE_PARABOLA)):
            assert key in found, f'{title} is missing on this pin'
            spec = found[key].spec
            assert spec.title == title
            assert spec.group == 'Sketch'
            assert spec.contexts == frozenset(('part',))

    def test_palette_top1(self):
        _require_api()
        found = _discovered()
        specs = [row.spec for row in found] + list(COMMAND_REGISTRY)
        firsts = {}
        for query, title in (('conic', TITLE_CONIC), ('rho', TITLE_CONIC),
                             ('parabola', TITLE_PARABOLA),
                             ('parabolic', TITLE_PARABOLA)):
            rows = filter_commands(query, specs)
            firsts[query] = (rows[0].title if rows else None, title)
        assert all(a == b for a, b in firsts.values()), firsts

    def test_disabled_until_a_sketch_is_open(self, window, qapp):
        _require_api()
        window._editor.setText(NAMED)
        _settle(qapp)
        found = {cmd.spec.key: cmd for cmd in _discovered()}
        for key in (KEY_CONIC, KEY_PARABOLA):
            assert found[key].disabled_reason(window) == NO_SKETCH
            assert found[key].spec.enabled(window) is False
        writes = _count_writes(window)
        assert open_conic(window) is None
        assert open_parabola(window) is None
        assert writes == []
        _sketch(window, qapp)
        for key in (KEY_CONIC, KEY_PARABOLA):
            assert found[key].disabled_reason(window) == ''
            assert found[key].spec.enabled(window) is True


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
            assert callable(bind_conic(SimpleNamespace()))
            assert DIALOG not in sys.modules
        finally:
            if saved is not None:
                sys.modules[DIALOG] = saved


# ── emit (no Qt) ─────────────────────────────────────────────────────────

class TestEmit:
    def test_conic_by_reference_builds(self):
        _require_api()
        edit = apply_conic(NAMED, place_on_standard('xy'), ('C', (IN, IN / 2)),
                           ('A', (0.0, 0.0)), ('', (1.5 * IN, -0.4 * IN)), 0.5)
        assert not isinstance(edit, Refusal), edit
        body = edit.text.split('L1 = sk.line(A, B)\n', 1)[1]
        lines = [line.strip() for line in body.splitlines()]
        assert lines[0].startswith("D = sk.point(")
        assert lines[1] == 'sk.conic(C, A, D, rho=0.5)'
        assert lines[2] == 'return sk'
        result = _run_ok(edit.text)
        assert result.all_sketches_ok

    def test_origin_is_sk_origin_and_unbound_pick_is_a_new_point(self):
        _require_api()
        renamed = NAMED.replace(
            "C = sk.point(1.0 * inch, 0.5 * inch, name='C')",
            "P = sk.point(1.0 * inch, 0.5 * inch, name='C')")
        placed = place_on_standard('xy')
        assert picked_point_reference(renamed, placed, 'origin') == 'sk.origin'
        assert picked_point_reference(renamed, placed, 'A') == 'A'
        assert picked_point_reference(renamed, placed, 'C') == ''
        assert picked_point_reference(renamed, placed, 'L1') == ''
        edit = apply_conic(renamed, placed, ('origin', (0.0, 0.0)),
                           ('C', (IN, IN / 2)), ('', (0.0, IN)), 0.25)
        assert 'sk.conic(sk.origin, D, E, rho=0.25)' in edit.text
        _run_ok(edit.text)

    def test_parabola_ends_land_on_the_curve(self):
        _require_api()
        focus, vertex = (0.0, 0.0), (0.0, -0.2 * IN)
        p0, p1 = parabola_end_points(focus, vertex, -0.4 * IN, 0.8 * IN)
        assert point_on_parabola(focus, vertex, p0)
        assert point_on_parabola(focus, vertex, p1)
        # + is left looking from the vertex toward the focus (+Y): -X.
        assert p1[0] < 0.0 < p0[0]
        edit = apply_parabola(NAMED, place_on_standard('xy'),
                              ('origin', focus), ('', vertex),
                              -0.4 * IN, 0.8 * IN)
        assert 'sk.parabola(sk.origin, D, E, F)' in edit.text
        result = _run_ok(edit.text)
        assert result.all_sketches_ok

    def test_refusals_are_plain(self):
        _require_api()
        placed = place_on_standard('xy')
        cases = (
            (apply_conic(NAMED, placed, ('', (0, 0)), ('', (0, 0)),
                         ('', (0, IN)), 0.5), CONIC_SAME_ENDS),
            # Beyond the segment is still on the line through start and end.
            (apply_conic(NAMED, placed, ('', (0, 0)), ('', (IN, 0)),
                         ('', (3 * IN, 0)), 0.5), CONIC_COLLINEAR),
            (apply_parabola(NAMED, placed, ('', (0, 0)), ('', (0, 0)),
                            -IN, IN), PARABOLA_SAME_FOCUS),
            (apply_parabola(NAMED, placed, ('', (0, IN)), ('', (0, 0)),
                            IN, IN), PARABOLA_SAME_ENDS),
        )
        for got, text in cases:
            assert isinstance(got, Refusal) and str(got) == text
            _plain(str(got))


# ── seed / defaults ──────────────────────────────────────────────────────

class TestSeed:
    def test_non_first_preselect_keeps_pick_order(self, window, qapp):
        _sketch(window, qapp)
        _pick(window, qapp, 'C', 'A')
        dialog = _open(window, qapp)
        try:
            start, end, apex = dialog._rows
            assert (start.picked.name, end.picked.name) == ('C', 'A')
            assert apex.picked is None
            # Apex: perpendicular off the start/end midpoint, half the span.
            s, e, a = (IN, IN / 2), (0.0, 0.0), _uv(apex)
            mid = ((s[0] + e[0]) / 2, (s[1] + e[1]) / 2)
            span = math.hypot(e[0] - s[0], e[1] - s[1])
            assert math.hypot(a[0] - mid[0], a[1] - mid[1]) == pytest.approx(span / 2)
            dot = (a[0] - mid[0]) * (e[0] - s[0]) + (a[1] - mid[1]) * (e[1] - s[1])
            assert dot == pytest.approx(0.0, abs=1e-12)
            assert dialog._ok.isEnabled() and dialog._note.text() == ''
        finally:
            _teardown(dialog)

    def test_reverse_order_reverses_rows(self, window, qapp):
        _sketch(window, qapp)
        _pick(window, qapp, 'A', 'C')
        dialog = _open(window, qapp)
        try:
            assert [r.picked.name for r in dialog._rows[:2]] == ['A', 'C']
        finally:
            _teardown(dialog)

    @pytest.mark.parametrize('kind', ('conic', 'parabola'))
    @pytest.mark.parametrize('picks', ((), ('origin', 'A'), ('A',), ('L1',)))
    def test_never_opens_refused(self, window, qapp, kind, picks):
        _sketch(window, qapp)
        if picks:
            _pick(window, qapp, *picks)
        dialog = _open(window, qapp, kind)
        try:
            assert dialog._ok.isEnabled(), dialog._note.text()
            assert dialog._error == ''
        finally:
            _teardown(dialog)

    def test_parabola_extra_picks_note(self, window, qapp):
        _sketch(window, qapp)
        _pick(window, qapp, 'origin', 'C', 'A', 'B')
        dialog = _open(window, qapp, 'parabola')
        try:
            assert [r.picked.name for r in dialog._rows] == ['origin', 'C']
            assert dialog._note.text() == EXTRA_PICKS_PARABOLA
            assert dialog._ok.isEnabled()
            assert dialog._sign_hint.text() == PARABOLA_SIGN_HINT
        finally:
            _teardown(dialog)

    def test_conic_fourth_pick_note(self, window, qapp):
        _sketch(window, qapp)
        _pick(window, qapp, 'A', 'B', 'C', 'origin')
        dialog = _open(window, qapp)
        try:
            assert [r.picked.name for r in dialog._rows] == ['A', 'B', 'C']
            assert dialog._note.text() == EXTRA_PICKS_CONIC
            assert dialog._ok.isEnabled()
        finally:
            _teardown(dialog)


# ── live form ────────────────────────────────────────────────────────────

class TestLive:
    def test_empty_and_nan_name_the_field_and_take_focus(self, window, qapp):
        _sketch(window, qapp)
        dialog = _open(window, qapp)
        try:
            apex = dialog._rows[2]
            dialog.activateWindow()
            dialog._rho.setFocus()
            _settle(qapp)
            apex.y.setText('nan')
            _settle(qapp)
            assert dialog._note.text() == need_number('Apex Y')
            assert dialog._ok.isEnabled() is False
            assert dialog.focusWidget() is apex.y
            apex.y.setText('0.5')
            apex.x.setText('')
            _settle(qapp)
            assert dialog._note.text() == need_number('Apex X')
            assert dialog._ok.isEnabled() is False
            _plain(dialog._note.text())
        finally:
            _teardown(dialog)

    def test_collinear_apex_keeps_ok_off(self, window, qapp):
        _sketch(window, qapp)
        _pick(window, qapp, 'A', 'B')
        dialog = _open(window, qapp)
        try:
            apex = dialog._rows[2]
            apex.x.setText('3')
            apex.y.setText('0')
            _settle(qapp)
            assert dialog._note.text() == CONIC_COLLINEAR
            assert dialog._ok.isEnabled() is False
        finally:
            _teardown(dialog)

    def test_equal_distances_keep_ok_off(self, window, qapp):
        _sketch(window, qapp)
        dialog = _open(window, qapp, 'parabola')
        try:
            dialog._distances[0].setText('0.5')
            _settle(qapp)
            assert dialog._note.text() == PARABOLA_SAME_ENDS
            assert dialog._ok.isEnabled() is False
        finally:
            _teardown(dialog)

    def test_rho_spin_and_type_label(self, window, qapp):
        _sketch(window, qapp)
        dialog = _open(window, qapp)
        try:
            rho = dialog._rho
            assert (rho.minimum(), rho.maximum(), rho.singleStep(),
                    rho.decimals(), rho.value()) == (0.01, 0.99, 0.05, 2, 0.5)
            assert rho.toolTip() == RHO_TOOLTIP
            rho.setValue(0.45)
            _settle(qapp)
            assert dialog._rho_type.text() == 'Elliptical'
            rho.stepUp()
            _settle(qapp)
            assert rho.value() == 0.5
            assert dialog._rho_type.text() == 'Parabolic'
            rho.stepUp()
            _settle(qapp)
            assert dialog._rho_type.text() == 'Hyperbolic'
            rho.setValue(0.0)
            assert rho.value() == 0.01
        finally:
            _teardown(dialog)

    def test_unlink_button_uses_typed_coordinates(self, window, qapp):
        _sketch(window, qapp)
        _pick(window, qapp, 'C', 'A')
        dialog = _open(window, qapp)
        try:
            start = dialog._rows[0]
            unlink = ('Unlink from C and keep its coordinates as typed '
                      'values')
            assert start.clear.text() == 'Unlink'  # no mnemonic (UXC)
            assert start.clear.accessibleName() == unlink
            painted = _painted_tooltip(start.clear.toolTip())
            assert ' '.join(painted.split()) == unlink
            assert start.name.isVisible() and start.name.text() == 'C'
            assert not start.x.isVisible()
            assert start.label.buddy() is start.clear
            start.clear.click()
            _settle(qapp)
            assert start.picked is None and start.x.isVisible()
            assert (start.x.text(), start.y.text()) == ('1', '0.5')
            assert start.label.buddy() is start.x
            dialog._ok.click()
            _settle(qapp, 6)
            assert 'sk.conic(D, A, E, rho=0.5)' in window._editor.text()
        finally:
            _teardown(dialog)

    @pytest.mark.parametrize('kind,count', (('conic', 4), ('parabola', 4)))
    def test_mnemonics_unique_and_units(self, window, qapp, kind, count):
        _sketch(window, qapp)
        dialog = _open(window, qapp, kind)
        try:
            keys = []
            labels = [lb for lb in dialog.findChildren(QLabel) if lb.buddy() is not None]
            assert len(labels) == count
            for label in labels:
                seq = QKeySequence.mnemonic(label.text())
                assert not seq.isEmpty(), label.text()
                keys.append(seq.toString())
                if 'Rho' not in label.text():
                    assert label.text().endswith('(in)'), label.text()
            for button in (dialog._ok, dialog._cancel):
                seq = QKeySequence.mnemonic(button.text())
                if not seq.isEmpty():
                    keys.append(seq.toString())
            assert len(keys) == len(set(keys)), keys
            for edit in dialog._edits:
                assert edit.accessibleName().endswith('(in)')
        finally:
            _teardown(dialog)


# ── write / cancel / preview ─────────────────────────────────────────────

class TestWrite:
    @pytest.mark.parametrize('kind', ('conic', 'parabola'))
    def test_ok_writes_once_and_one_undo_restores(self, window, qapp, kind):
        _sketch(window, qapp)
        _pick(window, qapp, 'C', 'A')
        before = window._editor.text()
        writes = _count_writes(window)
        dialog = _open(window, qapp, kind)
        try:
            dialog._ok.click()
            _settle(qapp, 6)
            assert len(writes) == 1
            assert dialog.isVisible() is False
            after = window._editor.text()
            call = 'sk.conic(C, A, D' if kind == 'conic' else 'sk.parabola(C, A, D, E)'
            assert call in after
            assert _run_ok(after).all_sketches_ok
            window._undo()
            _settle(qapp, 4)
            assert window._editor.text() == before
        finally:
            _teardown(dialog)

    @pytest.mark.parametrize('how', ('cancel', 'escape'))
    def test_cancel_and_escape_write_nothing(self, window, qapp, how):
        _sketch(window, qapp)
        window._viewport._gl_widget = gl = StubGL()
        before = window._editor.text()
        writes = _count_writes(window)
        dialog = _open(window, qapp)
        try:
            if how == 'cancel':
                dialog._cancel.click()
            else:
                QTest.keyClick(dialog, Qt.Key.Key_Escape)
            _settle(qapp)
            assert dialog.isVisible() is False
            assert window._editor.text() == before and writes == []
            assert gl._overlay.previews[-1] == ()
        finally:
            window._viewport._gl_widget = None
            _teardown(dialog)

    @pytest.mark.parametrize('kind', ('conic', 'parabola'))
    def test_live_ghost_preview(self, window, qapp, kind):
        _sketch(window, qapp)
        window._viewport._gl_widget = gl = StubGL()
        _pick(window, qapp, 'C', 'A')
        dialog = _open(window, qapp, kind)
        try:
            chains = gl._overlay.previews[-1]
            assert len(chains) == 1 and 2 < len(chains[0]) <= 1024
            if kind == 'conic':
                assert chains[0][0] == pytest.approx((IN, IN / 2))
                assert chains[0][-1] == pytest.approx((0.0, 0.0))
                dialog._rows[2].x.setText('')
            else:
                for pt in chains[0]:
                    assert point_on_parabola((IN, IN / 2), (0.0, 0.0), pt)
                dialog._distances[1].setText(dialog._distances[0].text())
            _settle(qapp)
            assert gl._overlay.previews[-1] == ()
        finally:
            window._viewport._gl_widget = None
            _teardown(dialog)


# ── typography / on screen ───────────────────────────────────────────────

def _live_vs_fresh(window, qapp, kind):
    _sketch(window, qapp)
    _pick(window, qapp, 'C', 'A')

    def fresh(spec):
        _chrome(qapp, spec)
        dialog = _open(window, qapp, kind)
        try:
            _settle(qapp, 8)
            return dialog.size()
        finally:
            _teardown(dialog)

    fresh_13, fresh_26 = fresh('13px'), fresh('26px')
    _chrome(qapp, '13px')
    dialog = _open(window, qapp, kind)
    try:
        _settle(qapp, 8)
        _chrome(qapp, '26px')
        _settle(qapp, 8)
        assert dialog.size() == fresh_26, (dialog.size(), fresh_26)
        _chrome(qapp, '13px')
        _settle(qapp, 8)
        assert dialog.size() == fresh_13, (dialog.size(), fresh_13)
    finally:
        _teardown(dialog)


class TestTypography:
    @pytest.mark.parametrize('kind', ('conic', 'parabola'))
    def test_live_13_26_13_matches_fresh_box_fonts(self, window, qapp, kind):
        _require_api()
        if _dejavu():
            pytest.skip('box-font cell')
        _live_vs_fresh(window, qapp, kind)

    @pytest.mark.parametrize('kind', ('conic', 'parabola'))
    def test_live_13_26_13_matches_fresh_dejavu(self, window, qapp, request, kind):
        _require_api()
        if not _dejavu():
            _relaunch(request.node.nodeid, dpi=_process_dpi(), dejavu=True)
            return
        _live_vs_fresh(window, qapp, kind)


def _on_533(window, qapp, monkeypatch, kind, *, font_spec, live_grow):
    monkeypatch.setattr(
        QScreen, 'availableGeometry', lambda self: QRect(0, 0, 533, 533))
    _sketch(window, qapp)
    _pick(window, qapp, 'C', 'A')
    _chrome(qapp, '13px' if live_grow else font_spec)
    dialog = _open(window, qapp, kind)
    try:
        _settle(qapp, 8)
        if live_grow:
            _chrome(qapp, font_spec)
            _settle(qapp, 8)
        _assert_frame_and_buttons_on_screen(dialog)
        _assert_buttons_clear_of_body(dialog)
        _park_bottom_right(dialog, qapp)
        if kind == 'conic':
            apex = dialog._rows[2]
            live = ((lambda: apex.y.setText('nan'), need_number('Apex Y')),
                    (lambda: (apex.x.setText('2'), apex.y.setText('1')),
                     CONIC_COLLINEAR))
        else:
            first, second = dialog._distances
            live = ((lambda: first.setText(''),
                     need_number('Start distance from axis')),
                    (lambda: first.setText(second.text()), PARABOLA_SAME_ENDS))
        for trigger, text in live:
            trigger()
            _settle(qapp, 8)
            assert dialog._ok.isEnabled() is False
            assert dialog._note.text() == text
            _assert_note_reaches_hfw(dialog)
            _assert_frame_and_buttons_on_screen(dialog)
            _assert_buttons_clear_of_body(dialog)
        for text in refusal_strings():
            _park_bottom_right(dialog, qapp)
            dialog.set_status(text)
            _settle(qapp, 8)
            _plain(dialog._note.text())
            _assert_note_reaches_hfw(dialog)
            _assert_frame_and_buttons_on_screen(dialog)
            _assert_buttons_clear_of_body(dialog)
    finally:
        _teardown(dialog)


class TestOnScreen:
    """533x533, frame parked bottom-right, 13 px / 14 pt / 26 px."""

    @pytest.mark.parametrize('kind', ('conic', 'parabola'))
    @pytest.mark.parametrize('font_spec', ('13px', '14pt', '26px'))
    def test_notes_on_533_box_fonts_dpi144(
            self, window, qapp, monkeypatch, request, kind, font_spec):
        _require_api()
        if _process_dpi() != 144 or _dejavu():
            _relaunch(request.node.nodeid, dpi=144)
            return
        _on_533(window, qapp, monkeypatch, kind, font_spec=font_spec,
                live_grow=False)

    @pytest.mark.parametrize('kind', ('conic', 'parabola'))
    @pytest.mark.parametrize('font_spec', ('13px', '14pt', '26px'))
    def test_notes_on_533_dejavu_dpi144(
            self, window, qapp, monkeypatch, request, kind, font_spec):
        _require_api()
        if _process_dpi() != 144 or not _dejavu():
            _relaunch(request.node.nodeid, dpi=144, dejavu=True)
            return
        _on_533(window, qapp, monkeypatch, kind, font_spec=font_spec,
                live_grow=False)

    @pytest.mark.parametrize('kind', ('conic', 'parabola'))
    @pytest.mark.parametrize('dejavu', (False, True))
    def test_live_grow_on_533_dpi144(
            self, window, qapp, monkeypatch, request, kind, dejavu):
        _require_api()
        if _process_dpi() != 144 or _dejavu() != dejavu:
            _relaunch(request.node.nodeid, dpi=144, dejavu=dejavu)
            return
        _on_533(window, qapp, monkeypatch, kind, font_spec='26px',
                live_grow=True)

    @pytest.mark.parametrize('kind', ('conic', 'parabola'))
    def test_notes_on_533_this_cell(self, window, qapp, monkeypatch, kind):
        _require_api()
        _on_533(window, qapp, monkeypatch, kind, font_spec='26px',
                live_grow=False)


def _assert_labels_clear_of_fields(dialog):
    skip = {dialog._note, dialog._sign_hint, dialog._rho_type}
    for label in dialog.findChildren(QLabel):
        field = label.buddy()
        if field is None or label in skip:
            continue
        if not label.isVisible() or not field.isVisible():
            continue
        if label.text().strip() in ('X', 'Y'):
            continue
        lr = _mapped_rect(label, dialog)
        fr = _mapped_rect(field, dialog)
        assert lr.intersected(fr).isEmpty(), (
            label.text(), lr.getRect(), fr.getRect())


def _assert_width_floor(dialog):
    available = dialog.screen().availableGeometry()
    floor = min(_DIALOG_MIN_WIDTH, int(available.width()))
    assert int(dialog.width()) >= floor, (dialog.width(), floor, available.width())


def _assert_sign_fully_visible(dialog):
    hint = dialog._sign_hint
    assert hint is not None and hint.isVisible()
    assert hint.text() == PARABOLA_SIGN_HINT
    assert 'looking from the vertex' in hint.text()
    hfw = int(hint.heightForWidth(max(int(hint.width()), 1)) or 0)
    assert int(hint.height()) >= hfw, (hint.height(), hfw, hint.width())
    host = _mapped_rect(hint, dialog)
    assert dialog.rect().contains(host) or dialog.rect().intersects(host)


def _assert_xy_headers(dialog):
    texts = [lb.text().strip() for lb in dialog.findChildren(QLabel)
             if lb.isVisible() and lb.text().strip() in ('X', 'Y')]
    assert 'X' in texts and 'Y' in texts, texts


def _assert_note_scroll_transparent(dialog):
    scroll = dialog._note_scroll
    view = scroll.viewport()
    assert not scroll.autoFillBackground()
    assert view is not None and not view.autoFillBackground()
    for widget in (scroll, view):
        base = widget.palette().color(QPalette.ColorRole.Base)
        assert base.alpha() == 0, (widget, base.alpha(), base.name())


def _painted_tooltip(text: str) -> str:
    """What Qt paints for a tooltip string (AutoText)."""
    doc = QTextDocument()
    if Qt.mightBeRichText(text):
        doc.setHtml(text)
    else:
        doc.setPlainText(text)
    return doc.toPlainText()


def _tiplabel():
    for widget in QApplication.allWidgets():
        if widget.metaObject().className() == 'QTipLabel' and widget.isVisible():
            return widget
    return None


def _unlink_tip_on_533(window, qapp, monkeypatch):
    """UXC BM-1: Unlink QTipLabel for name C stays inside 533×533."""
    monkeypatch.setattr(
        QScreen, 'availableGeometry', lambda self: QRect(0, 0, 533, 533))
    _sketch(window, qapp)
    _pick(window, qapp, 'C', 'A')
    _chrome(qapp, '26px')
    dialog = _open(window, qapp)
    try:
        _settle(qapp, 8)
        btn = dialog._rows[0].clear
        sentence = ('Unlink from C and keep its coordinates as typed '
                    'values')
        assert btn.isVisible() and btn.text() == 'Unlink'
        assert btn.accessibleName() == sentence
        painted = _painted_tooltip(btn.toolTip())
        assert ' '.join(painted.split()) == sentence
        QToolTip.showText(btn.mapToGlobal(btn.rect().center()),
                          btn.toolTip(), btn)
        _settle(qapp, 12)
        tip = _tiplabel()
        assert tip is not None and tip.isVisible()
        screen = btn.screen() or qapp.primaryScreen()
        avail = screen.availableGeometry()
        geo = tip.frameGeometry()
        # Geometry-forced: the packed tip fits the forced 533x533 on any
        # platform. Qt places tips against the platform's own screen (1920
        # wide under xcb), so the placement half runs offscreen only
        # (QA2 #4305 FU-7).
        assert geo.width() <= avail.width(), (geo.getRect(), avail.getRect())
        assert geo.height() <= avail.height(), (
            geo.getRect(), avail.getRect())
        if QGuiApplication.platformName() != 'offscreen':
            return
        assert geo.left() >= avail.left() and geo.right() <= avail.right(), (
            geo.getRect(), avail.getRect())
        assert geo.top() >= avail.top() and geo.bottom() <= avail.bottom(), (
            geo.getRect(), avail.getRect())
    finally:
        QToolTip.hideText()
        _settle(qapp, 4)
        _teardown(dialog)


def _click_clear(dialog, qapp):
    for row in dialog._rows:
        if row.clear.isVisible():
            before = int(dialog.width())
            row.clear.click()
            _settle(qapp, 8)
            after = int(dialog.width())
            return before, after
    raise AssertionError('no Unlink button was visible')


def _round1_533_parabola(window, qapp, monkeypatch):
    monkeypatch.setattr(
        QScreen, 'availableGeometry', lambda self: QRect(0, 0, 533, 533))
    _sketch(window, qapp)
    _pick(window, qapp, 'origin', 'C', 'A', 'B')
    _chrome(qapp, '26px')
    dialog = _open(window, qapp, 'parabola')
    try:
        _settle(qapp, 8)
        _assert_width_floor(dialog)
        _assert_labels_clear_of_fields(dialog)
        _assert_sign_fully_visible(dialog)
        _assert_note_reaches_hfw(dialog)
        before, after = _click_clear(dialog, qapp)
        assert after - before == 0, (before, after)
        _assert_width_floor(dialog)
        _assert_labels_clear_of_fields(dialog)
        _assert_sign_fully_visible(dialog)
        _assert_xy_headers(dialog)
        if dialog._note.text():
            _assert_note_reaches_hfw(dialog)
    finally:
        _teardown(dialog)


class TestUnlinkTooltipOnScreen:
    """UXC BM-1: packed Unlink tip stays inside availableGeometry."""

    def test_this_cell(self, window, qapp, monkeypatch):
        _require_api()
        _unlink_tip_on_533(window, qapp, monkeypatch)

    def test_box_fonts_dpi144(self, window, qapp, monkeypatch, request):
        _require_api()
        if _process_dpi() != 144 or _dejavu():
            _relaunch(request.node.nodeid, dpi=144)
            return
        _unlink_tip_on_533(window, qapp, monkeypatch)

    def test_dejavu_dpi144(self, window, qapp, monkeypatch, request):
        _require_api()
        if _process_dpi() != 144 or not _dejavu():
            _relaunch(request.node.nodeid, dpi=144, dejavu=True)
            return
        _unlink_tip_on_533(window, qapp, monkeypatch)


class TestRound1Layout:
    """UXC round 1: 420 px floor, stacked labels, Unlink, note, X/Y."""

    def test_note_area_transparent_when_valid(self, window, qapp):
        _require_api()
        _sketch(window, qapp)
        dialog = _open(window, qapp)
        try:
            assert dialog._note.text() == ''
            assert int(dialog._note_scroll.height()) >= 36
            _assert_note_scroll_transparent(dialog)
        finally:
            _teardown(dialog)

    @pytest.mark.parametrize('kind', ('conic', 'parabola'))
    def test_xy_headers_on_typed_fields(self, window, qapp, kind):
        _require_api()
        _sketch(window, qapp)
        dialog = _open(window, qapp, kind)
        try:
            _assert_xy_headers(dialog)
            for row in dialog._rows:
                assert row.x_header.isVisible() and row.x_header.text() == 'X'
                assert row.y_header.isVisible() and row.y_header.text() == 'Y'
        finally:
            _teardown(dialog)

    @pytest.mark.parametrize('font_spec', ('13px', '14pt'))
    @pytest.mark.parametrize('kind', ('conic', 'parabola'))
    def test_clear_does_not_change_width(self, window, qapp, kind, font_spec):
        _require_api()
        _chrome(qapp, font_spec)
        _sketch(window, qapp)
        _pick(window, qapp, 'C', 'A')
        dialog = _open(window, qapp, kind)
        try:
            _assert_width_floor(dialog)
            before, after = _click_clear(dialog, qapp)
            assert after - before == 0, (font_spec, kind, before, after)
            _assert_width_floor(dialog)
            _assert_xy_headers(dialog)
        finally:
            _teardown(dialog)

    def test_round1_on_533_this_cell(self, window, qapp, monkeypatch):
        _require_api()
        _round1_533_parabola(window, qapp, monkeypatch)

    def test_round1_on_533_box_fonts_dpi144(
            self, window, qapp, monkeypatch, request):
        _require_api()
        if _process_dpi() != 144 or _dejavu():
            _relaunch(request.node.nodeid, dpi=144)
            return
        _round1_533_parabola(window, qapp, monkeypatch)

    def test_round1_on_533_dejavu_dpi144(
            self, window, qapp, monkeypatch, request):
        _require_api()
        if _process_dpi() != 144 or not _dejavu():
            _relaunch(request.node.nodeid, dpi=144, dejavu=True)
            return
        _round1_533_parabola(window, qapp, monkeypatch)


def _assert_height_reaches_layout_min(dialog):
    layout = dialog.layout()
    layout.activate()
    need = int(layout.totalMinimumSize().height())
    chrome = int(dialog.frameGeometry().height()) - int(dialog.height())
    cap = int(dialog.screen().availableGeometry().height()) - chrome
    assert int(dialog.height()) >= min(need, cap) - 1, (
        dialog.size(), need, cap)


def _typed_26px_layout(window, qapp, monkeypatch, kind, *, on_533):
    """Typed (no-pick) dialog at 26 px: rows stacked, never collapsed."""
    if on_533:
        monkeypatch.setattr(
            QScreen, 'availableGeometry',
            lambda self: QRect(0, 0, 533, 533))
    _sketch(window, qapp)
    _chrome(qapp, '26px')
    dialog = _open(window, qapp, kind)
    try:
        _settle(qapp, 8)
        _assert_height_reaches_layout_min(dialog)
        _assert_labels_clear_of_fields(dialog)
        _assert_buttons_clear_of_body(dialog)
        _assert_frame_and_buttons_on_screen(dialog)
    finally:
        _teardown(dialog)


class TestTypedLayout26:
    """Fix r1 review: typed dialogs at 26 px collapsed (rows overlap)."""

    @pytest.mark.parametrize('kind', ('conic', 'parabola'))
    def test_typed_26px_this_cell(self, window, qapp, monkeypatch, kind):
        _require_api()
        _typed_26px_layout(window, qapp, monkeypatch, kind, on_533=False)

    @pytest.mark.parametrize('kind', ('conic', 'parabola'))
    def test_typed_26px_on_533_box_fonts_dpi144(
            self, window, qapp, monkeypatch, request, kind):
        _require_api()
        if _process_dpi() != 144 or _dejavu():
            _relaunch(request.node.nodeid, dpi=144)
            return
        _typed_26px_layout(window, qapp, monkeypatch, kind, on_533=True)

    @pytest.mark.parametrize('kind', ('conic', 'parabola'))
    def test_typed_26px_on_533_dejavu_dpi144(
            self, window, qapp, monkeypatch, request, kind):
        _require_api()
        if _process_dpi() != 144 or not _dejavu():
            _relaunch(request.node.nodeid, dpi=144, dejavu=True)
            return
        _typed_26px_layout(window, qapp, monkeypatch, kind, on_533=True)


def _visible_clip(widget, dialog):
    if widget is None or not widget.isVisible():
        return None
    r = _mapped_rect(widget, dialog)
    body_scroll = getattr(dialog, '_body_scroll', None)
    body = getattr(dialog, '_body', None)
    if (body_scroll is not None and body is not None
            and widget is not body_scroll
            and (body is widget or body.isAncestorOf(widget))):
        view = body_scroll.viewport() or body_scroll
        r = r.intersected(_mapped_rect(view, dialog))
    r = r.intersected(dialog.rect())
    return None if r.isEmpty() else r


def _assert_pairwise_no_overlap(dialog):
    """Every visible label, edit, sign hint, note scroller, and buttons."""
    items = []
    for label in dialog.findChildren(QLabel):
        if not label.isVisible() or not str(label.text()).strip():
            continue
        items.append(label)
    for edit in dialog.findChildren(QLineEdit):
        if edit.isVisible():
            items.append(edit)
    hint = getattr(dialog, '_sign_hint', None)
    if hint is not None and hint.isVisible() and hint not in items:
        items.append(hint)
    scroll = getattr(dialog, '_note_scroll', None)
    if scroll is not None:
        items.append(scroll)
    box = dialog.findChild(QDialogButtonBox)
    if box is not None:
        items.append(box)
    seen = []
    for widget in items:
        r = _visible_clip(widget, dialog)
        if r is None:
            continue
        for other, or_ in seen:
            if (widget is other or widget.isAncestorOf(other)
                    or other.isAncestorOf(widget)):
                continue
            inter = r.intersected(or_)
            assert inter.isEmpty(), (
                widget.objectName() or widget.__class__.__name__,
                r.getRect(),
                other.objectName() or other.__class__.__name__,
                or_.getRect(),
                inter.getRect())
        seen.append((widget, r))
    if hint is not None and hint.isVisible():
        host = _mapped_rect(hint, dialog)
        assert dialog.rect().contains(host), host.getRect()
    assert box is not None and box.isVisible()
    box_r = _mapped_rect(box, dialog)
    assert dialog.rect().contains(box_r), box_r.getRect()
    _assert_frame_and_buttons_on_screen(dialog)


def _click_all_clear(dialog, qapp):
    before = int(dialog.width())
    for row in dialog._rows:
        if row.clear.isVisible():
            row.clear.click()
            _settle(qapp, 8)
    return before, int(dialog.width())


def _parabola_533_mode(window, qapp, monkeypatch, *, mode, palette):
    monkeypatch.setattr(
        QScreen, 'availableGeometry', lambda self: QRect(0, 0, 533, 533))
    _sketch(window, qapp)
    if mode in ('picked', 'cleared'):
        _pick(window, qapp, 'C', 'A')
    _chrome(qapp, '26px', palette=palette)
    dialog = _open(window, qapp, 'parabola')
    try:
        _settle(qapp, 8)
        if mode == 'cleared':
            before, after = _click_all_clear(dialog, qapp)
            assert after - before == 0, (before, after)
        _assert_width_floor(dialog)
        _assert_pairwise_no_overlap(dialog)
        _assert_labels_clear_of_fields(dialog)
        _assert_sign_fully_visible(dialog)
        if mode != 'picked':
            _assert_xy_headers(dialog)
        _assert_note_scroll_transparent(dialog)
        _assert_buttons_clear_of_body(dialog)
        _assert_frame_and_buttons_on_screen(dialog)
        if dialog._note.text():
            _assert_note_reaches_hfw(dialog)
    finally:
        _teardown(dialog)


class TestRound3NoOverlap:
    """26 px / 533: Parabola rows must not overprint the sign hint."""

    @pytest.mark.parametrize('mode', ('typed', 'picked', 'cleared'))
    @pytest.mark.parametrize('palette_name', ('A', 'B'))
    def test_parabola_533_this_cell(self, window, qapp, monkeypatch,
                                    mode, palette_name):
        _require_api()
        from kenforma.ui.theme import PALETTE_A, PALETTE_B
        palette = PALETTE_A if palette_name == 'A' else PALETTE_B
        _parabola_533_mode(window, qapp, monkeypatch, mode=mode, palette=palette)

    @pytest.mark.parametrize('mode', ('typed', 'picked', 'cleared'))
    @pytest.mark.parametrize('palette_name', ('A', 'B'))
    def test_parabola_533_box_fonts_dpi144(
            self, window, qapp, monkeypatch, request, mode, palette_name):
        _require_api()
        if _process_dpi() != 144 or _dejavu():
            _relaunch(request.node.nodeid, dpi=144)
            return
        from kenforma.ui.theme import PALETTE_A, PALETTE_B
        palette = PALETTE_A if palette_name == 'A' else PALETTE_B
        _parabola_533_mode(window, qapp, monkeypatch, mode=mode, palette=palette)

    @pytest.mark.parametrize('mode', ('typed', 'picked', 'cleared'))
    @pytest.mark.parametrize('palette_name', ('A', 'B'))
    def test_parabola_533_dejavu_dpi144(
            self, window, qapp, monkeypatch, request, mode, palette_name):
        _require_api()
        if _process_dpi() != 144 or not _dejavu():
            _relaunch(request.node.nodeid, dpi=144, dejavu=True)
            return
        from kenforma.ui.theme import PALETTE_A, PALETTE_B
        palette = PALETTE_A if palette_name == 'A' else PALETTE_B
        _parabola_533_mode(window, qapp, monkeypatch, mode=mode, palette=palette)


class TestReassertMinWidth:
    """FU-1: dropping `_reassert_min_width` must fail a pin."""

    def test_reassert_min_width_restores_floor(self, window, qapp):
        _require_api()
        _sketch(window, qapp)
        dialog = _open(window, qapp)
        try:
            from PyQt6.QtWidgets import QLayout
            dialog._pinned_width = 0
            root = dialog.layout()
            if root is not None:
                root.setSizeConstraint(QLayout.SizeConstraint.SetNoConstraint)
            dialog.setMinimumWidth(0)
            dialog.resize(200, max(int(dialog.height()), 1))
            _settle(qapp, 4)
            dialog._reassert_min_width()
            floor = min(_DIALOG_MIN_WIDTH,
                        int(dialog.screen().availableGeometry().width()))
            assert int(dialog.minimumWidth()) >= floor, dialog.minimumWidth()
            assert int(dialog.width()) >= floor, dialog.width()
        finally:
            _teardown(dialog)
