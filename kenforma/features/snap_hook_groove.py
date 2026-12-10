"""
kenforma.features.snap_hook_groove
==================================
Self-registering plugin for ``kind='snap_hook_groove'``
(``Part.snap_hook_groove``).

Cuts a mating snap-hook receiver groove pocket into a planar named face
(completing ``Part.snap_hook`` for plastic snap-fit assemblies) via lazy
OCC boolean cut. Pure Python at module load time — zero OCC, PyQt6, or
OpenGL imports.
"""

from __future__ import annotations

import math
from typing import Optional

from kenforma.features.deform import _resolve_face_id
from kenforma.features.registry import FeatureSpec, register_feature


def snap_hook_groove(
    self,
    face,
    width,
    depth,
    hook_length,
    *,
    clearance=None,
    name: Optional[str] = None,
):
    """Cut a mating snap-hook receiver groove into a planar named face.

    Parameters
    ----------
    face : NamedFace or str
        Active planar named face (e.g. ``'Housing.top'``).
    width : Quantity
        Positive groove width as an explicit Pint length Quantity.
    depth : Quantity
        Positive groove cut depth into ``face`` as an explicit Pint length Quantity.
    hook_length : Quantity
        Positive groove engagement length as an explicit Pint length Quantity.
    clearance : Quantity, optional
        Optional non-negative mating clearance added around the groove
        (defaults to ``0.0 * mm``).
    name : str, optional
        Feature name. Auto-generated as ``SnapHookGroove1`` if omitted.
    """
    from kenforma.part import FeatureNode

    w_si = self._to_si_length(width, _method='Part.snap_hook_groove', _arg_name='width')
    d_si = self._to_si_length(depth, _method='Part.snap_hook_groove', _arg_name='depth')
    l_si = self._to_si_length(
        hook_length, _method='Part.snap_hook_groove', _arg_name='hook_length'
    )
    if w_si is None or not math.isfinite(float(w_si)) or float(w_si) <= 0.0:
        raise ValueError(
            f'Part.snap_hook_groove: width must be finite and > 0, got {width!r}.'
        )
    if d_si is None or not math.isfinite(float(d_si)) or float(d_si) <= 0.0:
        raise ValueError(
            f'Part.snap_hook_groove: depth must be finite and > 0, got {depth!r}.'
        )
    if l_si is None or not math.isfinite(float(l_si)) or float(l_si) <= 0.0:
        raise ValueError(
            f'Part.snap_hook_groove: hook_length must be finite and > 0, got {hook_length!r}.'
        )

    clr_si = 0.0
    if clearance is not None:
        c_val = self._to_si_length(
            clearance, _method='Part.snap_hook_groove', _arg_name='clearance'
        )
        if c_val is None or not math.isfinite(float(c_val)) or float(c_val) < 0.0:
            raise ValueError(
                f'Part.snap_hook_groove: clearance must be finite and >= 0, got {clearance!r}.'
            )
        clr_si = float(c_val)

    face_id = _resolve_face_id(self, face, 'Part.snap_hook_groove')
    feature_name = name or self._next_name('SnapHookGroove')
    node = FeatureNode(
        name=feature_name,
        kind='snap_hook_groove',
        params={
            'face': face_id,
            'width_si': float(w_si),
            'depth_si': float(d_si),
            'hook_length_si': float(l_si),
            'clearance_si': clr_si,
        },
    )
    return self._register_feature(node)


def propagate_snap_hook_groove(reg, node, part) -> None:
    """Snap-hook groove adds ``<stem>.floor`` and ``<stem>.wall``."""
    from kenforma.geometry._propagation import _add, _stem

    stem = _stem(node)
    _add(reg, f'{stem}.floor', node.name)
    _add(reg, f'{stem}.wall', node.name)


