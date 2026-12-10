"""Pure-Python sandboxed MCP v21 engineering & manufacturing tools (Sprint 89 Track 1).

Exposes 6 deterministic, zero-OCC MCP tools (122 -> 128 total):
1. ``kenforma_bolted_flange_pcc1``
2. ``kenforma_rotor_campbell_iso1940``
3. ``kenforma_datum_shift_mmc``
4. ``kenforma_manifold_surge_cavitation``
5. ``kenforma_hv_busbar_ampacity``
6. ``kenforma_fmea_fta_aiag``

Zero OCC, PyQt6, OpenGL, or LLM/HTTP imports at module load.
"""

from __future__ import annotations

from typing import Any, Callable

TOOLS_V21_NAMES = (
    'kenforma_bolted_flange_pcc1',
    'kenforma_rotor_campbell_iso1940',
    'kenforma_datum_shift_mmc',
    'kenforma_manifold_surge_cavitation',
    'kenforma_hv_busbar_ampacity',
    'kenforma_fmea_fta_aiag',
)


def tools_v21_definitions() -> list[dict[str, Any]]:
    """MCP ``tools/list`` schema entries for the 6 Sprint 89 tools."""
    return [
        {
            'name': 'kenforma_bolted_flange_pcc1',
            'description': (
                'Analyze ASME PCC-1 bolted flange gasket joint (seating/operating '
                'stress, crush margin, flange rotation & multi-pass tightening torque).'
            ),
            'inputSchema': {
                'type': 'object',
                'properties': {
                    'gasket': {'type': 'string', 'default': 'spiral_wound_ss_graphite'},
                    'gasket_od_mm': {'type': 'number', 'default': 155.0},
                    'gasket_id_mm': {'type': 'number', 'default': 115.0},
                    'bolt_circle_dia_mm': {'type': 'number', 'default': 190.0},
                    'flange_od_mm': {'type': 'number', 'default': 230.0},
                    'flange_thickness_mm': {'type': 'number', 'default': 28.0},
                    'num_bolts': {'type': 'integer', 'default': 8},
                    'bolt_nominal_dia_mm': {'type': 'number', 'default': 20.0},
                    'bolt_root_area_mm2': {'type': 'number', 'default': 245.0},
                    'design_pressure_mpa': {'type': 'number', 'default': 4.0},
                },
                'additionalProperties': False,
            },
        },
        {
            'name': 'kenforma_rotor_campbell_iso1940',
            'description': (
                'Run gyroscopic Campbell whirl diagram, 1X forward/backward critical '
                'speeds, separation margin, log decrement & ISO 1940 balance unbalance.'
            ),
            'inputSchema': {
                'type': 'object',
                'properties': {
                    'rotor_mass_kg': {'type': 'number', 'default': 12.0},
                    'shaft_stiffness_n_per_m': {'type': 'number', 'default': 8.0e6},
                    'polar_inertia_ip_kg_m2': {'type': 'number', 'default': 0.08},
                    'transverse_inertia_id_kg_m2': {'type': 'number', 'default': 0.045},
                    'angular_stiffness_n_m_per_rad': {'type': 'number', 'default': 2.5e5},
                    'operating_rpm': {'type': 'number', 'default': 12000.0},
                    'damping_ratio_zeta': {'type': 'number', 'default': 0.05},
                    'iso_balance_grade_g': {'type': 'number', 'default': 2.5},
                },
                'additionalProperties': False,
            },
        },
        {
            'name': 'kenforma_datum_shift_mmc',
            'description': (
                'Compute ASME Y14.5 MMC/LMC bonus tolerance, virtual/resultant '
                'condition, MMB datum shift, functional gage size & pass/fail.'
            ),
            'inputSchema': {
                'type': 'object',
                'properties': {
                    'feature': {'type': 'object'},
                    'datum': {'type': 'object'},
                    'measured_position_error_mm': {'type': 'number'},
                    'measured_frtzf_error_mm': {'type': 'number'},
                },
                'required': ['feature'],
                'additionalProperties': False,
            },
        },
        {
            'name': 'kenforma_manifold_surge_cavitation',
            'description': (
                'Analyze hydraulic manifold orifice cavitation sigma, Joukowsky '
                'water-hammer surge pressure, cross-drill burst SF & accumulator volume.'
            ),
            'inputSchema': {
                'type': 'object',
                'properties': {
                    'inlet_pressure_mpa': {'type': 'number', 'default': 21.0},
                    'outlet_pressure_mpa': {'type': 'number', 'default': 4.0},
                    'orifice_diameter_mm': {'type': 'number', 'default': 3.5},
                    'gallery_diameter_mm': {'type': 'number', 'default': 10.0},
                    'min_cross_drill_wall_mm': {'type': 'number', 'default': 5.0},
                    'block_yield_mpa': {'type': 'number', 'default': 276.0},
                },
                'additionalProperties': False,
            },
        },
        {
            'name': 'kenforma_hv_busbar_ampacity',
            'description': (
                'Evaluate HV busbar AC skin/proximity losses, steady-state temperature, '
                'IEC 60865 short-circuit force & IEC 60664 clearance/creepage.'
            ),
            'inputSchema': {
                'type': 'object',
                'properties': {
                    'bar_width_mm': {'type': 'number', 'default': 40.0},
                    'bar_thickness_mm': {'type': 'number', 'default': 5.0},
                    'support_span_mm': {'type': 'number', 'default': 250.0},
                    'phase_center_spacing_mm': {'type': 'number', 'default': 50.0},
                    'rms_current_a': {'type': 'number', 'default': 400.0},
                    'frequency_hz': {'type': 'number', 'default': 0.0},
                    'system_voltage_v': {'type': 'number', 'default': 800.0},
                    'peak_short_circuit_ka': {'type': 'number', 'default': 25.0},
                    'material': {'type': 'string', 'default': 'cu_etp_110'},
                },
                'additionalProperties': False,
            },
        },
        {
            'name': 'kenforma_fmea_fta_aiag',
            'description': (
                'Run AIAG-VDA Design FMEA (RPN & Action Priority H/M/L) or '
                'Fault Tree Analysis (minimal cut sets, SPF & Fussell-Vesely).'
            ),
            'inputSchema': {
                'type': 'object',
                'properties': {
                    'mode': {'type': 'string', 'enum': ['fmea', 'fta'], 'default': 'fmea'},
                    'items': {'type': 'array', 'items': {'type': 'object'}},
                    'tree': {'type': 'object'},
                },
                'additionalProperties': False,
            },
        },
    ]


