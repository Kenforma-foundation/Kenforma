"""
kenforma.ui.product_extrude_conditions
=====================================
Ctrl+K Extrude / Cut with End Conditions — source emit and validation.

No Qt. The dialog collects a :class:`ConditionsSpec`; this module
validates exclusive targets, ownership, finite values and wall
thickness, then writes one ``part.extrude`` / ``part.cut_extrude``
through the existing editor undo path. Preview never runs here.

Thin semantics follow the public APIs: ``Part.extrude`` takes
``thin=True`` plus ``thickness=``; ``Part.cut_extrude`` takes
``thin=`` as a length Quantity. Two-direction (``depth_1`` /
``depth_2``) is boss-only. Mid-plane is ``symmetric=True``.
"""

from __future__ import annotations

import ast
import math
from dataclasses import dataclass, replace
from typing import Optional

from kenforma.ui._source_rewrite import first_unit_conflict
from kenforma.ui.dimension_drag import format_magnitude
from kenforma.ui.extrude_emit import sketch_defs
from kenforma.ui.extrude_place import ASSEMBLY_REFUSAL, is_user_sketch
from kenforma.ui.hole_emit import _last_part_line
from kenforma.ui.picking import Refusal
from kenforma.ui.rebuild_after_edit import (
    ROLLBACK_EDIT_KEPT,
    run_after_edit,
    show_kept_edit,
    try_roll_back_edit,
)
from kenforma.ui.sketch_emit import (
    SourceEdit,
    _imported_names,
    _join,
    _last_import_line,
    _parse,
    _part_name,
    _units_import_line_takes_name,
)


KEY_EXTRUDE_CONDITIONS = 'extrude_end_conditions'
KEY_CUT_CONDITIONS = 'cut_end_conditions'
TITLE_EXTRUDE_CONDITIONS = 'Extrude with End Conditions'
TITLE_CUT_CONDITIONS = 'Cut with End Conditions'
EXTRUDE_CONDITIONS_KEYWORDS = (
    'extrude', 'end', 'conditions', 'blind', 'mid-plane', 'up to',
    'vertex', 'body', 'offset', 'thin', 'draft', 'boss',
)
CUT_CONDITIONS_KEYWORDS = (
    'cut', 'end', 'conditions', 'blind', 'mid-plane', 'up to',
    'vertex', 'body', 'offset', 'thin', 'draft', 'thin cut',
)

KIND_BOSS = 'boss'
KIND_CUT = 'cut'
END_BLIND = 'blind'
END_MIDPLANE = 'midplane'
END_TWO_DIRECTION = 'two_direction'
END_UP_TO_FACE = 'up_to_face'
END_UP_TO_VERTEX = 'up_to_vertex'
END_UP_TO_BODY = 'up_to_body'

END_LABELS = (
    (END_BLIND, 'Blind'),
    (END_MIDPLANE, 'Mid-plane'),
    (END_TWO_DIRECTION, 'Two-direction'),
    (END_UP_TO_FACE, 'Up to face'),
    (END_UP_TO_VERTEX, 'Up to vertex'),
    (END_UP_TO_BODY, 'Up to body'),
)
DIRECTIONS = ('+Z', '-Z', '+X', '-X', '+Y', '-Y')
THIN_DIRS = ('both', 'inward', 'outward')
DRAFT_DIRS = ('outward', 'inward')
DEFAULT_BOSS_DIRECTION = '+Z'
DEFAULT_CUT_DIRECTION = '-Z'
DEFAULT_BOSS_THIN_DIR = 'both'
DEFAULT_CUT_THIN_DIR = 'inward'
DEFAULT_DRAFT_DIR = 'outward'
DEFAULT_DRAFT_DEG = 3.0

DEFAULT_THICKNESS_BY_UNIT = {
    'mm': 1.0,
    'cm': 0.1,
    'm': 0.001,
    'meter': 0.001,
    'um': 1000.0,
    'inch': 0.04,
    'in': 0.04,
}
#: Same 10 mm / 0.25 inch defaults as :mod:`kenforma.ui.extrude_dialog`.
DEFAULT_DEPTH_BY_UNIT = {
    'mm': 10.0,
    'cm': 1.0,
    'm': 0.01,
    'meter': 0.01,
    'um': 10000.0,
    'inch': 0.25,
    'in': 0.25,
}

