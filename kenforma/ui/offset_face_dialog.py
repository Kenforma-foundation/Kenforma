"""
kenforma.ui.offset_face_dialog
==============================
The small offset-face form — distance and the face the menu
just picked.
"""

from __future__ import annotations

import math
from typing import Optional

from PyQt6.QtCore import Qt
from PyQt6.QtGui import QColor, QPalette
from PyQt6.QtWidgets import (
    QDialog, QDialogButtonBox, QFormLayout, QLabel, QLineEdit,
    QSizePolicy, QVBoxLayout, QWidget,
)

from kenforma.ui._numeric_text import decimal_comma_hint, normalize_numeric_text
from kenforma.ui.fillet_dialog import (
    _apply_wrapping_note_policy, _fit_wrapping_note,
)
from kenforma.ui.form_gap import follow_chrome_gap


NORMAL_GUIDANCE = 'Positive is along the face normal.'
DISTANCE_NOT_FINITE = (
    'Offset face distance must be a finite number. '
    'Type a non-zero distance in {unit}.'
)
DISTANCE_NEEDED = (
    'Offset face needs a non-zero distance in {unit}.'
)
_REASON_ACCESSIBLE_NAME = 'Offset face distance reason'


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


def _reason_label(parent: QWidget, object_name: str) -> QLabel:
    note = QLabel('')
    note.setWordWrap(True)
    _apply_wrapping_note_policy(note)
    note.setObjectName(object_name)
    note.setAccessibleName(_REASON_ACCESSIBLE_NAME)
    note.setTextInteractionFlags(
        Qt.TextInteractionFlag.TextSelectableByMouse
        | Qt.TextInteractionFlag.TextSelectableByKeyboard)
    note.setVisible(False)
    return note


def _stack_field(field: QLineEdit, reason: QLabel) -> QWidget:
    wrap = QWidget()
    policy = QSizePolicy(
        QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Minimum)
    policy.setHeightForWidth(True)
    wrap.setSizePolicy(policy)
    col = QVBoxLayout(wrap)
    col.setContentsMargins(0, 0, 0, 0)
    col.setSpacing(2)
    col.addWidget(field)
    col.addWidget(reason)
    return wrap


