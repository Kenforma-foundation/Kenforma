# SPDX-License-Identifier: Apache-2.0
"""Multi-sheet additions to the P&ID source format.

Part of the P&ID format. Every addition is optional: a pass without
``drawing_set: true`` in ``project.yaml`` loads and builds exactly as before,
and ``kenforma.pid.model`` is not changed by this module.

Additions read from the same ``source/`` YAML files:

* ``tags.yaml``: ``sheet`` is a pin (``'auto'`` lets the partitioner decide),
  optional ``area`` is a locality hint.
* ``connections.yaml``: optional ``id`` (default ``C-%04d`` by file order) and
  ``class`` (see ``CONNECTION_CLASSES``).
* ``sheets.yaml``: the sheet set (``kenforma.pid.sheetset``).
* ``flags.yaml``: optional pinned off-sheet flag letters ``{line, letter}``.
* ``generated/offsheet_flags.yaml``: flags written by the partitioner.

Owner: KP-1. Frozen interface: see docs/pid-multisheet-interfaces.md.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any, Mapping

from kenforma.pid.errors import PidError
from kenforma.pid.model import (
    INSTRUMENT_TYPES,
    PidProject,
    dump_yaml,
    load_project,
    load_yaml,
    source_dir_of,
)
from kenforma.pid.sheetset import SheetSet
from kenforma.pid.sheetset import load as load_sheetset

AUTO = 'auto'

# Type values added for drawing sets. kenforma.pid.model's sets are unchanged.
NEW_EQUIPMENT_TYPES = frozenset({'filter', 'mixer', 'receiver', 'cooler'})
NEW_VALVE_TYPES = frozenset({'actuated_valve', 'pressure_regulator'})
NEW_INSTRUMENT_TYPES = frozenset({
    'level_transmitter', 'level_switch', 'pressure_switch',
    'differential_pressure_transmitter', 'flow_controller',
})

# Connection classes (the edge class the layout rules read).
#   process       pipe between two items
#   tap           impulse line from a pipe, vessel or item to an instrument
#   direct        in-line instrument joint (no stroke of its own)
#   signal        instrument signal (kind: signal)
#   relief_inlet  pipe into a relief valve
#   vent          relief or vent outlet to a vent symbol
#   utility       utility supply such as instrument air
CONNECTION_CLASSES = frozenset({'process', 'tap', 'direct', 'signal', 'relief_inlet', 'vent', 'utility'})

FLAG_LETTERS = tuple('ABCDEFGHJKLMNPQRSTUVWXYZ')  # no I or O


@dataclass(frozen=True)
class Flag:
    """One off-sheet flag pair. Row shape of ``offsheet_flags.yaml``."""

    letter: str
    line: str
    phrase: str
    edges: tuple[str, ...]
    a: str
    b: str

    def to_dict(self) -> dict[str, Any]:
        return {
            'letter': self.letter,
            'line': self.line,
            'phrase': self.phrase,
            'edges': '; '.join(self.edges),
            'a': {'sheet': self.a},
            'b': {'sheet': self.b},
        }

    @classmethod
    def from_dict(cls, raw: Mapping[str, Any]) -> Flag:
        edges = raw.get('edges') or ()
        if isinstance(edges, str):
            edges = tuple(e.strip() for e in edges.split(';') if e.strip())
        return cls(
            letter=str(raw.get('letter') or ''),
            line=str(raw.get('line') or ''),
            phrase=str(raw.get('phrase') or ''),
            edges=tuple(str(e) for e in edges),
            a=str((raw.get('a') or {}).get('sheet') or ''),
            b=str((raw.get('b') or {}).get('sheet') or ''),
        )


@dataclass(frozen=True)
class ConnectionInfo:
    """Drawing-set view of one connection; ``index`` is its position in ``project.connections``."""

    index: int
    id: str
    cls: str


@dataclass(frozen=True)
class TagInfo:
    tag: str
    pin: str | None  # None = auto (partitioner decides)
    area: str = ''


@dataclass
class DrawingSet:
    project: PidProject
    sheets: SheetSet | None
    connections: tuple[ConnectionInfo, ...]
    tags: dict[str, TagInfo]
    flag_pins: dict[str, str]  # line_number -> letter
    source_dir: Path

    def connection_id(self, index: int) -> str:
        return self.connections[index].id

    def pinned(self) -> dict[str, str]:
        return {t.tag: t.pin for t in self.tags.values() if t.pin is not None}


def derive_class(project: PidProject, index: int) -> str:
    """Class used when ``connections.yaml`` gives none."""
    edge = project.connections[index]
    if edge.kind == 'signal':
        return 'signal'
    to_tag = project.tag(edge.to_ref.tag)
    if to_tag is not None and to_tag.type in INSTRUMENT_TYPES | NEW_INSTRUMENT_TYPES:
        return 'tap'
    return 'process'


def _raw_list(path: Path, key: str) -> list[Mapping[str, Any]]:
    if not path.is_file():
        return []
    data = load_yaml(path)
    items = data.get(key) if isinstance(data, Mapping) else data
    return list(items or [])


def load_drawing_set(pass_dir: Path) -> DrawingSet:
    """Load a pass with the drawing-set additions. Raises PidError on bad additions.

    A pass without ``drawing_set: true`` in ``project.yaml`` and a
    ``sheets.yaml`` is not a drawing set: ``sheets`` is None.
    ``build_set`` then raises PidError with the next step.
    """
    pass_dir = Path(pass_dir)
    project = load_project(pass_dir)
    source = source_dir_of(pass_dir)
    project_raw = load_yaml(source / 'project.yaml') if (source / 'project.yaml').is_file() else {}
    sheets_path = source / str(project_raw.get('sheets_file') or 'sheets.yaml')
    drawing_set = bool(project_raw.get('drawing_set'))
    sheets = load_sheetset(sheets_path) if drawing_set and sheets_path.is_file() else None

    raw_conns = _raw_list(source / 'connections.yaml', 'connections')
    infos: list[ConnectionInfo] = []
    seen: set[str] = set()
    for index, raw in enumerate(raw_conns):
        ident = str(raw.get('id') or f'C-{index + 1:04d}')
        if ident in seen:
            raise PidError(f'duplicate connection id {ident}')
        seen.add(ident)
        cls = str(raw.get('class') or derive_class(project, index)).strip().lower()
        if cls not in CONNECTION_CLASSES:
            raise PidError(f'connection {ident}: class {cls!r} is not one of {sorted(CONNECTION_CLASSES)}')
        infos.append(ConnectionInfo(index=index, id=ident, cls=cls))

    valid_sheets = set(sheets.ids()) if sheets is not None else set()
    tags: dict[str, TagInfo] = {}
    for raw in _raw_list(source / 'tags.yaml', 'tags'):
        name = str(raw.get('tag') or '').strip()
        pin = str(raw.get('sheet') or AUTO).strip()
        if pin != AUTO and sheets is not None and pin not in valid_sheets:
            raise PidError(f'{name}: sheet pin {pin!r} is not a process sheet in sheets.yaml')
        tags[name] = TagInfo(
            tag=name,
            pin=None if pin == AUTO or sheets is None else pin,
            area=str(raw.get('area') or ''),
        )

    flag_pins: dict[str, str] = {}
    lines = {edge.line_number for edge in project.connections}
    for raw in _raw_list(source / 'flags.yaml', 'flags'):
        line = str(raw.get('line') or '')
        letter = str(raw.get('letter') or '')
        if line not in lines:
            raise PidError(f'flags.yaml: line {line!r} is not in connections.yaml')
        if letter in flag_pins.values():
            raise PidError(f'flags.yaml: letter {letter!r} is pinned twice')
        flag_pins[line] = letter

    return DrawingSet(
        project=project,
        sheets=sheets,
        connections=tuple(infos),
        tags=tags,
        flag_pins=flag_pins,
        source_dir=source,
    )


def load_offsheet_flags(path: Path) -> list[Flag]:
    """Read ``generated/offsheet_flags.yaml``. A missing file means no flags."""
    path = Path(path)
    if not path.is_file():
        return []
    flags = [Flag.from_dict(raw) for raw in _raw_list(path, 'flags')]
    letters = [f.letter for f in flags]
    dupes = sorted({x for x in letters if letters.count(x) > 1})
    if dupes:
        raise PidError(f'{path.name}: flag letters used twice: {dupes}')
    return flags


def _letter_key(letter: str) -> tuple[int, int, str]:
    if letter in FLAG_LETTERS:
        return (0, FLAG_LETTERS.index(letter), letter)
    return (1, len(letter), letter)


def write_offsheet_flags(path: Path, flags: list[Flag]) -> None:
    """Write ``generated/offsheet_flags.yaml`` (deterministic, sorted by letter)."""
    rows = sorted(flags, key=lambda f: _letter_key(f.letter))
    letters = [f.letter for f in rows]
    dupes = sorted({x for x in letters if letters.count(x) > 1})
    if dupes:
        raise PidError(f'offsheet flags: letters used twice: {dupes}')
    dump_yaml(Path(path), {'flags': [f.to_dict() for f in rows]})
