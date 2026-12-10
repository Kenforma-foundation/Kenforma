"""
kenforma.fem.nonlinear_buckling
===============================
Nonlinear static (large-deformation J2 bilinear elastoplasticity) and linear
eigenvalue buckling FEM studies. Pure Python at module load — zero ``OCC`` or
``gmsh`` imports.
"""

from __future__ import annotations

from dataclasses import dataclass
import math
from typing import Any, Iterable, Optional

from kenforma.fem.thermal_modal import (
    FixedDisplacementBC,
    ThermalMaterial,
    _face_name,
    _part_name,
    _require_quantity,
    resolve_thermal_material,
)

# Typical 0.2% offset yield strengths (Pa)
YIELD_STRENGTH_PA: dict[str, float] = {
    'ALUMINUM_6061_T6': 276.0e6,
    'STEEL_1018': 370.0e6,
    'TITANIUM_6AL4V': 880.0e6,
    'COPPER_C110': 250.0e6,
}

# Euler column effective-length factors K
BUCKLING_K_FACTORS: dict[str, float] = {
    'pinned_pinned': 1.0,
    'fixed_free': 2.0,
    'fixed_fixed': 0.5,
    'fixed_pinned': 0.7,
}


@dataclass(frozen=True)
class SurfaceTractionBC:
    """Prescribed surface pressure/traction boundary condition (Pa)."""

    face: str
    pressure_pa: float
    direction: tuple[float, float, float] = (0.0, 0.0, -1.0)

    def __init__(
        self,
        face: Any,
        pressure: Any,
        *,
        direction: tuple[float, float, float] = (0.0, 0.0, -1.0),
    ) -> None:
        object.__setattr__(self, 'face', _face_name(face, 'SurfaceTractionBC'))
        p_pa = _require_quantity(pressure, 'pascal', 'SurfaceTractionBC.pressure')
        if len(direction) != 3:
            raise ValueError('SurfaceTractionBC.direction must be a 3-tuple.')
        norm = math.sqrt(sum(float(c) ** 2 for c in direction))
        if norm <= 0.0:
            raise ValueError('SurfaceTractionBC.direction must be non-zero.')
        unit_dir = tuple(float(c) / norm for c in direction)
        object.__setattr__(self, 'pressure_pa', p_pa)
        object.__setattr__(self, 'direction', unit_dir)

    def as_dict(self) -> dict[str, Any]:
        return {
            'kind': 'surface_traction',
            'face': self.face,
            'pressure_pa': self.pressure_pa,
            'direction': [round(c, 6) for c in self.direction],
        }


# ── Nonlinear Static (Elastoplasticity) Study ────────────────────────────────

@dataclass(frozen=True)
class ElastoplasticResult:
    """Exact 1-D uniaxial J2 bilinear elastoplastic verification result."""

    applied_strain: float
    yield_strain: float
    plastic_strain: float
    stress_pa: float
    yielded: bool
    safety_factor: float

    def as_dict(self) -> dict[str, Any]:
        return {
            'applied_strain': round(self.applied_strain, 9),
            'yield_strain': round(self.yield_strain, 9),
            'plastic_strain': round(self.plastic_strain, 9),
            'stress_pa': round(self.stress_pa, 3),
            'yielded': self.yielded,
            'safety_factor': (
                None if not math.isfinite(self.safety_factor) else round(self.safety_factor, 6)
            ),
        }


