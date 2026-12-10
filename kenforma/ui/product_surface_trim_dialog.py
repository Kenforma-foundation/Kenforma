"""
kenforma.ui.product_surface_trim_dialog
=======================================
Ctrl+K Trim Surface… form on :class:`ClearDialogBase`.

Surface (the body to trim), Tool (a planar surface body), a typed Keep
point in the document's length unit, and an optional name. The two
combos seed from the real ``window.selection``: the first picked
surface body fills Surface and the next one Tool. Every build refusal
is the kernel's own, found by running ``Part.surface_trim`` on a copy
(its OpenCASCADE call-time check), so OK is enabled exactly when the
line it writes is accepted. The note sits in a scroll area so OK /
Cancel stay on screen while the note keeps heightForWidth. OK is the
only write (one undo step); Cancel / Esc write nothing.
"""

from __future__ import annotations

from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import (
    QFormLayout, QHBoxLayout, QLabel, QLayout, QLineEdit, QSizePolicy,
)

from kenforma.ui.picking import Refusal
from kenforma.ui.product_name_warning import WarningNoteMixin
from kenforma.ui.product_clear_dialog_base import (
    ClearDialogBase, ElidedComboBox, dialog_parent, open_clear_dialog,
)
from kenforma.ui.product_pipe_run import unit_label
from kenforma.ui.product_surface_trim import (
    NEED_TARGET,
    TITLE_SURFACE_TRIM,
    apply_surface_trim_to_window,
    preflight_surface_trim_checked,
    seed_trim_indices,
    KEEP_FROM_PICK,
    KEEP_TYPED,
    is_keep_off_refusal,
    keep_seed,
    keep_text,
    picked_keep_off_copy,
    surface_body_names,
    surface_trim_disabled_reason,
    validate_surface_trim_input,
    window_unit,
)

OBJECT_NAME = 'SurfaceTrimDialog'
OK_TOOLTIP = 'Trim the surface and add the result to the part (one undo step).'
READY_NOTE = ('Trims {target} with {tool} and keeps the piece at '
              '({x}, {y}, {z}) {unit}. {target} is replaced by the result.')
KEEP_HINT = ('Type a point on the piece of {target} to keep, in {unit}. '
             'It must not lie on the cut.')
# No OpenCASCADE: the call is accepted but the cut is not checked, so
# the ready line would overclaim. OK stays on (no success-to-error).
UNCHECKED_WARNING = (
    "OpenCASCADE isn't installed, so the cut isn't checked. A tool that "
    'misses {target}, or a keep point off it, fails when the file builds.')
UNCHECKED_NOTE = 'Adds a trim of {target} with {tool}.'
# Opening width at 13 px (the base re-derives it at other sizes).
MIN_WIDTH_13PX = 340
_AXES = ('X', 'Y', 'Z')


def _shown(value: float) -> str:
    return f'{float(value):g}'


