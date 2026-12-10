"""
kenforma.ui.product_properties
==============================
Author ``part.set_prop`` from the Part Properties table.

No Qt. The Configuration dock is an editor for the file, never a
second model: Add / update of length and angle properties ends as
literal top-level ``part.set_prop('Name', 20.0 * mm)`` in one
:class:`~kenforma.ui.sketch_emit.SourceEdit`. Deletion, rename,
equation cells, and sketch-link creation are out of scope.

The write is one undoable editor step through the dock's existing
``bind_apply`` callback. This module does not run the user's
program; preview is a table + source-impact summary. Quantity
rewrites go through :mod:`kenforma.ui._source_rewrite`: identity
``from kenforma.units import mm, ...`` or ``import kenforma.units as
u``, ``repr(float)`` magnitudes, and a full-AST unit-binding refusal.
Aliased or rebound unit names are refused. Untouched rows keep their
original source text, including unsupported units and small magnitudes.
"""

from __future__ import annotations

import ast
import math
import re

from kenforma.part._properties import (
    DIMENSION_NEED,
    is_angle_qty,
    is_length_qty,
    property_ref_of,
    require_numeric_quantity,
    require_prop_name,
)
from kenforma.ui._numeric_text import decimal_comma_hint, normalize_numeric_text
from kenforma.ui._source_rewrite import (
    QUANTITY_EXPORTS,
    UNEXPORTED_UNIT,
    UNEXPORTED_UNIT_FIX,
    UNDERFLOW_LITERAL,
    UNDERFLOW_LITERAL_FIX,
    apply_node_replacements,
    canonical_unit_kind,
    display_magnitude,
    exported_unit_attr,
    format_quantity as shared_format_quantity,
    first_unit_conflict,
    inspect_unit_bindings,
    magnitude_source_text,
    parse_quantity_node,
    refuse_exception,
    require_parses,
    _is_zero_literal,
)
from kenforma.ui.configuration_emit import (
    _attr_calls,
    _first_non_toplevel_attr,
    _host_assign_line,
    _insert_line,
    _require_single_host,
)
from kenforma.ui.dimension_drag import format_magnitude
from kenforma.ui.picking import Refusal
from kenforma.ui.sketch_emit import (
    SourceEdit,
    _imported_names,
    _join,
    _last_import_line,
    _parse,
    _units_import_line_takes_name,
)


SET_PROP_ATTR = 'set_prop'
PROP_ATTR = 'prop'
LENGTH_KIND = 'length'
ANGLE_KIND = 'angle'
LENGTH_LABEL = 'Length'
ANGLE_LABEL = 'Angle'
KIND_LABELS = {
    LENGTH_KIND: LENGTH_LABEL,
    ANGLE_KIND: ANGLE_LABEL,
}

LENGTH_UNITS = ('mm', 'inch', 'cm', 'meter', 'ft')
ANGLE_UNITS = ('degree', 'radian')
UNIT_ALIASES = {
    'in': 'inch',
    'deg': 'degree',
    'rad': 'radian',
    'm': 'meter',
    'millimeter': 'mm',
    'millimetre': 'mm',
    'centimeter': 'cm',
    'metre': 'meter',
    'foot': 'ft',
}
UNIT_IMPORT_NAMES = frozenset({
    'mm', 'cm', 'meter', 'inch', 'ft',
    'degree', 'deg', 'radian', 'rad',
})
_NUMBER = re.compile(
    r'^[+-]?(?:\d+\.?\d*|\.\d+)(?:[eE][+-]?\d+)?$',
    re.ASCII,
)

