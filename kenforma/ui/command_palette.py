"""
kenforma.ui.command_palette
===========================
Ctrl+K / viewport ``S`` command palette — the long tail of tools
already in the app. Save stays ``Ctrl+S``.

The catalog and the filter live in :mod:`kenforma.ui.primary_chrome`
so Decision 5 can pin empty-state / shortcut strings without a
display. This widget only paints the list and fires the chosen
command.

A blank query paints at most eight rows — recent commands, then
mode defaults — and a final "All commands…" row. Typing searches
the whole catalog, including Drawing "Mark as" rows.

Non-modal on purpose: ``tests/test_ui_mainwindow.py`` patches
``QDialog.exec`` so a blocking palette would silently no-op in
that file's fixture. ``show()`` is also the Linear / Raycast feel.

What this slice is not
----------------------
* A ribbon. Overflow lives here; the primary toolbar stays ≤12.
* Chat-exec AI. JARVIS stays the closed named-tool loop.
"""

from __future__ import annotations

from dataclasses import KW_ONLY, dataclass
from typing import Callable, Optional

from kenforma.ui.product_extrude_conditions import (
    CUT_CONDITIONS_KEYWORDS,
    EXTRUDE_CONDITIONS_KEYWORDS,
)
from kenforma.ui.primary_chrome import (
    ALL_COMMANDS_KEY,
    ALL_COMMANDS_TITLE,
    COMMAND_REGISTRY,
    MODE_SOLID,
    PALETTE_EMPTY,
    PALETTE_PLACEHOLDER,
    PALETTE_TITLE,
    REPAIR_SKETCH_KEYWORDS,
    CommandSpec,
    empty_query_commands,
    filter_commands,
    remember_recent_command,
    spec_should_grey,
    spec_should_hide,
)

try:
    from PyQt6.QtCore import Qt, pyqtSignal
    from PyQt6.QtGui import QFontMetrics, QKeyEvent
    from PyQt6.QtWidgets import (
        QDialog, QLabel, QLineEdit, QListWidget, QListWidgetItem,
        QVBoxLayout,
    )
    _QT = True
except ImportError:                                # pragma: no cover
    _QT = False


_BG = '#1e1e2e'
_MANTLE = '#181825'
_OVERLAY = '#313244'
_TEXT = '#cdd6f4'
_SUBTEXT = '#6c7086'
_BLUE = '#89b4fa'

#: Harvest aliases for View ▸ Configurations. The catalog row in
#: ``primary_chrome`` carries the same words so Ctrl+K finds the
#: dock by "config" / "variant" as well as the menu caption.
CONFIGURATION_KEYWORDS = (
    'configuration', 'config', 'variant', 'table', 'manager',
)
#: Harvest aliases for View ▸ Exploded Views. The catalog row in
#: ``primary_chrome`` carries the same words so Ctrl+K finds the
#: dock by "explode" / "animate" as well as the menu caption.
EXPLODE_KEYWORDS = (
    'explode', 'exploded', 'collapse', 'animate', 'burst',
)
#: Harvest aliases for Drawing ▸ Check Drawing.
CHECK_DRAWING_KEYWORDS = (
    'check drawing', 'findings', 'coverage', 'release',
)
#: Harvest aliases for Features ▸ Wrap…. Ctrl+K finds the command
#: by "emboss" / "deboss" / "stamp" as well as the menu caption.
WRAP_KEYWORDS = (
    'wrap', 'emboss', 'deboss', 'stamp',
)
#: Harvest aliases for Features ▸ Boundary Boss….
BOUNDARY_KEYWORDS = (
    'boundary', 'boss', 'loft', 'dir1', 'dir2', 'guide', 'profiles',
)
_MONO = (
    "'JetBrains Mono', 'Cascadia Code', 'Consolas', "
    "'Courier New', monospace"
)
#: Visible when a feature-local command raises at activation.
_PRODUCT_RUN_REFUSAL = 'That command failed. The palette is still open.'


