"""
tests/test_ui_triad.py
======================
Offscreen Move: the triad, hover, Esc, the readout, digits, one undo,
and the part-solid refusal.

No OpenGL context. The picture is the logical-pixel primitives painted
with QPainter, the same pixels hit testing uses.
"""

from __future__ import annotations

import os

import numpy as np


os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest

from ._qt import require_editor_qt

require_editor_qt()

from PyQt6.QtCore import QEvent, QPointF, Qt  # noqa: E402
from PyQt6.QtGui import (  # noqa: E402
    QColor,
    QKeySequence,
    QMouseEvent,
    QPainter,
    QPixmap,
    QShortcut,
)
from PyQt6.QtTest import QTest  # noqa: E402
from PyQt6.QtWidgets import QApplication, QWidget  # noqa: E402

from ._ui_window import closing  # noqa: E402
from kenforma.ui.editor import KenformaEditor  # noqa: E402
from kenforma.ui.gl.camera import screen_up  # noqa: E402
from kenforma.ui.gl.triad_draw import (  # noqa: E402
    COLOR,
    TriadPrimitive,
    screen_primitives,
)
from kenforma.ui.context_menu import INSTANCE, Target  # noqa: E402
from kenforma.ui.mainwindow import KenformaMainWindow  # noqa: E402
from kenforma.ui.triad_commit import (  # noqa: E402
    BODY_MOVED,
    MOVE_CANCELLED,
    MOVE_START,
    ROLLBACK_REFUSAL,
    SELECT_COMPONENT,
    SKETCH_SITTING_REFUSAL,
)
from kenforma.ui.triad_input import (  # noqa: E402
    begin_move,
    cancel_move,
    commit_active,
)
from kenforma.ui.triad_math import readout  # noqa: E402
from kenforma.ui.viewport import KenformaViewport  # noqa: E402

pytestmark = pytest.mark.display

_SOURCE = (
    "from kenforma.units import UnitSystem, mm\n"
    "from kenforma.assembly import Assembly\n"
    "units = UnitSystem('mm', 'degree')\n"
    "asm = Assembly(name='t', units=units, base_path='.')\n"
    "bracket = asm.insert('a.kenforma', name='bracket')\n"
    "bracket.translate(10 * mm, 0 * mm, 0 * mm)\n"
)


class _Instance:
    def __init__(self):
        self.name = "bracket"
        self.transform = [
            [1, 0, 0, 0.01],
            [0, 1, 0, 0.0],
            [0, 0, 1, 0.0],
            [0, 0, 0, 1],
        ]


class _Assembly:
    mates = ()


class _Host:
    def __init__(self):
        self._triad_session = None

    def update(self):
        return None


def _primitives(session):
    return screen_primitives(
        origin=session.origin,
        eye=(1.2, -1.8, 1.0),
        target=(0.0, 0.0, 0.0),
        fov_deg=45.0,
        width=800.0,
        height=600.0,
        up=(0.0, 0.0, 1.0),
        hover=session.hover,
    )


def _paint(primitives, path: str) -> None:
    image = QPixmap(800, 600)
    image.fill(QColor("#1e1e2e"))
    painter = QPainter(image)
    for item in primitives:
        color = QColor.fromRgbF(*item.color[:3])
        painter.setPen(color)
        points = item.screen
        if item.kind == "arrow" and len(points) >= 2:
            painter.drawLine(QPointF(*points[0]), QPointF(*points[1]))
        else:
            for a, b in zip(points, points[1:] + points[:1]):
                painter.drawLine(QPointF(*a), QPointF(*b))
    painter.end()
    image.save(path)


_LIVE = []


def _editor(text: str) -> KenformaEditor:
    """Keep the widget alive for the process.

    Destroying a QScintilla editor after the projection module has been
    used segfaults this offscreen build. The widget stays parented to
    the application until the process exits.
    """
    editor = KenformaEditor()
    editor.setText(text)
    _LIVE.append(editor)
    return editor


@pytest.fixture(scope="module")
def qapp():
    yield QApplication.instance() or QApplication([])


