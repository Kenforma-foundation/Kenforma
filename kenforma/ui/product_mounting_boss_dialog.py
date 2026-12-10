"""
kenforma.ui.product_mounting_boss_dialog
========================================
Ctrl+K Mounting Boss… property form.

Qt. Apply is one existing source-undo write plus one rebuild.
Subclass of :class:`ClearDialogBase`. Official typography is the
base FontChange / ``_relayout_for_font`` path. The note is installed
with ``scroll=True, selectable=True``: it must reach its
heightForWidth (the label is never clamped). OK and Cancel stay on
screen by shrinking the note scroll area. The frame is re-clamped
on screen after a note grows. The Face combo seeds from the live
selection, including a non-first face. OK stays disabled while the
input is invalid, with plain user copy and no kernel prefix or error
code. Cancel and Esc write nothing to the model.
"""

from __future__ import annotations

from typing import Callable, Optional

from kenforma.ui.picking import Refusal
from kenforma.ui.product_clear_dialog_base import ClearDialogBase
from kenforma.ui.product_extrude_conditions import (
    current_source,
    document_length_unit,
)
from kenforma.ui.product_mounting_boss import (
    AT_ORIGIN_CENTRE,
    FACE_LABEL,
    FINS_LABEL,
    NAME_LABEL,
    TITLE_MOUNTING_BOSS,
    UNCHANGED,
    apply_mounting_boss,
    apply_mounting_boss_to_window,
    echo_number_text,
    list_boss_faces,
    mounting_boss_disabled_reason,
    plain_error_text,
    preflight_mounting_boss,
    seed_at_texts,
    seed_face_identifier,
    seed_size_texts,
    validate_mounting_boss_input,
)

try:
    from PyQt6.QtCore import Qt, QTimer, QEvent
    from PyQt6.QtGui import QFontInfo, QKeyEvent
    from PyQt6.QtWidgets import (
        QApplication, QComboBox, QFormLayout, QLabel, QLineEdit,
    )
    _QT = True
except ImportError:                                # pragma: no cover
    Qt = QKeyEvent = QFontInfo = None  # type: ignore
    QApplication = QComboBox = QFormLayout = QLabel = QLineEdit = None  # type: ignore
    _QT = False


_DIALOG_MIN_WIDTH = 420


