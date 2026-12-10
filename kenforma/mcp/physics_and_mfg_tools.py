"""Pure-Python sandboxed MCP v5 engineering & physics tools (Sprint 25 Track 1).

Exposes 7 deterministic, zero-OCC MCP tools (23 -> 30 total):
1. ``kenforma_beam_and_buckling``
2. ``kenforma_iso286_fit_and_pressfit``
3. ``kenforma_pressure_vessel``
4. ``kenforma_composite_laminate``
5. ``kenforma_thermal_transfer``
6. ``kenforma_vibration_and_critical_speed``
7. ``kenforma_should_cost``

Zero OCC, PyQt6, OpenGL, or LLM/HTTP imports at module load.
"""

from __future__ import annotations

from typing import Any

PHYSICS_MFG_TOOL_NAMES = (
    'kenforma_beam_and_buckling',
    'kenforma_iso286_fit_and_pressfit',
    'kenforma_pressure_vessel',
    'kenforma_composite_laminate',
    'kenforma_thermal_transfer',
    'kenforma_vibration_and_critical_speed',
    'kenforma_should_cost',
)


def physics_and_mfg_tool_definitions() -> list[dict[str, Any]]:
    """MCP ``tools/list`` schema entries for the 7 Sprint 25 tools."""
    return [
        {
            'name': 'kenforma_beam_and_buckling',
            'description': 'Analyze Euler-Bernoulli beam bending and/or Euler/Johnson column buckling.',
            'inputSchema': {
                'type': 'object',
                'properties': {
                    'section': {'type': 'object'},
                    'beam': {'type': 'object'},
                    'buckling': {'type': 'object'},
                },
                'required': ['section'],
                'additionalProperties': False,
            },
        },
        {
            'name': 'kenforma_iso286_fit_and_pressfit',
            'description': 'Compute ISO 286 limits & fits (e.g. H7/g6, H7/p6) and/or Lame press-fit torque.',
            'inputSchema': {
                'type': 'object',
                'properties': {
                    'fit': {'type': 'object'},
                    'press_fit': {'type': 'object'},
                },
                'additionalProperties': False,
            },
        },
        {
            'name': 'kenforma_pressure_vessel',
            'description': 'Analyze thin-wall (ASME BPVC Sec VIII Div 1) or thick-wall Lame pressure vessels.',
            'inputSchema': {
                'type': 'object',
                'properties': {
                    'mode': {'type': 'string', 'enum': ['thin_wall', 'thick_wall']},
                    'spec': {'type': 'object'},
                },
                'required': ['mode', 'spec'],
                'additionalProperties': False,
            },
        },
        {
            'name': 'kenforma_composite_laminate',
            'description': 'Run Classical Laminate Theory (ABD matrix, Tsai-Wu & Max-Stress First-Ply Failure).',
            'inputSchema': {
                'type': 'object',
                'properties': {
                    'plies': {'type': 'array', 'items': {'type': 'object'}},
                    'force_n_per_mm': {'type': 'array', 'items': {'type': 'number'}},
                    'moment_n_mm_per_mm': {'type': 'array', 'items': {'type': 'number'}},
                },
                'required': ['plies'],
                'additionalProperties': False,
            },
        },
        {
            'name': 'kenforma_thermal_transfer',
            'description': 'Analyze 1D composite-wall conduction, convective cooling fins, or Stefan-Boltzmann radiation.',
            'inputSchema': {
                'type': 'object',
                'properties': {
                    'mode': {'type': 'string', 'enum': ['composite_wall', 'cooling_fin', 'radiation']},
                    'spec': {'type': 'object'},
                },
                'required': ['mode', 'spec'],
                'additionalProperties': False,
            },
        },
        {
            'name': 'kenforma_vibration_and_critical_speed',
            'description': 'Analyze SDOF harmonic vibration/transmissibility and/or Dunkerley shaft critical speed.',
            'inputSchema': {
                'type': 'object',
                'properties': {
                    'sdof': {'type': 'object'},
                    'critical_speed': {'type': 'object'},
                },
                'additionalProperties': False,
            },
        },
        {
            'name': 'kenforma_should_cost',
            'description': 'Estimate manufacturing should-cost (CNC, sheet metal, molding, AM) and compare volume curves.',
            'inputSchema': {
                'type': 'object',
                'properties': {
                    'estimate': {'type': 'object'},
                    'compare': {'type': 'object'},
                },
                'additionalProperties': False,
            },
        },
    ]


