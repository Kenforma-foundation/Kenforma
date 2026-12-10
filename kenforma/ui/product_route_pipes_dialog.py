"""
kenforma.ui.product_route_pipes_dialog
======================================
Ctrl+K Route Pipes… form. It is the Pipe Run… form (same size,
schedule, elbow and bend fields, same 533 px note and scroll fit) with
a lines table instead of a points table: each row is a start point and
direction and an end point and direction, in the file's length unit.

Typing is checked live (cells, bend radius, and the kernel's own size
and bend refusals on a probe run), so OK is off until every row reads.
OK routes every line around the part's solid box and the other lines,
runs every pipe run on a copy, then writes all of them in one undo
step. A routing refusal stays in the note and writes nothing. Cancel /
Esc write nothing.
"""

from __future__ import annotations

from PyQt6 import sip
from PyQt6.QtCore import Qt
from PyQt6.QtGui import QFontMetrics
from PyQt6.QtWidgets import (
    QAbstractItemView, QFormLayout, QHeaderView, QLabel, QLayout,
    QSizePolicy, QStyle, QWidget,
)

from kenforma.ui.picking import Refusal
from kenforma.ui.product_clear_dialog_base import (
    dialog_parent, open_clear_dialog,
)
from kenforma.ui.product_pipe_run import AUTO_PREFIX, unit_label
from kenforma.ui.product_pipe_run_dialog import PipeRunDialog
from kenforma.ui.product_route_pipes import (
    DIR_TOOLTIP,
    TITLE_ROUTE_PIPES,
    apply_route_pipes_to_window,
    disabled_reason,
    next_line,
    ready_note,
    seed_line,
    validate,
)

OBJECT_NAME = 'RoutePipesDialog'
OK_TOOLTIP = (
    'Route every line, then add one pipe run per line to the part '
    '(one undo step).')
MIN_LINES = 1
COLUMNS = 4