def test_move_on_a_component_shows_the_triad(qapp, tmp_path):
    host = _Host()
    status = begin_move(host, assembly=_Assembly(), instance=_Instance())
    assert host._triad_session is not None
    assert host._triad_session.active is True
    primitives = _primitives(host._triad_session)
    assert [item.key for item in primitives if item.hittable]
    shot = tmp_path / "triad.png"
    _paint(primitives, str(shot))
    assert shot.is_file() and shot.stat().st_size > 0
    assert status == MOVE_START


def test_hover_and_a_hidden_handle_does_not_drag():
    host = _Host()
    begin_move(host, assembly=_Assembly(), instance=_Instance())
    session = host._triad_session
    primitives = _primitives(session)
    # Arrow tips are unique. The shared origin pixel is not.
    visible = next(
        item
        for item in primitives
        if item.hittable and item.kind == "arrow" and len(item.screen) >= 2
    )
    x, y = visible.screen[1]
    session.hover_at(primitives, x, y)
    assert session.hover == visible.key
    session.clear_hover()
    assert session.hover is None
    hidden = TriadPrimitive(
        key="x",
        kind="arrow",
        hittable=False,
        screen=((0.0, 0.0), (40.0, 0.0)),
        color=COLOR["x"],
        anchor=(0.0, 0.0, 0.0),
    )
    assert session.press([hidden], 0.0, 0.0, (0, 0, 1), (0, 0, -1)) is False


class _GL(QWidget):
    """The 3D view the viewport filters. Counts keys that get through."""

    def __init__(self):
        super().__init__()
        self.resize(320, 240)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self._triad_session = None
        self.updates = 0
        self.keys = []

    def update(self):  # noqa: D102
        self.updates += 1
        super().update()

    def keyPressEvent(self, event):  # noqa: N802
        self.keys.append(event.text())


def _require_active(handle):
    """Fail, rather than skip, when the window never becomes active."""
    handle.show()
    handle.raise_()
    handle.activateWindow()
    if not QTest.qWaitForWindowActive(handle, 3000):
        pytest.fail("window not active (screen locked or WM slow)")


def _viewport(qapp):
    viewport = KenformaViewport()
    gl = _GL()
    viewport._gl_widget = gl
    viewport._watch_for_context_menu(gl)
    viewport.show()
    gl.show()
    gl.setFocus()
    qapp.processEvents()
    _LIVE.append(viewport)
    _LIVE.append(gl)
    return viewport, gl


@pytest.mark.xdist_group("real_display_focus")
def test_digits_through_the_filter_do_not_open_the_palette(qapp):
    viewport, gl = _viewport(qapp)
    _require_active(gl)
    begin_move(gl, assembly=_Assembly(), instance=_Instance())
    opened = []
    QShortcut(QKeySequence("S"), gl, lambda: opened.append("S"))
    QTest.keyClick(gl, Qt.Key.Key_1)
    QTest.keyClick(gl, Qt.Key.Key_2)
    qapp.processEvents()
    session = gl._triad_session
    assert session.status == readout("x", 12.0) == "Move X: 12.0 mm"
    assert opened == []
    assert "1" not in gl.keys and "2" not in gl.keys


@pytest.mark.xdist_group("real_display_focus")
def test_escape_through_the_filter_cancels_and_repaints(qapp):
    viewport, gl = _viewport(qapp)
    editor = _editor(_SOURCE)
    before = editor.text()
    begin_move(gl, assembly=_Assembly(), instance=_Instance())
    gl._triad_session.handle = "x"
    gl._triad_session.translate_mm = (12.0, 0.0, 0.0)
    messages = []
    viewport.status_message.connect(messages.append)
    before_updates = gl.updates
    QTest.keyClick(gl, Qt.Key.Key_Escape)
    qapp.processEvents()
    assert messages == [MOVE_CANCELLED]
    assert messages == ["Move cancelled."]
    assert gl._triad_session is None
    assert editor.text() == before
    assert gl.updates > before_updates


