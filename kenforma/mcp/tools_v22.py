"""Pure-Python sandboxed MCP v22 engineering & manufacturing tools (Sprint 90 Track 2).

Exposes 6 deterministic, zero-OCC MCP tools (128 -> 134 total):
1. ``kenforma_rocket_nozzle_cooling``
2. ``kenforma_hexapod_ik_statics``
3. ``kenforma_composite_delamination``
4. ``kenforma_aeroelastic_flutter``
5. ``kenforma_cleanroom_hvac_iso14644``
6. ``kenforma_lifecycle_lca_iso14040``

Zero OCC, PyQt6, OpenGL, or LLM/HTTP imports at module load.
"""

from __future__ import annotations

from typing import Any, Callable

TOOLS_V22_NAMES = (
    'kenforma_rocket_nozzle_cooling',
    'kenforma_hexapod_ik_statics',
    'kenforma_composite_delamination',
    'kenforma_aeroelastic_flutter',
    'kenforma_cleanroom_hvac_iso14644',
    'kenforma_lifecycle_lca_iso14040',
)


def tools_v22_definitions() -> list[dict[str, Any]]:
    """MCP ``tools/list`` schema entries for the 6 Sprint 90 tools."""
    return [
        {
            'name': 'kenforma_rocket_nozzle_cooling',
            'description': (
                'Analyze De Laval rocket nozzle isentropic Mach/thrust/Isp, '
                'Bartz gas-side heat flux, and regenerative coolant dP & wall margin.'
            ),
            'inputSchema': {
                'type': 'object',
                'properties': {
                    'throat_radius_mm': {'type': 'number', 'default': 30.0},
                    'chamber_radius_mm': {'type': 'number', 'default': 55.0},
                    'exit_radius_mm': {'type': 'number', 'default': 95.0},
                    'chamber_pressure_mpa': {'type': 'number', 'default': 6.5},
                    'chamber_temp_k': {'type': 'number', 'default': 3450.0},
                    'coolant_mass_flow_kg_s': {'type': 'number', 'default': 3.5},
                },
                'additionalProperties': False,
            },
        },
        {
            'name': 'kenforma_hexapod_ik_statics',
            'description': (
                'Solve 6-DOF Stewart-Gough hexapod inverse kinematics, Jacobian '
                'condition number, actuator forces & optional workspace envelope.'
            ),
            'inputSchema': {
                'type': 'object',
                'properties': {
                    'base_radius_mm': {'type': 'number', 'default': 220.0},
                    'platform_radius_mm': {'type': 'number', 'default': 140.0},
                    'nominal_height_mm': {'type': 'number', 'default': 260.0},
                    'tx_mm': {'type': 'number', 'default': 0.0},
                    'ty_mm': {'type': 'number', 'default': 0.0},
                    'tz_mm': {'type': 'number', 'default': 0.0},
                    'rx_deg': {'type': 'number', 'default': 0.0},
                    'ry_deg': {'type': 'number', 'default': 0.0},
                    'rz_deg': {'type': 'number', 'default': 0.0},
                    'vertical_load_n': {'type': 'number', 'default': -500.0},
                    'include_workspace': {'type': 'boolean', 'default': False},
                },
                'additionalProperties': False,
            },
        },
        {
            'name': 'kenforma_composite_delamination',
            'description': (
                'Analyze composite Benzeggagh-Kenane mixed-mode delamination, '
                'free-edge peel/shear, CAI knockdown, and bearing-bypass margin.'
            ),
            'inputSchema': {
                'type': 'object',
                'properties': {
                    'material': {'type': 'string', 'default': 'im7_8552_epoxy'},
                    'laminate_thickness_mm': {'type': 'number', 'default': 4.0},
                    'applied_g_i_j_m2': {'type': 'number', 'default': 90.0},
                    'applied_g_ii_j_m2': {'type': 'number', 'default': 180.0},
                    'impact_energy_j': {'type': 'number', 'default': 25.0},
                    'applied_comp_stress_mpa': {'type': 'number', 'default': 260.0},
                },
                'additionalProperties': False,
            },
        },
        {
            'name': 'kenforma_aeroelastic_flutter',
            'description': (
                'Compute wing aeroelastic divergence, binary bending-torsion flutter, '
                'control reversal speeds, and 15% FAR/CS dive-speed clearance.'
            ),
            'inputSchema': {
                'type': 'object',
                'properties': {
                    'semi_span_m': {'type': 'number', 'default': 6.0},
                    'mean_chord_m': {'type': 'number', 'default': 1.2},
                    'torsional_stiffness_gj_nm2': {'type': 'number', 'default': 1.8e5},
                    'bending_freq_hz': {'type': 'number', 'default': 6.0},
                    'torsion_freq_hz': {'type': 'number', 'default': 22.0},
                    'dive_speed_eas_m_s': {'type': 'number', 'default': 120.0},
                },
                'additionalProperties': False,
            },
        },
        {
            'name': 'kenforma_cleanroom_hvac_iso14644',
            'description': (
                'Size ISO 14644-1 cleanroom ACH, HEPA H14/ULPA filter bank, '
                'pressure-cascade door leakage, duct dP & fan Specific Fan Power.'
            ),
            'inputSchema': {
                'type': 'object',
                'properties': {
                    'room_name': {'type': 'string', 'default': 'ISO6_Main'},
                    'iso_class': {'type': 'integer', 'default': 6},
                    'length_m': {'type': 'number', 'default': 10.0},
                    'width_m': {'type': 'number', 'default': 8.0},
                    'height_m': {'type': 'number', 'default': 3.2},
                    'duct_length_m': {'type': 'number', 'default': 25.0},
                    'duct_diameter_m': {'type': 'number', 'default': 0.8},
                    'door_delta_p_pa': {'type': 'number', 'default': 15.0},
                },
                'additionalProperties': False,
            },
        },
        {
            'name': 'kenforma_lifecycle_lca_iso14040',
            'description': (
                'Run ISO 14040/14044 cradle-to-grave BOM LCA, Module D recycling '
                'credits, disassembly recyclability grade & EU CBAM carbon sensitivity.'
            ),
            'inputSchema': {
                'type': 'object',
                'properties': {
                    'product_name': {'type': 'string', 'default': 'actuator_assembly'},
                    'items': {'type': 'array', 'items': {'type': 'object'}},
                    'include_module_d': {'type': 'boolean', 'default': True},
                },
                'required': ['items'],
                'additionalProperties': False,
            },
        },
    ]


