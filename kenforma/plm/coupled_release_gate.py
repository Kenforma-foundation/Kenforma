"""Live OCC B-Rep PLM Release Gate: Invariants + DFM + LCA + ERP BOM + FAIR -> GO/NO-GO.

Runs an end-to-end automated hardware release gate directly from a live OCC
``TopoDS_Shape`` (or pre-extracted ``LiveBRepFeatures``):
  - B-Rep topological validity & self-intersection audit
  - Minimum wall thickness DFM gate
  - ISO 14040 embodied carbon LCA budget check
  - ERP/MRP BOM mass & unit cost rollup
  - AS9102C First Article Inspection (FAIR) conformance check
  - SHA-256 tamper-evident CDR release sign-off seal & GO / NO-GO verdict
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import asdict, dataclass
from typing import Any

from kenforma.analysis.geom_engine_bridge import (
    LiveBRepFeatures,
    extract_live_brep_features,
    run_geometry_coupled_analysis,
)
from kenforma.geometry.boolean_healing import diagnose_shape


@dataclass(frozen=True)
class ReleaseGatePolicy:
    """Acceptance thresholds for the automated PLM GO / NO-GO release gate."""

    stage: str = 'CDR'
    min_wall_mm: float = 1.5
    max_mass_kg: float = 10.0
    max_embodied_co2_kg: float = 150.0
    max_unit_cost_usd: float = 500.0
    require_valid_brep: bool = True
    require_zero_self_intersection: bool = True
    require_fair_pass: bool = True

    def __post_init__(self) -> None:
        if self.stage not in ('PDR', 'CDR', 'PRR'):
            raise ValueError(f'stage must be PDR, CDR, or PRR, got {self.stage!r}.')
        if self.min_wall_mm <= 0.0 or self.max_mass_kg <= 0.0 or self.max_embodied_co2_kg <= 0.0:
            raise ValueError('Policy thresholds must be > 0.')


@dataclass(frozen=True)
class GateCheckItem:
    """Single release-gate criterion outcome."""

    gate_id: str
    category: str
    passed: bool
    measured: str
    requirement: str

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class CoupledReleaseGateReport:
    """Complete SHA-256 sealed PLM GO / NO-GO release-gate dossier."""

    part_name: str
    revision: str
    stage: str
    verdict: str
    passed_checks: int
    total_checks: int
    mass_kg: float
    net_co2_kg: float
    unit_cost_usd: float
    checks: tuple[GateCheckItem, ...]
    blockers: tuple[str, ...]
    sha256_seal: str

    def to_dict(self) -> dict[str, Any]:
        data = asdict(self)
        data['checks'] = [c.to_dict() for c in self.checks]
        return data


def _seal_payload(payload: dict[str, Any]) -> str:
    raw = json.dumps(payload, sort_keys=True, separators=(',', ':')).encode('utf-8')
    return hashlib.sha256(raw).hexdigest()


def evaluate_release_gate_from_features(
    features: LiveBRepFeatures,
    *,
    has_self_intersection: bool = False,
    revision: str = 'A',
    unit_cost_usd: float = 125.0,
    policy: ReleaseGatePolicy | None = None,
) -> CoupledReleaseGateReport:
    """Evaluate all PLM release-gate criteria from extracted B-Rep features."""
    pol = policy or ReleaseGatePolicy()
    bundle = run_geometry_coupled_analysis(features, unit_cost_usd=unit_cost_usd)

    checks: list[GateCheckItem] = [
        GateCheckItem(
            gate_id='RG-01',
            category='brep_validity',
            passed=(features.is_valid or not pol.require_valid_brep),
            measured=str(features.is_valid),
            requirement=f'is_valid={pol.require_valid_brep}',
        ),
        GateCheckItem(
            gate_id='RG-02',
            category='self_intersection',
            passed=((not has_self_intersection) or not pol.require_zero_self_intersection),
            measured=f'self_inter={has_self_intersection}',
            requirement='zero self-intersections',
        ),
        GateCheckItem(
            gate_id='RG-03',
            category='dfm_min_wall',
            passed=(features.min_wall_thickness_mm >= pol.min_wall_mm),
            measured=f'{features.min_wall_thickness_mm:.2f} mm',
            requirement=f'>= {pol.min_wall_mm:.2f} mm',
        ),
        GateCheckItem(
            gate_id='RG-04',
            category='mass_budget',
            passed=(features.mass_kg <= pol.max_mass_kg),
            measured=f'{features.mass_kg:.3f} kg',
            requirement=f'<= {pol.max_mass_kg:.3f} kg',
        ),
        GateCheckItem(
            gate_id='RG-05',
            category='lca_carbon',
            passed=(bundle.lca.net_lifecycle_kgco2e <= pol.max_embodied_co2_kg),
            measured=f'{bundle.lca.net_lifecycle_kgco2e:.2f} kgCO2e',
            requirement=f'<= {pol.max_embodied_co2_kg:.2f} kgCO2e',
        ),
        GateCheckItem(
            gate_id='RG-06',
            category='erp_cost',
            passed=(unit_cost_usd <= pol.max_unit_cost_usd),
            measured=f'${unit_cost_usd:.2f}',
            requirement=f'<= ${pol.max_unit_cost_usd:.2f}',
        ),
        GateCheckItem(
            gate_id='RG-07',
            category='as9102_fair',
            passed=(bundle.fair_passed or not pol.require_fair_pass),
            measured=f'fair_passed={bundle.fair_passed}',
            requirement='AS9102 FAIR PASS',
        ),
    ]

    blockers = tuple(f'{c.gate_id} ({c.category}): {c.measured} vs {c.requirement}' for c in checks if not c.passed)
    verdict = 'GO' if not blockers else 'NO-GO'
    n_pass = sum(1 for c in checks if c.passed)

    seal_input = {
        'part_name': features.part_name,
        'revision': revision,
        'stage': pol.stage,
        'verdict': verdict,
        'checks': [c.to_dict() for c in checks],
    }
    return CoupledReleaseGateReport(
        part_name=features.part_name,
        revision=revision,
        stage=pol.stage,
        verdict=verdict,
        passed_checks=n_pass,
        total_checks=len(checks),
        mass_kg=round(features.mass_kg, 5),
        net_co2_kg=round(bundle.lca.net_lifecycle_kgco2e, 4),
        unit_cost_usd=round(unit_cost_usd, 2),
        checks=tuple(checks),
        blockers=blockers,
        sha256_seal=_seal_payload(seal_input),
    )


def run_live_brep_release_gate(
    shape: Any,
    *,
    part_name: str = 'FlightBracket',
    material: str = 'aluminum_6061',
    revision: str = 'A',
    unit_cost_usd: float = 125.0,
    policy: ReleaseGatePolicy | None = None,
) -> CoupledReleaseGateReport:
    """Run live OCC B-Rep diagnostics + feature extraction + PLM GO/NO-GO release gate."""
    diag = diagnose_shape(shape)
    feats = extract_live_brep_features(shape, part_name=part_name, material=material)
    return evaluate_release_gate_from_features(
        feats,
        has_self_intersection=diag.has_self_intersection,
        revision=revision,
        unit_cost_usd=unit_cost_usd,
        policy=policy,
    )
