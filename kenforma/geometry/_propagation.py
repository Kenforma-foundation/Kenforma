"""
kenforma.geometry._propagation
================================
Face-naming propagation rules — one function per feature kind.

Each propagator function takes a ``FaceRegistry`` and the
``FeatureNode`` being applied, then mutates the registry to reflect
the faces this feature creates (and, for cuts/booleans, marks the
existing faces it splits/removes/absorbs).

The orchestrator function ``propagate_all`` rebuilds the entire
registry from scratch on each call by walking the active feature
list. This is the design choice from Phase D1's design doc: cleaner
than incremental mutation because suppress/unsuppress/undo all just
trigger a rebuild.

OCC integration
---------------
Cut and boolean propagators in this commit use placeholder behavior:
they create the new faces the feature contributes, but they DO NOT
mark existing host-body faces as SPLIT/REMOVED/INTERIOR. That
geometry-dependent work lands in Phase D1 Commit 3 when the OCC
query wrapper (kenforma/geometry/_occ_query.py) is written.

This means:
  - Tests in this commit verify "the cut adds the right new faces"
  - Tests in Commit 3 verify "the cut also marks existing faces correctly"

The wiring is in place; the missing piece is the geometry query.

See ``docs/phase-d1-named-faces-design.md`` for the full design.
"""

from __future__ import annotations

import math
from typing import TYPE_CHECKING

from kenforma.geometry.face import FaceStatus, NamedFace
from kenforma.geometry.registry import FaceRegistry
from kenforma.geometry.sketch_frame import sketch_frame_for_node


def _part_feature_names():
    """``kenforma.part.feature_names``, loaded on first use.

    A module-level import pulls in ``kenforma.part`` and everything
    that package imports. Geometry's own import, and a drawing
    export that only needs this module's constants, must not pay
    that. Callers keep the same names.
    """
    from kenforma.part import feature_names
    return feature_names


def _stem(node):
    return _part_feature_names().face_stem(node)


def assign_face_stems(part):
    return _part_feature_names().assign_face_stems(part)


def identifiers_for_stem(part, stem):
    return _part_feature_names().identifiers_for_stem(part, stem)


def lookup_face_source(part, name):
    return _part_feature_names().lookup_face_source(part, name)


def lookup_sketch(part, name):
    return _part_feature_names().lookup_sketch(part, name)


def resolve_feature(part, name, owner=None):
    return _part_feature_names().resolve_feature(part, name, owner=owner)

if TYPE_CHECKING:
    from kenforma.part import FeatureNode, Part


# ── Dispatch table ────────────────────────────────────────────────────────────

# Filled in at the bottom of the file (after all propagator functions
# are defined). The orchestrator looks here to dispatch on feature kind.

_PROPAGATORS: dict[str, callable] = {}

# Two circle centres closer than this (SI metres, = 1 nm) count as
# concentric. Well below any real feature spacing, well above the float
# noise of a unit round-trip.
_CONCENTRIC_TOL_SI = 1e-9

#: Inward-shell convex-radius refusal. 1e-9 m is 1e-6 mm. OCC converts
#: once to millimetres; the compiler and GPU G4 stay in metres. This
#: is not the 1e-9 rad draft-normal check and not the maker's 1e-3 mm
#: tolerance. Refuse when convex radius ≤ face thickness + this.
_SHELL_CURVATURE_TOL_SI = 1e-9

_SHELL_CURVATURE_SENTENCE = (
    "'{name}': thickness {thickness_mm:.4f} mm is not less than "
    "the {radius_mm:.4f} mm convex radius of face {face}."
)


def format_shell_curvature_error(name, thickness_si, radius_si, face) -> str:
    """Shared curvature sentence for ``_hollow_solid`` and the compiler."""
    return _SHELL_CURVATURE_SENTENCE.format(
        name=name,
        thickness_mm=float(thickness_si) * 1000.0,
        radius_mm=float(radius_si) * 1000.0,
        face=face,
    )


def _rounding_selector_label(node) -> str:
    """``{selector}.fillet`` / ``.chamfer`` — the shared unmatched spelling."""
    from kenforma.geometry.rounding_select import rounding_face_id

    params = getattr(node, 'params', None) or {}
    selector = rounding_face_id(params) or params.get('selector')
    kind = getattr(node, 'kind', None) or 'fillet'
    suffix = f'.{kind}' if kind in ('fillet', 'chamfer') else '.fillet'
    if isinstance(selector, str) and selector:
        if selector.endswith('.fillet') or selector.endswith('.chamfer'):
            return selector
        return f'{selector}{suffix}'
    return getattr(node, 'name', None) or 'unnamed'


def _rounding_labels_before_shell(part, shell_node, radius_si=None):
    """Fillet / chamfer labels ahead of ``shell_node``, optionally radius-filtered."""
    if part is None:
        return []
    features = list(getattr(part, '_features', None) or ())
    labels = []
    shell_name = getattr(shell_node, 'name', None) if shell_node is not None else None
    for feature in features:
        if shell_node is not None and (
                feature is shell_node
                or getattr(feature, 'name', None) == shell_name):
            break
        if getattr(feature, 'kind', None) not in ('fillet', 'chamfer'):
            continue
        params = getattr(feature, 'params', None) or {}
        if params.get('radius_end_si') is not None:
            continue
        try:
            radius = float(params.get('radius_si') or 0.0)
        except (TypeError, ValueError):
            continue
        if radius_si is not None and abs(radius - float(radius_si)) > 1e-9:
            continue
        labels.append(_rounding_selector_label(feature))
    return labels


def shell_curvature_face_label(
        registry_id=None, *, node=None, surface_kind=None, owner_name=None,
        part=None, shell_node=None, radius_si=None) -> str:
    """The one face name OCC and the viewport put in the curvature sentence.

    A bound non-rounding registry identifier wins (``Boss.lateral``).
    ``propagate_rounding`` does not name a circle-cap or edge-list
    fillet, so those faces use ``{selector}.fillet`` — the same
    spelling the compiler records. Equal-radius fillets tie-break
    by the lex-smallest label. Everything else is
    ``{surface_kind} of {owner}``.
    """
    ident = str(registry_id) if registry_id else ''
    if ident and not (ident.endswith('.fillet') or ident.endswith('.chamfer')):
        return ident
    labels = _rounding_labels_before_shell(part, shell_node, radius_si)
    if labels:
        return min(labels)
    if node is not None and getattr(node, 'kind', None) in ('fillet', 'chamfer'):
        return _rounding_selector_label(node)
    kind = surface_kind or 'face'
    if owner_name:
        return f'{kind} of {owner_name}'
    return ident or str(kind)


#: **The one place that decides which feature kinds change no geometry.**
#: Fourth of these after ``linear_pattern_extent`` (#302),
#: ``circular_pattern_skips`` (#322) and ``circular_pattern_step`` (#335),
#: and written for the fourth instance of the same failure: *naming and
#: building disagreed about what exists*.
#:
#: ``FeatureEvaluator._apply_feature`` treats every kind in here as
#: unbuilt and raises :class:`FeatureBuildError` rather than skipping.
#: Nothing may name a face for one of them, because there is no face.
#:
#: **The set, not a literal in each place.** The evaluator's stub branch
#: reads this and the propagator reads this, so the two cannot drift.
#: Implementing a kind is one edit here: delete its entry, grow the
#: evaluator (and the GLSL compiler) to match, and naming turns back on.
#:
#: ``mirror`` left this set when the evaluator grew a real reflection.
#: ``loft`` left it when ThruSections started building the solid.
#: ``shell`` left it when MakeThickSolid started hollowing the solid.
#: ``draft`` was never in this set — it arrived already building
#: (``BRepOffsetAPI_DraftAngle`` on a named face set).
#: ``union`` / ``difference`` / ``intersection`` left it when
#: Decision 9 (warn-and-write) was superseded 2026-09-20: those
#: three run ``BRepAlgoAPI_Fuse`` / ``Cut`` / ``Common`` on the
#: operand seed solids. ``smooth_union`` stays — a blended SDF
#: fillet is not a B-rep solid this slice can build, so it refuses.
UNBUILT_FEATURE_KINDS: frozenset[str] = frozenset({
    'smooth_union',
})


#: Public boolean kinds that build a real solid. Shared by the
#: evaluator dispatch and the GLSL compiler so the two cannot
#: drift about which ops produce geometry.
BOOLEAN_BUILD_KINDS: frozenset[str] = frozenset({
    'union', 'difference', 'intersection',
})


def boolean_operand_names(node) -> list[str]:
    """Feature names a public boolean reads as its solid operands.

    ``union`` takes ``params['bodies']`` (two or more). ``difference``
    takes ``base`` then every tool: ``params['tools']`` when present,
    else the one-tool ``params['tool']``. ``intersection`` takes
    ``a`` then ``b``. ``intersect`` (body keep-common) takes every
    name in ``params['bodies']``. Missing keys are omitted rather
    than guessed — the evaluator refuses an incomplete operand list
    instead of inventing a body.
    """
    params = getattr(node, 'params', None) or {}
    kind = getattr(node, 'kind', None)
    if kind in ('union', 'intersect'):
        return [str(name) for name in (params.get('bodies') or []) if name]
    if kind == 'difference':
        names = []
        base = params.get('base')
        if base:
            names.append(str(base))
        extra = params.get('tools')
        if extra:
            names.extend(str(name) for name in extra if name)
        else:
            tool = params.get('tool')
            if tool:
                names.append(str(tool))
        return names
    if kind in ('intersection', 'smooth_union'):
        return [str(name) for name in (params.get('a'), params.get('b'))
                if name]
    return []


#: Principal-plane names ``Part.mirror`` and the evaluator agree on.
_MIRROR_PLANE_KINDS = frozenset({'XY', 'XZ', 'YZ'})


#: A framed plane counts as principal when its unit normal is within
#: this of a world axis (|cross| <= tol), the same 1e-9 the datum
#: constructors use for "on the axis".
_MIRROR_AXIS_TOL = 1e-9

#: World unit normal of each principal plane.
_MIRROR_PLANE_NORMALS = {
    'YZ': (1.0, 0.0, 0.0),
    'XZ': (0.0, 1.0, 0.0),
    'XY': (0.0, 0.0, 1.0),
}


def _mirror_frame_keys(params):
    """``(origin_si, unit_normal)`` from ``plane_origin_si`` /
    ``plane_normal``, or ``None`` when the node has no frame."""
    origin = params.get('plane_origin_si')
    normal = params.get('plane_normal')
    if origin is None or normal is None:
        return None
    try:
        origin = tuple(float(c) for c in origin)
        normal = tuple(float(c) for c in normal)
    except (TypeError, ValueError) as exc:
        raise ValueError(
            f'mirror plane frame {origin!r} / {normal!r} is not '
            f'two 3-vectors') from exc
    length = math.sqrt(sum(c * c for c in normal))
    if len(origin) != 3 or len(normal) != 3 or not length > 1e-15:
        raise ValueError(
            f'mirror plane frame {origin!r} / {normal!r} is not '
            f'two 3-vectors with a non-zero normal')
    return origin, tuple(c / length for c in normal)


def mirror_plane_frame(params) -> tuple[tuple, tuple]:
    """``(origin_si, unit_normal)`` of a mirror feature's plane.

    A plane ``Part.mirror`` stored with a frame (a datum or a face
    plane, at any angle) is returned as stored. Otherwise the
    principal plane from :func:`mirror_plane_spec`. Raises
    ``ValueError`` where that does.
    """
    params = params or {}
    framed = _mirror_frame_keys(params)
    if framed is not None:
        return framed
    kind, offset = mirror_plane_spec(params)
    normal = _MIRROR_PLANE_NORMALS[kind]
    return tuple(offset * c for c in normal), normal


def mirror_plane_spec(params) -> tuple[str, float]:
    """``('XY'|'XZ'|'YZ', offset_si)`` for a mirror feature.

    A framed plane (``plane_origin_si`` / ``plane_normal``) wins: it
    is principal only when its normal lies along a world axis, and
    the offset is then the origin along that axis, whichever way the
    normal points. A tilted frame raises ``ValueError`` — readers
    that only reflect through XY / XZ / YZ must not draw it as the
    XY dummy its ``plane_kind`` carries. Use
    :func:`mirror_plane_frame` for the general plane.

    Otherwise prefers the structured keys ``Part.mirror`` writes
    (``plane_kind``, ``plane_offset_si``). Falls back to reading
    ``XY`` / ``XZ`` / ``YZ`` out of the legacy ``plane`` string so a
    node registered before those keys existed still builds. Offset
    defaults to 0 (the principal plane through the origin).

    Raises ``ValueError`` if the plane is not one of the three
    principal planes — a face used as a plane is not in this slice.
    """
    params = params or {}
    framed = _mirror_frame_keys(params)
    if framed is not None:
        origin, normal = framed
        for name, axis in _MIRROR_PLANE_NORMALS.items():
            along = sum(n * a for n, a in zip(normal, axis))
            if 1.0 - abs(along) <= _MIRROR_AXIS_TOL:
                return name, sum(o * a for o, a in zip(origin, axis))
        raise ValueError(
            f'mirror plane {params.get("plane")!r} is tilted '
            f'(normal {normal!r}), not a principal XY/XZ/YZ plane')
    kind = params.get('plane_kind')
    if kind is not None:
        kind = str(kind).replace('_plane', '').upper()
        if kind in _MIRROR_PLANE_KINDS:
            try:
                offset = float(params.get('plane_offset_si') or 0.0)
            except (TypeError, ValueError):
                offset = 0.0
            return kind, offset

    raw = params.get('plane')
    text = str(raw) if raw is not None else ''
    upper = text.upper()
    for name in ('YZ', 'XZ', 'XY'):
        # YZ before XY so 'YZ_plane' is not read as XY.
        if name in upper:
            try:
                offset = float(params.get('plane_offset_si') or 0.0)
            except (TypeError, ValueError):
                offset = 0.0
            return name, offset
    raise ValueError(
        f'mirror plane {raw!r} is not a principal XY/XZ/YZ plane'
    )


def reflect_point(point, plane_kind: str, offset: float) -> tuple:
    """Reflect a 3-vector through a principal plane.

    ``offset`` is in the same units as ``point``. The plane is the
    named principal plane shifted by ``offset`` along its normal
    (XY along Z, XZ along Y, YZ along X).
    """
    x, y, z = (float(c) for c in point)
    twice = 2.0 * float(offset)
    if plane_kind == 'YZ':
        return (twice - x, y, z)
    if plane_kind == 'XZ':
        return (x, twice - y, z)
    if plane_kind == 'XY':
        return (x, y, twice - z)
    raise ValueError(f'unrecognized mirror plane {plane_kind!r}')


def reflect_vector(vector, plane_kind: str) -> tuple:
    """Reflect a free vector (normal, axis) through a principal plane.

    Direction-only: offset does not enter. The component along the
    plane normal flips sign; the in-plane components stay.
    """
    x, y, z = (float(c) for c in vector)
    if plane_kind == 'YZ':
        return (-x, y, z)
    if plane_kind == 'XZ':
        return (x, -y, z)
    if plane_kind == 'XY':
        return (x, y, -z)
    raise ValueError(f'unrecognized mirror plane {plane_kind!r}')


def _register(kind: str):
    """Decorator to register a propagator for a feature kind."""
    def deco(fn):
        _PROPAGATORS[kind] = fn
        return fn
    return deco


# ── Orchestrator ──────────────────────────────────────────────────────────────

def propagate_all(part: 'Part', *, include_inactive: bool = False) -> FaceRegistry:
    """Build a fresh ``FaceRegistry`` from a Part's feature list.

    This is the entry point called by Part on every state change.
    Walks the feature list in order; for each non-suppressed feature,
    dispatches to the appropriate propagator function. The registry
    is built fresh on each call — no incremental mutation, no
    state to invalidate.

    Features whose ``kind`` has no registered propagator are silently
    skipped with a debug-friendly attribute on the registry
    (``_skipped_kinds``) listing them for diagnostic use.

    The fresh registry carries the ``_part`` back-reference that
    ``NamedFace.edges`` walks to reach the OCC compound. ``Part``
    replaces ``self._face_registry`` with this registry on every
    feature registration and every undo/redo restore, so setting it
    here is what keeps the back-reference alive past the first
    feature — ``Part.__init__`` sets it on the registry it builds, but
    that registry is discarded by the first rebuild.
    """
    reg = FaceRegistry()
    reg._part = part
    skipped: set[str] = set()

    # Stems are the bare name when every name is unique, so the
    # identifiers the propagators build do not change. A later
    # feature with a repeated name gets ``{name}.occ_{k}``.
    assign_face_stems(part)

    if include_inactive:
        # Registration. Suppression and skip do not hide a face from
        # a later fillet, shell, draft, or plane_from_face.
        publishing = None
    else:
        from kenforma.part.active import publishing_feature_nodes
        publishing = {id(node) for node in publishing_feature_nodes(part)}

    for node in part._features:
        # Published faces skip suppressed and skipped features. The
        # rollback bar is not one of those: a rolled-back feature
        # still names its faces. ``include_inactive`` is the
        # registration registry, which sees every feature.
        if publishing is not None and id(node) not in publishing:
            continue

        propagator = _PROPAGATORS.get(node.kind)
        if propagator is None:
            from kenforma.features.registry import get_feature
            spec = get_feature(node.kind)
            if spec is not None:
                propagator = spec.propagate
        if propagator is None:
            skipped.add(node.kind)
            continue

        try:
            propagator(reg, node, part)
        except Exception as exc:
            # A propagator failure shouldn't abort the whole rebuild.
            # Record the offending feature on the registry's diagnostics
            # so the user can investigate, then continue.
            errs = getattr(reg, '_propagation_errors', None)
            if errs is None:
                errs = []
                reg._propagation_errors = errs
            errs.append((node.name, node.kind, str(exc)))

    if skipped:
        reg._skipped_kinds = skipped

    if not include_inactive:
        feats = part._features
        all_active = (
            len(publishing) == len(feats)
            and getattr(part, '_rollback_index', None) is None
        )
        _stamp_propagated_state(reg, part, all_active=all_active)

    return reg


def _stamp_propagated_state(
    reg: FaceRegistry, part: 'Part', *, all_active: bool,
) -> None:
    """Record the feature-list prefix already propagated into ``reg``."""
    from kenforma.part.feature_names import counts_toward_face_stem
    feats = part._features
    n = len(feats)
    reg._propagated_all_active = bool(all_active)
    reg._propagated_count = n
    reg._propagated_list_id = id(feats)
    reg._propagated_first = feats[0] if n else None
    reg._propagated_last = feats[-1] if n else None
    reg._propagated_names = {
        getattr(f, 'name', '') for f in feats if counts_toward_face_stem(f)
    }


def _dispatch_single_node(reg: FaceRegistry, node, part: 'Part') -> None:
    """Run the registered propagator for one ``FeatureNode`` onto ``reg``."""
    propagator = _PROPAGATORS.get(node.kind)
    if propagator is None:
        from kenforma.features.registry import get_feature
        spec = get_feature(node.kind)
        if spec is not None:
            propagator = spec.propagate
    if propagator is None:
        skipped = getattr(reg, '_skipped_kinds', None)
        if skipped is None:
            skipped = set()
            reg._skipped_kinds = skipped
        skipped.add(node.kind)
        return
    try:
        propagator(reg, node, part)
    except Exception as exc:
        errs = getattr(reg, '_propagation_errors', None)
        if errs is None:
            errs = []
            reg._propagation_errors = errs
        errs.append((node.name, node.kind, str(exc)))


def _invalidate_occ_caches(reg: FaceRegistry) -> None:
    """Clear stale OCC compound, match-bundle, and face-edge caches on ``reg``."""
    had_occ = any(
        getattr(reg, attr, None) is not None
        for attr in (
            '_cached_compound',
            '_cached_compound_error',
            '_cached_match_bundle',
            '_cached_given_bundle',
        )
    )
    for attr in (
        '_cached_compound',
        '_cached_compound_error',
        '_cached_match_bundle',
        '_cached_given_bundle',
    ):
        if hasattr(reg, attr):
            setattr(reg, attr, None)
    if had_occ:
        for face in reg.all_faces():
            if getattr(face, '_cached_edges', None) is not None:
                face._cached_edges = None
            if getattr(face, '_cached_matched_occ_faces', None) is not None:
                face._cached_matched_occ_faces = None


def propagate_append(reg: FaceRegistry, node, part: 'Part') -> bool:
    """Incrementally propagate one newly appended ``node`` onto ``reg`` in O(1).

    Returns ``True`` if ``node`` was propagated onto ``reg``, or ``False`` when
    the caller must fall back to a full :func:`propagate_all` rebuild (e.g.
    suppressed/skipped features, rollback bar, or duplicate face-stem name).
    """
    from kenforma.part.feature_names import counts_toward_face_stem

    if reg is None or getattr(node, 'suppressed', False):
        return False
    if getattr(part, '_rollback_index', None) is not None:
        return False
    feats = getattr(part, '_features', None)
    if feats is None:
        return False
    if any(getattr(f, 'suppressed', False) for f in feats):
        return False
    if getattr(node, 'kind', None) in ('union', 'difference', 'intersection'):
        from kenforma.part.active import publishing_feature_nodes
        if len(publishing_feature_nodes(part)) != len(feats):
            return False

    takes_stem = counts_toward_face_stem(node)
    names = getattr(reg, '_propagated_names', None)
    if names is None:
        names = {
            getattr(f, 'name', '')
            for f in feats
            if f is not node and counts_toward_face_stem(f)
        }
        reg._propagated_names = names
    node_name = getattr(node, 'name', '')
    if takes_stem and node_name in names:
        return False

    if getattr(reg, '_part', None) is None:
        reg._part = part
    if takes_stem:
        try:
            node._face_stem = node_name
        except Exception:
            pass
    _dispatch_single_node(reg, node, part)
    if takes_stem:
        names.add(node_name)
    _invalidate_occ_caches(reg)
    return True


def try_propagate_incremental(reg: FaceRegistry, part: 'Part') -> bool:
    """Propagate newly appended ``part._features[k:]`` onto ``reg`` if safe.

    Returns ``True`` on success (updating ``reg`` in place); returns ``False``
    so the caller falls back to full :func:`propagate_all`.
    """
    from kenforma.part.feature_names import counts_toward_face_stem

    if reg is None or getattr(reg, '_part', None) is not part:
        return False
    if getattr(part, '_rollback_index', None) is not None:
        return False
    feats = part._features
    n = len(feats)
    prev_count = getattr(reg, '_propagated_count', None)
    if prev_count is None:
        # Fresh empty registry from Part.__init__ before first feature
        if len(reg) != 0:
            return False
        prev_count = 0
        reg._propagated_all_active = True
        reg._propagated_list_id = id(feats)
        reg._propagated_first = None
        reg._propagated_last = None
        reg._propagated_names = set()
    if not getattr(reg, '_propagated_all_active', False):
        return False
    if prev_count >= n or id(feats) != getattr(reg, '_propagated_list_id', None):
        return False
    if prev_count > 0 and (
        feats[0] is not getattr(reg, '_propagated_first', None)
        or feats[prev_count - 1] is not getattr(reg, '_propagated_last', None)
    ):
        return False
    if any(getattr(f, 'suppressed', False) for f in feats):
        return False

    new_nodes = feats[prev_count:]
    # Pre-check name collisions before mutating reg so a fallback is spotless.
    names = getattr(reg, '_propagated_names', None)
    if names is None:
        return False
    seen_new: set[str] = set()
    has_boolean = False
    for node in new_nodes:
        if getattr(node, 'kind', None) in ('union', 'difference', 'intersection'):
            has_boolean = True
        if counts_toward_face_stem(node):
            nm = getattr(node, 'name', '')
            if nm in names or nm in seen_new:
                return False
            seen_new.add(nm)
    if has_boolean:
        from kenforma.part.active import publishing_feature_nodes
        if len(publishing_feature_nodes(part)) != n:
            return False

    for node in new_nodes:
        if not propagate_append(reg, node, part):
            return False
    reg._propagated_count = n
    reg._propagated_first = feats[0] if n else None
    reg._propagated_last = feats[-1] if n else None
    return True


def clone_unaliased_registry(reg: FaceRegistry) -> FaceRegistry:
    """Shallow-clone ``reg`` without aliases so ``_registration_registry`` stays unaliased."""
    import copy as _copy
    clone = FaceRegistry()
    clone._part = getattr(reg, '_part', None)
    for face in reg.all_faces():
        cf = _copy.copy(face)
        if hasattr(cf, 'alias'):
            cf.alias = None
        if hasattr(cf, '_registry'):
            cf._registry = None
        if hasattr(cf, 'replaced_by') and isinstance(cf.replaced_by, list):
            cf.replaced_by = list(cf.replaced_by)
        clone.add(cf)
    skipped = getattr(reg, '_skipped_kinds', None)
    if skipped:
        clone._skipped_kinds = set(skipped)
    errs = getattr(reg, '_propagation_errors', None)
    if errs:
        clone._propagation_errors = list(errs)
    return clone


# ── Helpers used by multiple propagators ──────────────────────────────────────

def _add(reg: FaceRegistry, identifier: str, created_by: str,
         status: FaceStatus = FaceStatus.ACTIVE) -> NamedFace:
    """Construct and add a NamedFace. Returns the inserted face."""
    return reg.add(NamedFace(
        identifier=identifier,
        status=status,
        created_by=created_by,
    ))


