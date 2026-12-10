"""
kenforma.ui.product_intersect_bodies_dialog
===========================================
Ctrl+K Intersect… form on :class:`ClearDialogBase`.

Bodies (a checkable list of ``Part.named_bodies()``, ticked from the
bodies the viewport picks lie on) and an optional name. The note says
which bodies are replaced by their overlap and which stay. Call-time
refusals are the kernel's own, found by running ``Part.intersect`` on
a copy, so OK is enabled exactly when the line it writes is accepted.
An empty overlap is refused by the rebuild after OK; the write rolls
back and the status bar says why. The note sits in a scroll area so
OK / Cancel stay on screen while the note keeps heightForWidth. OK is
the only write (one undo step); Cancel / Esc write nothing.
"""

from __future__ import annotations

from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import (
    QAbstractItemView, QFormLayout, QLabel, QLayout, QLineEdit,
    QListWidget, QListWidgetItem, QSizePolicy,
)

from kenforma.ui.picking import Refusal
from kenforma.ui.product_name_warning import WarningNoteMixin
from kenforma.ui.product_clear_dialog_base import (
    ClearDialogBase, dialog_parent, open_clear_dialog,
)
from kenforma.ui.product_intersect_bodies import (
    NEED_TWO,
    TITLE_INTERSECT_BODIES,
    apply_intersect_bodies_to_window,
    intersect_bodies_disabled_reason,
    kept_bodies,
    live_body_names,
    preflight_intersect_bodies,
    seed_bodies,
    validate_intersect_bodies_input,
)

OBJECT_NAME = 'IntersectBodiesDialog'
OK_TOOLTIP = 'Keep only the overlap of the ticked bodies (one undo step).'
READY_NOTE = (
    'Keeps only the volume {used} share; they become one body. '
    'If they do not overlap, OK is refused and nothing changes.'
)
KEPT_NOTE = '{kept} {verb} as {pronoun}.'
# Rows shown before the list scrolls.
VISIBLE_ROWS = 4
# Opening width at 13 px (the base re-derives it at other sizes).
MIN_WIDTH_13PX = 360


def _join_names(names) -> str:
    names = list(names)
    if len(names) <= 1:
        return ''.join(names)
    if len(names) == 2:
        return f'{names[0]} and {names[1]}'
    return ', '.join(names[:-1]) + f' and {names[-1]}'


