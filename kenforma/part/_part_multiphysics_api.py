"""Coupled multiphysics & CAM analysis dispatchers for ``Part.analyze()`` and ``kenforma analyze``.

Registers all 12 Sprints 91-150 coupled B-Rep multiphysics/CAM engines with
sensible geometry-derived defaults from the part's envelope/material (or live
OpenCASCADE ``TopoDS_Shape`` when ``use_occ=True``).
"""

from __future__ import annotations

import dataclasses
import math
from typing import Any

from kenforma.part._part_convenience_api import _part_envelope_mm, _try_build_occ_shape

LEGACY_ANALYZE_MODES: tuple[str, ...] = ('dfm', 'bom', 'fair', 'rfq', 'release-gate')

MULTIPHYSICS_MODES: tuple[str, ...] = (
    'creep',
    'bolted_joint',
    'gear_stress',
    'composite_shell',
    'cnc_cycle',
    'radiation',
    'reliability',
    'contact',
    'fracture',
    'conjugate_ht',
    'weld_distortion',
    'emc',
)

ALL_ANALYSIS_MODES: tuple[str, ...] = LEGACY_ANALYZE_MODES + MULTIPHYSICS_MODES


def list_analysis_modes() -> tuple[str, ...]:
    """Return all supported analysis mode names in canonical order."""
    return ALL_ANALYSIS_MODES


def _part_metrics_mm(part: Any) -> tuple[float, float, float, float, float, int]:
    """Return ``(lx, ly, lz, vol_mm3, area_mm2, n_features)`` with positive floors."""
    lx, ly, lz = _part_envelope_mm(part)
    lx, ly, lz = max(float(lx), 1.0), max(float(ly), 1.0), max(float(lz), 1.0)
    vol_mm3 = lx * ly * lz
    area_mm2 = 2.0 * (lx * ly + ly * lz + lz * lx)
    n_features = max(1, len(getattr(part, 'features', ())))
    return lx, ly, lz, vol_mm3, area_mm2, n_features


def _run_creep(part: Any, *, use_occ: bool = False, **kwargs: Any) -> Any:
    from kenforma.fem.coupled_creep_brep import (
        analyze_brep_creep_rupture,
        evaluate_larson_miller_creep,
    )

    lx, ly, lz, _, _, _ = _part_metrics_mm(part)
    axial_force_n = float(kwargs.pop('axial_force_n', 15000.0))
    temperature_c = float(kwargs.pop('temperature_c', 550.0))
    design_life_hours = float(kwargs.pop('design_life_hours', 10000.0))
    if use_occ:
        return analyze_brep_creep_rupture(
            _try_build_occ_shape(part), axial_force_n, temperature_c, design_life_hours, **kwargs
        )
    dims = sorted((lx, ly, lz))
    section_area_mm2 = float(kwargs.pop('section_area_mm2', dims[0] * dims[1]))
    return evaluate_larson_miller_creep(
        section_area_mm2, axial_force_n, temperature_c, design_life_hours, **kwargs
    )


def _run_bolted_joint(part: Any, *, use_occ: bool = False, **kwargs: Any) -> Any:
    from kenforma.fem.coupled_bolted_joint_brep import (
        analyze_brep_bolted_flange,
        evaluate_vdi2230_bolted_joint,
    )

    lx, ly, lz, _, _, _ = _part_metrics_mm(part)
    axial_load_n = float(kwargs.pop('external_axial_load_n', 10000.0))
    shear_load_n = float(kwargs.pop('external_shear_load_n', 2500.0))
    if use_occ:
        return analyze_brep_bolted_flange(
            _try_build_occ_shape(part), axial_load_n, shear_load_n, **kwargs
        )
    clamp_mm = float(kwargs.pop('clamp_thickness_mm', min(lx, ly, lz)))
    bolt_count = int(kwargs.pop('bolt_count', 4))
    return evaluate_vdi2230_bolted_joint(clamp_mm, bolt_count, axial_load_n, shear_load_n, **kwargs)


def _run_gear_stress(part: Any, *, use_occ: bool = False, **kwargs: Any) -> Any:
    from kenforma.toolbox.coupled_gear_stress_brep import (
        analyze_brep_gear_stress,
        evaluate_agma_gear_stress,
    )

    lx, ly, lz, _, _, _ = _part_metrics_mm(part)
    torque_nm = float(kwargs.pop('torque_nm', 120.0))
    teeth = int(kwargs.pop('teeth', 24))
    if use_occ:
        return analyze_brep_gear_stress(_try_build_occ_shape(part), torque_nm, teeth, **kwargs)
    pitch_d = max(lx, ly, 24.0)
    module_mm = float(kwargs.pop('module_mm', max(1.0, pitch_d / max(teeth, 8))))
    face_width_mm = float(kwargs.pop('face_width_mm', max(5.0, min(lx, ly, lz))))
    bore_diameter_mm = float(kwargs.pop('bore_diameter_mm', max(4.0, 0.25 * pitch_d)))
    return evaluate_agma_gear_stress(
        torque_nm, module_mm, teeth, face_width_mm, bore_diameter_mm, **kwargs
    )


