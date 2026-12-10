"""
kenforma.ui.product_revolve_dialog
=================================
Property form for Revolved Boss/Base and Revolved Cut.

Qt. What to write lives on
:class:`~kenforma.ui.product_revolve.RevolveSpec`; this widget
collects named sketch, axis, angle, Direction 2 / angle2, and Thin /
thickness. The preview is an isolated labelled schematic — not B-rep —
and never mutates live geometry. Apply is one existing editor-undo
write; Cancel / Esc restore the opened source.
"""

from __future__ import annotations

import html
from typing import Callable, Optional

from kenforma.ui.feature_name import names_in_use
from kenforma.ui.form_gap import follow_chrome_gap
from kenforma.ui.picking import Refusal
from kenforma.ui.product_extrude_conditions import (
    _canonical_angle_name,
    _canonical_length_name,
    current_source,
    document_angle_unit,
    document_length_unit,
    list_sketches,
)
from kenforma.ui.product_revolve import (
    ANGLE2_TIP,
    AXIS_OPTIONS,
    AXIS_TIP,
    AXIS_Z,
    FIELD_ANGLE,
    FIELD_ANGLE2,
    FIELD_NAME,
    FIELD_SKETCH,
    FIELD_THIN,
    KIND_BOSS,
    KIND_CUT,
    THIN_TIP,
    TITLE_REVOLVE_BOSS,
    TITLE_REVOLVE_CUT,
    UNCHANGED,
    RevolveCheck,
    RevolveSpec,
    _parse_user_number,
    apply_revolve,
    apply_revolve_to_window,
    decimal_comma_message,
    default_angle_text,
    default_angle2_text,
    default_thickness_text,
    revolve_disabled_reason,
    schematic_caption,
    validate_spec_with_field,
)

try:
    from PyQt6.QtCore import Qt
    from PyQt6.QtGui import QColor, QKeyEvent, QPalette
    from PyQt6.QtWidgets import (
        QCheckBox, QComboBox, QDialog, QDialogButtonBox, QFormLayout,
        QLabel, QLineEdit, QSizePolicy, QVBoxLayout, QWidget,
    )
    _QT = True
except ImportError:                                # pragma: no cover
    _QT = False


