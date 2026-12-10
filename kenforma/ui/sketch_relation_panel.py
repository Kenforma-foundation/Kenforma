"""
kenforma.ui.sketch_relation_panel
=================================
Display/Delete Relations dock. List, filter, and select/hover sync.

Delete / Delete all / Suppress / Replace emit signals. The window
wires Delete through ``delete_relation`` and Suppress / Replace
through ``sketch_relation_edit``. This module does not write source.
The list viewport event filter is parented here and removed on
hide / close / destroy.
"""

from __future__ import annotations

try:
    from PyQt6.QtCore import QEvent, QObject, Qt, pyqtSignal
    from PyQt6.QtGui import QColor, QIcon, QPainter, QPalette, QPixmap
    from PyQt6.QtWidgets import (
        QAbstractItemView, QButtonGroup, QComboBox, QDialog, QHBoxLayout,
        QLabel, QListWidget, QListWidgetItem, QPushButton, QSizePolicy,
        QVBoxLayout, QWidget,
    )
    _QT = True
except ImportError:                                # pragma: no cover
    _QT = False

from kenforma.ui.icon_ink import SUBTEXT0, SURFACE
from kenforma.ui.sketch_relations import (
    ADD_RELATIONS_AUTOMATICALLY_LABEL, APPLY_AUTO_RELATIONS_LABEL,
    AUTO_RELATIONS_HINT_TOOLTIP, AUTO_RELATIONS_PREVIEW_HINT,
    CANCEL_AUTO_RELATIONS_LABEL, DELETE_ALL_LABEL, DELETE_LABEL, EMPTY_ALL,
    EMPTY_AUTO_RELATIONS, KIND_OVER_DEFINING, REPLACE_LABEL, RESTORE_LABEL,
    SCOPE_ALL, SCOPE_SELECTED, SELECT_ALL_AUTO_RELATIONS_LABEL,
    SELECT_NONE_AUTO_RELATIONS_LABEL, SUPPRESS_LABEL, TIP_DELETE,
    TIP_DELETE_ALL, TIP_REPLACE, TIP_REPLACE_NEED_PICK, TIP_RESTORE,
    TIP_SUPPRESS, AutoRelationProposal, RelationEntity, RelationRow,
    delete_all_caption, draw_relation_icon, empty_message, filter_relations,
    relation_icon_key, relation_identity, status_filter_kinds,
    suppress_action_label, suppress_action_tip, type_filter_kinds,
)


