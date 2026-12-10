"""
kenforma.ui.hole_emit
=====================
Turn a :class:`~kenforma.ui.hole_place.HolePlacement` into a diff in
the ``.kenforma`` file.

No Qt. The viewport is an editor for the file, never a second model, so
a hole the user placed on a face ends as ``part.hole(...)`` in the
source. A tapped hole writes ``hand='right'|'left'`` (Kernel Wave
192 / ``thread_hand`` stamp). Nothing is held in memory for the
file to catch up with.

Where the text goes
-------------------
Beside the last existing ``part.*`` feature call, or just after
``part = Part(...)`` when the file has none yet. The plane is always
``part.plane_from_face('Boss.top')`` — the handle, not a guessed OCC
id — matching sketch-on-face.

What it refuses
---------------
Text surgery on a file we do not understand is how an editor eats
someone's work, so this module refuses rather than guesses:

- source that does not parse;
- no ``Part`` in the file;
- no face handle on the placement.

Every refusal names the fix, and nothing is written when one fires.
"""

from __future__ import annotations

import ast
import math
from dataclasses import dataclass, replace

from kenforma.ui.hole_place import (
    HolePlacement, is_slot_kind, parse_finite_number,
)
from kenforma.ui.picking import Refusal
from kenforma.ui._source_rewrite import finish_candidate
from kenforma.ui.sketch_emit import (
    SourceEdit,
    _ensure_angle_unit,
    _ensure_length_unit,
    _parse,
    _part_name,
)

_LENGTH_CANON = {
    'mm': 'mm', 'cm': 'cm',
    'm': 'm', 'meter': 'm',
    'inch': 'inch', 'in': 'inch',
    'ft': 'ft', 'yard': 'yard',
}
_LENGTH_ATTR = {
    'mm': 'mm', 'cm': 'cm', 'm': 'meter', 'meter': 'meter',
    'inch': 'inch', 'in': 'inch',
    'ft': 'ft', 'yard': 'yard',
}
_M_PER = {
    'mm': 0.001,
    'cm': 0.01,
    'm': 1.0,
    'inch': 0.0254,
    'ft': 0.3048,
    'yard': 0.9144,
}
_ANGLE_CANON = {
    'degree': 'degree', 'deg': 'degree',
    'radian': 'radian', 'rad': 'radian',
}

AMBIGUOUS_UNITS = (
    'This file binds more than one length unit. '
    'Hole Wizard will not guess which to write.')
AMBIGUOUS_UNITS_FIX = (
    'Import a single length unit, or use one qualified spelling '
    '(inch or u.inch) consistently.')
CONVERT_UNITS = (
    'Cannot convert length {src!r} to the document unit {dst!r}.')
CONVERT_UNITS_FIX = (
    'Use a length unit Hole Wizard knows (mm, cm, m, inch, ft, yard).')
ROUND_TRIP = 'Cannot write {value} without rounding it away.'
ROUND_TRIP_FIX = (
    'Lengths serialize with Python float repr so an accepted '
    'value round-trips. Use a finite magnitude.')


def apply_placement(source: str, placement: HolePlacement
                    ) -> 'SourceEdit | Refusal':
    """Write ``placement`` into ``source``, or say why it cannot be written."""
    if placement is None or not getattr(placement, 'face', ''):
        return Refusal(
            'No face to sit the hole on.',
            'Right-click a planar face and choose Place hole.')

    original = source
    tree = _parse(source)
    if isinstance(tree, Refusal):
        return tree

    part = _part_name(tree)
    if part is None:
        return Refusal(
            'This file has no Part to add a hole to.',
            'Holes belong in the part file — the one with '
            'part = Part(...) — not in an assembly.')

    from kenforma.ui._source_rewrite import detect_document_units as shared_detect
    shared = shared_detect(source)
    if shared.parse_error is not None:
        return shared.parse_error
    detected = _detect_document_units(tree)
    if detected.ambiguous or shared.ambiguous:
        return Refusal(AMBIGUOUS_UNITS, AMBIGUOUS_UNITS_FIX)

    length_name, length_spelling, source, tree = _bound_length(
        source, tree, detected)
    converted = _placement_in_document_units(placement, length_name)
    if isinstance(converted, Refusal):
        return converted
    refused = _refuse_slot_write(converted, length_name)
    if refused is not None:
        return refused
    angle_kind, angle_spelling, source, tree = _bound_angle(
        source, tree, detected, converted)
    after = _last_part_line(tree, part)
    if after <= 0:
        return Refusal(
            f'{part} = Part(...) was not found as a top-level assignment.',
            'Give the Part its own variable, then place the hole.')

    try:
        block = '\n\n'.join(
            call_text(part, one, length_spelling,
                      angle_unit=angle_spelling, angle_kind=angle_kind)
            for one in _expanded(converted)
        )
    except ValueError as exc:
        return Refusal(str(exc), ROUND_TRIP_FIX)
    lines = source.split('\n')
    new = block.split('\n')
    if after > 0 and after <= len(lines) and lines[after - 1].strip():
        new = [''] + new
    out = lines[:after] + new + lines[after:]
    call_line = after + 1 + (1 if new and new[0] == '' else 0)
    text = '\n'.join(out)
    if source.endswith('\n') and not text.endswith('\n'):
        text += '\n'
    finished = finish_candidate(
        original, text, call_line=call_line,
        summary=f"Placed {placement.kind} {placement.size} hole on "
                f"{placement.face}",
    )
    if isinstance(finished, Refusal):
        return finished
    return SourceEdit(
        text=finished.text,
        call_line=call_line,
        summary=finished.summary,
        base=original,
    )


