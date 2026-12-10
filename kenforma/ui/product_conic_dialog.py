"""
kenforma.ui.product_conic_dialog
================================
Ctrl+K Conic… and Parabola… forms on :class:`ClearDialogBase`. One
backend, two commands, no mode toggle (UXC ruling on l39_280).

Each point row is X / Y fields in the file's length unit, or, when the
row was seeded from a picked sketch point, that point's name and an
Unlink button ("Unlink from <point> and keep its coordinates as typed
values"; no mnemonic, the row label is its buddy). Live validation keeps OK off
with a plain note and moves focus to an empty or non-number field. A
dashed ghost of the curve rides on the sketch overlay's preview layer
while the form is open and is cleared when it closes. OK is the only
write (one undo step); Cancel / Esc write nothing.

Official typography: FontChange then ``QTimer.singleShot(0,
_fit_to_font)``; the note sits in a scroll area that shrinks so OK /
Cancel stay on screen while the note keeps heightForWidth.
"""

from __future__ import annotations

import html

from PyQt6.QtCore import QEvent, QRect, QTimer, Qt
from PyQt6.QtGui import QColor, QFontMetricsF, QPalette
from PyQt6.QtWidgets import (
    QApplication, QDoubleSpinBox, QFormLayout, QHBoxLayout, QLabel, QLayout,
    QLineEdit, QPushButton, QSizePolicy, QStyle, QToolTip, QVBoxLayout,
    QWidget,
)

from kenforma.ui.product_clear_dialog_base import ClearDialogBase, dialog_parent
from kenforma.ui._tip_fit import (
    _keep_tip_on_screen, _pack_tip_line, _wrap_wide_tokens,
)
from kenforma.ui._tip_fit import _tip_budget as _unlink_tip_budget
from kenforma.ui.tooltip_text import plain_tooltip
from kenforma.ui.product_conic import (
    CONIC_RHO_MAX,
    CONIC_RHO_MIN,
    EXTRA_PICKS_CONIC,
    EXTRA_PICKS_PARABOLA,
    OBJECT_NAME_CONIC,
    OBJECT_NAME_PARABOLA,
    OK_TOOLTIP_CONIC,
    OK_TOOLTIP_PARABOLA,
    PARABOLA_SIGN_HINT,
    RHO_DECIMALS,
    RHO_DEFAULT,
    RHO_STEP,
    RHO_TOOLTIP,
    TITLE_CONIC,
    TITLE_PARABOLA,
    _UNLINK_TIP,
    SeedPoint,
    apply_conic_to_window,
    apply_parabola_to_window,
    conic_defaults,
    conic_preview,
    format_length,
    length_unit,
    parabola_defaults,
    parabola_preview,
    parse_length,
    refuse_conic,
    refuse_parabola,
    rho_type,
    seed_points,
    sketch_disabled_reason,
    unit_label,
)


_NOTE_EMPTY_HEIGHT = 36
_NOTE_BUTTON_GAP = 10
_DIALOG_MIN_WIDTH = 420
_EDIT_MIN_WIDTH = 48
_TIP_P = 'margin-top:0px;margin-bottom:0px'


def _packed_unlink_tip(sentence: str, widget) -> str:
    """``sentence`` packed to the screen budget as a ``white-space:pre`` tip.

    The accessible name stays the one-line sentence. The hover tip is
    packed like #4304 so the first line cannot run off a 533 px screen
    at box 26 px / DPI 144 (UXC BM-1). Names are HTML-escaped (FU-1).
    """
    if not sentence:
        return ''
    width = _unlink_tip_budget(widget)
    if width <= 0:
        return plain_tooltip(sentence)
    metrics = QFontMetricsF(QToolTip.font(), widget)
    line = _wrap_wide_tokens(sentence, metrics, width)
    rows = _pack_tip_line(line, metrics, width)
    body = '<br>'.join(html.escape(r, quote=False) for r in rows)
    return f'<qt><p style="{_TIP_P};white-space:pre">{body}</p></qt>'


