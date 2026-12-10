"""
tests/test_ui_l39_vent.py
=========================
Ctrl+K Vent… — discovery, emit, typography, seed, clamp, live
validation, no-write Cancel / Esc, note heightForWidth, unique
mnemonics, button/body clearance, the 13 → 26 → 13 px live==fresh
pin, and the 13 px → 14 pt live==fresh pin at box typography and
DejaVu.

Fails on a pin that lacks the command by assertion (import of the new
modules is guarded so collection does not ERROR). Real
KenformaMainWindow at 1400x900 under the application QSS. No display
marker. Box typography uses size identity after a live 13 → 26 → 13 px
refit (a known antialias delta in the profile combo is followed up
separately). DejaVu-only fonts require pixel-SHA identity of live vs
fresh.
"""

from __future__ import annotations

import hashlib
import os
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

from kenforma.runner import KenformaRunner  # noqa: E402
from kenforma.ui.picking import Refusal  # noqa: E402
from kenforma.ui.primary_chrome import COMMAND_REGISTRY, filter_commands  # noqa: E402
from kenforma.ui.product_command_loader import (  # noqa: E402
    _clear_product_command_cache,
    discover_product_commands,
)
from kenforma.ui.selection import FaceSelection  # noqa: E402
from kenforma.ui.sketch_emit import SourceEdit  # noqa: E402

from ._qt import require_editor_qt  # noqa: E402

require_editor_qt()

from PyQt6.QtCore import QEvent, QRect, Qt  # noqa: E402
from PyQt6.QtGui import QFont, QImage, QPalette, QScreen  # noqa: E402
from PyQt6.QtTest import QTest  # noqa: E402
from PyQt6.QtWidgets import QAbstractButton, QApplication, QLabel  # noqa: E402

from kenforma.ui.mainwindow import KenformaMainWindow  # noqa: E402
from ._ui_window import closing, without_gl  # noqa: E402


try:
    from kenforma.ui.product_vent import (  # noqa: E402
        ASSEMBLY_REFUSAL,
        BAD_RIBS,
        BAD_SPARS,
        BOUNDARY_FILLS,
        DEFAULT_RIBS,
        DEFAULT_SPARS,
        KEY_VENT,
        NEED_SKETCH,
        RESERVED_FEATURE_NAME,
        TITLE_VENT,
        VENT_KEYWORDS,
        VentSpec,
        apply_vent,
        apply_vent_to_window,
        bad_boundary_message,
        bad_depth_message,
        bind_vent,
        format_vent_call,
        list_vent_sketches,
        open_loop_message,
        owning_face_identifier,
        plain_error_text,
        seed_sketch_option,
        selected_face_identifiers,
        validate_vent_input,
        vent_command_enabled,
        vent_disabled_reason,
        vent_refusal_strings,
    )
    from kenforma.ui.product_vent_dialog import (  # noqa: E402
        VentDialog,
    )
    _API = True
except ImportError:
    _API = False
    ASSEMBLY_REFUSAL = 'Open a part document first.'
    BAD_RIBS = 'Ribs must be a non-negative integer (for example 2).'
    BAD_SPARS = 'Spars must be a non-negative integer (for example 2).'
    BOUNDARY_FILLS = (
        'The vent boundary fills the sketch — the opening vanished.'
    )
    DEFAULT_RIBS = 2
    DEFAULT_SPARS = 2
    KEY_VENT = 'vent'
    NEED_SKETCH = 'Select a closed sketch profile for the vent.'
    RESERVED_FEATURE_NAME = "A feature name cannot be 'part'."
    TITLE_VENT = 'Vent…'
    VENT_KEYWORDS = ()
    VentSpec = None
    apply_vent = None
    apply_vent_to_window = None
    bad_boundary_message = None
    bad_depth_message = None
    bind_vent = None
    format_vent_call = None
    list_vent_sketches = None
    open_loop_message = None
    owning_face_identifier = None
    plain_error_text = None
    seed_sketch_option = None
    selected_face_identifiers = None
    validate_vent_input = None
    vent_command_enabled = None
    vent_disabled_reason = None
    vent_refusal_strings = None
    VentDialog = None


DIALOG = 'kenforma.ui.product_vent_dialog'
CMD_MODULE = 'kenforma.ui.product_commands.cmd_68_vent'
DEJAVU_CONF = """\
<?xml version="1.0"?>
<!DOCTYPE fontconfig SYSTEM "urn:fontconfig:fonts.dtd">
<fontconfig>
  <dir>/usr/share/fonts/truetype/dejavu</dir>
  <cachedir>{cache}</cachedir>
</fontconfig>
"""