def _run_composite_shell(part: Any, *, use_occ: bool = False, **kwargs: Any) -> Any:
    from kenforma.fem.coupled_composite_shell_brep import (
        analyze_brep_composite_shell,
        evaluate_composite_layup,
    )

    _, _, _, _, area_mm2, _ = _part_metrics_mm(part)
    ply_angles = kwargs.pop('ply_angles_deg', (0.0, 45.0, -45.0, 90.0, 90.0, -45.0, 45.0, 0.0))
    nx = float(kwargs.pop('nx_n_per_mm', 150.0))
    shear_v = float(kwargs.pop('shear_v_n_per_mm', 20.0))
    if use_occ:
        return analyze_brep_composite_shell(
            _try_build_occ_shape(part), ply_angles, nx, shear_v, **kwargs
        )
    shell_area_mm2 = float(kwargs.pop('shell_area_mm2', max(area_mm2 * 0.5, 100.0)))
    return evaluate_composite_layup(
        ply_angles, nx, shear_v, shell_area_mm2=shell_area_mm2, **kwargs
    )


def _run_cnc_cycle(part: Any, *, use_occ: bool = False, **kwargs: Any) -> Any:
    from kenforma.cam.coupled_cnc_cycle_brep import (
        analyze_brep_cnc_cycle_cost,
        estimate_cnc_cycle_cost,
        resolve_machining_params,
    )

    lx, ly, lz, vol_mm3, area_mm2, n_features = _part_metrics_mm(part)
    batch_size = int(kwargs.pop('batch_size', 10))
    if 'params' not in kwargs or kwargs['params'] is None:
        kwargs['params'] = resolve_machining_params(getattr(part, 'material', None))
    if use_occ:
        return analyze_brep_cnc_cycle_cost(
            _try_build_occ_shape(part), batch_size=batch_size, **kwargs
        )
    billet_vol = float(kwargs.pop('billet_volume_mm3', (lx + 4.0) * (ly + 4.0) * (lz + 4.0)))
    hole_count = int(kwargs.pop('hole_count', max(0, n_features - 1)))
    return estimate_cnc_cycle_cost(
        vol_mm3, billet_vol, area_mm2, hole_count, batch_size=batch_size, **kwargs
    )


def _run_radiation(part: Any, *, use_occ: bool = False, **kwargs: Any) -> Any:
    from kenforma.physics.coupled_radiation_brep import (
        analyze_brep_spacecraft_radiation,
        solve_spacecraft_radiation_balance,
    )

    _, _, _, _, area_mm2, _ = _part_metrics_mm(part)
    dissipation_w = float(kwargs.pop('internal_dissipation_w', 25.0))
    if use_occ:
        return analyze_brep_spacecraft_radiation(
            _try_build_occ_shape(part), dissipation_w, **kwargs
        )
    area_m2 = max(area_mm2 * 1e-6, 0.01)
    rad_m2 = float(kwargs.pop('radiator_area_m2', max(0.05, 0.35 * area_m2)))
    mli_m2 = float(kwargs.pop('mli_area_m2', max(0.05, 0.65 * area_m2)))
    return solve_spacecraft_radiation_balance(rad_m2, mli_m2, dissipation_w, **kwargs)


def _run_reliability(part: Any, *, use_occ: bool = False, **kwargs: Any) -> Any:
    from kenforma.plm.coupled_reliability_brep import (
        SubsystemReliabilityInput,
        analyze_brep_assembly_reliability,
        evaluate_rbd_and_fmea,
    )

    part_name = str(getattr(part, 'name', 'Part'))
    _, _, _, _, _, n_features = _part_metrics_mm(part)
    subsystems = kwargs.pop(
        'subsystems',
        (
            SubsystemReliabilityInput(
                subsystem_id=f'{part_name}_structure',
                failure_mode='Fatigue cracking',
                base_mtbf_hours=120000.0,
                operating_temp_c=45.0,
                coupled_safety_factor=2.0,
            ),
            SubsystemReliabilityInput(
                subsystem_id=f'{part_name}_interface',
                failure_mode='Fastener loosening',
                base_mtbf_hours=180000.0,
                operating_temp_c=40.0,
                coupled_safety_factor=1.8,
            ),
        ),
    )
    mission_hours = float(kwargs.pop('mission_hours', 5000.0))
    if use_occ:
        return analyze_brep_assembly_reliability(
            _try_build_occ_shape(part), subsystems, mission_hours, **kwargs
        )
    return evaluate_rbd_and_fmea(
        subsystems, mission_hours, assembly_solid_count=max(1, n_features), **kwargs
    )


