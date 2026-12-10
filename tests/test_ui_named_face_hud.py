"""
tests/test_ui_named_face_hud.py
===============================
Named-face HUD as the running app paints it.

Offscreen Qt. Decisions live in ``tests/test_named_face_hud.py``; this
file is the wiring — hover badge, viewport-scoped I insert, and
structured unnamed-face refuse with guided rename.

No OpenGL: the 3D view is stubbed the same way U2 hover already is.
"""

from __future__ import annotations

import pytest

from ._qt import require_editor_qt

require_editor_qt()

from PyQt6.QtCore import (                                   # noqa: E402
    QEvent, QPointF, Qt, qInstallMessageHandler,
)
from PyQt6.QtGui import QKeySequence, QMouseEvent            # noqa: E402
from PyQt6.QtWidgets import QApplication, QLineEdit, QWidget  # noqa: E402

from kenforma.ui.interference import ClashReport, header_clause  # noqa: E402
from kenforma.ui.mainwindow import SHORTCUT_SHEET_HTML, KenformaMainWindow  # noqa: E402
from kenforma.ui.named_face_hud import (                     # noqa: E402
    GUIDED_RENAME_DONE,
    INSERT_DONE,
    INSERT_EMPTY,
    RENAME_FACE_CALL,
    SHEET_HOVER,
    SHEET_INSERT,
    SHEET_UNNAMED,
    UNNAMED_BADGE,
    UNNAMED_FACE_CODE,
)
from kenforma.ui.picking import FacePick                     # noqa: E402
from ._ui_window import closing, focus_for_keys, without_gl  # noqa: E402

from .test_mate_wiring import (                              # noqa: E402
    FakeAssembly, FakeResult, FakeSolve,
)

pytestmark = pytest.mark.display


class FakePick:
    def __init__(self, instance_index=0, face='Pad.top',
                 instance_name='bracket'):
        self.instance_index = instance_index
        self.face = face
        self.instance_name = instance_name


class StubGL(QWidget):
    def __init__(self, pick=None, parent=None):
        # Parent the stub when the caller has a viewport: ``mapTo`` the
        # floating HUD uses requires that ancestor. An unparented
        # QWidget is still accepted — production skips mapTo then.
        super().__init__(parent)
        self.resize(800, 600)
        self.hover_calls = []
        self.hover_cleared = 0
        self.picked_at = []
        self._pick = pick if pick is not None else FakePick()

    def set_hover_face(self, instance_idx, face=None):
        self.hover_calls.append((instance_idx, face))
        return face is not None

    def clear_hover_face(self):
        self.hover_cleared += 1
        return True

    def pick_face_at(self, mx, my):
        self.picked_at.append((mx, my))
        return self._pick

    def pick_edge_at(self, mx, my):
        return self.pick_face_at(mx, my)


@pytest.fixture(scope='module')
def qapp():
    yield QApplication.instance() or QApplication([])


@pytest.fixture
def window(qapp):
    with without_gl():
        w = KenformaMainWindow()
    w._mate_result = FakeResult(assembly_solve_result=FakeSolve())
    w._mate_result.assembly = FakeAssembly()
    yield w
    closing(w, destroy=True)


@pytest.fixture
def gl(window):
    stub = StubGL(parent=window._viewport)
    window._viewport._gl_widget = stub
    return stub


def _realize(window):
    """Show the window and wait until the editor actually has focus.

    Activation alone is not enough under mutter: ``setFocus`` can
    return before ``focusWidget()`` is the editor. ``focus_for_keys``
    polls until it is, and fails here if that never happens.
    """
    focus_for_keys(window, window._editor)


def move(viewport, x, y):
    return QMouseEvent(
        QEvent.Type.MouseMove, QPointF(float(x), float(y)),
        QPointF(float(x), float(y)),
        Qt.MouseButton.NoButton, Qt.MouseButton.NoButton,
        Qt.KeyboardModifier.NoModifier)


def _view_menu(window):
    bar = window.menuBar()
    for action in bar.actions():
        menu = action.menu()
        if menu is not None and action.text().replace('&', '') == 'View':
            return menu
    raise AssertionError('no View menu')


def _chrome_hints(viewport):
    """Header-row size hints — the values that shove a splitter."""
    row = viewport._header_row
    return (row.sizeHint().width(), row.minimumSizeHint().width())


