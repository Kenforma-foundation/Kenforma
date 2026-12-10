"""
kenforma.ui.product_stl_export_dialog
=====================================
Keyboard-accessible Export STL… settings dialog.

Qt. Destination, binary/ASCII, and automatic or custom deflection.
Preview is model scope, destination format, and tessellation settings
— not a fabricated triangle count. Export uses the window wait-cursor
seam; Cancel / Esc writes nothing. Success is claimed only after
``export_stl`` returns and the written file exists and is non-empty.
"""

from __future__ import annotations

from kenforma.ui.product_stl_export import (
    ANGULAR_FIELD_LABEL,
    CANCEL_LABEL,
    CHOOSER_FILTERS,
    CHOOSER_SUFFIX,
    CHOOSER_TITLE,
    DEFAULT_ANGULAR_DEG,
    DEFLECTION_TOOLTIP,
    EXPORT_LABEL,
    FORMAT_ASCII,
    FORMAT_BINARY,
    KIND_OK,
    LINEAR_FIELD_LABEL,
    RESOLUTION_AUTOMATIC,
    RESOLUTION_CUSTOM,
    TITLE_EXPORT_STL,
    UNITS_NOTE,
    attempt_stl_export,
    format_summary,
    parse_export_settings,
    stl_disabled_reason,
)

try:
    from PyQt6.QtCore import QSize, Qt
    from PyQt6.QtGui import QColor, QKeyEvent, QPalette
    from PyQt6.QtWidgets import (
        QButtonGroup, QComboBox, QDialog, QDialogButtonBox, QHBoxLayout,
        QLabel, QLayout, QLineEdit, QPushButton, QRadioButton, QSizePolicy,
        QVBoxLayout, QMessageBox,
    )
    _QT = True
except ImportError:                                # pragma: no cover
    _QT = False

_DEFAULT_WIDTH = 420


if _QT:
    class _WrapLabel(QLabel):
        """Word-wrapped label whose size hint does not lock dialog width."""

        def __init__(self, text='', parent=None):
            super().__init__(text, parent)
            self.setWordWrap(True)
            policy = QSizePolicy(
                QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Minimum)
            policy.setHeightForWidth(True)
            self.setSizePolicy(policy)

        def hasHeightForWidth(self):  # noqa: N802
            return True

        def minimumSizeHint(self):  # noqa: N802
            if not self.text() or not self.isVisible():
                return QSize(0, 0)
            width = max(self.width(), 1)
            return QSize(0, max(self.heightForWidth(width), 0))
else:                                                  # pragma: no cover
    class _WrapLabel:                                  # type: ignore[no-redef]
        pass


