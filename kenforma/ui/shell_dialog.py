"""
kenforma.ui.shell_dialog
========================
The small shell form — default thickness, openings, and per-face
``face_thickness`` overrides. Viewport picks toggle openings;
**Add override** arms the next face click. Not a SolidWorks
Property Manager clone.

Qt. The decision of *what* to write lives on
:class:`~kenforma.ui.feature_edit.ShellEdit` (edit) or
:class:`~kenforma.ui.shell_place.ShellPlacement` (place);
this widget collects those fields. Tests that do not need a
dialog stub ``KenformaMainWindow._ask_shell_edit`` /
``_ask_shell_place``.
"""

from __future__ import annotations

import math
from typing import Optional

from PyQt6.QtCore import Qt
from PyQt6.QtGui import QColor, QPalette
from PyQt6.QtWidgets import (
    QDialog, QDialogButtonBox, QFormLayout, QHBoxLayout, QLabel,
    QLineEdit, QListWidget, QListWidgetItem, QPushButton, QVBoxLayout,
    QWidget,
)

from kenforma.ui.row_keys import DELETE_KEYS, on_row_keys


OPENING_HAS_NO_THICKNESS = (
    "'{face}' is an opening, so it has no wall thickness."
)
NAMED_FACE_REQUIRED = 'Shell takes a named face.'
CLICK_TO_OVERRIDE = 'Click a face to add an override.'
OPENINGS_ARE_COMPUTED = (
    'Openings are computed in the file — edit them there.')
OVERRIDE_EMPTY = 'Override thickness is empty.'
OVERRIDE_NOT_A_NUMBER = 'Override thickness is not a number.'
OVERRIDE_NOT_POSITIVE = 'Override thickness must be positive.'
OVERRIDE_NEEDS_UNIT = 'Override needs a unit (mm or inch).'
THICKNESS_NOT_FINITE = 'Shell thickness must be a finite number.'
OVERRIDE_NOT_FINITE = 'Override thickness must be a finite number.'
THICKNESS_TOO_SMALL = (
    'Shell thickness is too small to save at this precision.')
OVERRIDE_TOO_SMALL = (
    'Override thickness is too small to save at this precision.')
OVERRIDE_INVALID_MARK = '(invalid)'
_OVERRIDE_UNITS = frozenset(('mm', 'inch', 'in', 'cm', 'm', 'meter'))


def _format_override_magnitude(mag: float) -> str:
    """Display ``mag`` without an exponent; keep ``:g`` otherwise.

    ``1.23456789`` stays ``1.23457`` (six significant digits). Exponent
    forms such as ``1e-05`` / ``1.5e-07`` expand to positional notation
    with trailing zeros stripped so the override parser can round-trip.
    """
    text = f'{mag:g}'
    lowered = text.lower()
    if 'e' not in lowered:
        return text
    if not math.isfinite(mag):
        return text
    mantissa_s, exp_s = lowered.split('e')
    sign = '-' if mantissa_s.startswith('-') else ''
    mantissa_s = mantissa_s.lstrip('-')
    exp = int(exp_s)
    if '.' in mantissa_s:
        whole, frac = mantissa_s.split('.')
        digits = whole + frac
        exp -= len(frac)
    else:
        digits = mantissa_s
    if exp >= 0:
        body = digits + ('0' * exp)
    else:
        pad = -exp
        if pad >= len(digits):
            body = '0.' + ('0' * (pad - len(digits))) + digits
        else:
            split_at = len(digits) - pad
            body = digits[:split_at] + '.' + digits[split_at:]
    if '.' in body:
        body = body.rstrip('0').rstrip('.')
    return sign + body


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


