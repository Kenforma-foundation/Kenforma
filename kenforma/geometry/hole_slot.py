"""
kenforma.geometry.hole_slot
===========================
OCC helpers for Hole Wizard slots.

``Part.hole`` registers a stadium cut (two semicircles + two lines).
This module is the OCC half: refuse when pythonocc-core is missing,
classify the **full 3D cut volume** (bore plus counterbore / countersink
stack, including a tapered countersink) against the entry-face outer
wire extruded along the cut, and name the analytic volumes the OCC
tests compare against. Feature construction stays in
``kenforma.part._hole``. A ``countersink_slot`` is a ``cut_loft``
frustum-stadium; other slots stay on the ``cut_extrude`` prism path.
"""

from __future__ import annotations

import math
from typing import Iterable, Optional, Sequence


OCC_REQUIRED_FOR_SLOTS = (
    'pythonocc-core is required for Hole Wizard slots.'
)

SLOT_DOES_NOT_FIT_FACE = 'Slot does not fit the face.'

# Outline samples per semicircle, plus the four tangent points.
_SEMICIRCLE_SAMPLES = 8
_FACE_CLASSIFIER_TOL_MM = 1e-5
_PLANE_NORMAL_DOT = 0.999
_PLANE_DIST_TOL_MM = 0.05


def occ_available() -> bool:
    """True when pythonocc-core can be imported."""
    try:
        import OCC.Core  # noqa: F401
    except ImportError:
        return False
    return True


def require_occ_for_slots() -> None:
    """Refuse slot / advanced holes when OpenCASCADE is not installed."""
    if not occ_available():
        raise RuntimeError(OCC_REQUIRED_FOR_SLOTS)


def slot_params_from_dump(params: Optional[dict]) -> dict:
    """Slot fields from a feature dump. Missing keys default so old dumps load."""
    params = params or {}
    return {
        'hole_slot_length_si': params.get('hole_slot_length_si'),
        'hole_slot_angle_deg': params.get('hole_slot_angle_deg', 0.0),
        'hole_stack': params.get('hole_stack'),
    }


def slot_removed_volume_mm3(
    width_mm: float, length_cc_mm: float, depth_mm: float,
) -> float:
    """Stadium prism: one disk plus a ``length × width`` rectangle, times depth.

    ``length_cc_mm`` is centre-to-centre. Two half-cylinders make one
    cylinder of diameter ``width_mm``.
    """
    radius = float(width_mm) * 0.5
    return (
        math.pi * radius * radius + float(length_cc_mm) * float(width_mm)
    ) * float(depth_mm)


def counterbore_slot_removed_volume_mm3(
    bore_mm: float,
    length_cc_mm: float,
    depth_mm: float,
    cbore_mm: float,
    cbore_depth_mm: float,
) -> float:
    """Union of a counterbore stadium pocket and a through/blind bore stadium.

    Both tools start at the entry face. The overlap in the pocket is
    the smaller stadium through ``cbore_depth_mm``.
    """
    pocket = slot_removed_volume_mm3(cbore_mm, length_cc_mm, cbore_depth_mm)
    below = max(float(depth_mm) - float(cbore_depth_mm), 0.0)
    bore_below = slot_removed_volume_mm3(bore_mm, length_cc_mm, below)
    return pocket + bore_below


def countersink_slot_removed_volume_mm3(
    bore_mm: float,
    length_cc_mm: float,
    depth_mm: float,
    csk_mm: float,
    csk_depth_mm: float,
) -> float:
    """Tapered countersink stadium plus the bore stadium below it.

    Large-end radius ``R`` (csk) tapers to bore radius ``r`` over
    height ``h``. The frustum-stadium is a truncated-cone pair of
    caps plus a ruled trapezoid of centre-to-centre length ``L``::

        V = (1/3) π h (R² + R r + r²) + L h (R + r)
            + (π r² + 2 L r) · max(t − h, 0)

    Both depths are measured from the entry face. This is **not**
    the counterbore-slot prism of the large-end stadium.
    """
    radius_large = float(csk_mm) * 0.5
    radius_small = float(bore_mm) * 0.5
    height = float(csk_depth_mm)
    length = float(length_cc_mm)
    below = max(float(depth_mm) - height, 0.0)
    frustum = (
        (math.pi / 3.0) * height * (
            radius_large * radius_large
            + radius_large * radius_small
            + radius_small * radius_small
        )
        + length * height * (radius_large + radius_small)
    )
    bore_below = slot_removed_volume_mm3(bore_mm, length_cc_mm, below)
    return frustum + bore_below


