"""
kenforma.ui.product_pipe_run_dialog
===================================
Ctrl+K Pipe Run… form on :class:`ClearDialogBase`.

Size and schedule list every pair the kenforma.pipe table carries.
Points are typed in the file's length unit and seed from the part's
size. Every run refusal is the kernel's own, found by running
``Part.pipe_run`` on a copy, so OK is enabled exactly when the line it
writes would build. The note sits in a scroll area so OK / Cancel stay
on screen while the note keeps heightForWidth. OK is the only write
(one undo step); Cancel / Esc write nothing.
"""

from __future__ import annotations

from PyQt6.QtCore import QEvent, Qt
from PyQt6.QtGui import QFontInfo
from PyQt6.QtWidgets import (
    QAbstractItemView, QApplication, QFormLayout, QHBoxLayout, QHeaderView, QLabel,
    QLayout, QLineEdit, QPushButton, QSizePolicy, QTableWidget, QTableWidgetItem,
    QVBoxLayout, QWidget,
)

from kenforma.ui.picking import Refusal
from kenforma.ui.product_clear_dialog_base import (
    ClearDialogBase, ElidedComboBox, dialog_parent, open_clear_dialog,
)
from kenforma.ui.product_extrude_conditions import current_source
from kenforma.ui.product_name_warning import WarningNoteMixin
from kenforma.ui.product_pipe_run import (
    AUTO_ROUTE_FILLED,
    AUTO_ROUTE_REFILLED,
    AUTO_ROUTE_REFILLED_ELBOW,
    AUTO_ROUTE_REFILLED_SCHEDULE,
    AUTO_ROUTE_UNCHANGED_SCHEDULE,
    AUTO_ROUTE_TEXT,
    AUTO_ROUTE_TOOLTIP,
    DEFAULT_NPS,
    DEFAULT_SCHEDULE,
    ELBOWS,
    TITLE_PIPE_RUN,
    apply_pipe_run_to_window,
    auto_name,
    auto_route,
    auto_route_replaced,
    auto_route_seed,
    disabled_reason,
    file_unit,
    nps_label,
    nps_values,
    schedule_label,
    schedules_for,
    summary_line,
    through_solid_note,
    unit_label,
    validate,
    window_part,
)

OBJECT_NAME = 'PipeRunDialog'
OK_TOOLTIP = 'Add the pipe run to the part (one undo step).'
ELBOW_TEXT = {'LR': 'Long radius (LR)', 'SR': 'Short radius (SR)'}
ELBOW_OVERRIDDEN = 'The bend radius sets every bend, so the elbow is not used.'
MIN_POINTS = 2


def _fmt(value: float) -> str:
    return f'{float(value):g}'


