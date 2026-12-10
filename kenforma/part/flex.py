"""Authoring for ``Part.flex`` (SolidWorks Flex: bend / twist / taper / stretch).

Pure Python — no OCC. The evaluator builds the solid from the params
this module normalises. Per-mode kwargs are stored only when set.

v1 rebuilds a **faceted** triangle mesh. The deflection is stored on
the feature, defaults to 0.5 % of the body AABB diagonal (√3 × the
trim-plane gap is the authoring stand-in), and must be positive.
Host face names do not survive. Fillet, chamfer, shell, draft, and
``named_face`` after ``bend`` or ``twist`` raise
:class:`~kenforma.export.step.FeatureBuildError` (part-wide: v1
does not yet scope the ban to only the bent or twisted faces).
A self-fold or sweep-back bend is refused at call time when the
body AABB decides it; the feature is not registered.
"""

from __future__ import annotations

import math
from typing import TYPE_CHECKING, Optional

if TYPE_CHECKING:
    from kenforma.part import FeatureNode


FLEX_MODES = frozenset({'bend', 'twist', 'taper', 'stretch'})
FLEX_KIND = 'flex'
FACETED_MODES = frozenset({'bend', 'twist'})

ANGLE_MODES = frozenset({'bend', 'twist'})
FACTOR_MODE = 'taper'
DISTANCE_MODE = 'stretch'

#: Default deflection as a fraction of the AABB diagonal.
DEFLECTION_DIAG_FRAC = 0.005

_NON_SOLID_KINDS = frozenset({
    'sketch', 'helix', 'polyline_path',
    'reference_axis', 'reference_point', 'coordinate_system',
    'wrapped_section',
    'derived_sketch',
})

_AXIS_NAMES = {
    'x': (1.0, 0.0, 0.0), '+x': (1.0, 0.0, 0.0), '-x': (-1.0, 0.0, 0.0),
    'y': (0.0, 1.0, 0.0), '+y': (0.0, 1.0, 0.0), '-y': (0.0, -1.0, 0.0),
    'z': (0.0, 0.0, 1.0), '+z': (0.0, 0.0, 1.0), '-z': (0.0, 0.0, -1.0),
}