class ShellDialog(QDialog):
    """Thickness, openings, and per-face overrides."""

    def __init__(self, parent: Optional[QWidget] = None, *,
                 unit: str = 'mm', thickness: Optional[float] = None,
                 openings=(), openings_writable: bool = True,
                 face_thickness=(), face_thickness_writable: bool = True,
                 title: str = 'Edit shell',
                 taken_names=None):
        super().__init__(parent)
        self.setWindowTitle(title)
        self.setModal(False)
        self._unit = unit
        self._write_unit = unit
        self._openings_writable = bool(openings_writable)
        self._face_thickness_writable = bool(face_thickness_writable)
        self._override_armed = False
        self._opening_ids = [
            str(n) for n in (openings or ()) if str(n).strip()]
        from kenforma.ui.feature_edit import (
            _canonical_length_unit,
            format_shell_face_thickness, format_shell_openings,
        )
        self._overrides = []
        for row in face_thickness or ():
            if not row:
                continue
            if isinstance(row, (tuple, list)) and len(row) >= 2:
                ident, mag = str(row[0]), row[1]
                row_unit = str(row[2]) if len(row) >= 3 and row[2] else unit
            else:
                continue
            try:
                value = float(mag)
            except (TypeError, ValueError):
                continue
            if not ident:
                continue
            if math.isfinite(value) and value > 0.0:
                self._overrides.append(
                    [ident, value, _canonical_length_unit(row_unit)])
            elif not math.isfinite(value):
                # Keep an authored non-finite row visible; do not emit it.
                self._overrides.append(
                    [ident, value, _canonical_length_unit(row_unit)])

        from kenforma.ui._source_rewrite import display_magnitude
        self._thickness = QLineEdit()
        self._thickness.setPlaceholderText(f'Thickness ({unit})')
        self._original_thickness_text = ''
        if thickness is not None:
            shown = display_magnitude(thickness)
            self._thickness.setText(shown)
            self._original_thickness_text = shown
        # Parented to the dialog: an unplaced parentless QLabel is a
        # hidden top-level that outlives close() until garbage
        # collection (UI #4001 F-1).
        self._openings_note = QLabel(format_shell_openings(openings), self)
        # Face names are typed text (Pad<b>1.top); plain text keeps <b>
        # from being read as a tag. Same for the override note and the
        # refusal that quotes an opening.
        self._openings_note.setTextFormat(Qt.TextFormat.PlainText)
        self._openings_note.setWordWrap(True)
        self._openings_note.setObjectName('shellOpeningsNote')

        self._openings = QLineEdit()
        self._openings.setObjectName('shellOpenings')
        self._openings.setPlaceholderText(
            'Named faces, comma-separated (optional)')
        self._sync_openings_field()
        if not self._openings_writable:
            self._openings.setEnabled(False)
            self._openings.setPlaceholderText(
                'Computed in the file — edit them there')
        else:
            self._openings.editingFinished.connect(self._read_openings_field)

        self._override_list = QListWidget()
        self._override_list.setObjectName('shellFaceThickness')
        self._override_thickness = QLineEdit()
        self._override_thickness.setObjectName('shellOverrideThickness')
        self._override_thickness.setPlaceholderText(
            f'Override thickness (e.g. 3 {unit})')
        if thickness is not None:
            self._override_thickness.setText(
                f'{_format_override_magnitude(thickness)} {unit}')
        self._override_seed_text = self._override_thickness.text().strip()
        self._add_override = QPushButton('Add override')
        self._add_override.setObjectName('shellAddOverride')
        self._add_override.clicked.connect(self.arm_override)
        self._remove_override = QPushButton('Remove')
        self._remove_override.setObjectName('shellRemoveOverride')
        self._remove_override.setToolTip(
            'Remove the selected override (Delete or Backspace)')
        self._remove_override.clicked.connect(self._remove_selected_override)
        # Delete / Backspace on a row is the Remove button.
        self._override_keys = on_row_keys(
            self._override_list, DELETE_KEYS, self._remove_override.click)
        self._override_note = QLabel(
            format_shell_face_thickness(face_thickness), self)
        self._override_note.setTextFormat(Qt.TextFormat.PlainText)
        self._override_note.setWordWrap(True)
        self._override_note.setObjectName('shellFaceThicknessNote')
        if not self._face_thickness_writable:
            self._override_list.setEnabled(False)
            self._override_thickness.setEnabled(False)
            self._add_override.setEnabled(False)
            self._remove_override.setEnabled(False)
        self._sync_override_list()
        self._override_list.currentRowChanged.connect(
            self._show_selected_override)
        self._override_thickness.editingFinished.connect(
            self._apply_override_thickness)
        if self._face_thickness_writable and self._has_invalid_override_rows():
            self._select_first_invalid_override()

        self._thickness.textEdited.connect(self._clear_finite_if_default_ok)
        self._override_thickness.textEdited.connect(
            self._clear_finite_if_override_ok)

        self._note = QLabel('')
        self._note.setTextFormat(Qt.TextFormat.PlainText)
        self._note.setWordWrap(True)
        self._note.setObjectName('shellThicknessNote')
        self._note.setTextInteractionFlags(
            Qt.TextInteractionFlag.TextSelectableByMouse
            | Qt.TextInteractionFlag.TextSelectableByKeyboard)
        self._refusal_hex = _refusal_color(self).name()
        self._pending_refusal = None
        if self._face_thickness_writable and self._has_invalid_override_rows():
            self._show_refusal(OVERRIDE_NOT_FINITE, self._override_thickness)

        form = QFormLayout()
        form.addRow(f'Thickness ({unit})', self._thickness)
        form.addRow('Openings', self._openings)
        if not self._openings_writable:
            form.addRow('', self._openings_note)
        else:
            self._openings_note.hide()
        form.addRow('Overrides', self._override_list)
        if not self._face_thickness_writable:
            form.addRow('', self._override_note)
        else:
            self._override_note.hide()
        form.addRow('Override', self._override_thickness)
        buttons_row = QHBoxLayout()
        buttons_row.addWidget(self._add_override)
        buttons_row.addWidget(self._remove_override)
        form.addRow('', buttons_row)
        form.addRow('', self._note)

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok
            | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)

        layout = QVBoxLayout(self)
        layout.addLayout(form)
        layout.addWidget(buttons)

        self._name_field = None
        if taken_names is not None:
            from kenforma.ui.feature_name_field import FeatureNameField
            self._name_field = FeatureNameField(
                self, form, buttons, taken_names, allow_blank=True)

    def _chosen_name(self) -> str:
        if self._name_field is None:
            return ''
        return self._name_field.text()

    def thickness_unchanged(self) -> bool:
        return (self._thickness.text().strip()
                == self._original_thickness_text)

    def thickness_magnitude(self) -> Optional[float]:
        return self._positive_magnitude(self._thickness)

    def override_thickness_magnitude(self) -> Optional[float]:
        parsed, reason = self._parse_override_thickness()
        if parsed is None:
            if reason:
                self._show_refusal(reason, self._override_thickness)
            return None
        return parsed[0]

    def override_thickness_row(self):
        """``(magnitude, unit)`` or ``None`` after refusing junk."""
        parsed, reason = self._parse_override_thickness()
        if parsed is None:
            if reason:
                self._show_refusal(reason, self._override_thickness)
            return None
        return parsed

    def _parse_override_thickness(self):
        import re

        text = self._override_thickness.text().strip()
        if not text:
            return None, OVERRIDE_EMPTY
        match = re.fullmatch(
            r'([+-]?(?:\d+\.?\d*|\.\d+))\s*(?:\*\s*)?([A-Za-z]+)?',
            text,
        )
        if match is None:
            return None, OVERRIDE_NOT_A_NUMBER
        value = float(match.group(1))
        unit = match.group(2) or ''
        if not math.isfinite(value):
            return None, OVERRIDE_NOT_FINITE
        if value <= 0.0:
            return None, OVERRIDE_NOT_POSITIVE
        if unit not in _OVERRIDE_UNITS:
            return None, OVERRIDE_NEEDS_UNIT
        from kenforma.ui.feature_edit import _canonical_length_unit
        canon = _canonical_length_unit(unit)
        reason = self._serialized_quantity_refusal(
            value, canon, override=True)
        if reason:
            return None, reason
        return (value, canon), None

    def _positive_magnitude(self, field: QLineEdit) -> Optional[float]:
        text = field.text().strip()
        if not text:
            return None
        try:
            value = float(text)
        except ValueError:
            return None
        if not math.isfinite(value) or value <= 0.0:
            return None
        return value

    def _thickness_needed(self) -> str:
        return f'Shell needs a thickness in {self._unit}.'

    def _thickness_refusal(self) -> Optional[str]:
        text = self._thickness.text().strip()
        if not text:
            return self._thickness_needed()
        try:
            value = float(text)
        except ValueError:
            return self._thickness_needed()
        if not math.isfinite(value):
            return THICKNESS_NOT_FINITE
        if value <= 0.0:
            return self._thickness_needed()
        return self._serialized_quantity_refusal(
            value, self._unit, override=False)

    def _serialized_quantity_refusal(
            self, magnitude: float, from_unit: str = '', *,
            override: bool) -> Optional[str]:
        """Refuse the quantity the writer would actually emit.

        Target unit is the existing Shell expression (``_write_unit``),
        not the dialog display unit. Overrides use the same
        ``_format_override_literal`` the rewrite uses, so a mixed-unit
        ``0.001 mm`` that emits ``0.000039370079 * inch`` is accepted.
        """
        from kenforma.ui.feature_edit import _refuse_emitted_shell_quantities
        dest = self._write_unit or self._unit
        if override:
            return _refuse_emitted_shell_quantities(
                None, (('', magnitude, from_unit or dest),),
                write_unit=dest)
        return _refuse_emitted_shell_quantities(
            magnitude, (), write_unit=dest)

    def _remember_override_seed(self) -> None:
        self._override_seed_text = self._override_thickness.text().strip()

    def _override_field_is_untouched(self) -> bool:
        """True when the field still shows its seeded display text."""
        return (
            self._override_seed_text is not None
            and self._override_thickness.text().strip()
            == self._override_seed_text
        )

    def _has_invalid_override_rows(self) -> bool:
        return any(not math.isfinite(mag) for _ident, mag, _unit in self._overrides)

    def _select_first_invalid_override(self) -> None:
        for index, row in enumerate(self._overrides):
            if not math.isfinite(row[1]):
                self._override_list.setCurrentRow(index)
                return

    def _format_override_row(self, ident: str, mag: float, unit: str) -> str:
        label = f'{ident} = {_format_override_magnitude(mag)} {unit}'
        if not math.isfinite(mag):
            return f'{label} {OVERRIDE_INVALID_MARK}'
        return label

    def showEvent(self, event) -> None:
        super().showEvent(event)
        if self._note.styleSheet():
            self._apply_refusal_style()

    def _apply_refusal_style(self) -> None:
        self._refusal_hex = _refusal_color(self).name()
        self._note.setStyleSheet(
            f'color: {self._refusal_hex}; font-weight: 600;')

    def _show_refusal(self, reason: str, field: Optional[QLineEdit] = None) -> None:
        self._pending_refusal = (reason, field)
        self._note.setText(reason)
        self._apply_refusal_style()
        if field is not None:
            field.setFocus()

    def _applicable_refusal(self):
        """The refusal that currently applies, ignoring a stored slot.

        Thickness is checked first, then — when the pending field is
        the override box — the same override checks as
        ``_refuse_form_values`` (edited field, non-finite stored rows,
        serialized save). Otherwise only non-finite stored rows.
        A pick or field edit that clears status re-derives this
        instead of trusting ``_pending_refusal``.
        """
        reason = self._thickness_refusal()
        if reason is not None:
            return reason, self._thickness
        pending_override = (
            self._pending_refusal is not None
            and self._pending_refusal[1] is self._override_thickness)
        if pending_override:
            return self._override_recheck()
        if self._face_thickness_writable and self._has_invalid_override_rows():
            return OVERRIDE_NOT_FINITE, self._override_thickness
        return None

    def _override_recheck(self):
        """Override refusals in ``_refuse_form_values`` order, no writes."""
        if not self._face_thickness_writable:
            return None
        text = self._override_thickness.text().strip()
        if text:
            row = self._override_list.currentRow()
            stored = (
                self._overrides[row]
                if 0 <= row < len(self._overrides) else None)
            if stored is None or not self._override_field_is_untouched():
                parsed, reason = self._parse_override_thickness()
                if parsed is None:
                    return reason, self._override_thickness
        if self._has_invalid_override_rows():
            return OVERRIDE_NOT_FINITE, self._override_thickness
        for _ident, row_mag, unit in self._overrides:
            reason = self._serialized_quantity_refusal(
                row_mag, unit, override=True)
            if reason:
                return reason, self._override_thickness
        return None

    def _restore_applicable_refusal(self) -> bool:
        current = self._applicable_refusal()
        if current is None:
            self._pending_refusal = None
            return False
        reason, field = current
        self._pending_refusal = (reason, field)
        self._note.setText(reason)
        self._apply_refusal_style()
        return True

    def _clear_finite_if_default_ok(self, _text: str = '') -> None:
        pending_here = (
            self._pending_refusal is not None
            and self._pending_refusal[1] is self._thickness)
        if not pending_here and self._note.text() not in (
                THICKNESS_NOT_FINITE, THICKNESS_TOO_SMALL):
            return
        if self._thickness_refusal() is None:
            self.set_status('')

    def _clear_finite_if_override_ok(self, _text: str = '') -> None:
        pending_here = (
            self._pending_refusal is not None
            and self._pending_refusal[1] is self._override_thickness)
        showing = self._note.text() in (
            THICKNESS_NOT_FINITE, THICKNESS_TOO_SMALL,
            OVERRIDE_NOT_FINITE, OVERRIDE_TOO_SMALL)
        if not pending_here and not showing:
            return
        parsed, _reason = self._parse_override_thickness()
        if parsed is not None:
            self.set_status('')

    def _refuse_serialized_writes(self) -> bool:
        """Last step before a write: inspect the converted, formatted quantity."""
        mag = self.thickness_magnitude()
        if mag is not None:
            reason = self._serialized_quantity_refusal(
                mag, self._unit, override=False)
            if reason:
                self._show_refusal(reason, self._thickness)
                return True
        if not self._face_thickness_writable:
            return False
        for index, (_ident, row_mag, unit) in enumerate(self._overrides):
            reason = self._serialized_quantity_refusal(
                row_mag, unit, override=True)
            if reason:
                self._override_list.setCurrentRow(index)
                self._show_refusal(reason, self._override_thickness)
                return True
        return False

    def _refuse_form_values(self) -> bool:
        """True when OK / commit must stay on the form."""
        reason = self._thickness_refusal()
        if reason is not None:
            self._show_refusal(reason, self._thickness)
            return True
        if self._face_thickness_writable:
            text = self._override_thickness.text().strip()
            if text:
                row = self._override_list.currentRow()
                stored = (
                    self._overrides[row]
                    if 0 <= row < len(self._overrides) else None)
                if stored is None or not self._override_field_is_untouched():
                    parsed, reason = self._parse_override_thickness()
                    if parsed is None:
                        self._show_refusal(reason, self._override_thickness)
                        return True
                    if stored is not None:
                        mag, unit = parsed
                        ident = stored[0]
                        if ident in self._opening_ids:
                            self._show_refusal(
                                OPENING_HAS_NO_THICKNESS.format(face=ident),
                                self._override_thickness)
                            return True
                        self._overrides[row][1] = mag
                        self._overrides[row][2] = unit
                        self._sync_override_list()
            if self._has_invalid_override_rows():
                self._select_first_invalid_override()
                self._show_refusal(
                    OVERRIDE_NOT_FINITE, self._override_thickness)
                return True
        if self._refuse_serialized_writes():
            return True
        self._pending_refusal = None
        return False

    def openings(self) -> tuple:
        if not self._openings_writable:
            return ()
        self._read_openings_field()
        return tuple(self._opening_ids)

    def face_thickness(self) -> tuple:
        if not self._face_thickness_writable:
            return ()
        return tuple(
            (ident, mag, unit) for ident, mag, unit in self._overrides
            if math.isfinite(mag) and mag > 0.0)

    def arm_override(self) -> None:
        """Next accepted face click becomes an override row."""
        self._override_armed = True
        self.set_status(CLICK_TO_OVERRIDE)

    def filter_hit(self, hit):
        """None to accept a named face. A string refuses it."""
        ident = hit if isinstance(hit, str) else getattr(hit, 'identifier', '')
        ident = str(ident or '').strip()
        if not ident or '.' not in ident:
            return NAMED_FACE_REQUIRED
        return None

    def preview_hit(self, hit) -> None:
        """Toggle an opening, or add an override when armed.

        Preview does not write the file.
        """
        ident = hit if isinstance(hit, str) else getattr(hit, 'identifier', '')
        ident = str(ident or '').strip()
        if not ident:
            return
        if self._override_armed:
            self._override_armed = False
            if ident in self._opening_ids:
                self.set_status(OPENING_HAS_NO_THICKNESS.format(face=ident))
                return
            parsed = self.override_thickness_row()
            if parsed is None:
                return
            mag, unit = parsed
            self._set_override(ident, mag, unit)
            self.set_status('')
            return
        if not self._openings_writable:
            self.set_status(OPENINGS_ARE_COMPUTED)
            return
        if ident in self._opening_ids:
            self._opening_ids = [
                item for item in self._opening_ids if item != ident]
        else:
            self._opening_ids.append(ident)
            self._overrides = [
                row for row in self._overrides if row[0] != ident]
            self._sync_override_list()
        self._sync_openings_field()
        self.set_status('')

    def set_status(self, text: str) -> None:
        if not text:
            if self._restore_applicable_refusal():
                return
            self._note.setText('')
            self._note.setStyleSheet('')
            return
        self._note.setText(text)
        if text != CLICK_TO_OVERRIDE:
            self._apply_refusal_style()
        else:
            self._note.setStyleSheet('')

    def cancel(self) -> None:
        """Esc or a second pick session. Write nothing."""
        self.reject()

    def done(self, result: int) -> None:
        from kenforma.ui.pick_session import release
        release(self)
        super().done(result)

    def accept(self) -> None:
        if self._refuse_form_values():
            return
        if self._name_field is not None and self._name_field.refuse():
            return
        clash = set(self.openings()) & {
            row[0] for row in self.face_thickness()}
        if clash:
            face = sorted(clash)[0]
            self.set_status(OPENING_HAS_NO_THICKNESS.format(face=face))
            return
        self.set_status('')
        from kenforma.ui.pick_session import active, commit
        session = active()
        if session is not None and session.owner is self:
            commit()
            self.close()
            return
        super().accept()

    def _sync_openings_field(self) -> None:
        self._openings.setText(', '.join(self._opening_ids))

    def _read_openings_field(self) -> None:
        if not self._openings_writable:
            return
        text = self._openings.text().strip()
        self._opening_ids = [
            part.strip() for part in text.split(',') if part.strip()]

    def _sync_override_list(self) -> None:
        current = self._override_list.currentRow()
        current_ident = (
            self._overrides[current][0]
            if 0 <= current < len(self._overrides) else None)
        keep_typed = (
            current_ident is not None
            and not self._override_field_is_untouched()
        )
        self._override_list.blockSignals(True)
        try:
            self._override_list.clear()
            for ident, mag, unit in self._overrides:
                item = QListWidgetItem(
                    self._format_override_row(ident, mag, unit))
                item.setData(256, ident)
                self._override_list.addItem(item)
            if 0 <= current < self._override_list.count():
                self._override_list.setCurrentRow(current)
        finally:
            self._override_list.blockSignals(False)
        row = self._override_list.currentRow()
        if row < 0 or row >= len(self._overrides):
            return
        ident = self._overrides[row][0]
        if keep_typed and ident == current_ident:
            return
        self._show_selected_override(row)

    def _show_selected_override(self, row: int) -> None:
        if row < 0 or row >= len(self._overrides):
            return
        mag = self._overrides[row][1]
        if not math.isfinite(mag):
            self._override_thickness.clear()
            self._remember_override_seed()
            return
        self._override_thickness.setText(
            f'{_format_override_magnitude(mag)} {self._overrides[row][2]}')
        self._remember_override_seed()

    def _apply_override_thickness(self) -> None:
        row = self._override_list.currentRow()
        if row < 0 or row >= len(self._overrides):
            return
        if self._override_field_is_untouched():
            return
        parsed = self.override_thickness_row()
        if parsed is None:
            return
        mag, unit = parsed
        ident = self._overrides[row][0]
        if ident in self._opening_ids:
            self.set_status(OPENING_HAS_NO_THICKNESS.format(face=ident))
            return
        self._overrides[row][1] = mag
        self._overrides[row][2] = unit
        self._sync_override_list()
        self.set_status('')

    def _set_override(self, ident: str, mag: float, unit: str) -> None:
        for row in self._overrides:
            if row[0] == ident:
                row[1] = mag
                row[2] = unit
                self._sync_override_list()
                return
        self._overrides.append([ident, mag, unit])
        self._sync_override_list()
        self._override_list.setCurrentRow(len(self._overrides) - 1)

    def _remove_selected_override(self) -> None:
        row = self._override_list.currentRow()
        if row < 0 or row >= len(self._overrides):
            return
        del self._overrides[row]
        self._sync_override_list()
        if self._overrides and self._override_list.currentRow() < 0:
            # Removing the last row selects the new last, as Loft's
            # guide list does, so a repeated Delete keeps removing.
            self._override_list.setCurrentRow(len(self._overrides) - 1)
        new_row = self._override_list.currentRow()
        if new_row < 0 or new_row >= len(self._overrides):
            self._override_thickness.clear()
            self._remember_override_seed()
        else:
            self._show_selected_override(new_row)
        self.set_status('')


