"""
kenforma.ui.rib_dialog
======================
The small Place / Edit-rib form — thickness, side, and direction.

Qt. The decision of *what* to write lives on
:class:`~kenforma.ui.feature_edit.RibEdit` / 
:class:`~kenforma.ui.rib_place.RibPlacement`; this widget only
collects those fields. Tests that do not need a dialog stub
``KenformaMainWindow._ask_rib_edit`` / ``_ask_rib_place``.
"""

from __future__ import annotations

import math
import re
from typing import Optional

from PyQt6.QtCore import Qt, QTimer
from PyQt6.QtGui import QColor, QPalette
from PyQt6.QtWidgets import (
    QCheckBox, QComboBox, QDialog, QDialogButtonBox, QFormLayout,
    QLabel, QLayout, QLineEdit, QSizePolicy, QVBoxLayout, QWidget,
)

from kenforma.ui.elided_name import fit_name_label
from kenforma.ui.wrapped_label_fit import keep_wrapped_label_fitted

_GROUPING_COMMA = re.compile(r'^[+-]?\d{1,3}(,\d{3})+$')
_DECIMAL_COMMA = re.compile(r'^[+-]?\d+,\d+$')

DEFAULT_THICKNESS_BY_UNIT = {
    'mm': 2.0,
    'cm': 0.2,
    'm': 0.002,
    'inch': 0.08,
    'in': 0.08,
}

# SolidWorks Both sides = total T, stored as midplane. The kernel
# ``both`` (T each side, 2T total) stays as a stored API and is only
# offered when the feature already has it.
_SIDE_ROWS = (
    ('midplane', 'Both sides'),
    ('one', 'One side'),
)
_LEGACY_BOTH_ROW = ('both', 'Each side (2T)')
_DIRECTION_ROWS = (
    ('parallel', 'Parallel to sketch',
     'Thicken along the sketch normal and fill in the sketch plane '
     '(a gusset).'),
    ('normal', 'Normal to sketch',
     'Thicken in the sketch plane and fill along the sketch normal '
     '(a web).'),
)
_SKETCH_PROMPT = (
    'Pick an open sketch — a line or an open chain — then Rib.'
)
THICKNESS_NOT_FINITE = 'Rib thickness must be a finite number.'
_NOTE_ACCESSIBLE_NAME = 'Rib thickness reason'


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


def default_rib_thickness(unit: str = 'mm') -> float:
    """A sensible rib thickness for ``unit`` (2 mm / 0.08 inch)."""
    key = (unit or 'mm').strip().lower()
    if key in DEFAULT_THICKNESS_BY_UNIT:
        return DEFAULT_THICKNESS_BY_UNIT[key]
    return 2.0


def thickness_note(side: str, unit: str,
                   magnitude: Optional[float] = None) -> str:
    """How the typed thickness sits on the profile."""
    if side == 'one':
        if magnitude is None:
            return f'Thickness T on one side ({unit}).'
        return f'Thickness {magnitude:g} {unit} on one side.'
    if side == 'both':
        if magnitude is None:
            return f'T each side — total 2T ({unit}). Stored both-sides API.'
        return (
            f'{magnitude:g} {unit} each side '
            f'(total {2.0 * magnitude:g} {unit}).'
        )
    if magnitude is None:
        return f'Total thickness T, split equally ({unit}).'
    half = magnitude * 0.5
    return (
        f'Total thickness {magnitude:g} {unit} '
        f'(symmetric, {half:g} {unit} each side).'
    )


