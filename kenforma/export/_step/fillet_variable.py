"""OCC builder for ``fillet_variable``.

``BRepFilletAPI_MakeFillet.Add(TColgp_Array1OfPnt2d, E)`` is the
measured multi-station law (``(u, r_mm)``). ``Law_Linear`` does not
build on pythonocc-core 7.9 / 8.0.1.
"""

from __future__ import annotations

from kenforma.export._step.errors import FeatureBuildError
from kenforma.export._step.fillet_chamfer import (
    _two_radius_edge_is_closed,
    _two_radius_start_text,
)


def _start_text(edge) -> str:
    if edge is None:
        return ''
    return f' Start of the law is {_two_radius_start_text(edge)} mm.'


def _law_of(selector) -> str:
    return f'a multi-point radius law on {selector!r}'


def one_edge_sentence(name, selector, edge=None) -> str:
    return (
        f"'{name}': Part.fillet_variable cannot apply {_law_of(selector)}: "
        f"a multi-point law applies to one named edge."
        f"{_start_text(edge)}"
    )


def closed_sentence(name, selector, edge) -> str:
    return (
        f"'{name}': Part.fillet_variable cannot apply {_law_of(selector)}: "
        f"the edge is closed, OpenCASCADE's BRepFilletAPI_MakeFillet "
        f"silently builds a constant-radius torus at the first radius, "
        f"and the start-to-end rule is undefined when the first vertex "
        f"is the last vertex.{_start_text(edge)}"
    )


def tangent_sentence(name, selector, edge) -> str:
    return (
        f"'{name}': Part.fillet_variable cannot apply {_law_of(selector)}: "
        f"the edge is part of a tangent-continuous chain, and "
        f"OpenCASCADE's BRepFilletAPI_MakeFillet spreads the law, and "
        f"invented radii, over every tangent neighbour."
        f"{_start_text(edge)}"
    )


def build_fail_sentence(name, selector, edge, detail) -> str:
    return (
        f"'{name}': OpenCASCADE could not build the multi-point fillet "
        f"on {selector!r} — {detail}. The usual cause is a station "
        f"radius larger than an adjacent face allows."
        f"{_start_text(edge)}"
    )


def stale_sentence(name, selector, edge=None) -> str:
    # No `_start_text`: that point sits on the fillet remnant.
    from kenforma.part._fillet_variable import stale_edge_message

    _ = edge
    return f"'{name}': {stale_edge_message(selector)}"


def fillet_contour_index(builder, edge) -> int:
    """1-based BRepFilletAPI contour index, or 0 if the edge is gone.

    ``Contour`` returns 0 for an edge the builder does not hold.
    ``NbEdges(0)``, ``Edge(0, i)``, and ``SetRadius`` by that index
    then read out of range in C++ and SIGSEGV; Python cannot catch
    that. Never call those with an index below 1.
    """
    try:
        contour = int(builder.Contour(edge))
    except Exception:
        return 0
    return contour if contour >= 1 else 0


def fillet_contour_n_edges(builder, edge) -> int:
    """``NbEdges`` of the contour that holds ``edge``, or 0 if none."""
    contour = fillet_contour_index(builder, edge)
    if contour < 1:
        return 0
    try:
        n = int(builder.NbEdges(contour))
    except Exception:
        return 0
    return n if n >= 0 else 0


def fillet_contour_edge(builder, edge, index: int):
    """``Edge(ic, i)`` on the contour that holds ``edge``, or ``None``.

    Both ``ic`` and ``i`` are 1-based. This never calls ``Edge`` with
    an index below 1.
    """
    contour = fillet_contour_index(builder, edge)
    if contour < 1 or index < 1:
        return None
    n = fillet_contour_n_edges(builder, edge)
    if index > n:
        return None
    try:
        return builder.Edge(contour, index)
    except Exception:
        return None


def brepcheck_sentence(name, selector, edge) -> str:
    return (
        f"'{name}': OpenCASCADE built an invalid solid for the "
        f"multi-point fillet on {selector!r} (BRepCheck_Analyzer "
        f"reports it invalid), so it is not exported."
        f"{_start_text(edge)}"
    )


def stations_mm(params) -> list[tuple[float, float]]:
    """``(u, r_mm)`` from stored ``radii`` ``(u, radius_si)`` pairs.

    A malformed item raises rather than being dropped. Silent skip
    would shorten the law and still build.
    """
    raw = (params or {}).get('radii') or ()
    out = []
    for item in raw:
        if not isinstance(item, (list, tuple)) or len(item) < 2:
            raise FeatureBuildError(
                "Part.fillet_variable each radii station must be "
                f"(u, radius_si), not {item!r}."
            )
        try:
            u = float(item[0])
            radius_si = float(item[1])
        except (TypeError, ValueError) as exc:
            raise FeatureBuildError(
                "Part.fillet_variable each radii station must be "
                f"(u, radius_si), not {item!r}."
            ) from exc
        out.append((u, radius_si * 1000.0))
    return out