if _QT:
    _ENTER_KEYS = (Qt.Key.Key_Return, Qt.Key.Key_Enter)

    class _RelationsListFilter(QObject):
        """Leave + Delete on the list. Parented to the panel so it dies with it."""

        def __init__(self, panel):
            super().__init__(panel)
            self._panel = panel
            self._n_events = 0

        def eventFilter(self, obj, event):
            self._n_events += 1
            panel = self._panel
            try:
                lst = panel._list
                viewport = lst.viewport()
            except RuntimeError:
                return False
            if event.type() == QEvent.Type.KeyPress and int(
                    event.key()) == int(Qt.Key.Key_Delete):
                if obj in (lst, viewport) and panel.selected_rows():
                    panel.delete_requested.emit()
                    return True
            if (obj is lst and event.type() == QEvent.Type.KeyPress
                    and event.key() in _ENTER_KEYS):
                # The list has no Enter action. Stop the key here so the
                # main window does not read it as "finish the sketch".
                event.accept()
                return True
            if obj is viewport:
                if event.type() == QEvent.Type.Leave:
                    panel.row_hovered.emit(None)
                elif event.type() == QEvent.Type.MouseMove:
                    pos = event.position().toPoint()
                    item = lst.itemAt(pos)
                    row = (item.data(Qt.ItemDataRole.UserRole)
                           if item is not None else None)
                    panel.row_hovered.emit(
                        row if isinstance(row, RelationRow) else None)
            return False


    class _EntitiesListFilter(QObject):
        """Hover on the Entities sub-list. Parented to the panel."""

        def __init__(self, panel):
            super().__init__(panel)
            self._panel = panel

        def eventFilter(self, obj, event):
            panel = self._panel
            try:
                lst = panel._entities
                viewport = lst.viewport()
            except RuntimeError:
                return False
            if (obj is lst and event.type() == QEvent.Type.KeyPress
                    and event.key() in _ENTER_KEYS):
                # Same as the Relations list: Enter is not "finish the sketch".
                event.accept()
                return True
            if obj is not viewport:
                return False
            if event.type() == QEvent.Type.Leave:
                panel.entity_hovered.emit(None)
            elif event.type() == QEvent.Type.MouseMove:
                pos = event.position().toPoint()
                item = lst.itemAt(pos)
                name = (item.data(Qt.ItemDataRole.UserRole)
                        if item is not None else None)
                panel.entity_hovered.emit(
                    name if isinstance(name, str) and name else None)
            return False


    class _RowCaption(QLabel):
        """Row caption that gives way to the Status field.

        Cut on the right with "…" when the row is narrower than the
        caption; ``on_cut(full or None)`` hands the row tooltip the
        full caption while it is cut. Its width is Ignored, so the row's
        size hint is icon + Status + margins: no sideways scroll bar.
        """

        def __init__(self, text, on_cut=None, parent=None):
            super().__init__(parent)
            self.setTextFormat(Qt.TextFormat.PlainText)
            self.setText(text)
            self._full = text
            self._on_cut = on_cut
            self._cut = None
            self.setMinimumWidth(0)
            self.setSizePolicy(QSizePolicy.Policy.Ignored,
                               QSizePolicy.Policy.Preferred)

        def full_text(self) -> str:
            return self._full

        def _sync(self) -> None:
            shown = self.fontMetrics().elidedText(
                self._full, Qt.TextElideMode.ElideRight, self.width())
            if shown != self.text():
                super().setText(shown)
            cut = shown != self._full
            if cut != self._cut:
                self._cut = cut
                if self._on_cut is not None:
                    self._on_cut(self._full if cut else None)

        def resizeEvent(self, event):  # noqa: N802
            super().resizeEvent(event)
            self._sync()

        def changeEvent(self, event):  # noqa: N802
            super().changeEvent(event)
            if event.type() == QEvent.Type.FontChange:
                self._sync()

    class _RelationRowWidget(QWidget):
        """Caption plus a visible Status field. Mouse events stay on the list.

        Autofill covers the list delegate so the item's empty display
        text cannot show through (B1).
        """

        def __init__(self, row, parent=None, item=None):
            super().__init__(parent)
            self._item = item
            self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
            self.setAutoFillBackground(True)
            layout = QHBoxLayout(self)
            layout.setContentsMargins(4, 1, 6, 1)
            layout.setSpacing(8)
            caption = _RowCaption(row.caption, self._caption_cut)
            caption.setObjectName(
                'relationsRowCaptionSuppressed'
                if getattr(row, 'suppressed', False) else 'relationsRowCaption')
            status = QLabel(row.status)
            status.setObjectName('relationsRowStatus')
            layout.addWidget(caption, 1)
            layout.addWidget(status, 0)

        def _caption_cut(self, full) -> None:
            """The row tooltip is the full caption only while it is cut."""
            if self._item is None:
                return
            from kenforma.ui.drawing_context import plain_tooltip

            try:
                self._item.setData(Qt.ItemDataRole.ToolTipRole,
                                   plain_tooltip(full) if full else None)
            except RuntimeError:
                # list.clear() deleted the item; this row is going too.
                self._item = None


if _QT:
    class _DockEnterGuard(QObject):
        """Enter on the dock's combos, toggles and buttons stays in the dock.

        None of them takes Return / Enter, so the key went on to the main
        window and finished the sketch (or committed a mate). A button
        clicks, as Space does (once: a held key does not repeat it); a
        combo or a toggle only accepts the key.
        Parented to the panel so it dies with it.
        """

        def __init__(self, panel, buttons=()):
            super().__init__(panel)
            self._buttons = tuple(buttons)

        def eventFilter(self, obj, event):  # noqa: N802
            if (event.type() != QEvent.Type.KeyPress
                    or event.key() not in _ENTER_KEYS):
                return False
            if (obj in self._buttons and obj.isEnabled()
                    and not event.isAutoRepeat()):
                obj.click()
            event.accept()
            return True