def _resolve_sketch_n_sides(node, part) -> int | None:
    """Look up the sketch referenced by ``node`` and return the number
    of polygon sides forming its boundary, if resolvable.

    Returns:
      - N (positive int) if the sketch's boundary is a single closed
        polygon (either via one ``sk.polyline`` with N vertices, OR via
        N individual ``sk.line(...)`` calls forming a closed chain) ⇒
        N side faces on the extrude
      - None for sketches with circles / ellipses / arcs / multiple
        disjoint chains, in which case the caller emits a single
        ``lateral`` face instead of indexed sides

    Two boundary-construction styles are recognized:

    1. **Single polyline**: ``sk.polyline([A, B, C, D])`` — count from
       the polyline's ``n_points``.
    2. **Line chain**: ``sk.line(A,B); sk.line(B,C); sk.line(C,D);
       sk.line(D,A)`` — count by walking the lines as a graph and
       checking they form a single closed cycle.

    For style 2, the boundary must be a single simple cycle (each
    vertex used by exactly two lines). Mixed sketches (a polyline AND
    individual lines, OR multiple disconnected chains, OR lines that
    branch) fall through to ``None`` and the consolidated ``lateral``
    face. This is intentionally conservative: when the topology is
    ambiguous, the user can either restructure the sketch or alias
    the ``lateral`` face.

    Curve-class entities (circles, ellipses, arcs) on the sketch
    cause an immediate fallback to ``None`` regardless of how lines
    or polylines are structured — D1's spike doesn't yet handle
    mixed straight/curved boundaries.

    The "Commit 3's OCC integration will fix this" follow-up referenced
    in earlier comments still applies: a fully-correct version would
    walk the actual B-rep produced by ``BRepBuilderAPI.Modified()``
    and name faces from there, supporting arbitrary mixed boundaries.
    The line-chain extension here covers the common
    rectangular-extrude case (which is what most real production parts
    use) without that bigger refactor.
    """
    sketch_name = node.params.get('sketch')
    if sketch_name is None or sketch_name == 'unknown':
        return None

    sketch_node = lookup_sketch(part, sketch_name)
    if sketch_node is None or sketch_node.kind != 'sketch':
        return None

    sk = sketch_node.params.get('sketch')
    if sk is None:
        return None

    # ── Reject mixed sketches with curve-class entities ──────────────────
    # Even one circle/ellipse/arc in the boundary means we can't trust
    # this counting approach; fall back to consolidated `lateral`.
    for attr_name in ('_circles', '_ellipses', '_curves',
                      '_conics', '_parabolas'):
        coll = getattr(sk, attr_name, None)
        if coll:    # non-empty dict
            return None

    # ── Path 1: single sk.polyline (legacy spike behaviour) ──────────────
    polylines = getattr(sk, '_polylines', None) or {}
    lines     = getattr(sk, '_lines', None)     or {}

    # Reject mixed polyline + line sketches as ambiguous.
    if polylines and lines:
        return None

    if len(polylines) == 1 and not lines:
        pl = next(iter(polylines.values()))
        n = getattr(pl, 'n_points', None)
        if n is None or n <= 0:
            return None
        return n

    # ── Path 2: closed chain of sk.line entities ─────────────────────────
    # Walk the lines as a graph: each line is an edge between two
    # SketchPoint endpoints. A valid polygon boundary is a single
    # simple cycle — every point used by exactly two lines and the
    # graph connected.
    if lines and not polylines:
        return _count_closed_line_chain(lines)

    return None


def _surface_extrude_n_faces(node, part) -> int | None:
    """Face count for a wire sweep: open N-gons have N-1 sides."""
    n = _resolve_sketch_n_sides(node, part)
    if n is None:
        return None
    sketch_name = (node.params or {}).get('sketch')
    sketch_node = lookup_sketch(part, sketch_name) if sketch_name else None
    sk = None
    if sketch_node is not None:
        sk = (sketch_node.params or {}).get('sketch')
    polylines = getattr(sk, '_polylines', None) or {}
    if len(polylines) == 1:
        pl = next(iter(polylines.values()))
        if not bool(getattr(pl, 'closed', True)):
            return max(1, int(n) - 1)
    return int(n)


def _resolve_annular_profile(node, part) -> tuple[float, float] | None:
    """Return ``(r_outer_si, r_inner_si)`` if ``node``'s sketch is an
    annulus — exactly two concentric circles and nothing else — else
    ``None``.

    An annular profile extrudes to *two* cylindrical faces, not one, so
    the caller emits ``.lateral_outer`` / ``.lateral_inner`` instead of a
    single consolidated ``.lateral``. That 1-to-many gap is what left the
    ring faces on gearbox_flange, turbine_vane and volute_casing
    unbindable (docs/face-binding-status.md §3.4).

    Deliberately narrow. Two circles that are *not* concentric are two
    separate holes or two disjoint discs, where "outer" and "inner" mean
    nothing, so those keep falling through to ``.lateral``. Three or more
    circles are not this split either. Each hole of that profile is
    ``inner_lateral_<i>`` in sketch creation order; the outer wall stays
    the one ``.lateral``.

    Construction geometry is ignored — it is not part of the profile
    boundary — but any real line, polyline, ellipse or curve disqualifies
    the sketch, on the same conservative principle as
    ``_resolve_sketch_n_sides``.
    """
    sketch_name = node.params.get('sketch')
    if sketch_name is None or sketch_name == 'unknown':
        return None

    sketch_node = lookup_sketch(part, sketch_name)
    if sketch_node is None or sketch_node.kind != 'sketch':
        return None

    sk = sketch_node.params.get('sketch')
    if sk is None:
        return None

    # Any non-circle boundary entity disqualifies the profile.
    for attr_name in ('_lines', '_polylines', '_ellipses', '_curves', '_arcs',
                      '_conics', '_parabolas'):
        if getattr(sk, attr_name, None):
            return None

    circles = list((getattr(sk, '_circles', None) or {}).values())
    if len(circles) != 2:
        return None

    try:
        c0, c1 = circles
        centers = [(c.center.x, c.center.y) for c in (c0, c1)]
        radii   = [float(c.radius) for c in (c0, c1)]
    except (AttributeError, TypeError, ValueError):
        return None

    # Concentric within a tolerance far tighter than any real feature
    # spacing, but loose enough for float round-trips through units.
    if (abs(centers[0][0] - centers[1][0]) > _CONCENTRIC_TOL_SI or
            abs(centers[0][1] - centers[1][1]) > _CONCENTRIC_TOL_SI):
        return None

    r_outer, r_inner = max(radii), min(radii)
    if r_inner <= 0.0 or r_outer - r_inner <= _CONCENTRIC_TOL_SI:
        return None   # degenerate or duplicate circles — not an annulus

    return (r_outer, r_inner)


def _profile_holes(node, part) -> list:
    """Holes of ``node``'s sketch, in creation order.

    Construction geometry is not a hole. An invalid sketch (open,
    crossing) has no names to add here; export raises on its own.
    A concentric annulus is not asked: its bore is ``lateral_inner``.
    """
    sketch_name = node.params.get('sketch')
    if sketch_name is None or sketch_name == 'unknown':
        return []
    sketch_node = lookup_sketch(part, sketch_name)
    if sketch_node is None or sketch_node.kind != 'sketch':
        return []
    sk = sketch_node.params.get('sketch')
    if sk is None:
        return []
    from kenforma.export.sketch_loops import classify_sketch_profile
    try:
        faces = classify_sketch_profile(sk, feature=node.name)
    except Exception:
        return []
    holes = [hole for face in faces for hole in face.holes]
    holes.sort(key=lambda hole: (hole.order, hole.label))
    return holes


def _count_closed_line_chain(lines: dict) -> int | None:
    """Count line segments forming a single closed simple cycle.

    Returns the number of lines (== number of polygon sides) if the
    lines form exactly one closed simple polygon, ``None`` otherwise.

    Delegates to ``_walk_closed_line_chain``; this function exists for
    backward-compatibility with callers that only need the count.
    """
    walk = _walk_closed_line_chain(lines)
    return None if walk is None else len(walk)


def _walk_closed_line_chain(lines: dict) -> list | None:
    """Walk a closed line chain and return line names in chain order.

    Returns a list of line names (the keys in ``lines``) in the order
    they appear when walking around the closed polygon starting from
    the first line in ``lines``. The returned list maps directly to
    ``side_0, side_1, ..., side_{N-1}`` face IDs — element N IS the
    line that side_N corresponds to.

    Returns ``None`` if the lines don't form exactly one closed simple
    cycle (open chain, branching vertex, multiple disjoint cycles,
    fewer than 3 lines).

    Implementation: build an adjacency map keyed by ``id(point)`` so
    SketchPoints compare by Python identity (the same point object
    passed to two lines is the same vertex). A simple cycle has every
    vertex incident to exactly two edges; walking from any starting
    edge visits every edge exactly once before returning to the start.

    The deterministic starting point is the first line in ``lines``
    dict-insertion order. The walk direction is determined by which
    of the two endpoints we visit first; we always step away from the
    starting line's ``start`` endpoint. This makes the output
    deterministic for a given sketch source — same source → same
    ``side_N → line_name`` mapping every time.
    """
    if not lines:
        return None

    # Build vertex → list[line_name] adjacency. Identity-keyed.
    adj: dict = {}
    line_endpoints: list = []     # list[(line_name, id(start), id(end))]
    for name, ln in lines.items():
        sid = id(ln.start)
        eid = id(ln.end)
        adj.setdefault(sid, []).append(name)
        adj.setdefault(eid, []).append(name)
        line_endpoints.append((name, sid, eid))

    # Every vertex must have degree exactly 2 (simple polygon).
    if any(len(uses) != 2 for uses in adj.values()):
        return None

    n_lines = len(line_endpoints)
    if n_lines < 3:
        return None    # need at least 3 segments to form a polygon

    # Pick the first line as the start. Walk in the direction of its
    # 'end' endpoint (deterministic given dict ordering of `lines`).
    walk_order: list = [line_endpoints[0][0]]
    visited_lines: set = {line_endpoints[0][0]}
    start_vid = line_endpoints[0][1]
    current_vid = line_endpoints[0][2]   # step away from start

    endpoints_by_name = {name: (sid, eid) for name, sid, eid in line_endpoints}

    # Walk: at each step, find the OTHER line incident to current_vid
    # that we haven't visited yet, and move along it to its other endpoint.
    for _ in range(n_lines - 1):
        incident = adj[current_vid]
        next_line = None
        for ln_name in incident:
            if ln_name not in visited_lines:
                next_line = ln_name
                break
        if next_line is None:
            return None    # dead end before visiting all lines
        sid, eid = endpoints_by_name[next_line]
        current_vid = eid if sid == current_vid else sid
        visited_lines.add(next_line)
        walk_order.append(next_line)

    # After visiting all lines, current_vid must equal the start vertex
    # (closed cycle).
    if current_vid != start_vid:
        return None

    return walk_order


# ── Side-face geometry resolution ─────────────────────────────────────────────
#
# The sketch → world frame used to live here as a private table whose
# origin was hard-coded to (0, 0, 0), so a sketch on an offset plane was
# predicted as though it sat at the world origin. It is now
# kenforma.geometry.sketch_frame, which the drawings binder can share and
# which carries the offset.


def resolve_extrude_side_plane(extrude_node, part, side_index: int) -> dict | None:
    """Predict the world-coord plane geometry of an extrude's side face.

    For a closed-line-chain extrude with N sides, ``side_index`` in
    [0, N) selects which side face's geometry to predict. Returns a
    dict matching the shape returned by ``occ_face_attrs`` for planar
    faces::

        {
            'kind':   'plane',
            'normal': (nx, ny, nz),    # unit, outward
            'point':  (px, py, pz),    # any point on the face
        }

    Returns ``None`` if:
      - ``extrude_node`` is not an extrude (see below)
      - The extrude's sketch isn't a closed line chain (e.g. a
        circle, ellipse, or mixed boundary)
      - ``side_index`` is out of range
      - The sketch is on an unsupported plane (only XY/XZ/YZ supported)
      - The polygon is degenerate (zero area)

    Used by ``kenforma.drawing.binding.expected._extrude_attrs`` to
    bind named ``.side_N`` faces to OCC faces.

    The outward-normal convention: compute the signed area of the
    closed polygon in sketch-local 2D. If positive (CCW winding), the
    outward normal of each side is the line's tangent rotated 90° CW
    in the sketch plane. If negative (CW winding), rotated CCW. Both
    cases lifted into 3D via the sketch frame.

    The representative point is the line's midpoint, lifted to the
    prism's mid-station: half the depth along the sketch normal for
    a one-directional extrude, and the sketch plane itself when
    ``symmetric`` (half the depth is the edge against the far cap).

    **Extrudes only, and it now says so.** The lift above runs along the
    sketch normal, which is where an extrude's material goes and the
    opposite of where a cut's does. Asked about a ``cut_extrude`` this
    used to answer anyway, with a plane on the wrong side of the sketch
    by the cut's full depth — measured 19.05 mm on ``gearbox_flange`` and
    20.00 mm on ``spur_gear``, normals exactly anti-parallel to the
    cavity-bounding face the registry names. Nothing called it that way,
    so nothing was wrong; it was a confident answer waiting outside its
    own contract for the first caller who did.

    A cut's ``.wall_N`` has its own predictor, and it is the one that
    knows the difference: ``expected.py``'s ``_polygon_side_plane`` takes
    the prism direction as an argument and an ``outward`` flag, so it
    sweeps along the cut and turns the normal into the cavity.
    """
    # ── Extrudes only ───────────────────────────────────────────────────
    if getattr(extrude_node, 'kind', None) != 'extrude':
        return None

    # ── Resolve the sketch ──────────────────────────────────────────────
    sketch_name = extrude_node.params.get('sketch')
    if sketch_name is None or sketch_name == 'unknown':
        return None
    sketch_node = lookup_sketch(part, sketch_name)
    if sketch_node is None or sketch_node.kind != 'sketch':
        return None
    sk = sketch_node.params.get('sketch')
    if sk is None:
        return None

    lines = getattr(sk, '_lines', None) or {}
    polylines = getattr(sk, '_polylines', None) or {}
    if not lines or polylines:
        return None    # only line-chain sketches are supported
    # Reject curve-class entities — same gate as _resolve_sketch_n_sides.
    for attr_name in ('_circles', '_ellipses', '_curves',
                      '_conics', '_parabolas'):
        if getattr(sk, attr_name, None):
            return None

    # ── Get the chain in walk order ─────────────────────────────────────
    walk = _walk_closed_line_chain(lines)
    if walk is None:
        return None
    if not (0 <= side_index < len(walk)):
        return None

    # ── Resolve the sketch frame (world-coord axes) ─────────────────────
    frame = sketch_frame_for_node(sketch_node)
    if frame is None:
        return None
    # The rest of this function works in millimetres, so the frame's SI
    # origin is converted once, here at the boundary.
    origin = tuple(c * 1000.0 for c in frame.origin)
    ax_x, ax_y, normal = frame.ax_x, frame.ax_y, frame.normal

    # ── Extract the polygon in sketch-local 2D, in walk order ───────────
    # For each line N in walk order, we need its endpoints (sketch
    # x/y in SI metres → mm). The walker starts at the first line's
    # 'start' endpoint, so the polygon's walk goes:
    # line[0].start → line[0].end → line[1].(start or end) → ...
    # We need to reconstruct that traversal to get vertices in order.
    polygon_2d: list = []   # list of (sx_mm, sy_mm) in walk order
    first_line = lines[walk[0]]
    polygon_2d.append((first_line.start._x_si * 1000.0,
                       first_line.start._y_si * 1000.0))
    # current_pt_id tracks which endpoint of the next line is the
    # 'incoming' (shared with the previous line).
    current_pt_id = id(first_line.end)
    polygon_2d.append((first_line.end._x_si * 1000.0,
                       first_line.end._y_si * 1000.0))

    for ln_name in walk[1:]:
        ln = lines[ln_name]
        # Step to whichever of ln's endpoints is NOT current_pt_id.
        if id(ln.start) == current_pt_id:
            next_pt = ln.end
        else:
            next_pt = ln.start
        polygon_2d.append((next_pt._x_si * 1000.0,
                           next_pt._y_si * 1000.0))
        current_pt_id = id(next_pt)

    # polygon_2d now has N+1 points (closed: last == first), so it has
    # N+1 entries and N line segments.

    # ── Compute signed area for winding-order determination ─────────────
    # Shoelace formula. Positive = CCW.
    signed_area = 0.0
    for i in range(len(polygon_2d) - 1):
        x0, y0 = polygon_2d[i]
        x1, y1 = polygon_2d[i + 1]
        signed_area += (x0 * y1 - x1 * y0)
    signed_area *= 0.5
    if abs(signed_area) < 1e-9:
        return None    # degenerate polygon

    ccw = signed_area > 0

    # ── Geometry for the requested side ─────────────────────────────────
    # Line N goes from polygon_2d[N] to polygon_2d[N+1].
    sx0, sy0 = polygon_2d[side_index]
    sx1, sy1 = polygon_2d[side_index + 1]
    # Midpoint in sketch-local 2D.
    mid_sx = 0.5 * (sx0 + sx1)
    mid_sy = 0.5 * (sy0 + sy1)
    # Line tangent vector (sketch 2D).
    tx = sx1 - sx0
    ty = sy1 - sy0
    # Outward normal in sketch 2D: rotate tangent 90° CW for CCW
    # winding, 90° CCW for CW winding. CW rotation: (tx, ty) → (ty, -tx).
    # CCW rotation: (tx, ty) → (-ty, tx).
    if ccw:
        nx_2d, ny_2d = (ty, -tx)
    else:
        nx_2d, ny_2d = (-ty, tx)
    # Normalize.
    import math
    mag = math.sqrt(nx_2d * nx_2d + ny_2d * ny_2d)
    if mag < 1e-9:
        return None    # zero-length line; shouldn't happen on a valid polygon
    nx_2d /= mag
    ny_2d /= mag

    # ── Lift sketch-2D to world 3D via the sketch frame ─────────────────
    # World point = origin + sx * ax_x + sy * ax_y + extrude_z * normal
    depth_mm = (extrude_node.params.get('depth_si') or 0.0) * 1000.0
    # Symmetric: the sketch plane is the mid-station. Half the depth
    # is the edge where the side meets the far cap, and a fillet or
    # chamfer of that cap moves the face's box off the point.
    params = extrude_node.params or {}
    pair = two_sided_depths_si(params)
    if pair is not None:
        d1, d2 = pair
        sign = -1.0 if str(params.get('direction', '')).startswith('-') else 1.0
        station = 0.5 * (sign * d1 - sign * d2) * 1000.0
    elif params.get('symmetric'):
        station = 0.0
    else:
        station = 0.5 * depth_mm

    def lift_pt(sx, sy, depth_along_normal):
        return (
            origin[0] + sx * ax_x[0] + sy * ax_y[0] + depth_along_normal * normal[0],
            origin[1] + sx * ax_x[1] + sy * ax_y[1] + depth_along_normal * normal[1],
            origin[2] + sx * ax_x[2] + sy * ax_y[2] + depth_along_normal * normal[2],
        )

    def lift_vec(vx_2d, vy_2d):
        # No extrude component; pure in-plane vector.
        return (
            vx_2d * ax_x[0] + vy_2d * ax_y[0],
            vx_2d * ax_x[1] + vy_2d * ax_y[1],
            vx_2d * ax_x[2] + vy_2d * ax_y[2],
        )

    point_world = lift_pt(mid_sx, mid_sy, station)
    normal_world = lift_vec(nx_2d, ny_2d)

    return {
        'kind':   'plane',
        'normal': normal_world,
        'point':  point_world,
    }


# ── Primitive feature propagators ─────────────────────────────────────────────

def propagate_sketch(reg, node, part):
    """Sketches don't produce faces. No-op."""
    pass


def propagate_sketch_3d(reg, node, part):
    """A 3D sketch is a sweep path, not a solid. No-op."""
    pass


def propagate_derived_sketch(reg, node, part):
    """A live-linked profile, not a solid. Rebuild re-copies. No-op."""
    pass


def propagate_extrude(reg, node, part):
    """Extrude creates: top, bottom, and one of

      * ``side_<i>``                        — polyline / closed line chain
      * ``lateral_outer`` + ``lateral_inner`` — annular profile (two
        concentric circles), which really does produce two cylinders
      * ``lateral``                         — any other curved profile
      * ``inner_lateral_<i>``               — each hole that is not that
        concentric bore, in sketch creation order

    A cap that a neighbour welds over — material on both sides of a
    coplanar, contained interface — is then retired to INTERIOR. See
    :func:`_mark_fused_extrude_caps_interior`. A start-cap buried in
    a revolved solid is the same mark with a different host; see
    :func:`_mark_extrude_cap_buried_in_revolve`.
    """
    _add(reg, f'{_stem(node)}.top',    node.name)
    _add(reg, f'{_stem(node)}.bottom', node.name)

    n_sides = _resolve_sketch_n_sides(node, part)
    if n_sides is not None:
        for i in range(n_sides):
            _add(reg, f'{_stem(node)}.side_{i}', node.name)
    elif _resolve_annular_profile(node, part) is not None:
        _add(reg, f'{_stem(node)}.lateral_outer', node.name)
        _add(reg, f'{_stem(node)}.lateral_inner', node.name)
    else:
        _add(reg, f'{_stem(node)}.lateral', node.name)

    # A concentric ring already names its bore ``lateral_inner``.
    # Every other hole is ``inner_lateral_<i>`` in creation order,
    # so an off-centre ring and a plate with several holes have a
    # name for each inner wall.
    if _resolve_annular_profile(node, part) is None:
        for index, _hole in enumerate(_profile_holes(node, part)):
            _add(reg, f'{_stem(node)}.inner_lateral_{index}', node.name)

    _mark_fused_extrude_caps_interior(reg, node, part)
    _mark_extrude_cap_buried_in_revolve(reg, node, part)


def _revolve_profile_points(node, part):
    """The revolve's profile as ``[(r, z), ...]`` in SI, or ``None``.

    ``None`` for anything this cannot read as a single closed polyline
    of at least three points — a profile drawn from lines, circles or
    curves, a sketch that was never resolved, or a node whose ``sketch``
    param is the ``'unknown'`` placeholder.

    Split out of :func:`_revolve_segments` so the role-naming below can
    read the same points without a second copy of the lookup; the two
    disagreeing about which profile a revolve has would be this file's
    recurring defect in miniature.
    """
    sketch_name = node.params.get('sketch')
    if sketch_name is None or sketch_name == 'unknown':
        return None
    sketch_node = lookup_sketch(part, sketch_name)
    if sketch_node is None or getattr(sketch_node, 'kind', None) != 'sketch':
        return None
    sk = sketch_node.params.get('sketch')
    if sk is None:
        return None

    polylines = list((getattr(sk, '_polylines', None) or {}).values())
    others = sum(len(getattr(sk, a, None) or {})
                 for a in ('_lines', '_circles', '_ellipses', '_curves',
                            '_conics', '_parabolas'))
    if len(polylines) != 1 or others:
        return None            # not a single-polyline profile

    points = (getattr(polylines[0], 'points_si', None)
              or getattr(polylines[0], '_points_si', None))
    if not points or len(points) < 3:
        return None
    return list(points)


#: Endpoint gap (SI metres, = 0.1 µm) within which two entities of a
#: line-and-arc revolve profile meet. An arc's ends are derived from its
#: centre and angles, so they never share identity with the line points
#: they touch; they are joined by position instead.
_CHAIN_JOIN_TOL_SI = 1e-7


def _revolve_chain(node, part):
    """A revolve profile of lines and arcs as walk-ordered segments.

    Returns a list of dicts, one per sketch entity in the closed chain,
    each ``{'kind': 'line' | 'arc', 'p0': (x, y), 'p1': (x, y)}`` in
    sketch-local SI metres, walked so ``p1`` of one is ``p0`` of the
    next; an arc also carries ``'center'``, ``'radius'``,
    ``'start_angle'`` and ``'sweep_angle'`` as authored. ``None`` unless
    the sketch holds only ``sk.line`` and ``sk.arc`` entities, at least
    one arc, joined end to end into exactly one closed loop.

    The walk starts at the first line in authoring order (the first arc
    when there are no lines) and steps away from its ``start``, the same
    rule :func:`_walk_closed_line_chain` uses, so the numbering is fixed
    for a given sketch source.
    """
    sketch_name = node.params.get('sketch')
    if sketch_name is None or sketch_name == 'unknown':
        return None
    sketch_node = lookup_sketch(part, sketch_name)
    if sketch_node is None or getattr(sketch_node, 'kind', None) != 'sketch':
        return None
    sk = sketch_node.params.get('sketch')
    if sk is None:
        return None
    lines = getattr(sk, '_lines', None) or {}
    arcs = getattr(sk, '_arcs', None) or {}
    if not arcs:
        return None
    if any(getattr(sk, a, None) for a in ('_polylines', '_circles',
                                           '_ellipses', '_curves',
                                           '_conics', '_parabolas')):
        return None

    def _xy(pt):
        return (float(pt._x_si), float(pt._y_si))

    entities = []
    for ln in lines.values():
        entities.append({'kind': 'line', 'ends': (_xy(ln.start), _xy(ln.end))})
    for arc in arcs.values():
        entities.append({
            'kind': 'arc',
            'ends': (_xy(arc.start), _xy(arc.end)),
            'center': _xy(arc.center),
            'radius': float(arc._radius_si),
            'start_angle': float(arc._start_rad),
            'sweep_angle': float(arc._sweep_rad),
        })
    if len(entities) < 2:
        return None

    def _same(a, b):
        return math.dist(a, b) <= _CHAIN_JOIN_TOL_SI

    # Every endpoint must meet exactly one other entity's endpoint.
    for i, ent in enumerate(entities):
        for end in ent['ends']:
            touching = sum(1 for j, other in enumerate(entities) if j != i
                           for o in other['ends'] if _same(end, o))
            if touching != 1:
                return None

    used = [False] * len(entities)
    first = entities[0]
    used[0] = True
    chain = [(first, first['ends'][0], first['ends'][1])]
    current = first['ends'][1]
    while len(chain) < len(entities):
        step = None
        for j, other in enumerate(entities):
            if used[j]:
                continue
            if _same(other['ends'][0], current):
                step = (j, other['ends'][0], other['ends'][1])
            elif _same(other['ends'][1], current):
                step = (j, other['ends'][1], other['ends'][0])
            if step is not None:
                break
        if step is None:
            return None        # more than one loop
        j, p0, p1 = step
        used[j] = True
        chain.append((entities[j], p0, p1))
        current = p1
    if not _same(current, chain[0][1]):
        return None

    out = []
    for ent, p0, p1 in chain:
        seg = {'kind': ent['kind'], 'p0': p0, 'p1': p1}
        if ent['kind'] == 'arc':
            for key in ('center', 'radius', 'start_angle', 'sweep_angle'):
                seg[key] = ent[key]
        out.append(seg)
    return out


def _chain_radius_extent(seg) -> tuple:
    """``(max_r, min_r)`` from the revolve axis (sketch x = 0) on a segment.

    An arc includes an interior extreme of ``|cx + r cos θ|`` when that
    angle sits inside the sweep, so a bulge can out-rank its own
    endpoints. The pair is the same ``(max, min)`` key a polyline
    revolve uses for the deprecated ``.lateral`` alias: where several
    segments reach the outer radius, the one that *stays* there wins.
    """
    xs = [abs(seg['p0'][0]), abs(seg['p1'][0])]
    if seg['kind'] == 'arc':
        cx = seg['center'][0]
        rad = seg['radius']
        a0 = seg['start_angle']
        sweep = seg['sweep_angle']
        lo, hi = min(a0, a0 + sweep), max(a0, a0 + sweep)
        for extreme in (0.0, math.pi):
            k = math.ceil((lo - extreme) / (2.0 * math.pi))
            if extreme + 2.0 * math.pi * k <= hi:
                xs.append(abs(cx + rad * math.cos(extreme)))
    return max(xs), min(xs)


def _chain_max_radius(seg) -> float:
    """Largest distance from the revolve axis (sketch x = 0) on a segment."""
    return _chain_radius_extent(seg)[0]


