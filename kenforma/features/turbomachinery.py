"""Native parametric 3D turbomachinery primitives for ``kenforma.part.Part``.

Exports :class:`TurbomachineryMixin` providing:
- ``Part.axial_blade_row(...)`` — twisted axial rotor blisk / shrouded stator row
  with optional diametral split phased between vanes.
- ``Part.centrifugal_impeller(...)`` — 3D backswept centrifugal impeller with
  optional splitter blades, integral shroud cover, backface, and central bore.

Zero eager OCC, PyQt6, or OpenGL imports at module load.
"""

from __future__ import annotations

import math
from typing import Any, Optional, Sequence

_CAMBER_FAMILIES = frozenset(('circular_arc', 'parabolic', 'bezier'))
_THICKNESS_FAMILIES = frozenset(('naca4', 'dca', 'custom'))
_STACKING_MODES = frozenset(('cg', 'le', 'te'))
_HUB_KINDS = frozenset(('blisk', 'stator_rings', 'blades_only'))


def _require_length_mm(
    val: Any, name: str, *, positive: bool = False, non_negative: bool = False,
) -> float:
    """Validate a Pint length Quantity and return its value in millimetres."""
    if not hasattr(val, 'to') or not hasattr(val, 'magnitude'):
        raise TypeError(
            f"{name} requires a length Quantity (e.g. 10.0 * mm), got {type(val).__name__}"
        )
    try:
        mm_val = float(val.to('mm').magnitude)
    except Exception as exc:
        raise TypeError(f"{name} must be a length Quantity, got {val!r}") from exc
    if not math.isfinite(mm_val):
        raise ValueError(f"{name} must be finite, got {mm_val}")
    if positive and mm_val <= 0.0:
        raise ValueError(f"{name} must be strictly positive, got {mm_val} mm")
    if non_negative and mm_val < 0.0:
        raise ValueError(f"{name} must be non-negative, got {mm_val} mm")
    return mm_val


def _require_angle_deg(val: Any, name: str) -> float:
    """Validate a Pint angle Quantity and return its value in degrees."""
    if not hasattr(val, 'to') or not hasattr(val, 'magnitude'):
        raise TypeError(
            f"{name} requires an angle Quantity (e.g. 30.0 * degree), got {type(val).__name__}"
        )
    try:
        deg_val = float(val.to('degree').magnitude)
    except Exception as exc:
        raise TypeError(f"{name} must be an angle Quantity, got {val!r}") from exc
    if not math.isfinite(deg_val):
        raise ValueError(f"{name} must be finite, got {deg_val}")
    return deg_val


def _require_profile_mm(
    pts: Sequence[tuple[Any, Any]], name: str,
) -> tuple[tuple[float, float], ...]:
    """Validate a sequence of ``(z_qty, r_qty)`` meridional control points."""
    out: list[tuple[float, float]] = []
    for i, pair in enumerate(pts):
        if len(pair) != 2:
            raise ValueError(f"{name}[{i}] must be a (z, r) pair")
        out.append((
            _require_length_mm(pair[0], f"{name}[{i}].z"),
            _require_length_mm(pair[1], f"{name}[{i}].r", positive=True),
        ))
    if len(out) < 2:
        raise ValueError(f"{name} requires at least 2 meridional points")
    return tuple(out)