class SketchRelationsPanel(QWidget if _QT else object):
    """Dock content: scope, status / type filters, list, Entities, Delete."""

    if _QT:
        row_hovered = pyqtSignal(object)
        entity_hovered = pyqtSignal(object)
        selection_changed = pyqtSignal(tuple)
        delete_requested = pyqtSignal()
        delete_all_requested = pyqtSignal()
        suppress_requested = pyqtSignal()
        replace_requested = pyqtSignal()
        filters_changed = pyqtSignal()

    def __init__(self, parent=None):
        if not _QT:                                # pragma: no cover
            raise ImportError('PyQt6 required')
        super().__init__(parent)
        self._all_rows: list[RelationRow] = []
        self._selected_names: frozenset[str] = frozenset()
        self._findings_stale = False
        self._overconstrained = False
        self._populating = False
        self._list_filter = None
        self._filter_list = None
        self._filter_viewport = None
        self._filter_installed = False
        self._entities_filter = None
        self._sketch_active = True
        self._replacement_pick = ''
        self._setup_ui()

    def _setup_ui(self):
        from kenforma.ui.theme import chrome_tokens, current_theme

        theme = current_theme()
        bg = theme.hex('panels')
        text = theme.hex('panel_text')
        sub = theme.hex('panel_text_secondary')
        accent = theme.hex('accent')
        # The app's disabled push-button ink (PR 4112). This sheet sets the
        # button colour, which beats the app rule, so repeat it here.
        muted = chrome_tokens(theme)['muted']
        self.setObjectName('relationsPanel')
        self.setAutoFillBackground(True)
        pal = self.palette()
        pal.setColor(QPalette.ColorRole.Window, QColor(bg))
        pal.setColor(QPalette.ColorRole.WindowText, QColor(text))
        self.setPalette(pal)
        self.setMinimumWidth(260)

        root = QVBoxLayout(self)
        root.setContentsMargins(8, 8, 8, 8)
        root.setSpacing(6)

        scope_row = QHBoxLayout()
        self._scope_selected = QPushButton(SCOPE_SELECTED)
        self._scope_all = QPushButton(SCOPE_ALL)
        self._scope_group = QButtonGroup(self)
        self._scope_group.setExclusive(True)
        for button in (self._scope_selected, self._scope_all):
            button.setCheckable(True)
            button.setFocusPolicy(Qt.FocusPolicy.NoFocus)
            self._scope_group.addButton(button)
            scope_row.addWidget(button)
        self._scope_all.setChecked(True)
        self._scope_group.buttonClicked.connect(self._on_filter_changed)
        root.addLayout(scope_row)

        self._status = QComboBox()
        self._status.setObjectName('relationsStatusFilter')
        for title, kind in status_filter_kinds():
            self._status.addItem(title, kind)
        self._status.currentIndexChanged.connect(self._on_filter_changed)
        root.addWidget(self._status)

        self._type = QComboBox()
        self._type.setObjectName('relationsTypeFilter')
        for title, kind in type_filter_kinds():
            self._type.addItem(title, kind)
        self._type.currentIndexChanged.connect(self._on_filter_changed)
        root.addWidget(self._type)

        self._empty = QLabel(EMPTY_ALL)
        self._empty.setObjectName('relationsEmpty')
        self._empty.setWordWrap(True)
        self._empty.setAlignment(Qt.AlignmentFlag.AlignCenter)
        root.addWidget(self._empty)

        self._list = QListWidget()
        self._list.setObjectName('relationsList')
        self._list.setSelectionMode(
            QAbstractItemView.SelectionMode.ExtendedSelection)
        self._list.setMouseTracking(True)
        self._list.viewport().setMouseTracking(True)
        self._list.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self._list.itemSelectionChanged.connect(self._on_selection_changed)
        self._list.itemEntered.connect(self._on_item_entered)
        root.addWidget(self._list, 1)
        self._install_list_filter()

        self._entities_label = QLabel('Entities')
        self._entities_label.setObjectName('relationsEntitiesLabel')
        self._entities = QListWidget()
        self._entities.setObjectName('relationsEntities')
        self._entities.setMouseTracking(True)
        self._entities.viewport().setMouseTracking(True)
        self._entities.setFocusPolicy(Qt.FocusPolicy.ClickFocus)
        self._entities.setMaximumHeight(96)
        root.addWidget(self._entities_label)
        root.addWidget(self._entities)
        self._entities_filter = _EntitiesListFilter(self)
        self._entities.viewport().installEventFilter(self._entities_filter)
        self._entities.installEventFilter(self._entities_filter)
        self._entities_label.hide()
        self._entities.hide()

        footer = QVBoxLayout()
        footer.setSpacing(4)
        actions = QHBoxLayout()
        actions.setSpacing(4)
        more = QHBoxLayout()
        more.setSpacing(4)
        self._delete = QPushButton(DELETE_LABEL)
        self._delete.setObjectName('relationsDelete')
        self._delete.setToolTip(TIP_DELETE)
        self._delete.clicked.connect(self.delete_requested.emit)
        self._delete_all = QPushButton(DELETE_ALL_LABEL)
        self._delete_all.setObjectName('relationsDeleteAll')
        self._delete_all.setToolTip(TIP_DELETE_ALL)
        self._delete_all.clicked.connect(self.delete_all_requested.emit)
        self._suppress = QPushButton(SUPPRESS_LABEL)
        self._suppress.setObjectName('relationsSuppress')
        self._suppress.setToolTip(TIP_SUPPRESS)
        self._suppress.clicked.connect(self.suppress_requested.emit)
        self._replace = QPushButton(REPLACE_LABEL)
        self._replace.setObjectName('relationsReplace')
        self._replace.setToolTip(TIP_REPLACE)
        self._replace.clicked.connect(self.replace_requested.emit)
        for button in (
                self._delete, self._delete_all, self._suppress, self._replace):
            button.setMinimumWidth(0)
            button.setSizePolicy(
                QSizePolicy.Policy.Minimum, QSizePolicy.Policy.Fixed)
        actions.addWidget(self._delete)
        actions.addWidget(self._delete_all)
        more.addWidget(self._suppress)
        more.addWidget(self._replace)
        self._footer_actions = actions
        self._footer_more = more
        buttons = (
            self._delete, self._delete_all, self._suppress, self._replace)
        self._enter_guard = _DockEnterGuard(self, buttons)
        for widget in (
                self._status, self._type,
                self._scope_selected, self._scope_all, *buttons):
            widget.installEventFilter(self._enter_guard)
        footer.addLayout(actions)
        footer.addLayout(more)
        root.addLayout(footer)

        self.setStyleSheet(f"""
            QWidget#relationsPanel {{
                background: {bg};
                color: {text};
            }}
            QLabel {{
                color: {sub};
            }}
            QListWidget {{
                background: {bg};
                color: {text};
                border: 1px solid {sub};
            }}
            QListWidget::item:selected {{
                background: {accent};
                color: {bg};
            }}
            QPushButton {{
                color: {text};
                background: {bg};
                border: 1px solid {sub};
                padding: 4px 8px;
            }}
            QPushButton:checked {{
                background: {accent};
                color: {bg};
            }}
            QPushButton:disabled {{
                color: {muted};
            }}
            QComboBox {{
                color: {text};
                background: {bg};
                border: 1px solid {sub};
                padding: 2px 6px;
            }}
            QLabel#relationsRowCaptionSuppressed {{
                color: {sub};
                font-style: italic;
            }}
        """)
        self._apply_empty()

    def _install_list_filter(self) -> None:
        if self._list_filter is None:
            self._list_filter = _RelationsListFilter(self)
        self._uninstall_list_filter()
        try:
            lst = self._list
            viewport = lst.viewport()
        except RuntimeError:
            return
        filt = self._list_filter
        lst.installEventFilter(filt)
        viewport.installEventFilter(filt)
        self._filter_list = lst
        self._filter_viewport = viewport
        self._filter_installed = True

    def _uninstall_list_filter(self) -> None:
        filt = self._list_filter
        if filt is None:
            return
        lst = self._filter_list
        viewport = self._filter_viewport
        try:
            if lst is None:
                lst = self._list
            if viewport is None and lst is not None:
                viewport = lst.viewport()
            if lst is not None:
                lst.removeEventFilter(filt)
            if viewport is not None:
                viewport.removeEventFilter(filt)
        except RuntimeError:
            pass
        self._filter_installed = False

    def closeEvent(self, event):
        self._uninstall_list_filter()
        super().closeEvent(event)

    def hideEvent(self, event):
        self._uninstall_list_filter()
        super().hideEvent(event)

    def showEvent(self, event):
        self._install_list_filter()
        super().showEvent(event)

    def scope(self) -> str:
        if self._scope_selected.isChecked():
            return SCOPE_SELECTED
        return SCOPE_ALL

    def set_scope(self, scope: str) -> None:
        selected = scope == SCOPE_SELECTED
        self._scope_group.blockSignals(True)
        self._scope_selected.setChecked(selected)
        self._scope_all.setChecked(not selected)
        self._scope_group.blockSignals(False)
        keep = {relation_identity(row) for row in self.selected_rows()}
        self._rebuild(keep)

    def status_kind(self) -> str:
        data = self._status.currentData()
        return str(data or '')

    def set_status_kind(self, kind: str) -> None:
        self._status.blockSignals(True)
        matched = False
        for index in range(self._status.count()):
            if str(self._status.itemData(index) or '') == str(kind or ''):
                self._status.setCurrentIndex(index)
                matched = True
                break
        if not matched:
            self._status.setCurrentIndex(0)
        self._status.blockSignals(False)
        keep = {relation_identity(row) for row in self.selected_rows()}
        self._rebuild(keep)

    def type_kind(self) -> str:
        data = self._type.currentData()
        return str(data or '')

    def set_type_kind(self, kind: str) -> None:
        self._type.blockSignals(True)
        matched = False
        for index in range(self._type.count()):
            if str(self._type.itemData(index) or '') == str(kind or ''):
                self._type.setCurrentIndex(index)
                matched = True
                break
        if not matched:
            self._type.setCurrentIndex(0)
        self._type.blockSignals(False)
        keep = {relation_identity(row) for row in self.selected_rows()}
        self._rebuild(keep)

    def clear(self) -> None:
        self.set_rows(())
        self.set_scope(SCOPE_ALL)
        self.set_status_kind('')
        self.set_type_kind('')

    def set_rows(
        self, rows, selected_names=(), *, keep_selection=True,
        findings_stale=None, overconstrained=None,
    ) -> None:
        """Replace the backing list and re-apply the current filters."""
        self._all_rows = list(rows or ())
        self._selected_names = frozenset(selected_names or ())
        if findings_stale is not None:
            self._findings_stale = bool(findings_stale)
        if overconstrained is not None:
            self._overconstrained = bool(overconstrained)
        keep = (
            {relation_identity(row) for row in self.selected_rows()}
            if keep_selection else set()
        )
        self._rebuild(keep)

    def set_findings_stale(self, stale: bool, *, overconstrained=None) -> None:
        """S1: Over-defining is out of date until live findings return."""
        self._findings_stale = bool(stale)
        if overconstrained is not None:
            self._overconstrained = bool(overconstrained)
        self._apply_empty()

    def set_selected_names(self, names) -> None:
        self._selected_names = frozenset(names or ())
        keep = {relation_identity(row) for row in self.selected_rows()}
        self._rebuild(keep)

    def visible_rows(self) -> list[RelationRow]:
        return filter_relations(
            self._all_rows,
            scope=self.scope(),
            selected_names=self._selected_names,
            kind=self.type_kind(),
            status=self.status_kind(),
        )

    def set_sketch_active(self, active: bool) -> None:
        self._sketch_active = bool(active)
        self._sync_buttons()

    def selected_entity_name(self) -> str:
        """The Entities-list pick, or ``''`` when none."""
        item = self._entities.currentItem()
        if item is None:
            return ''
        name = item.data(Qt.ItemDataRole.UserRole)
        return name if isinstance(name, str) else ''

    def replacement_pick(self) -> str:
        """Canvas pick waiting to replace an operand, or ``''``."""
        return str(getattr(self, '_replacement_pick', '') or '')

    def set_replacement_pick(self, name: str) -> None:
        """Keep the row selected; a canvas pick becomes the Replace candidate."""
        self._replacement_pick = str(name or '')
        self._sync_buttons()

    def selected_rows(self) -> list[RelationRow]:
        rows = []
        for item in self._list.selectedItems():
            row = item.data(Qt.ItemDataRole.UserRole)
            if isinstance(row, RelationRow):
                rows.append(row)
        return rows

    def select_relation(self, hit, *, additive: bool = False) -> None:
        """Select the row for ``hit.relation_id``. Clears when ``hit`` is None."""
        if hit is None:
            self._list.clearSelection()
            return
        key = relation_identity(hit)
        self._populating = True
        try:
            if not additive:
                self._list.clearSelection()
            matched = False
            for index in range(self._list.count()):
                item = self._list.item(index)
                row = item.data(Qt.ItemDataRole.UserRole)
                if isinstance(row, RelationRow) and relation_identity(row) == key:
                    item.setSelected(True)
                    self._list.setCurrentItem(item)
                    matched = True
                    break
            if not matched and not additive:
                self._list.clearSelection()
        finally:
            self._populating = False

    def _on_filter_changed(self, *_args) -> None:
        keep = {relation_identity(row) for row in self.selected_rows()}
        self._rebuild(keep)
        self.filters_changed.emit()

    def _on_selection_changed(self) -> None:
        self._sync_buttons()
        self._sync_entities()
        if self._populating:
            return
        self.selection_changed.emit(tuple(self.selected_rows()))

    def _on_item_entered(self, item) -> None:
        row = item.data(Qt.ItemDataRole.UserRole) if item is not None else None
        self.row_hovered.emit(row if isinstance(row, RelationRow) else None)

    def _rebuild(self, keep_keys) -> None:
        before = {relation_identity(row) for row in self.selected_rows()}
        visible = self.visible_rows()
        self._populating = True
        try:
            self._list.clear()
            for row in visible:
                item = QListWidgetItem(self._row_icon(row), '')
                item.setData(Qt.ItemDataRole.UserRole, row)
                access = row.caption
                if getattr(row, 'suppressed', False):
                    access = f'{access} (suppressed)'
                item.setData(Qt.ItemDataRole.AccessibleTextRole, access)
                self._list.addItem(item)
                widget = _RelationRowWidget(row, item=item)
                item.setSizeHint(widget.sizeHint())
                self._list.setItemWidget(item, widget)
                if relation_identity(row) in keep_keys:
                    item.setSelected(True)
        finally:
            self._populating = False
        self._apply_empty()
        self._sync_buttons()
        self._sync_entities()
        after = {relation_identity(row) for row in self.selected_rows()}
        if before != after:
            self.selection_changed.emit(tuple(self.selected_rows()))

    def _stale_empty(self) -> bool:
        if not self._findings_stale:
            return False
        if (self.status_kind() == KIND_OVER_DEFINING
                or self.type_kind() == KIND_OVER_DEFINING):
            return True
        return bool(self._overconstrained)

    def _apply_empty(self) -> None:
        empty = self._list.count() == 0
        self._empty.setText(empty_message(
            self.scope(), self.type_kind(),
            stale=empty and self._stale_empty(),
            status=self.status_kind(),
        ))
        self._empty.setVisible(empty)
        self._list.setVisible(not empty)

    def _sync_entities(self) -> None:
        rows = self.selected_rows()
        show = len(rows) == 1
        self._entities_label.setVisible(show)
        self._entities.setVisible(show)
        self._entities.clear()
        if not show:
            self.entity_hovered.emit(None)
            return
        for entity in getattr(rows[0], 'entities', ()) or ():
            if isinstance(entity, RelationEntity):
                item = QListWidgetItem(entity.caption)
                item.setData(Qt.ItemDataRole.UserRole, entity.name)
            else:
                name = str(getattr(entity, 'name', entity) or '')
                item = QListWidgetItem(name)
                item.setData(Qt.ItemDataRole.UserRole, name)
            self._entities.addItem(item)

    def _sync_buttons(self) -> None:
        selected = self.selected_rows()
        active = bool(self._sketch_active)
        live = sum(
            1 for row in self.visible_rows()
            if not getattr(row, 'suppressed', False))
        self._delete.setEnabled(bool(selected) and active)
        self._delete_all.setEnabled(live > 0 and active)
        self._delete_all.setText(delete_all_caption(live))
        self._suppress.setEnabled(bool(selected) and active)
        self._suppress.setText(suppress_action_label(selected))
        self._suppress.setToolTip(suppress_action_tip(selected))
        replace_ready = False
        replace_tip = TIP_REPLACE_NEED_PICK
        if len(selected) == 1 and active:
            names = set(getattr(selected[0], 'entity_names', ()) or ())
            pick = self.replacement_pick()
            if pick and pick not in names:
                replace_ready = True
                replace_tip = TIP_REPLACE
        self._replace.setEnabled(replace_ready)
        self._replace.setToolTip(replace_tip)

    def _row_icon(self, row: RelationRow) -> QIcon:
        return QIcon(self._row_pixmap(row))

    def _row_pixmap(self, row: RelationRow) -> QPixmap:
        return relation_row_pixmap(
            getattr(row, 'kind', ''), getattr(row, 'letter', ''))

    def _letter_pixmap(self, letter: str) -> QPixmap:
        """Centered letter on the same 16 px field as a row icon."""
        pm = QPixmap(16, 16)
        pm.fill(QColor(SURFACE))
        painter = QPainter(pm)
        painter.setPen(QColor(SUBTEXT0))
        painter.drawText(
            pm.rect(), int(Qt.AlignmentFlag.AlignCenter), letter)
        painter.end()
        return pm


