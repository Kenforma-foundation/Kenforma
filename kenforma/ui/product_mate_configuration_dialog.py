"""
kenforma.ui.product_mate_configuration_dialog
=============================================
Keyboard-accessible Configure Mate… form.

Qt. Apply is one existing source-undo write plus one rebuild.
Cancel / Esc leave source and the model unchanged. Value is enabled
only for Distance, Angle and Tangent mates. There is no viewport
preview of the override.
"""

from __future__ import annotations

from typing import Callable, Optional

from kenforma.ui.picking import Refusal
from kenforma.ui.product_mate_configuration import (
    SUPPRESSED_CHOICES,
    SUPPRESSED_KEEP,
    TITLE_MATE_CONFIGURATION,
    UNCHANGED,
    angle_unit_label,
    apply_mate_configuration,
    apply_mate_configuration_to_window,
    assembly_angle_unit,
    assembly_length_unit,
    current_assembly,
    current_source,
    default_mate_selection,
    echoed_numeric_text,
    find_named_mate,
    length_unit_label,
    list_configuration_names,
    list_named_mates,
    should_clear_stale_value,
    mate_configuration_disabled_reason,
    param_for_mate,
    preflight_mate_configuration,
    validate_mate_configuration_input,
    value_unit_label,
    wrap_code_tokens,
)

