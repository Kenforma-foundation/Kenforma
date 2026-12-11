"""Extracted helper module `_aidl_core_4` (Wave 6A monolith burn-down)."""

from __future__ import annotations

from typing import Optional

from kenforma.solver import aidl as _aidl


def _assembly_lines(assembly, _seen=None) -> list[str]:
    """Rows of an ``Assembly`` program (root ctor included)."""
    lines = [f'Assembly({_aidl._quote(assembly.name)})']
    _aidl._append_assembly_members(lines, assembly, _seen)
    lines.extend(_aidl._emit_mate_compositional(assembly))
    return lines


def _instance_payload(inst):
    """The Structure an instance carries — Assembly, Drawing, or Part."""
    for attr in ('assembly', 'drawing', 'part'):
        payload = getattr(inst, attr, None)
        if payload is None:
            continue
        if (_aidl._is_assembly(payload) or _aidl._is_drawing(payload)
                or _aidl._is_part(payload)):
            return payload
    return getattr(inst, 'part', None)


def _drop_root(rows: list[str]) -> list[str]:
    """Drop a Structure's own ctor line; keep children / geometry."""
    return [row for row in rows[1:] if row]


def _indent_child(lines: list[str], ident: str, nested: list[str]) -> None:
    if not nested:
        return
    lines.append(f'with {ident}:')
    lines.extend(f'    {row}' for row in nested)


def _instance_ident(inst, index: int) -> str:
    """Child ident for an assembly instance (matches the Solid/Assembly name)."""
    name = getattr(inst, 'name', None) or ''
    if name and _aidl._is_ident(name):
        return name
    return f's{index}'


def _assembly_child_idents(assembly) -> dict[int, str]:
    """``id(instance) → emit ident`` in assembly instance order."""
    return {id(inst): _aidl._instance_ident(inst, i)
            for i, inst in enumerate(getattr(assembly, 'instances', ()) or ())}


def _append_assembly_members(lines, assembly, _seen=None) -> None:
    """Emit one child Structure per instance. Recurses into assemblies."""
    seen = set() if _seen is None else _seen
    marker = id(assembly)
    if marker in seen:
        return
    child_seen = seen | {marker}
    for i, inst in enumerate(assembly.instances):
        ident = _aidl._instance_ident(inst, i)
        payload = _aidl._instance_payload(inst)
        if _aidl._is_assembly(payload):
            lines.append(f'{ident} = Assembly({_aidl._quote(inst.name)})')
            _aidl._indent_child(lines, ident,
                          _aidl._drop_root(_aidl._assembly_lines(payload, child_seen)))
        elif _aidl._is_drawing(payload):
            lines.append(f'{ident} = Drawing({_aidl._quote(inst.name)})')
            _aidl._indent_child(lines, ident,
                          _aidl._drop_root(_aidl._drawing_lines(payload, child_seen)))
        else:
            lines.append(f'{ident} = Solid({_aidl._quote(inst.name)})')
            part = payload if _aidl._is_part(payload) else None
            if part is None or not _aidl._hole_bore_features(part):
                continue
            _aidl._indent_child(lines, ident, _aidl._drop_root(_aidl._part_lines(part)))


def _mate_kind_name(mate) -> str:
    kind = getattr(mate, 'kind', None)
    return getattr(kind, 'name', None) or ''


def _canonical_face(entity):
    """``(instance, name, sign, axis)`` for an author-written canonical face.

    Named faces and axes return None — no normal / AABB inference.
    """
    name = getattr(entity, 'name', None)
    if name not in _aidl._CANONICAL_FACES:
        return None
    inst = getattr(entity, 'instance', None)
    if inst is None:
        return None
    return inst, name, name[0], name[1]


def _mate_face_pair(mate):
    """Two canonical faces on different instances, or None."""
    if _aidl._mate_kind_name(mate) not in _aidl._FACE_MATE_KINDS:
        return None
    a = _aidl._canonical_face(getattr(mate, 'entity_a', None))
    b = _aidl._canonical_face(getattr(mate, 'entity_b', None))
    if a is None or b is None:
        return None
    if a[0] is b[0]:
        return None
    if a[3] != b[3]:
        return None
    return a, b


def _mate_offset_si(mate) -> float:
    try:
        return float(getattr(mate, 'offset_si', 0.0) or 0.0)
    except (TypeError, ValueError):
        return 0.0


def _authored_placement_gap(mate, units) -> Optional[str]:
    """Optional third-arg length from an authored OFFSET mate.

    Paper AIDL placement is two-arg (flush). Kenforma writes the
    authored ``mate_distance`` only when ``|offset_si|`` is nonzero.
    A missing third argument stays flush — the gap is never invented.
    """
    if _aidl._mate_kind_name(mate) != 'OFFSET':
        return None
    offset_si = _aidl._mate_offset_si(mate)
    if abs(offset_si) <= _aidl._SIZE_EPS_SI:
        return None
    if units is None:
        units = _aidl.UnitSystem(_aidl.inch, _aidl.degree)
    return _aidl._format_si_length(offset_si, units)