def _shrinkable_combo(combo) -> None:
    combo.setSizeAdjustPolicy(
        QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
    combo.setMinimumContentsLength(8)
    combo.setSizePolicy(
        QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)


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


class StlExportDialog(QDialog if _QT else object):
    """Format and tessellation settings for one STL export."""

    def __init__(self, parent=None, *, window=None, target=None):
        if not _QT:                                # pragma: no cover
            raise ImportError('PyQt6 required')
        super().__init__(parent)
        self._restyling = False
        self._window = window
        self._target_override = target
        self._error = ''
        self._committed = False
        self._last_outcome = None
        self._fitting = False
        self._opened = False
        self._default_width = _DEFAULT_WIDTH
        self.setObjectName('stlExportDialog')
        self.setModal(True)
        self.setWindowTitle(TITLE_EXPORT_STL)
        self._build()
        self._refresh_summary()

    @property
    def last_error(self) -> str:
        return self._error

    @property
    def committed(self) -> bool:
        return self._committed

    @property
    def last_outcome(self):
        return self._last_outcome

    def live_target(self):
        if self._target_override is not None:
            return self._target_override
        getter = getattr(self._window, '_export_step_target', None)
        if callable(getter):
            return getter()
        return None

    def is_binary(self) -> bool:
        return self._binary.isChecked()

    def is_custom(self) -> bool:
        return self._resolution.currentText() == RESOLUTION_CUSTOM

    def linear_text(self) -> str:
        return self._linear.text()

    def angular_text(self) -> str:
        return self._angular.text()

    def summary_text(self) -> str:
        return self._summary.text()

    def set_binary(self, binary: bool) -> None:
        if binary:
            self._binary.setChecked(True)
        else:
            self._ascii.setChecked(True)

    def set_custom(self, custom: bool) -> None:
        self._resolution.setCurrentText(
            RESOLUTION_CUSTOM if custom else RESOLUTION_AUTOMATIC)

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
                f'QDialog#stlExportDialog {{'
                f' background-color: {colors["bg"]}; color: {colors["text"]}; }}'
                f'QLabel {{ color: {colors["text"]}; }}'
                f'QLabel#stlError {{ color: {colors["error"]}; }}'
                f'QLabel#stlSummary, QLabel#stlUnitsNote {{'
                f' color: {colors["subtext"]}; }}'
                f'QLineEdit, QComboBox {{'
                f' background-color: {colors["surface"]}; color: {colors["text"]};'
                f' border: 1px solid {colors["line"]}; }}'
                f'QRadioButton {{ color: {colors["text"]}; }}'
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

    def showEvent(self, event) -> None:  # noqa: N802
        super().showEvent(event)
        if not self._opened:
            self._opened = True
            self._refit(opening=True)
        else:
            self._refit()

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        if not self._fitting and self.isVisible():
            self._refit()

    def _build(self) -> None:
        self._apply_chrome()
        root = QVBoxLayout(self)
        root.setContentsMargins(10, 10, 10, 10)
        root.setSpacing(8)

        format_label = QLabel('Format')
        format_label.setObjectName('stlFormatLabel')
        root.addWidget(format_label)

        format_row = QHBoxLayout()
        self._binary = QRadioButton(FORMAT_BINARY)
        self._binary.setObjectName('stlFormatBinary')
        self._binary.setChecked(True)
        self._ascii = QRadioButton(FORMAT_ASCII)
        self._ascii.setObjectName('stlFormatAscii')
        group = QButtonGroup(self)
        group.setObjectName('stlFormatGroup')
        group.addButton(self._binary)
        group.addButton(self._ascii)
        format_row.addWidget(self._binary)
        format_row.addWidget(self._ascii)
        format_row.addStretch(1)
        root.addLayout(format_row)

        res_label = QLabel('Resolution')
        res_label.setObjectName('stlResolutionLabel')
        root.addWidget(res_label)
        self._resolution = QComboBox()
        self._resolution.setObjectName('stlResolution')
        _shrinkable_combo(self._resolution)
        self._resolution.addItem(RESOLUTION_AUTOMATIC)
        self._resolution.addItem(RESOLUTION_CUSTOM)
        self._resolution.setCurrentIndex(0)
        self._resolution.setToolTip(DEFLECTION_TOOLTIP)
        root.addWidget(self._resolution)

        linear_label = QLabel(LINEAR_FIELD_LABEL)
        linear_label.setObjectName('stlLinearLabel')
        root.addWidget(linear_label)
        self._linear = QLineEdit()
        self._linear.setObjectName('stlLinear')
        self._linear.setEnabled(False)
        self._linear.setToolTip(DEFLECTION_TOOLTIP)
        self._linear.setAccessibleName(LINEAR_FIELD_LABEL)
        root.addWidget(self._linear)

        angular_label = QLabel(ANGULAR_FIELD_LABEL)
        angular_label.setObjectName('stlAngularLabel')
        root.addWidget(angular_label)
        self._angular = QLineEdit()
        self._angular.setObjectName('stlAngular')
        self._angular.setText(str(DEFAULT_ANGULAR_DEG))
        self._angular.setToolTip(DEFLECTION_TOOLTIP)
        self._angular.setAccessibleName(ANGULAR_FIELD_LABEL)
        root.addWidget(self._angular)

        self._units = _WrapLabel(UNITS_NOTE)
        self._units.setObjectName('stlUnitsNote')
        self._units.setToolTip(UNITS_NOTE)
        root.addWidget(self._units)

        self._summary = _WrapLabel('')
        self._summary.setObjectName('stlSummary')
        root.addWidget(self._summary)

        self._note = _WrapLabel('')
        self._note.setObjectName('stlError')
        self._note.setAccessibleName('Export STL status')
        self._note.hide()
        root.addWidget(self._note)

        buttons = QDialogButtonBox()
        self._export_btn = QPushButton(EXPORT_LABEL)
        self._export_btn.setObjectName('stlExport')
        self._export_btn.setDefault(True)
        self._export_btn.setAutoDefault(True)
        self._export_btn.setAccessibleName(EXPORT_LABEL)
        self._cancel_btn = QPushButton(CANCEL_LABEL)
        self._cancel_btn.setObjectName('stlCancel')
        self._cancel_btn.setAutoDefault(False)
        self._cancel_btn.setToolTip('Close without writing an STL file.')
        self._cancel_btn.setAccessibleName(CANCEL_LABEL)
        buttons.addButton(
            self._export_btn, QDialogButtonBox.ButtonRole.AcceptRole)
        buttons.addButton(
            self._cancel_btn, QDialogButtonBox.ButtonRole.RejectRole)
        self._export_btn.clicked.connect(self.accept)
        self._cancel_btn.clicked.connect(self.reject)
        root.addWidget(buttons)
        self._buttons = buttons

        self._binary.toggled.connect(self._on_settings_changed)
        self._ascii.toggled.connect(self._on_settings_changed)
        self._resolution.currentIndexChanged.connect(self._on_resolution_changed)
        self._linear.textChanged.connect(self._on_settings_changed)
        self._angular.textChanged.connect(self._on_settings_changed)

        self.setTabOrder(self._binary, self._ascii)
        self.setTabOrder(self._ascii, self._resolution)
        self.setTabOrder(self._resolution, self._linear)
        self.setTabOrder(self._linear, self._angular)
        self.setTabOrder(self._angular, self._export_btn)
        self.setTabOrder(self._export_btn, self._cancel_btn)
        root.setSizeConstraint(QLayout.SizeConstraint.SetMinimumSize)
        self._apply_live_validation()

    def _on_resolution_changed(self, *_args) -> None:
        self._linear.setEnabled(self.is_custom())
        self._on_settings_changed()

    def _on_settings_changed(self, *_args) -> None:
        self._refresh_summary()
        self._apply_live_validation()

    def _refresh_summary(self) -> None:
        self._summary.setText(format_summary(
            self.live_target(),
            binary=self.is_binary(),
            custom=self.is_custom(),
            linear_text=self.linear_text(),
            angular_text=self.angular_text(),
        ))
        self._refit()

    def _apply_live_validation(self) -> None:
        _settings, error, _focus = self.parsed_settings()
        self.set_status(error or '')
        self._export_btn.setEnabled(not bool(error))

    def set_status(self, text: str) -> None:
        self._error = text or ''
        self._note.setText(self._error)
        self._note.setToolTip(self._error)
        self._refit()

    def _wrapped_labels(self):
        return tuple(
            widget for widget in (
                getattr(self, '_units', None),
                getattr(self, '_summary', None),
                getattr(self, '_note', None),
            ) if widget is not None
        )

    def _sync_note_space(self) -> None:
        note = getattr(self, '_note', None)
        if note is None:
            return
        empty = not (note.text() or '').strip()
        note.setMinimumHeight(0)
        if empty:
            note.hide()
        else:
            note.show()

    def _fit_wrapped_labels(self) -> None:
        layout = self.layout()
        if layout is not None:
            layout.activate()
        for label in self._wrapped_labels():
            if not label.isVisible() or not label.text():
                label.setMinimumHeight(0)
                continue
            width = max(label.width(), 1)
            needed = label.heightForWidth(width)
            if needed > 0:
                label.setMinimumHeight(needed)
        if layout is not None:
            layout.activate()

    def _refit(self, *, opening: bool = False) -> None:
        if getattr(self, '_fitting', False):
            return
        if getattr(self, '_units', None) is None:
            return
        self._fitting = True
        try:
            default_w = self._default_width
            self._sync_note_space()
            if opening:
                self.resize(default_w, max(self.sizeHint().height(), 1))
            self._fit_wrapped_labels()
            needed_h = max(
                self.sizeHint().height(),
                self.minimumSizeHint().height(),
            )
            self.setMinimumHeight(needed_h)
            width = default_w if opening else max(self.width(), 1)
            height = needed_h if opening else max(self.height(), needed_h)
            if self.width() != width or self.height() != height:
                self.resize(width, height)
                self._fit_wrapped_labels()
                needed_h = max(
                    self.sizeHint().height(),
                    self.minimumSizeHint().height(),
                )
                self.setMinimumHeight(needed_h)
                if self.height() < needed_h:
                    self.resize(self.width(), needed_h)
        finally:
            self._fitting = False

    def _focus_field(self, name: str | None) -> None:
        widget = None
        if name == 'linear':
            widget = self._linear
        elif name == 'angular':
            widget = self._angular
        if widget is None:
            return
        widget.setFocus(Qt.FocusReason.OtherFocusReason)
        if isinstance(widget, QLineEdit):
            widget.selectAll()

    def parsed_settings(self):
        return parse_export_settings(
            binary=self.is_binary(),
            custom=self.is_custom(),
            linear_text=self.linear_text(),
            angular_text=self.angular_text(),
        )

    def try_export(self) -> bool:
        """Validate, choose a path, export. False leaves the dialog open."""
        settings, error, focus = self.parsed_settings()
        if error:
            self.set_status(error)
            self._focus_field(focus)
            return False
        target = self.live_target()
        choose = getattr(self._window, '_choose_export_path', None)
        if not callable(choose):
            return False
        path = choose(CHOOSER_TITLE, CHOOSER_SUFFIX, CHOOSER_FILTERS, target)
        if path is None:
            return False
        wait = getattr(self._window, '_with_wait_cursor', None)

        def _run():
            return attempt_stl_export(target, path, settings)

        if callable(wait):
            outcome = wait(_run)
        else:
            outcome = _run()
        self._last_outcome = outcome
        if outcome.kind == KIND_OK:
            remember = getattr(self._window, '_remember_export_dir', None)
            if callable(remember):
                remember(path)
            QMessageBox.information(self, outcome.title, outcome.text)
            self._committed = True
            self.set_status('')
            return True
        if outcome.title:
            QMessageBox.critical(self, outcome.title, outcome.text)
        return False

    def accept(self) -> None:
        if not self.try_export():
            return
        super().accept()

    def reject(self) -> None:
        self._committed = False
        super().reject()

    def keyPressEvent(self, event: QKeyEvent):  # noqa: N802
        if event.key() == Qt.Key.Key_Escape:
            self.reject()
            event.accept()
            return
        super().keyPressEvent(event)


def open_stl_export_dialog(window, *, exec_dialog: bool = True):
    """Palette entry: open Export STL… bound to ``window``."""
    reason = stl_disabled_reason(window)
    if reason:
        return None
    parent = None
    if _QT:
        from PyQt6.QtWidgets import QWidget
        if isinstance(window, QWidget):
            parent = window
    dialog = StlExportDialog(parent=parent, window=window)
    if window is not None:
        window._stl_export_dialog = dialog
    if exec_dialog and _QT:
        dialog.exec()
    return dialog


__all__ = (
    'StlExportDialog',
    'open_stl_export_dialog',
)
