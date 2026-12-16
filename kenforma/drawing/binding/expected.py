"""
kenforma.drawing.binding.expected
==================================
Derive **expected geometric attributes** from a NamedFace by reading
the part's feature tree.

Each NamedFace carries an identifier (``Boss1.top``, ``Cut1.wall``,
``HolePattern.instance_2.Cut1.wall``, ``Boss1.side_3``) and a
``created_by`` feature name. From this plus the part's feature tree
we can predict what kind of OCC surface should correspond to the
NamedFace, plus its key geometric parameters (normal direction,
position, axis, radius).

What is predicted today:

  - extrude     → ``.top``, ``.bottom`` (planes on the sketch frame),
                  ``.side_N`` for closed line chains *and* for
                  ``sk.polyline`` profiles, ``.lateral`` as a cylinder
                  when the profile is a single circle
  - cut_extrude → ``.wall`` (cylinder with centre + radius + axis,
                  or a cone when ``Part.hole(kind='countersink')``
                  stamped ``hole_role='countersink'`` — the same
                  #656 keys STEP ``MakeCone`` already reads),
                  ``.bottom`` for blind cuts (planar disc), or
                  ``nonexistent`` for through-cuts — a cut that
                  covers a revolved host at the cut's own radius, or
                  a symmetric cut that covers every extrude host
                  under its footprint (``coffee_mug``'s ``FingerHole``)
  - revolve     → ``.lateral`` as the outermost surface the profile
                  sweeps (cylinder, cone or annulus); a partial
                  revolve's ``.start_cap`` / ``.end_cap`` are the
                  sketch-plane meridian and that plane rotated by
                  the authored angle (point + normal). A full
                  revolution has no caps (``nonexistent``)
  - cut_revolve → same, under the ``.lateral_inner`` name the
                  propagator emits
  - sweep       → a frustum: both end-cap planes, and ``.lateral`` as a
                  cylinder or a cone. With ``spine=``, the caps sit at
                  the path ends (not world-Z); ``.lateral`` is a
                  cylinder or cone when the spine is one line, a torus
                  when it is one arc and the radii match. An open
                  line-chain spine predicts those path-end caps and,
                  when the section radius is constant, the several
                  cylinders of ``.lateral`` (one name, several faces).
                  A taper along a chain interpolates the section
                  radius by path length — one cone per segment,
                  not one frustum for the whole walk. An open
                  polyline spine is that same chain under one
                  ``sk.polyline`` (the spelling ``_open_wire``
                  already builds). A taper along an arc is a
                  ``canal`` (linear-radius pipe along the spine),
                  not a torus
  - loft        → ``.start`` / ``.end`` planes on the first and last
                  section; ``.lateral`` as a cylinder or a cone when
                  both sections are coaxial circles; ``.side_N`` as a
                  plane when corresponding polygon edges are coplanar.
                  An eccentric (offset-axis) circle loft stays
                  ``unknown`` on ``.lateral`` — ThruSections does not
                  build a cone there. Two closed ``curve_points``
                  sections (an airfoil vane) give a ``loft``
                  prediction with disc sections, so the matcher's
                  ``loft`` kind can bind the B-spline lateral
  - revolve of a closed line/arc chain → ``.lateral_N`` per segment;
                  an arc segment is a ``torus`` (``sphere`` when its
                  centre is on the axis)
  - pattern_linear → translate the source feature's attrs along
                     the pattern direction
  - pattern_circular → rotate the source feature's attrs around
                       the pattern axis
  - mirror         → reflect the source feature's attrs through a
                     principal XY/XZ/YZ plane (including offset)
  - draft          → ``Part.draft`` writes ``faces`` / ``angle_si`` /
                     ``direction`` / ``neutral``. A later draft of
                     this identifier tilts a predicted plane about
                     the hinge, or turns a cylinder whose axis is
                     parallel to the pull into the cone OCC builds.
                     A cap (parallel to pull) or an oblique
                     cylinder is left alone rather than invented
  - fillet / chamfer rim → ``<cap>.<hole>.rim.fillet`` is the torus
                     OCC builds when whole-face rounding crosses a
                     circular hole (the name the propagator already
                     writes). ``Part.fillet`` writes ``radius_si`` /
                     ``selector``. ``<cap>.<hole>.rim.chamfer`` is
                     the 45° cone OCC builds: ``Part.chamfer`` writes
                     ``distance_si`` / ``selector``; equal-distance
                     cuts ``d`` on the cap and ``d`` on the wall.
                     A countersink rim stays ``unknown``
                     (plane ∩ cone — not invented)
  - shell          → ``.inner`` is the inward offset of a lone
                     extrude host (the names the propagator already
                     writes). A circular host's cavity wall is the
                     coaxial cylinder of radius R − t; a polygonal
                     host's cavity is the offset planes of the
                     surviving sides and un-opened caps. ``.outer``
                     is the host lateral alongside, when that
                     lateral is a cylinder. A cut, rounding, draft,
                     pattern, or non-extrude host stays ``unknown``
  - import_step    → identity: the face's own measured OCC attributes
                     (``identity=True``). Not a feature-tree guess.
                     The binding audit must count these separately.

Standards-helper **role** suffixes (``.bore``, ``.counterbore``,
``.counterbore_floor``, ``.raised_face_top``, ``.bolt_hole``, the
bolt-head/shaft roles, the o-ring groove roles) resolve to the
geometric suffix they sit on — the kernel's own ``_cut_roles`` /
``_flange_roles`` / ``_bolt_roles`` / ``_groove_roles`` mapping —
and carry ``alongside: True`` so the matcher can share the OCC face
with that geometric name rather than putting the two in competition.

Still returns ``unknown`` → graceful skip:

  - ``.lateral`` for extrude profiles that aren't a single circle:
    ellipses and equation-driven curves (no analytic surface to
    predict), and annular profiles, where one NamedFace stands for two
    OCC cylinders (1-to-many)
  - cut_extrude walls and floors for non-circular profiles
  - loft ``.lateral`` when the sections are eccentric, non-circular
    (other than two closed ``curve_points`` sections), non-parallel,
    or more than two; loft ``.side_N`` when the
    corresponding edges are not coplanar
  - sweep ``.lateral`` when the spine is a closed loop or mixed
    entities. A constant-section line-chain or open polyline
    ``.lateral`` is the several cylinders; a taper along that
    walk is the several cones (radius interpolated by path
    length). A taper along a single arc is a canal, not a
    torus. Inventing a single frustum for a multi-segment
    walk is not
  - a countersink ``.rim.fillet`` — plane ∩ cone, not the
    torus the fillet path emits or the 45° cone the chamfer
    path emits
  - shell ``.inner`` / ``.outer`` when the host is not a lone
    extrude (a cut, rounding, draft, pattern, revolve, sweep,
    loft, or import). A polygonal ``.outer`` stays ``unknown``
    — the surviving host names already bind that skin

Everything sketch-derived goes through :mod:`._frame`, which owns the
sketch-2D → world-mm conversion and the "direction resolves against
the plane normal" rule that ``export.step`` builds with.

The matcher in ``match.py`` treats ``kind='unknown'`` and
``kind='nonexistent'`` as 'don't bind'. The SVG backend's
graceful-degradation handles the resulting UnboundFaceError.
"""

from __future__ import annotations

import math
from typing import TYPE_CHECKING

from kenforma.drawing.binding._frame import (
    extrude_axis,
    lift_point,
    lift_vector,
    outward_side_normal_2d,
    polygon_signed_area,
    sketch_frame,
)
from kenforma.geometry._propagation import pattern_axis_unit

if TYPE_CHECKING:
    from kenforma.geometry.face import NamedFace
    from kenforma.part import Part


def face_stem(node):
    """``feature_names.face_stem``, imported when a face is named.

    A module-level import of ``kenforma.part.feature_names`` loads
    the whole part package. Drawing export of a sheet that never
    asks for a face must not.
    """
    from kenforma.part.feature_names import face_stem as _face_stem
    return _face_stem(node)


def lookup_sketch(part, name):
    """``feature_names.lookup_sketch``, imported on first use."""
    from kenforma.part.feature_names import lookup_sketch as _lookup_sketch
    return _lookup_sketch(part, name)


def lookup_face_source(part, name):
    """``feature_names.lookup_face_source``, imported on first use."""
    from kenforma.part.feature_names import (
        lookup_face_source as _lookup_face_source,
    )
    return _lookup_face_source(part, name)


#: Below this, two radii on a revolved profile are the same radius and the
#: surface between them is a cylinder rather than a cone. Loose enough to
#: absorb a profile authored in inches and converted, tight enough that a
#: real 1:1000 taper still reads as a cone.
_RADIAL_EPS_MM = 1e-6

#: Below this, a profile segment spans no distance along the axis, so it
#: sweeps an annulus rather than a cone.
_AXIAL_EPS_MM = 1e-6

#: How close a cut's axial span must come to a revolved host's material
#: at the cut's own radius before the floor is called gone, in mm.
#:
#: One micron — the same margin ``_propagation._CONSUMED_MARGIN_SI``
#: uses when the kernel proves a through-cut from boxes. Far enough
#: past float noise on an inch-authored flange, nowhere near the
#: 2.54 mm overshoot the B16.5 bolt holes are authored with.
_THROUGH_MARGIN_MM = 1e-3

#: ``|cut_dir · revolve_axis|`` at or above this means the cut runs
#: along the revolve, so the host's axial span at one radius is the
#: thickness the cut sees. A cut across the axis (coffee_mug's
#: ``FingerHole``) is refused rather than projected to a point.
_PARALLEL_DOT = 1.0 - 1e-6

#: Re-entrancy for draft apply. ``draft_neutral_origin_si`` of a
#: named face calls ``named_face_frame`` → ``expected_attrs``.
#: That lookup must see the *un-drafted* hinge, not this face.
_DRAFT_APPLY_DEPTH = 0

#: OCC session unit. ``expected_attrs`` and ``occ_face_attrs``
#: speak millimetres; ``drafted_plane`` / ``drafted_cylinder``
#: speak SI metres.
_MM_TO_M = 1e-3


def expected_attrs(named_face: 'NamedFace', part: 'Part') -> dict:
    """Derive expected attributes for a ``NamedFace`` from the feature tree.

    Returns a dict in the same shape as ``occ_attrs.occ_face_attrs``
    so the scorer in ``match.py`` compares apples to apples.

    Special return values:
      - ``{'kind': 'unknown', 'reason': str}`` — can't predict this face
        (feature kind not yet handled, or sketch-profile not parsed)
      - ``{'kind': 'nonexistent', 'reason': str}`` — the NamedFace's
        suffix doesn't correspond to any OCC face geometrically
        (e.g. through-cut bottom)

    Cached on the ``NamedFace`` as ``(tree_token, attrs)``. Castle
    asks once per name from ``_matched_occ_faces`` and again from
    grouping-peer discovery (#3264). ``NamedFace`` is stable across
    part edits, so the slot is keyed by ``_feature_tree_token``
    (rollback, in-flight feature, feature list, kinds, suppress,
    scalar params). A later draft, suppress, or depth change
    misses. A draft-neutral re-entry (``_DRAFT_APPLY_DEPTH``)
    must see the un-drafted hinge, so that path skips the cache.
    """
    token = None
    if not _DRAFT_APPLY_DEPTH:
        token = _feature_tree_token(part)
        cached = getattr(named_face, '_cached_expected_attrs', None)
        if cached is not None:
            stored_token, stored = cached
            if stored_token == token:
                return stored
    attrs = _expected_attrs_from_tree(named_face, part)
    if not _DRAFT_APPLY_DEPTH:
        try:
            named_face._cached_expected_attrs = (token, attrs)
        except AttributeError:
            pass
    return attrs


def _expected_attrs_from_tree(named_face: 'NamedFace', part: 'Part') -> dict:
    identifier = named_face.identifier

    ops, src_feature, suffix = _peel_wrappers(identifier, part)
    if src_feature is None:
        return {'kind': 'unknown',
                'reason': f'could not decompose identifier {identifier!r}'}

    feature_node = lookup_face_source(part, src_feature)
    if feature_node is None:
        return {'kind': 'unknown',
                'reason': f'feature {src_feature!r} not in index'}

    # Rounding faces are named under the face they round
    # (``Boss1.top.side_0.fillet``), so the identifier decomposes to the
    # *extrude* and the per-kind dispatch below would hand it to
    # ``_extrude_attrs``, which knows nothing about rounding. Intercept
    # first. Wrapper transforms below still apply: a fillet on a
    # mirrored or patterned instance composes its identifier the same
    # way everything else does.
    if suffix.endswith(('.fillet', '.chamfer')):
        return _apply_wrappers(
            _rounding_attrs(feature_node, suffix, part), ops, part)

    # A standards-helper role sits on a geometric suffix the per-kind
    # branches already predict. Rewrite first so ``.bore`` is the same
    # cylinder as ``.wall``, not a new unknown. ``alongside`` tells the
    # matcher the two names share a face rather than compete for it —
    # the competition answer `docs/decisions.md`'s role-names entry
    # left to this seat.
    geometric = _role_geometric_suffix(feature_node, suffix, part)
    alongside = geometric is not None
    if alongside:
        suffix = geometric

    # Per-kind derivation for the base (no wrapper) case
    kind = feature_node.kind
    if kind == 'extrude':
        attrs = _extrude_attrs(feature_node, suffix, part)
        # Same-side fused undersides (volute ScrollBody / FrontRing
        # at z = 0) are one OCC face and two names. ``alongside``
        # lets them share; ``same_side_partner`` is who already
        # won the face when this name never cleared the gap gate.
        if (suffix in ('top', 'bottom')
                and attrs.get('kind') not in ('unknown', 'nonexistent')):
            from kenforma.geometry._propagation import (
                same_side_merge_partner,
            )
            partner = same_side_merge_partner(feature_node, suffix, part)
            if partner is not None:
                attrs = dict(attrs)
                attrs['alongside'] = True
                attrs['same_side_partner'] = partner
    elif kind == 'cut_extrude':
        attrs = _cut_extrude_attrs(feature_node, suffix, part)
    elif kind == 'revolve':
        attrs = _revolve_attrs(feature_node, suffix, part)
    elif kind == 'cut_revolve':
        attrs = _cut_revolve_attrs(feature_node, suffix, part)
    elif kind == 'sweep':
        attrs = _sweep_attrs(feature_node, suffix, part)
    elif kind == 'loft':
        attrs = _loft_attrs(feature_node, suffix, part)
    elif kind == 'shell':
        attrs = _shell_attrs(feature_node, suffix, part)
    elif kind == 'import_step':
        attrs = _import_step_identity_attrs(feature_node, suffix, part)
    else:
        return {'kind': 'unknown',
                'reason': f'no derivation for feature kind {kind!r}'}

    if alongside and attrs.get('kind') not in ('unknown', 'nonexistent'):
        attrs = dict(attrs)
        attrs['alongside'] = True

    if attrs.get('identity'):
        # Identity attrs are already in world millimetres. A pattern
        # or mirror of an imported body is not an S1 thing.
        # Draft of an imported face is S1 remnant identity
        # (``predicted_drafted_import_attrs``), not a scored guess.
        return attrs

    seed_id = f'{src_feature}.{suffix}'
    # Seed-space drafts first (draft-then-pattern), then the
    # wrappers, then instance-space drafts (pattern-then-draft).
    # ``named_face_frame`` re-enters here for a named-face
    # neutral — skip the draft pass on that lookup so a
    # ``neutral='Boss.bottom'`` cannot recurse into this face.
    global _DRAFT_APPLY_DEPTH
    if _DRAFT_APPLY_DEPTH:
        return _apply_wrappers(attrs, ops, part)
    _DRAFT_APPLY_DEPTH += 1
    try:
        attrs = _apply_drafts_to_attrs(attrs, part, seed_id)
        attrs = _apply_move_faces_to_attrs(attrs, part, seed_id)
        attrs = _apply_rotate_faces_to_attrs(attrs, part, seed_id)
        attrs = _apply_wrappers(attrs, ops, part)
        if identifier != seed_id:
            attrs = _apply_drafts_to_attrs(attrs, part, identifier)
            attrs = _apply_move_faces_to_attrs(attrs, part, identifier)
            attrs = _apply_rotate_faces_to_attrs(attrs, part, identifier)
        return attrs
    finally:
        _DRAFT_APPLY_DEPTH -= 1


def _import_step_identity_attrs(node, suffix: str, part) -> dict:
    """The imported face's own measured attributes.

    Outline §3: an imported face has no feature-tree prediction.
    The prediction *is* the face. Marked ``identity=True`` so the
    binding audit counts these separately from scored matches —
    folding them into the percentage would inflate a number the
    project has spent nine rounds measuring honestly.
    """
    from kenforma.geometry.step_import import (
        occ_available,
        occ_face_for_import_suffix,
    )

    if not occ_available():
        return {
            'kind': 'unknown',
            'reason': 'import_step identity binding needs OpenCASCADE',
            'identity': True,
        }
    try:
        face = occ_face_for_import_suffix(part, node, suffix)
    except Exception as exc:
        return {
            'kind': 'unknown',
            'reason': f'import_step identity failed: {exc}',
            'identity': True,
        }
    if face is None:
        return {
            'kind': 'unknown',
            'reason': f'no imported face {node.name}.{suffix}',
            'identity': True,
        }
    from kenforma.drawing.binding.occ_attrs import occ_face_attrs
    attrs = dict(occ_face_attrs(face))
    attrs['identity'] = True
    return attrs


def _peel_wrappers(identifier: str, part: 'Part'):
    """Peel pattern and mirror prefixes, outermost first.

    Returns ``(ops, src_feature, suffix)`` where ``ops`` is a list of
    ``('pattern', (name, idx))`` or ``('mirror', node)`` in the order
    they appear on the identifier — outermost first, the same order
    the solid is built in when applied from the inside.

    A bare ``Boss.top`` yields no ops. ``Mir.Boss.top`` yields one
    mirror. ``Mir.BossRow.instance_1.Boss.top`` is a mirror *of* a
    pattern; ``MirRow.instance_1.Mir.Boss.top`` is a pattern *of* a
    mirror. Applying ``ops`` innermost-first (reversed) is what keeps
    those two from predicting each other's hole.
    """
    ops = []
    rest = identifier
    seen = set()
    while rest:
        pattern_chain, src_feature, suffix = _decompose_identifier(rest)
        if src_feature is None:
            return ([], None, None)
        for item in pattern_chain:
            ops.append(('pattern', item))
        node = lookup_face_source(part, src_feature)
        if node is not None and node.kind == 'mirror' and suffix:
            if src_feature in seen:
                return ([], None, None)
            seen.add(src_feature)
            ops.append(('mirror', node))
            rest = suffix
            continue
        return ops, src_feature, suffix
    return ([], None, None)


def _apply_wrappers(attrs: dict, ops, part) -> dict:
    """Apply peeled pattern/mirror ops innermost first."""
    for kind, payload in reversed(ops):
        if kind == 'pattern':
            pattern_feature, pattern_idx = payload
            pat_node = lookup_face_source(part, pattern_feature)
            if pat_node is not None:
                attrs = _apply_pattern_transform(attrs, pat_node, pattern_idx)
        elif kind == 'mirror':
            attrs = _apply_mirror_transform(attrs, payload)
    return attrs


def _role_geometric_suffix(node, suffix: str, part) -> str | None:
    """The geometric suffix a standards-helper role sits on, or ``None``.

    The kernel already knows the mapping: ``_cut_roles`` returns
    ``{geometric: role}`` and the revolve helpers return
    ``{lateral position: role}``. Asking them is what keeps a role
    from being predicted as something the registry never named, and
    what refuses an ordinary circular cut that happens to be called
    ``bore`` by a caller. No new names are minted here.
    """
    from kenforma.geometry._propagation import (
        _bolt_roles, _cut_roles, _flange_roles, _groove_roles,
    )

    for geometric, role in (_cut_roles(node, part) or {}).items():
        if role == suffix:
            return geometric
    for lookup in (_flange_roles, _bolt_roles, _groove_roles):
        for position, role in (lookup(node, part) or {}).items():
            if role == suffix:
                return f'lateral_{position}'
    return None


def _through_pattern_chain(attrs: dict, pattern_chain, part) -> dict:
    """Apply every level of a pattern chain to a base face's attrs.

    **Innermost first**, which is the order the solid is built in:
    ``FeatureEvaluator._flatten_pattern`` composes ``outer.Multiplied(
    inner)`` and applies it to the primitive seed, so the inner
    displacement happens first and the outer one carries the result.
    Applying them the other way round would put every doubly-nested
    instance somewhere no hole is — which is worse than the ``unknown``
    this replaces, because a wrong prediction binds to *something*.

    ``pattern_chain`` arrives outermost first, so it is walked in
    reverse.
    """
    for pattern_feature, pattern_idx in reversed(pattern_chain):
        pat_node = lookup_face_source(part, pattern_feature)
        if pat_node is not None:
            attrs = _apply_pattern_transform(attrs, pat_node, pattern_idx)
    return attrs


# ── Rounding (K1) ────────────────────────────────────────────────────────────

def _chamfer_is_asymmetric(params) -> bool:
    return (params.get('distance2_si') is not None
            or params.get('angle_rad') is not None
            or bool(params.get('flip')))


def _rounding_size_mm(part, rounding, kind: str, side_index):
    """Millimetres of this rounding on ``side_index``, or the feature's size.

    A fillet set that lists the side uses that set's radius. Otherwise
    the largest set radius stands in, so a sets-only fillet is not
    read as size 0. An equal chamfer uses ``distance_si``.
    """
    params = rounding.params or {}
    if kind == 'fillet':
        chosen = None
        if side_index is not None and params.get('sets'):
            from kenforma.geometry.rounding_select import (
                edge_index_to_side, parse_edge_identifier,
            )
            for group in params.get('sets') or ():
                radius = group.get('radius_si')
                for ident in group.get('edges') or ():
                    parsed = parse_edge_identifier(ident)
                    if parsed is None:
                        continue
                    if edge_index_to_side(
                            part, parsed[0], parsed[1]) == side_index:
                        chosen = float(radius or 0.0)
                        break
                if chosen is not None:
                    break
        if chosen is None:
            values = []
            if params.get('radius_si'):
                values.append(float(params['radius_si']))
            for group in params.get('sets') or ():
                if group.get('radius_si'):
                    values.append(float(group['radius_si']))
            chosen = max(values) if values else 0.0
        return chosen * 1000.0
    return float(params.get('distance_si') or 0.0) * 1000.0


def _rounding_feature_for(part, rounded_id: str, kind: str):
    """The fillet/chamfer node that created ``<rounded_id>.side_<i>.<kind>``.

    Whole-face stores ``selector == rounded_id``. Named-edge stores
    ``<rounded_id>.edge_<N>`` in ``selector`` / ``selectors``. Either
    form is the same feature kind — look up both so a radius callout
    on a named-edge rounding still binds.
    """
    from kenforma.geometry.rounding_select import (
        rounding_edge_ids, rounding_face_id,
    )

    for node in part.features:
        if kind == 'fillet':
            if node.kind not in ('fillet', 'fillet_variable'):
                continue
        elif node.kind != kind:
            continue
        params = node.params or {}
        if params.get('selector') == rounded_id:
            return node
        if rounding_face_id(params) == rounded_id:
            return node
        if any(ident.startswith(rounded_id + '.edge_')
               for ident in rounding_edge_ids(params)):
            return node
    return None


