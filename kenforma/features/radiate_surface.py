"""
kenforma.features.radiate_surface
=================================
Self-registering plugin for ``kind='radiate_surface'``
(``Part.radiate_surface``).

Creates a parting-line / radiated surface sheet by sweeping the boundary
edges of a face or explicit edge list along a unit pull/draft direction
for a strict Pint length distance. Pure Python at module load time —
zero OCC, PyQt6, or OpenGL imports.
"""

from __future__ import annotations

import math
from typing import Optional

from kenforma.features.registry import FeatureSpec, register_feature


def _normalize_direction(direction) -> tuple[float, float, float]:
    """Normalize a 3-vector or ReferencePlane normal into a unit 3-tuple."""
    plane_enum = getattr(direction, 'plane', None)
    if plane_enum is not None:
        pname = getattr(plane_enum, 'name', str(plane_enum)).upper()
        base_map = {
            'XY': (0.0, 0.0, 1.0),
            'XZ': (0.0, 1.0, 0.0),
            'YZ': (1.0, 0.0, 0.0),
        }
        vec = base_map.get(pname)
        if vec is None:
            raise ValueError(
                f'Part.radiate_surface: unsupported plane direction {direction!r}.'
            )
        if getattr(direction, 'flipped', False):
            vec = (-vec[0], -vec[1], -vec[2])
        return vec

    if isinstance(direction, (str, bytes)) or not hasattr(direction, '__iter__'):
        raise TypeError(
            'Part.radiate_surface: direction must be a 3-tuple of floats or '
            f'a ReferencePlane, got {type(direction).__name__}.'
        )
    coords = list(direction)
    if len(coords) != 3:
        raise ValueError(
            f'Part.radiate_surface: direction must have 3 components, got {len(coords)}.'
        )
    try:
        dx, dy, dz = float(coords[0]), float(coords[1]), float(coords[2])
    except (TypeError, ValueError) as exc:
        raise TypeError(
            'Part.radiate_surface: direction components must be numeric.'
        ) from exc
    if not (math.isfinite(dx) and math.isfinite(dy) and math.isfinite(dz)):
        raise ValueError('Part.radiate_surface: direction components must be finite.')
    norm = math.sqrt(dx * dx + dy * dy + dz * dz)
    if norm <= 1e-12:
        raise ValueError('Part.radiate_surface: direction vector must be non-zero.')
    return (dx / norm, dy / norm, dz / norm)


def _parse_selector(part, face_or_edges, method_name: str) -> tuple[object, str]:
    """Normalize ``face_or_edges`` into ``(selector, selector_kind)``."""
    if isinstance(face_or_edges, str):
        nf = part.named_face(face_or_edges)
        return nf.identifier, 'face'

    ident = getattr(face_or_edges, 'identifier', None)
    if isinstance(ident, str) and ident:
        nf = part.named_face(ident)
        return nf.identifier, 'face'

    if isinstance(face_or_edges, (list, tuple)):
        if not face_or_edges:
            raise ValueError(
                f'{method_name}: edge selector list must be non-empty.'
            )
        edges: list[str] = []
        for item in face_or_edges:
            if isinstance(item, str) and item.strip():
                edges.append(item.strip())
            else:
                e_id = getattr(item, 'identifier', None)
                if isinstance(e_id, str) and e_id:
                    edges.append(e_id)
                else:
                    raise TypeError(
                        f'{method_name}: edge selector entries must be strings '
                        f'or NamedEdge objects, got {type(item).__name__}.'
                    )
        return tuple(edges), 'edges'

    raise TypeError(
        f'{method_name}: face_or_edges must be a NamedFace, face string, or '
        f'sequence of edge identifiers, got {type(face_or_edges).__name__}.'
    )


def radiate_surface(
    self,
    face_or_edges,
    direction,
    distance,
    *,
    name: Optional[str] = None,
):
    """Create a parting-line radiated surface along ``direction``.

    Parameters
    ----------
    face_or_edges : NamedFace, str, or sequence of str
        Planar/boundary face whose outer loop is radiated, or an explicit
        list of edge identifiers (e.g. ``['Block.top.edge_0']``).
    direction : tuple[float, float, float] or ReferencePlane
        Pull/draft direction vector (normalized automatically).
    distance : Quantity
        Positive extrusion/radiation distance as an explicit Pint length
        Quantity (e.g. ``10.0 * mm``). Bare numbers raise ``TypeError``.
    name : str, optional
        Feature name. Auto-generated as ``RadiateSurface1`` if omitted.
    """
    from kenforma.part import FeatureNode

    dist_si = self._to_si_length(
        distance, _method='Part.radiate_surface', _arg_name='distance'
    )
    if dist_si is None or not math.isfinite(float(dist_si)) or float(dist_si) <= 0.0:
        raise ValueError(
            f'Part.radiate_surface: distance must be finite and > 0, got {distance!r}.'
        )

    unit_dir = _normalize_direction(direction)
    selector, selector_kind = _parse_selector(
        self, face_or_edges, 'Part.radiate_surface'
    )

    feature_name = name or self._next_name('RadiateSurface')
    node = FeatureNode(
        name=feature_name,
        kind='radiate_surface',
        params={
            'selector': selector,
            'selector_kind': selector_kind,
            'direction': unit_dir,
            'distance_si': float(dist_si),
        },
    )
    return self._register_feature(node)


def propagate_radiate_surface(reg, node, part) -> None:
    """Radiate surface is non-destructive and registers ``<stem>.sheet``."""
    from kenforma.geometry._propagation import _add, _stem

    _add(reg, f'{_stem(node)}.sheet', node.name)


