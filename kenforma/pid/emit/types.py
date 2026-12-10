# SPDX-License-Identifier: AGPL-3.0-only
"""Data passed between the emitter and the stages after it. Frozen."""

from __future__ import annotations

from dataclasses import dataclass, field

from kenforma.pid.sheetset import Box

Point = tuple[float, float]


@dataclass(frozen=True)
class EmitStyle:
    """Drawing constants. Units are pt; fonts are the bundled DejaVu Sans."""

    font_family: str = 'DejaVu Sans'
    tag_pt: float = 8.0
    label_pt: float = 8.0
    note_pt: float = 9.0
    title_pt: float = 14.0
    pipe_width: float = 1.2
    signal_width: float = 0.7
    signal_dash: str = '4 3'
    hop_radius: float = 5.0
    junction_radius: float = 2.0
    min_straight: float = 18.0
    grid: float = 6.0


@dataclass
class SourceDrawing:
    """The whole system drawn once, unsplit. Positions feed the partitioner and the overview."""

    svg: str
    width: float
    height: float
    positions: dict[str, Point]  # tag -> symbol centre (pt)
    footprints: dict[str, Box]  # tag -> symbol plus its own labels (pt)
    routes: dict[str, list[Point]]  # connection id -> orthogonal polyline (pt)
    style: EmitStyle = field(default_factory=EmitStyle)
