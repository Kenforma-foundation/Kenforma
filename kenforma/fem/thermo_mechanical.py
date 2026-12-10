"""
kenforma.fem.thermo_mechanical
==============================
Coupled thermo-mechanical FEM study (thermal expansion ``alpha * delta_T``
coupled to linear-elastic stress). Pure Python at module load — zero ``OCC``
or ``gmsh`` imports.
"""

from __future__ import annotations

from dataclasses import dataclass
import math
from typing import Any, Iterable, Optional

from kenforma.fem.thermal_modal import (
    FixedDisplacementBC,
    FixedTemperatureBC,
    ThermalMaterial,
    _part_name,
    _require_quantity,
    resolve_thermal_material,
)

# Linear coefficient of thermal expansion alpha (1/K)
CTE_PER_K: dict[str, float] = {
    'ALUMINUM_6061_T6': 23.6e-6,
    'STEEL_1018': 11.5e-6,
    'TITANIUM_6AL4V': 8.6e-6,
    'COPPER_C110': 16.5e-6,
}


@dataclass(frozen=True)
class ThermoMechanicalResult:
    """Analytic thermo-mechanical stress/strain verification result."""

    model: str
    delta_t_k: float
    thermal_strain: float
    axial_stress_pa: float
    hoop_stress_inner_pa: Optional[float]
    hoop_stress_outer_pa: Optional[float]
    max_abs_stress_pa: float

    def as_dict(self) -> dict[str, Any]:
        return {
            'model': self.model,
            'delta_t_k': round(self.delta_t_k, 6),
            'thermal_strain': round(self.thermal_strain, 9),
            'axial_stress_pa': round(self.axial_stress_pa, 3),
            'hoop_stress_inner_pa': (
                None if self.hoop_stress_inner_pa is None else round(self.hoop_stress_inner_pa, 3)
            ),
            'hoop_stress_outer_pa': (
                None if self.hoop_stress_outer_pa is None else round(self.hoop_stress_outer_pa, 3)
            ),
            'max_abs_stress_pa': round(self.max_abs_stress_pa, 3),
        }


