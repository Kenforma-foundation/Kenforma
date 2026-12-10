"""
kenforma.features.surface_fill
==============================
Self-registering plugin for ``kind='filled_surface'``
(``Part.filled_surface``).

Builds an N-sided surface fill patch via OCCT ``BRepOffsetAPI_MakeFilling``
(supporting ``G0`` and ``G1`` boundary continuity plus optional internal
guide/constraint points).

Pure Python at module load time — zero OCC, PyQt6, or OpenGL imports.
``eval_filled_surface`` lazily imports ``OCC.Core`` only when the STEP/B-Rep
evaluator runs.

Note: ``Part.surface_fill`` already exists on ``Part`` as a legacy
``@staticmethod`` operating on raw OCC shapes in millimetres. Naming this
feature-tree plugin ``filled_surface`` matches SolidWorks's "Filled Surface"
command and keeps the legacy static helper untouched.
"""

from __future__ import annotations

import math
from typing import Optional

from kenforma.features.registry import FeatureSpec, register_feature

_VALID_CONTINUITIES = {'G0': 'G0', 'C0': 'G0', 'G1': 'G1'}


def _parse_point_3d(part, pt, arg_name: str) -> tuple[float, float, float]:
    if not isinstance(pt, (tuple, list)) or len(pt) != 3:
        raise TypeError(
            f'Part.filled_surface: each {arg_name} must be a 3-tuple of '
            f'length Quantities, got {type(pt).__name__}.'
        )
    coords = []
    for c in pt:
        val = float(part._to_si_length(
            c, _method='Part.filled_surface', _arg_name=arg_name
        ))
        if not math.isfinite(val):
            raise ValueError(
                f'Part.filled_surface: {arg_name} coordinate must be finite.'
            )
        coords.append(val)
    return (coords[0], coords[1], coords[2])


def filled_surface(
    self,
    boundary,
    *,
    continuity: str = 'G0',
    guide_points: list[tuple] | None = None,
    name: Optional[str] = None,
):
    """Add an N-sided filled surface patch to the feature tree.

    Parameters
    ----------
    boundary : Sketch, callable, NamedFace, str, or list[tuple[Quantity, ...]]
        Boundary loop for the fill patch:
        - A closed 2-D ``Sketch`` (or ``@part.sketch`` function / name)
        - An active ``NamedFace`` (or face identifier string like ``'Box.top'``)
        - A closed sequence of ``>= 3`` explicit 3-D points
          ``[(x, y, z), ...]`` with Pint length Quantities
    continuity : {'G0', 'G1'}, default 'G0'
        Boundary continuity order (``'G0'`` positional or ``'G1'`` tangent
        when constrained to a support face).
    guide_points : list[tuple[Quantity, Quantity, Quantity]], optional
        Internal 3-D point constraints the surface must pass through.
    name : str, optional
        Feature name. Auto-generated as ``FilledSurface1`` if omitted.
    """
    from kenforma.part import FeatureNode

    if not isinstance(continuity, str) or continuity.upper() not in _VALID_CONTINUITIES:
        raise ValueError(
            f"Part.filled_surface: continuity must be 'G0' or 'G1', "
            f"got {continuity!r}."
        )
    cont_norm = _VALID_CONTINUITIES[continuity.upper()]

    guides_si: list[tuple[float, float, float]] = []
    if guide_points is not None:
        if not isinstance(guide_points, (list, tuple)):
            raise TypeError(
                'Part.filled_surface: guide_points must be a list of 3-tuples.'
            )
        for pt in guide_points:
            guides_si.append(_parse_point_3d(self, pt, 'guide_points'))

    params: dict = {
        'continuity': cont_norm,
        'guide_points_si': guides_si,
    }

    # Resolve boundary form: 3-D point list, NamedFace/face id, or Sketch.
    if isinstance(boundary, (list, tuple)):
        if len(boundary) < 3:
            raise ValueError(
                'Part.filled_surface: 3-D point boundary needs at least 3 points.'
            )
        params['boundary_kind'] = 'points3d'
        params['boundary_points_si'] = [
            _parse_point_3d(self, pt, 'boundary') for pt in boundary
        ]
    elif hasattr(boundary, 'identifier') and isinstance(boundary.identifier, str):
        nf = self.named_face(boundary.identifier)
        params['boundary_kind'] = 'face'
        params['face'] = nf.identifier
    elif isinstance(boundary, str) and '.' in boundary:
        nf = self.named_face(boundary)
        params['boundary_kind'] = 'face'
        params['face'] = nf.identifier
    else:
        sk = self._require_profile(
            self._resolve_sketch(boundary),
            _method='Part.filled_surface',
            _arg_name='boundary',
        )
        params['boundary_kind'] = 'sketch'
        params['sketch'] = sk.name if sk is not None else str(boundary)

    feature_name = name or self._next_name('FilledSurface')
    node = FeatureNode(
        name=feature_name,
        kind='filled_surface',
        params=params,
    )
    return self._register_feature(node)


