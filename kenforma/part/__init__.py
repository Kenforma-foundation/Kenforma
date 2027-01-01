"""
kenforma.part
=============
The Part class — top-level container for the feature tree.

A Part holds:
- A unit system (ambient units for this file)
- A material declaration
- An ordered feature tree (sketches + solid features)
- Reference geometry (origin planes, axes)

The feature tree is the program. Executing it top-to-bottom
builds the 3D geometry through a sequence of operations.

Usage (matches the .kenforma file template)
-------------------------------------------
    from kenforma.part import Part
    from kenforma.units import UnitSystem, inch, degree
    from kenforma.color import ColorRegistry

    units = UnitSystem(length=inch, angle=degree)
    part  = Part(units=units)

    # The @part.sketch decorator creates named sketch functions
    @part.sketch(part.XY_plane)
    def bracket_profile(sk):
        A  = sk.point(0.0, 0.0, name='A')
        B  = sk.point(6.0, 0.0, name='B')
        C  = sk.point(6.0, 4.0, name='C')
        D  = sk.point(0.0, 4.0, name='D')
        L1 = sk.line(A, B, name='L1')
        L2 = sk.line(B, C, name='L2')
        L3 = sk.line(C, D, name='L3')
        L4 = sk.line(D, A, name='L4')
        sk.constrain(
            sk.coincident(A, sk.origin),
            sk.horizontal(L1), sk.vertical(L2),
            sk.length(L1) == 6.0,
            sk.length(L2) == 4.0,
        )
        return sk

    # Feature commands on sketches
    Boss1 = part.extrude(bracket_profile, depth=2.0)

    # Rigid placement of the finished solid (not a feature)
    part.set_pose(12.0 * inch, 0.0 * inch, 0.0 * inch, rz=15 * degree)
"""

from __future__ import annotations

import math
import weakref
from typing import Callable, Optional, Union

from kenforma.part._cut_extrude import (
    CUT_EXTRUDE_DRAFT_COLLAPSE,
    CUT_EXTRUDE_DRAFT_DIR,
    CUT_EXTRUDE_DRAFT_GE_90,
    CUT_EXTRUDE_MULTI_LOOP,
    CUT_EXTRUDE_OPEN_WITHOUT_THIN,
    CUT_EXTRUDE_THIN_DIR,
    CUT_EXTRUDE_THIN_DRAFT_NEEDS_CLOSED,
    CUT_EXTRUDE_THIN_GE_HALF_WIDTH,
    CUT_EXTRUDE_THIN_NONPOSITIVE,
    CUT_EXTRUDE_THIN_WITH_UP_TO,
)
from kenforma.part.feature_names import (
    AmbiguousFeatureName,
    DUPLICATE_FEATURE_NAME_SENTENCE,
    DuplicateFeatureNameWarning,
    FeatureNameError,
    OccurrenceFeatureIndex,
    ambiguous_name_message,
    consume_auto_name,
    next_auto_name,
    warn_duplicate_feature_name,
)

import pint

from kenforma.color import ColorRegistry, Palette
from kenforma.part.active import (
    NoActiveSolid,
    active_feature_nodes,
    force_full_registry_rebuild_enabled,
    in_source_run,
    note_dirty_part,
)
from kenforma.sketch import Sketch, SketchPlane
from kenforma.units import UnitSystem, Q_, meter, inch, degree


from kenforma.part._part_history_containers import (  # noqa: F401
    _FEATURE_NODE_COW_SKIP,
    _FREEZE_PARAMS,
    FrozenParamDict,
    FrozenParamList,
    _HistoryAwareChildren,
    _HistoryAwareParams,
    _feature_node_owner,
    _freeze_param_value,
    _freeze_params_enabled,
)
from kenforma.part._part_models import (  # noqa: F401
    CoordinateSystem,
    FeatureNode,
    FeatureStatus,
    Material,
    ReferenceAxis,
    ReferencePlane,
    ReferencePoint,
    _Axes,
)
from kenforma.part._part_convenience_api import PartConvenienceMixin
from kenforma.parameters import PartParamMixin
from kenforma.part._part_face_planes import (  # noqa: F401
    PartFacePlanesMixin,
    _as_context_handle,
)
from kenforma.part._part_loft_guides import PartLoftGuidesMixin
from kenforma.part._part_profile_checks import PartProfileChecksMixin
from kenforma.part._part_ref_datums import PartRefDatumsMixin
from kenforma.part._part_ref_geom_io import PartRefGeomIOMixin
from kenforma.part._part_ref_planes import PartRefPlanesMixin
from kenforma.part._part_rollback_copy import PartRollbackCopyMixin
from kenforma.geometry.subd_cage import SubDCage  # noqa: F401
from kenforma.part._part_subd_api import PartSubdMixin
from kenforma.part._part_undo_core import (  # noqa: F401
    PartUndoCoreMixin,
    _RestoreCandidate,
    _copy_pose,
    _preserve_config_ids,
)
from kenforma.part._part_undo_groups import (  # noqa: F401
    PartUndoGroupsMixin,
    _UndoGroup,
)






RIGID_POSE_REFUSAL = (
    "Part.set_pose refuses a non-rigid transform (scale or shear). "
    "The linear block must satisfy ‖RᵀR − I‖∞ ≤ 1e-9 and det R > 0."
)

POSE_FINITE_REFUSAL = (
    "Part.set_pose transform must be finite."
)

POSE_TRANSLATION_REFUSAL = (
    "Part.set_pose refuses a translation with |t| > 1e3 m."
)

EXTRUDE_DEPTH_WITH_DEPTH_1 = (
    "Part.extrude refuses depth combined with depth_1."
)
EXTRUDE_DEPTH_WITH_DEPTH_2 = (
    "Part.extrude refuses depth combined with depth_2."
)
EXTRUDE_SYMMETRIC_WITH_DEPTH_1 = (
    "Part.extrude refuses symmetric combined with depth_1."
)
EXTRUDE_SYMMETRIC_WITH_DEPTH_2 = (
    "Part.extrude refuses symmetric combined with depth_2."
)
EXTRUDE_NEGATIVE_DEPTH_1 = (
    "Part.extrude refuses a negative depth_1."
)
EXTRUDE_NEGATIVE_DEPTH_2 = (
    "Part.extrude refuses a negative depth_2."
)
EXTRUDE_NONPOSITIVE_TWO_SIDED = (
    "Part.extrude refuses a non-positive two-sided depth."
)

REVOLVE_SWEEP_EXCEEDS_360 = (
    "Part.revolve refuses angle + angle2 greater than 360 degrees."
)
REVOLVE_NONPOSITIVE_THIN = (
    "Part.revolve refuses a non-positive thin."
)
REVOLVE_PROFILE_CROSSES_AXIS = (
    "Part.revolve refuses a profile that crosses the rotation axis."
)
REVOLVE_NEGATIVE_ANGLE2 = (
    "Part.revolve refuses a negative angle2."
)
REVOLVE_THIN_NEEDS_POLYLINE = (
    "Part.revolve refuses thin unless the profile is exactly one closed polyline."
)
REVOLVE_THIN_COLLAPSES_PROFILE = (
    "Part.revolve refuses a thin that collapses or self-intersects the profile."
)

from kenforma.part._extrude_up_to import (
    CUT_EXTRUDE_DEPTH_WITH_UP_TO,
    CUT_EXTRUDE_FACE_NOT_REACHED,
    CUT_EXTRUDE_MULTIPLE_UP_TO,
    CUT_EXTRUDE_NEGATIVE_OFFSET_BEYOND_TARGET,
    CUT_EXTRUDE_NONPLANAR_UP_TO_FACE,
    CUT_EXTRUDE_NONPERPENDICULAR_UP_TO_FACE,
    CUT_EXTRUDE_OFFSET_WITHOUT_UP_TO,
    CUT_EXTRUDE_SYMMETRIC_WITH_UP_TO,
    CUT_EXTRUDE_UP_TO_BODY_NEEDS_OCC,
    CUT_EXTRUDE_UP_TO_BODY_NONPLANAR,
    CUT_EXTRUDE_UP_TO_BODY_NONPERPENDICULAR,
    CUT_EXTRUDE_UP_TO_BODY_NOT_SINGLE_PLANE,
    CUT_EXTRUDE_UP_TO_BODY_PROFILE_INSIDE,
    CUT_EXTRUDE_ZERO_DEPTH,
    EXTRUDE_DEPTH_WITH_UP_TO,
    EXTRUDE_FACE_NOT_REACHED,
    EXTRUDE_MULTIPLE_UP_TO,
    EXTRUDE_NEGATIVE_OFFSET_BEYOND_TARGET,
    EXTRUDE_NONPLANAR_UP_TO_FACE,
    EXTRUDE_NONPERPENDICULAR_UP_TO_FACE,
    EXTRUDE_OFFSET_WITHOUT_UP_TO,
    EXTRUDE_SYMMETRIC_WITH_UP_TO,
    EXTRUDE_UP_TO_BODY_NEEDS_OCC,
    EXTRUDE_UP_TO_BODY_NONPLANAR,
    EXTRUDE_UP_TO_BODY_NONPERPENDICULAR,
    EXTRUDE_UP_TO_BODY_NOT_SINGLE_PLANE,
    EXTRUDE_UP_TO_BODY_PROFILE_INSIDE,
)

#: Absolute SI metres. ×1000 into OCC mm; above this the rounding
#: step exceeds OCC's 1e-7 mm tolerance.
POSE_TRANSLATION_BOUND_M = 1e3


def require_rigid_pose(transform):
    """Raise ``FeatureBuildError`` unless ``transform`` is a rigid 4×4.

    Finite first: a NaN or inf anywhere refuses, including the
    translation column, with :data:`POSE_FINITE_REFUSAL` (not
    :data:`RIGID_POSE_REFUSAL`). Rigid means the linear block is a
    proper rotation (``‖RᵀR − I‖∞ ≤ 1e-9`` and ``det R > 0``) and
    the last row is ``[0, 0, 0, 1]``. Every comparison is written
    so NaN fails it. ``|t|`` must be ≤ 1e3 m. A near-identity matrix
    (``allclose`` at 1e-12) snaps to exact ``I``. The 6-vector form
    of ``Part.set_pose`` builds such a matrix; this guard is the
    refusal for a matrix argument and for a mutated ``_pose``.
    """
    import numpy as np
    from kenforma.export.step import FeatureBuildError

    try:
        T = np.asarray(transform, dtype=float)
    except (TypeError, ValueError) as exc:
        raise FeatureBuildError(
            "Part.set_pose transform must be a 4×4 rigid matrix."
        ) from exc
    if T.shape != (4, 4):
        raise FeatureBuildError(
            "Part.set_pose transform must be a 4×4 rigid matrix."
        )
    if not np.all(np.isfinite(T)):
        raise FeatureBuildError(POSE_FINITE_REFUSAL)
    R = T[:3, :3]
    residual = R.T @ R - np.eye(3)
    max_res = float(np.max(np.abs(residual)))
    det = float(np.linalg.det(R))
    last_row_err = float(np.max(np.abs(
        T[3] - np.array([0.0, 0.0, 0.0, 1.0]))))
    # NaN fails each of these (``not (x <= tol)`` / ``not (det > 0)``).
    if not (max_res <= 1e-9) or not (det > 0.0) or not (last_row_err <= 1e-9):
        raise FeatureBuildError(RIGID_POSE_REFUSAL)
    t_abs = float(np.max(np.abs(T[:3, 3])))
    if not (t_abs <= POSE_TRANSLATION_BOUND_M):
        raise FeatureBuildError(POSE_TRANSLATION_REFUSAL)
    if np.allclose(T, np.eye(4), atol=1e-12):
        return np.eye(4, dtype=np.float64)
    return np.array(T, dtype=np.float64, copy=True)


def _as_pose_matrix(value):
    """A 4×4 ndarray when ``value`` is a matrix, else None."""
    import numpy as np
    if isinstance(value, pint.Quantity):
        return None
    try:
        arr = np.asarray(value, dtype=float)
    except (TypeError, ValueError):
        return None
    if getattr(arr, 'ndim', None) == 2 and arr.shape == (4, 4):
        return arr
    return None





# Public Part methods that register a feature. ``_register_feature``
# stamps the outermost one on the node. Nested helpers
# (``_cut_hole_circle``, ``_round_edges_of_face``) are not in this
# set, so a bore cut made by ``hole`` is ``hole``, not ``cut_extrude``.
#: Written on ``Part.to_dict`` when the dump needs a newer reader.
#: ``1`` is user datums or a circular pattern on a user axis.
#: ``2`` is a ``sketch_3d`` feature (structured dump, not a repr),
#: or ``snap_hook`` / ``lip_groove`` / ``mounting_boss`` / ``vent``.
#: ``3`` is a sketch that
#: carries replace-entity aliases. ``4`` is a sketch picture.
#: ``5`` is a reader-gate marker for a dump that carries
#: ``derived_sketch``: a version-4 reader refuses. This reader
#: does not rebuild a Part from that JSON dump (no ``Part.from_dict``).
#: ``6`` is an external reference. ``7`` is a sketch that holds
#: ``infinite_line`` or ``close_to_model``. This reader refuses
#: a dump whose ``min_reader`` is greater than this version.
#: Already-released readers do not see the key: they drop a
#: user-axis pattern with a warning (the ``ValueError`` path in
#: ``parse_axis_string``) and a ``.kenforma`` that calls
#: ``reference_axis`` fails outright. A dump with ``sketch_3d``
#: writes ``min_reader`` 2 so a version-1 reader refuses rather
#: than loading the part without its path. A dump with
#: replacements writes ``min_reader`` 3 so a version-2 reader
#: refuses rather than dropping the aliases. A dump with a
#: sketch picture writes ``min_reader`` 4 so a version-3 reader
#: refuses rather than dropping the underlay. A dump with
#: ``derived_sketch`` writes ``min_reader`` 5 so a version-4
#: reader refuses rather than loading the part without the
#: linked profile. A dump with an external reference writes
#: ``min_reader`` 6 so a version-5 reader refuses rather than
#: loading the part without the links. A dump with
#: ``infinite_line`` or ``close_to_model`` writes ``min_reader``
#: 7 so a version-6 reader refuses rather than silently dropping
#: the line and the constraints that name it. A dump with
#: ``fillet_variable`` writes ``min_reader`` 8 so a version-7
#: reader refuses rather than skipping the kind. Surface kinds
#: (``surface_extrude``, ``surface_revolve``, ``knit``,
#: ``replace_face``) are deliberately ungated: an older reader
#: has no ``Part.surface_revolve``, so ``exec`` of the
#: ``.kenforma`` raises AttributeError and stores no feature. A
#: bump would only rewrite dumps that stay byte-identical today.
#: Parts without those features omit the key, so their dumps
#: stay byte-identical to the pre-API form.
PART_READER_DATUMS = 1
PART_READER_SKETCH3D = 2
PART_READER_REPLACE = 3
PART_READER_PICTURE = 4
PART_READER_DERIVED_SKETCH = 5
PART_READER_EXTERNAL = 6
PART_READER_INFINITE_LINE = 7
PART_READER_FILLET_VARIABLE = 8
PART_READER_VERSION = 8


def dump_min_reader(part) -> int | None:
    """Minimal ``min_reader`` for ``part.to_dict``, or ``None`` to omit.

    The value is the max of the feature readers used. ``8`` when
    ``fillet_variable`` is present. ``7`` when a
    sketch holds ``infinite_line`` or ``close_to_model``. ``6`` when
    an external reference is present. ``5`` is a
    refusal marker for older readers when ``derived_sketch`` is
    present (this reader does not reload a Part from that JSON).
    ``4`` when a sketch carries a picture, ``3`` when a sketch
    carries replace-entity aliases, ``2`` when ``sketch_3d``,
    ``snap_hook``, ``lip_groove``, ``mounting_boss``, or ``vent``
    is present,
    ``1`` when the
    dump carries user datums or a circular pattern on a user
    axis, otherwise omitted so older dumps stay byte-identical.
    Surface kinds are ungated because an old reader fails at
    ``exec`` with AttributeError before any feature is stored.
    """
    features = list(getattr(part, '_features', ()) or ())
    kinds = {getattr(node, 'kind', None) for node in features}
    needed: list[int] = []
    if 'fillet_variable' in kinds:
        needed.append(PART_READER_FILLET_VARIABLE)
    if _sketches_need_infinite_line_reader(features):
        needed.append(PART_READER_INFINITE_LINE)
    if getattr(part, '_external_references', None):
        needed.append(PART_READER_EXTERNAL)
    if 'derived_sketch' in kinds:
        needed.append(PART_READER_DERIVED_SKETCH)
    if any(
        getattr((getattr(node, 'params', None) or {}).get('sketch'),
                '_pictures', None)
        for node in features
    ):
        needed.append(PART_READER_PICTURE)
    if any(
        getattr((getattr(node, 'params', None) or {}).get('sketch'),
                '_replace_ops', None)
        for node in features
    ):
        needed.append(PART_READER_REPLACE)
    if (
        'sketch_3d' in kinds
        or 'snap_hook' in kinds
        or 'lip_groove' in kinds
        or 'mounting_boss' in kinds
        or 'vent' in kinds
    ):
        needed.append(PART_READER_SKETCH3D)
    geo = None
    method = getattr(part, '_reference_geometry_dict', None)
    if callable(method):
        geo = method()
    has_user_axis_pattern = any(
        getattr(node, 'kind', None) == 'pattern_circular'
        and ((node.params or {}).get('axis_dir') is not None
             or (node.params or {}).get('axis_point') is not None)
        for node in features
    )
    if geo and (geo.get('axes') or geo.get('points')
                or geo.get('coordinate_systems')):
        needed.append(PART_READER_DATUMS)
    if has_user_axis_pattern:
        needed.append(PART_READER_DATUMS)
    return max(needed) if needed else None


def _sketches_need_infinite_line_reader(features) -> bool:
    """True when a live sketch dump would silently drop new kinds."""
    for node in features:
        if getattr(node, 'kind', None) != 'sketch':
            continue
        sketch = (getattr(node, 'params', None) or {}).get('sketch')
        if sketch is None:
            continue
        if getattr(sketch, '_infinite_lines', None):
            return True
        if getattr(sketch, '_close_to_model_edges', None):
            return True
        if isinstance(sketch, dict):
            if sketch.get('close_to_model'):
                return True
            entities = sketch.get('entities') or ()
            if any(
                isinstance(item, dict) and item.get('type') == 'infinite_line'
                for item in entities
            ):
                return True
    return False


def require_min_reader(payload) -> None:
    """Refuse a ``to_dict`` dump newer than this reader.

    Missing ``min_reader`` is a no-op (old files). A value greater
    than :data:`PART_READER_VERSION` raises ``ReferenceGeometryError``
    with code ``min_reader``.
    """
    if not isinstance(payload, dict):
        return
    raw = payload.get('min_reader')
    if raw is None:
        return
    from kenforma.geometry.reference import ReferenceGeometryError

    try:
        needed = int(raw)
    except (TypeError, ValueError) as exc:
        raise ReferenceGeometryError(
            f'min_reader {raw!r} is not an integer.',
            code='min_reader') from exc
    if needed > PART_READER_VERSION:
        raise ReferenceGeometryError(
            f'this reader is version {PART_READER_VERSION}; '
            f'the file requires min_reader {needed}.',
            code='min_reader')

_PUBLIC_PART_METHODS = frozenset({
    'sketch', 'sketch_3d', 'extrude', 'cut_extrude', 'revolve',
    'sweep', 'loft',
    'hole', 'thread',
    'derived_sketch',
    'insert_library_feature',
})