def _rounding_attrs(extrude_node, suffix: str, part) -> dict:
    """Predict the face a fillet or chamfer put along one edge.

    ``<face>.side_<i>.<kind>`` is the rounding along the edge the rounded
    face shares with ``side_<i>`` of the same extrude. Both of those
    faces are ones ``_extrude_attrs`` already derives, and the rounding
    follows from the pair. Writing ``t`` for the rounded face's outward
    normal, ``s`` for the side's, and ``e`` for a point on their shared
    edge:

      * a **fillet** is a cylinder of radius r whose axis runs along the
        edge, pushed r into the material from each face: direction
        ``s × t``, through ``e - r·s - r·t``;
      * a **chamfer** at 45° is a plane through ``e - d·s`` (on the
        rounded face) and ``e - d·t`` (on the side), so its normal is
        ``s + t`` normalised.

    Both were checked against the built solid before being written here,
    not derived on paper: on a 2×2×1 inch box with a 3 mm rounding of
    the top face, all four predicted fillet axes and all four predicted
    chamfer planes match what OCC reports, exactly.

    The anchor point need not be the one OCC chose. ``match.py`` scores
    a cylinder by perpendicular distance to its axis and a plane by
    distance to the plane, precisely because an anchor may sit anywhere
    on the axis or anywhere in the plane.

    The size comes from the rounding feature, which the identifier does
    not name — so it is found by its selector. That is unambiguous
    because v1 rounds whole faces: two roundings of one face would
    collide on these identifiers, which is a reason to refuse the second
    rather than a reason to spell them differently.

    A hole that opens onto the rounded cap is a different edge: not
    ``side_<i>``, so the name is ``<cap>.<hole>.rim.<kind>``. A
    fillet of that rim is a torus (below). A chamfer of it is the
    45° cone (also below).
    """
    if suffix.endswith('.rim.fillet') or suffix.endswith('.rim.chamfer'):
        return _rounding_rim_attrs(extrude_node, suffix, part)

    rounded_suffix, _, kind = suffix.rpartition('.')
    rounded_suffix, _, side_part = rounded_suffix.rpartition('.')
    if not side_part.startswith('side_') or not rounded_suffix:
        return {'kind': 'unknown',
                'reason': f'{suffix!r} is not <face>.side_<i>.{kind}'}
    index_text = side_part[len('side_'):]
    if not index_text.isdigit():
        return {'kind': 'unknown',
                'reason': f'{side_part!r} does not end in an integer'}

    rounded_id = f'{face_stem(extrude_node)}.{rounded_suffix}'
    rounding = _rounding_feature_for(part, rounded_id, kind)
    if rounding is None:
        return {'kind': 'unknown',
                'reason': f'no {kind} feature rounds {rounded_id!r}'}

    rounded = _extrude_attrs(extrude_node, rounded_suffix, part)
    side = _extrude_attrs(extrude_node, side_part, part)
    if rounded.get('kind') != 'plane' or side.get('kind') != 'plane':
        return {'kind': 'unknown',
                'reason': f'{rounded_id!r} or its {side_part} is not planar'}

    t = _unit(rounded['normal'])
    s = _unit(side['normal'])
    params = rounding.params or {}
    if kind == 'chamfer' and _chamfer_is_asymmetric(params):
        return {
            'kind': 'unknown',
            'reason': 'an asymmetric chamfer is not the 45° plane',
        }
    if kind == 'fillet' and params.get('radius_end_si') is not None:
        return {
            'kind': 'unknown',
            'reason': (
                'S-shaped two-radius law (OCC Add(R1, R2, E)); '
                'rail is a BSpline, not a cylinder'
            ),
        }
    if rounding.kind == 'fillet_variable':
        return {
            'kind': 'unknown',
            'reason': (
                'multi-point radius law (OCC (u, r) array); '
                'rail is a BSpline, not a cylinder'
            ),
        }
    size_mm = _rounding_size_mm(part, rounding, kind, int(index_text))
    if size_mm <= 0.0:
        return {'kind': 'unknown', 'reason': 'rounding has no positive size'}

    # A point on the shared edge: the side face's anchor lifted onto the
    # plane of the rounded face.
    side_point = [float(c) for c in side['point']]
    rounded_point = [float(c) for c in rounded['point']]
    gap = sum((rounded_point[k] - side_point[k]) * t[k] for k in range(3))
    edge = [side_point[k] + gap * t[k] for k in range(3)]

    if kind == 'fillet':
        axis = (s[1] * t[2] - s[2] * t[1],
                s[2] * t[0] - s[0] * t[2],
                s[0] * t[1] - s[1] * t[0])
        return {
            'kind':   'cylinder',
            'axis':   _unit(axis),
            'radius': size_mm,
            'point':  tuple(edge[k] - size_mm * s[k] - size_mm * t[k]
                            for k in range(3)),
        }

    on_rounded = [edge[k] - size_mm * s[k] for k in range(3)]
    on_side    = [edge[k] - size_mm * t[k] for k in range(3)]
    normal = _unit([s[k] + t[k] for k in range(3)])
    if not any(normal):
        return {'kind': 'unknown',
                'reason': 'the two faces are anti-parallel, so a 45° '
                          'chamfer between them is not a plane'}
    return {
        'kind':   'plane',
        'normal': normal,
        'point':  tuple((on_rounded[k] + on_side[k]) / 2.0 for k in range(3)),
    }


def _unit(vector) -> tuple:
    magnitude = math.sqrt(sum(float(c) * float(c) for c in vector))
    if magnitude == 0.0:
        return (0.0, 0.0, 0.0)
    return tuple(float(c) / magnitude for c in vector)


def _rounding_rim_attrs(host_node, suffix: str, part) -> dict:
    """Torus or 45° cone of a hole rim whole-face rounding crosses.

    The propagator already names ``<cap>.<hole>.rim.fillet`` /
    ``.rim.chamfer`` (#400). ``Part.fillet`` writes ``radius_si`` /
    ``selector``; ``Part.chamfer`` writes ``distance_si`` /
    ``selector``. The hole is a ``cut_extrude`` whose ``.wall`` is
    the cylinder this module already predicts.

    A rolling-ball fillet of that plane ∩ cylinder — material
    outside the hole, the same edge whole-face rounding takes — is
    the torus OCC builds:

      * ``minor_radius`` = fillet radius
      * ``major_radius`` = hole radius + fillet radius
      * ``center`` = hole axis ∩ cap plane, then offset into the
        material by the fillet radius
      * ``axis`` = the hole axis

    An equal-distance 45° chamfer of the same edge is the cone OCC
    builds (``distance=`` is the only form ``Part.chamfer`` writes):

      * at the cap the opening is R + d
      * at depth d into the material the hole is still R
      * apex + signed half-angle come from :func:`_frustum_lateral`
        so they score the way every other kenforma cone scores

    A countersink rim is plane ∩ cone — not a torus and not this
    45° cone. It stays ``unknown``. Patterned holes keep the hole's
    own identifier (``HolePattern.instance_2.Cut1``), so the wall
    prediction is transformed by that chain before the torus or
    cone is built.
    """
    body, _, kind = suffix.rpartition('.')
    if not body.endswith('.rim'):
        return {'kind': 'unknown',
                'reason': f'{suffix!r} is not <cap>.<hole>.rim.{kind}'}
    rest = body[:-len('.rim')]
    cap, _, hole_path = rest.partition('.')
    if cap not in ('top', 'bottom') or not hole_path:
        return {'kind': 'unknown',
                'reason': f'{suffix!r} is not <cap>.<hole>.rim.{kind}'}
    if kind not in ('fillet', 'chamfer'):
        return {'kind': 'unknown',
                'reason': f'{suffix!r} is not a fillet or chamfer rim'}

    cap_id = f'{face_stem(host_node)}.{cap}'
    rounding = _rounding_feature_for(part, cap_id, kind)
    if rounding is None:
        return {'kind': 'unknown',
                'reason': f'no {kind} feature rounds {cap_id!r}'}
    params = rounding.params or {}
    if kind == 'chamfer' and _chamfer_is_asymmetric(params):
        return {
            'kind': 'unknown',
            'reason': 'an asymmetric chamfer is not a 45° cone',
        }
    size_mm = _rounding_size_mm(part, rounding, kind, None)
    if size_mm <= 0.0:
        return {'kind': 'unknown', 'reason': 'rounding has no positive size'}

    # ``Hole.wall`` / ``Pat.instance_2.Cut1.wall`` — reuse the
    # identifier decomposer so a nested pattern peels the same way
    # every other wall does.
    chain, cut_name, wall_suffix = _decompose_identifier(f'{hole_path}.wall')
    if cut_name is None or wall_suffix != 'wall':
        return {'kind': 'unknown',
                'reason': f'{hole_path!r} is not a hole identifier'}
    cut_node = lookup_face_source(part, cut_name)
    if cut_node is None or getattr(cut_node, 'kind', None) != 'cut_extrude':
        return {'kind': 'unknown',
                'reason': f'{cut_name!r} is not a cut_extrude hole'}

    cap_attrs = _extrude_attrs(host_node, cap, part)
    wall_attrs = _through_pattern_chain(
        _cut_extrude_attrs(cut_node, 'wall', part), chain, part)
    if wall_attrs.get('kind') != 'cylinder':
        return {'kind': 'unknown',
                'reason': (f'{hole_path!r} wall is not a cylinder '
                           f'(countersink / ellipse rims are not a '
                           f'torus or a 45° chamfer cone)')}
    if kind == 'fillet':
        predicted = _torus_from_hole_rim_fillet(
            cap_attrs, wall_attrs, size_mm)
        if predicted is None:
            return {'kind': 'unknown',
                    'reason': (f'{suffix!r} hole is not normal to {cap_id!r}, '
                               f'so the rim fillet is not a torus')}
        return predicted
    predicted = _cone_from_hole_rim_chamfer(cap_attrs, wall_attrs, size_mm)
    if predicted is None:
        return {'kind': 'unknown',
                'reason': (f'{suffix!r} hole is not normal to {cap_id!r}, '
                           f'so the rim chamfer is not a cone')}
    return predicted


def _torus_from_hole_rim_fillet(cap: dict, wall: dict, radius_mm: float):
    """Torus of a plane ∩ cylinder rolling-ball fillet, or ``None``.

    The ball sits in the material: offset from the cap along the
    inward normal, and outside the hole so major = R + r. The hole
    axis must be parallel to the cap normal — the same gate the
    propagator uses before it names a rim. ``None`` rather than a
    guessed torus when that fails.
    """
    if cap.get('kind') != 'plane' or wall.get('kind') != 'cylinder':
        return None
    try:
        r = float(radius_mm)
        R = float(wall['radius'])
    except (TypeError, ValueError, KeyError):
        return None
    if r <= 0.0 or R <= 0.0:
        return None
    normal = _unit(cap.get('normal') or ())
    axis = _unit(wall.get('axis') or ())
    point = cap.get('point')
    anchor = wall.get('point')
    if (not any(normal) or not any(axis)
            or not (isinstance(point, tuple) and len(point) == 3)
            or not (isinstance(anchor, tuple) and len(anchor) == 3)):
        return None
    if abs(abs(sum(n * a for n, a in zip(normal, axis))) - 1.0) > 1e-6:
        return None
    along = sum(a * n for a, n in zip(axis, normal))
    t = sum((float(p) - float(c)) * n
            for p, c, n in zip(point, anchor, normal)) / along
    on_cap = tuple(float(c) + t * a for c, a in zip(anchor, axis))
    center = tuple(o - r * n for o, n in zip(on_cap, normal))
    return {
        'kind':         'torus',
        'center':       center,
        'axis':         axis,
        'major_radius': R + r,
        'minor_radius': r,
    }


def _cone_from_hole_rim_chamfer(cap: dict, wall: dict, distance_mm: float):
    """Cone of a plane ∩ cylinder 45° chamfer, or ``None``.

    Equal-distance chamfer (the only form ``Part.chamfer`` writes)
    cuts ``d`` back on the cap and ``d`` back on the hole wall. At
    the cap the opening is R + d; at depth d into the material the
    hole is still R. That ruled surface is the cone OCC builds.
    Apex + signed half-angle come from :func:`_frustum_lateral`
    (``gp_Cone`` sign: negative when the radius shrinks along
    +axis). ``None`` rather than a guessed cone when the hole is
    not normal to the cap — the same gate the fillet torus uses.
    """
    if cap.get('kind') != 'plane' or wall.get('kind') != 'cylinder':
        return None
    try:
        d = float(distance_mm)
        R = float(wall['radius'])
    except (TypeError, ValueError, KeyError):
        return None
    if d <= 0.0 or R <= 0.0:
        return None
    normal = _unit(cap.get('normal') or ())
    axis = _unit(wall.get('axis') or ())
    point = cap.get('point')
    anchor = wall.get('point')
    if (not any(normal) or not any(axis)
            or not (isinstance(point, tuple) and len(point) == 3)
            or not (isinstance(anchor, tuple) and len(anchor) == 3)):
        return None
    if abs(abs(sum(n * a for n, a in zip(normal, axis))) - 1.0) > 1e-6:
        return None
    along = sum(a * n for a, n in zip(axis, normal))
    t = sum((float(p) - float(c)) * n
            for p, c, n in zip(point, anchor, normal)) / along
    on_cap = tuple(float(c) + t * a for c, a in zip(anchor, axis))
    predicted = _frustum_lateral(
        R + d, 0.0,
        R, -d * along,
        axis_point=on_cap, axis=axis,
    )
    if predicted.get('kind') != 'cone':
        return None
    return predicted


# ── Identifier decomposition ─────────────────────────────────────────────────

def _decompose_identifier(identifier: str):
    """Decompose a NamedFace identifier into its parts.

    Returns ``(pattern_chain, src_feature, suffix)``, where
    ``pattern_chain`` is ``[(pattern_feature, instance_idx), ...]``
    **outermost first** and empty for an unpatterned face.

    Patterns:
      ``'Boss1.top'``                     → ([], 'Boss1', 'top')
      ``'Cut1.wall'``                     → ([], 'Cut1', 'wall')
      ``'HolePattern.instance_2.Cut1.wall'``
          → ([('HolePattern', 2)], 'Cut1', 'wall')
      ``'BoltPattern.instance_1.RowPattern.instance_1.Cut1.wall'``
          → ([('BoltPattern', 1), ('RowPattern', 1)], 'Cut1', 'wall')

    **The loop is what the last example needs**, and it used to be a
    single ``if``. A pattern of a pattern composes its identifier one
    prefix per level, so peeling one left ``RowPattern`` as the source
    feature — a ``pattern_linear``, which no per-kind derivation
    handles, so the face came back ``unknown`` and no drawing could
    dimension it. That was invisible while nested patterns built
    nothing; once they build, it is one hole of four on five shipped
    plates.

    Peeling the chain is also what keeps this agreeing with the two
    other places that now compose the same product:
    ``FeatureEvaluator._flatten_pattern`` for the solid and
    ``_subtree_identifiers`` for the names.
    """
    parts = identifier.split('.')
    chain = []
    while len(parts) >= 4 and parts[1].startswith('instance_'):
        try:
            idx = int(parts[1].split('_', 1)[1])
        except ValueError:
            return ([], None, None)
        chain.append((parts[0], idx))
        parts = parts[2:]
    if len(parts) >= 2:
        from kenforma.part.feature_names import split_selector
        # ``Rib.occ_2.top`` is stem ``Rib.occ_2``, suffix ``top``.
        # ``Boss1.top`` and ``Pat.instance_1`` leftovers stay the
        # first-segment split this function has always returned.
        stem, rest = split_selector('.'.join(parts))
        return (chain, stem, rest)
    return ([], None, None)


# ── Per-feature-kind derivation ──────────────────────────────────────────────

#: Body-edit kinds that sit between a host extrude and a shell.
#: Offsetting only the extrude's faces would miss a cut wall, a
#: fillet rail, a draft cone, or a second solid. Stay unknown.
_SHELL_DIRTY_KINDS = frozenset({
    'cut_extrude', 'cut_revolve', 'fillet', 'fillet_variable', 'chamfer',
    'draft',
    'shell', 'thicken', 'offset_face', 'delete_face', 'move_face',
    'rotate_face',
    'rib',
    'pattern_linear', 'pattern_circular', 'mirror',
    'import_step', 'revolve', 'sweep', 'loft',
})


def _shell_attrs(node, suffix: str, part) -> dict:
    """Inward-offset cavity of a lone extrude, or ``unknown``.

    The propagator already names ``<Skin>.inner`` / ``.outer``.
    ``Part.shell`` writes ``thickness_si`` / ``openings``. The
    predictor used to return unknown because no per-kind branch
    handled ``shell``.

    ``.inner`` is the cavity MakeThickSolid adds: each surviving
    host face offset into the material by the wall thickness.

      * a circular extrude's lateral → coaxial cylinder of
        radius R − t
      * a polygonal extrude's sides / un-opened caps → the
        same planes, shifted ``t`` along the inward normal

    Several inner faces under one name carry ``shell_inner_segments``
    so the matcher can own every piece (open_box's five cavity
    planes; a closed hollow's wall plus two inner caps). A pipe
    (both caps opened) is one cylinder and needs no list.

    ``.outer`` is the host lateral alongside, and only when that
    lateral is a cylinder — the host name already binds it.
    A polygonal outer skin stays ``unknown`` rather than competing
    with ``Boss.side_N``.

    A cut, rounding, draft, pattern, or non-extrude host stays
    ``unknown``. Inventing an offset of the extrude alone would
    miss the faces those features added.
    """
    if suffix not in ('inner', 'outer'):
        return {'kind': 'unknown',
                'reason': f'unknown shell suffix {suffix!r}'}

    try:
        thickness_mm = float((node.params or {}).get('thickness_si')
                             or 0.0) * 1000.0
    except (TypeError, ValueError):
        thickness_mm = 0.0
    if thickness_mm <= 0.0:
        return {'kind': 'unknown',
                'reason': f'shell {node.name!r} has no positive thickness'}

    host = _shell_host_extrude(node, part)
    if host is None:
        return {'kind': 'unknown',
                'reason': (f'shell {node.name!r} host is not a lone '
                           f'extrude (a cut, rounding, draft, pattern, '
                           f'or non-extrude solid sits on the tree)')}

    from kenforma.geometry._propagation import (
        _resolve_annular_profile, _resolve_sketch_n_sides,
    )
    from kenforma.geometry.rounding_select import shell_opening_ids

    if _resolve_annular_profile(host, part) is not None:
        return {'kind': 'unknown',
                'reason': (f'shell {node.name!r} host {host.name!r} is '
                           f'annular; an inner/outer pair of offsets '
                           f'is not invented')}

    openings = set(shell_opening_ids(node.params or {}))
    n_sides = _resolve_sketch_n_sides(host, part)
    circle = _sole_circle_in_sketch((host.params or {}).get('sketch'), part)

    if suffix == 'outer':
        if circle is None:
            return {'kind': 'unknown',
                    'reason': (f'shell {node.name!r} .outer is the host '
                               f'skin; a polygonal outer stays with the '
                               f'host names')}
        lateral = _extrude_attrs(host, 'lateral', part)
        if lateral.get('kind') != 'cylinder':
            return {'kind': 'unknown',
                    'reason': (f'shell {node.name!r} host lateral is '
                               f'not a cylinder')}
        out = dict(lateral)
        out['alongside'] = True
        return out

    suffixes = _shell_inner_host_suffixes(host, n_sides, circle, openings)
    segs = []
    for host_suffix in suffixes:
        host_attrs = _extrude_attrs(host, host_suffix, part)
        inner = _offset_surface_inward(host_attrs, thickness_mm)
        if inner is None:
            continue
        segs.append(inner)
    if not segs:
        return {'kind': 'unknown',
                'reason': (f'shell {node.name!r} .inner has no '
                           f'offset of a plane or cylinder this '
                           f'module can name')}
    out = dict(segs[0])
    if len(segs) >= 2:
        out['shell_inner_segments'] = segs
    return out


def _shell_host_extrude(node, part):
    """The lone extrude before ``node``, or ``None``.

    A second solid, a cut, a rounding, a draft, a pattern, or a
    non-extrude body between the host and the shell is a different
    skin than the extrude's faces. Stay ``None`` rather than
    offset the wrong set.
    """
    host = None
    for feat in getattr(part, '_features', None) or ():
        if feat is node or getattr(feat, 'name', None) == getattr(
                node, 'name', None):
            break
        kind = getattr(feat, 'kind', None)
        if kind == 'extrude':
            if host is not None:
                return None
            host = feat
            continue
        if kind in _SHELL_DIRTY_KINDS:
            return None
    return host


def _shell_inner_host_suffixes(host, n_sides, circle, openings) -> list:
    """Host suffixes whose inward offsets are the cavity."""
    suffixes = []
    if circle is not None:
        suffixes.append('lateral')
    elif n_sides:
        suffixes.extend(f'side_{i}' for i in range(n_sides))
    else:
        return []
    host_name = getattr(host, 'name', None) or ''
    for cap in ('top', 'bottom'):
        if f'{host_name}.{cap}' not in openings:
            suffixes.append(cap)
    return suffixes


def _offset_surface_inward(attrs: dict, thickness_mm: float):
    """Host face moved ``thickness_mm`` into the material, or ``None``.

    A plane's outward normal points out of the solid; the inner
    face is that plane shifted ``−t n``. A cylinder that bounds
    a solid boss has material inside, so the cavity wall is the
    coaxial cylinder of radius R − t. Other kinds stay ``None``
    — a cone, an ellipse, a torus is not invented.
    """
    if attrs.get('kind') == 'plane':
        normal = attrs.get('normal')
        point = attrs.get('point')
        if normal is None or point is None:
            return None
        n = _unit(normal)
        if not any(n):
            return None
        out = dict(attrs)
        out['point'] = tuple(point[k] - thickness_mm * n[k]
                             for k in range(3))
        if out.get('outer_radius') is not None:
            inner_r = float(out['outer_radius']) - thickness_mm
            if inner_r <= _RADIAL_EPS_MM:
                out.pop('outer_radius', None)
            else:
                out['outer_radius'] = inner_r
        return out
    if attrs.get('kind') == 'cylinder':
        try:
            radius = float(attrs['radius'])
        except (KeyError, TypeError, ValueError):
            return None
        inner_r = radius - thickness_mm
        if inner_r <= _RADIAL_EPS_MM:
            return None
        out = dict(attrs)
        out['radius'] = inner_r
        return out
    return None


