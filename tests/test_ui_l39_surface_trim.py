"""
tests/test_ui_l39_surface_trim.py
=================================
Ctrl+K Trim Surface\u2026 (l39_633) for the shipped ``Part.surface_trim``
on a real KenformaMainWindow (no GL).

Pins: one discovered row whose palette queries leave main's top-1
unchanged; Qt-free import and bind; Surface and Tool seed from the real
``window.selection`` (a non-first body as Surface, the next pick as
Tool); consumed bodies are not offered; every refusal is the kernel's
plain copy (no ``'<name>':`` prefix, no API name) with OK off, and OK is
on exactly when the API accepts the call; OK is one write, one undo
step, and replaces the target with the kept piece; Cancel / Esc write
nothing; unique mnemonics; 13 -> 26 -> 13 px live == fresh on box and
DejaVu fonts; DPI 144 / 533x533 note-reaches-hfw, buttons clear of the
body and live-grow cells. DPI 144 and DejaVu-only cells relaunch this
file's own node (``L39_633_CHILD``). No display marker.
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

import kenforma.ui.product_surface_trim as M  # noqa: E402
from kenforma.ui.product_surface_trim_dialog import (  # noqa: E402
    KEEP_HINT,
    READY_NOTE,
    open_surface_trim_dialog,
)

REPO = Path(__file__).resolve().parents[1]
DIALOG = 'kenforma.ui.product_surface_trim_dialog'
CMD_MODULE = 'kenforma.ui.product_commands.cmd_77_surface_trim'
CHILD = 'L39_633_CHILD'

SOURCE = """\
from kenforma.units import mm
from kenforma.part import Part

part = Part(name='sheet')


@part.sketch(part.XY_plane, name='Edge')
def edge(sk):
    sk.polyline([(0 * mm, 0 * mm), (20 * mm, 0 * mm)], closed=False,
                name='span')
    return sk


wall = part.surface_extrude(edge, depth=10 * mm, name='Wall')
cut_plane = part.offset_plane(part.YZ_plane, 5 * mm)


@part.sketch(cut_plane, name='Cut')
def cut(sk):
    h = 40 * mm
    sk.polyline([(-h, -h), (h, -h), (h, h), (-h, h)])
    return sk


cutter = part.planar_surface(cut, name='Cutter')
far_plane = part.offset_plane(part.YZ_plane, 50 * mm)


@part.sketch(far_plane, name='FarCut')
def far_cut(sk):
    h = 5 * mm
    sk.polyline([(-h, -h), (h, -h), (h, h), (-h, h)])
    return sk


far = part.planar_surface(far_cut, name='Far')
"""

TRIMMED_SOURCE = SOURCE + (
    "part.surface_trim('Wall', 'Cutter', keep=(12 * mm, 0 * mm, 5 * mm), "
    "name='Kept')\n")

DEJAVU_CONF = """\
<?xml version="1.0"?>
<!DOCTYPE fontconfig SYSTEM "urn:fontconfig:fonts.dtd">
<fontconfig>
  <dir>/usr/share/fonts/truetype/dejavu</dir>
  <cachedir>/tmp/fc-dejavu-only-l39-633</cachedir>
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
    for bad in ('Part.', 'surface_trim', "'Trim1':", "'SurfaceTrim1':",
                'Execution error:', 'Traceback'):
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
        conf = Path('/tmp/l39-633-dejavu.conf')
        conf.write_text(DEJAVU_CONF, encoding='utf-8')
        Path('/tmp/fc-dejavu-only-l39-633').mkdir(parents=True, exist_ok=True)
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
        first_r = _mapped_rect(dialog._target, dialog)
        assert body_r.intersects(first_r), (
            body_r.getRect(), first_r.getRect())
        return
    for field in (dialog._target, dialog._tool, *dialog._keep, dialog._name):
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
    assert 'surface_trim' not in text and 'snake' not in text


def _assert_duplicate_warning(dialog, host, name='Cap'):
    text = dialog._note.text()
    assert f"Another feature is already named {name!r}" in text, text
    assert 'OK will still add this surface' in text, text
    assert 'Trims ' in text or 'Adds a trim of' in text, text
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
    dialog = open_surface_trim_dialog(window)
    assert dialog is not None
    _settle(qapp, 6)
    return dialog



def _ns(source=SOURCE):
    ns: dict = {}
    exec(compile(source, '<l39_633>', 'exec'), ns)
    return ns