HOST = """\
# Classification: UNCONTROLLED
from kenforma.color import ColorRegistry
from kenforma.part import Material, Part
from kenforma.units import UnitSystem, mm, degree

part = Part(
    name='plate',
    units=UnitSystem(length=mm, angle=degree),
    material=Material.aluminum(),
    registry=ColorRegistry(),
)

@part.sketch(part.XY_plane, name='padA')
def padA(sk):
    sk.polyline([
        (0 * mm, 0 * mm),
        (40 * mm, 0 * mm),
        (40 * mm, 40 * mm),
        (0 * mm, 40 * mm),
    ], name='oa')
    return sk

part.extrude(padA, depth=8 * mm, name='PadA')

@part.sketch(part.XY_plane, name='padB')
def padB(sk):
    sk.polyline([
        (50 * mm, 0 * mm),
        (90 * mm, 0 * mm),
        (90 * mm, 40 * mm),
        (50 * mm, 40 * mm),
    ], name='ob')
    return sk

part.extrude(padB, depth=8 * mm, name='PadB')

@part.sketch(part.plane_from_face('PadA.top'), name='grilleA')
def grilleA(sk):
    sk.polyline([
        (-15 * mm, -15 * mm),
        (15 * mm, -15 * mm),
        (15 * mm, 15 * mm),
        (-15 * mm, 15 * mm),
    ], name='ga')
    return sk

grilleA()

@part.sketch(part.plane_from_face('PadB.top'), name='grilleB')
def grilleB(sk):
    sk.polyline([
        (-15 * mm, -15 * mm),
        (15 * mm, -15 * mm),
        (15 * mm, 15 * mm),
        (-15 * mm, 15 * mm),
    ], name='gb')
    return sk

grilleB()
"""

OPEN_HOST = HOST + """
@part.sketch(part.plane_from_face('PadA.top'), name='grilleC')
def grilleC(sk):
    sk.polyline([
        (-10 * mm, -10 * mm),
        (10 * mm, -10 * mm),
        (10 * mm, 10 * mm),
    ], closed=False, name='gc')
    return sk

grilleC()
"""

DEFAULT_CALL = 'part.vent(grilleA, 2 * mm, 2, 2, 8 * mm)'
NAMED_CALL = "part.vent(grilleB, 2 * mm, 2, 2, 8 * mm, name='Grill')"

REPO = Path(__file__).resolve().parents[1]


def _require_api():
    assert _API, 'Vent command modules are missing on this pin'


def _run(source: str):
    result = KenformaRunner().run_source(source)
    assert result.success and result.part is not None, list(result.errors or [])
    return result.part


def _spec(**kwargs):
    values = dict(
        sketch_token='grilleA',
        sketch_name='grilleA',
        boundary=2.0,
        ribs=DEFAULT_RIBS,
        spars=DEFAULT_SPARS,
        depth=8.0,
        name='',
        length_unit='mm',
    )
    values.update(kwargs)
    return VentSpec(**values)


def _feature_call(source: str) -> str:
    lines = [line for line in source.splitlines() if line.strip()]
    return lines[-1] if lines else ''


def _load_source(window, source: str, part) -> str:
    window._editor.setText(source)
    window._last_part = part
    window._dirty = False
    window._update_title()
    return window._editor.text()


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


def _write_dejavu_conf(tmp_path: Path) -> Path:
    cache = tmp_path / 'fc-dejavu-only-l39-206'
    cache.mkdir(parents=True, exist_ok=True)
    conf = tmp_path / 'fonts-dejavu-only.conf'
    conf.write_text(DEJAVU_CONF.format(cache=cache), encoding='utf-8')
    return conf


def _relaunch_at_dpi(dpi, nodeid, tmp_path, *, dejavu=False):
    env = os.environ.copy()
    env['QT_FONT_DPI'] = str(dpi)
    env['QT_QPA_PLATFORM'] = os.environ.get('QT_QPA_PLATFORM') or 'offscreen'
    env['PYTHONDONTWRITEBYTECODE'] = '1'
    if dejavu:
        env['FONTCONFIG_FILE'] = str(_write_dejavu_conf(tmp_path))
    else:
        env.pop('FONTCONFIG_FILE', None)
    proc = subprocess.run(
        [sys.executable, '-m', 'pytest', '-q', '--tb=line',
         '-p', 'no:cacheprovider', '-p', 'no:randomly', '-p', 'no:xdist',
         nodeid],
        cwd=str(REPO), env=env, capture_output=True, text=True, timeout=180)
    out = proc.stdout + proc.stderr
    assert proc.returncode == 0, out[-4000:]


def _relaunch_under_dejavu(nodeid, tmp_path):
    env = os.environ.copy()
    env['FONTCONFIG_FILE'] = str(_write_dejavu_conf(tmp_path))
    env['QT_QPA_PLATFORM'] = os.environ.get('QT_QPA_PLATFORM') or 'offscreen'
    env['PYTHONDONTWRITEBYTECODE'] = '1'
    proc = subprocess.run(
        [sys.executable, '-m', 'pytest', '-q', '--tb=line',
         '-p', 'no:cacheprovider', '-p', 'no:randomly', '-p', 'no:xdist',
         nodeid],
        cwd=str(REPO), env=env, capture_output=True, text=True, timeout=180)
    out = proc.stdout + proc.stderr
    assert proc.returncode == 0, out[-4000:]


def _park_at_bottom(dialog):
    available = dialog.screen().availableGeometry()
    frame = dialog.frameGeometry()
    slack = available.bottom() - frame.bottom()
    if slack > 0:
        dialog.move(dialog.x(), dialog.y() + slack)


