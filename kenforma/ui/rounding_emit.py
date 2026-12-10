"""
kenforma.ui.rounding_emit
=========================
Turn a :class:`~kenforma.ui.rounding_place.RoundingPlacement` into a
diff in the ``.kenforma`` file.

No Qt. The viewport is an editor for the file, never a second model,
so a fillet the user placed on a face or an edge ends as
``part.fillet(...)`` in the source. Nothing is held in memory for
the file to catch up with.

Where the text goes
-------------------
Beside the last existing ``part.*`` feature call, or just after
``part = Part(...)`` when the file has none yet — the same seat
:mod:`kenforma.ui.hole_emit` already uses. The selector is the
named face or ``<face>.edge_<N>`` the pick named; the kernel
resolves it late (K1 §1), so this write does not need OpenCASCADE.
A face means every edge of that face — the K1 whole-face form.

What it refuses
---------------
Text surgery on a file we do not understand is how an editor eats
someone's work, so this module refuses rather than guesses:

- source that does not parse;
- no ``Part`` in the file;
- no face or named-edge handle on the placement;
- a length unit that is ambiguous or unbound.

The Place Fillet / Place Chamfer field labels and this emitter
both call :func:`document_length_unit`, so the unit on the form
is the unit written into the file.

Every refusal names the fix, and nothing is written when one fires.
``name=`` is left off: the kernel auto-names ``Fillet1`` /
``Chamfer1``, and Edit Feature pins the name when it rewrites.
"""

from __future__ import annotations

import ast
import math

from kenforma.ui.dimension_drag import format_magnitude
from kenforma.ui.hole_emit import _last_part_line
from kenforma.ui.picking import Refusal
from kenforma.ui._source_rewrite import (
    finish_candidate,
    quantity_text,
    safe_rewrite,
)
from kenforma.ui.rounding_place import (
    FACE_FILLET_NEEDS_SETS,
    FULL_ROUND_NEEDS_FACES,
    MAGNITUDE_NOT_WRITABLE,
    MAGNITUDE_NOT_WRITABLE_FIX,
    RoundingPlacement,
    UNITS_UNBOUND,
    UNITS_UNBOUND_FIX,
    UNITS_UNRESOLVED,
    UNITS_UNRESOLVED_FIX,
    VARIANT_FACES,
    VARIANT_FULL_ROUND,
    VARIANT_VERTEX,
    VERTEX_NEEDS_SELECTOR,
)
from kenforma.ui.sketch_emit import (
    SourceEdit,
    _ensure_length_unit,
    _parse,
    _part_name,
)

import kenforma.units as units_mod

#: Length names ``kenforma.units`` actually exports. ``m`` / ``in`` are
#: pint abbreviations a UnitSystem string may use; they are not
#: attributes (``u.m`` is AttributeError — the export is ``meter``).
_LENGTH_EXPORTS = ('mm', 'cm', 'meter', 'inch', 'ft', 'yard')
_LENGTH_ALIASES = {
    'm': 'meter',
    'metre': 'meter',
    'in': 'inch',
    'millimeter': 'mm',
    'millimetre': 'mm',
    'centimeter': 'cm',
    'centimetre': 'cm',
}


_SIZE_KEYWORD = {
    'fillet': 'radius',
    'chamfer': 'distance',
}


def document_length_unit(source: str) -> 'str | Refusal':
    """The length unit this document binds, spelled as it must be written.

    Handles ``from kenforma.units import inch`` and
    ``import kenforma.units as u`` / ``u.inch``. Quantity literals win
    over a ``UnitSystem`` display declaration, so an inch+radian file
    built in millimetres still reports ``mm``. Returns ``mm`` when the
    file binds no length unit (the same default
    :func:`kenforma.ui.sketch_emit._ensure_length_unit` would add).
    Ambiguous or unbound units are a :class:`~kenforma.ui.picking.Refusal`.

    Fillet and chamfer dialog labels, and :func:`apply_placement`,
    must all call this so the displayed unit is the emitted unit.
    """
    from kenforma.ui._source_rewrite import detect_document_units

    tree = _parse(source)
    if isinstance(tree, Refusal):
        return tree
    detected = detect_document_units(source)
    if detected.parse_error is not None:
        return detected.parse_error
    if detected.length_conflict is not None and not detected.ambiguous:
        return detected.length_conflict
    if detected.length_spelling and not detected.ambiguous:
        return detected.length_spelling
    found = _bound_length_unit(tree)
    if isinstance(found, Refusal):
        return found
    return found or 'mm'


