"""
tests/test_ui_l39_planar_surface.py
===================================
Ctrl+K Planar Surface… (l39_617) for the shipped ``Part.planar_surface``
on a real KenformaMainWindow (no GL).

Pins: one discovered row whose palette queries leave main's top-1
unchanged; Qt-free import and bind; the sketch combo seeds from the real
``window.selection`` (a non-first sketch); every refusal is the kernel's
plain copy (no ``'<name>':`` prefix, no API name) with OK off, and OK is
on exactly when the API plus a cold evaluate accept the call; OK is one
write, one undo step, and builds a surface body; Cancel / Esc write
nothing; unique mnemonics; 13 -> 26 -> 13 px live == fresh on box and
DejaVu fonts; DPI 144 / 533x533 note-reaches-hfw, buttons clear of the
body and live-grow cells. DPI 144 and DejaVu-only cells relaunch this
file's own node (``L39_617_CHILD``). No display marker.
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

import kenforma.ui.product_planar_surface as M  # noqa: E402
from kenforma.ui.product_planar_surface_dialog import (  # noqa: E402
    READY_NOTE,
    UNCHECKED_NOTE,
    open_planar_surface_dialog,
)

REPO = Path(__file__).resolve().parents[1]
DIALOG = 'kenforma.ui.product_planar_surface_dialog'
CMD_MODULE = 'kenforma.ui.product_commands.cmd_76_planar_surface'
CHILD = 'L39_617_CHILD'

SOURCE = """\
from kenforma.units import mm
from kenforma.part import Part

part = Part(name='plate')


@part.sketch(part.XY_plane, name='Outer')
def outer(sk):
    sk.polyline([(0 * mm, 0 * mm), (10 * mm, 0 * mm),
                 (10 * mm, 20 * mm), (0 * mm, 20 * mm)])
    return sk


@part.sketch(part.XY_plane, name='Pair')
def pair(sk):
    sk.polyline([(0 * mm, 0 * mm), (10 * mm, 0 * mm),
                 (10 * mm, 10 * mm), (0 * mm, 10 * mm)])
    sk.polyline([(30 * mm, 0 * mm), (40 * mm, 0 * mm),
                 (40 * mm, 10 * mm), (30 * mm, 10 * mm)])
    return sk


@part.sketch(part.XY_plane, name='Lid')
def lid(sk):
    sk.polyline([(0 * mm, 0 * mm), (30 * mm, 0 * mm),
                 (30 * mm, 30 * mm), (0 * mm, 30 * mm)])
    return sk
"""

OPEN_SOURCE = SOURCE + """

@part.sketch(part.XY_plane, name='Rail')
def rail(sk):
    a = sk.point(0 * mm, 0 * mm)
    b = sk.point(50 * mm, 0 * mm)
    sk.line(a, b)
    return sk
"""

CAP_SOURCE = SOURCE + "\npart.planar_surface(outer, name='Cap')\n"
PARK_SOURCE = OPEN_SOURCE + "\npart.planar_surface(outer, name='Cap')\n"

DEJAVU_CONF = """\
<?xml version="1.0"?>
<!DOCTYPE fontconfig SYSTEM "urn:fontconfig:fonts.dtd">
<fontconfig>
  <dir>/usr/share/fonts/truetype/dejavu</dir>
  <cachedir>/tmp/fc-dejavu-only-l39-617</cachedir>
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
    for bad in ('Part.', 'planar_surface', "'Outer':", "'Pair':",
                "'Lid':", 'PlanarSurface1', 'Execution error:', 'Traceback'):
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


def _has_occ() -> bool:
    try:
        import OCC.Core.BRepBuilderAPI  # noqa: F401
    except Exception:
        return False
    return True


def _summary(sketch: str = 'Lid') -> str:
    """The ready line: the checked one with OpenCASCADE, else the
    honest unchecked one (the outline is not built without it)."""
    note = READY_NOTE if _has_occ() else UNCHECKED_NOTE
    return note.format(sketch=sketch)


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
        conf = Path('/tmp/l39-617-dejavu.conf')
        conf.write_text(DEJAVU_CONF, encoding='utf-8')
        Path('/tmp/fc-dejavu-only-l39-617').mkdir(parents=True, exist_ok=True)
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
        first_r = _mapped_rect(dialog._sketch, dialog)
        assert body_r.intersects(first_r), (
            body_r.getRect(), first_r.getRect())
        return
    for field in (dialog._sketch, dialog._name):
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


