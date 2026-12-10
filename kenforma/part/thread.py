"""Authoring helpers for the modelled ``Part.thread`` feature.

Pure Python — no OCC required. The evaluator builds the helical
solid from the params this module normalises. Spec lookup is
:func:`kenforma.thread.thread_spec`.

The tooth is the ISO 68-1 basic 60° profile (H = √3/2 · P,
depth 5H/8, crest flat P/8, root flat P/4). ``length`` and
``offset`` run from the named edge into the adjacent cylinder.
v1 is right-hand only and has no runout.

Tolerances (SI metres): ``DIAMETER_TOL_SI`` = 5e-5 (0.050 mm)
for the edge-vs-spec diameter check; ``SPAN_TOL_SI`` = 1e-6
(0.001 mm) for offset+length vs the cylinder span.
"""

from __future__ import annotations

import math

from kenforma.geometry.rounding_select import (
    is_edge_identifier,
    parse_edge_identifier,
)

THREAD_METHODS = ('cut', 'extrude')

#: Edge diameter must match the spec diameter for the method
#: within this many metres (0.050 mm).
DIAMETER_TOL_SI = 5e-5

#: offset + length may not exceed the cylinder span by more
#: than this many metres (0.001 mm).
SPAN_TOL_SI = 1e-6

THREAD_VIEWPORT_UNAVAILABLE = (
    'Thread built; viewport preview unavailable for this body'
)

BAD_METHOD = (
    "Part.thread(method=...) must be 'cut' or 'extrude', got {value!r}."
)

NEED_EDGE = (
    'Part.thread needs a named edge or an edge identifier '
    "of the form '<face>.edge_<N>'."
)

NOT_AN_EDGE = (
    "Part.thread(edge=...) needs a circular-edge identifier of "
    "the form '<face>.edge_<N>', got {value!r}."
)

NONPOSITIVE_LENGTH = (
    'Part.thread(length=...) must be a positive length.'
)

NONPOSITIVE_PITCH = (
    'Part.thread(spec=...) has a non-positive pitch.'
)

NEGATIVE_OFFSET = (
    'Part.thread(offset=...) must not be negative.'
)

NONFINITE_OFFSET = (
    'Part.thread(offset=...) must be a finite length.'
)

NO_BODY = (
    "'{name}': thread needs an existing solid. Add a pad or cut first."
)

NOT_CIRCULAR = (
    "'{name}': thread needs a circular edge; {edge} is {kind}."
)

DIAMETER_MISMATCH = (
    "'{name}': thread spec {spec} (Ø{spec_mm:.3f} mm) does not match "
    "the cylinder edge {edge} (Ø{edge_mm:.3f} mm)."
)

SPAN_EXCEEDED = (
    "Part.thread(offset+length) is longer than the cylinder "
    "({need:.3f} mm > {span:.3f} mm)."
)

TAP_ON_EXTERNAL = (
    "Part.thread(method='extrude') cannot use a tap-drill host; "
    "tap-drill applies to internal threads only."
)

NO_CHANGE = (
    "'{name}': thread {method} left the solid's volume unchanged at "
    '{volume:.3f} mm3. The thread does not meet the body.'
)

BUILD_FAILED = (
    "'{name}': thread {method} failed to build the helical solid "
    '({reason}).'
)

_SUBTRACTIVE_KINDS = frozenset({
    'cut_extrude', 'cut_revolve', 'cut_sweep', 'hole', 'thread_hole',
    'difference',
})


def iso_68_1(pitch_si: float, profile: str = 'V60') -> dict:
    """ISO 68-1 basic-profile dimensions in SI metres.

    Exact basic profile (ISO 68-1:1998): 60° included angle,
    H = (√3/2)·P, height of engagement 5H/8, crest flat P/8 at
    the major line, root flat P/4 at the minor line. The opening
    at the major line is 7P/8; the material at the minor line is
    3P/4. V55 uses the same truncation ratios on a 55° triangle.
    """
    pitch = float(pitch_si)
    half = math.radians(27.5 if profile == 'V55' else 30.0)
    height = pitch / (2.0 * math.tan(half))
    depth = 5.0 * height / 8.0
    return {
        'H': height,
        'depth': depth,
        'crest_flat': pitch / 8.0,
        'root_flat': pitch / 4.0,
        'major_surface_width': 7.0 * pitch / 8.0,
        'minor_surface_width': 3.0 * pitch / 4.0,
    }