def apply_placement(source: str, placement: RoundingPlacement
                    ) -> 'SourceEdit | Refusal':
    """Write ``placement`` into ``source``, or say why it cannot be written."""
    return safe_rewrite(_apply_placement, source, placement)


def _apply_placement(source: str, placement: RoundingPlacement
                     ) -> 'SourceEdit | Refusal':
    original = source
    missing = _missing_selector(placement)
    if missing is not None:
        return missing

    magnitudes = _placement_magnitudes_ok(placement)
    if isinstance(magnitudes, Refusal):
        return magnitudes

    tree = _parse(source)
    if isinstance(tree, Refusal):
        return tree

    part = _part_name(tree)
    if part is None:
        return Refusal(
            'This file has no Part to add a fillet or chamfer to.',
            'Rounding belongs in the part file — the one with '
            'part = Part(...) — not in an assembly.')

    variant = getattr(placement, 'variant', '') or ''
    if variant == VARIANT_FULL_ROUND:
        unit = ''
    else:
        resolved = _resolve_length_unit(source, tree)
        if isinstance(resolved, Refusal):
            return resolved
        unit, source, tree = resolved
    after = _last_part_line(tree, part)
    if after <= 0:
        return Refusal(
            f'{part} = Part(...) was not found as a top-level assignment.',
            'Give the Part its own variable, then place the fillet '
            'or chamfer.')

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
    finished = finish_candidate(
        original, text, call_line=call_line,
        summary=_placement_summary(placement, unit),
    )
    if isinstance(finished, Refusal):
        return finished
    return SourceEdit(
        text=finished.text,
        call_line=call_line,
        summary=finished.summary,
        base=original,
    )


def _missing_selector(placement) -> 'Refusal | None':
    if placement is None:
        return Refusal(
            'No face or edge to round.',
            'Right-click a named face or named edge and choose '
            'Fillet / Chamfer.')
    variant = getattr(placement, 'variant', '') or ''
    if variant == VARIANT_FULL_ROUND:
        if not (placement.side1 and placement.center and placement.side2):
            return Refusal(
                FULL_ROUND_NEEDS_FACES,
                'Type or pick three different named faces.')
        return None
    if variant == VARIANT_FACES:
        if not (placement.set1 and placement.set2):
            return Refusal(
                FACE_FILLET_NEEDS_SETS,
                'Type or pick named faces for Set 1 and Set 2.')
        return None
    if variant == VARIANT_VERTEX:
        if not (placement.vertex or placement.vertex_xyz):
            return Refusal(
                VERTEX_NEEDS_SELECTOR,
                'Type a <face>.vertex_N identifier or XYZ coordinates.')
        return None
    if not getattr(placement, 'edge', ''):
        return Refusal(
            'No face or edge to round.',
            'Right-click a named face or named edge and choose '
            'Fillet / Chamfer.')
    return None


def _placement_summary(placement: RoundingPlacement, unit: str) -> str:
    variant = getattr(placement, 'variant', '') or ''
    if variant == VARIANT_FULL_ROUND:
        return (
            f'Placed full round on {placement.center} '
            f'between {placement.side1} and {placement.side2}'
        )
    if variant == VARIANT_FACES:
        return (
            f'Placed face fillet {_magnitude_text(placement.magnitude)} '
            f'{unit} between {placement.set1[0]} and {placement.set2[0]}'
        )
    if variant == VARIANT_VERTEX:
        target = placement.vertex or 'XYZ'
        return (
            f'Placed vertex chamfer '
            f'{_magnitude_text(placement.magnitude)} {unit} on {target}'
        )
    return (
        f"Placed {placement.kind} "
        f"{format_magnitude(placement.magnitude)} {unit} on "
        f"{placement.edge}"
    )


