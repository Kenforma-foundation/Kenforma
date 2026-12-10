"""
kenforma.ui.product_sketch_curves_dialog
========================================
Ctrl+K Style Spline… / Pierce… forms on :class:`ClearDialogBase`. One
backend, two commands, no mode toggle.

Style Spline… has two form rows: Name with Degree (3, 5 or 7), and a
control-point table. The table shows at most ``TABLE_ROWS`` rows and
scrolls inside beyond that; the points picked in the sketch seed it, and
a new row scrolls into view. Pierce… has two form rows: the sketch Point
and the model Edge. The picked edge seeds it. Validation is live and OK
stays off with a plain reason. A ghost of the style spline and its
control polygon sits on the sketch overlay while the form is open and
clears when it closes. OK is the only write (one undo step); Cancel /
Esc write nothing. The note sits in a scroll area so OK / Cancel stay on
screen while the note keeps heightForWidth.
"""

from __future__ import annotations

from math import ceil

from PyQt6.QtCore import Qt, QTimer
from PyQt6.QtGui import QFontMetricsF
from PyQt6.QtWidgets import (
    QAbstractItemView, QComboBox, QFormLayout, QHBoxLayout, QHeaderView,
    QLabel, QLineEdit, QPushButton, QSizePolicy, QStyle, QStyleOptionComboBox,
    QTableWidget, QVBoxLayout,
)

from kenforma.ui.picking import Refusal
from kenforma.ui.product_clear_dialog_base import (
    ClearDialogBase, ElidedComboBox, dialog_parent, open_clear_dialog,
)
from kenforma.ui.product_extrude_conditions import current_source
from kenforma.ui.product_sketch_curves import (
    DEFAULT_DEGREE,
    DEGREES,
    MAX_POINTS,
    NAME_FLOOR_SAMPLE,
    NEED_NAME,
    NEED_POINT,
    OBJECT_NAME_PIERCE,
    OBJECT_NAME_STYLE,
    OK_TOOLTIP_PIERCE,
    OK_TOOLTIP_STYLE,
    STEP_SHORT,
    TABLE_ROWS,
    TITLE_PIERCE,
    TITLE_STYLE,
    apply_pierce_to_window,
    apply_style_to_window,
    cell_text,
    default_style_name,
    length_unit,
    named_points,
    picked_edges,
    picked_entities,
    pierce_disabled_reason,
    pierce_readback,
    preview_chains,
    seed_point_name,
    seed_points,
    sketch_disabled_reason,
    style_readback,
    style_spline_names,
    unit_label,
    validate_pierce,
    validate_style,
)
from kenforma.ui.product_surface_extend_dialog import SurfaceExtendDialog


#: Fresh 13 px open width (as Motion Study / Variable Size Fillet).
MIN_WIDTH_13PX = 380


