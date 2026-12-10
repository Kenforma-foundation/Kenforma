"""Pure-Python + NumPy electrical wire & cable harness routing engine (zero OCC/Qt imports).

Provides:
- :class:`WireGaugeSpec` and standard AWG 24–10 presets (:data:`AWG_PRESETS`).
- :class:`HarnessSegment` and :class:`HarnessWire` with strict Pint length validation.
- :class:`SegmentAudit`, :class:`WireCutItem`, :class:`HarnessAuditResult`, and
  :func:`analyze_harness` — 3D polyline/arc lengths, bundle OD & NEC 40% conduit fill,
  3D bend-angle & minimum bend-radius verification, ampacity & single-conductor
  voltage-drop %, and deterministic Wire Cut-List BOM (``.to_dict()``).
"""

from __future__ import annotations

from dataclasses import dataclass
import math
from typing import Any, Sequence

import numpy as np


def _req_len_mm(val: Any, name: str) -> float:
    if not hasattr(val, 'to'):
        raise TypeError(f'{name} requires a length Quantity (e.g. 10.0 * mm), got {type(val).__name__}.')
    try:
        mag = float(val.to('mm').magnitude)
    except Exception as exc:
        raise TypeError(f'{name} must be a length Quantity: {exc}') from exc
    if not math.isfinite(mag):
        raise ValueError(f'{name} must be finite, got {val!r}')
    return mag


def _req_waypoints_mm(waypoints: Sequence[Any], name: str) -> np.ndarray:
    if not isinstance(waypoints, (list, tuple)) or len(waypoints) < 2:
        raise ValueError(f'{name} must contain at least 2 3D waypoints.')
    pts: list[tuple[float, float, float]] = []
    for idx, pt in enumerate(waypoints):
        if not isinstance(pt, (list, tuple)) or len(pt) != 3:
            raise TypeError(f'{name}[{idx}] must be a 3-tuple of length Quantities, got {pt!r}.')
        pts.append((
            _req_len_mm(pt[0], f'{name}[{idx}][0]'),
            _req_len_mm(pt[1], f'{name}[{idx}][1]'),
            _req_len_mm(pt[2], f'{name}[{idx}][2]'),
        ))
    return np.asarray(pts, dtype=np.float64)


@dataclass(frozen=True)
class WireGaugeSpec:
    """Standard insulated wire gauge electrical & dimensional properties (20 °C Cu)."""

    awg: int
    outer_diameter_mm: float
    ampacity_a: float
    resistance_ohm_per_km: float

    def __post_init__(self) -> None:
        if self.outer_diameter_mm <= 0.0 or not math.isfinite(self.outer_diameter_mm):
            raise ValueError(f'outer_diameter_mm must be > 0, got {self.outer_diameter_mm!r}')
        if self.ampacity_a <= 0.0 or not math.isfinite(self.ampacity_a):
            raise ValueError(f'ampacity_a must be > 0, got {self.ampacity_a!r}')
        if self.resistance_ohm_per_km <= 0.0 or not math.isfinite(self.resistance_ohm_per_km):
            raise ValueError(f'resistance_ohm_per_km must be > 0, got {self.resistance_ohm_per_km!r}')

    @property
    def outer_area_mm2(self) -> float:
        return 0.25 * math.pi * self.outer_diameter_mm ** 2

    @classmethod
    def from_awg(cls, awg: int) -> WireGaugeSpec:
        if awg not in AWG_PRESETS:
            supported = ', '.join(str(k) for k in sorted(AWG_PRESETS))
            raise ValueError(f'Unsupported AWG {awg!r}. Supported presets: {supported}.')
        return AWG_PRESETS[awg]

    def to_dict(self) -> dict[str, Any]:
        return {
            'awg': self.awg,
            'outer_diameter_mm': round(self.outer_diameter_mm, 6),
            'ampacity_a': round(self.ampacity_a, 6),
            'resistance_ohm_per_km': round(self.resistance_ohm_per_km, 6),
        }


