"""Per-bend allowance/deduction/K-factor/DIN 6935 gauge-table overrides (Sprint 96 Track 1).

Implements SolidWorks/NX-grade bend parameter tables and per-bend overrides:
- Methods: ``k_factor``, ``bend_allowance``, ``bend_deduction``, ``din_6935``
- Standard DIN 6935 compensation value ``v`` for 0-90, 90-165, and 165-180 deg bends
- Built-in gauge table + deterministic CSV/JSON gauge-table loader and serializer

Zero OCC, PyQt6, or OpenGL imports.
"""

from __future__ import annotations

import csv
import io
import json
import math
from dataclasses import dataclass
from typing import Any, Mapping, Sequence

from pint import Quantity

from kenforma.units import mm

_VALID_METHODS = frozenset({'k_factor', 'bend_allowance', 'bend_deduction', 'din_6935'})


def _to_mm(val: Any, name: str) -> float:
    if isinstance(val, Quantity):
        return float(val.to(mm).magnitude)
    raise TypeError(f'{name} must be a length Quantity (e.g. 2.0 * mm), got {type(val).__name__}')


@dataclass(frozen=True)
class GaugeTableEntry:
    """Single gauge-table row defining sheet thickness and default bend rules."""

    gauge_name: str
    material: str
    thickness_mm: float
    default_bend_radius_mm: float
    default_k_factor: float
    min_bend_radius_mm: float


@dataclass(frozen=True)
class BendOverride:
    """Per-bend calculation override (K-factor, explicit BA, explicit BD, or DIN 6935)."""

    bend_id: str
    method: str
    value: float = 0.44
    bend_radius_mm: float | None = None


@dataclass(frozen=True)
class ResolvedBendParameters:
    """Resolved bend allowance, bend deduction, setback, and effective K-factor."""

    bend_id: str
    method_used: str
    thickness_mm: float
    bend_radius_mm: float
    bend_angle_deg: float
    outside_setback_mm: float
    bend_allowance_mm: float
    bend_deduction_mm: float
    effective_k_factor: float


DEFAULT_GAUGE_TABLE: tuple[GaugeTableEntry, ...] = (
    GaugeTableEntry('16ga_CRS', 'steel_crs', 1.519, 2.0, 0.42, 1.5),
    GaugeTableEntry('14ga_CRS', 'steel_crs', 1.897, 2.5, 0.44, 2.0),
    GaugeTableEntry('12ga_CRS', 'steel_crs', 2.657, 3.5, 0.45, 2.7),
    GaugeTableEntry('16ga_SS304', 'stainless_304', 1.588, 2.5, 0.45, 2.0),
    GaugeTableEntry('0.063_AL5052', 'aluminum_5052', 1.600, 2.0, 0.40, 1.6),
    GaugeTableEntry('0.080_AL5052', 'aluminum_5052', 2.032, 2.5, 0.41, 2.0),
)


def compute_din6935_compensation(
    thickness_mm: float,
    bend_radius_mm: float,
    bend_angle_deg: float,
) -> tuple[float, float, float]:
    """Compute DIN 6935 bend deduction (compensation -v), bend allowance, and effective K.

    ``bend_angle_deg`` is the bend angle (0 deg = flat, 90 deg = right angle,
    180 deg = hem). Opening angle ``beta = 180 - bend_angle_deg``.
    """
    if thickness_mm <= 0.0 or bend_radius_mm <= 0.0:
        raise ValueError('thickness_mm and bend_radius_mm must be positive')
    if not (0.0 < bend_angle_deg <= 180.0):
        raise ValueError(f'bend_angle_deg must be in (0, 180], got {bend_angle_deg}')

    ratio = bend_radius_mm / thickness_mm
    k_din = 0.65 + 0.5 * math.log10(ratio) if ratio < 5.0 else 1.0
    k_din = max(0.30, min(1.0, k_din))
    k_eff = 0.5 * k_din

    ang_rad = math.radians(bend_angle_deg)
    ba = ang_rad * (bend_radius_mm + k_eff * thickness_mm)
    if bend_angle_deg < 179.0:
        ossb = (bend_radius_mm + thickness_mm) * math.tan(0.5 * ang_rad)
        bd = 2.0 * ossb - ba
    else:
        bd = 0.0
    return bd, ba, k_eff


