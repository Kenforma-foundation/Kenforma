"""
kenforma.ui.product_snap_hook_dialog
====================================
Keyboard-accessible Snap Hook… form.

Qt. Apply is one existing source-undo write plus one rebuild.
Cancel / Esc leave source and the model unchanged. Live validation
disables OK while the form is invalid. There is no viewport preview
of the hook.
"""

from __future__ import annotations

from typing import Callable, Optional

from kenforma.ui.picking import Refusal
from kenforma.ui.product_snap_hook import (
    TITLE_SNAP_HOOK,
    UNCHANGED,
    apply_snap_hook,
    apply_snap_hook_to_window,
    current_source,
    document_length_unit,
    echoed_numeric_text,
    length_unit_label,
    list_named_faces,
    preflight_snap_hook,
    seed_size_texts,
    snap_hook_disabled_reason,
    validate_snap_hook_input,
)

try:
    from PyQt6.QtCore import Qt
    from PyQt6.QtGui import QColor, QKeyEvent, QPalette
    from PyQt6.QtWidgets import (
        QComboBox, QDialog, QDialogButtonBox, QFormLayout,
        QLabel, QLineEdit, QSizePolicy, QVBoxLayout, QWidget,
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


class SnapHookDialog(QDialog if _QT else object):
    """Cantilever snap hook on one named planar face."""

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
        self.setObjectName('snapHookDialog')
        self.setModal(True)
        self.setWindowTitle(TITLE_SNAP_HOOK)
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

    def selected_face(self) -> str:
        return str(self._face.currentText() or '').strip()

    def at_u_text(self) -> str:
        return self._at_u.text()

    def at_v_text(self) -> str:
        return self._at_v.text()

    def width_text(self) -> str:
        return self._width.text()

    def height_text(self) -> str:
        return self._height.text()

    def depth_text(self) -> str:
        return self._depth.text()

    def lip_text(self) -> str:
        return self._lip.text()

    def hook_height_text(self) -> str:
        return self._hook_height.text()

    def name_text(self) -> str:
        return self._name.text()

    def set_face(self, ident: str) -> None:
        index = self._face.findText(ident)
        if index >= 0:
            self._face.setCurrentIndex(index)

    def set_at_u(self, text: str) -> None:
        self._at_u.setText(text)

    def set_at_v(self, text: str) -> None:
        self._at_v.setText(text)

    def set_width(self, text: str) -> None:
        self._width.setText(text)

    def set_height(self, text: str) -> None:
        self._height.setText(text)

    def set_depth(self, text: str) -> None:
        self._depth.setText(text)

    def set_lip(self, text: str) -> None:
        self._lip.setText(text)

    def set_hook_height(self, text: str) -> None:
        self._hook_height.setText(text)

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
            pal.setColor(QPalette.ColorRole.Base, QColor(colors['surface']))
            pal.setColor(QPalette.ColorRole.WindowText, QColor(colors['text']))
            pal.setColor(QPalette.ColorRole.Text, QColor(colors['text']))
            self.setPalette(pal)
            self.setAutoFillBackground(True)
            ink = _refusal_ink(self)
            self._refusal_hex = ink.name()
            self.setStyleSheet(
                f'QDialog#snapHookDialog {{'
                f' background-color: {colors["bg"]}; color: {colors["text"]}; }}'
                f'QLabel {{ color: {colors["text"]}; }}'
                f'QLabel#snapHookNote {{ color: {self._refusal_hex}; '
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

        form = QFormLayout()
        form.setFieldGrowthPolicy(
            QFormLayout.FieldGrowthPolicy.ExpandingFieldsGrow)
        form.setRowWrapPolicy(QFormLayout.RowWrapPolicy.WrapLongRows)
        self._form = form
        unit = self._unit_label

        self._face = QComboBox()
        self._face.setObjectName('snapHookFace')
        self._face.setAccessibleName('Face')
        self._face.setToolTip(
            'Named planar face the hook is fused onto.')
        face_label = QLabel('&Face')
        face_label.setBuddy(self._face)
        form.addRow(face_label, self._face)
        self._face_label = face_label

        self._at_u = QLineEdit()
        self._at_u.setObjectName('snapHookAtU')
        self._at_u.setAccessibleName(f'At U ({unit})')
        self._at_u.setPlaceholderText('required')
        self._at_u.setToolTip(
            f'U on the face sketch, in {unit}.')
        at_u_label = QLabel(f'At &U ({unit})')
        at_u_label.setBuddy(self._at_u)
        form.addRow(at_u_label, self._at_u)
        self._at_u_label = at_u_label

        self._at_v = QLineEdit()
        self._at_v.setObjectName('snapHookAtV')
        self._at_v.setAccessibleName(f'At V ({unit})')
        self._at_v.setPlaceholderText('required')
        self._at_v.setToolTip(
            f'V on the face sketch, in {unit}.')
        at_v_label = QLabel(f'At &V ({unit})')
        at_v_label.setBuddy(self._at_v)
        form.addRow(at_v_label, self._at_v)
        self._at_v_label = at_v_label

        self._width = QLineEdit()
        self._width.setObjectName('snapHookWidth')
        self._width.setAccessibleName(f'Width ({unit})')
        self._width.setToolTip(f'Hook body width in {unit}.')
        width_label = QLabel(f'&Width ({unit})')
        width_label.setBuddy(self._width)
        form.addRow(width_label, self._width)
        self._width_label = width_label

        self._height = QLineEdit()
        self._height.setObjectName('snapHookHeight')
        self._height.setAccessibleName(f'Height ({unit})')
        self._height.setToolTip(f'Hook body height in {unit}.')
        height_label = QLabel(f'&Height ({unit})')
        height_label.setBuddy(self._height)
        form.addRow(height_label, self._height)
        self._height_label = height_label

        self._depth = QLineEdit()
        self._depth.setObjectName('snapHookDepth')
        self._depth.setAccessibleName(f'Depth ({unit})')
        self._depth.setToolTip(f'Hook body depth in {unit}.')
        depth_label = QLabel(f'&Depth ({unit})')
        depth_label.setBuddy(self._depth)
        form.addRow(depth_label, self._depth)
        self._depth_label = depth_label

        self._lip = QLineEdit()
        self._lip.setObjectName('snapHookLip')
        self._lip.setAccessibleName(f'Lip ({unit})')
        self._lip.setToolTip(f'Overhanging lip length in {unit}.')
        lip_label = QLabel(f'&Lip ({unit})')
        lip_label.setBuddy(self._lip)
        form.addRow(lip_label, self._lip)
        self._lip_label = lip_label

        self._hook_height = QLineEdit()
        self._hook_height.setObjectName('snapHookHookHeight')
        self._hook_height.setAccessibleName(f'Hook height ({unit})')
        self._hook_height.setPlaceholderText('same as lip')
        self._hook_height.setToolTip(
            f'Optional hook height in {unit}. Empty uses the lip.')
        hook_label = QLabel(f'Hoo&k height ({unit})')
        hook_label.setBuddy(self._hook_height)
        form.addRow(hook_label, self._hook_height)
        self._hook_label = hook_label

        self._name = QLineEdit()
        self._name.setObjectName('snapHookName')
        self._name.setAccessibleName('Name')
        self._name.setPlaceholderText('Optional')
        self._name.setToolTip(
            'Optional feature name. Empty lets the kernel auto-name.')
        name_label = QLabel('&Name')
        name_label.setBuddy(self._name)
        form.addRow(name_label, self._name)
        self._name_label = name_label
        root.addLayout(form)

        self._note = QLabel('')
        self._note.setObjectName('snapHookNote')
        self._note.setWordWrap(True)
        self._note.setMinimumHeight(36)
        self._note.setMaximumHeight(16777215)
        self._note.setSizePolicy(
            QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Minimum)
        self._note.setAccessibleName('Snap Hook status')
        root.addWidget(self._note)

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok
            | QDialogButtonBox.StandardButton.Cancel)
        self._ok = buttons.button(QDialogButtonBox.StandardButton.Ok)
        self._cancel = buttons.button(QDialogButtonBox.StandardButton.Cancel)
        self._ok.setObjectName('snapHookOk')
        self._cancel.setObjectName('snapHookCancel')
        self._ok.setDefault(True)
        self._ok.setToolTip('Write one part.snap_hook call and rebuild.')
        self._cancel.setToolTip('Close without writing source or rebuilding.')
        self._ok.clicked.connect(self.accept)
        self._cancel.clicked.connect(self.reject)
        root.addWidget(buttons)
        self._buttons = buttons

        self._face.currentIndexChanged.connect(self._on_fields_changed)
        self._at_u.textChanged.connect(self._on_fields_changed)
        self._at_v.textChanged.connect(self._on_fields_changed)
        self._width.textChanged.connect(self._on_fields_changed)
        self._height.textChanged.connect(self._on_fields_changed)
        self._depth.textChanged.connect(self._on_fields_changed)
        self._lip.textChanged.connect(self._on_fields_changed)
        self._hook_height.textChanged.connect(self._on_fields_changed)
        self._name.textChanged.connect(self._on_fields_changed)

        self.setTabOrder(self._face, self._at_u)
        self.setTabOrder(self._at_u, self._at_v)
        self.setTabOrder(self._at_v, self._width)
        self.setTabOrder(self._width, self._height)
        self.setTabOrder(self._height, self._depth)
        self.setTabOrder(self._depth, self._lip)
        self.setTabOrder(self._lip, self._hook_height)
        self.setTabOrder(self._hook_height, self._name)
        self.setTabOrder(self._name, self._ok)
        self.setTabOrder(self._ok, self._cancel)
        self.resize(420, 520)
        self._fit_wrapped_labels()

    def _seed(self) -> None:
        faces = list_named_faces(self._part)
        self._face.clear()
        for ident in faces:
            self._face.addItem(ident)
        preferred = self._face.findText('Pad.top')
        if preferred >= 0:
            self._face.setCurrentIndex(preferred)
        elif faces:
            self._face.setCurrentIndex(0)
        width, height, depth, lip = seed_size_texts(self._unit)
        self._width.setText(width)
        self._height.setText(height)
        self._depth.setText(depth)
        self._lip.setText(lip)

    def _on_fields_changed(self, *_args) -> None:
        self._echo_stripped_fields()
        self._refresh_validity()

    def _echo_stripped_fields(self) -> None:
        """Show the user's trimmed text, never the folded parse form."""
        for widget in (
            self._at_u, self._at_v, self._width, self._height,
            self._depth, self._lip, self._hook_height,
        ):
            raw = widget.text()
            echoed = echoed_numeric_text(raw)
            if echoed != raw:
                widget.blockSignals(True)
                widget.setText(echoed)
                widget.blockSignals(False)

    def _refresh_validity(self) -> None:
        spec, error, _field = self._collect()
        if not error and spec is not None:
            pre = preflight_snap_hook(self._part, spec)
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
            labels = [getattr(self, '_note', None)]
            labels.extend((
                getattr(self, '_face_label', None),
                getattr(self, '_at_u_label', None),
                getattr(self, '_at_v_label', None),
                getattr(self, '_width_label', None),
                getattr(self, '_height_label', None),
                getattr(self, '_depth_label', None),
                getattr(self, '_lip_label', None),
                getattr(self, '_hook_label', None),
                getattr(self, '_name_label', None),
            ))
            for label in labels:
                if label is None:
                    continue
                if not label.wordWrap():
                    continue
                width = max(1, label.width())
                hfw = label.heightForWidth(width)
                if hfw > 0:
                    label.setMinimumHeight(hfw)
            hint = self.sizeHint()
            need = min(max(self.height(), hint.height()), 720)
            if need > self.height():
                self.resize(max(self.width(), 420), need)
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
            'face': self._face,
            'at': self._at_u,
            'width': self._width,
            'height': self._height,
            'depth': self._depth,
            'lip': self._lip,
            'hook_height': self._hook_height,
            'name': self._name,
        }.get(field)
        if widget is not None:
            widget.setFocus(Qt.FocusReason.OtherFocusReason)

    def _collect(self) -> tuple:
        return validate_snap_hook_input(
            face=self.selected_face(),
            at_u_text=self.at_u_text(),
            at_v_text=self.at_v_text(),
            width_text=self.width_text(),
            height_text=self.height_text(),
            depth_text=self.depth_text(),
            lip_text=self.lip_text(),
            hook_height_text=self.hook_height_text(),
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
        pre = preflight_snap_hook(self._part, spec)
        if pre:
            self.set_status(pre)
            return False
        if self._window is not None and self._apply_edit is None:
            edit = apply_snap_hook_to_window(self._window, spec)
        else:
            edit = apply_snap_hook(live, spec, part=self._part)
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


def open_snap_hook_dialog(window, *, exec_dialog: bool = True):
    """Palette entry: open the form bound to ``window``."""
    reason = snap_hook_disabled_reason(window)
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
    dialog = SnapHookDialog(
        parent=parent,
        window=window,
        source=current_source(window),
        part=getattr(window, '_last_part', None),
    )
    if window is not None:
        window._snap_hook_dialog = dialog
    if exec_dialog and _QT:
        dialog.exec()
    return dialog


__all__ = (
    'SnapHookDialog',
    'open_snap_hook_dialog',
)
