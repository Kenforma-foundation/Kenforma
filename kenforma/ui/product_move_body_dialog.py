"""
kenforma.ui.product_move_body_dialog
====================================
Ctrl+K Move/Copy Body… form on :class:`ClearDialogBase`.

Body (one of ``Part.named_bodies()``, seeded from the body the first
viewport pick lies on), a Move row (X, Y, Z in the document's length
unit), a Rotate row (X, Y, Z in degrees about the world origin,
R = Rx·Ry·Rz, applied before the move, as ``Part.move_body`` builds
it), Copy and an optional name. Blank values are 0; with all six at 0 the note asks for
a move and OK is disabled. The real ``Part.move_body`` runs on a copy
on every edit, so OK is enabled exactly when the line it writes is
accepted. The note sits in a scroll area so OK / Cancel stay on screen
while the note keeps heightForWidth. OK is the only write (one undo
step); Cancel / Esc write nothing.
"""

from __future__ import annotations

from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import (
    QCheckBox, QFormLayout, QHBoxLayout, QLabel, QLayout, QLineEdit,
    QSizePolicy,
)

from kenforma.ui.picking import Refusal
from kenforma.ui.product_name_warning import WarningNoteMixin
from kenforma.ui.product_clear_dialog_base import (
    ClearDialogBase, ElidedComboBox, dialog_parent, open_clear_dialog,
)
from kenforma.ui.product_move_body import (
    FIELD_LABELS,
    NEED_BODY,
    ROTATE_FIELDS,
    TITLE_MOVE_BODY,
    TRANSLATE_FIELDS,
    apply_move_body_to_window,
    live_body_names,
    move_body_disabled_reason,
    preflight_move_body,
    seed_body_index,
    validate_move_body_input,
    window_unit,
)
from kenforma.ui.product_pipe_run import unit_label

OBJECT_NAME = 'MoveBodyDialog'
OK_TOOLTIP = 'Move or copy the body (one undo step).'
ROTATION_TOOLTIP = (
    'Degrees about the world origin. R = Rx\u00b7Ry\u00b7Rz, applied '
    'before the move.')
# Row labels with one unique mnemonic each (the buddy is the X field).
ROW_LABELS = {'move': '&Move', 'rotate': '&Rotate'}
MOVE_READY = '{body} is {how}.'
COPY_READY = 'Adds body {copy}: a copy of {body} {how}. {body} stays.'
TURN_PART = ('rotated by ({rx}\u00b0, {ry}\u00b0, {rz}\u00b0) about the '
             'world origin (R = Rx\u00b7Ry\u00b7Rz)')
MOVE_PART = 'moved by ({tx}, {ty}, {tz}) {unit}'
# Opening width at 13 px (the base re-derives it at other sizes).
MIN_WIDTH_13PX = 360


def _shown(value: float) -> str:
    number = float(value) + 0.0
    if number == int(number) and abs(number) < 1e15:
        return str(int(number))
    return format(number, '.12g')


def ready_note(spec, copy_name: str) -> str:
    """The ready line for a parsed spec and the kernel's feature name."""
    parts = []
    if spec.turns:
        rx, ry, rz = (_shown(v) for v in spec.rotate)
        parts.append(TURN_PART.format(rx=rx, ry=ry, rz=rz))
    if spec.moves:
        tx, ty, tz = (_shown(v) for v in spec.translate)
        parts.append(MOVE_PART.format(tx=tx, ty=ty, tz=tz,
                                      unit=unit_label(spec.unit)))
    how = ', then '.join(parts)
    if spec.copy:
        return COPY_READY.format(copy=copy_name or spec.name, body=spec.body,
                                 how=how)
    return MOVE_READY.format(body=spec.body, how=how)


