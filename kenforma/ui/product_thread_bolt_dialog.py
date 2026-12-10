"""
kenforma.ui.product_thread_bolt_dialog
======================================
Ctrl+K Bolt… property form.

Qt. Apply is one existing source-undo write plus one rebuild.
Subclass of :class:`ClearDialogBase`. Official typography is the
base FontChange / ``_relayout_for_font`` path. The note is installed
with ``scroll=True, selectable=True``: it must reach its
heightForWidth (the label is never clamped). OK and Cancel stay on
screen by shrinking the note scroll area. The frame is re-clamped
on screen after a note grows. The Match-hole combo seeds from a
live tapped-hole selection, including a non-first listed hole, and
stays on ``None (type a spec)`` for any other selection. OK stays
disabled while the input is invalid, with plain user copy and no
kernel prefix. Cancel and Esc write nothing to the model.
"""

from __future__ import annotations

from typing import Callable, Optional

from kenforma.ui.picking import Refusal
from kenforma.ui.product_clear_dialog_base import ClearDialogBase
from kenforma.ui.product_extrude_conditions import (
    current_source,
    document_length_unit,
)
from kenforma.ui.product_thread_bolt import (
    BOLT_AXIS_NOTE,
    DEFAULT_HAND,
    DEFAULT_HEAD,
    HEADS,
    MATCH_HOLE_BUDDY,
    MATCH_HOLE_LABEL,
    NEED_LENGTH,
    NEED_SPEC,
    NONE_HOLE_ITEM,
    SEED_SPECS,
    TITLE_THREAD_BOLT,
    UNCHANGED,
    BoltSpec,
    apply_thread_bolt,
    apply_thread_bolt_to_window,
    bad_length_message,
    bad_thread_length_message,
    default_length,
    default_spec,
    default_thread_length_note,
    echo_number_text,
    hole_thread_depth,
    hole_thread_hand,
    hole_thread_spec,
    list_tapped_holes,
    match_hole_driven_tip,
    parse_length_text,
    plain_bolt_message,
    preflight_thread_bolt,
    seed_hole_identifier,
    thread_bolt_disabled_reason,
    validate_bolt_input,
)

try:
    from PyQt6.QtCore import Qt, QTimer, QEvent
    from PyQt6.QtGui import QFontInfo, QFontMetrics, QKeyEvent
    from PyQt6.QtWidgets import (
        QApplication, QCheckBox, QComboBox, QFormLayout, QLabel, QLineEdit,
        QStyle,
    )
    _QT = True
except ImportError:                                # pragma: no cover
    Qt = QKeyEvent = QFontMetrics = QStyle = None  # type: ignore
    QApplication = QComboBox = QFormLayout = QLabel = QLineEdit = None  # type: ignore
    QCheckBox = QFontInfo = None  # type: ignore
    _QT = False


_DIALOG_MIN_WIDTH = 420


SPEC_BUDDY = '&Spec'
HAND_BUDDY = 'Han&d'
SPEC_DRIVEN = 'Spec (Match hole)'
HAND_DRIVEN = 'Hand (Match hole)'


def _driven_sheet() -> str:
    """Disabled Spec / Hand in the driven-dimension ink (clears 4.5:1)."""
    from kenforma.ui.theme import current_theme
    ink = current_theme().dimension_driven
    return (f'QComboBox:disabled, QComboBox QLineEdit:disabled '
            f'{{ color: {ink}; }}')


def carried_length_text(depth: float) -> str:
    """A carried length to at most 4 decimals, no trailing zeros."""
    text = f'{depth:.4f}'.rstrip('0').rstrip('.')
    return text or '0'


def _same_length(text: str, auto: str) -> bool:
    """``text`` is the carried value, allowing a cosmetic retype ('20.0')."""
    if text == auto:
        return True
    a, _ = parse_length_text(text, bad_message='')
    b, _ = parse_length_text(auto, bad_message='')
    return a is not None and b is not None and a == b


