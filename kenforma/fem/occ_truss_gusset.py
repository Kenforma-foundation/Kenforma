"""OCC Structural I-Beam / Truss Joint & Gusset-Plate Builder (AISC 360).

Pure-Python AISC 360 sizing (wide-flange section properties, F2 bending, G2 web
shear, Whitmore 30-deg effective width, J3.6 bolt-group shear, J4.3 block-shear
tear-out) plus lazy OCC B-Rep builder ``build_ibeam_gusset_joint_occ`` creating
an extruded I-beam + bolted gusset-plate compound. Zero OCC/PyQt6/OpenGL at load.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any

from pint import Quantity

from kenforma.units import mm


def _length_mm(val: Any, name: str) -> float:
    if not isinstance(val, Quantity):
        raise TypeError(f'{name} must be a Pint length Quantity (e.g. 200 * mm), got {type(val).__name__}.')
    if not val.check('[length]'):
        raise TypeError(f'{name} must have length dimensions, got {val.dimensionality}.')
    mag = float(val.to(mm).magnitude)
    if not math.isfinite(mag) or mag <= 0.0:
        raise ValueError(f'{name} must be finite and > 0, got {mag!r}.')
    return mag


def _pos_float(val: Any, name: str, *, allow_zero: bool = False) -> float:
    fval = float(val)
    if not math.isfinite(fval) or (fval < 0.0 if allow_zero else fval <= 0.0):
        bound = '>= 0' if allow_zero else '> 0'
        raise ValueError(f'{name} must be finite and {bound}, got {val!r}.')
    return fval


def _pos_int(val: Any, name: str, *, minimum: int = 1) -> int:
    if isinstance(val, bool) or not isinstance(val, int):
        raise TypeError(f'{name} must be an int, got {type(val).__name__}.')
    if val < minimum:
        raise ValueError(f'{name} must be >= {minimum}, got {val}.')
    return val


@dataclass(frozen=True)
class IBeamSectionSpec:
    """Wide-flange structural I-beam geometry and material properties."""

    depth: Quantity
    flange_width: Quantity
    flange_thickness: Quantity
    web_thickness: Quantity
    member_length: Quantity
    steel_fy_mpa: float = 345.0
    steel_fu_mpa: float = 450.0
    elastic_modulus_mpa: float = 200_000.0


@dataclass(frozen=True)
class GussetJointSpec:
    """Bolted gusset-plate geometry, fastener grid, and AISC material spec."""

    plate_length: Quantity
    plate_height: Quantity
    plate_thickness: Quantity
    bolt_diameter: Quantity
    bolt_rows: int = 2
    bolt_cols: int = 3
    bolt_pitch_x: Quantity = 65.0 * mm
    bolt_gage_y: Quantity = 70.0 * mm
    edge_distance_x: Quantity = 45.0 * mm
    edge_distance_y: Quantity = 45.0 * mm
    bolt_fnv_mpa: float = 372.0
    shear_planes: int = 1
    u_bs: float = 1.0
    gusset_fy_mpa: float = 250.0
    gusset_fu_mpa: float = 400.0
    hole_clearance_mm: float = 2.0


@dataclass(frozen=True)
class IBeamSectionProperties:
    """Exact analytical wide-flange I-beam section properties (mm units)."""

    depth_mm: float
    flange_width_mm: float
    flange_thickness_mm: float
    web_thickness_mm: float
    clear_web_height_mm: float
    area_mm2: float
    ix_mm4: float
    iy_mm4: float
    sx_mm3: float
    zx_mm3: float
    ry_mm: float

    def to_dict(self) -> dict[str, float]:
        return {
            'depth_mm': round(self.depth_mm, 3), 'flange_width_mm': round(self.flange_width_mm, 3),
            'flange_thickness_mm': round(self.flange_thickness_mm, 3), 'web_thickness_mm': round(self.web_thickness_mm, 3),
            'clear_web_height_mm': round(self.clear_web_height_mm, 3), 'area_mm2': round(self.area_mm2, 3),
            'ix_mm4': round(self.ix_mm4, 2), 'iy_mm4': round(self.iy_mm4, 2),
            'sx_mm3': round(self.sx_mm3, 2), 'zx_mm3': round(self.zx_mm3, 2), 'ry_mm': round(self.ry_mm, 3),
        }


@dataclass(frozen=True)
class IBeamGussetSizingResult:
    """AISC 360 structural capacity and safety-factor summary."""

    section: IBeamSectionProperties
    phi_moment_knm: float
    phi_beam_shear_kn: float
    whitmore_width_mm: float
    effective_whitmore_width_mm: float
    phi_whitmore_kn: float
    n_bolts: int
    hole_diameter_mm: float
    phi_bolt_shear_kn: float
    agv_mm2: float
    anv_mm2: float
    ant_mm2: float
    phi_block_shear_kn: float
    axial_load_kn: float
    shear_load_kn: float
    moment_knm: float
    sf_whitmore: float
    sf_bolt_shear: float
    sf_block_shear: float
    sf_beam_shear: float
    sf_beam_bending: float
    governing_mode: str
    governing_safety_factor: float
    passes_aisc: bool

    def to_dict(self) -> dict[str, Any]:
        return {
            'section': self.section.to_dict(),
            'phi_moment_knm': round(self.phi_moment_knm, 3), 'phi_beam_shear_kn': round(self.phi_beam_shear_kn, 3),
            'whitmore_width_mm': round(self.whitmore_width_mm, 3),
            'effective_whitmore_width_mm': round(self.effective_whitmore_width_mm, 3),
            'phi_whitmore_kn': round(self.phi_whitmore_kn, 3), 'n_bolts': self.n_bolts,
            'hole_diameter_mm': round(self.hole_diameter_mm, 3), 'phi_bolt_shear_kn': round(self.phi_bolt_shear_kn, 3),
            'agv_mm2': round(self.agv_mm2, 3), 'anv_mm2': round(self.anv_mm2, 3), 'ant_mm2': round(self.ant_mm2, 3),
            'phi_block_shear_kn': round(self.phi_block_shear_kn, 3),
            'axial_load_kn': round(self.axial_load_kn, 3), 'shear_load_kn': round(self.shear_load_kn, 3),
            'moment_knm': round(self.moment_knm, 3),
            'sf_whitmore': round(self.sf_whitmore, 4), 'sf_bolt_shear': round(self.sf_bolt_shear, 4),
            'sf_block_shear': round(self.sf_block_shear, 4),
            'sf_beam_shear': round(self.sf_beam_shear, 4) if math.isfinite(self.sf_beam_shear) else None,
            'sf_beam_bending': round(self.sf_beam_bending, 4) if math.isfinite(self.sf_beam_bending) else None,
            'governing_mode': self.governing_mode,
            'governing_safety_factor': round(self.governing_safety_factor, 4),
            'passes_aisc': self.passes_aisc,
        }


@dataclass(frozen=True)
class IBeamGussetOCCResult:
    """OCC B-Rep solid/compound build output for I-beam + bolted gusset joint."""

    shape: Any
    ibeam_shape: Any
    gusset_shape: Any
    is_valid: bool
    volume_mm3: float
    analytical_volume_mm3: float
    volume_rel_error: float
    bbox_min_mm: tuple[float, float, float]
    bbox_max_mm: tuple[float, float, float]
    n_bolt_holes: int
    sizing: IBeamGussetSizingResult

    def to_dict(self) -> dict[str, Any]:
        return {
            'is_valid': self.is_valid, 'volume_mm3': round(self.volume_mm3, 3),
            'analytical_volume_mm3': round(self.analytical_volume_mm3, 3),
            'volume_rel_error': round(self.volume_rel_error, 8),
            'bbox_min_mm': tuple(round(v, 3) for v in self.bbox_min_mm),
            'bbox_max_mm': tuple(round(v, 3) for v in self.bbox_max_mm),
            'n_bolt_holes': self.n_bolt_holes, 'sizing': self.sizing.to_dict(),
        }


def compute_ibeam_section_properties(beam: IBeamSectionSpec) -> IBeamSectionProperties:
    """Compute exact wide-flange I-beam section properties."""
    d = _length_mm(beam.depth, 'depth')
    bf = _length_mm(beam.flange_width, 'flange_width')
    tf = _length_mm(beam.flange_thickness, 'flange_thickness')
    tw = _length_mm(beam.web_thickness, 'web_thickness')
    _length_mm(beam.member_length, 'member_length')
    fy = _pos_float(beam.steel_fy_mpa, 'steel_fy_mpa')
    fu = _pos_float(beam.steel_fu_mpa, 'steel_fu_mpa')
    _pos_float(beam.elastic_modulus_mpa, 'elastic_modulus_mpa')

    if d <= 2.0 * tf:
        raise ValueError(f'depth ({d} mm) must exceed 2 * flange_thickness ({2.0 * tf} mm).')
    if bf <= tw:
        raise ValueError(f'flange_width ({bf} mm) must exceed web_thickness ({tw} mm).')
    if fu < fy:
        raise ValueError(f'steel_fu_mpa ({fu}) must be >= steel_fy_mpa ({fy}).')

    hw = d - 2.0 * tf
    area = 2.0 * bf * tf + hw * tw
    ix = (bf * (d ** 3) - (bf - tw) * (hw ** 3)) / 12.0
    iy = (2.0 * tf * (bf ** 3) + hw * (tw ** 3)) / 12.0
    sx = ix / (0.5 * d)
    zx = bf * tf * (d - tf) + 0.25 * tw * (hw ** 2)
    return IBeamSectionProperties(
        depth_mm=d, flange_width_mm=bf, flange_thickness_mm=tf, web_thickness_mm=tw,
        clear_web_height_mm=hw, area_mm2=area, ix_mm4=ix, iy_mm4=iy,
        sx_mm3=sx, zx_mm3=zx, ry_mm=math.sqrt(iy / area),
    )


def _validate_gusset_geometry(
    sec: IBeamSectionProperties, gusset: GussetJointSpec
) -> tuple[float, float, float, float, float, float, float, float, float]:
    lp, hp = _length_mm(gusset.plate_length, 'plate_length'), _length_mm(gusset.plate_height, 'plate_height')
    tg, db = _length_mm(gusset.plate_thickness, 'plate_thickness'), _length_mm(gusset.bolt_diameter, 'bolt_diameter')
    rows, cols = _pos_int(gusset.bolt_rows, 'bolt_rows', minimum=1), _pos_int(gusset.bolt_cols, 'bolt_cols', minimum=2)
    px, gy = _length_mm(gusset.bolt_pitch_x, 'bolt_pitch_x'), _length_mm(gusset.bolt_gage_y, 'bolt_gage_y')
    ex, ey = _length_mm(gusset.edge_distance_x, 'edge_distance_x'), _length_mm(gusset.edge_distance_y, 'edge_distance_y')
    _pos_float(gusset.bolt_fnv_mpa, 'bolt_fnv_mpa')
    _pos_int(gusset.shear_planes, 'shear_planes', minimum=1)
    u_bs = _pos_float(gusset.u_bs, 'u_bs')
    fy_g, fu_g = _pos_float(gusset.gusset_fy_mpa, 'gusset_fy_mpa'), _pos_float(gusset.gusset_fu_mpa, 'gusset_fu_mpa')
    clr = _pos_float(gusset.hole_clearance_mm, 'hole_clearance_mm', allow_zero=True)
    if u_bs > 1.0:
        raise ValueError(f'u_bs must be in (0, 1], got {u_bs}.')
    if fu_g < fy_g:
        raise ValueError(f'gusset_fu_mpa ({fu_g}) must be >= gusset_fy_mpa ({fy_g}).')
    if hp > sec.clear_web_height_mm + 1e-6:
        raise ValueError(f'plate_height ({hp} mm) must fit within clear web height ({sec.clear_web_height_mm:.2f} mm).')
    dh = db + clr
    if dh >= px or (rows > 1 and dh >= gy):
        raise ValueError(f'hole diameter ({dh} mm) must be < bolt_pitch_x ({px}) and bolt_gage_y ({gy}).')
    if ex <= 0.5 * dh or ey <= 0.5 * dh:
        raise ValueError('edge_distance_x and edge_distance_y must exceed hole radius.')
    req_lp, req_hp = (cols - 1) * px + 2.0 * ex, (rows - 1) * gy + 2.0 * ey
    if lp < req_lp - 1e-6:
        raise ValueError(f'plate_length ({lp} mm) < required bolt pattern length ({req_lp:.2f} mm).')
    if hp < req_hp - 1e-6:
        raise ValueError(f'plate_height ({hp} mm) < required bolt pattern height ({req_hp:.2f} mm).')
    return lp, hp, tg, db, dh, px, gy, ex, ey


def analyze_ibeam_gusset_joint(
    beam: IBeamSectionSpec, gusset: GussetJointSpec,
    *, axial_load_kn: float, shear_load_kn: float = 0.0, moment_knm: float = 0.0,
) -> IBeamGussetSizingResult:
    """Evaluate AISC 360 capacities and governing safety factor for the joint."""
    sec = compute_ibeam_section_properties(beam)
    _, hp, tg, db, dh, px, gy, ex, ey = _validate_gusset_geometry(sec, gusset)
    p_u = _pos_float(axial_load_kn, 'axial_load_kn')
    v_u = _pos_float(shear_load_kn, 'shear_load_kn', allow_zero=True)
    m_u = _pos_float(moment_knm, 'moment_knm', allow_zero=True)
    phi_moment_knm = 0.90 * beam.steel_fy_mpa * sec.zx_mm3 * 1e-6
    phi_beam_shear_kn = 0.90 * 0.60 * beam.steel_fy_mpa * (sec.depth_mm * sec.web_thickness_mm) * 1e-3
    bolt_span_x, bolt_span_y = (gusset.bolt_cols - 1) * px, (gusset.bolt_rows - 1) * gy
    whitmore_w = bolt_span_y + 2.0 * bolt_span_x * math.tan(math.radians(30.0))
    eff_whitmore_w = min(whitmore_w, hp)
    phi_whitmore_kn = 0.90 * gusset.gusset_fy_mpa * eff_whitmore_w * tg * 1e-3
    n_bolts = gusset.bolt_rows * gusset.bolt_cols
    phi_bolt_shear_kn = 0.75 * n_bolts * gusset.shear_planes * gusset.bolt_fnv_mpa * (0.25 * math.pi * db ** 2) * 1e-3
    lv = bolt_span_x + ex
    if gusset.bolt_rows >= 2:
        agv, anv = 2.0 * lv * tg, 2.0 * (lv - (gusset.bolt_cols - 0.5) * dh) * tg
        ant = (bolt_span_y - (gusset.bolt_rows - 1) * dh) * tg
    else:
        agv, anv = lv * tg, (lv - (gusset.bolt_cols - 0.5) * dh) * tg
        ant = (ey - 0.5 * dh) * tg
    rn_rupt = 0.60 * gusset.gusset_fu_mpa * anv + gusset.u_bs * gusset.gusset_fu_mpa * ant
    rn_yield = 0.60 * gusset.gusset_fy_mpa * agv + gusset.u_bs * gusset.gusset_fu_mpa * ant
    phi_block_shear_kn = 0.75 * min(rn_rupt, rn_yield) * 1e-3
    sf_whitmore, sf_bolt, sf_block = phi_whitmore_kn / p_u, phi_bolt_shear_kn / p_u, phi_block_shear_kn / p_u
    sf_shear = (phi_beam_shear_kn / v_u) if v_u > 0.0 else math.inf
    sf_bend = (phi_moment_knm / m_u) if m_u > 0.0 else math.inf
    modes = {
        'whitmore_yielding': sf_whitmore, 'bolt_group_shear': sf_bolt,
        'block_shear_tearout': sf_block, 'beam_web_shear': sf_shear, 'beam_bending': sf_bend,
    }
    gov_mode = min(modes, key=modes.__getitem__)
    gov_sf = modes[gov_mode]

    return IBeamGussetSizingResult(
        section=sec, phi_moment_knm=phi_moment_knm, phi_beam_shear_kn=phi_beam_shear_kn,
        whitmore_width_mm=whitmore_w, effective_whitmore_width_mm=eff_whitmore_w,
        phi_whitmore_kn=phi_whitmore_kn, n_bolts=n_bolts, hole_diameter_mm=dh,
        phi_bolt_shear_kn=phi_bolt_shear_kn, agv_mm2=agv, anv_mm2=anv, ant_mm2=ant,
        phi_block_shear_kn=phi_block_shear_kn, axial_load_kn=p_u, shear_load_kn=v_u,
        moment_knm=m_u, sf_whitmore=sf_whitmore, sf_bolt_shear=sf_bolt, sf_block_shear=sf_block,
        sf_beam_shear=sf_shear, sf_beam_bending=sf_bend, governing_mode=gov_mode,
        governing_safety_factor=gov_sf, passes_aisc=gov_sf >= 1.0,
    )


def build_ibeam_gusset_joint_occ(
    beam: IBeamSectionSpec,
    gusset: GussetJointSpec,
    *,
    axial_load_kn: float = 250.0,
    shear_load_kn: float = 40.0,
    moment_knm: float = 20.0,
) -> IBeamGussetOCCResult:
    """Build parametric OCC B-Rep I-beam + bolted gusset-plate compound."""
    sizing = analyze_ibeam_gusset_joint(
        beam, gusset, axial_load_kn=axial_load_kn, shear_load_kn=shear_load_kn, moment_knm=moment_knm
    )
    sec = sizing.section
    lp, hp, tg, _, dh, px, gy, ex, _ = _validate_gusset_geometry(sec, gusset)
    length_mm = _length_mm(beam.member_length, 'member_length')

    from OCC.Core.Bnd import Bnd_Box
    from OCC.Core.BRep import BRep_Builder
    from OCC.Core.BRepAlgoAPI import BRepAlgoAPI_Cut
    from OCC.Core.BRepBndLib import brepbndlib
    from OCC.Core.BRepBuilderAPI import BRepBuilderAPI_MakeFace, BRepBuilderAPI_MakePolygon
    from OCC.Core.BRepCheck import BRepCheck_Analyzer
    from OCC.Core.BRepGProp import brepgprop
    from OCC.Core.BRepPrimAPI import BRepPrimAPI_MakeBox, BRepPrimAPI_MakeCylinder, BRepPrimAPI_MakePrism
    from OCC.Core.gp import gp_Ax2, gp_Dir, gp_Pnt, gp_Vec
    from OCC.Core.GProp import GProp_GProps
    from OCC.Core.TopoDS import TopoDS_Compound

    hd, hbf, htw = 0.5 * sec.depth_mm, 0.5 * sec.flange_width_mm, 0.5 * sec.web_thickness_mm
    hyw = hd - sec.flange_thickness_mm
    pts = [
        (0.0, -hd, -hbf), (0.0, -hd, hbf), (0.0, -hyw, hbf), (0.0, -hyw, htw),
        (0.0, hyw, htw), (0.0, hyw, hbf), (0.0, hd, hbf), (0.0, hd, -hbf),
        (0.0, hyw, -hbf), (0.0, hyw, -htw), (0.0, -hyw, -htw), (0.0, -hyw, -hbf),
    ]
    poly = BRepBuilderAPI_MakePolygon()
    for x_p, y_p, z_p in pts:
        poly.Add(gp_Pnt(x_p, y_p, z_p))
    poly.Close()
    ibeam_solid = BRepPrimAPI_MakePrism(
        BRepBuilderAPI_MakeFace(poly.Wire(), True).Face(), gp_Vec(length_mm, 0.0, 0.0)
    ).Shape()

    gusset_shape = BRepPrimAPI_MakeBox(gp_Pnt(0.0, -0.5 * hp, htw), gp_Pnt(lp, 0.5 * hp, htw + tg)).Shape()
    r_hole = 0.5 * dh
    y_start = -0.5 * (gusset.bolt_rows - 1) * gy
    for r_idx in range(gusset.bolt_rows):
        y_c = y_start + r_idx * gy
        for c_idx in range(gusset.bolt_cols):
            ax2 = gp_Ax2(gp_Pnt(ex + c_idx * px, y_c, htw - 1.0), gp_Dir(0.0, 0.0, 1.0))
            hole_cyl = BRepPrimAPI_MakeCylinder(ax2, r_hole, tg + 2.0).Shape()
            cut = BRepAlgoAPI_Cut(gusset_shape, hole_cyl)
            cut.Build()
            if not cut.IsDone():
                raise RuntimeError(f'Boolean cut failed for bolt hole ({r_idx}, {c_idx}).')
            gusset_shape = cut.Shape()

    compound = TopoDS_Compound()
    builder = BRep_Builder()
    builder.MakeCompound(compound)
    builder.Add(compound, ibeam_solid)
    builder.Add(compound, gusset_shape)

    props = GProp_GProps()
    brepgprop.VolumeProperties(compound, props)
    vol_mm3 = float(props.Mass())
    analytical_vol = sec.area_mm2 * length_mm + (lp * hp - sizing.n_bolts * math.pi * r_hole ** 2) * tg

    bbox = Bnd_Box()
    brepbndlib.AddOptimal(compound, bbox, True, False)
    xmin, ymin, zmin, xmax, ymax, zmax = bbox.Get()

    return IBeamGussetOCCResult(
        shape=compound, ibeam_shape=ibeam_solid, gusset_shape=gusset_shape,
        is_valid=bool(BRepCheck_Analyzer(compound).IsValid()),
        volume_mm3=vol_mm3, analytical_volume_mm3=analytical_vol,
        volume_rel_error=abs(vol_mm3 - analytical_vol) / analytical_vol,
        bbox_min_mm=(float(xmin), float(ymin), float(zmin)),
        bbox_max_mm=(float(xmax), float(ymax), float(zmax)),
        n_bolt_holes=sizing.n_bolts, sizing=sizing,
    )


TRUSS_GUSSET_PRESETS: dict[str, tuple[IBeamSectionSpec, GussetJointSpec, float]] = {
    'w200x46_standard': (
        IBeamSectionSpec(203.0 * mm, 203.0 * mm, 11.0 * mm, 7.2 * mm, 600.0 * mm, 345.0, 450.0),
        GussetJointSpec(260.0 * mm, 160.0 * mm, 12.0 * mm, 20.0 * mm, 2, 3, 65.0 * mm, 70.0 * mm, 45.0 * mm, 45.0 * mm),
        250.0,
    ),
    'w310x97_heavy': (
        IBeamSectionSpec(308.0 * mm, 305.0 * mm, 15.4 * mm, 9.9 * mm, 900.0 * mm, 345.0, 450.0),
        GussetJointSpec(360.0 * mm, 240.0 * mm, 16.0 * mm, 24.0 * mm, 3, 4, 80.0 * mm, 75.0 * mm, 50.0 * mm, 45.0 * mm),
        600.0,
    ),
}


def get_truss_gusset_preset(name: str) -> tuple[IBeamSectionSpec, GussetJointSpec, float]:
    """Return a named structural I-beam + bolted gusset preset."""
    if name not in TRUSS_GUSSET_PRESETS:
        raise KeyError(f'Unknown preset {name!r}; expected one of {sorted(TRUSS_GUSSET_PRESETS)}.')
    return TRUSS_GUSSET_PRESETS[name]


__all__ = [
    'GussetJointSpec', 'IBeamGussetOCCResult', 'IBeamGussetSizingResult',
    'IBeamSectionProperties', 'IBeamSectionSpec', 'TRUSS_GUSSET_PRESETS',
    'analyze_ibeam_gusset_joint', 'build_ibeam_gusset_joint_occ',
    'compute_ibeam_section_properties', 'get_truss_gusset_preset',
]
