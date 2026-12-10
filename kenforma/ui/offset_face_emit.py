"""
kenforma.ui.offset_face_emit
============================
Turn an :class:`~kenforma.ui.offset_face_place.OffsetFacePlacement`
into a ``part.offset_face`` insertion.
"""

from __future__ import annotations

import ast
import math

from kenforma.ui._source_rewrite import (
    UNEXPORTED_UNIT, UNEXPORTED_UNIT_FIX,
    canonical_unit_kind, first_unit_conflict, inspect_unit_bindings,
    unit_dimension,
)
from kenforma.ui.dimension_drag import _mm_per_unit, format_magnitude
from kenforma.ui.hole_emit import _last_part_line
from kenforma.ui.offset_face_place import OffsetFacePlacement
from kenforma.ui.picking import Refusal
from kenforma.ui.sketch_emit import (
    SourceEdit,
    _ensure_length_unit,
    _parse,
    _part_name,
)

_NO_DISTANCE = (
    'Offset face needs a non-zero distance.',
    'Type a finite non-zero distance.',
)
LATE_UNIT_IMPORT = (
    '{name!r} is imported only after the line where Offset Face '
    'inserts its call.'
)
LATE_UNIT_IMPORT_FIX = (
    'Move the import above that line, or above all `part.` lines.'
)


def _exported_length_unit(unit: str, source: str = '') -> str | None:
    """``kenforma.units`` length export for a written unit, or None.

    Resolves ``from kenforma.units import meter as m`` through the
    source bindings. Pint abbreviations such as ``m`` map the same
    way when no source is given. Unknown names never fall back to mm.
    """
    token = (unit or '').strip()
    if not token:
        return None
    if source:
        state = inspect_unit_bindings(source)
        if not isinstance(state, Refusal):
            bound = getattr(state, 'locals_to_kind', {}).get(token)
            if bound:
                if unit_dimension(bound) == 'length':
                    return bound
                return None
    kind = canonical_unit_kind(token)
    if kind is None or unit_dimension(kind) != 'length':
        return None
    return kind


def _mm_magnitude(distance: float, unit: str, source: str = '') -> float | None:
    """Written units → millimetres. ``None`` when the unit is unresolved."""
    kind = _exported_length_unit(unit, source)
    if kind is None:
        return None
    per = _mm_per_unit(kind)
    if per is None:
        return None
    try:
        return float(distance) * float(per)
    except (TypeError, ValueError, OverflowError):
        return None


def _finite_distance(distance, unit: str | None = None,
                     source: str = '') -> bool:
    """True when ``distance`` is a finite non-zero length in ``unit``."""
    try:
        value = float(distance)
    except (TypeError, ValueError, OverflowError):
        return False
    if not math.isfinite(value) or value == 0.0:
        return False
    if not unit:
        return True
    mm = _mm_magnitude(value, unit, source)
    if mm is None:
        return False
    return math.isfinite(mm)


def _assign_target_names(target) -> set[str]:
    """Names stored by one assignment target."""
    if isinstance(target, ast.Name):
        return {target.id}
    if isinstance(target, (ast.Tuple, ast.List)):
        names: set[str] = set()
        for elt in target.elts:
            names.update(_assign_target_names(elt))
        return names
    return set()


def _names_bound_at_or_before(tree, after: int) -> set[str]:
    """Top-level names whose binding starts on a line ``<= after``."""
    names: set[str] = set()
    before_line = after + 1
    for node in getattr(tree, 'body', ()) or ():
        lineno = getattr(node, 'lineno', 0) or 0
        if lineno >= before_line:
            continue
        if isinstance(node, ast.Assign):
            for target in node.targets:
                names.update(_assign_target_names(target))
        elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef,
                               ast.ClassDef)):
            names.add(node.name)
        elif isinstance(node, (ast.Import, ast.ImportFrom)):
            for alias in node.names:
                names.add(alias.asname or alias.name.split('.')[0])
    return names


