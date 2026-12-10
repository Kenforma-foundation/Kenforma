"""
tests/test_ui_l39_path_mate.py
==============================
Ctrl+K Path Mate… — pick-first form over the existing
``Assembly.mate_path`` API (no API change).

Pins (Lead ruling 2026-11-21): a vertex pick fills the point fields,
a straight-edge pick fills the two path points, the typed values
round-trip through the written call, and a curved-edge pick refuses
with the fields unchanged. Plus discovery, emit, seed from the real
``window.selection``, live refusals, Cancel / Esc, mnemonics and the
13 -> 26 -> 13 px / DPI 144 / 533x533 typography cells.

The B-rep edge read (``edge_segments``) is OCC; this file runs without
OCC by monkeypatching that one seam with the 40 mm box's exact
edges. ``tests/test_ui_l39_path_mate_occ.py`` pins the real seam.

Fails on a pin that lacks the command by assertion (import of the new
modules is guarded so collection does not ERROR). Real
KenformaMainWindow at 1400x900 under the application QSS. DPI 144 and
DejaVu-only cells relaunch this file's own node in a subprocess.
No display marker.
"""

from __future__ import annotations

import ast
import math
import os
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

from kenforma.runner import KenformaRunner  # noqa: E402
from kenforma.ui.picking import FacePick, Refusal  # noqa: E402
from kenforma.ui.primary_chrome import COMMAND_REGISTRY, filter_commands  # noqa: E402
from kenforma.ui.product_command_loader import (  # noqa: E402
    _clear_product_command_cache,
    discover_product_commands,
)
from kenforma.ui.sketch_emit import SourceEdit  # noqa: E402

from ._qt import require_editor_qt  # noqa: E402

require_editor_qt()

from PyQt6.QtCore import QEvent, QRect, Qt  # noqa: E402
from PyQt6.QtGui import QFont, QKeySequence, QPalette, QScreen  # noqa: E402
from PyQt6.QtTest import QTest  # noqa: E402
from PyQt6.QtWidgets import QApplication, QDialogButtonBox, QLabel  # noqa: E402

from kenforma.ui.mainwindow import KenformaMainWindow  # noqa: E402
from ._ui_window import closing, without_gl  # noqa: E402


try:
    import kenforma.ui.product_path_mate as adapter  # noqa: E402
    from kenforma.ui.product_path_mate import (  # noqa: E402
        ASSEMBLY_ONLY,
        CURVED_EDGE,
        EdgeSegment,
        FIELD_NOT_NUMBER,
        KEY,
        KEYWORDS,
        NEED_TWO_PARTS,
        NOT_A_VERTEX_OR_EDGE,
        PICKED_PATH,
        PICKED_POINT,
        SAME_PART,
        TITLE,
        ZERO_PATH,
        apply_path_mate_to_window,
        bind_path_mate,
        format_mm,
        format_path_mate_call,
        next_path_name,
        not_settled_message,
        not_written_message,
        parse_mm,
        path_did_not_settle,
        path_mate_command_enabled,
        path_mate_disabled_reason,
        plan_path_mate,
        preflight_path_mate,
        resolve_local_pick,
        seed_path_mate_from_selection,
        unchanged_message,
        validate_path_mate,
    )
    from kenforma.ui.product_path_mate_dialog import (  # noqa: E402
        PICK_PROMPT,
        PathMateDialog,
        open_path_mate,
    )
    _API = True
except ImportError:
    _API = False
    adapter = None
    ASSEMBLY_ONLY = 'Path Mate works on an assembly.'
    CURVED_EDGE = 'That edge on {inst} is curved.'
    EdgeSegment = None
    FIELD_NOT_NUMBER = '{field} must be a number in mm, not {text}.'
    KEY = 'path_mate'
    KEYWORDS = ()
    NEED_TWO_PARTS = 'Path Mate needs two components'
    NOT_A_VERTEX_OR_EDGE = 'That click on {inst} is not on a vertex or an edge.'
    PICKED_PATH = 'Path set from the straight edge picked on {inst}.'
    PICKED_POINT = 'Point set from the vertex picked on {inst}.'
    SAME_PART = 'The point and the path must be on different components.'
    TITLE = 'Path Mate…'
    ZERO_PATH = 'The path start and end are the same point.'
    apply_path_mate_to_window = None
    bind_path_mate = None
    format_mm = None
    format_path_mate_call = None
    next_path_name = None
    not_settled_message = None
    not_written_message = None
    parse_mm = None
    path_did_not_settle = None
    path_mate_command_enabled = None
    path_mate_disabled_reason = None
    plan_path_mate = None
    preflight_path_mate = None
    resolve_local_pick = None
    seed_path_mate_from_selection = None
    unchanged_message = None
    validate_path_mate = None
    PICK_PROMPT = ''
    PathMateDialog = None
    open_path_mate = None


REPO = Path(__file__).resolve().parents[1]
DIALOG = 'kenforma.ui.product_path_mate_dialog'
CMD_MODULE = 'kenforma.ui.product_commands.cmd_70_path_mate'
PATH_CALL = (
    "asm.mate_path(box_b.vertex('path_point', point=(0.0, 0.0, 0.0)), "
    "box_a.path('path_rail', points=((0.0, 0.0, 0.04), (0.04, 0.0, 0.04))), "
    "name='path')"
)
#: Kernel refusals copied verbatim from kenforma/assembly/__init__.py.
KERNEL_DEGENERATE = (
    'Assembly.mate_path: the path segment is degenerate (zero length).'
)
KERNEL_DIFFERENT = (
    'Assembly.mate_path: the point and the path must be on '
    'different instances.'
)
#: box_b is inserted at (15, 0, 80) mm, box_c at (-30, 0, 160) mm.
OFFSETS_MM = {
    'box_a': (0.0, 0.0, 0.0),
    'box_b': (15.0, 0.0, 80.0),
    'box_c': (-30.0, 0.0, 160.0),
}

PART_BLOCK = """\
# Classification: UNCONTROLLED
from kenforma.color import ColorRegistry
from kenforma.part import Material, Part
from kenforma.units import UnitSystem, mm

part = Part(
    name='box',
    units=UnitSystem('mm', 'degree'),
    material=Material.aluminum(),
    registry=ColorRegistry(),
)
side = 40.0 * mm
zero = 0.0 * mm

@part.sketch(part.XY_plane)
def outline(sk):
    sk.polyline(
        [(zero, zero), (side, zero), (side, side), (zero, side)],
        name='box_outline',
    )
    return sk

part.extrude(outline, depth=side, name='Box')
"""