class ThermoMechanicalStudy:
    """Coupled steady-state thermal + linear-elastic structural FEM study."""

    def __init__(
        self,
        part_or_name: Any,
        *,
        material: ThermalMaterial | str = 'ALUMINUM_6061_T6',
        reference_temperature: Any,
        operating_temperature: Any = None,
        cte_per_k: Optional[float] = None,
        fixed_temperatures: Iterable[FixedTemperatureBC] = (),
        fixed_displacements: Iterable[FixedDisplacementBC] = (),
        mesh_file: str = 'thermo_mechanical.msh',
        name: str = 'thermo_mechanical_study',
    ) -> None:
        self.part_name = _part_name(part_or_name)
        self.material = resolve_thermal_material(material)
        self.reference_temperature_k = _require_quantity(
            reference_temperature, 'kelvin', 'reference_temperature', positive=True
        )
        self.operating_temperature_k = (
            None
            if operating_temperature is None
            else _require_quantity(
                operating_temperature, 'kelvin', 'operating_temperature', positive=True
            )
        )
        if cte_per_k is not None:
            if isinstance(cte_per_k, bool) or not isinstance(cte_per_k, (int, float)) or cte_per_k <= 0.0:
                raise ValueError(f'cte_per_k must be a positive float, got {cte_per_k!r}.')
            self.cte_per_k = float(cte_per_k)
        else:
            self.cte_per_k = CTE_PER_K.get(self.material.name, 12.0e-6)
        self.fixed_temperatures = tuple(fixed_temperatures)
        self.fixed_displacements = tuple(fixed_displacements)
        self.mesh_file = str(mesh_file)
        self.name = str(name)

    def generate_moose_deck(self) -> str:
        """Emit a deterministic MOOSE coupled thermo-mechanical ``.i`` input deck."""
        m = self.material
        t_init = self.operating_temperature_k or self.reference_temperature_k
        t_bcs = ''.join(
            f"  [fixed_T_{i}]\n    type = DirichletBC\n    variable = T\n"
            f"    boundary = '{bc.face}'\n    value = {bc.temperature_k:.6g}\n  []\n"
            for i, bc in enumerate(self.fixed_temperatures)
        )
        u_bcs = ''.join(
            f"  [fix_{i}_{d}]\n    type = DirichletBC\n    variable = disp_{d}\n"
            f"    boundary = '{bc.face}'\n    value = 0.0\n  []\n"
            for i, bc in enumerate(self.fixed_displacements)
            for d in bc.dofs
        )
        vars_blk = ''.join(
            f'  [disp_{d}]\n    order = SECOND\n    family = LAGRANGE\n  []\n'
            for d in ('x', 'y', 'z')
        )
        stress_div = ''.join(
            f'  [tensor_mech_{i}]\n    type = StressDivergenceTensors\n'
            f'    variable = disp_{d}\n    component = {i}\n  []\n'
            for i, d in enumerate(('x', 'y', 'z'))
        )
        return (
            f'# Kenforma Coupled Thermo-Mechanical Study: {self.name} ({self.part_name})\n'
            f"[Mesh]\n  [file]\n    type = FileMeshGenerator\n    file = '{self.mesh_file}'\n  []\n[]\n\n"
            "[GlobalParams]\n  displacements = 'disp_x disp_y disp_z'\n[]\n\n"
            '[Variables]\n'
            f'  [T]\n    family = LAGRANGE\n    order = SECOND\n    initial_condition = {t_init:.6g}\n  []\n'
            f'{vars_blk}[]\n\n'
            '[Kernels]\n'
            '  [heat_conduction]\n    type = HeatConduction\n    variable = T\n  []\n'
            f'{stress_div}[]\n\n'
            '[Materials]\n'
            '  [thermal_props]\n    type = GenericConstantMaterial\n'
            "    prop_names = 'thermal_conductivity specific_heat density'\n"
            f"    prop_values = '{m.thermal_conductivity_w_mk:.6g} "
            f"{m.specific_heat_j_kgk:.6g} {m.density_kg_m3:.6g}'\n  []\n"
            '  [elasticity]\n    type = ComputeIsotropicElasticityTensor\n'
            f'    youngs_modulus = {m.youngs_modulus_pa:.6g}\n'
            f'    poissons_ratio = {m.poissons_ratio:.6g}\n  []\n'
            '  [thermal_expansion]\n    type = ComputeThermalExpansionEigenstrain\n'
            '    temperature = T\n'
            f'    thermal_expansion_coeff = {self.cte_per_k:.6e}\n'
            f'    stress_free_temperature = {self.reference_temperature_k:.6g}\n'
            '    eigenstrain_name = thermal_eigenstrain\n  []\n'
            '  [strain]\n    type = ComputeSmallStrain\n'
            "    eigenstrain_names = 'thermal_eigenstrain'\n  []\n"
            '  [stress]\n    type = ComputeLinearElasticStress\n  []\n'
            '[]\n\n'
            f'[BCs]\n{t_bcs}{u_bcs}[]\n\n'
            '[Executioner]\n  type = Steady\n  solve_type = PJFNK\n'
            "  petsc_options_iname = '-pc_type -pc_hypre_type'\n"
            "  petsc_options_value = 'hypre boomeramg'\n  nl_rel_tol = 1e-10\n[]\n\n"
            '[Outputs]\n  exodus = true\n  csv = true\n[]\n'
        )

    def solve_constrained_bar_analytic(
        self,
        *,
        operating_temperature: Any = None,
    ) -> ThermoMechanicalResult:
        """Exact axially constrained bar thermal stress: ``sigma = -E * alpha * delta_T``."""
        if operating_temperature is not None:
            t_op = _require_quantity(operating_temperature, 'kelvin', 'operating_temperature', positive=True)
        elif self.operating_temperature_k is not None:
            t_op = self.operating_temperature_k
        elif self.fixed_temperatures:
            t_op = self.fixed_temperatures[0].temperature_k
        else:
            raise ValueError('Provide operating_temperature or a FixedTemperatureBC.')
        dt = t_op - self.reference_temperature_k
        eps_th = self.cte_per_k * dt
        sigma = -self.material.youngs_modulus_pa * eps_th
        return ThermoMechanicalResult(
            model='constrained_bar',
            delta_t_k=dt,
            thermal_strain=eps_th,
            axial_stress_pa=sigma,
            hoop_stress_inner_pa=None,
            hoop_stress_outer_pa=None,
            max_abs_stress_pa=abs(sigma),
        )

    def solve_thick_cylinder_analytic(
        self,
        inner_radius: Any,
        outer_radius: Any,
        *,
        t_inner: Any,
        t_outer: Any,
    ) -> ThermoMechanicalResult:
        """Exact steady-state radial thermal-gradient hoop stresses in a thick cylinder."""
        a = _require_quantity(inner_radius, 'meter', 'inner_radius', positive=True)
        b = _require_quantity(outer_radius, 'meter', 'outer_radius', positive=True)
        if b <= a:
            raise ValueError('outer_radius must be strictly greater than inner_radius.')
        ti = _require_quantity(t_inner, 'kelvin', 't_inner', positive=True)
        to = _require_quantity(t_outer, 'kelvin', 't_outer', positive=True)

        dt = ti - to
        E = self.material.youngs_modulus_pa
        nu = self.material.poissons_ratio
        ln_ba = math.log(b / a)
        coeff = (self.cte_per_k * E * dt) / (2.0 * (1.0 - nu) * ln_ba)
        denom = b * b - a * a
        sigma_theta_a = coeff * (1.0 - (2.0 * b * b * ln_ba) / denom)
        sigma_theta_b = coeff * (1.0 - (2.0 * a * a * ln_ba) / denom)
        axial_mid = -E * self.cte_per_k * (0.5 * (ti + to) - self.reference_temperature_k)
        return ThermoMechanicalResult(
            model='thick_walled_cylinder',
            delta_t_k=dt,
            thermal_strain=self.cte_per_k * dt,
            axial_stress_pa=axial_mid,
            hoop_stress_inner_pa=sigma_theta_a,
            hoop_stress_outer_pa=sigma_theta_b,
            max_abs_stress_pa=max(abs(sigma_theta_a), abs(sigma_theta_b)),
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            'study_kind': 'thermo_mechanical',
            'name': self.name,
            'part_name': self.part_name,
            'mesh_file': self.mesh_file,
            'material': self.material.as_dict(),
            'cte_per_k': self.cte_per_k,
            'reference_temperature_k': self.reference_temperature_k,
            'operating_temperature_k': self.operating_temperature_k,
            'fixed_temperatures': [bc.as_dict() for bc in self.fixed_temperatures],
            'fixed_displacements': [bc.as_dict() for bc in self.fixed_displacements],
        }
