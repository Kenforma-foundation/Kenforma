"""Shared row fit for the rounding dialogs (Fillet, Chamfer).

Extracted from Chamfer's merged fit (#4147, l39_142) so Fillet sizes itself
the same way (l39_145): after a Type switch or a chrome font change a shown
dialog equals a fresh open of that Type; the word-wrapped schematic note
gets the height its lines need at the granted width, never past the
available screen; under that cap the schematic shrinks to a legible floor,
then hides, and only then does the note scroll. The whole frame, OK /
Cancel included, stays inside availableGeometry; a dialog whose rows side
by side are wider than the screen puts every caption above its field
(l39_445), and only one still wider keeps its minimum width and parks its
left edge at the available left. After a fit the dialog goes back toward the top it had before a fit
moved it, as far as the new size fits on screen (no up-drift on a round
trip).
"""

from __future__ import annotations

from PyQt6.QtCore import QEvent, QRect, Qt
from PyQt6.QtGui import QFont, QFontMetrics
from PyQt6.QtWidgets import (
    QApplication, QFormLayout, QLayout, QScrollArea, QSizePolicy,
)

#: Qt's QWIDGETSIZE_MAX. Restores a schematic that a screen-height cap
#: had pinned shorter so the note could keep every line.
_QWIDGETSIZE_MAX = 16777215

#: Baseline of the lowest top label _RoleSchematic paints ("Vertex + d1,
#: d2, d3" at y=40) and the caption's distance from the bottom edge.
_TOP_LABEL_BASELINE = 40
_CAPTION_BOTTOM_GAP = 8


def schematic_legible_floor(schematic) -> int:
    """The least height at which the schematic's labels stay legible.

    From the painter's own font (11 px, as _RoleSchematic.paintEvent):
    the top label, two text lines of drawing, then the bottom caption, so
    the two labels' text rects never meet (about 90 px).
    """
    font = QFont(schematic.font())
    font.setPixelSize(11)
    metrics = QFontMetrics(font)
    return (_TOP_LABEL_BASELINE + metrics.descent() + 2 * metrics.height()
            + metrics.ascent() + _CAPTION_BOTTOM_GAP)


def schematic_label_rects(schematic):
    """(top label rect, caption rect) as _RoleSchematic paints them."""
    from PyQt6.QtCore import QRect
    font = QFont(schematic.font())
    font.setPixelSize(11)
    metrics = QFontMetrics(font)
    height = schematic.height()
    top = QRect(0, _TOP_LABEL_BASELINE - metrics.ascent(),
                schematic.width(), metrics.height())
    caption_base = height - _CAPTION_BOTTOM_GAP
    caption = QRect(0, caption_base - metrics.ascent(),
                    schematic.width(), metrics.height())
    return top, caption