def _assert_frame_and_buttons_on_screen(dialog):
    available = dialog.screen().availableGeometry()
    frame = dialog.frameGeometry()
    avail_right = available.x() + available.width()
    avail_bottom = available.y() + available.height()
    assert frame.x() >= available.x(), (frame.getRect(), available.getRect())
    assert frame.y() >= available.y(), (frame.getRect(), available.getRect())
    assert frame.x() + frame.width() <= avail_right, (
        f'frame {frame.getRect()} past available right {available.getRect()}')
    assert frame.y() + frame.height() <= avail_bottom, (
        f'frame {frame.getRect()} past available bottom {available.getRect()}')
    box = dialog._ok.parent()
    top = box.mapToGlobal(box.rect().topLeft())
    assert top.x() >= available.x()
    assert top.y() >= available.y()
    assert top.x() + box.width() <= avail_right, (
        f'OK/Cancel at {top.x(), top.y(), box.width(), box.height()} '
        f'past available {available.getRect()}')
    assert top.y() + box.height() <= avail_bottom, (
        f'OK/Cancel at {top.x(), top.y(), box.width(), box.height()} '
        f'past available bottom {available.getRect()}')


def _assert_note_reaches_hfw(dialog):
    note = dialog._note
    assert note is not None and note.text(), 'expected a refusal note'
    width = int(note.width()) if int(note.width()) > 1 else 1
    if hasattr(dialog, '_inner_note_width'):
        width = max(width, int(dialog._inner_note_width()))
    hfw = int(note.heightForWidth(max(width, 1)) or 0)
    needed = hfw
    if hasattr(dialog, 'note_needed_height'):
        needed = max(needed, int(dialog.note_needed_height(width) or 0))
    label_h = int(note.height())
    content_h = 0
    scroll = getattr(dialog, '_note_scroll', None)
    if scroll is not None:
        widget = scroll.widget()
        if widget is not None:
            content_h = max(
                int(widget.height()),
                int(widget.minimumHeight()),
                int(widget.sizeHint().height()),
            )
    assert label_h >= hfw or content_h >= needed, (
        f'note height {label_h} < hfw {hfw}; scroll content {content_h} '
        f'< needed {needed}; text={note.text()!r}')
    assert int(note.maximumHeight()) >= max(hfw, 16777215) or int(
        note.maximumHeight()) >= needed, (
        f'note label was clamped to maximumHeight={note.maximumHeight()} '
        f'(hfw={hfw})')


def _assert_buttons_clear_of_body(dialog):
    buttons = getattr(dialog, '_buttons', None)
    scroll = getattr(dialog, '_note_scroll', None)
    note = getattr(dialog, '_note', None)
    assert buttons is not None and scroll is not None
    br = QRect(buttons.mapToGlobal(buttons.rect().topLeft()), buttons.size())
    sr = QRect(scroll.mapToGlobal(scroll.rect().topLeft()), scroll.size())
    inter = br.intersected(sr)
    area = int(inter.width()) * int(inter.height()) if inter.isValid() else 0
    if inter.width() <= 0 or inter.height() <= 0:
        area = 0
    assert area == 0, (
        f'button-row {br.getRect()} intersects body/scroll {sr.getRect()} '
        f'area={area}')
    available = dialog.screen().availableGeometry()
    avail_bottom = available.y() + available.height()
    assert sr.y() >= available.y(), (
        f'scroll {sr.getRect()} is above available {available.getRect()}')
    assert sr.y() + sr.height() <= avail_bottom, (
        f'scroll {sr.getRect()} past available bottom {available.getRect()}')
    hfw = 0
    if note is not None and note.text():
        width = int(note.width()) if int(note.width()) > 1 else 1
        hfw = int(note.heightForWidth(max(width, 1)) or 0)
    usable = min(hfw, max(24, int(sr.height()))) if hfw else 24
    assert int(scroll.height()) >= min(usable, hfw or 24), (
        f'scroll collapsed to {scroll.height()}px '
        f'(needed min({usable}, hfw={hfw})); rect={sr.getRect()}')


def _assert_plain_user_copy(text: str) -> None:
    body = '' if text is None else str(text)
    assert 'Part.vent:' not in body
    assert not body.startswith('Part.vent')
    assert 'NONPOSITIVE_' not in body
    assert 'COUNT_NOT_INT' not in body
    assert 'COUNT_NEGATIVE' not in body
    assert 'BOUNDARY_TOO_WIDE' not in body
    assert 'SLATS_FILL' not in body
    assert 'OFF_FACE' not in body
    assert 'PARTLY_OFF' not in body
    assert 'NO_SKETCH' not in body
    assert 'OPEN_PROFILE' not in body
    assert 'NO_OCC' not in body
    assert 'NO_BODY' not in body


def _open_dialog(window, qapp, source=HOST, part=None):
    _require_api()
    if part is None:
        part = _run(source)
    _load_source(window, source, part)
    dialog = VentDialog(
        parent=window, window=window, source=source, part=part)
    dialog.show()
    _settle(qapp)
    return dialog


def _grab_sha(dialog) -> str:
    image = dialog.grab().toImage().convertToFormat(QImage.Format.Format_ARGB32)
    bits = image.bits()
    bits.setsize(image.sizeInBytes())
    return hashlib.sha256(bytes(bits)).hexdigest()


