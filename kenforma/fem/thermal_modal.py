"""
kenforma.fem.thermal_modal
==========================
Steady-state thermal conduction/convection and modal natural-frequency studies
for Kenforma parts (pure Python at module load — zero ``OCC``/``gmsh`` imports).
"""

from __future__ import annotations

from dataclasses import dataclass
import math
from typing import Any, Iterable, Optional

# Exact Euler-Bernoulli cantilever eigenvalues (beta_n * L) for n = 1..5
_CANTILEVER_BETA_L: tuple[float, ...] = (
    1.875104068711961,
    4.694091132974174,
    7.854757438237613,
    10.995540734875467,
    14.137168391046470,
)


def _require_quantity(val: Any, unit: str, arg_name: str, *, positive: bool = False) -> float:
    """Convert strict Pint Quantity to target unit; refuse bare numbers."""
    if isinstance(val, (int, float, bool)) or not hasattr(val, 'to'):
        raise TypeError(
            f'{arg_name} requires a Pint Quantity (convertible to {unit}), got {type(val).__name__}.'
        )
    try:
        mag = float(val.to(unit).magnitude)
    except Exception as exc:
        raise TypeError(f'{arg_name} must be convertible to {unit!r}, got {val!r}.') from exc
    if not math.isfinite(mag):
        raise ValueError(f'{arg_name} must be finite, got {val!r}.')
    if positive and mag <= 0.0:
        raise ValueError(f'{arg_name} must be > 0, got {val!r}.')
    return mag


def _face_name(face: Any, label: str) -> str:
    fid = face.strip() if isinstance(face, str) else str(getattr(face, 'identifier', '') or '').strip()
    if not fid:
        raise ValueError(f'{label}: face must be a non-empty NamedFace or string.')
    return fid


def _part_name(part_or_name: Any) -> str:
    if isinstance(part_or_name, str):
        return part_or_name
    return str(getattr(part_or_name, 'name', '') or getattr(part_or_name, '_name', 'part'))


# ── Material Presets ─────────────────────────────────────────────────────────

@dataclass(frozen=True)
class ThermalMaterial:
    """Isotropic thermal + linear-elastic material constants (SI)."""

    name: str
    thermal_conductivity_w_mk: float
    specific_heat_j_kgk: float
    density_kg_m3: float
    youngs_modulus_pa: float
    poissons_ratio: float

    def as_dict(self) -> dict[str, Any]:
        return {
            'name': self.name,
            'thermal_conductivity_w_mk': self.thermal_conductivity_w_mk,
            'specific_heat_j_kgk': self.specific_heat_j_kgk,
            'density_kg_m3': self.density_kg_m3,
            'youngs_modulus_pa': self.youngs_modulus_pa,
            'poissons_ratio': self.poissons_ratio,
        }


ALUMINUM_6061_T6 = ThermalMaterial('ALUMINUM_6061_T6', 167.0, 896.0, 2700.0, 68.9e9, 0.33)
STEEL_1018 = ThermalMaterial('STEEL_1018', 51.9, 486.0, 7870.0, 205.0e9, 0.29)
TITANIUM_6AL4V = ThermalMaterial('TITANIUM_6AL4V', 6.7, 526.3, 4430.0, 113.8e9, 0.342)
COPPER_C110 = ThermalMaterial('COPPER_C110', 388.0, 385.0, 8940.0, 117.0e9, 0.34)

THERMAL_MATERIALS: dict[str, ThermalMaterial] = {
    'ALUMINUM_6061_T6': ALUMINUM_6061_T6,
    'STEEL_1018': STEEL_1018,
    'TITANIUM_6AL4V': TITANIUM_6AL4V,
    'COPPER_C110': COPPER_C110,
}


def resolve_thermal_material(material: ThermalMaterial | str) -> ThermalMaterial:
    if isinstance(material, ThermalMaterial):
        return material
    if not isinstance(material, str) or not material.strip():
        raise TypeError('material must be a ThermalMaterial or preset name string.')
    key = material.strip().upper().replace(' ', '_').replace('-', '_')
    if key not in THERMAL_MATERIALS:
        raise KeyError(
            f'Unknown thermal material {material!r}; available: {sorted(THERMAL_MATERIALS)}.'
        )
    return THERMAL_MATERIALS[key]


# ── Thermal Boundary Conditions & Study ──────────────────────────────────────

