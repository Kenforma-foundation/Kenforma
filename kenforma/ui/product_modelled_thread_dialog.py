"""
kenforma.ui.product_modelled_thread_dialog
=========================================
Keyboard-accessible Modelled Thread… form.

Qt. Cylinder, start end, method, spec, length, offset, optional name.
The preview is a local ISO 68-1 tooth and axial placement schematic,
not a helical viewport overlay. Apply is one existing source-undo
write plus one no-save rebuild. Cancel / Esc leave source unchanged.
"""

from __future__ import annotations

from typing import Callable, Optional

from kenforma.ui.picking import Refusal
from kenforma.ui.product_extrude_conditions import (
    current_source,
    document_length_unit,
)
from kenforma.ui.product_modelled_thread import (
    COSMETIC_VS_GEOMETRY_TIP,
    DEFAULT_METHOD,
    DISCLOSURE,
    SEED_SPECS,
    TITLE_MODELLED_THREAD,
    ThreadDraft,
    apply_thread,
    apply_thread_to_window,
    circular_end_selectors,
    cylinder_diameter_mm,
    cylinder_is_internal,
    default_thread_length,
    fit_line,
    length_unit_label,
    list_cylinder_faces,
    modelled_thread_disabled_reason,
    nearest_seed_spec,
    preflight_thread,
    resolve_spec,
    source_number,
    validate_thread_draft,
)

try:
    from PyQt6.QtCore import QRectF, Qt
    from PyQt6.QtGui import QColor, QKeyEvent, QPainter, QPalette, QPen
    from PyQt6.QtWidgets import (
        QComboBox, QDialog, QDialogButtonBox, QFormLayout, QLabel,
        QLineEdit, QSizePolicy, QVBoxLayout, QWidget,
    )
    _QT = True
except ImportError:                                # pragma: no cover
    _QT = False


_DIALOG_MIN_WIDTH = 480
_METHOD_LABELS = (('cut', 'Cut'), ('extrude', 'Extrude'))
_PREVIEW_DRAW_HEIGHT = 120
_TOOTH_RECT = (16, 16, 90, 56)
_PREVIEW_CAPTION = (
    'Local ISO 68-1 profile and axial placement. '
    'Not a helical viewport preview.'
)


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


