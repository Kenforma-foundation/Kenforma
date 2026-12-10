"""
kenforma.ui.sketch_repair
=========================
Sketch ▸ Repair Sketch…. List defects, write one undoable source edit.

Qt-free helpers live at module level. The dialog is constructed only
when PyQt6 is present.
"""

from __future__ import annotations

import ast
import keyword

from kenforma.sketch import SketchIssue
from kenforma.ui.picking import Refusal
from kenforma.ui.sketch_draw import can_author
from kenforma.ui.sketch_emit import SourceEdit, _append_to_sketch, _parse, _part_name
from kenforma.ui.sketch_plane_command import text_change_span
from kenforma.ui.sketch_relations import live_sketch_from_source

try:
    from PyQt6.QtWidgets import (
        QDialog, QHBoxLayout, QLabel, QListWidget, QListWidgetItem,
        QPushButton, QVBoxLayout,
    )
    _QT = True
except ImportError:                                # pragma: no cover
    _QT = False


REPAIR_SKETCH_LABEL = 'Repair Sketch…'
REPAIR_SKETCH_PALETTE_TITLE = 'Repair Sketch…'
KEY_REPAIR_SKETCH = 'repair_sketch'
TIP_REPAIR_SKETCH = (
    'Find gaps, overlaps, zero-length and duplicate entities, '
    'then fix them in one undo step.')
TIP_REPAIR_NEED_SKETCH = 'Sit a sketch on a plane, then repair it.'
EMPTY_REPAIR = 'No problems found'
FIX_ALL_LABEL = 'Fix all'
CANCEL_REPAIR_LABEL = 'Cancel'
MSG_REPAIR_NO_SKETCH = 'This plane has no sketch to repair.'
MSG_REPAIR_NO_SKETCH_FIX = 'Draw on the overlay first.'
MSG_REPAIRED_ONE = 'Repaired 1 sketch issue. Ctrl+Z to undo.'
MSG_REPAIRED_MANY = 'Repaired {n} sketch issues. Ctrl+Z to undo.'
ERROR_NO_SKETCH = 'no_sketch'

_KIND_TITLES = {
    'gap': 'Gap',
    'overlap': 'Overlap',
    'zero_length': 'Zero-length',
    'duplicate': 'Duplicate',
}


def issue_caption(issue) -> str:
    """One dialog row: ``Gap: P0, P3``."""
    title = _KIND_TITLES.get(getattr(issue, 'kind', ''), 'Issue')
    names = ', '.join(str(name) for name in getattr(issue, 'entities', ()) or ())
    if names:
        return f'{title}: {names}'
    return title


def list_repair_issues(sketch, tol=1e-5) -> tuple[SketchIssue, ...]:
    """Kernel defects on the sitting sketch."""
    if sketch is None or not hasattr(sketch, 'check'):
        return ()
    found = sketch.check(tol=tol)
    return tuple(found or ())


def _ref(name: str) -> str:
    text = str(name)
    if text.isidentifier() and not keyword.iskeyword(text):
        return text
    return f'sk.get_entity({text!r})'


def _is_sketch(obj) -> bool:
    return obj is not None and hasattr(obj, 'check') and hasattr(obj, 'repair')


def _geom_stmt_for(func_node, name: str):
    from kenforma.ui.sketch_constraint import _bound_call, _kw_name

    for stmt in getattr(func_node, 'body', ()) or ():
        if isinstance(stmt, ast.Return):
            continue
        bound, call = _bound_call(stmt)
        named = _kw_name(call, 'name') if call is not None else ''
        if named == name or bound == name:
            return stmt
    return None


def _drop_statements(source: str, func_node, names) -> str:
    from kenforma.ui.sketch_delete import _stmt_span

    spans = []
    seen: set[int] = set()
    for name in names:
        stmt = _geom_stmt_for(func_node, name)
        if stmt is None:
            continue
        span = _stmt_span(source, stmt)
        if span is None or span[0] in seen:
            continue
        seen.add(span[0])
        spans.append(span)
    text = source
    for start, end in sorted(spans, reverse=True):
        text = text[:start] + text[end:]
    return text


