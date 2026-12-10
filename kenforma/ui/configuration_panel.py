"""
kenforma.ui.configuration_panel
===============================
ConfigurationPanel — dockable list of part or assembly configurations.

The live table is ``Part.configuration_table()`` (``version`` /
``active`` / ``rows``) or the assembly's ``configurations`` tuple.
Switch and Add… write the public kernel calls into the editor
(``set_active_configuration`` / ``activate_configuration`` /
``add_configuration``) as one undoable edit, so the next run and
Save reproduce them. No new format key.

Layout
------
┌──────────────────────────────────────────┐
│ Configurations  ·  2 rows                │
├──────────────────────────────────────────┤
│ Default                          (bold)  │
│ Thin                                     │
├──────────────────────────────────────────┤
│ [Add…]  [Design Table…]  [⋯]             │  wide
│ [Add…]                            [⋯]    │  compact (220 px)
│ [Design Table…]                          │
└──────────────────────────────────────────┘

The action widgets are created once. A narrow dock stacks them so
the full Add… / Design Table… captions and the ⋯ hit target stay
inside the 220 px minimum; a comfortable width keeps one row.

A part or assembly with only Default is one row. No run is an
empty list and a short header. A failed run keeps the last good
list greyed, with a "Last good run" note.

Interactions
------------
- Double-click or Enter → write the switch, then ``activated``.
- F2 on a focused row starts Rename…; Delete (Backspace on
  macOS) starts Delete. Both are WidgetShortcut on the tree.
  A disabled action only shows its status tip on the bar.
- Context menu: Activate / Add…. The live menu also offers
  Design Table…, Part Properties…, Rename… and Delete (the
  ``context_menu()`` test helper stays Activate / Add… so the
  shipped dock regression is unchanged). Hover paints the
  action tooltip.
- Add… → inline name field (suggested ``Copy of <active>``).
  Confirm writes ``add_configuration``. Duplicate shows
  ``CONFIGURATION_EXISTS``; blank shows
  ``CONFIGURATION_EMPTY_NAME``. Both are the caption, not a
  modal. A separate guidance line names the correction
  (type a name / choose a different name). Esc returns
  focus to Add…; a successful Add focuses the new row.
  Esc leaves the bound source byte-identical.
- Design Table… → typed Part spreadsheet. Apply writes
  ``part.design_table`` through the bound source getter / apply
  callback. Assemblies keep Add… / Activate and see why the
  table is unavailable.
- Part Properties… (⋯ overflow and the live context menu) →
  length/angle table. Disabled for assemblies, last-good, or
  a missing source/apply binding; it does not mutate a live
  evaluated object. Apply writes ``part.set_prop``.

Signals
-------
activated(str)       The active row changed.
added(str)           A new row was created.
status_message(str)  Informational text for the status bar.
"""

from __future__ import annotations

import html
import sys
from typing import Callable, Optional

from kenforma.assembly.configuration import (
    CONFIGURATION_STALE_OVERRIDES as ASSEMBLY_STALE_OVERRIDES,
)
from kenforma.part.configuration import (
    CONFIGURATION_ACTIVE_LOCKED,
    CONFIGURATION_DEFAULT_LOCKED,
    CONFIGURATION_EMPTY_NAME,
    CONFIGURATION_EXISTS,
    CONFIGURATION_STALE_OVERRIDES as PART_STALE_OVERRIDES,
    DEFAULT_CONFIGURATION_NAME,
)
from kenforma.ui.configuration_emit import (
    RENAME_DEFAULT,
    TABLE_UNSUPPORTED,
    apply_add,
    apply_remove,
    apply_rename,
    apply_switch,
    colliding_name,
    host_supports_design_table,
    suggested_copy_name,
)
from kenforma.ui.design_table_dialog import (
    DESIGN_TABLE_TITLE,
    STALE_DOCK,
    DesignTableDialog,
)
from kenforma.ui.picking import Refusal
from kenforma.ui.product_properties import (
    NOT_A_PART,
    NO_TARGET,
    STALE_DOCK as PROPERTIES_STALE_DOCK,
    UNBOUND,
    host_supports_part_properties,
)
from kenforma.ui.product_properties_dialog import (
    PROPERTIES_TITLE,
    ProductPropertiesDialog,
)

try:
    from PyQt6.QtWidgets import (
        QWidget, QVBoxLayout, QHBoxLayout, QLabel, QTreeWidget,
        QTreeWidgetItem, QHeaderView, QPushButton, QLineEdit, QMenu,
        QSizePolicy, QToolButton, QLayout, QApplication,
    )
    from PyQt6.QtCore import Qt, QEvent, QSize, QTimer, pyqtSignal
    from PyQt6.QtGui import (
        QBrush, QColor, QFont, QFontDatabase, QFontMetrics, QKeySequence,
        QPalette, QShortcut,
    )
    _QT = True
except ImportError:                                # pragma: no cover
    _QT = False


def _elide_unbreakable_caption(text: str, metrics, width: int) -> str:
    """Elide any whitespace-free token wider than ``width`` with '…'."""
    if not text or width <= 0:
        return text
    pieces = text.split(' ')
    shown = []
    for piece in pieces:
        if not piece or metrics.horizontalAdvance(piece) <= width:
            shown.append(piece)
            continue
        elided = metrics.elidedText(
            piece, Qt.TextElideMode.ElideRight, width)
        shown.append(elided or '…')
    return ' '.join(shown)


if _QT:
    class _CaptionLabel(QLabel):
        """Refusal caption: wrap to heightForWidth, never drop a line."""

        def __init__(self, text='', parent=None):
            super().__init__(text, parent)
            self.setWordWrap(True)
            # Refusals quote the typed name ("Configuration 'Thin<B>'
            # already exists."); plain text keeps <B> from being a tag.
            self.setTextFormat(Qt.TextFormat.PlainText)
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

        def sizeHint(self):  # noqa: N802
            width = max(self.width(), 1)
            return QSize(width, max(self.heightForWidth(width), 0))
else:                                                  # pragma: no cover
    class _CaptionLabel:                               # type: ignore[no-redef]
        pass


ADD_LABEL = 'Add…'
ACTIVATE_LABEL = 'Activate'
DESIGN_TABLE_LABEL = 'Design Table…'
PROPERTIES_LABEL = 'Part Properties…'
RENAME_LABEL = 'Rename…'
DELETE_LABEL = 'Delete'
OVERFLOW_LABEL = '⋯'
PANEL_TITLE = 'Configurations'
DESIGN_TABLE_TIP = (
    'Spreadsheet of configuration parameters and suppression. '
    'Parts only; Apply writes part.design_table into the file.'
)
DESIGN_TABLE_ASSEMBLY_TIP = (
    'Design tables are available on parts only. '
    'Add… and Activate still work on this assembly.'
)
PROPERTIES_TIP = (
    'Length and angle properties on this Part. Existing linked sketch '
    'dimensions keep part.prop(name) and follow the edited value. '
    'Apply writes part.set_prop into the file.'
)
LAST_GOOD_NOTE = 'Last good run'
ACTIVE_MARK = '✓'
STATUS_SWITCH = 'Configuration: {name}.'
STATUS_ALREADY_ACTIVE = '{name} is already active.'
NAME_OK_LABEL = '✓'
NAME_OK_TIP = 'Apply the name (Enter)'
NAME_CANCEL_LABEL = '✕'
NAME_CANCEL_TIP = 'Cancel (Esc)'
STATUS_ADD = 'Added configuration {name}.'
STATUS_RENAME = (
    'Renamed configuration {old} to {new}. '
    'Drawings that load {old!r} by name keep the old name.'
)
STATUS_DELETE = (
    'Deleted configuration {name}. Undo (Ctrl+Z) restores it.'
)
STATUS_RENAME_UNCHANGED = 'Name unchanged.'
WRITE_REFUSED = 'Could not write the configuration into the file.'
EMPTY_NAME_REMEDY = 'Type a name.'
DUPLICATE_NAME_REMEDY = 'Choose a different name.'


