"""
kenforma.ui.product_cosmetic_thread_dialog
=========================================
Keyboard-accessible Cosmetic Thread… form.

Qt. Apply is one existing source-undo write plus one rebuild.
Cancel / Esc leave source and the model unchanged. There is no
helical viewport preview.
"""

from __future__ import annotations

import html
from typing import Callable, Optional

from kenforma.ui.picking import Refusal
from kenforma.ui.product_cosmetic_thread import (
    ALREADY_THREADED,
    DISCLOSURE,
    HAND_LEFT,
    HAND_RIGHT,
    SEED_SPECS,
    TITLE_COSMETIC_THREAD,
    UNCHANGED,
    apply_cosmetic_thread,
    apply_cosmetic_thread_to_window,
    cosmetic_thread_disabled_reason,
    current_source,
    document_length_unit,
    face_diameter_mm,
    length_unit_label,
    list_thread_candidates,
    nearest_seed_spec,
    thread_fit_line,
    validate_cosmetic_thread_input,
)

try:
    from PyQt6.QtCore import QSize, Qt
    from PyQt6.QtGui import QColor, QKeyEvent, QPalette
    from PyQt6.QtWidgets import (
        QComboBox, QDialog, QDialogButtonBox, QFormLayout,
        QLabel, QLayout, QLineEdit, QSizePolicy, QVBoxLayout, QWidget,
    )
    _QT = True
except ImportError:                                # pragma: no cover
    _QT = False

_DEFAULT_WIDTH = 460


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


if _QT:
    class _WrapLabel(QLabel):
        """Word-wrapped label whose size hint does not lock dialog width."""

        def __init__(self, text='', parent=None):
            super().__init__(text, parent)
            self.setWordWrap(True)
            policy = QSizePolicy(
                QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Minimum)
            policy.setHeightForWidth(True)
            self.setSizePolicy(policy)

        def hasHeightForWidth(self):  # noqa: N802
            return True

        def minimumSizeHint(self):  # noqa: N802
            if not self.text() or not self.isVisible():
                return QSize(0, 0)
            width = max(self.width(), 1)
            return QSize(0, max(self.heightForWidth(width), 0))
else:                                                  # pragma: no cover
    class _WrapLabel:                                  # type: ignore[no-redef]
        pass


