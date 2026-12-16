"""Direct watertight OCC B-Rep conversion & FeatureEvaluator mixin for Sub-D hulls.

Converts subdivided quad limit patches into OCC planar or bilinear
``Geom_BSplineSurface`` faces (sharing exact straight boundary edges for
watertight stitching), sews them via ``BRepBuilderAPI_Sewing``, promotes closed
shells to outward-oriented ``BRepCheck_Analyzer``-valid ``TopoDS_Solid``s, and
wires ``subd_hull`` into ``FeatureEvaluator``.

All OCC imports are strictly lazy inside functions.
"""
from __future__ import annotations

from typing import Any

import numpy as np

from kenforma.export._step.errors import FeatureBuildError
from kenforma.geometry.subd_crease import (
    SubDMeshResult,
    subdivide_creased_catmull_clark,
)


def _make_quad_bspline_face(p0: np.ndarray, p1: np.ndarray, p2: np.ndarray, p3: np.ndarray) -> Any:
    """Build an exact degree-(1,1) OCC Geom_BSplineSurface face for a quad patch."""
    from OCC.Core.BRepBuilderAPI import BRepBuilderAPI_MakeFace
    from OCC.Core.Geom import Geom_BSplineSurface
    from OCC.Core.gp import gp_Pnt
    from OCC.Core.TColgp import TColgp_Array2OfPnt
    from OCC.Core.TColStd import TColStd_Array1OfInteger, TColStd_Array1OfReal

    poles = TColgp_Array2OfPnt(1, 2, 1, 2)
    # Parameterization: u in [0,1] along p0->p1, v in [0,1] along p0->p3
    # Outward normal = dS/du x dS/dv = (p1 - p0) x (p3 - p0)
    poles.SetValue(1, 1, gp_Pnt(float(p0[0]), float(p0[1]), float(p0[2])))
    poles.SetValue(2, 1, gp_Pnt(float(p1[0]), float(p1[1]), float(p1[2])))
    poles.SetValue(1, 2, gp_Pnt(float(p3[0]), float(p3[1]), float(p3[2])))
    poles.SetValue(2, 2, gp_Pnt(float(p2[0]), float(p2[1]), float(p2[2])))

    knots = TColStd_Array1OfReal(1, 2)
    knots.SetValue(1, 0.0)
    knots.SetValue(2, 1.0)
    mults = TColStd_Array1OfInteger(1, 2)
    mults.SetValue(1, 2)
    mults.SetValue(2, 2)

    surf = Geom_BSplineSurface(poles, knots, knots, mults, mults, 1, 1)
    face_builder = BRepBuilderAPI_MakeFace(surf, 1e-6)
    if not face_builder.IsDone():
        raise FeatureBuildError('Failed to build OCC Geom_BSplineSurface face for Sub-D quad')
    return face_builder.Face()


def _make_planar_polygon_face(pts: list[np.ndarray]) -> Any:
    """Build a planar OCC TopoDS_Face from an ordered list of 3D mm points."""
    from OCC.Core.BRepBuilderAPI import BRepBuilderAPI_MakeFace, BRepBuilderAPI_MakePolygon
    from OCC.Core.gp import gp_Pnt

    poly = BRepBuilderAPI_MakePolygon()
    for p in pts:
        poly.Add(gp_Pnt(float(p[0]), float(p[1]), float(p[2])))
    poly.Close()
    if not poly.IsDone():
        raise FeatureBuildError('Failed to build closed polygon wire for Sub-D face')
    face_builder = BRepBuilderAPI_MakeFace(poly.Wire(), True)
    if not face_builder.IsDone():
        raise FeatureBuildError('Failed to build planar OCC face for Sub-D polygon')
    return face_builder.Face()


def _quad_planarity_error_mm(p0: np.ndarray, p1: np.ndarray, p2: np.ndarray, p3: np.ndarray) -> float:
    nrm = np.cross(p1 - p0, p2 - p0)
    nlen = float(np.linalg.norm(nrm))
    if nlen <= 1e-12:
        return 0.0
    return abs(float(np.dot(p3 - p0, nrm / nlen)))