def _revolve_segments(node, part):
    """Face-producing segments of a revolve's profile, in walk order.

    Returns a list of ``(segment_index, max_radius)``, or ``None`` when
    the profile is neither a single closed polyline nor a closed chain
    of sketch lines and arcs (``_revolve_chain``) this can read. An
    arc's ``max_radius`` includes an extreme interior to its sweep.

    A closed profile of N points has N segments, but not all of them
    sweep a face:

      * a segment lying **on the axis** (both endpoints at radius 0)
        sweeps nothing at all — it is the return leg of the profile;
      * a **zero-length** segment (two identical consecutive points)
        sweeps nothing either.

    Everything else sweeps exactly one face — a cylinder, cone, plane or
    torus depending on its slope. That model agrees with OCC exactly on
    every shipped part: nozzle's 132-point profile has two zero-length
    segments and builds **130** faces; turbopump_impeller's 60-point
    profile has none and builds **60**; coffee_mug's 4-point profile has
    one axis segment and builds 3.
    """
    points = _revolve_profile_points(node, part)
    if points is None:
        chain = _revolve_chain(node, part)
        if chain is None:
            return None
        segments = []
        for i, seg in enumerate(chain):
            (x0, y0), (x1, y1) = seg['p0'], seg['p1']
            if seg['kind'] == 'line':
                if abs(x0) <= _REVOLVE_TOL_SI and abs(x1) <= _REVOLVE_TOL_SI:
                    continue       # on the axis: sweeps nothing
                if math.dist((x0, y0), (x1, y1)) <= _REVOLVE_TOL_SI:
                    continue       # zero length: sweeps nothing
            segments.append((i, _chain_max_radius(seg)))
        return segments or None

    n = len(points)
    segments = []
    for i in range(n):
        (r0, z0) = points[i][0], points[i][1]
        (r1, z1) = points[(i + 1) % n][0], points[(i + 1) % n][1]
        if abs(r0) <= _REVOLVE_TOL_SI and abs(r1) <= _REVOLVE_TOL_SI:
            continue           # on the axis: sweeps nothing
        if (abs(r1 - r0) <= _REVOLVE_TOL_SI and
                abs(z1 - z0) <= _REVOLVE_TOL_SI):
            continue           # zero length: sweeps nothing
        segments.append((i, max(abs(r0), abs(r1))))
    return segments or None


#: Radius / length below which a revolve profile segment is degenerate
#: (SI metres, = 1 nm).
_REVOLVE_TOL_SI = 1e-9


#: Fraction of the smaller gland dimension within which a profile
#: segment counts as spanning the groove's width or its depth. AS568
#: glands are never square — Parker's table makes the groove wider than
#: the o-ring's cross-section and shallower than it — so 1% is far
#: inside the gap between the two, and a profile that *is* square is
#: refused (see :func:`_groove_roles`) rather than guessed at.
_GROOVE_SIDE_TOL_FRACTION = 0.01


def _groove_roles(node, part):
    """``{lateral position: role}`` for an o-ring gland, else ``None``.

    The roles are ``groove_floor``, ``groove_flank_0`` and
    ``groove_flank_1``, spelled as `docs/decisions.md`'s role-names
    entry spells a standards helper's role (``bore`` /
    ``groove_floor`` / ``raised_face_top``). The prefix is not
    decoration: a cut sweep already emits a bare ``.floor``
    (`propagate_cut_sweep`), and ``wall_<i>`` is already a polygonal
    cut's numbered side, so the two obvious short spellings were both
    taken.

    An o-ring groove is a four-sided trough: a **floor** at the bottom
    of the cut, two **flanks**, and a mouth where it opens onto the
    sealing surface. `Part.oring_groove` and `Part.oring_groove_radial`
    both draw it as the same rectangle in ``(r, z)`` —
    ``[(r_inner, z_top), (r_outer, z_top), (r_outer, z_bot),
    (r_inner, z_bot)]`` — so which of the four `lateral_<i>` names is
    the floor depends entirely on which way the cut goes, and that is
    the thing a user should not have to work out.

    **The mouth gets no role name.** It is the segment lying *in* the
    sealing surface, which OpenCASCADE fuses into that surface: the
    trough has three faces on the solid, not four. `propagate_revolve`
    names four either way — that is a separate, older gap — but adding a
    friendlier name for the one face that is provably not there would be
    #302's defect in a nicer wrapper. Three roles for four laterals is
    the honest count.

    **Recognition** is by the params the helpers stamp, because neither
    emits a node kind of its own — `oring_groove` calls `cut_revolve`,
    so `node.kind` is a plain ``'revolve'``. Both stamp
    ``groove_depth_si`` and ``groove_width_si``; the axial helper alone
    stamps ``groove_bore_dia_si`` and the radial one alone
    ``groove_gland_type``, and it is those two that say which way the
    cut goes.

    ``oring_seal_type`` is deliberately **not** what decides. The axial
    helper accepts ``seal_type='static_radial'`` and still cuts the
    axial profile (it warns, and `part/_oring.py` says v1 renders only
    the axial gland) — so a recogniser reading that string would put the
    floor on a flank for anyone who passed it. Roles follow the geometry
    that was built.
    """
    params = getattr(node, 'params', None) or {}
    width, depth = params.get('groove_width_si'), params.get('groove_depth_si')
    if width is None or depth is None:
        return None
    gland = params.get('groove_gland_type')
    if gland is None:
        if params.get('groove_bore_dia_si') is None:
            return None
        opening = 'axial'
    elif gland in ('male', 'female'):
        opening = gland
    else:
        return None                     # a gland type this cannot place

    try:
        width, depth = float(width), float(depth)
    except (TypeError, ValueError):
        return None
    if not (width > 0 and depth > 0):
        return None

    points = _revolve_profile_points(node, part)
    segments = _revolve_segments(node, part)
    if points is None or segments is None:
        return None
    if len(points) != 4 or len(segments) != 4:
        return None                     # not the rectangle the helpers draw

    import math
    tol = max(_REVOLVE_TOL_SI, _GROOVE_SIDE_TOL_FRACTION * min(width, depth))

    flanks, spans = [], []
    for position, (index, _radius) in enumerate(segments):
        start, end = points[index], points[(index + 1) % 4]
        r0, z0 = float(start[0]), float(start[1])
        r1, z1 = float(end[0]),   float(end[1])
        length = math.hypot(r1 - r0, z1 - z0)
        mid = ((r0 + r1) / 2.0, (z0 + z1) / 2.0)
        if abs(length - width) <= tol:
            spans.append((position, mid))   # the floor and the mouth
        elif abs(length - depth) <= tol:
            flanks.append((position, mid))
        else:
            return None
    if len(flanks) != 2 or len(spans) != 2:
        return None     # square, or otherwise not a gland this can read

    # The floor is the width-spanning side furthest from the sealing
    # surface, and which side that is, is what `opening` records: the
    # axial helper always cuts -Z from the face, the male gland inward
    # from the shaft OD, the female outward from the bore ID.
    if opening == 'axial':
        floor = min(spans, key=lambda s: s[1][1])       # deepest in z
    elif opening == 'male':
        floor = min(spans, key=lambda s: s[1][0])       # smallest radius
    else:
        floor = max(spans, key=lambda s: s[1][0])       # largest radius

    # The two side faces are separated along exactly one coordinate —
    # radius for an axial gland, z for a radial one — so order them
    # along whichever that is, ascending. `groove_flank_0` is therefore
    # the inner side of a face seal and the lower side of a radial one,
    # without the caller needing to know which kind they have.
    #
    # `flank`, not `wall`: `wall_<i>` is already a polygonal cut's
    # numbered side and `wall_inner` / `wall_outer` an annular cut's,
    # and `test_side_plane_implementations_agree` collects every
    # `.wall_<i>` on the shipped examples and hands it to the polygon
    # side-plane helper. Spelling these `wall_0` / `wall_1` put a
    # revolve's faces through a predictor written for extrusions, and
    # failed eight times.
    axis = 0 if (abs(flanks[0][1][0] - flanks[1][1][0])
                 >= abs(flanks[0][1][1] - flanks[1][1][1])) else 1
    flank_0, flank_1 = sorted(flanks, key=lambda f: f[1][axis])

    return {floor[0]: 'groove_floor',
            flank_0[0]: 'groove_flank_0',
            flank_1[0]: 'groove_flank_1'}


def _flange_roles(node, part):
    """``{lateral position: role}`` for a B16.5 flange body, else ``None``.

    The one role this emits is ``raised_face_top``, spelled as
    `docs/decisions.md`'s role-names entry spells a standards helper's
    role (``bore`` / ``groove_floor`` / ``raised_face_top``). The
    prefix is not decoration: a revolve already emits ``.lateral`` for
    the outermost segment, and a bare ``.top`` is an extrude's cap, so
    the two obvious short spellings were both taken.

    ``Part.flange`` draws the body as one closed polyline in ``(r, z)``
    and hands it to ``revolve``, so the gasket-side annulus is just
    another ``lateral_<i>`` in walk order. On an RF flange that is
    ``lateral_6``; on an RTJ it is also ``lateral_6``; on a flat-face
    flange there is no raised face at all. That is a lookup table a
    user should not have to keep to dimension a raised face.

    **Recognition** is by ``flange_face_type``, which only the helper
    stamps. ``RF`` and ``RTJ`` both have a raised portion whose top is
    the highest constant-z segment of the profile; ``FF`` has none, so
    this returns ``None`` rather than minting a friendlier name for
    the disc front. Roles follow the geometry that was built.

    The hub-back annulus can share the raised-face radius — Class 150
    NPS 4 has hub OD = RF OD — so radius alone cannot pick the face.
    Highest z can: the hub sits below the disc, the raised face sits
    above it.
    """
    params = getattr(node, 'params', None) or {}
    face_type = params.get('flange_face_type')
    if face_type not in ('RF', 'RTJ'):
        return None

    points = _revolve_profile_points(node, part)
    segments = _revolve_segments(node, part)
    if points is None or segments is None:
        return None

    max_z = max(float(p[1]) for p in points)
    for position, (index, _radius) in enumerate(segments):
        start, end = points[index], points[(index + 1) % len(points)]
        z0, z1 = float(start[1]), float(end[1])
        if abs(z1 - z0) > _REVOLVE_TOL_SI:
            continue
        if abs(z0 - max_z) <= _REVOLVE_TOL_SI:
            return {position: 'raised_face_top'}
    return None


def _bolt_roles(node, part):
    """``{lateral position: role}`` for a ``thread_bolt`` revolve, else ``None``.

    The helper builds two revolves — a head and a shaft — and stamps
    ``fastener_role`` on each. Recognition is by that stamp, not by
    guessing at a stepped cylinder. ``thread_spec`` is deliberately
    not what decides: SAE ports stamp that too, for STEP.

    **What the names are.** D1's original table promised
    ``head_top`` / ``head_side`` / ``shank_lateral`` /
    ``thread_lateral`` / ``tip``. The ``_lateral`` suffix was dropped
    the same way #467 dropped it from D1's ``bore_lateral`` /
    ``counterbore_lateral`` — a role sits *alongside* ``.lateral_<i>``,
    so repeating the geometric word is noise. ``runout`` is newly
    coined: D1 had no name for the taper the helper draws between
    shank and thread. The shaft's z=0 disc (and the head's matching
    underhead) get no role — after the fuse the disc is interior, and
    a friendlier name for a face that is not on the solid would be
    #302's defect in a nicer wrapper. The sharp shoulder left when
    ``runout=False`` is likewise unnamed; D1 did not name it and it
    is not the runout.

    Roles follow the geometry that was built. A fully-threaded bolt
    has no shank cylinder, so it gets no ``shank``. A bolt with
    ``runout=False`` has no taper, so it gets no ``runout``. A flat
    tip (``tip_chamfer=False``) is still ``tip`` — D1 did not
    distinguish the chamfer from the end disc.
    """
    params = getattr(node, 'params', None) or {}
    kind = params.get('fastener_role')
    if kind not in ('head', 'shaft'):
        return None

    points = _revolve_profile_points(node, part)
    segments = _revolve_segments(node, part)
    if points is None or segments is None:
        return None

    if kind == 'head':
        return _bolt_head_roles(points, segments)
    return _bolt_shaft_roles(params, points, segments)


def _bolt_head_roles(points, segments):
    """Head roles: ``head_top`` on the highest-z plane, ``head_side``
    on the one sloped (or vertical) segment.

    Hex / socket / button heads are a cylinder plus two discs; a
    flat (countersunk) head is a cone plus two discs. Both have
    exactly one non-constant-z segment. Anything else is refused
    rather than guessed at — the helper does not draw it.
    """
    n = len(points)
    sloped, planes = [], []
    for position, (index, _radius) in enumerate(segments):
        start, end = points[index], points[(index + 1) % n]
        z0, z1 = float(start[1]), float(end[1])
        if abs(z1 - z0) > _REVOLVE_TOL_SI:
            sloped.append(position)
        else:
            planes.append((position, (z0 + z1) / 2.0))
    if len(sloped) != 1 or not planes:
        return None
    top = max(planes, key=lambda item: item[1])
    return {sloped[0]: 'head_side', top[0]: 'head_top'}


def _bolt_shaft_roles(params, points, segments):
    """Shaft roles from the stamped major / minor diameters.

    The helper draws one closed polyline whose face-producing
    segments change with shank / runout / tip. Classification is
    against ``thread_major_si`` / ``thread_minor_si`` (the same
    values the helper used to draw the profile), not against a
    guessed step. A segment that matches none of the four roles
    stays unnamed — the z=0 junction disc and the no-runout
    shoulder are the two the helper actually draws.
    """
    try:
        major_r = float(params['thread_major_si']) / 2.0
        minor_r = float(params['thread_minor_si']) / 2.0
    except (KeyError, TypeError, ValueError):
        return None
    if not (major_r > 0 and minor_r > 0 and major_r > minor_r):
        return None

    # 1% of major radius is far inside the major-to-minor step
    # (M8: 0.04 mm vs 0.68 mm) and far above profile round-trip
    # noise. Same fraction ``_groove_roles`` uses on a gland.
    tol = max(_REVOLVE_TOL_SI, 0.01 * major_r)
    n = len(points)
    roles = {}
    for position, (index, _radius) in enumerate(segments):
        start, end = points[index], points[(index + 1) % n]
        r0, r1 = abs(float(start[0])), abs(float(end[0]))
        z0, z1 = float(start[1]), float(end[1])
        r_lo, r_hi = min(r0, r1), max(r0, r1)
        dz = abs(z1 - z0)
        constant_r = abs(r1 - r0) <= tol

        if constant_r and abs(r0 - major_r) <= tol and dz > tol:
            roles[position] = 'shank'
        elif constant_r and abs(r0 - minor_r) <= tol and dz > tol:
            roles[position] = 'thread'
        elif (abs(r_hi - major_r) <= tol and abs(r_lo - minor_r) <= tol
              and (r_hi - r_lo) > tol and dz > tol):
            roles[position] = 'runout'
        elif r_lo <= tol and abs(r_hi - minor_r) <= tol:
            roles[position] = 'tip'
    return roles or None


def propagate_revolve(reg, node, part):
    """Revolve creates one lateral face per face-producing profile
    segment — ``lateral_0`` … ``lateral_{M-1}`` in walk order — plus
    start_cap and end_cap if the angle is less than 360°.

    A revolve used to emit a single ``.lateral`` however many surfaces
    it swept, which is the 1-to-many problem the annular
    ``.lateral_outer`` / ``.lateral_inner`` split settled for circles.
    On the nozzle it was one name against 130 OCC faces, so no drawing
    could dimension any particular one of them.

    ``.lateral`` is still emitted, as the name of the **outermost**
    segment — the largest-radius one, which is the face a user calling
    something "the lateral" means. It is deprecated: it duplicates one
    of the indexed names and goes away next release.

    Profiles this cannot read — anything but a single closed polyline
    or a closed chain of sketch lines and arcs — keep the single
    ``.lateral`` they always had.
    """
    segments = _revolve_segments(node, part)
    if segments is None:
        _add(reg, f'{_stem(node)}.lateral', node.name)
    else:
        # Dense 0..M-1 over the segments that actually sweep a face, so
        # the count matches the solid's face count exactly and there are
        # no gaps. The index therefore counts face-producing segments,
        # not raw polyline points: nozzle's two zero-length segments are
        # skipped, so its last name is lateral_129 for a 132-point
        # profile.
        for position, (_index, _radius) in enumerate(segments):
            _add(reg, f'{_stem(node)}.lateral_{position}', node.name)
        # Deprecated duplicate of the widest segment's face.
        _add(reg, f'{_stem(node)}.lateral', node.name)

        # Role names for the standards helpers, added **alongside** the
        # indexed names and never in place of them: `lateral_2` keeps
        # working, and `FaceGroove.groove_floor` now works too. O-ring
        # glands (`_groove_roles`), B16.5 flange bodies
        # (`_flange_roles`) and `thread_bolt` head/shaft
        # (`_bolt_roles`) are the revolves whose segments the tree
        # can identify.
        roles = {}
        roles.update(_groove_roles(node, part) or {})
        roles.update(_flange_roles(node, part) or {})
        roles.update(_bolt_roles(node, part) or {})
        for position, role in roles.items():
            _add(reg, f'{_stem(node)}.{role}', node.name)

    # Partial sweep → meridian caps. ``Part.revolve`` writes
    # ``angle_rad``; fixture nodes used ``angle_rad_si``. Reading
    # only the fixture key left every real sector unnamed.
    if revolve_is_partial(node.params or {}):
        _add(reg, f'{_stem(node)}.start_cap', node.name)
        _add(reg, f'{_stem(node)}.end_cap',   node.name)


def propagate_sweep(reg, node, part):
    """Sweep creates: top, bottom, lateral.

    A cap that meets the cap of an adjacent sweep is then retired to
    INTERIOR — see :func:`_mark_fused_caps_interior`.
    """
    _add(reg, f'{_stem(node)}.top',     node.name)
    _add(reg, f'{_stem(node)}.bottom',  node.name)
    _add(reg, f'{_stem(node)}.lateral', node.name)

    _mark_fused_caps_interior(reg, node, part)


def propagate_import_iges(reg, node, part):
    """Imported IGES faces. S1 identifiers; XCAF names are aliases."""
    from kenforma.geometry.iges_import import propagate_iges_faces
    propagate_iges_faces(reg, node, part)


def propagate_import_step(reg, node, part):
    """Imported faces, named by surface kind and an exact geometric sort.

    ``Housing.plane_0`` … ``plane_{n-1}``, ``Housing.cylinder_0`` …
    Within each kind the order is ``(area, cx, cy, cz)`` bit-exact,
    never ``TopExp_Explorer`` order. A later fillet, chamfer, cut,
    or shell of a named imported face keeps these names on remnant
    faces by surface identity; it does not re-sort. A later
    Difference that names the import as an operand (15a) takes
    ``propagate_difference``'s unreadable-operand early return —
    the import has no prism, so nothing is retired (the same
    contract as revolve, draft, and thin). A shell opening is
    marked REMOVED. See
    ``docs/phase-s1-step-import-outline.md`` §2.
    """
    from kenforma.geometry.step_import import propagate_import_faces
    propagate_import_faces(reg, node, part)


def propagate_loft(reg, node, part):
    """Loft creates: start, end, and one of

      * ``side_<i>``  — every section is a polygon with the same
        vertex count, so ThruSections emits that many ruled laterals
      * ``lateral``   — a circle, an ellipse, mixed counts, or a
        profile this cannot read as a single closed polygon

    ``.start`` / ``.end`` are the first and last section, not
    world-Z top/bottom: a loft's sections can sit on any planes the
    builder can place. A later fusion-interior pass (the sweep /
    extrude cap rule) is not in this slice — a loft welded onto an
    existing cap keeps both names until that rule is taught the
    new kind.
    """
    _add(reg, f'{_stem(node)}.start', node.name)
    _add(reg, f'{_stem(node)}.end', node.name)

    n_sides = _loft_n_sides(node, part)
    if n_sides is not None:
        for i in range(n_sides):
            _add(reg, f'{_stem(node)}.side_{i}', node.name)
    else:
        _add(reg, f'{_stem(node)}.lateral', node.name)


def propagate_boundary(reg, node, part):
    """Boundary boss names start, end, and laterals like a loft.

    Direction-1 profiles are the sections. Matching polygons emit
    ``side_<i>``; a circle, ellipse, or mixed count emits ``lateral``.
    """
    _add(reg, f'{_stem(node)}.start', node.name)
    _add(reg, f'{_stem(node)}.end', node.name)

    n_sides = _boundary_n_sides(node, part)
    if n_sides is not None:
        for i in range(n_sides):
            _add(reg, f'{_stem(node)}.side_{i}', node.name)
    else:
        _add(reg, f'{_stem(node)}.lateral', node.name)


def propagate_thread(reg, node, part):
    """A modelled thread creates no names, and retires none.

    The helical cut or fuse replaces the cylinder locally. Host
    faces keep their names where they survive. Registered so the
    kind reads as handled rather than unknown.
    """
    return None


def _surface_revolve_n_faces(node, part) -> int | None:
    """Face count for a wire revolve: on-axis segments mint no name."""
    from kenforma.part.surfaces import count_surface_revolve_faces

    sketch_name = (node.params or {}).get('sketch')
    sketch_node = lookup_sketch(part, sketch_name) if sketch_name else None
    sk = None
    if sketch_node is not None:
        sk = (sketch_node.params or {}).get('sketch')
    params = node.params or {}
    return count_surface_revolve_faces(
        sk,
        params.get('axis_dir') or (0.0, 0.0, 1.0),
        params.get('axis_point') or (0.0, 0.0, 0.0),
    )


def _loft_n_sides(node, part) -> int | None:
    """Shared side count if every loft section is the same polygon.

    Returns ``None`` when any section is unreadable as a polygon
    (circle, ellipse, mixed) or the sections disagree — ThruSections
    then does not emit one lateral per vertex, and naming a
    ``side_<i>`` that is not on the solid would be the defect this
    file exists to stop.
    """
    params = getattr(node, 'params', None) or {}
    if params.get('guides'):
        return None
    names = params.get('sketches') or []
    if len(names) < 2:
        return None
    counts = []
    for sketch_name in names:
        fake = type('_LoftSection', (), {'params': {'sketch': sketch_name}})()
        n = _resolve_sketch_n_sides(fake, part)
        if n is None:
            return None
        counts.append(n)
    if len(set(counts)) != 1:
        return None
    return counts[0]


def _boundary_n_sides(node, part) -> int | None:
    """Shared side count if every direction-1 profile is the same polygon."""
    params = getattr(node, 'params', None) or {}
    names = params.get('dir1') or []
    if len(names) < 2:
        return None
    counts = []
    for sketch_name in names:
        fake = type('_BoundarySection', (), {'params': {'sketch': sketch_name}})()
        n = _resolve_sketch_n_sides(fake, part)
        if n is None:
            return None
        counts.append(n)
    if len(set(counts)) != 1:
        return None
    return counts[0]


#: Two cap planes closer than this (SI metres, = 1 nm) are the same
#: plane, and two radii closer than this are the same radius. Far below
#: any real feature size, far above unit round-trip noise.
_FUSION_TOL_SI = 1e-9


def _sweep_span(node):
    """``(z_start, z_end, r_start, r_end, hollow)`` for a sweep node.

    Returns ``None`` when the node does not carry the full set — a sweep
    built by a path this rule has not been taught to read, in which case
    the caller leaves its caps alone.
    """
    p = getattr(node, 'params', None) or {}
    try:
        z0 = float(p['z_offset'])
        length = float(p['length_si'])
        r0 = float(p['r_start'])
        r1 = float(p['r_end'])
    except (KeyError, TypeError, ValueError):
        return None
    return (z0, z0 + length, r0, r1, bool(p.get('hollow', False)))


def _mark_fused_caps_interior(reg, node, part) -> None:
    """Retire caps that two stacked sweeps weld together.

    Where one sweep ends exactly where the next begins, with the same
    radius, the two touching caps stop being faces of the solid: the
    fuse welds them into the interior. The propagators name what each
    feature would create *in isolation*, so both caps were left ACTIVE
    and the drawings binder had two names it could never resolve —
    docs/face-binding-status.md section 4, "Interior faces of fused
    features".

    On pipe_reducer that is four faces: LargeStub.top with
    TaperBody.bottom at z=25.4 mm, and TaperBody.top with
    SmallStub.bottom at z=114.3 mm.

    Deliberately narrow, and sound rather than complete: it fires only
    when the feature tree *proves* the two caps coincide — same plane to
    within a nanometre, same radius, both solid sweeps on the same axis.
    Anything it cannot prove keeps its ACTIVE status, which is the
    behaviour that shipped. A false INTERIOR would retire a face that is
    really on the boundary, and a drawing that dimensions it would stop
    resolving; a missed one only leaves today's known gap in place.

    Hollow sweeps (bores) are skipped on both sides: a bore's caps are
    not welded to anything, they are ends of a tool, and whether they
    survive depends on whether the tool overhangs the material. That
    answer lives in ``expected._hollow_sweep_cap_in_air`` — a cap
    that starts before the host stack (``FullBore.bottom``) is
    ``nonexistent``, not INTERIOR.
    """
    this = _sweep_span(node)
    if this is None or this[4]:          # unreadable, or hollow
        return
    z_lo, z_hi, r_lo, r_hi, _ = this

    for other in part._features:
        if other is node or getattr(other, 'suppressed', False):
            continue
        if getattr(other, 'kind', None) != 'sweep':
            continue
        that = _sweep_span(other)
        if that is None or that[4]:
            continue
        o_lo, o_hi, o_r_lo, o_r_hi, _ = that

        # This sweep's top meets the other's bottom.
        if (abs(z_hi - o_lo) <= _FUSION_TOL_SI and
                abs(r_hi - o_r_lo) <= _FUSION_TOL_SI):
            _retire(reg, f'{_stem(node)}.top', other.name)
            _retire(reg, f'{_stem(other)}.bottom', node.name)

        # This sweep's bottom meets the other's top.
        if (abs(z_lo - o_hi) <= _FUSION_TOL_SI and
                abs(r_lo - o_r_hi) <= _FUSION_TOL_SI):
            _retire(reg, f'{_stem(node)}.bottom', other.name)
            _retire(reg, f'{_stem(other)}.top', node.name)


def _retire(reg, identifier: str, by_feature: str) -> None:
    """Move a face to INTERIOR if it is present and still ACTIVE.

    The face stays in the registry — the inspector lists it with its
    status, and a user who references it gets "welded inside a union"
    rather than "no such face". Only its ACTIVE-ness goes.
    """
    face = reg.get(identifier)
    if face is not None and face.status == FaceStatus.ACTIVE:
        reg.transition(identifier, FaceStatus.INTERIOR, by_feature)


#: Unit-vector alignment for "the same UV frame" and "anti-parallel
#: outward normals". Far tighter than any authored lean, far looser
#: than a nanometre length tolerance used as a dot product by accident.
_FUSION_ALIGN = 1e-6