def replacement_span(before: str, after: str):
    """One ``replace_spans`` edit from ``before`` to ``after``, or None."""
    if before == after:
        return None
    start = 0
    limit = min(len(before), len(after))
    while start < limit and before[start] == after[start]:
        start += 1
    end_before = len(before)
    end_after = len(after)
    while (end_before > start and end_after > start
           and before[end_before - 1] == after[end_after - 1]):
        end_before -= 1
        end_after -= 1
    return (start, end_before, before[start:end_before], after[start:end_after])


def call_text(part: str, placement: RoundingPlacement, unit: str) -> str:
    """The ``part.fillet`` / ``part.chamfer`` call the examples use.

    A new fillet writes ``tangent_chain=True``. A chamfer never writes
    that key. Equal-distance omits ``distance2``, ``angle``, and
    ``flip``. ``flip=True`` is written only when it is on. Two or more
    radius sets emit ``sets=``; one set stays positional.

    Full Round / Face Fillet / Vertex Chamfer emit the shipped
    factories with their existing positional arguments only.
    """
    variant = getattr(placement, 'variant', '') or ''
    if variant == VARIANT_FULL_ROUND:
        return _full_round_call(part, placement)
    if variant == VARIANT_FACES:
        return _face_fillet_call(part, placement, unit)
    if variant == VARIANT_VERTEX:
        return _vertex_chamfer_call(part, placement, unit)

    sets = tuple(getattr(placement, 'sets', ()) or ())
    if (placement.kind == 'fillet' and len(sets) == 1
            and len(sets[0][1]) >= 2):
        radius, edges = sets[0]
        listed = '[' + ', '.join(repr(edge) for edge in edges) + ']'
        body = (
            f'{part}.fillet({listed}, '
            f'radius={_quantity_text(radius, unit)}'
        )
        chain = getattr(placement, 'tangent_chain', None)
        if chain is not False:
            body += ', tangent_chain=True'
        else:
            body += ', tangent_chain=False'
        if getattr(placement, 'name', ''):
            body += f', name={placement.name!r}'
        return body + ')'
    if placement.kind == 'fillet' and len(sets) >= 2:
        rows = []
        for radius, edges in sets:
            edge_text = ', '.join(repr(edge) for edge in edges)
            rows.append(
                f'({_quantity_text(radius, unit)}, [{edge_text}])')
        body = (
            f'{part}.fillet(\n'
            f'    sets=[\n        ' + ',\n        '.join(rows) + ',\n    ]'
        )
        chain = getattr(placement, 'tangent_chain', None)
        if chain is not False:
            body += ',\n    tangent_chain=True'
        if getattr(placement, 'name', ''):
            body += f",\n    name={placement.name!r}"
        return body + ',\n)'

    size = _SIZE_KEYWORD[placement.kind]
    end = getattr(placement, 'radius_end', None)
    two_radius = (
        placement.kind == 'fillet'
        and end is not None
        and float(end) > 0.0
        and abs(float(end) - float(placement.magnitude)) > 1e-12
    )
    if two_radius:
        body = (
            f'{part}.fillet('
            f'{placement.edge!r}, '
            f'radius=({_quantity_text(placement.magnitude, unit)}, '
            f'{_quantity_text(end, unit)})'
        )
    else:
        body = (
            f'{part}.{placement.kind}('
            f'{placement.edge!r}, '
            f'{size}={_quantity_text(placement.magnitude, unit)}'
        )
    if placement.kind == 'fillet':
        if not two_radius:
            chain = getattr(placement, 'tangent_chain', None)
            if chain is False:
                body += ', tangent_chain=False'
            else:
                body += ', tangent_chain=True'
    else:
        distance2 = getattr(placement, 'distance2', None)
        angle = getattr(placement, 'angle', None)
        if distance2 is not None:
            body += f', distance2={_quantity_text(distance2, unit)}'
        if angle is not None:
            body += f', angle={_quantity_text(angle, "degree")}'
        if getattr(placement, 'flip', False) and (
                distance2 is not None or angle is not None):
            body += ', flip=True'
    if getattr(placement, 'name', ''):
        body += f', name={placement.name!r}'
    return body + ')'