@dataclass(frozen=True)
class FixedTemperatureBC:
    """Dirichlet fixed-temperature boundary condition on a named face."""

    face: str
    temperature_k: float

    def __init__(self, face: Any, temperature: Any) -> None:
        object.__setattr__(self, 'face', _face_name(face, 'FixedTemperatureBC'))
        t_k = _require_quantity(temperature, 'kelvin', 'FixedTemperatureBC.temperature', positive=True)
        object.__setattr__(self, 'temperature_k', t_k)

    def as_dict(self) -> dict[str, Any]:
        return {'kind': 'fixed_temperature', 'face': self.face, 'temperature_k': self.temperature_k}


@dataclass(frozen=True)
class HeatFluxBC:
    """Neumann prescribed surface heat flux boundary condition (W/m^2)."""

    face: str
    flux_w_m2: float

    def __init__(self, face: Any, flux: Any) -> None:
        object.__setattr__(self, 'face', _face_name(face, 'HeatFluxBC'))
        q = _require_quantity(flux, 'watt / meter ** 2', 'HeatFluxBC.flux')
        object.__setattr__(self, 'flux_w_m2', q)

    def as_dict(self) -> dict[str, Any]:
        return {'kind': 'heat_flux', 'face': self.face, 'flux_w_m2': self.flux_w_m2}


@dataclass(frozen=True)
class ConvectionBC:
    """Robin convective heat-transfer boundary condition (h, T_ambient)."""

    face: str
    h_w_m2k: float
    ambient_temperature_k: float

    def __init__(self, face: Any, h: Any, ambient_temperature: Any) -> None:
        object.__setattr__(self, 'face', _face_name(face, 'ConvectionBC'))
        h_val = _require_quantity(h, 'watt / (meter ** 2 * kelvin)', 'ConvectionBC.h', positive=True)
        t_amb = _require_quantity(
            ambient_temperature, 'kelvin', 'ConvectionBC.ambient_temperature', positive=True
        )
        object.__setattr__(self, 'h_w_m2k', h_val)
        object.__setattr__(self, 'ambient_temperature_k', t_amb)

    def as_dict(self) -> dict[str, Any]:
        return {
            'kind': 'convection',
            'face': self.face,
            'h_w_m2k': self.h_w_m2k,
            'ambient_temperature_k': self.ambient_temperature_k,
        }


@dataclass(frozen=True)
class InternalHeatGeneration:
    """Volumetric internal heat generation source (W/m^3)."""

    power_density_w_m3: float
    block: str = 'all'

    def __init__(self, power_density: Any, *, block: str = 'all') -> None:
        p = _require_quantity(power_density, 'watt / meter ** 3', 'InternalHeatGeneration.power_density')
        object.__setattr__(self, 'power_density_w_m3', p)
        object.__setattr__(self, 'block', str(block or 'all'))

    def as_dict(self) -> dict[str, Any]:
        return {
            'kind': 'internal_heat_generation',
            'power_density_w_m3': self.power_density_w_m3,
            'block': self.block,
        }


@dataclass(frozen=True)
class ThermalAnalyticResult:
    """Exact 1-D steady-state thermal conduction/convection solution."""

    t_min_k: float
    t_max_k: float
    delta_t_k: float
    heat_flux_w_m2: float
    total_heat_rate_w: Optional[float]
    thermal_resistance_k_m2_per_w: float

    def as_dict(self) -> dict[str, Any]:
        return {
            't_min_k': round(self.t_min_k, 6),
            't_max_k': round(self.t_max_k, 6),
            'delta_t_k': round(self.delta_t_k, 6),
            'heat_flux_w_m2': round(self.heat_flux_w_m2, 6),
            'total_heat_rate_w': (
                None if self.total_heat_rate_w is None else round(self.total_heat_rate_w, 6)
            ),
            'thermal_resistance_k_m2_per_w': round(self.thermal_resistance_k_m2_per_w, 9),
        }