def _mark_fused_extrude_caps_interior(reg, node, part) -> None:
    """Retire an extrude cap that a neighbour welds into the interior.

    The sweep rule above covers stacked frusta on world +Z. This is
    the extrude sibling: two one-directional extrudes whose caps
    share a plane, whose outward normals oppose (material on both
    sides of the interface), and whose profiles nest so the smaller
    cap is proven gone.

    That is the remaining phantom class after the through-cut probe
    closed (#468, #475): ``turbine_vane``'s eighteen ``Vane1.bottom``
    names, each claiming ``Disk.top`` at score 0.000 and losing it.
    Material sits on both sides of the disk-top plane, so a through-
    cut probe cannot see the gap. The honest mark is INTERIOR at
    fusion, not ``nonexistent`` in the binder
    (``docs/face-binding-status.md`` §3.7 item 2;
    ``docs/fusion-interior-2026-09-13.md``).

    Only the **contained** cap is retired. The host cap stays
    ACTIVE — a vane covers a patch of the disk, not the disk. Equal
    profiles retire both, the way the sweep rule does. A larger
    child sitting on a smaller host (a bolt head on a shank) keeps
    the child's cap: that is the washer face, and it is on the
    boundary.

    Same-side coplanar starts — two prisms leaving the same plane
    in the same direction — are a merge, not a weld. Their outward
    normals agree, and this rule refuses them. A false INTERIOR
    there would retire a face that is still on the underside of the
    union.

    Sound rather than complete, like the sweep rule and the
    consumed-side rule. Anything this cannot prove — a symmetric
    or ``up_to`` extrude, a profile it cannot read, frames that do
    not share UV, a child edge that crosses a concave host notch —
    keeps the ACTIVE status that shipped. A false INTERIOR retires
    a face a drawing can dimension; a missed one only leaves
    today's known gap. A non-convex host is readable: even-odd
    inclusion plus a proper-crossing test, the same even-odd the
    revolve-host rule already uses on a meridian.

    Cuts are not visited. ``HingeBore.bottom`` and the SAE port
    floors are cut floors; this function never sees them.
    """
    this_caps = _extrude_cap_records(node, part)
    if this_caps is None:
        return

    for other in part._features:
        if other is node or getattr(other, 'suppressed', False):
            continue
        if getattr(other, 'kind', None) != 'extrude':
            continue
        that_caps = _extrude_cap_records(other, part)
        if that_caps is None:
            continue
        if not _frames_share_uv(this_caps['frame'], that_caps['frame']):
            continue

        for this_suffix, this_cap in this_caps['caps']:
            for that_suffix, that_cap in that_caps['caps']:
                if abs(this_cap['pos'] - that_cap['pos']) > _FUSION_TOL_SI:
                    continue
                if (sum(a * b for a, b in zip(this_cap['outward'],
                                              that_cap['outward']))
                        > -1.0 + _FUSION_ALIGN):
                    continue          # same-side: a merge, not a weld
                if _profile_contained(this_cap['profile'],
                                      that_cap['profile']):
                    _retire(reg, f'{_stem(node)}.{this_suffix}', other.name)
                if _profile_contained(that_cap['profile'],
                                      this_cap['profile']):
                    _retire(reg, f'{_stem(other)}.{that_suffix}', node.name)


def _mark_extrude_cap_buried_in_revolve(reg, node, part) -> None:
    """Retire an extrude cap that sits inside a revolved solid.

    ``_mark_fused_extrude_caps_interior`` only sees another extrude.
    The remaining plane-phantoms after that slice include start-caps
    buried in a revolve: ``coffee_mug`` ``Handle.bottom`` (YZ slab
    started inside ``MugBody``) and ``starfighter_fuselage``
    ``RootPad.bottom`` (seed + three circular clones, and again on
    the assembly hull). Material sits on both sides of the cap
    plane, so a through-cut probe cannot see the gap. The honest
    mark is INTERIOR at fusion, not ``nonexistent`` in the binder
    (``docs/fusion-interior-2026-09-13.md``, next slice).

    Proof, from the feature tree: lift an over-approximation of the
    cap into the cap plane and ask whether every sample's
    ``(radius, axis-station)`` lies inside the revolved profile.
    That is #468's profile-at-station idea, turned from an axial
    span under a hole into a plane cut under a cap. The child is
    over-approximated; the host is used as itself. A miss keeps
    ACTIVE.

    Only the buried cap is retired. The revolve's own faces stay
    ACTIVE — a pad covers a patch of the hull, not the hull.
    ``cut_revolve`` (``hollow``) is not a host. Symmetric / ``up_to``
    extrudes are refused by :func:`_extrude_cap_records`. Cuts are
    not visited.

    A cap that only *partly* overlaps the revolve — ``Canopy``'s
    blister, a vane standing off a hub — is refused. Those faces
    still have a boundary piece a drawing can dimension.
    """
    this_caps = _extrude_cap_records(node, part)
    if this_caps is None:
        return
    profile = this_caps['caps'][0][1]['profile']
    frame = this_caps['frame']

    for other in part._features:
        if other is node or getattr(other, 'suppressed', False):
            continue
        if getattr(other, 'kind', None) != 'revolve':
            continue
        if (other.params or {}).get('hollow'):
            continue
        axis = _revolve_axis_si(other)
        if axis is None:
            continue
        axis_point, axis_dir = axis
        ring = _revolve_meridian_si(other, part, axis_point, axis_dir)
        if ring is None:
            continue
        for suffix, _cap in this_caps['caps']:
            if _cap_inside_revolve(node, suffix, profile, frame,
                                   axis_point, axis_dir, ring):
                _retire(reg, f'{_stem(node)}.{suffix}', other.name)


def _revolve_axis_si(node):
    """``(axis_point, axis_unit)`` in SI metres, or ``None``."""
    axis_point = (node.params or {}).get('axis_point')
    axis_dir = (node.params or {}).get('axis_dir')
    if axis_point is None or axis_dir is None:
        return None
    try:
        point = tuple(float(axis_point[i]) for i in range(3))
        raw = tuple(float(axis_dir[i]) for i in range(3))
    except (TypeError, ValueError, IndexError):
        return None
    length = math.sqrt(sum(c * c for c in raw))
    if length < 1e-12:
        return None
    return point, tuple(c / length for c in raw)


def _revolve_meridian_si(node, part, axis_point, axis):
    """Revolved profile as ``[(radius, along-axis), ...]`` in SI.

    Points are lifted through the sketch frame and resolved against
    the revolve's own axis, so this does not assume the
    XZ-plane-about-Z arrangement every shipped revolve happens to
    use. ``None`` when the profile or frame cannot be read.
    """
    points = _revolve_profile_points(node, part)
    if not points:
        return None
    sketch_node = lookup_sketch(part, (node.params or {}).get('sketch'))
    frame = sketch_frame_for_node(sketch_node)
    if frame is None:
        return None
    ring = []
    for pt in points:
        try:
            sx, sy = float(pt[0]), float(pt[1])
        except (TypeError, ValueError, IndexError):
            return None
        world = _lift_sketch(frame, sx, sy, 0.0)
        ring.append(_world_to_rt(world, axis_point, axis))
    return ring if len(ring) >= 3 else None


def _lift_sketch(frame, u, v, w):
    """World point of sketch ``(u, v)`` plus ``w`` along the normal."""
    return (
        frame.origin[0] + u * frame.ax_x[0] + v * frame.ax_y[0]
        + w * frame.normal[0],
        frame.origin[1] + u * frame.ax_x[1] + v * frame.ax_y[1]
        + w * frame.normal[1],
        frame.origin[2] + u * frame.ax_x[2] + v * frame.ax_y[2]
        + w * frame.normal[2],
    )


def _world_to_rt(world, axis_point, axis):
    """Cylindrical ``(radius, along-axis)`` about ``axis``."""
    offset = tuple(w - a for w, a in zip(world, axis_point))
    along = sum(o * a for o, a in zip(offset, axis))
    radial = tuple(o - along * a for o, a in zip(offset, axis))
    return (math.sqrt(sum(c * c for c in radial)), along)


def two_sided_depths_si(params):
    """``(depth_1, depth_2)`` in SI metres, or ``None`` if not two-sided.

    ``Part.extrude(depth_1=, depth_2=)`` stores the two throws on the
    node. Either side may be omitted (treated as 0). A one-directional
    ``depth=`` extrude has neither key.
    """
    params = params or {}
    d1 = params.get('depth_1_si')
    d2 = params.get('depth_2_si')
    if d1 is None and d2 is None:
        return None
    return float(d1 or 0.0), float(d2 or 0.0)


def extrude_face_shift_mm(params, normal, sign, depth_mm):
    """OCC face translation (mm) and prism length for ``MakePrism``.

    Two-sided ``[−d2, +d1]``: shift the profile back by ``d2`` and
    sweep ``d1+d2``. Symmetric: shift back by half. One-sided: no shift.
    """
    nx, ny, nz = normal
    pair = two_sided_depths_si(params)
    if pair is not None:
        d2_mm = pair[1] * 1000.0
        return (
            (-nx * d2_mm * sign, -ny * d2_mm * sign, -nz * d2_mm * sign),
            (pair[0] + pair[1]) * 1000.0,
        )
    if (params or {}).get('symmetric'):
        half = 0.5 * float(depth_mm) * sign
        return ((-nx * half, -ny * half, -nz * half), float(depth_mm))
    return ((0.0, 0.0, 0.0), float(depth_mm))


def _extrude_signed_ends_si(params, depth):
    """Sketch-normal offsets of the two prism ends, SI metres.

    One-sided: ``(0, signed_depth)``. Two-sided: ``(−sign·d2, +sign·d1)``
    so the solid is ``[−d2, +d1]`` along the extrusion direction.
    """
    params = params or {}
    sign = -1.0 if str(params.get('direction', '')).startswith('-') else 1.0
    pair = two_sided_depths_si(params)
    if pair is not None:
        d1, d2 = pair
        return -sign * d2, sign * d1
    return 0.0, sign * float(depth)


def _extrude_cap_offset_si(node, suffix: str) -> float:
    """Sketch-normal offset of a cap: 0 at the sketch, signed depth at top.

    A two-sided extrude puts ``.bottom`` at ``−sign·d2`` and ``.top``
    at ``+sign·d1``.
    """
    params = node.params or {}
    depth = float(params['depth_si'])
    w0, w1 = _extrude_signed_ends_si(params, depth)
    return w0 if suffix == 'bottom' else w1


def _cap_inside_revolve(node, suffix, profile, frame,
                        axis_point, axis, ring) -> bool:
    """True when every over-approximating sample sits in ``ring``."""
    samples = _cap_profile_samples_uv(profile)
    if not samples:
        return False
    w = _extrude_cap_offset_si(node, suffix)
    return all(
        _point_in_meridian(*_world_to_rt(
            _lift_sketch(frame, u, v, w), axis_point, axis), ring)
        for u, v in samples
    )


def _cap_profile_samples_uv(profile):
    """Over-approximating sketch-UV samples of a cap profile.

    A polygon contributes its vertices, edge midpoints and centroid.
    A disc or ellipse contributes its circumcircle (centre plus
    sixteen boundary points) — the same over-approximation
    ``_as_disc`` uses for extrude-on-extrude containment. ``()``
    when the profile cannot be sampled; the caller then refuses.
    """
    if profile is None:
        return ()
    kind = profile[0]
    if kind == 'polygon':
        verts = profile[1]
        if len(verts) < 3:
            return ()
        samples = list(verts)
        n = len(verts)
        for i in range(n):
            x0, y0 = verts[i]
            x1, y1 = verts[(i + 1) % n]
            samples.append(((x0 + x1) / 2.0, (y0 + y1) / 2.0))
        samples.append((sum(p[0] for p in verts) / n,
                        sum(p[1] for p in verts) / n))
        return tuple(samples)
    disc = _as_disc(profile)
    if disc is None:
        return ()
    cx, cy, cr = disc
    samples = [(cx, cy)]
    for k in range(16):
        ang = 2.0 * math.pi * k / 16.0
        samples.append((cx + cr * math.cos(ang), cy + cr * math.sin(ang)))
    return tuple(samples)


def _point_in_meridian(radius, station, ring) -> bool:
    """Even-odd inclusion in a revolved profile; the boundary is inside.

    Equality is contained: a cap flush with the outer wall is still
    consumed by the union. A nanometre of slack absorbs unit
    round-trip; a micrometre overhang still fails.
    """
    n = len(ring)
    if n < 3:
        return False
    # On a vertex or edge: inside. Checked first so a sample that
    # lands on a vertical wall is not lost to a degenerate crossing.
    for i in range(n):
        r0, t0 = ring[i]
        if (abs(radius - r0) <= _FUSION_TOL_SI
                and abs(station - t0) <= _FUSION_TOL_SI):
            return True
        r1, t1 = ring[(i + 1) % n]
        dr, dt = r1 - r0, t1 - t0
        length2 = dr * dr + dt * dt
        if length2 <= 0.0:
            continue
        u = ((radius - r0) * dr + (station - t0) * dt) / length2
        if 0.0 <= u <= 1.0:
            pr, pt = r0 + u * dr, t0 + u * dt
            if math.hypot(radius - pr, station - pt) <= _FUSION_TOL_SI:
                return True
    inside = False
    for i in range(n):
        r0, t0 = ring[i]
        r1, t1 = ring[(i + 1) % n]
        if (t0 > station) == (t1 > station):
            continue
        if abs(t1 - t0) <= _FUSION_TOL_SI:
            continue
        r_cross = r0 + (station - t0) * (r1 - r0) / (t1 - t0)
        if r_cross >= radius - _FUSION_TOL_SI:
            inside = not inside
    return inside


def _extrude_cap_records(node, part):
    """Cap stations and profiles for a one-directional extrude, or ``None``.

    ``{'frame': SketchPlaneFrame, 'caps': [(suffix, record), ...]}``
    where each record is ``{'pos', 'outward', 'profile'}``. ``None``
    for a symmetric / ``up_to`` extrude, a sketch this cannot place,
    or a profile none of the readers below recognise — the caller
    leaves those caps alone.
    """
    from kenforma.geometry.sketch_frame import sketch_frame_for_node

    params = getattr(node, 'params', None) or {}
    if params.get('symmetric') or params.get('up_to') is not None:
        return None
    sketch_node = lookup_sketch(part, params.get('sketch'))
    frame = sketch_frame_for_node(sketch_node)
    if frame is None:
        return None
    try:
        depth = float(params['depth_si'])
    except (KeyError, TypeError, ValueError):
        return None
    if depth <= 0.0:
        return None

    w0, w1 = _extrude_signed_ends_si(params, depth)
    base = sum(o * n for o, n in zip(frame.origin, frame.normal))
    sign = -1.0 if str(params.get('direction', '')).startswith('-') else 1.0
    extrude_dir = tuple(sign * c for c in frame.normal)
    profile = _extrude_cap_profile(node, part)
    if profile is None:
        return None

    bottom = {
        'pos':     base + w0,
        'outward': tuple(-c for c in extrude_dir),
        'profile': profile,
    }
    top = {
        'pos':     base + w1,
        'outward': extrude_dir,
        'profile': profile,
    }
    return {'frame': frame, 'caps': [('bottom', bottom), ('top', top)]}


def _frames_share_uv(a, b) -> bool:
    """True when two sketch frames use the same UV axes.

    Profiles are compared in sketch coordinates. A rotation between
    the frames would make those coordinates incomparable, and this
    refuses rather than guessing at a transform. Offset planes of the
    same kind (XY at z = 0 against XY at z = disk thickness) share
    UV and pass.
    """
    if a is None or b is None:
        return False
    return (abs(sum(x * y for x, y in zip(a.ax_x, b.ax_x)) - 1.0)
            <= _FUSION_ALIGN
            and abs(sum(x * y for x, y in zip(a.ax_y, b.ax_y)) - 1.0)
            <= _FUSION_ALIGN)


def _extrude_cap_profile(node, part):
    """A tagged sketch-plane profile, or ``None`` if unreadable.

    Tags:

    * ``('disc', cx, cy, r)`` — one circle
    * ``('annulus', cx, cy, r_out, r_in)`` — two concentric circles
    * ``('ellipse', cx, cy, a)`` — one ellipse; ``a`` is the
      semi-major, an over-approximation used as a circumradius
    * ``('polygon', ((x, y), ...))`` — a closed polyline or line chain
    """
    ring = _annular_ring(node, part)
    if ring is not None:
        return ('annulus',) + ring
    disc = _circular_cut_disc(node, part)
    if disc is not None:
        return ('disc',) + disc
    ellipse = _lone_ellipse(node, part)
    if ellipse is not None:
        return ('ellipse',) + ellipse
    points = _outline_points(node, part)
    if points and len(points) >= 3:
        ring_pts = tuple((float(p[0]), float(p[1])) for p in points)
        return ('polygon', ring_pts)
    return None


def _annular_ring(node, part):
    """``(cx, cy, r_out, r_in)`` for an annular sketch, or ``None``."""
    radii = _resolve_annular_profile(node, part)
    if radii is None:
        return None
    sketch_node = lookup_sketch(part, (node.params or {}).get('sketch'))
    sk = (sketch_node.params or {}).get('sketch') if sketch_node else None
    circles = list((getattr(sk, '_circles', None) or {}).values()) if sk else []
    if len(circles) != 2:
        return None
    try:
        cx = float(circles[0].center.x)
        cy = float(circles[0].center.y)
    except (AttributeError, TypeError, ValueError):
        return None
    r_out, r_in = radii
    return (cx, cy, r_out, r_in)


def _lone_ellipse(node, part):
    """``(cx, cy, semi_major)`` for a single-ellipse sketch, or ``None``.

    The circumcircle (centre + semi-major) over-approximates the
    ellipse. Containment of that disc in the host is a sufficient
    proof the ellipse itself is contained; a miss only keeps ACTIVE.
    """
    sketch_name = (node.params or {}).get('sketch')
    if sketch_name is None or sketch_name == 'unknown':
        return None
    sketch_node = lookup_sketch(part, sketch_name)
    if sketch_node is None or getattr(sketch_node, 'kind', None) != 'sketch':
        return None
    sk = (sketch_node.params or {}).get('sketch')
    if sk is None:
        return None
    for attr in ('_lines', '_polylines', '_circles', '_curves', '_arcs',
                 '_conics', '_parabolas'):
        if getattr(sk, attr, None):
            return None
    ellipses = list((getattr(sk, '_ellipses', None) or {}).values())
    if len(ellipses) != 1:
        return None
    try:
        ell = ellipses[0]
        return (float(ell.center.x), float(ell.center.y),
                float(ell.semi_major))
    except (AttributeError, TypeError, ValueError):
        return None


def _profile_contained(child, host) -> bool:
    """True when ``child`` is proven to lie inside ``host``.

    The child is over-approximated (an ellipse becomes its
    circumcircle) and the host is used as itself, never grown. A
    ``True`` therefore means the real child is inside the real host.
    ``False`` is "not proven", not "proved outside".

    A polygon host may be concave. The convex half-plane test is
    kept as a fast path; a concave host uses even-odd inclusion
    (boundary counts as inside) and refuses a child edge that
    properly crosses a host edge — that is the notch the convex
    reader would not claim.
    """
    if child is None or host is None:
        return False
    child_disc = _as_disc(child)
    if host[0] == 'disc':
        if child_disc is None:
            return False
        return _disc_in_disc(child_disc, host[1], host[2], host[3])
    if host[0] == 'annulus':
        if child[0] == 'annulus':
            return _ring_in_ring(child, host)
        if child_disc is None:
            if child[0] == 'polygon':
                return _polygon_in_annulus(child[1], host)
            return False
        return _disc_in_annulus(child_disc, host)
    if host[0] == 'polygon':
        if child[0] == 'polygon':
            return _polygon_in_polygon(child[1], host[1])
        if child_disc is None:
            return False
        return _disc_in_polygon(child_disc, host[1])
    return False


def _as_disc(profile):
    """Circumdisc of ``profile``, or ``None`` when that would under-approximate.

    A polygon's circumdisc is not computed: the tightest circle we
    could emit without the actual vertices would be a guess, and a
    too-small guess would be an under-approximation — the unsafe
    direction for a child.
    """
    kind = profile[0]
    if kind == 'disc':
        return profile[1], profile[2], profile[3]
    if kind == 'ellipse':
        return profile[1], profile[2], profile[3]
    if kind == 'annulus':
        return profile[1], profile[2], profile[3]   # outer
    return None


def _disc_in_disc(child, hx, hy, hr) -> bool:
    cx, cy, cr = child
    # Equality is contained: two discs of the same radius on the
    # same centre weld both caps away. ``_CONSUMED_MARGIN_SI`` would
    # reject that (r ≰ r − 1 µm) and leave a known interface sitting
    # ACTIVE. A nanometre of slack absorbs unit round-trip; a real
    # overhang of a micrometre still fails.
    return (math.hypot(cx - hx, cy - hy) + cr
            <= hr + _FUSION_TOL_SI)


def _disc_in_annulus(child, host) -> bool:
    cx, cy, cr = child
    hx, hy, r_out, r_in = host[1], host[2], host[3], host[4]
    d = math.hypot(cx - hx, cy - hy)
    return (d + cr <= r_out + _FUSION_TOL_SI
            and d - cr >= r_in + _CONSUMED_MARGIN_SI)


def _ring_in_ring(child, host) -> bool:
    _, cx, cy, c_out, c_in = child
    _, hx, hy, h_out, h_in = host
    d = math.hypot(cx - hx, cy - hy)
    return (d + c_out <= h_out + _FUSION_TOL_SI
            and c_in - d >= h_in + _CONSUMED_MARGIN_SI)


def _polygon_in_annulus(points, host) -> bool:
    hx, hy, r_out, r_in = host[1], host[2], host[3], host[4]
    for x, y in points:
        d = math.hypot(x - hx, y - hy)
        if not (r_in + _CONSUMED_MARGIN_SI <= d
                <= r_out + _FUSION_TOL_SI):
            return False
    n = len(points)
    for i in range(n):
        if not _segment_clears_disc(points[i], points[(i + 1) % n],
                                    hx, hy, r_in + _CONSUMED_MARGIN_SI):
            return False
    return True


def _segment_clears_disc(p0, p1, cx, cy, radius) -> bool:
    """True when the segment stays outside a disc of ``radius``."""
    x0, y0 = p0[0] - cx, p0[1] - cy
    dx, dy = p1[0] - p0[0], p1[1] - p0[1]
    length2 = dx * dx + dy * dy
    if length2 <= 0.0:
        return math.hypot(x0, y0) >= radius
    t = max(0.0, min(1.0, -(x0 * dx + y0 * dy) / length2))
    return math.hypot(x0 + t * dx, y0 + t * dy) >= radius


def _polygon_is_convex(points) -> bool:
    n = len(points)
    if n < 3:
        return False
    sign = 0
    for i in range(n):
        x0, y0 = points[i]
        x1, y1 = points[(i + 1) % n]
        x2, y2 = points[(i + 2) % n]
        cross = (x1 - x0) * (y2 - y1) - (y1 - y0) * (x2 - x1)
        if abs(cross) <= 1e-16:
            continue
        this = 1 if cross > 0.0 else -1
        if sign and this != sign:
            return False
        sign = this
    return sign != 0


def _polygon_in_convex(child, host) -> bool:
    return all(_point_in_convex(x, y, host, _FUSION_TOL_SI)
               for x, y in child)


def _disc_in_convex(disc, host) -> bool:
    cx, cy, cr = disc
    return _point_in_convex(cx, cy, host, cr)


def _polygon_in_polygon(child, host) -> bool:
    """True when ``child`` is proven to lie inside ``host``.

    Convex hosts keep the half-plane reader. A concave host is
    even-odd (boundary inside) plus no proper edge crossing: a
    child that threads a notch has a vertex outside or an edge
    that leaves. Equality is contained — two equal polygons weld.
    """
    if len(child) < 3 or len(host) < 3:
        return False
    if _polygon_is_convex(host):
        return _polygon_in_convex(child, host)
    if not all(_point_on_or_in_ring(x, y, host) for x, y in child):
        return False
    n_c, n_h = len(child), len(host)
    for i in range(n_c):
        a0, a1 = child[i], child[(i + 1) % n_c]
        for j in range(n_h):
            if _segments_properly_cross(a0, a1, host[j], host[(j + 1) % n_h]):
                return False
    return True


def _disc_in_polygon(disc, host) -> bool:
    """Circumdisc inside a (possibly concave) host polygon.

    Centre even-odd inside, and every host edge stays at least
    ``radius`` away. For a simple polygon that is the disc, not
    an under-approximation of it. Convex hosts keep the half-plane
    reader so a tangent equality still matches ``_disc_in_convex``.
    """
    if _polygon_is_convex(host):
        return _disc_in_convex(disc, host)
    cx, cy, cr = disc
    if not _point_on_or_in_ring(cx, cy, host):
        return False
    n = len(host)
    for i in range(n):
        if _dist_point_segment(cx, cy, host[i], host[(i + 1) % n]) + _FUSION_TOL_SI < cr:
            return False
    return True


def _point_on_or_in_ring(x, y, ring) -> bool:
    """Even-odd inclusion; the boundary is inside.

    Same test as :func:`_point_in_meridian`, in the sketch plane
    rather than ``(radius, station)``. A nanometre of slack absorbs
    unit round-trip; a micrometre overhang still fails.
    """
    n = len(ring)
    if n < 3:
        return False
    for i in range(n):
        x0, y0 = ring[i]
        if (abs(x - x0) <= _FUSION_TOL_SI
                and abs(y - y0) <= _FUSION_TOL_SI):
            return True
        x1, y1 = ring[(i + 1) % n]
        dx, dy = x1 - x0, y1 - y0
        length2 = dx * dx + dy * dy
        if length2 <= 0.0:
            continue
        u = ((x - x0) * dx + (y - y0) * dy) / length2
        if 0.0 <= u <= 1.0:
            px, py = x0 + u * dx, y0 + u * dy
            if math.hypot(x - px, y - py) <= _FUSION_TOL_SI:
                return True
    inside = False
    for i in range(n):
        x0, y0 = ring[i]
        x1, y1 = ring[(i + 1) % n]
        if (y0 > y) == (y1 > y):
            continue
        if abs(y1 - y0) <= _FUSION_TOL_SI:
            continue
        x_cross = x0 + (y - y0) * (x1 - x0) / (y1 - y0)
        if x_cross >= x - _FUSION_TOL_SI:
            inside = not inside
    return inside


def _segments_properly_cross(p0, p1, q0, q1) -> bool:
    """True when the open segments intersect (not merely at an endpoint).

    A shared vertex or a collinear overlap along the host boundary
    is contained, not a crossing. A child edge that leaves through
    a concave notch crosses in the strict sense and is refused.
    """
    def _orient(ax, ay, bx, by, cx, cy):
        return (bx - ax) * (cy - ay) - (by - ay) * (cx - ax)

    o1 = _orient(p0[0], p0[1], p1[0], p1[1], q0[0], q0[1])
    o2 = _orient(p0[0], p0[1], p1[0], p1[1], q1[0], q1[1])
    o3 = _orient(q0[0], q0[1], q1[0], q1[1], p0[0], p0[1])
    o4 = _orient(q0[0], q0[1], q1[0], q1[1], p1[0], p1[1])
    return (o1 * o2 < -_FUSION_TOL_SI and o3 * o4 < -_FUSION_TOL_SI)


