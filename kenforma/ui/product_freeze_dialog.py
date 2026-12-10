"""
kenforma.ui.product_freeze_dialog
=================================
Keyboard-accessible Freeze Features… manager.

Qt. The list is feature history; the caption is a read-only inclusive
prefix preview, not a GL overlay. Apply is one existing source-undo
write plus one no-save rebuild. Cancel / Esc leave source, undo, and
geometry unchanged. The live Part is never frozen merely to preview.
"""

from __future__ import annotations

from typing import Callable, Optional

from kenforma.ui.drawing_context import plain_tooltip
from kenforma.ui.picking import Refusal
from kenforma.ui.product_freeze import (
    EXPLAIN_FREEZE,
    NEED_SELECTION,
    PREVIEW_CAPTION,
    REPLACE_FAILED,
    REPLACE_FAILED_FIX,
    TITLE_FREEZE_FEATURES,
    UNCHANGED,
    FreezeSession,
    apply_freeze_boundary,
    apply_freeze_to_window,
    capture_session,
    check_session,
    current_source,
    feature_history,
    freeze_disabled_reason,
    preview_boundary,
)

try:
    from PyQt6.QtCore import Qt
    from PyQt6.QtGui import QColor, QKeyEvent, QPalette
    from PyQt6.QtWidgets import (
        QDialog, QDialogButtonBox, QLabel, QListWidget,
        QListWidgetItem, QPushButton, QSizePolicy, QVBoxLayout,
    )
    _QT = True
except ImportError:                                # pragma: no cover
    _QT = False


FREEZE_THROUGH_LABEL = 'Freeze Through Selected'
UNFREEZE_LABEL = 'Unfreeze'
CANCEL_LABEL = 'Cancel'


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