def _assert_host_duplicate_copy(text: str, host) -> None:
    n_feat = len(list(getattr(host, '_features', None) or host.features))
    positions = [int(n) for n in re.findall(r'position (\d+)', text)]
    assert positions and max(positions) <= n_feat, (positions, n_feat, text)
    assert not re.search(r'\b[a-z]+(?:_[a-z]+)+\b', text), text
    assert 'OK will still add this surface' in text
    assert 'planar_surface' not in text and 'snake' not in text


def _assert_duplicate_warning(dialog, host, name='Cap'):
    text = dialog._note.text()
    assert f"Another feature is already named {name!r}" in text, text
    assert 'OK will still add this surface' in text, text
    assert text.endswith(_summary('Lid')), text
    _assert_host_duplicate_copy(text, host)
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
    settings_file = tmp_path / 'l39-planar-surface.ini'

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
    dialog = open_planar_surface_dialog(window)
    assert dialog is not None
    _settle(qapp, 6)
    return dialog


def _pick(dialog, qapp, token):
    index = next(i for i in range(dialog._sketch.count())
                 if dialog._sketch.itemData(i)[0] == token)
    dialog._sketch.setCurrentIndex(index)
    _settle(qapp, 4)


def _surfaces(window):
    part = window._last_part
    return [f.name for f in part.features if f.kind == 'planar_surface']


def _cold_kernel(source, token, name=''):
    """``''`` when the API and a cold evaluate accept the call, else text."""
    ns: dict = {}
    exec(compile(source, '<l39_617>', 'exec'), ns)
    part = ns['part']
    from kenforma.export.step import FeatureEvaluator
    try:
        exec(compile(f'part.planar_surface({token}'
                     + (f', name={name!r}' if name else '') + ')',
                     '<call>', 'exec'), ns)
        FeatureEvaluator(part, posed=False).evaluate(use_cache=False)
    except Exception as exc:
        return str(exc) or type(exc).__name__
    return ''


def refusal_strings(source=OPEN_SOURCE):
    """Every refusal the form can show: its own plus the kernel's."""
    ns: dict = {}
    exec(compile(source, '<s>', 'exec'), ns)
    part = ns['part']
    out = [M.NEED_SKETCH, M.NEED_PROFILE]
    for option in M.sketch_options(None, source=source, part=part):
        spec, error, field = M.validate_planar_surface_input(
            sketch_token=option.token, sketch_lineno=option.lineno,
            sketch_name=option.name, part=part, source=source)
        if spec is None:
            out.append(error)
            continue
        text = M.preflight_planar_surface(part, spec, source=source)
        if text:
            out.append(text)
        elif error and field == '':
            out.append(error)
    return tuple(dict.fromkeys(out))


# ── discovery / hygiene ─────────────────────────────────────────────────

