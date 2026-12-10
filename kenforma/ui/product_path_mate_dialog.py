"""
kenforma.ui.product_path_mate_dialog
====================================
Ctrl+K Path Mate… form on :class:`ClearDialogBase`, modeless on the
one pick session (the Fillet / Shell pattern).

Pick-first: while the form is open a viewport click on a vertex fills
the Point component and the Point fields; a click on a straight edge
fills the Path component and the Path start / end fields. The fields
stay editable as the typed fallback (mm, display precision). A curved
edge or a click off any vertex/edge shows a plain note and leaves the
fields unchanged. A pick writes nothing; OK is the only write.

Official typography: FontChange then ``QTimer.singleShot(0,
_fit_to_font)``; the note sits in a scroll area that shrinks so OK /
Cancel stay on screen while the note keeps heightForWidth.
"""

from __future__ import annotations

from PyQt6.QtCore import QEvent, QTimer
from PyQt6.QtWidgets import (
    QDialog, QFormLayout, QHBoxLayout, QLabel, QLineEdit, QSizePolicy,
)

from kenforma.ui.product_clear_dialog_base import (
    ClearDialogBase, ElidedComboBox, dialog_parent,
)
from kenforma.ui.product_path_mate import (
    AXES,
    CURVED_EDGE,
    OBJECT_NAME,
    OK_TOOLTIP,
    PICKED_PATH,
    PICKED_POINT,
    TITLE,
    apply_path_mate_to_window,
    format_mm,
    instance_rows,
    last_pick_result,
    path_mate_disabled_reason,
    path_pick_from_result,
    seed_path_mate_from_selection,
    strip_zwsp,
    validate_path_mate,
    wrap_note_breaks,
)


_NOTE_EMPTY_HEIGHT = 36
_NOTE_BUTTON_GAP = 10
_DIALOG_MIN_WIDTH = 420
_EDIT_MIN_WIDTH = 48
#: Shown while every path field is still empty (informational, OK off).
PICK_PROMPT = (
    'Pick a vertex for the point and a straight edge for the path, or '
    'type the coordinates in mm.'
)


