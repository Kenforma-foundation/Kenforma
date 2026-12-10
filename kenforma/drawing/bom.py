"""
kenforma.drawing.bom
====================
The bill of materials for an assembly drawing: which parts, how many,
and what number each one is balloned as.

``docs/phase-d6-assembly-drawing-design.md`` §4 put four questions to
Andrew and he answered all four. Two of them are this module:

**Q1 — what makes two instances one BOM row?** *The source path*, with a
warning when two rows share a geometry hash. The alternatives were the
part name and the geometry hash itself. The hash is the most honest —
two files that build identical geometry *are* one part to a vendor — but
it makes the list say "1 row, QTY 2" where the author wrote two
filenames, which is a surprise rather than a service. The source path
says what the author said, and the warning says what the geometry says,
so neither is silent.

**Q4 — one balloon per instance or per row?** *Per row*, with the author
able to balloon a second instance explicitly. Four wings are one row
with QTY 4 and one balloon.

Item numbers are assigned here and nowhere else. Hand-numbered balloons
are how an assembly sheet and its parts list come to disagree, and it is
the only failure mode in this file that a reader cannot catch: a wrong
quantity is arithmetic anyone can check against the picture, but a
balloon pointing at row 3 when it meant row 4 looks exactly like a
balloon pointing at row 3.

What is not here yet
--------------------
**A part number and a description**, which are the two columns a vendor
asks for first. Andrew's Q3 answer put them on the ``Part`` — the same
argument D5-3 used for datums, that a part number living in the assembly
file is one two assemblies can disagree about — and the kernel seat is
adding them to ``Part.__init__``. Until then :class:`BOMRow` reads them
with ``getattr`` and carries ``None``, so the day they land, the list
grows two columns and nothing here changes.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING, Optional

if TYPE_CHECKING:
    from kenforma.assembly import Assembly


@dataclass(frozen=True)
class BOMRow:
    """One line of the parts list.

    ``item`` is the find number a balloon carries. It is assigned by
    :func:`bill_of_materials` in order of first appearance, which makes
    it stable against anything except inserting a new kind of part
    earlier in the file — and that *is* a new list.
    """

    item:        int
    quantity:    int
    name:        str
    source:      str
    instances:   tuple
    material:    Optional[str] = None
    part_number: Optional[str] = None
    description: Optional[str] = None
    geometry_hash: Optional[str] = None
    remote:      Optional[object] = field(default=None, compare=False)

    @property
    def is_remote(self) -> bool:
        """True when this row came from another repository (C1.c).

        Worth a column on a released sheet: a reader has no other way to
        tell that a part is pinned somewhere else.
        """
        return self.remote is not None


@dataclass(frozen=True)
class BillOfMaterials:
    """The rows, and what the roll-up noticed on the way."""

    rows:     tuple
    warnings: tuple = ()

    def __len__(self) -> int:
        return len(self.rows)

    def __iter__(self):
        return iter(self.rows)

    @property
    def total_quantity(self) -> int:
        """Every instance, counted once. Equal to the assembly's
        instance count when every instance resolved."""
        return sum(row.quantity for row in self.rows)

    def row_for(self, instance_name: str) -> Optional[BOMRow]:
        """The row an instance belongs to, or None if it has none.

        What a balloon uses: an author names an instance, and the item
        number comes from here rather than from their memory.
        """
        for row in self.rows:
            if instance_name in row.instances:
                return row
        return None


def bill_of_materials(assembly: 'Assembly') -> BillOfMaterials:
    """Roll an assembly's instances up into a parts list.

    Grouped by source path per Andrew's Q1. Instances whose part never
    resolved are skipped and reported in ``warnings`` — a list that
    quietly omits a part is worse than one that says it could not read
    it.
    """
    from kenforma.geometry import part_geometry_hash

    groups: dict = {}
    order: list = []
    warnings: list = []

    for instance in assembly.instances:
        part = getattr(instance, 'part', None)
        if part is None:
            warnings.append(
                f'instance {instance.name!r} has no resolved part and is '
                f'not in the list; the run that built this assembly '
                f'recorded why')
            continue

        key = _source_key(instance)
        if key not in groups:
            groups[key] = []
            order.append(key)
        groups[key].append(instance)

    rows = []
    for item, key in enumerate(order, start=1):
        members = groups[key]
        first = members[0]
        rows.append(BOMRow(
            item=item,
            quantity=len(members),
            name=getattr(first.part, 'name', '?'),
            source=key,
            instances=tuple(m.name for m in members),
            material=_material_name(first.part),
            # Q3's two columns, read forward — see the module docstring.
            part_number=getattr(first.part, 'part_number', None),
            description=getattr(first.part, 'description', None),
            geometry_hash=_hash_or_none(first.part, part_geometry_hash,
                                        key, warnings),
            remote=getattr(first, 'remote', None),
        ))

    warnings.extend(_shared_hash_warnings(rows))
    return BillOfMaterials(rows=tuple(rows), warnings=tuple(warnings))


def _source_key(instance) -> str:
    """The roll-up key: the instance's source path, as written.

    ``str`` rather than a resolved ``Path`` so two instances of one file
    group together whether the assembly reached it by the same spelling
    or not — ``insert`` has already resolved it once.
    """
    source = getattr(instance, 'source_path', None)
    if source is None:
        return getattr(getattr(instance, 'part', None), 'name', '?')
    return str(Path(source))


def _material_name(part) -> Optional[str]:
    material = getattr(part, 'material', None)
    return getattr(material, 'name', None) if material is not None else None


def _hash_or_none(part, hasher, key, warnings) -> Optional[str]:
    """The part's geometry hash, or None with a warning.

    ``part_geometry_hash`` refuses rather than guesses when it meets a
    parameter it cannot serialize, which is the right behaviour for a
    change-detector and would be the wrong reason to refuse to draw a
    parts list.
    """
    try:
        return hasher(part)
    except Exception as exc:
        warnings.append(
            f'{key}: geometry hash unavailable ({type(exc).__name__}: '
            f'{exc}); the duplicate-geometry check cannot see this row')
        return None


def _shared_hash_warnings(rows) -> list:
    """Andrew's Q1 warning: two rows, one geometry.

    Two source files that build identical geometry are one part to a
    vendor, and the list says two because the author wrote two. That is
    the right default — it says what the author said — but it is worth
    saying out loud, because the other reading is that somebody copied a
    file and forgot.
    """
    by_hash: dict = {}
    for row in rows:
        if row.geometry_hash is not None:
            by_hash.setdefault(row.geometry_hash, []).append(row)

    out = []
    for digest, sharing in sorted(by_hash.items()):
        if len(sharing) < 2:
            continue
        items = ', '.join(f'{r.item} ({r.source})' for r in sharing)
        out.append(
            f'rows {items} are different files with identical geometry '
            f'({digest[:19]}…). They are listed separately because the '
            f'roll-up follows the source path; if they are meant to be '
            f'one part, they should be one file.')
    return out
