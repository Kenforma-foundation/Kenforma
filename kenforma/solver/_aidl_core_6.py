"""Extracted helper module `_aidl_core_6` (Wave 6A monolith burn-down)."""

from __future__ import annotations


from kenforma.solver import aidl as _aidl


def _inside_from_hinges(assembly, idents, units, seen) -> list[str]:
    """Inside from authored HINGE mates (consume round-trip).

    Four planar hinges (``±X`` / ``±Z``) on one pair. Two-arg
    when all offsets are flush. One third-arg when all four
    carry the same authored clearance (``offset_si = −clearance``).
    Differing offsets stay two-arg — not a min-of-four invent.
    Two ``±X`` hinges alone are not ``HorizontallyInside`` —
    that spelling is consume-only (no one-axis emit invent).
    Two ``±Y`` hinges alone are not ``VerticallyInside`` —
    that spelling is consume-only (no one-axis emit invent).
    Two ``±Z`` hinges alone are not ``LongitudinallyInside`` —
    that spelling is consume-only (no one-axis emit invent).
    Two ``±X`` hinges alone are not ``HorizontallyContains``
    — that spelling is consume-only (inverse
    HorizontallyInside; no one-axis emit invent).
    Two ``±Y`` hinges alone are not ``VerticallyContains``
    — that spelling is consume-only (inverse
    VerticallyInside; no one-axis emit invent).
    Two ``±Z`` hinges alone are not ``LongitudinallyContains``
    — that spelling is consume-only (inverse
    LongitudinallyInside; no one-axis emit invent).
    """
    groups: dict[tuple[int, int], dict[str, float]] = {}
    for mate in getattr(assembly, 'mates', ()) or ():
        if _aidl._mate_kind_name(mate) != 'HINGE':
            continue
        a = _aidl._canonical_face(getattr(mate, 'entity_a', None))
        b = _aidl._canonical_face(getattr(mate, 'entity_b', None))
        if a is None or b is None or a[0] is b[0]:
            continue
        if a[2] != b[2] or a[3] != b[3]:
            continue
        face = a[1]
        if face not in _aidl._INSIDE_FACES:
            continue
        if id(a[0]) not in idents or id(b[0]) not in idents:
            continue
        groups.setdefault((id(b[0]), id(a[0])), {})[face] = (
            _aidl._mate_offset_si(mate)
        )

    lines: list[str] = []
    for (id_inner, id_outer), faces in groups.items():
        if set(faces) != set(_aidl._INSIDE_FACES):
            continue
        left, right = idents[id_inner], idents[id_outer]
        key = ('Inside', left, right)
        if key in seen:
            continue
        seen.add(key)
        offsets = list(faces.values())
        first = offsets[0]
        if (
            any(abs(offset - first) > _aidl._SIZE_EPS_SI for offset in offsets[1:])
            or first >= -_aidl._SIZE_EPS_SI
        ):
            lines.append(f'AddConstraint(Inside({left}, {right}))')
            continue
        if units is None:
            units = _aidl.UnitSystem(_aidl.inch, _aidl.degree)
        gap = _aidl._format_si_length(-first, units)
        lines.append(f'AddConstraint(Inside({left}, {right}, {gap}))')
    return lines


