"""
kenforma.ui.thicken_dialog
==========================
The small thicken form — thickness, side, and the face the menu
just picked. Tests that do not need a dialog stub
``KenformaMainWindow._ask_thicken_place`` /
``_ask_thicken_edit``.
"""

from __future__ import annotations

import math
from typing import Optional

from PyQt6.QtCore import Qt
from PyQt6.QtGui import QColor, QPalette
from PyQt6.QtWidgets import (
    QCheckBox, QComboBox, QDialog, QDialogButtonBox, QFormLayout,
    QLabel, QLineEdit, QVBoxLayout, QWidget,
)

from kenforma.part.face_ops import (
    BOTH_SIDE_LABEL,
    FACE_THICKEN_OUTWARD_ONLY,
    MIDPLANE_SIDE_LABEL,
    ONE_SIDE_LABEL,
)
from kenforma.ui._numeric_text import decimal_comma_hint, normalize_numeric_text
from kenforma.ui.form_gap import follow_chrome_gap

# Combo data is the kernel side key. Labels are the Lead 2 sentences.
_SIDE_ROWS = (
    ('one', ONE_SIDE_LABEL),
    ('midplane', MIDPLANE_SIDE_LABEL),
    ('both', BOTH_SIDE_LABEL),
)

THICKNESS_NOT_FINITE = (
    'Thicken thickness must be a finite number. '
    'Type a positive thickness in {unit}.'
)
THICKNESS2_NOT_FINITE = (
    'T2 must be a finite number. Type a positive thickness in {unit}, '
    'or leave T2 blank to use T.'
)
THICKNESS_NOT_POSITIVE = (
    'Thicken needs a positive thickness in {unit}.'
)
THICKNESS2_NOT_POSITIVE = (
    'T2 needs a positive thickness in {unit}.'
)
THICKNESS_OVERFLOWS = (
    'Thicken thickness overflows when converted to millimetres. '
    'Type a smaller positive thickness in {unit}.'
)
THICKNESS2_OVERFLOWS = (
    'T2 overflows when converted to millimetres. '
    'Type a smaller positive thickness in {unit}, '
    'or leave T2 blank to use T.'
)
THICKNESS_TOTAL_OVERFLOWS = (
    'T and T2 together overflow when converted to millimetres. '
    'Type smaller positive thicknesses in {unit}.'
)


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
    note.setObjectName(object_name)
    note.setTextInteractionFlags(
        Qt.TextInteractionFlag.TextSelectableByMouse
        | Qt.TextInteractionFlag.TextSelectableByKeyboard)
    note.setVisible(False)
    return note


def _stack_field(field: QLineEdit, reason: QLabel) -> QWidget:
    wrap = QWidget()
    col = QVBoxLayout(wrap)
    col.setContentsMargins(0, 0, 0, 0)
    col.setSpacing(2)
    col.addWidget(field)
    col.addWidget(reason)
    return wrap


