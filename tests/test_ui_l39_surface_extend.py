"""
tests/test_ui_l39_surface_extend.py
===================================
Ctrl+K Extend Surface\u2026 (l39_634) for the shipped
``Part.surface_extend`` on a real KenformaMainWindow (no GL).

Pins: one discovered row whose palette queries leave main's top-1
unchanged; Qt-free import and bind; Surface seeds from the body of the
first picked edge in the real ``window.selection`` (a non-first body is
preselected); edges come only from the live selection and are shown
read-only; picks on another body, a second edge of a face, and edges
the kernel refuses (shared, past the edge count) are listed as ignored
with the reason, never dropped silently; the empty state names the body
and what to pick; consumed bodies are not offered; every refusal is the
kernel's plain copy (no ``'<name>':`` prefix, no API name) with OK off,
and OK is on exactly when the API accepts the call; OK is one write,
one undo step, and replaces the surface with the extended body; Cancel
/ Esc write nothing; unique mnemonics; 13 -> 26 -> 13 px live == fresh
on box and DejaVu fonts; DPI 144 / 533x533 note-reaches-hfw, buttons
clear of the body and live-grow cells. DPI 144 and DejaVu-only cells
relaunch this file's own node (``L39_634_CHILD``). No display marker.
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

import kenforma.ui.product_surface_extend as M  # noqa: E402
from kenforma.ui.product_surface_extend_dialog import (  # noqa: E402
    DISTANCE_HINT,
    NO_EDGES_SHOWN,
    READY_NOTE,
    open_surface_extend_dialog,
)

REPO = Path(__file__).resolve().parents[1]
DIALOG = 'kenforma.ui.product_surface_extend_dialog'
CMD_MODULE = 'kenforma.ui.product_commands.cmd_78_surface_extend'
CHILD = 'L39_634_CHILD'
# Main had no extend command; these queries now lead with it.
LEADS = ('extend surface', 'surface extend', 'grow surface',
         'lengthen surface', 'extend')

SOURCE = """\
from kenforma.units import mm
from kenforma.part import Part

part = Part(name='sheet')


@part.sketch(part.XY_plane, name='Edge')
def edge(sk):
    sk.polyline([(0 * mm, 0 * mm), (20 * mm, 0 * mm), (20 * mm, 10 * mm)],
                closed=False, name='span')
    return sk


wall = part.surface_extrude(edge, depth=10 * mm, name='Wall')
cap_plane = part.offset_plane(part.YZ_plane, 50 * mm)


@part.sketch(cap_plane, name='Cap')
def cap(sk):
    h = 5 * mm
    sk.polyline([(-h, -h), (h, -h), (h, h), (-h, h)])
    return sk