def call_text(part: str, placement: HolePlacement, unit: str,
              *, angle_unit: str = 'degree', angle_kind: str = '') -> str:
    """The ``part.hole(...)`` call, in the shipped examples' spelling."""
    cx, cy = placement.center
    size_line = _size_keyword(placement, unit)
    lines = [
        f'{part}.hole(',
        f'    plane={part}.plane_from_face({placement.face!r}),',
        f'    center=({_qty(cx, unit)}, {_qty(cy, unit)}),',
        f'    kind={placement.kind!r},',
        f'    {size_line},',
        f'    through={placement.through!r},',
    ]
    if placement.depth is not None:
        lines.append(f'    depth={_qty(placement.depth, unit)},')
    if is_slot_kind(placement.kind):
        lines.append(f'    length={_qty(float(placement.length), unit)},')
        angle = 0.0 if placement.angle is None else float(placement.angle)
        if angle != 0.0:
            kind = angle_kind or _kind_of_units_attr(angle_unit)
            lines.append(f'    angle={_angle_qty(angle, angle_unit, kind)},')
    fit = _fit_keyword(placement)
    if fit:
        lines.append(f'    fit={fit!r},')
    if placement.thread:
        lines.append(f'    thread={placement.thread!r},')
    # Kernel Wave 192: hand= on the thread feature. Default right
    # is still written on a tap so the stamp is explicit; a
    # clearance hole omits it unless the form asked for left.
    if placement.kind == 'tapped' or placement.hand == 'left':
        lines.append(f'    hand={placement.hand!r},')
    # Blank stays off the call so the kernel auto-names, the same
    # as a place that never asked. A typed name is pinned.
    if getattr(placement, 'name', ''):
        lines.append(f'    name={placement.name!r},')
    lines.append(')')
    return '\n'.join(lines)


def _refuse_slot_write(placement: HolePlacement, unit: str) -> 'Refusal | None':
    """Refuse combinations ``Part.hole`` will not accept, before a write."""
    for one in _expanded(placement):
        refused = _refuse_one(one, unit)
        if refused is not None:
            return refused
    return None


def _refuse_one(placement: HolePlacement, unit: str) -> 'Refusal | None':
    kind = placement.kind
    if not is_slot_kind(kind):
        return None
    length = placement.length
    if length is None or not math.isfinite(float(length)) or float(length) <= 0.0:
        return Refusal(
            'A slot needs a positive centre-to-centre length '
            f'in {unit}.',
            'Length is spacing between the two bore centres, '
            'not the overall stadium length.')
    if placement.angle is not None and not math.isfinite(float(placement.angle)):
        return Refusal(
            'Slot angle must be a finite number of degrees.',
            'Angle is measured from the face +X (U) axis.')
    if not placement.through and placement.depth is None:
        return Refusal(
            f'A blind slot needs a depth in {unit}.',
            'Check Through, or type a positive depth.')
    size_line = _try_size_keyword(placement, unit)
    if isinstance(size_line, Refusal):
        return size_line
    return None


