"""
kenforma.ui.product_replace_components_dialog
=============================================
Ctrl+K Replace Components… form on :class:`ClearDialogBase`.

Component (named instances), With part (relative path + Browse), All
instances, and the mates that re-attach by face name (five rows, then
scroll). Live preflight rebuilds the edited assembly so OK stays off
with a plain reason until it builds and the mates settle. The note sits
in a scroll area so OK / Cancel stay on screen. OK is the only write
(one undo step); Cancel / Esc write nothing.
"""

from __future__ import annotations

from pathlib import Path

from PyQt6.QtCore import QSize, Qt
from PyQt6.QtGui import QColor, QFontMetrics, QFontMetricsF, QPalette
from PyQt6.QtWidgets import (
    QApplication, QCheckBox, QComboBox, QFileDialog, QFormLayout, QLabel,
    QLineEdit, QListWidget, QListWidgetItem, QPushButton, QSizePolicy, QStyle,
)

from kenforma.ui.picking import Refusal
from kenforma.ui.product_clear_dialog_base import (
    ClearDialogBase, ElidedComboBox, dialog_parent, open_clear_dialog,
    theme_colors,
)
from kenforma.ui.product_replace_components import (
    KEYWORDS,
    NEED_PATH,
    OBJECT_NAME,
    OK_TOOLTIP,
    TITLE,
    apply_replace_components_to_window,
    current_assembly,
    current_source,
    instance_rows,
    mate_line,
    mates_for,
    preflight_replace as _model_preflight,
    ready_note,
    replace_components_disabled_reason,
    seed_component,
    validate_replace,
)


BROWSE_TITLE = 'Choose a part'
PART_FILTER = 'Parts (*.kenforma)'
PATH_SAMPLE = 'lib/thin_plate.kenforma'
COMPONENT_SAMPLE = 'bolt_12 \u2014 plate.kenforma'
MATE_ROWS = 5
NO_MATE_ROW = 'No mates'
MIN_WIDTH_13PX = 420


def preflight_replace(source, spec, folder, file_path=None) -> str:
    """Dialog-module seam so tests can count live kernel checks."""
    return _model_preflight(source, spec, folder, file_path)


class _PathEdit(QLineEdit):
    """Sized for PATH_SAMPLE so the typical value paints in full."""

    def sizeHint(self) -> QSize:
        hint = super().sizeHint()
        need = int(QFontMetricsF(self.font()).horizontalAdvance(PATH_SAMPLE)) + 16
        return QSize(max(int(hint.width()), need), int(hint.height()))

    def minimumSizeHint(self) -> QSize:
        # Width follows the viewport floor, not PATH_SAMPLE, so a 533
        # body scroller never grows a sideways bar.
        return QSize(64, int(self.sizeHint().height()))