def configuration_rows(target) -> tuple[tuple[str, ...], str]:
    """``(names, active)`` from a Part, Assembly, or stand-in.

    A Part is read through ``configuration_table()`` so the dock
    and the format field stay one list. An Assembly has no table
    method; its ``configurations`` / ``active_configuration`` are
    the rows.
    """
    if target is None:
        return (), DEFAULT_CONFIGURATION_NAME
    table_fn = getattr(target, 'configuration_table', None)
    if callable(table_fn):
        payload = table_fn() or {}
        if isinstance(payload, dict):
            raw = payload.get('rows') or ()
            names = []
            for row in raw:
                if isinstance(row, dict):
                    name = row.get('name')
                else:
                    name = getattr(row, 'name', None)
                if isinstance(name, str) and name:
                    names.append(name)
            active = payload.get('active') or payload.get(
                'active_configuration')
            if not isinstance(active, str) or not active:
                active = getattr(
                    target, 'active_configuration',
                    DEFAULT_CONFIGURATION_NAME)
            return tuple(names), active
    names = tuple(getattr(target, 'configurations', ()) or ())
    active = getattr(
        target, 'active_configuration', DEFAULT_CONFIGURATION_NAME)
    return names, active if isinstance(active, str) else (
        DEFAULT_CONFIGURATION_NAME)

def tooltip_html(text: str) -> str:
    """``text`` as an escaped ``<qt>`` tooltip; newlines become ``<br>``.

    Configuration names may hold ``<`` / ``&`` (``Thin<B>``); a bare
    string would be auto-detected as rich text and the name eaten.
    """
    if not text:
        return ''
    body = html.escape(text, quote=False).replace('\n', '<br>')
    return f'<qt>{body}</qt>'


def stale_override_note(target, name: str) -> str:
    """The kernel's stale-override warning for row ``name``, or ``''``.

    Reads the public ``stale_configuration_overrides(name)`` on a
    Part or Assembly and formats the same sentence activate warns
    with (feature keys for a Part, instance / mate keys for an
    Assembly). A target without the method, or one that refuses,
    gives ``''``: the dock never invents a second check.
    """
    fn = getattr(target, 'stale_configuration_overrides', None)
    if not callable(fn):
        return ''
    try:
        stale = list(fn(name) or ())
    except Exception:
        return ''
    keys = set()
    template = PART_STALE_OVERRIDES
    for row in stale:
        key = getattr(row, 'feature_key', None)
        if key is None:
            key = getattr(row, 'target_key', None)
            template = ASSEMBLY_STALE_OVERRIDES
        if key is not None:
            keys.add(str(key))
    if not keys:
        return ''
    return template.format(name=name, keys=', '.join(sorted(keys)))


_MATE_KINDS = frozenset({'mate_param', 'mate_suppress'})
_KIND_RANK = {
    'deleted feature': 0,
    'deleted instance': 1,
    'deleted mate': 2,
}


def _stale_id_and_kind(row) -> tuple[str, str] | None:
    """``(id, 'deleted feature|instance|mate')`` from one stale record."""
    key = getattr(row, 'feature_key', None)
    if key is not None:
        return str(key), 'deleted feature'
    key = getattr(row, 'target_key', None)
    if key is None:
        return None
    kind = getattr(row, 'kind', None)
    if kind in _MATE_KINDS:
        return str(key), 'deleted mate'
    return str(key), 'deleted instance'


def _id_sort_key(key: str) -> tuple:
    """Integer suffix first (``#2`` before ``#10``), then the text."""
    i = len(key)
    while i > 0 and key[i - 1].isdigit():
        i -= 1
    digits = key[i:]
    number = int(digits) if digits else -1
    return (number, key)


def _and_join(items: list[str]) -> str:
    """``a``, ``a and b``, ``a, b and c``."""
    if len(items) < 2:
        return ''.join(items)
    return f"{', '.join(items[:-1])} and {items[-1]}"


def stale_override_kind_note(target, name: str) -> str:
    """Dock-only line: each stale id's kind.

    The kernel sentence is unchanged (``stale_override_note``). This
    names whether each id is a deleted feature, instance, or mate
    from the stale record's ``kind``. Ids of one kind are grouped
    and pluralized. This dock does not call ``clear_override``.
    """
    fn = getattr(target, 'stale_configuration_overrides', None)
    if not callable(fn):
        return ''
    try:
        stale = list(fn(name) or ())
    except Exception:
        return ''
    labels = {}
    for row in stale:
        parsed = _stale_id_and_kind(row)
        if parsed is None:
            continue
        key, label = parsed
        bag = labels.setdefault(key, set())
        bag.add(label)
    if not labels:
        return ''
    if len(labels) == 1:
        key, kinds = next(iter(labels.items()))
        ordered = sorted(kinds, key=_KIND_RANK.__getitem__)
        if len(ordered) == 1:
            return f'{key} is a {ordered[0]}.'
        return f'{key} is a {ordered[0]} and a {ordered[1]}.'
    groups = {}
    for key in sorted(labels, key=_id_sort_key):
        for label in labels[key]:
            groups.setdefault(label, []).append(key)
    clauses = []
    for label in sorted(groups, key=_KIND_RANK.__getitem__):
        ids = groups[label]
        if len(ids) == 1:
            clauses.append(f'{ids[0]} is a {label}')
        else:
            clauses.append(f'{_and_join(ids)} are {label}s')
    return f"{'; '.join(clauses)}."


def _theme_colors() -> dict[str, str]:
    from kenforma.ui.theme import chrome_tokens, current_theme

    theme = current_theme()
    tokens = chrome_tokens(theme)
    return {
        'bg': tokens['window'],
        'surface': tokens['surface'],
        'mantle': tokens['checked_bg'],
        'overlay': tokens['line'],
        'text': tokens['text'],
        'subtext': tokens['secondary'],
        'accent': tokens['accent'],
        'error': theme.hex('error'),
        'button_hover_fg': tokens['button_hover_fg'],
        'button_hover_bg': tokens['button_hover_bg'],
    }