def _build_section(sec: dict[str, Any]):
    from kenforma.physics.beam_mechanics import (
        circular_section,
        hollow_rect_section,
        i_beam_section,
        rect_section,
        tube_section,
    )
    from kenforma.units import mm

    kind = str(sec['kind']).strip().lower()
    if kind == 'rect':
        return rect_section(float(sec['width_mm']) * mm, float(sec['height_mm']) * mm)
    if kind == 'hollow_rect':
        return hollow_rect_section(float(sec['width_mm']) * mm, float(sec['height_mm']) * mm, float(sec['wall_mm']) * mm)
    if kind == 'circular':
        return circular_section(float(sec['diameter_mm']) * mm)
    if kind == 'tube':
        return tube_section(float(sec['outer_dia_mm']) * mm, float(sec['wall_mm']) * mm)
    if kind == 'i_beam':
        return i_beam_section(
            float(sec['flange_width_mm']) * mm,
            float(sec['total_height_mm']) * mm,
            float(sec['flange_thick_mm']) * mm,
            float(sec['web_thick_mm']) * mm,
        )
    raise ValueError(f'Unknown section kind {kind!r}.')


def tool_beam_and_buckling(args: dict[str, Any]) -> dict[str, Any]:
    from kenforma.physics.beam_mechanics import analyze_beam, analyze_column_buckling
    from kenforma.units import mm

    has_beam = args.get('beam') is not None
    has_buck = args.get('buckling') is not None
    if not has_beam and not has_buck:
        return {'ok': False, 'error_type': 'ValueError', 'error': 'Provide beam and/or buckling.'}

    section = _build_section(args['section'])
    out: dict[str, Any] = {'ok': True, 'section': section.to_dict()}
    if has_beam:
        b = args['beam']
        out['beam'] = analyze_beam(
            span=float(b['span_mm']) * mm,
            section=section,
            elastic_modulus_gpa=float(b['elastic_modulus_gpa']),
            load_n=float(b['load_n']),
            support_type=str(b.get('support_type', 'cantilever')),
            load_type=str(b.get('load_type', 'point_end')),
            n_stations=int(b.get('n_stations', 21)),
        ).to_dict()
    if has_buck:
        c = args['buckling']
        out['buckling'] = analyze_column_buckling(
            length=float(c['length_mm']) * mm,
            section=section,
            elastic_modulus_gpa=float(c['elastic_modulus_gpa']),
            yield_strength_mpa=float(c['yield_strength_mpa']),
            axial_load_n=float(c['axial_load_n']),
            end_condition=str(c.get('end_condition', 'pinned_pinned')),
        ).to_dict()
    return out


def tool_iso286_fit_and_pressfit(args: dict[str, Any]) -> dict[str, Any]:
    from kenforma.tolerance.iso286_fits import compute_iso286_fit, compute_press_fit_torque
    from kenforma.units import mm

    has_fit = args.get('fit') is not None
    has_pf = args.get('press_fit') is not None
    if not has_fit and not has_pf:
        return {'ok': False, 'error_type': 'ValueError', 'error': 'Provide fit and/or press_fit.'}

    out: dict[str, Any] = {'ok': True}
    if has_fit:
        f = args['fit']
        out['fit'] = compute_iso286_fit(
            nominal_diameter=float(f['nominal_diameter_mm']) * mm,
            hole_spec=str(f.get('hole_spec', 'H7')),
            shaft_spec=str(f.get('shaft_spec', 'g6')),
        ).to_dict()
    if has_pf:
        p = args['press_fit']
        out['press_fit'] = compute_press_fit_torque(
            nominal_diameter=float(p['nominal_diameter_mm']) * mm,
            hub_outer_diameter=float(p['hub_outer_diameter_mm']) * mm,
            engagement_length=float(p['engagement_length_mm']) * mm,
            radial_interference=float(p['radial_interference_mm']) * mm,
            elastic_modulus_gpa=float(p.get('elastic_modulus_gpa', 207.0)),
            poisson_ratio=float(p.get('poisson_ratio', 0.3)),
            friction_coeff=float(p.get('friction_coeff', 0.15)),
        ).to_dict()
    return out