class ThreadBoltDialog(ClearDialogBase):
    """Hole seed, spec, length, thread length, head, hand, options, name."""

    def __init__(
        self,
        parent=None,
        *,
        source: str = '',
        part=None,
        window=None,
        apply_edit: Optional[Callable] = None,
        source_get: Optional[Callable[[], str]] = None,
        unit: str = '',
    ):
        if not _QT:                                # pragma: no cover
            raise ImportError('PyQt6 required')
        super().__init__(parent)
        self._window = window
        self._part = part if part is not None else getattr(
            window, '_last_part', None)
        self._base = source if source else (
            current_source(window) if window is not None else '')
        self._apply_edit = apply_edit
        self._source_get = source_get
        self._unit = unit or document_length_unit(self._base, self._part)
        self._echoing = False
        # Length text the dialog itself last wrote (default or a matched
        # hole's thread depth); a different text means the user typed it.
        self._auto_length = ''
        self.setObjectName('threadBoltDialog')
        self.setWindowTitle(TITLE_THREAD_BOLT)
        self._build()
        self._seed()
        self._remember_empty_min_height()
        self._apply_chrome()
        self._refresh_validity()
        # Creation font, not the first FontChange timer (see Helix).
        self._created_at_font = self._chrome_font_key()

    def spec_text(self) -> str:
        return self._spec.currentText()

    def length_text(self) -> str:
        return self._length.text()

    def thread_length_text(self) -> str:
        return self._thread_length.text()

    def selected_hole(self) -> str:
        data = self._hole.currentData()
        return '' if data is None else str(data)

    def head(self) -> str:
        return str(self._head.currentData() or DEFAULT_HEAD)

    def hand(self) -> str:
        return str(self._hand.currentData() or DEFAULT_HAND)

    def name_text(self) -> str:
        return self._name.text()

    def set_spec(self, text: str) -> None:
        self._spec.setEditText('' if text is None else str(text))

    def set_length(self, text: str) -> None:
        self._length.setText('' if text is None else str(text))

    def set_thread_length(self, text: str) -> None:
        self._thread_length.setText('' if text is None else str(text))

    def set_head(self, head: str) -> None:
        idx = self._head.findData(head)
        if idx >= 0:
            self._head.setCurrentIndex(idx)

    def set_hand(self, hand: str) -> None:
        idx = self._hand.findData(hand)
        if idx >= 0:
            self._hand.setCurrentIndex(idx)

    def set_runout(self, on: bool) -> None:
        self._runout.setChecked(bool(on))

    def set_tip_chamfer(self, on: bool) -> None:
        self._tip_chamfer.setChecked(bool(on))

    def set_hole(self, name: str) -> None:
        ident = '' if name is None else str(name)
        idx = self._hole.findData(ident)
        if idx >= 0:
            self._hole.setCurrentIndex(idx)

    def set_name(self, text: str) -> None:
        self._name.setText('' if text is None else str(text))

    def showEvent(self, event) -> None:  # noqa: N802
        super().showEvent(event)
        # Snapshot the fitted 13 px size after the first show so a
        # live 13 → 26 → 13 px return matches a fresh 13 px open.
        if (self.isVisible()
                and not self._font_is_above_13px()
                and not getattr(self, '_grew_for_font', False)):
            if int(self.width()) > 1 and int(self.height()) > 1:
                self._home_geom = (int(self.width()), int(self.height()))
        # Record the open font before the deferred FontChange timer.
        # A DejaVu StyleChange 13→26 often never fires a 13 px
        # FontChange; the first timer is already 26 px. Without this
        # snapshot that timer would store 26 px and skip the grow.
        if getattr(self, '_opened_at_font', None) is None:
            self._opened_at_font = self._chrome_font_key()

    def _chrome_font_key(self):
        if not _QT:
            return (0, 0, '')
        app = QApplication.instance()
        if app is None:
            px = int(self.font().pixelSize() or 0)
            pt = int(self.font().pointSize() or 0)
            return (px, pt, '')
        font = app.font()
        return (
            int(font.pixelSize() or 0),
            int(font.pointSize() or 0),
            app.styleSheet(),
        )

    def _app_font_is_above_13px(self) -> bool:
        """App chrome, not the dialog's possibly-stale ``font()``.

        A DejaVu StyleChange often leaves ``self.font()`` at 13 px
        while ``QApplication.font()`` is already 26 px.
        """
        if not _QT:
            return False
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

    def _combo_font_px(self) -> int:
        combo = getattr(self, '_hole', None)
        if combo is None or not _QT:
            return 0
        font = combo.font()
        px = int(font.pixelSize() or 0)
        if px > 0:
            return px
        if int(font.pointSize() or 0) > 0:
            return int(QFontInfo(font).pixelSize())
        return int(combo.fontInfo().pixelSize())

    def _fresh_available_client_size(self) -> tuple[int, int]:
        """Available size as a first show sees it: no live frame chrome.

        A mapped 13 px dialog has window-frame chrome, so
        ``_max_available_width`` under-caps a live 13→26 px grow
        (hardware: 507 vs a fresh 26 px open at 531).
        """
        screen = self.screen()
        if screen is None:
            return 16777215, 16777215
        available = screen.availableGeometry()
        return (max(1, int(available.width())),
                max(1, int(available.height())))

    def _ignore_live_frame_chrome_width(self) -> bool:
        """Match a fresh open's width cap (chrome = 0).

        Only the live 13→26 path uses this: a first show already
        measures with chrome ≈ 0, and applying it to every grown
        dialog changed a fresh 26 px open from 531 to 533. Height
        still subtracts frame chrome so a grown note cannot push
        the frame past ``availableGeometry``.
        """
        return bool(
            getattr(self, '_grow_like_fresh', False)
            or getattr(self, '_live_grown_width', False))

    def _max_available_width(self) -> int:
        if not self._ignore_live_frame_chrome_width():
            return super()._max_available_width()
        # Offscreen chrome is 0–2 px: a fresh 26 px open already
        # subtracted it (531 on a 533 screen). Mapped xcb chrome is
        # ~24 px and a first show did not, so ignore it (507 vs 531).
        super_max = super()._max_available_width()
        fresh_max = self._fresh_available_client_size()[0]
        if super_max >= fresh_max - 8:
            return super_max
        return fresh_max

    def _available_client_size(self) -> tuple[int, int]:
        max_w, max_h = super()._available_client_size()
        if self._ignore_live_frame_chrome_width():
            return self._max_available_width(), max_h
        return max_w, max_h

    def changeEvent(self, event):  # noqa: N802
        growing = False
        saved_home = None
        if _QT and event is not None:
            if event.type() in (QEvent.Type.FontChange, QEvent.Type.StyleChange):
                if (self.isVisible()
                        and not getattr(self, '_setting_font', False)
                        and self._app_font_is_above_13px()):
                    # Drop the stale 13 px home / user-width floor so
                    # the base grow path can match a fresh 26 px open.
                    # Do not request available width: wrap honors that
                    # as a floor and box 96/120 over-grows (606 vs 540).
                    growing = True
                    saved_home = getattr(self, '_home_geom', None)
                    self._home_geom = None
                    self._user_width = None
                    self._grow_like_fresh = True
        super().changeEvent(event)
        if growing:
            self._grow_like_fresh = False
            if saved_home is not None:
                self._home_geom = saved_home
        if not _QT or event is None:
            return
        if event.type() == QEvent.Type.StyleChange:
            # A live theme switch restyles the app: re-ink the locked
            # fields so they do not keep the old palette's driven hex
            # until the next hole change (#4248 UI FU-3).
            self._reink_driven_fields()
        if event.type() in (QEvent.Type.FontChange, QEvent.Type.StyleChange):
            if self.isVisible() and not getattr(self, '_setting_font', False):
                QTimer.singleShot(0, self._fit_after_font)

    def _fit_after_font(self) -> None:
        """After FontChange, match a fresh open at this size.

        Grow: drop the stale 13 px ``_user_width`` / ``_home_geom``
        floor and re-run the unwrapped-hint path once the font has
        reached children, capped by the screen. Shrink: restore the
        snapshot 13 px size.
        """
        if not self.isVisible():
            return
        if getattr(self, '_fitting_after_font', False):
            return
        key = self._chrome_font_key()
        created = getattr(self, '_created_at_font', None)
        last = getattr(self, '_opened_at_font', None)
        if last is None:
            last = created
            self._opened_at_font = last
        if key == last:
            return
        # Font differs from creation or from the last fitted size.
        # Do not skip: a DejaVu 13→26 first timer is already 26 px.
        if self._app_font_is_above_13px():
            app = QApplication.instance()
            app_px = 0
            if app is not None:
                font = app.font()
                app_px = int(font.pixelSize() or 0)
                if app_px <= 0 and int(font.pointSize() or 0) > 0:
                    app_px = int(QFontInfo(font).pixelSize())
            combo_px = self._combo_font_px()
            retries = int(getattr(self, '_fit_font_retries', 0) or 0)
            if app_px > 13 and combo_px and combo_px < app_px and retries < 8:
                self._fit_font_retries = retries + 1
                QTimer.singleShot(0, self._fit_after_font)
                return
        self._fit_font_retries = 0
        self._fitting_after_font = True
        try:
            if self._app_font_is_above_13px():
                self._fit_grown_font()
            else:
                self._fit_home_font()
            self._opened_at_font = key
        finally:
            self._fitting_after_font = False

    def _fit_grown_font(self) -> None:
        saved_home = getattr(self, '_home_geom', None)
        self._home_geom = None
        self._grow_like_fresh = True
        self._live_grown_width = True
        try:
            # Match a fresh 26 px open: drop 13 px wrap floors, apply
            # the 26 px combo floor the fresh _build uses, then take
            # min(unwrapped hint, sizeHint, screen). Do not request
            # available width as a _user_width floor (box 96/120
            # over-grew 606 vs 540).
            self._user_width = None
            self._clear_wrapped_row_floors()
            self._restore_form_wrap()
            for widget in self.findChildren((QComboBox, QLineEdit, QLabel)):
                widget.setMinimumWidth(0)
                widget.setMinimumHeight(0)
                widget.setMaximumHeight(16777215)
                if isinstance(widget, QLabel) and widget.wordWrap():
                    self._invalidate_wrapped_label_metrics(widget)
                widget.updateGeometry()
            keep = QFormLayout.RowWrapPolicy.DontWrapRows
            for form in self.findChildren(QFormLayout):
                form.setRowWrapPolicy(keep)
                for row in range(form.rowCount()):
                    item = form.itemAt(row, QFormLayout.ItemRole.LabelRole)
                    label = item.widget() if item is not None else None
                    if isinstance(label, QLabel):
                        label.setWordWrap(False)
                        label.updateGeometry()
            self._floor_match_hole_combo()
            # Fresh opens floor every field at its sizeHint height in
            # _fit_wrapped_rows; re-apply it so live 26 px rows match.
            self._fit_wrapped_rows()
            root = self.layout()
            if root is not None:
                from PyQt6.QtWidgets import QLayout
                root.setSizeConstraint(QLayout.SizeConstraint.SetNoConstraint)
                root.invalidate()
                root.activate()
            needed = 0
            for form in self.findChildren(QFormLayout):
                needed = max(needed, int(self._needed_unwrapped_width(form)))
            needed += int(self._dialog_pad())
            max_w = int(self._max_available_width())
            hint_w = int(self.sizeHint().width())
            # Fresh 26 px at DPI 144 is min(sizeHint, screen). Fresh
            # 26 px at DPI 96 on the box font is the unwrapped hint
            # (540); live sizeHint is leftover-inflated (606). DejaVu
            # at 96/120: sizeHint is the fresh width (542) and only
            # a few px above the unwrapped hint.
            if hint_w >= max_w:
                target = max_w
            elif needed < hint_w <= needed + 56:
                target = min(hint_w, max_w)
            else:
                target = min(max(needed, 1), max_w)
            self._user_width = target
            if int(self.width()) != target:
                self.resize(target, max(int(self.height()), 1))
            self._prefer_unwrapped_width()
        finally:
            self._grow_like_fresh = False
            if saved_home is not None:
                self._home_geom = saved_home

    def _fit_home_font(self) -> None:
        self._live_grown_width = False
        self._clear_wrapped_row_floors()
        self._unscroll_body()
        self._restore_form_wrap()
        for widget in self.findChildren(
                (QComboBox, QLineEdit, QLabel)):
            widget.setMinimumWidth(0)
            widget.setMinimumHeight(0)
            widget.setMaximumHeight(16777215)
            if isinstance(widget, QLabel) and widget.wordWrap():
                self._invalidate_wrapped_label_metrics(widget)
            widget.updateGeometry()
        root = self.layout()
        if root is not None:
            from PyQt6.QtWidgets import QLayout
            root.setSizeConstraint(QLayout.SizeConstraint.SetMinimumSize)
            root.invalidate()
            root.activate()
        self.setMinimumWidth(0)
        self.setMinimumHeight(0)
        self.setMaximumWidth(16777215)
        self.setMaximumHeight(16777215)
        home = getattr(self, '_home_geom', None)
        if home is not None and home[0] > 1 and home[1] > 1:
            self.resize(int(home[0]), int(home[1]))
        else:
            self.adjustSize()
        self._floor_match_hole_combo()
        self._grew_for_font = False
        self._clearing_large_font = True
        self._fit_note()
        self._clearing_large_font = False

    def _floor_match_hole_combo(self) -> None:
        """Keep ``None (type a spec)`` (and every hole name) un-elided."""
        combo = getattr(self, '_hole', None)
        if combo is None or not _QT:
            return
        fm = QFontMetrics(combo.font())
        widest = 0
        for i in range(combo.count()):
            widest = max(widest, int(fm.horizontalAdvance(combo.itemText(i))))
        arrow = int(combo.style().pixelMetric(
            QStyle.PixelMetric.PM_MenuButtonIndicator, None, combo) or 0)
        margin = int(combo.style().pixelMetric(
            QStyle.PixelMetric.PM_FocusFrameHMargin, None, combo) or 0)
        combo.setMinimumWidth(widest + arrow + margin * 2 + 16)

    def set_status(self, text: str, *, informational: bool = False) -> None:
        if not text:
            super().set_status('', informational=informational)
            return
        super().set_status(
            plain_bolt_message(text), informational=informational)

    def _fit_note(self) -> None:
        super()._fit_note()
        self._cap_note_scroll_to_screen()
        # After a note grows, move/clamp the frame. A shorter DejaVu
        # 26 px dialog parked at the bottom of a 533 screen otherwise
        # overflows when the note gets taller than the leftover slack.
        # Official typography at DPI 144 / DejaVu-only fails (b) and (e)
        # without this (frame y=175, height=422, bottom=597 > 533).
        if getattr(self, '_keeping_bolt_frame', False):
            return
        self._keeping_bolt_frame = True
        try:
            self._keep_frame_on_screen()
        finally:
            self._keeping_bolt_frame = False

    def _status_note_host(self):
        """The widget that carries the live refusal (note scroller or label)."""
        return getattr(self, '_note_scroll', None) or getattr(self, '_note', None)

    def _scroll_body(self) -> None:
        # Moving the rows into the scroller and re-parenting the note and
        # buttons drops focus and QDialog's default button; keep both so
        # Enter still means OK after a live font grow (#4233 r1).
        focus = QApplication.focusWidget() if _QT else None
        buttons = self._button_box()
        defaults = ([b for b in buttons.buttons() if b.isDefault()]
                    if buttons is not None else [])
        super()._scroll_body()
        self._pin_status_note_above_buttons()
        if (focus is not None and self.isAncestorOf(focus)
                and focus is not QApplication.focusWidget()):
            focus.setFocus()
        for b in defaults:
            b.setDefault(True)

    def _unscroll_body(self) -> None:
        pinned = self._status_note_host()
        body = getattr(self, '_body', None)
        if body is not None and pinned is not None:
            layout = body.layout()
            if layout is not None and not body.isAncestorOf(pinned):
                layout.addWidget(pinned)
        super()._unscroll_body()

    def _pin_status_note_above_buttons(self) -> None:
        """Keep the live refusal above OK/Cancel, outside the body scroller.

        At 26 px / DPI 144 / 533 the form scrolls; the remedy for a
        disabled OK must stay on the first screen.
        """
        if not _QT:
            return
        scroll = getattr(self, '_body_scroll', None)
        body = getattr(self, '_body', None)
        buttons = self._button_box()
        root = self.layout()
        pinned = self._status_note_host()
        if scroll is None or buttons is None or root is None or pinned is None:
            return
        if body is not None and (
                body is pinned.parent() or body.isAncestorOf(pinned)):
            pinned.setParent(self)
            pinned.show()
        while root.count():
            root.takeAt(0)
        root.addWidget(scroll, 1)
        pinned.setParent(self)
        pinned.show()
        root.addWidget(pinned, 0)
        if buttons.parent() is not self:
            buttons.setParent(self)
        buttons.show()
        root.addWidget(buttons, 0)

    def _scrolled_frame_min_height(self) -> int:
        floor = super()._scrolled_frame_min_height()
        pinned = self._status_note_host()
        if pinned is None or getattr(self, '_body_scroll', None) is None:
            return floor
        extra = max(int(pinned.minimumHeight()), int(pinned.sizeHint().height()))
        root = self.layout()
        extra += int(root.spacing()) if root is not None else 8
        return floor + extra

    def _fill_scrolled_frame_body(self, max_w: int, max_h: int) -> None:
        super()._fill_scrolled_frame_body(max_w, max_h)
        self._shrink_body_scroll_for_pinned_note()

    def _shrink_body_scroll_for_pinned_note(self) -> None:
        scroll = getattr(self, '_body_scroll', None)
        pinned = self._status_note_host()
        buttons = self._button_box()
        root = self.layout()
        if scroll is None or pinned is None or buttons is None or root is None:
            return
        note = getattr(self, '_note', None)
        note_h = 0
        if note is not None and note.text():
            note_h = max(
                int(self.note_needed_height() or 0),
                int(pinned.minimumHeight()),
                int(pinned.sizeHint().height()),
            )
        else:
            note_h = int(pinned.minimumHeight() or 0)
        if note_h <= 0:
            return
        spacing = int(root.spacing())
        _max_w, max_client_h = self._available_client_size()
        margins = root.contentsMargins()
        pad_h = (int(margins.top()) + int(margins.bottom())
                 + int(root.spacing()) * 2)
        btn_h = int(buttons.sizeHint().height())
        leftover = max(40, int(max_client_h) - btn_h - pad_h - note_h - spacing)
        if int(scroll.minimumHeight()) > leftover:
            scroll.setMinimumHeight(leftover)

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
            body_scroll = getattr(self, '_body_scroll', None)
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
                    if (widget is scroll or widget is buttons
                            or widget is body_scroll):
                        continue
                    if widget is not None:
                        form_h += int(widget.sizeHint().height())
                    elif layout is not None:
                        form_h += int(layout.sizeHint().height())
            leftover = max(1, int(max_h) - form_h - btn_h - pad_h)
            if body_scroll is not None:
                # Pinned above the buttons: give the note its hfw and
                # leave the body scroller the rest. A fully hidden
                # remedy is worse than a shorter form viewport.
                min_body = 40
                room = max(1, int(max_h) - btn_h - pad_h)
                if needed and needed + min_body <= room:
                    leftover = needed
                elif needed:
                    leftover = max(1, room - min_body)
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

    def _build(self) -> None:
        root = self._root_layout()
        form = QFormLayout()
        form.setFieldGrowthPolicy(
            QFormLayout.FieldGrowthPolicy.ExpandingFieldsGrow)
        unit = self._unit

        self._hole = QComboBox()
        self._hole.setObjectName('threadBoltHole')
        self._hole.setAccessibleName(MATCH_HOLE_LABEL)
        self._hole.addItem(NONE_HOLE_ITEM, '')
        for name in list_tapped_holes(self._part):
            self._hole.addItem(name, name)
        self._hole.setToolTip(
            'Pick a tapped hole to set Spec and Hand from it and Length '
            'to its thread depth. The bolt is not placed in that hole.')
        self._hole_label = QLabel(MATCH_HOLE_BUDDY)
        self._hole_label.setBuddy(self._hole)
        form.addRow(self._hole_label, self._hole)

        self._spec = QComboBox()
        self._spec.setEditable(True)
        self._spec.setInsertPolicy(QComboBox.InsertPolicy.NoInsert)
        self._spec.setObjectName('threadBoltSpec')
        self._spec.setAccessibleName('Thread spec')
        for text in SEED_SPECS:
            self._spec.addItem(text)
        spec_label = QLabel(SPEC_BUDDY)
        spec_label.setBuddy(self._spec)
        self._spec_label = spec_label
        form.addRow(spec_label, self._spec)

        self._length = QLineEdit()
        self._length.setObjectName('threadBoltLength')
        self._length.setAccessibleName(f'Length under head ({unit})')
        length_label = QLabel(f'&Length ({unit})')
        length_label.setBuddy(self._length)
        form.addRow(length_label, self._length)

        self._thread_length = QLineEdit()
        self._thread_length.setObjectName('threadBoltThreadLength')
        self._thread_length.setAccessibleName(f'Thread length ({unit})')
        thread_label = QLabel(f'&Thread length ({unit})')
        thread_label.setBuddy(self._thread_length)
        form.addRow(thread_label, self._thread_length)

        self._head = QComboBox()
        self._head.setObjectName('threadBoltHead')
        self._head.setAccessibleName('Head')
        for key, label in HEADS:
            self._head.addItem(label, key)
        head_label = QLabel('&Head')
        head_label.setBuddy(self._head)
        form.addRow(head_label, self._head)

        self._hand = QComboBox()
        self._hand.setObjectName('threadBoltHand')
        self._hand.setAccessibleName('Hand')
        self._hand.addItem('Right', 'right')
        self._hand.addItem('Left', 'left')
        hand_label = QLabel(HAND_BUDDY)
        hand_label.setBuddy(self._hand)
        self._hand_label = hand_label
        form.addRow(hand_label, self._hand)

        self._runout = QCheckBox('&Runout taper at the thread end')
        self._runout.setObjectName('threadBoltRunout')
        self._runout.setChecked(True)
        form.addRow('', self._runout)

        self._tip_chamfer = QCheckBox('Tip cham&fer')
        self._tip_chamfer.setObjectName('threadBoltTipChamfer')
        self._tip_chamfer.setChecked(True)
        form.addRow('', self._tip_chamfer)

        self._name = QLineEdit()
        self._name.setObjectName('threadBoltName')
        self._name.setAccessibleName('Name')
        self._name.setPlaceholderText('Optional')
        name_label = QLabel('&Name')
        name_label.setBuddy(self._name)
        form.addRow(name_label, self._name)
        root.addLayout(form)

        self._axis_note = QLabel(BOLT_AXIS_NOTE)
        self._axis_note.setObjectName('threadBoltAxisNote')
        self._axis_note.setAccessibleName(BOLT_AXIS_NOTE)
        self._axis_note.setWordWrap(True)
        self._axis_note.setTextFormat(Qt.TextFormat.PlainText)
        root.addWidget(self._axis_note)
        self._floor_match_hole_combo()

        self._install_note(
            root, name='threadBoltNote', accessible='Bolt status',
            scroll=True, selectable=True)
        self._install_buttons(
            root,
            ok_name='threadBoltOk',
            cancel_name='threadBoltCancel',
            ok_tooltip='Write one part.thread_bolt call and rebuild.',
            cancel_tooltip='Close without writing source or rebuilding.',
        )

        self._hole.currentIndexChanged.connect(self._on_hole_changed)
        self._spec.editTextChanged.connect(self._on_number_changed)
        self._length.textChanged.connect(self._on_number_changed)
        self._thread_length.textChanged.connect(self._on_number_changed)
        self._head.currentIndexChanged.connect(self._on_changed)
        self._hand.currentIndexChanged.connect(self._on_changed)
        self._runout.toggled.connect(self._on_changed)
        self._tip_chamfer.toggled.connect(self._on_changed)
        self._name.textChanged.connect(self._on_changed)
        self.resize(_DIALOG_MIN_WIDTH, 360)
        # Constructor default size is not a user width request.
        self._requested_width = None

    def _seed(self) -> None:
        unit = self._unit
        self._echoing = True
        try:
            self._length.setText(f'{default_length(unit):g}')
            self.set_head(DEFAULT_HEAD)
            self.set_hand(DEFAULT_HAND)
            self._auto_length = self._length.text()
            chosen = seed_hole_identifier(self._part, self._window)
            if chosen:
                cidx = self._hole.findData(chosen)
                if cidx >= 0:
                    self._hole.setCurrentIndex(cidx)
                self._spec.setEditText(
                    hole_thread_spec(self._part, chosen) or default_spec(unit))
                self.set_hand(hole_thread_hand(self._part, chosen))
                self._carry_hole_length(chosen)
            else:
                self._hole.setCurrentIndex(0)
                self._spec.setEditText(default_spec(unit))
        finally:
            self._echoing = False
        self._sync_driven_fields()
        self._refresh_thread_placeholder()

    def _carry_hole_length(self, name: str) -> None:
        """Length follows the matched hole's thread depth until typed.

        Call with ``_echoing`` set. A blank ``name`` puts back the
        default length. A length the user typed is never overwritten.
        """
        if not _same_length(self._length.text(), self._auto_length):
            return
        depth = hole_thread_depth(self._part, name, self._unit) if name else None
        if depth is None:
            depth = default_length(self._unit)
        self._length.setText(carried_length_text(depth))
        self._auto_length = self._length.text()

    def _sync_driven_fields(self) -> None:
        """Match hole drives Spec and Hand: lock them while a hole is set."""
        name = self.selected_hole()
        tip = match_hole_driven_tip(name) if name else ''
        # Driven ink plus a visible label cue (#4242 UXC F1); the label
        # drops its mnemonic while the field cannot take focus (F2).
        sheet = _driven_sheet() if name else ''
        for field, label, buddy, driven in (
                (self._spec, self._spec_label, SPEC_BUDDY, SPEC_DRIVEN),
                (self._hand, self._hand_label, HAND_BUDDY, HAND_DRIVEN)):
            field.setEnabled(not name)
            field.setToolTip(tip)
            field.setStyleSheet(sheet)
            label.setText(driven if name else buddy)

    def _reink_driven_fields(self) -> None:
        """Re-apply the driven ink in the current theme while a hole is set."""
        spec = getattr(self, '_spec', None)
        hand = getattr(self, '_hand', None)
        if (spec is None or hand is None
                or getattr(self, '_hole', None) is None
                or not self.selected_hole()):
            return
        sheet = _driven_sheet()
        for field in (spec, hand):
            if field.styleSheet() != sheet:
                field.setStyleSheet(sheet)

    def _refresh_thread_placeholder(self) -> None:
        length, _err = parse_length_text(
            self._length.text(), bad_message='')
        note = default_thread_length_note(
            self._spec.currentText(), length, self._unit)
        self._thread_length.setPlaceholderText(note)
        self._thread_length.setToolTip(note)

    def _on_hole_changed(self, *_args) -> None:
        if self._echoing:
            return
        name = self.selected_hole()
        if name:
            self._echoing = True
            try:
                spec = hole_thread_spec(self._part, name)
                if spec:
                    self._spec.setEditText(spec)
                self.set_hand(hole_thread_hand(self._part, name))
                self._carry_hole_length(name)
            finally:
                self._echoing = False
        else:
            self._echoing = True
            try:
                self._carry_hole_length('')
            finally:
                self._echoing = False
        self._sync_driven_fields()
        self._refresh_thread_placeholder()
        self._refresh_validity()

    def _on_changed(self, *_args) -> None:
        if self._echoing:
            return
        self._refresh_validity()

    def _on_number_changed(self, *_args) -> None:
        if self._echoing:
            return
        self._echo_numbers()
        self._refresh_thread_placeholder()
        self._refresh_validity()

    def _echo_numbers(self) -> None:
        for field in (self._length, self._thread_length):
            raw = field.text()
            stripped = echo_number_text(raw)
            if raw == stripped:
                continue
            self._echoing = True
            try:
                field.setText(stripped)
            finally:
                self._echoing = False

    def _collect(self):
        unit = self._unit
        spec_text = self._spec.currentText().strip()
        if not spec_text:
            return None, NEED_SPEC, 'spec'
        length, length_err = parse_length_text(
            self._length.text(), bad_message=bad_length_message(unit))
        if length_err:
            return None, plain_bolt_message(length_err), 'length'
        if length is None:
            return None, NEED_LENGTH, 'length'
        thread_text = self._thread_length.text().strip()
        thread_length = None
        if thread_text:
            thread_length, thread_err = parse_length_text(
                thread_text, bad_message=bad_thread_length_message(unit))
            if thread_err:
                return None, plain_bolt_message(thread_err), 'thread_length'
            if thread_length is None:
                return None, bad_thread_length_message(unit), 'thread_length'
        spec = BoltSpec(
            spec=spec_text,
            length=length,
            thread_length=thread_length,
            head=self.head(),
            runout=self._runout.isChecked(),
            tip_chamfer=self._tip_chamfer.isChecked(),
            hand=self.hand(),
            hole=self.selected_hole(),
            name=self._name.text().strip(),
            length_unit=unit,
        )
        refused = validate_bolt_input(
            spec, part=self._part, source=self._base)
        if refused is not None:
            return None, plain_bolt_message(str(refused)), 'spec'
        if self._part is not None:
            # Live kernel check on a deepcopy (about 10 ms): OK is
            # never enabled for a call the rebuild would refuse.
            pre = preflight_thread_bolt(
                self._part, spec, source=self._base, geometry=True)
            if pre:
                return None, plain_bolt_message(pre), 'spec'
        return spec, '', ''

    def _refresh_validity(self) -> None:
        spec, error, _field = self._collect()
        if error:
            error = plain_bolt_message(error)
        ok = not error and spec is not None
        if getattr(self, '_ok', None) is not None:
            self._ok.setEnabled(ok)
        if error:
            self.set_status(error)
        elif self._note_live or self._error:
            self.set_status('')
            self._note_live = False

    def commit(self) -> bool:
        spec, error, _field = self._collect()
        if error or spec is None:
            self.set_status(error or UNCHANGED)
            if getattr(self, '_ok', None) is not None:
                self._ok.setEnabled(False)
            return False
        if self._window is not None:
            edit = apply_thread_bolt_to_window(
                self._window, spec, geometry=False)
        else:
            edit = apply_thread_bolt(
                self._base, spec, part=self._part, geometry=False)
        if isinstance(edit, Refusal):
            self.set_status(plain_bolt_message(str(edit)))
            if getattr(self, '_ok', None) is not None:
                self._ok.setEnabled(False)
            return False
        self._last_edit = edit
        self._committed = True
        self.set_status('')
        return True

    def keyPressEvent(self, event: QKeyEvent):  # noqa: N802
        if event.key() == Qt.Key.Key_Escape:
            self.reject()
            event.accept()
            return
        super().keyPressEvent(event)


def open_thread_bolt_dialog(window, *, exec_dialog: bool = True):
    reason = thread_bolt_disabled_reason(window)
    if reason:
        bar = getattr(window, '_statusbar', None)
        show = getattr(bar, 'show_error', None)
        if callable(show):
            show(reason)
        return None
    parent = None
    if _QT:
        from PyQt6.QtWidgets import QWidget
        if isinstance(window, QWidget):
            parent = window
    dialog = ThreadBoltDialog(
        parent=parent,
        window=window,
        source=current_source(window),
        part=getattr(window, '_last_part', None),
    )
    if window is not None:
        window._thread_bolt_dialog = dialog
    if exec_dialog and _QT:
        dialog.exec()
    return dialog
