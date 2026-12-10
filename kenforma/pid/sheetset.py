# SPDX-License-Identifier: Apache-2.0
"""Sheet set for a multi-sheet P&ID drawing set (``source/sheets.yaml``).

Part of the P&ID format. Plain data plus page numbering; no drawing code.
Page coordinates are typographic points, origin top-left, y down (SVG).
Owner: KP-1. Frozen interface: see docs/pid-multisheet-interfaces.md.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Mapping

from kenforma.pid.errors import PidError

PT_PER_IN = 72.0
PAPER_IN = {'ANSI D': (22.0, 34.0)}
SHEET_ROLES = frozenset({'process', 'overview', 'lists'})


@dataclass(frozen=True)
class Box:
    """Axis-aligned page rectangle in pt, y down."""

    x: float
    y: float
    w: float
    h: float

    @property
    def x1(self) -> float:
        return self.x + self.w

    @property
    def y1(self) -> float:
        return self.y + self.h

    def bounds(self) -> tuple[float, float, float, float]:
        return (self.x, self.y, self.x1, self.y1)


@dataclass(frozen=True)
class SheetSpec:
    id: str
    role: str
    size: str = 'D'
    title: str = ''
    emit: bool = True
    scale: float = 1.0

    @classmethod
    def from_dict(cls, raw: Mapping[str, Any]) -> SheetSpec:
        ident = str(raw.get('id') or '').strip()
        role = str(raw.get('role') or '').strip().lower()
        if not ident:
            raise PidError('sheets.yaml: a sheet is missing id')
        if role not in SHEET_ROLES:
            raise PidError(f'sheets.yaml: sheet {ident} role {role!r} is not one of {sorted(SHEET_ROLES)}')
        return cls(
            id=ident,
            role=role,
            size=str(raw.get('size') or 'D'),
            title=str(raw.get('title') or ''),
            emit=bool(raw.get('emit', True)),
            scale=float(raw.get('scale') or 1.0),
        )


@dataclass(frozen=True)
class TitleBlock:
    company: str = 'TBD'
    project: str = 'TBD'
    drawn_by: str = 'TBD'
    checked_by: str = 'TBD'
    approved_by: str = 'TBD'
    date: str = 'TBD'
    revision: str = 'TBD'

    @classmethod
    def from_dict(cls, raw: Mapping[str, Any] | None) -> TitleBlock:
        data = dict(raw or {})
        names = cls.__dataclass_fields__
        return cls(**{key: str(data[key]) for key in names if key in data})


@dataclass(frozen=True)
class PartitionConfig:
    """Partitioner settings (``sheets.yaml`` ``partition:``). Keys mirror the partopt config."""

    weights: Mapping[str, float] = field(default_factory=dict)
    capacity: Mapping[str, Any] = field(default_factory=dict)
    pins: Mapping[str, str] = field(default_factory=dict)
    groups: tuple[Mapping[str, Any], ...] = ()
    seed: int = 12345

    @classmethod
    def from_dict(cls, raw: Mapping[str, Any] | None) -> PartitionConfig:
        data = dict(raw or {})
        return cls(
            weights={str(k): float(v) for k, v in (data.get('weights') or {}).items()},
            capacity=dict(data.get('capacity') or {}),
            pins={str(k): str(v) for k, v in (data.get('pins') or {}).items()},
            groups=tuple(dict(g) for g in (data.get('groups') or [])),
            seed=int(data.get('seed') or 12345),
        )


@dataclass(frozen=True)
class SheetSet:
    paper: str
    paper_in: tuple[float, float]
    orientation: str
    min_pt: float
    overview_min_pt: float
    numbering: str
    title_block: TitleBlock
    sheets: tuple[SheetSpec, ...]
    partition: PartitionConfig

    @property
    def paper_pt(self) -> tuple[float, float]:
        """(width, height) in pt. Landscape ANSI D is (2448.0, 1584.0)."""
        short, long = sorted(self.paper_in)
        if self.orientation == 'portrait':
            return (short * PT_PER_IN, long * PT_PER_IN)
        return (long * PT_PER_IN, short * PT_PER_IN)

    def spec(self, sheet_id: str) -> SheetSpec:
        for sheet in self.sheets:
            if sheet.id == sheet_id:
                return sheet
        raise PidError(f'unknown sheet {sheet_id!r}')

    def ids(self) -> list[str]:
        """Process (detail) sheet ids, in set order."""
        return [s.id for s in self.sheets if s.role == 'process']

    def overview_ids(self) -> list[str]:
        return [s.id for s in self.sheets if s.role == 'overview']

    def all_ids(self) -> list[str]:
        return [s.id for s in self.sheets]

    def count(self) -> int:
        """M in 'SHEET N OF M' (every sheet, overview included)."""
        return len(self.sheets)

    def number(self, sheet_id: str) -> int:
        """N in 'SHEET N OF M': 1-based position in ``sheets`` (the overview is listed last)."""
        return self.all_ids().index(self.spec(sheet_id).id) + 1

    def title(self, sheet_id: str) -> str:
        return self.spec(sheet_id).title

    def label(self, sheet_id: str) -> str:
        return self.numbering.format(n=self.number(sheet_id), m=self.count())

    @classmethod
    def from_dict(cls, raw: Mapping[str, Any]) -> SheetSet:
        data = dict(raw or {})
        paper = str(data.get('paper') or 'ANSI D')
        paper_in = data.get('paper_in') or PAPER_IN.get(paper)
        if not paper_in or len(paper_in) != 2:
            raise PidError(f'sheets.yaml: paper_in is required for paper {paper!r}')
        sheets = tuple(SheetSpec.from_dict(s) for s in (data.get('sheets') or []))
        ids = [s.id for s in sheets]
        if len(set(ids)) != len(ids):
            raise PidError(f'sheets.yaml: duplicate sheet ids in {ids}')
        if not any(s.role == 'process' for s in sheets):
            raise PidError('sheets.yaml: at least one process sheet is required')
        return cls(
            paper=paper,
            paper_in=(float(paper_in[0]), float(paper_in[1])),
            orientation=str(data.get('orientation') or 'landscape'),
            min_pt=float(data.get('min_pt') or 8),
            overview_min_pt=float(data.get('overview_min_pt') or 4),
            numbering=str(data.get('numbering') or 'SHEET {n} OF {m}'),
            title_block=TitleBlock.from_dict(data.get('title_block')),
            sheets=sheets,
            partition=PartitionConfig.from_dict(data.get('partition')),
        )


def load(path: Path) -> SheetSet:
    from kenforma.pid.model import load_yaml

    return SheetSet.from_dict(load_yaml(Path(path)))