class TestDiscovery:
    def test_one_row(self):
        found = {cmd.spec.key: cmd for cmd in _discovered()}
        row = found[M.KEY_PLANAR_SURFACE]
        assert row.spec.title == M.TITLE_PLANAR_SURFACE
        assert row.spec.group == 'Features'
        assert row.spec.contexts == frozenset(('part',))
        assert row.origin.endswith('.cmd_76_planar_surface')

    def test_palette_top1_and_main_parity(self):
        rows = _discovered()
        specs = [row.spec for row in rows] + list(COMMAND_REGISTRY)
        main = [s for s in specs if s.key != M.KEY_PLANAR_SURFACE]
        for query in ('planar surface', 'fill surface', 'flat surface'):
            titles = [r.title for r in filter_commands(query, specs)]
            assert titles and titles[0] == M.TITLE_PLANAR_SURFACE, (
                query, titles[:3])
        for query in ('surface', 'cap', 'plane', 'planar', 'fill', 'flat',
                      'offset surface', 'revolve surface', 'knit',
                      'sketch', 'face', 'p', 'pl', 's', 'su'):
            before = [r.title for r in filter_commands(query, main)]
            after = [r.title for r in filter_commands(query, specs)]
            if before:
                assert after and after[0] == before[0], (
                    query, before[:3], after[:3])

    def test_disabled_reasons(self, window, qapp):
        found = {cmd.spec.key: cmd for cmd in _discovered()}
        row = found[M.KEY_PLANAR_SURFACE]
        window._editor.setText('')
        _settle(qapp)
        assert row.disabled_reason(window)
        assert row.spec.enabled(window) is False
        writes = _count_writes(window)
        assert open_planar_surface_dialog(window) is None
        assert writes == []
        _load(window, qapp)
        assert row.disabled_reason(window) == ''
        assert row.spec.enabled(window) is True
        asm = SimpleNamespace(_mate_result=SimpleNamespace(assembly=object()))
        assert M.planar_surface_disabled_reason(asm) == M.ASSEMBLY_REFUSAL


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
            assert callable(M.bind_planar_surface(SimpleNamespace()))
            assert DIALOG not in sys.modules
        finally:
            if saved is not None:
                sys.modules[DIALOG] = saved


# ── model / parity ──────────────────────────────────────────────────────

class TestModel:
    def test_emit_round_trip(self):
        ns: dict = {}
        exec(compile(SOURCE, '<s>', 'exec'), ns)
        part = ns['part']
        options = M.sketch_options(None, source=SOURCE, part=part)
        lid = next(o for o in options if o.token == 'lid')
        spec, error, _field = M.validate_planar_surface_input(
            sketch_token='lid', sketch_lineno=lid.lineno, name='Cap',
            sketch_name='Lid', part=part, source=SOURCE)
        assert error == '' and spec is not None
        assert M.format_planar_surface_call('part', spec) == (
            "part.planar_surface(lid, name='Cap')")
        edit = M.apply_planar_surface(SOURCE, spec, part=part)
        assert edit.text.endswith("\npart.planar_surface(lid, name='Cap')\n")
        unnamed = M.PlanarSurfaceSpec('lid', lid.lineno, '', 'Lid')
        assert M.format_planar_surface_call('part', unnamed) == (
            'part.planar_surface(lid)')

    def test_plain_copy_strips_prefix_and_api_name(self):
        assert M.plain_copy(ValueError(
            "'PlanarSurface1': planar_surface needs one outer boundary. "
            'The sketch fills 2 separate faces.')) == (
            'A planar surface needs one outer boundary. '
            'The sketch fills 2 separate faces.')
        assert M.plain_copy(TypeError(
            'Part.planar_surface needs a sketch.')) == (
            'A planar surface needs a sketch.')
        assert M.plain_copy(ValueError('other')) == 'other'

    @pytest.mark.occ
    def test_ok_iff_kernel_accepts(self):
        pytest.importorskip('OCC.Core.BRepBuilderAPI')
        ns: dict = {}
        exec(compile(OPEN_SOURCE, '<s>', 'exec'), ns)
        part = ns['part']
        seen = {}
        for option in M.sketch_options(None, source=OPEN_SOURCE, part=part):
            spec, error, _field = M.validate_planar_surface_input(
                sketch_token=option.token, sketch_lineno=option.lineno,
                sketch_name=option.name, part=part, source=OPEN_SOURCE)
            ours = error or M.preflight_planar_surface(
                part, spec, source=OPEN_SOURCE)
            kernel = _cold_kernel(OPEN_SOURCE, option.token)
            assert bool(ours) == bool(kernel), (option.token, ours, kernel)
            if ours:
                _plain(ours)
            seen[option.token] = ours
        assert seen['outer'] == '' and seen['lid'] == ''
        assert 'one outer boundary' in seen['pair']
        assert seen['rail']

    def test_duplicate_name_is_host_warning_not_refusal(self):
        ns: dict = {}
        exec(compile(CAP_SOURCE, '<s>', 'exec'), ns)
        part = ns['part']
        lid = next(o for o in M.sketch_options(None, source=CAP_SOURCE,
                                               part=part) if o.token == 'lid')
        spec, error, field = M.validate_planar_surface_input(
            sketch_token='lid', sketch_lineno=lid.lineno, name='Cap',
            sketch_name='Lid', part=part, source=CAP_SOURCE)
        assert spec is not None and field == '' and error
        assert error == M.duplicate_name_note(part, 'Cap')
        _assert_host_duplicate_copy(error, part)
        n_feat = len(list(part._features))
        assert 'position ' in error
        assert max(int(n) for n in re.findall(r'position (\d+)', error)) <= n_feat
        from kenforma.ui.picking import Refusal
        edit = M.apply_planar_surface(
            CAP_SOURCE, spec, part=part, geometry=False)
        assert not isinstance(edit, Refusal)
        assert "name='Cap'" in edit.text

    def test_name_part_matches_kernel(self):
        ns: dict = {}
        exec(compile(SOURCE, '<s>', 'exec'), ns)
        part = ns['part']
        lid = next(o for o in M.sketch_options(None, source=SOURCE, part=part)
                   if o.token == 'lid')
        spec, error, field = M.validate_planar_surface_input(
            sketch_token='lid', sketch_lineno=lid.lineno, name='part',
            sketch_name='Lid', part=part, source=SOURCE)
        assert spec is not None and field == '' and error == ''
        host = ns['part']
        node = host.planar_surface(ns['lid'], name='part')
        assert node.name == 'part'


