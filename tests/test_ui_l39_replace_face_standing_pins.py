"""
tests/test_ui_l39_replace_face_standing_pins.py
===============================================
Standing Ctrl+K dialog pins for Replace Face… (l39_308).

Seeds from the real ``window.selection`` (face, or an edge / vertex
on it, and a pick on a surface body), with no first-row fallback;
live validation with OK off and plain copy; Cancel / Esc write
nothing; the note sits in a scroll area that reaches heightForWidth
at 26 px / DPI 144 on a 533 px screen with OK / Cancel on screen and
clear of the body; a live 13 -> 26 -> 13 px round trip matches a
fresh open (box fonts and DejaVu-only); mnemonics are unique.
Collection is import-guarded. No display marker.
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

from ._qt import require_editor_qt  # noqa: E402

require_editor_qt()

from PyQt6.QtCore import QEvent, QRect, Qt  # noqa: E402
from PyQt6.QtGui import QFont, QImage, QPalette, QScreen  # noqa: E402
from PyQt6.QtTest import QTest  # noqa: E402
from PyQt6.QtWidgets import (  # noqa: E402
    QAbstractButton, QApplication, QLabel, QScrollArea,
)

from kenforma.ui.mainwindow import KenformaMainWindow  # noqa: E402
from kenforma.ui.selection import FaceSelection  # noqa: E402
from ._ui_window import closing, without_gl  # noqa: E402

try:
    import kenforma.ui.product_replace_face_dialog as dialog_mod  # noqa: E402
    from kenforma.ui.product_clear_dialog_base import (  # noqa: E402
        ClearDialogBase,
    )
    from kenforma.ui.product_replace_face import (  # noqa: E402
        ASSEMBLY_REFUSAL,
        INVALID_FEATURE_NAME,
        MANY_PIECES,
        NEED_FACE,
        NEED_INPUTS,
        NEED_SURFACE,
        NEED_SURFACE_BODY,
        NO_PART,
        RESERVED_FEATURE_NAME,
        SURFACE_MISS,
        UNCHANGED,
        _plain_replace_geometry,
        replace_face_disabled_reason,
        seed_replace_face_from_selection,
        selected_identifiers,
    )
    from kenforma.ui.product_replace_face_dialog import (  # noqa: E402
        ReplaceFaceDialog,
    )
    _API = True
except ImportError:
    _API = False
    dialog_mod = ClearDialogBase = ReplaceFaceDialog = None
    ASSEMBLY_REFUSAL = INVALID_FEATURE_NAME = NEED_FACE = NEED_INPUTS = ''
    NEED_SURFACE = NO_PART = RESERVED_FEATURE_NAME = SURFACE_MISS = ''
    UNCHANGED = MANY_PIECES = NEED_SURFACE_BODY = ''
    seed_replace_face_from_selection = selected_identifiers = None
    _plain_replace_geometry = replace_face_disabled_reason = None


REPO = Path(__file__).resolve().parents[1]

DEJAVU_CONF = """\
<?xml version="1.0"?>
<!DOCTYPE fontconfig SYSTEM "urn:fontconfig:fonts.dtd">
<fontconfig>
  <dir>/usr/share/fonts/truetype/dejavu</dir>
  <cachedir>{cache}</cachedir>
