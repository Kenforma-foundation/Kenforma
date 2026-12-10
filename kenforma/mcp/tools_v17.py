"""Pure-Python sandboxed MCP v17 engineering & manufacturing tools (Sprint 71 Track 1).

Exposes 6 deterministic, zero-OCC MCP tools (98 -> 104 total — crossing 100+ tools!):
1. ``kenforma_optical_lens_raytrace``
2. ``kenforma_hydraulic_servo_bw``
3. ``kenforma_cfrp_3dp_layup``
4. ``kenforma_dfmea_fault_tree``
5. ``kenforma_adhesive_lap_joint``
6. ``kenforma_cmm_form_error``

Zero OCC, PyQt6, OpenGL, or LLM/HTTP imports at module load.
"""

from __future__ import annotations

from typing import Any, Callable

TOOLS_V17_NAMES = (
    'kenforma_optical_lens_raytrace',
    'kenforma_hydraulic_servo_bw',
    'kenforma_cfrp_3dp_layup',
    'kenforma_dfmea_fault_tree',
    'kenforma_adhesive_lap_joint',
    'kenforma_cmm_form_error',
)


def tools_v17_definitions() -> list[dict[str, Any]]:
    """MCP ``tools/list`` schema entries for the 6 Sprint 71 tools."""
    return [
        {
            'name': 'kenforma_optical_lens_raytrace',
            'description': 'Run thick-lens Lensmaker & 2x2 ABCD paraxial ray-trace (EFL/BFL, Airy spot & Seidel SA).',
            'inputSchema': {
                'type': 'object',
                'properties': {
                    'diameter_mm': {'type': 'number', 'default': 50.0},
                    'center_thickness_mm': {'type': 'number', 'default': 10.0},
                    'r1_mm': {'type': ['number', 'null']},
                    'r2_mm': {'type': ['number', 'null']},
                    'material': {'type': 'string', 'default': 'BK7'},
                    'wavelength_nm': {'type': 'number', 'default': 587.6},
                },
                'additionalProperties': False,
            },
        },
        {
            'name': 'kenforma_hydraulic_servo_bw',
            'description': 'Analyze hydraulic servo actuator bulk modulus, oil-column natural frequency, damping & bandwidth.',
            'inputSchema': {
                'type': 'object',
                'properties': {
                    'bore_diameter_mm': {'type': 'number'},
                    'rod_diameter_mm': {'type': 'number'},
                    'stroke_mm': {'type': 'number'},
                    'moving_mass_kg': {'type': 'number'},
                    'supply_pressure_mpa': {'type': 'number', 'default': 21.0},
                    'load_force_n': {'type': 'number', 'default': 5000.0},
                    'valve_rated_flow_lpm': {'type': 'number', 'default': 40.0},
                    'oil_preset': {'type': 'string', 'default': 'iso_vg46'},
                },
                'required': ['bore_diameter_mm', 'rod_diameter_mm', 'stroke_mm', 'moving_mass_kg'],
                'additionalProperties': False,
            },
        },
        {
            'name': 'kenforma_cfrp_3dp_layup',
            'description': 'Analyze continuous-fiber 3D-printed composite layup (Halpin-Tsai, CLT stiffness, turn radius & cost).',
            'inputSchema': {
                'type': 'object',
                'properties': {
                    'material_preset': {'type': 'string', 'default': 'carbon_onyx'},
                    'part_length_mm': {'type': 'number'},
                    'part_width_mm': {'type': 'number'},
                    'fill_pattern': {'type': 'string', 'default': 'isotropic'},
                    'lower_fiber_layers': {'type': 'integer', 'default': 4},
                    'upper_fiber_layers': {'type': 'integer', 'default': 4},
                    'core_matrix_layers': {'type': 'integer', 'default': 16},
                    'min_feature_radius_mm': {'type': 'number', 'default': 6.0},
                },
                'required': ['part_length_mm', 'part_width_mm'],
                'additionalProperties': False,
            },
        },
        {
            'name': 'kenforma_dfmea_fault_tree',
            'description': 'Run Design FMEA (RPN & AIAG-VDA Action Priority) or Fault-Tree minimal cut-sets & importance.',
            'inputSchema': {
                'type': 'object',
                'properties': {
                    'mode': {'type': 'string', 'enum': ['dfmea', 'fault_tree']},
                    'spec': {'type': 'object'},
                },
                'required': ['mode', 'spec'],
                'additionalProperties': False,
            },
        },
        {
            'name': 'kenforma_adhesive_lap_joint',
            'description': 'Analyze bonded adhesive lap (Volkersen shear + Goland-Reissner peel) or scarf joint.',
            'inputSchema': {
                'type': 'object',
                'properties': {
                    'mode': {'type': 'string', 'enum': ['lap', 'scarf'], 'default': 'lap'},
                    'spec': {'type': 'object'},
                },
                'required': ['spec'],
                'additionalProperties': False,
            },
        },
        {
            'name': 'kenforma_cmm_form_error',
            'description': 'Fit CMM probed points for GD&T roundness, flatness, or cylindricity with Nyquist sampling audit.',
            'inputSchema': {
                'type': 'object',
                'properties': {
                    'mode': {'type': 'string', 'enum': ['roundness', 'flatness', 'cylindricity']},
                    'points': {'type': 'array', 'items': {'type': 'array', 'items': {'type': 'number'}}},
                    'tolerance_mm': {'type': 'number', 'default': 0.05},
                    'feature_name': {'type': 'string', 'default': 'feature_1'},
                },
                'required': ['mode', 'points'],
                'additionalProperties': False,
            },
        },
    ]