def _dist_point_segment(px, py, a, b) -> float:
    """Distance from ``(px, py)`` to the closed segment ``a→b``."""
    ax, ay = a
    bx, by = b
    dx, dy = bx - ax, by - ay
    length2 = dx * dx + dy * dy
    if length2 <= 0.0:
        return math.hypot(px - ax, py - ay)
    t = max(0.0, min(1.0, ((px - ax) * dx + (py - ay) * dy) / length2))
    return math.hypot(px - ax - t * dx, py - ay - t * dy)


def _point_in_convex(px, py, points, margin) -> bool:
    """True when ``(px, py)`` sits at least ``margin`` inside a convex ring."""
    n = len(points)
    area = 0.0
    for i in range(n):
        x0, y0 = points[i]
        x1, y1 = points[(i + 1) % n]
        area += x0 * y1 - x1 * y0
    if area == 0.0:
        return False
    ccw = area > 0.0
    for i in range(n):
        x0, y0 = points[i]
        x1, y1 = points[(i + 1) % n]
        tx, ty = x1 - x0, y1 - y0
        mag = math.hypot(tx, ty)
        if mag <= 0.0:
            continue
        if ccw:
            ox, oy = ty / mag, -tx / mag
        else:
            ox, oy = -ty / mag, tx / mag
        # ``margin`` is how far inside the point must sit. Zero
        # accepts the boundary (two equal polygons weld). A nanometre
        # of slack on the comparison absorbs unit round-trip without
        # swallowing a micrometre overhang.
        if (px - x0) * ox + (py - y0) * oy > -margin + _FUSION_TOL_SI:
            return False
    return True


# ── Cut propagators (placeholder host-side behavior) ──────────────────────────

def propagate_cut_extrude(reg, node, part):
    """Cut-extrude creates: wall_<i> (one per side) and ``bottom``
    (the new floor inside the cut).

    For a polyline cut profile, walls are indexed; an annular cut
    profile (two concentric circles) cuts a ring-shaped trench with two
    cylindrical walls, so it emits ``wall_outer`` and ``wall_inner``;
    any other curved cut profile emits a single ``wall``.

    Note (placeholder): this propagator does NOT mark host-body faces
    as SPLIT/REMOVED. That requires OCC's geometry-side answer and is
    done in Phase D1 Commit 3.
    """
    n_sides = _resolve_sketch_n_sides(node, part)
    if n_sides is not None:
        for i in range(n_sides):
            _add(reg, f'{_stem(node)}.wall_{i}', node.name)
    elif _resolve_annular_profile(node, part) is not None:
        _add(reg, f'{_stem(node)}.wall_outer', node.name)
        _add(reg, f'{_stem(node)}.wall_inner', node.name)
    else:
        _add(reg, f'{_stem(node)}.wall', node.name)

    # A cut that goes clean through has no floor, so it gets no
    # `.bottom`. Named whenever the tree cannot prove otherwise —
    # `_cut_reaches_through` answers None for everything it refuses to
    # decide, and only a definite True withholds the name.
    if _cut_reaches_through(node, part) is not True:
        _add(reg, f'{_stem(node)}.bottom', node.name)

    # Role names for the standards helpers, added **alongside** the
    # geometric names and never in place of them: `Tap.wall` keeps
    # working, and `Tap.bore` now works too. Emitted only for the
    # circular cuts the helpers stamp — see `_cut_roles`.
    for _geometric, role in (_cut_roles(node, part) or {}).items():
        _add(reg, f'{_stem(node)}.{role}', node.name)

    _mark_consumed_sides_removed(reg, node, part)
    _mark_consumed_caps_removed(reg, node, part)


def _cut_roles(node, part):
    """``{geometric suffix: role}`` for a standards-helper cut, else ``None``.

    The roles are ``bore``, ``counterbore``, ``counterbore_floor`` and
    ``bolt_hole``, spelled as `docs/decisions.md`'s role-names entry
    spells a standards helper's role (``bore`` / ``groove_floor`` /
    ``raised_face_top``). They sit on the same circular ``cut_extrude``
    the helper composed from, so ``M6_hole_1.wall`` keeps working and
    ``M6_hole_1.bore`` starts working.

    **Why a role at all.** ``thread_hole``, ``sae_port`` and ``flange``
    do not emit a node kind of their own — each returns a plain
    ``cut_extrude`` — so the faces carry the primitive names
    (``Flange_bolt_seed.wall``, ``InletPort_counterbore.bottom``). The
    counterbore floor is the SAE port's seal face; the bolt-hole wall
    is what a drawing dimensions. Neither is obvious from the
    composition name.

    **Recognition** is by the params the helpers stamp, not by
    guessing at a circular cut. ``thread_hole`` and ``hole`` stamp
    ``hole_role``, ``sae_port`` stamps ``port_role``, ``flange`` stamps
    ``flange_role``. An ordinary hole that happens to be a circle
    keeps the names it always had.

    **A through-cut's floor gets no role.** ``propagate_cut_extrude``
    already withholds ``.bottom`` when ``_cut_reaches_through`` proves
    the cut is through; minting a friendlier name for a face that is
    not on the solid would be #302's defect in a nicer wrapper. The
    counterbore floor is only emitted when ``.bottom`` itself is.

    A polygonal or annular cut is refused rather than guessed at —
    none of the three helpers draws one.
    """
    if _resolve_sketch_n_sides(node, part) is not None:
        return None
    if _resolve_annular_profile(node, part) is not None:
        return None

    params = getattr(node, 'params', None) or {}
    port_role = params.get('port_role')
    flange_role = params.get('flange_role')
    hole_role = params.get('hole_role')
    has_floor = _cut_reaches_through(node, part) is not True

    if port_role == 'counterbore' or hole_role == 'counterbore':
        roles = {'wall': 'counterbore'}
        if has_floor:
            roles['bottom'] = 'counterbore_floor'
        return roles
    if port_role == 'bore' or hole_role == 'bore' or flange_role == 'bore':
        return {'wall': 'bore'}
    if flange_role == 'bolt_hole':
        return {'wall': 'bolt_hole'}
    return None


#: A prior side face has to clear a cut's boundary by more than this
#: (SI metres, = 1 µm) before it counts as consumed. Larger than the
#: nanometre tolerances above on purpose: this one decides whether a
#: face is *gone*, and a segment that merely grazes the cut wall leaves
#: a sliver of face behind.
_CONSUMED_MARGIN_SI = 1e-6


def _circular_cut_disc(node, part):
    """``(cx, cy, radius)`` in sketch coordinates for a one-circle cut.

    ``None`` for every other profile — a polyline, an annulus, several
    circles, or a sketch carrying anything else. The containment test
    below only knows how to be certain about a disc.
    """
    sketch_name = node.params.get('sketch')
    if sketch_name is None or sketch_name == 'unknown':
        return None
    sketch_node = lookup_sketch(part, sketch_name)
    if sketch_node is None or getattr(sketch_node, 'kind', None) != 'sketch':
        return None
    sk = sketch_node.params.get('sketch')
    if sk is None:
        return None

    for attr in ('_lines', '_polylines', '_ellipses', '_curves', '_arcs',
                 '_conics', '_parabolas'):
        if getattr(sk, attr, None):
            return None
    circles = list((getattr(sk, '_circles', None) or {}).values())
    if len(circles) != 1:
        return None
    try:
        circle = circles[0]
        return (float(circle.center.x), float(circle.center.y),
                float(circle.radius))
    except (AttributeError, TypeError, ValueError):
        return None


def _profile_points(node, part):
    """The single closed polyline of a feature's sketch, or ``None``."""
    sketch_name = node.params.get('sketch')
    if sketch_name is None or sketch_name == 'unknown':
        return None
    sketch_node = lookup_sketch(part, sketch_name)
    if sketch_node is None or getattr(sketch_node, 'kind', None) != 'sketch':
        return None
    sk = sketch_node.params.get('sketch')
    if sk is None:
        return None

    polylines = list((getattr(sk, '_polylines', None) or {}).values())
    others = sum(len(getattr(sk, a, None) or {})
                 for a in ('_lines', '_circles', '_ellipses', '_curves',
                            '_conics', '_parabolas'))
    if len(polylines) != 1 or others:
        return None
    points = (getattr(polylines[0], 'points_si', None)
              or getattr(polylines[0], '_points_si', None))
    if not points or len(points) < 3:
        return None
    return points


def _extrude_axial_span(node, part):
    """``(plane_name, lo, hi)`` along the sketch plane's normal, SI.

    ``None`` when the feature is not a plain one-directional extrude or
    cut on a plane this module can place. Symmetric and ``up_to``
    features are refused rather than guessed at.
    """
    from kenforma.geometry.sketch_frame import (
        sketch_frame_for_node, sketch_plane_name,
    )

    params = getattr(node, 'params', None) or {}
    if params.get('symmetric') or params.get('up_to') is not None:
        return None

    sketch_node = lookup_sketch(part, params.get('sketch'))
    if sketch_node is None:
        return None
    plane_obj = (sketch_node.params or {}).get('plane_obj')
    # A placement-tagged plane's dummy enum is often XY. Reporting
    # that name would measure the prism along world Z.
    if getattr(plane_obj, 'placement', None):
        return None
    plane = sketch_plane_name(plane_obj)
    frame = sketch_frame_for_node(sketch_node)
    if plane is None or frame is None:
        return None

    try:
        depth = float(params['depth_si'])
    except (KeyError, TypeError, ValueError):
        return None

    # The frame's origin lies on the plane, so its component along the
    # normal is the plane's offset. Two-sided is [−d2, +d1] along the
    # extrusion direction, not [0, d1+d2].
    base = sum(o * n for o, n in zip(frame.origin, frame.normal))
    w0, w1 = _extrude_signed_ends_si(params, depth)
    return (plane, min(base + w0, base + w1), max(base + w0, base + w1))


def _feature_world_box(node, part):
    """A one-directional extrude's axis-aligned world box, or ``None``.

    ``[(lo, hi), (lo, hi), (lo, hi)]`` in world X, Y, Z, SI metres, from
    the sketch frame, the profile's extent in sketch coordinates and the
    extrude depth. ``None`` for anything this cannot place — a symmetric
    or ``up_to`` extrude, a profile that is neither a closed outline nor
    circles, a sketch with no frame.

    A box **over-approximates** the body, and every caller below relies
    on that being the safe direction: an over-large box makes a cut look
    like it meets more material than it does, so the through test
    under-fires and a `.bottom` is kept rather than wrongly dropped.
    """
    from kenforma.geometry.sketch_frame import sketch_frame_for_node

    params = getattr(node, 'params', None) or {}
    if params.get('symmetric') or params.get('up_to') is not None:
        return None
    sketch_node = lookup_sketch(part, params.get('sketch'))
    frame = sketch_frame_for_node(sketch_node)
    if frame is None:
        return None

    bounds = _outline_bounds(node, part)
    if bounds is None:
        return None
    try:
        depth = float(params['depth_si'])
    except (KeyError, TypeError, ValueError):
        return None
    w0, w1 = _extrude_signed_ends_si(params, depth)

    u_lo, u_hi, v_lo, v_hi = bounds
    lo = [float('inf')] * 3
    hi = [float('-inf')] * 3
    for u in (u_lo, u_hi):
        for v in (v_lo, v_hi):
            for t in (w0, w1):
                for k in range(3):
                    w = (frame.origin[k] + u * frame.ax_x[k]
                         + v * frame.ax_y[k] + t * frame.normal[k])
                    lo[k] = min(lo[k], w)
                    hi[k] = max(hi[k], w)
    return list(zip(lo, hi))


def _outline_xy_si(point):
    """``(u, v)`` in SI metres, or ``None``."""
    if point is None:
        return None
    try:
        if hasattr(point, '_x_si'):
            return (float(point._x_si), float(point._y_si))
        return (float(point.x), float(point.y))
    except (AttributeError, TypeError, ValueError):
        return None


def _angle_on_arc_sweep(angle, start, sweep, *, open_ends=False,
                        tol=1e-12) -> bool:
    """True when ``angle`` lies on the directed sweep ``start`` → ``+sweep``."""
    two_pi = 2.0 * math.pi
    if abs(sweep) < tol:
        wrapped = (angle - start + math.pi) % two_pi - math.pi
        return abs(wrapped) <= tol and not open_ends
    if abs(sweep) >= two_pi - tol:
        return True
    if sweep > 0.0:
        delta = (angle - start) % two_pi
        if open_ends:
            return tol < delta < sweep - tol
        return -tol <= delta <= sweep + tol
    delta = (start - angle) % two_pi
    if open_ends:
        return tol < delta < -sweep - tol
    return -tol <= delta <= -sweep + tol


def _arc_extent_points(arc) -> list:
    """Endpoints plus the 0/90/180/270° stations the arc actually sweeps.

    Uses the signed radius so the locus is ``c + r·(cos θ, sin θ)`` —
    the same geometry ``SketchArc`` and OCC build. ``r < 0`` is the
    opposite half, not ``abs(r)`` with the stored angles. A full
    circle (``|sweep| ≥ 2π``) includes all four stations. Point order
    is not load-bearing; callers take min/max.
    """
    try:
        cx, cy = float(arc.center.x), float(arc.center.y)
        radius = float(arc.radius)
        start = float(arc.start_angle)
        sweep = float(arc.sweep_angle)
    except (AttributeError, TypeError, ValueError):
        return []

    def at(angle):
        return (cx + radius * math.cos(angle),
                cy + radius * math.sin(angle))

    points = [at(start), at(start + sweep)]
    two_pi = 2.0 * math.pi
    if abs(sweep) >= two_pi - 1e-12:
        for k in range(4):
            points.append(at(k * math.pi / 2.0))
        return points
    for k in range(4):
        angle = k * (math.pi / 2.0)
        if _angle_on_arc_sweep(angle, start, sweep, open_ends=False):
            points.append(at(angle))
    return points


def _polyline_xy_list(poly):
    """Vertex list of a polyline in SI, or ``None`` if unreadable."""
    raw = (getattr(poly, 'points_si', None)
           or getattr(poly, '_points_si', None)
           or getattr(poly, 'points', None)
           or ())
    out = []
    for point in raw:
        xy = _outline_xy_si(point)
        if xy is None:
            try:
                xy = (float(point[0]), float(point[1]))
            except (TypeError, ValueError, IndexError):
                return None
        out.append(xy)
    return out


def _outline_bounds(node, part):
    """``(u_lo, u_hi, v_lo, v_hi)`` of a feature's profile, or ``None``.

    Reads the closed outline in either spelling via `_outline_points`
    when that is a plain polyline or line chain, and unions the true
    extent of every ``sk.arc`` (endpoints plus any 0/90/180/270°
    station the sweep covers, not just the chord) and every circle.
    Polylines and lines in the same sketch are unioned too, so a
    disc+slot host is not boxed as the slot alone.

    Ellipses and free curves cannot be bounded exactly here, so the
    whole profile returns ``None`` rather than an under-box.

    Arc extent lives **only** here. ``_outline_points`` still returns
    ``None`` for any outline that contains an ``sk.arc``, so cap,
    boolean, rim and edge-identity readers keep refusing arcs.
    """
    sketch_node = lookup_sketch(part, (node.params or {}).get('sketch'))
    sk = (sketch_node.params or {}).get('sketch') if sketch_node else None
    if sk is not None:
        for attr in ('_ellipses', '_curves', '_conics', '_parabolas'):
            if getattr(sk, attr, None):
                return None

    u_lo = v_lo = float('inf')
    u_hi = v_hi = float('-inf')
    found = False

    def acc(u, v):
        nonlocal u_lo, u_hi, v_lo, v_hi, found
        u_lo, u_hi = min(u_lo, u), max(u_hi, u)
        v_lo, v_hi = min(v_lo, v), max(v_hi, v)
        found = True

    points = _outline_points(node, part)
    if points:
        for point in points:
            acc(float(point[0]), float(point[1]))

    if sk is not None:
        for line in (getattr(sk, '_lines', None) or {}).values():
            for end in (line.start, line.end):
                xy = _outline_xy_si(end)
                if xy is None:
                    return None
                acc(*xy)
        for poly in (getattr(sk, '_polylines', None) or {}).values():
            verts = _polyline_xy_list(poly)
            if not verts:
                return None
            for u, v in verts:
                acc(u, v)
        for arc in (getattr(sk, '_arcs', None) or {}).values():
            extent = _arc_extent_points(arc)
            if not extent:
                return None
            for u, v in extent:
                acc(u, v)
        for circle in (getattr(sk, '_circles', None) or {}).values():
            try:
                cx, cy = float(circle.center.x), float(circle.center.y)
                radius = float(circle.radius)
            except (AttributeError, TypeError, ValueError):
                return None
            acc(cx - radius, cy - radius)
            acc(cx + radius, cy + radius)

    if found:
        return u_lo, u_hi, v_lo, v_hi
    return None


def _cut_reaches_through(node, part):
    """``True`` when a cut passes clean through everything it meets.

    ``False`` when it stops inside some body — the case that really has
    a floor — and ``None`` when the feature tree cannot say, which is
    every case this refuses rather than guesses at.

    **Why the footprint test and not the obvious one.** #415 measured
    the obvious one: a cut is through when its span covers the union of
    the prior extrudes' spans *on the same sketch plane*. It is a net
    regression, and `docs/through-cut-floor-2026-09-09.md` has the
    numbers. The reason is in this function's shape:
    `starfighter_wing`'s `HingeBore` spans −52.07…52.07, and the only
    XY-plane body is `Boss` at −45.72…45.72, so the same-plane union
    calls it through — but the bore terminates inside `Panel` and
    `Strake`, which are **XZ**-plane bodies that filter discards.
    Material is material whichever sketch plane drew it. Measured
    against the built solid, that spelling drops the name of five
    floors that are on the B-rep and bind; this one drops none.

    So: take every additive body whose **box overlaps the cut's box in
    the two axes across the cut**, and ask whether the cut's own extent
    along its axis covers the union of theirs. Boxes over-approximate,
    so a body that does not really meet the cut can only make the
    answer ``False`` — keeping a name that might not be needed, never
    dropping one that is.
    """
    if _circular_cut_disc(node, part) is None:
        return None                 # only a disc's footprint is certain
    cut = _feature_world_box(node, part)
    if cut is None:
        return None

    from kenforma.geometry.sketch_frame import sketch_frame_for_node

    frame = sketch_frame_for_node(
        lookup_sketch(part, (node.params or {}).get('sketch')))
    if frame is None:
        return None
    axis = max(range(3), key=lambda k: abs(frame.normal[k]))
    across = [k for k in range(3) if k != axis]

    los, his = [], []
    for other in part._features:
        if other is node or getattr(other, 'suppressed', False):
            continue
        if getattr(other, 'kind', None) != 'extrude':
            continue
        box = _feature_world_box(other, part)
        if box is None:
            return None             # a body we cannot place: do not decide
        if any(box[k][1] <= cut[k][0] + _CONSUMED_MARGIN_SI
               or cut[k][1] <= box[k][0] + _CONSUMED_MARGIN_SI
               for k in across):
            continue                # footprints do not meet
        los.append(box[axis][0])
        his.append(box[axis][1])

    if not los:
        return None                 # meets nothing: not a floor question
    return (cut[axis][0] <= min(los) + _CONSUMED_MARGIN_SI
            and max(his) - _CONSUMED_MARGIN_SI <= cut[axis][1])


def _mark_consumed_sides_removed(reg, node, part) -> None:
    """Retire prior side faces that a circular cut removes entirely.

    ``volute_casing`` is the shipped case. Its ``ImpellerBore`` is a
    60 mm cut through the whole 50 mm casing, and the scroll wall's
    last four profile points sit at radius 57.0 to 59.3 mm — inside it.
    The three side faces spanning them are gone from the solid, but the
    propagators name what each feature would create *in isolation*, so
    they stayed ACTIVE and the drawings binder had three names it could
    never resolve. That is the same shape as the fused caps above, and
    it is why ``volute_casing``'s binding floor came *down* when the
    bore was re-authored to actually cut (docs/face-binding-status.md
    section 4, "Faces a later cut consumes").

    The rule
    --------
    A prior ``extrude``'s ``side_i`` is REMOVED when all of:

    * the cut's profile is a single circle, and the prior feature's is
      a single closed polyline;
    * both sketches are on the same plane orientation, so the cut's
      axis and the prism's are parallel;
    * the cut's axial span contains the prism's, by a margin — the cut
      passes clean through, so no part of the side survives above or
      below it;
    * **both** endpoints of profile segment *i* lie inside the circle,
      by more than the margin.

    A segment with one endpoint inside is *split*, not consumed, and is
    left alone: SPLIT is a different status with a different meaning,
    and this rule has no way to name the piece that survives.

    Sound rather than complete, like the fusion rule. Everything it
    cannot prove keeps the ACTIVE status that shipped. A false REMOVED
    retires a face that is really on the boundary and a drawing that
    dimensions it stops resolving; a missed one leaves a known gap in
    place. No OCC is involved — the kernel has none — so the proof has
    to come from the feature tree, which is why the preconditions are
    as narrow as they are.
    """
    import math

    disc = _circular_cut_disc(node, part)
    if disc is None:
        return
    cut = _extrude_axial_span(node, part)
    if cut is None:
        return
    cx, cy, radius = disc
    cut_plane, cut_lo, cut_hi = cut
    if radius <= _CONSUMED_MARGIN_SI:
        return

    for other in part._features:
        if other is node or getattr(other, 'suppressed', False):
            continue
        if getattr(other, 'kind', None) != 'extrude':
            continue

        host = _extrude_axial_span(other, part)
        if host is None or host[0] != cut_plane:
            continue
        if not (cut_lo <= host[1] + _CONSUMED_MARGIN_SI and
                host[2] - _CONSUMED_MARGIN_SI <= cut_hi):
            continue          # the cut does not pass clean through

        points = _profile_points(other, part)
        if points is None:
            continue

        n = len(points)
        for i in range(n):
            (x0, y0) = points[i][0], points[i][1]
            (x1, y1) = points[(i + 1) % n][0], points[(i + 1) % n][1]
            inside = (
                math.hypot(x0 - cx, y0 - cy) < radius - _CONSUMED_MARGIN_SI
                and
                math.hypot(x1 - cx, y1 - cy) < radius - _CONSUMED_MARGIN_SI
            )
            if inside:
                _remove(reg, f'{_stem(other)}.side_{i}', node.name)


def _mark_consumed_caps_removed(reg, node, part) -> None:
    """Retire an extrude cap a later circular cut swallows entirely.

    ``volute_casing`` ``InletEye.bottom`` is the shipped case: a
    28 mm disc at z = 0 sits inside ``ImpellerBore`` (r = 60 mm,
    z = 0…50). The start cap is gone from the solid. The far cap
    at z = 100 is not — the bore never reaches it — and stays
    ACTIVE.

    The sides rule above requires the cut to contain the *whole*
    prism, which InletEye's 100 mm extrude fails (the bore only
    covers 50 mm). A cap is a plane, not a side: the cut only
    has to reach that plane, and the whole cap profile has to
    sit inside the cut disc. A larger cap than the cut leaves an
    annular remnant and is refused.

    Sound rather than complete. Only a one-circle host profile
    against a one-circle cut, same plane orientation, one-
    directional features. A polygon cap, a mixed-host, a
    symmetric cut, keep ACTIVE.
    """
    disc = _circular_cut_disc(node, part)
    if disc is None:
        return
    cut = _extrude_axial_span(node, part)
    if cut is None:
        return
    cx, cy, radius = disc
    cut_plane, cut_lo, cut_hi = cut
    if radius <= _CONSUMED_MARGIN_SI:
        return
    cut_profile = ('disc', cx, cy, radius)

    for other in part._features:
        if other is node or getattr(other, 'suppressed', False):
            continue
        if getattr(other, 'kind', None) != 'extrude':
            continue
        host = _extrude_axial_span(other, part)
        if host is None or host[0] != cut_plane:
            continue
        records = _extrude_cap_records(other, part)
        if records is None:
            continue
        for suffix, cap in records['caps']:
            pos = cap['pos']
            if not (cut_lo - _CONSUMED_MARGIN_SI <= pos
                    <= cut_hi + _CONSUMED_MARGIN_SI):
                continue
            if not _profile_contained(cap['profile'], cut_profile):
                continue
            _remove(reg, f'{_stem(other)}.{suffix}', node.name)


def same_side_merge_partner(node, suffix: str, part) -> str | None:
    """The other extrude cap this one same-side-merges with, or None.

    Opposing-normal welds are INTERIOR
    (``_mark_fused_extrude_caps_interior``). Same-side coplanar
    overlapping caps are a *merge*: one OCC face, two names. The
    binder shares that face; this only names the partner. A false
    INTERIOR here would retire an underside a drawing can
    dimension — the fusion rule already refuses that.

    ``volute_casing`` ``ScrollBody.bottom`` and ``FrontRing.bottom``
    are the shipped pair: both leave z = 0 in +Z, and the scroll
    wall sits on the front ring. ``InletEye.bottom`` does not
    overlap either (r = 28 mm inside the ring's r = 60 mm hole)
    and is not a partner.

    Zero or several proven partners is a refusal: the binder
    needs exactly one name to share with.
    """
    if suffix not in ('top', 'bottom'):
        return None
    this = _extrude_cap_records(node, part)
    if this is None:
        return None
    this_cap = dict(this['caps']).get(suffix)
    if this_cap is None:
        return None

    partners = []
    reg = getattr(part, '_face_registry', None)
    for other in part._features:
        if other is node or getattr(other, 'suppressed', False):
            continue
        if getattr(other, 'kind', None) != 'extrude':
            continue
        that = _extrude_cap_records(other, part)
        if that is None:
            continue
        if not _frames_share_uv(this['frame'], that['frame']):
            continue
        for other_suffix, that_cap in that['caps']:
            if abs(this_cap['pos'] - that_cap['pos']) > _FUSION_TOL_SI:
                continue
            if (sum(a * b for a, b in zip(this_cap['outward'],
                                          that_cap['outward']))
                    < 1.0 - _FUSION_ALIGN):
                continue
            if not _profiles_overlap(this_cap['profile'],
                                     that_cap['profile']):
                continue
            ident = f'{_stem(other)}.{other_suffix}'
            if reg is not None:
                face = reg.get(ident)
                if face is not None and face.status != FaceStatus.ACTIVE:
                    continue
            partners.append(ident)
    if len(partners) != 1:
        return None
    return partners[0]


def _profiles_overlap(a, b) -> bool:
    """True when two cap profiles are proven to overlap in 2D.

    ``True`` is sufficient, not necessary. Containment either way
    is overlap. A polygon that puts a vertex strictly inside an
    annulus is the volute case (scroll wall on the front ring).
    Everything this cannot prove returns False.
    """
    if a is None or b is None:
        return False
    if _profile_contained(a, b) or _profile_contained(b, a):
        return True
    if a[0] == 'polygon' and b[0] == 'annulus':
        return _polygon_meets_annulus(a[1], b)
    if b[0] == 'polygon' and a[0] == 'annulus':
        return _polygon_meets_annulus(b[1], a)
    return False


