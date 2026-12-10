# SPDX-License-Identifier: AGPL-3.0-only
"""Model-driven P&ID emitter: P0 attributes, text sizes, flag pairs, determinism.

Runs on the utility_skid example with the hand assignment and flags A-D in
tests/pid_fixtures/emit (no partitioner needed), and on a small inline pass.
The SVG checks here are plain xml.etree; the layout gates live in layoutopt.
"""

from __future__ import annotations

import hashlib
import re
import time
import xml.etree.ElementTree as ET
import zlib
from pathlib import Path

import pytest

pytest.importorskip('yaml')
pytest.importorskip('fontTools')

import yaml  # noqa: E402

from kenforma.pid.drawing_set import Flag, load_drawing_set  # noqa: E402
from kenforma.pid.emit import (  # noqa: E402
    EmitStyle,
    emit_overview,
    emit_sheet,
    emit_source,
    sheet_filename,
    write_set_pdf,
)
from kenforma.pid.emit import p0  # noqa: E402
from kenforma.pid.emit.symbols import build_symbol  # noqa: E402

REPO = Path(__file__).resolve().parent.parent
PASS = REPO / 'examples' / 'pid' / 'utility_skid' / 'passes' / 'pass-01'
FIXTURES = REPO / 'tests' / 'pid_fixtures' / 'emit'
SVG_NS = '{http://www.w3.org/2000/svg}'
DRAWN = {'polyline', 'polygon', 'rect', 'circle', 'ellipse', 'line', 'path', 'text'}
STROKE_ROLES = {p0.ROLE_PIPE, p0.ROLE_IMPULSE, p0.ROLE_SIGNAL, p0.ROLE_HOP}
FLAG_ATTRS = (p0.ATTR_FLAG, p0.ATTR_FLAG_END, p0.ATTR_FLAG_MATE, p0.ATTR_FLAG_ROLE, p0.ATTR_LINE, p0.ATTR_EDGE)


def load_fixtures():
    raw = yaml.safe_load((FIXTURES / 'assignment.yaml').read_text(encoding='utf-8'))
    assignment = {str(k): str(v) for k, v in raw['assignment'].items()}
    rows = yaml.safe_load((FIXTURES / 'flags.yaml').read_text(encoding='utf-8'))['flags']
    return assignment, [Flag.from_dict(r) for r in rows]


def build_set(ds, assignment, flags):
    source = emit_source(ds)
    pages = [(sid, emit_sheet(ds, sid, assignment, flags, source)) for sid in ds.sheets.ids()]
    pages += [(sid, emit_overview(ds, sid, source, flags)) for sid in ds.sheets.overview_ids()]
    return source, pages


@pytest.fixture(scope='module')
def example():
    ds = load_drawing_set(PASS)
    assignment, flags = load_fixtures()
    t0 = time.perf_counter()
    source, pages = build_set(ds, assignment, flags)
    elapsed = time.perf_counter() - t0
    return ds, assignment, flags, source, dict(pages), pages, elapsed


def local(tag: str) -> str:
    return tag.split('}', 1)[-1]


def drawn_elements(svg: str):
    """(element, in_title_block, in_view) for every drawn element outside <defs>."""
    root = ET.fromstring(svg)
    out = []

    def walk(el, tb, view):
        name = local(el.tag)
        if name in ('defs', 'clipPath', 'title'):
            return
        tb = tb or el.get(p0.ATTR_ROLE) == p0.ROLE_TITLE_BLOCK
        view = view or el.get(p0.ATTR_VIEW) is not None
        if name in DRAWN:
            out.append((el, tb, view))
        for child in el:
            walk(child, tb, view)

    walk(root, False, False)
    return out


