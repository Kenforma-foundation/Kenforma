"""Pure-Python sandboxed MCP engineering analysis tools (Sprint 21 Track 1).

Exposes four deterministic, zero-OCC MCP tools to external AI agents:
1. ``kenforma_tolerance_stackup`` — Worst-Case / RSS / Monte Carlo + optional MMC/LMC bonus.
2. ``kenforma_mass_properties`` — analytical box/cylinder, mesh mass properties, and assembly rollup.
3. ``kenforma_fatigue_and_bolts`` — Basquin/Goodman/Miner fatigue life and/or bolted joint preload/slip.
4. ``kenforma_design_power_transmission`` — spur/helical gear pair, compression spring, or ISO 281 bearing L10.

Zero OCC, PyQt6, OpenGL, or LLM/HTTP imports at module load.
"""

from __future__ import annotations

from typing import Any

ENGINEERING_TOOL_NAMES = (
    'kenforma_tolerance_stackup',
    'kenforma_mass_properties',
    'kenforma_fatigue_and_bolts',
    'kenforma_design_power_transmission',
)


def engineering_tool_definitions() -> list[dict[str, Any]]:
    """MCP ``tools/list`` schema entries for the 4 Sprint 21 engineering tools."""
    return [
        {
            'name': 'kenforma_tolerance_stackup',
            'description': (
                'Run 1D tolerance stack-up (Worst-Case, RSS Cp/Cpk, seeded Monte Carlo) '
                'and optional ASME Y14.5 MMC/LMC bonus tolerance & virtual condition.'
            ),
            'inputSchema': {
                'type': 'object',
                'properties': {
                    'dimensions': {'type': 'array', 'items': {'type': 'object'}},
                    'spec_min_mm': {'type': 'number'},
                    'spec_max_mm': {'type': 'number'},
                    'seed': {'type': 'integer', 'default': 42},
                    'samples': {'type': 'integer', 'default': 10000},
                    'bonus': {'type': 'object'},
                },
                'additionalProperties': False,
            },
        },
        {
            'name': 'kenforma_mass_properties',
            'description': (
                'Compute mass, CoG, inertia tensor, and principal axes for a box, cylinder, '
                'triangle mesh, or multi-component SE(3) assembly.'
            ),
            'inputSchema': {
                'type': 'object',
                'properties': {
                    'mode': {'type': 'string', 'enum': ['box', 'cylinder', 'mesh', 'assembly']},
                    'spec': {'type': 'object'},
                    'components': {'type': 'array', 'items': {'type': 'object'}},
                },
                'required': ['mode'],
                'additionalProperties': False,
            },
        },
        {
            'name': 'kenforma_fatigue_and_bolts',
            'description': (
                'Run Basquin/Goodman/Gerber/Soderberg + Palmgren-Miner fatigue analysis '
                'and/or bolted joint preload, separation, proof-yield, and friction-slip audit.'
            ),
            'inputSchema': {
                'type': 'object',
                'properties': {
                    'fatigue': {'type': 'object'},
                    'bolted_joint': {'type': 'object'},
                },
                'additionalProperties': False,
            },
        },
        {
            'name': 'kenforma_design_power_transmission',
            'description': (
                'Design a spur/helical gear pair, compression spring, or compute ISO 281 '
                'bearing L10 / L10h fatigue life.'
            ),
            'inputSchema': {
                'type': 'object',
                'properties': {
                    'kind': {'type': 'string', 'enum': ['gear_pair', 'compression_spring', 'bearing_l10']},
                    'spec': {'type': 'object'},
                },
                'required': ['kind', 'spec'],
                'additionalProperties': False,
            },
        },
    ]


