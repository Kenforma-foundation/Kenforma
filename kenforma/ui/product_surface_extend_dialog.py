"""
kenforma.ui.product_surface_extend_dialog
=========================================
Ctrl+K Extend Surface… form on :class:`ClearDialogBase`.

Surface (the body to extend), the edges picked on it in the viewport
(read-only; they come from the real ``window.selection``), a typed
Distance in the document's length unit, and an optional name. The
Surface combo seeds from the body of the first picked edge. Every build
refusal is the kernel's own, found by running ``Part.surface_extend``
on a copy (its call-time check), so OK is enabled exactly when the line
it writes is accepted. The note sits in a scroll area so OK / Cancel
stay on screen while the note keeps heightForWidth. OK is the only
write (one undo step); Cancel / Esc write nothing.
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
from kenforma.ui.product_pipe_run import unit_label
from kenforma.ui.product_surface_extend import (
    NEED_SURFACE,
    TITLE_SURFACE_EXTEND,
    apply_surface_extend_to_window,
    IGNORED,
    classify_edges,
    picked_edges,
    preflight_surface_extend_checked,
    seed_extend_index,
    surface_body_names,
    surface_extend_disabled_reason,
    validate_surface_extend_input,
    window_unit,
)

OBJECT_NAME = 'SurfaceExtendDialog'
OK_TOOLTIP = 'Extend the surface and add the result to the part (one undo step).'
READY_NOTE = ('Extends {count} of {surface} by {distance} {unit}. '
              '{surface} is replaced by the result.')
DISTANCE_HINT = 'Type how far to extend the picked edges, in {unit}.'
NO_EDGES_SHOWN = 'None picked'
# No OpenCASCADE: the call is accepted but the edges are not checked, so
# the ready line would overclaim. OK stays on (no success-to-error).
UNCHECKED_WARNING = (
    "OpenCASCADE isn't installed, so the edges aren't checked. A shared "
    'or curved edge of {surface} fails when the file builds.')
UNCHECKED_NOTE = 'Adds an extend of {surface}.'
# Opening width at 13 px (the base re-derives it at other sizes).
MIN_WIDTH_13PX = 340


def _shown(value: float) -> str:
    return f'{float(value):g}'


def _count(edges) -> str:
    n = len(tuple(edges))
    return '1 edge' if n == 1 else f'{n} edges'


class SurfaceExtendDialog(WarningNoteMixin, ClearDialogBase):
    """One ``part.surface_extend(...)`` line. Create only."""

    def __init__(self, parent=None, *, window):
        super().__init__(parent)
        self._window = window
        self._part = getattr(window, '_last_part', None)
        self._unit = window_unit(window)
        self._geo_cache: dict = {}
        self._edge_cache: dict = {}
        self.setObjectName(OBJECT_NAME)
        self.setWindowTitle(TITLE_SURFACE_EXTEND.rstrip('\u2026'))
        root, form = self._root_layout(), QFormLayout()
        form.setFieldGrowthPolicy(
            QFormLayout.FieldGrowthPolicy.ExpandingFieldsGrow)

        self._names = surface_body_names(self._part)
        self._picked = picked_edges(window)
        index = seed_extend_index(self._names, window)
        self._surface = ElidedComboBox()
        self._surface.setObjectName(OBJECT_NAME + 'Surface')
        self._surface.setAccessibleName('Surface')
        self._surface.setSizePolicy(
            QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        for name in self._names:
            self._surface.addItem(name, name)
        self._surface.setCurrentIndex(
            index if 0 <= index < len(self._names) else -1)
        surface_label = QLabel('&Surface')
        surface_label.setBuddy(self._surface)
        form.addRow(surface_label, self._surface)

        self._edges = QLabel()
        self._edges.setObjectName(OBJECT_NAME + 'Edges')
        self._edges.setAccessibleName('Picked edges')
        self._edges.setWordWrap(True)
        self._edges.setTextFormat(Qt.TextFormat.PlainText)
        self._edges.setTextInteractionFlags(
            Qt.TextInteractionFlag.TextSelectableByMouse)
        self._edges.setSizePolicy(
            QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        form.addRow(QLabel('Edges'), self._edges)

        self._distance = QLineEdit()
        self._distance.setObjectName(OBJECT_NAME + 'Distance')
        self._distance.setAccessibleName(
            f'Distance ({unit_label(self._unit)})')
        self._distance.setSizePolicy(
            QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        distance_label = QLabel(f'&Distance ({unit_label(self._unit)})')
        distance_label.setBuddy(self._distance)
        form.addRow(distance_label, self._distance)

        self._name = QLineEdit()
        self._name.setObjectName(OBJECT_NAME + 'Name')
        self._name.setAccessibleName('Name')
        self._name.setPlaceholderText('SurfaceExtend (automatic)')
        self._name.setSizePolicy(
            QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        name_label = QLabel('Na&me')
        name_label.setBuddy(self._name)
        form.addRow(name_label, self._name)

        root.addLayout(form)
        self._install_note(
            root, name=OBJECT_NAME + 'Note',
            accessible=TITLE_SURFACE_EXTEND.rstrip('\u2026') + ' status',
            scroll=True, selectable=True)
        self._note.setTextFormat(Qt.TextFormat.PlainText)
        self._install_buttons(root, ok_tooltip=OK_TOOLTIP)
        self._surface.currentIndexChanged.connect(self._surface_changed)
        self._distance.textChanged.connect(self._refresh_validity)
        self._name.textChanged.connect(self._refresh_validity)
        self._show_edges()
        self._remember_empty_min_height()
        self._apply_chrome()
        self._refresh_validity()
        self.resize(MIN_WIDTH_13PX,
                    max(1, int(self.minimumSizeHint().height())))

    # -- state ---------------------------------------------------------------

    def chosen_surface(self) -> str:
        return str(self._surface.currentData() or '')

    def _classified(self) -> tuple:
        surface = self.chosen_surface()
        if surface not in self._edge_cache:
            self._edge_cache[surface] = classify_edges(
                self._part, surface, self._picked, self._names, self._unit)
        return self._edge_cache[surface]

    def chosen_edges(self) -> tuple:
        return self._classified()[0]

    def ignored_edges(self) -> tuple:
        return self._classified()[1]

    def _show_edges(self) -> None:
        kept, ignored = self._classified()
        lines = list(kept) or [NO_EDGES_SHOWN]
        lines += [IGNORED.format(reason=r) for r in ignored]
        self._edges.setText('\n'.join(lines))

    def _surface_changed(self, *_args) -> None:
        self._show_edges()
        self._refresh_validity()

    def _parsed(self):
        """``(spec, note, ok, warning)``. ``note`` is a refusal, or the
        warning line(s) then the ready line; ``warning`` is the leading
        part of ``note`` to paint amber ('' for none)."""
        surface, edges = self.chosen_surface(), self.chosen_edges()
        text = self._distance.text()
        unit = unit_label(self._unit)
        if surface and edges and not text.strip():
            return None, DISTANCE_HINT.format(unit=unit), False, ''
        spec, error, _field = validate_surface_extend_input(
            surface=surface, edges=edges, distance=text, unit=self._unit,
            name=self._name.text(), part=self._part)
        if spec is None:
            return None, error or NEED_SURFACE, False, ''
        # The kernel result does not depend on the name (its prefix is
        # stripped), so cache per surface, edges and distance.
        key = (spec.surface, spec.edges, spec.distance)
        if key not in self._geo_cache:
            self._geo_cache[key] = preflight_surface_extend_checked(
                self._part, spec)
        refusal, checked = self._geo_cache[key]
        if refusal:
            return None, refusal, False, ''
        if not checked:
            warns = [w for w in (error, UNCHECKED_WARNING.format(
                surface=surface)) if w]
            text = '\n'.join(
                warns + [UNCHECKED_NOTE.format(surface=surface)])
            return spec, text, True, '\n'.join(warns)
        ready = READY_NOTE.format(
            count=_count(spec.edges), surface=surface,
            distance=_shown(spec.distance), unit=unit)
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
        if getattr(self, '_keeping_extend_frame', False):
            return
        self._keeping_extend_frame = True
        try:
            if self.isVisible():
                self._cap_note_scroll_to_screen()
                self._keep_frame_on_screen()
                self._cap_note_scroll_to_screen()
        finally:
            self._keeping_extend_frame = False

    def _keep_frame_on_screen(self) -> None:
        """Cap height to availableGeometry, then park the frame inside it."""
        super()._keep_frame_on_screen()
        if not getattr(self, '_keeping_frame', False):
            self._clamp_frame_to_available()

    def _clamp_frame_to_available(self) -> None:
        """Move up/left and cap size so the frame stays in availableGeometry."""
        if getattr(self, '_clamping_extend_frame', False):
            return
        screen = self.screen()
        if screen is None or not self.isVisible():
            return
        self._clamping_extend_frame = True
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
            self._clamping_extend_frame = False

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
            return Refusal(note or NEED_SURFACE)
        return apply_surface_extend_to_window(self._window, selection)


def open_surface_extend_dialog(window):
    """Disabled reason on the status bar, else the modal form."""
    reason = surface_extend_disabled_reason(window)
    if reason:
        return open_clear_dialog(window, None, disabled_reason=reason)
    dialog = SurfaceExtendDialog(dialog_parent(window), window=window)
    return open_clear_dialog(window, dialog, disabled_reason='')


__all__ = ('OBJECT_NAME', 'SurfaceExtendDialog', 'open_surface_extend_dialog')