def subd_mesh_to_occ_brep(
    subd_result: SubDMeshResult,
    *,
    unit_scale_mm: float = 1000.0,
    sewing_tol_mm: float = 1e-3,
    as_solid: bool = True,
) -> Any:
    """Convert a ``SubDMeshResult`` directly into a watertight OCC Solid or Shell.

    Planar quads become exact planar ``TopoDS_Face``s; non-planar twisted quads
    become degree-(1,1) ``Geom_BSplineSurface`` faces whose straight boundary
    edges match neighboring faces to machine precision before sewing.
    """
    from OCC.Core.BRepBuilderAPI import BRepBuilderAPI_MakeSolid, BRepBuilderAPI_Sewing
    from OCC.Core.BRepCheck import BRepCheck_Analyzer
    from OCC.Core.BRepGProp import brepgprop
    from OCC.Core.GProp import GProp_GProps
    from OCC.Core.ShapeFix import ShapeFix_Shape, ShapeFix_Solid
    from OCC.Core.TopAbs import TopAbs_SHELL
    from OCC.Core.TopExp import TopExp_Explorer
    from OCC.Core.TopoDS import topods

    verts_mm = np.asarray(subd_result.vertices, dtype=np.float64) * float(unit_scale_mm)
    sewing = BRepBuilderAPI_Sewing(float(sewing_tol_mm))

    faces_added = 0
    for f in subd_result.faces:
        k = len(f)
        if k < 3:
            continue
        pts = [verts_mm[idx] for idx in f]
        if k == 4:
            p0, p1, p2, p3 = pts
            if _quad_planarity_error_mm(p0, p1, p2, p3) <= 1e-5:
                occ_face = _make_planar_polygon_face(pts)
            else:
                occ_face = _make_quad_bspline_face(p0, p1, p2, p3)
            sewing.Add(occ_face)
            faces_added += 1
        elif k == 3:
            sewing.Add(_make_planar_polygon_face(pts))
            faces_added += 1
        else:
            # Fan-triangulate n-gons (only occurs if subdivisions == 0)
            for i in range(1, k - 1):
                sewing.Add(_make_planar_polygon_face([pts[0], pts[i], pts[i + 1]]))
                faces_added += 1

    if faces_added == 0:
        raise FeatureBuildError('Sub-D hull produced zero OCC faces')

    sewing.Perform()
    sewed = sewing.SewedShape()

    if not as_solid or not subd_result.is_watertight:
        return sewed

    shells: list[Any] = []
    exp = TopExp_Explorer(sewed, TopAbs_SHELL)
    while exp.More():
        shells.append(topods.Shell(exp.Current()))
        exp.Next()

    if not shells:
        return sewed

    solid_maker = BRepBuilderAPI_MakeSolid()
    for sh in shells:
        solid_maker.Add(sh)
    if not solid_maker.IsDone():
        return sewed

    solid = solid_maker.Solid()
    fixer = ShapeFix_Solid(solid)
    fixer.Perform()
    solid = topods.Solid(fixer.Solid())

    props = GProp_GProps()
    brepgprop.VolumeProperties(solid, props)
    if float(props.Mass()) < 0.0:
        solid.Reverse()

    if not BRepCheck_Analyzer(solid).IsValid():
        sfix = ShapeFix_Shape(solid)
        sfix.Perform()
        fixed = sfix.Shape()
        if BRepCheck_Analyzer(fixed).IsValid():
            return fixed

    return solid


class EvalSubdHullMixin:
    """FeatureEvaluator mixin for native ``subd_hull`` features."""

    def _register_subd_named_faces(self, node: Any, subd_res: SubDMeshResult) -> None:
        """Register semantic face-tag groups ``f'{node.name}.{tag}_{i}'`` in Part._face_registry."""
        face_tags = getattr(subd_res, 'face_tags', None) or {}
        if not face_tags:
            return
        registry = getattr(self._part, '_face_registry', None)
        if registry is None:
            return
        from kenforma.export.glb_multimaterial import material_rgb_for_tag
        from kenforma.geometry.face import FaceStatus, NamedFace

        per_tag_count: dict[str, int] = {}
        for fi in sorted(face_tags.keys()):
            tag = str(face_tags[fi])
            idx = per_tag_count.get(tag, 0)
            per_tag_count[tag] = idx + 1
            ident = f'{node.name}.{tag}_{idx}'
            if not registry.has(ident):
                registry.add(
                    NamedFace(
                        identifier=ident,
                        status=FaceStatus.ACTIVE,
                        created_by=node.name,
                        color=material_rgb_for_tag(tag),
                    )
                )

    def _apply_subd_hull(self, node: Any, params: dict[str, Any], current_solid: Any) -> Any:
        subd_res = params.get('subd_result')
        if not isinstance(subd_res, SubDMeshResult):
            subd_res = subdivide_creased_catmull_clark(
                params['vertices'],
                params['faces'],
                edge_creases=params.get('edge_creases'),
                face_tags=params.get('face_tags'),
                subdivisions=int(params.get('subdivisions', 2)),
                symmetry_plane=params.get('symmetry_plane'),
            )
        self._register_subd_named_faces(node, subd_res)
        to_brep = bool(params.get('to_brep', True))
        hull_shape = subd_mesh_to_occ_brep(
            subd_res,
            unit_scale_mm=1000.0,
            as_solid=to_brep,
        )
        if current_solid is None:
            return hull_shape
        return self._fuse(current_solid, hull_shape)


