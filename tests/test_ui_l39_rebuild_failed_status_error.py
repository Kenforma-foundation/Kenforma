"""
tests/test_ui_l39_rebuild_failed_status_error.py
================================================
#4368 UXC MED (pre-existing): a drawing rebuild whose worker raised
wrote a plain status line ('Drawing preview: boom', info colour, no
hold), while a failed render (``ok=False``) of the same preview writes
'✗ Drawing preview: …' in the error colour and holds it. Same class of
failure, so the same line: ``_finish_failed`` now calls the status
bar's ``show_error``. The existing clean-render clear in
``KenformaMainWindow._on_drawing_rendered`` (#4359 / l39_351) already
matches '✗ {text}', so a later clean render blanks it.

The pins drive the real ``deliver_rebuild_result`` and the real
``_on_drawing_rendered`` with a stub window, a real ErrorPanel and a
real KenformaStatusBar. Offscreen; no display marker, no widget grabs.

=====  ==========================================  ==========================
id     mutant                                      killed by
=====  ==========================================  ==========================
M1     show_message(text) kept (= main)            ``test_worker_raise_*``
M2     show_message(text, error=True) (no hold)    ``*_holds_the_error``
M3     show_error with the bare message            ``test_worker_raise_*``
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


def _render(window, ok=True, error=None):
    rendered = SimpleNamespace(ok=ok, error=error, detail='', skips=[],
                               warnings=[], drawing=None)
    _deliver(window, {'drawing': None, 'rendered': rendered,
                      'report': None, 'path': None})


def _line(bar):
    label = bar._msg_label
    return label.text(), label.styleSheet(), bar._hold_error


@pytest.mark.parametrize('exc, shown', [
    (RuntimeError('boom'), 'boom'),
    (ValueError('bad sheet'), 'bad sheet'),
    (RuntimeError(), 'RuntimeError'),
])
def test_worker_raise_writes_the_error_line(window, bar, exc, shown):
    _deliver(window, exc)
    assert bar._msg_label.text() == f'✗ Drawing preview: {shown}'


def test_worker_raise_holds_the_error(window, bar):
    from kenforma.ui.statusbar import _ERROR_STYLE
    _deliver(window, RuntimeError('boom'))
    _, style, hold = _line(bar)
    assert style == _ERROR_STYLE
    assert hold is True


def test_worker_raise_looks_like_a_failed_render(window, bar):
    _render(window, ok=False, error='the sheet could not be built')
    _, render_style, render_hold = _line(bar)
    assert bar._msg_label.text().startswith('✗ Drawing preview: ')
    _deliver(window, RuntimeError('boom'), generation=2)
    _, worker_style, worker_hold = _line(bar)
    assert (worker_style, worker_hold) == (render_style, render_hold)


def test_a_clean_render_blanks_the_worker_error_line(window, bar):
    _deliver(window, RuntimeError('boom'))
    _render(window, ok=True)
    assert bar._msg_label.text() == ''
    assert bar._hold_error is False


def test_another_status_after_the_worker_error_stays(window, bar):
    _deliver(window, RuntimeError('boom'))
    bar.show_error('Run failed: NameError: x')
    _render(window, ok=True)
    assert bar._msg_label.text() == '✗ Run failed: NameError: x'


def test_a_bar_without_show_error_still_gets_the_text(window):
    seen = []
    window._statusbar = SimpleNamespace(show_message=seen.append)
    _deliver(window, RuntimeError('boom'))
    assert seen == ['Drawing preview: boom']
