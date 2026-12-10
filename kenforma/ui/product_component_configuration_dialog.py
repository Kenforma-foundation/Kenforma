"""
kenforma.ui.product_component_configuration_dialog
==================================================
Keyboard-accessible Configure Component… form.

Qt. Apply is one existing source-undo write plus one rebuild.
Cancel / Esc leave source and the model unchanged. There is no
viewport preview.
"""

from __future__ import annotations

from typing import Callable, Optional

from kenforma.ui.picking import Refusal
from kenforma.ui.product_component_configuration import (
    KEEP,
    NEED_CONFIGURATION,
    NEED_INSTANCE,
    NOT_SUPPRESSED_LABEL,
    NOTHING_TO_WRITE,
    SUPPRESSED_LABEL,
    TITLE_COMPONENT_CONFIGURATION,
    UNSAVED_ASSEMBLY,
    active_configuration_name,
    apply_component_configuration,
    apply_component_configuration_to_window,
    component_configuration_disabled_reason,
    current_source,
    list_configuration_names,
    list_instance_names,
    list_part_configuration_names,
    not_written_message,
    preflight_component_configuration,
    validate_component_configuration_input,
    window_assembly,
    wrap_code_tokens,
)

try:
    from PyQt6.QtCore import Qt
    from PyQt6.QtGui import QColor, QFontMetrics, QKeyEvent, QPalette
    from PyQt6.QtWidgets import (
        QComboBox, QDialog, QDialogButtonBox, QFormLayout,
        QLabel, QVBoxLayout, QWidget,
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


class ComponentConfigurationDialog(QDialog if _QT else object):
    """Per-configuration part configuration and suppression for one instance."""

    def __init__(
        self,
        parent=None,
        *,
        source: str = '',
        assembly=None,
        window=None,
        apply_edit: Optional[Callable] = None,
        source_get: Optional[Callable[[], str]] = None,
    ):
        if not _QT:                                # pragma: no cover
            raise ImportError('PyQt6 required')
        super().__init__(parent)
        self._restyling = False
        self._fitting = False
        self._window = window
        self._assembly = assembly if assembly is not None else (
            window_assembly(window))
        self._base = source if source else (
            current_source(window) if window is not None else '')
        self._apply_edit = apply_edit
        self._source_get = source_get
        self._error = ''
        self._committed = False
        self._last_edit = None
        self._note_live = False
        self._refusal_hex = '#8B1A1A'
        self.setObjectName('componentConfigurationDialog')
        self.setModal(True)
        self.setWindowTitle(TITLE_COMPONENT_CONFIGURATION)
        self._build()
        self._seed()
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
        return str(self._configuration.currentText() or '')

    def selected_instance(self) -> str:
        return str(self._instance.currentText() or '')

    def selected_part_configuration(self) -> str:
        data = self._part_configuration.currentData()
        if data is None:
            return KEEP
        return str(data)

    def selected_suppressed(self) -> str:
        data = self._suppressed.currentData()
        if data is None:
            return KEEP
        return str(data)

    def set_configuration(self, name: str) -> None:
        index = self._configuration.findText(name)
        if index >= 0:
            self._configuration.setCurrentIndex(index)

    def set_instance(self, name: str) -> None:
        index = self._instance.findText(name)
        if index >= 0:
            self._instance.setCurrentIndex(index)

    def set_part_configuration(self, name: str) -> None:
        token = KEEP if name == KEEP else str(name)
        index = self._part_configuration.findData(token)
        if index >= 0:
            self._part_configuration.setCurrentIndex(index)
        else:
            index = self._part_configuration.findText(name)
            if index >= 0:
                self._part_configuration.setCurrentIndex(index)

    def set_suppressed_choice(self, label: str) -> None:
        index = self._suppressed.findData(label)
        if index >= 0:
            self._suppressed.setCurrentIndex(index)
        else:
            index = self._suppressed.findText(label)
            if index >= 0:
                self._suppressed.setCurrentIndex(index)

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
                f'QDialog#componentConfigurationDialog {{'
                f' background-color: {colors["bg"]}; color: {colors["text"]}; }}'
                f'QLabel {{ color: {colors["text"]}; }}'
                f'QLabel#componentConfigurationNote {{ color: {self._refusal_hex}; '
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

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        if not getattr(self, '_fitting', False):
            self._note_user_height(event)
        self._fit_wrapped_labels()

    def _note_user_height(self, event) -> None:
        """Remember a height the user dragged to (not one Qt forced)."""
        if event is None or not self.isVisible():
            return
        old = event.oldSize()
        new_h = int(event.size().height())
        if not old.isValid() or old.height() <= 0 or new_h == old.height():
            return
        floor = max(
            int(self.minimumHeight()), int(self.minimumSizeHint().height()))
        if new_h > floor:
            self._user_height = new_h
        elif new_h < old.height():
            # A drag back down to the floor hands the height back to auto-fit.
            self._user_height = None

    def _build(self) -> None:
        self._apply_chrome()
        root = QVBoxLayout(self)
        root.setContentsMargins(10, 10, 10, 10)
        root.setSpacing(8)

        form = QFormLayout()
        form.setFieldGrowthPolicy(
            QFormLayout.FieldGrowthPolicy.ExpandingFieldsGrow)
        self._form = form

        self._configuration = QComboBox()
        self._configuration.setObjectName('componentConfigurationName')
        self._configuration.setAccessibleName('Configuration')
        self._configuration.setToolTip(
            'Assembly configuration that receives this instance override.')
        config_label = QLabel('&Configuration')
        config_label.setBuddy(self._configuration)
        form.addRow(config_label, self._configuration)

        self._instance = QComboBox()
        self._instance.setObjectName('componentConfigurationInstance')
        self._instance.setAccessibleName('Instance')
        self._instance.setToolTip(
            'Inserted part instance to configure in that assembly '
            'configuration.')
        instance_label = QLabel('&Instance')
        instance_label.setBuddy(self._instance)
        form.addRow(instance_label, self._instance)

        self._part_configuration = QComboBox()
        self._part_configuration.setObjectName(
            'componentConfigurationPartConfig')
        self._part_configuration.setAccessibleName('Part configuration')
        self._part_configuration.setToolTip(
            'Part configuration this instance uses. (keep) does not write.')
        part_label = QLabel('&Part configuration')
        part_label.setBuddy(self._part_configuration)
        form.addRow(part_label, self._part_configuration)

        self._suppressed = QComboBox()
        self._suppressed.setObjectName('componentConfigurationSuppressed')
        self._suppressed.setAccessibleName('Suppressed in this configuration')
        self._suppressed.setToolTip(
            'Suppress or unsuppress this instance in the chosen '
            'configuration. (keep) does not write.')
        suppress_label = QLabel('&Suppressed in this configuration')
        suppress_label.setBuddy(self._suppressed)
        form.addRow(suppress_label, self._suppressed)
        root.addLayout(form)

        self._note = QLabel('')
        self._note.setObjectName('componentConfigurationNote')
        self._note.setWordWrap(True)
        self._note.setMinimumHeight(0)
        self._note.setMaximumHeight(16777215)
        self._note.setAccessibleName('Configure Component status')
        root.addWidget(self._note)
        # Extra height from a taller user drag goes here, not to the note.
        root.addStretch(1)

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok
            | QDialogButtonBox.StandardButton.Cancel)
        self._ok = buttons.button(QDialogButtonBox.StandardButton.Ok)
        self._cancel = buttons.button(QDialogButtonBox.StandardButton.Cancel)
        self._ok.setObjectName('componentConfigurationOk')
        self._cancel.setObjectName('componentConfigurationCancel')
        self._ok.setDefault(True)
        self._ok.setToolTip(
            'Write set_component_configuration and/or '
            'set_configuration_suppressed and rebuild.')
        self._cancel.setToolTip('Close without writing source or rebuilding.')
        self._ok.clicked.connect(self.accept)
        self._cancel.clicked.connect(self.reject)
        root.addWidget(buttons)

        self._configuration.currentIndexChanged.connect(self._on_fields_changed)
        self._instance.currentIndexChanged.connect(self._on_instance_changed)
        self._part_configuration.currentIndexChanged.connect(
            self._on_fields_changed)
        self._suppressed.currentIndexChanged.connect(self._on_fields_changed)

        self.setTabOrder(self._configuration, self._instance)
        self.setTabOrder(self._instance, self._part_configuration)
        self.setTabOrder(self._part_configuration, self._suppressed)
        self.setTabOrder(self._suppressed, self._ok)
        self.setTabOrder(self._ok, self._cancel)
        self.resize(480, 280)
        self._fill_suppressed()

    def _fill_suppressed(self) -> None:
        self._suppressed.blockSignals(True)
        self._suppressed.clear()
        self._suppressed.addItem(KEEP, KEEP)
        self._suppressed.addItem(SUPPRESSED_LABEL, SUPPRESSED_LABEL)
        self._suppressed.addItem(NOT_SUPPRESSED_LABEL, NOT_SUPPRESSED_LABEL)
        self._suppressed.setCurrentIndex(0)
        self._suppressed.blockSignals(False)

    def _seed(self) -> None:
        configs = list_configuration_names(self._assembly)
        self._configuration.blockSignals(True)
        self._configuration.clear()
        for name in configs:
            self._configuration.addItem(name, name)
        active = active_configuration_name(self._assembly)
        index = self._configuration.findText(active)
        if index >= 0:
            self._configuration.setCurrentIndex(index)
        elif self._configuration.count():
            self._configuration.setCurrentIndex(0)
        self._configuration.blockSignals(False)

        instances = list_instance_names(self._assembly)
        self._instance.blockSignals(True)
        self._instance.clear()
        for name in instances:
            self._instance.addItem(name, name)
        if self._instance.count():
            self._instance.setCurrentIndex(0)
        self._instance.blockSignals(False)
        self._refill_part_configurations()

    def _refill_part_configurations(self) -> None:
        previous = self.selected_part_configuration()
        names = list_part_configuration_names(
            self._assembly, self.selected_instance())
        self._part_configuration.blockSignals(True)
        self._part_configuration.clear()
        self._part_configuration.addItem(KEEP, KEEP)
        for name in names:
            self._part_configuration.addItem(name, name)
        index = self._part_configuration.findData(previous)
        if index >= 0:
            self._part_configuration.setCurrentIndex(index)
        else:
            self._part_configuration.setCurrentIndex(0)
        self._part_configuration.blockSignals(False)

    def _on_instance_changed(self, *_args) -> None:
        self._refill_part_configurations()
        self._refresh_validity()

    def _on_fields_changed(self, *_args) -> None:
        self._refresh_validity()

    def _refresh_validity(self) -> None:
        spec, error = self._collect()
        ok = not error and spec is not None
        if getattr(self, '_ok', None) is not None:
            self._ok.setEnabled(ok)
        if error:
            self.set_status(error)
        elif self._note_live or self._error:
            self.set_status('')
            self._note_live = False
        self._fit_wrapped_labels()

    def _note_needed_height(self, label) -> int:
        """Wrap height of ``label`` from its live font, plus contents margins.

        Uses the widget as the paint device when Qt allows it, so DPI and
        fallback faces on xvfb match what the label actually paints.
        """
        margins = label.contentsMargins()
        inner = max(1, int(label.width()) - margins.left() - margins.right())
        flags = int(
            Qt.TextFlag.TextWordWrap
            | Qt.AlignmentFlag.AlignLeft
            | Qt.AlignmentFlag.AlignTop)
        try:
            metrics = QFontMetrics(label.font(), label)
        except TypeError:
            metrics = QFontMetrics(label.font())
        bounds = metrics.boundingRect(
            0, 0, inner, 10000, flags, label.text())
        return max(int(bounds.height()), 0) + margins.top() + margins.bottom()

    def _fit_wrapped_labels(self) -> None:
        if not _QT or getattr(self, '_fitting', False):
            return
        self._fitting = True
        try:
            label = getattr(self, '_note', None)
            if label is not None:
                # heightForWidth never reports below minimumHeight; clear
                # the old floor first so a shorter refusal shrinks.
                label.setMinimumHeight(0)
                needed = self._note_needed_height(label)
                if needed > 0:
                    label.setMinimumHeight(needed)
            layout = self.layout()
            total = 0
            if layout is not None:
                layout.activate()
                total = int(layout.totalMinimumSize().height())
                if (label is not None and label.text()
                        and layout.hasHeightForWidth()):
                    total = max(
                        total,
                        int(layout.heightForWidth(max(self.width(), 1))))
            hint = self.sizeHint()
            min_hint = self.minimumSizeHint()
            height = min(
                max(hint.height(), min_hint.height(), total, 1), 640)
            user = getattr(self, '_user_height', None)
            if user is not None:
                height = max(height, int(user))
            if height != self.height():
                self.resize(self.width(), height)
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

    def _collect(self) -> tuple:
        configs = list_configuration_names(self._assembly)
        instances = list_instance_names(self._assembly)
        if not configs:
            return None, NEED_CONFIGURATION
        if not instances:
            if getattr(self._window, '_file_path', None) is None:
                return None, UNSAVED_ASSEMBLY
            return None, NEED_INSTANCE
        return validate_component_configuration_input(
            configuration=self.selected_configuration(),
            instance=self.selected_instance(),
            part_configuration=self.selected_part_configuration(),
            suppressed=self.selected_suppressed(),
        )

    def commit(self) -> bool:
        """Validate, preflight, and write. False leaves the buffer alone."""
        live = self._live_source()
        spec, error = self._collect()
        if error:
            self.set_status(error)
            return False
        if spec is None:
            self.set_status(error or NOTHING_TO_WRITE)
            self._refresh_validity()
            return False
        pre = preflight_component_configuration(self._assembly, spec)
        if isinstance(pre, Refusal):
            self.set_status(str(pre))
            return False
        if self._window is not None and self._apply_edit is None:
            edit = apply_component_configuration_to_window(self._window, spec)
        else:
            edit = apply_component_configuration(
                live, spec, assembly=self._assembly)
            if not isinstance(edit, Refusal) and callable(self._apply_edit):
                ok = self._apply_edit(edit)
                if ok is False:
                    self.set_status(not_written_message(
                        'the editor rejected the write'))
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


def open_component_configuration_dialog(window, *, exec_dialog: bool = True):
    """Palette entry: open the form bound to ``window``."""
    reason = component_configuration_disabled_reason(window)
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
    dialog = ComponentConfigurationDialog(
        parent=parent,
        window=window,
        source=current_source(window),
        assembly=window_assembly(window),
    )
    if window is not None:
        window._component_configuration_dialog = dialog
    if exec_dialog and _QT:
        dialog.exec()
    return dialog


__all__ = (
    'ComponentConfigurationDialog',
    'open_component_configuration_dialog',
)