class IntersectBodiesDialog(WarningNoteMixin, ClearDialogBase):
    """One ``part.intersect(...)`` line. Create only."""

    def __init__(self, parent=None, *, window):
        super().__init__(parent)
        self._window = window
        self._part = getattr(window, '_last_part', None)
        self._check_cache: dict = {}
        self.setObjectName(OBJECT_NAME)
        self.setWindowTitle(TITLE_INTERSECT_BODIES.rstrip('\u2026'))
        root, form = self._root_layout(), QFormLayout()
        form.setFieldGrowthPolicy(
            QFormLayout.FieldGrowthPolicy.ExpandingFieldsGrow)

        self._names = live_body_names(self._part)
        ticked = set(seed_bodies(self._names, window))
        self._bodies = QListWidget()
        self._bodies.setObjectName(OBJECT_NAME + 'Bodies')
        self._bodies.setAccessibleName('Bodies')
        self._bodies.setSelectionMode(
            QAbstractItemView.SelectionMode.SingleSelection)
        self._bodies.setSizePolicy(
            QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        for name in self._names:
            item = QListWidgetItem(name)
            item.setData(Qt.ItemDataRole.UserRole, name)
            item.setFlags(
                Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsSelectable
                | Qt.ItemFlag.ItemIsUserCheckable)
            item.setCheckState(
                Qt.CheckState.Checked if name in ticked
                else Qt.CheckState.Unchecked)
            self._bodies.addItem(item)
        first = next((i for i, n in enumerate(self._names) if n in ticked),
                     0 if self._names else -1)
        self._bodies.setCurrentRow(first)
        bodies_label = QLabel('&Bodies')
        bodies_label.setBuddy(self._bodies)
        form.addRow(bodies_label, self._bodies)

        self._name = QLineEdit()
        self._name.setObjectName(OBJECT_NAME + 'Name')
        self._name.setAccessibleName('Name')
        self._name.setPlaceholderText('Intersect (automatic)')
        self._name.setSizePolicy(
            QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        name_label = QLabel('Na&me')
        name_label.setBuddy(self._name)
        form.addRow(name_label, self._name)

        root.addLayout(form)
        self._install_note(
            root, name=OBJECT_NAME + 'Note',
            accessible=TITLE_INTERSECT_BODIES.rstrip('\u2026') + ' status',
            scroll=True, selectable=True)
        self._note.setTextFormat(Qt.TextFormat.PlainText)
        self._install_buttons(root, ok_tooltip=OK_TOOLTIP)
        self._fit_list_height()
        self._bodies.itemChanged.connect(self._refresh_validity)
        self._name.textChanged.connect(self._refresh_validity)
        self._remember_empty_min_height()
        self._apply_chrome()
        self._refresh_validity()
        self.resize(MIN_WIDTH_13PX,
                    max(1, int(self.minimumSizeHint().height())))

    # -- state ---------------------------------------------------------------

    def chosen_bodies(self) -> tuple:
        """Ticked bodies in list (feature) order."""
        out = []
        for row in range(self._bodies.count()):
            item = self._bodies.item(row)
            if item.checkState() == Qt.CheckState.Checked:
                out.append(str(item.data(Qt.ItemDataRole.UserRole) or ''))
        return tuple(out)

    def _fit_list_height(self) -> None:
        """Show up to VISIBLE_ROWS rows at the current font, then scroll."""
        rows = max(1, min(VISIBLE_ROWS, self._bodies.count()))
        row_h = int(self._bodies.sizeHintForRow(0)) if self._bodies.count() \
            else int(self._bodies.fontMetrics().height())
        frame = 2 * int(self._bodies.frameWidth())
        self._bodies.setFixedHeight(max(1, rows * max(1, row_h) + frame))

    def _apply_chrome(self) -> None:
        super()._apply_chrome()
        if getattr(self, '_bodies', None) is not None:
            self._fit_list_height()

    def _parsed(self):
        """``(spec, note, ok, warning)``. ``note`` is a refusal, or the
        warning line then the ready line; ``warning`` is the leading part
        of ``note`` to paint amber ('' for none)."""
        spec, error, _field = validate_intersect_bodies_input(
            bodies=self.chosen_bodies(), name=self._name.text(),
            part=self._part)
        if spec is None:
            return None, error or NEED_TWO, False, ''
        # The kernel check does not depend on the name, so cache per set.
        if spec.bodies not in self._check_cache:
            self._check_cache[spec.bodies] = preflight_intersect_bodies(
                self._part, spec)
        refusal = self._check_cache[spec.bodies]
        if refusal:
            return None, refusal, False, ''
        ready = READY_NOTE.format(used=_join_names(spec.bodies))
        kept = kept_bodies(self._names, spec)
        if kept:
            ready += ' ' + KEPT_NOTE.format(
                kept=_join_names(kept),
                verb='stays' if len(kept) == 1 else 'stay',
                pronoun='it is' if len(kept) == 1 else 'they are')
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
        if getattr(self, '_keeping_intersect_frame', False):
            return
        self._keeping_intersect_frame = True
        try:
            if self.isVisible():
                self._cap_note_scroll_to_screen()
                self._keep_frame_on_screen()
                self._cap_note_scroll_to_screen()
        finally:
            self._keeping_intersect_frame = False

    def _keep_frame_on_screen(self) -> None:
        """Cap height to availableGeometry, then park the frame inside it."""
        super()._keep_frame_on_screen()
        if not getattr(self, '_keeping_frame', False):
            self._clamp_frame_to_available()

    def _clamp_frame_to_available(self) -> None:
        """Move up/left and cap size so the frame stays in availableGeometry."""
        if getattr(self, '_clamping_intersect_frame', False):
            return
        screen = self.screen()
        if screen is None or not self.isVisible():
            return
        self._clamping_intersect_frame = True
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
            self._clamping_intersect_frame = False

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
            return Refusal(note or NEED_TWO)
        return apply_intersect_bodies_to_window(self._window, selection)


def open_intersect_bodies_dialog(window):
    """Disabled reason on the status bar, else the modal form."""
    reason = intersect_bodies_disabled_reason(window)
    if reason:
        return open_clear_dialog(window, None, disabled_reason=reason)
    dialog = IntersectBodiesDialog(dialog_parent(window), window=window)
    return open_clear_dialog(window, dialog, disabled_reason='')


__all__ = (
    'OBJECT_NAME', 'IntersectBodiesDialog', 'open_intersect_bodies_dialog',
)
