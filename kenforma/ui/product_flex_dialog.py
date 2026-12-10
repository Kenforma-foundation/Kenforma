"""
kenforma.ui.product_flex_dialog
===============================
Keyboard-accessible Flex… dialog.

Qt. Body, mode, two trim-plane offsets, and the mode's one driving
value. The caption is a labelled section schematic, not B-rep.
Apply is one existing source-undo write plus rebuild. Cancel / Esc
write nothing. A rebuild that fails rolls the write back and keeps
this dialog open.
"""

from __future__ import annotations

from typing import Callable, Optional

from kenforma.part.flex import ANGLE_MODES, DISTANCE_MODE, FACTOR_MODE
from kenforma.ui.picking import Refusal
from kenforma.ui.product_extrude_conditions import (
    current_source,
    list_solid_bodies,
)
from kenforma.ui.product_flex import (
    FIELD_ANGLE,
    FIELD_DEFLECTION,
    FIELD_DISTANCE,
    FIELD_FACTOR,
    FIELD_NAME,
    FIELD_OFFSET_1,
    FIELD_OFFSET_2,
    MODE_LABELS,
    TITLE_FLEX,
    TRIM_REFS,
    UNCHANGED,
    FlexSpec,
    apply_flex,
    apply_flex_to_window,
    axes_for_trim,
    default_angle,
    default_distance,
    default_factor,
    default_offsets,
    flex_disabled_reason,
    format_number,
    schematic_caption,
    units_for_part,
    validate_flex_spec,
)

try:
    from PyQt6.QtCore import QPointF, QRect, QRectF, Qt
    from PyQt6.QtGui import (
        QColor, QFont, QKeyEvent, QPainter, QPalette, QPen, QPolygonF,
    )
    from PyQt6.QtWidgets import (
        QComboBox, QDialog, QDialogButtonBox, QFormLayout, QLabel,
        QLineEdit, QSizePolicy, QVBoxLayout, QWidget,
    )
    _QT = True
except ImportError:                                # pragma: no cover
    _QT = False


_FIELD_WIDGET = {
    FIELD_OFFSET_1: '_offset1',
    FIELD_OFFSET_2: '_offset2',
    FIELD_ANGLE: '_angle',
    FIELD_FACTOR: '_factor',
    FIELD_DISTANCE: '_distance',
    FIELD_DEFLECTION: '_deflection',
    FIELD_NAME: '_name',
}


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
    """Ink that stays ≥ 3:1 on the live Window, not the construct palette."""
    from kenforma.ui.theme import contrast_ratio, current_theme

    surfaces = []
    node = widget
    while node is not None:
        pal = node.palette()
        surfaces.append(pal.color(QPalette.ColorRole.Window).name())
        node = node.parentWidget()
    dark = '#8B1A1A'
    light = current_theme().error
    dark_min = min(contrast_ratio(dark, bg) for bg in surfaces)
    light_min = min(contrast_ratio(light, bg) for bg in surfaces)
    if light_min > dark_min:
        return QColor(light)
    return QColor(dark)