def _subd_face_references(part: Any) -> list[tuple[str, str, np.ndarray, np.ndarray, float]]:
    """Collect ``(identifier, tag, centroid_mm, unit_normal, radius_mm)`` for all tagged Sub-D faces."""
    refs: list[tuple[str, str, np.ndarray, np.ndarray, float]] = []
    for feat in getattr(part, '_features', ()) or ():
        if getattr(feat, 'kind', None) != 'subd_hull':
            continue
        subd_res = (getattr(feat, 'params', None) or {}).get('subd_result')
        if subd_res is None:
            continue
        face_tags = getattr(subd_res, 'face_tags', None) or {}
        if not face_tags:
            continue
        verts_mm = np.asarray(subd_res.vertices, dtype=np.float64) * 1000.0
        per_tag_count: dict[str, int] = {}
        for fi in sorted(face_tags.keys()):
            if fi < 0 or fi >= len(subd_res.faces):
                continue
            f = subd_res.faces[fi]
            if len(f) < 3:
                continue
            tag = str(face_tags[fi])
            idx = per_tag_count.get(tag, 0)
            per_tag_count[tag] = idx + 1
            pts = verts_mm[list(f)]
            centroid = pts.mean(axis=0)
            nrm = np.cross(pts[1] - pts[0], pts[2] - pts[0])
            nlen = float(np.linalg.norm(nrm))
            unit_n = (nrm / nlen) if nlen > 1e-12 else np.array([0.0, 0.0, 1.0], dtype=np.float64)
            radius = float(np.max(np.linalg.norm(pts - centroid, axis=1)))
            refs.append((f'{feat.name}.{tag}_{idx}', tag, centroid, unit_n, max(radius, 0.5)))
    return refs


def match_occ_faces_to_subd_tags(shape: Any, part: Any) -> list[tuple[Any, str | None, str | None]]:
    """Match every OCC ``TopoDS_Face`` on ``shape`` to ``(occ_face, identifier, material_tag)``.

    Surviving faces after post-SubD booleans (e.g. ``cut_extrude`` wheel arches)
    retain their original semantic tag when their surface centroid lies on the
    original Sub-D quad plane within its bounding radius; newly created cut
    walls return ``(occ_face, None, None)``.
    """
    from OCC.Core.BRepGProp import brepgprop
    from OCC.Core.GProp import GProp_GProps
    from OCC.Core.TopAbs import TopAbs_FACE
    from OCC.Core.TopExp import TopExp_Explorer
    from OCC.Core.TopoDS import topods

    refs = _subd_face_references(part)
    occ_faces: list[Any] = []
    exp = TopExp_Explorer(shape, TopAbs_FACE)
    while exp.More():
        occ_faces.append(topods.Face(exp.Current()))
        exp.Next()

    if not refs or not occ_faces:
        return [(f, None, None) for f in occ_faces]

    ref_centroids = np.asarray([r[2] for r in refs], dtype=np.float64)
    ref_normals = np.asarray([r[3] for r in refs], dtype=np.float64)
    ref_radii = np.asarray([r[4] for r in refs], dtype=np.float64)

    matched: list[tuple[Any, str | None, str | None]] = []
    for face in occ_faces:
        props = GProp_GProps()
        brepgprop.SurfaceProperties(face, props)
        cm = props.CentreOfMass()
        c_occ = np.array([float(cm.X()), float(cm.Y()), float(cm.Z())], dtype=np.float64)

        diffs = ref_centroids - c_occ[None, :]
        dists = np.linalg.norm(diffs, axis=1)
        plane_dists = np.abs(np.einsum('ij,ij->i', diffs, ref_normals))
        in_plane = plane_dists <= np.maximum(0.25, 0.08 * ref_radii)
        in_rad = dists <= np.maximum(0.5, 1.05 * ref_radii)
        cand = np.flatnonzero(in_plane & in_rad)
        if cand.size == 0:
            matched.append((face, None, None))
            continue
        best = int(cand[int(np.argmin(dists[cand]))])
        matched.append((face, refs[best][0], refs[best][1]))
    return matched


def bind_subd_hull_faces(shape: Any, part: Any) -> dict[str, tuple[Any, ...]]:
    """Return ``{identifier: (occ_face, ...)}`` bindings for XCAF STEP face labels."""
    by_id: dict[str, list[Any]] = {}
    for occ_face, ident, _tag in match_occ_faces_to_subd_tags(shape, part):
        if ident is not None:
            by_id.setdefault(ident, []).append(occ_face)
    return {k: tuple(v) for k, v in by_id.items()}


__all__ = [
    'EvalSubdHullMixin',
    'bind_subd_hull_faces',
    'match_occ_faces_to_subd_tags',
    'subd_mesh_to_occ_brep',
]
