"""
tests/test_ui_l39_rebuild_failed_error_clears.py
================================================
#4364 UI r864_ MED (pre-existing): a drawing rebuild whose worker
raised goes through ``drawing_rebuild_panel._finish_failed``, which
showed 'Drawing preview: …' on the error panel but did not record it,
so the next clean render (``_on_drawing_rendered``, #4359 / l39_351)
left that error on the panel. #4364 UXC r865_ LOW: pin the real path,
not a stubbed ``_on_drawing_rendered``.

``_finish_failed`` now records the error it showed, exactly like a
failed render does. The pins drive the real
``deliver_rebuild_result`` and the real
``KenformaMainWindow._on_drawing_rendered`` with a stub window, a real
ErrorPanel and a real KenformaStatusBar. Offscreen; no display marker,
no widget grabs.

=====  ==========================================  ==========================
id     mutant                                      killed by
=====  ==========================================  ==========================
M1     record line removed (= main)                ``test_a_clean_render_*``
M2     record holds an empty body                  ``test_a_detail_error_*``
M3     record set before show_error (stale body)   ``test_a_detail_error_*``
M4     record text without 'Drawing preview: '     ``test_a_detail_error_*``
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
def window(panel, bar, monkeypatch):
    """A stub host whose ``_on_drawing_rendered`` is the real method."""
    import kenforma.ui.drawing_context as dc
    from kenforma.ui.mainwindow import KenformaMainWindow
    monkeypatch.setattr(dc, 'hook_drawing_strip', lambda w: None)
    monkeypatch.setattr(dc, 'refresh_drawing_configuration_combo',
                        lambda w: None)
    w = SimpleNamespace(
        _active_path=lambda: None,
        _viewport=SimpleNamespace(
            show_drawing_preview=lambda result, kendraw_path=None: None,
            drawing_preview=None),
        _connect_view_dragging=lambda: None,
        _statusbar=bar,
        _error_panel=panel,
        _shader_error_active=False,
        _rebuild_scheduler=SimpleNamespace(accept=lambda g, o: True),
    )
    w._on_drawing_rendered = (
        lambda result: KenformaMainWindow._on_drawing_rendered(w, result))
    return w


def _deliver(window, outcome, generation=1):
    from kenforma.ui.drawing_rebuild_panel import deliver_rebuild_result
    deliver_rebuild_result(window, (generation, outcome))


def _clean(window, warnings=()):
    rendered = SimpleNamespace(ok=True, error=None, detail='', skips=[],
                               warnings=list(warnings), drawing=None)
    _deliver(window, {'drawing': None, 'rendered': rendered,
                      'report': None, 'path': None})


def _failed_render(window, error='bad view'):
    rendered = SimpleNamespace(ok=False, error=error, detail='', skips=[],
                               warnings=[], drawing=None)
    _deliver(window, {'drawing': None, 'rendered': rendered,
                      'report': None, 'path': None})


def test_a_clean_render_clears_a_worker_exception_error(window, panel):
    _deliver(window, RuntimeError('worker crashed'))
    assert panel._state == 'error'
    # The sentence is the title now (#4374 UXC LOW); the body is the
    # worker detail.
    assert 'Drawing preview: worker crashed' in panel._title.full_text()
    _clean(window)
    assert panel._state == 'ok'
    assert getattr(window, '_drawing_preview_error', 'unset') is None


def test_a_clean_render_with_warnings_replaces_the_worker_error(
        window, panel):
    _deliver(window, RuntimeError('worker crashed'))
    _clean(window, warnings=['view A is off the sheet'])
    assert panel._state == 'warning'
    assert 'off the sheet' in panel._body.toPlainText()
    assert 'worker crashed' not in panel._body.toPlainText()


def test_a_detail_error_is_recorded_with_its_real_body(window, panel):
    from kenforma.ui.drawing_rebuild_panel import _finish_failed
    _finish_failed(window, None, 'worker crashed')
    text, title, body = window._drawing_preview_error
    assert text == 'Drawing preview: worker crashed'
    assert title == panel._title.full_text()
    assert body == panel._body.toPlainText()


def test_a_second_worker_error_is_the_one_cleared(window, panel):
    _deliver(window, RuntimeError('first'), generation=1)
    _deliver(window, RuntimeError('second'), generation=2)
    assert 'second' in panel._title.full_text()
    _clean(window)
    assert panel._state == 'ok'


def test_a_failed_render_after_a_worker_error_is_the_one_cleared(
        window, panel):
    _deliver(window, RuntimeError('worker crashed'))
    _failed_render(window)
    assert 'bad view' in panel._body.toPlainText()
    _clean(window)
    assert panel._state == 'ok'


def test_a_script_error_shown_after_the_worker_error_stays(window, panel):
    _deliver(window, RuntimeError('worker crashed'))
    panel.show_error('NameError: x', 'NameError: x')
    _clean(window)
    assert panel._state == 'error'
    assert 'NameError' in panel._body.toPlainText()


def test_the_worker_error_status_line_is_an_error_line(window, bar):
    # #4368 UXC MED: the worker path writes the same '✗' error line a
    # failed render does (tests/test_ui_l39_rebuild_failed_status_error.py).
    _deliver(window, RuntimeError('worker crashed'))
    assert bar._msg_label.text() == '✗ Drawing preview: worker crashed'
