"""
kenforma.ui.explode_panel
=========================
ExplodePanel — dockable list of an assembly's named explode views.

The kernel already authors and applies views
(``assembly.explode_views``, ``apply_explode``, ``clear_explode``,
``auto_explode``). This dock lists those names, applies one, clears
it, and tweens the overlay. Auto Explode… is the one write: it
inserts ``asm.auto_explode(...)`` after the last ``explode_view`` /
mate line, then applies the new view. Apply / collapse / animate
still do not write the file.

The list, the tween, and ``auto_explode_source_line`` live in this
module as a Qt-free model so tests can pin t=0 / 0.5 / 1, the
authored call, and reduce-motion without a widget.

Layout
------
┌──────────────────────────────────────────┐
│ Exploded Views  ·  2 views               │
├──────────────────────────────────────────┤
│ service                          (bold)  │
│ spread                                   │
├──────────────────────────────────────────┤
│ [Collapse]  [▶ Animate] [Auto Explode…]  │
│  Name [auto]  Mode [Radial]  Dist [50 mm]│
└──────────────────────────────────────────┘

An assembly with no views shows the pinned empty sentence. A part
document disables the dock with the pinned tooltip.

Interactions
------------
- Click a row → apply that view (one ChromeUndoStack step).
- Collapse → clear the overlay (one ChromeUndoStack step).
- ▶ Animate → tween t from 0 to 1 over about 1 s (~60 Hz). A view
  that is already applied (a row click applies it) replays from
  collapsed; Collapse is the only way back. Reduce-motion jumps to
  the end.
- Auto Explode… → inline name / mode / distance; one chrome step
  writes the call, lists the row, and applies it. Undo removes the
  line and restores the previous overlay.

Signals
-------
applied(str)         A named view is now the active overlay.
cleared()            The overlay was dropped.
status_message(str)  Informational text for the status bar.
"""

from __future__ import annotations

import ast
import logging
import math
from typing import Callable, Optional

import numpy as np
import pint

from kenforma.assembly.explode import (
    _apply_explode_fraction,
    _clear_explode_tween,
    apply_explode,
    clear_explode,
    compute_explode_offsets,
)
from kenforma.ui._numeric_text import decimal_comma_hint, normalize_numeric_text
from kenforma.ui.dimension_drag import format_magnitude
from kenforma.units import cm, inch, meter, mm

try:
    from PyQt6.QtWidgets import (
        QWidget, QVBoxLayout, QHBoxLayout, QLabel, QTreeWidget,
        QTreeWidgetItem, QHeaderView, QPushButton, QLineEdit,
        QComboBox, QFormLayout,
    )
    from PyQt6.QtCore import Qt, QEvent, QTimer, pyqtSignal
    from PyQt6.QtGui import QColor, QFont, QFontDatabase, QPalette
    _QT = True
except ImportError:                                # pragma: no cover
    _QT = False


PANEL_TITLE = 'Exploded Views'
EMPTY_VIEWS = 'No explode views in this assembly'
PART_ONLY_TOOLTIP = 'Exploded Views are available on assemblies only.'
COLLAPSE_LABEL = 'Collapse'
ANIMATE_LABEL = '▶ Animate'
AUTO_EXPLODE_LABEL = 'Auto Explode…'
MODE_RADIAL_LABEL = 'Radial'
MODE_ABOUT_AXIS_LABEL = 'About axis'
ACTIVE_MARK = '✓'
STATUS_APPLY = 'Exploded view: {name}.'
STATUS_CLEAR = 'Exploded view cleared.'
STATUS_REFUSE = 'Exploded Views: {detail}'
_WRITE_REFUSE_DETAIL = 'Could not write auto explode into the file.'
_RESTORE_FAILED_DETAIL = 'Could not restore the previous exploded state.'
REFUSE_EMPTY_NAME = 'Explode view name is empty.'
REFUSE_ROW_NO_NAME = 'Explode view row has no name.'
REFUSE_TICK_NO_TARGET = 'Explode animation tick with no target.'
REFUSE_DISTANCE = 'Explode step distance must be a positive finite length.'
REFUSE_DUPLICATE = 'Explode view {name!r} already exists.'
DEFAULT_AUTO_NAME = 'auto'
DEFAULT_AUTO_DISTANCE = 50.0
DEFAULT_AUTO_UNIT = 'mm'
LENGTH_UNITS = ('mm', 'inch', 'cm', 'm')
_UNIT_Q = {'mm': mm, 'inch': inch, 'in': inch, 'cm': cm, 'm': meter}
ANIMATE_S = 1.0
ANIMATE_INTERVAL_MS = 16
CHROME_KIND = 'explode'
_EXPLODE_ATTRS = frozenset({'explode_view', 'auto_explode'})

_LOG = logging.getLogger('kenforma.ui.explode_panel')


def explode_view_rows(assembly) -> tuple[str, ...]:
    """Named explode views in authored order.

    ``Assembly.explode_views`` is a property that returns the list.
    A stand-in may expose the same name as a zero-argument method.
    """
    if assembly is None:
        return ()
    raw = getattr(assembly, 'explode_views', ())
    views = raw() if callable(raw) else raw
    names: list[str] = []
    for view in views or ():
        name = getattr(view, 'name', None)
        if isinstance(name, str) and name:
            names.append(name)
        elif isinstance(view, str) and view:
            names.append(view)
    return tuple(names)


