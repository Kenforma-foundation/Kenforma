"""Pure-Python sandboxed MCP v11 engineering & manufacturing tools (Sprint 51 Track 1).

Exposes 6 deterministic, zero-OCC MCP tools (62 -> 68 total):
1. ``kenforma_heat_exchanger_sizing``
2. ``kenforma_roll_hydroforming``
3. ``kenforma_pillow_block_sizing``
4. ``kenforma_supplier_rfq_eval``
5. ``kenforma_acoustic_panel_tl``
6. ``kenforma_graded_lattice_cost``

Zero OCC, PyQt6, OpenGL, or LLM/HTTP imports at module load.
"""

from __future__ import annotations

from typing import Any, Callable

TOOLS_V11_NAMES = (
    'kenforma_heat_exchanger_sizing',
    'kenforma_roll_hydroforming',
    'kenforma_pillow_block_sizing',
    'kenforma_supplier_rfq_eval',
    'kenforma_acoustic_panel_tl',
    'kenforma_graded_lattice_cost',
)


def tools_v11_definitions() -> list[dict[str, Any]]:
    """MCP ``tools/list`` schema entries for the 6 Sprint 51 tools."""
    return [
        {
            'name': 'kenforma_heat_exchanger_sizing',
            'description': 'Size a TEMA shell-and-tube heat exchanger (Dittus-Boelter tube + Kern shell, LMTD & dP).',
            'inputSchema': {
                'type': 'object',
                'properties': {
                    'shell_id_mm': {'type': 'number'},
                    'tube_od_mm': {'type': 'number'},
                    'tube_wall_mm': {'type': 'number'},
                    'tube_pitch_mm': {'type': 'number'},
                    'tube_length_mm': {'type': 'number'},
                    'baffle_spacing_mm': {'type': 'number'},
                    'hot_mass_flow_kg_s': {'type': 'number'},
                    'hot_t_in_c': {'type': 'number'},
                    'hot_t_out_c': {'type': 'number'},
                    'cold_mass_flow_kg_s': {'type': 'number'},
                    'cold_t_in_c': {'type': 'number'},
                    'cold_t_out_c': {'type': 'number'},
                    'layout': {'type': 'string', 'default': 'triangular'},
                    'tube_passes': {'type': 'integer', 'default': 1},
                },
                'required': [
                    'shell_id_mm', 'tube_od_mm', 'tube_wall_mm', 'tube_pitch_mm',
                    'tube_length_mm', 'baffle_spacing_mm', 'hot_mass_flow_kg_s',
                    'hot_t_in_c', 'hot_t_out_c', 'cold_mass_flow_kg_s', 'cold_t_in_c', 'cold_t_out_c',
                ],
                'additionalProperties': False,
            },
        },
        {
            'name': 'kenforma_roll_hydroforming',
            'description': 'Analyze sheet-metal roll-forming flower progression or tube hydroforming process window.',
            'inputSchema': {
                'type': 'object',
                'properties': {
                    'mode': {'type': 'string', 'enum': ['roll_forming', 'hydroforming']},
                    'spec': {'type': 'object'},
                },
                'required': ['mode', 'spec'],
                'additionalProperties': False,
            },
        },
        {
            'name': 'kenforma_pillow_block_sizing',
            'description': 'Size a pillow-block bearing housing (fit check, bolt prying, wall stress & thermal dissipation).',
            'inputSchema': {
                'type': 'object',
                'properties': {
                    'bearing_od_mm': {'type': 'number'},
                    'bearing_width_mm': {'type': 'number'},
                    'shaft_height_mm': {'type': 'number'},
                    'radial_load_n': {'type': 'number'},
                    'axial_load_n': {'type': 'number', 'default': 0.0},
                    'shaft_rpm': {'type': 'number', 'default': 1500.0},
                    'base_length_mm': {'type': 'number', 'default': 150.0},
                    'base_width_mm': {'type': 'number', 'default': 45.0},
                    'base_thickness_mm': {'type': 'number', 'default': 16.0},
                    'bolt_spacing_mm': {'type': 'number', 'default': 115.0},
                    'bolt_diameter_mm': {'type': 'number', 'default': 12.0},
                },
                'required': ['bearing_od_mm', 'bearing_width_mm', 'shaft_height_mm', 'radial_load_n'],
                'additionalProperties': False,
            },
        },
        {
            'name': 'kenforma_supplier_rfq_eval',
            'description': 'Evaluate multi-vendor RFQ quotes across price-break tiers/AVL and/or should-cost sensitivity.',
            'inputSchema': {
                'type': 'object',
                'properties': {
                    'rfq': {'type': 'object'},
                    'sensitivity': {'type': 'object'},
                },
                'additionalProperties': False,
            },
        },
        {
            'name': 'kenforma_acoustic_panel_tl',
            'description': 'Compute single-panel or double-wall acoustic transmission loss TL(f), coincidence f_c & STC rating.',
            'inputSchema': {
                'type': 'object',
                'properties': {
                    'mode': {'type': 'string', 'enum': ['single_panel', 'double_wall']},
                    'spec': {'type': 'object'},
                },
                'required': ['mode', 'spec'],
                'additionalProperties': False,
            },
        },
        {
            'name': 'kenforma_graded_lattice_cost',
            'description': 'Analyze functionally graded AM lattice modulus/mass/SF and/or LPBF powder-bed batch cost.',
            'inputSchema': {
                'type': 'object',
                'properties': {
                    'lattice': {'type': 'object'},
                    'powder_bed_cost': {'type': 'object'},
                },
                'additionalProperties': False,
            },
        },
    ]