class RibDialog(QDialog):
    """Thickness, side, direction, and Flip side. Pre-filled from the feature."""

    def __init__(self, parent: Optional[QWidget] = None, *,
                 unit: str = 'mm',
                 thickness: Optional[float] = None,
                 thickness_side: str = 'midplane',
                 direction: str = 'parallel',
                 flip: bool = False,
                 title: str = 'Rib',
                 sketch_name: str = ''):
        super().__init__(parent)
        self.setWindowTitle(title)
        self._unit = unit
        self._refusal = ''
        self._refusal_hex = _refusal_color(self).name()

        self._thickness = QLineEdit()
        self._thickness.setObjectName('ribThickness')
        self._thickness.setPlaceholderText(f'Thickness ({unit})')
        self._thickness.setAccessibleName(f'Thickness ({unit})')
        from kenforma.ui._source_rewrite import display_magnitude
        self._original_thickness_text = ''
        if thickness is not None:
            shown = display_magnitude(thickness)
            self._thickness.setText(shown)
            self._original_thickness_text = shown
        self._thickness.textChanged.connect(self._on_thickness_changed)

        self._side = QComboBox()
        self._side.setObjectName('ribThicknessSide')
        for key, label in _SIDE_ROWS:
            self._side.addItem(label, key)
        if thickness_side == 'both':
            self._side.addItem(_LEGACY_BOTH_ROW[1], _LEGACY_BOTH_ROW[0])
        side_index = self._side.findData(thickness_side)
        if side_index >= 0:
            self._side.setCurrentIndex(side_index)
        self._side.currentIndexChanged.connect(self._sync_side)

        self._flip = QCheckBox('Flip side')
        self._flip.setObjectName('ribFlip')
        self._flip.setToolTip(
            'Put the thickness on the other side of the profile.')
        self._flip.setChecked(bool(flip))

        self._direction = QComboBox()
        self._direction.setObjectName('ribDirection')
        for key, label, tip in _DIRECTION_ROWS:
            self._direction.addItem(label, key)
            row = self._direction.count() - 1
            self._direction.setItemData(
                row, tip, Qt.ItemDataRole.ToolTipRole)
        dir_index = self._direction.findData(direction)
        if dir_index >= 0:
            self._direction.setCurrentIndex(dir_index)
        self._direction.currentIndexChanged.connect(self._sync_direction_tip)
        self._sync_direction_tip()

        self._sketch = QLabel('')
        self._sketch.setWordWrap(True)
        self._sketch.setObjectName('ribSketchName')
        # The rib's sketch name is typed text (Sk<b>&1); plain text keeps
        # <b> from being read as a tag.
        self._sketch.setTextFormat(Qt.TextFormat.PlainText)
        shown = (sketch_name or '').strip() or _SKETCH_PROMPT
        self._sketch.setText(shown)
        self._sketch.setToolTip(_SKETCH_PROMPT)
        if (sketch_name or '').strip():
            fit_name_label(self._sketch, shown)

        self._note = QLabel('')
        self._note.setWordWrap(True)
        policy = QSizePolicy(
            QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Minimum)
        policy.setHeightForWidth(True)
        self._note.setSizePolicy(policy)
        self._note.setObjectName('ribThicknessNote')
        self._fitting_note = False
        self._refusal_grown_height = None
        self._refit_pending = False
        self._note.setAccessibleName(_NOTE_ACCESSIBLE_NAME)
        self._note.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self._note.setTextInteractionFlags(
            Qt.TextInteractionFlag.TextSelectableByMouse
            | Qt.TextInteractionFlag.TextSelectableByKeyboard)

        form = QFormLayout()
        form.addRow('Sketch', self._sketch)
        thickness_label = QLabel(f'Thickness ({unit})')
        thickness_label.setBuddy(self._thickness)
        form.addRow(thickness_label, self._thickness)
        form.addRow('Thickness side', self._side)
        form.addRow('', self._flip)
        form.addRow('Direction', self._direction)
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
        self._sync_side()
        # A shown dialog does not re-run height-for-width: at 26 px the
        # wrapped prompt sat below its text, and the form took the rest of
        # the shortfall from the note (prompt cut at the top, note cut by
        # OK / Cancel). Grow-only fit on the prompt, as FeatureNameField does.
        keep_wrapped_label_fitted(self._sketch)

    def thickness_unchanged(self) -> bool:
        return (self._thickness.text().strip()
                == self._original_thickness_text)

    def thickness_magnitude(self) -> Optional[float]:
        text = self._thickness.text().strip()
        if not text:
            return None
        try:
            value = float(text)
        except ValueError:
            return None
        if not math.isfinite(value) or value <= 0.0:
            return None
        if self._saved_mm(value) is None:
            return None
        return value

    def thickness_side(self) -> str:
        return str(self._side.currentData() or 'midplane')

    def direction(self) -> str:
        return str(self._direction.currentData() or 'parallel')

    def flip(self) -> bool:
        return bool(self._flip.isChecked()) and self.thickness_side() == 'one'

    def accept(self) -> None:
        reason = self._thickness_refusal()
        if reason is not None:
            self._show_refusal(reason, self._thickness)
            return
        self._clear_refusal()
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

    def _thickness_needed(self) -> str:
        return f'Rib needs a thickness in {self._unit}.'

    def _not_a_number(self) -> str:
        return (
            f'Rib thickness must be a number in {self._unit}, '
            f'such as 2.5.'
        )

    def _converted_is_usable(self, value: float) -> bool:
        if not math.isfinite(value) or value <= 0.0:
            return False
        return self._saved_mm(value) is not None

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

    def _thickness_refusal(self) -> Optional[str]:
        text = self._thickness.text().strip()
        if not text:
            return self._thickness_needed()
        try:
            value = float(text)
        except ValueError:
            return self._non_numeric_refusal(text)
        if not math.isfinite(value):
            return THICKNESS_NOT_FINITE
        if value <= 0.0:
            return self._thickness_needed()
        if self._saved_mm(value) is None:
            return THICKNESS_NOT_FINITE
        return None

    def _saved_mm(self, value: float) -> Optional[float]:
        """Dialog units converted to millimetres, or None when that overflows."""
        from kenforma.ui.dimension_drag import _mm_per_unit

        per = _mm_per_unit((self._unit or 'mm').strip().lower())
        if per is None:
            per = 1.0
        try:
            saved = float(value) * float(per)
        except (TypeError, ValueError, OverflowError):
            return None
        if not math.isfinite(saved):
            return None
        return saved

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
        self._thickness.setAccessibleDescription(reason)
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
        self._thickness.setAccessibleDescription('')
        self._note.setMinimumHeight(0)
        self._sync_note()
        self._restore_layout_minimum()
        self._schedule_refit_after_refusal()

    def _on_thickness_changed(self, _text: str = '') -> None:
        if self._refusal:
            reason = self._thickness_refusal()
            if reason is None:
                self._clear_refusal()
            else:
                self._show_refusal(reason)
            return
        self._sync_note()

    def _sync_side(self) -> None:
        one = self.thickness_side() == 'one'
        self._flip.setVisible(one)
        self._flip.setEnabled(one)
        self._sync_note()

    def _sync_note(self) -> None:
        if self._refusal:
            return
        shown = thickness_note(
            self.thickness_side(), self._unit, self.thickness_magnitude())
        self._note.setText(shown)
        self._note.setAccessibleName('Rib thickness note')
        self._note.setAccessibleDescription(shown)
        self._thickness.setAccessibleDescription(shown)

    def _sync_direction_tip(self) -> None:
        tip = self._direction.currentData(Qt.ItemDataRole.ToolTipRole)
        self._direction.setToolTip(str(tip or ''))


