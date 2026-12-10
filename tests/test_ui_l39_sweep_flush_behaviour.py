"""
tests/test_ui_l39_sweep_flush_behaviour.py
==========================================
Behavioural twin of the textual AST pin in
``test_ui_l39_flush_fixture_pin.py::test_flush_then_no_live_place_frame``
(#4615 QA2 LOW: M22 and M12 survived the AST pin, M21 only fell to
teardown errors).

Each sweep file's autouse ``_flush_deferred_delete`` fixture is driven
by hand as a generator:

- a Place Sweep frame the test opened and kept alive makes the
  teardown assert fire (the ``assert leftover == []`` is live);
- a frame closed with ``deleteLater()`` is flushed, so teardown passes
  and the frame is gone (the ``DeferredDelete`` flush is live);
- a frame that was already alive before the test is not blamed on it
  (the ``before`` snapshot filter is live).

No display marker; offscreen-safe.
"""

from __future__ import annotations

import importlib
import os

import pytest

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

from ._qt import require_editor_qt  # noqa: E402

require_editor_qt()

from PyQt6 import sip  # noqa: E402
from PyQt6.QtCore import QCoreApplication, QEvent  # noqa: E402
from PyQt6.QtWidgets import QApplication  # noqa: E402

from kenforma.ui.sweep_dialog import _PlaceFrame  # noqa: E402

FILES = (
    'tests.test_ui_l39_sweep_live_fit',
    'tests.test_ui_l39_sweep_chrome_stub',
)


@pytest.fixture(scope='module')
def qapp():
    return QApplication.instance() or QApplication([])


@pytest.fixture(autouse=True)
def _no_frames_left(qapp):
    yield
    for widget in QApplication.allWidgets():
        if isinstance(widget, _PlaceFrame):
            widget.deleteLater()
    QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)


def _fixture_gen(module_name):
    module = importlib.import_module(module_name)
    func = module._flush_deferred_delete._get_wrapped_function()
    return func()


def _finish(gen):
    with pytest.raises(StopIteration):
        next(gen)


@pytest.mark.parametrize('module_name', FILES)
def test_a_live_frame_fails_the_teardown(qapp, module_name):
    gen = _fixture_gen(module_name)
    next(gen)
    frame = _PlaceFrame()
    with pytest.raises(AssertionError, match='Place Sweep frame'):
        next(gen)
    assert not sip.isdeleted(frame)


@pytest.mark.parametrize('module_name', FILES)
def test_a_delete_later_frame_is_flushed(qapp, module_name):
    gen = _fixture_gen(module_name)
    next(gen)
    frame = _PlaceFrame()
    frame.deleteLater()
    _finish(gen)
    assert sip.isdeleted(frame)


@pytest.mark.parametrize('module_name', FILES)
def test_a_frame_alive_before_the_test_is_not_blamed(qapp, module_name):
    older = _PlaceFrame()
    gen = _fixture_gen(module_name)
    next(gen)
    _finish(gen)
    assert not sip.isdeleted(older)