def tool_pressure_vessel(args: dict[str, Any]) -> dict[str, Any]:
    from kenforma.fem.pressure_vessels import analyze_thick_wall_lame, analyze_thin_wall_vessel
    from kenforma.units import mm

    mode = str(args['mode']).strip().lower()
    s = args['spec']
    if mode == 'thin_wall':
        res = analyze_thin_wall_vessel(
            inner_radius=float(s['inner_radius_mm']) * mm,
            wall_thickness=float(s['wall_thickness_mm']) * mm,
            internal_pressure_mpa=float(s['internal_pressure_mpa']),
            vessel_type=str(s.get('vessel_type', 'cylindrical')),
            allowable_stress_mpa=float(s.get('allowable_stress_mpa', 138.0)),
            weld_efficiency=float(s.get('weld_efficiency', 1.0)),
        )
        return {'ok': True, 'mode': mode, 'result': res.to_dict()}
    if mode == 'thick_wall':
        res = analyze_thick_wall_lame(
            inner_radius=float(s['inner_radius_mm']) * mm,
            outer_radius=float(s['outer_radius_mm']) * mm,
            internal_pressure_mpa=float(s['internal_pressure_mpa']),
            external_pressure_mpa=float(s.get('external_pressure_mpa', 0.0)),
            elastic_modulus_gpa=float(s.get('elastic_modulus_gpa', 207.0)),
            poisson_ratio=float(s.get('poisson_ratio', 0.3)),
            end_condition=str(s.get('end_condition', 'closed')),
        )
        return {'ok': True, 'mode': mode, 'result': res.to_dict()}
    return {'ok': False, 'error_type': 'ValueError', 'error': f'Unknown pressure_vessel mode {mode!r}.'}


def tool_composite_laminate(args: dict[str, Any]) -> dict[str, Any]:
    from kenforma.fem.composites import LaminatePly, analyze_laminate
    from kenforma.units import mm

    raw_plies = args.get('plies')
    if not isinstance(raw_plies, list) or not raw_plies:
        return {'ok': False, 'error_type': 'ValueError', 'error': 'plies must be a non-empty list.'}
    plies = [
        LaminatePly(
            angle_deg=float(p['angle_deg']),
            thickness=float(p['thickness_mm']) * mm,
            material=str(p.get('material', 'carbon_epoxy_t300')),
        )
        for p in raw_plies
    ]
    force = tuple(float(v) for v in args.get('force_n_per_mm', (0.0, 0.0, 0.0)))
    moment = tuple(float(v) for v in args.get('moment_n_mm_per_mm', (0.0, 0.0, 0.0)))
    res = analyze_laminate(plies, force_n_per_mm=force, moment_n_mm_per_mm=moment)
    return {'ok': True, 'result': res.to_dict()}


def tool_thermal_transfer(args: dict[str, Any]) -> dict[str, Any]:
    from kenforma.physics.thermal_transfer import (
        ThermalLayer,
        analyze_composite_wall,
        analyze_cooling_fin,
        compute_radiation_heat_transfer,
    )
    from kenforma.units import mm

    mode = str(args['mode']).strip().lower()
    s = args['spec']
    if mode == 'composite_wall':
        layers = [
            ThermalLayer(str(ly['name']), float(ly['thickness_mm']) * mm, float(ly['conductivity_w_mk']))
            for ly in s['layers']
        ]
        res = analyze_composite_wall(
            layers=layers,
            area_mm2=float(s['area_mm2']),
            t_hot_c=float(s['t_hot_c']),
            t_cold_c=float(s['t_cold_c']),
            h_hot_w_m2k=None if s.get('h_hot_w_m2k') is None else float(s['h_hot_w_m2k']),
            h_cold_w_m2k=None if s.get('h_cold_w_m2k') is None else float(s['h_cold_w_m2k']),
        )
        return {'ok': True, 'mode': mode, 'result': res.to_dict()}
    if mode == 'cooling_fin':
        res = analyze_cooling_fin(
            length=float(s['length_mm']) * mm,
            thickness=float(s['thickness_mm']) * mm,
            width=float(s['width_mm']) * mm,
            conductivity_w_mk=float(s['conductivity_w_mk']),
            h_conv_w_m2k=float(s['h_conv_w_m2k']),
            t_base_c=float(s['t_base_c']),
            t_ambient_c=float(s['t_ambient_c']),
            tip_condition=str(s.get('tip_condition', 'insulated')),
        )
        return {'ok': True, 'mode': mode, 'result': res.to_dict()}
    if mode == 'radiation':
        res = compute_radiation_heat_transfer(
            area_mm2=float(s['area_mm2']),
            emissivity=float(s['emissivity']),
            t_surface_c=float(s['t_surface_c']),
            t_ambient_c=float(s['t_ambient_c']),
        )
        return {'ok': True, 'mode': mode, 'result': res.to_dict()}
    return {'ok': False, 'error_type': 'ValueError', 'error': f'Unknown thermal_transfer mode {mode!r}.'}