def p0_problems(svg: str, min_pt: float, overview: bool = False) -> list[str]:
    from kenforma.pid.layoutopt.context import TITLE_BLOCK_D

    tb = TITLE_BLOCK_D
    problems = []
    for el, in_tb, in_view in drawn_elements(svg):
        name = local(el.tag)
        role = el.get(p0.ATTR_ROLE)
        where = f'{name} {el.get("data-tag") or el.get("data-line") or (el.text or "")[:20]}'
        if role not in p0.ROLES:
            problems.append(f'no role: {where}')
            continue
        if role in STROKE_ROLES:
            for a in (p0.ATTR_LINE, p0.ATTR_EDGE, p0.ATTR_KIND):
                if not el.get(a):
                    problems.append(f'{role} without {a}: {where}')
        if role == p0.ROLE_SYMBOL and not (el.get(p0.ATTR_TAG) and el.get(p0.ATTR_KIND)):
            problems.append(f'symbol part without data-tag/kind: {where}')
        if role == p0.ROLE_BOX and in_view and not el.get(p0.ATTR_TAG) and not overview:
            problems.append(f'box in the view without data-tag: {where}')
        if role == p0.ROLE_JUNCTION and el.get(p0.ATTR_TAG):
            problems.append(f'junction with data-tag: {where}')
        if role == p0.ROLE_FLAG:
            for a in FLAG_ATTRS:
                if not el.get(a):
                    problems.append(f'flag without {a}')
        if role in (p0.ROLE_FLAG_LETTER, p0.ROLE_FLAG_CAPTION) and not el.get(p0.ATTR_FLAG):
            problems.append(f'{role} without data-flag: {where}')
        if role == p0.ROLE_TAG and not el.get(p0.ATTR_TAG):
            problems.append(f'tag text without data-tag: {where}')
        if role in (p0.ROLE_LABEL, p0.ROLE_TAG_PART) and in_view and not el.get(p0.ATTR_OWNER) and not overview:
            problems.append(f'{role} without data-owner: {where}')
        if name == 'text':
            size = float(el.get('font-size') or 0)
            if size + 1e-9 < min_pt:
                problems.append(f'text {el.text!r} at {size} pt < {min_pt}')
            if el.get('font-family') != 'DejaVu Sans':
                problems.append(f'text {el.text!r} font {el.get("font-family")}')
            if not in_tb:
                x, y = float(el.get('x')), float(el.get('y'))
                if tb.x <= x <= tb.x1 and tb.y <= y <= tb.y1:
                    problems.append(f'text {el.text!r} in the title block keep-out')
    return problems


def flags_in(svg: str) -> list[dict[str, str]]:
    return [dict(el.attrib) for el, _tb, _v in drawn_elements(svg) if el.get(p0.ATTR_ROLE) == p0.ROLE_FLAG]


def tags_drawn(svg: str) -> set[str]:
    return {el.get(p0.ATTR_TAG) for el, _tb, _v in drawn_elements(svg)
            if el.get(p0.ATTR_ROLE) in (p0.ROLE_SYMBOL, p0.ROLE_BOX) and el.get(p0.ATTR_TAG)}


# --- example: acceptance ---------------------------------------------------------------

def test_p0_attributes_on_every_sheet(example):
    ds, _a, _f, _s, pages, _p, _t = example
    detail_min = max(ds.sheets.min_pt, p0.DETAIL_MIN_PT)
    for sid in ds.sheets.ids():
        assert p0_problems(pages[sid], detail_min) == [], sid
    for sid in ds.sheets.overview_ids():
        assert p0_problems(pages[sid], ds.sheets.overview_min_pt, overview=True) == [], sid


def test_detail_text_is_never_below_8pt_and_overview_meets_its_floor(example):
    ds, _a, _f, _s, pages, _p, _t = example
    for sid, svg in pages.items():
        sizes = [float(el.get('font-size')) for el, _tb, _v in drawn_elements(svg) if local(el.tag) == 'text']
        assert sizes, sid
        floor = ds.sheets.overview_min_pt if sid in ds.sheets.overview_ids() else p0.DETAIL_MIN_PT
        assert min(sizes) >= floor, (sid, min(sizes))
    # detail text sits at the 8 pt minimum, leaving the placer room
    sizes = [float(el.get('font-size')) for el, tb, _v in drawn_elements(pages['1'])
             if local(el.tag) == 'text' and not tb and el.get(p0.ATTR_ROLE) in (p0.ROLE_TAG, p0.ROLE_LABEL)]
    assert set(sizes) == {8.0}


