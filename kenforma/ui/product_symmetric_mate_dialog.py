"""
kenforma.ui.product_symmetric_mate_dialog
========================================
Ctrl+K Symmetric Mate… form: six ElidedComboBox rows on
:class:`ClearDialogBase`. Official typography: FontChange then
``QTimer.singleShot(0, _fit_to_font)``; a leftover pre-show note
minimum is reset while the dialog is visible.
"""

from __future__ import annotations

from PyQt6.QtCore import QEvent, QTimer
from PyQt6.QtWidgets import QFormLayout, QLabel, QSizePolicy

from kenforma.ui.product_clear_dialog_base import ClearDialogBase, ElidedComboBox
from kenforma.ui.product_symmetric_mate import (
    CANONICAL_FACES,
    OBJECT_NAME,
    OK_TOOLTIP,
    TITLE,
    apply_symmetric_mate_to_window,
    current_assembly,
    face_rows,
    instance_rows,
    seed_symmetric_mate_from_selection,
    strip_zwsp,
    validate_symmetric_mate,
    wrap_note_breaks,
)


_NOTE_EMPTY_HEIGHT = 36
_NOTE_BUTTON_GAP = 10
_DIALOG_MIN_WIDTH = 420
# Remedy first: at 26 px / DPI 144 on a 533 px screen the note scroller
# shows only its first lines, so the action must lead (#4236 UXC F4).
_UNKNOWN_FACE = (
    "Choose a planar face for {row}. '{ident}' is not one of the six "
    "planar faces (+X, -X, +Y, -Y, +Z, -Z)."
)


def _listed_picks(selection, listed):
    """``selection`` without picks on components the form cannot list."""
    if selection is None or isinstance(selection, (str, bytes)):
        return selection
    try:
        items = list(selection)
    except TypeError:
        return selection
    return [
        item for item in items
        if not isinstance(item, (tuple, list)) or len(item) < 2
        or str(item[0] or '').strip() in listed
    ]