@pytest.mark.xdist_group("real_display_focus")
def test_enter_through_the_filter_is_one_undo(qapp):
    viewport, gl = _viewport(qapp)
    editor = _editor(_SOURCE)
    before = editor.text()
    begin_move(gl, assembly=_Assembly(), instance=_Instance())
    commits = []

    def _commit():
        commits.append("commit")
        commit_active(
            gl, editor.text(), editor, assembly=_Assembly(), auto_run=False, run_now=lambda: None
        )

    viewport.triad_commit_requested.connect(_commit)
    QTest.keyClick(gl, Qt.Key.Key_1)
    QTest.keyClick(gl, Qt.Key.Key_2)
    QTest.keyClick(gl, Qt.Key.Key_Return)
    qapp.processEvents()
    assert commits == ["commit"]
    assert "22.0 * mm" in editor.text()
    editor.show()
    editor.setFocus()
    qapp.processEvents()
    QTest.keyClick(editor, Qt.Key.Key_Z, Qt.KeyboardModifier.ControlModifier)
    qapp.processEvents()
    assert editor.text() == before


_PART_SOURCE = (
    "from kenforma.units import UnitSystem, mm, degree\n"
    "from kenforma.part import Part\n"
    "units = UnitSystem('mm', 'degree')\n"
    "part = Part(name='block', units=units)\n"
    "\n"
    "@part.sketch(part.XY_plane)\n"
    "def profile(sk):\n"
    '    sk.rect(20 * mm, 10 * mm, name="outline")\n'
    "    return sk\n"
    "\n"
    "Boss = part.extrude(profile, depth=5 * mm)\n"
)


class _Part:
    def __init__(self, tx=0.0):
        self.name = "part"
        self._pose = [
            [1.0, 0.0, 0.0, tx],
            [0.0, 1.0, 0.0, 0.0],
            [0.0, 0.0, 1.0, 0.0],
            [0.0, 0.0, 0.0, 1.0],
        ]
        self.rollback_index = None


class _SourceUndo:
    def __init__(self):
        self._undo = []
        self._redo = []

    def push(self, label, before, after):
        command = type(
            "C",
            (),
            {
                "label": label,
                "before": before,
                "after": after,
            },
        )()
        self._undo.append(command)
        self._redo.clear()

    def peek_undo(self):
        return self._undo[-1] if self._undo else None

    def peek_redo(self):
        return self._redo[-1] if self._redo else None

    def undo(self):
        if not self._undo:
            return None
        command = self._undo.pop()
        self._redo.append(command)
        return command

    def redo(self):
        if not self._redo:
            return None
        command = self._redo.pop()
        self._undo.append(command)
        return command


def test_body_drag_preview_does_not_write_source(qapp):
    from kenforma.color import ColorRegistry
    from kenforma.part import Material, Part
    from kenforma.ui.gl.viewport import KenformaGLViewport
    from kenforma.units import UnitSystem, degree, mm

    editor = _editor(_PART_SOURCE)
    before = editor.text()
    part = Part(
        name="block",
        units=UnitSystem(length=mm, angle=degree),
        material=Material.aluminum(),
        registry=ColorRegistry(),
    )
    original = np.array(part._pose, copy=True)
    host = _Host()
    begin_move(host, assembly=None, instance=None, part=part)
    host._triad_session.handle = "x"
    host._triad_session.translate_mm = (12.0, 0.0, 0.0)
    assert editor.text() == before
    np.testing.assert_array_equal(part._pose, original)
    view = KenformaGLViewport.__new__(KenformaGLViewport)
    view._part_ref = part
    view._triad_session = host._triad_session
    inv = KenformaGLViewport._part_pose_inverse(view)
    assert not np.allclose(inv, np.eye(4, dtype=np.float32), atol=1e-4)


