"""#4424 FU (b): a user width through 13 -> 26 -> 13 px, by value (option A).

Lead 2 ruling (2026-11-26 04:39 CT, option A): at 26 px the frame grows
to whatever the dialog needs to show its content unclipped (measured on
a dialog whose user width is its 13 px layout minimum), capped at the
screen.
A wider stored user width is kept. ``_user_width`` keeps the stored
value, so at 13 px the frame returns to it exactly when the 13 px floor
allows (else to that floor). #4424 only pinned
``width >= user`` at 26 px; these pins assert the exact width on both
branches for every consumer.

Clear Datum: a second dialog resized to 190 came back at 214 after
13 -> 26 -> 13 (r1008_). A stale 26 px minimum clamped the return and
``_snap_width_to_home`` skipped any dialog with a user width. It now
snaps a user width back too.
"""

from __future__ import annotations

import os

import pytest

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

from ._qt import require_qt  # noqa: E402

require_qt()

from tests.test_ui_l39_clear_dialog_font import (  # noqa: E402
    CONSUMERS, _apply_app_typography,
)
from tests.test_ui_l39_clear_dialog_screen_refit import (  # noqa: E402,F401
    BIG, IDS, _close, _open, _settle, avail, chrome, qapp,
)

#: Wider than every consumer's fresh 26 px width on a 1000 screen.
HIGH = 900
#: Consumers whose fresh 26 px width is wider than a just-above-13 px
#: user width by a margin (UXC #4424 Linear / Circular).
GROWS = ('Component Linear Pattern', 'Component Circular Pattern')


def _uw(dialog) -> int:
    return int(getattr(dialog, '_user_width', 0) or 0)


def _floor(dialog) -> int:
    dialog.layout().activate()
    return int(dialog.minimumSizeHint().width())


def _cap(dialog) -> int:
    return int(dialog._max_available_width())


def _live(qapp, spec):
    _apply_app_typography(qapp, spec)
    _settle(qapp, 10)


def _open_at(builder, qapp, avail, spec):
    avail.side = BIG
    _apply_app_typography(qapp, spec)
    _settle(qapp)
    return _open(builder, qapp)


def _need26(builder, qapp, avail) -> int:
    """What the dialog needs at 26 px to show its content unclipped.

    Measured on a separate dialog whose user width is its 13 px layout
    minimum (the narrowest width a user can set), so no user preference
    widens it. The constructor's 640 / 460 open request is a preferred
    size, not a need, and is not used.
    """
    dialog = _open_at(builder, qapp, avail, '13px')
    try:
        dialog.resize(_floor(dialog), dialog.height())
        _settle(qapp)
        _live(qapp, '26px')
        _assert_unclipped(dialog, 'need26')
        return int(dialog.width())
    finally:
        _live(qapp, '13px')
        _close(dialog, qapp)


def _assert_unclipped(dialog, tag):
    from PyQt6.QtWidgets import QCheckBox, QComboBox, QLabel, QPushButton
    assert dialog.width() >= _floor(dialog), (tag, dialog.width())
    for kind in (QLabel, QComboBox, QCheckBox, QPushButton):
        for child in dialog.findChildren(kind):
            if not child.isVisible() or (
                    isinstance(child, QLabel) and child.wordWrap()):
                continue
            if type(child).__name__ == 'ElidedComboBox':
                continue  # elides by design (Clear Tolerance 177 vs 178)
            need = int(child.minimumSizeHint().width())
            assert child.width() >= need, (
                tag, type(child).__name__, child.width(), need)


def _cycle(dialog, qapp, user, need26, name):
    assert _uw(dialog) == user, (name, dialog.width())
    for spec in ('26px', '13px', '26px', '13px'):
        _live(qapp, spec)
        assert _uw(dialog) == user, (name, spec, _uw(dialog))
        if spec == '26px':
            want = min(max(user, need26), _cap(dialog))
        else:
            # The user width, or the real 13 px floor if that is wider
            # (DejaVu Clear Datum: the combo's 122 px floor makes 194).
            want = max(user, _floor(dialog))
        assert dialog.width() == want, (
            name, spec, dialog.width(), user, need26)
        _assert_unclipped(dialog, (name, spec))


def _resized(builder, qapp, avail, width):
    dialog = _open_at(builder, qapp, avail, '13px')
    dialog.resize(width, dialog.height())
    _settle(qapp)
    return dialog