BAD_MODE = (
    "Part.flex(mode=...) must be 'bend', 'twist', 'taper', or "
    "'stretch', got {value!r}."
)
KWARG_NOT_FOR_MODE = (
    "Part.flex(mode={mode!r}) does not take {kwarg}=."
)
MISSING_ANGLE = (
    "Part.flex(mode={mode!r}) needs angle= as a non-zero angle Quantity."
)
MISSING_FACTOR = (
    "Part.flex(mode='taper') needs factor= as a positive finite number."
)
MISSING_DISTANCE = (
    "Part.flex(mode='stretch') needs distance= as a non-zero length Quantity."
)
ZERO_ANGLE = "'{name}': flex angle must be a non-zero angle."
ZERO_DISTANCE = "'{name}': flex stretch distance must be a non-zero length."
NONPOSITIVE_FACTOR = (
    "Part.flex(mode='taper', factor=...) must be a positive finite number."
)
NONPOSITIVE_DEFLECTION = (
    "Part.flex(deflection=...) must be a positive length."
)
ANGLE_WRAP = (
    "'{name}': flex angle must be inside ±360 degrees."
)
SELF_FOLD = (
    "'{name}': flex bend radius is smaller than the inner half-width "
    "and would fold the solid through itself."
)
SWEEP_BACK = (
    "'{name}': flex bend swings the far section back into the "
    "unbent solid."
)
CHORD_ERROR = (
    "'{name}': flex mesh chord error {error:.6f} mm exceeds "
    "deflection {deflection:.6f} mm."
)
DEGENERATE_TWIST = "'{name}': flex twist is degenerate."
DEGENERATE_TAPER = "'{name}': flex taper is degenerate."
DEGENERATE_SECTION = (
    "'{name}': flex {mode} needs a non-zero cross-section "
    "about the flex axis."
)
BAD_AXIS = (
    "Part.flex(axis=...) must be 'X', 'Y', 'Z', ± those, "
    "or a 3-vector, got {value!r}."
)
AXIS_PARALLEL = (
    "'{name}': flex axis must not be parallel to the trim-plane normal."
)
TRIM_COUNT = (
    "Part.flex(trim_planes=...) needs a pair of planes, got {value!r}."
)
TRIM_NOT_PARALLEL = "'{name}': flex trim planes must be parallel."
TRIM_COINCIDENT = (
    "'{name}': flex trim planes must be distinct "
    "(separated along their normal)."
)
TRIM_NOT_PLANE = (
    "'{name}': flex trim plane {label!r} is not a plane."
)
BODY_NOT_SOLID = (
    "Part.flex(body=...) needs a solid body, got {kind!r}."
)
NO_BODY = (
    "'{name}': flex needs an existing solid. Add a pad "
    "or imported body first."
)
OCC_REQUIRED = 'pythonocc-core is required for Part.flex.'
STRETCH_INVERT = (
    "'{name}': flex stretch would invert the region between "
    "the trim planes."
)
NAMED_FACE_AFTER_FLEX = (
    "Part.named_face cannot reference a face after "
    "Part.flex(mode={mode!r}): the flexed solid is faceted."
)
FACE_OP_AFTER_FLEX = (
    "Part.{op} cannot run after Part.flex(mode={mode!r}): "
    "the flexed solid is faceted."
)
MULTI_SOLID = (
    "'{name}': flex needs exactly one solid body, got {count}."
)
MULTI_SHELL = (
    "'{name}': flex produced {count} shells; a void or extra "
    "shell is refused rather than dropped."
)
TOO_MANY_TRIANGLES = (
    "'{name}': flex mesh has {count} triangles; the cap is {cap}."
)
NOT_CLOSED = "'{name}': flex rebuild is not a closed shell."
FREE_EDGES = (
    "'{name}': flex rebuild has {count} free edge(s)."
)
INVALID_SOLID = "'{name}': flex produced an invalid solid."
REVERSED = "'{name}': flex rebuild is reversed."
NO_VOLUME = (
    "'{name}': flex produced no solid volume ({volume:.6f} mm3)."
)
NO_SOLID = "'{name}': flex produced no solid."
REBUILD = "'{name}': flex rebuild produced no solid."
TESSELLATE = "'{name}': flex could not tessellate the solid."
IMPRINT = "'{name}': flex could not imprint the trim planes."
MESH_TRIANGULATION = "'{name}': flex could not build a triangulation."
MESH_SHAPE = "'{name}': flex MakeShapeOnMesh failed."
SOLID_FROM_SHELL = (
    "'{name}': flex could not build a solid from the shell."
)
SEW_FACE = "'{name}': flex could not build a face for sewing."
BODY_MISMATCH = (
    "'{name}': flex body {body!r} is not the current solid."
)

_PARALLEL_DOT = 1.0 - 1e-6
_PLANE_SEP_SI = 1e-9
_TWO_PI = 2.0 * math.pi
_ANGLE_WRAP_EPS = 1e-9


def normalize_mode(value) -> str:
    """One of :data:`FLEX_MODES`, or raise."""
    key = str(value or '').strip().lower()
    if key not in FLEX_MODES:
        raise ValueError(BAD_MODE.format(value=value))
    return key


