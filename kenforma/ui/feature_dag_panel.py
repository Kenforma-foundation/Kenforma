"""
kenforma.ui.feature_dag_panel
=============================
FeatureDagPanel — dockable view of the active Part's feature DAG.

The left-hand feature tree is a flat build-order list. This panel
unfolds the same nodes as a dependency tree: a feature that names
another (a sketch an extrude consumes, a seed a pattern copies) sits
above the features that use it. A node with two parents appears
under both — that is a DAG drawn as a tree, not a second graph.

The edges themselves come from ``kenforma.ui.feature_dag.feature_dag``,
which reads ``FeatureNode.children`` and the geometry-hash reference
keys. This widget does not decide what depends on what.

Layout
------
┌──────────────────────────────────────────┐
│ Feature DAG · bracket  ·  4 feat / 2 edges│
├──────────────────────────────────────────┤
│ profile → Boss1 · hole → Cut1            │ ← edge caption
├──────────────┬───────────────────────────┤
│ Feature      │ Uses                      │
├──────────────┼───────────────────────────┤
│ ▶ profile    │                           │
│     Boss1    │ profile                   │
│ ▶ hole       │                           │
│     Cut1     │ hole                      │
└──────────────┴───────────────────────────┘

Interactions
------------
- Click a feature row → select it (same ``feature_selected`` the
  feature tree already speaks). The window focuses the tree row.
- Roots start expanded so a small part's whole DAG is visible.

Signals
-------
feature_selected(str)  A feature name was clicked or jumped to.
"""

from __future__ import annotations

from typing import Optional, TYPE_CHECKING

from kenforma.ui.feature_dag import FeatureDag, empty_dag, feature_dag

try:
    from PyQt6.QtWidgets import (
        QWidget, QVBoxLayout, QLabel, QTreeWidget, QTreeWidgetItem,
        QHeaderView,
    )
    from PyQt6.QtCore import Qt, pyqtSignal
    from PyQt6.QtGui import QColor, QBrush, QFont, QFontDatabase
    _QT = True
except ImportError:                                # pragma: no cover
    _QT = False

if TYPE_CHECKING:
    from kenforma.part import Part


# ── Catppuccin Mocha palette (matches feature_tree.py) ────────────────────────
_BG      = '#11111b'
_SURFACE = '#1e1e2e'
_MANTLE  = '#181825'
_OVERLAY = '#313244'
_TEXT    = '#cdd6f4'
_SUBTEXT = '#6c7086'
_GREEN   = '#a6e3a1'
_YELLOW  = '#f9e2af'
_BLUE    = '#89b4fa'
_MAUVE   = '#cba6f7'
_TEAL    = '#94e2d5'
_PEACH   = '#fab387'

_KIND_COLOR = {
    'sketch':           _TEAL,
    'extrude':          _BLUE,
    'cut_extrude':      _PEACH,
    'revolve':          _MAUVE,
    'pattern_linear':   _YELLOW,
    'pattern_circular': _YELLOW,
    'loft':             _MAUVE,
    'sweep':            _MAUVE,
    'shell':            _BLUE,
    'draft':            _GREEN,
    'thicken':          _BLUE,
    'offset_face':      _GREEN,
    'delete_face':      _PEACH,
    'move_face':        _MAUVE,
    'rotate_face':      _MAUVE,
    'rib':              _BLUE,
    'fillet':           _GREEN,
    'chamfer':          _GREEN,
    'union':            _BLUE,
    'difference':       _PEACH,
    'intersection':     _MAUVE,
    'smooth_union':     _BLUE,
    'mirror':           _YELLOW,
    'reference_axis':   _YELLOW,
    'reference_point':  _YELLOW,
    'coordinate_system': _YELLOW,
}

_KIND_LABEL = {
    'sketch':           'SK',
    'extrude':          'EX',
    'cut_extrude':      'CUT',
    'revolve':          'REV',
    'pattern_linear':   'PAT',
    'pattern_circular': 'PAT',
    'union':            'UN',
    'difference':       'DIF',
    'fillet':           'FIL',
    'chamfer':          'CHA',
    'draft':            'DRA',
    'mirror':           'MIR',
    'rib':              'RIB',
    'move_face':        'MOV',
    'rotate_face':      'ROT',
    'reference_axis':   'AX',
    'reference_point':  'PT',
    'coordinate_system': 'CS',
}


def _kind_badge(kind: str) -> str:
    return _KIND_LABEL.get(kind, kind[:3].upper())