def explode_active_name(assembly) -> Optional[str]:
    """The applied view name, or ``None`` when collapsed."""
    if assembly is None:
        return None
    name = getattr(assembly, 'active_explode', None)
    return name if isinstance(name, str) and name else None


def explode_header_text(n: int) -> str:
    """Dock header. One view is singular; every other count is plural."""
    return f'{PANEL_TITLE}  ·  {n} view{"s" if n != 1 else ""}'


def explode_tween_t(*, reduce_motion: bool, t: float = 0.0) -> float:
    """Next tween fraction. Reduce-motion jumps straight to t=1."""
    if reduce_motion:
        return 1.0
    if not math.isfinite(t) or t < 0.0 or t > 1.0:
        raise ValueError('Explode tween t must be in [0, 1].')
    return float(t)


def tween_offsets(assembly, view, t: float) -> dict[str, np.ndarray]:
    """Scale ``compute_explode_offsets`` linearly by ``t`` ∈ [0, 1].

    t=0 is a zero vector for every instance the full view moves.
    t=1 is a copy of the full offsets. t=0.5 is half.
    """
    if not math.isfinite(t) or t < 0.0 or t > 1.0:
        raise ValueError('Explode tween t must be in [0, 1].')
    full = compute_explode_offsets(assembly, view)
    if t == 0.0:
        return {
            name: np.zeros(3, dtype=np.float64) for name in full
        }
    if t == 1.0:
        return {
            name: np.array(vec, dtype=np.float64, copy=True)
            for name, vec in full.items()
        }
    scale = float(t)
    return {
        name: np.asarray(vec, dtype=np.float64) * scale
        for name, vec in full.items()
    }


def next_auto_explode_name(taken) -> str:
    """First free of ``auto``, ``auto_2``, … from already-authored names."""
    names = {str(name) for name in (taken or ()) if name}
    if DEFAULT_AUTO_NAME not in names:
        return DEFAULT_AUTO_NAME
    n = 2
    while f'{DEFAULT_AUTO_NAME}_{n}' in names:
        n += 1
    return f'{DEFAULT_AUTO_NAME}_{n}'


def auto_explode_source_line(
    host: str = 'asm',
    name: str = DEFAULT_AUTO_NAME,
    *,
    mode: str = 'radial',
    distance: str = '50.0 * mm',
    axis: Optional[str] = None,
) -> str:
    """One ``host.auto_explode(...)`` call. No Qt."""
    parts = [
        f'name={name!r}',
        f'mode={mode!r}',
        f'distance={distance}',
    ]
    if axis is not None:
        parts.append(f'axis={axis}')
    return f'{host}.auto_explode({", ".join(parts)})'


def axis_bearing_mate_names(assembly) -> tuple[str, ...]:
    """Aligned / concentric mates that carry an axis, in authored order."""
    from kenforma.assembly import AxisRef, MateType

    axis_kinds = {MateType.ALIGNED, MateType.CONCENTRIC}
    names: list[str] = []
    for mate in getattr(assembly, 'mates', ()) or ():
        if getattr(mate, 'kind', None) not in axis_kinds:
            continue
        label = getattr(mate, 'name', None)
        if not isinstance(label, str) or not label:
            continue
        for entity in (
                getattr(mate, 'entity_a', None),
                getattr(mate, 'entity_b', None)):
            if isinstance(entity, AxisRef):
                names.append(label)
                break
    return tuple(names)


def insert_auto_explode_line(source: str, call: str) -> str:
    """Insert ``call`` after the last ``explode_view`` / mate statement."""
    if not isinstance(source, str):
        source = ''
    if not source:
        return call if call.endswith('\n') else f'{call}\n'
    try:
        tree = ast.parse(source)
    except SyntaxError:
        tree = None
    after = _last_explode_or_mate_line(tree) if tree is not None else 0
    lines = source.split('\n')
    if after <= 0:
        after = len(lines)
        while after > 0 and not lines[after - 1].strip():
            after -= 1
    new = [call]
    if after > 0 and after <= len(lines) and lines[after - 1].strip():
        new = [''] + new
    out = lines[:after] + new + lines[after:]
    text = '\n'.join(out)
    if source.endswith('\n') and not text.endswith('\n'):
        text += '\n'
    return text


def _last_explode_or_mate_line(tree) -> int:
    last = 0
    for node in getattr(tree, 'body', ()) or ():
        if _stmt_is_explode_or_mate(node):
            last = max(last, int(node.end_lineno or node.lineno or 0))
    return last


def _stmt_is_explode_or_mate(node) -> bool:
    for child in ast.walk(node):
        if not isinstance(child, ast.Call):
            continue
        func = child.func
        if not isinstance(func, ast.Attribute):
            continue
        attr = func.attr
        if attr in _EXPLODE_ATTRS or attr.startswith('mate_'):
            return True
    return False


def _assembly_host_name(source: str) -> str:
    from kenforma.ui.mate_emit import _assembly_name
    from kenforma.ui.sketch_emit import _parse

    tree = _parse(source or '')
    if isinstance(tree, ast.AST):
        host = _assembly_name(tree)
        if isinstance(host, str) and host:
            return host
    return 'asm'