NO_PART = 'Part properties need a single Part in this file.'
NO_PART_FIX = (
    'Open a part file with part = Part(...) at the top level. '
    'Assemblies keep Add… and Activate.'
)
BOTH_HOSTS = 'This file has both a Part and an Assembly.'
BOTH_HOSTS_FIX = (
    'Part Properties… will not guess. Keep one root, or split the file.'
)
MULTI_PART = 'Line {line}: {snippet}'
MULTI_PART_FIX = (
    'This file has more than one Part constructor. '
    'Part Properties… will not guess which table to write.'
)
NO_ASSIGN = '{host} = Part(...) was not found.'
NO_ASSIGN_FIX = (
    'Give the Part its own variable, then edit properties from the dock.'
)
NESTED_SET_PROP = 'Line {line}: {snippet}'
NESTED_SET_PROP_FIX = (
    'A set_prop call is not a top-level statement. '
    'Part Properties… will not rewrite a conditional or nested definition.'
)
DYNAMIC_SET_PROP = 'Line {line}: {snippet}'
DYNAMIC_SET_PROP_FIX = (
    'That set_prop call is not a literal name and quantity. '
    'Part Properties… will not guess a dynamic or computed definition.'
)
MULTI_SET_PROP = 'Line {line}: {snippet}'
MULTI_SET_PROP_FIX = (
    'This file has more than one top-level set_prop for that name. '
    'Part Properties… will not retarget it.'
)
UNKNOWN_DEFINITION = (
    "Property {name!r} has no literal top-level {host}.set_prop({name!r}, ...)."
)
UNKNOWN_DEFINITION_FIX = (
    'Part Properties… will not invent a definition for a value that '
    'was set dynamically.'
)
NO_SLOT = 'Line {line}: {snippet}'
NO_SLOT_FIX = (
    'There is no place after the Part constructor and before the first '
    'use of these properties. Part Properties… will not guess the order.'
)
CONSUMER_BEFORE_DEF = 'Line {line}: {snippet}'
CONSUMER_BEFORE_DEF_FIX = (
    'A part.prop(...) call sits before the set_prop definition. '
    'Part Properties… will not insert around that order.'
)
STALE_SOURCE = 'The file changed while Part Properties… was open.'
STALE_SOURCE_FIX = (
    'The dock will not write over a buffer it did not read. '
    'Reopen Part Properties… and try again.'
)
STALE_TARGET = 'The loaded part changed while Part Properties… was open.'
STALE_TARGET_FIX = (
    'The dock will not write against a different live object. '
    'Reopen Part Properties… and try again.'
)
EMPTY_NAME = 'Property name is empty. Type a name in the Name cell.'
DUPLICATE_NAME = (
    'Property {name!r} is listed twice. Each name can appear once.'
)
BAD_VALUE = (
    'Value {raw!r} is not a finite number. Type a number such as 20 or 20.0.'
)
NAN_VALUE = (
    'Value {raw!r} is not a finite number. NaN and infinity are refused.'
)
EMPTY_VALUE = 'Value is empty. Type a finite number in the Value cell.'
BAD_TYPE = (
    'Type must be Length or Angle, not {raw!r}.'
)
BAD_UNIT = (
    'Unit {raw!r} does not match a {kind} property. '
    'Pick one of: {allowed}.'
)
TYPE_UNIT_MISMATCH = (
    'Property {name!r} is {kind}; {unit} is not a {kind} unit.'
)
RENAME_REFUSED = (
    'Renaming {old!r} to {new!r} is out of scope. Change the value, not the name.'
)
DELETE_REFUSED = (
    'Deleting property {name!r} is out of scope. Add or update values only.'
)
UNBOUND = (
    'Part Properties… needs the editor source and Apply binding. '
    'It will not change a live evaluated object.'
)
NOT_A_PART = (
    'Part properties are available on parts only. '
    'Add… and Activate still work on this assembly.'
)
STALE_DOCK = (
    'Last good run — Part Properties… is unavailable until the file builds.'
)
NO_TARGET = 'Load a part file to edit Part properties.'
PROPERTIES_SUMMARY = 'Part properties: {names}.'
PREVIEW_EMPTY = 'No property changes.'
UNCHANGED = 'UNCHANGED'
ALIASED_UNIT_FIX = (
    'Part Properties… will not follow an aliased unit import '
    '(for example `inch as mm`). Import the unit under its own name.'
)
REBOUND_UNIT_FIX = (
    'Part Properties… will not follow a rebound unit name '
    '(for example `mm = inch`). Leave imported units bound to themselves.'
)
UNSUPPORTED_UNIT = (
    'Property {name!r} uses unit {raw!r}, which Part Properties… does not edit.'
)
UNSUPPORTED_UNIT_FIX = (
    'Leave the row unchanged. Supported units are {allowed}.'
)
REWRITE_FAILED = 'Part Properties… could not rewrite this file ({reason}).'
REWRITE_FAILED_FIX = 'Nothing was written. Fix the file and try again.'
EMITTED_SOURCE_INVALID = (
    'Part Properties… will not write source that does not parse.'
)
EMITTED_SOURCE_INVALID_FIX = (
    'Nothing was written. Type a number such as 1 or 1.0.'
)
UNIT_NAME_TAKEN = 'Unit name {name!r} is already bound in this file.'
UNIT_NAME_TAKEN_FIX = (
    'Part Properties… will not invent an alias. '
    'Import the unit under its own name.'
)
LINK_TIP = (
    'Existing linked sketch dimensions keep part.prop(name) and follow '
    'the new value. This dialog does not create, delete, or rebind links.'
)
APPLY_LIFECYCLE_TIP = (
    'Apply writes one undoable set_prop edit, then the Configuration '
    'dock rebuilds. That rebuild currently preflights and then runs '
    'the file again — the same inherited lifecycle as Design Table…, '
    'not a second evaluation added here.'
)


def host_supports_part_properties(target) -> bool:
    """True when ``target`` exposes the shipped Part property table API."""
    if target is None:
        return False
    table = getattr(target, 'property_table', None)
    setter = getattr(target, 'set_prop', None)
    getter = getattr(target, 'prop', None)
    return callable(table) and callable(setter) and callable(getter)


def linked_dimension_kinds(part) -> dict[str, str]:
    """``{property name: 'length'|'angle'}`` from existing sketch links."""
    kinds: dict[str, str] = {}
    if part is None:
        return kinds
    features = getattr(part, 'features', None)
    nodes = features() if callable(features) else (features or ())
    for node in nodes:
        if getattr(node, 'kind', None) != 'sketch':
            continue
        sketch = (getattr(node, 'params', None) or {}).get('sketch')
        if sketch is None:
            continue
        for expr in getattr(sketch, '_constraints', None) or ():
            ref = property_ref_of(expr)
            if ref is None:
                continue
            need = DIMENSION_NEED.get(getattr(expr, 'kind', None))
            if need in (LENGTH_KIND, ANGLE_KIND):
                kinds[ref.name] = need
    return kinds


def linked_property_usage(part) -> dict[str, tuple[str, ...]]:
    """Human labels for known links, using shipped sketch/feature names."""
    usage: dict[str, list[str]] = {}
    if part is None:
        return {}
    features = getattr(part, 'features', None)
    nodes = features() if callable(features) else (features or ())
    for node in nodes:
        if getattr(node, 'kind', None) != 'sketch':
            continue
        sketch = (getattr(node, 'params', None) or {}).get('sketch')
        if sketch is None:
            continue
        sketch_name = (
            getattr(node, 'name', None)
            or getattr(sketch, 'name', None)
            or 'sketch'
        )
        for expr in getattr(sketch, '_constraints', None) or ():
            ref = property_ref_of(expr)
            if ref is None:
                continue
            kind = getattr(expr, 'kind', 'dimension')
            usage.setdefault(ref.name, []).append(f'{sketch_name}: {kind}')
    return {name: tuple(labels) for name, labels in usage.items()}


def document_unit_name(part, kind: str) -> str:
    """Display-unit token for a length or angle cell."""
    units = getattr(part, 'units', None) if part is not None else None
    raw = None
    if units is not None:
        raw = getattr(units, kind, None) if kind in (LENGTH_KIND, ANGLE_KIND) else None
    name = canonical_unit_name(raw, default=kind)
    if name:
        return name
    return 'mm' if kind != ANGLE_KIND else 'degree'