class SteadyStateThermalStudy:
    """Steady-state thermal conduction / convection FEM study."""

    def __init__(
        self,
        part_or_name: Any,
        *,
        material: ThermalMaterial | str = 'ALUMINUM_6061_T6',
        fixed_temperatures: Iterable[FixedTemperatureBC] = (),
        heat_fluxes: Iterable[HeatFluxBC] = (),
        convections: Iterable[ConvectionBC] = (),
        heat_generations: Iterable[InternalHeatGeneration] = (),
        mesh_file: str = 'thermal.msh',
        name: str = 'thermal_study',
    ) -> None:
        self.part_name = _part_name(part_or_name)
        self.material = resolve_thermal_material(material)
        self.fixed_temperatures = tuple(fixed_temperatures)
        self.heat_fluxes = tuple(heat_fluxes)
        self.convections = tuple(convections)
        self.heat_generations = tuple(heat_generations)
        self.mesh_file = str(mesh_file)
        self.name = str(name)
        if not self.fixed_temperatures and not self.convections:
            raise ValueError(
                'SteadyStateThermalStudy requires at least one FixedTemperatureBC '
                'or ConvectionBC for a well-posed steady-state solution.'
            )

    def generate_moose_deck(self) -> str:
        """Emit a deterministic MOOSE ``HeatConduction`` ``.i`` input deck."""
        sources = ''.join(
            f'  [heat_source_{i}]\n    type = HeatSource\n    variable = T\n'
            f'    value = {g.power_density_w_m3:.6g}\n  []\n'
            for i, g in enumerate(self.heat_generations)
        )
        bcs = ''.join(
            f"  [fixed_T_{i}]\n    type = DirichletBC\n    variable = T\n"
            f"    boundary = '{bc.face}'\n    value = {bc.temperature_k:.6g}\n  []\n"
            for i, bc in enumerate(self.fixed_temperatures)
        )
        bcs += ''.join(
            f"  [flux_{i}]\n    type = NeumannBC\n    variable = T\n"
            f"    boundary = '{bc.face}'\n    value = {bc.flux_w_m2:.6g}\n  []\n"
            for i, bc in enumerate(self.heat_fluxes)
        )
        bcs += ''.join(
            f"  [conv_{i}]\n    type = ConvectiveHeatFluxBC\n    variable = T\n"
            f"    boundary = '{bc.face}'\n    heat_transfer_coefficient = {bc.h_w_m2k:.6g}\n"
            f"    T_infinity = {bc.ambient_temperature_k:.6g}\n  []\n"
            for i, bc in enumerate(self.convections)
        )
        m = self.material
        return (
            f'# Kenforma Steady-State Thermal Study: {self.name} ({self.part_name})\n'
            f"[Mesh]\n  [file]\n    type = FileMeshGenerator\n    file = '{self.mesh_file}'\n  []\n[]\n\n"
            '[Variables]\n  [T]\n    family = LAGRANGE\n    order = SECOND\n'
            '    initial_condition = 300.0\n  []\n[]\n\n'
            '[Kernels]\n  [heat_conduction]\n    type = HeatConduction\n    variable = T\n  []\n'
            f'{sources}[]\n\n'
            '[Materials]\n  [thermal_props]\n    type = GenericConstantMaterial\n'
            "    prop_names = 'thermal_conductivity specific_heat density'\n"
            f"    prop_values = '{m.thermal_conductivity_w_mk:.6g} "
            f"{m.specific_heat_j_kgk:.6g} {m.density_kg_m3:.6g}'\n  []\n[]\n\n"
            f'[BCs]\n{bcs}[]\n\n'
            '[Executioner]\n  type = Steady\n  solve_type = PJFNK\n'
            "  petsc_options_iname = '-pc_type -pc_hypre_type'\n"
            "  petsc_options_value = 'hypre boomeramg'\n  nl_rel_tol = 1e-10\n[]\n\n"
            '[Postprocessors]\n'
            '  [T_min]\n    type = NodalExtremeValue\n    variable = T\n    value_type = min\n  []\n'
            '  [T_max]\n    type = NodalExtremeValue\n    variable = T\n    value_type = max\n  []\n'
            '  [T_avg]\n    type = ElementAverageValue\n    variable = T\n  []\n[]\n\n'
            '[Outputs]\n  exodus = true\n  csv = true\n[]\n'
        )

    def solve_1d_analytic(
        self,
        length: Any,
        *,
        cross_section_area: Any = None,
    ) -> ThermalAnalyticResult:
        """Exact 1-D steady-state conduction/convection analytic solution."""
        L = _require_quantity(length, 'meter', 'length', positive=True)
        area_m2 = (
            None
            if cross_section_area is None
            else _require_quantity(cross_section_area, 'meter ** 2', 'cross_section_area', positive=True)
        )
        k = self.material.thermal_conductivity_w_mk
        q_gen = sum(g.power_density_w_m3 for g in self.heat_generations)

        if len(self.fixed_temperatures) >= 2:
            t0 = self.fixed_temperatures[0].temperature_k
            t1 = self.fixed_temperatures[1].temperature_k
            r_total = L / k
            q_flux = (t0 - t1) / r_total
            t_mid = 0.5 * (t0 + t1) + (q_gen * L * L) / (8.0 * k)
            t_min, t_max = min(t0, t1, t_mid), max(t0, t1, t_mid)
        elif self.fixed_temperatures and self.heat_fluxes:
            t0 = self.fixed_temperatures[0].temperature_k
            q_flux = self.heat_fluxes[0].flux_w_m2
            t1 = t0 + (q_flux * L) / k + (q_gen * L * L) / (2.0 * k)
            t_min, t_max, r_total = min(t0, t1), max(t0, t1), L / k
        elif self.fixed_temperatures and self.convections:
            t0 = self.fixed_temperatures[0].temperature_k
            conv = self.convections[0]
            r_total = (L / k) + (1.0 / conv.h_w_m2k)
            q_flux = (t0 - conv.ambient_temperature_k) / r_total
            t_surf = conv.ambient_temperature_k + q_flux / conv.h_w_m2k
            t_min, t_max = min(t0, t_surf), max(t0, t_surf)
        else:
            t_ref = (
                self.fixed_temperatures[0].temperature_k
                if self.fixed_temperatures
                else self.convections[0].ambient_temperature_k
            )
            t_min = t_max = t_ref
            q_flux, r_total = 0.0, L / k

        return ThermalAnalyticResult(
            t_min_k=t_min,
            t_max_k=t_max,
            delta_t_k=t_max - t_min,
            heat_flux_w_m2=q_flux,
            total_heat_rate_w=None if area_m2 is None else q_flux * area_m2,
            thermal_resistance_k_m2_per_w=r_total,
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            'study_kind': 'steady_state_thermal',
            'name': self.name,
            'part_name': self.part_name,
            'mesh_file': self.mesh_file,
            'material': self.material.as_dict(),
            'fixed_temperatures': [bc.as_dict() for bc in self.fixed_temperatures],
            'heat_fluxes': [bc.as_dict() for bc in self.heat_fluxes],
            'convections': [bc.as_dict() for bc in self.convections],
            'heat_generations': [g.as_dict() for g in self.heat_generations],
        }


