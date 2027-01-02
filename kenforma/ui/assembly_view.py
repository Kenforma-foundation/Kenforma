"""
kenforma.ui.assembly_view
=========================
AssemblyView — assembly tree panel + placed sketch previews.

Layout
------
┌─────────────────────────────────────────────────────────┐
│  Assembly: 'engine_mount'  ·  2 parts  ·  3 mates       │  header
├────────────────────────┬────────────────────────────────┤
│  Instance tree         │  Sketch preview                │
│  ─────────────────     │  (shows selected instance's    │
│  ▼ bracket_1           │   last sketch)                 │
│    bracket.kenforma    │                                │
│    t=[0, 0, 0] in      │                                │
│  ▼ plate_1             │                                │
│    mount_plate…        │                                │
│    t=[0, 0, -0.375] in │                                │
├────────────────────────┴────────────────────────────────┤
│  Mates                                                   │
│  ✓ flange_to_plate   COINCIDENT   residual=0.000e+00    │
│  ✓ x_alignment       ALIGNED      residual=0.000e+00    │
│  ✓ bolt_concentric   CONCENTRIC   residual=0.000e+00    │
└─────────────────────────────────────────────────────────┘

Residual coloring:
    < 1e-6   green  ✓  (satisfied)
    < 1e-3   yellow ~  (close — Round 2 solver will fix)
    ≥ 1e-3   red    ✗  (violated)

Right-clicking an instance
--------------------------
- **Hide / Show** — flip ``PartInstance.hidden`` on that one instance.
- **Isolate / Exit Isolate** — hide every other instance, then restore
  the pre-isolate visibility. Empty space offers Exit Isolate while
  that session is live.
- **Transparent** — a checkable toggle switching that one instance
  between see-through and opaque, so a casing can be looked through to
  the parts it encloses. Drives ``PartInstance.set_transparency``.
- **Open** — emits ``open_instance_requested`` with the instance's
  ``.kenforma`` path, so the main window can load it in the editor
  instead of the user hunting for it in a file dialog. Disabled, with
  the reason as its tooltip, when the source file is missing.

Expand / select
---------------
``select_instance(name)`` is the feature-tree's ``select_feature`` for
this panel: expand the instance, select its row, scroll it into view.
A 3D pick and an F5 restore both go through that one method so the
tree and the viewport cannot disagree about which part is current.

``*`` expands every instance; ``-`` collapses every instance. Those
are tree-local — not window ``QAction``s — so they cannot collide
with the F5 / Ctrl+N double-bind that #221 closed. Left / Right stay
with ``QTreeWidget``.

Which entries appear and what choosing one does live in
``kenforma.ui.assembly_actions`` — plain Python, no Qt — so the rules
are testable without a display. This widget renders and dispatches.
"""

from __future__ import annotations

from typing import Optional, TYPE_CHECKING

import numpy as np

# Pure data helpers — no Qt dependency, safe to import in tests
from kenforma.ui._assembly_data import (
    residual_color  as _residual_color,
    residual_icon   as _residual_icon,
    fmt_translation as _fmt_translation,
    _BG, _SURFACE, _MANTLE, _OVERLAY,
    _TEXT, _SUBTEXT, _GREEN, _YELLOW, _RED, _PEACH, _BLUE,
)
from kenforma.ui.interference import header_clause, partners

# Context-menu row type at the shipped 13 px chrome (scaled with it).
_MENU_PX = 11
_CHROME_PX = 13
from kenforma.ui.tooltip_text import plain_tooltip

# Re-export so tests can import from either location
_GREEN = _GREEN  # noqa: F811

from kenforma.ui.assembly_actions import (
    ACTION_EXIT_ISOLATE, ACTION_FLEXIBLE, ACTION_HIDE,
    ACTION_INSERT_PART, ACTION_ISOLATE, ACTION_MOVE, ACTION_NEW_PART,
    ACTION_OPEN, ACTION_TOGGLE_TRANSPARENCY, VisibilitySession,
    context_menu_entries, empty_space_entries, exit_isolate_message,
    hide_message, instance_source_path, isolate_message, is_flexible,
    is_hidden, is_subassembly, open_message, toggle_hide,
    toggle_transparency, transparency_message,
)

