"""CAM v5: 3+2 Indexed 5-Axis Machining (Trunnion Rotary Solver & G68.2 G-Code).

Pure Python + NumPy — ZERO OCC, PyQt6, or OpenGL imports.
Provides:
1. :class:`RotaryHeadConfig` & :class:`IndexedWorkplaneResult`
2. :func:`solve_3plus2_orientation` — exact trunnion A/C or B/C inverse
   kinematics aligning tool +Z with a target face normal, travel-limit checks,
   and Fanuc/Haas ``G68.2`` ZXZ Euler ``(I, J, K)`` decomposition.
3. :class:`Indexed5AxisOpResult` & :func:`generate_3plus2_facing_gcode` —
   bridges :func:`solve_3plus2_orientation` with
   :func:`kenforma.cam.toolpath.generate_facing_toolpath` to emit deterministic
   ``G68.2`` / ``G53.1`` / ``G69`` 3+2 ISO G-code.
"""

from __future__ import annotations

from dataclasses import dataclass
import math
from typing import Any, Sequence

import numpy as np

from kenforma.cam.toolpath import (
    CuttingParams,
    EndMillTool,
    ToolpathOperation,
    compute_cycle_time_s,
    generate_facing_toolpath,
)

__all__ = [
    'Indexed5AxisOpResult',
    'IndexedWorkplaneResult',
    'RotaryHeadConfig',
    'VALID_KINEMATICS',
    'generate_3plus2_facing_gcode',
    'solve_3plus2_orientation',
]

VALID_KINEMATICS = ('trunnion_AC', 'trunnion_BC')


def _rx(rad: float) -> np.ndarray:
    c, s = math.cos(rad), math.sin(rad)
    return np.array([[1.0, 0.0, 0.0], [0.0, c, -s], [0.0, s, c]], dtype=float)


def _ry(rad: float) -> np.ndarray:
    c, s = math.cos(rad), math.sin(rad)
    return np.array([[c, 0.0, s], [0.0, 1.0, 0.0], [-s, 0.0, c]], dtype=float)


def _rz(rad: float) -> np.ndarray:
    c, s = math.cos(rad), math.sin(rad)
    return np.array([[c, -s, 0.0], [s, c, 0.0], [0.0, 0.0, 1.0]], dtype=float)


def _wrap_deg(deg: float) -> float:
    """Wrap angle to ``(-180.0, 180.0]`` degrees."""
    w = (deg + 180.0) % 360.0 - 180.0
    return 180.0 if w == -180.0 else w


def _rotation_to_zxz_euler_deg(R: np.ndarray) -> tuple[float, float, float]:
    """Decompose ``R = Rz(I) @ Rx(J) @ Rz(K)`` into Fanuc/Haas G68.2 degrees."""
    r22 = float(np.clip(R[2, 2], -1.0, 1.0))
    j_rad = math.acos(r22)
    sin_j = math.sin(j_rad)
    if sin_j > 1e-12:
        i_rad = math.atan2(float(R[0, 2]), -float(R[1, 2]))
        k_rad = math.atan2(float(R[2, 0]), float(R[2, 1]))
    elif r22 > 0.0:
        i_rad = math.atan2(float(R[1, 0]), float(R[0, 0]))
        k_rad = 0.0
    else:
        i_rad = math.atan2(-float(R[1, 0]), float(R[0, 0]))
        k_rad = 0.0
    return (
        _wrap_deg(math.degrees(i_rad)),
        math.degrees(j_rad),
        _wrap_deg(math.degrees(k_rad)),
    )