def _planar_from_extents(extents, idents, assembly, units) -> list[str]:
    """Inside / Centered when both planar axes (X and Z) are authored.

    AIDL ``Inside`` is HorizontallyInside + VerticallyInside; Kenforma
    maps the planar combo to X and Z (the axes that already emit
    LeftOf / Above). One axis alone is not the combo — no inferred
    AABB on Y. HorizontallyInside is not invented from one-axis
    X extents. VerticallyInside is not invented from one-axis
    Y (or Z) extents — authored VerticallyInside is the
    one-axis ``±Y`` consume spelling (same axis as
    VerticallyCentered).     LongitudinallyInside is not
    invented from one-axis Z extents — authored
    LongitudinallyInside is the one-axis ``±Z`` consume
    spelling (the leftover planar Inside axis).
    HorizontallyContains is not invented from one-axis
    X extents — authored HorizontallyContains is the
    one-axis ``±X`` consume spelling (inverse
    HorizontallyInside).
    VerticallyContains is not invented from one-axis
    Y extents — authored VerticallyContains is the
    one-axis ``±Y`` consume spelling (inverse
    VerticallyInside).
    LongitudinallyContains is not invented from one-axis
    Z extents — authored LongitudinallyContains is the
    one-axis ``±Z`` consume spelling (inverse
    LongitudinallyInside).
    LongitudinallyCentered is not invented from one-axis
    Z extents — authored LongitudinallyCentered is the
    one-axis ``+Z`` consume spelling (the leftover planar
    Centered axis).
    LongitudinallyAligned is not invented from one-axis
    Z extents — authored LongitudinallyAligned is the
    Aligned longitudinal midplane alias of
    LongitudinallyCentered (same ``+Z`` consume spelling).
    CenteredHorizontally is not invented from one-axis
    X extents — authored CenteredHorizontally is the
    Centered horizontal midplane alias of
    HorizontallyCentered (same ``+X`` consume spelling).
    CenteredVertically is not invented from one-axis
    Y extents — authored CenteredVertically is the
    Centered vertical midplane alias of
    VerticallyCentered (same ``+Y`` consume spelling).
    AlignedHorizontally is not invented from one-axis
    X extents — authored AlignedHorizontally is the
    Aligned horizontal midplane word-order alias of
    HorizontallyAligned (same ``+X`` consume spelling).
    AlignedVertically is not invented from one-axis
    Y extents — authored AlignedVertically is the
    Aligned vertical midplane word-order alias of
    VerticallyAligned (same ``+Y`` consume spelling).
    AlignedLongitudinally is not invented from one-axis
    Z extents — authored AlignedLongitudinally is the
    Aligned longitudinal midplane word-order alias of
    LongitudinallyAligned (same ``+Z`` consume spelling).
    CenteredLongitudinally is not invented from one-axis
    Z extents — authored CenteredLongitudinally is the
    Centered longitudinal midplane alias of
    LongitudinallyCentered (same ``+Z`` consume spelling).
    CenteredWith is not invented from planar
    Centered — authored CenteredWith is the
    Centered planar combo alias of
    Centered (same ``+X``/``+Z`` consume spelling).
    TransverselyAligned / AlignedWith /
    VerticalCenterAligned / HorizontalCenterAligned /
    InsideWith / ContainsWith are not invented from
    planar Centered — leftover-slot after CenteredWith
    is empty (not first-class; do not invent).
    One authored nest clearance writes a third length when all four
    inward offsets agree.
    """
    by_pair: dict[tuple[int, int], dict[str, dict[str, float]]] = {}
    for (axis, id_first, id_second), slot in extents.items():
        if axis not in _aidl._PLANAR_AXES or '+' not in slot or '-' not in slot:
            continue
        by_pair.setdefault((id_first, id_second), {})[axis] = slot

    lines: list[str] = []
    seen: set[tuple[str, str, str]] = set()
    for (id_first, id_second), axes in by_pair.items():
        if not _aidl._PLANAR_AXES <= axes.keys():
            continue
        first_id, second_id = idents[id_first], idents[id_second]
        who = None
        for slot in axes.values():
            nest = _aidl._inside_from_extents(slot['+'], slot['-'])
            if nest is None or (who is not None and nest != who):
                who = None
                break
            who = nest
        if who is not None:
            left, right = ((second_id, first_id) if who == 'second'
                           else (first_id, second_id))
            key = ('Inside', left, right)
            if key not in seen:
                seen.add(key)
                clearance = _aidl._authored_nest_clearance(axes, who, units)
                if clearance is None:
                    lines.append(f'AddConstraint(Inside({left}, {right}))')
                else:
                    lines.append(
                        f'AddConstraint(Inside({left}, {right}, {clearance}))')
        if all(_aidl._centered_from_extents(slot['+'], slot['-'])
               for slot in axes.values()):
            key = ('Centered', first_id, second_id)
            if key not in seen:
                seen.add(key)
                lines.append(
                    f'AddConstraint(Centered({first_id}, {second_id}))')
    lines.extend(_aidl._inside_from_hinges(assembly, idents, units, seen))
    return lines


def _drawing_name(drawing) -> str:
    """Title-block title, else drawing number, else ``name``, else drawing."""
    meta = getattr(drawing, 'metadata', None)
    for attr in ('title', 'drawing_number'):
        value = getattr(meta, attr, None) if meta is not None else None
        if value:
            return str(value)
    name = getattr(drawing, 'name', None)
    if name:
        return str(name)
    return 'drawing'


def _emit_drawing(drawing) -> str:
    """Root ``Drawing`` (Jones et al.; deGravity/aidl Structure)."""
    return '\n'.join(_aidl._drawing_lines(drawing)) + '\n'


def _drawing_lines(drawing, _seen=None) -> list[str]:
    """Rows of a ``Drawing`` program (root ctor included)."""
    lines = [f'Drawing({_aidl._quote(_aidl._drawing_name(drawing))})']
    _aidl._append_drawing_members(lines, drawing, _seen)
    return lines


def _drawing_members(drawing):
    """Referenced models: ``part_refs`` first, then a duck-typed assembly."""
    refs = getattr(drawing, 'part_refs', None) or []
    for ref in refs:
        part = getattr(ref, 'part', None)
        if part is None:
            continue
        name = getattr(ref, 'name', None) or getattr(part, 'name', None)
        yield name, part
    assembly = getattr(drawing, 'assembly', None)
    if assembly is not None and _aidl._is_assembly(assembly):
        yield getattr(assembly, 'name', None), assembly


