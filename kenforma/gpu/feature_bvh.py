"""
kenforma.gpu.feature_bvh
========================
Feature-level SAH BVH for picking inside one dense solid.

Leaves are the non-sketch ``publishing_feature_nodes``. Trusted
``extrude`` / ``cut_extrude`` leaves get a tree box from
``Part.feature_bbox_si``, padded ``5e-3 + 1e-4`` m. A
``pattern_linear`` / ``pattern_circular`` / ``pattern_curve`` /
``pattern_sketch`` / ``pattern_fill`` / ``mirror`` leaf whose
seed is itself a trusted (and not demoted) leaf is split into
per-instance sub-leaves: each owns that instance's faces
(``identifiers_for_stem``, never ``created_by``) and the seed's
raw box transformed by the evaluator's placement, then padded
the same way. The product build does not evaluate OpenCASCADE
or match OCC faces; the OCC ⊆ padded-tree-box check lives in
``tests/test_dense_part_feature_bvh_occ.py``. Every other leaf,
and any placeable face no leaf claims, sits in an always-scored
bucket that is never pruned. ``bvh.py`` is reuse-only: same
``BVHBuilder`` / ``AABB``, no assembly TLAS change, no DualBrep.

FaceResolver is the cull hook. Paint-field AABB guards read
:func:`trusted_paint_boxes_si` (same trust rules and pad). This
module does not emit GLSL and does not change pick behaviour.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Iterable, List, Optional, Sequence, Tuple

from kenforma.bvh import AABB, BVHBuilder
from kenforma.part.active import publishing_feature_nodes
from kenforma.part._derived_sketch import PROFILE_SKETCH_KINDS
from kenforma.part.feature_names import face_stem, identifiers_for_stem, resolve_feature

#: Same 0.1 mm window as ``face_pick.DEFAULT_TOLERANCE_M``. Kept here so
#: this module does not import ``face_pick`` (FaceResolver imports us).
_PICK_TOLERANCE_M = 1.0e-4

#: Threshold compares **leaf** count, not ``len(part.features)``.
FEATURE_BVH_MIN_LEAVES = 65

#: ``AABB.padded`` default (5 mm) plus the pick window.
_TREE_BOX_PAD_M = 5e-3

#: Paint and pick use the same pad (5 mm + 0.1 mm).
PAINT_BOX_PAD_M = _TREE_BOX_PAD_M + _PICK_TOLERANCE_M

_TRUSTED_KINDS = frozenset({'extrude', 'cut_extrude'})
_PATTERN_KINDS = frozenset({
    'pattern_linear', 'pattern_circular', 'mirror',
    'pattern_curve', 'pattern_sketch', 'pattern_fill',
})
_NON_BODY_KINDS = frozenset({
    'sketch', 'cut_extrude', 'cut_revolve', 'cut_sweep',
    'difference', 'fillet', 'fillet_variable', 'chamfer', 'shell',
    'offset_face', 'delete_face', 'move_face', 'rotate_face',
    'move_body', 'delete_body', 'split', 'intersect', 'derived',
    'wrap', 'replace_face',
    'snap_hook', 'lip_groove',
    'derived_sketch',
})
_UNTRUSTED_SKETCH_STORES = ('_arcs', '_ellipses', '_splines', '_nurbs')
from kenforma.features.registry import plugin_face_modifying_methods as _plugin_face_modifying_methods

#: Later features that can move an earlier leaf's faces past the tree
#: pad. Any future face-moving kind must join this set (Kernel B1).
#: Self-registering ``@register_feature`` plugins with ``modifies_faces=True``
#: join automatically.
_FACE_MODIFYING_KINDS = _plugin_face_modifying_methods()
#: B15 body ops have no face selector. A later one demotes every
#: earlier leaf (GPU option (b)) so a stale tree box cannot cull.
_BODY_OP_KINDS = frozenset({
    'move_body', 'delete_body', 'split', 'intersect',
})


_NON_LEAF_KINDS = frozenset({
    'sketch', 'reference_axis', 'reference_point', 'coordinate_system',
    'derived_sketch',
})


def publishing_leaf_nodes(part) -> list:
    """Non-sketch ``publishing_feature_nodes`` — the leaf set."""
    return [node for node in publishing_feature_nodes(part)
            if getattr(node, 'kind', None) not in _NON_LEAF_KINDS]


def publishing_leaf_count(part) -> int:
    return len(publishing_leaf_nodes(part))


def invalidation_key(part) -> tuple:
    """Full key: ``(geometry_hash, rollback_index, (name, suppressed)...)``.

    Uses ``part.features``. Call only when ``face_registry_token`` moved.
    """
    return (
        part.geometry_hash,
        part.rollback_index,
        tuple((node.name, bool(node.suppressed)) for node in part.features),
    )


def _feature_sketch(part, node):
    ref = (node.params or {}).get('sketch')
    if ref is None:
        return None
    if hasattr(ref, '_polylines') or hasattr(ref, '_circles'):
        return ref
    for feat in getattr(part, '_features', ()) or ():
        if getattr(feat, 'kind', None) not in PROFILE_SKETCH_KINDS:
            continue
        sketch = (feat.params or {}).get('sketch')
        if sketch is None:
            continue
        if feat.name == ref or getattr(sketch, 'name', None) == ref:
            return sketch
    return None


def _profile_is_polyline_circle(sketch) -> bool:
    if sketch is None:
        return False
    for store in _UNTRUSTED_SKETCH_STORES:
        if getattr(sketch, store, None):
            return False
    if getattr(sketch, '_lines', None):
        return False
    return bool(getattr(sketch, '_polylines', None)
                or getattr(sketch, '_circles', None))


def _modifier_target_ids(node) -> list:
    params = getattr(node, 'params', None) or {}
    kind = getattr(node, 'kind', None)
    raw: list = []
    if kind == 'draft':
        faces = params.get('faces')
        if isinstance(faces, str):
            raw.append(faces)
        elif faces:
            raw.extend(faces)
    elif kind in ('offset_face', 'delete_face', 'thicken', 'move_face',
                  'rotate_face', 'wrap', 'replace_face'):
        faces = params.get('faces') or params.get('face')

        if isinstance(faces, str):
            raw.append(faces)
        elif faces:
            raw.extend(faces)
    elif kind in ('fillet', 'fillet_variable', 'chamfer'):
        if params.get('selector'):
            raw.append(params['selector'])
        raw.extend(params.get('selectors') or [])
    elif kind == 'shell':
        raw.extend(params.get('openings') or [])
    return [str(item) for item in raw if item]


def _target_hits_leaf(target: str, face_ids) -> bool:
    for ident in face_ids:
        if (target == ident or target.startswith(f'{ident}.')
                or ident.startswith(f'{target}.')):
            return True
    return False


def _later_face_modifier_targets(nodes, index, face_ids) -> bool:
    """True when a later body op exists, or a later modifier names this leaf.

    Body ops have no face selector (``_modifier_target_ids`` is empty),
    so a later ``move_body`` / ``split`` / ``intersect`` / ``delete_body``
    demotes every earlier leaf (GPU option (b)).
    """
    for node in nodes[index + 1:]:
        kind = getattr(node, 'kind', None)
        if kind in _BODY_OP_KINDS:
            return True
        if kind not in _FACE_MODIFYING_KINDS:
            continue
        if not face_ids:
            continue
        for target in _modifier_target_ids(node):
            if _target_hits_leaf(target, face_ids):
                return True
    return False


def _principal_axis(value) -> Optional[tuple]:
    """Unit vector for a principal ±X/±Y/±Z string, else None.

    The evaluator's ``parse_axis_string`` (via ``principal_axis``). A
    custom / unparseable axis is None so the pattern stays in the
    always-scored bucket.
    """
    from kenforma.geometry._propagation import principal_axis
    return principal_axis(value)


def _binder_axis_matches(value) -> bool:
    # Drift guard — always passes today; test_binder_axis_drift_keeps_instances_in_bucket covers it.
    from kenforma.geometry._propagation import pattern_axis_unit
    got = pattern_axis_unit(value)
    return got is not None and got == _principal_axis(value)


def _instance_ids_by_index(stem: str, stem_ids) -> dict:
    """Group ``stem.instance_N.*`` ids once. Trailing-dot prefix match.

    One pass over ``stem_ids`` instead of scanning every face for
    every instance. ``instance_1`` does not claim ``instance_10``.
    """
    grouped: dict = {}
    prefix = f'{stem}.instance_'
    n = len(prefix)
    for ident in stem_ids:
        if not ident.startswith(prefix):
            continue
        rest = ident[n:]
        dot = rest.find('.')
        if dot <= 0:
            continue
        try:
            idx = int(rest[:dot])
        except ValueError:
            continue
        grouped.setdefault(idx, []).append(ident)
    return grouped


def _map_box_corners(raw_box, map_point):
    lo, hi = raw_box
    xs, ys, zs = [], [], []
    for x in (lo[0], hi[0]):
        for y in (lo[1], hi[1]):
            for z in (lo[2], hi[2]):
                px, py, pz = map_point((x, y, z))
                xs.append(px)
                ys.append(py)
                zs.append(pz)
    return ((min(xs), min(ys), min(zs)), (max(xs), max(ys), max(zs)))


def _translate_box(raw_box, translation):
    dx, dy, dz = translation
    return _map_box_corners(
        raw_box, lambda p: (p[0] + dx, p[1] + dy, p[2] + dz))


def _rotate_box(raw_box, axis, theta, origin=(0.0, 0.0, 0.0)):
    ax, ay, az = axis
    ox, oy, oz = origin
    c, s = math.cos(theta), math.sin(theta)
    oc = 1.0 - c

    def _map(p):
        x, y, z = p[0] - ox, p[1] - oy, p[2] - oz
        dot = ax * x + ay * y + az * z
        cx, cy, cz = ay * z - az * y, az * x - ax * z, ax * y - ay * x
        return (x * c + cx * s + ax * dot * oc + ox,
                y * c + cy * s + ay * dot * oc + oy,
                z * c + cz * s + az * dot * oc + oz)

    return _map_box_corners(raw_box, _map)


def _reflect_box(raw_box, plane_kind, offset_si):
    from kenforma.geometry._propagation import reflect_point
    return _map_box_corners(
        raw_box, lambda p: reflect_point(p, plane_kind, offset_si))


def _pattern_seed(part, node):
    """Trusted primitive seed, or None (pattern / unresolvable → bucket)."""
    name = (node.params or {}).get('feature')
    if not name:
        return None
    seed = resolve_feature(part, name, owner=node)
    if seed is None:
        return None
    if getattr(seed, 'kind', None) in _PATTERN_KINDS:
        return None
    return seed


def _seed_trusted_undemoted(part, seed, nodes, named) -> bool:
    if seed is None or not is_trusted_box_leaf(part, seed):
        return False
    try:
        index = next(i for i, item in enumerate(nodes) if item is seed)
    except StopIteration:
        return False
    stem_ids = identifiers_for_stem(named, face_stem(seed))
    return not _later_face_modifier_targets(nodes, index, stem_ids)


def _linear_instance_placements(params):
    """``(flat_index, translation_m)`` copies; None if the axis is not principal."""
    from kenforma.geometry._propagation import linear_pattern_extent
    count, count_2 = linear_pattern_extent(params)
    if count * count_2 <= 1:
        return []
    raw_d1 = params.get('direction', '+X')
    d1 = ((0.0, 0.0, 0.0) if count <= 1
          else _principal_axis(raw_d1))
    if count > 1 and (d1 is None or not _binder_axis_matches(raw_d1)):
        return None
    d2 = (0.0, 0.0, 0.0)
    if count_2 > 1:
        raw_d2 = params.get('direction_2')
        d2 = _principal_axis(raw_d2)
        if d2 is None or not _binder_axis_matches(raw_d2):
            return None
    step_1 = float(params.get('spacing_si') or 0.0)
    step_2 = float(params.get('spacing_2_si') or 0.0)
    out = []
    for j in range(count_2):
        for i in range(count):
            if i == 0 and j == 0:
                continue
            out.append((
                j * count + i,
                (i * step_1 * d1[0] + j * step_2 * d2[0],
                 i * step_1 * d1[1] + j * step_2 * d2[1],
                 i * step_1 * d1[2] + j * step_2 * d2[2]),
            ))
    return out


def _circular_instance_placements(params):
    """``(index, (origin, axis, theta))`` copies matching ``_own_placements``.

    The evaluator does not re-centre a ``symmetric`` sweep
    (``export/step.py`` ``_apply_pattern_circular``), so neither do we.
    Angles come from ``circular_pattern_angles``. Prefers
    ``axis_dir`` / ``axis_point`` so a user axis named ``+Z`` is
    not read as a principal axis.
    """
    from kenforma.geometry._propagation import (
        circular_pattern_angles, circular_pattern_axis,
    )
    resolved = circular_pattern_axis(params)
    if resolved is None:
        return None
    origin, axis = resolved
    raw = params.get('axis', 'Z')
    # Principal-axis patterns still honour the binder drift gate.
    # User axes (axis_dir present) are not principal strings.
    if params.get('axis_dir') is None and not _binder_axis_matches(raw):
        return None
    return [(i, (origin, axis, theta))
            for i, theta in circular_pattern_angles(params)]


def _driven_instance_specs(part, node, stem, grouped, raw):
    """Per-instance boxes for curve / sketch / fill; None if unplaceable.

    Uses :func:`kenforma.geometry.pattern_driven.driven_pattern_placements`
    so the tree boxes match authoring and the STEP evaluator. Instance
    0 is the identity (the seed stays). A placement failure buckets
    the leaf instead of falling through to the mirror path.
    """
    from kenforma.geometry.pattern_driven import driven_pattern_placements
    try:
        placements = driven_pattern_placements(part, node)
    except (TypeError, ValueError):
        return None
    if len(placements) < 2:
        return None
    out = []
    for idx, spec in enumerate(placements):
        if idx == 0:
            continue
        box = raw
        if spec.axis is not None and abs(spec.angle) > 1e-15:
            box = _rotate_box(
                box, spec.axis, spec.angle, origin=spec.origin_si)
        box = _translate_box(box, spec.translation_si)
        out.append((
            f'{stem}.instance_{idx}',
            idx,
            tuple(grouped.get(idx, ())),
            box,
        ))
    return out


def _try_instance_specs(part, node, nodes, named, stem_ids):
    """Per-instance ``(name, index, face_ids, raw_box)`` or None (bucket)."""
    kind = getattr(node, 'kind', None)
    if kind not in _PATTERN_KINDS:
        return None
    seed = _pattern_seed(part, node)
    if not _seed_trusted_undemoted(part, seed, nodes, named):
        return None
    raw = part.feature_bbox_si(seed, include_subtractive=True)
    if raw is None:
        return None
    stem = face_stem(node)
    params = node.params or {}
    grouped = _instance_ids_by_index(stem, stem_ids)
    if kind == 'pattern_linear':
        placements = _linear_instance_placements(params)
        if placements is None:
            return None
        return [(f'{stem}.instance_{idx}', idx,
                 tuple(grouped.get(idx, ())),
                 _translate_box(raw, trans))
                for idx, trans in placements]
    if kind == 'pattern_circular':
        placements = _circular_instance_placements(params)
        if placements is None:
            return None
        return [(f'{stem}.instance_{idx}', idx,
                 tuple(grouped.get(idx, ())),
                 _rotate_box(raw, axis, theta, origin=origin))
                for idx, (origin, axis, theta) in placements]
    if kind in ('pattern_curve', 'pattern_sketch', 'pattern_fill'):
        return _driven_instance_specs(part, node, stem, grouped, raw)
    if getattr(node, 'plane_source_face', None):
        return None
    try:
        from kenforma.geometry._propagation import mirror_plane_spec
        plane_kind, offset_si = mirror_plane_spec(params)
    except ValueError:
        return None
    return [(f'{stem}.mirrored', 1, tuple(stem_ids),
             _reflect_box(raw, plane_kind, offset_si))]


def trusted_paint_boxes_si(part, leaves=None) -> dict:
    """Padded centre / half-extents for trusted paint-field guards.

    Same trust rule, later-modifier demotion, and pad (5 mm + 0.1 mm)
    as :class:`FeatureBvh`. Only ``cut_extrude`` subtracts consume
    these as guards; trusted extrude unions stay open. No pick clamp:
    a cut tool that sticks out of the body is skipped only when the
    sample is outside the tool.
    Pattern / mirror instance leaves stay with the pick tree; paint
    reads the feature name the compiler already emits. Pick behaviour
    is unchanged.

    ``leaves`` is the compiler's already-walked non-sketch active
    list when the caller has one; otherwise this function walks
    :func:`publishing_leaf_nodes`.
    """
    nodes = (list(leaves) if leaves is not None
             else publishing_leaf_nodes(part))
    named = [face.identifier for face in part.named_faces()]
    pad = PAINT_BOX_PAD_M
    out: dict = {}
    for index, node in enumerate(nodes):
        if not is_trusted_box_leaf(part, node):
            continue
        stem_ids = identifiers_for_stem(named, face_stem(node))
        if _later_face_modifier_targets(nodes, index, stem_ids):
            continue
        raw = part.feature_bbox_si(node, include_subtractive=True)
        if raw is None:
            continue
        lo, hi = raw
        out[node.name] = (
            0.5 * (lo[0] + hi[0]),
            0.5 * (lo[1] + hi[1]),
            0.5 * (lo[2] + hi[2]),
            0.5 * (hi[0] - lo[0]) + pad,
            0.5 * (hi[1] - lo[1]) + pad,
            0.5 * (hi[2] - lo[2]) + pad,
        )
    return out


def is_trusted_box_leaf(part, node) -> bool:
    """TRUSTED-BOX RULE (spec B1)."""
    if getattr(node, 'kind', None) not in _TRUSTED_KINDS:
        return False
    params = node.params or {}
    if params.get('up_to') is not None:
        return False
    if params.get('depth_si') is None:
        return False
    if params.get('draft_si'):
        return False
    if params.get('thin'):
        return False
    if not _profile_is_polyline_circle(_feature_sketch(part, node)):
        return False
    return part.feature_bbox_si(node, include_subtractive=True) is not None


def _is_body_contributing(node) -> bool:
    return getattr(node, 'kind', None) not in _NON_BODY_KINDS


def _as_aabb(lo, hi) -> AABB:
    return AABB(min=[float(lo[0]), float(lo[1]), float(lo[2])],
                max=[float(hi[0]), float(hi[1]), float(hi[2])])


def _union_box(boxes: Sequence[Tuple[tuple, tuple]]):
    if not boxes:
        return None
    lo = [min(b[0][i] for b in boxes) for i in range(3)]
    hi = [max(b[1][i] for b in boxes) for i in range(3)]
    return (tuple(lo), tuple(hi))


def _intersect_box(a, b):
    lo = tuple(max(a[0][i], b[0][i]) for i in range(3))
    hi = tuple(min(a[1][i], b[1][i]) for i in range(3))
    if any(lo[i] > hi[i] for i in range(3)):
        return None
    return lo, hi


def _pattern_all_instances_boxed(plan) -> bool:
    return plan is not None and all(spec[3] is not None for spec in plan)


def _clamp_union(part, leaves, plans) -> Optional[tuple]:
    """Union of additive trusted boxes, or None when clamp is not conservative.

    A pattern / mirror leaf counts as trusted here only when every
    instance got a box. Those additive instance boxes join the union
    so a translated boss is not clipped back to the seed.

    A later B15 body op can move faces past every additive box, so
    the clamp is dropped (GPU option (b)).
    """
    if any(getattr(node, 'kind', None) in _BODY_OP_KINDS for node in leaves):
        return None
    body = [node for node in leaves if _is_body_contributing(node)]
    if not body:
        return None
    for node in body:
        if getattr(node, 'kind', None) in _PATTERN_KINDS:
            if not _pattern_all_instances_boxed(plans.get(id(node))):
                return None
        elif not is_trusted_box_leaf(part, node):
            return None
    boxes = []
    for node in leaves:
        if getattr(node, 'kind', None) in _PATTERN_KINDS:
            plan = plans.get(id(node))
            seed = _pattern_seed(part, node) if plan else None
            if seed is not None and _is_body_contributing(seed):
                boxes.extend(spec[3] for spec in plan if spec[3] is not None)
            continue
        box = part.feature_bbox_si(node, include_subtractive=False)
        if box is not None:
            boxes.append(box)
    return _union_box(boxes)


_OCC_PROBE: Optional[bool] = None


def _occ_available() -> bool:
    global _OCC_PROBE
    if _OCC_PROBE is not None:
        return _OCC_PROBE
    try:
        from OCC.Core.Bnd import Bnd_Box  # noqa: F401
    except ImportError:
        _OCC_PROBE = False
        return False
    _OCC_PROBE = True
    return True


def _occ_leaf_box_si(part, face_ids) -> Optional[tuple]:
    """Test-only OCC face-bbox union. The product ``FeatureBvh`` build
    does not call this (GPU S1).

    ``None`` when OCC is missing, any claimed face has empty
    ``occ_faces()``, or the union is void.
    """
    if not face_ids or not _occ_available():
        return None
    from kenforma.geometry.step_import import shape_bbox_si
    by_id = {face.identifier: face for face in part.named_faces()}
    boxes = []
    for ident in face_ids:
        face = by_id.get(ident)
        if face is None:
            return None
        occs = face.occ_faces()
        if not occs:
            return None
        for occ in occs:
            box = shape_bbox_si(occ)
            if box is None:
                return None
            boxes.append(box)
    return _union_box(boxes)


def _append_boxed_leaf(leaves, *, name, kind, stem, trusted, raw,
                       face_ids, clamp, pad, bucket):
    box = None
    if trusted and raw is not None:
        clipped = (_intersect_box(raw, clamp) if clamp is not None else raw)
        if clipped is None:
            trusted = False
            raw = None
        else:
            box = _as_aabb(*clipped).padded(pad)
    if not trusted:
        bucket.update(face_ids)
    leaves.append(FeatureLeaf(
        name=name, kind=kind, stem=stem,
        trusted=trusted, box=box, face_ids=face_ids,
        raw_box=raw,
    ))


def _padded_tree_extents(raw_box, pad: float = _TREE_BOX_PAD_M + _PICK_TOLERANCE_M):
    """Padded tree box (5e-3 + 1e-4 m) used by the OCC ⊆ test."""
    lo, hi = raw_box
    return (
        tuple(float(lo[i]) - pad for i in range(3)),
        tuple(float(hi[i]) + pad for i in range(3)),
    )


def _box_subseteq(inner, outer) -> bool:
    return all(inner[0][i] >= outer[0][i] and inner[1][i] <= outer[1][i]
               for i in range(3))


@dataclass
class FeatureLeaf:
    name: str
    kind: str
    stem: str
    trusted: bool
    box: Optional[AABB]
    face_ids: tuple
    raw_box: Optional[tuple] = None
    occ_box: Optional[tuple] = None


class FeatureBvh:
    """Per-part feature BVH. Built once; FaceResolver drops it when the key moves."""

    def __init__(self, part, *, placeable_ids: Optional[Iterable[str]] = None,
                 tolerance_m: float = _PICK_TOLERANCE_M, compute_key: bool = False):
        self.part = part
        self.tolerance_m = float(tolerance_m)
        self.key = invalidation_key(part) if compute_key else None
        self.leaves: List[FeatureLeaf] = []
        self.bucket_face_ids: Tuple[str, ...] = ()
        self.unclaimed_face_ids: Tuple[str, ...] = ()
        self.nodes: list = []
        self._build(placeable_ids)

    def leaf(self, name: str) -> Optional[FeatureLeaf]:
        for item in self.leaves:
            if item.name == name or item.stem == name:
                return item
        return None

    def _apply_compiler_disagreement(self, leaf_name: str, compiler_extents) -> None:
        """Test hook. Disagreement on an untrusted kind → bucket; never refuse.

        The product build does not run this cross-check.
        """
        del compiler_extents
        item = self.leaf(leaf_name)
        if item is None:
            return
        extra = set(self.bucket_face_ids)
        extra.update(item.face_ids)
        item.trusted = False
        item.box = None
        self.bucket_face_ids = tuple(sorted(extra))
        self._rebuild_nodes()

    def collect(self, local_point_m) -> list:
        """Placeable face ids to score: hit trusted leaves plus the bucket."""
        point = (float(local_point_m[0]), float(local_point_m[1]),
                 float(local_point_m[2]))
        tol2 = self.tolerance_m * self.tolerance_m
        hit = set(self.bucket_face_ids)
        if not self.nodes:
            for item in self.leaves:
                if item.trusted:
                    hit.update(item.face_ids)
            return list(hit)
        stack = [0]
        while stack:
            node = self.nodes[stack.pop()]
            if node.bbox.distance_squared_to(point) > tol2:
                continue
            if node.part_idx >= 0:
                hit.update(self.leaves[node.part_idx].face_ids)
            else:
                if node.left >= 0:
                    stack.append(node.left)
                if node.right >= 0:
                    stack.append(node.right)
        return list(hit)

    def _build(self, placeable_ids):
        nodes = publishing_leaf_nodes(self.part)
        named = [face.identifier for face in self.part.named_faces()]
        placeable = set(placeable_ids) if placeable_ids is not None else set(named)
        claimed: set = set()
        plans = {}
        for node in nodes:
            if getattr(node, 'kind', None) in _PATTERN_KINDS:
                stem_ids = identifiers_for_stem(named, face_stem(node))
                plans[id(node)] = _try_instance_specs(
                    self.part, node, nodes, named, stem_ids)
        clamp = _clamp_union(self.part, nodes, plans)
        pad = _TREE_BOX_PAD_M + _PICK_TOLERANCE_M
        leaves: List[FeatureLeaf] = []
        bucket: set = set()
        for index, node in enumerate(nodes):
            stem = face_stem(node)
            stem_ids = identifiers_for_stem(named, stem)
            members = tuple(ident for ident in stem_ids if ident in placeable)
            claimed.update(members)
            plan = plans.get(id(node))
            if plan is not None:
                inst_claimed: set = set()
                leaves.append(FeatureLeaf(
                    name=node.name, kind=node.kind, stem=stem,
                    trusted=False, box=None, face_ids=members,
                ))
                for inst_name, _idx, inst_ids, raw in plan:
                    inst_members = tuple(i for i in inst_ids if i in placeable)
                    inst_claimed.update(inst_members)
                    trusted = not _later_face_modifier_targets(
                        nodes, index, inst_ids)
                    _append_boxed_leaf(
                        leaves, name=inst_name, kind=node.kind, stem=inst_name,
                        trusted=trusted, raw=raw, face_ids=inst_members,
                        clamp=clamp, pad=pad, bucket=bucket)
                bucket.update(i for i in members if i not in inst_claimed)
                continue
            trusted = (is_trusted_box_leaf(self.part, node)
                       and not _later_face_modifier_targets(nodes, index, stem_ids))
            raw = (self.part.feature_bbox_si(node, include_subtractive=True)
                   if trusted else None)
            _append_boxed_leaf(
                leaves, name=node.name, kind=node.kind, stem=stem,
                trusted=trusted, raw=raw, face_ids=members,
                clamp=clamp, pad=pad, bucket=bucket)
        unclaimed = tuple(sorted(ident for ident in placeable if ident not in claimed))
        bucket.update(unclaimed)
        self.leaves = leaves
        self.bucket_face_ids = tuple(sorted(bucket))
        self.unclaimed_face_ids = unclaimed
        self._rebuild_nodes()

    def _rebuild_nodes(self):
        pairs = [(index, item.box) for index, item in enumerate(self.leaves)
                 if item.trusted and item.box is not None]
        self.nodes = BVHBuilder().build(pairs) if pairs else []
