"""
Relation-glyph hover and click through viewport.eventFilter.

Display-marked and listed in QUICK_XVFB_EXTRA. Does not import
KenformaGLViewport.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from ._qt import require_editor_qt
from ._ui_window import closing, focus_for_keys, without_gl

require_editor_qt()

import numpy as np                                           # noqa: E402

from PyQt6.QtCore import QEvent, QPointF, QSettings, Qt      # noqa: E402
from PyQt6.QtGui import QKeyEvent, QMouseEvent, QPixmap      # noqa: E402
from PyQt6.QtWidgets import QApplication, QMenu, QWidget     # noqa: E402

from kenforma.ui.mainwindow import KenformaMainWindow        # noqa: E402
from kenforma.ui.sketch_draw import TOOL_LINE                 # noqa: E402
from kenforma.ui.sketch_overlay import SketchOverlay         # noqa: E402
from kenforma.ui.sketch_relations import (                   # noqa: E402
    SKETCH_RELATIONS_PALETTE_TITLE, SKETCH_RELATIONS_VISIBLE_KEY,
    PlacedGlyph, RelationGlyph, relation_letter, relation_title,
    tooltip_text,
)

pytestmark = pytest.mark.display


SOURCE = '''\
from kenforma.units import mm
from kenforma.part import Part

part = Part(name='plate')

@part.sketch(part.XY_plane)
def profile(sk):
    A = sk.point(0.0 * mm, 0.0 * mm, name='A')
    B = sk.point(40.0 * mm, 0.0 * mm, name='B')
    C = sk.point(0.0 * mm, 10.0 * mm, name='C')
    D = sk.point(40.0 * mm, 10.0 * mm, name='D')
    L1 = sk.line(A, B, name='L1')
    L3 = sk.line(C, D, name='L3')
    sk.constrain(sk.parallel(L1, L3))
    return sk
'''


@pytest.fixture(scope='module')
def qapp():
    yield QApplication.instance() or QApplication([])


def _window():
    window = KenformaMainWindow()
    window.resize(800, 600)
    window._last_part = object()
    window._run_now = lambda: None
    return window


def _ensure_overlay(viewport):
    overlay = viewport._sketch_overlay()
    if overlay is not None:
        return overlay
    overlay = SketchOverlay()
    gl = getattr(viewport, '_gl_widget', None)
    if gl is None:
        gl = QWidget()
        viewport._gl_widget = gl
    gl._overlay = overlay
    return overlay


def _sit(window, source=SOURCE):
    window._editor.setText(source)
    window._sketch_on_standard('xy')
    assert window._viewport.sketch_plane is not None
    return _ensure_overlay(window._viewport)


def _mouse(kind, pos, button=Qt.MouseButton.NoButton):
    return QMouseEvent(
        kind, pos, pos, button, button, Qt.KeyboardModifier.NoModifier)


def _chip(relation_id=0, x=40.0, y=40.0, names=('L1', 'L3'), lineno=14,
          kind='parallel', warning=False, collapsed=0):
    glyph = RelationGlyph(
        relation_id=relation_id,
        kind=kind,
        entity_name=names[0],
        entity_names=names,
        lineno=lineno,
        warning=warning,
        letter=relation_letter(kind),
        title=relation_title(kind),
        anchor_uv=(0.02, 0.0),
        role='line',
        stack_uv=(1.0, 0.0),
        offset_uv=(0.0, 1.0),
    )
    return PlacedGlyph(glyph=glyph, x=x, y=y, size=15.0, collapsed=collapsed)


def _isolate(monkeypatch, settings_file, tmp_path):
    from PyQt6.QtWidgets import QDialog, QFileDialog, QMessageBox

    def _settings(self):
        return QSettings(str(settings_file), QSettings.Format.IniFormat)

    monkeypatch.setattr(KenformaMainWindow, '_settings', _settings)
    monkeypatch.setattr(QDialog, 'exec', lambda self: 0)
    for name in ('warning', 'critical', 'information', 'about', 'question'):
        monkeypatch.setattr(
            QMessageBox, name, staticmethod(lambda *a, **k: None))
    monkeypatch.setattr(
        QFileDialog, 'getOpenFileName', staticmethod(lambda *a, **k: ('', '')))
    monkeypatch.setattr(
        QFileDialog, 'getSaveFileName', staticmethod(lambda *a, **k: ('', '')))
    monkeypatch.setattr(
        QFileDialog, 'getExistingDirectory', staticmethod(lambda *a, **k: ''))
    stored = QSettings(str(settings_file), QSettings.Format.IniFormat)
    if not stored.contains('projectsDir'):
        projects = tmp_path / 'projects'
        projects.mkdir(exist_ok=True)
        (projects / '.git').mkdir(exist_ok=True)
        stored.setValue('projectsDir', str(projects))
        stored.sync()


def test_toggle_persists_and_defaults_on(qapp, tmp_path, monkeypatch):
    settings_file = tmp_path / 'settings.ini'
    _isolate(monkeypatch, settings_file, tmp_path)
    with without_gl():
        window = KenformaMainWindow()
    try:
        action = window._sketch_relations_action
        view = next(
            item.menu() for item in window.menuBar().actions()
            if item.text().replace('&', '') == 'View')
        assert action in view.actions()
        assert action.text() == 'Sketch &Relations'
        assert action.toolTip() == (
            'Show relation glyphs on the sketch you are editing')
        assert action.isChecked() is True
        assert action.shortcut().isEmpty()
        stored = QSettings(str(settings_file), QSettings.Format.IniFormat)
        assert stored.contains(SKETCH_RELATIONS_VISIBLE_KEY) is False
        action.setChecked(False)
        qapp.processEvents()
        assert window._viewport.sketch_relations_visible() is False
    finally:
        closing(window, destroy=True)

    with without_gl():
        reopened = KenformaMainWindow()
    try:
        action = reopened._sketch_relations_action
        assert action.isChecked() is False
        assert reopened._viewport.sketch_relations_visible() is False
        action.setChecked(True)
        qapp.processEvents()
        assert action.isChecked() is True
    finally:
        closing(reopened, destroy=True)

    with without_gl():
        again = KenformaMainWindow()
    try:
        assert again._sketch_relations_action.isChecked() is True
        stored = QSettings(str(settings_file), QSettings.Format.IniFormat)
        raw = stored.value(SKETCH_RELATIONS_VISIBLE_KEY)
        assert raw in (True, 'true')
        from kenforma.ui.command_palette import bind_catalog, harvest_menu_commands
        titles = [row.spec.title for row in bind_catalog(
            again, harvest_menu_commands(again))]
        assert SKETCH_RELATIONS_PALETTE_TITLE in titles
        assert titles.count(SKETCH_RELATIONS_PALETTE_TITLE) == 1
    finally:
        closing(again, destroy=True)


def test_settings_key_off_hides_glyphs_and_toggle_writes(
        qapp, tmp_path, monkeypatch):
    """Gap A: startup reads sketchRelationsVisible; toggle writes it."""
    settings_file = tmp_path / 'settings.ini'
    _isolate(monkeypatch, settings_file, tmp_path)
    stored = QSettings(str(settings_file), QSettings.Format.IniFormat)
    stored.setValue(SKETCH_RELATIONS_VISIBLE_KEY, False)
    stored.sync()
    with without_gl():
        window = KenformaMainWindow()
    try:
        assert window._sketch_relations_action.isChecked() is False
        assert window._viewport.sketch_relations_visible() is False
        window._sketch_relations_action.setChecked(True)
        qapp.processEvents()
        assert window._viewport.sketch_relations_visible() is True
        written = QSettings(str(settings_file), QSettings.Format.IniFormat)
        raw = written.value(SKETCH_RELATIONS_VISIBLE_KEY)
        assert raw in (True, 'true')
    finally:
        closing(window, destroy=True)


def test_hover_highlights_both_entities_through_event_filter(
        qapp, tmp_path, monkeypatch):
    _isolate(monkeypatch, tmp_path / 'settings.ini', tmp_path)
    window = _window()
    try:
        overlay = _sit(window)
        window._enter_sketch_select()
        left = _chip(x=40.0, y=40.0, names=('L1', 'L3'))
        right = _chip(x=120.0, y=40.0, names=('L1', 'L3'))
        overlay._relation_hits = (left, right)
        viewport = window._viewport
        gl = viewport._gl_widget
        event = _mouse(QEvent.Type.MouseMove, QPointF(40.0, 40.0))
        viewport.eventFilter(gl, event)
        assert overlay.relation_hover_id == 0
        assert overlay._relation_hover_names == {'L1', 'L3'}
        assert viewport.toolTip() == 'Parallel: L1, L3'
        assert tooltip_text(left) == 'Parallel: L1, L3'
    finally:
        closing(window, destroy=True)


def test_hover_highlights_coincident_points_through_event_filter(
        qapp, tmp_path, monkeypatch):
    """Snap / Add-relation coincident: both points light up."""
    _isolate(monkeypatch, tmp_path / 'settings.ini', tmp_path)
    window = _window()
    try:
        overlay = _sit(window)
        window._enter_sketch_select()
        chip = _chip(
            x=40.0, y=40.0, names=('A', 'origin'), kind='coincident')
        overlay._relation_hits = (chip,)
        viewport = window._viewport
        gl = viewport._gl_widget
        viewport.eventFilter(
            gl, _mouse(QEvent.Type.MouseMove, QPointF(40.0, 40.0)))
        assert overlay.relation_hover_id == 0
        assert overlay._relation_hover_names == {'A', 'origin'}
        assert viewport.toolTip() == 'Coincident: A, origin'
    finally:
        closing(window, destroy=True)


def test_select_highlights_fixed_point_through_event_filter(
        qapp, tmp_path, monkeypatch):
    """Add relation › Fix: selecting the chip lights the bound point."""
    _isolate(monkeypatch, tmp_path / 'settings.ini', tmp_path)
    window = _window()
    try:
        overlay = _sit(window)
        window._enter_sketch_select()
        chip = _chip(x=40.0, y=40.0, names=('A',), kind='fixed_point', lineno=12)
        overlay._relation_hits = (chip,)
        viewport = window._viewport
        gl = viewport._gl_widget
        press = _mouse(
            QEvent.Type.MouseButtonPress, QPointF(40.0, 40.0),
            Qt.MouseButton.LeftButton)
        assert viewport.eventFilter(gl, press) is True
        assert overlay._relation_selected_id == 0
        assert overlay._relation_selected_names == {'A'}
    finally:
        closing(window, destroy=True)


def test_chip_tooltip_clears_when_the_sketch_tool_changes(
        qapp, tmp_path, monkeypatch):
    _isolate(monkeypatch, tmp_path / 'settings.ini', tmp_path)
    window = _window()
    try:
        overlay = _sit(window)
        window._enter_sketch_select()
        overlay._relation_hits = (_chip(x=40.0, y=40.0, names=('L1', 'L3')),)
        viewport = window._viewport
        gl = viewport._gl_widget
        viewport.eventFilter(
            gl, _mouse(QEvent.Type.MouseMove, QPointF(40.0, 40.0)))
        assert viewport.toolTip() == 'Parallel: L1, L3'
        assert overlay.relation_hover_id == 0
        window._set_sketch_tool(TOOL_LINE)
        assert viewport.toolTip() == ''
        assert overlay.relation_hover_id is None
        assert gl.toolTip() == ''
    finally:
        closing(window, destroy=True)


def test_chip_tooltip_clears_when_leaving_the_sketch(
        qapp, tmp_path, monkeypatch):
    _isolate(monkeypatch, tmp_path / 'settings.ini', tmp_path)
    window = _window()
    try:
        overlay = _sit(window)
        window._enter_sketch_select()
        overlay._relation_hits = (_chip(x=40.0, y=40.0, names=('L1', 'L3')),)
        viewport = window._viewport
        gl = viewport._gl_widget
        viewport.eventFilter(
            gl, _mouse(QEvent.Type.MouseMove, QPointF(40.0, 40.0)))
        assert viewport.toolTip() == 'Parallel: L1, L3'
        assert gl.toolTip() == 'Parallel: L1, L3'
        window._exit_sketch()
        assert viewport.toolTip() == ''
        assert gl.toolTip() == ''
    finally:
        closing(window, destroy=True)


def test_click_selects_the_source_line_through_event_filter(
        qapp, tmp_path, monkeypatch):
    _isolate(monkeypatch, tmp_path / 'settings.ini', tmp_path)
    window = _window()
    try:
        overlay = _sit(window)
        window._enter_sketch_select()
        chip = _chip(lineno=14, x=40.0, y=40.0)
        overlay._relation_hits = (chip,)
        viewport = window._viewport
        gl = viewport._gl_widget
        press = _mouse(
            QEvent.Type.MouseButtonPress, QPointF(40.0, 40.0),
            Qt.MouseButton.LeftButton)
        assert viewport.eventFilter(gl, press) is True
        assert overlay._relation_selected_id == 0
        assert window._editor.getCursorPosition()[0] == 13
    finally:
        closing(window, destroy=True)


def test_an_armed_tool_click_on_a_chip_reaches_the_tool(
        qapp, tmp_path, monkeypatch):
    _isolate(monkeypatch, tmp_path / 'settings.ini', tmp_path)
    window = _window()
    try:
        overlay = _sit(window)
        window._set_sketch_tool(TOOL_LINE)
        chip = _chip(x=40.0, y=40.0)
        overlay._relation_hits = (chip,)
        viewport = window._viewport
        viewport._uv_at_event = lambda event: (0.01, 0.0)
        picked = []
        viewport.sketchRelationSelected.connect(picked.append)
        gl = viewport._gl_widget
        press = _mouse(
            QEvent.Type.MouseButtonPress, QPointF(40.0, 40.0),
            Qt.MouseButton.LeftButton)
        consumed = viewport.eventFilter(gl, press)
        assert overlay._relation_selected_id is None
        assert picked == []
        session = getattr(viewport, '_draw_session', None)
        assert session is not None
        assert session.pending is True
        assert consumed is True
    finally:
        closing(window, destroy=True)


def test_palette_row_title_is_show_sketch_relations(
        qapp, tmp_path, monkeypatch):
    _isolate(monkeypatch, tmp_path / 'settings.ini', tmp_path)
    window = _window()
    try:
        from kenforma.ui.command_palette import bind_catalog, harvest_menu_commands
        titles = [row.spec.title for row in bind_catalog(
            window, harvest_menu_commands(window))]
        assert SKETCH_RELATIONS_PALETTE_TITLE in titles
        source = Path(__file__).resolve().parents[1] / 'kenforma' / 'ui' / 'sketch_overlay.py'
        text = source.read_text(encoding='utf-8')
        assert "QColor(INK_TOKEN)" in text
        assert "QColor(PANEL_TOKEN)" in text
        assert "sketch_color(HOVER_TOKEN)" in text
        assert "sketch_color(SELECTED_TOKEN)" in text
    finally:
        closing(window, destroy=True)


class _PaintCamera:
    def __init__(self):
        self._pos = np.array([0.02, 0.005, 0.12], dtype=np.float64)
        self.target = np.array([0.02, 0.005, 0.0], dtype=np.float64)
        self.fov = 45.0
        self.distance = 0.12

    def position(self):
        return self._pos


def _parallel_part():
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
    def profile(sk):
        a = sk.point(0.0 * mm, 0.0 * mm, name='A')
        b = sk.point(40.0 * mm, 0.0 * mm, name='B')
        c = sk.point(0.0 * mm, 10.0 * mm, name='C')
        d = sk.point(40.0 * mm, 10.0 * mm, name='D')
        l1 = sk.line(a, b, name='L1')
        l3 = sk.line(c, d, name='L3')
        sk.constrain(sk.parallel(l1, l3))
        return sk

    profile()
    return part


def _paint(overlay):
    pixmap = QPixmap(overlay.size())
    pixmap.fill()
    overlay.render(pixmap)
    return pixmap


def test_paint_places_real_hits_and_hover_via_event_filter(
        qapp, tmp_path, monkeypatch):
    from kenforma.geometry.sketch_frame import sketch_plane_frame

    _isolate(monkeypatch, tmp_path / 'settings.ini', tmp_path)
    window = _window()
    overlay = SketchOverlay()
    overlay.resize(400, 300)
    try:
        part = _parallel_part()
        overlay.set_camera(_PaintCamera())
        overlay.load_part(part)
        overlay.set_sketch_frame(
            sketch_plane_frame('XY'), 'profile',
            feature=_sketch_feature(part, 'profile'))
        _paint(overlay)
        hits = overlay.relation_hits
        names = {name for hit in hits for name in hit.entity_names}
        assert 'L1' in names
        assert 'L3' in names
        assert len(hits) >= 2

        window._sketch_on_standard('xy')
        window._enter_sketch_select()
        viewport = window._viewport
        gl = viewport._gl_widget
        if gl is None:
            class _GL:
                pass
            gl = _GL()
            viewport._gl_widget = gl
        gl._overlay = overlay
        chip = hits[0]
        event = _mouse(QEvent.Type.MouseMove, QPointF(chip.x, chip.y))
        viewport.eventFilter(gl, event)
        assert overlay.relation_hover_id == chip.relation_id
        assert overlay._relation_hover_names == {'L1', 'L3'}

        overlay.clear_sketch_frame()
        overlay.load_part(part)
        _paint(overlay)
        assert overlay.relation_hits == ()
    finally:
        closing(window, destroy=True)
        overlay.deleteLater()


def _coincident_part():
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
    def profile(sk):
        a = sk.point(10.0 * mm, 4.0 * mm, name='A')
        sk.constrain(sk.coincident(a, sk.origin))
        return sk

    profile()
    return part


def test_paint_coincident_hits_and_hover_via_event_filter(
        qapp, tmp_path, monkeypatch):
    """Snap-style coincident to origin: chips on A and origin, hover binds both."""
    from kenforma.geometry.sketch_frame import sketch_plane_frame

    _isolate(monkeypatch, tmp_path / 'settings.ini', tmp_path)
    window = _window()
    overlay = SketchOverlay()
    overlay.resize(400, 300)
    try:
        part = _coincident_part()
        overlay.set_camera(_PaintCamera())
        overlay.load_part(part)
        overlay.set_sketch_frame(
            sketch_plane_frame('XY'), 'profile',
            feature=_sketch_feature(part, 'profile'))
        _paint(overlay)
        hits = overlay.relation_hits
        names = {name for hit in hits for name in hit.entity_names}
        assert 'A' in names
        assert 'origin' in names
        assert {hit.kind for hit in hits} == {'coincident'}

        window._sketch_on_standard('xy')
        window._enter_sketch_select()
        viewport, gl = _attach_overlay(window, overlay)
        chip = hits[0]
        viewport.eventFilter(
            gl, _mouse(QEvent.Type.MouseMove, QPointF(chip.x, chip.y)))
        assert overlay.relation_hover_id == chip.relation_id
        assert overlay._relation_hover_names == {'A', 'origin'}
        assert tooltip_text(chip) == 'Coincident: A, origin'
    finally:
        closing(window, destroy=True)
        overlay.deleteLater()


def test_relation_hover_lights_bound_point_mark(qapp):
    """A coincident / Fix chip hover uses the hover token on the point mark."""
    from PyQt6.QtGui import QColor, QPainter, QPixmap

    from kenforma.ui.icon_ink import SURFACE
    from kenforma.ui.sketch_overlay import sketch_color

    overlay = SketchOverlay()
    try:
        idle = QPixmap(32, 32)
        idle.fill(QColor(SURFACE))
        painter = QPainter(idle)
        overlay._draw_one_mark(
            painter, (16.0, 16.0), kind='point', name='A',
            curve_color=sketch_color('active'), role='point')
        painter.end()

        overlay._relation_hover_names = {'A'}
        lit = QPixmap(32, 32)
        lit.fill(QColor(SURFACE))
        painter = QPainter(lit)
        overlay._draw_one_mark(
            painter, (16.0, 16.0), kind='point', name='A',
            curve_color=sketch_color('active'), role='point')
        painter.end()
        assert idle.toImage() != lit.toImage()

        other = QPixmap(32, 32)
        other.fill(QColor(SURFACE))
        painter = QPainter(other)
        overlay._draw_one_mark(
            painter, (16.0, 16.0), kind='point', name='B',
            curve_color=sketch_color('active'), role='point')
        painter.end()
        assert other.toImage() == idle.toImage()

        overlay._relation_hover_names = set()
        overlay._relation_selected_names = {'A'}
        selected = QPixmap(32, 32)
        selected.fill(QColor(SURFACE))
        painter = QPainter(selected)
        overlay._draw_one_mark(
            painter, (16.0, 16.0), kind='point', name='A',
            curve_color=sketch_color('active'), role='point')
        painter.end()
        assert selected.toImage() == lit.toImage()

        endpoint = QPixmap(32, 32)
        endpoint.fill(QColor(SURFACE))
        painter = QPainter(endpoint)
        overlay._draw_one_mark(
            painter, (16.0, 16.0), kind='endpoint', name='L1',
            curve_color=sketch_color('active'), role='start')
        painter.end()
        overlay._relation_hover_names = {'L1'}
        endpoint_lit = QPixmap(32, 32)
        endpoint_lit.fill(QColor(SURFACE))
        painter = QPainter(endpoint_lit)
        overlay._draw_one_mark(
            painter, (16.0, 16.0), kind='endpoint', name='L1',
            curve_color=sketch_color('active'), role='start')
        painter.end()
        assert endpoint.toImage() == endpoint_lit.toImage()
        source = Path(__file__).resolve().parents[1] / 'kenforma' / 'ui' / 'sketch_overlay.py'
        mark = source.read_text(encoding='utf-8')
        start = mark.index('def _draw_one_mark')
        chunk = mark[start:mark.index('def _draw_trim_preview')]
        assert '_relation_hover_names' in chunk
        assert '_relation_selected_names' in chunk
    finally:
        overlay.deleteLater()


def test_paint_has_no_chips_in_part_mode(qapp, tmp_path, monkeypatch):
    """UX 8: part mode / a non-sitting sketch paints no relation chips."""
    _isolate(monkeypatch, tmp_path / 'settings.ini', tmp_path)
    overlay = SketchOverlay()
    overlay.resize(400, 300)
    try:
        part = _parallel_part()
        overlay.set_camera(_PaintCamera())
        overlay.load_part(part)
        _paint(overlay)
        assert overlay.relation_hits == ()
        from kenforma.geometry.sketch_frame import sketch_plane_frame
        overlay.set_sketch_frame(sketch_plane_frame('XY'), 'other_sketch')
        _paint(overlay)
        assert overlay.relation_hits == ()
    finally:
        overlay.deleteLater()


HORIZONTAL = '''\
from kenforma.units import mm
from kenforma.part import Part

part = Part(name='plate')

@part.sketch(part.XY_plane)
def profile(sk):
    A = sk.point(0.0 * mm, 0.0 * mm, name='A')
    B = sk.point(40.0 * mm, 0.0 * mm, name='B')
    L1 = sk.line(A, B, name='L1')
    sk.constrain(sk.horizontal(L1))
    return sk
'''


def _sketch_feature(part, label):
    for feat in getattr(part, 'features', ()) or ():
        if getattr(feat, 'kind', '') != 'sketch':
            continue
        params = getattr(feat, 'params', None) or {}
        if feat.name == label or params.get('function') == label:
            return feat
    return None


def _load_sitting(overlay, part, label='profile'):
    from kenforma.geometry.sketch_frame import sketch_plane_frame

    overlay.set_camera(_PaintCamera())
    overlay.load_part(part)
    overlay.set_sketch_frame(
        sketch_plane_frame('XY'), label,
        feature=_sketch_feature(part, label))
    _paint(overlay)
    return overlay.relation_hits


def _runnable(source: str) -> str:
    if source.rstrip().endswith('profile()'):
        return source
    return source.rstrip() + '\n\nprofile()\n'


def _paint_editor_hits(overlay, source: str):
    from kenforma.units import execute_kenforma_source

    part = execute_kenforma_source(_runnable(source))['part']
    return _load_sitting(overlay, part)


def _attach_overlay(window, overlay):
    viewport = window._viewport
    gl = viewport._gl_widget
    if gl is None:
        gl = QWidget()
        viewport._gl_widget = gl
    gl._overlay = overlay
    return viewport, gl


def _delete_key():
    return QKeyEvent(
        QEvent.Type.KeyPress, Qt.Key.Key_Delete,
        Qt.KeyboardModifier.NoModifier)


def _focus_viewport(window, qapp):
    from PyQt6.QtWidgets import QApplication
    from kenforma.ui.viewport_keys import focus_is_text_editing, is_text_editing

    window.show()
    viewport = window._viewport
    viewport.setFocus(Qt.FocusReason.OtherFocusReason)
    for _ in range(6):
        qapp.processEvents()
        if not focus_is_text_editing():
            return
        held = QApplication.focusWidget()
        if is_text_editing(held):
            held.clearFocus()
    assert focus_is_text_editing() is False


def test_click_h_chip_and_delete_is_one_undo(qapp, tmp_path, monkeypatch):
    from kenforma.units import execute_kenforma_source

    _isolate(monkeypatch, tmp_path / 'settings.ini', tmp_path)
    window = _window()
    overlay = SketchOverlay()
    overlay.resize(400, 300)
    try:
        _sit(window, HORIZONTAL)
        window._enter_sketch_select()
        overlay = window._viewport._sketch_overlay() or overlay
        overlay.resize(400, 300)
        hits = _paint_editor_hits(overlay, window._editor.text())
        chips = [item for item in hits if item.kind == 'horizontal']
        assert chips
        chip = chips[0]
        assert chip.lineno > 0
        assert chip.arg_index == 0
        viewport, gl = _attach_overlay(window, overlay)
        before = window._editor.text()
        expected = before.replace('    sk.constrain(sk.horizontal(L1))\n', '')
        assert expected != before

        def _rerun():
            ns = execute_kenforma_source(_runnable(window._editor.text()))
            _load_sitting(overlay, ns['part'])

        window._run_now = _rerun
        press = _mouse(
            QEvent.Type.MouseButtonPress, QPointF(chip.x, chip.y),
            Qt.MouseButton.LeftButton)
        assert viewport.eventFilter(gl, press) is True
        assert overlay._relation_selected_id == chip.relation_id
        assert viewport.selected_overlay_lines == ()
        assert viewport.selected_relation is not None

        _focus_viewport(window, qapp)
        window.keyPressEvent(_delete_key())
        qapp.processEvents()
        after = window._editor.text()
        assert after == expected
        from kenforma.ui.sketch_relations import panel_deleted_status
        assert window._statusbar._msg_label.text() == panel_deleted_status(1)
        assert all(item.kind != 'horizontal' for item in overlay.relation_hits)

        window._undo()
        qapp.processEvents()
        assert window._editor.text() == before
    finally:
        closing(window, destroy=True)
        overlay.deleteLater()


@pytest.mark.xdist_group('real_display_focus')
def test_delete_key_leaves_source_when_the_editor_has_focus(
        qapp, tmp_path, monkeypatch):
    """A1(a) negative: Delete in the code editor must not rewrite the sketch.

    xvfb / cloud-gpu never give QsciScintilla ``focusWidget()``. This
    pin uses ``focus_for_keys`` and stays laptop-only.
    """
    from kenforma.units import execute_kenforma_source
    from kenforma.ui.viewport_keys import focus_is_text_editing

    _isolate(monkeypatch, tmp_path / 'settings.ini', tmp_path)
    window = _window()
    overlay = SketchOverlay()
    overlay.resize(400, 300)
    try:
        _sit(window, HORIZONTAL)
        window._enter_sketch_select()
        overlay = window._viewport._sketch_overlay() or overlay
        overlay.resize(400, 300)
        hits = _paint_editor_hits(overlay, window._editor.text())
        chips = [item for item in hits if item.kind == 'horizontal']
        assert chips
        chip = chips[0]
        viewport, gl = _attach_overlay(window, overlay)
        before = window._editor.text()

        def _rerun():
            ns = execute_kenforma_source(_runnable(window._editor.text()))
            _load_sitting(overlay, ns['part'])

        window._run_now = _rerun
        press = _mouse(
            QEvent.Type.MouseButtonPress, QPointF(chip.x, chip.y),
            Qt.MouseButton.LeftButton)
        assert viewport.eventFilter(gl, press) is True
        assert viewport.selected_relation is not None
        focus_for_keys(window, window._editor)
        assert focus_is_text_editing() is True
        window.keyPressEvent(_delete_key())
        qapp.processEvents()
        assert window._editor.text() == before
    finally:
        closing(window, destroy=True)
        overlay.deleteLater()


def test_chip_right_click_delete_relation_is_one_undo(
        qapp, tmp_path, monkeypatch):
    from kenforma.units import execute_kenforma_source

    _isolate(monkeypatch, tmp_path / 'settings.ini', tmp_path)
    window = _window()
    overlay = SketchOverlay()
    overlay.resize(400, 300)
    try:
        _sit(window, HORIZONTAL)
        window._enter_sketch_select()
        overlay = window._viewport._sketch_overlay() or overlay
        overlay.resize(400, 300)
        hits = _paint_editor_hits(overlay, window._editor.text())
        chips = [item for item in hits if item.kind == 'horizontal']
        assert chips
        chip = chips[0]
        viewport, gl = _attach_overlay(window, overlay)
        before = window._editor.text()
        expected = before.replace('    sk.constrain(sk.horizontal(L1))\n', '')

        def _rerun():
            ns = execute_kenforma_source(_runnable(window._editor.text()))
            _load_sitting(overlay, ns['part'])

        window._run_now = _rerun
        monkeypatch.setattr(window, '_choose_from_menu', lambda *a, **k: None)
        pos = QPointF(chip.x, chip.y)
        press = _mouse(
            QEvent.Type.MouseButtonPress, pos, Qt.MouseButton.RightButton)
        release = _mouse(
            QEvent.Type.MouseButtonRelease, pos, Qt.MouseButton.RightButton)
        assert viewport.eventFilter(gl, press) is True
        assert viewport.eventFilter(gl, release) is True
        assert viewport.last_menu_relation is not None

        from PyQt6.QtWidgets import QLabel
        from kenforma.ui.sketch_relations import DELETE_RELATION_LABEL

        target = window._menu_target()
        window._adopt_sketch_click(target)
        entries = window._entries_for_target(target)
        menu = QMenu(window)
        actions = {}
        row_choice = []
        window._fill_context_menu(menu, entries, actions, row_choice)
        holders = []
        for action in menu.actions():
            texts = [action.text().replace('&', '')]
            widget = action.defaultWidget()
            if widget is not None:
                texts.extend(child.text() for child in widget.findChildren(QLabel))
            if DELETE_RELATION_LABEL in texts:
                holders.append(action)
        assert holders
        holders[0].trigger()
        assert row_choice
        window._act_on_viewport_entry(row_choice[0], target)
        qapp.processEvents()
        assert window._editor.text() == expected
        window._undo()
        qapp.processEvents()
        assert window._editor.text() == before
        menu.close()
    finally:
        closing(window, destroy=True)
        overlay.deleteLater()


HORIZONTAL_AND_LENGTH = '''\
from kenforma.units import mm
from kenforma.part import Part

part = Part(name='plate')

@part.sketch(part.XY_plane)
def profile(sk):
    A = sk.point(0.0 * mm, 0.0 * mm, name='A')
    B = sk.point(40.0 * mm, 0.0 * mm, name='B')
    L1 = sk.line(A, B, name='L1')
    sk.constrain(sk.horizontal(L1))
    sk.constrain(sk.length(L1) == 40.0 * mm)
    return sk
'''


def test_dimension_right_click_delete_after_chip_select_deletes_the_dimension(
        qapp, tmp_path, monkeypatch):
    from kenforma.units import execute_kenforma_source
    from kenforma.ui.sketch_dimension import dimension_boxes

    _isolate(monkeypatch, tmp_path / 'settings.ini', tmp_path)
    window = _window()
    overlay = SketchOverlay()
    overlay.resize(400, 300)
    try:
        _sit(window, HORIZONTAL_AND_LENGTH)
        ns = execute_kenforma_source(_runnable(HORIZONTAL_AND_LENGTH))
        window._last_part = ns['part']
        window._enter_sketch_select()
        overlay = window._viewport._sketch_overlay() or overlay
        overlay.resize(400, 300)
        hits = _paint_editor_hits(overlay, window._editor.text())
        chips = [item for item in hits if item.kind == 'horizontal']
        assert chips
        chip = chips[0]
        sketch = window._sitting_live_sketch()
        boxes = dimension_boxes(sketch)
        assert boxes
        dim_uv = (
            boxes[0].text_pos[0] / 1000.0,
            boxes[0].text_pos[1] / 1000.0,
        )
        viewport, gl = _attach_overlay(window, overlay)
        before = window._editor.text()
        assert 'sk.constrain(sk.horizontal(L1))' in before
        assert 'sk.length(L1)' in before

        press = _mouse(
            QEvent.Type.MouseButtonPress, QPointF(chip.x, chip.y),
            Qt.MouseButton.LeftButton)
        assert viewport.eventFilter(gl, press) is True
        assert viewport.selected_relation is not None

        monkeypatch.setattr(viewport, '_uv_at_event', lambda event: dim_uv)
        monkeypatch.setattr(window, '_choose_from_menu', lambda *a, **k: None)
        pos = QPointF(300.0, 200.0)
        rpress = _mouse(
            QEvent.Type.MouseButtonPress, pos, Qt.MouseButton.RightButton)
        rrelease = _mouse(
            QEvent.Type.MouseButtonRelease, pos, Qt.MouseButton.RightButton)
        assert viewport.eventFilter(gl, rpress) is True
        assert viewport.eventFilter(gl, rrelease) is True
        assert viewport.last_menu_relation is None

        from kenforma.ui.context_menu import SKETCH_DIMENSION

        target = window._menu_target()
        assert target.kind == SKETCH_DIMENSION
        window._adopt_sketch_click(target)
        assert viewport.selected_relation is None

        _focus_viewport(window, qapp)
        window.keyPressEvent(_delete_key())
        qapp.processEvents()
        after = window._editor.text()
        assert 'sk.constrain(sk.horizontal(L1))' in after
        assert 'sk.length(L1)' not in after
        assert after != before
    finally:
        closing(window, destroy=True)
        overlay.deleteLater()


def test_stale_chip_delete_refuses_without_writing(
        qapp, tmp_path, monkeypatch):
    from kenforma.ui.picking import Refusal
    from kenforma.ui.sketch_relation_delete import MSG_CHANGED

    _isolate(monkeypatch, tmp_path / 'settings.ini', tmp_path)
    window = _window()
    overlay = SketchOverlay()
    overlay.resize(400, 300)
    try:
        _sit(window, HORIZONTAL)
        window._enter_sketch_select()
        overlay = window._viewport._sketch_overlay() or overlay
        overlay.resize(400, 300)
        chip = _chip(
            x=40.0, y=40.0, names=('L1',), kind='horizontal', lineno=3)
        overlay._relation_hits = (chip,)
        viewport, gl = _attach_overlay(window, overlay)
        before = window._editor.text()
        title = window.windowTitle()
        dirty = window._dirty
        ran = []
        window._run_now = lambda: ran.append(True)

        press = _mouse(
            QEvent.Type.MouseButtonPress, QPointF(40.0, 40.0),
            Qt.MouseButton.LeftButton)
        assert viewport.eventFilter(gl, press) is True
        assert viewport.selected_relation is not None

        _focus_viewport(window, qapp)
        window.keyPressEvent(_delete_key())
        qapp.processEvents()
        assert window._editor.text() == before
        assert window._dirty == dirty
        assert window.windowTitle() == title
        assert ran == []
        refusal = Refusal(MSG_CHANGED, 'Run again (F5), then delete it.')
        assert window._statusbar._msg_label.text() == f'✗ {refusal}'
    finally:
        closing(window, destroy=True)
        overlay.deleteLater()


def test_esc_and_empty_click_clear_the_selected_relation(
        qapp, tmp_path, monkeypatch):
    _isolate(monkeypatch, tmp_path / 'settings.ini', tmp_path)
    window = _window()
    try:
        overlay = _sit(window)
        window._enter_sketch_select()
        chip = _chip(x=40.0, y=40.0, names=('L1',), kind='horizontal',
                     lineno=11)
        overlay._relation_hits = (chip,)
        viewport = window._viewport
        gl = viewport._gl_widget
        press = _mouse(
            QEvent.Type.MouseButtonPress, QPointF(40.0, 40.0),
            Qt.MouseButton.LeftButton)
        assert viewport.eventFilter(gl, press) is True
        assert overlay._relation_selected_id == 0
        window.keyPressEvent(QKeyEvent(
            QEvent.Type.KeyPress, Qt.Key.Key_Escape,
            Qt.KeyboardModifier.NoModifier))
        qapp.processEvents()
        assert overlay._relation_selected_id is None
        assert viewport.selected_relation is None

        overlay._relation_hits = (chip,)
        viewport.eventFilter(gl, press)
        assert overlay._relation_selected_id == 0
        empty = _mouse(
            QEvent.Type.MouseButtonPress, QPointF(300.0, 200.0),
            Qt.MouseButton.LeftButton)
        viewport._apply_overlay_left_click_selection(empty)
        assert overlay._relation_selected_id is None
    finally:
        closing(window, destroy=True)


def test_hover_select_filter_do_not_write_source(
        qapp, tmp_path, monkeypatch):
    """Chip hover, chip select, and panel filters leave the editor text."""
    from kenforma.ui.sketch_relations import KIND_DANGLING, list_relations
    from kenforma.units import execute_kenforma_source

    _isolate(monkeypatch, tmp_path / 'settings.ini', tmp_path)
    window = _window()
    try:
        overlay = _sit(window)
        window._enter_sketch_select()
        before = window._editor.text()
        chip = _chip(x=40.0, y=40.0, names=('L1', 'L3'))
        overlay._relation_hits = (chip,)
        viewport = window._viewport
        gl = viewport._gl_widget
        viewport.eventFilter(
            gl, _mouse(QEvent.Type.MouseMove, QPointF(40.0, 40.0)))
        assert window._editor.text() == before
        press = _mouse(
            QEvent.Type.MouseButtonPress, QPointF(40.0, 40.0),
            Qt.MouseButton.LeftButton)
        viewport.eventFilter(gl, press)
        assert window._editor.text() == before
        ns = execute_kenforma_source(_runnable(window._editor.text()))
        sketch = ns['part'].get_feature('profile').params['sketch']
        window._show_relations_panel()
        qapp.processEvents()
        panel = window._relations_panel
        panel.set_scope('All')
        panel.set_rows(list_relations(sketch))
        qapp.processEvents()
        panel.set_type_kind('parallel')
        qapp.processEvents()
        panel.set_status_kind(KIND_DANGLING)
        qapp.processEvents()
        assert window._editor.text() == before
    finally:
        closing(window, destroy=True)


def test_over_defining_chip_keeps_icon_plus_corner_badge(qapp):
    """#3417: warning is a triangle on the icon, not a letter swap."""
    from PyQt6.QtCore import QRectF
    from PyQt6.QtGui import QColor, QImage, QPainter, QPixmap

    from kenforma.ui.icon_ink import SURFACE
    from kenforma.ui.sketch_relations import (
        RELATION_ICONS, paint_relation_chip, relation_icon_key,
    )

    assert relation_icon_key('horizontal') == RELATION_ICONS['horizontal']

    def _paint(*, warning=False, dangling=False, kind='horizontal', letter='H'):
        pm = QPixmap(32, 32)
        pm.fill(QColor(SURFACE))
        painter = QPainter(pm)
        paint_relation_chip(
            painter, QRectF(8, 8, 15, 15),
            kind=kind, letter=letter,
            warning=warning, dangling=dangling)
        painter.end()
        return pm.toImage()

    def _region(image: QImage, box):
        x0, y0, x1, y1 = box
        return tuple(
            image.pixel(x, y)
            for y in range(y0, y1)
            for x in range(x0, x1)
        )

    satisfied = _paint()
    over = _paint(warning=True)
    dangling = _paint(dangling=True)
    letter = _paint(kind='midpoint', letter='M')
    icon_box = (10, 14, 18, 18)
    corner = (20, 8, 24, 13)
    assert _region(satisfied, icon_box) == _region(over, icon_box)
    assert _region(satisfied, icon_box) != _region(letter, icon_box)
    assert _region(satisfied, corner) != _region(over, corner)
    assert _region(over, corner) != _region(dangling, corner)


def test_overlay_passes_dangling_flag_into_chip_paint(
        qapp, tmp_path, monkeypatch):
    """T3: a one-live-operand dangling glyph reaches paint_relation_chip."""
    from kenforma.geometry.sketch_frame import sketch_plane_frame
    from kenforma.ui import sketch_relations as relations_mod

    recorded = []
    real = relations_mod.paint_relation_chip

    def _spy(*args, **kwargs):
        recorded.append(bool(kwargs.get('dangling', False)))
        return real(*args, **kwargs)

    monkeypatch.setattr(relations_mod, 'paint_relation_chip', _spy)
    overlay = SketchOverlay()
    overlay.resize(400, 300)
    try:
        part = _parallel_part()
        feat = _sketch_feature(part, 'profile')
        sketch = feat.params['sketch']
        del sketch._lines['L3']
        overlay.set_camera(_PaintCamera())
        overlay.load_part(part)
        overlay.set_sketch_frame(
            sketch_plane_frame('XY'), 'profile', feature=feat)
        _paint(overlay)
        hits = overlay.relation_hits
        assert hits
        assert any(getattr(hit, 'dangling', False) for hit in hits)
        assert True in recorded
    finally:
        overlay.deleteLater()

