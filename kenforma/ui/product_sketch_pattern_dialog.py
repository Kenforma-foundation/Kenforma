"""
kenforma.ui.product_sketch_pattern_dialog
========================================
Ctrl+K Linear Sketch Pattern… / Polar Sketch Pattern… forms on
:class:`ClearDialogBase`. One backend, two commands, no mode toggle.

Official typography is the base FontChange / ``_relayout_for_font``
path. The note sits in a scroll area so OK / Cancel stay on screen
while the note keeps heightForWidth. A dashed ghost of the copies
rides on the sketch overlay's preview layer while the form is open
and is cleared when it closes. OK is the only write (one undo step);
Cancel / Esc write nothing.
"""

from __future__ import annotations

from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import (
    QCheckBox, QFormLayout, QLabel, QLineEdit, QSizePolicy,
)

from kenforma.ui.picking import Refusal
from kenforma.ui.product_clear_dialog_base import (
    ClearDialogBase, ElidedComboBox, dialog_parent, open_clear_dialog,
)
from kenforma.ui.product_extrude_conditions import current_source
from kenforma.ui.product_sketch_pattern import (
    ANGLE_RANGE,
    AXIS_X,
    AXIS_Y,
    CIRCULAR,
    DEFAULT_ANGLE,
    DEFAULT_COUNT_CIRCULAR,
    DEFAULT_COUNT_LINEAR,
    LINEAR,
    NEED_ANGLE,
    NEED_COUNT,
    NOTHING_SELECTED,
    OBJECT_NAME_CIRCULAR,
    OBJECT_NAME_LINEAR,
    OK_TOOLTIP_CIRCULAR,
    OK_TOOLTIP_LINEAR,
    ORIGIN,
    REVERSE_LABEL,
    TITLE_CIRCULAR,
    TITLE_LINEAR,
    OverlayLine,
    OverlayPoint,
    apply_pattern_to_window,
    copies_for,
    copies_naming,
    default_spacing_text,
    display_name,
    is_overlay_origin,
    length_unit,
    linear_readback,
    circular_readback,
    overlay_pool,
    parse_angle,
    parse_count,
    parse_skip,
    parse_spacing,
    picked_entities,
    preview_chains,
    seed_reference,
    sketch_disabled_reason,
    unit_label,
    unnameable_note,
)