def ask_shell_place(parent: Optional[QWidget], face: str, *,
                    unit: str = 'mm', taken_names=None):
    """Modal Place-shell form. None if the user cancels.

    Reuses :class:`ShellDialog`; the opening is the face the
    menu named and stays put. The returned record is a
    :class:`~kenforma.ui.shell_place.ShellPlacement`.
    """
    from kenforma.ui.shell_place import ShellPlacement

    dialog = ShellDialog(
        parent,
        unit=unit,
        openings=(face,) if face else (),
        openings_writable=False,
        title='Shell face',
        taken_names=taken_names,
    )
    if dialog.exec() != QDialog.DialogCode.Accepted:
        return None
    return ShellPlacement(
        face=face,
        thickness=dialog.thickness_magnitude(),
        name=dialog._chosen_name(),
        openings=(face,) if face else (),
        face_thickness=dialog.face_thickness(),
    )


def ask_shell_edit(parent: Optional[QWidget], edit, *, unit: str = 'mm'):
    """Modal form, pre-filled. None if the user cancels.

    ``edit`` is a :class:`~kenforma.ui.feature_edit.ShellEdit`. The
    returned record keeps the feature's name; the form collects
    thickness, openings when writable, and per-face overrides.
    """
    from kenforma.ui.feature_edit import ShellEdit

    writable = getattr(edit, 'openings_writable', True)
    override_writable = getattr(edit, 'face_thickness_writable', True)
    dialog = ShellDialog(
        parent,
        unit=unit,
        thickness=getattr(edit, 'thickness', None),
        openings=getattr(edit, 'openings', ()) or (),
        openings_writable=writable,
        face_thickness=getattr(edit, 'face_thickness', ()) or (),
        face_thickness_writable=override_writable,
        title=f"Edit {getattr(edit, 'name', 'shell')}",
    )
    emit_unit = getattr(edit, '_emit_unit', None)
    if emit_unit:
        dialog._write_unit = emit_unit
    if dialog.exec() != QDialog.DialogCode.Accepted:
        return None
    return ShellEdit(
        name=edit.name,
        thickness=dialog.thickness_magnitude(),
        openings=dialog.openings() if writable else getattr(edit, 'openings', ()),
        openings_writable=writable,
        face_thickness=(
            dialog.face_thickness() if override_writable
            else getattr(edit, 'face_thickness', ())),
        face_thickness_writable=override_writable,
        input_unit=unit,
        source_unit=getattr(edit, 'source_unit', '') or '',
        source_magnitude=getattr(edit, 'source_magnitude', None),
        thickness_unchanged=dialog.thickness_unchanged(),
    )