class SurfaceTrimDialog(WarningNoteMixin, ClearDialogBase):
    """One ``part.surface_trim(...)`` line. Create only."""

    def __init__(self, parent=None, *, window):
        super().__init__(parent)
        self._window = window
        self._part = getattr(window, '_last_part', None)
        self._unit = window_unit(window)
        self._geo_cache: dict = {}
        self.setObjectName(OBJECT_NAME)
        self.setWindowTitle(TITLE_SURFACE_TRIM.rstrip('\u2026'))
        root, form = self._root_layout(), QFormLayout()
        form.setFieldGrowthPolicy(
            QFormLayout.FieldGrowthPolicy.ExpandingFieldsGrow)

        names = surface_body_names(self._part)
        target_i, tool_i = seed_trim_indices(names, window)
        self._target = self._combo('Target', 'Surface', names, target_i)
        target_label = QLabel('&Surface')
        target_label.setBuddy(self._target)
        form.addRow(target_label, self._target)
        self._tool = self._combo('Tool', 'Tool', names, tool_i)
        tool_label = QLabel('&Tool')
        tool_label.setBuddy(self._tool)
        form.addRow(tool_label, self._tool)

        row = QHBoxLayout()
        row.setContentsMargins(0, 0, 0, 0)
        self._keep = []
        for axis in _AXES:
            edit = QLineEdit()
            edit.setObjectName(OBJECT_NAME + 'Keep' + axis)
            edit.setAccessibleName(f'Keep {axis} ({unit_label(self._unit)})')
            edit.setPlaceholderText(axis)
            edit.setSizePolicy(
                QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
            row.addWidget(edit)
            self._keep.append(edit)
        keep_label = QLabel(f'&Keep ({unit_label(self._unit)})')
        keep_label.setBuddy(self._keep[0])
        form.addRow(keep_label, row)
        # Keep seeds from the hit point of the face click still in the
        # selection; typing any coordinate makes the source 'Typed'.
        self._keep_seed = keep_seed(window, self._unit)
        if self._keep_seed is not None:
            for edit, value in zip(self._keep, self._keep_seed[1]):
                edit.setText(keep_text(value))
        self._keep_source = QLabel()
        self._keep_source.setObjectName(OBJECT_NAME + 'KeepSource')
        self._keep_source.setAccessibleName('Keep point source')
        self._keep_source.setWordWrap(True)
        self._keep_source.setTextFormat(Qt.TextFormat.PlainText)
        self._keep_source.setSizePolicy(
            QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        form.addRow(QLabel('Keep from'), self._keep_source)
        self._show_keep_source()

        self._name = QLineEdit()
        self._name.setObjectName(OBJECT_NAME + 'Name')
        self._name.setAccessibleName('Name')
        self._name.setPlaceholderText('SurfaceTrim (automatic)')
        self._name.setSizePolicy(
            QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        name_label = QLabel('Na&me')
        name_label.setBuddy(self._name)
        form.addRow(name_label, self._name)

        root.addLayout(form)
        self._install_note(
            root, name=OBJECT_NAME + 'Note',
            accessible=TITLE_SURFACE_TRIM.rstrip('\u2026') + ' status',
            scroll=True, selectable=True)
        self._note.setTextFormat(Qt.TextFormat.PlainText)
        self._install_buttons(root, ok_tooltip=OK_TOOLTIP)
        self._target.currentIndexChanged.connect(self._refresh_validity)
        self._tool.currentIndexChanged.connect(self._refresh_validity)
        for edit in self._keep:
            edit.textEdited.connect(self._keep_edited)
            edit.textChanged.connect(self._refresh_validity)
        self._name.textChanged.connect(self._refresh_validity)
        self._remember_empty_min_height()
        self._apply_chrome()
        self._refresh_validity()
        self.resize(MIN_WIDTH_13PX,
                    max(1, int(self.minimumSizeHint().height())))

    def _combo(self, suffix, accessible, names, index):
        combo = ElidedComboBox()
        combo.setObjectName(OBJECT_NAME + suffix)
        combo.setAccessibleName(accessible)
        combo.setSizePolicy(
            QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        for name in names:
            combo.addItem(name, name)
        if 0 <= index < len(names):
            combo.setCurrentIndex(index)
        else:
            combo.setCurrentIndex(-1)
        return combo

    # -- state ---------------------------------------------------------------

    def chosen_target(self) -> str:
        return str(self._target.currentData() or '')

    def chosen_tool(self) -> str:
        return str(self._tool.currentData() or '')

    def keep_from_pick(self) -> bool:
        return self._keep_seed is not None

    def _show_keep_source(self) -> None:
        self._keep_source.setText(
            KEEP_FROM_PICK.format(face=self._keep_seed[0])
            if self._keep_seed is not None else KEEP_TYPED)

    def _keep_edited(self, *_args) -> None:
        if self._keep_seed is not None:
            self._keep_seed = None
            self._show_keep_source()

    def _parsed(self):
        """``(spec, note, ok, warning)``. ``note`` is a refusal, or the
        warning line(s) then the ready line; ``warning`` is the leading
        part of ``note`` to paint amber ('' for none)."""
        target, tool = self.chosen_target(), self.chosen_tool()
        texts = [edit.text() for edit in self._keep]
        unit = unit_label(self._unit)
        if target and tool and target != tool and \
                not any(t.strip() for t in texts):
            return None, KEEP_HINT.format(target=target, unit=unit), False, ''
        spec, error, _field = validate_surface_trim_input(
            target=target, tool=tool, keep=texts, unit=self._unit,
            name=self._name.text(), part=self._part)
        if spec is None:
            return None, error or NEED_TARGET, False, ''
        # The kernel result does not depend on the name (its prefix is
        # stripped), so cache per target, tool and keep point.
        key = (spec.target, spec.tool, spec.keep)
        if key not in self._geo_cache:
            self._geo_cache[key] = preflight_surface_trim_checked(
                self._part, spec)
        refusal, checked = self._geo_cache[key]
        if refusal:
            if self._keep_seed is not None and is_keep_off_refusal(refusal):
                refusal = picked_keep_off_copy(
                    self._keep_seed[0], spec.keep, target, self._unit)
            return None, refusal, False, ''
        if not checked:
            warns = [w for w in (error, UNCHECKED_WARNING.format(
                target=target)) if w]
            text = '\n'.join(
                warns + [UNCHECKED_NOTE.format(target=target, tool=tool)])
            return spec, text, True, '\n'.join(warns)
        x, y, z = (_shown(v) for v in spec.keep)
        ready = READY_NOTE.format(
            target=target, tool=tool, x=x, y=y, z=z, unit=unit)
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
        if getattr(self, '_keeping_trim_frame', False):
            return
        self._keeping_trim_frame = True
        try:
            if self.isVisible():
                self._cap_note_scroll_to_screen()
                self._keep_frame_on_screen()
                self._cap_note_scroll_to_screen()
        finally:
            self._keeping_trim_frame = False

    def _keep_frame_on_screen(self) -> None:
        """Cap height to availableGeometry, then park the frame inside it."""
        super()._keep_frame_on_screen()
        if not getattr(self, '_keeping_frame', False):
            self._clamp_frame_to_available()

    def _clamp_frame_to_available(self) -> None:
        """Move up/left and cap size so the frame stays in availableGeometry."""
        if getattr(self, '_clamping_trim_frame', False):
            return
        screen = self.screen()
        if screen is None or not self.isVisible():
            return
        self._clamping_trim_frame = True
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
            self._clamping_trim_frame = False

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
            return Refusal(note or NEED_TARGET)
        return apply_surface_trim_to_window(self._window, selection)


def open_surface_trim_dialog(window):
    """Disabled reason on the status bar, else the modal form."""
    reason = surface_trim_disabled_reason(window)
    if reason:
        return open_clear_dialog(window, None, disabled_reason=reason)
    dialog = SurfaceTrimDialog(dialog_parent(window), window=window)
    return open_clear_dialog(window, dialog, disabled_reason='')


__all__ = ('OBJECT_NAME', 'SurfaceTrimDialog', 'open_surface_trim_dialog')