def _shrinkable_combo(combo) -> None:
    combo.setSizeAdjustPolicy(
        QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
    combo.setMinimumContentsLength(8)
    combo.setSizePolicy(
        QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)


class CosmeticThreadDialog(QDialog if _QT else object):
    """Face, spec, depth, and hand for one cosmetic thread."""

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
        self._restyling = False
        self._window = window
        self._part = part if part is not None else getattr(
            window, '_last_part', None)
        self._base = source if source else (
            current_source(window) if window is not None else '')
        self._apply_edit = apply_edit
        self._source_get = source_get
        self._unit = unit or document_length_unit(self._base, self._part)
        self._unit_label = length_unit_label(self._unit)
        self._error = ''
        self._committed = False
        self._last_edit = None
        self._warning = False
        self._refusal_hex = '#8B1A1A'
        self._fitting = False
        self._opened = False
        self._default_width = _DEFAULT_WIDTH
        self.setObjectName('cosmeticThreadDialog')
        self.setModal(True)
        self.setWindowTitle(TITLE_COSMETIC_THREAD)
        self._build()
        self._load_faces()
        self._select_nearest_spec()
        self._refresh_fit()

    @property
    def last_error(self) -> str:
        return self._error

    @property
    def committed(self) -> bool:
        return self._committed

    @property
    def last_edit(self):
        return self._last_edit

    def selected_face(self) -> str:
        return str(self._face.currentData() or '')

    def spec_text(self) -> str:
        return self._spec.currentText()

    def depth_text(self) -> str:
        return self._depth.text()

    def selected_hand(self) -> str:
        return str(self._hand.currentData() or HAND_RIGHT)

    def fit_text(self) -> str:
        return self._fit.text()

    def select_face(self, ident: str) -> bool:
        index = self._face.findData(ident)
        if index < 0:
            return False
        self._face.setCurrentIndex(index)
        return True

    def set_spec(self, text: str) -> None:
        index = self._spec.findText(text)
        if index >= 0:
            self._spec.setCurrentIndex(index)
        else:
            self._spec.setEditText(text)

    def set_depth(self, text: str) -> None:
        self._depth.setText(text)

    def set_hand(self, hand: str) -> None:
        index = self._hand.findData(hand)
        if index >= 0:
            self._hand.setCurrentIndex(index)

    def _apply_chrome(self) -> None:
        if getattr(self, '_restyling', False):
            return
        self._restyling = True
        try:
            colors = _theme_colors()
            pal = self.palette()
            pal.setColor(QPalette.ColorRole.Window, QColor(colors['bg']))
            pal.setColor(QPalette.ColorRole.WindowText, QColor(colors['text']))
            pal.setColor(QPalette.ColorRole.Base, QColor(colors['surface']))
            pal.setColor(QPalette.ColorRole.Text, QColor(colors['text']))
            self.setPalette(pal)
            self.setAutoFillBackground(True)
            ink = _refusal_ink(self)
            self._refusal_hex = ink.name()
            fit_color = self._refusal_hex if self._warning else colors['subtext']
            self.setStyleSheet(
                f'QDialog#cosmeticThreadDialog {{'
                f' background-color: {colors["bg"]}; color: {colors["text"]}; }}'
                f'QLabel {{ color: {colors["text"]}; }}'
                f'QLabel#threadNote {{ color: {self._refusal_hex}; '
                f'font-weight: 600; }}'
                f'QLabel#threadDisclosure {{ color: {colors["subtext"]}; }}'
                f'QLabel#threadFit {{ color: {fit_color}; font-weight: '
                f'{"600" if self._warning else "400"}; }}'
            )
            if getattr(self, '_fit', None) is not None:
                self._paint_fit_ink()
            if getattr(self, '_note', None) is not None:
                self._paint_refusal_ink()
        finally:
            self._restyling = False

    def changeEvent(self, event):  # noqa: N802
        super().changeEvent(event)
        if not _QT or event is None:
            return
        from PyQt6.QtCore import QEvent
        if event.type() == QEvent.Type.StyleChange:
            self._apply_chrome()

    def showEvent(self, event) -> None:  # noqa: N802
        super().showEvent(event)
        self._paint_refusal_ink()
        if getattr(self, '_fit', None) is not None:
            self._paint_fit_ink()
        if not self._opened:
            self._opened = True
            self._refit(opening=True)
        else:
            self._refit()

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        if not self._fitting and self.isVisible():
            self._refit()

    def _build(self) -> None:
        self._apply_chrome()
        root = QVBoxLayout(self)
        root.setContentsMargins(10, 10, 10, 10)
        root.setSpacing(8)

        self._disclosure = _WrapLabel(DISCLOSURE)
        self._disclosure.setObjectName('threadDisclosure')
        self._disclosure.setToolTip(
            'Cosmetic Thread stamps a spec on an existing cylinder for '
            'drawings and STEP. It does not cut a helix. There is no '
            'runout or multiple-start option. Depth uses the file unit.')
        root.addWidget(self._disclosure)

        form = QFormLayout()
        form.setFieldGrowthPolicy(
            QFormLayout.FieldGrowthPolicy.ExpandingFieldsGrow)
        self._form = form

        self._face = QComboBox()
        self._face.setObjectName('threadFace')
        _shrinkable_combo(self._face)
        self._face.setAccessibleName('Face')
        self._face.setToolTip(
            'Cylindrical hole or boss face to tag. Cosmetic Thread does '
            'not change the solid — it records a spec for drawings and STEP.')
        face_label = QLabel('&Face')
        face_label.setBuddy(self._face)
        form.addRow(face_label, self._face)
        self._face.currentIndexChanged.connect(self._on_face_changed)

        self._spec = QComboBox()
        self._spec.setObjectName('threadSpec')
        _shrinkable_combo(self._spec)
        self._spec.setAccessibleName('Spec')
        self._spec.setEditable(True)
        spec_edit = self._spec.lineEdit()
        if spec_edit is not None:
            spec_edit.setObjectName('threadSpec')
        self._spec.setToolTip(
            'Thread specification such as M6x1 or 1/4-20. Metric, UNC, '
            'and UNF names the kernel already knows. A mismatch is a '
            'warning, not a block.')
        for item in SEED_SPECS:
            self._spec.addItem(item)
        spec_label = QLabel('&Spec')
        spec_label.setBuddy(self._spec)
        form.addRow(spec_label, self._spec)
        self._spec.currentTextChanged.connect(self._refresh_fit)

        self._depth = QLineEdit()
        self._depth.setObjectName('threadDepth')
        self._depth.setAccessibleName(f'Depth ({self._unit_label})')
        self._depth.setPlaceholderText('Through')
        self._depth.setToolTip(
            f'Depth in {self._unit_label}. Leave empty for Through. Must be a '
            'positive number. Cosmetic Thread has no runout length.')
        depth_label = QLabel(f'&Depth ({self._unit_label})')
        depth_label.setBuddy(self._depth)
        form.addRow(depth_label, self._depth)
        self._depth.textChanged.connect(self._refresh_fit)

        self._hand = QComboBox()
        self._hand.setObjectName('threadHand')
        _shrinkable_combo(self._hand)
        self._hand.setAccessibleName('Hand')
        self._hand.addItem('Right', HAND_RIGHT)
        self._hand.addItem('Left', HAND_LEFT)
        self._hand.setCurrentIndex(0)
        self._hand.setToolTip(
            'Right-hand is the default. Left is supported. Cosmetic Thread '
            'does not model a helix, runout, or multiple starts.')
        hand_label = QLabel('&Hand')
        hand_label.setBuddy(self._hand)
        form.addRow(hand_label, self._hand)
        root.addLayout(form)

        self._fit = _WrapLabel('')
        self._fit.setObjectName('threadFit')
        self._fit.setToolTip(
            'Measured face diameter versus the specification major diameter. '
            'A mismatch warns; OK still applies the tag.')
        root.addWidget(self._fit)

        self._note = _WrapLabel('')
        self._note.setObjectName('threadNote')
        # The note echoes the typed spec ("Unknown thread spec M6<b>x1.");
        # plain text keeps <b> from being a tag.
        self._note.setTextFormat(Qt.TextFormat.PlainText)
        self._note.setAccessibleName('Cosmetic Thread status')
        self._note.hide()
        root.addWidget(self._note)

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok
            | QDialogButtonBox.StandardButton.Cancel)
        self._ok = buttons.button(QDialogButtonBox.StandardButton.Ok)
        self._cancel = buttons.button(QDialogButtonBox.StandardButton.Cancel)
        self._ok.setObjectName('threadOk')
        self._cancel.setObjectName('threadCancel')
        self._ok.setDefault(True)
        self._ok.setToolTip('Write one part.cosmetic_thread call and rebuild.')
        self._cancel.setToolTip('Close without writing source or rebuilding.')
        self._ok.clicked.connect(self.accept)
        self._cancel.clicked.connect(self.reject)
        root.addWidget(buttons)
        self._buttons = buttons

        self.setTabOrder(self._face, self._spec)
        self.setTabOrder(self._spec, self._depth)
        self.setTabOrder(self._depth, self._hand)
        self.setTabOrder(self._hand, self._ok)
        self.setTabOrder(self._ok, self._cancel)
        root.setSizeConstraint(QLayout.SizeConstraint.SetMinimumSize)

    def _load_faces(self) -> None:
        self._face.blockSignals(True)
        self._face.clear()
        rows = list_thread_candidates(self._part)
        first_enabled = -1
        for row in rows:
            label = row.identifier
            if not row.enabled:
                label = f'{row.identifier} — already threaded'
            self._face.addItem(label, row.identifier)
            index = self._face.count() - 1
            item = self._face.model().item(index)
            if item is not None:
                item.setEnabled(row.enabled)
                if row.tooltip:
                    item.setToolTip(row.tooltip)
            if row.tooltip:
                self._face.setItemData(
                    index, row.tooltip, Qt.ItemDataRole.ToolTipRole)
            if row.enabled and first_enabled < 0:
                first_enabled = index
        if first_enabled >= 0:
            self._face.setCurrentIndex(first_enabled)
        elif self._face.count():
            self._face.setCurrentIndex(0)
            self.set_status(ALREADY_THREADED)
        self._face.blockSignals(False)

    def _select_nearest_spec(self) -> None:
        ident = self.selected_face()
        if not ident or self._part is None:
            return
        by_id = {row.identifier: row for row in list_thread_candidates(self._part)}
        row = by_id.get(ident)
        if row is None:
            return
        self.set_spec(nearest_seed_spec(
            face_diameter_mm(row.radius_si),
            internal=row.internal,
            length_unit=self._unit,
        ))

    def _on_face_changed(self, *_args) -> None:
        self._select_nearest_spec()
        self._refresh_fit()

    def _paint_fit_ink(self) -> None:
        colors = _theme_colors()
        if self._warning:
            ink = _refusal_ink(self)
            self._refusal_hex = ink.name()
            color = QColor(self._refusal_hex)
        else:
            color = QColor(colors['subtext'])
        pal = self._fit.palette()
        pal.setColor(QPalette.ColorRole.WindowText, color)
        self._fit.setPalette(pal)

    def _paint_refusal_ink(self) -> None:
        if getattr(self, '_note', None) is None:
            return
        ink = _refusal_ink(self)
        self._refusal_hex = ink.name()
        self._note.setStyleSheet(
            f'color: {self._refusal_hex}; font-weight: 600;')

    def _refresh_fit(self, *_args) -> None:
        ident = self.selected_face()
        spec_text = self.spec_text().strip()
        info, warning = thread_fit_line(self._part, ident, spec_text)
        if warning:
            self._warning = True
            self._fit.setText(warning)
        else:
            self._warning = False
            self._fit.setText(info)
        self._paint_fit_ink()
        self._apply_chrome()
        self._refit()

    def set_status(self, text: str) -> None:
        self._error = text or ''
        self._note.setText(self._error)
        self._note.setToolTip(
            f'<qt>{html.escape(self._error, quote=False)}</qt>'
            if Qt.mightBeRichText(self._error) else self._error)
        self._paint_refusal_ink()
        self._refit()

    def _wrapped_labels(self):
        return tuple(
            widget for widget in (
                getattr(self, '_disclosure', None),
                getattr(self, '_fit', None),
                getattr(self, '_note', None),
            ) if widget is not None
        )

    def _sync_note_space(self) -> None:
        note = getattr(self, '_note', None)
        if note is None:
            return
        empty = not (note.text() or '').strip()
        note.setMinimumHeight(0)
        if empty:
            note.hide()
        else:
            note.show()

    def _fit_wrapped_labels(self) -> None:
        layout = self.layout()
        if layout is not None:
            layout.activate()
        for label in self._wrapped_labels():
            if not label.isVisible() or not label.text():
                label.setMinimumHeight(0)
                continue
            width = max(label.width(), 1)
            needed = label.heightForWidth(width)
            if needed > 0:
                label.setMinimumHeight(needed)
        if layout is not None:
            layout.activate()

    def _refit(self, *, opening: bool = False) -> None:
        if getattr(self, '_fitting', False):
            return
        if getattr(self, '_disclosure', None) is None:
            return
        self._fitting = True
        try:
            default_w = self._default_width
            self._sync_note_space()
            if opening:
                self.resize(default_w, max(self.sizeHint().height(), 1))
            self._fit_wrapped_labels()
            needed_h = max(
                self.sizeHint().height(),
                self.minimumSizeHint().height(),
            )
            self.setMinimumHeight(needed_h)
            width = default_w if opening else max(self.width(), 1)
            height = needed_h if opening else max(self.height(), needed_h)
            if self.width() != width or self.height() != height:
                self.resize(width, height)
                self._fit_wrapped_labels()
                needed_h = max(
                    self.sizeHint().height(),
                    self.minimumSizeHint().height(),
                )
                self.setMinimumHeight(needed_h)
                if self.height() < needed_h:
                    self.resize(self.width(), needed_h)
        finally:
            self._fitting = False

    def _live_source(self) -> str:
        if callable(self._source_get):
            return str(self._source_get() or '')
        if self._window is not None:
            return current_source(self._window)
        return self._base

    def _focus_field(self, field: str) -> None:
        widget = {
            'face': self._face,
            'spec': self._spec,
            'depth': self._depth,
        }.get(field)
        if widget is not None:
            widget.setFocus(Qt.FocusReason.OtherFocusReason)

    def commit(self) -> bool:
        """Validate and write one source edit. False leaves the buffer alone."""
        live = self._live_source()
        spec, error, field, _warning = validate_cosmetic_thread_input(
            face=self.selected_face(),
            spec_text=self.spec_text(),
            depth_text=self.depth_text(),
            hand=self.selected_hand(),
            length_unit=self._unit,
            part=self._part,
        )
        if error:
            self.set_status(error)
            self._focus_field(field)
            return False
        if spec is None:
            self.set_status(error or UNCHANGED)
            return False
        if self._window is not None and self._apply_edit is None:
            edit = apply_cosmetic_thread_to_window(self._window, spec)
        else:
            edit = apply_cosmetic_thread(live, spec, part=self._part)
            if not isinstance(edit, Refusal) and callable(self._apply_edit):
                ok = self._apply_edit(edit)
                if ok is False:
                    self.set_status(UNCHANGED)
                    return False
        if isinstance(edit, Refusal):
            self.set_status(str(edit))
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


def open_cosmetic_thread_dialog(window, *, exec_dialog: bool = True):
    """Palette entry: open the form bound to ``window``."""
    reason = cosmetic_thread_disabled_reason(window)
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
    dialog = CosmeticThreadDialog(
        parent=parent,
        window=window,
        source=current_source(window),
        part=getattr(window, '_last_part', None),
    )
    if window is not None:
        window._cosmetic_thread_dialog = dialog
    if exec_dialog and _QT:
        dialog.exec()
    return dialog


__all__ = (
    'CosmeticThreadDialog',
    'open_cosmetic_thread_dialog',
)