def _line_call_for(func_node, name: str):
    from kenforma.ui.sketch_constraint import _bound_call, _kw_name

    for stmt in getattr(func_node, 'body', ()) or ():
        bound, call = _bound_call(stmt)
        if call is None:
            continue
        named = _kw_name(call, 'name')
        attr = getattr(getattr(call, 'func', None), 'attr', '')
        if attr != 'line':
            continue
        if named == name or bound == name:
            return call
    return None


def _offset_at(source: str, lineno: int, col: int) -> int:
    from kenforma.ui.sketch_dimension_resolve import _offset_at as _at
    return _at(source, lineno, col)


def _rewrite_line_ends(source: str, func_node, line_name: str,
                       start_name: str, end_name: str) -> str:
    """Point ``sk.line`` at the union endpoints. Surgical identifier swap."""
    call = _line_call_for(func_node, line_name)
    if call is None or len(getattr(call, 'args', ())) < 2:
        return source
    patches = []
    for node, new_id in ((call.args[0], start_name), (call.args[1], end_name)):
        if not isinstance(node, ast.Name) or node.id == new_id:
            continue
        if not new_id.isidentifier():
            continue
        line = int(getattr(node, 'lineno', 0) or 0)
        col = getattr(node, 'col_offset', None)
        if line < 1 or col is None:
            continue
        start = _offset_at(source, line, int(col))
        patches.append((start, start + len(node.id), new_id))
    text = source
    for start, end, replacement in sorted(patches, reverse=True):
        text = text[:start] + replacement + text[end:]
    return text


def _overlap_end_names(sketch, issue: SketchIssue):
    names = tuple(issue.entities)
    if len(names) < 2:
        return None
    keep = sketch.get_entity(names[0])
    drop = sketch.get_entity(names[1])
    if keep is None or drop is None:
        return None
    from kenforma.sketch._repair import _union_points, _unwrap
    geom = _unwrap(keep)
    other = _unwrap(drop)
    start, end = _union_points(geom, other)
    start_name = str(getattr(start, 'name', '') or '')
    end_name = str(getattr(end, 'name', '') or '')
    if not start_name or not end_name:
        return None
    return names[0], start_name, end_name