def _size_keyword(placement: HolePlacement, unit: str) -> str:
    got = _try_size_keyword(placement, unit)
    if isinstance(got, Refusal):
        raise ValueError(got.message)
    return got


def _try_size_keyword(placement: HolePlacement, unit: str):
    """``size='M8'`` or a document-unit quantity. Never a typed expression."""
    raw = str(placement.size or '').strip()
    if not is_slot_kind(placement.kind):
        return f'size={raw!r}'
    if not raw:
        return Refusal(
            'Hole size is empty.',
            'Pick a chart size, or type a positive bore diameter.')
    if _is_chart_size(raw, placement.kind, placement.fit):
        return f'size={raw!r}'
    custom = parse_finite_number(raw)
    if custom is None or custom <= 0.0:
        return Refusal(
            f'{raw!r} is not a chart size or a positive bore diameter.',
            'Use a fastener size (M8, 1/4-20) or a number in '
            f'{unit}. Typed expressions are not written.')
    if placement.kind != 'slot':
        return Refusal(
            'A custom bore diameter is only valid for Simple or Slot.',
            'Counterbore Slot and Countersink Slot need a chart size.')
    return f'size={_qty(custom, unit)}'


def _is_chart_size(size: str, kind: str, fit) -> bool:
    try:
        from kenforma.hole import hole_spec
        hole_spec(size, kind=kind, fit=None if kind == 'tapped' else fit)
    except (TypeError, ValueError):
        return False
    return True


def document_length_unit(source: str) -> str | None:
    """Canonical length unit the document binds, or None if none/ambiguous.

    Sees both ``from kenforma.units import inch`` and
    ``import kenforma.units as u`` with ``u.inch``. The Place-hole
    dialog uses this so the form is labelled in the same unit emit
    will write.
    """
    tree = _parse(source)
    if isinstance(tree, Refusal):
        return None
    detected = _detect_document_units(tree)
    if detected.ambiguous or not detected.length_name:
        return None
    return detected.length_name


def _canonical_length(name: str) -> str:
    """Kind of a unit *name* (dialog / UnitSystem strings), not a local alias."""
    token = str(name or '').strip().lower().rsplit('.', 1)[-1]
    return _LENGTH_CANON.get(token, '')


def _canonical_angle(name: str) -> str:
    """Kind of a unit *name* (dialog / UnitSystem strings), not a local alias."""
    token = str(name or '').strip().lower().rsplit('.', 1)[-1]
    return _ANGLE_CANON.get(token, '')


def _kind_of_units_attr(name: str) -> str:
    """Canonical kind of a ``kenforma.units`` export, never a local alias.

    ``from kenforma.units import radian as a`` is radian; ``degree as rad``
    is degree. Looking up the bound name ``a`` / ``rad`` on the module
    would guess the wrong kind.
    """
    import kenforma.units as units

    token = str(name or '').strip().rsplit('.', 1)[-1]
    if not token or not token.isidentifier():
        return ''
    obj = getattr(units, token, None)
    if obj is None:
        return ''
    if obj is units.degree or obj is units.deg:
        return 'degree'
    if obj is units.radian:
        return 'radian'
    for canon, attr in (
        ('mm', 'mm'), ('cm', 'cm'), ('m', 'meter'),
        ('inch', 'inch'), ('ft', 'ft'), ('yard', 'yard'),
    ):
        if obj is getattr(units, attr):
            return canon
    return ''


def _magnitude_text(value: float) -> str:
    """Exact float round-trip. Refuse rather than 4-decimal rounding."""
    number = float(value)
    if not math.isfinite(number):
        raise ValueError(ROUND_TRIP.format(value=value))
    text = repr(number)
    try:
        roundtrip = float(text)
    except ValueError as exc:
        raise ValueError(ROUND_TRIP.format(value=value)) from exc
    if roundtrip != number:
        raise ValueError(ROUND_TRIP.format(value=value))
    return text


def _qty(value: float, spelling: str) -> str:
    from kenforma.ui._source_rewrite import quantity_text

    fragment = quantity_text(value, spelling)
    if isinstance(fragment, Refusal):
        raise ValueError(fragment.message)
    return fragment


def _angle_qty(angle_deg: float, spelling: str, kind: str = '') -> str:
    """Serialize dialog degrees into ``kind``, written with ``spelling``.

    ``kind`` is the kenforma.units export (degree / radian), not the
    local alias. ``from kenforma.units import radian as a`` converts
    30° into radians and emits ``* a``; ``degree as rad`` keeps degrees
    and emits ``* rad``.
    """
    if kind == 'radian':
        value = math.radians(float(angle_deg))
    else:
        value = float(angle_deg)
    return _qty(value, spelling)