def _extrude_attrs(node, suffix: str, part) -> dict:
    """Expected attrs for the faces an extrude emits.

    ``.top`` and ``.bottom`` are the two planes normal to the extrusion.
    ``.side_N`` is the plane standing on polygon edge N, for both ways a
    profile can be drawn: a closed chain of ``sk.line`` entities (the
    kernel resolves those) and a single ``sk.polyline`` (resolved here).
    ``.lateral`` is a cylinder when the profile is one circle; other
    curve profiles stay ``unknown``.
    """
    depth_si = node.params.get('depth_si')
    if depth_si is None:
        return {'kind': 'unknown', 'reason': f'extrude {node.name!r} has no depth'}
    depth_mm = depth_si * 1000.0

    sketch_name = node.params.get('sketch')
    frame = sketch_frame(sketch_name, part)
    if frame is None:
        return {'kind': 'unknown',
                'reason': (f'extrude {node.name!r} sketch {sketch_name!r} is not '
                           f'on a supported plane (XY/XZ/YZ + offset)')}
    extrude_dir = extrude_axis(frame, node.params.get('direction', '+Z'))

    # The profile sits on the sketch plane. A one-directional prism
    # runs from there along ``extrude_dir`` for ``depth_mm``:
    # ``.bottom`` is the profile itself, ``.top`` is the far end.
    # ``symmetric=True`` centres that same length, so the two caps
    # sit at ``±depth/2`` — the solid ``_extrude`` builds by shifting
    # the face back half a depth before the sweep.
    #
    # Anchor on the profile's own centre, not on the sketch origin. Any
    # point on a plane identifies it, but the scorer also asks whether
    # the point is on this particular *face*, and a sketch drawn away
    # from its origin — coffee_mug's handle, 50 mm up an offset YZ
    # plane — would otherwise be predicted at a spot the face doesn't
    # cover.
    cx_mm, cy_mm = _profile_center_mm(sketch_name, part)
    base = lift_point(frame, cx_mm, cy_mm, 0.0)
    if suffix in ('top', 'bottom'):
        # A cap is a disc or a ring when the profile is one, and then
        # how far it reaches from its own axis tells it apart from
        # another cap at the same station — volute_casing stacks three
        # names on two coplanar faces at z = 0. Emitted only for a
        # circle or an annulus, where the outer radius really is half
        # the face's lateral span: for a polygon the two differ (a
        # square's furthest vertex is a factor of root two out from
        # half its box), and a term that compares them would charge a
        # correct match for the mismatch.
        from kenforma.geometry._propagation import two_sided_depths_si
        pair = two_sided_depths_si(node.params)
        if pair is not None:
            d1_mm, d2_mm = pair[0] * 1000.0, pair[1] * 1000.0
            bottom_point = tuple(b - d * d2_mm
                                 for b, d in zip(base, extrude_dir))
            top_point = tuple(b + d * d1_mm
                              for b, d in zip(base, extrude_dir))
        elif (node.params or {}).get('symmetric'):
            half = 0.5 * depth_mm
            bottom_point = tuple(b - d * half
                                 for b, d in zip(base, extrude_dir))
            top_point = tuple(b + d * half
                              for b, d in zip(base, extrude_dir))
        else:
            bottom_point = base
            top_point = tuple(b + d * depth_mm
                              for b, d in zip(base, extrude_dir))
        cap = {
            'kind':   'plane',
            'normal': (extrude_dir if suffix == 'top'
                       else tuple(-c for c in extrude_dir)),
            'point':  (bottom_point if suffix == 'bottom' else top_point),
        }
        outer = _profile_outer_radius_mm(node, part)
        if outer is not None:
            cap['outer_radius'] = outer
        else:
            region = _profile_region_mm(
                sketch_name, part, frame, cap['point'], base)
            if region is not None:
                poly, box = region
                cap['region_polygon'] = poly
                cap['region_bbox'] = box
        return cap
    if suffix.startswith('side_'):
        # Parse the side index. Names are side_0, side_1, ..., side_{N-1}.
        try:
            side_index = int(suffix[len('side_'):])
        except ValueError:
            return {'kind': 'unknown',
                    'reason': f'malformed side suffix {suffix!r}'}
        # Closed chains of sk.line entities: the kernel already walks
        # these and reports the side plane in world coordinates.
        from kenforma.geometry._propagation import resolve_extrude_side_plane
        predicted = resolve_extrude_side_plane(node, part, side_index)
        if predicted is not None:
            return predicted
        # sk.polyline profiles: the registry names side_N faces for them
        # too (``_resolve_sketch_n_sides`` counts a polyline's points),
        # but the kernel's line-chain walker declines them. Resolve the
        # polygon here instead — the same helper a cut's wall_N uses.
        predicted = _polygon_side_plane(node, part, frame, side_index,
                                        extrude_dir, depth_mm)
        if predicted is not None:
            return predicted
        return {
            'kind':   'unknown',
            'reason': (f'extrude side_{side_index} geometry could not '
                       f'be predicted: the sketch is neither a closed '
                       f'line chain nor a single polyline'),
        }
    if suffix.startswith('inner_lateral_'):
        return _inner_lateral_attrs(
            node, part, suffix, frame, extrude_dir, depth_mm)
    if suffix in ('lateral_outer', 'lateral_inner'):
        # An annular profile really does extrude to two cylinders, and
        # the registry names both. Same radius pair the propagator used.
        return _annular_wall_attrs(node, part, suffix.rsplit('_', 1)[1],
                                   frame, extrude_dir, depth_mm)
    if suffix == 'lateral':
        # One circle sweeps into exactly one cylinder — predictable.
        # Ellipses and equation-driven curves have no analytic surface
        # to name, and an annular profile makes .lateral stand for two
        # OCC cylinders at once; both stay unbound.
        circle = _sole_circle_in_sketch(sketch_name, part)
        if circle is None:
            ellipse = _sole_ellipse_in_sketch(sketch_name, part)
            if ellipse is not None:
                return _extruded_ellipse_attrs(ellipse, frame, extrude_dir,
                                               depth_mm)
            return {
                'kind':   'unknown',
                'reason': ('extrude .lateral is only predictable for a '
                           'single circle or a single ellipse; this sketch '
                           'has free curves, or more than one profile '
                           'entity'),
            }
        cx_si, cy_si, radius_si = circle
        base = lift_point(frame, cx_si * 1000.0, cy_si * 1000.0, 0.0)
        # A symmetric prism is centred on the sketch plane. The
        # predicted finite cylinder must start at −depth/2, not at
        # the plane and run +depth past it.
        if (node.params or {}).get('symmetric'):
            start = tuple(b - d * (0.5 * depth_mm)
                          for b, d in zip(base, extrude_dir))
        else:
            start = base
        return {
            'kind':   'cylinder',
            'point':  start,
            'axis':   extrude_dir,
            'radius': radius_si * 1000.0,
            'extent': depth_mm,
        }
    return {'kind': 'unknown',
            'reason': f'unknown extrude suffix {suffix!r}'}


def _xy_si(pt):
    """``(x, y)`` in metres from a SketchPoint, Point2D, or Quantity pair."""
    if pt is None:
        return None
    x = getattr(pt, '_x_si', None)
    y = getattr(pt, '_y_si', None)
    if x is None or y is None:
        x = getattr(pt, 'x', None)
        y = getattr(pt, 'y', None)
    if x is None or y is None:
        return None
    try:
        return (float(getattr(x, 'magnitude', x)),
                float(getattr(y, 'magnitude', y)))
    except (TypeError, ValueError):
        return None


def _profile_center_mm(sketch_name: str, part) -> tuple:
    """The centre of a sketch's profile in sketch-local millimetres.

    The mean of the points that bound the profile: a polyline's
    vertices, a line's endpoints, a circle's or an ellipse's centre,
    an arc's midpoint and ends (each end once), and a curve's
    evaluated samples. An arc's geometric centre is not used: a
    shallow edge puts that centre far off the face and drags the
    cap anchor with it.
    Falls back to the sketch origin when nothing is recognisable, which
    is where the prediction used to sit unconditionally.

    **Every entity kind a profile can be drawn from has to be listed
    here**, and the fallback is what makes a missing one quiet. An
    ellipse was missing, and the cost was ``turbine_vane``'s 18 vane
    ``.top`` faces: each vane's prism was anchored at the sketch origin
    rather than over the vane, so the anchor fell on the disk's axis and
    the scorer asked whether a point 85 mm away from a vane was on it.
    The circular pattern made it worse in a way that hid it — rotating
    the origin about the disk's own axis leaves it exactly where it was,
    so all 18 instances scored an identical 35.06 and looked like one
    systematic effect rather than eighteen misplaced anchors.
    """
    sk_node = lookup_sketch(part, sketch_name) if sketch_name else None
    sk = sk_node.params.get('sketch') if sk_node is not None else None
    if sk is None:
        return (0.0, 0.0)

    points: list = []
    for pl in (getattr(sk, '_polylines', None) or {}).values():
        points.extend(getattr(pl, 'points_si', ()))
    for ln in (getattr(sk, '_lines', None) or {}).values():
        points.append((ln.start._x_si, ln.start._y_si))
        points.append((ln.end._x_si, ln.end._y_si))
    for centred in (*(getattr(sk, '_circles', None) or {}).values(),
                    *(getattr(sk, '_ellipses', None) or {}).values()):
        points.append((float(centred.center.x), float(centred.center.y)))
    for arc in (getattr(sk, '_arcs', None) or {}).values():
        point_at = getattr(arc, 'point_at', None)
        if callable(point_at):
            xy = _xy_si(point_at(0.5))
            if xy is not None:
                points.append(xy)
        for pt in (getattr(arc, 'start', None),
                   getattr(arc, 'end', None)):
            xy = _xy_si(pt)
            if xy is not None:
                points.append(xy)
    for curve in (getattr(sk, '_curves', None) or {}).values():
        evaluate = getattr(curve, 'evaluate', None)
        if not callable(evaluate):
            continue
        try:
            sampled = evaluate()
        except (TypeError, ValueError, AttributeError):
            continue
        for row in sampled:
            try:
                points.append((float(row[0]), float(row[1])))
            except (TypeError, ValueError, IndexError):
                continue
    if not points:
        return (0.0, 0.0)
    n = len(points)
    return (sum(x for x, _ in points) / n * 1000.0,
            sum(y for _, y in points) / n * 1000.0)


def _polygon_side_plane(node, part, frame, side_index: int,
                        prism_dir: tuple, depth_mm: float,
                        *, outward: bool = True) -> dict | None:
    """Predict the plane standing on edge ``side_index`` of a polygonal profile.

    Serves both an extrude's ``.side_N`` and a cut's ``.wall_N``: the
    geometry is the same polygon lifted through the same frame, swept
    along ``prism_dir`` for ``depth_mm``. The profile may be a single
    ``sk.polyline`` or a closed chain of ``sk.line`` entities; either
    way its vertices come back in the order
    ``_resolve_sketch_n_sides`` counted them, so edge ``i`` is the face
    the registry named ``i``.

    ``outward`` picks which way the face looks. An extrude's side is the
    boundary of material, so its normal points away from the profile. A
    cut's wall bounds a cavity, so the solid's face there looks *into*
    the hole — the opposite way. The scorer compares plane normals by
    magnitude, so this doesn't change what matches; it keeps the
    prediction honest for anything that reads it.

    Returns ``None`` when the profile isn't a single polygon this module
    can read, when the index is out of range, or when the polygon is
    degenerate.
    """
    polygon = _profile_points_mm(node.params.get('sketch'), part)
    n = len(polygon)
    if n < 3 or not (0 <= side_index < n):
        return None

    area = polygon_signed_area(polygon)
    if abs(area) < 1e-9:
        return None    # degenerate profile

    x0, y0 = polygon[side_index]
    x1, y1 = polygon[(side_index + 1) % n]
    normal_2d = outward_side_normal_2d(x0, y0, x1, y1, ccw=area > 0)
    if normal_2d is None:
        return None
    if not outward:
        normal_2d = (-normal_2d[0], -normal_2d[1])

    # Anywhere on the face will do — the scorer measures perpendicular
    # distance — so take the edge midpoint at the prism's mid-station.
    # One-directional that is half the depth. Symmetric the mid-station
    # is the sketch plane: the face was shifted back before the sweep,
    # and a through-cut trims the wall so the tool's far edge is no
    # longer on the remaining face.
    mid_x, mid_y = 0.5 * (x0 + x1), 0.5 * (y0 + y1)
    # Mid-station along the sketch normal, not half of depth_si along
    # the prism. A two-sided host is [−d2, +d1]; half the stored sum
    # would sit at z = (d1+d2)/2 when the face is at (d1−d2)/2. A cut
    # into that host keeps only the overlap, whose mid-station is
    # inside the remaining wall, not at the tool's far end.
    station = _prism_midstation_along_normal_mm(node, part, depth_mm)
    return {
        'kind':   'plane',
        'normal': lift_vector(frame, *normal_2d),
        'point':  lift_point(frame, mid_x, mid_y, station),
    }


def _cut_two_sided_host_overlap_si(node, part):
    """Overlap of a cut with a two-sided extrude host, SI along +normal.

    Returns ``(overlap_lo, overlap_hi, host_lo, host_hi)`` when a prior
    two-sided extrude shares the cut's plane and the tool meets it.
    ``None`` when there is no such host this can place — callers keep
    the one-sided through-cut tests rather than guess.
    """
    from kenforma.geometry._propagation import (
        _extrude_axial_span, two_sided_depths_si,
    )

    cut_span = _extrude_axial_span(node, part)
    if cut_span is None:
        return None
    cut_plane, cut_lo, cut_hi = cut_span
    found = None
    for prior in getattr(part, '_features', ()):
        if prior is node:
            break
        if getattr(prior, 'kind', None) != 'extrude':
            continue
        if two_sided_depths_si(getattr(prior, 'params', None)) is None:
            continue
        host_span = _extrude_axial_span(prior, part)
        if host_span is None:
            continue
        host_plane, host_lo, host_hi = host_span
        if host_plane != cut_plane:
            continue
        o_lo = max(host_lo, cut_lo)
        o_hi = min(host_hi, cut_hi)
        if o_hi - o_lo <= 1e-12:
            continue
        found = (o_lo, o_hi, host_lo, host_hi)
    return found


def _span_si_to_along_normal_mm(frame, station_si: float) -> float:
    """Absolute along-normal SI station → mm from ``frame.origin``.

    ``_extrude_axial_span`` reports world stations. ``lift_point``
    already starts at the sketch frame, whose origin sits on that
    plane. Passing the absolute station as the third argument added
    the offset twice: a cut on Pad.top (z=10 mm) of depth 8 into a
    (10, 5) pad predicted a floor at 12 mm instead of 2 mm.
    """
    origin_mm = sum(o * n for o, n in zip(frame.origin, frame.normal))
    return float(station_si) * 1000.0 - origin_mm


def _prism_midstation_along_normal_mm(node, part, depth_mm: float) -> float:
    """Prism mid-station, millimetres along the sketch normal.

    Two-sided ``[−d2, +d1]`` is ``(d1−d2)/2`` along +normal, not half
    of ``depth_si``. A cut into a two-sided host uses the overlap with
    that host, so a tool that overshoots Pad.bottom does not pull the
    wall's sample off the remaining face.
    """
    from kenforma.geometry._propagation import _extrude_signed_ends_si

    params = getattr(node, 'params', None) or {}
    if params.get('symmetric'):
        return 0.0
    if getattr(node, 'kind', None) == 'cut_extrude':
        overlap = _cut_two_sided_host_overlap_si(node, part)
        if overlap is not None:
            o_lo, o_hi, _host_lo, _host_hi = overlap
            sketch_name = params.get('sketch')
            frame = sketch_frame(sketch_name, part) if sketch_name else None
            mid_si = 0.5 * (o_lo + o_hi)
            if frame is not None:
                return _span_si_to_along_normal_mm(frame, mid_si)
            return mid_si * 1000.0
    depth_si = params.get('depth_si')
    if depth_si is None:
        return 0.5 * float(depth_mm)
    w0, w1 = _extrude_signed_ends_si(params, depth_si)
    return 0.5 * (w0 + w1) * 1000.0


def _cut_extrude_attrs(node, suffix: str, part) -> dict:
    """Expected attrs for cut_extrude faces.

    For a circular profile cut:
      ``.wall``   → cylinder with axis along cut direction, radius
                    from the profile circle, **or** a cone when
                    ``hole_role='countersink'`` (``Part.hole`` writes
                    the #656 stamps; STEP already builds ``MakeCone``)
      ``.bottom`` → planar disc at the cut's far end, OR ``nonexistent``
                    if the cut is a through-cut (a one-sided cut whose
                    depth equals a prior extrude's depth, a prior
                    revolve's profile at the cut's radius is fully
                    covered, or a symmetric cut covers every extrude
                    host under its footprint — bottom face merges
                    into host's far face). A symmetric cut skips the
                    depth-equality shortcut: equal depth is through
                    only when the sketch plane is the host's midplane.
                    A predicted floor carries ``cut_floor: True``, which
                    is what ``solid_probe.refine_cut_floors`` looks for:
                    the tree tests below are sufficient, not complete,
                    and the complete one needs a solid.
    """
    sketch_name = node.params.get('sketch')
    depth_si = node.params.get('depth_si')

    frame = sketch_frame(sketch_name, part)
    if frame is None:
        return {'kind': 'unknown',
                'reason': (f'cut_extrude {node.name!r} sketch {sketch_name!r} '
                           f'is not on a supported plane (XY/XZ/YZ + offset)')}
    cut_dir = extrude_axis(frame, node.params.get('direction', '-Z'))

    sketch_circle = _extract_circle_from_sketch(sketch_name, part)
    depth_mm = None if depth_si is None else float(depth_si) * 1000.0
    overlap = _cut_two_sided_host_overlap_si(node, part)
    wall_extent_mm = depth_mm
    if overlap is not None:
        wall_extent_mm = (overlap[1] - overlap[0]) * 1000.0

    if suffix in ('wall_outer', 'wall_inner'):
        # An annular cut is a ring-shaped trench with two cylindrical
        # walls, and the registry names both.
        return _annular_wall_attrs(node, part, suffix.rsplit('_', 1)[1],
                                   frame, cut_dir, depth_mm)

    if suffix.startswith('wall_'):
        # An indexed wall: the cut profile is a polygon, and wall N
        # stands on its edge N. Same geometry as an extrude's side_N —
        # the profile is lifted through the same frame — except the
        # prism runs along the cut direction and the face bounds a
        # cavity rather than a solid.
        try:
            wall_index = int(suffix[len('wall_'):])
        except ValueError:
            return {'kind': 'unknown',
                    'reason': f'malformed cut wall suffix {suffix!r}'}
        if depth_mm is None:
            return {'kind': 'unknown',
                    'reason': f'cut_extrude {node.name!r} has no depth'}
        predicted = _polygon_side_plane(node, part, frame, wall_index,
                                        cut_dir, depth_mm, outward=False)
        if predicted is not None:
            return predicted
        return {'kind': 'unknown',
                'reason': (f'cut_extrude {node.name!r} wall_{wall_index} '
                           f'geometry could not be predicted: the profile is '
                           f'neither a closed line chain nor a single polyline')}

    if suffix == 'wall':
        # ``Part.hole(kind='countersink')`` stamps hole_role on the
        # sibling cut. STEP already builds MakeCone from those keys;
        # a cylinder here scores inf against that cone (or outbids
        # the bore). Gate on the role, not merely the presence of
        # stamps — the bore sibling carries the same cone fields
        # and must stay a cylinder.
        if (node.params or {}).get('hole_role') == 'countersink':
            return _countersink_cut_wall(
                node, part, frame, cut_dir, sketch_circle)
        if sketch_circle is None:
            ellipse = _sole_ellipse_in_sketch(sketch_name, part)
            if ellipse is not None:
                return _extruded_ellipse_attrs(ellipse, frame, cut_dir,
                                               depth_mm)
            return {'kind': 'unknown',
                    'reason': (f'cut_extrude {node.name!r} wall needs a '
                               f'circular or elliptical profile; sketch '
                               f'has neither')}
        cx, cy, radius_si = sketch_circle
        attrs = {
            'kind':   'cylinder',
            'point':  lift_point(frame, cx * 1000.0, cy * 1000.0, 0.0),
            'axis':   cut_dir,
            'radius': radius_si * 1000.0,
        }
        if wall_extent_mm is not None:
            attrs['extent'] = wall_extent_mm
        return attrs

    if suffix == 'bottom':
        if depth_mm is None:
            return {'kind': 'unknown',
                    'reason': f'cut_extrude {node.name!r} bottom has no depth'}
        # Detect through-cut: if the cut depth equals the host's
        # thickness at the cut's z-coordinate, the bottom face merges
        # with the host's outer face and doesn't exist as a separate
        # OCC face. For Y-min we approximate "through-cut" as "depth
        # equals any prior extrude's depth" — covers bracket and the
        # bolt-pattern cases.
        #
        # That shortcut is one-sided. A symmetric cut of the same
        # depth spans ±depth/2 about the sketch plane, so it clears
        # the host only when that plane is the host's midplane. A
        # host extruded +Z from the same plane, depth 10, and a
        # symmetric cut of depth 10 leave a floor at z = 5. Skip
        # the shortcut and let the span checks decide.
        #
        # A host built by revolve is the other half, and depth
        # equality cannot see it: the B16.5 flanges' bolt holes
        # over-pierce a 22.3 mm disc by 2.54 mm while the part as a
        # whole is 39.7 mm deep along the same axis (the hub). A
        # part-level or same-plane span union was measured and
        # rejected — it destroys real ``HingeBore`` floors
        # (docs/through-cut-floor-2026-09-09.md). The thickness that
        # matters is the revolved profile evaluated at the cut's
        # own radius from the revolve axis.
        # A two-sided host is [−d2, +d1] about the sketch. Equal
        # depth_si (the sum) is not through: a cut from z=0 of
        # depth d1+d2 into a (d1, d2) pad only meets one throw and
        # leaves a floor on the sketch plane. Overlap with that host
        # decides through vs blind; the depth-equality shortcut is
        # one-sided and would name a Hole.bottom that OCC never
        # builds (or drop one it does).
        if overlap is not None:
            o_lo, o_hi, host_lo, host_hi = overlap
            if (abs(o_lo - host_lo) <= 1e-9
                    and abs(o_hi - host_hi) <= 1e-9):
                return {
                    'kind':   'nonexistent',
                    'reason': (f'cut_extrude {node.name!r} is a '
                               f'through-cut (covers the two-sided '
                               f'host); .bottom merges with host '
                               f'outer face'),
                }
        if not (node.params or {}).get('symmetric'):
            from kenforma.geometry._propagation import two_sided_depths_si
            for prior in part._features:
                if prior is node:
                    break
                if prior.kind == 'extrude':
                    if two_sided_depths_si(prior.params) is not None:
                        continue
                    prior_depth = prior.params.get('depth_si')
                    if (prior_depth is not None
                            and abs(prior_depth - depth_si) < 1e-9):
                        return {
                            'kind':   'nonexistent',
                            'reason': (f'cut_extrude {node.name!r} is a '
                                       f'through-cut '
                                       f'(depth == host thickness); '
                                       f'.bottom merges with host outer face'),
                        }
        if (sketch_circle is not None
                and _cut_covers_revolve_hosts(
                    node, part, frame, sketch_circle, depth_mm, cut_dir)):
            return {
                'kind':   'nonexistent',
                'reason': (f'cut_extrude {node.name!r} is a through-cut '
                           f'(covers the revolved host at the cut\'s '
                           f'radius); .bottom merges with host outer face'),
            }
        if (sketch_circle is not None
                and (node.params or {}).get('symmetric')
                and _symmetric_cut_covers_extrude_hosts(
                    node, part, frame, sketch_circle, depth_mm, cut_dir)):
            return {
                'kind':   'nonexistent',
                'reason': (f'cut_extrude {node.name!r} is a through-cut '
                           f'(symmetric span covers the extrude host '
                           f'under the cut\'s footprint); .bottom '
                           f'merges with host outer face'),
            }
        # Only now does the floor's *position* matter, and only now is a
        # profile this module can read required. Asking for one first —
        # as this did — made an unreadable profile hide the through-cut
        # answer behind an "unknown", which is how spur_gear's 24 gap
        # cuts came to report that their floors could not be predicted
        # when the truth is that they do not exist: the cut goes clean
        # through the blank.
        #
        # The anchor itself: a circular profile gives its centre
        # directly, an elliptical one likewise, and a polygonal one — a
        # keyway, a slot — averages its vertices. Only the anchor
        # differs, and the scorer wants a point on the face, so all
        # three are equally good.
        #
        # ``footprint`` goes out with it: how far the floor reaches from
        # that anchor, staying inside the profile. The anchor alone is
        # not enough for a caller probing the solid, because a floor is
        # not always a disc around its centre — a counterbore's floor is
        # an annulus and its centre sits over the hole beneath it, so a
        # probe at the centre alone reports the shoulder missing when it
        # is right there. Conservative on purpose: for a shape this
        # module reads as a polygon it is the distance to the *nearest*
        # vertex, so a sample inside it is inside the profile.
        ellipse = _sole_ellipse_in_sketch(sketch_name, part)
        profile = _profile_points_mm(sketch_name, part)
        if sketch_circle is not None:
            centre_2d = (sketch_circle[0] * 1000.0, sketch_circle[1] * 1000.0)
            footprint = sketch_circle[2] * 1000.0
        elif ellipse is not None:
            centre_2d = (float(ellipse.center.x) * 1000.0,
                         float(ellipse.center.y) * 1000.0)
            footprint = float(ellipse.semi_minor) * 1000.0
        elif profile:
            centre_2d = _profile_center_mm(sketch_name, part)
            footprint = min(math.dist(centre_2d, pt) for pt in profile)
        else:
            return {'kind': 'unknown',
                    'reason': (f'cut_extrude {node.name!r} bottom needs a '
                               f'profile this module can read')}
        # Otherwise the floor is a real face at the cut's far end — as
        # far as the feature tree can tell. ``cut_floor`` marks it as
        # the one prediction in this module that the tree cannot settle
        # on its own: a caller holding the built solid passes these
        # through ``solid_probe.refine_cut_floors``, which asks whether
        # there is material behind the floor and reclassifies the ones
        # this branch got wrong. The flag lives here rather than being
        # re-derived there so that "which predictions are cut floors"
        # has one definition.
        mouth = lift_point(frame, centre_2d[0], centre_2d[1], 0.0)
        if overlap is not None:
            return _two_sided_host_cut_floor(
                overlap, frame, centre_2d, cut_dir, footprint)
        # Symmetric: the far cap is half a depth along the cut, not
        # the whole depth. The start cap is the other way and is not
        # named; ``.bottom`` stays the far end of the sweep.
        far = (0.5 * depth_mm if (node.params or {}).get('symmetric')
               else depth_mm)
        return {
            'kind':      'plane',
            'normal':    tuple(-c for c in cut_dir),
            'point':     tuple(m + d * far
                               for m, d in zip(mouth, cut_dir)),
            'cut_floor': True,
            'footprint': footprint,
        }

    return {'kind': 'unknown',
            'reason': f'unknown cut_extrude suffix {suffix!r}'}