def _assert_live_matches_fresh(
        window, qapp, part, *, pixel_sha=False, grown='26px',
        restore_home=True):
    def fresh(font_spec):
        _chrome(qapp, font_spec)
        dialog = _open_dialog(window, qapp, part=part)
        try:
            _settle(qapp, 8)
            size = dialog.size()
            sha = _grab_sha(dialog) if pixel_sha else None
            return size, sha
        finally:
            _teardown(dialog)

    home = '13px'
    fresh_home_size, fresh_home_sha = fresh(home)
    fresh_grown_size, fresh_grown_sha = fresh(grown)

    _chrome(qapp, home)
    dialog = _open_dialog(window, qapp, part=part)
    try:
        _settle(qapp, 8)
        _chrome(qapp, grown)
        _settle(qapp, 8)
        live_grown = dialog.size()
        if restore_home:
            assert dialog.width() == fresh_grown_size.width(), (
                f'after {home} -> {grown} Vent is '
                f'{dialog.width()}x{dialog.height()}; a fresh {grown} open '
                f'is {fresh_grown_size.width()}x{fresh_grown_size.height()}')
        else:
            assert live_grown == fresh_grown_size, (
                f'after {home} -> {grown} Vent is '
                f'{live_grown.width()}x{live_grown.height()}; a fresh '
                f'{grown} open is {fresh_grown_size.width()}x'
                f'{fresh_grown_size.height()}')
            if pixel_sha:
                live_sha = _grab_sha(dialog)
                assert live_sha == fresh_grown_sha, (
                    f'after {home} -> {grown} Vent SHA {live_sha} != '
                    f'fresh {grown} SHA {fresh_grown_sha}')
        if restore_home:
            _chrome(qapp, home)
            _settle(qapp, 8)
            live_size = dialog.size()
            assert live_size == fresh_home_size, (
                f'after {home} -> {grown} -> {home} Vent is '
                f'{live_size.width()}x{live_size.height()}; a fresh {home} '
                f'open is {fresh_home_size.width()}x{fresh_home_size.height()}')
            if pixel_sha:
                live_sha = _grab_sha(dialog)
                assert live_sha == fresh_home_sha, (
                    f'after {home} -> {grown} -> {home} Vent SHA {live_sha} != '
                    f'fresh {home} SHA {fresh_home_sha}')
    finally:
        _teardown(dialog)
        _chrome(qapp, home)


def _mnemonic_keys(dialog):
    keys = []
    for widget in dialog.findChildren((QAbstractButton, QLabel)):
        text = widget.text() or ''
        i = 0
        while i < len(text):
            if text[i] == '&':
                if i + 1 < len(text) and text[i + 1] == '&':
                    i += 2
                    continue
                if i + 1 < len(text):
                    keys.append(text[i + 1].upper())
                i += 2
                continue
            i += 1
    return keys


def _select_face(window, identifier: str) -> None:
    window.selection.replace(None, identifier)


def _poison_seed_stubs(window) -> None:
    window._selected_face_identifier = 'PadA.top'
    window._selected_sketch_name = 'grilleA'


def _seed_host(ident: str):
    host = SimpleNamespace()
    host.selection = FaceSelection()
    host.selection.replace(None, ident)
    _poison_seed_stubs(host)
    return host


def _profile_tokens(dialog) -> list[str]:
    combo = dialog._profile
    return [str(combo.itemData(i) or '') for i in range(combo.count())]


@pytest.fixture(scope='module')
def qapp():
    yield QApplication.instance() or QApplication([])


@pytest.fixture
def window(qapp, tmp_path, monkeypatch):
    settings_file = tmp_path / 'l39-vent.ini'

    def _settings(self):
        from PyQt6.QtCore import QSettings
        return QSettings(str(settings_file), QSettings.Format.IniFormat)

    monkeypatch.setattr(KenformaMainWindow, '_settings', _settings)
    theme = None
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
    built._refresh_overlay_lines = lambda: None
    built._refresh_sketch_on_plane_actions = lambda: None
    built._render_drawing_preview = lambda *a, **k: None
    viewport = built._viewport
    viewport.load_part = lambda *a, **k: None
    viewport.load_assembly = lambda *a, **k: None
    viewport.note_dof_stroke = lambda: None
    viewport.note_dof_constraint = lambda: None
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


class TestLiterals:
    def test_title_and_key(self):
        _require_api()
        assert TITLE_VENT == 'Vent…'
        assert KEY_VENT == 'vent'
        assert 'vent' in VENT_KEYWORDS
        assert DEFAULT_RIBS == 2
        assert DEFAULT_SPARS == 2

    def test_plain_message_strips_kernel_prefix(self):
        _require_api()
        assert 'Part.vent:' not in plain_error_text(
            'Part.vent: unexpected kernel failure')
        assert 'Part.vent' not in plain_error_text(
            'Part.vent(boundary=...) needs a positive frame width.')
        assert 'NONPOSITIVE_BOUNDARY' not in plain_error_text(
            'NONPOSITIVE_BOUNDARY')
        assert plain_error_text('NONPOSITIVE_BOUNDARY') == bad_boundary_message(
            'mm')
        assert plain_error_text("'Grill': vent is partly off the face.") == (
            'The vent is partly off the face.')


class TestValidate:
    def test_zero_boundary_is_refused_with_plain_copy(self):
        _require_api()
        part = _run(HOST)
        spec, error, field = validate_vent_input(
            sketch_token='grilleA', boundary_text='0', ribs_text='2',
            spars_text='2', depth_text='8', part=part, source=HOST)
        assert spec is None
        assert field == 'boundary'
        _assert_plain_user_copy(error)
        assert error == bad_boundary_message('mm')

    def test_reserved_name_is_refused(self):
        _require_api()
        part = _run(HOST)
        spec, error, field = validate_vent_input(
            sketch_token='grilleA', boundary_text='2', ribs_text='2',
            spars_text='2', depth_text='8', name='part', part=part,
            source=HOST)
        assert spec is None
        assert field == 'name'
        assert error == RESERVED_FEATURE_NAME


