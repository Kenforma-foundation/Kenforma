"""
kenforma.ui.product_pipe_flange_dialog
======================================
Keyboard-accessible Pipe Flange… form.

Qt. Apply is one existing source-undo write plus one rebuild.
Cancel / Esc leave source and the model unchanged. There is no
viewport preview of the flange.
"""

from __future__ import annotations

from typing import Callable, Optional

from kenforma.ui.picking import Refusal
from kenforma.ui.product_pipe_flange import (
    DEFAULT_FACE_TYPE,
    DEFAULT_NPS,
    DEFAULT_PRESSURE_CLASS,
    DISCLOSURE,
    FACE_CHOICES,
    NPS_LABELS,
    PRESSURE_CLASSES,
    TITLE_PIPE_FLANGE,
    UNCHANGED,
    apply_pipe_flange,
    apply_pipe_flange_to_window,
    current_source,
    document_length_unit,
    flange_lookup_error,
    flange_spec_info_line,
    length_unit_label,
    parse_clearance_text,
    pipe_flange_disabled_reason,
    pipe_flange_name_error,
    pipe_flange_unit_refusal,
    validate_pipe_flange_input,
)

try:
    from PyQt6.QtCore import Qt
    from PyQt6.QtGui import QColor, QKeyEvent, QPalette
    from PyQt6.QtWidgets import (
        QComboBox, QDialog, QDialogButtonBox, QFormLayout,
        QLabel, QLineEdit, QVBoxLayout, QWidget,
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


class PipeFlangeDialog(QDialog if _QT else object):
    """Size, class, face, clearance, and name for one B16.5 slip-on flange."""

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
        self._spec_refused = False
        self._refusal_hex = '#8B1A1A'
        self.setObjectName('pipeFlangeDialog')
        self.setModal(True)
        self.setWindowTitle(TITLE_PIPE_FLANGE)
        self._build()
        self._refresh_form()

    @property
    def last_error(self) -> str:
        return self._error

    @property
    def committed(self) -> bool:
        return self._committed

    @property
    def last_edit(self):
        return self._last_edit

    def selected_nps(self) -> str:
        return str(self._nps.currentText() or DEFAULT_NPS)

    def selected_class(self) -> int:
        data = self._class.currentData()
        if data is None:
            return DEFAULT_PRESSURE_CLASS
        return int(data)

    def selected_face(self) -> str:
        return str(self._face.currentData() or DEFAULT_FACE_TYPE)

    def clearance_text(self) -> str:
        return self._clearance.text()

    def name_text(self) -> str:
        return self._name.text()

    def spec_info_text(self) -> str:
        return self._info.text()

    def set_nps(self, label: str) -> None:
        index = self._nps.findText(label)
        if index >= 0:
            self._nps.setCurrentIndex(index)

    def set_pressure_class(self, value: int) -> None:
        index = self._class.findData(int(value))
        if index >= 0:
            self._class.setCurrentIndex(index)

    def set_face(self, face: str) -> None:
        index = self._face.findData(str(face).strip().upper())
        if index >= 0:
            self._face.setCurrentIndex(index)

    def set_clearance(self, text: str) -> None:
        self._clearance.setText(text)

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
            info_color = (
                self._refusal_hex if self._spec_refused else colors['subtext']
            )
            self.setStyleSheet(
                f'QDialog#pipeFlangeDialog {{'
                f' background-color: {colors["bg"]}; color: {colors["text"]}; }}'
                f'QLabel {{ color: {colors["text"]}; }}'
                f'QLabel#flangeNote {{ color: {self._refusal_hex}; '
                f'font-weight: 600; }}'
                f'QLabel#flangeDisclosure {{ color: {colors["subtext"]}; }}'
                f'QLabel#flangeSpecInfo {{ color: {info_color}; font-weight: '
                f'{"600" if self._spec_refused else "400"}; }}'
            )
            if getattr(self, '_info', None) is not None:
                self._paint_info_ink()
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
        if getattr(self, '_info', None) is not None:
            self._paint_info_ink()
        self._fit_contents()

    def _build(self) -> None:
        self._apply_chrome()
        root = QVBoxLayout(self)
        root.setContentsMargins(10, 10, 10, 10)
        root.setSpacing(8)

        self._disclosure = QLabel(DISCLOSURE)
        self._disclosure.setObjectName('flangeDisclosure')
        self._disclosure.setWordWrap(True)
        self._disclosure.setToolTip(
            'ASME B16.5 slip-on flange. The disc sits at Z = 0 with the hub '
            'extending toward −Z. Weld-neck and Class 400+ are not in this form.')
        root.addWidget(self._disclosure)

        form = QFormLayout()
        form.setFieldGrowthPolicy(
            QFormLayout.FieldGrowthPolicy.ExpandingFieldsGrow)
        self._form = form

        self._nps = QComboBox()
        self._nps.setObjectName('flangeNps')
        self._nps.setAccessibleName('Size NPS')
        self._nps.setToolTip(
            'Nominal pipe size. ASME B16.5 slip-on table, NPS 1/2 through 24.')
        for label in NPS_LABELS:
            self._nps.addItem(label)
        self._nps.setCurrentText(DEFAULT_NPS)
        nps_label = QLabel('&Size NPS')
        nps_label.setBuddy(self._nps)
        form.addRow(nps_label, self._nps)
        self._nps.currentIndexChanged.connect(self._refresh_form)

        self._class = QComboBox()
        self._class.setObjectName('flangeClass')
        self._class.setAccessibleName('Class')
        self._class.setToolTip('Pressure class. v1 is Class 150 or 300.')
        for value in PRESSURE_CLASSES:
            self._class.addItem(str(value), value)
        self._class.setCurrentIndex(0)
        class_label = QLabel('&Class')
        class_label.setBuddy(self._class)
        form.addRow(class_label, self._class)
        self._class.currentIndexChanged.connect(self._refresh_form)

        self._face = QComboBox()
        self._face.setObjectName('flangeFace')
        self._face.setAccessibleName('Face')
        self._face.setToolTip(
            'Raised face (RF), flat face (FF), or ring-type joint (RTJ).')
        for label, token in FACE_CHOICES:
            self._face.addItem(label, token)
        self._face.setCurrentIndex(0)
        face_label = QLabel('&Face')
        face_label.setBuddy(self._face)
        form.addRow(face_label, self._face)
        self._face.currentIndexChanged.connect(self._refresh_form)

        self._clearance = QLineEdit()
        self._clearance.setObjectName('flangeClearance')
        self._clearance.setAccessibleName(
            f'Extra bolt-hole clearance ({self._unit_label})')
        self._clearance.setPlaceholderText('1/16 in standard')
        self._clearance.setToolTip(
            f'Extra bolt-hole clearance in {self._unit_label}. Leave empty '
            'for the 1/16 in standard. 0 is allowed.')
        clearance_label = QLabel(
            f'Extra bolt-hole &clearance ({self._unit_label})')
        clearance_label.setBuddy(self._clearance)
        form.addRow(clearance_label, self._clearance)
        self._clearance.textChanged.connect(self._refresh_form)

        self._name = QLineEdit()
        self._name.setObjectName('flangeName')
        self._name.setAccessibleName('Name')
        self._name.setPlaceholderText('optional')
        self._name.setToolTip(
            'Feature name. Leave empty to let the kernel auto-name the flange.')
        name_label = QLabel('&Name')
        name_label.setBuddy(self._name)
        form.addRow(name_label, self._name)
        self._name.textChanged.connect(self._refresh_form)
        root.addLayout(form)

        self._info = QLabel('')
        self._info.setObjectName('flangeSpecInfo')
        self._info.setWordWrap(True)
        self._info.setToolTip(
            'ASME B16.5 chart: outside diameter, bolt circle, hole count, '
            'cut bolt-hole diameter, and bore, in the document unit.')
        root.addWidget(self._info)

        self._note = QLabel('')
        self._note.setObjectName('flangeNote')
        self._note.setWordWrap(True)
        self._note.setMinimumHeight(36)
        self._note.setAccessibleName('Pipe Flange status')
        root.addWidget(self._note)

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok
            | QDialogButtonBox.StandardButton.Cancel)
        self._ok = buttons.button(QDialogButtonBox.StandardButton.Ok)
        self._cancel = buttons.button(QDialogButtonBox.StandardButton.Cancel)
        self._ok.setObjectName('flangeOk')
        self._cancel.setObjectName('flangeCancel')
        self._ok.setDefault(True)
        self._ok.setToolTip('Write one part.flange call and rebuild.')
        self._cancel.setToolTip('Close without writing source or rebuilding.')
        self._ok.clicked.connect(self.accept)
        self._cancel.clicked.connect(self.reject)
        root.addWidget(buttons)
        self._buttons = buttons

        self.setTabOrder(self._nps, self._class)
        self.setTabOrder(self._class, self._face)
        self.setTabOrder(self._face, self._clearance)
        self.setTabOrder(self._clearance, self._name)
        self.setTabOrder(self._name, self._ok)
        self.setTabOrder(self._ok, self._cancel)
        self.setMinimumWidth(480)

    def _paint_info_ink(self) -> None:
        colors = _theme_colors()
        if self._spec_refused:
            ink = _refusal_ink(self)
            self._refusal_hex = ink.name()
            color = QColor(self._refusal_hex)
        else:
            color = QColor(colors['subtext'])
        pal = self._info.palette()
        pal.setColor(QPalette.ColorRole.WindowText, color)
        self._info.setPalette(pal)

    def _paint_refusal_ink(self) -> None:
        if getattr(self, '_note', None) is None:
            return
        ink = _refusal_ink(self)
        self._refusal_hex = ink.name()
        self._note.setStyleSheet(
            f'color: {self._refusal_hex}; font-weight: 600;')

    def _fit_contents(self) -> None:
        """Grow (and shrink) to the wrapped sizeHint so 14pt does not clip."""
        if getattr(self, '_disclosure', None) is None:
            return
        inner = max(self.width() - 20, 460, 1)
        for label in (self._disclosure, self._info, self._note):
            if label is None:
                continue
            label.setWordWrap(True)
            label.setMinimumHeight(0)
            width = max(label.width(), inner)
            needed = label.heightForWidth(width)
            if needed > 0:
                label.setMinimumHeight(needed)
        hint = self.sizeHint()
        self.resize(max(hint.width(), 480), hint.height())

    def _refresh_form(self, *_args) -> None:
        lookup = flange_lookup_error(
            self.selected_nps(),
            self.selected_class(),
            self.selected_face(),
        )
        clearance, clearance_error = parse_clearance_text(
            self.clearance_text(), self._unit,
        )
        name_error = pipe_flange_name_error(self.name_text(), self._part)
        unit_error = ''
        if not clearance_error and clearance is not None:
            unit_error = pipe_flange_unit_refusal(
                self._live_source(), length_unit_label(self._unit),
            )
        if lookup:
            self._spec_refused = True
            self._info.setText(lookup)
        else:
            self._spec_refused = False
            self._info.setText(flange_spec_info_line(
                self.selected_nps(),
                self.selected_class(),
                self.selected_face(),
                length_unit=self._unit,
                bolt_clearance=clearance,
            ))
        live_error = clearance_error or name_error or unit_error or ''
        self.set_status(live_error)
        self._ok.setEnabled(not lookup and not live_error)
        self._paint_info_ink()
        self._apply_chrome()
        self._fit_contents()

    def _refresh_spec_info(self, *_args) -> None:
        self._refresh_form()

    def set_status(self, text: str) -> None:
        self._error = text or ''
        self._note.setText(self._error)
        self._note.setToolTip(self._error)
        self._paint_refusal_ink()

    def _live_source(self) -> str:
        if callable(self._source_get):
            return str(self._source_get() or '')
        if self._window is not None:
            return current_source(self._window)
        return self._base

    def _focus_field(self, field: str) -> None:
        widget = {
            'nps': self._nps,
            'class': self._class,
            'face': self._face,
            'clearance': self._clearance,
            'name': self._name,
        }.get(field)
        if widget is not None:
            widget.setFocus(Qt.FocusReason.OtherFocusReason)

    def commit(self) -> bool:
        """Validate and write one source edit. False leaves the buffer alone."""
        live = self._live_source()
        spec, error, field = validate_pipe_flange_input(
            nps=self.selected_nps(),
            pressure_class=self.selected_class(),
            face_type=self.selected_face(),
            clearance_text=self.clearance_text(),
            name=self.name_text(),
            length_unit=self._unit,
            part=self._part,
            source=live,
        )
        if error:
            self.set_status(error)
            self._ok.setEnabled(False)
            self._focus_field(field)
            self._fit_contents()
            return False
        if spec is None:
            self.set_status(error or UNCHANGED)
            self._ok.setEnabled(False)
            return False
        if self._window is not None and self._apply_edit is None:
            edit = apply_pipe_flange_to_window(self._window, spec)
        else:
            edit = apply_pipe_flange(live, spec, part=self._part)
            if not isinstance(edit, Refusal) and callable(self._apply_edit):
                ok = self._apply_edit(edit)
                if ok is False:
                    self.set_status(UNCHANGED)
                    return False
        if isinstance(edit, Refusal):
            self.set_status(str(edit))
            self._ok.setEnabled(False)
            self._fit_contents()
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


def open_pipe_flange_dialog(window, *, exec_dialog: bool = True):
    """Palette entry: open the form bound to ``window``."""
    reason = pipe_flange_disabled_reason(window)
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
    dialog = PipeFlangeDialog(
        parent=parent,
        window=window,
        source=current_source(window),
        part=getattr(window, '_last_part', None),
    )
    if window is not None:
        window._pipe_flange_dialog = dialog
    if exec_dialog and _QT:
        dialog.exec()
    return dialog


__all__ = (
    'PipeFlangeDialog',
    'open_pipe_flange_dialog',
)
