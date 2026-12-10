"""
kenforma.ui.wrap_dialog
=======================
The small Place-wrap form — emboss / deboss, depth, and a name.

Qt. The decision of *what* to write lives on
:class:`~kenforma.ui.wrap_place.WrapPlacement`; this widget only
collects those fields. Tests that do not need a dialog stub
``KenformaMainWindow._ask_wrap_place``.
"""

from __future__ import annotations

import math
from typing import Optional

from PyQt6.QtCore import Qt
from PyQt6.QtGui import QColor, QFontMetrics, QPalette
from PyQt6.QtWidgets import (
    QComboBox, QDialog, QDialogButtonBox, QFormLayout,
    QLabel, QLineEdit, QSizePolicy, QVBoxLayout, QWidget,
)

from kenforma.ui._numeric_text import normalize_numeric_text
from kenforma.ui.elided_name import fit_name_label
from kenforma.ui.form_gap import follow_chrome_gap

DEFAULT_DEPTH_BY_UNIT = {
    'mm': 1.0,
    'cm': 0.1,
    'm': 0.001,
    'inch': 0.04,
    'in': 0.04,
}

_MODE_ROWS = (
    ('emboss', 'Emboss'),
    ('deboss', 'Deboss'),
)
_SKETCH_PROMPT = (
    'Pick a closed sketch and a named cylindrical face, then Wrap.'
)
_FACE_PROMPT = 'Select a cylindrical face'
_SCOPE_NOTICE = (
    'Emboss and deboss support cylindrical faces only.'
)
_DEPTH_NOTE = 'Wrap needs a depth in {unit}.'
DEPTH_NOT_FINITE = (
    'Wrap depth must be a finite number. Type a depth in {unit}.'
)
_NOTE_ACCESSIBLE_NAME = 'Wrap depth reason'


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
    if not surfaces:
        surfaces = ['#ffffff']
    dark = '#8B1A1A'
    light = current_theme().error
    dark_min = min(contrast_ratio(dark, bg) for bg in surfaces)
    light_min = min(contrast_ratio(light, bg) for bg in surfaces)
    if light_min > dark_min:
        return QColor(light)
    return QColor(dark)


def default_wrap_depth(unit: str = 'mm') -> float:
    """A sensible wrap depth for ``unit`` (1 mm / 0.04 inch)."""
    key = (unit or 'mm').strip().lower()
    if key in DEFAULT_DEPTH_BY_UNIT:
        return DEFAULT_DEPTH_BY_UNIT[key]
    return 1.0


