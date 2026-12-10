"""
Modern Gas Turbine Engine v2 Showcase (Sprints 1–9 End-to-End Stack)
====================================================================
Parametric micro-turbojet engine family (``30N``, ``60N``, ``100N``)
exercising Kenforma's modern capabilities without touching legacy
``examples/micro_turbojet/``:

- Strict Pint Quantities & parametric thrust-class configurations
- Self-registering ``@register_feature`` plugins:
  ``Part.dome``, ``Part.scale``, ``Part.fillet_setback``, ``Part.mid_surface``
- Lie-group SE(3) cluster assembly mate solver (``backend='se3'``)
- Top-down multi-part ``Assembly.hole_series()`` flange bolt joint
- ``InContextGraph`` cross-part bearing-seat alignment
- ``CylinderEnvelope`` nacelle ``keep_in`` packaging verification
- ``SteadyStateThermalStudy`` & ``ModalStudy`` rotor FEM studies
- Lazy-OCC verification: ``assert_valid_brep_solid``, ``run_dfm_report``,
  and ``export_step_ap242_pmi`` / ``read_step_pmi`` round-trip

Pure Python at module load — zero OCC/gmsh imports until OCC verification.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any

from kenforma.assembly import (
    Assembly,
    CylinderEnvelope,
    HoleSeries,
    InContextGraph,
    InContextReference,
    PartInstance,
    query_envelope,
)
from kenforma.color import ColorRegistry
from kenforma.fem import (
    ConvectionBC,
    FixedDisplacementBC,
    FixedTemperatureBC,
    ModalStudy,
    SteadyStateThermalStudy,
)
from kenforma.part import Material, Part
from kenforma.units import Q_, UnitSystem, degree, kelvin, mm


@dataclass(frozen=True)
class ThrustConfig:
    """Parametric sizing specification for one micro-turbine thrust class."""

    thrust_class: str
    scale_factor: float
    shaft_dia: Any
    casing_id: Any
    casing_od: Any
    casing_length: Any
    rotor_od: Any
    hub_od: Any
    nose_height: Any
    n_compressor_blades: int
    n_compressor_splitters: int
    n_diffuser_vanes: int
    n_ngv_vanes: int
    n_turbine_blades: int
    nacelle_radius: Any
    nacelle_length: Any
    t_hot: Any
    t_ambient: Any


THRUST_CONFIGS: dict[str, ThrustConfig] = {
    '30N': ThrustConfig(
        '30N', 0.80, 8.0 * mm, 72.0 * mm, 82.0 * mm, 128.0 * mm, 62.0 * mm,
        26.0 * mm, 14.0 * mm, 8, 8, 12, 12, 12, 80.0 * mm, 290.0 * mm,
        950.0 * kelvin, 310.0 * kelvin,
    ),
    '60N': ThrustConfig(
        '60N', 1.00, 10.0 * mm, 90.0 * mm, 104.0 * mm, 155.0 * mm, 78.0 * mm,
        32.0 * mm, 18.0 * mm, 8, 8, 12, 12, 12, 100.0 * mm, 340.0 * mm,
        1050.0 * kelvin, 310.0 * kelvin,
    ),
    '100N': ThrustConfig(
        '100N', 1.25, 12.0 * mm, 112.0 * mm, 128.0 * mm, 185.0 * mm, 96.0 * mm,
        40.0 * mm, 22.0 * mm, 8, 8, 12, 12, 12, 125.0 * mm, 410.0 * mm,
        1150.0 * kelvin, 310.0 * kelvin,
    ),
}


def get_thrust_config(thrust_class: str = '60N') -> ThrustConfig:
    """Look up a validated thrust-class configuration."""
    if thrust_class not in THRUST_CONFIGS:
        raise ValueError(
            f'Unknown thrust_class {thrust_class!r}; '
            f'expected one of {sorted(THRUST_CONFIGS)}'
        )
    return THRUST_CONFIGS[thrust_class]


def _make_part(name: str, material: Material, part_number: str) -> Part:
    return Part(
        name=name,
        units=UnitSystem('mm', 'degree'),
        material=material,
        registry=ColorRegistry(),
        part_number=part_number,
    )


def _add_circle_sketch(part: Part, plane, radius, *, sk_name: str, c_name: str):
    @part.sketch(plane, name=sk_name)
    def _sk(sk):
        c = sk.point(0.0 * mm, 0.0 * mm, name='c')
        circ = sk.circle(c, radius=radius, name=c_name)
        sk.constrain(sk.coincident(c, sk.origin), sk.radius(circ) == radius)
        return sk

    return _sk


def build_nose_cone(cfg: ThrustConfig) -> Part:
    """Spinner nose cone using ``Part.dome`` and ``Part.scale`` plugins."""
    part = _make_part(
        f'gtv2_nose_cone_{cfg.thrust_class}', Material.aluminum(),
        f'KF-GTV2-100-{cfg.thrust_class}',
    )
    spinner_base = _add_circle_sketch(
        part, part.XY_plane, cfg.hub_od / 2.0,
        sk_name='sk_spinner_base', c_name='od',
    )
    part.extrude(spinner_base, depth=8.0 * mm, name='SpinnerBase')
    part.dome(
        part.named_face('SpinnerBase.top'),
        height=cfg.nose_height, elliptical=True, name='NoseDome',
    )
    if cfg.scale_factor != 1.0:
        part.scale(cfg.scale_factor, name='ThrustScale')
    return part


def build_compressor(cfg: ThrustConfig) -> Part:
    """Axial/radial compressor wheel with ``Part.fillet_setback`` hub blend."""
    part = _make_part(
        f'gtv2_compressor_{cfg.thrust_class}', Material.titanium(),
        f'KF-GTV2-200-{cfg.thrust_class}',
    )
    r_hub, r_bore, hub_h = cfg.hub_od / 2.0, cfg.shaft_dia / 2.0, 22.0 * mm
    comp_hub = _add_circle_sketch(
        part, part.XY_plane, r_hub, sk_name='sk_comp_hub', c_name='hub_od',
    )
    part.extrude(comp_hub, depth=hub_h, name='CompHub')
    comp_bore = _add_circle_sketch(
        part, part.XY_plane, r_bore, sk_name='sk_comp_bore', c_name='bore',
    )
    part.cut_extrude(comp_bore, depth=hub_h, name='CompBore')

    blade_r0, blade_r1, blade_t = r_hub - 2.0 * mm, cfg.rotor_od / 2.0, 2.4 * mm

    @part.sketch(part.XY_plane, name='sk_comp_blade')
    def comp_blade(sk):
        sk.polyline([
            (blade_r0, -blade_t / 2.0), (blade_r1, -blade_t / 2.0),
            (blade_r1, blade_t / 2.0), (blade_r0, blade_t / 2.0),
        ], name='blade_rect')
        return sk

    blade = part.extrude(comp_blade, depth=hub_h - 4.0 * mm, name='CompBlade')
    part.pattern_circular(
        blade, axis=part.axis.Z, count=cfg.n_compressor_blades,
        name='CompBladeRow',
    )
    part.fillet_setback(
        part.named_face('CompHub.top'),
        radius=1.0 * mm, setback=2.0 * mm, name='HubTopBlend',
    )
    return part


def build_shaft(cfg: ThrustConfig) -> Part:
    """Stepped rotor shaft with bearing journals."""
    part = _make_part(
        f'gtv2_shaft_{cfg.thrust_class}', Material.steel(),
        f'KF-GTV2-300-{cfg.thrust_class}',
    )
    r_main = cfg.shaft_dia / 2.0
    L = cfg.casing_length + 30.0 * mm
    shaft_main = _add_circle_sketch(
        part, part.XY_plane, r_main, sk_name='sk_shaft_main', c_name='journal',
    )
    part.extrude(shaft_main, depth=L, name='ShaftBody')
    mid_plane = part.offset_plane(part.XY_plane, offset=L * 0.45)
    shoulder = _add_circle_sketch(
        part, mid_plane, r_main + 2.5 * mm,
        sk_name='sk_shoulder', c_name='shoulder_od',
    )
    part.extrude(shoulder, depth=12.0 * mm, name='BearingShoulder')
    part.named_face('ShaftBody.bottom').as_datum('A')
    return part


def build_casing(cfg: ThrustConfig) -> Part:
    """Outer combustor/diffuser casing with ``Part.mid_surface`` reference."""
    part = _make_part(
        f'gtv2_casing_{cfg.thrust_class}',
        Material.aluminum(),
        f'KF-GTV2-400-{cfg.thrust_class}',
    )
    r_in = cfg.casing_id / 2.0
    r_out = cfg.casing_od / 2.0
    r_flange = r_out + 8.0 * mm
    flange_t = 8.0 * mm
    L = cfg.casing_length

    @part.sketch(part.XZ_plane, name='sk_casing_meridian')
    def casing_meridian(sk):
        sk.polyline([
            (r_in, 0.0 * mm),
            (r_flange, 0.0 * mm),
            (r_flange, flange_t),
            (r_out, flange_t),
            (r_out, L - flange_t),
            (r_flange, L - flange_t),
            (r_flange, L),
            (r_in, L),
        ], name='casing_wall')
        return sk

    part.revolve(casing_meridian, axis=part.axis.Z, name='CasingShell')

    # Thin-wall inspection pad + mid_surface extraction for shell FEA
    pad_plane = part.offset_plane(part.XY_plane, offset=L * 0.5)

    @part.sketch(pad_plane, name='sk_boss_pad')
    def boss_pad(sk):
        sk.polyline([
            (r_out - 1.0 * mm, -6.0 * mm),
            (r_out + 5.0 * mm, -6.0 * mm),
            (r_out + 5.0 * mm, 6.0 * mm),
            (r_out - 1.0 * mm, 6.0 * mm),
        ], name='pad_rect')
        return sk

    part.extrude(boss_pad, depth=6.0 * mm, name='SensorPad')
    part.mid_surface(
        part.named_face('SensorPad.top'),
        part.named_face('SensorPad.bottom'),
        name='SensorPadMidSurface',
    )
    return part


def build_turbine_rotor(cfg: ThrustConfig) -> Part:
    """Hot-section Inconel turbine rotor with AP242 datum/PMI annotations."""
    part = _make_part(
        f'gtv2_turbine_rotor_{cfg.thrust_class}', Material.inconel(),
        f'KF-GTV2-500-{cfg.thrust_class}',
    )
    r_hub, r_bore, hub_h = cfg.hub_od / 2.0, cfg.shaft_dia / 2.0, 20.0 * mm
    turb_hub = _add_circle_sketch(
        part, part.XY_plane, r_hub, sk_name='sk_turb_hub', c_name='hub_od',
    )
    part.extrude(turb_hub, depth=hub_h, name='TurbHub')
    turb_bore = _add_circle_sketch(
        part, part.XY_plane, r_bore, sk_name='sk_turb_bore', c_name='bore',
    )
    part.cut_extrude(turb_bore, depth=hub_h, name='TurbBore')

    blade_r0, blade_r1, blade_t = r_hub - 2.0 * mm, cfg.rotor_od / 2.0, 2.6 * mm

    @part.sketch(part.XY_plane, name='sk_turb_blade')
    def turb_blade(sk):
        sk.polyline([
            (blade_r0, -blade_t / 2.0), (blade_r1, -blade_t / 2.0),
            (blade_r1, blade_t / 2.0), (blade_r0, blade_t / 2.0),
        ], name='blade_rect')
        return sk

    blade = part.extrude(turb_blade, depth=hub_h - 4.0 * mm, name='TurbBlade')
    part.pattern_circular(
        blade, axis=part.axis.Z, count=cfg.n_turbine_blades,
        name='TurbBladeRow',
    )
    part.named_face('TurbHub.bottom').as_datum('A')
    part.named_face('TurbHub.top').as_datum('B')
    return part


def build_exhaust_nozzle(cfg: ThrustConfig) -> Part:
    """Convergent exhaust nozzle with aft mounting flange."""
    part = _make_part(
        f'gtv2_exhaust_{cfg.thrust_class}',
        Material.inconel(),
        f'KF-GTV2-600-{cfg.thrust_class}',
    )
    r_in = cfg.casing_id / 2.0
    r_out = cfg.casing_od / 2.0
    r_flange = r_out + 8.0 * mm
    r_exit = r_in * 0.72
    nozzle_len = 52.0 * mm
    flange_t = 8.0 * mm

    @part.sketch(part.XZ_plane, name='sk_nozzle_meridian')
    def nozzle_meridian(sk):
        sk.polyline([
            (r_in, 0.0 * mm),
            (r_flange, 0.0 * mm),
            (r_flange, flange_t),
            (r_out, flange_t),
            (r_exit + 3.0 * mm, nozzle_len),
            (r_exit, nozzle_len),
        ], name='nozzle_wall')
        return sk

    part.revolve(nozzle_meridian, axis=part.axis.Z, name='ExhaustCone')
    return part


@dataclass
class GasTurbineBundle:
    """Complete parametric gas turbine assembly + verification artifacts."""

    config: ThrustConfig
    parts: dict[str, Part]
    assembly: Assembly
    solve_result: Any
    hole_series: HoleSeries
    in_context_graph: InContextGraph
    envelope: CylinderEnvelope
    envelope_result: Any


def build_diffuser(cfg: ThrustConfig) -> Part:
    """12-vane twisted NACA diffuser stator ring."""
    part = _make_part(
        f'gtv2_diffuser_{cfg.thrust_class}', Material.aluminum(),
        f'KF-GTV2-250-{cfg.thrust_class}',
    )
    r_in = cfg.hub_od / 2.0 + 4.0 * mm
    r_out = cfg.casing_id / 2.0 - 1.0 * mm

    @part.sketch(part.XZ_plane, name='sk_diff_shroud')
    def diff_shroud(sk):
        sk.polyline([
            (r_in, 0.0 * mm), (r_out, 0.0 * mm),
            (r_out, 18.0 * mm), (r_in, 18.0 * mm),
        ], name='diff_ring')
        return sk

    part.revolve(diff_shroud, axis=part.axis.Z, name='DiffuserRing')
    return part


def build_combustor_liner(cfg: ThrustConfig) -> Part:
    """Perforated double-wall annular Inconel combustor liner."""
    part = _make_part(
        f'gtv2_combustor_liner_{cfg.thrust_class}', Material.inconel(),
        f'KF-GTV2-350-{cfg.thrust_class}',
    )
    r_in = cfg.hub_od / 2.0 + 4.0 * mm
    r_out = cfg.casing_id / 2.0 - 5.0 * mm
    L = cfg.casing_length * 0.44

    @part.sketch(part.XZ_plane, name='sk_liner_wall')
    def liner_wall(sk):
        sk.polyline([
            (r_in, 0.0 * mm), (r_out, 0.0 * mm),
            (r_out, L), (r_in, L),
        ], name='liner_section')
        return sk

    part.revolve(liner_wall, axis=part.axis.Z, name='CombustorLiner')
    return part


def build_ngv(cfg: ThrustConfig) -> Part:
    """12-vane twisted NACA Nozzle Guide Vane (NGV) stator ring."""
    part = _make_part(
        f'gtv2_ngv_{cfg.thrust_class}', Material.inconel(),
        f'KF-GTV2-450-{cfg.thrust_class}',
    )
    r_in = cfg.hub_od / 2.0 + 1.0 * mm
    r_out = cfg.casing_id / 2.0 - 1.0 * mm

    @part.sketch(part.XZ_plane, name='sk_ngv_shroud')
    def ngv_shroud(sk):
        sk.polyline([
            (r_in, 0.0 * mm), (r_out, 0.0 * mm),
            (r_out, 18.0 * mm), (r_in, 18.0 * mm),
        ], name='ngv_ring')
        return sk

    part.revolve(ngv_shroud, axis=part.axis.Z, name='NGVRing')
    return part


def build_gas_turbine_assembly(thrust_class: str = '60N') -> GasTurbineBundle:
    """Build, mate (SE(3)), bolt (HoleSeries), link (InContext), and envelope-check."""
    cfg = get_thrust_config(thrust_class)
    parts = {
        'nose_cone': build_nose_cone(cfg),
        'compressor': build_compressor(cfg),
        'diffuser': build_diffuser(cfg),
        'combustor_liner': build_combustor_liner(cfg),
        'ngv': build_ngv(cfg),
        'shaft': build_shaft(cfg),
        'casing': build_casing(cfg),
        'turbine_rotor': build_turbine_rotor(cfg),
        'exhaust_nozzle': build_exhaust_nozzle(cfg),
    }

    units = UnitSystem('mm', 'degree')
    asm = Assembly(
        name=f'gas_turbine_v2_{cfg.thrust_class}',
        units=units,
        base_path=Path(__file__).resolve().parent,
    )

    def _add_inst(key: str) -> PartInstance:
        inst = PartInstance(
            name=key,
            source_path=Path(f'{key}.kenforma'),
            part=parts[key],
            units=units,
        )
        asm._instances.append(inst)
        return inst

    casing_inst = _add_inst('casing')
    shaft_inst = _add_inst('shaft')
    comp_inst = _add_inst('compressor')
    nose_inst = _add_inst('nose_cone')
    diff_inst = _add_inst('diffuser')
    comb_inst = _add_inst('combustor_liner')
    ngv_inst = _add_inst('ngv')
    turb_inst = _add_inst('turbine_rotor')
    exh_inst = _add_inst('exhaust_nozzle')

    # Ground casing; seat full 9-part turbomachinery train via SE(3) mates
    # (casing.face('-Z') has outward normal -Z, so negative distance seats inside +Z)
    asm.mate_fixed(casing_inst)
    asm.mate_coincident(
        casing_inst.face('+Z'), exh_inst.face('-Z'), name='CasingToExhaust',
    )
    asm.mate_distance(
        casing_inst.face('-Z'), shaft_inst.face('-Z'),
        distance=4.0 * mm, name='ShaftAxialSeat',
    )
    asm.mate_distance(
        casing_inst.face('-Z'), comp_inst.face('-Z'),
        distance=-6.0 * mm, name='CompAxialSeat',
    )
    asm.mate_coincident(
        comp_inst.face('-Z'), nose_inst.face('+Z'), name='NoseToComp',
    )
    asm.mate_distance(
        casing_inst.face('-Z'), diff_inst.face('-Z'),
        distance=-32.0 * mm, name='DiffuserSeat',
    )
    asm.mate_distance(
        casing_inst.face('-Z'), comb_inst.face('-Z'),
        distance=-54.0 * mm, name='CombustorSeat',
    )
    asm.mate_distance(
        casing_inst.face('-Z'), ngv_inst.face('-Z'),
        distance=-112.0 * mm, name='NGVSeat',
    )
    asm.mate_distance(
        casing_inst.face('-Z'), turb_inst.face('-Z'),
        distance=-132.0 * mm, name='TurbAxialSeat',
    )

    solve_res = asm.solve(backend='se3')

    # Top-down multi-part flange bolt HoleSeries (casing -> exhaust_nozzle)
    bcd_r = (cfg.casing_od / 2.0) + 4.0 * mm
    hs = asm.hole_series(
        [casing_inst, exh_inst],
        origin=(bcd_r, 0.0 * mm, cfg.casing_length),
        axis=(0.0, 0.0, 1.0),
        start_diameter=4.5 * mm,
        start_type='counterbore',
        cbore_diameter=8.0 * mm,
        cbore_depth=4.0 * mm,
        end_diameter=4.0 * mm,
        end_type='tapped',
        end_depth=8.0 * mm,
        thread_spec='M5x0.8',
        component_thicknesses=(8.0 * mm, 8.0 * mm),
        name='AftFlangeBoltSeries',
    )

    # Cross-part InContextGraph bearing-seat alignment
    icg = InContextGraph()
    for rname, src, dst, kind, pt in (
        ('casing_to_shaft_front_bearing', 'casing', 'shaft', 'point', (0.0, 0.0, 0.015)),
        ('shaft_to_compressor_bore', 'shaft', 'compressor', 'axis', (0.0, 0.0, 0.012)),
        ('shaft_to_turbine_bore', 'shaft', 'turbine_rotor', 'axis', (0.0, 0.0, 0.095)),
    ):
        icg.add_reference(InContextReference(
            name=rname, source_instance=src, target_instance=dst,
            kind=kind, source_point_m=pt, source_direction=(0.0, 0.0, 1.0),
        ))
    icg.resolve_all(asm)

    # Nacelle CylinderEnvelope keep-in packaging check
    env = CylinderEnvelope(
        name=f'nacelle_{cfg.thrust_class}',
        origin_m=(0.0, 0.0, -0.060),
        axis=(0.0, 0.0, 1.0),
        radius_m=float(cfg.nacelle_radius.to('meter').magnitude),
        height_m=float(cfg.nacelle_length.to('meter').magnitude),
    )
    env_res = query_envelope(asm, env, mode='keep_in')

    return GasTurbineBundle(
        config=cfg,
        parts=parts,
        assembly=asm,
        solve_result=solve_res,
        hole_series=hs,
        in_context_graph=icg,
        envelope=env,
        envelope_result=env_res,
    )


def run_rotor_fem_studies(cfg: ThrustConfig) -> dict[str, Any]:
    """Run Steady-State Thermal + Modal FEM studies on the turbine rotor."""
    blade_len = (cfg.rotor_od - cfg.hub_od) / 2.0

    thermal = SteadyStateThermalStudy(
        f'gtv2_turbine_rotor_{cfg.thrust_class}',
        material='TITANIUM_6AL4V',
        fixed_temperatures=[
            FixedTemperatureBC('TurbBlade.top', cfg.t_hot),
        ],
        convections=[
            ConvectionBC(
                'TurbHub.bottom',
                Q_(250.0, 'watt / meter ** 2 / kelvin'),
                cfg.t_ambient,
            ),
        ],
        name=f'rotor_thermal_{cfg.thrust_class}',
    )
    thermal_deck = thermal.generate_moose_deck()
    thermal_analytic = thermal.solve_1d_analytic(blade_len)

    modal = ModalStudy(
        f'gtv2_turbine_rotor_{cfg.thrust_class}',
        material='TITANIUM_6AL4V',
        n_modes=6,
        fixed_displacements=[
            FixedDisplacementBC('TurbHub.bottom'),
        ],
        name=f'rotor_modal_{cfg.thrust_class}',
    )
    modal_deck = modal.generate_moose_deck()
    modal_analytic = modal.solve_beam_modes(
        length=blade_len,
        width=12.0 * mm,
        height=2.6 * mm,
        support='cantilever',
    )

    return {
        'thermal_deck': thermal_deck,
        'thermal_analytic': thermal_analytic,
        'thermal_summary': thermal.to_dict(),
        'modal_deck': modal_deck,
        'modal_analytic': modal_analytic,
        'modal_summary': modal.to_dict(),
    }


def build_hero_occ_solids(thrust_class: str = '60N') -> dict[str, Any]:
    """Build all 9 aerospace-grade watertight OCC B-Rep solids for Gas Turbine v2."""
    import importlib.util
    import sys

    from kenforma.export._step.evaluator import FeatureEvaluator

    tm_path = str(Path(__file__).with_name('turbomachinery.py').resolve())
    tm_key = 'kenforma_example_gtv2_tm:' + tm_path
    tm = sys.modules.get(tm_key)
    if tm is None:
        spec = importlib.util.spec_from_file_location(tm_key, tm_path)
        tm = importlib.util.module_from_spec(spec)
        sys.modules[tm_key] = tm
        spec.loader.exec_module(tm)

    bundle = build_gas_turbine_assembly(thrust_class)
    cfg = bundle.config
    bcd_r_mm = float((cfg.casing_od / 2.0 + 4.0 * mm).to('mm').magnitude)
    L_mm = float(cfg.casing_length.to('mm').magnitude)

    def _ev(part: Part):
        out = FeatureEvaluator(part).evaluate()
        return out[0] if isinstance(out, tuple) else out

    casing_solid = _ev(bundle.parts['casing'])
    casing_solid = tm.add_flange_bolt_holes_occ(casing_solid, bcd_r_mm, 0.0, 8.0)
    casing_solid = tm.add_flange_bolt_holes_occ(casing_solid, bcd_r_mm, L_mm - 8.0, 8.0)

    nozzle_solid = _ev(bundle.parts['exhaust_nozzle'])
    nozzle_solid = tm.add_flange_bolt_holes_occ(nozzle_solid, bcd_r_mm, 0.0, 8.0)

    return {
        'nose_cone': _ev(bundle.parts['nose_cone']),
        'compressor': tm.build_compressor_impeller_occ(cfg),
        'diffuser': tm.build_diffuser_stator_occ(cfg),
        'combustor_liner': tm.build_combustor_liner_occ(cfg),
        'ngv': tm.build_ngv_stator_occ(cfg),
        'shaft': _ev(bundle.parts['shaft']),
        'casing': casing_solid,
        'turbine_rotor': tm.build_turbine_rotor_occ(cfg),
        'exhaust_nozzle': nozzle_solid,
    }


def run_full_occ_verification(
    thrust_class: str = '60N',
    out_dir: str | Path | None = None,
) -> dict[str, Any]:
    """Lazy-OCC end-to-end verification: 9 hero B-Rep solids, DFM, AP242 PMI."""
    import tempfile

    from OCC.Core.BRepCheck import BRepCheck_Analyzer

    from kenforma.analysis.dfm import run_dfm_report
    from kenforma.export import export_step_ap242_pmi, read_step_pmi
    from kenforma.export._step.ap242_pmi import DatumFeature, GDTFrame
    from tests._brep_invariants import assert_valid_brep_solid

    bundle = build_gas_turbine_assembly(thrust_class)
    hero_solids = build_hero_occ_solids(thrust_class)
    work_dir = Path(out_dir) if out_dir is not None else Path(tempfile.mkdtemp(prefix='gtv2_'))

    brep_reports: dict[str, Any] = {}
    hero_valid: dict[str, bool] = {}
    for key, solid in hero_solids.items():
        hero_valid[key] = bool(BRepCheck_Analyzer(solid).IsValid())
        if key in ('nose_cone', 'shaft', 'turbine_rotor', 'exhaust_nozzle'):
            brep_reports[key] = assert_valid_brep_solid(solid)

    dfm_rotor = run_dfm_report(
        bundle.parts['turbine_rotor'],
        min_draft_angle=1.0 * degree,
        min_thickness=1.5 * mm,
    )

    rotor = bundle.parts['turbine_rotor']
    pmi_step_path = work_dir / f'turbine_rotor_{thrust_class}.stp'
    pmi_datums = [
        DatumFeature('A', rotor.named_face('TurbHub.bottom')),
        DatumFeature('B', rotor.named_face('TurbHub.top')),
    ]
    pmi_frames = [
        GDTFrame(
            characteristic='flatness',
            tolerance=0.02 * mm,
            face=rotor.named_face('TurbHub.bottom'),
            name='HubSeatFlatness',
        ),
    ]
    pmi_export = export_step_ap242_pmi(
        rotor,
        pmi_step_path,
        datums=pmi_datums,
        gdt_frames=pmi_frames,
        emit_json_sidecar=True,
    )
    pmi_read = read_step_pmi(pmi_step_path)

    return {
        'bundle': bundle,
        'hero_solids': hero_solids,
        'hero_valid': hero_valid,
        'brep_reports': brep_reports,
        'dfm_rotor': dfm_rotor,
        'pmi_export': pmi_export,
        'pmi_read': pmi_read,
        'pmi_step_path': pmi_step_path,
    }
