"""
kenforma.features.center_of_mass
================================
Self-registering plugin for ``Part.center_of_mass`` — computes exact
volume, surface area, mass, centroid, and 3x3 principal inertia tensor
via lazy OCC ``GProp_GProps`` / ``brepgprop``.

Pure Python at module load — zero OCC, PyQt6, or OpenGL imports.
"""

from __future__ import annotations

from dataclasses import dataclass
import math
from typing import Optional

import numpy as np

from kenforma.features.registry import FeatureSpec, register_feature


@dataclass(frozen=True)
class MassProperties:
    """Exact B-Rep mass properties in both millimetre and SI units."""

    volume_mm3: float
    volume_m3: float
    surface_area_mm2: float
    surface_area_m2: float
    density_kg_m3: float
    mass_kg: float
    centroid_mm: tuple[float, float, float]
    centroid_m: tuple[float, float, float]
    inertia_tensor_kg_m2: tuple[
        tuple[float, float, float],
        tuple[float, float, float],
        tuple[float, float, float],
    ]
    principal_moments_kg_m2: tuple[float, float, float]

    def to_dict(self) -> dict:
        return {
            'volume_mm3': self.volume_mm3,
            'volume_m3': self.volume_m3,
            'surface_area_mm2': self.surface_area_mm2,
            'surface_area_m2': self.surface_area_m2,
            'density_kg_m3': self.density_kg_m3,
            'mass_kg': self.mass_kg,
            'centroid_mm': list(self.centroid_mm),
            'centroid_m': list(self.centroid_m),
            'inertia_tensor_kg_m2': [list(row) for row in self.inertia_tensor_kg_m2],
            'principal_moments_kg_m2': list(self.principal_moments_kg_m2),
        }


def compute_mass_properties(
    shape, *, density_kg_m3: float = 2700.0,
) -> MassProperties:
    """Compute exact mass properties of an OCC shape (model millimetres)."""
    from OCC.Core.BRepGProp import brepgprop
    from OCC.Core.GProp import GProp_GProps

    rho = float(density_kg_m3)
    if not math.isfinite(rho) or rho <= 0.0:
        raise ValueError(f'density_kg_m3 must be positive and finite, got {density_kg_m3!r}')

    vprops = GProp_GProps()
    brepgprop.VolumeProperties(shape, vprops)
    sprops = GProp_GProps()
    brepgprop.SurfaceProperties(shape, sprops)

    vol_mm3 = float(vprops.Mass())
    vol_m3 = vol_mm3 * 1e-9
    area_mm2 = float(sprops.Mass())
    area_m2 = area_mm2 * 1e-6
    mass_kg = rho * vol_m3

    com = vprops.CentreOfMass()
    c_mm = (float(com.X()), float(com.Y()), float(com.Z()))
    c_m = (c_mm[0] * 1e-3, c_mm[1] * 1e-3, c_mm[2] * 1e-3)

    # OCC MatrixOfInertia is unit-density in mm^5 about the centroid -> kg*m^2
    mat = vprops.MatrixOfInertia()
    scale = rho * 1e-15
    I_arr = np.array([
        [mat.Value(1, 1) * scale, mat.Value(1, 2) * scale, mat.Value(1, 3) * scale],
        [mat.Value(2, 1) * scale, mat.Value(2, 2) * scale, mat.Value(2, 3) * scale],
        [mat.Value(3, 1) * scale, mat.Value(3, 2) * scale, mat.Value(3, 3) * scale],
    ], dtype=np.float64)
    # Symmetrize tiny floating-point asymmetry before eigendecomposition
    I_sym = 0.5 * (I_arr + I_arr.T)
    eigs = np.linalg.eigvalsh(I_sym)
    tensor_tuple = (
        (float(I_sym[0, 0]), float(I_sym[0, 1]), float(I_sym[0, 2])),
        (float(I_sym[1, 0]), float(I_sym[1, 1]), float(I_sym[1, 2])),
        (float(I_sym[2, 0]), float(I_sym[2, 1]), float(I_sym[2, 2])),
    )
    return MassProperties(
        volume_mm3=vol_mm3,
        volume_m3=vol_m3,
        surface_area_mm2=area_mm2,
        surface_area_m2=area_m2,
        density_kg_m3=rho,
        mass_kg=mass_kg,
        centroid_mm=c_mm,
        centroid_m=c_m,
        inertia_tensor_kg_m2=tensor_tuple,
        principal_moments_kg_m2=(float(eigs[0]), float(eigs[1]), float(eigs[2])),
    )


def center_of_mass(
    self,
    *,
    density: Optional[float] = None,
    name: Optional[str] = None,
):
    """Register a center-of-mass / mass-properties reference feature.

    Parameters
    ----------
    density : float, optional
        Material density in ``kg/m^3`` (defaults to ``part.material.density``
        or 2700.0 kg/m^3).
    name : str, optional
        Feature name (defaults to ``CenterOfMass1``, ...).
    """
    from kenforma.part import FeatureNode

    if density is None:
        mat = getattr(self, '_material', None)
        rho = float(getattr(mat, 'density', 2700.0) or 2700.0)
    else:
        if isinstance(density, bool) or not isinstance(density, (int, float)):
            raise TypeError(
                f'Part.center_of_mass(density=...) must be a positive number '
                f'in kg/m^3, got {type(density).__name__}'
            )
        rho = float(density)
        if not math.isfinite(rho) or rho <= 0.0:
            raise ValueError('Part.center_of_mass(density=...) must be > 0 and finite')

    if name is None:
        existing = sum(1 for f in self._features if f.kind == 'center_of_mass')
        feature_name = f'CenterOfMass{existing + 1}'
    else:
        feature_name = str(name)

    node = FeatureNode(
        name=feature_name,
        kind='center_of_mass',
        params={'density_kg_m3': rho},
    )
    return self._register_feature(node)


def propagate_center_of_mass(reg, node, part) -> None:
    """Reference point feature — does not create solid faces."""
    pass


def eval_center_of_mass(evaluator, node, params, current_solid):
    """Lazy-OCC evaluator computing exact MassProperties on *current_solid*."""
    from kenforma.export._step.errors import FeatureBuildError

    if current_solid is None:
        raise FeatureBuildError(
            f"'{node.name}': center_of_mass requires an existing solid.",
            feature=node.name,
        )
    mp = compute_mass_properties(
        current_solid, density_kg_m3=float(params.get('density_kg_m3', 2700.0)))
    store = getattr(evaluator, '_mass_properties', None)
    if store is None:
        store = {}
        evaluator._mass_properties = store
    store[node.name] = mp
    params['mass_properties'] = mp.to_dict()
    return current_solid


CENTER_OF_MASS_SPEC = register_feature(FeatureSpec(
    kind='center_of_mass',
    part_method='center_of_mass',
    part_builder=center_of_mass,
    propagate=propagate_center_of_mass,
    occ_eval='kenforma.features.center_of_mass:eval_center_of_mass',
    format_spec_shipped=True,
))