def _named_arg(placement: RoundingPlacement) -> str:
    name = getattr(placement, 'name', '') or ''
    if not name:
        return ''
    return f', name={name!r}'


def _full_round_call(part: str, placement: RoundingPlacement) -> str:
    return (
        f'{part}.fillet_full_round('
        f'{placement.side1!r}, {placement.center!r}, {placement.side2!r}'
        f'{_named_arg(placement)})'
    )


def _face_list(faces) -> str:
    return '[' + ', '.join(repr(face) for face in faces) + ']'


def _face_fillet_call(part: str, placement: RoundingPlacement, unit: str) -> str:
    return (
        f'{part}.fillet_faces('
        f'{_face_list(placement.set1)}, {_face_list(placement.set2)}, '
        f'{_quantity_text(placement.magnitude, unit)}'
        f'{_named_arg(placement)})'
    )


def _vertex_chamfer_call(part: str, placement: RoundingPlacement,
                         unit: str) -> str:
    if placement.vertex:
        vertex = repr(placement.vertex)
    else:
        x, y, z = placement.vertex_xyz
        vertex = (
            f'({_quantity_text(x, unit)}, '
            f'{_quantity_text(y, unit)}, '
            f'{_quantity_text(z, unit)})'
        )
    return (
        f'{part}.chamfer_vertex({vertex}, '
        f'{_quantity_text(placement.magnitude, unit)}, '
        f'{_quantity_text(placement.distance2, unit)}, '
        f'{_quantity_text(placement.distance3, unit)}'
        f'{_named_arg(placement)})'
    )


def _magnitude_text(value) -> str:
    """Exact round-trip spelling of a magnitude (not 4-decimal format)."""
    return repr(float(value))


def _quantity_text(value, unit: str) -> str:
    fragment = quantity_text(value, unit)
    if isinstance(fragment, Refusal):
        raise ValueError(str(fragment))
    return fragment


def _written_positive(value) -> str | None:
    """``repr`` of a finite value > 0, or None when it cannot be written."""
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(number) or number <= 0.0:
        return None
    text = repr(number)
    try:
        back = float(text)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(back) or back <= 0.0:
        return None
    return text


def _written_finite(value) -> str | None:
    """``repr`` of a finite value (zero allowed), or None."""
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(number):
        return None
    text = repr(number)
    try:
        back = float(text)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(back):
        return None
    return text


def _placement_magnitudes_ok(placement) -> 'Refusal | None':
    """Refuse non-finite / non-positive / non-round-trippable values.

    Runs before any source write so a 4-decimal ``0`` never lands in
    the file for the Part API to reject later.
    """
    variant = getattr(placement, 'variant', '') or ''
    if variant == VARIANT_FULL_ROUND:
        return None
    if variant == VARIANT_FACES:
        if _written_positive(getattr(placement, 'magnitude', None)) is None:
            return Refusal(MAGNITUDE_NOT_WRITABLE, MAGNITUDE_NOT_WRITABLE_FIX)
        return None
    if variant == VARIANT_VERTEX:
        for value in (
                getattr(placement, 'magnitude', None),
                getattr(placement, 'distance2', None),
                getattr(placement, 'distance3', None),
        ):
            if _written_positive(value) is None:
                return Refusal(MAGNITUDE_NOT_WRITABLE, MAGNITUDE_NOT_WRITABLE_FIX)
        point = getattr(placement, 'vertex_xyz', None)
        if point is not None:
            try:
                coords = tuple(point)
            except TypeError:
                return Refusal(
                    VERTEX_NEEDS_SELECTOR,
                    'Type a <face>.vertex_N identifier or XYZ coordinates.')
            if len(coords) != 3:
                return Refusal(
                    VERTEX_NEEDS_SELECTOR,
                    'Type a <face>.vertex_N identifier or XYZ coordinates.')
            for value in coords:
                if _written_finite(value) is None:
                    return Refusal(
                        MAGNITUDE_NOT_WRITABLE, MAGNITUDE_NOT_WRITABLE_FIX)
        return None
    if _written_positive(getattr(placement, 'magnitude', None)) is None:
        return Refusal(MAGNITUDE_NOT_WRITABLE, MAGNITUDE_NOT_WRITABLE_FIX)
    end = getattr(placement, 'radius_end', None)
    if end is not None and _written_positive(end) is None:
        return Refusal(MAGNITUDE_NOT_WRITABLE, MAGNITUDE_NOT_WRITABLE_FIX)
    extra = getattr(placement, 'distance2', None)
    if extra is not None and _written_positive(extra) is None:
        return Refusal(MAGNITUDE_NOT_WRITABLE, MAGNITUDE_NOT_WRITABLE_FIX)
    return None


