"""
kenforma.ui.product_sketch_blocks_dialog
=======================================
Ctrl+K Make Block… / Insert Block… forms on :class:`ClearDialogBase`.
One backend, two commands, no mode toggle.

Official typography is the base FontChange / ``_relayout_for_font``
path. The note sits in a scroll area so OK / Cancel stay on screen
while the note keeps heightForWidth. Insert Block shows a dashed ghost
of the copy on the sketch overlay's preview layer while the form is
open and clears it when it closes. OK is the only write (one undo
step); Cancel / Esc write nothing.
"""

from __future__ import annotations

from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import (
    QFormLayout, QHBoxLayout, QLabel, QLineEdit, QSizePolicy,
)

from kenforma.ui.picking import Refusal
from kenforma.ui.product_clear_dialog_base import (
    ClearDialogBase, ElidedComboBox, dialog_parent, open_clear_dialog,
)
from kenforma.ui.product_extrude_conditions import current_source
from kenforma.ui.product_sketch_blocks import (
    NEED_AT,
    NEED_X,
    NEED_Y,
    NOTHING_SELECTED,
    OBJECT_NAME_INSERT,
    OBJECT_NAME_MAKE,
    OK_TOOLTIP_INSERT,
    OK_TOOLTIP_MAKE,
    ORIGIN,
    TITLE_INSERT,
    TITLE_MAKE,
    OverlayPoint,
    apply_insert_to_window,
    apply_make_to_window,
    block_entities,
    default_block_name,
    dry_insert,
    dry_make,
    entities_naming,
    insert_disabled_reason,
    insert_readback,
    insertion_si_of,
    is_overlay_origin,
    length_unit,
    make_readback,
    number_text,
    overlay_pool,
    parse_angle,
    parse_coordinate,
    parse_name,
    picked_entities,
    point_label,
    preview_chains,
    seed_at,
    seed_block,
    seed_insertion,
    sketch_blocks,
    sketch_disabled_reason,
    spacing_in_unit,
    unit_label,
    unnameable_note,
)


#: Fresh 13 px open width (as Motion Study / Variable Size Fillet).
MIN_WIDTH_13PX = 380