STALE_SOURCE = (
    'The file changed while this dialog was open. '
    'Cancel, then open Extrude with End Conditions again.'
)
NEED_SKETCH = 'Select a sketch, then apply the end-condition feature.'
NEED_FACE = 'Select a named face that belongs to this part.'
NEED_VERTEX = 'Select a reference point that belongs to this part.'
NEED_BODY = 'Select a solid body that belongs to this part.'
EXCLUSIVE_TARGETS = (
    'Pick one termination — a face, a vertex, or a body — not more than one.'
)
NEED_FINITE = 'Enter a finite number in the document unit.'
NEED_POSITIVE_DEPTH = 'Depth must be a positive finite length.'
NEED_TWO_DIRECTION_DEPTH = (
    'Each two-direction depth must be a positive finite length, or left blank.'
)
NEED_POSITIVE_THICKNESS = 'Wall thickness must be a positive finite length.'
NEED_FINITE_DRAFT = 'Draft must be a finite angle inside ±90 degrees.'
TWO_DIRECTION_CUT = (
    'Two-direction extrusion is Part.extrude only — Cut uses Blind or Mid-plane.'
)
THIN_WITH_UP_TO = 'A thin cut cannot combine with an up-to target.'
NO_PART = (
    'This file has no Part to add an extrude to. '
    'End-condition extrudes belong in the part file.'
)
UNCHANGED = 'The feature was not added. The feature tree is unchanged.'
SCHEMATIC_CAPTION = 'Schematic — not a B-rep preview. Live geometry is not mutated.'
PREVIEW_CAPTION = SCHEMATIC_CAPTION

_UP_TO_ENDS = (END_UP_TO_FACE, END_UP_TO_VERTEX, END_UP_TO_BODY)
_OCC_MARKERS = (
    'pythonocc-core',
    'up_to_body without pythonocc-core',
    'refuses up_to_body without pythonocc-core',
)


@dataclass(frozen=True)
class SketchOption:
    """One ``@part.sketch`` the dialog can bind."""

    token: str
    lineno: int
    name: str = ''


@dataclass(frozen=True)
class ConditionsSpec:
    """What Extrude / Cut with End Conditions will write."""

    kind: str
    sketch_token: str
    sketch_lineno: int
    end: str
    direction: str = DEFAULT_BOSS_DIRECTION
    depth: Optional[float] = None
    depth_1: Optional[float] = None
    depth_2: Optional[float] = None
    up_to_face: str = ''
    up_to_vertex: str = ''
    up_to_body: str = ''
    offset: Optional[float] = None
    thin: bool = False
    thickness: Optional[float] = None
    thin_dir: str = DEFAULT_BOSS_THIN_DIR
    draft: Optional[float] = None
    draft_dir: str = DEFAULT_DRAFT_DIR
    name: str = ''
    length_unit: str = 'mm'
    angle_unit: str = 'degree'
    sketch_name: str = ''


def default_thickness(unit: str = 'mm') -> float:
    """A sensible thin-wall thickness for ``unit`` (1 mm / 0.04 inch)."""
    key = (unit or 'mm').strip().lower()
    if key in DEFAULT_THICKNESS_BY_UNIT:
        return DEFAULT_THICKNESS_BY_UNIT[key]
    return DEFAULT_THICKNESS_BY_UNIT.get(_canonical_length_name(key), 1.0)


def default_depth(unit: str = 'mm') -> float:
    """Boss/cut blind depth — same 10 mm / 0.25 inch as Extruded Boss/Base."""
    key = (unit or 'mm').strip().lower()
    if key in DEFAULT_DEPTH_BY_UNIT:
        return DEFAULT_DEPTH_BY_UNIT[key]
    return DEFAULT_DEPTH_BY_UNIT.get(_canonical_length_name(key), 10.0)


def default_draft(angle_unit: str = 'degree') -> float:
    """3° when the file is in degrees; the radian equivalent otherwise."""
    key = (angle_unit or 'degree').strip().lower()
    if key in ('radian', 'rad'):
        return math.radians(DEFAULT_DRAFT_DEG)
    return DEFAULT_DRAFT_DEG


def default_direction(kind: str) -> str:
    return DEFAULT_CUT_DIRECTION if kind == KIND_CUT else DEFAULT_BOSS_DIRECTION


def default_thin_dir(kind: str) -> str:
    return DEFAULT_CUT_THIN_DIR if kind == KIND_CUT else DEFAULT_BOSS_THIN_DIR