def canonical_unit_name(raw, *, default: str | None = None) -> str | None:
    """Map a token or pint unit to a supported length/angle name.

    Unknown units return ``None``. They never fall back to ``mm``.
    ``default`` is used only when ``raw`` is missing: ``'length'`` →
    ``mm``, ``'angle'`` → ``degree``.
    """
    if raw is None:
        if default == LENGTH_KIND:
            return 'mm'
        if default == ANGLE_KIND:
            return 'degree'
        if default in LENGTH_UNITS or default in ANGLE_UNITS:
            return default
        return None
    try:
        pretty = f'{raw:~P}'
    except Exception:
        pretty = str(raw)
    pretty = pretty.strip()
    key = pretty.lstrip('[').rstrip(']')
    shared = canonical_unit_kind(key)
    if shared:
        return shared
    mapped = UNIT_ALIASES.get(key) or UNIT_ALIASES.get(key.lower())
    if mapped:
        return mapped
    if key in LENGTH_UNITS or key in ANGLE_UNITS:
        return key
    if key.lower() in LENGTH_UNITS or key.lower() in ANGLE_UNITS:
        return key.lower()
    return None


def quantity_kind(qty) -> str | None:
    if is_length_qty(qty):
        return LENGTH_KIND
    if is_angle_qty(qty):
        return ANGLE_KIND
    return None


def quantity_unit_name(qty, *, kind: str | None = None) -> str | None:
    units = getattr(qty, 'units', None)
    name = canonical_unit_name(units, default=None)
    if name:
        return name
    if units is None:
        return None
    try:
        pretty = f'{units:~P}'
    except Exception:
        pretty = str(units)
    key = pretty.strip().lstrip('[').rstrip(']')
    return key or None


def _supported_unit(token, kind: str | None = None) -> str | None:
    name = canonical_unit_name(token)
    if name is None:
        return None
    if kind == LENGTH_KIND:
        return name if name in LENGTH_UNITS else None
    if kind == ANGLE_KIND:
        return name if name in ANGLE_UNITS else None
    if name in LENGTH_UNITS or name in ANGLE_UNITS:
        return name
    return None


def _allowed_units(kind: str) -> tuple[str, ...]:
    return LENGTH_UNITS if kind == LENGTH_KIND else ANGLE_UNITS


def quantity_magnitude(qty) -> float:
    return float(getattr(qty, 'magnitude'))


def parse_finite_number(raw: str):
    """Return a finite float, or a Refusal. No Python eval."""
    text = normalize_numeric_text(raw)
    if not text:
        return Refusal(EMPTY_VALUE, 'Type a finite number such as 20.')
    hint = decimal_comma_hint(raw)
    if hint is not None:
        return Refusal(hint, 'Use a point for the decimal, not a comma.')
    folded = text.casefold().lstrip('+')
    if folded in ('nan', 'inf', 'infinity') or folded.startswith('inf'):
        return Refusal(
            NAN_VALUE.format(raw=raw),
            'Type a finite number. NaN and infinity are refused.',
        )
    if not _NUMBER.fullmatch(text):
        return Refusal(
            BAD_VALUE.format(raw=raw),
            'Do not type an expression. The Value cell is a number only.',
        )
    try:
        value = float(text)
    except ValueError:
        return Refusal(
            BAD_VALUE.format(raw=raw),
            'Type a finite number such as 20 or 20.0.',
        )
    if not math.isfinite(value):
        return Refusal(
            NAN_VALUE.format(raw=raw),
            'Type a finite number. NaN and infinity are refused.',
        )
    if value == 0.0 and not _is_zero_literal(text):
        return Refusal(
            UNDERFLOW_LITERAL.format(raw=raw),
            UNDERFLOW_LITERAL_FIX,
        )
    return value


def build_quantity(name: str, kind: str, magnitude: float, unit: str):
    """Quantity via pint, then the shipped numeric-property validator."""
    from kenforma.units import Q_

    allowed = _allowed_units(kind)
    unit_name = _supported_unit(unit, kind)
    if unit_name is None or unit_name not in allowed:
        return Refusal(
            BAD_UNIT.format(
                raw=unit, kind=KIND_LABELS.get(kind, kind),
                allowed=', '.join(allowed)),
            'Pick a unit from the Units column.',
        )
    try:
        qty = Q_(magnitude, unit_name)
    except Exception as exc:
        return Refusal(
            BAD_UNIT.format(
                raw=unit, kind=KIND_LABELS.get(kind, kind),
                allowed=', '.join(allowed)),
            str(exc),
        )
    try:
        qty = require_numeric_quantity(name, qty)
    except TypeError as exc:
        return Refusal(str(exc), 'Use a length or angle Quantity.')
    got = quantity_kind(qty)
    if got != kind:
        return Refusal(
            TYPE_UNIT_MISMATCH.format(
                name=name, kind=KIND_LABELS.get(kind, kind), unit=unit_name),
            'Set Type and Units to the same dimension.',
        )
    return qty


