"""
kenforma.physics
================
Analytical and closed-mesh rigid-body mass properties, principal inertia
tensors, and SE(3) assembly CoG / inertia rollups.
Pure Python + NumPy — zero OCC imports.
"""

from kenforma.physics.mass_properties import (
    ComponentPlacement,
    MassProperties,
    box_mass_properties,
    combine_assembly_mass_properties,
    compute_mesh_mass_properties,
    cylinder_mass_properties,
)

__all__ = [
    'MassProperties',
    'ComponentPlacement',
    'compute_mesh_mass_properties',
    'combine_assembly_mass_properties',
    'box_mass_properties',
    'cylinder_mass_properties',
]