def _tool_rocket_nozzle_cooling(args: dict[str, Any]) -> dict[str, Any]:
    from kenforma.physics.rocket_nozzle_cooling import (
        RocketNozzleCoolingSpec,
        analyze_rocket_nozzle_cooling,
    )
    from kenforma.units import mm

    spec = RocketNozzleCoolingSpec(
        throat_radius=float(args.get('throat_radius_mm', 30.0)) * mm,
        chamber_radius=float(args.get('chamber_radius_mm', 55.0)) * mm,
        exit_radius=float(args.get('exit_radius_mm', 95.0)) * mm,
        chamber_pressure_mpa=float(args.get('chamber_pressure_mpa', 6.5)),
        chamber_temp_k=float(args.get('chamber_temp_k', 3450.0)),
        coolant_mass_flow_kg_s=float(args.get('coolant_mass_flow_kg_s', 3.5)),
    )
    res = analyze_rocket_nozzle_cooling(spec)
    return {
        'ok': True,
        'expansion_ratio': res.expansion_ratio,
        'exit_mach': res.exit_mach,
        'cf_vacuum': res.cf_vacuum,
        'thrust_vac_kn': res.thrust_vac_kn,
        'isp_vac_s': res.isp_vac_s,
        'throat_heat_flux_mw_m2': res.throat_heat_flux_mw_m2,
        'throat_t_wall_hot_k': res.throat_t_wall_hot_k,
        'coolant_dp_mpa': res.coolant_dp_mpa,
        'wall_stress_sf': res.wall_stress_sf,
        'expansion_regime': res.expansion_regime,
    }