class TestSeedHelper:
    def test_seed_from_real_selection_prefers_a_non_first_face(self):
        _require_api()
        part = _run(HOST)
        options = list_vent_sketches(HOST, part)
        tokens = [row.token for row in options]
        assert tokens[0] == 'grilleA'
        assert 'grilleB' in tokens
        host = _seed_host('PadB.top')
        option = seed_sketch_option(options, host)
        assert option is not None
        assert option.token == 'grilleB'
        assert selected_face_identifiers(host) == ('PadB.top',)

    def test_seed_from_real_selection_resolves_a_sketch_name(self):
        _require_api()
        part = _run(HOST)
        options = list_vent_sketches(HOST, part)
        assert options[0].token == 'grilleA'
        host = _seed_host('grilleB')
        option = seed_sketch_option(options, host)
        assert option is not None
        assert option.token == 'grilleB'
        assert selected_face_identifiers(host) == ('grilleB',)

    def test_seed_from_real_selection_resolves_an_edge(self):
        _require_api()
        part = _run(HOST)
        options = list_vent_sketches(HOST, part)
        assert options[0].token == 'grilleA'
        assert owning_face_identifier('PadB.top.e0') == 'PadB.top'
        host = _seed_host('PadB.top.e0')
        option = seed_sketch_option(options, host)
        assert option is not None
        assert option.token == 'grilleB'
        assert selected_face_identifiers(host) == ('PadB.top.e0',)

    def test_unresolvable_live_selection_does_not_fall_back(self):
        _require_api()
        part = _run(HOST)
        options = list_vent_sketches(HOST, part)
        host = _seed_host('NoSuch.face')
        assert seed_sketch_option(options, host) is None
        assert selected_face_identifiers(host) == ('NoSuch.face',)

    def test_overlay_sketch_pick_seeds_when_face_selection_is_empty(self):
        _require_api()
        part = _run(HOST)
        options = list_vent_sketches(HOST, part)
        overlay = SimpleNamespace(_selected_sketches={'grilleB'})
        viewport = SimpleNamespace(_sketch_overlay=lambda: overlay)
        host = SimpleNamespace()
        host.selection = FaceSelection()
        host._viewport = viewport
        _poison_seed_stubs(host)
        option = seed_sketch_option(options, host)
        assert option is not None
        assert option.token == 'grilleB'

    def test_seed_revert_mutant_fails_sketch_and_edge_pins(self):
        _require_api()
        part = _run(HOST)
        options = list_vent_sketches(HOST, part)

        def revert(opts, window=None, *, selected=''):
            return opts[0] if opts else None

        for ident in ('grilleB', 'PadB.top.e0'):
            host = _seed_host(ident)
            real = seed_sketch_option(options, host)
            assert real is not None and real.token == 'grilleB'
            mutant = revert(options, host)
            with pytest.raises(AssertionError):
                assert mutant is not None and mutant.token == 'grilleB'

        host = _seed_host('NoSuch.face')
        assert seed_sketch_option(options, host) is None
        with pytest.raises(AssertionError):
            assert revert(options, host) is None


class TestEmit:
    def test_default_and_named_calls(self):
        _require_api()
        assert format_vent_call(_spec()) == DEFAULT_CALL
        assert format_vent_call(_spec(
            sketch_token='grilleB', sketch_name='grilleB', name='Grill',
        )) == NAMED_CALL

    def test_plan_appends_the_call(self):
        _require_api()
        part = _run(HOST)
        edit = apply_vent(HOST, _spec(), part=part)
        assert isinstance(edit, SourceEdit), edit
        assert _feature_call(edit.text) == DEFAULT_CALL


class TestDiscovery:
    def test_one_vent_row(self):
        found = _discovered()
        rows = [cmd for cmd in found if cmd.spec.key == KEY_VENT]
        assert len(rows) == 1, 'Vent command is missing on this pin'
        _require_api()
        cmd = rows[0]
        assert cmd.spec.title == TITLE_VENT
        assert cmd.spec.keywords == VENT_KEYWORDS
        assert cmd.spec.group == 'Features'
        assert cmd.spec.contexts == frozenset(('part',))
        assert cmd.origin.endswith('.cmd_68_vent')
        assert cmd.spec.enabled is vent_command_enabled
        assert cmd.disabled_reason is vent_disabled_reason
        assert cmd.bind is bind_vent
        specs = [row.spec for row in found] + list(COMMAND_REGISTRY)
        keys = [item.key for item in filter_commands('vent', specs)]
        assert KEY_VENT in keys
        assert keys.count(KEY_VENT) == 1

    def test_disabled_in_an_assembly_window(self):
        _require_api()
        assembly_window = SimpleNamespace(
            _file_path='two_box.kenforma',
            _mate_result=SimpleNamespace(assembly=object()),
            _editor=SimpleNamespace(text=lambda: 'asm = Assembly(name="a")\n'),
            _last_part=None,
        )
        assert vent_disabled_reason(assembly_window) == ASSEMBLY_REFUSAL
        assert vent_command_enabled(assembly_window) is False