def _set(dialog, qapp, target='Wall', tool='Cutter', keep=None,
         name=None):
    dialog._target.setCurrentIndex(dialog._target.findData(target))
    dialog._tool.setCurrentIndex(dialog._tool.findData(tool))
    for edit, text in zip(dialog._keep, keep or ()):
        edit.setText(text)
    if name is not None:
        dialog._name.setText(name)
    _settle(qapp, 4)


def _kernel(source, target, tool, keep, name=''):
    """``''`` when ``Part.surface_trim`` accepts the call, else its text."""
    ns = _ns(source)
    from kenforma.units import mm
    try:
        ns['part'].surface_trim(target, tool, keep=tuple(v * mm for v in keep),
                                name=name or None)
    except Exception as exc:
        return str(exc) or type(exc).__name__
    return ''


KERNEL_CASES = (
    ('Wall', 'Cutter', (12, 0, 5)),
    ('Wall', 'Cutter', (2, 0, 5)),
    ('Wall', 'Cutter', (5, 0, 5)),
    ('Wall', 'Cutter', (30, 0, 5)),
    ('Wall', 'Far', (12, 0, 5)),
)


def refusal_strings(source=SOURCE):
    """Every refusal the form can show: its own plus the kernel's."""
    part = _ns(source)['part']
    out = [M.NEED_TARGET, M.NEED_TOOL,
           M.KEEP_INVALID.format(axis='Y', unit='mm'),
           KEEP_HINT.format(target='Wall', unit='mm')]
    out.append(M.picked_keep_off_copy(
        'Far.face', (50, 1, 2), 'Wall', 'mm'))
    for target, tool, keep in KERNEL_CASES:
        spec, _error, _field = M.validate_surface_trim_input(
            target=target, tool=tool, keep=[str(v) for v in keep],
            part=part)
        refusal, _checked = M.preflight_surface_trim_checked(part, spec)
        if refusal:
            out.append(refusal)
    return tuple(dict.fromkeys(out))


# ── discovery / hygiene ─────────────────────────────────────────────────

class TestDiscovery:
    def test_one_row(self):
        found = {cmd.spec.key: cmd for cmd in _discovered()}
        row = found[M.KEY_SURFACE_TRIM]
        assert row.spec.title == M.TITLE_SURFACE_TRIM
        assert row.spec.group == 'Features'
        assert row.spec.contexts == frozenset(('part',))
        assert row.origin.endswith('.cmd_77_surface_trim')

    def test_palette_top1_and_main_parity(self):
        rows = _discovered()
        specs = [row.spec for row in rows] + list(COMMAND_REGISTRY)
        main = [s for s in specs if s.key != M.KEY_SURFACE_TRIM]
        # Main had no trim command; 'trim' reached Replace Face only through its
        # 'trim to surface' alias, so the titled command now leads 'trim' / 'tr'.
        for query in ('trim surface', 'split surface', 'trim', 'tr'):
            titles = [r.title for r in filter_commands(query, specs)]
            assert titles and titles[0] == M.TITLE_SURFACE_TRIM, (
                query, titles[:3])
        for query in ('surface', 'cut', 'split', 'planar surface',
                      'surface trim', 'replace face',
                      'offset surface', 'knit', 'sketch', 'face', 't',
                      's', 'su'):
            before = [r.title for r in filter_commands(query, main)]
            after = [r.title for r in filter_commands(query, specs)]
            if before:
                assert after and after[0] == before[0], (
                    query, before[:3], after[:3])
        trim = [r.title for r in filter_commands('trim', specs)]
        assert 'Replace Face\u2026' in trim, trim

    def test_disabled_reasons(self, window, qapp):
        found = {cmd.spec.key: cmd for cmd in _discovered()}
        row = found[M.KEY_SURFACE_TRIM]
        assert M.surface_trim_disabled_reason(None) == M.NEED_RUN
        _load(window, qapp, SOURCE.split('cutter = ')[0])
        assert row.disabled_reason(window) == M.NEED_TWO
        assert row.spec.enabled(window) is False
        writes = _count_writes(window)
        assert open_surface_trim_dialog(window) is None
        assert writes == []
        _load(window, qapp)
        assert row.disabled_reason(window) == ''
        assert row.spec.enabled(window) is True
        asm = SimpleNamespace(_mate_result=SimpleNamespace(assembly=object()))
        assert M.surface_trim_disabled_reason(asm) == M.ASSEMBLY_REFUSAL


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
            assert callable(M.bind_surface_trim(SimpleNamespace()))
            assert DIALOG not in sys.modules
        finally:
            if saved is not None:
                sys.modules[DIALOG] = saved


