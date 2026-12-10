"""
kenforma.ui.draft_dialog
========================
The small draft form — angle, plus the faces / direction /
neutral the call already names or the face the menu just
picked (chrome; they stay put). Not a SolidWorks Property
Manager clone.

Qt. The decision of *what* to write lives on
:class:`~kenforma.ui.feature_edit.DraftEdit` (edit) or
:class:`~kenforma.ui.draft_place.DraftPlacement` (place);
this widget only collects the angle. Tests that do not need
a dialog stub ``KenformaMainWindow._ask_draft_edit`` /
``_ask_draft_place``.
"""

from __future__ import annotations

import math
import re
from typing import Optional

from PyQt6.QtCore import Qt, QTimer
from PyQt6.QtGui import QColor, QPalette
from PyQt6.QtWidgets import (
    QDialog, QDialogButtonBox, QFormLayout, QLabel, QLayout, QLineEdit,
    QSizePolicy, QVBoxLayout, QWidget,
)
from kenforma.ui.form_gap import follow_chrome_gap

_GROUPING_COMMA = re.compile(r'^[+-]?\d{1,3}(,\d{3})+$')
_DECIMAL_COMMA = re.compile(r'^[+-]?\d+,\d+$')

ANGLE_NOT_FINITE = 'Draft angle must be a finite number.'
_NOTE_ACCESSIBLE_NAME = 'Draft angle reason'


def _refusal_color(widget: QWidget) -> QColor:
    """Ink that stays ≥ 3:1 on the live Window, not the construct palette.

    A lightness cutoff sampled at construct time picks ``#8B1A1A``
    against Fusion's light palette; xdist/hardware then polish the
    same dialog onto Kenforma panels ``#0E1A30``. That pair is 1.87:1.
    Score each ink by its worst contrast on this widget and its
    parents, and keep the more readable one.
    """
    from kenforma.ui.theme import contrast_ratio, current_theme

    surfaces = []
    node = widget
    while node is not None:
        pal = node.palette()
        surfaces.append(pal.color(QPalette.ColorRole.Window).name())
        node = node.parentWidget()
    dark = '#8B1A1A'
    light = current_theme().error
    dark_min = min(contrast_ratio(dark, bg) for bg in surfaces)
    light_min = min(contrast_ratio(light, bg) for bg in surfaces)
    if light_min > dark_min:
        return QColor(light)
    return QColor(dark)