def iso_68_1_minor_si(major_si: float, pitch_si: float,
                      profile: str = 'V60') -> float:
    """ISO 68-1 basic minor diameter (metres)."""
    return float(major_si) - 2.0 * iso_68_1(pitch_si, profile)['depth']


def at_major_diameter(method: str, internal: bool) -> bool:
    """True when the named edge sits on the major cylinder."""
    if method == 'cut':
        return not internal
    return bool(internal)


def normalize_method(value) -> str:
    """``'cut'`` or ``'extrude'``."""
    key = str(value or '').strip().lower()
    if key not in THREAD_METHODS:
        raise ValueError(BAD_METHOD.format(value=value))
    return key


def offset_si(part, offset) -> float:
    """Start offset in SI metres. Bare ``0`` / ``0.0`` is no offset."""
    if offset is None:
        return 0.0
    if isinstance(offset, (int, float)) and offset == 0:
        return 0.0
    value = part._to_si_length(
        offset, _method='Part.thread', _arg_name='offset')
    if value is None or not _finite(value):
        raise ValueError(NONFINITE_OFFSET)
    if float(value) < 0.0:
        raise ValueError(NEGATIVE_OFFSET)
    return float(value)


def length_si(part, length) -> float:
    """Thread length in SI metres. Must be a positive Quantity."""
    value = part._to_si_length(
        length, _method='Part.thread', _arg_name='length')
    if value is None or not _finite(value) or float(value) <= 0.0:
        raise ValueError(NONPOSITIVE_LENGTH)
    return float(value)


def require_positive_pitch(pitch_si: float) -> float:
    """Refuse a missing or non-positive pitch before turns = L/P."""
    if not _finite(pitch_si) or float(pitch_si) <= 0.0:
        raise ValueError(NONPOSITIVE_PITCH)
    return float(pitch_si)


def edge_selector(edge) -> str:
    """Stored ``<face>.edge_<N>`` identifier."""
    from kenforma.geometry.edge import NamedEdge

    if isinstance(edge, NamedEdge):
        selector = edge.identifier
    elif isinstance(edge, str):
        selector = edge
    else:
        raise TypeError(NEED_EDGE)
    if not is_edge_identifier(selector):
        raise ValueError(NOT_AN_EDGE.format(value=edge))
    return selector


def edge_face_name(selector: str) -> str:
    """Face half of an edge identifier. Caller has already validated form."""
    parsed = parse_edge_identifier(selector)
    if parsed is None:
        raise ValueError(NOT_AN_EDGE.format(value=selector))
    return parsed[0]