def resolve_bend_parameters(
    bend_id: str,
    thickness: Quantity,
    bend_radius: Quantity,
    bend_angle_deg: float,
    *,
    default_k_factor: float = 0.44,
    override: BendOverride | None = None,
) -> ResolvedBendParameters:
    """Resolve bend allowance, bend deduction, and effective K-factor with optional override."""
    t = _to_mm(thickness, 'thickness')
    r_b = _to_mm(bend_radius, 'bend_radius')
    if override is not None and override.bend_radius_mm is not None:
        r_b = float(override.bend_radius_mm)

    if t <= 0.0 or r_b <= 0.0:
        raise ValueError('thickness and bend_radius must be positive')
    if not (1.0 <= bend_angle_deg <= 179.0):
        raise ValueError(f'bend_angle_deg must be in [1, 179], got {bend_angle_deg}')

    method = override.method if override is not None else 'k_factor'
    if method not in _VALID_METHODS:
        raise ValueError(f'method must be one of {sorted(_VALID_METHODS)}, got {method!r}')

    ang_rad = math.radians(bend_angle_deg)
    ossb = (r_b + t) * math.tan(0.5 * ang_rad)

    if method == 'k_factor':
        kf = override.value if override is not None else default_k_factor
        if not (0.05 <= kf <= 0.95):
            raise ValueError(f'k_factor must be in [0.05, 0.95], got {kf}')
        ba = ang_rad * (r_b + kf * t)
        bd = 2.0 * ossb - ba
        k_eff = kf
    elif method == 'bend_allowance':
        ba = float(override.value) if override is not None else 0.0
        if ba <= 0.0:
            raise ValueError('bend_allowance override must be > 0')
        bd = 2.0 * ossb - ba
        k_eff = (ba / ang_rad - r_b) / t
    elif method == 'bend_deduction':
        bd = float(override.value) if override is not None else 0.0
        ba = 2.0 * ossb - bd
        if ba <= 0.0:
            raise ValueError('bend_deduction override yields non-positive bend allowance')
        k_eff = (ba / ang_rad - r_b) / t
    else:  # din_6935
        bd, ba, k_eff = compute_din6935_compensation(t, r_b, bend_angle_deg)

    return ResolvedBendParameters(
        bend_id=bend_id,
        method_used=method,
        thickness_mm=t,
        bend_radius_mm=r_b,
        bend_angle_deg=bend_angle_deg,
        outside_setback_mm=ossb,
        bend_allowance_mm=ba,
        bend_deduction_mm=bd,
        effective_k_factor=k_eff,
    )


def resolve_bend_sequence(
    bends: Sequence[tuple[str, float]],
    thickness: Quantity,
    default_bend_radius: Quantity,
    *,
    default_k_factor: float = 0.44,
    overrides: Mapping[str, BendOverride] | None = None,
) -> tuple[ResolvedBendParameters, ...]:
    """Resolve an ordered sequence of ``(bend_id, bend_angle_deg)`` with per-bend overrides."""
    ov_map = overrides or {}
    return tuple(
        resolve_bend_parameters(
            bend_id=bid,
            thickness=thickness,
            bend_radius=default_bend_radius,
            bend_angle_deg=ang,
            default_k_factor=default_k_factor,
            override=ov_map.get(bid),
        )
        for bid, ang in bends
    )


def dump_gauge_table_csv(entries: Sequence[GaugeTableEntry]) -> str:
    """Serialize gauge table entries to CSV."""
    buf = io.StringIO()
    writer = csv.writer(buf, lineterminator='\n')
    writer.writerow([
        'gauge_name', 'material', 'thickness_mm',
        'default_bend_radius_mm', 'default_k_factor', 'min_bend_radius_mm',
    ])
    for e in entries:
        writer.writerow([
            e.gauge_name, e.material, f'{e.thickness_mm:.4f}',
            f'{e.default_bend_radius_mm:.4f}', f'{e.default_k_factor:.4f}',
            f'{e.min_bend_radius_mm:.4f}',
        ])
    return buf.getvalue()


def load_gauge_table_csv(text: str) -> tuple[GaugeTableEntry, ...]:
    """Parse gauge table entries from CSV text."""
    reader = csv.DictReader(io.StringIO(text))
    out: list[GaugeTableEntry] = []
    for row in reader:
        out.append(
            GaugeTableEntry(
                gauge_name=row['gauge_name'].strip(),
                material=row['material'].strip(),
                thickness_mm=float(row['thickness_mm']),
                default_bend_radius_mm=float(row['default_bend_radius_mm']),
                default_k_factor=float(row['default_k_factor']),
                min_bend_radius_mm=float(row['min_bend_radius_mm']),
            )
        )
    return tuple(out)


def dump_gauge_table_json(entries: Sequence[GaugeTableEntry]) -> str:
    """Serialize gauge table entries to deterministic JSON."""
    data = [
        {
            'gauge_name': e.gauge_name,
            'material': e.material,
            'thickness_mm': e.thickness_mm,
            'default_bend_radius_mm': e.default_bend_radius_mm,
            'default_k_factor': e.default_k_factor,
            'min_bend_radius_mm': e.min_bend_radius_mm,
        }
        for e in entries
    ]
    return json.dumps({'schema': 'kenforma.gauge_table.v1', 'entries': data}, indent=2, sort_keys=True) + '\n'


def load_gauge_table_json(text: str) -> tuple[GaugeTableEntry, ...]:
    """Parse gauge table entries from JSON text."""
    payload = json.loads(text)
    return tuple(
        GaugeTableEntry(
            gauge_name=str(e['gauge_name']),
            material=str(e['material']),
            thickness_mm=float(e['thickness_mm']),
            default_bend_radius_mm=float(e['default_bend_radius_mm']),
            default_k_factor=float(e['default_k_factor']),
            min_bend_radius_mm=float(e['min_bend_radius_mm']),
        )
        for e in payload['entries']
    )