def test_noop_body_drag_commits_nothing(qapp):
    editor = _editor(_PART_SOURCE)
    before = editor.text()
    host = _Host()
    begin_move(host, assembly=None, instance=None, part=_Part())
    stack = _SourceUndo()
    calls = []
    real = editor.replace_spans

    def _count(edits, **kwargs):
        calls.append(list(edits))
        return real(edits, **kwargs)

    editor.replace_spans = _count
    status = commit_active(host, editor.text(), editor, auto_run=True, source_undo=stack)
    assert status is None
    assert calls == []
    assert editor.text() == before
    assert stack.peek_undo() is None
    assert host._triad_session is None


def test_ctrl_k_move_on_a_part_starts(qapp):
    editor = _editor(_PART_SOURCE)
    before = editor.text()
    host = _Host()
    message = begin_move(host, assembly=None, instance=None, part=_Part())
    assert message == MOVE_START
    assert message == ("Move. Drag a handle or type a number. Enter commits. Esc cancels.")
    assert host._triad_session is not None
    assert host._triad_session.kind == "body"
    assert host._triad_session.name == ""
    assert host._triad_session.origin == (0.0, 0.0, 0.0)
    assert editor.text() == before
    assert COLOR["z"][2] > 0.5


class _PlusXCam:
    """Eye on +Y so world +X is +screen x. Same pose as test_triad_drag."""

    def __init__(self):
        self.target = np.array([0.0, 0.0, 0.0], dtype=float)
        self.fov = 45.0
        self._eye = np.array([0.0, 2.0, 0.0], dtype=float)

    def position(self):
        return self._eye

    def derived_up(self):
        return (0.0, 0.0, -1.0)


class _IsoCam:
    """Iso eye so the Z ring is not edge-on. Same pose as ``_primitives``."""

    def __init__(self):
        self.target = np.array([0.0, 0.0, 0.0], dtype=float)
        self.fov = 45.0
        self._eye = np.array([1.2, -1.8, 1.0], dtype=float)

    def position(self):
        return self._eye

    def derived_up(self):
        return (0.0, 0.0, 1.0)


def _mouse(kind, x, y, button, buttons):
    pos = QPointF(float(x), float(y))
    return QMouseEvent(
        kind, pos, pos, button, buttons, Qt.KeyboardModifier.NoModifier)


def _host_primitives(gl, session):
    return screen_primitives(
        origin=session.origin,
        eye=gl._camera.position(),
        target=gl._camera.target,
        fov_deg=gl._camera.fov,
        width=float(gl.width()),
        height=float(gl.height()),
        up=screen_up(gl._camera),
        dpr=1.0,
    )


def _drag_handle(viewport, gl, press, drop):
    press_x, press_y = press
    drop_x, drop_y = drop
    assert viewport.eventFilter(
        gl,
        _mouse(
            QEvent.Type.MouseButtonPress,
            press_x, press_y,
            Qt.MouseButton.LeftButton,
            Qt.MouseButton.LeftButton,
        ),
    ) is True
    viewport.eventFilter(
        gl,
        _mouse(
            QEvent.Type.MouseMove,
            drop_x, drop_y,
            Qt.MouseButton.NoButton,
            Qt.MouseButton.LeftButton,
        ),
    )
    viewport.eventFilter(
        gl,
        _mouse(
            QEvent.Type.MouseButtonRelease,
            drop_x, drop_y,
            Qt.MouseButton.LeftButton,
            Qt.MouseButton.NoButton,
        ),
    )


def _body_window(qapp, camera):
    """Real main window, camera-bearing host, body session ready."""
    window = KenformaMainWindow()
    window._dirty = False
    window._last_part = _Part()
    window._source_undo = _SourceUndo()
    window._run_now = lambda: None
    window._editor.setText(_PART_SOURCE)
    gl = _GL()
    gl.resize(800, 600)
    gl._camera = camera
    viewport = window._viewport
    viewport._gl_widget = gl
    viewport._watch_for_context_menu(gl)
    _LIVE.append(window)
    _LIVE.append(gl)
    window.show()
    gl.show()
    gl.setFocus()
    qapp.processEvents()
    return window, viewport, gl


def _spy_commit_active(monkeypatch):
    import kenforma.ui.triad_input as triad_input

    calls = []
    real = triad_input.commit_active

    def spy(*args, **kwargs):
        calls.append((args, kwargs))
        return real(*args, **kwargs)

    monkeypatch.setattr(triad_input, "commit_active", spy)
    return calls


