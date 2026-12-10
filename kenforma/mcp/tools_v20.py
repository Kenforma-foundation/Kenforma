"""Pure-Python sandboxed MCP v20 engineering & manufacturing tools (Sprint 81 Track 1).

Exposes 6 deterministic, zero-OCC MCP tools (116 -> 122 total):
1. ``kenforma_api579_lbb_assessment``
2. ``kenforma_copv_autofrettage_opt``
3. ``kenforma_pem_fuel_cell_stack``
4. ``kenforma_grinding_thermal_burn``
5. ``kenforma_six_sigma_rty_coq``
6. ``kenforma_cad_preflight_gate``

Zero OCC, PyQt6, OpenGL, or LLM/HTTP imports at module load.
"""

from __future__ import annotations

from typing import Any, Callable

TOOLS_V20_NAMES = (
    'kenforma_api579_lbb_assessment',
    'kenforma_copv_autofrettage_opt',
    'kenforma_pem_fuel_cell_stack',
    'kenforma_grinding_thermal_burn',
    'kenforma_six_sigma_rty_coq',
    'kenforma_cad_preflight_gate',
)


def tools_v20_definitions() -> list[dict[str, Any]]:
    """MCP ``tools/list`` schema entries for the 6 Sprint 81 tools."""
    return [
        {
            'name': 'kenforma_api579_lbb_assessment',
            'description': (
                'Evaluate API 579-1 Option 1 Failure Assessment Diagram (FAD) '
                'or Leak-Before-Break (LBB) flaw tolerance margin.'
            ),
            'inputSchema': {
                'type': 'object',
                'properties': {
                    'mode': {'type': 'string', 'enum': ['fad', 'lbb'], 'default': 'lbb'},
                    'spec': {'type': 'object'},
                },
                'required': ['spec'],
                'additionalProperties': False,
            },
        },
        {
            'name': 'kenforma_copv_autofrettage_opt',
            'description': (
                'Analyze COPV geodesic netting plies, autofrettage pressure, '
                'liner residual stress, burst margin, and PV/W efficiency.'
            ),
            'inputSchema': {
                'type': 'object',
                'properties': {
                    'fiber_preset': {'type': 'string', 'default': 't1000g_carbon'},
                    'inner_radius_mm': {'type': 'number'},
                    'cyl_length_mm': {'type': 'number'},
                    'polar_boss_radius_mm': {'type': 'number'},
                    'meop_mpa': {'type': 'number'},
                    'burst_factor': {'type': 'number', 'default': 2.0},
                    'fiber_volume_fraction': {'type': 'number', 'default': 0.6},
                    'liner_type': {'type': 'string', 'default': 'type_iii_al6061'},
                },
                'required': [
                    'inner_radius_mm',
                    'cyl_length_mm',
                    'polar_boss_radius_mm',
                    'meop_mpa',
                ],
                'additionalProperties': False,
            },
        },
        {
            'name': 'kenforma_pem_fuel_cell_stack',
            'description': (
                'Analyze a PEM fuel cell stack (Nernst OCV, Butler-Volmer '
                'activation/ohmic/concentration losses, net power, H2/air & cooling).'
            ),
            'inputSchema': {
                'type': 'object',
                'properties': {
                    'n_cells': {'type': 'integer', 'default': 100},
                    'active_area_cm2': {'type': 'number', 'default': 250.0},
                    'current_density_a_cm2': {'type': 'number', 'default': 0.8},
                    'operating_temp_c': {'type': 'number', 'default': 80.0},
                    'p_h2_bar': {'type': 'number', 'default': 2.0},
                    'p_air_bar': {'type': 'number', 'default': 2.0},
                    'include_polarization': {'type': 'boolean', 'default': False},
                },
                'additionalProperties': False,
            },
        },
        {
            'name': 'kenforma_grinding_thermal_burn',
            'description': (
                'Compute Malkin grinding thermal burn risk, specific energy, '
                'peak surface temperature, forces, wear & dressing overlap ratio.'
            ),
            'inputSchema': {
                'type': 'object',
                'properties': {
                    'material': {'type': 'string', 'default': 'bearing_steel_52100'},
                    'wheel': {'type': 'string', 'default': 'alumina_a60'},
                    'wheel_diameter_mm': {'type': 'number', 'default': 300.0},
                    'wheel_speed_m_s': {'type': 'number', 'default': 35.0},
                    'work_speed_m_min': {'type': 'number', 'default': 18.0},
                    'depth_of_cut_mm': {'type': 'number', 'default': 0.02},
                    'grinding_width_mm': {'type': 'number', 'default': 20.0},
                    'mode': {'type': 'string', 'default': 'surface'},
                    'coolant': {'type': 'string', 'default': 'flood_emulsion'},
                },
                'additionalProperties': False,
            },
        },
        {
            'name': 'kenforma_six_sigma_rty_coq',
            'description': (
                'Evaluate multi-step Six-Sigma RTY, DPMO, Weibull warranty '
                'reserve, Cost of Quality (COQ), and inspection gate ROI.'
            ),
            'inputSchema': {
                'type': 'object',
                'properties': {
                    'product_name': {'type': 'string', 'default': 'precision_assembly'},
                    'annual_volume': {'type': 'integer', 'default': 10000},
                    'unit_selling_price_usd': {'type': 'number', 'default': 450.0},
                    'warranty_hours': {'type': 'number', 'default': 8760.0},
                    'weibull_beta': {'type': 'number', 'default': 1.4},
                    'weibull_eta_hours': {'type': 'number', 'default': 120000.0},
                    'warranty_claim_cost_usd': {'type': 'number', 'default': 320.0},
                    'steps': {'type': 'array', 'items': {'type': 'object'}},
                },
                'required': ['steps'],
                'additionalProperties': False,
            },
        },
        {
            'name': 'kenforma_cad_preflight_gate',
            'description': (
                'Run pure-Python triangle mesh preflight integrity checks '
                '(watertightness, non-manifold/open edges, degenerate tris, volume & bbox).'
            ),
            'inputSchema': {
                'type': 'object',
                'properties': {
                    'triangles': {
                        'type': 'array',
                        'items': {'type': 'array'},
                        'description': 'List of triangles, each a 3x3 list of [x, y, z] vertices.',
                    },
                    'weld_tol': {'type': 'number', 'default': 1e-6},
                    'area_tol': {'type': 'number', 'default': 1e-12},
                },
                'required': ['triangles'],
                'additionalProperties': False,
            },
        },
    ]