class NonlinearStaticStudy:
    """Large-deformation (FINITE strain) J2 bilinear elastoplastic FEM study."""

    def __init__(
        self,
        part_or_name: Any,
        *,
        material: ThermalMaterial | str = 'ALUMINUM_6061_T6',
        yield_strength: Any = None,
        hardening_modulus: Any = None,
        n_load_steps: int = 10,
        fixed_displacements: Iterable[FixedDisplacementBC] = (),
        tractions: Iterable[SurfaceTractionBC] = (),
        mesh_file: str = 'nonlinear_static.msh',
        name: str = 'nonlinear_static_study',
    ) -> None:
        if isinstance(n_load_steps, bool) or not isinstance(n_load_steps, int) or n_load_steps < 1:
            raise ValueError(f'n_load_steps must be an int >= 1, got {n_load_steps!r}.')
        self.part_name = _part_name(part_or_name)
        self.material = resolve_thermal_material(material)
        self.yield_strength_pa = (
            YIELD_STRENGTH_PA.get(self.material.name, 250.0e6)
            if yield_strength is None
            else _require_quantity(yield_strength, 'pascal', 'yield_strength', positive=True)
        )
        self.hardening_modulus_pa = (
            0.05 * self.material.youngs_modulus_pa
            if hardening_modulus is None
            else _require_quantity(hardening_modulus, 'pascal', 'hardening_modulus')
        )
        if self.hardening_modulus_pa < 0.0:
            raise ValueError('hardening_modulus must be >= 0.')
        self.n_load_steps = n_load_steps
        self.fixed_displacements = tuple(fixed_displacements)
        self.tractions = tuple(tractions)
        self.mesh_file = str(mesh_file)
        self.name = str(name)

    def generate_moose_deck(self) -> str:
        """Emit a deterministic MOOSE finite-strain J2 elastoplastic ``.i`` deck."""
        m = self.material
        dt = 1.0 / self.n_load_steps
        vars_blk = ''.join(
            f'  [disp_{d}]\n    order = SECOND\n    family = LAGRANGE\n  []\n'
            for d in ('x', 'y', 'z')
        )
        kernels = ''.join(
            f'  [tensor_mech_{i}]\n    type = StressDivergenceTensors\n'
            f'    variable = disp_{d}\n    component = {i}\n    use_displaced_mesh = true\n  []\n'
            for i, d in enumerate(('x', 'y', 'z'))
        )
        bcs = ''.join(
            f"  [fix_{i}_{d}]\n    type = DirichletBC\n    variable = disp_{d}\n"
            f"    boundary = '{bc.face}'\n    value = 0.0\n  []\n"
            for i, bc in enumerate(self.fixed_displacements)
            for d in bc.dofs
        )
        bcs += ''.join(
            f"  [trac_{i}_{comp}]\n    type = FunctionNeumannBC\n    variable = disp_{comp}\n"
            f"    boundary = '{bc.face}'\n    function = 'ramp_fn'\n  []\n"
            for i, bc in enumerate(self.tractions)
            for comp, dc in zip(('x', 'y', 'z'), bc.direction)
            if abs(dc) > 1e-12
        )
        return (
            f'# Kenforma Nonlinear Static Elastoplastic Study: {self.name} ({self.part_name})\n'
            f"[Mesh]\n  [file]\n    type = FileMeshGenerator\n    file = '{self.mesh_file}'\n  []\n[]\n\n"
            "[GlobalParams]\n  displacements = 'disp_x disp_y disp_z'\n  strain = FINITE\n[]\n\n"
            f'[Variables]\n{vars_blk}[]\n\n'
            f'[Kernels]\n{kernels}[]\n\n'
            "[Functions]\n  [ramp_fn]\n    type = ParsedFunction\n    expression = 't'\n  []\n[]\n\n"
            '[Materials]\n'
            '  [elasticity]\n    type = ComputeIsotropicElasticityTensor\n'
            f'    youngs_modulus = {m.youngs_modulus_pa:.6g}\n'
            f'    poissons_ratio = {m.poissons_ratio:.6g}\n  []\n'
            '  [strain]\n    type = ComputeFiniteStrain\n  []\n'
            '  [j2_plasticity]\n    type = IsotropicPlasticityStressUpdate\n'
            f'    yield_stress = {self.yield_strength_pa:.6g}\n'
            f'    hardening_constant = {self.hardening_modulus_pa:.6g}\n  []\n'
            '  [stress]\n    type = ComputeMultipleInelasticStress\n'
            "    inelastic_models = 'j2_plasticity'\n  []\n"
            '[]\n\n'
            f'[BCs]\n{bcs}[]\n\n'
            '[Executioner]\n  type = Transient\n  solve_type = NEWTON\n'
            f'  start_time = 0.0\n  end_time = 1.0\n  dt = {dt:.6g}\n'
            '  nl_rel_tol = 1e-8\n  nl_abs_tol = 1e-10\n[]\n\n'
            '[Outputs]\n  exodus = true\n  csv = true\n[]\n'
        )

    def solve_uniaxial_elastoplastic(
        self,
        *,
        applied_strain: Optional[float] = None,
        applied_force: Any = None,
        cross_section_area: Any = None,
    ) -> ElastoplasticResult:
        """Exact uniaxial J2 bilinear elastoplastic stress/strain verifier."""
        E = self.material.youngs_modulus_pa
        sy = self.yield_strength_pa
        H = self.hardening_modulus_pa
        eps_y = sy / E

        if applied_strain is not None:
            if isinstance(applied_strain, bool) or not isinstance(applied_strain, (int, float)) or applied_strain < 0.0:
                raise ValueError(f'applied_strain must be a non-negative float, got {applied_strain!r}.')
            eps = float(applied_strain)
            if eps <= eps_y:
                sigma = E * eps
                eps_p = 0.0
                yielded = False
            else:
                e_tan = (E * H) / (E + H) if H > 0.0 else 0.0
                sigma = sy + e_tan * (eps - eps_y)
                eps_p = (sigma - sy) / H if H > 0.0 else (eps - eps_y)
                yielded = True
        elif applied_force is not None and cross_section_area is not None:
            F = _require_quantity(applied_force, 'newton', 'applied_force')
            A = _require_quantity(cross_section_area, 'meter ** 2', 'cross_section_area', positive=True)
            sigma = abs(F) / A
            if sigma <= sy:
                eps = sigma / E
                eps_p = 0.0
                yielded = False
            else:
                if H <= 0.0:
                    raise ValueError('Perfectly plastic material (H=0) cannot sustain stress > yield_strength.')
                eps_p = (sigma - sy) / H
                eps = sigma / E + eps_p
                yielded = True
        else:
            raise ValueError('Provide either applied_strain or (applied_force and cross_section_area).')

        sf = float('inf') if sigma <= 0.0 else sy / sigma
        return ElastoplasticResult(
            applied_strain=eps,
            yield_strain=eps_y,
            plastic_strain=eps_p,
            stress_pa=sigma,
            yielded=yielded,
            safety_factor=sf,
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            'study_kind': 'nonlinear_static',
            'name': self.name,
            'part_name': self.part_name,
            'mesh_file': self.mesh_file,
            'material': self.material.as_dict(),
            'yield_strength_pa': self.yield_strength_pa,
            'hardening_modulus_pa': self.hardening_modulus_pa,
            'n_load_steps': self.n_load_steps,
            'fixed_displacements': [bc.as_dict() for bc in self.fixed_displacements],
            'tractions': [bc.as_dict() for bc in self.tractions],
        }