class MoveBodyDialog(WarningNoteMixin, ClearDialogBase):
    """One ``part.move_body(...)`` line. Create only."""

    def __init__(self, parent=None, *, window):
        super().__init__(parent)
        self._window = window
        self._part = getattr(window, '_last_part', None)
        self._unit = window_unit(window)
        self._check_cache: dict = {}
        self.setObjectName(OBJECT_NAME)
        self.setWindowTitle(TITLE_MOVE_BODY.rstrip('\u2026'))
        root, form = self._root_layout(), QFormLayout()
        form.setFieldGrowthPolicy(
            QFormLayout.FieldGrowthPolicy.ExpandingFieldsGrow)

        self._names = live_body_names(self._part)
        index = seed_body_index(self._names, window)
        self._body_combo = ElidedComboBox()
        self._body_combo.setObjectName(OBJECT_NAME + 'Body')
        self._body_combo.setAccessibleName('Body')
        self._body_combo.setSizePolicy(
            QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        for name in self._names:
            self._body_combo.addItem(name, name)
        self._body_combo.setCurrentIndex(
            index if 0 <= index < len(self._names) else -1)
        body_label = QLabel('&Body')
        body_label.setBuddy(self._body_combo)
        form.addRow(body_label, self._body_combo)

        # Move and Rotate are one row each (X, Y, Z side by side), so the
        # form fits a 533 px screen at 26 px / DPI 144 without a body
        # scroll.
        self._values: dict = {}
        self._axis_labels: dict = {}
        unit = unit_label(self._unit)
        for fields, row_text, suffix in (
                (TRANSLATE_FIELDS, ROW_LABELS['move'], unit),
                (ROTATE_FIELDS, ROW_LABELS['rotate'], '\u00b0')):
            row = QHBoxLayout()
            row.setContentsMargins(0, 0, 0, 0)
            for field in fields:
                axis = QLabel(field[-1].upper())
                edit = QLineEdit()
                edit.setObjectName(OBJECT_NAME + field.upper())
                edit.setAccessibleName(f'{FIELD_LABELS[field]} ({suffix})')
                edit.setPlaceholderText('0')
                edit.setSizePolicy(
                    QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
                if field in ROTATE_FIELDS:
                    edit.setToolTip(ROTATION_TOOLTIP)
                axis.setBuddy(edit)
                row.addWidget(axis)
                row.addWidget(edit, 1)
                self._values[field] = edit
                self._axis_labels[field] = axis
            label = QLabel(f'{row_text} ({suffix})')
            label.setBuddy(self._values[fields[0]])
            form.addRow(label, row)

        self._copy = QCheckBox('&Copy (keep the original body)')
        self._copy.setObjectName(OBJECT_NAME + 'Copy')
        form.addRow('', self._copy)

        self._name = QLineEdit()
        self._name.setObjectName(OBJECT_NAME + 'Name')
        self._name.setAccessibleName('Name')
        self._name.setPlaceholderText('Move (automatic)')
        self._name.setSizePolicy(
            QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        name_label = QLabel('&Name')
        name_label.setBuddy(self._name)
        form.addRow(name_label, self._name)

        root.addLayout(form)
        self._install_note(
            root, name=OBJECT_NAME + 'Note',
            accessible=TITLE_MOVE_BODY.rstrip('\u2026') + ' status',
            scroll=True, selectable=True)
        self._note.setTextFormat(Qt.TextFormat.PlainText)
        self._install_buttons(root, ok_tooltip=OK_TOOLTIP)
        self._body_combo.currentIndexChanged.connect(self._refresh_validity)
        for edit in self._values.values():
            edit.textChanged.connect(self._refresh_validity)
        self._copy.toggled.connect(self._copy_toggled)
        self._name.textChanged.connect(self._refresh_validity)
        self._remember_empty_min_height()
        self._apply_chrome()
        self._refresh_validity()
        self.resize(MIN_WIDTH_13PX,
                    max(1, int(self.minimumSizeHint().height())))

    # -- state ---------------------------------------------------------------

    def chosen_body(self) -> str:
        return str(self._body_combo.currentData() or '')

    def typed_values(self) -> dict:
        return {f: e.text() for f, e in self._values.items()}

    def _copy_toggled(self, checked: bool) -> None:
        self._name.setPlaceholderText(
            'Copy (automatic)' if checked else 'Move (automatic)')
        self._refresh_validity()

    def _parsed(self):
        """``(spec, note, ok, warning)``. ``note`` is a refusal, or the
        warning line then the ready line; ``warning`` is the leading part
        of ``note`` to paint amber ('' for none)."""
        spec, error, _field = validate_move_body_input(
            body=self.chosen_body(), values=self.typed_values(),
            copy=self._copy.isChecked(), name=self._name.text(),
            unit=self._unit, names=self._names, part=self._part)
        if spec is None:
            return None, error or NEED_BODY, False, ''
        if spec not in self._check_cache:
            self._check_cache[spec] = preflight_move_body(self._part, spec)
        refusal, feature_name = self._check_cache[spec]
        if refusal:
            return None, refusal, False, ''
        ready = ready_note(spec, feature_name)
        if error:
            return spec, f'{error}\n{ready}', True, error
        return spec, ready, True, ''

    def _refresh_validity(self, *_args) -> None:
        frame = self.frameGeometry()
        self._anchored_bottom = (
            frame.y() + frame.height() if self.isVisible() else None)
        try:
            spec, note, ok, warning = self._parsed()
            self.set_status(
                note or '', informational=bool(ok), warning=warning or '')
            if getattr(self, '_ok', None) is not None:
                self._ok.setEnabled(bool(ok))
            self._keep_bottom_edge()
            self._keep_frame_on_screen()
        finally:
            self._anchored_bottom = None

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

    # -- fit -----------------------------------------------------------------

    def _fit_note(self) -> None:
        super()._fit_note()
        if getattr(self, '_keeping_move_frame', False):
            return
        self._keeping_move_frame = True
        try:
            if self.isVisible():
                self._cap_note_scroll_to_screen()
                self._keep_frame_on_screen()
                self._cap_note_scroll_to_screen()
        finally:
            self._keeping_move_frame = False

    def _keep_frame_on_screen(self) -> None:
        """Cap height to availableGeometry, then park the frame inside it."""
        super()._keep_frame_on_screen()
        if not getattr(self, '_keeping_frame', False):
            self._clamp_frame_to_available()

    def _clamp_frame_to_available(self) -> None:
        """Move up/left and cap size so the frame stays in availableGeometry."""
        if getattr(self, '_clamping_move_frame', False):
            return
        screen = self.screen()
        if screen is None or not self.isVisible():
            return
        self._clamping_move_frame = True
        try:
            available = screen.availableGeometry()
            frame = self.frameGeometry()
            chrome_w = max(0, int(frame.width()) - int(self.width()))
            chrome_h = max(0, int(frame.height()) - int(self.height()))
            max_w = max(1, int(available.width()) - chrome_w)
            max_h = max(1, int(available.height()) - chrome_h)
            new_w = min(int(self.width()), max_w)
            new_h = min(int(self.height()), max_h)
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
            self._clamping_move_frame = False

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
        spec, _note, ok, _warning = self._parsed()
        return spec if ok else None

    def _apply(self, selection):
        if selection is None:
            _spec, note, _ok, _warning = self._parsed()
            return Refusal(note or NEED_BODY)
        return apply_move_body_to_window(self._window, selection)


def open_move_body_dialog(window):
    """Disabled reason on the status bar, else the modal form."""
    reason = move_body_disabled_reason(window)
    if reason:
        return open_clear_dialog(window, None, disabled_reason=reason)
    dialog = MoveBodyDialog(dialog_parent(window), window=window)
    return open_clear_dialog(window, dialog, disabled_reason='')


__all__ = ('OBJECT_NAME', 'MoveBodyDialog', 'open_move_body_dialog')