def _polygon_meets_annulus(points, host) -> bool:
    """True when any polygon vertex sits strictly inside the ring."""
    hx, hy, r_out, r_in = host[1], host[2], host[3], host[4]
    for x, y in points:
        d = math.hypot(x - hx, y - hy)
        if (r_in + _CONSUMED_MARGIN_SI < d
                < r_out - _CONSUMED_MARGIN_SI):
            return True
    return False


def _remove(reg, identifier: str, by_feature: str) -> None:
    """Move a face to REMOVED if it is present and still ACTIVE.

    REMOVED rather than INTERIOR: the face is not welded inside the
    solid, it is cut away and no longer exists anywhere. The face stays
    in the registry with its status, so a user who references it is told
    which feature removed it rather than "no such face".
    """
    face = reg.get(identifier)
    if face is not None and face.status == FaceStatus.ACTIVE:
        reg.transition(identifier, FaceStatus.REMOVED, by_feature)


@_register('cut_revolve')
def propagate_cut_revolve(reg, node, part):
    """Cut-revolve creates: lateral_inner (the swept inner surface).
    Caps deferred to Commit 3 since their existence is geometry-
    dependent (depends on whether the revolve profile contacts the
    host body's existing boundary)."""
    _add(reg, f'{_stem(node)}.lateral_inner', node.name)


@_register('cut_sweep')
def propagate_cut_sweep(reg, node, part):
    """Cut-sweep creates: wall_<i> and ``floor``."""
    n_sides = _resolve_sketch_n_sides(node, part)
    if n_sides is None:
        _add(reg, f'{_stem(node)}.wall', node.name)
    else:
        for i in range(n_sides):
            _add(reg, f'{_stem(node)}.wall_{i}', node.name)
    _add(reg, f'{_stem(node)}.floor', node.name)


# ── Pattern propagators ───────────────────────────────────────────────────────
#
# Patterns namespace the faces of their patterned features. Instance 0
# keeps the original identifiers (so existing references still work);
# instances 1..N-1 get a namespace prefix.
#
# Implementation note: the pattern propagator runs AFTER the propagators
# for the features being patterned, since features are processed in
# order. So instance 0's identifiers are already in the registry; this
# propagator just adds instances 1..N-1.

def linear_pattern_extent(params) -> tuple[int, int]:
    """``(count, count_2)`` for a linear pattern's instance grid.

    **The one place that decides how many instances a linear pattern
    has.** It existed in three places and they disagreed, which is the
    whole of the defect this function was written to close:
    ``FeatureEvaluator._apply_pattern_linear`` tiles the full ``count ×
    count_2`` grid, while ``_pattern_propagate`` named only ``count`` and
    ``expected._apply_pattern_transform`` offset only along the first
    axis. Measured on a 3×2 plate: six cylindrical faces on the solid,
    three named. HLR projects the solid, so a sheet showed six holes and
    auto-dim could locate three — a drawing that looks complete and is
    not. Found by the drawings seat (#291).

    The second axis counts only when it is **fully** specified — a
    direction, a spacing and a count above one. That is the evaluator's
    own guard (``export/step.py``, ``_apply_pattern_linear``), copied
    deliberately rather than approximated: a partial second axis makes
    the evaluator build a 1-D pattern, and a propagator that named a 2-D
    one would be naming instances that do not exist.

    **Each axis stands on its own.** It did not always: the evaluator
    used to return on ``spacing_si is None or count <= 1`` *before* it
    looked at the second axis, so ``count=1, count_2=3`` built one
    instance rather than three, and this function mirrored the quirk to
    avoid naming holes that did not exist. Both are fixed together —
    naming and building have to agree, and agreeing on the wrong number
    is not better than disagreeing.
    """
    count = int(params.get('count') or 1)
    count_2 = int(params.get('count_2') or 1)

    axis_1 = params.get('spacing_si') is not None and count > 1
    axis_2 = (bool(params.get('direction_2'))
              and params.get('spacing_2_si') is not None
              and count_2 > 1)

    return (count if axis_1 else 1), (count_2 if axis_2 else 1)


def linear_pattern_cell(index: int, count: int) -> tuple[int, int]:
    """``(i, j)`` — the grid cell flat instance ``index`` sits in.

    The flat index is the naming scheme, and it has to walk the grid in
    the order the evaluator builds it: ``for j in range(count_2): for i
    in range(count)``, so ``index = j * count + i``. Any other order
    would still produce ``count × count_2`` names, and each would name a
    hole somewhere else on the plate.

    A flat index rather than ``instance_{i}_{j}`` because it is the
    scheme already shipped: a 1-D pattern's names do not change, and a
    ``.kendraw`` naming ``Grid.instance_2`` keeps meaning what it meant.
    """
    return index % count, index // count


def parse_axis_string(s) -> tuple[float, float, float]:
    """Parse a kenforma direction or axis string into a unit vector.

    The evaluator's reader (``export.step._parse_axis_string`` re-exports
    this). Accepts:

      - ``'+X'``, ``'-Y'``, ``'+Z'`` (signed-axis form)
      - ``'X'``, ``'Y'``, ``'Z'`` (unsigned, treated as positive)
      - ``"ReferenceAxis('Z')"`` (stringified ``ReferenceAxis``)
      - A 3-tuple of floats (unit-normalised and passed through)

    Raises ``ValueError`` if the value cannot be parsed.
    """
    if not isinstance(s, str):
        try:
            x, y, z = float(s[0]), float(s[1]), float(s[2])
        except (TypeError, IndexError, ValueError) as exc:
            raise ValueError(f"can't parse axis {s!r}: {exc}") from exc
        mag = (x * x + y * y + z * z) ** 0.5
        if mag < 1e-12:
            raise ValueError(f"axis vector {s!r} has zero magnitude")
        return (x / mag, y / mag, z / mag)

    text = s.strip()
    if text.startswith('user:'):
        raise ValueError(f"unrecognized axis string {s!r}")
    if '(' in text and text.endswith(')'):
        text = text[text.index('(') + 1:-1].strip().strip("'\"")

    sign = 1.0
    if text.startswith('+'):
        text = text[1:]
    elif text.startswith('-'):
        sign = -1.0
        text = text[1:]

    text = text.upper().strip()
    if text == 'X':
        return (sign, 0.0, 0.0)
    if text == 'Y':
        return (0.0, sign, 0.0)
    if text == 'Z':
        return (0.0, 0.0, sign)

    raise ValueError(f"unrecognized axis string {s!r}")


def principal_axis(value):
    """Unit vector for a principal ±X/±Y/±Z string, else ``None``.

    Wraps :func:`parse_axis_string` — the evaluator's helper — so the
    drawings binder and the feature BVH cannot restate the parse. A
    custom, unparseable, or non-string axis is ``None``. The feature
    BVH uses this as its instance-box split gate.
    """
    if not isinstance(value, str):
        return None
    try:
        return parse_axis_string(value)
    except ValueError:
        return None


def pattern_axis_unit(value):
    """Unit vector the drawings binder uses for a pattern axis/direction.

    Wraps :func:`parse_axis_string` so a 3-vector the evaluator accepts
    is not refused. ``None`` when the value cannot be parsed.
    ``expected.py`` re-exports this name.
    """
    try:
        return parse_axis_string(value)
    except ValueError:
        return None


def circular_pattern_axis(params):
    """``(origin_si, unit_direction)`` for a circular pattern, or ``None``.

    Prefers ``axis_dir`` / ``axis_point`` so a user axis named ``+Z``
    or ``-Y`` is never read as a principal axis. Falls back to the
    principal ``axis`` string (``X`` / ``Y`` / ``Z`` /
    ``ReferenceAxis('Z')``) through the world origin.
    """
    params = params or {}
    raw_dir = params.get('axis_dir')
    if raw_dir is not None:
        try:
            direction = parse_axis_string(raw_dir)
        except (TypeError, ValueError):
            return None
        raw_pt = params.get('axis_point') or (0.0, 0.0, 0.0)
        try:
            origin = (float(raw_pt[0]), float(raw_pt[1]), float(raw_pt[2]))
        except (TypeError, IndexError, ValueError):
            origin = (0.0, 0.0, 0.0)
        return origin, direction
    try:
        direction = parse_axis_string(params.get('axis', 'Z'))
    except (TypeError, ValueError):
        return None
    return (0.0, 0.0, 0.0), direction


def circular_pattern_skips(params) -> frozenset:
    """Instance indices a circular pattern's ``skip`` list omits.

    **The one place that decides which instances a circular pattern does
    not have**, shared by this module's propagator and by
    ``PatternRef.skipped``. The lesson of ``linear_pattern_extent``,
    applied before the same thing happens again on the circular side: an
    extent that two call sites each work out for themselves is an extent
    they will eventually disagree about.

    They did disagree here. ``_apply_pattern_circular`` honours ``skip``
    (``for i in range(1, count): if i in skip: continue``) while
    ``_pattern_propagate`` read ``count`` and never looked at ``skip``,
    so a skipped instance was **named and never built**. Measured on a
    6-hole ring with ``skip=[1, 3]``: four holes cut, six named. Found
    while building the typed accessor (#315), which refused such an index
    rather than inherit the disagreement; with this fixed the name is
    simply not there, and the accessor's refusal becomes a plain lookup.

    **Index 0 is never in the returned set.** The evaluator's loop starts
    at 1, so the seed is built whatever ``skip`` says, and reporting
    ``skip=[0]`` as skipped would refuse an instance that is really
    there. Skipping is by index and does **not** renumber: with
    ``skip=[1]`` on a 6-instance ring, instance 4 is still at index 4 and
    still four steps around the axis. That is what lets the drawings
    binder keep positioning by ``instance_idx`` without knowing about
    ``skip`` at all.
    """
    raw = params.get('skip') or []
    return frozenset(int(i) for i in raw if int(i) != 0)


#: Below this, a revolve sweep is not a usable partial sector.
_REVOLVE_PARTIAL_EPS_RAD = 1e-9


def _revolve_primary_angle_rad(params) -> float | None:
    """Direction-1 sweep in radians, or ``None`` (treat as full 2π)."""
    params = params or {}
    for key in ('angle_rad_si', 'angle_si', 'angle_rad', 'angle'):
        val = params.get(key)
        if val is None:
            continue
        try:
            return float(val)
        except (TypeError, ValueError):
            return None
    deg = params.get('angle_deg')
    if deg is None:
        return None
    try:
        return float(deg) * math.pi / 180.0
    except (TypeError, ValueError):
        return None


def _revolve_angle2_rad(params) -> float | None:
    """Direction-2 sweep in radians, or ``None`` when unset."""
    params = params or {}
    val = params.get('angle2_rad')
    if val is not None:
        try:
            return float(val)
        except (TypeError, ValueError):
            return None
    deg = params.get('angle2_deg')
    if deg is None:
        return None
    try:
        return float(deg) * math.pi / 180.0
    except (TypeError, ValueError):
        return None


def revolve_sweep_angle_rad(params) -> float | None:
    """Authored revolve sweep in radians, or ``None`` (treat as full 2π).

    ``Part.revolve`` / ``Part.cut_revolve`` write ``angle_rad`` and
    ``angle_deg``. A two-direction revolve also writes ``angle2_rad``
    / ``angle2_deg``; the total sweep is ``angle + angle2``. Fixture
    nodes used ``angle_rad_si``. The propagator used to read only the
    fixture keys, so a real 90° wedge never received ``.start_cap`` /
    ``.end_cap`` even though MakeRevol emits those two meridian faces.

    Radian keys win. ``angle_deg`` is converted. A missing angle is
    ``None`` — the same "full revolution" default ``Part.revolve``
    uses when the caller omits ``angle=``.
    """
    params = params or {}
    angle = _revolve_primary_angle_rad(params)
    extra = _revolve_angle2_rad(params)
    if extra is None:
        return angle
    if angle is None:
        return extra
    return angle + extra


_THIN_PROFILE_OTHERS = (
    '_lines', '_circles', '_ellipses', '_curves', '_arcs',
)


def thin_revolve_polyline_points(sketch):
    """Vertices of the one closed polyline, or ``None``.

    Thin revolve is defined only for exactly one closed polyline and
    no other boundary entities (S1). An open chain, a circle, a
    second polyline, or leftover lines/arcs return ``None``.
    """
    if sketch is None:
        return None
    polylines = list((getattr(sketch, '_polylines', None) or {}).values())
    others = sum(
        len(getattr(sketch, name, None) or {})
        for name in _THIN_PROFILE_OTHERS)
    if others or len(polylines) != 1:
        return None
    polyline = polylines[0]
    if getattr(polyline, 'closed', True) is False:
        return None
    points = (getattr(polyline, 'points_si', None)
              or getattr(polyline, '_points_si', None))
    if not points or len(points) < 3:
        return None
    return [(float(p[0]), float(p[1])) for p in points]


def _closed_xy(points):
    pts = [(float(p[0]), float(p[1])) for p in points]
    if len(pts) >= 2 and pts[0] == pts[-1]:
        pts = pts[:-1]
    return pts


def polygon_min_width(points) -> float:
    """Minimum supporting width of a simple polygon, or 0.0.

    For each edge, the width is the farthest vertex distance along
    that edge's inward normal. The minimum of those is the caliper
    width of a convex profile (a rectangle's shorter side; a
    triangle's smallest altitude).
    """
    pts = _closed_xy(points)
    n = len(pts)
    if n < 3:
        return 0.0
    width = float('inf')
    for i in range(n):
        a = pts[i]
        b = pts[(i + 1) % n]
        dx, dy = b[0] - a[0], b[1] - a[1]
        mag = math.hypot(dx, dy)
        if mag <= 0.0:
            continue
        nx, ny = -dy / mag, dx / mag
        farthest = 0.0
        for px, py in pts:
            farthest = max(farthest, abs((px - a[0]) * nx + (py - a[1]) * ny))
        if farthest < width:
            width = farthest
    return 0.0 if width == float('inf') else width


def _segments_properly_intersect(p, q, r, s) -> bool:
    """True when open segments ``pq`` and ``rs`` cross."""
    def orient(ax, ay, bx, by, cx, cy):
        return (bx - ax) * (cy - ay) - (by - ay) * (cx - ax)
    d1 = orient(p[0], p[1], q[0], q[1], r[0], r[1])
    d2 = orient(p[0], p[1], q[0], q[1], s[0], s[1])
    d3 = orient(r[0], r[1], s[0], s[1], p[0], p[1])
    d4 = orient(r[0], r[1], s[0], s[1], q[0], q[1])
    return (d1 * d2 < 0.0) and (d3 * d4 < 0.0)


def polyline_self_intersects(points) -> bool:
    """True when a closed polyline has a proper non-adjacent crossing."""
    pts = _closed_xy(points)
    n = len(pts)
    if n < 4:
        return False
    for i in range(n):
        a, b = pts[i], pts[(i + 1) % n]
        for j in range(i + 1, n):
            adjacent = (j == i + 1) or (i == 0 and j == n - 1)
            if adjacent:
                continue
            c, d = pts[j], pts[(j + 1) % n]
            if _segments_properly_intersect(a, b, c, d):
                return True
    return False


def thin_offset_is_invalid(points, thin) -> bool:
    """True when ``thin`` cannot form an inward wall on ``points``.

    Refuses when ``thin`` is at least half the profile's minimum
    width (the offset pinches shut) or the inward offset folds,
    self-intersects, or degenerates (a sharp corner whose miter
    inverts before half-width).
    """
    try:
        wall = float(thin)
    except (TypeError, ValueError):
        return True
    if not math.isfinite(wall) or wall <= 0.0:
        return True
    pts = _closed_xy(points)
    if _polyline_signed_area(pts) < 0.0:
        pts = list(reversed(pts))
    width = polygon_min_width(pts)
    if width <= 0.0 or wall + 1e-15 >= 0.5 * width:
        return True
    inner = offset_closed_polyline(pts, wall)
    if len(inner) < 3:
        return True
    outer_area = _polyline_signed_area(pts)
    inner_area = _polyline_signed_area(inner)
    if abs(inner_area) <= 1e-18:
        return True
    if (outer_area > 0.0) != (inner_area > 0.0):
        return True
    if abs(inner_area) >= abs(outer_area) - 1e-18:
        return True
    if _offset_edges_reversed(pts, inner):
        return True
    return polyline_self_intersects(inner)


def _offset_edges_reversed(original, inner) -> bool:
    """True when an offset edge runs anti-parallel to its source.

    A sharp corner whose miter has gone through the opposite side
    swaps the inward vertices; the corresponding edge then points
    the wrong way even if the signed area is still tiny and positive.
    """
    src = _closed_xy(original)
    dst = _closed_xy(inner)
    if len(src) != len(dst) or len(src) < 3:
        return True
    n = len(src)
    for i in range(n):
        a, b = src[i], src[(i + 1) % n]
        c, d = dst[i], dst[(i + 1) % n]
        if ((b[0] - a[0]) * (d[0] - c[0]) + (b[1] - a[1]) * (d[1] - c[1])) < 0.0:
            return True
    return False


def offset_closed_polyline(points, distance):
    """Inward offset of a closed polyline by ``distance`` (same units).

    Winding is normalized to counter-clockwise so a positive distance
    shrinks the polygon. Consecutive offset edges are intersected; a
    parallel pair falls back to the averaged inward normal at the
    vertex. Used by thin revolve (Pappus volume and the STEP builder).
    """
    pts = [(float(p[0]), float(p[1])) for p in points]
    if len(pts) >= 2 and pts[0] == pts[-1]:
        pts = pts[:-1]
    if len(pts) < 3:
        return pts
    if _polyline_signed_area(pts) < 0.0:
        pts = list(reversed(pts))
    n = len(pts)
    out = []
    for i in range(n):
        a = pts[(i - 1) % n]
        b = pts[i]
        c = pts[(i + 1) % n]
        d1 = (b[0] - a[0], b[1] - a[1])
        d2 = (c[0] - b[0], c[1] - b[1])
        n1 = _inward_unit_normal(d1)
        n2 = _inward_unit_normal(d2)
        p1 = (a[0] + distance * n1[0], a[1] + distance * n1[1])
        p2 = (b[0] + distance * n2[0], b[1] + distance * n2[1])
        hit = _intersect_offset_edges(p1, d1, p2, d2)
        if hit is None:
            nx, ny = n1[0] + n2[0], n1[1] + n2[1]
            mag = math.hypot(nx, ny) or 1.0
            hit = (b[0] + distance * nx / mag, b[1] + distance * ny / mag)
        out.append(hit)
    return out


def _polyline_signed_area(points) -> float:
    area = 0.0
    n = len(points)
    for i in range(n):
        x0, y0 = points[i]
        x1, y1 = points[(i + 1) % n]
        area += x0 * y1 - x1 * y0
    return 0.5 * area


def _inward_unit_normal(direction):
    """Left-hand unit normal of ``direction`` (CCW interior)."""
    dx, dy = direction
    mag = math.hypot(dx, dy)
    if mag <= 0.0:
        return (0.0, 0.0)
    return (-dy / mag, dx / mag)


def _intersect_offset_edges(p1, d1, p2, d2):
    det = d1[0] * d2[1] - d1[1] * d2[0]
    if abs(det) < 1e-15:
        return None
    t = ((p2[0] - p1[0]) * d2[1] - (p2[1] - p1[1]) * d2[0]) / det
    return (p1[0] + t * d1[0], p1[1] + t * d1[1])


def _polygon_area_centroid(points):
    """Signed area and centroid of a closed polyline, or ``(0, 0, 0)``."""
    pts = [(float(p[0]), float(p[1])) for p in points]
    if len(pts) >= 2 and pts[0] == pts[-1]:
        pts = pts[:-1]
    n = len(pts)
    if n < 3:
        return 0.0, 0.0, 0.0
    area = 0.0
    cx = 0.0
    cy = 0.0
    for i in range(n):
        x0, y0 = pts[i]
        x1, y1 = pts[(i + 1) % n]
        cross = x0 * y1 - x1 * y0
        area += cross
        cx += (x0 + x1) * cross
        cy += (y0 + y1) * cross
    area *= 0.5
    if abs(area) < 1e-18:
        return 0.0, 0.0, 0.0
    return area, cx / (6.0 * area), cy / (6.0 * area)


def _axis_distance(point, origin, direction) -> float:
    """Perpendicular distance from ``point`` to the axis line."""
    ox, oy, oz = (float(origin[0]), float(origin[1]), float(origin[2]))
    dx, dy, dz = (float(direction[0]), float(direction[1]), float(direction[2]))
    mag = math.sqrt(dx * dx + dy * dy + dz * dz) or 1.0
    ux, uy, uz = dx / mag, dy / mag, dz / mag
    wx, wy, wz = point[0] - ox, point[1] - oy, point[2] - oz
    cx = wy * uz - wz * uy
    cy = wz * ux - wx * uz
    cz = wx * uy - wy * ux
    return math.sqrt(cx * cx + cy * cy + cz * cz)


def _lift_sketch_xy(frame, x, y):
    origin, ax, ay = frame.origin, frame.ax_x, frame.ax_y
    return (
        origin[0] + x * ax[0] + y * ay[0],
        origin[1] + x * ax[1] + y * ay[1],
        origin[2] + x * ax[2] + y * ay[2],
    )


def _revolve_sketch_frame(part, feature):
    """World frame of the revolve's profile sketch, or ``None``."""
    from kenforma.geometry.sketch_frame import (
        sketch_frame_for_node,
        sketch_plane_frame,
    )
    name = (getattr(feature, 'params', None) or {}).get('sketch')
    node = lookup_sketch(part, name) if part is not None else None
    if node is None:
        return None
    frame = sketch_frame_for_node(node)
    if frame is not None:
        return frame
    plane = (getattr(node, 'params', None) or {}).get('plane_obj')
    if plane is None:
        return None
    return sketch_plane_frame(plane)


def _pappus_volume_si(points, sweep_rad, *, frame=None,
                      axis_point=None, axis_dir=None) -> float:
    """Revolve ``points`` through ``sweep_rad`` about the authored axis.

    Pappus: V = A · θ · r̄. ``r̄`` is the 3D distance from the
    lifted centroid to ``axis_point`` + ``axis_dir``. Without a
    frame the radial coordinate falls back to sketch-x (XZ about Z).
    """
    area, cx, cy = _polygon_area_centroid(points)
    if frame is None or axis_dir is None:
        return abs(area) * float(sweep_rad) * abs(cx)
    origin = axis_point or (0.0, 0.0, 0.0)
    centroid = _lift_sketch_xy(frame, cx, cy)
    return abs(area) * float(sweep_rad) * _axis_distance(
        centroid, origin, axis_dir)


def revolve_volume_si(part, feature) -> float:
    """Pappus volume of a revolve feature, in SI cubic metres.

    Uses the feature's ``axis_point`` / ``axis_dir`` and the sketch
    plane, not an assumed Z axis. A thin revolve subtracts the
    inward-offset profile. Two-direction uses the total sweep
    ``angle + angle2``. A profile this helper cannot read returns 0.0.
    """
    points = _revolve_profile_points(feature, part)
    if not points:
        return 0.0
    params = getattr(feature, 'params', None) or {}
    sweep = revolve_sweep_angle_rad(params)
    if sweep is None:
        sweep = 2.0 * math.pi
    frame = _revolve_sketch_frame(part, feature)
    axis_point = params.get('axis_point') or (0.0, 0.0, 0.0)
    axis_dir = params.get('axis_dir') or (0.0, 0.0, 1.0)
    kwargs = dict(frame=frame, axis_point=axis_point, axis_dir=axis_dir)
    volume = _pappus_volume_si(points, sweep, **kwargs)
    thin_si = params.get('thin_si')
    if thin_si is None:
        return volume
    try:
        wall = float(thin_si)
    except (TypeError, ValueError):
        return volume
    if wall <= 0.0:
        return volume
    inner = offset_closed_polyline(points, wall)
    return volume - _pappus_volume_si(inner, sweep, **kwargs)


def revolve_is_partial(params) -> bool:
    """True when the authored sweep is an open sector (caps exist)."""
    angle = revolve_sweep_angle_rad(params)
    if angle is None:
        return False
    return _REVOLVE_PARTIAL_EPS_RAD < angle < (2.0 * math.pi - _REVOLVE_PARTIAL_EPS_RAD)


def circular_pattern_step(params) -> float:
    """Radians between one circular-pattern instance and the next.

    **The one place that decides where a circular instance sits**, the
    third of these after ``linear_pattern_extent`` (#302) and
    ``circular_pattern_skips`` (#322), and written for the same reason:
    two call sites had each worked it out, and they disagreed.

    ``_apply_pattern_circular`` split on whether the sweep is a full
    revolution — ``angle / count`` when it is, ``angle / (count - 1)``
    when it is not — while ``expected._apply_pattern_transform`` used
    ``angle / count`` unconditionally. On a full revolution those agree,
    which is every circular pattern in ``examples/`` and why nothing
    caught it. On a **partial** sweep they do not: 180° over 4 instances
    is built at 60° steps and predicted at 45°, so the drawings binder
    looked for a hole 15°, 30° and 45° away from where the solid has one.

    The evaluator's convention is the one kept, because it is the one
    that builds: a partial sweep is *"evenly spaced across the sweep
    including endpoints"*, so the last instance lands exactly on
    ``angle``. Dividing by ``count`` there would stop short of the angle
    the caller asked for. A full revolution divides by ``count`` instead
    precisely because its endpoints coincide — ``angle / (count - 1)``
    would put the last instance on top of the seed.

    ``0.0`` for a pattern with nothing to step (one instance, or no
    sweep), which both callers already treat as "leave the seed alone".
    """
    import math

    try:
        angle = float(params.get('angle_rad') or 0.0)
        count = int(params.get('count') or 1)
    except (TypeError, ValueError):
        return 0.0

    if count <= 1 or abs(angle) < 1e-9:
        return 0.0

    if abs(angle - 2 * math.pi) < 1e-6:
        return angle / count
    return angle / max(count - 1, 1)


def circular_pattern_angles(params):
    """``(index, theta_rad)`` for each non-seed circular instance.

    Shared by the evaluator, the drawings binder and the feature BVH
    so a partial sweep, a skip list, or a future symmetric re-centre
    cannot be restated in three places. Index 0 (the seed) is omitted;
    skipped indices are omitted without renumbering.
    """
    try:
        count = int(params.get('count') or 1)
    except (TypeError, ValueError):
        return ()
    step = circular_pattern_step(params)
    if count <= 1 or abs(step) < 1e-12:
        return ()
    skip = circular_pattern_skips(params)
    return tuple((i, i * step) for i in range(1, count) if i not in skip)


