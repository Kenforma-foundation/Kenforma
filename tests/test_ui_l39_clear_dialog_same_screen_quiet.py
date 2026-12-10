"""#4380 UXC MED: a same-size screen signal is not a screen change.

At 26 px each repeated ``availableGeometryChanged`` for the same
screen and the same availableGeometry re-ran the wrapped relayout, and
Component Linear Pattern's height bounced 524 <-> 787 over eight
emits at the 1000 cap. ``_refit_for_screen`` now returns early when
the screen name and availableGeometry match the last fit. A genuine
change after the quiet emits still refits.
"""

from __future__ import annotations

import os

import pytest

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

from ._qt import require_qt  # noqa: E402

require_qt()

from PyQt6.QtCore import QObject, QEvent, QRect  # noqa: E402

from tests.test_ui_l39_clear_dialog_font import (  # noqa: E402
    CONSUMERS, _apply_app_typography, _official_13px,
)
from tests.test_ui_l39_clear_dialog_screen_refit import (  # noqa: E402,F401
    BIG, SHORT, _close, _fresh_width, _grow, _open, _settle, avail, chrome,
    qapp,
)

IDS = [name for name, _ in CONSUMERS]


class _Resizes(QObject):
    def __init__(self):
        super().__init__()
        self.count = 0

    def eventFilter(self, obj, event):  # noqa: N802
        if event.type() == QEvent.Type.Resize:
            self.count += 1
        return False


def _same_size_emits(dialog, qapp, side, n=8):
    for _ in range(n):
        dialog.screen().availableGeometryChanged.emit(QRect(0, 0, side, side))
        _settle(qapp, 4)


@pytest.mark.parametrize('typography', [None, '14pt', '26px'],
                         ids=['13px', '14pt', '26px'])
@pytest.mark.parametrize('name,builder', CONSUMERS, ids=IDS)
def test_same_size_signals_do_not_resize(name, builder, typography, qapp,
                                         chrome, avail):
    avail.side = SHORT
    dialog = _open(builder, qapp)
    try:
        if typography:
            _apply_app_typography(qapp, typography)
            _settle(qapp, 10)
        _grow(dialog, qapp, avail, BIG)
        before = (dialog.width(), dialog.height())
        spy = _Resizes()
        dialog.installEventFilter(spy)
        try:
            _same_size_emits(dialog, qapp, BIG)
        finally:
            dialog.removeEventFilter(spy)
        assert spy.count == 0, (name, typography, spy.count)
        assert (dialog.width(), dialog.height()) == before
    finally:
        _close(dialog, qapp)
        _official_13px(qapp)
        _settle(qapp)


@pytest.mark.parametrize('name,builder', CONSUMERS, ids=IDS)
def test_a_real_change_after_quiet_signals_still_refits(name, builder, qapp,
                                                        chrome, avail):
    # Same-size emits on the short screen must not stop the later grow
    # from reaching a fresh open's width.
    fresh_w = _fresh_width(builder, qapp, avail, BIG, None)
    _official_13px(qapp)
    _settle(qapp)
    avail.side = SHORT
    dialog = _open(builder, qapp)
    try:
        _same_size_emits(dialog, qapp, SHORT)
        _grow(dialog, qapp, avail, BIG)
        assert dialog.width() == fresh_w, (name, dialog.width(), fresh_w)
    finally:
        _close(dialog, qapp)


@pytest.mark.parametrize('side', [SHORT, BIG], ids=['533', '1000'])
@pytest.mark.parametrize('typography', [None, '14pt', '26px'],
                         ids=['13px', '14pt', '26px'])
@pytest.mark.parametrize('name,builder', CONSUMERS, ids=IDS)
def test_first_same_size_signal_after_open_is_quiet(name, builder, typography,
                                                    side, qapp, chrome, avail):
    # showEvent seeds the screen key, so the very first same-size
    # signal after a fresh open is already quiet (#4396 UI FU Q5).
    avail.side = side
    if typography:
        _apply_app_typography(qapp, typography)
        _settle(qapp, 10)
    dialog = _open(builder, qapp)
    try:
        assert dialog._screen_key == dialog._current_screen_key()
        before = (dialog.width(), dialog.height())
        spy = _Resizes()
        dialog.installEventFilter(spy)
        try:
            _same_size_emits(dialog, qapp, side, n=1)
        finally:
            dialog.removeEventFilter(spy)
        assert spy.count == 0, (name, typography, side, spy.count)
        assert (dialog.width(), dialog.height()) == before
    finally:
        _close(dialog, qapp)
        _official_13px(qapp)
        _settle(qapp)
