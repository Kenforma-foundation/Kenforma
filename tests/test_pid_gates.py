# SPDX-License-Identifier: AGPL-3.0-only
"""C17 / C24 gates and run_gates on the hand-made P0 fixtures."""

from __future__ import annotations

import shutil
from pathlib import Path

import pytest

pytest.importorskip('shapely')
pytest.importorskip('fontTools')

from kenforma.pid.layoutopt.context import EDGE_KEYS, Context
from kenforma.pid.layoutopt.gates import GateResult, c17_count, c24_inspect, font_min, list_svg_sheets, run_gates

FX = Path(__file__).parent / 'pid_fixtures' / 'p0'
FW = '2"-FW-1111'
FW2 = '2"-FW-1112'


def _edge(**kw):
    e = {k: '' for k in EDGE_KEYS}
    e.update(kw)
    return e


def fixture_ctx(tmp: Path) -> Context:
    (tmp / 'sheets').mkdir(parents=True, exist_ok=True)
    for s in ('1', '2', 'OV'):
        shutil.copy(FX / f'PID_sheet{s}.svg', tmp / 'sheets')
    edges = [_edge(edge_id='C-1001', line_no=FW, from_tag='V-1101', to_tag='P-1102', sheet='1', **{'class': 'process'}),
             _edge(edge_id='C-1002', line_no=FW2, from_tag='P-1102', to_tag='V-2101', sheet='1>2', flag='A',
                   **{'class': 'process'})]
    rows = [{'letter': 'A', 'line': FW2, 'phrase': 'Fire water', 'edges': ['C-1002'], 'a': '1', 'b': '2'}]
    asg = {'V-1101': '1', 'P-1102': '1', 'V-2101': '2'}
    return Context(gen_dir=tmp, stem='PID', edges=edges, retired_edges=[], retired_tags=set(), rows=rows,
                   by_letter={'A': rows[0]}, assignment=asg, process_sheets=('1', '2'), overview_sheets=('OV',),
                   register_tags=set(asg), equipment_tags=set(asg))


def read(name: str) -> str:
    return (FX / name).read_text(encoding='utf-8')


def test_c17_clean_fixture_is_zero():
    for s in ('1', '2', 'OV'):
        n, det = c17_count(read(f'PID_sheet{s}.svg'), s)
        assert n == 0, det['pairs']
        assert det['pairs'] == [] and det['n_text'] > 0


def test_c17_exact_count_on_known_overlaps():
    n, det = c17_count(read('c17_dirty.svg'), '1')
    assert n == 3
    assert det['by'] == {'dup': 1, 'text-text': 1, 'text-line': 1, 'text-box': 0, 'text-circle': 0}
    pairs = det['pairs']
    assert len(pairs) == n
    for p in pairs:
        assert {'a', 'b', 'bbox'} <= set(p)
        assert len(p['bbox']) == 4 and p['bbox'][0] <= p['bbox'][2] and p['bbox'][1] <= p['bbox'][3]
    got = {(p['kind'], p['a'], p['b']) for p in pairs}
    assert ('text-text', 'LABEL ONE', 'LABEL TWO') in got
    assert ('dup', 'TWICE', 'TWICE') in got
    assert any(k == 'text-line' and a == 'CROSSED' and FW2 in b for k, a, b in got)


def test_c17_deterministic():
    a = c17_count(read('c17_dirty.svg'), '1')
    b = c17_count(read('c17_dirty.svg'), '1')
    assert a == b


def test_c17_unparsable_is_none():
    n, det = c17_count('<svg', '1')
    assert n is None and det['error'] and det['pairs'] == []


def test_c17_text_circle_and_own_symbol_exempt():
    base = read('PID_sheet1.svg')
    # another tag text across the pump bubble outline: counted; the pump's own tag-part inside it: not
    bad = base.replace('</g>\n<g data-role="title-block">',
                       '<text x="690" y="483" font-size="8" data-role="label">CROSS</text>\n</g>\n<g data-role="title-block">')
    n, det = c17_count(bad, '1')
    assert n == 1 and det['by']['text-circle'] == 1
    own = base.replace('</g>\n<g data-role="title-block">',
                       '<text x="700" y="503" font-size="8" text-anchor="middle" data-role="tag-part" '
                       'data-owner="P-1102">P</text>\n</g>\n<g data-role="title-block">')
    assert c17_count(own, '1')[0] == 0


def test_c24_clean_and_opaque_over():
    assert c24_inspect(read('PID_sheet1.svg'), '1') == []
    hits = c24_inspect(read('c24_cover.svg'), '1')
    assert [(h['kind'], h['text']) for h in hits] == [('text-fill', 'UNDER')]
    assert hits[0]['sheet'] == '1' and len(hits[0]['bbox']) == 4


def test_c24_symbol_covered():
    base = read('PID_sheet1.svg')
    svg = base.replace('</g>\n<g data-role="title-block">',
                       '<rect x="690" y="490" width="30" height="30" fill="#eee" stroke="none" data-role="box"/>\n'
                       '</g>\n<g data-role="title-block">')
    assert 'cover' in {h['kind'] for h in c24_inspect(svg, '1')}


def test_run_gates_clean(tmp_path):
    ctx = fixture_ctx(tmp_path)
    for s in ('1', '2', 'OV'):
        r = run_gates(ctx.sheet_svg(s), s, ctx)
        assert isinstance(r, GateResult)
        assert r.sheet == s
        assert set(r.rules) == {f'L{i}' for i in range(1, 10)}
        assert r.clean, (r.c17, r.c24, r.hits)


def test_run_gates_dirty(tmp_path):
    ctx = fixture_ctx(tmp_path)
    p = ctx.sheet_svg('1')
    p.write_text(read('c17_dirty.svg'), encoding='utf-8')
    r = run_gates(p, '1', ctx)
    assert r.c17 == 3 and r.c24 == 1 and not r.clean
    assert r.rules['L1'] > 0
    assert all(h['sheet'] == '1' for h in r.hits)


def test_run_gates_flag_missing_on_mate(tmp_path):
    ctx = fixture_ctx(tmp_path)
    s2 = ctx.sheet_svg('2')
    text = s2.read_text(encoding='utf-8')
    start = text.index('<g data-line=')
    end = text.index('</g>', start) + len('</g>')
    s2.write_text(text[:start] + text[end:], encoding='utf-8')
    r = run_gates(s2, '2', ctx)
    assert r.rules['L4'] >= 1 and not r.clean


def test_font_min_and_list_sheets(tmp_path):
    assert font_min(read('PID_sheet1.svg'), 8.0, '1') == []
    small = font_min(read('PID_sheet1.svg'), 9.5, '1')
    assert small and all(x['size'] < 9.5 for x in small)
    fixture_ctx(tmp_path)
    assert [s for s, _ in list_svg_sheets(tmp_path / 'sheets', 'PID')] == ['1', '2', 'OV']