def _collect_edges_for_selector(evaluator, current_solid, node, params, op_name: str):
    """Resolve ``selector`` + ``selector_kind`` into ``(wires_or_edges, is_wire)``."""
    from OCC.Core.BRepTools import breptools
    from OCC.Core.TopAbs import TopAbs_EDGE
    from OCC.Core.TopExp import TopExp_Explorer
    from OCC.Core.TopoDS import topods

    from kenforma.export._step.errors import FeatureBuildError

    feat_name = getattr(node, 'name', op_name)
    registry = getattr(evaluator._part, '_face_registry', None)
    selector = params.get('selector')
    selector_kind = params.get('selector_kind', 'face')

    if selector_kind == 'face':
        named = registry.find(selector) if registry is not None else None
        if named is None:
            raise FeatureBuildError(
                f"'{feat_name}': face {selector!r} was not found on this part."
            )
        occ_faces = evaluator._matched_faces_on(current_solid, named, node, op_name)
        if not occ_faces:
            raise FeatureBuildError(
                f"'{feat_name}': could not bind face {selector!r} on the solid."
            )
        return [breptools.OuterWire(occ_faces[0])], True

    edges = []
    for edge_id in selector or ():
        if '.edge_' not in edge_id:
            raise FeatureBuildError(
                f"'{feat_name}': invalid edge identifier {edge_id!r}."
            )
        face_id, idx_str = edge_id.rsplit('.edge_', 1)
        idx = int(idx_str)
        named = registry.find(face_id) if registry is not None else None
        if named is None:
            raise FeatureBuildError(
                f"'{feat_name}': parent face {face_id!r} for {edge_id!r} not found."
            )
        occ_faces = evaluator._matched_faces_on(current_solid, named, node, op_name)
        if not occ_faces:
            raise FeatureBuildError(
                f"'{feat_name}': could not bind parent face {face_id!r}."
            )
        wire = breptools.OuterWire(occ_faces[0])
        wire_edges = []
        exp = TopExp_Explorer(wire, TopAbs_EDGE)
        while exp.More():
            wire_edges.append(topods.Edge(exp.Current()))
            exp.Next()
        if idx < 0 or idx >= len(wire_edges):
            raise FeatureBuildError(
                f"'{feat_name}': edge index {idx} out of range for {face_id!r}."
            )
        edges.append(wire_edges[idx])
    if not edges:
        raise FeatureBuildError(f"'{feat_name}': no edges resolved for {op_name}.")
    return edges, False


def eval_radiate_surface(evaluator, node, params, current_solid):
    """FeatureSpec ``occ_eval`` entry point for ``kind='radiate_surface'``."""
    from OCC.Core.BRep import BRep_Builder
    from OCC.Core.BRepCheck import BRepCheck_Analyzer
    from OCC.Core.BRepGProp import brepgprop
    from OCC.Core.BRepPrimAPI import BRepPrimAPI_MakePrism
    from OCC.Core.GProp import GProp_GProps
    from OCC.Core.TopoDS import TopoDS_Compound
    from OCC.Core.gp import gp_Vec

    from kenforma.export._step.errors import FeatureBuildError

    feat_name = getattr(node, 'name', 'radiate_surface')
    if current_solid is None:
        raise FeatureBuildError(
            f"'{feat_name}': radiate_surface requires an existing solid body."
        )

    dist_mm = float(params.get('distance_si', 0.0)) * 1000.0
    dx, dy, dz = params.get('direction', (0.0, 0.0, 1.0))
    if dist_mm <= 0.0:
        raise FeatureBuildError(
            f"'{feat_name}': radiate_surface distance must be positive."
        )

    shapes_to_sweep, is_wire = _collect_edges_for_selector(
        evaluator, current_solid, node, params, 'radiate_surface'
    )
    sweep_vec = gp_Vec(dx * dist_mm, dy * dist_mm, dz * dist_mm)

    if is_wire and len(shapes_to_sweep) == 1:
        prism = BRepPrimAPI_MakePrism(shapes_to_sweep[0], sweep_vec)
        prism.Build()
        if not prism.IsDone():
            raise FeatureBuildError(
                f"'{feat_name}': radiate_surface prism failed."
            )
        sheet = prism.Shape()
    else:
        comp = TopoDS_Compound()
        builder = BRep_Builder()
        builder.MakeCompound(comp)
        for edge in shapes_to_sweep:
            prism = BRepPrimAPI_MakePrism(edge, sweep_vec)
            prism.Build()
            if not prism.IsDone():
                raise FeatureBuildError(
                    f"'{feat_name}': radiate_surface prism failed on edge."
                )
            builder.Add(comp, prism.Shape())
        sheet = comp

    if not BRepCheck_Analyzer(sheet).IsValid():
        raise FeatureBuildError(
            f"'{feat_name}': radiated surface failed BRepCheck_Analyzer."
        )

    sprops = GProp_GProps()
    brepgprop.SurfaceProperties(sheet, sprops)
    params['_radiate_area_m2'] = float(sprops.Mass()) * 1e-6

    if hasattr(evaluator, '_surface_bodies') and isinstance(
        evaluator._surface_bodies, dict
    ):
        evaluator._surface_bodies[node.name] = sheet
    return current_solid


RADIATE_SURFACE_SPEC = register_feature(
    FeatureSpec(
        kind='radiate_surface',
        part_method='radiate_surface',
        part_builder=radiate_surface,
        propagate=propagate_radiate_surface,
        occ_eval='kenforma.features.radiate_surface:eval_radiate_surface',
        format_spec_shipped=True,
        is_body_op=False,
    )
)
