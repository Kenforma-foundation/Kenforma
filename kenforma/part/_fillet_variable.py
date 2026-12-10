"""Authoring and OCC evaluation for :meth:`Part.fillet_variable`.

Supports:
1. Single-edge multi-point ``(u, radius)`` laws. Default calls build
   and save exactly as before.
2. Automatic G1 tangent-edge chain propagation (``propagate_tangent=True``)
   with arc-length-parameterized ``(s, r)`` radius laws across multi-edge
   contours.
3. Constant or variable chord-width fillet mode (``chord_width=...``) using
   local adjacent-face dihedral angles, plus ``fillet_shape`` selection
   (``'rational'``, ``'quasi_angular'``, ``'polynomial'`` via
   ``OCC.Core.ChFi3d.ChFi3d_FilletShape``).
"""

from __future__ import annotations

import math
from typing import Optional


KIND = 'fillet_variable'
PREFIX = 'FilletVar'
METHOD = 'Part.fillet_variable'

NEEDS_EDGE = (
    f"{METHOD} needs one named edge "
    f"(e.g. 'Box.top.edge_0'), not a face or a collection."
)
NEEDS_RADII = (
    f"{METHOD} requires radii=[(u, r), ...] with at least two "
    f"(parameter, length Quantity) stations, "
    f"e.g. radii=[(0.0, 2*mm), (0.5, 4*mm), (1.0, 2*mm)]."
)
NEEDS_RADII_OR_CHORD = (
    f"{METHOD} requires either radii=[(u, r), ...] or chord_width=..., "
    f"not both and not neither."
)
U_RANGE = (
    f"{METHOD} station parameters must be numbers in [0, 1], "
    f"strictly increasing, starting at 0 and ending at 1."
)
RADIUS_QUANTITY = (
    f"{METHOD} each radius requires a length Quantity "
    f"(e.g. 2*mm)."
)
RADIUS_POSITIVE = (
    f"{METHOD} each radius must be a finite positive length."
)
CHORD_QUANTITY = (
    f"{METHOD} chord_width requires a positive length Quantity (e.g. 4*mm) "
    f"or [(s, width), ...] stations."
)
FILLET_SHAPE_INVALID = (
    f"{METHOD} fillet_shape must be 'rational', 'quasi_angular', or 'polynomial'."
)
CLOSED_CHAIN = (
    f"{METHOD} cannot run a varying law around a closed edge or closed "
    f"tangent loop; use a constant radius, or a law whose first and last "
    f"radius match."
)
CHORD_ANGLE = (
    f"{METHOD} chord_width cannot measure the angle between the two faces "
    f"at this edge; use radii=[...] instead."
)
EDGE_INDEX = (
    f"{METHOD} edge index is out of range for the named face."
)
CLOSED_EDGE = (
    f"{METHOD} cannot apply a multi-point law to a closed edge: "
    f"the start-to-end rule is undefined when the first vertex "
    f"is the last vertex."
)
TANGENT_CHAIN = (
    f"{METHOD} cannot apply a multi-point law to a tangent-continuous "
    f"chain: OpenCASCADE's BRepFilletAPI_MakeFillet spreads the law, "
    f"and invented radii, over every tangent neighbour."
)
RADIUS_TOO_LARGE = (
    f"{METHOD} a station radius is larger than the host solid allows."
)
MALFORMED_STATION = (
    f"{METHOD} each radii station must be (u, radius)."
)
STALE_EDGE_HINT = (
    'Fillet a different edge, or apply this variable-radius fillet '
    'before any other fillet or chamfer on the same edge.'
)

VALID_FILLET_SHAPES = ('rational', 'quasi_angular', 'polynomial')


def stale_edge_message(ident: str) -> str:
    return (
        f"{METHOD} cannot use {ident!r}: it is not an edge on the solid now. "
        f"{STALE_EDGE_HINT}"
    )


def _as_identifier(edge) -> str:
    from kenforma.geometry.edge import NamedEdge
    from kenforma.geometry.face import NamedFace
    from kenforma.geometry.rounding_select import identifier_of

    if isinstance(edge, (list, tuple, set)) and not isinstance(edge, str):
        raise TypeError(NEEDS_EDGE)
    if isinstance(edge, NamedFace):
        raise TypeError(NEEDS_EDGE)
    if isinstance(edge, NamedEdge):
        return edge.identifier
    if isinstance(edge, str):
        return edge
    try:
        return identifier_of(edge)
    except TypeError:
        raise TypeError(NEEDS_EDGE) from None