class _PointRow:
    """X / Y fields, or a picked point's name plus an Unlink button."""

    def __init__(self, title: str, unit: str, seed, on_change):
        self.title = title
        self.unit = unit
        self.widget = QWidget()
        outer = QVBoxLayout(self.widget)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(2)
        self._header = QWidget()
        head = QHBoxLayout(self._header)
        head.setContentsMargins(0, 0, 0, 0)
        self.x_header = QLabel('X')
        self.y_header = QLabel('Y')
        for header, axis in ((self.x_header, 'X'), (self.y_header, 'Y')):
            header.setAccessibleName(f'{title} {axis} heading')
            header.setAlignment(Qt.AlignmentFlag.AlignCenter)
            head.addWidget(header, 1)
        outer.addWidget(self._header)
        layout = QHBoxLayout()
        layout.setContentsMargins(0, 0, 0, 0)
        self.x = self._edit(f'{title} X ({unit_label(unit)})', 'X')
        self.y = self._edit(f'{title} Y ({unit_label(unit)})', 'Y')
        self.name = QLabel('')
        self.name.setAccessibleName(f'{title} point')
        self.clear = QPushButton('Unlink')
        _keep_tip_on_screen(self.clear)  # #4305 UXC FU-1: 2 px clip
        for widget in (self.x, self.y):
            layout.addWidget(widget, 1)
        layout.addWidget(self.name, 1)
        layout.addWidget(self.clear)
        outer.addLayout(layout)
        self.picked = seed if isinstance(seed, SeedPoint) and seed.ref else None
        uv = seed.uv if isinstance(seed, SeedPoint) else seed
        for edit, value in ((self.x, uv[0]), (self.y, uv[1])):
            edit.setText(format_length(value, unit))
            edit.textChanged.connect(on_change)
        self.label = None
        self._on_change = on_change
        self.clear.clicked.connect(self.use_typed)
        self._sync()

    def _edit(self, accessible: str, placeholder: str) -> QLineEdit:
        edit = QLineEdit()
        edit.setAccessibleName(accessible)
        edit.setPlaceholderText(placeholder)
        edit.setMinimumWidth(_EDIT_MIN_WIDTH)
        edit.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        return edit

    def _sync(self) -> None:
        picked = self.picked is not None
        self.x.setVisible(not picked)
        self.y.setVisible(not picked)
        self._header.setVisible(not picked)
        self.x_header.setVisible(not picked)
        self.y_header.setVisible(not picked)
        self.name.setVisible(picked)
        self.clear.setVisible(picked)
        self.name.setText(self.picked.name if picked else '')
        sentence = (
            _UNLINK_TIP.format(name=self.picked.name) if picked else '')
        self.clear.setAccessibleName(sentence)
        self.clear.setToolTip(_packed_unlink_tip(sentence, self.clear))
        if self.label is not None:
            self.label.setBuddy(self.clear if picked else self.x)

    def bind_label(self, label: QLabel) -> None:
        self.label = label
        self._sync()

    def use_typed(self) -> None:
        """Drop the pick; the fields keep its coordinates."""
        if self.picked is None:
            return
        dialog = self.widget.window()
        width = int(dialog.width()) if dialog is not None else 0
        for edit, value in ((self.x, self.picked.uv[0]), (self.y, self.picked.uv[1])):
            edit.blockSignals(True)
            edit.setText(format_length(value, self.unit))
            edit.blockSignals(False)
        self.picked = None
        self._sync()
        self.x.setFocus()
        self._on_change()
        pin = getattr(dialog, '_pin_frame_width', None)
        if callable(pin) and width:
            pin(width)
        # Hiding the focused Unlink lets Qt move focus on after this
        # returns; ask again once that settles (UXC #4305 FU-3).
        QTimer.singleShot(0, self._focus_x)

    def _focus_x(self) -> None:
        try:
            if self.picked is None and self.x.isVisible():
                self.x.setFocus(Qt.FocusReason.OtherFocusReason)
                # Typing replaces the value, as Tab into a field does
                # (UXC #4309 FU-1).
                self.x.selectAll()
        except RuntimeError:  # the dialog closed before the timer ran
            pass

    def edits(self) -> tuple:
        return () if self.picked is not None else (self.x, self.y)

    def value(self):
        """``((ref, uv), '', None)`` or ``(None, note, edit)``."""
        if self.picked is not None:
            return (self.picked.ref, tuple(self.picked.uv)), '', None
        uv = []
        for edit, axis in ((self.x, 'X'), (self.y, 'Y')):
            si, note = parse_length(edit.text(), f'{self.title} {axis}', self.unit)
            if note:
                return None, note, edit
            uv.append(si)
        return ('', tuple(uv)), '', None


