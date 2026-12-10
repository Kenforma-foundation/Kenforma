"""Display-tier datum plane: the real insert, the tree eye, the overlay.

Offscreen. Qt and QScintilla are required because the handler writes
through the real editor. Without them the module skips.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from ._qt import require_editor_qt
from ._qt import release_current_gl_context_after_test  # noqa: F401

require_editor_qt()

from PyQt6.QtCore import QSettings                            # noqa: E402
from PyQt6.QtGui import QImage                               # noqa: E402
from PyQt6.QtWidgets import QApplication, QDialog, QFileDialog, QMessageBox  # noqa: E402

from kenforma.part import Material, Part                     # noqa: E402
from kenforma.ui.datum_plane_emit import insert_datum_plane_line  # noqa: E402
from kenforma.ui.feature_tree import FeatureTreePanel        # noqa: E402
from kenforma.ui.mainwindow import KenformaMainWindow        # noqa: E402
from kenforma.ui.picking import Refusal                      # noqa: E402
from kenforma.ui.gl.viewport import KenformaGLViewport       # noqa: E402
from kenforma.ui.sketch_overlay import SketchOverlay         # noqa: E402
from kenforma.units import UnitSystem, degree, mm            # noqa: E402
from ._ui_window import closing                              # noqa: E402

pytestmark = pytest.mark.display


@pytest.fixture(scope='module')
def qapp():
    yield QApplication.instance() or QApplication([])


@pytest.fixture(autouse=True)
def dialogs(monkeypatch):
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


@pytest.fixture
def window(qapp, tmp_path, monkeypatch):
    settings_file = tmp_path / 'settings.ini'
    projects = tmp_path / 'projects'
    projects.mkdir()
    (projects / '.git').mkdir()

    def _settings(self):
        return QSettings(str(settings_file), QSettings.Format.IniFormat)

    monkeypatch.setattr(KenformaMainWindow, '_settings', _settings)
    home = tmp_path / 'home'
    home.mkdir()
    monkeypatch.setattr(Path, 'home', classmethod(lambda cls: home))
    monkeypatch.delenv('XDG_CACHE_HOME', raising=False)
    monkeypatch.delenv('LOCALAPPDATA', raising=False)
    stored = QSettings(str(settings_file), QSettings.Format.IniFormat)
    stored.setValue('projectsDir', str(projects))
    stored.sync()
    host = KenformaMainWindow()
    yield host
    closing(host)
    host.deleteLater()


def _plane_row(panel, name):
    tree = panel._tree
    for index in range(tree.topLevelItemCount()):
        item = tree.topLevelItem(index)
        if item.text(1) == name:
            return item
    raise AssertionError(f'no plane row {name!r}')


def _feature_row(panel, name):
    from PyQt6.QtCore import Qt

    tree = panel._tree
    for index in range(tree.topLevelItemCount()):
        item = tree.topLevelItem(index)
        data = item.data(0, Qt.ItemDataRole.UserRole)
        if data and data[0] == 'feature' and data[1].name == name:
            return item, data[1]
    raise AssertionError(f'no feature row {name!r}')


class _Camera:
    def __init__(self):
        import numpy as np
        self._pos = np.array((4.0, 4.0, 6.0))
        self.target = np.array((0.0, 0.0, 0.0))
        self.fov = 45.0
        self.distance = 8.0

    def position(self):
        return self._pos


def test_the_handler_writes_one_undoable_edit(window):
    before = window._editor.text()
    window._insert_datum_plane()
    edit = insert_datum_plane_line(before)
    assert not isinstance(edit, Refusal)
    assert window._editor.text() == edit.text
    assert window._editor.isUndoAvailable()
    window._editor.undo()
    assert window._editor.text() == before


def test_assembly_refuses_and_leaves_the_file(window):
    class _Assembly:
        assembly = object()

    before = window._editor.text()
    window._mate_result = _Assembly()
    window._insert_datum_plane()
    assert window._editor.text() == before
    assert window._statusbar._msg_label.text() == (
        '✗ Datum planes belong on a part. Open the part, then place one.'
    )


def test_datum_1_eye_defaults_off_and_toggles(window):
    from kenforma.ui.sketch_overlay import plane_is_visible

    window._insert_datum_plane()
    panel = window._viewport._feature_tree_widget
    assert panel is not None
    item = _plane_row(panel, 'Datum_1')
    eye = panel._tree.itemWidget(item, 2)
    assert eye is not None
    assert not eye.isChecked()
    from PyQt6.QtCore import Qt

    data = item.data(0, Qt.ItemDataRole.UserRole)
    plane = data[1]
    assert not plane_is_visible(plane)
    eye.click()
    assert plane_is_visible(plane)
    eye.click()
    assert not plane_is_visible(plane)


def test_a_wrapped_section_eye_defaults_off(qapp):
    part = Part(units=UnitSystem(length=mm, angle=degree), name='wrap',
                material=Material.aluminum())

    @part.sketch(part.XY_plane, name='profile')
    def profile(sk):
        sk.polyline([
            (0 * mm, 0 * mm), (10 * mm, 0 * mm),
            (10 * mm, 10 * mm), (0 * mm, 10 * mm),
        ])
        return sk

    part.wrap_section(profile(), radius=40 * mm, name='Wrap')
    panel = FeatureTreePanel()
    try:
        panel.load_part(part)
        item, feature = _feature_row(panel, 'Wrap')
        eye = panel._tree.itemWidget(item, 2)
        assert eye is not None
        assert not eye.isChecked()
        assert feature.visible is False
    finally:
        panel.deleteLater()


def _angled_block():
    part = Part(units=UnitSystem(length=mm, angle=degree), name='tilt',
                material=Material.aluminum())
    plane = part.plane_through_axis(part.axis.Z, 30 * degree, name='Datum_1')

    @part.sketch(plane, name='Square')
    def square(sk):
        sk.polyline([
            (0 * mm, 0 * mm), (10 * mm, 0 * mm),
            (10 * mm, 10 * mm), (0 * mm, 10 * mm),
        ])
        return sk

    part.extrude(square(), depth=20 * mm, direction='-Y', name='Block')
    return part


def _undrawn_angled_ellipse():
    """Ellipse on a 30° datum — oriented emit is still circle/polyline."""
    part = Part(units=UnitSystem(length=mm, angle=degree), name='tilt',
                material=Material.aluminum())
    plane = part.plane_through_axis(part.axis.Z, 30 * degree, name='Datum_1')

    @part.sketch(plane, name='Hole')
    def hole(sk):
        sk.ellipse(sk.point(5 * mm, 5 * mm), 4 * mm, 2 * mm)
        return sk

    part.extrude(hole(), depth=20 * mm, direction='-Y', name='Block')
    return part


def test_one_undrawn_notice_widget_after_the_datum_load(qapp):
    from PyQt6.QtWidgets import QLabel, QWidget

    if not isinstance(KenformaGLViewport, type) or not issubclass(
            KenformaGLViewport, QWidget):
        pytest.skip('OpenGL viewport is not a QWidget on this machine')
    part = _undrawn_angled_ellipse()
    view = KenformaGLViewport()
    try:
        view.load_part(part)
        view.load_part(part)
        labels = view.findChildren(QLabel, 'undrawnNotice')
        assert len(labels) == 1
        assert labels[0].text() == (
            "Not drawn: Block (extrude): the viewport can't draw features "
            "on an angled datum plane yet; Export STEP builds the solid"
        )
        assert not labels[0].isHidden()
    finally:
        try:
            view.doneCurrent()
        except Exception:
            pass
        view.deleteLater()


def test_overlay_paint_of_an_angled_extrude_does_not_raise(qapp):
    from PyQt6.QtWidgets import QLabel

    part = _angled_block()
    overlay = SketchOverlay()
    overlay.resize(400, 300)
    overlay.set_camera(_Camera())
    overlay.load_part(part)
    image = QImage(overlay.size(), QImage.Format.Format_ARGB32)
    image.fill(0)
    overlay.render(image)
    assert overlay.findChildren(QLabel, 'undrawnNotice') == []
    overlay.deleteLater()


def _chip_rect(overlay, image):
    from PyQt6.QtGui import QPainter

    painter = QPainter(image)
    try:
        return overlay.constraint_chip_rect(painter)
    finally:
        painter.end()


def test_constraint_chip_moves_below_the_notice_and_stays_put_when_hidden(qapp):
    from PyQt6.QtGui import QPainter
    from PyQt6.QtWidgets import QLabel, QWidget
    from kenforma.solver.config import ConstraintSystemStatus
    from kenforma.ui.sketch_overlay import (
        CONSTRAINT_CHIP_BASELINE, CONSTRAINT_CHIP_X,
    )

    if not isinstance(KenformaGLViewport, type) or not issubclass(
            KenformaGLViewport, QWidget):
        pytest.skip('OpenGL viewport is not a QWidget on this machine')
    view = KenformaGLViewport()
    try:
        view.resize(400, 300)
        view.load_part(_angled_block())
        view._show_undrawn_notice([
            ('Block', 'extrude',
             "the viewport can't draw features on an angled datum plane yet; "
             "Export STEP builds the solid"),
        ])
        overlay = getattr(view, '_overlay', None)
        if overlay is None:
            overlay = SketchOverlay(view)
            view._overlay = overlay
        overlay.resize(400, 300)
        overlay.set_constraint_status(ConstraintSystemStatus.OVERCONSTRAINED)
        label = view.findChild(QLabel, 'undrawnNotice')
        assert label is not None and not label.isHidden()
        image = QImage(overlay.size(), QImage.Format.Format_ARGB32)
        shown = _chip_rect(overlay, image)
        assert shown is not None
        label_box = label.geometry().translated(-overlay.x(), -overlay.y())
        assert not shown.intersects(label_box)
        assert shown.y() >= label_box.bottom() + 4
        label.hide()
        hidden = _chip_rect(overlay, image)
        painter = QPainter(image)
        try:
            painter.setFont(overlay._chip_font())
            ascent = painter.fontMetrics().ascent()
        finally:
            painter.end()
        assert hidden.x() == CONSTRAINT_CHIP_X
        assert hidden.y() == CONSTRAINT_CHIP_BASELINE - ascent
    finally:
        try:
            view.doneCurrent()
        except Exception:
            pass
        view.deleteLater()


def test_notice_misses_the_viewcube_and_caps_its_lines(qapp):
    from PyQt6.QtCore import Qt
    from PyQt6.QtWidgets import QLabel, QWidget
    from kenforma.ui.gl.viewport import UNDRAWN_NOTICE_MAX_LINES
    from kenforma.ui.viewcube import screen_rect

    if not isinstance(KenformaGLViewport, type) or not issubclass(
            KenformaGLViewport, QWidget):
        pytest.skip('OpenGL viewport is not a QWidget on this machine')
    view = KenformaGLViewport()
    try:
        view.resize(400, 300)
        view._show_undrawn_notice([
            ('Block', 'extrude',
             "the viewport can't draw features on an angled datum plane yet; "
             "Export STEP builds the solid"),
            ('Boss2', 'extrude', 'second'),
            ('Boss3', 'extrude', 'third'),
            ('Boss4', 'extrude', 'fourth'),
            ('Boss5', 'extrude', 'fifth'),
        ])
        label = view.findChild(QLabel, 'undrawnNotice')
        assert label is not None
        assert label.testAttribute(
            Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        lines = label.text().split('\n')
        assert len(lines) <= UNDRAWN_NOTICE_MAX_LINES
        assert lines[-1] == '… and 3 more'
        cube = screen_rect(400, 300)
        geo = label.geometry()
        assert geo.right() < cube.x
        assert geo.x() >= 0
        assert not (
            geo.x() < cube.x + cube.w and geo.right() >= cube.x
            and geo.y() < cube.y + cube.h and geo.bottom() >= cube.y
        )
    finally:
        try:
            view.doneCurrent()
        except Exception:
            pass
        view.deleteLater()


def test_press_on_the_notice_reaches_the_viewport(qapp):
    from PyQt6.QtCore import QPoint, Qt
    from PyQt6.QtTest import QTest
    from PyQt6.QtWidgets import QLabel, QWidget

    if not isinstance(KenformaGLViewport, type) or not issubclass(
            KenformaGLViewport, QWidget):
        pytest.skip('OpenGL viewport is not a QWidget on this machine')
    view = KenformaGLViewport()
    picked = []

    def _pick(x, y):
        picked.append((x, y))

        class _Result:
            instance_index = -1

        return _Result()

    view.emit_face_pick = _pick
    view.set_selected_instance = lambda index: None
    try:
        view.resize(400, 300)
        view.load_part(_angled_block())
        view._show_undrawn_notice([
            ('Block', 'extrude',
             "the viewport can't draw features on an angled datum plane yet; "
             "Export STEP builds the solid"),
        ])
        label = view.findChild(QLabel, 'undrawnNotice')
        assert label is not None and label.geometry().contains(10, 10)
        view.show()
        qapp.processEvents()
        window = view.window()
        spot = view.mapTo(window, QPoint(10, 10))
        QTest.mousePress(
            window, Qt.MouseButton.MiddleButton,
            Qt.KeyboardModifier.NoModifier, spot)
        assert view._camera_drag == 'orbit'
        QTest.mouseRelease(
            window, Qt.MouseButton.MiddleButton,
            Qt.KeyboardModifier.NoModifier, spot)
        QTest.mouseClick(
            window, Qt.MouseButton.LeftButton,
            Qt.KeyboardModifier.NoModifier, spot)
        assert picked == [(10, 10)]
    finally:
        try:
            view.doneCurrent()
        except Exception:
            pass
        view.hide()
        view.deleteLater()
