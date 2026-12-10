"""PDM / PLM Engineering Revision & Structured BOM Diff Engine (Sprint 20 Track 3).

Pure Python (zero OCC, PyQt6, or OpenGL imports) providing:
- :class:`BOMNode`: validated indented multi-level assembly BOM node
- :func:`flatten_bom`: multi-level quantity rollup, extended cost/mass,
  make-vs-buy split, where-used parent map, and circular-BOM cycle refusal
- :func:`diff_boms`: ECO impact report detecting ``added``, ``removed``,
  ``qty_changed``, ``rev_changed``, ``cost_changed``, and ``material_changed``
  with exact delta cost (USD), delta mass (kg), JSON ``.to_dict()``, and
  deterministic ``.to_markdown()`` formatting.
"""

from __future__ import annotations

from dataclasses import dataclass
import math
from typing import Any

VALID_MAKE_OR_BUY = ('make', 'buy')
VALID_CHANGE_TYPES = (
    'added',
    'removed',
    'qty_changed',
    'rev_changed',
    'cost_changed',
    'material_changed',
)


@dataclass(frozen=True)
class BOMNode:
    """One node in a multi-level indented engineering Bill of Materials."""

    part_number: str
    revision: str
    name: str
    qty: int = 1
    unit_cost_usd: float = 0.0
    unit_mass_kg: float = 0.0
    material: str = ''
    make_or_buy: str = 'make'
    children: tuple[BOMNode, ...] = ()

    def __post_init__(self) -> None:
        if not isinstance(self.part_number, str) or not self.part_number.strip():
            raise ValueError('BOMNode.part_number must be a non-empty string.')
        if not isinstance(self.revision, str) or not self.revision.strip():
            raise ValueError('BOMNode.revision must be a non-empty string.')
        if isinstance(self.qty, bool) or not isinstance(self.qty, int) or self.qty < 1:
            raise ValueError(f'BOMNode.qty must be a positive integer, got {self.qty!r}.')
        if not math.isfinite(self.unit_cost_usd) or self.unit_cost_usd < 0.0:
            raise ValueError(f'BOMNode.unit_cost_usd must be finite and >= 0, got {self.unit_cost_usd!r}.')
        if not math.isfinite(self.unit_mass_kg) or self.unit_mass_kg < 0.0:
            raise ValueError(f'BOMNode.unit_mass_kg must be finite and >= 0, got {self.unit_mass_kg!r}.')
        mob = str(self.make_or_buy).lower()
        if mob not in VALID_MAKE_OR_BUY:
            raise ValueError(f'BOMNode.make_or_buy must be one of {VALID_MAKE_OR_BUY}, got {self.make_or_buy!r}.')
        object.__setattr__(self, 'make_or_buy', mob)
        if not isinstance(self.children, tuple):
            object.__setattr__(self, 'children', tuple(self.children))


@dataclass(frozen=True)
class FlatBOMItem:
    """Aggregated flat-BOM rollup line item for a unique ``part_number``."""

    part_number: str
    revision: str
    name: str
    total_qty: int
    unit_cost_usd: float
    extended_cost_usd: float
    unit_mass_kg: float
    extended_mass_kg: float
    material: str
    make_or_buy: str
    where_used: tuple[str, ...]

    def to_dict(self) -> dict[str, Any]:
        return {
            'part_number': self.part_number,
            'revision': self.revision,
            'name': self.name,
            'total_qty': self.total_qty,
            'unit_cost_usd': round(self.unit_cost_usd, 4),
            'extended_cost_usd': round(self.extended_cost_usd, 4),
            'unit_mass_kg': round(self.unit_mass_kg, 6),
            'extended_mass_kg': round(self.extended_mass_kg, 6),
            'material': self.material,
            'make_or_buy': self.make_or_buy,
            'where_used': list(self.where_used),
        }


@dataclass(frozen=True)
class FlattenedBOM:
    """Rolled-up multi-level BOM with cost/mass totals, make/buy split, and where-used."""

    root_part_number: str
    root_revision: str
    items: tuple[FlatBOMItem, ...]
    total_cost_usd: float
    total_mass_kg: float
    make_cost_usd: float
    buy_cost_usd: float
    where_used: dict[str, tuple[str, ...]]

    def by_part_number(self) -> dict[str, FlatBOMItem]:
        return {item.part_number: item for item in self.items}

    def to_dict(self) -> dict[str, Any]:
        return {
            'root_part_number': self.root_part_number,
            'root_revision': self.root_revision,
            'n_unique_parts': len(self.items),
            'total_cost_usd': round(self.total_cost_usd, 4),
            'total_mass_kg': round(self.total_mass_kg, 6),
            'make_cost_usd': round(self.make_cost_usd, 4),
            'buy_cost_usd': round(self.buy_cost_usd, 4),
            'where_used': {k: list(v) for k, v in sorted(self.where_used.items())},
            'items': [item.to_dict() for item in self.items],
        }


