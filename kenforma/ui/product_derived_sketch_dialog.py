"""
kenforma.ui.product_derived_sketch_dialog
=========================================
Keyboard-accessible Derived Sketch… form.

Qt. Source sketch, target plane or planar face, feature name, and a
live-link badge. There is no geometry preview — the copy appears in
the viewport after rebuild. Apply is one existing source-undo write
plus one no-save rebuild. Cancel / Esc write nothing.

Live refusals use wrap-dialog ``_refusal_color`` (weight 600,
``showEvent`` repaint) and disable OK. The 14pt Target group must
not collapse: the layout's minimum size is the sizeHint.
"""

from __future__ import annotations

from typing import Callable, Optional

from kenforma.part._derived_sketch import CANNOT_DELETE_SOURCE, SOURCE_GONE
from kenforma.ui.picking import Refusal
from kenforma.ui.product_derived_sketch import (
    FILE_CHANGED,
    NEED_SKETCH_DISABLED,
    PREVIEW_TIP,
    TITLE_DERIVED_SKETCH,
    UNCHANGED,
    DerivedSketchSpec,
    apply_derived_sketch,
    apply_derived_sketch_to_window,
    current_source,
    derived_sketch_disabled_reason,
    document_length_unit,
    frame_summary_text,
    link_badge_text,
    list_planar_faces,
    list_source_candidates,
    next_derived_name,
    target_summary,
    validate_derived_sketch,
)
from kenforma.ui.product_extrude_conditions import parse_finite

try:
    from PyQt6.QtCore import Qt
    from PyQt6.QtGui import QColor, QKeyEvent, QPalette
    from PyQt6.QtWidgets import (
        QButtonGroup, QComboBox, QDialog, QDialogButtonBox, QFormLayout,
        QHBoxLayout, QLabel, QLayout, QLineEdit, QRadioButton, QSizePolicy,
        QVBoxLayout, QWidget,
    )
    _QT = True
except ImportError:                                # pragma: no cover
    _QT = False


_PLANES = ('XY', 'YZ', 'XZ')
_SOURCE_TIP = (
    'Named 2-D sketches from this part, then existing derived sketches. '
    '3-D sketches cannot be copied. The derived sketch stays live-linked '
    'to this source: every rebuild re-copies it. '
    + SOURCE_GONE.format(name='<derived>', source='<source>')
)
_MISSING_SOURCE_TIP = (
    'If the source no longer resolves to a 2-D sketch, rebuild and load '
    'refuse rather than keeping a stale copy. '
    + CANNOT_DELETE_SOURCE.format(name='<source>', derived='<derived>')
)
_NOTE_ACCESSIBLE_NAME = 'Derived Sketch status'


def _refusal_color(widget: 'QWidget') -> 'QColor':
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


def _theme_colors() -> dict[str, str]:
    from kenforma.ui.theme import chrome_tokens, current_theme

    theme = current_theme()
    tokens = chrome_tokens(theme)
    return {
        'bg': tokens['window'],
        'surface': tokens['surface'],
        'text': tokens['text'],
        'subtext': tokens['secondary'],
        'accent': tokens['accent'],
        'error': theme.hex('error'),
        'line': tokens['line'],
    }


