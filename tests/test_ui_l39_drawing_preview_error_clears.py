"""
tests/test_ui_l39_drawing_preview_error_clears.py
=================================================
#4359 UXC MEDIUM: after a failed drawing render, the next clean render
left the 'Drawing preview: …' error on the panel and its
'✗ Drawing preview: …' line on the status bar.

Andrew, 2026-11-24 ~15:35 CT (card answer, verbatim): "#4359
follow-up, Drawing preview stale error: yes, allow a small
mainwindow.py change in _on_drawing_rendered so a clean render clears
the Drawing preview error and its status-bar line, as a new brief
after #4359 merges".

``_on_drawing_rendered`` records the error it showed. The next clean
render clears the panel only while it still shows that same error,
and the status bar only while it still reads that same line. A script
Run's error, or another caller's message, stays put.

The pins drive the real ``KenformaMainWindow._on_drawing_rendered``
with a stub window, a real ErrorPanel and a real KenformaStatusBar.
Offscreen; no display marker, no widget grabs.

=====  ==========================================  ==========================
id     mutant                                      killed by
=====  ==========================================  ==========================
M1     clean-render clear block removed            ``test_a_clean_render_*``
M2     panel cleared on state alone                ``test_a_script_error_*``
M3     status cleared without comparing its text   ``test_a_later_status_*``
M4     status compared by prefix only              ``test_another_drawing_*``
M5     record never reset after a clean render     ``test_a_cleared_record_*``
M6     status line left (panel-only clear)         ``test_a_clean_render_*``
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
from kenforma.ui.statusbar import KenformaStatusBar            # noqa: E402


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
def bar(qapp):
    b = KenformaStatusBar()
    yield b
    b.deleteLater()
    qapp.processEvents()


@pytest.fixture
def render(panel, bar, monkeypatch):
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
        _statusbar=bar,
        _error_panel=panel,
        _shader_error_active=False,
    )

    def go(ok=True, error='boom', detail='', skips=(), warnings=()):
        result = SimpleNamespace(ok=ok, error=error, detail=detail,
                                 skips=list(skips), warnings=list(warnings))
        KenformaMainWindow._on_drawing_rendered(window, result)
    return go


def status(bar) -> str:
    return bar._msg_label.text()


@pytest.mark.parametrize('detail', ['', 'pip install cairosvg'])
def test_a_clean_render_clears_the_error_and_its_status_line(
        panel, bar, render, detail):
    render(ok=False, detail=detail)
    assert panel._state == 'error'
    assert status(bar) == '✗ Drawing preview: boom'
    render()
    assert panel._state == 'ok'
    assert status(bar) == ''
    assert bar._hold_error is False


def test_a_clean_render_with_warnings_shows_them_and_drops_the_line(
        panel, bar, render):
    render(ok=False)
    render(warnings=['view A is off the sheet'])
    assert panel._state == 'warning'
    assert 'off the sheet' in panel._title.full_text()
    assert status(bar) == ''


def test_a_second_error_is_the_one_cleared(panel, bar, render):
    render(ok=False, error='first')
    render(ok=False, error='second')
    render()
    assert panel._state == 'ok'
    assert status(bar) == ''


def test_a_script_error_shown_after_the_failed_render_stays(
        panel, bar, render):
    render(ok=False)
    panel.show_error('NameError: x', 'NameError: x')
    bar.show_error('NameError: x')
    render()
    assert panel._state == 'error'
    assert 'NameError' in panel._body.toPlainText()
    assert status(bar) == '✗ NameError: x'


def test_a_later_status_message_stays(panel, bar, render):
    render(ok=False)
    bar.show_message('Saved part.kenforma')
    render()
    assert panel._state == 'ok'
    assert status(bar) == 'Saved part.kenforma'


def test_another_drawing_preview_line_stays(panel, bar, render):
    render(ok=False)
    bar.show_error('Drawing preview: export failed')
    render()
    assert status(bar) == '✗ Drawing preview: export failed'


def test_a_clean_render_with_no_earlier_error_leaves_both(
        panel, bar, render):
    panel.show_error('NameError: x', 'NameError: x')
    bar.show_error('NameError: x')
    render()
    assert panel._state == 'error'
    assert status(bar) == '✗ NameError: x'


def test_a_cleared_record_does_not_clear_a_later_identical_line(
        panel, bar, render):
    render(ok=False)
    render()
    # Another caller later shows the very same words.
    panel.show_error('Drawing preview: boom', '')
    bar.show_error('Drawing preview: boom')
    render()
    assert panel._state == 'error'
    assert status(bar) == '✗ Drawing preview: boom'


def test_the_error_path_is_unchanged(panel, bar, render):
    render(ok=False, detail='pip install cairosvg')
    assert panel._state == 'error'
    assert 'pip install cairosvg' in panel._body.toPlainText()
    assert status(bar) == '✗ Drawing preview: boom'