def _field(widget, accessible: str):
    widget.setAccessibleName(accessible)
    widget.setSizePolicy(
        QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
    return widget


class _CurvesDialogBase(ClearDialogBase):
    """Shared note scroll, bottom-anchored grow and ghost handling."""

    _keep_bottom_edge = SurfaceExtendDialog._keep_bottom_edge
    _clamp_frame_to_available = SurfaceExtendDialog._clamp_frame_to_available
    _cap_note_scroll_to_screen = SurfaceExtendDialog._cap_note_scroll_to_screen

    def _finish(self, root, form, object_name, title, ok_tip) -> None:
        root.addLayout(form)
        self._install_note(
            root, name=object_name + 'Note',
            accessible=title.rstrip('…') + ' status',
            scroll=True, selectable=True)
        self._note.setTextFormat(Qt.TextFormat.PlainText)
        self._install_buttons(root, ok_tooltip=ok_tip)

    def _placed(self):
        return getattr(
            getattr(self._window, '_viewport', None), 'sketch_plane', None)

    def _preview_for(self, spec):
        return ()

    def _refresh_validity(self, *_args) -> None:
        if getattr(self, '_loading', False) or getattr(
                self, '_note', None) is None:
            return
        frame = self.frameGeometry()
        self._anchored_bottom = (
            frame.y() + frame.height() if self.isVisible() else None)
        try:
            spec, note, ok = self._parsed()
            self.set_status(note or '', informational=bool(ok))
            if getattr(self, '_ok', None) is not None:
                self._ok.setEnabled(bool(ok))
            self._show_preview(self._preview_for(spec) if ok and spec else ())
            self._keep_bottom_edge()
            self._keep_frame_on_screen()
        finally:
            self._anchored_bottom = None

    def _fit_note(self) -> None:
        super()._fit_note()
        if getattr(self, '_keeping_curves_frame', False):
            return
        self._keeping_curves_frame = True
        try:
            if self.isVisible():
                self._cap_note_scroll_to_screen()
                self._keep_frame_on_screen()
                self._cap_note_scroll_to_screen()
        finally:
            self._keeping_curves_frame = False

    def _keep_frame_on_screen(self) -> None:
        super()._keep_frame_on_screen()
        if not getattr(self, '_keeping_frame', False):
            self._clamp_frame_to_available()

    def _fill_scrolled_frame_body(self, max_w: int, max_h: int) -> None:
        super()._fill_scrolled_frame_body(max_w, max_h)
        body = getattr(self, '_body_scroll', None)
        if body is not None and int(body.minimumHeight()) > int(
                body.maximumHeight()):
            body.setMinimumHeight(max(0, int(body.maximumHeight())))

    def _overlay(self):
        viewport = getattr(self._window, '_viewport', None)
        getter = getattr(viewport, '_sketch_overlay', None)
        return getter() if callable(getter) else None

    def _show_preview(self, chains) -> None:
        setter = getattr(self._overlay(), 'set_linked_preview', None)
        if callable(setter):
            setter(chains or ())

    def done(self, result: int) -> None:
        self._show_preview(())
        super().done(result)

    def _selection(self):
        spec, _note, ok = self._parsed()
        return spec if ok else None


class StyleSplineDialog(_CurvesDialogBase):
    """One ``sk.style_spline(...)`` call from a capped control-point table."""

    def __init__(self, parent=None, *, window):
        super().__init__(parent)
        self._window = window
        self._base = current_source(window)
        self._unit = length_unit(window)
        self._loading = False
        self._rows: list = []
        self._taken = style_spline_names(self._base, self._placed())
        seeds = seed_points(picked_entities(window))
        self._seeded = bool(seeds)
        self.setObjectName(OBJECT_NAME_STYLE)
        self.setWindowTitle(TITLE_STYLE.rstrip('…'))
        root, form = self._root_layout(), QFormLayout()
        form.setFieldGrowthPolicy(
            QFormLayout.FieldGrowthPolicy.ExpandingFieldsGrow)

        self._name = _field(QLineEdit(), 'Spline name')
        self._name.setText(default_style_name(self._taken))
        # Degree is one digit: size to contents. ElidedComboBox's
        # 8-character minimumContentsLength stole the row from Name.
        self._degree = QComboBox()
        self._degree.setAccessibleName('Degree')
        self._degree.setSizePolicy(
            QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
        self._degree.setSizeAdjustPolicy(
            QComboBox.SizeAdjustPolicy.AdjustToContents)
        self._degree.setMinimumContentsLength(1)
        for degree in DEGREES:
            self._degree.addItem(str(degree), degree)
        self._degree.setCurrentIndex(self._degree.findData(DEFAULT_DEGREE))
        head = QHBoxLayout()
        head.setContentsMargins(0, 0, 0, 0)
        head.addWidget(self._name, 1)
        self._degree_label = QLabel('De&gree')
        self._degree_label.setBuddy(self._degree)
        head.addWidget(self._degree_label)
        head.addWidget(self._degree, 0)
        name_label = QLabel('&Name')
        name_label.setBuddy(self._name)
        form.addRow(name_label, head)

        unit = unit_label(self._unit)
        self._table = QTableWidget(0, 2)
        self._table.setObjectName(OBJECT_NAME_STYLE + 'Points')
        self._table.setAccessibleName('Control points')
        self._table.setHorizontalHeaderLabels([f'X ({unit})', f'Y ({unit})'])
        self._table.horizontalHeader().setSectionResizeMode(
            QHeaderView.ResizeMode.Stretch)
        self._table.setSelectionMode(
            QAbstractItemView.SelectionMode.NoSelection)
        self._table.setEditTriggers(
            QAbstractItemView.EditTrigger.NoEditTriggers)
        self._table.setHorizontalScrollBarPolicy(
            Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self._table.setVerticalScrollBarPolicy(
            Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        self._table.setSizePolicy(
            QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self._add = QPushButton('&Add point')
        self._remove = QPushButton('&Remove point')
        for button, key in ((self._add, 'Add'), (self._remove, 'Remove')):
            button.setObjectName(OBJECT_NAME_STYLE + key)
            button.setAutoDefault(False)
        buttons = QHBoxLayout()
        buttons.setContentsMargins(0, 0, 0, 0)
        buttons.addWidget(self._add)
        buttons.addWidget(self._remove)
        buttons.addStretch(1)
        points_box = QVBoxLayout()
        points_box.setContentsMargins(0, 0, 0, 0)
        points_box.addWidget(self._table)
        points_box.addLayout(buttons)
        points_label = QLabel('&Points')
        points_label.setBuddy(self._table)
        form.addRow(points_label, points_box)
        for widget, key in ((self._name, 'Name'), (self._degree, 'Degree')):
            widget.setObjectName(OBJECT_NAME_STYLE + key)
        self._finish(
            root, form, OBJECT_NAME_STYLE, TITLE_STYLE, OK_TOOLTIP_STYLE)
        self._install_step_line(root)

        self._loading = True
        try:
            for u, v in seeds[:MAX_POINTS]:
                self._append_row(cell_text(u, self._unit),
                                 cell_text(v, self._unit))
            self._pad_rows()
        finally:
            self._loading = False
        self._name.textChanged.connect(self._refresh_validity)
        self._degree.currentIndexChanged.connect(self._degree_changed)
        self._add.clicked.connect(self.add_point)
        self._remove.clicked.connect(self.remove_point)
        self._fit_table()
        self._fit_name_degree()
        self._remember_empty_min_height()
        self._apply_chrome()
        self._fit_name_degree()
        self._refresh_validity()
        self.resize(MIN_WIDTH_13PX,
                    max(1, int(self.minimumSizeHint().height())))

    def _install_step_line(self, root) -> None:
        """Honesty line above OK / Cancel, outside the note scroller."""
        line = QLabel(STEP_SHORT)
        line.setObjectName(OBJECT_NAME_STYLE + 'Step')
        line.setWordWrap(True)
        line.setTextFormat(Qt.TextFormat.PlainText)
        line.setAccessibleName('STEP export note')
        self._step_line = line
        index = root.indexOf(self._buttons) if self._buttons is not None else -1
        if index >= 0:
            root.insertWidget(index, line)
        else:
            root.addWidget(line)

    def _line_edit_chrome(self, edit) -> int:
        margins = edit.textMargins()
        contents = edit.contentsMargins()
        frame = int(edit.style().pixelMetric(
            QStyle.PixelMetric.PM_DefaultFrameWidth, None, edit))
        return (
            2 * max(frame, 1)
            + int(margins.left()) + int(margins.right())
            + int(contents.left()) + int(contents.right())
            + 8)

    def _fit_degree(self) -> None:
        combo = self._degree
        fm = combo.fontMetrics()
        need = max(
            (int(fm.horizontalAdvance(combo.itemText(i)))
             for i in range(combo.count())),
            default=int(fm.horizontalAdvance('7')))
        opt = QStyleOptionComboBox()
        combo.initStyleOption(opt)
        style = combo.style()
        arrow = int(style.subControlRect(
            QStyle.ComplexControl.CC_ComboBox, opt,
            QStyle.SubControl.SC_ComboBoxArrow, combo).width())
        frame = int(style.pixelMetric(
            QStyle.PixelMetric.PM_ComboBoxFrameWidth, opt, combo))
        width = need + max(arrow, int(fm.height()) + 8) + 2 * max(frame, 1) + 8
        combo.setFixedWidth(max(width, int(combo.sizeHint().width())))

    def _fit_name(self) -> None:
        """Floor is NAME_FLOOR_SAMPLE + chrome only. Typed text scrolls."""
        edit = self._name
        fm = QFontMetricsF(edit.font())
        floor = (
            int(ceil(fm.horizontalAdvance(NAME_FLOOR_SAMPLE)))
            + self._line_edit_chrome(edit))
        edit.setMinimumWidth(floor)

    def _fit_name_degree(self) -> None:
        if getattr(self, '_degree', None) is None:
            return
        self._fit_degree()
        self._fit_name()

    # -- rows ----------------------------------------------------------------

    def degree(self) -> int:
        return int(self._degree.currentData() or DEFAULT_DEGREE)

    def _body_fields(self) -> tuple:
        extra = ((self._step_line,)
                 if getattr(self, '_step_line', None) is not None else ())
        return (self._name, self._degree, self._table, self._add,
                self._remove) + extra

    def _append_row(self, x_text: str = '', y_text: str = '') -> None:
        row = self._table.rowCount()
        self._table.insertRow(row)
        fields = []
        for col, (text, axis) in enumerate(((x_text, 'X'), (y_text, 'Y'))):
            edit = QLineEdit()
            edit.setText(text)
            edit.setFrame(False)
            edit.setAccessibleName(f'{axis} of point {row + 1}')
            edit.textChanged.connect(self._refresh_validity)
            self._table.setCellWidget(row, col, edit)
            fields.append(edit)
        self._rows.append(tuple(fields))
        self._table.setVerticalHeaderItem(
            row, _header_item(str(row + 1)))

    def _pad_rows(self) -> None:
        while len(self._rows) < self.degree() + 1:
            self._append_row()

    def _degree_changed(self, *_args) -> None:
        self._pad_rows()
        self._after_rows_changed()

    def add_point(self) -> None:
        if len(self._rows) >= MAX_POINTS:
            return
        self._append_row()
        self._after_rows_changed(scroll_to=len(self._rows) - 1)

    def remove_point(self) -> None:
        if len(self._rows) <= 1:
            return
        focused = next((i for i, (x, y) in enumerate(self._rows)
                        if x.hasFocus() or y.hasFocus()), len(self._rows) - 1)
        self._rows.pop(focused)
        self._table.removeRow(focused)
        for i in range(len(self._rows)):
            self._table.setVerticalHeaderItem(i, _header_item(str(i + 1)))
        self._after_rows_changed()

    def _after_rows_changed(self, scroll_to=None) -> None:
        self._fit_table()
        self._add.setEnabled(len(self._rows) < MAX_POINTS)
        self._remove.setEnabled(len(self._rows) > 1)
        self._refresh_validity()
        if scroll_to is not None:
            self._scroll_row_into_view(scroll_to)
            QTimer.singleShot(0, lambda row=scroll_to: self._scroll_row_into_view(row))

    def _scroll_row_into_view(self, row: int) -> None:
        if row < self._table.rowCount():
            self._table.scrollTo(
                self._table.model().index(row, 0),
                QAbstractItemView.ScrollHint.EnsureVisible)

    def _fit_table(self) -> None:
        """Up to TABLE_ROWS rows tall; more points scroll inside."""
        probe = self._rows[0][0] if self._rows else QLineEdit()
        row_h = max(1, int(probe.sizeHint().height()) + 4)
        self._table.verticalHeader().setDefaultSectionSize(row_h)
        for i in range(self._table.rowCount()):
            self._table.setRowHeight(i, row_h)
        head_h = max(1, int(self._table.horizontalHeader().sizeHint().height()))
        frame = 2 * int(self._table.frameWidth())
        shown = max(1, min(TABLE_ROWS, self._table.rowCount()))
        self._table.setFixedHeight(row_h * shown + head_h + frame + 2)

    def changeEvent(self, event):  # noqa: N802
        super().changeEvent(event)
        if event.type() in (event.Type.FontChange, event.Type.StyleChange):
            if getattr(self, '_table', None) is not None:
                self._fit_table()
            self._fit_name_degree()

    def _refresh_validity(self, *_args) -> None:
        super()._refresh_validity(*_args)

    def row_texts(self) -> tuple:
        return tuple((x.text(), y.text()) for x, y in self._rows)

    # -- state ---------------------------------------------------------------

    def _parsed(self):
        spec, error = validate_style(
            self.row_texts(), self.degree(), self._name.text(), self._unit,
            self._taken)
        if spec is None:
            return None, error or NEED_NAME, False
        return spec, style_readback(spec, picked=self._seeded), True

    def _preview_for(self, spec):
        return preview_chains(spec)

    def _apply(self, selection):
        if not selection:
            spec, note, ok = self._parsed()
            if not ok:
                return Refusal(note or NEED_NAME)
            selection = spec
        return apply_style_to_window(
            self._window, selection, base=self._base)


def _header_item(text: str):
    from PyQt6.QtWidgets import QTableWidgetItem
    return QTableWidgetItem(text)


class PierceDialog(_CurvesDialogBase):
    """Pin one named sketch point to where a model edge crosses the sketch."""

    def __init__(self, parent=None, *, window):
        super().__init__(parent)
        self._window = window
        self._base = current_source(window)
        self._unit = length_unit(window)
        self._loading = False
        self._cache: dict = {}
        self._points = named_points(window)
        self._picked = picked_entities(window)
        self._edges = picked_edges(window)
        self.setObjectName(OBJECT_NAME_PIERCE)
        self.setWindowTitle(TITLE_PIERCE.rstrip('…'))
        root, form = self._root_layout(), QFormLayout()
        form.setFieldGrowthPolicy(
            QFormLayout.FieldGrowthPolicy.ExpandingFieldsGrow)
        self._point = _field(ElidedComboBox(), 'Point')
        point_label = QLabel('&Point')
        point_label.setBuddy(self._point)
        form.addRow(point_label, self._point)
        self._edge = _field(QLineEdit(), 'Edge')
        self._edge.setPlaceholderText('Box.top.edge_0')
        edge_label = QLabel('&Edge')
        edge_label.setBuddy(self._edge)
        form.addRow(edge_label, self._edge)
        self._point.setObjectName(OBJECT_NAME_PIERCE + 'Point')
        self._edge.setObjectName(OBJECT_NAME_PIERCE + 'Edge')
        self._finish(
            root, form, OBJECT_NAME_PIERCE, TITLE_PIERCE, OK_TOOLTIP_PIERCE)
        self._loading = True
        try:
            self._fill_points()
            self._edge.setText(self._seed_edge())
        finally:
            self._loading = False
        self._point.currentIndexChanged.connect(self._refresh_validity)
        self._edge.textChanged.connect(self._refresh_validity)
        self._remember_empty_min_height()
        self._apply_chrome()
        self._refresh_validity()
        self.resize(MIN_WIDTH_13PX,
                    max(1, int(self.minimumSizeHint().height())))

    def _fill_points(self) -> None:
        names = tuple(str(p.name) for p in self._points)
        for item in self._points:
            x = cell_text(item.uv[0], self._unit)
            y = cell_text(item.uv[1], self._unit)
            self._point.addItem(
                f'{item.name} ({x}, {y} {unit_label(self._unit)})',
                str(item.name))
        seed = seed_point_name(self._picked, names)
        index = self._point.findData(seed)
        self._point.setCurrentIndex(index if index >= 0 else 0)

    def _seed_edge(self) -> str:
        """The first picked edge that crosses this sketch, else the first."""
        if not self._edges:
            return ''
        point = self.chosen_point()
        for ident in self._edges:
            spec, _error = validate_pierce(
                self._window, point, ident, source=self._base)
            if spec is not None:
                return ident
        return self._edges[0]

    def chosen_point(self) -> str:
        return str(self._point.currentData() or '')

    def _body_fields(self) -> tuple:
        return (self._point, self._edge)

    def _parsed(self):
        point, edge = self.chosen_point(), self._edge.text().strip()
        key = (point, edge)
        if key not in self._cache:
            self._cache[key] = validate_pierce(
                self._window, point, edge, source=self._base)
        spec, error = self._cache[key]
        if spec is None:
            return None, error or NEED_POINT, False
        return spec, pierce_readback(spec, self._unit), True

    def _apply(self, selection):
        if not selection:
            spec, note, ok = self._parsed()
            if not ok:
                return Refusal(note or NEED_POINT)
            selection = spec
        return apply_pierce_to_window(
            self._window, selection, base=self._base)


def open_style_spline(window):
    """Disabled reason on the status bar, else the modal form."""
    reason = sketch_disabled_reason(window)
    if reason:
        return open_clear_dialog(window, None, disabled_reason=reason)
    dialog = StyleSplineDialog(dialog_parent(window), window=window)
    return open_clear_dialog(window, dialog, disabled_reason='')


def open_pierce(window):
    """Disabled reason on the status bar, else the modal form."""
    reason = pierce_disabled_reason(window)
    if reason:
        return open_clear_dialog(window, None, disabled_reason=reason)
    dialog = PierceDialog(dialog_parent(window), window=window)
    return open_clear_dialog(window, dialog, disabled_reason='')