def slot_outline_uv_si(
    cx_si: float,
    cy_si: float,
    length_si: float,
    radius_si: float,
    angle_rad: float,
    *,
    samples: int = _SEMICIRCLE_SAMPLES,
) -> tuple[tuple[float, float], ...]:
    """Stadium outline in plane UV (metres), including centres and side mids."""
    return tuple(
        (u, v) for u, v, _depth in _layer_uvd_si(
            cx_si, cy_si, length_si, radius_si, angle_rad, 0.0,
            samples=samples,
        )
    )


def slot_cut_volume_uvd_si(
    cx_si: float,
    cy_si: float,
    length_si: float,
    angle_rad: float,
    layers: Sequence[tuple[float, float]],
    *,
    taper: Optional[tuple[float, float, float]] = None,
    samples: int = _SEMICIRCLE_SAMPLES,
) -> tuple[tuple[float, float, float], ...]:
    """Full cut-volume samples ``(u, v, depth_si)`` from the entry face.

    ``layers`` are ``(radius_si, depth_si)`` stadiums (counterbore
    pocket, bore, …). ``taper`` is ``(radius_start, radius_end,
    depth_si)`` for a countersink frustum, sampled at intermediate
    stations so the cone sides are tested, not only the 2D outline.
    Depth is along the cut, measured from the entry face.
    """
    points: list[tuple[float, float, float]] = []
    for radius_si, depth_si in layers:
        points.extend(_layer_uvd_si(
            cx_si, cy_si, length_si, radius_si, angle_rad, depth_si,
            samples=samples,
        ))
    if taper is not None:
        radius_start, radius_end, taper_depth = taper
        n = max(int(samples), 2)
        for i in range(n + 1):
            frac = i / n
            radius = radius_start + frac * (radius_end - radius_start)
            points.extend(_layer_uvd_si(
                cx_si, cy_si, length_si, radius, angle_rad,
                frac * float(taper_depth),
                samples=samples,
            ))
    return tuple(points)


def slot_fits_entry_face(
    part,
    plane,
    samples_uvd_si: Sequence[tuple[float, ...]],
    *,
    direction: Optional[str] = None,
) -> bool:
    """True when every cut-volume sample lies in the entry-face prism.

    The prism is each matching entry face's **outer wire** extruded
    along the cut. An already-cut hole (inner wire) does not
    false-refuse; a C-gap or a tool that leaves the footprint does.
    Samples are the full stack (and taper), not only the 2D outline.
    """
    require_occ_for_slots()
    from kenforma.export.step import FeatureEvaluator
    from kenforma.geometry.sketch_frame import sketch_plane_frame

    frame = sketch_plane_frame(plane)
    if frame is None:
        return False
    solid, _ = FeatureEvaluator(part).evaluate()
    if solid is None:
        return False
    faces = _entry_faces(solid, frame)
    if not faces:
        return False
    triples = _as_uvd_samples(samples_uvd_si)
    if not triples:
        return False
    sign = -1.0 if str(direction or '-Z').startswith('-') else 1.0
    prisms = _entry_outer_prisms(faces, frame, triples, sign)
    if not prisms:
        return False
    for u_si, v_si, depth_si in triples:
        if not _point_in_any_prism(prisms, frame, u_si, v_si, depth_si, sign):
            return False
    return True


def refuse_if_slot_misses_face(
    part,
    plane,
    samples_uvd_si: Iterable[tuple[float, ...]],
    *,
    direction: Optional[str] = None,
) -> None:
    """Raise when the full cut volume is not inside the entry-face prism."""
    if not slot_fits_entry_face(
            part, plane, tuple(samples_uvd_si), direction=direction):
        raise ValueError(SLOT_DOES_NOT_FIT_FACE)


def _entry_faces(solid, frame) -> list:
    from OCC.Core.BRepAdaptor import BRepAdaptor_Surface
    from OCC.Core.GeomAbs import GeomAbs_Plane
    from OCC.Core.TopAbs import TopAbs_FACE
    from OCC.Core.TopExp import TopExp_Explorer

    faces = []
    explorer = TopExp_Explorer(solid, TopAbs_FACE)
    while explorer.More():
        face = explorer.Current()
        surf = BRepAdaptor_Surface(face)
        if surf.GetType() == GeomAbs_Plane and _face_matches_frame(surf.Plane(), frame):
            faces.append(face)
        explorer.Next()
    return faces


def _face_matches_frame(pln, frame) -> bool:
    normal = pln.Axis().Direction()
    nx, ny, nz = frame.normal
    dot = abs(normal.X() * nx + normal.Y() * ny + normal.Z() * nz)
    if dot < _PLANE_NORMAL_DOT:
        return False
    loc = pln.Location()
    ox, oy, oz = (c * 1000.0 for c in frame.origin)
    dist = abs(
        (ox - loc.X()) * normal.X()
        + (oy - loc.Y()) * normal.Y()
        + (oz - loc.Z()) * normal.Z()
    )
    return dist <= _PLANE_DIST_TOL_MM