def _enter_writes_set_pose_and_one_undo(
        window, gl, qapp, monkeypatch, before, pose_line):
    """Enter through the window slot; one Ctrl+Z restores the buffer."""
    calls = _spy_commit_active(monkeypatch)
    receivers = window._viewport.receivers(
        window._viewport.triad_commit_requested)
    assert receivers >= 1
    QTest.keyClick(gl, Qt.Key.Key_Return)
    qapp.processEvents()
    assert calls, "triad_commit_requested did not reach commit_active"
    _args, kwargs = calls[0]
    assert kwargs.get("source_undo") is window._source_undo
    assert pose_line in window._editor.text()
    window._undo_from_keyboard()
    qapp.processEvents()
    assert window._editor.text() == before


@pytest.mark.xdist_group("real_display_focus")
def test_body_handle_drag_writes_set_pose_and_one_undo(qapp, monkeypatch):
    """Press the X arrow, drag, Enter. Source + one undo. Not a poked mm."""
    window, viewport, gl = _body_window(qapp, _PlusXCam())
    try:
        before = window._editor.text()
        window._begin_triad(None)
        session = gl._triad_session
        assert session is not None
        assert session.kind == "body"
        primitives = _host_primitives(gl, session)
        arrow = next(
            item for item in primitives
            if item.key == "x" and item.hittable and len(item.screen) >= 2
        )
        start, tip = arrow.screen
        direction = np.array((tip[0] - start[0], tip[1] - start[1]), dtype=float)
        direction /= np.linalg.norm(direction)
        press = (float(tip[0]), float(tip[1]))
        drop = (press[0] + direction[0] * 80.0, press[1] + direction[1] * 80.0)
        _drag_handle(viewport, gl, press, drop)
        assert session.handle == "x"
        assert abs(session.translate_mm[0]) >= 1.0
        assert session.translate_mm[1] == 0.0
        assert session.translate_mm[2] == 0.0
        dx = session.translate_mm[0]
        from kenforma.ui.dimension_drag import format_magnitude
        pose_line = (
            f"part.set_pose({format_magnitude(dx)} * mm, 0.0 * mm, 0.0 * mm, "
            "0.0 * degree, 0.0 * degree, 0.0 * degree)"
        )
        _enter_writes_set_pose_and_one_undo(
            window, gl, qapp, monkeypatch, before, pose_line)
    finally:
        closing(window, destroy=True)


@pytest.mark.xdist_group("real_display_focus")
def test_body_ring_drag_writes_set_pose_and_one_undo(qapp, monkeypatch):
    """Press the Z ring, drag, Enter. Source + one undo. Not a poked deg."""
    window, viewport, gl = _body_window(qapp, _IsoCam())
    try:
        before = window._editor.text()
        window._begin_triad(None)
        session = gl._triad_session
        assert session is not None
        assert session.kind == "body"
        primitives = _host_primitives(gl, session)
        ring = next(
            item for item in primitives
            if item.key == "rz" and item.hittable
        )
        samples = [point for point in ring.screen if point is not None]
        assert len(samples) >= 2
        start, nxt = samples[0], samples[1]
        direction = np.array((nxt[0] - start[0], nxt[1] - start[1]), dtype=float)
        length = np.linalg.norm(direction)
        assert length > 1e-6
        direction /= length
        press = (float(start[0]), float(start[1]))
        drop = (press[0] + direction[0] * 80.0, press[1] + direction[1] * 80.0)
        _drag_handle(viewport, gl, press, drop)
        assert session.handle == "rz"
        assert abs(session.rotate_deg) >= 1.0
        rz = session.rotate_deg
        from kenforma.ui.dimension_drag import format_magnitude
        pose_line = (
            f"part.set_pose(0.0 * mm, 0.0 * mm, 0.0 * mm, "
            f"0.0 * degree, 0.0 * degree, {format_magnitude(rz)} * degree)"
        )
        _enter_writes_set_pose_and_one_undo(
            window, gl, qapp, monkeypatch, before, pose_line)
    finally:
        closing(window, destroy=True)