def _two_sided_host_cut_floor(overlap, frame, centre_2d, cut_dir, footprint):
    """Blind floor where a cut meets a two-sided host and does not cover it.

    The remaining face is the overlap endpoint that sits inside the
    host, not the tool's far end. Cutting z=0 depth 15 −Z into a
    (10, 5) pad leaves a floor at the sketch (z=0); the tool continues
    to z=−15 past Pad.bottom. The station is relative to the cut
    sketch frame: an offset plane (Pad.top at z=10) must not add the
    plane offset a second time through ``lift_point``.
    """
    o_lo, o_hi, host_lo, host_hi = overlap
    tol = 1e-9
    at_lo = abs(o_lo - host_lo) <= tol
    at_hi = abs(o_hi - host_hi) <= tol
    if at_lo and not at_hi:
        floor_si = o_hi
    elif at_hi and not at_lo:
        floor_si = o_lo
    else:
        nx, ny, nz = frame.normal
        along = cut_dir[0] * nx + cut_dir[1] * ny + cut_dir[2] * nz
        floor_si = o_lo if along < 0.0 else o_hi
    remaining_plus = host_hi - o_hi > tol
    remaining_minus = o_lo - host_lo > tol
    n = frame.normal
    if abs(floor_si - o_hi) <= tol and remaining_plus:
        normal = tuple(-c for c in n)
    elif abs(floor_si - o_lo) <= tol and remaining_minus:
        normal = n
    else:
        normal = tuple(-c for c in cut_dir)
    return {
        'kind':      'plane',
        'normal':    normal,
        'point':     lift_point(
            frame, centre_2d[0], centre_2d[1],
            _span_si_to_along_normal_mm(frame, floor_si)),
        'cut_floor': True,
        'footprint': footprint,
    }


def _countersink_cut_wall(node, part, frame, cut_dir, sketch_circle) -> dict:
    """Cone wall of a ``Part.hole`` countersink sibling, or ``unknown``.

    ``Part.hole(kind='countersink')`` writes the #656 stamps and
    ``hole_role='countersink'``. STEP ``_countersink_cone`` already
    builds ``MakeCone`` from those keys (large at the mouth, small
    at depth along the cut). The predictor used to read only the
    large-end circle and emit a cylinder — score ``inf`` against
    the real cone, or outbid the bore.

    Apex + half-angle come from :func:`_frustum_lateral` so they
    score the way every other kenforma cone scores (``gp_Cone``
    sign: negative when the radius shrinks along +axis). Incomplete
    stamps stay ``unknown`` — inventing a cylinder is the surface
    STEP refused. Plane-phantom 0 stays 0: this path emits a cone,
    never a plane.
    """
    from kenforma.hole import countersink_export_cone

    if sketch_circle is None:
        return {
            'kind': 'unknown',
            'reason': (f'cut_extrude {node.name!r} countersink wall '
                       f'needs a circular profile to place the axis'),
        }
    try:
        r_large, r_small, depth, _angle = countersink_export_cone(
            node.params or {})
    except ValueError as exc:
        return {
            'kind': 'unknown',
            'reason': (f'cut_extrude {node.name!r} countersink wall is '
                       f'missing #656 cone stamps ({exc})'),
        }
    cx, cy, _r = sketch_circle
    mouth = lift_point(frame, cx * 1000.0, cy * 1000.0, 0.0)
    return _frustum_lateral(
        r_large * 1000.0, 0.0,
        r_small * 1000.0, depth * 1000.0,
        axis_point=mouth, axis=cut_dir,
    )


def _cut_covers_revolve_hosts(node, part, frame, circle_si, depth_mm,
                              cut_dir) -> bool:
    """``True`` when a circular cut covers every revolved host it meets.

    Evaluates each prior additive revolve's profile at the cut's
    radius from that revolve's axis — the thickness *under the cut's
    own footprint*, not the part's overall extent. A bolt hole at
    r = 95 mm through a B16.5 disc sees 22.3 mm of material; the hub
    that makes the part 39.7 mm deep sits at r = 79 mm and is not
    on the footprint.

    The axial interval is ``[0, depth]`` along ``cut_dir`` for a
    one-sided cut, and ``[-depth/2, +depth/2]`` about the sketch
    plane when ``symmetric``. The radial sample stays the circle
    on the sketch plane either way.

    ``False`` (do not decide) for every case this refuses rather than
    guesses at: a prior extrude that might still hold a floor, a
    ``cut_revolve`` (``hollow``), a cut that is not parallel to the
    revolve axis, a profile this module cannot read, a sample that
    lands on a vertical wall, a cut that meets no revolve.

    Same-plane span union is the test this is *not*. That spelling
    was measured on the shipped examples and destroyed five real
    ``HingeBore`` floors; this one never looks at an extrude's span.
    """
    cx_si, cy_si, hole_r_si = circle_si
    hole_r_mm = hole_r_si * 1000.0
    mouth = lift_point(frame, cx_si * 1000.0, cy_si * 1000.0, 0.0)
    if (node.params or {}).get('symmetric'):
        # The prism is centred on the sketch plane. [0, depth] along
        # cut_dir misses a host on the other side, and it calls a
        # host that runs past ±depth/2 through when the centred
        # prism stops inside it.
        half = 0.5 * depth_mm
        span_a = tuple(m - d * half for m, d in zip(mouth, cut_dir))
        span_b = tuple(m + d * half for m, d in zip(mouth, cut_dir))
    else:
        span_a = mouth
        span_b = tuple(m + d * depth_mm for m, d in zip(mouth, cut_dir))

    saw_host = False
    for prior in part._features:
        if prior is node:
            break
        if prior.kind == 'extrude':
            # Mixed host. An extrude on another sketch plane can
            # still hold a floor (the HingeBore case). Depth
            # equality above already took the ones it can prove;
            # anything else is left to the solid probe.
            return False
        if prior.kind != 'revolve' or (prior.params or {}).get('hollow'):
            continue
        spans = _revolve_spans_under_cut(
            prior, part, mouth, span_b, cut_dir, hole_r_mm)
        if spans is None:
            return False          # a host we cannot place: do not decide
        if spans == ():
            continue              # footprints do not meet
        saw_host = True
        if not _cut_covers_spans(spans, span_a, span_b, prior):
            return False
    return saw_host


def _symmetric_cut_covers_extrude_hosts(node, part, frame, circle_si,
                                        depth_mm, cut_dir) -> bool:
    """``True`` when a symmetric circular cut covers every extrude it meets.

    A symmetric cut spans ``±depth/2`` from the sketch plane. The
    thickness that matters is each overlapping extrude's extent
    *along the cut*, under the cut's own footprint — the handle
    slab's Y-width, not its X-extrude depth. ``coffee_mug``'s
    ``FingerHole`` is that case: 15.24 mm centred on the midplane
    through a 10.16 mm slab.

    ``False`` (do not decide) for every case this refuses rather
    than guesses at: a prior extrude or revolve it cannot place, a
    revolve whose box meets the cut (mixed host — the HingeBore
    lesson, even though HingeBore itself is not symmetric), a
    prior additive sweep, a cut that meets no extrude.

    Same-plane span union is the test this is *not*. That spelling
    was measured on the shipped examples and destroyed five real
    ``HingeBore`` floors; this one only runs on ``symmetric=True``
    and never unions spans across sketch planes without a
    footprint overlap.
    """
    cut_box = _circular_cut_aabb_mm(frame, circle_si, depth_mm, cut_dir,
                                    symmetric=True)
    if cut_box is None:
        return False
    axis = max(range(3), key=lambda k: abs(cut_dir[k]))
    across = [k for k in range(3) if k != axis]

    saw_host = False
    for prior in part._features:
        if prior is node:
            break
        kind = prior.kind
        hollow = bool((prior.params or {}).get('hollow'))
        if kind == 'sweep' and not hollow:
            return False
        if kind == 'extrude':
            box = _extrude_aabb_mm(prior, part)
            if box is None:
                return False
            if not _aabb_meets_across(box, cut_box, across):
                continue
            saw_host = True
            if not _aabb_span_covers(cut_box[axis], box[axis]):
                return False
            continue
        if kind == 'revolve' and not hollow:
            box = _revolve_aabb_mm(prior, part)
            if box is None:
                return False
            if not _aabb_meets_across(box, cut_box, across):
                continue
            # Footprints meet: a mixed host this test cannot
            # evaluate (the cut is typically across the axis).
            return False
    return saw_host


def _circular_cut_aabb_mm(frame, circle_si, depth_mm, cut_dir, *,
                          symmetric: bool):
    """World AABB of a circular cut prism, in millimetres.

    Symmetric: ``±depth/2`` from the sketch plane along its normal.
    One-directional: the plane to ``+depth`` along ``cut_dir``.
    The disc is boxed by its sketch-plane square — an
    over-approximation, which is the safe direction: a host whose
    box meets this one when the body does not can only make the
    answer "not through".
    """
    cx_si, cy_si, r_si = circle_si
    cx_mm, cy_mm, r_mm = cx_si * 1000.0, cy_si * 1000.0, r_si * 1000.0
    corners = (
        (cx_mm - r_mm, cy_mm - r_mm),
        (cx_mm - r_mm, cy_mm + r_mm),
        (cx_mm + r_mm, cy_mm - r_mm),
        (cx_mm + r_mm, cy_mm + r_mm),
    )
    points = []
    if symmetric:
        half = 0.5 * depth_mm
        for su, sv in corners:
            points.append(lift_point(frame, su, sv, -half))
            points.append(lift_point(frame, su, sv, half))
    else:
        for su, sv in corners:
            base = lift_point(frame, su, sv, 0.0)
            points.append(base)
            points.append(tuple(b + d * depth_mm
                                for b, d in zip(base, cut_dir)))
    return _aabb_from_points(points)


def _extrude_aabb_mm(node, part):
    """World AABB of a one-directional or two-sided extrude, or ``None``.

    ``None`` for a symmetric or ``up_to`` host, or a profile this
    module cannot read — every case the caller must refuse rather
    than guess at. A box over-approximates (profile bounding
    square, not the true outline), which can only make a through
    test under-fire. Two-sided is ``[−d2, +d1]`` along the sketch
    normal, not ``[0, d1+d2]``.
    """
    from kenforma.geometry._propagation import _extrude_signed_ends_si

    params = node.params or {}
    if params.get('symmetric') or params.get('up_to') is not None:
        return None
    depth_si = params.get('depth_si')
    if depth_si is None:
        return None
    sketch_name = params.get('sketch')
    frame = sketch_frame(sketch_name, part)
    if frame is None:
        return None
    bounds = _profile_bounds_mm(sketch_name, part)
    if bounds is None:
        return None
    u_lo, u_hi, v_lo, v_hi = bounds
    w0_mm, w1_mm = (w * 1000.0 for w in _extrude_signed_ends_si(params, depth_si))
    points = []
    for su in (u_lo, u_hi):
        for sv in (v_lo, v_hi):
            points.append(lift_point(frame, su, sv, w0_mm))
            points.append(lift_point(frame, su, sv, w1_mm))
    return _aabb_from_points(points)


def _revolve_aabb_mm(node, part):
    """Conservative world AABB of a revolved profile, or ``None``.

    The finite cylinder that encloses the profile's max radius
    between its min and max stations along the axis. Over-large
    on a stepped hub — safe: a box that meets the cut when the
    body does not can only refuse a through call.
    """
    axis_point, axis, err = _revolve_axis(node)
    if err is not None:
        return None
    ring, ring_err = _revolve_ring(node, part, axis_point, axis)
    if ring_err is not None:
        return None
    r_max = max(r for r, _t in ring)
    t_lo = min(t for _r, t in ring)
    t_hi = max(t for _r, t in ring)
    p0 = tuple(p + t_lo * a for p, a in zip(axis_point, axis))
    p1 = tuple(p + t_hi * a for p, a in zip(axis_point, axis))
    pad = tuple(r_max * math.sqrt(max(0.0, 1.0 - a * a)) for a in axis)
    lo = [min(p0[i], p1[i]) - pad[i] for i in range(3)]
    hi = [max(p0[i], p1[i]) + pad[i] for i in range(3)]
    return tuple((lo[i], hi[i]) for i in range(3))


def _profile_bounds_mm(sketch_name: str, part):
    """``(u_lo, u_hi, v_lo, v_hi)`` of a readable profile, or ``None``."""
    points = _profile_points_mm(sketch_name, part)
    if points:
        us = [p[0] for p in points]
        vs = [p[1] for p in points]
        return min(us), max(us), min(vs), max(vs)
    circle = _extract_circle_from_sketch(sketch_name, part)
    if circle is not None:
        cx, cy, radius = (c * 1000.0 for c in circle)
        return cx - radius, cx + radius, cy - radius, cy + radius
    return None


def _aabb_from_points(points):
    xs, ys, zs = zip(*points)
    return ((min(xs), max(xs)), (min(ys), max(ys)), (min(zs), max(zs)))


def _aabb_meets_across(a, b, across) -> bool:
    """True when ``a`` and ``b`` overlap in every axis of ``across``."""
    margin = _THROUGH_MARGIN_MM
    for k in across:
        if a[k][1] <= b[k][0] + margin or b[k][1] <= a[k][0] + margin:
            return False
    return True


def _aabb_span_covers(cut_span, host_span) -> bool:
    """Does ``cut_span`` cover ``host_span`` along one axis?"""
    margin = _THROUGH_MARGIN_MM
    cut_lo, cut_hi = cut_span
    host_lo, host_hi = host_span
    return cut_lo <= host_lo + margin and host_hi - margin <= cut_hi


def _revolve_spans_under_cut(node, part, mouth, far, cut_dir, hole_r_mm):
    """Merged axial spans of ``node`` under the cut's radial footprint.

    ``()`` when the cut misses this revolve. ``None`` when the
    profile cannot be read, the cut is not parallel to the axis, or
    a sample lands on a vertical wall — every case this refuses.
    """
    axis_point, axis, err = _revolve_axis(node)
    if err is not None:
        return None
    if abs(sum(c * a for c, a in zip(cut_dir, axis))) < _PARALLEL_DOT:
        return None
    ring, ring_err = _revolve_ring(node, part, axis_point, axis)
    if ring_err is not None:
        return None

    offset = tuple(w - a for w, a in zip(mouth, axis_point))
    along = sum(o * a for o, a in zip(offset, axis))
    radial = tuple(o - along * a for o, a in zip(offset, axis))
    station = math.sqrt(sum(c * c for c in radial))

    # On-axis bore: the centre sits on the axis, so the radius that
    # matters is the hole's own. Off-axis bolt hole: the station.
    # Either way, also sample the footprint's inner and outer edges
    # so a hole that straddles a hub/disc step sees both thicknesses
    # and we take their union — the safe direction: more material
    # means harder to call through.
    samples = {
        max(0.0, station - hole_r_mm),
        station,
        station + hole_r_mm,
    }
    if station <= hole_r_mm + _THROUGH_MARGIN_MM:
        samples.add(hole_r_mm)

    collected = []
    skipped_wall = False
    for radius in samples:
        # A constant-r segment on this sample (the axis return leg
        # at r = 0, or a hub wall) makes even-odd pairing split one
        # slab into two. Skip the sample; do not abort the revolve —
        # an on-axis bore still has a good sample at the hole radius.
        if _radius_on_vertical_wall(ring, radius):
            skipped_wall = True
            continue
        hits = _radius_axis_hits(ring, radius)
        if hits is None:
            return None
        if not hits:
            continue
        collected.extend(_pair_hits_as_spans(hits))
    if collected:
        return _merge_spans(collected)
    return None if skipped_wall else ()


def _cut_covers_spans(spans, mouth, far, revolve_node) -> bool:
    """Does the cut cover every host span that lies along its direction?

    Material *behind* the mouth — a raised face the bolt hole only
    nicks in radius, sitting above the disc the cut starts from — is
    not on the cut's path and is clipped off. Requiring that overhang
    to be covered is what would keep a Class 150 RTJ bolt hole as a
    phantom: the footprint's inner edge is 0.6 mm inside the raised
    portion, the union of spans then includes 6 mm of face the cut
    never enters, and a real through-cut looks blind.
    """
    axis_point, axis, err = _revolve_axis(revolve_node)
    if err is not None:
        return False
    t_mouth = sum((m - a) * u for m, a, u in zip(mouth, axis_point, axis))
    t_far = sum((f - a) * u for f, a, u in zip(far, axis_point, axis))
    cut_lo, cut_hi = min(t_mouth, t_far), max(t_mouth, t_far)
    margin = _THROUGH_MARGIN_MM
    # Half-space from the mouth along the cut, inclusive of the mouth.
    if t_far <= t_mouth:
        ahead = [(max(lo, float('-inf')), min(hi, t_mouth + margin))
                 for lo, hi in spans]
    else:
        ahead = [(max(lo, t_mouth - margin), min(hi, float('inf')))
                 for lo, hi in spans]
    ahead = [(lo, hi) for lo, hi in ahead if hi - lo > margin]
    if not ahead:
        return False
    return all(cut_lo <= lo + margin and hi - margin <= cut_hi
               for lo, hi in ahead)


def _radius_axis_hits(ring, radius):
    """Sorted unique axis stations where ``ring`` crosses ``radius``.

    ``None`` when the crossing count is odd — a profile this cannot
    parse as a simple polygon at this station.
    """
    hits = []
    n = len(ring)
    for i in range(n):
        r0, t0 = ring[i]
        r1, t1 = ring[(i + 1) % n]
        if abs(r1 - r0) <= _RADIAL_EPS_MM:
            continue
        lo, hi = (r0, r1) if r0 <= r1 else (r1, r0)
        if radius < lo - _RADIAL_EPS_MM or radius > hi + _RADIAL_EPS_MM:
            continue
        frac = (radius - r0) / (r1 - r0)
        if -1e-9 <= frac <= 1.0 + 1e-9:
            hits.append(t0 + frac * (t1 - t0))
    hits.sort()
    deduped = []
    for hit in hits:
        if not deduped or abs(hit - deduped[-1]) > _AXIAL_EPS_MM:
            deduped.append(hit)
    if len(deduped) % 2:
        return None
    return deduped


def _pair_hits_as_spans(hits):
    return [(hits[i], hits[i + 1]) for i in range(0, len(hits), 2)]


def _merge_spans(spans):
    """Union of ``(lo, hi)`` intervals, empty-safe."""
    if not spans:
        return ()
    ordered = sorted((min(a, b), max(a, b)) for a, b in spans)
    merged = [list(ordered[0])]
    for lo, hi in ordered[1:]:
        if lo <= merged[-1][1] + _THROUGH_MARGIN_MM:
            merged[-1][1] = max(merged[-1][1], hi)
        else:
            merged.append([lo, hi])
    return tuple((lo, hi) for lo, hi in merged)


def _radius_on_vertical_wall(ring, radius) -> bool:
    """True when a constant-r segment of ``ring`` sits on ``radius``.

    Crossing a hub wall is degenerate — the even-odd pairing then
    splits one slab of material into two and a gap. A sample that
    lands there is refused rather than guessed at.
    """
    n = len(ring)
    for i in range(n):
        r0, _t0 = ring[i]
        r1, _t1 = ring[(i + 1) % n]
        if (abs(r1 - r0) <= _RADIAL_EPS_MM
                and abs(r0 - radius) <= _THROUGH_MARGIN_MM):
            return True
    return False


def _revolve_attrs(node, suffix: str, part) -> dict:
    """Expected attrs for a revolve.

    ``.lateral`` is one name over a surface OCC splits into one face per
    profile segment, so the prediction picks the segment that makes the
    part's *outer* surface and describes that — see
    ``_revolved_outer_surface``. Caps exist only on a partial revolve:
    ``.start_cap`` is the sketch-plane meridian, ``.end_cap`` is that
    plane rotated about the revolve axis by the authored angle. Axis
    alone used to be the whole prediction, which scores 0.0 against
    every plane and loses the ambiguity gate.
    """
    axis_point, axis, err = _revolve_axis(node)
    if err is not None:
        return err

    if suffix.startswith('lateral_') and suffix[len('lateral_'):].isdigit():
        return _revolved_segment_surface(node, part, axis_point, axis,
                                         int(suffix[len('lateral_'):]))
    if suffix == 'lateral':
        return _revolved_outer_surface(node, part, axis_point, axis)
    if suffix in ('start_cap', 'end_cap'):
        return _revolve_cap_attrs(node, suffix, part, axis_point, axis)
    return {'kind': 'unknown',
            'reason': f'unknown revolve suffix {suffix!r}'}