class OffsetFaceDialog(QDialog):
    """Distance plus the existing face, pre-filled."""

    def __init__(self, parent: Optional[QWidget] = None, *,
                 unit: str = 'mm', distance: Optional[float] = None,
                 face: str = '', title: str = 'Offset face',
                 taken_names=None, source: str = ''):
        super().__init__(parent)
        self.setWindowTitle(title)
        self._unit = unit
        self._source = source or ''
        self._refusal_active = False
        self._refusal_hex = _refusal_color(self).name()

        self._face = QLabel(face or '(no face)')
        self._face.setWordWrap(True)
        self._face.setObjectName('offsetFaceNote')
        self._face.setTextFormat(Qt.TextFormat.PlainText)

        self._distance = QLineEdit()
        self._distance.setObjectName('offsetFaceDistance')
        self._distance.setPlaceholderText(f'Distance ({unit})')
        self._distance.setAccessibleName(f'Distance ({unit})')
        if distance is not None:
            self._distance.setText(f'{distance:g}')
        self._distance_reason = _reason_label(
            self, 'offsetFaceDistanceReason')

        self._note = QLabel(NORMAL_GUIDANCE)
        self._note.setWordWrap(True)
        _apply_wrapping_note_policy(self._note)
        self._note.setObjectName('offsetFaceDistanceNote')
        self._note.setAccessibleName('Offset face distance guidance')
        self._note.setAccessibleDescription(NORMAL_GUIDANCE)
        self._fitting_note = False

        form = QFormLayout()
        follow_chrome_gap(form, self)
        form.addRow('Face', self._face)
        form.addRow(
            f'Distance ({unit})',
            _stack_field(self._distance, self._distance_reason))
        form.addRow('', self._note)

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok
            | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        self._buttons = buttons

        layout = QVBoxLayout(self)
        layout.addLayout(form)
        layout.addWidget(buttons)

        self._name_field = None
        if taken_names is not None:
            from kenforma.ui.feature_name_field import FeatureNameField
            self._name_field = FeatureNameField(
                self, form, buttons, taken_names, allow_blank=True)
        self._distance.textChanged.connect(self._on_distance_edited)

    def showEvent(self, event) -> None:
        super().showEvent(event)
        if self._refusal_active and self._distance_reason.text():
            self._apply_refusal_style(self._distance_reason)
        self._ensure_reason_height()

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self._ensure_reason_height()

    def _ensure_reason_height(self) -> None:
        if self._distance_reason.isVisible() and self._distance_reason.text():
            _fit_wrapping_note(
                self, self._distance_reason, keep_clear=(self._note,))
        else:
            self._distance_reason.setMinimumHeight(0)
        _fit_wrapping_note(self, self._note, keep_clear=(self._distance_reason,))

    def _chosen_name(self) -> str:
        if self._name_field is None:
            return ''
        return self._name_field.text()

    def distance_magnitude(self) -> Optional[float]:
        if self._binding_refusal():
            return None
        return _signed_magnitude(
            self._distance.text(), unit=self._unit, source=self._source)

    def _distance_needed(self) -> str:
        return DISTANCE_NEEDED.format(unit=self._unit)

    def _unit_unresolved(self) -> str:
        return unit_unresolved_reason(self._unit)

    def _binding_refusal(self) -> Optional[str]:
        if not self._source:
            return None
        from kenforma.ui.offset_face_emit import insertion_unit_conflict
        from kenforma.ui.picking import Refusal

        conflict, _, _ = insertion_unit_conflict(self._source)
        if isinstance(conflict, Refusal):
            return str(conflict)
        return None

    def _distance_refusal(self) -> Optional[str]:
        binding = self._binding_refusal()
        if binding:
            return binding
        return _field_refusal(
            self._distance.text(),
            finite=DISTANCE_NOT_FINITE.format(unit=self._unit),
            needed=self._distance_needed(),
            unresolved=self._unit_unresolved(),
            unit=self._unit,
            source=self._source,
        )

    def _apply_refusal_style(self, note: QLabel) -> None:
        self._refusal_hex = _refusal_color(self).name()
        note.setStyleSheet(
            f'color: {self._refusal_hex}; font-weight: 600;')

    def _set_reason(self, reason: str) -> None:
        self._distance_reason.setText(reason)
        if reason:
            self._apply_refusal_style(self._distance_reason)
            self._distance_reason.setVisible(True)
            self._distance_reason.setAccessibleDescription(reason)
            self._distance.setAccessibleDescription(reason)
        else:
            self._distance_reason.setStyleSheet('')
            self._distance_reason.setVisible(False)
            self._distance_reason.setAccessibleDescription('')
            self._distance.setAccessibleDescription(NORMAL_GUIDANCE)
        self._note.setText(NORMAL_GUIDANCE)
        self._note.setAccessibleDescription(NORMAL_GUIDANCE)
        self._ensure_reason_height()

    def _show_reason(self, reason: str, *, focus: bool) -> None:
        self._refusal_active = bool(reason)
        self._set_reason(reason)
        if focus and reason:
            self._distance.setFocus()
            self._distance.selectAll()

    def _on_distance_edited(self, _text: str = '') -> None:
        if not self._refusal_active:
            return
        reason = self._distance_refusal()
        self._show_reason(reason or '', focus=False)

    def accept(self) -> None:
        reason = self._distance_refusal()
        if reason:
            self._show_reason(reason, focus=True)
            return
        self._show_reason('', focus=False)
        if self._name_field is not None and self._name_field.refuse():
            return
        super().accept()


def unit_unresolved_reason(unit: str) -> str:
    """Remedy when the dialog unit cannot be converted to millimetres."""
    from kenforma.ui._source_rewrite import UNEXPORTED_UNIT, UNEXPORTED_UNIT_FIX

    return f'{UNEXPORTED_UNIT.format(name=unit)} {UNEXPORTED_UNIT_FIX}'