def _box_segments():
    """The 40 mm box's 12 edges, exact, unposed mm (the OCC seam stub)."""
    corners = [(x, y, z) for x in (0.0, 40.0) for y in (0.0, 40.0)
               for z in (0.0, 40.0)]
    segments = []
    for i, a in enumerate(corners):
        for b in corners[i + 1:]:
            if sum(1 for u, v in zip(a, b) if u != v) == 1:
                segments.append(EdgeSegment(
                    f'Box.e{len(segments)}', a, b, True))
    segments.append(EdgeSegment(
        'Box.top.edge_0', (0.0, 0.0, 40.0), (40.0, 0.0, 40.0), True))
    segments.append(EdgeSegment(
        'Round.edge_0', (40.0, 20.0, 0.0), (40.0, 20.0, 0.0), False))
    return tuple(segments)


def _require_api():
    assert _API, 'Path Mate command modules are missing on this pin'


def _assembly_body(*, host='asm', parts=2):
    lines = [
        f"{host} = Assembly(",
        "    name='two_box',",
        "    units=UnitSystem('mm', 'degree'),",
        ")",
        f"box_a = {host}.insert('box.kenforma', name='box_a')",
        "box_a.fixed()",
    ]
    if parts >= 2:
        lines.append(f"box_b = {host}.insert('box.kenforma', name='box_b')")
        lines.append('box_b.translate(15.0 * mm, 0.0 * mm, 80.0 * mm)')
    if parts >= 3:
        lines.append(f"box_c = {host}.insert('box.kenforma', name='box_c')")
        lines.append('box_c.translate(-30.0 * mm, 0.0 * mm, 160.0 * mm)')
    body = '\n'.join(lines) + '\n'
    header = (
        "# Classification: UNCONTROLLED\n"
        "from kenforma.assembly import Assembly\n"
        "from kenforma.units import UnitSystem, mm\n"
        "\n"
    )
    return header + body


def _write_stack(tmp_path, **kwargs) -> tuple[Path, str]:
    folder = tmp_path / 'asm'
    folder.mkdir(parents=True, exist_ok=True)
    (folder / 'box.kenforma').write_text(PART_BLOCK, encoding='utf-8')
    source = _assembly_body(**kwargs)
    dest = folder / 'two_box.kenforma'
    dest.write_text(source, encoding='utf-8')
    return dest, source


def _run(source: str, file_path: str = '<unsaved>'):
    result = KenformaRunner().run_source(source, file_path)
    assert result.success and result.assembly is not None, list(result.errors or [])
    return result.assembly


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
    from kenforma.ui import pick_session
    pick_session._current = None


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


def _load_assembly(window, qapp, dest):
    window._load_file(dest)
    _settle(qapp, 8)
    if getattr(getattr(window, '_mate_result', None), 'assembly', None) is None:
        window._run_now_after_edit()
        _settle(qapp, 8)
    return dest


def _open_dialog(window, qapp):
    _require_api()
    dialog = open_path_mate(window)
    assert dialog is not None, 'Path Mate did not open'
    _settle(qapp)
    return dialog


def _discovered():
    _clear_product_command_cache()
    return discover_product_commands(force=True)


def _count_writes(window):
    writes = []
    real = window._replace_feature_source

    def wrapped(*a, **k):
        writes.append(a)
        return real(*a, **k)

    window._replace_feature_source = wrapped
    return writes


def _last_stmt(text: str) -> str:
    lines = [line for line in text.splitlines() if line.strip()]
    return lines[-1] if lines else ''


def _selection(point=('0', '0', '0'), start=('0', '0', '40'),
               end=('40', '0', '40'), inst_point='box_b', inst_path='box_a'):
    return (inst_point,) + tuple(point) + (inst_path,) + tuple(start) \
        + tuple(end)


THREE_PICK = (('box_c', '+Y'), ('box_b', '-Y'), ('box_c', '-Z'))
PAIR_PICK = (('box_b', '+Y'), ('box_a', '-Z'))
SINGLE_PICK = (('box_b', '+Y'),)


DEJAVU_CONF = """\
<?xml version="1.0"?>
<!DOCTYPE fontconfig SYSTEM "urn:fontconfig:fonts.dtd">
<fontconfig>
  <dir>/usr/share/fonts/truetype/dejavu</dir>
  <cachedir>/tmp/fc-dejavu-only-l39-217</cachedir>
</fontconfig>
"""


def _preselect(window, faces):
    sel = getattr(window, 'selection', None)
    if sel is not None and hasattr(sel, 'replace_all'):
        sel.replace_all(faces)
    elif sel is not None and hasattr(sel, 'clear') and hasattr(sel, 'add'):
        sel.clear()
        for inst, face in faces:
            sel.add(inst, face)
    if faces:
        window._selected_instance_name = faces[-1][0]
        window._selected_face_identifier = faces[-1][1]
    else:
        window._selected_instance_name = ''
        window._selected_face_identifier = ''


def _combo_index(combo, value) -> int:
    index = combo.findData(value)
    assert index >= 0, (value, [combo.itemData(i) for i in range(combo.count())])
    return index


def _assert_plain_copy(text: str) -> None:
    body = '' if text is None else str(text)
    assert 'asm.mate_path' not in body
    assert 'mate_path(' not in body
    assert 'Assembly.mate_path' not in body
    assert 'VertexRef' not in body and 'PathRef' not in body
    assert 'instance' not in body
    assert '..' not in body
    assert 'reopen' not in body.lower()


def _roles(dialog):
    return (dialog._point_part.currentData(), dialog._path_part.currentData())


def _texts(edits):
    return tuple(edit.text() for edit in edits)


def _world_m(inst, local_mm):
    off = OFFSETS_MM[inst]
    return tuple((float(v) + o) / 1000.0 for v, o in zip(local_mm, off))


def _stub_edges(monkeypatch):
    monkeypatch.setattr(
        adapter, 'edge_segments', lambda part: (_box_segments(), ''))


def _click(window, qapp, inst, local_mm, *, edge=None, face='Box.top'):
    """One viewport click through the real ``_on_face_selected`` path."""
    from kenforma.gpu.face_pick import PickResult
    point = _world_m(inst, local_mm)
    index = [i.name for i in window._mate_result.assembly.instances].index(inst)
    window._viewport._last_pick_result = PickResult(
        instance_index=index, instance_name=inst, face=face, point=point,
        distance_m=0.1, edge=edge)
    window._on_face_selected(FacePick(inst, face, point=point))
    _settle(qapp, 4)


def _mapped_rect(widget, host):
    top = widget.mapTo(host, widget.rect().topLeft())
    return QRect(top, widget.size())


def _button_box(dialog):
    box = dialog.findChild(QDialogButtonBox)
    assert box is not None
    return box