def end_supported(kind: str, end: str) -> bool:
    """Two-direction is ``Part.extrude`` only."""
    if end == END_TWO_DIRECTION:
        return kind != KIND_CUT
    return end in {row[0] for row in END_LABELS}


def parse_finite(text, *, positive: bool = False) -> Optional[float]:
    """``None`` when empty, non-numeric, non-finite, or (when asked) not > 0."""
    if text is None:
        return None
    raw = str(text).strip()
    if not raw:
        return None
    try:
        value = float(raw)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(value):
        return None
    if positive and value <= 0.0:
        return None
    return value


def document_length_unit(source: str = '', part=None) -> str:
    """The part's display length unit, else an imported name, else mm."""
    unit = getattr(getattr(part, 'units', None), 'length', None)
    name = _unit_token(unit)
    if name in ('inch', 'in', 'mm', 'cm', 'm', 'um'):
        return name
    tree = _parse(source) if source else None
    if tree is not None and not isinstance(tree, Refusal):
        names = _imported_names(tree)
        for candidate in ('inch', 'in', 'mm', 'cm', 'm', 'um'):
            if candidate in names:
                return candidate
    return 'mm'


def document_angle_unit(source: str = '', part=None) -> str:
    """The part's display angle unit, else an imported name, else degree."""
    unit = getattr(getattr(part, 'units', None), 'angle', None)
    name = _unit_token(unit)
    if name in ('degree', 'deg', 'radian', 'rad'):
        return name
    tree = _parse(source) if source else None
    if tree is not None and not isinstance(tree, Refusal):
        names = _imported_names(tree)
        for candidate in ('degree', 'deg', 'radian', 'rad'):
            if candidate in names:
                return candidate
    return 'degree'


def _unit_token(unit) -> str:
    if unit is None:
        return ''
    try:
        text = f'{unit:~P}'.strip().lower()
    except Exception:
        text = str(getattr(unit, 'name', '') or unit).strip().lower()
    aliases = {
        'millimeter': 'mm', 'millimetre': 'mm',
        'centimeter': 'cm', 'centimetre': 'cm',
        'meter': 'm', 'metre': 'm',
        'inch': 'in', 'in': 'in',
        'micrometer': 'um', 'micrometre': 'um', 'µm': 'um', 'μm': 'um',
        'degree': 'deg', 'deg': 'deg', '°': 'deg',
        'radian': 'rad', 'rad': 'rad',
    }
    return aliases.get(text, text)


def _canonical_length_name(unit: str) -> str:
    """Python identifier in ``kenforma.units`` for a displayed length unit.

    ``in`` is a keyword and must never be emitted as a bare name.
    """
    key = (unit or 'mm').strip().lower()
    if key in ('in', 'inch'):
        return 'inch'
    if key in ('m', 'meter', 'metre'):
        return 'meter'
    if key in ('cm', 'centimeter', 'centimetre'):
        return 'cm'
    if key in ('mm', 'millimeter', 'millimetre'):
        return 'mm'
    if key in ('um', 'µm', 'μm', 'micrometer', 'micrometre', 'micron'):
        return 'um'
    return key or 'mm'


def shown_length_unit(unit: str) -> str:
    """Length unit as the user reads it in copy: ``µm`` for micrometres.

    Same as :func:`_canonical_length_name` except the micrometre identifier
    ``um``, which reads as the micro sign ``µm`` (U+00B5). Never emit this
    into source; use :func:`_canonical_length_name` there.
    """
    name = _canonical_length_name(unit)
    return 'µm' if name == 'um' else name


def _canonical_angle_name(unit: str) -> str:
    key = (unit or 'degree').strip().lower()
    if key in ('rad', 'radian'):
        return 'radian'
    if key in ('deg', 'degree', '°'):
        return 'degree'
    return key or 'degree'


def _units_module_alias(tree) -> str:
    """``u`` from ``import kenforma.units as u``, or ``''``."""
    for node in getattr(tree, 'body', ()) or ():
        if isinstance(node, ast.Import):
            for alias in node.names:
                if alias.name == 'kenforma.units':
                    return alias.asname or 'kenforma.units'
        elif (isinstance(node, ast.ImportFrom)
              and node.module == 'kenforma'
              and (node.level or 0) == 0):
            for alias in node.names:
                if alias.name == 'units':
                    return alias.asname or 'units'
    return ''


