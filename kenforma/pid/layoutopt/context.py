# SPDX-License-Identifier: AGPL-3.0-only
"""Run context shared by the layout rules, gates, completeness and label placer.

Built in memory from a DrawingSet, a sheet assignment and the flags. Nothing
reads files outside the pass folder. Owner: KP-1. Frozen interface.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from kenforma.pid.drawing_set import FLAG_LETTERS, NEW_EQUIPMENT_TYPES, DrawingSet, Flag
from kenforma.pid.model import EQUIPMENT_TYPES
from kenforma.pid.sheetset import Box

# Keys of every dict in Context.edges / retired_edges (strings; '' when absent).
EDGE_KEYS = (
    'edge_id', 'line_no', 'from_tag', 'from_port', 'to_tag', 'to_port',
    'service', 'class', 'kind', 'sheet', 'flag',
)
# Keys of every dict in Context.rows (one per flag): letter, line, phrase, edges (list), a, b.
FLAG_ROW_KEYS = ('letter', 'line', 'phrase', 'edges', 'a', 'b')

# ANSI D landscape page geometry (pt, y down).
PAGE_D = Box(0.0, 0.0, 2448.0, 1584.0)
FRAME_D = Box(36.0, 36.0, 2376.0, 1512.0)
TITLE_BLOCK_D = Box(FRAME_D.x1 - 576.0, FRAME_D.y1 - 144.0, 576.0, 144.0)

_MARGIN_PT = 36.0
_TITLE_BLOCK_WH = (576.0, 144.0)
# Terminal tag types (battery limits, atmosphere). They keep
# their source pin and need no entry in the partition assignment.
_TERMINAL_TYPES = frozenset({'off_sheet', 'atmosphere'})


def _geometry(paper_pt: tuple[float, float]) -> tuple[Box, Box, Box]:
    width, height = paper_pt
    if (width, height) == (PAGE_D.w, PAGE_D.h):
        return PAGE_D, FRAME_D, TITLE_BLOCK_D
    page = Box(0.0, 0.0, width, height)
    frame = Box(_MARGIN_PT, _MARGIN_PT, width - 2 * _MARGIN_PT, height - 2 * _MARGIN_PT)
    tb_w, tb_h = _TITLE_BLOCK_WH
    return page, frame, Box(frame.x1 - tb_w, frame.y1 - tb_h, tb_w, tb_h)


def _letter_key(letter: str) -> tuple[int, int, str]:
    if letter in FLAG_LETTERS:
        return (0, FLAG_LETTERS.index(letter), letter)
    return (1, len(letter), letter)


@dataclass
class Context:
    gen_dir: Path  # generated/ of the pass
    stem: str  # sheet file stem: sheets are gen_dir/'sheets'/f'{stem}_sheet{ID}.svg'
    edges: list[dict[str, str]]  # live connections, EDGE_KEYS; 'sheet' is 'a>b' when cut
    retired_edges: list[dict[str, str]]
    retired_tags: set[str]
    rows: list[dict[str, Any]]  # flags, FLAG_ROW_KEYS
    by_letter: dict[str, dict[str, Any]]
    assignment: dict[str, str]  # live tag -> process sheet id
    process_sheets: tuple[str, ...]
    overview_sheets: tuple[str, ...]
    text_sheets: tuple[str, ...] = ()
    register_tags: set[str] = field(default_factory=set)  # every live tag
    equipment_tags: set[str] = field(default_factory=set)  # live equipment tags (home-sheet rule)
    page: Box = PAGE_D
    frame: Box = FRAME_D
    title_block: Box = TITLE_BLOCK_D
    keepouts: tuple[Box, ...] = (TITLE_BLOCK_D,)
    ref_gen: Path | None = None  # optional pre-placement sheet dir (stack-split check)

    def sheet_of_tag(self, tag: str) -> str | None:
        return self.assignment.get(tag)

    def sheet_svg(self, sheet_id: str) -> Path:
        return self.gen_dir / 'sheets' / f'{self.stem}_sheet{sheet_id}.svg'

    def is_process(self, sheet_id: str) -> bool:
        return sheet_id in self.process_sheets

    @classmethod
    def build(
        cls,
        ds: DrawingSet,
        assignment: dict[str, str],
        flags: list[Flag],
        gen_dir: Path,
        stem: str,
    ) -> Context:
        """Build the run context. Raises ValueError listing every assignment problem."""
        project = ds.project
        sheets = ds.sheets
        process = tuple(sheets.ids())
        overview = tuple(sheets.overview_ids())
        text = tuple(s.id for s in sheets.sheets if s.role == 'lists')

        retired_tags = {r.tag for r in project.retired if r.tag}
        retired_tags |= {t.tag for t in project.tags.values() if not t.live}
        live = {t.tag: t for t in project.tags.values() if t.live and t.tag not in retired_tags}

        problems: list[str] = []
        full: dict[str, str] = {}
        for name in sorted(assignment):
            sheet = str(assignment[name])
            if name not in live:
                problems.append(f'{name}: assigned but not a live tag')
                continue
            if sheet not in process:
                problems.append(f'{name}: assigned to {sheet!r}, which is not a process sheet {list(process)}')
                continue
            info = ds.tags.get(name)
            if info is not None and info.pin is not None and info.pin != sheet:
                problems.append(f'{name}: pinned to sheet {info.pin!r} but assigned to {sheet!r}')
                continue
            full[name] = sheet
        for name in sorted(live):
            if name in assignment:
                continue
            info = ds.tags.get(name)
            if live[name].type in _TERMINAL_TYPES:
                if info is not None and info.pin is not None:
                    full[name] = info.pin
                continue
            problems.append(f'{name}: live tag has no sheet in the assignment')
        if problems:
            raise ValueError('sheet assignment is invalid:\n  ' + '\n  '.join(problems))

        rows: list[dict[str, Any]] = []
        for flag in sorted(flags, key=lambda f: _letter_key(f.letter)):
            rows.append({
                'letter': flag.letter,
                'line': flag.line,
                'phrase': flag.phrase,
                'edges': list(flag.edges),
                'a': flag.a,
                'b': flag.b,
            })
        by_letter = {row['letter']: row for row in rows}
        letter_of_edge: dict[str, str] = {}
        for row in rows:
            for edge_id in row['edges']:
                letter_of_edge.setdefault(edge_id, row['letter'])

        edges: list[dict[str, str]] = []
        retired_edges: list[dict[str, str]] = []
        for info in ds.connections:
            conn = project.connections[info.index]
            row = {
                'edge_id': info.id,
                'line_no': conn.line_number or '',
                'from_tag': conn.from_ref.tag,
                'from_port': conn.from_ref.port,
                'to_tag': conn.to_ref.tag,
                'to_port': conn.to_ref.port,
                'service': conn.service or '',
                'class': info.cls,
                'kind': conn.kind or '',
                'sheet': '',
                'flag': '',
            }
            dead = (
                conn.from_ref.tag in retired_tags
                or conn.to_ref.tag in retired_tags
                or row['line_no'] in retired_tags
            )
            if dead:
                retired_edges.append(row)
                continue
            a = full.get(conn.from_ref.tag, '')
            b = full.get(conn.to_ref.tag, '')
            if a and b and a != b:
                row['sheet'] = f'{a}>{b}'
                row['flag'] = letter_of_edge.get(info.id, '') or _line_letter(rows, row['line_no'], a, b)
            else:
                row['sheet'] = a or b
            edges.append(row)

        equipment_types = EQUIPMENT_TYPES | NEW_EQUIPMENT_TYPES
        page, frame, title_block = _geometry(sheets.paper_pt)
        return cls(
            gen_dir=Path(gen_dir),
            stem=stem,
            edges=edges,
            retired_edges=retired_edges,
            retired_tags=retired_tags,
            rows=rows,
            by_letter=by_letter,
            assignment=full,
            process_sheets=process,
            overview_sheets=overview,
            text_sheets=text,
            register_tags=set(live),
            equipment_tags={name for name, tag in live.items() if tag.type in equipment_types},
            page=page,
            frame=frame,
            title_block=title_block,
            keepouts=(title_block,),
        )


def _line_letter(rows: list[dict[str, Any]], line: str, a: str, b: str) -> str:
    """Letter of the flag on ``line`` joining sheets ``a`` and ``b`` (either order), or ''."""
    for row in rows:
        if row['line'] == line and {row['a'], row['b']} == {a, b}:
            return row['letter']
    return ''