try:
    from PyQt6.QtCore import Qt
    from PyQt6.QtGui import QColor, QKeyEvent, QPalette
    from PyQt6.QtWidgets import (
        QComboBox, QDialog, QDialogButtonBox, QFormLayout, QHBoxLayout,
        QLabel, QLayout, QLineEdit, QSizePolicy, QVBoxLayout, QWidget,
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


class MateConfigurationDialog(QDialog if _QT else object):
    """Per-configuration mate suppress and offset/angle/radius override."""

    def __init__(
        self,
        parent=None,
        *,
        source: str = '',
        assembly=None,
        window=None,
        apply_edit: Optional[Callable] = None,
        source_get: Optional[Callable[[], str]] = None,
        unit: str = '',
        angle_unit: str = '',
    ):
        if not _QT:                                # pragma: no cover
            raise ImportError('PyQt6 required')
        super().__init__(parent)
        self._restyling = False
        self._window = window
        self._assembly = assembly if assembly is not None else current_assembly(
            window)
        self._base = source if source else (
            current_source(window) if window is not None else '')
        self._apply_edit = apply_edit
        self._source_get = source_get
        self._unit = unit or assembly_length_unit(self._assembly)
        self._angle = angle_unit or assembly_angle_unit(self._assembly)
        self._last_param_dim = None
        self._unit_label = length_unit_label(self._unit)
        self._angle_label = angle_unit_label(self._angle)
        self._error = ''
        self._committed = False
        self._last_edit = None
        self._note_live = False
        self._refusal_hex = '#8B1A1A'
        self.setObjectName('mateConfigurationDialog')
        self.setModal(True)
        self.setWindowTitle(TITLE_MATE_CONFIGURATION)
        self._build()
        self._seed()
        self._apply_mate_kind()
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

    def selected_configuration(self) -> str:
        return str(self._configuration.currentText() or '').strip()

    def selected_mate(self) -> str:
        return str(self._mate.currentText() or '').strip()

    def selected_suppressed(self) -> str:
        text = str(self._suppressed.currentText() or '').strip()
        return text if text else SUPPRESSED_KEEP

    def value_text(self) -> str:
        return self._value.text()

    def set_configuration(self, name: str) -> None:
        index = self._configuration.findText(name)
        if index >= 0:
            self._configuration.setCurrentIndex(index)

    def set_mate(self, name: str) -> None:
        index = self._mate.findText(name)
        if index >= 0:
            self._mate.setCurrentIndex(index)
        self._apply_mate_kind()

    def set_suppressed(self, choice: str) -> None:
        index = self._suppressed.findText(choice)
        if index >= 0:
            self._suppressed.setCurrentIndex(index)

    def set_value(self, text: str) -> None:
        self._value.setText(text)

    def value_enabled(self) -> bool:
        return self._value.isEnabled()

    def value_unit_text(self) -> str:
        return str(self._value_unit.text() or '').strip()

    def _apply_chrome(self) -> None:
        if getattr(self, '_restyling', False):
            return
        self._restyling = True
        try:
            colors = _theme_colors()
            pal = self.palette()
            pal.setColor(QPalette.ColorRole.Window, QColor(colors['bg']))
            pal.setColor(QPalette.ColorRole.Base, QColor(colors['surface']))
            pal.setColor(QPalette.ColorRole.WindowText, QColor(colors['text']))
            pal.setColor(QPalette.ColorRole.Text, QColor(colors['text']))
            self.setPalette(pal)
            self.setAutoFillBackground(True)
            ink = _refusal_ink(self)
            self._refusal_hex = ink.name()
            self.setStyleSheet(
                f'QDialog#mateConfigurationDialog {{'
                f' background-color: {colors["bg"]}; color: {colors["text"]}; }}'
                f'QLabel {{ color: {colors["text"]}; }}'
                f'QLabel#mateConfigurationNote {{ color: {self._refusal_hex}; '
                f'font-weight: 600; }}'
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
        root.setSizeConstraint(QLayout.SizeConstraint.SetMinimumSize)

        form = QFormLayout()
        form.setFieldGrowthPolicy(
            QFormLayout.FieldGrowthPolicy.ExpandingFieldsGrow)
        form.setRowWrapPolicy(QFormLayout.RowWrapPolicy.WrapLongRows)
        self._form = form

        self._configuration = QComboBox()
        self._configuration.setObjectName('mateConfigurationName')
        self._configuration.setAccessibleName('Configuration')
        self._configuration.setToolTip(
            'Assembly configuration that receives the suppress or override.')
        config_label = QLabel('&Configuration')
        config_label.setBuddy(self._configuration)
        form.addRow(config_label, self._configuration)
        self._configuration_label = config_label

        self._mate = QComboBox()
        self._mate.setObjectName('mateConfigurationMate')
        self._mate.setAccessibleName('Mate')
        self._mate.setToolTip('Named mate to suppress or override.')
        mate_label = QLabel('&Mate')
        mate_label.setBuddy(self._mate)
        form.addRow(mate_label, self._mate)
        self._mate_label = mate_label

        self._suppressed = QComboBox()
        self._suppressed.setObjectName('mateConfigurationSuppressed')
        self._suppressed.setAccessibleName('Suppressed')
        self._suppressed.setToolTip(
            'Keep the current suppression, suppress this mate, or unsuppress it.')
        for choice in SUPPRESSED_CHOICES:
            self._suppressed.addItem(choice)
        self._suppressed.setCurrentIndex(0)
        suppressed_label = QLabel('&Suppressed')
        suppressed_label.setBuddy(self._suppressed)
        form.addRow(suppressed_label, self._suppressed)
        self._suppressed_label = suppressed_label

        value_row = QHBoxLayout()
        value_row.setContentsMargins(0, 0, 0, 0)
        value_row.setSpacing(6)
        self._value = QLineEdit()
        self._value.setObjectName('mateConfigurationValue')
        self._value.setAccessibleName('Value')
        self._value.setPlaceholderText('do not write')
        self._value.setToolTip(
            'Blank keeps the current distance, angle or radius. '
            'A number writes one override in the document unit.')
        self._value_unit = QLabel('')
        self._value_unit.setObjectName('mateConfigurationValueUnit')
        self._value_unit.setAccessibleName('Value unit')
        value_row.addWidget(self._value, 1)
        value_row.addWidget(self._value_unit)
        value_label = QLabel('&Value')
        value_label.setBuddy(self._value)
        form.addRow(value_label, value_row)
        self._value_label = value_label
        root.addLayout(form)

        self._note = QLabel('')
        self._note.setObjectName('mateConfigurationNote')
        self._note.setWordWrap(True)
        self._note.setMinimumHeight(36)
        self._note.setMaximumHeight(16777215)
        note_policy = QSizePolicy(
            QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Minimum)
        note_policy.setHeightForWidth(True)
        self._note.setSizePolicy(note_policy)
        self._note.setAccessibleName('Configure Mate status')
        root.addWidget(self._note)

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok
            | QDialogButtonBox.StandardButton.Cancel)
        self._ok = buttons.button(QDialogButtonBox.StandardButton.Ok)
        self._cancel = buttons.button(QDialogButtonBox.StandardButton.Cancel)
        self._ok.setObjectName('mateConfigurationOk')
        self._cancel.setObjectName('mateConfigurationCancel')
        self._ok.setDefault(True)
        self._ok.setToolTip(
            'Write set_mate_suppressed and/or set_mate_override and rebuild.')
        self._cancel.setToolTip('Close without writing source or rebuilding.')
        self._ok.clicked.connect(self.accept)
        self._cancel.clicked.connect(self.reject)
        root.addWidget(buttons)
        self._buttons = buttons

        self._configuration.currentIndexChanged.connect(self._on_fields_changed)
        self._mate.currentIndexChanged.connect(self._on_mate_changed)
        self._suppressed.currentIndexChanged.connect(self._on_fields_changed)
        self._value.textChanged.connect(self._on_fields_changed)

        self.setTabOrder(self._configuration, self._mate)
        self.setTabOrder(self._mate, self._suppressed)
        self.setTabOrder(self._suppressed, self._value)
        self.setTabOrder(self._value, self._ok)
        self.setTabOrder(self._ok, self._cancel)
        self.resize(420, 360)
        self._fit_wrapped_labels()

    def _seed(self) -> None:
        configs = list_configuration_names(self._assembly)
        self._configuration.clear()
        for name in configs:
            self._configuration.addItem(name)
        active = str(getattr(self._assembly, 'active_configuration', '') or '')
        preferred = self._configuration.findText(active)
        if preferred >= 0:
            self._configuration.setCurrentIndex(preferred)
        elif configs:
            self._configuration.setCurrentIndex(0)
        mates = list_named_mates(self._assembly)
        self._mate.clear()
        for name in mates:
            self._mate.addItem(name)
        preferred = default_mate_selection(mates)
        if preferred:
            index = self._mate.findText(preferred)
            if index >= 0:
                self._mate.setCurrentIndex(index)
        elif mates:
            self._mate.setCurrentIndex(0)
        self._suppressed.setCurrentIndex(0)
        self._value.setText('')
        self._last_param_dim = self._current_param()

    def _current_param(self) -> Optional[tuple[str, str]]:
        live = find_named_mate(self._assembly, self.selected_mate())
        return param_for_mate(live) if live is not None else None

    def _apply_mate_kind(self) -> None:
        param_dim = self._current_param()
        has_param = param_dim is not None
        self._value.setEnabled(has_param)
        if not has_param:
            self._value_unit.setText('')
            self._value.setAccessibleName('Value')
            self._value.setToolTip(
                'This mate has no distance, angle or radius to override. '
                'Choose Suppressed instead, or pick a Distance, Angle or '
                'Tangent mate.')
            return
        param, _dim = param_dim
        unit = value_unit_label(param, self._unit, self._angle)
        self._value_unit.setText(unit)
        self._value.setAccessibleName(f'Value ({unit})')
        self._value.setToolTip(
            f'Override in {unit}. Blank does not write set_mate_override.')

    def _on_mate_changed(self, *_args) -> None:
        new_param = self._current_param()
        if should_clear_stale_value(self._last_param_dim, new_param):
            self._value.blockSignals(True)
            self._value.setText('')
            self._value.blockSignals(False)
        self._last_param_dim = new_param
        self._apply_mate_kind()
        self._on_fields_changed()

    def _on_fields_changed(self, *_args) -> None:
        self._echo_stripped_fields()
        self._refresh_validity()

    def _echo_stripped_fields(self) -> None:
        """Show the user's trimmed text, never the folded parse form."""
        raw = self._value.text()
        echoed = echoed_numeric_text(raw)
        if echoed != raw:
            self._value.blockSignals(True)
            self._value.setText(echoed)
            self._value.blockSignals(False)

    def _refresh_validity(self) -> None:
        spec, error, _field = self._collect()
        if not error and spec is not None:
            pre = preflight_mate_configuration(self._assembly, spec)
            if pre:
                error = pre
                spec = None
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
            note = getattr(self, '_note', None)
            if note is not None:
                note.setMinimumHeight(0)
                if note.text():
                    from PyQt6.QtGui import QFontMetrics
                    width = max(1, note.width())
                    hfw = note.heightForWidth(width)
                    flags = int(
                        Qt.TextFlag.TextWordWrap
                        | Qt.AlignmentFlag.AlignLeft
                        | Qt.AlignmentFlag.AlignTop)
                    bounds = QFontMetrics(note.font()).boundingRect(
                        0, 0, width, 10000, flags, note.text())
                    needed = max(hfw, bounds.height(), 0)
                    note.setMinimumHeight(needed if needed > 0 else 0)
                else:
                    note.setMinimumHeight(36)
            layout = self.layout()
            total = 0
            if layout is not None:
                layout.activate()
                total = int(layout.totalMinimumSize().height())
                if (note is not None and note.text()
                        and layout.hasHeightForWidth()):
                    total = max(
                        total,
                        int(layout.heightForWidth(max(self.width(), 1))))
            hint = self.sizeHint()
            min_hint = self.minimumSizeHint()
            height = min(
                max(hint.height(), min_hint.height(), total, 1), 720)
            self.resize(max(self.width(), 1), height)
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
        shown = wrap_code_tokens(self._error) if self._error else ''
        self._note.setText(shown)
        self._note.setToolTip(self._error)
        self._note.setAccessibleDescription(self._error)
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
            'configuration': self._configuration,
            'mate': self._mate,
            'value': self._value,
        }.get(field)
        if widget is not None:
            widget.setFocus(Qt.FocusReason.OtherFocusReason)

    def _collect(self) -> tuple:
        return validate_mate_configuration_input(
            configuration=self.selected_configuration(),
            mate=self.selected_mate(),
            suppressed_choice=self.selected_suppressed(),
            value_text=self.value_text(),
            length_unit=self._unit,
            angle_unit=self._angle,
            assembly=self._assembly,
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
        pre = preflight_mate_configuration(self._assembly, spec)
        if pre:
            self.set_status(pre)
            return False
        if self._window is not None and self._apply_edit is None:
            edit = apply_mate_configuration_to_window(self._window, spec)
        else:
            edit = apply_mate_configuration(
                live, spec, assembly=self._assembly)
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


def open_mate_configuration_dialog(window, *, exec_dialog: bool = True):
    """Palette entry: open the form bound to ``window``."""
    reason = mate_configuration_disabled_reason(window)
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
    dialog = MateConfigurationDialog(
        parent=parent,
        window=window,
        source=current_source(window),
        assembly=current_assembly(window),
    )
    if window is not None:
        window._mate_configuration_dialog = dialog
    if exec_dialog and _QT:
        dialog.exec()
    return dialog


__all__ = (
    'MateConfigurationDialog',
    'open_mate_configuration_dialog',
)