def test_enter_writes_part_set_pose_and_status_moved(qapp):
    editor = _editor(_PART_SOURCE)
    host = _Host()
    begin_move(host, assembly=None, instance=None, part=_Part())
    host._triad_session.handle = "x"
    host._triad_session.translate_mm = (12.0, 0.0, 0.0)
    stack = _SourceUndo()
    calls = []
    real = editor.replace_spans

    def _count(edits, **kwargs):
        calls.append(list(edits))
        return real(edits, **kwargs)

    editor.replace_spans = _count
    status = commit_active(host, editor.text(), editor, auto_run=True, source_undo=stack)
    assert status == BODY_MOVED
    assert status == "Moved."
    assert len(calls) == 1
    assert (
        "part.set_pose(12.0 * mm, 0.0 * mm, 0.0 * mm, 0.0 * degree, 0.0 * degree, 0.0 * degree)"
        in editor.text()
    )
    assert host._triad_session is None
    assert stack.peek_undo() is not None
    assert stack.peek_undo().label == "Move"


def test_body_session_writes_the_variable_when_name_differs(qapp):
    source = (
        "from kenforma.units import UnitSystem, mm, degree\n"
        "from kenforma.part import Part\n"
        "units = UnitSystem('mm', 'degree')\n"
        "block = Part(name='housing', units=units)\n"
        "\n"
        "@block.sketch(block.XY_plane)\n"
        "def profile(sk):\n"
        '    sk.polyline([(0 * mm, 0 * mm), (20 * mm, 0 * mm),'
        ' (20 * mm, 10 * mm), (0 * mm, 10 * mm)], name="outline")\n'
        "    return sk\n"
        "\n"
        "Boss = block.extrude(profile, depth=5 * mm)\n"
    )
    editor = _editor(source)
    host = _Host()
    part = _Part()
    part.name = "housing"
    begin_move(host, assembly=None, instance=None, part=part)
    assert host._triad_session.name == ""
    host._triad_session.handle = "x"
    host._triad_session.translate_mm = (12.0, 0.0, 0.0)
    stack = _SourceUndo()
    status = commit_active(host, editor.text(), editor, auto_run=True, source_undo=stack)
    assert status == BODY_MOVED
    assert (
        "block.set_pose(12.0 * mm, 0.0 * mm, 0.0 * mm, "
        "0.0 * degree, 0.0 * degree, 0.0 * degree)"
    ) in editor.text()
    assert "housing.set_pose" not in editor.text()
    assert host._triad_session is None


def test_undo_after_triad_commit_restores_source(qapp):
    """#2918 UX 6 — toolbar / keyboard Undo after commit, then Redo."""
    editor = _editor(_PART_SOURCE)
    before = editor.text()
    host = _Host()
    begin_move(host, assembly=None, instance=None, part=_Part())
    host._triad_session.handle = "x"
    host._triad_session.translate_mm = (12.0, 0.0, 0.0)
    stack = _SourceUndo()
    commit_active(host, before, editor, auto_run=True, source_undo=stack)
    after = editor.text()
    window = type("W", (), {})()
    window._viewport = type(
        "V",
        (),
        {
            "_triad_host": host,
            "_gl_widget": host,
            "_feature_tree_widget": None,
        },
    )()
    window._statusbar = type("S", (), {"show_message": staticmethod(lambda *_: None)})()
    window._editor = editor
    window._source_undo = stack
    window._cancel_active_triad = lambda: KenformaMainWindow._cancel_active_triad(window)
    window._source_undo_move = lambda redo=False: KenformaMainWindow._source_undo_move(
        window, redo=redo
    )
    window._editor_is_focused = lambda: False
    window._chrome_is_focused = lambda: False
    window._undo = lambda: None
    window._sync_error_panel_after_source_edit = lambda: None
    window._refresh_undo_redo_actions = lambda: None
    KenformaMainWindow._undo_from_keyboard(window)
    assert editor.text() == before
    KenformaMainWindow._redo_from_keyboard(window)
    assert editor.text() == after