def _ensure_named_unit(source: str, tree, name: str):
    """Import ``name`` from ``kenforma.units`` when it is not already bound."""
    imported = _imported_names(tree)
    if name in imported:
        return source, tree
    for node in tree.body:
        if not (isinstance(node, ast.ImportFrom)
                and node.module == 'kenforma.units'
                and (node.level or 0) == 0):
            continue
        if any(alias.name == '*' for alias in node.names):
            conflict = first_unit_conflict(
                source, tree=tree, identity_only=False)
            if isinstance(conflict, Refusal):
                return conflict
            return source, tree
        lines = source.splitlines()
        line = lines[node.lineno - 1]
        if not _units_import_line_takes_name(node, line):
            continue
        if name in {alias.asname or alias.name for alias in node.names}:
            return source, tree
        lines[node.lineno - 1] = line.rstrip() + f', {name}'
        text = _join(source, lines)
        return text, ast.parse(text)
    after = _last_import_line(tree)
    lines = source.splitlines()
    block = f'from kenforma.units import {name}'
    if after <= 0:
        new = [block, ''] + lines
    else:
        insert = [block]
        if after <= len(lines) and lines[after - 1].strip():
            insert = [''] + insert
        new = lines[:after] + insert + lines[after:]
    text = _join(source, new)
    return text, ast.parse(text)


def _bind_unit_expr(source: str, tree, canonical: str):
    """``(source, tree, expr)`` with ``inch`` or ``u.inch`` legal in ``source``."""
    imported = _imported_names(tree)
    if canonical in imported:
        return source, tree, canonical
    alias = _units_module_alias(tree)
    if alias:
        return source, tree, f'{alias}.{canonical}'
    bound = _ensure_named_unit(source, tree, canonical)
    if isinstance(bound, Refusal):
        return bound
    source, tree = bound
    return source, tree, canonical


def list_sketches(source: str, part=None) -> tuple[SketchOption, ...]:
    """``@part.sketch`` functions in source order, labelled from the last run."""
    tree = _parse(source)
    if isinstance(tree, Refusal):
        return ()
    owner = _part_name(tree)
    if owner is None:
        return ()
    live_by_fn = {}
    for feature in getattr(part, 'features', ()) or ():
        if not is_user_sketch(feature):
            continue
        function = str((getattr(feature, 'params', None) or {}).get('function') or '')
        if function:
            live_by_fn[function] = str(getattr(feature, 'name', '') or function)
    rows = []
    for node in sketch_defs(tree, owner):
        token = str(getattr(node, 'name', '') or '')
        lineno = int(getattr(node, 'lineno', 0) or 0)
        if not token or lineno < 1:
            continue
        rows.append(SketchOption(
            token=token,
            lineno=lineno,
            name=live_by_fn.get(token, token),
        ))
    return tuple(rows)


def list_named_faces(part) -> tuple[str, ...]:
    """Identifiers from ``Part.named_faces()``."""
    if part is None:
        return ()
    getter = getattr(part, 'named_faces', None)
    if not callable(getter):
        return ()
    names = []
    for face in getter() or ():
        ident = str(getattr(face, 'identifier', '') or '')
        if ident:
            names.append(ident)
    return tuple(names)


def list_reference_points(part) -> tuple[str, ...]:
    """Names from ``Part.reference_points`` (a property, not a method)."""
    if part is None:
        return ()
    getter = getattr(part, 'reference_points', None)
    points = getter() if callable(getter) else getter
    names = []
    for point in points or ():
        name = str(getattr(point, 'name', '') or '')
        if name:
            names.append(name)
    return tuple(names)


def list_solid_bodies(part) -> tuple[str, ...]:
    """Feature names ``up_to_body`` can target on this part."""
    if part is None:
        return ()
    from kenforma.part.active import _NON_SOLID_KINDS

    names = []
    for feature in getattr(part, 'features', ()) or ():
        kind = str(getattr(feature, 'kind', '') or '')
        name = str(getattr(feature, 'name', '') or '')
        if not name or kind in _NON_SOLID_KINDS:
            continue
        names.append(name)
    return tuple(names)


def target_owned(part, *, face='', vertex='', body='') -> Optional[str]:
    """A refusal sentence when the named target is not on ``part``."""
    if face and face not in list_named_faces(part):
        return NEED_FACE
    if vertex and vertex not in list_reference_points(part):
        return NEED_VERTEX
    if body and body not in list_solid_bodies(part):
        return NEED_BODY
    return None