def _assert_buttons_clear_of_body(dialog):
    """Button rect ∩ every form row and the note scroller is empty."""
    box_r = _mapped_rect(_button_box(dialog), dialog)
    for combo in tuple(dialog._combos) + tuple(dialog._edits):
        combo_r = _mapped_rect(combo, dialog)
        assert box_r.intersected(combo_r).isEmpty(), (
            f'buttons {box_r.getRect()} overlap row {combo_r.getRect()}')
    body = getattr(dialog, '_body_scroll', None) or getattr(dialog, '_body', None)
    if body is not None:
        body_r = _mapped_rect(body, dialog)
        assert box_r.intersected(body_r).isEmpty(), (
            f'buttons {box_r.getRect()} overlap body {body_r.getRect()}')
    scroll = getattr(dialog, '_note_scroll', None)
    if scroll is not None and int(scroll.height()) > 1:
        note_r = _mapped_rect(scroll, dialog)
        assert box_r.intersected(note_r).isEmpty(), (
            f'buttons {box_r.getRect()} overlap note {note_r.getRect()}')


def _assert_frame_and_buttons_on_screen(dialog):
    available = dialog.screen().availableGeometry()
    frame = dialog.frameGeometry()
    assert available.contains(frame), (frame.getRect(), available.getRect())
    box = _button_box(dialog)
    top = box.mapToGlobal(box.rect().topLeft())
    assert available.contains(QRect(top, box.size())), (
        f'OK/Cancel at {top.x(), top.y(), box.width(), box.height()} '
        f'past available {available.getRect()}')
    for widget in (dialog._ok, dialog._cancel):
        corner = widget.mapToGlobal(widget.rect().topLeft())
        assert available.contains(QRect(corner, widget.size()))
        assert widget.isVisible()


def _note_hfw(dialog) -> int:
    note = dialog._note
    width = max(int(note.width()), 1)
    return int(note.heightForWidth(width) or 0)


def _assert_note_reaches_hfw(dialog):
    """The note label reaches hfw, or the scroll content does; never clamped."""
    note = dialog._note
    assert note is not None and note.text(), 'expected a refusal note'
    hfw = _note_hfw(dialog)
    label_h = int(note.height())
    scroll = getattr(dialog, '_note_scroll', None)
    assert scroll is not None, 'note must sit in a scroll area'
    inner = scroll.widget()
    content_h = 0
    if inner is not None:
        content_h = max(int(inner.height()), int(inner.minimumHeight()))
    assert label_h >= hfw or content_h >= hfw, (
        f'note height {label_h} < hfw {hfw}; scroll content {content_h}; '
        f'text={note.text()!r}')
    assert int(note.maximumHeight()) >= hfw, (
        f'note label clamped to maximumHeight={note.maximumHeight()} '
        f'(hfw={hfw})')
    available = dialog.screen().availableGeometry()
    top = scroll.mapToGlobal(scroll.rect().topLeft())
    assert available.contains(QRect(top, scroll.size())), (
        f'note scroller {(top.x(), top.y(), scroll.width(), scroll.height())} '
        f'not on screen {available.getRect()}')


def _park_at_bottom(dialog, qapp):
    available = dialog.screen().availableGeometry()
    frame = dialog.frameGeometry()
    dy = (available.y() + available.height()) - (frame.y() + frame.height())
    if dy:
        dialog.move(dialog.x(), dialog.y() + dy)
    _settle(qapp, 4)


def _process_dpi():
    return int(os.environ.get('QT_FONT_DPI') or '96')


def _dejavu() -> bool:
    return bool(os.environ.get('FONTCONFIG_FILE'))


def _relaunch(nodeid, *, dpi=None, dejavu=False, timeout: int = 240):
    env = os.environ.copy()
    if dpi is None:
        env.pop('QT_FONT_DPI', None)
    else:
        env['QT_FONT_DPI'] = str(dpi)
    env['QT_QPA_PLATFORM'] = os.environ.get('QT_QPA_PLATFORM') or 'offscreen'
    env['PYTHONDONTWRITEBYTECODE'] = '1'
    env['KENFORMA_L39_217_CHILD'] = '1'
    if dejavu:
        conf = Path('/tmp/l39-217-dejavu.conf')
        conf.write_text(DEJAVU_CONF, encoding='utf-8')
        Path('/tmp/fc-dejavu-only-l39-217').mkdir(parents=True, exist_ok=True)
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


def _child() -> bool:
    return os.environ.get('KENFORMA_L39_217_CHILD') == '1'


def _set(combo, value):
    combo.setCurrentIndex(_combo_index(combo, value))


@pytest.fixture(scope='module')
def qapp():
    yield QApplication.instance() or QApplication([])


@pytest.fixture
def window(qapp, tmp_path, monkeypatch):
    settings_file = tmp_path / 'l39-path-mate.ini'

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
        assert TITLE == 'Path Mate…'
        assert KEY == 'path_mate'
        assert 'path mate' in KEYWORDS
        assert 'slide along' in KEYWORDS
        assert ASSEMBLY_ONLY and NEED_TWO_PARTS and SAME_PART and ZERO_PATH

    def test_next_name_increments(self):
        _require_api()
        empty = 'asm = Assembly(name="a", units=UnitSystem("mm", "degree"))\n'
        assert next_path_name(empty) == 'path'
        taken = empty + PATH_CALL + '\n'
        assert next_path_name(taken) == 'path_2'

    def test_copy_is_plain_sentences(self):
        _require_api()
        assert not_written_message(KERNEL_DEGENERATE) == (
            'The mate was not added: the path segment is degenerate '
            '(zero length). Nothing was written.')
        assert not_written_message(KERNEL_DIFFERENT) == (
            'The mate was not added: the point and the path must be on '
            'different components. Nothing was written.')
        assert unchanged_message(KERNEL_DEGENERATE).endswith(
            'The edit was rolled back.')
        for text in (SAME_PART, ZERO_PATH, NEED_TWO_PARTS, ASSEMBLY_ONLY,
                     PICK_PROMPT, CURVED_EDGE.format(inst='box_a'),
                     NOT_A_VERTEX_OR_EDGE.format(inst='box_a'),
                     not_settled_message('box_b', 'box_a'),
                     not_written_message(KERNEL_DEGENERATE),
                     not_written_message(KERNEL_DIFFERENT),
                     unchanged_message(KERNEL_DEGENERATE)):
            _assert_plain_copy(text)


