"""
kenforma.ui.boundary_emit
=========================
Write ``part.boundary(c1, c2, ..., dir2=[...])`` for Features ▸
Boundary Boss.

No Qt. Sketch tokens follow the same identity rule Extruded
Boss/Base uses (:mod:`kenforma.ui.extrude_emit`). The call lands
after the last referenced sketch, as one undo step. Kernel
refusals are shown unchanged.
"""

from __future__ import annotations

import ast
from dataclasses import dataclass

from kenforma.ui.extrude_emit import (
    AMBIGUOUS_LINE,
    CANNOT_BIND,
    NO_SKETCH_DEF,
    sketch_defs,
)
from kenforma.ui.extrude_place import is_user_sketch
from kenforma.ui.hole_emit import replacement_span
from kenforma.ui.picking import Refusal
from kenforma.ui.sketch_emit import (
    SourceEdit,
    _assignment_lineno,
    _parse,
    _part_name,
)


NEED_TWO_DIR1 = 'Pick at least two Direction 1 profiles'
UNCHANGED = (
    'The boundary was not added. The feature tree is unchanged.',
)
ASSEMBLY_REFUSAL = (
    'Boundary bosses belong on a part. Open the part, then place one.'
)
NO_PART = (
    'This file has no Part to add a boundary to.',
    'Boundary bosses belong in the part file — the one with '
    'part = Part(...) — not in an assembly.',
)


@dataclass(frozen=True)
class BoundaryPlacement:
    """Direction-1 profiles, optional direction-2 guides, and a name.

    ``dir1`` / ``dir2`` are source identifiers (the ``@part.sketch``
    function names), in list order. ``name`` blank is the kernel
    auto-name.
    """

    dir1: tuple
    dir2: tuple = ()
    name: str = ''

    def __post_init__(self) -> None:
        object.__setattr__(
            self, 'dir1', tuple(str(item) for item in (self.dir1 or ()) if item))
        object.__setattr__(
            self, 'dir2', tuple(str(item) for item in (self.dir2 or ()) if item))
        object.__setattr__(self, 'name', (self.name or '').strip())


def format_boundary_call(part: str, dir1, *, dir2=(), name: str = '') -> str:
    """The ``part.boundary(...)`` text this command writes."""
    profiles = [str(item) for item in (dir1 or ()) if item]
    args = list(profiles)
    guides = [str(item) for item in (dir2 or ()) if item]
    if guides:
        args.append(f'dir2=[{", ".join(guides)}]')
    if name:
        args.append(f'name={name!r}')
    return f'{part}.boundary({", ".join(args)})'


def bind_curve_token(source: str, feature, live=()) -> 'str | Refusal':
    """Function identifier for a sketch node. Open or closed.

    Same lineno / stored-function pin Extrude uses (#3378 / #3235),
    without the closed-profile check — direction-2 guides are open.
    """
    del live
    if not is_user_sketch(feature):
        name = getattr(feature, 'name', '') or 'that feature'
        return Refusal(
            f'{name} is not a sketch.',
            'Select sketches, then Boundary Boss.')
    tree = _parse(source)
    if isinstance(tree, Refusal):
        return tree
    part = _part_name(tree)
    if part is None:
        return Refusal(*NO_PART)
    defs = sketch_defs(tree, part)
    function = str(
        (getattr(feature, 'params', None) or {}).get('function') or '')
    lineno_pin = int(getattr(feature, 'lineno', 0) or 0)
    if lineno_pin < 1:
        name = str(getattr(feature, 'name', '') or '')
        if name and any(getattr(node, 'name', None) == name for node in defs):
            return name
        return Refusal(NO_SKETCH_DEF, CANNOT_BIND)
    by_line = [
        node for node in defs
        if lineno_pin == _assignment_lineno(node)
        or lineno_pin == int(getattr(node, 'lineno', 0) or 0)
    ]
    if len(by_line) > 1:
        return Refusal(AMBIGUOUS_LINE)
    if len(by_line) != 1:
        return Refusal(NO_SKETCH_DEF, CANNOT_BIND)
    token = str(getattr(by_line[0], 'name', '') or '')
    if not token:
        return Refusal(NO_SKETCH_DEF, CANNOT_BIND)
    if function and token != function:
        return Refusal(NO_SKETCH_DEF, CANNOT_BIND)
    return token


