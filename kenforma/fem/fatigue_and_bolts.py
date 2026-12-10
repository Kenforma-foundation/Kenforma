"""FEM v3: Fatigue S-N Life (Basquin / Goodman / Miner's Rule) & Bolted Joint Engine.

Pure Python + NumPy (zero OCC, PyQt6, OpenGL, or gmsh imports):
- :class:`SNMaterialCurve`, :class:`StressCycleBlock`, :class:`FatigueResult`,
  :func:`analyze_fatigue` — Basquin S-N curve, Goodman / Gerber / Soderberg
  mean-stress corrections, Palmgren-Miner cumulative damage ``D = sum(n_i / N_i)``,
  and infinite-life endurance limit detection.
- :class:`BoltedJointSpec`, :class:`BoltedJointResult`,
  :func:`analyze_bolted_joint` — Shigley/VDI 2230 joint stiffness constant
  ``C = kb / (kb + km)``, bolt load sharing, residual member clamp load,
  separation / proof-yield / friction-slip safety factors with strict Pint
  length validation.
"""

from __future__ import annotations

from dataclasses import dataclass
import math
from typing import Any, Sequence

VALID_CORRECTIONS = ('goodman', 'gerber', 'soderberg')


def _req_len_mm(val: Any, name: str) -> float:
    if isinstance(val, (int, float, bool)) or not hasattr(val, 'to'):
        raise TypeError(f'{name} requires a length Quantity (e.g. 10.0 * mm), got {type(val).__name__}.')
    try:
        out = float(val.to('mm').magnitude)
    except Exception as exc:
        raise TypeError(f'{name} must be a length Quantity: {exc}') from exc
    if not math.isfinite(out) or out <= 0.0:
        raise ValueError(f'{name} must be finite and > 0, got {val!r}.')
    return out


# ---------------------------------------------------------------------------
# 1. Fatigue S-N Life Engine (Basquin + Mean-Stress + Palmgren-Miner)
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class SNMaterialCurve:
    """Basquin S-N material fatigue curve (MPa)."""

    name: str
    sigma_f_prime_mpa: float
    b: float
    endurance_limit_mpa: float
    ultimate_mpa: float
    yield_mpa: float

    def __post_init__(self) -> None:
        if self.sigma_f_prime_mpa <= 0.0 or self.ultimate_mpa <= 0.0 or self.yield_mpa <= 0.0:
            raise ValueError('Strength parameters must be > 0.')
        if self.b >= 0.0:
            raise ValueError(f'Basquin exponent b must be < 0, got {self.b}.')
        if self.endurance_limit_mpa < 0.0:
            raise ValueError('endurance_limit_mpa must be >= 0.')

    @classmethod
    def aluminum_6061_t6(cls) -> SNMaterialCurve:
        return cls('aluminum_6061_t6', 610.0, -0.095, 96.5, 310.0, 276.0)

    @classmethod
    def steel_4140(cls) -> SNMaterialCurve:
        return cls('steel_4140', 1450.0, -0.085, 340.0, 1020.0, 655.0)

    @classmethod
    def titanium_ti6al4v(cls) -> SNMaterialCurve:
        return cls('titanium_ti6al4v', 1680.0, -0.090, 510.0, 950.0, 880.0)

    def cycles_to_failure(self, sigma_ar_mpa: float) -> float:
        """Return Basquin cycles to failure ``N_f`` (``math.inf`` at or below endurance limit)."""
        if sigma_ar_mpa <= self.endurance_limit_mpa:
            return math.inf
        if not math.isfinite(sigma_ar_mpa):
            return 0.5
        ratio = sigma_ar_mpa / self.sigma_f_prime_mpa
        if ratio <= 0.0:
            return math.inf
        return float(0.5 * (ratio ** (1.0 / self.b)))


SN_MATERIALS: dict[str, SNMaterialCurve] = {
    'aluminum_6061_t6': SNMaterialCurve.aluminum_6061_t6(),
    'steel_4140': SNMaterialCurve.steel_4140(),
    'titanium_ti6al4v': SNMaterialCurve.titanium_ti6al4v(),
}