def eval_snap_hook_groove(evaluator, node, params, current_solid):
    """FeatureSpec ``occ_eval`` entry point for ``kind='snap_hook_groove'``."""
    from OCC.Core.BRepAdaptor import BRepAdaptor_Surface
    from OCC.Core.BRepAlgoAPI import BRepAlgoAPI_Cut
    from OCC.Core.BRepBuilderAPI import BRepBuilderAPI_Transform
    from OCC.Core.BRepCheck import BRepCheck_Analyzer
    from OCC.Core.BRepGProp import brepgprop
    from OCC.Core.BRepPrimAPI import BRepPrimAPI_MakeBox
    from OCC.Core.GeomAbs import GeomAbs_Plane
    from OCC.Core.GProp import GProp_GProps
    from OCC.Core.TopAbs import TopAbs_REVERSED
    from OCC.Core.gp import gp_Ax2, gp_Ax3, gp_Dir, gp_Pnt, gp_Trsf

    from kenforma.export._step.errors import FeatureBuildError

    feat_name = getattr(node, 'name', 'snap_hook_groove')
    if current_solid is None:
        raise FeatureBuildError(
            f"'{feat_name}': snap_hook_groove requires an existing solid body."
        )

    selector = params.get('face')
    w_mm = float(params.get('width_si', 0.0)) * 1000.0
    d_mm = float(params.get('depth_si', 0.0)) * 1000.0
    l_mm = float(params.get('hook_length_si', 0.0)) * 1000.0
    clr_mm = float(params.get('clearance_si', 0.0)) * 1000.0

    w_eff = w_mm + 2.0 * clr_mm
    l_eff = l_mm + 2.0 * clr_mm
    d_eff = d_mm + clr_mm

    registry = getattr(evaluator._part, '_face_registry', None)
    named = registry.find(selector) if registry is not None else None
    if named is None:
        raise FeatureBuildError(
            f"'{feat_name}': snap_hook_groove face {selector!r} was not found."
        )
    occ_faces = evaluator._matched_faces_on(
        current_solid, named, node, 'snap_hook_groove'
    )
    if not occ_faces:
        raise FeatureBuildError(
            f"'{feat_name}': could not bind face {selector!r} on the solid."
        )
    occ_face = occ_faces[0]

    surf = BRepAdaptor_Surface(occ_face)
    if surf.GetType() != GeomAbs_Plane:
        raise FeatureBuildError(
            f"'{feat_name}': snap_hook_groove requires a planar face; "
            f"{selector!r} is not planar."
        )

    ndir = surf.Plane().Axis().Direction()
    if occ_face.Orientation() == TopAbs_REVERSED:
        ndir = ndir.Reversed()

    props = GProp_GProps()
    brepgprop.SurfaceProperties(occ_face, props)
    center = props.CentreOfMass()

    # Local cutter box centered on (0, 0) in face (u, v), extending from +overlap down to -d_eff
    overlap = min(0.5, d_eff * 0.25)
    local_box = BRepPrimAPI_MakeBox(
        gp_Pnt(-0.5 * w_eff, -0.5 * l_eff, -d_eff),
        gp_Pnt(0.5 * w_eff, 0.5 * l_eff, overlap),
    ).Solid()

    world_ax3 = gp_Ax3(gp_Pnt(0.0, 0.0, 0.0), gp_Dir(0.0, 0.0, 1.0))
    face_ax3 = gp_Ax3(gp_Ax2(center, ndir))
    trsf = gp_Trsf()
    trsf.SetTransformation(face_ax3, world_ax3)
    cutter = BRepBuilderAPI_Transform(local_box, trsf, True).Shape()

    cut_op = BRepAlgoAPI_Cut(current_solid, cutter)
    cut_op.Build()
    if not cut_op.IsDone():
        raise FeatureBuildError(
            f"'{feat_name}': snap_hook_groove boolean cut failed."
        )
    result = cut_op.Shape()

    if not BRepCheck_Analyzer(result).IsValid():
        raise FeatureBuildError(
            f"'{feat_name}': grooved solid failed BRepCheck_Analyzer."
        )
    return result


SNAP_HOOK_GROOVE_SPEC = register_feature(
    FeatureSpec(
        kind='snap_hook_groove',
        part_method='snap_hook_groove',
        part_builder=snap_hook_groove,
        propagate=propagate_snap_hook_groove,
        occ_eval='kenforma.features.snap_hook_groove:eval_snap_hook_groove',
        format_spec_shipped=True,
        is_body_op=True,
        modifies_faces=True,
    )
)
