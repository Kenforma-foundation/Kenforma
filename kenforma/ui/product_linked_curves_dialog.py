"""
kenforma.ui.product_linked_curves_dialog
=======================================
Ctrl+K Intersection Curve… / Silhouette Entities… / Face Curves… form:
one ElidedComboBox on :class:`ClearDialogBase`; Face Curves adds two
count spin boxes ("Curves along U / V") whose changes coalesce into one
0 ms resolve, and a per-direction ghost emphasis (UXC D3). Official typography:
FontChange then ``QTimer.singleShot(0, _fit_to_font)``. No 420 px
minimum width: a live 13→26→13 re-zoom must match a fresh 13 px open.
"""

from __future__ import annotations

from PyQt6.QtCore import QEvent, Qt, QTimer
from PyQt6.QtWidgets import QFormLayout, QLabel, QSizePolicy, QSpinBox

from kenforma.ui.product_clear_dialog_base import (
    ClearDialogBase, ElidedComboBox, dialog_parent, open_clear_dialog,
)
from kenforma.ui.product_extrude_conditions import current_source
from kenforma.ui.product_linked_curves import (
    COUNT_DEFAULT,
    COUNT_MAX,
    COUNT_MIN,
    FACE_CURVES,
    NEED_COUNT,
    NO_CURVES,
    OBJECT_NAMES,
    OK_TOOLTIPS,
    SOURCE_LABELS,
    TITLES,
    U_LABEL,
    U_TOOLTIP,
    V_LABEL,
    V_TOOLTIP,
    apply_linked_to_window,
    empty_source_note,
    face_note,
    linked_preview_chains,
    preview_curves,
    preview_face_curves,
    rows_for,
    seed_for,
    sitting_live_sketch,
    sketch_disabled_reason,
    strip_zwsp,
    unknown_face_note,
    unknown_pick_note,
    will_add,
    wrap_note_breaks,
    current_part,
)


_NOTE_EMPTY_HEIGHT = 36
_NOTE_BUTTON_GAP = 10


