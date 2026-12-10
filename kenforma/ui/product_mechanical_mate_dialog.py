"""
kenforma.ui.product_mechanical_mate_dialog
==========================================
Ctrl+K Mechanical Mate… form on :class:`ClearDialogBase`.

One dialog for the gear, screw and limit mates: Type (Gear / Screw /
Limit distance / Limit angle); First and Second component, each with
an axis (Gear, Screw) or a face (Limit distance, Limit angle) on the
same row; and one values row (Teeth and Teeth with Reverse, Pitch
with Left-hand, or Min and Max). Components and their axis / face
seed from ``window.selection`` in pick order. Validation is live: OK
is on only when the fields parse and the kernel's build-only check
passes, and the note says why in plain words. The note sits in a
scroll area so OK / Cancel stay on screen while the note keeps
heightForWidth. OK is the only write (one undo step); Cancel / Esc
write nothing.
"""

from __future__ import annotations

from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import (
    QCheckBox, QFormLayout, QHBoxLayout, QLabel, QLayout, QLineEdit,
    QSizePolicy,
)

from kenforma.ui.picking import Refusal
from kenforma.ui.product_clear_dialog_base import (
    ClearDialogBase, ElidedComboBox, dialog_parent, open_clear_dialog,
)
from kenforma.ui.product_mechanical_mate import (
    AXIS_KINDS, GEAR, KINDS, LIMIT_ANGLE, NEED_COMPONENTS, OBJECT_NAME,
    OK_TOOLTIP, SCREW, TITLE, apply_mechanical_mate_to_window,
    current_assembly, default_ref, instance_rows,
    mechanical_mate_disabled_reason, ready_note, ref_rows,
    seed_from_selection, validate_mechanical_mate, value_unit, window_unit,
)
from kenforma.ui.product_pipe_run import unit_label

# Opening width at 13 px (the base re-derives it at other sizes).
MIN_WIDTH_13PX = 400
#: Row-label / inline-label / check texts per kind. Mnemonics are unique
#: within each kind together with T&ype, &First, &Second and OK / Cancel.
LABELS = {
    GEAR: ('&Axis', 'A&xis', '&Teeth', 'a&nd', '&Reverse'),
    SCREW: ('&Axis', 'A&xis', '&Pitch', '', '&Left-hand'),
    'limit_distance': ('F&ace', 'Fac&e', '&Min', 'Ma&x', ''),
    LIMIT_ANGLE: ('F&ace', 'Fac&e', '&Min', 'Ma&x', ''),
}
DEFAULTS = {
    GEAR: ('', ''), SCREW: ('', ''),
    'limit_distance': ('0', ''), LIMIT_ANGLE: ('0', ''),
}


def _expanding(widget):
    widget.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
    return widget


def _row():
    row = QHBoxLayout()
    row.setContentsMargins(0, 0, 0, 0)
    return row