def test_flag_pairs_are_exactly_a_to_d(example):
    ds, assignment, flags, _s, pages, _p, _t = example
    by_letter: dict[str, list[tuple[str, dict]]] = {}
    for sid in ds.sheets.ids():
        for f in flags_in(pages[sid]):
            by_letter.setdefault(f[p0.ATTR_FLAG], []).append((sid, f))
    assert sorted(by_letter) == ['A', 'B', 'C', 'D']
    expected = {f.letter: f for f in flags}
    for letter, ends in by_letter.items():
        assert len(ends) == 2, letter
        roles = sorted(f[p0.ATTR_FLAG_ROLE] for _sid, f in ends)
        assert roles == ['dst', 'src'], letter
        flag = expected[letter]
        src = next(sid for sid, f in ends if f[p0.ATTR_FLAG_ROLE] == 'src')
        dst = next(sid for sid, f in ends if f[p0.ATTR_FLAG_ROLE] == 'dst')
        assert (src, dst) == (flag.a, flag.b), letter
        for sid, f in ends:
            assert f[p0.ATTR_FLAG_MATE] == (dst if sid == src else src)
            assert f[p0.ATTR_FLAG_END] == ('a' if sid == flag.a else 'b')
            assert f[p0.ATTR_LINE] == flag.line
            assert f[p0.ATTR_EDGE] == ';'.join(flag.edges)
    # no flag on a line that stays on one sheet
    home = dict(ds.pinned(), **assignment)
    for letter, ends in by_letter.items():
        line = ends[0][1][p0.ATTR_LINE]
        cut = [e for e in ds.project.connections
               if e.line_number == line and home[e.from_ref.tag] != home[e.to_ref.tag]]
        assert cut, letter


def test_flag_captions_name_the_mate_sheet(example):
    ds, _a, _f, _s, pages, _p, _t = example
    for sid in ds.sheets.ids():
        els = drawn_elements(pages[sid])
        for f in flags_in(pages[sid]):
            caps = ' '.join(el.text for el, _tb, _v in els
                            if el.get(p0.ATTR_ROLE) == p0.ROLE_FLAG_CAPTION and el.get(p0.ATTR_FLAG) == f[p0.ATTR_FLAG])
            assert re.search(r'\b(to|from) sheet ' + re.escape(f[p0.ATTR_FLAG_MATE]) + r'\b', caps), caps


def test_every_live_tag_is_drawn_on_its_sheet_and_on_the_overview(example):
    ds, assignment, _f, _s, pages, _p, _t = example
    live = {t.tag for t in ds.project.live_tags()}
    home = dict(ds.pinned(), **assignment)
    for sid in ds.sheets.ids():
        want = {t for t in live if home[t] == sid}
        assert tags_drawn(pages[sid]) == want, sid
    for sid in ds.sheets.overview_ids():
        assert tags_drawn(pages[sid]) == live


def test_title_block_group_and_sheet_label(example):
    ds, _a, _f, _s, pages, _p, _t = example
    for sid, svg in pages.items():
        root = ET.fromstring(svg)
        groups = [g for g in root.iter(f'{SVG_NS}g') if g.get(p0.ATTR_ROLE) == p0.ROLE_TITLE_BLOCK]
        assert len(groups) == 1, sid
        texts = [t.text for t in groups[0].iter(f'{SVG_NS}text')]
        assert ds.sheets.label(sid) in texts
        views = [g for g in root.iter(f'{SVG_NS}g') if g.get(p0.ATTR_VIEW) is not None]
        assert [g.get(p0.ATTR_VIEW) for g in views] == [sid]
        assert views[0].get('clip-path', '').startswith('url(#clip-')
        assert root.get('viewBox') == '0 0 2448 1584'


def test_source_drawing_covers_every_tag_and_connection(example):
    ds, _a, _f, source, _pages, _p, _t = example
    live = {t.tag for t in ds.project.live_tags()}
    assert set(source.positions) == live
    assert set(source.footprints) == live
    ids = {info.id for info in ds.connections}
    assert set(source.routes) == ids
    for cid, pts in source.routes.items():
        assert len(pts) >= 2, cid
        for a, b in zip(pts, pts[1:]):
            assert abs(a[0] - b[0]) < 1e-6 or abs(a[1] - b[1]) < 1e-6, cid  # orthogonal
    for tag, (x, y) in source.positions.items():
        box = source.footprints[tag]
        assert box.x <= x <= box.x1 and box.y <= y <= box.y1, tag
    assert p0_problems(source.svg, p0.DETAIL_MIN_PT) == []


def test_example_emits_under_30_s(example):
    assert example[-1] < 30.0