class FeatureDagPanel(QWidget if _QT else object):
    """Dockable dependency view of the current Part's feature graph."""

    if _QT:
        feature_selected = pyqtSignal(str)

    def __init__(self, parent=None):
        if not _QT:                                # pragma: no cover
            raise ImportError('PyQt6 required')
        super().__init__(parent)
        self._part = None
        self._dag: FeatureDag = empty_dag()
        self._setup_ui()

    # ── UI setup ──────────────────────────────────────────────────────────────

    def _setup_ui(self):
        self.setAutoFillBackground(True)
        from PyQt6.QtGui import QPalette
        pal = self.palette()
        pal.setColor(QPalette.ColorRole.Window, QColor(_BG))
        self.setPalette(pal)
        self.setMinimumWidth(240)

        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        self._header = QLabel('Feature DAG')
        self._header.setStyleSheet(f"""
            QLabel {{
                background: {_MANTLE};
                color: {_SUBTEXT};
                font-family: 'JetBrains Mono', monospace;
                font-size: 10px;
                padding: 4px 8px;
                border-bottom: 1px solid {_OVERLAY};
            }}
        """)
        root.addWidget(self._header)

        self._edges = QLabel('')
        self._edges.setWordWrap(True)
        self._edges.setStyleSheet(f"""
            QLabel {{
                background: {_SURFACE};
                color: {_YELLOW};
                font-family: 'JetBrains Mono', monospace;
                font-size: 10px;
                padding: 4px 8px;
                border-bottom: 1px solid {_OVERLAY};
            }}
        """)
        self._edges.hide()
        root.addWidget(self._edges)

        self._tree = QTreeWidget()
        self._tree.setHeaderLabels(['Feature', 'Uses'])
        self._tree.setColumnCount(2)
        self._tree.setRootIsDecorated(True)
        self._tree.setIndentation(14)
        self._tree.setAnimated(False)
        self._tree.setExpandsOnDoubleClick(False)
        header = self._tree.header()
        header.setStretchLastSection(True)
        header.setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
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
                background: {_SURFACE};
                color: {_TEXT};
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
                background: {_OVERLAY};
            }}
            QTreeWidget::item:hover {{
                background: {_MANTLE};
            }}
            QHeaderView::section {{
                background: {_MANTLE};
                color: {_SUBTEXT};
                font-family: 'JetBrains Mono', monospace;
                font-size: 10px;
                border: none;
                border-bottom: 1px solid {_OVERLAY};
                padding: 3px 6px;
            }}
        """)
        self._tree.itemClicked.connect(self._on_item_clicked)
        root.addWidget(self._tree, 1)

    # ── Public API ────────────────────────────────────────────────────────────

    @property
    def dag(self) -> FeatureDag:
        return self._dag

    def load_part(self, part: 'Part') -> None:
        """Show the DAG stored on ``part.features``."""
        self._part = part
        self._dag = feature_dag(part)
        self._rebuild()

    def clear(self) -> None:
        self._part = None
        self._dag = empty_dag()
        self._tree.clear()
        self._header.setText('Feature DAG')
        self._edges.hide()
        self._edges.clear()

    def selected_feature_name(self) -> Optional[str]:
        item = self._tree.currentItem()
        if item is None:
            return None
        name = item.data(0, Qt.ItemDataRole.UserRole)
        return name or None

    def select_feature(self, name: str, *, announce: bool = False) -> bool:
        """Select the first row for ``name``. False when it is not shown.

        ``announce`` is for a click originating here. Callers that are
        mirroring the feature tree pass False so the signal does not
        loop back through the window.
        """
        if not name:
            return False
        for item in self._all_items():
            if item.data(0, Qt.ItemDataRole.UserRole) == name:
                self._tree.setCurrentItem(item)
                self._tree.scrollToItem(item)
                if announce:
                    self.feature_selected.emit(name)
                return True
        return False

    # ── Tree building ─────────────────────────────────────────────────────────

    def _rebuild(self) -> None:
        self._tree.clear()
        dag = self._dag
        n_feat = len(dag)
        n_edge = len(dag.edges)
        title = 'Feature DAG'
        if dag.part_name:
            title += f'  ·  {dag.part_name}'
        if n_feat:
            noun = 'feature' if n_feat == 1 else 'features'
            enoun = 'edge' if n_edge == 1 else 'edges'
            title += f'  ·  {n_feat} {noun} / {n_edge} {enoun}'
        self._header.setText(title)

        if dag.edges:
            self._edges.setText('  ·  '.join(dag.edge_labels()))
            self._edges.show()
        else:
            self._edges.hide()
            self._edges.clear()

        if not dag.nodes:
            return

        for root in dag.roots():
            item = self._add_node_item(self._tree, root)
            self._add_dependents(item, root.name, {root.name})
            item.setExpanded(True)

        # A cycle, or a node whose every parent was itself a dependent,
        # would otherwise vanish. Attach any leftover as a top-level
        # row — the caption still lists its edges.
        shown = {item.data(0, Qt.ItemDataRole.UserRole)
                 for item in self._all_items()}
        for node in dag.nodes:
            if node.name not in shown:
                self._add_node_item(self._tree, node)

    def _add_dependents(self, parent_item, name: str, path: set[str]) -> None:
        for child in self._dag.dependents(name):
            if child.name in path:
                continue
            item = self._add_node_item(parent_item, child)
            self._add_dependents(item, child.name, path | {child.name})
            item.setExpanded(True)

    def _add_node_item(self, parent, node) -> 'QTreeWidgetItem':
        item = QTreeWidgetItem(parent)
        badge = _kind_badge(node.kind)
        item.setText(0, f'[{badge}] {node.name}')
        item.setText(1, ', '.join(node.uses))
        item.setToolTip(0, f'{node.kind}  ·  build order {node.index + 1}')
        item.setToolTip(1, 'uses  ' + (', '.join(node.uses) or '—'))
        item.setData(0, Qt.ItemDataRole.UserRole, node.name)
        color = QColor(_KIND_COLOR.get(node.kind, _TEXT))
        item.setForeground(0, QBrush(color))
        item.setForeground(1, QBrush(QColor(_SUBTEXT)))
        return item

    def _all_items(self):
        stack = [self._tree.topLevelItem(i)
                 for i in range(self._tree.topLevelItemCount())]
        while stack:
            item = stack.pop()
            yield item
            for i in range(item.childCount()):
                stack.append(item.child(i))

    def _on_item_clicked(self, item: 'QTreeWidgetItem', _col: int) -> None:
        name = item.data(0, Qt.ItemDataRole.UserRole)
        if name:
            self.feature_selected.emit(name)