def relation_row_pixmap(kind: str, letter: str, size: int = 16) -> QPixmap:
    """Panel row icon: shared ``draw_relation_icon`` stroke or box."""
    pm = QPixmap(size, size)
    pm.fill(QColor(SURFACE))
    painter = QPainter(pm)
    ink = QColor(SUBTEXT0)
    draw_relation_icon(
        painter, pm.rect(), relation_icon_key(kind), ink, letter=letter)
    painter.end()
    return pm


class AddRelationsPreview(QWidget if _QT else object):
    """Tick list of inferred relations. Apply writes nothing; the window does."""

    if _QT:
        apply_requested = pyqtSignal()
        cancelled = pyqtSignal()

    def __init__(self, parent=None):
        if not _QT:                                # pragma: no cover
            raise ImportError('PyQt6 required')
        super().__init__(parent)
        self._proposals: list[AutoRelationProposal] = []
        self._setup_ui()

    def _setup_ui(self) -> None:
        from kenforma.ui.theme import chrome_tokens, current_theme

        theme = current_theme()
        bg = theme.hex('panels')
        text = theme.hex('panel_text')
        sub = theme.hex('panel_text_secondary')
        accent = theme.hex('accent')
        # The app's disabled push-button ink (PR 4112). This sheet sets the
        # button colour, which beats the app rule, so repeat it here.
        muted = chrome_tokens(theme)['muted']
        self.setObjectName('autoRelationsPreview')
        self.setAutoFillBackground(True)
        pal = self.palette()
        pal.setColor(QPalette.ColorRole.Window, QColor(bg))
        pal.setColor(QPalette.ColorRole.WindowText, QColor(text))
        self.setPalette(pal)

        root = QVBoxLayout(self)
        root.setContentsMargins(8, 8, 8, 8)
        root.setSpacing(6)

        self._hint = QLabel(AUTO_RELATIONS_PREVIEW_HINT)
        self._hint.setObjectName('autoRelationsHint')
        self._hint.setWordWrap(True)
        self._hint.setToolTip(AUTO_RELATIONS_HINT_TOOLTIP)
        root.addWidget(self._hint)

        self._empty = QLabel(EMPTY_AUTO_RELATIONS)
        self._empty.setObjectName('autoRelationsEmpty')
        self._empty.setWordWrap(True)
        self._empty.setAlignment(Qt.AlignmentFlag.AlignCenter)
        root.addWidget(self._empty)

        self._list = QListWidget()
        self._list.setObjectName('autoRelationsList')
        self._list.itemChanged.connect(self._sync_apply)
        root.addWidget(self._list, 1)

        footer = QHBoxLayout()
        self._select_all = QPushButton(SELECT_ALL_AUTO_RELATIONS_LABEL)
        self._select_all.setObjectName('autoRelationsSelectAll')
        self._select_all.setAutoDefault(False)
        self._select_all.clicked.connect(self._tick_all)
        self._select_none = QPushButton(SELECT_NONE_AUTO_RELATIONS_LABEL)
        self._select_none.setObjectName('autoRelationsSelectNone')
        self._select_none.setAutoDefault(False)
        self._select_none.clicked.connect(self._tick_none)
        footer.addWidget(self._select_all)
        footer.addWidget(self._select_none)
        footer.addStretch(1)
        self._cancel = QPushButton(CANCEL_AUTO_RELATIONS_LABEL)
        self._cancel.setObjectName('autoRelationsCancel')
        self._cancel.clicked.connect(self.cancelled.emit)
        self._apply = QPushButton(APPLY_AUTO_RELATIONS_LABEL)
        self._apply.setObjectName('autoRelationsApply')
        self._apply.setDefault(True)
        self._apply.clicked.connect(self.apply_requested.emit)
        footer.addWidget(self._cancel)
        footer.addWidget(self._apply)
        root.addLayout(footer)

        self.setStyleSheet(f"""
            QWidget#autoRelationsPreview {{
                background: {bg};
                color: {text};
            }}
            QLabel {{
                color: {sub};
            }}
            QListWidget {{
                background: {bg};
                color: {text};
                border: 1px solid {sub};
            }}
            QListWidget::item:selected {{
                background: {accent};
                color: {bg};
            }}
            QPushButton {{
                color: {text};
                background: {bg};
                border: 1px solid {sub};
                padding: 4px 8px;
            }}
            QPushButton:disabled {{
                color: {muted};
            }}
        """)
        self.set_proposals(())

    def set_proposals(self, proposals) -> None:
        self._proposals = list(proposals or ())
        self._list.blockSignals(True)
        try:
            self._list.clear()
            for item in self._proposals:
                row = QListWidgetItem(item.caption)
                row.setFlags(
                    row.flags() | Qt.ItemFlag.ItemIsUserCheckable)
                row.setCheckState(Qt.CheckState.Checked)
                row.setData(Qt.ItemDataRole.UserRole, item)
                row.setIcon(QIcon(relation_row_pixmap(item.kind, '')))
                self._list.addItem(row)
        finally:
            self._list.blockSignals(False)
        empty = not self._proposals
        self._empty.setVisible(empty)
        self._list.setVisible(not empty)
        self._sync_apply()

    def checked_proposals(self) -> tuple[AutoRelationProposal, ...]:
        chosen: list[AutoRelationProposal] = []
        for index in range(self._list.count()):
            row = self._list.item(index)
            if row is None or row.checkState() != Qt.CheckState.Checked:
                continue
            item = row.data(Qt.ItemDataRole.UserRole)
            if isinstance(item, AutoRelationProposal):
                chosen.append(item)
        return tuple(chosen)

    def _set_all_checked(self, checked: bool) -> None:
        state = Qt.CheckState.Checked if checked else Qt.CheckState.Unchecked
        self._list.blockSignals(True)
        try:
            for index in range(self._list.count()):
                row = self._list.item(index)
                if row is not None:
                    row.setCheckState(state)
        finally:
            self._list.blockSignals(False)
        self._sync_apply()

    def _tick_all(self) -> None:
        self._set_all_checked(True)

    def _tick_none(self) -> None:
        self._set_all_checked(False)

    def _sync_apply(self, *_args) -> None:
        self._apply.setEnabled(bool(self.checked_proposals()))


class AddRelationsAutomaticallyDialog(QDialog if _QT else object):
    """Modal preview for ``Add Relations Automatically``."""

    def __init__(self, proposals, parent=None):
        if not _QT:                                # pragma: no cover
            raise ImportError('PyQt6 required')
        super().__init__(parent)
        self.setObjectName('autoRelationsDialog')
        self.setWindowTitle(ADD_RELATIONS_AUTOMATICALLY_LABEL)
        self.setMinimumWidth(320)
        self.setMinimumHeight(280)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        self._preview = AddRelationsPreview(self)
        self._preview.set_proposals(proposals)
        self._preview.apply_requested.connect(self.accept)
        self._preview.cancelled.connect(self.reject)
        layout.addWidget(self._preview)

    def checked_proposals(self) -> tuple[AutoRelationProposal, ...]:
        return self._preview.checked_proposals()


__all__ = (
    'AddRelationsAutomaticallyDialog',
    'AddRelationsPreview',
    'SketchRelationsPanel',
    'relation_row_pixmap',
)