def _tool_api579_lbb_assessment(args: dict[str, Any]) -> dict[str, Any]:
    from kenforma.fem.api579_fad import (
        FADAssessmentSpec,
        LBBSpec,
        analyze_api579_fad,
        analyze_leak_before_break,
    )
    from kenforma.units import mm

    mode = str(args.get('mode', 'lbb'))
    s = dict(args['spec'])
    if mode == 'fad':
        cyl_r = s.get('cylinder_radius_mm')
        depth = s.get('crack_depth_mm')
        spec = FADAssessmentSpec(
            crack_type=str(s.get('crack_type', 'through_wall')),
            wall_thickness=float(s['wall_thickness_mm']) * mm,
            crack_half_length=float(s['crack_half_length_mm']) * mm,
            primary_membrane_mpa=float(s['primary_membrane_mpa']),
            yield_strength_mpa=float(s['yield_strength_mpa']),
            uts_mpa=float(s['uts_mpa']),
            fracture_toughness_mpa_sqrt_m=float(s['fracture_toughness_mpa_sqrt_m']),
            crack_depth=(float(depth) * mm) if depth is not None else None,
            primary_bending_mpa=float(s.get('primary_bending_mpa', 0.0)),
            secondary_stress_mpa=float(s.get('secondary_stress_mpa', 0.0)),
            cylinder_radius=(float(cyl_r) * mm) if cyl_r is not None else None,
        )
        res = analyze_api579_fad(spec)
        return {
            'ok': True,
            'mode': 'fad',
            'l_r': res.l_r,
            'k_r': res.k_r,
            'k_r_limit': res.k_r_limit,
            'reserve_factor': res.reserve_factor,
            'governing_regime': res.governing_regime,
            'is_acceptable': res.is_acceptable,
        }
    if mode == 'lbb':
        spec = LBBSpec(
            cylinder_radius=float(s['cylinder_radius_mm']) * mm,
            wall_thickness=float(s['wall_thickness_mm']) * mm,
            internal_pressure_mpa=float(s['internal_pressure_mpa']),
            yield_strength_mpa=float(s['yield_strength_mpa']),
            uts_mpa=float(s['uts_mpa']),
            fracture_toughness_mpa_sqrt_m=float(s['fracture_toughness_mpa_sqrt_m']),
            detectable_leak_rate_lpm=float(s.get('detectable_leak_rate_lpm', 3.8)),
            min_lbb_length_ratio=float(s.get('min_lbb_length_ratio', 2.0)),
        )
        res = analyze_leak_before_break(spec)
        return {
            'ok': True,
            'mode': 'lbb',
            'hoop_stress_mpa': res.hoop_stress_mpa,
            'detectable_crack_length_2c_mm': res.detectable_crack_length_2c_mm,
            'critical_crack_length_2c_mm': res.critical_crack_length_2c_mm,
            'lbb_length_ratio': res.lbb_length_ratio,
            'passes_lbb': res.passes_lbb,
        }
    raise ValueError(f'Unknown mode {mode!r}; expected fad or lbb')