class RoutePipesDialog(PipeRunDialog):
    """N ``part.pipe_run(...)`` lines from a routed table. Create only."""

    def __init__(self, parent=None, *, window):
        super().__init__(parent, window=window)
        self._dress_form()
        if getattr(self, '_ok', None) is not None:
            self._ok.setToolTip(OK_TOOLTIP)
        self._fit_points_height()
        self._refresh_validity()

    def _dress_form(self) -> None:
        """Swap the Pipe Run form's copy for this form's, once.

        Runs from the first ``_seed_points`` call, inside the Pipe Run
        constructor and before its ``_apply_chrome``, so the sizes the
        chrome pass takes already see this form's buttons and labels
        (a fresh 26 px open then matches a live 13 -> 26 px grow).
        """
        if getattr(self, '_dressed', False):
            return
        self._dressed = True
        unit = unit_label(self._unit)
        self.setObjectName(OBJECT_NAME)
        self.setWindowTitle(TITLE_ROUTE_PIPES.rstrip('\u2026'))
        self._route.hide()
        self._route.setEnabled(False)
        self._add.setText('A&dd line')
        self._add.setObjectName(OBJECT_NAME + 'AddLine')
        self._remove.setText('&Remove line')
        self._remove.setObjectName(OBJECT_NAME + 'RemoveLine')
        self._points.setObjectName(OBJECT_NAME + 'Lines')
        self._points.setAccessibleName(f'Lines ({unit})')
        # One text line per row at every width: a wrapped cell made the
        # row height depend on the column width at the moment of the
        # font change, so a live 13 -> 26 -> 13 px return kept a taller
        # table than a fresh 13 px open.
        self._points.setWordWrap(False)
        self._points.setTextElideMode(Qt.TextElideMode.ElideNone)
        self._points.setHorizontalScrollBarPolicy(
            Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        self._points.setHorizontalScrollMode(
            QAbstractItemView.ScrollMode.ScrollPerPixel)
        self._name.setAccessibleName('Name prefix')
        self._name.setPlaceholderText(f'{AUTO_PREFIX}<n>')
        self._name.setToolTip(
            'Each line is named this prefix plus its row number. Leave '
            'it empty for the next free PipeRun names.')
        self._relabel(self._name, 'Na&me prefix')
        self._place_lines_table()
        self._note.setAccessibleName('Route pipes status')

    def _relabel(self, field, text) -> None:
        for form in self.findChildren(QFormLayout):
            label = form.labelForField(field)
            if isinstance(label, QLabel):
                label.setText(text)
                return

    def _place_lines_table(self) -> None:
        """Give the lines table its own full-width row below the form.

        In Pipe Run the table sits in the form's field column, so four
        stretched columns are ~42 px at 13 px and clip both the seed
        and the headers. Taking the holder out of the form lets Start
        and End size to their content, stretch leftover width, and
        scroll horizontally when they still do not fit.
        """
        holder = self._points.parentWidget()
        if holder is None:
            return
        form = None
        for layout in self.findChildren(QFormLayout):
            if layout.labelForField(holder) is not None:
                form = layout
                break
        if form is None:
            return
        taken = form.takeRow(holder)
        label = None
        if taken.labelItem is not None:
            label = taken.labelItem.widget()
        unit = unit_label(self._unit)
        if isinstance(label, QLabel):
            label.setText(f'&Lines ({unit})')
            label.setBuddy(self._points)
            column = holder.layout()
            if column is not None:
                column.insertWidget(0, label)
        holder.setSizePolicy(
            QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        root = self.layout()
        if root is None:
            return
        insert_at = root.count()
        for i in range(root.count()):
            item = root.itemAt(i)
            if item is not None and item.layout() is form:
                insert_at = i + 1
                break
        root.insertWidget(insert_at, holder)

    # -- the lines table ---------------------------------------------------

    def _shape_table(self) -> None:
        table = self._points
        if table.columnCount() != COLUMNS:
            table.setColumnCount(COLUMNS)
        unit = unit_label(self._unit)
        table.setHorizontalHeaderLabels(
            [f'Start ({unit})', 'Start dir', f'End ({unit})', 'End dir'])
        header = table.horizontalHeader()
        header.setStretchLastSection(False)
        header.setTextElideMode(Qt.TextElideMode.ElideNone)
        for col in (1, 3):
            item = table.horizontalHeaderItem(col)
            if item is not None:
                item.setToolTip(DIR_TOOLTIP)
        self._fit_column_widths()

    def _column_content_widths(self):
        """Content widths for every column, independent of the viewport.

        Measure header and cell text with QFontMetrics plus the style's
        cell/header padding. Do not read the current section size: a
        previous stretch or a 26 px live pass would become the floor.
        """
        table = self._points
        header = table.horizontalHeader()
        header.setStretchLastSection(False)
        cell_fm = QFontMetrics(table.font())
        header_fm = QFontMetrics(header.font())
        style = table.style()
        cell_pad = header_pad = 0
        if style is not None:
            cell_pad = 2 * int(style.pixelMetric(
                QStyle.PixelMetric.PM_FocusFrameHMargin, None, table) or 0)
            header_pad = 2 * int(style.pixelMetric(
                QStyle.PixelMetric.PM_HeaderMargin, None, header) or 0)
        needed = []
        for col in range(COLUMNS):
            width = 1
            item = table.horizontalHeaderItem(col)
            if item is not None:
                width = max(
                    width,
                    int(header_fm.horizontalAdvance(item.text())) + header_pad)
            for row in range(table.rowCount()):
                cell = table.item(row, col)
                if cell is not None:
                    width = max(
                        width,
                        int(cell_fm.horizontalAdvance(cell.text())) + cell_pad)
            needed.append(width)
        return needed

    def _table_need_width(self, needed) -> int:
        """Column sum + vertical header + table frame."""
        table = self._points
        total = sum(int(w) for w in needed) + 2 * int(table.frameWidth())
        margins = table.contentsMargins()
        total += int(margins.left()) + int(margins.right())
        vheader = table.verticalHeader()
        if vheader is not None and not vheader.isHidden():
            total += max(int(vheader.sizeHint().width()),
                         int(vheader.width()), 1)
        return total

    def _viewport_room(self) -> int:
        """Width available for the four columns.

        Subtract the vertical header once from the dialog inner width,
        not from ``viewport().width()`` (that already excludes it).
        Prefer that inner width when the viewport is still a pre-resize
        hint, so Start/End stretch to what the dialog will show.
        """
        table = self._points
        vheader = table.verticalHeader()
        vhw = 0
        if vheader is not None and not vheader.isHidden():
            vhw = max(int(vheader.sizeHint().width()), int(vheader.width()), 1)
        frame = 2 * int(table.frameWidth())
        from_dialog = (int(self.width()) - int(self._dialog_pad())
                       - vhw - frame)
        scroll = getattr(self, '_body_scroll', None)
        if scroll is not None:
            from_dialog -= 2 * int(scroll.frameWidth())
        vp = int(table.viewport().width())
        if from_dialog > 0 and vp > 0:
            return max(min(int(vp), int(from_dialog)), 1)
        if from_dialog > 0:
            return max(int(from_dialog), 1)
        return max(vp, 1)

    def _apply_table_min_width(self, needed) -> None:
        """Grow the dialog to the table's need, clamped to the screen.

        Horizontal scroll is then only for a narrow screen (533 px),
        not every fresh open. The table's minimum width is the column
        sum plus its header and frame, so chrome's layout floor
        includes the table instead of shrinking to the form fields.
        """
        table = self._points
        table_need = self._table_need_width(needed)
        max_w = int(self._max_available_width())
        pad = int(self._dialog_pad())
        scroll = getattr(self, '_body_scroll', None)
        scroll_pad = 2 * int(scroll.frameWidth()) if scroll is not None else 0
        max_table = max(1, max_w - pad - scroll_pad)
        table.setMinimumWidth(min(int(table_need), max_table))
        need = min(int(table_need) + pad + scroll_pad, max_w)
        need = max(1, int(need))
        self.setMinimumWidth(need)
        width = int(self.width())
        user = int(getattr(self, '_user_width', 0) or 0)
        should_resize = width < need or (
            getattr(self, '_font_refitting', False)
            and not user
            and width != need)
        if should_resize:
            root = self.layout()
            if root is not None:
                root.setSizeConstraint(QLayout.SizeConstraint.SetNoConstraint)
            self.resize(need, max(int(self.height()), 1))
            if root is not None:
                root.setSizeConstraint(QLayout.SizeConstraint.SetMinimumSize)
                root.activate()

    def _distribute_columns(self, needed) -> None:
        """Start/End size to content and stretch leftover; else H-scroll."""
        table = self._points
        header = table.horizontalHeader()
        header.setSectionResizeMode(1, QHeaderView.ResizeMode.Fixed)
        header.setSectionResizeMode(3, QHeaderView.ResizeMode.Fixed)
        header.setSectionResizeMode(0, QHeaderView.ResizeMode.Interactive)
        header.setSectionResizeMode(2, QHeaderView.ResizeMode.Interactive)
        table.setColumnWidth(1, needed[1])
        table.setColumnWidth(3, needed[3])
        room = self._viewport_room()
        total = needed[0] + needed[1] + needed[2] + needed[3]
        if room < total:
            extra = total - room
            at_screen = int(self.width()) >= int(self._max_available_width())
            if at_screen and extra > 0:
                w0 = needed[0] - extra // 2
                w2 = needed[2] - extra + extra // 2
                cell_fm = QFontMetrics(table.font())
                t0 = table.item(0, 0)
                t2 = table.item(0, 2)
                floor0 = int(cell_fm.horizontalAdvance(
                    t0.text() if t0 is not None else ''))
                floor2 = int(cell_fm.horizontalAdvance(
                    t2.text() if t2 is not None else ''))
                if w0 >= floor0 and w2 >= floor2:
                    table.setColumnWidth(0, w0)
                    table.setColumnWidth(2, w2)
                    return
            table.setColumnWidth(0, needed[0])
            table.setColumnWidth(2, needed[2])
            return
        extra = room - total
        table.setColumnWidth(0, needed[0] + extra // 2)
        table.setColumnWidth(2, needed[2] + extra - extra // 2)

    def _fit_column_widths(self) -> None:
        """Start/End size to content and stretch; scroll if they still clip.

        Marked ``_fitting`` so chrome does not record the resize as a
        user width (that made live 13→26→13 miss a fresh 13 px open).
        """
        table = self._points
        if table.columnCount() != COLUMNS:
            return
        if getattr(self, '_fitting_columns', False):
            return
        self._fitting_columns = True
        was_fitting = bool(getattr(self, '_fitting', False))
        self._fitting = True
        try:
            needed = self._column_content_widths()
            self._apply_table_min_width(needed)
            layout = self.layout()
            if layout is not None:
                layout.activate()
            self._distribute_columns(needed)
        finally:
            self._fitting = was_fitting
            self._fitting_columns = False

    def resizeEvent(self, event):  # noqa: N802
        super().resizeEvent(event)
        if getattr(self, '_points', None) is None:
            return
        self._fit_column_widths()

    def _seed_points(self) -> None:
        self._dress_form()
        self._shape_table()
        row = seed_line(
            self._part, self._nps.currentData(),
            self._schedule.currentData(), self._elbow.currentData(),
            self._bend.text(), self._unit)
        self._apply_seed((row,))

    def _apply_seed(self, seed) -> None:
        table = self._points
        table.blockSignals(True)
        try:
            table.setRowCount(0)
            for texts in seed:
                self._append_row(tuple(texts))
        finally:
            table.blockSignals(False)
        self._fit_points_height()
        self._seeded_rows = self._rows()

    def _maybe_reseed(self, *_a, **_k) -> bool:
        """Re-seed the one default line while it is untouched.

        Takes and ignores the Pipe Run form's refill arguments, since
        this form has no Auto-route fill to redo.
        """
        stored = getattr(self, '_seeded_rows', None)
        if stored is None or self._rows() != stored:
            return False
        self._seed_points()
        return True

    def _apply_chrome(self) -> None:
        """Fit the table before showEvent records the 13 px home."""
        super()._apply_chrome()
        self._fit_column_widths()

    def showEvent(self, event):  # noqa: N802
        super().showEvent(event)
        if not self._font_is_above_13px():
            self._push_dialog_font()
            self._fit_points_height()
        else:
            self._fit_column_widths()
        if (not self._font_is_above_13px()
                and not int(getattr(self, '_user_width', 0) or 0)):
            self._home_geom = (int(self.width()), int(self.height()))

    def _prefer_unwrapped_width(self) -> None:
        """Size the dialog to the table as well as the form fields."""
        super()._prefer_unwrapped_width()
        if getattr(self, '_points', None) is None:
            return
        if self._points.columnCount() != COLUMNS:
            return
        self._apply_table_min_width(self._column_content_widths())

    def _mark_font_refit(self) -> None:
        """At 13 px hold the guard on this turn only (no posted timer).

        Above 13 px keep chrome's posted clear: nothing on this side
        clears the guard there, and a stuck guard drops a user drag
        and a screen-change refit at 26 px.
        """
        if self._font_is_above_13px():
            super()._mark_font_refit()
            return
        self._font_refitting = True
        self._font_refit_gen = int(getattr(self, '_font_refit_gen', 0)) + 1

    def _clear_font_refit(self, gen: int) -> None:
        if int(getattr(self, '_font_refit_gen', 0)) != gen:
            return
        self._font_refitting = False

    def _push_dialog_font(self) -> None:
        """Give every child this dialog's font before a 13 px measure.

        FontChange can land on the dialog before the table, so a
        live 26→13 fit would still see 26 px row heights.
        """
        font = getattr(self, '_chrome_font', None) or self.font()
        for w in self.findChildren(QWidget):
            w.setFont(font)
            w.ensurePolished()

    def _take_first_home(self) -> None:
        """Size to a fresh 13 px open and record home on this turn.

        Chrome posts this for the next event turn. Doing the fit here
        (and from ``_relayout_for_font``) means that later call is a
        no-op once home is set, so it cannot race the size.
        """
        if sip.isdeleted(self) or not self.isVisible():
            return
        self._first_home_posted = True
        if self._font_is_above_13px():
            return
        user = int(getattr(self, '_user_width', 0) or 0)
        self._relayouting = True
        self._height_to_home = True
        try:
            self._push_dialog_font()
            if getattr(self, '_home_geom', None) is None:
                self._resize_like_fresh_open()
            self._fit_points_height()
        finally:
            self._height_to_home = False
            self._relayouting = False
        if getattr(self, '_home_geom', None) is None and not user:
            self._home_geom = (int(self.width()), int(self.height()))
        elif not user:
            home = self._home_geom
            if home is not None and int(home[1]) > 1:
                was = bool(getattr(self, '_fitting', False))
                self._fitting = True
                try:
                    self.resize(int(home[0]), int(home[1]))
                finally:
                    self._fitting = was
        self._shown_at_13 = True
        self._font_refitting = False

    def _relayout_for_font(self, from_resize=False) -> None:
        super()._relayout_for_font(from_resize=from_resize)
        if self.isVisible() and not self._font_is_above_13px():
            self._take_first_home()
            self._height_to_home = True
            try:
                self._fit_points_height()
            finally:
                self._height_to_home = False
            self._font_refitting = False

    def _snap_width_to_home(self) -> None:
        """Chrome returns early when width already matches home.

        That left a 26 px table height (386 vs 371) on a live 13→26→13
        trip. Re-fit the table after the snap so height matches too.
        """
        super()._snap_width_to_home()
        if getattr(self, '_syncing_height', False):
            return
        self._syncing_height = True
        self._height_to_home = True
        try:
            self._fit_points_height()
        finally:
            self._height_to_home = False
            self._syncing_height = False

    def _resize_like_fresh_open(self) -> None:
        """Fit at the current font, then size, then stretch to the viewport.

        Table row height is fitted before the layout floor is measured
        so a 26 px min does not keep the 13 px home tall.
        """
        if not self._font_is_above_13px():
            self._push_dialog_font()
        table = getattr(self, '_points', None)
        if table is not None:
            table.setMinimumHeight(0)
            table.setMaximumHeight(16777215)
        super()._fit_points_height()
        self._fit_column_widths()
        super()._resize_like_fresh_open()
        self._fit_column_widths()
        self._sync_height_to_table()

    def _sync_height_to_table(self) -> None:
        """Drop leftover 26 px frame height after the table re-fits.

        Chrome's snap uses ``max(current height, home)`` and
        SetMinimumSize can clamp a shrink, so this turn drops both.
        A 13 px font return with a recorded home uses that height
        (live 13→26→13 == a fresh 13 px open).
        """
        if int(getattr(self, '_user_width', 0) or 0):
            return
        root = self.layout()
        if root is None:
            return
        was_constraint = root.sizeConstraint()
        root.setSizeConstraint(QLayout.SizeConstraint.SetNoConstraint)
        self.setMinimumHeight(0)
        try:
            root.invalidate()
            root.activate()
            need_h = max(int(root.totalMinimumSize().height()), 1)
            home = getattr(self, '_home_geom', None)
            if (getattr(self, '_height_to_home', False)
                    and home is not None and int(home[1]) > 1
                    and not self._font_is_above_13px()):
                need_h = int(home[1])
            screen = self.screen()
            if screen is not None:
                frame = self.frameGeometry()
                chrome_h = max(0, int(frame.height()) - int(self.height()))
                max_h = max(
                    1, int(screen.availableGeometry().height()) - chrome_h)
                need_h = min(need_h, max_h)
            if int(self.height()) == need_h:
                return
            was = bool(getattr(self, '_fitting', False))
            self._fitting = True
            try:
                self.resize(int(self.width()), need_h)
            finally:
                self._fitting = was
        finally:
            root.setSizeConstraint(was_constraint)
            root.activate()

    def _fit_points_height(self) -> None:
        if not self._font_is_above_13px():
            self._push_dialog_font()
            table = getattr(self, '_points', None)
            if table is not None:
                table.setMinimumHeight(0)
                table.setMaximumHeight(16777215)
        super()._fit_points_height()
        self._fit_column_widths()
        self._remove.setEnabled(self._points.rowCount() > MIN_LINES)
        self._sync_height_to_table()
        self._font_refitting = False

    def _on_points_changed(self, *_a) -> None:
        super()._on_points_changed(*_a)
        self._fit_column_widths()

    def _add_point(self) -> None:
        self._lock_seed()
        rows = self._rows()
        row = next_line(rows, self._nps.currentData(),
                        self._schedule.currentData(),
                        self._elbow.currentData(), self._bend.text(),
                        self._unit) or ('0, 0, 0', '+X', '300, 0, 0', '-X')
        self._points.blockSignals(True)
        try:
            self._append_row(row)
        finally:
            self._points.blockSignals(False)
        self._fit_points_height()
        self._points.setCurrentCell(self._points.rowCount() - 1, 0)
        self._refresh_validity()

    def _remove_point(self) -> None:
        if self._points.rowCount() <= MIN_LINES:
            return
        self._lock_seed()
        row = self._points.currentRow()
        if row < 0:
            row = self._points.rowCount() - 1
        self._points.removeRow(row)
        self._fit_points_height()
        self._refresh_validity()

    def _auto_route(self, *_a, **_k) -> None:
        """No Auto-route button here: OK routes every line."""
        return

    def _rows(self) -> tuple:
        out = []
        for r in range(self._points.rowCount()):
            cells = []
            for c in range(COLUMNS):
                item = self._points.item(r, c)
                cells.append(item.text() if item is not None else '')
            out.append(tuple(cells))
        return tuple(out)

    # -- validity ------------------------------------------------------------

    def _parsed(self):
        spec, error = validate(
            self._rows(), self._nps.currentData(),
            self._schedule.currentData(), self._elbow.currentData(),
            self._bend.text(), self._name.text(), self._unit)
        return spec, error, ''

    def _refresh_validity_body(self) -> None:
        overridden = bool(self._bend.text().strip())
        self._elbow.setEnabled(not overridden)
        self._elbow.setToolTip(
            'The bend radius sets every bend, so the elbow is not used.'
            if overridden else '')
        spec, error, _field = self._parsed()
        if spec is not None:
            self.set_status(ready_note(spec), informational=True)
        else:
            self.set_status(error)
        if getattr(self, '_ok', None) is not None:
            self._ok.setEnabled(spec is not None)

    # -- commit --------------------------------------------------------------

    def _apply(self, selection):
        if selection is None:
            _spec, error, _field = self._parsed()
            return Refusal(error or 'Fill in the lines first.')
        return apply_route_pipes_to_window(self._window, selection)

    def commit(self) -> bool:
        frame = self.frameGeometry()
        self._anchored_bottom = (
            frame.y() + frame.height() if self.isVisible() else None)
        try:
            done = super().commit()
            if not done:
                self._keep_bottom_edge()
                self._keep_frame_on_screen()
            return done
        finally:
            self._anchored_bottom = None


def open_route_pipes_dialog(window):
    """Disabled reason on the status bar, else the modal form."""
    reason = disabled_reason(window)
    if reason:
        return open_clear_dialog(window, None, disabled_reason=reason)
    dialog = RoutePipesDialog(dialog_parent(window), window=window)
    return open_clear_dialog(window, dialog, disabled_reason='')