def ask_rib_edit(parent: Optional[QWidget], edit, *, unit: str = 'mm'):
    """Modal form, pre-filled. None if the user cancels."""
    from kenforma.ui.feature_edit import RibEdit

    dialog = RibDialog(
        parent,
        unit=unit,
        thickness=getattr(edit, 'thickness', None),
        thickness_side=getattr(edit, 'thickness_side', 'midplane') or 'midplane',
        direction=getattr(edit, 'direction', 'parallel') or 'parallel',
        flip=bool(getattr(edit, 'flip', False)),
        title=f"Edit {getattr(edit, 'name', 'rib')}",
        sketch_name=getattr(edit, 'sketch', '') or '',
    )
    if dialog.exec() != QDialog.DialogCode.Accepted:
        return None
    return RibEdit(
        name=edit.name,
        thickness=dialog.thickness_magnitude(),
        thickness_side=dialog.thickness_side(),
        direction=dialog.direction(),
        flip=dialog.flip(),
        sketch=getattr(edit, 'sketch', '') or '',
        input_unit=unit,
        source_unit=getattr(edit, 'source_unit', '') or '',
        source_magnitude=getattr(edit, 'source_magnitude', None),
        thickness_unchanged=dialog.thickness_unchanged(),
    )


def ask_rib_place(parent: Optional[QWidget], *, sketch_name: str,
                  unit: str = 'mm'):
    """Modal Place-rib form. None if the user cancels.

    Returns ``(thickness, side, direction, flip)`` in ``unit``.
    """
    dialog = RibDialog(
        parent,
        unit=unit,
        thickness=default_rib_thickness(unit),
        title='Rib',
        sketch_name=sketch_name,
    )
    if dialog.exec() != QDialog.DialogCode.Accepted:
        return None
    return (
        dialog.thickness_magnitude(),
        dialog.thickness_side(),
        dialog.direction(),
        dialog.flip(),
    )
