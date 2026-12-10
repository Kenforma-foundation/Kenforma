"""OCC B-Rep Aerospace Space-Frame Multi-Strut Truss Node Builder.

Pure-Python sizing + lazy OCC B-Rep builder for an aerospace space-frame truss
node featuring:
- Central hollow hub with lightening through-bore.
- ``n_struts`` radial angled clevis socket bosses with pin bores.
- Axial strut load, clevis pin shear/bearing safety factors & mass estimate.
- Lazy OCC B-Rep solid/compound builder ``build_truss_node_occ`` with
  ``BRepCheck_Analyzer`` validity, volume, bounding box & optional STEP export.

Zero OCC, PyQt6, or OpenGL imports at module load.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from pint import Quantity

from kenforma.units import mm


def _length_mm(val: Any, name: str) -> float:
    if not isinstance(val, Quantity):
        raise TypeError(f'{name} must be a Pint length Quantity (e.g. 60 * mm), got {type(val).__name__}.')
    if not val.check('[length]'):
        raise TypeError(f'{name} must have length dimensions, got {val.dimensionality}.')
    mag = float(val.to(mm).magnitude)
    if not math.isfinite(mag) or mag <= 0.0:
        raise ValueError(f'{name} must be finite and > 0, got {mag!r}.')
    return mag


def _pos(val: Any, name: str) -> float:
    fval = float(val)
    if not math.isfinite(fval) or fval <= 0.0:
        raise ValueError(f'{name} must be finite and > 0, got {val!r}.')
    return fval


def _pos_int(val: Any, name: str, *, minimum: int = 2, maximum: int = 8) -> int:
    if isinstance(val, bool) or not isinstance(val, int):
        raise TypeError(f'{name} must be an int, got {type(val).__name__}.')
    if not (minimum <= val <= maximum):
        raise ValueError(f'{name} must be in [{minimum}, {maximum}], got {val}.')
    return val


@dataclass(frozen=True)
class TrussNodeSpec:
    """Aerospace space-frame multi-strut truss node specification."""

    hub_outer_diameter: Quantity = 64.0 * mm
    hub_bore_diameter: Quantity = 28.0 * mm
    hub_height: Quantity = 40.0 * mm
    n_struts: int = 4
    socket_length: Quantity = 34.0 * mm
    socket_width: Quantity = 24.0 * mm
    socket_height: Quantity = 28.0 * mm
    pin_hole_diameter: Quantity = 10.0 * mm
    strut_axial_load_kn: float = 18.0
    material_yield_mpa: float = 880.0  # Ti-6Al-4V
    material_density_kg_m3: float = 4430.0


@dataclass(frozen=True)
class TrussNodeAnalysisResult:
    """Structural sizing summary for the multi-strut truss node."""

    hub_od_mm: float
    hub_bore_mm: float
    hub_height_mm: float
    n_struts: int
    pin_hole_diameter_mm: float
    pin_double_shear_stress_mpa: float
    clevis_bearing_stress_mpa: float
    pin_shear_sf: float
    clevis_bearing_sf: float
    estimated_mass_kg: float
    passes_sizing: bool

    def to_dict(self) -> dict[str, Any]:
        return {
            'hub_od_mm': round(self.hub_od_mm, 3), 'hub_bore_mm': round(self.hub_bore_mm, 3),
            'hub_height_mm': round(self.hub_height_mm, 3), 'n_struts': self.n_struts,
            'pin_hole_diameter_mm': round(self.pin_hole_diameter_mm, 3),
            'pin_double_shear_stress_mpa': round(self.pin_double_shear_stress_mpa, 2),
            'clevis_bearing_stress_mpa': round(self.clevis_bearing_stress_mpa, 2),
            'pin_shear_sf': round(self.pin_shear_sf, 3),
            'clevis_bearing_sf': round(self.clevis_bearing_sf, 3),
            'estimated_mass_kg': round(self.estimated_mass_kg, 4),
            'passes_sizing': self.passes_sizing,
        }


@dataclass(frozen=True)
class TrussNodeOCCResult:
    """OCC B-Rep solid build output for aerospace truss node."""

    shape: Any
    is_valid: bool
    volume_mm3: float
    mass_kg: float
    bbox_min_mm: tuple[float, float, float]
    bbox_max_mm: tuple[float, float, float]
    step_path: str | None
    analysis: TrussNodeAnalysisResult

    def to_dict(self) -> dict[str, Any]:
        return {
            'is_valid': self.is_valid, 'volume_mm3': round(self.volume_mm3, 2),
            'mass_kg': round(self.mass_kg, 4),
            'bbox_min_mm': tuple(round(v, 3) for v in self.bbox_min_mm),
            'bbox_max_mm': tuple(round(v, 3) for v in self.bbox_max_mm),
            'step_path': self.step_path, 'analysis': self.analysis.to_dict(),
        }


def analyze_truss_node(spec: TrussNodeSpec) -> TrussNodeAnalysisResult:
    """Evaluate pin shear, clevis bearing & approximate mass for truss node."""
    hod = _length_mm(spec.hub_outer_diameter, 'hub_outer_diameter')
    hbd = _length_mm(spec.hub_bore_diameter, 'hub_bore_diameter')
    if hbd >= hod - 4.0:
        raise ValueError('hub_bore_diameter must be at least 4 mm smaller than hub_outer_diameter.')
    hh = _length_mm(spec.hub_height, 'hub_height')
    n_st = _pos_int(spec.n_struts, 'n_struts', minimum=2, maximum=8)
    sl = _length_mm(spec.socket_length, 'socket_length')
    sw = _length_mm(spec.socket_width, 'socket_width')
    sh = _length_mm(spec.socket_height, 'socket_height')
    if sh > hh:
        raise ValueError('socket_height cannot exceed hub_height.')
    dp = _length_mm(spec.pin_hole_diameter, 'pin_hole_diameter')
    if dp >= min(sw, sl) * 0.7:
        raise ValueError('pin_hole_diameter too large for socket geometry.')
    load_n = _pos(spec.strut_axial_load_kn, 'strut_axial_load_kn') * 1e3
    sy = _pos(spec.material_yield_mpa, 'material_yield_mpa')
    rho = _pos(spec.material_density_kg_m3, 'material_density_kg_m3')

    a_pin = 0.25 * math.pi * (dp ** 2)
    tau_pin = load_n / (2.0 * a_pin)
    sig_brg = load_n / (dp * sh)
    sf_shear = (0.577 * sy) / tau_pin
    sf_brg = (1.5 * sy) / sig_brg

    v_hub = 0.25 * math.pi * (hod ** 2 - hbd ** 2) * hh
    v_socks = n_st * (sl * sw * sh - a_pin * sh)
    mass_kg = (v_hub + v_socks) * 1e-9 * rho

    return TrussNodeAnalysisResult(
        hub_od_mm=hod, hub_bore_mm=hbd, hub_height_mm=hh, n_struts=n_st,
        pin_hole_diameter_mm=dp, pin_double_shear_stress_mpa=tau_pin,
        clevis_bearing_stress_mpa=sig_brg, pin_shear_sf=sf_shear,
        clevis_bearing_sf=sf_brg, estimated_mass_kg=mass_kg,
        passes_sizing=(sf_shear >= 1.5 and sf_brg >= 1.5),
    )


def build_truss_node_occ(
    spec: TrussNodeSpec,
    *,
    step_out: str | Path | None = None,
) -> TrussNodeOCCResult:
    """Build valid OCC B-Rep multi-strut aerospace truss node + optional STEP export."""
    analysis = analyze_truss_node(spec)
    hod, hbd, hh = analysis.hub_od_mm, analysis.hub_bore_mm, analysis.hub_height_mm
    sl = _length_mm(spec.socket_length, 'socket_length')
    sw = _length_mm(spec.socket_width, 'socket_width')
    sh = _length_mm(spec.socket_height, 'socket_height')
    dp = analysis.pin_hole_diameter_mm
    n_st = analysis.n_struts
    r_hub = 0.5 * hod

    from OCC.Core.Bnd import Bnd_Box
    from OCC.Core.BRepAlgoAPI import BRepAlgoAPI_Cut, BRepAlgoAPI_Fuse
    from OCC.Core.BRepBndLib import brepbndlib
    from OCC.Core.BRepBuilderAPI import BRepBuilderAPI_Transform
    from OCC.Core.BRepCheck import BRepCheck_Analyzer
    from OCC.Core.BRepGProp import brepgprop
    from OCC.Core.BRepPrimAPI import BRepPrimAPI_MakeBox, BRepPrimAPI_MakeCylinder
    from OCC.Core.gp import gp_Ax1, gp_Ax2, gp_Dir, gp_Pnt, gp_Trsf
    from OCC.Core.GProp import GProp_GProps
    from OCC.Core.IFSelect import IFSelect_RetDone
    from OCC.Core.STEPControl import STEPControl_AsIs, STEPControl_Writer

    # 1. Central cylindrical hub
    hub = BRepPrimAPI_MakeCylinder(gp_Ax2(gp_Pnt(0.0, 0.0, -0.5 * hh), gp_Dir(0.0, 0.0, 1.0)), r_hub, hh).Shape()

    # 2. Fuse n_struts radial clevis socket bosses & cut pin holes
    node = hub
    z_axis = gp_Ax1(gp_Pnt(0.0, 0.0, 0.0), gp_Dir(0.0, 0.0, 1.0))
    for k in range(n_st):
        ang = 2.0 * math.pi * k / n_st
        trsf = gp_Trsf()
        trsf.SetRotation(z_axis, ang)
        # Overlap slightly into hub for watertight boolean fuse
        raw_box = BRepPrimAPI_MakeBox(
            gp_Pnt(r_hub - 4.0, -0.5 * sw, -0.5 * sh),
            gp_Pnt(r_hub + sl, 0.5 * sw, 0.5 * sh),
        ).Shape()
        sock = BRepBuilderAPI_Transform(raw_box, trsf, True).Shape()
        fuse = BRepAlgoAPI_Fuse(node, sock)
        fuse.Build()
        if not fuse.IsDone():
            raise RuntimeError(f'Boolean fuse failed for strut socket {k}.')
        node = fuse.Shape()

        # Cut vertical clevis pin hole near outer end of socket
        pin_r_pos = r_hub + 0.65 * sl
        px = pin_r_pos * math.cos(ang)
        py = pin_r_pos * math.sin(ang)
        pin_cyl = BRepPrimAPI_MakeCylinder(
            gp_Ax2(gp_Pnt(px, py, -0.5 * sh - 2.0), gp_Dir(0.0, 0.0, 1.0)), 0.5 * dp, sh + 4.0
        ).Shape()
        cut_pin = BRepAlgoAPI_Cut(node, pin_cyl)
        cut_pin.Build()
        if not cut_pin.IsDone():
            raise RuntimeError(f'Pin hole cut failed for strut socket {k}.')
        node = cut_pin.Shape()

    # 3. Cut central lightening bore through hub
    bore = BRepPrimAPI_MakeCylinder(
        gp_Ax2(gp_Pnt(0.0, 0.0, -0.5 * hh - 2.0), gp_Dir(0.0, 0.0, 1.0)), 0.5 * hbd, hh + 4.0
    ).Shape()
    cut_bore = BRepAlgoAPI_Cut(node, bore)
    cut_bore.Build()
    if not cut_bore.IsDone():
        raise RuntimeError('Central lightening bore cut failed.')
    node = cut_bore.Shape()

    props = GProp_GProps()
    brepgprop.VolumeProperties(node, props)
    vol_mm3 = float(props.Mass())
    mass_kg = vol_mm3 * 1e-9 * spec.material_density_kg_m3

    bbox = Bnd_Box()
    brepbndlib.AddOptimal(node, bbox, True, False)
    xmin, ymin, zmin, xmax, ymax, zmax = bbox.Get()

    step_str: str | None = None
    if step_out is not None:
        out_p = Path(step_out)
        out_p.parent.mkdir(parents=True, exist_ok=True)
        writer = STEPControl_Writer()
        writer.Transfer(node, STEPControl_AsIs)
        status = writer.Write(str(out_p))
        if status != IFSelect_RetDone:
            raise RuntimeError(f'STEP export failed for {out_p}.')
        step_str = str(out_p)

    return TrussNodeOCCResult(
        shape=node, is_valid=bool(BRepCheck_Analyzer(node).IsValid()),
        volume_mm3=vol_mm3, mass_kg=mass_kg,
        bbox_min_mm=(float(xmin), float(ymin), float(zmin)),
        bbox_max_mm=(float(xmax), float(ymax), float(zmax)),
        step_path=step_str, analysis=analysis,
    )


__all__ = [
    'TrussNodeAnalysisResult', 'TrussNodeOCCResult', 'TrussNodeSpec',
    'analyze_truss_node', 'build_truss_node_occ',
]