def _cut_revolve_attrs(node, suffix: str, part) -> dict:
    """Expected attrs for a cut_revolve.

    Same geometry as a revolve; the propagator names the swept surface
    ``.lateral_inner`` rather than ``.lateral`` because it bounds a
    cavity. Both spellings are accepted — only the name differs, and a
    prediction keyed to the wrong one silently never matched.
    """
    axis_point, axis, err = _revolve_axis(node)
    if err is not None:
        return err

    if suffix.startswith('lateral_') and suffix[len('lateral_'):].isdigit():
        return _revolved_segment_surface(node, part, axis_point, axis,
                                         int(suffix[len('lateral_'):]))
    if suffix in ('lateral', 'lateral_inner'):
        return _revolved_outer_surface(node, part, axis_point, axis)
    if suffix in ('start_cap', 'end_cap'):
        return _revolve_cap_attrs(node, suffix, part, axis_point, axis)
    return {'kind': 'unknown',
            'reason': f'unknown cut_revolve suffix {suffix!r}'}


def _revolve_cap_attrs(node, suffix: str, part, axis_point: tuple,
                       axis: tuple) -> dict:
    """Meridian plane of a partial revolve, or ``nonexistent``.

    ``BRepPrimAPI_MakeRevol`` leaves the profile face at angle 0
    and its rotate-copy at the authored sweep. Those are the two
    caps. A full revolution (or a missing angle, which
    ``Part.revolve`` treats as 360°) has no such faces.

    The start plane *is* the sketch plane — point on the profile,
    normal the frame normal. The end plane is that pair rotated
    about the revolve axis by the authored angle (right-hand).
    Plane-phantom 0 stays 0: this path emits a plane only for a
    suffix that *is* a plane.
    """
    from kenforma.geometry._propagation import (
        revolve_is_partial, revolve_sweep_angle_rad,
    )

    if not revolve_is_partial(node.params or {}):
        return {
            'kind':   'nonexistent',
            'reason': (f'revolve {node.name!r} is a full revolution; '
                       f'.{suffix} is not a face'),
        }

    angle = revolve_sweep_angle_rad(node.params or {})
    sketch_name = (node.params or {}).get('sketch')
    frame = sketch_frame(sketch_name, part)
    if frame is None:
        return {
            'kind':   'unknown',
            'reason': (f'revolve {node.name!r} sketch {sketch_name!r} '
                       f'is not on a supported plane (XY/XZ/YZ + offset)'),
        }
    cx_mm, cy_mm = _profile_center_mm(sketch_name, part)
    point = lift_point(frame, cx_mm, cy_mm, 0.0)
    normal = tuple(float(c) for c in frame.normal)
    if suffix == 'end_cap':
        point = _rotate_point_about_axis(point, axis_point, axis, angle)
        normal = _rotate_vector_about_axis(normal, axis, angle)
    return {
        'kind':   'plane',
        'normal': normal,
        'point':  point,
    }


def _rotate_vector_about_axis(vec, axis, theta: float) -> tuple:
    """Rodrigues rotation of a free vector about a unit axis."""
    ux, uy, uz = axis
    vx, vy, vz = vec
    cos_t = math.cos(theta)
    sin_t = math.sin(theta)
    dot = ux * vx + uy * vy + uz * vz
    cx = uy * vz - uz * vy
    cy = uz * vx - ux * vz
    cz = ux * vy - uy * vx
    return (
        vx * cos_t + cx * sin_t + ux * dot * (1.0 - cos_t),
        vy * cos_t + cy * sin_t + uy * dot * (1.0 - cos_t),
        vz * cos_t + cz * sin_t + uz * dot * (1.0 - cos_t),
    )


def _rotate_point_about_axis(point, axis_point, axis, theta: float) -> tuple:
    """Rodrigues rotation of a point about an axis through ``axis_point``."""
    rel = tuple(p - a for p, a in zip(point, axis_point))
    rot = _rotate_vector_about_axis(rel, axis, theta)
    return tuple(r + a for r, a in zip(rot, axis_point))


def _revolve_axis(node):
    """``(axis_point_mm, axis_unit, None)`` for a revolve, or
    ``(None, None, unknown_attrs)`` when the axis can't be read."""
    axis_point = node.params.get('axis_point')
    axis_dir = node.params.get('axis_dir')
    if axis_point is None or axis_dir is None:
        return None, None, {
            'kind': 'unknown',
            'reason': f'revolve {node.name!r} missing axis params'}
    try:
        # axis_point is SI metres, like every other length on a node.
        point = tuple(float(axis_point[i]) * 1000.0 for i in range(3))
        raw = tuple(float(axis_dir[i]) for i in range(3))
    except (TypeError, ValueError, IndexError):
        return None, None, {
            'kind': 'unknown',
            'reason': f'non-numeric axis on revolve {node.name!r}'}
    length = math.sqrt(sum(c * c for c in raw))
    if length < 1e-9:
        return None, None, {
            'kind': 'unknown',
            'reason': f'zero-length axis on revolve {node.name!r}'}
    return point, tuple(c / length for c in raw), None


def _revolve_axis_lift(frame, axis_point, axis):
    """Sketch-local SI point → ``(radius_mm, along_axis_mm)``.

    Same lift ``_revolved_chain_segment`` uses: through the sketch
    frame, then the radial distance from the revolve's own
    ``(axis_point, axis)``.
    """
    def _lift(pt):
        world = lift_point(frame, pt[0] * 1000.0, pt[1] * 1000.0, 0.0)
        offset = tuple(w - a for w, a in zip(world, axis_point))
        along = sum(o * a for o, a in zip(offset, axis))
        radial = tuple(o - along * a for o, a in zip(offset, axis))
        return math.sqrt(sum(c * c for c in radial)), along
    return _lift


def _chain_axis_radius_extent(seg, frame, axis, lift) -> tuple:
    """``(max_r, min_r)`` of a line/arc segment from the revolve axis, mm.

    The polyline branch of ``_revolved_outer_surface`` ranks by radius
    from ``(axis_point, axis)`` (``_revolve_ring``). A line-and-arc
    chain must use that same quantity: sketch ``|x|`` only agrees
    when the axis is the sketch's x = 0 line. The profile plane
    contains the axis, so the radial coordinate ``u`` is linear in
    sketch ``(x, y)``. Sample ``|u|`` at both ends; for an arc, also
    at the extrema of ``u(θ) = u_c + r k cos(θ − φ)`` that sit inside
    the sweep. ``φ`` is the in-plane radial direction (the sketch
    projection of the axis, rotated 90°).
    """
    radii = [lift(seg['p0'])[0], lift(seg['p1'])[0]]
    if seg['kind'] != 'arc':
        return max(radii), min(radii)
    ax_s = (sum(axis[i] * frame.ax_x[i] for i in range(3)),
            sum(axis[i] * frame.ax_y[i] for i in range(3)))
    rad_s = (-ax_s[1], ax_s[0])
    if math.hypot(rad_s[0], rad_s[1]) < 1e-15:
        return max(radii), min(radii)
    phi = math.atan2(rad_s[1], rad_s[0])
    cx, cy = seg['center']
    rad = seg['radius']
    a0 = seg['start_angle']
    sweep = seg['sweep_angle']
    lo, hi = min(a0, a0 + sweep), max(a0, a0 + sweep)
    for extreme in (phi, phi + math.pi):
        k = math.ceil((lo - extreme) / (2.0 * math.pi))
        theta = extreme + 2.0 * math.pi * k
        if theta <= hi:
            pt = (cx + rad * math.cos(theta), cy + rad * math.sin(theta))
            radii.append(lift(pt)[0])
    return max(radii), min(radii)


def _revolved_outer_surface(node, part, axis_point: tuple, axis: tuple) -> dict:
    """Describe the outermost surface a revolved profile sweeps.

    Turning a profile about an axis makes one OCC face per profile
    segment — the B16.5 flange's single ``Flange.lateral`` covers three
    cylinders and three annuli. Predicting "some curved surface on this
    axis", which is what this used to do, gives the scorer nothing to
    choose between them, so every candidate tied at zero and the
    ambiguity gate rejected all of them.

    So predict one specific face: the one at the largest radius, which is
    the part's outer skin and the face a drawing annotation calling for
    ``.lateral`` almost certainly means. Where several segments reach
    that radius — a flange's rim, met by the disc face that runs out to
    it — the tie goes to the segment that *stays* there, i.e. the largest
    minimum radius, which is the axial one rather than the radial one.
    A line-and-arc chain ranks by that same radius from the revolve's
    own axis, not by sketch ``|x|``.

    Returns ``unknown`` when the profile isn't readable or lies entirely
    on the axis.
    """
    from kenforma.geometry import revolve_segments
    from kenforma.geometry._propagation import _revolve_chain

    chain = _revolve_chain(node, part)
    if chain is not None:
        segments = revolve_segments(node, part) or []
        if not segments:
            return {'kind': 'unknown',
                    'reason': (f'revolve {node.name!r} profile lies on its '
                               f'own axis')}
        frame = sketch_frame(node.params.get('sketch'), part)
        if frame is None:
            return _revolved_chain_segment(
                node, part, axis_point, axis, segments[0][0])
        lift = _revolve_axis_lift(frame, axis_point, axis)

        def _outer_key(item):
            idx = item[0]
            if not (0 <= idx < len(chain)):
                return (-1.0, -1.0)
            return _chain_axis_radius_extent(chain[idx], frame, axis, lift)
        widest = max(segments, key=_outer_key)[0]
        return _revolved_chain_segment(node, part, axis_point, axis, widest)

    ring, err = _revolve_ring(node, part, axis_point, axis)
    if err is not None:
        return err

    # The revolved profile is closed, so segment i runs point i → i+1.
    # Widest wins; where several reach that radius — a flange's rim, met
    # by the disc face running out to it — the tie goes to the segment
    # that stays there.
    best = None
    best_key = None
    for i in range(len(ring)):
        r0, t0 = ring[i]
        r1, t1 = ring[(i + 1) % len(ring)]
        key = (max(r0, r1), min(r0, r1))
        if best_key is None or key > best_key:
            best_key, best = key, (r0, t0, r1, t1)

    r0, t0, r1, t1 = best
    return _frustum_lateral(r0, t0, r1, t1,
                            axis_point=axis_point, axis=axis)


def _revolve_ring(node, part, axis_point: tuple, axis: tuple):
    """``(ring, None)`` or ``(None, unknown_attrs)`` for a revolve profile.

    ``ring`` is the profile's points as ``(radius, along-axis)`` pairs in
    millimetres — the profile lifted through its sketch frame and
    resolved against the revolve's own axis, so it does not assume the
    XZ-plane-about-Z arrangement every shipped revolve happens to use.
    """
    sketch_name = node.params.get('sketch')
    frame = sketch_frame(sketch_name, part)
    if frame is None:
        return None, {'kind': 'unknown',
                      'reason': (f'revolve {node.name!r} sketch '
                                 f'{sketch_name!r} is not on a supported '
                                 f'plane (XY/XZ/YZ + offset)')}
    profile = _profile_points_mm(sketch_name, part)
    if len(profile) < 2:
        return None, {'kind': 'unknown',
                      'reason': (f'revolve {node.name!r} profile is not a '
                                 f'polyline or line chain this module can '
                                 f'read')}

    ring: list = []
    for sx, sy in profile:
        world = lift_point(frame, sx, sy, 0.0)
        offset = tuple(w - a for w, a in zip(world, axis_point))
        along = sum(o * a for o, a in zip(offset, axis))
        radial = tuple(o - along * a for o, a in zip(offset, axis))
        ring.append((math.sqrt(sum(c * c for c in radial)), along))

    if max(r for r, _ in ring) < _RADIAL_EPS_MM:
        return None, {'kind': 'unknown',
                      'reason': (f'revolve {node.name!r} profile lies on its '
                                 f'own axis')}
    return ring, None


def _revolved_segment_surface(node, part, axis_point: tuple, axis: tuple,
                              position: int) -> dict:
    """The surface swept by the ``position``-th face-producing segment.

    ``.lateral_N`` counts the segments that actually sweep a face, in the
    profile's own walk order — skipping segments lying on the axis and
    zero-length ones, neither of which produces geometry. That numbering
    is the kernel's: ``kenforma.geometry.revolve_segments`` is what the
    propagator counted when it emitted the names, so asking it for the
    mapping is what keeps index N meaning the same segment on both sides
    of the binding. (It was ``_propagation._revolve_segments``, reached
    through the underscore from here; the kernel made it public for
    exactly this consumer, and restated the ordering rule in its
    docstring.)

    Returns ``unknown`` when the profile isn't one the kernel indexes, or
    when the index is past the last segment.
    """
    from kenforma.geometry import revolve_segments

    segments = revolve_segments(node, part)
    if not segments:
        return {'kind': 'unknown',
                'reason': (f'revolve {node.name!r} profile is not a single '
                           f'closed polyline, so it has no indexed segments')}
    if not (0 <= position < len(segments)):
        return {'kind': 'unknown',
                'reason': (f'revolve {node.name!r} has {len(segments)} '
                           f'face-producing segments; lateral_{position} is '
                           f'past the last one')}

    chain_attrs = _revolved_chain_segment(node, part, axis_point, axis,
                                          segments[position][0])
    if chain_attrs is not None:
        return chain_attrs

    ring, err = _revolve_ring(node, part, axis_point, axis)
    if err is not None:
        return err

    segment_index = segments[position][0]
    if segment_index >= len(ring):
        return {'kind': 'unknown',
                'reason': (f'revolve {node.name!r} segment {segment_index} is '
                           f'outside the profile this module read')}
    r0, t0 = ring[segment_index]
    r1, t1 = ring[(segment_index + 1) % len(ring)]
    return _frustum_lateral(r0, t0, r1, t1,
                            axis_point=axis_point, axis=axis)


def _revolved_chain_segment(node, part, axis_point: tuple, axis: tuple,
                            chain_index: int):
    """Surface swept by one segment of a line-and-arc revolve profile.

    ``None`` when the profile is not a line-and-arc chain (the caller
    then reads it as a polyline or line chain). A line sweeps a plane,
    cylinder or cone exactly as a polyline segment does. An arc sweeps
    a torus about the revolve axis — major radius the arc centre's
    distance from the axis, minor radius the arc's — or a sphere when
    the centre lies on the axis. Without this a hub drawn with an arc
    had no predictable face, so ``Hub.lateral_N`` on its smooth torus
    could not be selected for a root fillet (#4217).
    """
    from kenforma.geometry._propagation import _revolve_chain

    chain = _revolve_chain(node, part)
    if chain is None:
        return None
    if not (0 <= chain_index < len(chain)):
        return {'kind': 'unknown',
                'reason': (f'revolve {node.name!r} segment {chain_index} is '
                           f'outside its line-and-arc profile')}
    frame = sketch_frame(node.params.get('sketch'), part)
    if frame is None:
        return {'kind': 'unknown',
                'reason': (f'revolve {node.name!r} sketch is not on a '
                           f'supported plane (XY/XZ/YZ + offset)')}

    _lift = _revolve_axis_lift(frame, axis_point, axis)

    seg = chain[chain_index]
    if seg['kind'] == 'line':
        r0, t0 = _lift(seg['p0'])
        r1, t1 = _lift(seg['p1'])
        return _frustum_lateral(r0, t0, r1, t1,
                                axis_point=axis_point, axis=axis)
    rc, tc = _lift(seg['center'])
    minor = seg['radius'] * 1000.0
    center = tuple(a + tc * d for a, d in zip(axis_point, axis))
    if rc < _RADIAL_EPS_MM:
        return {'kind': 'sphere', 'center': center, 'radius': minor}
    return {
        'kind':         'torus',
        'center':       center,
        'axis':         tuple(axis),
        'major_radius': rc,
        'minor_radius': minor,
    }


def _profile_points_mm(sketch_name: str, part) -> list:
    """A sketch profile's vertices in sketch-local millimetres.

    Reads the two shapes a revolve profile can take — a single
    ``sk.polyline``, or a closed chain of ``sk.line`` entities — and
    returns their vertices in order. Anything else (circles, ellipses,
    free curves) returns ``[]``: an unreadable profile must report
    nothing rather than a partial one.
    """
    sk_node = lookup_sketch(part, sketch_name) if sketch_name else None
    sk = sk_node.params.get('sketch') if sk_node is not None else None
    if sk is None:
        return []
    if (getattr(sk, '_circles', None) or getattr(sk, '_ellipses', None)
            or getattr(sk, '_curves', None)):
        return []

    polylines = list((getattr(sk, '_polylines', None) or {}).values())
    lines = getattr(sk, '_lines', None) or {}
    if len(polylines) == 1 and not lines:
        return [(x * 1000.0, y * 1000.0)
                for x, y in getattr(polylines[0], 'points_si', ())]
    if lines and not polylines:
        from kenforma.geometry._propagation import _walk_closed_line_chain
        walk = _walk_closed_line_chain(lines)
        if walk is None:
            return []
        first = lines[walk[0]]
        points = [(first.start._x_si * 1000.0, first.start._y_si * 1000.0)]
        current = id(first.end)
        points.append((first.end._x_si * 1000.0, first.end._y_si * 1000.0))
        for name in walk[1:-1]:
            line = lines[name]
            nxt = line.end if id(line.start) == current else line.start
            points.append((nxt._x_si * 1000.0, nxt._y_si * 1000.0))
            current = id(nxt)
        return points
    return []


def _hollow_sweep_cap_in_air(node, suffix: str, part) -> bool:
    """True when a hollow sweep's start or end cap sits past the hosts.

    ``cut_sweep`` is kind ``sweep`` with ``hollow=True``. Its caps are
    the ends of a *tool*, and a tool authored to overshoot both ends
    of a coaxial sweep stack (``pipe_reducer`` ``FullBore``, 0.05"
    past each stub) leaves those caps in air. Predicting a plane
    there offers the binder a phantom that outbids nothing and
    loses the real end-cap to the stub.

    Sound rather than complete, the same stance as the cut_extrude
    through tests:

    * only ``hollow=True`` sweeps;
    * at least one prior solid sweep on world +Z, which is the only
      axis kenforma sweeps about;
    * a prior additive extrude or revolve refuses rather than
      guesses (the HingeBore mixed-host lesson);
    * ``.bottom`` is in air when the tool starts strictly before
      every solid host; ``.top`` when it ends strictly after.

    A bore that starts flush with the first stub keeps its
    predicted plane — that is a same-plane outbid, not an
    overshoot. An import-only ``cut_sweep`` has no solid-sweep
    host and is left alone.
    """
    if suffix not in ('top', 'bottom'):
        return False
    if not (node.params or {}).get('hollow'):
        return False
    try:
        z_base = float(node.params.get('z_offset') or 0.0)
        length = float(node.params['length_si'])
    except (KeyError, TypeError, ValueError):
        return False
    z_top = z_base + length

    host_lo = host_hi = None
    for prior in part._features:
        if prior is node:
            break
        kind = getattr(prior, 'kind', None)
        hollow = bool((getattr(prior, 'params', None) or {}).get('hollow'))
        if kind in ('extrude', 'revolve') and not hollow:
            return False
        if kind != 'sweep' or hollow:
            continue
        try:
            z0 = float((prior.params or {}).get('z_offset') or 0.0)
            span = float(prior.params['length_si'])
        except (KeyError, TypeError, ValueError):
            return False
        lo, hi = z0, z0 + span
        host_lo = lo if host_lo is None else min(host_lo, lo)
        host_hi = hi if host_hi is None else max(host_hi, hi)
    if host_lo is None:
        return False
    margin = _THROUGH_MARGIN_MM / 1000.0
    if suffix == 'bottom':
        return z_base < host_lo - margin
    return z_top > host_hi + margin


def _sweep_attrs(node, suffix: str, part) -> dict:
    """Expected attrs for a sweep.

    kenforma's ``sweep`` is not a generic profile-along-path sweep: it is
    a frustum, built by ``FeatureEvaluator._sweep`` from a start radius,
    an end radius, a length and a z-offset, always about world +Z. So all
    three of its faces are exactly derivable:

      ``.bottom`` / ``.top``  the discs capping each end, or
                              ``nonexistent`` when a hollow sweep
                              overshoots the host stack
      ``.lateral``            a cylinder when the radii are equal, a cone
                              when they aren't

    Equal-radius is the same test the evaluator uses to choose between
    ``BRepPrimAPI_MakeCylinder`` and ``MakeCone``, so predictor and
    evaluator agree on which surface exists.

    With ``params['spine']`` the solid is ``MakePipeShell`` along that
    sketch, not a +Z frustum. A missing ``length_si`` used to dump every
    name to ``unknown``. The spine path predicts the real caps and the
    one analytic lateral it can name; see :func:`_spine_sweep_attrs`.
    """
    if (node.params or {}).get('spine'):
        return _spine_sweep_attrs(node, suffix, part)
    r_start_si = node.params.get('r_start')
    r_end_si   = node.params.get('r_end')
    length_si  = node.params.get('length_si')
    if r_start_si is None or r_end_si is None or length_si is None:
        return {'kind': 'unknown',
                'reason': (f'sweep {node.name!r} is missing r_start, r_end '
                           f'or length_si')}
    try:
        r_start = float(r_start_si) * 1000.0
        r_end   = float(r_end_si) * 1000.0
        length  = float(length_si) * 1000.0
        z_base  = float(node.params.get('z_offset') or 0.0) * 1000.0
    except (TypeError, ValueError):
        return {'kind': 'unknown',
                'reason': f'non-numeric sweep parameters on {node.name!r}'}
    if length <= 0.0:
        return {'kind': 'unknown',
                'reason': f'sweep {node.name!r} has non-positive length'}

    # FeatureEvaluator._sweep builds every frustum on gp_Dir(0, 0, 1).
    axis = (0.0, 0.0, 1.0)
    z_top = z_base + length

    if suffix == 'bottom':
        if _hollow_sweep_cap_in_air(node, 'bottom', part):
            return {
                'kind':   'nonexistent',
                'reason': (f'sweep {node.name!r} is a through-bore '
                           f'(start cap sits before the host stack); '
                           f'.bottom is in air'),
            }
        return {'kind':   'plane',
                'normal': (0.0, 0.0, -1.0),
                'point':  (0.0, 0.0, z_base)}
    if suffix == 'top':
        if _hollow_sweep_cap_in_air(node, 'top', part):
            return {
                'kind':   'nonexistent',
                'reason': (f'sweep {node.name!r} is a through-bore '
                           f'(end cap sits past the host stack); '
                           f'.top is in air'),
            }
        return {'kind':   'plane',
                'normal': axis,
                'point':  (0.0, 0.0, z_top)}
    if suffix == 'lateral':
        return _frustum_lateral(r_start, z_base, r_end, z_top,
                                axis_point=(0.0, 0.0, 0.0), axis=axis)
    return {'kind': 'unknown',
            'reason': f'unknown sweep suffix {suffix!r}'}