class SketchPatternDialog(ClearDialogBase):
    """Linear or polar sketch pattern. Kind is the command, not a toggle."""

    def __init__(self, parent=None, *, window, kind: str):
        super().__init__(parent)
        self._window = window
        self._kind = kind
        self._linear = kind == LINEAR
        self._base = current_source(window)
        self._unit = length_unit(window)
        self._picked = picked_entities(window)
        self._pool = overlay_pool(window)
        self._spacing = self._skip = self._reverse = self._angle = None
        title = TITLE_LINEAR if self._linear else TITLE_CIRCULAR
        object_name = OBJECT_NAME_LINEAR if self._linear else OBJECT_NAME_CIRCULAR
        self.setObjectName(object_name)
        self.setWindowTitle(title.rstrip('…'))
        root, form = self._root_layout(), QFormLayout()
        form.setFieldGrowthPolicy(
            QFormLayout.FieldGrowthPolicy.ExpandingFieldsGrow)
        self._entities = QLabel('')
        self._entities.setObjectName(object_name + 'Entities')
        self._entities.setTextInteractionFlags(
            Qt.TextInteractionFlag.TextSelectableByMouse)
        self._entities.setSizePolicy(
            QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        entities_label = QLabel('Entit&ies')
        entities_label.setBuddy(self._entities)
        form.addRow(entities_label, self._entities)
        along = '&Along' if self._linear else 'Centr&e'
        self._reference = ElidedComboBox()
        self._reference.setAccessibleName(along.replace('&', ''))
        self._reference.setSizePolicy(
            QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        ref_label = QLabel(along)
        ref_label.setBuddy(self._reference)
        form.addRow(ref_label, self._reference)
        self._count = QLineEdit()
        self._count.setAccessibleName('Count')
        self._count.setSizePolicy(
            QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self._count.setText(str(
            DEFAULT_COUNT_LINEAR if self._linear else DEFAULT_COUNT_CIRCULAR))
        count_label = QLabel('Co&unt')
        count_label.setBuddy(self._count)
        form.addRow(count_label, self._count)
        if self._linear:
            self._spacing = QLineEdit()
            self._spacing.setAccessibleName(
                f'Spacing ({unit_label(self._unit)})')
            self._spacing.setSizePolicy(
                QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
            self._spacing.setText(default_spacing_text(self._unit))
            spacing_label = QLabel(
                f'&Spacing ({unit_label(self._unit)})')
            spacing_label.setBuddy(self._spacing)
            form.addRow(spacing_label, self._spacing)
            self._skip = QLineEdit()
            self._skip.setAccessibleName('Skip copies')
            self._skip.setSizePolicy(
                QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
            skip_label = QLabel('S&kip copies')
            skip_label.setBuddy(self._skip)
            form.addRow(skip_label, self._skip)
            self._reverse = QCheckBox(REVERSE_LABEL)
            self._reverse.setAccessibleName(REVERSE_LABEL.replace('&', ''))
            self._every = self._reverse
            form.addRow('', self._reverse)
        else:
            self._angle = QLineEdit()
            self._angle.setAccessibleName('Angle')
            self._angle.setSizePolicy(
                QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
            self._angle.setText(f'{DEFAULT_ANGLE:g}')
            angle_label = QLabel('&Angle (°)')
            angle_label.setBuddy(self._angle)
            form.addRow(angle_label, self._angle)
        root.addLayout(form)
        self._install_note(
            root, name=object_name + 'Note',
            accessible=title.rstrip('…') + ' status',
            scroll=True, selectable=True)
        self._note.setTextFormat(Qt.TextFormat.PlainText)
        ok_tip = OK_TOOLTIP_LINEAR if self._linear else OK_TOOLTIP_CIRCULAR
        self._install_buttons(root, ok_tooltip=ok_tip)
        self._fill_reference()
        self._reference.currentIndexChanged.connect(self._refresh_validity)
        self._count.textChanged.connect(self._refresh_validity)
        if self._spacing is not None:
            self._spacing.textChanged.connect(self._refresh_validity)
        if self._skip is not None:
            self._skip.textChanged.connect(self._refresh_validity)
        if self._reverse is not None:
            self._reverse.toggled.connect(self._refresh_validity)
        if self._angle is not None:
            self._angle.textChanged.connect(self._refresh_validity)
        self._remember_empty_min_height()
        self._apply_chrome()
        self._refresh_validity()

    def chosen(self):
        return self._reference.currentData()

    def _fill_reference(self) -> None:
        self._reference.blockSignals(True)
        self._reference.clear()
        if self._linear:
            self._reference.addItem(display_name(AXIS_X), AXIS_X)
            self._reference.addItem(display_name(AXIS_Y), AXIS_Y)
            seen = set()
            constructions = []
            others = []
            for item in self._pool:
                if not isinstance(item, OverlayLine):
                    continue
                name = str(getattr(item, 'name', '') or '')
                if not name or name in seen:
                    continue
                seen.add(name)
                label = display_name(item)
                if 'construction' in label:
                    constructions.append((label, name))
                else:
                    others.append((label, name))
            for label, name in constructions + others:
                self._reference.addItem(label, name)
        else:
            self._reference.addItem(display_name(ORIGIN), ORIGIN)
            seen = set()
            for item in self._pool:
                if not isinstance(item, OverlayPoint) or is_overlay_origin(item):
                    continue
                name = str(getattr(item, 'name', '') or '')
                if not name or name in seen:
                    continue
                seen.add(name)
                self._reference.addItem(display_name(item), name)
        seed = seed_reference(self._kind, self._picked)
        data = seed if seed in (AXIS_X, AXIS_Y, ORIGIN) else str(
            getattr(seed, 'name', '') or '')
        index = self._reference.findData(data)
        if index < 0:
            index = 0
        self._reference.setCurrentIndex(index)
        self._reference.blockSignals(False)

    def _chosen_entity(self):
        data = self._reference.currentData()
        if data in (AXIS_X, AXIS_Y, ORIGIN):
            return data
        name = str(data or '')
        for item in self._picked:
            if str(getattr(item, 'name', '') or '') == name:
                return item
        for item in self._pool:
            if str(getattr(item, 'name', '') or '') == name:
                return item
        return data

    def _copies(self) -> tuple:
        return copies_for(self._picked, self._chosen_entity())

    def _parsed(self):
        copies = self._copies()
        if not copies:
            return None, NOTHING_SELECTED, False
        count, note = parse_count(self._count.text())
        if count is None:
            return None, note or NEED_COUNT, False
        skip = ()
        spacing_si = None
        angle_deg = None
        if self._linear:
            spacing_si, note = parse_spacing(
                self._spacing.text() if self._spacing is not None else '',
                self._unit)
            if spacing_si is None:
                return None, note, False
            if self._reverse is not None and self._reverse.isChecked():
                spacing_si = -abs(float(spacing_si))
            skip, note = parse_skip(
                self._skip.text() if self._skip is not None else '', count)
            if skip is None:
                return None, note, False
            readback = linear_readback(count, skip)
        else:
            angle_deg, note = parse_angle(
                self._angle.text() if self._angle is not None else '')
            if angle_deg is None:
                return None, note or NEED_ANGLE or ANGLE_RANGE, False
            readback = circular_readback(count, angle_deg)
        preview = dry_preview(
            self._kind, copies, self._chosen_entity(), count,
            spacing_si=spacing_si, skip=skip, angle_deg=angle_deg)
        if isinstance(preview, Refusal):
            return None, str(preview), False
        spec = {
            'copies': copies,
            'reference': self._chosen_entity(),
            'count': count,
            'spacing_si': spacing_si,
            'skip': skip,
            'angle_deg': angle_deg,
        }
        return spec, readback, True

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
        placed = getattr(
            getattr(self._window, '_viewport', None), 'sketch_plane', None)
        labels, refused = copies_naming(
            self._copies(),
            source=current_source(self._window),
            placed=placed,
        )
        self._entities.setText(', '.join(labels))
        spec, note, ok = self._parsed()
        if refused:
            # The write would refuse: say so now, keep the pick listed.
            spec, note, ok = None, unnameable_note(refused, self._kind), False
        informational = bool(ok and note)
        self.set_status(note or '', informational=informational)
        if getattr(self, '_ok', None) is not None:
            self._ok.setEnabled(bool(ok))
        chains = ()
        if spec is not None and ok:
            chains = preview_chains(
                self._kind, spec['copies'], spec['reference'], spec['count'],
                spacing_si=spec['spacing_si'], skip=spec['skip'],
                angle_deg=spec['angle_deg'])
        self._show_preview(chains)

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
        if getattr(self, '_keeping_pattern_frame', False):
            return
        self._keeping_pattern_frame = True
        try:
            if self.isVisible():
                self._keep_frame_on_screen()
        finally:
            self._keeping_pattern_frame = False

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

    def _apply(self, selection):
        if not selection:
            spec, note, ok = self._parsed()
            if not ok:
                return Refusal(note or NOTHING_SELECTED)
            selection = spec
        return apply_pattern_to_window(
            self._window, self._kind, selection['copies'],
            selection['reference'], selection['count'],
            spacing_si=selection['spacing_si'], skip=selection['skip'],
            angle_deg=selection['angle_deg'], base=self._base)


def dry_preview(kind, copies, reference, count, *, spacing_si=None,
                skip=(), angle_deg=None):
    from kenforma.ui.product_sketch_pattern import dry_run
    return dry_run(
        kind, copies, reference, count,
        spacing_si=spacing_si, skip=skip, angle_deg=angle_deg)


def open_sketch_pattern(window, kind=LINEAR):
    """Disabled reason on the status bar, else the modal form."""
    reason = sketch_disabled_reason(window)
    if reason:
        return open_clear_dialog(window, None, disabled_reason=reason)
    dialog = SketchPatternDialog(
        dialog_parent(window), window=window, kind=kind)
    return open_clear_dialog(window, dialog, disabled_reason='')