def test_toolbar_undo_while_triad_is_up_cancels_like_esc(qapp):
    """#2918 UX 6 — Undo during an active triad cancels like Esc."""
    editor = _editor(_PART_SOURCE)
    before = editor.text()
    host = _Host()
    begin_move(host, assembly=None, instance=None, part=_Part())
    host._triad_session.handle = "x"
    host._triad_session.translate_mm = (12.0, 0.0, 0.0)
    stack = _SourceUndo()
    stack.push("prior", "old", before)
    messages = []
    window = type("W", (), {})()
    window._viewport = type(
        "V",
        (),
        {
            "_triad_host": host,
            "_gl_widget": host,
            "_feature_tree_widget": None,
        },
    )()
    window._statusbar = type(
        "S",
        (),
        {"show_message": staticmethod(messages.append)},
    )()
    window._editor = editor
    window._source_undo = stack
    window._cancel_active_triad = lambda: KenformaMainWindow._cancel_active_triad(window)
    assert KenformaMainWindow._undo_from_keyboard(window) is None
    assert messages[-1] == MOVE_CANCELLED
    assert host._triad_session is None
    assert editor.text() == before
    assert stack.peek_undo() is not None
    assert stack.peek_undo().label == "prior"


def test_ctrl_z_after_body_commit_restores_buffer(qapp):
    editor = _editor(_PART_SOURCE)
    before = editor.text()
    host = _Host()
    begin_move(host, assembly=None, instance=None, part=_Part())
    host._triad_session.handle = "x"
    host._triad_session.translate_mm = (12.0, 0.0, 0.0)
    stack = _SourceUndo()
    commit_active(host, before, editor, auto_run=True, source_undo=stack)
    after = editor.text()
    window = type("W", (), {})()
    window._viewport = type(
        "V",
        (),
        {
            "_triad_host": host,
            "_gl_widget": host,
            "_feature_tree_widget": None,
        },
    )()
    window._statusbar = type("S", (), {"show_message": staticmethod(lambda *_: None)})()
    window._editor = editor
    window._source_undo = stack
    window._cancel_active_triad = lambda: KenformaMainWindow._cancel_active_triad(window)
    window._source_undo_move = lambda redo=False: KenformaMainWindow._source_undo_move(
        window, redo=redo
    )
    window._refresh_undo_redo_actions = lambda: None
    assert KenformaMainWindow._source_undo_move(window, redo=False) is True
    assert editor.text() == before
    assert KenformaMainWindow._source_undo_move(window, redo=True) is True
    assert editor.text() == after


def test_esc_writes_nothing_and_status_is_move_cancelled(qapp):
    from kenforma.color import ColorRegistry
    from kenforma.part import Material, Part
    from kenforma.ui.gl.viewport import KenformaGLViewport
    from kenforma.units import UnitSystem, degree, mm

    editor = _editor(_PART_SOURCE)
    before = editor.text()
    part = Part(
        name="block",
        units=UnitSystem(length=mm, angle=degree),
        material=Material.aluminum(),
        registry=ColorRegistry(),
    )
    original = np.array(part._pose, copy=True)
    host = _Host()
    stack = _SourceUndo()
    begin_move(host, assembly=None, instance=None, part=part)
    host._triad_session.handle = "x"
    host._triad_session.translate_mm = (12.0, 0.0, 0.0)
    cancel_move(host)
    assert host._triad_session is None
    assert editor.text() == before
    np.testing.assert_array_equal(part._pose, original)
    assert stack.peek_undo() is None
    view = KenformaGLViewport.__new__(KenformaGLViewport)
    view._part_ref = part
    view._triad_session = None
    inv = KenformaGLViewport._part_pose_inverse(view)
    np.testing.assert_allclose(inv, np.eye(4, dtype=np.float32), atol=1e-6)