class TestImportHygiene:
    def test_subprocess_import_leaves_dialog_and_qtwidgets_out(self):
        _require_api()
        script = (
            'import sys\n'
            f'import {CMD_MODULE} as cmd\n'
            'assert cmd.__name__ == %r\n'
            f'assert {DIALOG!r} not in sys.modules\n'
            "assert 'PyQt6.QtWidgets' not in sys.modules\n"
            'print("ok")\n'
        ) % CMD_MODULE
        proc = subprocess.run(
            [sys.executable, '-c', script],
            check=False,
            capture_output=True,
            text=True,
            cwd=str(Path(__file__).resolve().parents[1]),
        )
        assert proc.returncode == 0, proc.stdout + proc.stderr
        assert proc.stdout.strip() == 'ok'

    def test_bind_does_not_import_dialog(self):
        _require_api()
        dialog_key = DIALOG
        saved = {
            key: sys.modules[key]
            for key in (dialog_key,)
            if key in sys.modules
        }
        sys.modules.pop(dialog_key, None)
        try:
            trigger = bind_vent(SimpleNamespace())
            assert callable(trigger)
            assert dialog_key not in sys.modules
        finally:
            sys.modules.update(saved)


class TestSuccessPath:
    def test_window_write_inserts_the_call(self, window):
        _require_api()
        part = _run(HOST)
        before = _load_source(window, HOST, part)
        writes = _count_writes(window)
        edit = apply_vent_to_window(window, _spec())
        assert isinstance(edit, SourceEdit), edit
        assert _feature_call(window._editor.text()) == DEFAULT_CALL
        assert window._editor.text() != before
        assert writes, 'expected one feature-source write'


class TestLiveValidation:
    def test_zero_boundary_keeps_ok_off_with_plain_copy(self, window, qapp):
        _require_api()
        part = _run(HOST)
        _load_source(window, HOST, part)
        dlg = VentDialog(
            parent=window, window=window, source=HOST, part=part)
        try:
            dlg.set_boundary('0')
            _settle(qapp)
            assert dlg._ok.isEnabled() is False
            _assert_plain_user_copy(dlg.last_error)
            assert dlg.last_error == bad_boundary_message('mm')
            assert dlg.commit() is False
            assert dlg.committed is False
        finally:
            _teardown(dlg)


class TestCancelWritesNothing:
    def test_cancel_writes_nothing(self, window, qapp):
        _require_api()
        part = _run(HOST)
        before = _load_source(window, HOST, part)
        writes = _count_writes(window)
        dlg = VentDialog(
            parent=window, window=window, source=HOST, part=part)
        try:
            dlg.show()
            dlg.set_boundary('2')
            dlg.set_name('Grill')
            _settle(qapp)
            dlg._cancel.click()
            _settle(qapp)
            assert dlg.committed is False
            assert writes == []
            assert window._editor.text() == before
        finally:
            _teardown(dlg)


class TestEscWritesNothing:
    def test_escape_writes_nothing(self, window, qapp):
        _require_api()
        part = _run(HOST)
        before = _load_source(window, HOST, part)
        writes = _count_writes(window)
        dlg = VentDialog(
            parent=window, window=window, source=HOST, part=part)
        try:
            dlg.show()
            dlg.set_boundary('2')
            dlg.set_name('Grill')
            _settle(qapp)
            QTest.keyClick(dlg, Qt.Key.Key_Escape)
            _settle(qapp)
            assert dlg.committed is False
            assert writes == []
            assert window._editor.text() == before
        finally:
            _teardown(dlg)


class TestSeedSelection:
    def test_combo_seeds_from_real_window_selection_non_first(
            self, window, qapp, monkeypatch):
        _require_api()
        part = _run(HOST)
        options = list_vent_sketches(HOST, part)
        first = options[0].token
        chosen = 'grilleB'
        assert chosen != first
        _poison_seed_stubs(window)
        window.selection.clear()
        window.selection.replace(None, 'PadB.top')
        _load_source(window, HOST, part)

        dlg = VentDialog(
            parent=window, window=window, source=HOST, part=part)
        try:
            dlg.show()
            _settle(qapp)
            assert dlg.selected_sketch() == chosen
            assert isinstance(window.selection, FaceSelection)
        finally:
            _teardown(dlg)

        monkeypatch.setattr(
            VentDialog, 'exec', lambda self: (self.show() or 0))
        _clear_product_command_cache()
        window._open_command_palette()
        pal = window._command_palette
        pal._query.setText('vent')
        _settle(qapp)
        QTest.keyClick(pal._query, Qt.Key.Key_Return)
        _settle(qapp, 8)
        dlg = getattr(window, '_vent_dialog', None)
        try:
            assert dlg is not None
            assert dlg.selected_sketch() == chosen
        finally:
            _teardown(dlg)
            if pal is not None:
                pal.hide()
                _settle(qapp)

    def test_combo_seeds_from_real_window_selection_sketch(
            self, window, qapp):
        _require_api()
        part = _run(HOST)
        _poison_seed_stubs(window)
        window.selection.clear()
        window.selection.replace(None, 'grilleB')
        _load_source(window, HOST, part)
        dlg = VentDialog(
            parent=window, window=window, source=HOST, part=part)
        try:
            dlg.show()
            _settle(qapp)
            assert dlg.selected_sketch() == 'grilleB'
            assert dlg._ok.isEnabled() is True
            assert isinstance(window.selection, FaceSelection)
            assert selected_face_identifiers(window) == ('grilleB',)
        finally:
            _teardown(dlg)

    def test_combo_seeds_from_real_window_selection_edge(
            self, window, qapp):
        _require_api()
        part = _run(HOST)
        _poison_seed_stubs(window)
        window.selection.clear()
        window.selection.replace(None, 'PadB.top.e0')
        _load_source(window, HOST, part)
        dlg = VentDialog(
            parent=window, window=window, source=HOST, part=part)
        try:
            dlg.show()
            _settle(qapp)
            assert dlg.selected_sketch() == 'grilleB'
            assert dlg._ok.isEnabled() is True
            assert selected_face_identifiers(window) == ('PadB.top.e0',)
        finally:
            _teardown(dlg)

    def test_unresolvable_window_selection_leaves_ok_off(
            self, window, qapp):
        _require_api()
        part = _run(HOST)
        _poison_seed_stubs(window)
        window.selection.clear()
        window.selection.replace(None, 'NoSuch.face')
        _load_source(window, HOST, part)
        dlg = VentDialog(
            parent=window, window=window, source=HOST, part=part)
        try:
            dlg.show()
            _settle(qapp)
            assert dlg.selected_sketch() == ''
            assert dlg._ok.isEnabled() is False
            _assert_plain_user_copy(dlg.last_error)
            assert dlg.last_error == NEED_SKETCH
        finally:
            _teardown(dlg)