def _normalize_axial_stations(
    stations: Optional[Sequence[dict[str, Any]]], axial_chord_mm: float,
) -> tuple[dict[str, float], ...]:
    """Validate and normalize spanwise blade stations into mm/deg dicts."""
    if stations is None:
        return (
            {
                's': 0.0, 'beta1_deg': 28.0, 'beta2_deg': -10.0,
                'stagger_deg': 9.0, 'camber_deg': 38.0,
                'chord_mm': axial_chord_mm / math.cos(math.radians(9.0)),
                'thickness_mm': 0.11 * axial_chord_mm, 'lean_mm': 0.0, 'sweep_mm': 0.0,
            },
            {
                's': 0.5, 'beta1_deg': 40.0, 'beta2_deg': 8.0,
                'stagger_deg': 24.0, 'camber_deg': 32.0,
                'chord_mm': axial_chord_mm / math.cos(math.radians(24.0)),
                'thickness_mm': 0.085 * axial_chord_mm, 'lean_mm': 0.0, 'sweep_mm': 0.0,
            },
            {
                's': 1.0, 'beta1_deg': 50.0, 'beta2_deg': 24.0,
                'stagger_deg': 37.0, 'camber_deg': 26.0,
                'chord_mm': axial_chord_mm / math.cos(math.radians(37.0)),
                'thickness_mm': 0.065 * axial_chord_mm, 'lean_mm': 0.0, 'sweep_mm': 0.0,
            },
        )
    if len(stations) < 2:
        raise ValueError("stations requires at least 2 spanwise stations")
    parsed: list[dict[str, float]] = []
    for i, st in enumerate(stations):
        if not isinstance(st, dict):
            raise TypeError(f"stations[{i}] must be a dict")
        if 's' not in st:
            raise ValueError(f"stations[{i}] missing span fraction 's'")
        s = float(st['s'])
        if not (0.0 <= s <= 1.0):
            raise ValueError(f"stations[{i}]['s'] must be in [0, 1], got {s}")
        if 'beta1' in st and 'beta2' in st:
            b1 = _require_angle_deg(st['beta1'], f"stations[{i}]['beta1']")
            b2 = _require_angle_deg(st['beta2'], f"stations[{i}]['beta2']")
            stagger, camber = 0.5 * (b1 + b2), b1 - b2
        elif 'stagger' in st:
            stagger = _require_angle_deg(st['stagger'], f"stations[{i}]['stagger']")
            camber = (
                _require_angle_deg(st['camber'], f"stations[{i}]['camber']")
                if 'camber' in st else 20.0
            )
            b1, b2 = stagger + 0.5 * camber, stagger - 0.5 * camber
        else:
            raise ValueError(f"stations[{i}] must provide ('beta1', 'beta2') or 'stagger'")
        cos_st = max(abs(math.cos(math.radians(stagger))), 0.25)
        chord_mm = (
            _require_length_mm(st['chord'], f"stations[{i}]['chord']", positive=True)
            if 'chord' in st else (axial_chord_mm / cos_st)
        )
        if 'thickness' in st:
            t_mm = _require_length_mm(st['thickness'], f"stations[{i}]['thickness']", positive=True)
        else:
            t_ratio = float(st.get('thickness_ratio', 0.08))
            if not (0.01 <= t_ratio <= 0.4):
                raise ValueError(f"stations[{i}]['thickness_ratio'] out of range: {t_ratio}")
            t_mm = t_ratio * chord_mm
        parsed.append({
            's': s, 'beta1_deg': b1, 'beta2_deg': b2,
            'stagger_deg': stagger, 'camber_deg': camber,
            'chord_mm': chord_mm, 'thickness_mm': t_mm,
            'lean_mm': _require_length_mm(st['lean'], f"stations[{i}]['lean']") if 'lean' in st else 0.0,
            'sweep_mm': _require_length_mm(st['sweep'], f"stations[{i}]['sweep']") if 'sweep' in st else 0.0,
        })
    parsed.sort(key=lambda row: row['s'])
    if parsed[0]['s'] > 1e-6 or parsed[-1]['s'] < 1.0 - 1e-6:
        raise ValueError("stations must span from s=0.0 to s=1.0")
    return tuple(parsed)