# ── Linear Eigenvalue Buckling Study ─────────────────────────────────────────

@dataclass(frozen=True)
class BucklingResult:
    """Exact Euler column buckling critical loads and load factors."""

    end_condition: str
    k_factor: float
    n_modes: int
    applied_load_n: float
    critical_loads_n: tuple[float, ...]
    load_factors: tuple[float, ...]
    buckles: bool

    def as_dict(self) -> dict[str, Any]:
        return {
            'end_condition': self.end_condition,
            'k_factor': self.k_factor,
            'n_modes': self.n_modes,
            'applied_load_n': round(self.applied_load_n, 6),
            'critical_loads_n': [round(p, 6) for p in self.critical_loads_n],
            'load_factors': [round(lam, 6) for lam in self.load_factors],
            'buckles': self.buckles,
        }


class BucklingStudy:
    """Linear eigenvalue structural buckling FEM study."""

    def __init__(
        self,
        part_or_name: Any,
        *,
        material: ThermalMaterial | str = 'STEEL_1018',
        n_modes: int = 4,
        applied_load: Any,
        end_condition: str = 'pinned_pinned',
        fixed_displacements: Iterable[FixedDisplacementBC] = (),
        mesh_file: str = 'buckling.msh',
        name: str = 'buckling_study',
    ) -> None:
        if isinstance(n_modes, bool) or not isinstance(n_modes, int) or n_modes < 1:
            raise ValueError(f'BucklingStudy.n_modes must be an int >= 1, got {n_modes!r}.')
        ec = str(end_condition).strip().lower()
        if ec not in BUCKLING_K_FACTORS:
            raise ValueError(
                f'Unknown end_condition {end_condition!r}; expected {sorted(BUCKLING_K_FACTORS)}.'
            )
        self.part_name = _part_name(part_or_name)
        self.material = resolve_thermal_material(material)
        self.n_modes = n_modes
        self.applied_load_n = _require_quantity(applied_load, 'newton', 'applied_load', positive=True)
        self.end_condition = ec
        self.k_factor = BUCKLING_K_FACTORS[ec]
        self.fixed_displacements = tuple(fixed_displacements)
        self.mesh_file = str(mesh_file)
        self.name = str(name)

    def generate_moose_deck(self) -> str:
        """Emit a deterministic MOOSE linear buckling ``Eigenvalue`` ``.i`` deck."""
        m = self.material
        vars_blk = ''.join(
            f'  [disp_{d}]\n    order = SECOND\n    family = LAGRANGE\n  []\n'
            for d in ('x', 'y', 'z')
        )
        kernels = ''.join(
            f'  [stiff_{i}]\n    type = StressDivergenceTensors\n'
            f'    variable = disp_{d}\n    component = {i}\n  []\n'
            f'  [geom_stiff_{i}]\n    type = Reaction\n'
            f"    variable = disp_{d}\n    extra_vector_tags = 'eigen'\n  []\n"
            for i, d in enumerate(('x', 'y', 'z'))
        )
        bcs = ''.join(
            f"  [fix_{i}_{d}]\n    type = DirichletBC\n    variable = disp_{d}\n"
            f"    boundary = '{bc.face}'\n    value = 0.0\n  []\n"
            for i, bc in enumerate(self.fixed_displacements)
            for d in bc.dofs
        )
        return (
            f'# Kenforma Linear Buckling Study: {self.name} ({self.part_name})\n'
            f'# End condition: {self.end_condition} (K = {self.k_factor}) | Applied load = {self.applied_load_n:.6g} N\n'
            f"[Mesh]\n  [file]\n    type = FileMeshGenerator\n    file = '{self.mesh_file}'\n  []\n[]\n\n"
            "[GlobalParams]\n  displacements = 'disp_x disp_y disp_z'\n[]\n\n"
            f'[Variables]\n{vars_blk}[]\n\n'
            f'[Kernels]\n{kernels}[]\n\n'
            '[Materials]\n'
            '  [elasticity]\n    type = ComputeIsotropicElasticityTensor\n'
            f'    youngs_modulus = {m.youngs_modulus_pa:.6g}\n'
            f'    poissons_ratio = {m.poissons_ratio:.6g}\n  []\n'
            '  [strain]\n    type = ComputeSmallStrain\n  []\n'
            '  [stress]\n    type = ComputeLinearElasticStress\n  []\n'
            '[]\n\n'
            f'[BCs]\n{bcs}[]\n\n'
            '[Executioner]\n  type = Eigenvalue\n  solve_type = PJFNK\n'
            f'  n_eigen_pairs = {self.n_modes}\n  which_eigen_pairs = SMALLEST_MAGNITUDE\n[]\n\n'
            '[VectorPostprocessors]\n  [eigenvalues]\n    type = Eigenvalues\n'
            '    inverse_eigenvalue = false\n  []\n[]\n\n'
            '[Outputs]\n  exodus = true\n  csv = true\n[]\n'
        )

    def solve_euler_column_analytic(
        self,
        length: Any,
        *,
        second_moment_of_area: Any = None,
        width: Any = None,
        height: Any = None,
    ) -> BucklingResult:
        """Exact Euler critical buckling loads ``P_cr = n^2 * pi^2 * E * I / (K * L)^2``."""
        L = _require_quantity(length, 'meter', 'length', positive=True)
        if second_moment_of_area is not None:
            I_m4 = _require_quantity(second_moment_of_area, 'meter ** 4', 'second_moment_of_area', positive=True)
        elif width is not None and height is not None:
            w = _require_quantity(width, 'meter', 'width', positive=True)
            h = _require_quantity(height, 'meter', 'height', positive=True)
            I_m4 = min(w * (h ** 3), h * (w ** 3)) / 12.0
        else:
            raise ValueError('Provide either second_moment_of_area or both width and height.')

        E = self.material.youngs_modulus_pa
        p_cr_1 = (math.pi ** 2) * E * I_m4 / ((self.k_factor * L) ** 2)
        p_crs = tuple((n * n) * p_cr_1 for n in range(1, self.n_modes + 1))
        lambdas = tuple(p / self.applied_load_n for p in p_crs)
        return BucklingResult(
            end_condition=self.end_condition,
            k_factor=self.k_factor,
            n_modes=self.n_modes,
            applied_load_n=self.applied_load_n,
            critical_loads_n=p_crs,
            load_factors=lambdas,
            buckles=lambdas[0] <= 1.0,
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            'study_kind': 'linear_buckling',
            'name': self.name,
            'part_name': self.part_name,
            'mesh_file': self.mesh_file,
            'material': self.material.as_dict(),
            'n_modes': self.n_modes,
            'applied_load_n': self.applied_load_n,
            'end_condition': self.end_condition,
            'k_factor': self.k_factor,
            'fixed_displacements': [bc.as_dict() for bc in self.fixed_displacements],
        }