def open_shell_place(parent, face: str = '', *, unit: str = 'mm',
                     taken_names=None, on_commit=None):
    """Modeless Place-shell. ``show()``, not ``exec()``.

    Uses U1's pick session: ``start()`` returns None, viewport
    clicks go through ``offer_pick(hit)``, and OK runs module
    ``commit()``. A pick updates the dialog and writes nothing.
    """
    from kenforma.ui.fillet_dialog import _show_if_session_owner
    from kenforma.ui.pick_session import start
    from kenforma.ui.shell_place import ShellPlacement

    dialog = ShellDialog(
        parent,
        unit=unit,
        openings=(face,) if face else (),
        openings_writable=True,
        title='Shell',
        taken_names=taken_names,
    )

    def _commit():
        if dialog._refuse_form_values():
            start(dialog, pick_filter=dialog.filter_hit,
                  on_preview=dialog.preview_hit, on_commit=_commit)
            return
        placement = ShellPlacement(
            face='',
            thickness=dialog.thickness_magnitude(),
            name=dialog._chosen_name(),
            openings=dialog.openings(),
            face_thickness=dialog.face_thickness(),
        )
        if on_commit is not None:
            on_commit(placement)

    start(dialog, pick_filter=dialog.filter_hit,
          on_preview=dialog.preview_hit, on_commit=_commit)
    _show_if_session_owner(dialog)
    return dialog