# Standard UL/MIL-style PVC/PTFE hookup wire ODs, chassis ampacities, and 20 °C Cu DC resistance
AWG_PRESETS: dict[int, WireGaugeSpec] = {
    24: WireGaugeSpec(24, outer_diameter_mm=1.40, ampacity_a=3.5, resistance_ohm_per_km=84.22),
    22: WireGaugeSpec(22, outer_diameter_mm=1.60, ampacity_a=5.0, resistance_ohm_per_km=52.96),
    20: WireGaugeSpec(20, outer_diameter_mm=1.85, ampacity_a=7.5, resistance_ohm_per_km=33.31),
    18: WireGaugeSpec(18, outer_diameter_mm=2.15, ampacity_a=10.0, resistance_ohm_per_km=20.95),
    16: WireGaugeSpec(16, outer_diameter_mm=2.55, ampacity_a=13.0, resistance_ohm_per_km=13.17),
    14: WireGaugeSpec(14, outer_diameter_mm=3.10, ampacity_a=18.0, resistance_ohm_per_km=8.286),
    12: WireGaugeSpec(12, outer_diameter_mm=3.70, ampacity_a=25.0, resistance_ohm_per_km=5.211),
    10: WireGaugeSpec(10, outer_diameter_mm=4.50, ampacity_a=35.0, resistance_ohm_per_km=3.277),
}


class HarnessSegment:
    """3D harness routing segment with Pint-validated waypoints and optional conduit/bend radius."""

    __slots__ = (
        'segment_id', 'waypoints_mm', 'conduit_inner_diameter_mm',
        'min_bend_radius_factor', 'bend_radius_mm',
    )

    def __init__(
        self,
        segment_id: str,
        waypoints: Sequence[Any],
        conduit_inner_diameter: Any = None,
        min_bend_radius_factor: float = 6.0,
        *,
        bend_radius: Any = None,
    ) -> None:
        if not str(segment_id).strip():
            raise ValueError('HarnessSegment.segment_id must be non-empty.')
        factor = float(min_bend_radius_factor)
        if not math.isfinite(factor) or factor <= 0.0:
            raise ValueError(f'min_bend_radius_factor must be > 0, got {min_bend_radius_factor!r}')

        pts = _req_waypoints_mm(waypoints, f'{segment_id}.waypoints')
        conduit_mm: float | None = None
        if conduit_inner_diameter is not None:
            conduit_mm = _req_len_mm(conduit_inner_diameter, f'{segment_id}.conduit_inner_diameter')
            if conduit_mm <= 0.0:
                raise ValueError(f'{segment_id}.conduit_inner_diameter must be > 0 mm, got {conduit_mm}')

        brad_mm: float | None = None
        if bend_radius is not None:
            brad_mm = _req_len_mm(bend_radius, f'{segment_id}.bend_radius')
            if brad_mm <= 0.0:
                raise ValueError(f'{segment_id}.bend_radius must be > 0 mm, got {brad_mm}')

        self.segment_id: str = str(segment_id)
        self.waypoints_mm: np.ndarray = pts
        self.conduit_inner_diameter_mm: float | None = conduit_mm
        self.min_bend_radius_factor: float = factor
        self.bend_radius_mm: float | None = brad_mm


@dataclass(frozen=True)
class HarnessWire:
    """Single electrical wire routed along an ordered sequence of harness segments."""

    wire_id: str
    gauge: WireGaugeSpec
    segment_ids: tuple[str, ...]
    color: str
    signal_name: str
    current_a: float = 0.0
    slack_pct: float = 5.0

    def __post_init__(self) -> None:
        if not str(self.wire_id).strip():
            raise ValueError('HarnessWire.wire_id must be non-empty.')
        if isinstance(self.gauge, int):
            object.__setattr__(self, 'gauge', WireGaugeSpec.from_awg(self.gauge))
        elif not isinstance(self.gauge, WireGaugeSpec):
            raise TypeError(f'gauge must be WireGaugeSpec or AWG int, got {type(self.gauge).__name__}.')
        sids = tuple(str(s) for s in self.segment_ids)
        if not sids:
            raise ValueError(f'HarnessWire {self.wire_id!r} must reference at least one segment_id.')
        object.__setattr__(self, 'segment_ids', sids)
        if not math.isfinite(self.current_a) or self.current_a < 0.0:
            raise ValueError(f'current_a must be finite and >= 0, got {self.current_a!r}')
        if not math.isfinite(self.slack_pct) or self.slack_pct < 0.0:
            raise ValueError(f'slack_pct must be finite and >= 0, got {self.slack_pct!r}')