class DraftDialog(QDialog):
    """Angle plus the existing faces / pull / neutral, pre-filled."""

    def __init__(self, parent: Optional[QWidget] = None, *,
                 unit: str = 'degree', angle: Optional[float] = None,
                 faces=(), direction: str = '', neutral: str = '',
                 title: str = 'Edit draft',
                 taken_names=None):
        super().__init__(parent)
        self.setWindowTitle(title)
        self._unit = unit
        self._refusal = ''
        self._refusal_hex = _refusal_color(self).name()

        from kenforma.ui.feature_edit import (
            format_draft_direction, format_draft_faces, format_draft_neutral,
        )
        self._faces = QLabel(format_draft_faces(faces))
        self._faces.setWordWrap(True)
        self._faces.setObjectName('draftFacesNote')
        self._faces.setTextFormat(Qt.TextFormat.PlainText)

        self._direction = QLabel(format_draft_direction(direction))
        self._direction.setWordWrap(True)
        self._direction.setObjectName('draftDirectionNote')
        self._direction.setTextFormat(Qt.TextFormat.PlainText)

        self._neutral = QLabel(format_draft_neutral(neutral))
        self._neutral.setWordWrap(True)
        self._neutral.setObjectName('draftNeutralNote')
        self._neutral.setTextFormat(Qt.TextFormat.PlainText)

        self._angle = QLineEdit()
        self._angle.setObjectName('draftAngle')
        self._angle.setPlaceholderText(f'Angle ({unit})')
        self._angle.setAccessibleName(f'Angle ({unit})')
        from kenforma.ui._source_rewrite import display_magnitude
        self._original_angle_text = ''
        if angle is not None:
            shown = display_magnitude(angle)
            self._angle.setText(shown)
            self._original_angle_text = shown
        self._angle.textChanged.connect(self._on_angle_changed)

        self._note = QLabel('')
        self._note.setWordWrap(True)
        policy = QSizePolicy(
            QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Minimum)
        policy.setHeightForWidth(True)
        self._note.setSizePolicy(policy)
        self._note.setObjectName('draftAngleNote')
        self._fitting_note = False
        self._refusal_grown_height = None
        self._refit_pending = False
        self._note.setAccessibleName(_NOTE_ACCESSIBLE_NAME)
        self._note.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self._note.setTextInteractionFlags(
            Qt.TextInteractionFlag.TextSelectableByMouse
            | Qt.TextInteractionFlag.TextSelectableByKeyboard)

        form = QFormLayout()
        follow_chrome_gap(form, self)
        form.addRow('Faces', self._faces)
        form.addRow('Direction', self._direction)
        form.addRow('Neutral', self._neutral)
        angle_label = QLabel(f'Angle ({unit})')
        angle_label.setBuddy(self._angle)
        form.addRow(angle_label, self._angle)
        form.addRow('', self._note)

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok
            | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)

        layout = QVBoxLayout(self)
        layout.addLayout(form)
        layout.addStretch(1)
        layout.addWidget(buttons)
        layout.setSizeConstraint(QLayout.SizeConstraint.SetMinimumSize)

        self._name_field = None
        if taken_names is not None:
            from kenforma.ui.feature_name_field import FeatureNameField
            self._name_field = FeatureNameField(
                self, form, buttons, taken_names, allow_blank=True)

    def _chosen_name(self) -> str:
        if self._name_field is None:
            return ''
        return self._name_field.text()

    def angle_unchanged(self) -> bool:
        return self._angle.text().strip() == self._original_angle_text

    def angle_magnitude(self) -> Optional[float]:
        text = self._angle.text().strip()
        if not text:
            return None
        try:
            value = float(text)
        except ValueError:
            return None
        if not math.isfinite(value):
            return None
        if value == 0.0:
            return None
        if self._angle_out_of_range(value):
            return None
        return value

    def _angle_out_of_range(self, value: float) -> bool:
        from kenforma.ui._source_rewrite import convert_magnitude
        from kenforma.ui.picking import Refusal
        deg = convert_magnitude(value, self._unit, 'degree')
        if not isinstance(deg, Refusal):
            return abs(float(deg)) >= 90.0
        if self._unit in ('radian', 'rad'):
            return abs(value) >= math.pi / 2.0
        return abs(value) >= 90.0

    def accept(self) -> None:
        reason = self._angle_refusal()
        if reason is not None:
            self._show_refusal(reason, self._angle)
            return
        self._clear_refusal()
        if self._name_field is not None and self._name_field.refuse():
            return
        super().accept()

    def showEvent(self, event) -> None:
        super().showEvent(event)
        if self._refusal:
            self._paint_refusal_ink()
            self._ensure_note_height()

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        if self._refusal:
            self._ensure_note_height()

    def _angle_needed(self) -> str:
        return (
            f'Draft needs a non-zero angle in {self._unit}, '
            f'inside ±90 degrees.'
        )

    def _not_a_number(self) -> str:
        unit = (self._unit or '').strip().lower()
        example = '0.5' if unit in ('radian', 'rad') else '3'
        return (
            f'Draft angle must be a number in {self._unit}, '
            f'such as {example}.'
        )

    def _converted_is_usable(self, value: float) -> bool:
        if not math.isfinite(value) or value == 0.0:
            return False
        return not self._angle_out_of_range(value)

    def _non_numeric_refusal(self, text: str) -> str:
        if not _GROUPING_COMMA.match(text) and _DECIMAL_COMMA.match(text):
            pointed = text.replace(',', '.')
            try:
                converted = float(pointed)
            except ValueError:
                converted = None
            if converted is not None and self._converted_is_usable(converted):
                return (
                    f'Use a point for decimals: {pointed}, not {text}.'
                )
        return self._not_a_number()

    def _angle_refusal(self) -> Optional[str]:
        text = self._angle.text().strip()
        if not text:
            return self._angle_needed()
        try:
            value = float(text)
        except ValueError:
            return self._non_numeric_refusal(text)
        if not math.isfinite(value):
            return ANGLE_NOT_FINITE
        if value == 0.0:
            return self._angle_needed()
        if self._angle_out_of_range(value):
            return self._angle_needed()
        return None

    def _paint_refusal_ink(self) -> None:
        self._refusal_hex = _refusal_color(self).name()
        self._note.setStyleSheet(
            f'color: {self._refusal_hex}; font-weight: 600;')

    def _show_refusal(self, reason: str,
                      field: Optional[QLineEdit] = None) -> None:
        self._refusal = reason
        self._note.setText(reason)
        self._note.setAccessibleName(_NOTE_ACCESSIBLE_NAME)
        self._note.setAccessibleDescription(reason)
        self._paint_refusal_ink()
        self._angle.setAccessibleDescription(reason)
        if field is not None:
            field.setFocus()
        if self.isVisible():
            self._ensure_note_height()

    def _layout_minimum_height(self) -> int:
        layout = self.layout()
        if layout is not None:
            layout.activate()
            return max(layout.minimumSize().height(), 1)
        return max(self.minimumSizeHint().height(), 1)

    def _restore_layout_minimum(self) -> None:
        if not self._note.text():
            self._note.setMinimumHeight(0)
        self.setMinimumHeight(self._layout_minimum_height())
        self.updateGeometry()

    def _schedule_refit_after_refusal(self) -> None:
        grown = self._refusal_grown_height
        if grown is None or self.height() != grown:
            self._refusal_grown_height = None
            return
        if self._refit_pending:
            return
        self._refit_pending = True
        QTimer.singleShot(0, self._refit_after_refusal)

    def _refit_after_refusal(self) -> None:
        self._refit_pending = False
        grown = self._refusal_grown_height
        self._refusal_grown_height = None
        try:
            self.isVisible()
        except RuntimeError:
            return
        if self._refusal or grown is None:
            return
        if self.height() != grown:
            return
        self._restore_layout_minimum()
        self.resize(self.width(), self.sizeHint().height())

    def _ensure_note_height(self) -> None:
        if self._fitting_note:
            return
        self._fitting_note = True
        try:
            note = self._note
            if not note.text():
                self._restore_layout_minimum()
                self._schedule_refit_after_refusal()
                return
            before_h = self.height()
            layout = self.layout()
            if layout is not None:
                layout.activate()
            width = max(note.width(), 1)
            needed = note.heightForWidth(width)
            if needed > 0:
                note.setMinimumHeight(needed)
            if layout is not None:
                layout.activate()
            hint = self.minimumSizeHint()
            min_h = max(hint.height(), 1)
            self.setMinimumHeight(min_h)
            target_w = max(self.width(), hint.width())
            target_h = max(self.height(), hint.height())
            buttons = self.findChild(QDialogButtonBox)
            if buttons is not None:
                note_bottom = note.mapTo(
                    self, note.rect().bottomRight()).y()
                button_top = buttons.mapTo(
                    self, buttons.rect().topLeft()).y()
                if note_bottom >= button_top:
                    target_h = max(
                        target_h,
                        self.height() + (note_bottom - button_top + 1))
            self.setMinimumHeight(max(self.minimumHeight(), target_h, 1))
            if self.width() < target_w or self.height() < target_h:
                self.resize(target_w, target_h)
            if self.height() > before_h:
                self._refusal_grown_height = self.height()
        finally:
            self._fitting_note = False

    def _clear_refusal(self) -> None:
        self._refusal = ''
        self._note.setStyleSheet('')
        self._note.clear()
        self._note.setAccessibleName(_NOTE_ACCESSIBLE_NAME)
        self._note.setAccessibleDescription('')
        self._angle.setAccessibleDescription('')
        self._restore_layout_minimum()
        self._schedule_refit_after_refusal()

    def _on_angle_changed(self, _text: str = '') -> None:
        if not self._refusal:
            return
        reason = self._angle_refusal()
        if reason is None:
            self._clear_refusal()
        else:
            self._show_refusal(reason)