class TestHoverBadge:

    def test_hovering_a_named_face_shows_the_id(self, window, gl):
        viewport = window._viewport
        viewport.eventFilter(gl, move(viewport, 40, 50))
        assert viewport.face_hud.badge == 'Pad.top'
        # isHidden, not isVisible: a child of a window nobody has shown
        # reports isVisible() False however it was configured. Same
        # reason test_ui_mate_chrome and test_drawing_preview read the
        # explicit flag the widget itself set.
        floating = viewport._face_hud_float
        assert not floating.isHidden()
        assert floating.text() == 'Pad.top'
        assert floating.objectName() == 'namedFaceHudFloat'
        assert viewport._header_row.layout().indexOf(floating) < 0
        assert not hasattr(viewport, '_face_hud_badge')

    def test_an_unparented_stub_still_shows_the_badge(self, window):
        """Laptop prove: the U2 stub is a QWidget with no parent.

        ``gl.mapTo(viewport, pos)`` then prints
        ``QWidget::mapTo(): parent must be in parent hierarchy`` and
        does not raise. The FaceHud text was already right; the QLabel
        has to flip its own hidden flag without that call.
        """
        viewport = window._viewport
        stub = StubGL()
        assert stub.parent() is None
        viewport._gl_widget = stub
        warned = []

        def _qt_message(mode, ctx, message):
            warned.append(message)

        previous = qInstallMessageHandler(_qt_message)
        try:
            viewport.eventFilter(stub, move(viewport, 40, 50))
        finally:
            qInstallMessageHandler(previous)
        assert viewport.face_hud.badge == 'Pad.top'
        assert not viewport._face_hud_float.isHidden()
        assert not any('mapTo' in (msg or '') for msg in warned)

    def test_hover_never_selects(self, window, gl):
        viewport = window._viewport
        viewport.eventFilter(gl, move(viewport, 40, 50))
        assert len(window.selection) == 0

    def test_an_unnamed_hover_shows_the_unnamed_badge(self, window):
        viewport = window._viewport
        stub = StubGL(pick=FakePick(face=None, instance_name='bracket'),
                      parent=viewport)
        viewport._gl_widget = stub
        viewport.eventFilter(stub, move(viewport, 5, 5))
        assert viewport.face_hud.badge == UNNAMED_BADGE
        assert not viewport.face_hud.named

    def test_leaving_clears_the_badge(self, window, gl):
        viewport = window._viewport
        viewport.eventFilter(gl, move(viewport, 10, 10))
        viewport.eventFilter(gl, QEvent(QEvent.Type.Leave))
        assert viewport.face_hud.badge == ''
        assert viewport._face_hud_float.isHidden()

    def test_hover_does_not_grow_header_chrome(self, window, gl):
        """The float paints; the header row does not reflow.

        Starfighter-narrow: a header QLabel that appears on hover
        (``Hull.lateral_7``) used to widen SOLID / Home / Fit / Box
        and shove the 3D pane against the crushed right dock.
        """
        viewport = window._viewport
        header = viewport._header
        before_text = header.text()
        before = _chrome_hints(viewport)
        viewport.eventFilter(gl, move(viewport, 40, 50))
        assert viewport.face_hud.badge == 'Pad.top'
        assert not viewport._face_hud_float.isHidden()
        assert header.text() == before_text
        assert _chrome_hints(viewport) == before

    def test_a_clash_clause_does_not_widen_the_chrome(self, window):
        """Assembly caption gaining clash/solve must not grow the row.

        The other hover-jump suspect: ``clash check unavailable`` /
        a solve clause appended to the stretch header. The caption
        may change; the chrome width may not.
        """
        viewport = window._viewport
        header = viewport._header
        short = (
            "Assembly: 'starfighter'  ·  4 parts  ·  12 mates  ·  "
            'UNCONTROLLED'
        )
        header.setText(short)
        before = _chrome_hints(viewport)
        clause = header_clause(ClashReport(unavailable='missing kernel'))
        header.setText(short + clause + '  ·  ✓ solved 12ms')
        assert 'clash check unavailable' in header.text()
        assert _chrome_hints(viewport) == before