@dataclass(frozen=True)
class SegmentAudit:
    """Geometric, conduit-fill, and bend-radius audit for one harness segment."""

    segment_id: str
    wire_ids: tuple[str, ...]
    path_length_mm: float
    max_bend_angle_deg: float
    actual_bend_radius_mm: float | None
    bundle_outer_diameter_mm: float
    required_min_bend_radius_mm: float
    bend_radius_violation: bool
    conduit_inner_diameter_mm: float | None
    conduit_fill_ratio: float | None
    conduit_fill_violation: bool

    def to_dict(self) -> dict[str, Any]:
        return {
            'segment_id': self.segment_id,
            'wire_ids': list(self.wire_ids),
            'path_length_mm': round(self.path_length_mm, 6),
            'max_bend_angle_deg': round(self.max_bend_angle_deg, 6),
            'actual_bend_radius_mm': None if self.actual_bend_radius_mm is None else round(self.actual_bend_radius_mm, 6),
            'bundle_outer_diameter_mm': round(self.bundle_outer_diameter_mm, 6),
            'required_min_bend_radius_mm': round(self.required_min_bend_radius_mm, 6),
            'bend_radius_violation': self.bend_radius_violation,
            'conduit_inner_diameter_mm': None if self.conduit_inner_diameter_mm is None else round(self.conduit_inner_diameter_mm, 6),
            'conduit_fill_ratio': None if self.conduit_fill_ratio is None else round(self.conduit_fill_ratio, 6),
            'conduit_fill_violation': self.conduit_fill_violation,
        }


@dataclass(frozen=True)
class WireCutItem:
    """Deterministic Wire Cut-List BOM line item with electrical verification."""

    wire_id: str
    signal_name: str
    awg: int
    color: str
    segment_ids: tuple[str, ...]
    routed_length_mm: float
    cut_length_mm: float
    current_a: float
    ampacity_a: float
    ampacity_violation: bool
    resistance_ohm: float
    voltage_drop_v: float
    voltage_drop_pct: float
    voltage_drop_violation: bool

    def to_dict(self) -> dict[str, Any]:
        return {
            'wire_id': self.wire_id,
            'signal_name': self.signal_name,
            'awg': self.awg,
            'color': self.color,
            'segment_ids': list(self.segment_ids),
            'routed_length_mm': round(self.routed_length_mm, 6),
            'cut_length_mm': round(self.cut_length_mm, 6),
            'current_a': round(self.current_a, 6),
            'ampacity_a': round(self.ampacity_a, 6),
            'ampacity_violation': self.ampacity_violation,
            'resistance_ohm': round(self.resistance_ohm, 6),
            'voltage_drop_v': round(self.voltage_drop_v, 6),
            'voltage_drop_pct': round(self.voltage_drop_pct, 6),
            'voltage_drop_violation': self.voltage_drop_violation,
        }


@dataclass(frozen=True)
class HarnessAuditResult:
    """Full harness routing, NEC fill, bend-radius, electrical, and cut-list audit."""

    supply_voltage_v: float
    segments: tuple[SegmentAudit, ...]
    cut_list: tuple[WireCutItem, ...]
    total_wire_length_mm: float
    violations: tuple[str, ...]

    @property
    def passed(self) -> bool:
        return len(self.violations) == 0

    def to_dict(self) -> dict[str, Any]:
        return {
            'supply_voltage_v': round(self.supply_voltage_v, 6),
            'passed': self.passed,
            'total_wire_length_mm': round(self.total_wire_length_mm, 6),
            'violations': list(self.violations),
            'segments': [s.to_dict() for s in self.segments],
            'cut_list': [w.to_dict() for w in self.cut_list],
        }