# ── model / parity ──────────────────────────────────────────────────────

class TestModel:
    def test_bodies_in_order_and_consumed_left_out(self):
        assert M.surface_body_names(_ns()['part']) == ('Wall', 'Cutter', 'Far')
        assert M.surface_body_names(_ns(TRIMMED_SOURCE)['part']) == (
            'Cutter', 'Far', 'Kept')
        assert M.surface_body_names(None) == ()

    def test_extend_also_consumes_its_surface(self):
        # Part.surface_extend replaces its input like surface_trim does.
        def node(name, kind, **params):
            return SimpleNamespace(name=name, kind=kind, params=params)
        part = SimpleNamespace(_features=[
            node('Wall', 'surface_extrude', body_kind='surface'),
            node('Cutter', 'surface_planar', body_kind='surface'),
            node('Longer', 'surface_extend', surface='Wall',
                 body_kind='surface'),
        ])
        assert M.surface_body_names(part) == ('Cutter', 'Longer')

    def test_validate_fields(self):
        part = _ns()['part']
        v = M.validate_surface_trim_input
        assert v(target='', tool='Cutter', part=part)[1:] == (
            M.NEED_TARGET, M.FIELD_TARGET)
        assert v(target='Wall', tool='Wall', part=part)[1:] == (
            M.NEED_TOOL, M.FIELD_TOOL)
        assert v(target='Wall', tool='Cutter', keep=('1', 'y', '2'),
                 part=part)[1:] == (
            M.KEEP_INVALID.format(axis='Y', unit='mm'), M.FIELD_KEEP)
        for bad in ('nan', 'inf', ''):
            assert v(target='Wall', tool='Cutter', keep=('1', '0', bad),
                     part=part)[2] == M.FIELD_KEEP
        spec, error, field = v(target='Wall', tool='Cutter',
                               keep=(' 12 ', '0', '5'), part=part)
        assert (error, field) == ('', '')
        assert spec.keep == (12.0, 0.0, 5.0)

    def test_emit_round_trip(self):
        spec = M.SurfaceTrimSpec('Wall', 'Cutter', (12.0, 0.0, 5.0), 'mm',
                                 'Kept')
        assert M.format_surface_trim_call('part', spec, SOURCE) == (
            "part.surface_trim('Wall', 'Cutter', keep=(12.0 * mm, 0.0 * mm, "
            "5.0 * mm), name='Kept')")
        unnamed = M.SurfaceTrimSpec('Wall', 'Cutter', (12.0, 0.0, 5.0))
        assert M.format_surface_trim_call('part', unnamed, SOURCE).endswith(
            '5.0 * mm))')
        edit = M.apply_surface_trim(SOURCE, spec, check=False)
        assert edit.text.startswith(SOURCE)
        assert edit.text.endswith(
            "part.surface_trim('Wall', 'Cutter', keep=(12.0 * mm, 0.0 * mm, "
            "5.0 * mm), name='Kept')\n")
        ns = _ns(edit.text)
        assert 'Kept' in M.surface_body_names(ns['part'])
        refused = M.apply_surface_trim('x = 1\n', spec, check=False)
        assert isinstance(refused, M.Refusal) and str(refused).startswith(
            M.NO_PART)

    def test_plain_copy_strips_prefix_and_api_name(self):
        from kenforma.part import surfaces as S
        cases = {
            S.TRIM_KEEP_ON_CUT.format(name='Trim1', point='(5, 0, 5) mm'):
                'Keep point (5, 0, 5) mm lies on the cut.',
            S.TRIM_SAME.format(name='Trim1', surf='Wall'):
                "A trim cannot use",
            S.TRIM_NO_INTERSECT.format(name='Trim1', surf='Wall',
                                       tool='Far'):
                "Trimming 'Wall' with 'Far' does not intersect.",
            S.TRIM_NO_TOOL.format(name='Trim1', tool='Edge'):
                "Tool 'Edge' is not a surface body.",
        }
        for raw, start in cases.items():
            out = M.plain_copy(ValueError(raw))
            assert out.startswith(start), out
            _plain(out)
        assert M.plain_copy(ValueError('other')) == 'Other'

    @pytest.mark.occ
    def test_ok_iff_kernel_accepts(self):
        pytest.importorskip('OCC.Core.BRepBuilderAPI')
        part = _ns()['part']
        seen = {}
        for target, tool, keep in KERNEL_CASES:
            spec, _e, _f = M.validate_surface_trim_input(
                target=target, tool=tool, keep=[str(v) for v in keep],
                part=part)
            ours, checked = M.preflight_surface_trim_checked(part, spec)
            assert checked
            kernel = _kernel(SOURCE, target, tool, keep)
            assert bool(ours) == bool(kernel), (keep, ours, kernel)
            if ours:
                _plain(ours)
            seen[(tool, keep)] = ours
        assert seen[('Cutter', (12, 0, 5))] == ''
        assert seen[('Cutter', (2, 0, 5))] == ''
        assert 'lies on the cut' in seen[('Cutter', (5, 0, 5))]
        assert 'is not on' in seen[('Cutter', (30, 0, 5))]
        assert 'does not intersect' in seen[('Far', (12, 0, 5))]
        # The copy is untouched: the live part keeps its three bodies.
        assert M.surface_body_names(part) == ('Wall', 'Cutter', 'Far')

    def test_duplicate_name_is_host_warning_not_refusal(self):
        part = _ns()['part']
        spec, error, field = M.validate_surface_trim_input(
            target='Wall', tool='Cutter', keep=('12', '0', '5'), name='Far',
            part=part)
        assert spec is not None and field == '' and error
        assert error == M.duplicate_name_note(part, 'Far')
        _assert_host_duplicate_copy(error, part)
        edit = M.apply_surface_trim(SOURCE, spec, part=part, check=False)
        assert not isinstance(edit, M.Refusal)
        assert "name='Far'" in edit.text