def _distance_text(magnitude: float, unit: str) -> str:
    return f'{format_magnitude(float(magnitude))} * {unit}'


def _format_axis_expr(vec) -> Optional[str]:
    arr = np.asarray(vec, dtype=float).reshape(3)
    mag = float(np.linalg.norm(arr))
    if mag < 1e-12:
        return None
    arr = arr / mag
    named = {
        '+X': (1.0, 0.0, 0.0),
        '-X': (-1.0, 0.0, 0.0),
        '+Y': (0.0, 1.0, 0.0),
        '-Y': (0.0, -1.0, 0.0),
        '+Z': (0.0, 0.0, 1.0),
        '-Z': (0.0, 0.0, -1.0),
    }
    for token, ref in named.items():
        if float(np.linalg.norm(arr - np.asarray(ref, dtype=float))) < 1e-9:
            return repr(token)
    x, y, z = (float(v) for v in arr)
    return f'({x:.6g}, {y:.6g}, {z:.6g})'


def mate_axis_vector(assembly, name: str):
    """World unit direction of an axis-bearing mate, or ``None``."""
    from kenforma.assembly import AxisRef, MateType

    axis_kinds = {MateType.ALIGNED, MateType.CONCENTRIC}
    for mate in getattr(assembly, 'mates', ()) or ():
        if getattr(mate, 'name', None) != name:
            continue
        if getattr(mate, 'kind', None) not in axis_kinds:
            continue
        for entity in (
                getattr(mate, 'entity_a', None),
                getattr(mate, 'entity_b', None)):
            if not isinstance(entity, AxisRef):
                continue
            vec = np.asarray(entity.direction_world, dtype=float).reshape(3)
            mag = float(np.linalg.norm(vec))
            if mag >= 1e-12:
                return vec / mag
    return None


def _distance_quantity(distance, unit: str):
    if isinstance(distance, pint.Quantity):
        return distance
    qty_unit = _UNIT_Q.get(unit, mm)
    return float(distance) * qty_unit


def _distance_si(distance) -> float:
    if isinstance(distance, pint.Quantity):
        return float(distance.to(meter).magnitude)
    return float(distance)


def _snapshot_instance_transforms(assembly) -> dict:
    """Copy each instance's solved 4×4 so a failed Auto Explode can restore it."""
    snaps: dict = {}
    if assembly is None:
        return snaps
    for inst in getattr(assembly, 'instances', ()) or ():
        name = getattr(inst, 'name', None)
        transform = getattr(inst, 'transform', None)
        if isinstance(name, str) and name and transform is not None:
            snaps[name] = np.array(transform, dtype=float, copy=True)
    return snaps


def _restore_instance_transforms(assembly, snaps: dict) -> None:
    if assembly is None or not snaps:
        return
    for inst in getattr(assembly, 'instances', ()) or ():
        name = getattr(inst, 'name', None)
        transform = getattr(inst, 'transform', None)
        saved = snaps.get(name) if isinstance(name, str) else None
        if saved is not None and transform is not None:
            transform[:] = saved


def _refuse_caption(exc: Exception) -> str:
    """Refuse text for the caption. Do not double-prefix STATUS_REFUSE."""
    text = str(exc)
    prefix = STATUS_REFUSE.split('{', 1)[0]
    if prefix and text.startswith(prefix):
        return text
    return STATUS_REFUSE.format(detail=text)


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
    }


