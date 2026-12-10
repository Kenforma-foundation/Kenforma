"""MainWindow: A is consumed on a ready Line chain, else Arc flyout.

Stubs the viewport and draw session. No display.
"""

from __future__ import annotations

from ._qt import require_editor_qt

require_editor_qt()

from kenforma.ui.mainwindow import KenformaMainWindow        # noqa: E402


class _Session:
    def __init__(self, consume: bool):
        self.toggled = 0
        self._consume = consume
        self.draft = object()
        self.status_hint = (
            'Line: arc mode. Click the end, or press A for a line.')

    def toggle_chain_arc(self) -> bool:
        self.toggled += 1
        return self._consume


class _Viewport:
    def __init__(self, session):
        self._draw_session = session
        self.shown = []

    def _show_sketch_draft(self, draft) -> None:
        self.shown.append(draft)


class _Status:
    def __init__(self):
        self.messages = []

    def show_message(self, message) -> None:
        self.messages.append(message)


class _Window:
    _set_sketch_flyout_tool = KenformaMainWindow._set_sketch_flyout_tool

    def __init__(self, *, consume: bool):
        self._viewport = _Viewport(_Session(consume))
        self._statusbar = _Status()
        self.tools = []

    def _settings(self):
        return None

    def _set_sketch_tool(self, tool: str) -> None:
        self.tools.append(tool)


def test_a_letter_is_consumed_during_a_ready_line_chain():
    window = _Window(consume=True)
    window._set_sketch_flyout_tool('arc')
    assert window._viewport._draw_session.toggled == 1
    assert window.tools == []
    assert window._viewport.shown == [window._viewport._draw_session.draft]
    assert window._statusbar.messages == [
        'Line: arc mode. Click the end, or press A for a line.']


def test_a_letter_falls_through_when_the_chain_is_not_ready():
    window = _Window(consume=False)
    window._set_sketch_flyout_tool('arc')
    assert window._viewport._draw_session.toggled == 1
    assert window.tools == ['arc']
    assert window._viewport.shown == []
