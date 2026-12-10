"""
kenforma.ui.product_delete_body_dialog
======================================
Ctrl+K Delete Whole Body… form on :class:`ClearDialogBase`.

Body (one of ``Part.named_bodies()``, seeded from the body the first
viewport pick lies on) and an optional name. The note says which body
goes and which stay. Every refusal is the kernel's own, found by
running ``Part.delete_body`` on a copy (its call-time check), so OK is
enabled exactly when the line it writes is accepted. The note sits in
a scroll area so OK / Cancel stay on screen while the note keeps
heightForWidth. OK is the only write (one undo step); Cancel / Esc
write nothing.
"""

from __future__ import annotations

from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import (
    QFormLayout, QLabel, QLayout, QLineEdit, QSizePolicy,
)

from kenforma.ui.picking import Refusal
from kenforma.ui.product_name_warning import WarningNoteMixin
from kenforma.ui.product_clear_dialog_base import (
    ClearDialogBase, ElidedComboBox, dialog_parent, open_clear_dialog,
)
from kenforma.ui.product_delete_body import (
    NEED_BODY,
    TITLE_DELETE_BODY,
    apply_delete_body_to_window,
    delete_body_disabled_reason,
    live_body_names,
    preflight_delete_body,
    remaining_bodies,
    seed_body_index,
    validate_delete_body_input,
)

OBJECT_NAME = 'DeleteBodyDialog'
OK_TOOLTIP = 'Delete the body from the part (one undo step).'
READY_NOTE = 'Removes {body} from the part. {kept} {verb}.'
# Opening width at 13 px (the base re-derives it at other sizes).
MIN_WIDTH_13PX = 340


def _join_names(names) -> str:
    names = list(names)
    if len(names) <= 1:
        return ''.join(names)
    if len(names) == 2:
        return f'{names[0]} and {names[1]}'
    return ', '.join(names[:-1]) + f' and {names[-1]}'


class DeleteBodyDialog(WarningNoteMixin, ClearDialogBase):
    """One ``part.delete_body(...)`` line. Create only."""

    def __init__(self, parent=None, *, window):
        super().__init__(parent)
        self._window = window
        self._part = getattr(window, '_last_part', None)
        self._check_cache: dict = {}
        self.setObjectName(OBJECT_NAME)
        self.setWindowTitle(TITLE_DELETE_BODY.rstrip('\u2026'))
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

        self._name = QLineEdit()
        self._name.setObjectName(OBJECT_NAME + 'Name')
        self._name.setAccessibleName('Name')
        self._name.setPlaceholderText('Delete (automatic)')
        self._name.setSizePolicy(
            QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        name_label = QLabel('Na&me')
        name_label.setBuddy(self._name)
        form.addRow(name_label, self._name)

        root.addLayout(form)
        self._install_note(
            root, name=OBJECT_NAME + 'Note',
            accessible=TITLE_DELETE_BODY.rstrip('\u2026') + ' status',
            scroll=True, selectable=True)
        self._note.setTextFormat(Qt.TextFormat.PlainText)
        self._install_buttons(root, ok_tooltip=OK_TOOLTIP)
        self._body_combo.currentIndexChanged.connect(self._refresh_validity)
        self._name.textChanged.connect(self._refresh_validity)
        self._remember_empty_min_height()
        self._apply_chrome()
        self._refresh_validity()
        self.resize(MIN_WIDTH_13PX,
                    max(1, int(self.minimumSizeHint().height())))

    # -- state ---------------------------------------------------------------

    def chosen_body(self) -> str:
        return str(self._body_combo.currentData() or '')

    def _parsed(self):
        """``(spec, note, ok, warning)``. ``note`` is a refusal, or the
        warning line then the ready line; ``warning`` is the leading part
        of ``note`` to paint amber ('' for none)."""
        spec, error, _field = validate_delete_body_input(
            body=self.chosen_body(), name=self._name.text(),
            part=self._part)
        if spec is None:
            return None, error or NEED_BODY, False, ''
        # The kernel check does not depend on the name, so cache per body.
        if spec.body not in self._check_cache:
            self._check_cache[spec.body] = preflight_delete_body(
                self._part, spec)
        refusal = self._check_cache[spec.body]
        if refusal:
            return None, refusal, False, ''
        kept = remaining_bodies(self._names, spec.body)
        ready = READY_NOTE.format(
            body=spec.body, kept=_join_names(kept),
            verb='stays' if len(kept) == 1 else 'stay')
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
        if getattr(self, '_keeping_delete_frame', False):
            return
        self._keeping_delete_frame = True
        try:
            if self.isVisible():
                self._cap_note_scroll_to_screen()
                self._keep_frame_on_screen()
                self._cap_note_scroll_to_screen()
        finally:
            self._keeping_delete_frame = False

    def _keep_frame_on_screen(self) -> None:
        """Cap height to availableGeometry, then park the frame inside it."""
        super()._keep_frame_on_screen()
        if not getattr(self, '_keeping_frame', False):
            self._clamp_frame_to_available()

    def _clamp_frame_to_available(self) -> None:
        """Move up/left and cap size so the frame stays in availableGeometry."""
        if getattr(self, '_clamping_delete_frame', False):
            return
        screen = self.screen()
        if screen is None or not self.isVisible():
            return
        self._clamping_delete_frame = True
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
            self._clamping_delete_frame = False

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
        return apply_delete_body_to_window(self._window, selection)


def open_delete_body_dialog(window):
    """Disabled reason on the status bar, else the modal form."""
    reason = delete_body_disabled_reason(window)
    if reason:
        return open_clear_dialog(window, None, disabled_reason=reason)
    dialog = DeleteBodyDialog(dialog_parent(window), window=window)
    return open_clear_dialog(window, dialog, disabled_reason='')


__all__ = ('OBJECT_NAME', 'DeleteBodyDialog', 'open_delete_body_dialog')