class TestOpenSketch:
    def test_open_polyline_is_not_offered_and_refuses_live(
            self, window, qapp):
        _require_api()
        part = _run(OPEN_HOST)
        options = list_vent_sketches(OPEN_HOST, part)
        tokens = [row.token for row in options]
        assert 'grilleC' not in tokens
        spec, error, field = validate_vent_input(
            sketch_token='grilleC', boundary_text='2', ribs_text='2',
            spars_text='2', depth_text='8', part=part, source=OPEN_HOST)
        assert spec is None
        assert field == 'profile'
        assert error == open_loop_message('grilleC')
        assert error == "grilleC isn't a closed loop."
        _assert_plain_user_copy(error)

        _poison_seed_stubs(window)
        window.selection.clear()
        window.selection.replace(None, 'grilleC')
        _load_source(window, OPEN_HOST, part)
        dlg = VentDialog(
            parent=window, window=window, source=OPEN_HOST, part=part)
        try:
            dlg.show()
            _settle(qapp)
            assert 'grilleC' not in _profile_tokens(dlg)
            assert dlg.selected_sketch() == ''
            assert dlg._ok.isEnabled() is False
            _assert_plain_user_copy(dlg.last_error)
            assert dlg.last_error == "grilleC isn't a closed loop."
            assert dlg.commit() is False
            assert dlg.committed is False
        finally:
            _teardown(dlg)


class TestMnemonics:
    def test_accelerators_are_unique(self, window, qapp):
        _require_api()
        dialog = _open_dialog(window, qapp)
        try:
            keys = _mnemonic_keys(dialog)
            dups = sorted({key for key in keys if keys.count(key) > 1})
            assert not dups, f'duplicate accelerators {dups} in {keys}'
            assert dialog._name.placeholderText() == 'Optional'
        finally:
            _teardown(dialog)