def _tool_copv_autofrettage_opt(args: dict[str, Any]) -> dict[str, Any]:
    from kenforma.fem.copv_netting import COPVSpec, analyze_copv_vessel
    from kenforma.units import mm

    spec = COPVSpec(
        fiber_preset=str(args.get('fiber_preset', 't1000g_carbon')),
        inner_radius=float(args['inner_radius_mm']) * mm,
        cyl_length=float(args['cyl_length_mm']) * mm,
        polar_boss_radius=float(args['polar_boss_radius_mm']) * mm,
        meop_mpa=float(args['meop_mpa']),
        burst_factor=float(args.get('burst_factor', 2.0)),
        fiber_volume_fraction=float(args.get('fiber_volume_fraction', 0.6)),
        liner_type=str(args.get('liner_type', 'type_iii_al6061')),
    )
    res = analyze_copv_vessel(spec)
    return {
        'ok': True,
        'fiber_preset': res.fiber_preset,
        'liner_type': res.liner_type,
        'geodesic_wind_angle_deg': res.geodesic_wind_angle_deg,
        'helical_thickness_mm': res.helical_thickness_mm,
        'hoop_thickness_mm': res.hoop_thickness_mm,
        'total_composite_thickness_mm': res.total_composite_thickness_mm,
        'autofrettage_pressure_mpa': res.autofrettage_pressure_mpa,
        'liner_residual_stress_mpa': res.liner_residual_stress_mpa,
        'burst_safety_factor': res.burst_safety_factor,
        'total_mass_kg': res.total_mass_kg,
        'pv_over_w_km': res.pv_over_w_km,
        'passes_burst': res.passes_burst,
    }


def _tool_pem_fuel_cell_stack(args: dict[str, Any]) -> dict[str, Any]:
    from kenforma.physics.fuel_cell_stack import (
        PEMFuelCellSpec,
        analyze_pem_fuel_cell_stack,
        generate_polarization_curve,
    )

    spec = PEMFuelCellSpec(
        n_cells=int(args.get('n_cells', 100)),
        active_area_cm2=float(args.get('active_area_cm2', 250.0)),
        current_density_a_cm2=float(args.get('current_density_a_cm2', 0.8)),
        operating_temp_c=float(args.get('operating_temp_c', 80.0)),
        p_h2_bar=float(args.get('p_h2_bar', 2.0)),
        p_air_bar=float(args.get('p_air_bar', 2.0)),
    )
    res = analyze_pem_fuel_cell_stack(spec)
    out: dict[str, Any] = {
        'ok': True,
        'n_cells': res.n_cells,
        'cell_voltage_v': res.cell_voltage_v,
        'stack_voltage_v': res.stack_voltage_v,
        'stack_current_a': res.stack_current_a,
        'gross_power_kw': res.gross_power_kw,
        'net_power_kw': res.net_power_kw,
        'efficiency_lhv': res.efficiency_lhv,
        'h2_consumed_g_s': res.h2_consumed_g_s,
        'coolant_flow_lpm': res.coolant_flow_lpm,
        'peak_power_density_w_cm2': res.peak_power_density_w_cm2,
    }
    if bool(args.get('include_polarization', False)):
        pts = generate_polarization_curve(spec, n_points=9)
        out['polarization_points'] = len(pts)
    return out


def _tool_grinding_thermal_burn(args: dict[str, Any]) -> dict[str, Any]:
    from kenforma.cam.grinding_thermal import (
        GrindingThermalSpec,
        analyze_grinding_thermal,
    )

    spec = GrindingThermalSpec(
        material=str(args.get('material', 'bearing_steel_52100')),
        wheel=str(args.get('wheel', 'alumina_a60')),
        wheel_diameter_mm=float(args.get('wheel_diameter_mm', 300.0)),
        wheel_speed_m_s=float(args.get('wheel_speed_m_s', 35.0)),
        work_speed_m_min=float(args.get('work_speed_m_min', 18.0)),
        depth_of_cut_mm=float(args.get('depth_of_cut_mm', 0.02)),
        grinding_width_mm=float(args.get('grinding_width_mm', 20.0)),
        mode=str(args.get('mode', 'surface')),
        coolant=str(args.get('coolant', 'flood_emulsion')),
    )
    res = analyze_grinding_thermal(spec)
    return {
        'ok': True,
        'material_name': res.material_name,
        'wheel_name': res.wheel_name,
        'grinding_power_kw': res.grinding_power_kw,
        'tangential_force_n': res.tangential_force_n,
        'normal_force_n': res.normal_force_n,
        'peak_surface_temp_c': res.peak_surface_temp_c,
        'burn_threshold_c': res.burn_threshold_c,
        'burn_margin_c': res.burn_margin_c,
        'thermal_burn_risk': res.thermal_burn_risk,
        'dresser_overlap_ratio_ud': res.dresser_overlap_ratio_ud,
        'dressing_regime': res.dressing_regime,
    }