def _tool_hexapod_ik_statics(args: dict[str, Any]) -> dict[str, Any]:
    from kenforma.assembly.hexapod_kinematics import (
        HexapodPose,
        HexapodSpec,
        evaluate_hexapod_workspace,
        solve_hexapod_ik,
    )
    from kenforma.units import mm

    spec = HexapodSpec(
        base_radius=float(args.get('base_radius_mm', 220.0)) * mm,
        platform_radius=float(args.get('platform_radius_mm', 140.0)) * mm,
        nominal_height=float(args.get('nominal_height_mm', 260.0)) * mm,
    )
    pose = HexapodPose(
        tx_mm=float(args.get('tx_mm', 0.0)),
        ty_mm=float(args.get('ty_mm', 0.0)),
        tz_mm=float(args.get('tz_mm', 0.0)),
        rx_deg=float(args.get('rx_deg', 0.0)),
        ry_deg=float(args.get('ry_deg', 0.0)),
        rz_deg=float(args.get('rz_deg', 0.0)),
    )
    fz = float(args.get('vertical_load_n', -500.0))
    res = solve_hexapod_ik(spec, pose, external_wrench_n_nm=(0.0, 0.0, fz, 0.0, 0.0, 0.0))
    out: dict[str, Any] = {
        'ok': True,
        'is_feasible': res.is_feasible,
        'leg_lengths_mm': list(res.leg_lengths_mm),
        'jacobian_condition_number': res.jacobian_condition_number,
        'manipulability': res.manipulability,
        'peak_actuator_force_n': res.peak_actuator_force_n,
        'actuator_force_sf': res.actuator_force_sf,
    }
    if bool(args.get('include_workspace', False)):
        ws = evaluate_hexapod_workspace(spec)
        out['max_tx_mm'] = ws.max_tx_mm
        out['max_tz_up_mm'] = ws.max_tz_up_mm
        out['max_yaw_deg'] = ws.max_yaw_deg
    return out


def _tool_composite_delamination(args: dict[str, Any]) -> dict[str, Any]:
    from kenforma.fem.composite_delamination import (
        CompositeDelamSpec,
        analyze_composite_delamination,
    )

    spec = CompositeDelamSpec(
        material=str(args.get('material', 'im7_8552_epoxy')),
        laminate_thickness_mm=float(args.get('laminate_thickness_mm', 4.0)),
        applied_g_i_j_m2=float(args.get('applied_g_i_j_m2', 90.0)),
        applied_g_ii_j_m2=float(args.get('applied_g_ii_j_m2', 180.0)),
        impact_energy_j=float(args.get('impact_energy_j', 25.0)),
        applied_comp_stress_mpa=float(args.get('applied_comp_stress_mpa', 260.0)),
    )
    res = analyze_composite_delamination(spec)
    return {
        'ok': True,
        'material_name': res.material_name,
        'mode_mixity_ratio': res.mode_mixity_ratio,
        'bk_critical_gc_j_m2': res.bk_critical_gc_j_m2,
        'delam_growth_sf': res.delam_growth_sf,
        'cai_allowable_mpa': res.cai_allowable_mpa,
        'cai_margin_sf': res.cai_margin_sf,
        'passes_damage_tolerance': res.passes_damage_tolerance,
    }


def _tool_aeroelastic_flutter(args: dict[str, Any]) -> dict[str, Any]:
    from kenforma.physics.aeroelastic_flutter import (
        AeroelasticWingSpec,
        analyze_aeroelastic_flutter,
    )

    spec = AeroelasticWingSpec(
        semi_span_m=float(args.get('semi_span_m', 6.0)),
        mean_chord_m=float(args.get('mean_chord_m', 1.2)),
        torsional_stiffness_gj_nm2=float(args.get('torsional_stiffness_gj_nm2', 1.8e5)),
        bending_freq_hz=float(args.get('bending_freq_hz', 6.0)),
        torsion_freq_hz=float(args.get('torsion_freq_hz', 22.0)),
        dive_speed_eas_m_s=float(args.get('dive_speed_eas_m_s', 120.0)),
    )
    res = analyze_aeroelastic_flutter(spec)
    return {
        'ok': True,
        'divergence_speed_m_s': res.divergence_speed_m_s,
        'flutter_speed_m_s': res.flutter_speed_m_s,
        'control_reversal_speed_m_s': res.control_reversal_speed_m_s,
        'governing_mode': res.governing_mode,
        'governing_speed_m_s': res.governing_speed_m_s,
        'velocity_margin_pct': res.velocity_margin_pct,
        'passes_15pct_margin': res.passes_15pct_margin,
    }


