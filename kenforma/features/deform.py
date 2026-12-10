"""
kenforma.features.deform
========================
Self-registering plugin for ``kind='deform'`` (``Part.deform``).

Applies a localized point-push / pull freeform deformation cap on a
planar named face via lazy OCC spherical-cap boolean fuse (positive
displacement) or cut (negative displacement). Pure Python at module load
time — zero OCC, PyQt6, or OpenGL imports.
"""

from __future__ import annotations

import math
from typing import Optional

from kenforma.features.registry import FeatureSpec, register_feature


def _resolve_face_id(part, face, method: str) -> str:
    if isinstance(face, str):
        if not face.strip():
            raise ValueError(f'{method}: face identifier must be non-empty.')
        return part.named_face(face).identifier
    ident = getattr(face, 'identifier', None)
    if not isinstance(ident, str) or not ident:
        raise TypeError(
            f'{method}: face must be a NamedFace or face identifier string, '
            f'got {type(face).__name__}.'
        )
    return part.named_face(ident).identifier


def _parse_center_si(part, center) -> Optional[tuple[float, float, float]]:
    if center is None:
        return None
    if isinstance(center, (str, bytes)) or not hasattr(center, '__iter__'):
        raise TypeError(
            'Part.deform: center must be a 3-tuple of Pint length Quantities, '
            f'got {type(center).__name__}.'
        )
    elems = list(center)
    if len(elems) != 3:
        raise ValueError(
            f'Part.deform: center must have 3 coordinates, got {len(elems)}.'
        )
    cx = part._to_si_length(elems[0], _method='Part.deform', _arg_name='center.x')
    cy = part._to_si_length(elems[1], _method='Part.deform', _arg_name='center.y')
    cz = part._to_si_length(elems[2], _method='Part.deform', _arg_name='center.z')
    vals = (float(cx), float(cy), float(cz))
    if not all(math.isfinite(v) for v in vals):
        raise ValueError('Part.deform: center coordinates must be finite.')
    return vals


def deform(
    self,
    face,
    displacement,
    radius,
    *,
    center=None,
    name: Optional[str] = None,
):
    """Apply a localized point-push or pull freeform deformation on a planar face.

    Parameters
    ----------
    face : NamedFace or str
        Active planar named face (e.g. ``'Plate.top'``).
    displacement : Quantity
        Non-zero signed apex displacement along the face outward normal
        (positive = outward bulge, negative = inward dimple). Bare floats
        raise ``TypeError``.
    radius : Quantity
        Positive radius of influence on the planar face. Bare floats raise
        ``TypeError``.
    center : tuple[Quantity, Quantity, Quantity], optional
        3D deformation center point (projected onto the face plane; defaults
        to the face centroid).
    name : str, optional
        Feature name. Auto-generated as ``Deform1`` if omitted.
    """
    from kenforma.part import FeatureNode

    disp_si = self._to_si_length(
        displacement, _method='Part.deform', _arg_name='displacement'
    )
    rad_si = self._to_si_length(
        radius, _method='Part.deform', _arg_name='radius'
    )
    if disp_si is None or not math.isfinite(float(disp_si)) or abs(float(disp_si)) <= 1e-12:
        raise ValueError(
            f'Part.deform: displacement must be finite and non-zero, got {displacement!r}.'
        )
    if rad_si is None or not math.isfinite(float(rad_si)) or float(rad_si) <= 0.0:
        raise ValueError(
            f'Part.deform: radius must be finite and > 0, got {radius!r}.'
        )

    face_id = _resolve_face_id(self, face, 'Part.deform')
    center_si = _parse_center_si(self, center)

    feature_name = name or self._next_name('Deform')
    node = FeatureNode(
        name=feature_name,
        kind='deform',
        params={
            'face': face_id,
            'displacement_si': float(disp_si),
            'radius_si': float(rad_si),
            'center_si': center_si,
        },
    )
    return self._register_feature(node)


def propagate_deform(reg, node, part) -> None:
    """Deform adds localized ``<stem>.bump`` while keeping host faces active."""
    from kenforma.geometry._propagation import _add, _stem

    _add(reg, f'{_stem(node)}.bump', node.name)