class MountingBossDialog(ClearDialogBase):
    """Face, position, outer / inner diameter, height, fins, name."""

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
        self.setObjectName('mountingBossDialog')
        self.setWindowTitle(TITLE_MOUNTING_BOSS)
        self._build()
        self._seed()
        self._remember_empty_min_height()
        self._apply_chrome()
        self._refresh_validity()
        # Creation font, not the first FontChange timer. A DejaVu
        # 13→26 StyleChange often never fires a 13 px FontChange, so
        # that first timer is already 26 px and must still fit.
        self._created_at_font = self._chrome_font_key()

    def selected_face(self) -> str:
        data = self._face.currentData()
        return '' if data is None else str(data)

    def at_u_text(self) -> str:
        return self._at_u.text()

    def at_v_text(self) -> str:
        return self._at_v.text()

    def od_text(self) -> str:
        return self._od.text()

    def id_text(self) -> str:
        return self._id.text()

    def height_text(self) -> str:
        return self._height.text()

    def fins_text(self) -> str:
        return self._fins.text()

    def name_text(self) -> str:
        return self._name.text()

    def set_face(self, ident: str) -> None:
        idx = self._face.findData('' if ident is None else str(ident))
        if idx >= 0:
            self._face.setCurrentIndex(idx)

    def set_at(self, u: str, v: str) -> None:
        self._at_u.setText('' if u is None else str(u))
        self._at_v.setText('' if v is None else str(v))

    def set_od(self, text: str) -> None:
        self._od.setText('' if text is None else str(text))

    def set_id(self, text: str) -> None:
        self._id.setText('' if text is None else str(text))

    def set_height(self, text: str) -> None:
        self._height.setText('' if text is None else str(text))

    def set_fins(self, text: str) -> None:
        self._fins.setText('' if text is None else str(text))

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
                geom = (int(self.width()), int(self.height()))
                self._home_geom = geom
                if getattr(self, '_home_geom_13', None) is None:
                    self._home_geom_13 = geom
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
        """App chrome, not the dialog's possibly-stale ``font()``."""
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
        combo = getattr(self, '_face', None)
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
        """Available size as a first show sees it: no live frame chrome."""
        screen = self.screen()
        if screen is None:
            return 16777215, 16777215
        available = screen.availableGeometry()
        return (max(1, int(available.width())),
                max(1, int(available.height())))

    def _ignore_live_frame_chrome_width(self) -> bool:
        return bool(
            getattr(self, '_grow_like_fresh', False)
            or getattr(self, '_live_grown_width', False))

    def _max_available_width(self) -> int:
        if not self._ignore_live_frame_chrome_width():
            return super()._max_available_width()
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
        super().changeEvent(event)
        if not _QT or event is None:
            return
        if event.type() in (QEvent.Type.FontChange, QEvent.Type.StyleChange):
            if self.isVisible() and not getattr(self, '_setting_font', False):
                QTimer.singleShot(0, self._fit_after_font)

    def _fit_after_font(self) -> None:
        """After FontChange, re-run the fresh-open width fit at this font."""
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
        held = self._held_focus()
        self._fitting_after_font = True
        try:
            if self._app_font_is_above_13px():
                self._fit_grown_font()
            else:
                self._fit_home_font()
                for label in self.findChildren(QLabel):
                    if label.buddy() is None:
                        continue
                    label.setWordWrap(False)
                    label.setMinimumWidth(0)
                    label.setMinimumHeight(0)
                    label.setMaximumHeight(16777215)
                    label.updateGeometry()
                home = (getattr(self, '_home_geom_13', None)
                        or getattr(self, '_home_geom', None))
                if home is not None and home[0] > 1 and home[1] > 1:
                    self.setMaximumHeight(16777215)
                    self.setMinimumHeight(int(home[1]))
                    self.resize(int(home[0]), int(home[1]))
            self._opened_at_font = key
        finally:
            self._fitting_after_font = False
            self._restore_focus(held)

    def _fit_grown_font(self) -> None:
        saved_home = getattr(self, '_home_geom', None)
        self._home_geom = None
        self._grow_like_fresh = True
        self._live_grown_width = True
        try:
            # Match a fresh 26 px open: drop 13 px wrap floors, unwrap
            # labels, then min(unwrapped sizeHint, screen). When that
            # hint does not fit, use the form's unwrapped minimum
            # (the first-show floor), capped to available — never
            # leftover width and never _max_available_width as a
            # _user_width floor (Helix r2: 606 vs 540; DejaVu 120:
            # 636 vs 575).
            self._user_width = None
            self._clear_wrapped_row_floors()
            for widget in self.findChildren((QComboBox, QLineEdit, QLabel)):
                widget.setMinimumWidth(0)
                widget.setMinimumHeight(0)
                widget.setMaximumHeight(16777215)
                if isinstance(widget, QLabel):
                    widget.setWordWrap(False)
                widget.updateGeometry()
            keep = QFormLayout.RowWrapPolicy.DontWrapRows
            for form in self.findChildren(QFormLayout):
                form.setRowWrapPolicy(keep)
                form.invalidate()
            root = self.layout()
            if root is not None:
                from PyQt6.QtWidgets import QLayout
                root.setSizeConstraint(QLayout.SizeConstraint.SetNoConstraint)
                root.invalidate()
                root.activate()
            pad = int(self._dialog_pad())
            needed = 0
            floor = 0
            for form in self.findChildren(QFormLayout):
                form.activate()
                needed = max(needed, int(self._needed_unwrapped_width(form)))
                floor = max(floor, int(form.totalMinimumSize().width()))
            needed += pad
            floor += pad
            max_w = int(self._max_available_width())
            if needed <= max_w:
                target = max(int(needed), 1)
            else:
                target = min(max(int(floor), 1), max_w)
            self._user_width = target
            if int(self.width()) != target:
                self.resize(target, max(int(self.height()), 1))
            self._prefer_unwrapped_width()
        finally:
            self._grow_like_fresh = False
            if saved_home is not None:
                self._home_geom = saved_home

    def _unscroll_body(self) -> None:
        # A lifted note is a root child. Put it back in the body so
        # the base unscroll does not drop it (13 px restore height).
        self._restore_note_into_body()
        super()._unscroll_body()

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
        self._grew_for_font = False
        self._clearing_large_font = True
        self._fit_note()
        self._clearing_large_font = False

    def set_status(self, text: str, *, informational: bool = False) -> None:
        if not text:
            super().set_status('', informational=informational)
            return
        super().set_status(
            plain_error_text(text, length_unit=self._unit), informational=informational)

    def _fit_note(self) -> None:
        super()._fit_note()
        if getattr(self, '_keeping_boss_frame', False):
            return
        if not (self._app_font_is_above_13px() or self._font_is_above_13px()):
            return
        self._keeping_boss_frame = True
        try:
            # Cap (lift the note, size the body) then park. Helix r2
            # order: cap then keep. Keep-first left the note at y=763.
            # Fill after keep re-expands the body; cap again to hold
            # the note on screen at hfw.
            self._cap_note_scroll_to_screen()
            self._keep_frame_on_screen()
            self._cap_note_scroll_to_screen()
            self._scroll_open_to_top()
        finally:
            self._keeping_boss_frame = False

    def _keep_frame_on_screen(self) -> None:
        """Cap height to availableGeometry, then park the frame inside it."""
        super()._keep_frame_on_screen()

    def _scroll_open_to_top(self) -> None:
        """Face stays in view on a 533 px open; the note keeps its hfw."""
        body = getattr(self, '_body_scroll', None)
        if body is not None:
            bar = body.verticalScrollBar()
            if bar is not None:
                bar.setValue(int(bar.minimum()))
            face = getattr(self, '_face', None)
            if face is not None:
                body.ensureWidgetVisible(face, 8, 8)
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
                    body_max = max(
                        48, int(max_h) - btn_h - pad_h - note_h)
                    body_scroll.setMinimumHeight(0)
                    body_scroll.setMaximumHeight(body_max)
            if needed:
                scroll.setMinimumHeight(needed)
                scroll.setMaximumHeight(max(int(needed), 1))
            else:
                scroll.setMinimumHeight(0)
                scroll.setMaximumHeight(0)
            if root is not None:
                root.activate()
        finally:
            self._capping_note_scroll = False

    def _build(self) -> None:
        root = self._root_layout()
        form = QFormLayout()
        form.setFieldGrowthPolicy(
            QFormLayout.FieldGrowthPolicy.ExpandingFieldsGrow)
        unit = self._unit

        self._face = QComboBox()
        self._face.setObjectName('mountingBossFace')
        self._face.setAccessibleName('Face')
        for ident in list_boss_faces(self._part):
            self._face.addItem(ident, ident)
        self._face_label = QLabel(FACE_LABEL)
        self._face_label.setBuddy(self._face)
        form.addRow(self._face_label, self._face)

        self._at_u = self._line(form, 'mountingBossAtU', f'Position &U ({unit})')
        self._at_u_label = self._last_label
        self._at_v = self._line(form, 'mountingBossAtV', f'Position &V ({unit})')
        self._at_v_label = self._last_label
        self._od = self._line(form, 'mountingBossOd', f'&Outer diameter ({unit})')
        self._id = self._line(form, 'mountingBossId', f'&Inner diameter ({unit})')
        self._height = self._line(form, 'mountingBossHeight', f'&Height ({unit})')
        self._fins = self._line(form, 'mountingBossFins', FINS_LABEL)
        self._name = self._line(form, 'mountingBossName', NAME_LABEL)
        self._name.setPlaceholderText('Optional')
        root.addLayout(form)

        self._install_note(
            root, name='mountingBossNote', accessible='Mounting boss status',
            scroll=True, selectable=True)
        self._install_buttons(
            root,
            ok_name='mountingBossOk',
            cancel_name='mountingBossCancel',
            ok_tooltip='Write one part.mounting_boss call and rebuild.',
            cancel_tooltip='Close without writing source or rebuilding.',
        )

        self._face.currentIndexChanged.connect(self._on_changed)
        for field in (self._at_u, self._at_v, self._od, self._id,
                      self._height, self._fins):
            field.textChanged.connect(self._on_number_changed)
        self._name.textChanged.connect(self._on_changed)
        self.resize(_DIALOG_MIN_WIDTH, 360)
        # Constructor default size is not a user width request.
        self._requested_width = None

    def _line(self, form, object_name: str, label_text: str):
        field = QLineEdit()
        field.setObjectName(object_name)
        field.setAccessibleName(label_text.replace('&', ''))
        label = QLabel(label_text)
        label.setBuddy(field)
        form.addRow(label, field)
        self._last_label = label
        return field

    def _set_at_origin_labels(self, origin: str) -> None:
        unit = self._unit
        extra = f', {origin}' if origin else ''
        u_text = f'Position &U ({unit}{extra})'
        v_text = f'Position &V ({unit}{extra})'
        if getattr(self, '_at_u_label', None) is not None:
            self._at_u_label.setText(u_text)
            self._at_v_label.setText(v_text)
        self._at_u.setAccessibleName(u_text.replace('&', ''))
        self._at_v.setAccessibleName(v_text.replace('&', ''))

    def _seed(self) -> None:
        self._echoing = True
        try:
            chosen = seed_face_identifier(self._part, self._window)
            if chosen:
                idx = self._face.findData(chosen)
                if idx >= 0:
                    self._face.setCurrentIndex(idx)
            at_u, at_v, od, inner, height, fins = seed_size_texts(self._unit)
            origin = ''
            seeded_u, seeded_v, origin = seed_at_texts(
                self._part, chosen or self.selected_face(),
                self._window, self._unit)
            if seeded_u and seeded_v:
                at_u, at_v = seeded_u, seeded_v
            elif not origin:
                origin = AT_ORIGIN_CENTRE
            self._set_at_origin_labels(origin)
            self._at_u.setText(at_u)
            self._at_v.setText(at_v)
            self._od.setText(od)
            self._id.setText(inner)
            self._height.setText(height)
            self._fins.setText(fins)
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
        for field in (self._at_u, self._at_v, self._od, self._id,
                      self._height, self._fins):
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
        spec, error, field = validate_mounting_boss_input(
            face=self.selected_face(),
            at_u_text=self._at_u.text(),
            at_v_text=self._at_v.text(),
            od_text=self._od.text(),
            id_text=self._id.text(),
            height_text=self._height.text(),
            fins_text=self._fins.text(),
            name=self._name.text(),
            length_unit=self._unit,
            part=self._part,
        )
        if error:
            return None, plain_error_text(error, length_unit=self._unit), field
        return spec, '', ''

    def _refresh_validity(self) -> None:
        spec, error, _field = self._collect()
        if not error and spec is not None:
            pre = preflight_mounting_boss(self._part, spec)
            if pre:
                error = plain_error_text(pre, length_unit=self._unit)
                spec = None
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
            edit = apply_mounting_boss_to_window(self._window, spec)
        else:
            edit = apply_mounting_boss(self._base, spec, part=self._part)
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


def open_mounting_boss_dialog(window, *, exec_dialog: bool = True):
    reason = mounting_boss_disabled_reason(window)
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
    dialog = MountingBossDialog(
        parent=parent,
        window=window,
        source=current_source(window),
        part=getattr(window, '_last_part', None),
    )
    if window is not None:
        window._mounting_boss_dialog = dialog
    if exec_dialog and _QT:
        dialog.exec()
    return dialog