def validate_property_rows(
    rows, *, part=None, original_names=None, source: str | None = None,
):
    """Refuse empty/duplicate names, bad numbers, and linked unit changes.

    Does not mutate ``part``. ``original_names`` is the table captured
    when the dialog opened; a missing original is an add, a different
    name is a refused rename, a dropped original is a refused delete.
    Untouched rows whose authored unit is unsupported are passed
    through as no-ops; editing them is refused.
    """
    original = list(original_names or ())
    original_set = set(original)
    seen: dict[str, int] = {}
    cleaned = []
    links = linked_dimension_kinds(part)
    if source:
        tree = _parse(source)
        if not isinstance(tree, Refusal) and tree is not None:
            bound = _strict_imported_units(tree, source)
            if isinstance(bound, Refusal):
                return bound
    authored = authored_set_prop_literals(source) if source else {}
    if isinstance(authored, Refusal):
        return authored
    for index, row in enumerate(rows or ()):
        if not isinstance(row, dict):
            return Refusal(
                'A property row is not a name/type/value/unit record.',
                'Use the Part Properties table.',
            )
        raw_name = row.get('name')
        name = raw_name.strip() if isinstance(raw_name, str) else ''
        origin = row.get('origin_name')
        if isinstance(origin, str) and origin and origin != name:
            return Refusal(
                RENAME_REFUSED.format(old=origin, new=name or origin),
                'Edit Value, Type, or Units on the existing row.',
            )
        if not name:
            return Refusal(EMPTY_NAME, 'Click the Name cell and type a name.')
        try:
            name = require_prop_name(name)
        except TypeError as exc:
            return Refusal(str(exc), 'Type a non-empty property name.')
        if name in seen:
            return Refusal(
                DUPLICATE_NAME.format(name=name),
                'Change one of the duplicate Name cells.',
            )
        seen[name] = index
        kind = row.get('kind')
        if kind not in (LENGTH_KIND, ANGLE_KIND):
            label = row.get('type')
            if label == LENGTH_LABEL:
                kind = LENGTH_KIND
            elif label == ANGLE_LABEL:
                kind = ANGLE_KIND
            else:
                return Refusal(
                    BAD_TYPE.format(raw=kind or label),
                    'Choose Length or Angle in the Type column.',
                )
        raw_value = row.get('value')
        unit = row.get('unit')
        if not isinstance(unit, str) or not unit.strip():
            unit = document_unit_name(part, kind)
        else:
            unit = unit.strip()
        origin_key = origin if isinstance(origin, str) and origin else name
        authored_row = authored.get(origin_key) or authored.get(name)
        if authored_row and _cell_matches_authored_source(
                raw_value, unit, authored_row):
            cleaned.append({
                'name': name,
                'kind': kind,
                'magnitude': authored_row['magnitude'],
                'unit': authored_row['unit_name'],
                'quantity': None,
                'origin_name': origin if isinstance(origin, str) else None,
                'value_text': authored_row['magnitude_text'],
                'unchanged': True,
            })
            continue
        if authored_row and _authored_value_spelling_matches(
                raw_value, authored_row):
            if origin and _supported_unit(
                    authored_row['unit_name']) is None:
                return Refusal(
                    UNSUPPORTED_UNIT.format(
                        name=name, raw=authored_row['unit_name']),
                    UNSUPPORTED_UNIT_FIX.format(
                        allowed=', '.join(_allowed_units(kind))),
                )
            if _supported_unit(unit, kind) is None:
                return Refusal(
                    BAD_UNIT.format(
                        raw=unit, kind=KIND_LABELS.get(kind, kind),
                        allowed=', '.join(_allowed_units(kind))),
                    'Pick a unit from the Units column.',
                )
            qty = build_quantity(
                name, kind, authored_row['magnitude'], unit)
            if isinstance(qty, Refusal):
                return qty
            need = links.get(name)
            if need == LENGTH_KIND and not is_length_qty(qty):
                from kenforma.part._properties import unit_mismatch_message
                return Refusal(
                    unit_mismatch_message(name, 'length'),
                    'Keep this property a length; linked dimensions use it.',
                )
            if need == ANGLE_KIND and not is_angle_qty(qty):
                from kenforma.part._properties import unit_mismatch_message
                return Refusal(
                    unit_mismatch_message(name, 'angle'),
                    'Keep this property an angle; linked dimensions use it.',
                )
            cleaned.append({
                'name': name,
                'kind': kind,
                'magnitude': authored_row['magnitude'],
                'unit': unit,
                'quantity': qty,
                'origin_name': origin if isinstance(origin, str) else None,
                'value_text': authored_row['magnitude_text'],
                'keep_authored_magnitude_text': True,
                'unchanged': False,
            })
            continue
        value_text = (
            normalize_numeric_text(raw_value)
            if isinstance(raw_value, str) else None)
        if authored_row and _row_matches_authored(
                value_text, raw_value, unit, authored_row):
            cleaned.append({
                'name': name,
                'kind': kind,
                'magnitude': authored_row['magnitude'],
                'unit': authored_row['unit_name'],
                'quantity': None,
                'origin_name': origin if isinstance(origin, str) else None,
                'value_text': authored_row['magnitude_text'],
                'unchanged': True,
            })
            continue
        if authored_row and origin and _supported_unit(
                authored_row['unit_name']) is None:
            return Refusal(
                UNSUPPORTED_UNIT.format(
                    name=name, raw=authored_row['unit_name']),
                UNSUPPORTED_UNIT_FIX.format(allowed=', '.join(_allowed_units(kind))),
            )
        if isinstance(raw_value, (int, float)) and not isinstance(raw_value, bool):
            magnitude = float(raw_value)
            if not math.isfinite(magnitude):
                return Refusal(
                    NAN_VALUE.format(raw=raw_value),
                    'Type a finite number. NaN and infinity are refused.',
                )
            if value_text is None:
                value_text = str(raw_value)
        else:
            parsed = parse_finite_number(
                '' if raw_value is None else str(raw_value))
            if isinstance(parsed, Refusal):
                return parsed
            magnitude = parsed
        if _supported_unit(unit, kind) is None:
            return Refusal(
                BAD_UNIT.format(
                    raw=unit, kind=KIND_LABELS.get(kind, kind),
                    allowed=', '.join(_allowed_units(kind))),
                'Pick a unit from the Units column.',
            )
        qty = build_quantity(name, kind, magnitude, unit)
        if isinstance(qty, Refusal):
            return qty
        need = links.get(name)
        if need == LENGTH_KIND and not is_length_qty(qty):
            from kenforma.part._properties import unit_mismatch_message
            return Refusal(
                unit_mismatch_message(name, 'length'),
                'Keep this property a length; linked dimensions use it.',
            )
        if need == ANGLE_KIND and not is_angle_qty(qty):
            from kenforma.part._properties import unit_mismatch_message
            return Refusal(
                unit_mismatch_message(name, 'angle'),
                'Keep this property an angle; linked dimensions use it.',
            )
        cleaned.append({
            'name': name,
            'kind': kind,
            'magnitude': float(qty.magnitude),
            'unit': unit,
            'quantity': qty,
            'origin_name': origin if isinstance(origin, str) else None,
            'value_text': value_text,
            'unchanged': False,
        })
    written = {row['name'] for row in cleaned}
    for old in original:
        if old not in written:
            return Refusal(
                DELETE_REFUSED.format(name=old),
                'Add or update properties. Deletion is out of scope.',
            )
    for row in cleaned:
        origin = row['origin_name']
        if origin:
            continue
        if row['name'] in original_set and not origin:
            # An add that reuses a live name without an origin tag is
            # still an update of that row if the dialog kept it.
            row['origin_name'] = row['name']
    return cleaned


