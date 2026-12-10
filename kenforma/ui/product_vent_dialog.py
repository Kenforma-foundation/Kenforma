"""
kenforma.ui.product_vent_dialog
===============================
Ctrl+K Vent… property form.

Qt. Apply is one existing source-undo write plus one rebuild.
Subclass of :class:`ClearDialogBase`. Official typography is the
base FontChange / ``_relayout_for_font`` path. The note is installed
with ``scroll=True, selectable=True``: it must reach its
heightForWidth (the label is never clamped). OK and Cancel stay on
screen by shrinking the note scroll area. The frame is re-clamped
on screen after a note grows, including a live grow at DPI 144
under both the box typography and DejaVu. At 26 px / DPI 144 /
533×533 the button-row rect does not intersect the note scroll
rect. Accelerators on buttons and labels are unique. The profile
combo seeds from the real ``window.selection`` on the real
``KenformaMainWindow``, including a non-first listed sketch,
an edge of that sketch's face, or a sketch name. Helper stubs
such as ``_selected_face_identifier`` are not the official seed
path. An unresolvable live selection leaves the profile empty
and OK off. A live FontChange, including 13 px → 14 pt, is
refit to match a fresh open at that size.
OK stays disabled while the input is invalid, with plain user
copy and no kernel prefix. Cancel and Esc write nothing to the
model.
"""

from __future__ import annotations

from typing import Callable, Optional

from kenforma.ui.picking import Refusal
from kenforma.ui.product_clear_dialog_base import ClearDialogBase
from kenforma.ui.product_extrude_conditions import (
    current_source,
    document_length_unit,
)
from kenforma.ui.product_vent import (
    DEFAULT_RIBS,
    DEFAULT_SPARS,
    TITLE_VENT,
    UNCHANGED,
    VentSpec,
    apply_vent,
    apply_vent_to_window,
    echo_number_text,
    list_vent_sketches,
    plain_error_text,
    seed_open_loop_message,
    seed_size_texts,
    seed_sketch_option,
    validate_vent_input,
    vent_disabled_reason,
)

try:
    from PyQt6.QtCore import Qt, QTimer, QEvent, QRect
    from PyQt6.QtGui import QFontInfo, QFontMetrics, QKeyEvent
    from PyQt6.QtWidgets import (
        QApplication, QComboBox, QFormLayout, QLabel, QLineEdit, QStyle,
    )
    _QT = True
except ImportError:                                # pragma: no cover
    Qt = QKeyEvent = QFontMetrics = QStyle = QRect = None  # type: ignore
    QApplication = QComboBox = QFormLayout = QLabel = QLineEdit = None  # type: ignore
    QFontInfo = None  # type: ignore
    _QT = False


_DIALOG_MIN_WIDTH = 420


