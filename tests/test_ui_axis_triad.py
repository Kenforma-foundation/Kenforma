"""
tests/test_ui_axis_triad.py
===========================
Axis triad widget, viewport placement, and the View menu toggle.

Offscreen. The pure projection tests live in ``tests/test_axis_triad.py``
and do not construct a QApplication.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from ._qt import require_qt

require_qt()

from PyQt6.QtCore import QPoint, QRect, Qt                 # noqa: E402
from PyQt6.QtGui import QColor, QImage, QPainter           # noqa: E402
from PyQt6.QtWidgets import QApplication, QWidget          # noqa: E402

from kenforma.ui.axis_triad import (                       # noqa: E402
    AXIS_TRIAD_MENU_LABEL,
    AXIS_TRIAD_VISIBLE_KEY,
    AxisTriadWidget,
)
from kenforma.ui.gl.camera import OrbitCamera              # noqa: E402
from kenforma.ui.viewcube import (                        # noqa: E402
    NAMED_VIEWS, intercepts, screen_rect,
)
from kenforma.ui.viewport import KenformaViewport          # noqa: E402
from ._ui_window import closing, without_gl                # noqa: E402

pytestmark = pytest.mark.display


@pytest.fixture(scope='module')
def qapp():
    yield QApplication.instance() or QApplication([])


@pytest.fixture
def viewport(qapp):
    with without_gl():
        widget = KenformaViewport()
    widget.resize(1000, 800)
    widget.show()
    qapp.processEvents()
    yield widget
    closing(widget, destroy=True)


class _GL(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self._camera = OrbitCamera()
        self._camera.azimuth = 0.0
        self._camera.elevation = 0.0


class _PressGL(QWidget):
    """Stand-in for the GL view. Records that a press arrived."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self._camera = OrbitCamera()
        self.presses = 0

    def mousePressEvent(self, event):
        self.presses += 1
        event.accept()


class _Host(QWidget):
    def __init__(self):
        super().__init__()
        self._gl_widget = _GL(self)


def _render(widget, dpr: float) -> QImage:
    logical_w = max(1, widget.width())
    logical_h = max(1, widget.height())
    image = QImage(
        int(logical_w * dpr),
        int(logical_h * dpr),
        QImage.Format.Format_ARGB32,
    )
    image.setDevicePixelRatio(dpr)
    image.fill(QColor('#181825'))
    painter = QPainter(image)
    widget.render(painter)
    painter.end()
    return image


def _band(image: QImage, dpr: float, logical_w: int, logical_h: int,
          x_sign: float, channel: str):
    """The shaft band, past the viewer-label ring and short of the tip letter."""
    cx = logical_w * 0.5
    cy = logical_h * 0.5
    if x_sign > 0:
        x0 = int((cx + logical_w * 0.16) * dpr)
        x1 = int((cx + logical_w * 0.30) * dpr)
    else:
        x0 = int((cx - logical_w * 0.30) * dpr)
        x1 = int((cx - logical_w * 0.16) * dpr)
    y0 = int((cy - logical_h * 0.10) * dpr)
    y1 = int((cy + logical_h * 0.10) * dpr)
    best = None
    pick = {'red': lambda color: color.red(),
            'green': lambda color: color.green(),
            'blue': lambda color: color.blue()}[channel]
    for y in range(max(0, y0), min(image.height(), max(y0 + 1, y1))):
        for x in range(max(0, x0), min(image.width(), max(x0 + 1, x1))):
            color = image.pixelColor(x, y)
            if best is None or pick(color) > pick(best):
                best = color
    return best


def _near_red(color) -> bool:
    return (
        color is not None
        and color.red() > 140
        and color.red() > color.green() + 40
        and color.red() > color.blue() + 40
    )


def _near_green(color) -> bool:
    return (
        color is not None
        and color.green() > 140
        and color.green() > color.red() + 40
        and color.green() > color.blue() + 40
    )


def _near_blue(color) -> bool:
    return (
        color is not None
        and color.blue() > 140
        and color.blue() > color.red() + 40
        and color.blue() > color.green() + 20
    )


