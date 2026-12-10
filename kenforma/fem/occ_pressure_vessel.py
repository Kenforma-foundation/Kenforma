"""OCC pressure vessel dome/nozzle assembly builder (ASME Sec. VIII Div. 1).

Pure-Python ASME BPVC Section VIII Division 1 sizing:
- UG-27 cylindrical shell minimum required thickness and MAWP.
- UG-32 hemispherical and 2:1 ellipsoidal head minimum thickness and MAWP.
- UG-37 radial nozzle area-replacement reinforcement check (``A_avail >= A_req``).

OCC B-Rep builder (``build_pressure_vessel_occ``, lazy OCC imports only):
- Parametric hollow cylindrical shell + hemispherical end domes + radial nozzle
  pipe with through-bore (``BRepCheck_Analyzer`` validity, volume & bbox checks).

Zero OCC, PyQt6, or OpenGL imports at module load.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any

from pint import Quantity

from kenforma.units import mm

VALID_HEAD_TYPES = ('hemispherical', 'ellipsoidal_2_1')


def _length_mm(val: Any, name: str, *, allow_zero: bool = False) -> float:
    if not isinstance(val, Quantity):
        raise TypeError(f'{name} must be a Pint length Quantity (e.g. 400 * mm), got {type(val).__name__}.')
    if not val.check('[length]'):
        raise TypeError(f'{name} must have length dimensions, got {val.dimensionality}.')
    mag = float(val.to(mm).magnitude)
    if not math.isfinite(mag):
        raise ValueError(f'{name} must be finite, got {mag!r}.')
    if allow_zero:
        if mag < 0.0:
            raise ValueError(f'{name} must be >= 0, got {mag}.')
    elif mag <= 0.0:
        raise ValueError(f'{name} must be > 0, got {mag}.')
    return mag


def _pos_float(val: Any, name: str) -> float:
    fval = float(val)
    if not math.isfinite(fval) or fval <= 0.0:
        raise ValueError(f'{name} must be finite and > 0, got {val!r}.')
    return fval


@dataclass(frozen=True)
class ASMEVesselResult:
    """ASME Section VIII Div. 1 shell, head, and UG-37 nozzle reinforcement summary."""

    head_type: str
    design_pressure_mpa: float
    shell_req_thickness_mm: float
    head_req_thickness_mm: float
    mawp_shell_mpa: float
    mawp_head_mpa: float
    mawp_vessel_mpa: float
    nozzle_req_thickness_mm: float
    nozzle_area_req_mm2: float
    nozzle_area_avail_mm2: float
    nozzle_reinforcement_ratio: float
    nozzle_reinforced: bool
    passes_asme: bool

    def to_dict(self) -> dict[str, Any]:
        return {
            'head_type': self.head_type,
            'design_pressure_mpa': round(self.design_pressure_mpa, 4),
            'shell_req_thickness_mm': round(self.shell_req_thickness_mm, 4),
            'head_req_thickness_mm': round(self.head_req_thickness_mm, 4),
            'mawp_shell_mpa': round(self.mawp_shell_mpa, 4),
            'mawp_head_mpa': round(self.mawp_head_mpa, 4),
            'mawp_vessel_mpa': round(self.mawp_vessel_mpa, 4),
            'nozzle_req_thickness_mm': round(self.nozzle_req_thickness_mm, 4),
            'nozzle_area_req_mm2': round(self.nozzle_area_req_mm2, 4),
            'nozzle_area_avail_mm2': round(self.nozzle_area_avail_mm2, 4),
            'nozzle_reinforcement_ratio': round(self.nozzle_reinforcement_ratio, 4),
            'nozzle_reinforced': self.nozzle_reinforced,
            'passes_asme': self.passes_asme,
        }


@dataclass(frozen=True)
class OCCPressureVesselResult:
    """OCC B-Rep hollow pressure vessel solid coupled with ASME Sec. VIII sizing."""

    shape: Any
    valid: bool
    solid_volume_mm3: float
    internal_volume_liters: float
    bbox_mm: tuple[float, float, float, float, float, float]
    asme_result: ASMEVesselResult

    def to_dict(self) -> dict[str, Any]:
        return {
            'valid': self.valid,
            'solid_volume_mm3': round(self.solid_volume_mm3, 4),
            'internal_volume_liters': round(self.internal_volume_liters, 4),
            'bbox_mm': [round(v, 4) for v in self.bbox_mm],
            'asme_result': self.asme_result.to_dict(),
        }


def size_asme_pressure_vessel(
    shell_id: Any,
    shell_thickness: Any,
    head_thickness: Any,
    nozzle_id: Any,
    nozzle_thickness: Any,
    nozzle_projection: Any,
    design_pressure_mpa: float,
    *,
    allowable_stress_mpa: float = 138.0,
    weld_efficiency: float = 1.0,
    head_type: str = 'hemispherical',
    corrosion_allowance: Any = 0.0 * mm,
) -> ASMEVesselResult:
    """Size an ASME Sec. VIII Div. 1 pressure vessel shell, head, and radial nozzle."""
    sid_mm = _length_mm(shell_id, 'shell_id')
    ts_nom = _length_mm(shell_thickness, 'shell_thickness')
    th_nom = _length_mm(head_thickness, 'head_thickness')
    nid_mm = _length_mm(nozzle_id, 'nozzle_id')
    tn_nom = _length_mm(nozzle_thickness, 'nozzle_thickness')
    nproj_mm = _length_mm(nozzle_projection, 'nozzle_projection')
    ca_mm = _length_mm(corrosion_allowance, 'corrosion_allowance', allow_zero=True)
    if nid_mm >= 0.8 * sid_mm:
        raise ValueError('nozzle_id must be < 0.8 * shell_id.')

    ht = str(head_type).strip().lower()
    if ht not in VALID_HEAD_TYPES:
        raise ValueError(f'head_type must be one of {VALID_HEAD_TYPES}, got {head_type!r}.')

    p_mpa = _pos_float(design_pressure_mpa, 'design_pressure_mpa')
    s_mpa = _pos_float(allowable_stress_mpa, 'allowable_stress_mpa')
    eff = _pos_float(weld_efficiency, 'weld_efficiency')
    if eff > 1.0:
        raise ValueError(f'weld_efficiency must be in (0, 1], got {weld_efficiency!r}.')

    ts = ts_nom - ca_mm
    th = th_nom - ca_mm
    tn = tn_nom - ca_mm
    if ts <= 0.0 or th <= 0.0 or tn <= 0.0:
        raise ValueError('Corroded wall thicknesses must remain > 0.')

    r_corr = 0.5 * sid_mm + ca_mm
    d_corr = 2.0 * r_corr
    se = s_mpa * eff
    if se <= 0.6 * p_mpa:
        raise ValueError('Design pressure exceeds thin-wall UG-27 stress limit (S*E <= 0.6*P).')

    # UG-27 cylindrical shell
    t_shell_req = (p_mpa * r_corr) / (se - 0.6 * p_mpa)
    mawp_shell = (se * ts) / (r_corr + 0.6 * ts)

    # UG-32 formed head
    if ht == 'hemispherical':
        t_head_req = (p_mpa * r_corr) / (2.0 * se - 0.2 * p_mpa)
        mawp_head = (2.0 * se * th) / (r_corr + 0.2 * th)
    else:
        t_head_req = (p_mpa * d_corr) / (2.0 * se - 0.2 * p_mpa)
        mawp_head = (2.0 * se * th) / (d_corr + 0.2 * th)

    mawp_vessel = min(mawp_shell, mawp_head)

    # UG-37 radial nozzle area-replacement reinforcement
    dn_corr = nid_mm + 2.0 * ca_mm
    t_nozzle_req = (p_mpa * 0.5 * dn_corr) / (se - 0.6 * p_mpa)
    a_req = dn_corr * t_shell_req
    a1_shell = max(0.0, dn_corr * (ts - t_shell_req))
    h_limit = min(2.5 * ts, 2.5 * tn, nproj_mm)
    a2_nozzle = 2.0 * h_limit * max(0.0, tn - t_nozzle_req)
    a_avail = a1_shell + a2_nozzle
    reinf_ratio = a_avail / max(a_req, 1e-9)
    nozzle_ok = a_avail >= a_req
    passes = (ts >= t_shell_req) and (th >= t_head_req) and nozzle_ok

    return ASMEVesselResult(
        head_type=ht,
        design_pressure_mpa=p_mpa,
        shell_req_thickness_mm=t_shell_req,
        head_req_thickness_mm=t_head_req,
        mawp_shell_mpa=mawp_shell,
        mawp_head_mpa=mawp_head,
        mawp_vessel_mpa=mawp_vessel,
        nozzle_req_thickness_mm=t_nozzle_req,
        nozzle_area_req_mm2=a_req,
        nozzle_area_avail_mm2=a_avail,
        nozzle_reinforcement_ratio=reinf_ratio,
        nozzle_reinforced=nozzle_ok,
        passes_asme=passes,
    )


def build_pressure_vessel_occ(
    shell_id: Any = 300.0 * mm,
    shell_length: Any = 500.0 * mm,
    shell_thickness: Any = 12.0 * mm,
    nozzle_id: Any = 60.0 * mm,
    nozzle_thickness: Any = 10.0 * mm,
    nozzle_projection: Any = 90.0 * mm,
    design_pressure_mpa: float = 3.5,
    *,
    allowable_stress_mpa: float = 138.0,
    weld_efficiency: float = 1.0,
) -> OCCPressureVesselResult:
    """Build a valid OCC B-Rep hollow cylindrical vessel with hemispherical domes and radial nozzle."""
    sid = _length_mm(shell_id, 'shell_id')
    slen = _length_mm(shell_length, 'shell_length')
    ts = _length_mm(shell_thickness, 'shell_thickness')
    nid = _length_mm(nozzle_id, 'nozzle_id')
    tn = _length_mm(nozzle_thickness, 'nozzle_thickness')
    nproj = _length_mm(nozzle_projection, 'nozzle_projection')
    if nid + 2.0 * tn >= slen - 10.0:
        raise ValueError('shell_length must accommodate nozzle outer diameter with margin.')

    asme = size_asme_pressure_vessel(
        shell_id=shell_id,
        shell_thickness=shell_thickness,
        head_thickness=shell_thickness,
        nozzle_id=nozzle_id,
        nozzle_thickness=nozzle_thickness,
        nozzle_projection=nozzle_projection,
        design_pressure_mpa=design_pressure_mpa,
        allowable_stress_mpa=allowable_stress_mpa,
        weld_efficiency=weld_efficiency,
        head_type='hemispherical',
    )

    r_in = 0.5 * sid
    r_out = r_in + ts
    rn_in = 0.5 * nid
    rn_out = rn_in + tn
    z_mid = 0.5 * slen

    # Lazy OCC imports — never imported at module load time.
    from OCC.Core.Bnd import Bnd_Box
    from OCC.Core.BRepAlgoAPI import BRepAlgoAPI_Cut, BRepAlgoAPI_Fuse
    from OCC.Core.BRepBndLib import brepbndlib
    from OCC.Core.BRepCheck import BRepCheck_Analyzer
    from OCC.Core.BRepGProp import brepgprop
    from OCC.Core.BRepPrimAPI import BRepPrimAPI_MakeCylinder, BRepPrimAPI_MakeSphere
    from OCC.Core.GProp import GProp_GProps
    from OCC.Core.gp import gp_Ax2, gp_Dir, gp_Pnt

    z_ax = gp_Ax2(gp_Pnt(0.0, 0.0, 0.0), gp_Dir(0.0, 0.0, 1.0))
    outer = BRepPrimAPI_MakeCylinder(z_ax, r_out, slen).Shape()
    outer = BRepAlgoAPI_Fuse(outer, BRepPrimAPI_MakeSphere(gp_Pnt(0.0, 0.0, 0.0), r_out).Shape()).Shape()
    outer = BRepAlgoAPI_Fuse(outer, BRepPrimAPI_MakeSphere(gp_Pnt(0.0, 0.0, slen), r_out).Shape()).Shape()

    noz_ax = gp_Ax2(gp_Pnt(0.0, 0.0, z_mid), gp_Dir(1.0, 0.0, 0.0))
    noz_out = BRepPrimAPI_MakeCylinder(noz_ax, rn_out, r_out + nproj).Shape()
    outer = BRepAlgoAPI_Fuse(outer, noz_out).Shape()

    inner = BRepPrimAPI_MakeCylinder(z_ax, r_in, slen).Shape()
    inner = BRepAlgoAPI_Fuse(inner, BRepPrimAPI_MakeSphere(gp_Pnt(0.0, 0.0, 0.0), r_in).Shape()).Shape()
    inner = BRepAlgoAPI_Fuse(inner, BRepPrimAPI_MakeSphere(gp_Pnt(0.0, 0.0, slen), r_in).Shape()).Shape()
    noz_in = BRepPrimAPI_MakeCylinder(noz_ax, rn_in, r_out + nproj + 5.0).Shape()
    inner = BRepAlgoAPI_Fuse(inner, noz_in).Shape()

    vessel = BRepAlgoAPI_Cut(outer, inner).Shape()
    valid = bool(BRepCheck_Analyzer(vessel).IsValid())

    props = GProp_GProps()
    brepgprop.VolumeProperties(vessel, props)
    solid_vol = abs(float(props.Mass()))

    # Internal volume in liters (cylinder + 2 hemispheres)
    v_int_mm3 = math.pi * (r_in ** 2) * slen + (4.0 / 3.0) * math.pi * (r_in ** 3)
    v_int_liters = v_int_mm3 * 1e-6

    box = Bnd_Box()
    brepbndlib.Add(vessel, box)
    xmin, ymin, zmin, xmax, ymax, zmax = box.Get()
    return OCCPressureVesselResult(
        shape=vessel,
        valid=valid,
        solid_volume_mm3=solid_vol,
        internal_volume_liters=v_int_liters,
        bbox_mm=(float(xmin), float(ymin), float(zmin), float(xmax), float(ymax), float(zmax)),
        asme_result=asme,
    )