class ThreadProfilePreview(QWidget if _QT else object):
    """Local V-tooth and axial placement. Not B-rep. Never mutates geometry."""

    def __init__(self, parent=None):
        if not _QT:                                # pragma: no cover
            raise ImportError('PyQt6 required')
        super().__init__(parent)
        self.setObjectName('threadPreview')
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self._method = DEFAULT_METHOD
        self._length = 10.0
        self._offset = 0.0
        self._span = 20.0
        self._pitch = 1.0
        layout = QVBoxLayout(self)
        layout.setContentsMargins(8, 8, 8, 6)
        layout.addStretch(1)
        self._caption = QLabel(_PREVIEW_CAPTION)
        self._caption.setObjectName('threadPreviewCaption')
        self._caption.setWordWrap(True)
        layout.addWidget(self._caption)
        self._sync_min_height()

    def caption_height(self) -> int:
        """Space reserved for the wrapped caption, from fontMetrics."""
        metrics = self.fontMetrics()
        inner = max(self.width() - 16, 200)
        flags = int(Qt.TextFlag.TextWordWrap)
        rect = metrics.boundingRect(0, 0, inner, 4000, flags, _PREVIEW_CAPTION)
        return rect.height() + 8

    def tooth_rect(self):
        from PyQt6.QtCore import QRect
        return QRect(*_TOOTH_RECT)

    def _sync_min_height(self) -> None:
        cap = self.caption_height()
        self._caption.setMinimumHeight(cap)
        self.setMinimumHeight(_PREVIEW_DRAW_HEIGHT + cap)

    def set_placement(self, *, method: str, length: float, offset: float,
                      span: float, pitch: float) -> None:
        self._method = method
        self._length = max(float(length), 0.0)
        self._offset = max(float(offset), 0.0)
        self._span = max(float(span), 0.0)
        self._pitch = max(float(pitch), 0.01)
        self.update()

    def resizeEvent(self, event):  # noqa: N802
        super().resizeEvent(event)
        self._sync_min_height()

    def showEvent(self, event):  # noqa: N802
        super().showEvent(event)
        self._sync_min_height()

    def paintEvent(self, event):  # noqa: N802
        colors = _theme_colors()
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        cap_h = 0 if self._caption is None else (
            self._caption.height() + 6)
        draw = self.rect().adjusted(0, 0, 0, -cap_h)
        painter.setClipRect(draw)
        painter.fillRect(draw, QColor(colors['surface']))
        painter.setPen(QPen(QColor(colors['line']), 1))
        painter.drawRect(draw.adjusted(0, 0, -1, -1))

        tooth = QRectF(*_TOOTH_RECT)
        painter.setPen(QPen(QColor(colors['text']), 2))
        painter.setBrush(QColor(colors['accent']))
        mid = tooth.center()
        crest = 10.0
        root = 22.0
        points = [
            (tooth.left(), tooth.bottom()),
            (tooth.left() + crest, tooth.bottom()),
            (mid.x(), tooth.top()),
            (tooth.right() - crest, tooth.bottom()),
            (tooth.right(), tooth.bottom()),
        ]
        from PyQt6.QtGui import QPolygonF
        from PyQt6.QtCore import QPointF
        poly = QPolygonF([QPointF(x, y) for x, y in points])
        if self._method == 'cut':
            painter.setBrush(QColor(colors['bg']))
            painter.setPen(QPen(QColor(colors['error']), 2))
        painter.drawPolygon(poly)
        painter.setPen(QPen(QColor(colors['subtext']), 1, Qt.PenStyle.DashLine))
        painter.drawLine(
            int(tooth.left() + root), int(tooth.bottom() - 8),
            int(tooth.right() - root), int(tooth.bottom() - 8))

        bar = QRectF(120, 28, max(self.width() - 140, 80), 18)
        painter.setPen(QPen(QColor(colors['line']), 1))
        painter.setBrush(QColor(colors['bg']))
        painter.drawRect(bar)
        span = self._span if self._span > 0 else (self._offset + self._length or 1.0)
        scale = bar.width() / span
        used = QRectF(
            bar.left() + self._offset * scale,
            bar.top(),
            max(self._length * scale, 2.0),
            bar.height(),
        )
        painter.setBrush(QColor(colors['accent']))
        painter.setPen(QPen(QColor(colors['accent']), 1))
        painter.drawRect(used.intersected(bar))
        painter.end()


