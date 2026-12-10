"""FeatureWorks B-Rep recognition, 3D heightmap textures & mesh-to-B-Rep fitting (Sprint 107 Track 1).

Provides three integrated reverse-engineering & surface-detailing capabilities:
1. FeatureWorks analytic face recognition from live OCC B-Rep shapes (planes,
   cylinders/holes, cones/chamfers, spheres, tori -> reconstructed feature list).
2. 3D heightmap surface texture displacement generator (knurl, dimple, ribbed).
3. Mesh-to-B-Rep analytic/BSpline patch fitter with RMS error metrics and
   optional lazy-OCC BSpline surface reconstruction.

Zero OCC, PyQt6, or OpenGL imports at module load (all OCC imports are lazy).
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any

import numpy as np

_VALID_PATTERNS = frozenset({'knurl', 'dimple', 'ribbed'})


@dataclass(frozen=True)
class RecognizedFeature:
    """Single parametric feature recognized from an imported B-Rep solid."""

    feature_id: str
    kind: str
    surface_type: str
    radius_mm: float | None
    area_mm2: float
    axis_or_normal: tuple[float, float, float]


@dataclass(frozen=True)
class FeatureWorksReport:
    """Reconstructed feature recognition summary from an OCC B-Rep solid."""

    n_total_faces: int
    n_planar_faces: int
    n_cylindrical_faces: int
    n_conical_faces: int
    n_spherical_faces: int
    n_other_faces: int
    volume_mm3: float
    features: tuple[RecognizedFeature, ...]


@dataclass(frozen=True)
class HeightmapTextureSpec:
    """Specification for 3D heightmap surface texture displacement."""

    pattern: str = 'knurl'
    width_mm: float = 40.0
    height_mm: float = 40.0
    pitch_mm: float = 4.0
    amplitude_mm: float = 0.6
    grid_u: int = 33
    grid_v: int = 33


@dataclass(frozen=True)
class HeightmapTextureResult:
    """Displaced 3D heightmap mesh grid and roughness metrics."""

    pattern: str
    grid_shape: tuple[int, int]
    min_z_mm: float
    max_z_mm: float
    peak_to_valley_mm: float
    rms_height_mm: float
    added_volume_mm3: float


@dataclass(frozen=True)
class MeshPatchFitResult:
    """Least-squares quadratic/planar surface fit to a 3D point cloud patch."""

    n_points: int
    classified_surface: str
    coefficients: tuple[float, ...]
    rms_error_mm: float
    max_error_mm: float
    occ_face: Any = None
    occ_is_valid: bool = False


def generate_heightmap_texture(spec: HeightmapTextureSpec) -> HeightmapTextureResult:
    """Generate a 3D displaced heightmap surface texture (knurl, dimple, or ribbed)."""
    if spec.pattern not in _VALID_PATTERNS:
        raise ValueError(f'pattern must be one of {sorted(_VALID_PATTERNS)}, got {spec.pattern!r}')
    if spec.width_mm <= 0.0 or spec.height_mm <= 0.0 or spec.pitch_mm <= 0.0 or spec.amplitude_mm <= 0.0:
        raise ValueError('width_mm, height_mm, pitch_mm, and amplitude_mm must be positive')
    if spec.grid_u < 5 or spec.grid_v < 5:
        raise ValueError('grid_u and grid_v must be >= 5')

    u = np.linspace(0.0, spec.width_mm, spec.grid_u)
    v = np.linspace(0.0, spec.height_mm, spec.grid_v)
    uu, vv = np.meshgrid(u, v, indexing='ij')
    k = 2.0 * math.pi / spec.pitch_mm

    if spec.pattern == 'knurl':
        # Diamond cross-hatch knurl heightfield in [0, amplitude]
        z = spec.amplitude_mm * 0.5 * (1.0 + np.cos(k * (uu + vv)) * np.cos(k * (uu - vv)))
    elif spec.pattern == 'dimple':
        # Sinusoidal spherical dimples in [0, amplitude]
        s = np.sin(0.5 * k * uu) ** 2 * np.sin(0.5 * k * vv) ** 2
        z = spec.amplitude_mm * s
    else:  # ribbed
        z = spec.amplitude_mm * 0.5 * (1.0 + np.sin(k * uu))

    z_min = float(np.min(z))
    z_max = float(np.max(z))
    z_mean = float(np.mean(z))
    rms = float(np.sqrt(np.mean((z - z_mean) ** 2)))
    added_vol = z_mean * spec.width_mm * spec.height_mm

    return HeightmapTextureResult(
        pattern=spec.pattern,
        grid_shape=(spec.grid_u, spec.grid_v),
        min_z_mm=z_min,
        max_z_mm=z_max,
        peak_to_valley_mm=z_max - z_min,
        rms_height_mm=rms,
        added_volume_mm3=added_vol,
    )


def fit_mesh_patch_to_surface(
    points_xyz: np.ndarray,
    *,
    build_occ_face: bool = False,
) -> MeshPatchFitResult:
    """Fit a quadratic surface z = c0 + c1*x + c2*y + c3*x^2 + c4*x*y + c5*y^2 to 3D points."""
    pts = np.asarray(points_xyz, dtype=float)
    if pts.ndim != 2 or pts.shape[1] != 3 or pts.shape[0] < 6:
        raise ValueError('points_xyz must have shape (N >= 6, 3)')

    x, y, z = pts[:, 0], pts[:, 1], pts[:, 2]
    design = np.column_stack([np.ones_like(x), x, y, x * x, x * y, y * y])
    coeffs, _, _, _ = np.linalg.lstsq(design, z, rcond=None)
    z_hat = design @ coeffs
    err = z - z_hat
    rms = float(np.sqrt(np.mean(err * err)))
    max_err = float(np.max(np.abs(err)))

    quad_norm = float(np.linalg.norm(coeffs[3:]))
    if quad_norm < 1e-6:
        surf_cls = 'plane'
    elif abs(coeffs[3] - coeffs[5]) < 0.1 * max(abs(coeffs[3]), abs(coeffs[5]), 1e-9) and abs(coeffs[4]) < 1e-4:
        surf_cls = 'paraboloid'
    else:
        surf_cls = 'freeform_quadric'

    occ_face = None
    occ_valid = False
    if build_occ_face:
        from OCC.Core.BRepBuilderAPI import BRepBuilderAPI_MakeFace
        from OCC.Core.BRepCheck import BRepCheck_Analyzer
        from OCC.Core.GeomAPI import GeomAPI_PointsToBSplineSurface
        from OCC.Core.gp import gp_Pnt
        from OCC.Core.TColgp import TColgp_Array2OfPnt

        nu, nv = 7, 7
        xs = np.linspace(float(np.min(x)), float(np.max(x)), nu)
        ys = np.linspace(float(np.min(y)), float(np.max(y)), nv)
        arr = TColgp_Array2OfPnt(1, nu, 1, nv)
        for i, xv in enumerate(xs, start=1):
            for j, yv in enumerate(ys, start=1):
                zv = float(
                    coeffs[0] + coeffs[1] * xv + coeffs[2] * yv
                    + coeffs[3] * xv * xv + coeffs[4] * xv * yv + coeffs[5] * yv * yv
                )
                arr.SetValue(i, j, gp_Pnt(float(xv), float(yv), zv))
        bsurf = GeomAPI_PointsToBSplineSurface(arr, 3, 3).Surface()
        occ_face = BRepBuilderAPI_MakeFace(bsurf, 1e-4).Face()
        occ_valid = bool(BRepCheck_Analyzer(occ_face).IsValid())

    return MeshPatchFitResult(
        n_points=int(pts.shape[0]),
        classified_surface=surf_cls,
        coefficients=tuple(float(c) for c in coeffs),
        rms_error_mm=rms,
        max_error_mm=max_err,
        occ_face=occ_face,
        occ_is_valid=occ_valid,
    )


def recognize_features_from_brep(shape: Any) -> FeatureWorksReport:
    """Inspect an OCC B-Rep shape and classify analytic faces into parametric features."""
    from OCC.Core.BRepAdaptor import BRepAdaptor_Surface
    from OCC.Core.BRepGProp import brepgprop
    from OCC.Core.GeomAbs import (
        GeomAbs_Cone,
        GeomAbs_Cylinder,
        GeomAbs_Plane,
        GeomAbs_Sphere,
    )
    from OCC.Core.GProp import GProp_GProps
    from OCC.Core.TopAbs import TopAbs_FACE, TopAbs_REVERSED
    from OCC.Core.TopExp import TopExp_Explorer
    from OCC.Core.TopoDS import topods

    vp = GProp_GProps()
    brepgprop.VolumeProperties(shape, vp)
    vol_mm3 = float(vp.Mass())

    n_plane = n_cyl = n_cone = n_sph = n_other = 0
    feats: list[RecognizedFeature] = []

    exp = TopExp_Explorer(shape, TopAbs_FACE)
    idx = 0
    while exp.More():
        face = topods.Face(exp.Current())
        surf = BRepAdaptor_Surface(face)
        st = surf.GetType()
        sp = GProp_GProps()
        brepgprop.SurfaceProperties(face, sp)
        area = float(sp.Mass())
        idx += 1

        if st == GeomAbs_Plane:
            n_plane += 1
            d = surf.Plane().Axis().Direction()
            feats.append(RecognizedFeature(f'F{idx}_plane', 'planar_face', 'plane', None, area, (d.X(), d.Y(), d.Z())))
        elif st == GeomAbs_Cylinder:
            n_cyl += 1
            cyl = surf.Cylinder()
            d = cyl.Axis().Direction()
            is_hole = face.Orientation() == TopAbs_REVERSED
            kind = 'hole_or_bore' if is_hole else 'boss_or_fillet'
            feats.append(
                RecognizedFeature(f'F{idx}_cyl', kind, 'cylinder', float(cyl.Radius()), area, (d.X(), d.Y(), d.Z()))
            )
        elif st == GeomAbs_Cone:
            n_cone += 1
            cone = surf.Cone()
            d = cone.Axis().Direction()
            feats.append(
                RecognizedFeature(f'F{idx}_cone', 'chamfer_or_taper', 'cone', float(cone.RefRadius()), area, (d.X(), d.Y(), d.Z()))
            )
        elif st == GeomAbs_Sphere:
            n_sph += 1
            sph = surf.Sphere()
            feats.append(
                RecognizedFeature(f'F{idx}_sphere', 'dome_or_blend', 'sphere', float(sph.Radius()), area, (0.0, 0.0, 1.0))
            )
        else:
            n_other += 1
            feats.append(RecognizedFeature(f'F{idx}_freeform', 'freeform_surface', 'other', None, area, (0.0, 0.0, 1.0)))
        exp.Next()

    return FeatureWorksReport(
        n_total_faces=idx,
        n_planar_faces=n_plane,
        n_cylindrical_faces=n_cyl,
        n_conical_faces=n_cone,
        n_spherical_faces=n_sph,
        n_other_faces=n_other,
        volume_mm3=vol_mm3,
        features=tuple(feats),
    )
