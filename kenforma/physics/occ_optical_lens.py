"""OCC Optical Lens / Mirror Mount & Paraxial ABCD Ray-Trace Builder.

Pure-Python optical engineering (zero OCC/PyQt6/OpenGL at import):
- Optical glass/crystal presets (`BK7`, `fused_silica`, `sapphire`, `ZnSe`).
- Thick-lens Lensmaker & exact 2x2 ABCD transfer-matrix paraxial ray-trace:
  EFL, BFL, FFL, f-number, NA, Airy diffraction disk radius, edge thickness,
  and Coddington/Seidel primary spherical aberration estimate.
- Exact analytical spherical-cap + cylinder lens volume & mass.

Lazy OCC B-Rep builder (`build_optical_lens_bezel_occ`):
- Revolved plano-convex / biconvex lens solid + cylindrical retaining bezel ring
  compound validated with `BRepCheck_Analyzer` and exact volume/bbox extraction.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass
import math
from pathlib import Path
from typing import Any

import numpy as np
from pint import Quantity

from kenforma.units import mm

# (refractive_index_nd, abbe_number_vd, density_g_cm3, cte_ppm_k)
OPTICAL_GLASS_PRESETS: dict[str, dict[str, float]] = {
    "BK7": {"n": 1.5168, "vd": 64.17, "density_g_cm3": 2.51, "cte_ppm_k": 7.1},
    "fused_silica": {"n": 1.4585, "vd": 67.82, "density_g_cm3": 2.20, "cte_ppm_k": 0.55},
    "sapphire": {"n": 1.7682, "vd": 72.24, "density_g_cm3": 3.98, "cte_ppm_k": 5.3},
    "ZnSe": {"n": 2.4065, "vd": 12.0, "density_g_cm3": 5.27, "cte_ppm_k": 7.1},
}


def _length_mm(val: Any, name: str, *, allow_signed: bool = False) -> float:
    if not isinstance(val, Quantity):
        raise TypeError(f"{name} must be a Pint length Quantity, got {type(val).__name__}")
    try:
        out = float(val.to(mm).magnitude)
    except Exception as exc:
        raise TypeError(f"{name} must have length dimensionality: {exc}") from exc
    if not math.isfinite(out) or (out == 0.0 if allow_signed else out <= 0.0):
        bound = "!= 0" if allow_signed else "> 0"
        raise ValueError(f"{name} must be finite and {bound} mm, got {out!r}")
    return out


def _sagitta(radius_mm: float | None, semi_diam_mm: float) -> float:
    """Surface sagitta at radial height semi_diam_mm (0.0 for plano)."""
    if radius_mm is None:
        return 0.0
    if abs(radius_mm) <= semi_diam_mm:
        raise ValueError(
            f"|radius| ({abs(radius_mm):.3f} mm) must exceed lens semi-diameter ({semi_diam_mm:.3f} mm)"
        )
    sign = 1.0 if radius_mm > 0.0 else -1.0
    return radius_mm - sign * math.sqrt(radius_mm * radius_mm - semi_diam_mm * semi_diam_mm)


@dataclass(frozen=True)
class OpticalLensSpec:
    """Parametric thick-lens and retaining-bezel specification."""

    diameter: Quantity = 50.0 * mm
    center_thickness: Quantity = 10.0 * mm
    r1: Quantity | None = 100.0 * mm
    r2: Quantity | None = -100.0 * mm
    material: str = "BK7"
    refractive_index: float | None = None
    wavelength_nm: float = 587.6
    clear_aperture_frac: float = 0.90
    bezel_radial_wall: Quantity = 5.0 * mm
    bezel_axial_margin: Quantity = 3.0 * mm


@dataclass(frozen=True)
class OpticalLensResult:
    """Paraxial ABCD ray-trace, diffraction, Seidel aberration & mass summary."""

    material: str
    refractive_index: float
    wavelength_nm: float
    diameter_mm: float
    clear_aperture_mm: float
    center_thickness_mm: float
    edge_thickness_mm: float
    r1_mm: float | None
    r2_mm: float | None
    abcd_matrix: tuple[tuple[float, float], tuple[float, float]]
    abcd_determinant: float
    efl_mm: float
    bfl_mm: float
    ffl_mm: float
    f_number: float
    numerical_aperture: float
    airy_radius_um: float
    coddington_shape_q: float
    seidel_lsa_mm: float
    seidel_tsa_um: float
    lens_volume_mm3: float
    lens_mass_g: float

    def to_dict(self) -> dict[str, Any]:
        data = asdict(self)
        data["abcd_matrix"] = [list(row) for row in self.abcd_matrix]
        return data


def trace_paraxial_ray(
    abcd_matrix: tuple[tuple[float, float], tuple[float, float]],
    y_in_mm: float,
    theta_in_rad: float,
    *,
    z_after_mm: float = 0.0,
) -> tuple[float, float]:
    """Propagate a paraxial ray (y, theta) through ABCD + free-space distance z_after_mm."""
    mat = np.array(abcd_matrix, dtype=np.float64)
    prop = np.array([[1.0, float(z_after_mm)], [0.0, 1.0]], dtype=np.float64)
    out = prop @ mat @ np.array([float(y_in_mm), float(theta_in_rad)], dtype=np.float64)
    return float(out[0]), float(out[1])


def _resolve_optics(spec: OpticalLensSpec) -> dict[str, Any]:
    diam = _length_mm(spec.diameter, "diameter")
    tc = _length_mm(spec.center_thickness, "center_thickness")
    r1 = _length_mm(spec.r1, "r1", allow_signed=True) if spec.r1 is not None else None
    r2 = _length_mm(spec.r2, "r2", allow_signed=True) if spec.r2 is not None else None
    if r1 is None and r2 is None:
        raise ValueError("At least one surface (r1 or r2) must be curved (non-None)")

    bezel_wall = _length_mm(spec.bezel_radial_wall, "bezel_radial_wall")
    bezel_margin = _length_mm(spec.bezel_axial_margin, "bezel_axial_margin")
    wl = float(spec.wavelength_nm)
    if not math.isfinite(wl) or wl <= 0.0:
        raise ValueError(f"wavelength_nm must be finite and > 0, got {spec.wavelength_nm!r}")
    ca_frac = float(spec.clear_aperture_frac)
    if not math.isfinite(ca_frac) or not (0.1 <= ca_frac <= 1.0):
        raise ValueError(f"clear_aperture_frac must be in [0.1, 1.0], got {spec.clear_aperture_frac!r}")

    if spec.material not in OPTICAL_GLASS_PRESETS:
        raise ValueError(
            f"Unknown optical material {spec.material!r}; choose from {sorted(OPTICAL_GLASS_PRESETS)}"
        )
    preset = OPTICAL_GLASS_PRESETS[spec.material]
    n_idx = float(spec.refractive_index) if spec.refractive_index is not None else preset["n"]
    if not math.isfinite(n_idx) or n_idx <= 1.0:
        raise ValueError(f"refractive_index must be finite and > 1.0, got {n_idx!r}")

    r_semi = 0.5 * diam
    s1 = _sagitta(r1, r_semi)
    s2 = _sagitta(r2, r_semi)
    t_edge = tc - s1 + s2
    if t_edge <= 0.0:
        raise ValueError(
            f"Lens edge thickness ({t_edge:.3f} mm) must be > 0; increase center_thickness or radii"
        )
    return {
        "diam": diam,
        "r_semi": r_semi,
        "tc": tc,
        "r1": r1,
        "r2": r2,
        "s1": s1,
        "s2": s2,
        "t_edge": t_edge,
        "n": n_idx,
        "density_g_cm3": preset["density_g_cm3"],
        "wl_nm": wl,
        "ca_frac": ca_frac,
        "bezel_wall": bezel_wall,
        "bezel_margin": bezel_margin,
    }


def _spherical_cap_volume(sag_mm: float, semi_diam_mm: float) -> float:
    h = abs(sag_mm)
    return (math.pi * h / 6.0) * (3.0 * semi_diam_mm * semi_diam_mm + h * h)


def analyze_optical_lens(spec: OpticalLensSpec) -> OpticalLensResult:
    """Compute thick-lens ABCD paraxial ray-trace, diffraction & Seidel spherical aberration."""
    d = _resolve_optics(spec)
    n = d["n"]
    tc = d["tc"]
    r1 = d["r1"]
    r2 = d["r2"]

    c1 = 0.0 if r1 is None else -(n - 1.0) / (n * r1)
    c2 = 0.0 if r2 is None else -(1.0 - n) / r2

    m1 = np.array([[1.0, 0.0], [c1, 1.0 / n]], dtype=np.float64)
    mt = np.array([[1.0, tc], [0.0, 1.0]], dtype=np.float64)
    m2 = np.array([[1.0, 0.0], [c2, n]], dtype=np.float64)
    m_sys = m2 @ mt @ m1

    a_val, b_val = float(m_sys[0, 0]), float(m_sys[0, 1])
    c_val, d_val = float(m_sys[1, 0]), float(m_sys[1, 1])
    if abs(c_val) < 1e-12:
        raise ValueError("Lens has near-zero optical power (afocal)")

    efl = -1.0 / c_val
    bfl = -a_val / c_val
    ffl = -d_val / c_val
    ca_mm = d["ca_frac"] * d["diam"]
    f_num = abs(efl) / ca_mm
    na = ca_mm / (2.0 * math.hypot(efl, 0.5 * ca_mm))
    airy_um = 1.22 * (d["wl_nm"] * 1e-3) * f_num

    # Coddington shape factor q and primary spherical aberration (object at infinity, p = -1)
    if r1 is None:
        q_shape = -1.0
    elif r2 is None:
        q_shape = 1.0
    else:
        q_shape = (r2 + r1) / (r2 - r1)
    p_pos = -1.0
    y_marg = 0.5 * ca_mm
    bracket = (
        ((n + 2.0) / (n - 1.0)) * (q_shape * q_shape)
        + 4.0 * (n + 1.0) * p_pos * q_shape
        + (3.0 * n + 2.0) * (n - 1.0) * (p_pos * p_pos)
        + (n ** 3) / (n - 1.0)
    )
    lsa_mm = -(y_marg * y_marg) / (8.0 * efl * n * (n - 1.0)) * bracket
    tsa_um = abs(lsa_mm) * (y_marg / abs(efl)) * 1000.0

    # Exact volume = edge cylinder + signed front cap - signed rear cap
    r_s = d["r_semi"]
    vol_cyl = math.pi * r_s * r_s * d["t_edge"]
    cap1 = _spherical_cap_volume(d["s1"], r_s) * (1.0 if d["s1"] >= 0.0 else -1.0)
    cap2 = _spherical_cap_volume(d["s2"], r_s) * (1.0 if d["s2"] <= 0.0 else -1.0)
    lens_vol = vol_cyl + cap1 + cap2
    lens_mass_g = (lens_vol * 1e-3) * d["density_g_cm3"]

    return OpticalLensResult(
        material=spec.material,
        refractive_index=n,
        wavelength_nm=d["wl_nm"],
        diameter_mm=d["diam"],
        clear_aperture_mm=ca_mm,
        center_thickness_mm=tc,
        edge_thickness_mm=d["t_edge"],
        r1_mm=r1,
        r2_mm=r2,
        abcd_matrix=((a_val, b_val), (c_val, d_val)),
        abcd_determinant=float(a_val * d_val - b_val * c_val),
        efl_mm=efl,
        bfl_mm=bfl,
        ffl_mm=ffl,
        f_number=f_num,
        numerical_aperture=na,
        airy_radius_um=airy_um,
        coddington_shape_q=q_shape,
        seidel_lsa_mm=lsa_mm,
        seidel_tsa_um=tsa_um,
        lens_volume_mm3=lens_vol,
        lens_mass_g=lens_mass_g,
    )


@dataclass(frozen=True)
class OCCOpticalLensResult:
    """Result of lazy OCC B-Rep optical lens + retaining bezel compound."""

    shape: Any
    valid: bool
    solid_count: int
    lens_volume_mm3: float
    bezel_volume_mm3: float
    total_volume_mm3: float
    bbox_mm: tuple[float, float, float, float, float, float]
    optics_result: OpticalLensResult
    step_path: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "valid": self.valid,
            "solid_count": self.solid_count,
            "lens_volume_mm3": self.lens_volume_mm3,
            "bezel_volume_mm3": self.bezel_volume_mm3,
            "total_volume_mm3": self.total_volume_mm3,
            "bbox_mm": list(self.bbox_mm),
            "step_path": self.step_path,
            "optics_result": self.optics_result.to_dict(),
        }


def build_optical_lens_bezel_occ(
    spec: OpticalLensSpec,
    *,
    step_out: str | Path | None = None,
) -> OCCOpticalLensResult:
    """Build revolved optical lens solid + cylindrical retaining bezel ring compound."""
    optics = analyze_optical_lens(spec)
    d = _resolve_optics(spec)

    from OCC.Core.Bnd import Bnd_Box
    from OCC.Core.BRep import BRep_Builder
    from OCC.Core.BRepBndLib import brepbndlib
    from OCC.Core.BRepBuilderAPI import (
        BRepBuilderAPI_MakeEdge,
        BRepBuilderAPI_MakeFace,
        BRepBuilderAPI_MakePolygon,
        BRepBuilderAPI_MakeWire,
    )
    from OCC.Core.BRepCheck import BRepCheck_Analyzer
    from OCC.Core.BRepGProp import brepgprop
    from OCC.Core.BRepPrimAPI import BRepPrimAPI_MakeRevol
    from OCC.Core.GC import GC_MakeArcOfCircle
    from OCC.Core.gp import gp_Ax1, gp_Dir, gp_Pnt
    from OCC.Core.GProp import GProp_GProps
    from OCC.Core.IFSelect import IFSelect_RetDone
    from OCC.Core.STEPControl import STEPControl_AsIs, STEPControl_Writer
    from OCC.Core.TopoDS import TopoDS_Compound

    r_s, tc, s1, s2 = d["r_semi"], d["tc"], d["s1"], d["s2"]
    p_v1 = gp_Pnt(0.0, 0.0, 0.0)
    p_e1 = gp_Pnt(r_s, 0.0, s1)
    p_e2 = gp_Pnt(r_s, 0.0, tc + s2)
    p_v2 = gp_Pnt(0.0, 0.0, tc)

    if d["r1"] is None:
        e_front = BRepBuilderAPI_MakeEdge(p_v1, p_e1).Edge()
    else:
        p_m1 = gp_Pnt(0.5 * r_s, 0.0, _sagitta(d["r1"], 0.5 * r_s))
        e_front = BRepBuilderAPI_MakeEdge(GC_MakeArcOfCircle(p_v1, p_m1, p_e1).Value()).Edge()

    e_rim = BRepBuilderAPI_MakeEdge(p_e1, p_e2).Edge()
    if d["r2"] is None:
        e_rear = BRepBuilderAPI_MakeEdge(p_e2, p_v2).Edge()
    else:
        p_m2 = gp_Pnt(0.5 * r_s, 0.0, tc + _sagitta(d["r2"], 0.5 * r_s))
        e_rear = BRepBuilderAPI_MakeEdge(GC_MakeArcOfCircle(p_e2, p_m2, p_v2).Value()).Edge()
    e_axis = BRepBuilderAPI_MakeEdge(p_v2, p_v1).Edge()

    wire_lens = BRepBuilderAPI_MakeWire(e_front, e_rim, e_rear, e_axis).Wire()
    z_axis = gp_Ax1(gp_Pnt(0.0, 0.0, 0.0), gp_Dir(0.0, 0.0, 1.0))
    lens_solid = BRepPrimAPI_MakeRevol(BRepBuilderAPI_MakeFace(wire_lens).Face(), z_axis).Shape()

    # Retaining bezel ring around lens perimeter
    r_in = r_s + 0.05
    r_out = r_in + d["bezel_wall"]
    z_lo = min(0.0, s1) - d["bezel_margin"]
    z_hi = max(tc, tc + s2) + d["bezel_margin"]
    poly_bezel = BRepBuilderAPI_MakePolygon(
        gp_Pnt(r_in, 0.0, z_lo),
        gp_Pnt(r_out, 0.0, z_lo),
        gp_Pnt(r_out, 0.0, z_hi),
        gp_Pnt(r_in, 0.0, z_hi),
        True,
    )
    bezel_solid = BRepPrimAPI_MakeRevol(BRepBuilderAPI_MakeFace(poly_bezel.Wire()).Face(), z_axis).Shape()

    compound = TopoDS_Compound()
    builder = BRep_Builder()
    builder.MakeCompound(compound)
    builder.Add(compound, lens_solid)
    builder.Add(compound, bezel_solid)

    valid = bool(
        BRepCheck_Analyzer(lens_solid).IsValid()
        and BRepCheck_Analyzer(bezel_solid).IsValid()
        and BRepCheck_Analyzer(compound).IsValid()
    )
    p_l, p_b = GProp_GProps(), GProp_GProps()
    brepgprop.VolumeProperties(lens_solid, p_l)
    brepgprop.VolumeProperties(bezel_solid, p_b)
    v_lens, v_bezel = float(p_l.Mass()), float(p_b.Mass())

    box = Bnd_Box()
    brepbndlib.Add(compound, box)
    bbox = tuple(float(v) for v in box.Get())

    written_step: str | None = None
    if step_out is not None:
        out_path = Path(step_out)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        writer = STEPControl_Writer()
        writer.Transfer(compound, STEPControl_AsIs)
        status = writer.Write(str(out_path))
        if status != IFSelect_RetDone:
            raise RuntimeError(f"STEP export failed with status {status}")
        written_step = str(out_path)

    return OCCOpticalLensResult(
        shape=compound,
        valid=valid,
        solid_count=2,
        lens_volume_mm3=v_lens,
        bezel_volume_mm3=v_bezel,
        total_volume_mm3=v_lens + v_bezel,
        bbox_mm=bbox,
        optics_result=optics,
        step_path=written_step,
    )
