"""
kenforma.features.stud
======================
Self-registering plugin for ``kind='stud'`` (``Part.stud``).

Builds a SolidWorks-style Mounting Stud / Threaded Pin boss on a planar
named face with optional root undercut relief groove and 45-degree
lead-in tip chamfer via lazy OCC. Pure Python at module load time — zero
OCC, PyQt6, or OpenGL imports.
"""

from __future__ import annotations

import math
from typing import Optional

from kenforma.features.deform import _resolve_face_id
from kenforma.features.registry import FeatureSpec, register_feature


def stud(
    self,
    face,
    diameter,
    height,
    *,
    undercut_depth=None,
    chamfer=None,
    name: Optional[str] = None,
):
    """Add a cylindrical mounting stud boss onto a planar named face.

    Parameters
    ----------
    face : NamedFace or str
        Active planar named face (e.g. ``'Plate.top'``).
    diameter : Quantity
        Positive stud outer diameter as an explicit Pint length Quantity.
    height : Quantity
        Positive stud height above ``face`` as an explicit Pint length Quantity.
    undercut_depth : Quantity, optional
        Optional positive radial root undercut groove depth (< diameter / 2).
    chamfer : Quantity, optional
        Optional positive 45-degree tip lead-in chamfer size.
    name : str, optional
        Feature name. Auto-generated as ``Stud1`` if omitted.
    """
    from kenforma.part import FeatureNode

    diam_si = self._to_si_length(diameter, _method='Part.stud', _arg_name='diameter')
    height_si = self._to_si_length(height, _method='Part.stud', _arg_name='height')
    if diam_si is None or not math.isfinite(float(diam_si)) or float(diam_si) <= 0.0:
        raise ValueError(f'Part.stud: diameter must be finite and > 0, got {diameter!r}.')
    if height_si is None or not math.isfinite(float(height_si)) or float(height_si) <= 0.0:
        raise ValueError(f'Part.stud: height must be finite and > 0, got {height!r}.')

    undercut_si = 0.0
    if undercut_depth is not None:
        u_val = self._to_si_length(
            undercut_depth, _method='Part.stud', _arg_name='undercut_depth'
        )
        if u_val is None or not math.isfinite(float(u_val)) or float(u_val) <= 0.0:
            raise ValueError(
                f'Part.stud: undercut_depth must be finite and > 0, got {undercut_depth!r}.'
            )
        if float(u_val) >= 0.45 * float(diam_si):
            raise ValueError(
                'Part.stud: undercut_depth must be smaller than 0.45 * diameter.'
            )
        undercut_si = float(u_val)

    chamfer_si = 0.0
    if chamfer is not None:
        c_val = self._to_si_length(chamfer, _method='Part.stud', _arg_name='chamfer')
        if c_val is None or not math.isfinite(float(c_val)) or float(c_val) <= 0.0:
            raise ValueError(
                f'Part.stud: chamfer must be finite and > 0, got {chamfer!r}.'
            )
        if float(c_val) >= min(0.45 * float(diam_si), 0.9 * float(height_si)):
            raise ValueError(
                'Part.stud: chamfer must fit within stud radius and height.'
            )
        chamfer_si = float(c_val)

    face_id = _resolve_face_id(self, face, 'Part.stud')
    feature_name = name or self._next_name('Stud')
    node = FeatureNode(
        name=feature_name,
        kind='stud',
        params={
            'face': face_id,
            'diameter_si': float(diam_si),
            'height_si': float(height_si),
            'undercut_depth_si': undercut_si,
            'chamfer_si': chamfer_si,
        },
    )
    return self._register_feature(node)


def propagate_stud(reg, node, part) -> None:
    """Stud adds ``<stem>.shaft`` and ``<stem>.tip`` while host faces stay active."""
    from kenforma.geometry._propagation import _add, _stem

    stem = _stem(node)
    _add(reg, f'{stem}.shaft', node.name)
    _add(reg, f'{stem}.tip', node.name)


