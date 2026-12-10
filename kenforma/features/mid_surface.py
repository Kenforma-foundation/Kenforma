"""
kenforma.features.mid_surface
=============================
Self-registering plugin for ``kind='mid_surface'`` (``Part.mid_surface``).

Extracts a thin-wall mid-surface sheet between two opposing named faces
(for FEM shell meshing and thin-wall surfacing). Pure Python at module
load time — zero OCC, PyQt6, or OpenGL imports. ``eval_mid_surface``
lazily imports ``OCC.Core`` only during STEP/B-Rep evaluation.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Optional

from kenforma.features.registry import FeatureSpec, register_feature


@dataclass(frozen=True)
class MidSurfaceMetrics:
    """Evaluated mid-surface summary in SI units."""

    wall_thickness_m: float
    area_m2: float
    centroid_m: tuple[float, float, float]


def _resolve_face_id(part, face, arg_name: str) -> str:
    if isinstance(face, str):
        if not face.strip():
            raise ValueError(
                f'Part.mid_surface: {arg_name} must be a non-empty face identifier.'
            )
        return part.named_face(face).identifier
    ident = getattr(face, 'identifier', None)
    if not isinstance(ident, str) or not ident:
        raise TypeError(
            f'Part.mid_surface: {arg_name} must be a NamedFace or face '
            f'identifier string, got {type(face).__name__}.'
        )
    return part.named_face(ident).identifier


def mid_surface(
    self,
    face_a,
    face_b,
    *,
    name: Optional[str] = None,
):
    """Extract a mid-surface sheet between two opposing named faces.

    Parameters
    ----------
    face_a, face_b : NamedFace or str
        Opposing active faces on the thin-walled solid (for example,
        ``'Plate.top'`` and ``'Plate.bottom'``).
    name : str, optional
        Feature name. Auto-generated as ``MidSurface1`` if omitted.
    """
    from kenforma.part import FeatureNode

    id_a = _resolve_face_id(self, face_a, 'face_a')
    id_b = _resolve_face_id(self, face_b, 'face_b')
    if id_a == id_b:
        raise ValueError(
            f'Part.mid_surface: face_a and face_b must be distinct faces '
            f'(both resolved to {id_a!r}).'
        )

    feature_name = name or self._next_name('MidSurface')
    node = FeatureNode(
        name=feature_name,
        kind='mid_surface',
        params={
            'face_a': id_a,
            'face_b': id_b,
        },
    )
    return self._register_feature(node)


def propagate_mid_surface(reg, node, part) -> None:
    """Mid-surface extraction is non-destructive and adds ``<stem>.sheet``."""
    from kenforma.geometry._propagation import _add, _stem

    _add(reg, f'{_stem(node)}.sheet', node.name)


def _face_plane_info(occ_face):
    """Return ``(is_planar, normal_xyz, centroid_xyz, area_mm2)`` in mm."""
    from OCC.Core.BRepAdaptor import BRepAdaptor_Surface
    from OCC.Core.BRepGProp import brepgprop
    from OCC.Core.GeomAbs import GeomAbs_Plane
    from OCC.Core.GProp import GProp_GProps
    from OCC.Core.TopAbs import TopAbs_REVERSED

    props = GProp_GProps()
    brepgprop.SurfaceProperties(occ_face, props)
    area_mm2 = float(props.Mass())
    c = props.CentreOfMass()
    centroid = (float(c.X()), float(c.Y()), float(c.Z()))

    surf = BRepAdaptor_Surface(occ_face)
    if surf.GetType() != GeomAbs_Plane:
        return False, None, centroid, area_mm2

    ndir = surf.Plane().Axis().Direction()
    if occ_face.Orientation() == TopAbs_REVERSED:
        ndir = ndir.Reversed()
    normal = (float(ndir.X()), float(ndir.Y()), float(ndir.Z()))
    return True, normal, centroid, area_mm2


def eval_mid_surface(evaluator, node, params, current_solid):
    """FeatureSpec ``occ_eval`` entry point for ``kind='mid_surface'``."""
    from OCC.Core.BRepBuilderAPI import (
        BRepBuilderAPI_MakeFace,
        BRepBuilderAPI_Transform,
    )
    from OCC.Core.BRepCheck import BRepCheck_Analyzer
    from OCC.Core.BRepGProp import brepgprop
    from OCC.Core.BRepOffset import BRepOffset_MakeOffset, BRepOffset_Skin
    from OCC.Core.BRepTools import breptools
    from OCC.Core.GeomAbs import GeomAbs_Intersection
    from OCC.Core.GProp import GProp_GProps
    from OCC.Core.gp import gp_Dir, gp_Pln, gp_Pnt, gp_Trsf, gp_Vec

    from kenforma.export._step.errors import FeatureBuildError

    feat_name = getattr(node, 'name', 'mid_surface')
    if current_solid is None:
        raise FeatureBuildError(
            f"'{feat_name}': mid_surface requires an existing solid body."
        )

    sel_a = params.get('face_a')
    sel_b = params.get('face_b')
    registry = getattr(evaluator._part, '_face_registry', None)
    named_a = registry.find(sel_a) if registry is not None else None
    named_b = registry.find(sel_b) if registry is not None else None
    if named_a is None or named_b is None:
        raise FeatureBuildError(
            f"'{feat_name}': could not resolve mid_surface faces "
            f"{sel_a!r} and {sel_b!r}."
        )

    faces_a = evaluator._matched_faces_on(current_solid, named_a, node, 'mid_surface')
    faces_b = evaluator._matched_faces_on(current_solid, named_b, node, 'mid_surface')
    if not faces_a or not faces_b:
        raise FeatureBuildError(
            f"'{feat_name}': could not bind faces {sel_a!r} and {sel_b!r} "
            f"on the solid."
        )
    occ_a = faces_a[0]
    occ_b = faces_b[0]

    planar_a, na, ca, _ = _face_plane_info(occ_a)
    planar_b, nb, cb, _ = _face_plane_info(occ_b)

    dx = cb[0] - ca[0]
    dy = cb[1] - ca[1]
    dz = cb[2] - ca[2]

    if planar_a and planar_b and na is not None and nb is not None:
        dot_n = na[0] * nb[0] + na[1] * nb[1] + na[2] * nb[2]
        if abs(dot_n) < 0.999:
            raise FeatureBuildError(
                f"'{feat_name}': mid_surface planar faces {sel_a!r} and "
                f"{sel_b!r} are not parallel (|n_a . n_b| = {abs(dot_n):.4f})."
            )
        signed_dist_mm = dx * na[0] + dy * na[1] + dz * na[2]
        thickness_mm = abs(signed_dist_mm)
        if thickness_mm <= 1e-6:
            raise FeatureBuildError(
                f"'{feat_name}': opposing faces {sel_a!r} and {sel_b!r} "
                f"are coplanar (zero wall thickness)."
            )
        shift_vec = gp_Vec(
            0.5 * signed_dist_mm * na[0],
            0.5 * signed_dist_mm * na[1],
            0.5 * signed_dist_mm * na[2],
        )
        trsf = gp_Trsf()
        trsf.SetTranslation(shift_vec)
        outer_wire = breptools.OuterWire(occ_a)
        moved_wire = BRepBuilderAPI_Transform(outer_wire, trsf, True).Shape()
        mid_origin = gp_Pnt(
            ca[0] + shift_vec.X(),
            ca[1] + shift_vec.Y(),
            ca[2] + shift_vec.Z(),
        )
        mid_pln = gp_Pln(mid_origin, gp_Dir(na[0], na[1], na[2]))
        from OCC.Core.TopoDS import topods

        mk_face = BRepBuilderAPI_MakeFace(mid_pln, topods.Wire(moved_wire), True)
        if mk_face.IsDone():
            mid_shape = mk_face.Face()
        else:
            mid_shape = BRepBuilderAPI_Transform(occ_a, trsf, True).Shape()
    else:
        thickness_mm = math.sqrt(dx * dx + dy * dy + dz * dz)
        if thickness_mm <= 1e-6:
            raise FeatureBuildError(
                f"'{feat_name}': opposing faces {sel_a!r} and {sel_b!r} "
                f"have zero separation."
            )
        half_offset = -0.5 * thickness_mm
        off = BRepOffset_MakeOffset()
        off.Initialize(
            occ_a,
            half_offset,
            1e-3,
            BRepOffset_Skin,
            False,
            False,
            GeomAbs_Intersection,
            False,
        )
        off.MakeOffsetShape()
        if off.IsDone():
            mid_shape = off.Shape()
        else:
            trsf = gp_Trsf()
            trsf.SetTranslation(gp_Vec(0.5 * dx, 0.5 * dy, 0.5 * dz))
            mid_shape = BRepBuilderAPI_Transform(occ_a, trsf, True).Shape()

    if not BRepCheck_Analyzer(mid_shape).IsValid():
        raise FeatureBuildError(
            f"'{feat_name}': extracted mid-surface failed BRepCheck_Analyzer."
        )

    mprops = GProp_GProps()
    brepgprop.SurfaceProperties(mid_shape, mprops)
    area_m2 = float(mprops.Mass()) * 1e-6
    mc = mprops.CentreOfMass()
    metrics = MidSurfaceMetrics(
        wall_thickness_m=thickness_mm * 1e-3,
        area_m2=area_m2,
        centroid_m=(float(mc.X()) * 1e-3, float(mc.Y()) * 1e-3, float(mc.Z()) * 1e-3),
    )

    if hasattr(evaluator, '_surface_bodies') and isinstance(
        evaluator._surface_bodies, dict
    ):
        evaluator._surface_bodies[node.name] = mid_shape
    params['_mid_surface_metrics'] = metrics
    return current_solid


MID_SURFACE_SPEC = register_feature(
    FeatureSpec(
        kind='mid_surface',
        part_method='mid_surface',
        part_builder=mid_surface,
        propagate=propagate_mid_surface,
        occ_eval='kenforma.features.mid_surface:eval_mid_surface',
        format_spec_shipped=True,
        is_body_op=False,
    )
)
