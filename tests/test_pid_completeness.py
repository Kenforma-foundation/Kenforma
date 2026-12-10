# SPDX-License-Identifier: AGPL-3.0-only
"""Completeness: model versus drawing on the hand-made P0 fixture set."""

from __future__ import annotations

import shutil
from pathlib import Path

from kenforma.pid.layoutopt.completeness import CompletenessReport, completeness, read_sheet
from kenforma.pid.layoutopt.context import EDGE_KEYS, Context

FX = Path(__file__).parent / 'pid_fixtures' / 'p0'
FW = '2"-FW-1111'
FW2 = '2"-FW-1112'
TB = '</g>\n<g data-role="title-block">'


def _edge(**kw):
    e = {k: '' for k in EDGE_KEYS}
    e.update(kw)
    return e


def make(tmp: Path) -> Context:
    (tmp / 'sheets').mkdir(parents=True, exist_ok=True)
    for s in ('1', '2', 'OV'):
        shutil.copy(FX / f'PID_sheet{s}.svg', tmp / 'sheets')
    edges = [_edge(edge_id='C-1001', line_no=FW, from_tag='V-1101', to_tag='P-1102', sheet='1', **{'class': 'process'}),
             _edge(edge_id='C-1002', line_no=FW2, from_tag='P-1102', to_tag='V-2101', sheet='1>2', flag='A',
                   **{'class': 'process'})]
    rows = [{'letter': 'A', 'line': FW2, 'phrase': 'Fire water', 'edges': ['C-1002'], 'a': '1', 'b': '2'}]
    asg = {'V-1101': '1', 'P-1102': '1', 'V-2101': '2'}
    return Context(gen_dir=tmp, stem='PID', edges=edges, retired_edges=[], retired_tags={'XV-1199'}, rows=rows,
                   by_letter={'A': rows[0]}, assignment=asg, process_sheets=('1', '2'), overview_sheets=('OV',),
                   register_tags=set(asg), equipment_tags=set(asg))


def edit(ctx: Context, sheet: str, old: str, new: str) -> None:
    p = ctx.sheet_svg(sheet)
    text = p.read_text(encoding='utf-8')
    assert old in text
    p.write_text(text.replace(old, new, 1), encoding='utf-8')


def test_clean_set_is_ok(tmp_path):
    rep = completeness(None, make(tmp_path))
    assert isinstance(rep, CompletenessReport)
    assert rep.ok, rep


def test_missing_on_home_and_overview(tmp_path):
    ctx = make(tmp_path)
    edit(ctx, '2', '<text x="680" y="505" font-size="10" text-anchor="middle" font-weight="bold" data-role="tag" '
                   'data-tag="V-2101">V-2101</text>', '')
    edit(ctx, '2', ' data-tag="V-2101"', '')
    edit(ctx, 'OV', '<text x="200" y="200" font-size="10" data-role="tag" data-tag="V-1101">V-1101</text>', '')
    rep = completeness(None, ctx)
    assert ('V-2101', '2') in rep.missing and ('V-1101', 'OV') in rep.missing
    assert not rep.ok


def test_missing_sheet_file(tmp_path):
    ctx = make(tmp_path)
    ctx.sheet_svg('OV').unlink()
    assert ('sheet OV', 'OV') in completeness(None, ctx).missing


def test_extra_tag(tmp_path):
    ctx = make(tmp_path)
    edit(ctx, '1', TB, '<text x="900" y="900" font-size="8" data-role="label">see XV-9999</text>\n'
                       '<text x="900" y="920" font-size="8" data-role="label">XV-1199 removed</text>\n' + TB)
    rep = completeness(None, ctx)
    assert rep.extra == [('XV-9999', '1')]  # the retired tag is not extra


def test_wrong_sheet(tmp_path):
    ctx = make(tmp_path)
    edit(ctx, '2', TB, '<circle cx="900" cy="900" r="20" fill="#fff" stroke="#000" data-role="symbol" '
                       'data-tag="P-1102"/>\n' + TB)
    rep = completeness(None, ctx)
    assert rep.wrong_sheet == [('P-1102', '2', '1')]


def test_text_mention_is_not_wrong_sheet(tmp_path):
    ctx = make(tmp_path)
    edit(ctx, '2', TB, '<text x="900" y="900" font-size="8" data-role="label">from P-1102</text>\n' + TB)
    assert completeness(None, ctx).ok


def test_line_missing(tmp_path):
    ctx = make(tmp_path)
    edit(ctx, '1', ' data-line="2&quot;-FW-1111"', '')
    edit(ctx, '1', '>2&quot;-FW-1111<', '>FW LINE<')
    assert completeness(None, ctx).lines_missing == [FW]


def test_unpaired_flag(tmp_path):
    ctx = make(tmp_path)
    p = ctx.sheet_svg('2')
    text = p.read_text(encoding='utf-8')
    start = text.index('<g data-line=')
    end = text.index('</g>', start) + len('</g>')
    p.write_text(text[:start] + text[end:], encoding='utf-8')
    assert completeness(None, ctx).flags_unpaired == ['A']


def test_flag_wrong_mate(tmp_path):
    ctx = make(tmp_path)
    edit(ctx, '2', 'data-mate="1"', 'data-mate="3"')
    assert completeness(None, ctx).flags_unpaired == ['A']


def test_flag_on_same_sheet_line(tmp_path):
    ctx = make(tmp_path)
    edit(ctx, '1', TB, '<polygon points="900,900 924,900 933,908 924,916 900,916" fill="#fff" stroke="#000" '
                       'data-role="offsheet-flag" data-flag="B" data-end="a" data-mate="2" '
                       'data-line="2&quot;-FW-1111" data-edge="C-1001"/>\n' + TB)
    assert completeness(None, ctx).flags_unpaired == ['B']


def test_cut_edge_without_row(tmp_path):
    ctx = make(tmp_path)
    ctx.rows.clear()
    ctx.by_letter.clear()
    assert 'A' in completeness(None, ctx).flags_unpaired


def test_read_sheet_skips_title_block():
    d = read_sheet((FX / 'PID_sheet1.svg').read_text(encoding='utf-8'))
    assert {'V-1101', 'P-1102'} <= d.tags
    assert 'REV A' not in d.texts
    assert [f['flag'] for f in d.flags] == ['A']
