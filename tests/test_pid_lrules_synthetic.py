# SPDX-License-Identifier: AGPL-3.0-only
"""L1-L9 on minimal synthetic P0 sheets: one failing and one clean case per rule."""

from __future__ import annotations

from html import escape
from pathlib import Path

import pytest

pytest.importorskip('shapely')
pytest.importorskip('fontTools')

from kenforma.pid.layoutopt.context import EDGE_KEYS, TITLE_BLOCK_D, Context
from kenforma.pid.layoutopt.lrules import RULES, Hit, run
from kenforma.pid.layoutopt.lrules import l1, l2, l3, l4, l5, l6, l7, l8, l9
from kenforma.pid.layoutopt.lrules.geom import SheetGeom

STEM = 'PID'
# One clipped process view per detail sheet: source (0,0)-(1000,600) at page (40,80)-(1040,680).
HEAD = ('<svg xmlns="http://www.w3.org/2000/svg" width="2448pt" height="1584pt" viewBox="0 0 2448 1584" '
        'font-family="DejaVu Sans">\n<defs><clipPath id="clip-{s}" clipPathUnits="userSpaceOnUse">'
        '<rect x="0" y="0" width="1000" height="600"/></clipPath></defs>\n'
        '<rect x="0" y="0" width="2448" height="1584" fill="#fff"/>\n'
        '<rect x="36" y="36" width="2376" height="1512" fill="none" stroke="#000" stroke-width="1" data-role="box"/>\n'
        '<g transform="translate(40,80)" data-view="{s}" clip-path="url(#clip-{s})">\n')
HEAD_PAGE = ('<svg xmlns="http://www.w3.org/2000/svg" width="2448pt" height="1584pt" viewBox="0 0 2448 1584" '
             'font-family="DejaVu Sans">\n<rect x="0" y="0" width="2448" height="1584" fill="#fff"/>\n<g>\n')
TAIL = '</g>\n{page}</svg>\n'


def svg(body: str, page: str = '', sheet: str = '1') -> str:
    return HEAD.replace('{s}', sheet) + body + TAIL.replace('{page}', page)


def edge(**kw) -> dict[str, str]:
    e = {k: '' for k in EDGE_KEYS}
    e.update(kw)
    return e


def row(letter: str, line: str, a: str, b: str, edges=(), phrase: str = '') -> dict:
    return {'letter': letter, 'line': line, 'phrase': phrase, 'edges': list(edges), 'a': a, 'b': b}


def ctx_for(tmp: Path, rows=(), edges=(), assignment=None, process=('1', '2'), overview=(), **kw) -> Context:
    rows = [dict(r) for r in rows]
    return Context(gen_dir=Path(tmp), stem=STEM, edges=list(edges), retired_edges=[], retired_tags=set(),
                   rows=rows, by_letter={r['letter']: r for r in rows}, assignment=dict(assignment or {}),
                   process_sheets=tuple(process), overview_sheets=tuple(overview), **kw)


def write(tmp: Path, sheet: str, text: str) -> Path:
    d = Path(tmp) / 'sheets'
    d.mkdir(parents=True, exist_ok=True)
    p = d / f'{STEM}_sheet{sheet}.svg'
    p.write_text(text, encoding='utf-8')
    return p


def G(tmp: Path, body: str, page: str = '', sheet: str = '1', ctx: Context | None = None) -> SheetGeom:
    ctx = ctx or ctx_for(tmp)
    g = SheetGeom.from_path(write(tmp, sheet, svg(body, page, sheet)), sheet, ctx)
    g.run = {sheet: g}
    return g


def Gpage(tmp: Path, body: str, sheet: str = '1', ctx: Context | None = None) -> SheetGeom:
    ctx = ctx or ctx_for(tmp)
    g = SheetGeom.from_path(write(tmp, sheet, HEAD_PAGE + body + TAIL.replace('{page}', '')), sheet, ctx)
    g.run = {sheet: g}
    return g