def _tool_cleanroom_hvac_iso14644(args: dict[str, Any]) -> dict[str, Any]:
    from kenforma.routing.cleanroom_hvac import (
        CleanroomSpec,
        DuctSegment,
        PressureDoor,
        evaluate_cleanroom_hvac,
        size_cleanroom,
    )
    from kenforma.units import meter, mm

    room = CleanroomSpec(
        name=str(args.get('room_name', 'ISO6_Main')),
        iso_class=int(args.get('iso_class', 6)),
        length=float(args.get('length_m', 10.0)) * meter,
        width=float(args.get('width_m', 8.0)) * meter,
        height=float(args.get('height_m', 3.2)) * meter,
        pressure_pa=float(args.get('door_delta_p_pa', 15.0)),
    )
    sized = size_cleanroom(room)
    duct = DuctSegment(
        name='MainSupply',
        length=float(args.get('duct_length_m', 25.0)) * meter,
        flow_m3_s=sized.supply_flow_m3_s,
        diameter=float(args.get('duct_diameter_m', 0.8)) * meter,
        k_fittings=1.8,
    )
    door = PressureDoor(
        from_room=room.name,
        to_room='Airlock',
        door_width=1.0 * meter,
        undercut_height=10.0 * mm,
        delta_p_pa=float(args.get('door_delta_p_pa', 15.0)),
    )
    rep = evaluate_cleanroom_hvac([room], [duct], [door])
    return {
        'ok': True,
        'iso_class': sized.iso_class,
        'ach': sized.ach,
        'total_supply_m3_s': rep.total_supply_m3_s,
        'filter_count_2x4': sized.filter_count_2x4,
        'fan_electrical_power_w': rep.fan.electrical_power_w,
        'sfp_class': rep.fan.sfp_class,
        'all_cascades_compliant': rep.all_cascades_compliant,
    }


def _tool_lifecycle_lca_iso14040(args: dict[str, Any]) -> dict[str, Any]:
    from kenforma.plm.lifecycle_lca import BomLcaItem, evaluate_lifecycle_lca

    items = [
        BomLcaItem(
            part_id=str(it['part_id']),
            name=str(it.get('name', it['part_id'])),
            material_key=str(it['material_key']),
            mass_kg=float(it['mass_kg']),
            recycled_content_frac=float(it.get('recycled_content_frac', 0.0)),
            process_energy_kwh=float(it.get('process_energy_kwh', 0.0)),
            transport_km=float(it.get('transport_km', 500.0)),
            fastener_count=int(it.get('fastener_count', 2)),
            disassembly_time_min=float(it.get('disassembly_time_min', 1.0)),
        )
        for it in args['items']
    ]
    rep = evaluate_lifecycle_lca(
        str(args.get('product_name', 'actuator_assembly')),
        items,
        include_module_d=bool(args.get('include_module_d', True)),
    )
    return {
        'ok': True,
        'product_name': rep.product_name,
        'total_mass_kg': rep.total_mass_kg,
        'cradle_to_gate_kgco2e': rep.cradle_to_gate_kgco2e,
        'net_lifecycle_kgco2e': rep.net_lifecycle_kgco2e,
        'recycled_savings_pct': rep.recycled_savings_pct,
        'disassembly_grade': rep.disassembly.grade,
        'recyclability_rate': rep.disassembly.recyclability_rate,
        'cbam_scenarios': len(rep.cbam_sensitivity),
    }


def tools_v22_dispatch() -> dict[str, Callable[[dict[str, Any]], dict[str, Any]]]:
    """Return dispatch map for the 6 Sprint 90 MCP v22 tools."""
    return {
        'kenforma_rocket_nozzle_cooling': _tool_rocket_nozzle_cooling,
        'kenforma_hexapod_ik_statics': _tool_hexapod_ik_statics,
        'kenforma_composite_delamination': _tool_composite_delamination,
        'kenforma_aeroelastic_flutter': _tool_aeroelastic_flutter,
        'kenforma_cleanroom_hvac_iso14644': _tool_cleanroom_hvac_iso14644,
        'kenforma_lifecycle_lca_iso14040': _tool_lifecycle_lca_iso14040,
    }