class WrapDialog(QDialog):
    """Emboss / Deboss, depth, and an optional name.

    The cylinder-only scope notice stays visible; it is not the
    depth-validation row.
    """

    def __init__(self, parent: Optional[QWidget] = None, *,
                 unit: str = 'mm',
                 depth: Optional[float] = None,
                 mode: str = 'emboss',
                 name: str = '',
                 title: str = 'Wrap',
                 sketch_name: str = '',
                 face: str = '',
                 source: str = ''):
        super().__init__(parent)
        self.setWindowTitle(title)
        self._unit = unit
        self._source = source or ''
        self._refusal = ''
        self._refusal_hex = _refusal_color(self).name()

        self._sketch = QLabel('')
        self._sketch.setWordWrap(True)
        self._sketch.setObjectName('wrapSketchName')
        # Sketch and face names are typed text (Sk<b>&1, Pad<A>&B.top);
        # plain text keeps <b> from being read as a tag.
        self._sketch.setTextFormat(Qt.TextFormat.PlainText)
        shown = (sketch_name or '').strip() or _SKETCH_PROMPT
        self._sketch.setText(shown)
        self._sketch.setToolTip(_SKETCH_PROMPT)
        if (sketch_name or '').strip():
            fit_name_label(self._sketch, shown)

        self._face = QLabel('')
        self._face.setWordWrap(True)
        self._face.setObjectName('wrapFaceName')
        self._face.setTextFormat(Qt.TextFormat.PlainText)
        self._face.setText((face or '').strip() or _FACE_PROMPT)
        if (face or '').strip():
            fit_name_label(self._face, face.strip())

        self._mode = QComboBox()
        self._mode.setObjectName('wrapMode')
        for key, label in _MODE_ROWS:
            self._mode.addItem(label, key)
        mode_index = self._mode.findData(mode)
        if mode_index >= 0:
            self._mode.setCurrentIndex(mode_index)
        self._mode.currentIndexChanged.connect(self._on_mode_changed)

        self._depth = QLineEdit()
        self._depth.setObjectName('wrapDepth')
        self._depth.setPlaceholderText(f'Depth ({unit})')
        if depth is not None:
            self._depth.setText(f'{depth:g}')
        self._depth.textChanged.connect(self._on_depth_changed)

        self._name = QLineEdit()
        self._name.setObjectName('wrapName')
        self._name.setPlaceholderText('Auto (Wrap1)')
        if name:
            self._name.setText(name)

        self._note = QLabel('')
        self._note.setWordWrap(True)
        self._note.setObjectName('wrapDepthNote')
        self._note.setAccessibleName(_NOTE_ACCESSIBLE_NAME)
        self._note.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self._note.setTextInteractionFlags(
            Qt.TextInteractionFlag.TextSelectableByMouse
            | Qt.TextInteractionFlag.TextSelectableByKeyboard)
        self._note.setAlignment(
            Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop)
        self._note.setSizePolicy(
            QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Minimum)
        self._fitting_note = False

        self._scope = QLabel(_SCOPE_NOTICE)
        self._scope.setWordWrap(True)
        self._scope.setObjectName('wrapScopeNote')
        self._scope.setAccessibleName(_SCOPE_NOTICE)
        self._scope.setForegroundRole(QPalette.ColorRole.PlaceholderText)

        form = QFormLayout()
        follow_chrome_gap(form, self)
        form.addRow('Sketch', self._sketch)
        form.addRow('Face', self._face)
        form.addRow('Mode', self._mode)
        form.addRow(f'Depth ({unit})', self._depth)
        form.addRow('Name', self._name)

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok
            | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        self._buttons = buttons

        layout = QVBoxLayout(self)
        layout.addWidget(self._scope)
        layout.addLayout(form)
        layout.addWidget(self._note)
        layout.addWidget(buttons)

    def depth_magnitude(self) -> Optional[float]:
        text = self._depth.text().strip()
        if not text:
            return None
        raw = normalize_numeric_text(text)
        try:
            value = float(raw)
        except (TypeError, ValueError, OverflowError):
            return None
        if not math.isfinite(value):
            return None
        mm = self._saved_mm(value)
        if mm is None or not math.isfinite(mm):
            return None
        return value

    def mode(self) -> str:
        return str(self._mode.currentData() or 'emboss')

    def feature_name(self) -> str:
        return self._name.text().strip()

    def accept(self) -> None:
        reason = self._depth_refusal()
        if reason is not None:
            self._show_refusal(reason, self._depth)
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

    def _depth_needed(self) -> str:
        return _DEPTH_NOTE.format(unit=self._unit)

    def _depth_not_finite(self) -> str:
        return DEPTH_NOT_FINITE.format(unit=self._unit)

    def _depth_refusal(self) -> Optional[str]:
        text = self._depth.text().strip()
        if not text:
            return self._depth_needed()
        raw = normalize_numeric_text(text)
        try:
            value = float(raw)
        except (TypeError, ValueError, OverflowError):
            return self._depth_needed()
        if not math.isfinite(value):
            return self._depth_not_finite()
        mm = self._saved_mm(value)
        if mm is None:
            return unit_unresolved_reason(self._unit)
        if not math.isfinite(mm):
            return self._depth_not_finite()
        return None

    def _saved_mm(self, value: float) -> Optional[float]:
        """Dialog units converted to millimetres, or None when unresolved."""
        return _mm_magnitude(value, self._unit, self._source)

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
        self._depth.setAccessibleDescription(reason)
        if field is not None:
            field.setFocus()
        if self.isVisible():
            self._ensure_note_height()

    def _note_needed_height(self) -> int:
        note = self._note
        width = max(note.width(), 1)
        wrapped = note.heightForWidth(width)
        flags = int(
            Qt.TextFlag.TextWordWrap
            | Qt.AlignmentFlag.AlignLeft
            | Qt.AlignmentFlag.AlignTop)
        bounds = QFontMetrics(note.font()).boundingRect(
            0, 0, width, 10000, flags, note.text())
        return max(wrapped, bounds.height(), 0)

    def _ensure_note_height(self) -> None:
        if self._fitting_note:
            return
        self._fitting_note = True
        try:
            note = self._note
            if not note.text():
                note.setMinimumHeight(0)
                return
            layout = self.layout()
            if layout is not None:
                layout.activate()
            needed = self._note_needed_height()
            if needed > 0:
                note.setMinimumHeight(needed)
            if layout is not None:
                layout.activate()
            hint = self.minimumSizeHint()
            target_h = max(self.height(), hint.height())
            buttons = self._buttons
            note_bottom = note.mapTo(
                self, note.rect().bottomRight()).y()
            button_top = buttons.mapTo(
                self, buttons.rect().topLeft()).y()
            if note_bottom >= button_top:
                target_h = max(
                    target_h,
                    self.height() + (note_bottom - button_top + 1))
            if self.height() < target_h:
                self.resize(self.width(), target_h)
        finally:
            self._fitting_note = False

    def _clear_refusal(self) -> None:
        self._refusal = ''
        self._note.setText('')
        self._note.setMinimumHeight(0)
        self._note.setStyleSheet('')
        self._note.setAccessibleDescription('')
        self._depth.setAccessibleDescription('')

    def _on_depth_changed(self, _text: str = '') -> None:
        if not self._refusal:
            return
        reason = self._depth_refusal()
        if reason is None:
            self._clear_refusal()
        else:
            self._show_refusal(reason)

    def _on_mode_changed(self, *_args) -> None:
        if self._refusal:
            self._show_refusal(self._refusal, None)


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


def ask_wrap_place(parent: Optional[QWidget], *, sketch_name: str,
                   face: str, unit: str = 'mm', source: str = ''):
    """Modal Place-wrap form. None if the user cancels.

    Returns ``(mode, depth, name)`` in ``unit``.
    """
    dialog = WrapDialog(
        parent,
        unit=unit,
        depth=default_wrap_depth(unit),
        title='Wrap',
        sketch_name=sketch_name,
        face=face,
        source=source or '',
    )
    if dialog.exec() != QDialog.DialogCode.Accepted:
        return None
    depth = dialog.depth_magnitude()
    if depth is None:
        return None
    return (
        dialog.mode(),
        depth,
        dialog.feature_name(),
    )