def _layer_uvd_si(
    cx_si: float,
    cy_si: float,
    length_si: float,
    radius_si: float,
    angle_rad: float,
    depth_si: float,
    *,
    samples: int = _SEMICIRCLE_SAMPLES,
) -> tuple[tuple[float, float, float], ...]:
    """One stadium layer: outline, centres, midpoint, and side mids."""
    half = float(length_si) * 0.5
    ca = math.cos(angle_rad)
    sa = math.sin(angle_rad)
    px, py = -sa, ca
    c1x = cx_si - half * ca
    c1y = cy_si - half * sa
    c2x = cx_si + half * ca
    c2y = cy_si + half * sa
    depth = float(depth_si)
    points = [
        (c1x, c1y, depth),
        (c2x, c2y, depth),
        (cx_si, cy_si, depth),
        (c1x + radius_si * px, c1y + radius_si * py, depth),
        (c2x + radius_si * px, c2y + radius_si * py, depth),
        (c1x - radius_si * px, c1y - radius_si * py, depth),
        (c2x - radius_si * px, c2y - radius_si * py, depth),
        (cx_si + radius_si * px, cy_si + radius_si * py, depth),
        (cx_si - radius_si * px, cy_si - radius_si * py, depth),
    ]
    n = max(int(samples), 2)
    # Left cap: outward from c1, CCW from (angle+90°) through (angle+180°).
    for i in range(n + 1):
        ang = angle_rad + math.pi * 0.5 + math.pi * (i / n)
        points.append((
            c1x + radius_si * math.cos(ang),
            c1y + radius_si * math.sin(ang),
            depth,
        ))
    # Right cap: outward from c2, CCW from (angle-90°) through ``angle``.
    for i in range(n + 1):
        ang = angle_rad - math.pi * 0.5 + math.pi * (i / n)
        points.append((
            c2x + radius_si * math.cos(ang),
            c2y + radius_si * math.sin(ang),
            depth,
        ))
    return tuple(points)


def _as_uvd_samples(
    samples: Sequence[tuple[float, ...]],
) -> tuple[tuple[float, float, float], ...]:
    triples = []
    for sample in samples:
        if len(sample) >= 3:
            triples.append((float(sample[0]), float(sample[1]), float(sample[2])))
        elif len(sample) == 2:
            triples.append((float(sample[0]), float(sample[1]), 0.0))
    return tuple(triples)


def _entry_outer_prisms(faces, frame, samples_uvd, sign: float) -> list:
    from OCC.Core.BRepBuilderAPI import BRepBuilderAPI_MakeFace
    from OCC.Core.BRepPrimAPI import BRepPrimAPI_MakePrism
    from OCC.Core.BRepTools import breptools
    from OCC.Core.gp import gp_Vec

    max_depth_mm = max((abs(d) * 1000.0 for _u, _v, d in samples_uvd), default=0.0)
    max_depth_mm = max(max_depth_mm, 1.0) + 0.05
    nx, ny, nz = frame.normal
    vec = gp_Vec(
        sign * nx * max_depth_mm,
        sign * ny * max_depth_mm,
        sign * nz * max_depth_mm,
    )
    prisms = []
    for face in faces:
        wire = breptools.OuterWire(face)
        if wire is None or wire.IsNull():
            continue
        maker = BRepBuilderAPI_MakeFace(wire, True)
        if not maker.IsDone():
            continue
        prism = BRepPrimAPI_MakePrism(maker.Face(), vec)
        if not prism.IsDone():
            continue
        shape = prism.Shape()
        if shape is not None and not shape.IsNull():
            prisms.append(shape)
    return prisms


def _point_in_any_prism(prisms, frame, u_si: float, v_si: float,
                        depth_si: float, sign: float) -> bool:
    from OCC.Core.BRepClass3d import BRepClass3d_SolidClassifier
    from OCC.Core.TopAbs import TopAbs_IN, TopAbs_ON
    from OCC.Core.gp import gp_Pnt

    xx, xy, xz = frame.ax_x
    yx, yy, yz = frame.ax_y
    ox, oy, oz = frame.origin
    nx, ny, nz = frame.normal
    pnt = gp_Pnt(
        (ox + u_si * xx + v_si * yx + sign * depth_si * nx) * 1000.0,
        (oy + u_si * xy + v_si * yy + sign * depth_si * ny) * 1000.0,
        (oz + u_si * xz + v_si * yz + sign * depth_si * nz) * 1000.0,
    )
    classifier = BRepClass3d_SolidClassifier()
    for shape in prisms:
        classifier.Load(shape)
        classifier.Perform(pnt, _FACE_CLASSIFIER_TOL_MM)
        if classifier.State() in (TopAbs_IN, TopAbs_ON):
            return True
    return False
