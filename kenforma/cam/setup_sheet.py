"""Pure-Python multi-operation CNC setup sheet, tool-crib list, and cycle-time/cost rollup.

Deduplicates and sorts the shop-floor tool crib, counts actual tool-number
transitions for ATC tool-change time, computes cutting vs. total cycle time,
rolls up machining + batch-amortized setup cost per part, and renders a
Markdown setup sheet and JSON-serializable report.

Zero OCC, PyQt6, or OpenGL imports at module load.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any, Sequence

VALID_COOLANT_MODES = ('flood', 'mist', 'air', 'off')


def _finite_pos(val: Any, name: str, *, allow_zero: bool = False) -> float:
    fval = float(val)
    if not math.isfinite(fval):
        raise ValueError(f'{name} must be finite, got {val!r}.')
    if allow_zero:
        if fval < 0.0:
            raise ValueError(f'{name} must be >= 0, got {val!r}.')
    else:
        if fval <= 0.0:
            raise ValueError(f'{name} must be > 0, got {val!r}.')
    return fval


@dataclass(frozen=True)
class SetupOperationEntry:
    """One CNC machining operation in a multi-operation setup."""

    op_number: int
    name: str
    tool_number: int
    tool_description: str
    spindle_rpm: float
    feed_rate_mm_min: float
    cycle_time_s: float
    coolant: str = 'flood'
    notes: str = ''

    def __post_init__(self) -> None:
        if int(self.op_number) < 1:
            raise ValueError(f'op_number must be >= 1, got {self.op_number!r}.')
        if not str(self.name).strip():
            raise ValueError('name must be a non-empty string.')
        if int(self.tool_number) < 1:
            raise ValueError(f'tool_number must be >= 1, got {self.tool_number!r}.')
        if not str(self.tool_description).strip():
            raise ValueError('tool_description must be a non-empty string.')
        _finite_pos(self.spindle_rpm, 'spindle_rpm')
        _finite_pos(self.feed_rate_mm_min, 'feed_rate_mm_min')
        _finite_pos(self.cycle_time_s, 'cycle_time_s', allow_zero=True)
        cool = str(self.coolant).strip().lower()
        if cool not in VALID_COOLANT_MODES:
            raise ValueError(f'coolant must be one of {VALID_COOLANT_MODES}, got {self.coolant!r}.')
        object.__setattr__(self, 'op_number', int(self.op_number))
        object.__setattr__(self, 'tool_number', int(self.tool_number))
        object.__setattr__(self, 'coolant', cool)

    def to_dict(self) -> dict[str, Any]:
        return {
            'op_number': self.op_number,
            'name': self.name,
            'tool_number': self.tool_number,
            'tool_description': self.tool_description,
            'spindle_rpm': round(float(self.spindle_rpm), 2),
            'feed_rate_mm_min': round(float(self.feed_rate_mm_min), 2),
            'cycle_time_s': round(float(self.cycle_time_s), 4),
            'coolant': self.coolant,
            'notes': self.notes,
        }


@dataclass(frozen=True)
class SetupSheetSpec:
    """Part, stock, work-offset, and machine-rate metadata for a CNC setup."""

    part_number: str
    revision: str
    stock_dims_mm: tuple[float, float, float]
    material: str
    work_offset: str = 'G54'
    machine_rate_usd_per_hr: float = 95.0
    tool_change_time_s: float = 8.0
    setup_time_min: float = 30.0

    def __post_init__(self) -> None:
        if not str(self.part_number).strip():
            raise ValueError('part_number must be a non-empty string.')
        if not str(self.revision).strip():
            raise ValueError('revision must be a non-empty string.')
        if not str(self.material).strip():
            raise ValueError('material must be a non-empty string.')
        if not str(self.work_offset).strip():
            raise ValueError('work_offset must be a non-empty string.')
        dims = tuple(_finite_pos(v, 'stock_dims_mm') for v in self.stock_dims_mm)
        if len(dims) != 3:
            raise ValueError('stock_dims_mm must contain exactly 3 positive dimensions (X, Y, Z).')
        object.__setattr__(self, 'stock_dims_mm', dims)
        _finite_pos(self.machine_rate_usd_per_hr, 'machine_rate_usd_per_hr')
        _finite_pos(self.tool_change_time_s, 'tool_change_time_s', allow_zero=True)
        _finite_pos(self.setup_time_min, 'setup_time_min', allow_zero=True)

    def to_dict(self) -> dict[str, Any]:
        return {
            'part_number': self.part_number,
            'revision': self.revision,
            'stock_dims_mm': [round(d, 4) for d in self.stock_dims_mm],
            'material': self.material,
            'work_offset': self.work_offset,
            'machine_rate_usd_per_hr': round(float(self.machine_rate_usd_per_hr), 4),
            'tool_change_time_s': round(float(self.tool_change_time_s), 4),
            'setup_time_min': round(float(self.setup_time_min), 4),
        }


@dataclass(frozen=True)
class ToolCribEntry:
    """Deduplicated tool-crib summary row across all operations in a setup."""

    tool_number: int
    tool_description: str
    op_numbers: tuple[int, ...]
    total_cutting_time_s: float

    def to_dict(self) -> dict[str, Any]:
        return {
            'tool_number': self.tool_number,
            'tool_description': self.tool_description,
            'op_numbers': list(self.op_numbers),
            'total_cutting_time_s': round(self.total_cutting_time_s, 4),
        }


@dataclass(frozen=True)
class SetupSheetReport:
    """Compiled shop-floor CNC setup sheet with cycle-time and cost rollup."""

    spec: SetupSheetSpec
    operations: tuple[SetupOperationEntry, ...]
    tool_list: tuple[ToolCribEntry, ...]
    tool_change_count: int
    cutting_time_s: float
    total_cycle_time_s: float
    machine_cost_per_part_usd: float
    amortized_setup_cost_usd: float
    batch_qty: int
    total_cost_per_part_usd: float

    def to_dict(self) -> dict[str, Any]:
        return {
            'spec': self.spec.to_dict(),
            'batch_qty': self.batch_qty,
            'operations': [op.to_dict() for op in self.operations],
            'tool_list': [t.to_dict() for t in self.tool_list],
            'tool_change_count': self.tool_change_count,
            'cutting_time_s': round(self.cutting_time_s, 4),
            'total_cycle_time_s': round(self.total_cycle_time_s, 4),
            'machine_cost_per_part_usd': round(self.machine_cost_per_part_usd, 4),
            'amortized_setup_cost_usd': round(self.amortized_setup_cost_usd, 4),
            'total_cost_per_part_usd': round(self.total_cost_per_part_usd, 4),
        }

    def to_markdown(self) -> str:
        sx, sy, sz = self.spec.stock_dims_mm
        lines = [
            f'# CNC Setup Sheet — {self.spec.part_number} Rev {self.spec.revision}',
            '',
            f'- **Material:** {self.spec.material}',
            f'- **Stock (mm):** {sx:.2f} x {sy:.2f} x {sz:.2f}',
            f'- **Work Offset:** {self.spec.work_offset}',
            f'- **Batch Qty:** {self.batch_qty}',
            '',
            '## Tool Crib List',
            '',
            '| Tool | Description | Ops | Cutting Time (s) |',
            '|---|---|---|---:|',
        ]
        for t in self.tool_list:
            ops_str = ', '.join(f'OP{n}' for n in t.op_numbers)
            lines.append(f'| T{t.tool_number:02d} | {t.tool_description} | {ops_str} | {t.total_cutting_time_s:.1f} |')

        lines.extend([
            '',
            '## Operations Sequence',
            '',
            '| Op | Name | Tool | RPM | Feed (mm/min) | Cycle (s) | Coolant | Notes |',
            '|---:|---|---|---:|---:|---:|---|---|',
        ])
        for op in self.operations:
            lines.append(
                f'| {op.op_number} | {op.name} | T{op.tool_number:02d} | '
                f'{op.spindle_rpm:.0f} | {op.feed_rate_mm_min:.0f} | '
                f'{op.cycle_time_s:.1f} | {op.coolant} | {op.notes} |'
            )

        lines.extend([
            '',
            '## Cycle-Time & Cost Rollup',
            '',
            f'- **Cutting Time:** {self.cutting_time_s:.2f} s',
            f'- **Tool Changes:** {self.tool_change_count} ({self.tool_change_count * self.spec.tool_change_time_s:.2f} s)',
            f'- **Total Cycle Time:** {self.total_cycle_time_s:.2f} s ({self.total_cycle_time_s / 60.0:.2f} min)',
            f'- **Machine Cost / Part:** ${self.machine_cost_per_part_usd:.2f}',
            f'- **Amortized Setup Cost / Part:** ${self.amortized_setup_cost_usd:.2f}',
            f'- **Total Cost / Part:** ${self.total_cost_per_part_usd:.2f}',
        ])
        return '\n'.join(lines)


def _op_sort_key(op: SetupOperationEntry) -> int:
    return op.op_number


def compile_setup_sheet(
    spec: SetupSheetSpec,
    operations: Sequence[SetupOperationEntry],
    batch_qty: int = 50,
) -> SetupSheetReport:
    """Compile a deterministic CNC setup sheet, tool list, and cost rollup."""
    if not isinstance(spec, SetupSheetSpec):
        raise TypeError(f'spec must be SetupSheetSpec, got {type(spec).__name__}.')
    if not operations:
        raise ValueError('operations must be a non-empty sequence.')
    qty = int(batch_qty)
    if qty < 1:
        raise ValueError(f'batch_qty must be >= 1, got {batch_qty!r}.')

    ops = tuple(sorted(operations, key=_op_sort_key))
    seen_ops: set[int] = set()
    for op in ops:
        if not isinstance(op, SetupOperationEntry):
            raise TypeError(f'operations entries must be SetupOperationEntry, got {type(op).__name__}.')
        if op.op_number in seen_ops:
            raise ValueError(f'Duplicate op_number {op.op_number}.')
        seen_ops.add(op.op_number)

    tool_buckets: dict[int, tuple[str, list[int], float]] = {}
    for op in ops:
        if op.tool_number not in tool_buckets:
            tool_buckets[op.tool_number] = (op.tool_description, [op.op_number], float(op.cycle_time_s))
        else:
            desc, op_nums, ctime = tool_buckets[op.tool_number]
            op_nums.append(op.op_number)
            tool_buckets[op.tool_number] = (desc, op_nums, ctime + float(op.cycle_time_s))

    tool_list = tuple(
        ToolCribEntry(
            tool_number=tnum,
            tool_description=tool_buckets[tnum][0],
            op_numbers=tuple(tool_buckets[tnum][1]),
            total_cutting_time_s=tool_buckets[tnum][2],
        )
        for tnum in sorted(tool_buckets)
    )

    tool_change_count = sum(1 for prev, curr in zip(ops, ops[1:]) if prev.tool_number != curr.tool_number)
    cutting_time_s = sum(float(op.cycle_time_s) for op in ops)
    total_cycle_time_s = cutting_time_s + tool_change_count * float(spec.tool_change_time_s)
    machine_cost_per_part_usd = (total_cycle_time_s / 3600.0) * float(spec.machine_rate_usd_per_hr)
    amortized_setup_cost_usd = ((float(spec.setup_time_min) / 60.0) * float(spec.machine_rate_usd_per_hr)) / qty
    total_cost_per_part_usd = machine_cost_per_part_usd + amortized_setup_cost_usd

    return SetupSheetReport(
        spec=spec,
        operations=ops,
        tool_list=tool_list,
        tool_change_count=tool_change_count,
        cutting_time_s=cutting_time_s,
        total_cycle_time_s=total_cycle_time_s,
        machine_cost_per_part_usd=machine_cost_per_part_usd,
        amortized_setup_cost_usd=amortized_setup_cost_usd,
        batch_qty=qty,
        total_cost_per_part_usd=total_cost_per_part_usd,
    )