def _attr_spelling(node) -> str | None:
    if isinstance(node, ast.Name):
        return node.id
    if isinstance(node, ast.Attribute):
        base = _attr_spelling(node.value)
        if base is None:
            return None
        return f'{base}.{node.attr}'
    return None


def _export_name(name: str) -> str | None:
    """``kenforma.units`` attribute for ``name``, or None if it has none."""
    if not name:
        return None
    if name in _LENGTH_EXPORTS and getattr(units_mod, name, None) is not None:
        return name
    alias = _LENGTH_ALIASES.get(name)
    if alias and getattr(units_mod, alias, None) is not None:
        return alias
    return None


def _qualified_emit(prefix: str, attr: str) -> str | None:
    """``u.meter``, never a nonexistent ``u.m``."""
    export = _export_name(attr)
    if export is None or getattr(units_mod, export, None) is None:
        return None
    return f'{prefix}.{export}'


def _checked_spelling(spelling: str) -> str | None:
    """Keep a local binding, or a qualified name that ``kenforma.units`` has."""
    if not spelling:
        return None
    if '.' not in spelling:
        return spelling
    prefix, _, attr = spelling.rpartition('.')
    return _qualified_emit(prefix, attr)


def _units_bindings(tree) -> tuple[dict[str, str], list[str]]:
    """Bare length-unit bindings and qualified ``kenforma.units`` prefixes."""
    bare: dict[str, str] = {}
    prefixes: list[str] = []
    for node in getattr(tree, 'body', ()) or ():
        if isinstance(node, ast.Import):
            for alias in node.names:
                if alias.name == 'kenforma.units':
                    prefixes.append(alias.asname or 'kenforma.units')
                elif alias.name == 'kenforma':
                    prefixes.append(f'{alias.asname or "kenforma"}.units')
        elif isinstance(node, ast.ImportFrom) and (node.level or 0) == 0:
            if node.module == 'kenforma.units':
                for alias in node.names:
                    if alias.name == '*':
                        for name in _LENGTH_EXPORTS:
                            if getattr(units_mod, name, None) is not None:
                                bare.setdefault(name, name)
                        continue
                    export = _export_name(alias.name)
                    if export:
                        bare.setdefault(export, alias.asname or alias.name)
            elif node.module == 'kenforma':
                for alias in node.names:
                    if alias.name == 'units':
                        prefixes.append(alias.asname or 'units')
    return bare, prefixes


def _used_length_spellings(tree, bare: dict[str, str],
                           prefixes: list[str]) -> list[tuple[str, str]]:
    reverse = {spelling: name for name, spelling in bare.items()}
    prefix_set = set(prefixes)
    used: list[tuple[str, str]] = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.BinOp) or not isinstance(node.op, ast.Mult):
            continue
        for unit_node in (node.left, node.right):
            spelling = _attr_spelling(unit_node)
            if not spelling:
                continue
            if '.' in spelling:
                prefix, _, attr = spelling.rpartition('.')
                if prefix not in prefix_set:
                    continue
                emit = _qualified_emit(prefix, attr)
                if emit is None:
                    continue
                used.append((_export_name(attr), emit))
            else:
                export = reverse.get(spelling) or _export_name(spelling)
                if export:
                    used.append((export, spelling))
    return used