</fontconfig>
"""

HOST = '''\
from kenforma.color import ColorRegistry
from kenforma.part import Material, Part
from kenforma.units import UnitSystem, mm

part = Part(
    name='box',
    units=UnitSystem('mm', 'degree'),
    material=Material.aluminum(),
    registry=ColorRegistry(),
)
side = 10.0 * mm
zero = 0.0 * mm

@part.sketch(part.XY_plane)
def box_profile(sk):
    sk.polyline(
        [(zero, zero), (side, zero), (side, side), (zero, side)],
        name='outline',
    )
    return sk

part.extrude(box_profile, depth=10.0 * mm, name='Box')

@part.sketch(part.XZ_plane)
def cap_profile(sk):
    sk.polyline(
        [(zero, 8.0 * mm), (side, 8.0 * mm)],
        closed=False,
        name='span',
    )
    return sk

part.surface_extrude(cap_profile, depth=side, direction='+Y', name='Cap')
'''

TWO_SURFACES = HOST + '''
@part.sketch(part.XZ_plane)
def cap2_profile(sk):
    sk.polyline(
        [(zero, 6.0 * mm), (side, 6.0 * mm)],
        closed=False,
        name='span2',
    )
    return sk

part.surface_extrude(cap2_profile, depth=side, direction='+Y', name='Cap2')
'''

SOLID_ONLY = HOST.split('@part.sketch(part.XZ_plane)')[0]

KERNEL_TOKENS = ('Part.replace_face', 'replace_face:', 'Traceback')


def _require_api():
    assert _API, (
        'Replace Face command is missing on this pin '
        '(kenforma.ui.product_replace_face_dialog)')


def _run(source: str):
    result = KenformaRunner().run_source(source)
    assert result.success and result.part is not None, list(result.errors or [])
    return result.part


def _load_source(window, source: str, part) -> str:
    window._editor.setText(source)
    window._last_part = part
    window._dirty = False
    window._update_title()
    return window._editor.text()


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
    font.setPixelSize(int(font_spec[:-2]))
    qapp.setFont(font)
    qapp.setStyleSheet(sheet.replace('font-size: 13px;',
                                     f'font-size: {font_spec};'))
    _settle(qapp)


def _process_dpi():
    return int(os.environ.get('QT_FONT_DPI') or '96')


def _write_dejavu_conf(tmp_path: Path) -> Path:
    cache = tmp_path / 'fc-dejavu-only-l39-308'
    cache.mkdir(parents=True, exist_ok=True)
    conf = tmp_path / 'fonts-dejavu-only.conf'
    conf.write_text(DEJAVU_CONF.format(cache=cache), encoding='utf-8')
    return conf


def _relaunch(nodeid, tmp_path, *, dpi=None, dejavu=False):
    env = os.environ.copy()
    if dpi is not None:
        env['QT_FONT_DPI'] = str(dpi)
    env['QT_QPA_PLATFORM'] = os.environ.get('QT_QPA_PLATFORM') or 'offscreen'
    env['PYTHONDONTWRITEBYTECODE'] = '1'
    if dejavu:
        env['FONTCONFIG_FILE'] = str(_write_dejavu_conf(tmp_path))
    proc = subprocess.run(
        [sys.executable, '-m', 'pytest', '-q', '--tb=line',
         '-p', 'no:cacheprovider', '-p', 'no:randomly', '-p', 'no:xdist',
         nodeid],
        cwd=str(REPO), env=env, capture_output=True, text=True, timeout=180)
    out = proc.stdout + proc.stderr
    assert proc.returncode == 0, out[-4000:]


def _park_at_bottom(dialog):
    available = dialog.screen().availableGeometry()
    slack = available.bottom() - dialog.frameGeometry().bottom()
    if slack > 0:
        dialog.move(dialog.x(), dialog.y() + slack)


def _assert_frame_and_buttons_on_screen(dialog):
    available = dialog.screen().availableGeometry()
    frame = dialog.frameGeometry()
    right = available.x() + available.width()
    bottom = available.y() + available.height()
    assert frame.x() >= available.x(), (frame.getRect(), available.getRect())
    assert frame.y() >= available.y(), (frame.getRect(), available.getRect())
    assert frame.x() + frame.width() <= right, (
        frame.getRect(), available.getRect())
    assert frame.y() + frame.height() <= bottom, (
        frame.getRect(), available.getRect())
    box = dialog._ok.parent()
    top = box.mapToGlobal(box.rect().topLeft())
    assert top.x() >= available.x() and top.y() >= available.y()
    assert top.x() + box.width() <= right
    assert top.y() + box.height() <= bottom, (
        f'OK/Cancel at {top.y()}+{box.height()} past {available.getRect()}')


def _assert_note_reaches_hfw(dialog):
    note = dialog._note
    assert note is not None and note.text(), 'expected a refusal note'
    width = max(int(note.width()), 1)
    hfw = int(note.heightForWidth(width) or 0)
    needed = hfw
    if hasattr(dialog, 'note_needed_height'):
        needed = max(needed, int(dialog.note_needed_height(width) or 0))
    content_h = 0
    scroll = dialog._note_scroll
    if scroll is not None and scroll.widget() is not None:
        widget = scroll.widget()
        content_h = max(int(widget.height()), int(widget.minimumHeight()),
                        int(widget.sizeHint().height()))
    assert int(note.height()) >= hfw or content_h >= needed, (
        f'note {note.height()} < hfw {hfw}; scroll content {content_h} '
        f'< needed {needed}; text={note.text()!r}')
    assert int(note.maximumHeight()) >= needed, (
        f'note label clamped to {note.maximumHeight()} (hfw={hfw})')


def _assert_buttons_clear_of_body(dialog):
    buttons, scroll = dialog._buttons, dialog._note_scroll
    br = QRect(buttons.mapToGlobal(buttons.rect().topLeft()), buttons.size())
    sr = QRect(scroll.mapToGlobal(scroll.rect().topLeft()), scroll.size())
    inter = br.intersected(sr)
    area = (inter.width() * inter.height()
            if inter.width() > 0 and inter.height() > 0 else 0)
    assert area == 0, (
        f'button row {br.getRect()} overlaps note body {sr.getRect()}')


def _assert_plain(text) -> None:
    body = '' if text is None else str(text)
    for token in KERNEL_TOKENS:
        assert token not in body, (token, body)


def _render_sha(dialog) -> str:
    image = QImage(dialog.size(), QImage.Format.Format_ARGB32)
    image.fill(0)
    dialog.render(image)
    bits = image.constBits()
    bits.setsize(image.sizeInBytes())
    return hashlib.sha256(bytes(bits)).hexdigest()


def _mnemonic_keys(dialog):
    keys = []
    for widget in dialog.findChildren((QAbstractButton, QLabel)):
        text = widget.text() or ''
        i = 0
        while i < len(text):
            if text[i] == '&' and i + 1 < len(text):
                if text[i + 1] != '&':
                    keys.append(text[i + 1].upper())
                i += 2
                continue
            i += 1
    return keys


def _poison_seed_stubs(target) -> None:
    target._selected_face_identifier = 'Box.bottom'
    target._selected_face_identifiers = ('Box.bottom',)
    target._selected_surface_name = 'Cap'


def _select(window, *identifiers) -> None:
    window.selection.clear()
    for ident in identifiers:
        window.selection.add(None, ident)


def _host(*identifiers):
    host = SimpleNamespace(selection=FaceSelection())
    for ident in identifiers:
        host.selection.add(None, ident)
    _poison_seed_stubs(host)
    return host


@pytest.fixture
def no_occ_walk(monkeypatch):
    """Layout and seed pins do not need the OCC cut; the e2e cells do."""
    _require_api()
    monkeypatch.setattr(dialog_mod, 'preflight_replace_face',
                        lambda *_a, **_k: '')


def _open(window, qapp, source=HOST, part=None, picks=('Box.top',)):
    _require_api()
    if part is None:
        part = _run(source)
    _poison_seed_stubs(window)
    _select(window, *picks)
    _load_source(window, source, part)
    dialog = ReplaceFaceDialog(
        parent=window, window=window, source=source, part=part)
    dialog.show()
    _settle(qapp)
    return dialog


@pytest.fixture(scope='module')
def qapp():
    yield QApplication.instance() or QApplication([])


@pytest.fixture
def window(qapp, tmp_path, monkeypatch):
    settings_file = tmp_path / 'l39-replace-face-standing.ini'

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


class TestStructure:
    def test_dialog_is_a_clear_dialog_with_a_scrolling_selectable_note(
            self, window, qapp, no_occ_walk):
        dialog = _open(window, qapp)
        try:
            assert isinstance(dialog, ClearDialogBase)
            scroll = dialog._note_scroll
            assert isinstance(scroll, QScrollArea)
            assert scroll.widget() is dialog._note
            flags = dialog._note.textInteractionFlags()
            assert flags & Qt.TextInteractionFlag.TextSelectableByMouse
        finally:
            _teardown(dialog)

    def test_mnemonics_are_unique(self, window, qapp, no_occ_walk):
        dialog = _open(window, qapp)
        try:
            keys = _mnemonic_keys(dialog)
            assert sorted(keys) == ['N', 'R', 'S'], keys
            assert len(keys) == len(set(keys))
        finally:
            _teardown(dialog)


class TestSeedHelper:
    def test_reads_window_selection_not_stubs(self):
        _require_api()
        part = _run(TWO_SURFACES)
        assert seed_replace_face_from_selection(part, _host()) == ('', '')
        assert seed_replace_face_from_selection(
            part, _host('Box.top')) == ('Box.top', '')
        assert seed_replace_face_from_selection(
            part, _host('Box.top.e0')) == ('Box.top', '')
        assert seed_replace_face_from_selection(
            part, _host('Box.top.v1')) == ('Box.top', '')
        assert seed_replace_face_from_selection(
            part, _host('Cap2.side_0')) == ('', 'Cap2')
        assert seed_replace_face_from_selection(
            part, _host('Box.top', 'Cap2.side_0')) == ('Box.top', 'Cap2')
        assert seed_replace_face_from_selection(
            part, _host('NoSuch.face')) == ('', '')
        assert selected_identifiers(_host('Box.top.e0')) == ('Box.top.e0',)

    def test_latest_matching_pick_wins(self):
        _require_api()
        part = _run(HOST)
        host = _host('Box.side_1', 'Box.top')
        assert seed_replace_face_from_selection(part, host)[0] == 'Box.top'

    def test_surface_body_face_is_never_the_face_seed(self):
        _require_api()
        part = _run(HOST)
        face, surface = seed_replace_face_from_selection(
            part, _host('Cap.side_0'))
        assert face == '' and surface == 'Cap'


class TestLiveSelection:
    def test_non_first_face_pick_seeds_that_face(
            self, window, qapp, no_occ_walk):
        dialog = _open(window, qapp, picks=('Box.top',))
        try:
            assert dialog._face.itemData(0) != 'Box.top'
            assert dialog.selected_face() == 'Box.top'
            assert dialog.selected_surface() == 'Cap'
            assert dialog._ok.isEnabled() is True, dialog.last_error
        finally:
            _teardown(dialog)

    @pytest.mark.parametrize('pick', ('Box.top.e0', 'Box.top.v1'))
    def test_edge_or_vertex_pick_seeds_owning_face(
            self, window, qapp, no_occ_walk, pick):
        dialog = _open(window, qapp, picks=(pick,))
        try:
            assert dialog.selected_face() == 'Box.top'
            assert dialog._ok.isEnabled() is True, dialog.last_error
        finally:
            _teardown(dialog)

    def test_surface_pick_seeds_a_non_first_surface(
            self, window, qapp, no_occ_walk):
        dialog = _open(window, qapp, source=TWO_SURFACES,
                       picks=('Box.top', 'Cap2.side_0'))
        try:
            assert dialog._surface.itemData(0) == 'Cap'
            assert dialog.selected_surface() == 'Cap2'
            assert dialog.selected_face() == 'Box.top'
            assert dialog._ok.isEnabled() is True, dialog.last_error
        finally:
            _teardown(dialog)

    def test_two_surfaces_and_no_surface_pick_leave_surface_unset(
            self, window, qapp, no_occ_walk):
        dialog = _open(window, qapp, source=TWO_SURFACES, picks=('Box.top',))
        try:
            assert dialog._surface.currentIndex() == -1
            assert dialog._ok.isEnabled() is False
            assert dialog.last_error == NEED_SURFACE
            _assert_plain(dialog.last_error)
        finally:
            _teardown(dialog)

    @pytest.mark.parametrize('picks', ((), ('NoSuch.face',)))
    def test_empty_or_unknown_pick_leaves_face_unset_and_ok_off(
            self, window, qapp, no_occ_walk, picks):
        dialog = _open(window, qapp, picks=picks)
        try:
            assert dialog._face.currentIndex() == -1
            assert dialog.selected_face() == ''
            assert dialog._ok.isEnabled() is False
            assert dialog.last_error == NEED_FACE
            _assert_plain(dialog.last_error)
        finally:
            _teardown(dialog)


class TestLiveValidation:
    @pytest.mark.parametrize('name, expected', (
        ('part', RESERVED_FEATURE_NAME),
        ('1x', INVALID_FEATURE_NAME),
    ))
    def test_bad_name_turns_ok_off_live_with_plain_copy(
            self, window, qapp, no_occ_walk, name, expected):
        dialog = _open(window, qapp)
        try:
            assert dialog._ok.isEnabled() is True
            dialog.set_name(name)
            _settle(qapp)
            assert dialog._ok.isEnabled() is False
            assert dialog.last_error == expected
            _assert_plain(dialog.last_error)
            dialog.set_name('Trim')
            _settle(qapp)
            assert dialog._ok.isEnabled() is True
            assert dialog.last_error == ''
        finally:
            _teardown(dialog)

    def test_geometry_miss_turns_ok_off_with_plain_copy(
            self, window, qapp, monkeypatch):
        _require_api()
        monkeypatch.setattr(dialog_mod, 'preflight_replace_face',
                            lambda *_a, **_k: SURFACE_MISS)
        dialog = _open(window, qapp)
        try:
            assert dialog._ok.isEnabled() is False
            assert dialog.last_error == SURFACE_MISS
            _assert_plain(dialog.last_error)
        finally:
            _teardown(dialog)


class TestCancelWritesNothing:
    @pytest.mark.parametrize('how', ('esc', 'cancel'))
    def test_cancel_or_esc_leaves_source_and_undo_alone(
            self, window, qapp, no_occ_walk, how):
        dialog = _open(window, qapp)
        before = window._editor.text()
        try:
            assert dialog._ok.isEnabled() is True
            if how == 'esc':
                QTest.keyClick(dialog, Qt.Key.Key_Escape)
            else:
                dialog._cancel.click()
            _settle(qapp)
            assert dialog.committed is False
            assert dialog.last_edit is None
            assert window._editor.text() == before
            assert window._dirty is False
            assert dialog.isVisible() is False
        finally:
            _teardown(dialog)


class TestCopyFollowUps:
    """#4321 UXC LOWs: the grey row names a command that makes a
    surface body, and a many-pieces cut is plain copy, not kernel text."""

    def test_solid_only_reason_names_surface_commands_that_run_there(self):
        _require_api()
        from kenforma.ui.product_surface_offset import (
            TITLE_SURFACE_OFFSET, surface_offset_command_enabled,
        )
        from kenforma.ui.product_surface_revolve import TITLE_SURFACE_REVOLVE
        solid_only = SimpleNamespace(
            _mate_result=None, _last_part=_run(SOLID_ONLY))
        none = SimpleNamespace(_mate_result=None, _last_part=None)
        ready = SimpleNamespace(_mate_result=None, _last_part=_run(HOST))
        reason = replace_face_disabled_reason(solid_only)
        assert reason == NEED_SURFACE_BODY
        assert reason == (
            'Add a surface body first (Surface Offset… or Surface Revolve…).')
        assert TITLE_SURFACE_OFFSET in reason
        assert TITLE_SURFACE_REVOLVE in reason
        assert surface_offset_command_enabled(solid_only) is True
        assert replace_face_disabled_reason(none) == NEED_INPUTS
        assert replace_face_disabled_reason(ready) == ''
        _assert_plain(reason)

    def test_many_keepers_kernel_text_maps_to_plain_copy(self):
        _require_api()
        from kenforma.part.surfaces import REPLACE_MANY_KEEPERS
        raw = REPLACE_MANY_KEEPERS.format(
            name='TrimTop', old='Box.top', new='Cap')
        shown = _plain_replace_geometry(raw)
        assert shown == MANY_PIECES
        assert shown == (
            'That surface would cut the solid into more than one piece. '
            'Pick a surface that keeps one body.')
        assert 'TrimTop' not in shown
        _assert_plain(shown)

    def test_many_keepers_from_the_evaluator_turns_ok_off_plain(
            self, window, qapp, monkeypatch):
        _require_api()
        from kenforma.export._step import evaluator as evaluator_mod
        from kenforma.export._step.errors import FeatureBuildError
        from kenforma.part.surfaces import REPLACE_MANY_KEEPERS
        raw = REPLACE_MANY_KEEPERS.format(
            name='TrimTop', old='Box.top', new='Cap')

        def _refuse(self, *_a, **_k):
            raise FeatureBuildError(raw)

        monkeypatch.setattr(
            evaluator_mod.FeatureEvaluator, 'evaluate', _refuse)
        dialog = _open(window, qapp)
        try:
            _settle(qapp, 8)
            assert dialog._ok.isEnabled() is False
            assert dialog.last_error == MANY_PIECES
            _assert_plain(dialog.last_error)
            assert 'TrimTop' not in dialog.last_error
        finally:
            _teardown(dialog)


def _refusals():
    return (ASSEMBLY_REFUSAL, NEED_INPUTS, NEED_FACE, NEED_SURFACE,
            INVALID_FEATURE_NAME, RESERVED_FEATURE_NAME, NO_PART,
            SURFACE_MISS, UNCHANGED)


def _needs_dpi144_relaunch(fonts):
    if _process_dpi() != 144:
        return True
    conf = os.environ.get('FONTCONFIG_FILE', '')
    return fonts == 'dejavu' and 'fonts-dejavu-only' not in conf


class TestLayout:
    @pytest.mark.parametrize('fonts', ('box', 'dejavu'))
    def test_every_refusal_reaches_hfw_on_533_screen_at_dpi_144(
            self, window, qapp, request, tmp_path, monkeypatch, no_occ_walk,
            fonts):
        if _needs_dpi144_relaunch(fonts):
            _relaunch(request.node.nodeid, tmp_path, dpi=144,
                      dejavu=fonts == 'dejavu')
            return
        monkeypatch.setattr(QScreen, 'availableGeometry',
                            lambda self: QRect(0, 0, 533, 533))
        _chrome(qapp, '26px')
        dialog = _open(window, qapp)
        try:
            _settle(qapp, 8)
            _park_at_bottom(dialog)
            _settle(qapp, 4)
            for trigger in (lambda: dialog.set_name('part'),
                            lambda: dialog.set_name('1x')):
                trigger()
                _settle(qapp, 8)
                assert dialog._ok.isEnabled() is False
                _assert_plain(dialog.last_error)
                _assert_note_reaches_hfw(dialog)
                _assert_frame_and_buttons_on_screen(dialog)
                _assert_buttons_clear_of_body(dialog)
            dialog.set_name('')
            _settle(qapp, 4)
            for text in _refusals() + (NEED_SURFACE_BODY, MANY_PIECES):
                dialog.set_status(text)
                _settle(qapp, 8)
                assert dialog._note.text()
                _assert_plain(dialog._note.text())
                _assert_note_reaches_hfw(dialog)
                _assert_frame_and_buttons_on_screen(dialog)
                _assert_buttons_clear_of_body(dialog)
        finally:
            _teardown(dialog)
            _chrome(qapp, '13px')

    @pytest.mark.parametrize('fonts', ('box', 'dejavu'))
    def test_note_grow_re_clamps_frame_on_screen(
            self, window, qapp, request, tmp_path, monkeypatch, no_occ_walk,
            fonts):
        if _needs_dpi144_relaunch(fonts):
            _relaunch(request.node.nodeid, tmp_path, dpi=144,
                      dejavu=fonts == 'dejavu')
            return
        monkeypatch.setattr(QScreen, 'availableGeometry',
                            lambda self: QRect(0, 0, 533, 533))
        _chrome(qapp, '26px')
        dialog = _open(window, qapp)
        try:
            _settle(qapp, 8)
            dialog.set_status('')
            _settle(qapp, 4)
            _park_at_bottom(dialog)
            _settle(qapp, 4)
            dialog.set_status(' '.join(_refusals()))
            _settle(qapp, 8)
            _assert_frame_and_buttons_on_screen(dialog)
            _assert_buttons_clear_of_body(dialog)
            _assert_note_reaches_hfw(dialog)
        finally:
            _teardown(dialog)
            _chrome(qapp, '13px')


def _assert_live_matches_fresh(window, qapp, part, *, pixel_sha):
    def fresh(spec):
        _chrome(qapp, spec)
        dialog = _open(window, qapp, part=part)
        try:
            _settle(qapp, 8)
            return dialog.size(), (_render_sha(dialog) if pixel_sha else None)
        finally:
            _teardown(dialog)

    home_size, home_sha = fresh('13px')
    grown_size, _grown_sha = fresh('26px')
    _chrome(qapp, '13px')
    dialog = _open(window, qapp, part=part)
    try:
        _settle(qapp, 8)
        _chrome(qapp, '26px')
        _settle(qapp, 8)
        assert dialog.width() == grown_size.width(), (
            f'13->26 live {dialog.width()}x{dialog.height()} vs fresh '
            f'{grown_size.width()}x{grown_size.height()}')
        _chrome(qapp, '13px')
        _settle(qapp, 8)
        assert dialog.size() == home_size, (
            f'13->26->13 live {dialog.width()}x{dialog.height()} vs fresh '
            f'{home_size.width()}x{home_size.height()}')
        if pixel_sha:
            assert _render_sha(dialog) == home_sha
    finally:
        _teardown(dialog)
        _chrome(qapp, '13px')


class TestTypography:
    def test_live_13_26_13_matches_a_fresh_open(
            self, window, qapp, no_occ_walk):
        _assert_live_matches_fresh(window, qapp, _run(HOST), pixel_sha=False)

    def test_live_13_26_13_matches_a_fresh_open_under_dejavu(
            self, window, qapp, request, tmp_path, no_occ_walk):
        if not os.environ.get('FONTCONFIG_FILE'):
            _relaunch(request.node.nodeid, tmp_path, dejavu=True)
            return
        _assert_live_matches_fresh(window, qapp, _run(HOST), pixel_sha=True)


class TestOkWritesOnce:
    def test_ok_click_writes_exactly_one_call(
            self, window, qapp, no_occ_walk, monkeypatch):
        import kenforma.ui.product_replace_face as product
        calls = []
        real = product.apply_replace_face_to_window

        def counting(*args, **kwargs):
            calls.append(args)
            return real(*args, **kwargs)

        monkeypatch.setattr(dialog_mod, 'apply_replace_face_to_window',
                            counting)
        dialog = _open(window, qapp)
        try:
            dialog.set_name('Trim')
            _settle(qapp)
            assert dialog._ok.isEnabled() is True, dialog.last_error
            dialog._ok.click()
            _settle(qapp, 6)
            assert len(calls) == 1
            assert dialog.committed is True
            text = window._editor.text()
            assert text.count('.replace_face(') == 1
            assert "part.replace_face('Box.top', 'Cap', name='Trim')" in text
        finally:
            _teardown(dialog)