def tool_tolerance_stackup(args: dict[str, Any]) -> dict[str, Any]:
    from kenforma.tolerance import ToleranceDimension, analyze_stackup, compute_bonus_tolerance
    from kenforma.units import mm

    has_stack = 'dimensions' in args and args['dimensions'] is not None
    has_bonus = 'bonus' in args and args['bonus'] is not None
    if not has_stack and not has_bonus:
        return {'ok': False, 'error_type': 'ValueError', 'error': 'Provide dimensions and/or bonus.'}

    out: dict[str, Any] = {'ok': True}
    if has_stack:
        raw_dims = args['dimensions']
        if not isinstance(raw_dims, list) or not raw_dims:
            return {'ok': False, 'error_type': 'ValueError', 'error': 'dimensions must be a non-empty list.'}
        dims = [
            ToleranceDimension(
                name=str(d['name']),
                nominal=float(d['nominal_mm']) * mm,
                plus_tol=float(d['plus_tol_mm']) * mm,
                minus_tol=float(d['minus_tol_mm']) * mm,
                sign=int(d.get('sign', 1)),
                distribution=str(d.get('distribution', 'normal')),
                sigma_level=float(d.get('sigma_level', 3.0)),
            )
            for d in raw_dims
        ]
        res = analyze_stackup(
            dims,
            spec_min=float(args['spec_min_mm']) * mm,
            spec_max=float(args['spec_max_mm']) * mm,
            seed=int(args.get('seed', 42)),
            samples=int(args.get('samples', 10000)),
        )
        out['stackup'] = res.to_dict()

    if has_bonus:
        b = args['bonus']
        bres = compute_bonus_tolerance(
            feature_type=str(b['feature_type']),
            mmc_or_lmc=str(b['mmc_or_lmc']),
            feature_size=float(b['feature_size_mm']) * mm,
            mmc_size=float(b['mmc_size_mm']) * mm,
            lmc_size=float(b['lmc_size_mm']) * mm,
            geometric_tol=float(b['geometric_tol_mm']) * mm,
        )
        out['bonus'] = bres.to_dict()

    return out


def _eval_single_mass_props(mode: str, spec: dict[str, Any]):
    from kenforma.physics import (
        box_mass_properties,
        compute_mesh_mass_properties,
        cylinder_mass_properties,
    )
    from kenforma.units import mm

    if mode == 'box':
        center = tuple(float(v) * mm for v in spec['center_mm']) if 'center_mm' in spec else None
        return box_mass_properties(
            float(spec['dx_mm']) * mm,
            float(spec['dy_mm']) * mm,
            float(spec['dz_mm']) * mm,
            float(spec['density_kg_m3']),
            center=center,
        )
    if mode == 'cylinder':
        center = tuple(float(v) * mm for v in spec['center_mm']) if 'center_mm' in spec else None
        return cylinder_mass_properties(
            float(spec['radius_mm']) * mm,
            float(spec['height_mm']) * mm,
            float(spec['density_kg_m3']),
            axis=str(spec.get('axis', 'z')),
            center=center,
        )
    if mode == 'mesh':
        return compute_mesh_mass_properties(
            spec['vertices'],
            spec['triangles'],
            float(spec['density_kg_m3']),
        )
    raise ValueError(f'Unsupported mass_properties mode: {mode!r}')


def tool_mass_properties(args: dict[str, Any]) -> dict[str, Any]:
    from kenforma.physics import ComponentPlacement, combine_assembly_mass_properties

    mode = str(args['mode']).strip().lower()
    if mode in ('box', 'cylinder', 'mesh'):
        mp = _eval_single_mass_props(mode, args['spec'])
        return {'ok': True, 'mode': mode, 'mass_properties': mp.to_dict()}

    if mode == 'assembly':
        raw_comps = args.get('components')
        if not isinstance(raw_comps, list) or not raw_comps:
            return {'ok': False, 'error_type': 'ValueError', 'error': 'components must be a non-empty list.'}
        placements = []
        for c in raw_comps:
            mp = _eval_single_mass_props(str(c['mode']).strip().lower(), c['spec'])
            trans = tuple(float(v) for v in c.get('translation_mm', (0.0, 0.0, 0.0)))
            rot = c.get('rotation_matrix')
            placements.append(ComponentPlacement(str(c['name']), mp, trans, rot))
        combined = combine_assembly_mass_properties(placements)
        return {'ok': True, 'mode': 'assembly', 'n_components': len(placements), 'mass_properties': combined.to_dict()}

    return {'ok': False, 'error_type': 'ValueError', 'error': f'Unknown mode {mode!r}.'}