class TestOneKeyInsert:

    @pytest.mark.xdist_group('real_display_focus')
    def test_i_inserts_the_hovered_id(self, window, gl):
        _realize(window)
        viewport = window._viewport
        window._editor.setText('assembly.mate_coincident(\n    \n)')
        window._editor.setCursorPosition(1, 4)
        viewport.eventFilter(gl, move(viewport, 40, 50))
        window._insert_hud_face()
        assert window._editor.text() == (
            'assembly.mate_coincident(\n    Pad.top\n)')
        assert window._editor.getCursorPosition() == (1, 11)
        assert window._statusbar._msg_label.text() == INSERT_DONE.format(
            identifier='Pad.top')

    @pytest.mark.xdist_group('real_display_focus')
    def test_i_replaces_a_selected_placeholder(self, window, gl):
        """A selection is replaced, same as ``QsciScintilla.insert``."""
        _realize(window)
        window._editor.setText('face=OLD')
        window._editor.setSelection(0, 5, 0, 8)
        window._viewport.eventFilter(gl, move(window._viewport, 40, 50))
        window._insert_hud_face()
        assert window._editor.text() == 'face=Pad.top'
        assert window._editor.getCursorPosition() == (0, 12)

    def test_i_inserts_into_the_active_field(self, window, gl, monkeypatch):
        field = QLineEdit()
        field.setText('face=')
        field.setCursorPosition(5)
        monkeypatch.setattr(QApplication, 'focusWidget', lambda: field)
        window._viewport.eventFilter(gl, move(window._viewport, 40, 50))
        window._insert_hud_face()
        assert field.text() == 'face=Pad.top'

    @pytest.mark.xdist_group('real_display_focus')
    def test_click_report_then_insert_uses_the_reported_id(self, window):
        _realize(window)
        window._editor.setText('')
        window._on_face_selected(FacePick('plate_top', 'Plate.bottom'))
        assert window._viewport.face_hud.badge == 'Plate.bottom'
        window._insert_hud_face()
        assert window._editor.text() == 'Plate.bottom'

    def test_empty_insert_is_a_refuse_not_a_noop(self, window):
        window._insert_hud_face()
        assert window._statusbar._msg_label.text() == f'✗ {INSERT_EMPTY}'

    def test_i_is_not_window_wide(self, window):
        bound = []
        for action in window.actions():
            bound.extend(s.toString() for s in action.shortcuts())
        assert QKeySequence(SHEET_INSERT).toString() not in bound
        assert window._insert_face_shortcut.context() == (
            Qt.ShortcutContext.WidgetWithChildrenShortcut)
        assert window._insert_face_shortcut.parent() is window._viewport


class TestGuidedRenameRefuse:

    def test_mate_on_unnamed_is_a_structured_error(self, window):
        window._mate.start()
        stub = StubGL(pick=FakePick(face=None, instance_name='bracket'),
                      parent=window._viewport)
        window._viewport._gl_widget = stub
        window._viewport._remember_gl_pick(stub)
        stub.pick_face_at(1, 1)
        said = []
        window._statusbar.show_error = said.append
        window._on_face_selected(None)
        assert said
        assert UNNAMED_FACE_CODE == window._mate.last_refusal.error_code
        assert 'rename_face' in said[0]
        assert window._pending_guided_rename
        assert window._viewport.face_hud.badge == UNNAMED_BADGE

    @pytest.mark.xdist_group('real_display_focus')
    def test_i_after_unnamed_refuse_inserts_rename_face(self, window):
        _realize(window)
        window._editor.setText('')
        window._mate.start()
        stub = StubGL(pick=FakePick(face=None, instance_name='bracket'),
                      parent=window._viewport)
        window._viewport._gl_widget = stub
        window._viewport._remember_gl_pick(stub)
        stub.pick_face_at(1, 1)
        window._on_face_selected(None)
        window._insert_hud_face()
        assert window._editor.text() == RENAME_FACE_CALL
        assert window._statusbar._msg_label.text() == GUIDED_RENAME_DONE

    def test_a_true_miss_stays_silent(self, window):
        window._mate.start()
        said = []
        window._statusbar.show_error = said.append
        window._on_face_selected(None)
        assert said == []
        assert window._mate.last_refusal is None or (
            window._mate.last_refusal.error_code != UNNAMED_FACE_CODE)


class TestViewMenuAndSheet:

    def test_view_menu_has_insert_face_id(self, window):
        titles = [a.text().replace('&', '')
                  for a in _view_menu(window).actions()
                  if not a.isSeparator()]
        assert 'Insert face id' in titles
        assert window._insert_face_action in _view_menu(window).actions()

    def test_the_sheet_names_hover_insert_and_refuse(self):
        from kenforma.ui.shortcut_sheet import shortcut_sheet_rows

        rows = dict(shortcut_sheet_rows(SHORTCUT_SHEET_HTML))
        assert SHEET_INSERT in rows
        assert 'face' in rows[SHEET_INSERT].lower()
        assert SHEET_HOVER not in rows.values()
        assert SHEET_UNNAMED not in rows.values()
