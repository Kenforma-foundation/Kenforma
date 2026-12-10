"""
kenforma.ui.product_surface_revolve_dialog
=========================================
Ctrl+K Surface Revolve… property form.

Qt. Apply is one existing source-undo write plus one rebuild.
"""

from __future__ import annotations

from typing import Callable, Optional

from kenforma.ui.picking import Refusal
from kenforma.ui.product_extrude_conditions import (
    current_source,
    document_angle_unit,
    list_sketches,
)
from kenforma.ui.product_surface_revolve import (
    AXIS_OPTIONS,
    DEFAULT_AXIS,
    FIELD_ANGLE,
    FIELD_AXIS,
    FIELD_NAME,
    FIELD_SKETCH,
    TITLE_SURFACE_REVOLVE,
    UNCHANGED,
    apply_surface_revolve,
    apply_surface_revolve_to_window,
    default_angle_text,
    echo_angle_text,
    preflight_surface_revolve,
    surface_revolve_disabled_reason,
    validate_surface_revolve_input,
)

try:
    from PyQt6.QtCore import Qt, QTimer
    from PyQt6.QtGui import QColor, QKeyEvent, QPalette
    from PyQt6.QtWidgets import (
        QComboBox, QDialog, QDialogButtonBox, QFormLayout,
        QLabel, QLineEdit, QSizePolicy, QVBoxLayout,
    )
    _QT = True
except ImportError:                                # pragma: no cover
    Qt = QTimer = QColor = QKeyEvent = QPalette = None  # type: ignore
    QComboBox = QDialog = QDialogButtonBox = QFormLayout = None  # type: ignore
    QLabel = QLineEdit = QSizePolicy = QVBoxLayout = None  # type: ignore
    _QT = False


GEO_DEBOUNCE_MS = 50
_DIALOG_MIN_WIDTH = 420
_NOTE_EMPTY_HEIGHT = 36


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