def test_ctrl_z_while_triad_is_up_cancels_like_esc(qapp):
    editor = _editor(_PART_SOURCE)
    before = editor.text()
    host = _Host()
    begin_move(host, assembly=None, instance=None, part=_Part())
    host._triad_session.handle = "x"
    host._triad_session.translate_mm = (12.0, 0.0, 0.0)
    stack = _SourceUndo()
    stack.push("prior", "old", before)
    messages = []
    window = type("W", (), {})()
    window._viewport = type(
        "V",
        (),
        {
            "_triad_host": host,
            "_gl_widget": host,
            "_feature_tree_widget": None,
        },
    )()
    window._statusbar = type(
        "S",
        (),
        {
            "show_message": staticmethod(messages.append),
        },
    )()
    window._editor = editor
    window._source_undo = stack
    assert KenformaMainWindow._cancel_active_triad(window) is True
    assert messages[-1] == MOVE_CANCELLED
    assert messages[-1] == "Move cancelled."
    assert host._triad_session is None
    assert editor.text() == before
    assert stack.peek_undo() is not None
    assert stack.peek_undo().label == "prior"


def test_next_move_origin_is_the_committed_pose(qapp):
    host = _Host()
    message = begin_move(host, assembly=None, instance=None, part=_Part(tx=0.012))
    assert message == MOVE_START
    assert host._triad_session.origin == (0.012, 0.0, 0.0)


def test_sitting_sketch_ctrl_k_refuses(qapp):
    editor = _editor(_PART_SOURCE)
    before = editor.text()
    host = _Host()
    message = begin_move(host, assembly=None, instance=None, part=_Part(), sketch_active=True)
    assert message == SKETCH_SITTING_REFUSAL
    assert message == ("Exit Sketch first, then choose Move. Nothing was moved.")
    assert host._triad_session is None
    assert editor.text() == before


def test_rollback_bar_ctrl_k_refuses(qapp):
    editor = _editor(_PART_SOURCE)
    before = editor.text()
    host = _Host()
    message = begin_move(host, assembly=None, instance=None, part=_Part(), rollback_active=True)
    assert message == ROLLBACK_REFUSAL
    assert message == ("Clear the rollback bar first, then choose Move. Nothing was moved.")
    assert host._triad_session is None
    assert editor.text() == before


@pytest.mark.xdist_group("real_display_focus")
def test_nothing_selected_and_the_clicked_component(qapp):
    import numpy as np

    pin = _Instance()
    pin.name = "pin"
    pin.transform = np.eye(4)
    bracket = _Instance()
    bracket.transform = np.eye(4)
    messages = []
    host = _GL()
    _require_active(host)
    assembly = type('Asm', (), {'instances': [bracket, pin]})()
    window = type('W', (), {})()
    window._viewport = type('V', (), {
        '_assembly': assembly, '_gl_widget': host,
    })()
    window._statusbar = type('S', (), {
        'show_message': staticmethod(messages.append),
    })()
    window._mate_result = type('R', (), {'assembly': assembly})()
    window._selected_instance_name = ''
    window._move_instance = (
        lambda target: KenformaMainWindow._move_instance(window, target))
    window._begin_triad = (
        lambda instance: KenformaMainWindow._begin_triad(window, instance))
    window._instance_named = (
        lambda name: KenformaMainWindow._instance_named(window, name))
    window._selected_instance = (
        lambda: KenformaMainWindow._selected_instance(window))
    window._act_on_sketch_canvas = (
        lambda key: KenformaMainWindow._act_on_sketch_canvas(window, key))

    KenformaMainWindow._begin_triad_for_selection(window)
    assert messages[-1] == SELECT_COMPONENT
    assert messages[-1] == "Select a component first, then choose Move."
    assert host._triad_session is None

    window._selected_instance_name = "bracket"
    KenformaMainWindow._act_on_viewport_entry(
        window, type("E", (), {"key": "move_triad"})(), Target(INSTANCE, "pin")
    )
    qapp.processEvents()
    assert host._triad_session is not None
    assert host._triad_session.name == "pin"
    assert messages[-1] == MOVE_START
    assert host.hasFocus()
    _LIVE.append(host)