def _tool_bolted_flange_pcc1(args: dict[str, Any]) -> dict[str, Any]:
    from kenforma.fem.bolted_flange_gasket import (
        BoltedFlangeGasketSpec,
        analyze_bolted_flange_gasket,
    )

    spec = BoltedFlangeGasketSpec(
        gasket=str(args.get('gasket', 'spiral_wound_ss_graphite')),
        gasket_od_mm=float(args.get('gasket_od_mm', 155.0)),
        gasket_id_mm=float(args.get('gasket_id_mm', 115.0)),
        bolt_circle_dia_mm=float(args.get('bolt_circle_dia_mm', 190.0)),
        flange_od_mm=float(args.get('flange_od_mm', 230.0)),
        flange_thickness_mm=float(args.get('flange_thickness_mm', 28.0)),
        num_bolts=int(args.get('num_bolts', 8)),
        bolt_nominal_dia_mm=float(args.get('bolt_nominal_dia_mm', 20.0)),
        bolt_root_area_mm2=float(args.get('bolt_root_area_mm2', 245.0)),
        design_pressure_mpa=float(args.get('design_pressure_mpa', 4.0)),
    )
    res = analyze_bolted_flange_gasket(spec)
    return {
        'ok': True,
        'gasket_name': res.gasket_name,
        'seating_gasket_stress_mpa': res.seating_gasket_stress_mpa,
        'operating_gasket_stress_mpa': res.operating_gasket_stress_mpa,
        'bolt_yield_sf': res.bolt_yield_sf,
        'flange_rotation_deg': res.flange_rotation_deg,
        'tightening_torque_nm': res.tightening_torque_nm,
        'passes_pcc1': res.passes_pcc1,
    }


def _tool_rotor_campbell_iso1940(args: dict[str, Any]) -> dict[str, Any]:
    from kenforma.physics.rotordynamics_campbell import (
        RotorCampbellSpec,
        analyze_rotordynamics_campbell,
    )

    spec = RotorCampbellSpec(
        rotor_mass_kg=float(args.get('rotor_mass_kg', 12.0)),
        shaft_stiffness_n_per_m=float(args.get('shaft_stiffness_n_per_m', 8.0e6)),
        polar_inertia_ip_kg_m2=float(args.get('polar_inertia_ip_kg_m2', 0.08)),
        transverse_inertia_id_kg_m2=float(args.get('transverse_inertia_id_kg_m2', 0.045)),
        angular_stiffness_n_m_per_rad=float(args.get('angular_stiffness_n_m_per_rad', 2.5e5)),
        operating_rpm=float(args.get('operating_rpm', 12000.0)),
        damping_ratio_zeta=float(args.get('damping_ratio_zeta', 0.05)),
        iso_balance_grade_g=float(args.get('iso_balance_grade_g', 2.5)),
    )
    res = analyze_rotordynamics_campbell(spec)
    return {
        'ok': True,
        'jeffcott_critical_rpm': res.jeffcott_critical_rpm,
        'forward_critical_1x_rpm': res.forward_critical_1x_rpm,
        'backward_critical_1x_rpm': res.backward_critical_1x_rpm,
        'separation_margin_pct': res.separation_margin_pct,
        'separation_ok': res.separation_ok,
        'log_decrement_delta': res.log_decrement_delta,
        'is_stable': res.is_stable,
        'permissible_unbalance_g_mm': res.permissible_unbalance_g_mm,
        'campbell_points': len(res.campbell_curve),
    }