class ThickenDialog(QDialog):
    """Thickness plus the existing face / side / flip, pre-filled."""

    def __init__(self, parent: Optional[QWidget] = None, *,
                 unit: str = 'mm', thickness: Optional[float] = None,
                 thickness2: Optional[float] = None,
                 face: str = '', side: str = 'one', flip: bool = False,
                 title: str = 'Thicken face',
                 taken_names=None,
                 host_is_solid_face: bool = False,
                 source: str = ''):
        super().__init__(parent)
        self.setWindowTitle(title)
        self._unit = unit
        self._source = source or ''
        self._t_refusal_active = False
        self._t2_refusal_active = False
        self._refusal_hex = _refusal_color(self).name()

        self._face = QLabel(face or '(no face)')
        self._face.setWordWrap(True)
        self._face.setObjectName('thickenFaceNote')
        self._face.setTextFormat(Qt.TextFormat.PlainText)

        from kenforma.ui._source_rewrite import display_magnitude
        self._thickness = QLineEdit()
        self._thickness.setObjectName('thickenThickness')
        self._thickness.setPlaceholderText(f'Thickness T ({unit})')
        self._original_thickness_text = ''
        if thickness is not None:
            shown = display_magnitude(thickness)
            self._thickness.setText(shown)
            self._original_thickness_text = shown
        self._thickness_reason = _reason_label(
            self, 'thickenThicknessReason')

        self._thickness2 = QLineEdit()
        self._thickness2.setPlaceholderText(
            f'T2 ({unit}; defaults to T)')
        self._thickness2.setObjectName('thickenThickness2')
        self._original_thickness2_text = ''
        if thickness2 is not None:
            shown2 = display_magnitude(thickness2)
            self._thickness2.setText(shown2)
            self._original_thickness2_text = shown2
        self._thickness2_reason = _reason_label(
            self, 'thickenThickness2Reason')

        self._side = QComboBox()
        for key, label in _SIDE_ROWS:
            self._side.addItem(label, key)
        keys = [key for key, _label in _SIDE_ROWS]
        if side in keys:
            self._side.setCurrentIndex(keys.index(side))
        self._side.currentIndexChanged.connect(self._sync_t2)

        self._host_is_solid_face = bool(host_is_solid_face)
        self._flip = QCheckBox('Flip direction')
        self._flip.setChecked(bool(flip) and not self._host_is_solid_face)

        self._note = QLabel('')
        self._note.setWordWrap(True)
        self._note.setObjectName('thickenThicknessNote')

        form = QFormLayout()
        follow_chrome_gap(form, self)
        form.addRow('Face', self._face)
        form.addRow(
            f'Thickness T ({unit})',
            _stack_field(self._thickness, self._thickness_reason))
        form.addRow(
            f'T2 ({unit})',
            _stack_field(self._thickness2, self._thickness2_reason))
        form.addRow('Side', self._side)
        form.addRow('', self._flip)
        form.addRow('', self._note)
        self._form = form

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
        self._thickness.textChanged.connect(self._on_thickness_edited)
        self._thickness2.textChanged.connect(self._on_thickness2_edited)
        self._lock_solid_face_sides()
        self._sync_t2()

    def _outward_only_tip(self) -> str:
        return FACE_THICKEN_OUTWARD_ONLY.format(name='Thicken')

    def _lock_solid_face_sides(self) -> None:
        """A host face may only thicken outward (HIGH-2)."""
        if not self._host_is_solid_face:
            return
        from PyQt6.QtGui import QStandardItemModel

        tip = self._outward_only_tip()
        model = self._side.model()
        if isinstance(model, QStandardItemModel):
            for i in range(self._side.count()):
                item = model.item(i)
                if item is None:
                    continue
                if self._side.itemData(i) in ('midplane', 'both'):
                    item.setEnabled(False)
                    item.setToolTip(tip)
        one = next((i for i in range(self._side.count())
                    if self._side.itemData(i) == 'one'), 0)
        self._side.setCurrentIndex(one)
        self._flip.setChecked(False)
        self._flip.setEnabled(False)
        self._flip.setToolTip(tip)
        self._side.setToolTip(tip)

    def _sync_t2(self) -> None:
        both = self.side() == 'both'
        mid = self.side() == 'midplane'
        self._thickness2.setEnabled(both)
        if self._host_is_solid_face:
            self._flip.setEnabled(False)
            self._flip.setChecked(False)
            self._note.setText(self._outward_only_tip())
            self._refresh_reason_visibility()
            return
        self._flip.setEnabled(not mid)
        if mid:
            self._flip.setChecked(False)
        if both:
            self._note.setText(BOTH_SIDE_LABEL)
        elif mid:
            self._note.setText(MIDPLANE_SIDE_LABEL)
        else:
            self._note.setText('')
        self._refresh_reason_visibility()

    def _chosen_name(self) -> str:
        if self._name_field is None:
            return ''
        return self._name_field.text()

    def thickness_unchanged(self) -> bool:
        return (self._thickness.text().strip()
                == self._original_thickness_text)

    def thickness2_unchanged(self) -> bool:
        return (self._thickness2.text().strip()
                == self._original_thickness2_text)

    def thickness_magnitude(self) -> Optional[float]:
        return _positive_magnitude(
            self._thickness.text(), unit=self._unit, source=self._source)

    def thickness2_magnitude(self) -> Optional[float]:
        if self.side() != 'both':
            return None
        return _positive_magnitude(
            self._thickness2.text(), unit=self._unit, source=self._source)

    def side(self) -> str:
        data = self._side.currentData()
        if data in ('one', 'midplane', 'both'):
            return data
        return 'one'

    def flip(self) -> bool:
        return bool(self._flip.isChecked())

    def _thickness_needed(self) -> str:
        return THICKNESS_NOT_POSITIVE.format(unit=self._unit)

    def _t2_needed(self) -> str:
        return THICKNESS2_NOT_POSITIVE.format(unit=self._unit)

    def _unit_unresolved(self) -> str:
        return unit_unresolved_reason(self._unit)

    def _thickness_refusal(self) -> Optional[str]:
        return _field_refusal(
            self._thickness.text(),
            finite=THICKNESS_NOT_FINITE.format(unit=self._unit),
            overflow=THICKNESS_OVERFLOWS.format(unit=self._unit),
            unresolved=self._unit_unresolved(),
            needed=self._thickness_needed(),
            allow_blank=False,
            unit=self._unit,
            source=self._source,
        )

    def _t2_refusal(self) -> Optional[str]:
        if self.side() != 'both':
            return None
        return _field_refusal(
            self._thickness2.text(),
            finite=THICKNESS2_NOT_FINITE.format(unit=self._unit),
            overflow=THICKNESS2_OVERFLOWS.format(unit=self._unit),
            unresolved=self._unit_unresolved(),
            needed=self._t2_needed(),
            allow_blank=True,
            unit=self._unit,
            source=self._source,
        )

    def _both_sides_total_refusal(self) -> Optional[str]:
        """T and T2 can each be finite in mm while T+T2 overflows."""
        if self.side() != 'both':
            return None
        t = _parsed_positive(self._thickness.text())
        if t is None:
            return None
        t2_text = self._thickness2.text().strip()
        if t2_text:
            t2 = _parsed_positive(t2_text)
            if t2 is None:
                return None
        else:
            t2 = t
        t_mm = _mm_magnitude(t, self._unit, self._source)
        t2_mm = _mm_magnitude(t2, self._unit, self._source)
        if t_mm is None or t2_mm is None:
            return self._unit_unresolved()
        if not math.isfinite(t_mm + t2_mm):
            return THICKNESS_TOTAL_OVERFLOWS.format(unit=self._unit)
        return None

    def _collect_refusals(self):
        t_reason = self._thickness_refusal()
        t2_reason = self._t2_refusal()
        total = None
        if t_reason is None and t2_reason is None:
            total = self._both_sides_total_refusal()
        t_msg = t_reason or total
        t2_msg = t2_reason
        if total and self._thickness2.text().strip():
            t2_msg = t2_msg or total
        return t_msg, t2_msg

    def _apply_refusal_style(self, note: QLabel) -> None:
        self._refusal_hex = _refusal_color(self).name()
        note.setStyleSheet(
            f'color: {self._refusal_hex}; font-weight: 600;')

    def _set_reason(self, note: QLabel, reason: str) -> None:
        note.setText(reason)
        if reason:
            self._apply_refusal_style(note)
            note.setVisible(True)
        else:
            note.setStyleSheet('')
            note.setVisible(False)

    def _show_t_reason(self, reason: str, *, focus: bool) -> None:
        self._t_refusal_active = bool(reason)
        self._set_reason(self._thickness_reason, reason)
        if focus and reason:
            self._thickness.setFocus()
            self._thickness.selectAll()

    def _show_t2_reason(self, reason: str, *, focus: bool) -> None:
        self._t2_refusal_active = bool(reason)
        self._set_reason(self._thickness2_reason, reason)
        if focus and reason:
            self._thickness2.setFocus()
            self._thickness2.selectAll()

    def _refresh_reason_visibility(self) -> None:
        if self.side() != 'both':
            self._thickness2_reason.setVisible(False)
            self._t2_refusal_active = False
        if not self._t_refusal_active and not self._t2_refusal_active:
            return
        t_msg, t2_msg = self._collect_refusals()
        if self._t_refusal_active:
            self._show_t_reason(t_msg or '', focus=False)
        if self.side() != 'both':
            return
        if self._t2_refusal_active:
            self._show_t2_reason(t2_msg or '', focus=False)

    def _on_thickness_edited(self, _text: str = '') -> None:
        if not self._t_refusal_active and not self._t2_refusal_active:
            return
        t_msg, t2_msg = self._collect_refusals()
        if self._t_refusal_active:
            self._show_t_reason(t_msg or '', focus=False)
        if self._t2_refusal_active:
            if self.side() != 'both':
                self._thickness2_reason.setVisible(False)
                return
            self._show_t2_reason(t2_msg or '', focus=False)

    def _on_thickness2_edited(self, _text: str = '') -> None:
        self._on_thickness_edited(_text)

    def accept(self) -> None:
        t_reason, t2_reason = self._collect_refusals()
        if t_reason:
            self._show_t_reason(t_reason, focus=True)
        else:
            self._show_t_reason('', focus=False)
        if t2_reason:
            self._show_t2_reason(t2_reason, focus=not t_reason)
        else:
            self._show_t2_reason('', focus=False)
        if t_reason or t2_reason:
            return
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
    return float(value) * float(per)