class ConfigurationPanel(QWidget if _QT else object):
    """Dockable list of named configurations on the live run."""

    if _QT:
        activated = pyqtSignal(str)
        added = pyqtSignal(str)
        status_message = pyqtSignal(str)

    def __init__(self, parent=None):
        if not _QT:                                # pragma: no cover
            raise ImportError('PyQt6 required')
        super().__init__(parent)
        self._target = None
        self._source_get: Optional[Callable[[], str]] = None
        self._apply_edit: Optional[Callable] = None
        self._adding = False
        self._renaming = False
        self._rename_old = None
        self._stale = False
        self._pending_focus_name = None
        self._pending_focus_from_names = None
        self._pending_rename_old = None
        self._caption_full = ''
        self._blur_committing = False
        self._activation_echo = None
        self._name_base_min_w = None
        self._setup_ui()

    # ── UI setup ──────────────────────────────────────────────────────────────

    def _setup_ui(self):
        c = _theme_colors()
        self.setAutoFillBackground(True)
        pal = self.palette()
        pal.setColor(QPalette.ColorRole.Window, QColor(c['bg']))
        self.setPalette(pal)
        self.setMinimumWidth(220)

        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        self._header = QLabel(PANEL_TITLE)
        self._header.setObjectName('configurationHeader')
        self._header.setStyleSheet(f"""
            QLabel {{
                background: {c['mantle']};
                color: {c['subtext']};
                font-family: 'JetBrains Mono', monospace;
                font-size: 10px;
                padding: 4px 8px;
                border-bottom: 1px solid {c['overlay']};
            }}
        """)
        root.addWidget(self._header)

        self._caption = _CaptionLabel('')
        self._caption.setObjectName('configurationCaption')
        cap_font = QFont(self._caption.font())
        for family in ('JetBrains Mono', 'Cascadia Code', 'Consolas',
                       'Courier New'):
            if family in QFontDatabase.families():
                cap_font.setFamily(family)
                break
        cap_font.setPointSize(10)
        cap_font.setWeight(QFont.Weight.DemiBold)
        self._caption.setFont(cap_font)
        self._caption.setStyleSheet(f"""
            QLabel {{
                background: {c['surface']};
                color: {c['error']};
                font-family: 'JetBrains Mono', monospace;
                padding: 4px 8px;
                border-bottom: 1px solid {c['overlay']};
            }}
        """)
        self._caption.hide()
        root.addWidget(self._caption)

        self._tree = QTreeWidget()
        self._tree.setObjectName('configurationTree')
        self._tree.setHeaderLabels(['Configuration'])
        self._tree.setColumnCount(1)
        self._tree.setRootIsDecorated(False)
        self._tree.setIndentation(0)
        self._tree.setAnimated(False)
        self._tree.setExpandsOnDoubleClick(False)
        header = self._tree.header()
        header.setStretchLastSection(True)
        header.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        _tf = QFont()
        _tf.setPointSize(11)
        for family in ('JetBrains Mono', 'Cascadia Code', 'Consolas',
                       'Courier New'):
            if family in QFontDatabase.families():
                _tf.setFamily(family)
                break
        self._tree.setFont(_tf)
        self._tree.setStyleSheet(f"""
            QTreeWidget {{
                background: {c['surface']};
                color: {c['text']};
                font-family: 'JetBrains Mono', monospace;
                font-size: 11px;
                border: none;
                outline: none;
            }}
            QTreeWidget::item {{
                padding: 2px 2px;
                border: none;
            }}
            QTreeWidget::item:selected {{
                background: {c['overlay']};
            }}
            QTreeWidget::item:hover {{
                background: {c['mantle']};
            }}
            QHeaderView::section {{
                background: {c['mantle']};
                color: {c['subtext']};
                font-family: 'JetBrains Mono', monospace;
                font-size: 10px;
                border: none;
                border-bottom: 1px solid {c['overlay']};
                padding: 3px 6px;
            }}
        """)
        self._tree.itemDoubleClicked.connect(self._on_item_double_clicked)
        self._tree.itemActivated.connect(self._on_item_activated)
        self._tree.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self._tree.customContextMenuRequested.connect(self._on_context_menu)
        self._install_tree_shortcuts()
        root.addWidget(self._tree, 1)

        self._action_bar = QWidget()
        self._action_bar.setObjectName('configurationActionBar')
        self._action_bar.setSizePolicy(
            QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Maximum)
        self._actions_layout = QVBoxLayout(self._action_bar)
        self._actions_layout.setContentsMargins(8, 6, 8, 8)
        self._actions_layout.setSpacing(6)
        self._actions_layout.setSizeConstraint(
            QLayout.SizeConstraint.SetNoConstraint)
        self._primary_host = QWidget(self._action_bar)
        self._primary_host.setObjectName('configurationActionRow')
        self._row_primary = QHBoxLayout(self._primary_host)
        self._row_primary.setContentsMargins(0, 0, 0, 0)
        self._row_primary.setSpacing(6)
        self._row_primary.setSizeConstraint(
            QLayout.SizeConstraint.SetNoConstraint)
        self._secondary_host = QWidget(self._action_bar)
        self._secondary_host.setObjectName('configurationActionRowExtra')
        self._row_secondary = QHBoxLayout(self._secondary_host)
        self._row_secondary.setContentsMargins(0, 0, 0, 0)
        self._row_secondary.setSpacing(6)
        self._row_secondary.setSizeConstraint(
            QLayout.SizeConstraint.SetNoConstraint)
        self._actions_layout.addWidget(self._primary_host)
        self._actions_layout.addWidget(self._secondary_host)
        self._secondary_host.hide()
        self._action_layout_state = None
        self._action_layout_busy = False

        self._add_btn = QPushButton(ADD_LABEL, self._action_bar)
        self._add_btn.setObjectName('configurationAdd')
        self._add_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._add_btn.setSizePolicy(
            QSizePolicy.Policy.Minimum, QSizePolicy.Policy.Fixed)
        self._add_btn.setStyleSheet(f"""
            QPushButton {{
                background: {c['mantle']};
                color: {c['text']};
                font-family: 'JetBrains Mono', monospace;
                font-size: 11px;
                border: 1px solid {c['overlay']};
                padding: 4px 10px;
            }}
            QPushButton:hover {{
                background: {c['button_hover_bg']};
                color: {c['button_hover_fg']};
            }}
        """)
        self._add_btn.clicked.connect(self.begin_add)

        self._table_btn = QPushButton(DESIGN_TABLE_LABEL, self._action_bar)
        self._table_btn.setObjectName('configurationDesignTable')
        self._table_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._table_btn.setToolTip(DESIGN_TABLE_TIP)
        self._table_btn.setSizePolicy(
            QSizePolicy.Policy.Minimum, QSizePolicy.Policy.Fixed)
        self._table_btn.setStyleSheet(f"""
            QPushButton {{
                background: {c['mantle']};
                color: {c['text']};
                font-family: 'JetBrains Mono', monospace;
                font-size: 11px;
                border: 1px solid {c['overlay']};
                padding: 4px 10px;
            }}
            QPushButton:hover {{
                background: {c['button_hover_bg']};
                color: {c['button_hover_fg']};
            }}
        """)
        self._table_btn.clicked.connect(self.begin_design_table)

        self._overflow_btn = QToolButton(self._action_bar)
        self._overflow_btn.setObjectName('configurationOverflow')
        self._overflow_btn.setText(OVERFLOW_LABEL)
        self._overflow_btn.setAccessibleName(PROPERTIES_LABEL)
        self._overflow_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._overflow_btn.setPopupMode(
            QToolButton.ToolButtonPopupMode.InstantPopup)
        self._overflow_btn.setSizePolicy(
            QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
        self._overflow_btn.setStyleSheet(f"""
            QToolButton {{
                background: {c['mantle']};
                color: {c['text']};
                font-family: 'JetBrains Mono', monospace;
                font-size: 11px;
                border: 1px solid {c['overlay']};
                padding: 4px 8px;
            }}
            QToolButton:hover {{
                background: {c['button_hover_bg']};
                color: {c['button_hover_fg']};
            }}
            QToolButton::menu-indicator {{ image: none; width: 0; }}
        """)
        overflow_menu = QMenu(self._overflow_btn)
        overflow_menu.setObjectName('configurationOverflowMenu')
        overflow_menu.setStyleSheet(f"""
            QMenu {{ background: {c['surface']}; color: {c['text']};
                     border: 1px solid {c['overlay']}; font-size: 11px; }}
            QMenu::item:selected {{ background: {c['overlay']}; }}
        """)
        self._props_act = overflow_menu.addAction(PROPERTIES_LABEL)
        self._props_act.setObjectName('configurationPartProperties')
        self._props_act.triggered.connect(self.begin_part_properties)
        self._overflow_btn.setMenu(overflow_menu)
        self._sync_properties_button()

        self._name_edit = QLineEdit(self._action_bar)
        self._name_edit.setObjectName('configurationName')
        self._name_edit.setPlaceholderText('Name')
        self._name_edit.setStyleSheet(f"""
            QLineEdit {{
                background: {c['mantle']};
                color: {c['text']};
                font-family: 'JetBrains Mono', monospace;
                font-size: 11px;
                border: 1px solid {c['overlay']};
                padding: 4px 8px;
            }}
        """)
        self._name_edit.returnPressed.connect(self._commit_name_field)
        self._name_edit.textEdited.connect(self._on_name_edited)
        self._name_edit.installEventFilter(self)
        self._name_edit.hide()

        # #3599: explicit ✓/✕ beside the inline name field (Enter/Esc).
        self._name_ok_btn = QPushButton(NAME_OK_LABEL, self._action_bar)
        self._name_ok_btn.setObjectName('configurationNameOk')
        self._name_ok_btn.setToolTip(NAME_OK_TIP)
        self._name_ok_btn.setAccessibleName(NAME_OK_TIP)
        self._name_ok_btn.clicked.connect(self._commit_name_field)
        self._name_cancel_btn = QPushButton(NAME_CANCEL_LABEL, self._action_bar)
        self._name_cancel_btn.setObjectName('configurationNameCancel')
        self._name_cancel_btn.setToolTip(NAME_CANCEL_TIP)
        self._name_cancel_btn.setAccessibleName(NAME_CANCEL_TIP)
        self._name_cancel_btn.clicked.connect(self.cancel_add)
        for btn in (self._name_ok_btn, self._name_cancel_btn):
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn.setSizePolicy(
                QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
            btn.setStyleSheet(self._add_btn.styleSheet())
            btn.hide()

        self._guidance = QLabel(self._action_bar)
        self._guidance.setObjectName('configurationNameGuidance')
        self._guidance.setWordWrap(True)
        self._guidance.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self._guidance.setStyleSheet(f"""
            QLabel {{
                background: {c['bg']};
                color: {c['subtext']};
                font-family: 'JetBrains Mono', monospace;
                font-size: 10px;
                padding: 0px 2px 2px 2px;
            }}
        """)
        self._guidance.hide()

        root.addWidget(self._action_bar)
        self._sync_action_layout(force=True)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._sync_action_layout()
        self._fit_caption()

    def showEvent(self, event):
        super().showEvent(event)
        self._sync_action_layout(force=True)
        self._fit_caption()

    def changeEvent(self, event):
        super().changeEvent(event)
        if event.type() in (QEvent.Type.FontChange, QEvent.Type.StyleChange):
            self._action_layout_state = None
            self._sync_action_layout(force=True)
            self._fit_caption()

    def _install_tree_shortcuts(self) -> None:
        """F2 / Delete are WidgetShortcut on the tree, never the window."""
        self._rename_shortcut = QShortcut(
            QKeySequence(Qt.Key.Key_F2), self._tree)
        self._rename_shortcut.setObjectName('configurationRenameShortcut')
        self._rename_shortcut.setContext(Qt.ShortcutContext.WidgetShortcut)
        self._rename_shortcut.setAutoRepeat(False)
        self._rename_shortcut.activated.connect(self._on_rename_shortcut)
        self._delete_shortcut = QShortcut(
            QKeySequence(Qt.Key.Key_Delete), self._tree)
        self._delete_shortcut.setObjectName('configurationDeleteShortcut')
        self._delete_shortcut.setContext(Qt.ShortcutContext.WidgetShortcut)
        self._delete_shortcut.setAutoRepeat(False)
        self._delete_shortcut.activated.connect(self._on_delete_shortcut)
        if sys.platform == 'darwin':
            self._backspace_shortcut = QShortcut(
                QKeySequence(Qt.Key.Key_Backspace), self._tree)
            self._backspace_shortcut.setObjectName(
                'configurationBackspaceShortcut')
            self._backspace_shortcut.setContext(
                Qt.ShortcutContext.WidgetShortcut)
            self._backspace_shortcut.setAutoRepeat(False)
            self._backspace_shortcut.activated.connect(self._on_delete_shortcut)

    def _on_rename_shortcut(self) -> None:
        if self._adding or self._renaming:
            return
        name = self.selected_name()
        rename_ok, _delete_ok, rename_why, _delete_why = (
            self._rename_delete_state(name))
        if rename_ok:
            self.begin_rename(name)
            return
        if rename_why:
            self.status_message.emit(rename_why)

    def _on_delete_shortcut(self) -> None:
        if self._adding or self._renaming:
            return
        name = self.selected_name()
        _rename_ok, delete_ok, _rename_why, delete_why = (
            self._rename_delete_state(name))
        if delete_ok:
            self.delete_configuration(name)
            return
        if delete_why:
            self.status_message.emit(delete_why)

    def _rename_delete_state(self, name):
        """Enabled flags and status-tip why-strings for Rename… / Delete."""
        can_write = (
            self._target is not None and not self._stale and bool(name))
        _names, active = configuration_rows(self._target)
        rename_ok = bool(can_write and name != DEFAULT_CONFIGURATION_NAME)
        delete_ok = bool(
            can_write
            and name != DEFAULT_CONFIGURATION_NAME
            and name != active)
        rename_why = None
        delete_why = None
        if can_write and name == DEFAULT_CONFIGURATION_NAME:
            rename_why = RENAME_DEFAULT
            delete_why = CONFIGURATION_DEFAULT_LOCKED
        elif can_write and name == active:
            delete_why = CONFIGURATION_ACTIVE_LOCKED.format(name=name)
        return rename_ok, delete_ok, rename_why, delete_why

    def _actions_want_compact(self) -> bool:
        """True when Add…, Design Table…, and ⋯ cannot share one row."""
        for widget in (self._add_btn, self._table_btn, self._overflow_btn):
            widget.ensurePolished()
        margins = self._actions_layout.contentsMargins()
        need = (
            margins.left() + margins.right()
            + self._add_btn.sizeHint().width()
            + self._table_btn.sizeHint().width()
            + self._overflow_btn.sizeHint().width()
            + 2 * self._row_primary.spacing()
        )
        available = self.width()
        if self._action_bar.width() > 0:
            available = self._action_bar.width()
        return available < need

    def _name_row_min_width(self) -> int:
        """Panel width that shows the whole name next to ✓/✕ (UXC #4527).

        Sized from the field's own font so the suggested
        ``Copy of <active>`` (or the renamed name) is never clipped
        to a suffix. Capped at 24 average characters so a long
        rename never forces a very wide dock.
        """
        edit = self._name_edit
        for widget in (edit, self._name_ok_btn, self._name_cancel_btn):
            widget.ensurePolished()
        fm = edit.fontMetrics()
        text = edit.text() or edit.placeholderText()
        advance = min(fm.horizontalAdvance(text),
                      24 * max(1, fm.averageCharWidth()))
        tm = edit.textMargins()
        # Sheet padding 4px 8px + 1 px border each side + cursor room.
        field = advance + tm.left() + tm.right() + 2 * 8 + 2 * 1 + 4
        margins = self._actions_layout.contentsMargins()
        return (
            margins.left() + margins.right() + field
            + self._name_ok_btn.sizeHint().width()
            + self._name_cancel_btn.sizeHint().width()
            + 2 * self._row_primary.spacing()
        )

    def _hold_name_row_width(self) -> None:
        if self._name_base_min_w is None:
            self._name_base_min_w = self.minimumWidth()
        self.setMinimumWidth(
            max(self._name_base_min_w, self._name_row_min_width()))

    def _release_name_row_width(self) -> None:
        if self._name_base_min_w is None:
            return
        base, self._name_base_min_w = self._name_base_min_w, None
        self.setMinimumWidth(base)

    @staticmethod
    def _empty_box(layout) -> None:
        while layout.count():
            item = layout.takeAt(0)
            if item.widget() is None:
                del item

    def _sync_action_layout(self, force: bool = False) -> None:
        """Reflow the existing action widgets. Never recreates them."""
        if not _QT or getattr(self, '_action_layout_busy', False):
            return
        adding = bool(self._adding or self._renaming)
        compact = self._actions_want_compact()
        state = ('add',) if adding else ('idle', compact)
        if not force and self._action_layout_state == state:
            return
        self._action_layout_busy = True
        try:
            focus = QApplication.focusWidget()
            owned = (
                self._add_btn, self._table_btn, self._overflow_btn,
                self._name_edit, self._name_ok_btn, self._name_cancel_btn,
                self._tree,
            )
            self._empty_box(self._row_primary)
            self._empty_box(self._row_secondary)
            if adding:
                self._row_primary.addWidget(self._name_edit, 1)
                self._row_primary.addWidget(self._name_ok_btn)
                self._row_primary.addWidget(self._name_cancel_btn)
                self._name_edit.show()
                self._name_ok_btn.show()
                self._name_cancel_btn.show()
                self._secondary_host.hide()
                self._hold_name_row_width()
                QWidget.setTabOrder(self._tree, self._name_edit)
                QWidget.setTabOrder(self._name_edit, self._name_ok_btn)
                QWidget.setTabOrder(self._name_ok_btn, self._name_cancel_btn)
            elif compact:
                self._release_name_row_width()
                self._name_edit.hide()
                self._name_ok_btn.hide()
                self._name_cancel_btn.hide()
                self._row_primary.addWidget(self._add_btn)
                self._row_primary.addStretch(1)
                self._row_primary.addWidget(self._overflow_btn)
                self._row_secondary.addWidget(self._table_btn)
                self._row_secondary.addStretch(1)
                self._secondary_host.show()
                QWidget.setTabOrder(self._tree, self._add_btn)
                QWidget.setTabOrder(self._add_btn, self._overflow_btn)
                QWidget.setTabOrder(self._overflow_btn, self._table_btn)
                QWidget.setTabOrder(self._table_btn, self._name_edit)
            else:
                self._release_name_row_width()
                self._name_edit.hide()
                self._name_ok_btn.hide()
                self._name_cancel_btn.hide()
                self._row_primary.addWidget(self._add_btn)
                self._row_primary.addWidget(self._table_btn)
                self._row_primary.addWidget(self._overflow_btn)
                self._row_primary.addStretch(1)
                self._secondary_host.hide()
                QWidget.setTabOrder(self._tree, self._add_btn)
                QWidget.setTabOrder(self._add_btn, self._table_btn)
                QWidget.setTabOrder(self._table_btn, self._overflow_btn)
                QWidget.setTabOrder(self._overflow_btn, self._name_edit)
            self._action_layout_state = state
            self._action_bar.updateGeometry()
            if (
                focus is not None
                and focus in owned
                and focus.isVisible()
                and focus.isEnabled()
            ):
                current = QApplication.focusWidget()
                if current is not focus:
                    focus.setFocus(Qt.FocusReason.OtherFocusReason)
        finally:
            self._action_layout_busy = False

    # ── Public API ────────────────────────────────────────────────────────────

    @property
    def target(self):
        return self._target

    @property
    def uses_source_apply(self) -> bool:
        return self._apply_edit is not None and self._source_get is not None

    def bind_source(self, getter: Optional[Callable[[], str]]) -> None:
        """Optional ``() -> str`` for Esc and for the source write."""
        self._source_get = getter
        self._sync_properties_button()

    def bind_apply(self, apply_edit: Optional[Callable]) -> None:
        """``(SourceEdit) -> bool``: one undoable editor write + run."""
        self._apply_edit = apply_edit
        self._sync_properties_button()

    def source_text(self) -> str:
        if self._source_get is None:
            return ''
        return self._source_get()

    def load(self, target) -> None:
        """List ``target``'s configuration rows. ``None`` clears."""
        pending = self._pending_focus_name
        from_names = self._pending_focus_from_names
        replaced = self._pending_rename_old
        claim = self._panel_owns_focus()
        self._pending_focus_name = None
        self._pending_focus_from_names = None
        self._pending_rename_old = None
        self._cancel_add_ui()
        self._hide_caption()
        self._stale = False
        self._add_btn.setEnabled(True)
        self._target = target
        self._sync_table_button()
        self._sync_properties_button()
        self._rebuild()
        self._honor_pending_add_focus(
            pending, from_names, claim, replaced=replaced)

    def clear(self) -> None:
        self._pending_focus_name = None
        self._pending_focus_from_names = None
        self._pending_rename_old = None
        self._cancel_add_ui()
        self._stale = False
        self._add_btn.setEnabled(True)
        self._target = None
        self._sync_table_button()
        self._sync_properties_button()
        self._tree.clear()
        self._header.setText(PANEL_TITLE)
        self._hide_caption()

    def mark_last_good(self) -> None:
        """Grey the last successful list after a failed run."""
        if self._target is None and not self.row_names():
            self.clear()
            return
        self._pending_focus_name = None
        self._pending_focus_from_names = None
        self._pending_rename_old = None
        self._stale = True
        self._cancel_add_ui()
        self._hide_caption()
        self._add_btn.setEnabled(False)
        self._sync_table_button()
        self._sync_properties_button()
        self._paint_stale()

    def row_names(self) -> tuple[str, ...]:
        names = []
        for i in range(self._tree.topLevelItemCount()):
            names.append(self._row_name(self._tree.topLevelItem(i)))
        return tuple(names)

    def row_item(self, name: str):
        for i in range(self._tree.topLevelItemCount()):
            item = self._tree.topLevelItem(i)
            if self._row_name(item) == name:
                return item
        return None

    @staticmethod
    def _row_name(item) -> str:
        name = item.data(0, Qt.ItemDataRole.UserRole)
        if isinstance(name, str) and name:
            return name
        text = item.text(0)
        if text.startswith(f'{ACTIVE_MARK} '):
            return text[len(ACTIVE_MARK) + 1:]
        return text

    def is_row_bold(self, name: str) -> bool:
        item = self.row_item(name)
        if item is None:
            return False
        return bool(item.font(0).bold())

    def select_row(self, name: str) -> bool:
        item = self.row_item(name)
        if item is None:
            return False
        self._tree.setCurrentItem(item)
        self._tree.scrollToItem(item)
        return True

    def selected_name(self) -> Optional[str]:
        item = self._tree.currentItem()
        if item is None:
            return None
        name = item.data(0, Qt.ItemDataRole.UserRole)
        return name if isinstance(name, str) else item.text(0)

    def context_menu_labels(self) -> tuple[str, ...]:
        return (ACTIVATE_LABEL, ADD_LABEL)

    def begin_add(self) -> None:
        """Show the inline name field. Does not mutate the table."""
        if (self._target is None or self._adding or self._renaming
                or self._stale):
            return
        names, active = configuration_rows(self._target)
        self._adding = True
        self._pending_focus_name = None
        self._pending_focus_from_names = None
        self._hide_caption()
        self._add_btn.hide()
        if getattr(self, '_table_btn', None) is not None:
            self._table_btn.hide()
        if getattr(self, '_overflow_btn', None) is not None:
            self._overflow_btn.hide()
        suggested = suggested_copy_name(active, names)
        self._name_edit.setText(suggested)
        self._name_edit.show()
        self._sync_action_layout(force=True)
        self._name_edit.setFocus(Qt.FocusReason.OtherFocusReason)
        self._name_edit.selectAll()

    def commit_add(self) -> bool:
        """Create the named row from the inline field.

        Duplicate refuses with ``CONFIGURATION_EXISTS``. Blank
        refuses with ``CONFIGURATION_EMPTY_NAME``. Neither
        pushes undo. Naming refusals keep the editor and name
        a visible correction; other source failures do not.
        """
        if not self._adding or self._target is None or self._stale:
            return False
        raw = self._name_edit.text()
        name = raw.strip() if isinstance(raw, str) else ''
        names, active = configuration_rows(self._target)
        if not name:
            self._refuse_name(CONFIGURATION_EMPTY_NAME, EMPTY_NAME_REMEDY)
            return False
        taken = colliding_name(name, names)
        if taken is not None:
            self._refuse_name(
                CONFIGURATION_EXISTS.format(name=taken),
                DUPLICATE_NAME_REMEDY,
            )
            return False
        from_names = self.row_names()
        claim = self._panel_owns_focus()
        self._pending_focus_name = name
        self._pending_focus_from_names = from_names
        if self.uses_source_apply:
            edit = apply_add(
                self.source_text(), name, copy_from=active)
            if isinstance(edit, Refusal):
                self._pending_focus_name = None
                self._pending_focus_from_names = None
                self._show_caption(str(edit))
                self._focus_name_editor()
                return False
            if not self._apply_edit(edit):
                self._pending_focus_name = None
                self._pending_focus_from_names = None
                if self._caption.isHidden():
                    self._show_caption(WRITE_REFUSED)
                self._focus_name_editor()
                return False
            pending = self._pending_focus_name
            from_after = self._pending_focus_from_names
            self._pending_focus_name = None
            self._pending_focus_from_names = None
            self._cancel_add_ui()
            self._hide_caption()
            self._honor_pending_add_focus(pending, from_after, claim)
            if pending and self.row_item(pending) is None and claim:
                self._focus_visible(self._tree)
            self.added.emit(name)
            self.status_message.emit(STATUS_ADD.format(name=name))
            return True
        add = getattr(self._target, 'add_configuration', None)
        if not callable(add):
            self._pending_focus_name = None
            self._pending_focus_from_names = None
            return False
        try:
            add(name, copy_from=active)
        except ValueError as exc:
            self._pending_focus_name = None
            self._pending_focus_from_names = None
            self._show_caption(str(exc))
            self._focus_name_editor()
            return False
        self._pending_focus_name = None
        self._pending_focus_from_names = None
        self._cancel_add_ui()
        self._hide_caption()
        self._rebuild(select=name)
        if claim:
            self._focus_visible(self._tree)
        self.added.emit(name)
        self.status_message.emit(STATUS_ADD.format(name=name))
        return True

    def cancel_add(self) -> None:
        """Esc: drop the inline field. The bound source is untouched."""
        claim = self._panel_owns_focus()
        self._pending_focus_name = None
        self._pending_focus_from_names = None
        self._pending_rename_old = None
        self._cancel_add_ui()
        self._hide_caption()
        if claim:
            self._focus_visible(self._add_btn)

    def _commit_name_field(self) -> None:
        if self._renaming:
            self.commit_rename()
            return
        self.commit_add()

    def begin_rename(self, name: str) -> None:
        """Show the inline name field prefilled with ``name``."""
        if (self._target is None or self._adding or self._renaming
                or self._stale):
            return
        if not isinstance(name, str) or not name:
            return
        if name == DEFAULT_CONFIGURATION_NAME:
            return
        names, _active = configuration_rows(self._target)
        if name not in names:
            return
        self._renaming = True
        self._rename_old = name
        self._pending_focus_name = None
        self._pending_focus_from_names = None
        self._hide_caption()
        self._add_btn.hide()
        if getattr(self, '_table_btn', None) is not None:
            self._table_btn.hide()
        if getattr(self, '_overflow_btn', None) is not None:
            self._overflow_btn.hide()
        self._name_edit.setText(name)
        self._name_edit.show()
        self._sync_action_layout(force=True)
        self._name_edit.setFocus(Qt.FocusReason.OtherFocusReason)
        self._name_edit.selectAll()

    def commit_rename(self) -> bool:
        """Rename the row from the inline field. One undo step."""
        if (not self._renaming or self._target is None or self._stale
                or not isinstance(self._rename_old, str)):
            return False
        old = self._rename_old
        raw = self._name_edit.text()
        name = raw.strip() if isinstance(raw, str) else ''
        names, _active = configuration_rows(self._target)
        if not name:
            self._refuse_name(CONFIGURATION_EMPTY_NAME, EMPTY_NAME_REMEDY)
            return False
        others = [
            existing for existing in names
            if str(existing).casefold() != old.casefold()
        ]
        taken = colliding_name(name, others)
        if taken is not None:
            self._refuse_name(
                CONFIGURATION_EXISTS.format(name=taken),
                DUPLICATE_NAME_REMEDY,
            )
            return False
        if name == old:
            # Same name: nothing to write, so do not claim a rename
            # (#4540 UXC MED). Close the field like a commit.
            claim = self._panel_owns_focus()
            self._cancel_add_ui()
            self._hide_caption()
            if claim:
                self._focus_visible(self._tree)
            self.status_message.emit(STATUS_RENAME_UNCHANGED)
            return True
        from_names = self.row_names()
        claim = self._panel_owns_focus()
        self._pending_focus_name = name
        self._pending_focus_from_names = from_names
        self._pending_rename_old = old
        if self.uses_source_apply:
            edit = apply_rename(self.source_text(), old, name)
            if isinstance(edit, Refusal):
                self._pending_focus_name = None
                self._pending_focus_from_names = None
                self._pending_rename_old = None
                message = edit.message
                if message == CONFIGURATION_EMPTY_NAME:
                    self._refuse_name(message, EMPTY_NAME_REMEDY)
                elif message.startswith('Configuration ') and (
                        'already exists' in message):
                    self._refuse_name(message, DUPLICATE_NAME_REMEDY)
                else:
                    self._show_caption(str(edit))
                    self._focus_name_editor()
                return False
            if not self._apply_edit(edit):
                self._pending_focus_name = None
                self._pending_focus_from_names = None
                self._pending_rename_old = None
                if self._caption.isHidden():
                    self._show_caption(WRITE_REFUSED)
                self._focus_name_editor()
                return False
            pending = self._pending_focus_name
            from_after = self._pending_focus_from_names
            replaced = self._pending_rename_old
            self._pending_focus_name = None
            self._pending_focus_from_names = None
            self._pending_rename_old = None
            self._cancel_add_ui()
            self._hide_caption()
            self._honor_pending_add_focus(
                pending, from_after, claim, replaced=replaced)
            self.status_message.emit(
                STATUS_RENAME.format(old=old, new=name))
            return True
        rename = getattr(self._target, 'rename_configuration', None)
        if not callable(rename):
            self._pending_focus_name = None
            self._pending_focus_from_names = None
            return False
        try:
            rename(old, name)
        except ValueError as exc:
            self._pending_focus_name = None
            self._pending_focus_from_names = None
            self._pending_rename_old = None
            message = str(exc)
            if message == CONFIGURATION_EMPTY_NAME:
                self._refuse_name(message, EMPTY_NAME_REMEDY)
            elif message.startswith('Configuration ') and (
                    'already exists' in message):
                self._refuse_name(message, DUPLICATE_NAME_REMEDY)
            else:
                self._show_caption(message)
                self._focus_name_editor()
            return False
        self._pending_focus_name = None
        self._pending_focus_from_names = None
        self._pending_rename_old = None
        self._cancel_add_ui()
        self._hide_caption()
        self._rebuild(select=name)
        if claim:
            self._focus_visible(self._tree)
        self.status_message.emit(STATUS_RENAME.format(old=old, new=name))
        return True

    def delete_configuration(self, name: str) -> bool:
        """Drop the named row. Default and the active row stay."""
        if self._stale or self._target is None:
            return False
        if not isinstance(name, str) or not name:
            return False
        names, active = configuration_rows(self._target)
        if name not in names:
            return False
        if name == DEFAULT_CONFIGURATION_NAME or name == active:
            return False
        if self.uses_source_apply:
            edit = apply_remove(self.source_text(), name)
            if isinstance(edit, Refusal):
                self._show_caption(str(edit))
                return False
            if not self._apply_edit(edit):
                if self._caption.isHidden():
                    self._show_caption(WRITE_REFUSED)
                return False
            self.status_message.emit(STATUS_DELETE.format(name=name))
            return True
        remove = getattr(self._target, 'remove_configuration', None)
        if not callable(remove):
            return False
        try:
            remove(name)
        except ValueError as exc:
            self._show_caption(str(exc))
            return False
        self._rebuild()
        self.status_message.emit(STATUS_DELETE.format(name=name))
        return True

    def activate(self, name: str) -> bool:
        """Switch the live row and announce it. One undo step."""
        if self._stale:
            return False
        if self._target is None or not isinstance(name, str) or not name:
            return False
        names, active = configuration_rows(self._target)
        if name not in names:
            return False
        if name == active:
            # #3598: say why nothing happened; nothing is written.
            self.status_message.emit(STATUS_ALREADY_ACTIVE.format(name=name))
            return False
        if self.uses_source_apply:
            edit = apply_switch(self.source_text(), name)
            if isinstance(edit, Refusal):
                self._show_caption(str(edit))
                return False
            if not self._apply_edit(edit):
                if self._caption.isHidden():
                    self._show_caption(WRITE_REFUSED)
                return False
            self.activated.emit(name)
            self.status_message.emit(
                getattr(edit, 'summary', '') or STATUS_SWITCH.format(name=name))
            return True
        switch = getattr(self._target, 'activate_configuration', None)
        if not callable(switch):
            switch = getattr(self._target, 'set_active_configuration', None)
        if not callable(switch):
            return False
        switch(name)
        self._rebuild(select=name)
        self.activated.emit(name)
        self.status_message.emit(STATUS_SWITCH.format(name=name))
        return True

    def open_design_table(self):
        """Build the Design Table dialog. Tests call this instead of ``exec``."""
        if self._target is None:
            return None
        if self._stale:
            self._show_caption(STALE_DOCK)
            return None
        unsupported = None
        if not host_supports_design_table(self._target):
            unsupported = TABLE_UNSUPPORTED
            self._table_btn.setToolTip(DESIGN_TABLE_ASSEMBLY_TIP)
        source = self.source_text() if self.uses_source_apply else ''
        apply_edit = self._apply_edit if self.uses_source_apply else None
        getter = self._source_get if self.uses_source_apply else None
        return DesignTableDialog(
            self,
            target=self._target,
            source=source,
            apply_edit=apply_edit,
            unsupported=unsupported,
            source_get=getter,
        )

    def begin_design_table(self) -> bool:
        """Show Design Table… (exec). Assemblies get the unsupported page."""
        dialog = self.open_design_table()
        if dialog is None:
            return False
        result = dialog.exec()
        if dialog.committed:
            self._hide_caption()
            if not self.uses_source_apply:
                self._rebuild()
            summary = ''
            edit = dialog.last_edit
            if edit is not None:
                summary = getattr(edit, 'summary', '') or ''
            self.status_message.emit(
                summary or f'{DESIGN_TABLE_TITLE} applied.')
            return True
        return bool(result)

    def live_context_menu(self, item=None):
        """Activate / Add… / Design Table… / Part Properties… / Rename… / Delete."""
        menu = self.context_menu(item)
        menu.setToolTipsVisible(True)
        self._append_design_table_action(menu)
        self._append_properties_action(menu)
        self._append_rename_delete_actions(menu, item)
        return menu

    def overflow_menu(self):
        """⋯ menu on the dock control bar (Part Properties…)."""
        btn = getattr(self, '_overflow_btn', None)
        if btn is None:
            return None
        return btn.menu()

    def open_part_properties(self):
        """Build the Part Properties dialog. Tests call this instead of ``exec``."""
        reason = self._properties_disabled_reason()
        if reason is not None:
            self._show_caption(reason)
            return None
        source = self.source_text() if self.uses_source_apply else ''
        apply_edit = self._apply_edit if self.uses_source_apply else None
        getter = self._source_get if self.uses_source_apply else None
        return ProductPropertiesDialog(
            self,
            target=self._target,
            source=source,
            apply_edit=apply_edit,
            source_get=getter,
            target_get=lambda: self._target,
        )

    def begin_part_properties(self) -> bool:
        """Show Part Properties… (exec). Disabled states do not open it."""
        dialog = self.open_part_properties()
        if dialog is None:
            return False
        result = dialog.exec()
        if dialog.committed:
            self._hide_caption()
            summary = ''
            edit = dialog.last_edit
            if edit is not None:
                summary = getattr(edit, 'summary', '') or ''
            self.status_message.emit(
                summary or f'{PROPERTIES_TITLE} applied.')
            return True
        return bool(result)

    # ── Tree building ─────────────────────────────────────────────────────────

    def _rebuild(self, select: Optional[str] = None) -> None:
        self._tree.clear()
        names, active = configuration_rows(self._target)
        n = len(names)
        noun = 'row' if n == 1 else 'rows'
        if self._target is None:
            self._header.setText(PANEL_TITLE)
            return
        if self._stale:
            self._header.setText(f'{PANEL_TITLE}  ·  {LAST_GOOD_NOTE}')
        else:
            self._header.setText(f'{PANEL_TITLE}  ·  {n} {noun}')
        ink = _theme_colors()
        colour = ink['subtext'] if self._stale else ink['text']
        for name in names:
            item = QTreeWidgetItem(self._tree)
            if name == active:
                item.setText(0, f'{ACTIVE_MARK} {name}')
            else:
                item.setText(0, name)
            item.setData(0, Qt.ItemDataRole.UserRole, name)
            item.setForeground(0, QBrush(QColor(colour)))
            font = item.font(0)
            tip = []
            if name == active:
                font.setBold(True)
                tip.append(f'{name} (active)')
            else:
                font.setBold(False)
            if not self._stale:
                note = stale_override_note(self._target, name)
                if note:
                    tip.append(note)
                kinds = stale_override_kind_note(self._target, name)
                if kinds:
                    tip.append(kinds)
            if tip:
                item.setToolTip(0, tooltip_html('\n'.join(tip)))
            item.setFont(0, font)
        if select:
            self.select_row(select)

    def _paint_stale(self) -> None:
        self._rebuild()

    def _on_item_double_clicked(self, item: 'QTreeWidgetItem', _col: int) -> None:
        self._activate_item(item)

    def _on_item_activated(self, item: 'QTreeWidgetItem', _col: int) -> None:
        self._activate_item(item)

    def _activate_item(self, item) -> None:
        name = item.data(0, Qt.ItemDataRole.UserRole)
        if not isinstance(name, str):
            return
        # One real double-click emits itemDoubleClicked and then
        # itemActivated from the same mouse event: act once (#4527 UI
        # LOW, the already-active status was said twice).
        if self._activation_echo == name:
            return
        self._activation_echo = name
        QTimer.singleShot(0, self._clear_activation_echo)
        self.activate(name)

    def _clear_activation_echo(self) -> None:
        self._activation_echo = None

    def context_menu(self, item=None) -> 'QMenu':
        """Activate / Add… — tests trigger actions without ``exec``."""
        menu = QMenu(self)
        ink = _theme_colors()
        menu.setStyleSheet(f"""
            QMenu {{ background: {ink['surface']}; color: {ink['text']};
                     border: 1px solid {ink['overlay']}; font-size: 11px; }}
            QMenu::item:selected {{ background: {ink['overlay']}; }}
        """)
        activate_act = menu.addAction(ACTIVATE_LABEL)
        name = None
        if item is not None:
            raw = item.data(0, Qt.ItemDataRole.UserRole)
            name = raw if isinstance(raw, str) else item.text(0)
        activate_act.setEnabled(
            bool(name) and not self._stale and self._target is not None)
        add_act = menu.addAction(ADD_LABEL)
        add_act.setEnabled(self._target is not None and not self._stale)
        activate_act.triggered.connect(
            lambda _=False, n=name: self.activate(n) if n else None)
        add_act.triggered.connect(self.begin_add)
        return menu

    def _on_context_menu(self, pos) -> None:
        item = self._tree.itemAt(pos)
        menu = self.live_context_menu(item)
        menu.exec(self._tree.viewport().mapToGlobal(pos))

    def _cancel_add_ui(self) -> None:
        self._adding = False
        self._renaming = False
        self._rename_old = None
        self._name_edit.hide()
        self._name_edit.clear()
        self._hide_guidance()
        self._add_btn.show()
        if getattr(self, '_table_btn', None) is not None:
            self._table_btn.show()
            self._sync_table_button()
        if getattr(self, '_overflow_btn', None) is not None:
            self._overflow_btn.show()
            self._sync_properties_button()
        self._sync_action_layout(force=True)
        self._release_hidden_focus()

    def _sync_table_button(self) -> None:
        btn = getattr(self, '_table_btn', None)
        if btn is None:
            return
        btn.setEnabled(self._target is not None and not self._stale)
        if self._target is None:
            btn.setToolTip(DESIGN_TABLE_TIP)
        elif host_supports_design_table(self._target):
            btn.setToolTip(DESIGN_TABLE_TIP)
        else:
            btn.setToolTip(DESIGN_TABLE_ASSEMBLY_TIP)

    def _append_design_table_action(self, menu) -> None:
        act = menu.addAction(DESIGN_TABLE_LABEL)
        act.setEnabled(self._target is not None and not self._stale)
        if self._target is not None and not host_supports_design_table(
                self._target):
            act.setToolTip(DESIGN_TABLE_ASSEMBLY_TIP)
        else:
            act.setToolTip(DESIGN_TABLE_TIP)
        act.triggered.connect(self.begin_design_table)

    def _properties_disabled_reason(self) -> Optional[str]:
        if self._target is None:
            return NO_TARGET
        if self._stale:
            return PROPERTIES_STALE_DOCK
        if not host_supports_part_properties(self._target):
            return NOT_A_PART
        if not self.uses_source_apply:
            return UNBOUND
        return None

    def _sync_properties_button(self) -> None:
        btn = getattr(self, '_overflow_btn', None)
        act = getattr(self, '_props_act', None)
        if btn is None:
            return
        reason = self._properties_disabled_reason()
        enabled = reason is None
        btn.setEnabled(enabled)
        if act is not None:
            act.setEnabled(enabled)
            act.setToolTip(reason or PROPERTIES_TIP)
        btn.setToolTip(reason or PROPERTIES_TIP)

    def _append_properties_action(self, menu) -> None:
        act = menu.addAction(PROPERTIES_LABEL)
        reason = self._properties_disabled_reason()
        act.setEnabled(reason is None)
        act.setToolTip(reason or PROPERTIES_TIP)
        act.triggered.connect(self.begin_part_properties)

    def _append_rename_delete_actions(self, menu, item) -> None:
        name = None
        if item is not None:
            raw = item.data(0, Qt.ItemDataRole.UserRole)
            name = raw if isinstance(raw, str) else item.text(0)
        rename_ok, delete_ok, rename_why, delete_why = (
            self._rename_delete_state(name))
        rename_act = menu.addAction(RENAME_LABEL)
        rename_act.setEnabled(rename_ok)
        delete_act = menu.addAction(DELETE_LABEL)
        delete_act.setEnabled(delete_ok)
        # Same rule as the refusal caption tooltip: a quoted Thin<B>
        # stays literal. Status tips stay the raw sentence so a
        # status-bar listener can show them as plain text.
        rename_act.setToolTip(
            tooltip_html(rename_why) if rename_why and Qt.mightBeRichText(
                rename_why) else (rename_why or ''))
        rename_act.setStatusTip(rename_why or '')
        delete_act.setToolTip(
            tooltip_html(delete_why) if delete_why and Qt.mightBeRichText(
                delete_why) else (delete_why or ''))
        delete_act.setStatusTip(delete_why or '')
        rename_act.triggered.connect(
            lambda _=False, n=name: self.begin_rename(n) if n else None)
        delete_act.triggered.connect(
            lambda _=False, n=name: (
                self.delete_configuration(n) if n else None))

    def _caption_inner_width(self) -> int:
        label = self._caption
        width = max(int(label.width() or 0), int(self.width() or 0), 1)
        margins = label.contentsMargins()
        inner = width - margins.left() - margins.right() - 16
        return max(inner, 1)

    def _paint_caption_text(self, full: str) -> None:
        metrics = QFontMetrics(self._caption.font())
        shown = _elide_unbreakable_caption(
            full, metrics, self._caption_inner_width())
        self._caption.setText(shown)

    def _fit_caption(self) -> None:
        label = self._caption
        if label.isHidden() or not getattr(self, '_caption_full', ''):
            label.setMinimumHeight(0)
            return
        self._paint_caption_text(self._caption_full)
        # QLabel.heightForWidth never reports below minimumHeight; clear
        # the old floor first so a shorter text or a wider panel shrinks.
        label.setMinimumHeight(0)
        width = max(int(label.width() or 0), int(self.width() or 0), 1)
        needed = int(label.heightForWidth(width) or 0)
        label.setMinimumHeight(needed)
        label.updateGeometry()

    def _show_caption(self, text: str) -> None:
        self._hide_guidance()
        full = str(text)
        self._caption_full = full
        # Same text as the caption; a quoted Thin<B> stays literal.
        self._caption.setToolTip(
            tooltip_html(full) if Qt.mightBeRichText(full) else full)
        self._caption.show()
        self._paint_caption_text(full)
        self._fit_caption()

    def _hide_caption(self) -> None:
        self._caption_full = ''
        self._caption.hide()
        self._caption.clear()
        self._caption.setToolTip('')
        self._caption.setMinimumHeight(0)
        self._hide_guidance()

    def _show_name_guidance(self, text: str) -> None:
        label = getattr(self, '_guidance', None)
        if label is None:
            return
        label.setText(text)
        label.setAccessibleName(text)
        self._name_edit.setAccessibleDescription(text)
        layout = getattr(self, '_actions_layout', None)
        if layout is not None and layout.indexOf(label) < 0:
            layout.addWidget(label)
        label.show()
        if getattr(self, '_action_bar', None) is not None:
            self._action_bar.updateGeometry()

    def _hide_guidance(self) -> None:
        label = getattr(self, '_guidance', None)
        if label is None:
            return
        layout = getattr(self, '_actions_layout', None)
        if layout is not None and layout.indexOf(label) >= 0:
            layout.removeWidget(label)
        label.hide()
        label.clear()
        label.setAccessibleName('')
        self._name_edit.setAccessibleDescription('')
        if getattr(self, '_action_bar', None) is not None:
            self._action_bar.updateGeometry()

    def _refuse_name(self, diagnostic: str, remedy: str) -> None:
        """Keep the editor, the typed text, and both messages."""
        self._show_caption(diagnostic)
        self._show_name_guidance(remedy)
        self._focus_name_editor()

    def _focus_name_editor(self) -> None:
        if self._blur_committing:
            # Focus-out refusal: keep the field and its correction
            # open, but never pull focus back from where it went.
            return
        if self._name_edit.isVisible() and self._name_edit.isEnabled():
            self._name_edit.setFocus(Qt.FocusReason.OtherFocusReason)

    def _panel_owns_focus(self) -> bool:
        if self._blur_committing:
            # Focus already went where the user put it; do not move it.
            return False
        current = QApplication.focusWidget()
        if current is None:
            return False
        return current is self or self.isAncestorOf(current)

    def _focus_visible(self, widget) -> None:
        if widget is None or not widget.isVisible() or not widget.isEnabled():
            return
        widget.setFocus(Qt.FocusReason.OtherFocusReason)

    def _release_hidden_focus(self) -> None:
        current = QApplication.focusWidget()
        if current is None:
            return
        if current is not self and not self.isAncestorOf(current):
            return
        if not current.isVisible() or not current.isEnabled():
            current.clearFocus()

    def _honor_pending_add_focus(
        self, pending, from_names, claim: bool,
        *, replaced=None,
    ) -> None:
        """Select the new row after Add/Rename, never a stale other document."""
        if not pending:
            return
        new_names = self.row_names()
        if pending not in new_names:
            return
        old = set(from_names or ())
        new = set(new_names)
        added = new - old
        dropped = old - new
        if added <= {pending} and not dropped:
            pass
        elif (
            replaced is not None
            and added == {pending}
            and dropped == {replaced}
        ):
            pass
        else:
            return
        self.select_row(pending)
        if claim:
            self._focus_visible(self._tree)

    def _on_name_edited(self, _text: str) -> None:
        self._hide_caption()

    def eventFilter(self, obj, event):
        if obj is getattr(self, '_name_edit', None) and _QT:
            if event.type() == QEvent.Type.KeyPress:
                if event.key() == Qt.Key.Key_Escape:
                    self.cancel_add()
                    return True
            elif event.type() == QEvent.Type.FocusOut:
                self._commit_on_blur(event.reason())
        return super().eventFilter(obj, event)

    # Focus moving to another app window, a popup, or the ✓/✕ buttons
    # is not "leaving the field": ✕ must still cancel with no write.
    _BLUR_KEEP_REASONS = (
        'ActiveWindowFocusReason', 'PopupFocusReason', 'MenuBarFocusReason',
    )

    def _commit_on_blur(self, reason) -> None:
        """Focus-out commits a valid name (one undo step, #4527 UXC MED).

        An invalid name runs the same refusal as Enter and keeps the
        field open with its correction. Esc and ✕ stay the only
        cancel.
        """
        if self._blur_committing or self._stale or self._target is None:
            return
        if not (self._adding or self._renaming):
            return
        if getattr(reason, 'name', '') in self._BLUR_KEEP_REASONS:
            return
        if QApplication.activePopupWidget() is not None:
            return
        to = QApplication.focusWidget()
        if to is not None and Qt.WindowType.Popup in to.window().windowFlags():
            return
        if to in (self._name_ok_btn, self._name_cancel_btn, self._name_edit):
            return
        self._blur_committing = True
        try:
            self._commit_name_field()
        finally:
            self._blur_committing = False