def _tool_optical_lens_raytrace(args: dict[str, Any]) -> dict[str, Any]:
    from kenforma.physics.occ_optical_lens import OpticalLensSpec, analyze_optical_lens
    from kenforma.units import mm

    r1_raw = args.get('r1_mm', 100.0)
    r2_raw = args.get('r2_mm', -100.0)
    spec = OpticalLensSpec(
        diameter=float(args.get('diameter_mm', 50.0)) * mm,
        center_thickness=float(args.get('center_thickness_mm', 10.0)) * mm,
        r1=float(r1_raw) * mm if r1_raw is not None else None,
        r2=float(r2_raw) * mm if r2_raw is not None else None,
        material=str(args.get('material', 'BK7')),
        wavelength_nm=float(args.get('wavelength_nm', 587.6)),
    )
    return analyze_optical_lens(spec).to_dict()


def _tool_hydraulic_servo_bw(args: dict[str, Any]) -> dict[str, Any]:
    from kenforma.physics.hydraulic_servo import HydraulicServoSpec, analyze_hydraulic_servo_actuator
    from kenforma.units import mm

    spec = HydraulicServoSpec(
        bore_diameter=float(args['bore_diameter_mm']) * mm,
        rod_diameter=float(args['rod_diameter_mm']) * mm,
        stroke=float(args['stroke_mm']) * mm,
        moving_mass_kg=float(args['moving_mass_kg']),
        supply_pressure_mpa=float(args.get('supply_pressure_mpa', 21.0)),
        load_force_n=float(args.get('load_force_n', 5000.0)),
        valve_rated_flow_lpm=float(args.get('valve_rated_flow_lpm', 40.0)),
        oil_preset=str(args.get('oil_preset', 'iso_vg46')),
    )
    return analyze_hydraulic_servo_actuator(spec).to_dict()


def _tool_cfrp_3dp_layup(args: dict[str, Any]) -> dict[str, Any]:
    from kenforma.additive.continuous_fiber_3dp import (
        ContinuousFiberLayupSpec,
        analyze_continuous_fiber_layup,
        get_continuous_fiber_preset,
    )

    mat = get_continuous_fiber_preset(str(args.get('material_preset', 'carbon_onyx')))
    spec = ContinuousFiberLayupSpec(
        material=mat,
        part_length_mm=float(args['part_length_mm']),
        part_width_mm=float(args['part_width_mm']),
        fill_pattern=str(args.get('fill_pattern', 'isotropic')),
        lower_fiber_layers=int(args.get('lower_fiber_layers', 4)),
        upper_fiber_layers=int(args.get('upper_fiber_layers', 4)),
        core_matrix_layers=int(args.get('core_matrix_layers', 16)),
        min_feature_radius_mm=float(args.get('min_feature_radius_mm', 6.0)),
    )
    return analyze_continuous_fiber_layup(spec).to_dict()


def _build_ft_node(raw: dict[str, Any]) -> Any:
    from kenforma.plm.fmea_fault_tree import FaultTreeNode

    children = tuple(_build_ft_node(c) for c in raw.get('children', ()))
    prob = float(raw['probability']) if raw.get('probability') is not None else None
    return FaultTreeNode(
        name=str(raw['name']),
        gate=str(raw.get('gate', 'BASIC')),
        probability=prob,
        children=children,
    )