def flag(letter: str, x0: float, y0: float, right: bool = True, caption=('phrase', 'to 2'), **data) -> tuple[str, list]:
    """Pentagon as the P0 emitter draws it: 24 x 16 body, 9 pt tip; port = mid of the flat end."""
    if right:
        P = [(x0, y0), (x0 + 24, y0), (x0 + 33, y0 + 8), (x0 + 24, y0 + 16), (x0, y0 + 16)]
    else:
        P = [(x0, y0), (x0 - 24, y0), (x0 - 33, y0 + 8), (x0 - 24, y0 + 16), (x0, y0 + 16)]
    pts = ' '.join(f'{x},{y}' for x, y in P)
    cx = (P[0][0] + P[1][0]) / 2
    extra = ''.join(f' data-{k}="{escape(str(v))}"' for k, v in data.items())
    s = (f'<polygon points="{pts}" fill="#fff" stroke="#000" stroke-width="1.1" '
         f'data-role="offsheet-flag" data-flag="{letter}"{extra}/>'
         f'<text x="{cx}" y="{y0 + 12}" font-size="9" text-anchor="middle" font-weight="bold" '
         f'data-role="offsheet-letter" data-flag="{letter}">{letter}</text>')
    tx = (P[2][0] + 4) if right else (P[2][0] - 4)
    anc = 'start' if right else 'end'
    for i, c in enumerate(caption):
        s += (f'<text x="{tx}" y="{y0 + 7 + 9 * i}" font-size="8" text-anchor="{anc}" '
              f'data-role="offsheet-caption" data-flag="{letter}">{c}</text>')
    return s, P


def kinds(hits, rule=None) -> list[str]:
    assert all(isinstance(h, Hit) for h in hits)
    return sorted({h.kind for h in hits if rule is None or h.rule == rule})


PIPE = 'fill="none" stroke="#c81414" stroke-width="1.6" data-role="pipe" data-kind="process"'


# ---- L1 text clearance ------------------------------------------------------------------------
@pytest.mark.parametrize('gap,fail', [(1.4, True), (1.6, False)])
def test_l1_text_stroke_gap(tmp_path, gap, fail):
    # 'AB' at size 10: the glyph ink ends at the baseline; a 1 pt rule has 0.5 pt half-width
    y = 100.0 + gap + 0.5
    g = G(tmp_path, f'<text x="100" y="100" font-size="10">AB</text>'
                    f'<line x1="60" y1="{y}" x2="200" y2="{y}" stroke="#000" stroke-width="1"/>')
    h = [x for x in l1.check(g) if x.kind.startswith('text-stroke')]
    assert bool(h) == fail
    if fail:
        assert 1.3 < h[0].dist < 1.5


def test_l1_text_text(tmp_path):
    g = G(tmp_path, '<text x="100" y="100" font-size="10">AAAA</text><text x="110" y="104" font-size="10">BBBB</text>')
    assert 'text-text' in kinds(l1.check(g))
    g = G(tmp_path, '<text x="100" y="100" font-size="10">AAAA</text><text x="100" y="140" font-size="10">BBBB</text>')
    assert not [x for x in l1.check(g) if x.kind.startswith('text-text')]


def test_l1_dark_band_and_reverse_lettering(tmp_path):
    g = G(tmp_path, '<rect x="90" y="95" width="200" height="8" fill="#222"/><text x="100" y="100" font-size="10">HEAD</text>')
    assert 'text-fill-dark' in kinds(l1.check(g))
    g = G(tmp_path, '<rect x="90" y="90" width="200" height="14" fill="#222"/>'
                    '<text x="100" y="100" font-size="10" fill="#fff">solid</text>')
    assert 'text-fill-dark' not in kinds(l1.check(g))


def test_l1_frame_containment(tmp_path):
    g = G(tmp_path, '<text x="0.5" y="100" font-size="10">EDGE</text>')
    assert 'text-frame' in kinds(l1.check(g))
    g = G(tmp_path, '<text x="20" y="100" font-size="10">EDGE</text>')
    assert 'text-frame' not in kinds(l1.check(g))


def test_l1_descender_ink_touch(tmp_path):
    """Ink, not the box: 'gp' descends below the 0.16 em box bottom, so a rule 1 pt under it is close."""
    y = 100 + 1.6 + 1.0
    g = G(tmp_path, f'<text x="100" y="100" font-size="10">gp</text>'
                    f'<line x1="60" y1="{y}" x2="200" y2="{y}" stroke="#999" stroke-width="0.5"/>')
    h = [x for x in l1.check(g) if x.kind.startswith('text-stroke')]
    assert h and 0.1 < h[0].dist < 0.5
    g = G(tmp_path, f'<text x="100" y="100" font-size="10">AB</text>'
                    f'<line x1="60" y1="{y}" x2="200" y2="{y}" stroke="#999" stroke-width="0.5"/>')
    assert not kinds(l1.check(g))