class ShapeDialog(ClearDialogBase):
    """Shared Conic… / Parabola… form. ``kind`` is 'conic' or 'parabola'."""

    def __init__(self, parent=None, *, window, kind: str):
        super().__init__(parent)
        self.setModal(True)
        self._window = window
        self._kind = kind
        self._fitting = False
        self._fitting_note = False
        self._keeping_frame = False
        self._chrome_pinned = False
        self._error = ''
        self._unit = length_unit(window)
        conic = kind == 'conic'
        self._object_name = OBJECT_NAME_CONIC if conic else OBJECT_NAME_PARABOLA
        self._title = TITLE_CONIC if conic else TITLE_PARABOLA
        self.setObjectName(self._object_name)
        self.setWindowTitle(self._title)
        self.setMinimumWidth(_DIALOG_MIN_WIDTH)
        root, form = self._root_layout(), QFormLayout()
        form.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.ExpandingFieldsGrow)
        suffix = f' ({unit_label(self._unit)})'
        seeds = seed_points(window)
        self._rho = None
        self._rho_type = None
        self._sign_hint = None
        self._sign_holder = None
        self._distances = ()
        if conic:
            start, end, apex, extra = conic_defaults(seeds, self._unit)
            self._extra_note = EXTRA_PICKS_CONIC if extra else ''
            self._rows = (
                _PointRow('Start', self._unit, start, self._refresh_validity),
                _PointRow('End', self._unit, end, self._refresh_validity),
                _PointRow('Apex', self._unit, apex, self._refresh_validity),
            )
            for row, mnemonic in zip(self._rows, 'SEA'):
                label = self._buddy(row.title + suffix, row.x, mnemonic)
                row.bind_label(label)
                form.addRow(label, row.widget)
            self._rho = QDoubleSpinBox()
            self._rho.setAccessibleName('Rho')
            self._rho.setRange(CONIC_RHO_MIN, CONIC_RHO_MAX)
            self._rho.setSingleStep(RHO_STEP)
            self._rho.setDecimals(RHO_DECIMALS)
            self._rho.setValue(RHO_DEFAULT)
            self._rho.setToolTip(RHO_TOOLTIP)
            self._rho_type = QLabel(rho_type(RHO_DEFAULT))
            self._rho_type.setAccessibleName('Conic type')
            holder = QWidget()
            line = QHBoxLayout(holder)
            line.setContentsMargins(0, 0, 0, 0)
            line.addWidget(self._rho, 1)
            line.addWidget(self._rho_type, 1)
            form.addRow(self._buddy('Rho', self._rho, 'R'), holder)
            self._rho.valueChanged.connect(self._refresh_validity)
        else:
            focus, vertex, start_u, end_u, extra = parabola_defaults(seeds, self._unit)
            self._extra_note = EXTRA_PICKS_PARABOLA if extra else ''
            self._rows = (
                _PointRow('Focus', self._unit, focus, self._refresh_validity),
                _PointRow('Vertex', self._unit, vertex, self._refresh_validity),
            )
            for row, mnemonic in zip(self._rows, 'FV'):
                label = self._buddy(row.title + suffix, row.x, mnemonic)
                row.bind_label(label)
                form.addRow(label, row.widget)
            distances = []
            for title, value, mnemonic in (
                    ('Start distance from axis', start_u, 'S'),
                    ('End distance from axis', end_u, 'E')):
                edit = QLineEdit(format_length(value, self._unit))
                edit.setAccessibleName(title + suffix)
                edit.setMinimumWidth(_EDIT_MIN_WIDTH)
                edit.setSizePolicy(
                    QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
                edit.setProperty('kenforma_field', title)
                edit.textChanged.connect(self._refresh_validity)
                form.addRow(self._buddy(title + suffix, edit, mnemonic), edit)
                distances.append(edit)
            self._distances = tuple(distances)
            self._sign_hint = QLabel(PARABOLA_SIGN_HINT)
            self._sign_hint.setWordWrap(True)
            self._sign_hint.setAccessibleName('Distance sign')
            policy = QSizePolicy(
                QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Minimum)
            policy.setHeightForWidth(True)
            self._sign_hint.setSizePolicy(policy)
            self._sign_holder = QWidget()
            sign_col = QVBoxLayout(self._sign_holder)
            sign_col.setContentsMargins(0, 0, 0, 0)
            sign_col.addWidget(self._sign_hint)
        root.addLayout(form)
        self._form = form
        if self._sign_holder is not None:
            root.addWidget(self._sign_holder)
        self._install_note(
            root, name=self._object_name + 'Note',
            accessible=self._title.rstrip('…') + ' status',
            scroll=True, selectable=True)
        root.addSpacing(_NOTE_BUTTON_GAP)
        self._install_buttons(
            root, ok_tooltip=OK_TOOLTIP_CONIC if conic else OK_TOOLTIP_PARABOLA)
        self._remember_empty_min_height()
        self._apply_chrome()
        self._spec = None
        self._refresh_validity()
        self._transparent_note_scroll()

    def _buddy(self, label: str, widget, mnemonic: str) -> QLabel:
        at = label.index(mnemonic)
        named = QLabel(label[:at] + '&' + label[at:])
        named.setBuddy(widget)
        return named

    @property
    def _edits(self) -> tuple:
        out = []
        for row in self._rows:
            out.extend((row.x, row.y))
        return tuple(out) + tuple(self._distances)

    def _body_widgets(self) -> tuple:
        out = [row.widget for row in self._rows] + list(self._distances)
        if self._rho is not None:
            out.append(self._rho)
        if self._sign_hint is not None:
            out.append(self._sign_hint)
        return tuple(out)

    # ── live validation and ghost preview ─────────────────────────────────

    def _read(self):
        """``(spec, note, edit)``; ``spec`` None while refused."""
        points = []
        for row in self._rows:
            point, note, edit = row.value()
            if note:
                return None, note, edit
            points.append(point)
        if self._kind == 'conic':
            rho = float(self._rho.value())
            start, end, apex = points
            refused = refuse_conic(start[1], end[1], apex[1], rho)
            if refused is not None:
                return None, str(refused), None
            return (start, end, apex, rho), '', None
        values = []
        for edit in self._distances:
            si, note = parse_length(
                edit.text(), str(edit.property('kenforma_field')), self._unit)
            if note:
                return None, note, edit
            values.append(si)
        focus, vertex = points
        refused = refuse_parabola(focus[1], vertex[1], values[0], values[1])
        if refused is not None:
            return None, str(refused), None
        return (focus, vertex, values[0], values[1]), '', None

    def _refresh_validity(self, *_args) -> None:
        spec, note, edit = self._read()
        self._spec = spec
        if self._rho_type is not None:
            self._rho_type.setText(rho_type(self._rho.value()))
        if note:
            self.set_status(note)
            if edit is not None and self.isVisible():
                focused = self.focusWidget()
                if focused is not edit and not self._field_refused(focused):
                    edit.setFocus()
        elif self._extra_note:
            self.set_status(self._extra_note, informational=True)
        else:
            self.set_status('', informational=True)
        if getattr(self, '_ok', None) is not None:
            self._ok.setEnabled(spec is not None)
        self._show_preview(spec)
        if (self.isVisible() and not self._fitting
                and not self._fitting_note and not self._keeping_frame):
            self._reassert_min_width()
            self._stack_labels_if_narrow()
            self._ensure_sign_hint_height()
            self._ensure_note_height()

    def _field_refused(self, widget) -> bool:
        if not isinstance(widget, QLineEdit) or widget not in self._edits:
            return False
        field = widget.property('kenforma_field') or widget.accessibleName()
        _value, note = parse_length(widget.text(), str(field), self._unit)
        return bool(note)

    def _overlay(self):
        viewport = getattr(self._window, '_viewport', None)
        getter = getattr(viewport, '_sketch_overlay', None)
        return getter() if callable(getter) else None

    def _show_preview(self, spec) -> None:
        overlay = self._overlay()
        setter = getattr(overlay, 'set_offset_preview', None)
        if not callable(setter):
            return
        if spec is None:
            setter(())
        elif self._kind == 'conic':
            start, end, apex, rho = spec
            setter(conic_preview(start[1], end[1], apex[1], rho))
        else:
            focus, vertex, start_u, end_u = spec
            setter(parabola_preview(focus[1], vertex[1], start_u, end_u))

    # ── ClearDialogBase ───────────────────────────────────────────────────

    def _selection(self):
        spec, _note, _edit = self._read()
        return spec

    def _apply(self, spec):
        if spec is None:
            _spec, note, _edit = self._read()
            from kenforma.ui.picking import Refusal
            return Refusal(note or 'Fill in every field.')
        if self._kind == 'conic':
            return apply_conic_to_window(self._window, spec)
        return apply_parabola_to_window(self._window, spec)

    def done(self, result: int) -> None:
        self._show_preview(None)
        super().done(result)

    def set_status(self, text: str, *, informational: bool = False) -> None:
        clean = text or ''
        super().set_status(clean, informational=informational)
        self._error = '' if informational else clean
        note = getattr(self, '_note', None)
        if note is not None:
            note.setToolTip(clean)
        if self.isVisible():
            self._keep_frame_on_screen()

    # ── typography / on-screen (Path Mate pattern) ────────────────────────

    def _capped_min_width(self) -> int:
        screen = self.screen()
        if screen is None:
            return _DIALOG_MIN_WIDTH
        available = int(screen.availableGeometry().width())
        return min(_DIALOG_MIN_WIDTH, max(available, 1))

    def _reassert_min_width(self) -> None:
        """Hold the 420 px floor after ClearDialogBase zeroes it."""
        if getattr(self, '_pinning_floor', False):
            return
        self._pinning_floor = True
        try:
            floor = self._capped_min_width()
            pinned = int(getattr(self, '_pinned_width', 0) or 0)
            floor = max(floor, pinned)
            if int(self.minimumWidth()) != floor:
                self.setMinimumWidth(floor)
            if int(self.width()) < floor:
                self.resize(floor, max(int(self.height()), 1))
            elif pinned and int(self.width()) != pinned:
                self.resize(pinned, max(int(self.height()), 1))
        finally:
            self._pinning_floor = False

    def _pin_frame_width(self, width: int) -> None:
        """Keep Unlink from growing or shrinking the frame."""
        floor = self._capped_min_width()
        target = max(int(width), floor)
        self._pinned_width = target
        root = self.layout()
        if root is not None:
            root.setSizeConstraint(QLayout.SizeConstraint.SetNoConstraint)
        self.setMinimumWidth(target)
        if int(self.width()) != target:
            self.resize(target, max(int(self.height()), 1))

    def _transparent_note_scroll(self) -> None:
        """Reserved note scroller keeps height, without a Base fill."""
        scroll = getattr(self, '_note_scroll', None)
        if scroll is None:
            return
        transparent = QColor(0, 0, 0, 0)
        widgets = [scroll]
        view = scroll.viewport()
        if view is not None:
            widgets.append(view)
        for widget in widgets:
            pal = widget.palette()
            pal.setColor(QPalette.ColorRole.Base, transparent)
            pal.setColor(QPalette.ColorRole.Window, transparent)
            widget.setPalette(pal)
            widget.setAutoFillBackground(False)
        scroll.setStyleSheet(
            'QScrollArea { background: transparent; border: none; }')
        if view is not None:
            view.setStyleSheet('background: transparent;')

    def _apply_chrome(self) -> None:
        super()._apply_chrome()
        self._transparent_note_scroll()

    def _ensure_sign_hint_height(self) -> None:
        hint = getattr(self, '_sign_hint', None)
        if hint is None or not hint.isVisible():
            return
        span = max(int(hint.width()), int(self._contents_width()), 1)
        needed = int(hint.heightForWidth(span) or 0)
        if needed <= 0:
            needed = int(hint.sizeHint().height())
        if needed > 0:
            hint.setMinimumHeight(needed)
            hint.setMaximumHeight(16777215)
            holder = getattr(self, '_sign_holder', None)
            if holder is not None:
                holder.setMinimumHeight(needed)
            layout = self.layout()
            if layout is not None:
                layout.activate()

    def _reset_wrap_metrics(self) -> None:
        """Drop leftover wrap floors so a later 13 px pass can remeasure."""
        form = getattr(self, '_form', None)
        if form is not None:
            form.setRowWrapPolicy(QFormLayout.RowWrapPolicy.DontWrapRows)
        hint = getattr(self, '_sign_hint', None)
        if hint is not None:
            self._invalidate_wrapped_label_metrics(hint)
        holder = getattr(self, '_sign_holder', None)
        if holder is not None:
            holder.setMinimumHeight(0)

    def _unstack_form_rows(self) -> None:
        """Put stacked labels back beside their fields."""
        form = getattr(self, '_form', None)
        if form is None:
            return
        for row in range(form.rowCount() - 1, -1, -1):
            spanning = form.itemAt(row, QFormLayout.ItemRole.SpanningRole)
            field_item = form.itemAt(row, QFormLayout.ItemRole.FieldRole)
            item = spanning if spanning is not None else field_item
            container = item.widget() if item is not None else None
            if container is None:
                continue
            column = container.layout()
            if column is None or column.count() < 2:
                continue
            label = column.itemAt(0).widget()
            field = column.itemAt(1).widget()
            if not isinstance(label, QLabel) or field is None:
                continue
            if not bool(field.property('conic_stacked')):
                continue
            shown = (not label.isHidden(), not field.isHidden())
            form.takeRow(row)
            label.setParent(None)
            field.setParent(None)
            label.setWordWrap(False)
            label.setMinimumHeight(0)
            label.setMaximumHeight(16777215)
            field.setProperty('conic_stacked', False)
            form.insertRow(row, label, field)
            # Reparenting hides; Qt's re-show is queued, so the same-call
            # measure (adjustSize / _grow_to_contents) would skip the row.
            label.setVisible(shown[0])
            field.setVisible(shown[1])
            container.hide()
            container.deleteLater()

    def _fit_width_to_font(self) -> None:
        """Set width to unwrapped-if-it-fits, else the screen cap, never below the floor."""
        form = getattr(self, '_form', None)
        floor = self._capped_min_width()
        max_w = int(self._max_available_width())
        needed = floor
        if form is not None:
            needed = int(self._needed_unwrapped_width(form)) + int(
                self._dialog_pad())
        target = max(floor, min(max(needed, 1), max_w))
        self.setMinimumWidth(floor)
        if int(self.width()) != target:
            self.resize(target, max(int(self.height()), 1))

    def _prefer_unwrapped_width(self) -> None:
        form = getattr(self, '_form', None)
        if form is not None:
            form.setRowWrapPolicy(QFormLayout.RowWrapPolicy.DontWrapRows)
        self._fit_width_to_font()

    def _stack_labels_if_narrow(self) -> None:
        """At a width that cannot hold a row side-by-side, stack that row."""
        form = getattr(self, '_form', None)
        if form is None or getattr(self, '_stacking_labels', False):
            return
        self._stacking_labels = True
        try:
            inner = max(int(self.width()) - int(self._dialog_pad()), 1)
            spacing = form.horizontalSpacing()
            if spacing < 0:
                spacing = 6
            for row in range(form.rowCount() - 1, -1, -1):
                label_item = form.itemAt(row, QFormLayout.ItemRole.LabelRole)
                field_item = form.itemAt(row, QFormLayout.ItemRole.FieldRole)
                label = label_item.widget() if label_item is not None else None
                field = field_item.widget() if field_item is not None else None
                if not isinstance(label, QLabel) or field is None:
                    continue
                if bool(field.property('conic_stacked')):
                    span = max(inner, 1)
                    hfw = int(label.heightForWidth(span) or 0)
                    if hfw > 0:
                        label.setMinimumHeight(hfw)
                    continue
                need = (int(label.sizeHint().width()) + int(spacing)
                        + int(field.sizeHint().width()))
                if need <= inner:
                    label.setWordWrap(False)
                    label.setMinimumHeight(0)
                    continue
                self._stack_form_row(form, row, label, field)
            self._ensure_sign_hint_height()
            if not self._fitting and not getattr(self, '_relayouting', False):
                self._grow_to_contents()
        finally:
            self._stacking_labels = False

    def _stack_form_row(self, form, row: int, label: QLabel, field) -> None:
        """Replace a side-by-side form row with label above field."""
        shown = (not label.isHidden(), not field.isHidden())
        form.takeRow(row)
        label.setWordWrap(True)
        policy = QSizePolicy(
            QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Minimum)
        policy.setHeightForWidth(True)
        label.setSizePolicy(policy)
        container = QWidget()
        column = QVBoxLayout(container)
        column.setContentsMargins(0, 0, 0, 0)
        column.setSpacing(6)
        span = max(int(self.width()) - int(self._dialog_pad()), 1)
        hfw = int(label.heightForWidth(span) or label.sizeHint().height() or 0)
        if hfw > 0:
            label.setMinimumHeight(hfw)
        field_h = max(int(field.sizeHint().height()), int(field.minimumHeight()), 1)
        container.setMinimumHeight(hfw + field_h + 6)
        column.addWidget(label)
        column.addWidget(field)
        field.setProperty('conic_stacked', True)
        form.insertRow(row, container)
        # Show now, not on Qt's queued re-show, so this pass measures it.
        label.setVisible(shown[0])
        field.setVisible(shown[1])
        container.setVisible(True)

    def _grow_to_contents(self) -> None:
        layout = self.layout()
        if layout is None or getattr(self, '_growing_contents', False):
            return
        self._growing_contents = True
        try:
            self._grow_to_contents_body(layout)
        finally:
            self._growing_contents = False

    def _grow_to_contents_body(self, layout) -> None:
        layout.invalidate()
        layout.activate()
        need_h = int(layout.totalMinimumSize().height())
        if layout.hasHeightForWidth():
            need_h = max(need_h, int(layout.heightForWidth(max(int(self.width()), 1))))
        need_h = max(need_h, int(layout.sizeHint().height()))
        box = getattr(self, '_buttons', None)
        # Inner widgets below the fold of a body scroller must not force
        # a grow that then gets capped back into overlap.
        if box is not None and getattr(self, '_body_scroll', None) is None:
            box_top = int(box.mapTo(self, box.rect().topLeft()).y())
            for widget in self._body_widgets():
                if not widget.isVisible():
                    continue
                bottom = int(widget.mapTo(self, widget.rect().bottomLeft()).y())
                if bottom >= box_top:
                    need_h = max(need_h, int(self.height()) + (
                        bottom - box_top + _NOTE_BUTTON_GAP + 1))
        cap = need_h
        screen = self.screen()
        if screen is not None:
            available = screen.availableGeometry()
            chrome = max(0, int(self.frameGeometry().height()) - int(self.height()))
            cap = max(1, int(available.height()) - chrome)
        width = max(int(self.width()), self._capped_min_width())
        if getattr(self, '_pinned_width', 0):
            width = int(self._pinned_width)
        if need_h > cap:
            self._ensure_body_scrolled()
            target = cap
        else:
            target = min(max(int(self.height()), need_h, 1), cap)
        if int(self.height()) != target or int(self.width()) != width:
            self.resize(width, target)

    def _pinned_chrome_widgets(self) -> tuple:
        out = []
        holder = getattr(self, '_sign_holder', None)
        if holder is not None:
            out.append(holder)
        note = getattr(self, '_note_scroll', None)
        if note is not None:
            out.append(note)
        return tuple(out)

    def _pin_chrome_above_buttons(self) -> None:
        """Keep the sign hint, note, and OK/Cancel on screen; scroll fields."""
        scroll = getattr(self, '_body_scroll', None)
        body = getattr(self, '_body', None)
        buttons = self._button_box()
        root = self.layout()
        if scroll is None or buttons is None or root is None:
            return
        pinned = self._pinned_chrome_widgets()
        if body is not None:
            layout = body.layout()
            for widget in pinned:
                if widget.parent() is body or body.isAncestorOf(widget):
                    if layout is not None:
                        layout.removeWidget(widget)
                    widget.setParent(self)
                    widget.show()
        while root.count():
            root.takeAt(0)
        root.addWidget(scroll, 1)
        for widget in pinned:
            widget.setParent(self)
            widget.show()
            root.addWidget(widget, 0)
        if buttons.parent() is not self:
            buttons.setParent(self)
        buttons.show()
        root.addWidget(buttons, 0)
        self._chrome_pinned = True

    def _restore_chrome_into_body(self) -> None:
        if not getattr(self, '_chrome_pinned', False):
            return
        self._chrome_pinned = False
        body = getattr(self, '_body', None)
        layout = body.layout() if body is not None else None
        if layout is None:
            return
        for widget in self._pinned_chrome_widgets():
            if body.isAncestorOf(widget):
                continue
            widget.setParent(body)
            layout.addWidget(widget)
            widget.show()

    def _pinned_chrome_height(self) -> int:
        extra = 0
        n = 0
        for widget in self._pinned_chrome_widgets():
            if not widget.isVisible() or int(widget.maximumHeight()) == 0:
                continue
            extra += max(
                int(widget.minimumHeight()),
                int(widget.sizeHint().height()),
                int(widget.height()) if int(widget.height()) > 1 else 0)
            n += 1
        root = self.layout()
        extra += int(root.spacing()) * n if root is not None else 8 * n
        return extra

    def _shrink_body_scroll_for_pinned_chrome(self) -> None:
        """Leave room for the pinned hint, note, and button box."""
        scroll = getattr(self, '_body_scroll', None)
        buttons = self._button_box()
        root = self.layout()
        if scroll is None or buttons is None or root is None:
            return
        _max_w, max_h = self._available_client_size()
        margins = root.contentsMargins()
        n = 1 + len(self._pinned_chrome_widgets())  # plus the button box
        pad_h = (int(margins.top()) + int(margins.bottom())
                 + int(root.spacing()) * n)
        btn_h = max(int(buttons.sizeHint().height()), int(buttons.height()), 1)
        extra = 0
        for widget in self._pinned_chrome_widgets():
            if int(widget.maximumHeight()) == 0:
                continue
            extra += max(
                int(widget.minimumHeight()),
                int(widget.sizeHint().height()),
                int(widget.height()) if int(widget.height()) > 1 else 0)
        leftover = max(48, int(max_h) - btn_h - pad_h - extra)
        scroll.setMinimumHeight(leftover)
        scroll.setMaximumHeight(leftover)
        self.setMaximumHeight(max_h)
        if int(self.height()) > max_h:
            self.resize(max(int(self.width()), self._capped_min_width()), max_h)
        if root is not None:
            root.activate()

    def _scroll_body(self) -> None:
        super()._scroll_body()
        self._pin_chrome_above_buttons()

    def _unscroll_body(self) -> None:
        self._restore_chrome_into_body()
        super()._unscroll_body()

    def _fill_scrolled_frame_body(self, max_w: int, max_h: int) -> None:
        super()._fill_scrolled_frame_body(max_w, max_h)
        self._pin_chrome_above_buttons()
        self._ensure_sign_hint_height()
        self._shrink_body_scroll_for_pinned_chrome()
        self._reassert_min_width()

    def _scrolled_frame_min_height(self) -> int:
        if getattr(self, '_body_scroll', None) is None:
            return super()._scrolled_frame_min_height()
        scroll = self._body_scroll
        buttons = self._button_box()
        root = self.layout()
        pad_h = 0
        if root is not None:
            margins = root.contentsMargins()
            n = 1 + len(self._pinned_chrome_widgets())
            pad_h = (int(margins.top()) + int(margins.bottom())
                     + int(root.spacing()) * n)
        btn_h = int(buttons.sizeHint().height()) if buttons is not None else 0
        floor = (int(scroll.minimumHeight()) + btn_h + pad_h
                 + self._pinned_chrome_height())
        _max_w, max_h = self._available_client_size()
        return min(max(floor, 1), int(max_h))

    def _clear_button_overlap(self) -> None:
        box = getattr(self, '_buttons', None)
        if box is None or getattr(self, '_clearing_overlap', False):
            return
        self._clearing_overlap = True
        try:
            root = self.layout()
            if root is not None:
                root.setSizeConstraint(QLayout.SizeConstraint.SetNoConstraint)
            body_scroll = getattr(self, '_body_scroll', None)
            if body_scroll is not None:
                self._shrink_body_scroll_for_pinned_chrome()
                if root is not None:
                    root.activate()
                return
            for _ in range(4):
                extra = 0
                box_r = QRect(box.mapTo(self, box.rect().topLeft()), box.size())
                widgets = list(self._body_widgets())
                scroll = getattr(self, '_note_scroll', None)
                if scroll is not None and int(scroll.height()) > 1:
                    widgets.append(scroll)
                for widget in widgets:
                    if widget is None or not widget.isVisible():
                        continue
                    r = QRect(widget.mapTo(self, widget.rect().topLeft()),
                              widget.size())
                    inter = box_r.intersected(r)
                    if not inter.isEmpty():
                        extra = max(extra, int(inter.height()) + _NOTE_BUTTON_GAP)
                if extra <= 0:
                    break
                cap = int(self.height()) + extra
                screen = self.screen()
                if screen is not None:
                    available = screen.availableGeometry()
                    chrome = max(
                        0, int(self.frameGeometry().height()) - int(self.height()))
                    cap = min(cap, max(1, int(available.height()) - chrome))
                if cap <= int(self.height()):
                    break
                self.resize(max(int(self.width()), self._capped_min_width()), cap)
                if root is not None:
                    root.activate()
        finally:
            self._clearing_overlap = False

    def _relayout_for_font(self, *, from_resize: bool = False) -> None:
        held = getattr(self, '_held_across_font', None) or self._held_focus()
        super()._relayout_for_font(from_resize=from_resize)
        form = getattr(self, '_form', None)
        if form is not None:
            try:
                form.setRowWrapPolicy(QFormLayout.RowWrapPolicy.DontWrapRows)
            except RuntimeError:
                pass
        self._reassert_min_width()
        self._transparent_note_scroll()
        self._restore_focus(held)

    def changeEvent(self, event):  # noqa: N802
        kind = None if event is None else event.type()
        if kind == QEvent.Type.FontChange:
            # Before super(): ClearDialogBase.changeEvent snapshots, then
            # relayouts (unscroll / clearFocus). Keep the stash for the
            # posted fit; StyleChange must not drop it.
            self._font_fit_pending = True
        super().changeEvent(event)
        if kind == QEvent.Type.FontChange:
            QTimer.singleShot(0, self._fit_to_font)

    def showEvent(self, event) -> None:  # noqa: N802
        super().showEvent(event)
        self._reassert_min_width()
        self._stack_labels_if_narrow()
        self._transparent_note_scroll()
        self._fit_to_font()
        self._clear_button_overlap()

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        if (self.isVisible() and not getattr(self, '_pinning_floor', False)
                and not self._fitting and not self._keeping_frame
                and not getattr(self, '_relayouting', False)
                and not getattr(self, '_growing_contents', False)
                and self._font_is_above_13px()):
            self._ensure_sign_hint_height()
            self._ensure_note_height()

    def _internal_resize(self) -> bool:
        # _grow_to_contents is the dialog's own fit, not a user width:
        # recording it pinned a fresh 26 px Parabola at the screen cap
        # (DPI 120 offscreen: 636 vs live 426, #4479 UI FU MED).
        return (super()._internal_resize()
                or bool(getattr(self, '_growing_contents', False)))

    def _client_cap(self) -> tuple[int, int]:
        max_w, max_h = self._available_client_size()
        return max(1, int(max_w)), max(1, int(max_h))

    def _layout_min_height(self) -> int:
        layout = self.layout()
        if layout is None:
            return int(self.height())
        layout.activate()
        needed = int(layout.totalMinimumSize().height())
        if layout.hasHeightForWidth():
            needed = max(needed, int(layout.heightForWidth(max(int(self.width()), 1))))
        return max(needed, int(layout.sizeHint().height()), 1)

    def _ensure_body_scrolled(self) -> None:
        """Pin OK/Cancel (and the sign hint / note) and scroll the fields."""
        if getattr(self, '_body_scroll', None) is None:
            self._scroll_body()
        else:
            self._pin_chrome_above_buttons()
        scroll = getattr(self, '_body_scroll', None)
        if scroll is not None and self.isVisible():
            scroll.show()
        self._transparent_note_scroll()
        self._ensure_sign_hint_height()
        self._shrink_body_scroll_for_pinned_chrome()

    def _keep_frame_on_screen(self) -> None:
        """Move the frame inside the screen; scroll the body rather than overlap."""
        if self._keeping_frame:
            return
        screen = self.screen()
        if screen is None:
            return
        self._keeping_frame = True
        try:
            available = screen.availableGeometry()
            max_w, max_h = self._client_cap()
            needed = self._layout_min_height()
            if needed > max_h or getattr(self, '_body_scroll', None) is not None:
                self._ensure_body_scrolled()
                self._fill_scrolled_frame(max_w, max_h)
            else:
                self.setMaximumHeight(max_h)
                frame = self.frameGeometry()
                overflow = int(frame.height()) - int(available.height())
                if overflow > 0:
                    self.resize(int(self.width()), max(1, int(self.height()) - overflow))
            frame = self.frameGeometry()
            dx = min(0, available.right() - frame.right())
            dy = min(0, available.bottom() - frame.bottom())
            dx = max(dx, available.left() - frame.left())
            dy = max(dy, available.top() - frame.top())
            if dx or dy:
                self.move(self.x() + dx, self.y() + dy)
            self._reassert_min_width()
        finally:
            self._keeping_frame = False

    def _fit_to_font(self) -> None:
        if not self.isVisible() or self._fitting:
            return
        self._fitting = True
        posted = getattr(self, '_font_fit_pending', False)
        self._font_fit_pending = False
        held = getattr(self, '_held_across_font', None)
        self._held_across_font = None
        if held is None and not posted:
            # A posted font fit never re-snapshots: by now the relayout
            # has moved focus (to the first Unlink), and holding that
            # would make Space unlink a row (#4327 UXC MED).
            held = self._held_focus()
        try:
            self._pinned_width = 0
            self.setMaximumHeight(16777215)
            self.setMaximumWidth(16777215)
            root = self.layout()
            if root is not None:
                root.setSizeConstraint(QLayout.SizeConstraint.SetNoConstraint)
            self._unstack_form_rows()
            self._reset_wrap_metrics()
            self._note.setMinimumHeight(_NOTE_EMPTY_HEIGHT)
            self._note.setMaximumHeight(16777215)
            self._note_scroll.setMinimumHeight(_NOTE_EMPTY_HEIGHT)
            self._note_scroll.setMaximumHeight(16777215)
            floor = self._capped_min_width()
            self.setMinimumWidth(floor)
            if root is not None:
                root.invalidate()
                root.activate()
            for widget in self.findChildren(QWidget):
                widget.ensurePolished()
                widget.updateGeometry()
            for row in self._rows:
                row._sync()
            above = self._font_is_above_13px()
            if not above and getattr(self, '_home_locked', False):
                if getattr(self, '_body_scroll', None) is not None:
                    self._unscroll_body()
                    root = self.layout()
                home = getattr(self, '_home_geom', None) or (floor, int(self.height()))
                if root is not None:
                    root.setSizeConstraint(QLayout.SizeConstraint.SetNoConstraint)
                self.setMinimumHeight(0)
                self.setMaximumHeight(16777215)
                # A user width (resize() or a drag) holds at the 13 px
                # home too, screen-capped (#4424 UXC MED).
                user = int(getattr(self, '_user_width', 0) or 0)
                width = max(int(home[0]), floor)
                if user > 0:
                    width = max(min(user, int(self._max_available_width())),
                                floor)
                self.resize(width, max(int(home[1]), 1))
                self._reassert_min_width()
                return
            self.adjustSize()
            max_w = int(self._max_available_width())
            fit_width = min(max(int(self.width()), floor), max_w)
            # adjustSize() takes the preferred width; a user width holds
            # across a font refit, as on Path Mate and the 12 Clear
            # dialogs (#4424 UXC MED).
            user = int(getattr(self, '_user_width', 0) or 0)
            width = min(max(user, floor), max_w) if user > 0 else fit_width
            if int(self.width()) != width:
                self.resize(width, max(int(self.height()), 1))
            self._stack_labels_if_narrow()
            if user > 0 and root is not None:
                # A user width never clips the form: the layout minimum
                # (after any label stacking) still floors it.
                root.activate()
                need = min(int(self.minimumSizeHint().width()), max_w)
                if int(self.width()) < need:
                    self.resize(need, max(int(self.height()), 1))
            self._ensure_sign_hint_height()
            self._grow_to_contents()
            self._ensure_note_height()
            self._keep_frame_on_screen()
            self._clear_button_overlap()
            self._reassert_min_width()
            if not above:
                self._home_geom = (
                    max(int(self.width()), floor), max(int(self.height()), 1))
                self._home_locked = True
        finally:
            self._fitting = False
            self._restore_focus(held)

    def _held_focus(self):
        """(widget, start, length, cursor) for the focused child, or None.

        super() walks a QAbstractSpinBox inner line edit (Conic Rho) and
        skips push buttons. Any other focused child (a row's Unlink, OK,
        Cancel) is held for focus only, so a keyboard user keeps it across
        a live font change and Space still does what it did before
        (UXC #4312 FU-3, #4327 UXC MED).
        """
        held = super()._held_focus()
        if held is not None:
            return held
        widget = self.focusWidget()
        if widget is None or not self.isAncestorOf(widget):
            return None
        return (widget, None, 0, None)

    def _restore_focus(self, held) -> None:
        """A refit does not move focus (UXC #4312 FU-3).

        Unstacking a row reparents its field, which hides it for a pass,
        so Qt moves focus on (to the next Unlink, which is autoDefault,
        or the next field). A live FontChange/StyleChange relayout does
        the same (and clearFocus on shrink) before the deferred fit
        runs; the fit re-shows the field before this runs.

        super() is the #4324 deferred put-back: if the field is still
        hidden after unscroll, wait one event turn instead of giving up.
        """
        super()._restore_focus(held)

    def _put_focus_back(self, held) -> None:
        if held is None:
            return
        super()._put_focus_back(held)
        widget = held[0]
        try:
            if not widget.isVisible() or not widget.isEnabled():
                return
            for row in getattr(self, '_rows', ()):
                btn = getattr(row, 'clear', None)
                if btn is None or btn is widget or not btn.isVisible():
                    continue
                if btn.isDefault():
                    btn.setDefault(False)
        except RuntimeError:
            return

    def _fit_note(self) -> None:
        note = getattr(self, '_note', None)
        if note is None or not note.text():
            return
        super()._fit_note()

    def _keep_focused_in_scroller(self) -> None:
        """Keep the caret on screen after a note-driven viewport resize.

        Reveal the focused body field now and again after one event-loop
        pass, so a late layout pass that moves the bar cannot leave it
        out of view. There is no saved-scroll restore: Qt keeps the bar
        through the resize and ``ensureWidgetVisible`` sets it (#4301 FU,
        108 scrolled cases identical with and without a restore).
        """
        if getattr(self, '_body_scroll', None) is None:
            return
        self._reveal_focused_in_body()
        QTimer.singleShot(0, self._reveal_focused_in_body)

    def _reveal_focused_in_body(self) -> None:
        scroll = getattr(self, '_body_scroll', None)
        if scroll is None:
            return
        try:
            if not self.isVisible():
                return
            self._settle_scroll_layout()
            focused = self.focusWidget()
            body = getattr(self, '_body', None)
            if focused is None or body is None or not body.isAncestorOf(focused):
                return
            scroll.ensureWidgetVisible(focused)
        except RuntimeError:
            return

    def _ensure_note_height(self) -> None:
        if not self.isVisible() or self._fitting_note or self._keeping_frame:
            return
        self._fitting_note = True
        try:
            note, scroll = self._note, self._note_scroll
            if not note.text():
                # Scrolled, the empty slot goes to the fields instead: a
                # later note shrinks the scroller, not the frame.
                empty = (0 if getattr(self, '_chrome_pinned', False)
                         else _NOTE_EMPTY_HEIGHT)
                for widget in (note, scroll):
                    widget.setMinimumHeight(empty)
                    widget.setMaximumHeight(empty)
                self._keep_frame_on_screen()
                return
            layout = self.layout()
            layout.activate()
            needed = note.heightForWidth(max(note.width(), 1))
            if needed > 0:
                for widget in (note, scroll):
                    widget.setMinimumHeight(needed)
                    widget.setMaximumHeight(16777215)
            layout.activate()
            hint = self.minimumSizeHint()
            target_h = max(self.height(), hint.height())
            if note.height() < max(note.minimumHeight(), needed):
                target_h = max(target_h, self.height() + (
                    max(note.minimumHeight(), needed) - note.height()))
            if self.height() < target_h:
                screen = self.screen()
                cap = target_h
                if screen is not None:
                    available = screen.availableGeometry()
                    chrome = max(0, int(self.frameGeometry().height())
                                 - int(self.height()))
                    cap = min(target_h, max(1, int(available.height()) - chrome))
                self.resize(max(int(self.width()), self._capped_min_width()),
                            cap)
            self._keep_frame_on_screen()
        finally:
            self._keep_focused_in_scroller()
            self._fitting_note = False


def _open(window, kind: str):
    reason = sketch_disabled_reason(window)
    if reason:
        show = getattr(getattr(window, '_statusbar', None), 'show_error', None)
        if callable(show):
            show(reason)
        return None
    dialog = ShapeDialog(dialog_parent(window), window=window, kind=kind)
    if window is not None:
        window._conic_dialog = dialog
    dialog.show()
    return dialog


def open_conic(window):
    """Disabled reason on the status bar, else the modal Conic… form."""
    return _open(window, 'conic')


def open_parabola(window):
    """Disabled reason on the status bar, else the modal Parabola… form."""
    return _open(window, 'parabola')