def test_set_is_deterministic(example, tmp_path):
    pytest.importorskip('cairosvg')
    ds, assignment, flags, _s, _pages, pages, _t = example
    _source2, pages2 = build_set(ds, assignment, flags)
    assert pages == pages2
    write_set_pdf(pages, tmp_path / 'a' / 'set.pdf')
    write_set_pdf(pages2, tmp_path / 'b' / 'set.pdf')
    a = (tmp_path / 'a' / 'set.pdf').read_bytes()
    b = (tmp_path / 'b' / 'set.pdf').read_bytes()
    assert hashlib.md5(a).hexdigest() == hashlib.md5(b).hexdigest()
    body = a + b''.join(zlib.decompress(m) for m in re.findall(rb'/FlateDecode\s*>>\s*stream\r?\n(.*?)endstream', a, re.S)
                        if _inflates(m))
    assert f'/Count {len(pages)}'.encode() in body


def _inflates(data: bytes) -> bool:
    try:
        zlib.decompress(data)
    except zlib.error:
        return False
    return True


def test_sheet_filename():
    assert sheet_filename('utility_skid', 'OV') == 'utility_skid_sheetOV.svg'


# --- symbols -------------------------------------------------------------------------------

def test_every_type_has_a_symbol_with_its_ports():
    from kenforma.pid.drawing_set import NEW_EQUIPMENT_TYPES, NEW_INSTRUMENT_TYPES, NEW_VALVE_TYPES
    from kenforma.pid.model import EQUIPMENT_TYPES, INSTRUMENT_TYPES, TERMINAL_TYPES, VALVE_TYPES

    kinds = (EQUIPMENT_TYPES | INSTRUMENT_TYPES | TERMINAL_TYPES | VALVE_TYPES
             | NEW_EQUIPMENT_TYPES | NEW_INSTRUMENT_TYPES | NEW_VALVE_TYPES | {'unknown_thing'})
    ports = ('inlet', 'outlet', 'drain', 'signal')
    for kind in sorted(kinds):
        sym = build_symbol('XX-1101', kind, ports)
        assert set(sym.ports) == set(ports), kind
        assert sym.parts, kind
        for p in sym.ports.values():
            transverse = p.dy if p.side in ('E', 'W') else p.dx
            assert abs(transverse / 12.0 - round(transverse / 12.0)) < 1e-9, (kind, p)
            assert sym.box[0] - 1e-6 <= p.dx <= sym.box[2] + 1e-6, (kind, p)
            assert sym.box[1] - 1e-6 <= p.dy <= sym.box[3] + 1e-6, (kind, p)


# --- small inline pass -------------------------------------------------------------------------

SMALL_TAGS = [
    ('BL-1201', 'off_sheet', ['outlet'], '1'),
    ('V-1201', 'isolation_valve', ['inlet', 'outlet'], '1'),
    ('TK-1201', 'tank', ['inlet', 'outlet', 'lt_tap'], '1'),
    ('LT-1201', 'level_transmitter', ['inlet'], '1'),
    ('P-1201', 'pump', ['inlet', 'outlet'], '1'),
    ('PSV-1201', 'relief', ['inlet', 'outlet'], '1'),
    ('VENT-1201', 'vent', ['inlet'], '1'),
    ('XV-1202', 'actuated_valve', ['inlet', 'outlet'], 'auto'),
    ('HX-1201', 'cooler', ['inlet', 'outlet'], '2'),
    ('BL-1202', 'off_sheet', ['inlet'], '2'),
]
SMALL_CONNS = [
    ('BL-1201/outlet', 'V-1201/inlet', '2"-WX-1201', None),
    ('V-1201/outlet', 'TK-1201/inlet', '2"-WX-1201', None),
    ('TK-1201/lt_tap', 'LT-1201/inlet', '1/2"-WX-1202', 'tap'),
    ('TK-1201/outlet', 'P-1201/inlet', '2"-WX-1203', None),
    ('P-1201/outlet', 'XV-1202/inlet', '2"-WX-1204', None),
    ('P-1201/outlet', 'PSV-1201/inlet', '1"-WX-1205', 'relief_inlet'),
    ('PSV-1201/outlet', 'VENT-1201/inlet', '1"-VX-1206', 'vent'),
    ('XV-1202/outlet', 'HX-1201/inlet', '2"-WX-1204', None),
    ('HX-1201/outlet', 'BL-1202/inlet', '2"-WX-1207', None),
]


