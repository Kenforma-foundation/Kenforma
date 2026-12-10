"""Knit Surfaces: Esc / Cancel / a second OK while "Checking…" is up.

``_begin_check`` pumps the event loop so the Checking note paints. A
key or click already queued at that point is dispatched inside commit().
An Esc (or Cancel) there must cancel the knit, and a second OK must not
start a second commit. Offscreen; no display marker.
"""

from __future__ import annotations

import os

import pytest

from tests.test_ui_l16_knit import KnitHost, _teardown


@pytest.fixture(scope='module')
def qapp():
    from tests._qt import require_qt
    require_qt('PyQt6.QtWidgets', allow_module_level=False)
    os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
    from PyQt6.QtWidgets import QApplication
    yield QApplication.instance() or QApplication([])


def _queue(dlg, how):
    from PyQt6.QtCore import QEvent, Qt, QTimer
    from PyQt6.QtGui import QKeyEvent
    from PyQt6.QtWidgets import QApplication

    if how == 'esc':
        QApplication.postEvent(dlg, QKeyEvent(
            QEvent.Type.KeyPress, Qt.Key.Key_Escape,
            Qt.KeyboardModifier.NoModifier))
    elif how == 'cancel':
        QTimer.singleShot(0, dlg.reject)
    elif how == 'close':
        QTimer.singleShot(0, dlg.close)
    else:
        QTimer.singleShot(0, dlg._ok.click)


def _open(qapp):
    from kenforma.ui.product_knit_dialog import KnitSurfacesDialog

    host = KnitHost()
    dlg = KnitSurfacesDialog(window=host)
    dlg.show()
    qapp.processEvents()
    dlg.set_ticked(['S1', 'S2'])
    qapp.processEvents()
    assert dlg._ok.isEnabled() is True
    finished = []
    dlg.finished.connect(finished.append)
    return host, dlg, finished


@pytest.mark.parametrize('how', ['esc', 'cancel', 'close'])
def test_cancel_queued_during_check_writes_nothing(qapp, how):
    from PyQt6.QtWidgets import QApplication

    host, dlg, finished = _open(qapp)
    before = host._source
    _queue(dlg, how)
    dlg._ok.click()
    qapp.processEvents()
    assert host._source == before
    assert host._source.count('part.knit(') == 0
    assert dlg.committed is False
    assert finished == [0]
    assert QApplication.overrideCursor() is None
    _teardown(dlg)


def test_second_ok_during_check_commits_once(qapp):
    from PyQt6.QtWidgets import QApplication
    from kenforma.ui import product_knit_dialog as mod

    host, dlg, finished = _open(qapp)
    calls = []
    real = mod.apply_knit_to_window

    def counted(*args, **kwargs):
        calls.append(1)
        return real(*args, **kwargs)

    mod.apply_knit_to_window = counted
    try:
        _queue(dlg, 'ok')
        dlg._ok.click()
        qapp.processEvents()
    finally:
        mod.apply_knit_to_window = real
    assert len(calls) == 1
    assert host._source.count('part.knit(') == 1
    assert dlg.committed is True
    assert finished == [1]
    assert QApplication.overrideCursor() is None
    _teardown(dlg)


def test_plain_ok_still_commits(qapp):
    host, dlg, finished = _open(qapp)
    dlg._ok.click()
    qapp.processEvents()
    assert host._source.count('part.knit(') == 1
    assert dlg.committed is True
    assert finished == [1]
    _teardown(dlg)


def test_refused_check_then_ok_again_commits(qapp):
    from PyQt6.QtWidgets import QApplication
    from kenforma.ui import product_knit_dialog as mod
    from kenforma.ui.picking import Refusal

    host, dlg, finished = _open(qapp)
    real = mod.apply_knit_to_window
    mod.apply_knit_to_window = lambda *a, **k: Refusal('Not now.')
    try:
        assert dlg.commit() is False
    finally:
        mod.apply_knit_to_window = real
    assert QApplication.overrideCursor() is None
    dlg._ok.click()
    qapp.processEvents()
    assert host._source.count('part.knit(') == 1
    assert dlg.committed is True
    assert finished == [1]
    _teardown(dlg)