_DIALOG_MIN_WIDTH = 420
_DIALOG_MIN_HEIGHT = 420
_STALE_SOURCE = (
    'The file changed while this dialog was open. '
    'Cancel, then open the revolve command again.'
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


class RevolveCreateDialog(QDialog if _QT else object):
    """Sketch, axis, angle, Direction 2, Thin, optional Name, Apply."""

    def __init__(
        self,
        parent=None,
        *,
        kind: str = KIND_BOSS,
        source: str = '',
        part=None,
        apply_edit: Optional[Callable] = None,
        source_get: Optional[Callable[[], str]] = None,
        window=None,
        unit: str = '',
        angle_unit: str = '',
        taken_names=None,
    ):
        if not _QT:                                # pragma: no cover
            raise ImportError('PyQt6 required')
        super().__init__(parent)
        self._restyling = False
        self._window = window
        self._part = part
        self._kind = KIND_CUT if kind == KIND_CUT else KIND_BOSS
        self._base = source if isinstance(source, str) else ''
        self._apply_edit = apply_edit
        self._source_get = source_get
        self._unit = _canonical_length_name(
            unit or document_length_unit(self._base, part))
        self._angle_unit = _canonical_angle_name(
            angle_unit or document_angle_unit(self._base, part))
        if taken_names is not None:
            self._taken = tuple(taken_names)
        else:
            self._taken = names_in_use(part) if part is not None else None
        self._error = ''
        self._committed = False
        self._last_edit = None
        self._name = None
        self._fitting_note = False
        self.setObjectName(
            'revolveCutDialog' if self._kind == KIND_CUT else 'revolveBossDialog'
        )
        self.setModal(True)
        self.setWindowTitle(
            TITLE_REVOLVE_CUT if self._kind == KIND_CUT else TITLE_REVOLVE_BOSS
        )
        self._build()
        self._refresh_preview()
        self._sync_apply()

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
            name = self.objectName()
            self.setStyleSheet(
                f'QDialog#{name} {{'
                f' background-color: {colors["bg"]}; color: {colors["text"]}; }}'
                f'QLabel, QCheckBox {{ color: {colors["text"]}; }}'
                f'QLabel#revolveNote {{ color: {colors["error"]}; }}'
                f'QLabel#revolveSchematic {{'
                f' color: {colors["subtext"]};'
                f' background-color: {colors["surface"]};'
                f' border: 1px solid {colors["line"]};'
                f' padding: 8px; }}'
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
            # Once every row has the new chrome font (Qt sends the change
            # to the dialog and its rows in no fixed order), as Fillet.
            from PyQt6.QtCore import QTimer
            QTimer.singleShot(0, self._fit_to_font)

    def _fit_to_font(self) -> None:
        # A shown dialog takes the size a fresh open at this font gets
        # (its hint, never under the 420 x 420 minimum), then moves left /
        # up so the frame and OK / Cancel stay on the screen.
        if not self.isVisible():
            return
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

    def _build(self) -> None:
        self._apply_chrome()
        root = QVBoxLayout(self)
        root.setContentsMargins(10, 10, 10, 10)
        root.setSpacing(8)

        self._schematic = QLabel('')
        self._schematic.setObjectName('revolveSchematic')
        self._schematic.setWordWrap(True)
        self._schematic.setMinimumHeight(48)
        self._schematic.setSizePolicy(
            QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Minimum)
        self._schematic.setToolTip(
            'Schematic only — not a B-rep preview. Live geometry is not mutated.')
        root.addWidget(self._schematic)

        form = QFormLayout()
        follow_chrome_gap(form, self)
        form.setFieldGrowthPolicy(
            QFormLayout.FieldGrowthPolicy.ExpandingFieldsGrow)
        self._form = form

        self._sketch = QComboBox()
        self._sketch.setObjectName('revolveSketch')
        self._sketch.setToolTip(
            'The @part.sketch function this feature will revolve.')
        for option in list_sketches(self._base, self._part):
            label = option.name or option.token
            self._sketch.addItem(
                label, (option.token, option.lineno, option.name or option.token))
        sketch_label = QLabel('&Sketch')
        sketch_label.setBuddy(self._sketch)
        form.addRow(sketch_label, self._sketch)

        self._axis = QComboBox()
        self._axis.setObjectName('revolveAxis')
        self._axis.setToolTip(AXIS_TIP)
        for key, label in AXIS_OPTIONS:
            self._axis.addItem(label, key)
        axis_label = QLabel('&Axis')
        axis_label.setBuddy(self._axis)
        form.addRow(axis_label, self._axis)

        self._angle = QLineEdit()
        self._angle.setObjectName('revolveAngle')
        self._angle.setText(default_angle_text(self._angle_unit))
        self._angle.setPlaceholderText(f'Angle ({self._angle_unit})')
        if self._angle_unit in ('radian', 'rad'):
            cap = f'{default_angle_text(self._angle_unit)} {self._angle_unit}'
        else:
            cap = '360°'
        self._angle.setToolTip(
            f'Revolve angle in {self._angle_unit}. Greater than 0 and at most {cap}.')
        self._angle_label = QLabel(f'&Angle ({self._angle_unit})')
        self._angle_label.setBuddy(self._angle)
        form.addRow(self._angle_label, self._angle)

        self._dir2 = QCheckBox('Direction 2')
        self._dir2.setObjectName('revolveDirection2')
        self._dir2.setToolTip(ANGLE2_TIP)
        self._angle2 = QLineEdit()
        self._angle2.setObjectName('revolveAngle2')
        self._angle2.setText(default_angle2_text(self._angle_unit))
        self._angle2.setPlaceholderText(f'Angle 2 ({self._angle_unit})')
        self._angle2.setToolTip(ANGLE2_TIP)
        self._angle2.setEnabled(False)
        self._dir2.toggled.connect(self._on_dir2_toggled)
        form.addRow(self._dir2, self._angle2)

        self._thin_box = QCheckBox('Thin')
        self._thin_box.setObjectName('revolveThin')
        self._thin_box.setToolTip(THIN_TIP)
        self._thickness = QLineEdit()
        self._thickness.setObjectName('revolveThickness')
        self._thickness.setText(default_thickness_text(self._unit))
        self._thickness.setPlaceholderText(f'Thickness ({self._unit})')
        self._thickness.setToolTip(THIN_TIP)
        self._thickness.setEnabled(False)
        self._thin_box.toggled.connect(self._on_thin_toggled)
        form.addRow(self._thin_box, self._thickness)

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok
            | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        self._buttons = buttons
        self._ok = buttons.button(QDialogButtonBox.StandardButton.Ok)
        self._ok.setObjectName('revolveOk')
        self._cancel = buttons.button(QDialogButtonBox.StandardButton.Cancel)
        self._cancel.setObjectName('revolveCancel')

        if self._taken is not None:
            from kenforma.ui.feature_name_field import FeatureNameField
            self._name = FeatureNameField(
                self, form, buttons, self._taken, allow_blank=True)
            self._name.edit.textChanged.connect(self._on_fields_changed)

        root.addLayout(form)
        self._note = QLabel('')
        self._note.setObjectName('revolveNote')
        self._note.setWordWrap(True)
        # Repeats the Name note's sentence, which quotes the typed name.
        self._note.setTextFormat(Qt.TextFormat.PlainText)
        self._note.setMinimumHeight(36)
        self._note.setSizePolicy(
            QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Minimum)
        root.addWidget(self._note)
        root.addWidget(buttons)

        self._sketch.currentIndexChanged.connect(self._on_fields_changed)
        self._axis.currentIndexChanged.connect(self._on_fields_changed)
        self._angle.textChanged.connect(self._on_fields_changed)
        self._angle2.textChanged.connect(self._on_fields_changed)
        self._thickness.textChanged.connect(self._on_fields_changed)
        self._set_tab_order()
        self.setMinimumSize(_DIALOG_MIN_WIDTH, _DIALOG_MIN_HEIGHT)

    def _set_tab_order(self) -> None:
        QWidget.setTabOrder(self._sketch, self._axis)
        QWidget.setTabOrder(self._axis, self._angle)
        QWidget.setTabOrder(self._angle, self._dir2)
        QWidget.setTabOrder(self._dir2, self._angle2)
        QWidget.setTabOrder(self._angle2, self._thin_box)
        QWidget.setTabOrder(self._thin_box, self._thickness)
        previous = self._thickness
        if self._name is not None:
            QWidget.setTabOrder(previous, self._name.edit)
            previous = self._name.edit
        QWidget.setTabOrder(previous, self._ok)
        QWidget.setTabOrder(self._ok, self._cancel)

    def _on_dir2_toggled(self, checked: bool) -> None:
        self._angle2.setEnabled(bool(checked))
        self._on_fields_changed()

    def _on_thin_toggled(self, checked: bool) -> None:
        self._thickness.setEnabled(bool(checked))
        self._on_fields_changed()

    def _optional_number(self, text, *, positive: bool) -> Optional[float]:
        raw = str(text or '').strip()
        if not raw:
            return None
        value = _parse_user_number(raw, positive=positive)
        if value is None:
            return float('nan')
        return value

    def collect(self) -> RevolveSpec:
        token, lineno, shown = '', 0, ''
        data = self._sketch.currentData()
        if isinstance(data, tuple) and len(data) >= 2:
            token = str(data[0] or '')
            lineno = int(data[1] or 0)
            shown = str(data[2] if len(data) > 2 else token)
        direction2 = bool(self._dir2.isChecked())
        thin_on = bool(self._thin_box.isChecked())
        name = ''
        if self._name is not None:
            name = self._name.text().strip()
        return RevolveSpec(
            kind=self._kind,
            sketch_token=token,
            sketch_lineno=lineno,
            axis=str(self._axis.currentData() or AXIS_Z),
            angle=self._optional_number(self._angle.text(), positive=False),
            angle2=(
                self._optional_number(self._angle2.text(), positive=False)
                if direction2 else None),
            thin=(
                self._optional_number(self._thickness.text(), positive=False)
                if thin_on else None),
            direction2=direction2,
            thin_on=thin_on,
            name=name,
            length_unit=self._unit,
            angle_unit=self._angle_unit,
            sketch_name=shown,
        )

    def _on_fields_changed(self, *_args) -> None:
        self._refresh_preview()
        self._sync_apply()

    def _refresh_preview(self) -> None:
        try:
            spec = self.collect()
        except Exception:
            return
        caption = schematic_caption(spec)
        self._schematic.setText(caption)
        self._schematic.setToolTip(caption)

    def _name_problem(self) -> Optional[str]:
        if self._name is None:
            return None
        return self._name.problem()

    def _typed_field_check(self) -> Optional[RevolveCheck]:
        """Decimal-comma / non-numeric hints from the raw line edits."""
        angle_text = self._angle.text()
        comma = decimal_comma_message(angle_text)
        if comma:
            return RevolveCheck(Refusal(comma), FIELD_ANGLE)
        if self._dir2.isChecked():
            angle2_text = self._angle2.text()
            comma = decimal_comma_message(angle2_text)
            if comma:
                return RevolveCheck(Refusal(comma), FIELD_ANGLE2)
        if self._thin_box.isChecked():
            thin_text = self._thickness.text()
            comma = decimal_comma_message(thin_text)
            if comma:
                return RevolveCheck(Refusal(comma), FIELD_THIN)
        return None

    def _sync_apply(self) -> None:
        try:
            spec = self.collect()
        except Exception:
            if getattr(self, '_ok', None) is not None:
                self._ok.setEnabled(False)
            return
        typed = self._typed_field_check()
        checked = typed or validate_spec_with_field(
            spec, part=self._part, source=self._base)
        name_problem = self._name_problem()
        ok = checked is None and name_problem is None
        if getattr(self, '_ok', None) is not None:
            self._ok.setEnabled(ok)
        if name_problem:
            self.set_status(name_problem)
        elif checked is not None:
            self.set_status(checked.refusal.message)
        else:
            self.set_status('')

    def set_status(self, text: str) -> None:
        self._error = text or ''
        self._note.setText(self._error)
        self._note.setToolTip(
            f'<qt>{html.escape(self._error, quote=False)}</qt>'
            if self._error else '')
        self._ensure_note_height()

    def _ensure_note_height(self) -> None:
        if self._fitting_note:
            return
        self._fitting_note = True
        try:
            note = self._note
            if not note.text():
                note.setMinimumHeight(36)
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
            target_h = max(self.height(), hint.height(), _DIALOG_MIN_HEIGHT)
            if note.height() < max(note.minimumHeight(), needed):
                target_h = max(
                    target_h,
                    self.height() + (max(note.minimumHeight(), needed) - note.height()))
            if self.height() < target_h:
                self.resize(max(self.width(), hint.width()), target_h)
        finally:
            self._fitting_note = False

    def _focus_field(self, field: str) -> None:
        widget = {
            FIELD_SKETCH: self._sketch,
            FIELD_ANGLE: self._angle,
            FIELD_ANGLE2: self._angle2,
            FIELD_THIN: self._thickness,
            FIELD_NAME: None if self._name is None else self._name.edit,
        }.get(field)
        if widget is None:
            return
        widget.setFocus()
        select = getattr(widget, 'selectAll', None)
        if callable(select):
            select()

    def _live_source(self) -> str:
        if callable(self._source_get):
            return str(self._source_get() or '')
        if self._window is not None:
            return current_source(self._window)
        return self._base

    def commit(self) -> bool:
        """Validate and write one source edit. False leaves the buffer alone."""
        live = self._live_source()
        if live != self._base:
            self.set_status(_STALE_SOURCE)
            return False
        if self._name is not None and self._name.refuse():
            self.set_status(self._name.problem() or self._error)
            return False
        spec = self.collect()
        typed = self._typed_field_check()
        checked = typed or validate_spec_with_field(
            spec, part=self._part, source=self._base)
        if checked is not None:
            self.set_status(checked.refusal.message)
            self._focus_field(checked.field)
            if getattr(self, '_ok', None) is not None:
                self._ok.setEnabled(False)
            return False
        if callable(self._apply_edit):
            edit = apply_revolve(self._base, spec, part=self._part)
            if isinstance(edit, Refusal):
                self.set_status(str(edit))
                return False
            ok = self._apply_edit(edit)
            if ok is False:
                self.set_status(UNCHANGED)
                return False
            self._last_edit = edit
            self._committed = True
            self._error = ''
            self._note.setText('')
            return True
        if self._window is not None:
            edit = apply_revolve_to_window(self._window, spec)
            if isinstance(edit, Refusal):
                self.set_status(str(edit))
                return False
            self._last_edit = edit
            self._committed = True
            self._error = ''
            self._note.setText('')
            return True
        edit = apply_revolve(self._base, spec, part=self._part)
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


def open_revolve_dialog(window, *, kind: str = KIND_BOSS, exec_dialog: bool = True):
    """Palette entry: open the form bound to ``window``."""
    reason = revolve_disabled_reason(window)
    if reason:
        bar = getattr(window, '_statusbar', None)
        show = getattr(bar, 'show_error', None)
        if callable(show):
            show(reason)
        return None
    source = current_source(window)
    part = getattr(window, '_last_part', None)
    parent = None
    if _QT:
        from PyQt6.QtWidgets import QWidget
        if isinstance(window, QWidget):
            parent = window
    dialog = RevolveCreateDialog(
        parent=parent,
        kind=kind,
        source=source,
        part=part,
        window=window,
        source_get=lambda: current_source(window),
    )
    if window is not None:
        window._revolve_create_dialog = dialog
    if exec_dialog and _QT:
        dialog.exec()
    return dialog


__all__ = (
    'RevolveCreateDialog',
    'open_revolve_dialog',
)