def _subtree_identifiers(reg, part, feature_name: str, *, owner=None) -> list:
    """Every identifier a feature contributes, **its seed's included**.

    For a primitive feature that is the plain prefix match: ``Cut1`` and
    everything under ``Cut1.``.

    For a **pattern** it is that *plus the whole subtree of the feature
    it repeats*, and the addition is the defect this function was
    written to close. A pattern's own namespace holds instances 1..n-1;
    instance 0 is the seed, which keeps its own bare identifier and
    carries no pattern prefix. Matching on ``RowPattern`` alone therefore
    collected ``RowPattern.instance_1.Cut1.*`` and **not** ``Cut1.*``, so
    an outer pattern cloned one instance's names where it should have
    cloned two:

        BoltPattern.instance_1.RowPattern.instance_1.Cut1.wall   ← emitted
        BoltPattern.instance_1.Cut1.wall                         ← was not

    Measured on the five shipped parts that pattern a pattern
    (``mount_plate`` and four assembly plates): the file asks for four
    bolt holes, the evaluator built two, and the registry named **three**
    — three different numbers, all reachable
    (``docs/pattern-mirror-audit-2026-09-09.md``). The evaluator's half is
    ``FeatureEvaluator._flatten_pattern``; this is the naming half, and
    the two now compose the same product of the same factors.

    Recursive rather than one level deep, because nothing stops a third
    pattern, and depth-limited by the feature index: a chain that revisits
    a name stops rather than looping.
    """
    node = resolve_feature(part, feature_name, owner=owner)
    # The stem is the feature name when the name is unique, and
    # ``{name}.occ_{k}`` for a later repeated name. Collecting by
    # the stem keeps ``Rib`` from also taking ``Rib.occ_2.*``.
    stem = _stem(node) if node is not None else feature_name
    identifiers = identifiers_for_stem(
        [f.identifier for f in reg.all_faces()], stem)
    if node is None or node.kind not in (
            'pattern_linear', 'pattern_circular',
            'pattern_curve', 'pattern_sketch', 'pattern_fill'):
        return identifiers

    seed_name = (node.params or {}).get('feature')
    if not seed_name or seed_name == feature_name:
        return identifiers

    seen = set(identifiers)
    for identifier in _subtree_identifiers(reg, part, seed_name, owner=node):
        if identifier not in seen:
            seen.add(identifier)
            identifiers.append(identifier)
    return identifiers


def _pattern_propagate(reg, node, part, kind_label: str):
    """Common implementation for pattern_linear and pattern_circular.

    Reads ``node.params['feature']`` (the name of the feature being
    patterned) and the instance count. For a circular pattern that is
    ``count``; for a linear one it is the full ``count × count_2`` grid,
    via :func:`linear_pattern_extent`.
    """
    # The pattern features in current kenforma use 'feature' (singular)
    # for the patterned target; some future multi-feature patterns
    # might use 'features' (plural). Accept both.
    feat = node.params.get('feature')
    if feat is not None:
        feature_names = [feat]
    else:
        feature_names = node.params.get('features', [])

    if kind_label == 'pattern_linear':
        count_1, count_2 = linear_pattern_extent(node.params)
        total = count_1 * count_2
        skipped = frozenset()          # linear patterns have no skip list
    elif kind_label == 'pattern_circular':
        raw = node.params.get('count')
        total = int(raw) if raw else 0
        skipped = circular_pattern_skips(node.params)
    else:
        from kenforma.geometry.pattern_driven import driven_pattern_stations
        try:
            total = len(driven_pattern_stations(part, node))
        except (TypeError, ValueError):
            total = 0
        skipped = frozenset()
    if total <= 1:
        return   # nothing to namespace

    for feat_name in feature_names:
        # Find every face in the registry whose identifier starts with
        # this feature name. These are the faces that need cloning into
        # namespaced instances.
        source_identifiers = _subtree_identifiers(
            reg, part, feat_name, owner=node)
        for i in range(1, total):
            if i in skipped:
                # Named nothing, because the evaluator cut nothing.
                continue
            for src_id in source_identifiers:
                ns_id = f'{_stem(node)}.instance_{i}.{src_id}'
                src_face = reg.get(src_id)
                _add(reg, ns_id, src_face.created_by,
                      status=src_face.status)


# ── Booleans ──────────────────────────────────────────────────────────────────
#
# Difference retires faces the two operand prisms can prove are gone
# (``REMOVED``). Union retires faces proved welded inside the fused
# solid (``INTERIOR``), reusing ``_retire`` / ``_mark_fused_caps_interior``.
# Intersection retires faces proved outside the other operand
# (``REMOVED``), reusing ``_remove``. ``FaceStatus`` has no ``MERGED``
# member; a same-side coplanar contact stays ``ACTIVE``. Anything a
# proof cannot decide stays ``ACTIVE``.


def _prism_sign(direction, normal) -> float | None:
    """``+1`` along +normal, ``-1`` along -normal, or ``None``.

    Same dots as ``FeatureEvaluator._prism_sign``: parse the
    direction the way ``export.step._parse_axis_string`` does, then
    dot it with the sketch-plane normal. Above 0.5 is ``+1``. Below
    -0.5 is ``-1``. The evaluator falls back to ``+1`` when the
    string does not parse or the direction is off-axis
    (``|dot| <= 0.5``), including the ``'+Z'`` fallback it uses for
    ``'-X'`` on an XY sketch. This returns ``None`` there. A caller
    that would retire a face leaves it ACTIVE.

    ``_extrude_cap_offset_si``, ``_extrude_cap_records``,
    ``_extrude_axial_span`` and ``_feature_world_box`` still use the
    leading-minus rule. Those copies predate the difference proof;
    moving them here is a follow-up.
    """
    def axis_unit(value):
        # Matches ``_parse_axis_string``. A miss is ``None`` rather
        # than the evaluator's ``+1`` fallback.
        if not isinstance(value, str):
            try:
                x, y, z = float(value[0]), float(value[1]), float(value[2])
            except (TypeError, IndexError, ValueError):
                return None
            mag = (x * x + y * y + z * z) ** 0.5
            if mag < 1e-12:
                return None
            return (x / mag, y / mag, z / mag)
        text = value.strip()
        if '(' in text and text.endswith(')'):
            text = text[text.index('(') + 1:-1].strip().strip("'\"")
        sign = 1.0
        if text.startswith('+'):
            text = text[1:]
        elif text.startswith('-'):
            sign = -1.0
            text = text[1:]
        text = text.upper().strip()
        if text == 'X':
            return (sign, 0.0, 0.0)
        if text == 'Y':
            return (0.0, sign, 0.0)
        if text == 'Z':
            return (0.0, 0.0, sign)
        return None

    try:
        nx, ny, nz = float(normal[0]), float(normal[1]), float(normal[2])
    except (TypeError, ValueError, IndexError):
        return None
    vec = axis_unit(direction)
    if vec is None:
        return None
    dot = nx * vec[0] + ny * vec[1] + nz * vec[2]
    if dot > 0.5:
        return 1.0
    if dot < -0.5:
        return -1.0
    return None


def _extrude_prism(node, part):
    """A one-directional straight extrude as a prism, or ``None``.

    ``None`` is "this reader cannot prove anything about it" — a
    symmetric or ``up_to`` extrude, a draft, a thin wall, an annulus,
    an ellipse, a sketch with no frame, or a direction ``_prism_sign``
    will not read. Callers then leave every face ACTIVE. A wrong
    prism would retire a face that is still on the solid.

    The signed depth is ``depth * _prism_sign``. That is the
    evaluator's prism: ``'+Z'`` on a ``Pad.bottom`` sketch (normal
    −Z) travels against the normal, up into the pad.
    """
    if getattr(node, 'kind', None) != 'extrude':
        return None
    params = getattr(node, 'params', None) or {}
    if (params.get('symmetric') or params.get('up_to') is not None
            or params.get('draft_si') or params.get('thin')):
        return None
    from kenforma.geometry.sketch_frame import sketch_frame_for_node

    sketch_node = lookup_sketch(part, params.get('sketch'))
    frame = sketch_frame_for_node(sketch_node)
    profile = _extrude_cap_profile(node, part)
    if frame is None or profile is None or profile[0] not in ('polygon', 'disc'):
        return None
    try:
        depth = float(params['depth_si'])
    except (KeyError, TypeError, ValueError):
        return None
    if depth <= 0.0:
        return None
    sign = _prism_sign(params.get('direction', '+Z'), frame.normal)
    if sign is None:
        return None
    return {'frame': frame, 'profile': profile, 'signed': depth * sign}


def _normals_parallel(a, b) -> bool:
    """True when two unit normals share an axis, either sense."""
    return abs(sum(x * y for x, y in zip(a, b))) >= 1.0 - _FUSION_ALIGN


def _stations_on(prism, axis) -> tuple[float, float]:
    """``(lo, hi)`` of a prism's caps projected onto ``axis``."""
    origin = prism['frame'].origin
    normal = prism['frame'].normal
    along = sum(n * a for n, a in zip(normal, axis))
    s0 = sum(o * a for o, a in zip(origin, axis))
    s1 = s0 + prism['signed'] * along
    return (min(s0, s1), max(s0, s1))


def _map_uv(src, u: float, v: float, dst) -> tuple[float, float]:
    """Sketch ``(u, v)`` of ``src`` expressed in ``dst``'s UV.

    Goes through world space, so two planes that share a normal but
    not an origin — ``Pad.top``'s frame sits on the face centre, the
    pad's own sketch sits on the world origin — still compare.
    """
    world = tuple(
        src.origin[k] + u * src.ax_x[k] + v * src.ax_y[k]
        for k in range(3)
    )
    rel = tuple(world[k] - dst.origin[k] for k in range(3))
    return (
        sum(rel[k] * dst.ax_x[k] for k in range(3)),
        sum(rel[k] * dst.ax_y[k] for k in range(3)),
    )


def _reframe_profile(profile, src, dst):
    """``profile`` rewritten in ``dst`` UV, or ``None`` if unreadable."""
    if profile is None:
        return None
    kind = profile[0]
    if kind == 'polygon':
        return ('polygon', tuple(
            _map_uv(src, x, y, dst) for x, y in profile[1]
        ))
    if kind == 'disc':
        u, v = _map_uv(src, profile[1], profile[2], dst)
        return ('disc', u, v, profile[3])
    return None


def _dist_segment_segment(p0, p1, q0, q1) -> float:
    """Distance between two closed 2D segments.

    The clamped formula. A lower answer than the truth would let a
    face look farther from the solid than it is, and a too-far face
    is the one this module retires.
    """
    d1 = (p1[0] - p0[0], p1[1] - p0[1])
    d2 = (q1[0] - q0[0], q1[1] - q0[1])
    r = (p0[0] - q0[0], p0[1] - q0[1])
    a = d1[0] * d1[0] + d1[1] * d1[1]
    e = d2[0] * d2[0] + d2[1] * d2[1]
    f = d2[0] * r[0] + d2[1] * r[1]
    eps = 1e-18
    if a <= eps and e <= eps:
        return math.hypot(r[0], r[1])
    if a <= eps:
        return _dist_point_segment(p0[0], p0[1], q0, q1)
    if e <= eps:
        return _dist_point_segment(q0[0], q0[1], p0, p1)
    b = d1[0] * d2[0] + d1[1] * d2[1]
    c = d1[0] * r[0] + d1[1] * r[1]
    denom = a * e - b * b
    if denom > eps:
        s = max(0.0, min(1.0, (b * f - c * e) / denom))
    else:
        s = 0.0
    tnom = b * s + f
    if tnom < 0.0:
        t = 0.0
        s = max(0.0, min(1.0, -c / a if a > eps else 0.0))
    elif tnom > e:
        t = 1.0
        s = max(0.0, min(1.0, (b - c) / a if a > eps else 0.0))
    else:
        t = tnom / e
    cx = p0[0] + s * d1[0] - (q0[0] + t * d2[0])
    cy = p0[1] + s * d1[1] - (q0[1] + t * d2[1])
    return math.hypot(cx, cy)


def _dist_point_polygon(x: float, y: float, poly) -> float:
    """Distance to the filled polygon. Interior and boundary are 0."""
    if _point_on_or_in_ring(x, y, poly):
        return 0.0
    n = len(poly)
    best = float('inf')
    for i in range(n):
        best = min(best, _dist_point_segment(x, y, poly[i], poly[(i + 1) % n]))
    return best


def _point_in_open_polygon(x: float, y: float, poly) -> bool:
    """True when ``(x, y)`` is in the interior, not on the boundary.

    Boundary is not interior: two boxes that share a face do not
    overlap, and a shared face is the tangent case that stays
    ACTIVE. ``_FUSION_TOL_SI`` only absorbs unit round-trip.
    """
    if not _point_on_or_in_ring(x, y, poly):
        return False
    n = len(poly)
    for i in range(n):
        if _dist_point_segment(x, y, poly[i], poly[(i + 1) % n]) <= _FUSION_TOL_SI:
            return False
    return True


def _polygons_overlap_area(a, b) -> bool:
    """True when two simple polygons have intersecting interiors."""
    if any(_point_in_open_polygon(x, y, b) for x, y in a):
        return True
    if any(_point_in_open_polygon(x, y, a) for x, y in b):
        return True
    n_a, n_b = len(a), len(b)
    for i in range(n_a):
        a0, a1 = a[i], a[(i + 1) % n_a]
        for j in range(n_b):
            if _segments_properly_cross(a0, a1, b[j], b[(j + 1) % n_b]):
                return True
    return False


def _polygons_separated(a, b, margin: float) -> bool:
    """True when the filled polygons stay at least ``margin`` apart."""
    for x, y in a:
        if _dist_point_polygon(x, y, b) < margin:
            return False
    for x, y in b:
        if _dist_point_polygon(x, y, a) < margin:
            return False
    n_a, n_b = len(a), len(b)
    for i in range(n_a):
        a0, a1 = a[i], a[(i + 1) % n_a]
        for j in range(n_b):
            if _dist_segment_segment(a0, a1, b[j], b[(j + 1) % n_b]) < margin:
                return False
    return True


def _profile_relation(child, host) -> str | None:
    """``'overlap'``, ``'separated'``, ``'tangent'``, or ``None``.

    ``separated`` clears ``_CONSUMED_MARGIN_SI``. ``tangent`` is
    contact the margin will not call either overlap or a gap — the
    answer that must not retire a face. ``None`` is unreadable.
    """
    if child is None or host is None:
        return None
    if child[0] == 'polygon' and host[0] == 'polygon':
        a, b = child[1], host[1]
        if len(a) < 3 or len(b) < 3:
            return None
        if _polygons_overlap_area(a, b):
            return 'overlap'
        if _polygons_separated(a, b, _CONSUMED_MARGIN_SI):
            return 'separated'
        return 'tangent'
    if child[0] == 'disc' and host[0] == 'polygon':
        return _disc_polygon_relation(child[1], child[2], child[3], host[1])
    if child[0] == 'polygon' and host[0] == 'disc':
        return _disc_polygon_relation(host[1], host[2], host[3], child[1])
    if child[0] == 'disc' and host[0] == 'disc':
        gap = math.hypot(child[1] - host[1], child[2] - host[2])
        reach = child[3] + host[3]
        if gap < reach - _FUSION_TOL_SI:
            return 'overlap'
        if gap >= reach + _CONSUMED_MARGIN_SI:
            return 'separated'
        return 'tangent'
    return None


def _disc_polygon_relation(cx, cy, radius, poly) -> str | None:
    if len(poly) < 3 or radius <= 0.0:
        return None
    dist = _dist_point_polygon(cx, cy, poly)
    if _point_on_or_in_ring(cx, cy, poly):
        return 'overlap'
    if dist < radius - _FUSION_TOL_SI:
        return 'overlap'
    if dist >= radius + _CONSUMED_MARGIN_SI:
        return 'separated'
    return 'tangent'


def _prism_interiors_meet(a, b):
    """Whether two prisms' interiors meet.

    ``False`` is proved disjoint, including a shared end plane
    (the boss stacked on ``Pad.top``). ``True`` is a proved
    overlap. ``None`` is tangent contact or an axis this will not
    compare. ``None`` alone retires nothing; a later per-face
    proof may still retire a face that clears the other solid.
    """
    if not _normals_parallel(a['frame'].normal, b['frame'].normal):
        return None
    axis = b['frame'].normal
    a_lo, a_hi = _stations_on(a, axis)
    b_lo, b_hi = _stations_on(b, axis)
    if min(a_hi, b_hi) - max(a_lo, b_lo) <= _FUSION_TOL_SI:
        return False
    relation = _profile_relation(
        _reframe_profile(a['profile'], a['frame'], b['frame']),
        b['profile'],
    )
    if relation == 'overlap':
        return True
    if relation == 'separated':
        return False
    return None


def _extrude_patches(prism):
    """``(suffix, patch)`` for the faces ``propagate_extrude`` names.

    A patch is the face, not the solid: a cap is one station, a
    side is the profile edge swept between the caps, a lateral is
    the cylinder. Suffixes match the registry (``top``, ``bottom``,
    ``side_i``, ``lateral``).
    """
    frame = prism['frame']
    profile = prism['profile']
    # The sketch plane is t = 0, which is ``bottom`` even when the
    # extrude runs backwards. ``_stations_on`` would sort those and
    # swap the names.
    origin_s = sum(o * n for o, n in zip(frame.origin, frame.normal))
    far_s = origin_s + prism['signed']
    patches = [
        ('bottom', {'kind': 'cap', 's': origin_s,
                    'profile': profile, 'frame': frame}),
        ('top', {'kind': 'cap', 's': far_s,
                 'profile': profile, 'frame': frame}),
    ]
    lo, hi = min(origin_s, far_s), max(origin_s, far_s)
    if profile[0] == 'polygon':
        pts = profile[1]
        n = len(pts)
        for i in range(n):
            patches.append((f'side_{i}', {
                'kind': 'wall',
                'p0': pts[i],
                'p1': pts[(i + 1) % n],
                'frame': frame,
                's_lo': lo,
                's_hi': hi,
            }))
    elif profile[0] == 'disc':
        patches.append(('lateral', {
            'kind': 'lateral',
            'cx': profile[1],
            'cy': profile[2],
            'r': profile[3],
            'frame': frame,
            's_lo': lo,
            's_hi': hi,
        }))
    return patches


def _region_separated(profile, host_profile) -> bool:
    """True when two coplanar regions clear ``_CONSUMED_MARGIN_SI``."""
    return _profile_relation(profile, host_profile) == 'separated'


def _segment_clear_of_profile(p0, p1, profile, margin: float) -> bool:
    """True when the segment misses ``profile`` by at least ``margin``."""
    if profile[0] == 'polygon':
        poly = profile[1]
        if _point_on_or_in_ring(p0[0], p0[1], poly):
            return False
        if _point_on_or_in_ring(p1[0], p1[1], poly):
            return False
        if (_dist_point_polygon(p0[0], p0[1], poly) < margin
                or _dist_point_polygon(p1[0], p1[1], poly) < margin):
            return False
        n = len(poly)
        for i in range(n):
            if _dist_segment_segment(p0, p1, poly[i], poly[(i + 1) % n]) < margin:
                return False
        return True
    if profile[0] == 'disc':
        return _dist_point_segment(
            profile[1], profile[2], p0, p1,
        ) >= profile[3] + margin
    return False


def _patch_strictly_outside(patch, prism) -> bool:
    """True when ``patch`` misses ``prism`` by ``_CONSUMED_MARGIN_SI``.

    A tangent face — flush with the solid, or kissing it — returns
    False. That face stays ACTIVE.
    """
    if not _normals_parallel(patch['frame'].normal, prism['frame'].normal):
        return False
    axis = prism['frame'].normal
    lo, hi = _stations_on(prism, axis)
    margin = _CONSUMED_MARGIN_SI
    kind = patch['kind']
    if kind == 'cap':
        # ``patch['s']`` is along the patch normal. Project it onto
        # the prism axis so an anti-parallel tool still compares.
        own = patch['frame'].normal
        origin_s = sum(o * n for o, n in zip(patch['frame'].origin, own))
        along = sum(n * a for n, a in zip(own, axis))
        s_on_axis = (
            sum(o * a for o, a in zip(patch['frame'].origin, axis))
            + (patch['s'] - origin_s) * along
        )
        if s_on_axis <= lo - margin or s_on_axis >= hi + margin:
            return True
        reframed = _reframe_profile(
            patch['profile'], patch['frame'], prism['frame'])
        return _region_separated(reframed, prism['profile'])
    if kind in ('wall', 'lateral'):
        span_lo, span_hi = _patch_span_on(patch, axis)
        if span_hi <= lo - margin or span_lo >= hi + margin:
            return True
        host = prism['profile']
        if kind == 'wall':
            p0 = _map_uv(patch['frame'], patch['p0'][0], patch['p0'][1],
                         prism['frame'])
            p1 = _map_uv(patch['frame'], patch['p1'][0], patch['p1'][1],
                         prism['frame'])
            return _segment_clear_of_profile(p0, p1, host, margin)
        centre = _map_uv(patch['frame'], patch['cx'], patch['cy'],
                         prism['frame'])
        return _profile_relation(
            ('disc', centre[0], centre[1], patch['r']), host,
        ) == 'separated'
    return False


def _patch_span_on(patch, axis) -> tuple[float, float]:
    """A wall or lateral's axial span projected onto ``axis``."""
    own = patch['frame'].normal
    origin_s = sum(o * n for o, n in zip(patch['frame'].origin, own))
    along = sum(n * a for n, a in zip(own, axis))
    base = sum(o * a for o, a in zip(patch['frame'].origin, axis))

    def project(station: float) -> float:
        t = station - origin_s
        return base + t * along

    a, b = project(patch['s_lo']), project(patch['s_hi'])
    return (min(a, b), max(a, b))


def _region_contained(child, host) -> bool:
    """True when ``child`` is proved inside ``host`` (boundary counts).

    A concave polygon host is refused, the same way
    ``_segment_inside_profile`` refuses one. A notch that only
    touches the child at corners still leaves a rib of the cap on
    the solid, and the older crossing test compares an area product
    with a length tolerance, so that answer also moves between
    millimetres and metres. Doubt leaves the cap ACTIVE.
    ``_polygon_in_polygon`` itself is unchanged; tightening it is a
    follow-up.
    """
    if host is not None and host[0] == 'polygon':
        points = host[1] if len(host) > 1 else ()
        if not _polygon_is_convex(points):
            return False
    return _profile_contained(child, host)


def _segment_inside_profile(p0, p1, profile) -> bool:
    """True when the whole segment lies inside ``profile`` by the margin."""
    margin = _CONSUMED_MARGIN_SI
    if profile[0] == 'polygon':
        poly = profile[1]
        # Half-planes lie. A concave host can report a point in the
        # hull and outside the polygon, which is the unsafe direction.
        if not _polygon_is_convex(poly):
            return False
        return (_point_in_convex(p0[0], p0[1], poly, margin)
                and _point_in_convex(p1[0], p1[1], poly, margin))
    if profile[0] == 'disc':
        return (
            math.hypot(p0[0] - profile[1], p0[1] - profile[2])
            <= profile[3] - margin
            and math.hypot(p1[0] - profile[1], p1[1] - profile[2])
            <= profile[3] - margin
        )
    return False


def _patch_strictly_inside(patch, prism) -> bool:
    """True when ``patch`` lies inside ``prism`` by the consumed margin.

    On the boundary is not inside. A base face the tool only kisses
    stays ACTIVE. A lateral against a disc host uses
    ``|c−C| + r ≤ R − _CONSUMED_MARGIN_SI`` so a coaxial
    same-radius pin stays ACTIVE.
    """
    if not _normals_parallel(patch['frame'].normal, prism['frame'].normal):
        return False
    axis = prism['frame'].normal
    lo, hi = _stations_on(prism, axis)
    margin = _CONSUMED_MARGIN_SI
    if patch['kind'] == 'cap':
        own = patch['frame'].normal
        origin_s = sum(o * n for o, n in zip(patch['frame'].origin, own))
        along = sum(n * a for n, a in zip(own, axis))
        s_on_axis = sum(o * a for o, a in zip(patch['frame'].origin, axis)) \
            + (patch['s'] - origin_s) * along
        if not (lo + margin < s_on_axis < hi - margin):
            return False
        reframed = _reframe_profile(
            patch['profile'], patch['frame'], prism['frame'])
        return _region_contained(reframed, prism['profile'])
    if patch['kind'] in ('wall', 'lateral'):
        span_lo, span_hi = _patch_span_on(patch, axis)
        if not (span_lo >= lo + margin and span_hi <= hi - margin):
            return False
        if patch['kind'] == 'wall':
            p0 = _map_uv(patch['frame'], patch['p0'][0], patch['p0'][1],
                         prism['frame'])
            p1 = _map_uv(patch['frame'], patch['p1'][0], patch['p1'][1],
                         prism['frame'])
            return _segment_inside_profile(p0, p1, prism['profile'])
        centre = _map_uv(patch['frame'], patch['cx'], patch['cy'],
                         prism['frame'])
        host = prism['profile']
        # Same-side contact stays ACTIVE. A disc equal to the host
        # disc coincides with the host lateral; ``_region_contained``
        # counts the boundary, so that pin would be a false INTERIOR.
        # The consumed margin is the same test a wall already uses.
        if host is not None and host[0] == 'disc':
            dist = math.hypot(centre[0] - host[1], centre[1] - host[2])
            return dist + patch['r'] <= host[3] - margin
        disc = ('disc', centre[0], centre[1], patch['r'])
        return _region_contained(disc, host)
    return False


def _prefixed_identifiers(reg, feature_name: str) -> list[str]:
    """Face ids that feature owns. ``Pad`` does not match ``PadExtra``.

    ``feature_name`` is the face stem: the bare name when it is
    unique, ``{name}.occ_{k}`` for a later repeated name. The
    ``occ_`` exclusion is what stops the first ``Rib`` from also
    owning ``Rib.occ_2.*``. A part with no repeated names has no
    ``occ_`` segment, so the ids are the prefix match this
    function has always returned.
    """
    prefix = feature_name + '.'
    return [
        ident for ident in identifiers_for_stem(
            [face.identifier for face in reg.all_faces()], feature_name)
        if ident.startswith(prefix)
    ]


def _cap_outward(prism, suffix):
    """Unit outward for an extrude cap, or ``None``."""
    if suffix not in ('top', 'bottom'):
        return None
    normal = prism['frame'].normal
    sense = 1.0 if prism['signed'] > 0.0 else -1.0
    if suffix == 'bottom':
        sense = -sense
    return (sense * normal[0], sense * normal[1], sense * normal[2])


def _patch_station_on(patch, axis) -> float:
    """A cap's station projected onto ``axis``."""
    own = patch['frame'].normal
    origin_s = sum(o * n for o, n in zip(patch['frame'].origin, own))
    along = sum(n * a for n, a in zip(own, axis))
    return (
        sum(o * a for o, a in zip(patch['frame'].origin, axis))
        + (patch['s'] - origin_s) * along
    )