class ExplodePanel(QWidget if _QT else object):
    """Dockable list of named explode views on the live assembly."""

    if _QT:
        applied = pyqtSignal(str)
        cleared = pyqtSignal()
        status_message = pyqtSignal(str)

    def __init__(self, parent=None):
        if not _QT:                                # pragma: no cover
            raise ImportError('PyQt6 required')
        super().__init__(parent)
        self._assembly = None
        self._chrome = None
        self._source_get: Optional[Callable[[], str]] = None
        self._apply_edit: Optional[Callable] = None
        self._part_only = False
        self._rebuilding = False
        self._auto_open = False
        self._anim_timer: Optional[QTimer] = None
        self._anim_name: Optional[str] = None
        self._anim_collapsing = False
        self._anim_started = 0.0
        self._anim_duration = ANIMATE_S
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
        self._header.setObjectName('explodeHeader')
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

        self._caption = QLabel('')
        self._caption.setObjectName('explodeCaption')
        self._caption.setWordWrap(True)
        self._caption.setStyleSheet(f"""
            QLabel {{
                background: {c['surface']};
                color: {c['error']};
                font-family: 'JetBrains Mono', monospace;
                font-size: 10px;
                padding: 4px 8px;
                border-bottom: 1px solid {c['overlay']};
            }}
        """)
        self._caption.hide()
        root.addWidget(self._caption)

        self._tree = QTreeWidget()
        self._tree.setObjectName('explodeTree')
        self._tree.setHeaderLabels(['View'])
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
        self._tree.itemClicked.connect(self._on_item_clicked)
        root.addWidget(self._tree, 1)

        bar = QHBoxLayout()
        bar.setContentsMargins(8, 6, 8, 8)
        bar.setSpacing(6)
        btn_style = f"""
            QPushButton {{
                background: {c['mantle']};
                color: {c['text']};
                font-family: 'JetBrains Mono', monospace;
                font-size: 11px;
                border: 1px solid {c['overlay']};
                padding: 4px 10px;
            }}
            QPushButton:hover {{
                background: {c['overlay']};
                color: {c['accent']};
            }}
            QPushButton:disabled {{
                color: {c['subtext']};
            }}
        """
        self._collapse_btn = QPushButton(COLLAPSE_LABEL)
        self._collapse_btn.setObjectName('explodeCollapse')
        self._collapse_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._collapse_btn.setStyleSheet(btn_style)
        self._collapse_btn.clicked.connect(self._on_collapse_clicked)
        bar.addWidget(self._collapse_btn)

        self._animate_btn = QPushButton(ANIMATE_LABEL)
        self._animate_btn.setObjectName('explodeAnimate')
        self._animate_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._animate_btn.setStyleSheet(btn_style)
        self._animate_btn.clicked.connect(self._on_animate_clicked)
        bar.addWidget(self._animate_btn)

        self._auto_btn = QPushButton(AUTO_EXPLODE_LABEL)
        self._auto_btn.setObjectName('explodeAuto')
        self._auto_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._auto_btn.setStyleSheet(btn_style)
        self._auto_btn.clicked.connect(self._on_auto_clicked)
        bar.addWidget(self._auto_btn)
        bar.addStretch(1)
        root.addLayout(bar)

        field_style = f"""
            QLineEdit, QComboBox {{
                background: {c['mantle']};
                color: {c['text']};
                font-family: 'JetBrains Mono', monospace;
                font-size: 11px;
                border: 1px solid {c['overlay']};
                padding: 4px 8px;
            }}
            QComboBox QAbstractItemView {{
                background: {c['surface']};
                color: {c['text']};
            }}
        """
        label_style = f"""
            QLabel {{
                color: {c['subtext']};
                font-family: 'JetBrains Mono', monospace;
                font-size: 10px;
            }}
        """
        self._auto_form = QWidget()
        self._auto_form.setObjectName('explodeAutoForm')
        form = QFormLayout(self._auto_form)
        form.setContentsMargins(8, 0, 8, 8)
        form.setSpacing(4)
        self._auto_name = QLineEdit()
        self._auto_name.setObjectName('explodeAutoName')
        self._auto_name.setPlaceholderText('Name')
        self._auto_name.setStyleSheet(field_style)
        self._auto_name.returnPressed.connect(self._on_auto_commit)
        self._auto_name.installEventFilter(self)
        form.addRow(self._form_label('Name', label_style), self._auto_name)

        self._auto_mode = QComboBox()
        self._auto_mode.setObjectName('explodeAutoMode')
        self._auto_mode.setStyleSheet(field_style)
        self._auto_mode.addItem(MODE_RADIAL_LABEL, 'radial')
        self._auto_mode.addItem(MODE_ABOUT_AXIS_LABEL, 'mate_axis')
        self._auto_mode.currentIndexChanged.connect(self._on_auto_mode_changed)
        self._auto_mode.installEventFilter(self)
        form.addRow(self._form_label('Mode', label_style), self._auto_mode)

        self._auto_axis = QComboBox()
        self._auto_axis.setObjectName('explodeAutoAxis')
        self._auto_axis.setStyleSheet(field_style)
        self._auto_axis.installEventFilter(self)
        self._auto_axis_label = self._form_label('Axis', label_style)
        form.addRow(self._auto_axis_label, self._auto_axis)

        dist_row = QHBoxLayout()
        dist_row.setContentsMargins(0, 0, 0, 0)
        dist_row.setSpacing(4)
        self._auto_distance = QLineEdit()
        self._auto_distance.setObjectName('explodeAutoDistance')
        self._auto_distance.setPlaceholderText('Distance')
        self._auto_distance.setStyleSheet(field_style)
        self._auto_distance.returnPressed.connect(self._on_auto_commit)
        self._auto_distance.installEventFilter(self)
        dist_row.addWidget(self._auto_distance, 1)
        self._auto_unit = QComboBox()
        self._auto_unit.setObjectName('explodeAutoUnit')
        self._auto_unit.setStyleSheet(field_style)
        for unit in LENGTH_UNITS:
            self._auto_unit.addItem(unit, unit)
        self._auto_unit.installEventFilter(self)
        dist_row.addWidget(self._auto_unit)
        dist_host = QWidget()
        dist_host.setLayout(dist_row)
        form.addRow(self._form_label('Distance', label_style), dist_host)
        self._auto_form.hide()
        root.addWidget(self._auto_form)

    # ── Public API ────────────────────────────────────────────────────────────

    @property
    def assembly(self):
        return self._assembly

    @property
    def part_only(self) -> bool:
        return self._part_only

    def bind_chrome(self, chrome) -> None:
        """``ChromeUndoStack`` (or a stand-in with ``push``)."""
        self._chrome = chrome

    def bind_source(self, getter: Optional[Callable[[], str]]) -> None:
        """Optional ``() -> str`` so tests can pin source identity."""
        self._source_get = getter

    def bind_apply(self, apply_edit: Optional[Callable]) -> None:
        """``(SourceEdit) -> bool``: write the auto-explode call into the file."""
        self._apply_edit = apply_edit

    def source_text(self) -> str:
        if self._source_get is None:
            return ''
        return self._source_get()

    @staticmethod
    def _form_label(text: str, style: str):
        label = QLabel(text)
        label.setStyleSheet(style)
        return label

    def load(self, assembly) -> None:
        """List ``assembly``'s explode views. ``None`` clears."""
        self._stop_animation()
        self._cancel_auto_ui()
        self._part_only = False
        self.setToolTip('')
        self.setEnabled(True)
        self._assembly = assembly
        self._rebuild()

    def load_part(self, _part) -> None:
        """Part document: disable with the pinned tooltip."""
        self._stop_animation()
        self._cancel_auto_ui()
        self._part_only = True
        self._assembly = None
        self.setToolTip(PART_ONLY_TOOLTIP)
        self.setEnabled(False)
        self._tree.clear()
        self._header.setText(PANEL_TITLE)
        self._show_caption(PART_ONLY_TOOLTIP)

    def clear(self) -> None:
        self._stop_animation()
        self._cancel_auto_ui()
        self._part_only = False
        self._assembly = None
        self.setToolTip('')
        self.setEnabled(True)
        self._tree.clear()
        self._header.setText(PANEL_TITLE)
        self._hide_caption()
        self._sync_buttons()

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

    def is_row_bold(self, name: str) -> bool:
        item = self.row_item(name)
        if item is None:
            return False
        return bool(item.font(0).bold())

    def apply_named_view(self, name: str, *, record: bool = True) -> None:
        """Apply ``name``. One chrome undo step when ``record``."""
        self._stop_animation()
        if self._part_only or self._assembly is None:
            raise RuntimeError(PART_ONLY_TOOLTIP)
        if not isinstance(name, str) or not name:
            raise ValueError(REFUSE_EMPTY_NAME)
        previous = explode_active_name(self._assembly)
        apply_explode(self._assembly, name)
        if record and previous != name:
            self._push_chrome(previous, name)
        self._rebuild()
        self.applied.emit(name)
        self.status_message.emit(STATUS_APPLY.format(name=name))

    def collapse(self, *, record: bool = True) -> None:
        """Clear the overlay. One chrome undo step when ``record``."""
        self._stop_animation()
        if self._part_only or self._assembly is None:
            raise RuntimeError(PART_ONLY_TOOLTIP)
        previous = explode_active_name(self._assembly)
        if previous is None:
            self._rebuild()
            return
        clear_explode(self._assembly)
        if record:
            self._push_chrome(previous, None)
        self._rebuild()
        self.cleared.emit()
        self.status_message.emit(STATUS_CLEAR)

    def animate(self, name: Optional[str] = None, *,
                duration_s: float = ANIMATE_S) -> None:
        """Tween collapsed → exploded. An active ``name`` replays from 0.

        A row click applies its view, so Animate after a click must not
        collapse it (#3736, #3731 MED). Collapse is the only way back.
        """
        if self._part_only or self._assembly is None:
            raise RuntimeError(PART_ONLY_TOOLTIP)
        if not math.isfinite(duration_s) or duration_s < 0.0:
            raise ValueError(
                'Explode animation duration_s must be a finite '
                'non-negative number.')
        if name is not None and not isinstance(name, str):
            name = None
        target = name or self._selected_name() or explode_active_name(
            self._assembly)
        if not target:
            rows = explode_view_rows(self._assembly)
            if not rows:
                self._show_caption(EMPTY_VIEWS)
                return
            target = rows[0]
        collapsing = False
        from kenforma.ui.sketch_normal_to import reduce_motion_requested
        jump = (
            explode_tween_t(reduce_motion=reduce_motion_requested(
                self.window())) == 1.0
            or duration_s == 0.0
        )
        if jump:
            self._finish_animate(target, collapsing=collapsing)
            return
        self._start_animation(target, collapsing=collapsing,
                              duration_s=duration_s)

    def begin_auto_explode(self) -> None:
        """Show the inline Auto Explode… form. Does not write source."""
        if self._part_only or self._assembly is None or self._auto_open:
            return
        self._auto_open = True
        self._hide_caption()
        self._auto_btn.hide()
        self._auto_name.setText(next_auto_explode_name(
            explode_view_rows(self._assembly)))
        self._auto_mode.setCurrentIndex(0)
        self._auto_distance.setText(format_magnitude(DEFAULT_AUTO_DISTANCE))
        unit_index = self._auto_unit.findData(DEFAULT_AUTO_UNIT)
        self._auto_unit.setCurrentIndex(max(0, unit_index))
        self._fill_auto_axis()
        self._sync_auto_axis_visible()
        self._auto_form.show()
        self._auto_name.setFocus()
        self._auto_name.selectAll()

    def commit_auto_explode(self) -> bool:
        """Read the inline form and apply. Refusals stay in the caption."""
        if not self._auto_open or self._part_only or self._assembly is None:
            return False
        name = (self._auto_name.text() or '').strip()
        mode = self._auto_mode.currentData()
        if not isinstance(mode, str) or not mode:
            mode = 'radial'
        axis = None
        if mode == 'mate_axis':
            axis = self._auto_axis.currentData()
            if not isinstance(axis, str) or not axis:
                axis = self._auto_axis.currentText() or None
        unit = self._auto_unit.currentData()
        if not isinstance(unit, str) or not unit:
            unit = DEFAULT_AUTO_UNIT
        original = self._auto_distance.text()
        raw = normalize_numeric_text(original)
        try:
            magnitude = float(raw)
        except (TypeError, ValueError):
            hint = decimal_comma_hint(original)
            message = hint if hint is not None else REFUSE_DISTANCE
            self._show_caption(message)
            raise ValueError(message)
        try:
            self.apply_auto_explode(
                name, mode=mode, distance=magnitude, unit=unit, axis=axis)
        except ValueError as exc:
            self._show_caption(str(exc))
            raise
        self._cancel_auto_ui()
        self._hide_caption()
        return True

    def cancel_auto_explode(self) -> None:
        """Esc: drop the inline form. The bound source is untouched."""
        self._cancel_auto_ui()
        self._hide_caption()

    def apply_auto_explode(
        self,
        name: Optional[str] = None,
        *,
        mode: str = 'radial',
        distance=None,
        unit: str = DEFAULT_AUTO_UNIT,
        axis=None,
        record: bool = True,
    ) -> None:
        """Author ``auto_explode``, write the call, apply. One chrome step."""
        self._stop_animation()
        if self._part_only or self._assembly is None:
            raise RuntimeError(PART_ONLY_TOOLTIP)
        if name is None:
            name = next_auto_explode_name(explode_view_rows(self._assembly))
        if not isinstance(name, str) or not name:
            self._raise_auto_value_error(REFUSE_EMPTY_NAME)
        if name in explode_view_rows(self._assembly):
            self._raise_auto_value_error(REFUSE_DUPLICATE.format(name=name))
        if mode not in ('radial', 'mate_axis'):
            mode = 'radial'
        if distance is None:
            distance = DEFAULT_AUTO_DISTANCE
            unit = unit or DEFAULT_AUTO_UNIT
        quantity = _distance_quantity(distance, unit)
        si = _distance_si(quantity)
        if not math.isfinite(si) or si <= 0.0:
            self._raise_auto_value_error(REFUSE_DISTANCE)
        axis_vec = None
        axis_expr = None
        if mode == 'mate_axis':
            if isinstance(axis, str) and axis:
                axis_vec = mate_axis_vector(self._assembly, axis)
            elif axis is not None and not isinstance(axis, str):
                axis_vec = axis
            if axis_vec is not None:
                axis_expr = _format_axis_expr(axis_vec)
        previous_source = self.source_text()
        previous_view = explode_active_name(self._assembly)
        previous_poses = _snapshot_instance_transforms(self._assembly)
        new_source = None
        try:
            getattr(self._assembly, 'auto_explode')(
                name, mode=mode, distance=quantity, axis=axis_vec)
            if previous_source:
                dist_unit = unit if unit in _UNIT_Q else DEFAULT_AUTO_UNIT
                try:
                    mag = float(quantity.to(_UNIT_Q[dist_unit]).magnitude)
                except (pint.DimensionalityError, KeyError, ValueError):
                    mag = float(quantity.to(mm).magnitude)
                    dist_unit = DEFAULT_AUTO_UNIT
                call = auto_explode_source_line(
                    _assembly_host_name(previous_source),
                    name,
                    mode=mode,
                    distance=_distance_text(mag, dist_unit),
                    axis=axis_expr,
                )
                new_source = insert_auto_explode_line(previous_source, call)
                if not self._write_source(
                        new_source, summary=STATUS_APPLY.format(name=name)):
                    raise RuntimeError(STATUS_REFUSE.format(
                        detail=_WRITE_REFUSE_DETAIL))
            apply_explode(self._assembly, name)
            self._rebuild()
            if record:
                self._push_auto_chrome(
                    previous_source=previous_source,
                    new_source=new_source,
                    previous_view=previous_view,
                    name=name,
                    mode=mode,
                    quantity=quantity,
                    axis_vec=axis_vec,
                )
            self.applied.emit(name)
            self.status_message.emit(STATUS_APPLY.format(name=name))
        except Exception as exc:
            self._rollback_auto_explode(
                name=name,
                previous_source=previous_source,
                previous_view=previous_view,
                previous_poses=previous_poses,
                primary=exc,
            )
            raise

    # ── Internals ─────────────────────────────────────────────────────────────

    def _push_chrome(self, previous: Optional[str],
                     applied: Optional[str]) -> None:
        chrome = self._chrome
        if chrome is None:
            return
        push = getattr(chrome, 'push', None)
        if not callable(push):
            raise TypeError('Explode chrome stack has no push().')
        push(
            CHROME_KIND,
            undo=lambda prev=previous: self._restore(prev),
            redo=lambda nxt=applied: self._restore(nxt),
        )

    def _push_auto_chrome(
        self,
        *,
        previous_source: str,
        new_source: Optional[str],
        previous_view: Optional[str],
        name: str,
        mode: str,
        quantity,
        axis_vec,
    ) -> None:
        chrome = self._chrome
        if chrome is None:
            return
        push = getattr(chrome, 'push', None)
        if not callable(push):
            raise TypeError('Explode chrome stack has no push().')
        push(
            CHROME_KIND,
            undo=lambda: self._undo_auto(
                previous_source, previous_view, name),
            redo=lambda: self._redo_auto(
                new_source, name, mode, quantity, axis_vec),
        )

    def _undo_auto(
        self,
        previous_source: str,
        previous_view: Optional[str],
        name: str,
    ) -> None:
        self._stop_animation()
        if previous_source:
            self._write_source(previous_source, summary=STATUS_CLEAR)
        self._drop_explode_view(name)
        self._restore(previous_view)

    def _redo_auto(
        self,
        new_source: Optional[str],
        name: str,
        mode: str,
        quantity,
        axis_vec,
    ) -> None:
        self._stop_animation()
        if self._assembly is None:
            raise RuntimeError(PART_ONLY_TOOLTIP)
        if new_source:
            self._write_source(
                new_source, summary=STATUS_APPLY.format(name=name))
        getattr(self._assembly, 'auto_explode')(
            name, mode=mode, distance=quantity, axis=axis_vec)
        apply_explode(self._assembly, name)
        self._rebuild()
        self.applied.emit(name)

    def _write_source(self, text: str, *, summary: str = '') -> bool:
        apply_edit = self._apply_edit
        if apply_edit is None:
            return True
        from kenforma.ui.sketch_emit import SourceEdit
        edit = SourceEdit(
            text=text,
            call_line=0,
            summary=summary,
            base=self.source_text(),
        )
        return bool(apply_edit(edit))

    def _drop_explode_view(self, name: str) -> None:
        views = getattr(self._assembly, '_explode_views', None)
        if isinstance(views, dict):
            views.pop(name, None)
        if explode_active_name(self._assembly) == name:
            clear_explode(self._assembly)

    def _rollback_auto_explode(
        self,
        *,
        name: str,
        previous_source: str,
        previous_view: Optional[str],
        previous_poses: dict,
        primary: Exception,
    ) -> None:
        """Best-effort undo of a failed Auto Explode author/write/apply.

        Restores source only when it actually changed, drops only the
        attempted view, puts back the previous overlay (or collapsed
        poses), and rebuilds row selection. A restore failure is
        reported through the refuse caption and raised with the
        original error as ``__cause__``; the caller must not treat
        that as success.
        """
        restore_error = None
        try:
            self._drop_explode_view(name)
        except Exception as exc:
            restore_error = restore_error or exc
        try:
            if previous_source and self.source_text() != previous_source:
                restored = self._write_source(
                    previous_source, summary=STATUS_CLEAR)
                if not restored and self.source_text() != previous_source:
                    raise RuntimeError(_RESTORE_FAILED_DETAIL)
        except Exception as exc:
            restore_error = restore_error or exc
        try:
            _restore_instance_transforms(self._assembly, previous_poses)
            if previous_view:
                apply_explode(self._assembly, previous_view)
            elif self._assembly is not None:
                clear_explode(self._assembly)
            self._rebuild()
        except Exception as exc:
            restore_error = restore_error or exc
            try:
                self._rebuild()
            except Exception:
                pass
        if restore_error is not None:
            refuse = STATUS_REFUSE.format(detail=_RESTORE_FAILED_DETAIL)
            self._show_caption(refuse)
            try:
                raise restore_error
            except Exception:
                # Re-raise so restore_error is __context__; from primary keeps the cause.
                raise RuntimeError(refuse) from primary
        if isinstance(primary, ValueError):
            self._show_caption(str(primary))
        else:
            self._show_caption(_refuse_caption(primary))

    def _restore(self, name: Optional[str]) -> None:
        self._stop_animation()
        if self._assembly is None:
            raise RuntimeError(PART_ONLY_TOOLTIP)
        if name:
            apply_explode(self._assembly, name)
        else:
            clear_explode(self._assembly)
        self._rebuild()

    def _selected_name(self) -> Optional[str]:
        item = self._tree.currentItem()
        if item is None:
            return None
        name = self._row_name(item)
        return name or None

    def _refuse(self, exc: BaseException) -> None:
        _LOG.exception('Exploded Views refused: %s', exc)
        self.status_message.emit(STATUS_REFUSE.format(detail=str(exc)))

    def _slot(self, fn) -> None:
        """Qt-boundary guard: log, snap, refuse — never raise into Qt."""
        try:
            fn()
        except Exception as exc:
            self._stop_animation()
            self._refuse(exc)

    def _on_collapse_clicked(self, _checked: bool = False) -> None:
        self._slot(self.collapse)

    def _on_animate_clicked(self, _checked: bool = False) -> None:
        # clicked(bool) must not become animate(name=...).
        self._slot(self.animate)

    def _on_auto_clicked(self, _checked: bool = False) -> None:
        self._slot(self.begin_auto_explode)

    def _on_auto_commit(self) -> None:
        self._slot(self.commit_auto_explode)

    def _on_auto_mode_changed(self, _index: int = 0) -> None:
        self._sync_auto_axis_visible()

    def _cancel_auto_ui(self) -> None:
        self._auto_open = False
        form = getattr(self, '_auto_form', None)
        if form is not None:
            form.hide()
        btn = getattr(self, '_auto_btn', None)
        if btn is not None:
            btn.show()

    def _fill_auto_axis(self) -> None:
        combo = getattr(self, '_auto_axis', None)
        if combo is None:
            return
        combo.clear()
        for name in axis_bearing_mate_names(self._assembly):
            combo.addItem(name, name)

    def _sync_auto_axis_visible(self) -> None:
        combo = getattr(self, '_auto_axis', None)
        label = getattr(self, '_auto_axis_label', None)
        mode = getattr(self, '_auto_mode', None)
        about = (
            mode is not None
            and mode.currentData() == 'mate_axis'
        )
        if combo is not None:
            combo.setVisible(about)
        if label is not None:
            label.setVisible(about)

    def eventFilter(self, obj, event):
        if not _QT:
            return False
        watched = (
            getattr(self, '_auto_name', None),
            getattr(self, '_auto_mode', None),
            getattr(self, '_auto_axis', None),
            getattr(self, '_auto_distance', None),
            getattr(self, '_auto_unit', None),
        )
        if obj in watched and event.type() == QEvent.Type.KeyPress:
            if event.key() == Qt.Key.Key_Escape:
                self.cancel_auto_explode()
                return True
        return super().eventFilter(obj, event)

    def _on_item_clicked(self, item, _column: int) -> None:
        if self._rebuilding:
            return
        try:
            name = self._row_name(item)
            if not name:
                raise ValueError(REFUSE_ROW_NO_NAME)
            self.apply_named_view(name)
        except Exception as exc:
            self._stop_animation()
            self._refuse(exc)

    @staticmethod
    def _row_name(item) -> str:
        name = item.data(0, Qt.ItemDataRole.UserRole)
        if isinstance(name, str) and name:
            return name
        text = item.text(0)
        if text.startswith(f'{ACTIVE_MARK} '):
            return text[len(ACTIVE_MARK) + 1:]
        return text

    def _raise_auto_value_error(self, message: str) -> None:
        """Caption then raise, so a direct caller sees the same refuse as the slot."""
        self._show_caption(message)
        raise ValueError(message)

    def _show_caption(self, text: str) -> None:
        self._caption.setText(text)
        self._caption.show()

    def _hide_caption(self) -> None:
        self._caption.clear()
        self._caption.hide()

    def _rebuild(self) -> None:
        self._rebuilding = True
        self._tree.clear()
        names = explode_view_rows(self._assembly)
        active = explode_active_name(self._assembly)
        if self._assembly is None:
            self._header.setText(PANEL_TITLE)
            self._hide_caption()
            self._rebuilding = False
            self._sync_buttons()
            return
        n = len(names)
        self._header.setText(explode_header_text(n))
        if not names:
            self._show_caption(EMPTY_VIEWS)
        else:
            self._hide_caption()
        bold = QFont(self._tree.font())
        bold.setBold(True)
        plain = QFont(self._tree.font())
        plain.setBold(False)
        current = None
        for name in names:
            item = QTreeWidgetItem()
            label = f'{ACTIVE_MARK} {name}' if name == active else name
            item.setText(0, label)
            item.setData(0, Qt.ItemDataRole.UserRole, name)
            item.setFont(0, bold if name == active else plain)
            self._tree.addTopLevelItem(item)
            if name == active:
                current = item
        if current is not None:
            self._tree.setCurrentItem(current)
        self._rebuilding = False
        self._sync_buttons()

    def _sync_buttons(self) -> None:
        host = (
            not self._part_only
            and self._assembly is not None
        )
        live = host and bool(explode_view_rows(self._assembly))
        self._collapse_btn.setEnabled(
            live and explode_active_name(self._assembly) is not None)
        self._animate_btn.setEnabled(live)
        auto = getattr(self, '_auto_btn', None)
        if auto is not None:
            auto.setEnabled(host)

    def _start_animation(self, name: str, *, collapsing: bool,
                         duration_s: float) -> None:
        import time

        self._stop_animation()
        self._anim_name = name
        self._anim_collapsing = collapsing
        self._anim_duration = float(duration_s)
        self._anim_started = time.monotonic()
        timer = QTimer(self)
        timer.setInterval(ANIMATE_INTERVAL_MS)
        timer.timeout.connect(self._on_anim_tick)
        self._anim_timer = timer
        t0 = 1.0 if collapsing else 0.0
        _apply_explode_fraction(self._assembly, name, t0)
        timer.start()

    def _on_anim_tick(self) -> None:
        import time

        timer = self._anim_timer
        if timer is not None:
            timer.stop()
        try:
            name = self._anim_name
            if name is None or self._assembly is None:
                raise RuntimeError(REFUSE_TICK_NO_TARGET)
            elapsed = time.monotonic() - self._anim_started
            duration = self._anim_duration
            if duration <= 0.0:
                t = 1.0
            else:
                t = min(1.0, elapsed / duration)
            frac = (1.0 - t) if self._anim_collapsing else t
            _apply_explode_fraction(self._assembly, name, frac)
            if t >= 1.0:
                collapsing = self._anim_collapsing
                self._stop_animation()
                self._finish_animate(name, collapsing=collapsing)
            elif timer is not None:
                timer.start()
        except Exception as exc:
            self._stop_animation()
            self._refuse(exc)

    def _finish_animate(self, name: str, *, collapsing: bool) -> None:
        if collapsing:
            self.collapse()
            return
        self.apply_named_view(name)

    def _stop_animation(self) -> None:
        timer = self._anim_timer
        self._anim_timer = None
        self._anim_name = None
        self._anim_collapsing = False
        if timer is not None:
            timer.stop()
            timer.deleteLater()
        _clear_explode_tween(self._assembly)