def apply_part_properties_source(
    source: str,
    rows,
    *,
    part=None,
    original_names=None,
    base: str | None = None,
):
    """One :class:`SourceEdit` of literal top-level ``set_prop`` calls."""
    try:
        return _apply_part_properties_source(
            source, rows, part=part, original_names=original_names, base=base)
    except Exception as exc:
        if isinstance(exc, SyntaxError):
            return Refusal(
                REWRITE_FAILED.format(reason=exc.msg or type(exc).__name__),
                REWRITE_FAILED_FIX,
            )
        return Refusal(
            REWRITE_FAILED.format(reason=type(exc).__name__),
            REWRITE_FAILED_FIX,
        )


def _apply_part_properties_source(
    source: str,
    rows,
    *,
    part=None,
    original_names=None,
    base: str | None = None,
):
    if base is not None and base != source:
        return Refusal(STALE_SOURCE, STALE_SOURCE_FIX)
    cleaned = validate_property_rows(
        rows, part=part, original_names=original_names, source=source)
    if isinstance(cleaned, Refusal):
        return cleaned
    tree = _parse(source)
    if isinstance(tree, Refusal):
        return tree
    host = _require_part_host(tree, source)
    if isinstance(host, Refusal):
        return host
    bound = _strict_imported_units(tree, source)
    if isinstance(bound, Refusal):
        return bound
    planned = _plan_writes(source, tree, host, cleaned, aliases=bound)
    if isinstance(planned, Refusal):
        return planned
    if not planned['updates'] and not planned['inserts']:
        return SourceEdit(
            text=source,
            call_line=_host_assign_line(tree, host) or 1,
            summary=UNCHANGED,
            base=source,
        )
    needed = sorted({
        row['unit'] for row in cleaned
        if row['name'] in planned['touched'] and not row.get('unchanged')
    })
    ensured = _ensure_unit_imports(source, needed)
    if isinstance(ensured, Refusal):
        return ensured
    text, aliases = ensured
    tree = _parse_rewritten(text)
    if isinstance(tree, Refusal):
        return tree
    bound = _strict_imported_units(tree, text)
    if isinstance(bound, Refusal):
        return bound
    planned = _plan_writes(text, tree, host, cleaned, aliases=bound)
    if isinstance(planned, Refusal):
        return planned
    if not planned['updates'] and not planned['inserts']:
        return SourceEdit(
            text=source,
            call_line=_host_assign_line(tree, host) or 1,
            summary=UNCHANGED,
            base=source,
        )
    touched = set(planned['touched'])
    text = _apply_updates(text, planned['updates'], aliases)
    if isinstance(text, Refusal):
        return text
    tree = _parse_rewritten(text)
    if isinstance(tree, Refusal):
        return tree
    bound = _strict_imported_units(tree, text)
    if isinstance(bound, Refusal):
        return bound
    planned = _plan_writes(text, tree, host, cleaned, aliases=bound)
    if isinstance(planned, Refusal):
        return planned
    call_line = planned.get('call_line') or _host_assign_line(tree, host) or 1
    if planned['inserts']:
        block_lines = []
        for row in planned['inserts']:
            line = _format_set_prop(host, row, aliases)
            if isinstance(line, Refusal):
                return line
            block_lines.append(line)
        text, call_line = _insert_block_lines(
            text, planned['insert_before'], block_lines)
        touched.update(row['name'] for row in planned['inserts'])
    parsed = _parse_rewritten(text)
    if isinstance(parsed, Refusal):
        return parsed
    names = ', '.join(sorted(touched))
    return SourceEdit(
        text=text,
        call_line=call_line,
        summary=PROPERTIES_SUMMARY.format(names=names),
        base=source,
    )


def preview_part_properties(
    source: str,
    rows,
    *,
    part=None,
    original_names=None,
    base: str | None = None,
) -> str | Refusal:
    """Before/after table and source-impact text. Does not run the file."""
    try:
        return _preview_part_properties(
            source, rows, part=part, original_names=original_names, base=base)
    except Exception as exc:
        if isinstance(exc, SyntaxError):
            return Refusal(
                REWRITE_FAILED.format(reason=exc.msg or type(exc).__name__),
                REWRITE_FAILED_FIX,
            )
        return Refusal(
            REWRITE_FAILED.format(reason=type(exc).__name__),
            REWRITE_FAILED_FIX,
        )


def _preview_part_properties(
    source: str,
    rows,
    *,
    part=None,
    original_names=None,
    base: str | None = None,
) -> str | Refusal:
    cleaned = validate_property_rows(
        rows, part=part, original_names=original_names, source=source)
    if isinstance(cleaned, Refusal):
        return cleaned
    edit = apply_part_properties_source(
        source, rows, part=part, original_names=original_names, base=base)
    if isinstance(edit, Refusal):
        return edit
    before = _table_lines(part)
    after = [
        _row_line(
            row['name'], row['kind'], row['magnitude'], row['unit'],
            value_text=row.get('value_text'),
        )
        for row in cleaned
    ]
    impact = _source_impact(source, edit.text)
    chunks = ['Before', *before, 'After', *after, 'Source impact', *impact]
    if edit.summary and edit.summary not in (PREVIEW_EMPTY,):
        chunks.append(edit.summary)
    chunks.append(LINK_TIP)
    chunks.append(APPLY_LIFECYCLE_TIP)
    return '\n'.join(chunks)


def format_evaluated(qty, part=None) -> str:
    """Read-only current value, in document units when they convert."""
    if qty is None:
        return ''
    shown = qty
    units = getattr(part, 'units', None) if part is not None else None
    display = getattr(units, 'display', None) if units is not None else None
    if callable(display):
        try:
            shown = display(qty)
        except Exception:
            shown = qty
    mag = format_magnitude(float(shown.magnitude))
    unit = quantity_unit_name(shown, kind=quantity_kind(qty) or LENGTH_KIND)
    return f'{mag} {unit}'