def _segment_geometry(pts: np.ndarray, bend_radius_mm: float | None) -> tuple[float, float, float | None]:
    """Compute exact 3D polyline/arc-filleted length, max bend angle (deg), and effective min bend radius."""
    diffs = np.diff(pts, axis=0)
    leg_lens = np.linalg.norm(diffs, axis=1)
    if np.any(leg_lens <= 1e-12):
        raise ValueError('HarnessSegment contains consecutive duplicate waypoints.')

    raw_len = float(np.sum(leg_lens))
    if len(pts) == 2:
        return raw_len, 0.0, None

    dirs = diffs / leg_lens[:, None]
    max_angle_deg = 0.0
    length_delta = 0.0
    min_eff_radius: float | None = None

    for i in range(len(dirs) - 1):
        dot = float(np.clip(np.dot(dirs[i], dirs[i + 1]), -1.0, 1.0))
        theta = math.acos(dot)
        if theta <= 1e-6:
            continue
        max_angle_deg = max(max_angle_deg, math.degrees(theta))
        if bend_radius_mm is not None:
            half_tan = math.tan(0.5 * theta)
            max_setback = 0.5 * min(float(leg_lens[i]), float(leg_lens[i + 1]))
            eff_r = min(bend_radius_mm, max_setback / half_tan) if half_tan > 1e-12 else bend_radius_mm
            setback = eff_r * half_tan
            length_delta += (eff_r * theta) - (2.0 * setback)
            min_eff_radius = eff_r if min_eff_radius is None else min(min_eff_radius, eff_r)
        else:
            # Unfilleted sharp corner has effective bend radius 0.0 mm
            min_eff_radius = 0.0

    return raw_len + length_delta, max_angle_deg, min_eff_radius