# ── seed / live ─────────────────────────────────────────────────────────

class TestSeed:
    def test_seeds_non_first_pair_from_real_selection(self, window, qapp):
        _load(window, qapp)
        window.selection.clear()
        window.selection.replace(None, 'Far.face')
        window.selection.add(None, 'Wall.side_0')
        _settle(qapp)
        dialog = _open(window, qapp)
        try:
            assert dialog._target.currentIndex() == 2
            assert dialog.chosen_target() == 'Far'
            assert dialog.chosen_tool() == 'Wall'
        finally:
            _teardown(dialog)

    def test_one_pick_seeds_target_tool_next(self, window, qapp):
        _load(window, qapp)
        window.selection.clear()
        window.selection.replace(None, 'Cutter')
        _settle(qapp)
        assert M.seed_trim_indices(('Wall', 'Cutter', 'Far'), window) == (1, 0)
        window.selection.clear()
        assert M.seed_trim_indices(('Wall', 'Cutter', 'Far'), window) == (0, 1)

    def test_second_pick_is_tool_not_next_body(self, window, qapp):
        _load(window, qapp)
        window.selection.clear()
        window.selection.replace(None, 'Wall.side_0')
        window.selection.add(None, 'Far.face')
        _settle(qapp)
        assert M.seed_trim_indices(('Wall', 'Cutter', 'Far'), window) == (0, 2)

    def test_no_selection_first_pair_keep_blank(self, window, qapp):
        _load(window, qapp)
        window.selection.clear()
        dialog = _open(window, qapp)
        try:
            assert (dialog.chosen_target(), dialog.chosen_tool()) == (
                'Wall', 'Cutter')
            assert [e.text() for e in dialog._keep] == ['', '', '']
            assert not dialog._ok.isEnabled()
            assert dialog._note.text() == KEEP_HINT.format(
                target='Wall', unit='mm')
            assert dialog._name.placeholderText()
        finally:
            _teardown(dialog)


def _pick(window, face, point_m):
    """The viewport's last face click, as the GL pick leaves it."""
    window._viewport._last_pick_result = SimpleNamespace(
        instance_name=None, face=face, point=point_m, edge=None)