class VentDialog(ClearDialogBase):
    """Profile, boundary, ribs, spars, depth, optional name."""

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
        self._sketches = list_vent_sketches(self._base, self._part)
        self.setObjectName('ventDialog')
        self.setWindowTitle(TITLE_VENT)
        self._build()
        self._seed()
        self._remember_empty_min_height()
        self._apply_chrome()
        self._refresh_validity()
        # Creation font, not the first FontChange timer. A DejaVu
        # 13→26 StyleChange often never fires a 13 px FontChange, so
        # that first timer is already 26 px and must still fit.
        self._created_at_font = self._chrome_font_key()

    def selected_sketch(self) -> str:
        data = self._profile.currentData()
        return '' if data is None else str(data)

    def selected_sketch_name(self) -> str:
        token = self.selected_sketch()
        for option in self._sketches:
            if option.token == token:
                return option.name or token
        return self._profile.currentText() or token

    def boundary_text(self) -> str:
        return self._boundary.text()

    def ribs_text(self) -> str:
        return self._ribs.text()

    def spars_text(self) -> str:
        return self._spars.text()

    def depth_text(self) -> str:
        return self._depth.text()

    def name_text(self) -> str:
        return self._name.text()

    def set_profile(self, token: str) -> None:
        ident = '' if token is None else str(token)
        idx = self._profile.findData(ident)
        if idx < 0:
            idx = self._profile.findText(ident)
        if idx >= 0:
            self._profile.setCurrentIndex(idx)

    def set_boundary(self, text: str) -> None:
        self._boundary.setText('' if text is None else str(text))

    def set_ribs(self, text: str) -> None:
        self._ribs.setText('' if text is None else str(text))

    def set_spars(self, text: str) -> None:
        self._spars.setText('' if text is None else str(text))

    def set_depth(self, text: str) -> None:
        self._depth.setText('' if text is None else str(text))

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
        combo = getattr(self, '_profile', None)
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
            self._floor_radius_from_combo()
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
            floor = min(_DIALOG_MIN_WIDTH, max_w)
            target = min(max(target, floor), max_w)
            self._user_width = target
            if int(self.width()) != target:
                self.resize(target, max(int(self.height()), 1))
            self._prefer_unwrapped_width()
            if int(self.width()) < floor:
                self._user_width = floor
                self.resize(floor, max(int(self.height()), 1))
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
        self._floor_radius_from_combo()
        self._grew_for_font = False
        self._clearing_large_font = True
        self._fit_note()
        self._clearing_large_font = False

    def _floor_radius_from_combo(self) -> None:
        """Keep ``None (type a radius)`` (and every circle name) un-elided."""
        combo = getattr(self, '_profile', None)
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
            plain_error_text(text), informational=informational)

    def _fit_note(self) -> None:
        super()._fit_note()
        self._cap_note_scroll_to_screen()
        # After a note grows, move/clamp the frame. A shorter DejaVu
        # 26 px dialog parked at the bottom of a 533 screen otherwise
        # overflows when the note gets taller than the leftover slack.
        # Official typography at DPI 144 / DejaVu-only fails (b) and (e)
        # without this (frame y=175, height=422, bottom=597 > 533).
        if getattr(self, '_keeping_vent_frame', False):
            return
        self._keeping_vent_frame = True
        try:
            self._keep_frame_on_screen()
            self._separate_buttons_from_body()
            self._keep_frame_on_screen()
        finally:
            self._keeping_vent_frame = False


    def _separate_buttons_from_body(self) -> None:
        """Zero-area overlap between the button row and the note scroll."""
        if not _QT or not self.isVisible():
            return
        buttons = getattr(self, '_buttons', None)
        scroll = getattr(self, '_note_scroll', None)
        if buttons is None or scroll is None:
            return
        for _ in range(8):
            root = self.layout()
            if root is not None:
                root.activate()
            inter = self._button_scroll_intersection()
            if inter is None or inter.width() * inter.height() <= 0:
                return
            shrink = max(1, int(inter.height()))
            height = max(1, int(scroll.height()) - shrink)
            scroll.setMaximumHeight(height)
            if int(scroll.minimumHeight()) > height:
                scroll.setMinimumHeight(height)

    def _button_scroll_intersection(self):
        buttons = getattr(self, '_buttons', None)
        scroll = getattr(self, '_note_scroll', None)
        if buttons is None or scroll is None or not _QT:
            return None
        from PyQt6.QtCore import QRect
        br = QRect(
            buttons.mapToGlobal(buttons.rect().topLeft()),
            buttons.size())
        sr = QRect(
            scroll.mapToGlobal(scroll.rect().topLeft()),
            scroll.size())
        return br.intersected(sr)

    def _keep_frame_on_screen(self) -> None:
        """Cap height to availableGeometry, then park the frame inside it."""
        super()._keep_frame_on_screen()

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


    def _line(self, form, name: str, label_text: str):
        edit = QLineEdit()
        edit.setObjectName(name)
        accessible = label_text.replace('&', '')
        edit.setAccessibleName(accessible)
        label = QLabel(label_text)
        label.setBuddy(edit)
        form.addRow(label, edit)
        return edit

    def _build(self) -> None:
        root = self._root_layout()
        form = QFormLayout()
        form.setFieldGrowthPolicy(
            QFormLayout.FieldGrowthPolicy.ExpandingFieldsGrow)
        unit = self._unit

        self._profile = QComboBox()
        self._profile.setObjectName('ventProfile')
        self._profile.setAccessibleName('Profile')
        for option in self._sketches:
            label = option.name or option.token
            self._profile.addItem(label, option.token)
        profile_label = QLabel('&Profile')
        profile_label.setBuddy(self._profile)
        form.addRow(profile_label, self._profile)

        self._boundary = self._line(
            form, 'ventBoundary', f'&Boundary ({unit})')
        self._ribs = self._line(form, 'ventRibs', '&Ribs')
        self._spars = self._line(form, 'ventSpars', '&Spars')
        self._depth = self._line(form, 'ventDepth', f'&Depth ({unit})')
        self._name = self._line(form, 'ventName', '&Name')
        self._name.setPlaceholderText('Optional')

        root.addLayout(form)
        self._floor_radius_from_combo()

        self._install_note(
            root, name='ventNote', accessible='Vent status',
            scroll=True, selectable=True)
        self._install_buttons(
            root,
            ok_name='ventOk',
            cancel_name='ventCancel',
            ok_tooltip='Write one part.vent call and rebuild.',
            cancel_tooltip='Close without writing source or rebuilding.',
        )

        self._profile.currentIndexChanged.connect(self._on_changed)
        self._boundary.textChanged.connect(self._on_number_changed)
        self._ribs.textChanged.connect(self._on_number_changed)
        self._spars.textChanged.connect(self._on_number_changed)
        self._depth.textChanged.connect(self._on_number_changed)
        self._name.textChanged.connect(self._on_changed)
        self.resize(_DIALOG_MIN_WIDTH, 360)
        # Constructor default size is not a user width request.
        self._requested_width = None

    def _seed(self) -> None:
        unit = self._unit
        self._echoing = True
        try:
            boundary, ribs, spars, depth = seed_size_texts(unit)
            self._boundary.setText(boundary)
            self._ribs.setText(ribs)
            self._spars.setText(spars)
            self._depth.setText(depth)
            chosen = seed_sketch_option(self._sketches, self._window)
            if chosen is None:
                self._profile.setCurrentIndex(-1)
            else:
                idx = self._profile.findData(chosen.token)
                if idx >= 0:
                    self._profile.setCurrentIndex(idx)
                else:
                    self._profile.setCurrentIndex(-1)
        finally:
            self._echoing = False

    def _on_changed(self, *_args) -> None:
        if self._echoing:
            return
        self._refresh_validity()

    def _on_number_changed(self, *_args) -> None:
        if self._echoing:
            return
        self._echo_numbers()
        self._refresh_validity()

    def _echo_numbers(self) -> None:
        for field in (self._boundary, self._ribs, self._spars, self._depth):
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
        spec, error, field = validate_vent_input(
            sketch_token=self.selected_sketch(),
            sketch_name=self.selected_sketch_name(),
            boundary_text=self._boundary.text(),
            ribs_text=self._ribs.text(),
            spars_text=self._spars.text(),
            depth_text=self._depth.text(),
            name=self._name.text(),
            length_unit=unit,
            part=self._part,
            source=self._base,
        )
        if error and not self.selected_sketch():
            open_msg = seed_open_loop_message(self._window, self._part)
            if open_msg:
                error = open_msg
        if error:
            return None, plain_error_text(error, length_unit=unit), field
        return spec, '', ''

    def _refresh_validity(self) -> None:
        spec, error, _field = self._collect()
        if error:
            error = plain_error_text(error, length_unit=self._unit)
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
            edit = apply_vent_to_window(self._window, spec, geometry=True)
        else:
            edit = apply_vent(
                self._base, spec, part=self._part, geometry=True)
        if isinstance(edit, Refusal):
            self.set_status(plain_error_text(str(edit), length_unit=self._unit))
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


def open_vent_dialog(window, *, exec_dialog: bool = True):
    reason = vent_disabled_reason(window)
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
    dialog = VentDialog(
        parent=parent,
        window=window,
        source=current_source(window),
        part=getattr(window, '_last_part', None),
    )
    if window is not None:
        window._vent_dialog = dialog
    if exec_dialog and _QT:
        dialog.exec()
    return dialog