@dataclass(frozen=True)
class StressCycleBlock:
    """One constant-amplitude stress cycle block (MPa)."""

    name: str
    sigma_max_mpa: float
    sigma_min_mpa: float
    applied_cycles: float

    def __post_init__(self) -> None:
        if self.sigma_max_mpa < self.sigma_min_mpa:
            raise ValueError('sigma_max_mpa must be >= sigma_min_mpa.')
        if self.applied_cycles < 0.0 or not math.isfinite(self.applied_cycles):
            raise ValueError('applied_cycles must be finite and >= 0.')

    @property
    def sigma_a_mpa(self) -> float:
        return 0.5 * (self.sigma_max_mpa - self.sigma_min_mpa)

    @property
    def sigma_m_mpa(self) -> float:
        return 0.5 * (self.sigma_max_mpa + self.sigma_min_mpa)


@dataclass(frozen=True)
class CycleBlockFatigueResult:
    """Per-block equivalent stress, Basquin life, and Miner damage fraction."""

    name: str
    sigma_a_mpa: float
    sigma_m_mpa: float
    sigma_ar_mpa: float
    applied_cycles: float
    cycles_to_failure: float
    damage: float
    infinite_life: bool

    def to_dict(self) -> dict[str, Any]:
        return {
            'name': self.name,
            'sigma_a_mpa': round(self.sigma_a_mpa, 4),
            'sigma_m_mpa': round(self.sigma_m_mpa, 4),
            'sigma_ar_mpa': round(self.sigma_ar_mpa, 4) if math.isfinite(self.sigma_ar_mpa) else None,
            'applied_cycles': self.applied_cycles,
            'cycles_to_failure': round(self.cycles_to_failure, 2) if math.isfinite(self.cycles_to_failure) else None,
            'damage': round(self.damage, 8) if math.isfinite(self.damage) else None,
            'infinite_life': self.infinite_life,
        }


@dataclass(frozen=True)
class FatigueResult:
    """Cumulative Palmgren-Miner fatigue analysis summary."""

    material_name: str
    correction: str
    blocks: tuple[CycleBlockFatigueResult, ...]
    total_damage: float
    infinite_life: bool
    failed: bool
    safety_factor: float
    remaining_life_factor: float

    def to_dict(self) -> dict[str, Any]:
        return {
            'material_name': self.material_name,
            'correction': self.correction,
            'total_damage': round(self.total_damage, 8) if math.isfinite(self.total_damage) else None,
            'infinite_life': self.infinite_life,
            'failed': self.failed,
            'safety_factor': round(self.safety_factor, 4) if math.isfinite(self.safety_factor) else None,
            'remaining_life_factor': round(self.remaining_life_factor, 4) if math.isfinite(self.remaining_life_factor) else None,
            'blocks': [b.to_dict() for b in self.blocks],
        }


def _equivalent_reversed_stress(
    sigma_a: float,
    sigma_m: float,
    material: SNMaterialCurve,
    correction: str,
) -> float:
    if sigma_a <= 0.0:
        return 0.0
    sm_pos = max(0.0, sigma_m)
    if correction == 'goodman':
        denom = 1.0 - (sm_pos / material.ultimate_mpa)
    elif correction == 'gerber':
        denom = 1.0 - (sm_pos / material.ultimate_mpa) ** 2
    else:  # soderberg
        denom = 1.0 - (sm_pos / material.yield_mpa)
    if denom <= 0.0:
        return math.inf
    return float(sigma_a / denom)