# ---- L2 flags ---------------------------------------------------------------------------------
L2_LINE = '2"-FW-1111'
L2_LINE_A = escape(L2_LINE)


@pytest.mark.parametrize('off,fail', [(1.2, True), (0.8, False)])
def test_l2_port(tmp_path, off, fail):
    f, P = flag('A', 500, 200, caption=('Fire water', 'to 2'))
    port_x, port_y = P[0][0], (P[0][1] + P[4][1]) / 2
    body = f + f'<polyline points="300,{port_y} {port_x - off},{port_y}" {PIPE} data-line="{L2_LINE_A}"/>'
    ctx = ctx_for(tmp_path, rows=[row('A', L2_LINE, '1', '2')])
    g = G(tmp_path, body, ctx=ctx)
    assert ('port-open' in kinds(l2.check(g, ctx))) == fail


def test_l2_body_over_and_caption(tmp_path):
    f, P = flag('A', 500, 200, caption=('Fire water', 'to 3'))
    port_y = (P[0][1] + P[4][1]) / 2
    body = f + (f'<polyline points="300,{port_y} 500,{port_y}" {PIPE} data-line="{L2_LINE_A}"/>'
                f'<polyline points="510,150 510,260" {PIPE} data-line="1-1/2&quot;-CWS-3105"/>')
    ctx = ctx_for(tmp_path, rows=[row('A', L2_LINE, '1', '2')])
    k = kinds(l2.check(G(tmp_path, body, ctx=ctx), ctx))
    assert 'body-over' in k and 'caption' in k


def test_l2_clean_flag(tmp_path):
    f, P = flag('A', 967, 200, caption=('Fire water', 'to 2'))  # tip on the view edge
    port_y = (P[0][1] + P[4][1]) / 2
    body = f + f'<polyline points="300,{port_y} 967,{port_y}" {PIPE} data-line="{L2_LINE_A}"/>'
    ctx = ctx_for(tmp_path, rows=[row('A', L2_LINE, '1', '2')])
    assert not kinds(l2.check(G(tmp_path, body, ctx=ctx), ctx))


# ---- L3 line ends -----------------------------------------------------------------------------
def test_l3_open_end(tmp_path):
    g = G(tmp_path, '<circle cx="300" cy="200" r="10" fill="#fff" stroke="#000" stroke-width="1.2"/>'
                    f'<polyline points="100,200 290,200" {PIPE}/>')
    assert len([x for x in l3.check(g) if x.kind == 'open-end']) == 1  # the left end only
    g = G(tmp_path, '<circle cx="300" cy="200" r="10" fill="#fff" stroke="#000" stroke-width="1.2"/>'
                    '<circle cx="100" cy="200" r="10" fill="#fff" stroke="#000" stroke-width="1.2"/>'
                    f'<polyline points="110,200 290,200" {PIPE}/>')
    assert not l3.check(g)


def test_l3_cut_end_needs_flag(tmp_path):
    g = G(tmp_path, '<circle cx="300" cy="200" r="10" fill="#fff" stroke="#000" stroke-width="1.2"/>'
                    f'<polyline points="290,200 1200,200" {PIPE}/>')
    assert kinds(l3.check(g)) == ['cut-noflag']


# ---- L4 every cut connection has its flag pair -------------------------------------------------
def _l4_ctx(tmp, with_row=True, sheet='1>2', to_sheet='2'):
    e = edge(edge_id='C-1001', line_no=L2_LINE, from_tag='P-1101', to_tag='V-2101', service='FW',
             **{'class': 'process'}, kind='pipe', sheet=sheet, flag='A' if with_row else '')
    rows = [row('A', L2_LINE, '1', '2', edges=['C-1001'], phrase='Fire water')] if with_row else []
    return ctx_for(tmp, rows=rows, edges=[e], assignment={'P-1101': '1', 'V-2101': to_sheet})


def _l4_sheet(tmp, ctx, sheet, mate, end, x):
    f, P = flag('A', x, 200, caption=('Fire water', f'to {mate}'), line=L2_LINE, edge='C-1001', end=end, mate=mate)
    return G(tmp, f, sheet=sheet, ctx=ctx)


def test_l4_no_row(tmp_path):
    ctx = _l4_ctx(tmp_path, with_row=False)
    g1 = G(tmp_path, '', sheet='1', ctx=ctx)
    g2 = G(tmp_path, '', sheet='2', ctx=ctx)
    assert 'no-row' in kinds(l4.check_all(ctx, {'1': g1, '2': g2}))