class PipeRunDialog(WarningNoteMixin, ClearDialogBase):
    """One ``part.pipe_run(...)`` line. Create only."""

    def __init__(self, parent=None, *, window):
        super().__init__(parent)
        self._window = window
        self._base = current_source(window)
        self._part = window_part(window)
        self._unit = file_unit(window)
        self._seeded_rows = None
        self._filled_rows = None
        unit = unit_label(self._unit)
        self.setObjectName(OBJECT_NAME)
        self.setWindowTitle(TITLE_PIPE_RUN.rstrip('\u2026'))
        root, form = self._root_layout(), QFormLayout()
        form.setFieldGrowthPolicy(
            QFormLayout.FieldGrowthPolicy.ExpandingFieldsGrow)

        self._name = QLineEdit()
        self._name.setObjectName(OBJECT_NAME + 'Name')
        self._name.setAccessibleName('Name')
        self._name.setPlaceholderText(auto_name(self._part))
        self._name.setSizePolicy(
            QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self._row(form, 'Na&me', self._name)

        self._nps = ElidedComboBox()
        self._nps.setObjectName(OBJECT_NAME + 'Size')
        self._nps.setAccessibleName('Nominal pipe size')
        for nps in nps_values():
            self._nps.addItem(f'NPS {nps_label(nps)}', nps)
        self._nps.setCurrentIndex(
            max(0, self._nps.findData(float(DEFAULT_NPS))))
        self._row(form, '&NPS', self._nps)

        self._schedule = ElidedComboBox()
        self._schedule.setObjectName(OBJECT_NAME + 'Schedule')
        self._schedule.setAccessibleName('Schedule')
        self._row(form, 'Sc&hedule', self._schedule)
        self._fill_schedules(DEFAULT_SCHEDULE)

        self._elbow = ElidedComboBox()
        self._elbow.setObjectName(OBJECT_NAME + 'Elbow')
        self._elbow.setAccessibleName('Elbow')
        for kind in ELBOWS:
            self._elbow.addItem(ELBOW_TEXT[kind], kind)
        self._row(form, '&Elbow', self._elbow)

        self._bend = QLineEdit()
        self._bend.setObjectName(OBJECT_NAME + 'BendRadius')
        self._bend.setAccessibleName(f'Bend radius ({unit})')
        self._bend.setPlaceholderText('Elbow radius')
        self._bend.setSizePolicy(
            QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self._row(form, f'&Bend radius ({unit})', self._bend)

        self._points = QTableWidget(0, 3)
        self._points.setObjectName(OBJECT_NAME + 'Points')
        self._points.setAccessibleName(f'Points ({unit})')
        self._points.setHorizontalHeaderLabels(['X', 'Y', 'Z'])
        self._points.horizontalHeader().setSectionResizeMode(
            QHeaderView.ResizeMode.Stretch)
        self._points.setVerticalScrollBarPolicy(
            Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self._points.setHorizontalScrollBarPolicy(
            Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self._points.setSelectionBehavior(
            QAbstractItemView.SelectionBehavior.SelectRows)
        self._points.setSizePolicy(
            QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self._add = QPushButton('A&dd point')
        self._add.setObjectName(OBJECT_NAME + 'AddPoint')
        self._remove = QPushButton('&Remove point')
        self._remove.setObjectName(OBJECT_NAME + 'RemovePoint')
        self._route = QPushButton(AUTO_ROUTE_TEXT)
        self._route.setObjectName(OBJECT_NAME + 'AutoRoute')
        self._route.setToolTip(AUTO_ROUTE_TOOLTIP)
        self._route.setAutoDefault(False)
        rows = QHBoxLayout()
        rows.setContentsMargins(0, 0, 0, 0)
        rows.addWidget(self._add)
        rows.addWidget(self._remove)
        rows.addWidget(self._route)
        rows.addStretch(1)
        holder = QWidget()
        column = QVBoxLayout(holder)
        column.setContentsMargins(0, 0, 0, 0)
        column.addWidget(self._points)
        column.addLayout(rows)
        points_label = QLabel(f'&Points ({unit})')
        points_label.setBuddy(self._points)
        form.addRow(points_label, holder)
        root.addLayout(form)

        self._install_note(
            root, name=OBJECT_NAME + 'Note',
            accessible='Pipe run status', scroll=True, selectable=True)
        self._note.setTextFormat(Qt.TextFormat.PlainText)
        self._install_buttons(root, ok_tooltip=OK_TOOLTIP)

        self._seed_points()
        self._name.textChanged.connect(self._refresh_validity)
        self._nps.currentIndexChanged.connect(self._on_size)
        self._schedule.currentIndexChanged.connect(self._on_schedule)
        self._elbow.currentIndexChanged.connect(self._on_elbow)
        self._bend.textChanged.connect(self._on_bend)
        self._points.itemChanged.connect(self._on_points_changed)
        self._add.clicked.connect(self._add_point)
        self._remove.clicked.connect(self._remove_point)
        self._route.clicked.connect(self._auto_route)
        self._remember_empty_min_height()
        self._apply_chrome()
        self._refresh_validity()

    # -- building ----------------------------------------------------------

    @staticmethod
    def _row(form, text, field) -> None:
        label = QLabel(text)
        label.setBuddy(field)
        form.addRow(label, field)

    def _fill_schedules(self, keep) -> None:
        nps = self._nps.currentData()
        self._schedule.blockSignals(True)
        try:
            self._schedule.clear()
            for schedule in schedules_for(nps):
                self._schedule.addItem(schedule_label(schedule), schedule)
            index = -1
            for i in range(self._schedule.count()):
                if self._schedule.itemData(i) == keep and \
                        type(self._schedule.itemData(i)) is type(keep):
                    index = i
            if index < 0:
                for i in range(self._schedule.count()):
                    if self._schedule.itemData(i) == 40 and \
                            isinstance(self._schedule.itemData(i), int):
                        index = i
            self._schedule.setCurrentIndex(max(0, index))
        finally:
            self._schedule.blockSignals(False)

    def _seed_points(self) -> None:
        from kenforma.ui.sweep_dialog import polyline_seed
        seed = auto_route_seed(
            self._part, self._nps.currentData(),
            self._schedule.currentData(), self._elbow.currentData(),
            self._bend.text(), self._unit)
        if seed is None:
            try:
                seed = polyline_seed(self._part, self._unit)
            except Exception:
                seed = ((0.0, 0.0, 0.0), (40.0, 0.0, 15.0))
        self._apply_seed(seed)

    def _apply_seed(self, seed) -> None:
        table = self._points
        table.blockSignals(True)
        try:
            table.setRowCount(0)
            for point in seed:
                self._append_row(tuple(_fmt(v) for v in point))
        finally:
            table.blockSignals(False)
        self._fit_points_height()
        self._seeded_rows = self._rows()

    def _maybe_reseed(self, refill=None) -> bool:
        """Refresh the solid-aware seed when the table is still that seed.

        When the table is still an Auto-route fill made from the
        untouched seed, the ports were placed by the app, so a size or
        schedule or elbow change routes again from a fresh seed (not a
        Bend radius keystroke: ``refill`` is None there). The table is
        replaced only when that route succeeds. ``refill`` is the
        filled-again copy for that trigger. Returns True when it
        routed or refused (the note is then already set).
        """
        stored = getattr(self, '_seeded_rows', None)
        if stored is None:
            filled = getattr(self, '_filled_rows', None)
            if not refill or filled is None or self._rows() != filled:
                return False
            seed = auto_route_seed(
                self._part, self._nps.currentData(),
                self._schedule.currentData(), self._elbow.currentData(),
                self._bend.text(), self._unit)
            if seed is None:
                return False
            typed = tuple(tuple(_fmt(v) for v in p) for p in seed)
            self._auto_route(refill=refill, typed=typed)
            return True
        if self._rows() != stored:
            return False
        seed = auto_route_seed(
            self._part, self._nps.currentData(),
            self._schedule.currentData(), self._elbow.currentData(),
            self._bend.text(), self._unit)
        if seed is None:
            return False
        self._apply_seed(seed)
        return False

    def _lock_seed(self) -> None:
        self._seeded_rows = None
        self._filled_rows = None

    def _append_row(self, texts) -> None:
        row = self._points.rowCount()
        self._points.insertRow(row)
        for col, text in enumerate(texts):
            self._points.setItem(row, col, QTableWidgetItem(text))

    def _points_two_row_floor(self) -> int:
        """Header plus two data rows: the table must not squash to a header."""
        table = getattr(self, '_points', None)
        if table is None:
            return 0
        header = int(table.horizontalHeader().sizeHint().height())
        row_h = 0
        if table.rowCount():
            row_h = max(int(table.rowHeight(0) or 0),
                        int(table.sizeHintForRow(0) or 0))
        if row_h <= 0:
            from PyQt6.QtGui import QFontMetrics
            row_h = int(QFontMetrics(table.font()).height()) + 8
        return header + 2 * row_h + 2 * int(table.frameWidth())

    def _fit_points_height(self) -> None:
        table = self._points
        table.resizeRowsToContents()
        height = table.horizontalHeader().sizeHint().height()
        for row in range(table.rowCount()):
            height += max(int(table.rowHeight(row) or 0), 1)
        height += 2 * table.frameWidth()
        floor = self._points_two_row_floor()
        height = max(height, floor)
        table.setMinimumHeight(floor)
        table.setFixedHeight(height)
        self._remove.setEnabled(table.rowCount() > MIN_POINTS)

    def changeEvent(self, event):  # noqa: N802
        super().changeEvent(event)
        if event.type() == QEvent.Type.FontChange and \
                getattr(self, '_points', None) is not None:
            self._fit_points_height()

    # -- edits ---------------------------------------------------------------

    def _on_size(self, *_a) -> None:
        self._fill_schedules(self._schedule.currentData())
        if self._maybe_reseed(refill=AUTO_ROUTE_REFILLED):
            return
        self._refresh_validity()

    def _on_schedule(self, *_a) -> None:
        if self._maybe_reseed(refill=AUTO_ROUTE_REFILLED_SCHEDULE):
            return
        self._refresh_validity()

    def _on_elbow(self, *_a) -> None:
        if self._maybe_reseed(refill=AUTO_ROUTE_REFILLED_ELBOW):
            return
        self._refresh_validity()

    def _on_bend(self, *_a) -> None:
        self._maybe_reseed(refill=False)
        self._refresh_validity()

    def _on_points_changed(self, *_a) -> None:
        self._lock_seed()
        self._refresh_validity()

    def _add_point(self) -> None:
        self._lock_seed()
        rows = self._rows()
        last = rows[-1] if rows else ('0', '0', '0')
        self._points.blockSignals(True)
        try:
            self._append_row(last)
        finally:
            self._points.blockSignals(False)
        self._fit_points_height()
        self._points.setCurrentCell(self._points.rowCount() - 1, 0)
        self._refresh_validity()

    def _remove_point(self) -> None:
        if self._points.rowCount() <= MIN_POINTS:
            return
        self._lock_seed()
        row = self._points.currentRow()
        if row < 0:
            row = self._points.rowCount() - 1
        self._points.removeRow(row)
        self._fit_points_height()
        self._refresh_validity()

    def _auto_route(self, *_a, refill=None, typed=None) -> None:
        """Fill the points from the router; a refusal keeps the table."""
        table_rows = self._rows()
        if typed is None:
            typed = table_rows
        stored = getattr(self, '_seeded_rows', None)
        from_seed = ((stored is not None and typed == stored)
                     or bool(refill))
        rows, extra = auto_route(
            typed, self._nps.currentData(),
            self._schedule.currentData(), self._elbow.currentData(),
            self._bend.text(), self._unit, part=self._part)
        if not rows:
            frame = self.frameGeometry()
            self._anchored_bottom = (
                frame.y() + frame.height() if self.isVisible() else None)
            try:
                self.set_status(extra, informational=True, warning=extra)
                spec, _err, _field = self._parsed()
                if getattr(self, '_ok', None) is not None:
                    self._ok.setEnabled(spec is not None)
                self._keep_bottom_edge()
                self._keep_frame_on_screen()
            finally:
                self._anchored_bottom = None
            return
        if (refill is AUTO_ROUTE_REFILLED_SCHEDULE
                and rows == table_rows):
            frame = self.frameGeometry()
            self._anchored_bottom = (
                frame.y() + frame.height() if self.isVisible() else None)
            try:
                self.set_status(AUTO_ROUTE_UNCHANGED_SCHEDULE,
                                informational=True)
                self._keep_bottom_edge()
                self._keep_frame_on_screen()
            finally:
                self._anchored_bottom = None
            return
        self._lock_seed()
        table = self._points
        table.blockSignals(True)
        try:
            table.setRowCount(0)
            for texts in rows:
                self._append_row(texts)
        finally:
            table.blockSignals(False)
        self._fit_points_height()
        self._filled_rows = self._rows() if from_seed else None
        self._refresh_validity()
        filled = (refill or AUTO_ROUTE_FILLED).format(n=len(rows))
        middle = max(len(typed) - 2, 0)
        if middle:
            filled = filled + ' ' + auto_route_replaced(middle)
        spec, _error, _field = self._parsed()
        warn = (through_solid_note(spec, self._part)
                if spec is not None else '')
        lead = warn or extra
        frame = self.frameGeometry()
        self._anchored_bottom = (
            frame.y() + frame.height() if self.isVisible() else None)
        try:
            if lead:
                # Through-solid (a fill that still cuts) and the no-gap
                # fallback lead in warning ink; the fill line follows.
                self.set_status(f'{lead}\n{filled}', informational=True,
                                warning=lead)
            else:
                self.set_status(filled, informational=True)
            self._keep_bottom_edge()
            self._keep_frame_on_screen()
        finally:
            self._anchored_bottom = None

    def _rows(self) -> tuple:
        out = []
        for r in range(self._points.rowCount()):
            cells = []
            for c in range(3):
                item = self._points.item(r, c)
                cells.append(item.text() if item is not None else '')
            out.append(tuple(cells))
        return tuple(out)

    def _parsed(self):
        return validate(
            self._rows(), self._nps.currentData(),
            self._schedule.currentData(), self._elbow.currentData(),
            self._bend.text(), self._name.text(), self._unit,
            part=self._part)

    # -- validity ------------------------------------------------------------

    def _refresh_validity(self, *_a) -> None:
        frame = self.frameGeometry()
        self._anchored_bottom = (
            frame.y() + frame.height() if self.isVisible() else None)
        try:
            self._refresh_validity_body()
            self._keep_bottom_edge()
            self._keep_frame_on_screen()
        finally:
            self._anchored_bottom = None

    def _refresh_validity_body(self) -> None:
        overridden = bool(self._bend.text().strip())
        self._elbow.setEnabled(not overridden)
        self._elbow.setToolTip(ELBOW_OVERRIDDEN if overridden else '')
        spec, error, _field = self._parsed()
        if spec is not None:
            summary = summary_line(spec)
            if error:
                text = f'{error}\n{summary}' if summary else error
                self.set_status(text, informational=True, warning=error)
            else:
                self.set_status(summary, informational=True)
        else:
            self.set_status(error)
        if getattr(self, '_ok', None) is not None:
            self._ok.setEnabled(spec is not None)

    def _keep_bottom_edge(self) -> None:
        """Grow and shrink upward while a typed value re-fits the note."""
        bottom = getattr(self, '_anchored_bottom', None)
        if bottom is None or not self.isVisible():
            return
        frame = self.frameGeometry()
        dy = bottom - (frame.y() + frame.height())
        if dy:
            self.move(self.x(), self.y() + dy)
        self._keep_frame_on_screen()

    def _app_font_is_above_13px(self) -> bool:
        """App chrome, not the dialog's possibly-stale ``font()``."""
        app = QApplication.instance()
        if app is None:
            return self._font_is_above_13px()
        font = app.font()
        px = int(font.pixelSize() or 0)
        if px > 0:
            return px > 13
        if int(font.pointSize() or 0) > 0:
            return int(QFontInfo(font).pixelSize()) > 13
        return self._font_is_above_13px()


    def _unscroll_body(self) -> None:
        # A lifted note is a root child. Put it back in the body so
        # the base unscroll does not drop it (13 px restore height).
        self._restore_note_into_body()
        super()._unscroll_body()

    def _fit_note(self) -> None:
        super()._fit_note()
        if getattr(self, '_keeping_pipe_frame', False):
            return
        self._keeping_pipe_frame = True
        try:
            if self._app_font_is_above_13px() or self._font_is_above_13px():
                # Cap (lift the note, size the body) then park. Helix r2
                # order: cap then keep. Keep-first left the note at y=763.
                # Fill after keep re-expands the body; cap again to hold
                # the note on screen at hfw.
                self._cap_note_scroll_to_screen()
                self._keep_frame_on_screen()
                self._cap_note_scroll_to_screen()
                self._scroll_open_to_top()
            else:
                self._keep_frame_on_screen()
        finally:
            self._keeping_pipe_frame = False

    def _prefer_unwrapped_width(self) -> None:
        super()._prefer_unwrapped_width()
        # A live grow whose side-by-side width cannot fit wraps every
        # row but keeps the old 13 px width; a fresh open at that font
        # is capped to availableGeometry. Take the same width (live ==
        # fresh), unless the user asked for one.
        if int(getattr(self, '_user_width', 0) or 0):
            return
        wrap = QFormLayout.RowWrapPolicy.WrapAllRows
        if not any(form.rowWrapPolicy() == wrap
                   for form in self.findChildren(QFormLayout)):
            return
        max_w = int(self._max_available_width())
        if int(self.width()) < max_w:
            self.resize(max_w, max(int(self.height()), 1))

    def _fill_scrolled_frame_body(self, max_w: int, max_h: int) -> None:
        super()._fill_scrolled_frame_body(max_w, max_h)
        if getattr(self, '_note_lifted', False):
            # The base sizes the body as if the note sat inside it; with
            # the note lifted that floor pushes the buttons into the body.
            self._cap_note_scroll_to_screen()
            body = getattr(self, '_body_scroll', None)
            if body is not None:
                mx = int(body.maximumHeight())
                if int(body.minimumHeight()) > mx:
                    body.setMinimumHeight(max(0, mx))

    def _keep_frame_on_screen(self) -> None:
        """Cap height to availableGeometry, then park the frame inside it."""
        super()._keep_frame_on_screen()
        if not getattr(self, '_keeping_frame', False):
            self._clamp_frame_to_available()

    def _clamp_frame_to_available(self) -> None:
        """Move up/left and cap size so the frame stays in availableGeometry."""
        if getattr(self, '_clamping_pipe_frame', False):
            return
        screen = self.screen()
        if screen is None or not self.isVisible():
            return
        self._clamping_pipe_frame = True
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
                if getattr(self, '_note_lifted', False):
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
            self._clamping_pipe_frame = False

    def _scroll_open_to_top(self) -> None:
        """Name (the first row) stays in view on a 533 px open; the note keeps its hfw."""
        body = getattr(self, '_body_scroll', None)
        if body is not None:
            bar = body.verticalScrollBar()
            if bar is not None:
                bar.setValue(int(bar.minimum()))
        note_scroll = getattr(self, '_note_scroll', None)
        if note_scroll is not None:
            bar = note_scroll.verticalScrollBar()
            if bar is not None:
                bar.setValue(int(bar.minimum()))

    def _lift_note_out_of_body(self) -> None:
        """Park the note between the body scroller and the buttons.

        ``_scroll_body`` packs the note into the form scroller, so a
        26 px / 533 px live grow maps it to y=763 (1 px off-screen).
        """
        scroll = getattr(self, '_note_scroll', None)
        body = getattr(self, '_body', None)
        body_scroll = getattr(self, '_body_scroll', None)
        buttons = self._button_box()
        root = self.layout()
        if (scroll is None or body is None or body_scroll is None
                or root is None or buttons is None):
            return
        if not body.isAncestorOf(scroll):
            return
        body_layout = body.layout()
        if body_layout is None:
            return
        body_layout.removeWidget(scroll)
        scroll.setParent(self)
        while root.count():
            root.takeAt(0)
        root.addWidget(body_scroll, 1)
        root.addWidget(scroll)
        buttons.setParent(self)
        root.addWidget(buttons)
        self._note_lifted = True

    def _restore_note_into_body(self) -> None:
        if not getattr(self, '_note_lifted', False):
            return
        scroll = getattr(self, '_note_scroll', None)
        body = getattr(self, '_body', None)
        body_scroll = getattr(self, '_body_scroll', None)
        buttons = self._button_box()
        root = self.layout()
        self._note_lifted = False
        if scroll is None or body is None or root is None:
            return
        if body.isAncestorOf(scroll):
            return
        if root.indexOf(scroll) >= 0:
            root.removeWidget(scroll)
        body_layout = body.layout()
        if body_layout is not None:
            scroll.setParent(body)
            body_layout.addWidget(scroll)
        if body_scroll is not None and buttons is not None:
            while root.count():
                root.takeAt(0)
            root.addWidget(body_scroll, 1)
            buttons.setParent(self)
            root.addWidget(buttons)

    def _cap_note_scroll_to_screen(self) -> None:
        """Keep the note at hfw on screen. Scroll the form, not the note."""
        if getattr(self, '_capping_note_scroll', False):
            return
        scroll = getattr(self, '_note_scroll', None)
        note = getattr(self, '_note', None)
        if scroll is None or note is None or not self.isVisible():
            return
        self._capping_note_scroll = True
        try:
            # The label must keep its full heightForWidth. Never clamp it.
            note.setMaximumHeight(16777215)
            needed = 0
            if note.text():
                needed = int(self.note_needed_height() or 0)
                if needed:
                    note.setMinimumHeight(max(int(note.minimumHeight()), needed))
            max_w, max_h = self._available_client_size()
            buttons = self._button_box()
            root = self.layout()
            btn_h = 0
            if buttons is not None:
                btn_h = int(buttons.sizeHint().height())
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
            note_h = needed if needed else 0
            pad_h = 0
            if root is not None:
                margins = root.contentsMargins()
                pad_h = (int(margins.top()) + int(margins.bottom())
                         + int(root.spacing()) * 2)
            stack = form_h + note_h + btn_h + pad_h
            above = self._app_font_is_above_13px() or self._font_is_above_13px()
            if above and (
                    stack > int(max_h)
                    or getattr(self, '_body_scroll', None) is not None):
                self._scroll_body()
                self._lift_note_out_of_body()
                body_scroll = getattr(self, '_body_scroll', None)
                root = self.layout()
                if root is not None:
                    margins = root.contentsMargins()
                    gaps = max(0, int(root.count()) - 1)
                    pad_h = (int(margins.top()) + int(margins.bottom())
                             + int(root.spacing()) * gaps)
                if body_scroll is not None:
                    table_floor = self._points_two_row_floor()
                    leftover = int(max_h) - btn_h - pad_h - note_h
                    if leftover < table_floor:
                        note_h = max(48, int(max_h) - btn_h - pad_h
                                     - table_floor)
                        leftover = int(max_h) - btn_h - pad_h - note_h
                    body_max = max(table_floor, leftover, 48)
                    body_scroll.setMinimumHeight(0)
                    body_scroll.setMaximumHeight(body_max)
            if needed:
                shown = min(int(needed), max(int(note_h), 1)) if note_h else int(needed)
                scroll.setMinimumHeight(shown)
                scroll.setMaximumHeight(max(shown, 1))
            else:
                scroll.setMinimumHeight(0)
                scroll.setMaximumHeight(0)
            if root is not None:
                root.activate()
        finally:
            self._capping_note_scroll = False

    # -- commit --------------------------------------------------------------

    def _selection(self):
        spec, _error, _field = self._parsed()
        return spec

    def _apply(self, selection):
        if selection is None:
            _spec, error, _field = self._parsed()
            return Refusal(error or 'Fill in the run first.')
        return apply_pipe_run_to_window(self._window, selection)


def open_pipe_run_dialog(window):
    """Disabled reason on the status bar, else the modal form."""
    reason = disabled_reason(window)
    if reason:
        return open_clear_dialog(window, None, disabled_reason=reason)
    dialog = PipeRunDialog(dialog_parent(window), window=window)
    return open_clear_dialog(window, dialog, disabled_reason='')