def resolve_edge(part, edge) -> str:
    """One ``<face>.edge_<N>`` identifier, or a TypeError / KeyError."""
    from kenforma.geometry.rounding_select import (
        is_edge_identifier, parse_edge_identifier,
    )

    ident = _as_identifier(edge)
    if not is_edge_identifier(ident):
        raise TypeError(NEEDS_EDGE)
    face_name, index = parse_edge_identifier(ident)
    named = part.named_face(face_name)
    edges = named.edges
    if edges and (index < 0 or index >= len(edges)):
        last = max(len(edges) - 1, 0)
        raise ValueError(
            f"{METHOD} {ident!r} is out of range — "
            f"{named.identifier!r} has {len(edges)} edges "
            f"(edge_0 to edge_{last})."
        )
    return f'{named.identifier}.edge_{index}'


def _occ_available() -> bool:
    try:
        import OCC.Core  # noqa: F401
    except ImportError:
        return False
    return True


def _edge_is_closed(occ_edge) -> bool:
    from OCC.Core.TopExp import topexp

    first = topexp.FirstVertex(occ_edge, True)
    last = topexp.LastVertex(occ_edge, True)
    return bool(first.IsSame(last))


def _solid_min_extent_mm(solid) -> Optional[float]:
    from OCC.Core.Bnd import Bnd_Box
    from OCC.Core.BRepBndLib import brepbndlib

    box = Bnd_Box()
    brepbndlib.Add(solid, box)
    if box.IsVoid():
        return None
    xmin, ymin, zmin, xmax, ymax, zmax = box.Get()
    return min(xmax - xmin, ymax - ymin, zmax - zmin)


def _matching_edge_in_solid(solid, occ_edge):
    from kenforma.export._step.fillet_variable import matching_edge_in_solid

    return matching_edge_in_solid(solid, occ_edge)


def _tangent_contour_count(solid, occ_edge) -> Optional[int]:
    """NbEdges of the fillet contour.

    Returns 0 when the edge is gone from the solid or the builder
    does not hold it (``Contour`` is 0). Returns ``None`` when the
    probe itself failed and the caller should skip. Never calls
    ``NbEdges`` / ``Edge`` / ``SetRadius`` with an index below 1 —
    that read SIGSEGVs in C++ and Python cannot catch it.
    """
    from OCC.Core.BRepFilletAPI import BRepFilletAPI_MakeFillet

    from kenforma.export._step.fillet_variable import fillet_contour_n_edges

    live = _matching_edge_in_solid(solid, occ_edge)
    if live is None:
        return 0
    builder = BRepFilletAPI_MakeFillet(solid)
    try:
        builder.Add(0.1, live)
    except Exception:
        return None
    return fillet_contour_n_edges(builder, live)


def _law_closes(stations) -> bool:
    """True when first and last station values match (constant or periodic)."""
    if not stations:
        return True
    return abs(float(stations[0][1]) - float(stations[-1][1])) <= 1e-12


def _contour_is_closed_loop(solid, occ_edge) -> bool:
    """True when the fillet contour is a loop (no degree-1 vertices)."""
    from OCC.Core.BRepFilletAPI import BRepFilletAPI_MakeFillet
    from OCC.Core.TopExp import topexp

    from kenforma.export._step.fillet_variable import (
        fillet_contour_index, fillet_contour_n_edges,
    )

    live = _matching_edge_in_solid(solid, occ_edge)
    if live is None:
        return False
    builder = BRepFilletAPI_MakeFillet(solid)
    try:
        builder.Add(0.1, live)
    except Exception:
        return False
    ic = fillet_contour_index(builder, live)
    if ic < 1:
        return False
    n = fillet_contour_n_edges(builder, live)
    if n < 2:
        return False
    adj: dict[tuple[float, float, float], list[int]] = {}
    for j in range(1, n + 1):
        e = builder.Edge(ic, j)
        for vertex in (topexp.FirstVertex(e, True), topexp.LastVertex(e, True)):
            adj.setdefault(_vertex_key(vertex), []).append(j)
    return not any(len(idxs) == 1 for idxs in adj.values())