def _require_part_host(tree, source: str):
    parts = _part_assign_nodes(tree)
    if len(parts) > 1:
        node = parts[1]
        return _line_refusal(
            source, node.lineno, MULTI_PART, MULTI_PART_FIX)
    checked = _require_single_host(tree)
    if isinstance(checked, Refusal):
        message = str(checked)
        if 'Assembly' in message and 'Part' in message:
            return Refusal(BOTH_HOSTS, BOTH_HOSTS_FIX)
        return Refusal(NO_PART, NO_PART_FIX)
    host, kind = checked
    if kind != 'part':
        return Refusal(NO_PART, NO_PART_FIX)
    if _host_assign_line(tree, host) <= 0:
        return Refusal(NO_ASSIGN.format(host=host), NO_ASSIGN_FIX)
    return host


def _part_assign_nodes(tree) -> list:
    found = []
    for node in getattr(tree, 'body', ()) or ():
        if not isinstance(node, ast.Assign) or len(node.targets) != 1:
            continue
        target, value = node.targets[0], node.value
        if not (isinstance(target, ast.Name) and isinstance(value, ast.Call)):
            continue
        func = value.func
        if isinstance(func, ast.Name) and func.id == 'Part':
            found.append(node)
        elif isinstance(func, ast.Attribute) and func.attr == 'Part':
            found.append(node)
    return found


def _plan_writes(source: str, tree, host: str, rows: list, aliases=None):
    conflict = first_unit_conflict(source)
    if isinstance(conflict, Refusal):
        return conflict
    nested = _first_non_toplevel_attr(tree, host, {SET_PROP_ATTR})
    if nested is not None:
        return _line_refusal(
            source, nested.lineno, NESTED_SET_PROP, NESTED_SET_PROP_FIX)
    foreign = _first_non_host_set_prop(tree, host)
    if foreign is not None:
        return _line_refusal(
            source, foreign.lineno, DYNAMIC_SET_PROP, DYNAMIC_SET_PROP_FIX)
    calls = _attr_calls(tree, host, {SET_PROP_ATTR})
    by_name: dict[str, list] = {}
    for stmt, call in calls:
        parsed = _literal_set_prop(call, source)
        if isinstance(parsed, Refusal):
            return parsed
        if parsed is None:
            return _line_refusal(
                source, call.lineno, DYNAMIC_SET_PROP, DYNAMIC_SET_PROP_FIX)
        by_name.setdefault(parsed['name'], []).append((stmt, call, parsed))
    for name, hits in by_name.items():
        if len(hits) > 1:
            _stmt, call, _parsed = hits[1]
            return _line_refusal(
                source, call.lineno, MULTI_SET_PROP, MULTI_SET_PROP_FIX)
    consumers = _prop_consumers(tree, host)
    constructor = _host_assign_line(tree, host)
    updates = []
    inserts = []
    touched = set()
    for row in rows:
        name = row['name']
        hits = by_name.get(name) or []
        origin = row.get('origin_name')
        is_update = bool(origin) or name in by_name
        if is_update and not hits:
            return Refusal(
                UNKNOWN_DEFINITION.format(name=name, host=host),
                UNKNOWN_DEFINITION_FIX,
            )
        if is_update:
            _stmt, call, parsed = hits[0]
            if row.get('unchanged') or _quantity_equal(parsed, row, aliases):
                continue
            updates.append((call, row))
            touched.add(name)
            continue
        if hits:
            return _line_refusal(
                source, hits[0][1].lineno, MULTI_SET_PROP, MULTI_SET_PROP_FIX)
        inserts.append(row)
        touched.add(name)
    first_new_consumer = None
    new_names = {row['name'] for row in inserts}
    for name in new_names:
        line = consumers.get(name)
        if line is not None and (
                first_new_consumer is None or line < first_new_consumer):
            first_new_consumer = line
    insert_before = constructor + 1
    for _stmt, call, _parsed in (
            item for hits in by_name.values() for item in hits):
        end = call.end_lineno or call.lineno
        if first_new_consumer is not None and end >= first_new_consumer:
            continue
        if end + 1 > insert_before:
            insert_before = end + 1
    if inserts:
        if first_new_consumer is not None and first_new_consumer <= constructor:
            return _line_refusal(
                source, first_new_consumer,
                CONSUMER_BEFORE_DEF, CONSUMER_BEFORE_DEF_FIX)
        if first_new_consumer is not None and insert_before > first_new_consumer:
            return _line_refusal(
                source, first_new_consumer, NO_SLOT, NO_SLOT_FIX)
        for row in inserts:
            line = consumers.get(row['name'])
            if line is not None and insert_before > line:
                return _line_refusal(
                    source, line, NO_SLOT, NO_SLOT_FIX)
    call_line = None
    if updates:
        call_line = updates[0][0].lineno
    return {
        'updates': updates,
        'inserts': inserts,
        'insert_before': insert_before,
        'touched': touched,
        'call_line': call_line,
    }


def _literal_set_prop(call, source: str | None = None):
    if call.keywords:
        return None
    if len(call.args) != 2:
        return None
    name_node, value_node = call.args
    if not (isinstance(name_node, ast.Constant)
            and isinstance(name_node.value, str) and name_node.value):
        return None
    parsed = parse_quantity_node(value_node, source)
    if parsed is None or isinstance(parsed, Refusal):
        return parsed
    copied = dict(parsed)
    copied['name'] = name_node.value
    return copied


def _literal_quantity(node, source: str | None = None):
    return parse_quantity_node(node, source)


def _quantity_equal(parsed: dict, row: dict, aliases=None) -> bool:
    """Exact authored spelling. Canonical equality is not a no-op."""
    del aliases
    if float(parsed['magnitude']) != float(row['magnitude']):
        return False
    return parsed['unit_name'] == row['unit']