def _spelling_bound_before(tree, spelling: str, after: int) -> bool:
    """True when the emitted unit spelling is bound at the insertion point."""
    token = (spelling or '').strip()
    if not token:
        return False
    bound = _names_bound_at_or_before(tree, after)
    if token in bound:
        return True
    if '.' in token and token.split('.', 1)[0] in bound:
        return True
    return False


def _last_body_line(tree) -> int:
    last = 0
    for node in getattr(tree, 'body', ()) or ():
        last = max(
            last,
            getattr(node, 'end_lineno', None) or getattr(node, 'lineno', 0) or 0)
    return last


def insertion_unit_conflict(original_source: str):
    """Unit-binding conflict at the Offset Face insertion line, or None.

    Whole-file check first when the part or slot is missing, so a
    rebind still wins over "no Part" the way main did.
    """
    original_tree = _parse(original_source)
    part = None
    after_original = 0
    if not isinstance(original_tree, Refusal):
        part = _part_name(original_tree)
        if part is not None:
            after_original = _last_part_line(original_tree, part)
    if (
            not isinstance(original_tree, Refusal)
            and part is not None
            and after_original > 0):
        conflict = first_unit_conflict(original_source, tree=original_tree, before_line=after_original + 1, identity_only=False)
    else:
        conflict = first_unit_conflict(original_source, identity_only=False)
    return conflict, original_tree, part


def apply_placement(source: str, placement: OffsetFacePlacement
                    ) -> 'SourceEdit | Refusal':
    """Write ``placement`` into ``source``, or say why it cannot be written."""
    if placement is None or not getattr(placement, 'face', ''):
        return Refusal(
            'No face to offset.',
            'Select a named face and choose Offset Face…')

    if not _finite_distance(getattr(placement, 'distance', None)):
        return Refusal(*_NO_DISTANCE)

    original_source = source
    conflict, original_tree, part = insertion_unit_conflict(original_source)
    if isinstance(conflict, Refusal):
        return conflict

    if isinstance(original_tree, Refusal):
        return original_tree
    if part is None:
        return Refusal(
            'This file has no Part to add an offset face to.',
            'Offset face belongs in the part file — the one with '
            'part = Part(...) — not in an assembly.')

    authored = original_source
    unit, source, tree = _ensure_length_unit(original_source, original_tree)
    mm = _mm_magnitude(getattr(placement, 'distance', None), unit, authored)
    if mm is None:
        return Refusal(
            UNEXPORTED_UNIT.format(name=unit), UNEXPORTED_UNIT_FIX)
    if not math.isfinite(mm):
        return Refusal(*_NO_DISTANCE)
    after = _last_part_line(tree, part)
    if after <= 0:
        return Refusal(
            f'{part} = Part(...) was not found as a top-level assignment.',
            'Give the Part its own variable, then place the offset.')
    if not _spelling_bound_before(tree, unit, after):
        last = _last_body_line(tree)
        if last > after and _spelling_bound_before(tree, unit, last):
            return Refusal(
                LATE_UNIT_IMPORT.format(name=unit), LATE_UNIT_IMPORT_FIX)
        return Refusal(
            UNEXPORTED_UNIT.format(name=unit), UNEXPORTED_UNIT_FIX)

    block = call_text(part, placement, unit)
    lines = source.split('\n')
    new = block.split('\n')
    if after > 0 and after <= len(lines) and lines[after - 1].strip():
        new = [''] + new
    out = lines[:after] + new + lines[after:]
    call_line = after + 1 + (1 if new and new[0] == '' else 0)
    text = '\n'.join(out)
    if source.endswith('\n') and not text.endswith('\n'):
        text += '\n'
    return SourceEdit(
        text=text,
        call_line=call_line,
        summary=(
            f"Placed offset face {format_magnitude(placement.distance)} "
            f"{unit} on {placement.face}"
        ),
    )


def call_text(part: str, placement: OffsetFacePlacement, unit: str) -> str:
    """The ``part.offset_face`` call the examples use."""
    args = [
        f'{placement.face!r}',
        f'{format_magnitude(placement.distance)} * {unit}',
    ]
    if getattr(placement, 'name', ''):
        args.append(f'name={placement.name!r}')
    return f'{part}.offset_face({", ".join(args)})'
