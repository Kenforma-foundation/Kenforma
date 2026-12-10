"""
kenforma.cam.drilling_and_post
==============================
Canned drilling cycles (G81/G83/G84), helical ramp bore entry, and
multi-controller post-processors (Fanuc, Haas, GRBL, LinuxCNC).

Pure Python + NumPy — zero OCC, PyQt6, or OpenGL imports.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Optional, Sequence

import pint

from kenforma.cam.toolpath import (
    CuttingParams,
    EndMillTool,
    ToolpathMove,
    ToolpathOperation,
    _require_length_mm,
    _require_pos_float,
    _xy_mm,
)
from kenforma.units import mm

_CYCLE_TO_GCODE = {'standard': 'G81', 'peck': 'G83', 'tap': 'G84'}
_VALID_WORK_OFFSETS = frozenset({'G54', 'G55', 'G56', 'G57', 'G58', 'G59'})


@dataclass(frozen=True)
class DrillTool:
    """Twist drill or tap specification with strict Pint length dimensions."""

    diameter: pint.Quantity
    flute_length: pint.Quantity
    point_angle_deg: float = 118.0
    tool_number: int = 1

    def __post_init__(self) -> None:
        _require_length_mm(self.diameter, 'DrillTool.diameter', allow_zero=False)
        _require_length_mm(self.flute_length, 'DrillTool.flute_length', allow_zero=False)
        ang = float(self.point_angle_deg)
        if not math.isfinite(ang) or ang <= 0.0 or ang >= 180.0:
            raise ValueError(
                f'DrillTool.point_angle_deg must be in (0, 180), got {self.point_angle_deg!r}.'
            )
        if not isinstance(self.tool_number, int) or isinstance(self.tool_number, bool) or self.tool_number < 1:
            raise ValueError(f'DrillTool.tool_number must be >= 1, got {self.tool_number!r}.')

    @property
    def diameter_mm(self) -> float:
        return float(self.diameter.to(mm).magnitude)

    @property
    def radius_mm(self) -> float:
        return 0.5 * self.diameter_mm

    @property
    def tip_compensation_mm(self) -> float:
        return self.radius_mm / math.tan(math.radians(0.5 * float(self.point_angle_deg)))


@dataclass(frozen=True)
class HoleOpSpec:
    """Single hole drilling/pecking/tapping cycle specification."""

    cycle: str
    center_xy: tuple[pint.Quantity, pint.Quantity]
    top_z: pint.Quantity
    bottom_z: pint.Quantity
    retract_z: pint.Quantity
    peck_depth: Optional[pint.Quantity] = None
    thread_pitch: Optional[pint.Quantity] = None

    def __post_init__(self) -> None:
        if self.cycle not in _CYCLE_TO_GCODE:
            raise ValueError(
                f'HoleOpSpec.cycle must be one of {sorted(_CYCLE_TO_GCODE)}, got {self.cycle!r}.'
            )
        _xy_mm(self.center_xy, 'HoleOpSpec.center_xy')
        z_top = _require_length_mm(self.top_z, 'HoleOpSpec.top_z', allow_negative=True)
        z_bot = _require_length_mm(self.bottom_z, 'HoleOpSpec.bottom_z', allow_negative=True)
        z_ret = _require_length_mm(self.retract_z, 'HoleOpSpec.retract_z', allow_negative=True)
        if z_bot >= z_top:
            raise ValueError(f'HoleOpSpec: bottom_z ({z_bot:g}) must be < top_z ({z_top:g}).')
        if z_ret < z_top:
            raise ValueError(f'HoleOpSpec: retract_z ({z_ret:g}) must be >= top_z ({z_top:g}).')
        if self.cycle == 'peck':
            if self.peck_depth is None:
                raise ValueError("HoleOpSpec: peck_depth is required when cycle='peck'.")
            _require_length_mm(self.peck_depth, 'HoleOpSpec.peck_depth', allow_zero=False)
        elif self.peck_depth is not None:
            _require_length_mm(self.peck_depth, 'HoleOpSpec.peck_depth', allow_zero=False)
        if self.cycle == 'tap':
            if self.thread_pitch is None:
                raise ValueError("HoleOpSpec: thread_pitch is required when cycle='tap'.")
            _require_length_mm(self.thread_pitch, 'HoleOpSpec.thread_pitch', allow_zero=False)
        elif self.thread_pitch is not None:
            _require_length_mm(self.thread_pitch, 'HoleOpSpec.thread_pitch', allow_zero=False)

    @property
    def x_mm(self) -> float:
        return float(self.center_xy[0].to(mm).magnitude)

    @property
    def y_mm(self) -> float:
        return float(self.center_xy[1].to(mm).magnitude)

    @property
    def top_z_mm(self) -> float:
        return float(self.top_z.to(mm).magnitude)

    @property
    def bottom_z_mm(self) -> float:
        return float(self.bottom_z.to(mm).magnitude)

    @property
    def retract_z_mm(self) -> float:
        return float(self.retract_z.to(mm).magnitude)

    @property
    def peck_depth_mm(self) -> Optional[float]:
        return None if self.peck_depth is None else float(self.peck_depth.to(mm).magnitude)

    @property
    def thread_pitch_mm(self) -> Optional[float]:
        return None if self.thread_pitch is None else float(self.thread_pitch.to(mm).magnitude)

    @property
    def gcode_cycle(self) -> str:
        return _CYCLE_TO_GCODE[self.cycle]


@dataclass(frozen=True)
class DrillingOperation:
    """Generated drilling/pecking/tapping operation with expanded moves & cycle time."""

    name: str
    drill: DrillTool
    holes: tuple[HoleOpSpec, ...]
    spindle_rpm: float
    feed_rate_mm_min: float
    clearance_z_mm: float
    cycle_time_s: float
    moves: tuple[ToolpathMove, ...]


def _order_nearest_neighbor(holes: list[HoleOpSpec]) -> list[HoleOpSpec]:
    if len(holes) <= 2:
        return list(holes)
    remaining = list(range(1, len(holes)))
    ordered = [holes[0]]
    while remaining:
        last = ordered[-1]
        best_pos = min(
            range(len(remaining)),
            key=lambda k: (
                math.hypot(holes[remaining[k]].x_mm - last.x_mm, holes[remaining[k]].y_mm - last.y_mm),
                remaining[k],
            ),
        )
        ordered.append(holes[remaining.pop(best_pos)])
    return ordered


def _expand_hole_moves(
    h: HoleOpSpec,
    z_clr: float,
    feed_mm_min: float,
) -> list[ToolpathMove]:
    moves = [
        ToolpathMove('rapid', h.x_mm, h.y_mm, z_clr),
        ToolpathMove('rapid', h.x_mm, h.y_mm, h.retract_z_mm),
    ]
    if h.cycle == 'peck' and h.peck_depth_mm is not None:
        curr_z = h.top_z_mm
        q = h.peck_depth_mm
        while curr_z > h.bottom_z_mm + 1e-9:
            nxt_z = max(h.bottom_z_mm, curr_z - q)
            moves.append(ToolpathMove('plunge', h.x_mm, h.y_mm, nxt_z, feed_mm_min))
            moves.append(ToolpathMove('retract', h.x_mm, h.y_mm, h.retract_z_mm))
            curr_z = nxt_z
    elif h.cycle == 'tap':
        moves.append(ToolpathMove('plunge', h.x_mm, h.y_mm, h.bottom_z_mm, feed_mm_min))
        moves.append(ToolpathMove('linear', h.x_mm, h.y_mm, h.retract_z_mm, feed_mm_min))
    else:
        moves.append(ToolpathMove('plunge', h.x_mm, h.y_mm, h.bottom_z_mm, feed_mm_min))
        moves.append(ToolpathMove('retract', h.x_mm, h.y_mm, h.retract_z_mm))
    moves.append(ToolpathMove('retract', h.x_mm, h.y_mm, z_clr))
    return moves


def generate_drilling_toolpath(
    holes: Sequence[HoleOpSpec],
    drill: DrillTool,
    spindle_rpm: float,
    feed_rate_mm_min: float,
    clearance_z: pint.Quantity,
    *,
    optimize_order: bool = False,
    rapid_rate_mm_min: float = 5000.0,
    name: str = 'Drill1',
) -> DrillingOperation:
    """Generate a deterministic drilling/pecking/tapping operation."""
    hole_list = list(holes)
    if not hole_list:
        raise ValueError('generate_drilling_toolpath requires at least one HoleOpSpec.')
    rpm = _require_pos_float(spindle_rpm, 'spindle_rpm')
    feed = _require_pos_float(feed_rate_mm_min, 'feed_rate_mm_min')
    rapid = _require_pos_float(rapid_rate_mm_min, 'rapid_rate_mm_min')
    z_clr = _require_length_mm(clearance_z, 'clearance_z', allow_negative=True)

    for h in hole_list:
        if z_clr < h.retract_z_mm - 1e-9:
            raise ValueError(
                f'clearance_z ({z_clr:g} mm) must be >= hole retract_z ({h.retract_z_mm:g} mm).'
            )
        if h.cycle == 'tap' and h.thread_pitch_mm is not None:
            sync_feed = rpm * h.thread_pitch_mm
            if abs(feed - sync_feed) > 0.01 * sync_feed:
                raise ValueError(
                    f'G84 rigid tapping requires feed_rate_mm_min == rpm * pitch '
                    f'({sync_feed:.2f} mm/min), got {feed:.2f} mm/min.'
                )

    ordered = _order_nearest_neighbor(hole_list) if optimize_order else hole_list
    moves: list[ToolpathMove] = []
    for h in ordered:
        moves.extend(_expand_hole_moves(h, z_clr, feed))

    total_min = 0.0
    for prev, curr in zip(moves, moves[1:]):
        dist = math.dist((prev.x_mm, prev.y_mm, prev.z_mm), (curr.x_mm, curr.y_mm, curr.z_mm))
        if dist <= 1e-12:
            continue
        rate = rapid if curr.kind in ('rapid', 'retract') else (curr.feed_mm_min or feed)
        total_min += dist / rate

    return DrillingOperation(
        name=name,
        drill=drill,
        holes=tuple(ordered),
        spindle_rpm=rpm,
        feed_rate_mm_min=feed,
        clearance_z_mm=z_clr,
        cycle_time_s=total_min * 60.0,
        moves=tuple(moves),
    )


def generate_helical_ramp_entry(
    center_xy: tuple[pint.Quantity, pint.Quantity],
    bore_diameter: pint.Quantity,
    top_z: pint.Quantity,
    target_z: pint.Quantity,
    tool: EndMillTool,
    params: CuttingParams,
    helix_pitch: pint.Quantity,
    *,
    segments_per_turn: int = 36,
    name: str = 'HelicalEntry1',
) -> ToolpathOperation:
    """Generate a smooth multi-turn helical XY+Z ramp down to ``target_z`` + flat cleanup pass."""
    cx, cy = _xy_mm(center_xy, 'center_xy')
    bore_d = _require_length_mm(bore_diameter, 'bore_diameter', allow_zero=False)
    z_top = _require_length_mm(top_z, 'top_z', allow_negative=True)
    z_tgt = _require_length_mm(target_z, 'target_z', allow_negative=True)
    pitch = _require_length_mm(helix_pitch, 'helix_pitch', allow_zero=False)
    if segments_per_turn < 8:
        raise ValueError('segments_per_turn must be >= 8.')

    z_floor = z_tgt + params.stock_to_leave_mm
    z_clr = params.clearance_z_mm
    if z_clr <= z_top:
        raise ValueError('clearance_z must be above top_z.')
    if z_top <= z_floor + 1e-9:
        raise ValueError('top_z must be above effective floor_z.')

    r_helix = 0.5 * (bore_d - tool.diameter_mm) - params.stock_to_leave_mm
    if r_helix <= 1e-6:
        raise ValueError(
            'generate_helical_ramp_entry: bore_diameter must exceed tool.diameter + 2*stock_to_leave.'
        )

    depth = z_top - z_floor
    n_turns = depth / pitch
    n_steps = max(segments_per_turn, int(math.ceil(n_turns * segments_per_turn)))
    total_angle = 2.0 * math.pi * n_turns

    moves: list[ToolpathMove] = [
        ToolpathMove('rapid', cx + r_helix, cy, z_clr),
        ToolpathMove('plunge', cx + r_helix, cy, z_top, params.plunge_rate_mm_min),
    ]
    for i in range(1, n_steps + 1):
        frac = i / n_steps
        theta = total_angle * frac
        x = cx + r_helix * math.cos(theta)
        y = cy + r_helix * math.sin(theta)
        z = z_top - depth * frac
        moves.append(ToolpathMove('linear', x, y, z, params.feed_rate_mm_min))

    # Full 360-degree flat cleanup pass at exact z_floor
    end_theta = total_angle
    for j in range(1, segments_per_turn + 1):
        theta = end_theta + 2.0 * math.pi * (j / segments_per_turn)
        x = cx + r_helix * math.cos(theta)
        y = cy + r_helix * math.sin(theta)
        moves.append(ToolpathMove('linear', x, y, z_floor, params.feed_rate_mm_min))

    moves.append(ToolpathMove('linear', cx, cy, z_floor, params.feed_rate_mm_min))
    moves.append(ToolpathMove('retract', cx, cy, z_clr))
    return ToolpathOperation(name, 'helical_entry', tool, params, tuple(moves), z_tgt, z_floor)


@dataclass(frozen=True)
class PostProcessorProfile:
    """Controller dialect profile for multi-controller ISO G-code emission."""

    name: str
    use_percent_framing: bool
    program_digits: int
    emit_tool_change: bool
    emit_tool_length_comp: bool
    supports_canned_cycles: bool
    end_code: str


POST_PROFILES: dict[str, PostProcessorProfile] = {
    'fanuc': PostProcessorProfile('fanuc', True, 4, True, True, True, 'M30'),
    'haas': PostProcessorProfile('haas', True, 5, True, True, True, 'M30'),
    'grbl': PostProcessorProfile('grbl', False, 0, False, False, False, 'M30'),
    'linuxcnc': PostProcessorProfile('linuxcnc', True, 4, True, True, True, 'M2'),
}


def emit_post_gcode(
    operations: ToolpathOperation | DrillingOperation | Sequence[ToolpathOperation | DrillingOperation],
    *,
    profile: str | PostProcessorProfile = 'fanuc',
    program_number: int = 1001,
    units: str = 'mm',
    work_offset: str = 'G54',
) -> str:
    """Emit controller-specific ISO G-code for Fanuc, Haas, GRBL, or LinuxCNC."""
    if units not in ('mm', 'inch'):
        raise ValueError(f"emit_post_gcode: units must be 'mm' or 'inch', got {units!r}.")
    if work_offset not in _VALID_WORK_OFFSETS:
        raise ValueError(f'emit_post_gcode: unsupported work_offset {work_offset!r}.')
    if isinstance(profile, PostProcessorProfile):
        prof = profile
    elif isinstance(profile, str) and profile.lower() in POST_PROFILES:
        prof = POST_PROFILES[profile.lower()]
    else:
        raise ValueError(
            f'emit_post_gcode: unknown profile {profile!r}; expected one of {sorted(POST_PROFILES)}.'
        )

    ops = (
        [operations]
        if isinstance(operations, (ToolpathOperation, DrillingOperation))
        else list(operations)
    )
    if not ops:
        raise ValueError('emit_post_gcode requires at least one operation.')

    scale = 1.0 if units == 'mm' else (1.0 / 25.4)
    unit_code = 'G21' if units == 'mm' else 'G20'
    lines: list[str] = []
    if prof.use_percent_framing:
        lines.append('%')
    if prof.program_digits > 0:
        prog_str = f'O{int(program_number):0{prof.program_digits}d}'
        lines.append(f'({prog_str})' if prof.name == 'linuxcnc' else prog_str)
    lines.append(f'{unit_code} G90 G17 {work_offset}')

    for op in ops:
        if isinstance(op, DrillingOperation):
            t_num = op.drill.tool_number
            rpm = int(round(op.spindle_rpm))
            lines.append(f'(OP: {op.name} [drilling])')
            if prof.emit_tool_change:
                lines.append(f'T{t_num} M06')
            lines.append(f'M03 S{rpm}')
            if prof.emit_tool_length_comp:
                lines.append(f'G43 H{t_num} Z{op.clearance_z_mm * scale:.4f}')
            if prof.supports_canned_cycles:
                for h in op.holes:
                    x, y = h.x_mm * scale, h.y_mm * scale
                    z, r = h.bottom_z_mm * scale, h.retract_z_mm * scale
                    f_val = op.feed_rate_mm_min * scale
                    if h.cycle == 'peck' and h.peck_depth_mm is not None:
                        q = h.peck_depth_mm * scale
                        lines.append(f'G98 G83 X{x:.4f} Y{y:.4f} Z{z:.4f} R{r:.4f} Q{q:.4f} F{f_val:.2f}')
                    else:
                        lines.append(f'G98 {h.gcode_cycle} X{x:.4f} Y{y:.4f} Z{z:.4f} R{r:.4f} F{f_val:.2f}')
                lines.append('G80')
            else:
                # GRBL expansion: explicit G00 / G01 moves instead of G81/G83/G84
                for mv in op.moves:
                    x, y, z = mv.x_mm * scale, mv.y_mm * scale, mv.z_mm * scale
                    if mv.kind in ('rapid', 'retract'):
                        lines.append(f'G00 X{x:.4f} Y{y:.4f} Z{z:.4f}')
                    else:
                        f_val = (mv.feed_mm_min or op.feed_rate_mm_min) * scale
                        lines.append(f'G01 X{x:.4f} Y{y:.4f} Z{z:.4f} F{f_val:.2f}')
        else:
            t_num = op.tool.tool_number
            rpm = int(round(op.params.spindle_rpm))
            lines.append(f'(OP: {op.name} [{op.kind}])')
            if prof.emit_tool_change:
                lines.append(f'T{t_num} M06')
            lines.append(f'M03 S{rpm}')
            if prof.emit_tool_length_comp:
                lines.append(f'G43 H{t_num} Z{op.params.clearance_z_mm * scale:.4f}')
            for mv in op.moves:
                x, y, z = mv.x_mm * scale, mv.y_mm * scale, mv.z_mm * scale
                if mv.kind in ('rapid', 'retract'):
                    lines.append(f'G00 X{x:.4f} Y{y:.4f} Z{z:.4f}')
                else:
                    f_val = (mv.feed_mm_min or op.params.feed_rate_mm_min) * scale
                    lines.append(f'G01 X{x:.4f} Y{y:.4f} Z{z:.4f} F{f_val:.2f}')

    lines.append('M05')
    lines.append(prof.end_code)
    if prof.use_percent_framing:
        lines.append('%')
    return '\n'.join(lines) + '\n'