class TestNumbers:
    def test_display_precision(self):
        _require_api()
        assert format_mm(40.0) == '40'
        assert format_mm(12.5) == '12.5'
        assert format_mm(1.23456789) == '1.234568'
        assert format_mm(-1e-9) == '0'

    def test_parse_refusals_are_plain(self):
        _require_api()
        assert parse_mm('-2.5', 'Point X') == (-2.5, '')
        for text in ('', 'abc', '1,5', '3 mm', 'nan'):
            value, error = parse_mm(text, 'Point X')
            assert value is None and 'Point X' in error, (text, error)
            _assert_plain_copy(error)

    def test_typed_values_round_trip_through_the_call(self, tmp_path):
        """Typed mm -> written metres -> mm at display precision == typed."""
        _require_api()
        _dest, source = _write_stack(tmp_path)
        typed = _selection(point=('12.5', '-3', '0.001'),
                           start=('0', '7.25', '40'), end=('33.3', '0', '40'))
        inst_point, point, inst_path, start, end, err = \
            adapter.parse_selection(typed)
        assert err == ''
        edit = plan_path_mate(source, inst_point, point, inst_path, start, end)
        assert isinstance(edit, SourceEdit), edit
        call = ast.parse(_last_stmt(edit.text)).body[0].value
        vertex, path = call.args
        written_point = ast.literal_eval(vertex.keywords[0].value)
        written_path = ast.literal_eval(path.keywords[0].value)
        got = (tuple(format_mm(v * 1000.0) for v in written_point),
               tuple(format_mm(v * 1000.0) for v in written_path[0]),
               tuple(format_mm(v * 1000.0) for v in written_path[1]))
        assert got == (typed[1:4], typed[5:8], typed[8:11])
        for v, t in zip(written_point + written_path[0] + written_path[1],
                        typed[1:4] + typed[5:8] + typed[8:11]):
            assert math.isclose(v, float(t) / 1000.0, rel_tol=0, abs_tol=1e-15)


class TestValidate:
    def test_same_component_is_refused(self):
        _require_api()
        assert validate_path_mate(_selection(inst_path='box_b')) == SAME_PART

    def test_zero_path_is_refused(self):
        _require_api()
        assert validate_path_mate(
            _selection(start=('1', '2', '3'), end=('1', '2', '3'))) == ZERO_PATH

    def test_bad_number_names_the_field(self):
        _require_api()
        assert validate_path_mate(_selection(end=('40', 'x', '40'))) == \
            FIELD_NOT_NUMBER.format(field='Path end Y', text='x')

    def test_good_selection_is_ok(self):
        _require_api()
        assert validate_path_mate(_selection()) == ''


class TestEmit:
    def test_default_call(self):
        _require_api()
        assert format_path_mate_call(
            'box_b', (0, 0, 0), 'box_a', (0, 0, 40), (40, 0, 40), 'path',
            host='asm') == PATH_CALL

    def test_plan_appends_the_call(self, tmp_path):
        _require_api()
        _dest, source = _write_stack(tmp_path)
        edit = plan_path_mate(
            source, 'box_b', (0, 0, 0), 'box_a', (0, 0, 40), (40, 0, 40))
        assert isinstance(edit, SourceEdit), edit
        assert _last_stmt(edit.text) == PATH_CALL

    def test_plan_refuses_with_one_part(self, tmp_path):
        _require_api()
        _dest, source = _write_stack(tmp_path, parts=1)
        refused = plan_path_mate(
            source, 'box_b', (0, 0, 0), 'box_a', (0, 0, 40), (40, 0, 40))
        assert isinstance(refused, Refusal)
        assert refused.message == NEED_TWO_PARTS

    def test_emitted_mate_settles(self, tmp_path):
        _require_api()
        _dest, source = _write_stack(tmp_path)
        edit = plan_path_mate(
            source, 'box_b', (0, 0, 0), 'box_a', (0, 0, 40), (40, 0, 40))
        result = KenformaRunner().run_source(
            edit.text, str(tmp_path / 'asm' / 'two_box.kenforma'))
        assert result.success, list(result.errors or [])
        assert path_did_not_settle(result, 'path') is False


class TestPickResolve:
    def test_vertex_wins_inside_tolerance(self):
        _require_api()
        assert resolve_local_pick(
            _box_segments(), (40.0, 40.0, 39.95), 'Box.top.edge_0') == (
                'vertex', (40.0, 40.0, 40.0))

    def test_straight_edge_gives_exact_end_points(self):
        _require_api()
        assert resolve_local_pick(
            _box_segments(), (20.0, 0.0, 40.0), 'Box.top.edge_0') == (
                'edge', ((0.0, 0.0, 40.0), (40.0, 0.0, 40.0)))

    def test_curved_edge_is_not_approximated(self):
        _require_api()
        assert resolve_local_pick(
            _box_segments(), (40.0, 30.0, 10.0), 'Round.edge_0') == (
                'curved', 'Round.edge_0')

    def test_face_interior_is_none(self):
        _require_api()
        assert resolve_local_pick(
            _box_segments(), (20.0, 20.0, 40.0), '') == ('none', None)

    def test_pose_is_applied(self):
        _require_api()
        import numpy as np
        pose = np.eye(4)
        pose[:3, 3] = (0.01, 0.0, 0.0)
        part = SimpleNamespace(_pose=pose)
        assert adapter._apply_pose(part, (1.0, 2.0, 3.0)) == (11.0, 2.0, 3.0)
        assert adapter._apply_pose(SimpleNamespace(), (1.0, 2.0, 3.0)) == (
            1.0, 2.0, 3.0)


