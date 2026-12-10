"""
kenforma.ui.product_drawing_revision_dialog
===========================================
Keyboard-accessible Revise… form.

Qt. Apply is one existing source-undo write plus one rebuild.
Cancel / Esc leave source and the model unchanged. Live validation
disables OK while the form is invalid. There is no sheet preview of
the revision block.
"""

from __future__ import annotations

from datetime import date
from typing import Callable, Optional

from kenforma.ui.picking import Refusal
from kenforma.ui.product_drawing_revision import (
    BAD_DATE,
    BAD_LETTER,
    DATE_NAME_BOUND,
    NEED_DESCRIPTION,
    UNCHANGED,
    apply_drawing_revision,
    apply_drawing_revision_to_window,
    current_source,
    drawing_revision_disabled_reason,
    ensure_datetime_date_import,
    recorded_letters_from_source,
    recorded_revision_letters,
    seed_revision_letter,
    validate_drawing_revision_input,
    _duplicate_letter_error,
)

try:
    from PyQt6.QtCore import Qt
    from PyQt6.QtGui import QColor, QFont, QFontMetrics, QKeyEvent, QPalette
    from PyQt6.QtWidgets import (
        QDialog, QDialogButtonBox, QFormLayout, QLabel, QLineEdit,
        QSizePolicy, QVBoxLayout, QWidget,
    )
    _QT = True
except ImportError:                                # pragma: no cover
    _QT = False


DIALOG_TITLE = 'Revise…'
FIELD_MIN_WIDTH_PADDING = 24
FIELD_MIN_WIDTH_POINT_SIZES = (12, 14)
FIXED_TEXT_COLUMNS = 28
CONTENT_DRIVEN_WIDTH_CAP = 220
DIALOG_WIDTH_CAP = 1280


def field_contents_min_width(
    widget, text: str, *,
    point_sizes=FIELD_MIN_WIDTH_POINT_SIZES,
    padding: int = FIELD_MIN_WIDTH_PADDING,
) -> int:
    """Minimum width from *text* at 12pt and 14pt, plus chrome padding."""
    sample = text if text else 'M'
    base = QFont(widget.font())
    widest = 0
    for pt in point_sizes:
        font = QFont(base)
        font.setPointSize(int(pt))
        advance = QFontMetrics(font).horizontalAdvance(sample)
        if advance > widest:
            widest = advance
    return max(widest + int(padding), 1)


def capped_content_min_width(widget, text: str) -> int:
    """Content min for Letter/Date, capped so the dialog cannot run off-screen."""
    return min(
        field_contents_min_width(widget, text),
        CONTENT_DRIVEN_WIDTH_CAP,
    )


def fixed_text_min_width(widget) -> int:
    """Floor for Description/Author. Does not grow with the typed string."""
    font = QFont(widget.font())
    font.setPointSize(14)
    return (
        QFontMetrics(font).averageCharWidth() * FIXED_TEXT_COLUMNS
        + FIELD_MIN_WIDTH_PADDING
    )


def _theme_colors() -> dict[str, str]:
    from kenforma.ui.theme import chrome_tokens, current_theme

    theme = current_theme()
    tokens = chrome_tokens(theme)
    return {
        'bg': tokens['window'],
        'surface': tokens['surface'],
        'text': tokens['text'],
        'subtext': tokens['secondary'],
        'accent': tokens['accent'],
        'error': theme.hex('error'),
        'line': tokens['line'],
    }


def _refusal_ink(widget: QWidget) -> QColor:
    """Ink that stays ≥ 3:1 on the live Window, not the construct palette."""
    from kenforma.ui.theme import contrast_ratio, current_theme

    surfaces = []
    node = widget
    while node is not None:
        pal = node.palette()
        surfaces.append(pal.color(QPalette.ColorRole.Window).name())
        node = node.parentWidget()
    if not surfaces:
        surfaces.append('#FFFFFF')
    dark = '#8B1A1A'
    light = current_theme().error
    dark_min = min(contrast_ratio(dark, bg) for bg in surfaces)
    light_min = min(contrast_ratio(light, bg) for bg in surfaces)
    if light_min > dark_min:
        return QColor(light)
    return QColor(dark)