def test_l4_pair_drawn(tmp_path):
    ctx = _l4_ctx(tmp_path)
    g1 = _l4_sheet(tmp_path, ctx, '1', '2', 'a', 500)
    g2 = _l4_sheet(tmp_path, ctx, '2', '1', 'b', 500)
    h = l4.check_all(ctx, {'1': g1, '2': g2})
    assert not {'no-row', 'flag-missing', 'wrong-pair', 'extra-row'} & set(kinds(h))
    g2 = G(tmp_path, '', sheet='2', ctx=ctx)
    assert 'flag-missing' in kinds(l4.check_all(ctx, {'1': g1, '2': g2}))


def test_l4_flag_on_same_sheet_line(tmp_path):
    ctx = _l4_ctx(tmp_path, with_row=False, sheet='1', to_sheet='1')
    g1 = _l4_sheet(tmp_path, ctx, '1', '2', 'a', 500)
    assert 'flag-same-sheet' in kinds(l4.check_all(ctx, {'1': g1}))


# ---- L5 straddle and view gaps ------------------------------------------------------------------
def test_l5_text_straddle(tmp_path):
    assert 'text-straddle' in kinds(l5.check(G(tmp_path, '<text x="985" y="100" font-size="10">CUTLABEL</text>')))
    assert not l5.check(G(tmp_path, '<text x="900" y="100" font-size="10">LABEL</text>'))


def test_l5_symbol_straddle(tmp_path):
    assert 'symbol-straddle' in kinds(l5.check(G(tmp_path, '<circle cx="995" cy="300" r="12" fill="#fff" stroke="#000"/>')))


def _two_views(tmp, gap, x=100.0, y0=100.0, w=400.0, h=200.0, sheet='1'):
    y1 = y0 + h + gap
    body = (f'<svg xmlns="http://www.w3.org/2000/svg" width="2448pt" height="1584pt" viewBox="0 0 2448 1584">'
            f'<defs><clipPath id="clip-va" clipPathUnits="userSpaceOnUse"><rect x="0" y="0" width="{w}" height="{h}"/></clipPath>'
            f'<clipPath id="clip-vb" clipPathUnits="userSpaceOnUse"><rect x="0" y="0" width="{w}" height="{h}"/></clipPath></defs>'
            f'<g transform="translate({x},{y0})" data-view="va" clip-path="url(#clip-va)"></g>'
            f'<g transform="translate({x},{y1})" data-view="vb" clip-path="url(#clip-vb)"></g></svg>')
    return SheetGeom.from_path(write(tmp, sheet, body), sheet, ctx_for(tmp))


@pytest.mark.parametrize('gap,fail', [(12.0, True), (18.0, False)])
def test_l5_view_gap(tmp_path, gap, fail):
    h = [x for x in l5.check(_two_views(tmp_path, gap)) if x.kind == 'view-gap' and x.other == 'va|vb']
    assert bool(h) == fail
    if fail:
        assert abs(h[0].dist - 12.0) < 1e-6


@pytest.mark.parametrize('gap,fail', [(12.0, True), (18.0, False)])
def test_l5_view_gap_title_block(tmp_path, gap, fail):
    w, h, x = 200.0, 80.0, 1900.0
    y0 = TITLE_BLOCK_D.y - h - gap
    body = (f'<svg xmlns="http://www.w3.org/2000/svg" width="2448pt" height="1584pt" viewBox="0 0 2448 1584">'
            f'<defs><clipPath id="clip-v" clipPathUnits="userSpaceOnUse"><rect x="0" y="0" width="{w}" height="{h}"/>'
            f'</clipPath></defs><g transform="translate({x},{y0})" data-view="v" clip-path="url(#clip-v)"></g></svg>')
    g = SheetGeom.from_path(write(tmp_path, '1', body), '1', ctx_for(tmp_path))
    hits = [x for x in l5.check(g) if x.kind == 'view-gap' and x.other == 'title-block']
    assert bool(hits) == fail
    if fail:
        assert abs(hits[0].dist - 12.0) < 1e-6