class TestPicks:
    """A viewport click through the real ``_on_face_selected`` route."""

    def test_vertex_pick_fills_the_point(
            self, window, qapp, tmp_path, monkeypatch):
        _require_api()
        _stub_edges(monkeypatch)
        dest, _source = _write_stack(tmp_path)
        _load_assembly(window, qapp, dest)
        writes = _count_writes(window)
        dialog = _open_dialog(window, qapp)
        try:
            _set(dialog._point_part, 'box_a')
            _set(dialog._path_part, 'box_b')
            _click(window, qapp, 'box_b', (40.0, 40.0, 39.95))
            assert dialog._point_part.currentData() == 'box_b'
            assert _texts(dialog._point) == ('40', '40', '40')
            assert writes == []
            assert dialog.isVisible()
            assert PICKED_POINT.format(inst='box_b') in strip(
                dialog._note.text()) or SAME_PART in strip(dialog._note.text())
        finally:
            _teardown(dialog)

    def test_edge_pick_fills_the_path(
            self, window, qapp, tmp_path, monkeypatch):
        _require_api()
        _stub_edges(monkeypatch)
        dest, _source = _write_stack(tmp_path)
        _load_assembly(window, qapp, dest)
        writes = _count_writes(window)
        dialog = _open_dialog(window, qapp)
        try:
            _click(window, qapp, 'box_a', (20.0, 0.0, 40.0),
                   edge='Box.top.edge_0')
            assert dialog._path_part.currentData() == 'box_a'
            assert _texts(dialog._start) == ('0', '0', '40')
            assert _texts(dialog._end) == ('40', '0', '40')
            assert writes == []
        finally:
            _teardown(dialog)

    def test_curved_edge_pick_refuses_and_keeps_fields(
            self, window, qapp, tmp_path, monkeypatch):
        _require_api()
        _stub_edges(monkeypatch)
        dest, _source = _write_stack(tmp_path)
        _load_assembly(window, qapp, dest)
        dialog = _open_dialog(window, qapp)
        try:
            for edit, text in zip(dialog._start + dialog._end,
                                  ('1', '2', '3', '4', '5', '6')):
                edit.setText(text)
            before = (_texts(dialog._point), _texts(dialog._start),
                      _texts(dialog._end), _roles(dialog))
            _click(window, qapp, 'box_a', (40.0, 30.0, 10.0),
                   edge='Round.edge_0')
            assert CURVED_EDGE.format(inst='box_a') in strip(
                dialog._note.text())
            assert (_texts(dialog._point), _texts(dialog._start),
                    _texts(dialog._end), _roles(dialog)) == before
        finally:
            _teardown(dialog)

    def test_face_interior_pick_refuses(
            self, window, qapp, tmp_path, monkeypatch):
        _require_api()
        _stub_edges(monkeypatch)
        dest, _source = _write_stack(tmp_path)
        _load_assembly(window, qapp, dest)
        dialog = _open_dialog(window, qapp)
        try:
            before = _texts(dialog._point)
            _click(window, qapp, 'box_b', (20.0, 20.0, 40.0))
            assert NOT_A_VERTEX_OR_EDGE.format(inst='box_b') in strip(
                dialog._note.text())
            assert _texts(dialog._point) == before
        finally:
            _teardown(dialog)

    def test_stale_last_pick_is_not_reused(
            self, window, qapp, tmp_path, monkeypatch):
        _require_api()
        _stub_edges(monkeypatch)
        dest, _source = _write_stack(tmp_path)
        _load_assembly(window, qapp, dest)
        dialog = _open_dialog(window, qapp)
        try:
            from kenforma.gpu.face_pick import PickResult
            window._viewport._last_pick_result = PickResult(
                instance_index=1, instance_name='box_b', face='Box.top',
                point=_world_m('box_b', (40.0, 40.0, 40.0)), distance_m=0.1)
            other = _world_m('box_b', (10.0, 10.0, 40.0))
            window._on_face_selected(FacePick('box_b', 'Box.top', point=other))
            _settle(qapp, 4)
            assert _texts(dialog._point) == ('0', '0', '0')
        finally:
            _teardown(dialog)

    def test_picks_then_ok_writes_a_call_that_settles(
            self, window, qapp, tmp_path, monkeypatch):
        _require_api()
        _stub_edges(monkeypatch)
        dest, _source = _write_stack(tmp_path)
        _load_assembly(window, qapp, dest)
        writes = _count_writes(window)
        dialog = _open_dialog(window, qapp)
        try:
            _click(window, qapp, 'box_a', (20.0, 0.0, 40.0),
                   edge='Box.top.edge_0')
            _click(window, qapp, 'box_b', (0.0, 0.0, 0.04))
            assert _roles(dialog) == ('box_b', 'box_a')
            assert dialog._ok.isEnabled()
            dialog._ok.click()
            _settle(qapp, 8)
            assert len(writes) == 1
            assert _last_stmt(window._editor.text()) == PATH_CALL
            assert dialog.isVisible() is False
        finally:
            _teardown(dialog)


class TestDiscovery:
    def test_one_path_mate_row(self):
        found = _discovered()
        rows = [cmd for cmd in found if cmd.spec.key == KEY]
        assert len(rows) == 1, 'Path Mate command is missing on this pin'
        _require_api()
        cmd = rows[0]
        assert cmd.spec.title == TITLE
        assert cmd.spec.keywords == KEYWORDS
        assert cmd.spec.group == 'Assembly'
        assert cmd.spec.contexts == frozenset(('assembly',))
        assert cmd.origin.endswith('.cmd_70_path_mate')
        assert cmd.spec.enabled is path_mate_command_enabled
        assert cmd.disabled_reason is path_mate_disabled_reason
        assert cmd.bind is bind_path_mate
        specs = [row.spec for row in found] + list(COMMAND_REGISTRY)
        keys = [item.key for item in filter_commands('path mate', specs)]
        assert keys.count(KEY) == 1
        assert KEY in [item.key for item in filter_commands('slide along', specs)]

    def test_palette_top1_for_path_mate_queries(self):
        found = _discovered()
        assert KEY in [cmd.spec.key for cmd in found], (
            'Path Mate command is missing on this pin')
        specs = [row.spec for row in found] + list(COMMAND_REGISTRY)
        firsts = {}
        for query in ('path mate', 'mate path', 'slide along', 'path m'):
            rows = filter_commands(query, specs)
            firsts[query] = rows[0].title if rows else None
        assert firsts == dict.fromkeys(firsts, TITLE), firsts

    def test_disabled_in_a_part_window(self):
        _require_api()
        part_window = SimpleNamespace(
            _file_path='box.kenforma',
            _mate_result=None,
            _editor=SimpleNamespace(text=lambda: 'part = Part(name="box")\n'),
            _last_part=object(),
        )
        assert path_mate_disabled_reason(part_window) == ASSEMBLY_ONLY
        assert path_mate_command_enabled(part_window) is False

    def test_disabled_with_one_component(self, window, qapp, tmp_path):
        _require_api()
        dest, _source = _write_stack(tmp_path, parts=1)
        _load_assembly(window, qapp, dest)
        assert path_mate_disabled_reason(window) == NEED_TWO_PARTS
        assert open_path_mate(window) is None
        dest2, _source2 = _write_stack(tmp_path / 'two')
        _load_assembly(window, qapp, dest2)
        assert path_mate_disabled_reason(window) == ''


class TestImportHygiene:
    def test_subprocess_import_leaves_dialog_and_qtwidgets_out(self):
        _require_api()
        script = (
            'import sys\n'
            f'import {CMD_MODULE} as cmd\n'
            f'assert {DIALOG!r} not in sys.modules\n'
            "assert 'PyQt6.QtWidgets' not in sys.modules\n"
            "assert not any(m.startswith('OCC') for m in sys.modules)\n"
            'print("ok")\n'
        )
        proc = subprocess.run(
            [sys.executable, '-c', script], check=False,
            capture_output=True, text=True, cwd=str(REPO))
        assert proc.returncode == 0, proc.stdout + proc.stderr
        assert proc.stdout.strip() == 'ok'

    def test_bind_does_not_import_dialog(self):
        _require_api()
        base_key = 'kenforma.ui.product_clear_dialog_base'
        saved = {key: sys.modules[key] for key in (base_key, DIALOG)
                 if key in sys.modules}
        sys.modules.pop(base_key, None)
        sys.modules.pop(DIALOG, None)
        try:
            trigger = bind_path_mate(SimpleNamespace())
            assert callable(trigger)
            assert base_key not in sys.modules
            assert DIALOG not in sys.modules
        finally:
            sys.modules.update(saved)