def tool_heat_exchanger_sizing(args: dict[str, Any]) -> dict[str, Any]:
    from kenforma.physics.occ_heat_exchanger import size_shell_and_tube_hx
    from kenforma.units import mm

    res = size_shell_and_tube_hx(
        shell_id=float(args['shell_id_mm']) * mm,
        tube_od=float(args['tube_od_mm']) * mm,
        tube_wall=float(args['tube_wall_mm']) * mm,
        tube_pitch=float(args['tube_pitch_mm']) * mm,
        tube_length=float(args['tube_length_mm']) * mm,
        baffle_spacing=float(args['baffle_spacing_mm']) * mm,
        hot_mass_flow_kg_s=float(args['hot_mass_flow_kg_s']),
        hot_t_in_c=float(args['hot_t_in_c']),
        hot_t_out_c=float(args['hot_t_out_c']),
        cold_mass_flow_kg_s=float(args['cold_mass_flow_kg_s']),
        cold_t_in_c=float(args['cold_t_in_c']),
        cold_t_out_c=float(args['cold_t_out_c']),
        layout=str(args.get('layout', 'triangular')),
        tube_passes=int(args.get('tube_passes', 1)),
    )
    return {'ok': True, 'result': res.to_dict()}


def tool_roll_hydroforming(args: dict[str, Any]) -> dict[str, Any]:
    from kenforma.sheet_metal.roll_hydroforming import analyze_tube_hydroforming, design_roll_forming_flower
    from kenforma.units import mm

    mode = str(args['mode']).strip().lower()
    s = args['spec']
    if mode == 'roll_forming':
        res = design_roll_forming_flower(
            leg_height=float(s['leg_height_mm']) * mm,
            thickness=float(s['thickness_mm']) * mm,
            bend_radius=float(s['bend_radius_mm']) * mm,
            final_angle_deg=float(s['final_angle_deg']),
            station_pitch=float(s['station_pitch_mm']) * mm,
            material=str(s.get('material', 'steel_mild_1018')),
            forming_angle_deg=float(s.get('forming_angle_deg', 1.25)),
        )
        return {'ok': True, 'mode': mode, 'result': res.to_dict()}
    if mode == 'hydroforming':
        res = analyze_tube_hydroforming(
            outer_diameter=float(s['outer_diameter_mm']) * mm,
            wall_thickness=float(s['wall_thickness_mm']) * mm,
            tube_length=float(s['tube_length_mm']) * mm,
            target_corner_radius=float(s['target_corner_radius_mm']) * mm,
            material=str(s.get('material', 'steel_mild_1018')),
        )
        return {'ok': True, 'mode': mode, 'result': res.to_dict()}
    return {'ok': False, 'error_type': 'ValueError', 'error': f'Unknown roll_hydroforming mode {mode!r}.'}


def tool_pillow_block_sizing(args: dict[str, Any]) -> dict[str, Any]:
    from kenforma.toolbox.occ_pillow_block import size_pillow_block
    from kenforma.units import mm

    res = size_pillow_block(
        bearing_od=float(args['bearing_od_mm']) * mm,
        bearing_width=float(args['bearing_width_mm']) * mm,
        shaft_height=float(args['shaft_height_mm']) * mm,
        radial_load_n=float(args['radial_load_n']),
        axial_load_n=float(args.get('axial_load_n', 0.0)),
        shaft_rpm=float(args.get('shaft_rpm', 1500.0)),
        base_length=float(args.get('base_length_mm', 150.0)) * mm,
        base_width=float(args.get('base_width_mm', 45.0)) * mm,
        base_thickness=float(args.get('base_thickness_mm', 16.0)) * mm,
        bolt_spacing=float(args.get('bolt_spacing_mm', 115.0)) * mm,
        bolt_diameter=float(args.get('bolt_diameter_mm', 12.0)) * mm,
    )
    return {'ok': True, 'result': res.to_dict()}