def refuse_live_geometry(part, ident, stations, *,
                         propagate_tangent: bool = False,
                         is_chord_width: bool = False) -> None:
    """Closed edge, consumed edge, tangent chain, oversized radius.

    Runs before ``_auto_name``. Without pythonocc-core, or when the
    live solid cannot be bound, these stay evaluate-time refusals.
    A consumed edge is a ValueError (the edge is gone); never probe
    ``NbEdges(Contour(...))`` when Contour is 0 — that SIGSEGVs.
    """
    if not _occ_available():
        return
    from kenforma.geometry.rounding_select import parse_edge_identifier

    parsed = parse_edge_identifier(ident)
    if parsed is None:
        return
    face_name, index = parsed
    named = part.named_face(face_name)
    edges = named.edges
    if not edges or index < 0 or index >= len(edges):
        return
    occ_edge = edges[index].occ_edge()
    if occ_edge is None:
        return
    if _edge_is_closed(occ_edge):
        if not propagate_tangent:
            raise ValueError(CLOSED_EDGE)
        if not _law_closes(stations):
            raise ValueError(CLOSED_CHAIN)

    try:
        from kenforma.export.step import FeatureEvaluator
        solid, _ = FeatureEvaluator(part).evaluate()
    except Exception:
        return
    if solid is None:
        return

    live = _matching_edge_in_solid(solid, occ_edge) or occ_edge
    if is_chord_width:
        radii_mm = [
            chord_width_to_radius_mm(
                solid, live, float(width_si) * 1000.0, u_norm=float(u))
            for u, width_si in stations
        ]
        max_r_mm = max(radii_mm)
    else:
        max_r_mm = max(float(radius_si) * 1000.0 for _u, radius_si in stations)
    extent = _solid_min_extent_mm(solid)
    if extent is not None and max_r_mm >= extent - 1e-6:
        raise ValueError(RADIUS_TOO_LARGE)

    n_contour = _tangent_contour_count(solid, occ_edge)
    if n_contour == 0:
        raise ValueError(stale_edge_message(ident))
    if not propagate_tangent and n_contour is not None and n_contour > 1:
        raise ValueError(TANGENT_CHAIN)
    if (propagate_tangent and n_contour is not None and n_contour > 1
            and not _law_closes(stations)
            and _contour_is_closed_loop(solid, occ_edge)):
        raise ValueError(CLOSED_CHAIN)


def parse_radii(part, radii) -> list[list[float]]:
    """``[[u, radius_si], ...]`` for a multi-point law.

    Runs before :meth:`Part._auto_name` so a refused call leaves
    the next auto-name unused.
    """
    if not isinstance(radii, (list, tuple)) or len(radii) < 2:
        raise TypeError(NEEDS_RADII)

    stations: list[list[float]] = []
    prev_u = None
    for item in radii:
        if (not isinstance(item, (list, tuple)) or len(item) != 2
                or isinstance(item, str)):
            raise TypeError(NEEDS_RADII)
        raw_u, raw_r = item
        if hasattr(raw_u, 'to') or isinstance(raw_u, (list, tuple, str)):
            raise TypeError(U_RANGE)
        try:
            u = float(raw_u)
        except (TypeError, ValueError):
            raise TypeError(U_RANGE) from None
        if not math.isfinite(u) or u < 0.0 or u > 1.0:
            raise ValueError(U_RANGE)
        if prev_u is not None and u <= prev_u:
            raise ValueError(U_RANGE)
        prev_u = u

        if isinstance(raw_r, (list, tuple)) or not hasattr(raw_r, 'to'):
            raise TypeError(RADIUS_QUANTITY)
        try:
            radius_si = part._to_si_length(
                raw_r, _arg_name='radii', _method=METHOD)
        except TypeError:
            raise TypeError(RADIUS_QUANTITY) from None
        except Exception as exc:
            if type(exc).__name__ == 'DimensionalityError':
                raise TypeError(RADIUS_QUANTITY) from None
            raise
        if radius_si is None or not math.isfinite(radius_si):
            raise ValueError(RADIUS_POSITIVE)
        if radius_si <= 0.0:
            raise ValueError(RADIUS_POSITIVE)
        stations.append([u, float(radius_si)])

    if stations[0][0] != 0.0 or stations[-1][0] != 1.0:
        raise ValueError(U_RANGE)
    return stations


