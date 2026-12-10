"""
kenforma.ui.boolean_dialog
==========================
One-click Hour-path boolean — Union enabled; Difference and
Intersection shown disabled on this part (no overlap with Pad).

Qt. The decision of *which* Wave 209 op to write lives next to
the tour (:func:`~kenforma.ui.hour_path.rewrite_boolean_op`);
this widget only collects the verb. Tests that do not need a
dialog stub ``KenformaMainWindow._ask_boolean_edit``.
"""

from __future__ import annotations

from typing import Optional, Sequence

from PyQt6.QtCore import QEvent, QTimer
from PyQt6.QtWidgets import (
    QDialog, QDialogButtonBox, QLabel, QRadioButton, QVBoxLayout,
    QWidget,
)

from kenforma.ui.dialog_row_fit import clamp_frame_to_available, fit_to_font
from kenforma.ui.hour_path import (
    BOOLEAN_DISABLED_TOOLTIP,
    BOOLEAN_DISABLED_VERBS,
    BOOLEAN_VERBS,
    REAL_BOOLEAN,
)


class BooleanDialog(QDialog):
    """Three verbs. Union is the enabled pick on the hour-path part."""

    def __init__(self, parent: Optional[QWidget] = None, *,
                 op: str = 'union',
                 verbs: Sequence[str] = BOOLEAN_VERBS,
                 disabled: Sequence[str] = BOOLEAN_DISABLED_VERBS,
                 disabled_tooltip: str = BOOLEAN_DISABLED_TOOLTIP):
        super().__init__(parent)
        self.setWindowTitle('Boolean')
        self._buttons: list[QRadioButton] = []
        blocked = {v.lower() for v in disabled}

        note = QLabel(REAL_BOOLEAN)
        note.setWordWrap(True)
        note.setObjectName('booleanOpNote')

        layout = QVBoxLayout(self)
        layout.addWidget(note)
        wanted = (op or 'union').lower()
        if wanted in blocked:
            wanted = 'union'
        for verb in verbs:
            btn = QRadioButton(verb)
            btn.setObjectName(f'booleanOp{verb}')
            if verb.lower() in blocked:
                btn.setEnabled(False)
                btn.setToolTip(disabled_tooltip)
            elif verb.lower() == wanted:
                btn.setChecked(True)
            self._buttons.append(btn)
            layout.addWidget(btn)
        if not any(b.isChecked() for b in self._buttons) and self._buttons:
            for btn in self._buttons:
                if btn.isEnabled():
                    btn.setChecked(True)
                    break

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok
            | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def chosen_op(self) -> str:
        for btn in self._buttons:
            if btn.isChecked() and btn.isEnabled():
                return btn.text().lower()
        return 'union'

    def changeEvent(self, event) -> None:
        super().changeEvent(event)
        if event.type() == QEvent.Type.FontChange:
            # Once every row has the new chrome font (Qt sends the change
            # to the dialog and its rows in no fixed order), as Fillet.
            QTimer.singleShot(0, self._fit_to_font)

    def _fit_to_font(self) -> None:
        # A shown dialog takes the size a fresh open at this font gets,
        # moved / clamped onto the screen (both axes).
        fit_to_font(
            self, reset_minimum=True, clamp_width=True, activate=True)

    def _clamp_frame_to_available(self) -> None:
        clamp_frame_to_available(
            self, reset_minimum=True, clamp_width=True, activate=True)


def ask_boolean_edit(
    parent: Optional[QWidget],
    current: str = 'union',
    *,
    verbs: Sequence[str] = BOOLEAN_VERBS,
    disabled: Sequence[str] = BOOLEAN_DISABLED_VERBS,
    disabled_tooltip: str = BOOLEAN_DISABLED_TOOLTIP,
) -> Optional[str]:
    """Modal picker. Difference and Intersection are disabled here."""
    dialog = BooleanDialog(
        parent, op=current, verbs=verbs,
        disabled=disabled, disabled_tooltip=disabled_tooltip,
    )
    if dialog.exec() != QDialog.DialogCode.Accepted:
        return None
    return dialog.chosen_op()