def _unitsystem_lengths(tree, bare: dict[str, str]) -> list[str]:
    reverse = {spelling: name for name, spelling in bare.items()}
    found = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call) or not node.args:
            continue
        func = node.func
        is_us = (
            (isinstance(func, ast.Name) and func.id == 'UnitSystem')
            or (isinstance(func, ast.Attribute) and func.attr == 'UnitSystem')
        )
        if not is_us:
            continue
        arg = node.args[0]
        name = None
        if isinstance(arg, ast.Constant) and isinstance(arg.value, str):
            name = arg.value
        elif isinstance(arg, ast.Name):
            name = reverse.get(arg.id) or arg.id
        export = _export_name(name) if name else None
        if export:
            found.append(export)
    return found


def _spelling_for(canonical: str, bare: dict[str, str],
                  prefixes: list[str]) -> str | None:
    export = _export_name(canonical) or canonical
    if export in bare:
        return _checked_spelling(bare[export])
    unique = []
    for prefix in prefixes:
        if prefix not in unique:
            unique.append(prefix)
    if len(unique) == 1:
        return _qualified_emit(unique[0], export)
    return None


def _finish_spelling(spelling: str | None) -> 'str | Refusal':
    checked = _checked_spelling(spelling or '')
    if checked is None:
        return Refusal(UNITS_UNBOUND, UNITS_UNBOUND_FIX)
    return checked


def _bound_length_unit(tree) -> 'str | Refusal | None':
    """Emit spelling of the document's length unit, or None if unbound.

    Quantity literals win. ``UnitSystem`` is a fallback when the file
    has no ``* mm`` / ``* u.inch`` yet. Several distinct length units
    in use, or a qualified import with no way to choose, refuse.
    Qualified names are rewritten to a real ``kenforma.units`` export
    (``u.meter``, never ``u.m``).
    """
    bare, prefixes = _units_bindings(tree)
    used = _used_length_spellings(tree, bare, prefixes)
    canonicals = {name for name, _spelling in used if name}
    if len(canonicals) > 1:
        return Refusal(UNITS_UNRESOLVED, UNITS_UNRESOLVED_FIX)
    if len(canonicals) == 1:
        canonical = next(iter(canonicals))
        spellings = {spelling for name, spelling in used if name == canonical}
        qualified = [item for item in spellings if '.' in item]
        if len(spellings) > 1 and not (len(set(qualified)) == 1 and qualified):
            return Refusal(UNITS_UNRESOLVED, UNITS_UNRESOLVED_FIX)
        if qualified:
            unique_q = set(qualified)
            if len(unique_q) != 1:
                return Refusal(UNITS_UNRESOLVED, UNITS_UNRESOLVED_FIX)
            return _finish_spelling(next(iter(unique_q)))
        return _finish_spelling(next(iter(spellings)))

    systems = _unitsystem_lengths(tree, bare)
    if len(set(systems)) > 1:
        return Refusal(UNITS_UNRESOLVED, UNITS_UNRESOLVED_FIX)
    if len(set(systems)) == 1:
        spelling = _spelling_for(systems[0], bare, prefixes)
        if spelling is None:
            return Refusal(UNITS_UNBOUND, UNITS_UNBOUND_FIX)
        return _finish_spelling(spelling)

    if len(bare) == 1:
        return _finish_spelling(next(iter(bare.values())))
    if len(bare) > 1:
        for name in _LENGTH_EXPORTS:
            if name in bare:
                return _finish_spelling(bare[name])
    if prefixes:
        return Refusal(UNITS_UNRESOLVED, UNITS_UNRESOLVED_FIX)
    return None


def _resolve_length_unit(source: str, tree) -> 'tuple[str, str, object] | Refusal':
    """``(emit_spelling, source, tree)`` from :func:`document_length_unit`.

    Adds ``mm`` through ``_ensure_length_unit`` only when the file
    binds no length unit at all — never after a used unit was found,
    so an inch+radian file built in millimetres stays ``mm``.
    """
    found = _bound_length_unit(tree)
    if isinstance(found, Refusal):
        return found
    if found:
        return found, source, tree
    unit, source, tree = _ensure_length_unit(source, tree)
    return unit, source, tree