def propagate_filled_surface(reg, node, part) -> None:
    """A filled surface names ``<stem>.surface``."""
    from kenforma.geometry._propagation import _add, _stem

    _add(reg, f'{_stem(node)}.surface', node.name)


def eval_filled_surface(evaluator, node, params, current_solid):
    """FeatureSpec ``occ_eval`` entry point for ``kind='filled_surface'``."""
    from OCC.Core.BRepBuilderAPI import BRepBuilderAPI_MakeEdge
    from OCC.Core.BRepCheck import BRepCheck_Analyzer
    from OCC.Core.BRepOffsetAPI import BRepOffsetAPI_MakeFilling
    from OCC.Core.BRepTools import breptools
    from OCC.Core.GeomAbs import GeomAbs_C0, GeomAbs_G1
    from OCC.Core.TopAbs import TopAbs_EDGE
    from OCC.Core.TopExp import TopExp_Explorer
    from OCC.Core.TopoDS import topods
    from OCC.Core.gp import gp_Pnt

    from kenforma.export._step.errors import FeatureBuildError
    from kenforma.export._step.surfaces import _store_surface

    feat_name = getattr(node, 'name', 'filled_surface')
    bkind = str(params.get('boundary_kind') or 'sketch')
    continuity = str(params.get('continuity') or 'G0').upper()
    guides_si = params.get('guide_points_si') or []

    edges = []
    support_face = None

    if bkind == 'points3d':
        pts_si = params.get('boundary_points_si') or []
        if len(pts_si) < 3:
            raise FeatureBuildError(
                f"'{feat_name}': filled_surface needs at least 3 boundary points."
            )
        gp_pts = [
            gp_Pnt(float(x) * 1000.0, float(y) * 1000.0, float(z) * 1000.0)
            for x, y, z in pts_si
        ]
        n = len(gp_pts)
        for i in range(n):
            p_a = gp_pts[i]
            p_b = gp_pts[(i + 1) % n]
            edge_builder = BRepBuilderAPI_MakeEdge(p_a, p_b)
            if not edge_builder.IsDone():
                raise FeatureBuildError(
                    f"'{feat_name}': degenerate boundary edge between points {i} and {(i + 1) % n}."
                )
            edges.append(edge_builder.Edge())
    elif bkind == 'face':
        if current_solid is None:
            raise FeatureBuildError(
                f"'{feat_name}': face-bounded filled_surface requires an existing solid."
            )
        selector = params.get('face')
        named = evaluator._part.named_face(selector)
        occ_faces = evaluator._matched_faces_on(
            current_solid, named, node, 'filled_surface'
        )
        if not occ_faces:
            raise FeatureBuildError(
                f"'{feat_name}': could not bind boundary face {selector!r}."
            )
        support_face = occ_faces[0]
        wire = breptools.OuterWire(support_face)
        exp = TopExp_Explorer(wire, TopAbs_EDGE)
        while exp.More():
            edges.append(topods.Edge(exp.Current()))
            exp.Next()
    else:
        sk, plane_obj = evaluator._resolve_sketch(params)
        if sk is None:
            raise FeatureBuildError(
                f"'{feat_name}': sketch {params.get('sketch')!r} was not found."
            )
        ref_face = evaluator._sketch_to_face(sk, plane_obj, node)
        wire = breptools.OuterWire(ref_face)
        exp = TopExp_Explorer(wire, TopAbs_EDGE)
        while exp.More():
            edges.append(topods.Edge(exp.Current()))
            exp.Next()

    if not edges:
        raise FeatureBuildError(
            f"'{feat_name}': boundary produced no edges for filled_surface."
        )

    fill = BRepOffsetAPI_MakeFilling()
    order = GeomAbs_G1 if (continuity == 'G1' and support_face is not None) else GeomAbs_C0
    for edge in edges:
        if order == GeomAbs_G1 and support_face is not None:
            fill.Add(edge, support_face, GeomAbs_G1)
        else:
            fill.Add(edge, GeomAbs_C0)

    for x, y, z in guides_si:
        fill.Add(gp_Pnt(float(x) * 1000.0, float(y) * 1000.0, float(z) * 1000.0))

    fill.Build()
    if not fill.IsDone():
        raise FeatureBuildError(
            f"'{feat_name}': BRepOffsetAPI_MakeFilling failed to build patch."
        )
    shape = fill.Shape()
    if shape.IsNull() or not BRepCheck_Analyzer(shape).IsValid():
        raise FeatureBuildError(
            f"'{feat_name}': filled_surface produced an invalid surface."
        )

    _store_surface(evaluator, node.name, shape, node)
    evaluator._cache_seed_shape(node.name, shape, additive=False, node=node)
    return current_solid


FILLED_SURFACE_SPEC = register_feature(FeatureSpec(
    kind='filled_surface',
    part_method='filled_surface',
    part_builder=filled_surface,
    propagate=propagate_filled_surface,
    occ_eval='kenforma.features.surface_fill:eval_filled_surface',
    format_spec_shipped=True,
))