class _MateList(QListWidget):
    """Five complete rows, then a vertical bar. No sideways bar."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        self.setSelectionMode(QListWidget.SelectionMode.NoSelection)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.setTextElideMode(Qt.TextElideMode.ElideRight)
        self.setUniformItemSizes(True)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)

    def _row_h(self) -> int:
        if self.count():
            r = self.visualItemRect(self.item(0))
            if r.height() > 0:
                return int(r.height())
            h = int(self.sizeHintForRow(0) or 0)
            if h > 0:
                return h
        metrics = self.fontMetrics()
        return int(metrics.lineSpacing()) + 8

    def _height_for(self, n: int) -> int:
        n = max(int(n), 1)
        frame = int(self.frameWidth()) * 2
        # Viewport must be strictly taller than the last fully shown
        # row's QRect.bottom() (top + height - 1).
        return self._row_h() * n + frame + 2

    def sizeHint(self) -> QSize:
        n = min(max(self.count(), 1), MATE_ROWS)
        return QSize(super().sizeHint().width(), self._height_for(n))

    def minimumSizeHint(self) -> QSize:
        return QSize(64, self._height_for(1))

    def sync_height(self) -> None:
        n = min(max(self.count(), 1), MATE_ROWS)
        self.doItemsLayout()
        h = self._height_for(n)
        self.setFixedHeight(h)
        self.doItemsLayout()
        h = self._height_for(n)
        self.setFixedHeight(h)
        self.updateGeometry()


class ReplaceComponentsDialog(ClearDialogBase):
    """Point one component, or every instance of its part, at another file."""

    def __init__(self, parent=None, *, window):
        super().__init__(parent)
        self._window = window
        self._filling = False
        self._check_cache: dict = {}
        self.setObjectName(OBJECT_NAME)
        self.setWindowTitle(TITLE)
        root, form = self._root_layout(), QFormLayout()
        form.setFieldGrowthPolicy(
            QFormLayout.FieldGrowthPolicy.ExpandingFieldsGrow)
        form.setRowWrapPolicy(QFormLayout.RowWrapPolicy.DontWrapRows)
        form.setVerticalSpacing(4)

        self._component = ElidedComboBox()
        self._component.setAccessibleName('Component')
        self._component.setSizePolicy(
            QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        for label, name in instance_rows(window):
            self._component.addItem(label, name)
        self._add_row(form, '&Component', self._component)

        self._path = _PathEdit()
        self._path.setAccessibleName('With part')
        self._path.setSizePolicy(
            QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self._add_row(form, '&With part', self._path)
        self._browse = QPushButton('&Browse\u2026')
        self._browse.setAccessibleName('Browse')
        self._browse.setAutoDefault(False)
        self._browse.setDefault(False)
        form.addRow(self._browse)

        self._all = QCheckBox('&All instances')
        self._all.setAccessibleName('All instances')
        self._every = self._all
        form.addRow(self._all)

        self._mates = _MateList()
        self._mates.setAccessibleName('Mates')
        self._add_row(form, '&Mates', self._mates)

        root.addLayout(form)
        self._form = form
        self._install_note(
            root, name=OBJECT_NAME + 'Note',
            accessible=TITLE.rstrip('\u2026') + ' status',
            scroll=True, selectable=True)
        self._note.setTextFormat(Qt.TextFormat.PlainText)
        self._install_buttons(root, ok_tooltip=OK_TOOLTIP)
        for button in (self._ok, self._cancel):
            button.setText(button.text().replace('&', ''))

        seed = seed_component(window)
        index = self._component.findData(seed)
        self._filling = True
        try:
            self._component.setCurrentIndex(index if index >= 0 else 0)
            self._fill_mates()
        finally:
            self._filling = False
        self._component.currentIndexChanged.connect(self._component_changed)
        self._path.textChanged.connect(self._path_changed)
        self._all.toggled.connect(self._refresh_validity)
        self._browse.clicked.connect(self._browse_clicked)
        self._remember_empty_min_height()
        self._apply_chrome()
        self._floor_value_cells()
        self._refresh_validity()
        hint = self.sizeHint()
        self._relayouting = True
        try:
            self.resize(self._typical_width(), max(1, int(hint.height())))
        finally:
            self._relayouting = False

    def _add_row(self, form, text: str, field) -> None:
        label = QLabel(text)
        label.setBuddy(field)
        label.setWordWrap(False)
        label.setSizePolicy(QSizePolicy.Policy.Minimum, QSizePolicy.Policy.Fixed)
        form.addRow(label, field)

    def _floor_value_cells(self) -> None:
        app = QApplication.instance()
        pal = self.palette()
        if app is not None:
            for widget in (self._component, self._path, self._all,
                           self._browse, self._mates):
                widget.setFont(app.font())
        colors = theme_colors()
        ink = QPalette(pal)
        for role in (QPalette.ColorRole.Window, QPalette.ColorRole.Button,
                     QPalette.ColorRole.Base):
            ink.setColor(role, QColor(colors['bg']))
        for role in (QPalette.ColorRole.WindowText, QPalette.ColorRole.ButtonText,
                     QPalette.ColorRole.Text):
            ink.setColor(role, QColor(colors['text']))
        self._all.setPalette(ink)
        self._all.setAutoFillBackground(True)
        self._all.setStyleSheet(
            f"QCheckBox {{ color: {colors['text']}; background: {colors['bg']}; }}")
        self._browse.setPalette(ink)
        self._browse.setAutoFillBackground(True)
        self._browse.setStyleSheet(
            f"QPushButton {{ color: {colors['text']}; background: {colors['bg']}; "
            f"border: none; padding: 2px 8px; }}")
        self._component.setStyleSheet(
            f"QComboBox {{ border: none; background-color: {colors['surface']}; "
            f"color: {colors['text']}; padding: 1px 6px; }}"
            f"QComboBox::drop-down {{ border: none; width: 14px; "
            f"background: {colors['surface']}; }}"
            f"QComboBox::down-arrow {{ width: 0; height: 0; }}")
        self._path.setFrame(False)
        self._path.setStyleSheet(
            f"QLineEdit {{ border: none; background-color: {colors['surface']}; "
            f"color: {colors['text']}; padding: 1px 4px; }}")
        combo_need = int(QFontMetricsF(self._component.font()).horizontalAdvance(
            COMPONENT_SAMPLE)) + self._component._frame_pad() + 2
        path_need = int(QFontMetricsF(self._path.font()).horizontalAdvance(
            PATH_SAMPLE)) + 16
        all_need = int(QFontMetricsF(self._all.font()).horizontalAdvance(
            'All instances')) + 32
        room = self._viewport_field_room()
        if room is not None:
            combo_need = min(combo_need, room)
            path_need = min(path_need, room)
            all_need = min(all_need, room)
            for widget in (self._component, self._path, self._all, self._browse,
                           self._mates):
                widget.setMaximumWidth(room)
        else:
            for widget in (self._component, self._path, self._all, self._browse,
                           self._mates):
                widget.setMaximumWidth(16777215)
        self._component.setMinimumWidth(max(64, combo_need))
        self._path.setMinimumWidth(max(64, path_need))
        self._all.setMinimumWidth(max(64, all_need))
        self._mates.sync_height()
        self._floor_fields_to_viewport()

    def _viewport_bar_width(self) -> int:
        scroll = getattr(self, '_body_scroll', None)
        if scroll is None:
            return 0
        bar = scroll.verticalScrollBar()
        if bar is None:
            return 0
        return max(int(bar.sizeHint().width()), int(bar.width() or 0))

    def _viewport_field_room(self):
        scroll = getattr(self, '_body_scroll', None)
        if scroll is None:
            return None
        vp = scroll.viewport()
        span = int(vp.width()) if vp is not None else 0
        if span <= 1:
            span = int(scroll.width()) - int(scroll.frameWidth()) * 2
        bar = scroll.verticalScrollBar()
        bar_w = 0
        if bar is not None and (not bar.isVisible() or int(bar.maximum()) == 0):
            # Viewport already excludes a visible bar. Reserve one when
            # the bar is about to appear so a field never sits under it.
            bar_w = self._viewport_bar_width()
        return max(64, span - bar_w)

    def _floor_fields_to_viewport(self) -> None:
        scroll = getattr(self, '_body_scroll', None)
        if scroll is None:
            return
        vp = scroll.viewport()
        if vp is None:
            return
        room = self._viewport_field_room()
        if room is not None:
            for widget in self._body_fields():
                if int(widget.minimumWidth()) > room:
                    widget.setMinimumWidth(room)
                widget.setMaximumWidth(room)
        body = getattr(self, '_body', None)
        if body is not None and int(vp.width()) > 1:
            body.setMaximumWidth(int(vp.width()))
        if self.layout() is not None:
            self.layout().activate()
        if int(vp.width()) <= 1:
            return
        vp_right = vp.mapTo(self, vp.rect().topRight()).x()
        for widget in self._body_fields():
            right = widget.mapTo(self, widget.rect().topRight()).x()
            if right > vp_right:
                new_w = max(64, int(widget.width()) - (right - vp_right))
                if int(widget.minimumWidth()) > new_w:
                    widget.setMinimumWidth(new_w)
                widget.setMaximumWidth(new_w)
        if self.layout() is not None:
            self.layout().activate()

    def _typical_width(self) -> int:
        """Layout-independent width that shows the typical field values.

        Uses the pre-show combo frame pad (25), not the laid-out
        width-minus-field difference — that tracks the current width
        and would chase itself on resize. Extra 10 px is the wrap
        chrome that otherwise left the edit field 8 px short (422 vs
        432 at 26 px).
        """
        combo = self._component
        sample = combo.currentText() or COMPONENT_SAMPLE
        # +2 is glyph bearing so elidedText(field) keeps the last px
        # (26 px DejaVu: advance 374.25 vs int field 374).
        combo_need = (int(QFontMetricsF(combo.font()).horizontalAdvance(sample))
                      + 2 + 25 + self._dialog_pad() + 10)
        path_need = (int(QFontMetricsF(self._path.font()).horizontalAdvance(
            self._path.text() or PATH_SAMPLE)) + 16 + self._dialog_pad() + 10)
        return max(MIN_WIDTH_13PX, combo_need, path_need)

    def _field_shortfall(self) -> int:
        extra = 0
        combo = self._component
        field = combo._edit_field_width()
        need = QFontMetricsF(combo.font()).horizontalAdvance(
            combo.currentText() or COMPONENT_SAMPLE)
        if field > 0 and need > field:
            extra = max(extra, int(need - field) + 2)
        path = self._path
        if int(path.width()) > 1:
            margins = path.textMargins()
            room = (path.contentsRect().width() - margins.left()
                    - margins.right() - 4)
            pneed = QFontMetricsF(path.font()).horizontalAdvance(
                path.text() or PATH_SAMPLE)
            if pneed > room:
                extra = max(extra, int(pneed - room) + 2)
        return extra

    def _apply_typical_width(self) -> None:
        cap = self._max_available_width()
        target = self._typical_width()
        if cap > 1:
            target = min(target, cap)
        wrapped = any(
            form.rowWrapPolicy() == QFormLayout.RowWrapPolicy.WrapAllRows
            for form in self.findChildren(QFormLayout))
        if not wrapped:
            target = max(target, int(self.width()))
        for _ in range(4):
            if int(self.width()) != target:
                for widget in self._body_fields():
                    widget.setMaximumWidth(16777215)
                body = getattr(self, '_body', None)
                if body is not None:
                    body.setMaximumWidth(16777215)
                self.resize(target, max(int(self.height()), 1))
            if self.layout() is not None:
                self.layout().activate()
            self._floor_fields_to_viewport()
            extra = self._field_shortfall()
            if extra <= 0:
                return
            grown = int(self.width()) + extra
            if cap > 1:
                grown = min(grown, cap)
            if grown <= int(self.width()):
                return
            target = grown

    def _finish_value_cells(self) -> None:
        self._floor_fields_to_viewport()

    def _apply_wrapped_width(self) -> None:
        held = bool(getattr(self, '_relayouting', False))
        self._relayouting = True
        try:
            super()._apply_wrapped_width()
        finally:
            self._relayouting = held

    def _apply_chrome(self) -> None:
        super()._apply_chrome()
        self._lock_form_label_widths()
        self._lock_row_heights()
        self._floor_value_cells()
        self._sync_form_wrap()

    def _app_font_is_13px(self) -> bool:
        app = QApplication.instance()
        if app is not None:
            font = app.font()
            px = int(font.pixelSize())
            if px > 0:
                return px <= 13
            pt = int(font.pointSize())
            if pt > 0:
                return pt <= 13
            sheet = app.styleSheet() or ''
            if 'font-size: 13px' in sheet:
                return True
        return not self._font_is_above_13px()

    def _relayout_for_font(self, *, from_resize: bool = False) -> None:
        if getattr(self, '_relayouting', False) or getattr(self, '_fitting', False):
            return
        if getattr(self, '_keeping_frame', False) or getattr(
                self, '_filling_scroll', False):
            return
        if self._app_font_is_13px():
            self._release_note_scroll_cap()
            if getattr(self, '_body_scroll', None) is not None:
                # Super only unscrolls when _grew_for_font is set.
                self._grew_for_font = True
            self._chrome_font = None
        super()._relayout_for_font(from_resize=from_resize)
        if self._app_font_is_13px():
            if getattr(self, '_body_scroll', None) is not None:
                self._unscroll_body()
            self._release_note_scroll_cap()
            self.setMinimumWidth(0)
            for widget in self._body_fields():
                widget.setMaximumWidth(16777215)
                if widget is not self._mates:
                    widget.setMinimumWidth(0)
            self._restore_form_wrap()
            self._lock_form_label_widths()
            self._floor_value_cells()
            self._user_width = 0
            self._requested_width = None
            held = bool(getattr(self, '_relayouting', False))
            self._relayouting = True
            try:
                self._restore_13px_home()
            finally:
                self._relayouting = held
            return
        # Super clears _relayouting in its finally. Hold it across the
        # 26 px width pass so resizeEvent cannot re-enter this method.
        self._relayouting = True
        try:
            self._lock_form_label_widths()
            self._lock_row_heights()
            self._mates.sync_height()
            self._floor_value_cells()
            self.setMinimumWidth(0)
            self.setMaximumWidth(16777215)
            self._unnarrow_for_grow()
            self._prefer_unwrapped_width()
            self._sync_form_wrap()
            self._fit_wrapped_rows()
            wrapped = any(
                form.rowWrapPolicy() == QFormLayout.RowWrapPolicy.WrapAllRows
                for form in self.findChildren(QFormLayout))
            if wrapped:
                self._apply_wrapped_width()
            self._pin_note_hfw()
            if getattr(self, '_body_scroll', None) is not None:
                self._pin_note_above_buttons()
                self._cap_note_and_body()
            else:
                self._cap_note_scroll_above_buttons()
            self._apply_typical_width()
            self._finish_value_cells()
        finally:
            self._relayouting = False

    def _release_note_scroll_cap(self) -> None:
        scroll = getattr(self, '_note_scroll', None)
        note = getattr(self, '_note', None)
        if scroll is not None:
            scroll.setMinimumHeight(0)
            scroll.setMaximumHeight(16777215)
        if note is not None:
            note.setMaximumHeight(16777215)

    def _restore_checkbox_text(self) -> None:
        super()._restore_checkbox_text()
        caption = (self._all.accessibleName() or 'All instances').replace('\n', ' ')
        if self._all.text().replace('&', '').replace('\n', ' ') != caption:
            self._all.setText(caption)

    def _lock_form_label_widths(self) -> None:
        note = getattr(self, '_note', None)
        for label in self.findChildren(QLabel):
            if label is note or not str(label.text() or ''):
                continue
            if label.buddy() is None:
                continue
            # Stacked rows still paint one line. Word-wrap would clip
            # 'Component' to 'Compone' at 26 px / 533.
            label.setWordWrap(False)
            shown = str(label.text() or '').replace('&', '', 1)
            app = QApplication.instance()
            if app is not None:
                label.setFont(app.font())
            label.setPalette(self.palette())
            label.setAutoFillBackground(True)
            metrics = QFontMetrics(label.font())
            advance = int(metrics.horizontalAdvance(shown))
            margins = label.contentsMargins()
            need = advance + int(margins.left()) + int(margins.right())
            label.setMinimumWidth(need)
            label.setMinimumHeight(max(
                int(label.sizeHint().height()), int(metrics.height()) + 4))
            label.setSizePolicy(
                QSizePolicy.Policy.Minimum, QSizePolicy.Policy.Fixed)

    def _lock_row_heights(self) -> None:
        """Keep every form row at its sizeHint; the body scrolls instead."""
        for widget in self._body_fields():
            hint = max(int(widget.sizeHint().height()),
                       int(widget.minimumSizeHint().height()))
            widget.setMinimumHeight(max(int(widget.minimumHeight()), hint))
        note = getattr(self, '_note', None)
        for label in self.findChildren(QLabel):
            if label is note or label.buddy() is None:
                continue
            metrics = QFontMetrics(label.font())
            hint = max(int(label.sizeHint().height()), int(metrics.height()) + 4)
            label.setMinimumHeight(max(int(label.minimumHeight()), hint))
        body = getattr(self, '_body', None)
        if body is not None:
            if body.layout() is not None:
                body.layout().activate()
            body.setMinimumHeight(max(
                int(body.sizeHint().height()),
                int(body.minimumSizeHint().height())))

    def _contents_width(self) -> int:
        scroll = getattr(self, '_body_scroll', None)
        if scroll is not None:
            vp = scroll.viewport()
            if vp is not None and int(vp.width()) > 1:
                return max(1, int(vp.width()) - self._viewport_bar_width())
        form = getattr(self, '_form', None)
        if form is not None and int(form.contentsRect().width()) > 1:
            return int(form.contentsRect().width())
        return super()._contents_width()

    def _needed_unwrapped_width(self, form) -> int:
        spacing = form.horizontalSpacing()
        if spacing < 0:
            spacing = int(form.style().pixelMetric(
                QStyle.PixelMetric.PM_LayoutHorizontalSpacing, None, self))
        needed = super()._needed_unwrapped_width(form)
        extra = 0
        for row in range(form.rowCount()):
            label_item = form.itemAt(row, QFormLayout.ItemRole.LabelRole)
            field_item = form.itemAt(row, QFormLayout.ItemRole.FieldRole)
            label_w = 0
            if label_item is not None and label_item.widget() is not None:
                widget = label_item.widget()
                label_w = max(int(widget.minimumWidth()),
                              int(widget.sizeHint().width()))
            field_w = 0
            field = field_item.widget() if field_item is not None else None
            if isinstance(field, ElidedComboBox):
                field_w = max(int(field.minimumWidth()),
                              field._closed_width_for_current_text())
            elif field is not None:
                field_w = max(int(field.minimumWidth()),
                              int(field.sizeHint().width()))
            extra = max(extra, label_w + spacing + field_w)
        margins = form.contentsMargins()
        extra += int(margins.left()) + int(margins.right())
        return max(needed, extra)

    def _fit_wrapped_rows(self) -> None:
        # Stacked labels stay one line (full caption). Floor field
        # heights to sizeHint so widgetResizable cannot squash them.
        self._clear_wrapped_row_floors()
        self._row_floors = []
        self._lock_form_label_widths()
        self._lock_row_heights()
        for widget in self.findChildren((QComboBox, QLineEdit, QCheckBox)):
            hint_h = int(widget.sizeHint().height())
            widget.setMinimumHeight(max(int(widget.minimumHeight()), hint_h))

    def component(self) -> str:
        return str(self._component.currentData() or '')

    def mate_texts(self) -> tuple:
        return tuple(self._mates.item(i).text()
                     for i in range(self._mates.count()))

    def _body_fields(self) -> tuple:
        return (self._component, self._path, self._all, self._browse,
                self._mates)

    def _folder(self):
        path = getattr(self._window, '_file_path', None)
        if path is None:
            return None
        return Path(path).resolve().parent

    def _fill_mates(self) -> None:
        names = [self.component()]
        spec = None
        if self._all.isChecked():
            spec, _err = self._validate_only()
            if spec is not None:
                names = list(spec.components) or names
        assembly = current_assembly(self._window)
        mates = mates_for(assembly, names)
        self._mates.clear()
        if not mates:
            self._mates.addItem(QListWidgetItem(NO_MATE_ROW))
        else:
            for mate in mates:
                self._mates.addItem(QListWidgetItem(mate_line(mate, names)))
        self._mates.sync_height()

    def _validate_only(self):
        return validate_replace(
            current_source(self._window), current_assembly(self._window),
            self._folder(), self.component(), self._all.isChecked(),
            self._path.text(), getattr(self._window, '_file_path', None))

    def _parsed(self):
        spec, error = self._validate_only()
        if spec is None:
            return None, error or NEED_PATH, False
        if spec not in self._check_cache:
            self._check_cache[spec] = preflight_replace(
                current_source(self._window), spec, self._folder(),
                getattr(self._window, '_file_path', None))
        refusal = self._check_cache[spec]
        if refusal:
            return None, refusal, False
        return spec, ready_note(spec, current_assembly(self._window)), True

    def _component_changed(self, *_a) -> None:
        if getattr(self, '_filling', False):
            return
        self._fill_mates()
        self._refresh_validity()

    def _path_changed(self, *_a) -> None:
        shown = self._path.text()
        self._path.setToolTip(shown)
        self._refresh_validity()

    def _browse_clicked(self) -> None:
        folder = self._folder()
        start = str(folder) if folder is not None else ''
        chosen, _flt = QFileDialog.getOpenFileName(
            self, BROWSE_TITLE, start, PART_FILTER)
        if not chosen:
            return
        if folder is not None:
            try:
                rel = Path(chosen).resolve().relative_to(folder)
                self._path.setText(rel.as_posix())
                return
            except ValueError:
                pass
        self._path.setText(Path(chosen).as_posix())

    def _refresh_validity(self, *_a) -> None:
        frame = self.frameGeometry()
        self._anchored_bottom = (
            frame.y() + frame.height() if self.isVisible() else None)
        try:
            if getattr(self, '_filling', False):
                return
            self._fill_mates()
            spec, note, ok = self._parsed()
            self.set_status(note or '', informational=bool(ok))
            if getattr(self, '_ok', None) is not None:
                self._ok.setEnabled(bool(ok))
            self._keep_bottom_edge()
            self._keep_frame_on_screen()
        finally:
            self._anchored_bottom = None

    def _keep_bottom_edge(self) -> None:
        bottom = getattr(self, '_anchored_bottom', None)
        if bottom is None or not self.isVisible():
            return
        frame = self.frameGeometry()
        dy = bottom - (frame.y() + frame.height())
        if dy:
            self.move(self.x(), self.y() + dy)
        self._keep_frame_on_screen()

    def _scroll_body(self) -> None:
        super()._scroll_body()
        self._pin_note_above_buttons()
        self._lock_row_heights()

    def _unscroll_body(self) -> None:
        self._restore_note_into_body()
        self._release_note_scroll_cap()
        super()._unscroll_body()

    def _fill_scrolled_frame_body(self, max_w: int, max_h: int) -> None:
        self._lock_row_heights()
        self._pin_note_above_buttons()
        super()._fill_scrolled_frame_body(max_w, max_h)
        self._pin_note_above_buttons()
        self._cap_note_and_body()
        self._sync_form_wrap()
        self._finish_value_cells()

    def _keep_frame_on_screen(self) -> None:
        if not getattr(self, '_keeping_frame', False):
            self._lock_row_heights()
        super()._keep_frame_on_screen()
        self._pin_note_hfw()
        if getattr(self, '_body_scroll', None) is not None:
            self._pin_note_above_buttons()
            self._cap_note_and_body()
            self._sync_form_wrap()
        else:
            self._cap_note_scroll_above_buttons()
        self._pin_note_hfw()

    def _sync_dialog_height(self) -> None:
        super()._sync_dialog_height()
        self._pin_note_hfw()

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        if getattr(self, '_pinning_hfw', False):
            return
        self._pinning_hfw = True
        try:
            if (not self._app_font_is_13px()
                    and not getattr(self, '_relayouting', False)):
                self._lock_row_heights()
                self._sync_form_wrap()
                if getattr(self, '_body_scroll', None) is not None:
                    self._pin_note_above_buttons()
                    self._cap_note_and_body()
                else:
                    self._cap_note_scroll_above_buttons()
                self._finish_value_cells()
            self._pin_note_hfw()
        finally:
            self._pinning_hfw = False

    def _fit_note(self) -> None:
        super()._fit_note()
        self._pin_note_hfw()
        if getattr(self, '_body_scroll', None) is not None:
            self._pin_note_above_buttons()
            self._cap_note_and_body()
        elif self._font_is_above_13px():
            self._cap_note_scroll_above_buttons()
        if (self._app_font_is_13px()
                and not getattr(self, '_grew_for_font', False)
                and not getattr(self, '_clearing_large_font', False)
                and int(self.width()) > 1 and int(self.height()) > 1):
            self._home_geom = (int(self.width()), int(self.height()))

    def _apply_layout_height(self) -> None:
        super()._apply_layout_height()
        if getattr(self, '_clearing_large_font', False) or getattr(
                self, '_font_refitting', False):
            self._restore_13px_home()

    def _restore_13px_home(self) -> None:
        if not self._app_font_is_13px():
            return
        if getattr(self, '_body_scroll', None) is not None:
            return
        home = getattr(self, '_home_geom', None)
        if home is None or home[1] <= 1:
            return
        max_w, max_h = self._available_client_size()
        if home[1] > max_h or home[0] > max_w:
            return
        user = int(getattr(self, '_user_width', 0) or 0)
        if getattr(self, '_clearing_large_font', False):
            user = 0
        width = user if user > 0 else home[0]
        if int(self.width()) == width and int(self.height()) == home[1]:
            return
        held = bool(getattr(self, '_relayouting', False))
        self._relayouting = True
        try:
            self.setMinimumWidth(0)
            self.resize(width, home[1])
        finally:
            self._relayouting = held

    def _scrolled_frame_min_height(self) -> int:
        floor = super()._scrolled_frame_min_height()
        if getattr(self, '_body_scroll', None) is None:
            return floor
        extra = 0
        pinned = getattr(self, '_note_scroll', None)
        if pinned is not None and int(pinned.maximumHeight()) != 0:
            extra = max(
                int(pinned.minimumHeight()),
                int(pinned.sizeHint().height()),
                int(pinned.height()) if int(pinned.height()) > 1 else 0)
            root = self.layout()
            extra += int(root.spacing()) if root is not None else 8
        _max_w, max_h = self._available_client_size()
        return min(max(floor + extra, 1), int(max_h))

    def _pin_note_above_buttons(self) -> None:
        """Keep the status note and OK/Cancel on the first screen."""
        scroll = getattr(self, '_body_scroll', None)
        body = getattr(self, '_body', None)
        buttons = self._button_box()
        root = self.layout()
        pinned = getattr(self, '_note_scroll', None)
        if scroll is None or buttons is None or root is None or pinned is None:
            return
        if body is not None and (
                pinned.parent() is body or body.isAncestorOf(pinned)):
            layout = body.layout()
            if layout is not None:
                layout.removeWidget(pinned)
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

    def _restore_note_into_body(self) -> None:
        body = getattr(self, '_body', None)
        pinned = getattr(self, '_note_scroll', None)
        if body is None or pinned is None:
            return
        layout = body.layout()
        if layout is None or body.isAncestorOf(pinned):
            return
        pinned.setParent(body)
        layout.addWidget(pinned)
        pinned.show()

    def _pin_note_hfw(self) -> None:
        """Always floor the note to heightForWidth, including 13 px / 14 pt."""
        note = getattr(self, '_note', None)
        if note is None or not note.text():
            return
        note.setMaximumHeight(16777215)
        if self.layout() is not None:
            self.layout().activate()
        spans = {max(int(self._inner_note_width()), 1)}
        if int(note.width()) > 1:
            spans.add(int(note.width()))
        needed = 0
        for span in spans:
            needed = max(needed, int(self.note_needed_height(span) or 0),
                         int(note.heightForWidth(span) or 0))
        if needed:
            held = bool(getattr(self, '_relayouting', False))
            self._relayouting = True
            try:
                note.setMinimumHeight(needed)
            finally:
                self._relayouting = held

    def set_status(self, text: str, *, informational: bool = False) -> None:
        super().set_status(text, informational=informational)
        self._pin_note_hfw()
        if getattr(self, '_body_scroll', None) is not None:
            self._pin_note_above_buttons()
            self._cap_note_and_body()
        elif self._font_is_above_13px():
            self._cap_note_scroll_above_buttons()
        self._pin_note_hfw()

    def _two_line_note_floor(self) -> int:
        note = getattr(self, '_note', None)
        if note is None:
            return 1
        return max(1, int(note.fontMetrics().lineSpacing()) * 2)

    def _cap_note_scroll_above_buttons(self) -> None:
        """Keep the note scroller out of the button box when the form is not scrolled."""
        if getattr(self, '_capping_note_body', False):
            return
        if getattr(self, '_body_scroll', None) is not None:
            return
        note_scroll = getattr(self, '_note_scroll', None)
        note = getattr(self, '_note', None)
        buttons = self._button_box()
        root = self.layout()
        if note_scroll is None or note is None or buttons is None or root is None:
            return
        if not self.isVisible() or not note.text():
            return
        self._capping_note_body = True
        try:
            self._pin_note_hfw()
            needed = int(self.note_needed_height() or 0)
            two = self._two_line_note_floor()
            _max_w, max_h = self._available_client_size()
            margins = root.contentsMargins()
            pad_h = (int(margins.top()) + int(margins.bottom())
                     + int(root.spacing()) * 2)
            btn_h = max(int(buttons.sizeHint().height()), int(buttons.height()), 1)
            form_h = 0
            for i in range(root.count()):
                item = root.itemAt(i)
                widget = item.widget() if item is not None else None
                layout = item.layout() if item is not None else None
                if widget is note_scroll or widget is buttons:
                    continue
                if widget is not None:
                    form_h += int(widget.sizeHint().height())
                elif layout is not None:
                    form_h += int(layout.sizeHint().height())
            leftover = max(1, int(max_h) - form_h - btn_h - pad_h)
            note_floor = min(needed, two) if needed else 0
            if needed <= leftover:
                note_h = needed
                note_scroll.setMinimumHeight(needed)
                note_scroll.setMaximumHeight(16777215)
            else:
                note_h = max(note_floor, leftover)
                note_scroll.setMinimumHeight(note_h)
                note_scroll.setMaximumHeight(note_h)
            if self.isVisible() and buttons.isVisible():
                root.activate()
                btn_y = int(buttons.mapTo(self, buttons.rect().topLeft()).y())
                top = int(note_scroll.mapTo(self, note_scroll.rect().topLeft()).y())
                gap = int(root.spacing())
                if btn_y > top:
                    cap = max(note_floor or 1, btn_y - top - gap)
                    if int(note_scroll.height()) > cap or int(
                            note_scroll.minimumHeight()) > cap:
                        note_scroll.setMinimumHeight(min(max(note_floor, 1), cap))
                        note_scroll.setMaximumHeight(cap)
        finally:
            self._capping_note_body = False

    def _cap_note_and_body(self) -> None:
        """Body yields first; note scroller floors at min(need, 2 lines)."""
        if getattr(self, '_capping_note_body', False):
            return
        scroll = getattr(self, '_body_scroll', None)
        note_scroll = getattr(self, '_note_scroll', None)
        note = getattr(self, '_note', None)
        buttons = self._button_box()
        root = self.layout()
        if scroll is None or buttons is None or root is None:
            return
        self._capping_note_body = True
        try:
            self._pin_note_hfw()
            needed = 0
            if note is not None and note.text():
                needed = int(self.note_needed_height() or 0)
            two = self._two_line_note_floor()
            _max_w, max_h = self._available_client_size()
            margins = root.contentsMargins()
            pad_h = (int(margins.top()) + int(margins.bottom())
                     + int(root.spacing()) * 2)
            btn_h = max(int(buttons.sizeHint().height()), int(buttons.height()), 1)
            room = max(1, int(max_h) - btn_h - pad_h)
            min_body = 48
            note_floor = min(needed, two) if needed else 0
            if note_scroll is None:
                note_h = 0
            elif needed and needed + min_body <= room:
                note_h = needed
            elif needed:
                note_h = max(note_floor, min(needed, max(1, room - min_body)))
            else:
                note_h = 0
            body_h = max(1, room - note_h)
            scroll.setMinimumHeight(body_h)
            scroll.setMaximumHeight(body_h)
            if note_scroll is not None:
                if note_h:
                    note_scroll.setMinimumHeight(note_h)
                    note_scroll.setMaximumHeight(note_h)
                else:
                    note_scroll.setMinimumHeight(0)
                    note_scroll.setMaximumHeight(0)
            scroll.setHorizontalScrollBarPolicy(
                Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
            body = getattr(self, '_body', None)
            if body is not None:
                body.setMinimumWidth(0)
                self._lock_row_heights()
            root.activate()
            gap = int(root.spacing())
            if self.isVisible() and buttons.isVisible():
                btn_y = int(buttons.mapTo(self, buttons.rect().topLeft()).y())
                if note_scroll is not None and int(note_scroll.height()) > 0:
                    note_top = int(note_scroll.mapTo(
                        self, note_scroll.rect().topLeft()).y())
                    if btn_y > note_top:
                        cap = max(note_floor or 1, btn_y - note_top - gap)
                        note_scroll.setMaximumHeight(cap)
                        note_scroll.setMinimumHeight(min(
                            max(note_floor, 1), cap))
                        note_h = min(note_h, cap)
                        root.activate()
                    note_top = int(note_scroll.mapTo(
                        self, note_scroll.rect().topLeft()).y())
                    body_top = int(scroll.mapTo(
                        self, scroll.rect().topLeft()).y())
                    if note_top > body_top:
                        body_h = min(body_h, max(1, note_top - body_top - gap))
                        scroll.setMinimumHeight(body_h)
                        scroll.setMaximumHeight(body_h)
                        root.activate()
                else:
                    top = int(scroll.mapTo(self, scroll.rect().topLeft()).y())
                    if btn_y > top:
                        body_h = min(body_h, max(1, btn_y - top - gap))
                        scroll.setMinimumHeight(body_h)
                        scroll.setMaximumHeight(body_h)
                        root.activate()
            vp = scroll.viewport()
            if body is not None and vp is not None and int(vp.width()) > 1:
                body.setMaximumWidth(int(vp.width()))
            self._mates.sync_height()
        finally:
            self._capping_note_body = False

    def _selection(self):
        spec, _note, ok = self._parsed()
        return spec if ok else None

    def _apply(self, selection):
        if selection is None:
            _spec, note, _ok = self._parsed()
            return Refusal(note or NEED_PATH)
        return apply_replace_components_to_window(self._window, selection)


def open_replace_components_dialog(window):
    """Disabled reason on the status bar, else the modal form."""
    reason = replace_components_disabled_reason(window)
    if reason:
        return open_clear_dialog(window, None, disabled_reason=reason)
    dialog = ReplaceComponentsDialog(dialog_parent(window), window=window)
    return open_clear_dialog(window, dialog, disabled_reason='')


__all__ = (
    'BROWSE_TITLE', 'COMPONENT_SAMPLE', 'KEYWORDS', 'MATE_ROWS',
    'NO_MATE_ROW', 'OBJECT_NAME', 'PART_FILTER', 'PATH_SAMPLE', 'TITLE',
    'ReplaceComponentsDialog', 'open_replace_components_dialog',
    'preflight_replace',
)