def flatten_bom(root: BOMNode) -> FlattenedBOM:
    """Flatten a multi-level :class:`BOMNode` tree with cycle detection and cost/mass rollup."""
    if not isinstance(root, BOMNode):
        raise TypeError(f'flatten_bom requires a BOMNode, got {type(root).__name__}.')

    agg_qty: dict[str, int] = {}
    meta: dict[str, BOMNode] = {}
    parents: dict[str, set[str]] = {}

    def _walk(node: BOMNode, mult_qty: int, parent_pn: str | None, stack: tuple[str, ...]) -> None:
        if node.part_number in stack:
            cycle_path = ' -> '.join((*stack, node.part_number))
            raise ValueError(f'Circular BOM cycle detected: {cycle_path}')
        eff_qty = mult_qty * node.qty
        agg_qty[node.part_number] = agg_qty.get(node.part_number, 0) + eff_qty
        meta.setdefault(node.part_number, node)
        parents.setdefault(node.part_number, set())
        if parent_pn is not None:
            parents[node.part_number].add(parent_pn)
        next_stack = (*stack, node.part_number)
        for child in node.children:
            _walk(child, eff_qty, node.part_number, next_stack)

    _walk(root, 1, None, ())

    items: list[FlatBOMItem] = []
    total_cost = 0.0
    total_mass = 0.0
    make_cost = 0.0
    buy_cost = 0.0
    where_used_map: dict[str, tuple[str, ...]] = {}

    for pn in sorted(agg_qty):
        n = meta[pn]
        q = agg_qty[pn]
        ext_cost = q * n.unit_cost_usd
        ext_mass = q * n.unit_mass_kg
        wu = tuple(sorted(parents[pn]))
        where_used_map[pn] = wu
        total_cost += ext_cost
        total_mass += ext_mass
        if n.make_or_buy == 'make':
            make_cost += ext_cost
        else:
            buy_cost += ext_cost
        items.append(
            FlatBOMItem(
                part_number=pn,
                revision=n.revision,
                name=n.name,
                total_qty=q,
                unit_cost_usd=n.unit_cost_usd,
                extended_cost_usd=ext_cost,
                unit_mass_kg=n.unit_mass_kg,
                extended_mass_kg=ext_mass,
                material=n.material,
                make_or_buy=n.make_or_buy,
                where_used=wu,
            )
        )

    return FlattenedBOM(
        root_part_number=root.part_number,
        root_revision=root.revision,
        items=tuple(items),
        total_cost_usd=total_cost,
        total_mass_kg=total_mass,
        make_cost_usd=make_cost,
        buy_cost_usd=buy_cost,
        where_used=where_used_map,
    )


@dataclass(frozen=True)
class BOMDiffEntry:
    """One atomic ECO change between old and new flattened BOMs."""

    part_number: str
    change_type: str
    old_value: Any
    new_value: Any
    delta_cost_usd: float = 0.0
    delta_mass_kg: float = 0.0

    def __post_init__(self) -> None:
        if self.change_type not in VALID_CHANGE_TYPES:
            raise ValueError(f'Unsupported BOMDiffEntry.change_type {self.change_type!r}.')

    def to_dict(self) -> dict[str, Any]:
        return {
            'part_number': self.part_number,
            'change_type': self.change_type,
            'old_value': self.old_value,
            'new_value': self.new_value,
            'delta_cost_usd': round(self.delta_cost_usd, 4),
            'delta_mass_kg': round(self.delta_mass_kg, 6),
        }