def apply_sketch_repair(
    source: str, placed, issues=None, *, fallback=None,
) -> object:
    """One ``SourceEdit`` that applies the listed repairs, or a Refusal."""
    from kenforma.ui.sketch_constraint import _sitting_function

    if not can_author(placed):
        name = getattr(placed, 'identifier', 'that face') if placed else 'nothing'
        return Refusal(
            f'{name} is not a planar face or reference plane a sketch '
            f'can sit on.',
            'Sit the sketch on XY, XZ, YZ, an offset of those, or a '
            'named planar face, then repair it.')
    sketch = live_sketch_from_source(source, placed, fallback=fallback)
    if isinstance(sketch, Refusal):
        if getattr(sketch, 'error_code', '') == ERROR_NO_SKETCH:
            return Refusal(
                MSG_REPAIR_NO_SKETCH, MSG_REPAIR_NO_SKETCH_FIX,
                error_code=ERROR_NO_SKETCH)
        return sketch
    if not _is_sketch(sketch):
        return Refusal(MSG_REPAIR_NO_SKETCH, MSG_REPAIR_NO_SKETCH_FIX,
                       error_code=ERROR_NO_SKETCH)
    found = tuple(issues if issues is not None else list_repair_issues(sketch))
    if not found:
        return SourceEdit(
            text=source, call_line=0, summary=EMPTY_REPAIR, base=source,
        )
    tree = _parse(source)
    if isinstance(tree, Refusal):
        return tree
    part = _part_name(tree)
    if part is None:
        return Refusal(
            'This file has no Part to repair a sketch in.',
            'Open the part file — the one with part = Part(...) — '
            'and repair the sketch there.')
    target = _sitting_function(tree, part, placed)
    if target is None:
        return Refusal(MSG_REPAIR_NO_SKETCH, MSG_REPAIR_NO_SKETCH_FIX,
                       error_code=ERROR_NO_SKETCH)
    text = source
    drop_names = [
        issue.entities[0] for issue in found
        if issue.kind == 'zero_length' and issue.entities
    ]
    if drop_names:
        text = _drop_statements(text, target, drop_names)
        tree = ast.parse(text)
        target = _sitting_function(tree, part, placed)
        if target is None:
            return Refusal(MSG_REPAIR_NO_SKETCH, MSG_REPAIR_NO_SKETCH_FIX,
                           error_code=ERROR_NO_SKETCH)
    for issue in found:
        if issue.kind != 'overlap':
            continue
        ends = _overlap_end_names(sketch, issue)
        if ends is None:
            continue
        line_name, start_name, end_name = ends
        text = _rewrite_line_ends(text, target, line_name, start_name, end_name)
        tree = ast.parse(text)
        target = _sitting_function(tree, part, placed)
        if target is None:
            return Refusal(MSG_REPAIR_NO_SKETCH, MSG_REPAIR_NO_SKETCH_FIX,
                           error_code=ERROR_NO_SKETCH)
    calls = []
    for issue in found:
        names = tuple(issue.entities)
        if issue.kind == 'gap' and len(names) >= 2:
            calls.append(
                f'sk.constrain(sk.coincident({_ref(names[0])}, {_ref(names[1])}))'
            )
        elif issue.kind in ('duplicate', 'overlap') and len(names) >= 2:
            calls.append(
                f'sk.replace_entity({_ref(names[1])}, {_ref(names[0])})'
            )
    call_line = 0
    if calls:
        text, call_line = _append_to_sketch(text, target, calls)
        try:
            ast.parse(text)
        except SyntaxError:
            return Refusal(
                'The edited file would not parse; nothing was repaired.',
                'Repair those entities by hand.')
    if text == source:
        return SourceEdit(
            text=source, call_line=0, summary=EMPTY_REPAIR, base=source,
        )
    n = len(found)
    summary = MSG_REPAIRED_ONE if n == 1 else MSG_REPAIRED_MANY.format(n=n)
    span = text_change_span(source, text)
    return SourceEdit(
        text=text,
        call_line=call_line,
        summary=summary,
        edits=(span,) if span is not None else (),
        base=source,
    )


if _QT:
    class RepairSketchDialog(QDialog):
        """Modal list of sketch defects with a Fix all button."""

        def __init__(self, issues, parent=None):
            super().__init__(parent)
            self.setObjectName('repairSketchDialog')
            self.setWindowTitle(REPAIR_SKETCH_LABEL)
            self.setMinimumWidth(320)
            self.setMinimumHeight(240)
            self._issues = tuple(issues or ())
            layout = QVBoxLayout(self)
            self._empty = QLabel(EMPTY_REPAIR, self)
            self._empty.setObjectName('repairSketchEmpty')
            self._list = QListWidget(self)
            self._list.setObjectName('repairSketchList')
            for issue in self._issues:
                QListWidgetItem(issue_caption(issue), self._list)
            self._empty.setVisible(not self._issues)
            self._list.setVisible(bool(self._issues))
            layout.addWidget(self._empty)
            layout.addWidget(self._list)
            buttons = QHBoxLayout()
            buttons.addStretch(1)
            self._fix_all = QPushButton(FIX_ALL_LABEL, self)
            self._fix_all.setObjectName('repairSketchFixAll')
            self._fix_all.setEnabled(bool(self._issues))
            self._fix_all.setDefault(True)
            self._cancel = QPushButton(CANCEL_REPAIR_LABEL, self)
            self._fix_all.clicked.connect(self.accept)
            self._cancel.clicked.connect(self.reject)
            buttons.addWidget(self._fix_all)
            buttons.addWidget(self._cancel)
            layout.addLayout(buttons)

        def listed_issues(self) -> tuple[SketchIssue, ...]:
            return self._issues
else:                                              # pragma: no cover
    class RepairSketchDialog:
        def __init__(self, issues, parent=None):
            raise ImportError('PyQt6 required')