try:
    from PyQt6.QtWidgets import (
        QWidget, QVBoxLayout, QHBoxLayout, QSplitter,
        QLabel, QTreeWidget, QTreeWidgetItem, QSizePolicy,
        QFrame, QMenu,
    )
    from PyQt6.QtCore import Qt, QEvent, pyqtSignal
    from PyQt6.QtGui import QColor, QPalette, QFont, QBrush
    _QT_AVAILABLE = True
except ImportError:
    _QT_AVAILABLE = False

if TYPE_CHECKING:
    from kenforma.assembly import Assembly, PartInstance


class AssemblyView(QWidget if _QT_AVAILABLE else object):
    """
    Assembly viewer — instance tree on left, sketch preview on right.

    Signals
    -------
    instance_selected(PartInstance)       user selected an instance
    mate_selected(str)                    user clicked a mate row (name)
    open_instance_requested(object)       Path of a .kenforma to open
    transparency_changed(object, float)   instance, its new alpha
    visibility_changed()                  hide / isolate / exit-isolate
    status_message(str)                   text for the status bar

    ``select_instance`` / ``expand_all_instances`` / ``collapse_all_instances``
    are the public chrome for expand/select. A 3D pick and an F5 restore
    call ``select_instance``; they do not poke the tree themselves.
    """

    if _QT_AVAILABLE:
        instance_selected       = pyqtSignal(object)
        mate_selected           = pyqtSignal(str)
        open_instance_requested = pyqtSignal(object)   # Path
        transparency_changed    = pyqtSignal(object, float)
        visibility_changed      = pyqtSignal()
        move_requested          = pyqtSignal(object)
        insert_part_requested   = pyqtSignal()
        insert_new_part_requested = pyqtSignal()
        subassembly_flexible_requested = pyqtSignal(str)
        status_message          = pyqtSignal(str)

    def __init__(self, parent=None):
        if not _QT_AVAILABLE:
            raise ImportError("PyQt6 required — pip install PyQt6")
        super().__init__(parent)
        self._assembly: Optional['Assembly'] = None
        self._clash_report = None
        self._insert_enabled = False
        self._insert_reason = ''
        self._new_part_enabled = False
        self._new_part_reason = ''
        self.visibility_session = VisibilitySession()
        self._setup_ui()

    def set_insert_gate(self, enabled: bool, reason: str = '') -> None:
        """Empty-tree Insert part… uses the same gate as File / Ctrl+K."""
        self._insert_enabled = bool(enabled)
        self._insert_reason = reason or ''

    def set_new_part_gate(self, enabled: bool, reason: str = '') -> None:
        """Empty-tree Insert new part… uses the same gate as File / Ctrl+K."""
        self._new_part_enabled = bool(enabled)
        self._new_part_reason = reason or ''

    # ── UI setup ──────────────────────────────────────────────────────────────

    def _setup_ui(self):
        self.setAutoFillBackground(True)
        pal = self.palette()
        pal.setColor(QPalette.ColorRole.Window, QColor(_BG))
        self.setPalette(pal)

        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        # ── Header ────────────────────────────────────────────────────────────
        self._header = QLabel('No assembly loaded')
        # Assembly names are user text; never read them as rich text.
        self._header.setTextFormat(Qt.TextFormat.PlainText)
        self._header.setStyleSheet(f"""
            QLabel {{
                background-color: {_MANTLE};
                color: {_SUBTEXT};
                font-family: 'JetBrains Mono', monospace;
                font-size: 11px;
                padding: 4px 10px;
                border-bottom: 1px solid {_OVERLAY};
            }}
        """)
        root.addWidget(self._header)

        # ── Middle: tree + preview splitter ───────────────────────────────────
        splitter = QSplitter(Qt.Orientation.Horizontal)
        splitter.setStyleSheet(
            f"QSplitter::handle {{ background: {_OVERLAY}; width: 2px; }}"
        )

        # Instance tree
        self._tree = QTreeWidget()
        self._tree.setHeaderHidden(True)
        self._tree.setStyleSheet(f"""
            QTreeWidget {{
                background-color: {_SURFACE};
                color: {_TEXT};
                font-family: 'JetBrains Mono', monospace;
                font-size: 11px;
                border: none;
                outline: none;
            }}
            QTreeWidget::item {{
                padding: 3px 6px;
                border: none;
            }}
            QTreeWidget::item:selected {{
                background-color: {_OVERLAY};
                color: {_TEXT};
            }}
            QTreeWidget::item:hover {{
                background-color: {_MANTLE};
            }}
            QTreeWidget::branch {{
                background-color: {_SURFACE};
            }}
        """)
        self._tree.currentItemChanged.connect(self._on_tree_selection_changed)
        self._tree.installEventFilter(self)
        self._tree.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self._tree.customContextMenuRequested.connect(self._on_context_menu)
        splitter.addWidget(self._tree)

        # Sketch preview for selected instance
        from kenforma.ui.sketch_preview import SketchPreviewWidget
        self._sketch_preview = SketchPreviewWidget()
        splitter.addWidget(self._sketch_preview)
        splitter.setSizes([280, 420])

        root.addWidget(splitter, 1)

        # ── Mate list ─────────────────────────────────────────────────────────
        self._mate_frame = QFrame()
        self._mate_frame.setStyleSheet(f"""
            QFrame {{
                background-color: {_MANTLE};
                border-top: 1px solid {_OVERLAY};
            }}
        """)
        self._mate_frame.setFixedHeight(0)

        mate_layout = QVBoxLayout(self._mate_frame)
        mate_layout.setContentsMargins(8, 4, 8, 4)
        mate_layout.setSpacing(2)

        self._mate_label_title = QLabel('Mates')
        self._mate_label_title.setStyleSheet(
            f"color: {_SUBTEXT}; font-size: 10px; "
            f"font-family: 'JetBrains Mono', monospace;"
        )
        mate_layout.addWidget(self._mate_label_title)

        self._mate_rows: list[QLabel] = []
        self._selected_mate_name = ''
        self._mate_container = QWidget()
        self._mate_container.setStyleSheet("background: transparent;")
        self._mate_inner = QVBoxLayout(self._mate_container)
        self._mate_inner.setContentsMargins(0, 0, 0, 0)
        self._mate_inner.setSpacing(1)
        mate_layout.addWidget(self._mate_container)

        root.addWidget(self._mate_frame)

    # ── Public API ────────────────────────────────────────────────────────────

    def load_assembly(self, assembly: 'Assembly',
                      solve_result=None, clash_report=None) -> None:
        self._assembly     = assembly
        self._solve_result = solve_result
        self._clash_report = clash_report
        # F5 builds new instances; the snapshot would point at the old
        # ones. Scratchpad hide / isolate does not survive a run.
        self.visibility_session.clear()
        self._rebuild_tree(assembly)
        self._rebuild_mates(assembly, solve_result)

        n  = assembly.n_instances
        nm = assembly.n_mates

        # Solve status in header
        if solve_result is not None:
            if solve_result.converged:
                solve_str = f'  ·  ✓ solved {solve_result.solve_time_ms:.0f}ms'
            else:
                solve_str = '  ·  ✗ not converged'
        else:
            solve_str = ''

        self._header_stem = (
            f"Assembly: '{assembly.name}'  ·  "
            f"{n} part{'s' if n != 1 else ''}  ·  "
            f"{nm} mate{'s' if nm != 1 else ''}  ·  "
            f"{assembly.classification}{solve_str}"
        )
        self._header.setText(
            f"{self._header_stem}{header_clause(clash_report)}"
        )

        if self._tree.topLevelItemCount() > 0:
            # Quiet: a load is not a user click. Emitting here would
            # overwrite the run's solve line on the status bar every F5.
            first = self._tree.topLevelItem(0)
            self._tree.blockSignals(True)
            self._tree.setCurrentItem(first)
            self._tree.blockSignals(False)
            inst = first.data(0, Qt.ItemDataRole.UserRole)
            if hasattr(inst, 'part'):
                self._show_instance_sketch(inst)

    def apply_clash_report(self, report) -> None:
        """Repaint clash marks from a streamed or finished report.

        The tree does not re-ask the kernel. Rows already on screen
        keep their selection; only the clash decoration and the
        header clause change.
        """
        from kenforma.ui.interference import header_clause

        self._clash_report = report
        for i in range(self._tree.topLevelItemCount()):
            item = self._tree.topLevelItem(i)
            inst = item.data(0, Qt.ItemDataRole.UserRole)
            if inst is not None and hasattr(inst, 'name'):
                self._decorate_instance_item(item, inst)
        stem = getattr(self, '_header_stem', None)
        if stem:
            self._header.setText(f'{stem}{header_clause(report)}')

    def clear(self) -> None:
        self._assembly = None
        self._clash_report = None
        self.visibility_session.clear()
        self._tree.clear()
        self._sketch_preview.clear()
        self._header.setText('No assembly loaded')
        self._mate_frame.setFixedHeight(0)
        self._selected_mate_name = ''
        self._clear_mate_rows()

    # ── Tree building ─────────────────────────────────────────────────────────

    def _rebuild_tree(self, assembly: 'Assembly') -> None:
        self._tree.clear()
        for inst in assembly.instances:
            self._add_instance_item(inst)
        for sub in getattr(assembly, 'subassemblies', ()) or ():
            self._add_subassembly_item(sub)
        self._tree.expandAll()

    def _add_instance_item(self, inst: 'PartInstance') -> 'QTreeWidgetItem':
        root_item = QTreeWidgetItem(self._tree)
        root_item.setData(0, Qt.ItemDataRole.UserRole, inst)
        # Name plus, when the instance is see-through, its alpha. An
        # assembly can declare transparency in the .kenforma, so this is
        # not only reachable through the context menu.
        self._decorate_instance_item(root_item, inst)

        # Source file
        src_item = QTreeWidgetItem(root_item)
        src_item.setText(0, f'  {inst.source_path.name}')
        src_item.setForeground(0, QBrush(QColor(_SUBTEXT)))

        # Transform
        t = inst.transform[:3, 3]
        has_identity = (
            np.allclose(t, 0) and
            np.allclose(inst.transform[:3, :3], np.eye(3))
        )
        t_str = 'fixed at origin' if has_identity else _fmt_translation(t)
        t_item = QTreeWidgetItem(root_item)
        t_item.setText(0, f'  {t_str}')
        t_item.setForeground(0, QBrush(QColor(_SUBTEXT)))

        # Feature count
        if inst.part is not None:
            n = inst.part.n_features
            feat_item = QTreeWidgetItem(root_item)
            feat_item.setText(0, f'  {n} feature{"s" if n != 1 else ""}')
            feat_item.setForeground(0, QBrush(QColor(_SUBTEXT)))

        return root_item

    def _add_subassembly_item(self, sub) -> 'QTreeWidgetItem':
        """A nested insert. Flexible is the context-menu toggle."""
        root_item = QTreeWidgetItem(self._tree)
        root_item.setData(0, Qt.ItemDataRole.UserRole, sub)
        self._decorate_instance_item(root_item, sub)
        src = getattr(sub, 'source_path', None)
        src_name = getattr(src, 'name', None) or (str(src) if src else '')
        if src_name:
            src_item = QTreeWidgetItem(root_item)
            src_item.setText(0, f'  {src_name}')
            src_item.setForeground(0, QBrush(QColor(_SUBTEXT)))
        mode = 'flexible' if is_flexible(sub) else 'rigid'
        mode_item = QTreeWidgetItem(root_item)
        mode_item.setText(0, f'  {mode}')
        mode_item.setForeground(0, QBrush(QColor(_SUBTEXT)))
        child = getattr(sub, 'assembly', None)
        n = getattr(child, 'n_instances', 0) if child is not None else 0
        feat_item = QTreeWidgetItem(root_item)
        feat_item.setText(0, f'  {n} part{"s" if n != 1 else ""}')
        feat_item.setForeground(0, QBrush(QColor(_SUBTEXT)))
        return root_item

    # ── Mate list building ────────────────────────────────────────────────────

    def _rebuild_mates(self, assembly: 'Assembly',
                       solve_result=None) -> None:
        self._clear_mate_rows()
        if not assembly.mates:
            self._mate_frame.setFixedHeight(0)
            return

        h = 20 + len(assembly.mates) * 18 + 12
        self._mate_frame.setFixedHeight(min(h, 120))

        # Prefer post-solve residuals from MateSolveResult when available
        solved_residuals = {}
        if solve_result is not None:
            solved_residuals = solve_result.residuals or {}

        keep = self._selected_mate_name
        for mc in assembly.mates:
            name     = mc.name or '?'
            residual = solved_residuals.get(name, mc.residual())
            icon     = _residual_icon(residual)
            color    = _residual_color(residual)
            row = QLabel(
                f'{icon}  {name:<22s}  '
                f'{mc.kind.name:<12s}  '
                f'residual={residual:.2e}'
            )
            row.setTextFormat(Qt.TextFormat.PlainText)
            row._mate_name = mc.name or ''
            row.setCursor(Qt.CursorShape.PointingHandCursor)
            row.mousePressEvent = (
                lambda event, n=row._mate_name: self._on_mate_row_clicked(n)
            )
            self._mate_inner.addWidget(row)
            self._mate_rows.append(row)
            self._paint_mate_row(row, color, selected=(row._mate_name == keep))
        if keep and not any(getattr(r, '_mate_name', '') == keep
                            for r in self._mate_rows):
            self._selected_mate_name = ''

    def _on_mate_row_clicked(self, name: str) -> None:
        """A mate row was clicked. Selection chrome only — not a write.

        Clicking a mate does not push ChromeUndoStack. Feature-tree
        clicks do not either; box-select is the chrome-history case.
        The name is what a distance-mate drag rewrites.
        """
        self.select_mate(name)
        if name:
            self.mate_selected.emit(name)

    def select_mate(self, name: str) -> None:
        """Mark ``name`` in the list, or clear when it is gone."""
        self._selected_mate_name = name or ''
        for row in self._mate_rows:
            color = getattr(row, '_residual_color', _TEXT)
            self._paint_mate_row(
                row, color,
                selected=getattr(row, '_mate_name', '') == self._selected_mate_name)

    @property
    def selected_mate_name(self) -> str:
        return self._selected_mate_name

    # ── Instance expand / select ──────────────────────────────────────────────

    def selected_instance(self):
        """The PartInstance of the current row, walking up from a child."""
        item = self._instance_item(self._tree.currentItem())
        if item is None:
            return None
        inst = item.data(0, Qt.ItemDataRole.UserRole)
        return inst if inst is not None and hasattr(inst, 'name') else None

    def selected_instance_name(self) -> Optional[str]:
        inst = self.selected_instance()
        return getattr(inst, 'name', None) if inst is not None else None

    def select_instance(self, name: str, *, announce: bool = False) -> bool:
        """Select the instance row, expand it, scroll to it.

        False when there is no such instance — a rename, a removal, or
        a tree that has not been loaded. The jump a 3D pick and an F5
        restore use.

        ``announce`` is for a click originating here. Callers that are
        mirroring the viewport pass False so ``instance_selected`` does
        not loop back through the window. A second select of the same
        instance is quiet even when announce is True, matching
        ``FeatureTreePanel.select_feature``.
        """
        item = self._item_for_instance(name)
        if item is None:
            return False
        inst = item.data(0, Qt.ItemDataRole.UserRole)
        already = self._instance_item(self._tree.currentItem()) is item
        item.setExpanded(True)
        self._tree.blockSignals(True)
        self._tree.setCurrentItem(item)
        self._tree.blockSignals(False)
        self._tree.scrollToItem(item)
        if hasattr(inst, 'part'):
            self._show_instance_sketch(inst)
        if announce and not already:
            self.instance_selected.emit(inst)
        return True

    def clear_instance_selection(self) -> None:
        """Empty-space click in 3D: no row, no sketch."""
        self._tree.blockSignals(True)
        self._tree.clearSelection()
        self._tree.setCurrentItem(None)
        self._tree.blockSignals(False)
        self._sketch_preview.clear()

    def expand_instance(self, name: str) -> bool:
        """Open one instance row. False when it is not in the tree."""
        item = self._item_for_instance(name)
        if item is None:
            return False
        item.setExpanded(True)
        return True

    def collapse_instance(self, name: str) -> bool:
        """Close one instance row. False when it is not in the tree.

        If the current item is a child of that instance, promote to the
        parent so the selection stays visible after the children hide.
        """
        item = self._item_for_instance(name)
        if item is None:
            return False
        if self._instance_item(self._tree.currentItem()) is item:
            self._tree.blockSignals(True)
            self._tree.setCurrentItem(item)
            self._tree.blockSignals(False)
        item.setExpanded(False)
        return True

    def expand_all_instances(self) -> int:
        """Expand every instance row. Returns how many were not already open."""
        n = 0
        for item, _inst in self._instance_items():
            if not item.isExpanded():
                item.setExpanded(True)
                n += 1
        return n

    def collapse_all_instances(self) -> int:
        """Collapse every instance row. Returns how many were open.

        If the current item is a child, promote to its instance so the
        selection stays visible after the children hide.
        """
        current = self._tree.currentItem()
        parent = self._instance_item(current)
        if parent is not None and current is not parent:
            self._tree.blockSignals(True)
            self._tree.setCurrentItem(parent)
            self._tree.blockSignals(False)
        n = 0
        for item, _inst in self._instance_items():
            if item.isExpanded():
                item.setExpanded(False)
                n += 1
        return n

    def _instance_items(self):
        for i in range(self._tree.topLevelItemCount()):
            item = self._tree.topLevelItem(i)
            inst = item.data(0, Qt.ItemDataRole.UserRole)
            if inst is not None and hasattr(inst, 'name'):
                yield item, inst

    def _item_for_instance(self, name: str):
        if not name:
            return None
        for item, inst in self._instance_items():
            if inst.name == name:
                return item
        return None

    def _instance_item(self, item):
        """Walk from a child row to its instance row, or None."""
        if item is None:
            return None
        while item.parent() is not None:
            item = item.parent()
        inst = item.data(0, Qt.ItemDataRole.UserRole)
        return item if inst is not None and hasattr(inst, 'name') else None

    def eventFilter(self, watched, event):
        if watched is self._tree and event.type() == QEvent.Type.KeyPress:
            if self._on_tree_key(event):
                return True
        return super().eventFilter(watched, event)

    def _on_tree_key(self, event) -> bool:
        """Tree-local keys. True when consumed.

        ``*`` expands every instance; ``-`` collapses every instance.
        Left / Right stay with QTreeWidget so a single row still
        opens and closes the way a tree always has.
        """
        key = event.key()
        if key == Qt.Key.Key_Asterisk:
            self.expand_all_instances()
            return True
        if key == Qt.Key.Key_Minus:
            self.collapse_all_instances()
            return True
        return False

    def _paint_mate_row(self, row, color: str, *, selected: bool) -> None:
        row._residual_color = color
        background = _OVERLAY if selected else 'transparent'
        row.setStyleSheet(
            f"color: {color}; "
            f"font-family: 'JetBrains Mono', monospace; "
            f"font-size: 10px; background: {background};"
        )

    def _clear_mate_rows(self) -> None:
        for row in self._mate_rows:
            self._mate_inner.removeWidget(row)
            row.deleteLater()
        self._mate_rows.clear()

    # ── Tree selection ────────────────────────────────────────────────────────

    def _on_tree_selection_changed(self, current, previous) -> None:
        if current is None:
            return
        item = current
        while item.parent() is not None:
            item = item.parent()
        inst = item.data(0, Qt.ItemDataRole.UserRole)
        if is_subassembly(inst):
            self.instance_selected.emit(inst)
            return
        if not hasattr(inst, 'part'):
            return
        self._show_instance_sketch(inst)
        self.instance_selected.emit(inst)

    # ── Context menu ──────────────────────────────────────────────────────────

    def instance_at(self, pos) -> 'Optional[PartInstance]':
        """The PartInstance under a viewport position, or None.

        Child rows (source file, transform, feature count) belong to
        their instance, so a right click on any of them targets the same
        instance as a click on the name.
        """
        item = self._tree.itemAt(pos)
        if item is None:
            return None
        while item.parent() is not None:
            item = item.parent()
        inst = item.data(0, Qt.ItemDataRole.UserRole)
        if inst is None:
            return None
        if hasattr(inst, 'part') or is_subassembly(inst):
            return inst
        return None

    def menu_entries_at(self, pos) -> list:
        """Instance rows or the empty-space insert rows. No ``QMenu``."""
        inst = self.instance_at(pos)
        isolating = self.visibility_session.isolating
        if inst is not None:
            return context_menu_entries(inst, isolating=isolating)
        return empty_space_entries(
            insert_enabled=self._insert_enabled,
            insert_reason=self._insert_reason,
            new_part_enabled=self._new_part_enabled,
            new_part_reason=self._new_part_reason,
            isolating=isolating,
        )

    def _on_context_menu(self, pos) -> None:
        inst = self.instance_at(pos)
        entries = self.menu_entries_at(pos)
        if not entries:
            return

        menu = QMenu(self)
        # 11 px at the shipped 13 px chrome; larger chrome (12 pt / 14 pt
        # official typography) scales the rows with it.
        chrome = self.fontInfo().pixelSize()
        px = max(_MENU_PX, round(chrome * _MENU_PX / _CHROME_PX))
        menu.setStyleSheet(f"""
            QMenu {{ background: {_SURFACE}; color: {_TEXT};
                     border: 1px solid {_OVERLAY}; font-size: {px}px; }}
            QMenu::item:selected {{ background: {_OVERLAY}; }}
            QMenu::item:disabled {{ color: {_SUBTEXT}; }}
        """)
        actions = {}
        for entry in entries:
            action = menu.addAction(entry.label)
            action.setEnabled(entry.enabled)
            # Row tooltips quote the instance name or its file (Move
            # Part<b>1& with the triad); a rich-looking one is escaped so
            # the name shows as typed. Plain sentences stay as they are.
            tip = entry.tooltip or ''
            action.setToolTip(
                plain_tooltip(tip) if Qt.mightBeRichText(tip) else tip)
            icon_key = getattr(entry, 'icon', '')
            if icon_key:
                try:
                    from kenforma.ui.primary_icons import icon_for
                    action.setIcon(icon_for(icon_key))
                except (ImportError, RuntimeError, TypeError):
                    pass
            if entry.checkable:
                action.setCheckable(True)
                action.setChecked(entry.checked)
            actions[action] = entry.key

        chosen = menu.exec(self._tree.viewport().mapToGlobal(pos))
        if chosen is None:
            return
        self.trigger_action(actions.get(chosen), inst)

    def trigger_action(self, key: 'Optional[str]', inst) -> None:
        """Run one context-menu action by key.

        Separate from the menu so the behaviour can be driven directly —
        by a test, or later by a keyboard shortcut — without synthesising
        a right click.
        """
        if key is None:
            return
        if key == ACTION_INSERT_PART:
            self.insert_part_requested.emit()
            return
        if key == ACTION_NEW_PART:
            self.insert_new_part_requested.emit()
            return
        if key == ACTION_EXIT_ISOLATE:
            self.visibility_session.exit_isolate()
            self._refresh_all_instance_rows()
            self.visibility_changed.emit()
            self.status_message.emit(exit_isolate_message())
            return
        if inst is None:
            return
        if key == ACTION_HIDE:
            toggle_hide(inst)
            self._refresh_instance_row(inst)
            self.visibility_changed.emit()
            self.status_message.emit(hide_message(inst))
            return
        if key == ACTION_ISOLATE:
            from kenforma.ui.assembly_actions import collect_isolate_targets
            instances = collect_isolate_targets(self._assembly, inst)
            self.visibility_session.isolate(inst, instances)
            self._refresh_all_instance_rows()
            self.visibility_changed.emit()
            self.status_message.emit(isolate_message(inst))
            return
        if key == ACTION_TOGGLE_TRANSPARENCY:
            alpha = toggle_transparency(inst)
            self._refresh_instance_row(inst)
            self.transparency_changed.emit(inst, alpha)
            self.status_message.emit(transparency_message(inst))
        elif key == ACTION_FLEXIBLE:
            self.subassembly_flexible_requested.emit(
                str(getattr(inst, 'name', '') or ''))
        elif key == ACTION_MOVE:
            self.move_requested.emit(inst)
        elif key == ACTION_OPEN:
            path = instance_source_path(inst)
            if path is None:
                self.status_message.emit(open_message(inst))
                return
            self.status_message.emit(open_message(inst))
            self.open_instance_requested.emit(path)

    def _refresh_instance_row(self, inst) -> None:
        """Redraw the tree so a transparency or hide change is visible in it.

        Walks top-level and nested child rows; safely no-ops if ``inst`` has
        no row in the tree (e.g. a nested subassembly leaf toggled from the 3D
        viewport).
        """
        stack = [
            self._tree.topLevelItem(i)
            for i in range(self._tree.topLevelItemCount())
        ]
        while stack:
            item = stack.pop()
            if item is None:
                continue
            if item.data(0, Qt.ItemDataRole.UserRole) is inst:
                self._decorate_instance_item(item, inst)
                return
            for c in range(item.childCount()):
                stack.append(item.child(c))

    def _refresh_all_instance_rows(self) -> None:
        """Repaint every instance row after isolate / exit-isolate."""
        for i in range(self._tree.topLevelItemCount()):
            item = self._tree.topLevelItem(i)
            inst = item.data(0, Qt.ItemDataRole.UserRole)
            if inst is not None:
                self._decorate_instance_item(item, inst)

    def _decorate_instance_item(self, item, inst) -> None:
        """Name, plus transparency and clash marks when they apply.

        A clash mark is peach and names the other instance(s). It is
        only painted when the window handed a :class:`ClashReport` in
        — this widget does not call ``Assembly.clashes()`` itself, so
        a tree opened without a report stays the tree it was.
        """
        from kenforma.ui.assembly_actions import alpha_of, is_transparent
        others = partners(self._clash_report, inst.name)
        clashing = bool(others)
        hidden = is_hidden(inst)
        bits = [inst.name]
        if hidden:
            bits.append('◌ hidden')
        elif self.visibility_session.isolating:
            bits.append('◆ isolated')
        if is_subassembly(inst) and is_flexible(inst):
            bits.append('flexible')
        if is_transparent(inst):
            bits.append(f'◍ {alpha_of(inst):.2g}')
        if clashing:
            bits.append('✕ clash')
        item.setText(0, '   '.join(bits))
        tips = []
        if hidden:
            tips.append('Hidden — right click to show')
        elif self.visibility_session.isolating:
            tips.append('Isolated — right click Exit Isolate to restore the rest')
        if is_transparent(inst):
            tips.append(f'Transparent (alpha {alpha_of(inst):.2g}) — '
                        f'right click to make opaque')
        if others:
            tips.append('Interferes with ' + ', '.join(others))
        elif clashing:
            tips.append('Volume overlap with another instance')
        item.setToolTip(0, plain_tooltip(' · '.join(tips)))
        if clashing:
            item.setForeground(0, QBrush(QColor(_PEACH)))
        elif hidden or is_transparent(inst):
            item.setForeground(0, QBrush(QColor(_SUBTEXT)))
        else:
            item.setForeground(0, QBrush(QColor(_BLUE)))

    def _show_instance_sketch(self, inst: 'PartInstance') -> None:
        if inst.part is None:
            self._sketch_preview.clear()
            return
        sketches = [
            (f.name, f.params['sketch'])
            for f in inst.part.features
            if f.kind == 'sketch' and 'sketch' in f.params
        ]
        if not sketches:
            self._sketch_preview.clear()
            return
        name, sk = sketches[-1]
        self._sketch_preview.load_sketch(sk, name=f'{inst.name} / {name}')