def _tool_dfmea_fault_tree(args: dict[str, Any]) -> dict[str, Any]:
    from kenforma.plm.fmea_fault_tree import FMEAItemSpec, analyze_dfmea, analyze_fault_tree

    mode = str(args['mode'])
    s = dict(args['spec'])
    if mode == 'dfmea':
        items = [
            FMEAItemSpec(
                item_id=str(it['item_id']),
                component=str(it['component']),
                failure_mode=str(it['failure_mode']),
                effect=str(it['effect']),
                severity=int(it['severity']),
                occurrence=int(it['occurrence']),
                detection=int(it['detection']),
                recommended_action=str(it.get('recommended_action', '')),
                mitigated_severity=int(it['mitigated_severity']) if it.get('mitigated_severity') is not None else None,
                mitigated_occurrence=int(it['mitigated_occurrence']) if it.get('mitigated_occurrence') is not None else None,
                mitigated_detection=int(it['mitigated_detection']) if it.get('mitigated_detection') is not None else None,
            )
            for it in s['items']
        ]
        return analyze_dfmea(str(s['assembly_name']), items).to_dict()
    if mode == 'fault_tree':
        return analyze_fault_tree(_build_ft_node(s['root'])).to_dict()
    raise ValueError(f"Unsupported mode {mode!r}; expected 'dfmea' or 'fault_tree'.")


def _tool_adhesive_lap_joint(args: dict[str, Any]) -> dict[str, Any]:
    from kenforma.fem.adhesive_lap_joint import (
        AdhesiveLapJointSpec,
        ScarfJointSpec,
        analyze_adhesive_lap_joint,
        analyze_scarf_joint,
    )
    from kenforma.units import mm

    mode = str(args.get('mode', 'lap'))
    s = dict(args['spec'])
    if mode == 'lap':
        spec = AdhesiveLapJointSpec(
            overlap_length=float(s['overlap_length_mm']) * mm,
            bond_width=float(s['bond_width_mm']) * mm,
            adherend1_thickness=float(s['adherend1_thickness_mm']) * mm,
            adhesive_thickness=float(s['adhesive_thickness_mm']) * mm,
            applied_load_n=float(s['applied_load_n']),
            adhesive_preset=str(s.get('adhesive_preset', 'epoxy_structural')),
            joint_type=str(s.get('joint_type', 'single_lap')),
        )
        return analyze_adhesive_lap_joint(spec).to_dict()
    if mode == 'scarf':
        spec = ScarfJointSpec(
            adherend_thickness=float(s['adherend_thickness_mm']) * mm,
            bond_width=float(s['bond_width_mm']) * mm,
            scarf_angle_deg=float(s['scarf_angle_deg']),
            applied_load_n=float(s['applied_load_n']),
            adhesive_preset=str(s.get('adhesive_preset', 'epoxy_structural')),
        )
        return analyze_scarf_joint(spec).to_dict()
    raise ValueError(f"Unsupported mode {mode!r}; expected 'lap' or 'scarf'.")


def _tool_cmm_form_error(args: dict[str, Any]) -> dict[str, Any]:
    from kenforma.tolerance.cmm_form_error import (
        fit_circle_roundness,
        fit_cylinder_cylindricity,
        fit_plane_flatness,
    )

    mode = str(args['mode'])
    pts = [[float(v) for v in row] for row in args['points']]
    tol = float(args.get('tolerance_mm', 0.05))
    name = str(args.get('feature_name', 'feature_1'))
    if mode == 'roundness':
        return fit_circle_roundness(pts, tolerance_mm=tol, feature_name=name).to_dict()
    if mode == 'flatness':
        return fit_plane_flatness(pts, tolerance_mm=tol, feature_name=name).to_dict()
    if mode == 'cylindricity':
        return fit_cylinder_cylindricity(pts, tolerance_mm=tol, feature_name=name).to_dict()
    raise ValueError(f"Unsupported mode {mode!r}; expected 'roundness', 'flatness', or 'cylindricity'.")


def tools_v17_dispatch() -> dict[str, Callable[[dict[str, Any]], dict[str, Any]]]:
    """Return dispatch map for the 6 Sprint 71 MCP v17 tools."""
    return {
        'kenforma_optical_lens_raytrace': _tool_optical_lens_raytrace,
        'kenforma_hydraulic_servo_bw': _tool_hydraulic_servo_bw,
        'kenforma_cfrp_3dp_layup': _tool_cfrp_3dp_layup,
        'kenforma_dfmea_fault_tree': _tool_dfmea_fault_tree,
        'kenforma_adhesive_lap_joint': _tool_adhesive_lap_joint,
        'kenforma_cmm_form_error': _tool_cmm_form_error,
    }