def parse_chord_width(part, chord_width) -> list[list[float]]:
    """Parse ``chord_width`` (single Quantity or ``[(s, qty), ...]``) to SI meters."""
    if hasattr(chord_width, 'to'):
        try:
            w_si = part._to_si_length(
                chord_width, _arg_name='chord_width', _method=METHOD)
        except Exception as exc:
            raise TypeError(CHORD_QUANTITY) from exc
        if w_si is None or not math.isfinite(w_si) or w_si <= 0.0:
            raise ValueError(RADIUS_POSITIVE)
        return [[0.0, float(w_si)], [1.0, float(w_si)]]
    if isinstance(chord_width, (list, tuple)) and len(chord_width) >= 2:
        try:
            return parse_radii(part, chord_width)
        except TypeError:
            raise TypeError(CHORD_QUANTITY) from None
    raise TypeError(CHORD_QUANTITY)


def _occ_fillet_shape(fillet_shape: str):
    """Map string ``fillet_shape`` to ``OCC.Core.ChFi3d.ChFi3d_FilletShape``."""
    from OCC.Core import ChFi3d

    mapping = {
        'rational': ChFi3d.ChFi3d_Rational,
        'quasi_angular': ChFi3d.ChFi3d_QuasiAngular,
        'polynomial': ChFi3d.ChFi3d_Polynomial,
    }
    if fillet_shape not in mapping:
        raise ValueError(FILLET_SHAPE_INVALID)
    return mapping[fillet_shape]


def _edge_arc_length_mm(occ_edge) -> float:
    from OCC.Core.BRepAdaptor import BRepAdaptor_Curve
    from OCC.Core.GCPnts import GCPnts_AbscissaPoint

    return float(GCPnts_AbscissaPoint.Length(BRepAdaptor_Curve(occ_edge)))


def _vertex_key(vertex) -> tuple[float, float, float]:
    from OCC.Core.BRep import BRep_Tool

    pnt = BRep_Tool.Pnt(vertex)
    return (round(pnt.X(), 5), round(pnt.Y(), 5), round(pnt.Z(), 5))


def _xyz_key(xyz) -> tuple[float, float, float]:
    return (round(float(xyz[0]), 5), round(float(xyz[1]), 5),
            round(float(xyz[2]), 5))


def _curve_first_parameter_xyz(occ_edge):
    """3D point at ``BRep_Tool.Curve(e).FirstParameter`` (TShape, not orientation)."""
    from OCC.Core.BRep import BRep_Tool

    try:
        got = BRep_Tool.Curve(occ_edge)
    except Exception:
        return None
    curve, u0 = None, None
    if isinstance(got, (tuple, list)) and len(got) >= 2:
        curve, u0 = got[0], got[1]
    elif got is not None:
        curve = got
        try:
            u0 = curve.FirstParameter()
        except Exception:
            return None
    if curve is None or u0 is None:
        return None
    try:
        pnt = curve.Value(u0)
    except Exception:
        return None
    return (float(pnt.X()), float(pnt.Y()), float(pnt.Z()))