@dataclass(frozen=True)
class RotaryHeadConfig:
    """5-axis trunnion rotary configuration and axis travel limits (degrees)."""

    kinematics: str = 'trunnion_AC'
    tilt_min_deg: float = -120.0
    tilt_max_deg: float = 120.0
    rotary_min_deg: float = -360.0
    rotary_max_deg: float = 360.0

    def __post_init__(self) -> None:
        if self.kinematics not in VALID_KINEMATICS:
            raise ValueError(
                f'kinematics must be one of {VALID_KINEMATICS}, got {self.kinematics!r}.'
            )
        if not (
            math.isfinite(self.tilt_min_deg)
            and math.isfinite(self.tilt_max_deg)
            and self.tilt_min_deg <= self.tilt_max_deg
        ):
            raise ValueError('tilt_min_deg must be finite and <= tilt_max_deg.')
        if not (
            math.isfinite(self.rotary_min_deg)
            and math.isfinite(self.rotary_max_deg)
            and self.rotary_min_deg <= self.rotary_max_deg
        ):
            raise ValueError('rotary_min_deg must be finite and <= rotary_max_deg.')


@dataclass(frozen=True)
class IndexedWorkplaneResult:
    """Solved 3+2 trunnion orientation and Fanuc/Haas G68.2 Euler angles."""

    kinematics: str
    tilt_axis: str
    tilt_deg: float
    rotary_axis: str
    rotary_deg: float
    rotation_matrix_3x3: np.ndarray
    g68_2_euler_deg: tuple[float, float, float]
    within_limits: bool
    limit_message: str = ''

    def to_dict(self) -> dict[str, Any]:
        return {
            'kinematics': self.kinematics,
            'tilt_axis': self.tilt_axis,
            'tilt_deg': round(self.tilt_deg, 4),
            'rotary_axis': self.rotary_axis,
            'rotary_deg': round(self.rotary_deg, 4),
            'rotation_matrix_3x3': [
                [round(float(v), 8) for v in row]
                for row in self.rotation_matrix_3x3
            ],
            'g68_2_euler_deg': [round(v, 4) for v in self.g68_2_euler_deg],
            'within_limits': self.within_limits,
            'limit_message': self.limit_message,
        }


def solve_3plus2_orientation(
    face_normal: Sequence[float] | np.ndarray,
    config: RotaryHeadConfig | None = None,
) -> IndexedWorkplaneResult:
    """Solve exact trunnion rotary angles aligning machine +Z with ``face_normal``."""
    cfg = config or RotaryHeadConfig()
    vec = np.asarray(face_normal, dtype=float)
    if vec.shape != (3,) or not np.all(np.isfinite(vec)):
        raise ValueError(f'face_normal must be a finite 3-vector, got {face_normal!r}.')
    norm = float(np.linalg.norm(vec))
    if norm < 1e-12:
        raise ValueError('face_normal must be non-zero.')
    nx, ny, nz = (float(c) / norm for c in vec)

    tilt_rad = math.acos(max(-1.0, min(1.0, nz)))
    sin_t = math.sin(tilt_rad)
    if cfg.kinematics == 'trunnion_AC':
        tilt_axis = 'A'
        c_rad = 0.0 if sin_t < 1e-12 else math.atan2(nx, -ny)

        def _build_r(t_r: float, r_r: float) -> np.ndarray:
            return _rz(r_r) @ _rx(t_r)
    else:
        tilt_axis = 'B'
        c_rad = 0.0 if sin_t < 1e-12 else math.atan2(ny, nx)

        def _build_r(t_r: float, r_r: float) -> np.ndarray:
            return _rz(r_r) @ _ry(t_r)

    primary = (math.degrees(tilt_rad), _wrap_deg(math.degrees(c_rad)))
    alternate = (-math.degrees(tilt_rad), _wrap_deg(math.degrees(c_rad) + 180.0))

    def _in_limits(t_deg: float, c_deg: float) -> bool:
        return (
            cfg.tilt_min_deg - 1e-9 <= t_deg <= cfg.tilt_max_deg + 1e-9
            and cfg.rotary_min_deg - 1e-9 <= c_deg <= cfg.rotary_max_deg + 1e-9
        )

    if _in_limits(*primary):
        t_deg, c_deg = primary
        ok = True
        msg = ''
    elif _in_limits(*alternate):
        t_deg, c_deg = alternate
        ok = True
        msg = ''
    else:
        t_deg, c_deg = primary
        ok = False
        msg = (
            f'{tilt_axis}={t_deg:.2f} deg (limit [{cfg.tilt_min_deg}, {cfg.tilt_max_deg}]), '
            f'C={c_deg:.2f} deg (limit [{cfg.rotary_min_deg}, {cfg.rotary_max_deg}])'
        )

    R = _build_r(math.radians(t_deg), math.radians(c_deg))
    euler_deg = _rotation_to_zxz_euler_deg(R)

    return IndexedWorkplaneResult(
        kinematics=cfg.kinematics,
        tilt_axis=tilt_axis,
        tilt_deg=float(t_deg),
        rotary_axis='C',
        rotary_deg=float(c_deg),
        rotation_matrix_3x3=R,
        g68_2_euler_deg=euler_deg,
        within_limits=ok,
        limit_message=msg,
    )


