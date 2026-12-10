"""
kenforma.ui.row_keys
====================
One helper for list and tree rows that answer a key the way they
already answer a click or a button.

Item views ignore Return / Enter (they emit ``activated`` and let the
key go on), and they do nothing on Delete. A row that only answers a
click, a double-click or a Remove button therefore cannot be used from
the keyboard, and an ignored key travels on to the dock's or dialog's
parents. :func:`on_row_keys` watches one view: a plain press (keypad
allowed, no Ctrl / Alt / Meta) of one of ``keys``, while no cell editor
is open, runs ``action`` and stops there. A held key's auto-repeats are
accepted and do nothing: one press is one action (a held Delete must not
remove row after row, a held Enter must not copy or insert again).

Pass a button's ``click`` as ``action`` to mirror the button exactly:
``QAbstractButton.click`` does nothing while the button is disabled.
"""

from __future__ import annotations

from typing import Callable, Iterable

from PyQt6.QtCore import QEvent, QObject, Qt
from PyQt6.QtWidgets import QAbstractItemView

__all__ = ['DELETE_KEYS', 'ENTER_KEYS', 'RowKeys', 'on_row_keys']

ENTER_KEYS = (Qt.Key.Key_Return, Qt.Key.Key_Enter)
DELETE_KEYS = (Qt.Key.Key_Delete, Qt.Key.Key_Backspace)

_ALLOWED = Qt.KeyboardModifier.KeypadModifier


class RowKeys(QObject):
    """Event filter owned by ``view``; see :func:`on_row_keys`."""

    def __init__(self, view: QAbstractItemView, keys: Iterable,
                 action: Callable[[], object]):
        super().__init__(view)
        self._view = view
        self._keys = tuple(keys)
        self._action = action
        view.installEventFilter(self)

    def eventFilter(self, obj, event) -> bool:
        if (obj is self._view
                and event.type() == QEvent.Type.KeyPress
                and event.key() in self._keys
                and not (event.modifiers() & ~_ALLOWED)
                and self._view.state()
                != QAbstractItemView.State.EditingState):
            if not event.isAutoRepeat():
                self._action()
            event.accept()
            return True
        return False


def on_row_keys(view: QAbstractItemView, keys: Iterable,
                action: Callable[[], object]) -> RowKeys:
    """Run ``action`` on a plain press of ``keys`` on ``view``.

    A matching plain press is consumed, and so are its auto-repeats
    (they run nothing). A key with Ctrl / Alt / Meta, or any key while a
    cell editor is open, passes through. An action that moves focus
    must restore focus itself.
    """
    return RowKeys(view, keys, action)