def taper_factor(value) -> float:
    """Positive finite dimensionless factor, or TypeError / ValueError."""
    if isinstance(value, bool):
        raise TypeError(
            "Part.flex(mode='taper', factor=...) must be a positive "
            f"finite number, got {type(value).__name__}."
        )
    if hasattr(value, 'to') and hasattr(value, 'dimensionality'):
        dim = str(value.dimensionality)
        if dim not in ('dimensionless', ''):
            raise TypeError(
                "Part.flex(mode='taper', factor=...) must be a "
                "dimensionless number, got a Quantity with "
                f"dimensionality {dim}."
            )
        value = value.magnitude
    try:
        factor = float(value)
    except (TypeError, ValueError) as exc:
        raise TypeError(
            "Part.flex(mode='taper', factor=...) must be a positive "
            f"finite number, got {type(value).__name__}."
        ) from exc
    if not math.isfinite(factor) or factor <= 0.0:
        raise ValueError(NONPOSITIVE_FACTOR)
    return factor


def default_deflection_si(sep: float) -> float:
    """0.5 % of the stand-in AABB diagonal (√3 × trim-plane gap)."""
    diag = abs(float(sep)) * math.sqrt(3.0)
    return DEFLECTION_DIAG_FRAC * max(diag, 1e-6)


def deflection_from_bbox_diagonal_si(diagonal_si: float) -> float:
    """0.5 % of a real AABB diagonal (metres)."""
    return DEFLECTION_DIAG_FRAC * max(float(diagonal_si), 1e-6)


def _finite(value) -> bool:
    return value == value and value not in (float('inf'), float('-inf'))


def _dot(a, b) -> float:
    return float(a[0] * b[0] + a[1] * b[1] + a[2] * b[2])


def _sub(a, b):
    return (float(a[0] - b[0]), float(a[1] - b[1]), float(a[2] - b[2]))


def _scale(vec, mag):
    return (float(vec[0] * mag), float(vec[1] * mag), float(vec[2] * mag))


def _cross(a, b):
    return (
        float(a[1] * b[2] - a[2] * b[1]),
        float(a[2] * b[0] - a[0] * b[2]),
        float(a[0] * b[1] - a[1] * b[0]),
    )


def _unit(vec):
    mag = math.sqrt(_dot(vec, vec))
    if mag < 1e-15 or not math.isfinite(mag):
        return None
    return (vec[0] / mag, vec[1] / mag, vec[2] / mag)


def angle_wraps(angle_si: float) -> bool:
    """True when ``|angle|`` is 360 degrees or more."""
    return abs(float(angle_si)) >= _TWO_PI - _ANGLE_WRAP_EPS


def bend_basis(normal, axis=None):
    """``(u, v)`` with ``v`` the bend/twist axis.

    Same triad as the OCC builder. Default: ``hint`` is +X when
    ``|n·X| < 0.9`` else +Y; ``u = normalize(hint × n)``,
    ``v = n × u``. A +Z trim therefore bends around +X. An
    explicit ``axis`` sets ``v`` (projected into the trim plane);
    ``u = v × n``.
    """
    n = _unit(normal) or (0.0, 0.0, 1.0)
    if axis is not None:
        raw = (float(axis[0]), float(axis[1]), float(axis[2]))
        along = _dot(raw, n)
        v = _unit(_sub(raw, _scale(n, along)))
        if v is not None:
            u = _unit(_cross(v, n)) or (1.0, 0.0, 0.0)
            return u, v
    hint = (1.0, 0.0, 0.0) if abs(n[0]) < 0.9 else (0.0, 1.0, 0.0)
    u = _unit(_cross(hint, n))
    if u is None:
        u = _unit(_cross((0.0, 0.0, 1.0), n))
    if u is None:
        u = (1.0, 0.0, 0.0)
    v = _unit(_cross(n, u)) or (0.0, 1.0, 0.0)
    return u, v


def _bbox_corners(lo, hi):
    return [
        (float(x), float(y), float(z))
        for x in (lo[0], hi[0])
        for y in (lo[1], hi[1])
        for z in (lo[2], hi[2])
    ]


def triad_origin_from_bbox(lo, hi, plane_origin, normal):
    """AABB centre projected onto the first trim plane."""
    center = (
        0.5 * (float(lo[0]) + float(hi[0])),
        0.5 * (float(lo[1]) + float(hi[1])),
        0.5 * (float(lo[2]) + float(hi[2])),
    )
    along = _dot(_sub(center, plane_origin), normal)
    return _sub(center, _scale(normal, along))