def eval_stud(evaluator, node, params, current_solid):
    """FeatureSpec ``occ_eval`` entry point for ``kind='stud'``."""
    from OCC.Core.BRepAdaptor import BRepAdaptor_Surface
    from OCC.Core.BRepAlgoAPI import BRepAlgoAPI_Cut, BRepAlgoAPI_Fuse
    from OCC.Core.BRepCheck import BRepCheck_Analyzer
    from OCC.Core.BRepGProp import brepgprop
    from OCC.Core.BRepPrimAPI import (
        BRepPrimAPI_MakeCone,
        BRepPrimAPI_MakeCylinder,
    )
    from OCC.Core.GeomAbs import GeomAbs_Plane
    from OCC.Core.GProp import GProp_GProps
    from OCC.Core.TopAbs import TopAbs_REVERSED
    from OCC.Core.gp import gp_Ax2, gp_Dir, gp_Pnt

    from kenforma.export._step.errors import FeatureBuildError

    feat_name = getattr(node, 'name', 'stud')
    if current_solid is None:
        raise FeatureBuildError(
            f"'{feat_name}': stud requires an existing solid body."
        )

    selector = params.get('face')
    r_mm = 0.5 * float(params.get('diameter_si', 0.0)) * 1000.0
    h_mm = float(params.get('height_si', 0.0)) * 1000.0
    undercut_mm = float(params.get('undercut_depth_si', 0.0)) * 1000.0
    chamfer_mm = float(params.get('chamfer_si', 0.0)) * 1000.0

    registry = getattr(evaluator._part, '_face_registry', None)
    named = registry.find(selector) if registry is not None else None
    if named is None:
        raise FeatureBuildError(
            f"'{feat_name}': stud face {selector!r} was not found on this part."
        )
    occ_faces = evaluator._matched_faces_on(current_solid, named, node, 'stud')
    if not occ_faces:
        raise FeatureBuildError(
            f"'{feat_name}': could not bind face {selector!r} on the solid."
        )
    occ_face = occ_faces[0]

    surf = BRepAdaptor_Surface(occ_face)
    if surf.GetType() != GeomAbs_Plane:
        raise FeatureBuildError(
            f"'{feat_name}': stud requires a planar face; {selector!r} is not planar."
        )

    ndir = surf.Plane().Axis().Direction()
    if occ_face.Orientation() == TopAbs_REVERSED:
        ndir = ndir.Reversed()
    nx, ny, nz = float(ndir.X()), float(ndir.Y()), float(ndir.Z())

    props = GProp_GProps()
    brepgprop.SurfaceProperties(occ_face, props)
    c = props.CentreOfMass()
    cx, cy, cz = float(c.X()), float(c.Y()), float(c.Z())

    overlap = min(0.2, h_mm * 0.1)
    base_pt = gp_Pnt(cx - nx * overlap, cy - ny * overlap, cz - nz * overlap)
    axis_dir = gp_Dir(nx, ny, nz)

    if chamfer_mm > 1e-6:
        shaft_h = (h_mm - chamfer_mm) + overlap
        shaft = BRepPrimAPI_MakeCylinder(gp_Ax2(base_pt, axis_dir), r_mm, shaft_h).Solid()
        tip_base = gp_Pnt(
            cx + nx * (h_mm - chamfer_mm),
            cy + ny * (h_mm - chamfer_mm),
            cz + nz * (h_mm - chamfer_mm),
        )
        tip = BRepPrimAPI_MakeCone(
            gp_Ax2(tip_base, axis_dir), r_mm, r_mm - chamfer_mm, chamfer_mm
        ).Solid()
        fuse_tip = BRepAlgoAPI_Fuse(shaft, tip)
        fuse_tip.Build()
        if not fuse_tip.IsDone():
            raise FeatureBuildError(f"'{feat_name}': failed to build chamfered stud tip.")
        stud_solid = fuse_tip.Shape()
    else:
        stud_solid = BRepPrimAPI_MakeCylinder(
            gp_Ax2(base_pt, axis_dir), r_mm, h_mm + overlap
        ).Solid()

    if undercut_mm > 1e-6:
        groove_h = min(undercut_mm * 1.5, max(0.2, (h_mm - chamfer_mm) * 0.25))
        groove_z0 = min(0.1, groove_h * 0.25)
        g_origin = gp_Pnt(
            cx + nx * groove_z0,
            cy + ny * groove_z0,
            cz + nz * groove_z0,
        )
        outer_ring = BRepPrimAPI_MakeCylinder(
            gp_Ax2(g_origin, axis_dir), r_mm + 0.5, groove_h
        ).Solid()
        inner_core = BRepPrimAPI_MakeCylinder(
            gp_Ax2(g_origin, axis_dir), r_mm - undercut_mm, groove_h
        ).Solid()
        ring_op = BRepAlgoAPI_Cut(outer_ring, inner_core)
        ring_op.Build()
        if not ring_op.IsDone():
            raise FeatureBuildError(f"'{feat_name}': failed to build stud undercut groove.")
        cut_op = BRepAlgoAPI_Cut(stud_solid, ring_op.Shape())
        cut_op.Build()
        if not cut_op.IsDone():
            raise FeatureBuildError(f"'{feat_name}': failed to cut stud undercut groove.")
        stud_solid = cut_op.Shape()

    fuse_op = BRepAlgoAPI_Fuse(current_solid, stud_solid)
    fuse_op.Build()
    if not fuse_op.IsDone():
        raise FeatureBuildError(f"'{feat_name}': failed to fuse stud onto solid.")
    result = fuse_op.Shape()

    if not BRepCheck_Analyzer(result).IsValid():
        raise FeatureBuildError(
            f"'{feat_name}': stud solid failed BRepCheck_Analyzer."
        )
    return result


STUD_SPEC = register_feature(
    FeatureSpec(
        kind='stud',
        part_method='stud',
        part_builder=stud,
        propagate=propagate_stud,
        occ_eval='kenforma.features.stud:eval_stud',
        format_spec_shipped=True,
        is_body_op=True,
        modifies_faces=True,
    )
)