def exclusive_target_error(spec: ConditionsSpec) -> Optional[str]:
    """One termination only — face, vertex, or body."""
    filled = tuple(filter(None, (
        spec.up_to_face.strip() if spec.end == END_UP_TO_FACE else '',
        spec.up_to_vertex.strip() if spec.end == END_UP_TO_VERTEX else '',
        spec.up_to_body.strip() if spec.end == END_UP_TO_BODY else '',
    )))
    extras = []
    if spec.end != END_UP_TO_FACE and spec.up_to_face.strip():
        extras.append('face')
    if spec.end != END_UP_TO_VERTEX and spec.up_to_vertex.strip():
        extras.append('vertex')
    if spec.end != END_UP_TO_BODY and spec.up_to_body.strip():
        extras.append('body')
    if spec.end in _UP_TO_ENDS and extras:
        return EXCLUSIVE_TARGETS
    if spec.end in _UP_TO_ENDS and len(filled) != 1:
        if spec.end == END_UP_TO_FACE:
            return NEED_FACE
        if spec.end == END_UP_TO_VERTEX:
            return NEED_VERTEX
        return NEED_BODY
    return None


def validate_spec(spec: ConditionsSpec, *, part=None) -> Optional[Refusal]:
    """Refuse exclusive-target, ownership, NaN, and thickness errors."""
    if spec.kind not in (KIND_BOSS, KIND_CUT):
        return Refusal('Choose Boss or Cut.', UNCHANGED)
    if not spec.sketch_token or int(spec.sketch_lineno or 0) < 1:
        return Refusal(NEED_SKETCH, UNCHANGED)
    if not end_supported(spec.kind, spec.end):
        return Refusal(TWO_DIRECTION_CUT, UNCHANGED)
    if spec.direction not in DIRECTIONS:
        return Refusal(
            f'Direction must be one of {", ".join(DIRECTIONS)}.', UNCHANGED)
    if spec.thin_dir not in THIN_DIRS:
        return Refusal(
            "Thin direction must be 'both', 'inward', or 'outward'.",
            UNCHANGED)
    if spec.draft_dir not in DRAFT_DIRS:
        return Refusal(
            "Draft direction must be 'outward' or 'inward'.", UNCHANGED)

    exclusive = exclusive_target_error(spec)
    if exclusive:
        return Refusal(exclusive, UNCHANGED)
    owned = target_owned(
        part,
        face=spec.up_to_face if spec.end == END_UP_TO_FACE else '',
        vertex=spec.up_to_vertex if spec.end == END_UP_TO_VERTEX else '',
        body=spec.up_to_body if spec.end == END_UP_TO_BODY else '',
    )
    if owned:
        return Refusal(owned, UNCHANGED)

    if spec.end in (END_BLIND, END_MIDPLANE):
        if parse_finite(spec.depth, positive=True) is None:
            return Refusal(NEED_POSITIVE_DEPTH, UNCHANGED)
    if spec.end == END_TWO_DIRECTION:
        d1 = parse_finite(spec.depth_1, positive=True)
        d2 = parse_finite(spec.depth_2, positive=True)
        if spec.depth_1 is not None and d1 is None:
            return Refusal(NEED_TWO_DIRECTION_DEPTH, UNCHANGED)
        if spec.depth_2 is not None and d2 is None:
            return Refusal(NEED_TWO_DIRECTION_DEPTH, UNCHANGED)
        if d1 is None and d2 is None:
            return Refusal(NEED_POSITIVE_DEPTH, UNCHANGED)
    if spec.end in _UP_TO_ENDS and spec.offset is not None:
        if parse_finite(spec.offset) is None:
            return Refusal(NEED_FINITE, UNCHANGED)

    thin_on = bool(spec.thin) or (
        spec.kind == KIND_CUT and spec.thickness is not None)
    if thin_on:
        if parse_finite(spec.thickness, positive=True) is None:
            return Refusal(NEED_POSITIVE_THICKNESS, UNCHANGED)
        if spec.kind == KIND_CUT and spec.end in _UP_TO_ENDS:
            return Refusal(THIN_WITH_UP_TO, UNCHANGED)
    if spec.draft is not None:
        angle = parse_finite(spec.draft)
        if angle is None:
            return Refusal(NEED_FINITE_DRAFT, UNCHANGED)
        if spec.angle_unit in ('radian', 'rad'):
            if abs(angle) >= math.pi / 2:
                return Refusal(NEED_FINITE_DRAFT, UNCHANGED)
        elif abs(angle) >= 90.0:
            return Refusal(NEED_FINITE_DRAFT, UNCHANGED)
    return None