class ModelledThreadDialog(QDialog if _QT else object):
    """Cylinder, end, method, spec, length, offset, optional name."""

    def __init__(
        self,
        parent=None,
        *,
        source: str = '',
        part=None,
        window=None,
        apply_edit: Optional[Callable] = None,
        source_get: Optional[Callable[[], str]] = None,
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
        self._unit = document_length_unit(self._base, self._part)
        self._unit_label = length_unit_label(self._unit)
        self._error = ''
        self._committed = False
        self._last_edit = None
        self._refusal_hex = '#8B1A1A'
        self.setObjectName('modelledThreadDialog')
        self.setModal(True)
        self.setWindowTitle(TITLE_MODELLED_THREAD)
        self._build()
        self._select_nearest_spec()
        self._refresh_info()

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
                f'QDialog#modelledThreadDialog {{'
                f' background-color: {colors["bg"]}; color: {colors["text"]}; }}'
                f'QLabel {{ color: {colors["text"]}; }}'
                f'QLabel#threadFit, QLabel#threadDisclosure, '
                f'QLabel#threadPreviewCaption {{ color: {colors["subtext"]}; }}'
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
        if getattr(self, '_preview', None) is not None:
            self._preview._sync_min_height()

    def _build(self) -> None:
        self._apply_chrome()
        root = QVBoxLayout(self)
        root.setContentsMargins(10, 10, 10, 10)
        root.setSpacing(8)
        form = QFormLayout()
        form.setSpacing(6)

        self._cylinder = QComboBox()
        self._cylinder.setObjectName('threadCylinder')
        self._cylinder.setToolTip(
            'Cylindrical named faces on this part. '
            'A hole wall or a boss lateral face.')
        for ident in list_cylinder_faces(self._part):
            self._cylinder.addItem(ident, ident)
        cyl_label = QLabel('&Cylinder')
        cyl_label.setBuddy(self._cylinder)
        form.addRow(cyl_label, self._cylinder)

        self._end = QComboBox()
        self._end.setObjectName('threadStartEnd')
        self._end.setToolTip(
            'Circular start edge of the cylinder. The far end is the '
            'other circular edge, not a seam.')
        self._refill_ends()
        end_label = QLabel('Start &end')
        end_label.setBuddy(self._end)
        form.addRow(end_label, self._end)

        self._method = QComboBox()
        self._method.setObjectName('threadMethod')
        self._method.setToolTip(
            'Cut subtracts a helical V-groove. Extrude fuses a helical ridge. '
            'v1 is right-hand only, with no runout.')
        for key, label in _METHOD_LABELS:
            self._method.addItem(label, key)
        method_label = QLabel('&Method')
        method_label.setBuddy(self._method)
        form.addRow(method_label, self._method)

        self._spec = QComboBox()
        self._spec.setObjectName('threadSpec')
        self._spec.setEditable(True)
        self._spec.setToolTip(
            'ISO metric (M6x1) or UNC (1/4-20). The spec major diameter '
            'must match the cylinder for the chosen method. Units follow '
            'the specification, not the document.')
        for spec in SEED_SPECS:
            self._spec.addItem(spec, spec)
        spec_label = QLabel('&Spec')
        spec_label.setBuddy(self._spec)
        form.addRow(spec_label, self._spec)

        self._length = QLineEdit()
        self._length.setObjectName('threadLength')
        self._length.setText(source_number(default_thread_length(self._unit)))
        self._length.setToolTip(
            f'Thread length along the cylinder, in {self._unit_label}. '
            'Must be a positive finite number.')
        length_label = QLabel(f'&Length ({self._unit_label})')
        length_label.setBuddy(self._length)
        form.addRow(length_label, self._length)

        self._offset = QLineEdit()
        self._offset.setObjectName('threadOffset')
        self._offset.setText('0')
        self._offset.setToolTip(
            f'Start offset from the named edge into the cylinder, in '
            f'{self._unit_label}. 0 is no offset. Must be 0 or a positive '
            'finite number.')
        offset_label = QLabel(f'&Offset ({self._unit_label})')
        offset_label.setBuddy(self._offset)
        form.addRow(offset_label, self._offset)

        self._name = QLineEdit()
        self._name.setObjectName('threadName')
        self._name.setPlaceholderText('Auto')
        self._name.setToolTip('Optional feature name. Auto is Thread1.')
        name_label = QLabel('&Name')
        name_label.setBuddy(self._name)
        form.addRow(name_label, self._name)

        root.addLayout(form)

        self._fit = QLabel('')
        self._fit.setObjectName('threadFit')
        self._fit.setWordWrap(True)
        root.addWidget(self._fit)

        self._preview = ThreadProfilePreview()
        root.addWidget(self._preview)

        self._disclosure = QLabel(DISCLOSURE)
        self._disclosure.setObjectName('threadDisclosure')
        self._disclosure.setWordWrap(True)
        self._disclosure.setToolTip(COSMETIC_VS_GEOMETRY_TIP)
        root.addWidget(self._disclosure)

        self._note = QLabel('')
        self._note.setObjectName('threadNote')
        self._note.setWordWrap(True)
        self._note.setAccessibleName('Modelled Thread status')
        root.addWidget(self._note)

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok
            | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        self._buttons = buttons
        self._ok = buttons.button(QDialogButtonBox.StandardButton.Ok)
        self._cancel = buttons.button(QDialogButtonBox.StandardButton.Cancel)
        self._ok.setObjectName('threadOk')
        self._cancel.setObjectName('threadCancel')
        root.addWidget(buttons)

        self.setTabOrder(self._cylinder, self._end)
        self.setTabOrder(self._end, self._method)
        self.setTabOrder(self._method, self._spec)
        self.setTabOrder(self._spec, self._length)
        self.setTabOrder(self._length, self._offset)
        self.setTabOrder(self._offset, self._name)
        self.setTabOrder(self._name, self._ok)
        self.setTabOrder(self._ok, self._cancel)

        self._cylinder.currentIndexChanged.connect(self._on_cylinder_changed)
        self._end.currentIndexChanged.connect(self._refresh_info)
        self._method.currentIndexChanged.connect(self._refresh_info)
        self._spec.currentTextChanged.connect(self._refresh_info)
        self._length.textChanged.connect(self._refresh_info)
        self._offset.textChanged.connect(self._refresh_info)
        self._name.textChanged.connect(self._refresh_info)
        self.setMinimumWidth(_DIALOG_MIN_WIDTH)

    def _refill_ends(self) -> None:
        face = str(self._cylinder.currentData() or self._cylinder.currentText() or '')
        current = str(self._end.currentData() or '') if hasattr(self, '_end') else ''
        self._end.blockSignals(True)
        self._end.clear()
        for ident in circular_end_selectors(self._part, face):
            self._end.addItem(ident, ident)
        index = self._end.findData(current)
        if index >= 0:
            self._end.setCurrentIndex(index)
        elif self._end.count():
            self._end.setCurrentIndex(0)
        self._end.blockSignals(False)

    def _select_nearest_spec(self) -> None:
        face = str(self._cylinder.currentData() or '')
        face_mm = cylinder_diameter_mm(self._part, face)
        if face_mm is None:
            return
        internal = cylinder_is_internal(self._part, face)
        nearest = nearest_seed_spec(face_mm, internal=internal)
        index = self._spec.findData(nearest)
        if index >= 0:
            self._spec.setCurrentIndex(index)
        else:
            self._spec.setCurrentText(nearest)

    def _on_cylinder_changed(self, *_args) -> None:
        self._refill_ends()
        self._select_nearest_spec()
        self._refresh_info()

    def collect(self) -> ThreadDraft:
        face = str(self._cylinder.currentData() or self._cylinder.currentText() or '')
        end = str(self._end.currentData() or self._end.currentText() or '')
        spec = self._spec.currentText().strip()
        method = str(self._method.currentData() or DEFAULT_METHOD)
        selector = end if '.edge_' in end else (
            f'{face}.{end}' if end else face)
        return ThreadDraft(
            selector=selector,
            spec=spec,
            length=self._length.text(),
            method=method,
            offset=self._offset.text(),
            name=self._name.text().strip(),
            length_unit=self._unit,
        )

    def _focus_field(self, field: str) -> None:
        widget = {
            'spec': self._spec,
            'length': self._length,
            'offset': self._offset,
            'name': self._name,
        }.get(field)
        if widget is None:
            return
        widget.setFocus(Qt.FocusReason.OtherFocusReason)
        if hasattr(widget, 'lineEdit') and widget.lineEdit() is not None:
            widget.lineEdit().selectAll()
        elif hasattr(widget, 'selectAll'):
            widget.selectAll()

    def _paint_refusal_ink(self) -> None:
        if getattr(self, '_note', None) is None:
            return
        self._refusal_hex = _refusal_color(self).name()
        self._note.setStyleSheet(
            f'color: {self._refusal_hex}; font-weight: 600;')

    def set_status(self, text: str) -> None:
        self._error = text or ''
        self._note.setText(self._error)
        self._note.setToolTip(self._error)
        self._paint_refusal_ink()
        if getattr(self, '_ok', None) is not None:
            self._ok.setEnabled(not bool(self._error))

    def _refresh_info(self, *_args) -> None:
        draft = self.collect()
        face = str(self._cylinder.currentData() or '')
        face_mm = cylinder_diameter_mm(self._part, face) or 0.0
        canonical = draft.spec or '—'
        major_mm = 0.0
        pitch = 1.0
        try:
            numbers = resolve_spec(draft.spec)
            canonical = numbers['canonical']
            major_mm = numbers['major_mm']
            pitch = float(numbers['resolved'].pitch_mm)
        except ValueError:
            pass
        self._fit.setText(fit_line(face_mm, canonical, major_mm))
        length = 0.0
        offset = 0.0
        parsed_length = None
        parsed_offset = None
        from kenforma.ui.product_modelled_thread import (
            parse_nonnegative, parse_positive_length,
        )
        parsed_length = parse_positive_length(draft.length)
        parsed_offset = parse_nonnegative(draft.offset)
        if parsed_length is not None:
            length = parsed_length
        if parsed_offset is not None:
            offset = parsed_offset
        span = max(offset + length, 20.0)
        self._preview.set_placement(
            method=draft.method, length=length, offset=offset,
            span=span, pitch=pitch,
        )
        refused = validate_thread_draft(draft, part=self._part)
        if refused is not None:
            self.set_status(refused[0])
            return
        host_error = preflight_thread(self._part, draft)
        if host_error:
            self.set_status(host_error)
            return
        self.set_status('')

    def _live_source(self) -> str:
        if callable(self._source_get):
            return str(self._source_get() or '')
        if self._window is not None:
            return current_source(self._window)
        return self._base

    def commit(self) -> bool:
        """Validate and write one source edit. False leaves the buffer alone."""
        from kenforma.ui.product_modelled_thread import UNCHANGED
        draft = self.collect()
        refused = validate_thread_draft(draft, part=self._part)
        if refused is not None:
            self.set_status(refused[0])
            self._focus_field(refused[1])
            return False
        host_error = preflight_thread(self._part, draft)
        if host_error:
            self.set_status(host_error)
            return False
        if callable(self._apply_edit):
            edit = apply_thread(self._base, draft, part=self._part)
            if isinstance(edit, Refusal):
                self.set_status(str(edit))
                return False
            ok = self._apply_edit(edit)
            if ok is False:
                self.set_status(UNCHANGED)
                return False
            self._last_edit = edit
            self._committed = True
            self.set_status('')
            return True
        if self._window is not None:
            edit = apply_thread_to_window(self._window, draft)
            if isinstance(edit, Refusal):
                self.set_status(str(edit))
                return False
            self._last_edit = edit
            self._committed = True
            self.set_status('')
            return True
        edit = apply_thread(self._base, draft, part=self._part)
        if isinstance(edit, Refusal):
            self.set_status(str(edit))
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


def open_modelled_thread_dialog(window, *, exec_dialog: bool = True):
    """Palette entry: open the form bound to ``window``."""
    reason = modelled_thread_disabled_reason(window)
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
    dialog = ModelledThreadDialog(
        parent=parent,
        window=window,
        source=current_source(window),
        part=getattr(window, '_last_part', None),
    )
    if window is not None:
        window._modelled_thread_dialog = dialog
    if exec_dialog and _QT:
        dialog.exec()
    return dialog


__all__ = (
    'ModelledThreadDialog',
    'ThreadProfilePreview',
    'open_modelled_thread_dialog',
)