class TestPaint:
    @pytest.mark.parametrize('dpr', [1.0, 2.0])
    def test_front_paints_red_along_plus_x(self, qapp, dpr):
        host = _Host()
        triad = AxisTriadWidget(host, viewport=host)
        try:
            triad.resize(56, 56)
            triad.show()
            qapp.processEvents()
            # Named Front looks along +Y: +X is screen right.
            azimuth, elevation = NAMED_VIEWS['front']
            host._gl_widget._camera.azimuth = azimuth
            host._gl_widget._camera.elevation = elevation
            image = _render(triad, dpr)
            sample = _band(
                image, dpr, triad.width(), triad.height(), 1.0, 'red')
            assert _near_red(sample)
            # +90° azimuth is Left. Screen-right is −Y, so +Y is left.
            host._gl_widget._camera.azimuth = 90.0
            host._gl_widget._camera.elevation = 0.0
            turned = _render(triad, dpr)
            assert _near_green(_band(
                turned, dpr, triad.width(), triad.height(), -1.0, 'green'))
        finally:
            closing(host, destroy=True)


class TestOnTheViewport:
    def test_it_sits_at_the_cube_corner_and_ignores_the_mouse(self, viewport):
        overlay = viewport.findChild(QWidget, 'viewportOverlay')
        triad = viewport.findChild(QWidget, 'axisTriad')
        cube = overlay.tool('viewCube')
        assert triad is not None and cube is not None
        assert overlay.tool('axisTriad') is None
        assert triad.parentWidget() is viewport
        assert triad.isVisible()
        assert triad.testAttribute(
            Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        assert triad.testAttribute(Qt.WidgetAttribute.WA_AlwaysStackOnTop)
        assert triad.focusPolicy() == Qt.FocusPolicy.NoFocus
        cube_at = cube.mapTo(viewport, QPoint(0, 0))
        cube_box = QRect(cube_at, cube.size())
        assert not triad.geometry().intersects(cube_box)
        cube_rect = screen_rect(float(overlay.width()), float(overlay.height()))
        top_left = overlay.mapFrom(viewport, triad.geometry().topLeft())
        for i in range(5):
            for j in range(5):
                x = top_left.x() + (i + 0.5) * triad.width() / 5.0
                y = top_left.y() + (j + 0.5) * triad.height() / 5.0
                assert intercepts(x, y, cube_rect) is False
                assert overlay.claims(x, y) is False
        assert triad.x() + triad.width() == cube_at.x()
        assert triad.y() == cube_at.y() + cube.height()

    def test_a_press_in_the_triad_square_reaches_the_view(self, qapp, viewport):
        """The triad square is not a dead zone for the 3D view.

        At 26f01bf4 the triad's rect joined the overlay mask, so
        ``childAt`` here was the overlay and a press never reached the
        view underneath.
        """
        gl = _PressGL()
        viewport._stack.addWidget(gl)
        viewport._stack.setCurrentWidget(gl)
        viewport._gl_widget = gl
        viewport._place_viewcube()
        qapp.processEvents()
        triad = viewport.findChild(QWidget, 'axisTriad')
        overlay = viewport.findChild(QWidget, 'viewportOverlay')
        assert triad.isVisible()
        centre = triad.mapTo(viewport, triad.rect().center())
        hit = viewport.childAt(centre)
        assert hit is not None
        assert hit is not overlay
        assert not overlay.isAncestorOf(hit)
        assert hit is gl or gl.isAncestorOf(hit)
        from PyQt6.QtTest import QTest
        window = viewport.window().windowHandle()
        point = window.mapFromGlobal(viewport.mapToGlobal(centre))
        QTest.mousePress(
            window, Qt.MouseButton.LeftButton,
            Qt.KeyboardModifier.NoModifier, point)
        qapp.processEvents()
        assert gl.presses >= 1
        QTest.mouseRelease(
            window, Qt.MouseButton.LeftButton,
            Qt.KeyboardModifier.NoModifier, point)

    def test_a_camera_change_repaints_it(self, qapp, monkeypatch):
        from kenforma.ui import axis_triad as triad_mod

        real = triad_mod.AxisTriadWidget

        class Spy(real):
            updates = 0

            def update(self, *args, **kwargs):
                type(self).updates += 1
                super().update(*args, **kwargs)

        monkeypatch.setattr(triad_mod, 'AxisTriadWidget', Spy)
        with without_gl():
            widget = KenformaViewport()
        widget.resize(1000, 800)
        widget.show()
        qapp.processEvents()
        before = Spy.updates
        widget._refresh_viewcube()
        assert Spy.updates > before
        closing(widget, destroy=True)

    def test_viewcube_off_keeps_the_triad_hidden(self, qapp, monkeypatch):
        monkeypatch.setattr('kenforma.ui.safe_camera.VIEWCUBE_V1', False)
        with without_gl():
            widget = KenformaViewport()
        widget.resize(1000, 800)
        widget.show()
        qapp.processEvents()
        triad = widget.findChild(QWidget, 'axisTriad')
        cube = widget.findChild(QWidget, 'viewCube')
        assert triad is not None
        assert triad.isHidden()
        assert not cube.isVisible()
        widget.set_axis_triad_visible(True)
        assert triad.isHidden()
        closing(widget, destroy=True)


def _isolate(monkeypatch, settings_file, tmp_path):
    from PyQt6.QtCore import QSettings
    from PyQt6.QtWidgets import QDialog, QFileDialog, QMessageBox

    from kenforma.ui.mainwindow import KenformaMainWindow

    def _settings(self):
        return QSettings(str(settings_file), QSettings.Format.IniFormat)

    monkeypatch.setattr(KenformaMainWindow, '_settings', _settings)
    home = tmp_path / 'home'
    home.mkdir(exist_ok=True)
    monkeypatch.setattr(Path, 'home', classmethod(lambda cls: home))
    monkeypatch.delenv('XDG_CACHE_HOME', raising=False)
    monkeypatch.delenv('LOCALAPPDATA', raising=False)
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


def _open_window(qapp, settings_file, projects):
    from PyQt6.QtCore import QSettings

    from kenforma.ui.mainwindow import KenformaMainWindow

    stored = QSettings(str(settings_file), QSettings.Format.IniFormat)
    if not stored.contains('projectsDir'):
        stored.setValue('projectsDir', str(projects))
        stored.sync()
    with without_gl():
        window = KenformaMainWindow()
    window.show()
    qapp.processEvents()
    return window


class TestViewMenu:
    def test_toggle_round_trip_persists(self, qapp, tmp_path, monkeypatch):
        from ._qt import require_editor_qt

        require_editor_qt(allow_module_level=False)
        settings_file = tmp_path / 'settings.ini'
        projects = tmp_path / 'projects'
        projects.mkdir()
        (projects / '.git').mkdir()
        _isolate(monkeypatch, settings_file, tmp_path)

        window = _open_window(qapp, settings_file, projects)
        try:
            action = window._axis_triad_action
            view = next(
                item.menu() for item in window.menuBar().actions()
                if item.text().replace('&', '') == 'View')
            assert action in view.actions()
            assert action.text() == 'Show Axis &Triad'
            assert action.text() == AXIS_TRIAD_MENU_LABEL
            assert action.isChecked()
            assert action.shortcut().isEmpty()
            from PyQt6.QtCore import QSettings
            stored = QSettings(str(settings_file), QSettings.Format.IniFormat)
            assert stored.contains(AXIS_TRIAD_VISIBLE_KEY) is False
            triad = window._viewport.findChild(QWidget, 'axisTriad')
            assert triad is not None
            assert triad.isVisible()

            action.setChecked(False)
            qapp.processEvents()
            assert triad.isHidden()
            assert not triad.isVisible()
        finally:
            closing(window, destroy=True)
            qapp.processEvents()

        reopened = _open_window(qapp, settings_file, projects)
        try:
            action = reopened._axis_triad_action
            triad = reopened._viewport.findChild(QWidget, 'axisTriad')
            assert action.isChecked() is False
            assert triad.isHidden()
            action.setChecked(True)
            qapp.processEvents()
            assert triad.isVisible()
        finally:
            closing(reopened, destroy=True)
            qapp.processEvents()

        again = _open_window(qapp, settings_file, projects)
        try:
            assert again._axis_triad_action.isChecked()
            triad = again._viewport.findChild(QWidget, 'axisTriad')
            assert triad.isVisible()
            from PyQt6.QtCore import QSettings
            stored = QSettings(str(settings_file), QSettings.Format.IniFormat)
            raw = stored.value(AXIS_TRIAD_VISIBLE_KEY)
            assert str(raw).lower() in ('true', '1')
        finally:
            closing(again, destroy=True)
            qapp.processEvents()
