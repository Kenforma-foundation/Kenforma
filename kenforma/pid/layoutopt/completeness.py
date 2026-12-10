# SPDX-License-Identifier: AGPL-3.0-only
"""Model versus drawing: every live item and line drawn where it belongs. Owner: KP-3."""

from __future__ import annotations

import re
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field
from pathlib import Path

from kenforma.pid.drawing_set import DrawingSet
from kenforma.pid.layoutopt.context import Context

TAG_RX = re.compile(r'(?<![\w-])([A-Z]{1,5}-\d{2,5}[A-Z]?)(?![\w-])')
_SKIP_ROLES = {'title-block', 'notes-box'}


@dataclass
class CompletenessReport:
    missing: list[tuple[str, str]] = field(default_factory=list)  # (tag or line, sheet expected)
    extra: list[tuple[str, str]] = field(default_factory=list)  # (drawn tag-like text, sheet)
    wrong_sheet: list[tuple[str, str, str]] = field(default_factory=list)  # (tag, drawn on, assigned)
    lines_missing: list[str] = field(default_factory=list)
    flags_unpaired: list[str] = field(default_factory=list)  # letters

    @property
    def ok(self) -> bool:
        return not (self.missing or self.extra or self.wrong_sheet or self.lines_missing or self.flags_unpaired)


@dataclass
class _Drawn:
    tags: set[str] = field(default_factory=set)  # data-tag values
    text_tags: set[str] = field(default_factory=set)  # tag-like tokens in drawn text
    lines: set[str] = field(default_factory=set)  # data-line values and line-number texts
    texts: set[str] = field(default_factory=set)
    flags: list[dict[str, str]] = field(default_factory=list)  # flag polygons: data-* of each


def _local(tag: str) -> str:
    return tag.rsplit('}', 1)[-1]


def read_sheet(svg: str) -> _Drawn:
    """What one sheet SVG draws: data-tag / data-line attributes, tag-like text tokens and the
    flag polygons. The title block and notes box are skipped."""
    d = _Drawn()
    root = ET.fromstring(svg)

    def walk(el, skip):
        role = el.get('data-role', '')
        skip = skip or role in _SKIP_ROLES
        if skip:
            return
        name = _local(el.tag)
        if el.get('data-tag') and role != 'offsheet-flag':
            d.tags.add(el.get('data-tag'))
        if el.get('data-line'):
            d.lines.add(el.get('data-line'))
        if role == 'offsheet-flag':
            d.flags.append({k[5:]: v for k, v in el.attrib.items() if k.startswith('data-')})
        if name == 'text':
            s = re.sub(r'\s+', ' ', ''.join(el.itertext())).strip()
            if s:
                d.texts.add(s)
                if role not in ('offsheet-caption', 'offsheet-letter'):
                    d.text_tags.update(TAG_RX.findall(s))
            return
        for ch in el:
            walk(ch, skip)

    walk(root, False)
    return d


def _live_tags(ds: DrawingSet | None, ctx: Context) -> set[str]:
    tags = set(ctx.register_tags) or set(ctx.assignment)
    if not tags and ds is not None:
        tags = set(ds.tags)
    return tags - set(ctx.retired_tags)


def check(drawn: dict[str, _Drawn], ctx: Context, live: set[str]) -> CompletenessReport:
    """The completeness report for already-read sheets (sheet id -> _Drawn)."""
    rep = CompletenessReport()
    process = [s for s in ctx.process_sheets if s in drawn]
    overview = [s for s in ctx.overview_sheets if s in drawn]
    for s in ctx.process_sheets:
        if s not in drawn:
            rep.missing.append((f'sheet {s}', s))
    for s in ctx.overview_sheets:
        if s not in drawn:
            rep.missing.append((f'sheet {s}', s))

    def has(d: _Drawn, tag: str) -> bool:
        return tag in d.tags or tag in d.text_tags

    for tag in sorted(live):
        home = ctx.assignment.get(tag)
        if home is None:
            continue
        if home in drawn and not has(drawn[home], tag):
            rep.missing.append((tag, home))
        for s in process:
            if s != home and tag in drawn[s].tags:
                rep.wrong_sheet.append((tag, s, home))
        for s in overview:
            if not has(drawn[s], tag):
                rep.missing.append((tag, s))
    known = live | set(ctx.retired_tags)
    for s in sorted(drawn):
        for tok in sorted(drawn[s].text_tags | drawn[s].tags):
            if tok not in known and TAG_RX.fullmatch(tok):
                rep.extra.append((tok, s))
    lines = sorted({e['line_no'] for e in ctx.edges if e.get('line_no')})
    for ln in lines:
        if not any(ln in drawn[s].lines or ln in drawn[s].texts or any(ln in t for t in drawn[s].texts)
                   for s in process):
            rep.lines_missing.append(ln)
    rep.flags_unpaired = _flag_check(drawn, ctx, process)
    rep.missing.sort()
    rep.wrong_sheet.sort()
    rep.extra.sort()
    return rep


def _flag_check(drawn: dict[str, _Drawn], ctx: Context, process: list[str]) -> list[str]:
    """Letters whose flag pair is wrong: every cut connection needs one row; the row's letter
    needs exactly one flag on each of its two sheets (end a on a, end b on b, data-mate = the
    other sheet); a flag drawn for a letter on a sheet outside its pair, a flag letter with no
    row, or a row whose connections are not cut is unpaired too."""
    bad: set[str] = set()
    cut = {e['edge_id']: e for e in ctx.edges if '>' in (e.get('sheet') or '')}
    rows = {r['letter']: r for r in ctx.rows}
    covered: set[str] = set()
    for r in ctx.rows:
        edges = [x for x in r.get('edges') or [] if x]
        covered.update(edges)
        if edges and not any(x in cut for x in edges):
            bad.add(r['letter'])
    for eid, e in cut.items():
        if eid not in covered:
            bad.add(e.get('flag') or f'?{eid}')
    for letter, r in rows.items():
        ends = {'a': r['a'], 'b': r['b']}
        for end, sheet in ends.items():
            if sheet not in drawn:
                continue
            mine = [f for f in drawn[sheet].flags if f.get('flag') == letter]
            mate = ends['b' if end == 'a' else 'a']
            if len(mine) != 1:
                bad.add(letter)
                continue
            f = mine[0]
            if (f.get('end') and f['end'] != end) or (f.get('mate') and f['mate'] != mate):
                bad.add(letter)
    for s in process:
        for f in drawn[s].flags:
            letter = f.get('flag', '')
            r = rows.get(letter)
            if r is None or s not in (r['a'], r['b']):
                bad.add(letter or '?')
    return sorted(bad)


def completeness(ds: DrawingSet, ctx: Context) -> CompletenessReport:
    """Read data-tag / data-line first, then tag-like text, on every sheet SVG in ctx.
    A live tag must appear on its assigned sheet and on every overview sheet.

    ``missing`` also lists ('sheet <id>', id) for a sheet SVG that does not exist; ``extra`` is
    a tag-like token (``AB-1234`` form) that is neither live nor retired; a tag counts as drawn
    on the wrong sheet only from its data-tag (a mention in text, such as a flag caption, is
    allowed); a line number counts as drawn from data-line or text on any process sheet;
    ``flags_unpaired`` rules are in ``_flag_check``."""
    drawn: dict[str, _Drawn] = {}
    for s in list(ctx.process_sheets) + list(ctx.overview_sheets):
        p = Path(ctx.sheet_svg(s))
        if p.is_file():
            drawn[s] = read_sheet(p.read_text(encoding='utf-8'))
    return check(drawn, ctx, _live_tags(ds, ctx))