def project_s_cu(points, origin, normal, u):
    """``(s_min, s_max, cu_min, cu_max)`` of ``points`` in the flex frame."""
    s_vals = []
    cu_vals = []
    for point in points:
        rel = _sub(point, origin)
        s_vals.append(_dot(rel, normal))
        cu_vals.append(_dot(rel, u))
    return min(s_vals), max(s_vals), min(cu_vals), max(cu_vals)


def _warp_bend_su(s, cu, length, angle):
    """Bend-warp a ``(s, cu)`` station. ``length`` shares the length unit."""
    if abs(angle) < 1e-15 or s <= 0.0:
        return float(s), float(cu)
    radius = length / angle
    phi = angle if s >= length else (s / length) * angle
    extra = 0.0 if s <= length else s - length
    rho = radius + cu
    return (
        rho * math.sin(phi) + extra * math.cos(phi),
        rho * math.cos(phi) - radius - extra * math.sin(phi),
    )


def _far_reenters_near(angle, length, s_min, s_max, cu_min, cu_max) -> bool:
    """True when the far rigid rectangle swings into the near AABB."""
    extra_hi = max(0.0, float(s_max) - float(length))
    extras = (0.0, 0.5 * extra_hi, extra_hi)
    cus = (float(cu_min), 0.5 * (cu_min + cu_max), float(cu_max))
    warped_s = []
    warped_cu = []
    for extra in extras:
        for cu in cus:
            s2, cu2 = _warp_bend_su(length + extra, cu, length, angle)
            warped_s.append(s2)
            warped_cu.append(cu2)
            if (s_min - 1e-9 <= s2 <= 1e-9
                    and cu_min - 1e-9 <= cu2 <= cu_max + 1e-9):
                return True
    if not warped_s:
        return False
    return (
        min(warped_s) <= 1e-9
        and s_min <= max(warped_s) + 1e-9
        and min(warped_cu) <= cu_max + 1e-9
        and cu_min <= max(warped_cu) + 1e-9
    )


def bend_collision_message(
        name, angle, length, s_min, s_max, cu_min, cu_max):
    """``SELF_FOLD`` / ``SWEEP_BACK`` text, or ``None`` if the bend is clear.

    ``length``, ``s_*`` and ``cu_*`` must share a unit; ``angle`` is
    radians. Local fold is ``min(cu·sign(θ)) · |θ| / length ≤ −1``.
    Sweep-back is a 180–360° rotation whose far section re-enters
    the unbent near AABB in the ``n``–``u`` plane.
    """
    if (not math.isfinite(angle) or abs(angle) < 1e-15
            or not math.isfinite(length) or length <= 0.0):
        return None
    signed = 1.0 if angle > 0.0 else -1.0
    inner = min(float(cu_min) * signed, float(cu_max) * signed)
    if inner * abs(angle) / length <= -1.0 + 1e-12:
        return SELF_FOLD.format(name=name)
    if abs(angle) > math.pi + 1e-12 and _far_reenters_near(
            angle, length, s_min, s_max, cu_min, cu_max):
        return SWEEP_BACK.format(name=name)
    return None


def _body_extents_si(part, body_name, name):
    """Unposed AABB of ``body_name``, or the part AABB.

    A body name this part does not hold (a FeatureNode from another
    part) refuses with NO_BODY instead of measuring the whole part
    (#3695).
    """
    node = None
    index = getattr(part, '_feature_index', None)
    if index is not None:
        try:
            node = index[body_name]
        except KeyError:
            from kenforma.export.step import FeatureBuildError

            raise FeatureBuildError(NO_BODY.format(name=name)) from None
    if node is not None:
        box = part.feature_bbox_si(node, include_subtractive=False)
        if box is not None:
            return box
    return part._unposed_bbox_si()