@dataclass(frozen=True)
class ECODiffReport:
    """Engineering Change Order (ECO) structural, cost, and mass impact report."""

    eco_id: str
    description: str
    old_root: str
    old_revision: str
    new_root: str
    new_revision: str
    entries: tuple[BOMDiffEntry, ...]
    affected_part_numbers: tuple[str, ...]
    old_total_cost_usd: float
    new_total_cost_usd: float
    delta_cost_usd: float
    old_total_mass_kg: float
    new_total_mass_kg: float
    delta_mass_kg: float

    @property
    def has_changes(self) -> bool:
        return len(self.entries) > 0

    def to_dict(self) -> dict[str, Any]:
        return {
            'eco_id': self.eco_id,
            'description': self.description,
            'old_root': self.old_root,
            'old_revision': self.old_revision,
            'new_root': self.new_root,
            'new_revision': self.new_revision,
            'has_changes': self.has_changes,
            'n_changes': len(self.entries),
            'affected_part_numbers': list(self.affected_part_numbers),
            'old_total_cost_usd': round(self.old_total_cost_usd, 4),
            'new_total_cost_usd': round(self.new_total_cost_usd, 4),
            'delta_cost_usd': round(self.delta_cost_usd, 4),
            'old_total_mass_kg': round(self.old_total_mass_kg, 6),
            'new_total_mass_kg': round(self.new_total_mass_kg, 6),
            'delta_mass_kg': round(self.delta_mass_kg, 6),
            'entries': [e.to_dict() for e in self.entries],
        }

    def to_markdown(self) -> str:
        lines = [
            f'# {self.eco_id}: BOM Impact Report',
            '',
            f'- **Assembly:** `{self.old_root}` Rev `{self.old_revision}` -> `{self.new_root}` Rev `{self.new_revision}`',
            f'- **Delta Cost (USD):** `{self.delta_cost_usd:+.2f}` (`{self.old_total_cost_usd:.2f}` -> `{self.new_total_cost_usd:.2f}`)',
            f'- **Delta Mass (kg):** `{self.delta_mass_kg:+.4f}` (`{self.old_total_mass_kg:.4f}` -> `{self.new_total_mass_kg:.4f}`)',
            f'- **Affected Parts ({len(self.affected_part_numbers)}):** ' + (', '.join(f'`{p}`' for p in self.affected_part_numbers) or 'None'),
        ]
        if self.description:
            lines.insert(2, f'- **Description:** {self.description}')
        lines.extend(['', '| Part Number | Change | Old | New | Delta Cost (USD) | Delta Mass (kg) |', '|---|---|---|---|---:|---:|'])
        for e in self.entries:
            lines.append(
                f'| `{e.part_number}` | `{e.change_type}` | {e.old_value} | {e.new_value} | '
                f'{e.delta_cost_usd:+.2f} | {e.delta_mass_kg:+.4f} |'
            )
        return '\n'.join(lines) + '\n'


def diff_boms(
    old_root: BOMNode,
    new_root: BOMNode,
    *,
    eco_id: str = 'ECO-001',
    description: str = '',
) -> ECODiffReport:
    """Compare *old_root* and *new_root* BOM trees and return an :class:`ECODiffReport`."""
    old_flat = flatten_bom(old_root)
    new_flat = flatten_bom(new_root)
    old_map = old_flat.by_part_number()
    new_map = new_flat.by_part_number()

    entries: list[BOMDiffEntry] = []
    affected: set[str] = set()

    for pn in sorted(set(old_map) | set(new_map)):
        o = old_map.get(pn)
        n = new_map.get(pn)
        if o is None and n is not None:
            entries.append(BOMDiffEntry(pn, 'added', None, n.total_qty, n.extended_cost_usd, n.extended_mass_kg))
            affected.add(pn)
        elif o is not None and n is None:
            entries.append(BOMDiffEntry(pn, 'removed', o.total_qty, None, -o.extended_cost_usd, -o.extended_mass_kg))
            affected.add(pn)
        elif o is not None and n is not None:
            if o.total_qty != n.total_qty:
                dc = (n.total_qty - o.total_qty) * n.unit_cost_usd
                dm = (n.total_qty - o.total_qty) * n.unit_mass_kg
                entries.append(BOMDiffEntry(pn, 'qty_changed', o.total_qty, n.total_qty, dc, dm))
                affected.add(pn)
            if o.revision != n.revision:
                entries.append(BOMDiffEntry(pn, 'rev_changed', o.revision, n.revision, 0.0, 0.0))
                affected.add(pn)
            if abs(o.unit_cost_usd - n.unit_cost_usd) > 1e-9:
                dc = o.total_qty * (n.unit_cost_usd - o.unit_cost_usd)
                entries.append(BOMDiffEntry(pn, 'cost_changed', round(o.unit_cost_usd, 4), round(n.unit_cost_usd, 4), dc, 0.0))
                affected.add(pn)
            if o.material != n.material:
                entries.append(BOMDiffEntry(pn, 'material_changed', o.material, n.material, 0.0, 0.0))
                affected.add(pn)

    return ECODiffReport(
        eco_id=str(eco_id),
        description=str(description),
        old_root=old_flat.root_part_number,
        old_revision=old_flat.root_revision,
        new_root=new_flat.root_part_number,
        new_revision=new_flat.root_revision,
        entries=tuple(entries),
        affected_part_numbers=tuple(sorted(affected)),
        old_total_cost_usd=old_flat.total_cost_usd,
        new_total_cost_usd=new_flat.total_cost_usd,
        delta_cost_usd=new_flat.total_cost_usd - old_flat.total_cost_usd,
        old_total_mass_kg=old_flat.total_mass_kg,
        new_total_mass_kg=new_flat.total_mass_kg,
        delta_mass_kg=new_flat.total_mass_kg - old_flat.total_mass_kg,
    )