class TestSuccessPath:
    def test_window_write_inserts_the_call(self, window, qapp, tmp_path):
        _require_api()
        dest, _source = _write_stack(tmp_path)
        _load_assembly(window, qapp, dest)
        writes = _count_writes(window)
        edit = apply_path_mate_to_window(window, _selection())
        assert isinstance(edit, SourceEdit), edit
        assert _last_stmt(window._editor.text()) == PATH_CALL
        assert len(writes) == 1

    def test_typed_ok_writes_once_and_closes(self, window, qapp, tmp_path):
        _require_api()
        dest, _source = _write_stack(tmp_path)
        _load_assembly(window, qapp, dest)
        writes = _count_writes(window)
        dialog = _open_dialog(window, qapp)
        try:
            _set(dialog._point_part, 'box_b')
            _set(dialog._path_part, 'box_a')
            for edit, text in zip(dialog._point + dialog._start + dialog._end,
                                  _selection()[1:4] + _selection()[5:11]):
                edit.setText(text)
            _settle(qapp)
            assert dialog._ok.isEnabled()
            dialog._ok.click()
            _settle(qapp, 8)
            assert _last_stmt(window._editor.text()) == PATH_CALL
            assert len(writes) == 1
            from kenforma.ui import pick_session
            assert pick_session.active() is None
        finally:
            _teardown(dialog)

    def test_zero_path_refuses_with_zero_writes(self, window, qapp, tmp_path):
        _require_api()
        dest, _source = _write_stack(tmp_path)
        _load_assembly(window, qapp, dest)
        before = window._editor.text()
        writes = _count_writes(window)
        refused = apply_path_mate_to_window(
            window, _selection(start=('1', '1', '1'), end=('1', '1', '1')))
        assert isinstance(refused, Refusal)
        assert refused.message == ZERO_PATH
        assert writes == []
        assert window._editor.text() == before


class TestSeed:
    def test_pick_order(self):
        _require_api()
        assert seed_path_mate_from_selection(THREE_PICK) == ('box_c', 'box_b')
        assert seed_path_mate_from_selection(SINGLE_PICK) == ('box_b', '')

    def test_empty_is_none(self):
        _require_api()
        assert seed_path_mate_from_selection(()) is None
        assert seed_path_mate_from_selection(None) is None


class TestPreselect:
    """Seeds from the real window.selection, not the last-pick helpers."""

    def test_non_first_pick_on_direct_open(self, window, qapp, tmp_path):
        _require_api()
        dest, _source = _write_stack(tmp_path, parts=3)
        _load_assembly(window, qapp, dest)
        _preselect(window, THREE_PICK)
        assert list(window.selection) == list(THREE_PICK)
        dialog = _open_dialog(window, qapp)
        try:
            assert _roles(dialog) == ('box_c', 'box_b')
        finally:
            _teardown(dialog)

    def test_non_first_pick_via_ctrl_k(self, window, qapp, tmp_path):
        _require_api()
        dest, _source = _write_stack(tmp_path, parts=3)
        _load_assembly(window, qapp, dest)
        _preselect(window, PAIR_PICK)
        dialog = bind_path_mate(window)()
        _settle(qapp)
        try:
            assert isinstance(dialog, PathMateDialog)
            assert dialog.isVisible() and not dialog.isModal()
            assert _roles(dialog) == ('box_b', 'box_a')
            from kenforma.ui import pick_session
            assert pick_session.active().owner is dialog
        finally:
            _teardown(dialog)

    def test_single_pick_takes_another_path_component(
            self, window, qapp, tmp_path):
        _require_api()
        dest, _source = _write_stack(tmp_path, parts=3)
        _load_assembly(window, qapp, dest)
        _preselect(window, SINGLE_PICK)
        dialog = _open_dialog(window, qapp)
        try:
            assert _roles(dialog) == ('box_b', 'box_a')
        finally:
            _teardown(dialog)

    def test_empty_selection_keeps_defaults(self, window, qapp, tmp_path):
        _require_api()
        dest, _source = _write_stack(tmp_path)
        _load_assembly(window, qapp, dest)
        _preselect(window, ())
        dialog = _open_dialog(window, qapp)
        try:
            assert _roles(dialog) == ('box_a', 'box_b')
            assert strip(dialog._note.text()) == ''
            assert PICK_PROMPT in window._statusbar._msg_label.text()
            assert dialog._ok.isEnabled() is False
        finally:
            _teardown(dialog)