def _edge_dihedral_angle_rad(solid, occ_edge, u_norm: float = 0.5) -> Optional[float]:
    """Compute exterior normal-to-normal angle phi (rad) between the two faces on ``occ_edge``.

    Returns ``None`` when a pcurve or surface normal is missing — chord
    mode must refuse rather than invent a 90-degree angle.
    """
    from OCC.Core.BRep import BRep_Tool
    from OCC.Core.BRepAdaptor import BRepAdaptor_Surface
    from OCC.Core.BRepLProp import BRepLProp_SLProps
    from OCC.Core.TopAbs import TopAbs_EDGE, TopAbs_FACE, TopAbs_REVERSED
    from OCC.Core.TopExp import topexp
    from OCC.Core.TopTools import TopTools_IndexedDataMapOfShapeListOfShape
    from OCC.Core.TopoDS import topods

    ef_map = TopTools_IndexedDataMapOfShapeListOfShape()
    topexp.MapShapesAndAncestors(solid, TopAbs_EDGE, TopAbs_FACE, ef_map)
    idx = ef_map.FindIndex(occ_edge)
    if idx < 1:
        live = _matching_edge_in_solid(solid, occ_edge)
        if live is not None and live is not occ_edge:
            occ_edge = live
            idx = ef_map.FindIndex(occ_edge)
    if idx < 1:
        for i in range(1, ef_map.Size() + 1):
            key = topods.Edge(ef_map.FindKey(i))
            try:
                if occ_edge.IsSame(key):
                    idx = i
                    occ_edge = key
                    break
            except Exception:
                continue
    if idx < 1:
        return None
    face_list = ef_map.FindFromIndex(idx)
    if face_list.Size() < 2:
        return None

    faces = [topods.Face(face_list.First()), topods.Face(face_list.Last())]

    normals = []
    for f in faces:
        c2d, f_u0, f_u1 = BRep_Tool.CurveOnSurface(occ_edge, f)
        if c2d is None:
            return None
        p2d = c2d.Value(f_u0 + u_norm * (f_u1 - f_u0))
        s_ad = BRepAdaptor_Surface(f)
        props = BRepLProp_SLProps(s_ad, p2d.X(), p2d.Y(), 1, 1e-6)
        if not props.IsNormalDefined():
            return None
        n = props.Normal()
        if f.Orientation() == TopAbs_REVERSED:
            n.Reverse()
        normals.append((n.X(), n.Y(), n.Z()))

    if len(normals) < 2:
        return None
    dot = max(-1.0, min(1.0, sum(a * b for a, b in zip(normals[0], normals[1]))))
    phi = math.acos(dot)
    return max(0.05, min(math.pi - 0.05, phi))


def chord_width_to_radius_mm(solid, occ_edge, chord_w_mm: float, u_norm: float = 0.5) -> float:
    """Convert target chord width ``w`` (mm) to fillet radius ``r = w / (2 * sin(phi / 2))``."""
    phi = _edge_dihedral_angle_rad(solid, occ_edge, u_norm=u_norm)
    if phi is None:
        raise ValueError(CHORD_ANGLE)
    return float(chord_w_mm) / (2.0 * math.sin(0.5 * phi))


def _interp_law(stations: list, s: float) -> float:
    """Piecewise-linear interpolation of ``[(s, val), ...]`` at ``s in [0, 1]``."""
    if s <= stations[0][0]:
        return stations[0][1]
    if s >= stations[-1][0]:
        return stations[-1][1]
    for (s0, r0), (s1, r1) in zip(stations, stations[1:]):
        if s0 <= s <= s1:
            if abs(s1 - s0) < 1e-12:
                return r0
            t = (s - s0) / (s1 - s0)
            return r0 + t * (r1 - r0)
    return stations[-1][1]


def _order_contour_edges(contour_edges: list) -> list[tuple[object, bool, float]]:
    """Order a G1 contour into a connected chain.

    Open chains start at the lex-min free endpoint. ``along_param`` is
    True when the chain walks in the same direction as
    ``BRep_Tool.Curve(e)`` FirstParameter → LastParameter (not
    ``FirstVertex(e, True)`` orientation).
    """
    from OCC.Core.TopExp import topexp

    n = len(contour_edges)
    if n == 1:
        return [(contour_edges[0], True, _edge_arc_length_mm(contour_edges[0]))]

    info = []
    adj: dict[tuple[float, float, float], list[int]] = {}
    for idx, e in enumerate(contour_edges):
        v0 = _vertex_key(topexp.FirstVertex(e, True))
        v1 = _vertex_key(topexp.LastVertex(e, True))
        L = _edge_arc_length_mm(e)
        info.append((e, v0, v1, L))
        adj.setdefault(v0, []).append(idx)
        adj.setdefault(v1, []).append(idx)

    # Open chain starts at a degree-1 endpoint (lex-min); closed loop starts at edge 0
    endpoints = sorted(k for k, idxs in adj.items() if len(idxs) == 1)
    if endpoints:
        start_v = endpoints[0]
        cur_idx = adj[start_v][0]
    else:
        cur_idx = 0
        start_v = info[0][1]

    ordered = []
    used = set()
    cur_v = start_v
    while len(ordered) < n:
        e, v0, v1, L = info[cur_idx]
        used.add(cur_idx)
        if cur_v == v0:
            next_v = v1
        else:
            next_v = v0
        first_xyz = _curve_first_parameter_xyz(e)
        along_param = (
            first_xyz is not None and _xyz_key(first_xyz) == cur_v
        )
        ordered.append((e, along_param, L))
        cands = [i for i in adj.get(next_v, []) if i not in used]
        if not cands:
            break
        cur_idx = cands[0]
        cur_v = next_v
    return ordered