def test_l5_view_gap_frame(tmp_path):
    body = ('<svg xmlns="http://www.w3.org/2000/svg" width="2448pt" height="1584pt" viewBox="0 0 2448 1584">'
            '<defs><clipPath id="clip-v" clipPathUnits="userSpaceOnUse"><rect x="0" y="0" width="200" height="80"/>'
            '</clipPath></defs><g transform="translate(20,100)" data-view="v" clip-path="url(#clip-v)"></g></svg>')
    g = SheetGeom.from_path(write(tmp_path, '1', body), '1', ctx_for(tmp_path))
    h = [x for x in l5.check(g) if x.kind == 'view-gap' and x.other == 'frame']
    assert h and h[0].label == 'v'


# ---- L5 orphan segments --------------------------------------------------------------------------
CWR = '1-1/2"-CWR-3106'
CWS = '1-1/2"-CWS-3105'
CWR_A = CWR.replace('"', '&quot;')
CWS_A = CWS.replace('"', '&quot;')
UTIL = 'fill="none" stroke="#a3adb8" stroke-width="1.8" stroke-dasharray="14,3,2,3,2,3" data-role="pipe" data-kind="utility"'


def _orphan_ctx(tmp):
    edges = [
        edge(edge_id='C-3106', line_no=CWR, from_tag='FSL-3105', to_tag='E-3101', **{'class': 'utility'},
             sheet='2>3', flag='C'),
        edge(edge_id='C-3105', line_no=CWS, from_tag='E-3102', to_tag='P-3103', **{'class': 'utility'},
             sheet='3>2', flag='B'),
        edge(edge_id='C-2106', line_no='2"-PW-2106', from_tag='E-2101', to_tag='XV-2102', **{'class': 'process'},
             sheet='2', flag=''),
    ]
    rows = [row('C', CWR, '2', '3', edges=['C-3106'], phrase='Cooling water return'),
            row('B', CWS, '3', '2', edges=['C-3105'], phrase='Cooling water supply')]
    return ctx_for(tmp, rows=rows, edges=edges, process=('1', '2', '3'),
                   assignment={'FSL-3105': '2', 'E-3101': '3', 'E-3102': '3', 'P-3103': '2', 'E-2101': '2', 'XV-2102': '2'})


def test_l5_orphan_segment_flag_stub(tmp_path):
    """A short stub at flag C with neither of its terminals drawn on this sheet."""
    ctx = _orphan_ctx(tmp_path)
    f, _ = flag('C', 1806, 168.8, caption=('Cooling water return', 'to 3'), line=CWR, edge='C-3106')
    body = f + f'<polyline points="1798.0,176.8 1806.0,176.8" {UTIL} data-line="{CWR_A}" data-edge="C-3106"/>'
    hits = [h for h in l5.check(Gpage(tmp_path, body, '2', ctx), ctx) if h.kind == 'orphan-segment']
    assert any(h.label == CWR for h in hits), hits


def test_l5_orphan_segment_unflagged(tmp_path):
    ctx = _orphan_ctx(tmp_path)
    body = f'<polyline points="1798.0,302.8 1843.4,302.8" {UTIL} data-line="{CWS_A}" data-edge="C-3105"/>'
    hits = [h for h in l5.check(Gpage(tmp_path, body, '2', ctx), ctx) if h.kind == 'orphan-segment']
    assert any(h.label == CWS for h in hits), hits


def test_l5_orphan_segment_connected_ok(tmp_path):
    ctx = _orphan_ctx(tmp_path)
    f, _ = flag('C', 1806, 168.8, caption=('Cooling water return', 'to 3'), line=CWR, edge='C-3106')
    body = (f + '<circle cx="1700" cy="176.8" r="12" fill="#fff" stroke="#000" data-role="symbol" data-tag="FSL-3105"/>'
            '<text x="1700" y="174" font-size="8" text-anchor="middle" font-weight="bold" data-role="tag-part" data-owner="FSL-3105">FSL</text>'
            '<text x="1700" y="184" font-size="8" text-anchor="middle" data-role="tag-part" data-owner="FSL-3105">3105</text>'
            f'<polyline points="1712.0,176.8 1806.0,176.8" {UTIL} data-line="{CWR_A}" data-edge="C-3106"/>')
    hits = [h for h in l5.check(Gpage(tmp_path, body, '2', ctx), ctx) if h.kind == 'orphan-segment' and h.label == CWR]
    assert hits == []