def _cell_matches_authored_source(raw_value, unit, authored) -> bool:
    """True when the cell still holds the authored spelling. No parse."""
    if not isinstance(unit, str) or unit.strip() != authored['unit_name']:
        return False
    return _authored_value_spelling_matches(raw_value, authored)


def _authored_value_spelling_matches(raw_value, authored) -> bool:
    """True when the Value cell still holds the authored magnitude text."""
    return (
        isinstance(raw_value, str)
        and raw_value.strip() == authored['magnitude_text']
    )


def _row_matches_authored(value_text, raw_value, unit, authored) -> bool:
    if not isinstance(unit, str) or unit.strip() != authored['unit_name']:
        return False
    if isinstance(value_text, str) and value_text == authored['magnitude_text']:
        return True
    if isinstance(raw_value, (int, float)) and not isinstance(raw_value, bool):
        return float(raw_value) == float(authored['magnitude'])
    return False


def authored_set_prop_literals(source: str):
    """``{name: magnitude_text, unit_name, magnitude}`` from every set_prop.

    Walks the full AST, including dead branches. Overflow and underflow
    are a Refusal with remedy text; this never raises into the prefill
    path.
    """
    try:
        return _authored_set_prop_literals(source)
    except Exception as exc:
        return refuse_exception(exc)


def _authored_set_prop_literals(source: str):
    tree = _parse(source)
    if isinstance(tree, Refusal) or tree is None:
        return {}
    found: dict[str, dict] = {}
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        func = node.func
        if not (isinstance(func, ast.Attribute) and func.attr == SET_PROP_ATTR):
            continue
        parsed = _literal_set_prop(node, source)
        if isinstance(parsed, Refusal):
            return parsed
        if parsed is None:
            continue
        mag_text = _magnitude_source_text(source, node.args[1])
        found[parsed['name']] = {
            'magnitude_text': mag_text or _lossless_magnitude(parsed['magnitude']),
            'unit_name': parsed['unit_name'],
            'magnitude': parsed['magnitude'],
        }
    return found


def _magnitude_source_text(source: str, value_node) -> str | None:
    return magnitude_source_text(source, value_node)


def _lossless_magnitude(value: float) -> str:
    return display_magnitude(value)


def _prop_consumers(tree, host: str) -> dict[str, int]:
    found: dict[str, int] = {}
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        func = node.func
        if not (isinstance(func, ast.Attribute)
                and func.attr == PROP_ATTR
                and isinstance(func.value, ast.Name)
                and func.value.id == host):
            continue
        if node.keywords or len(node.args) != 1:
            continue
        arg = node.args[0]
        if not (isinstance(arg, ast.Constant) and isinstance(arg.value, str)):
            continue
        line = node.lineno or 0
        prev = found.get(arg.value)
        if prev is None or line < prev:
            found[arg.value] = line
    return found


def _first_non_host_set_prop(tree, host: str):
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        func = getattr(node, 'func', None)
        if not (isinstance(func, ast.Attribute) and func.attr == SET_PROP_ATTR):
            continue
        value = func.value
        if isinstance(value, ast.Name) and value.id == host:
            continue
        return node
    return None


def _ensure_unit_imports(source: str, units: list[str]):
    if not units:
        return source, {}
    tree = ast.parse(source)
    bound = _strict_imported_units(tree, source)
    if isinstance(bound, Refusal):
        return bound
    taken = set(_imported_names(tree)) | _assigned_names(tree)
    aliases = {}
    additions = []
    for unit in units:
        token = _emit_token_for(unit, bound)
        if token:
            aliases[unit] = token
            continue
        if '.' in unit:
            return Refusal(
                UNEXPORTED_UNIT.format(name=unit),
                UNEXPORTED_UNIT_FIX,
            )
        if unit in taken:
            return Refusal(
                UNIT_NAME_TAKEN.format(name=unit),
                UNIT_NAME_TAKEN_FIX,
            )
        aliases[unit] = unit
        additions.append(unit)
        taken.add(unit)
        bound[unit] = unit
    if not additions:
        return source, aliases
    text = _add_unit_imports(source, tree, additions)
    return text, aliases


def _emit_token_for(unit: str, bound: dict) -> str | None:
    if unit in bound:
        return bound[unit]
    if '.' in unit:
        prefix, attr = unit.rsplit('.', 1)
        if attr in bound:
            identity = bound[attr]
            if identity == unit or identity.startswith(prefix + '.'):
                return identity
        exported = exported_unit_attr(attr)
        if exported and exported in bound:
            identity = bound[exported]
            if identity.startswith(prefix + '.') or '.' in identity:
                return identity
        if exported:
            for identity in bound.values():
                if identity.startswith(prefix + '.'):
                    return f'{prefix}.{exported}'
        return None
    canon = canonical_unit_name(unit)
    for name, identity in bound.items():
        if identity == name and canonical_unit_name(name) == canon:
            return name
    return None


def _strict_imported_units(tree, source: str):
    """Identity ``from kenforma.units import mm, ...`` at module level only.

    Any other binding of a unit name — nested or star imports, aliases,
    Store/Del, except-as, def/class/args, global/nonlocal, match-case
    captures — is refused. ``import kenforma.units as u`` is the
    qualified form and is not a rebound.
    """
    state = inspect_unit_bindings(source, tree=tree, identity_only=True)
    if isinstance(state, Refusal):
        return state
    if state.conflicts:
        conflict = state.conflicts[0]
        if conflict.kind == 'untrusted':
            return conflict.refusal(source)
        aliased = conflict.is_alias or conflict.kind in (
            'aliased', 'misleading')
        return _line_refusal(
            source, conflict.lineno, DYNAMIC_SET_PROP,
            ALIASED_UNIT_FIX if aliased else REBOUND_UNIT_FIX,
        )
    bound: dict[str, str] = {
        local: local for local in state.locals_to_kind
    }
    if state.alias:
        for export in QUANTITY_EXPORTS:
            bound.setdefault(export, f'{state.alias}.{export}')
    return bound


def _assign_target_names(target) -> list[str]:
    if isinstance(target, ast.Name):
        return [target.id]
    if isinstance(target, (ast.Tuple, ast.List)):
        found = []
        for elt in target.elts:
            found.extend(_assign_target_names(elt))
        return found
    return []