def _cap_interface_weld(suffix, patch, own_prism, other_prism) -> bool:
    """True when ``patch`` is a contained opposing-normal weld.

    The fused-cap helpers compare profiles in each sketch's own UV
    and miss a ``plane_from_face`` boss (first-hour ``Boss.bottom``).
    The prism reader remaps through world space. Same-side contact
    is a merge, not a weld, and returns False. A false weld would
    retire a face that is still on the solid.
    """
    if patch['kind'] != 'cap':
        return False
    if not _normals_parallel(patch['frame'].normal, other_prism['frame'].normal):
        return False
    axis = other_prism['frame'].normal
    lo, hi = _stations_on(other_prism, axis)
    station = _patch_station_on(patch, axis)
    if (abs(station - lo) > _FUSION_TOL_SI
            and abs(station - hi) > _FUSION_TOL_SI):
        return False
    reframed = _reframe_profile(
        patch['profile'], patch['frame'], other_prism['frame'])
    if not _region_contained(reframed, other_prism['profile']):
        return False
    own_out = _cap_outward(own_prism, suffix)
    other_out = None
    for other_suffix, other_patch in _extrude_patches(other_prism):
        if other_patch['kind'] != 'cap':
            continue
        if abs(_patch_station_on(other_patch, axis) - station) > _FUSION_TOL_SI:
            continue
        other_out = _cap_outward(other_prism, other_suffix)
        break
    if own_out is None or other_out is None:
        return False
    return sum(a * b for a, b in zip(own_out, other_out)) <= -1.0 + _FUSION_ALIGN


def _boolean_operand_features(node, part):
    """Resolved operand nodes, or ``None`` when any name is missing.

    ``None`` is "do not decide": a missing seed would make a guessed
    mark, and a false ``REMOVED`` / ``INTERIOR`` is the expensive
    direction. Callers leave every face ``ACTIVE``.
    """
    names = boolean_operand_names(node)
    if len(names) < 2:
        return None
    features = []
    for name in names:
        feat = resolve_feature(part, str(name), owner=node)
        if feat is None:
            return None
        features.append(feat)
    return features


def propagate_union(reg, node, part):
    """Retire faces a union can prove are welded inside the solid.

    A face of one operand that lies strictly inside another operand
    becomes ``INTERIOR``. A stacked-sweep or stacked-extrude weld is
    the same ``INTERIOR`` ``_mark_fused_caps_interior`` and
    ``_mark_fused_extrude_caps_interior`` already prove; this
    function re-runs those helpers on the operands rather than
    writing a parallel weld check. ``FaceStatus`` has no ``MERGED``
    member, so a same-side coplanar contact stays ``ACTIVE``.
    Anything this cannot decide stays ``ACTIVE``. A false
    ``INTERIOR`` drops a name that might still be on the solid; a
    missed one leaves a ghost, which is the failure this function
    is allowed to keep.
    """
    features = _boolean_operand_features(node, part)
    if features is None:
        return

    for feat in features:
        kind = getattr(feat, 'kind', None)
        if kind == 'sweep':
            _mark_fused_caps_interior(reg, feat, part)
        elif kind == 'extrude':
            _mark_fused_extrude_caps_interior(reg, feat, part)

    records = [(_stem(feat), _extrude_prism(feat, part)) for feat in features]
    for i, (stem_a, prism_a) in enumerate(records):
        if prism_a is None:
            continue
        for j, (_, prism_b) in enumerate(records):
            if i == j or prism_b is None:
                continue
            meet = _prism_interiors_meet(prism_a, prism_b)
            patches = list(_extrude_patches(prism_a))
            inside = []
            for suffix, patch in patches:
                if meet is True and _patch_strictly_inside(patch, prism_b):
                    inside.append(suffix)
                elif _cap_interface_weld(suffix, patch, prism_a, prism_b):
                    inside.append(suffix)
            for suffix in inside:
                _retire(reg, f'{stem_a}.{suffix}', node.name)
            if meet is True and patches and len(inside) == len(patches):
                for identifier in _prefixed_identifiers(reg, str(stem_a)):
                    _retire(reg, identifier, node.name)


def propagate_intersection(reg, node, part):
    """Retire faces an intersection can prove lie outside.

    A face of one operand that lies strictly outside the other
    becomes ``REMOVED``. The wall that bounds the common solid
    stays ``ACTIVE``, under the name that operand's extrude already
    gave it. A tangent kiss, and any operand this cannot read,
    stays ``ACTIVE``. Disjoint interiors produce no solid — the
    evaluator refuses — and this function does not guess which
    names would have survived. A false ``REMOVED`` drops a name
    that might still be on the solid; a missed one leaves a ghost,
    which is the failure this function is allowed to keep.
    """
    features = _boolean_operand_features(node, part)
    if features is None:
        return

    records = [(_stem(feat), _extrude_prism(feat, part)) for feat in features]
    if any(prism is None for _stem, prism in records):
        return

    for i, (stem_a, prism_a) in enumerate(records):
        for j, (_, prism_b) in enumerate(records):
            if i == j:
                continue
            if _prism_interiors_meet(prism_a, prism_b) is not True:
                continue
            patches = list(_extrude_patches(prism_a))
            outside = [
                suffix for suffix, patch in patches
                if _patch_strictly_outside(patch, prism_b)
            ]
            for suffix in outside:
                _remove(reg, f'{stem_a}.{suffix}', node.name)
            if patches and len(outside) == len(patches):
                for identifier in _prefixed_identifiers(reg, str(stem_a)):
                    _remove(reg, identifier, node.name)

def propagate_difference(reg, node, part):
    """Retire faces a difference can prove are gone.

    Tool faces that lie outside the base become ``REMOVED``. Base
    faces that lie inside the tool become ``REMOVED``. The cavity
    wall cut from the tool — a face that meets the base interior —
    stays ``ACTIVE``, under the name the tool's own extrude gave
    it. Anything this cannot decide stays ``ACTIVE``. A false
    ``REMOVED`` drops a name that might still be on the solid; a
    missed one leaves a ghost, which is the failure this function
    is allowed to keep.

    The proof is the same shape as ``_mark_consumed_sides_removed``:
    two one-directional prisms, no OCC. A tool whose interior misses
    the base (the boss stacked on ``Pad.top``, ``difference(Pad,
    Boss)``) contributes no cavity, so every tool face is retired.
    A tool that only kisses the base along a side is tangent — not
    proved disjoint by the margin — and those faces stay. An
    imported (S1) operand has no prism this reader can build, so
    it is the unreadable case: both operands stay ACTIVE (the
    same "do not guess" rule as a missing seed). Union and
    intersection are not this function.
    """
    names = boolean_operand_names(node)
    if len(names) < 2:
        return
    base = resolve_feature(part, str(names[0]), owner=node)
    if base is None:
        return
    # Unique names: the stem is the name, so the ids below are the
    # strings this function has always removed.
    base_name = _stem(base)
    base_prism = _extrude_prism(base, part)
    if base_prism is None:
        return
    for tool_name in names[1:]:
        tool = resolve_feature(part, str(tool_name), owner=node)
        if tool is None:
            continue
        tool_name = _stem(tool)
        tool_prism = _extrude_prism(tool, part)
        if tool_prism is None:
            continue

        meet = _prism_interiors_meet(tool_prism, base_prism)
        # False retires every id the tool owns, including a derived name
        # such as a fillet sub-face. The seed compared here is the raw
        # prism, so those faces are outside with it.
        if meet is False:
            for identifier in _prefixed_identifiers(reg, str(tool_name)):
                _remove(reg, identifier, node.name)
            continue

        for suffix, patch in _extrude_patches(tool_prism):
            if _patch_strictly_outside(patch, base_prism):
                _remove(reg, f'{tool_name}.{suffix}', node.name)
        for suffix, patch in _extrude_patches(base_prism):
            if _patch_strictly_inside(patch, tool_prism):
                _remove(reg, f'{base_name}.{suffix}', node.name)


def propagate_rounding(reg, node, part):
    """A fillet or chamfer creates no names yet, and retires none.

    **Retires none, and that is the substantive half.** K1's outline §2:
    *"The neighbours' names survive unchanged, and that is the property
    worth stating loudly — ``Boss1.top`` is still ``Boss1.top`` after
    its corner is rounded, so a drawing that dimensioned it keeps
    working."* Rounding shrinks the faces either side of an edge; it
    does not replace them, so there is no ``SPLIT`` to record and
    nothing for this function to do to them. Measured on the built
    solid, not assumed: after a whole-face fillet of a box's top, all
    six registry names still bind and the four new faces are simply
    unclaimed. ``tests/test_propagation_fillet.py`` asserts it.

    **Creates ``<face>.side_<i>.<kind>``**, one per edge of the rounded
    face — ``Boss1.top.side_0.fillet``, ``Bore.top.side_2.chamfer``.
    Andrew's decision, and the reasoning behind it is the point of the
    spelling: ``i`` is the index of the ``side_<i>`` on the far side of
    that edge, which comes from the *profile* via
    ``_resolve_sketch_n_sides`` — the same source ``side_<i>`` itself
    comes from.

    The rejected alternative was the outline's ``<face>.edge_<N>.fillet``.
    ``NamedEdge``'s ``edge_<N>`` is ordered lexicographically by 3D start
    point, which is an OCC walk, and this registry is built pure-Python
    on a tier that has no OpenCASCADE. Those names would have meant one
    face on CI and a different one on a laptop — the failure the whole
    late-resolution decision exists to avoid — and would have given
    ``edge_<N>`` a second meaning besides.

    Names are emitted only where the edge set is derivable: the top or
    bottom face of an extrude whose profile is a closed polygon. A
    rounded ``lateral`` face, or one on a feature whose profile this
    module cannot count, gets no names rather than guessed ones — a
    guessed name binds to whatever scores best, and a datum anchored to
    a guess points at the wrong surface.

    Registered rather than left out so the kind is *handled*: an
    unregistered kind lands in ``reg._skipped_kinds``, which reads as
    "kenforma does not know what this feature does". Since K1 step 3
    that is false — the evaluator builds it, and the solid really
    changes. Being silent about names is a different statement from
    being ignorant of the feature, and only one of them is true.
    """
    from kenforma.geometry.rounding_select import (
        rounding_face_id, selected_side_indices,
    )

    selector = rounding_face_id(node.params or {}) or (
        node.params or {}).get('selector')
    if not selector or '.' not in selector:
        return None

    source_name, _, suffix = selector.rpartition('.')
    if suffix not in ('top', 'bottom'):
        # Only these have one edge per profile segment. A `lateral`
        # face's edge count depends on geometry this module cannot see.
        return None

    source = lookup_face_source(part, source_name)
    if source is None or source.kind != 'extrude':
        return None

    n_sides = _resolve_sketch_n_sides(source, part)
    if not n_sides:
        return None

    rail = 'chamfer' if node.kind == 'chamfer' else 'fillet'
    sides = selected_side_indices(part, node.params or {})
    if sides is None:
        for i in range(n_sides):
            _add(reg, f'{selector}.side_{i}.{rail}', node.name)
        # Whole-face means every edge of that face, and a hole that
        # opens onto the face brings its rim with it.
        for rim in _rim_suffixes(node, part, source, suffix):
            _add(reg, f'{selector}.{rim}.rim.{rail}', node.name)
        return None

    for i in sorted(sides):
        if 0 <= i < n_sides:
            _add(reg, f'{selector}.side_{i}.{rail}', node.name)
    return None


# ── Rounded rims where a hole opens onto a rounded face ───────────────────────

#: Half a micron, in SI metres. A cut's span has to *reach* the cap
#: plane to open onto it, and "reach" is an equality between two numbers
#: that came through a unit round-trip — the bracket's `Cut1` spans
#: exactly [0, 6.35] mm against a cap at 6.35 mm. Too tight and a
#: through hole stops being one; too loose and a blind hole ending just
#: short of the far face gains a rim it does not have. Well below any
#: real wall thickness, well above the round-trip noise.
_RIM_REACH_TOL_SI = 5e-7

#: A disc has to sit *clear* inside the host's outline, not merely
#: intersect it, before its rim is a closed circle on the cap. One
#: micron of clearance, for the same reason the tolerance above is what
#: it is: a hole tangent to the outline breaks the rim open and the
#: torus stops being one face.
_RIM_CLEARANCE_SI = 1e-6


def _outline_points(node, part):
    """A feature's closed outline in sketch coordinates (SI), or ``None``.

    Accepts **either spelling** of the same rectangle: one
    ``sk.polyline``, or a closed chain of ``sk.line`` calls. That
    matters here and nowhere else in this module —
    ``_mark_consumed_sides_removed`` only ever needed the polyline form,
    and ``resolve_extrude_side_plane`` deliberately handles only the
    chain — but a rim is a fact about the *host's outline*, and
    `examples/bracket.kenforma` spells its outline as four constrained
    lines while `examples/sae_manifold.kenforma` spells its as one
    polyline. Reading only one of the two would have named the rims on
    exactly one of the two shipped parts this exists for.

    An outline that contains ``sk.arc`` returns ``None``. Arc extent
    is a box question (``_outline_bounds``); a vertex ring would
    polygonise the bulge and feed false INTERIOR / rim / side names.
    Outlines without arcs take the same path they always did.

    Points come back in walk order for the chain, which is the same
    order ``side_<i>`` indexes, so the two derivations stay consistent.
    """
    points = _profile_points(node, part)
    if points:
        sketch_node = lookup_sketch(part, (node.params or {}).get('sketch'))
        sk = (sketch_node.params or {}).get('sketch') if sketch_node else None
        if sk is not None and getattr(sk, '_arcs', None):
            return None
        return list(points)

    sketch_node = lookup_sketch(part, (node.params or {}).get('sketch'))
    if sketch_node is None or getattr(sketch_node, 'kind', None) != 'sketch':
        return None
    sk = (sketch_node.params or {}).get('sketch')
    if sk is None:
        return None

    lines = getattr(sk, '_lines', None) or {}
    if not lines:
        return None
    for attr in ('_polylines', '_circles', '_ellipses', '_curves', '_arcs',
                 '_conics', '_parabolas'):
        if getattr(sk, attr, None):
            return None

    walk = _walk_closed_line_chain(lines)
    if walk is None or len(walk) < 3:
        return None

    first = lines[walk[0]]
    out = [(first.start._x_si, first.start._y_si),
           (first.end._x_si, first.end._y_si)]
    current = id(first.end)
    for name in walk[1:]:
        line = lines[name]
        nxt = line.end if id(line.start) == current else line.start
        out.append((nxt._x_si, nxt._y_si))
        current = id(nxt)
    # The walk closes on the first vertex; drop the repeat so the
    # polygon is a plain vertex ring like the polyline form.
    if len(out) > 3 and abs(out[-1][0] - out[0][0]) < 1e-12 \
            and abs(out[-1][1] - out[0][1]) < 1e-12:
        out.pop()
    return out


def _disc_inside_polygon(cx, cy, radius, points) -> bool:
    """Is the whole disc strictly inside the closed polygon ``points``?

    Both tests are needed and neither implies the other: the centre
    inside says the hole is on the face, and the edge clearance says the
    hole does not break out through the outline. A disc centred inside a
    thin plate can still cross an edge, and a disc entirely outside has
    every edge far away.
    """
    import math

    n = len(points)
    if n < 3:
        return False

    inside = False
    for i in range(n):
        (x0, y0), (x1, y1) = points[i], points[(i + 1) % n]
        if (y0 > cy) != (y1 > cy):
            t = (cy - y0) / (y1 - y0)
            if cx < x0 + t * (x1 - x0):
                inside = not inside
    if not inside:
        return False

    for i in range(n):
        (x0, y0), (x1, y1) = points[i], points[(i + 1) % n]
        dx, dy = x1 - x0, y1 - y0
        span = dx * dx + dy * dy
        if span <= 0.0:
            continue
        t = max(0.0, min(1.0, ((cx - x0) * dx + (cy - y0) * dy) / span))
        gap = math.hypot(cx - (x0 + t * dx), cy - (y0 + t * dy))
        if gap < radius + _RIM_CLEARANCE_SI:
            return False
    return True


def _pattern_of(feature_name: str, part, before):
    """The pattern node repeating ``feature_name``, or ``None``.

    ``before`` bounds the search the same way the caller does: a pattern
    after the rounding did not repeat anything the rounding saw.
    """
    for node in before:
        if node.kind not in (
                'pattern_linear', 'pattern_circular',
                'pattern_curve', 'pattern_sketch', 'pattern_fill'):
            continue
        params = node.params or {}
        names = ([params['feature']] if params.get('feature') is not None
                 else list(params.get('features') or ()))
        if feature_name in names:
            return node
    return None


def _pattern_instance_centres(pattern, part, cx, cy):
    """``[(index, x, y), ...]`` — where every instance's disc centre sits.

    Sketch-plane coordinates, with index 0 the seed at ``(cx, cy)``.
    Returns ``None`` for a pattern this cannot place, and the caller
    then names no rim for it rather than guessing at one.

    **Reads the shared definitions rather than restating them** —
    ``linear_pattern_extent``, ``linear_pattern_cell``,
    ``circular_pattern_skips`` and ``circular_pattern_step`` — which is
    the whole point of those four existing (#302, #310, #322, #335). A
    rim count worked out independently here is a rim count that would
    eventually disagree with the holes the evaluator cuts.
    """
    import math

    params = pattern.params or {}

    if pattern.kind == 'pattern_linear':
        count_1, count_2 = linear_pattern_extent(params)
        try:
            step_1 = float(params.get('spacing_si') or 0.0)
            step_2 = float(params.get('spacing_2_si') or 0.0)
        except (TypeError, ValueError):
            return None
        axis_1 = _axis_in_sketch_plane(params.get('direction'))
        axis_2 = _axis_in_sketch_plane(params.get('direction_2'))
        if (count_1 > 1 and axis_1 is None) or (count_2 > 1 and axis_2 is None):
            return None
        out = []
        for index in range(count_1 * count_2):
            i, j = linear_pattern_cell(index, count_1)
            x, y = cx, cy
            if i and axis_1:
                x += axis_1[0] * step_1 * i
                y += axis_1[1] * step_1 * i
            if j and axis_2:
                x += axis_2[0] * step_2 * j
                y += axis_2[1] * step_2 * j
            out.append((index, x, y))
        return out

    if pattern.kind != 'pattern_circular':
        return None

    # Every instance is the seed rotated about the pattern axis, and
    # `_apply_pattern_circular` rotates about an axis through the
    # **world origin** — which, for each of the three supported planes,
    # is a rotation about sketch (0, 0) in sketch coordinates.
    try:
        count = int(params.get('count') or 1)
    except (TypeError, ValueError):
        return None
    sense = _rotation_sense(params.get('axis', 'Z'), pattern, part)
    if sense is None:
        return None
    step = circular_pattern_step(params) * sense
    skipped = circular_pattern_skips(params)
    ou, ov = _pattern_axis_uv(params, pattern, part)
    if count <= 1 or step == 0.0:
        return [(0, cx, cy)]
    out = []
    for index in range(count):
        if index in skipped:
            continue
        angle = step * index
        cos, sin = math.cos(angle), math.sin(angle)
        dx, dy = cx - ou, cy - ov
        out.append((index, ou + dx * cos - dy * sin, ov + dx * sin + dy * cos))
    return out


def _rotation_sense(axis, pattern, part):
    """``+1``/``-1`` for a circular pattern that spins in the sketch
    plane, or ``None`` for one this cannot place.

    The axis has to be parallel to the sketch's *own* right-handed
    normal, ``ax_x × ax_y``, and the sign says which way round. Note
    that this is **not** ``frame.normal``: for an XZ sketch those differ
    — the frame reports world +Y because that is what the exporter
    builds, while ``ax_x × ax_y`` is −Y — and it is the cross product
    that governs which way a rotation carries sketch coordinates.
    ``kenforma/geometry/sketch_frame.py`` documents the discrepancy.
    """
    resolved = circular_pattern_axis(getattr(pattern, 'params', None) or {})
    if resolved is not None:
        _origin, vec = resolved
        sign = 1.0
    else:
        direction = {'X': (1.0, 0.0, 0.0), 'Y': (0.0, 1.0, 0.0),
                     'Z': (0.0, 0.0, 1.0)}
        text = str(axis or '').strip().upper()
        sign = -1.0 if text.startswith('-') else 1.0
        vec = direction.get(text.lstrip('+-'))
        if vec is None:
            return None            # a free vector or a (point, dir) pair

    feature = (pattern.params or {}).get('feature')
    node = resolve_feature(part, feature, owner=pattern) if feature else None
    sketch_node = lookup_sketch(
        part, ((node.params or {}).get('sketch') if node else None) or '')
    if sketch_node is None:
        return None
    frame = sketch_frame_for_node(sketch_node)
    if frame is None:
        return None

    ax, ay = frame.ax_x, frame.ax_y
    cross = (ax[1] * ay[2] - ax[2] * ay[1],
             ax[2] * ay[0] - ax[0] * ay[2],
             ax[0] * ay[1] - ax[1] * ay[0])
    dot = sum(c * v * sign for c, v in zip(cross, vec))
    if abs(abs(dot) - 1.0) > 1e-9:
        return None            # tilted out of the sketch plane
    return 1.0 if dot > 0 else -1.0


def _pattern_axis_uv(params, pattern, part):
    """Sketch-plane ``(u, v)`` of a circular pattern's axis point."""
    resolved = circular_pattern_axis(params)
    if resolved is None:
        return 0.0, 0.0
    origin, _direction = resolved
    if origin == (0.0, 0.0, 0.0):
        return 0.0, 0.0
    feature = (pattern.params or {}).get('feature')
    node = resolve_feature(part, feature, owner=pattern) if feature else None
    sketch_node = lookup_sketch(
        part, ((node.params or {}).get('sketch') if node else None) or '')
    if sketch_node is None:
        return origin[0], origin[1]
    frame = sketch_frame_for_node(sketch_node)
    if frame is None:
        return origin[0], origin[1]
    rel = (origin[0] - frame.origin[0],
           origin[1] - frame.origin[1],
           origin[2] - frame.origin[2])
    u = rel[0] * frame.ax_x[0] + rel[1] * frame.ax_x[1] + rel[2] * frame.ax_x[2]
    v = rel[0] * frame.ax_y[0] + rel[1] * frame.ax_y[1] + rel[2] * frame.ax_y[2]
    return u, v


def _axis_in_sketch_plane(direction):
    """``(u, v)`` for an axis string lying in the sketch plane, else None.

    Only the six signed principal directions, and only where the pair
    the sketch plane is spanned by can be read off directly. Anything
    else — a free vector, a tuple, ``None`` — is refused, because a
    direction this cannot resolve is an instance this cannot place.
    """
    table = {'+X': (1.0, 0.0), '-X': (-1.0, 0.0),
             '+Y': (0.0, 1.0), '-Y': (0.0, -1.0)}
    return table.get(str(direction or '').strip().upper())


def _rim_suffixes(rounding, part, host, cap) -> list:
    """Name fragments for every hole rim the rounding of ``cap`` rounds.

    ``[]`` unless every step below can be *proved* from the feature
    tree. This module has no OpenCASCADE — the kernel tier has none —
    so a rim it cannot prove is a rim it does not name, exactly as
    ``_mark_consumed_sides_removed`` refuses what it cannot prove. Sound
    rather than complete: a missed rim leaves the gap that was there
    before, while a false one names a torus that is not on the solid,
    which is the #302/#322/#374 failure this whole family is about.

    **The spelling**, and why. A rim's face belongs to two features at
    once — the cap it lies in and the hole that pierced it — so the
    identifier says both, cap first::

        Boss1.top.Cut1.rim.fillet                       # the seed hole
        Boss1.top.HolePattern.instance_2.Cut1.rim.fillet
        Block.top.InletPort_counterbore.rim.fillet      # not patterned

    Cap first because the rounding is what created the face and
    ``<face>.side_<i>.<kind>`` already reads that way; the hole's own
    identifier follows *unchanged*, including a pattern's
    ``instance_<i>`` and its seed's bare form, so anybody who can spell
    the hole can spell its rim by appending ``.rim.<kind>``. Nothing
    existing changes: this is added alongside ``side_<i>``, and the four
    side names on a rounded bracket cap are the same four they were.

    **What has to be provable.** The host's profile must be one closed
    polygon (the same gate ``side_<i>`` needs), and for each candidate
    hole: a single-circle profile, a sketch plane parallel to the host's,
    an axial span that *reaches* the cap plane, and a disc lying clear
    inside the host's outline. A patterned hole additionally needs every
    instance placed, through the four shared pattern definitions. A slot,
    an ellipse, a hole on a tilted plane, a pattern along a free vector —
    each names nothing and leaves the gap visible rather than guessed.
    """
    host_span = _extrude_axial_span(host, part)
    host_poly = _outline_points(host, part)
    if host_span is None or not host_poly:
        return []
    host_plane, host_lo, host_hi = host_span
    cap_z = host_hi if cap == 'top' else host_lo

    try:
        before = part._features[:part._features.index(rounding)]
    except ValueError:
        before = list(part._features)

    suffixes = []
    for cut in before:
        if getattr(cut, 'suppressed', False) or cut.kind != 'cut_extrude':
            continue
        disc = _circular_cut_disc(cut, part)
        cut_span = _extrude_axial_span(cut, part)
        if disc is None or cut_span is None:
            continue
        cut_plane, cut_lo, cut_hi = cut_span
        if cut_plane != host_plane:
            continue
        # Reaches the cap plane, so the hole opens onto it. A blind hole
        # stopping short of the far cap fails here and gains no rim
        # there — which is how `sae_manifold`'s port is a rim on
        # `Block.top` and nothing at all on `Block.bottom`.
        if not (cut_lo <= cap_z + _RIM_REACH_TOL_SI
                and cut_hi >= cap_z - _RIM_REACH_TOL_SI):
            continue

        cx, cy, radius = disc
        pattern = _pattern_of(cut.name, part, before)
        if pattern is None:
            centres = [(0, cx, cy)]
        else:
            centres = _pattern_instance_centres(pattern, part, cx, cy)
            if centres is None:
                continue

        for index, x, y in centres:
            if not _disc_inside_polygon(x, y, radius, host_poly):
                # Off the face, so it cut nothing there and rounded
                # nothing. The same reason a pattern instance that walks
                # off a plate is not named a wall.
                continue
            suffixes.append(_stem(cut) if index == 0
                            else f'{_stem(pattern)}.instance_{index}.{_stem(cut)}')
    return suffixes


# ── Reflection helpers (used by tests + diagnostics) ──────────────────────────

def _sync_feature_plugin_propagators() -> None:
    """Register propagators declared on feature plugins into ``_PROPAGATORS``."""
    from kenforma.features.registry import discover_features

    for spec in discover_features().values():
        if spec.propagate is not None and spec.kind not in _PROPAGATORS:
            _PROPAGATORS[spec.kind] = spec.propagate


_sync_feature_plugin_propagators()


def registered_kinds() -> set[str]:
    """Return the set of feature kinds that have propagators registered.

    Useful for tests verifying coverage of all kenforma feature kinds.
    """
    from kenforma.features.registry import discover_features

    kinds = set(_PROPAGATORS.keys())
    kinds.update(
        spec.kind for spec in discover_features().values()
        if spec.propagate is not None
    )
    return kinds