@dataclass(frozen=True)
class Indexed5AxisOpResult:
    """Result of a 3+2 indexed 5-axis facing operation and emitted G-code."""

    workplane: IndexedWorkplaneResult
    operation: ToolpathOperation
    cycle_time_s: float
    move_count: int
    gcode: str

    def to_dict(self) -> dict[str, Any]:
        return {
            'workplane': self.workplane.to_dict(),
            'operation_name': self.operation.name,
            'cycle_time_s': round(self.cycle_time_s, 4),
            'move_count': self.move_count,
            'has_gcode': bool(self.gcode),
        }


def generate_3plus2_facing_gcode(
    face_normal: Sequence[float] | np.ndarray,
    stock_x: Any,
    stock_y: Any,
    top_z: Any,
    target_z: Any,
    tool: EndMillTool,
    params: CuttingParams,
    config: RotaryHeadConfig | None = None,
    work_offset: str = 'G54',
    program_number: int = 5001,
) -> Indexed5AxisOpResult:
    """Solve 3+2 orientation and emit Fanuc/Haas G68.2/G53.1/G69 facing G-code."""
    workplane = solve_3plus2_orientation(face_normal, config=config)
    if not workplane.within_limits:
        raise ValueError(
            f'Target face normal exceeds 5-axis travel limits: {workplane.limit_message}'
        )

    op = generate_facing_toolpath(
        stock_x=stock_x,
        stock_y=stock_y,
        top_z=top_z,
        target_z=target_z,
        tool=tool,
        params=params,
        name='Facing3Plus2',
    )
    cycle_time_s = float(compute_cycle_time_s(op))
    eu_i, eu_j, eu_k = workplane.g68_2_euler_deg
    t_ax, r_ax = workplane.tilt_axis, workplane.rotary_axis

    lines: list[str] = [
        '%',
        f'O{int(program_number):04d} (KENFORMA 3+2 INDEXED 5-AXIS FACING)',
        'G21 G90 G17 G40 G49 G80',
        f'T{tool.tool_number:02d} M06',
        f'S{int(round(params.spindle_rpm))} M03',
        f'{work_offset}',
        f'G68.2 X0.000 Y0.000 Z0.000 I{eu_i:.3f} J{eu_j:.3f} K{eu_k:.3f}',
        'G53.1',
        f'G00 {t_ax}{workplane.tilt_deg:.3f} {r_ax}{workplane.rotary_deg:.3f}',
    ]
    for mv in op.moves:
        g_code = 'G00' if mv.kind in ('rapid', 'retract', 'G00') else 'G01'
        tokens = [g_code]
        if mv.x_mm is not None:
            tokens.append(f'X{mv.x_mm:.3f}')
        if mv.y_mm is not None:
            tokens.append(f'Y{mv.y_mm:.3f}')
        if mv.z_mm is not None:
            tokens.append(f'Z{mv.z_mm:.3f}')
        if mv.feed_mm_min is not None:
            tokens.append(f'F{mv.feed_mm_min:.1f}')
        lines.append(' '.join(tokens))

    lines.extend([
        'G69',
        f'G00 {t_ax}0.000 {r_ax}0.000',
        'M05',
        'M30',
        '%',
    ])

    return Indexed5AxisOpResult(
        workplane=workplane,
        operation=op,
        cycle_time_s=cycle_time_s,
        move_count=len(op.moves),
        gcode='\n'.join(lines) + '\n',
    )
