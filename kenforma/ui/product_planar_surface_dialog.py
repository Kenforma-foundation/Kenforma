"""
kenforma.ui.product_planar_surface_dialog
=========================================
Ctrl+K Planar Surface… form on :class:`ClearDialogBase`.

Sketch (seeded from the live selection) and an optional name. Every
build refusal is the kernel's own, found by running
``Part.planar_surface`` and a cold evaluate on a copy, so OK is enabled
exactly when the line it writes would build. The note sits in a scroll
area so OK / Cancel stay on screen while the note keeps heightForWidth.
OK is the only write (one undo step); Cancel / Esc write nothing.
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
from kenforma.ui.product_extrude_conditions import current_source
from kenforma.ui.product_planar_surface import (
    NEED_SKETCH,
    TITLE_PLANAR_SURFACE,
    apply_planar_surface_to_window,
    planar_surface_disabled_reason,
    preflight_planar_surface_checked,
    seed_sketch_index,
    sketch_options,
    validate_planar_surface_input,
)

OBJECT_NAME = 'PlanarSurfaceDialog'
OK_TOOLTIP = 'Add the planar surface to the part (one undo step).'
READY_NOTE = 'Fills {sketch} with one flat surface face.'
# No OpenCASCADE: the call is accepted but the outline is not built, so
# the ready line would overclaim. OK stays on (no success-to-error).
UNCHECKED_WARNING = (
    "OpenCASCADE isn't installed, so {sketch}'s outline isn't checked. "
    'An open or several-loop outline fails when the file builds.')
UNCHECKED_NOTE = 'Adds a planar surface on {sketch}.'
# Opening width at 13 px (the base re-derives it at other sizes).
MIN_WIDTH_13PX = 300


class PlanarSurfaceDialog(WarningNoteMixin, ClearDialogBase):
    """One ``part.planar_surface(...)`` line. Create only."""

    def __init__(self, parent=None, *, window):
        super().__init__(parent)
        self._window = window
        self._base = current_source(window)
        self._part = getattr(window, '_last_part', None)
        self._geo_cache: dict = {}
        self.setObjectName(OBJECT_NAME)
        self.setWindowTitle(TITLE_PLANAR_SURFACE.rstrip('\u2026'))
        root, form = self._root_layout(), QFormLayout()
        form.setFieldGrowthPolicy(
            QFormLayout.FieldGrowthPolicy.ExpandingFieldsGrow)

        self._sketch = ElidedComboBox()
        self._sketch.setObjectName(OBJECT_NAME + 'Sketch')
        self._sketch.setAccessibleName('Sketch')
        self._sketch.setSizePolicy(
            QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        options = sketch_options(window, source=self._base, part=self._part)
        for option in options:
            self._sketch.addItem(
                option.name or option.token,
                (option.token, option.lineno, option.name or option.token))
        if options:
            self._sketch.setCurrentIndex(seed_sketch_index(options, window))
        sketch_label = QLabel('&Sketch')
        sketch_label.setBuddy(self._sketch)
        form.addRow(sketch_label, self._sketch)

        self._name = QLineEdit()
        self._name.setObjectName(OBJECT_NAME + 'Name')
        self._name.setAccessibleName('Name')
        self._name.setPlaceholderText('PlanarSurface (automatic)')
        self._name.setSizePolicy(
            QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        name_label = QLabel('Na&me')
        name_label.setBuddy(self._name)
        form.addRow(name_label, self._name)

        root.addLayout(form)
        self._install_note(
            root, name=OBJECT_NAME + 'Note',
            accessible=TITLE_PLANAR_SURFACE.rstrip('\u2026') + ' status',
            scroll=True, selectable=True)
        self._note.setTextFormat(Qt.TextFormat.PlainText)
        self._install_buttons(root, ok_tooltip=OK_TOOLTIP)
        self._sketch.currentIndexChanged.connect(self._refresh_validity)
        self._name.textChanged.connect(self._refresh_validity)
        self._remember_empty_min_height()
        self._apply_chrome()
        self._refresh_validity()
        # The open request (fresh-open home); Qt grows it to the layout
        # minimum. 186 px read as cramped (#4614 UXC LOW).
        self.resize(MIN_WIDTH_13PX, max(1, int(self.minimumSizeHint().height())))

    # -- state ---------------------------------------------------------------

    def chosen_sketch(self) -> str:
        data = self._sketch.currentData()
        return str(data[0]) if data else ''

    def _parsed(self):
        """``(spec, note, ok, warning)``. ``note`` is a refusal, or the
        warning line(s) then the ready line; ``warning`` is the leading
        part of ``note`` to paint amber ('' for none)."""
        data = self._sketch.currentData()
        if not data:
            return None, NEED_SKETCH, False, ''
        token, lineno, shown = data
        spec, error, _field = validate_planar_surface_input(
            sketch_token=token, sketch_lineno=lineno,
            name=self._name.text(), sketch_name=shown,
            part=self._part, source=self._base)
        if spec is None:
            return None, error, False, ''
        # The build result depends on the sketch only (the kernel prefix
        # carrying the name is stripped), so cache per sketch.
        key = (token, lineno)
        if key not in self._geo_cache:
            self._geo_cache[key] = preflight_planar_surface_checked(
                self._part, spec, source=self._base)
        refusal, checked = self._geo_cache[key]
        if refusal:
            return None, refusal, False, ''
        if not checked:
            warns = [w for w in (error, UNCHECKED_WARNING.format(
                sketch=shown)) if w]
            # A blank line between stacked warnings keeps them apart.
            warning = '\n\n'.join(warns)
            text = f'{warning}\n{UNCHECKED_NOTE.format(sketch=shown)}'
            return spec, text, True, warning
        ready = READY_NOTE.format(sketch=shown)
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
        if getattr(self, '_keeping_planar_frame', False):
            return
        self._keeping_planar_frame = True
        try:
            if self.isVisible():
                self._cap_note_scroll_to_screen()
                self._keep_frame_on_screen()
                self._cap_note_scroll_to_screen()
        finally:
            self._keeping_planar_frame = False

    def _keep_frame_on_screen(self) -> None:
        """Cap height to availableGeometry, then park the frame inside it."""
        super()._keep_frame_on_screen()
        if not getattr(self, '_keeping_frame', False):
            self._clamp_frame_to_available()

    def _clamp_frame_to_available(self) -> None:
        """Move up/left and cap size so the frame stays in availableGeometry."""
        if getattr(self, '_clamping_planar_frame', False):
            return
        screen = self.screen()
        if screen is None or not self.isVisible():
            return
        self._clamping_planar_frame = True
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
            self._clamping_planar_frame = False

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
            return Refusal(note or NEED_SKETCH)
        return apply_planar_surface_to_window(self._window, selection)


def open_planar_surface_dialog(window):
    """Disabled reason on the status bar, else the modal form."""
    reason = planar_surface_disabled_reason(window)
    if reason:
        return open_clear_dialog(window, None, disabled_reason=reason)
    dialog = PlanarSurfaceDialog(dialog_parent(window), window=window)
    return open_clear_dialog(window, dialog, disabled_reason='')


__all__ = ('OBJECT_NAME', 'PlanarSurfaceDialog', 'open_planar_surface_dialog')