def clamp_frame_to_available(dialog, *, reset_minimum: bool = False,
                             clamp_width: bool = False,
                             activate: bool = False) -> bool:
    """Keep a shown dialog's frame inside its screen's availableGeometry.

    Move left / up so a grown frame still sits on the screen (never past
    the available left / top); only once the frame is at the available
    origin, shrink the height (and the width with ``clamp_width``) that
    still overflows. ``reset_minimum`` first drops a minimum height (and
    width with ``clamp_width``) the layout copied from an uncropped hint;
    ``activate`` re-runs the layout at the end. False when the dialog is
    hidden or has no screen (nothing done).

    The one copy of the clamp Boolean, Sweep, Sketch Text, Boundary,
    Offset Entities and Sketch Corner used (l39_180). Fillet / Chamfer
    keep the richer RowFitMixin clamp; Hole waits for #4150.
    """
    screen = dialog.screen()
    if screen is None or not dialog.isVisible():
        return False
    if reset_minimum:
        if clamp_width:
            dialog.setMinimumWidth(0)
        dialog.setMinimumHeight(0)
    available = screen.availableGeometry()
    frame = dialog.frameGeometry()
    dx = 0
    dy = 0
    avail_right = available.x() + available.width()
    avail_bottom = available.y() + available.height()
    # Move left / up so the grown frame still sits on the screen.
    if frame.x() + frame.width() > avail_right:
        dx = avail_right - (frame.x() + frame.width())
    if frame.x() + dx < available.x():
        dx = available.x() - frame.x()
    if frame.y() + frame.height() > avail_bottom:
        dy = avail_bottom - (frame.y() + frame.height())
    if frame.y() + dy < available.y():
        dy = available.y() - frame.y()
    if dx or dy:
        dialog.move(dialog.x() + dx, dialog.y() + dy)
        frame = dialog.frameGeometry()
    overflow_x = (frame.x() + frame.width()) - avail_right
    overflow_y = (frame.y() + frame.height()) - avail_bottom
    # Size clamp only after the frame is at the available origin.
    # Shrinking in place would hide a missing move.
    new_w, new_h = dialog.width(), dialog.height()
    if clamp_width and overflow_x > 0 and frame.x() <= available.x():
        chrome_w = max(0, frame.width() - dialog.width())
        new_w = min(new_w, max(1, avail_right - frame.x() - chrome_w))
    if overflow_y > 0 and frame.y() <= available.y():
        chrome_h = max(0, frame.height() - dialog.height())
        new_h = min(new_h, max(1, avail_bottom - frame.y() - chrome_h))
    if new_w != dialog.width() or new_h != dialog.height():
        dialog.resize(new_w, new_h)
    if activate:
        layout = dialog.layout()
        if layout is not None:
            layout.activate()
    return True


def fit_to_font(dialog, **clamp) -> None:
    """A shown dialog takes the size a fresh open at this font gets.

    adjustSize, then clamp_frame_to_available(dialog, **clamp): Qt placed
    the dialog for the pre-grow size, so move it (and clamp) to keep the
    frame and OK / Cancel on the screen. Call it deferred from changeEvent
    on QEvent.Type.FontChange (QTimer.singleShot(0, ...)), as Fillet.
    """
    if not dialog.isVisible():
        return
    dialog.adjustSize()
    clamp_frame_to_available(dialog, **clamp)



def fit_dialog_to_rows(dialog) -> None:
    """Fit a shown rounding dialog to the rows it now shows."""
    if not dialog.isVisible():
        return
    home = dialog._home_top_for_fit()
    dialog._restore_schematic_extent()
    dialog._wrap_rows_to_screen()
    layout = dialog.layout()
    if layout is not None:
        # Drop the heights the layout cached for the old rows' widths.
        layout.invalidate()
    dialog.adjustSize()
    # adjustSize takes the height for the hint's width; held to 2/3 of
    # the screen the dialog is narrower, so the word-wrapped preview
    # needs more lines than that height leaves (the rows then crop or
    # overlap). Give it the height its rows need at the width it got.
    if layout is not None and layout.hasHeightForWidth():
        needed = layout.totalHeightForWidth(dialog.width())
        # Never past the screen: OK / Cancel must stay on it. Cap to
        # the client height that still leaves room for window chrome.
        needed = min(needed, dialog._available_client_height())
        if needed > dialog.height():
            dialog.resize(dialog.width(), needed)
    # Qt placed the dialog for the pre-grow size. Move up (never
    # above the available top), then clamp height, so the frame and
    # the button box stay inside availableGeometry.
    dialog._clamp_frame_to_available()
    dialog._keep_preview_note_visible()
    dialog._clamp_frame_to_available()
    dialog._return_to_home_top(home)
    # Clamp can slide the button box; recap a scroller so it stays
    # above OK / Cancel and the later form rows.
    if getattr(dialog, '_preview_scroll', None) is not None:
        from kenforma.ui.fillet_dialog import _wrapping_note_needed_height
        dialog._apply_scroll_slot_height(
            _wrapping_note_needed_height(dialog._preview))