def _finite_in_saved_mm(value: float, unit: str, source: str = '') -> bool:
    mm = _mm_magnitude(value, unit, source)
    if mm is None:
        return False
    return math.isfinite(mm)


def _parsed_positive(text: str) -> Optional[float]:
    text = normalize_numeric_text(text)
    if not text:
        return None
    try:
        value = float(text)
    except ValueError:
        return None
    if not math.isfinite(value) or value <= 0.0:
        return None
    return value


def _field_refusal(text: str, *, finite: str, overflow: str, unresolved: str,
                   needed: str, allow_blank: bool, unit: str = 'mm',
                   source: str = '') -> Optional[str]:
    hint = decimal_comma_hint(text)
    if hint is not None:
        return hint
    raw = normalize_numeric_text(text)
    if not raw:
        return None if allow_blank else needed
    try:
        value = float(raw)
    except ValueError:
        return needed
    if not math.isfinite(value):
        return finite
    if value <= 0.0:
        return needed
    mm = _mm_magnitude(value, unit, source)
    if mm is None:
        return unresolved
    if not math.isfinite(mm):
        return overflow
    return None


def _positive_magnitude(text: str, unit: str = 'mm',
                        source: str = '') -> Optional[float]:
    value = _parsed_positive(text)
    if value is None:
        return None
    mm = _mm_magnitude(value, unit, source)
    if mm is None or not math.isfinite(mm):
        return None
    return value


