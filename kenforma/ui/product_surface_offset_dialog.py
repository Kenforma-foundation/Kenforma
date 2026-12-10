"""
kenforma.ui.product_surface_offset_dialog
========================================
Ctrl+K Surface Offset… property form.

Qt. Apply is one existing source-undo write plus one rebuild.
"""

from __future__ import annotations

from typing import Callable, Optional

from kenforma.ui.picking import Refusal
from kenforma.ui.product_extrude_conditions import (
    current_source,
    document_length_unit,
)
from kenforma.ui.product_surface_offset import (
    FIELD_DISTANCE,
    FIELD_FACE,
    FIELD_NAME,
    TITLE_SURFACE_OFFSET,
    UNCHANGED,
    apply_surface_offset,
    apply_surface_offset_to_window,
    default_distance_text,
    echo_distance_text,
    list_named_faces,
    preflight_surface_offset,
    seed_face_identifier,
    surface_offset_disabled_reason,
    validate_surface_offset_input,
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


class SurfaceOffsetDialog(QDialog if _QT else object):
    """Named face, distance, optional name."""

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
        self._fitting = False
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
        self._committed = False
        self._last_edit = None
        self._note_live = False
        self._echoing = False
        self._geo_key = None
        self._geo_error = ''
        self._keeping_frame = False
        self._geo_timer = QTimer(self)
        self._geo_timer.setSingleShot(True)
        self._geo_timer.setInterval(GEO_DEBOUNCE_MS)
        self._geo_timer.timeout.connect(self._run_debounced_geometry)
        self.setObjectName('surfaceOffsetDialog')
        self.setModal(True)
        self.setWindowTitle(TITLE_SURFACE_OFFSET)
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

    def distance_text(self) -> str:
        return self._distance.text()

    def selected_face(self) -> str:
        data = self._face.currentData()
        if data:
            return str(data)
        return str(self._face.currentText() or '').strip()

    def name_text(self) -> str:
        return self._name.text()

    def set_distance(self, text: str) -> None:
        self._distance.setText(text)

    def set_face(self, face: str) -> None:
        index = self._face.findData(face)
        if index >= 0:
            self._face.setCurrentIndex(index)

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
                f'QDialog#surfaceOffsetDialog {{'
                f' background-color: {colors["bg"]}; color: {colors["text"]}; }}'
                f'QLabel {{ color: {colors["text"]}; }}'
                f'QLabel#surfaceOffsetNote {{ color: {colors["error"]}; '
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
        if not self.isVisible() or self._fitting:
            return
        self._fitting = True
        try:
            note = getattr(self, '_note', None)
            if note is not None:
                note.setMinimumHeight(_NOTE_EMPTY_HEIGHT)
            self.adjustSize()
            self._ensure_note_height()
            self._keep_frame_on_screen()
        finally:
            self._fitting = False

    def _keep_frame_on_screen(self) -> None:
        """Cap height to availableGeometry, then park the frame inside it."""
        if getattr(self, '_keeping_frame', False):
            return
        screen = self.screen()
        if screen is None:
            return
        self._keeping_frame = True
        try:
            available = screen.availableGeometry()
            chrome = 0
            if self.isVisible():
                chrome = max(0, self.frameGeometry().height() - self.height())
            cap = max(1, available.height() - chrome)
            if self.height() > cap:
                self.resize(self.width(), cap)
            frame = self.frameGeometry()
            dx = min(0, available.right() - frame.right())
            dy = min(0, available.bottom() - frame.bottom())
            dx = max(dx, available.left() - frame.left())
            dy = max(dy, available.top() - frame.top())
            if dx or dy:
                self.move(self.x() + dx, self.y() + dy)
        finally:
            self._keeping_frame = False

    def _build(self) -> None:
        self._apply_chrome()
        root = QVBoxLayout(self)
        root.setContentsMargins(10, 10, 10, 10)
        root.setSpacing(8)
        form = QFormLayout()
        form.setFieldGrowthPolicy(
            QFormLayout.FieldGrowthPolicy.ExpandingFieldsGrow)

        self._face = QComboBox()
        self._face.setObjectName('surfaceOffsetFace')
        self._face.setAccessibleName('Face')
        self._face.setToolTip(
            'The named planar face this feature will offset.')
        for ident in list_named_faces(self._part):
            self._face.addItem(ident, ident)
        face_label = QLabel('&Face')
        face_label.setBuddy(self._face)
        form.addRow(face_label, self._face)

        self._distance = QLineEdit()
        self._distance.setObjectName('surfaceOffsetDistance')
        self._distance.setAccessibleName(f'Distance ({self._unit})')
        self._distance.setPlaceholderText(f'Distance ({self._unit})')
        self._distance.setToolTip(
            f'Offset distance in {self._unit}. Non-zero; '
            f'positive follows the face normal.')
        dist_label = QLabel(f'&Distance ({self._unit})')
        dist_label.setBuddy(self._distance)
        form.addRow(dist_label, self._distance)

        self._name = QLineEdit()
        self._name.setObjectName('surfaceOffsetName')
        self._name.setAccessibleName('Name')
        self._name.setPlaceholderText('Optional')
        self._name.setToolTip(
            'Optional feature name. Empty lets the kernel auto-name.')
        name_label = QLabel('&Name')
        name_label.setBuddy(self._name)
        form.addRow(name_label, self._name)
        root.addLayout(form)

        self._note = QLabel('')
        self._note.setObjectName('surfaceOffsetNote')
        self._note.setWordWrap(True)
        self._note.setMinimumHeight(_NOTE_EMPTY_HEIGHT)
        self._note.setMaximumHeight(16777215)
        self._note.setSizePolicy(
            QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Minimum)
        self._note.setAccessibleName('Surface Offset status')
        root.addWidget(self._note)

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok
            | QDialogButtonBox.StandardButton.Cancel)
        self._ok = buttons.button(QDialogButtonBox.StandardButton.Ok)
        self._cancel = buttons.button(QDialogButtonBox.StandardButton.Cancel)
        self._ok.setObjectName('surfaceOffsetOk')
        self._cancel.setObjectName('surfaceOffsetCancel')
        self._ok.setDefault(True)
        self._ok.setToolTip(
            'Write one part.surface_offset call and rebuild.')
        self._cancel.setToolTip('Close without writing source or rebuilding.')
        self._ok.clicked.connect(self.accept)
        self._cancel.clicked.connect(self.reject)
        root.addWidget(buttons)

        self._face.currentIndexChanged.connect(self._on_geometry_changed)
        self._distance.textChanged.connect(self._on_distance_changed)
        self._name.textChanged.connect(self._on_name_changed)
        self.setTabOrder(self._face, self._distance)
        self.setTabOrder(self._distance, self._name)
        self.setTabOrder(self._name, self._ok)
        self.setTabOrder(self._ok, self._cancel)
        self.resize(_DIALOG_MIN_WIDTH, 280)

    def _seed(self) -> None:
        self._distance.setText(default_distance_text(self._unit))
        face = seed_face_identifier(self._part, self._window)
        if face:
            self.set_face(face)

    def _on_geometry_changed(self, *_args) -> None:
        if self._echoing:
            return
        self._geo_timer.stop()
        self._refresh_validity(geometry=True)

    def _on_distance_changed(self, *_args) -> None:
        if self._echoing:
            return
        self._echo_distance()
        self._refresh_validity(geometry=False, debounce=True)

    def _on_name_changed(self, *_args) -> None:
        if self._echoing:
            return
        self._refresh_validity(geometry=False)

    def _run_debounced_geometry(self) -> None:
        self._refresh_validity(geometry=True)

    def _echo_distance(self) -> None:
        raw = self._distance.text()
        stripped = echo_distance_text(raw)
        spec, error, _field = self._collect()
        if error or spec is None or raw == stripped:
            return
        self._echoing = True
        try:
            self._distance.setText(stripped)
        finally:
            self._echoing = False

    def _refresh_validity(self, *, geometry: bool = True,
                          debounce: bool = False) -> None:
        spec, error, _field = self._collect()
        if not error and spec is not None:
            if debounce:
                self._geo_timer.start()
                pre = self._cached_error(spec)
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
        return (spec.face, spec.distance)

    def _cached_error(self, spec) -> str:
        if self._geo_key is None or self._geo_key[0] != spec.face:
            return ''
        return self._geo_error

    def _geometry_error(self, spec, *, run: bool) -> str:
        key = self._spec_geo_key(spec)
        if not run and self._geo_key == key:
            return self._geo_error
        pre = preflight_surface_offset(
            self._part, spec, source=self._live_source())
        self._geo_key = key
        self._geo_error = pre
        return pre

    def _ensure_note_height(self) -> None:
        if not self.isVisible() or self._fitting_note:
            return
        if getattr(self, '_keeping_frame', False):
            return
        self._fitting_note = True
        try:
            note = self._note
            if not note.text():
                note.setMinimumHeight(_NOTE_EMPTY_HEIGHT)
            else:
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
        self._keep_frame_on_screen()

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
            FIELD_FACE: self._face,
            FIELD_DISTANCE: self._distance,
            FIELD_NAME: self._name,
        }.get(field)
        if widget is not None:
            widget.setFocus(Qt.FocusReason.OtherFocusReason)

    def _collect(self) -> tuple:
        return validate_surface_offset_input(
            face=self.selected_face(),
            distance_text=self.distance_text(),
            name=self.name_text(),
            length_unit=self._unit,
            part=self._part,
            source=self._live_source(),
        )

    def commit(self) -> bool:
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
            edit = apply_surface_offset_to_window(
                self._window, spec, geometry=False)
        else:
            edit = apply_surface_offset(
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


def open_surface_offset_dialog(window, *, exec_dialog: bool = True):
    reason = surface_offset_disabled_reason(window)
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
    dialog = SurfaceOffsetDialog(
        parent=parent,
        window=window,
        source=current_source(window),
        part=getattr(window, '_last_part', None),
    )
    if window is not None:
        window._surface_offset_dialog = dialog
    if exec_dialog and _QT:
        dialog.exec()
    return dialog


__all__ = (
    'GEO_DEBOUNCE_MS',
    'SurfaceOffsetDialog',
    'open_surface_offset_dialog',
)