def _first_vertex_key(edge):
    from OCC.Core.TopExp import topexp

    from kenforma.export._step.occ_util import _vertex_xyz
    from kenforma.geometry.face import EDGE_KEY_PLACES

    point = _vertex_xyz(topexp.FirstVertex(edge, True))
    return (
        round(point[0], EDGE_KEY_PLACES),
        round(point[1], EDGE_KEY_PLACES),
        round(point[2], EDGE_KEY_PLACES),
    )


def matching_edge_in_solid(solid, occ_edge):
    """A solid-owned partner of ``occ_edge``.

    ``IsEqual`` (TShape + orientation) returns the incoming edge so
    the evaluator's copy is unchanged. A ``Reversed()`` wrapper is
    only ``IsPartner``; ``Add`` uses the solid occurrence, so that
    copy is returned and align runs on it. A cached-compound edge
    falls back to ``edge_sort_key`` plus ``FirstVertex(edge, True)``.
    """
    from OCC.Core.TopAbs import TopAbs_EDGE
    from OCC.Core.TopExp import TopExp_Explorer
    from OCC.Core.TopoDS import topods

    from kenforma.geometry.face import edge_sort_key

    wanted = _first_vertex_key(occ_edge)
    target = edge_sort_key(occ_edge)
    partner = None
    keyed = None
    walk = TopExp_Explorer(solid, TopAbs_EDGE)
    while walk.More():
        candidate = topods.Edge(walk.Current())
        # Orientation-sensitive: the evaluator's edge must win.
        if occ_edge.IsEqual(candidate):
            return occ_edge
        if partner is None:
            try:
                if occ_edge.IsPartner(candidate):
                    partner = candidate
            except Exception:
                pass
        if keyed is None:
            try:
                if edge_sort_key(candidate) == target:
                    keyed = candidate
            except Exception:
                pass
        walk.Next()
    if partner is not None:
        # A Reversed() wrapper is a partner. Add uses the solid
        # occurrence, so align to that copy — not the wrapper —
        # or the law flips while the spine does not.
        return partner
    if keyed is None:
        return None
    if _first_vertex_key(keyed) == wanted:
        return keyed
    reversed_keyed = keyed.Reversed()
    if _first_vertex_key(reversed_keyed) == wanted:
        return reversed_keyed
    return keyed


def align_stations_to_first_vertex(edge, stations):
    """Map lex-min ``u=0`` onto oriented ``TopExp.FirstVertex(edge, True)``.

    Authoring ``u=0`` is the lex-min endpoint (x, then y, then z).
    OCC ``Add`` runs the ChFi spine from the oriented first vertex of
    the edge as it exists in the solid. Reverse the stations when that
    vertex is the lex-max end. ``CumOri=True`` is required: default
    ``FirstVertex`` ignores TopoDS orientation. A ``Reversed()``
    wrapper is rematched onto the solid copy before this runs, so
    both orientations produce the same physical law.
    """
    from OCC.Core.TopExp import topexp

    from kenforma.export._step.occ_util import _vertex_xyz
    from kenforma.geometry.face import EDGE_KEY_PLACES, edge_sort_key

    if not stations:
        return stations
    lex_min = edge_sort_key(edge)[0]
    first = _vertex_xyz(topexp.FirstVertex(edge, True))
    first_xyz = (
        round(first[0], EDGE_KEY_PLACES),
        round(first[1], EDGE_KEY_PLACES),
        round(first[2], EDGE_KEY_PLACES),
    )
    if first_xyz == lex_min:
        return list(stations)
    return [(1.0 - u, r) for u, r in reversed(stations)]


def _pick_selector_edge(occ_faces, selector):
    """The named-face ``edge_<N>`` as ``FeatureEvaluator`` numbers it."""
    from OCC.Core.TopAbs import TopAbs_EDGE
    from OCC.Core.TopExp import TopExp_Explorer
    from OCC.Core.TopoDS import topods
    from OCC.Core.TopTools import TopTools_IndexedMapOfShape

    from kenforma.geometry.face import edge_sort_key
    from kenforma.geometry.rounding_select import parse_edge_identifier

    parsed = parse_edge_identifier(selector)
    if parsed is None or not occ_faces:
        return None
    _face, index = parsed
    unique = TopTools_IndexedMapOfShape()
    for occ_face in occ_faces:
        explorer = TopExp_Explorer(occ_face, TopAbs_EDGE)
        while explorer.More():
            unique.Add(explorer.Current())
            explorer.Next()
    raw = [topods.Edge(unique.FindKey(i))
           for i in range(1, unique.Size() + 1)]
    try:
        ordered = sorted(raw, key=edge_sort_key)
    except Exception:
        ordered = list(raw)
    if index < 0 or index >= len(ordered):
        return None
    return ordered[index]


def _radius_array(stations):
    from OCC.Core.TColgp import TColgp_Array1OfPnt2d
    from OCC.Core.gp import gp_Pnt2d

    arr = TColgp_Array1OfPnt2d(1, len(stations))
    for index, (u, r_mm) in enumerate(stations, start=1):
        arr.SetValue(index, gp_Pnt2d(float(u), float(r_mm)))
    return arr