def _tool_datum_shift_mmc(args: dict[str, Any]) -> dict[str, Any]:
    from kenforma.tolerance.datum_shift_mmc import (
        DatumFeatureSpec,
        FeatureOfSizeSpec,
        analyze_datum_shift_mmc,
    )

    f = dict(args['feature'])
    feat = FeatureOfSizeSpec(
        feature_kind=str(f.get('feature_kind', 'internal')),
        nominal_size_mm=float(f['nominal_size_mm']),
        plus_tol_mm=float(f['plus_tol_mm']),
        minus_tol_mm=float(f['minus_tol_mm']),
        position_tol_mm=float(f['position_tol_mm']),
        material_condition=str(f.get('material_condition', 'MMC')),
        actual_mating_size_mm=(
            float(f['actual_mating_size_mm']) if f.get('actual_mating_size_mm') is not None else None
        ),
        frtzf_position_tol_mm=(
            float(f['frtzf_position_tol_mm']) if f.get('frtzf_position_tol_mm') is not None else None
        ),
    )
    datum_spec = None
    if args.get('datum') is not None:
        d = dict(args['datum'])
        datum_spec = DatumFeatureSpec(
            datum_letter=str(d.get('datum_letter', 'B')),
            feature_kind=str(d.get('feature_kind', 'internal')),
            nominal_size_mm=float(d['nominal_size_mm']),
            plus_tol_mm=float(d['plus_tol_mm']),
            minus_tol_mm=float(d['minus_tol_mm']),
            datum_boundary_tol_mm=float(d.get('datum_boundary_tol_mm', 0.0)),
            boundary_modifier=str(d.get('boundary_modifier', 'MMB')),
            actual_mating_size_mm=(
                float(d['actual_mating_size_mm']) if d.get('actual_mating_size_mm') is not None else None
            ),
        )
    res = analyze_datum_shift_mmc(
        feat,
        datum=datum_spec,
        measured_position_error_mm=(
            float(args['measured_position_error_mm'])
            if args.get('measured_position_error_mm') is not None
            else None
        ),
        measured_frtzf_error_mm=(
            float(args['measured_frtzf_error_mm'])
            if args.get('measured_frtzf_error_mm') is not None
            else None
        ),
    )
    return {
        'ok': True,
        'virtual_condition_mm': res.virtual_condition_mm,
        'bonus_tolerance_mm': res.bonus_tolerance_mm,
        'total_position_tol_mm': res.total_position_tol_mm,
        'datum_shift_mm': res.datum_shift_mm,
        'total_pattern_shift_budget_mm': res.total_pattern_shift_budget_mm,
        'functional_gage_size_mm': res.functional_gage_size_mm,
        'passes_position': res.passes_position,
    }


def _tool_manifold_surge_cavitation(args: dict[str, Any]) -> dict[str, Any]:
    from kenforma.toolbox.hydraulic_manifold import (
        HydraulicManifoldSpec,
        analyze_hydraulic_manifold,
    )

    spec = HydraulicManifoldSpec(
        inlet_pressure_mpa=float(args.get('inlet_pressure_mpa', 21.0)),
        outlet_pressure_mpa=float(args.get('outlet_pressure_mpa', 4.0)),
        orifice_diameter_mm=float(args.get('orifice_diameter_mm', 3.5)),
        gallery_diameter_mm=float(args.get('gallery_diameter_mm', 10.0)),
        min_cross_drill_wall_mm=float(args.get('min_cross_drill_wall_mm', 5.0)),
        block_yield_mpa=float(args.get('block_yield_mpa', 276.0)),
    )
    res = analyze_hydraulic_manifold(spec)
    return {
        'ok': True,
        'orifice_flow_lpm': res.orifice_flow_lpm,
        'cavitation_sigma': res.cavitation_sigma,
        'cavitation_ok': res.cavitation_ok,
        'joukowsky_spike_mpa': res.joukowsky_spike_mpa,
        'peak_surge_pressure_mpa': res.peak_surge_pressure_mpa,
        'wall_burst_sf': res.wall_burst_sf,
        'accumulator_gas_volume_l': res.accumulator_gas_volume_l,
        'passes_design': res.passes_design,
    }