def _expr_spelling(node) -> str:
    if isinstance(node, ast.Name):
        return node.id
    if isinstance(node, ast.Attribute):
        base = _expr_spelling(node.value)
        return f'{base}.{node.attr}' if base else node.attr
    return ''


def _units_module_aliases(tree) -> tuple[str, ...]:
    aliases: list[str] = []
    for node in tree.body:
        if isinstance(node, ast.Import):
            for alias in node.names:
                if alias.name == 'kenforma.units':
                    aliases.append(alias.asname or 'kenforma.units')
                elif alias.name == 'kenforma':
                    aliases.append('kenforma.units')
        elif (isinstance(node, ast.ImportFrom)
                and node.module == 'kenforma'
                and (node.level or 0) == 0):
            for alias in node.names:
                if alias.name == 'units':
                    aliases.append(alias.asname or 'units')
    return tuple(dict.fromkeys(aliases))


def _units_importfrom(tree) -> dict[str, str]:
    """``original_name → local spelling`` for ``from kenforma.units import``."""
    out: dict[str, str] = {}
    for node in tree.body:
        if not (isinstance(node, ast.ImportFrom)
                and node.module == 'kenforma.units'
                and (node.level or 0) == 0):
            continue
        for alias in node.names:
            if alias.name == '*':
                continue
            out[alias.name] = alias.asname or alias.name
    return out


def _unitsystem_hints(tree) -> tuple[str, str]:
    length, angle = '', ''
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        func = node.func
        is_us = (
            (isinstance(func, ast.Name) and func.id == 'UnitSystem')
            or (isinstance(func, ast.Attribute) and func.attr == 'UnitSystem')
        )
        if not is_us:
            continue
        if node.args:
            arg0 = node.args[0]
            if isinstance(arg0, ast.Constant) and isinstance(arg0.value, str):
                length = _canonical_length(arg0.value) or length
            if len(node.args) > 1:
                arg1 = node.args[1]
                if isinstance(arg1, ast.Constant) and isinstance(arg1.value, str):
                    angle = _canonical_angle(arg1.value) or angle
        for kw in node.keywords:
            if not isinstance(kw.value, ast.Constant):
                continue
            if not isinstance(kw.value.value, str):
                continue
            if kw.arg == 'length':
                length = _canonical_length(kw.value.value) or length
            elif kw.arg == 'angle':
                angle = _canonical_angle(kw.value.value) or angle
    return length, angle


def _record_unit(hits: dict[str, str], canonical: str, spelling: str) -> None:
    if not canonical or not spelling:
        return
    prior = hits.get(canonical)
    if prior is None:
        hits[canonical] = spelling
        return
    if prior != spelling and '.' not in prior and '.' in spelling:
        hits[canonical] = spelling


def _record_imported(length_hits: dict[str, str], angle_hits: dict[str, str],
                     original: str, spelling: str) -> None:
    """Bind ``spelling`` under the export's length or angle kind, not both."""
    kind = _kind_of_units_attr(original)
    if kind in _M_PER:
        _record_unit(length_hits, kind, spelling)
    elif kind in ('degree', 'radian'):
        _record_unit(angle_hits, kind, spelling)


@dataclass(frozen=True)
class _DocumentUnits:
    length_name: str = ''
    length_spelling: str = ''
    angle_name: str = ''
    angle_spelling: str = ''
    units_alias: str = ''
    ambiguous: bool = False
    reason: str = ''