def eval_deform(evaluator, node, params, current_solid):
    """FeatureSpec ``occ_eval`` entry point for ``kind='deform'``."""
    from OCC.Core.BRepAdaptor import BRepAdaptor_Surface
    from OCC.Core.BRepAlgoAPI import (
        BRepAlgoAPI_Common,
        BRepAlgoAPI_Cut,
        BRepAlgoAPI_Fuse,
    )
    from OCC.Core.BRepCheck import BRepCheck_Analyzer
    from OCC.Core.BRepGProp import brepgprop
    from OCC.Core.BRepPrimAPI import (
        BRepPrimAPI_MakeCylinder,
        BRepPrimAPI_MakeSphere,
    )
    from OCC.Core.GeomAbs import GeomAbs_Plane
    from OCC.Core.GProp import GProp_GProps
    from OCC.Core.TopAbs import TopAbs_REVERSED
    from OCC.Core.gp import gp_Ax2, gp_Dir, gp_Pnt

    from kenforma.export._step.errors import FeatureBuildError

    feat_name = getattr(node, 'name', 'deform')
    if current_solid is None:
        raise FeatureBuildError(
            f"'{feat_name}': deform requires an existing solid body."
        )

    selector = params.get('face')
    disp_mm = float(params.get('displacement_si', 0.0)) * 1000.0
    rad_mm = float(params.get('radius_si', 0.0)) * 1000.0
    center_si = params.get('center_si')
    if abs(disp_mm) <= 1e-6 or rad_mm <= 1e-6:
        raise FeatureBuildError(
            f"'{feat_name}': deform requires non-zero displacement and positive radius."
        )

    registry = getattr(evaluator._part, '_face_registry', None)
    named = registry.find(selector) if registry is not None else None
    if named is None:
        raise FeatureBuildError(
            f"'{feat_name}': deform face {selector!r} was not found on this part."
        )
    occ_faces = evaluator._matched_faces_on(current_solid, named, node, 'deform')
    if not occ_faces:
        raise FeatureBuildError(
            f"'{feat_name}': could not bind face {selector!r} on the solid."
        )
    occ_face = occ_faces[0]

    surf = BRepAdaptor_Surface(occ_face)
    if surf.GetType() != GeomAbs_Plane:
        raise FeatureBuildError(
            f"'{feat_name}': deform requires a planar face; {selector!r} is not planar."
        )

    pln = surf.Plane()
    ndir = pln.Axis().Direction()
    if occ_face.Orientation() == TopAbs_REVERSED:
        ndir = ndir.Reversed()
    nx, ny, nz = float(ndir.X()), float(ndir.Y()), float(ndir.Z())

    props = GProp_GProps()
    brepgprop.SurfaceProperties(occ_face, props)
    c = props.CentreOfMass()
    cx, cy, cz = float(c.X()), float(c.Y()), float(c.Z())

    if center_si is not None:
        px, py, pz = center_si[0] * 1000.0, center_si[1] * 1000.0, center_si[2] * 1000.0
        # Project user center onto the face plane
        signed_off = (px - cx) * nx + (py - cy) * ny + (pz - cz) * nz
        cx = px - signed_off * nx
        cy = py - signed_off * ny
        cz = pz - signed_off * nz

    h_mm = abs(disp_mm)
    sign = 1.0 if disp_mm > 0.0 else -1.0
    # Spherical cap passing through circle of radius rad_mm at z=0 with apex at sign*h_mm
    sphere_r = (rad_mm * rad_mm + h_mm * h_mm) / (2.0 * h_mm)
    sphere_off = sign * (h_mm - sphere_r)
    sphere_center = gp_Pnt(
        cx + nx * sphere_off,
        cy + ny * sphere_off,
        cz + nz * sphere_off,
    )
    sphere = BRepPrimAPI_MakeSphere(sphere_center, sphere_r).Solid()

    # Clip cylinder starts slightly behind the face plane (overlap) to avoid coplanar degeneracy
    overlap = min(0.15, h_mm * 0.15)
    cyl_origin = gp_Pnt(
        cx - sign * nx * overlap,
        cy - sign * ny * overlap,
        cz - sign * nz * overlap,
    )
    cyl_dir = gp_Dir(sign * nx, sign * ny, sign * nz)
    cyl_h = h_mm + overlap + 1.0
    clip_cyl = BRepPrimAPI_MakeCylinder(gp_Ax2(cyl_origin, cyl_dir), rad_mm * 1.01, cyl_h).Solid()

    cap_op = BRepAlgoAPI_Common(clip_cyl, sphere)
    cap_op.Build()
    if not cap_op.IsDone():
        raise FeatureBuildError(f"'{feat_name}': failed to build deform cap.")
    cap_solid = cap_op.Shape()

    op = BRepAlgoAPI_Fuse(current_solid, cap_solid) if disp_mm > 0.0 else BRepAlgoAPI_Cut(current_solid, cap_solid)
    op.Build()
    if not op.IsDone():
        raise FeatureBuildError(f"'{feat_name}': deform boolean operation failed.")
    result = op.Shape()

    if not BRepCheck_Analyzer(result).IsValid():
        raise FeatureBuildError(
            f"'{feat_name}': deformed solid failed BRepCheck_Analyzer."
        )
    return result


DEFORM_SPEC = register_feature(
    FeatureSpec(
        kind='deform',
        part_method='deform',
        part_builder=deform,
        propagate=propagate_deform,
        occ_eval='kenforma.features.deform:eval_deform',
        format_spec_shipped=True,
        is_body_op=True,
        modifies_faces=True,
    )
)