def format_conditions_call(part: str, spec: ConditionsSpec) -> str:
    """The ``part.extrude`` / ``part.cut_extrude`` text this command writes."""
    length = spec.length_unit or 'mm'
    angle = spec.angle_unit or 'degree'
    args = [spec.sketch_token]
    method = 'cut_extrude' if spec.kind == KIND_CUT else 'extrude'

    if spec.end == END_BLIND:
        args.append(f'depth={_qty(spec.depth, length)}')
    elif spec.end == END_MIDPLANE:
        args.append(f'depth={_qty(spec.depth, length)}')
        args.append('symmetric=True')
    elif spec.end == END_TWO_DIRECTION:
        if spec.depth_1 is not None:
            args.append(f'depth_1={_qty(spec.depth_1, length)}')
        if spec.depth_2 is not None:
            args.append(f'depth_2={_qty(spec.depth_2, length)}')
    elif spec.end == END_UP_TO_FACE:
        args.append(f'up_to={part}.face({spec.up_to_face.strip()!r})')
        args.extend(_offset_arg(spec.offset, length))
    elif spec.end == END_UP_TO_VERTEX:
        args.append(f'up_to_vertex={spec.up_to_vertex.strip()!r}')
        args.extend(_offset_arg(spec.offset, length))
    elif spec.end == END_UP_TO_BODY:
        args.append(f'up_to_body={spec.up_to_body.strip()!r}')
        args.extend(_offset_arg(spec.offset, length))

    default_dir = default_direction(spec.kind)
    if spec.direction and spec.direction != default_dir:
        args.append(f'direction={spec.direction!r}')

    if spec.kind == KIND_BOSS and spec.thin:
        args.append('thin=True')
        args.append(f'thickness={_qty(spec.thickness, length)}')
        if spec.thin_dir and spec.thin_dir != DEFAULT_BOSS_THIN_DIR:
            args.append(f'thin_dir={spec.thin_dir!r}')
    elif spec.kind == KIND_CUT and spec.thin:
        args.append(f'thin={_qty(spec.thickness, length)}')
        if spec.thin_dir and spec.thin_dir != DEFAULT_CUT_THIN_DIR:
            args.append(f'thin_dir={spec.thin_dir!r}')

    if spec.draft is not None:
        args.append(f'draft={_qty(spec.draft, angle)}')
        if spec.draft_dir and spec.draft_dir != DEFAULT_DRAFT_DIR:
            args.append(f'draft_dir={spec.draft_dir!r}')

    if spec.name.strip():
        args.append(f'name={spec.name.strip()!r}')
    return f'{part}.{method}({", ".join(args)})'


def _source_number(magnitude) -> str:
    """Shortest round-trip form for a source literal. Never four-decimal rounding."""
    return repr(float(magnitude))


def _qty(magnitude, unit: str) -> str:
    return f'{_source_number(magnitude)} * {unit}'


def _offset_arg(offset, unit: str) -> list[str]:
    if offset is None:
        return []
    if float(offset) == 0.0:
        return ['offset=0']
    return [f'offset={_qty(offset, unit)}']