class TestKeepSeed:
    def test_keep_seeds_from_face_pick_hit_point(self, window, qapp):
        _load(window, qapp)
        window.selection.clear()
        window.selection.replace(None, 'Wall.side_0')
        _pick(window, 'Wall.side_0', (0.0119999997, 0.0, 0.005))
        _settle(qapp)
        dialog = _open(window, qapp)
        try:
            assert [e.text() for e in dialog._keep] == ['12', '0', '5']
            assert dialog.keep_from_pick()
            assert dialog._keep_source.text() == M.KEEP_FROM_PICK.format(
                face='Wall.side_0')
            assert dialog._ok.isEnabled(), dialog._note.text()
            if _has_occ():
                assert dialog._note.text() == READY_NOTE.format(
                    target='Wall', tool='Cutter', x='12', y='0', z='5',
                    unit='mm')
        finally:
            _teardown(dialog)
            _pick(window, None, None)

    def test_edge_pick_on_the_face_also_seeds(self, window, qapp):
        _load(window, qapp)
        window.selection.clear()
        window.selection.replace(None, 'Wall.side_0.edge_1')
        _pick(window, 'Wall.side_0', (0.012, 0.0, 0.005))
        _settle(qapp)
        try:
            assert M.keep_seed(window, 'mm') == (
                'Wall.side_0', (12.0, 0.0, 5.0))
        finally:
            _pick(window, None, None)

    def test_stale_pick_not_in_selection_is_not_reused(self, window, qapp):
        _load(window, qapp)
        window.selection.clear()
        window.selection.replace(None, 'Cutter.face')
        _pick(window, 'Wall.side_0', (0.012, 0.0, 0.005))
        _settle(qapp)
        dialog = _open(window, qapp)
        try:
            assert M.keep_seed(window, 'mm') is None
            assert [e.text() for e in dialog._keep] == ['', '', '']
            assert dialog._keep_source.text() == M.KEEP_TYPED
            assert not dialog._ok.isEnabled()
        finally:
            _teardown(dialog)
            _pick(window, None, None)

    def test_typing_makes_source_typed(self, window, qapp):
        _load(window, qapp)
        window.selection.clear()
        window.selection.replace(None, 'Wall.side_0')
        _pick(window, 'Wall.side_0', (0.012, 0.0, 0.005))
        _settle(qapp)
        dialog = _open(window, qapp)
        try:
            edit = dialog._keep[0]
            edit.setFocus()
            edit.end(False)
            QTest.keyClick(edit, Qt.Key.Key_Backspace)
            QTest.keyClick(edit, Qt.Key.Key_3)
            _settle(qapp, 4)
            assert edit.text() == '13'
            assert not dialog.keep_from_pick()
            assert dialog._keep_source.text() == M.KEEP_TYPED
            assert dialog._ok.isEnabled(), dialog._note.text()
        finally:
            _teardown(dialog)
            _pick(window, None, None)

    def test_pick_off_target_says_so_plainly(self, window, qapp):
        _load(window, qapp)
        window.selection.clear()
        window.selection.replace(None, 'Wall.side_0')
        window.selection.add(None, 'Cutter.face')
        window.selection.add(None, 'Far.face')
        _pick(window, 'Far.face', (0.05, 0.001, 0.002))
        _settle(qapp)
        dialog = _open(window, qapp)
        try:
            assert dialog.chosen_target() == 'Wall'
            assert dialog.keep_from_pick()
            if not _has_occ():
                assert dialog._ok.isEnabled()
                return
            assert dialog.chosen_tool() == 'Cutter'
            assert dialog._note.text() == M.picked_keep_off_copy(
                'Far.face', (50, 1, 2), 'Wall', 'mm')
            assert not dialog._ok.isEnabled()
            _plain(dialog._note.text())
            edit = dialog._keep[2]
            edit.setFocus()
            edit.end(False)
            QTest.keyClick(edit, Qt.Key.Key_1)
            _settle(qapp, 4)
            assert dialog._keep_source.text() == M.KEEP_TYPED
            assert 'is not on' in dialog._note.text()
            assert 'picked' not in dialog._note.text()
            assert not dialog._ok.isEnabled()
        finally:
            _teardown(dialog)
            _pick(window, None, None)