def test_l5_orphan_segment_both_ends_drawn_ok(tmp_path):
    ctx = _orphan_ctx(tmp_path)
    body = ('<rect x="200" y="200" width="40" height="30" fill="#fff" stroke="#000" data-tag="E-2101" data-role="symbol"/>'
            '<polygon points="400,210 412,215 400,220" fill="#fff" stroke="#000" data-tag="XV-2102" data-role="symbol"/>'
            '<polyline points="240,215 400,215" fill="none" stroke="#46166e" stroke-width="1.6" data-role="pipe" '
            'data-kind="process" data-line="2&quot;-PW-2106" data-edge="C-2106"/>')
    hits = [h for h in l5.check(Gpage(tmp_path, body, '2', ctx), ctx) if h.kind == 'orphan-segment']
    assert [h for h in hits if h.label == '2"-PW-2106'] == []


# ---- L6 z-order -------------------------------------------------------------------------------
def test_l6_text_hidden(tmp_path):
    g = G(tmp_path, '<text x="100" y="100" font-size="10">HIDDEN</text><rect x="95" y="85" width="60" height="25" fill="#fff" stroke="#000"/>')
    assert 'text-hidden' in kinds(l6.check(g))
    g = G(tmp_path, '<rect x="95" y="85" width="60" height="25" fill="#fff" stroke="#000"/><text x="100" y="100" font-size="10">SHOWN</text>')
    assert 'text-hidden' not in kinds(l6.check(g))


def test_l6_line_through_box(tmp_path):
    g = G(tmp_path, f'<polyline points="100,300 400,300" {PIPE}/>'
                    '<rect x="200" y="280" width="60" height="40" fill="#fff" stroke="#000"/>')
    assert 'line-hidden' in kinds(l6.check(g))
    g = G(tmp_path, f'<polyline points="100,300 230,300" {PIPE}/>'
                    '<rect x="200" y="280" width="60" height="40" fill="#fff" stroke="#000"/>')
    assert 'line-hidden' not in kinds(l6.check(g))  # ends inside the body: not hidden


# ---- L7 leaders -------------------------------------------------------------------------------
@pytest.mark.parametrize('off,fail', [(2.0, True), (0.5, False)])
def test_l7_end_on_target(tmp_path, off, fail):
    body = ('<circle cx="300" cy="300" r="12" fill="#fff" stroke="#000" stroke-width="1.3" data-role="symbol" data-tag="PT-1101"/>'
            '<text x="200" y="250" font-size="8" data-role="label" data-owner="PT-1101">NOTE 1</text>'
            f'<line x1="232" y1="252" x2="{300 - 12 - off}" y2="300" stroke="#000" stroke-width="0.7" '
            'data-role="label-leader" data-owner="PT-1101" data-target="PT-1101"/>')
    assert ('end-target' in kinds(l7.check(G(tmp_path, body)))) == fail


def test_l7_too_long_and_through_text(tmp_path):
    body = ('<circle cx="400" cy="300" r="12" fill="#fff" stroke="#000" data-role="symbol" data-tag="PT-1102"/>'
            '<text x="200" y="250" font-size="8" data-role="label" data-owner="PT-1102">NOTE 2</text>'
            '<text x="290" y="282" font-size="8">OTHER</text>'
            '<line x1="232" y1="252" x2="388" y2="300" stroke="#000" stroke-width="0.7" '
            'data-role="label-leader" data-owner="PT-1102" data-target="PT-1102"/>')
    k = kinds(l7.check(G(tmp_path, body)))
    assert 'too-long' in k and 'through-text' in k


# ---- L8 glyph padding -------------------------------------------------------------------------
def test_l8_flag_letter(tmp_path):
    f, _ = flag('WW', 500, 200)
    assert 'pad-flag' in kinds(l8.check(G(tmp_path, f.replace('font-size="9"', 'font-size="16"'))))
    assert 'pad-flag' not in kinds(l8.check(G(tmp_path, f)))


def test_l8_hex_offcentre(tmp_path):
    hexpts = '300,290 309,295 309,305 300,310 291,305 291,295'
    g = G(tmp_path, f'<polygon points="{hexpts}" fill="#fff" stroke="#000"/><text x="303" y="304" font-size="8" text-anchor="middle">9</text>')
    assert 'offcentre-hex' in kinds(l8.check(g))
    g = G(tmp_path, f'<polygon points="{hexpts}" fill="#fff" stroke="#000"/><text x="300" y="302.9" font-size="8" text-anchor="middle">9</text>')
    assert 'offcentre-hex' not in kinds(l8.check(g))