# ── Modal Natural Frequency Study ────────────────────────────────────────────

@dataclass(frozen=True)
class FixedDisplacementBC:
    """Zero-displacement constraint on a named face for modal analysis."""

    face: str
    dofs: tuple[str, ...] = ('x', 'y', 'z')

    def __init__(self, face: Any, *, dofs: Iterable[str] = ('x', 'y', 'z')) -> None:
        object.__setattr__(self, 'face', _face_name(face, 'FixedDisplacementBC'))
        norm = tuple(str(d).strip().lower() for d in dofs)
        if not norm or any(d not in ('x', 'y', 'z') for d in norm):
            raise ValueError(
                f"FixedDisplacementBC.dofs must be a non-empty subset of ('x','y','z'), got {norm!r}."
            )
        object.__setattr__(self, 'dofs', norm)

    def as_dict(self) -> dict[str, Any]:
        return {'kind': 'fixed_displacement', 'face': self.face, 'dofs': list(self.dofs)}


@dataclass(frozen=True)
class ModalBeamResult:
    """Exact Euler-Bernoulli beam natural frequencies."""

    support: str
    n_modes: int
    frequencies_hz: tuple[float, ...]
    angular_frequencies_rad_s: tuple[float, ...]
    periods_s: tuple[float, ...]

    def as_dict(self) -> dict[str, Any]:
        return {
            'support': self.support,
            'n_modes': self.n_modes,
            'frequencies_hz': [round(f, 6) for f in self.frequencies_hz],
            'angular_frequencies_rad_s': [round(w, 6) for w in self.angular_frequencies_rad_s],
            'periods_s': [round(p, 9) for p in self.periods_s],
        }


