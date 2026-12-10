"""Owned reject() failsafes for Ctrl+K e2e palette drives.

A drive arms a failsafe that rejects any visible QDialog if the drive
hangs. The stock ``QTimer.singleShot(8000, failsafe)`` cannot be
stopped: on a loaded hardware worker it outlived its drive and rejected
the next test's command palette or dialog (``pal_visible`` False). An
owned timer that is stopped when the drive returns cannot leak.

Same pattern, timeout and object name as #4122's ``guard`` and #4178's
``arm_dialog_failsafe``, so ``findChildren(QTimer, FAILSAFE_OBJECT_NAME)``
sees every live failsafe.
"""
from __future__ import annotations

from contextlib import contextmanager

FAILSAFE_MS = 8000
FAILSAFE_OBJECT_NAME = 'e2e_dialog_failsafe'


def arm_failsafe(callback, timeout_ms=FAILSAFE_MS):
    """Start an owned single-shot timer that calls ``callback``."""
    from PyQt6.QtCore import QTimer
    from PyQt6.QtWidgets import QApplication

    timer = QTimer(QApplication.instance())
    timer.setObjectName(FAILSAFE_OBJECT_NAME)
    timer.setSingleShot(True)
    timer.timeout.connect(callback)
    timer.start(max(1, int(timeout_ms)))
    return timer


def disarm_failsafe(timer) -> None:
    """Stop and delete a timer from :func:`arm_failsafe`."""
    timer.stop()
    timer.deleteLater()


@contextmanager
def owned_failsafe(callback, timeout_ms=FAILSAFE_MS):
    """Arm a failsafe for the ``with`` body and stop it on the way out,
    also when the body raises."""
    timer = arm_failsafe(callback, timeout_ms)
    try:
        yield timer
    finally:
        disarm_failsafe(timer)