class LinkedCurvesDialog(ClearDialogBase):
    """One source-body combo. Kind is the command, not a mode toggle."""

    def __init__(self, parent=None, *, window, kind: str):
        super().__init__(parent)
        self._window = window
        self._kind = kind
        self._fitting = False
        self._fitting_note = False
        self._keeping_frame = False
        self._error = ''
        self._unknown = ''
        self._face = kind == FACE_CURVES
        self._u = self._v = None
        self._hover_dir = self._focus_dir = self._changed_dir = ''
        self._face_chains = ((), ())
        self._resolve_timer = None
        self.setObjectName(OBJECT_NAMES[kind])
        self.setWindowTitle(TITLES[kind].rstrip('…'))
        root, form = self._root_layout(), QFormLayout()
        form.setFieldGrowthPolicy(
            QFormLayout.FieldGrowthPolicy.ExpandingFieldsGrow)
        label = SOURCE_LABELS[kind]
        self._source = self._combo(label)
        form.addRow(self._buddy(label, self._source), self._source)
        if self._face:
            self._u = self._count_spin('u', U_LABEL, U_TOOLTIP)
            self._v = self._count_spin('v', V_LABEL, V_TOOLTIP)
            for text, spin in ((U_LABEL, self._u), (V_LABEL, self._v)):
                named = QLabel(text)
                named.setBuddy(spin)
                form.addRow(named, spin)
            # One coalescing 0 ms resolve: a held spin arrow must not
            # queue one OCC resolve per step (design D4).
            self._resolve_timer = QTimer(self)
            self._resolve_timer.setSingleShot(True)
            self._resolve_timer.setInterval(0)
            self._resolve_timer.timeout.connect(self._refresh_validity)
        root.addLayout(form)
        self._install_note(
            root, name=OBJECT_NAMES[kind] + 'Note',
            accessible=TITLES[kind].rstrip('…') + ' status',
            scroll=True, selectable=True)
        self._note.setTextFormat(Qt.TextFormat.PlainText)
        root.addSpacing(_NOTE_BUTTON_GAP)
        self._install_buttons(root, ok_tooltip=OK_TOOLTIPS[kind])
        self._fill_rows()
        self._source.currentIndexChanged.connect(
            lambda _i: self._drop_unknown())
        self._source.activated.connect(
            lambda _i: self._drop_unknown(refresh=True))
        self._source.currentIndexChanged.connect(self._refresh_validity)
        self._remember_empty_min_height()
        self._apply_chrome()
        self._refresh_validity()

    def _combo(self, accessible: str) -> ElidedComboBox:
        combo = ElidedComboBox()
        combo.setAccessibleName(accessible)
        combo.setSizePolicy(
            QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        return combo

    def _count_spin(self, direction: str, label: str, tip: str) -> QSpinBox:
        spin = QSpinBox()
        spin.setObjectName(OBJECT_NAMES[self._kind] + direction.upper())
        spin.setRange(COUNT_MIN, COUNT_MAX)
        spin.setValue(COUNT_DEFAULT)
        spin.setAccessibleName(label.replace('&', ''))
        spin.setToolTip(tip)
        spin.setSizePolicy(
            QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        spin.setProperty('faceCurvesDirection', direction)
        spin.installEventFilter(self)
        spin.valueChanged.connect(
            lambda _value, d=direction: self._count_changed(d))
        return spin

    def counts(self) -> tuple:
        if not self._face:
            return (0, 0)
        return int(self._u.value()), int(self._v.value())

    def _count_changed(self, direction: str) -> None:
        self._changed_dir = direction
        u, v = self.counts()
        if u <= 0 and v <= 0:
            if self._resolve_timer is not None:
                self._resolve_timer.stop()
            self._refresh_validity()
            return
        if getattr(self, '_ok', None) is not None:
            self._ok.setEnabled(False)
        self._resolve_timer.start()

    def eventFilter(self, watched, event):  # noqa: N802
        direction = ''
        if watched is not None and self._face:
            try:
                direction = str(watched.property('faceCurvesDirection') or '')
            except RuntimeError:
                direction = ''
        if direction and event is not None:
            kind = event.type()
            if kind == QEvent.Type.Enter:
                self._hover_dir = direction
                self._paint_face_ghost()
            elif kind == QEvent.Type.Leave:
                if self._hover_dir == direction:
                    self._hover_dir = ''
                self._paint_face_ghost()
            elif kind == QEvent.Type.FocusIn:
                self._focus_dir = direction
                self._paint_face_ghost()
            elif kind == QEvent.Type.FocusOut:
                if self._focus_dir == direction:
                    self._focus_dir = ''
                self._paint_face_ghost()
        return super().eventFilter(watched, event)

    def emphasis(self) -> str:
        """Direction drawn heavier: hover, else focus, else last change."""
        if not self._face:
            return ''
        return self._hover_dir or self._focus_dir or self._changed_dir

    def _buddy(self, label: str, widget) -> QLabel:
        named = QLabel('&' + label)
        named.setBuddy(widget)
        return named

    def _fill_rows(self) -> None:
        self._unknown = ''
        rows = rows_for(self._window, self._kind)
        self._source.blockSignals(True)
        self._source.clear()
        for label, value in rows:
            self._source.addItem(label, value)
        self._source.blockSignals(False)
        if self._source.count() > 0:
            self._source.setCurrentIndex(0)
        chosen, unknown = seed_for(self._window, self._kind, rows)
        if chosen:
            index = self._source.findData(chosen)
            if index >= 0:
                self._source.setCurrentIndex(index)
        elif unknown:
            self._unknown = unknown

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
        """Park OK / Cancel inside availableGeometry after a live grow."""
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
            self._shrink_to_layout_height()
            self._keep_frame_on_screen()
        finally:
            self._fitting = False

    def _shrink_to_layout_height(self) -> None:
        # A live font change leaves the note and its scroll at the old
        # font's height (QScrollArea's hint is the label's current size),
        # so a 26 -> 13 refit kept the taller frame (#4428 QA2 FU-1).
        # A fresh open sits at the layout minimum; the live refit drops
        # to it too. Only a too-tall frame shrinks; the note keeps >= hfw
        # because its minimum height is already the hfw need.
        layout = self.layout()
        if layout is not None:
            layout.activate()
        target = max(int(self.minimumSizeHint().height()), 1)
        if int(self.height()) > target:
            self.resize(int(self.width()), target)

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

    def _drop_unknown(self, *, refresh: bool = False) -> None:
        if self._unknown and refresh:
            self._unknown = ''
            self._refresh_validity()
        elif self._unknown:
            self._unknown = ''

    def _refresh_validity(self) -> None:
        ident = self._source.currentData()
        informational = False
        curves = ()
        self._preview = None
        self._face_chains = ((), ())
        if self._resolve_timer is not None:
            self._resolve_timer.stop()
        if self._unknown:
            if self._face:
                note = unknown_face_note(self._window, self._unknown)
            else:
                note = unknown_pick_note(self._window, self._unknown)
        elif self._source.count() == 0 or not ident:
            note = empty_source_note(self._window)
        elif self._face and sum(self.counts()) <= 0:
            note = NEED_COUNT
        elif self._face:
            key = self._preview_key(ident)
            u, v = self.counts()
            found, err = preview_face_curves(key[1], ident, key[2], u, v)
            self._preview = (key, found, err)
            note, informational = face_note(found, err, ident, u, v)
            if informational:
                curves = found[2]
                self._face_chains = (
                    linked_preview_chains(found[0]),
                    linked_preview_chains(found[1]))
        else:
            key = self._preview_key(ident)
            found, err = preview_curves(key[1], self._kind, ident, key[2])
            self._preview = (key, found, err)
            if err:
                note = err
            elif not found:
                note = NO_CURVES.format(ident=ident)
            else:
                note = will_add(len(found), ident)
                informational = True
                curves = found
        self._show_preview(curves)
        self.set_status(note, informational=informational)
        ready = (
            self._source.count() > 0
            and bool(ident)
            and not self._unknown
            and (not note or informational)
        )
        if getattr(self, '_ok', None) is not None:
            self._ok.setEnabled(ready)

    def _selection(self):
        return self._source.currentData()

    def _overlay(self):
        viewport = getattr(self._window, '_viewport', None)
        getter = getattr(viewport, '_sketch_overlay', None)
        return getter() if callable(getter) else None

    def _preview_key(self, ident):
        """What a resolve depends on: the pick, the built part, the sitting
        sketch and the source text. OK reuses the cached resolve only when
        all four still match (#4308 LOW FU)."""
        key = (ident, current_part(self._window),
               sitting_live_sketch(self._window),
               current_source(self._window))
        if self._face:
            key = key + (self.counts(),)
        return key

    def _show_preview(self, curves) -> None:
        """Dashed sage viewport ghost of what OK adds. Empty clears."""
        if self._face and curves:
            self._paint_face_ghost()
            return
        setter = getattr(self._overlay(), 'set_linked_preview', None)
        if callable(setter):
            setter(linked_preview_chains(curves) if curves else ())

    def _paint_face_ghost(self) -> None:
        """Emphasise the direction in play; dim the other (UXC D3)."""
        setter = getattr(self._overlay(), 'set_linked_preview', None)
        if not callable(setter):
            return
        along_u, along_v = self._face_chains
        if not along_u and not along_v:
            setter(())
            return
        direction = self.emphasis()
        if direction == 'u':
            setter(along_u, along_v, emphasized=True)
        elif direction == 'v':
            setter(along_v, along_u, emphasized=True)
        else:
            setter(tuple(along_u) + tuple(along_v))

    def done(self, result: int) -> None:
        if self._resolve_timer is not None:
            self._resolve_timer.stop()
        self._face_chains = ((), ())
        self._show_preview(())
        super().done(result)

    def set_status(self, text: str, *, informational: bool = False) -> None:
        """Wrap the note for layout; tooltip / ``_error`` stay copyable."""
        clean = strip_zwsp(text or '')
        note = getattr(self, '_note', None)
        if note is not None:
            note.setTextFormat(Qt.TextFormat.PlainText)
        super().set_status(
            wrap_note_breaks(clean), informational=informational)
        self._error = '' if informational else clean
        if note is not None:
            note.setToolTip(clean)
        if self.isVisible():
            self._keep_frame_on_screen()

    def _apply(self, selection):
        cached = getattr(self, '_preview', None)
        preview = None
        if cached is not None and _same_key(
                cached[0], self._preview_key(selection)):
            _, found, err = cached
            if self._face:
                preview = ((None, err) if found is None
                           else (len(found[2]), err))
            elif found is None:
                preview = (None, err)
            elif not found:
                preview = (0, err)
            else:
                preview = (len(found), '')
        params = None
        if self._face:
            u, v = self.counts()
            params = {'u': u, 'v': v}
        return apply_linked_to_window(
            self._window, self._kind, selection, preview=preview,
            params=params)


def _same_key(cached, now) -> bool:
    """Equal pick and source text; the very same part and sketch objects."""
    return (cached[0] == now[0] and cached[1] is now[1]
            and cached[2] is now[2] and cached[3] == now[3]
            and tuple(cached[4:]) == tuple(now[4:]))


def open_linked(window, kind: str):
    """Disabled reason on the status bar, else the modal form."""
    reason = sketch_disabled_reason(window, kind)
    dialog = LinkedCurvesDialog(
        dialog_parent(window), window=window, kind=kind)
    if window is not None:
        window._linked_curves_dialog = dialog
    return open_clear_dialog(window, dialog, disabled_reason=reason)