def validate_host(part, selector: str, *, spec_name: str, major_si: float,
                  pitch_si: float, tap_si: float, method: str,
                  length_m: float, offset_m: float, profile: str,
                  feature_name: str) -> dict:
    """Call-time host checks. Returns cylinder facts for the node.

    Refuses a non-circular edge, a diameter that does not match the
    spec for ``method``, a negative offset (already checked), and
    ``offset + length`` past the cylinder span. When OCC can
    enumerate the named face's edges, the indexed edge is checked
    now. Without OCC, a predicted adjacent cylinder is required.
    """
    parsed = parse_edge_identifier(selector)
    face_id = parsed[0] if parsed else selector
    index = parsed[1] if parsed else 0
    named = part.named_face(face_id)
    occ_frame = _occ_edge_frame(named, index, selector, feature_name)
    host = _host_cylinder(part, named, occ_frame)
    if host is None:
        kind = 'not circular'
        if occ_frame is not None:
            kind = getattr(occ_frame, 'kind', None) or kind
        raise ValueError(NOT_CIRCULAR.format(
            name=feature_name, edge=selector, kind=kind))
    radius_si, length_host, internal = host
    edge_dia = 2.0 * float(radius_si)
    refuse_tap_on_external_extrude(
        method=method, internal=internal, edge_dia_si=edge_dia,
        tap_si=tap_si, major_si=major_si, pitch_si=pitch_si,
        profile=profile)
    allowed, on_major = expected_host_diameters(
        major_si, pitch_si, tap_si, method, internal, profile)
    if not any(abs(edge_dia - dia) <= DIAMETER_TOL_SI for dia in allowed):
        raise ValueError(DIAMETER_MISMATCH.format(
            name=feature_name,
            spec=spec_name,
            spec_mm=float(major_si) * 1000.0,
            edge=selector,
            edge_mm=edge_dia * 1000.0,
        ))
    if length_host is not None:
        need = float(offset_m) + float(length_m)
        if need > float(length_host) + SPAN_TOL_SI:
            raise ValueError(SPAN_EXCEEDED.format(
                need=need * 1000.0,
                span=float(length_host) * 1000.0,
            ))
    return {
        'host_diameter_si': float(edge_dia),
        'host_length_si': (
            None if length_host is None else float(length_host)),
        'host_internal': bool(internal),
        'host_at_major': bool(on_major),
    }


def expected_host_diameters(major_si, pitch_si, tap_si, method, internal,
                            profile):
    """Allowed host diameters (metres) for ``method`` on this cylinder.

    Call time and build time must pass the same arguments. Tap-drill
    is an internal-thread host only; an external extrude may sit on
    the ISO 68-1 minor diameter, never on the tap.
    """
    on_major = at_major_diameter(method, internal)
    if on_major:
        return (float(major_si),), True
    minor = iso_68_1_minor_si(major_si, pitch_si, profile)
    allowed = [minor]
    if (
        internal
        and tap_si is not None
        and _finite(tap_si)
        and float(tap_si) > 0.0
    ):
        allowed.append(float(tap_si))
    return tuple(allowed), False


_expected_diameters = expected_host_diameters


def refuse_tap_on_external_extrude(*, method, internal, edge_dia_si,
                                   tap_si, major_si, pitch_si, profile):
    """Refuse a tap-drill shaft for an external ``extrude``."""
    if internal or method != 'extrude':
        return
    if tap_si is None or not _finite(tap_si) or float(tap_si) <= 0.0:
        return
    if abs(float(edge_dia_si) - float(tap_si)) > DIAMETER_TOL_SI:
        return
    minor = iso_68_1_minor_si(major_si, pitch_si, profile)
    if abs(float(edge_dia_si) - minor) <= DIAMETER_TOL_SI:
        return
    raise ValueError(TAP_ON_EXTERNAL)


_THREAD_FLOAT_KEYS = frozenset({
    'length_si', 'offset_si', 'host_diameter_si', 'host_length_si',
    'thread_major_si', 'thread_minor_si', 'thread_pitch_si',
    'thread_tap_si',
})
_THREAD_BOOL_KEYS = frozenset({'host_internal', 'host_at_major'})


def thread_params_from_dump(raw) -> dict:
    """Restore thread params from ``FeatureNode.to_dict`` / JSON."""
    if not isinstance(raw, dict):
        raise TypeError('thread dump params must be a dict')
    out = {}
    for key, value in raw.items():
        if key in _THREAD_BOOL_KEYS:
            out[key] = value in (True, 'True', 'true', '1', 1)
        elif key in _THREAD_FLOAT_KEYS:
            if value in (None, 'None', ''):
                out[key] = None
            else:
                out[key] = float(value)
        else:
            out[key] = value
    return out