def analyze_harness(
    segments: Sequence[HarnessSegment],
    wires: Sequence[HarnessWire],
    supply_voltage_v: float = 24.0,
    *,
    max_fill_ratio: float = 0.40,
    max_voltage_drop_pct: float = 3.0,
) -> HarnessAuditResult:
    """Audit harness 3D lengths, NEC conduit fill, bend radii, ampacity, voltage drop, and cut-list BOM."""
    if not segments:
        raise ValueError('segments must be non-empty.')
    if not math.isfinite(supply_voltage_v) or supply_voltage_v <= 0.0:
        raise ValueError(f'supply_voltage_v must be finite and > 0, got {supply_voltage_v!r}')

    seg_map: dict[str, HarnessSegment] = {}
    for seg in segments:
        if not isinstance(seg, HarnessSegment):
            raise TypeError(f'Expected HarnessSegment, got {type(seg).__name__}.')
        if seg.segment_id in seg_map:
            raise ValueError(f'Duplicate segment_id {seg.segment_id!r}.')
        seg_map[seg.segment_id] = seg

    seg_wires: dict[str, list[HarnessWire]] = {sid: [] for sid in seg_map}
    seen_wires: set[str] = set()
    for w in wires:
        if not isinstance(w, HarnessWire):
            raise TypeError(f'Expected HarnessWire, got {type(w).__name__}.')
        if w.wire_id in seen_wires:
            raise ValueError(f'Duplicate wire_id {w.wire_id!r}.')
        seen_wires.add(w.wire_id)
        for sid in w.segment_ids:
            if sid not in seg_map:
                raise KeyError(f'Wire {w.wire_id!r} references unknown segment_id {sid!r}.')
            seg_wires[sid].append(w)

    violations: list[str] = []
    seg_audits: list[SegmentAudit] = []
    seg_lengths: dict[str, float] = {}

    for seg in segments:
        wlist = seg_wires[seg.segment_id]
        path_len, max_angle_deg, eff_rad = _segment_geometry(seg.waypoints_mm, seg.bend_radius_mm)
        seg_lengths[seg.segment_id] = path_len

        sum_d2 = sum(w.gauge.outer_diameter_mm ** 2 for w in wlist)
        if len(wlist) == 0:
            bundle_od = 0.0
        elif len(wlist) == 1:
            bundle_od = wlist[0].gauge.outer_diameter_mm
        else:
            # Standard multi-wire circular packing factor ~0.785
            bundle_od = math.sqrt(sum_d2 / 0.785)

        req_bend_r = seg.min_bend_radius_factor * bundle_od
        bend_viol = (max_angle_deg > 1e-6) and (eff_rad is not None) and (eff_rad < req_bend_r - 1e-9)
        if bend_viol:
            violations.append(
                f'Segment {seg.segment_id!r}: bend radius {eff_rad:.2f} mm < required {req_bend_r:.2f} mm '
                f'(max bend {max_angle_deg:.1f} deg, bundle OD {bundle_od:.2f} mm).'
            )

        fill_ratio: float | None = None
        fill_viol = False
        if seg.conduit_inner_diameter_mm is not None:
            fill_ratio = sum_d2 / (seg.conduit_inner_diameter_mm ** 2)
            fill_viol = fill_ratio > max_fill_ratio + 1e-12
            if fill_viol:
                violations.append(
                    f'Segment {seg.segment_id!r}: conduit fill {fill_ratio * 100.0:.1f}% exceeds '
                    f'NEC limit {max_fill_ratio * 100.0:.1f}%.'
                )

        seg_audits.append(
            SegmentAudit(
                segment_id=seg.segment_id,
                wire_ids=tuple(w.wire_id for w in wlist),
                path_length_mm=path_len,
                max_bend_angle_deg=max_angle_deg,
                actual_bend_radius_mm=eff_rad,
                bundle_outer_diameter_mm=bundle_od,
                required_min_bend_radius_mm=req_bend_r,
                bend_radius_violation=bend_viol,
                conduit_inner_diameter_mm=seg.conduit_inner_diameter_mm,
                conduit_fill_ratio=fill_ratio,
                conduit_fill_violation=fill_viol,
            )
        )

    cut_items: list[WireCutItem] = []
    for w in sorted(wires, key=lambda x: x.wire_id):
        routed_mm = sum(seg_lengths[sid] for sid in w.segment_ids)
        cut_mm = routed_mm * (1.0 + w.slack_pct / 100.0)
        res_ohm = (cut_mm / 1_000_000.0) * w.gauge.resistance_ohm_per_km
        vdrop_v = w.current_a * res_ohm
        vdrop_pct = 100.0 * vdrop_v / supply_voltage_v
        amp_viol = w.current_a > w.gauge.ampacity_a + 1e-12
        vdrop_viol = vdrop_pct > max_voltage_drop_pct + 1e-12

        if amp_viol:
            violations.append(
                f'Wire {w.wire_id!r} (AWG {w.gauge.awg}): current {w.current_a:.2f} A exceeds '
                f'ampacity {w.gauge.ampacity_a:.2f} A.'
            )
        if vdrop_viol:
            violations.append(
                f'Wire {w.wire_id!r} (AWG {w.gauge.awg}): voltage drop {vdrop_pct:.2f}% exceeds '
                f'{max_voltage_drop_pct:.1f}% limit.'
            )

        cut_items.append(
            WireCutItem(
                wire_id=w.wire_id,
                signal_name=w.signal_name,
                awg=w.gauge.awg,
                color=w.color,
                segment_ids=w.segment_ids,
                routed_length_mm=routed_mm,
                cut_length_mm=cut_mm,
                current_a=w.current_a,
                ampacity_a=w.gauge.ampacity_a,
                ampacity_violation=amp_viol,
                resistance_ohm=res_ohm,
                voltage_drop_v=vdrop_v,
                voltage_drop_pct=vdrop_pct,
                voltage_drop_violation=vdrop_viol,
            )
        )

    return HarnessAuditResult(
        supply_voltage_v=float(supply_voltage_v),
        segments=tuple(seg_audits),
        cut_list=tuple(cut_items),
        total_wire_length_mm=sum(c.cut_length_mm for c in cut_items),
        violations=tuple(violations),
    )