class TestOpenSeed:
    """Lead 2 02:15: the live selection's pick seeds the fields at open.

    A vertex fills the Point, a straight edge fills Path start / end, a
    curved edge leaves the path blank with the inline note. Only the
    pick on the selection's latest (instance, face) counts.
    """

    @staticmethod
    def _seed(window, inst, local_mm, *, edge=None, face='Box.top',
              selected=None):
        from kenforma.gpu.face_pick import PickResult
        point = _world_m(inst, local_mm)
        index = [i.name for i in
                 window._mate_result.assembly.instances].index(inst)
        window._viewport._last_pick_result = PickResult(
            instance_index=index, instance_name=inst, face=face,
            point=point, distance_m=0.1, edge=edge)
        _preselect(window, selected or ((inst, face),))

    def test_vertex_in_selection_fills_the_point(
            self, window, qapp, tmp_path, monkeypatch):
        _require_api()
        _stub_edges(monkeypatch)
        dest, _source = _write_stack(tmp_path)
        _load_assembly(window, qapp, dest)
        self._seed(window, 'box_b', (40.0, 40.0, 39.95))
        dialog = _open_dialog(window, qapp)
        try:
            assert _roles(dialog) == ('box_b', 'box_a')
            assert _texts(dialog._point) == ('40', '40', '40')
            assert _texts(dialog._start) == ('', '', '')
            assert all(edit.isEnabled() and not edit.isReadOnly()
                       for edit in dialog._edits)
        finally:
            _teardown(dialog)

    def test_straight_edge_in_selection_fills_the_path(
            self, window, qapp, tmp_path, monkeypatch):
        _require_api()
        _stub_edges(monkeypatch)
        dest, _source = _write_stack(tmp_path)
        _load_assembly(window, qapp, dest)
        self._seed(window, 'box_a', (20.0, 0.0, 40.0), edge='Box.top.edge_0')
        dialog = _open_dialog(window, qapp)
        try:
            assert _roles(dialog) == ('box_b', 'box_a')
            assert _texts(dialog._start) == ('0', '0', '40')
            assert _texts(dialog._end) == ('40', '0', '40')
            assert strip(dialog._note.text()) == ''
            assert dialog._ok.isEnabled() is True
        finally:
            _teardown(dialog)

    def test_curved_edge_in_selection_blanks_the_path_with_a_note(
            self, window, qapp, tmp_path, monkeypatch):
        _require_api()
        _stub_edges(monkeypatch)
        dest, _source = _write_stack(tmp_path)
        _load_assembly(window, qapp, dest)
        writes = _count_writes(window)
        self._seed(window, 'box_a', (40.0, 30.0, 10.0), edge='Round.edge_0')
        dialog = _open_dialog(window, qapp)
        try:
            assert _texts(dialog._start) == ('', '', '')
            assert _texts(dialog._end) == ('', '', '')
            assert strip(dialog._note.text()) == CURVED_EDGE.format(
                inst='box_a')
            assert dialog._ok.isEnabled() is False
            for edit, text in zip(dialog._start + dialog._end,
                                  ('0', '0', '40', '40', '0', '40')):
                edit.setText(text)
            _settle(qapp, 2)
            assert strip(dialog._note.text()) == ''
            assert dialog._ok.isEnabled() is True
            assert writes == []
        finally:
            _teardown(dialog)

    def test_pick_off_the_selection_is_not_reused(
            self, window, qapp, tmp_path, monkeypatch):
        _require_api()
        _stub_edges(monkeypatch)
        dest, _source = _write_stack(tmp_path)
        _load_assembly(window, qapp, dest)
        self._seed(window, 'box_b', (40.0, 40.0, 39.95),
                   selected=(('box_b', '+Y'),))
        dialog = _open_dialog(window, qapp)
        try:
            assert _texts(dialog._point) == ('0', '0', '0')
            assert strip(dialog._note.text()) == ''
        finally:
            _teardown(dialog)

    def test_face_interior_in_selection_seeds_no_geometry(
            self, window, qapp, tmp_path, monkeypatch):
        _require_api()
        _stub_edges(monkeypatch)
        dest, _source = _write_stack(tmp_path)
        _load_assembly(window, qapp, dest)
        self._seed(window, 'box_b', (20.0, 20.0, 40.0))
        dialog = _open_dialog(window, qapp)
        try:
            assert _roles(dialog) == ('box_b', 'box_a')
            assert _texts(dialog._point) == ('0', '0', '0')
            assert strip(dialog._note.text()) == ''
        finally:
            _teardown(dialog)


class TestLiveDialog:
    def test_same_component_keeps_ok_off(self, window, qapp, tmp_path):
        _require_api()
        dest, _source = _write_stack(tmp_path)
        _load_assembly(window, qapp, dest)
        dialog = _open_dialog(window, qapp)
        try:
            for edit, text in zip(dialog._start + dialog._end,
                                  ('0', '0', '40', '40', '0', '40')):
                edit.setText(text)
            _settle(qapp)
            assert dialog._ok.isEnabled() is True
            _set(dialog._path_part, 'box_a')
            _settle(qapp)
            assert SAME_PART in strip(dialog._note.text())
            assert dialog._ok.isEnabled() is False
            _assert_plain_copy(dialog._note.text())
            _set(dialog._path_part, 'box_b')
            _settle(qapp)
            assert dialog._ok.isEnabled() is True
        finally:
            _teardown(dialog)

    def test_bad_number_keeps_ok_off(self, window, qapp, tmp_path):
        _require_api()
        dest, _source = _write_stack(tmp_path)
        _load_assembly(window, qapp, dest)
        dialog = _open_dialog(window, qapp)
        try:
            for edit, text in zip(dialog._start + dialog._end,
                                  ('0', '0', '40', '40', '0', '40')):
                edit.setText(text)
            dialog._point[1].setText('1,5')
            _settle(qapp)
            assert strip(dialog._note.text()).startswith('Point Y')
            assert dialog._ok.isEnabled() is False
            _assert_plain_copy(dialog._note.text())
        finally:
            _teardown(dialog)

    def test_mnemonics_are_unique(self, window, qapp, tmp_path):
        _require_api()
        dest, _source = _write_stack(tmp_path)
        _load_assembly(window, qapp, dest)
        dialog = _open_dialog(window, qapp)
        try:
            keys = []
            buddies = 0
            for label in dialog.findChildren(QLabel):
                if label.buddy() is None:
                    continue
                buddies += 1
                seq = QKeySequence.mnemonic(label.text())
                assert not seq.isEmpty(), label.text()
                keys.append(seq.toString())
            for button in (dialog._ok, dialog._cancel):
                seq = QKeySequence.mnemonic(button.text())
                if not seq.isEmpty():
                    keys.append(seq.toString())
            assert buddies == 5
            assert len(keys) == len(set(keys)), keys
            names = [edit.accessibleName() for edit in dialog._edits]
            assert len(set(names)) == 9, names
        finally:
            _teardown(dialog)


class TestCancel:
    def test_cancel_writes_nothing(self, window, qapp, tmp_path):
        _require_api()
        dest, _source = _write_stack(tmp_path)
        _load_assembly(window, qapp, dest)
        before = window._editor.text()
        writes = _count_writes(window)
        dialog = _open_dialog(window, qapp)
        try:
            dialog._cancel.click()
            _settle(qapp)
            assert window._editor.text() == before
            assert writes == []
            from kenforma.ui import pick_session
            assert pick_session.active() is None
        finally:
            _teardown(dialog)

    def test_escape_writes_nothing(self, window, qapp, tmp_path):
        _require_api()
        dest, _source = _write_stack(tmp_path)
        _load_assembly(window, qapp, dest)
        before = window._editor.text()
        writes = _count_writes(window)
        dialog = _open_dialog(window, qapp)
        try:
            QTest.keyClick(dialog, Qt.Key.Key_Escape)
            _settle(qapp)
            assert window._editor.text() == before
            assert writes == []
            assert dialog.isVisible() is False
        finally:
            _teardown(dialog)


class TestSettleGate:
    def test_residual_over_limit_does_not_settle(self):
        _require_api()

        def result(converged, residuals):
            return SimpleNamespace(assembly_solve_result=SimpleNamespace(
                converged=converged, residuals=residuals))

        assert path_did_not_settle(result(True, {'path': 0.0}), 'path') is False
        assert path_did_not_settle(result(True, {'path': 1e-3}), 'path') is True
        assert path_did_not_settle(result(False, {'path': 0.0}), 'path') is True
        assert path_did_not_settle(result(True, {'other': 0.0}), 'path') is True

    def test_preflight_reports_a_missing_component(self, tmp_path):
        _require_api()
        _dest, source = _write_stack(tmp_path)
        assembly = _run(source, str(tmp_path / 'asm' / 'two_box.kenforma'))
        assert preflight_path_mate(
            assembly, 'box_b', (0, 0, 0), 'box_a', (0, 0, 40), (40, 0, 40),
            'path') == ''
        assert preflight_path_mate(
            assembly, 'box_z', (0, 0, 0), 'box_a', (0, 0, 40), (40, 0, 40),
            'path') != ''
        assert len(assembly._mates) == 0