def apply_placement(source: str, placement: BoundaryPlacement
                    ) -> 'SourceEdit | Refusal':
    """Write ``part.boundary(...)`` after the last referenced sketch."""
    if placement is None:
        return Refusal(
            NEED_TWO_DIR1,
            'Select two Direction 1 profiles, then Boundary Boss.')
    dir1 = tuple(placement.dir1 or ())
    if len(dir1) < 2:
        return Refusal(NEED_TWO_DIR1)

    tree = _parse(source)
    if isinstance(tree, Refusal):
        return tree

    part = _part_name(tree)
    if part is None:
        return Refusal(*NO_PART)

    tokens = dir1 + tuple(placement.dir2 or ())
    after = _last_referenced_sketch_line(tree, part, tokens)
    if after <= 0:
        from kenforma.ui.hole_emit import _last_part_line
        after = _last_part_line(tree, part)
    if after <= 0:
        return Refusal(
            f'{part} = Part(...) was not found as a top-level assignment.',
            'Give the Part its own variable, then Boundary Boss.')

    block = format_boundary_call(
        part, dir1, dir2=placement.dir2, name=placement.name)
    lines = source.split('\n')
    new = [block]
    if after > 0 and after <= len(lines) and lines[after - 1].strip():
        new = [''] + new
    out = lines[:after] + new + lines[after:]
    text = '\n'.join(out)
    if source.endswith('\n') and not text.endswith('\n'):
        text += '\n'
    call_line = after + (2 if new[0] == '' else 1)
    shown = placement.name or ', '.join(dir1)
    return SourceEdit(
        text=text,
        call_line=call_line,
        summary=f'Boundary {shown}',
    )


def _last_referenced_sketch_line(tree, part: str, tokens) -> int:
    """1-based end line of the last referenced sketch def or call."""
    wanted = {str(name) for name in (tokens or ()) if name}
    if not wanted:
        return 0
    last = 0
    for node in getattr(tree, 'body', ()) or ():
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            if getattr(node, 'name', None) in wanted and _is_part_sketch(
                    node, part):
                last = max(last, int(node.end_lineno or node.lineno or 0))
            continue
        if isinstance(node, ast.Expr) and _calls_named(node.value, wanted):
            last = max(last, int(node.end_lineno or node.lineno or 0))
        elif isinstance(node, ast.Assign) and _calls_named(
                getattr(node, 'value', None), wanted):
            last = max(last, int(node.end_lineno or node.lineno or 0))
    return last


def _is_part_sketch(node, part: str) -> bool:
    for dec in getattr(node, 'decorator_list', ()) or ():
        call = dec if isinstance(dec, ast.Call) else None
        if call is None:
            continue
        func = call.func
        if not (isinstance(func, ast.Attribute) and func.attr == 'sketch'):
            continue
        owner = func.value
        if isinstance(owner, ast.Name) and owner.id == part:
            return True
    return False


def _calls_named(node, names) -> bool:
    if not isinstance(node, ast.Call):
        return False
    func = node.func
    return isinstance(func, ast.Name) and func.id in names


def validate_boundary_source(source: str):
    """Run the proposed file. Kernel refusals come back unchanged.

    Authoring refusals (too few dir-1 curves, open or mismatched
    profiles, dir-2 curves that miss the profiles) raise while the
    file executes. Building the solid needs pythonocc-core and is
    not this check.
    """
    from kenforma.geometry.boundary import BoundaryBuildError
    from kenforma.units import execute_kenforma_source

    try:
        execute_kenforma_source(source)
    except (ValueError, TypeError, BoundaryBuildError) as exc:
        # Part.boundary authoring refusals are ValueError / TypeError
        # (TOO_FEW_DIR1, OPEN_OR_MISMATCHED, DIR2_NOT_TOUCHING, bad
        # sketch ref). BoundaryBuildError is the OCC-path refusal if
        # evaluate is ever reached. Show the kernel text unchanged.
        return Refusal(str(exc))
    return None


__all__ = (
    'ASSEMBLY_REFUSAL',
    'BoundaryPlacement',
    'NEED_TWO_DIR1',
    'UNCHANGED',
    'apply_placement',
    'bind_curve_token',
    'format_boundary_call',
    'replacement_span',
    'validate_boundary_source',
)