# ── seed / live ─────────────────────────────────────────────────────────

class TestSeed:
    def test_seeds_non_first_sketch_from_real_selection(self, window, qapp):
        _load(window, qapp)
        window.selection.clear()
        window.selection.replace(None, 'Lid')
        _settle(qapp)
        dialog = _open(window, qapp)
        try:
            assert dialog._sketch.currentIndex() > 0
            assert dialog.chosen_sketch() == 'lid'
            assert dialog._ok.isEnabled(), dialog._note.text()
        finally:
            _teardown(dialog)

    def test_no_selection_keeps_first(self, window, qapp):
        _load(window, qapp)
        window.selection.clear()
        dialog = _open(window, qapp)
        try:
            assert dialog._sketch.currentIndex() == 0
            assert dialog.chosen_sketch() == 'outer'
            assert dialog._ok.isEnabled()
            assert dialog._name.placeholderText()
        finally:
            _teardown(dialog)


class TestLive:
    def test_live_refusals_plain_and_ok_off(self, window, qapp):
        _load(window, qapp, OPEN_SOURCE)
        dialog = _open(window, qapp)
        try:
            if _has_occ():
                for token in ('pair', 'rail'):
                    _pick(dialog, qapp, token)
                    assert not dialog._ok.isEnabled(), token
                    _plain(dialog._note.text())
                    assert dialog._note.text()
                _pick(dialog, qapp, 'pair')
                assert 'one outer boundary' in dialog._note.text()
            _pick(dialog, qapp, 'lid')
            assert dialog._ok.isEnabled(), dialog._note.text()
            dialog._name.setText('part')
            _settle(qapp, 4)
            assert dialog._ok.isEnabled(), dialog._note.text()
            dialog._name.setText('Cap')
            _settle(qapp, 4)
            assert dialog._ok.isEnabled()
        finally:
            _teardown(dialog)

    def test_taken_name_warns_from_host_part(self, window, qapp):
        part = _load(window, qapp, CAP_SOURCE)
        dialog = _open(window, qapp)
        try:
            _pick(dialog, qapp, 'lid')
            dialog._name.setText('Cap')
            _settle(qapp, 4)
            _assert_duplicate_warning(dialog, part, 'Cap')
            _plain(dialog._note.text())
            dialog._name.setText('Supply')
            _settle(qapp, 4)
            assert dialog._ok.isEnabled()
            if _has_occ():
                assert dialog._note.text() == _summary('Lid')
            else:
                assert dialog.warning_line().startswith(
                    "OpenCASCADE isn't installed")
                assert dialog._note.toolTip().endswith(_summary('Lid'))
            assert 'font-weight: 400' in dialog._note.styleSheet()
        finally:
            _teardown(dialog)