def _spine_sweep_attrs(node, suffix: str, part) -> dict:
    """Expected attrs for a circular section swept along ``spine``.

    ``.bottom`` / ``.top`` are the discs at the path start and end —
    not world-Z. Outward normals point away from the solid (start
    against the path, end along it). A hollow +Z overshoot test does
    not apply: the hosts are not a world-Z stack.

    ``.lateral`` is analytic only when the spine is *one* curve:

      * a single line → cylinder (equal radii) or cone (taper)
      * a single arc and equal radii → torus (major = spine radius,
        minor = section radius). The centreline is the sketched
        arc (contact is off; a centred circle stays centred), so
        the major radius is the spine's.

    A taper along an arc is not a torus: the section radius
    interpolates by path length (MakePipeShell's two-section
    law), so the lateral is a canal — one circular pipe, two
    minor radii. Inventing a torus would outbid the real
    BSpline.     A line chain of more than one segment is several
    laterals under one name: cylinders when the section radius
    is constant, cones when it tapers. An open polyline of
    three or more stations is that same chain — one
    ``sk.polyline``, the wire ``_open_wire`` already builds
    with MakePolygon. Inventing one cone for the whole walk
    would outbid the real laterals. The chain still has two
    path ends, so ``.bottom`` / ``.top`` are the discs there.
    A closed polyline (first station equals last) stays
    unknown: that is a section, not a spine. Plane-phantom 0
    stays 0: this path never emits a plane for ``.lateral``.
    """
    r_start_si = node.params.get('r_start')
    r_end_si = node.params.get('r_end')
    if r_start_si is None or r_end_si is None:
        return {'kind': 'unknown',
                'reason': (f'sweep {node.name!r} is missing r_start '
                           f'or r_end')}
    try:
        r_start = float(r_start_si) * 1000.0
        r_end = float(r_end_si) * 1000.0
    except (TypeError, ValueError):
        return {'kind': 'unknown',
                'reason': f'non-numeric sweep radii on {node.name!r}'}

    path = _spine_path((node.params or {}).get('spine'), part)
    if path is None:
        return {'kind': 'unknown',
                'reason': (f'sweep {node.name!r} spine is not a single '
                           f'line, a single arc, an open line chain, '
                           f'or an open polyline on a supported plane')}

    kind = path['kind']
    start, end = path['start'], path['end']
    start_tan, end_tan = path['start_tan'], path['end_tan']
    if start_tan is None or end_tan is None:
        return {'kind': 'unknown',
                'reason': f'sweep {node.name!r} spine has a zero tangent'}

    if suffix == 'bottom':
        return {
            'kind':         'plane',
            'normal':       tuple(-c for c in start_tan),
            'point':        start,
            'outer_radius': r_start,
        }
    if suffix == 'top':
        return {
            'kind':         'plane',
            'normal':       end_tan,
            'point':        end,
            'outer_radius': r_end,
        }
    if suffix == 'lateral':
        if kind == 'line':
            length = math.sqrt(sum((e - s) ** 2 for s, e in zip(start, end)))
            if length < _AXIAL_EPS_MM:
                return {'kind': 'unknown',
                        'reason': f'sweep {node.name!r} spine has no length'}
            return _frustum_lateral(
                r_start, 0.0, r_end, length,
                axis_point=start, axis=start_tan)
        if kind == 'arc':
            major = path['major_radius']
            axis = path['axis']
            if major is None or axis is None or major < _RADIAL_EPS_MM:
                return {'kind': 'unknown',
                        'reason': (f'sweep {node.name!r} spine arc has '
                                   f'no usable major radius')}
            if abs(r_start - r_end) > _RADIAL_EPS_MM:
                sweep = path.get('sweep_angle')
                try:
                    sweep = float(sweep)
                except (TypeError, ValueError):
                    sweep = 0.0
                if abs(sweep) < 1e-12:
                    return {'kind': 'unknown',
                            'reason': (f'sweep {node.name!r} spine arc '
                                       f'has no usable sweep')}
                return {
                    'kind':         'canal',
                    'center':       path['center'],
                    'axis':         axis,
                    'major_radius': major,
                    'minor_start':  r_start,
                    'minor_end':    r_end,
                    'start':        start,
                    'end':          end,
                    'sweep_angle':  sweep,
                }
            return {
                'kind':         'torus',
                'center':       path['center'],
                'axis':         axis,
                'major_radius': major,
                'minor_radius': r_start,
            }
        if kind == 'chain':
            segs = _chain_laterals(path, r_start, r_end)
            if not segs:
                return {'kind': 'unknown',
                        'reason': (f'sweep {node.name!r} .lateral is a '
                                   f'line-chain with no measurable '
                                   f'cylinder or cone segment')}
            out = dict(segs[0])
            if len(segs) >= 2:
                out['chain_segments'] = segs
            return out
        return {'kind': 'unknown',
                'reason': (f'sweep {node.name!r} .lateral is only '
                           f'predictable for a single-line, a '
                           f'single-arc (torus or canal), an '
                           f'open line-chain, or an open polyline '
                           f'spine')}
    return {'kind': 'unknown',
            'reason': f'unknown sweep suffix {suffix!r}'}


def _spine_path(spine_name, part) -> dict | None:
    """World-mm path for a sweep spine the predictor can name.

    Returns a dict with ``kind``, ``start`` / ``end`` points,
    ``start_tan`` / ``end_tan`` unit tangents in the sweep sense, and
    for an arc also ``center``, ``axis``, ``major_radius``,
    ``sweep_angle``. A chain
    also carries ``points`` — every world-mm vertex, so ``.lateral``
    can name each segment.     ``kind`` is ``line``, ``arc``, or
    ``chain`` (an open walk of two or more lines, including an
    open polyline of three or more stations). ``None`` when the
    sketch is missing, not on a supported plane, a closed loop,
    a closed polyline, or mixed entities — a chain is several
    laterals under one name, but the two path ends are still
    one pair of discs.
    """
    sk_node = lookup_sketch(part, spine_name) if spine_name else None
    sk = sk_node.params.get('sketch') if sk_node is not None else None
    if sk is None:
        return None
    frame = sketch_frame(spine_name, part)
    if frame is None:
        return None

    lines = list((getattr(sk, '_lines', None) or {}).values())
    polylines = list((getattr(sk, '_polylines', None) or {}).values())
    arcs = list((getattr(sk, '_arcs', None) or {}).values())
    extra = any(
        getattr(sk, attr, None)
        for attr in ('_circles', '_ellipses', '_curves')
    )
    if extra:
        return None

    if (len(arcs) == 1 and not lines and not polylines
            and all(hasattr(arcs[0], name) for name in
                    ('center', 'radius', 'start_angle', 'sweep_angle',
                     'start_point', 'end_point'))):
        return _spine_arc_path(arcs[0], frame)

    if len(arcs) == 0 and len(lines) == 1 and not polylines:
        line = lines[0]
        if not (hasattr(line, 'start') and hasattr(line, 'end')):
            return None
        return _spine_line_path(
            (float(line.start.x) * 1000.0, float(line.start.y) * 1000.0),
            (float(line.end.x) * 1000.0, float(line.end.y) * 1000.0),
            frame)

    if (len(arcs) == 0 and not lines and len(polylines) == 1
            and hasattr(polylines[0], 'points_si')):
        return _spine_polyline_path(list(polylines[0].points_si), frame)

    if len(arcs) == 0 and len(lines) >= 2 and not polylines:
        pts = _spine_open_line_points_mm(lines)
        if pts is None or len(pts) < 3:
            return None
        return _spine_chain_path(pts, frame)
    return None


def _spine_polyline_path(pts_si, frame) -> dict | None:
    """World-mm path for an open polyline spine, or ``None``.

    ``_open_wire`` already builds any ``sk.polyline`` of two or
    more stations (MakePolygon, no Close). The predictor used
    to accept only the two-point spelling as a line, so a
    three-station elbow dumped every name to ``unknown``. Two
    stations are still one line. Three or more distinct
    stations are the same chain a walk of ``sk.line`` already
    predicts — path-end discs plus one cylinder or cone per
    segment. First station equal to last is a closed loop
    (a section, not a spine) and stays ``None``.
    """
    if pts_si is None or len(pts_si) < 2:
        return None
    pts_mm = []
    for pt in pts_si:
        try:
            pts_mm.append((float(pt[0]) * 1000.0, float(pt[1]) * 1000.0))
        except (TypeError, ValueError, IndexError):
            return None
    cleaned = [pts_mm[0]]
    for p in pts_mm[1:]:
        if math.hypot(p[0] - cleaned[-1][0],
                      p[1] - cleaned[-1][1]) < _AXIAL_EPS_MM:
            continue
        cleaned.append(p)
    if len(cleaned) < 2:
        return None
    if math.hypot(cleaned[0][0] - cleaned[-1][0],
                  cleaned[0][1] - cleaned[-1][1]) < _AXIAL_EPS_MM:
        return None
    if len(cleaned) == 2:
        return _spine_line_path(cleaned[0], cleaned[1], frame)
    return _spine_chain_path(cleaned, frame)


def _spine_open_line_points_mm(lines) -> list | None:
    """Ordered sketch-mm vertices of an open line chain, or ``None``.

    Same walk as ``export.step._chain_lines_into_open_path`` so the
    predictor's start/end match MakePipeShell's wire. Two degree-1
    endpoints, every other vertex degree 2, one component. A closed
    loop (every vertex degree 2) is a section, not a spine.
    """
    if not lines:
        return None
    if len(lines) == 1:
        line = lines[0]
        if not (hasattr(line, 'start') and hasattr(line, 'end')):
            return None
        try:
            return [
                (float(line.start.x) * 1000.0, float(line.start.y) * 1000.0),
                (float(line.end.x) * 1000.0, float(line.end.y) * 1000.0),
            ]
        except (TypeError, ValueError, AttributeError):
            return None

    adjacency: dict[int, list] = {}
    points_by_id: dict[int, object] = {}
    for ln in lines:
        try:
            a, b = ln.start, ln.end
        except AttributeError:
            return None
        adjacency.setdefault(id(a), []).append((ln, b))
        adjacency.setdefault(id(b), []).append((ln, a))
        points_by_id[id(a)] = a
        points_by_id[id(b)] = b

    ends = [pid for pid, neigh in adjacency.items() if len(neigh) == 1]
    if len(ends) != 2:
        return None
    if any(len(neigh) > 2 for neigh in adjacency.values()):
        return None

    start_id = ends[0]
    current_point = points_by_id[start_id]
    current_line, next_point = adjacency[start_id][0]
    ordered = [current_point]
    visited = {id(current_line)}
    current_point = next_point

    while True:
        ordered.append(current_point)
        neighbors = adjacency[id(current_point)]
        nxt = None
        nxt_pt = None
        for ln, other in neighbors:
            if id(ln) in visited:
                continue
            nxt = ln
            nxt_pt = other
            break
        if nxt is None:
            if len(visited) != len(lines):
                return None
            break
        visited.add(id(nxt))
        current_line = nxt
        current_point = nxt_pt
        if len(visited) > len(lines):
            return None

    out = []
    for pt in ordered:
        try:
            out.append((float(pt.x) * 1000.0, float(pt.y) * 1000.0))
        except (TypeError, ValueError, AttributeError):
            return None
    return out


def _spine_chain_path(pts_mm, frame) -> dict | None:
    """World-mm vertices and end-segment tangents for an open chain."""
    if len(pts_mm) < 3:
        return None
    points = [lift_point(frame, xy[0], xy[1], 0.0) for xy in pts_mm]
    start, second = points[0], points[1]
    penult, end = points[-2], points[-1]
    start_tan = _loft_unit3(tuple(e - s for s, e in zip(start, second)))
    end_tan = _loft_unit3(tuple(e - s for s, e in zip(penult, end)))
    if start_tan is None or end_tan is None:
        return None
    return {
        'kind':      'chain',
        'start':     start,
        'end':       end,
        'start_tan': start_tan,
        'end_tan':   end_tan,
        'points':    points,
    }


def _chain_laterals(path, r_start: float, r_end: float | None = None) -> list:
    """One cylinder or cone per open-chain segment.

    A constant-section pipe along a polyline is several cylinders
    under one ``.lateral`` name. A taper interpolates the section
    radius by accumulated path length — MakePipeShell's two-section
    law — so each segment is a frustum (cone when the radii
    differ). Inventing one cone for the whole walk would outbid
    the real laterals. Degenerate or planar segments are skipped
    — this path never emits a plane.
    """
    if r_end is None:
        r_end = r_start
    points = path.get('points') or []
    lengths = []
    for i in range(len(points) - 1):
        p0, p1 = points[i], points[i + 1]
        lengths.append(math.sqrt(sum((e - s) ** 2 for s, e in zip(p0, p1))))
    total = sum(lengths)
    if total < _AXIAL_EPS_MM:
        return []
    segs = []
    walked = 0.0
    for i, length in enumerate(lengths):
        p0, p1 = points[i], points[i + 1]
        tan = _loft_unit3(tuple(e - s for s, e in zip(p0, p1)))
        if tan is None or length < _AXIAL_EPS_MM:
            walked += length
            continue
        r0 = r_start + (r_end - r_start) * (walked / total)
        r1 = r_start + (r_end - r_start) * ((walked + length) / total)
        pred = _frustum_lateral(
            r0, 0.0, r1, length,
            axis_point=p0, axis=tan)
        walked += length
        if pred.get('kind') not in ('cylinder', 'cone'):
            continue
        segs.append(pred)
    return segs


def _spine_line_path(p0_mm, p1_mm, frame) -> dict | None:
    """World-mm start/end and unit tangent for a two-point spine."""
    start = lift_point(frame, p0_mm[0], p0_mm[1], 0.0)
    end = lift_point(frame, p1_mm[0], p1_mm[1], 0.0)
    tan = _loft_unit3(tuple(e - s for s, e in zip(start, end)))
    if tan is None:
        return None
    return {
        'kind':      'line',
        'start':     start,
        'end':       end,
        'start_tan': tan,
        'end_tan':   tan,
    }


def _spine_arc_path(arc, frame) -> dict | None:
    """World-mm torus frame and path ends for a single-arc spine."""
    try:
        cx_mm = float(arc.center.x) * 1000.0
        cy_mm = float(arc.center.y) * 1000.0
        major = float(arc.radius) * 1000.0
        start_ang = float(arc.start_angle)
        sweep_ang = float(arc.sweep_angle)
        start_2d = arc.start_point
        end_2d = arc.end_point
        sx_mm = float(start_2d.x) * 1000.0
        sy_mm = float(start_2d.y) * 1000.0
        ex_mm = float(end_2d.x) * 1000.0
        ey_mm = float(end_2d.y) * 1000.0
    except (TypeError, ValueError, AttributeError):
        return None
    axis = _loft_unit3(frame.normal)
    if axis is None or major < _RADIAL_EPS_MM:
        return None
    sign = 1.0 if sweep_ang >= 0.0 else -1.0
    end_ang = start_ang + sweep_ang
    start_tan = _loft_unit3(lift_vector(
        frame, -math.sin(start_ang) * sign, math.cos(start_ang) * sign))
    end_tan = _loft_unit3(lift_vector(
        frame, -math.sin(end_ang) * sign, math.cos(end_ang) * sign))
    if start_tan is None or end_tan is None:
        return None
    return {
        'kind':         'arc',
        'start':        lift_point(frame, sx_mm, sy_mm, 0.0),
        'end':          lift_point(frame, ex_mm, ey_mm, 0.0),
        'start_tan':    start_tan,
        'end_tan':      end_tan,
        'center':       lift_point(frame, cx_mm, cy_mm, 0.0),
        'axis':         axis,
        'major_radius': major,
        'sweep_angle':  sweep_ang,
    }


def _frustum_lateral(r0: float, t0: float, r1: float, t1: float,
                     *, axis_point: tuple, axis: tuple) -> dict:
    """The surface swept by the segment (r0, t0) → (r1, t1) turned about
    an axis, in ``occ_face_attrs`` shape.

    ``r`` is distance from the axis and ``t`` is position along it, both
    in millimetres; ``axis_point`` is the world point at ``t = 0``.

    Three cases, which is exactly what OCC builds:
      - constant radius  → a cylinder
      - constant ``t``   → a plane (an annulus, normal along the axis)
      - otherwise        → a cone

    A cylinder also carries ``axial_center`` and an annulus
    ``outer_radius``: where along the axis, or how far out from it, this
    particular segment sits. A cone needs neither — its apex already
    places it uniquely.

    The cone's apex is where the segment's line meets the axis, and its
    half-angle is signed the way ``gp_Cone.SemiAngle`` signs it:
    positive when the radius grows along +axis, negative when it shrinks.
    """
    def at(t: float) -> tuple:
        return tuple(p + t * a for p, a in zip(axis_point, axis))

    dr, dt = r1 - r0, t1 - t0

    # ``outer_radius`` and ``axial_center`` say *which* segment this is,
    # not merely what surface it lies on. A profile that revisits a
    # radius or a station produces several faces that agree on every
    # other term: turbopump_impeller's back face is seven coplanar
    # annuli at t = -40 differing only in radius, and its hub is nine
    # r = 10 mm bands differing only in position along the axis. Without
    # these the scorer sees 0.0 against 0.0 and the ambiguity gate
    # correctly refuses to guess.
    #
    # Every caller of this function describes one exactly-known frustum
    # — an indexed revolve segment, a revolve's outer segment, or a
    # sweep, all of which the evaluator builds from these very numbers —
    # so unlike ``extent``, which is a *tool* length that the booleans
    # then trim, these are the face's own placement. The scorer still
    # caps them, because a boolean can trim a segment too.
    if abs(dt) < _AXIAL_EPS_MM:
        # A radial segment: an annular face normal to the axis.
        return {'kind':         'plane',
                'normal':       axis,
                'point':        at(t0),
                'outer_radius': max(abs(r0), abs(r1))}

    if abs(dr) < _RADIAL_EPS_MM:
        return {'kind':         'cylinder',
                'point':        at(t0),
                'axis':         axis,
                'radius':       0.5 * (r0 + r1),
                'extent':       abs(dt),
                'axial_center': at(0.5 * (t0 + t1))}

    t_apex = t0 - r0 * dt / dr
    # atan, not atan2: gp_Cone.SemiAngle is the acute angle between the
    # axis and the surface, always in (-pi/2, pi/2), signed by whether
    # the radius grows along +axis. atan2 returns a second-quadrant
    # angle whenever the profile happens to walk in -axis, which put
    # nozzle's predictions ~172 degrees off against OCC's ~53 and made
    # every one of its cones score past the confidence bar. pipe_reducer
    # and coffee_mug both walk +z, so this was invisible until a profile
    # ran the other way.
    return {'kind':           'cone',
            'apex':           at(t_apex),
            'axis':           axis,
            'half_angle':     math.atan(dr / dt)}


#: Two loft-section centres this far off the shared axis (mm) are
#: eccentric. Tight enough that a concentric reducer still reads as a
#: cone; loose enough for inch→mm float noise. An ASME flush-wall
#: offset is tens of millimetres and must not take the cone path.
_LOFT_COAXIAL_TOL_MM = 1e-3

#: ``|n0 · n1|`` this close to 1 means the two loft sections sit on
#: parallel planes. Non-parallel sections do not have a single axis
#: this slice can name.
_LOFT_PARALLEL_DOT = 1.0 - 1e-6


def _loft_attrs(node, suffix: str, part) -> dict:
    """Expected attrs for a loft.

    ``.start`` / ``.end`` are the first and last section planes — not
    world-Z top/bottom. The propagator already names them that way
    because a loft's sections can sit on any plane the builder can
    place. Outward normals point away from the solid (start opposite
    the pull, end along it).

    ``.lateral`` is a cylinder or a cone only when *both* sections are
    a single circle and those circles share an axis perpendicular to
    both planes. That is the concentric reducer. An eccentric
    (offset-axis) loft is a different surface — ThruSections does not
    build a cone — so the name stays ``unknown`` rather than inventing
    a frustum that would outbid the real laterals.

    ``.side_N`` is a plane when every section is the same-count
    polygon and the corresponding edges of the first and last
    sections are coplanar. A twist that leaves four corners off one
    plane is ``unknown``.

    Three-or-more section lofts still predict the two caps. Laterals
    and sides stay ``unknown``: the surface between first and last is
    not the face ThruSections emits for a middle station.
    """
    names = list((node.params or {}).get('sketches') or [])
    if len(names) < 2:
        return {'kind': 'unknown',
                'reason': f'loft {node.name!r} has fewer than two sections'}
    start_name, end_name = names[0], names[-1]
    start_frame = sketch_frame(start_name, part)
    end_frame = sketch_frame(end_name, part)
    if start_frame is None or end_frame is None:
        return {'kind': 'unknown',
                'reason': (f'loft {node.name!r} section is not on a '
                           f'supported plane (XY/XZ/YZ + offset)')}

    start_pt = _loft_section_point_mm(start_name, start_frame, part)
    end_pt = _loft_section_point_mm(end_name, end_frame, part)
    pull = _loft_unit3(tuple(e - s for s, e in zip(start_pt, end_pt)))
    if pull is None:
        return {'kind': 'unknown',
                'reason': f'loft {node.name!r} sections share a station'}

    if suffix == 'start':
        return _loft_cap_attrs(start_name, start_pt, pull, start=True, part=part)
    if suffix == 'end':
        return _loft_cap_attrs(end_name, end_pt, pull, start=False, part=part)
    if suffix == 'lateral':
        if len(names) != 2:
            return {'kind': 'unknown',
                    'reason': (f'loft {node.name!r} .lateral is only '
                               f'predictable for a two-section coaxial '
                               f'circle loft')}
        predicted = _loft_circle_lateral(
            start_name, end_name, start_frame, end_frame, part)
        if predicted is not None:
            return predicted
        predicted = _loft_curve_lateral(
            start_name, end_name, start_frame, end_frame, part)
        if predicted is not None:
            return predicted
        return {'kind': 'unknown',
                'reason': (f'loft {node.name!r} .lateral is only a '
                           f'cylinder or cone when both sections are '
                           f'coaxial circles; this loft is eccentric, '
                           f'non-circular, or non-parallel')}
    if suffix.startswith('side_'):
        try:
            side_index = int(suffix[len('side_'):])
        except ValueError:
            return {'kind': 'unknown',
                    'reason': f'malformed loft side suffix {suffix!r}'}
        if len(names) != 2:
            return {'kind': 'unknown',
                    'reason': (f'loft {node.name!r} .side_{side_index} '
                               f'is only predictable for a two-section '
                               f'polygon loft')}
        predicted = _loft_polygon_side(
            start_name, end_name, start_frame, end_frame,
            side_index, start_pt, end_pt, part)
        if predicted is not None:
            return predicted
        return {'kind': 'unknown',
                'reason': (f'loft {node.name!r} side_{side_index} is '
                           f'not a coplanar ruled face between matching '
                           f'polygon edges')}
    return {'kind': 'unknown',
            'reason': f'unknown loft suffix {suffix!r}'}