def _bbox_is_empty(lo, hi) -> bool:
    return (
        lo[0] > hi[0]
        or (lo[0] == hi[0] == lo[1] == hi[1] == lo[2] == hi[2] == 0.0)
    )


def refuse_authored_bend(
        part, body_name, name, angle_si, origin, normal, length, axis):
    """Call-time fold / sweep-back. Raises; does not register a feature."""
    lo, hi = _body_extents_si(part, body_name, name)
    if _bbox_is_empty(lo, hi):
        return
    triad = triad_origin_from_bbox(lo, hi, origin, normal)
    u, _v = bend_basis(normal, axis)
    s_min, s_max, cu_min, cu_max = project_s_cu(
        _bbox_corners(lo, hi), triad, normal, u)
    message = bend_collision_message(
        name, angle_si, length, s_min, s_max, cu_min, cu_max)
    if message is None:
        return
    from kenforma.export.step import FeatureBuildError

    raise FeatureBuildError(message)


def resolve_flex_axis(value, normal, *, name: str):
    """Unit bend/twist axis, or ``None`` when the default should apply.

    The axis is **v**: the bend happens in the ``n``–``u`` plane with
    ``u = v × n``. The default (when ``value`` is ``None``) prefers
    +X, then +Y: ``u = normalize(hint × n)``, ``v = n × u``, with
    ``hint = +X`` when ``|n·X| < 0.9`` else +Y. For a +Z trim normal
    that default axis is +X.
    """
    if value is None:
        return None
    if isinstance(value, str):
        vec = _AXIS_NAMES.get(value.strip().lower())
        if vec is None:
            raise ValueError(BAD_AXIS.format(value=value))
    elif isinstance(value, (list, tuple)) and len(value) == 3:
        try:
            vec = (float(value[0]), float(value[1]), float(value[2]))
        except (TypeError, ValueError) as exc:
            raise TypeError(BAD_AXIS.format(value=value)) from exc
    else:
        raise TypeError(BAD_AXIS.format(value=value))
    axis = _unit(vec)
    if axis is None:
        raise ValueError(BAD_AXIS.format(value=value))
    n = _unit(normal)
    if n is None:
        raise ValueError(AXIS_PARALLEL.format(name=name))
    if abs(_dot(axis, n)) > 0.999999:
        raise ValueError(AXIS_PARALLEL.format(name=name))
    return axis


def last_faceted_flex(part):
    """Last bend/twist flex on ``part``, or ``None``."""
    features = getattr(part, '_features', None) or getattr(
        part, 'features', ()) or ()
    found = None
    for node in features:
        if getattr(node, 'kind', None) != FLEX_KIND:
            continue
        params = getattr(node, 'params', None) or {}
        if not params.get('faceted', True):
            continue
        if params.get('mode') in FACETED_MODES:
            found = node
    return found


def refuse_named_face_after_flex(part) -> None:
    """Refuse ``named_face`` after a faceted bend or twist."""
    node = last_faceted_flex(part)
    if node is None:
        return
    from kenforma.export.step import FeatureBuildError

    mode = (getattr(node, 'params', None) or {}).get('mode')
    raise FeatureBuildError(NAMED_FACE_AFTER_FLEX.format(mode=mode))


def refuse_face_op_after_flex(part, op: str) -> None:
    """Refuse fillet / chamfer / shell / draft after bend or twist."""
    node = last_faceted_flex(part)
    if node is None:
        return
    from kenforma.export.step import FeatureBuildError

    mode = (getattr(node, 'params', None) or {}).get('mode')
    raise FeatureBuildError(FACE_OP_AFTER_FLEX.format(op=op, mode=mode))