class RowFitMixin:
    """The fit steps fit_dialog_to_rows runs on a rounding dialog."""

    _preview_scroll_name = 'previewScroll'
    _schematic_hidden_by_fit = False
    _fit_home_top = None
    _fit_last_top = None

    def _home_top_for_fit(self):
        # The top the dialog had before a fit moved it; a top the user
        # (or Qt) set since the last fit starts a new home.
        top = self.frameGeometry().y()
        if self._fit_home_top is None or top != self._fit_last_top:
            return top
        return self._fit_home_top

    def _return_to_home_top(self, home) -> None:
        screen = self.screen()
        frame = self.frameGeometry()
        if screen is not None:
            # As close to the home top as the new size fits on screen.
            available = screen.availableGeometry()
            bottom = available.y() + available.height()
            target = max(available.y(), min(home, bottom - frame.height()))
            if target != frame.y():
                self.move(self.x(), self.y() + (target - frame.y()))
        self._fit_home_top = home
        self._fit_last_top = self.frameGeometry().y()

    def _wrap_rows_to_screen(self) -> None:
        """Captions go above their fields when side by side is too wide.

        Side by side first; if the dialog's least width plus window
        chrome is past the available width (26 px at DPI 144 on a 533
        screen), every row wraps its caption above the field so the
        frame and OK / Cancel fit. Re-run on every fit, so a font shrink
        puts the captions back beside their fields.
        """
        form = getattr(self, '_form', None)
        screen = self.screen()
        if form is None or screen is None:
            return
        side = QFormLayout.RowWrapPolicy.DontWrapRows
        wrap = QFormLayout.RowWrapPolicy.WrapAllRows
        if form.rowWrapPolicy() != side:
            form.setRowWrapPolicy(side)
        form.invalidate()
        layout = self.layout()
        if layout is not None:
            layout.invalidate()
        chrome = 0
        if self.isVisible():
            chrome = max(0, self.frameGeometry().width() - self.width())
        least = self.minimumSizeHint().width() + chrome
        if least > screen.availableGeometry().width():
            form.setRowWrapPolicy(wrap)
            form.invalidate()
            if layout is not None:
                layout.invalidate()

    def _available_client_height(self) -> int:
        screen = self.screen()
        if screen is None:
            return 10**9
        chrome = 0
        if self.isVisible():
            chrome = max(0, self.frameGeometry().height() - self.height())
        return max(1, screen.availableGeometry().height() - chrome)

    def _restore_schematic_extent(self) -> None:
        self._unscroll_preview()
        # A previous cap may have pinned the window to its uncropped
        # minimumSizeHint; drop that so the next clamp can shrink.
        layout = self.layout()
        if layout is not None:
            layout.setSizeConstraint(
                QLayout.SizeConstraint.SetDefaultConstraint)
        self.setMinimumHeight(0)
        self.setMaximumHeight(_QWIDGETSIZE_MAX)
        schematic = getattr(self, '_schematic', None)
        if schematic is None:
            return
        if getattr(self, '_schematic_hidden_by_fit', False):
            self._schematic_hidden_by_fit = False
            preview = getattr(self, '_preview', None)
            if preview is not None and not preview.isHidden():
                schematic.setVisible(True)
        natural = getattr(self, '_schematic_natural_height', 108)
        schematic.setMinimumHeight(natural)
        schematic.setMaximumHeight(_QWIDGETSIZE_MAX)
        preview = getattr(self, '_preview', None)
        if preview is not None:
            preview.setMinimumHeight(0)
            preview.setMaximumHeight(_QWIDGETSIZE_MAX)
            # At DPI 120 / 144 a live font shrink does not always deliver
            # FontChange to the wrapping note, so its cached sizeHint keeps
            # the previous height (FU-7). Re-deliver it so sizeHint matches
            # a fresh open.
            QApplication.sendEvent(preview, QEvent(QEvent.Type.FontChange))
        note = getattr(self, '_note', None)
        if note is not None:
            note.setMaximumHeight(_QWIDGETSIZE_MAX)

    def _clamp_frame_to_available(self) -> None:
        screen = self.screen()
        if screen is None or not self.isVisible():
            return
        # The form layout copies minimumSizeHint onto the window; that
        # hint is the uncropped note and would refuse a screen-height
        # shrink. Clear it before measuring overflow.
        self.setMinimumHeight(0)
        available = screen.availableGeometry()
        frame = self.frameGeometry()
        dx = 0
        dy = 0
        avail_right = available.x() + available.width()
        avail_bottom = available.y() + available.height()
        if frame.x() + frame.width() > avail_right:
            dx = avail_right - (frame.x() + frame.width())
        if frame.x() + dx < available.x():
            dx = available.x() - frame.x()
        # Move up so the grown frame still sits on the screen.
        if frame.y() + frame.height() > avail_bottom:
            dy = avail_bottom - (frame.y() + frame.height())
        if frame.y() + dy < available.y():
            dy = available.y() - frame.y()
        if dx or dy:
            self.move(self.x() + dx, self.y() + dy)
            frame = self.frameGeometry()
        overflow = (frame.y() + frame.height()) - avail_bottom
        # Height clamp only after the frame is at the available top.
        # Shrinking in place would hide a missing y-move.
        if overflow > 0 and frame.y() <= available.y():
            chrome = max(0, frame.height() - self.height())
            max_h = max(1, avail_bottom - frame.y() - chrome)
            if self.height() > max_h:
                self.resize(self.width(), max_h)
        self._keep_buttons_inside_frame()
        # Pin the cap so a later layout pass cannot grow the window
        # back to the uncropped minimumSizeHint (DPI 120 / 144). The
        # default size constraint copies that hint onto minimumSize.
        layout = self.layout()
        if layout is not None:
            layout.setSizeConstraint(QLayout.SizeConstraint.SetNoConstraint)
        cap = self._available_client_height()
        self.setMinimumHeight(0)
        if self.height() > cap:
            self.resize(self.width(), cap)
        self.setMaximumHeight(cap)

    def _keep_buttons_inside_frame(self) -> None:
        buttons = getattr(self, '_buttons', None)
        if buttons is None:
            return
        layout = self.layout()
        if layout is not None:
            layout.activate()
        extra = (buttons.y() + buttons.height()) - self.height()
        if extra > 0:
            self.resize(self.width(), self.height() + extra)
            if layout is not None:
                layout.activate()
            # Growing for the buttons can push the frame off again.
            screen = self.screen()
            if screen is None:
                return
            available = screen.availableGeometry()
            frame = self.frameGeometry()
            avail_bottom = available.y() + available.height()
            overflow = (frame.y() + frame.height()) - avail_bottom
            if overflow > 0:
                dy = -overflow
                if frame.y() + dy < available.y():
                    dy = available.y() - frame.y()
                if dy:
                    self.move(self.x(), self.y() + dy)
                    frame = self.frameGeometry()
                overflow = (frame.y() + frame.height()) - avail_bottom
                if overflow > 0:
                    chrome = max(0, frame.height() - self.height())
                    max_h = max(1, avail_bottom - frame.y() - chrome)
                    if self.height() > max_h:
                        self.resize(self.width(), max_h)

    def _rows_exceed_client(self) -> bool:
        layout = self.layout()
        if layout is None:
            return False
        return layout.totalHeightForWidth(self.width()) > self.height()

    def _preview_slot_widget(self):
        return getattr(self, '_preview_scroll', None) or getattr(
            self, '_preview', None)

    def _slot_rect(self):
        slot = self._preview_slot_widget()
        if slot is None:
            return QRect()
        try:
            return QRect(slot.mapTo(self, slot.rect().topLeft()), slot.size())
        except RuntimeError:
            return QRect()

    def _slot_skips(self, widget) -> bool:
        if widget is None:
            return True
        if widget in {self._preview, getattr(self, '_preview_scroll', None),
                      getattr(self, '_schematic', None)}:
            return True
        # An empty radius/distance note still occupies a form row after a
        # leftover sizeHint; it paints nothing, so it must not steal the
        # wrapping-note slot or count as a label hit.
        note = getattr(self, '_note', None)
        if widget is note:
            text = widget.text() if hasattr(widget, 'text') else ''
            if not text:
                return True
        return False

    def _preview_slot_hits_siblings(self) -> bool:
        slot_r = self._slot_rect()
        if slot_r.isNull():
            return False
        buttons = getattr(self, '_buttons', None)
        if buttons is not None:
            try:
                btn = QRect(
                    buttons.mapTo(self, buttons.rect().topLeft()),
                    buttons.size())
            except RuntimeError:
                btn = None
            if btn is not None and slot_r.intersects(btn):
                return True
        form = getattr(self, '_form', None)
        if form is None:
            return False
        for i in range(form.rowCount()):
            for role in (QFormLayout.ItemRole.LabelRole,
                         QFormLayout.ItemRole.FieldRole):
                item = form.itemAt(i, role)
                widget = item.widget() if item is not None else None
                if self._slot_skips(widget):
                    continue
                try:
                    if not widget.isVisible():
                        continue
                    other = QRect(
                        widget.mapTo(self, widget.rect().topLeft()),
                        widget.size())
                except RuntimeError:
                    continue
                if slot_r.intersects(other):
                    return True
        return False

    def _preview_leaves_its_row(self) -> bool:
        """True when the note covers labels, the buttons, or the client."""
        slot_r = self._slot_rect()
        if slot_r.isNull():
            return False
        if slot_r.y() <= 0:
            return True
        if slot_r.y() + slot_r.height() > self.height():
            return True
        return self._preview_slot_hits_siblings()

    def _note_fits_in_row(self, needed: int) -> bool:
        preview = self._preview
        if preview.height() < needed:
            return False
        if self._rows_exceed_client():
            return False
        if self._preview_leaves_its_row():
            return False
        return True

    def _keep_preview_note_visible(self) -> None:
        """When the screen cap bites, shrink the schematic, not the note.

        Order under the cap: shrink the schematic to its legible floor,
        then hide it, then put the note in a short scroller so every
        line stays reachable and the note never leaves its form row.
        Growing the wrapping note's min-height past the capped client is
        what parked it at (0, 0) over the Type / Faces / Radius labels
        (round-1 UI / UXC). Under the cap, skip that grow.
        """
        preview = getattr(self, '_preview', None)
        if preview is None:
            return
        try:
            visible = preview.isVisible()
        except RuntimeError:
            return
        if not visible:
            return
        layout = self.layout()
        if layout is not None:
            layout.activate()
        from kenforma.ui.fillet_dialog import _wrapping_note_needed_height
        needed = _wrapping_note_needed_height(preview)
        cap = self._available_client_height()
        if self._note_fits_in_row(needed):
            self._unscroll_preview()
            return
        schematic = getattr(self, '_schematic', None)
        short = max(needed - preview.height(), 0)
        if schematic is not None:
            try:
                schematic_visible = schematic.isVisible()
            except RuntimeError:
                schematic_visible = False
            if schematic_visible:
                # Shrink the schematic only down to the height at which its
                # labels stay legible and apart (UXC M1' on #4147).
                floor = schematic_legible_floor(schematic)
                extra = 0
                if layout is not None:
                    extra = max(
                        0, layout.totalHeightForWidth(self.width())
                        - self.height())
                give = min(max(short, extra),
                           max(0, schematic.height() - floor))
                if give:
                    kept = schematic.height() - give
                    schematic.setMinimumHeight(kept)
                    schematic.setMaximumHeight(kept)
                    if layout is not None:
                        layout.activate()
        if self._note_fits_in_row(needed):
            self._unscroll_preview()
            return
        under_cap = (
            self.height() >= cap or self._rows_exceed_client()
        )
        if under_cap:
            # Rows still need more than the capped client: hide the
            # schematic (hand its height back) before scrolling. Growing
            # the wrapping note's min-height past the client is what
            # parked it at (0, 0) over the Type labels (round-1 HIGH).
            self._hide_schematic_for_note(cap)
            if self._note_fits_in_row(needed):
                return
            grow_by = max(0, needed - preview.height())
            can_grow = (
                grow_by > 0
                and not self._rows_exceed_client()
                and (self.height() + grow_by) <= cap
            )
            if can_grow:
                preview.setMinimumHeight(needed)
                if layout is not None:
                    layout.activate()
                if (self._note_fits_in_row(needed)
                        and self.height() <= cap):
                    self._unscroll_preview()
                    return
                preview.setMinimumHeight(0)
                if layout is not None:
                    layout.activate()
            self._scroll_preview(needed)
            return
        if needed > preview.height():
            preview.setMinimumHeight(needed)
            if layout is not None:
                layout.activate()
        if self._note_fits_in_row(needed):
            self._unscroll_preview()
            return
        self._scroll_preview(needed)

    def _hide_schematic_for_note(self, cap: int) -> bool:
        """Hide a schematic held at its legible floor so the note fits.

        Under the cap the schematic has less than its floor: hide it (the
        note says the same in words) before the note scrolls. True when
        the schematic was hidden.
        """
        schematic = getattr(self, '_schematic', None)
        if schematic is None or not schematic.isVisible():
            return False
        schematic.setVisible(False)
        schematic.setMinimumHeight(0)
        schematic.setMaximumHeight(0)
        self._schematic_hidden_by_fit = True
        layout = self.layout()
        if layout is None:
            return True
        layout.activate()
        new_hfw = layout.totalHeightForWidth(self.width())
        # Shrink to the post-hide rows; never grow back to the cap.
        fit = min(new_hfw, cap, self.height())
        self.setMaximumHeight(_QWIDGETSIZE_MAX)
        if self.height() != fit:
            self.resize(self.width(), fit)
        layout.activate()
        return True

    def _collapse_empty_radius_note(self) -> None:
        note = getattr(self, '_note', None)
        if note is None:
            return
        if note.text():
            return
        note.setMinimumHeight(0)
        note.setMaximumHeight(0)

    def _preview_row_top(self) -> int:
        """Y of the wrapping-note form row, from the widgets above it.

        The scroller is created as a dialog child at (0, 0) and only
        receives its form-row geometry after the next layout pass, so
        mapTo of the scroller itself is not usable yet.
        """
        form = getattr(self, '_form', None)
        if form is None:
            return 1
        skip = {self._preview, getattr(self, '_preview_scroll', None)}
        preview_row = None
        for i in range(form.rowCount()):
            field = form.itemAt(i, QFormLayout.ItemRole.FieldRole)
            widget = field.widget() if field is not None else None
            if widget in skip:
                preview_row = i
                break
        if preview_row is None:
            return 1
        bottom = 0
        for i in range(preview_row):
            for role in (QFormLayout.ItemRole.LabelRole,
                         QFormLayout.ItemRole.FieldRole):
                item = form.itemAt(i, role)
                widget = item.widget() if item is not None else None
                if widget is None:
                    continue
                try:
                    if not widget.isVisible() or widget.height() <= 0:
                        continue
                    geom = widget.geometry()
                except RuntimeError:
                    continue
                bottom = max(bottom, geom.y() + geom.height())
        spacing = form.verticalSpacing()
        if spacing < 0:
            spacing = 6
        return bottom + spacing

    def _preview_slot_height(self) -> int:
        """Client pixels left for the note row, above later rows and OK."""
        top = self._preview_row_top()
        bottom = self.height()
        buttons = getattr(self, '_buttons', None)
        if buttons is not None:
            try:
                bottom = min(bottom, buttons.y())
            except RuntimeError:
                pass
        note = getattr(self, '_note', None)
        if note is not None and note.text():
            try:
                if note.isVisible() and note.height() > 0:
                    y = note.y()
                    if y > top:
                        bottom = min(bottom, y)
            except RuntimeError:
                pass
        return max(1, bottom - top)

    def _apply_scroll_slot_height(self, needed: int) -> None:
        scroll = getattr(self, '_preview_scroll', None)
        if scroll is None:
            return
        self._collapse_empty_radius_note()
        layout = self.layout()
        if layout is not None:
            layout.activate()
        slot_h = min(self._preview_slot_height(), needed)
        # Fixed: QFormLayout ignores maximumHeight on a resizable
        # QScrollArea whose inner widget has a huge min-height.
        scroll.setFixedHeight(slot_h)
        if layout is not None:
            layout.activate()
        slot_h = min(self._preview_slot_height(), needed)
        scroll.setFixedHeight(slot_h)
        if layout is not None:
            layout.activate()
        buttons = getattr(self, '_buttons', None)
        if buttons is None:
            return
        try:
            top = scroll.mapTo(self, scroll.rect().topLeft()).y()
            by = buttons.mapTo(self, buttons.rect().topLeft()).y()
        except RuntimeError:
            return
        keep = max(1, by - top)
        if scroll.height() > keep:
            scroll.setFixedHeight(keep)
            if layout is not None:
                layout.activate()

    def _scroll_preview(self, needed: int) -> None:
        preview = self._preview
        form = getattr(self, '_form', None)
        if form is None:
            return
        self._collapse_empty_radius_note()
        # Drop a leftover min-height and temporarily cap the form child
        # so later rows (Radius note, OK) reflow to their real y. Growing
        # the wrapping note past the client is what parked it at (0, 0).
        preview.setMinimumHeight(0)
        preview.setMaximumHeight(max(1, self.height() // 3))
        layout = self.layout()
        if layout is not None:
            layout.activate()
        scroll = self._preview_scroll
        if scroll is None:
            scroll = QScrollArea(self)
            scroll.setObjectName(self._preview_scroll_name)
            scroll.setWidgetResizable(True)
            scroll.setFrameShape(QScrollArea.Shape.NoFrame)
            scroll.setHorizontalScrollBarPolicy(
                Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
            scroll.setVerticalScrollBarPolicy(
                Qt.ScrollBarPolicy.ScrollBarAsNeeded)
            scroll.setFocusPolicy(Qt.FocusPolicy.NoFocus)
            scroll.setSizePolicy(
                QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Fixed)
            form.replaceWidget(preview, scroll)
            scroll.setWidget(preview)
            preview.show()
            self._preview_scroll = scroll
        self._apply_scroll_slot_height(needed)
        preview.setMinimumHeight(needed)
        preview.setMaximumHeight(_QWIDGETSIZE_MAX)
        self._apply_scroll_slot_height(needed)

    def _unscroll_preview(self) -> None:
        scroll = getattr(self, '_preview_scroll', None)
        if scroll is None:
            return
        preview = self._preview
        form = getattr(self, '_form', None)
        # takeWidget keeps the note alive; setWidget(None) would delete it.
        try:
            taken = scroll.takeWidget()
        except RuntimeError:
            taken = None
        if taken is not None:
            preview = taken
        scroll.setMinimumHeight(0)
        scroll.setMaximumHeight(_QWIDGETSIZE_MAX)
        if form is not None:
            form.replaceWidget(scroll, preview)
        else:
            preview.setParent(self)
        preview.setMinimumHeight(0)
        preview.setMaximumHeight(_QWIDGETSIZE_MAX)
        preview.show()
        scroll.hide()
        scroll.deleteLater()
        self._preview_scroll = None