def analyze_fatigue(
    blocks: Sequence[StressCycleBlock],
    material: SNMaterialCurve | str,
    *,
    correction: str = 'goodman',
) -> FatigueResult:
    """Compute Basquin S-N life and Palmgren-Miner cumulative damage across *blocks*."""
    corr = str(correction).lower()
    if corr not in VALID_CORRECTIONS:
        raise ValueError(f'correction must be one of {VALID_CORRECTIONS}, got {correction!r}.')
    mat = SN_MATERIALS[material] if isinstance(material, str) else material
    if not blocks:
        raise ValueError('blocks must be non-empty.')

    results: list[CycleBlockFatigueResult] = []
    total_d = 0.0
    min_sf = math.inf

    for blk in blocks:
        sa, sm = blk.sigma_a_mpa, blk.sigma_m_mpa
        sar = _equivalent_reversed_stress(sa, sm, mat, corr)
        nf = mat.cycles_to_failure(sar)
        inf_life = math.isinf(nf)
        dmg = 0.0 if inf_life else (blk.applied_cycles / nf if nf > 0.0 else math.inf)
        total_d += dmg
        if sar > 0.0:
            sf_blk = (mat.endurance_limit_mpa / sar) if math.isfinite(sar) else 0.0
            min_sf = min(min_sf, sf_blk)
        results.append(CycleBlockFatigueResult(blk.name, sa, sm, sar, blk.applied_cycles, nf, dmg, inf_life))

    all_inf = all(r.infinite_life for r in results)
    rem_life = (1.0 / total_d) if total_d > 0.0 and math.isfinite(total_d) else (math.inf if total_d == 0.0 else 0.0)
    return FatigueResult(
        material_name=mat.name,
        correction=corr,
        blocks=tuple(results),
        total_damage=total_d,
        infinite_life=all_inf,
        failed=(total_d >= 1.0),
        safety_factor=min_sf,
        remaining_life_factor=rem_life,
    )


# ---------------------------------------------------------------------------
# 2. Bolted Joint Preload / Separation / Friction-Slip Engine
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class BoltedJointSpec:
    """Bolted joint geometry, preload, stiffness, and external load specification."""

    bolt_diameter: Any
    grip_length: Any
    preload_n: float
    external_tensile_n: float = 0.0
    external_shear_n: float = 0.0
    bolt_elastic_modulus_gpa: float = 205.0
    member_elastic_modulus_gpa: float = 205.0
    bolt_proof_strength_mpa: float = 650.0
    friction_coeff: float = 0.2
    n_faying_surfaces: int = 1
    tensile_stress_area_mm2: float | None = None
    bolt_stiffness_n_per_mm: float | None = None
    member_stiffness_n_per_mm: float | None = None

    def __post_init__(self) -> None:
        _req_len_mm(self.bolt_diameter, 'bolt_diameter')
        _req_len_mm(self.grip_length, 'grip_length')
        if self.preload_n <= 0.0 or not math.isfinite(self.preload_n):
            raise ValueError('preload_n must be > 0.')
        if self.external_tensile_n < 0.0 or self.external_shear_n < 0.0:
            raise ValueError('External loads must be >= 0.')
        if self.bolt_elastic_modulus_gpa <= 0.0 or self.member_elastic_modulus_gpa <= 0.0:
            raise ValueError('Elastic moduli must be > 0.')
        if self.bolt_proof_strength_mpa <= 0.0 or self.friction_coeff <= 0.0 or self.n_faying_surfaces < 1:
            raise ValueError('Proof strength, friction_coeff must be > 0 and n_faying_surfaces >= 1.')