def _sole_closed_curve_samples_mm(sketch_name: str, part):
    """Sampled points of a sketch's only entity, a closed curve, or ``None``.

    Sketch-local millimetres. ``None`` unless the sketch holds exactly
    one ``sk.curve_points(..., closed=True)`` curve and nothing else.
    """
    sk_node = lookup_sketch(part, sketch_name) if sketch_name else None
    sk = sk_node.params.get('sketch') if sk_node is not None else None
    if sk is None:
        return None
    curves = list((getattr(sk, '_curves', None) or {}).values())
    if len(curves) != 1:
        return None
    if any(getattr(sk, a, None) for a in ('_polylines', '_lines', '_arcs',
                                           '_circles', '_ellipses',
                                           '_conics', '_parabolas')):
        return None
    curve = curves[0]
    if not getattr(curve, 'closed', getattr(curve, '_closed', False)):
        return None
    evaluate = getattr(curve, 'evaluate', None)
    if not callable(evaluate):
        return None
    try:
        rows = [(float(r[0]) * 1000.0, float(r[1]) * 1000.0)
                for r in evaluate()]
    except (TypeError, ValueError, IndexError, AttributeError):
        return None
    return rows if len(rows) >= 3 else None


def _loft_curve_lateral(start_name, end_name, start_frame, end_frame, part):
    """A two-section closed-curve loft's single lateral, or ``None``.

    A loft between two closed ``curve_points`` sections (an airfoil vane
    drawn smooth) is one B-spline face named ``.lateral``. It has no
    analytic kind, so predict it as a ``loft`` whose sections are discs
    about each section's centre, radius the farthest sampled point; the
    matcher then compares that AABB with the face's bounding box and
    only B-spline / ``other`` faces are candidates. Without this the
    face could not be named at all, so a root fillet between a smooth
    vane and its hub could not select the vane (#4217).
    """
    sections = []
    for name, frame in ((start_name, start_frame), (end_name, end_frame)):
        rows = _sole_closed_curve_samples_mm(name, part)
        if rows is None:
            return None
        cx = sum(x for x, _ in rows) / len(rows)
        cy = sum(y for _, y in rows) / len(rows)
        reach = max(math.hypot(x - cx, y - cy) for x, y in rows)
        normal = _loft_unit3(frame.normal)
        if normal is None or reach <= 0.0:
            return None
        sections.append({
            'center': lift_point(frame, cx, cy, 0.0),
            'axis':   normal,
            'major':  reach,
            'minor':  reach,
        })
    return {
        'kind':       'loft',
        'start':      sections[0]['center'],
        'end':        sections[1]['center'],
        'start_axis': sections[0]['axis'],
        'end_axis':   sections[1]['axis'],
        'sections':   tuple(sections),
    }


def _loft_section_point_mm(sketch_name: str, frame, part) -> tuple:
    """World-mm anchor on a loft section — circle centre, else profile mean."""
    circle = _sole_circle_in_sketch(sketch_name, part)
    if circle is not None:
        return lift_point(frame, circle[0] * 1000.0, circle[1] * 1000.0, 0.0)
    cx_mm, cy_mm = _profile_center_mm(sketch_name, part)
    return lift_point(frame, cx_mm, cy_mm, 0.0)


def _loft_cap_attrs(sketch_name: str, point: tuple, pull: tuple, *,
                    start: bool, part) -> dict:
    """One loft cap: the section plane, outward along or against ``pull``."""
    cap = {
        'kind':   'plane',
        'normal': tuple(-c for c in pull) if start else pull,
        'point':  point,
    }
    circle = _sole_circle_in_sketch(sketch_name, part)
    if circle is not None:
        cap['outer_radius'] = circle[2] * 1000.0
    return cap


def _loft_circle_lateral(start_name, end_name, start_frame, end_frame,
                         part) -> dict | None:
    """Cylinder / cone for a two-section coaxial circle loft, else None.

    Parallel planes and a purely axial centre offset are the gate.
    A radial offset is the eccentric reducer and must not invent a
    cone (plane-phantom 0 stays 0 — this path never emits a plane).
    """
    c0 = _sole_circle_in_sketch(start_name, part)
    c1 = _sole_circle_in_sketch(end_name, part)
    if c0 is None or c1 is None:
        return None
    n0 = _loft_unit3(start_frame.normal)
    n1 = _loft_unit3(end_frame.normal)
    if n0 is None or n1 is None:
        return None
    if abs(abs(sum(a * b for a, b in zip(n0, n1))) - 1.0) > (
            1.0 - _LOFT_PARALLEL_DOT):
        return None
    p0 = lift_point(start_frame, c0[0] * 1000.0, c0[1] * 1000.0, 0.0)
    p1 = lift_point(end_frame, c1[0] * 1000.0, c1[1] * 1000.0, 0.0)
    delta = tuple(b - a for a, b in zip(p0, p1))
    along = sum(d * n for d, n in zip(delta, n0))
    radial = tuple(d - along * n for d, n in zip(delta, n0))
    if math.sqrt(sum(c * c for c in radial)) > _LOFT_COAXIAL_TOL_MM:
        return None
    if abs(along) < _AXIAL_EPS_MM:
        return None
    return _frustum_lateral(
        c0[2] * 1000.0, 0.0, c1[2] * 1000.0, along,
        axis_point=p0, axis=n0)


def _loft_polygon_side(start_name, end_name, start_frame, end_frame,
                       side_index: int, start_pt: tuple, end_pt: tuple,
                       part) -> dict | None:
    """Plane on corresponding polygon edges when the four corners are coplanar."""
    poly0 = _profile_points_mm(start_name, part)
    poly1 = _profile_points_mm(end_name, part)
    n = len(poly0)
    if n < 3 or n != len(poly1) or not (0 <= side_index < n):
        return None
    a0 = lift_point(start_frame, poly0[side_index][0],
                    poly0[side_index][1], 0.0)
    a1 = lift_point(start_frame, poly0[(side_index + 1) % n][0],
                    poly0[(side_index + 1) % n][1], 0.0)
    b0 = lift_point(end_frame, poly1[side_index][0],
                    poly1[side_index][1], 0.0)
    b1 = lift_point(end_frame, poly1[(side_index + 1) % n][0],
                    poly1[(side_index + 1) % n][1], 0.0)
    v1 = tuple(a1[i] - a0[i] for i in range(3))
    v2 = tuple(b0[i] - a0[i] for i in range(3))
    v3 = tuple(b1[i] - a0[i] for i in range(3))
    cr = _loft_cross3(v1, v2)
    cr_len = math.sqrt(sum(c * c for c in cr))
    if cr_len < 1e-9:
        cr = _loft_cross3(v1, v3)
        cr_len = math.sqrt(sum(c * c for c in cr))
        if cr_len < 1e-9:
            return None
    scale = max(
        math.sqrt(sum(c * c for c in v1)),
        math.sqrt(sum(c * c for c in v2)),
        math.sqrt(sum(c * c for c in v3)),
        1.0,
    )
    volume = abs(sum(cr[i] * v3[i] for i in range(3)))
    if volume / (cr_len * scale) > 1e-6:
        return None
    normal = _loft_unit3(cr)
    if normal is None:
        return None
    mid = tuple(0.25 * (a0[i] + a1[i] + b0[i] + b1[i]) for i in range(3))
    centroid = tuple(0.5 * (start_pt[i] + end_pt[i]) for i in range(3))
    outward = tuple(mid[i] - centroid[i] for i in range(3))
    if sum(normal[i] * outward[i] for i in range(3)) < 0.0:
        normal = tuple(-c for c in normal)
    return {'kind': 'plane', 'normal': normal, 'point': mid}


def _loft_unit3(vec):
    """Unit 3-vector, or ``None`` when the input is missing / zero."""
    if vec is None:
        return None
    try:
        length = math.sqrt(sum(float(c) * float(c) for c in vec))
    except (TypeError, ValueError):
        return None
    if length == 0.0:
        return None
    return tuple(float(c) / length for c in vec)


def _loft_cross3(a, b):
    """3-vector cross product."""
    return (
        a[1] * b[2] - a[2] * b[1],
        a[2] * b[0] - a[0] * b[2],
        a[0] * b[1] - a[1] * b[0],
    )


# ── Pattern transforms ───────────────────────────────────────────────────────

def _unresolved_pattern_instance(attrs, instance_idx: int) -> dict:
    """Seed stays; a later instance must not inherit the seed's attrs."""
    if instance_idx > 0:
        return {'kind': 'unknown'}
    return attrs


def _apply_pattern_transform(attrs: dict, pat_node, instance_idx: int) -> dict:
    """Transform expected attrs by the pattern's offset for this instance.

    pattern_linear: translate by the grid cell along the pattern
    direction(s), read the same way the evaluator reads them.

    pattern_circular: rotate the attrs around the pattern's axis by
    the angle ``circular_pattern_angles`` assigns that index.
    """
    if attrs.get('kind') in ('unknown', 'nonexistent'):
        return attrs

    if pat_node.kind == 'pattern_linear':
        # Two axes, not one. ``instance_idx`` is a flat index over the
        # ``count × count_2`` grid the evaluator builds, so it decomposes
        # into a cell before it becomes an offset. Predicting along the
        # first axis alone put every instance of a 3×2 grid in a row —
        # which was invisible while the propagator only named a row.
        # linear_pattern_extent is the shared definition of how big that
        # grid is; see its docstring for why it is shared.
        from kenforma.geometry._propagation import (
            linear_pattern_cell, linear_pattern_extent,
        )

        count, _count_2 = linear_pattern_extent(pat_node.params)
        i, j = linear_pattern_cell(instance_idx, count)

        direction = pat_node.params.get('direction', '+X')
        spacing_si = (pat_node.params.get('spacing_si')
                      or pat_node.params.get('spacing'))
        # A second-axis-only pattern has no first-axis spacing, and every
        # instance of it sits at i = 0. Returning early on a missing
        # ``spacing_si`` would leave those attrs unmoved, predicting the
        # whole column on top of the seed.
        translation = [0.0, 0.0, 0.0]
        if i and spacing_si is not None:
            try:
                spacing_si = float(spacing_si)
            except (TypeError, ValueError):
                return _unresolved_pattern_instance(attrs, instance_idx)
            offset_vec = pattern_axis_unit(direction)
            if offset_vec is None:
                return _unresolved_pattern_instance(attrs, instance_idx)
            translation = [c * spacing_si * 1000.0 * i for c in offset_vec]

        if j:
            vec_2 = pattern_axis_unit(pat_node.params.get('direction_2'))
            if vec_2 is None:
                # Missing second axis: do not keep axis-1 (or the seed).
                return {'kind': 'unknown'} if instance_idx > 0 else attrs
            try:
                step_2 = float(pat_node.params.get('spacing_2_si')) * 1000.0 * j
            except (TypeError, ValueError):
                step_2 = 0.0
            translation = [t + c * step_2 for t, c in zip(translation, vec_2)]

        return _translate_attrs(attrs, tuple(translation))

    if pat_node.kind == 'pattern_circular':
        # Rotate around the pattern axis the evaluator builds about.
        # ``circular_pattern_angles`` is the shared (index, theta) list
        # (partial sweep, skip, no restated arithmetic).
        from kenforma.geometry._propagation import circular_pattern_angles

        from kenforma.geometry._propagation import circular_pattern_axis

        resolved = circular_pattern_axis(pat_node.params)
        if resolved is None:
            axis_unit = pattern_axis_unit(pat_node.params.get('axis', 'Z'))
            origin = (0.0, 0.0, 0.0)
        else:
            origin_si, axis_unit = resolved
            # Binder attrs are millimetres; ``circular_pattern_axis``
            # returns SI metres. A metre-valued origin in mm space
            # rotates about nearly the world origin.
            origin = (
                float(origin_si[0]) * 1000.0,
                float(origin_si[1]) * 1000.0,
                float(origin_si[2]) * 1000.0,
            )
        if axis_unit is None:
            return _unresolved_pattern_instance(attrs, instance_idx)
        if instance_idx == 0:
            return attrs
        theta = dict(circular_pattern_angles(pat_node.params)).get(instance_idx)
        if theta is None:
            # Index missing from circular_pattern_angles (skip or OOR).
            return {'kind': 'unknown'} if instance_idx > 0 else attrs
        return _rotate_attrs_around_axis(attrs, axis_unit, theta, origin=origin)

    return attrs


def _params_token(params):
    """Scalar params plus ``id`` for the rest. In-place depth edits miss."""
    if not isinstance(params, dict):
        return id(params)
    items = []
    for key in sorted(params, key=str):
        val = params[key]
        if isinstance(val, (int, float, str, bool, type(None))):
            items.append((key, val))
        else:
            items.append((key, id(val)))
    return tuple(items)


def _feature_tree_token(part):
    """Fingerprint so a suppress / rollback / param edit misses.

    Same spirit as the draft-node memo: rollback, in-flight
    feature, feature-list identity and length. Broadened for
    ``expected_attrs`` — any feature kind can change a
    prediction, so each node's name, kind, suppress flag and
    scalar params are in the token (#3264 B1).
    """
    if part is None:
        return None
    pinned = getattr(part, '_pinned_tree_token', None)
    if pinned is not None:
        return pinned
    features = getattr(part, '_features', None) or ()
    rows = []
    for node in features:
        rows.append((
            getattr(node, 'name', None),
            getattr(node, 'kind', None),
            bool(getattr(node, 'suppressed', False)),
            _params_token(getattr(node, 'params', None)),
        ))
    return (
        getattr(part, '_rollback_index', None),
        getattr(part, '_building_feature', None),
        id(features),
        len(features),
        tuple(rows),
    )


_draft_nodes_token = _feature_tree_token


def _active_nodes_of_kind(part, kind: str, cache_attr: str):
    """Active nodes of ``kind`` on ``part``, memoised for the current tree."""
    token = _feature_tree_token(part)
    cached = getattr(part, cache_attr, None)
    if cached is not None and cached[0] == token:
        return cached[1]
    raw_features = getattr(part, '_features', None) or ()
    if not any(getattr(f, 'kind', None) == kind for f in raw_features):
        found = ()
    else:
        from kenforma.part.active import active_feature_nodes
        found = tuple(
            node for node in active_feature_nodes(part)
            if getattr(node, 'kind', None) == kind
        )
    try:
        setattr(part, cache_attr, (token, found))
    except AttributeError:
        pass
    return found


def _active_draft_nodes(part):
    """Draft nodes on ``part``, memoised for the current tree."""
    return _active_nodes_of_kind(part, 'draft', '_cached_active_draft_nodes')


def _active_move_face_nodes(part):
    """``move_face`` nodes on ``part``, memoised for the current tree."""
    return _active_nodes_of_kind(part, 'move_face', '_cached_active_move_face_nodes')


def _active_rotate_face_nodes(part):
    """``rotate_face`` nodes on ``part``, memoised for the current tree."""
    return _active_nodes_of_kind(part, 'rotate_face', '_cached_active_rotate_face_nodes')


def _apply_move_faces_to_attrs(attrs: dict, part, *identifiers) -> dict:
    """Apply later ``Part.move_face`` features that name this face.

    ``Part.move_face`` keeps the host identifier and translates the
    plane. Predicting the un-moved point scores the matcher against
    the old station (``Boss.top`` still at z = 10 after a +2 mm
    raise), so a hole on ``plane_from_face('Boss.top')`` would sit
    inside the slab.

    S1 is normal-only: the authored vector is along ``n``, and the
    plane point moves by that vector in millimetres. An in-plane
    remainder would stay on the same plane.

    Returns a new dict when a move shifts the point; the input
    object when none does.
    """
    ids = {ident for ident in identifiers if ident}
    if not ids or attrs.get('kind') != 'plane':
        return attrs
    point = attrs.get('point')
    if point is None or len(point) != 3:
        return attrs
    move_nodes = _active_move_face_nodes(part)
    if not move_nodes:
        return attrs

    out = attrs
    for node in move_nodes:
        if not _draft_already_on_solid(part, node):
            continue
        faces = (getattr(node, 'params', None) or {}).get('faces') or ()
        if not ids.intersection(faces):
            continue
        raw = (node.params or {}).get('translate_si') or ()
        try:
            t_mm = tuple(float(c) * 1000.0 for c in raw)
        except (TypeError, ValueError):
            continue
        if len(t_mm) != 3:
            continue
        nxt = dict(out)
        nxt['point'] = tuple(p + d for p, d in zip(out['point'], t_mm))
        out = nxt
    return out


def _apply_rotate_faces_to_attrs(attrs: dict, part, *identifiers) -> dict:
    """Apply later ``Part.rotate_face`` features that name this face.

    ``Part.rotate_face`` keeps the host identifier and tilts the
    plane about the authored axis. Predicting the un-rotated
    point scores the matcher against the old station, so a hole
    on ``plane_from_face('Boss.top')`` would sit inside the slab.

    The plane rotates: the normal follows Rodrigues about the
    axis, and the point shears along the old normal by
    ``d · tan(θ)`` so it stays on the wall-extended face.

    Returns a new dict when a rotate shifts the plane; the input
    object when none does.
    """
    ids = {ident for ident in identifiers if ident}
    if not ids or attrs.get('kind') != 'plane':
        return attrs
    point = attrs.get('point')
    normal = attrs.get('normal')
    if point is None or len(point) != 3 or normal is None or len(normal) != 3:
        return attrs
    rotate_nodes = _active_rotate_face_nodes(part)
    if not rotate_nodes:
        return attrs
    from kenforma.part.face_ops import rodrigues, shear_point_along_normal

    out = attrs
    for node in rotate_nodes:
        if not _draft_already_on_solid(part, node):
            continue
        faces = (getattr(node, 'params', None) or {}).get('faces') or ()
        if not ids.intersection(faces):
            continue
        params = node.params or {}
        raw_origin = params.get('axis_origin_si') or ()
        raw_dir = params.get('axis_dir') or ()
        try:
            origin_mm = tuple(float(c) * 1000.0 for c in raw_origin)
            axis_dir = tuple(float(c) for c in raw_dir)
            angle = float(params.get('angle_si'))
        except (TypeError, ValueError):
            continue
        if len(origin_mm) != 3 or len(axis_dir) != 3:
            continue
        mag = math.sqrt(sum(c * c for c in axis_dir))
        if mag == 0.0 or not math.isfinite(mag) or not math.isfinite(angle):
            continue
        axis_dir = tuple(c / mag for c in axis_dir)
        nxt = dict(out)
        nxt['point'] = shear_point_along_normal(
            out['point'], origin_mm, axis_dir, out['normal'], angle)
        nxt['normal'] = rodrigues(out['normal'], axis_dir, angle)
        out = nxt
    return out


def _apply_drafts_to_attrs(attrs: dict, part, *identifiers) -> dict:
    """Apply later ``Part.draft`` features that name this face.

    ``Part.draft`` writes ``faces`` / ``angle_si`` / ``direction`` /
    ``neutral``. The propagator invents no new name — it tilts
    ``Boss.side_0`` or turns ``Boss.lateral`` into the cone OCC
    builds. Predicting the un-drafted plane or cylinder scores
    against the wrong equation (cylinder vs cone is ``inf``).

    Returns a new dict when a draft transforms the surface;
    the input object when none does, so S1 remnant identity
    can tell "no draft" from "draft applied".
    Plane-phantom 0 stays 0: a cylinder path emits a cone,
    never a plane. A cap parallel to the pull is left alone.

    ``FeatureEvaluator`` sets ``part._building_feature`` to the
    node it is applying. Drafts at or after that name are not
    on the solid yet — predicting their cone would score ``inf``
    against the host cylinder and ``_draft`` cannot identify
    ``Boss.lateral``. After evaluate the marker is clear and
    every draft applies (the bind-time cone).
    """
    ids = {ident for ident in identifiers if ident}
    if (not ids
            or attrs.get('kind') in ('unknown', 'nonexistent')):
        return attrs
    from kenforma.geometry.rounding_select import draft_face_ids

    out = attrs
    # Drafts past the bar or suppressed are not on the solid the
    # evaluator just built. Predicting them would score a cone
    # against the cylinder that is actually there.
    for node in _active_draft_nodes(part):
        if not _draft_already_on_solid(part, node):
            continue
        faces = draft_face_ids(getattr(node, 'params', None) or {})
        if not ids.intersection(faces):
            continue
        nxt = _apply_one_draft(out, node, part)
        if nxt is not out:
            out = nxt
    return out


def _draft_already_on_solid(part, node) -> bool:
    """True when ``node`` has already been built onto the solid.

    ``part._building_feature`` is the feature
    :class:`~kenforma.export.step.FeatureEvaluator` is applying.
    Walk ``_features`` in order: a draft *before* that name is
    on the solid; the in-flight feature and everything after
    it is not. No marker (bind after evaluate) means every
    draft has run.
    """
    frontier = getattr(part, '_building_feature', None)
    if not frontier:
        return True
    for feat in getattr(part, '_features', None) or ():
        name = getattr(feat, 'name', None)
        if name == frontier:
            return False
        if feat is node or name == getattr(node, 'name', None):
            return True
    return True


def _apply_one_draft(attrs: dict, node, part) -> dict:
    """Tilt one plane or cone-ify one cylinder from ``node``'s keys."""
    from kenforma.geometry.rounding_select import (
        draft_neutral_origin_si, draft_pull_direction,
        drafted_cylinder, drafted_plane,
    )

    params = getattr(node, 'params', None) or {}
    try:
        angle = float(params.get('angle_si') or 0.0)
        pull = draft_pull_direction(params)
    except (TypeError, ValueError):
        return attrs
    if abs(angle) < 1e-12:
        return attrs
    neutral_si = draft_neutral_origin_si(params, part)
    kind = attrs.get('kind')
    if kind == 'plane':
        normal = attrs.get('normal')
        point_mm = attrs.get('point')
        if normal is None or point_mm is None:
            return attrs
        point_si = tuple(float(c) * _MM_TO_M for c in point_mm)
        predicted = drafted_plane(point_si, normal, pull, angle, neutral_si)
        if predicted is None:
            return attrs
        new_normal, hinge_si = predicted
        out = dict(attrs)
        out['kind'] = 'plane'
        out['normal'] = tuple(float(c) for c in new_normal)
        out['point'] = tuple(float(c) / _MM_TO_M for c in hinge_si)
        return out
    if kind == 'cylinder':
        axis = attrs.get('axis')
        point_mm = attrs.get('point')
        radius_mm = attrs.get('radius')
        if axis is None or point_mm is None or radius_mm is None:
            return attrs
        point_si = tuple(float(c) * _MM_TO_M for c in point_mm)
        predicted = drafted_cylinder(
            point_si, axis, float(radius_mm) * _MM_TO_M,
            pull, angle, neutral_si)
        if predicted is None:
            return attrs
        apex_si, cone_axis, half_angle = predicted
        # Drop cylinder-only terms (extent / axial_center /
        # radius). A cone that kept them would charge a correct
        # match for the scorer's own leftover.
        return {
            'kind':       'cone',
            'apex':       tuple(float(c) / _MM_TO_M for c in apex_si),
            'axis':       tuple(float(c) for c in cone_axis),
            'half_angle': float(half_angle),
        }
    return attrs


