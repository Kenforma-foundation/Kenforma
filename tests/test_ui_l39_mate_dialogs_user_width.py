"""#4424 UXC MED: Width Mate, Symmetric Mate, Linked Curves and Conic keep a user width.

These four dialogs run their own ``_fit_to_font``. It called
``adjustSize()`` on every live font change and never re-applied the
recorded ``_user_width``, so a 500 px user width painted the preferred
width at the next 13 px or 26 px fit (Width 252, Symmetric 267, Conic
420; Linked Curves stayed at its 26 px width, 379, after a live 26->13).
The fit now re-applies the user width after ``adjustSize()``, floored by
the layout minimum and capped by the screen, the same as Path Mate
(#4418) and the 12 Clear dialogs (#4424).
"""

from __future__ import annotations

import os

import pytest

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

from ._qt import require_editor_qt  # noqa: E402

require_editor_qt()

from PyQt6.QtCore import QRect  # noqa: E402
from PyQt6.QtGui import QScreen  # noqa: E402
from PyQt6.QtWidgets import QDialog  # noqa: E402

from tests import test_ui_l39_clear_dialog_font as F  # noqa: E402
from tests import test_ui_l39_conic as C  # noqa: E402
from tests import test_ui_l39_linked_curves as L  # noqa: E402
from tests import test_ui_l39_symmetric_mate as S  # noqa: E402
from tests import test_ui_l39_width_mate as W  # noqa: E402
from tests.test_ui_l39_conic import qapp, window  # noqa: E402,F401

USER = 500
BIG = 1000
NAMES = ('Width Mate', 'Symmetric Mate', 'Linked Curves', 'Conic')


def _settle(qapp, n=10):
    for _ in range(n):
        qapp.processEvents()


class _Avail:
    side = BIG


@pytest.fixture
def avail(monkeypatch):
    state = _Avail()
    monkeypatch.setattr(QScreen, 'availableGeometry',
                        lambda self: QRect(0, 0, state.side, state.side))
    monkeypatch.setattr(QDialog, 'exec', lambda self: (self.show(), 0)[1])
    return state


@pytest.fixture
def official(qapp):
    yield qapp
    F._apply_app_typography(qapp, '13px')
    _settle(qapp)


def _build(name, window, qapp, monkeypatch):
    if name == 'Width Mate':
        return W.WidthMateDialog(parent=window, window=window)
    if name == 'Symmetric Mate':
        return S.SymmetricMateDialog(parent=window, window=window)
    if name == 'Linked Curves':
        L._require_api()
        L._stub_preview(monkeypatch, n=4)
        L._sit_used(window, qapp, name='pad_profile')
        return L.open_linked(window, 'intersection_curve')
    C._require_api()
    C._sketch(window, qapp)
    C._pick(window, qapp, 'A', 'C')
    return C.open_conic(window)


def _open(name, spec, window, qapp, monkeypatch):
    F._apply_app_typography(qapp, spec)
    _settle(qapp)
    dialog = _build(name, window, qapp, monkeypatch)
    assert dialog is not None, name
    dialog.show()
    _settle(qapp)
    return dialog


def _close(dialog, qapp):
    dialog.close()
    dialog.deleteLater()
    _settle(qapp)


def _live(qapp, spec):
    F._apply_app_typography(qapp, spec)
    _settle(qapp)


def _uw(dialog) -> int:
    return int(getattr(dialog, '_user_width', 0) or 0)


def _floor(dialog) -> int:
    dialog.layout().activate()
    return int(dialog.minimumSizeHint().width())


@pytest.mark.parametrize('start', ['13px', '26px'])
@pytest.mark.parametrize('name', NAMES)
def test_user_width_holds_across_live_font_changes(
        name, start, window, qapp, monkeypatch, avail, official):
    dialog = _open(name, start, window, qapp, monkeypatch)
    try:
        dialog.resize(USER, dialog.height())
        _settle(qapp)
        assert _uw(dialog) == USER, (name, dialog.width())
        steps = ('26px', '13px') if start == '13px' else ('13px', '26px', '13px')
        for spec in steps:
            _live(qapp, spec)
            assert _uw(dialog) == USER, (name, spec, dialog.width())
            assert dialog.width() == max(USER, _floor(dialog)), (
                name, spec, dialog.width(), _floor(dialog))
    finally:
        _close(dialog, qapp)


@pytest.mark.parametrize('name', NAMES)
def test_user_width_narrower_than_the_floor_is_floored(
        name, window, qapp, monkeypatch, avail, official):
    dialog = _open(name, '13px', window, qapp, monkeypatch)
    try:
        narrow = max(_floor(dialog), int(dialog.minimumWidth())) + 4
        dialog.resize(narrow, dialog.height())
        _settle(qapp)
        assert _uw(dialog) == narrow, (name, dialog.width(), _uw(dialog))
        _live(qapp, '26px')
        # The 26 px layout minimum is wider than a 13 px width at most
        # DPI / font cells; there the floor wins, else the user width.
        assert dialog.width() == max(narrow, _floor(dialog)), (
            name, dialog.width(), narrow, _floor(dialog))
        assert _uw(dialog) == narrow, name
    finally:
        _close(dialog, qapp)


@pytest.mark.parametrize('name', NAMES)
def test_user_width_is_screen_capped(
        name, window, qapp, monkeypatch, avail, official):
    dialog = _open(name, '13px', window, qapp, monkeypatch)
    try:
        dialog.resize(900, dialog.height())
        _settle(qapp)
        assert _uw(dialog) == 900, (name, dialog.width())
        avail.side = 533
        _live(qapp, '26px')
        frame = dialog.frameGeometry()
        assert frame.width() <= 533, (name, frame.width())
        assert frame.left() >= 0 and frame.right() < 533, (name, frame)
    finally:
        _close(dialog, qapp)


@pytest.mark.parametrize('name', NAMES)
def test_no_user_width_is_invented(
        name, window, qapp, monkeypatch, avail, official):
    fresh = _open(name, '13px', window, qapp, monkeypatch)
    fresh_w = fresh.width()
    _close(fresh, qapp)
    dialog = _open(name, '13px', window, qapp, monkeypatch)
    try:
        assert dialog.width() == fresh_w, name
        for spec in ('26px', '13px'):
            _live(qapp, spec)
            assert _uw(dialog) == 0, (name, spec, _uw(dialog))
        assert dialog.width() == fresh_w, (name, dialog.width(), fresh_w)
    finally:
        _close(dialog, qapp)


@pytest.mark.parametrize('name', ['Linked Curves'])
def test_note_reaches_its_height_at_the_user_width(
        name, window, qapp, monkeypatch, avail, official):
    dialog = _open(name, '13px', window, qapp, monkeypatch)
    try:
        dialog.resize(USER, dialog.height())
        _settle(qapp)
        _live(qapp, '26px')
        note = getattr(dialog, '_note', None)
        assert note is not None and note.text(), name
        need = int(note.heightForWidth(note.width()))
        scroll = getattr(dialog, '_note_scroll', None)
        content = scroll.widget().height() if scroll is not None else 0
        assert note.height() >= need or content >= need, (
            name, note.height(), need)
    finally:
        _close(dialog, qapp)