class MechanicalMateDialog(ClearDialogBase):
    """One ``asm.mate_gear / mate_screw / mate_limit_*`` line. Create only."""

    def __init__(self, parent=None, *, window):
        super().__init__(parent)
        self._window = window
        self._assembly = current_assembly(window)
        self._unit = window_unit(window)
        self.setObjectName(OBJECT_NAME)
        self.setWindowTitle(TITLE.rstrip('\u2026'))
        root, form = self._root_layout(), QFormLayout()
        form.setFieldGrowthPolicy(
            QFormLayout.FieldGrowthPolicy.ExpandingFieldsGrow)

        rows = instance_rows(window)
        seed = seed_from_selection(getattr(window, 'selection', ()), rows)
        self._seed_faces = {seed[0]: seed[1], seed[2]: seed[3]}
        self._texts = {kind: list(DEFAULTS[kind]) for _label, kind in KINDS}

        self._kind = _expanding(ElidedComboBox())
        for label, kind in KINDS:
            self._kind.addItem(label, kind)
        kind_label = QLabel('T&ype')
        kind_label.setBuddy(self._kind)
        form.addRow(kind_label, self._kind)

        # Component and its axis / face share a row, and the two values
        # share one, so the form is four rows at 533 px / DPI 144.
        self._comp_a, self._comp_b = (_expanding(ElidedComboBox()),
                                      _expanding(ElidedComboBox()))
        self._ref_a, self._ref_b = (_expanding(ElidedComboBox()),
                                    _expanding(ElidedComboBox()))
        self._ref_a_label, self._ref_b_label = QLabel(), QLabel()
        for combo in (self._comp_a, self._comp_b):
            for label, name in rows:
                combo.addItem(label, name)
        for combo, name in ((self._comp_a, seed[0]), (self._comp_b, seed[2])):
            index = combo.findData(name)
            combo.setCurrentIndex(index if index >= 0 else -1)
        for title, comp, ref_label, ref in (
                ('&First', self._comp_a, self._ref_a_label, self._ref_a),
                ('&Second', self._comp_b, self._ref_b_label, self._ref_b)):
            row = _row()
            row.addWidget(comp, 3)
            row.addWidget(ref_label)
            row.addWidget(ref, 2)
            ref_label.setBuddy(ref)
            label = QLabel(title)
            label.setBuddy(comp)
            form.addRow(label, row)

        self._value_a, self._value_b = QLineEdit(), QLineEdit()
        self._value_label, self._and_label = QLabel(), QLabel()
        self._unit_label = QLabel('')
        self._reverse = QCheckBox()
        values = _row()
        values.addWidget(_expanding(self._value_a), 1)
        values.addWidget(self._and_label)
        values.addWidget(_expanding(self._value_b), 1)
        values.addWidget(self._unit_label)
        values.addWidget(self._reverse)
        self._value_label.setBuddy(self._value_a)
        self._and_label.setBuddy(self._value_b)
        form.addRow(self._value_label, values)
        for widget, key in ((self._kind, 'Type'), (self._comp_a, 'First'),
                            (self._ref_a, 'FirstRef'),
                            (self._comp_b, 'Second'),
                            (self._ref_b, 'SecondRef'),
                            (self._value_a, 'ValueA'),
                            (self._value_b, 'ValueB'),
                            (self._reverse, 'Reverse')):
            widget.setObjectName(OBJECT_NAME + key)
            widget.setAccessibleName(key)

        root.addLayout(form)
        self._install_note(
            root, name=OBJECT_NAME + 'Note',
            accessible=TITLE.rstrip('\u2026') + ' status',
            scroll=True, selectable=True)
        self._note.setTextFormat(Qt.TextFormat.PlainText)
        self._install_buttons(root, ok_tooltip=OK_TOOLTIP)
        self._shown_kind = ''
        self._kind_changed()
        self._kind.currentIndexChanged.connect(self._kind_changed)
        for combo in (self._comp_a, self._comp_b):
            combo.currentIndexChanged.connect(self._comp_changed)
        for combo in (self._ref_a, self._ref_b):
            combo.currentIndexChanged.connect(self._refresh_validity)
        for edit in (self._value_a, self._value_b):
            edit.textChanged.connect(self._refresh_validity)
        self._reverse.toggled.connect(self._refresh_validity)
        self._remember_empty_min_height()
        self._apply_chrome()
        self._refresh_validity()
        self.resize(MIN_WIDTH_13PX,
                    max(1, int(self.minimumSizeHint().height())))

    # -- state ---------------------------------------------------------------

    def chosen_kind(self) -> str:
        return str(self._kind.currentData() or '')

    def set_kind(self, kind: str) -> None:
        index = self._kind.findData(kind)
        if index >= 0:
            self._kind.setCurrentIndex(index)

    def _fill_refs(self, combo, inst: str, keep: str = '') -> None:
        kind = self.chosen_kind()
        seeded = self._seed_faces.get(inst, '')
        combo.blockSignals(True)
        combo.clear()
        for ref in ref_rows(kind, seeded):
            combo.addItem(ref, ref)
        want = keep if keep and combo.findData(keep) >= 0 else default_ref(
            kind, seeded)
        combo.setCurrentIndex(max(0, combo.findData(want)))
        combo.blockSignals(False)

    def _kind_changed(self, *_args) -> None:
        kind = self.chosen_kind()
        old = self._shown_kind
        if old:
            self._texts[old] = [self._value_a.text(), self._value_b.text()]
        self._shown_kind = kind
        ref_a, ref_b, value, between, check = LABELS[kind]
        self._ref_a_label.setText(ref_a)
        self._ref_b_label.setText(ref_b)
        self._value_label.setText(value)
        self._and_label.setText(between)
        self._and_label.setVisible(bool(between))
        self._value_b.setVisible(bool(between))
        self._reverse.setText(check)
        self._reverse.setVisible(bool(check))
        self._reverse.blockSignals(True)
        self._reverse.setChecked(False)
        self._reverse.blockSignals(False)
        self._unit_label.setText(
            '' if kind == GEAR else unit_label(value_unit(kind, self._unit)))
        same_family = bool(old) and ((old in AXIS_KINDS) == (kind in AXIS_KINDS))
        for combo, comp in ((self._ref_a, self._comp_a),
                            (self._ref_b, self._comp_b)):
            keep = str(combo.currentData() or '') if same_family else ''
            self._fill_refs(combo, str(comp.currentData() or ''), keep)
        for edit, text in zip((self._value_a, self._value_b),
                              self._texts[kind]):
            edit.blockSignals(True)
            edit.setText(text)
            edit.blockSignals(False)
        self._refresh_validity()

    def _comp_changed(self, *_args) -> None:
        for combo, comp in ((self._ref_a, self._comp_a),
                            (self._ref_b, self._comp_b)):
            self._fill_refs(combo, str(comp.currentData() or ''),
                            str(combo.currentData() or ''))
        self._refresh_validity()

    def _parsed(self):
        """``(spec, note, ok)``."""
        kind = self.chosen_kind()
        spec, error = validate_mechanical_mate(
            kind=kind,
            inst_a=str(self._comp_a.currentData() or ''),
            ref_a=str(self._ref_a.currentData() or ''),
            inst_b=str(self._comp_b.currentData() or ''),
            ref_b=str(self._ref_b.currentData() or ''),
            value_a=self._value_a.text(), value_b=self._value_b.text(),
            reverse=self._reverse.isChecked() and kind in AXIS_KINDS,
            unit=self._unit, assembly=self._assembly)
        if spec is None:
            return None, error or NEED_COMPONENTS, False
        return spec, ready_note(spec), True

    def _refresh_validity(self, *_args) -> None:
        if getattr(self, '_note', None) is None:
            return
        frame = self.frameGeometry()
        self._anchored_bottom = (
            frame.y() + frame.height() if self.isVisible() else None)
        try:
            _spec, note, ok = self._parsed()
            self.set_status(note or '', informational=bool(ok))
            if getattr(self, '_ok', None) is not None:
                self._ok.setEnabled(bool(ok))
            self._keep_bottom_edge()
            self._keep_frame_on_screen()
        finally:
            self._anchored_bottom = None

    # -- fit -----------------------------------------------------------------

    def _keep_bottom_edge(self) -> None:
        """Grow upward while a typed value re-fits the note (OK stays put)."""
        bottom = getattr(self, '_anchored_bottom', None)
        if bottom is None or not self.isVisible():
            return
        frame = self.frameGeometry()
        dy = bottom - (frame.y() + frame.height())
        if dy:
            self.move(self.x(), self.y() + dy)
        self._keep_frame_on_screen()

    def _fit_note(self) -> None:
        super()._fit_note()
        if getattr(self, '_keeping_mech_frame', False):
            return
        self._keeping_mech_frame = True
        try:
            if self.isVisible():
                self._cap_note_scroll_to_screen()
                self._keep_frame_on_screen()
                self._cap_note_scroll_to_screen()
        finally:
            self._keeping_mech_frame = False

    def _keep_frame_on_screen(self) -> None:
        """Cap height to availableGeometry, then park the frame inside it."""
        super()._keep_frame_on_screen()
        if not getattr(self, '_keeping_frame', False):
            self._clamp_frame_to_available()

    def _clamp_frame_to_available(self) -> None:
        """Move up/left and cap size so the frame stays in availableGeometry."""
        if getattr(self, '_clamping_mech_frame', False):
            return
        screen = self.screen()
        if screen is None or not self.isVisible():
            return
        self._clamping_mech_frame = True
        try:
            available = screen.availableGeometry()
            frame = self.frameGeometry()
            chrome_w = max(0, int(frame.width()) - int(self.width()))
            chrome_h = max(0, int(frame.height()) - int(self.height()))
            max_w = max(1, int(available.width()) - chrome_w)
            max_h = max(1, int(available.height()) - chrome_h)
            new_w = min(int(self.width()), max_w)
            new_h = min(max(int(self.height()),
                            int(self.minimumSizeHint().height())), max_h)
            if new_h < int(self.minimumHeight() or 0):
                self.setMinimumHeight(new_h)
            if new_w < int(self.minimumWidth() or 0):
                self.setMinimumWidth(new_w)
            if (new_w, new_h) != (int(self.width()), int(self.height())):
                root = self.layout()
                if root is not None:
                    root.setSizeConstraint(
                        QLayout.SizeConstraint.SetNoConstraint)
                self.resize(new_w, new_h)
                self._cap_note_scroll_to_screen()
            body = getattr(self, '_body_scroll', None)
            if body is not None:
                mx = int(body.maximumHeight())
                if int(body.minimumHeight()) > mx:
                    body.setMinimumHeight(max(0, mx))
            frame = self.frameGeometry()
            dx = dy = 0
            avail_right = available.x() + available.width()
            avail_bottom = available.y() + available.height()
            if frame.x() + frame.width() > avail_right:
                dx = avail_right - (frame.x() + frame.width())
            if frame.x() + dx < available.x():
                dx = available.x() - frame.x()
            if frame.y() + frame.height() > avail_bottom:
                dy = avail_bottom - (frame.y() + frame.height())
            if frame.y() + dy < available.y():
                dy = available.y() - frame.y()
            if dx or dy:
                self.move(self.x() + dx, self.y() + dy)
        finally:
            self._clamping_mech_frame = False

    def _fill_scrolled_frame_body(self, max_w: int, max_h: int) -> None:
        super()._fill_scrolled_frame_body(max_w, max_h)
        body = getattr(self, '_body_scroll', None)
        if body is not None:
            mx = int(body.maximumHeight())
            if int(body.minimumHeight()) > mx:
                body.setMinimumHeight(max(0, mx))

    def _cap_note_scroll_to_screen(self) -> None:
        """Shrink the note scroller, never the label, so OK/Cancel stay on screen."""
        if getattr(self, '_capping_note_scroll', False):
            return
        scroll = getattr(self, '_note_scroll', None)
        note = getattr(self, '_note', None)
        if scroll is None or note is None or not self.isVisible():
            return
        self._capping_note_scroll = True
        try:
            note.setMaximumHeight(16777215)
            needed = 0
            if note.text():
                needed = int(self.note_needed_height() or 0)
                if needed:
                    note.setMinimumHeight(max(int(note.minimumHeight()), needed))
            _max_w, max_h = self._available_client_size()
            buttons = self._button_box()
            root = self.layout()
            pad_h = 0
            if root is not None:
                margins = root.contentsMargins()
                pad_h = (int(margins.top()) + int(margins.bottom())
                         + int(root.spacing()))
            btn_h = 0
            if buttons is not None:
                btn_h = int(buttons.sizeHint().height())
                pad_h += int(root.spacing()) if root is not None else 8
            form_h = 0
            if root is not None:
                for i in range(root.count()):
                    item = root.itemAt(i)
                    widget = item.widget() if item is not None else None
                    layout = item.layout() if item is not None else None
                    if widget is scroll or widget is buttons:
                        continue
                    if widget is not None:
                        form_h += int(widget.sizeHint().height())
                    elif layout is not None:
                        form_h += int(layout.sizeHint().height())
            leftover = max(1, int(max_h) - form_h - btn_h - pad_h)
            if needed > leftover:
                scroll.setMinimumHeight(leftover)
                scroll.setMaximumHeight(leftover)
            elif needed:
                scroll.setMinimumHeight(needed)
                scroll.setMaximumHeight(16777215)
            else:
                scroll.setMinimumHeight(0)
                scroll.setMaximumHeight(0)
        finally:
            self._capping_note_scroll = False

    # -- commit --------------------------------------------------------------

    def _selection(self):
        spec, _note, ok = self._parsed()
        return spec if ok else None

    def _apply(self, selection):
        if selection is None:
            _spec, note, _ok = self._parsed()
            return Refusal(note or NEED_COMPONENTS)
        return apply_mechanical_mate_to_window(self._window, selection)


def open_mechanical_mate_dialog(window):
    """Disabled reason on the status bar, else the modal form."""
    reason = mechanical_mate_disabled_reason(window)
    if reason:
        return open_clear_dialog(window, None, disabled_reason=reason)
    dialog = MechanicalMateDialog(dialog_parent(window), window=window)
    if window is not None:
        window._mechanical_mate_dialog = dialog
    return open_clear_dialog(window, dialog, disabled_reason='')


__all__ = ('LABELS', 'MechanicalMateDialog', 'OBJECT_NAME',
           'open_mechanical_mate_dialog')