class TurbomachineryMixin:
    """Mixin adding ``axial_blade_row`` and ``centrifugal_impeller`` to ``Part``."""

    def axial_blade_row(
        self, *, blade_count: int, hub_radius: Any, tip_radius: Any, axial_chord: Any,
        z_start: Any = None, tip_clearance: Any = None,
        hub_profile: Optional[Sequence[tuple[Any, Any]]] = None,
        shroud_profile: Optional[Sequence[tuple[Any, Any]]] = None,
        stations: Optional[Sequence[dict[str, Any]]] = None,
        camber_family: str = 'circular_arc', thickness_family: str = 'naca4',
        stacking: str = 'cg', hub_kind: str = 'blisk', hub_bore_radius: Any = None,
        shroud_thickness: Any = None, hub_extension: Any = None,
        root_fillet: Any = None, split_stator: bool = False, name: Optional[str] = None,
    ):
        """Register a parametric 3D axial turbomachinery blade row feature."""
        from kenforma.part import FeatureNode, FeatureStatus

        if not isinstance(blade_count, int) or isinstance(blade_count, bool) or blade_count < 1:
            raise ValueError(f"blade_count must be an integer >= 1, got {blade_count!r}")
        r_hub = _require_length_mm(hub_radius, 'hub_radius', positive=True)
        r_tip = _require_length_mm(tip_radius, 'tip_radius', positive=True)
        if r_tip <= r_hub:
            raise ValueError(f"tip_radius ({r_tip} mm) must exceed hub_radius ({r_hub} mm)")
        chord_z = _require_length_mm(axial_chord, 'axial_chord', positive=True)
        z0 = 0.0 if z_start is None else _require_length_mm(z_start, 'z_start')
        t_clear = 0.0 if tip_clearance is None else _require_length_mm(
            tip_clearance, 'tip_clearance', non_negative=True,
        )
        if t_clear >= 0.5 * (r_tip - r_hub):
            raise ValueError("tip_clearance must be smaller than half the blade span")
        if camber_family not in _CAMBER_FAMILIES:
            raise ValueError(f"camber_family must be one of {sorted(_CAMBER_FAMILIES)}")
        if thickness_family not in _THICKNESS_FAMILIES:
            raise ValueError(f"thickness_family must be one of {sorted(_THICKNESS_FAMILIES)}")
        if stacking not in _STACKING_MODES:
            raise ValueError(f"stacking must be one of {sorted(_STACKING_MODES)}")
        if hub_kind not in _HUB_KINDS:
            raise ValueError(f"hub_kind must be one of {sorted(_HUB_KINDS)}")

        bore_mm = 0.0 if hub_bore_radius is None else _require_length_mm(
            hub_bore_radius, 'hub_bore_radius', non_negative=True,
        )
        if bore_mm >= r_hub:
            raise ValueError("hub_bore_radius must be strictly smaller than hub_radius")
        shroud_t = 0.0 if shroud_thickness is None else _require_length_mm(
            shroud_thickness, 'shroud_thickness', non_negative=True,
        )
        if hub_kind == 'stator_rings' and shroud_t <= 0.0:
            shroud_t = max(2.0, 0.08 * (r_tip - r_hub))
        ext_mm = max(1.5, 0.12 * chord_z) if hub_extension is None else _require_length_mm(
            hub_extension, 'hub_extension', non_negative=True,
        )
        fillet_mm = 0.0 if root_fillet is None else _require_length_mm(
            root_fillet, 'root_fillet', non_negative=True,
        )

        hub_prof_mm = (
            _require_profile_mm(hub_profile, 'hub_profile')
            if hub_profile is not None
            else ((z0 - ext_mm, r_hub), (z0 + chord_z + ext_mm, r_hub))
        )
        shroud_prof_mm = (
            _require_profile_mm(shroud_profile, 'shroud_profile')
            if shroud_profile is not None
            else ((z0 - ext_mm, r_tip), (z0 + chord_z + ext_mm, r_tip))
        )
        norm_stations = _normalize_axial_stations(stations, chord_z)
        r_outer_m = (max(r for _, r in shroud_prof_mm) + shroud_t) * 1e-3
        z_lo_m = min(z for z, _ in hub_prof_mm) * 1e-3
        z_hi_m = max(z for z, _ in hub_prof_mm) * 1e-3

        feat_name = str(name) if name else self._next_auto_name('AxialBladeRow')
        node = FeatureNode(
            name=feat_name,
            kind='axial_blade_row',
            params={
                'blade_count': int(blade_count), 'hub_radius_mm': r_hub,
                'tip_radius_mm': r_tip, 'axial_chord_mm': chord_z,
                'z_start_mm': z0, 'tip_clearance_mm': t_clear,
                'hub_profile_mm': hub_prof_mm, 'shroud_profile_mm': shroud_prof_mm,
                'stations': norm_stations, 'camber_family': camber_family,
                'thickness_family': thickness_family, 'stacking': stacking,
                'hub_kind': hub_kind, 'hub_bore_radius_mm': bore_mm,
                'shroud_thickness_mm': shroud_t, 'hub_extension_mm': ext_mm,
                'root_fillet_mm': fillet_mm, 'split_stator': bool(split_stator),
                'split_angle_deg': 180.0 / float(blade_count),
                'bbox_si': ((-r_outer_m, -r_outer_m, z_lo_m), (r_outer_m, r_outer_m, z_hi_m)),
            },
            status=FeatureStatus.COMPUTED,
        )
        return self._register_feature(node)

    def centrifugal_impeller(
        self, *, main_blade_count: int, hub_inlet_radius: Any, shroud_inlet_radius: Any,
        exit_radius: Any, exit_width: Any, axial_length: Any,
        inlet_blade_angle: Any = None, exit_blade_angle: Any = None,
        wrap_angle: Any = None, blade_thickness: Any = None, blade_thickness_tip: Any = None,
        splitter_count: int = 0, splitter_start: float = 0.35,
        splitter_pitch_offset: float = 0.5, shrouded: bool = False,
        shroud_thickness: Any = None, backface_thickness: Any = None,
        bore_radius: Any = None, root_fillet: Any = None,
        hub_curve: Optional[Sequence[tuple[Any, Any]]] = None,
        shroud_curve: Optional[Sequence[tuple[Any, Any]]] = None,
        name: Optional[str] = None,
    ):
        """Register a parametric 3D backswept centrifugal impeller feature."""
        from kenforma.part import FeatureNode, FeatureStatus

        if (not isinstance(main_blade_count, int)
                or isinstance(main_blade_count, bool) or main_blade_count < 1):
            raise ValueError(f"main_blade_count must be an integer >= 1, got {main_blade_count!r}")
        if (not isinstance(splitter_count, int) or isinstance(splitter_count, bool)
                or splitter_count not in (0, main_blade_count)):
            raise ValueError(
                f"splitter_count must be 0 or main_blade_count ({main_blade_count}), "
                f"got {splitter_count!r}"
            )
        r1h = _require_length_mm(hub_inlet_radius, 'hub_inlet_radius', positive=True)
        r1s = _require_length_mm(shroud_inlet_radius, 'shroud_inlet_radius', positive=True)
        r2 = _require_length_mm(exit_radius, 'exit_radius', positive=True)
        b2 = _require_length_mm(exit_width, 'exit_width', positive=True)
        length = _require_length_mm(axial_length, 'axial_length', positive=True)
        if r1s <= r1h:
            raise ValueError("shroud_inlet_radius must exceed hub_inlet_radius")
        if r2 <= r1s:
            raise ValueError("exit_radius must exceed shroud_inlet_radius")
        if b2 >= length:
            raise ValueError("exit_width must be smaller than axial_length")

        b1_deg = 35.0 if inlet_blade_angle is None else _require_angle_deg(
            inlet_blade_angle, 'inlet_blade_angle',
        )
        b2_deg = -30.0 if exit_blade_angle is None else _require_angle_deg(
            exit_blade_angle, 'exit_blade_angle',
        )
        wrap_deg = None if wrap_angle is None else _require_angle_deg(wrap_angle, 'wrap_angle')
        t_hub = max(0.8, 0.03 * r2) if blade_thickness is None else _require_length_mm(
            blade_thickness, 'blade_thickness', positive=True,
        )
        t_tip = t_hub if blade_thickness_tip is None else _require_length_mm(
            blade_thickness_tip, 'blade_thickness_tip', positive=True,
        )
        if not (0.05 <= float(splitter_start) <= 0.85):
            raise ValueError("splitter_start must be in [0.05, 0.85]")
        if not (0.15 <= float(splitter_pitch_offset) <= 0.85):
            raise ValueError("splitter_pitch_offset must be in [0.15, 0.85]")

        shroud_t = (
            (max(1.5, 0.05 * r2) if shrouded else 0.0) if shroud_thickness is None
            else _require_length_mm(shroud_thickness, 'shroud_thickness', non_negative=True)
        )
        back_t = max(2.0, 0.08 * r2) if backface_thickness is None else _require_length_mm(
            backface_thickness, 'backface_thickness', positive=True,
        )
        bore_mm = 0.0 if bore_radius is None else _require_length_mm(
            bore_radius, 'bore_radius', non_negative=True,
        )
        if bore_mm >= r1h:
            raise ValueError("bore_radius must be strictly smaller than hub_inlet_radius")
        fillet_mm = 0.0 if root_fillet is None else _require_length_mm(
            root_fillet, 'root_fillet', non_negative=True,
        )

        hub_ctrl = (
            _require_profile_mm(hub_curve, 'hub_curve') if hub_curve is not None
            else ((0.0, r1h), (0.55 * length, r1h), (length, 0.55 * r1h + 0.45 * r2), (length, r2))
        )
        z_sh = length - b2
        shroud_ctrl = (
            _require_profile_mm(shroud_curve, 'shroud_curve') if shroud_curve is not None
            else ((0.0, r1s), (0.45 * z_sh, r1s), (z_sh, 0.5 * r1s + 0.5 * r2), (z_sh, r2))
        )

        r_outer_m, z_hi_m = r2 * 1e-3, (length + back_t) * 1e-3
        feat_name = str(name) if name else self._next_auto_name('CentrifugalImpeller')
        node = FeatureNode(
            name=feat_name,
            kind='centrifugal_impeller',
            params={
                'main_blade_count': int(main_blade_count), 'hub_inlet_radius_mm': r1h,
                'shroud_inlet_radius_mm': r1s, 'exit_radius_mm': r2,
                'exit_width_mm': b2, 'axial_length_mm': length,
                'inlet_blade_angle_deg': b1_deg, 'exit_blade_angle_deg': b2_deg,
                'wrap_angle_deg': wrap_deg, 'blade_thickness_mm': t_hub,
                'blade_thickness_tip_mm': t_tip, 'splitter_count': int(splitter_count),
                'splitter_start': float(splitter_start),
                'splitter_pitch_offset': float(splitter_pitch_offset),
                'shrouded': bool(shrouded), 'shroud_thickness_mm': shroud_t,
                'backface_thickness_mm': back_t, 'bore_radius_mm': bore_mm,
                'root_fillet_mm': fillet_mm, 'hub_curve_mm': hub_ctrl,
                'shroud_curve_mm': shroud_ctrl,
                'bbox_si': ((-r_outer_m, -r_outer_m, 0.0), (r_outer_m, r_outer_m, z_hi_m)),
            },
            status=FeatureStatus.COMPUTED,
        )
        return self._register_feature(node)


__all__ = ['TurbomachineryMixin']