def tool_fatigue_and_bolts(args: dict[str, Any]) -> dict[str, Any]:
    from kenforma.fem.fatigue_and_bolts import (
        BoltedJointSpec,
        SNMaterialCurve,
        StressCycleBlock,
        analyze_bolted_joint,
        analyze_fatigue,
    )
    from kenforma.units import mm

    has_fat = 'fatigue' in args and args['fatigue'] is not None
    has_bolt = 'bolted_joint' in args and args['bolted_joint'] is not None
    if not has_fat and not has_bolt:
        return {'ok': False, 'error_type': 'ValueError', 'error': 'Provide fatigue and/or bolted_joint.'}

    out: dict[str, Any] = {'ok': True}
    if has_fat:
        f = args['fatigue']
        blocks = [
            StressCycleBlock(
                name=str(b['name']),
                sigma_max_mpa=float(b['sigma_max_mpa']),
                sigma_min_mpa=float(b['sigma_min_mpa']),
                applied_cycles=float(b['applied_cycles']),
            )
            for b in f['blocks']
        ]
        mat_raw = f['material']
        mat = (
            SNMaterialCurve(
                name=str(mat_raw['name']),
                sigma_f_prime_mpa=float(mat_raw['sigma_f_prime_mpa']),
                b=float(mat_raw['b']),
                endurance_limit_mpa=float(mat_raw['endurance_limit_mpa']),
                ultimate_mpa=float(mat_raw['ultimate_mpa']),
                yield_mpa=float(mat_raw['yield_mpa']),
            )
            if isinstance(mat_raw, dict)
            else str(mat_raw)
        )
        fres = analyze_fatigue(blocks, mat, correction=str(f.get('correction', 'goodman')))
        out['fatigue'] = fres.to_dict()

    if has_bolt:
        b = args['bolted_joint']
        spec = BoltedJointSpec(
            bolt_diameter=float(b['bolt_diameter_mm']) * mm,
            grip_length=float(b['grip_length_mm']) * mm,
            preload_n=float(b['preload_n']),
            external_tensile_n=float(b.get('external_tensile_n', 0.0)),
            external_shear_n=float(b.get('external_shear_n', 0.0)),
            bolt_elastic_modulus_gpa=float(b.get('bolt_elastic_modulus_gpa', 205.0)),
            member_elastic_modulus_gpa=float(b.get('member_elastic_modulus_gpa', 205.0)),
            bolt_proof_strength_mpa=float(b.get('bolt_proof_strength_mpa', 650.0)),
            friction_coeff=float(b.get('friction_coeff', 0.2)),
            n_faying_surfaces=int(b.get('n_faying_surfaces', 1)),
        )
        out['bolted_joint'] = analyze_bolted_joint(spec).to_dict()

    return out


def tool_design_power_transmission(args: dict[str, Any]) -> dict[str, Any]:
    from kenforma.toolbox import (
        compute_bearing_l10_life,
        design_compression_spring,
        design_spur_gear_pair,
    )
    from kenforma.units import mm

    kind = str(args['kind']).strip().lower()
    spec = args['spec']
    if kind == 'gear_pair':
        res = design_spur_gear_pair(
            module=float(spec['module_mm']) * mm,
            z1=int(spec['z1']),
            z2=int(spec['z2']),
            face_width=float(spec['face_width_mm']) * mm,
            torque_nm=float(spec['torque_nm']),
            pressure_angle_deg=float(spec.get('pressure_angle_deg', 20.0)),
            helix_angle_deg=float(spec.get('helix_angle_deg', 0.0)),
            elastic_modulus_gpa=float(spec.get('elastic_modulus_gpa', 207.0)),
        )
        return {'ok': True, 'kind': kind, 'result': res.to_dict()}

    if kind == 'compression_spring':
        res = design_compression_spring(
            wire_diameter=float(spec['wire_diameter_mm']) * mm,
            mean_diameter=float(spec['mean_diameter_mm']) * mm,
            active_coils=float(spec['active_coils']),
            free_length=float(spec['free_length_mm']) * mm,
            load_n=float(spec['load_n']),
            shear_modulus_gpa=float(spec.get('shear_modulus_gpa', 79.3)),
            end_type=str(spec.get('end_type', 'squared_ground')),
        )
        return {'ok': True, 'kind': kind, 'result': res.to_dict()}

    if kind == 'bearing_l10':
        res = compute_bearing_l10_life(
            dynamic_rating_kn=float(spec['dynamic_rating_kn']),
            equivalent_load_kn=float(spec['equivalent_load_kn']),
            rpm=float(spec['rpm']),
            bearing_type=str(spec.get('bearing_type', 'ball')),
        )
        return {'ok': True, 'kind': kind, 'result': res.to_dict()}

    return {'ok': False, 'error_type': 'ValueError', 'error': f'Unknown power transmission kind {kind!r}.'}