class DerivedSketchDialog(QDialog if _QT else object):
    """Source, target plane or face, name, live-link badge."""

    def __init__(
        self,
        parent=None,
        *,
        source: str = '',
        part=None,
        window=None,
        apply_edit: Optional[Callable] = None,
        source_get: Optional[Callable[[], str]] = None,
        unit: str = '',
    ):
        if not _QT:                                # pragma: no cover
            raise ImportError('PyQt6 required')
        super().__init__(parent)
        self._restyling = False
        self._fitting_note = False
        self._window = window
        self._part = part if part is not None else getattr(
            window, '_last_part', None)
        self._base = source if source else (
            current_source(window) if window is not None else '')
        self._apply_edit = apply_edit
        self._source_get = source_get
        self._unit = unit or document_length_unit(self._base, self._part)
        self._error = ''
        self._refusal_hex = '#8B1A1A'
        self._committed = False
        self._last_edit = None
        self._auto_name = True
        self.setObjectName('derivedSketchDialog')
        self.setModal(True)
        self.setWindowTitle(TITLE_DERIVED_SKETCH)
        self._build()
        self._load_candidates()
        self._refresh_link()

    @property
    def last_error(self) -> str:
        return self._error

    @property
    def committed(self) -> bool:
        return self._committed

    @property
    def last_edit(self):
        return self._last_edit

    def _apply_chrome(self) -> None:
        if getattr(self, '_restyling', False):
            return
        self._restyling = True
        try:
            colors = _theme_colors()
            pal = self.palette()
            pal.setColor(QPalette.ColorRole.Window, QColor(colors['bg']))
            pal.setColor(QPalette.ColorRole.WindowText, QColor(colors['text']))
            pal.setColor(QPalette.ColorRole.Base, QColor(colors['surface']))
            pal.setColor(QPalette.ColorRole.Text, QColor(colors['text']))
            self.setPalette(pal)
            self.setAutoFillBackground(True)
            self.setStyleSheet(
                f'QDialog#derivedSketchDialog {{'
                f' background-color: {colors["bg"]}; color: {colors["text"]}; }}'
                f'QLabel {{ color: {colors["text"]}; }}'
                f'QLabel#derivedLinkBadge, QLabel#derivedFrameSummary, '
                f'QLabel#derivedPreviewNote {{ color: {colors["subtext"]}; }}'
                f'QComboBox, QLineEdit {{'
                f' background-color: {colors["surface"]}; color: {colors["text"]};'
                f' border: 1px solid {colors["line"]}; }}'
            )
        finally:
            self._restyling = False

    def changeEvent(self, event):  # noqa: N802
        super().changeEvent(event)
        if not _QT or event is None:
            return
        from PyQt6.QtCore import QEvent
        if event.type() == QEvent.Type.StyleChange:
            self._apply_chrome()
            if self._error:
                self._paint_refusal_ink()

    def showEvent(self, event) -> None:  # noqa: N802
        super().showEvent(event)
        if self._error:
            self._paint_refusal_ink()
            self._ensure_note_height()
        self._fit_layout()

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        if self._error:
            self._ensure_note_height()

    def _build(self) -> None:
        self._apply_chrome()
        root = QVBoxLayout(self)
        root.setContentsMargins(10, 10, 10, 10)
        root.setSpacing(8)
        root.setSizeConstraint(QLayout.SizeConstraint.SetMinimumSize)

        form = QFormLayout()
        form.setFieldGrowthPolicy(
            QFormLayout.FieldGrowthPolicy.AllNonFixedFieldsGrow)
        form.setRowWrapPolicy(QFormLayout.RowWrapPolicy.DontWrapRows)
        form.setVerticalSpacing(8)

        self._source = QComboBox()
        self._source.setObjectName('derivedSourceCombo')
        self._source.setAccessibleName('Source sketch')
        self._source.setToolTip(_SOURCE_TIP)
        source_label = QLabel('&Source sketch')
        source_label.setBuddy(self._source)
        form.addRow(source_label, self._source)
        self._source.currentIndexChanged.connect(self._on_source_changed)

        target_box = QWidget()
        target_box.setObjectName('derivedTargetBox')
        target_box.setSizePolicy(
            QSizePolicy.Policy.Expanding, QSizePolicy.Policy.MinimumExpanding)
        target_col = QVBoxLayout(target_box)
        target_col.setContentsMargins(0, 0, 0, 0)
        target_col.setSpacing(8)
        target_col.setSizeConstraint(QLayout.SizeConstraint.SetMinimumSize)
        self._target_box = target_box

        self._target_group = QButtonGroup(self)
        self._target_group.setExclusive(True)

        plane_row = QHBoxLayout()
        self._plane_radio = QRadioButton('Reference plane')
        self._plane_radio.setObjectName('derivedPlaneRadio')
        self._plane_radio.setAccessibleName('Reference plane')
        self._plane_radio.setToolTip(
            'Copy onto XY, YZ, or XZ, optionally offset in the document unit.')
        self._plane_radio.setSizePolicy(
            QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Minimum)
        self._target_group.addButton(self._plane_radio, 0)
        self._plane_radio.setChecked(True)
        plane_row.addWidget(self._plane_radio)
        self._plane = QComboBox()
        self._plane.setObjectName('derivedPlaneCombo')
        self._plane.setAccessibleName('Reference plane')
        self._plane.setToolTip(
            'XY, YZ, or XZ. Offset 0 writes the named plane.')
        for name in _PLANES:
            self._plane.addItem(name, name)
        xz = self._plane.findData('XZ')
        if xz >= 0:
            self._plane.setCurrentIndex(xz)
        plane_row.addWidget(self._plane, 1)
        target_col.addLayout(plane_row)

        offset_row = QHBoxLayout()
        self._offset_label = QLabel(f'Offset ({self._unit})')
        self._offset_label.setObjectName('derivedOffsetLabel')
        self._offset_label.setWordWrap(True)
        self._offset_label.setSizePolicy(
            QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Minimum)
        self._offset_label.setBuddy(None)
        offset_row.addWidget(self._offset_label)
        self._offset = QLineEdit('0')
        self._offset.setObjectName('derivedOffsetEdit')
        self._offset.setAccessibleName(f'Offset ({self._unit})')
        self._offset.setToolTip(
            f'Offset along the plane normal, in {self._unit}. '
            '0 writes the named plane; any other finite number writes '
            'part.offset_plane.')
        self._offset.setPlaceholderText(f'({self._unit})')
        offset_row.addWidget(self._offset, 1)
        target_col.addLayout(offset_row)
        self._offset_label.setBuddy(self._offset)

        face_row = QHBoxLayout()
        self._face_radio = QRadioButton('Planar face')
        self._face_radio.setObjectName('derivedFaceRadio')
        self._face_radio.setAccessibleName('Planar face')
        self._face_radio.setToolTip(
            'Copy onto a planar named face (named_face_frame is_plane).')
        self._face_radio.setSizePolicy(
            QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Minimum)
        self._target_group.addButton(self._face_radio, 1)
        face_row.addWidget(self._face_radio)
        self._face = QComboBox()
        self._face.setObjectName('derivedFaceCombo')
        self._face.setAccessibleName('Planar face')
        self._face.setToolTip(
            'Planar named faces on this part. Non-planar faces are omitted.')
        face_row.addWidget(self._face, 1)
        target_col.addLayout(face_row)

        target_label = QLabel('&Target')
        target_label.setBuddy(self._plane_radio)
        form.addRow(target_label, target_box)

        self._plane_radio.toggled.connect(self._sync_target_enabled)
        self._face_radio.toggled.connect(self._sync_target_enabled)
        self._plane.currentIndexChanged.connect(self._refresh_link)
        self._face.currentIndexChanged.connect(self._refresh_link)
        self._offset.textChanged.connect(self._refresh_link)

        self._name = QLineEdit()
        self._name.setObjectName('derivedNameEdit')
        self._name.setAccessibleName('Name')
        self._name.setToolTip(
            'Leave this blank to use the grey kernel name. '
            'A typed name must be unique on this part.')
        name_label = QLabel('&Name')
        name_label.setBuddy(self._name)
        form.addRow(name_label, self._name)
        self._name.textEdited.connect(self._on_name_edited)
        self._name.textChanged.connect(self._refresh_link)

        root.addLayout(form)

        self._badge = QLabel('')
        self._badge.setObjectName('derivedLinkBadge')
        self._badge.setWordWrap(True)
        self._badge.setToolTip(_MISSING_SOURCE_TIP)
        self._badge.setAccessibleName('Live-link badge')
        self._badge.setSizePolicy(
            QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Minimum)
        root.addWidget(self._badge)

        self._summary = QLabel('')
        self._summary.setObjectName('derivedFrameSummary')
        self._summary.setWordWrap(True)
        self._summary.setToolTip(PREVIEW_TIP)
        self._summary.setAccessibleName('Source and target frame')
        self._summary.setSizePolicy(
            QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Minimum)
        root.addWidget(self._summary)

        self._preview_note = QLabel(
            'No geometry preview. ' + PREVIEW_TIP)
        self._preview_note.setObjectName('derivedPreviewNote')
        self._preview_note.setWordWrap(True)
        self._preview_note.setToolTip(PREVIEW_TIP)
        self._preview_note.setAccessibleName(PREVIEW_TIP)
        self._preview_note.setSizePolicy(
            QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Minimum)
        root.addWidget(self._preview_note)

        self._note = QLabel('')
        self._note.setObjectName('derivedError')
        self._note.setWordWrap(True)
        self._note.setMinimumHeight(28)
        self._note.setAccessibleName(_NOTE_ACCESSIBLE_NAME)
        self._note.setSizePolicy(
            QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Minimum)
        root.addWidget(self._note)

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok
            | QDialogButtonBox.StandardButton.Cancel
        )
        self._ok = buttons.button(QDialogButtonBox.StandardButton.Ok)
        self._ok.setObjectName('derivedOk')
        self._ok.setDefault(True)
        self._ok.setToolTip(
            'Write part.derived_sketch and rebuild. One undo removes it.')
        self._cancel = buttons.button(QDialogButtonBox.StandardButton.Cancel)
        self._cancel.setObjectName('derivedCancel')
        self._cancel.setAutoDefault(False)
        self._cancel.setToolTip('Close without writing source or rebuilding.')
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        root.addWidget(buttons)
        self._buttons = buttons

        self.setTabOrder(self._source, self._plane_radio)
        self.setTabOrder(self._plane_radio, self._plane)
        self.setTabOrder(self._plane, self._offset)
        self.setTabOrder(self._offset, self._face_radio)
        self.setTabOrder(self._face_radio, self._face)
        self.setTabOrder(self._face, self._name)
        self.setTabOrder(self._name, self._ok)
        self.setTabOrder(self._ok, self._cancel)
        self.setMinimumWidth(520)
        self._sync_target_enabled()

    def _load_candidates(self) -> None:
        self._source.blockSignals(True)
        self._source.clear()
        for row in list_source_candidates(self._base, self._part):
            self._source.addItem(row.name, (row.name, row.kind, row.plane))
        self._source.blockSignals(False)
        self._face.blockSignals(True)
        self._face.clear()
        for ident in list_planar_faces(self._part):
            self._face.addItem(ident, ident)
        self._face.blockSignals(False)
        if self._source.count():
            self._apply_default_name(self.source_name())
        self._sync_target_enabled()

    def _sync_target_enabled(self, *_args) -> None:
        plane = self._plane_radio.isChecked()
        self._plane.setEnabled(plane)
        self._offset.setEnabled(plane)
        self._offset_label.setEnabled(plane)
        self._face.setEnabled(not plane)
        self._refresh_link()

    def _apply_default_name(self, source: str) -> None:
        del source
        shown = next_derived_name(self._part)
        self._name.setPlaceholderText(shown)
        if not self._auto_name:
            return
        self._name.blockSignals(True)
        self._name.setText('')
        self._name.blockSignals(False)

    def _on_source_changed(self, *_args) -> None:
        if self._auto_name:
            self._apply_default_name(self.source_name())
        self._refresh_link()

    def _on_name_edited(self, text: str) -> None:
        self._auto_name = not str(text or '').strip()

    def source_name(self) -> str:
        data = self._source.currentData()
        if isinstance(data, tuple) and data:
            return str(data[0] or '')
        return str(self._source.currentText() or '')

    def source_plane(self) -> str:
        data = self._source.currentData()
        if isinstance(data, tuple) and len(data) >= 3:
            return str(data[2] or '')
        return ''

    def collect(self) -> DerivedSketchSpec:
        plane = True
        if self._face_radio.isChecked():
            plane = False
        offset_text = self._offset.text()
        from kenforma.ui.product_derived_sketch import normalize_number_text
        parsed = parse_finite(normalize_number_text(offset_text))
        if str(offset_text).strip() == '':
            parsed = 0.0
        face = self._face.currentData()
        if face is None:
            face = self._face.currentText()
        plane_name = str(
            self._plane.currentData() or self._plane.currentText() or 'XZ')
        return DerivedSketchSpec(
            source=self.source_name(),
            name=self._name.text(),
            target_kind='plane' if plane else 'face',
            plane=plane_name,
            offset=0.0 if parsed is None else float(parsed),
            offset_text=offset_text,
            face=str(face or ''),
            length_unit=self._unit,
            name_explicit=bool(str(self._name.text() or '').strip()),
        )

    def _refresh_link(self, *_args) -> None:
        spec = self.collect()
        source = spec.source or 'source'
        self._badge.setText(link_badge_text(source))
        self._badge.setToolTip(
            link_badge_text(source) + ' ' + _MISSING_SOURCE_TIP)
        self._summary.setText(frame_summary_text(
            source, self.source_plane() or 'plane', target_summary(spec),
        ))
        self._summary.setToolTip(PREVIEW_TIP)
        self._score()

    def _score(self) -> None:
        """Cheap live checks only. Full runner preflight is commit/OK."""
        if getattr(self, '_ok', None) is None:
            return
        live = self._live_source()
        if live != self._base:
            self._show_refusal(FILE_CHANGED)
            return
        spec = self.collect()
        refused = validate_derived_sketch(
            spec, part=self._part, source=live)
        if refused is not None:
            self._show_refusal(refused[0])
            return
        self._clear_refusal()

    def set_status(self, text: str) -> None:
        if text:
            self._show_refusal(text)
        else:
            self._clear_refusal()

    def _paint_refusal_ink(self) -> None:
        self._refusal_hex = _refusal_color(self).name()
        self._note.setStyleSheet(
            f'color: {self._refusal_hex}; font-weight: 600;')

    def _show_refusal(self, reason: str) -> None:
        self._error = reason or ''
        self._note.setText(self._error)
        self._note.setToolTip(self._error)
        self._note.setAccessibleName(_NOTE_ACCESSIBLE_NAME)
        self._note.setAccessibleDescription(self._error)
        self._paint_refusal_ink()
        if getattr(self, '_ok', None) is not None:
            self._ok.setEnabled(False)
        if self.isVisible():
            self._ensure_note_height()

    def _clear_refusal(self) -> None:
        self._error = ''
        self._note.setText('')
        self._note.setToolTip('')
        self._note.setStyleSheet('')
        self._note.setAccessibleDescription('')
        if getattr(self, '_ok', None) is not None:
            enabled = bool(self.source_name()) or self._source.count() > 0
            if not enabled:
                self._error = NEED_SKETCH_DISABLED
                self._note.setText(self._error)
                self._paint_refusal_ink()
            self._ok.setEnabled(enabled)

    def _ensure_note_height(self) -> None:
        if self._fitting_note:
            return
        self._fitting_note = True
        try:
            note = self._note
            if not note.text():
                note.setMinimumHeight(28)
                return
            layout = self.layout()
            if layout is not None:
                layout.activate()
            width = max(note.width(), 1)
            needed = note.heightForWidth(width)
            if needed > 0:
                note.setMinimumHeight(needed)
            if layout is not None:
                layout.activate()
            self._fit_layout()
        finally:
            self._fitting_note = False

    def _fit_layout(self) -> None:
        layout = self.layout()
        if layout is not None:
            layout.activate()
        for widget in (
            self._plane_radio, self._offset_label, self._face_radio,
            self._target_box, self._badge, self._summary,
            self._preview_note, self._note,
        ):
            if widget is None:
                continue
            width = max(widget.width(), 1)
            hint_h = widget.sizeHint().height()
            needed = 0
            if widget.hasHeightForWidth():
                needed = widget.heightForWidth(width)
            floor = max(hint_h, needed)
            if floor > 0:
                widget.setMinimumHeight(floor)
        if layout is not None:
            layout.activate()
        hint = self.sizeHint()
        min_hint = self.minimumSizeHint()
        width = max(self.width(), hint.width(), min_hint.width(), 520)
        height = max(self.height(), hint.height(), min_hint.height())
        if width > self.width() or height > self.height():
            self.resize(width, height)

    def _focus_field(self, field: str) -> None:
        widget = {
            'offset': self._offset,
            'name': self._name,
            'source': self._source,
            'face': self._face,
            'plane': self._plane,
        }.get(field)
        if widget is not None:
            widget.setFocus(Qt.FocusReason.OtherFocusReason)

    def _live_source(self) -> str:
        if callable(self._source_get):
            return str(self._source_get() or '')
        if self._window is not None:
            return current_source(self._window)
        return self._base

    def _preflight_field(self, message: str) -> str:
        if (message or '') == UNCHANGED:
            return ''
        lowered = (message or '').lower()
        if 'offset' in lowered or 'decimal' in lowered or 'point for' in lowered:
            return 'offset'
        if 'name' in lowered or 'duplicate' in lowered or 'already exists' in lowered:
            return 'name'
        if 'itself' in lowered or 'cycle' in lowered or 'sketch' in lowered:
            return 'source'
        if 'face' in lowered or 'plane' in lowered:
            return 'face' if self._face_radio.isChecked() else 'plane'
        return 'name'

    def commit(self) -> bool:
        """Validate and write one source edit. False leaves the buffer alone."""
        live = self._live_source()
        if live != self._base:
            self._show_refusal(FILE_CHANGED)
            self._ok.setEnabled(False)
            return False
        spec = self.collect()
        refused = validate_derived_sketch(
            spec, part=self._part, source=live)
        if refused is not None:
            self._show_refusal(refused[0])
            self._focus_field(refused[1])
            return False
        path = getattr(self._window, '_file_path', None)
        if callable(self._apply_edit):
            edit = apply_derived_sketch(
                self._base, spec, part=self._part, file_path=path)
            if isinstance(edit, Refusal):
                self._show_refusal(str(edit))
                self._focus_field(self._preflight_field(edit.message))
                return False
            ok = self._apply_edit(edit)
            if ok is False:
                self._show_refusal(UNCHANGED)
                return False
            self._last_edit = edit
            self._committed = True
            self._clear_refusal()
            return True
        if self._window is not None:
            edit = apply_derived_sketch_to_window(self._window, spec)
            if isinstance(edit, Refusal):
                self._show_refusal(str(edit))
                self._focus_field(self._preflight_field(edit.message))
                return False
            self._last_edit = edit
            self._committed = True
            self._clear_refusal()
            return True
        edit = apply_derived_sketch(
            self._base, spec, part=self._part, file_path=path)
        if isinstance(edit, Refusal):
            self._show_refusal(str(edit))
            self._focus_field(self._preflight_field(edit.message))
            return False
        self._last_edit = edit
        self._committed = True
        return True

    def accept(self) -> None:
        if not self.commit():
            return
        super().accept()

    def reject(self) -> None:
        self._committed = False
        self._last_edit = None
        super().reject()

    def keyPressEvent(self, event: QKeyEvent):  # noqa: N802
        if event.key() == Qt.Key.Key_Escape:
            self.reject()
            event.accept()
            return
        super().keyPressEvent(event)


def open_derived_sketch_dialog(window, *, exec_dialog: bool = True):
    """Palette entry: open the form bound to ``window``."""
    reason = derived_sketch_disabled_reason(window)
    if reason:
        bar = getattr(window, '_statusbar', None)
        show = getattr(bar, 'show_error', None)
        if callable(show):
            show(reason)
        return None
    source = current_source(window)
    part = getattr(window, '_last_part', None)
    parent = None
    if _QT:
        from PyQt6.QtWidgets import QWidget
        if isinstance(window, QWidget):
            parent = window
    dialog = DerivedSketchDialog(
        parent=parent,
        window=window,
        source=source,
        part=part,
        source_get=lambda: current_source(window),
    )
    if window is not None:
        window._derived_sketch_dialog = dialog
    if exec_dialog and _QT:
        dialog.exec()
    return dialog


__all__ = (
    'DerivedSketchDialog',
    'open_derived_sketch_dialog',
    '_refusal_color',
)