def _field(widget, accessible: str):
    widget.setAccessibleName(accessible)
    widget.setSizePolicy(
        QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
    return widget


class _BlockDialogBase(ClearDialogBase):
    """Shared live-refresh, bottom-anchored grow and ghost handling."""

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

    def _refresh_validity(self) -> None:
        frame = self.frameGeometry()
        self._anchored_bottom = (
            frame.y() + frame.height() if self.isVisible() else None)
        try:
            self._refresh_validity_body()
            self._keep_bottom_edge()
        finally:
            self._anchored_bottom = None

    def _refresh_validity_body(self) -> None:
        labels = self._labels()
        if labels is not None:
            self._entities.setText(labels)
        spec, note, ok = self._parsed()
        informational = bool(ok and note)
        self.set_status(note or '', informational=informational)
        if getattr(self, '_ok', None) is not None:
            self._ok.setEnabled(bool(ok))
        self._show_preview(self._preview_for(spec) if ok and spec else ())

    def _keep_bottom_edge(self) -> None:
        """Grow and shrink upward while a typed value re-fits the note.

        The frame keeps its bottom edge, so OK / Cancel stay put (#4353
        UXC r822_). The open and a font change keep the base placement.
        """
        bottom = getattr(self, '_anchored_bottom', None)
        if bottom is None or not self.isVisible():
            return
        frame = self.frameGeometry()
        dy = bottom - (frame.y() + frame.height())
        if dy:
            self.move(self.x(), self.y() + dy)
            self._keep_frame_on_screen()

    def _fit_note(self) -> None:
        super()._fit_note()
        self._cap_note_scroll_to_screen()
        if getattr(self, '_keeping_block_frame', False):
            return
        self._keeping_block_frame = True
        try:
            if self.isVisible():
                self._keep_frame_on_screen()
        finally:
            self._keeping_block_frame = False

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
            max_w, max_h = self._available_client_size()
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


class MakeBlockDialog(_BlockDialogBase):
    """Name the sketch selection as a block definition."""

    def __init__(self, parent=None, *, window):
        super().__init__(parent)
        self._window = window
        self._base = current_source(window)
        self._unit = length_unit(window)
        self._picked = picked_entities(window)
        self._pool = overlay_pool(window)
        self._taken = tuple(
            b.name for b in sketch_blocks(self._base, self._placed()))
        self.setObjectName(OBJECT_NAME_MAKE)
        self.setWindowTitle(TITLE_MAKE.rstrip('…'))
        root, form = self._root_layout(), QFormLayout()
        form.setFieldGrowthPolicy(
            QFormLayout.FieldGrowthPolicy.ExpandingFieldsGrow)
        self._entities = QLabel('')
        self._entities.setObjectName(OBJECT_NAME_MAKE + 'Entities')
        self._entities.setTextInteractionFlags(
            Qt.TextInteractionFlag.TextSelectableByMouse)
        self._entities.setSizePolicy(
            QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        entities_label = QLabel('Entit&ies')
        entities_label.setBuddy(self._entities)
        form.addRow(entities_label, self._entities)
        self._name = _field(QLineEdit(), 'Block name')
        self._name.setText(default_block_name(self._taken))
        name_label = QLabel('&Name')
        name_label.setBuddy(self._name)
        form.addRow(name_label, self._name)
        self._insertion = _field(ElidedComboBox(), 'Insertion point')
        ins_label = QLabel('Insertion &point')
        ins_label.setBuddy(self._insertion)
        form.addRow(ins_label, self._insertion)
        self._finish(root, form, OBJECT_NAME_MAKE, TITLE_MAKE, OK_TOOLTIP_MAKE)
        self._fill_insertion()
        self._name.textChanged.connect(self._refresh_validity)
        self._insertion.currentIndexChanged.connect(self._refresh_validity)
        self._remember_empty_min_height()
        self._apply_chrome()
        self._refresh_validity()
        self.resize(MIN_WIDTH_13PX,
                    max(1, int(self.minimumSizeHint().height())))

    def chosen(self):
        return self._insertion.currentData()

    def _body_fields(self) -> tuple:
        return (self._name, self._insertion)

    def _fill_insertion(self) -> None:
        self._insertion.blockSignals(True)
        self._insertion.clear()
        self._insertion.addItem(point_label(ORIGIN, self._unit), ORIGIN)
        seen = set()
        for item in self._pool:
            if not isinstance(item, OverlayPoint) or is_overlay_origin(item):
                continue
            name = str(getattr(item, 'name', '') or '')
            if not name or name in seen or getattr(item, 'uv', None) is None:
                continue
            seen.add(name)
            self._insertion.addItem(point_label(item, self._unit), name)
        seed = seed_insertion(self._picked)
        data = ORIGIN if seed == ORIGIN else str(getattr(seed, 'name', '') or '')
        index = self._insertion.findData(data)
        self._insertion.setCurrentIndex(index if index >= 0 else 0)
        self._insertion.blockSignals(False)

    def _chosen_point(self):
        data = self._insertion.currentData()
        if data == ORIGIN:
            return ORIGIN
        for group in (self._picked, self._pool):
            for item in group:
                if (isinstance(item, OverlayPoint)
                        and str(getattr(item, 'name', '') or '') == data):
                    return item
        return ORIGIN

    def _block_entities(self) -> tuple:
        return block_entities(self._picked, self._chosen_point())

    def _parsed(self):
        entities = self._block_entities()
        if not entities:
            return None, NOTHING_SELECTED, False
        labels, refused = entities_naming(
            entities, source=current_source(self._window),
            placed=self._placed())
        if refused:
            return None, unnameable_note(refused), False
        name, note = parse_name(self._name.text(), self._taken)
        if name is None:
            return None, note, False
        point = self._chosen_point()
        uv = (0.0, 0.0) if point == ORIGIN else tuple(point.uv)
        made = dry_make(entities, name, uv)
        if isinstance(made, Refusal):
            return None, str(made), False
        spec = {'entities': entities, 'name': name, 'insertion': point}
        return spec, make_readback(name, labels, point, self._unit), True

    def _labels(self) -> str:
        labels, _refused = entities_naming(
            self._block_entities(), source=current_source(self._window),
            placed=self._placed())
        return ', '.join(labels)

    def _apply(self, selection):
        if not selection:
            spec, note, ok = self._parsed()
            if not ok:
                return Refusal(note or NOTHING_SELECTED)
            selection = spec
        return apply_make_to_window(
            self._window, selection['entities'], selection['name'],
            selection['insertion'], base=self._base)


class InsertBlockDialog(_BlockDialogBase):
    """Place one rigid copy of a block at a typed X / Y and angle."""

    def __init__(self, parent=None, *, window):
        super().__init__(parent)
        self._window = window
        self._base = current_source(window)
        self._unit = length_unit(window)
        self._picked = picked_entities(window)
        self._pool = overlay_pool(window)
        self._blocks = sketch_blocks(self._base, self._placed())
        self.setObjectName(OBJECT_NAME_INSERT)
        self.setWindowTitle(TITLE_INSERT.rstrip('…'))
        root, form = self._root_layout(), QFormLayout()
        form.setFieldGrowthPolicy(
            QFormLayout.FieldGrowthPolicy.ExpandingFieldsGrow)
        self._block = _field(ElidedComboBox(), 'Block')
        block_label = QLabel('&Block')
        block_label.setBuddy(self._block)
        form.addRow(block_label, self._block)
        unit = unit_label(self._unit)
        self._x = _field(QLineEdit(), f'At X ({unit})')
        self._y = _field(QLineEdit(), f'At Y ({unit})')
        pair = QHBoxLayout()
        pair.setContentsMargins(0, 0, 0, 0)
        pair.addWidget(self._x, 1)
        y_label = QLabel('&Y')
        y_label.setBuddy(self._y)
        pair.addWidget(y_label)
        pair.addWidget(self._y, 1)
        x_label = QLabel(f'At &X ({unit})')
        x_label.setBuddy(self._x)
        form.addRow(x_label, pair)
        self._angle = _field(QLineEdit(), 'Angle')
        self._angle.setText('0')
        angle_label = QLabel('A&ngle (°)')
        angle_label.setBuddy(self._angle)
        form.addRow(angle_label, self._angle)
        self._finish(
            root, form, OBJECT_NAME_INSERT, TITLE_INSERT, OK_TOOLTIP_INSERT)
        self._fill_blocks()
        self._seed_at()
        self._block.currentIndexChanged.connect(self._refresh_validity)
        for field in (self._x, self._y, self._angle):
            field.textChanged.connect(self._refresh_validity)
        self._remember_empty_min_height()
        self._apply_chrome()
        self._refresh_validity()
        self.resize(MIN_WIDTH_13PX,
                    max(1, int(self.minimumSizeHint().height())))

    def chosen(self):
        return self._block.currentData()

    def _body_fields(self) -> tuple:
        return (self._block, self._x, self._y, self._angle)

    def _fill_blocks(self) -> None:
        self._block.blockSignals(True)
        self._block.clear()
        for info in self._blocks:
            self._block.addItem(info.name, info.name)
        seed = seed_block(self._picked, self._blocks, self._pool)
        index = self._block.findData(seed)
        self._block.setCurrentIndex(index if index >= 0 else 0)
        self._block.blockSignals(False)

    def _info(self):
        name = self._block.currentData()
        for info in self._blocks:
            if info.name == name:
                return info
        return None

    def _seed_at(self) -> None:
        at = seed_at(self._picked, self._info(), self._pool)
        if at is None:
            return
        for field, si in ((self._x, at[0]), (self._y, at[1])):
            value = spacing_in_unit(si, self._unit) if si else 0.0
            field.setText(number_text(value))

    def _parsed(self):
        info = self._info()
        if info is None:
            return None, NOTHING_SELECTED, False
        if not self._x.text().strip() and not self._y.text().strip():
            return None, NEED_AT, False
        x, note = parse_coordinate(self._x.text(), self._unit, NEED_X)
        if x is None:
            return None, note, False
        y, note = parse_coordinate(self._y.text(), self._unit, NEED_Y)
        if y is None:
            return None, note, False
        angle, note = parse_angle(self._angle.text())
        if angle is None:
            return None, note, False
        insertion = insertion_si_of(
            current_source(self._window), self._placed(), info.name)
        made = dry_insert(info, self._pool, (x, y), angle, insertion)
        if isinstance(made, Refusal):
            return None, str(made), False
        spec = {'block': info.name, 'at_si': (x, y), 'angle_deg': angle,
                'made': made}
        return spec, insert_readback(info.name, (x, y), angle, self._unit), True

    def _labels(self) -> None:
        return None

    def _preview_for(self, spec):
        return preview_chains(spec.get('made') or ())

    def _apply(self, selection):
        if not selection:
            spec, note, ok = self._parsed()
            if not ok:
                return Refusal(note or NEED_AT)
            selection = spec
        return apply_insert_to_window(
            self._window, selection['block'], selection['at_si'],
            selection['angle_deg'], base=self._base)


def open_make_block(window):
    """Disabled reason on the status bar, else the modal form."""
    reason = sketch_disabled_reason(window)
    if reason:
        return open_clear_dialog(window, None, disabled_reason=reason)
    dialog = MakeBlockDialog(dialog_parent(window), window=window)
    return open_clear_dialog(window, dialog, disabled_reason='')


def open_insert_block(window):
    """Disabled reason on the status bar, else the modal form."""
    reason = insert_disabled_reason(window)
    if reason:
        return open_clear_dialog(window, None, disabled_reason=reason)
    dialog = InsertBlockDialog(dialog_parent(window), window=window)
    return open_clear_dialog(window, dialog, disabled_reason='')