@pytest.mark.parametrize('name,builder', CONSUMERS, ids=IDS)
def test_user_width_below_26px_fit_grows_to_fit_then_returns(
        name, builder, qapp, chrome, avail):
    need26 = _need26(builder, qapp, avail)
    dialog = _open_at(builder, qapp, avail, '13px')
    try:
        user = _floor(dialog) + 4
        assert user < need26, (name, user, need26)  # the grow branch
        dialog.resize(user, dialog.height())
        _settle(qapp)
        assert dialog.width() == user, (name, dialog.width())
        _cycle(dialog, qapp, user, need26, name)
    finally:
        _close(dialog, qapp)


@pytest.mark.parametrize('name,builder', CONSUMERS, ids=IDS)
def test_user_width_above_26px_fit_is_kept(
        name, builder, qapp, chrome, avail):
    need26 = _need26(builder, qapp, avail)
    assert need26 < HIGH, (name, need26)  # the keep branch
    dialog = _resized(builder, qapp, avail, HIGH)
    try:
        assert dialog.width() == HIGH, (name, dialog.width())
        _cycle(dialog, qapp, HIGH, need26, name)
    finally:
        _close(dialog, qapp)


@pytest.mark.parametrize('name,builder', CONSUMERS, ids=IDS)
def test_second_open_user_width_returns_exactly(
        name, builder, qapp, chrome, avail):
    """r1008_: the second Clear Datum at 190 came back 214 at 13 px."""
    need26 = _need26(builder, qapp, avail)
    first = _open_at(builder, qapp, avail, '13px')
    try:
        _live(qapp, '26px')
        _live(qapp, '13px')
    finally:
        _close(first, qapp)
    dialog = _open_at(builder, qapp, avail, '13px')
    try:
        user = _floor(dialog) + 4
        dialog.resize(user, dialog.height())
        _settle(qapp)
        _cycle(dialog, qapp, user, need26, name)
    finally:
        _close(dialog, qapp)


def test_clear_datum_190_returns_190(qapp, chrome, avail):
    builder = dict(CONSUMERS)['Clear Datum']
    need26 = _need26(builder, qapp, avail)
    for _ in range(3):
        dialog = _resized(builder, qapp, avail, 190)
        try:
            assert dialog.width() == 190, dialog.width()
            _cycle(dialog, qapp, 190, need26, 'Clear Datum')
        finally:
            _close(dialog, qapp)


@pytest.mark.parametrize('name', GROWS)
def test_grow_case_values_on_linear_and_circular(name, qapp, chrome, avail):
    """Linear / Circular at user 500: 26 px is the need, 13 px is 500."""
    builder = dict(CONSUMERS)[name]
    need26 = _need26(builder, qapp, avail)
    assert need26 > 500, (name, need26)
    dialog = _resized(builder, qapp, avail, 500)
    try:
        _live(qapp, '26px')
        assert dialog.width() == min(need26, _cap(dialog)), (
            name, dialog.width(), need26)
        _live(qapp, '13px')
        assert dialog.width() == 500 and _uw(dialog) == 500, (
            name, dialog.width())
    finally:
        _close(dialog, qapp)


@pytest.mark.parametrize('name,builder', CONSUMERS, ids=IDS)
def test_return_to_13px_does_not_fight_the_floor(
        name, builder, qapp, chrome, avail):
    """The user-width snap never goes under the real 13 px floor.

    DejaVu Clear Datum: user 190 under a 194 floor ping-ponged
    190 <-> 194 about a dozen times per font change before the guard.
    """
    from PyQt6.QtCore import QEvent, QObject

    class _Count(QObject):
        widths: list

        def eventFilter(self, obj, event):  # noqa: N802
            if event.type() == QEvent.Type.Resize:
                self.widths.append(int(event.size().width()))
            return False

    dialog = _open_at(builder, qapp, avail, '13px')
    dialog.resize(_floor(dialog) + 4, dialog.height())
    _settle(qapp)
    counter = _Count()
    counter.widths = []
    try:
        user = _uw(dialog) or dialog.width()
        _live(qapp, '26px')
        dialog.installEventFilter(counter)
        _live(qapp, '13px')
        floor = _floor(dialog)
        shrinks = [w for a, w in zip(counter.widths, counter.widths[1:])
                   if w < a and w < floor]
        assert not shrinks, (name, user, floor, counter.widths)
    finally:
        dialog.removeEventFilter(counter)
        _close(dialog, qapp)