_HEX = ('<polygon points="1241,753.18 1227.5,772.38 1200.5,772.38 1187,753.18 1200.5,733.98 1227.5,733.98" '
        'fill="#fff" stroke="#0040a0" stroke-width="1.3" data-tag="TSHH-2148" data-role="symbol"/>')
_TP_IN = ('<text x="1214.0" y="749.18" font-size="9.0" text-anchor="middle" font-weight="bold" fill="#000" '
          'data-owner="TSHH-2148" data-role="tag-part">TSHH</text>'
          '<text x="1214.00" y="762.18" font-size="8.6" text-anchor="middle" fill="#000" '
          'data-owner="TSHH-2148" data-role="tag-part">2148</text>')
_TP_OUT = ('<text x="1260.629" y="747.086" font-size="9.0" text-anchor="middle" font-weight="bold" fill="#000" '
           'data-owner="TSHH-2148" data-role="tag-part">TSHH</text>'
           '<text x="1260.629" y="760.086" font-size="8.6" text-anchor="middle" fill="#000" '
           'data-owner="TSHH-2148" data-role="tag-part">2148</text>')
_NOTE = ('<text x="1228.824" y="781.132" font-size="8.6" text-anchor="start" fill="#000" '
         'data-owner="TSHH-2148" data-role="label">trip &gt; 450 K</text>')


def test_l8_hex_tag_out(tmp_path):
    labels = {h.label for h in l8.check(Gpage(tmp_path, _HEX + _TP_OUT + _NOTE)) if h.kind == 'hex-tag-out'}
    assert 'TSHH' in labels and '2148' in labels
    assert 'trip > 450 K' not in labels


def test_l8_hex_tag_stays_in(tmp_path):
    assert [h for h in l8.check(Gpage(tmp_path, _HEX + _TP_IN + _NOTE)) if h.kind == 'hex-tag-out'] == []


# ---- L9 banned text ---------------------------------------------------------------------------
@pytest.mark.parametrize('s,kind', [('decided 2026-11-02', 'iso-date'), ('agreed by email', 'ruling'),
                                    ('PROPOSED team call', 'ruling'),
                                    ('memo 1Y5EgkjLKiQynfOSCLdcNiFwmhlOzdo__xEbvUM4zQ08', 'drive-id'),
                                    ('basis@42236f76', 'hash'), ('at 07:48 UTC', 'time')])
def test_l9_patterns(tmp_path, s, kind):
    assert kind in kinds(l9.check(G(tmp_path, f'<text x="100" y="100" font-size="8">{s}</text>')))


@pytest.mark.parametrize('s', ['ratio 1:1', 'XV-2102', 'A to 2', '10 kVA, 3-ph'])
def test_l9_clean(tmp_path, s):
    assert not l9.check(G(tmp_path, f'<text x="100" y="100" font-size="8">{s}</text>'))


def test_l9_wrapped_stack(tmp_path):
    g = G(tmp_path, '<text x="100" y="100" font-size="8">adopted at</text><text x="100" y="110" font-size="8">the review today</text>')
    assert 'ruling' in kinds(l9.check(g))


def test_l9_title_block_exempt(tmp_path):
    page = '<g data-role="title-block"><text x="1900" y="1450" font-size="8">DRAFT, 2026-11-27</text></g>'
    g = SheetGeom.from_path(write(tmp_path, '1', HEAD_PAGE + TAIL.replace('{page}', page)), '1', ctx_for(tmp_path))
    assert not l9.check(g)


# ---- runner -----------------------------------------------------------------------------------
def test_run_sorted_and_deduped(tmp_path):
    ctx = _l4_ctx(tmp_path)
    write(tmp_path, '1', svg('<text x="100" y="100" font-size="8">decided 2026-11-02</text>', sheet='1'))
    write(tmp_path, '2', svg('<text x="100" y="100" font-size="8">at 07:48 UTC</text>', sheet='2'))
    hits = run(ctx)
    assert hits == sorted(hits, key=lambda h: (h.sheet, h.rule, h.key))
    assert len({h.key for h in hits}) == len(hits)
    assert {h.rule for h in hits} <= set(RULES)
    assert any(h.rule == 'L9' and h.sheet == '1' for h in hits)
    assert any(h.rule == 'L4' and h.kind == 'flag-missing' for h in hits)
    only = run(ctx, sheets=['2'], rules=('L9',))
    assert {h.sheet for h in only} == {'2'} and {h.rule for h in only} == {'L9'}