def _assigned_names(tree) -> set[str]:
    names: set[str] = set()
    for node in getattr(tree, 'body', ()) or ():
        if isinstance(node, ast.Assign):
            for target in node.targets:
                names.update(_assign_target_names(target))
        elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            names.add(node.name)
    return names


def _add_unit_imports(source: str, tree, additions: list) -> str:
    lines = source.splitlines()
    extra = [name for name in additions if name and '.' not in name]
    if not extra:
        return source
    for node in getattr(tree, 'body', ()) or ():
        if not (isinstance(node, ast.ImportFrom)
                and node.module == 'kenforma.units'
                and (node.level or 0) == 0):
            continue
        if any(alias.name == '*' for alias in node.names):
            continue
        if node.end_lineno and node.end_lineno != node.lineno:
            continue
        line = lines[node.lineno - 1]
        if not _units_import_line_takes_name(node, line):
            continue
        lines[node.lineno - 1] = line.rstrip() + ', ' + ', '.join(extra)
        return _join(source, lines)
    after = _last_import_line(tree)
    block = f'from kenforma.units import {", ".join(extra)}'
    if after <= 0:
        new = [block, ''] + lines
    else:
        insert = [block]
        if after <= len(lines) and lines[after - 1].strip():
            insert = [''] + insert
        new = lines[:after] + insert + lines[after:]
    return _join(source, new)


def _parse_rewritten(source: str):
    parsed = require_parses(source)
    if isinstance(parsed, Refusal):
        return Refusal(EMITTED_SOURCE_INVALID, EMITTED_SOURCE_INVALID_FIX)
    return parsed


def _apply_updates(source: str, updates, aliases: dict):
    replacements = []
    for call, row in updates:
        fragment = _format_quantity(row, aliases)
        if isinstance(fragment, Refusal):
            return fragment
        replacements.append((call.args[1], fragment))
    return apply_node_replacements(source, replacements)


def _format_quantity(row: dict, aliases: dict) -> str:
    """Emit the entered magnitude with the *new* unit, never the old token."""
    unit = aliases.get(row['unit'], row['unit'])
    style = 'qualified' if '.' in str(unit) else 'bare'
    fragment = shared_format_quantity(
        row['magnitude'], unit, style,
        value_text=(
            None if row.get('keep_authored_magnitude_text')
            else row.get('value_text')),
    )
    if isinstance(fragment, Refusal):
        return fragment
    if row.get('keep_authored_magnitude_text'):
        authored = row.get('value_text')
        if isinstance(authored, str) and authored.strip():
            _magnitude, sep, spelling = fragment.partition(' * ')
            if sep:
                return f'{authored.strip()} * {spelling}'
    return fragment


def _format_set_prop(host: str, row: dict, aliases: dict):
    qty = _format_quantity(row, aliases)
    if isinstance(qty, Refusal):
        return qty
    return f"{host}.set_prop({row['name']!r}, {qty})"


def _insert_block_lines(source: str, before: int, lines: list[str]):
    if not lines:
        return source, before
    text, call_line = _insert_line(source, before, lines[0])
    current = call_line + 1
    for line in lines[1:]:
        text, current = _insert_line(text, current, line)
        current += 1
    return text, call_line


def _table_lines(part) -> list[str]:
    if part is None or not host_supports_part_properties(part):
        return ['  (none)']
    table = part.property_table() or {}
    if not table:
        return ['  (none)']
    lines = []
    for name in table:
        qty = table[name]
        kind = quantity_kind(qty) or LENGTH_KIND
        lines.append(_row_line(
            name, kind, quantity_magnitude(qty),
            quantity_unit_name(qty, kind=kind),
        ))
    return lines or ['  (none)']


def _row_line(name: str, kind: str, magnitude: float, unit: str,
              value_text: str | None = None) -> str:
    label = KIND_LABELS.get(kind, kind)
    shown = value_text.strip() if isinstance(value_text, str) and value_text.strip() else format_magnitude(magnitude)
    return f'  {name}  {label}  {shown}  {unit}'


def _source_impact(before: str, after: str) -> list[str]:
    if before == after:
        return ['  (source unchanged)']
    old_lines = before.splitlines()
    new_lines = after.splitlines()
    old_set = set(old_lines)
    new_set = set(new_lines)
    lines = []
    for index, line in enumerate(new_lines, start=1):
        if line in old_set:
            continue
        stripped = line.strip()
        if not stripped:
            continue
        lines.append(f'  Line {index}: {stripped}')
    for index, line in enumerate(old_lines, start=1):
        if line in new_set:
            continue
        stripped = line.strip()
        if not stripped:
            continue
        lines.append(f'  Removed line {index}: {stripped}')
    return lines or ['  (whitespace only)']


def _line_refusal(source: str, lineno: int, template: str, fix: str) -> Refusal:
    lines = source.splitlines()
    snippet = ''
    if 1 <= (lineno or 0) <= len(lines):
        snippet = lines[lineno - 1].strip()
    return Refusal(
        template.format(line=lineno, snippet=snippet),
        fix,
    )


__all__ = [
    'APPLY_LIFECYCLE_TIP',
    'ANGLE_KIND',
    'ANGLE_LABEL',
    'ANGLE_UNITS',
    'LENGTH_KIND',
    'LENGTH_LABEL',
    'LENGTH_UNITS',
    'LINK_TIP',
    'NO_PART',
    'NOT_A_PART',
    'NO_TARGET',
    'PREVIEW_EMPTY',
    'STALE_DOCK',
    'STALE_SOURCE',
    'STALE_TARGET',
    'UNBOUND',
    'UNCHANGED',
    'apply_part_properties_source',
    'authored_set_prop_literals',
    'document_unit_name',
    'format_evaluated',
    'host_supports_part_properties',
    'linked_dimension_kinds',
    'linked_property_usage',
    'preview_part_properties',
    'quantity_kind',
    'quantity_magnitude',
    'quantity_unit_name',
    'validate_property_rows',
]