def tool_vibration_and_critical_speed(args: dict[str, Any]) -> dict[str, Any]:
    from kenforma.fem.vibration_dynamics import analyze_sdof_vibration, analyze_shaft_critical_speed
    from kenforma.units import mm

    has_sdof = args.get('sdof') is not None
    has_cs = args.get('critical_speed') is not None
    if not has_sdof and not has_cs:
        return {'ok': False, 'error_type': 'ValueError', 'error': 'Provide sdof and/or critical_speed.'}

    out: dict[str, Any] = {'ok': True}
    if has_sdof:
        s = args['sdof']
        out['sdof'] = analyze_sdof_vibration(
            mass_kg=float(s['mass_kg']),
            stiffness_n_m=float(s['stiffness_n_m']),
            damping_ratio=float(s['damping_ratio']),
            excitation_freq_hz=float(s['excitation_freq_hz']),
            force_amplitude_n=float(s.get('force_amplitude_n', 1.0)),
        ).to_dict()
    if has_cs:
        c = args['critical_speed']
        out['critical_speed'] = analyze_shaft_critical_speed(
            span=float(c['span_mm']) * mm,
            shaft_diameter=float(c['shaft_diameter_mm']) * mm,
            elastic_modulus_gpa=float(c['elastic_modulus_gpa']),
            disk_masses_kg=[float(m) for m in c['disk_masses_kg']],
            disk_positions=[float(p) * mm for p in c['disk_positions_mm']],
            operating_rpm=float(c['operating_rpm']),
            density_kg_m3=float(c.get('density_kg_m3', 7850.0)),
        ).to_dict()
    return out


def tool_should_cost(args: dict[str, Any]) -> dict[str, Any]:
    from kenforma.plm.cost_estimator import compare_processes, estimate_manufacturing_cost

    has_est = args.get('estimate') is not None
    has_cmp = args.get('compare') is not None
    if not has_est and not has_cmp:
        return {'ok': False, 'error_type': 'ValueError', 'error': 'Provide estimate and/or compare.'}

    out: dict[str, Any] = {'ok': True}
    if has_est:
        e = args['estimate']
        out['estimate'] = estimate_manufacturing_cost(
            process=str(e.get('process', 'cnc_3axis')),
            part_volume_cm3=float(e['part_volume_cm3']),
            bounding_volume_cm3=float(e['bounding_volume_cm3']),
            material=str(e.get('material', 'aluminum_6061')),
            quantity=int(e.get('quantity', 100)),
            complexity_factor=float(e.get('complexity_factor', 1.0)),
            setup_cost_usd=None if e.get('setup_cost_usd') is None else float(e['setup_cost_usd']),
            tooling_cost_usd=None if e.get('tooling_cost_usd') is None else float(e['tooling_cost_usd']),
        ).to_dict()
    if has_cmp:
        c = args['compare']
        out['compare'] = compare_processes(
            part_volume_cm3=float(c['part_volume_cm3']),
            bounding_volume_cm3=float(c['bounding_volume_cm3']),
            material=str(c.get('material', 'aluminum_6061')),
            quantities=tuple(int(q) for q in c.get('quantities', (1, 10, 100, 1000, 10000))),
            processes=tuple(str(p) for p in c.get('processes', ('am_fdm', 'cnc_3axis', 'injection_molding'))),
            complexity_factor=float(c.get('complexity_factor', 1.0)),
        ).to_dict()
    return out