def _outer_part_method() -> str:
    """Outermost public Part method on the stack, or ``''``.

    ``hole`` calling ``cut_extrude`` stamps ``hole``. A sketch the
    user called has no Part method above the wrapper, so the caller
    treats that as a user sketch.
    """
    import sys
    found = ''
    frame = sys._getframe(1)
    while frame is not None:
        self_ = frame.f_locals.get('self')
        if (frame.f_code.co_name in _PUBLIC_PART_METHODS
                and self_ is not None
                and hasattr(self_, '_register_feature')):
            found = frame.f_code.co_name
        frame = frame.f_back
    return found


# ── Build-time revolve checks ─────────────────────────────────────────────────

def _check_revolve_axis_crossing(
    sketch,
    axis_name:  str,
    axis_dir:   list,
    axis_point: list,
    feature_name: str,
) -> list[str]:
    """Detect polylines on the sketch that cross the rotation axis.

    Returns a list of warning strings (empty if no crossings found).
    Each warning names the offending polyline so the user can locate
    it in the source file.

    The SDF revolve uses a non-negative radial coordinate
    `r = length(perpendicular_to_axis)`. If any polyline vertex has
    negative signed radial distance from the axis (in the sketch plane),
    the SDF reflects it to the positive side — silently producing
    different geometry than what the user wrote.

    Only the principal-axis cases (X/Y/Z) are checked here. Custom
    arbitrary-direction axes through arbitrary points are not yet
    validated; that's a Tier-4 extension.

    Parameters
    ----------
    sketch
        The Sketch object being revolved.
    axis_name
        'X', 'Y', 'Z', or 'CUSTOM'.
    axis_dir, axis_point
        3-element lists, the 3D axis direction and a point on the axis.
    feature_name
        Name of the revolve feature, for the warning text.
    """
    if sketch is None:
        return []
    polylines = list(getattr(sketch, '_polylines', {}).values())
    if not polylines:
        return []

    # Identify which 2D direction in the sketch plane the axis runs along.
    # The sketch-plane→3D mapping is:
    #   XY plane: sketch (x, y) → world (x, y, plane_offset)
    #   XZ plane: sketch (x, y) → world (x, plane_offset, y)
    #   YZ plane: sketch (x, y) → world (plane_offset, x, y)
    # An axis perpendicular to the sketch plane means r = sqrt(sx² + sy²)
    # which is always ≥ 0 → no crossing possible.
    # An axis lying IN the sketch plane is what we check.
    sk_plane = getattr(sketch, 'plane', None)
    if sk_plane is None:
        return []

    # Build the (2D axis direction, 2D axis point) within the sketch plane.
    # The plane-normal axis case (where the rotation axis is perpendicular
    # to the sketch plane) returns None — no check needed in that case.
    axis_2d = _project_axis_to_sketch_plane(sk_plane, axis_dir, axis_point)
    if axis_2d is None:
        return []

    ax_pt_2d, ax_dir_2d = axis_2d

    # Import locally to avoid circular import at module load
    from kenforma.polygon_validation import polygon_crosses_axis

    warnings = []
    for pl in polylines:
        if polygon_crosses_axis(pl.points_si, ax_pt_2d, ax_dir_2d):
            warnings.append(
                f"Revolve '{feature_name}': polyline '{pl.name}' has "
                f"vertices on both sides of the rotation axis. The SDF "
                f"revolve uses non-negative radial distance, so vertices "
                f"on the far side will be silently reflected to the near "
                f"side. Either keep all vertices on one side of the axis "
                f"or split the profile into two sketches."
            )
    return warnings


def _project_axis_to_sketch_plane(sk_plane, axis_dir, axis_point):
    """Project a 3D rotation axis into the sketch plane's 2D coordinates.

    Returns
    -------
    None
        If the axis is perpendicular to the sketch plane (no in-plane
        component, so no crossing is possible).
    ((px, py), (dx, dy)) | None
        The 2D point + direction representation of the axis in the
        sketch plane, when the axis lies in (or has a component in) the
        sketch plane. Returns None for arbitrary axes that aren't aligned
        with a principal direction — those are deferred.
    """
    # Map sketch-plane axes to 3D axes:
    #   XY plane: sketch-x = world-x, sketch-y = world-y, normal = +Z
    #   XZ plane: sketch-x = world-x, sketch-y = world-z, normal = +Y
    #   YZ plane: sketch-x = world-y, sketch-y = world-z, normal = +X
    if sk_plane == SketchPlane.XY:
        sx_world = (1.0, 0.0, 0.0)
        sy_world = (0.0, 1.0, 0.0)
        normal   = (0.0, 0.0, 1.0)
    elif sk_plane == SketchPlane.XZ:
        sx_world = (1.0, 0.0, 0.0)
        sy_world = (0.0, 0.0, 1.0)
        normal   = (0.0, 1.0, 0.0)
    elif sk_plane == SketchPlane.YZ:
        sx_world = (0.0, 1.0, 0.0)
        sy_world = (0.0, 0.0, 1.0)
        normal   = (1.0, 0.0, 0.0)
    else:
        return None

    # Project the 3D axis direction onto the sketch's 2D axes
    ad_dot_sx = axis_dir[0]*sx_world[0] + axis_dir[1]*sx_world[1] + axis_dir[2]*sx_world[2]
    ad_dot_sy = axis_dir[0]*sy_world[0] + axis_dir[1]*sy_world[1] + axis_dir[2]*sy_world[2]
    ad_dot_n  = axis_dir[0]*normal[0]   + axis_dir[1]*normal[1]   + axis_dir[2]*normal[2]

    # If the axis is almost perpendicular to the sketch plane, no
    # in-plane crossing is possible — r = sqrt(sx² + sy²) is always ≥ 0.
    in_plane_mag_sq = ad_dot_sx*ad_dot_sx + ad_dot_sy*ad_dot_sy
    if in_plane_mag_sq < 1e-12:
        return None

    # If the axis is NOT close to lying in the sketch plane (i.e., the
    # out-of-plane component is non-negligible), this check doesn't apply
    # — that's an off-plane revolve which we don't analyze for crossing.
    if abs(ad_dot_n) > 1e-6:
        return None

    # Axis direction in sketch-plane 2D coords:
    ax_dir_2d = (ad_dot_sx, ad_dot_sy)

    # Axis point in sketch-plane 2D coords. We project the 3D axis point
    # onto the sketch plane via the same dot-product trick; the
    # plane-offset component is irrelevant for the in-plane crossing test
    # (it affects only z, not radial distance).
    ap_x = axis_point[0]*sx_world[0] + axis_point[1]*sx_world[1] + axis_point[2]*sx_world[2]
    ap_y = axis_point[0]*sy_world[0] + axis_point[1]*sy_world[1] + axis_point[2]*sy_world[2]
    ax_pt_2d = (ap_x, ap_y)
    return ax_pt_2d, ax_dir_2d


# ── Part ──────────────────────────────────────────────────────────────────────

# Import the standards-method mixins. These were factored out of this module
# in the Tier 4 god-class split; mixing them in here keeps the public API
# identical (Part.thread_hole, Part.flange, etc. all still work) while letting
# each concern live in its own ~300-line file.
from kenforma.part._threads  import ThreadingMixin
from kenforma.part._pipe_run import PipeRunMixin
from kenforma.part._structural_member import StructuralMemberMixin
from kenforma.part._hole     import HoleMixin
from kenforma.part.surfaces import SurfacesMixin
from kenforma.part._configurations import ConfigurationMixin
from kenforma.part._fastening import FasteningMixin
from kenforma.part._properties import (
    PROPERTY_FORMAT,
    PropertyMixin,
    PropertyRef,
    require_property_format,
)
from kenforma.part._display_state import DisplayState, DisplayStateMixin
from kenforma.part._freeze import FreezeMixin
from kenforma.part._library import LibraryFeatureMixin
from kenforma.part.flex import FlexMixin
from kenforma.features.turbomachinery import TurbomachineryMixin
from kenforma.part.configuration import (
    DEFAULT_CONFIGURATION_NAME,
    PartConfiguration,
    StaleConfigurationOverride,
    default_configuration_table,
    snapshot_configurations,
)