def tool_supplier_rfq_eval(args: dict[str, Any]) -> dict[str, Any]:
    from kenforma.plm.supplier_rfq import (
        PriceBreakTier,
        SupplierQuote,
        analyze_should_cost_sensitivity,
        evaluate_rfq_quotes,
    )

    has_rfq = args.get('rfq') is not None
    has_sens = args.get('sensitivity') is not None
    if not (has_rfq or has_sens):
        return {'ok': False, 'error_type': 'ValueError', 'error': 'Provide rfq and/or sensitivity.'}
    out: dict[str, Any] = {'ok': True}
    if has_rfq:
        r = args['rfq']
        quotes = [
            SupplierQuote(
                vendor_id=str(q['vendor_id']),
                vendor_name=str(q['vendor_name']),
                part_number=str(q['part_number']),
                tiers=tuple(PriceBreakTier(int(t['min_qty']), float(t['unit_price_usd'])) for t in q['tiers']),
                nre_tooling_usd=float(q.get('nre_tooling_usd', 0.0)),
                lead_time_days=float(q.get('lead_time_days', 14.0)),
                freight_pct=float(q.get('freight_pct', 3.0)),
                quality_ppm=float(q.get('quality_ppm', 150.0)),
                avl_status=str(q.get('avl_status', 'approved')),
            )
            for q in r['quotes']
        ]
        sc = None if r.get('should_cost_usd') is None else float(r['should_cost_usd'])
        out['rfq'] = evaluate_rfq_quotes(
            quotes,
            order_qty=int(r['order_qty']),
            target_lead_time_days=float(r.get('target_lead_time_days', 14.0)),
            should_cost_usd=sc,
            require_avl_approved=bool(r.get('require_avl_approved', False)),
        ).to_dict()
    if has_sens:
        s = args['sensitivity']
        out['sensitivity'] = analyze_should_cost_sensitivity(
            base_material_usd=float(s['base_material_usd']),
            base_labor_usd=float(s['base_labor_usd']),
            base_overhead_usd=float(s['base_overhead_usd']),
        ).to_dict()
    return out


def tool_acoustic_panel_tl(args: dict[str, Any]) -> dict[str, Any]:
    from kenforma.fem.acoustic_panel import analyze_double_wall_tl, analyze_single_panel_tl
    from kenforma.units import mm

    mode = str(args['mode']).strip().lower()
    s = args['spec']
    freqs = None if s.get('freqs_hz') is None else [float(f) for f in s['freqs_hz']]
    if mode == 'single_panel':
        res = analyze_single_panel_tl(
            thickness=float(s['thickness_mm']) * mm,
            material=str(s.get('material', 'aluminum_6061')),
            freqs_hz=freqs,
        )
        return {'ok': True, 'mode': mode, 'result': res.to_dict()}
    if mode == 'double_wall':
        res = analyze_double_wall_tl(
            thickness_1=float(s['thickness_1_mm']) * mm,
            thickness_2=float(s['thickness_2_mm']) * mm,
            air_gap=float(s['air_gap_mm']) * mm,
            material_1=str(s.get('material_1', 'gypsum_board')),
            material_2=str(s.get('material_2', 'gypsum_board')),
            freqs_hz=freqs,
        )
        return {'ok': True, 'mode': mode, 'result': res.to_dict()}
    return {'ok': False, 'error_type': 'ValueError', 'error': f'Unknown acoustic_panel mode {mode!r}.'}


def tool_graded_lattice_cost(args: dict[str, Any]) -> dict[str, Any]:
    from kenforma.additive.graded_lattice_cost import (
        PowderBedCostSpec,
        analyze_graded_lattice,
        estimate_powder_bed_cost,
    )
    from kenforma.units import mm

    has_lat = args.get('lattice') is not None
    has_cost = args.get('powder_bed_cost') is not None
    if not (has_lat or has_cost):
        return {'ok': False, 'error_type': 'ValueError', 'error': 'Provide lattice and/or powder_bed_cost.'}
    out: dict[str, Any] = {'ok': True}
    if has_lat:
        lt = args['lattice']
        zones = [(float(z[0]) * mm, float(z[1])) for z in lt['zones']]
        out['lattice'] = analyze_graded_lattice(
            zones,
            topology=str(lt.get('topology', 'gyroid')),
            solid_modulus_gpa=float(lt.get('solid_modulus_gpa', 110.0)),
            solid_yield_mpa=float(lt.get('solid_yield_mpa', 880.0)),
            solid_density_g_cm3=float(lt.get('solid_density_g_cm3', 4.43)),
            cross_section_area_mm2=float(lt.get('cross_section_area_mm2', 400.0)),
            axial_load_n=float(lt.get('axial_load_n', 10000.0)),
        ).to_dict()
    if has_cost:
        c = args['powder_bed_cost']
        spec = PowderBedCostSpec(
            part_volume_cm3=float(c['part_volume_cm3']),
            support_volume_cm3=float(c.get('support_volume_cm3', 0.0)),
            build_height=float(c['build_height_mm']) * mm,
            batch_size=int(c.get('batch_size', 1)),
        )
        out['powder_bed_cost'] = estimate_powder_bed_cost(spec).to_dict()
    return out


def tools_v11_dispatch() -> dict[str, Callable[[dict[str, Any]], dict[str, Any]]]:
    """Return dispatch map for all 6 MCP v11 tools."""
    return {
        'kenforma_heat_exchanger_sizing': tool_heat_exchanger_sizing,
        'kenforma_roll_hydroforming': tool_roll_hydroforming,
        'kenforma_pillow_block_sizing': tool_pillow_block_sizing,
        'kenforma_supplier_rfq_eval': tool_supplier_rfq_eval,
        'kenforma_acoustic_panel_tl': tool_acoustic_panel_tl,
        'kenforma_graded_lattice_cost': tool_graded_lattice_cost,
    }
