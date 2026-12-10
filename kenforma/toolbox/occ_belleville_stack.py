"""OCC Conical / Belleville Disc-Spring Stack Builder (Almen-Laszlo / DIN 2092).

Pure-Python DIN 2092 / Almen-Laszlo sizing:
- Nonlinear single-disc load-deflection curve ``F(s)`` and tangent stiffness.
- ``h_0 / t`` curve-regime classification (monotonic, regressive, snap-through).
- Corner stresses (``sigma_OM``, ``sigma_II``, ``sigma_III``) & safety factor.
- ``n_parallel`` x ``n_series`` stack scaling, free height & friction hysteresis.

OCC B-Rep builder (``build_belleville_stack_occ``, lazy OCC imports only):
- Parametric revolved conical disc springs arranged in alternating series /
  parallel packets as a valid ``TopoDS_Compound`` with exact analytical volume
  and bounding-box checks.

Zero OCC, PyQt6, or OpenGL imports at module load.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any

from pint import Quantity

from kenforma.units import mm


def _length_mm(val: Any, name: str, *, allow_zero: bool = False) -> float:
    if not isinstance(val, Quantity):
        raise TypeError(f'{name} must be a Pint length Quantity (e.g. 50 * mm), got {type(val).__name__}.')
    if not val.check('[length]'):
        raise TypeError(f'{name} must have length dimensions, got {val.dimensionality}.')
    mag = float(val.to(mm).magnitude)
    if not math.isfinite(mag) or (mag < 0.0 if allow_zero else mag <= 0.0):
        bound = '>= 0' if allow_zero else '> 0'
        raise ValueError(f'{name} must be finite and {bound}, got {mag!r}.')
    return mag


def _pos(val: Any, name: str, *, allow_zero: bool = False) -> float:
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
class BellevilleStackSpec:
    """DIN 2092 Belleville conical disc-spring geometry and stack arrangement."""

    outer_diameter: Quantity
    inner_diameter: Quantity
    thickness: Quantity
    cone_height: Quantity
    deflection_per_disc: Quantity
    n_parallel: int = 1
    n_series: int = 4
    modulus_mpa: float = 206_000.0
    poissons_ratio: float = 0.30
    yield_strength_mpa: float = 1600.0
    mu_surface: float = 0.04
    mu_edge: float = 0.03


@dataclass(frozen=True)
class BellevilleStackResult:
    """DIN 2092 / Almen-Laszlo nonlinear force, stiffness, stress & stack summary."""

    outer_diameter_mm: float
    inner_diameter_mm: float
    thickness_mm: float
    cone_height_mm: float
    diameter_ratio_delta: float
    h0_over_t: float
    curve_regime: str
    has_negative_stiffness_zone: bool
    can_snap_through: bool
    k1: float
    k2: float
    k3: float
    deflection_per_disc_mm: float
    deflection_ratio_s_over_h0: float
    single_disc_force_n: float
    single_disc_flat_force_n: float
    single_disc_stiffness_n_per_mm: float
    sigma_om_mpa: float
    sigma_ii_mpa: float
    sigma_iii_mpa: float
    max_abs_stress_mpa: float
    stress_safety_factor: float
    n_parallel: int
    n_series: int
    n_total_discs: int
    stack_free_height_mm: float
    stack_total_deflection_mm: float
    stack_nominal_force_n: float
    stack_loading_force_n: float
    stack_unloading_force_n: float
    hysteresis_loss_fraction: float
    stack_stiffness_n_per_mm: float
    passes_din2092: bool

    def to_dict(self) -> dict[str, Any]:
        return {
            'outer_diameter_mm': round(self.outer_diameter_mm, 3),
            'inner_diameter_mm': round(self.inner_diameter_mm, 3),
            'thickness_mm': round(self.thickness_mm, 4), 'cone_height_mm': round(self.cone_height_mm, 4),
            'diameter_ratio_delta': round(self.diameter_ratio_delta, 4),
            'h0_over_t': round(self.h0_over_t, 4), 'curve_regime': self.curve_regime,
            'has_negative_stiffness_zone': self.has_negative_stiffness_zone,
            'can_snap_through': self.can_snap_through,
            'k1': round(self.k1, 5), 'k2': round(self.k2, 5), 'k3': round(self.k3, 5),
            'deflection_per_disc_mm': round(self.deflection_per_disc_mm, 4),
            'deflection_ratio_s_over_h0': round(self.deflection_ratio_s_over_h0, 4),
            'single_disc_force_n': round(self.single_disc_force_n, 2),
            'single_disc_flat_force_n': round(self.single_disc_flat_force_n, 2),
            'single_disc_stiffness_n_per_mm': round(self.single_disc_stiffness_n_per_mm, 2),
            'sigma_om_mpa': round(self.sigma_om_mpa, 2), 'sigma_ii_mpa': round(self.sigma_ii_mpa, 2),
            'sigma_iii_mpa': round(self.sigma_iii_mpa, 2),
            'max_abs_stress_mpa': round(self.max_abs_stress_mpa, 2),
            'stress_safety_factor': round(self.stress_safety_factor, 4),
            'n_parallel': self.n_parallel, 'n_series': self.n_series, 'n_total_discs': self.n_total_discs,
            'stack_free_height_mm': round(self.stack_free_height_mm, 3),
            'stack_total_deflection_mm': round(self.stack_total_deflection_mm, 4),
            'stack_nominal_force_n': round(self.stack_nominal_force_n, 2),
            'stack_loading_force_n': round(self.stack_loading_force_n, 2),
            'stack_unloading_force_n': round(self.stack_unloading_force_n, 2),
            'hysteresis_loss_fraction': round(self.hysteresis_loss_fraction, 4),
            'stack_stiffness_n_per_mm': round(self.stack_stiffness_n_per_mm, 2),
            'passes_din2092': self.passes_din2092,
        }


@dataclass(frozen=True)
class BellevilleOCCResult:
    """OCC B-Rep compound build output for a Belleville disc-spring stack."""

    shape: Any
    disc_shapes: tuple[Any, ...]
    is_valid: bool
    n_discs: int
    volume_mm3: float
    analytical_volume_mm3: float
    volume_rel_error: float
    bbox_min_mm: tuple[float, float, float]
    bbox_max_mm: tuple[float, float, float]
    analysis: BellevilleStackResult

    def to_dict(self) -> dict[str, Any]:
        return {
            'is_valid': self.is_valid, 'n_discs': self.n_discs,
            'volume_mm3': round(self.volume_mm3, 3),
            'analytical_volume_mm3': round(self.analytical_volume_mm3, 3),
            'volume_rel_error': round(self.volume_rel_error, 8),
            'bbox_min_mm': tuple(round(v, 4) for v in self.bbox_min_mm),
            'bbox_max_mm': tuple(round(v, 4) for v in self.bbox_max_mm),
            'analysis': self.analysis.to_dict(),
        }


def analyze_belleville_stack(spec: BellevilleStackSpec) -> BellevilleStackResult:
    """Evaluate DIN 2092 / Almen-Laszlo nonlinear load, stiffness, stress & stack hysteresis."""
    de = _length_mm(spec.outer_diameter, 'outer_diameter')
    di = _length_mm(spec.inner_diameter, 'inner_diameter')
    if de <= di:
        raise ValueError(f'outer_diameter ({de} mm) must exceed inner_diameter ({di} mm).')
    t = _length_mm(spec.thickness, 'thickness')
    h0 = _length_mm(spec.cone_height, 'cone_height')
    s = _length_mm(spec.deflection_per_disc, 'deflection_per_disc', allow_zero=True)
    if s > h0 + 1e-9:
        raise ValueError(f'deflection_per_disc ({s} mm) cannot exceed cone_height ({h0} mm).')
    n_par = _pos_int(spec.n_parallel, 'n_parallel', minimum=1)
    n_ser = _pos_int(spec.n_series, 'n_series', minimum=1)
    e_mpa = _pos(spec.modulus_mpa, 'modulus_mpa')
    nu = _pos(spec.poissons_ratio, 'poissons_ratio')
    if nu >= 0.5:
        raise ValueError(f'poissons_ratio must be < 0.5, got {nu}.')
    sy = _pos(spec.yield_strength_mpa, 'yield_strength_mpa')
    mu_s = _pos(spec.mu_surface, 'mu_surface', allow_zero=True)
    mu_e = _pos(spec.mu_edge, 'mu_edge', allow_zero=True)
    fric_sum = mu_s * (n_par - 1) + mu_e
    if fric_sum >= 0.85:
        raise ValueError(f'Stack friction factor ({fric_sum:.3f}) is unrealistically high (>= 0.85).')

    delta = de / di
    ln_d = math.log(delta)
    k1 = (1.0 / math.pi) * (((delta - 1.0) / delta) ** 2) / ((delta + 1.0) / (delta - 1.0) - 2.0 / ln_d)
    k2 = (6.0 / (math.pi * ln_d)) * ((delta - 1.0) / ln_d - 1.0)
    k3 = (3.0 / (math.pi * ln_d)) * (delta - 1.0)

    ht = h0 / t
    st = s / t
    if ht < math.sqrt(2.0):
        regime = 'monotonic'
    elif ht < 2.0 * math.sqrt(2.0):
        regime = 'regressive'
    else:
        regime = 'snap_through'

    pref = (4.0 * e_mpa / (1.0 - nu ** 2)) * ((t ** 4) / (k1 * (de ** 2)))
    f_disc = pref * st * ((ht - st) * (ht - 0.5 * st) + 1.0)
    f_flat = pref * ht
    k_disc = (pref / t) * ((ht ** 2) - 3.0 * ht * st + 1.5 * (st ** 2) + 1.0)

    spref = (4.0 * e_mpa / (1.0 - nu ** 2)) * ((t ** 2) / (k1 * (de ** 2))) * st
    sigma_om = -spref * (k2 * (ht - 0.5 * st) + k3)
    sigma_ii = spref * (-k2 * (ht - 0.5 * st) + k3)
    sigma_iii = (spref / delta) * ((2.0 * k3 - k2) * (ht - 0.5 * st) + k3)
    max_stress = max(abs(sigma_om), abs(sigma_ii), abs(sigma_iii))
    stress_sf = (sy / max_stress) if max_stress > 0.0 else math.inf

    n_tot = n_par * n_ser
    l0 = n_ser * (h0 + n_par * t)
    s_tot = n_ser * s
    f_nom = n_par * f_disc
    f_load = f_nom / (1.0 - fric_sum)
    f_unload = f_nom / (1.0 + fric_sum)
    hyst = ((f_load - f_unload) / f_load) if f_load > 0.0 else 0.0
    k_stack = (n_par / n_ser) * k_disc

    return BellevilleStackResult(
        outer_diameter_mm=de, inner_diameter_mm=di, thickness_mm=t, cone_height_mm=h0,
        diameter_ratio_delta=delta, h0_over_t=ht, curve_regime=regime,
        has_negative_stiffness_zone=(ht > math.sqrt(2.0)),
        can_snap_through=(ht >= 2.0 * math.sqrt(2.0)),
        k1=k1, k2=k2, k3=k3, deflection_per_disc_mm=s, deflection_ratio_s_over_h0=(s / h0),
        single_disc_force_n=f_disc, single_disc_flat_force_n=f_flat,
        single_disc_stiffness_n_per_mm=k_disc, sigma_om_mpa=sigma_om,
        sigma_ii_mpa=sigma_ii, sigma_iii_mpa=sigma_iii, max_abs_stress_mpa=max_stress,
        stress_safety_factor=stress_sf, n_parallel=n_par, n_series=n_ser, n_total_discs=n_tot,
        stack_free_height_mm=l0, stack_total_deflection_mm=s_tot,
        stack_nominal_force_n=f_nom, stack_loading_force_n=f_load,
        stack_unloading_force_n=f_unload, hysteresis_loss_fraction=hyst,
        stack_stiffness_n_per_mm=k_stack, passes_din2092=(stress_sf >= 1.0),
    )


def build_belleville_stack_occ(spec: BellevilleStackSpec) -> BellevilleOCCResult:
    """Build parametric OCC B-Rep revolved conical disc-spring stack compound."""
    analysis = analyze_belleville_stack(spec)
    re = 0.5 * analysis.outer_diameter_mm
    ri = 0.5 * analysis.inner_diameter_mm
    t = analysis.thickness_mm
    h0 = analysis.cone_height_mm
    n_par = analysis.n_parallel
    n_ser = analysis.n_series

    from OCC.Core.Bnd import Bnd_Box
    from OCC.Core.BRep import BRep_Builder
    from OCC.Core.BRepBndLib import brepbndlib
    from OCC.Core.BRepBuilderAPI import BRepBuilderAPI_MakeFace, BRepBuilderAPI_MakePolygon
    from OCC.Core.BRepCheck import BRepCheck_Analyzer
    from OCC.Core.BRepGProp import brepgprop
    from OCC.Core.BRepPrimAPI import BRepPrimAPI_MakeRevol
    from OCC.Core.gp import gp_Ax1, gp_Dir, gp_Pnt
    from OCC.Core.GProp import GProp_GProps
    from OCC.Core.TopoDS import TopoDS_Compound

    z_axis = gp_Ax1(gp_Pnt(0.0, 0.0, 0.0), gp_Dir(0.0, 0.0, 1.0))
    packet_h = h0 + n_par * t
    discs: list[Any] = []
    compound = TopoDS_Compound()
    builder = BRep_Builder()
    builder.MakeCompound(compound)

    for s_idx in range(n_ser):
        z_base = s_idx * packet_h
        upright = (s_idx % 2) == 0
        for p_idx in range(n_par):
            zp = z_base + p_idx * t
            if upright:
                pts = [(re, 0.0, zp), (re, 0.0, zp + t), (ri, 0.0, zp + h0 + t), (ri, 0.0, zp + h0)]
            else:
                pts = [(ri, 0.0, zp), (re, 0.0, zp + h0), (re, 0.0, zp + h0 + t), (ri, 0.0, zp + t)]
            poly = BRepBuilderAPI_MakePolygon()
            for x_p, y_p, z_p in pts:
                poly.Add(gp_Pnt(x_p, y_p, z_p))
            poly.Close()
            face = BRepBuilderAPI_MakeFace(poly.Wire(), True).Face()
            disc = BRepPrimAPI_MakeRevol(face, z_axis).Shape()
            discs.append(disc)
            builder.Add(compound, disc)

    props = GProp_GProps()
    brepgprop.VolumeProperties(compound, props)
    vol_mm3 = float(props.Mass())
    # Exact Pappus centroid volume: V_disc = pi * (R_e^2 - R_i^2) * t
    analytical_vol = analysis.n_total_discs * math.pi * (re ** 2 - ri ** 2) * t

    bbox = Bnd_Box()
    brepbndlib.AddOptimal(compound, bbox, True, False)
    xmin, ymin, zmin, xmax, ymax, zmax = bbox.Get()

    return BellevilleOCCResult(
        shape=compound, disc_shapes=tuple(discs),
        is_valid=bool(BRepCheck_Analyzer(compound).IsValid()),
        n_discs=len(discs), volume_mm3=vol_mm3, analytical_volume_mm3=analytical_vol,
        volume_rel_error=abs(vol_mm3 - analytical_vol) / analytical_vol,
        bbox_min_mm=(float(xmin), float(ymin), float(zmin)),
        bbox_max_mm=(float(xmax), float(ymax), float(zmax)),
        analysis=analysis,
    )


BELLEVILLE_STACK_PRESETS: dict[str, BellevilleStackSpec] = {
    'din2093_a50_series4': BellevilleStackSpec(
        outer_diameter=50.0 * mm, inner_diameter=25.4 * mm, thickness=3.0 * mm,
        cone_height=1.1 * mm, deflection_per_disc=0.55 * mm, n_parallel=1, n_series=4,
    ),
    'din2093_b50_2p3s': BellevilleStackSpec(
        outer_diameter=50.0 * mm, inner_diameter=25.4 * mm, thickness=2.0 * mm,
        cone_height=1.4 * mm, deflection_per_disc=0.9 * mm, n_parallel=2, n_series=3,
    ),
    'regressive_snap_disc': BellevilleStackSpec(
        outer_diameter=50.0 * mm, inner_diameter=25.4 * mm, thickness=1.0 * mm,
        cone_height=2.9 * mm, deflection_per_disc=1.5 * mm, n_parallel=1, n_series=2,
    ),
}


def get_belleville_stack_preset(name: str) -> BellevilleStackSpec:
    """Return a named DIN 2092/2093 Belleville disc-spring stack preset."""
    if name not in BELLEVILLE_STACK_PRESETS:
        raise KeyError(f'Unknown preset {name!r}; expected one of {sorted(BELLEVILLE_STACK_PRESETS)}.')
    return BELLEVILLE_STACK_PRESETS[name]


__all__ = [
    'BELLEVILLE_STACK_PRESETS', 'BellevilleOCCResult', 'BellevilleStackResult',
    'BellevilleStackSpec', 'analyze_belleville_stack', 'build_belleville_stack_occ',
    'get_belleville_stack_preset',
]