class FlexSchematic(QWidget if _QT else object):
    """Section schematic of two trim planes. Not live geometry."""

    def __init__(self, parent=None):
        if not _QT:                                # pragma: no cover
            raise ImportError('PyQt6 required')
        super().__init__(parent)
        self.setObjectName('flexSchematicPreview')
        self.setMinimumHeight(188)
        self.setMinimumWidth(480)
        self.setSizePolicy(
            QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self._mode = 'bend'
        self._axis = ''
        layout = QVBoxLayout(self)
        layout.setContentsMargins(8, 8, 8, 6)
        layout.addStretch(1)
        self._caption_label = QLabel('')
        self._caption_label.setObjectName('flexSchematic')
        self._caption_label.setWordWrap(True)
        self._caption_label.setAlignment(
            Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignBottom)
        layout.addWidget(self._caption_label)

    def set_schematic(self, spec: FlexSpec) -> None:
        self._mode = (spec.mode or 'bend').strip().lower() or 'bend'
        self._axis = str(spec.axis or '').strip()
        caption = schematic_caption(spec)
        self._caption_label.setText(caption)
        self._caption_label.setToolTip(
            'Schematic only. Live geometry is not previewed.')
        self.setToolTip(caption)
        self.setAccessibleName(caption)
        self.update()

    def caption_text(self) -> str:
        return self._caption_label.text()

    def _schematic_font(self, point_size: int | None = None):
        font = QFont(self.font())
        font.setPointSize(14 if point_size is None else int(point_size))
        return font

    def _label_baseline_rect(self, fm, x, baseline, text) -> QRect:
        return QRect(
            int(x),
            int(baseline) - fm.ascent(),
            max(fm.horizontalAdvance(text), 1),
            fm.height(),
        )

    def schematic_label_rects(self, point_size: int | None = None) -> dict[str, QRect]:
        """Pixel rects of painted labels. Tests assert they do not intersect."""
        fm = self._schematic_font_metrics(point_size)
        layout = self._schematic_layout(fm)
        rects = {
            'trim 1': self._label_baseline_rect(
                fm, layout['left'], layout['trim_y1'], 'trim 1'),
            'trim 2': self._label_baseline_rect(
                fm, layout['left'], layout['trim_y2'], 'trim 2'),
            'rigid 1': self._label_baseline_rect(
                fm, layout['rigid_x'], layout['trim_y1'], 'rigid'),
            'rigid 2': self._label_baseline_rect(
                fm, layout['rigid_x'], layout['trim_y2'], 'rigid'),
        }
        if self._mode in ANGLE_MODES:
            axis_text = (
                f'axis {self._axis}' if self._axis else 'axis default'
            )
            rects[axis_text] = self._label_baseline_rect(
                fm, layout['axis_x'], layout['axis_y'], axis_text)
        return rects

    def _schematic_font_metrics(self, point_size: int | None = None):
        from PyQt6.QtGui import QFontMetrics
        return QFontMetrics(self._schematic_font(point_size))

    def _schematic_layout(self, fm) -> dict:
        margin = 10
        caption = self._caption_label.geometry()
        laid_out = (
            caption.height() > 0
            and 0 < caption.top() < self.height()
            and caption.height() < self.height()
        )
        if laid_out:
            floor = caption.top() - 6
        else:
            floor = self.height() - max(fm.height() * 2, 36) - margin
        y1 = float(margin + fm.height() + 8)
        y2 = float(max(y1 + 72.0, floor))
        if y2 > floor:
            y2 = float(max(y1 + 8.0, floor))
        left = 28.0
        right = float(max(self.width() - 28, 80))
        # Labels stay on the slab side of each trim line so the lower
        # pair cannot run into the caption under the drawing.
        trim_y1 = int(y1) - fm.descent() - 4
        trim_y2 = int(y2) - fm.descent() - 4
        rigid = 'rigid'
        rigid_x = int(right) - fm.horizontalAdvance(rigid)
        axis_text = (
            f'axis {self._axis}' if self._axis else 'axis default'
        )
        # Axis sits inside the slab, left-aligned, so it cannot share the
        # top-right corner with "rigid".
        axis_x = int(left)
        axis_y = int(y1) + fm.ascent() + 6
        return {
            'y1': y1,
            'y2': y2,
            'left': left,
            'right': right,
            'trim_y1': trim_y1,
            'trim_y2': trim_y2,
            'rigid_x': rigid_x,
            'axis_x': axis_x,
            'axis_y': axis_y,
            'axis_text': axis_text,
            'box': QRectF(
                left + 36, y1 + 8, max(right - left - 72, 40), y2 - y1 - 16),
        }

    def paintEvent(self, event):  # noqa: N802
        colors = _theme_colors()
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.fillRect(self.rect(), QColor(colors['surface']))
        painter.setPen(QPen(QColor(colors['line']), 1))
        painter.drawRect(self.rect().adjusted(0, 0, -1, -1))

        font = self._schematic_font()
        painter.setFont(font)
        fm = painter.fontMetrics()
        layout = self._schematic_layout(fm)
        left, right = layout['left'], layout['right']
        y1, y2 = layout['y1'], layout['y2']
        painter.setPen(QPen(QColor(colors['text']), 2, Qt.PenStyle.DashLine))
        painter.drawLine(int(left), int(y1), int(right), int(y1))
        painter.drawLine(int(left), int(y2), int(right), int(y2))

        painter.setPen(QPen(QColor(colors['subtext']), 1))
        painter.drawText(int(left), layout['trim_y1'], 'trim 1')
        painter.drawText(int(left), layout['trim_y2'], 'trim 2')
        painter.drawText(layout['rigid_x'], layout['trim_y1'], 'rigid')
        painter.drawText(layout['rigid_x'], layout['trim_y2'], 'rigid')

        box = layout['box']
        painter.setPen(QPen(QColor(colors['text']), 2))
        painter.setBrush(QColor(colors['accent']))
        mode = self._mode
        if mode == 'taper':
            painter.drawPolygon(QPolygonF([
                QPointF(box.left(), box.top()),
                QPointF(box.right(), box.top()),
                QPointF(box.center().x() + box.width() * 0.18, box.bottom()),
                QPointF(box.center().x() - box.width() * 0.18, box.bottom()),
            ]))
        else:
            painter.drawRect(box)

        painter.setPen(QPen(QColor(colors['text']), 2))
        cx, cy = box.center().x(), box.center().y()
        if mode in ANGLE_MODES:
            painter.drawArc(
                QRectF(cx - 22, cy - 22, 44, 44), 40 * 16, 200 * 16)
            painter.drawText(
                layout['axis_x'], layout['axis_y'], layout['axis_text'])
        elif mode == DISTANCE_MODE:
            painter.drawLine(int(cx), int(y1) + 4, int(cx), int(y2) - 4)
            painter.drawLine(int(cx) - 6, int(y1) + 12, int(cx), int(y1) + 4)
            painter.drawLine(int(cx) + 6, int(y1) + 12, int(cx), int(y1) + 4)
            painter.drawLine(int(cx) - 6, int(y2) - 12, int(cx), int(y2) - 4)
            painter.drawLine(int(cx) + 6, int(y2) - 12, int(cx), int(y2) - 4)
        painter.end()


class FlexDialog(QDialog if _QT else object):
    """Body, mode, trim planes, and one driving value for Part.flex."""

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
        self._length, self._angle_unit = units_for_part(self._base, self._part)
        self._error = ''
        self._refusal_hex = ''
        self._committed = False
        self._last_edit = None
        self.setObjectName('flexDialog')
        self.setModal(True)
        self.setWindowTitle(TITLE_FLEX)
        self._build()
        self._sync_mode_fields()
        self._refresh_axis_choices()
        self._refresh_preview()
        self._sync_status()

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
                f'QDialog#flexDialog {{'
                f' background-color: {colors["bg"]}; color: {colors["text"]}; }}'
                f'QLabel {{ color: {colors["text"]}; }}'
                f'QLabel#flexSchematic {{ color: {colors["subtext"]}; }}'
                f'QLineEdit, QComboBox {{'
                f' background-color: {colors["surface"]}; color: {colors["text"]};'
                f' border: 1px solid {colors["line"]}; }}'
            )
            if self._error:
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

    def showEvent(self, event):  # noqa: N802
        super().showEvent(event)
        if self._error:
            self._paint_refusal_ink()

    def _paint_refusal_ink(self) -> None:
        note = getattr(self, '_note', None)
        if note is None:
            return
        self._refusal_hex = _refusal_color(self).name()
        note.setStyleSheet(
            f'color: {self._refusal_hex}; font-weight: 600;')

    def _build(self) -> None:
        self._apply_chrome()
        root = QVBoxLayout(self)
        root.setContentsMargins(10, 10, 10, 10)
        root.setSpacing(8)

        self._preview = FlexSchematic(self)
        root.addWidget(self._preview)

        form = QFormLayout()
        form.setFieldGrowthPolicy(
            QFormLayout.FieldGrowthPolicy.ExpandingFieldsGrow)
        self._form = form

        self._body = QComboBox()
        self._body.setObjectName('flexBody')
        self._body.setToolTip(
            'The solid body Flex warps between the two trim planes.')
        self._body.setAccessibleName('Body')
        for name in list_solid_bodies(self._part):
            self._body.addItem(name, name)
        body_label = QLabel('&Body')
        body_label.setBuddy(self._body)
        form.addRow(body_label, self._body)

        self._mode = QComboBox()
        self._mode.setObjectName('flexMode')
        self._mode.setToolTip(
            'Bend and twist take an angle. Taper takes a factor. '
            'Stretch takes a distance. Switching modes hides the others.')
        self._mode.setAccessibleName('Mode')
        for key, label in MODE_LABELS:
            self._mode.addItem(label, key)
        mode_label = QLabel('&Mode')
        mode_label.setBuddy(self._mode)
        form.addRow(mode_label, self._mode)
        self._mode.currentIndexChanged.connect(self._on_mode_changed)

        self._trim_ref = QComboBox()
        self._trim_ref.setObjectName('flexTrimRef')
        self._trim_ref.setToolTip(
            'Principal plane the two trim planes are offset from.')
        self._trim_ref.setAccessibleName('Trim reference')
        for ref in TRIM_REFS:
            self._trim_ref.addItem(f'{ref} plane', ref)
        ref_label = QLabel('Trim &reference')
        ref_label.setBuddy(self._trim_ref)
        form.addRow(ref_label, self._trim_ref)
        self._trim_ref.currentIndexChanged.connect(self._on_trim_changed)

        lo, hi = default_offsets(self._length)
        self._offset1 = QLineEdit()
        self._offset1.setObjectName('flexOffset1')
        self._offset1.setPlaceholderText(f'Offset ({self._length})')
        self._offset1.setToolTip(
            f'First trim-plane offset in {self._length}. '
            'The lower offset is written first.')
        self._offset1.setAccessibleName(f'Trim plane 1 offset ({self._length})')
        self._offset1.setText(format_number(lo))
        self._offset1_label = QLabel(f'Trim plane &1 offset ({self._length})')
        self._offset1_label.setBuddy(self._offset1)
        form.addRow(self._offset1_label, self._offset1)
        self._offset1.textChanged.connect(self._on_fields_changed)

        self._offset2 = QLineEdit()
        self._offset2.setObjectName('flexOffset2')
        self._offset2.setPlaceholderText(f'Offset ({self._length})')
        self._offset2.setToolTip(
            f'Second trim-plane offset in {self._length}. '
            'Must differ from trim plane 1.')
        self._offset2.setAccessibleName(f'Trim plane 2 offset ({self._length})')
        self._offset2.setText(format_number(hi))
        self._offset2_label = QLabel(f'Trim plane &2 offset ({self._length})')
        self._offset2_label.setBuddy(self._offset2)
        form.addRow(self._offset2_label, self._offset2)
        self._offset2.textChanged.connect(self._on_fields_changed)

        cap = (
            'inside ±2π rad'
            if self._angle_unit == 'radian'
            else 'inside ±360°'
        )
        self._angle = QLineEdit()
        self._angle.setObjectName('flexAngle')
        self._angle.setPlaceholderText(f'Angle ({self._angle_unit})')
        self._angle.setToolTip(
            f'Bend or twist angle in {self._angle_unit}, non-zero, {cap}.')
        self._angle.setAccessibleName(f'Angle ({self._angle_unit})')
        self._angle.setText(format_number(default_angle(self._angle_unit)))
        self._angle_label = QLabel(f'&Angle ({self._angle_unit})')
        self._angle_label.setBuddy(self._angle)
        form.addRow(self._angle_label, self._angle)
        self._angle.textChanged.connect(self._on_fields_changed)

        self._factor = QLineEdit()
        self._factor.setObjectName('flexFactor')
        self._factor.setPlaceholderText('Factor')
        self._factor.setToolTip(
            'Taper scale at the far trim plane. A positive number such as 0.8.')
        self._factor.setAccessibleName('Factor')
        self._factor.setText(format_number(default_factor()))
        self._factor_label = QLabel('&Factor')
        self._factor_label.setBuddy(self._factor)
        form.addRow(self._factor_label, self._factor)
        self._factor.textChanged.connect(self._on_fields_changed)

        self._distance = QLineEdit()
        self._distance.setObjectName('flexDistance')
        self._distance.setPlaceholderText(f'Distance ({self._length})')
        self._distance.setToolTip(
            f'Stretch distance in {self._length}. Non-zero. '
            'Negative shortens the slab.')
        self._distance.setAccessibleName(f'Distance ({self._length})')
        self._distance.setText(
            format_number(default_distance(self._length)))
        self._distance_label = QLabel(f'&Distance ({self._length})')
        self._distance_label.setBuddy(self._distance)
        form.addRow(self._distance_label, self._distance)
        self._distance.textChanged.connect(self._on_fields_changed)

        self._axis = QComboBox()
        self._axis.setObjectName('flexAxis')
        self._axis.setToolTip(
            'Bend / twist axis. Default is the right-handed complement '
            'of the trim-plane normal.')
        self._axis.setAccessibleName('Axis')
        self._axis_label = QLabel('A&xis')
        self._axis_label.setBuddy(self._axis)
        form.addRow(self._axis_label, self._axis)
        self._axis.currentIndexChanged.connect(self._on_fields_changed)

        self._deflection = QLineEdit()
        self._deflection.setObjectName('flexDeflection')
        self._deflection.setPlaceholderText(
            f'Deflection ({self._length}), optional')
        self._deflection.setToolTip(
            f'Chord tolerance in {self._length}. Leave empty for the default.')
        self._deflection.setAccessibleName(f'Deflection ({self._length})')
        self._deflection_label = QLabel(f'De&flection ({self._length})')
        self._deflection_label.setBuddy(self._deflection)
        form.addRow(self._deflection_label, self._deflection)
        self._deflection.textChanged.connect(self._on_fields_changed)

        self._name = QLineEdit()
        self._name.setObjectName('flexName')
        self._name.setPlaceholderText('Auto')
        self._name.setToolTip('Optional feature name. Empty lets the part auto-name.')
        self._name.setAccessibleName('Name')
        name_label = QLabel('&Name')
        name_label.setBuddy(self._name)
        form.addRow(name_label, self._name)
        self._name.textChanged.connect(self._on_fields_changed)

        root.addLayout(form)

        self._note = QLabel('')
        self._note.setObjectName('flexError')
        self._note.setWordWrap(True)
        self._note.setMinimumHeight(36)
        self._note.setAccessibleName('Flex status')
        root.addWidget(self._note)

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok
            | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        self._buttons = buttons
        self._ok = buttons.button(QDialogButtonBox.StandardButton.Ok)
        self._cancel = buttons.button(QDialogButtonBox.StandardButton.Cancel)
        self._ok.setObjectName('flexOk')
        self._cancel.setObjectName('flexCancel')
        self._ok.setToolTip('Write one part.flex call and rebuild.')
        self._cancel.setToolTip('Close without writing source.')
        root.addWidget(buttons)

        self._set_tab_order()
        self.resize(560, 580)

    def _set_tab_order(self) -> None:
        widgets = [
            self._body, self._mode, self._trim_ref,
            self._offset1, self._offset2, self._angle, self._factor,
            self._distance, self._axis, self._deflection, self._name,
            self._ok, self._cancel,
        ]
        for previous, current in zip(widgets, widgets[1:]):
            self.setTabOrder(previous, current)

    def _set_row_visible(self, field, show: bool, label=None) -> None:
        field.setVisible(show)
        field.setEnabled(show)
        if label is not None:
            label.setVisible(show)
        form = getattr(self, '_form', None)
        setter = getattr(form, 'setRowVisible', None) if form is not None else None
        if callable(setter):
            setter(field, show)

    def mode(self) -> str:
        return str(self._mode.currentData() or 'bend')

    def _on_mode_changed(self, *_args) -> None:
        self._sync_mode_fields()
        self._on_fields_changed()

    def _on_trim_changed(self, *_args) -> None:
        self._refresh_axis_choices()
        self._on_fields_changed()

    def _on_fields_changed(self, *_args) -> None:
        self._refresh_preview()
        if getattr(self, '_ok', None) is not None:
            self._sync_status()

    def _refresh_axis_choices(self) -> None:
        current = str(self._axis.currentData() or '')
        ref = str(self._trim_ref.currentData() or 'XY')
        self._axis.blockSignals(True)
        self._axis.clear()
        for key, label in axes_for_trim(ref):
            self._axis.addItem(label, key)
        index = self._axis.findData(current)
        self._axis.setCurrentIndex(index if index >= 0 else 0)
        self._axis.blockSignals(False)

    def _sync_mode_fields(self) -> None:
        mode = self.mode()
        angle = mode in ANGLE_MODES
        taper = mode == FACTOR_MODE
        stretch = mode == DISTANCE_MODE
        self._set_row_visible(self._angle, angle, self._angle_label)
        self._set_row_visible(self._factor, taper, self._factor_label)
        self._set_row_visible(self._distance, stretch, self._distance_label)
        self._set_row_visible(self._axis, angle, self._axis_label)

    def collect(self) -> FlexSpec:
        return FlexSpec(
            body=str(self._body.currentData() or self._body.currentText() or ''),
            mode=self.mode(),
            trim_ref=str(self._trim_ref.currentData() or 'XY'),
            offset_1=self._offset1.text(),
            offset_2=self._offset2.text(),
            angle=self._angle.text(),
            factor=self._factor.text(),
            distance=self._distance.text(),
            axis=str(self._axis.currentData() or ''),
            deflection=self._deflection.text(),
            name=self._name.text().strip(),
            length_unit=self._length,
            angle_unit=self._angle_unit,
        )

    def _refresh_preview(self, *_args) -> None:
        try:
            spec = self.collect()
        except Exception:
            return
        self._preview.set_schematic(spec)

    def _sync_status(self, *_args) -> None:
        try:
            spec = self.collect()
        except Exception:
            return
        check = validate_flex_spec(spec, part=self._part)
        if check.refusal is not None:
            self.set_status(check.refusal.message)
            self._ok.setEnabled(False)
            return
        self.set_status('')
        self._ok.setEnabled(True)

    def set_status(self, text: str) -> None:
        self._error = text or ''
        self._note.setText(self._error)
        self._note.setToolTip(self._error)
        if self._error:
            self._paint_refusal_ink()
        else:
            self._note.setStyleSheet('')

    def _live_source(self) -> str:
        if callable(self._source_get):
            return str(self._source_get() or '')
        if self._window is not None:
            return current_source(self._window)
        return self._base

    def _focus_field(self, field: str) -> None:
        attr = _FIELD_WIDGET.get(field)
        widget = getattr(self, attr, None) if attr else None
        if widget is not None and widget.isVisible():
            widget.setFocus(Qt.FocusReason.OtherFocusReason)

    def commit(self) -> bool:
        try:
            return self._commit()
        except Exception:
            self.set_status(UNCHANGED)
            return False

    def _commit(self) -> bool:
        spec = self.collect()
        check = validate_flex_spec(spec, part=self._part)
        if check.refusal is not None:
            self.set_status(check.refusal.message)
            self._ok.setEnabled(False)
            self._focus_field(check.field)
            return False
        if callable(self._apply_edit):
            edit = apply_flex(self._live_source(), spec, part=self._part)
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
            edit = apply_flex_to_window(self._window, spec)
            if isinstance(edit, Refusal):
                self.set_status(str(edit))
                return False
            self._last_edit = edit
            self._committed = True
            self.set_status('')
            return True
        edit = apply_flex(self._live_source(), spec, part=self._part)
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


def open_flex_dialog(window, *, exec_dialog: bool = True):
    """Palette entry: open Flex… bound to ``window``."""
    reason = flex_disabled_reason(window)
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
    dialog = FlexDialog(
        parent=parent,
        window=window,
        source=current_source(window),
        part=getattr(window, '_last_part', None),
    )
    if window is not None:
        window._flex_dialog = dialog
    if exec_dialog and _QT:
        dialog.exec()
    return dialog


__all__ = (
    'FlexDialog',
    'FlexSchematic',
    'open_flex_dialog',
)