def write_small_pass(root: Path) -> Path:
    src = root / 'passes' / 'pass-01' / 'source'
    src.mkdir(parents=True)
    common = {'service': 'water', 'size': 'TBD', 'rating': 'TBD', 'model': 'TBD', 'status': 'PROPOSED',
              'citation': 'TBD'}
    tags = [dict(common, tag=t, type=k, ports=p, sheet=s, description=f'{t} item') for t, k, p, s in SMALL_TAGS]
    conns = []
    for a, b, line, cls in SMALL_CONNS:
        ta, pa = a.split('/')
        tb, pb = b.split('/')
        row = dict(common, **{'from': {'tag': ta, 'port': pa}, 'to': {'tag': tb, 'port': pb}, 'line_number': line,
                              'kind': 'process'})
        row.pop('status')
        row.pop('model')
        if cls:
            row['class'] = cls
        conns.append(row)
    (src / 'project.yaml').write_text(yaml.safe_dump({'pass_id': 'pass-01', 'title': 'Small', 'sheet': 'SM-0001',
                                                      'drawing_set': True, 'sheets_file': 'sheets.yaml'}),
                                         encoding='utf-8')
    (src / 'tags.yaml').write_text(yaml.safe_dump({'tags': tags}, sort_keys=False), encoding='utf-8')
    (src / 'connections.yaml').write_text(yaml.safe_dump({'connections': conns}, sort_keys=False), encoding='utf-8')
    sheets = {'paper': 'ANSI D', 'orientation': 'landscape', 'min_pt': 8, 'overview_min_pt': 4,
              'sheets': [{'id': '1', 'role': 'process', 'title': 'Feed'},
                         {'id': '2', 'role': 'process', 'title': 'Cooler'},
                         {'id': 'OV', 'role': 'overview', 'title': 'Overview', 'scale': 0.6}]}
    for name, key in (('interlocks', 'interlocks'), ('notes', 'notes'), ('changelog', 'changelog'),
                      ('retired_tags', 'retired')):
        (src / f'{name}.yaml').write_text(yaml.safe_dump({key: []}), encoding='utf-8')
    (src / 'sheets.yaml').write_text(yaml.safe_dump(sheets, sort_keys=False), encoding='utf-8')
    return src.parent


@pytest.fixture(scope='module')
def small(tmp_path_factory):
    ds = load_drawing_set(write_small_pass(tmp_path_factory.mktemp('small')))
    assignment = dict(ds.pinned(), **{'XV-1202': '1'})
    cut = ds.connections[7].id
    flags = [Flag('A', '2"-WX-1204', 'water', (cut,), '1', '2')]
    return ds, assignment, flags


def test_small_pass_source_and_sheets(small):
    ds, assignment, flags = small
    source = emit_source(ds, EmitStyle())
    assert set(source.positions) == {t for t, *_ in SMALL_TAGS}
    s1 = emit_sheet(ds, '1', assignment, flags, source)
    s2 = emit_sheet(ds, '2', assignment, flags, source)
    ov = emit_overview(ds, 'OV', source, flags)
    assert p0_problems(s1, 8.0) == []
    assert p0_problems(s2, 8.0) == []
    assert p0_problems(ov, 4.0, overview=True) == []
    f1, f2 = flags_in(s1), flags_in(s2)
    assert [(f[p0.ATTR_FLAG], f[p0.ATTR_FLAG_ROLE], f[p0.ATTR_FLAG_MATE]) for f in f1] == [('A', 'src', '2')]
    assert [(f[p0.ATTR_FLAG], f[p0.ATTR_FLAG_ROLE], f[p0.ATTR_FLAG_MATE]) for f in f2] == [('A', 'dst', '1')]
    assert tags_drawn(s2) == {'HX-1201', 'BL-1202'}
    # the relief valve's outlet ends at a vent symbol on the same sheet
    assert {'PSV-1201', 'VENT-1201'} <= tags_drawn(s1)


def test_small_pass_tee_gets_a_junction_dot(small):
    ds, assignment, flags = small
    source = emit_source(ds)
    roles = [el.get(p0.ATTR_ROLE) for el, _tb, _v in drawn_elements(source.svg)]
    assert roles.count(p0.ROLE_JUNCTION) >= 1  # pump outlet fans out to the valve and the relief valve
    for el, _tb, _v in drawn_elements(source.svg):
        if el.get(p0.ATTR_ROLE) == p0.ROLE_JUNCTION:
            assert el.get(p0.ATTR_TAG) is None


def test_cut_without_a_flag_is_reported(small):
    from kenforma.pid.emit.sheet import render_sheet

    ds, assignment, _flags = small
    source = emit_source(ds)
    _svg, _geo, problems = render_sheet(ds, '1', assignment, [], source)
    assert any('no flag' in p for p in problems)