class SymmetricMateDialog(ClearDialogBase):
    """Two faces to mirror and the plane they mirror about."""

    def __init__(self, parent=None, *, window):
        super().__init__(parent)
        self._window = window
        self._fitting = False
        self._fitting_note = False
        self._keeping_frame = False
        self._error = ''
        self.setObjectName(OBJECT_NAME)
        self.setWindowTitle(TITLE)
        self.setMinimumWidth(_DIALOG_MIN_WIDTH)
        root, form = self._root_layout(), QFormLayout()
        form.setFieldGrowthPolicy(
            QFormLayout.FieldGrowthPolicy.ExpandingFieldsGrow)
        self._first = self._combo('First component')
        self._first_face = self._combo('First face')
        self._second = self._combo('Second component')
        self._second_face = self._combo('Second face')
        self._plane = self._combo('Plane component')
        self._plane_face = self._combo('Plane face')
        self._combos = (
            self._first, self._first_face,
            self._second, self._second_face,
            self._plane, self._plane_face,
        )
        for label, combo, mnemonic in (
                ('First component', self._first, 'F'),
                ('First face', self._first_face, 'i'),
                ('Second component', self._second, 'S'),
                ('Second face', self._second_face, 'e'),
                ('Plane component', self._plane, 'P'),
                ('Plane face', self._plane_face, 'l')):
            form.addRow(self._buddy(label, combo, mnemonic), combo)
        root.addLayout(form)
        self._install_note(
            root, name=OBJECT_NAME + 'Note', accessible=TITLE + ' status',
            scroll=True, selectable=True)
        root.addSpacing(_NOTE_BUTTON_GAP)
        self._install_buttons(root, ok_tooltip=OK_TOOLTIP)
        self._fill_rows()
        for combo in self._combos:
            combo.currentIndexChanged.connect(
                lambda _i, c=combo: self._drop_unknown_face(c))
            combo.activated.connect(
                lambda _i, c=combo: self._drop_unknown_face(c, refresh=True))
            combo.currentIndexChanged.connect(self._refresh_validity)
        self._remember_empty_min_height()
        self._apply_chrome()
        self._refresh_validity()

    def _combo(self, accessible: str) -> ElidedComboBox:
        combo = ElidedComboBox()
        combo.setAccessibleName(accessible)
        combo.setSizePolicy(
            QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        return combo

    def _buddy(self, label: str, widget, mnemonic: str) -> QLabel:
        at = label.index(mnemonic)
        named = QLabel(label[:at] + '&' + label[at:])
        named.setBuddy(widget)
        return named

    def _fill_rows(self) -> None:
        self._unknown_faces = {}
        instances = instance_rows(self._window)
        roles = (self._first, self._second, self._plane)
        for index, combo in enumerate(roles):
            combo.blockSignals(True)
            combo.clear()
            for label, value in instances:
                combo.addItem(label, value)
            combo.blockSignals(False)
            if combo.count() > 0:
                combo.setCurrentIndex(min(index, combo.count() - 1))
        plus_x = CANONICAL_FACES.index('+X')
        for combo in (self._first_face, self._second_face, self._plane_face):
            combo.blockSignals(True)
            combo.clear()
            for label, value in face_rows():
                combo.addItem(label, value)
            combo.blockSignals(False)
            if combo.count() > plus_x:
                combo.setCurrentIndex(plus_x)
        # Picks on a component with no script variable are not listed,
        # so they must not take a role: dropping them first keeps the
        # roles that follow on the components the user did pick
        # (#4228 UI review MEDIUM-1).
        listed = {value for _label, value in instances}
        seed = seed_symmetric_mate_from_selection(
            _listed_picks(getattr(self._window, 'selection', None), listed))
        if not seed:
            inst = str(getattr(self._window, '_selected_instance_name', '')
                       or '').strip()
            face = str(getattr(self._window, '_selected_face_identifier', '')
                       or '').strip()
            if inst:
                seed = (inst, face, '', '', '', '')
        if not seed:
            return
        inst_a, face_a, inst_b, face_b, inst_p, face_p = seed

        def _apply(combo, value) -> bool:
            if not value:
                return False
            index = combo.findData(value)
            if index >= 0:
                combo.setCurrentIndex(index)
                return True
            return False

        def _apply_face(combo, value) -> None:
            # A pick that is not one of the six canonical faces (an edge,
            # a sketch outline) refuses its slot instead of silently
            # keeping the default (#4228 UXC F2).
            if value and not _apply(combo, value):
                self._unknown_faces[combo] = value

        # Faces seed only onto the component they were picked on: a pick
        # (or stale last-pick stub) whose component is not listed leaves
        # that pair's face at its default (#4228 UXC F1).
        for inst_combo, inst, face_combo, face in (
                (self._first, inst_a, self._first_face, face_a),
                (self._second, inst_b, self._second_face, face_b),
                (self._plane, inst_p, self._plane_face, face_p)):
            if _apply(inst_combo, inst):
                _apply_face(face_combo, face)
        taken = {self._first.currentData()}
        for combo, seeded in ((self._second, inst_b), (self._plane, inst_p)):
            if not seeded and combo.currentData() in taken:
                for index in range(combo.count()):
                    if combo.itemData(index) not in taken:
                        combo.setCurrentIndex(index)
                        break
            taken.add(combo.currentData())

    def changeEvent(self, event):  # noqa: N802
        super().changeEvent(event)
        if event is not None and event.type() == QEvent.Type.FontChange:
            QTimer.singleShot(0, self._fit_to_font)

    def showEvent(self, event) -> None:  # noqa: N802
        super().showEvent(event)
        self._fit_to_font()

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        if self.isVisible():
            self._ensure_note_height()

    def _keep_frame_on_screen(self) -> None:
        """Park OK / Cancel inside availableGeometry after a live grow.

        A six-row Symmetric Mate form plus a wrapped refusal can be taller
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
        self._keeping_frame = True
        try:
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
            # as on Path Mate and the 12 Clear dialogs (#4424 UXC MED).
            # The layout minimum still floors it and the screen cap
            # still caps it.
            user = int(getattr(self, '_user_width', 0) or 0)
            if user > 0:
                self.resize(min(user, int(self._max_available_width())),
                            int(self.height()))
            self._ensure_note_height()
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
            needed = note.heightForWidth(width)
            if needed > 0:
                note.setMinimumHeight(needed)
                note.setMaximumHeight(16777215)
                if scroll is not None:
                    scroll.setMinimumHeight(needed)
                    scroll.setMaximumHeight(16777215)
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

    def _drop_unknown_face(self, combo, *, refresh: bool = False) -> None:
        unknown = getattr(self, '_unknown_faces', None)
        if unknown and unknown.pop(combo, None) is not None and refresh:
            self._refresh_validity()

    def _unknown_face_note(self) -> str:
        for combo in self._combos:
            ident = (getattr(self, '_unknown_faces', None) or {}).get(combo)
            if ident:
                return _UNKNOWN_FACE.format(
                    ident=ident, row=combo.accessibleName())
        return ''

    def _refresh_validity(self) -> None:
        inst_a, face_a, inst_b, face_b, inst_p, face_p = self._selection()
        note = self._unknown_face_note() or validate_symmetric_mate(
            inst_a=inst_a, inst_b=inst_b, inst_p=inst_p,
            face_a=face_a, face_b=face_b, face_p=face_p,
            assembly=current_assembly(self._window))
        self.set_status(note)
        ready = (
            all(combo.count() > 0 for combo in self._combos)
            and bool(inst_a) and bool(inst_b) and bool(inst_p)
            and not note
        )
        if getattr(self, '_ok', None) is not None:
            self._ok.setEnabled(ready)

    def _selection(self):
        return tuple(combo.currentData() for combo in self._combos)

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
        return apply_symmetric_mate_to_window(self._window, selection)
