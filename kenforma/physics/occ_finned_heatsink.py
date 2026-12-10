"""OCC finned heat-sink extrusion builder and natural/forced convection optimizer.

Pure-Python thermal analysis & fin-count optimization:
- Natural convection via Bar-Cohen & Rohsenow optimal fin spacing and Elenbaas
  channel Nusselt correlation.
- Forced convection laminar/turbulent parallel-plate channel HTC and pressure drop.
- Hyperbolic-tangent fin efficiency, base conduction, Lee-Song spreading resistance,
  total ``R_th``, and junction temperature.

OCC B-Rep builder (``build_finned_heatsink_occ``, lazy OCC imports only):
- Single-profile extruded baseplate + parallel rectangular fin array solid
  via ``BRepPrimAPI_MakePrism`` with ``BRepCheck_Analyzer`` validity, exact
  analytical volume, and bounding-box checks.

Zero OCC, PyQt6, or OpenGL imports at module load.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any

from pint import Quantity

from kenforma.units import mm

HEATSINK_MATERIALS: dict[str, dict[str, float]] = {
    'al_6063_t5': {'k_w_mk': 201.0, 'density_kg_m3': 2700.0},
    'al_6061_t6': {'k_w_mk': 167.0, 'density_kg_m3': 2700.0},
    'copper_c110': {'k_w_mk': 388.0, 'density_kg_m3': 8960.0},
}
VALID_CONVECTION_MODES = ('natural', 'forced')


def _length_mm(val: Any, name: str) -> float:
    if not isinstance(val, Quantity):
        raise TypeError(f'{name} must be a Pint length Quantity (e.g. 80 * mm), got {type(val).__name__}.')
    if not val.check('[length]'):
        raise TypeError(f'{name} must have length dimensions, got {val.dimensionality}.')
    mag = float(val.to(mm).magnitude)
    if not math.isfinite(mag) or mag <= 0.0:
        raise ValueError(f'{name} must be finite and > 0, got {mag!r}.')
    return mag


def _pos_float(val: Any, name: str, *, allow_zero: bool = False) -> float:
    fval = float(val)
    if not math.isfinite(fval):
        raise ValueError(f'{name} must be finite, got {val!r}.')
    if allow_zero:
        if fval < 0.0:
            raise ValueError(f'{name} must be >= 0, got {val!r}.')
    elif fval <= 0.0:
        raise ValueError(f'{name} must be > 0, got {val!r}.')
    return fval


@dataclass(frozen=True)
class HeatsinkThermalResult:
    """Thermal resistance network and convective performance of a finned heat sink."""

    mode: str
    material: str
    base_length_mm: float
    base_width_mm: float
    base_thickness_mm: float
    fin_height_mm: float
    fin_thickness_mm: float
    fin_count: int
    fin_spacing_mm: float
    optimal_natural_spacing_mm: float
    htc_w_m2k: float
    fin_efficiency: float
    overall_surface_efficiency: float
    total_surface_area_cm2: float
    r_th_conv_c_w: float
    r_th_base_c_w: float
    r_th_spreading_c_w: float
    r_th_total_c_w: float
    base_temp_c: float
    junction_temp_c: float
    pressure_drop_pa: float
    mass_g: float

    def to_dict(self) -> dict[str, Any]:
        return {
            'mode': self.mode,
            'material': self.material,
            'base_length_mm': round(self.base_length_mm, 4),
            'base_width_mm': round(self.base_width_mm, 4),
            'base_thickness_mm': round(self.base_thickness_mm, 4),
            'fin_height_mm': round(self.fin_height_mm, 4),
            'fin_thickness_mm': round(self.fin_thickness_mm, 4),
            'fin_count': self.fin_count,
            'fin_spacing_mm': round(self.fin_spacing_mm, 4),
            'optimal_natural_spacing_mm': round(self.optimal_natural_spacing_mm, 4),
            'htc_w_m2k': round(self.htc_w_m2k, 4),
            'fin_efficiency': round(self.fin_efficiency, 4),
            'overall_surface_efficiency': round(self.overall_surface_efficiency, 4),
            'total_surface_area_cm2': round(self.total_surface_area_cm2, 4),
            'r_th_conv_c_w': round(self.r_th_conv_c_w, 4),
            'r_th_base_c_w': round(self.r_th_base_c_w, 4),
            'r_th_spreading_c_w': round(self.r_th_spreading_c_w, 4),
            'r_th_total_c_w': round(self.r_th_total_c_w, 4),
            'base_temp_c': round(self.base_temp_c, 2),
            'junction_temp_c': round(self.junction_temp_c, 2),
            'pressure_drop_pa': round(self.pressure_drop_pa, 4),
            'mass_g': round(self.mass_g, 2),
        }


@dataclass(frozen=True)
class OCCHeatsinkResult:
    """OCC B-Rep extruded finned heat-sink solid coupled with thermal analysis."""

    shape: Any
    valid: bool
    solid_volume_mm3: float
    bbox_mm: tuple[float, float, float, float, float, float]
    thermal_result: HeatsinkThermalResult

    def to_dict(self) -> dict[str, Any]:
        return {
            'valid': self.valid,
            'solid_volume_mm3': round(self.solid_volume_mm3, 4),
            'bbox_mm': [round(v, 4) for v in self.bbox_mm],
            'thermal_result': self.thermal_result.to_dict(),
        }


def analyze_finned_heatsink(
    base_length: Any,
    base_width: Any,
    base_thickness: Any,
    fin_height: Any,
    fin_thickness: Any,
    fin_count: int,
    heat_load_w: float,
    *,
    mode: str = 'natural',
    air_velocity_m_s: float = 2.0,
    ambient_temp_c: float = 25.0,
    source_area_mm2: float | None = None,
    r_jc_c_w: float = 0.25,
    material: str = 'al_6063_t5',
) -> HeatsinkThermalResult:
    """Analyze a parallel-plate rectangular finned heat sink in natural or forced convection."""
    bl_mm = _length_mm(base_length, 'base_length')
    bw_mm = _length_mm(base_width, 'base_width')
    bt_mm = _length_mm(base_thickness, 'base_thickness')
    fh_mm = _length_mm(fin_height, 'fin_height')
    ft_mm = _length_mm(fin_thickness, 'fin_thickness')
    nf = int(fin_count)
    if nf < 2:
        raise ValueError(f'fin_count must be >= 2, got {fin_count!r}.')
    s_mm = (bw_mm - nf * ft_mm) / (nf - 1)
    if s_mm <= 0.0:
        raise ValueError(f'fin_count={nf} with fin_thickness={ft_mm} mm exceeds base_width={bw_mm} mm.')

    conv_mode = str(mode).strip().lower()
    if conv_mode not in VALID_CONVECTION_MODES:
        raise ValueError(f'mode must be one of {VALID_CONVECTION_MODES}, got {mode!r}.')
    mat_key = str(material).strip().lower()
    if mat_key not in HEATSINK_MATERIALS:
        raise ValueError(f'Unknown material {material!r}; expected one of {sorted(HEATSINK_MATERIALS)}.')
    mat = HEATSINK_MATERIALS[mat_key]
    q_w = _pos_float(heat_load_w, 'heat_load_w')
    v_air = _pos_float(air_velocity_m_s, 'air_velocity_m_s') if conv_mode == 'forced' else 0.0
    r_jc = _pos_float(r_jc_c_w, 'r_jc_c_w', allow_zero=True)

    # Air properties at ~50 C film temperature
    k_air, nu_air, pr_air, rho_air = 0.0278, 1.80e-5, 0.704, 1.09
    g_acc, beta_air, dt_ref = 9.80665, 1.0 / 323.15, 45.0

    l_m, w_m, tb_m = bl_mm * 1e-3, bw_mm * 1e-3, bt_mm * 1e-3
    hf_m, tf_m, s_m = fh_mm * 1e-3, ft_mm * 1e-3, s_mm * 1e-3

    # Bar-Cohen & Rohsenow optimal natural-convection spacing (m -> mm)
    s_opt_m = 2.714 * ((l_m * (nu_air ** 2)) / (g_acc * beta_air * dt_ref * pr_air)) ** 0.25

    if conv_mode == 'natural':
        ra_s = g_acc * beta_air * dt_ref * (s_m ** 3) * pr_air / (nu_air ** 2)
        el = max(1e-6, ra_s * (s_m / l_m))
        nu_s = ((576.0 / (el ** 2)) + (2.873 / math.sqrt(el))) ** -0.5
        htc = nu_s * k_air / s_m
        dp_pa = 0.0
    else:
        dh_m = 2.0 * s_m * hf_m / (s_m + hf_m)
        re_dh = v_air * dh_m / nu_air
        if re_dh < 2300.0:
            gz = re_dh * pr_air * (dh_m / l_m)
            nu_dh = (7.54 ** 3 + (1.841 * (gz ** (1.0 / 3.0))) ** 3) ** (1.0 / 3.0)
            f_ch = 96.0 / max(re_dh, 1.0)
        else:
            nu_dh = 0.023 * (re_dh ** 0.8) * (pr_air ** 0.33)
            f_ch = 0.3164 / (re_dh ** 0.25)
        htc = nu_dh * k_air / dh_m
        dp_pa = f_ch * (l_m / dh_m) * 0.5 * rho_air * (v_air ** 2)

    k_mat = mat['k_w_mk']
    m_fin = math.sqrt(2.0 * htc / (k_mat * tf_m))
    hc_m = hf_m + 0.5 * tf_m
    mh = m_fin * hc_m
    eta_f = math.tanh(mh) / mh if mh > 1e-9 else 1.0

    a_fins_m2 = nf * (2.0 * hf_m * l_m + tf_m * l_m)
    a_unfin_m2 = (nf - 1) * s_m * l_m
    a_total_m2 = a_fins_m2 + a_unfin_m2
    eta_o = 1.0 - (a_fins_m2 / a_total_m2) * (1.0 - eta_f)

    r_conv = 1.0 / (eta_o * htc * a_total_m2)
    a_base_m2 = l_m * w_m
    r_base = tb_m / (k_mat * a_base_m2)

    if source_area_mm2 is not None:
        a_src_m2 = _pos_float(source_area_mm2, 'source_area_mm2') * 1e-6
        if a_src_m2 < a_base_m2:
            r_spread = (1.0 - math.sqrt(a_src_m2 / a_base_m2)) / (k_mat * math.sqrt(math.pi * a_src_m2))
        else:
            r_spread = 0.0
    else:
        r_spread = 0.0

    r_total = r_conv + r_base + r_spread
    t_base = float(ambient_temp_c) + q_w * r_total
    t_junc = t_base + q_w * r_jc
    vol_m3 = l_m * (w_m * tb_m + nf * tf_m * hf_m)
    mass_g = vol_m3 * mat['density_kg_m3'] * 1000.0

    return HeatsinkThermalResult(
        mode=conv_mode,
        material=mat_key,
        base_length_mm=bl_mm,
        base_width_mm=bw_mm,
        base_thickness_mm=bt_mm,
        fin_height_mm=fh_mm,
        fin_thickness_mm=ft_mm,
        fin_count=nf,
        fin_spacing_mm=s_mm,
        optimal_natural_spacing_mm=s_opt_m * 1000.0,
        htc_w_m2k=htc,
        fin_efficiency=eta_f,
        overall_surface_efficiency=eta_o,
        total_surface_area_cm2=a_total_m2 * 1e4,
        r_th_conv_c_w=r_conv,
        r_th_base_c_w=r_base,
        r_th_spreading_c_w=r_spread,
        r_th_total_c_w=r_total,
        base_temp_c=t_base,
        junction_temp_c=t_junc,
        pressure_drop_pa=dp_pa,
        mass_g=mass_g,
    )


def optimize_fin_count(
    base_length: Any,
    base_width: Any,
    base_thickness: Any,
    fin_height: Any,
    fin_thickness: Any,
    heat_load_w: float,
    *,
    mode: str = 'natural',
    air_velocity_m_s: float = 2.0,
    min_spacing: Any = 1.5 * mm,
    material: str = 'al_6063_t5',
) -> HeatsinkThermalResult:
    """Sweep feasible fin counts and return the design minimizing total thermal resistance."""
    bw_mm = _length_mm(base_width, 'base_width')
    ft_mm = _length_mm(fin_thickness, 'fin_thickness')
    smin_mm = _length_mm(min_spacing, 'min_spacing')
    max_n = int(math.floor((bw_mm + smin_mm) / (ft_mm + smin_mm)))
    if max_n < 2:
        raise ValueError('base_width is too narrow for even 2 fins at min_spacing.')

    best: HeatsinkThermalResult | None = None
    for n in range(2, max_n + 1):
        cand = analyze_finned_heatsink(
            base_length, base_width, base_thickness, fin_height, fin_thickness, n, heat_load_w,
            mode=mode, air_velocity_m_s=air_velocity_m_s, material=material,
        )
        if best is None or cand.r_th_total_c_w < best.r_th_total_c_w:
            best = cand
    assert best is not None
    return best


def build_finned_heatsink_occ(
    base_length: Any = 80.0 * mm,
    base_width: Any = 60.0 * mm,
    base_thickness: Any = 6.0 * mm,
    fin_height: Any = 25.0 * mm,
    fin_thickness: Any = 2.0 * mm,
    fin_count: int = 8,
    heat_load_w: float = 35.0,
    *,
    mode: str = 'forced',
    air_velocity_m_s: float = 2.5,
    material: str = 'al_6063_t5',
) -> OCCHeatsinkResult:
    """Build a valid OCC B-Rep extruded finned heat-sink solid and compute thermal performance."""
    thermal = analyze_finned_heatsink(
        base_length, base_width, base_thickness, fin_height, fin_thickness, fin_count, heat_load_w,
        mode=mode, air_velocity_m_s=air_velocity_m_s, material=material,
    )
    bl = thermal.base_length_mm
    bw = thermal.base_width_mm
    bt = thermal.base_thickness_mm
    fh = thermal.fin_height_mm
    ft = thermal.fin_thickness_mm
    sp = thermal.fin_spacing_mm
    nf = thermal.fin_count

    # Construct closed 2D YZ cross-section polygon: base bottom -> right -> top fins -> left -> close
    yz_pts: list[tuple[float, float]] = [(0.0, 0.0), (bw, 0.0)]
    for k in range(nf - 1, -1, -1):
        y_left = k * (ft + sp)
        y_right = y_left + ft
        yz_pts.append((y_right, bt + fh))
        yz_pts.append((y_left, bt + fh))
        if k > 0:
            yz_pts.append((y_left, bt))
            yz_pts.append((y_left - sp, bt))

    # Lazy OCC imports — never imported at module load time.
    from OCC.Core.Bnd import Bnd_Box
    from OCC.Core.BRepBndLib import brepbndlib
    from OCC.Core.BRepBuilderAPI import BRepBuilderAPI_MakeFace, BRepBuilderAPI_MakePolygon
    from OCC.Core.BRepCheck import BRepCheck_Analyzer
    from OCC.Core.BRepGProp import brepgprop
    from OCC.Core.BRepPrimAPI import BRepPrimAPI_MakePrism
    from OCC.Core.GProp import GProp_GProps
    from OCC.Core.gp import gp_Pnt, gp_Vec

    poly = BRepBuilderAPI_MakePolygon()
    for y, z in yz_pts:
        poly.Add(gp_Pnt(0.0, y, z))
    poly.Close()
    face = BRepBuilderAPI_MakeFace(poly.Wire(), True).Face()
    solid = BRepPrimAPI_MakePrism(face, gp_Vec(bl, 0.0, 0.0)).Shape()

    valid = bool(BRepCheck_Analyzer(solid).IsValid())
    props = GProp_GProps()
    brepgprop.VolumeProperties(solid, props)
    vol = abs(float(props.Mass()))

    box = Bnd_Box()
    brepbndlib.Add(solid, box)
    xmin, ymin, zmin, xmax, ymax, zmax = box.Get()
    return OCCHeatsinkResult(
        shape=solid,
        valid=valid,
        solid_volume_mm3=vol,
        bbox_mm=(float(xmin), float(ymin), float(zmin), float(xmax), float(ymax), float(zmax)),
        thermal_result=thermal,
    )