def _exported_length_unit(unit: str, source: str = '') -> Optional[str]:
    """``kenforma.units`` length export for a dialog unit, or None.

    Resolves ``from kenforma.units import meter as m`` through the
    source bindings. Pint abbreviations such as ``m`` map the same
    way when no source is given. Unknown names never fall back to mm.
    """
    from kenforma.ui._source_rewrite import (
        canonical_unit_kind, inspect_unit_bindings, unit_dimension,
    )
    from kenforma.ui.picking import Refusal

    token = (unit or '').strip()
    if not token:
        return None
    if source:
        state = inspect_unit_bindings(source)
        if not isinstance(state, Refusal):
            bound = getattr(state, 'locals_to_kind', {}).get(token)
            if bound:
                if unit_dimension(bound) == 'length':
                    return bound
                return None
    kind = canonical_unit_kind(token)
    if kind is None or unit_dimension(kind) != 'length':
        return None
    return kind


def _mm_magnitude(value: float, unit: str, source: str = '') -> Optional[float]:
    """Dialog units → millimetres, the quantity the file actually saves."""
    from kenforma.ui.dimension_drag import _mm_per_unit

    kind = _exported_length_unit(unit, source)
    if kind is None:
        return None
    per = _mm_per_unit(kind)
    if per is None:
        return None
    try:
        return float(value) * float(per)
    except (TypeError, ValueError, OverflowError):
        return None


def _finite_in_saved_mm(value: float, unit: str, source: str = '') -> bool:
    mm = _mm_magnitude(value, unit, source)
    if mm is None:
        return False
    return math.isfinite(mm)


def _field_refusal(text: str, *, finite: str, needed: str,
                   unresolved: str, unit: str = 'mm',
                   source: str = '') -> Optional[str]:
    hint = decimal_comma_hint(text)
    if hint is not None:
        return hint
    raw = normalize_numeric_text(text)
    if not raw:
        return needed
    try:
        value = float(raw)
    except (ValueError, OverflowError):
        return needed
    if not math.isfinite(value):
        return finite
    if value == 0.0:
        return needed
    mm = _mm_magnitude(value, unit, source)
    if mm is None:
        return unresolved
    if not math.isfinite(mm):
        return finite
    return None


def _signed_magnitude(text: str, unit: str = 'mm',
                      source: str = '') -> Optional[float]:
    text = normalize_numeric_text(text)
    if not text:
        return None
    try:
        value = float(text)
    except (ValueError, OverflowError):
        return None
    if not math.isfinite(value) or value == 0.0:
        return None
    if not _finite_in_saved_mm(value, unit, source):
        return None
    return value


def ask_offset_face_place(parent: Optional[QWidget], face: str, *,
                          unit: str = 'mm', taken_names=None,
                          source: str = ''):
    """Modal Place-offset-face form. None if the user cancels."""
    from kenforma.ui.offset_face_place import OffsetFacePlacement

    dialog = OffsetFaceDialog(
        parent,
        unit=unit or 'mm',
        face=face,
        title='Offset face',
        taken_names=taken_names,
        source=source or '',
    )
    if dialog.exec() != QDialog.DialogCode.Accepted:
        return None
    distance = dialog.distance_magnitude()
    if distance is None:
        return None
    return OffsetFacePlacement(
        face=face,
        distance=distance,
        name=dialog._chosen_name(),
    )


def ask_offset_face_edit(parent: Optional[QWidget], edit, *, unit: str = 'mm',
                         source: str = ''):
    """Modal form, pre-filled. None if the user cancels."""
    from kenforma.ui.feature_edit import OffsetFaceEdit

    dialog = OffsetFaceDialog(
        parent,
        unit=unit or getattr(edit, 'unit', 'mm') or 'mm',
        distance=getattr(edit, 'distance', None),
        face=', '.join(getattr(edit, 'faces', ()) or ()),
        title=f"Edit {getattr(edit, 'name', 'offset')}",
        source=source or '',
    )
    if dialog.exec() != QDialog.DialogCode.Accepted:
        return None
    distance = dialog.distance_magnitude()
    if distance is None:
        return None
    return OffsetFaceEdit(
        name=edit.name,
        distance=distance,
        unit=getattr(edit, 'unit', 'mm'),
        faces=getattr(edit, 'faces', ()) or (),
    )
