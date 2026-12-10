"""
kenforma.features.chamfer_vertex
================================
Self-registering plugin for ``Part.chamfer_vertex`` (Monolith Burn-Down Wave 12).

Pure Python — zero OCC, PyQt6, or OpenGL imports at module load time.
"""

from __future__ import annotations

import math
from typing import Optional

from kenforma.features.registry import FeatureSpec, register_feature
from kenforma.geometry.vertex import NamedVertex, parse_vertex_identifier
from kenforma.units import meter


def _quantity_point_si(vertex, *, method: str) -> Optional[tuple]:
    """``(x, y, z)`` in SI metres from a 3-tuple of length Quantities."""
    if isinstance(vertex, str) or not isinstance(vertex, (tuple, list)):
        return None
    if len(vertex) != 3:
        return None
    coords = []
    for index, val in enumerate(vertex):
        if not hasattr(val, 'to'):
            raise TypeError(
                f'{method}(v=...) a coordinate triple requires length '
                f'Quantities, got {type(val).__name__} at index {index}.'
            )
        try:
            coords.append(float(val.to(meter).magnitude))
        except Exception as exc:
            raise TypeError(
                f'{method}(v=...) a coordinate triple requires length '
                f'Quantities, got a Quantity with the wrong dimensionality.'
            ) from exc
    return tuple(coords)


def _parity_vertex_params(part, vertex) -> dict:
    """Store a vertex selector as identifiers or a snap point."""
    if isinstance(vertex, NamedVertex):
        ident = vertex.identifier
        parsed = parse_vertex_identifier(ident)
        if parsed is None:
            raise ValueError(
                f'Not a vertex identifier: {ident!r}. Expected '
                f"'<face>.vertex_<N>', e.g. 'Box.top.vertex_0'."
            )
        face_name, index = parsed
        named = part.named_face(face_name)
        stored = f'{named.identifier}.vertex_{index}'
        return {'vertex': stored, 'selector': stored}
    if isinstance(vertex, str):
        parsed = parse_vertex_identifier(vertex)
        if parsed is None:
            raise ValueError(
                f'Not a vertex identifier: {vertex!r}. Expected '
                f"'<face>.vertex_<N>', e.g. 'Box.top.vertex_0'."
            )
        face_name, index = parsed
        named = part.named_face(face_name)
        stored = f'{named.identifier}.vertex_{index}'
        return {'vertex': stored, 'selector': stored}
    point = _quantity_point_si(vertex, method='Part.chamfer_vertex')
    if point is not None:
        return {
            'vertex_point_si': list(point),
            'selector': 'vertex',
        }
    raise TypeError(
        'Part.chamfer_vertex requires a vertex identifier, a '
        'NamedVertex, or a 3-tuple of length Quantities, got '
        f'{type(vertex).__name__}.'
    )


def chamfer_vertex(self, v, d1, d2, d3, name: str = None):
    """Vertex chamfer with three distances along the three edges.

    SolidWorks vertex chamfer. ``v`` is ``<face>.vertex_<N>``, a
    :class:`~kenforma.geometry.vertex.NamedVertex`, or a 3-tuple
    of length Quantities that snaps to a solid vertex. The three
    distances must be positive and shorter than their incident
    edges. The vertex must be 3-valent with straight edges.
    """
    from kenforma.part import FeatureNode
    from kenforma.part._fillet_parity import NONPOSITIVE_DISTANCES

    distances = []
    for arg, val in (('d1', d1), ('d2', d2), ('d3', d3)):
        si = self._to_si_length(
            val, _arg_name=arg, _method='Part.chamfer_vertex')
        if si is None or not math.isfinite(si) or si <= 0.0:
            raise ValueError(NONPOSITIVE_DISTANCES)
        distances.append(float(si))

    params = {
        'chamfer_kind': 'vertex',
        'distance_si': distances[0],
        'distance2_si': distances[1],
        'distance3_si': distances[2],
        'selector_kind': 'vertex',
        'whole_face': False,
    }
    params.update(_parity_vertex_params(self, v))
    node = FeatureNode(
        name=name or self._auto_name('VertexChamfer'),
        kind='chamfer',
        params=params,
    )
    return self._register_feature(node)


CHAMFER_VERTEX_SPEC = register_feature(FeatureSpec(
    kind='chamfer_vertex',
    part_method='chamfer_vertex',
    part_builder=chamfer_vertex,
    propagate=None,
    occ_eval=None,
    format_spec_shipped=False,
    modifies_faces=True,
))