@dataclass(frozen=True)
class BoltedJointResult:
    """Result of :func:`analyze_bolted_joint`."""

    bolt_diameter_mm: float
    grip_length_mm: float
    tensile_stress_area_mm2: float
    bolt_stiffness_n_per_mm: float
    member_stiffness_n_per_mm: float
    joint_stiffness_constant_c: float
    preload_n: float
    bolt_load_n: float
    residual_clamp_load_n: float
    joint_separated: bool
    bolt_tensile_stress_mpa: float
    proof_load_n: float
    separation_safety_factor: float
    proof_yield_safety_factor: float
    slip_resistance_n: float
    friction_slip_safety_factor: float
    passed: bool

    def to_dict(self) -> dict[str, Any]:
        return {
            'bolt_diameter_mm': round(self.bolt_diameter_mm, 4),
            'grip_length_mm': round(self.grip_length_mm, 4),
            'joint_stiffness_constant_c': round(self.joint_stiffness_constant_c, 6),
            'bolt_load_n': round(self.bolt_load_n, 2),
            'residual_clamp_load_n': round(self.residual_clamp_load_n, 2),
            'joint_separated': self.joint_separated,
            'bolt_tensile_stress_mpa': round(self.bolt_tensile_stress_mpa, 3),
            'separation_safety_factor': round(self.separation_safety_factor, 4) if math.isfinite(self.separation_safety_factor) else None,
            'proof_yield_safety_factor': round(self.proof_yield_safety_factor, 4),
            'friction_slip_safety_factor': round(self.friction_slip_safety_factor, 4) if math.isfinite(self.friction_slip_safety_factor) else None,
            'passed': self.passed,
        }


def analyze_bolted_joint(spec: BoltedJointSpec) -> BoltedJointResult:
    """Compute joint stiffness constant C, bolt/clamp loads, and separation/proof/slip margins."""
    d_mm = _req_len_mm(spec.bolt_diameter, 'bolt_diameter')
    L_mm = _req_len_mm(spec.grip_length, 'grip_length')
    a_nom = 0.25 * math.pi * d_mm * d_mm
    a_t = float(spec.tensile_stress_area_mm2) if spec.tensile_stress_area_mm2 is not None else (0.78 * a_nom)

    eb_mpa = spec.bolt_elastic_modulus_gpa * 1000.0
    em_mpa = spec.member_elastic_modulus_gpa * 1000.0
    kb = float(spec.bolt_stiffness_n_per_mm) if spec.bolt_stiffness_n_per_mm is not None else (eb_mpa * a_nom / L_mm)
    if spec.member_stiffness_n_per_mm is not None:
        km = float(spec.member_stiffness_n_per_mm)
    else:
        # Shigley symmetric frustum stiffness (30 deg half-apex angle, washer D = 1.5*d)
        num = (1.155 * L_mm + 0.5 * d_mm) * 2.5 * d_mm
        den = (1.155 * L_mm + 2.5 * d_mm) * 0.5 * d_mm
        km = (0.5774 * math.pi * em_mpa * d_mm) / math.log(num / den)

    c = kb / (kb + km)
    fi = spec.preload_n
    p = spec.external_tensile_n
    v = spec.external_shear_n

    f_clamp = fi - (1.0 - c) * p
    separated = f_clamp <= 0.0
    if separated:
        f_clamp_eff = 0.0
        f_bolt = max(fi, p)
    else:
        f_clamp_eff = f_clamp
        f_bolt = fi + c * p

    sigma_b = f_bolt / a_t
    proof_load = spec.bolt_proof_strength_mpa * a_t
    sep_sf = (fi / ((1.0 - c) * p)) if p > 0.0 else math.inf
    proof_sf = proof_load / f_bolt
    slip_res = spec.friction_coeff * spec.n_faying_surfaces * f_clamp_eff
    slip_sf = (slip_res / v) if v > 0.0 else math.inf
    passed = (not separated) and (proof_sf >= 1.0) and (slip_sf >= 1.0)

    return BoltedJointResult(
        bolt_diameter_mm=d_mm,
        grip_length_mm=L_mm,
        tensile_stress_area_mm2=a_t,
        bolt_stiffness_n_per_mm=kb,
        member_stiffness_n_per_mm=km,
        joint_stiffness_constant_c=c,
        preload_n=fi,
        bolt_load_n=f_bolt,
        residual_clamp_load_n=f_clamp_eff,
        joint_separated=separated,
        bolt_tensile_stress_mpa=sigma_b,
        proof_load_n=proof_load,
        separation_safety_factor=sep_sf,
        proof_yield_safety_factor=proof_sf,
        slip_resistance_n=slip_res,
        friction_slip_safety_factor=slip_sf,
        passed=passed,
    )