def _apply_mirror_transform(attrs: dict, mirror_node) -> dict:
    """Reflect position- and direction-bearing attrs through the plane.

    Positions go through :func:`reflect_point` (offset enters).
    Direction vectors (``normal``, ``axis``, ``major_dir``) go through
    :func:`reflect_vector` (offset does not). Unknown/nonexistent
    attrs pass through unchanged.
    """
    if attrs.get('kind') in ('unknown', 'nonexistent'):
        return attrs
    from kenforma.geometry._propagation import (
        mirror_plane_spec, reflect_point, reflect_vector,
    )

    try:
        plane_kind, offset_si = mirror_plane_spec(mirror_node.params or {})
    except ValueError:
        return {'kind': 'unknown',
                'reason': (f'cannot predict {mirror_node.name!r}: '
                           f'plane is not a principal XY/XZ/YZ plane')}
    offset_mm = float(offset_si) * 1000.0
    out = dict(attrs)
    for key in ('point', 'center', 'apex', 'axis_point', 'start', 'end'):
        if key in out and isinstance(out[key], tuple) and len(out[key]) == 3:
            out[key] = reflect_point(out[key], plane_kind, offset_mm)
    for key in ('normal', 'axis', 'major_dir'):
        if key in out and isinstance(out[key], tuple) and len(out[key]) == 3:
            out[key] = reflect_vector(out[key], plane_kind)
    out = _map_region_fields(out, lambda p: reflect_point(p, plane_kind, offset_mm))
    return out


def _translate_attrs(attrs: dict, translation: tuple) -> dict:
    """Translate position-bearing attrs by a 3D vector."""
    out = dict(attrs)
    tx, ty, tz = translation
    for key in ('point', 'center', 'apex', 'axis_point', 'start', 'end'):
        if key in out and isinstance(out[key], tuple) and len(out[key]) == 3:
            ox, oy, oz = out[key]
            out[key] = (ox + tx, oy + ty, oz + tz)
    out = _map_region_fields(out, lambda p: (p[0] + tx, p[1] + ty, p[2] + tz))
    return out


def _rotate_attrs_around_axis(attrs: dict, axis: tuple, theta: float,
                              origin: tuple = (0.0, 0.0, 0.0)) -> dict:
    """Rotate position-bearing attrs by ``theta`` radians around the
    given unit axis. Uses Rodrigues' rotation formula.

    Positions rotate, and so does ``major_dir`` — an extruded ellipse's
    major axis genuinely points a different way on every instance of a
    circular pattern, and it is the field that tells one vane from the
    next once their centres are all the same distance from the axis.

    **Plane normals and surface axes rotate too, and they used not to.**
    The reasoning they were left out on was that for the axial patterns
    kenforma had, a patterned face's axis is either parallel to the
    pattern axis — which Rodrigues leaves alone, so rotating it costs
    nothing — or scored by magnitude. Both halves hold for an axial
    feature and neither holds for a **radial** one: the turbojet
    combustor patterns six vaporiser ports through a liner wall and six
    stubs off a manifold ring, every one of them a cylinder whose axis
    points *out* of the pattern axis, and every instance came back
    carrying the seed's direction. It is not a scoring near-miss — the
    assembly mates on this frame, so six tubes concentric on six ports
    were six tubes concentric on one, and the solve moved them to
    satisfy it. A direction rotates by the same Rodrigues step as a
    position, because the step is a rotation about an axis through the
    origin and carries no translation; the only reason to treat the two
    differently was that nothing had a direction worth rotating.
    """
    out = dict(attrs)
    cos_t = math.cos(theta)
    sin_t = math.sin(theta)
    ux, uy, uz = axis
    ox, oy, oz = (float(origin[0]), float(origin[1]), float(origin[2]))
    _DIRECTION = {'major_dir', 'axis', 'normal', 'direction'}
    for key in ('point', 'center', 'apex', 'axis_point', 'major_dir',
                'start', 'end', 'axis', 'normal', 'direction'):
        if key in out and isinstance(out[key], tuple) and len(out[key]) == 3:
            vx, vy, vz = out[key]
            if key not in _DIRECTION:
                vx, vy, vz = vx - ox, vy - oy, vz - oz
            # Rodrigues: v_rot = v*cos + (u×v)*sin + u*(u·v)*(1-cos)
            dot = ux*vx + uy*vy + uz*vz
            cx = uy*vz - uz*vy
            cy = uz*vx - ux*vz
            cz = ux*vy - uy*vx
            rx = vx*cos_t + cx*sin_t + ux*dot*(1 - cos_t)
            ry = vy*cos_t + cy*sin_t + uy*dot*(1 - cos_t)
            rz = vz*cos_t + cz*sin_t + uz*dot*(1 - cos_t)
            if key not in _DIRECTION:
                rx, ry, rz = rx + ox, ry + oy, rz + oz
            out[key] = (rx, ry, rz)
    def _rot(p):
        vx, vy, vz = p[0] - ox, p[1] - oy, p[2] - oz
        dot = ux*vx + uy*vy + uz*vz
        cx = uy*vz - uz*vy
        cy = uz*vx - ux*vz
        cz = ux*vy - uy*vx
        return (
            vx*cos_t + cx*sin_t + ux*dot*(1 - cos_t) + ox,
            vy*cos_t + cy*sin_t + uy*dot*(1 - cos_t) + oy,
            vz*cos_t + cz*sin_t + uz*dot*(1 - cos_t) + oz,
        )
    out = _map_region_fields(out, _rot)
    return out


# ── Sketch inspection ────────────────────────────────────────────────────────

def _extract_circle_from_sketch(sketch_name: str, part) -> tuple | None:
    """If a sketch is a single circle, return ``(cx, cy, radius)``
    in metres (sketch-frame). Otherwise None.

    Used by cut_extrude wall/bottom derivation to find the hole's
    center and radius from its profile sketch.
    """
    sk_node = lookup_sketch(part, sketch_name)
    if sk_node is None:
        return None
    sk = sk_node.params.get('sketch')
    if sk is None:
        return None
    circles = getattr(sk, '_circles', None)
    if circles is None or len(circles) != 1:
        return None
    c = next(iter(circles.values()))
    try:
        cx = float(getattr(c.center.x, 'magnitude', c.center.x))
        cy = float(getattr(c.center.y, 'magnitude', c.center.y))
        r  = float(getattr(c.radius, 'magnitude', c.radius))
        # Inch-authored sketches store pint quantities in inches;
        # convert to metres. Defensive: check for the unit string.
        for name, val in (('cx', c.center.x), ('cy', c.center.y), ('r', c.radius)):
            unit = str(getattr(val, 'units', '')).lower()
            if 'inch' in unit or unit == 'in':
                if name == 'cx': cx = cx * 0.0254
                if name == 'cy': cy = cy * 0.0254
                if name == 'r':  r  = r  * 0.0254
        return (cx, cy, r)
    except Exception:
        return None


def _sole_ellipse_in_sketch(sketch_name: str, part):
    """The one ``SketchEllipse`` in a sketch that holds nothing else.

    An extruded ellipse is one OCC face, so ``.lateral`` maps onto it
    exactly — but only when the ellipse is the whole profile. Anything
    else in the sketch means a different surface, or more than one.

    "Readable" is checked, not assumed: an entry in ``_ellipses`` that
    does not carry the four attributes an ellipse is described by is
    not one this module can use. ``expected_attrs`` is called over every
    named face of every part and answers ``{'kind': 'unknown', ...}``
    rather than raising, so a malformed entity has to fail here, where
    the answer is "no readable ellipse", instead of as an
    ``AttributeError`` three frames down.
    """
    sk_node = lookup_sketch(part, sketch_name) if sketch_name else None
    sk = sk_node.params.get('sketch') if sk_node is not None else None
    if sk is None:
        return None
    for attr in ('_lines', '_polylines', '_circles', '_curves'):
        if getattr(sk, attr, None):
            return None
    ellipses = list((getattr(sk, '_ellipses', None) or {}).values())
    if len(ellipses) != 1:
        return None
    ellipse = ellipses[0]
    if not all(hasattr(ellipse, name) for name in
               ('center', 'semi_major', 'semi_minor', 'angle_rad')):
        return None
    return ellipse


def _extruded_ellipse_attrs(ellipse, frame, axis: tuple,
                            extent_mm: float | None) -> dict:
    """Predict the lateral surface of an extruded ellipse.

    ``gp_Elips`` keeps major >= minor and treats the major axis as its
    frame's X direction, which is what ``export.step`` builds and what
    ``occ_attrs`` reads back. kenforma's ``semi_major`` and
    ``semi_minor`` are only the names the author gave them, so they are
    ordered here the same way the evaluator orders them — swapping the
    axes turns the rotation a quarter turn, which is the same ellipse.
    """
    major = float(ellipse.semi_major) * 1000.0
    minor = float(ellipse.semi_minor) * 1000.0
    angle = float(ellipse.angle_rad)
    if minor > major:
        major, minor = minor, major
        angle += math.pi / 2.0

    cx = float(ellipse.center.x) * 1000.0
    cy = float(ellipse.center.y) * 1000.0
    attrs = {
        'kind':      'extruded_ellipse',
        'center':    lift_point(frame, cx, cy, 0.0),
        'axis':      axis,
        'major_dir': lift_vector(frame, math.cos(angle), math.sin(angle)),
        'major':     major,
        'minor':     minor,
    }
    if extent_mm is not None:
        attrs['extent'] = extent_mm
    return attrs


def _annular_profile(node, part) -> tuple | None:
    """``(cx_mm, cy_mm, r_outer_mm, r_inner_mm)`` for an annular profile.

    Whether a profile *is* annular is the kernel's call, not this
    module's: ``annular_profile`` is what decides between
    emitting ``.lateral_outer`` / ``.lateral_inner`` and a single
    ``.lateral``, so asking it directly means the predictor and the
    registry can never disagree about which names exist. It returns the
    two radii; the shared centre comes from the sketch.

    Returns ``None`` when the profile isn't annular.
    """
    from kenforma.geometry import annular_profile

    radii = annular_profile(node, part)
    if radii is None:
        return None
    r_outer_si, r_inner_si = radii

    sk_node = lookup_sketch(part, node.params.get('sketch'))
    sk = sk_node.params.get('sketch') if sk_node is not None else None
    circles = list((getattr(sk, '_circles', None) or {}).values()) if sk else []
    if not circles:
        return None
    try:
        centre = circles[0].center
        cx = float(getattr(centre.x, 'magnitude', centre.x)) * 1000.0
        cy = float(getattr(centre.y, 'magnitude', centre.y)) * 1000.0
    except (AttributeError, TypeError, ValueError):
        return None
    return (cx, cy, r_outer_si * 1000.0, r_inner_si * 1000.0)


#: Interior samples per arc when building a cap region. Endpoints
#: are the polyline vertices; this is only the bulge.
_ARC_REGION_SAMPLES = 16
_ARC_END_TOL_MM = 1e-3


def _almost_same_mm(p, q, tol=_ARC_END_TOL_MM) -> bool:
    return abs(p[0] - q[0]) <= tol and abs(p[1] - q[1]) <= tol


def _sample_arc_interior_mm(arc, n=_ARC_REGION_SAMPLES) -> list:
    """Arc samples in sketch-local mm, endpoints omitted."""
    point_at = getattr(arc, 'point_at', None)
    if callable(point_at):
        pts = []
        for i in range(1, n):
            xy = _xy_si(point_at(i / n))
            if xy is not None:
                pts.append((xy[0] * 1000.0, xy[1] * 1000.0))
        return pts
    centre = _xy_si(getattr(arc, 'center', None))
    try:
        radius = float(getattr(arc, 'radius'))
        start = float(getattr(arc, 'start_angle'))
        sweep = float(getattr(arc, 'sweep_angle'))
    except (TypeError, ValueError, AttributeError):
        return []
    if centre is None:
        return []
    cx, cy = centre[0] * 1000.0, centre[1] * 1000.0
    r_mm = radius * 1000.0
    pts = []
    for i in range(1, n):
        ang = start + sweep * (i / n)
        pts.append((cx + r_mm * math.cos(ang), cy + r_mm * math.sin(ang)))
    return pts


def _arc_endpoints_mm(arc):
    start = _xy_si(getattr(arc, 'start', None)
                   or getattr(arc, 'start_point', None))
    end = _xy_si(getattr(arc, 'end', None)
                 or getattr(arc, 'end_point', None))
    if start is None or end is None:
        return None
    return ((start[0] * 1000.0, start[1] * 1000.0),
            (end[0] * 1000.0, end[1] * 1000.0))


def _splice_arcs_into_polygon_mm(polygon, arcs) -> list:
    """Replace each chord that matches an arc with sampled bulge points."""
    unused = list(arcs)
    pts = list(polygon)
    if len(pts) >= 2 and _almost_same_mm(pts[0], pts[-1]):
        pts = pts[:-1]
    n = len(pts)
    if n < 2 or not unused:
        return list(polygon)
    out = []
    for i in range(n):
        a = pts[i]
        b = pts[(i + 1) % n]
        out.append(a)
        match_i = None
        reverse = False
        for j, arc in enumerate(unused):
            ends = _arc_endpoints_mm(arc)
            if ends is None:
                continue
            start, end = ends
            if _almost_same_mm(start, a) and _almost_same_mm(end, b):
                match_i, reverse = j, False
                break
            if _almost_same_mm(start, b) and _almost_same_mm(end, a):
                match_i, reverse = j, True
                break
        if match_i is None:
            continue
        samples = _sample_arc_interior_mm(unused.pop(match_i))
        if reverse:
            samples = list(reversed(samples))
        out.extend(samples)
    return out


def _profile_region_points_mm(sketch_name: str, part) -> list:
    """``_profile_points_mm`` plus sampled arcs on matching edges.

    ``_profile_points_mm`` is the revolve/side reader and must keep
    returning the linear vertices only. The cap region is the one
    that has to contain the bulge of a polyline+arc island.
    """
    polygon = _profile_points_mm(sketch_name, part)
    if len(polygon) < 2:
        return polygon
    sk_node = lookup_sketch(part, sketch_name) if sketch_name else None
    sk = sk_node.params.get('sketch') if sk_node is not None else None
    if sk is None:
        return polygon
    arcs = list((getattr(sk, '_arcs', None) or {}).values())
    if not arcs:
        return polygon
    return _splice_arcs_into_polygon_mm(polygon, arcs)


def _profile_region_mm(sketch_name, part, frame, cap_point, base):
    """World polygon and AABB of a polygonal extrude cap, or ``None``.

    The binder groups boolean-split remnants only when each piece
    lies inside this polygon (not its AABB). Circles already emit
    ``outer_radius`` and must not take this path. Arcs are sampled
    into the loop so a polyline+arc (a D, a tombstone) is not
    reduced to its chord.
    """
    polygon = _profile_region_points_mm(sketch_name, part)
    if len(polygon) < 3 or frame is None or cap_point is None or base is None:
        return None
    offset = tuple(c - b for c, b in zip(cap_point, base))
    world = []
    for x, y in polygon:
        p = lift_point(frame, x, y, 0.0)
        world.append(tuple(a + d for a, d in zip(p, offset)))
    return (tuple(world), _aabb6_from_points(world))


def _aabb6_from_points(points) -> tuple:
    xs, ys, zs = zip(*points)
    return (min(xs), min(ys), min(zs), max(xs), max(ys), max(zs))


def _map_direction(map_point, base, vec):
    """Image of direction ``vec`` at ``base`` under a rigid point map."""
    b = map_point(base)
    t = map_point(tuple(base[i] + vec[i] for i in range(3)))
    return tuple(float(t[i] - b[i]) for i in range(3))


def _map_loft_sections(attrs: dict, map_point) -> dict:
    """Map ``sections`` discs and section axes of a ``loft`` prediction."""
    raw = attrs.get('sections')
    if not isinstance(raw, (tuple, list)) or not raw:
        return attrs
    out = dict(attrs)
    mapped = []
    for item in raw:
        if not isinstance(item, dict):
            mapped.append(item)
            continue
        sec = dict(item)
        ctr = tuple(float(c) for c in item['center'])
        sec['center'] = tuple(float(c) for c in map_point(ctr))
        if item.get('axis') is not None:
            sec['axis'] = _map_direction(map_point, ctr, item['axis'])
        mapped.append(sec)
    out['sections'] = tuple(mapped)
    for key, base_key in (('start_axis', 0), ('end_axis', -1)):
        vec = attrs.get(key)
        if isinstance(vec, tuple) and len(vec) == 3:
            base = tuple(float(c) for c in raw[base_key]['center']) \
                if isinstance(raw[base_key], dict) else (0.0, 0.0, 0.0)
            out[key] = _map_direction(map_point, base, vec)
    return out


def _map_region_fields(attrs: dict, map_point) -> dict:
    """Translate / rotate / reflect ``region_polygon`` and ``region_bbox``.

    Also maps a ``loft`` prediction's ``sections`` discs (centre, and
    axis as the image of ``center + axis`` minus the image of the
    centre) plus ``start_axis`` / ``end_axis``. Without this a
    patterned or mirrored curve-section loft kept the seed's discs and
    every instance bound to the seed vane.
    """
    out = dict(attrs)
    out = _map_loft_sections(out, map_point)
    poly = out.get('region_polygon')
    if isinstance(poly, (tuple, list)) and len(poly) >= 3:
        mapped = tuple(map_point(p) for p in poly)
        out['region_polygon'] = mapped
        out['region_bbox'] = _aabb6_from_points(mapped)
        return out
    box = out.get('region_bbox')
    if isinstance(box, tuple) and len(box) == 6:
        out['region_bbox'] = _map_region_bbox(box, map_point)
    return out


def _profile_region_bbox_mm(sketch_name, part, frame, cap_point, base
                            ) -> tuple | None:
    """World AABB of a polygonal extrude cap, or ``None``.

    Kept as a thin wrapper so existing callers and tests that still
    ask for the box do not break. Grouping uses the polygon.
    """
    region = _profile_region_mm(sketch_name, part, frame, cap_point, base)
    if region is None:
        return None
    return region[1]


def _map_region_bbox(box, map_point) -> tuple:
    """Rebuild an AABB after mapping each of its eight corners."""
    corners = (
        (box[0], box[1], box[2]),
        (box[0], box[1], box[5]),
        (box[0], box[4], box[2]),
        (box[0], box[4], box[5]),
        (box[3], box[1], box[2]),
        (box[3], box[1], box[5]),
        (box[3], box[4], box[2]),
        (box[3], box[4], box[5]),
    )
    mapped = [map_point(c) for c in corners]
    xs, ys, zs = zip(*mapped)
    return (min(xs), min(ys), min(zs), max(xs), max(ys), max(zs))


def _profile_outer_radius_mm(node, part) -> float | None:
    """How far a circular or annular profile reaches from its centre.

    ``None`` for every other profile shape, which is the point: this is
    only sound where the resulting face is a disc or a ring, so that
    half the face's lateral bounding-box span *is* this number. The
    scorer compares the two directly, and a polygon would make that
    comparison a mismatch rather than a measurement.
    """
    annulus = _annular_profile(node, part)
    if annulus is not None:
        return annulus[2]
    circle = _sole_circle_in_sketch(node.params.get('sketch'), part)
    if circle is not None:
        return circle[2] * 1000.0
    return None


def _inner_lateral_attrs(node, part, suffix: str, frame, axis: tuple,
                         extent_mm: float | None) -> dict:
    """A cylinder for hole ``inner_lateral_<i>``, in creation order.

    ``i`` counts holes of a profile that is not a concentric ring.
    A circular hole is a cylinder. A polygonal hole is several planes
    under one name; that shape stays unknown here.
    """
    try:
        index = int(suffix[len('inner_lateral_'):])
    except ValueError:
        return {'kind': 'unknown',
                'reason': f'malformed inner-wall suffix {suffix!r}'}
    from kenforma.geometry._propagation import _profile_holes
    holes = _profile_holes(node, part)
    if index < 0 or index >= len(holes):
        return {'kind': 'nonexistent',
                'reason': (f'{node.name!r} has no hole {index} '
                           f'({len(holes)} hole(s))')}
    hole = holes[index]
    if hole.kind != 'circle' or not hole.circle:
        return {'kind': 'unknown',
                'reason': (f'{suffix} on {node.name!r} is not a '
                           f'circular hole')}
    cx, cy, radius = hole.circle
    base = lift_point(frame, cx * 1000.0, cy * 1000.0, 0.0)
    attrs = {
        'kind':   'cylinder',
        'point':  base,
        'axis':   axis,
        'radius': float(radius) * 1000.0,
    }
    if extent_mm is not None:
        attrs['extent'] = extent_mm
        attrs['axial_center'] = tuple(
            b + a * _axial_midstation(node, extent_mm)
            for b, a in zip(base, axis))
    return attrs


def _axial_midstation(node, extent_mm: float) -> float:
    """Where along ``axis`` the prism's mid-station sits, in mm.

    ``axis`` is the signed extrude direction. One-directional the
    sweep starts on the sketch plane, so the middle is half the
    extent. Symmetric the plane is already the middle. Two-sided
    ``[−d2, +d1]`` along that axis is ``(d1−d2)/2``, not half of
    ``d1+d2``.
    """
    from kenforma.geometry._propagation import two_sided_depths_si

    params = getattr(node, 'params', None) or {}
    if params.get('symmetric'):
        return 0.0
    pair = two_sided_depths_si(params)
    if pair is not None:
        d1, d2 = pair
        return 0.5 * (d1 - d2) * 1000.0
    return 0.5 * extent_mm


def _annular_wall_attrs(node, part, suffix: str, frame, axis: tuple,
                        extent_mm: float | None) -> dict:
    """A cylinder for the outer or inner wall of an annular profile.

    ``suffix`` is the trailing word — ``'outer'`` or ``'inner'`` — from
    ``.lateral_outer`` / ``.wall_inner`` and friends.
    """
    annulus = _annular_profile(node, part)
    if annulus is None:
        return {'kind': 'unknown',
                'reason': (f'{node.kind} {node.name!r} names an {suffix} wall '
                           f'but its profile is not two concentric circles')}
    cx, cy, r_outer, r_inner = annulus
    base = lift_point(frame, cx, cy, 0.0)
    attrs = {
        'kind':   'cylinder',
        'point':  base,
        'axis':   axis,
        'radius': r_outer if suffix == 'outer' else r_inner,
    }
    if extent_mm is not None:
        attrs['extent'] = extent_mm
        # And where along the axis, for the same reason a revolve
        # segment carries it: a part with two rings of equal radius at
        # different heights makes two faces identical on every other
        # term. volute_casing has exactly that — BackRing and FrontRing
        # share both radii and differ only in station.
        attrs['axial_center'] = tuple(
            b + a * _axial_midstation(node, extent_mm)
            for b, a in zip(base, axis))
    return attrs


def _sole_circle_in_sketch(sketch_name: str, part) -> tuple | None:
    """``(cx, cy, radius)`` in metres if the sketch holds exactly one
    circle *and nothing else*, otherwise ``None``.

    ``.lateral`` only maps onto a single OCC cylinder when the profile
    is that one circle. A sketch that also carries lines, a polyline, a
    second circle, or an ellipse produces a different surface (or more
    than one), so it must not be predicted as a cylinder.
    """
    sk_node = lookup_sketch(part, sketch_name) if sketch_name else None
    if sk_node is None:
        return None
    sk = sk_node.params.get('sketch')
    if sk is None:
        return None
    for attr in ('_lines', '_polylines', '_ellipses', '_curves'):
        if getattr(sk, attr, None):
            return None
    return _extract_circle_from_sketch(sketch_name, part)