@dataclass
class BoundCommand:
    """A catalog row wired to something the window can fire."""

    spec: CommandSpec
    trigger: Callable[[], None]
    #: The QAction this row fires, when it has one. Dedupe uses it so
    #: "Command" and "Command palette" collapse to a single trigger.
    source: object = None
    _: KW_ONLY
    #: Optional grey-row sentence from a feature-local provider.
    disabled_reason: Callable[..., str] | str | None = None
    #: Fully qualified provider module, set only for product-command rows.
    provider: str = ''


class CommandPalette(QDialog if _QT else object):
    """Searchable list of already-available commands."""

    if _QT:
        command_chosen = pyqtSignal(str)

    def __init__(self, parent=None):
        if not _QT:                                # pragma: no cover
            raise ImportError('PyQt6 required')
        super().__init__(parent)
        self.setObjectName('commandPalette')
        self.setWindowTitle(PALETTE_TITLE)
        self.setModal(False)
        self.setWindowFlags(
            Qt.WindowType.Dialog
            | Qt.WindowType.FramelessWindowHint
        )
        self.resize(520, 380)
        self._bound: list[BoundCommand] = []
        self._visible: list[BoundCommand] = []
        self._recent_keys: list[str] = []
        self._recent_provider: Optional[Callable[[], list]] = None
        self._mode_provider: Optional[Callable[[], str]] = None
        self._ran_listener: Optional[Callable[[str], None]] = None
        self._show_all = False
        self._build()

    def _build(self) -> None:
        self.setStyleSheet(
            f'QDialog#commandPalette {{'
            f' background-color: {_BG}; color: {_TEXT};'
            f' border: 1px solid {_OVERLAY}; border-radius: 6px; }}'
            f'QLineEdit#commandPaletteQuery {{'
            f' background-color: {_MANTLE}; color: {_TEXT};'
            f' border: 1px solid {_OVERLAY}; border-radius: 4px;'
            f' padding: 8px 10px; font-size: 13px;'
            f" font-family: {_MONO}; }}"
            f'QListWidget#commandPaletteList {{'
            f' background-color: {_BG}; color: {_TEXT};'
            f' border: none; outline: none; font-size: 12px;'
            f" font-family: {_MONO}; }}"
            f'QListWidget#commandPaletteList::item {{'
            f' padding: 6px 10px; }}'
            f'QListWidget#commandPaletteList::item:selected {{'
            f' background-color: {_OVERLAY}; color: {_BLUE}; }}'
            f'QLabel#commandPaletteEmpty {{'
            f' color: {_SUBTEXT}; padding: 16px 12px; font-size: 12px;'
            f" font-family: {_MONO}; }}"
            f'QLabel#commandPaletteStatus {{'
            f' color: {_SUBTEXT}; padding: 4px 10px; font-size: 11px;'
            f" font-family: {_MONO}; }}"
        )
        layout = QVBoxLayout(self)
        layout.setContentsMargins(8, 8, 8, 8)
        layout.setSpacing(6)

        self._query = QLineEdit(self)
        self._query.setObjectName('commandPaletteQuery')
        self._query.setPlaceholderText(PALETTE_PLACEHOLDER)
        self._query.setClearButtonEnabled(True)
        self._query.textChanged.connect(self._on_query)
        self._query.returnPressed.connect(self._activate_current)
        layout.addWidget(self._query)

        self._list = QListWidget(self)
        self._list.setObjectName('commandPaletteList')
        self._list.setHorizontalScrollBarPolicy(
            Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self._list.setTextElideMode(Qt.TextElideMode.ElideRight)
        self._list.itemActivated.connect(lambda _item: self._activate_current())
        layout.addWidget(self._list, 1)

        self._empty = QLabel(PALETTE_EMPTY, self)
        self._empty.setObjectName('commandPaletteEmpty')
        self._empty.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._empty.hide()
        layout.addWidget(self._empty)

        self._status = QLabel('', self)
        self._status.setObjectName('commandPaletteStatus')
        self._status.hide()
        layout.addWidget(self._status)

    def set_commands(self, bound: list[BoundCommand]) -> None:
        self._bound = list(bound)
        self._on_query(self._query.text())

    def set_recent_provider(self, provider: Callable[[], list] | None) -> None:
        """Most-recent-first keys. The window reads these from QSettings."""
        self._recent_provider = provider

    def set_mode_provider(self, provider: Callable[[], str] | None) -> None:
        """Part / sketch / mate / drawing, from the window's current mode."""
        self._mode_provider = provider

    def set_ran_listener(self, listener: Callable[[str], None] | None) -> None:
        """Called with the command key after the user runs a row."""
        self._ran_listener = listener

    def open_palette(self) -> None:
        """Show, clear the query, focus the field.

        A blank field starts on the shortlist. "All commands…" is a
        one-shot browse of the catalog, not the next open.
        """
        self._show_all = False
        self._clear_refusal()
        self._query.clear()
        self._on_query('')
        if self.parent() is not None:
            geo = self.parent().geometry()
            x = geo.x() + max(0, (geo.width() - self.width()) // 2)
            y = geo.y() + max(40, geo.height() // 6)
            self.move(x, y)
        self.show()
        self.raise_()
        self.activateWindow()
        self._query.setFocus(Qt.FocusReason.ShortcutFocusReason)

    def query_text(self) -> str:
        return self._query.text()

    def visible_titles(self) -> list[str]:
        return [row.spec.title for row in self._visible]

    def refusal_text(self) -> str:
        """Visible activation-refusal line, or empty."""
        if not getattr(self, '_status', None) or not self._status.isVisible():
            return ''
        return self._status.text()

    def _clear_refusal(self) -> None:
        status = getattr(self, '_status', None)
        if status is None:
            return
        status.hide()
        status.setText('')

    def _show_run_refusal(self) -> None:
        self._status.setText(_PRODUCT_RUN_REFUSAL)
        self._status.show()

    def _recent_keys_now(self) -> list[str]:
        if self._recent_provider is None:
            return list(self._recent_keys)
        raw = self._recent_provider()
        return list(raw or [])

    def _mode_now(self) -> str:
        if self._mode_provider is None:
            return MODE_SOLID
        return self._mode_provider() or MODE_SOLID

    def _rows_for(self, hits: list[CommandSpec]) -> list[BoundCommand]:
        by_key = {row.spec.key: row for row in self._bound}
        # Harvested extras share titles; fall back to identity on spec.
        by_spec = {id(row.spec): row for row in self._bound}
        window = self.parent()
        visible: list[BoundCommand] = []
        for spec in hits:
            row = by_key.get(spec.key)
            if row is None or row.spec is not spec:
                row = by_spec.get(id(spec))
            if row is None:
                continue
            if spec_should_hide(row.spec, window, row.source):
                continue
            visible.append(row)
        return visible

    def _all_commands_row(self) -> BoundCommand:
        spec = CommandSpec(ALL_COMMANDS_KEY, ALL_COMMANDS_TITLE)
        return BoundCommand(spec=spec, trigger=lambda: None)

    def _on_query(self, text: str) -> None:
        self._clear_refusal()
        specs = [row.spec for row in self._bound]
        needle = (text or '').strip()
        if needle:
            self._show_all = False
            self._visible = self._rows_for(filter_commands(text, specs))
            self._rebuild_list()
            return
        if self._show_all:
            self._visible = self._rows_for(filter_commands('', specs))
            self._rebuild_list()
            return
        short = empty_query_commands(
            specs, self._recent_keys_now(), self._mode_now())
        self._visible = self._rows_for(short)
        self._visible.append(self._all_commands_row())
        self._rebuild_list()

    def _rebuild_list(self) -> None:
        self._list.clear()
        empty = not self._visible
        self._empty.setVisible(empty)
        self._empty.setText(PALETTE_EMPTY)
        self._list.setVisible(not empty)
        if empty:
            return
        window = self.parent()
        from kenforma.ui.sketch_flyouts import palette_disabled_reason
        for row in self._visible:
            shortcut = row.spec.shortcut
            label = row.spec.title
            if shortcut:
                label = f'{label}    {shortcut}'
            item = QListWidgetItem(label)
            item.setData(Qt.ItemDataRole.UserRole, row.spec.key)
            reason = palette_disabled_reason(row.spec.key, window)
            extra = getattr(row, 'disabled_reason', None)
            if not reason and extra is not None:
                if callable(extra):
                    reason = extra(window) or ''
                else:
                    reason = str(extra)
            if spec_should_grey(row.spec, window, row.source):
                item.setForeground(Qt.GlobalColor.gray)
                item.setData(Qt.ItemDataRole.UserRole + 1, False)
                if reason:
                    item.setText(self._elide_row_text(f'{label}    {reason}'))
                    item.setToolTip(reason)
            self._list.addItem(item)
        self._list.setCurrentRow(0)

    def _row_text_available_width(self) -> int:
        """Viewport minus the 10px item padding on each side.

        An unshown palette reports a tiny viewport; the shipped dialog
        is 520px with 8px margins, so fall back to that until shown.
        """
        viewport = self._list.viewport()
        width = int(viewport.width()) if viewport is not None else 0
        if not self.isVisible() or width <= 0:
            width = max(0, int(self.width()) - 16)
        return max(0, width - 20)

    def _elide_row_text(self, text: str) -> str:
        """Fit ``text`` in the list, with a trailing ellipsis when it does not."""
        metrics = QFontMetrics(self._list.font())
        available = self._row_text_available_width()
        if available <= 0 or metrics.horizontalAdvance(text) <= available:
            return text
        return metrics.elidedText(
            text, Qt.TextElideMode.ElideRight, available)

    def _activate_current(self) -> None:
        row = self._list.currentRow()
        if row < 0 or row >= len(self._visible):
            return
        chosen = self._visible[row]
        if chosen.spec.key == ALL_COMMANDS_KEY:
            self._show_all = True
            self._on_query(self._query.text())
            self._query.setFocus(Qt.FocusReason.OtherFocusReason)
            return
        source = chosen.source
        if _visible_but_disabled(source) or spec_should_grey(
                chosen.spec, self.parent(), source):
            # Qt ignores trigger() on a disabled action. Logging it
            # first would record a command that did not run.
            return
        if getattr(chosen, 'provider', ''):
            self._activate_product_command(chosen)
            return
        self._recent_keys = remember_recent_command(
            self._recent_keys_now(), chosen.spec.key)
        listener = self._ran_listener
        self.command_chosen.emit(chosen.spec.key)
        # Undo / Redo read focus. Hide after they run so the
        # search field is still the current widget and the
        # window uses the pane remembered when Ctrl+K opened.
        delay_hide = chosen.spec.id in ('undo', 'redo')
        if not delay_hide:
            self.hide()
        if listener is not None:
            listener(chosen.spec.key)
        chosen.trigger()
        if delay_hide:
            self.hide()

    def _activate_product_command(self, chosen: BoundCommand) -> None:
        """Run a feature-local row; a raise must not close the palette."""
        from kenforma.ui.product_command_loader import _log_provider_failure

        origin = chosen.provider or chosen.spec.key
        try:
            chosen.trigger()
        except Exception as exc:
            _log_provider_failure(origin, exc, stage='run')
            self._show_run_refusal()
            if not self.isVisible():
                self.show()
            return
        self._recent_keys = remember_recent_command(
            self._recent_keys_now(), chosen.spec.key)
        listener = self._ran_listener
        self.command_chosen.emit(chosen.spec.key)
        if listener is not None:
            listener(chosen.spec.key)
        self.hide()

    def keyPressEvent(self, event: QKeyEvent) -> None:  # noqa: N802
        key = event.key()
        if key == Qt.Key.Key_Escape:
            self.hide()
            event.accept()
            return
        # Up/Down move the row, including "All commands…", while the
        # field has the keys. The list widget handles its own arrows
        # once it has focus, so this does not step twice.
        if key in (Qt.Key.Key_Down, Qt.Key.Key_Up) and not self._list.hasFocus():
            count = self._list.count()
            if count:
                current = self._list.currentRow()
                if current < 0:
                    current = 0
                delta = 1 if key == Qt.Key.Key_Down else -1
                self._list.setCurrentRow((current + delta) % count)
            event.accept()
            return
        super().keyPressEvent(event)


def _trigger_identity(trigger, source=None):
    """Stable identity for dedupe: the QAction when we have one."""
    if source is not None:
        return ('action', id(source))
    owner = getattr(trigger, '__self__', None)
    # A bound pyqtSignal's owner is the QAction.
    if owner is not None and owner is not trigger and hasattr(owner, 'trigger'):
        try:
            if owner.trigger == trigger or getattr(owner, 'trigger', None) is trigger:
                return ('action', id(owner))
        except Exception:
            return ('action', id(owner))
    func = getattr(trigger, '__func__', None)
    if func is not None and owner is not None:
        return ('method', id(type(owner)), getattr(func, '__name__', id(func)))
    return ('callable', id(trigger))


def bind_catalog(window, extra: Optional[list[BoundCommand]] = None,
                 *, context: Optional[str] = None
                 ) -> list[BoundCommand]:
    """Wire :data:`PALETTE_COMMANDS` to live window actions / slots.

    Harvested menu actions (``extra``) append after the catalog so a
    menu row is findable without listing every caption in the Qt-free
    module. Rows collapse when they share a trigger or a casefolded
    title. In a drawing, part-only and disabled rows are already gone
    from ``extra``. Empty-stack Undo / Redo drop out of the catalog;
    other greyed catalog verbs stay findable.

    Trusted :mod:`kenforma.ui.product_commands` descriptors append
    last through the same ``accept`` path. They do not mutate
    :data:`COMMAND_REGISTRY`. Duplicate ids or normalized titles
    raise rather than replacing a shipped or harvested row.
    """
    from dataclasses import replace

    from kenforma.ui.drawing_buckets import (
        CONTEXT_DRAWING, command_allowed_in_context, palette_display_title,
    )
    bound: list[BoundCommand] = []
    seen_triggers: set = set()
    seen_titles: set[str] = set()

    def accept(spec: CommandSpec, trigger, source=None,
               *, disabled_reason=None, provider='') -> None:
        if trigger is None:
            return
        if spec_should_hide(spec, window, source):
            return
        if not command_allowed_in_context(spec, context):
            return
        title = spec.title
        if context == CONTEXT_DRAWING:
            title = palette_display_title(spec.key, spec.title, context=context)
            if title != spec.title:
                spec = replace(spec, title=title)
        title_key = (spec.title or '').strip().casefold()
        identity = _trigger_identity(trigger, source)
        if identity in seen_triggers or (title_key and title_key in seen_titles):
            return
        seen_triggers.add(identity)
        if title_key:
            seen_titles.add(title_key)
        bound.append(BoundCommand(
            spec=spec, trigger=trigger, source=source,
            disabled_reason=disabled_reason,
            provider=provider or '',
        ))

    for spec in COMMAND_REGISTRY:
        trigger = _trigger_for(window, spec)
        source = None
        attr = spec.action_attr
        if attr:
            source = getattr(window, attr, None)
        accept(spec, trigger, source)
    wrap_spec = CommandSpec(
        'wrap', 'Wrap…',
        WRAP_KEYWORDS, '', 'Features',
        action_attr='_wrap_action',
        handler='_place_wrap_from_menu',
        contexts=frozenset(('part', 'assembly')),
    )
    wrap_action = getattr(window, '_wrap_action', None)
    accept(wrap_spec, _trigger_for(window, wrap_spec), wrap_action)
    from kenforma.ui.product_extrude_conditions import (
        KEY_CUT_CONDITIONS,
        KEY_EXTRUDE_CONDITIONS,
        TITLE_CUT_CONDITIONS,
        TITLE_EXTRUDE_CONDITIONS,
        bind_cut_conditions,
        bind_extrude_conditions,
        conditions_command_enabled,
    )
    boss_spec = CommandSpec(
        KEY_EXTRUDE_CONDITIONS, TITLE_EXTRUDE_CONDITIONS,
        EXTRUDE_CONDITIONS_KEYWORDS, '', 'Features',
        contexts=frozenset(('part', 'assembly')),
        enabled=conditions_command_enabled,
    )
    accept(boss_spec, bind_extrude_conditions(window), None)
    cut_spec = CommandSpec(
        KEY_CUT_CONDITIONS, TITLE_CUT_CONDITIONS,
        CUT_CONDITIONS_KEYWORDS, '', 'Features',
        contexts=frozenset(('part', 'assembly')),
        enabled=conditions_command_enabled,
    )
    accept(cut_spec, bind_cut_conditions(window), None)
    for row in extra or []:
        accept(row.spec, row.trigger, row.source)
    _accept_product_commands(
        window, accept, bound, seen_titles, seen_triggers, context,
        palette_display_title=palette_display_title,
        context_drawing=CONTEXT_DRAWING,
    )
    return bound


def _accept_product_commands(
        window, accept, bound, seen_titles, seen_triggers, context,
        *, palette_display_title, context_drawing) -> None:
    """Append validated feature-local rows. Does not mutate the registry."""
    from kenforma.ui.drawing_buckets import command_allowed_in_context
    from kenforma.ui.product_command_loader import (
        ProductCommandError,
        _log_provider_failure,
        _normalized_title,
        _shipped_command_identities,
        discover_product_commands,
    )

    reserved_keys, reserved_titles = _shipped_command_identities()
    reserved_keys = set(reserved_keys)
    reserved_keys.update(row.spec.key for row in bound)
    reserved_titles = set(reserved_titles)
    reserved_titles.update(seen_titles)
    for cmd in discover_product_commands():
        spec = cmd.spec
        display_title = spec.title
        if context == context_drawing:
            display_title = palette_display_title(
                spec.key, spec.title, context=context)
        title_key = _normalized_title(display_title)
        origin = cmd.origin or '<unknown>'
        if spec.key in reserved_keys:
            raise ProductCommandError(
                f'product command id {spec.key!r} ({origin}) collides with '
                f'an existing bound or shipped command; refusing to replace it'
            )
        if title_key and title_key in reserved_titles:
            raise ProductCommandError(
                f'product command title {display_title!r} ({origin}) collides '
                f'with an existing bound or shipped command; refusing to '
                f'replace it'
            )
        if spec_should_hide(spec, window, None):
            continue
        if not command_allowed_in_context(spec, context):
            continue
        try:
            trigger = cmd.bind(window)
        except Exception as exc:
            _log_provider_failure(origin, exc, stage='bind')
            continue
        if not callable(trigger):
            raise ProductCommandError(
                f'product command {spec.key!r} ({origin}) bind() must '
                f'return a callable trigger, got {type(trigger).__name__}'
            )
        identity = _trigger_identity(trigger, None)
        if identity in seen_triggers:
            raise ProductCommandError(
                f'product command {spec.key!r} ({origin}) reuses an existing '
                f'palette trigger; refusing to replace a shipped or harvested '
                f'command'
            )
        accept(spec, trigger, None, disabled_reason=cmd.disabled_reason,
               provider=origin)
        reserved_keys.add(spec.key)
        if title_key:
            reserved_titles.add(title_key)


def _trigger_for(window, spec: CommandSpec):
    from kenforma.ui.sketch_flyouts import bind_flyout_trigger

    attr = spec.action_attr
    if attr:
        action = getattr(window, attr, None)
        if action is not None and hasattr(action, 'trigger'):
            return action.trigger
    flyout = bind_flyout_trigger(window, spec)
    if flyout is not None:
        return flyout
    method_name = spec.handler
    if method_name:
        method = getattr(window, method_name, None)
        if callable(method):
            return method
    return None


def _visible_but_disabled(action) -> bool:
    """A row greyed with ``setEnabled(False)``, not a hidden palette row.

    ``isEnabled()`` is false for both. A hidden row can still run from
    Ctrl+K. A visible disabled row cannot, and must not be logged.
    """
    if action is None or not hasattr(action, 'isEnabled'):
        return False
    try:
        return bool(action.isVisible()) and not bool(action.isEnabled())
    except RuntimeError:
        return False


def _action_in_palette(action, context: Optional[str]) -> bool:
    """Disabled rows and, in a drawing, part-only rows stay out of Ctrl+K.

    Hiding a QAction makes ``isEnabled()`` report false even when the
    action can still run. Palette-tier rows are hidden on purpose and
    stay in the list. A row that was actually disabled (a greyed sheet
    verb, the recent-files placeholder, a heading) drops out.
    ``trigger()`` on a disabled action does nothing, so offering it
    would also log a recent command that never ran.
    """
    if context != 'drawing':
        if not action.isEnabled():
            return False
        return True
    from kenforma.ui.drawing_buckets import TIER_PALETTE
    drawing = action.property('kenforma_drawing')
    tier = ''
    if isinstance(drawing, (tuple, list)) and len(drawing) >= 2:
        tier = drawing[1]
    if not action.isEnabled() and tier != TIER_PALETTE:
        return False
    from kenforma.ui.drawing_buckets import (
        CONTEXT_DRAWING, PROP_CONTEXTS, PROP_DRAWING, TIER_CONTEXT, TIER_HEADING,
        TIER_HIDE, TIER_PANEL, TIER_CHROME,
    )

    drawing = action.property(PROP_DRAWING)
    tier = ''
    bucket = None
    if isinstance(drawing, (tuple, list)) and len(drawing) == 2:
        bucket, tier = drawing
    if tier in (TIER_HIDE, TIER_CONTEXT, TIER_PANEL, TIER_CHROME, TIER_HEADING):
        return False
    raw = action.property(PROP_CONTEXTS)
    if raw is None:
        return False
    if isinstance(raw, str):
        contexts = {part for part in raw.split(',') if part}
    else:
        contexts = set(raw)
    return CONTEXT_DRAWING in contexts or bucket == CONTEXT_DRAWING


def harvest_menu_commands(window, *, context: Optional[str] = None
                          ) -> list[BoundCommand]:
    """Every reachable menu action, as palette rows.

    Walks the menu bar the same way ``tests/test_ui_shortcuts`` does
    — the window's own handles, not ``findChildren(QAction)``. Disabled
    actions (the "(no recent files)" placeholder, drawing-menu headings)
    are skipped. In a drawing, so are actions whose contexts exclude it.
    """
    from kenforma.ui.drawing_buckets import PROP_DRAWING
    from kenforma.ui.menu_walk import menu_label, walk_menu
    from kenforma.ui.sketch_flyouts import is_flyout_harvest_duplicate

    extra: list[BoundCommand] = []
    bar = getattr(window, 'menuBar', lambda: None)()
    if bar is None:
        return extra
    seen_actions: set[int] = set()
    flyout_actions = {
        id(action)
        for key, action in getattr(window, '_sketch_tool_actions', ()) or ()
        if is_flyout_harvest_duplicate(key)
    }

    for action, group in walk_menu(bar.actions(), ''):
        if id(action) in seen_actions:
            continue
        seen_actions.add(id(action))
        if id(action) in flyout_actions:
            continue
        # Open Recent's rows are the user's files. They are not part of
        # the pinned drawing catalog, and a machine with recent files
        # must not change the All-commands count.
        if context == 'drawing' and group == 'Open Recent':
            continue
        if not _action_in_palette(action, context):
            continue
        title = menu_label(action)
        if not title:
            continue
        shortcut = ''
        shortcuts = action.shortcuts()
        if shortcuts:
            shortcut = shortcuts[0].toString()
        drawing = action.property(PROP_DRAWING)
        bucket = ''
        tier = ''
        if isinstance(drawing, (tuple, list)) and len(drawing) == 2:
            bucket, tier = drawing
        raw_contexts = action.property('kenforma_contexts')
        if isinstance(raw_contexts, str):
            contexts = frozenset(part for part in raw_contexts.split(',') if part)
        elif raw_contexts:
            contexts = frozenset(raw_contexts)
        else:
            contexts = frozenset()
        key = f'harvest:{group}:{title}'
        keywords = _drawing_keywords(action, group)
        stem = _drawing_stem(action)
        if title.casefold() in {'configurations', 'configuration manager'}:
            keywords = tuple(dict.fromkeys(
                (*keywords, *CONFIGURATION_KEYWORDS)))
        if title.casefold() in {'exploded views', 'explode'}:
            keywords = tuple(dict.fromkeys(
                (*keywords, *EXPLODE_KEYWORDS)))
        if title.casefold() in {'wrap', 'wrap…'}:
            keywords = tuple(dict.fromkeys(
                (*keywords, *WRAP_KEYWORDS)))
        if title.casefold() in {'boundary boss…', 'boundary boss'}:
            keywords = tuple(dict.fromkeys(
                (*keywords, *BOUNDARY_KEYWORDS)))
        if title.casefold() in {'repair sketch…', 'repair sketch'}:
            keywords = tuple(dict.fromkeys(
                (*keywords, *REPAIR_SKETCH_KEYWORDS)))
        if title.casefold() in {'check drawing'}:
            keywords = tuple(dict.fromkeys(
                (*keywords, *CHECK_DRAWING_KEYWORDS)))
        spec = CommandSpec(
            key=key,
            title=title,
            keywords=keywords,
            shortcut=shortcut,
            group=group,
            stem=stem,
            contexts=contexts or frozenset(('part', 'assembly', 'drawing')),
            drawing_bucket=bucket or None,
            drawing_tier=tier or 'app',
        )
        extra.append(BoundCommand(
            spec=spec, trigger=action.trigger, source=action,
        ))
    if context == 'drawing':
        _harvest_window_experts(window, seen_actions, extra)
    return extra


def _drawing_keywords(action, group: str) -> tuple[str, ...]:
    """Group name plus the drawing command's extra search words."""
    from kenforma.ui.drawing_buckets import DRAWING_COMMAND_KEYWORDS

    words = []
    if group:
        words.append(group.lower())
    command_id = str(action.property('kenforma_command_id') or '')
    for word in DRAWING_COMMAND_KEYWORDS.get(command_id, ()):
        if word not in words:
            words.append(word)
    return tuple(words)


def _drawing_stem(action) -> str:
    """Harvested Ctrl+K stem from :data:`DRAWING_COMMAND_STEMS`."""
    from kenforma.ui.drawing_buckets import DRAWING_COMMAND_STEMS

    command_id = str(action.property('kenforma_command_id') or '')
    return str(DRAWING_COMMAND_STEMS.get(command_id, '') or '')


def _harvest_window_experts(window, seen_actions: set[int],
                            extra: list[BoundCommand]) -> None:
    """Diagnostic rows registered on the window, if the menu walk missed them."""
    from kenforma.ui.drawing_buckets import EXPERT_IDS, PROP_DRAWING
    from kenforma.ui.menu_walk import menu_label

    actions = getattr(window, 'actions', lambda: ())()
    for action in actions:
        if id(action) in seen_actions:
            continue
        command_id = str(action.property('kenforma_command_id') or '')
        if command_id not in EXPERT_IDS:
            continue
        if not _action_in_palette(action, 'drawing'):
            continue
        seen_actions.add(id(action))
        title = menu_label(action)
        if not title:
            continue
        shortcut = ''
        shortcuts = action.shortcuts()
        if shortcuts:
            shortcut = shortcuts[0].toString()
        drawing = action.property(PROP_DRAWING)
        bucket = ''
        tier = ''
        if isinstance(drawing, (tuple, list)) and len(drawing) == 2:
            bucket, tier = drawing
        raw_contexts = action.property('kenforma_contexts')
        if isinstance(raw_contexts, str):
            contexts = frozenset(part for part in raw_contexts.split(',') if part)
        elif raw_contexts:
            contexts = frozenset(raw_contexts)
        else:
            contexts = frozenset()
        spec = CommandSpec(
            key=f'harvest:Drawing:{title}',
            title=title,
            keywords=_drawing_keywords(action, 'Drawing'),
            shortcut=shortcut,
            group='Drawing',
            stem=_drawing_stem(action),
            contexts=contexts or frozenset(('part', 'assembly', 'drawing')),
            drawing_bucket=bucket or None,
            drawing_tier=tier or 'app',
        )
        extra.append(BoundCommand(
            spec=spec, trigger=action.trigger, source=action,
        ))


__all__ = (
    'BoundCommand',
    'CHECK_DRAWING_KEYWORDS',
    'CONFIGURATION_KEYWORDS',
    'CommandPalette',
    'EXPLODE_KEYWORDS',
    'WRAP_KEYWORDS',
    'EXTRUDE_CONDITIONS_KEYWORDS',
    'CUT_CONDITIONS_KEYWORDS',
    'bind_catalog',
    'harvest_menu_commands',
    'BOUNDARY_KEYWORDS',
    'REPAIR_SKETCH_KEYWORDS',
)