class TestLive:
    def test_live_refusals_plain_and_ok_off(self, window, qapp):
        _load(window, qapp)
        dialog = _open(window, qapp)
        try:
            _set(dialog, qapp, tool='Wall', keep=('12', '0', '5'))
            assert dialog._note.text() == M.NEED_TOOL
            assert not dialog._ok.isEnabled()
            _set(dialog, qapp, keep=('12', 'y', '5'))
            assert dialog._note.text() == M.KEEP_INVALID.format(
                axis='Y', unit='mm')
            assert not dialog._ok.isEnabled()
            if _has_occ():
                for keep, bit in ((('5', '0', '5'), 'lies on the cut'),
                                  (('30', '0', '5'), 'is not on')):
                    _set(dialog, qapp, keep=keep)
                    assert bit in dialog._note.text()
                    assert not dialog._ok.isEnabled()
                    _plain(dialog._note.text())
                _set(dialog, qapp, tool='Far', keep=('12', '0', '5'))
                assert 'does not intersect' in dialog._note.text()
                assert not dialog._ok.isEnabled()
            _set(dialog, qapp, keep=('12', '0', '5'))
            assert dialog._ok.isEnabled(), dialog._note.text()
            if _has_occ():
                assert dialog._note.text() == READY_NOTE.format(
                    target='Wall', tool='Cutter', x='12', y='0', z='5',
                    unit='mm')
            assert '_' not in dialog._note.text()
        finally:
            _teardown(dialog)

    def test_taken_name_warns_from_host_part(self, window, qapp):
        part = _load(window, qapp)
        dialog = _open(window, qapp)
        try:
            _set(dialog, qapp, keep=('12', '0', '5'), name='Far')
            _assert_duplicate_warning(dialog, part, 'Far')
            _plain(dialog._note.text())
            dialog._name.setText('Kept')
            _settle(qapp, 4)
            assert dialog._ok.isEnabled()
            assert 'Another feature' not in dialog._note.text()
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
            _set(dialog, qapp, keep=('12', '0', '5'), name='Kept')
            assert dialog._ok.isEnabled(), dialog._note.text()
            dialog._ok.click()
            _settle(qapp, 8)
            assert len(writes) == 1
            text = window._editor.text()
            assert re.search(
                r"^part\.surface_trim\('Wall', 'Cutter', keep=\(12\.0 \* mm, "
                r"0\.0 \* mm, 5\.0 \* mm\), name='Kept'\)$", text, re.M), text
            assert M.surface_body_names(window._last_part) == (
                'Cutter', 'Far', 'Kept')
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
            _set(dialog, qapp, keep=('12', '0', '5'), name='Kept')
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
            assert len(keys) >= 4, texts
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
    _load(window, qapp)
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
            _set(dialog, qapp, keep=('12', '0', '5'))
            frame = dialog.frameGeometry()
            # Leave room above for the refusal to grow into (40 px).
            margin = max(0, min(60, available.height() - frame.height() - 40))
            dialog.move(dialog.x(), dialog.y() + (
                available.y() + available.height() - margin) - (
                frame.y() + frame.height()))
            _settle(qapp, 4)
            bottom = dialog.frameGeometry().bottom()
            ok_y = dialog._ok.mapToGlobal(dialog._ok.rect().topLeft()).y()
            if _has_occ():
                _set(dialog, qapp, tool='Far')
                assert 'does not intersect' in dialog._note.text()
                assert not dialog._ok.isEnabled()
            else:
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
            _assert_buttons_clear_of_body(dialog)
            _assert_frame_and_buttons_on_screen(dialog)
        else:
            long_note = ' '.join([refusal_strings()[-1]] * 12)
            summary = READY_NOTE.format(target='Wall', tool='Cutter', x='12',
                                        y='0', z='5', unit='mm')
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
    part = _load(window, qapp)
    _chrome(qapp, font_spec)
    dialog = _open(window, qapp)
    try:
        _settle(qapp, 8)

        def after():
            _settle(qapp, 8)
            _assert_frame_and_buttons_on_screen(dialog)
            _assert_buttons_clear_of_body(dialog)

        _park_bottom_right(dialog, qapp)
        _set(dialog, qapp, keep=('12', '0', '5'), name='Far')
        after()
        _assert_duplicate_warning(dialog, part, 'Far')
        dialog._name.setText('')
        if _has_occ():
            for kwargs in (dict(keep=('5', '0', '5')),
                           dict(keep=('30', '0', '5')),
                           dict(tool='Far', keep=('12', '0', '5'))):
                _park_bottom_right(dialog, qapp)
                _set(dialog, qapp, **kwargs)
                after()
                assert not dialog._ok.isEnabled()
                _plain(dialog._note.text())
        _park_bottom_right(dialog, qapp)
        _set(dialog, qapp, keep=('12', '0', '5'))
        after()
        assert dialog._ok.isEnabled()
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