def ask_thicken_place(parent: Optional[QWidget], face: str, *,
                      unit: str = 'mm', taken_names=None, source: str = ''):
    """Modal Place-thicken form. None if the user cancels."""
    from kenforma.ui.thicken_place import ThickenPlacement

    dialog = ThickenDialog(
        parent,
        unit=unit or 'mm',
        face=face,
        title='Thicken face',
        taken_names=taken_names,
        host_is_solid_face=True,
        source=source or '',
    )
    if dialog.exec() != QDialog.DialogCode.Accepted:
        return None
    return ThickenPlacement(
        face=face,
        thickness=dialog.thickness_magnitude(),
        side=dialog.side(),
        flip=dialog.flip(),
        thickness2=dialog.thickness2_magnitude(),
        name=dialog._chosen_name(),
    )


def ask_thicken_edit(parent: Optional[QWidget], edit, *, unit: str = 'mm',
                     source: str = ''):
    """Modal form, pre-filled. None if the user cancels."""
    from kenforma.ui.feature_edit import ThickenEdit

    faces = getattr(edit, 'faces', ()) or ()
    sketch = getattr(edit, 'sketch', '') or ''
    dialog = ThickenDialog(
        parent,
        unit=unit or getattr(edit, 'unit', 'mm') or 'mm',
        thickness=getattr(edit, 'thickness', None),
        thickness2=getattr(edit, 'thickness2', None),
        face=', '.join(faces) or sketch,
        side=getattr(edit, 'side', 'one') or 'one',
        flip=bool(getattr(edit, 'flip', False)),
        title=f"Edit {getattr(edit, 'name', 'thicken')}",
        host_is_solid_face=bool(faces) and not sketch,
        source=source or '',
    )
    if dialog.exec() != QDialog.DialogCode.Accepted:
        return None
    chosen_unit = unit or getattr(edit, 'unit', 'mm')
    return ThickenEdit(
        name=edit.name,
        thickness=dialog.thickness_magnitude(),
        thickness2=dialog.thickness2_magnitude(),
        unit=chosen_unit,
        faces=getattr(edit, 'faces', ()) or (),
        sketch=getattr(edit, 'sketch', '') or '',
        side=dialog.side(),
        flip=dialog.flip(),
        input_unit=chosen_unit,
        source_unit=getattr(edit, 'source_unit', '') or '',
        source_unit2=getattr(edit, 'source_unit2', '') or '',
        source_magnitude=getattr(edit, 'source_magnitude', None),
        source_magnitude2=getattr(edit, 'source_magnitude2', None),
        thickness_unchanged=dialog.thickness_unchanged(),
        thickness2_unchanged=dialog.thickness2_unchanged(),
    )