class TestTypography:
    """1400x900 application QSS, official typography, real main window."""

    def test_ctor_resize_is_not_a_user_width_request(self, qapp):
        """Fails if VentDialog's ctor resize(420, 360) is left as a
        user width request (#4204 x #4199, same as Mounting Boss)."""
        _require_api()
        dlg = VentDialog(source='', part=None)
        try:
            assert dlg._requested_width is None
        finally:
            _teardown(dlg)

    def test_live_13_26_13_matches_a_fresh_open(self, window, qapp):
        _require_api()
        part = _run(HOST)
        _assert_live_matches_fresh(window, qapp, part, pixel_sha=False)

    def test_live_13_26_13_matches_a_fresh_open_under_dejavu(
            self, window, qapp, request, tmp_path):
        _require_api()
        if not os.environ.get('FONTCONFIG_FILE'):
            _relaunch_under_dejavu(request.node.nodeid, tmp_path)
            return
        part = _run(HOST)
        _assert_live_matches_fresh(window, qapp, part, pixel_sha=True)

    def test_live_13_14pt_matches_a_fresh_open(
            self, window, qapp, request, tmp_path):
        _require_api()
        if _process_dpi() != 96 or os.environ.get('FONTCONFIG_FILE'):
            _relaunch_at_dpi(96, request.node.nodeid, tmp_path, dejavu=False)
            return
        part = _run(HOST)
        _assert_live_matches_fresh(
            window, qapp, part, pixel_sha=False, grown='14pt',
            restore_home=False)

    def test_live_13_14pt_matches_a_fresh_open_under_dejavu(
            self, window, qapp, request, tmp_path):
        _require_api()
        if _process_dpi() != 96 or not os.environ.get('FONTCONFIG_FILE'):
            _relaunch_at_dpi(96, request.node.nodeid, tmp_path, dejavu=True)
            return
        part = _run(HOST)
        _assert_live_matches_fresh(
            window, qapp, part, pixel_sha=True, grown='14pt',
            restore_home=False)

    def test_live_13_14pt_matches_a_fresh_open_at_dpi_144(
            self, window, qapp, request, tmp_path):
        _require_api()
        if _process_dpi() != 144 or os.environ.get('FONTCONFIG_FILE'):
            _relaunch_at_dpi(144, request.node.nodeid, tmp_path, dejavu=False)
            return
        part = _run(HOST)
        _assert_live_matches_fresh(
            window, qapp, part, pixel_sha=False, grown='14pt',
            restore_home=False)

    def test_live_13_14pt_matches_a_fresh_open_at_dpi_144_under_dejavu(
            self, window, qapp, request, tmp_path):
        _require_api()
        if _process_dpi() != 144 or not os.environ.get('FONTCONFIG_FILE'):
            _relaunch_at_dpi(144, request.node.nodeid, tmp_path, dejavu=True)
            return
        part = _run(HOST)
        _assert_live_matches_fresh(
            window, qapp, part, pixel_sha=True, grown='14pt',
            restore_home=False)

    def test_live_grow_stays_on_screen_at_dpi_144(
            self, window, qapp, request, monkeypatch, tmp_path):
        _require_api()
        if _process_dpi() != 144 or os.environ.get('FONTCONFIG_FILE'):
            _relaunch_at_dpi(144, request.node.nodeid, tmp_path, dejavu=False)
            return
        monkeypatch.setattr(
            QScreen, 'availableGeometry',
            lambda self: QRect(0, 0, 533, 533))
        _chrome(qapp, '26px')
        dialog = _open_dialog(window, qapp)
        try:
            _settle(qapp, 8)
            _park_at_bottom(dialog)
            _settle(qapp, 4)
            dialog.set_boundary('0')
            _settle(qapp, 8)
            assert dialog._ok.isEnabled() is False, dialog.last_error
            _assert_plain_user_copy(dialog.last_error)
            _assert_note_reaches_hfw(dialog)
            _assert_frame_and_buttons_on_screen(dialog)
        finally:
            _teardown(dialog)

    def test_live_grow_stays_on_screen_at_dpi_144_under_dejavu(
            self, window, qapp, request, monkeypatch, tmp_path):
        _require_api()
        if _process_dpi() != 144 or not os.environ.get('FONTCONFIG_FILE'):
            _relaunch_at_dpi(144, request.node.nodeid, tmp_path, dejavu=True)
            return
        monkeypatch.setattr(
            QScreen, 'availableGeometry',
            lambda self: QRect(0, 0, 533, 533))
        _chrome(qapp, '26px')
        dialog = _open_dialog(window, qapp)
        try:
            _settle(qapp, 8)
            _park_at_bottom(dialog)
            _settle(qapp, 4)
            dialog.set_boundary('0')
            _settle(qapp, 8)
            assert dialog._ok.isEnabled() is False, dialog.last_error
            _assert_plain_user_copy(dialog.last_error)
            _assert_note_reaches_hfw(dialog)
            _assert_frame_and_buttons_on_screen(dialog)
        finally:
            _teardown(dialog)

    def test_every_refusal_clears_buttons_and_reaches_hfw_on_533_at_dpi_144(
            self, window, qapp, request, monkeypatch, tmp_path):
        _require_api()
        if _process_dpi() != 144 or os.environ.get('FONTCONFIG_FILE'):
            _relaunch_at_dpi(144, request.node.nodeid, tmp_path, dejavu=False)
            return
        monkeypatch.setattr(
            QScreen, 'availableGeometry',
            lambda self: QRect(0, 0, 533, 533))
        _chrome(qapp, '26px')
        dialog = _open_dialog(window, qapp)
        try:
            _settle(qapp, 8)
            available = dialog.screen().availableGeometry()
            assert available.width() == 533 and available.height() == 533
            _park_at_bottom(dialog)
            _settle(qapp, 4)
            live_triggers = (
                lambda: dialog.set_boundary('0'),
                lambda: dialog.set_boundary(''),
                lambda: (dialog.set_boundary('2'), dialog.set_depth('0')),
                lambda: dialog.set_depth(''),
                lambda: (dialog.set_depth('8'), dialog.set_boundary('2,5')),
                lambda: (dialog.set_boundary('2'), dialog.set_ribs('-1')),
                lambda: (dialog.set_ribs('2.5'),),
                lambda: (dialog.set_ribs('2'), dialog.set_spars('-1')),
                lambda: (dialog.set_spars('2'), dialog.set_name('part')),
                lambda: (dialog.set_name(''), dialog.set_boundary('100')),
            )
            for trigger in live_triggers:
                trigger()
                _settle(qapp, 8)
                assert dialog._ok.isEnabled() is False, dialog.last_error
                _assert_plain_user_copy(dialog.last_error)
                _assert_note_reaches_hfw(dialog)
                _assert_frame_and_buttons_on_screen(dialog)
                _assert_buttons_clear_of_body(dialog)
            dialog.set_profile('grilleA')
            dialog.set_boundary('2')
            dialog.set_ribs('2')
            dialog.set_spars('2')
            dialog.set_depth('8')
            dialog.set_name('')
            _settle(qapp, 4)
            for text in vent_refusal_strings('mm'):
                dialog.set_status(text)
                _settle(qapp, 8)
                assert dialog._note.text()
                _assert_plain_user_copy(dialog._note.text())
                _assert_note_reaches_hfw(dialog)
                _assert_frame_and_buttons_on_screen(dialog)
                _assert_buttons_clear_of_body(dialog)
            refused = apply_vent(HOST, _spec(boundary=0), part=_run(HOST))
            assert isinstance(refused, Refusal)
            dialog.set_status(str(refused))
            _settle(qapp, 8)
            _assert_plain_user_copy(dialog.last_error)
            _assert_note_reaches_hfw(dialog)
            _assert_frame_and_buttons_on_screen(dialog)
            _assert_buttons_clear_of_body(dialog)
        finally:
            _teardown(dialog)