def _occ_edge_frame(named, index, selector, feature_name):
    """EdgeFrame when OCC can enumerate; ``None`` if it cannot."""
    reason = None
    getter = getattr(named, 'edges_unavailable_reason', None)
    if callable(getter):
        reason = getter()
    if reason:
        return None
    try:
        edges = list(named.edges)
    except Exception:
        return None
    if not edges:
        return None
    if index < 0 or index >= len(edges):
        raise ValueError(NOT_CIRCULAR.format(
            name=feature_name, edge=selector, kind='missing'))
    frame = edges[index].frame()
    if frame is None or not getattr(frame, 'is_circle', False):
        kind = getattr(frame, 'kind', None) or 'not circular'
        raise ValueError(NOT_CIRCULAR.format(
            name=feature_name, edge=selector, kind=kind))
    return frame


def _host_cylinder(part, named, occ_frame):
    """``(radius_si, length_si_or_None, internal)`` or ``None``."""
    from kenforma.geometry.face_frame import named_face_frame
    from kenforma.part.feature_names import lookup_face_source

    if occ_frame is not None and getattr(occ_frame, 'is_circle', False):
        radius = float(occ_frame.radius)
        cyl = _adjacent_predicted_cylinder(part, named)
        length = None if cyl is None else cyl[1]
        if length is None:
            length = _owner_depth_si(part, named)
        internal = _predicted_internal(part, named)
        return radius, length, internal

    frame = named_face_frame(part, named.identifier)
    if frame is not None and frame.is_cylinder and frame.radius is not None:
        length = _owner_depth_si(part, named)
        if lookup_face_source(part, named.identifier) is not None:
            length = _extent_or_depth(part, named, length)
        return float(frame.radius), length, _predicted_internal(part, named)

    cyl = _adjacent_predicted_cylinder(part, named)
    if cyl is None:
        return None
    radius, length, internal = cyl
    return radius, length, internal


def _adjacent_predicted_cylinder(part, named):
    """Same-feature cylinder sibling, or ``None``."""
    from kenforma.geometry.face_frame import named_face_frame
    from kenforma.part.feature_names import lookup_face_source, split_selector

    owner_name = getattr(named, 'created_by', None)
    if not owner_name:
        head, _rest = split_selector(named.identifier)
        node = lookup_face_source(part, head)
        owner_name = getattr(node, 'name', None)
    found = []
    for other in part.named_faces():
        if getattr(other, 'created_by', None) != owner_name:
            continue
        if other.identifier == named.identifier:
            continue
        frame = named_face_frame(part, other.identifier)
        if frame is None or not frame.is_cylinder or frame.radius is None:
            continue
        found.append((float(frame.radius), other))
    if len(found) != 1:
        return None
    radius, other = found[0]
    length = _owner_depth_si(part, other)
    return radius, length, _predicted_internal(part, other)


def _predicted_internal(part, named) -> bool:
    from kenforma.part.feature_names import lookup_face_source, split_selector

    node = lookup_face_source(part, getattr(named, 'created_by', '') or '')
    if node is None:
        head, _rest = split_selector(named.identifier)
        node = lookup_face_source(part, head)
    kind = getattr(node, 'kind', None) if node is not None else None
    return kind in _SUBTRACTIVE_KINDS


def _owner_depth_si(part, named):
    from kenforma.part.feature_names import lookup_face_source, split_selector

    node = lookup_face_source(part, getattr(named, 'created_by', '') or '')
    if node is None:
        head, _rest = split_selector(named.identifier)
        node = lookup_face_source(part, head)
    if node is None:
        return None
    raw = (getattr(node, 'params', None) or {}).get('depth_si')
    try:
        depth = float(raw)
    except (TypeError, ValueError):
        return None
    return depth if depth > 0.0 else None


def _extent_or_depth(part, named, fallback):
    try:
        from kenforma.drawing.binding.expected import expected_attrs
        attrs = expected_attrs(named, part)
    except Exception:
        return fallback
    raw = (attrs or {}).get('extent')
    try:
        extent_mm = float(raw)
    except (TypeError, ValueError):
        return fallback
    if extent_mm <= 0.0:
        return fallback
    return extent_mm * 1e-3


def _finite(value) -> bool:
    try:
        return math.isfinite(float(value))
    except (TypeError, ValueError):
        return False
