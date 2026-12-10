"""
kenforma.ui.product_oring_groove_dialog
=======================================
Keyboard-accessible O-Ring Groove… form.

Qt. Apply is one existing source-undo write plus one rebuild.
Cancel / Esc leave source and the model unchanged. Switching seal
type hides the other fields and never emits them. There is no
o-ring body and no helical viewport preview.
"""

from __future__ import annotations

from typing import Callable, Optional

from kenforma.ui.picking import Refusal
from kenforma.ui.product_oring_groove import (
    CUT_INTO_LABEL,
    CUT_UP_LABEL,
    DEFAULT_SPEC,
    DIR_INTO,
    DIR_UP,
    DISCLOSURE,
    GLAND_FEMALE,
    GLAND_FEMALE_LABEL,
    GLAND_MALE,
    GLAND_MALE_LABEL,
    MODE_FACE,
    MODE_RADIAL,
    SEAL_FACE_LABEL,
    SEAL_RADIAL_LABEL,
    SEED_SPECS,
    TITLE_ORING_GROOVE,
    UNCHANGED,
    apply_oring_groove,
    apply_oring_groove_to_window,
    current_source,
    document_length_unit,
    length_unit_label,
    oring_groove_disabled_reason,
    preflight_oring_groove,
    seed_face_offset_text,
    seed_radial_texts,
    spec_info_line,
    validate_oring_groove_input,
)

try:
    from PyQt6.QtCore import Qt
    from PyQt6.QtGui import QColor, QKeyEvent, QPalette
    from PyQt6.QtWidgets import (
        QButtonGroup, QComboBox, QDialog, QDialogButtonBox, QFormLayout,
        QHBoxLayout, QLabel, QLineEdit, QRadioButton, QSizePolicy,
        QVBoxLayout, QWidget,
    )
    _QT = True
except ImportError:                                # pragma: no cover
    _QT = False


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


def _refusal_ink(widget: QWidget) -> QColor:
    """Ink that stays ≥ 3:1 on the live Window, not the construct palette."""
    from kenforma.ui.theme import contrast_ratio, current_theme

    surfaces = []
    node = widget
    while node is not None:
        pal = node.palette()
        surfaces.append(pal.color(QPalette.ColorRole.Window).name())
        node = node.parentWidget()
    if not surfaces:
        surfaces.append('#FFFFFF')
    dark = '#8B1A1A'
    light = current_theme().error
    dark_min = min(contrast_ratio(dark, bg) for bg in surfaces)
    light_min = min(contrast_ratio(light, bg) for bg in surfaces)
    if light_min > dark_min:
        return QColor(light)
    return QColor(dark)