def strip(text: str) -> str:
    return (text or '').replace('\u200b', '')


def _live_vs_fresh(window, qapp, tmp_path):
    dest, _source = _write_stack(tmp_path)
    _load_assembly(window, qapp, dest)

    def fresh(font_spec):
        _chrome(qapp, font_spec)
        dialog = _open_dialog(window, qapp)
        try:
            _settle(qapp, 8)
            return dialog.size(), ''
        finally:
            _teardown(dialog)

    fresh_13 = fresh('13px')
    fresh_26 = fresh('26px')
    _chrome(qapp, '13px')
    dialog = _open_dialog(window, qapp)
    try:
        _settle(qapp, 8)
        _chrome(qapp, '26px')
        _settle(qapp, 8)
        assert dialog.size() == fresh_26[0], (
            f'after 13 -> 26 px Path Mate is {dialog.size()}; '
            f'a fresh 26 px open is {fresh_26[0]}')
        _chrome(qapp, '13px')
        _settle(qapp, 8)
        assert dialog.size() == fresh_13[0], (
            f'after 13 -> 26 -> 13 px Path Mate is {dialog.size()}; '
            f'a fresh 13 px open is {fresh_13[0]}')
    finally:
        _teardown(dialog)


class TestTypography:
    """1400x900 application QSS, real main window, both font sets."""

    def test_live_13_26_13_matches_fresh_box_fonts(
            self, window, qapp, tmp_path):
        _require_api()
        if _dejavu():
            pytest.skip('box-font cell')
        _live_vs_fresh(window, qapp, tmp_path)

    def test_live_13_26_13_matches_fresh_dejavu(
            self, window, qapp, tmp_path, request):
        _require_api()
        if not _dejavu():
            _relaunch(request.node.nodeid, dejavu=True)
            return
        _live_vs_fresh(window, qapp, tmp_path)

    def test_empty_note_does_not_overlap_buttons(self, window, qapp, tmp_path):
        _require_api()
        dest, _source = _write_stack(tmp_path)
        _load_assembly(window, qapp, dest)
        dialog = _open_dialog(window, qapp)
        try:
            _settle(qapp, 8)
            assert dialog._note_scroll is not None
            _assert_buttons_clear_of_body(dialog)
        finally:
            _teardown(dialog)




def _refusal_strings():
    return (
        SAME_PART,
        FIELD_NOT_NUMBER.format(field='Path start X', text='abc'),
        ZERO_PATH,
        CURVED_EDGE.format(inst='box_a'),
        NOT_A_VERTEX_OR_EDGE.format(inst='box_a'),
        not_settled_message('box_b', 'box_a'),
        not_written_message(KERNEL_DEGENERATE),
        unchanged_message(KERNEL_DEGENERATE),
        NEED_TWO_PARTS,
    )


def _on_533(window, qapp, tmp_path, monkeypatch, *, live_grow: bool):
    monkeypatch.setattr(
        QScreen, 'availableGeometry', lambda self: QRect(0, 0, 533, 533))
    dest, _source = _write_stack(tmp_path)
    _load_assembly(window, qapp, dest)
    _chrome(qapp, '13px' if live_grow else '26px')
    dialog = _open_dialog(window, qapp)
    try:
        _settle(qapp, 8)
        if live_grow:
            _chrome(qapp, '26px')
            _settle(qapp, 8)
        available = dialog.screen().availableGeometry()
        assert (available.width(), available.height()) == (533, 533)
        _assert_frame_and_buttons_on_screen(dialog)
        _assert_buttons_clear_of_body(dialog)
        _park_at_bottom(dialog, qapp)
        live = (
            (lambda: _set(dialog._path_part, dialog._point_part.currentData()),
             SAME_PART),
            (lambda: (_set(dialog._path_part, 'box_b'),
                      dialog._start[0].setText('abc')),
             FIELD_NOT_NUMBER.format(field='Path start X', text='abc')),
            (lambda: (dialog._start[0].setText('40'),
                      [e.setText(t) for e, t in zip(dialog._start, '777')],
                      [e.setText(t) for e, t in zip(dialog._end, '777')]),
             ZERO_PATH),
        )
        for trigger, text in live:
            trigger()
            _settle(qapp, 8)
            assert dialog._ok.isEnabled() is False
            assert text in strip(dialog._note.text())
            _assert_plain_copy(strip(dialog._note.text()))
            _assert_note_reaches_hfw(dialog)
            _assert_frame_and_buttons_on_screen(dialog)
            _assert_buttons_clear_of_body(dialog)
        for text in _refusal_strings():
            dialog.set_status(text)
            _settle(qapp, 8)
            assert dialog._note.text()
            _assert_plain_copy(strip(dialog._note.text()))
            _assert_note_reaches_hfw(dialog)
            _assert_frame_and_buttons_on_screen(dialog)
            _assert_buttons_clear_of_body(dialog)
    finally:
        _teardown(dialog)


class TestOnScreen:
    """26 px / DPI 144 / 533x533, frame parked at the bottom edge."""

    def test_notes_on_533_box_fonts(
            self, window, qapp, tmp_path, monkeypatch, request):
        _require_api()
        if _process_dpi() != 144 or _dejavu():
            _relaunch(request.node.nodeid, dpi=144)
            return
        _on_533(window, qapp, tmp_path, monkeypatch, live_grow=False)

    def test_notes_on_533_dejavu(
            self, window, qapp, tmp_path, monkeypatch, request):
        _require_api()
        if _process_dpi() != 144 or not _dejavu():
            _relaunch(request.node.nodeid, dpi=144, dejavu=True)
            return
        _on_533(window, qapp, tmp_path, monkeypatch, live_grow=False)

    def test_live_grow_on_533_box_fonts(
            self, window, qapp, tmp_path, monkeypatch, request):
        _require_api()
        if _process_dpi() != 144 or _dejavu():
            _relaunch(request.node.nodeid, dpi=144)
            return
        _on_533(window, qapp, tmp_path, monkeypatch, live_grow=True)

    def test_live_grow_on_533_dejavu(
            self, window, qapp, tmp_path, monkeypatch, request):
        _require_api()
        if _process_dpi() != 144 or not _dejavu():
            _relaunch(request.node.nodeid, dpi=144, dejavu=True)
            return
        _on_533(window, qapp, tmp_path, monkeypatch, live_grow=True)