def _append_drawing_members(lines, drawing, _seen=None) -> None:
    """Solid / Assembly / nested Drawing children of a Drawing."""
    seen = set() if _seen is None else _seen
    marker = id(drawing)
    if marker in seen:
        return
    child_seen = seen | {marker}
    for i, (name, payload) in enumerate(_aidl._drawing_members(drawing)):
        label = name or getattr(payload, 'name', None) or f'c{i}'
        ident = label if _aidl._is_ident(label) else f'c{i}'
        if _aidl._is_assembly(payload):
            lines.append(f'{ident} = Assembly({_aidl._quote(label)})')
            _aidl._indent_child(lines, ident,
                          _aidl._drop_root(_aidl._assembly_lines(payload, child_seen)))
        elif _aidl._is_drawing(payload):
            lines.append(f'{ident} = Drawing({_aidl._quote(label)})')
            _aidl._indent_child(lines, ident,
                          _aidl._drop_root(_aidl._drawing_lines(payload, child_seen)))
        elif _aidl._is_part(payload):
            lines.append(f'{ident} = Solid({_aidl._quote(label)})')
            _aidl._indent_child(lines, ident, _aidl._drop_root(_aidl._part_lines(payload)))


def _append_sketch_body(lines, sketch, units) -> None:
    referenced = _aidl._referenced_names(sketch)
    fixed = _aidl._fixed_point_names(sketch)
    _aidl._append_entities(lines, sketch, units, referenced, names=None,
                     fixed=fixed)
    for expr in sketch.constraints:
        emitted = _aidl._emit_constraint(expr, units)
        if emitted is not None:
            lines.append(emitted)


def _part_sketches(part) -> dict:
    found = {}
    for feat in part.features:
        if feat.kind != 'sketch':
            continue
        sk = feat.params.get('sketch')
        if sk is not None and getattr(sk, 'name', None):
            found[sk.name] = sk
    return found


def _hole_bore_features(part) -> list:
    """One node per ``Part.hole`` — the stamped bore, not extra Hole ctors.

    Simple and tapped share this node (tapped Diameter is
    the tap-drill ``hole_diameter_si``, not thread major).
    Counterbore / countersink cuts fold into that same Hole
    as sibling circles + ``Diameter``. A second ``Hole()``
    ctor is not invented. Spotface is not stamped.
    """
    holes = []
    for feat in part.features:
        if not feat.params.get('hole_kind'):
            continue
        if feat.params.get('hole_role', 'bore') != 'bore':
            continue
        holes.append(feat)
    return holes


def _hole_cbore_csk_features(part, bore) -> list:
    """Counterbore / countersink cuts of the same ``Part.hole`` as ``bore``."""
    prefix = getattr(bore, 'name', None)
    if not prefix:
        return []
    from kenforma.part.feature_names import derived_companion_names
    wanted = set(derived_companion_names(prefix))
    found = []
    for feat in part.features:
        if feat.name not in wanted:
            continue
        if feat.params.get('hole_role') in {'counterbore', 'countersink'}:
            found.append(feat)
    return found


def _hole_child_sketch_names(part, holes) -> set:
    """Sketch names nested under Hole children (bore + cbore/csk)."""
    names = set()
    for feat in holes:
        name = feat.params.get('sketch')
        if name:
            names.add(name)
        for sib in _aidl._hole_cbore_csk_features(part, feat):
            sib_name = sib.params.get('sketch')
            if sib_name:
                names.add(sib_name)
    return names


def _hole_role_diameter_si(feat, bore):
    """Stamp that matches this circle — never the other sibling's Diameter.

    Tapped uses the tap-drill on ``hole_diameter_si``. Thread
    major / minor / clearance are not a second Diameter.
    Spotface is not a stamped role.
    """
    role = feat.params.get('hole_role', 'bore')
    if role == 'counterbore':
        return (feat.params.get('hole_counterbore_dia_si')
                or bore.params.get('hole_counterbore_dia_si'))
    if role == 'countersink':
        return (feat.params.get('hole_countersink_dia_si')
                or bore.params.get('hole_countersink_dia_si'))
    return feat.params.get('hole_diameter_si')


def _append_hole_child_sketches(body, sketches, part, bore, units) -> None:
    """Bore sketch first (established #722 / #1297), then cbore/csk."""
    nodes = [bore, *_aidl._hole_cbore_csk_features(part, bore)]
    for node in nodes:
        sk = sketches.get(node.params.get('sketch'))
        if sk is None:
            continue
        before = len(body)
        _aidl._append_sketch_body(body, sk, units)
        added = body[before:]
        if any('Diameter(' in row for row in added):
            continue
        dia = _aidl._emit_hole_diameter(
            sk, _aidl._hole_role_diameter_si(node, bore), units)
        if dia is not None:
            body.append(dia)