lid = part.planar_surface(cap, name='Lid')
"""

NO_SURFACE_SOURCE = SOURCE.split('wall = ')[0]

EXTENDED_SOURCE = SOURCE + (
    "part.surface_extend('Wall', ['Wall.side_0.edge_1'], 5 * mm, "
    "name='Ext')\n")

DEJAVU_CONF = """\
<?xml version="1.0"?>
<!DOCTYPE fontconfig SYSTEM "urn:fontconfig:fonts.dtd">
<fontconfig>
  <dir>/usr/share/fonts/truetype/dejavu</dir>
  <cachedir>/tmp/fc-dejavu-only-l39-634</cachedir>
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
    for bad in ('Part.', 'surface_extend', "'Ext':", "'SurfaceExtend1':",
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
        conf = Path('/tmp/l39-634-dejavu.conf')
        conf.write_text(DEJAVU_CONF, encoding='utf-8')
        Path('/tmp/fc-dejavu-only-l39-634').mkdir(parents=True, exist_ok=True)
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
        first_r = _mapped_rect(dialog._surface, dialog)
        assert body_r.intersects(first_r), (
            body_r.getRect(), first_r.getRect())
        return
    for field in (dialog._surface, dialog._edges, dialog._distance,
                  dialog._name):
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
    assert 'surface_extend' not in text and 'snake' not in text


def _assert_duplicate_warning(dialog, host, name='Cap'):
    text = dialog._note.text()
    assert f"Another feature is already named {name!r}" in text, text
    assert 'OK will still add this surface' in text, text
    assert 'Extends ' in text or 'Adds an extend of' in text, text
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
    settings_file = tmp_path / 'l39-surface-extend.ini'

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


def _open(window, qapp, edges=('Wall.side_0.edge_1',)):
    window.selection.clear()
    for i, edge in enumerate(edges):
        if i == 0:
            window.selection.replace(None, edge)
        else:
            window.selection.add(None, edge)
    _settle(qapp)
    dialog = open_surface_extend_dialog(window)
    assert dialog is not None
    _settle(qapp, 6)
    return dialog


def _ns(source=SOURCE):
    ns: dict = {}
    exec(compile(source, '<l39_634>', 'exec'), ns)
    return ns


def _set(dialog, qapp, surface=None, distance=None, name=None):
    if surface is not None:
        dialog._surface.setCurrentIndex(dialog._surface.findData(surface))
    if distance is not None:
        dialog._distance.setText(distance)
    if name is not None:
        dialog._name.setText(name)
    _settle(qapp, 4)


def _kernel(source, surface, edges, distance, name=''):
    """``''`` when ``Part.surface_extend`` accepts the call, else its text."""
    ns = _ns(source)
    from kenforma.units import mm
    try:
        ns['part'].surface_extend(surface, list(edges), distance * mm,
                                  name=name or None)
    except Exception as exc:
        return str(exc) or type(exc).__name__
    return ''


KERNEL_CASES = (
    ('Wall', ('Wall.side_0.edge_1',), 5),
    ('Wall', ('Wall.side_0.edge_2',), 5),
    ('Wall', ('Wall.side_0.edge_1', 'Wall.side_1.edge_1'), 5),
    ('Wall', ('Wall.side_0.edge_0',), 5),
    ('Wall', ('Wall.side_0.edge_4',), 5),
    ('Wall', ('Wall.side_0.edge_1', 'Wall.side_0.edge_2'), 5),
    ('Wall', ('Lid.face.edge_1',), 5),
    ('Lid', ('Lid.face.edge_1',), 3),
)

PICKS = ('Wall.side_0.edge_0', 'Wall.side_0.edge_1', 'Wall.side_0.edge_2',
         'Wall.side_0.edge_4', 'Lid.face.edge_1')


def refusal_strings(source=SOURCE):
    """Every refusal the form can show: its own plus the kernel's."""
    part = _ns(source)['part']
    names = M.surface_body_names(part)
    out = [M.NEED_SURFACE, M.NEED_EDGE.format(surface='Wall'),
           M.DISTANCE_INVALID.format(unit='mm'),
           M.DISTANCE_NONPOSITIVE.format(unit='mm'),
           DISTANCE_HINT.format(unit='mm')]
    _kept, ignored = M.classify_edges(part, 'Wall', PICKS, names)
    out += [M.IGNORED.format(reason=r) for r in ignored]
    for surface, edges, distance in KERNEL_CASES:
        spec, _error, _field = M.validate_surface_extend_input(
            surface=surface, edges=edges, distance=str(distance), part=part)
        refusal, _checked = M.preflight_surface_extend_checked(part, spec)
        if refusal:
            out.append(refusal)
    return tuple(dict.fromkeys(out))


# ── discovery / hygiene ─────────────────────────────────────────────────

class TestDiscovery:
    def test_one_row(self):
        found = {cmd.spec.key: cmd for cmd in _discovered()}
        row = found[M.KEY_SURFACE_EXTEND]
        assert row.spec.title == M.TITLE_SURFACE_EXTEND
        assert row.spec.group == 'Features'
        assert row.spec.contexts == frozenset(('part',))
        assert row.origin.endswith('.cmd_78_surface_extend')

    def test_palette_top1_and_main_parity(self):
        rows = _discovered()
        specs = [row.spec for row in rows] + list(COMMAND_REGISTRY)
        main = [s for s in specs if s.key != M.KEY_SURFACE_EXTEND]
        for query in LEADS:
            titles = [r.title for r in filter_commands(query, specs)]
            assert titles and titles[0] == M.TITLE_SURFACE_EXTEND, (
                query, titles[:3])
        for query in ('surface', 'planar surface', 'surface trim',
                      'trim surface', 'replace face', 'offset surface',
                      'knit', 'sketch', 'face', 'e', 'ex', 'ext', 's',
                      'su', 'extrude', 'grow', 'lengthen', 'edge',
                      'row'):
            before = [r.title for r in filter_commands(query, main)]
            after = [r.title for r in filter_commands(query, specs)]
            if before:
                assert after and after[0] == before[0], (
                    query, before[:3], after[:3])

    def test_disabled_reasons(self, window, qapp):
        found = {cmd.spec.key: cmd for cmd in _discovered()}
        row = found[M.KEY_SURFACE_EXTEND]
        assert M.surface_extend_disabled_reason(None) == M.NEED_RUN
        _load(window, qapp, NO_SURFACE_SOURCE)
        assert row.disabled_reason(window) == M.NEED_ONE
        assert row.spec.enabled(window) is False
        writes = _count_writes(window)
        assert open_surface_extend_dialog(window) is None
        assert writes == []
        _load(window, qapp)
        assert row.disabled_reason(window) == ''
        assert row.spec.enabled(window) is True
        asm = SimpleNamespace(_mate_result=SimpleNamespace(assembly=object()))
        assert M.surface_extend_disabled_reason(asm) == M.ASSEMBLY_REFUSAL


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
            assert callable(M.bind_surface_extend(SimpleNamespace()))
            assert DIALOG not in sys.modules
        finally:
            if saved is not None:
                sys.modules[DIALOG] = saved


# ── model / parity ──────────────────────────────────────────────────────

class TestModel:
    def test_bodies_in_order_and_consumed_left_out(self):
        assert M.surface_body_names(_ns()['part']) == ('Wall', 'Lid')
        assert M.surface_body_names(_ns(EXTENDED_SOURCE)['part']) == (
            'Lid', 'Ext')
        assert M.surface_body_names(None) == ()

    def test_trim_also_consumes_its_surface(self):
        def node(name, kind, **params):
            return SimpleNamespace(name=name, kind=kind, params=params)
        part = SimpleNamespace(_features=[
            node('Wall', 'surface_extrude', body_kind='surface'),
            node('Lid', 'surface_planar', body_kind='surface'),
            node('Kept', 'surface_trim', surface='Wall',
                 body_kind='surface'),
        ])
        assert M.surface_body_names(part) == ('Lid', 'Kept')

    def test_validate_fields(self):
        part = _ns()['part']
        v = M.validate_surface_extend_input
        assert v(surface='', edges=('Wall.side_0.edge_1',), distance='5',
                 part=part)[1:] == (M.NEED_SURFACE, M.FIELD_SURFACE)
        assert v(surface='Wall', edges=(), distance='5', part=part)[1:] == (
            M.NEED_EDGE.format(surface='Wall'), M.FIELD_EDGES)
        for bad in ('x', '', 'nan', 'inf', '-inf'):
            assert v(surface='Wall', edges=('Wall.side_0.edge_1',),
                     distance=bad, part=part)[1:] == (
                M.DISTANCE_INVALID.format(unit='mm'), M.FIELD_DISTANCE), bad
        for bad in ('0', '-1', '-0'):
            assert v(surface='Wall', edges=('Wall.side_0.edge_1',),
                     distance=bad, part=part)[1:] == (
                M.DISTANCE_NONPOSITIVE.format(unit='mm'),
                M.FIELD_DISTANCE), bad
        spec, error, field = v(surface='Wall', edges=('Wall.side_0.edge_1',),
                               distance=' 5 ', part=part)
        assert (error, field) == ('', '')
        assert spec.edges == ('Wall.side_0.edge_1',) and spec.distance == 5.0

    def test_empty_state_names_the_body(self):
        assert M.NEED_EDGE.format(surface='Wall') == (
            'Pick one free straight edge on Wall in the viewport, then '
            'reopen Extend Surface.')

    def test_emit_round_trip(self):
        spec = M.SurfaceExtendSpec('Wall', ('Wall.side_0.edge_1',), 5.0,
                                   'mm', 'Ext')
        assert M.format_surface_extend_call('part', spec, SOURCE) == (
            "part.surface_extend('Wall', ['Wall.side_0.edge_1'], 5.0 * mm, "
            "name='Ext')")
        unnamed = M.SurfaceExtendSpec('Wall', ('Wall.side_0.edge_1',), 5.0)
        assert M.format_surface_extend_call(
            'part', unnamed, SOURCE).endswith('5.0 * mm)')
        edit = M.apply_surface_extend(SOURCE, spec, check=False)
        assert not isinstance(edit, M.Refusal)
        assert edit.text.endswith(
            "part.surface_extend('Wall', ['Wall.side_0.edge_1'], 5.0 * mm, "
            "name='Ext')\n")
        ns = _ns(edit.text)
        assert M.surface_body_names(ns['part']) == ('Lid', 'Ext')
        refused = M.apply_surface_extend('x = 1\n', spec, check=False)
        assert isinstance(refused, M.Refusal)

    def test_plain_copy_strips_prefix_and_api_name(self):
        assert M.plain_copy(ValueError("'Wall': bad edge")) == 'Bad edge'
        for raw in refusal_strings():
            _plain(raw)

    @pytest.mark.skipif(not _has_occ(), reason='needs OpenCASCADE')
    def test_ok_iff_kernel_accepts(self):
        part = _ns()['part']
        seen = {}
        for surface, edges, distance in KERNEL_CASES:
            spec, _e, _f = M.validate_surface_extend_input(
                surface=surface, edges=edges, distance=str(distance),
                part=part)
            ours, checked = M.preflight_surface_extend_checked(part, spec)
            assert checked
            kernel = _kernel(SOURCE, surface, edges, distance)
            assert bool(ours) == bool(kernel), (edges, ours, kernel)
            if ours:
                _plain(ours)
            seen[(surface, edges)] = ours
        assert seen[('Wall', ('Wall.side_0.edge_1',))] == ''
        assert seen[('Lid', ('Lid.face.edge_1',))] == ''
        assert 'is shared with another face' in seen[
            ('Wall', ('Wall.side_0.edge_0',))]
        # The copy is untouched: the live part keeps its two bodies.
        assert M.surface_body_names(part) == ('Wall', 'Lid')

    def test_classify_lists_every_ignored_pick(self):
        part = _ns()['part']
        names = M.surface_body_names(part)
        kept, ignored = M.classify_edges(part, 'Wall', PICKS, names)
        other = M.IGNORED_OTHER_BODY.format(
            edge='Lid.face.edge_1', body='Lid', surface='Wall')
        assert other in ignored
        if _has_occ():
            assert kept == ('Wall.side_0.edge_1',)
            assert len(ignored) == 4, ignored
            assert any('Wall.side_0.edge_0' in r and 'shared' in r
                       for r in ignored), ignored
            assert any('Wall.side_0.edge_4' in r and 'past' in r
                       for r in ignored), ignored
            assert M.IGNORED_SAME_FACE.format(
                edge='Wall.side_0.edge_2', face='Wall.side_0') in ignored
        else:
            # Without OpenCASCADE only the body and one-per-face rules run.
            assert kept == ('Wall.side_0.edge_0',)
        for reason in ignored:
            _plain(reason)
        assert M.classify_edges(part, '', PICKS, names) == ((), ())
        assert M.classify_edges(part, 'Lid', PICKS, names)[0] == (
            'Lid.face.edge_1',)

    def test_duplicate_name_is_host_warning_not_refusal(self):
        part = _ns()['part']
        spec, error, field = M.validate_surface_extend_input(
            surface='Wall', edges=('Wall.side_0.edge_1',), distance='5',
            name='Lid', part=part)
        assert spec is not None and field == ''
        assert error == M.duplicate_name_note(part, 'Lid')
        assert 'Lid' in error


# ── seed / live ─────────────────────────────────────────────────────────

class TestSeed:
    def test_seeds_non_first_body_from_real_edge_pick(self, window, qapp):
        _load(window, qapp)
        dialog = _open(window, qapp, edges=('Lid.face.edge_1',))
        try:
            assert dialog._surface.currentIndex() == 1
            assert dialog.chosen_surface() == 'Lid'
            assert dialog.chosen_edges() == ('Lid.face.edge_1',)
            assert dialog._edges.text() == 'Lid.face.edge_1'
        finally:
            _teardown(dialog)

    def test_edge_pick_wins_over_face_pick(self, window, qapp):
        _load(window, qapp)
        window.selection.clear()
        window.selection.replace(None, 'Wall.side_0')
        window.selection.add(None, 'Lid.face.edge_1')
        _settle(qapp)
        assert M.seed_extend_index(('Wall', 'Lid'), window) == 1
        window.selection.clear()
        window.selection.replace(None, 'Lid.face')
        _settle(qapp)
        assert M.seed_extend_index(('Wall', 'Lid'), window) == 1
        window.selection.clear()
        assert M.seed_extend_index(('Wall', 'Lid'), window) == 0
        assert M.seed_extend_index((), window) == -1

    def test_no_edges_empty_state(self, window, qapp):
        _load(window, qapp)
        dialog = _open(window, qapp, edges=())
        try:
            assert dialog.chosen_surface() == 'Wall'
            assert dialog._edges.text() == NO_EDGES_SHOWN
            assert dialog._note.text() == M.NEED_EDGE.format(surface='Wall')
            assert not dialog._ok.isEnabled()
            _set(dialog, qapp, distance='5')
            assert dialog._note.text() == M.NEED_EDGE.format(surface='Wall')
            assert not dialog._ok.isEnabled()
            assert dialog._name.placeholderText()
        finally:
            _teardown(dialog)

    def test_surface_change_reshows_edges_and_ignored(self, window, qapp):
        _load(window, qapp)
        dialog = _open(window, qapp,
                       edges=('Wall.side_0.edge_1', 'Lid.face.edge_1'))
        try:
            assert dialog.chosen_surface() == 'Wall'
            assert dialog._edges.text() == '\n'.join((
                'Wall.side_0.edge_1',
                M.IGNORED.format(reason=M.IGNORED_OTHER_BODY.format(
                    edge='Lid.face.edge_1', body='Lid', surface='Wall'))))
            _set(dialog, qapp, surface='Lid', distance='3')
            assert dialog.chosen_edges() == ('Lid.face.edge_1',)
            assert dialog._edges.text().splitlines()[0] == 'Lid.face.edge_1'
            assert "'Wall.side_0.edge_1' is on Wall, not Lid." in (
                dialog._edges.text())
            assert dialog._ok.isEnabled(), dialog._note.text()
        finally:
            _teardown(dialog)


class TestLive:
    def test_live_refusals_plain_and_ok_off(self, window, qapp):
        _load(window, qapp)
        dialog = _open(window, qapp)
        try:
            assert dialog._note.text() == DISTANCE_HINT.format(unit='mm')
            assert not dialog._ok.isEnabled()
            for text, want in (
                    ('x', M.DISTANCE_INVALID.format(unit='mm')),
                    ('0', M.DISTANCE_NONPOSITIVE.format(unit='mm')),
                    ('-2', M.DISTANCE_NONPOSITIVE.format(unit='mm'))):
                _set(dialog, qapp, distance=text)
                assert dialog._note.text() == want
                assert not dialog._ok.isEnabled()
            _set(dialog, qapp, distance='5')
            assert dialog._ok.isEnabled(), dialog._note.text()
            if _has_occ():
                assert dialog._note.text() == READY_NOTE.format(
                    count='1 edge', surface='Wall', distance='5', unit='mm')
            assert '_' not in dialog._note.text()
        finally:
            _teardown(dialog)

    def test_whole_call_refusal_shows_and_turns_ok_off(
            self, window, qapp, monkeypatch):
        import kenforma.ui.product_surface_extend_dialog as DM
        _load(window, qapp)
        dialog = _open(window, qapp)
        try:
            _set(dialog, qapp, distance='5')
            assert dialog._ok.isEnabled(), dialog._note.text()
            refused = 'The extended surface would cross itself.'
            monkeypatch.setattr(DM, 'preflight_surface_extend_checked',
                                lambda part, spec: (refused, True))
            _set(dialog, qapp, distance='6')
            assert dialog._note.text() == refused
            assert not dialog._ok.isEnabled()
        finally:
            _teardown(dialog)

    def test_ignored_picks_listed_not_silent(self, window, qapp):
        _load(window, qapp)
        dialog = _open(window, qapp, edges=PICKS)
        try:
            _set(dialog, qapp, distance='5')
            lines = dialog._edges.text().splitlines()
            ignored = [ln for ln in lines if ln.startswith('Ignored: ')]
            assert "Ignored: 'Lid.face.edge_1' is on Lid, not Wall." in lines
            if _has_occ():
                assert lines[0] == 'Wall.side_0.edge_1'
                assert len(ignored) == 4, lines
                assert dialog._ok.isEnabled(), dialog._note.text()
                assert dialog._note.text().startswith('Extends 1 edge of')
            for line in lines:
                _plain(line)
        finally:
            _teardown(dialog)

    def test_two_edges_plural(self, window, qapp):
        _load(window, qapp)
        edges = ('Wall.side_0.edge_1', 'Wall.side_1.edge_1')
        dialog = _open(window, qapp, edges=edges)
        try:
            _set(dialog, qapp, distance='2')
            ok = _kernel(SOURCE, 'Wall', dialog.chosen_edges(), 2) == ''
            if _has_occ():
                assert dialog._ok.isEnabled() is ok, dialog._note.text()
                if ok:
                    assert dialog._note.text() == READY_NOTE.format(
                        count='2 edges', surface='Wall', distance='2',
                        unit='mm')
        finally:
            _teardown(dialog)

    def test_taken_name_warns_from_host_part(self, window, qapp):
        part = _load(window, qapp)
        dialog = _open(window, qapp)
        try:
            _set(dialog, qapp, distance='5', name='Lid')
            _assert_duplicate_warning(dialog, part, 'Lid')
            _plain(dialog._note.text())
            dialog._name.setText('Ext')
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
            _set(dialog, qapp, distance='5', name='Ext')
            assert dialog._ok.isEnabled(), dialog._note.text()
            dialog._ok.click()
            _settle(qapp, 8)
            assert len(writes) == 1
            text = window._editor.text()
            assert re.search(
                r"^part\.surface_extend\('Wall', \['Wall\.side_0\.edge_1'\], "
                r"5\.0 \* mm, name='Ext'\)$", text, re.M), text
            assert M.surface_body_names(window._last_part) == ('Lid', 'Ext')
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
            _set(dialog, qapp, distance='5', name='Ext')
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
            assert len(keys) >= 3, texts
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
            _set(dialog, qapp, distance='5')
            frame = dialog.frameGeometry()
            # Leave room above for the refusal to grow into (40 px).
            margin = max(0, min(60, available.height() - frame.height() - 40))
            dialog.move(dialog.x(), dialog.y() + (
                available.y() + available.height() - margin) - (
                frame.y() + frame.height()))
            _settle(qapp, 4)
            bottom = dialog.frameGeometry().bottom()
            ok_y = dialog._ok.mapToGlobal(dialog._ok.rect().topLeft()).y()
            # A typed distance that refuses keeps the bottom edge, then a
            # kernel refusal grows the note upward.
            _set(dialog, qapp, distance='0')
            assert not dialog._ok.isEnabled()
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
            summary = READY_NOTE.format(count='2 edges', surface='Wall',
                                        distance='5', unit='mm')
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
        _set(dialog, qapp, distance='5', name='Lid')
        after()
        _assert_duplicate_warning(dialog, part, 'Lid')
        dialog._name.setText('')
        for distance in ('0', 'x', ''):
            _park_bottom_right(dialog, qapp)
            _set(dialog, qapp, distance=distance)
            after()
            assert not dialog._ok.isEnabled()
            _plain(dialog._note.text())
        _park_bottom_right(dialog, qapp)
        _set(dialog, qapp, distance='5')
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