def _placement_constraint(ctor: str, left_id: str, right_id: str,
                          mate, units) -> str:
    gap = _aidl._authored_placement_gap(mate, units)
    if gap is None:
        return f'AddConstraint({ctor}({left_id}, {right_id}))'
    return f'AddConstraint({ctor}({left_id}, {right_id}, {gap}))'


def _placement_from_opposing(a, b) -> Optional[tuple[str, object, object]]:
    """Above / LeftOf / InFront from opposing canonical faces on one axis.

    The instance that named ``-axis`` sits on the ``+axis`` side of
    the instance that named ``+axis``. ``Above`` and ``InFront`` put
    that minus-named instance on the left (AIDL "beyond"); ``LeftOf``
    puts the plus-named instance on the left.
    """
    inst_a, _name_a, sign_a, axis = a
    inst_b, _name_b, sign_b, _axis_b = b
    if sign_a == sign_b:
        return None
    ctor = _aidl._PLACEMENT_FROM_AXIS.get(axis)
    if ctor is None:
        return None
    plus = inst_a if sign_a == '+' else inst_b
    minus = inst_b if sign_a == '+' else inst_a
    if ctor in _aidl._PLACEMENT_MINUS_LEFT:
        return ctor, minus, plus
    return ctor, plus, minus


def _normalized_delta(first, second, a, b, offset_si: float) -> Optional[float]:
    """``second_face − first_face`` along ``+axis``, from the mate offset.

    ``offset_si`` is ``dot(b − a, n_a)``. Sign of ``n_a`` is the
    face sign the author wrote. Does not read world points.
    """
    inst_a, _name_a, sign_a, _axis = a
    inst_b, _name_b, sign_b, _axis_b = b
    if sign_a != sign_b:
        return None
    if inst_a is first and inst_b is second:
        a_is_first = True
    elif inst_b is first and inst_a is second:
        a_is_first = False
    else:
        return None
    if sign_a == '+':
        return offset_si if a_is_first else -offset_si
    return -offset_si if a_is_first else offset_si


def _authored_span_length(plus_delta, minus_delta, units) -> Optional[str]:
    """Optional third-arg from the authored plus/minus span difference.

    Paper AIDL Taller / Wider / Deeper are two-ref (``has_val=False``).
    Kenforma writes the authored size-delta only when the mate
    offsets make the spans differ. A missing third argument
    stays two-arg — the plus-face gap is never invented.
    """
    span = plus_delta - minus_delta
    if abs(span) <= _aidl._SIZE_EPS_SI:
        return None
    if units is None:
        units = _aidl.UnitSystem(_aidl.inch, _aidl.degree)
    return _aidl._format_si_length(abs(span), units)


def _size_constraint(ctor: str, left: str, right: str,
                     plus_delta, minus_delta, units) -> str:
    """Taller / Wider / Deeper line; third-arg only when the span is authored."""
    delta = _aidl._authored_span_length(plus_delta, minus_delta, units)
    if delta is None:
        return f'AddConstraint({ctor}({left}, {right}))'
    return f'AddConstraint({ctor}({left}, {right}, {delta}))'


def _size_from_extents(plus_delta, minus_delta) -> Optional[str]:
    """Taller / Wider / Deeper when the authored spans differ.

    ``plus_delta`` / ``minus_delta`` are ``second − first`` along
    ``+axis`` at the ``+`` and ``−`` faces. Height/width/depth of second
    minus first is ``plus_delta − minus_delta``.
    """
    span = plus_delta - minus_delta
    if abs(span) <= _aidl._SIZE_EPS_SI:
        return None
    return 'second' if span > 0.0 else 'first'


def _inside_from_extents(plus_delta, minus_delta) -> Optional[str]:
    """Who is strictly inside the other on one authored axis.

    ``first`` is inside ``second`` when its ``+`` face is behind
    ``second``'s ``+`` face and its ``−`` face is ahead of
    ``second``'s ``−`` face (``plus_delta > 0`` and
    ``minus_delta < 0``). The opposite signs nest ``second``
    inside ``first``. Touching extents are not Inside.
    """
    if plus_delta > _aidl._SIZE_EPS_SI and minus_delta < -_aidl._SIZE_EPS_SI:
        return 'first'
    if plus_delta < -_aidl._SIZE_EPS_SI and minus_delta > _aidl._SIZE_EPS_SI:
        return 'second'
    return None


def _centered_from_extents(plus_delta, minus_delta) -> bool:
    """True when authored midplanes align on this axis.

    Midplane delta is ``(plus_delta + minus_delta) / 2``. Equal
    spans that share a midplane (both deltas ~0) still Centered.
    """
    return abs(plus_delta + minus_delta) <= _aidl._SIZE_EPS_SI
