"""A double spin box that shows no insignificant trailing zeros.

Display only: ``0.0050000`` shows as ``0.005``, ``12.5000`` as ``12.5``
and ``0.0000`` as ``0``, the same trim as the other trimmed readouts in
``kenforma/ui`` (``rstrip('0').rstrip('.')``, no forced decimal).
``value()``, ``valueFromText`` and ``decimals()`` are Qt's own, so stored
values and emitted literals do not change. ``sizeHint`` and
``minimumSizeHint`` are measured on the untrimmed text, so a dialog is
laid out exactly as with a plain ``QDoubleSpinBox``.
"""
from __future__ import annotations

from PyQt6.QtWidgets import QDoubleSpinBox


class TrimmedDoubleSpinBox(QDoubleSpinBox):
    """``QDoubleSpinBox`` whose shown text drops trailing zeros."""

    _sizing = False

    def textFromValue(self, value: float) -> str:  # noqa: N802 (Qt)
        text = super().textFromValue(value)
        if self._sizing:
            return text
        point = self.locale().decimalPoint()
        if point and point in text:
            text = text.rstrip('0').rstrip(point)
        return text

    def sizeHint(self):  # noqa: N802 (Qt)
        self._sizing = True
        try:
            return super().sizeHint()
        finally:
            self._sizing = False

    def minimumSizeHint(self):  # noqa: N802 (Qt)
        self._sizing = True
        try:
            return super().minimumSizeHint()
        finally:
            self._sizing = False