class ModalStudy:
    """Linear undamped modal natural-frequency FEM study."""

    def __init__(
        self,
        part_or_name: Any,
        *,
        material: ThermalMaterial | str = 'ALUMINUM_6061_T6',
        n_modes: int = 6,
        fixed_displacements: Iterable[FixedDisplacementBC] = (),
        mesh_file: str = 'modal.msh',
        name: str = 'modal_study',
    ) -> None:
        if isinstance(n_modes, bool) or not isinstance(n_modes, int) or n_modes < 1:
            raise ValueError(f'ModalStudy.n_modes must be an integer >= 1, got {n_modes!r}.')
        self.part_name = _part_name(part_or_name)
        self.material = resolve_thermal_material(material)
        self.n_modes = n_modes
        self.fixed_displacements = tuple(fixed_displacements)
        self.mesh_file = str(mesh_file)
        self.name = str(name)

    def generate_moose_deck(self) -> str:
        """Emit a deterministic MOOSE ``Eigenvalue`` ``.i`` input deck."""
        vars_blk = ''.join(
            f'  [disp_{d}]\n    order = SECOND\n    family = LAGRANGE\n  []\n' for d in ('x', 'y', 'z')
        )
        mass_blk = ''.join(
            f"  [mass_{d}]\n    type = Reaction\n    variable = disp_{d}\n"
            "    extra_vector_tags = 'eigen'\n  []\n"
            for d in ('x', 'y', 'z')
        )
        bcs = ''.join(
            f"  [fix_{i}_{d}]\n    type = DirichletBC\n    variable = disp_{d}\n"
            f"    boundary = '{bc.face}'\n    value = 0.0\n  []\n"
            for i, bc in enumerate(self.fixed_displacements)
            for d in bc.dofs
        )
        m = self.material
        return (
            f'# Kenforma Modal Natural-Frequency Study: {self.name} ({self.part_name})\n'
            f"[Mesh]\n  [file]\n    type = FileMeshGenerator\n    file = '{self.mesh_file}'\n  []\n[]\n\n"
            "[GlobalParams]\n  displacements = 'disp_x disp_y disp_z'\n[]\n\n"
            f'[Variables]\n{vars_blk}[]\n\n'
            f'[Kernels]\n{mass_blk}[]\n\n'
            '[Materials]\n  [elasticity]\n    type = ComputeIsotropicElasticityTensor\n'
            f'    youngs_modulus = {m.youngs_modulus_pa:.6g}\n'
            f'    poissons_ratio = {m.poissons_ratio:.6g}\n  []\n'
            '  [density_mat]\n    type = GenericConstantMaterial\n'
            f"    prop_names = 'density'\n    prop_values = '{m.density_kg_m3:.6g}'\n  []\n[]\n\n"
            f'[BCs]\n{bcs}[]\n\n'
            '[Executioner]\n  type = Eigenvalue\n  solve_type = PJFNK\n'
            f'  n_eigen_pairs = {self.n_modes}\n  which_eigen_pairs = SMALLEST_MAGNITUDE\n[]\n\n'
            '[VectorPostprocessors]\n  [eigenvalues]\n    type = Eigenvalues\n'
            '    inverse_eigenvalue = false\n  []\n[]\n\n'
            '[Outputs]\n  exodus = true\n  csv = true\n[]\n'
        )

    def solve_beam_modes(
        self,
        length: Any,
        width: Any,
        height: Any,
        *,
        support: str = 'cantilever',
    ) -> ModalBeamResult:
        """Exact Euler-Bernoulli beam natural frequencies (bending about width)."""
        if support not in ('cantilever', 'simply_supported'):
            raise ValueError(
                f"support must be 'cantilever' or 'simply_supported', got {support!r}."
            )
        L = _require_quantity(length, 'meter', 'length', positive=True)
        w = _require_quantity(width, 'meter', 'width', positive=True)
        h = _require_quantity(height, 'meter', 'height', positive=True)

        E = self.material.youngs_modulus_pa
        rho = self.material.density_kg_m3
        c = math.sqrt((E * (w * (h ** 3) / 12.0)) / (rho * w * h))

        freqs: list[float] = []
        omegas: list[float] = []
        periods: list[float] = []
        for mode in range(1, self.n_modes + 1):
            if support == 'cantilever':
                beta_l = (
                    _CANTILEVER_BETA_L[mode - 1]
                    if mode <= len(_CANTILEVER_BETA_L)
                    else (mode - 0.5) * math.pi
                )
            else:
                beta_l = mode * math.pi
            omega = ((beta_l / L) ** 2) * c
            freq = omega / (2.0 * math.pi)
            freqs.append(freq)
            omegas.append(omega)
            periods.append(1.0 / freq)

        return ModalBeamResult(
            support=support,
            n_modes=self.n_modes,
            frequencies_hz=tuple(freqs),
            angular_frequencies_rad_s=tuple(omegas),
            periods_s=tuple(periods),
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            'study_kind': 'modal',
            'name': self.name,
            'part_name': self.part_name,
            'mesh_file': self.mesh_file,
            'n_modes': self.n_modes,
            'material': self.material.as_dict(),
            'fixed_displacements': [bc.as_dict() for bc in self.fixed_displacements],
        }
