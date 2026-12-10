"""
kenforma.features.dome
======================
Self-registering plugin for ``kind='dome'`` (``Part.dome``).

Pure Python at module load time — zero OCC, PyQt6, or OpenGL imports.
``eval_dome`` lazily imports ``OCC.Core`` only when the STEP/B-Rep
evaluator runs.
"""

from __future__ import annotations

import math
from typing import Optional

from kenforma.features.registry import FeatureSpec, register_feature


def dome(
    self,
    face,
    height,
    *,
    elliptical: bool = False,
    name: Optional[str] = None,
):
    """Add a spherical or elliptical dome cap onto a planar named face.

    Parameters
    ----------
    face : NamedFace or str
        Active planar named face (e.g. ``part.named_face('Block.top')``
        or ``'Block.top'``).
    height : Quantity
        Positive dome apex height above the selected face, as an
        explicit length Quantity (e.g. ``6.0 * mm``).
    elliptical : bool, default False
        When ``False``, builds a spherical cap dome. When ``True``,
        builds a semi-ellipsoidal dome cap with vertical semi-axis
        ``height``.
    name : str, optional
        Feature name. Auto-generated as ``Dome1`` if omitted.
    """
    from kenforma.part import FeatureNode

    height_si = self._to_si_length(
        height, _method='Part.dome', _arg_name='height'
    )
    if (
        height_si is None
        or not math.isfinite(float(height_si))
        or float(height_si) <= 0.0
    ):
        raise ValueError(
            f'Part.dome: height must be finite and > 0, got {height!r}.'
        )

    if isinstance(face, str):
        nf = self.named_face(face)
        face_id = nf.identifier
    else:
        ident = getattr(face, 'identifier', None)
        if not isinstance(ident, str) or not ident:
            raise TypeError(
                'Part.dome: face must be a NamedFace or face identifier string.'
            )
        nf = self.named_face(ident)
        face_id = nf.identifier

    feature_name = name or self._next_name('Dome')
    node = FeatureNode(
        name=feature_name,
        kind='dome',
        params={
            'face': face_id,
            'height_si': float(height_si),
            'elliptical': bool(elliptical),
        },
    )
    return self._register_feature(node)


def propagate_dome(reg, node, part) -> None:
    """Dome replaces the target planar face with ``<stem>.cap``."""
    from kenforma.geometry import FaceStatus
    from kenforma.geometry._propagation import _add, _stem

    face_id = (node.params or {}).get('face')
    if face_id:
        existing = reg.find(face_id)
        if existing is not None and existing.status is FaceStatus.ACTIVE:
            reg.transition(existing.identifier, FaceStatus.REMOVED, node.name)
    _add(reg, f'{_stem(node)}.cap', node.name)


def _resolve_dome_named_face(evaluator, node, selector: str):
    """Look up the target NamedFace (accepting REMOVED-by-self from propagation)."""
    from kenforma.export._step.errors import FeatureBuildError
    from kenforma.geometry import FaceStatus

    registry = getattr(evaluator._part, '_face_registry', None)
    named = registry.find(selector) if registry is not None else None
    if named is None:
        raise FeatureBuildError(
            f"'{node.name}': dome face {selector!r} was not found on this part."
        )
    if named.status is FaceStatus.ACTIVE:
        return named
    if (
        named.status is FaceStatus.REMOVED
        and named.provenance
        and named.provenance[-1] == node.name
    ):
        return named
    raise FeatureBuildError(
        f"'{node.name}': dome face {selector!r} is not active."
    )


def _outer_wire_max_radius_mm(occ_face, center, normal_vec) -> float:
    """Maximum in-plane distance from ``center`` to sampled outer-wire points."""
    from OCC.Core.BRepAdaptor import BRepAdaptor_Curve
    from OCC.Core.BRepTools import breptools
    from OCC.Core.TopAbs import TopAbs_EDGE
    from OCC.Core.TopExp import TopExp_Explorer
    from OCC.Core.TopoDS import topods

    wire = breptools.OuterWire(occ_face)
    cx, cy, cz = center.X(), center.Y(), center.Z()
    nx, ny, nz = normal_vec.X(), normal_vec.Y(), normal_vec.Z()
    max_r = 0.0
    exp = TopExp_Explorer(wire, TopAbs_EDGE)
    while exp.More():
        edge = topods.Edge(exp.Current())
        curve = BRepAdaptor_Curve(edge)
        u0 = curve.FirstParameter()
        u1 = curve.LastParameter()
        n_samples = 16
        for i in range(n_samples + 1):
            t = u0 + (u1 - u0) * (i / n_samples)
            pt = curve.Value(t)
            dx = pt.X() - cx
            dy = pt.Y() - cy
            dz = pt.Z() - cz
            proj = dx * nx + dy * ny + dz * nz
            px = dx - proj * nx
            py = dy - proj * ny
            pz = dz - proj * nz
            r = math.sqrt(px * px + py * py + pz * pz)
            if r > max_r:
                max_r = r
        exp.Next()
    return max_r