def _detect_document_units(tree) -> _DocumentUnits:
    """Bound length/angle spellings. Ambiguous when two length units bind."""
    aliases = _units_module_aliases(tree)
    imported = _units_importfrom(tree)
    length_hits: dict[str, str] = {}
    angle_hits: dict[str, str] = {}
    for original, local in imported.items():
        _record_imported(length_hits, angle_hits, original, local)
    alias_set = set(aliases)
    for node in ast.walk(tree):
        if not isinstance(node, ast.Attribute):
            continue
        base = _expr_spelling(node.value)
        if base not in alias_set:
            continue
        spelling = f'{base}.{node.attr}'
        _record_imported(length_hits, angle_hits, node.attr, spelling)
    alias = aliases[0] if aliases else ''
    if len(length_hits) > 1:
        shown = ', '.join(sorted(length_hits))
        return _DocumentUnits(
            units_alias=alias,
            ambiguous=True,
            reason=f'{AMBIGUOUS_UNITS} Bound: {shown}.',
        )
    length_name, length_spelling = '', ''
    if length_hits:
        length_name, length_spelling = next(iter(length_hits.items()))
    else:
        hint_length, _hint_angle = _unitsystem_hints(tree)
        if hint_length:
            for original, local in imported.items():
                if _kind_of_units_attr(original) == hint_length:
                    length_name, length_spelling = hint_length, local
                    break
            if not length_spelling and alias:
                attr = _LENGTH_ATTR.get(hint_length, hint_length)
                length_name = hint_length
                length_spelling = f'{alias}.{attr}'
    angle_name, angle_spelling = '', ''
    if 'degree' in angle_hits:
        angle_name, angle_spelling = 'degree', angle_hits['degree']
    elif 'radian' in angle_hits:
        angle_name, angle_spelling = 'radian', angle_hits['radian']
    elif alias:
        _hint_length, hint_angle = _unitsystem_hints(tree)
        if hint_angle == 'radian':
            angle_name, angle_spelling = 'radian', f'{alias}.radian'
        else:
            angle_name, angle_spelling = 'degree', f'{alias}.degree'
    return _DocumentUnits(
        length_name=length_name,
        length_spelling=length_spelling,
        angle_name=angle_name,
        angle_spelling=angle_spelling,
        units_alias=alias,
    )


def _bound_length(source: str, tree, detected: _DocumentUnits):
    if detected.length_spelling:
        return (detected.length_name, detected.length_spelling, source, tree)
    if detected.units_alias:
        return ('mm', f'{detected.units_alias}.mm', source, tree)
    name, source, tree = _ensure_length_unit(source, tree)
    return name, name, source, tree


def _needs_angle(placement: HolePlacement) -> bool:
    return any(
        is_slot_kind(one.kind) and one.angle not in (None, 0, 0.0)
        for one in _expanded(placement)
    )


def _bound_angle(source: str, tree, detected: _DocumentUnits, placement):
    if not _needs_angle(placement):
        spelling = detected.angle_spelling or 'degree'
        name = detected.angle_name or 'degree'
        return name, spelling, source, tree
    if detected.angle_spelling:
        return (detected.angle_name, detected.angle_spelling, source, tree)
    if detected.units_alias:
        spelling = f'{detected.units_alias}.degree'
        return 'degree', spelling, source, tree
    name, source, tree = _ensure_angle_unit(source, tree)
    return name, name, source, tree


def _placement_in_document_units(placement: HolePlacement, dest_name: str
                                 ) -> 'HolePlacement | Refusal':
    """Convert input-unit magnitudes into the document length unit."""
    src_raw = (getattr(placement, 'unit', '') or '').strip()
    if not src_raw:
        return placement
    src = _canonical_length(src_raw)
    dst = _canonical_length(dest_name) or dest_name
    if not src:
        return Refusal(
            CONVERT_UNITS.format(src=src_raw, dst=dest_name),
            CONVERT_UNITS_FIX)
    if not dst or dst not in _M_PER:
        return Refusal(
            CONVERT_UNITS.format(src=src_raw, dst=dest_name),
            CONVERT_UNITS_FIX)
    if src == dst:
        return placement
    factor = _M_PER[src] / _M_PER[dst]

    def conv(value):
        if value is None:
            return None
        out = float(value) * factor
        if not math.isfinite(out):
            return Refusal(
                ROUND_TRIP.format(value=value),
                ROUND_TRIP_FIX)
        return out

    center = conv(placement.center[0])
    if isinstance(center, Refusal):
        return center
    cy = conv(placement.center[1])
    if isinstance(cy, Refusal):
        return cy
    depth = conv(placement.depth)
    if isinstance(depth, Refusal):
        return depth
    length = conv(placement.length)
    if isinstance(length, Refusal):
        return length
    points = []
    for u, v in tuple(getattr(placement, 'points', ()) or ()):
        cu, cv = conv(u), conv(v)
        if isinstance(cu, Refusal):
            return cu
        if isinstance(cv, Refusal):
            return cv
        points.append((cu, cv))
    size = placement.size
    custom = parse_finite_number(size)
    if (custom is not None and custom > 0.0
            and is_slot_kind(placement.kind)
            and not _is_chart_size(str(size or ''), placement.kind,
                                   placement.fit)):
        converted = conv(custom)
        if isinstance(converted, Refusal):
            return converted
        try:
            size = _magnitude_text(converted)
        except ValueError as exc:
            return Refusal(str(exc), ROUND_TRIP_FIX)
    return replace(
        placement,
        center=(center, cy),
        depth=depth,
        length=length,
        points=tuple(points),
        size=size,
        unit=dst,
    )