def build_variable_radius_fillet(node, selector, solid, edges, params,
                                 occ_faces=None):
    """Build one multi-point rail (or G1 tangent chain / chord-width), or raise ``FeatureBuildError``."""
    from OCC.Core.BRepCheck import BRepCheck_Analyzer
    from OCC.Core.BRepFilletAPI import BRepFilletAPI_MakeFillet

    name = node.name
    stations = stations_mm(params)
    if len(edges) != 1 or len(stations) < 2:
        edge = edges[0] if edges else None
        raise FeatureBuildError(one_edge_sentence(name, selector, edge))
    edge = _pick_selector_edge(occ_faces, selector)
    if edge is None:
        edge = matching_edge_in_solid(solid, edges[0]) or edges[0]

    propagate_tangent = bool((params or {}).get('propagate_tangent', False))
    is_chord_width = bool((params or {}).get('is_chord_width', False))
    fillet_shape = (params or {}).get('fillet_shape', 'rational')

    if not propagate_tangent and _two_radius_edge_is_closed(edge):
        raise FeatureBuildError(closed_sentence(name, selector, edge))

    use_new_path = (
        propagate_tangent or is_chord_width or fillet_shape != 'rational'
    )
    if use_new_path:
        from kenforma.part._fillet_variable import (
            TANGENT_CHAIN, _law_closes, build_chain_or_chord_fillet,
        )

        probe = BRepFilletAPI_MakeFillet(solid)
        try:
            probe.Add(0.1, edge)
        except Exception as exc:
            raise FeatureBuildError(
                build_fail_sentence(
                    name, selector, edge, f'{type(exc).__name__}: {exc}')
            ) from exc
        n_contour = fillet_contour_n_edges(probe, edge)
        if n_contour < 1:
            raise FeatureBuildError(stale_sentence(name, selector))
        if n_contour > 1 and not propagate_tangent:
            raise FeatureBuildError(tangent_sentence(name, selector, edge))
        if (not _law_closes(stations)
                and bool(probe.Closed(int(probe.Contour(edge))))):
            # Closed contour + open-ended law (first != last). OCC would
            # build a constant torus at the first radius; a closing law
            # (first == last, mid stations free) is allowed, matching
            # CLOSED_CHAIN authoring.
            raise FeatureBuildError(closed_sentence(name, selector, edge))

        try:
            return build_chain_or_chord_fillet(
                solid,
                edge,
                stations,
                propagate_tangent=propagate_tangent,
                is_chord_width=is_chord_width,
                fillet_shape=fillet_shape,
            )
        except FeatureBuildError:
            raise
        except RuntimeError as exc:
            text = str(exc)
            if text == TANGENT_CHAIN:
                raise FeatureBuildError(
                    tangent_sentence(name, selector, edge)
                ) from exc
            if text == 'BRepCheck_Analyzer reported invalid fillet solid':
                raise FeatureBuildError(
                    brepcheck_sentence(name, selector, edge)) from exc
            if 'Seed edge is not in fillet contour' in text:
                raise FeatureBuildError(stale_sentence(name, selector)) from exc
            raise FeatureBuildError(
                build_fail_sentence(
                    name, selector, edge, f'{type(exc).__name__}: {exc}')
            ) from exc
        except Exception as exc:
            raise FeatureBuildError(
                build_fail_sentence(
                    name, selector, edge, f'{type(exc).__name__}: {exc}')
            ) from exc

    aligned = align_stations_to_first_vertex(edge, stations)
    builder = BRepFilletAPI_MakeFillet(solid)
    try:
        builder.Add(_radius_array(aligned), edge)
    except FeatureBuildError:
        raise
    except Exception as exc:
        raise FeatureBuildError(
            build_fail_sentence(
                name, selector, edge, f'{type(exc).__name__}: {exc}')
        ) from exc

    n_contour = fillet_contour_n_edges(builder, edge)
    if n_contour < 1:
        raise FeatureBuildError(stale_sentence(name, selector))
    if n_contour > 1:
        raise FeatureBuildError(tangent_sentence(name, selector, edge))

    try:
        builder.Build()
    except Exception as exc:
        raise FeatureBuildError(
            build_fail_sentence(
                name, selector, edge, f'{type(exc).__name__}: {exc}')
        ) from exc

    if not builder.IsDone():
        raise FeatureBuildError(
            build_fail_sentence(
                name, selector, edge,
                'it reports no reason beyond failure'))

    shape = builder.Shape()
    if shape is None or shape.IsNull():
        raise FeatureBuildError(
            build_fail_sentence(
                name, selector, edge,
                'it reports no reason beyond failure'))
    try:
        valid = bool(BRepCheck_Analyzer(shape).IsValid())
    except Exception as exc:
        raise FeatureBuildError(
            build_fail_sentence(
                name, selector, edge, f'{type(exc).__name__}: {exc}')
        ) from exc
    if not valid:
        raise FeatureBuildError(brepcheck_sentence(name, selector, edge))
    return shape