def ask_draft_place(parent: Optional[QWidget], face: str, *,
                    unit: str = 'degree', direction: str = '+Z',
                    taken_names=None):
    """Modal Place-draft form. None if the user cancels.

    Reuses :class:`DraftDialog`; the face and pull stay put. The
    returned record is a :class:`~kenforma.ui.draft_place.DraftPlacement`.
    """
    from kenforma.ui.draft_place import DEFAULT_DIRECTION, DraftPlacement

    pull = (direction or DEFAULT_DIRECTION).strip() or DEFAULT_DIRECTION
    dialog = DraftDialog(
        parent,
        unit=unit or 'degree',
        faces=(face,) if face else (),
        direction=pull,
        title='Draft face',
        taken_names=taken_names,
    )
    if dialog.exec() != QDialog.DialogCode.Accepted:
        return None
    return DraftPlacement(
        face=face,
        angle=dialog.angle_magnitude(),
        direction=pull,
        angle_unit=unit or 'degree',
        name=dialog._chosen_name(),
    )


def ask_draft_edit(parent: Optional[QWidget], edit, *, unit: str = 'degree'):
    """Modal form, pre-filled. None if the user cancels.

    ``edit`` is a :class:`~kenforma.ui.feature_edit.DraftEdit`. The
    returned record keeps the feature's name, faces, direction, and
    neutral; the form only collects angle.
    """
    from kenforma.ui.feature_edit import DraftEdit

    dialog = DraftDialog(
        parent,
        unit=unit or getattr(edit, 'angle_unit', 'degree') or 'degree',
        angle=getattr(edit, 'angle', None),
        faces=getattr(edit, 'faces', ()) or (),
        direction=getattr(edit, 'direction', '') or '',
        neutral=getattr(edit, 'neutral', '') or '',
        title=f"Edit {getattr(edit, 'name', 'draft')}",
    )
    if dialog.exec() != QDialog.DialogCode.Accepted:
        return None
    return DraftEdit(
        name=edit.name,
        angle=dialog.angle_magnitude(),
        angle_unit=unit or getattr(edit, 'angle_unit', 'degree'),
        faces=getattr(edit, 'faces', ()) or (),
        direction=getattr(edit, 'direction', '') or '',
        neutral=getattr(edit, 'neutral', '') or '',
        input_unit=unit or getattr(edit, 'input_unit', '') or getattr(
            edit, 'angle_unit', 'degree'),
        source_unit=getattr(edit, 'source_unit', '') or '',
        source_magnitude=getattr(edit, 'source_magnitude', None),
        angle_unchanged=dialog.angle_unchanged(),
    )