class PathMateDialog(ClearDialogBase):
    """A point on one component that slides along a path on another."""

    def __init__(self, parent=None, *, window):
        super().__init__(parent)
        self.setModal(False)
        self._window = window
        self._fitting = False
        self._fitting_note = False
        self._keeping_frame = False
        self._last_available_geom = None
        self._error = ''
        self._seed_note = ''
        self.setObjectName(OBJECT_NAME)
        self.setWindowTitle(TITLE)
        self.setMinimumWidth(_DIALOG_MIN_WIDTH)
        root, form = self._root_layout(), QFormLayout()
        form.setFieldGrowthPolicy(
            QFormLayout.FieldGrowthPolicy.ExpandingFieldsGrow)
        self._point_part = self._combo('Point component')
        self._point = self._triple('Point')
        self._path_part = self._combo('Path component')
        self._start = self._triple('Path start')
        self._end = self._triple('Path end')
        self._combos = (self._point_part, self._path_part)
        self._edits = self._point + self._start + self._end
        form.addRow(self._buddy('Point component', self._point_part, 'P'),
                    self._point_part)
        form.addRow(self._buddy('Point (mm)', self._point[0], 'o'),
                    self._row(self._point))
        form.addRow(self._buddy('Path component', self._path_part, 'a'),
                    self._path_part)
        form.addRow(self._buddy('Path start (mm)', self._start[0], 's'),
                    self._row(self._start))
        form.addRow(self._buddy('Path end (mm)', self._end[0], 'e'),
                    self._row(self._end))
        root.addLayout(form)
        self._install_note(
            root, name=OBJECT_NAME + 'Note', accessible=TITLE + ' status',
            scroll=True, selectable=True)
        root.addSpacing(_NOTE_BUTTON_GAP)
        self._install_buttons(root, ok_tooltip=OK_TOOLTIP)
        self._fill_rows()
        self._open_roles = self._roles()
        self._touched_roles = set()
        for combo in self._combos:
            combo.currentIndexChanged.connect(self._refresh_validity)
            combo.activated.connect(
                lambda _i, c=combo: self._touch_role(c))
        for edit in self._edits:
            edit.textChanged.connect(self._refresh_validity)
        self._remember_empty_min_height()
        self._apply_chrome()
        self._refresh_validity()

    def _combo(self, accessible: str) -> ElidedComboBox:
        combo = ElidedComboBox()
        combo.setAccessibleName(accessible)
        combo.setSizePolicy(
            QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        return combo

    def _triple(self, label: str) -> tuple:
        edits = []
        for axis in AXES:
            edit = QLineEdit()
            edit.setAccessibleName(f'{label} {axis} (mm)')
            edit.setPlaceholderText(axis)
            # Three fields share a row; let them narrow at 26 px / DPI 144
            # so the frame fits the screen (the layout still splits the
            # row evenly, so each field keeps a third of the width).
            edit.setMinimumWidth(_EDIT_MIN_WIDTH)
            edit.setSizePolicy(
                QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
            edits.append(edit)
        return tuple(edits)

    def _row(self, edits):
        row = QHBoxLayout()
        row.setContentsMargins(0, 0, 0, 0)
        for edit in edits:
            row.addWidget(edit, 1)
        return row

    def _buddy(self, label: str, widget, mnemonic: str) -> QLabel:
        at = label.index(mnemonic)
        named = QLabel(label[:at] + '&' + label[at:])
        named.setBuddy(widget)
        return named

    def _fill_rows(self) -> None:
        instances = instance_rows(self._window)
        for index, combo in enumerate(self._combos):
            combo.blockSignals(True)
            combo.clear()
            for label, value in instances:
                combo.addItem(label, value)
            combo.blockSignals(False)
            if combo.count() > 0:
                combo.setCurrentIndex(min(index, combo.count() - 1))
        for edit in self._point:
            edit.setText('0')
        seed = seed_path_mate_from_selection(
            getattr(self._window, 'selection', None))
        if not seed:
            inst = str(getattr(self._window, '_selected_instance_name', '')
                       or '').strip()
            if inst:
                seed = (inst, '')
        if not seed:
            return
        self._seed_components(seed)
        self._seed_geometry()

    def _seed_components(self, seed) -> None:
        inst_point, inst_path = seed
        for combo, value in ((self._point_part, inst_point),
                             (self._path_part, inst_path)):
            if value:
                index = combo.findData(value)
                if index >= 0:
                    combo.setCurrentIndex(index)
        if not inst_path and self._path_part.currentData() == \
                self._point_part.currentData():
            for index in range(self._path_part.count()):
                if self._path_part.itemData(index) != \
                        self._point_part.currentData():
                    self._path_part.setCurrentIndex(index)
                    break

    def _seed_geometry(self) -> None:
        """Open-time seed from the pick that made the live selection.

        Only the viewport's last rich pick on the selection's latest
        (instance, face) counts, so an older click is never reused. A
        vertex fills the Point; a straight edge fills Path start / end;
        a curved edge leaves Path start / end blank and shows the
        curved-edge note. Nothing is approximated; the fields stay
        editable.
        """
        self._seeded_roles = set()
        key = getattr(getattr(self._window, 'selection', None),
                      'latest', None)
        if callable(key):
            key = key()
        result = last_pick_result(self._window)
        if not key or result is None:
            return
        if (getattr(result, 'instance_name', None),
                getattr(result, 'face', None)) != tuple(key)[:2]:
            return
        pick = path_pick_from_result(self._window, result)
        if pick is None:
            return
        if pick.kind == 'vertex':
            self._select(self._point_part, pick.instance)
            self._fill(self._point, pick.point_mm)
            self._seeded_roles.add('point')
            self._move_off(self._path_part, self._point_part)
        elif pick.kind == 'edge':
            self._select(self._path_part, pick.instance)
            self._fill(self._start, pick.points_mm[0])
            self._fill(self._end, pick.points_mm[1])
            self._seeded_roles.add('path')
            self._move_off(self._point_part, self._path_part)
        elif pick.message == CURVED_EDGE.format(inst=pick.instance):
            for edit in self._start + self._end:
                edit.blockSignals(True)
                edit.setText('')
                edit.blockSignals(False)
            self._seed_note = pick.message

    def _roles(self) -> dict:
        """Each role's component and field texts, to spot user edits."""
        return {
            'point': (self._point_part.currentData(),
                      tuple(edit.text() for edit in self._point)),
            'path': (self._path_part.currentData(),
                     tuple(edit.text() for edit in self._start + self._end)),
        }

    def _touch_role(self, combo) -> None:
        """Mark ``combo``'s role touched: the user re-chose it."""
        if combo is self._point_part:
            self._touched_roles.add('point')
        elif combo is self._path_part:
            self._touched_roles.add('path')

    def _untouched(self, role: str) -> bool:
        """True while ``role`` still holds the auto-default from open.

        A role the open-time seed filled, or that the user re-chose
        (combo ``activated``), is never moved. After this dialog's own
        ``_move_off``, a later pick on the same part reports SAME_PART:
        the moved role no longer matches the open snapshot. That is
        intended.
        """
        opened = getattr(self, '_open_roles', None)
        # A role the open-time seed filled from the user's pick is set by
        # the user: moving it would keep that pick's coordinates on
        # another component.
        if role in getattr(self, '_seeded_roles', ()):
            return False
        if role in getattr(self, '_touched_roles', ()):
            return False
        return opened is not None and self._roles()[role] == opened[role]

    def _move_off(self, combo, keep) -> None:
        """Point ``combo`` at the first component that ``keep`` is not.

        After this dialog's own move-off, a later same-part pick reports
        SAME_PART because the moved role no longer matches the open
        snapshot. That is intended.
        """
        if combo.currentData() != keep.currentData():
            return
        for index in range(combo.count()):
            if combo.itemData(index) != keep.currentData():
                combo.blockSignals(True)
                combo.setCurrentIndex(index)
                combo.blockSignals(False)
                return

    # ── picks (pick_session callbacks; never write source) ────────────────

    def _this_click(self, hit):
        """The rich last pick, only when it is this same click.

        ``wizard_hit`` carries the click's world point; a stashed pick
        with another point is an earlier click and is not reused.
        """
        world = getattr(hit, 'world', None)
        if world is None:
            world = getattr(hit, 'point', None)
        last = last_pick_result(self._window)
        if world is None or last is None:
            return None
        if getattr(last, 'point', None) != world:
            return None
        return path_pick_from_result(self._window, last)

    def pick_filter(self, hit):
        """``None`` to accept a vertex or straight-edge pick, else the note."""
        pick = self._this_click(hit)
        if pick is not None and pick.kind == 'refuse':
            return pick.message
        return None

    def preview_pick(self, hit) -> None:
        self.apply_pick(self._this_click(hit))

    def apply_pick(self, pick) -> None:
        """Fill the role a pick resolves to. A refusal leaves the fields."""
        if pick is None:
            return
        if pick.kind == 'refuse':
            self.set_status(pick.message)
            return
        if pick.kind == 'vertex':
            self._select(self._point_part, pick.instance)
            self._fill(self._point, pick.point_mm)
            # Like the open-time seed, move an untouched Path off the
            # picked component; a Path the user chose is never clobbered
            # (#4232 UXC F4).
            if self._untouched('path'):
                self._move_off(self._path_part, self._point_part)
            message = PICKED_POINT.format(inst=pick.instance)
        elif pick.kind == 'edge':
            self._select(self._path_part, pick.instance)
            self._fill(self._start, pick.points_mm[0])
            self._fill(self._end, pick.points_mm[1])
            if self._untouched('point'):
                self._move_off(self._point_part, self._path_part)
            message = PICKED_PATH.format(inst=pick.instance)
        else:
            return
        self._refresh_validity()
        if not self._error:
            self.set_status(message, informational=True)

    def _select(self, combo, value) -> None:
        index = combo.findData(value)
        if index >= 0:
            combo.blockSignals(True)
            combo.setCurrentIndex(index)
            combo.blockSignals(False)

    def _fill(self, edits, values_mm) -> None:
        for edit, value in zip(edits, values_mm):
            edit.blockSignals(True)
            edit.setText(format_mm(value))
            edit.blockSignals(False)

    def cancel(self) -> None:
        """A second pick session or Run. Write nothing."""
        self.reject()

    def done(self, result: int) -> None:
        from kenforma.ui.pick_session import release
        release(self)
        super().done(result)

    def accept(self) -> None:
        """Drop the session first so the rebuild's Run cannot close us."""
        from kenforma.ui.pick_session import release
        release(self)
        if self.commit():
            QDialog.accept(self)
            return
        start_session(self)

    def changeEvent(self, event):  # noqa: N802
        super().changeEvent(event)
        if event is not None and event.type() == QEvent.Type.FontChange:
            QTimer.singleShot(0, self._fit_to_font)

    def showEvent(self, event) -> None:  # noqa: N802
        super().showEvent(event)
        self._fit_to_font()
        self._snap_available_geom()

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        if self.isVisible():
            self._ensure_note_height()

    def _cap_width_to_screen(self) -> None:
        """Keep the client no wider than the screen minus frame chrome."""
        max_w = self._max_available_width()
        if int(self.width()) > max_w:
            self.setMinimumWidth(min(_DIALOG_MIN_WIDTH, max_w))
            self.resize(max_w, int(self.height()))
            # The narrower form can need more height than the old width
            # did; never leave the client under its minimum (UI r879_:
            # DPI 144 / 400 screen / 26 px was 355 < 372).
            layout = self.layout()
            if layout is not None:
                layout.activate()
            needed = int(self.minimumSizeHint().height())
            if int(self.height()) < needed:
                self.resize(max_w, needed)

    def _keep_frame_on_screen(self) -> None:
        """Park OK / Cancel inside availableGeometry after a live grow.

        A five-row Path Mate form plus a wrapped refusal can be taller
        than the offscreen 533×533 cell at official 26 px. Cap the
        frame to the available height by shrinking the scroll viewport,
        leaving the note label at heightForWidth so the sentence stays
        reachable, and then translate the frame back in.
        """
        if getattr(self, '_keeping_frame', False):
            return
        screen = self.screen()
        if screen is None:
            return
        # A user resize wider than the screen (or a later screen shrink)
        # is capped too, before the height pass below (#4382 UXC LOW-1).
        self._keeping_frame = True
        try:
            self._cap_width_to_screen()
            available = screen.availableGeometry()
            self.setMinimumHeight(0)
            for _ in range(4):
                frame = self.frameGeometry()
                overflow = int(frame.height()) - int(available.height())
                if overflow <= 0:
                    break
                note = getattr(self, '_note', None)
                scroll = getattr(self, '_note_scroll', None)
                if scroll is not None:
                    shrunken = max(1, int(scroll.height()) - overflow)
                    scroll.setMinimumHeight(shrunken)
                    scroll.setMaximumHeight(shrunken)
                    if note is not None:
                        needed = note.heightForWidth(max(note.width(), 1))
                        if needed > 0:
                            note.setMinimumHeight(needed)
                            note.setMaximumHeight(16777215)
                elif note is not None:
                    shrunken = max(0, int(note.minimumHeight()) - overflow)
                    note.setMinimumHeight(shrunken)
                    note.setMaximumHeight(
                        max(shrunken, 1) if overflow else 16777215)
                self.resize(
                    int(self.width()), max(1, int(self.height()) - overflow))
            frame = self.frameGeometry()
            chrome_h = max(0, int(frame.height()) - int(self.height()))
            self.setMaximumHeight(max(1, int(available.height()) - chrome_h))
            frame = self.frameGeometry()
            dx = min(0, available.right() - frame.right())
            dy = min(0, available.bottom() - frame.bottom())
            dx = max(dx, available.left() - frame.left())
            dy = max(dy, available.top() - frame.top())
            if dx or dy:
                self.move(self.x() + dx, self.y() + dy)
        finally:
            self._keeping_frame = False

    def _snap_width_to_home(self) -> None:
        # Path Mate sizes through _fit_to_font (adjustSize, the user
        # width, the screen cap), not the Clear-dialog 13 px home: a
        # live 13->26->13 on a 1000 screen snapped to that home (640)
        # instead of the fresh 13 px width (533).
        return

    def _snap_available_geom(self) -> None:
        screen = self.screen()
        if screen is None:
            self._last_available_geom = None
            return
        available = screen.availableGeometry()
        self._last_available_geom = (
            int(available.x()), int(available.y()),
            int(available.width()), int(available.height()))

    def _refit_for_screen(self) -> None:
        # Path Mate sizes through _fit_to_font, not the Clear-dialog
        # wrapped-row relayout. After #4380 a same-size
        # availableGeometryChanged at 26 px bounced height
        # (386→372 at DPI 96/120; 336↔372 at DPI 144).
        if (not self.isVisible() or self._internal_resize()
                or getattr(self, '_fitting', False)
                or getattr(self, '_fitting_note', False)):
            return
        screen = self.screen()
        if screen is None:
            return
        available = screen.availableGeometry()
        key = (
            int(available.x()), int(available.y()),
            int(available.width()), int(available.height()))
        if getattr(self, '_last_available_geom', None) == key:
            return
        self._last_available_geom = key
        self._relayouting = True
        try:
            self._unnarrow_for_grow()
        finally:
            self._relayouting = False
        self._fit_to_font()

    def _fit_to_font(self) -> None:
        if not self.isVisible() or self._fitting:
            return
        self._fitting = True
        try:
            self.setMaximumHeight(16777215)
            note = getattr(self, '_note', None)
            scroll = getattr(self, '_note_scroll', None)
            if note is not None:
                note.setMinimumHeight(_NOTE_EMPTY_HEIGHT)
                note.setMaximumHeight(16777215)
            if scroll is not None:
                scroll.setMinimumHeight(_NOTE_EMPTY_HEIGHT)
                scroll.setMaximumHeight(16777215)
            self.adjustSize()
            # adjustSize() takes the preferred width; a user width (a
            # resize() or a drag) holds across a font or screen refit,
            # as on the 12 Clear dialogs. The layout minimum still
            # floors it and the screen cap below still caps it (#4405
            # UXC MED: 500 went to 533 / 426 / 442 on a 533->1000 grow).
            user = int(getattr(self, '_user_width', 0) or 0)
            if user > 0:
                self.resize(user, int(self.height()))
            # The frame chrome counts too: adjustSize() can leave the
            # client as wide as the screen (533 client / 537 frame on a
            # 533 screen, #4375 UXC standing MED). Cap the client width
            # before the note is measured, so it wraps to the new width.
            self._cap_width_to_screen()
            self._ensure_note_height()
            # adjustSize() ran with the note at its 36 px empty floor;
            # once the note holds its sentence height, drop that slack
            # so it does not open a gap above the note (#4405 UXC LOW).
            layout = self.layout()
            if layout is not None:
                layout.activate()
            target = max(int(self.minimumSizeHint().height()),
                         int(self.sizeHint().height()))
            if int(self.height()) > target:
                self.resize(int(self.width()), target)
            self._keep_frame_on_screen()
        finally:
            self._fitting = False

    def _ensure_note_height(self) -> None:
        if not self.isVisible() or self._fitting_note or getattr(
                self, '_keeping_frame', False):
            return
        self._fitting_note = True
        try:
            note = getattr(self, '_note', None)
            scroll = getattr(self, '_note_scroll', None)
            if note is None:
                return
            if not note.text():
                note.setMinimumHeight(_NOTE_EMPTY_HEIGHT)
                note.setMaximumHeight(_NOTE_EMPTY_HEIGHT)
                if scroll is not None:
                    scroll.setMinimumHeight(_NOTE_EMPTY_HEIGHT)
                    scroll.setMaximumHeight(_NOTE_EMPTY_HEIGHT)
                self._keep_frame_on_screen()
                return
            layout = self.layout()
            if layout is not None:
                layout.activate()
            width = max(note.width(), 1)
            # QLabel.heightForWidth() is floored by the label's own
            # minimum height, so the 36 px empty floor from _fit_to_font
            # read back as the sentence height (#4405 UXC LOW: note 50 /
            # hfw 36 for a one-line refusal). Measure without it, and
            # hold the scroll viewport to the sentence so the extra
            # adjustSize() height does not open under it.
            note.setMinimumHeight(0)
            needed = note.heightForWidth(width)
            if needed > 0:
                note.setMinimumHeight(needed)
                note.setMaximumHeight(16777215)
                if scroll is not None:
                    scroll.setMinimumHeight(needed)
                    scroll.setMaximumHeight(needed)
            if layout is not None:
                layout.activate()
            hint = self.minimumSizeHint()
            target_h = max(self.height(), hint.height())
            if note.height() < max(note.minimumHeight(), needed):
                target_h = max(
                    target_h,
                    self.height() + (
                        max(note.minimumHeight(), needed) - note.height()))
            if self.height() < target_h:
                self.resize(max(self.width(), hint.width()), target_h)
            self._keep_frame_on_screen()
        finally:
            self._fitting_note = False

    def _refresh_validity(self) -> None:
        selection = self._selection()
        note = validate_path_mate(selection)
        blank = all(
            not edit.text().strip() for edit in self._start + self._end)
        prompt = (not note or note.startswith('Enter ')) and blank
        if self._seed_note and blank:
            # A curved edge in the live selection: say why the path is
            # blank until the user types or picks one (OK stays off).
            self.set_status(self._seed_note)
        elif prompt and self._point_part.currentData() != \
                self._path_part.currentData():
            # The pick prompt rides on the main status bar (open_path_mate)
            # so the note stays empty at open, like every Ctrl+K dialog.
            self.set_status('', informational=True)
        else:
            self.set_status(note)
        ready = (
            all(combo.count() > 0 for combo in self._combos)
            and bool(selection[0]) and bool(selection[4])
            and not note
        )
        if getattr(self, '_ok', None) is not None:
            self._ok.setEnabled(ready)

    def _selection(self):
        point = tuple(edit.text() for edit in self._point)
        start = tuple(edit.text() for edit in self._start)
        end = tuple(edit.text() for edit in self._end)
        return ((self._point_part.currentData() or '',) + point
                + (self._path_part.currentData() or '',) + start + end)

    def set_status(self, text: str, *, informational: bool = False) -> None:
        """Wrap the note for layout; tooltip / ``_error`` stay copyable."""
        clean = strip_zwsp(text or '')
        super().set_status(
            wrap_note_breaks(clean), informational=informational)
        self._error = '' if informational else clean
        note = getattr(self, '_note', None)
        if note is not None:
            note.setToolTip(clean)
        if self.isVisible():
            self._keep_frame_on_screen()

    def _apply(self, selection):
        return apply_path_mate_to_window(self._window, selection)


def start_session(dialog) -> None:
    from kenforma.ui.pick_session import start
    start(dialog, pick_filter=dialog.pick_filter,
          on_preview=dialog.preview_pick, on_commit=dialog.accept)


def open_path_mate(window):
    """Disabled reason on the status bar, else a modeless pick form."""
    reason = path_mate_disabled_reason(window)
    if reason:
        show = getattr(getattr(window, '_statusbar', None), 'show_error', None)
        if callable(show):
            show(reason)
        return None
    from kenforma.ui.fillet_dialog import _show_if_session_owner

    dialog = PathMateDialog(dialog_parent(window), window=window)
    if window is not None:
        window._path_mate_dialog = dialog
    start_session(dialog)
    _show_if_session_owner(dialog)
    show = getattr(getattr(window, '_statusbar', None), 'show_message', None)
    if callable(show):
        show(PICK_PROMPT)
    return dialog
