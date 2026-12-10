"""
kenforma.ui.product_split_body_dialog
=====================================
Ctrl+K Split… form on :class:`ClearDialogBase`.

Body (one of ``Part.named_bodies()``, seeded from the body the first
viewport pick lies on), Plane (YZ, XZ or XY), Offset along the plane
normal in the document's length unit (blank is 0), the two side names
(both blank for the kernel's automatic names) and an optional name. The
real ``Part.split`` runs, and with OpenCASCADE builds, on a copy on
every edit, so OK is enabled exactly when the line it writes lands; a
plane that misses the body keeps OK off. The note says which side is
which. It sits in a scroll area so OK / Cancel stay on screen while the
note keeps heightForWidth. OK is the only write (one undo step);
Cancel / Esc write nothing.
"""

from __future__ import annotations

from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import (
    QFormLayout, QHBoxLayout, QLabel, QLayout, QLineEdit, QSizePolicy,
)

from kenforma.ui.picking import Refusal
from kenforma.ui.product_name_warning import WarningNoteMixin
from kenforma.ui.product_clear_dialog_base import (
    ClearDialogBase, ElidedComboBox, dialog_parent, open_clear_dialog,
)
from kenforma.ui.product_split_body import (
    NEED_BODY,
    PLANES,
    PLANE_ORDER,
    TITLE_SPLIT_BODY,
    apply_split_body_to_window,
    live_body_names,
    preflight_split_body,
    seed_body_index,
    split_body_disabled_reason,
    validate_split_body_input,
    window_unit,
)
from kenforma.ui.product_pipe_run import unit_label

OBJECT_NAME = 'SplitBodyDialog'
OK_TOOLTIP = 'Split the body in two (one undo step).'
PLANE_TEXT = '{plane} (cuts across {axis})'
OFFSET_TOOLTIP = 'Distance along the plane normal (+{axis}) from the origin.'
READY = ('Cuts {body} at {axis} = {at} {unit} into {pos} (the {axis} > '
         '{at} side) and {neg} (the {axis} < {at} side). {body} is '
         'replaced by the two halves.')
READY_KEEPS_NAME = ('Cuts {body} at {axis} = {at} {unit} into {pos} (the '
                    '{axis} > {at} side) and {neg} (the {axis} < {at} '
                    'side).')
# Opening width at 13 px (the base re-derives it at other sizes).
MIN_WIDTH_13PX = 360


def _shown(value: float) -> str:
    number = float(value) + 0.0
    if number == int(number) and abs(number) < 1e15:
        return str(int(number))
    return format(number, '.12g')


def ready_note(spec, sides) -> str:
    """The ready line for a parsed spec and the kernel's side names."""
    pos, neg = (tuple(sides) + ('', ''))[:2]
    template = READY_KEEPS_NAME if spec.body in (pos, neg) else READY
    return template.format(
        body=spec.body, axis=PLANES[spec.plane][0], at=_shown(spec.offset),
        unit=unit_label(spec.unit), pos=pos, neg=neg)


