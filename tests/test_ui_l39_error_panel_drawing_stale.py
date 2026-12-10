"""
tests/test_ui_l39_error_panel_drawing_stale.py
==============================================
#4338 UXC MEDIUM: a drawing's warning stayed on the panel after the
next render came back clean. ``_on_drawing_rendered`` now ends with
one ``ErrorPanel.clear_if_showing(messages)`` call (Andrew-approved
never-touch exception, 2026-11-24 11:40 CT). The panel clears only
while it still shows that drawing's own list, so a script Run's
error or warning stays put.

The pins drive the real ``KenformaMainWindow._on_drawing_rendered``
with a stub window and a real ErrorPanel. Offscreen; no display marker,
no widget grabs.

=====  ==========================================  ==========================
id     mutant                                      killed by
=====  ==========================================  ==========================
S1     mainwindow line removed                     ``test_a_clean_render_*``
S2     clears whenever it is called            ``test_a_clean_render_keeps_*``
S3     shown list not compared with the held one   ``test_a_script_warning_*``
S4     held list not compared with this render's   ``test_the_same_list_*``
S5     held list never updated after the first     ``test_a_second_*``
=====  ==========================================  ==========================
"""

from __future__ import annotations

import os
from types import SimpleNamespace

import pytest

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

from ._qt import require_qt  # noqa: E402

require_qt()

from PyQt6.QtWidgets import QApplication                       # noqa: E402

from kenforma.ui.error_panel import ErrorPanel                 # noqa: E402


@pytest.fixture(scope='module')
def qapp():
    return QApplication.instance() or QApplication([])


@pytest.fixture
def panel(qapp):
    p = ErrorPanel()
    p.resize(1400, 300)
    p.show()
    qapp.processEvents()
    yield p
    p.close()
    p.deleteLater()
    qapp.processEvents()


@pytest.fixture
def render(panel, monkeypatch):
    """Call the real ``_on_drawing_rendered`` on a stub window."""
    import kenforma.ui.drawing_context as dc
    from kenforma.ui.mainwindow import KenformaMainWindow
    monkeypatch.setattr(dc, 'hook_drawing_strip', lambda w: None)
    monkeypatch.setattr(dc, 'refresh_drawing_configuration_combo',
                        lambda w: None)
    window = SimpleNamespace(
        _active_path=lambda: None,
        _viewport=SimpleNamespace(
            show_drawing_preview=lambda result, kendraw_path=None: None),
        _connect_view_dragging=lambda: None,
        _statusbar=SimpleNamespace(show_error=lambda m: None),
        _error_panel=panel,
        _shader_error_active=False,
    )

    def go(skips=(), warnings=(), ok=True):
        result = SimpleNamespace(ok=ok, error='boom', detail='',
                                 skips=list(skips), warnings=list(warnings))
        KenformaMainWindow._on_drawing_rendered(window, result)
    return go


def test_a_clean_render_clears_the_drawings_own_warning(panel, render):
    render(skips=['dimension D3 could not be placed'])
    assert panel._state == 'warning'
    render()
    assert panel._state == 'ok'
    assert panel._title.full_text() == ''


def test_a_clean_render_keeps_a_script_error(panel, render):
    render(skips=['dimension D3 could not be placed'])
    panel.show_error('NameError: x', 'NameError: x')
    render()
    assert panel._state == 'error'


def test_a_script_warning_shown_later_stays(panel, render):
    render(warnings=['view A is off the sheet'])
    panel.show_warning(['Sketch 1 is under-defined'])
    render()
    assert panel._state == 'warning'
    assert 'under-defined' in panel._title.full_text()


def test_a_script_warning_with_no_drawing_warning_stays(panel, render):
    panel.show_warning(['Sketch 1 is under-defined'])
    render()
    assert panel._state == 'warning'


def test_a_second_list_is_cleared_once_fixed(panel, render):
    render(skips=['first'])
    render(skips=['second'])
    assert 'second' in panel._title.full_text()
    render()
    assert panel._state == 'ok'


def test_the_same_list_again_stays_shown(panel, render):
    render(skips=['still broken'])
    render(skips=['still broken'])
    assert panel._state == 'warning'


def test_a_render_error_path_is_unchanged(panel, render):
    render(ok=False)
    assert panel._state == 'error'
    assert 'Drawing preview: boom' in panel._body.toPlainText()