def eval_dome(evaluator, node, params, current_solid):
    """FeatureSpec ``occ_eval`` entry point for ``kind='dome'``."""
    from OCC.Core.BRepAdaptor import BRepAdaptor_Surface
    from OCC.Core.BRepAlgoAPI import BRepAlgoAPI_Common, BRepAlgoAPI_Fuse
    from OCC.Core.BRepBuilderAPI import (
        BRepBuilderAPI_GTransform,
        BRepBuilderAPI_Transform,
    )
    from OCC.Core.BRepCheck import BRepCheck_Analyzer
    from OCC.Core.BRepGProp import brepgprop
    from OCC.Core.BRepPrimAPI import BRepPrimAPI_MakePrism, BRepPrimAPI_MakeSphere
    from OCC.Core.GeomAbs import GeomAbs_Plane
    from OCC.Core.GProp import GProp_GProps
    from OCC.Core.TopAbs import TopAbs_REVERSED
    from OCC.Core.gp import (
        gp_Ax2,
        gp_Ax3,
        gp_Dir,
        gp_GTrsf,
        gp_Mat,
        gp_Pnt,
        gp_Trsf,
        gp_Vec,
        gp_XYZ,
    )

    from kenforma.export._step.errors import FeatureBuildError

    feat_name = getattr(node, 'name', 'dome')
    if current_solid is None:
        raise FeatureBuildError(
            f"'{feat_name}': dome requires an existing solid body."
        )

    selector = params.get('face')
    height_mm = float(params.get('height_si', 0.0)) * 1000.0
    elliptical = bool(params.get('elliptical', False))
    if height_mm <= 0.0:
        raise FeatureBuildError(
            f"'{feat_name}': dome height must be positive."
        )

    named = _resolve_dome_named_face(evaluator, node, selector)
    occ_faces = evaluator._matched_faces_on(current_solid, named, node, 'dome')
    if not occ_faces:
        raise FeatureBuildError(
            f"'{feat_name}': could not bind face {selector!r} on the solid."
        )
    occ_face = occ_faces[0]

    surf = BRepAdaptor_Surface(occ_face)
    if surf.GetType() != GeomAbs_Plane:
        raise FeatureBuildError(
            f"'{feat_name}': dome requires a planar face; {selector!r} is not planar."
        )

    pln = surf.Plane()
    normal_dir = pln.Axis().Direction()
    if occ_face.Orientation() == TopAbs_REVERSED:
        normal_dir = normal_dir.Reversed()
    normal_vec = gp_Vec(normal_dir)

    props = GProp_GProps()
    brepgprop.SurfaceProperties(occ_face, props)
    center = props.CentreOfMass()

    r_max = _outer_wire_max_radius_mm(occ_face, center, normal_vec)
    if r_max <= 1e-6:
        raise FeatureBuildError(
            f"'{feat_name}': degenerate face footprint for dome."
        )

    # Slight downward overlap into the base solid guarantees a clean,
    # watertight boolean fuse without coplanar-face degeneracy.
    overlap_mm = min(0.1, height_mm * 0.1)
    shift_down = gp_Trsf()
    shift_down.SetTranslation(normal_vec.Multiplied(-overlap_mm))
    shifted_face = BRepBuilderAPI_Transform(occ_face, shift_down, True).Shape()

    prism_height = height_mm + overlap_mm + 1.0
    prism = BRepPrimAPI_MakePrism(
        shifted_face, normal_vec.Multiplied(prism_height)
    ).Shape()

    # Use r_base slightly wider than r_max so the dome surface crosses the
    # face plane cleanly outside the face boundary (avoiding tangent edges).
    r_base = r_max * 1.02

    if not elliptical:
        sphere_r = (r_base * r_base + height_mm * height_mm) / (2.0 * height_mm)
        offset_n = height_mm - sphere_r
        sphere_center = gp_Pnt(
            center.X() + normal_vec.X() * offset_n,
            center.Y() + normal_vec.Y() * offset_n,
            center.Z() + normal_vec.Z() * offset_n,
        )
        dome_tool = BRepPrimAPI_MakeSphere(sphere_center, sphere_r).Solid()
    else:
        # Build unit sphere at origin, scale non-uniformly to (r_base, r_base, H),
        # then place in the face's local (u, v, n) frame centered at `center`.
        unit_sphere = BRepPrimAPI_MakeSphere(gp_Pnt(0.0, 0.0, 0.0), 1.0).Solid()
        gtrsf = gp_GTrsf()
        gtrsf.SetVectorialPart(gp_Mat(
            r_base, 0.0, 0.0,
            0.0, r_base, 0.0,
            0.0, 0.0, height_mm,
        ))
        gtrsf.SetTranslationPart(gp_XYZ(0.0, 0.0, 0.0))
        ellipsoid_local = BRepBuilderAPI_GTransform(
            unit_sphere, gtrsf, True
        ).Shape()

        ax2 = gp_Ax2(center, gp_Dir(normal_vec))
        world_ax3 = gp_Ax3(gp_Pnt(0.0, 0.0, 0.0), gp_Dir(0.0, 0.0, 1.0))
        face_ax3 = gp_Ax3(ax2)
        place = gp_Trsf()
        place.SetTransformation(face_ax3, world_ax3)
        dome_tool = BRepBuilderAPI_Transform(
            ellipsoid_local, place, True
        ).Shape()

    cap_op = BRepAlgoAPI_Common(prism, dome_tool)
    cap_op.Build()
    if not cap_op.IsDone():
        raise FeatureBuildError(
            f"'{feat_name}': failed to clip dome cap to face footprint."
        )
    cap_solid = cap_op.Shape()

    fuse_op = BRepAlgoAPI_Fuse(current_solid, cap_solid)
    fuse_op.Build()
    if not fuse_op.IsDone():
        raise FeatureBuildError(
            f"'{feat_name}': failed to fuse dome cap onto solid."
        )
    result = fuse_op.Shape()

    if not BRepCheck_Analyzer(result).IsValid():
        raise FeatureBuildError(
            f"'{feat_name}': domed solid failed BRepCheck_Analyzer."
        )
    return result


DOME_SPEC = register_feature(FeatureSpec(
    kind='dome',
    part_method='dome',
    part_builder=dome,
    propagate=propagate_dome,
    occ_eval='kenforma.features.dome:eval_dome',
    format_spec_shipped=True,
    is_body_op=True,
))
