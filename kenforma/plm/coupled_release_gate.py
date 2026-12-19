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


def _extract_density_kg_m3(material: Any) -> float | None:
    """Extract positive density in kg/m^3 from a Part.material object if available."""
    for attr in ('density', 'density_kg_m3'):
        raw = getattr(material, attr, None)
        if raw is None:
            continue
        if hasattr(raw, 'to'):
            try:
                val = float(raw.to('kg / m ** 3').magnitude)
                if val > 0.0:
                    return val
            except Exception:
                pass
        if hasattr(raw, 'magnitude'):
            raw = raw.magnitude
        try:
            val = float(raw)
            if val > 0.0:
                return val
        except (TypeError, ValueError):
            pass
    return None


def resolve_release_gate_material(material: Any) -> tuple[str, float, float]:
    """Return ``(brep_material_key, density_kg_m3, stock_usd_per_kg)`` for a Part material."""
    if material is None:
        return ('aluminum_6061', 2700.0, 8.5)
    raw_name = str(getattr(material, 'name', material)).strip().lower()
    explicit_rho = _extract_density_kg_m3(material)

    if 'inconel' in raw_name or '718' in raw_name:
        key, default_rho, stock_rate = 'inconel_718', 8190.0, 65.0
    elif 'titanium' in raw_name or 'ti-6al' in raw_name or 'ti6al' in raw_name or 'ti64' in raw_name:
        key, default_rho, stock_rate = 'titanium_ti64', 4430.0, 55.0
    elif 'stainless' in raw_name or '304' in raw_name or '316' in raw_name:
        key, default_rho, stock_rate = 'steel_304', 8000.0, 6.5
    elif 'steel' in raw_name or '4130' in raw_name or '4140' in raw_name or '1018' in raw_name:
        key, default_rho, stock_rate = 'steel_4130', 7850.0, 3.5
    elif 'cfrp' in raw_name or 'carbon' in raw_name:
        key, default_rho, stock_rate = 'cfrp', 1600.0, 48.0
    else:
        key, default_rho, stock_rate = 'aluminum_6061', 2700.0, 8.5

    return (key, explicit_rho if explicit_rho is not None else default_rho, stock_rate)


def run_live_brep_release_gate(
    shape: Any,
    *,
    part_name: str = 'FlightBracket',
    material: str = 'aluminum_6061',
    density_kg_m3: float | None = None,
    revision: str = 'A',
    unit_cost_usd: float = 125.0,
    policy: ReleaseGatePolicy | None = None,
) -> CoupledReleaseGateReport:
    """Run live OCC B-Rep diagnostics + feature extraction + PLM GO/NO-GO release gate."""
    diag = diagnose_shape(shape)
    feats = extract_live_brep_features(
        shape, part_name=part_name, material=material, density_kg_m3=density_kg_m3
    )
    return evaluate_release_gate_from_features(
        feats,
        has_self_intersection=diag.has_self_intersection,
        revision=revision,
        unit_cost_usd=unit_cost_usd,
        policy=policy,
    )


def run_part_release_gate(
    part: Any,
    *,
    stage: str = 'CDR',
    revision: str = 'A',
    unit_cost_usd: float | None = None,
    max_mass_kg: float | None = None,
    max_carbon_kg: float | None = None,
    use_occ: bool = False,
) -> CoupledReleaseGateReport:
    """Run coupled PLM release gate on a Kenforma Part using its actual material & CNC cost."""
    from kenforma.cam.coupled_cnc_cycle_brep import (
        analyze_brep_cnc_cycle_cost,
        estimate_cnc_cycle_cost,
        resolve_machining_params,
    )
    from kenforma.part._part_convenience_api import _part_envelope_mm, _try_build_occ_shape

    part_name = str(getattr(part, 'name', 'Part'))
    part_mat = getattr(part, 'material', None)
    mat_key, density_kg_m3, stock_usd_per_kg = resolve_release_gate_material(part_mat)
    policy = ReleaseGatePolicy(
        stage=stage,
        max_mass_kg=10.0 if max_mass_kg is None else float(max_mass_kg),
        max_embodied_co2_kg=150.0 if max_carbon_kg is None else float(max_carbon_kg),
    )

    if use_occ:
        shape = _try_build_occ_shape(part)
        diag = diagnose_shape(shape)
        feats = extract_live_brep_features(
            shape, part_name=part_name, material=mat_key, density_kg_m3=density_kg_m3
        )
        has_self_inter = diag.has_self_intersection
        if unit_cost_usd is None:
            cnc = analyze_brep_cnc_cycle_cost(shape, params=resolve_machining_params(part_mat))
            billet_mass_kg = (cnc.part_volume_cm3 + cnc.removed_volume_cm3) * 1e-6 * density_kg_m3
            resolved_cost = round(float(cnc.total_unit_cost_usd) + billet_mass_kg * stock_usd_per_kg, 2)
        else:
            resolved_cost = float(unit_cost_usd)
    else:
        lx, ly, lz = _part_envelope_mm(part)
        vol = lx * ly * lz
        area = 2.0 * (lx * ly + ly * lz + lz * lx)
        mass_kg = vol * 1e-9 * density_kg_m3
        feats = LiveBRepFeatures(
            part_name=part_name,
            material=mat_key,
            is_valid=True,
            volume_mm3=vol,
            surface_area_mm2=area,
            mass_kg=mass_kg,
            bbox_size_mm=(lx, ly, lz),
            center_of_mass_mm=(0.5 * lx, 0.5 * ly, 0.5 * lz),
            planar_face_count=6,
            cylindrical_face_count=0,
            bolt_holes=(),
            bolt_circle_diameter_mm=0.0,
            min_wall_thickness_mm=min(lx, ly, lz),
        )
        has_self_inter = False
        if unit_cost_usd is None:
            billet_vol = (lx + 4.0) * (ly + 4.0) * (lz + 4.0)
            n_feats = len(getattr(part, 'features', ()))
            cnc = estimate_cnc_cycle_cost(
                vol, billet_vol, area, max(0, n_feats - 1), params=resolve_machining_params(part_mat)
            )
            billet_mass_kg = billet_vol * 1e-9 * density_kg_m3
            resolved_cost = round(float(cnc.total_unit_cost_usd) + billet_mass_kg * stock_usd_per_kg, 2)
        else:
            resolved_cost = float(unit_cost_usd)

    return evaluate_release_gate_from_features(
        feats,
        has_self_intersection=has_self_inter,
        revision=revision,
        unit_cost_usd=resolved_cost,
        policy=policy,
    )