class TestCommit:
    def test_ok_one_write_one_undo_builds(self, window, qapp):
        _load(window, qapp)
        before = window._editor.text()
        writes = _count_writes(window)
        dialog = _open(window, qapp)
        try:
            _pick(dialog, qapp, 'lid')
            dialog._name.setText('Cap')
            _settle(qapp, 4)
            assert dialog._ok.isEnabled(), dialog._note.text()
            dialog._ok.click()
            _settle(qapp, 8)
            assert len(writes) == 1
            text = window._editor.text()
            assert re.search(r"^part\.planar_surface\(lid, name='Cap'\)$",
                             text, re.M), text
            assert 'Cap' in _surfaces(window)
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
            _pick(dialog, qapp, 'lid')
            dialog._name.setText('Cap')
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
            assert len(keys) >= 2, texts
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
        if not _dejavu():
            _relaunch(request.node.nodeid, dpi=_process_dpi(), dejavu=True)
            return
        _live_equals_fresh(window, qapp)


def _on_533(window, qapp, monkeypatch, *, live_grow=False):
    monkeypatch.setattr(
        QScreen, 'availableGeometry', lambda self: QRect(0, 0, 533, 533))
    _load(window, qapp, OPEN_SOURCE)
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
            # Grows upward: the bottom edge (and OK / Cancel) stay put.
            frame = dialog.frameGeometry()
            dialog.move(dialog.x(), dialog.y() + (
                available.y() + available.height() - 60) - (
                frame.y() + frame.height()))
            _settle(qapp, 4)
            bottom = dialog.frameGeometry().bottom()
            ok_y = dialog._ok.mapToGlobal(dialog._ok.rect().topLeft()).y()
            if _has_occ():
                _pick(dialog, qapp, 'pair')
                _settle(qapp, 8)
                assert 'one outer boundary' in dialog._note.text()
                assert not dialog._ok.isEnabled()
            else:
                held = dialog.frameGeometry()
                dialog._anchored_bottom = held.y() + held.height()
                try:
                    dialog.set_status(
                        "Couldn't build the surface: a planar surface needs "
                        "one outer boundary. The sketch fills 2 separate "
                        "faces.")
                    dialog._keep_bottom_edge()
                finally:
                    dialog._anchored_bottom = None
                _settle(qapp, 8)
            assert dialog.frameGeometry().bottom() == bottom
            assert dialog._ok.mapToGlobal(
                dialog._ok.rect().topLeft()).y() == ok_y
            _park_bottom(dialog, qapp)
            _assert_note_reaches_hfw(dialog)
            _assert_buttons_clear_of_body(dialog)
            _assert_frame_and_buttons_on_screen(dialog)
        else:
            long_note = ' '.join([refusal_strings()[-1]] * 12)
            summary = READY_NOTE.format(sketch='Lid')
            for text in refusal_strings() + (summary, long_note):
                dialog.set_status(text)
                _park_bottom_right(dialog, qapp)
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


def _park_every_note(window, qapp, monkeypatch, font_spec):
    monkeypatch.setattr(
        QScreen, 'availableGeometry', lambda self: QRect(0, 0, 533, 533))
    part = _load(window, qapp, PARK_SOURCE)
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
        _pick(dialog, qapp, 'lid')
        dialog._name.setText('Cap')
        after()
        _assert_duplicate_warning(dialog, part, 'Cap')
        dialog._name.setText('')
        _settle(qapp, 4)

        if _has_occ():
            _park_bottom_right(dialog, qapp)
            _pick(dialog, qapp, 'pair')
            after()
            assert 'one outer boundary' in dialog._note.text()
            assert not dialog._ok.isEnabled()

            _park_bottom_right(dialog, qapp)
            _pick(dialog, qapp, 'rail')
            after()
            assert dialog._note.text()
            assert not dialog._ok.isEnabled()
            _plain(dialog._note.text())

        _park_bottom_right(dialog, qapp)
        _pick(dialog, qapp, 'lid')
        after()
        assert dialog._note.toolTip().endswith(_summary('Lid'))
        assert dialog._ok.isEnabled()

        summary = READY_NOTE.format(sketch='Lid')
        long_note = ' '.join([refusal_strings()[-1]] * 12)
        for text in refusal_strings() + (summary, long_note):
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