class SurfaceRevolveDialog(QDialog if _QT else object):
    """Sketch, axis, angle, optional name."""

    def __init__(
        self,
        parent=None,
        *,
        source: str = '',
        part=None,
        window=None,
        apply_edit: Optional[Callable] = None,
        source_get: Optional[Callable[[], str]] = None,
        angle_unit: str = '',
    ):
        if not _QT:                                # pragma: no cover
            raise ImportError('PyQt6 required')
        super().__init__(parent)
        self._restyling = False
        self._fitting = False
        self._fitting_note = False
        self._window = window
        self._part = part if part is not None else getattr(
            window, '_last_part', None)
        self._base = source if source else (
            current_source(window) if window is not None else '')
        self._apply_edit = apply_edit
        self._source_get = source_get
        self._angle_unit = angle_unit or document_angle_unit(
            self._base, self._part)
        self._error = ''
        self._committed = False
        self._last_edit = None
        self._note_live = False
        self._echoing = False
        self._geo_key = None
        self._geo_error = ''
        self._geo_timer = QTimer(self)
        self._geo_timer.setSingleShot(True)
        self._geo_timer.setInterval(GEO_DEBOUNCE_MS)
        self._geo_timer.timeout.connect(self._run_debounced_geometry)
        self.setObjectName('surfaceRevolveDialog')
        self.setModal(True)
        self.setWindowTitle(TITLE_SURFACE_REVOLVE)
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

    def angle_text(self) -> str:
        return self._angle.text()

    def selected_axis(self) -> str:
        data = self._axis.currentData()
        text = str(data or self._axis.currentText() or DEFAULT_AXIS).strip()
        return text.upper() or DEFAULT_AXIS

    def name_text(self) -> str:
        return self._name.text()

    def set_angle(self, text: str) -> None:
        self._angle.setText(text)

    def set_axis(self, axis: str) -> None:
        index = self._axis.findData((axis or DEFAULT_AXIS).strip().upper())
        if index >= 0:
            self._axis.setCurrentIndex(index)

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
            self.setStyleSheet(
                f'QDialog#surfaceRevolveDialog {{'
                f' background-color: {colors["bg"]}; color: {colors["text"]}; }}'
                f'QLabel {{ color: {colors["text"]}; }}'
                f'QLabel#surfaceRevolveNote {{ color: {colors["error"]}; '
                f'font-weight: 600; }}'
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
        elif event.type() == QEvent.Type.FontChange:
            from PyQt6.QtCore import QTimer as _Timer
            _Timer.singleShot(0, self._fit_to_font)

    def showEvent(self, event) -> None:  # noqa: N802
        super().showEvent(event)
        self._fit_to_font()
        self._refresh_validity()

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        if self.isVisible():
            self._ensure_note_height()

    def _fit_to_font(self) -> None:
        """Match a fresh open at the current chrome font; stay on screen."""
        if not self.isVisible() or self._fitting:
            return
        self._fitting = True
        try:
            note = getattr(self, '_note', None)
            if note is not None:
                note.setMinimumHeight(_NOTE_EMPTY_HEIGHT)
            self.adjustSize()
            self._ensure_note_height()
            screen = self.screen()
            if screen is None:
                return
            available = screen.availableGeometry()
            frame = self.frameGeometry()
            dx = min(0, available.right() - frame.right())
            dy = min(0, available.bottom() - frame.bottom())
            dx = max(dx, available.left() - frame.left())
            dy = max(dy, available.top() - frame.top())
            if dx or dy:
                self.move(self.x() + dx, self.y() + dy)
        finally:
            self._fitting = False

    def _build(self) -> None:
        self._apply_chrome()
        root = QVBoxLayout(self)
        root.setContentsMargins(10, 10, 10, 10)
        root.setSpacing(8)

        form = QFormLayout()
        form.setFieldGrowthPolicy(
            QFormLayout.FieldGrowthPolicy.ExpandingFieldsGrow)
        self._form = form

        self._sketch = QComboBox()
        self._sketch.setObjectName('surfaceRevolveSketch')
        self._sketch.setAccessibleName('Sketch')
        self._sketch.setToolTip(
            'The @part.sketch function this feature will revolve as a surface.')
        for option in list_sketches(self._base, self._part):
            label = option.name or option.token
            self._sketch.addItem(
                label, (option.token, option.lineno, option.name or option.token))
        sketch_label = QLabel('&Sketch')
        sketch_label.setBuddy(self._sketch)
        form.addRow(sketch_label, self._sketch)

        self._axis = QComboBox()
        self._axis.setObjectName('surfaceRevolveAxis')
        self._axis.setAccessibleName('Axis')
        for key in AXIS_OPTIONS:
            self._axis.addItem(key, key)
        self._axis.setCurrentIndex(AXIS_OPTIONS.index(DEFAULT_AXIS))
        self._axis.setToolTip(
            "World axis through the origin: 'X', 'Y', or 'Z'.")
        axis_label = QLabel('&Axis')
        axis_label.setBuddy(self._axis)
        form.addRow(axis_label, self._axis)

        self._angle = QLineEdit()
        self._angle.setObjectName('surfaceRevolveAngle')
        self._angle.setAccessibleName(f'Angle ({self._angle_unit})')
        self._angle.setPlaceholderText(f'Angle ({self._angle_unit})')
        self._angle.setToolTip(
            f'Surface revolve angle in {self._angle_unit}. '
            f'Greater than 0 and at most a full turn.')
        self._angle_label = QLabel(f'&Angle ({self._angle_unit})')
        self._angle_label.setBuddy(self._angle)
        form.addRow(self._angle_label, self._angle)

        self._name = QLineEdit()
        self._name.setObjectName('surfaceRevolveName')
        self._name.setAccessibleName('Name')
        self._name.setPlaceholderText('Optional')
        self._name.setToolTip(
            'Optional feature name. Empty lets the kernel auto-name.')
        name_label = QLabel('&Name')
        name_label.setBuddy(self._name)
        form.addRow(name_label, self._name)
        root.addLayout(form)

        self._note = QLabel('')
        self._note.setObjectName('surfaceRevolveNote')
        self._note.setWordWrap(True)
        self._note.setMinimumHeight(_NOTE_EMPTY_HEIGHT)
        self._note.setMaximumHeight(16777215)
        self._note.setSizePolicy(
            QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Minimum)
        self._note.setAccessibleName('Surface Revolve status')
        root.addWidget(self._note)

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok
            | QDialogButtonBox.StandardButton.Cancel)
        self._ok = buttons.button(QDialogButtonBox.StandardButton.Ok)
        self._cancel = buttons.button(QDialogButtonBox.StandardButton.Cancel)
        self._ok.setObjectName('surfaceRevolveOk')
        self._cancel.setObjectName('surfaceRevolveCancel')
        self._ok.setDefault(True)
        self._ok.setToolTip(
            'Write one part.surface_revolve call and rebuild.')
        self._cancel.setToolTip('Close without writing source or rebuilding.')
        self._ok.clicked.connect(self.accept)
        self._cancel.clicked.connect(self.reject)
        root.addWidget(buttons)
        self._buttons = buttons

        self._sketch.currentIndexChanged.connect(self._on_geometry_changed)
        self._axis.currentIndexChanged.connect(self._on_geometry_changed)
        self._angle.textChanged.connect(self._on_angle_changed)
        self._name.textChanged.connect(self._on_name_changed)
        self.setTabOrder(self._sketch, self._axis)
        self.setTabOrder(self._axis, self._angle)
        self.setTabOrder(self._angle, self._name)
        self.setTabOrder(self._name, self._ok)
        self.setTabOrder(self._ok, self._cancel)
        self.resize(_DIALOG_MIN_WIDTH, 300)

    def _seed(self) -> None:
        self._angle.setText(default_angle_text(self._angle_unit))
        self.set_axis(DEFAULT_AXIS)

    def _on_geometry_changed(self, *_args) -> None:
        if self._echoing:
            return
        self._geo_timer.stop()
        self._refresh_validity(geometry=True)

    def _on_angle_changed(self, *_args) -> None:
        if self._echoing:
            return
        self._echo_angle()
        self._refresh_validity(geometry=False, debounce=True)

    def _on_name_changed(self, *_args) -> None:
        if self._echoing:
            return
        self._refresh_validity(geometry=False)

    def _run_debounced_geometry(self) -> None:
        self._refresh_validity(geometry=True)

    def _echo_angle(self) -> None:
        """Strip-only echo of a valid angle. Never the folded parse form."""
        raw = self._angle.text()
        stripped = echo_angle_text(raw)
        spec, error, _field = self._collect()
        if error or spec is None:
            return
        if raw == stripped:
            return
        self._echoing = True
        try:
            self._angle.setText(stripped)
        finally:
            self._echoing = False

    def _refresh_validity(self, *, geometry: bool = True,
                          debounce: bool = False) -> None:
        spec, error, _field = self._collect()
        if not error and spec is not None:
            if debounce:
                self._geo_timer.start()
                pre = self._cached_profile_error(spec)
            else:
                pre = self._geometry_error(spec, run=geometry)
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

    def _spec_geo_key(self, spec) -> tuple:
        return (
            spec.sketch_token, spec.sketch_lineno,
            spec.axis, spec.angle,
        )

    def _profile_key(self, spec) -> tuple:
        return (spec.sketch_token, spec.sketch_lineno, spec.axis)

    def _cached_profile_error(self, spec) -> str:
        if self._geo_key is None:
            return ''
        token, lineno, axis, _angle = self._geo_key
        if (token, lineno, axis) != self._profile_key(spec):
            return ''
        return self._geo_error

    def _geometry_error(self, spec, *, run: bool) -> str:
        key = self._spec_geo_key(spec)
        if not run and self._geo_key == key:
            return self._geo_error
        pre = preflight_surface_revolve(
            self._part, spec, source=self._live_source())
        self._geo_key = key
        self._geo_error = pre
        return pre

    def _ensure_note_height(self) -> None:
        if not self.isVisible() or self._fitting_note:
            return
        self._fitting_note = True
        try:
            note = self._note
            if not note.text():
                note.setMinimumHeight(_NOTE_EMPTY_HEIGHT)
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
            hint = self.minimumSizeHint()
            target_h = max(self.height(), hint.height())
            if note.height() < max(note.minimumHeight(), needed):
                target_h = max(
                    target_h,
                    self.height() + (
                        max(note.minimumHeight(), needed) - note.height()))
            if self.height() < target_h:
                self.resize(max(self.width(), hint.width()), target_h)
        finally:
            self._fitting_note = False

    def set_status(self, text: str) -> None:
        self._error = text or ''
        if self._error:
            self._note_live = True
        self._note.setText(self._error)
        self._note.setToolTip(self._error)
        if self.isVisible():
            self._ensure_note_height()

    def _live_source(self) -> str:
        if callable(self._source_get):
            return str(self._source_get() or '')
        if self._window is not None:
            return current_source(self._window)
        return self._base

    def _focus_field(self, field: str) -> None:
        widget = {
            FIELD_SKETCH: self._sketch,
            FIELD_AXIS: self._axis,
            FIELD_ANGLE: self._angle,
            FIELD_NAME: self._name,
        }.get(field)
        if widget is not None:
            widget.setFocus(Qt.FocusReason.OtherFocusReason)

    def _collect(self) -> tuple:
        token, lineno, shown = '', 0, ''
        data = self._sketch.currentData()
        if isinstance(data, tuple) and len(data) >= 2:
            token = str(data[0] or '')
            lineno = int(data[1] or 0)
            shown = str(data[2] if len(data) > 2 else token)
        return validate_surface_revolve_input(
            sketch_token=token,
            sketch_lineno=lineno,
            angle_text=self.angle_text(),
            axis=self.selected_axis(),
            name=self.name_text(),
            angle_unit=self._angle_unit,
            sketch_name=shown,
            part=self._part,
            source=self._live_source(),
        )

    def commit(self) -> bool:
        """Validate and write. False leaves the buffer alone."""
        live = self._live_source()
        spec, error, field = self._collect()
        if error:
            self.set_status(error)
            self._focus_field(field)
            if getattr(self, '_ok', None) is not None:
                self._ok.setEnabled(False)
            return False
        if spec is None:
            self.set_status(error or UNCHANGED)
            self._refresh_validity(geometry=False)
            return False
        self._geo_timer.stop()
        pre = self._geometry_error(spec, run=False)
        if pre:
            self.set_status(pre)
            if getattr(self, '_ok', None) is not None:
                self._ok.setEnabled(False)
            return False
        if self._window is not None and self._apply_edit is None:
            edit = apply_surface_revolve_to_window(
                self._window, spec, geometry=False)
        else:
            edit = apply_surface_revolve(
                live, spec, part=self._part, geometry=False)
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
        self._geo_timer.stop()
        self._committed = False
        self._last_edit = None
        super().reject()

    def keyPressEvent(self, event: QKeyEvent):  # noqa: N802
        if event.key() == Qt.Key.Key_Escape:
            self.reject()
            event.accept()
            return
        super().keyPressEvent(event)


def open_surface_revolve_dialog(window, *, exec_dialog: bool = True):
    """Palette entry: open the form bound to ``window``."""
    reason = surface_revolve_disabled_reason(window)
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
    dialog = SurfaceRevolveDialog(
        parent=parent,
        window=window,
        source=current_source(window),
        part=getattr(window, '_last_part', None),
    )
    if window is not None:
        window._surface_revolve_dialog = dialog
    if exec_dialog and _QT:
        dialog.exec()
    return dialog


__all__ = (
    'GEO_DEBOUNCE_MS',
    'SurfaceRevolveDialog',
    'open_surface_revolve_dialog',
)