def _run_contact(part: Any, *, use_occ: bool = False, **kwargs: Any) -> Any:
    from kenforma.fem.coupled_contact_brep import (
        analyze_brep_hertz_contact,
        solve_hertz_line_contact,
    )

    lx, ly, lz, _, _, _ = _part_metrics_mm(part)
    normal_force_n = float(kwargs.pop('normal_force_n', 2500.0))
    if use_occ:
        shape = _try_build_occ_shape(part)
        mate_shape = kwargs.pop('mate_shape', shape)
        return analyze_brep_hertz_contact(shape, mate_shape, normal_force_n, **kwargs)
    contact_length_mm = float(kwargs.pop('contact_length_mm', max(5.0, min(lx, ly))))
    radius_a_mm = float(kwargs.pop('radius_a_mm', max(5.0, 0.5 * min(lx, ly, lz))))
    radius_b_mm = kwargs.pop('radius_b_mm', None)
    return solve_hertz_line_contact(
        normal_force_n, contact_length_mm, radius_a_mm, radius_b_mm, **kwargs
    )


def _run_fracture(part: Any, *, use_occ: bool = False, **kwargs: Any) -> Any:
    from kenforma.fem.coupled_fracture_brep import (
        analyze_brep_fracture_lbb,
        evaluate_paris_crack_growth,
        resolve_fracture_material,
    )

    lx, ly, lz, _, _, _ = _part_metrics_mm(part)
    sigma_max = float(kwargs.pop('sigma_max_mpa', 120.0))
    sigma_min = float(kwargs.pop('sigma_min_mpa', 10.0))
    init_crack = float(kwargs.pop('initial_crack_mm', 0.5))
    if 'material' not in kwargs:
        kwargs['material'] = resolve_fracture_material(getattr(part, 'material', None))
    else:
        kwargs['material'] = resolve_fracture_material(kwargs['material'])
    if use_occ:
        return analyze_brep_fracture_lbb(
            _try_build_occ_shape(part), sigma_max, sigma_min, init_crack, **kwargs
        )
    thick_mm = float(kwargs.pop('section_thickness_mm', max(2.0, min(lx, ly, lz))))
    return evaluate_paris_crack_growth(thick_mm, sigma_max, sigma_min, init_crack, **kwargs)


def _run_conjugate_ht(part: Any, *, use_occ: bool = False, **kwargs: Any) -> Any:
    from kenforma.physics.coupled_conjugate_ht_brep import (
        analyze_brep_conjugate_ht,
        compute_conjugate_coldplate_ht,
        resolve_solid_conductivity_w_m_k,
    )

    lx, ly, lz, _, _, _ = _part_metrics_mm(part)
    heat_load_w = float(kwargs.pop('heat_load_w', 250.0))
    flow_lpm = float(kwargs.pop('total_flow_lpm', 4.0))
    kwargs.setdefault('k_solid_w_m_k', resolve_solid_conductivity_w_m_k(getattr(part, 'material', None)))
    if use_occ:
        return analyze_brep_conjugate_ht(_try_build_occ_shape(part), heat_load_w, flow_lpm, **kwargs)
    return compute_conjugate_coldplate_ht(
        heat_load_w=heat_load_w,
        total_flow_lpm=flow_lpm,
        channel_count=int(kwargs.pop('channel_count', 4)),
        channel_diameter_mm=float(kwargs.pop('channel_diameter_mm', max(2.0, min(lx, ly, lz) * 0.25))),
        channel_length_mm=float(kwargs.pop('channel_length_mm', max(20.0, lx))),
        conduction_thickness_mm=float(kwargs.pop('conduction_thickness_mm', max(1.5, min(lx, ly, lz) * 0.25))),
        footprint_area_mm2=float(kwargs.pop('footprint_area_mm2', max(100.0, lx * ly))),
        **kwargs,
    )