def open_shell_edit(parent, edit, *, unit: str = 'mm', on_commit=None):
    """Modeless Edit-shell. ``show()``, not ``exec()``."""
    from kenforma.ui.feature_edit import ShellEdit
    from kenforma.ui.fillet_dialog import _show_if_session_owner
    from kenforma.ui.pick_session import start

    writable = getattr(edit, 'openings_writable', True)
    override_writable = getattr(edit, 'face_thickness_writable', True)
    dialog = ShellDialog(
        parent,
        unit=unit,
        thickness=getattr(edit, 'thickness', None),
        openings=getattr(edit, 'openings', ()) or (),
        openings_writable=writable,
        face_thickness=getattr(edit, 'face_thickness', ()) or (),
        face_thickness_writable=override_writable,
        title=f"Edit {getattr(edit, 'name', 'shell')}",
    )
    emit_unit = getattr(edit, '_emit_unit', None)
    if emit_unit:
        dialog._write_unit = emit_unit

    def _commit():
        if dialog._refuse_form_values():
            start(dialog, pick_filter=dialog.filter_hit,
                  on_preview=dialog.preview_hit, on_commit=_commit)
            return
        asked = ShellEdit(
            name=edit.name,
            thickness=dialog.thickness_magnitude(),
            openings=(
                dialog.openings() if writable
                else getattr(edit, 'openings', ())),
            openings_writable=writable,
            face_thickness=(
                dialog.face_thickness() if override_writable
                else getattr(edit, 'face_thickness', ())),
            face_thickness_writable=override_writable,
        )
        if on_commit is not None:
            on_commit(asked)

    start(dialog, pick_filter=dialog.filter_hit,
          on_preview=dialog.preview_hit, on_commit=_commit)
    _show_if_session_owner(dialog)
    return dialog