class DrawingRevisionDialog(QDialog if _QT else object):
    """Y14.35 revision letter, description, optional date and author."""

    def __init__(
        self,
        parent=None,
        *,
        source: str = '',
        drawing=None,
        window=None,
        apply_edit: Optional[Callable] = None,
        source_get: Optional[Callable[[], str]] = None,
    ):
        if not _QT:                                # pragma: no cover
            raise ImportError('PyQt6 required')
        super().__init__(parent)
        self._restyling = False
        self._window = window
        self._drawing = drawing if drawing is not None else getattr(
            getattr(window, '_mate_result', None), 'drawing', None)
        self._base = source if source else (
            current_source(window) if window is not None else '')
        self._apply_edit = apply_edit
        self._source_get = source_get
        self._error = ''
        self._committed = False
        self._last_edit = None
        self._note_live = False
        self._refusal_hex = '#8B1A1A'
        self.setObjectName('drawingRevisionDialog')
        self.setModal(True)
        self.setWindowTitle(DIALOG_TITLE)
        self._build()
        self._seed()
        self._refresh_validity()

    @property
    def last_error(self) -> str:
        return self._error

    @property
    def committed(self) -> bool:
        return self._committed

    @property
    def last_edit(self):
        return self._last_edit

    def letter_text(self) -> str:
        return self._letter.text()

    def description_text(self) -> str:
        return self._description.text()

    def date_text(self) -> str:
        return self._date.text()

    def author_text(self) -> str:
        return self._author.text()

    def set_letter(self, text: str) -> None:
        self._letter.setText(text)

    def set_description(self, text: str) -> None:
        self._description.setText(text)

    def set_date(self, text: str) -> None:
        self._date.setText(text)

    def set_author(self, text: str) -> None:
        self._author.setText(text)

    def _apply_chrome(self) -> None:
        if getattr(self, '_restyling', False):
            return
        self._restyling = True
        try:
            colors = _theme_colors()
            pal = self.palette()
            pal.setColor(QPalette.ColorRole.Window, QColor(colors['bg']))
            pal.setColor(QPalette.ColorRole.Base, QColor(colors['surface']))
            pal.setColor(QPalette.ColorRole.WindowText, QColor(colors['text']))
            pal.setColor(QPalette.ColorRole.Text, QColor(colors['text']))
            self.setPalette(pal)
            self.setAutoFillBackground(True)
            line = colors['line']
            self.setStyleSheet(
                f'QLineEdit {{ border: 1px solid {line}; padding: 4px; }}'
            )
            self._paint_refusal_ink()
        finally:
            self._restyling = False

    def _buddy(self, text: str, widget, name: str) -> QLabel:
        label = QLabel(text, self)
        label.setObjectName(name)
        label.setBuddy(widget)
        label.setWordWrap(True)
        return label

    def _build(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(16, 16, 16, 16)
        root.setSpacing(10)

        self._note = QLabel('', self)
        self._note.setObjectName('drawingRevisionNote')
        self._note.setWordWrap(True)
        self._note.setSizePolicy(
            QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Minimum)
        root.addWidget(self._note)

        form = QFormLayout()
        form.setHorizontalSpacing(12)
        form.setVerticalSpacing(8)

        self._letter = QLineEdit(self)
        self._letter.setObjectName('drawingRevisionLetter')
        self._letter.setMaxLength(8)
        self._letter_label = self._buddy(
            'Letter', self._letter, 'drawingRevisionLetterLabel')
        form.addRow(self._letter_label, self._letter)

        self._description = QLineEdit(self)
        self._description.setObjectName('drawingRevisionDescription')
        self._description_label = self._buddy(
            'Description', self._description, 'drawingRevisionDescriptionLabel')
        form.addRow(self._description_label, self._description)

        self._date = QLineEdit(self)
        self._date.setObjectName('drawingRevisionDate')
        self._date.setPlaceholderText('YYYY-MM-DD')
        self._date_label = self._buddy(
            'Date', self._date, 'drawingRevisionDateLabel')
        form.addRow(self._date_label, self._date)

        self._author = QLineEdit(self)
        self._author.setObjectName('drawingRevisionAuthor')
        self._author_label = self._buddy(
            'Author', self._author, 'drawingRevisionAuthorLabel')
        form.addRow(self._author_label, self._author)

        root.addLayout(form)

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok
            | QDialogButtonBox.StandardButton.Cancel)
        self._ok = buttons.button(QDialogButtonBox.StandardButton.Ok)
        self._cancel = buttons.button(QDialogButtonBox.StandardButton.Cancel)
        self._ok.setObjectName('drawingRevisionOk')
        self._cancel.setObjectName('drawingRevisionCancel')
        self._ok.setDefault(True)
        self._ok.setToolTip(
            'Write one Drawing.revise call and rebuild the drawing.')
        self._cancel.setToolTip('Close without writing source or rebuilding.')
        self._ok.clicked.connect(self.accept)
        self._cancel.clicked.connect(self.reject)
        root.addWidget(buttons)
        self._buttons = buttons

        self._letter.textChanged.connect(self._on_fields_changed)
        self._description.textChanged.connect(self._on_fields_changed)
        self._date.textChanged.connect(self._on_fields_changed)
        self._author.textChanged.connect(self._on_fields_changed)

        self.setTabOrder(self._letter, self._description)
        self.setTabOrder(self._description, self._date)
        self.setTabOrder(self._date, self._author)
        self.setTabOrder(self._author, self._ok)
        self.setTabOrder(self._ok, self._cancel)
        self.resize(420, 280)
        self.setMaximumWidth(DIALOG_WIDTH_CAP)
        self._apply_chrome()
        self._fit_wrapped_labels()

    def _seed(self) -> None:
        letter = seed_revision_letter(self._drawing, self._base)
        self._letter.setText(letter)
        self._date.setText(date.today().isoformat())

    def _on_fields_changed(self, *_args) -> None:
        self._refresh_validity()

    def _recorded_letters(self) -> tuple[str, ...]:
        recorded = recorded_revision_letters(self._drawing)
        if recorded:
            return recorded
        return recorded_letters_from_source(self._live_source())

    def _date_bound_error(self, spec) -> str:
        if spec is None or spec.date is None:
            return ''
        ensured = ensure_datetime_date_import(self._live_source())
        if isinstance(ensured, Refusal):
            return DATE_NAME_BOUND
        return ''

    def _refresh_validity(self) -> None:
        spec = self._collect()
        error = ''
        if isinstance(spec, Refusal):
            error = str(spec)
            spec = None
        elif spec is not None:
            dup = _duplicate_letter_error(spec.letter, self._recorded_letters())
            if dup:
                error = dup
                spec = None
            else:
                bound = self._date_bound_error(spec)
                if bound:
                    error = bound
                    spec = None
        ok = not error and spec is not None
        if getattr(self, '_ok', None) is not None:
            self._ok.setEnabled(ok)
        if error:
            self.set_status(error)
        elif self._note_live or self._error:
            self.set_status('')
            self._note_live = False
        self._apply_field_min_widths()

    def _apply_field_min_widths(self) -> None:
        if not _QT:
            return
        letter = self.letter_text() or 'M'
        date_sample = self.date_text() or self._date.placeholderText() or 'YYYY-MM-DD'
        self._letter.setMinimumWidth(capped_content_min_width(self._letter, letter))
        self._date.setMinimumWidth(capped_content_min_width(self._date, date_sample))
        floor = fixed_text_min_width(self._description)
        self._description.setMinimumWidth(floor)
        self._author.setMinimumWidth(floor)

    def _fit_wrapped_labels(self) -> None:
        if not _QT or getattr(self, '_fitting', False):
            return
        self._fitting = True
        try:
            labels = [
                getattr(self, '_note', None),
                getattr(self, '_letter_label', None),
                getattr(self, '_description_label', None),
                getattr(self, '_date_label', None),
                getattr(self, '_author_label', None),
            ]
            for label in labels:
                if label is None or not label.wordWrap():
                    continue
                width = max(1, label.width())
                hfw = label.heightForWidth(width)
                if hfw > 0:
                    label.setMinimumHeight(hfw)
            hint = self.sizeHint()
            need = min(max(self.height(), hint.height()), 520)
            if need > self.height():
                self.resize(max(self.width(), 420), need)
        finally:
            self._fitting = False

    def _paint_refusal_ink(self) -> None:
        if getattr(self, '_note', None) is None:
            return
        ink = _refusal_ink(self)
        self._refusal_hex = ink.name()
        self._note.setStyleSheet(
            f'color: {self._refusal_hex}; font-weight: 600;')

    def set_status(self, text: str) -> None:
        self._error = text or ''
        if self._error:
            self._note_live = True
        self._note.setText(self._error)
        self._note.setToolTip(self._error)
        self._paint_refusal_ink()
        self._fit_wrapped_labels()

    def _live_source(self) -> str:
        if callable(self._source_get):
            return str(self._source_get() or '')
        if self._window is not None:
            return current_source(self._window)
        return self._base

    def _focus_field(self, field: str) -> None:
        widget = {
            'letter': self._letter,
            'description': self._description,
            'date': self._date,
            'author': self._author,
        }.get(field)
        if widget is not None:
            widget.setFocus(Qt.FocusReason.OtherFocusReason)

    def _focus_refusal(self, refused: Refusal, spec=None) -> None:
        text = str(refused)
        if DATE_NAME_BOUND in text or (
            isinstance(refused, Refusal) and refused.message == BAD_DATE
        ):
            self._focus_field('date')
            return
        if isinstance(spec, Refusal):
            if spec.message == BAD_LETTER:
                self._focus_field('letter')
            elif spec.message == NEED_DESCRIPTION:
                self._focus_field('description')
            elif spec.message == BAD_DATE:
                self._focus_field('date')
            return
        if BAD_LETTER in text or 'already recorded' in text:
            self._focus_field('letter')

    def _collect(self):
        return validate_drawing_revision_input(
            letter=self.letter_text(),
            description=self.description_text(),
            date_text=self.date_text(),
            author=self.author_text(),
        )

    def commit(self) -> bool:
        """Validate and write. False leaves the buffer alone."""
        live = self._live_source()
        spec = self._collect()
        if isinstance(spec, Refusal):
            self.set_status(str(spec))
            self._focus_refusal(spec, spec)
            return False
        bound = self._date_bound_error(spec)
        if bound:
            refused = Refusal(bound)
            self.set_status(bound)
            self._focus_refusal(refused, spec)
            return False
        if self._window is not None and self._apply_edit is None:
            edit = apply_drawing_revision_to_window(self._window, spec)
        else:
            edit = apply_drawing_revision(
                live, spec, drawing=self._drawing)
            if not isinstance(edit, Refusal) and callable(self._apply_edit):
                ok = self._apply_edit(edit)
                if ok is False:
                    self.set_status(UNCHANGED)
                    return False
        if isinstance(edit, Refusal):
            self.set_status(str(edit))
            self._focus_refusal(edit, spec)
            return False
        self._last_edit = edit
        self._committed = True
        self.set_status('')
        return True

    def accept(self) -> None:
        if not self.commit():
            return
        super().accept()

    def reject(self) -> None:
        self._committed = False
        self._last_edit = None
        super().reject()

    def keyPressEvent(self, event: QKeyEvent):  # noqa: N802
        if event.key() == Qt.Key.Key_Escape:
            self.reject()
            event.accept()
            return
        super().keyPressEvent(event)


def open_drawing_revision_dialog(window, *, exec_dialog: bool = True):
    """Palette / Revise-verb entry: open the form bound to ``window``."""
    reason = drawing_revision_disabled_reason(window)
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
    dialog = DrawingRevisionDialog(
        parent=parent,
        window=window,
        source=current_source(window),
        drawing=getattr(getattr(window, '_mate_result', None), 'drawing', None),
    )
    if window is not None:
        window._drawing_revision_dialog = dialog
    if exec_dialog and _QT:
        dialog.exec()
    return dialog