class SplitBodyDialog(WarningNoteMixin, ClearDialogBase):
    """One ``part.split(...)`` line. Create only."""

    def __init__(self, parent=None, *, window):
        super().__init__(parent)
        self._window = window
        self._part = getattr(window, '_last_part', None)
        self._unit = window_unit(window)
        self._check_cache: dict = {}
        self.setObjectName(OBJECT_NAME)
        self.setWindowTitle(TITLE_SPLIT_BODY.rstrip('\u2026'))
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

        self._plane_combo = ElidedComboBox()
        self._plane_combo.setObjectName(OBJECT_NAME + 'Plane')
        self._plane_combo.setAccessibleName('Plane')
        self._plane_combo.setSizePolicy(
            QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        for kind in PLANE_ORDER:
            self._plane_combo.addItem(
                PLANE_TEXT.format(plane=kind, axis=PLANES[kind][0]), kind)
        self._plane_combo.setCurrentIndex(0)
        plane_label = QLabel('&Plane')
        plane_label.setBuddy(self._plane_combo)
        form.addRow(plane_label, self._plane_combo)

        unit = unit_label(self._unit)
        self._offset = QLineEdit()
        self._offset.setObjectName(OBJECT_NAME + 'Offset')
        self._offset.setAccessibleName(f'Offset ({unit})')
        self._offset.setPlaceholderText('0')
        self._offset.setSizePolicy(
            QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        offset_label = QLabel(f'&Offset ({unit})')
        offset_label.setBuddy(self._offset)
        form.addRow(offset_label, self._offset)

        # Both side names on one row so the form fits 533 px at 26 px /
        # DPI 144 without a body scroll.
        row = QHBoxLayout()
        row.setContentsMargins(0, 0, 0, 0)
        self._sides: dict = {}
        self._side_labels: dict = {}
        for key, sign in (('positive', '+'), ('negative', '\u2212')):
            label = QLabel(sign)
            edit = QLineEdit()
            edit.setObjectName(OBJECT_NAME + key.capitalize())
            edit.setAccessibleName(f'{key.capitalize()} side name')
            edit.setSizePolicy(
                QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
            label.setBuddy(edit)
            row.addWidget(label)
            row.addWidget(edit, 1)
            self._sides[key] = edit
            self._side_labels[key] = label
        sides_label = QLabel('&Sides')
        sides_label.setBuddy(self._sides['positive'])
        form.addRow(sides_label, row)

        self._name = QLineEdit()
        self._name.setObjectName(OBJECT_NAME + 'Name')
        self._name.setAccessibleName('Name')
        self._name.setPlaceholderText('Split (automatic)')
        self._name.setSizePolicy(
            QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        name_label = QLabel('&Name')
        name_label.setBuddy(self._name)
        form.addRow(name_label, self._name)

        root.addLayout(form)
        self._install_note(
            root, name=OBJECT_NAME + 'Note',
            accessible=TITLE_SPLIT_BODY.rstrip('\u2026') + ' status',
            scroll=True, selectable=True)
        self._note.setTextFormat(Qt.TextFormat.PlainText)
        self._install_buttons(root, ok_tooltip=OK_TOOLTIP)
        self._body_combo.currentIndexChanged.connect(self._refresh_validity)
        self._plane_combo.currentIndexChanged.connect(self._plane_changed)
        self._offset.textChanged.connect(self._refresh_validity)
        for edit in self._sides.values():
            edit.textChanged.connect(self._refresh_validity)
        self._name.textChanged.connect(self._refresh_validity)
        self._plane_changed()
        self._remember_empty_min_height()
        self._apply_chrome()
        self._refresh_validity()
        self.resize(MIN_WIDTH_13PX,
                    max(1, int(self.minimumSizeHint().height())))

    # -- state ---------------------------------------------------------------

    def chosen_body(self) -> str:
        return str(self._body_combo.currentData() or '')

    def chosen_plane(self) -> str:
        return str(self._plane_combo.currentData() or 'YZ')

    def _plane_changed(self, *_args) -> None:
        axis = PLANES[self.chosen_plane()][0]
        self._offset.setToolTip(OFFSET_TOOLTIP.format(axis=axis))
        self._refresh_validity()

    def _placeholder_sides(self, sides) -> None:
        pos, neg = (tuple(sides) + ('', ''))[:2]
        self._sides['positive'].setPlaceholderText(pos or 'automatic')
        self._sides['negative'].setPlaceholderText(neg or 'automatic')

    def _parsed(self):
        """``(spec, note, ok, warning)``. ``note`` is a refusal, or the
        warning line then the ready line; ``warning`` is the leading part
        of ``note`` to paint amber ('' for none)."""
        spec, error, _field = validate_split_body_input(
            body=self.chosen_body(), plane=self.chosen_plane(),
            offset=self._offset.text(),
            positive=self._sides['positive'].text(),
            negative=self._sides['negative'].text(),
            name=self._name.text(), unit=self._unit, part=self._part)
        if spec is None:
            return None, error or NEED_BODY, False, ''
        if spec not in self._check_cache:
            self._check_cache[spec] = preflight_split_body(self._part, spec)
        refusal, sides = self._check_cache[spec]
        if not spec.sides and sides:
            self._placeholder_sides(sides)
        if refusal:
            return None, refusal, False, ''
        ready = ready_note(spec, sides or spec.sides)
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
        if getattr(self, '_keeping_split_frame', False):
            return
        self._keeping_split_frame = True
        try:
            if self.isVisible():
                self._cap_note_scroll_to_screen()
                self._keep_frame_on_screen()
                self._cap_note_scroll_to_screen()
        finally:
            self._keeping_split_frame = False

    def _keep_frame_on_screen(self) -> None:
        """Cap height to availableGeometry, then park the frame inside it."""
        super()._keep_frame_on_screen()
        if not getattr(self, '_keeping_frame', False):
            self._clamp_frame_to_available()

    def _clamp_frame_to_available(self) -> None:
        """Move up/left and cap size so the frame stays in availableGeometry."""
        if getattr(self, '_clamping_split_frame', False):
            return
        screen = self.screen()
        if screen is None or not self.isVisible():
            return
        self._clamping_split_frame = True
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
            self._clamping_split_frame = False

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
        return apply_split_body_to_window(self._window, selection)


def open_split_body_dialog(window):
    """Disabled reason on the status bar, else the modal form."""
    reason = split_body_disabled_reason(window)
    if reason:
        return open_clear_dialog(window, None, disabled_reason=reason)
    dialog = SplitBodyDialog(dialog_parent(window), window=window)
    return open_clear_dialog(window, dialog, disabled_reason='')


__all__ = ('OBJECT_NAME', 'SplitBodyDialog', 'open_split_body_dialog')