def _tool_six_sigma_rty_coq(args: dict[str, Any]) -> dict[str, Any]:
    from kenforma.plm.six_sigma_warranty import (
        ProcessStepSpec,
        SixSigmaWarrantySpec,
        analyze_six_sigma_warranty,
    )

    spec = SixSigmaWarrantySpec(
        product_name=str(args.get('product_name', 'precision_assembly')),
        annual_volume=int(args.get('annual_volume', 10000)),
        unit_selling_price_usd=float(args.get('unit_selling_price_usd', 450.0)),
        warranty_hours=float(args.get('warranty_hours', 8760.0)),
        weibull_beta=float(args.get('weibull_beta', 1.4)),
        weibull_eta_hours=float(args.get('weibull_eta_hours', 120000.0)),
        warranty_claim_cost_usd=float(args.get('warranty_claim_cost_usd', 320.0)),
    )
    steps = [
        ProcessStepSpec(
            name=str(st['name']),
            first_pass_yield=float(st['first_pass_yield']),
            opportunities_per_unit=int(st.get('opportunities_per_unit', 1)),
            rework_fraction=float(st.get('rework_fraction', 0.5)),
            scrap_unit_cost_usd=float(st.get('scrap_unit_cost_usd', 80.0)),
            rework_unit_cost_usd=float(st.get('rework_unit_cost_usd', 20.0)),
            escape_rate=float(st.get('escape_rate', 0.05)),
        )
        for st in args['steps']
    ]
    res = analyze_six_sigma_warranty(spec, steps)
    return {
        'ok': True,
        'product_name': res.product_name,
        'rolled_throughput_yield': res.rolled_throughput_yield,
        'line_dpmo': res.line_dpmo,
        'line_sigma_level': res.line_sigma_level,
        'combined_warranty_claim_prob': res.combined_warranty_claim_prob,
        'warranty_reserve_per_unit_usd': res.warranty_reserve_per_unit_usd,
        'total_coq_per_unit_usd': res.total_coq_per_unit_usd,
        'annual_coq_usd': res.annual_coq_usd,
        'gate_roi_pct': res.inspection_gate_roi.roi_pct,
        'gate_is_justified': res.inspection_gate_roi.is_justified,
    }


def _tool_cad_preflight_gate(args: dict[str, Any]) -> dict[str, Any]:
    import numpy as np

    from kenforma.export.cad_preflight_gate import preflight_triangle_mesh

    tris = np.asarray(args['triangles'], dtype=float)
    metrics = preflight_triangle_mesh(
        tris,
        weld_tol=float(args.get('weld_tol', 1e-6)),
        area_tol=float(args.get('area_tol', 1e-12)),
    )
    return {
        'ok': True,
        'n_triangles': metrics.n_triangles,
        'n_unique_vertices': metrics.n_unique_vertices,
        'n_edges': metrics.n_edges,
        'open_boundary_edges': metrics.open_boundary_edges,
        'non_manifold_edges': metrics.non_manifold_edges,
        'degenerate_triangles': metrics.degenerate_triangles,
        'is_watertight': metrics.is_watertight,
        'signed_volume': metrics.signed_volume,
        'surface_area': metrics.surface_area,
        'bbox_min': list(metrics.bbox_min),
        'bbox_max': list(metrics.bbox_max),
    }


def tools_v20_dispatch() -> dict[str, Callable[[dict[str, Any]], dict[str, Any]]]:
    """Return dispatch map for the 6 Sprint 81 MCP v20 tools."""
    return {
        'kenforma_api579_lbb_assessment': _tool_api579_lbb_assessment,
        'kenforma_copv_autofrettage_opt': _tool_copv_autofrettage_opt,
        'kenforma_pem_fuel_cell_stack': _tool_pem_fuel_cell_stack,
        'kenforma_grinding_thermal_burn': _tool_grinding_thermal_burn,
        'kenforma_six_sigma_rty_coq': _tool_six_sigma_rty_coq,
        'kenforma_cad_preflight_gate': _tool_cad_preflight_gate,
    }