def _tool_hv_busbar_ampacity(args: dict[str, Any]) -> dict[str, Any]:
    from kenforma.routing.hv_busbar import HVBusbarSpec, analyze_hv_busbar
    from kenforma.units import mm

    spec = HVBusbarSpec(
        bar_width=float(args.get('bar_width_mm', 40.0)) * mm,
        bar_thickness=float(args.get('bar_thickness_mm', 5.0)) * mm,
        support_span=float(args.get('support_span_mm', 250.0)) * mm,
        phase_center_spacing=float(args.get('phase_center_spacing_mm', 50.0)) * mm,
        rms_current_a=float(args.get('rms_current_a', 400.0)),
        frequency_hz=float(args.get('frequency_hz', 0.0)),
        system_voltage_v=float(args.get('system_voltage_v', 800.0)),
        peak_short_circuit_ka=float(args.get('peak_short_circuit_ka', 25.0)),
        material=str(args.get('material', 'cu_etp_110')),
    )
    res = analyze_hv_busbar(spec)
    return {
        'ok': True,
        'material_name': res.material_name,
        'steady_temp_c': res.steady_temp_c,
        'thermal_margin_c': res.thermal_margin_c,
        'iec60865_peak_force_n': res.iec60865_peak_force_n,
        'short_circuit_safety_factor': res.short_circuit_safety_factor,
        'iec60664_min_clearance_mm': res.iec60664_min_clearance_mm,
        'iec60664_min_creepage_mm': res.iec60664_min_creepage_mm,
        'is_compliant': res.is_compliant,
    }


def _build_fta_node(data: dict[str, Any]) -> Any:
    from kenforma.plm.fmea_fta import FTANode

    children = tuple(_build_fta_node(ch) for ch in data.get('children', ()))
    prob = float(data['probability']) if data.get('probability') is not None else None
    return FTANode(
        node_id=str(data['node_id']),
        kind=str(data['kind']),
        probability=prob,
        children=children,
    )


def _tool_fmea_fta_aiag(args: dict[str, Any]) -> dict[str, Any]:
    from kenforma.plm.fmea_fta import (
        FMEARowInput,
        analyze_design_fmea,
        analyze_fault_tree,
    )

    mode = str(args.get('mode', 'fmea'))
    if mode == 'fmea':
        rows = [
            FMEARowInput(
                item_id=str(it['item_id']),
                subsystem=str(it.get('subsystem', 'Core')),
                failure_mode=str(it['failure_mode']),
                effect=str(it.get('effect', 'Loss of function')),
                cause=str(it.get('cause', 'Wear')),
                severity=int(it['severity']),
                occurrence=int(it['occurrence']),
                detection=int(it['detection']),
                recommended_action=str(it.get('recommended_action', '')),
            )
            for it in args['items']
        ]
        res = analyze_design_fmea(rows)
        return {
            'ok': True,
            'mode': 'fmea',
            'total_items': res.total_items,
            'max_rpn': res.max_rpn,
            'mean_rpn': res.mean_rpn,
            'counts_by_ap': dict(res.counts_by_ap),
        }
    if mode == 'fta':
        root = _build_fta_node(dict(args['tree']))
        res = analyze_fault_tree(root)
        return {
            'ok': True,
            'mode': 'fta',
            'top_event_id': res.top_event_id,
            'top_event_probability': res.top_event_probability,
            'n_minimal_cut_sets': len(res.minimal_cut_sets),
            'single_point_failures': list(res.single_point_failures),
        }
    raise ValueError(f'Unknown mode {mode!r}; expected fmea or fta')


def tools_v21_dispatch() -> dict[str, Callable[[dict[str, Any]], dict[str, Any]]]:
    """Return dispatch map for the 6 Sprint 89 MCP v21 tools."""
    return {
        'kenforma_bolted_flange_pcc1': _tool_bolted_flange_pcc1,
        'kenforma_rotor_campbell_iso1940': _tool_rotor_campbell_iso1940,
        'kenforma_datum_shift_mmc': _tool_datum_shift_mmc,
        'kenforma_manifold_surge_cavitation': _tool_manifold_surge_cavitation,
        'kenforma_hv_busbar_ampacity': _tool_hv_busbar_ampacity,
        'kenforma_fmea_fta_aiag': _tool_fmea_fta_aiag,
    }