class ORingGrooveDialog(QDialog if _QT else object):
    """Face-seal or radial AS568 gland for one evaluated Part."""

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
        self._window = window
        self._part = part if part is not None else getattr(
            window, '_last_part', None)
        self._base = source if source else (
            current_source(window) if window is not None else '')
        self._apply_edit = apply_edit
        self._source_get = source_get
        self._unit = unit or document_length_unit(self._base, self._part)
        self._unit_label = length_unit_label(self._unit)
        self._error = ''
        self._committed = False
        self._last_edit = None
        self._note_live = False
        self._refusal_hex = '#8B1A1A'
        self.setObjectName('oringGrooveDialog')
        self.setModal(True)
        self.setWindowTitle(TITLE_ORING_GROOVE)
        self._build()
        self._seed()
        self._apply_mode()
        self._refresh_info()
        self._refresh_validity()

    @property
    def last_error(self) -> str:
        return self._error

    @property
    def committed(self) -> bool:
        return self._committed

    @property
    def last_edit(self):
        return self._last_edit

    def selected_mode(self) -> str:
        return MODE_RADIAL if self._seal_radial.isChecked() else MODE_FACE

    def spec_text(self) -> str:
        return self._size.currentText()

    def offset_text(self) -> str:
        return self._offset.text()

    def selected_direction(self) -> str:
        return DIR_UP if self._direction.currentData() == DIR_UP else DIR_INTO

    def groove_dia_text(self) -> str:
        return self._groove_dia.text()

    def selected_gland(self) -> str:
        return (
            GLAND_FEMALE
            if self._gland.currentData() == GLAND_FEMALE
            else GLAND_MALE
        )

    def seal_dia_text(self) -> str:
        return self._seal_dia.text()

    def z_center_text(self) -> str:
        return self._centre_z.text()

    def name_text(self) -> str:
        return self._name.text()

    def info_text(self) -> str:
        return self._info.text()

    def set_mode(self, mode: str) -> None:
        if str(mode).strip().lower() == MODE_RADIAL:
            self._seal_radial.setChecked(True)
        else:
            self._seal_face.setChecked(True)
        self._apply_mode()

    def set_spec(self, text: str) -> None:
        index = self._size.findText(text)
        if index >= 0:
            self._size.setCurrentIndex(index)
        else:
            self._size.setEditText(text)

    def set_offset(self, text: str) -> None:
        self._offset.setText(text)

    def set_direction(self, direction: str) -> None:
        index = self._direction.findData(direction)
        if index >= 0:
            self._direction.setCurrentIndex(index)

    def set_groove_dia(self, text: str) -> None:
        self._groove_dia.setText(text)

    def set_gland(self, gland: str) -> None:
        index = self._gland.findData(gland)
        if index >= 0:
            self._gland.setCurrentIndex(index)

    def set_seal_dia(self, text: str) -> None:
        self._seal_dia.setText(text)

    def set_z_center(self, text: str) -> None:
        self._centre_z.setText(text)

    def set_name(self, text: str) -> None:
        self._name.setText(text)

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
            ink = _refusal_ink(self)
            self._refusal_hex = ink.name()
            self.setStyleSheet(
                f'QDialog#oringGrooveDialog {{'
                f' background-color: {colors["bg"]}; color: {colors["text"]}; }}'
                f'QLabel {{ color: {colors["text"]}; }}'
                f'QLabel#oringNote {{ color: {self._refusal_hex}; '
                f'font-weight: 600; }}'
                f'QLabel#oringDisclosure, QLabel#oringSpecInfo {{'
                f' color: {colors["subtext"]}; }}'
                f'QRadioButton {{ color: {colors["text"]}; }}'
            )
            if getattr(self, '_note', None) is not None:
                self._paint_refusal_ink()
        finally:
            self._restyling = False

    def changeEvent(self, event):  # noqa: N802
        super().changeEvent(event)
        if not _QT or event is None:
            return
        from PyQt6.QtCore import QEvent
        if event.type() == QEvent.Type.StyleChange:
            self._apply_chrome()

    def showEvent(self, event) -> None:  # noqa: N802
        super().showEvent(event)
        self._paint_refusal_ink()
        self._fit_wrapped_labels()
        self._refresh_validity()

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        self._fit_wrapped_labels()

    def _build(self) -> None:
        self._apply_chrome()
        root = QVBoxLayout(self)
        root.setContentsMargins(10, 10, 10, 10)
        root.setSpacing(8)

        self._disclosure = QLabel(DISCLOSURE)
        self._disclosure.setObjectName('oringDisclosure')
        self._disclosure.setWordWrap(True)
        self._disclosure.setSizePolicy(
            QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Minimum)
        self._disclosure.setToolTip(
            'The command cuts the Parker gland into the solid. It does '
            'not add an o-ring body. v1 grooves sit on the part Z axis.')
        root.addWidget(self._disclosure)

        form = QFormLayout()
        form.setFieldGrowthPolicy(
            QFormLayout.FieldGrowthPolicy.ExpandingFieldsGrow)
        self._form = form

        seal_row = QWidget()
        seal_row.setObjectName('oringSealRow')
        seal_layout = QHBoxLayout(seal_row)
        seal_layout.setContentsMargins(0, 0, 0, 0)
        self._seal_face = QRadioButton(SEAL_FACE_LABEL)
        self._seal_face.setObjectName('oringSealFace')
        self._seal_face.setAccessibleName(SEAL_FACE_LABEL)
        self._seal_face.setChecked(True)
        self._seal_radial = QRadioButton(SEAL_RADIAL_LABEL)
        self._seal_radial.setObjectName('oringSealRadial')
        self._seal_radial.setAccessibleName(SEAL_RADIAL_LABEL)
        seal_group = QButtonGroup(self)
        seal_group.setObjectName('oringSealGroup')
        seal_group.addButton(self._seal_face)
        seal_group.addButton(self._seal_radial)
        seal_layout.addWidget(self._seal_face)
        seal_layout.addWidget(self._seal_radial)
        seal_layout.addStretch(1)
        seal_label = QLabel('&Seal')
        seal_label.setBuddy(self._seal_face)
        form.addRow(seal_label, seal_row)
        self._seal_face.toggled.connect(self._on_seal_changed)

        self._size = QComboBox()
        self._size.setObjectName('oringSize')
        self._size.setAccessibleName('Size')
        self._size.setEditable(True)
        spec_edit = self._size.lineEdit()
        if spec_edit is not None:
            spec_edit.setObjectName('oringSize')
        self._size.setToolTip(
            'AS568 dash number. Parker handbook sizes in the v1 table: '
            '4-50, 102-178, 201-284, 309-395, 425-475.')
        for item in SEED_SPECS:
            self._size.addItem(item)
        self._size.setCurrentText(DEFAULT_SPEC)
        size_label = QLabel('S&ize')
        size_label.setBuddy(self._size)
        form.addRow(size_label, self._size)
        self._size.currentTextChanged.connect(self._on_fields_changed)
        root.addLayout(form)

        self._face_box = QWidget()
        self._face_box.setObjectName('oringFaceFields')
        face_form = QFormLayout(self._face_box)
        face_form.setContentsMargins(0, 0, 0, 0)
        face_form.setFieldGrowthPolicy(
            QFormLayout.FieldGrowthPolicy.ExpandingFieldsGrow)

        self._offset = QLineEdit()
        self._offset.setObjectName('oringFaceOffset')
        self._offset.setAccessibleName(
            f'Face offset from XY ({self._unit_label})')
        self._offset.setToolTip(
            f'Z height of the face in {self._unit_label}. 0 is the XY '
            'plane. A slab extruded +Z from XY uses the thickness.')
        offset_label = QLabel(f'Face offset from XY ({self._unit_label})')
        offset_label.setBuddy(self._offset)
        face_form.addRow(offset_label, self._offset)

        self._direction = QComboBox()
        self._direction.setObjectName('oringCutDirection')
        self._direction.setAccessibleName('Cut direction')
        self._direction.addItem(CUT_INTO_LABEL, DIR_INTO)
        self._direction.addItem(CUT_UP_LABEL, DIR_UP)
        self._direction.setCurrentIndex(0)
        self._direction.setToolTip(
            'Into the part (−Z) is the default from a +Z face. Up (+Z) '
            'enters from the opposite side.')
        dir_label = QLabel('Cut direction')
        dir_label.setBuddy(self._direction)
        face_form.addRow(dir_label, self._direction)

        self._groove_dia = QLineEdit()
        self._groove_dia.setObjectName('oringGrooveDiameter')
        self._groove_dia.setAccessibleName(
            f'Groove diameter ({self._unit_label})')
        self._groove_dia.setPlaceholderText('O-ring midline')
        self._groove_dia.setToolTip(
            f'Groove mean diameter in {self._unit_label}. Empty uses the '
            'o-ring midline (ID + CS).')
        groove_label = QLabel(f'Groove diameter ({self._unit_label})')
        groove_label.setBuddy(self._groove_dia)
        face_form.addRow(groove_label, self._groove_dia)
        self._offset.textChanged.connect(self._on_fields_changed)
        self._direction.currentIndexChanged.connect(self._on_fields_changed)
        self._groove_dia.textChanged.connect(self._on_fields_changed)
        root.addWidget(self._face_box)

        self._radial_box = QWidget()
        self._radial_box.setObjectName('oringRadialFields')
        radial_form = QFormLayout(self._radial_box)
        radial_form.setContentsMargins(0, 0, 0, 0)
        radial_form.setFieldGrowthPolicy(
            QFormLayout.FieldGrowthPolicy.ExpandingFieldsGrow)

        self._gland = QComboBox()
        self._gland.setObjectName('oringGland')
        self._gland.setAccessibleName('Gland')
        self._gland.addItem(GLAND_MALE_LABEL, GLAND_MALE)
        self._gland.addItem(GLAND_FEMALE_LABEL, GLAND_FEMALE)
        self._gland.setCurrentIndex(0)
        self._gland.setToolTip(
            'Shaft (male) cuts into a shaft OD. Bore (female) cuts into '
            'a bore ID. The cylinder must be on the part Z axis.')
        gland_label = QLabel('Gland')
        gland_label.setBuddy(self._gland)
        radial_form.addRow(gland_label, self._gland)

        self._seal_dia = QLineEdit()
        self._seal_dia.setObjectName('oringSealDiameter')
        self._seal_dia.setAccessibleName(
            f'Seal diameter ({self._unit_label})')
        self._seal_dia.setToolTip(
            f'Shaft OD or bore ID in {self._unit_label} at the seal.')
        seal_dia_label = QLabel(f'Seal diameter ({self._unit_label})')
        seal_dia_label.setBuddy(self._seal_dia)
        radial_form.addRow(seal_dia_label, self._seal_dia)

        self._centre_z = QLineEdit()
        self._centre_z.setObjectName('oringCentreZ')
        self._centre_z.setAccessibleName(
            f'Groove centre Z ({self._unit_label})')
        self._centre_z.setToolTip(
            f'Axial position of the groove centreline in {self._unit_label}.')
        centre_label = QLabel(f'Groove centre Z ({self._unit_label})')
        centre_label.setBuddy(self._centre_z)
        radial_form.addRow(centre_label, self._centre_z)
        self._gland.currentIndexChanged.connect(self._on_fields_changed)
        self._seal_dia.textChanged.connect(self._on_fields_changed)
        self._centre_z.textChanged.connect(self._on_fields_changed)
        root.addWidget(self._radial_box)

        name_form = QFormLayout()
        name_form.setFieldGrowthPolicy(
            QFormLayout.FieldGrowthPolicy.ExpandingFieldsGrow)
        self._name = QLineEdit()
        self._name.setObjectName('oringName')
        self._name.setAccessibleName('Name')
        self._name.setPlaceholderText('Optional')
        self._name.setToolTip(
            'Optional feature name. Empty lets the kernel auto-name.')
        name_label = QLabel('&Name')
        name_label.setBuddy(self._name)
        name_form.addRow(name_label, self._name)
        self._name.textChanged.connect(self._on_fields_changed)
        root.addLayout(name_form)

        self._info = QLabel('')
        self._info.setObjectName('oringSpecInfo')
        self._info.setWordWrap(True)
        self._info.setSizePolicy(
            QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Minimum)
        self._info.setToolTip(
            'Parker AS568 cross-section, inside diameter, and gland '
            'width × depth for the selected size.')
        root.addWidget(self._info)

        self._note = QLabel('')
        self._note.setObjectName('oringNote')
        self._note.setWordWrap(True)
        self._note.setMinimumHeight(36)
        self._note.setMaximumHeight(16777215)
        self._note.setSizePolicy(
            QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Minimum)
        self._note.setAccessibleName('O-Ring Groove status')
        root.addWidget(self._note)

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok
            | QDialogButtonBox.StandardButton.Cancel)
        self._ok = buttons.button(QDialogButtonBox.StandardButton.Ok)
        self._cancel = buttons.button(QDialogButtonBox.StandardButton.Cancel)
        self._ok.setObjectName('oringOk')
        self._cancel.setObjectName('oringCancel')
        self._ok.setDefault(True)
        self._ok.setToolTip(
            'Write one part.oring_groove or oring_groove_radial call '
            'and rebuild.')
        self._cancel.setToolTip('Close without writing source or rebuilding.')
        self._ok.clicked.connect(self.accept)
        self._cancel.clicked.connect(self.reject)
        root.addWidget(buttons)
        self._buttons = buttons

        self.setTabOrder(self._seal_face, self._seal_radial)
        self.setTabOrder(self._seal_radial, self._size)
        self.setTabOrder(self._size, self._offset)
        self.setTabOrder(self._offset, self._direction)
        self.setTabOrder(self._direction, self._groove_dia)
        self.setTabOrder(self._groove_dia, self._gland)
        self.setTabOrder(self._gland, self._seal_dia)
        self.setTabOrder(self._seal_dia, self._centre_z)
        self.setTabOrder(self._centre_z, self._name)
        self.setTabOrder(self._name, self._ok)
        self.setTabOrder(self._ok, self._cancel)
        self.resize(500, 460)
        self._fit_wrapped_labels()

    def _seed(self) -> None:
        self._offset.setText(seed_face_offset_text(self._part, self._unit))
        index = self._size.findText(DEFAULT_SPEC)
        if index >= 0:
            self._size.setCurrentIndex(index)
        self._seed_radial_if_empty()

    def _seed_radial_if_empty(self) -> None:
        if self._seal_dia.text().strip() and self._centre_z.text().strip():
            return
        seal, centre = seed_radial_texts(self._part, self._unit)
        if not self._seal_dia.text().strip() and seal:
            self._seal_dia.setText(seal)
        if not self._centre_z.text().strip() and centre:
            self._centre_z.setText(centre)

    def _on_seal_changed(self, *_args) -> None:
        self._apply_mode()
        if self.selected_mode() == MODE_RADIAL:
            self._seed_radial_if_empty()
        self._refresh_info()
        self._refresh_validity()
        self._fit_wrapped_labels()

    def _apply_mode(self) -> None:
        face = self.selected_mode() == MODE_FACE
        self._face_box.setVisible(face)
        self._radial_box.setVisible(not face)

    def _refresh_info(self, *_args) -> None:
        self._info.setText(spec_info_line(self.spec_text(), self.selected_mode()))

    def _on_fields_changed(self, *_args) -> None:
        self._refresh_info()
        self._refresh_validity()

    def _refresh_validity(self) -> None:
        spec, error, _field = self._collect()
        ok = not error and spec is not None
        if getattr(self, '_ok', None) is not None:
            self._ok.setEnabled(ok)
        if error:
            self.set_status(error)
        elif self._note_live or self._error:
            self.set_status('')
            self._note_live = False

    def _fit_wrapped_labels(self) -> None:
        if not _QT or getattr(self, '_fitting', False):
            return
        self._fitting = True
        try:
            for label in (getattr(self, '_disclosure', None),
                          getattr(self, '_note', None),
                          getattr(self, '_info', None)):
                if label is None:
                    continue
                width = max(1, label.width())
                hfw = label.heightForWidth(width)
                if hfw > 0:
                    label.setMinimumHeight(hfw)
            hint = self.sizeHint()
            need = min(max(self.height(), hint.height()), 720)
            if need > self.height():
                self.resize(max(self.width(), 500), need)
        finally:
            self._fitting = False

    def _paint_refusal_ink(self) -> None:
        if getattr(self, '_note', None) is None:
            return
        ink = _refusal_ink(self)
        self._refusal_hex = ink.name()
        self._note.setStyleSheet(
            f'color: {self._refusal_hex}; font-weight: 600;')

    def set_status(self, text: str) -> None:
        self._error = text or ''
        if self._error:
            self._note_live = True
        self._note.setText(self._error)
        self._note.setToolTip(self._error)
        self._paint_refusal_ink()
        self._fit_wrapped_labels()

    def _live_source(self) -> str:
        if callable(self._source_get):
            return str(self._source_get() or '')
        if self._window is not None:
            return current_source(self._window)
        return self._base

    def _focus_field(self, field: str) -> None:
        widget = {
            'size': self._size,
            'offset': self._offset,
            'groove_diameter': self._groove_dia,
            'seal_diameter': self._seal_dia,
            'centre_z': self._centre_z,
            'name': self._name,
        }.get(field)
        if widget is not None:
            widget.setFocus(Qt.FocusReason.OtherFocusReason)

    def _collect(self) -> tuple:
        mode = self.selected_mode()
        if mode == MODE_FACE:
            return validate_oring_groove_input(
                mode=MODE_FACE,
                spec_text=self.spec_text(),
                offset_text=self.offset_text(),
                direction=self.selected_direction(),
                groove_dia_text=self.groove_dia_text(),
                name=self.name_text(),
                length_unit=self._unit,
                part=self._part,
            )
        return validate_oring_groove_input(
            mode=MODE_RADIAL,
            spec_text=self.spec_text(),
            gland_type=self.selected_gland(),
            seal_dia_text=self.seal_dia_text(),
            z_center_text=self.z_center_text(),
            name=self.name_text(),
            length_unit=self._unit,
            part=self._part,
        )

    def commit(self) -> bool:
        """Validate, preflight, and write. False leaves the buffer alone."""
        live = self._live_source()
        spec, error, field = self._collect()
        if error:
            self.set_status(error)
            self._focus_field(field)
            return False
        if spec is None:
            self.set_status(error or UNCHANGED)
            self._refresh_validity()
            return False
        pre = preflight_oring_groove(self._part, spec)
        if pre:
            self.set_status(pre)
            return False
        if self._window is not None and self._apply_edit is None:
            edit = apply_oring_groove_to_window(self._window, spec)
        else:
            edit = apply_oring_groove(live, spec, part=self._part)
            if not isinstance(edit, Refusal) and callable(self._apply_edit):
                ok = self._apply_edit(edit)
                if ok is False:
                    self.set_status(UNCHANGED)
                    return False
        if isinstance(edit, Refusal):
            self.set_status(str(edit))
            return False
        self._last_edit = edit
        self._committed = True
        self.set_status('')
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


def open_oring_groove_dialog(window, *, exec_dialog: bool = True):
    """Palette entry: open the form bound to ``window``."""
    reason = oring_groove_disabled_reason(window)
    if reason:
        bar = getattr(window, '_statusbar', None)
        show = getattr(bar, 'show_error', None)
        if callable(show):
            show(reason)
        return None
    parent = None
    if _QT:
        from PyQt6.QtWidgets import QWidget
        if isinstance(window, QWidget):
            parent = window
    dialog = ORingGrooveDialog(
        parent=parent,
        window=window,
        source=current_source(window),
        part=getattr(window, '_last_part', None),
    )
    if window is not None:
        window._oring_groove_dialog = dialog
    if exec_dialog and _QT:
        dialog.exec()
    return dialog


__all__ = (
    'ORingGrooveDialog',
    'open_oring_groove_dialog',
)