def apply_conditions(source: str, spec: ConditionsSpec, *, part=None
                     ) -> 'SourceEdit | Refusal':
    """Write one end-condition call, or refuse without mutating ``source``."""
    original = source
    refused = validate_spec(spec, part=part)
    if refused is not None:
        return refused

    tree = _parse(source)
    if isinstance(tree, Refusal):
        return tree
    owner = _part_name(tree)
    if owner is None:
        return Refusal(NO_PART, UNCHANGED)

    defs = sketch_defs(tree, owner)
    matches = [
        node for node in defs
        if int(getattr(node, 'lineno', 0) or 0) == int(spec.sketch_lineno)
        and str(getattr(node, 'name', '') or '') == spec.sketch_token
    ]
    if len(matches) != 1:
        return Refusal(NEED_SKETCH, UNCHANGED)

    length_canon = _canonical_length_name(
        spec.length_unit or document_length_unit(original, part))
    bound_len = _bind_unit_expr(source, tree, length_canon)
    if isinstance(bound_len, Refusal):
        return bound_len
    source, tree, length_expr = bound_len
    angle_expr = spec.angle_unit or document_angle_unit(original, part)
    if spec.draft is not None:
        angle_canon = _canonical_angle_name(angle_expr)
        bound_ang = _bind_unit_expr(source, tree, angle_canon)
        if isinstance(bound_ang, Refusal):
            return bound_ang
        source, tree, angle_expr = bound_ang
    spec = replace(spec, length_unit=length_expr, angle_unit=angle_expr)
    after = max(_last_part_line(tree, owner), int(spec.sketch_lineno))
    if after <= 0:
        return Refusal(NO_PART, UNCHANGED)

    block = format_conditions_call(owner, spec)
    lines = source.split('\n')
    new = block.split('\n')
    if after > 0 and after <= len(lines) and lines[after - 1].strip():
        new = [''] + new
    out = lines[:after] + new + lines[after:]
    call_line = after + 1 + (1 if new and new[0] == '' else 0)
    text = '\n'.join(out)
    if source.endswith('\n') and not text.endswith('\n'):
        text += '\n'

    checked = _kernel_refusal(text, spec)
    if checked is not None:
        return checked

    shown = spec.sketch_name or spec.sketch_token
    verb = 'Cut' if spec.kind == KIND_CUT else 'Extruded'
    return SourceEdit(
        text=text,
        call_line=call_line,
        summary=f'{verb} {shown}',
        base=original,
    )


def _kernel_refusal(text: str, spec: ConditionsSpec) -> Optional[Refusal]:
    """Run the public API on the proposed file. OCC-missing up_to_body is ok."""
    from kenforma.units import execute_kenforma_source

    try:
        execute_kenforma_source(text)
    except Exception as exc:
        message = str(exc)
        if spec.end == END_UP_TO_BODY and _is_occ_gap(message):
            return None
        return Refusal(message or UNCHANGED, UNCHANGED)
    return None


def _is_occ_gap(message: str) -> bool:
    lowered = (message or '').lower()
    return any(marker in lowered for marker in _OCC_MARKERS)


def window_is_assembly(window) -> bool:
    result = getattr(window, '_mate_result', None)
    return getattr(result, 'assembly', None) is not None


def conditions_disabled_reason(window) -> str:
    """Grey-row sentence. Empty when the command can run."""
    if window is None:
        return ''
    if window_is_assembly(window):
        return ASSEMBLY_REFUSAL
    return ''


def conditions_command_enabled(window) -> bool:
    return not conditions_disabled_reason(window)


def current_source(window) -> str:
    editor = getattr(window, '_editor', None)
    getter = getattr(editor, 'text', None)
    if callable(getter):
        return str(getter() or '')
    return ''


def apply_conditions_to_window(window, spec: ConditionsSpec
                               ) -> 'SourceEdit | Refusal':
    """One ``_replace_feature_source`` write on the shared feature-undo stack."""
    if window_is_assembly(window):
        refused = Refusal(ASSEMBLY_REFUSAL, UNCHANGED)
        _show_window_error(window, refused)
        return refused
    source = current_source(window)
    part = getattr(window, '_last_part', None)
    edit = apply_conditions(source, spec, part=part)
    if isinstance(edit, Refusal):
        _show_window_error(window, edit)
        return edit
    prior_dirty = bool(getattr(window, '_dirty', False))
    replace_fn = getattr(window, '_replace_feature_source', None)
    wrote = False
    if callable(replace_fn):
        ok = replace_fn(edit.text, label=edit.summary)
        if not ok:
            refused = Refusal(UNCHANGED)
            _show_window_error(window, refused)
            return refused
        wrote = True
    else:
        editor = getattr(window, '_editor', None)
        writer = getattr(editor, 'replace_spans', None)
        if callable(writer):
            from kenforma.ui.hole_emit import replacement_span
            from kenforma.ui.source_undo import apply_replace_spans
            span = replacement_span(source, edit.text)
            if span is not None:
                stack = getattr(window, '_feature_source_undo', lambda: None)()
                apply_replace_spans(
                    writer, [span], label=edit.summary, source_undo=stack)
                wrote = True
        elif editor is not None and hasattr(editor, 'setText'):
            editor.setText(edit.text)
            wrote = True
    if hasattr(window, '_dirty'):
        window._dirty = True
    update = getattr(window, '_update_title', None)
    if callable(update):
        update()
    outcome = run_after_edit(window)
    if outcome.should_roll_back:
        if wrote:
            restored = try_roll_back_edit(
                window, source, edit.text,
                prior_dirty=prior_dirty, rebuild=True)
            if not restored:
                refused = Refusal(ROLLBACK_EDIT_KEPT, outcome.message)
                show_kept_edit(window, refused)
                return refused
        refused = Refusal(UNCHANGED, outcome.message)
        _show_window_error(window, refused)
        return refused
    go = getattr(getattr(window, '_editor', None), 'go_to_line', None)
    if callable(go) and edit.call_line:
        go(edit.call_line)
    return edit