def _run_weld_distortion(part: Any, *, use_occ: bool = False, **kwargs: Any) -> Any:
    from kenforma.fem.coupled_weld_distortion_brep import (
        analyze_brep_weld_distortion,
        predict_weld_distortion,
        resolve_weld_material,
    )

    lx, ly, lz, _, _, _ = _part_metrics_mm(part)
    kwargs.setdefault('material', resolve_weld_material(getattr(part, 'material', None)))
    if use_occ:
        return analyze_brep_weld_distortion(_try_build_occ_shape(part), **kwargs)
    t_mm = float(kwargs.pop('plate_thickness_mm', max(2.0, min(lx, ly, lz))))
    l_mm = float(kwargs.pop('weld_length_mm', max(10.0, max(lx, ly))))
    a_mm2 = float(kwargs.pop('cross_section_area_mm2', max(20.0, t_mm * min(lx, ly))))
    return predict_weld_distortion(t_mm, l_mm, a_mm2, **kwargs)


def _run_emc(part: Any, *, use_occ: bool = False, **kwargs: Any) -> Any:
    from kenforma.routing.coupled_enclosure_emc_brep import (
        analyze_brep_enclosure_emc,
        evaluate_enclosure_emc,
        resolve_shield_material,
    )

    lx, ly, lz, _, _, _ = _part_metrics_mm(part)
    freq_mhz = float(kwargs.pop('frequency_mhz', 1000.0))
    target_db = float(kwargs.pop('target_se_db', 40.0))
    kwargs.setdefault('material', resolve_shield_material(getattr(part, 'material', None)))
    if use_occ:
        return analyze_brep_enclosure_emc(_try_build_occ_shape(part), freq_mhz, target_db, **kwargs)
    wall_mm = float(kwargs.pop('wall_thickness_mm', max(1.0, min(lx, ly, lz) * 0.1)))
    apertures = kwargs.pop('aperture_lengths_mm', (max(5.0, min(lx, ly) * 0.2),))
    return evaluate_enclosure_emc(wall_mm, apertures, freq_mhz, target_db, **kwargs)


_DISPATCHERS: dict[str, Any] = {
    'creep': _run_creep,
    'bolted_joint': _run_bolted_joint,
    'gear_stress': _run_gear_stress,
    'composite_shell': _run_composite_shell,
    'cnc_cycle': _run_cnc_cycle,
    'radiation': _run_radiation,
    'reliability': _run_reliability,
    'contact': _run_contact,
    'fracture': _run_fracture,
    'conjugate_ht': _run_conjugate_ht,
    'weld_distortion': _run_weld_distortion,
    'emc': _run_emc,
}


def run_part_analysis(part: Any, mode: str, *, use_occ: bool = False, **kwargs: Any) -> Any:
    """Dispatch ``Part.analyze(mode, ...)`` to the registered engineering engine."""
    key = str(mode).strip().lower()
    if key == 'dfm':
        return part.analyze_dfm(use_occ=use_occ, **kwargs)
    if key in ('release-gate', 'release_gate'):
        return part.release_gate(use_occ=use_occ, **kwargs)
    fn = _DISPATCHERS.get(key)
    if fn is None:
        supported = ', '.join(ALL_ANALYSIS_MODES)
        raise ValueError(f'Unsupported analysis mode {mode!r}; supported modes: {supported}')
    return fn(part, use_occ=use_occ, **kwargs)


def _sanitize_json_value(val: Any) -> Any:
    if isinstance(val, float):
        return None if (math.isnan(val) or math.isinf(val)) else val
    if isinstance(val, dict):
        return {k: _sanitize_json_value(v) for k, v in val.items()}
    if isinstance(val, (list, tuple)):
        return [_sanitize_json_value(v) for v in val]
    return val


def result_to_json_dict(mode: str, part_name: str, result: Any) -> dict[str, Any]:
    """Serialize any multiphysics analysis result dataclass to a JSON-friendly dict."""
    if hasattr(result, 'to_dict') and callable(result.to_dict):
        data = dict(result.to_dict())
    elif dataclasses.is_dataclass(result):
        data = dataclasses.asdict(result)
    elif isinstance(result, dict):
        data = dict(result)
    else:
        data = {'result': repr(result)}
    data = _sanitize_json_value(data)
    data.setdefault('mode', mode)
    data.setdefault('part_name', part_name)
    if 'passed' not in data:
        for alt in ('passed_target', 'within_iso_13920_b', 'leak_before_break_ok'):
            if alt in data and isinstance(data[alt], bool):
                data['passed'] = data[alt]
                break
        else:
            verdict = data.get('verdict')
            data['passed'] = verdict in ('GO', 'PASS') if isinstance(verdict, str) else True
    return data