class FreezeFeaturesDialog(QDialog if _QT else object):
    """Feature-history manager for one evaluated Part."""

    def __init__(
        self,
        parent=None,
        *,
        source: str = '',
        part=None,
        window=None,
        apply_edit: Optional[Callable] = None,
        source_get: Optional[Callable[[], str]] = None,
        part_get: Optional[Callable] = None,
        document_get: Optional[Callable] = None,
        session: Optional[FreezeSession] = None,
    ):
        if not _QT:                                # pragma: no cover
            raise ImportError('PyQt6 required')
        super().__init__(parent)
        self._restyling = False
        self._window = window
        self._part = part if part is not None else getattr(window, '_last_part', None)
        self._base = source if source else (
            current_source(window) if window is not None else '')
        self._apply_edit = apply_edit
        self._source_get = source_get
        self._part_get = part_get
        self._document_get = document_get
        self._session = session or (
            capture_session(window) if window is not None else FreezeSession(
                document_id=None,
                part_id=id(self._part) if self._part is not None else None,
                source=self._base,
            )
        )
        self._error = ''
        self._committed = False
        self._last_edit = None
        self.setObjectName('freezeFeaturesDialog')
        self.setModal(True)
        self.setWindowTitle(TITLE_FREEZE_FEATURES)
        self._build()
        self._load_rows()
        self._refresh_preview()

    @property
    def last_error(self) -> str:
        return self._error

    @property
    def committed(self) -> bool:
        return self._committed

    @property
    def last_edit(self):
        return self._last_edit

    def selected_name(self) -> str:
        item = self._list.currentItem()
        if item is None:
            return ''
        return str(item.data(Qt.ItemDataRole.UserRole) or '')

    def select_name(self, name: str) -> bool:
        for row in range(self._list.count()):
            item = self._list.item(row)
            if item is not None and item.data(Qt.ItemDataRole.UserRole) == name:
                self._list.setCurrentRow(row)
                return True
        return False

    def preview_text(self) -> str:
        return self._preview.text()

    def affected_count(self) -> int:
        preview = preview_boundary(self._live_part(), self.selected_name() or None)
        return preview.affected

    def current_boundary(self) -> Optional[str]:
        part = self._live_part()
        return getattr(part, 'freeze_after', None) if part is not None else None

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
            self.setStyleSheet(
                f'QDialog#freezeFeaturesDialog {{'
                f' background-color: {colors["bg"]}; color: {colors["text"]}; }}'
                f'QLabel {{ color: {colors["text"]}; }}'
                f'QLabel#freezeError {{ color: {colors["error"]}; }}'
                f'QLabel#freezePreview, QLabel#freezeExplain {{'
                f' color: {colors["subtext"]}; }}'
                f'QListWidget#freezeHistory {{'
                f' background-color: {colors["surface"]}; color: {colors["text"]};'
                f' border: 1px solid {colors["line"]}; }}'
                f'QListWidget#freezeHistory::item:selected {{'
                f' background-color: {colors["accent"]}; color: {colors["bg"]}; }}'
            )
        finally:
            self._restyling = False

    def changeEvent(self, event):  # noqa: N802
        super().changeEvent(event)
        if not _QT or event is None:
            return
        from PyQt6.QtCore import QEvent
        if event.type() == QEvent.Type.StyleChange:
            self._apply_chrome()

    def _build(self) -> None:
        self._apply_chrome()
        root = QVBoxLayout(self)
        root.setContentsMargins(10, 10, 10, 10)
        root.setSpacing(8)

        self._explain = QLabel(EXPLAIN_FREEZE)
        self._explain.setObjectName('freezeExplain')
        self._explain.setWordWrap(True)
        self._explain.setToolTip(EXPLAIN_FREEZE)
        self._explain.setAccessibleName('Freeze versus suppression and rollback')
        root.addWidget(self._explain)

        list_label = QLabel('&Feature history')
        list_label.setObjectName('freezeHistoryLabel')
        self._list = QListWidget()
        self._list.setObjectName('freezeHistory')
        self._list.setAccessibleName('Feature history')
        self._list.setAccessibleDescription(
            'Features in tree order. Freeze through the selected name, inclusive.')
        self._list.setToolTip(
            'Select the last feature the freeze bar should include. '
            'Features above it stay frozen until Unfreeze.')
        self._list.currentRowChanged.connect(self._refresh_preview)
        list_label.setBuddy(self._list)
        root.addWidget(list_label)
        root.addWidget(self._list, 1)

        self._preview = QLabel('')
        # The note interpolates feature names; never parse them as HTML.
        self._preview.setTextFormat(Qt.TextFormat.PlainText)
        self._preview.setObjectName('freezePreview')
        self._preview.setWordWrap(True)
        self._preview.setToolTip(PREVIEW_CAPTION)
        self._preview.setAccessibleName(PREVIEW_CAPTION)
        self._preview.setSizePolicy(
            QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Minimum)
        root.addWidget(self._preview)

        self._note = QLabel('')
        self._note.setTextFormat(Qt.TextFormat.PlainText)
        self._note.setObjectName('freezeError')
        self._note.setWordWrap(True)
        self._note.setMinimumHeight(36)
        self._note.setAccessibleName('Freeze Features status')
        root.addWidget(self._note)

        buttons = QDialogButtonBox()
        self._freeze_btn = QPushButton(FREEZE_THROUGH_LABEL)
        self._freeze_btn.setObjectName('freezeThroughSelected')
        self._freeze_btn.setDefault(True)
        self._freeze_btn.setAutoDefault(True)
        self._freeze_btn.setToolTip(
            'Author part.freeze(after=\'Name\') through the selected feature.')
        self._freeze_btn.setAccessibleName(FREEZE_THROUGH_LABEL)
        self._unfreeze_btn = QPushButton(UNFREEZE_LABEL)
        self._unfreeze_btn.setObjectName('freezeUnfreeze')
        self._unfreeze_btn.setAutoDefault(False)
        self._unfreeze_btn.setToolTip(
            'Author part.unfreeze(). freeze(None) is not the clear operation.')
        self._unfreeze_btn.setAccessibleName(UNFREEZE_LABEL)
        self._cancel_btn = QPushButton(CANCEL_LABEL)
        self._cancel_btn.setObjectName('freezeCancel')
        self._cancel_btn.setAutoDefault(False)
        self._cancel_btn.setToolTip('Close without writing source or rebuilding.')
        self._cancel_btn.setAccessibleName(CANCEL_LABEL)
        buttons.addButton(self._freeze_btn, QDialogButtonBox.ButtonRole.AcceptRole)
        buttons.addButton(self._unfreeze_btn, QDialogButtonBox.ButtonRole.ActionRole)
        buttons.addButton(self._cancel_btn, QDialogButtonBox.ButtonRole.RejectRole)
        self._freeze_btn.clicked.connect(self.accept)
        self._unfreeze_btn.clicked.connect(self._on_unfreeze)
        self._cancel_btn.clicked.connect(self.reject)
        root.addWidget(buttons)
        self._buttons = buttons

        self.setTabOrder(self._list, self._freeze_btn)
        self.setTabOrder(self._freeze_btn, self._unfreeze_btn)
        self.setTabOrder(self._unfreeze_btn, self._cancel_btn)
        self.resize(520, 480)

    def resizeEvent(self, event):  # noqa: N802
        # Runs on show and on every later resize, so a font or width
        # change re-measures the paragraph.
        super().resizeEvent(event)
        self._fit_explain()

    def _fit_explain(self) -> None:
        """Keep the whole explain paragraph: its wrapped height, not less.

        At a large font the fixed 520 x 480 start squeezed the paragraph
        below its height-for-width and cut it mid-sentence. With the label's
        minimum set, the layout's minimum grows and the dialog grows with it
        (Face Moves does the same in _fit_caption).
        """
        label = getattr(self, '_explain', None)
        if label is None:
            return
        needed = int(label.heightForWidth(max(int(label.width()), 1)) or 0)
        if needed > 0 and label.minimumHeight() != needed:
            label.setMinimumHeight(needed)

    def _load_rows(self) -> None:
        part = self._live_part()
        rows = feature_history(part)
        current = getattr(part, 'freeze_after', None) if part is not None else None
        self._list.clear()
        initial = -1
        for row in rows:
            if not row.name:
                continue
            mark = ''
            if row.frozen and row.name == current:
                mark = '  — freeze bar'
            elif row.frozen:
                mark = '  — frozen'
            if row.broken:
                mark += '  (broken)'
            label = f'{row.name}  ({row.kind}){mark}'
            item = QListWidgetItem(label)
            item.setData(Qt.ItemDataRole.UserRole, row.name)
            item.setToolTip(plain_tooltip(
                f'{row.name} ({row.kind}). Inclusive freeze prefix ends here.'))
            self._list.addItem(item)
            if current and row.name == current:
                initial = self._list.count() - 1
        if initial < 0 and self._list.count():
            initial = self._list.count() - 1
        if initial >= 0:
            self._list.setCurrentRow(initial)
        self._unfreeze_btn.setEnabled(bool(current))

    def _refresh_preview(self, *_args) -> None:
        preview = preview_boundary(self._live_part(), self.selected_name() or None)
        self._preview.setText(preview.note)
        has_name = bool(self.selected_name())
        self._freeze_btn.setEnabled(has_name)
        current = self.current_boundary()
        self._unfreeze_btn.setEnabled(bool(current))

    def set_status(self, text: str) -> None:
        self._error = text or ''
        self._note.setText(self._error)
        self._note.setToolTip(plain_tooltip(self._error))

    def _live_source(self) -> str:
        if callable(self._source_get):
            return str(self._source_get() or '')
        if self._window is not None:
            return current_source(self._window)
        return self._base

    def _live_part(self):
        if callable(self._part_get):
            return self._part_get()
        if self._window is not None:
            return getattr(self._window, '_last_part', None)
        return self._part

    def _live_session(self) -> FreezeSession:
        if self._window is not None and not callable(self._document_get):
            return capture_session(self._window)
        part = self._live_part()
        document_id = self._session.document_id
        if callable(self._document_get):
            document_id = self._document_get()
        return FreezeSession(
            document_id=document_id,
            part_id=id(part) if part is not None else None,
            source=self._live_source(),
        )

    def commit_freeze(self) -> bool:
        return self._commit(unfreeze=False)

    def commit_unfreeze(self) -> bool:
        return self._commit(unfreeze=True)

    def _commit(self, *, unfreeze: bool) -> bool:
        try:
            return self._commit_inner(unfreeze=unfreeze)
        except Exception as exc:
            refused = Refusal(str(exc) or REPLACE_FAILED, REPLACE_FAILED_FIX)
            self.set_status(str(refused))
            return False

    def _commit_inner(self, *, unfreeze: bool) -> bool:
        live = self._live_session()
        stale = check_session(self._session, live)
        if stale is not None:
            self.set_status(str(stale))
            return False
        after = None if unfreeze else self.selected_name()
        if not unfreeze and not after:
            self.set_status(NEED_SELECTION)
            return False
        part = self._live_part()
        if self._window is not None and self._apply_edit is None:
            edit = apply_freeze_to_window(
                self._window, after, session=self._session)
        else:
            edit = apply_freeze_boundary(live.source, after, part=part)
            if not isinstance(edit, Refusal) and callable(self._apply_edit):
                if edit.text != live.source:
                    ok = self._apply_edit(edit)
                    if ok is False:
                        self.set_status(str(edit.summary or UNCHANGED))
                        return False
        if isinstance(edit, Refusal):
            self.set_status(str(edit))
            return False
        self._last_edit = edit
        self._committed = True
        self.set_status('')
        self._session = self._live_session()
        self._base = self._session.source
        self._load_rows()
        self._refresh_preview()
        return True

    def accept(self) -> None:
        try:
            if not self.commit_freeze():
                return
        except Exception as exc:
            self.set_status(str(Refusal(
                str(exc) or REPLACE_FAILED, REPLACE_FAILED_FIX)))
            return
        super().accept()

    def _on_unfreeze(self) -> None:
        try:
            if not self.commit_unfreeze():
                return
        except Exception as exc:
            self.set_status(str(Refusal(
                str(exc) or REPLACE_FAILED, REPLACE_FAILED_FIX)))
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


def open_freeze_dialog(window, *, exec_dialog: bool = True):
    """Palette entry: open the manager bound to ``window``."""
    reason = freeze_disabled_reason(window)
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
    dialog = FreezeFeaturesDialog(
        parent=parent,
        window=window,
        source=current_source(window),
        part=getattr(window, '_last_part', None),
    )
    if window is not None:
        window._freeze_features_dialog = dialog
    if exec_dialog and _QT:
        dialog.exec()
    return dialog


__all__ = (
    'CANCEL_LABEL',
    'FREEZE_THROUGH_LABEL',
    'FreezeFeaturesDialog',
    'UNFREEZE_LABEL',
    'open_freeze_dialog',
)
