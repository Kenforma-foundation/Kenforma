"""
tests/test_ui_l39_rebuild_worker_error_panel.py
===============================================
#4374 UXC LOW (pre-existing since #4368): a drawing rebuild whose
worker raised showed the error panel as a bare ``Error`` title with the
message in the body, while a failed render (``ok=False``) of the same
preview shows ``Error  ·  Drawing preview: <msg>`` with the runner
detail in the body. Same class of failure, so the same panel chrome:
``deliver_rebuild_result`` now passes ``_finish_failed`` a detail
(``WORKER_RAISED_DETAIL``: what failed, that the last good sheet stays,
and what to do next) and ``_finish_failed`` hands it to ``show_error``.
#4384 UXC LOW: the body no longer leads with the exception class
(developer jargon) and ends with a next step (Lead 2 09:52 CT: not
"Fix", since a worker raise can be an internal bug). #4390 UXC LOW: the
step is "Look at the drawing, then run it again (F5).", naming Run (F5),
which starts a rebuild, not "Check", the verb of Drawing > Check Drawing.

Drives the real ``deliver_rebuild_result`` and the real
``KenformaMainWindow._on_drawing_rendered`` with the stub window,
real ErrorPanel and real KenformaStatusBar from
``test_ui_l39_rebuild_failed_status_error``. Offscreen; no display
marker, no widget grabs.

=====  ==========================================  ==========================
id     mutant                                      killed by
=====  ==========================================  ==========================
M1     detail dropped (= main)                     ``*_title_*``, ``*_body_*``
M2     detail is ``f'{kind}: {message}'``          ``*_title_*`` (title is
       (traceback-shaped last line)                the exception class)
M3     detail not passed to show_error             ``*_title_*``, ``*_body_*``
M4     body is the old ``'{kind} while rebuilding  ``*_body_*`` (literal pin
       the drawing views. The last good sheet      and no-class pin)
       stays on screen.'`` (= main)
M5     next-step sentence dropped                  ``*_body_*`` (literal pin)
=====  ==========================================  ==========================
"""

from __future__ import annotations

import pytest

from tests.test_ui_l39_rebuild_failed_status_error import (  # noqa: F401
    _deliver, _render, bar, panel, qapp, window,
)

import kenforma.ui.drawing_rebuild_panel as rebuild_panel  # noqa: E402


CASES = [
    (RuntimeError('boom'), 'boom', 'RuntimeError'),
    (ValueError('bad sheet'), 'bad sheet', 'ValueError'),
    (RuntimeError(), 'RuntimeError', 'RuntimeError'),
    (KeyError('axis'), "'axis'", 'KeyError'),
]


def _panel_text(panel):
    return panel._title.full_text(), panel._body.toPlainText()


@pytest.mark.parametrize('exc, shown, kind', CASES)
def test_worker_raise_panel_title_names_the_preview(
        window, panel, exc, shown, kind):
    _deliver(window, exc)
    title, _body = _panel_text(panel)
    assert title == f'Error  ·  Drawing preview: {shown}'
    assert panel._state == 'error'


@pytest.mark.parametrize('exc, shown, kind', CASES)
def test_worker_raise_panel_body_says_what_stays(
        window, panel, exc, shown, kind):
    _deliver(window, exc)
    _title, body = _panel_text(panel)
    assert body == (
        'The drawing views could not be rebuilt. '
        'The last good sheet stays on screen. '
        'Look at the drawing, then run it again (F5).')
    assert body == rebuild_panel.WORKER_RAISED_DETAIL
    # The next step names Run (F5), never Check Drawing's verb.
    assert '(F5)' in body and 'Check' not in body
    # The exception class stays out of the user-facing body.
    assert kind not in body


def test_worker_raise_panel_title_matches_a_failed_render(window, panel):
    # A failed render with a runner detail (the usual case, e.g. the
    # line telling the user what to install) titles the panel with the
    # preview sentence; a worker raise now titles it the same way.
    from types import SimpleNamespace
    rendered = SimpleNamespace(
        ok=False, error='boom', detail='pip install pythonocc-core',
        skips=[], warnings=[], drawing=None)
    _deliver(window, {'drawing': None, 'rendered': rendered,
                      'report': None, 'path': None})
    render_title, _ = _panel_text(panel)
    _deliver(window, RuntimeError('boom'), generation=2)
    worker_title, _ = _panel_text(panel)
    assert worker_title == render_title == 'Error  ·  Drawing preview: boom'


def test_a_clean_render_clears_the_worker_panel(window, panel, bar):
    _deliver(window, RuntimeError('boom'))
    assert panel._state == 'error'
    _render(window, ok=True)
    assert panel._state != 'error'
    assert bar._msg_label.text() == ''

