"""Shared Qt chrome for Clear Tolerance… / Clear Datum… and combo-only clear forms.

``note_fn`` returning a plain string is a refusal: refusal ink, weight 600,
OK disabled. Return a :class:`ClearNote` with ``informational=True``, or
pass ``info_fn``, for a secondary-ink note at normal weight that does not
disable OK. ``set_status(..., informational=False)`` keeps today's
Clear Datum / Clear Tolerance paint.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Callable, Sequence

from kenforma.ui.picking import Refusal

try:
    from PyQt6 import sip
    from PyQt6.QtCore import QEvent, QObject, QSize, QTimer, Qt
    from PyQt6.QtGui import QColor, QFontInfo, QFontMetrics, QPalette
    from PyQt6.QtWidgets import (
        QAbstractSpinBox, QApplication, QCheckBox, QComboBox, QDialog,
        QDialogButtonBox, QFormLayout, QLabel, QLayout, QLineEdit,
        QPushButton, QScrollArea, QSizePolicy,
        QStyle, QStyleOptionComboBox, QStylePainter, QVBoxLayout, QWidget,
    )
    _QT = True
except ImportError:                                # pragma: no cover
    _QT = False


def theme_colors() -> dict[str, str]:
    from kenforma.ui.theme import chrome_tokens, current_theme
    theme = current_theme()
    tokens = chrome_tokens(theme)
    return {
        'bg': tokens['window'], 'surface': tokens['surface'],
        'text': tokens['text'], 'subtext': tokens['secondary'],
        'accent': tokens['accent'], 'error': theme.hex('error'),
        'line': tokens['line'],
    }


def refusal_ink(widget: QWidget) -> QColor:
    """Ink that stays ≥ 3:1 on the live Window, not the construct palette."""
    from kenforma.ui.theme import contrast_ratio, current_theme
    surfaces, node = [], widget
    while node is not None:
        surfaces.append(node.palette().color(QPalette.ColorRole.Window).name())
        node = node.parentWidget()
    if not surfaces:
        surfaces.append('#FFFFFF')
    dark, light = '#8B1A1A', current_theme().error
    dark_min = min(contrast_ratio(dark, bg) for bg in surfaces)
    light_min = min(contrast_ratio(light, bg) for bg in surfaces)
    return QColor(light if light_min > dark_min else dark)


class _KeepButtonFocus(QObject if _QT else object):
    """Give OK / Cancel focus back after the button box re-shows them.

    QDialogButtonBox answers every StyleChange (each live font change)
    by hiding and re-showing its standard buttons. A hidden focus widget
    passes focus on (TabFocusReason) to the next field or a row's
    Unlink, so Space would then type or unlink instead of accept /
    reject (#4327 UXC MED). Only a hop Qt made itself is undone, and only
    while focus is still where that hop put it.
    """

    def __init__(self, parent):
        super().__init__(parent)
        self._hop = None

    def eventFilter(self, obj, event):  # noqa: N802
        kind = event.type()
        if kind == QEvent.Type.FocusOut:
            if (not obj.isVisible()
                    and event.reason() == Qt.FocusReason.TabFocusReason):
                self._hop = (obj, QApplication.focusWidget())
        elif (kind == QEvent.Type.Show and self._hop is not None
                and self._hop[0] is obj):
            # The box hides OK and Cancel, then shows both: wait for the
            # Show of the button that lost focus, not its sibling's.
            landed = self._hop[1]
            self._hop = None
            now = QApplication.focusWidget()
            if obj.isEnabled() and (now is landed or now is None):
                obj.setFocus(Qt.FocusReason.OtherFocusReason)
        return False


class ElidedComboBox(QComboBox if _QT else object):
    """Combo whose edit field elides and whose tooltip is the full text."""

    def __init__(self, parent=None):
        if not _QT:                                # pragma: no cover
            raise ImportError('PyQt6 required')
        super().__init__(parent)
        self.setMinimumContentsLength(8)
        self.setSizeAdjustPolicy(
            QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.currentIndexChanged.connect(self._sync_tooltip)
        # Painted at index -1 only; never part of sizeHint.
        self._choice_prompt = ''

    def _edit_field_width(self) -> int:
        opt = QStyleOptionComboBox()
        self.initStyleOption(opt)
        return max(0, int(self.style().subControlRect(
            QStyle.ComplexControl.CC_ComboBox, opt,
            QStyle.SubControl.SC_ComboBoxEditField, self).width()))

    def displayed_text(self) -> str:
        return self.fontMetrics().elidedText(
            self.currentText(), Qt.TextElideMode.ElideRight, self._edit_field_width())

    def _frame_pad(self) -> int:
        # Arrow + padding around the edit field. Prefer the laid-out
        # difference; fall back to a style query before the first show.
        width, field = int(self.width()), self._edit_field_width()
        if width > 1 and field > 0 and width >= field:
            return width - field
        return 25

    def _closed_width_for_current_text(self) -> int:
        # +2 covers right-side glyph bearings so elidedText(combo.width())
        # matches what the user sees in the edit field.
        text = self.currentText() or ''
        return int(self.fontMetrics().horizontalAdvance(text)) + self._frame_pad() + 2

    def _font_above_13px(self) -> bool:
        font = self.font()
        px = font.pixelSize()
        if px > 0:
            return px > 13
        return self.fontInfo().pixelSize() > 13

    def sizeHint(self):  # noqa: N802
        # Official 13 px stays the QComboBox hint so shipped dialogs
        # are byte-identical to main. Above 13 px the preferred width
        # follows the current item; the minimum does not, so a 280 px
        # dialog can wrap instead of growing.
        base = super().sizeHint()
        if not self._font_above_13px():
            return base
        return QSize(max(int(base.width()), self._closed_width_for_current_text()),
                     int(base.height()))

    def minimumSizeHint(self):  # noqa: N802
        base = super().minimumSizeHint()
        if self._font_above_13px():
            return base
        # A 26 px pass leaves QComboBox's min at the large-font
        # longest-item width (178 vs sizeHint 114). SetMinimumSize
        # then clamps Linear's 13→26→13 home restore 376→440.
        hint = self.sizeHint()
        return QSize(min(int(base.width()), int(hint.width())),
                     int(hint.height() or base.height()))

    def changeEvent(self, event) -> None:  # noqa: N802
        super().changeEvent(event)
        if event is not None and event.type() in (
                QEvent.Type.FontChange, QEvent.Type.StyleChange):
            self.updateGeometry()

    def _sync_tooltip(self, *_a) -> None:
        self.setToolTip(self.currentText())

    def setCurrentIndex(self, index: int) -> None:  # noqa: N802
        super().setCurrentIndex(index)
        self._sync_tooltip()

    def addItems(self, texts) -> None:  # noqa: N802
        super().addItems(texts)
        self._sync_tooltip()

    def addItem(self, *args, **kwargs) -> None:  # noqa: N802
        super().addItem(*args, **kwargs)
        self._sync_tooltip()

    def paintEvent(self, event) -> None:  # noqa: N802
        painter, opt = QStylePainter(self), QStyleOptionComboBox()
        self.initStyleOption(opt)
        opt.currentText = self.displayed_text()
        prompt = self.placeholderText() or getattr(self, '_choice_prompt', '')
        if self.currentIndex() < 0 and prompt:
            # App QSS ``QWidget { color: text }`` wins over a palette
            # ButtonText brush on CE_ComboBoxLabel, so the prompt is
            # drawn with an explicit pen (UXC #4324 r1).
            style = self.style()
            style.drawComplexControl(
                QStyle.ComplexControl.CC_ComboBox, opt, painter, self)
            edit = style.subControlRect(
                QStyle.ComplexControl.CC_ComboBox, opt,
                QStyle.SubControl.SC_ComboBoxEditField, self)
            painter.setPen(choice_prompt_ink())
            painter.drawText(
                edit,
                int(Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft),
                self.fontMetrics().elidedText(
                    prompt, Qt.TextElideMode.ElideRight, edit.width()))
            return
        painter.drawComplexControl(QStyle.ComplexControl.CC_ComboBox, opt)
        painter.drawControl(QStyle.ControlElement.CE_ComboBoxLabel, opt)


def choice_placeholder(_combo=None) -> str:
    """Every unset pick-list paints 'Pick one…'; the row label names it."""
    return 'Pick one\u2026'


def choice_prompt_ink() -> QColor:
    """Muted Optional-hint ink (mix of text and surface), not primary Text."""
    from kenforma.ui.theme import mix_hex
    c = theme_colors()
    return QColor(mix_hex(c['text'], c['surface'], 0.5))


@dataclass(frozen=True)
class ComboField:
    """One combo row. ``rows_fn(selection_so_far) -> ((label, value), ...).``"""

    label: str
    accessible_name: str
    rows_fn: Callable[[tuple], Sequence[tuple[str, object]]]


@dataclass(frozen=True)
class ClearNote:
    """A dialog note. ``informational=True`` does not disable OK.

    ``note_fn`` may return a ``str`` (refusal), a ``ClearNote``, or a
    ``(text, True)`` / ``(text, 'info')`` tuple. A plain string keeps
    refusal ink and a disabled OK — today's Clear Datum / Clear
    Tolerance callers are unchanged.
    """

    text: str
    informational: bool = False

    def __str__(self) -> str:
        return self.text or ''


def split_clear_note(value) -> tuple[str, bool]:
    """``(text, informational)``. Strings are refusals."""
    if value is None:
        return '', False
    if isinstance(value, ClearNote):
        return str(value.text or ''), bool(value.informational)
    if isinstance(value, tuple) and len(value) == 2:
        text, flag = value
        if flag is True or (
                isinstance(flag, str) and flag.lower() in ('info', 'informational')):
            return str(text or ''), True
        if flag is False:
            return str(text or ''), False
    return str(value or ''), False


class ClearDialogBase(QDialog if _QT else object):
    """Object-name-driven chrome, refusal ink, and note-fit for clear dialogs."""

    def __init__(self, parent=None):
        if not _QT:                                # pragma: no cover
            raise ImportError('PyQt6 required')
        super().__init__(parent)
        self._restyling = self._fitting = self._note_live = False
        self._note_informational = False
        # A refusal while a choice is still unset is a prerequisite
        # prompt: neutral subtext at weight 400, OK still off (UXC #4321).
        self._note_prompt = False
        self._window = self._last_edit = None
        self._error, self._refusal_hex = '', '#8B1A1A'
        self._committed, self._empty_min_height = False, 0
        self._home_geom = self._user_width = None
        self.setModal(True)

    @property
    def last_error(self) -> str:
        return self._error

    @property
    def committed(self) -> bool:
        return self._committed

    @property
    def last_edit(self):
        return self._last_edit

    def _root_layout(self):
        root = QVBoxLayout(self)
        root.setContentsMargins(10, 10, 10, 10)
        root.setSpacing(8)
        root.setSizeConstraint(QLayout.SizeConstraint.SetMinimumSize)
        return root

    def _install_buttons(self, root, *, ok_name='', cancel_name='',
                         ok_tooltip='', cancel_tooltip=''):
        box = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        self._ok = box.button(QDialogButtonBox.StandardButton.Ok)
        self._cancel = box.button(QDialogButtonBox.StandardButton.Cancel)
        self._ok.setDefault(True)
        if ok_name:
            self._ok.setObjectName(ok_name)
        if cancel_name:
            self._cancel.setObjectName(cancel_name)
        if ok_tooltip:
            self._ok.setToolTip(ok_tooltip)
        if cancel_tooltip:
            self._cancel.setToolTip(cancel_tooltip)
        self._ok.clicked.connect(self.accept)
        self._cancel.clicked.connect(self.reject)
        self._keep_button_focus = _KeepButtonFocus(self)
        for button in (self._ok, self._cancel):
            button.installEventFilter(self._keep_button_focus)
        self._buttons = box
        root.addWidget(box)
        return box

    def _install_note(self, root, *, name, accessible, scroll=False, selectable=False):
        note = QLabel('')
        note.setObjectName(name)
        note.setWordWrap(True)
        note.setAccessibleName(accessible)
        if selectable:
            note.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
            note.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop)
        note.setMinimumHeight(0)
        note.setMaximumHeight(16777215)
        pol = QSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Minimum)
        pol.setHeightForWidth(True)
        note.setSizePolicy(pol)
        self._note, self._note_scroll = note, None
        if not scroll:
            root.addWidget(note)
            return
        area = QScrollArea()
        area.setObjectName(name + 'Scroll')
        area.setWidgetResizable(True)
        area.setFrameShape(QScrollArea.Shape.NoFrame)
        area.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        area.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        area.setWidget(note)
        area.setMinimumHeight(0)
        root.addWidget(area)
        self._note_scroll = area

    def _remember_empty_min_height(self) -> None:
        self._empty_min_height = int(self.minimumHeight())

    def _apply_chrome(self) -> None:
        if getattr(self, '_restyling', False):
            return
        self._restyling = True
        try:
            c = theme_colors()
            pal = self.palette()
            pal.setColor(QPalette.ColorRole.Window, QColor(c['bg']))
            pal.setColor(QPalette.ColorRole.WindowText, QColor(c['text']))
            pal.setColor(QPalette.ColorRole.Base, QColor(c['surface']))
            pal.setColor(QPalette.ColorRole.Text, QColor(c['text']))
            self.setPalette(pal)
            self.setAutoFillBackground(True)
            self._refusal_hex = refusal_ink(self).name()
            # A widget stylesheet that never mentions font-size still
            # shadows QWidget.setFont, so dlg.setFont(14 pt) never
            # reached the combo. Keep the existing color rules. Write
            # font-size only when setFont stored a requested font, so
            # official 13 px and live app QSS still inherit (main).
            # font() returns the stylesheet-resolved size, so a later
            # setFont(14 pt) still reports 9 pt while the sheet says
            # font-size: 9pt. Prefer the font the wrap below stored.
            font = getattr(self, '_chrome_font', None)
            # A leftover official `font-size: 13px` on the application
            # sheet is the shipped pin. Do not freeze a larger size
            # over it until that token is cleared or replaced.
            if font is not None and not self._app_sheet_pins_official_13px():
                px = font.pixelSize()
                size = f'{px}px' if px > 0 else f'{max(font.pointSize(), 1)}pt'
                sheet = (
                    f'QDialog#{self.objectName()} {{ background-color: {c["bg"]}; '
                    f'color: {c["text"]}; font-size: {size}; }}'
                    f'QDialog#{self.objectName()} * {{ font-size: {size}; }}'
                    f'QLabel {{ color: {c["text"]}; }}')
            else:
                sheet = (
                    f'QDialog#{self.objectName()} {{ background-color: {c["bg"]}; '
                    f'color: {c["text"]}; }}QLabel {{ color: {c["text"]}; }}')
            note = getattr(self, '_note', None)
            if note is not None and note.objectName():
                if self._note_is_neutral():
                    sheet += (
                        f'QLabel#{note.objectName()} {{ color: {c["subtext"]}; '
                        f'font-weight: 400; }}')
                else:
                    sheet += (
                        f'QLabel#{note.objectName()} {{ color: {self._refusal_hex}; '
                        f'font-weight: 600; }}')
            targets = getattr(self, '_targets', None)
            if targets is not None and targets.objectName():
                sheet += f'QLabel#{targets.objectName()} {{ color: {c["subtext"]}; }}'
            if getattr(self, '_every', None) is not None:
                sheet += f'QCheckBox {{ color: {c["text"]}; }}'
            self.setStyleSheet(sheet)
            self._install_total_height_guard()
            self._install_checkbox_wrap_guard()
            self._remember_form_wrap()
            if not getattr(self, '_font_rechrome', False):
                # setFont is wrapped here so the hunk stays in
                # _apply_chrome. The wrap records the requested font
                # (font() would still report the old sheet size) and
                # re-runs chrome so the new size is written through.
                # A requested size that is not above 13 px drops the
                # freeze so live app QSS and a 13 px round-trip inherit.
                self._font_rechrome = True
                _orig_set = self.setFont

                def _set_font(font, orig=_orig_set, dialog=self):
                    dialog._setting_font = True
                    try:
                        stored = font.__class__(font)
                        dialog._chrome_font = (
                            stored if (
                                dialog._font_is_above_13px(stored)
                                and not dialog._app_sheet_pins_official_13px())
                            else None)
                        orig(font)
                        dialog._apply_chrome()
                        if dialog.isVisible():
                            dialog._mark_font_refit()
                            dialog._relayout_for_font(from_resize=False)
                    finally:
                        dialog._setting_font = False

                self.setFont = _set_font
            if note is not None:
                self._paint_note()
        finally:
            self._restyling = False

    def changeEvent(self, event):  # noqa: N802
        kind = None if event is None else event.type()
        fontish = kind in (QEvent.Type.FontChange, QEvent.Type.StyleChange)
        # Snapshot before QDialog / _apply_chrome / _relayout_for_font.
        # A 26→13 shrink unscrolls and clearFocus()es the focused field,
        # so a later _held_focus() would see None or the next autoDefault.
        if fontish and getattr(self, '_held_across_font', None) is None:
            take = getattr(self, '_held_focus', None)
            if callable(take):
                held = take()
                if held is not None:
                    self._held_across_font = held
        super().changeEvent(event)
        if not _QT or event is None or getattr(self, '_restyling', False):
            return
        kind = event.type()
        if kind == QEvent.Type.StyleChange:
            app = QApplication.instance()
            sheet = app.styleSheet() if app is not None else ''
            seen = getattr(self, '_seen_app_sheet', None)
            if seen is None:
                self._seen_app_sheet = sheet
            elif (sheet != seen
                    and not getattr(self, '_setting_font', False)):
                self._seen_app_sheet = sheet
                self._chrome_font = None
            self._apply_chrome()
            self._invalidate_wrapping_labels()
            if self.isVisible():
                self._mark_font_refit()
                self._relayout_for_font(from_resize=False)
        elif kind == QEvent.Type.FontChange:
            self._invalidate_wrapping_labels()
            if self.isVisible() and not getattr(self, '_setting_font', False):
                self._mark_font_refit()
                self._relayout_for_font(from_resize=False)
        stashed = getattr(self, '_held_across_font', None)
        put = getattr(self, '_restore_focus', None)
        if stashed is not None and callable(put):
            put(stashed)
        if kind == QEvent.Type.StyleChange and not getattr(
                self, '_font_fit_pending', False):
            self._held_across_font = None

    def _held_focus(self):
        """(widget, start, length, cursor) for the focused field, or None.

        A live 13→26→13 font change unscrolls (reparents) the fields and
        clearFocus()es on the shrink; changeEvent stashes this first and
        puts it back after (hoisted from ShapeDialog, #4317). OK and
        Cancel are held for focus only: the shrink clears Cancel's focus,
        and a Cancel start left with no focus let Enter press the default
        OK (Helix / Mounting Boss / Replace Face, #4341 QA2 FU-4). Other
        push buttons are not held.
        """
        widget = self.focusWidget()
        if widget is None or not self.isAncestorOf(widget):
            return None
        if isinstance(widget, QPushButton):
            if widget is getattr(self, '_ok', None) or widget is getattr(
                    self, '_cancel', None):
                return (widget, None, 0, None)
            return None
        owner = widget
        editor = widget
        if isinstance(widget, QAbstractSpinBox):
            inner = widget.lineEdit()
            if inner is not None:
                editor = inner
        elif isinstance(widget, QLineEdit):
            parent = widget.parentWidget()
            if (isinstance(parent, QAbstractSpinBox)
                    and self.isAncestorOf(parent)):
                owner = parent
        if isinstance(editor, QLineEdit):
            start = editor.selectionStart()
            selected = editor.selectedText()
            length = len(selected) if start >= 0 else 0
            return (owner, start, length, editor.cursorPosition())
        return (widget, None, 0, None)

    def _restore_focus(self, held) -> None:
        if held is None:
            return
        try:
            later = not sip.isdeleted(held[0]) and not held[0].isVisible()
        except RuntimeError:
            return
        if later:
            # _unscroll_body / _scroll_body reparent the field; Qt shows
            # it one event turn later (QLayout queues the show), so a
            # put-back now sees it hidden and gives up (Mounting Boss
            # live 26->13 at QT_FONT_DPI 144 left Cancel focused).
            self._held_later = held
            if not getattr(self, '_held_later_posted', False):
                self._held_later_posted = True
                QTimer.singleShot(0, self._put_focus_back_later)
            return
        self._put_focus_back(held)

    def _put_focus_back_later(self) -> None:
        if sip.isdeleted(self):
            return
        self._held_later_posted = False
        held, self._held_later = getattr(self, '_held_later', None), None
        if held is not None:
            self._put_focus_back(held)

    def _put_focus_back(self, held) -> None:
        if held is None:
            return
        widget, start, length, cursor = held
        try:
            if sip.isdeleted(widget) or not widget.isVisible() or not widget.isEnabled():
                return
            if self.focusWidget() is not widget:
                widget.setFocus(Qt.FocusReason.OtherFocusReason)
            target = widget
            if isinstance(widget, QAbstractSpinBox):
                inner = widget.lineEdit()
                if inner is not None:
                    target = inner
            if start is not None and start >= 0 and length:
                if cursor == start:
                    # A right-to-left selection keeps its caret at the
                    # left end, so Shift+Arrow still moves that end.
                    target.setSelection(start + length, -length)
                else:
                    target.setSelection(start, length)
            elif cursor is not None:
                target.setCursorPosition(cursor)
        except RuntimeError:
            return

    def setVisible(self, visible: bool) -> None:  # noqa: N802
        # What a fresh open asks for: the constructor's resize(), or
        # nothing (Qt then adjustSize()s on first show). A live 26→13
        # with no 13 px home re-runs that request (_fresh_open_size).
        if visible and not hasattr(self, '_open_request'):
            self._open_request = (
                (int(self.width()), int(self.height()))
                if self.testAttribute(Qt.WidgetAttribute.WA_Resized) else None)
        super().setVisible(visible)

    def showEvent(self, event) -> None:  # noqa: N802
        super().showEvent(event)
        self._seed_choice_placeholders()
        self._paint_note()
        # The home size is the 13 px size. A dialog opened at 26 px has
        # no 13 px home yet; the first live 26→13 shrink measures one
        # (Helix 540 vs 420 when the 26 px width was kept as home).
        if not self._font_is_above_13px():
            self._shown_at_13 = True
            if getattr(self, '_home_geom', None) is None and int(self.width()) > 1:
                self._home_geom = (int(self.width()), int(self.height()))
        if self._font_is_above_13px():
            if (getattr(self, '_home_geom', None) is None
                    and getattr(self, '_open_width', None) is None):
                # The width a fresh open starts from, before any
                # short-screen fit; a later bare grow starts there too.
                self._open_width = int(self.width())
            self._mark_font_refit()
            self._relayout_for_font(from_resize=False)
        else:
            self._fit_note()
            self._fit_frame_on_screen()
        refresh = getattr(self, '_refresh_validity', None)
        if callable(refresh):
            refresh()
        self._hook_screen_signals()
        self._screen_key = self._current_screen_key()

    def _fit_frame_on_screen(self) -> None:
        # A 13 px open (and a live snap back to home) keeps its
        # constructor / Qt default width (640 for the combo and pattern
        # dialogs) as home. When that frame does not fit
        # availableGeometry (533 wide), move and narrow it like a
        # relayout does; home is unchanged, so a roomy screen opens
        # exactly as before (#4361 UXC r839_ pre-existing MED).
        if getattr(self, '_fitting_frame', False):
            return
        screen = self.screen()
        if screen is None or not self.isVisible():
            return
        available = screen.availableGeometry()
        if available.contains(self.frameGeometry()):
            return
        self._fitting_frame = True
        try:
            self._fit_frame_on_screen_body()
        finally:
            self._fitting_frame = False

    def _fit_frame_on_screen_body(self) -> None:
        max_w = self._max_available_width()
        if int(self.width()) > max_w:
            root = self.layout()
            if root is not None:
                root.setSizeConstraint(QLayout.SizeConstraint.SetNoConstraint)
            self.setMinimumWidth(0)
            try:
                self.resize(max_w, max(int(self.height()), 1))
            finally:
                if root is not None:
                    root.setSizeConstraint(
                        QLayout.SizeConstraint.SetMinimumSize)
            # A screen fit, not a user width: a later live grow on a
            # roomier screen starts from home again (#4371 UI r879_ MED).
            self._fit_narrowed = True
            # The narrower note may wrap to more lines.
            self._fit_note()
        self._keep_frame_on_screen()

    def _hook_screen_signals(self) -> None:
        # A bare screen change (another monitor, or availableGeometry
        # growing 533→1000 with no font pass) refits the open dialog
        # the same as a live pass would (#4375 UXC FU: it stayed 529).
        handle = self.windowHandle()
        if handle is None:
            return
        if not getattr(self, '_screen_hooked', False):
            self._screen_hooked = True
            handle.screenChanged.connect(self._on_screen_changed)
        self._hook_available_geometry(handle.screen())

    def _hook_available_geometry(self, screen) -> None:
        old = getattr(self, '_geometry_screen', None)
        if screen is old:
            return
        if old is not None:
            try:
                old.availableGeometryChanged.disconnect(
                    self._on_available_geometry)
            except (TypeError, RuntimeError):
                pass
        self._geometry_screen = screen
        if screen is not None:
            screen.availableGeometryChanged.connect(
                self._on_available_geometry)

    def _on_screen_changed(self, screen) -> None:
        if sip.isdeleted(self):
            return
        self._hook_available_geometry(screen)
        self._refit_for_screen()

    def _on_available_geometry(self, *_args) -> None:
        if sip.isdeleted(self):
            return
        self._refit_for_screen()

    def _current_screen_key(self):
        screen = self.screen()
        if screen is None:
            return None
        available = screen.availableGeometry()
        return (screen.name(), int(available.x()), int(available.y()),
                int(available.width()), int(available.height()))

    def _refit_for_screen(self) -> None:
        if (not self.isVisible() or self._internal_resize()
                or getattr(self, '_font_refitting', False)):
            return
        # A repeated signal for the same screen and the same
        # availableGeometry is not a change: at 26 px each one re-ran
        # the wrapped relayout and the height bounced (#4380 UXC MED).
        key = self._current_screen_key()
        if key is not None and key == getattr(self, '_screen_key', None):
            return
        self._screen_key = key
        if self._font_is_above_13px():
            # A wrapped short-screen pass capped the width; the
            # relayout re-applies that cap only if it still wraps.
            self.setMaximumWidth(16777215)
            self._mark_font_refit()
            self._relayout_for_font(from_resize=False)
            return
        self._relayouting = True
        try:
            self._unnarrow_for_grow()
        finally:
            self._relayouting = False
        self._fit_note()
        self._fit_frame_on_screen()

    def _unnarrow_for_grow(self) -> None:
        # Live 13→26 after availableGeometry grew (533→1000): a fresh
        # 26 px open starts from the 13 px home (640), so start there
        # too, capped by the current screen, instead of the 529 fit.
        if (getattr(self, '_home_geom', None) is None
                and self._font_is_above_13px()
                and not int(getattr(self, '_user_width', 0) or 0)):
            # Opened above 13 px: no 13 px home, and the short-screen
            # fit is not recorded as narrowed. Start from the width a
            # fresh open starts from, capped (#4380 UXC LOW: 529 vs 640).
            start = int(getattr(self, '_open_width', 0) or 0)
            target = min(start, self._max_available_width())
            if int(self.width()) < target:
                self.resize(target, max(int(self.height()), 1))
            return
        if not getattr(self, '_fit_narrowed', False):
            return
        user = int(getattr(self, '_user_width', 0) or 0)
        if user > 0:
            # A user width the short screen cut (resize(800) on 533)
            # comes back as far as the roomier screen allows, the same
            # min(user, cap) a fresh fit would give (#4375 UXC LOW).
            target = min(user, self._max_available_width())
            if int(self.width()) < target:
                self.resize(target, max(int(self.height()), 1))
            if target >= user:
                self._fit_narrowed = False
            return
        home = getattr(self, '_home_geom', None)
        if home is None or int(home[0]) <= 1:
            return
        target = min(int(home[0]), self._max_available_width())
        if int(self.width()) < target:
            self.resize(target, max(int(self.height()), 1))
        if target >= int(home[0]):
            self._fit_narrowed = False

    def _take_first_home(self) -> None:
        if sip.isdeleted(self):
            return
        self._first_home_posted = False
        if (not self.isVisible() or self._font_is_above_13px()
                or getattr(self, '_home_geom', None) is not None):
            return
        user = int(getattr(self, '_user_width', 0) or 0)
        self._relayouting = True
        try:
            self._resize_like_fresh_open()
        finally:
            self._relayouting = False
        self._fit_note()
        # The home is a fresh 13 px open; a width the user set above
        # 13 px is kept, not cleared (#4418 UI MEDIUM-1).
        self._home_geom = (int(self.width()), int(self.height()))
        self._shown_at_13 = True
        if user > 0:
            self._relayouting = True
            try:
                self.resize(min(user, self._max_available_width()),
                            max(int(self.height()), 1))
            finally:
                self._relayouting = False
            self._fit_note()
        self._user_width = user or None

    def _resize_like_fresh_open(self) -> None:
        """Opened above 13 px: size as a fresh 13 px open would.

        A fresh open is the constructor's resize() (or none) grown to
        the layout minimum; adjustSize() takes the preferred size
        instead (Helix 333 / Mounting Boss 389 / Replace Face 319 vs
        fresh 420 / 420 / 291 at box 96).
        """
        root = self.layout()
        if root is not None:
            root.invalidate()
            root.activate()
        floor = self.minimumSizeHint()
        request = getattr(self, '_open_request', None)
        if request:
            width = max(int(request[0]), int(floor.width()))
            height = max(int(request[1]), int(floor.height()))
        else:
            width, height = int(floor.width()), int(floor.height())
        self.resize(max(width, 1), max(height, 1))

    def _snap_width_to_home(self) -> None:
        # Live 13→26→13 must restore the fresh 13 px width. A stale
        # 26 px layout minimum (Linear 440 vs home 376) is not a user
        # resize; only _user_width from resize() / a real drag holds.
        home = getattr(self, '_home_geom', None)
        user = int(getattr(self, '_user_width', 0) or 0)
        if user > 0:
            # A user width holds too: a stale 26 px minimum must not
            # leave it wider (Clear Datum 190 came back 214, #4424 FU b).
            home_w = min(user, self._max_available_width())
            if int(self.width()) <= home_w:
                return
            root = self.layout()
            if root is not None:
                root.invalidate()
                root.activate()
            # A real 13 px floor above the user width holds (no
            # 190 <-> 194 ping-pong with the layout).
            home_w = max(home_w, int(self.minimumSizeHint().width()))
            if int(self.width()) <= home_w:
                return
            home = (home_w, int(home[1]) if home is not None else 1)
        if home is None or int(home[0]) <= 1:
            return
        # Snap to the home capped by the screen: once the short-screen
        # fit is not recorded as a user width, an uncapped snap would
        # undo it (529 <-> 640, #4371 UI r879_ MED).
        home_w = min(int(home[0]), self._max_available_width())
        if int(self.width()) == home_w:
            return
        root = self.layout()
        if root is not None:
            root.setSizeConstraint(QLayout.SizeConstraint.SetNoConstraint)
        self.setMinimumWidth(0)
        self._snapping_home = True
        try:
            self.resize(home_w, max(int(self.height()), int(home[1]), 1))
        finally:
            self._snapping_home = False
            if root is not None:
                root.setSizeConstraint(
                    QLayout.SizeConstraint.SetMinimumSize)

    def _mark_font_refit(self) -> None:
        # FontChange / StyleChange / setFont grow the dialog. Qt then
        # posts a spontaneous resizeEvent that is not a user drag.
        # Hold the guard through posted layout events (re-arm after
        # each relayout; an explicit resize() from user code clears
        # it so resize(280) still records).
        self._font_refitting = True
        gen = int(getattr(self, '_font_refit_gen', 0)) + 1
        self._font_refit_gen = gen
        QTimer.singleShot(0, lambda g=gen: self._clear_font_refit(g))

    def _clear_font_refit(self, gen: int) -> None:
        try:
            if sip.isdeleted(self):
                return
        except RuntimeError:
            return
        if int(getattr(self, '_font_refit_gen', 0)) != gen:
            return
        if (getattr(self, '_relayouting', False)
                or getattr(self, '_fitting', False)
                or getattr(self, '_filling_scroll', False)
                or getattr(self, '_applying_layout_height', False)
                or getattr(self, '_keeping_frame', False)
                or getattr(self, '_restyling', False)
                or getattr(self, '_snapping_home', False)):
            QTimer.singleShot(0, lambda g=gen: self._clear_font_refit(g))
            return
        self._font_refitting = False

    def _internal_resize(self) -> bool:
        # Relayout, note fit, scroll fill, layout-height apply, and
        # keep-frame resize the dialog themselves; none of those
        # widths is the user's request. FontChange/refit is a separate
        # guard on resizeEvent so an explicit resize(280) still records.
        return bool(getattr(self, '_relayouting', False)
                    or getattr(self, '_fitting', False)
                    or getattr(self, '_filling_scroll', False)
                    or getattr(self, '_applying_layout_height', False)
                    or getattr(self, '_keeping_frame', False)
                    or getattr(self, '_snapping_home', False)
                    or getattr(self, '_fitting_frame', False))

    def resize(self, *args) -> None:
        # Remember the width a caller asked for. Under the unwrapped
        # SetMinimumSize floor Qt clamps resize(280) up to that floor
        # (Inside Mate / Linear / Circular were 349 / 508 / 406 at
        # 14 pt on eabbf3e9), and the resizeEvent would record the
        # clamp as the user's width. The request holds for every
        # resizeEvent this call delivers (the clamp and the stale
        # clamp event after a nested relayout). A hidden dialog gets
        # its event on show; that event consumes it.
        outer = not self._internal_resize()
        if outer:
            self._font_refitting = False
            size = args[0] if len(args) == 1 else None
            width = size.width() if size is not None else args[0]
            self._requested_width = int(width)
            self._in_user_resize = True
        try:
            super().resize(*args)
        finally:
            if outer:
                self._in_user_resize = False
                if self.isVisible():
                    self._requested_width = None

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        refitting = bool(getattr(self, '_font_refitting', False))
        if not self._internal_resize() and not refitting:
            # Default-open and the dialog's own fits are not a user
            # width. Recording them made r1's scroll-body hook treat
            # Linear's 508 px floor as a shrink request (MW 14 pt /
            # DPI 144 / box: 508×464 vs main 531×490). Keep the
            # request from resize() or a spontaneous (user-drag) event
            # outside a FontChange/refit.
            requested = getattr(self, '_requested_width', None)
            spontaneous = bool(event is not None and event.spontaneous())
            if requested is not None:
                width = int(self.width())
                if 0 < int(requested) < width:
                    width = int(requested)
                self._user_width = width
                if not getattr(self, '_in_user_resize', False):
                    self._requested_width = None
            elif spontaneous:
                self._user_width = int(self.width())
        if self._font_is_above_13px() and self.isVisible():
            # FontChange already relayouts from_resize=False. A posted
            # resizeEvent during that cascade must not take the
            # from_resize path (MW 13→26→13 stuck at 440×368).
            if not refitting:
                self._relayout_for_font(from_resize=True)
        elif not getattr(self, '_relayouting', False):
            # Nested _fit_note during the 26→13 shrink re-floors the
            # note from a stale heightForWidth (Linear 640×350 vs 332).
            self._fit_note()
            if refitting:
                self._snap_width_to_home()

    @staticmethod
    def _invalidate_wrapped_label_metrics(widget) -> None:
        """Drop a cached heightForWidth so a live font change remeasures.

        QLabel.heightForWidth never reports below minimumHeight, and a
        wrap computed at 26 px can stick after the return to 13 px
        (Linear Pattern ``_total``: hfw 140 vs bounds 70).
        """
        if widget is None:
            return
        try:
            widget.setMinimumHeight(0)
        except RuntimeError:
            return
        if not isinstance(widget, QLabel) or not widget.wordWrap():
            try:
                widget.updateGeometry()
            except RuntimeError:
                return
            return
        text = widget.text()
        try:
            widget.setWordWrap(False)
            widget.setText('')
            widget.updateGeometry()
            widget.setWordWrap(True)
            widget.setText(text)
            widget.updateGeometry()
        except RuntimeError:
            return

    def _invalidate_wrapping_labels(self) -> None:
        if getattr(self, '_invalidating_wrap', False):
            return
        self._invalidating_wrap = True
        try:
            for widget in self.findChildren(QLabel):
                if widget.wordWrap():
                    self._invalidate_wrapped_label_metrics(widget)
            root = self.layout()
            if root is not None:
                root.invalidate()
            for form in self.findChildren(QFormLayout):
                form.invalidate()
        finally:
            self._invalidating_wrap = False

    def _wrapped_text_height(self, widget, width: int) -> int:
        # Honor heightForWidth the way main's note_needed_height does:
        # max(QLabel.heightForWidth(w), boundingRect height). Do not
        # wrap-toggle here: that drops a genuine extra line on a fresh
        # 13 px open (Circular Pattern 314x72 → 314x54). Stale 26 px
        # hfw is dropped on StyleChange/FontChange instead.
        span = max(int(width), 1)
        flags = int(Qt.TextFlag.TextWordWrap | Qt.AlignmentFlag.AlignLeft
                    | Qt.AlignmentFlag.AlignTop)
        metrics = QFontMetrics(widget.font())
        bounds = metrics.boundingRect(0, 0, span, 10000, flags, widget.text())
        # QLabel.heightForWidth never reports below the label's own
        # minimumHeight, so a floor set at a narrower width would feed
        # itself forever (26 px open: Total 140 vs 70, note 245 vs 140).
        # Measure with the floor dropped, then put it back.
        floor = int(widget.minimumHeight())
        if floor:
            widget.setMinimumHeight(0)
        try:
            hfw = int(widget.heightForWidth(span) or 0)
        finally:
            if floor:
                widget.setMinimumHeight(floor)
        bounds_h = int(bounds.height())
        return max(hfw, bounds_h, 0)

    def _settle_scroll_layout(self) -> None:
        # Root first, then a scrolled body and the scroll range, so a
        # note that just grew has resized the body before a scroll.
        if self.layout() is not None:
            self.layout().activate()
        scroll = getattr(self, '_body_scroll', None)
        body = getattr(self, '_body', None)
        if scroll is None or body is None:
            return
        QApplication.sendEvent(scroll, QEvent(QEvent.Type.LayoutRequest))
        if body.layout() is not None:
            body.layout().activate()

    def note_needed_height(self, width: int | None = None) -> int:
        note = self._note
        span = max(int(width if width is not None else self._content_span()), 1)
        return self._wrapped_text_height(note, span)

    def _install_total_height_guard(self) -> None:
        # ComponentLinearPatternDialog._fit_total uses max(hfw, bounds).
        # Re-measure after invalidating the hfw cache so a 26→13 return
        # cannot keep the large-font wrap; then re-fill a scroll body.
        if getattr(self, '_total_height_guard', False):
            return
        if not callable(getattr(self, '_fit_total', None)):
            return
        self._total_height_guard = True

        def _fit_total(dialog=self):
            total = getattr(dialog, '_total', None)
            if total is None or getattr(dialog, '_fitting_total', False):
                return
            dialog._fitting_total = True
            try:
                for _ in range(4):
                    if dialog.layout() is not None:
                        dialog.layout().activate()
                    span = int(total.width())
                    if span <= 1:
                        break
                    needed = dialog._wrapped_text_height(total, span)
                    if int(total.minimumHeight()) == needed:
                        break
                    total.setMinimumHeight(needed)
                    dialog._apply_layout_height()
                # Do not re-fill here: Linear.resizeEvent → _fit_total
                # after _fill_scrolled_frame. The scroll floor is kept
                # only by max(height, floor) in _apply_layout_height.
            finally:
                dialog._fitting_total = False

        self._fit_total = _fit_total

    def _install_checkbox_wrap_guard(self) -> None:
        # Clear Tolerance elides "Every tolerance on this face" on every
        # note fit. Above 13 px wrap the full label instead so the
        # checkbox never ellipsizes at the wrapped width.
        orig = getattr(self, '_elide_combo_and_checkbox', None)
        if not callable(orig) or getattr(self, '_checkbox_wrap_guard', False):
            return
        self._checkbox_wrap_guard = True

        def _elide(dialog=self, orig=orig):
            orig()
            if dialog._font_is_above_13px():
                dialog._restore_checkbox_text()

        self._elide_combo_and_checkbox = _elide

    def _restore_checkbox_text(self) -> None:
        for box in self.findChildren(QCheckBox):
            full = box.accessibleName() or ''
            if not full:
                continue
            span = max(1, int(box.width()) - 28)
            metrics = QFontMetrics(box.font())
            box.setMinimumHeight(0)
            if metrics.horizontalAdvance(full) <= span:
                box.setText(full)
            else:
                words = full.split()
                lines, cur = [], ''
                for word in words:
                    trial = word if not cur else f'{cur} {word}'
                    if metrics.horizontalAdvance(trial) <= span or not cur:
                        cur = trial
                    else:
                        lines.append(cur)
                        cur = word
                if cur:
                    lines.append(cur)
                box.setText('\n'.join(lines) if lines else full)
            box.setMinimumHeight(int(box.sizeHint().height()))

    def _content_span(self) -> int:
        layout = self.layout()
        if layout is not None and layout.contentsRect().width() > 0:
            span = int(layout.contentsRect().width())
        else:
            margins = layout.contentsMargins() if layout is not None else None
            pad = (margins.left() + margins.right()) if margins is not None else 20
            span = max(1, int(self.width()) - pad)
        scroll = getattr(self, '_note_scroll', None)
        if scroll is not None:
            span -= int(scroll.frameWidth()) * 2
        return max(1, span)

    def _inner_note_width(self) -> int:
        scroll = getattr(self, '_note_scroll', None)
        if scroll is not None:
            view = scroll.viewport()
            if view is not None and view.width() > 1:
                return int(view.width())
        note = getattr(self, '_note', None)
        if note is not None and note.width() > 1:
            return int(note.width())
        return self._content_span()

    def _available_client_size(self) -> tuple[int, int]:
        screen = self.screen()
        if screen is None:
            return 16777215, 16777215
        available = screen.availableGeometry()
        frame = self.frameGeometry()
        chrome_w = max(0, int(frame.width()) - int(self.width()))
        chrome_h = max(0, int(frame.height()) - int(self.height()))
        return (max(1, int(available.width()) - chrome_w),
                max(1, int(available.height()) - chrome_h))

    def _scrolled_frame_min_height(self) -> int:
        # QScrollArea's layout minimum ignores widget setMinimumHeight.
        # After _fill_scrolled_frame, keep the dialog at least as tall
        # as the scroller floor plus the button box.
        scroll = getattr(self, '_body_scroll', None)
        if scroll is None:
            return 0
        buttons = self._button_box()
        root = self.layout()
        pad_h = 0
        if root is not None:
            margins = root.contentsMargins()
            pad_h = (int(margins.top()) + int(margins.bottom())
                     + int(root.spacing()))
        btn_h = int(buttons.sizeHint().height()) if buttons is not None else 0
        return int(scroll.minimumHeight()) + btn_h + pad_h

    def _apply_layout_height(self) -> None:
        layout = self.layout()
        if layout is None or getattr(self, '_applying_layout_height', False):
            return
        self._applying_layout_height = True
        try:
            self._apply_layout_height_body()
        finally:
            self._applying_layout_height = False

    def _apply_layout_height_body(self) -> None:
        layout = self.layout()
        if layout is None:
            return
        floor = self._scrolled_frame_min_height()
        # Measure from 0 the way main does. The scroll floor is applied
        # only via max(height, floor); setting minimumHeight(floor)
        # first made a revert of that max() a no-op (dialog stayed tall).
        self.setMinimumHeight(0)
        layout.invalidate()
        layout.activate()
        width = max(int(self.width()), 1)
        height = int(layout.totalMinimumSize().height())
        note = getattr(self, '_note', None)
        if note is not None and note.text() and layout.hasHeightForWidth():
            height = max(height, int(layout.heightForWidth(width)))
        height = max(height, floor)
        if floor:
            _max_w, max_h = self._available_client_size()
            height = min(height, max_h)
        self.setMinimumHeight(height if floor else 0)
        if int(self.height()) != height:
            if not self.isVisible() and not hasattr(self, '_open_request'):
                # The base sized this dialog before its first show; it
                # has no constructor resize() to repeat.
                self._open_request = None
            self.resize(width, height)

    def _fit_note(self) -> None:
        if not _QT or getattr(self, '_fitting', False) or getattr(self, '_note', None) is None:
            return
        self._fitting = True
        try:
            note = self._note
            scroll = getattr(self, '_note_scroll', None)
            needed = 0
            if getattr(self, '_clearing_large_font', False):
                # Drop a 26 px wrap cache after the return to 13 px.
                # Stay armed until the next grow so a later _fit_note
                # cannot re-floor from the stale heightForWidth.
                self._invalidate_wrapped_label_metrics(note)
            if note.text():
                note.setMaximumHeight(16777215)
                if scroll is not None:
                    scroll.setMaximumHeight(16777215)
                    scroll.setVerticalScrollBarPolicy(
                        Qt.ScrollBarPolicy.ScrollBarAsNeeded)
                for _ in range(4):
                    if self.layout() is not None:
                        self.layout().activate()
                    needed = self.note_needed_height(self._inner_note_width())
                    note.setMinimumHeight(needed)
                    if scroll is not None:
                        scroll.setMinimumHeight(needed)
                    self._apply_layout_height()
            else:
                note.setMinimumHeight(0)
                note.setMaximumHeight(0)
                if scroll is not None:
                    scroll.setMinimumHeight(0)
                    scroll.setMaximumHeight(0)
                self._apply_layout_height()
        finally:
            self._fitting = False
            if getattr(self, '_body_scroll', None) is not None:
                max_w, max_h = self._available_client_size()
                self._fill_scrolled_frame(max_w, max_h)
            elif (self.isVisible()
                    and not getattr(self, '_relayouting', False)
                    and getattr(self, '_note_scroll', None) is None
                    and int(getattr(self, '_user_width', 0) or 0) > 0):
                # After a real user width (resize(280) or a drag), a
                # parked note can exceed availableGeometry. Do not cap
                # a default-open or live font-grow overflow: that fill
                # stretched Linear to 531×531 (main 531×490) and left
                # a 768 px floor after 13→26→13.
                max_w, max_h = self._available_client_size()
                frame = self.frameGeometry()
                screen = self.screen()
                avail_h = (int(screen.availableGeometry().height())
                           if screen is not None else max_h)
                if (int(self.height()) > max_h
                        or int(frame.height()) > avail_h):
                    self._keep_frame_on_screen()
            if (self.isVisible()
                    and getattr(self, '_body_scroll', None) is None
                    and not getattr(self, '_relayouting', False)
                    and not self._font_is_above_13px()):
                # A 13 px note that grows (a refusal) must not push the
                # frame past availableGeometry (UXC r839_ #4361 MED).
                self._fit_frame_on_screen()

    def _sync_dialog_height(self) -> None:
        self._apply_layout_height()

    def _paint_refusal_ink(self) -> None:
        if getattr(self, '_note', None) is None:
            return
        self._refusal_hex = refusal_ink(self).name()
        self._note.setStyleSheet(f'color: {self._refusal_hex}; font-weight: 600;')

    def _note_is_neutral(self) -> bool:
        return bool(getattr(self, '_note_informational', False)
                    or getattr(self, '_note_prompt', False))

    def _awaiting_choice(self) -> bool:
        """True while a shown, enabled pick-list has nothing chosen."""
        for combo in self.findChildren(QComboBox):
            try:
                if (combo.currentIndex() < 0 and not combo.isEditable()
                        and combo.isEnabled() and not combo.isHidden()):
                    return True
            except RuntimeError:
                continue
        return False

    def _seed_choice_placeholders(self) -> None:
        """An unset pick-list says 'Pick one…' (the row label names it).

        Paint-only on ElidedComboBox: QComboBox.setPlaceholderText adds
        the text to sizeHint (Inside Mate combo 114→209 px, the 13 px
        layout pin), so the base never calls it.
        """
        for combo in self.findChildren(ElidedComboBox):
            try:
                if combo.isEditable() or combo.placeholderText():
                    continue
                if not getattr(combo, '_choice_prompt', ''):
                    combo._choice_prompt = choice_placeholder(combo)
                    if combo.currentIndex() < 0:
                        combo.update()
            except RuntimeError:
                continue

    def _paint_note(self) -> None:
        if getattr(self, '_note', None) is None:
            return
        if self._note_is_neutral():
            sub = theme_colors()['subtext']
            self._note.setStyleSheet(f'color: {sub}; font-weight: 400;')
            return
        self._paint_refusal_ink()

    def _copyable(self, text: str) -> str:
        """Drop invisible wrap points so tooltip / ``_error`` stay copyable."""
        from kenforma.ui._copyable_text import copyable_text
        return copyable_text(text)

    def set_status(self, text: str, *, informational: bool = False) -> None:
        display = text or ''
        plain = self._copyable(display)
        self._note_informational = bool(informational) and bool(display)
        self._seed_choice_placeholders()
        self._note_prompt = (
            not informational and bool(display) and self._awaiting_choice())
        self._error = '' if informational else plain
        if display:
            self._note_live = True
        if getattr(self, '_note', None) is None:
            return
        self._note.setText(display)
        self._note.setToolTip(plain)
        self._note.setAccessibleDescription(plain)
        self._paint_note()
        self._fit_note()
        self._sync_dialog_height()
        self._show_note_in_scroll(display)

    def _show_note_in_scroll(self, display: str) -> None:
        # A scrolled body (screen too short) can leave a new note below
        # the viewport, and the focus hook only follows focus. Show the
        # focused field (and its label) first, then the changed note, so
        # both are in view when they fit and the note wins when not.
        scroll = getattr(self, '_body_scroll', None)
        body = getattr(self, '_body', None)
        note = self._note
        if (scroll is None or body is None or not display
                or not body.isAncestorOf(note)
                or display == getattr(self, '_note_shown_text', None)):
            self._note_shown_text = display
            return
        self._note_shown_text = display
        # The note may just have grown (a longer refusal): size the body
        # and the scroll range first, or the jump uses the old range and
        # clips the remedy line.
        self._settle_scroll_layout()
        self._ensure_focused_visible()
        scroll.ensureWidgetVisible(note, 8, 8)

    def _selection(self):
        return None

    def _apply(self, selection):
        raise NotImplementedError

    def commit(self) -> bool:
        edit = self._apply(self._selection())
        if isinstance(edit, Refusal):
            self.set_status(str(edit))
            return False
        self._last_edit, self._committed = edit, True
        self.set_status(getattr(edit, 'summary', '') or '')
        return True

    def accept(self) -> None:
        if self.commit():
            super().accept()

    def reject(self) -> None:
        self._committed, self._last_edit = False, None
        super().reject()

    def sizeHint(self):  # noqa: N802
        base = super().sizeHint()
        if not self._font_is_above_13px():
            return base
        layout = self.layout()
        extra_h = int(layout.totalMinimumSize().height()) if layout is not None else 0
        extra_w = int(layout.totalMinimumSize().width()) if layout is not None else 0
        extra_w = max(extra_w, self._wrapped_item_need())
        return QSize(max(int(base.width()), extra_w),
                     max(int(base.height()), extra_h))

    def minimumSizeHint(self):  # noqa: N802
        base = super().minimumSizeHint()
        if not self._font_is_above_13px():
            return base
        layout = self.layout()
        extra_h = int(layout.totalMinimumSize().height()) if layout is not None else 0
        return QSize(int(base.width()), max(int(base.height()), extra_h))

    def _app_sheet_pins_official_13px(self) -> bool:
        app = QApplication.instance()
        sheet = app.styleSheet() if app is not None else ''
        return 'font-size: 13px' in sheet

    def _font_is_above_13px(self, font=None) -> bool:
        probe = font if font is not None else (
            getattr(self, '_chrome_font', None) or self.font())
        px = probe.pixelSize()
        if px > 0:
            return px > 13
        if probe.pointSize() > 0:
            return QFontInfo(probe).pixelSize() > 13
        return self.fontInfo().pixelSize() > 13

    def _remember_form_wrap(self) -> None:
        if getattr(self, '_form_wrap_home', None) is not None:
            return
        self._form_wrap_home = [
            (form, form.rowWrapPolicy()) for form in self.findChildren(QFormLayout)]

    def _restore_form_wrap(self) -> None:
        for form, policy in getattr(self, '_form_wrap_home', ()) or ():
            try:
                form.setRowWrapPolicy(policy)
            except RuntimeError:
                continue

    def _contents_width(self) -> int:
        layout = self.layout()
        if layout is not None and layout.contentsRect().width() > 0:
            return int(layout.contentsRect().width())
        pad = 20
        if layout is not None:
            margins = layout.contentsMargins()
            pad = margins.left() + margins.right()
        return max(1, int(self.width()) - pad)

    def _needed_unwrapped_width(self, form) -> int:
        spacing = form.horizontalSpacing()
        if spacing < 0:
            spacing = int(form.style().pixelMetric(
                QStyle.PixelMetric.PM_LayoutHorizontalSpacing, None, self))
        needed = 0
        for row in range(form.rowCount()):
            label_item = form.itemAt(row, QFormLayout.ItemRole.LabelRole)
            field_item = form.itemAt(row, QFormLayout.ItemRole.FieldRole)
            label_w = 0
            if label_item is not None:
                widget = label_item.widget()
                label_w = int(widget.sizeHint().width()) if widget is not None else (
                    int(label_item.minimumSize().width()))
            field_w = 0
            field = field_item.widget() if field_item is not None else None
            if isinstance(field, ElidedComboBox):
                field_w = field._closed_width_for_current_text()
            elif field is not None:
                field_w = int(field.sizeHint().width())
            needed = max(needed, label_w + spacing + field_w)
        margins = form.contentsMargins()
        return needed + int(margins.left()) + int(margins.right())

    def _dialog_pad(self) -> int:
        layout = self.layout()
        if layout is None:
            return 20
        margins = layout.contentsMargins()
        return int(margins.left()) + int(margins.right())

    def _max_available_width(self) -> int:
        screen = self.screen()
        if screen is None:
            return 16777215
        available = screen.availableGeometry()
        frame = self.frameGeometry()
        chrome = max(0, int(frame.width()) - int(self.width()))
        return max(1, int(available.width()) - chrome)

    def _prefer_unwrapped_width(self) -> None:
        # Natural setFont / StyleChange: grow to the side-by-side
        # width when it fits on screen. Wrap only when that width
        # cannot fit, or when a later resize (280) shrinks us.
        keep = QFormLayout.RowWrapPolicy.DontWrapRows
        needed = 0
        for form in self.findChildren(QFormLayout):
            needed = max(needed, self._needed_unwrapped_width(form))
        needed += self._dialog_pad()
        max_w = self._max_available_width()
        if needed <= max_w:
            for form in self.findChildren(QFormLayout):
                form.setRowWrapPolicy(keep)
            if needed > int(self.width()):
                self.resize(needed, max(int(self.height()), 1))
            return
        for form in self.findChildren(QFormLayout):
            form.setRowWrapPolicy(QFormLayout.RowWrapPolicy.WrapAllRows)
        if int(self.width()) > max_w:
            self.resize(max_w, max(int(self.height()), 1))

    def _wrapped_item_need(self) -> int:
        pad = self._dialog_pad()
        home_w = 0
        home = getattr(self, '_home_geom', None)
        if home is not None:
            home_w = int(home[0])
        req = int(getattr(self, '_user_width', 0) or self.width() or 0)
        # Grow a 280 px wrap to the current item when that item is
        # near the requested width ("Box.top — Flatness 0.05"). A
        # later resize(280) of a long probe string keeps 280 and
        # elides (l19 LONG_TWO_FACE, l21 instance names).
        limit = max(req, 1) + 96
        inner = 0
        for combo in self.findChildren(QComboBox):
            closed = getattr(combo, '_closed_width_for_current_text', None)
            if callable(closed):
                item_w = int(closed())
            else:
                item_w = int(combo.sizeHint().width())
            if (item_w + pad > limit) or (home_w and item_w + pad > home_w):
                continue
            inner = max(inner, item_w)
        for box in self.findChildren(QCheckBox):
            full = (box.accessibleName() or box.text() or '').replace('\n', ' ')
            if full:
                box_w = int(QFontMetrics(box.font()).horizontalAdvance(full)) + 28
                if (box_w + pad > limit) or (home_w and box_w + pad > home_w):
                    continue
                inner = max(inner, box_w)
        need = inner + pad if inner else 0
        layout = self.layout()
        if layout is not None:
            need = max(need, int(layout.totalMinimumSize().width()))
        return need

    def _apply_wrapped_width(self) -> None:
        # After WrapAllRows, honor max(requested, wrapped minimum)
        # so the current combo item never elides. The unwrapped
        # SetMinimumSize floor must not bounce Linear/Inside back
        # out to 471.
        req = int(getattr(self, '_user_width', 0) or self.width())
        need = self._wrapped_item_need()
        target = max(req, need, 1)
        max_w = self._max_available_width()
        if target > max_w:
            target = max_w
        self.setMinimumWidth(0)
        self.setMaximumWidth(max_w)
        if int(self.width()) != target:
            self.resize(target, max(int(self.height()), 1))

    def _sync_form_wrap(self) -> None:
        # One policy for the whole form: WrapAllRows when side-by-side
        # cannot show the current items, else DontWrapRows. A few px of
        # hysteresis stops a 1 px flip.
        hysteresis = 8
        available = self._contents_width()
        wrap = QFormLayout.RowWrapPolicy.WrapAllRows
        keep = QFormLayout.RowWrapPolicy.DontWrapRows
        for form in self.findChildren(QFormLayout):
            needed = self._needed_unwrapped_width(form)
            current = form.rowWrapPolicy()
            if current == wrap:
                if needed + hysteresis < available:
                    form.setRowWrapPolicy(keep)
            elif needed > available:
                form.setRowWrapPolicy(wrap)

    def _clear_wrapped_row_floors(self) -> None:
        for widget, min_h, max_h, wrapped in getattr(self, '_row_floors', ()):
            try:
                widget.setMinimumHeight(min_h)
                widget.setMaximumHeight(max_h)
                if wrapped is not None:
                    widget.setWordWrap(wrapped)
            except RuntimeError:
                continue
        self._row_floors = []

    def _fit_wrapped_rows(self) -> None:
        self._clear_wrapped_row_floors()
        floors = []
        wrapped = QFormLayout.RowWrapPolicy.WrapAllRows
        for form in self.findChildren(QFormLayout):
            if form.rowWrapPolicy() != wrapped:
                continue
            span = max(1, int(form.contentsRect().width()) or self._contents_width())
            for row in range(form.rowCount()):
                label_item = form.itemAt(row, QFormLayout.ItemRole.LabelRole)
                field_item = form.itemAt(row, QFormLayout.ItemRole.FieldRole)
                label = label_item.widget() if label_item is not None else None
                field = field_item.widget() if field_item is not None else None
                if isinstance(label, QLabel):
                    was_wrap = label.wordWrap()
                    floors.append((label, int(label.minimumHeight()),
                                   int(label.maximumHeight()), was_wrap))
                    label.setWordWrap(True)
                    hfw = int(label.heightForWidth(span) or 0)
                    if hfw <= 0:
                        hfw = int(label.sizeHint().height())
                    # Floor only, no max lock: QFormLayout lays a
                    # wrapped label out at its own width, where hfw can
                    # exceed hfw(span) (#4225 UXC F3 clipped U/V).
                    label.setMinimumHeight(hfw)
                if isinstance(field, (QComboBox, QLineEdit, QCheckBox)):
                    floors.append((field, int(field.minimumHeight()),
                                   int(field.maximumHeight()), None))
                    hint_h = int(field.sizeHint().height())
                    field.setMinimumHeight(max(int(field.minimumHeight()), hint_h))
        for widget in self.findChildren(QWidget):
            if isinstance(widget, (QComboBox, QLineEdit, QCheckBox)):
                hint_h = int(widget.sizeHint().height())
                if int(widget.minimumHeight()) < hint_h:
                    floors.append((widget, int(widget.minimumHeight()),
                                   int(widget.maximumHeight()), None))
                    widget.setMinimumHeight(hint_h)
        self._row_floors = floors

    def _grow_height_for_wrap(self) -> None:
        layout = self.layout()
        if layout is None:
            return
        layout.invalidate()
        layout.activate()
        width = max(int(self.width()), 1)
        height = int(layout.totalMinimumSize().height())
        if layout.hasHeightForWidth():
            height = max(height, int(layout.heightForWidth(width)))
        hint = int(layout.sizeHint().height())
        height = max(height, hint)
        if height > int(self.height()):
            self.resize(width, height)

    def _relayout_for_font(self, *, from_resize: bool = False) -> None:
        if getattr(self, '_relayouting', False) or getattr(self, '_fitting', False):
            return
        if getattr(self, '_keeping_frame', False) or getattr(
                self, '_filling_scroll', False):
            return
        if getattr(self, '_restyling', False):
            return
        self._relayouting = True
        try:
            above = self._font_is_above_13px()
            if not above:
                # Opened above 13 px and never laid out at 13: the first
                # shrink re-fits like a fresh 13 px open even when no
                # live grow ran (the open itself was the 26 px fit).
                first_13 = (getattr(self, '_home_geom', None) is None
                            and not getattr(self, '_shown_at_13', False)
                            and self.isVisible())
                if getattr(self, '_grew_for_font', False) or first_13:
                    self._clear_wrapped_row_floors()
                    self._unscroll_body()
                    self._restore_form_wrap()
                    for widget in self.findChildren(QWidget):
                        if isinstance(widget, (QComboBox, QLineEdit, QCheckBox, QLabel)):
                            widget.setMinimumWidth(0)
                            widget.setMinimumHeight(0)
                            widget.setMaximumHeight(16777215)
                            if isinstance(widget, QLabel) and widget.wordWrap():
                                self._invalidate_wrapped_label_metrics(widget)
                            widget.updateGeometry()
                    root = self.layout()
                    if root is not None:
                        # SetMinimumSize here honored a stale 26 px
                        # combo minimumSizeHint and clamped resize(home)
                        # (Linear 376→440). Refit is not a user size.
                        root.setSizeConstraint(
                            QLayout.SizeConstraint.SetNoConstraint)
                        root.invalidate()
                        root.activate()
                    for form in self.findChildren(QFormLayout):
                        form.invalidate()
                    self.setMinimumWidth(0)
                    self.setMinimumHeight(0)
                    self.setMaximumWidth(16777215)
                    self.setMaximumHeight(16777215)
                    home = getattr(self, '_home_geom', None)
                    user = int(getattr(self, '_user_width', 0) or 0)
                    if home is not None and home[0] > 1 and home[1] > 1:
                        # A user width (resize() or a drag, at any font
                        # size) holds over the 13 px home (#4418 UI
                        # MEDIUM-1); the layout floor and screen still cap.
                        self.resize(user if user > 0 else home[0], home[1])
                    else:
                        self._resize_like_fresh_open()
                    if root is not None:
                        # Height-fit after the home width needs the
                        # 13 px minimum again; leaving NoConstraint
                        # collapsed Linear to 376×46 at DPI 120/144.
                        root.setSizeConstraint(
                            QLayout.SizeConstraint.SetMinimumSize)
                        root.invalidate()
                        root.activate()
                    fit = getattr(self, '_fit_total', None)
                    if callable(fit):
                        fit()
                    ok = getattr(self, '_ok', None)
                    cancel = getattr(self, '_cancel', None)
                    if ok is not None:
                        ok.setDefault(True)
                    if cancel is not None:
                        cancel.setDefault(False)
                        if cancel.hasFocus():
                            cancel.clearFocus()
                    focused = self.focusWidget()
                    if focused is not None and focused is not ok:
                        focused.clearFocus()
                    self._grew_for_font = False
                    self._clearing_large_font = True
                self._fit_note()
                self._snap_width_to_home()
                # A home wider than availableGeometry (640 vs 533) is
                # narrowed again, the same as a fresh open (live == fresh).
                self._fit_frame_on_screen()
                if first_13 and not getattr(self, '_first_home_posted', False):
                    # The StyleChange that starts a 26→13 return lands
                    # before every child has its 13 px font, so the
                    # layout minimum here can still be stale (Mounting
                    # Boss 431 vs 420). Take the 13 px home one event
                    # turn later, before a subclass's deferred refit.
                    self._first_home_posted = True
                    QTimer.singleShot(0, self._take_first_home)
                return
            if (getattr(self, '_home_geom', None) is None
                    and getattr(self, '_shown_at_13', False)):
                self._home_geom = (int(self.width()), int(self.height()))
            self._grew_for_font = True
            self._clearing_large_font = False
            root = self.layout()
            if root is not None:
                root.setSizeConstraint(QLayout.SizeConstraint.SetNoConstraint)
            self.setMinimumWidth(0)
            if from_resize:
                self._sync_form_wrap()
            else:
                self._unnarrow_for_grow()
                self._prefer_unwrapped_width()
            wrapped = any(
                form.rowWrapPolicy() == QFormLayout.RowWrapPolicy.WrapAllRows
                for form in self.findChildren(QFormLayout))
            if root is not None:
                root.setSizeConstraint(
                    QLayout.SizeConstraint.SetNoConstraint if wrapped
                    else QLayout.SizeConstraint.SetMinimumSize)
                root.invalidate()
                root.activate()
            self._fit_wrapped_rows()
            if wrapped:
                self._restore_checkbox_text()
                self._apply_wrapped_width()
            else:
                self.setMaximumWidth(16777215)
            self._grow_height_for_wrap()
            self._fit_note()
            if wrapped:
                self._restore_checkbox_text()
                # Re-apply after note/total height fit so a transient
                # wrapped layout minimum (Linear 362 at 14 pt / box 96)
                # does not stick once _wrapped_item_need has settled.
                self._apply_wrapped_width()
            self._keep_frame_on_screen()
        finally:
            self._relayouting = False
            if getattr(self, '_font_refitting', False):
                self._mark_font_refit()

    def _keep_frame_on_screen(self) -> None:
        if getattr(self, '_keeping_frame', False):
            return
        screen = self.screen()
        if screen is None or not self.isVisible():
            return
        self._keeping_frame = True
        try:
            self._keep_frame_on_screen_body()
        finally:
            self._keeping_frame = False

    def _keep_frame_on_screen_body(self) -> None:
        available = self.screen().availableGeometry()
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
            frame = self.frameGeometry()
        max_w, max_h = self._available_client_size()
        new_w, new_h = int(self.width()), int(self.height())
        if new_w > max_w:
            new_w = max_w
        if new_h > max_h:
            new_h = max_h
        if (new_w, new_h) != (int(self.width()), int(self.height())):
            root = self.layout()
            if root is not None:
                root.setSizeConstraint(QLayout.SizeConstraint.SetNoConstraint)
            self.setMinimumWidth(0)
            floor = self._scrolled_frame_min_height()
            self.setMinimumHeight(floor)
            self.resize(new_w, new_h)
            frame = self.frameGeometry()
            chrome_h = max(0, frame.height() - self.height())
            max_h = max(1, available.height() - chrome_h)
        layout = self.layout()
        needed = int(self.minimumSizeHint().height())
        if layout is not None:
            needed = max(needed, int(layout.totalMinimumSize().height()))
        # Scroll only when the grown frame still does not fit the
        # screen; otherwise grow (already done) and stay un-scrolled.
        if needed > max_h or getattr(self, '_body_scroll', None) is not None:
            self._scroll_body()
            self._fill_scrolled_frame(max_w, max_h)

    def _button_box(self):
        box = getattr(self, '_buttons', None)
        if box is not None:
            return box
        found = self.findChildren(QDialogButtonBox)
        return found[0] if found else None

    def _scroll_body(self) -> None:
        if getattr(self, '_body_scroll', None) is not None:
            return
        # Reparenting the fields into the scroll area moves focus off
        # them. A live font change that reaches here from a nested
        # resizeEvent, before changeEvent stashed the hold, lost the
        # field's focus (MountingBoss At U, ~1 in 10 at 26 px / DPI 144).
        held = self._held_focus()
        buttons = self._button_box()
        root = self.layout()
        if buttons is None or root is None:
            return
        body = QWidget(self)
        body.setObjectName((self.objectName() or 'clearDialog') + 'Body')
        body_layout = QVBoxLayout(body)
        body_layout.setContentsMargins(0, 0, 0, 0)
        body_layout.setSpacing(root.spacing())
        packed = []
        while root.count():
            packed.append(root.takeAt(0))
        for item in packed:
            widget = item.widget()
            if widget is not None:
                # Drop the old item first: while it lives, the widget's
                # new item is not registered and its heightForWidth cache
                # stays at the old wrap (note 245 vs 140 after a re-fit).
                sip.delete(item)
            if widget is buttons:
                continue
            if widget is not None:
                body_layout.addWidget(widget)
            else:
                child = item.layout()
                if child is not None:
                    body_layout.addLayout(child)
        scroll = QScrollArea(self)
        scroll.setObjectName((self.objectName() or 'clearDialog') + 'BodyScroll')
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QScrollArea.Shape.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        scroll.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        scroll.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        scroll.setMinimumHeight(0)
        scroll.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        scroll.setWidget(body)
        root.addWidget(scroll, 1)
        root.addWidget(buttons)
        # A child added to a shown dialog is shown only by a queued
        # call; until then the root layout skips it and every label in
        # the body keeps its old narrow width, so a fit in the same
        # pass wraps at that width (26px open: Total 140 vs 70).
        if self.isVisible():
            scroll.show()
        self._body_scroll = scroll
        self._body = body
        # A new scroll area has shown no note yet: the same text set
        # again (#4261 FU-3, recorded while unscrolled) must scroll.
        self._note_shown_text = None
        self._hook_focus_scroll()
        self._restore_focus(held)

    def _unscroll_body(self) -> None:
        scroll = getattr(self, '_body_scroll', None)
        if scroll is None:
            return
        root = self.layout()
        body = getattr(self, '_body', None)
        buttons = self._button_box()
        if root is None or body is None:
            return
        body_layout = body.layout()
        while root.count():
            root.takeAt(0)
        packed = []
        if body_layout is not None:
            while body_layout.count():
                packed.append(body_layout.takeAt(0))
        for item in packed:
            widget = item.widget()
            if widget is not None:
                sip.delete(item)      # same stale-item rule as _scroll_body
                widget.setParent(self)
                widget.setMaximumHeight(16777215)
                widget.updateGeometry()
                root.addWidget(widget)
            else:
                child = item.layout()
                if child is not None:
                    root.addLayout(child)
        if buttons is not None:
            buttons.setParent(self)
            root.addWidget(buttons)
        scroll.setWidget(None)
        scroll.hide()
        body.hide()
        body.setParent(None)
        scroll.setParent(None)
        scroll.deleteLater()
        body.deleteLater()
        self._body_scroll = None
        self._body = None
        self._drop_focus_hook()
        self.setMaximumHeight(16777215)
        root.setSizeConstraint(QLayout.SizeConstraint.SetMinimumSize)

    def _hook_focus_scroll(self) -> None:
        if getattr(self, '_focus_hooked', False):
            return
        app = QApplication.instance()
        if app is None:
            return
        app.focusChanged.connect(self._on_focus_changed)
        self._focus_hooked = True
        self.destroyed.connect(self._drop_focus_hook)

    def closeEvent(self, event) -> None:  # noqa: N802
        self._drop_focus_hook()
        super().closeEvent(event)

    def _drop_focus_hook(self, *_a) -> None:
        if not getattr(self, '_focus_hooked', False):
            return
        self._focus_hooked = False
        app = QApplication.instance()
        if app is not None:
            try:
                app.focusChanged.disconnect(self._on_focus_changed)
            except (TypeError, RuntimeError):
                pass

    def _on_focus_changed(self, _old, new) -> None:
        try:
            if sip.isdeleted(self) or not self.isVisible():
                return
            self._ensure_focused_visible(new)
        except RuntimeError:
            return

    def _ensure_focused_visible(self, widget=None) -> None:
        scroll = getattr(self, '_body_scroll', None)
        body = getattr(self, '_body', None)
        if scroll is None or body is None:
            return
        target = widget if widget is not None else self.focusWidget()
        if target is None or not body.isAncestorOf(target):
            return
        scroll.ensureWidgetVisible(target, 8, 8)
        # Keep the row label in view too (#4225 UXC F1: a fresh 26 px
        # open scrolled the Face label to y=-25 to show the combo).
        for form in body.findChildren(QFormLayout):
            label = form.labelForField(target)
            if isinstance(label, QWidget) and label.isVisible():
                scroll.ensureWidgetVisible(label, 8, 8)
                break

    def _fill_scrolled_frame(self, max_w: int, max_h: int) -> None:
        # After the body moves into a scroller the layout would shrink
        # to the button box plus a sliver of viewport. Fill leftover
        # availableGeometry so the viewport is at least the tallest row.
        if getattr(self, '_filling_scroll', False):
            return
        self._filling_scroll = True
        try:
            self._fill_scrolled_frame_body(max_w, max_h)
        finally:
            self._filling_scroll = False

    def _fill_scrolled_frame_body(self, max_w: int, max_h: int) -> None:
        scroll = getattr(self, '_body_scroll', None)
        body = getattr(self, '_body', None)
        buttons = self._button_box()
        root = self.layout()
        if scroll is None or body is None or root is None:
            return
        margins = root.contentsMargins()
        pad_h = int(margins.top()) + int(margins.bottom()) + int(root.spacing())
        pad_w = int(margins.left()) + int(margins.right())
        btn_h = int(buttons.sizeHint().height()) if buttons is not None else 0
        btn_w = int(buttons.sizeHint().width()) if buttons is not None else 0
        body_hint = body.sizeHint()
        tallest = 1
        for widget in body.findChildren(QWidget):
            if isinstance(widget, (QComboBox, QLineEdit, QCheckBox, QLabel)):
                tallest = max(tallest, int(widget.sizeHint().height()),
                              int(widget.minimumHeight()), int(widget.height()))
        content_h = int(body_hint.height()) + btn_h + pad_h
        content_w = max(int(body_hint.width()) + pad_w, btn_w + pad_w,
                        int(self.width()))
        requested = int(getattr(self, '_user_width', 0) or 0)
        if requested > 0:
            # At 14 pt / DPI 144 (533) Linear enters the body-scroll
            # path; body sizeHint was 303 and overwrote a 280 request.
            content_w = max(requested, int(self._wrapped_item_need() or 0), 1)
        focused = self.focusWidget()
        focus_h = 0
        if focused is not None and body.isAncestorOf(focused):
            focus_h = int(max(focused.sizeHint().height(),
                              focused.minimumHeight(), focused.height()))
        need_vp = tallest + (focus_h if focus_h and focus_h != tallest else 0)
        new_h = min(max(content_h, need_vp + btn_h + pad_h), max_h)
        new_w = min(content_w, max_w)
        leftover = max(1, new_h - btn_h - pad_h)
        if leftover < need_vp:
            new_h = min(max_h, need_vp + btn_h + pad_h)
            leftover = max(1, new_h - btn_h - pad_h)
        scroll.setMinimumHeight(max(need_vp, leftover, 1))
        root.setSizeConstraint(QLayout.SizeConstraint.SetNoConstraint)
        self.setMinimumWidth(0)
        self.setMaximumWidth(max_w)
        self.setMaximumHeight(max_h)
        if int(self.width()) != new_w:
            self.resize(new_w, max(int(self.height()), 1))
        # Height comes from _apply_layout_height so max(layout, floor)
        # is the only thing that keeps a filled scroller tall. Setting
        # minimumHeight(new_h) here made a revert of that max() a no-op.
        self._apply_layout_height()
        root.activate()
        self._ensure_focused_visible()


class ComboClearDialog(ClearDialogBase):
    """Combo-only clear form for later clear/snap commands.

    ``note_fn(selection)`` returning a plain string is a refusal: the
    note paints in :func:`refusal_ink` at weight 600 and OK is
    disabled. Return a :class:`ClearNote` with ``informational=True``
    (or a ``(text, True)`` tuple) for secondary-ink text at normal
    weight that does not disable OK.

    ``info_fn(selection)`` is the same informational path as a
    separate callback (default ``None``, so today's callers are
    unchanged). A refusal from ``note_fn`` / ``valid_fn`` wins.
    """

    def __init__(self, parent=None, *, window, object_name, title, fields,
                 note_fn, apply_fn, ok_tooltip, valid_fn=None,
                 extra_widgets=(), extra_fn=None, scroll_note=False,
                 info_fn=None):
        super().__init__(parent)
        self._window, self._fields = window, tuple(fields)
        self._note_fn, self._apply_fn, self._valid_fn = note_fn, apply_fn, valid_fn
        self._info_fn = info_fn
        self.setObjectName(object_name)
        self.setWindowTitle(title)
        root, form = self._root_layout(), QFormLayout()
        form.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.ExpandingFieldsGrow)
        self._combos = []
        for i, field in enumerate(self._fields):
            combo = ElidedComboBox()
            combo.setAccessibleName(field.accessible_name)
            combo.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
            label = QLabel('&' + field.label)
            label.setBuddy(combo)
            form.addRow(label, combo)
            combo.currentIndexChanged.connect(lambda *_a, idx=i: self._refill_from(idx + 1))
            self._combos.append(combo)
        root.addLayout(form)
        extras = list(extra_widgets)
        if extra_fn is not None:
            more = extra_fn(self)
            if more is None:
                more = ()
            elif not isinstance(more, (list, tuple)):
                more = (more,)
            extras.extend(more)
        for widget in extras:
            root.addWidget(widget)
        self._install_note(
            root, name=object_name + 'Note', accessible=title + ' status',
            scroll=scroll_note, selectable=scroll_note)
        self._install_buttons(root, ok_tooltip=ok_tooltip)
        self._refill_from(0)
        self._remember_empty_min_height()
        self._apply_chrome()

    def _refusal_text(self, selection) -> str:
        text, informational = self._note_kind(selection)
        if informational:
            return ''
        return text

    def _note_kind(self, selection) -> tuple[str, bool]:
        raw = self._note_fn(selection) if self._note_fn else None
        text, informational = split_clear_note(raw)
        if text and not informational:
            return text, False
        if self._valid_fn is not None:
            valid = self._valid_fn(selection) or ''
            if valid:
                return str(valid), False
        if text and informational:
            return text, True
        if self._info_fn is not None:
            info_text, _flag = split_clear_note(self._info_fn(selection))
            if info_text:
                return info_text, True
        return '', False

    def _refill_from(self, start: int) -> None:
        for i in range(start, len(self._combos)):
            combo = self._combos[i]
            combo.blockSignals(True)
            combo.clear()
            for label, value in self._fields[i].rows_fn(tuple(c.currentData() for c in self._combos[:i])):
                combo.addItem(label, value)
            if combo.count() > 0:
                combo.setCurrentIndex(0)
            combo.blockSignals(False)
        selection = self._selection()
        text, informational = self._note_kind(selection)
        self.set_status(text, informational=informational)
        if getattr(self, '_ok', None) is not None:
            self._ok.setEnabled(
                all(c.count() > 0 for c in self._combos)
                and (not text or informational))

    def _selection(self):
        return tuple(c.currentData() for c in self._combos)

    def _apply(self, selection):
        return self._apply_fn(self._window, selection)


def dialog_parent(window):
    if not _QT:
        return None
    from PyQt6.QtWidgets import QWidget
    return window if isinstance(window, QWidget) else None


def open_clear_dialog(window, dialog, *, disabled_reason, exec_dialog=True):
    """Show ``disabled_reason`` on the window status, else ``exec`` the form."""
    if disabled_reason:
        show = getattr(getattr(window, '_statusbar', None), 'show_error', None)
        if callable(show):
            show(disabled_reason)
        return None
    if exec_dialog and _QT:
        dialog.exec()
    return dialog


__all__ = (
    'ClearDialogBase', 'ClearNote', 'ComboClearDialog', 'ComboField',
    'ElidedComboBox', 'choice_placeholder', 'dialog_parent',
    'open_clear_dialog', 'refusal_ink', 'split_clear_note', 'theme_colors',
)