def _expanded(placement: HolePlacement):
    """One placement per centre. No ``points`` keeps the single centre.

    A typed name is ``name``, ``name_2``, ``name_3``, … so several
    points do not write the same ``name=`` and fail the Run.
    """
    points = tuple(getattr(placement, 'points', ()) or ())
    if not points:
        return (placement,)
    base = getattr(placement, 'name', '') or ''
    total = len(points)
    expanded = []
    for index, (u, v) in enumerate(points):
        name = base
        if base and total > 1 and index > 0:
            name = f'{base}_{index + 1}'
        expanded.append(replace(
            placement, center=(float(u), float(v)), points=(), name=name))
    return tuple(expanded)


def _fit_keyword(placement: HolePlacement):
    """``fit=`` text, or None when the class is the omitted default."""
    fit = getattr(placement, 'fit', None)
    if fit is None or str(fit).strip() == '':
        return None
    token = str(fit).strip().lower()
    if token == 'custom':
        return None
    if is_slot_kind(placement.kind) and not _is_chart_size(
            str(placement.size or ''), placement.kind, None):
        # Quantity size= accepts only omitted fit or fit='custom'.
        return None
    standard = (getattr(placement, 'standard', '') or '').strip().upper()
    if not standard:
        standard = 'ISO' if str(placement.size).upper().startswith('M') else 'ANSI'
    if standard == 'ISO' and token == 'medium':
        return None
    if standard in ('ANSI', 'UN') and token == 'normal':
        return None
    return token


def replacement_span(before: str, after: str):
    """One ``replace_spans`` edit from a full-buffer rewrite, or None."""
    if before == after:
        return None
    limit = min(len(before), len(after))
    start = 0
    while start < limit and before[start] == after[start]:
        start += 1
    end_before = len(before)
    end_after = len(after)
    while (end_before > start and end_after > start
           and before[end_before - 1] == after[end_after - 1]):
        end_before -= 1
        end_after -= 1
    return (start, end_before, before[start:end_before], after[start:end_after])


def _calls_part(node, part: str) -> bool:
    """True when ``node`` is ``part.something(...)`` (possibly nested)."""
    if not isinstance(node, ast.Call):
        return False
    func = node.func
    if isinstance(func, ast.Attribute) and isinstance(func.value, ast.Name):
        return func.value.id == part
    if isinstance(func, ast.Attribute):
        return _calls_part(func.value, part) if isinstance(func.value, ast.Call) else False
    return False


def _last_part_line(tree, part: str) -> int:
    """1-based end line of the last top-level ``part.*`` call or assignment."""
    last = 0
    for node in tree.body:
        if isinstance(node, ast.Assign):
            if (len(node.targets) == 1
                    and isinstance(node.targets[0], ast.Name)
                    and node.targets[0].id == part
                    and isinstance(node.value, ast.Call)):
                last = max(last, node.end_lineno or node.lineno)
            if _calls_part(node.value, part):
                last = max(last, node.end_lineno or node.lineno)
        elif isinstance(node, ast.Expr) and _calls_part(node.value, part):
            last = max(last, node.end_lineno or node.lineno)
        elif isinstance(node, ast.FunctionDef):
            # A @part.sketch decorator is a fact about the part; the
            # hole still belongs *after* the last solid feature, not
            # inside a sketch function.
            for dec in node.decorator_list:
                if _calls_part(dec, part) or _attr_on(dec, part):
                    last = max(last, node.end_lineno or node.lineno)
    return last


def _attr_on(node, part: str) -> bool:
    """``part.sketch`` as a decorator (Call or Attribute)."""
    if isinstance(node, ast.Call):
        return _attr_on(node.func, part)
    return (isinstance(node, ast.Attribute)
            and isinstance(node.value, ast.Name)
            and node.value.id == part)
