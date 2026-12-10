"""TEMA shell-and-tube heat exchanger sizing and OCC B-Rep tube-bundle builder.

Pure-Python engineering sizing:
- Triangular (30 deg) and square (90 deg) TEMA tube-pitch layout coordinates.
- Tube-side Dittus-Boelter heat-transfer coefficient & Darcy-Weisbach pressure drop.
- Shell-side Kern equivalent diameter, cross-flow velocity, ``h_o``, and ``dP``.
- Overall ``U``, counter-flow LMTD, required vs. available area, and margin %.

OCC B-Rep builder (``build_tube_bundle_occ``, lazy OCC imports only):
- Builds a ``BRepCheck_Analyzer``-valid compound containing perforated front/rear
  tubesheets, perforated segmental baffles, and hollow heat-exchanger tubes.

Zero OCC, PyQt6, or OpenGL imports at module load.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any

from pint import Quantity

from kenforma.units import mm

VALID_TUBE_LAYOUTS = ('triangular', 'square')


def _length_mm(val: Any, name: str, *, allow_zero: bool = False) -> float:
    if not isinstance(val, Quantity):
        raise TypeError(f'{name} must be a Pint length Quantity (e.g. 16 * mm), got {type(val).__name__}.')
    if not val.check('[length]'):
        raise TypeError(f'{name} must have length dimensions, got {val.dimensionality}.')
    mag = float(val.to(mm).magnitude)
    if not math.isfinite(mag):
        raise ValueError(f'{name} must be finite, got {mag!r}.')
    if allow_zero:
        if mag < 0.0:
            raise ValueError(f'{name} must be >= 0, got {mag}.')
    else:
        if mag <= 0.0:
            raise ValueError(f'{name} must be > 0, got {mag}.')
    return mag


def _pos_float(val: Any, name: str) -> float:
    fval = float(val)
    if not math.isfinite(fval) or fval <= 0.0:
        raise ValueError(f'{name} must be finite and > 0, got {val!r}.')
    return fval


def generate_tube_layout(
    shell_id: Any,
    tube_od: Any,
    tube_pitch: Any,
    layout: str = 'triangular',
    outer_tube_limit_clearance: Any = 6.0 * mm,
) -> tuple[tuple[float, float], ...]:
    """Generate deterministic (x, y) tube centers in mm fitting inside ``shell_id``."""
    ds_mm = _length_mm(shell_id, 'shell_id')
    do_mm = _length_mm(tube_od, 'tube_od')
    pitch_mm = _length_mm(tube_pitch, 'tube_pitch')
    clr_mm = _length_mm(outer_tube_limit_clearance, 'outer_tube_limit_clearance', allow_zero=True)
    lay = str(layout).strip().lower()
    if lay not in VALID_TUBE_LAYOUTS:
        raise ValueError(f'layout must be one of {VALID_TUBE_LAYOUTS}, got {layout!r}.')
    if pitch_mm <= do_mm:
        raise ValueError(f'tube_pitch ({pitch_mm} mm) must exceed tube_od ({do_mm} mm).')

    r_limit = 0.5 * ds_mm - clr_mm - 0.5 * do_mm
    if r_limit <= 0.0:
        raise ValueError('shell_id is too small for tube_od and outer_tube_limit_clearance.')

    dy = pitch_mm * (0.5 * math.sqrt(3.0) if lay == 'triangular' else 1.0)
    ny = int(math.floor(r_limit / dy)) + 1
    nx = int(math.floor(r_limit / pitch_mm)) + 1
    coords: list[tuple[float, float]] = []
    for iy in range(-ny, ny + 1):
        y = iy * dy
        x_shift = (0.5 * pitch_mm) if (lay == 'triangular' and (iy % 2) != 0) else 0.0
        for ix in range(-nx, nx + 1):
            x = ix * pitch_mm + x_shift
            if math.hypot(x, y) <= r_limit + 1e-9:
                coords.append((round(x, 6), round(y, 6)))
    if not coords:
        raise ValueError('No tubes fit inside the specified shell_id and pitch.')
    coords.sort()
    return tuple(coords)


@dataclass(frozen=True)
class HeatExchangerResult:
    """TEMA shell-and-tube thermal and hydraulic sizing result."""

    layout: str
    n_tubes: int
    tube_coords_mm: tuple[tuple[float, float], ...]
    heat_duty_w: float
    lmtd_c: float
    tube_reynolds: float
    shell_reynolds: float
    h_tube_w_m2k: float
    h_shell_w_m2k: float
    overall_u_w_m2k: float
    required_area_m2: float
    available_area_m2: float
    area_margin_pct: float
    tube_dp_kpa: float
    shell_dp_kpa: float

    def to_dict(self) -> dict[str, Any]:
        return {
            'layout': self.layout,
            'n_tubes': self.n_tubes,
            'heat_duty_w': round(self.heat_duty_w, 4),
            'lmtd_c': round(self.lmtd_c, 4),
            'tube_reynolds': round(self.tube_reynolds, 2),
            'shell_reynolds': round(self.shell_reynolds, 2),
            'h_tube_w_m2k': round(self.h_tube_w_m2k, 4),
            'h_shell_w_m2k': round(self.h_shell_w_m2k, 4),
            'overall_u_w_m2k': round(self.overall_u_w_m2k, 4),
            'required_area_m2': round(self.required_area_m2, 6),
            'available_area_m2': round(self.available_area_m2, 6),
            'area_margin_pct': round(self.area_margin_pct, 4),
            'tube_dp_kpa': round(self.tube_dp_kpa, 4),
            'shell_dp_kpa': round(self.shell_dp_kpa, 4),
        }


@dataclass(frozen=True)
class OCCTubeBundleResult:
    """OCC B-Rep compound of perforated tubesheets, baffles, and hollow tubes."""

    compound: Any
    valid: bool
    n_tubes: int
    n_baffles: int
    total_volume_mm3: float
    thermal_result: HeatExchangerResult | None

    def to_dict(self) -> dict[str, Any]:
        return {
            'valid': self.valid,
            'n_tubes': self.n_tubes,
            'n_baffles': self.n_baffles,
            'total_volume_mm3': round(self.total_volume_mm3, 4),
            'thermal_result': None if self.thermal_result is None else self.thermal_result.to_dict(),
        }


def size_shell_and_tube_hx(
    shell_id: Any,
    tube_od: Any,
    tube_wall: Any,
    tube_pitch: Any,
    tube_length: Any,
    baffle_spacing: Any,
    hot_mass_flow_kg_s: float,
    hot_t_in_c: float,
    hot_t_out_c: float,
    cold_mass_flow_kg_s: float,
    cold_t_in_c: float,
    cold_t_out_c: float,
    layout: str = 'triangular',
    tube_passes: int = 1,
    tube_k_w_mk: float = 16.0,
    fouling_r_m2k_w: float = 0.0002,
    cp_hot_j_kgk: float = 4180.0,
    mu_hot_pa_s: float = 0.00055,
    k_hot_w_mk: float = 0.64,
    rho_hot_kg_m3: float = 985.0,
    cp_cold_j_kgk: float = 4182.0,
    mu_cold_pa_s: float = 0.00089,
    k_cold_w_mk: float = 0.60,
    rho_cold_kg_m3: float = 997.0,
) -> HeatExchangerResult:
    """Size a TEMA shell-and-tube heat exchanger (Dittus-Boelter tube + Kern shell)."""
    ds_mm = _length_mm(shell_id, 'shell_id')
    do_mm = _length_mm(tube_od, 'tube_od')
    wall_mm = _length_mm(tube_wall, 'tube_wall')
    pitch_mm = _length_mm(tube_pitch, 'tube_pitch')
    len_mm = _length_mm(tube_length, 'tube_length')
    b_mm = _length_mm(baffle_spacing, 'baffle_spacing')
    if 2.0 * wall_mm >= do_mm:
        raise ValueError('2 * tube_wall must be strictly less than tube_od.')
    di_mm = do_mm - 2.0 * wall_mm

    m_hot = _pos_float(hot_mass_flow_kg_s, 'hot_mass_flow_kg_s')
    m_cold = _pos_float(cold_mass_flow_kg_s, 'cold_mass_flow_kg_s')
    passes = int(tube_passes)
    if passes < 1:
        raise ValueError(f'tube_passes must be >= 1, got {tube_passes!r}.')

    dt1 = float(hot_t_in_c) - float(cold_t_out_c)
    dt2 = float(hot_t_out_c) - float(cold_t_in_c)
    if float(hot_t_in_c) <= float(hot_t_out_c) or float(cold_t_out_c) <= float(cold_t_in_c):
        raise ValueError('Hot fluid must cool down and cold fluid must warm up.')
    if dt1 <= 0.0 or dt2 <= 0.0:
        raise ValueError('Temperature cross detected: hot_t_in > cold_t_out and hot_t_out > cold_t_in required.')
    lmtd = dt1 if abs(dt1 - dt2) <= 1e-6 else (dt1 - dt2) / math.log(dt1 / dt2)

    coords = generate_tube_layout(shell_id, tube_od, tube_pitch, layout=layout)
    n_tubes = len(coords)
    q_w = m_hot * _pos_float(cp_hot_j_kgk, 'cp_hot_j_kgk') * (float(hot_t_in_c) - float(hot_t_out_c))

    # Tube-side (cold fluid): Dittus-Boelter heating correlation
    di_m, do_m, len_m = di_mm * 1e-3, do_mm * 1e-3, len_mm * 1e-3
    ds_m, p_m, b_m = ds_mm * 1e-3, pitch_mm * 1e-3, b_mm * 1e-3
    tubes_per_pass = max(1.0, n_tubes / passes)
    area_t = tubes_per_pass * 0.25 * math.pi * (di_m ** 2)
    v_t = m_cold / (rho_cold_kg_m3 * area_t)
    re_t = rho_cold_kg_m3 * v_t * di_m / mu_cold_pa_s
    pr_t = cp_cold_j_kgk * mu_cold_pa_s / k_cold_w_mk
    nu_t = 3.66 if re_t < 2300.0 else 0.023 * (re_t ** 0.8) * (pr_t ** 0.4)
    h_i = nu_t * k_cold_w_mk / di_m
    f_t = (64.0 / max(re_t, 1.0)) if re_t < 2300.0 else (0.3164 / (re_t ** 0.25))
    dp_t_pa = (f_t * (len_m * passes / di_m) + 4.0 * passes) * 0.5 * rho_cold_kg_m3 * (v_t ** 2)

    # Shell-side (hot fluid): Kern method
    lay = str(layout).strip().lower()
    if lay == 'triangular':
        de_m = (4.0 * ((math.sqrt(3.0) / 4.0) * (p_m ** 2) - (math.pi / 8.0) * (do_m ** 2))) / (0.5 * math.pi * do_m)
    else:
        de_m = (4.0 * ((p_m ** 2) - 0.25 * math.pi * (do_m ** 2))) / (math.pi * do_m)
    area_s = ds_m * (p_m - do_m) * b_m / p_m
    g_s = m_hot / area_s
    re_s = g_s * de_m / mu_hot_pa_s
    pr_s = cp_hot_j_kgk * mu_hot_pa_s / k_hot_w_mk
    nu_s = 0.36 * (re_s ** 0.55) * (pr_s ** (1.0 / 3.0))
    h_o = nu_s * k_hot_w_mk / de_m
    n_baffles = max(1, int(len_m / b_m) - 1)
    f_s = math.exp(0.576 - 0.19 * math.log(max(re_s, 10.0)))
    dp_s_pa = f_s * (g_s ** 2) * ds_m * (n_baffles + 1) / (2.0 * rho_hot_kg_m3 * de_m)

    r_wall = do_m * math.log(do_m / di_m) / (2.0 * _pos_float(tube_k_w_mk, 'tube_k_w_mk'))
    u_overall = 1.0 / ((do_m / (di_m * h_i)) + r_wall + (1.0 / h_o) + max(0.0, float(fouling_r_m2k_w)))
    a_req = q_w / (u_overall * lmtd)
    a_avail = n_tubes * math.pi * do_m * len_m
    margin_pct = ((a_avail / a_req) - 1.0) * 100.0

    return HeatExchangerResult(
        layout=lay,
        n_tubes=n_tubes,
        tube_coords_mm=coords,
        heat_duty_w=q_w,
        lmtd_c=lmtd,
        tube_reynolds=re_t,
        shell_reynolds=re_s,
        h_tube_w_m2k=h_i,
        h_shell_w_m2k=h_o,
        overall_u_w_m2k=u_overall,
        required_area_m2=a_req,
        available_area_m2=a_avail,
        area_margin_pct=margin_pct,
        tube_dp_kpa=dp_t_pa * 1e-3,
        shell_dp_kpa=dp_s_pa * 1e-3,
    )


def build_tube_bundle_occ(
    shell_id: Any = 120.0 * mm,
    tube_od: Any = 16.0 * mm,
    tube_wall: Any = 2.0 * mm,
    tube_pitch: Any = 24.0 * mm,
    tube_length: Any = 300.0 * mm,
    tubesheet_thickness: Any = 15.0 * mm,
    n_baffles: int = 2,
    baffle_thickness: Any = 4.0 * mm,
    layout: str = 'triangular',
    thermal_result: HeatExchangerResult | None = None,
) -> OCCTubeBundleResult:
    """Build a valid OCC B-Rep compound of perforated tubesheets, baffles, and hollow tubes."""
    ds_mm = _length_mm(shell_id, 'shell_id')
    do_mm = _length_mm(tube_od, 'tube_od')
    wall_mm = _length_mm(tube_wall, 'tube_wall')
    len_mm = _length_mm(tube_length, 'tube_length')
    ts_mm = _length_mm(tubesheet_thickness, 'tubesheet_thickness')
    bt_mm = _length_mm(baffle_thickness, 'baffle_thickness')
    if 2.0 * wall_mm >= do_mm:
        raise ValueError('2 * tube_wall must be < tube_od.')
    if 2.0 * ts_mm >= len_mm:
        raise ValueError('2 * tubesheet_thickness must be < tube_length.')
    nb = int(n_baffles)
    if nb < 0:
        raise ValueError(f'n_baffles must be >= 0, got {n_baffles!r}.')

    coords = generate_tube_layout(shell_id, tube_od, tube_pitch, layout=layout)
    r_shell = 0.5 * ds_mm
    r_out = 0.5 * do_mm
    r_in = 0.5 * (do_mm - 2.0 * wall_mm)

    # Lazy OCC imports — never imported at module load time.
    from OCC.Core.BRep import BRep_Builder
    from OCC.Core.BRepAlgoAPI import BRepAlgoAPI_Cut
    from OCC.Core.BRepBuilderAPI import BRepBuilderAPI_MakeEdge, BRepBuilderAPI_MakeFace, BRepBuilderAPI_MakeWire
    from OCC.Core.BRepCheck import BRepCheck_Analyzer
    from OCC.Core.BRepGProp import brepgprop
    from OCC.Core.BRepPrimAPI import BRepPrimAPI_MakeCylinder, BRepPrimAPI_MakePrism
    from OCC.Core.GProp import GProp_GProps
    from OCC.Core.TopoDS import TopoDS_Compound
    from OCC.Core.gp import gp_Ax2, gp_Circ, gp_Dir, gp_Pnt, gp_Vec

    builder = BRep_Builder()
    compound = TopoDS_Compound()
    builder.MakeCompound(compound)

    # Shared tube-hole cutter compound spanning full bundle length for clean perforation
    holes_comp = TopoDS_Compound()
    builder.MakeCompound(holes_comp)
    for tx, ty in coords:
        ax = gp_Ax2(gp_Pnt(tx, ty, -2.0), gp_Dir(0.0, 0.0, 1.0))
        builder.Add(holes_comp, BRepPrimAPI_MakeCylinder(ax, r_out, len_mm + 4.0).Shape())

    # 1. Front and rear perforated tubesheets
    for z0 in (0.0, len_mm - ts_mm):
        disk = BRepPrimAPI_MakeCylinder(gp_Ax2(gp_Pnt(0.0, 0.0, z0), gp_Dir(0.0, 0.0, 1.0)), r_shell, ts_mm).Shape()
        perforated = BRepAlgoAPI_Cut(disk, holes_comp).Shape()
        builder.Add(compound, perforated)

    # 2. Perforated transverse baffles evenly spaced between tubesheets
    span_inner = len_mm - 2.0 * ts_mm
    for k in range(1, nb + 1):
        zb = ts_mm + (k * span_inner / (nb + 1)) - 0.5 * bt_mm
        bdisk = BRepPrimAPI_MakeCylinder(gp_Ax2(gp_Pnt(0.0, 0.0, zb), gp_Dir(0.0, 0.0, 1.0)), r_shell - 1.0, bt_mm).Shape()
        perf_baffle = BRepAlgoAPI_Cut(bdisk, holes_comp).Shape()
        builder.Add(compound, perf_baffle)

    # 3. Hollow heat-exchanger tubes spanning full length (non-overlapping with perforated plates)
    for tx, ty in coords:
        ax = gp_Ax2(gp_Pnt(tx, ty, 0.0), gp_Dir(0.0, 0.0, 1.0))
        ow = BRepBuilderAPI_MakeWire(BRepBuilderAPI_MakeEdge(gp_Circ(ax, r_out)).Edge()).Wire()
        iw = BRepBuilderAPI_MakeWire(BRepBuilderAPI_MakeEdge(gp_Circ(ax, r_in)).Edge()).Wire()
        fb = BRepBuilderAPI_MakeFace(ow, True)
        fb.Add(iw.Reversed())
        tube_solid = BRepPrimAPI_MakePrism(fb.Face(), gp_Vec(0.0, 0.0, len_mm)).Shape()
        builder.Add(compound, tube_solid)

    valid = bool(BRepCheck_Analyzer(compound).IsValid())
    props = GProp_GProps()
    brepgprop.VolumeProperties(compound, props)
    total_vol = float(props.Mass())

    return OCCTubeBundleResult(
        compound=compound,
        valid=valid,
        n_tubes=len(coords),
        n_baffles=nb,
        total_volume_mm3=total_vol,
        thermal_result=thermal_result,
    )