class Part(ThreadingMixin,
           PipeRunMixin, StructuralMemberMixin,
           HoleMixin,
           SurfacesMixin, ConfigurationMixin, PropertyMixin,
           FlexMixin, FasteningMixin,
           FreezeMixin, DisplayStateMixin, LibraryFeatureMixin, PartConvenienceMixin,
           PartUndoCoreMixin, PartUndoGroupsMixin, PartRollbackCopyMixin,
           PartRefPlanesMixin, PartFacePlanesMixin, PartRefDatumsMixin,
           PartRefGeomIOMixin, PartLoftGuidesMixin, PartProfileChecksMixin,
           PartSubdMixin, TurbomachineryMixin, PartParamMixin):
    """
    Top-level container for a Kenforma parametric part.

    Holds the unit system, material, reference geometry, and the
    ordered feature tree. The feature tree is the program — executing
    it builds the 3D geometry.

    The Part class is what users interact with in .kenforma files:

        part = Part()

        @part.sketch(part.XY_plane)
        def my_profile(sk):
            ...
            return sk

        Boss1 = part.extrude(my_profile, depth=2.0)

    The standards-method API surface (``thread``, ``thread_hole``,
    ``thread_bolt``,
    ``oring_groove``, ``oring_groove_radial``, ``sae_port``, ``flange``)
    is provided by mixins from ``kenforma.part._threads``, ``_oring``,
    ``_sae_port``, and ``_flange`` respectively. ``snap_hook`` and
    ``lip_groove`` come from ``_fastening``. ``import_step`` is
    provided by ``_import_step``; ``import_iges`` by ``_import_iges``.
    Those modules were separated from this file in the Tier 4
    god-class split; the public API is unchanged.

    ``Part.set_pose(tx, ty, tz, rx=None, ry=None, rz=None)`` is a
    public method that is **not** a feature: one rigid placement of
    the finished solid, applied after build. A 4×4 SI matrix may be
    passed as ``tx``; scale or shear raises ``FeatureBuildError``.

    Parameters
    ----------
    units : UnitSystem
        Ambient unit system. If None, uses default (SI).
    material : Material
        Default material for all features.
    name : str
        Part name (used in exports and file metadata).
    registry : ColorRegistry
        Shared color registry. If None, creates a new one.
    """

    # Maximum number of snapshots retained on each of the undo and redo
    # stacks. Each snapshot holds a shallow copy of the feature list
    # (nodes are shared until an in-place edit, which copy-on-writes
    # only that node into history). 50 is a reasonable balance for
    # typical parts; bump higher if working with very large feature
    # trees is rare and unwinding far back is needed.
    _UNDO_MAX_DEPTH: int = 50

    def __init__(
        self,
        units:     Optional[UnitSystem]    = None,
        material:  Optional[Material]      = None,
        name:      str                     = 'untitled',
        registry:  Optional[ColorRegistry] = None,
        color_hue: Optional[float]         = None,
        *,
        part_number: Optional[str]         = None,
        description: Optional[str]         = None,
    ):
        """
        color_hue: Oklch hue angle (0–360°) for the viewport color.
          If not provided, auto-assigned from part name hash (stable).
          Override in .kenforma: Part(name='bracket', color_hue=210.0)
          Common values:
            0=pink  30=red  60=orange  90=yellow  120=lime  150=green
            180=teal  210=cyan  240=blue  270=purple  300=magenta  330=rose

        part_number, description: the two columns a vendor asks for
          first, and the two an assembly BOM could not carry until now
          (docs/phase-d6-assembly-drawing-design.md §7, Q3). Keyword-only
          so the positional argument order is not something a later
          field can disturb, and so a call site says which is which — a
          part number and a description are both strings, and swapping
          them silently is exactly the mistake to make impossible.

          They live on the Part rather than on the assembly instance for
          the reason D5-3 put datums on the part: a part number kept in
          the assembly file is a part number two assemblies can disagree
          about.

          Neither is geometry. The geometry hash does not move when they
          change, and a test pins that.
        """
        self._units    = units    or UnitSystem()
        self._material = material or Material.default()
        self._name     = name
        self._part_number = self._check_metadata(part_number, 'part_number')
        self._description = self._check_metadata(description, 'description')
        self._registry = registry or ColorRegistry()

        # Assign Oklch hue for viewport color.
        # Priority: explicit color_hue arg > material.color_hue > hash of name
        from kenforma.color.oklch import random_part_hue
        final_hue = (
            color_hue
            if color_hue is not None
            else self._material.color_hue
            if self._material.color_hue is not None
            else random_part_hue(seed=name)
        )
        if final_hue != self._material.color_hue:
            self._material = Material(
                name      = self._material.name,
                albedo    = self._material.albedo,
                metallic  = self._material.metallic,
                roughness = self._material.roughness,
                ior       = self._material.ior,
                clearcoat = self._material.clearcoat,
                density   = self._material.density,
                color_hue = final_hue,
            )

        # Feature tree — ordered list of top-level nodes
        self._features: list[FeatureNode] = []
        # String-form suppress calls that missed, while a file runs.
        # Empty once the name is claimed or the runner has raised.
        self._pending_suppress: list[str] = []
        # Nodes the file's ``suppress("name")`` set. Chrome does not
        # write this. Identity, so two features can share a name.
        self._file_suppressed_ids: set[int] = set()

        # Occurrence index. Integer keys are positions in
        # ``_features`` (iteration yields those positions). A unique
        # name still resolves through ``index[name]`` /
        # ``index.get(name)``. ``index.get`` on a repeated name
        # returns the first occurrence and does not raise;
        # ``index[name]`` raises AmbiguousFeatureName.
        self._feature_index = OccurrenceFeatureIndex()

        # Auto-naming counters
        self._counters: dict[str, int] = {}

        # Undo / redo stacks (snapshot-based). Each entry is a state dict
        # produced by ``_snapshot_state()``. Bounded by ``_UNDO_MAX_DEPTH``
        # to keep memory predictable for big parts; oldest entries are
        # dropped when the limit is exceeded.
        # Labels are a parallel list, not a key on the snapshot: a hash
        # that walked snapshot contents would otherwise see them, and
        # ``_restore_state`` adopts ``snapshot['features']`` by reference.
        # ``None`` is an entry pushed outside ``undo_group``.
        self._undo_stack: list[dict] = []
        self._redo_stack: list[dict] = []
        self._undo_labels: list[Optional[str]] = []
        self._redo_labels: list[Optional[str]] = []
        # UI-only observers. Not a public API; clones start empty.
        self._history_changed_hooks: list = []
        self._undo_group_depth: int = 0
        self._undo_group_label: Optional[str] = None
        self._undo_group_dirty: bool = False
        # Parallel to each other, newest at the end. Exit must be
        # last-in, first-out. A clone drops both; an open group on
        # the source is not an open group on the copy.
        self._undo_group_tokens: list[object] = []
        self._undo_group_savepoints: list[dict] = []

        # Named-face registry (Phase D1). Rebuilt from scratch via
        # propagate_all. During a ``source_run`` the rebuild is deferred
        # until the first read or the run's exit; elsewhere it still
        # runs on every ``_register_feature``. Public ``_face_registry``
        # / ``_registration_registry`` are lazy properties over these
        # stores so every reader flushes first.
        from kenforma.geometry import FaceRegistry as _FaceRegistry
        self._face_registry_dirty: bool = False
        self._pending_append_only: bool = False
        self._face_registry_store: _FaceRegistry = _FaceRegistry()
        # Back-reference so NamedFace.edges can walk to the OCC compound
        # via face._registry._part. The registry's _part stays None when
        # the registry is constructed standalone in tests.
        self._face_registry_store._part = self
        self._registration_registry_store = None
        # Cheap pick-cache generation. Bumped in `_rebuild_face_registry`
        # and `_install_restored_state` only (suppress, rollback, undo,
        # redo, undo_group abort). Public as `face_registry_token`.
        self._face_registry_token: int = 0
        # Aliases whose faces left the published registry (suppress).
        # R2 owner lookup still needs identifier ← alias.
        self._inactive_face_aliases: dict[str, str] = {}

        # Declared datums (Phase D5.1), letter → Datum. Owned by the
        # Part rather than the registry: the registry is thrown away
        # and rebuilt on every feature registration, and an alias that
        # no longer resolves is dropped silently — right for a display
        # name, catastrophic for a datum. The table survives the
        # rebuild untouched and ``validate_datum_table`` re-checks it
        # afterwards instead.
        self._datums: dict = {}

        # Declared Y14.5 §4.24 datum targets, ``(letter, index) →
        # DeclaredDatumTarget``. Owned by the Part for the datum
        # table's reason: a target is a fact about the geometry,
        # not about one sheet. The 3D overlay consumes this
        # table; the sheet ``DatumTarget`` annotation stays the
        # 2D consume.
        self._datum_targets: dict = {}

        # Declared geometric tolerances (Phase D7.1), a list rather than
        # a keyed table: a located hole normally carries both a position
        # tolerance and a perpendicularity one, and there is no letter to
        # key them by. Owned by the Part for the datum table's reason,
        # and re-checked by ``validate_tolerance_table`` after each
        # registry rebuild rather than re-applied.
        self._tolerances: list = []

        # Declared size/location dimensions (D7 dimensions-only
        # dataset). Owned by the Part for the tolerance table's
        # reason. Not written to STEP — Q3 forbids a dimensions-only
        # *export*; the table is what the sheet consume reads.
        self._dimensions: list = []

        # One rigid placement of the finished solid, in part space.
        # Applied after build. Not a FeatureNode. Identity by default.
        import numpy as _np
        self._pose = _np.eye(4, dtype=_np.float64)

        # Named configurations. A new part, and any file that never
        # calls the configuration API, is a single Default row.
        self._init_configurations()
        self._init_freeze()
        self._init_display_states()
        self._init_library_features()

        # Custom properties (A14). Old pickles lack ``_properties``;
        # ``_migrate_properties`` fills an empty table.
        self._init_properties()

        # Establish standard reference geometry
        self._init_reference_geometry()

        self._external_references: list = []

    def __copy__(self):
        """Shallow copy with a fresh occurrence index.

        The default copy shares ``_feature_index`` and, when the index
        itself is copied, binds every name twice. Rebuilding from
        ``_features`` leaves a unique name unique.
        """
        clone = self.__class__.__new__(self.__class__)
        clone.__dict__.update(self.__dict__)
        clone._feature_index = OccurrenceFeatureIndex(
            getattr(clone, '_features', ()))
        return clone

    def __setstate__(self, state):
        """Restore pickle state and re-attach copy-on-write watches.

        ``FeatureNode.__getstate__`` drops ``_owning_part_ref``, so an
        unpickled Part would otherwise have COW off. Every live node
        is re-watched, which also rebinds ``Sketch._part_ref`` (dropped
        by ``Sketch.__getstate__``). A pickle from before the
        deferred-registry stores used ``_face_registry`` /
        ``_registration_registry``; those values move into the store
        keys when the new keys are absent. ``_face_registry_dirty``
        defaults to True when there is no store. ``FaceRegistry._part``
        is rebound after that.
        """
        self.__dict__.update(state)
        data = self.__dict__
        if '_face_registry_store' not in data:
            data['_face_registry_store'] = data.pop('_face_registry', None)
        if '_registration_registry_store' not in data:
            data['_registration_registry_store'] = data.pop(
                '_registration_registry', None)
        if '_face_registry_dirty' not in data:
            data['_face_registry_dirty'] = (
                data.get('_face_registry_store') is None)
        store = data.get('_face_registry_store')
        if store is not None:
            store._part = self
        registration = data.get('_registration_registry_store')
        if registration is not None:
            registration._part = self
        for node in data.get('_features') or ():
            self._watch_node(node)
        self._migrate_configurations()
        self._migrate_reference_geometry()
        self._migrate_properties()
        self._migrate_freeze()
        self._migrate_display_states()
        self._migrate_library_features()
        data.setdefault('_derived_source', None)
        data.setdefault('_external_references', [])
        from kenforma.part._derived_sketch import validate_derived_from
        validate_derived_from(self)

    def _init_reference_geometry(self) -> None:
        """Create standard reference planes and axes."""
        self.XY_plane = ReferencePlane('XY_plane', SketchPlane.XY)
        self.XZ_plane = ReferencePlane('XZ_plane', SketchPlane.XZ)
        self.YZ_plane = ReferencePlane('YZ_plane', SketchPlane.YZ)

        self.origin = (0.0, 0.0, 0.0)  # SI
        self.axis = _Axes()
        # Angled datum planes. Not features: the hash moves only when a
        # sketch sits on one, and only because that sketch stores the
        # plane. Visibility stays in the overlay.
        self._datum_planes: dict[str, ReferencePlane] = {}
        # User reference geometry (SW 2026 §23.7). Feature-tree datums:
        # suppressible, editable, and saved. Old pickles lack these
        # keys; ``_migrate_reference_geometry`` fills them.
        self._datum_axes: dict[str, ReferenceAxis] = {}
        self._datum_points: dict[str, ReferencePoint] = {}
        self._datum_csys: dict[str, CoordinateSystem] = {}

    @property
    def datum_planes(self) -> tuple:
        """Angled datum planes, in the order they were built."""
        return tuple(self._datum_planes.values())

    @property
    def reference_axes(self) -> tuple:
        """User reference axes, in the order they were built."""
        return tuple((getattr(self, '_datum_axes', {}) or {}).values())

    @property
    def reference_points(self) -> tuple:
        """User reference points, in the order they were built."""
        return tuple((getattr(self, '_datum_points', {}) or {}).values())

    @property
    def coordinate_systems(self) -> tuple:
        """User coordinate systems, in the order they were built."""
        return tuple((getattr(self, '_datum_csys', {}) or {}).values())

    # ── Properties ────────────────────────────────────────────────────────────

    @property
    def geometry_hash(self) -> str:
        """``'sha256:...'`` over this part's evaluated geometry.

        Deterministic across processes and platforms, blind to source
        formatting, and moving when and only when the geometry does —
        so a pin that records it detects a real change and ignores a
        reformat. ``docs/phase-d1-named-faces-design.md`` §C4.

        Computed on demand rather than cached: a Part is mutable
        (``part.undo()``, a later feature), and a stale hash is worse
        than a recomputed one. The cost is a walk of the feature tree,
        no OpenCASCADE involved.

        For "which drawings does this change affect", use
        :func:`kenforma.geometry.geometry_hash_components`, which
        returns the per-feature and per-face hashes this is composed
        from.
        """
        from kenforma.geometry import part_geometry_hash
        self._ensure_face_registry()
        return part_geometry_hash(self)

    @property
    def classification(self):
        """This part's export-control classification.

        A :class:`kenforma.runner.Classification`, read from the
        ``# Classification:`` header of the .kenforma file the part came
        from, and attached by :class:`~kenforma.runner.KenformaRunner`
        when it builds the part. A Part constructed directly — in a
        test, or by code that never went through a file — has no header
        to read and is UNCONTROLLED.

        Read-only on purpose: a part's control status comes from its
        file, not from whoever is holding the object. The runner writes
        the backing ``_classification`` attribute.

        This exists because the gates that need it could not reach it.
        ``export_step`` refused ITAR parts by reading ``_classification``,
        but nothing outside tests ever set it, so every real export of
        an ITAR part went through ungated — the classification was on
        the RunResult, which the export path never sees.
        """
        from kenforma.runner import Classification
        value = getattr(self, '_classification', None)
        return value if value is not None else Classification.UNCONTROLLED

    @property
    def name(self) -> str:
        return self._name

    @property
    def part_number(self) -> Optional[str]:
        """The part number an assembly BOM quotes, or ``None``.

        Set at construction and read-only afterwards, like ``name`` and
        for the same reason: it identifies the part, and a drawing that
        was rendered against one number must not find another one on the
        same object later. A setter can be added when something needs to
        edit it; going the other way would be a breaking change.

        Kenforma imposes no format. Organisations number parts
        differently and none of the schemes is more correct than the
        others, so this is a string the author chooses and the BOM
        prints verbatim.
        """
        return self._part_number

    @property
    def description(self) -> Optional[str]:
        """The BOM description line for this part, or ``None``.

        The prose a vendor reads next to the part number — "BRACKET,
        MOUNTING, 6061-T6". Read-only for the same reason as
        ``part_number``.
        """
        return self._description

    @staticmethod
    def _check_metadata(value: Optional[str], field: str) -> Optional[str]:
        """``None`` or a non-blank string, or raise.

        A blank string is refused rather than stored, because a BOM cell
        holding ``''`` and one holding ``None`` render the same and mean
        different things — "this part has no number" versus "someone
        meant to fill this in". ``None`` is the way to say the first, so
        the second stays available to mean a mistake.
        """
        if value is None:
            return None
        if not isinstance(value, str):
            raise TypeError(
                f"Part({field}=...) must be a string or None, not "
                f"{type(value).__name__}."
            )
        if not value.strip():
            raise ValueError(
                f"Part({field}=...) is blank. Omit it, or pass None, to "
                f"say this part has none."
            )
        return value

    @property
    def units(self) -> UnitSystem:
        return self._units

    @property
    def material(self) -> Material:
        return self._material

    @material.setter
    def material(self, mat: Material) -> None:
        self._material = mat

    @property
    def registry(self) -> ColorRegistry:
        return self._registry

    @property
    def features(self) -> list[FeatureNode]:
        """All feature tree nodes in creation order."""
        return list(self._features)

    @property
    def n_features(self) -> int:
        return len(self._features)

    # ── Bounding box ──────────────────────────────────────────────────────────

    def bbox_si(self) -> tuple[tuple[float, float, float],
                                tuple[float, float, float]]:
        """
        Compute an approximate axis-aligned bounding box for the part in
        SI metres. Walks the feature tree and unions per-feature extents.

        Returns
        -------
        ((min_x, min_y, min_z), (max_x, max_y, max_z))
            All values in metres. If the part has no geometry-producing
            features, returns ((0,0,0), (0,0,0)).

        Notes
        -----
        Subtractive features (cut_extrude, cut_revolve, hollow sweeps) do
        not shrink the bbox — they only ever cut into existing material.
        Patterns are not yet expanded and are treated as no-ops here.

        This is approximate: revolves around non-Z axes use perpendicular-
        distance projection which is exact for a single sketch corner but
        slightly over-estimates the axial extent. Good enough for camera
        framing; not collision detection.

        The box is posed (``_pose`` applied to the eight corners). Part-local
        queries use :meth:`_unposed_bbox_si`.
        """
        lo, hi = self._unposed_bbox_si()
        return self._posed_aabb(lo, hi)

    def _unposed_bbox_si(self) -> tuple[tuple[float, float, float],
                                        tuple[float, float, float]]:
        """Feature-tree AABB in part-local metres, ignoring ``_pose``."""
        BIG = 1e18
        lo = [ BIG,  BIG,  BIG]
        hi = [-BIG, -BIG, -BIG]

        for f in self.active_features:
            fbb = self.feature_bbox_si(f, include_subtractive=False)
            if fbb is None:
                continue
            (fl, fh) = fbb
            for i in range(3):
                if fl[i] < lo[i]: lo[i] = fl[i]
                if fh[i] > hi[i]: hi[i] = fh[i]

        if lo[0] > hi[0]:
            return ((0.0, 0.0, 0.0), (0.0, 0.0, 0.0))
        return ((lo[0], lo[1], lo[2]), (hi[0], hi[1], hi[2]))

    def _posed_aabb(self, lo, hi):
        """Loose 8-corner AABB of ``(lo, hi)`` under ``_pose``."""
        import numpy as np
        pose = getattr(self, '_pose', None)
        if pose is None or np.array_equal(pose, np.eye(4)):
            return (tuple(lo), tuple(hi))
        xs, ys, zs = (lo[0], hi[0]), (lo[1], hi[1]), (lo[2], hi[2])
        R = pose[:3, :3]
        t = pose[:3, 3]
        corners = [
            R @ np.array((x, y, z), dtype=float) + t
            for x in xs for y in ys for z in zs
        ]
        pts = np.stack(corners, axis=0)
        return (
            (float(pts[:, 0].min()), float(pts[:, 1].min()),
             float(pts[:, 2].min())),
            (float(pts[:, 0].max()), float(pts[:, 1].max()),
             float(pts[:, 2].max())),
        )

    @property
    def pose(self):
        """The 4×4 SI placement of the finished solid. Default identity."""
        return _copy_pose(getattr(self, '_pose', None))

    def set_pose(self, tx, ty=None, tz=None, rx=None, ry=None, rz=None) -> 'Part':
        """One rigid placement of the finished solid, in part space.

        tx, ty, tz — length Quantity (same contract as PartInstance.set_pose).
        rx, ry, rz — angle Quantity, optional, default zero.
        Rotation is R = Rx·Ry·Rz (column vectors: Z first, then Y, then
        X, about fixed axes), same as PartInstance.set_pose
        ("applied Z→Y→X, extrinsic").
        A second call replaces the first. Returns self.

        A single 4×4 SI ndarray may be passed as ``tx`` (``ty`` through
        ``rz`` omitted). Scale or shear raises ``FeatureBuildError``.
        """
        self._ensure_owned()
        import numpy as np
        from kenforma.units import meter as _m, radian as _rad
        from kenforma.assembly import _angle_to_radians

        matrix = _as_pose_matrix(tx)
        if matrix is not None:
            if any(slot is not None for slot in (ty, tz, rx, ry, rz)):
                raise TypeError(
                    "Part.set_pose(transform) takes one 4×4 matrix; "
                    "do not pass ty, tz, rx, ry, or rz."
                )
            T = require_rigid_pose(matrix)
            self._push_undo()
            self._pose = T
            return self
        if ty is None or tz is None:
            raise TypeError(
                "Part.set_pose(tx, ty, tz, ...) requires three length "
                "Quantities (e.g. 1.0 * mm)."
            )

        def _len_to_si(v, name):
            if not isinstance(v, pint.Quantity):
                raise TypeError(
                    f"Part.set_pose({name}=...) requires a length "
                    f"Quantity (e.g. 1.0 * mm), got {type(v).__name__}."
                )
            try:
                si = float(v.to(_m).magnitude)
            except pint.DimensionalityError:
                raise TypeError(
                    f"Part.set_pose({name}=...) requires a length "
                    f"Quantity (e.g. 1.0 * mm); got a Quantity with "
                    f"non-length dimensionality."
                ) from None
            if not math.isfinite(si):
                unit = f'{v.units:~}'
                raise ValueError(
                    f"Part.set_pose({name}=...) must be finite, "
                    f"got {v.magnitude} {unit}."
                )
            return si

        t_si = [
            _len_to_si(tx, 'tx'),
            _len_to_si(ty, 'ty'),
            _len_to_si(tz, 'tz'),
        ]
        zero_rad = 0.0 * _rad
        angles = []
        for value, slot in (
                (rx, 'rx'), (ry, 'ry'), (rz, 'rz')):
            qty = zero_rad if value is None else value
            rad = _angle_to_radians(
                qty, _method=f'Part.set_pose({slot})')
            if not math.isfinite(rad):
                unit = f'{qty.units:~}'
                raise ValueError(
                    f"Part.set_pose({slot}=...) must be finite, "
                    f"got {qty.magnitude} {unit}."
                )
            angles.append(rad)
        rx_rad, ry_rad, rz_rad = angles

        from kenforma.assembly import _rot_x, _rot_y, _rot_z
        R = _rot_x(rx_rad) @ _rot_y(ry_rad) @ _rot_z(rz_rad)
        T = np.eye(4, dtype=np.float64)
        T[:3, :3] = R
        T[:3, 3] = t_si
        T = require_rigid_pose(T)
        self._push_undo()
        self._pose = T
        return self

    def feature_bbox_si(self, *args, **kwargs):
        from kenforma.part._part_bbox_helpers import compute_feature_bbox_si
        return compute_feature_bbox_si(self, *args, **kwargs)

    # ── Auto-naming ───────────────────────────────────────────────────────────

    def _held_names(self, ref) -> set:
        """Names a sketch argument already carries, before it is registered.

        A ``@part.sketch`` wrapper is not in ``_features`` until the
        feature method calls it. The name on the wrapper is still
        taken: an unnamed extrude of a sketch called ``Boss1`` must
        not become a second ``Boss1``. Looking the name up does not
        call the sketch. A wrapped-section refusal uses
        :meth:`_next_auto_name` and does not move the counter. A
        failure after :meth:`_auto_name` still does.
        """
        if ref is None:
            return set()
        if isinstance(ref, (list, tuple)):
            names: set = set()
            for item in ref:
                names |= self._held_names(item)
            return names
        if isinstance(ref, str):
            return {ref} if ref else set()
        names = set()
        sketch_name = getattr(ref, '_sketch_name', None)
        if isinstance(sketch_name, str) and sketch_name:
            names.add(sketch_name)
        if isinstance(ref, Sketch):
            sk_name = getattr(ref, 'name', None)
            if isinstance(sk_name, str) and sk_name:
                names.add(sk_name)
        return names

    def _auto_name(self, prefix: str, *held) -> str:
        """Next ``{prefix}{n}`` that no feature or sketch already holds.

        The choice is :func:`kenforma.part.feature_names.consume_auto_name`,
        which is also what :func:`~kenforma.part.feature_names.next_auto_name`
        predicts without consuming. The counter still starts at 1 and
        still advances by one when the candidate is free, so a part
        that never reuses a name gets the same ``Boss1``, ``Boss2``,
        … sequence it always has. A name a feature or a sketch
        already uses is skipped: an explicit ``Boss1`` followed by an
        unnamed extrude is ``Boss2``, not a second ``Boss1``. ``held``
        is the sketch argument of this call, whose name is taken even
        though the sketch is registered a few lines later. A call that
        passes ``name=`` does not reach here, so it does not increment
        the counter.
        """
        extra = []
        for item in held:
            extra.extend(self._held_names(item))
        return consume_auto_name(self, prefix, *extra)

    def _next_auto_name(self, prefix: str, *held) -> str:
        """The name :meth:`_auto_name` would assign, without moving the counter."""
        extra = []
        for item in held:
            extra.extend(self._held_names(item))
        return next_auto_name(self, prefix, *extra)

    def _name_planar_feature(self, name, prefix, *held, refs, verb):
        """Name a planar feature only after the wrapped-section refusal.

        The refusal sentence uses :func:`next_auto_name`. ``_auto_name``
        runs only when every ref is accepted, so a refused wrapped
        call does not spend ``Boss1``.
        """
        feature_name = name or self._next_auto_name(prefix, *held)
        for ref in refs:
            if ref is None:
                continue
            self._refuse_wrapped(ref, feature=feature_name, verb=verb)
        if name is None:
            return self._auto_name(prefix, *held)
        return name

    def _register_feature(self, node: FeatureNode, *, before=None) -> FeatureNode:
        """Add a feature node to the tree and index."""
        self._ensure_owned()
        claimed = self._pending_suppress_claimed_by(node)
        if claimed is not None:
            raise FeatureNameError(
                f"Suppress {claimed!r} after the feature is defined."
            )
        # The UI groups a live node by the call that made it. The
        # stamp is the outermost public method on the stack (``hole``
        # while ``hole`` is inside ``cut_extrude``). A node that
        # already carries one — a user sketch, an internal helper —
        # keeps it. The field is not in ``params``, so the geometry
        # hash and STEP export do not move.
        if not getattr(node, 'method', ''):
            node.method = _outer_part_method()
        if node.kind == 'loft':
            n_guides = len(Part._flatten_loft_guides(
                (node.params or {}).get('guides')))
            if n_guides > 2:
                raise ValueError(
                    Part._loft_too_many_guides_message(node.name, n_guides))
        insert_at = None
        if before is not None:
            anchor = self._resolve_config_feature(before)
            insert_at = self._features.index(anchor)
            if self._index_is_frozen(insert_at):
                raise ValueError(
                    f"Cannot edit '{anchor.name}': the feature is frozen.")
        self._bind_sketch_part_ref(node)
        self._rebuild_feature_close_to_model(node)
        # Snapshot pre-mutation state so this addition is undoable.
        self._push_undo()
        if insert_at is None:
            self._features.append(node)
        else:
            self._features.insert(insert_at, node)
        self._feature_index = OccurrenceFeatureIndex(self._features)
        # Duplicate names stay legal. The warning names both (or
        # every) feature and its position; it does not raise.
        warn_duplicate_feature_name(self, node.name, stacklevel=3)
        # During a .kenforma run the registry is marked dirty and
        # rebuilt on the first read (named-face lookup, alias,
        # face_registry_token, …) or when source_run exits. The
        # test-only force_full_registry_rebuild switch, and any
        # call outside a file, keep the old per-register rebuild.
        if force_full_registry_rebuild_enabled() or not in_source_run():
            self._pending_append_only = (
                before is None and not force_full_registry_rebuild_enabled()
            )
            self._rebuild_face_registry()
        else:
            self._mark_face_registry_dirty(append_only=(before is None))
        self._watch_node(node)
        self._record_config_factory(node)
        return node

    def _watch_node(self, node: FeatureNode) -> None:
        """Attach copy-on-write hooks so history survives in-place edits."""
        raw = node.params if isinstance(node.params, dict) else {}
        if not isinstance(raw, _HistoryAwareParams):
            object.__setattr__(node, 'params', _HistoryAwareParams(node, raw))
        children = getattr(node, 'children', None)
        if not isinstance(children, _HistoryAwareChildren):
            object.__setattr__(
                node, 'children',
                _HistoryAwareChildren(node, children or ()),
            )
        node._owning_part_ref = weakref.ref(self)
        self._bind_sketch_part_ref(node)

    def _bind_sketch_part_ref(self, node: FeatureNode) -> None:
        """Rebind ``Sketch._part_ref`` after load. Pickle drops it.

        ``rebuild_close_to_model`` re-projects only when this ref is
        set. ``_register_feature`` then refuses :data:`MSG_STALE` if
        the stored edges are missing or have changed.
        """
        if getattr(node, 'kind', None) != 'sketch':
            return
        sketch = (node.params if isinstance(node.params, dict) else {}).get(
            'sketch')
        if not isinstance(sketch, Sketch):
            return
        sketch._part_ref = weakref.ref(self)
        plane = (node.params or {}).get('plane_obj')
        if plane is not None:
            sketch._plane_ref = plane

    def _rebuild_feature_close_to_model(self, node: FeatureNode) -> None:
        """Re-project close-to-model edges after a sketch is attached.

        ``__setstate__`` only rebinds ``_part_ref`` — a pickle load
        must not evaluate named edges. Registering a sketch on a live
        part re-validates: missing or changed edges raise
        :data:`MSG_STALE` so a stale frozen copy is never kept.
        """
        if getattr(node, 'kind', None) != 'sketch':
            return
        sketch = (node.params if isinstance(node.params, dict) else {}).get(
            'sketch')
        if not isinstance(sketch, Sketch):
            return
        if not getattr(sketch, '_close_to_model_edges', None):
            return
        if getattr(sketch, '_close_to_model_validated', False):
            return
        from kenforma.sketch._close_to_model import rebuild_close_to_model
        rebuild_close_to_model(sketch)

    def _mark_face_registry_dirty(self, *, append_only: bool = False) -> None:
        """Note that published / registration registries are stale."""
        if append_only:
            if not getattr(self, '_face_registry_dirty', False):
                self._pending_append_only = True
        else:
            self._pending_append_only = False
        self._face_registry_dirty = True
        note_dirty_part(self)

    def _ensure_face_registry(self) -> None:
        """Rebuild the face registries if a register call skipped it."""
        if getattr(self, '_rebuilding_face_registry', False):
            return
        if getattr(self, '_face_registry_dirty', False):
            self._rebuild_face_registry()

    def _rebuild_face_registry(self) -> None:
        """Rebuild the face registry from the current active feature list.

        Preserves aliases and per-face colours across rebuilds: both
        maps are extracted from the old registry, the new registry is
        built fresh, and any entry whose identifier survives is
        reapplied. A retired alias is carried in
        ``_inactive_face_aliases`` until its identifier returns.
        """
        from kenforma.geometry._propagation import (
            clone_unaliased_registry,
            propagate_all,
            try_propagate_incremental,
        )
        if getattr(self, '_rebuilding_face_registry', False):
            return
        # Nested ensure (hash / named-face during propagate) must not
        # recurse. Dirty is cleared up front like main so a later
        # datum/tolerance raise leaves the already-bumped token
        # readable. Linked-curve refusal sets dirty again.
        self._rebuilding_face_registry = True
        try:
            append_only = bool(getattr(self, '_pending_append_only', False))
            self._pending_append_only = False
            self._face_registry_dirty = False
            # Read the raw store. The public property would ensure, and
            # a snapshot / rebuild must not depend on that.
            store = getattr(self, '_face_registry_store', None)
            old_aliases = dict(store.aliases()) if store is not None else {}
            old_colors = dict(store.colors()) if store is not None else {}

            prior_inactive = dict(getattr(self, '_inactive_face_aliases', {}) or {})
            has_aliases = bool(old_aliases or prior_inactive)

            # Fast path: O(1) incremental propagation for clean appends with
            # unique stems and no suppressed/skipped/rolled-back features.
            incremental_ok = (
                append_only
                and store is not None
                and not force_full_registry_rebuild_enabled()
                and try_propagate_incremental(store, self)
            )
            if incremental_ok:
                self._face_registry = store
                self._bump_face_registry_token()
                self._registration_registry = (
                    clone_unaliased_registry(store) if has_aliases else store
                )
            else:
                # Fresh propagation. Published faces skip suppressed and
                # skipped features. Registration still sees every feature,
                # so a fillet after a suppress line can name a skipped face.
                self._face_registry = propagate_all(self)
                self._bump_face_registry_token()
                if getattr(
                    self._face_registry_store, '_propagated_all_active', False,
                ):
                    self._registration_registry = (
                        clone_unaliased_registry(self._face_registry)
                        if has_aliases else self._face_registry
                    )
                else:
                    self._registration_registry = propagate_all(
                        self, include_inactive=True)

            # Reapply aliases that still point to live identifiers.
            # Seed from the previous retired map so a second rebuild
            # (suppress Boss1, then Pad1) still names the owner. Call
            # set_alias again when the identifier returns (unsuppress).
            if not incremental_ok or prior_inactive:
                inactive_aliases = {}
                for alias, identifier in {**prior_inactive, **old_aliases}.items():
                    if identifier in self._face_registry:
                        try:
                            self._face_registry.set_alias(identifier, alias)
                        except Exception:
                            inactive_aliases[alias] = identifier
                    else:
                        inactive_aliases[alias] = identifier
                self._inactive_face_aliases = inactive_aliases

            if not incremental_ok:
                for identifier, rgb in old_colors.items():
                    if identifier in self._face_registry:
                        try:
                            self._face_registry.set_color(identifier, rgb)
                        except Exception:
                            pass

            # Declared datums are re-checked, never re-applied and never
            # dropped (design doc D5-4, D5-5). If the feature just added
            # consumed or split a datum's face, this raises — loudly, here,
            # rather than leaving a drawing citing a datum that references
            # nothing. A no-op for a part with no datums.
            #
            # The one exception is suppression, which suspends rather than
            # raising because the face is coming back (Andrew, 2026-09-08);
            # ``suppress`` below is the caller that reaches it.
            from kenforma.geometry.datum import validate_datum_table
            validate_datum_table(self)
            self._refresh_reference_geometry()

            # And declared tolerances, on the same terms and for a reason
            # with one thing added: a drawing missing a datum symbol is
            # visibly missing one, while a part whose position tolerance
            # quietly stopped applying to a hole looks exactly like a part
            # that never had one.
            from kenforma.geometry.tolerance import validate_tolerance_table
            validate_tolerance_table(self)
            self._refresh_live_converts()
            try:
                compound = self._refresh_linked_curves()
                if compound is None:
                    return
                # Linked sketches just moved. Re-propagate so an extrude
                # or cut that consumes them updates its faces, then keep
                # the downstream evaluate compound on the new store.
                self._face_registry = propagate_all(self)
                self._bump_face_registry_token()
                self._registration_registry = propagate_all(
                    self, include_inactive=True)
                inactive_aliases = {}
                prior_inactive = dict(getattr(self, '_inactive_face_aliases', {}) or {})
                for alias, identifier in {**prior_inactive, **old_aliases}.items():
                    if identifier in self._face_registry:
                        try:
                            self._face_registry.set_alias(identifier, alias)
                        except Exception:
                            inactive_aliases[alias] = identifier
                    else:
                        inactive_aliases[alias] = identifier
                self._inactive_face_aliases = inactive_aliases
                for identifier, rgb in old_colors.items():
                    if identifier in self._face_registry:
                        try:
                            self._face_registry.set_color(identifier, rgb)
                        except Exception:
                            pass
                store = getattr(self, '_face_registry_store', None)
                if store is not None and compound is not None:
                    store._cached_compound = compound
            except Exception:
                self._face_registry_dirty = True
                raise
        finally:
            self._rebuilding_face_registry = False

    def _refresh_linked_curves(self) -> None:
        """Re-derive linked sketch curves from their source face or body.

        All sketches are planned first, then committed together. A
        refusal restores every linked sketch and leaves the face
        registry dirty.
        """
        from kenforma.sketch._linked import refresh_all_linked_curves
        return refresh_all_linked_curves(self)

    def _refresh_live_converts(self) -> None:
        """Re-derive live converted sketch entities from source edges.

        A missing source raises rather than keeping the last
        projected geometry.
        """
        from kenforma.sketch._convert import (
            live_convert_entities, rebuild_live_converts,
        )
        for node in getattr(self, '_features', ()) or ():
            if getattr(node, 'kind', None) != 'sketch':
                continue
            sketch = (getattr(node, 'params', None) or {}).get('sketch')
            if sketch is None or not live_convert_entities(sketch):
                continue
            rebuild_live_converts(sketch, self)

    def _bump_face_registry_token(self) -> None:
        self._face_registry_token = int(
            getattr(self, '_face_registry_token', 0)) + 1

    @property
    def _face_registry(self):
        """Published named-face registry. Every read flushes a deferral."""
        self._ensure_face_registry()
        return getattr(self, '_face_registry_store', None)

    @_face_registry.setter
    def _face_registry(self, value) -> None:
        self._face_registry_store = value

    @property
    def _registration_registry(self):
        """Registration registry (includes inactive). Flushes first."""
        self._ensure_face_registry()
        return getattr(self, '_registration_registry_store', None)

    @_registration_registry.setter
    def _registration_registry(self, value) -> None:
        self._registration_registry_store = value

    @property
    def face_registry(self):
        """Published named-face registry, rebuilt if a register deferred it."""
        self._ensure_face_registry()
        return self._face_registry_store

    @property
    def face_registry_token(self) -> int:
        """Cheap generation counter for the published face registry.

        Bumped when the registry is rebuilt or a snapshot is installed
        (undo / redo / rollback / suppress). Pick caches consult this
        before computing ``geometry_hash``. A dirty deferred rebuild
        is flushed first so the token matches the faces a caller
        would now read.
        """
        self._ensure_face_registry()
        return int(getattr(self, '_face_registry_token', 0))

    def get_feature(self, name: str) -> Optional[FeatureNode]:
        """Look up a feature by name or by occurrence stem.

        A name that occurs once returns that feature, as it always
        has. ``Rib.occ_2`` returns that ranked occurrence. A bare
        name that occurs more than once raises
        :class:`AmbiguousFeatureName`; the message lists the stems
        that do resolve (``'Rib'``, ``'Rib.occ_2'``). A sketch that
        shares a name with one other feature does not count:
        ``get_feature('Base')`` is the extrude, and
        ``lookup_sketch`` is the sketch. Building does not come
        through here: ``_feature_index.get`` is the soft lookup and
        returns the first occurrence.
        """
        try:
            return self._feature_index[name]
        except KeyError:
            return None

    def check(self) -> list[str]:
        """Validation findings for this part. Does not raise.

        Duplicate feature names come first: each repeated name, and
        every feature that carries it, with its position in the
        feature list. Build-order findings follow — the same list
        ``kenforma check`` appends for a part file.
        """
        from kenforma.build_order import check_build_order
        return check_build_order(self)

    # ── Named-face public API (Phase D1) ──────────────────────────────────────

    def named_bodies(self) -> tuple:
        """Live body names implied by the feature tree.

        A single fused solid is named after the first additive
        feature. ``union(..., merge=False)``, ``split``,
        ``move_body(..., copy=True)``, ``delete_body``, and
        ``intersect`` update the list. No OpenCASCADE.
        """
        from kenforma.part.multibody import named_bodies
        return named_bodies(self)

    def named_faces(self) -> list:
        """All ACTIVE named faces on the current B-rep. Sorted by identifier.

        Returns a list of ``NamedFace`` instances. ACTIVE means the face
        is currently on the B-rep boundary — has not been split, removed,
        absorbed by a boolean, or merged into another face.
        """
        self._ensure_face_registry()
        return self._face_registry.active_faces()

    def all_named_faces(self) -> list:
        """Every named face the part has ever known about, regardless of
        status. Used for debugging propagation."""
        self._ensure_face_registry()
        return self._face_registry.all_faces()

    def named_face(self, name_or_alias: str):
        """Look up a named face by identifier or alias.

        Raises ``KeyError`` if neither matches, or ``FaceNotActiveError``
        with a precise diagnostic if the face exists but isn't ACTIVE
        (was split, removed, absorbed, or merged).

        **One miss gets a reason rather than a bare key**: an identifier
        whose leading segment names a feature nothing builds — a
        boolean — cannot resolve, and saying so is the
        difference between "you spelled it wrong" and "kenforma does not
        build this yet". Before ``propagate_mirror`` learned to stop
        naming, ``Mir.Boss.top`` resolved to a face that was not on the
        solid; the honest failure needs to say why it now does not, or
        the fix reads as a regression. The same shape as
        ``PatternRef``'s "is in the pattern's skip list", for the same
        reason.
        """
        self._ensure_face_registry()
        from kenforma.part.flex import refuse_named_face_after_flex
        refuse_named_face_after_flex(self)
        face = self._face_registry.find(name_or_alias)
        if face is None:
            registration = getattr(self, '_registration_registry', None)
            if registration is not None:
                face = registration.find(name_or_alias)
        if face is None:
            raise KeyError(self._unresolved_face_reason(name_or_alias))
        # If alias was looked up, use the underlying identifier for the
        # status check.
        from kenforma.geometry import FaceStatus
        if face.status != FaceStatus.ACTIVE:
            return self._face_registry.get_active(face.identifier)
        return face

    def face(self, name_or_alias):
        """Look up a named face. Alias of :meth:`named_face`.

        SolidWorks-style ``part.face('Pad.top')`` for extrude
        ``up_to=`` targets. A ``NamedFace`` is returned unchanged
        after the same ACTIVE check ``named_face`` applies.
        """
        ident = getattr(name_or_alias, 'identifier', None)
        if ident:
            name_or_alias = ident
        return self.named_face(name_or_alias)

    def _unresolved_face_reason(self, name_or_alias: str) -> str:
        """The message for a ``named_face`` miss.

        Plain identifier unless the leading segment names an unbuilt
        feature, in which case the kind and the fact are named. Kept off
        the happy path — this runs only when a lookup has already
        failed, so it may walk the feature index.
        """
        from kenforma.geometry._propagation import UNBUILT_FEATURE_KINDS
        from kenforma.part.feature_names import (
            lookup_face_source, split_selector,
        )

        head, _rest = split_selector(str(name_or_alias))
        node = lookup_face_source(self, head)
        if node is not None and node.kind in UNBUILT_FEATURE_KINDS:
            return (
                f"{name_or_alias!r}: {head!r} is a {node.kind!r} feature, "
                f"which kenforma does not build yet — it warns and leaves "
                f"the solid unchanged — so it names no faces. There is "
                f"nothing under {head + '.'!r} to look up."
            )
        return str(name_or_alias)

    def has_named_face(self, name_or_alias: str) -> bool:
        """True if a face with this identifier or alias exists in the
        registry, regardless of status."""
        self._ensure_face_registry()
        return self._face_registry.has(name_or_alias)

    # ── Named-edge selector (Phase K1 prerequisite) ───────────────────────────

    def named_edge(self, identifier: str):
        """Look up a named edge by identifier: ``<face>.edge_<N>``.

        The selector API D1 built ``NamedEdge`` for and deferred — *"the
        user-facing API for selecting edges waits for D2 when there's
        actual use"*. K1 is that use: a fillet names the edges it rounds,
        and until now the only route was
        ``part.named_face('Boss1.top').edges[0]``, which spells an
        identifier the user already has as a list index.

            part.named_edge('Boss1.top.edge_0')
            part.named_edge('MyAlias.edge_2')     # face alias works too

        The face half accepts anything :meth:`named_face` accepts, so an
        alias resolves the same way — and the returned edge's
        ``identifier`` is built from the face's *canonical* identifier,
        not the alias it was reached by, so two spellings of the same
        edge compare equal.

        Raises, rather than returning ``None`` for any of it:

        ``ValueError``
            The identifier is not of the form ``<face>.edge_<N>``.
        ``KeyError`` / ``FaceNotActiveError``
            From :meth:`named_face`, unchanged — the face does not
            exist, or exists but was split, removed, absorbed or merged.
        ``RuntimeError``
            The face is fine but its edges could not be enumerated, with
            the reason named. **This is the one that matters**: without
            OpenCASCADE every face reports zero edges, so an index that
            is out of range for a missing edge list is not the same
            answer as one out of range for a real one. Silently
            conflating them is how a fillet would build empty on CI and
            solid on a laptop.
        ``IndexError``
            The edge list was enumerated and ``N`` is past its end. The
            message says how many edges the face actually has.
        """
        face_name, separator, index_text = identifier.rpartition('.edge_')
        if not separator or not face_name:
            raise ValueError(
                f"Not an edge identifier: {identifier!r}. Expected "
                f"'<face>.edge_<N>', e.g. 'Boss1.top.edge_0'."
            )
        if not index_text.isdigit():
            raise ValueError(
                f"Not an edge identifier: {identifier!r}. The part after "
                f"'.edge_' must be a non-negative integer, got "
                f"{index_text!r}."
            )

        face = self.named_face(face_name)
        edges = face.edges
        if not edges:
            raise RuntimeError(
                f"Cannot resolve {identifier!r}: "
                f"{face.edges_unavailable_reason()}."
            )
        index = int(index_text)
        if index >= len(edges):
            raise IndexError(
                f"{identifier!r} is out of range: {face.identifier!r} has "
                f"{len(edges)} edges (edge_0 to edge_{len(edges) - 1})."
            )
        return edges[index]

    @property
    def external_references(self) -> tuple:
        """In-context links this part holds to another component."""
        return tuple(getattr(self, '_external_references', ()) or ())

    def load_external_references(self, payload) -> None:
        from kenforma.assembly.external import load_part_external_references
        load_part_external_references(self, payload)

    def edge(self, identifier: str):
        """Named edge for convert and other selectors.

        ``part.edge('Pad.top.edge_0')`` is :meth:`named_edge`. The
        identifier ``sk.convert(..., live=True)`` persists so a
        rebuild can re-derive from the current edge.
        """
        return self.named_edge(identifier)

    # ── Pattern-instance addressing (Phase D1 Commit 5) ───────────────────────

    def pattern(self, name: str):
        """Address a pattern's instances: ``PatternRef``.

            part.pattern('ToothPattern').instance(2).face('wall')
            # → the NamedFace 'ToothPattern.instance_2.GapCut.wall'

        The identifiers have resolved as strings since D1 shipped;
        what this adds is not having to build them. It matters most for
        instance 0, which keeps the patterned feature's own names
        (``GapCut.wall``) while every other instance is namespaced — so
        a loop that assembles the string by hand needs a special case
        that is easy to get wrong in a way which still resolves.

        Raises ``KeyError`` if no feature has this name,
        :class:`AmbiguousFeatureName` if more than one does, and
        ``NotAPatternError`` (a ``ValueError``) if the feature exists
        but is not a pattern, naming the kind it actually is.
        """
        from kenforma.geometry.pattern_ref import (
            NotAPatternError, PATTERN_KINDS, PatternRef,
        )

        try:
            node = self._feature_index[name]
        except KeyError:
            node = None
        if node is None:
            raise KeyError(
                f"No feature named {name!r} on part {self.name!r}."
            )
        if node.kind not in PATTERN_KINDS:
            raise NotAPatternError(
                f"Feature {name!r} is a {node.kind!r}, not a pattern. "
                f"Only {' and '.join(PATTERN_KINDS)} have instances to "
                f"address."
            )
        return PatternRef(self, node)

    def rename_face(
        self,
        identifier: str,
        alias: str,
        *,
        signature=None,
        warn_on_mismatch: bool = True,
    ) -> None:
        """Set or change the alias for a face.

        Raises if the alias is invalid, collides with the reserved
        identifier pattern, or is already in use on another face.

        For imported STEP faces, automatically records a
        :class:`~kenforma.geometry.registry.FaceGeometricSignature` (when
        OpenCASCADE is available). If an explicit ``signature`` is provided
        and the face at ``identifier`` no longer matches (e.g. after STEP
        regeneration renumbered sort-order IDs), re-binds to the matching
        face or emits :class:`~kenforma.geometry.registry.FaceAliasMismatchWarning`
        (#4803).

        This call does not push the undo stack. Inside
        :meth:`undo_group` the alias is still part of the one entry,
        because the group commits when the part's state differs at
        exit. Recording an ungrouped ``rename_face`` is a follow-up.
        """
        from kenforma.geometry.registry import FaceGeometricSignature

        self._ensure_face_registry()
        explicit_sig = signature is not None
        if isinstance(signature, dict):
            signature = FaceGeometricSignature.from_dict(signature)
        if signature is None:
            from kenforma.geometry.step_import import imported_face_signature
            signature = imported_face_signature(self, identifier)
        self._ensure_face_registry()
        if self._registration_registry_store is self._face_registry_store:
            from kenforma.geometry._propagation import clone_unaliased_registry
            self._registration_registry_store = clone_unaliased_registry(
                self._face_registry_store,
            )
        self._face_registry.set_alias(identifier, alias, signature=signature)
        if explicit_sig and signature is not None:
            from kenforma.geometry.step_import import imported_feature_face_signatures
            cands = imported_feature_face_signatures(self)
            if cands:
                self._face_registry.rebind_aliases(
                    cands, warn_on_mismatch=warn_on_mismatch,
                )

    def rebind_face_aliases(self, *, warn_on_mismatch: bool = True) -> dict[str, str]:
        """Re-verify and re-bind imported STEP face aliases by geometric signature (#4803)."""
        from kenforma.geometry.step_import import imported_feature_face_signatures

        self._ensure_face_registry()
        cands = imported_feature_face_signatures(self)
        if not cands:
            return {}
        return self._face_registry.rebind_aliases(
            cands, warn_on_mismatch=warn_on_mismatch,
        )

    def clear_alias(self, identifier_or_alias: str) -> None:
        """Remove the alias for a face. Accepts the face's identifier
        or its current alias. Idempotent."""
        self._ensure_face_registry()
        self._face_registry.clear_alias(identifier_or_alias)

    def aliases(self) -> dict[str, str]:
        """``alias → identifier`` mapping for all named-face aliases on
        this part."""
        self._ensure_face_registry()
        return self._face_registry.aliases()

    # ── Datums (Phase D5.1) ───────────────────────────────────────────────────

    @property
    def datums(self) -> dict:
        """``letter → Datum`` for every datum declared on this part.

        A copy: the table is maintained through ``NamedFace.as_datum``
        and ``clear_datum`` so the letter rules and the one-letter-per-
        face rule cannot be bypassed by writing into it.
        """
        return dict(getattr(self, '_datums', {}))

    def datum(self, letter: str):
        """The ``Datum`` declared under ``letter``.

        Raises ``KeyError`` naming what *is* declared, so a typo reads
        as a typo rather than as a missing feature.
        """
        table = getattr(self, '_datums', {})
        key = str(letter).strip().upper()
        if key not in table:
            declared = ', '.join(sorted(table)) or '(none)'
            raise KeyError(
                f'No datum {key!r} on part {self._name!r}. Declared: '
                f'{declared}.')
        return table[key]

    def clear_datum(self, letter: str) -> None:
        """Undeclare a datum. Idempotent.

        The way out of ``DatumLetterInUseError``, and what an author
        reaches for after a ``DatumFaceConsumedError`` before
        re-declaring on a face that is still there.
        """
        getattr(self, '_datums', {}).pop(str(letter).strip().upper(), None)
        from kenforma.geometry.datum import clear_datum_targets_for
        clear_datum_targets_for(self, letter)

    @property
    def datum_targets(self) -> tuple:
        """Every Y14.5 §4.24 target declared on this part.

        A copy, letter then index. The table is maintained
        through ``NamedFace.datum_target`` and
        ``clear_datum_target``.
        """
        table = getattr(self, '_datum_targets', None) or {}
        return tuple(
            table[key] for key in sorted(table)
        )

    def clear_datum_target(self, letter: str, index: int) -> None:
        """Undeclare one datum target. Idempotent."""
        from kenforma.geometry.datum import clear_datum_target
        clear_datum_target(self, letter, index)

    # ── Geometric tolerances (Phase D7.1) ─────────────────────────────────────

    @property
    def tolerances(self) -> tuple:
        """Every geometric tolerance declared on this part, in
        declaration order.

        A copy, as ``datums`` is: the table is maintained through
        ``NamedFace.tolerance`` and ``clear_tolerance`` so the
        one-characteristic-per-face rule cannot be bypassed by writing
        into it.
        """
        return tuple(getattr(self, '_tolerances', ()))

    def clear_tolerance(self, face_id, characteristic=None) -> None:
        """Undeclare tolerances on a face. Idempotent.

        With a ``characteristic``, drops that one; without, drops every
        tolerance on the face. The way out of
        ``ToleranceAlreadyDeclaredError``, and what an author reaches
        for after a ``ToleranceFaceConsumedError`` before re-declaring
        on a face that is still there.

        ``face_id`` takes a ``NamedFace`` or its identifier, because the
        errors that send you here quote an identifier and the code that
        calls you usually holds a face.
        """
        table = getattr(self, '_tolerances', None)
        if not table:
            return
        wanted = getattr(face_id, 'identifier', face_id)
        self._tolerances = [
            t for t in table
            if not (t.face_id == wanted
                    and (characteristic is None
                         or t.characteristic is characteristic))
        ]
        self._forget_last_pmi()

    @property
    def dimensions(self) -> tuple:
        """Every size/location dimension declared on this part.

        A copy, as ``tolerances`` is: the table is maintained through
        ``NamedFace.dimension`` and ``clear_dimension`` so the
        one-kind-per-face-set rule cannot be bypassed by writing
        into it. Empty when nobody has done dimensions-as-MBD,
        which is every shipped part today.
        """
        return tuple(getattr(self, '_dimensions', ()))

    def clear_dimension(self, face_id, kind=None) -> None:
        """Undeclare dimensions that name ``face_id``. Idempotent.

        With a ``kind``, drops that one; without, drops every
        dimension that names the face. ``face_id`` takes a
        ``NamedFace`` or its identifier.
        """
        table = getattr(self, '_dimensions', None)
        if not table:
            return
        wanted = getattr(face_id, 'identifier', face_id)
        if kind is not None:
            from kenforma.geometry.dimension import DimensionKind
            if not isinstance(kind, DimensionKind):
                kind = DimensionKind(kind)
        self._dimensions = [
            d for d in table
            if not (wanted in d.face_ids
                    and (kind is None or d.kind is kind))
        ]
        self._forget_last_pmi()

    def _forget_last_pmi(self) -> None:
        """Drop ``_last_pmi`` when that record is no longer on the part."""
        last = getattr(self, '_last_pmi', None)
        if last is None:
            return
        dimensions = getattr(self, '_dimensions', ()) or ()
        tolerances = getattr(self, '_tolerances', ()) or ()
        if last not in dimensions and last not in tolerances:
            self._last_pmi = None

    # ── Suspended annotations (Andrew's decision, 2026-09-08) ─────────────────

    @property
    def suspended_datums(self) -> dict:
        """``letter → Suspension`` for every datum a suppressed feature
        has put into the suspended state.

        Empty for every part that suppresses nothing, which is nearly
        all of them. The declaration itself stays in :attr:`datums` —
        suspension is a state it is in, not a removal — and the entry
        here goes away by itself on the rebuild that follows
        ``unsuppress``. See ``kenforma/geometry/_suspension.py``.
        """
        from kenforma.geometry._suspension import suspended_datums
        return suspended_datums(self)

    @property
    def suspended_tolerances(self) -> tuple:
        """Every geometric tolerance suspended by a suppressed feature,
        in a stable order. :attr:`suspended_datums`' twin.
        """
        from kenforma.geometry._suspension import suspended_tolerances
        return suspended_tolerances(self)

    @property
    def suspended_annotations(self) -> tuple:
        """Both of the above, datums first in letter order.

        The one call the drawing layer makes: ``Drawing.export`` warns
        about what is in here and ``Drawing.release`` refuses on it.
        """
        from kenforma.geometry._suspension import suspended_annotations
        return suspended_annotations(self)

    # ── Undo / redo (snapshot-based) ──────────────────────────────────────────



    @staticmethod
    def _feature_geometry_hashes(features) -> tuple:
        """One ``feature_geometry_hash`` per feature, in one walk.

        ``resolved`` is the name-keyed view of features already
        visited, so each call digests that node only. Passing the
        live part would walk the whole list again. Snapshot copies
        are hashed against this list, not against the live part.
        """
        from kenforma.geometry.hashing import (
            GeometryHashError,
            _combine_name_digests,
            feature_geometry_hash,
        )

        resolved: dict[str, str] = {}
        buckets: dict[str, list[str]] = {}
        hashes = []
        for feature in features:
            try:
                digest = feature_geometry_hash(feature, resolved=resolved)
            except GeometryHashError:
                # Curve sketches are refused by the public hash on
                # purpose. The exit check still has to tell two of
                # them apart, and must not raise on an empty group.
                if not Part._feature_has_curve_sketch(feature):
                    raise
                digest = Part._curve_feature_digest(feature, resolved)
            name = feature.name
            bucket = buckets.setdefault(name, [])
            bucket.append(digest)
            resolved[name] = _combine_name_digests(bucket)
            hashes.append(digest)
        return tuple(hashes)

    @staticmethod
    def _feature_has_curve_sketch(feature) -> bool:
        params = getattr(feature, 'params', None) or {}
        for value in params.values():
            if (type(value).__name__ == 'Sketch'
                    and (getattr(value, '_curves', None) or {})):
                return True
        return False

    @staticmethod
    def _curve_feature_digest(feature, resolved: dict) -> str:
        """Digest one feature whose sketch the public hash refuses.

        Same shape as ``_feature_digest``, with each curve sketch
        written out instead of raising. Callers use this only after
        ``feature_geometry_hash`` has already refused the node.
        """
        import hashlib

        from kenforma.geometry.hashing import (
            _REFERENCE_KEYS, _reference, _value,
        )

        name = feature.name
        kind = feature.kind
        params = getattr(feature, 'params', None) or {}
        lines = [f'kind|{kind}', f'name|{name}']
        for key in sorted(params, key=str):
            where = f'feature {name!r} ({kind}) parameter {key!r}'
            value = params[key]
            if (type(value).__name__ == 'Sketch'
                    and (getattr(value, '_curves', None) or {})):
                text = Part._sketch_text_with_curves(value, where=where)
            elif key in _REFERENCE_KEYS:
                text = _reference(value, resolved, where=where)
            else:
                text = _value(value, where=where)
            lines.append(f'param|{key}|{text}')
        if getattr(feature, 'suppressed', False):
            lines.append('suppressed|true')
        return hashlib.sha256('\n'.join(lines).encode('utf-8')).hexdigest()

    @staticmethod
    def _sketch_text_with_curves(sketch, *, where: str) -> str:
        """Sketch text, including ``_curves`` the public hash skips."""
        from kenforma.geometry.hashing import _num, _sketch_entities

        class _CurvesHidden:
            def __init__(self, inner):
                self._inner = inner
                self._curves = {}

            def __getattr__(self, item):
                return getattr(self._inner, item)

        lines = list(_sketch_entities(_CurvesHidden(sketch), where=where))
        curves = getattr(sketch, '_curves', None) or {}
        for curve_name in sorted(curves):
            lines.append(Part._curve_entity_line(
                curves[curve_name], where=where,
            ))
        return 'sketch:[' + '\n'.join(sorted(lines)) + ']'

    @staticmethod
    def _curve_entity_line(curve, *, where: str) -> str:
        from kenforma.geometry.hashing import _num

        name = getattr(curve, '_name', '') or ''
        form = getattr(curve, '_form', '')
        closed = 'true' if getattr(curve, '_closed', False) else 'false'
        n = getattr(curve, '_n', 0)
        points = getattr(curve, '_points', None)
        if points is not None:
            coords = ','.join(
                f'({_num(row[0], where=where)},{_num(row[1], where=where)})'
                for row in points
            )
            body = f'[{coords}]'
        else:
            bits = []
            for attr in ('_t_range', '_x_range'):
                span = getattr(curve, attr, None)
                if span is None:
                    continue
                # t is a parameter. x is a length in the curve's units.
                units = (getattr(curve, '_units', None)
                         if attr == '_x_range' else None)
                bits.append(attr + '=' + ','.join(
                    _num(Part._curve_span_number(v, units=units), where=where)
                    for v in span
                ))
            for attr in ('_x_func', '_y_func', '_f_func', '_g_func'):
                fn = getattr(curve, attr, None)
                if fn is None:
                    continue
                # id() is undo-only. The snapshot holds these objects.
                bits.append(
                    f'{attr}={getattr(fn, "__module__", "")}'
                    f'.{getattr(fn, "__qualname__", "")}@{id(fn)}'
                )
            body = '|'.join(bits)
        return f'curve|{name}|{form}|n={n}|closed={closed}|{body}'

    @staticmethod
    def _curve_span_number(value, *, units=None) -> float:
        """Plain float for one end of a curve range.

        A length quantity is millimetres, via :mod:`kenforma.units`.
        Dropping the unit and keeping the magnitude would make
        ``2*inch`` and ``2*mm`` the same text. A dimensionless
        quantity (a parametric ``t``) keeps its magnitude. A bare
        float in an x range is the curve's ambient length
        (``units.wrap_float``), then millimetres, the same
        conversion ``SketchCurve.evaluate`` uses. On an inch part
        ``2.0`` is two inches. Pass ``units=None`` for ``t``, so a
        bare parameter stays a parameter.
        """
        from kenforma.units import mm

        if hasattr(value, 'to') and hasattr(value, 'dimensionality'):
            if value.dimensionality == mm.dimensionality:
                return float(value.to(mm).magnitude)
            return float(value.magnitude)
        if units is not None:
            return float(units.wrap_float(float(value)).to(mm).magnitude)
        return float(value)

    def _reset_undo_group_state(self) -> None:
        """Drop open-group runtime. History stacks are left alone."""
        self._undo_group_depth = 0
        self._undo_group_label = None
        self._undo_group_dirty = False
        self._undo_group_tokens = []
        self._undo_group_savepoints = []

    def _require_live_feature(self, feature: 'FeatureNode') -> None:
        """Refuse a handle the current tree does not contain.

        The check is identity, not equality. A restore adopts deep
        copies, so a node kept across undo or an aborted group is
        not a member even when its fields still match.
        """
        feature = self._resolve_cow_handle(feature)
        for node in self._features:
            if node is feature:
                return
        raise ValueError(
            'feature handle is stale; re-resolve it by name after undo or rollback'
        )

    # ── Feature suppression + rollback ────────────────────────────────────────


    @property
    def active_features(self) -> list:
        """Features included in the next rebuild.

        Not suppressed, at or before the rollback bar, and not a
        pattern or mirror whose source chain is inactive. The test
        itself is :func:`kenforma.part.active.active_feature_nodes`.
        This property is that list, so the viewport and the B-rep
        cannot grow a second copy of the rule.
        """
        return active_feature_nodes(self)

    # ── Sketch decorator ──────────────────────────────────────────────────────

    # ``sketch``, ``sketch_3d``, and ``derived_sketch`` are registered as
    # ``@register_feature`` plugins in ``kenforma/features/``.

    # ── Feature commands ──────────────────────────────────────────────────────

    # ``extrude``, ``cut_extrude``, ``union``, ``difference``, ``intersection``,
    # ``split``, ``intersect``, ``derived``, ``smooth_union``, ``helix``, and
    # ``polyline_path`` are registered as ``@register_feature`` plugins in
    # ``kenforma/features/``.

    def _resolve_path_feature(self, path_feature):
        """A helix, polyline, or 3D-sketch FeatureNode, or None."""
        if path_feature is None:
            return None
        if type(path_feature).__name__ == 'Sketch3D':
            name = getattr(path_feature, 'name', None)
            for feature in self._features:
                if feature.kind != 'sketch_3d':
                    continue
                stored = (feature.params or {}).get('sketch')
                if feature.name == name or stored is path_feature:
                    return feature
            raise ValueError(
                f"Part.sweep(path_feature={name!r}) is "
                "not a helix, polyline path, or 3D sketch in this part."
            )
        if isinstance(path_feature, FeatureNode):
            node = path_feature
        elif isinstance(path_feature, str):
            node = self.get_feature(path_feature)
            if node is None:
                raise ValueError(
                    f"Part.sweep(path_feature={path_feature!r}) is "
                    "not a helix, polyline path, or 3D sketch in this part."
                )
        else:
            raise TypeError(
                "Part.sweep(path_feature=...) needs a helix, a "
                "polyline path, a 3D sketch, or that feature's name, got "
                f"{type(path_feature).__name__}."
            )
        if getattr(node, 'kind', None) not in (
                'helix', 'polyline_path', 'sketch_3d'):
            raise ValueError(
                f"Part.sweep(path_feature={node.name!r}) is a "
                f"{node.kind!r}, not a helix, polyline path, or 3D sketch."
            )
        return node

    def _sketch_plane_obj(self, sketch):
        from kenforma.part._derived_sketch import PROFILE_SKETCH_KINDS

        name = getattr(sketch, 'name', None)
        for feature in self._features:
            if feature.kind not in PROFILE_SKETCH_KINDS:
                continue
            stored = (feature.params or {}).get('sketch')
            if feature.name == name or stored is sketch:
                return (feature.params or {}).get('plane_obj')
        return None

    def _uv_to_world_si(self, plane_obj, u, v):
        from kenforma.geometry.sketch_frame import sketch_plane_frame
        from kenforma.sketch._base import SketchPlane

        frame = sketch_plane_frame(plane_obj) if plane_obj is not None else None
        if frame is not None:
            origin, ax, ay = frame.origin, frame.ax_x, frame.ax_y
            return (
                origin[0] + u * ax[0] + v * ay[0],
                origin[1] + u * ax[1] + v * ay[1],
                origin[2] + u * ax[2] + v * ay[2],
            )
        offset = float(getattr(plane_obj, 'offset', 0.0) or 0.0)
        plane = getattr(plane_obj, 'plane', SketchPlane.XY) if plane_obj else SketchPlane.XY
        if plane == SketchPlane.XZ:
            return (u, offset, v)
        if plane == SketchPlane.YZ:
            return (offset, u, v)
        return (u, v, offset)

    def _sketch_path_tangents(self, sketch):
        """World-SI tangents and an arc plane normal when the path is an arc."""
        from kenforma.geometry.sweep_path import (
            SAMPLE_COUNT, _construction_entity_ids,
        )

        plane_obj = self._sketch_plane_obj(sketch)
        tangents = []
        has_arc = bool(getattr(sketch, '_arcs', None))

        def _dir(u0, v0, u1, v1):
            a = self._uv_to_world_si(plane_obj, u0, v0)
            b = self._uv_to_world_si(plane_obj, u1, v1)
            return (b[0] - a[0], b[1] - a[1], b[2] - a[2])

        skip = _construction_entity_ids(sketch)
        for line in (getattr(sketch, '_lines', None) or {}).values():
            if id(line) in skip:
                continue
            tangents.append(_dir(line.start.x, line.start.y,
                                 line.end.x, line.end.y))
        for poly in (getattr(sketch, '_polylines', None) or {}).values():
            if id(poly) in skip:
                continue
            pts = (
                getattr(poly, 'points_si', None)
                or getattr(poly, 'points', None)
                or getattr(poly, '_points', None)
                or ()
            )
            coords = []
            for point in pts:
                if hasattr(point, 'x'):
                    coords.append((float(point.x), float(point.y)))
                else:
                    coords.append((float(point[0]), float(point[1])))
            for start, end in zip(coords, coords[1:]):
                tangents.append(_dir(start[0], start[1], end[0], end[1]))
        for arc in (getattr(sketch, '_arcs', None) or {}).values():
            if id(arc) in skip:
                continue
            start = float(getattr(arc, 'start_angle', 0.0)
                          or getattr(arc, '_start_rad', 0.0))
            sweep = float(getattr(arc, 'sweep_angle', 0.0)
                          or getattr(arc, '_sweep_rad', 0.0))
            last = SAMPLE_COUNT - 1
            for index in range(SAMPLE_COUNT):
                angle = start + sweep * (index / last)
                # Tangent of a circle in UV: (-R sin θ, R cos θ).
                tangents.append(_dir(
                    math.cos(angle), math.sin(angle),
                    math.cos(angle) - math.sin(angle) * 1e-3,
                    math.sin(angle) + math.cos(angle) * 1e-3,
                ))
        plane_normal = None
        if has_arc:
            from kenforma.geometry.sketch_frame import sketch_plane_frame
            from kenforma.sketch._base import SketchPlane

            frame = (
                sketch_plane_frame(plane_obj)
                if plane_obj is not None else None
            )
            if frame is not None:
                plane_normal = frame.normal
            else:
                plane = (
                    getattr(plane_obj, 'plane', SketchPlane.XY)
                    if plane_obj else SketchPlane.XY
                )
                if plane == SketchPlane.XZ:
                    plane_normal = (0.0, 1.0, 0.0)
                elif plane == SketchPlane.YZ:
                    plane_normal = (1.0, 0.0, 0.0)
                else:
                    plane_normal = (0.0, 0.0, 1.0)
        return tuple(tangents), plane_normal

    def _check_sweep_binormal(self, path_kind, path_node, spine_sk,
                              orientation, binormal, stored):
        from kenforma.geometry.sweep_path import (
            HELIX_AXIS, binormal_check_tangents, helix_sample_tangents,
            polyline_sample_tangents,
        )

        resolved = stored.get('orientation')
        if resolved != 'binormal' and orientation != 'binormal':
            return
        direction = stored.get('binormal') or binormal or HELIX_AXIS
        plane_normal = None
        if path_kind == 'helix' and path_node is not None:
            params = path_node.params or {}
            tangents = helix_sample_tangents(
                params['radius_si'], params['pitch_si'], params['turns'],
                params['hand'], params.get('end_radius_si'),
            )
        elif path_kind == 'polyline' and path_node is not None:
            tangents = polyline_sample_tangents(
                (path_node.params or {}).get('points_si') or ())
        elif path_kind == 'sketch' and spine_sk is not None:
            tangents, plane_normal = self._sketch_path_tangents(spine_sk)
        else:
            tangents = ((0.0, 0.0, 1.0),)
        binormal_check_tangents(direction, tangents, plane_normal)

    def _sweep_thin_si(self, thin, thin_dir, *, _method: str):
        """``(thin_si, thin_dir, display)``. All None when ``thin`` is None."""
        if thin is None:
            return None, 'both', None
        thin_si = self._to_si_length(thin, _method=_method, _arg_name='thin')
        direction = 'both' if thin_dir is None else str(thin_dir)
        return thin_si, direction, thin

    def _resolve_sweep_guide(self, ref):
        sk = self._resolve_sketch_ref(
            ref, _method='Part.sweep', _arg_name='guides')
        try:
            return self._require_path(
                sk, _method='Part.sweep', _arg_name='guides')
        except ValueError:
            curves = getattr(sk, '_curves', None) or {}
            if curves and not getattr(sk, '_circles', None) and not getattr(
                    sk, '_ellipses', None):
                return sk
            raise

    def _sweep_guide_names(
            self, feature_name, profile, guides,
            path_kind, path_node, spine_sk):
        from kenforma.geometry.sweep_path import (
            GUIDE_EMPTY, GUIDE_MULTI_EDGE, GUIDE_NOT_TOUCHING, GUIDE_TOO_MANY,
            POINT_GAP_M, spine_edge_count,
        )

        if guides is None:
            return []
        refs = self._flatten_loft_guides(guides)
        pairs = []
        for ref in refs:
            sk = self._resolve_sweep_guide(ref)
            pairs.append((sk.name, sk))
        if len(pairs) > 1:
            raise ValueError(
                GUIDE_TOO_MANY.format(name=feature_name, n=len(pairs)))
        names = [name for name, _sk in pairs]
        if names and spine_edge_count(
                path_kind=path_kind, path_node=path_node,
                spine_sk=spine_sk) > 1:
            raise ValueError(GUIDE_MULTI_EDGE.format(name=feature_name))
        for name, guide in pairs:
            guide_pts = self._loft_path_points_m(guide)
            if (
                    not guide_pts
                    or self._polyline_length_m(guide_pts) <= POINT_GAP_M):
                raise ValueError(GUIDE_EMPTY.format(g=name))
            if not self._sweep_guide_touches_profile(guide, profile):
                raise ValueError(GUIDE_NOT_TOUCHING.format(g=name))
        return names

    def _sweep_guide_touches_profile(self, guide, profile) -> bool:
        from kenforma.geometry.sweep_path import GUIDE_TOUCH_M

        guide_pts = self._loft_path_points_m(guide)
        if not guide_pts:
            return False
        return self._sweep_point_to_profile_m(
            guide_pts[0], profile) <= GUIDE_TOUCH_M

    @staticmethod
    def _polyline_length_m(pts) -> float:
        total = 0.0
        for a, b in zip(pts, pts[1:]):
            total += (
                (b[0] - a[0]) ** 2
                + (b[1] - a[1]) ** 2
                + (b[2] - a[2]) ** 2
            ) ** 0.5
        return total

    def _sweep_profile_plane_on(self, plane):
        """``(origin, normal)`` of a sketch plane, in metres."""
        from kenforma.geometry.sketch_frame import sketch_plane_frame
        from kenforma.sketch._base import SketchPlane

        frame = sketch_plane_frame(plane) if plane is not None else None
        if frame is not None:
            return frame.origin, frame.normal
        offset = float(getattr(plane, 'offset', 0.0)) if plane else 0.0
        kind = (
            getattr(plane, 'plane', SketchPlane.XY) if plane else SketchPlane.XY
        )
        if kind == SketchPlane.XZ:
            return (0.0, offset, 0.0), (0.0, 1.0, 0.0)
        if kind == SketchPlane.YZ:
            return (offset, 0.0, 0.0), (1.0, 0.0, 0.0)
        return (0.0, 0.0, offset), (0.0, 0.0, 1.0)

    def _sweep_point_to_profile_m(self, point, profile) -> float:
        """Metres from ``point`` to the profile curves in the profile plane.

        The in-plane gap to the curve and the out-of-plane offset are
        combined as ``hypot``. A circle uses the circle, not the sphere
        through its centre.
        """
        plane = self._plane_for_sketch(profile)
        origin, normal = self._sweep_profile_plane_on(plane)
        px, py, pz = point
        out = (
            (px - origin[0]) * normal[0]
            + (py - origin[1]) * normal[1]
            + (pz - origin[2]) * normal[2]
        )
        proj = (
            px - out * normal[0],
            py - out * normal[1],
            pz - out * normal[2],
        )
        circles = list((getattr(profile, '_circles', None) or {}).values())
        if len(circles) == 1:
            circ = circles[0]
            center = self._loft_xy_to_m(
                plane, float(circ.center.x), float(circ.center.y))
            radius = float(circ.radius)
            rho = (
                (proj[0] - center[0]) ** 2
                + (proj[1] - center[1]) ** 2
                + (proj[2] - center[2]) ** 2
            ) ** 0.5
            return (abs(rho - radius) ** 2 + out * out) ** 0.5
        pts = self._loft_section_points_m(profile)
        if pts:
            return (
                self._point_to_polyline_m(proj, pts) ** 2 + out * out
            ) ** 0.5
        from kenforma.sketch._spline_loop import construction_entity_ids
        skip = construction_entity_ids(profile)
        lines = [
            ln for ln in (getattr(profile, '_lines', None) or {}).values()
            if id(ln) not in skip
        ]
        if len(lines) == 1:
            ln = lines[0]
            return (
                self._point_to_polyline_m(proj, [
                    self._loft_xy_to_m(
                        plane, float(ln.start.x), float(ln.start.y)),
                    self._loft_xy_to_m(
                        plane, float(ln.end.x), float(ln.end.y)),
                ]) ** 2 + out * out
            ) ** 0.5
        return float('inf')

    def _sweep_profile_inradius_si(self, sketch):
        circles = list((getattr(sketch, '_circles', None) or {}).values())
        if len(circles) == 1:
            return float(circles[0].radius)
        # Span in the sketch's own 2D frame: a world x/y box is wrong
        # (and float-noise thin) for a section off the XY plane.
        polys = list((getattr(sketch, '_polylines', None) or {}).values())
        if len(polys) == 1 and polys[0].points_si:
            pts = [
                (float(x), float(y), 0.0)
                for x, y in polys[0].points_si
            ]
        else:
            pts = self._loft_section_points_m(sketch) or []
        if len(pts) < 3:
            return None
        xs = [p[0] for p in pts]
        ys = [p[1] for p in pts]
        width = max(xs) - min(xs)
        height = max(ys) - min(ys)
        span = min(width, height)
        if span <= 0.0:
            return None
        return 0.5 * span

    def _refuse_sweep_thin_too_thick(
            self, feature_name, profile, thin_si, thin_dir, thin_display):
        from kenforma.geometry.sweep_path import THIN_TOO_THICK

        if thin_si is None:
            return
        inward = float(thin_si)
        if thin_dir == 'outside':
            return
        if thin_dir == 'both':
            inward = float(thin_si) * 0.5
        inradius = self._sweep_profile_inradius_si(profile)
        if inradius is None:
            return
        if inward >= inradius - 1e-12:
            shown = thin_display if thin_display is not None else (
                f'{float(thin_si) * 1000.0:g} mm')
            raise ValueError(
                THIN_TOO_THICK.format(name=feature_name, t=shown))

    # ``sweep``, ``cut_sweep``, and ``cut_revolve`` are registered as ``@register_feature``
    # plugins in ``kenforma/features/``.

    def _current_z_offset(self) -> float:
        """Current Z stacking position in SI meters."""
        return getattr(self, '_z_stack', 0.0)

    def _advance_z_stack(self, delta_si: float) -> None:
        """Advance the Z stacking position by delta_si meters."""
        self._z_stack = getattr(self, '_z_stack', 0.0) + delta_si

    # ``revolve``, ``loft``, ``boundary``, ``import_step``, ``import_iges``, ``shell``, and ``draft`` are
    # registered as ``@register_feature`` plugins in ``kenforma/features/``.

    def draft_analysis(self, pull='Z', angle=None):
        """Classify named faces against a mould pull. Read-only.

        ``pull`` is the same vocabulary :meth:`draft` uses (``'Z'``,
        ``'+Z'``, a 3-vector, or a :class:`ReferenceAxis`). ``angle``
        is the required draft, an angle Quantity (``1 * deg``).

        Returns a :class:`~kenforma.analysis.draft.DraftReport` whose
        faces are ``positive``, ``negative``, ``requires-draft``,
        ``straddle``, or ``unknown``. Classification samples B-rep
        normals (OCC) and is never inferred from the analytic type
        alone. This is not a feature: nothing is registered and the
        save format does not change. The viewport colour overlay is
        a compiler opt-in from that report.

            report = part.draft_analysis(pull='Z', angle=1 * deg)
            assert report.kind_of('Boss.top') == 'positive'
        """
        from kenforma.analysis.draft import analyze_draft

        angle_si = self._to_si_angle(
            angle, _method='Part.draft_analysis', _arg_name='angle')
        if angle_si is None:
            raise TypeError(
                "Part.draft_analysis(angle=...) requires an angle Quantity "
                "(e.g. 1 * deg)."
            )
        if angle_si < 0.0:
            raise ValueError(
                "Part.draft_analysis(angle=...) needs a non-negative "
                "required draft."
            )
        try:
            return analyze_draft(self, pull=pull, angle=angle_si)
        except ValueError as exc:
            raise ValueError(
                f"Part.draft_analysis(pull=...) {exc}."
            ) from exc

    # ``thicken`` and ``offset_face`` are registered as ``@register_feature``
    # plugins in ``kenforma/features/``.

    # ``delete_face``, ``move_face``, and ``rotate_face`` are registered as
    # ``@register_feature`` plugins in ``kenforma/features/``.

    # ``wrap`` is registered as a ``@register_feature`` plugin in
    # ``kenforma/features/wrap.py``.

    def _rotate_face_axis(self, axis, *, label: str):
        """``(origin_si, unit direction)`` for ``Part.rotate_face``."""
        from kenforma.part.face_ops import ZERO_AXIS

        if isinstance(axis, (list, tuple)) and len(axis) == 2:
            origin, direction = axis
            origin_si = self._point3(
                origin, method='Part.rotate_face', arg='axis')
            return origin_si, self._rotate_face_direction(
                direction, label=label)

        if isinstance(axis, str):
            axis = self.named_edge(axis)
        try:
            direction, point, _named = self._axis_placement(axis)
        except TypeError as exc:
            raise TypeError(
                "Part.rotate_face(axis=...) needs (origin, direction) "
                "of a point and a vector, a straight named edge, or "
                f"part.axis.X/Y/Z, got {type(axis).__name__}."
            ) from exc
        origin_si = point or (0.0, 0.0, 0.0)
        mag = math.sqrt(sum(c * c for c in direction))
        if mag == 0.0 or not math.isfinite(mag):
            raise ValueError(ZERO_AXIS.format(name=label))
        return (
            tuple(float(c) for c in origin_si),
            tuple(float(c) / mag for c in direction),
        )

    def _rotate_face_direction(self, direction, *, label: str):
        """Unit 3-vector; Quantities or bare numbers."""
        from kenforma.part.face_ops import ZERO_AXIS
        from kenforma.units import meter

        if not (isinstance(direction, (list, tuple)) and len(direction) == 3):
            raise TypeError(
                "Part.rotate_face(axis=...) direction must be a "
                f"3-vector, got {type(direction).__name__}."
            )
        comps = []
        for raw in direction:
            if hasattr(raw, 'to'):
                try:
                    comps.append(float(raw.to(meter).magnitude))
                except pint.errors.DimensionalityError:
                    comps.append(float(raw.magnitude))
            else:
                try:
                    comps.append(float(raw))
                except (TypeError, ValueError) as exc:
                    raise TypeError(
                        "Part.rotate_face(axis=...) direction must be "
                        "a 3-vector of numbers or Quantities, got "
                        f"{type(raw).__name__}."
                    ) from exc
        if not all(math.isfinite(c) for c in comps):
            raise ValueError(ZERO_AXIS.format(name=label))
        mag = math.sqrt(sum(c * c for c in comps))
        if mag == 0.0:
            raise ValueError(ZERO_AXIS.format(name=label))
        return tuple(comps)

    # ── Angled datum planes and wrapped sections ─────────────────────────────

    _RESERVED_PLANE_NAMES = frozenset({'XY_plane', 'XZ_plane', 'YZ_plane'})
    _RESERVED_AXIS_NAMES = frozenset({'X', 'Y', 'Z'})

    def _claim_geometry_name(self, name: str, error_cls) -> None:
        """One namespace for planes, wraps, features, and XY/XZ/YZ."""
        if (name in self._RESERVED_PLANE_NAMES
                or name in self._RESERVED_AXIS_NAMES
                or name in self._feature_index
                or name in getattr(self, '_datum_planes', {})
                or name in getattr(self, '_datum_axes', {})
                or name in getattr(self, '_datum_points', {})
                or name in getattr(self, '_datum_csys', {})):
            raise error_cls(
                f"'{name}' is already used by a plane, a feature, or a "
                f"wrapped section.",
                code='duplicate_name')

    def _lookup_wrapped(self, ref):
        """A ``WrappedSection`` from the object, its node, or its name."""
        from kenforma.geometry.wrap_sketch import WrappedSection

        if isinstance(ref, WrappedSection):
            return ref
        node = ref if isinstance(ref, FeatureNode) else None
        if isinstance(ref, str):
            node = self._feature_index.get(ref)
        if node is None or getattr(node, 'kind', None) != 'wrapped_section':
            return None
        params = node.params or {}
        return WrappedSection(
            name=node.name,
            sketch_name=params.get('sketch') or '',
            surface=params.get('surface') or 'cylinder',
            radius=float(params.get('radius') or 0.0),
            half_angle=params.get('half_angle'),
            axis=tuple(params.get('axis') or (0.0, 0.0, 1.0)),
            origin=tuple(params.get('origin') or (0.0, 0.0, 0.0)),
            carrier=params.get('carrier'),
        )

    def _refuse_wrapped(self, ref, *, feature: str, verb: str) -> None:
        section = self._lookup_wrapped(ref)
        if section is None:
            return
        from kenforma.geometry.wrap_sketch import (
            WrapLoftError, planar_refusal,
        )
        raise WrapLoftError(planar_refusal(feature, section.sketch_name, verb))

    def _point3(self, point, *, method: str, arg: str) -> tuple:
        if isinstance(point, (list, tuple)) and len(point) == 3:
            return tuple(self._to_si_length(component, _method=method, _arg_name=arg)
                         for component in point)
        raise TypeError(
            f"{method}({arg}=...) needs a point of three length "
            f"Quantities, got {type(point).__name__}.")

    def _axis_placement(self, axis):
        """``(direction, point_on_axis or None, named_edge)``."""
        from kenforma.geometry.datum_plane import PlaneConstructionError
        from kenforma.geometry.edge import EdgeFrame

        if isinstance(axis, ReferenceAxis):
            direction = tuple(float(c) for c in axis.direction)
            origin = tuple(float(c) for c in getattr(
                axis, 'origin', (0.0, 0.0, 0.0)))
            # Principal X/Y/Z through the world origin keep the
            # shipped (direction, None, False) form so
            # plane_through_axis frames stay bit-identical.
            if (axis.name in ('X', 'Y', 'Z')
                    and origin == (0.0, 0.0, 0.0)):
                return direction, None, False
            return direction, origin, True
        if isinstance(axis, EdgeFrame):
            frame = axis
        else:
            raw = getattr(axis, 'frame', None)
            # NamedEdge.frame is a method; EdgeFrame is an attribute.
            frame = raw() if callable(raw) else raw
        if isinstance(frame, EdgeFrame):
            if frame.kind != 'line' or frame.direction is None:
                raise PlaneConstructionError(
                    'named edge is not a line.', code='not_a_line')
            return (tuple(float(c) for c in frame.direction),
                    tuple(float(c) for c in frame.point), True)
        raise TypeError(
            "Part.plane_through_axis(axis=...) needs part.axis.X/Y/Z, "
            "a user reference axis, or a straight named edge, got "
            f"{type(axis).__name__}.")

    def _store_datum(self, frame, placement: str, name: str) -> ReferencePlane:
        from kenforma.geometry.sketch_frame import sketch_plane_enum_for_frame

        enum_name = sketch_plane_enum_for_frame(frame) or 'XY'
        offset = sum(o * n for o, n in zip(frame.origin, frame.normal))
        plane = ReferencePlane(
            name=name,
            plane=SketchPlane(enum_name),
            offset=offset,
            frame=frame,
            placement=placement,
        )
        self._datum_planes[name] = plane
        return plane

    def plane_through_axis(
        self,
        axis,
        angle,
        *,
        name: Optional[str] = None,
        origin=None,
    ) -> ReferencePlane:
        """Right-handed datum plane through an axis at ``angle``."""
        from kenforma.geometry.datum_plane import (
            PlaneConstructionError,
            default_axis_origin,
            distance_to_axis,
            frame_through_axis,
        )

        plane_name = name or self._auto_name('Datum')
        self._claim_geometry_name(plane_name, PlaneConstructionError)
        direction, point_on_axis, named_edge = self._axis_placement(axis)
        angle_rad = self._to_si_angle(
            angle, _method='Part.plane_through_axis', _arg_name='angle')
        if named_edge:
            anchor = point_on_axis
        else:
            anchor = point_on_axis or (0.0, 0.0, 0.0)
        if origin is None:
            origin_si = default_axis_origin(
                direction, point_on_axis=point_on_axis, named_edge=named_edge)
        else:
            origin_si = self._point3(
                origin, method='Part.plane_through_axis', arg='origin')
            if distance_to_axis(origin_si, anchor, direction) > 1e-9:
                raise PlaneConstructionError(
                    'origin is more than 1e-9 m off the axis.',
                    code='point_off_axis')
        frame = frame_through_axis(direction, angle_rad, origin_si)
        return self._store_datum(frame, 'through_axis', plane_name)

    def plane_through_points(
        self,
        p1,
        p2,
        p3,
        *,
        name: Optional[str] = None,
    ) -> ReferencePlane:
        """Datum plane through three points. Origin is ``p1``."""
        from kenforma.geometry.datum_plane import (
            PlaneConstructionError, frame_through_points,
        )

        plane_name = name or self._auto_name('Datum')
        self._claim_geometry_name(plane_name, PlaneConstructionError)
        frame = frame_through_points(
            self._point3(p1, method='Part.plane_through_points', arg='p1'),
            self._point3(p2, method='Part.plane_through_points', arg='p2'),
            self._point3(p3, method='Part.plane_through_points', arg='p3'),
        )
        return self._store_datum(frame, 'through_points', plane_name)

    def _sketch_holding(self, entity):
        for feature in self._features:
            if feature.kind != 'sketch':
                continue
            sketch = (feature.params or {}).get('sketch')
            if sketch is None:
                continue
            for collection in ('_lines', '_polylines', '_arcs', '_circles',
                               '_curves', '_ellipses', '_style_splines', '_texts'):
                for item in (getattr(sketch, collection, None) or {}).values():
                    if item is entity:
                        return sketch, (feature.params or {}).get('plane_obj')
        return None, None

    def _curve_parameter(self, curve, at, kind: str):
        """``(mode, t or point)``. A bare float is the parameter ``t``."""
        from kenforma.geometry.datum_plane import PlaneConstructionError

        if isinstance(at, bool):
            raise TypeError(
                "Part.plane_normal_to_curve(at=...) needs a parameter "
                "in [0, 1] or a point, got bool.")
        if isinstance(at, (int, float)):
            return 't', float(at)
        if hasattr(at, '_x_si') and hasattr(at, '_y_si'):
            return 'point', (float(at._x_si), float(at._y_si))
        if isinstance(at, (list, tuple)) and len(at) in (2, 3):
            return 'point', tuple(
                self._to_si_length(
                    component, _method='Part.plane_normal_to_curve',
                    _arg_name='at')
                for component in at[:2])
        if hasattr(at, 'to'):
            try:
                magnitude = float(at.to('').magnitude)
            except Exception:
                magnitude = None
            if magnitude is not None and getattr(at, 'dimensionless', False):
                return 't', magnitude
        raise TypeError(
            "Part.plane_normal_to_curve(at=...) needs a parameter in "
            f"[0, 1] or a point, got {type(at).__name__}.")


    # ── Reference plane creation ───────────────────────────────────────────────


    # ── User reference geometry (SW 2026 §23.7) ────────────────────────────────



    # reference_axis, reference_point, and coordinate_system are
    # registered as @register_feature plugins in kenforma/features/.

    def _intersect_reference(self, a, b):
        from kenforma.geometry.reference import (
            ReferenceGeometryError,
            intersect_axis_plane,
            intersect_two_axes,
        )

        def as_plane(item):
            try:
                return self._plane_origin_normal(
                    item, method='Part.reference_point')
            except (TypeError, ReferenceGeometryError, KeyError):
                return None

        def as_axis(item):
            try:
                return self._resolve_ref_axis(
                    item, method='Part.reference_point')
            except (TypeError, KeyError, ValueError):
                return None

        pa, pb = as_plane(a), as_plane(b)
        if pa is not None and pb is not None:
            raise ReferenceGeometryError(
                'the intersection of two planes is a line, not a point. '
                'Pass an axis and a plane, or two axes.',
                code='ambiguous_point')
        aa, ab = as_axis(a), as_axis(b)
        if pa is not None and ab is not None:
            return intersect_axis_plane(ab[0], ab[1], pa[0], pa[1])
        if pb is not None and aa is not None:
            return intersect_axis_plane(aa[0], aa[1], pb[0], pb[1])
        if aa is not None and ab is not None:
            return intersect_two_axes(aa[0], aa[1], ab[0], ab[1])
        raise TypeError(
            "Part.reference_point(intersection=...) needs two axes "
            "or planes.")

    def load_reference_geometry(self, payload) -> None:
        """Restore :meth:`to_dict` ``reference_geometry``. Missing is a no-op.

        Old files and old pickles have no such key. They keep the
        empty tables ``_init_reference_geometry`` already built. A
        full ``to_dict`` dump is also accepted; ``min_reader`` newer
        than this reader is refused.
        """
        if not payload:
            return
        import warnings
        from kenforma.geometry.reference import (
            ReferenceGeometryError, as_vec3, frame_is_orthonormal, unit,
        )

        require_min_reader(payload)
        if 'reference_geometry' in payload or (
                'min_reader' in payload and 'axes' not in payload):
            payload = payload.get('reference_geometry') or {}
            if not payload:
                return

        for rec in payload.get('axes') or ():
            name = rec.get('name')
            if not name:
                raise ReferenceGeometryError(
                    'reference axis is missing a name.',
                    code='malformed')
            if name in self._feature_index:
                raise ReferenceGeometryError(
                    f'{name!r} is already used by a feature.',
                    code='duplicate_name')
            axis = ReferenceAxis(
                name=name,
                direction=unit(as_vec3(
                    rec.get('direction') or (0.0, 0.0, 1.0),
                    what='axis direction')),
                origin=as_vec3(
                    rec.get('origin') or (0.0, 0.0, 0.0),
                    what='axis origin'),
                construction=rec.get('construction'),
            )
            stored = dict(rec.get('params') or {})
            stored.update({
                'construction': 'loaded',
                'origin_si': list(axis.origin),
                'direction': list(axis.direction),
                'loaded_construction': axis.construction,
            })
            self._register_reference_feature(name, 'reference_axis', stored)
            self._datum_axes[name] = axis
        for rec in payload.get('points') or ():
            name = rec.get('name')
            if not name:
                raise ReferenceGeometryError(
                    'reference point is missing a name.',
                    code='malformed')
            if name in self._feature_index:
                raise ReferenceGeometryError(
                    f'{name!r} is already used by a feature.',
                    code='duplicate_name')
            point = ReferencePoint(
                name=name,
                point=as_vec3(rec.get('point') or (0.0, 0.0, 0.0),
                              what='reference point'),
                construction=rec.get('construction'),
            )
            stored = dict(rec.get('params') or {})
            stored.update({
                'construction': 'loaded',
                'point_si': list(point.point),
                'loaded_construction': point.construction,
            })
            self._register_reference_feature(name, 'reference_point', stored)
            self._datum_points[name] = point
        for rec in payload.get('coordinate_systems') or ():
            name = rec.get('name')
            if not name:
                raise ReferenceGeometryError(
                    'coordinate system is missing a name.',
                    code='malformed')
            if name in self._feature_index:
                raise ReferenceGeometryError(
                    f'{name!r} is already used by a feature.',
                    code='duplicate_name')
            x = tuple(rec.get('x_dir') or (1.0, 0.0, 0.0))
            y = tuple(rec.get('y_dir') or (0.0, 1.0, 0.0))
            z = tuple(rec.get('z_dir') or (0.0, 0.0, 1.0))
            if not frame_is_orthonormal(x, y, z):
                warnings.warn(
                    f'coordinate system {name!r} is not orthonormal; skipped.',
                    UserWarning,
                    stacklevel=2,
                )
                continue
            csys = CoordinateSystem(
                name=name,
                origin=tuple(rec.get('origin') or (0.0, 0.0, 0.0)),
                x_dir=x, y_dir=y, z_dir=z,
            )
            stored = dict(rec.get('params') or {})
            stored.update({
                'origin_si': list(csys.origin),
                'x_dir': list(csys.x_dir),
                'y_dir': list(csys.y_dir),
                'z_dir': list(csys.z_dir),
            })
            self._register_reference_feature(name, 'coordinate_system', stored)
            self._datum_csys[name] = csys

    def _reference_geometry_dict(self) -> dict:
        """Save-format payload. Empty tables stay empty lists."""
        skip = {'origin_si', 'direction', 'point_si', 'x_dir', 'y_dir',
                'z_dir', 'construction'}

        def construction_params(name):
            node = self.get_feature(name)
            if node is None:
                return {}
            return {
                key: value for key, value in dict(node.params or {}).items()
                if key not in skip
            }

        return {
            'axes': [
                {
                    'name': axis.name,
                    'origin': list(axis.origin),
                    'direction': list(axis.direction),
                    'construction': axis.construction,
                    'params': construction_params(axis.name),
                }
                for axis in (getattr(self, '_datum_axes', {}) or {}).values()
            ],
            'points': [
                {
                    'name': point.name,
                    'point': list(point.point),
                    'construction': point.construction,
                    'params': construction_params(point.name),
                }
                for point in (getattr(self, '_datum_points', {}) or {}).values()
            ],
            'coordinate_systems': [
                {
                    'name': csys.name,
                    'origin': list(csys.origin),
                    'x_dir': list(csys.x_dir),
                    'y_dir': list(csys.y_dir),
                    'z_dir': list(csys.z_dir),
                    'params': construction_params(csys.name),
                }
                for csys in (getattr(self, '_datum_csys', {}) or {}).values()
            ],
        }

    # ── Utility methods ────────────────────────────────────────────────────────

    def _resolve_sketch(
        self,
        sketch_or_func: Union[Sketch, Callable],
    ) -> Optional[Sketch]:
        """Resolve a sketch argument — may be a Sketch or a callable.

        A wrapper that already registered its sketch is reused so
        Extruded Boss/Base can write ``part.extrude(<func>, ...)``
        after the sketch is already on the tree. Reuse is the
        exact ``func._last_sketch`` object in ``self._features``,
        not a function or sketch name (#3235). A miss calls the
        wrapper; a second call of the wrapper still raises on a
        duplicate name.
        """
        if isinstance(sketch_or_func, Sketch):
            return sketch_or_func
        if callable(sketch_or_func):
            existing = self._existing_sketch_for_wrapper(sketch_or_func)
            if existing is not None:
                return existing
            result = sketch_or_func()
            if isinstance(result, Sketch):
                return result
        return None

    def _existing_sketch_for_wrapper(self, func):
        """The Sketch this wrapper already registered, or None.

        Reuse only when ``func._last_sketch`` is the exact
        ``params['sketch']`` of one live node in ``self._features``.
        A miss, or two matches, returns None so the wrapper is
        called (#3235). Names are not consulted.
        """
        last = getattr(func, '_last_sketch', None)
        if last is None:
            return None
        matches = []
        for feature in self._features:
            if getattr(feature, 'kind', None) != 'sketch':
                continue
            params = getattr(feature, 'params', None) or {}
            if params.get('sketch') is last:
                matches.append(last)
        if len(matches) == 1:
            return matches[0]
        return None

    @staticmethod
    def _as_ref_list(value):
        """``None`` → ``[]``; one ref → ``[ref]``; a list stays a list."""
        if value is None:
            return []
        if isinstance(value, (list, tuple)):
            return list(value)
        return [value]

    @staticmethod
    def _flatten_loft_guides(value):
        """One guide name, or a nested list of names, as a flat list."""
        if value is None:
            return []
        if isinstance(value, (list, tuple)):
            names = []
            for item in value:
                names.extend(Part._flatten_loft_guides(item))
            return names
        return [value]

    _LOFT_CONNECTOR_TOL_M = 1e-6

    def _normalize_loft_connectors(self, connectors, resolved):
        """SI ``[[x, y], ...]`` per connector, one point per section."""
        n = len(resolved)
        if not isinstance(connectors, (list, tuple)):
            raise ValueError(
                f"loft connector needs one point per profile "
                f"(1 given, {n} profiles)."
            )
        stored = []
        for conn in connectors:
            if not isinstance(conn, (list, tuple)):
                raise ValueError(
                    f"loft connector needs one point per profile "
                    f"(1 given, {n} profiles)."
                )
            if len(conn) != n:
                raise ValueError(
                    f"loft connector needs one point per profile "
                    f"({len(conn)} given, {n} profiles)."
                )
            row = []
            for i, pt in enumerate(conn):
                xy = self._loft_connector_xy_si(pt)
                sketch = resolved[i][2]
                if not self._loft_point_on_profile(sketch, xy):
                    raise ValueError(
                        f"loft connector point is not on profile {i + 1}."
                    )
                row.append([float(xy[0]), float(xy[1])])
            stored.append(row)
        return stored

    @staticmethod
    def _loft_connector_xy_si(pt):
        """Sketch point or ``(x, y)`` to SI metres."""
        if (not isinstance(pt, (list, tuple))
                and hasattr(pt, 'x') and hasattr(pt, 'y')):
            return (float(pt.x), float(pt.y))
        if isinstance(pt, (list, tuple)) and len(pt) == 2:
            return (
                Part._loft_coord_si(pt[0]),
                Part._loft_coord_si(pt[1]),
            )
        raise TypeError(
            "Part.loft(...) connectors= needs a sketch point or "
            f"(x, y), got {type(pt).__name__}."
        )

    @staticmethod
    def _loft_coord_si(val):
        if isinstance(val, pint.Quantity):
            return float(val.to('meter').magnitude)
        return float(val)

    def _loft_point_on_profile(self, sketch, xy) -> bool:
        """True when ``xy`` (SI) lies on the section wire within 1e-6 m."""
        if sketch is None:
            return False
        tol = self._LOFT_CONNECTOR_TOL_M
        x, y = float(xy[0]), float(xy[1])
        for circle in (getattr(sketch, '_circles', None) or {}).values():
            cx = float(circle._center._x_si)
            cy = float(circle._center._y_si)
            radius = float(circle._radius_si)
            if abs(math.hypot(x - cx, y - cy) - radius) <= tol:
                return True
        for poly in (getattr(sketch, '_polylines', None) or {}).values():
            pts = [(float(px), float(py)) for px, py in (poly.points_si or ())]
            if self._xy_on_closed_polyline((x, y), pts, tol):
                return True
        for ln in (getattr(sketch, '_lines', None) or {}).values():
            if self._xy_seg_dist(
                    (x, y),
                    (float(ln.start.x), float(ln.start.y)),
                    (float(ln.end.x), float(ln.end.y))) <= tol:
                return True
        for arc in (getattr(sketch, '_arcs', None) or {}).values():
            if self._xy_on_arc((x, y), arc, tol):
                return True
        return False

    @staticmethod
    def _xy_seg_dist(pt, a, b) -> float:
        ax, ay = a
        bx, by = b
        px, py = pt
        vx, vy = bx - ax, by - ay
        span = vx * vx + vy * vy
        if span <= 0.0:
            return math.hypot(px - ax, py - ay)
        t = ((px - ax) * vx + (py - ay) * vy) / span
        t = 0.0 if t < 0.0 else (1.0 if t > 1.0 else t)
        return math.hypot(px - (ax + t * vx), py - (ay + t * vy))

    @classmethod
    def _xy_on_closed_polyline(cls, pt, pts, tol) -> bool:
        if len(pts) < 2:
            return False
        ring = list(pts)
        if (abs(ring[0][0] - ring[-1][0]) > tol
                or abs(ring[0][1] - ring[-1][1]) > tol):
            ring.append(ring[0])
        for a, b in zip(ring, ring[1:]):
            if cls._xy_seg_dist(pt, a, b) <= tol:
                return True
        return False

    @staticmethod
    def _xy_on_arc(pt, arc, tol) -> bool:
        cx = float(arc._center._x_si)
        cy = float(arc._center._y_si)
        radius = abs(float(arc._radius_si))
        if abs(math.hypot(pt[0] - cx, pt[1] - cy) - radius) > tol:
            return False
        start = arc.start_point
        end = arc.end_point
        if (math.hypot(pt[0] - float(start.x), pt[1] - float(start.y)) <= tol
                or math.hypot(pt[0] - float(end.x), pt[1] - float(end.y)) <= tol):
            return True
        for i in range(17):
            sample = arc.point_at(i / 16.0)
            if math.hypot(pt[0] - float(sample.x),
                          pt[1] - float(sample.y)) <= tol:
                return True
        return False

    @staticmethod
    def _xy_in_polygon(pt, pts) -> bool:
        x, y = pt
        inside = False
        n = len(pts)
        if n < 3:
            return False
        j = n - 1
        for i in range(n):
            xi, yi = float(pts[i][0]), float(pts[i][1])
            xj, yj = float(pts[j][0]), float(pts[j][1])
            if ((yi > y) != (yj > y)
                    and x < (xj - xi) * (y - yi) / (yj - yi + 0.0) + xi):
                inside = not inside
            j = i
        return inside

    def _profile_contains_xy(self, sketch, xy) -> bool:
        if self._loft_point_on_profile(sketch, xy):
            return True
        if sketch is None:
            return False
        tol = self._LOFT_CONNECTOR_TOL_M
        x, y = float(xy[0]), float(xy[1])
        for circle in (getattr(sketch, '_circles', None) or {}).values():
            cx = float(circle._center._x_si)
            cy = float(circle._center._y_si)
            radius = float(circle._radius_si)
            if math.hypot(x - cx, y - cy) <= radius + tol:
                return True
        for poly in (getattr(sketch, '_polylines', None) or {}).values():
            pts = [(float(px), float(py)) for px, py in (poly.points_si or ())]
            if len(pts) >= 3 and self._xy_in_polygon((x, y), pts):
                return True
        return False

    def _normalize_loft_centerline(self, centerline, resolved):
        """Sketch name of one open curve that crosses every profile."""
        sk = self._require_path(
            self._resolve_sketch_ref(
                centerline, _method='Part.loft', _arg_name='centerline'),
            _method='Part.loft',
            _arg_name='centerline',
        )
        name = sk.name
        for i, (_kind, _section, sketch) in enumerate(resolved):
            if sketch is None:
                continue
            if not self._centerline_passes_profile(sk, sketch):
                raise ValueError(
                    f"loft centerline {name} does not pass through "
                    f"profile {i + 1}."
                )
        return name

    def _centerline_passes_profile(self, centerline_sk, section_sk) -> bool:
        plane = self._plane_for_sketch(section_sk)
        hits = self._centerline_plane_hits_m(centerline_sk, plane)
        if not hits:
            return False
        for hit in hits:
            uv = self._world_m_to_sketch_xy(plane, hit)
            if self._profile_contains_xy(section_sk, uv):
                return True
        return False

    def _centerline_plane_hits_m(self, sketch, plane_obj):
        """World-metre intersections of the centerline with ``plane_obj``."""
        path = self._loft_centerline_points_m(sketch)
        if len(path) < 2:
            return []
        origin, normal = self._plane_origin_normal_m(plane_obj)
        hits = []
        for a, b in zip(path, path[1:]):
            hit = self._segment_plane_hit_m(a, b, origin, normal)
            if hit is not None:
                hits.append(hit)
        return hits


    @classmethod
    def _loft_guide_knee_off_station(cls, pts, *, unit_mm=False,
                                    n_int=None) -> bool:
        """True when a knee's arc-length is more than 1e-4 mm from a station.

        Authoring (``n_int is None``) uses k/10. The evaluator passes
        the loft's intermediate-station count so knee and postcheck
        share the station set the solid actually used. ``pts`` are
        metres unless ``unit_mm`` is set (evaluator wires).
        """
        if len(pts) < 3:
            return False
        segs = []
        total = 0.0
        for a, b in zip(pts, pts[1:]):
            d = ((b[0] - a[0]) ** 2 + (b[1] - a[1]) ** 2
                 + (b[2] - a[2]) ** 2) ** 0.5
            segs.append(d)
            total += d
        if total < 1e-15:
            return False
        scale = 1.0 if unit_mm else 1000.0
        steps = 10 if n_int is None else int(n_int) + 1
        acc = 0.0
        for i, d in enumerate(segs[:-1], start=1):
            acc += d
            if not cls._loft_is_knee(pts[i - 1], pts[i], pts[i + 1]):
                continue
            nearest = round((acc / total) * steps) / float(steps)
            gap_mm = abs(acc - nearest * total) * scale
            if gap_mm > cls._LOFT_ON_STATION_GAP_MM:
                return True
        return False

    def _loft_path_points_m(self, sketch):
        """World-metre polyline of an open guide sketch."""
        from kenforma.sketch._spline_loop import construction_entity_ids

        plane = self._plane_for_sketch(sketch)
        skip = construction_entity_ids(sketch)
        polylines = [
            poly for poly in (getattr(sketch, '_polylines', None) or {}).values()
            if id(poly) not in skip
        ]
        lines = [
            ln for ln in (getattr(sketch, '_lines', None) or {}).values()
            if id(ln) not in skip
        ]
        arcs = [
            arc for arc in (getattr(sketch, '_arcs', None) or {}).values()
            if id(arc) not in skip
        ]
        if len(polylines) == 1 and not lines and not arcs:
            return [
                self._loft_xy_to_m(plane, float(x), float(y))
                for x, y in (polylines[0].points_si or ())
            ]
        if len(lines) == 1 and not polylines and not arcs:
            ln = lines[0]
            return [
                self._loft_xy_to_m(plane, float(ln.start.x), float(ln.start.y)),
                self._loft_xy_to_m(plane, float(ln.end.x), float(ln.end.y)),
            ]
        if len(arcs) == 1 and not polylines and not lines:
            arc = arcs[0]
            start, end = arc.start_point, arc.end_point
            return [
                self._loft_xy_to_m(plane, float(start.x), float(start.y)),
                self._loft_xy_to_m(plane, float(end.x), float(end.y)),
            ]
        return []

    def _loft_section_points_m(self, sketch):
        """World-metre vertices of a polygon or spline loft section."""
        from kenforma.sketch._spline_loop import construction_entity_ids

        plane = self._plane_for_sketch(sketch)
        skip = construction_entity_ids(sketch)
        polylines = [
            poly for poly in (getattr(sketch, '_polylines', None) or {}).values()
            if id(poly) not in skip
        ]
        if len(polylines) == 1:
            return [
                self._loft_xy_to_m(plane, float(x), float(y))
                for x, y in (polylines[0].points_si or ())
            ]
        return []

    @staticmethod
    def _loft_xy_to_m(plane_obj, x, y):
        from kenforma.geometry.sketch_frame import sketch_plane_frame
        from kenforma.sketch._base import SketchPlane

        frame = sketch_plane_frame(plane_obj) if plane_obj is not None else None
        if frame is not None:
            o, ax, ay = frame.origin, frame.ax_x, frame.ax_y
            return (
                o[0] + x * ax[0] + y * ay[0],
                o[1] + x * ax[1] + y * ay[1],
                o[2] + x * ax[2] + y * ay[2],
            )
        offset = float(getattr(plane_obj, 'offset', 0.0)) if plane_obj else 0.0
        plane = getattr(plane_obj, 'plane', SketchPlane.XY) if plane_obj else SketchPlane.XY
        if plane == SketchPlane.XZ:
            return (x, offset, y)
        if plane == SketchPlane.YZ:
            return (offset, x, y)
        return (x, y, offset)

    @staticmethod
    def _point_to_polyline_m(point, poly):
        """Distance in metres from ``point`` to a polyline of world points."""
        if not poly:
            return float('inf')
        best = float('inf')
        px, py, pz = point
        for vertex in poly:
            dx = px - vertex[0]
            dy = py - vertex[1]
            dz = pz - vertex[2]
            best = min(best, (dx * dx + dy * dy + dz * dz) ** 0.5)
        for a, b in zip(poly, poly[1:]):
            vx, vy, vz = b[0] - a[0], b[1] - a[1], b[2] - a[2]
            span = vx * vx + vy * vy + vz * vz
            if span <= 0.0:
                continue
            t = ((px - a[0]) * vx + (py - a[1]) * vy + (pz - a[2]) * vz) / span
            t = 0.0 if t < 0.0 else (1.0 if t > 1.0 else t)
            dx = px - (a[0] + t * vx)
            dy = py - (a[1] + t * vy)
            dz = pz - (a[2] + t * vz)
            best = min(best, (dx * dx + dy * dy + dz * dz) ** 0.5)
        return best

    def _resolve_sketch_ref(
        self,
        ref,
        *,
        _method: str,
        _arg_name: str,
    ) -> Optional[Sketch]:
        """Sketch, sketch function, or the name of a sketch on this part."""
        if isinstance(ref, str):
            if not ref:
                raise ValueError(
                    f"{_method}({_arg_name}=...) needs a non-empty "
                    f"sketch name."
                )
            from kenforma.part.feature_names import lookup_sketch
            node = lookup_sketch(self, ref)
            if node is not None and node.kind == 'sketch':
                sk = (node.params or {}).get('sketch')
                if sk is not None:
                    return sk
            for feature in self._features:
                if feature.kind != 'sketch':
                    continue
                sk = (feature.params or {}).get('sketch')
                if sk is not None and (
                        feature.name == ref
                        or getattr(sk, 'name', None) == ref):
                    return sk
            raise ValueError(
                f"{_method}({_arg_name}=...) got {ref!r}, which is "
                f"not a sketch in this part."
            )
        return self._resolve_sketch(ref)

    #: Open path a loft guide or sweep spine may be. A circle or
    #: ellipse is a section, not a path — those stay on
    #: :meth:`_require_profile`.
    _PATH_COLLECTIONS = ('_lines', '_polylines', '_arcs')

    #: Closed profiles that are not paths. Used to refuse a guide
    #: that is really a loft section.
    _PROFILE_ONLY_COLLECTIONS = ('_circles', '_ellipses', '_texts')

    #: Sketch collections that can form a profile boundary. Points and
    #: construction geometry are deliberately absent: they position and
    #: constrain a profile, they are not one.
    _BOUNDARY_COLLECTIONS = ('_lines', '_polylines', '_circles',
                             '_ellipses', '_arcs', '_curves',
                             '_style_splines', '_texts')

    #: Of those, the kinds a builder actually consumes.
    #: ``export/step.py::_sketch_to_face`` takes a closed loop of lines
    #: and arcs, a polyline, a circle, an ellipse, sketch text glyph
    #: outlines, or nested and disjoint combinations of those.
    #: ``ui/gl/compiler.py`` reads a polyline (lathed walk / cylinder),
    #: arcs, and a circular revolve section (``sdf_torus``, #1492). A
    #: free curve is still not a profile: a sketch made only of curves
    #: builds no solid.
    _BUILDABLE_COLLECTIONS = (
        '_lines', '_polylines', '_circles', '_ellipses', '_arcs',
        '_style_splines', '_texts',
    )

    #: What is left over, spelled for the error message.
    _UNBUILDABLE_COLLECTIONS = {'_curves': 'curve'}


    # ── Fillets and chamfers (Phase K1) ───────────────────────────────────────

    # ``fillet``, ``chamfer``, and ``fillet_variable`` are registered as
    # ``@register_feature`` plugins in ``kenforma/features/``.

    def _round_edges_of_face(self, *args, **kwargs):
        from kenforma.part._part_round_edges import round_edges_of_face
        return round_edges_of_face(self, *args, **kwargs)

    @staticmethod
    def _fillet_radius_is_law(size) -> bool:
        """True when ``radius=`` is a two-radius candidate, not a Quantity."""
        # A list is True here only so the parser can refuse it with
        # the 2-tuple sentence; a two-radius pair must be a tuple.
        if isinstance(size, (tuple, list)):
            return True
        magnitude = getattr(size, 'magnitude', None)
        if magnitude is None or isinstance(magnitude, (str, bytes)):
            return False
        shape = getattr(magnitude, 'shape', None)
        if shape is not None:
            try:
                return len(shape) > 0
            except TypeError:
                return False
        return isinstance(magnitude, (list, tuple))

    def _parse_fillet_two_radius(self, size) -> tuple[float, Optional[float]]:
        """Return ``(start_si, end_si_or_None)`` for a two-radius ``radius=``.

        Equal ends (12 significant digits) collapse: ``end_si`` is None
        and the node stores only ``radius_si``.
        """
        magnitude = getattr(size, 'magnitude', None)
        if (
            magnitude is not None
            and not isinstance(size, (tuple, list))
            and self._fillet_radius_is_law(size)
        ):
            raise TypeError(
                "Part.fillet(radius=...) two-radius is a 2-tuple of "
                "length Quantities, start then end, e.g. "
                "radius=(1*mm, 3*mm); got an array Quantity."
            )
        if not isinstance(size, tuple) or len(size) != 2:
            raise TypeError(
                "Part.fillet(radius=...) two-radius is a 2-tuple of "
                "length Quantities, start then end"
            )
        ends = []
        for val in size:
            if isinstance(val, (tuple, list)):
                raise TypeError(
                    "Part.fillet(radius=...) each end of the two-radius "
                    "pair requires a length Quantity"
                )
            if not hasattr(val, 'to'):
                raise TypeError(
                    "Part.fillet(radius=...) each end of the two-radius "
                    "pair requires a length Quantity"
                )
            try:
                si = float(val.to(meter).magnitude)
            except (pint.errors.DimensionalityError, ValueError, TypeError):
                raise TypeError(
                    "Part.fillet(radius=...) each end of the two-radius "
                    "pair requires a length Quantity"
                ) from None
            if not math.isfinite(si):
                raise ValueError(
                    "Part.fillet(radius=...) must be a finite length"
                )
            if si <= 0.0:
                raise ValueError(
                    f"Part.fillet(radius=...) must be positive, got {val}."
                )
            ends.append(si)
        start_si, end_si = ends
        if format(start_si, '.12g') == format(end_si, '.12g'):
            return start_si, None
        return start_si, end_si

    def _to_si_length(self, val, *, _arg_name: str = '?',
                       _method: str = '?') -> Optional[float]:
        """Convert ambient or explicit length to SI meters.

        Every dimensional value in a .kenforma file is an explicit
        pint Quantity. A bare float / int raises TypeError. The
        ``_arg_name`` and ``_method`` kwargs name the calling site
        for clear error messages.
        """
        if val is None:
            return None
        if not hasattr(val, 'to'):
            raise TypeError(
                f"{_method}({_arg_name}=...) requires a length Quantity "
                f"(e.g. 1.0 * inch), got {type(val).__name__}."
            )
        return float(val.to(meter).magnitude)

    def _to_si_angle(self, val, *, _arg_name: str = '?',
                      _method: str = '?') -> Optional[float]:
        """Convert an angle Quantity to SI radians.

        A bare float / int raises TypeError, as does a Quantity with
        non-angle dimensionality.
        """
        if val is None:
            return None
        from kenforma.units import radian
        if not hasattr(val, 'to'):
            raise TypeError(
                f"{_method}({_arg_name}=...) requires an angle Quantity "
                f"(e.g. 360 * degree), got {type(val).__name__}."
            )
        try:
            return float(val.to(radian).magnitude)
        except pint.errors.DimensionalityError:
            raise TypeError(
                f"{_method}({_arg_name}=...) requires an angle Quantity "
                f"(e.g. 360 * degree), got a Quantity with non-angle "
                f"dimensionality."
            )

    # ── Standards methods (thread, thread_hole, thread_bolt, oring_groove,
    #   oring_groove_radial, sae_port, flange), fastening (snap_hook, lip_groove),
    #   import_step, and import_iges are provided by the mixins imported above. See
    #   kenforma/part/_threads.py, _oring.py, _sae_port.py, _flange.py,
    #   _fastening.py, _import_step.py, _import_iges.py.

    # ── Feature tree inspection ────────────────────────────────────────────────

    def feature_tree_summary(self) -> str:
        """Human-readable feature tree listing."""
        names = self.configurations
        active = self.active_configuration
        listed = ', '.join(names)
        lines = [
            f"Part: '{self._name}'",
            f"  Material: {self._material.name}",
            f"  Units: {self._units}",
            f"  Configurations: {listed} (active {active})",
            f"  Features ({self.n_features}):",
        ]
        for i, node in enumerate(self._features):
            status_icon = {
                FeatureStatus.PENDING:  '○',
                FeatureStatus.COMPUTED: '●',
                FeatureStatus.DIRTY:    '◐',
                FeatureStatus.ERROR:    '✗',
            }.get(node.status, '?')
            lines.append(f"    {i+1:3d}. {status_icon} [{node.kind:15s}] {node.name}")
        return '\n'.join(lines)

    def to_semantic_graph(
        self,
        *,
        with_occ: bool = False,
        track_history: bool = False,
    ) -> dict:
        """Return a versioned semantic feature/sketch/face graph for AI agents.

        Delegates lazily to
        :func:`kenforma.geometry.semantic_graph.to_semantic_graph` so
        ``kenforma.part`` never imports OpenCASCADE at module load time.
        """
        from kenforma.geometry.semantic_graph import to_semantic_graph
        return to_semantic_graph(
            self, with_occ=with_occ, track_history=track_history
        )

    def to_dict(self) -> dict:
        """Serialize part metadata to dict.

        ``reference_geometry`` is omitted when every table is empty so
        a part without user datums serializes the same as before this
        API. ``min_reader`` is a reader-gate on this dump, not a
        Part JSON reload: it is the max of the feature readers
        used. ``8`` when ``fillet_variable`` is present, ``7``
        when a sketch holds ``infinite_line`` or
        ``close_to_model``, ``5`` is a refusal marker for older
        readers when ``derived_sketch`` is present (this reader
        does not rebuild a Part from that JSON), ``4`` when a
        sketch carries a picture, ``3`` when a sketch carries
        replace-entity aliases, ``2`` when ``sketch_3d``,
        ``snap_hook``, ``lip_groove``, ``mounting_boss``, or
        ``vent`` is present, ``1`` when
        the dump carries user datums or a circular pattern on a
        user axis, omitted otherwise. This reader refuses a dump
        whose ``min_reader`` exceeds
        :data:`PART_READER_VERSION`. Already-released readers do not
        see the key on files without those features. A dump that
        carries ``sketch_3d`` writes ``min_reader`` 2 so those
        readers refuse. A dump that carries replacements writes
        ``min_reader`` 3 so those readers refuse. A dump that
        carries a sketch picture writes ``min_reader`` 4 so those
        readers refuse. A dump that carries ``derived_sketch``
        writes ``min_reader`` 5. A dump that carries an
        external reference writes ``min_reader`` 6. A dump that
        carries ``infinite_line`` or ``close_to_model`` writes
        ``min_reader`` 7 so those readers refuse. A dump that
        carries ``fillet_variable`` writes ``min_reader`` 8 so
        those readers refuse.

        ``property_format`` / ``properties`` are omitted when the
        custom-property table is empty so a part that never called
        ``set_prop`` serializes the same as before A14. A reader that
        sees ``property_format`` greater than
        :data:`PROPERTY_FORMAT` refuses. Missing is format 0.
        """
        dumped = {
            'name':     self._name,
            'material': self._material.name,
            'n_features': self.n_features,
            'features': [f.to_dict() for f in self._features],
            'configurations': list(self.configurations),
            'active_configuration': self.active_configuration,
            'configuration_table': self.configuration_table(),
        }
        self._attach_properties_dump(dumped)
        geo = self._reference_geometry_dict()
        if geo['axes'] or geo['points'] or geo['coordinate_systems']:
            dumped['reference_geometry'] = geo
        from kenforma.assembly.external import dump_part_external_references
        refs = dump_part_external_references(self)
        if refs:
            dumped['external_references'] = refs
        needed = dump_min_reader(self)
        if needed is not None:
            dumped['min_reader'] = needed
        freeze = self.freeze_table()
        if freeze:
            dumped['freeze'] = freeze
        display = self.display_state_table()
        if display:
            dumped['display_states'] = display
        library = self.library_feature_table()
        if library:
            dumped['library_features'] = library
        return dumped

    # ------------------------------------------------------------------
    # Class-A surfacing & B-Rep surface helpers (lazy OCC delegation)
    # ------------------------------------------------------------------
    @staticmethod
    def surface_loft(sections, guides=None, continuity='G2', ruled=False):
        """Build an open/closed surface loft (delegates to ``kenforma.geometry.class_a``).

        Geometry helper on raw OCC shapes in model millimetres, not a
        feature-tree feature: nothing is recorded, saved or undoable.
        """
        from kenforma.geometry.class_a import build_surface_loft
        return build_surface_loft(sections, guides=guides, continuity=continuity, ruled=ruled)

    @staticmethod
    def surface_fill(boundary_edges, adjacent_faces=None, continuity='G1', interior_points=None):
        """Build an N-sided fill patch (delegates to ``kenforma.geometry.class_a``).

        Geometry helper on raw OCC shapes in model millimetres, not a
        feature-tree feature: nothing is recorded, saved or undoable.
        """
        from kenforma.geometry.class_a import build_surface_fill
        return build_surface_fill(
            boundary_edges, adjacent_faces=adjacent_faces,
            continuity=continuity, interior_points=interior_points,
        )

    @staticmethod
    def project_curve(curve_or_wire, target_shape, direction=None):
        """Project a curve/wire onto a target B-Rep surface (delegates to ``kenforma.geometry.surface_ops``).

        Geometry helper on raw OCC shapes in model millimetres, not a
        feature-tree feature: nothing is recorded, saved or undoable.
        """
        from kenforma.geometry.surface_ops import project_curve_onto_surface
        return project_curve_onto_surface(curve_or_wire, target_shape, direction=direction)

    @staticmethod
    def split_face(shape_or_face, split_curves, direction=None, on_surface_tol=1e-2):
        """Split a B-Rep face/shell by curves (delegates to ``kenforma.geometry.surface_ops``).

        Geometry helper on raw OCC shapes in model millimetres, not a
        feature-tree feature: nothing is recorded, saved or undoable.
        """
        from kenforma.geometry.surface_ops import split_face_by_curves
        return split_face_by_curves(
            shape_or_face, split_curves, direction=direction, on_surface_tol=on_surface_tol,
        )

    @staticmethod
    def mirror_surface(shape, plane_origin=(0, 0, 0), plane_normal=(0, 1, 0), stitch=True, tol_deg=1.0):
        """Mirror a surface symmetrically and measure continuity (delegates to ``kenforma.geometry.surface_ops``).

        Geometry helper on raw OCC shapes in model millimetres, not a
        feature-tree feature: nothing is recorded, saved or undoable.
        """
        from kenforma.geometry.surface_ops import mirror_surface_symmetric
        return mirror_surface_symmetric(
            shape, plane_origin=plane_origin, plane_normal=plane_normal,
            stitch=stitch, tol_deg=tol_deg,
        )

    @staticmethod
    def curvature_diagnostics(face, nu=20, nv=20, light_dir=(0, 0, 1), stripe_freq=8.0):
        """Evaluate Gaussian/mean/principal curvatures and zebra stripes on a TopoDS_Face.

        Geometry helper on raw OCC shapes in model millimetres, not a
        feature-tree feature: nothing is recorded, saved or undoable.
        """
        from kenforma.geometry.surface_diagnostics import surface_curvature_diagnostics
        return surface_curvature_diagnostics(
            face, nu=nu, nv=nv, light_dir=light_dir, stripe_freq=stripe_freq,
        )

    def __repr__(self) -> str:
        return (f"Part('{self._name}', "
                f"material='{self._material.name}', "
                f"features={self.n_features})")


def _attach_feature_plugins() -> None:
    """Attach registered feature plugin methods onto ``Part`` and ``_PUBLIC_PART_METHODS``."""
    global _PUBLIC_PART_METHODS
    from kenforma.features.registry import discover_features

    extra_methods: set[str] = set()
    for spec in discover_features().values():
        if spec.part_method:
            extra_methods.add(spec.part_method)
            if spec.part_builder is not None and not hasattr(Part, spec.part_method):
                setattr(Part, spec.part_method, spec.part_builder)
    if extra_methods:
        _PUBLIC_PART_METHODS = _PUBLIC_PART_METHODS | frozenset(extra_methods)


_attach_feature_plugins()

from kenforma.part.configurations import (  # noqa: E402
    ConfigurationSpec,
    DesignTable,
    LightweightComponentRef,
    ResolvedAssemblyConfig,
    resolve_assembly_configuration,
)