def _show_window_error(window, refused: Refusal) -> None:
    bar = getattr(window, '_statusbar', None)
    show = getattr(bar, 'show_error', None)
    if callable(show):
        show(str(refused))


def bind_extrude_conditions(window):
    """Zero-arg palette trigger for Extrude with End Conditions."""

    def _open():
        from kenforma.ui.product_extrude_conditions_dialog import (
            open_conditions_dialog,
        )
        open_conditions_dialog(window, kind=KIND_BOSS)
    return _open


def bind_cut_conditions(window):
    """Zero-arg palette trigger for Cut with End Conditions."""

    def _open():
        from kenforma.ui.product_extrude_conditions_dialog import (
            open_conditions_dialog,
        )
        open_conditions_dialog(window, kind=KIND_CUT)
    return _open


def schematic_description(spec: ConditionsSpec) -> str:
    """Plain-language caption for the isolated schematic widget."""
    end_label = dict(END_LABELS).get(spec.end, spec.end)
    side = 'Cut' if spec.kind == KIND_CUT else 'Boss'
    bits = [side, end_label, spec.direction]
    if spec.end in (END_BLIND, END_MIDPLANE):
        depth = parse_finite(spec.depth, positive=True)
        if depth is not None:
            bits.append(f'{format_magnitude(depth)} {spec.length_unit}')
    if spec.thin:
        bits.append('thin')
    angle = parse_finite(spec.draft)
    if angle is not None and angle != 0.0:
        direction = spec.draft_dir
        if angle < 0.0:
            if direction == 'outward':
                direction = 'inward'
            elif direction == 'inward':
                direction = 'outward'
        bits.append(f'draft {direction}')
    return f'{SCHEMATIC_CAPTION} ({", ".join(bits)})'


__all__ = (
    'ASSEMBLY_REFUSAL',
    'ConditionsSpec',
    'CUT_CONDITIONS_KEYWORDS',
    'DEFAULT_DRAFT_DEG',
    'DIRECTIONS',
    'DRAFT_DIRS',
    'END_BLIND',
    'END_LABELS',
    'END_MIDPLANE',
    'END_TWO_DIRECTION',
    'END_UP_TO_BODY',
    'END_UP_TO_FACE',
    'END_UP_TO_VERTEX',
    'EXCLUSIVE_TARGETS',
    'EXTRUDE_CONDITIONS_KEYWORDS',
    'KEY_CUT_CONDITIONS',
    'KEY_EXTRUDE_CONDITIONS',
    'KIND_BOSS',
    'KIND_CUT',
    'NEED_FACE',
    'NEED_FINITE',
    'NEED_POSITIVE_DEPTH',
    'NEED_TWO_DIRECTION_DEPTH',
    'NEED_POSITIVE_THICKNESS',
    'NEED_SKETCH',
    'NEED_VERTEX',
    'NEED_BODY',
    'PREVIEW_CAPTION',
    'SCHEMATIC_CAPTION',
    'STALE_SOURCE',
    'SketchOption',
    'THIN_DIRS',
    'THIN_WITH_UP_TO',
    'TITLE_CUT_CONDITIONS',
    'TITLE_EXTRUDE_CONDITIONS',
    'TWO_DIRECTION_CUT',
    'UNCHANGED',
    'apply_conditions',
    'apply_conditions_to_window',
    'bind_cut_conditions',
    'bind_extrude_conditions',
    'conditions_command_enabled',
    'conditions_disabled_reason',
    'current_source',
    'default_depth',
    'default_direction',
    'default_draft',
    'default_thin_dir',
    'default_thickness',
    'document_angle_unit',
    'document_length_unit',
    'end_supported',
    'format_conditions_call',
    'list_named_faces',
    'list_reference_points',
    'list_sketches',
    'list_solid_bodies',
    'parse_finite',
    'schematic_description',
    'validate_spec',
)