def resolve_body_name(part, body) -> str:
    """Feature name of a solid body, or raise."""
    if hasattr(body, 'name') and hasattr(body, 'kind'):
        name = body.name
        kind = getattr(body, 'kind', None)
        if kind in _NON_SOLID_KINDS:
            raise TypeError(BODY_NOT_SOLID.format(kind=kind))
        return str(name)

    if not isinstance(body, str):
        raise TypeError(
            "Part.flex(body=...) needs a solid feature name or "
            f"FeatureNode, got {type(body).__name__}."
        )

    index = getattr(part, '_feature_index', None)
    if index is None:
        raise KeyError(
            f"Feature name {body!r} was not found. Names that resolve: none."
        )
    node = index[body]
    kind = getattr(node, 'kind', None)
    if kind in _NON_SOLID_KINDS:
        raise TypeError(BODY_NOT_SOLID.format(kind=kind))
    return str(node.name)


def resolve_trim_plane(part, plane, *, label: str, feature_name: str):
    """``(origin_si, unit_normal, store_label)`` for one trim plane."""
    from kenforma.geometry.sketch_frame import (
        sketch_frame_from_face, sketch_plane_frame,
    )

    frame = sketch_plane_frame(plane) if plane is not None else None
    if frame is not None:
        normal = _unit(frame.normal)
        if normal is None:
            raise ValueError(
                TRIM_NOT_PLANE.format(name=feature_name, label=label))
        store = (
            getattr(plane, 'name', None)
            or getattr(plane, 'source_face', None)
            or label
        )
        return tuple(float(c) for c in frame.origin), normal, str(store)

    ident = None
    if hasattr(plane, 'identifier'):
        ident = plane.identifier
    elif isinstance(plane, str):
        ident = plane
        builtin = getattr(part, ident, None)
        if builtin is not None and getattr(builtin, 'plane', None) is not None:
            return resolve_trim_plane(
                part, builtin, label=ident, feature_name=feature_name)
        datum = (getattr(part, '_datum_planes', None) or {}).get(ident)
        if datum is not None:
            return resolve_trim_plane(
                part, datum, label=ident, feature_name=feature_name)
    else:
        raise TypeError(
            "Part.flex(trim_planes=...) needs two planes "
            "(ReferencePlane, named planar face, or XY/XZ/YZ), "
            f"got {type(plane).__name__}."
        )

    named = part.named_face(ident)
    from kenforma.geometry.face_frame import named_face_frame

    face_frame = named_face_frame(part, named.identifier)
    placed = sketch_frame_from_face(face_frame)
    if placed is None:
        raise ValueError(
            TRIM_NOT_PLANE.format(
                name=feature_name, label=named.identifier))
    normal = _unit(placed.normal)
    if normal is None:
        raise ValueError(
            TRIM_NOT_PLANE.format(
                name=feature_name, label=named.identifier))
    return (
        tuple(float(c) for c in placed.origin),
        normal,
        named.identifier,
    )


def orient_trim_pair(origin_a, normal_a, origin_b, normal_b, *, name: str):
    """Parallel, distinct planes oriented so ``normal`` points a→b."""
    na = _unit(normal_a)
    nb = _unit(normal_b)
    if na is None or nb is None:
        raise ValueError(TRIM_NOT_PARALLEL.format(name=name))
    align = _dot(na, nb)
    if abs(align) < _PARALLEL_DOT:
        raise ValueError(TRIM_NOT_PARALLEL.format(name=name))
    if align < 0.0:
        nb = _scale(nb, -1.0)

    delta = _sub(origin_b, origin_a)
    sep = _dot(delta, na)
    if abs(sep) < _PLANE_SEP_SI:
        raise ValueError(TRIM_COINCIDENT.format(name=name))
    if sep < 0.0:
        na = _scale(na, -1.0)
        nb = _scale(nb, -1.0)
        sep = -sep
    return (
        tuple(float(c) for c in origin_a),
        tuple(float(c) for c in na),
        tuple(float(c) for c in origin_b),
        tuple(float(c) for c in nb),
        float(sep),
    )


class FlexMixin:
    """Placeholder mixin retained for MRO compatibility; ``Part.flex`` is
    registered as a ``@register_feature`` plugin in ``kenforma/features/flex.py``."""