def build_chain_or_chord_fillet(
    solid,
    seed_edge,
    stations_mm: list,
    *,
    propagate_tangent: bool = False,
    is_chord_width: bool = False,
    fillet_shape: str = 'rational',
):
    """Build an OCC fillet solid supporting G1 chains, chord-width mode, and fillet shape."""
    from OCC.Core.BRepCheck import BRepCheck_Analyzer
    from OCC.Core.BRepFilletAPI import BRepFilletAPI_MakeFillet
    from OCC.Core.TColgp import TColgp_Array1OfPnt2d
    from OCC.Core.gp import gp_Pnt2d

    from kenforma.export._step.fillet_variable import align_stations_to_first_vertex

    builder = BRepFilletAPI_MakeFillet(solid)
    builder.SetFilletShape(_occ_fillet_shape(fillet_shape))
    builder.Add(0.1, seed_edge)
    ic = int(builder.Contour(seed_edge))
    if ic < 1:
        raise RuntimeError('Seed edge is not in fillet contour')
    n_edges = int(builder.NbEdges(ic))
    contour_edges = [builder.Edge(ic, j) for j in range(1, n_edges + 1)]
    if not propagate_tangent and n_edges > 1:
        raise RuntimeError(TANGENT_CHAIN)

    def _set_radius(j, pts):
        pts = sorted(pts, key=lambda item: item[0])
        arr = TColgp_Array1OfPnt2d(1, len(pts))
        for k, (u_val, r_val) in enumerate(pts, start=1):
            arr.SetValue(k, gp_Pnt2d(float(u_val), float(r_val)))
        builder.SetRadius(arr, ic, j)

    if n_edges == 1:
        # F1a: same lex-min end rule as the legacy path.
        ej = contour_edges[0]
        aligned = align_stations_to_first_vertex(ej, list(stations_mm))
        pts = []
        for u_val, val_mm in aligned:
            r_mm = (
                chord_width_to_radius_mm(solid, ej, val_mm, u_norm=u_val)
                if is_chord_width else val_mm
            )
            pts.append((u_val, r_mm))
        _set_radius(1, pts)
    else:
        ordered = _order_contour_edges(contour_edges)
        total_len = sum(item[2] for item in ordered)
        if total_len <= 1e-9:
            raise RuntimeError('Zero-length fillet contour')

        # Map each OCC edge in contour index order (1..n_edges) to its arc-length span
        edge_spans: dict[int, tuple[float, float, bool]] = {}
        s_acc = 0.0
        for e_ord, along_param, seg_len in ordered:
            s0 = s_acc / total_len
            s_acc += seg_len
            s1 = s_acc / total_len
            for j, ej in enumerate(contour_edges, start=1):
                if ej.IsSame(e_ord):
                    edge_spans[j] = (s0, s1, along_param)
                    break

        for j in range(1, n_edges + 1):
            ej = contour_edges[j - 1]
            s0, s1, along_param = edge_spans.get(j, (0.0, 1.0, True))
            u_samples = sorted({0.0, 0.5, 1.0} | {
                (s - s0) / (s1 - s0)
                for s, _ in stations_mm
                if s0 + 1e-9 < s < s1 - 1e-9 and (s1 - s0) > 1e-9
            })
            pts = []
            for u_chain in u_samples:
                s_glob = s0 + u_chain * (s1 - s0)
                val_mm = _interp_law(stations_mm, s_glob)
                u_edge = u_chain if along_param else (1.0 - u_chain)
                r_mm = (
                    chord_width_to_radius_mm(solid, ej, val_mm, u_norm=u_edge)
                    if is_chord_width else val_mm
                )
                pts.append((u_edge, r_mm))
            _set_radius(j, pts)

    builder.Build()
    if not builder.IsDone():
        raise RuntimeError('BRepFilletAPI_MakeFillet failed to build')
    shape = builder.Shape()
    if shape is None or shape.IsNull() or not BRepCheck_Analyzer(shape).IsValid():
        raise RuntimeError('BRepCheck_Analyzer reported invalid fillet solid')
    return shape


