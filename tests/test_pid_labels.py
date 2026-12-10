# SPDX-License-Identifier: AGPL-3.0-only
"""Label placer on hand-made P0 sheets, with a C17 stand-in injected for gates.c17_count."""

from __future__ import annotations

import csv
import importlib.util
import io
import re
from pathlib import Path

import pytest

pytest.importorskip('shapely')
pytest.importorskip('scipy')

from shapely.geometry import box  # noqa: E402

from kenforma.pid.layoutopt import gates, labels, svgedit  # noqa: E402
from kenforma.pid.layoutopt.context import Context  # noqa: E402
from kenforma.pid.layoutopt.labels import geom  # noqa: E402
from kenforma.pid.sheetset import Box  # noqa: E402

FIX = Path(__file__).resolve().parent / 'pid_fixtures' / 'labels'
SHEETS = ('overlap', 'keepout', 'clean')


def _shim():
    spec = importlib.util.spec_from_file_location('pid_labels_c17_shim', FIX / 'c17_shim.py')
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


SHIM = _shim()


@pytest.fixture(autouse=True)
def c17(monkeypatch):
    monkeypatch.setattr(gates, 'c17_count', SHIM.c17_count)
    return SHIM.c17_count


def _ctx(tmp_path: Path, keepouts=None) -> Context:
    kw = {} if keepouts is None else {'keepouts': tuple(keepouts)}
    return Context(gen_dir=tmp_path, stem='demo', edges=[], retired_edges=[], retired_tags=set(), rows=[],
                   by_letter={}, assignment={}, process_sheets=('1',), overview_sheets=('OV',), **kw)


def _svg(name: str) -> str:
    return (FIX / f'{name}_sheet.svg').read_text(encoding='utf-8')


def _changed(before: str, after: str) -> set[tuple[str, int]]:
    a, b = svgedit.index(before), svgedit.index(after)
    assert set(a) == set(b)
    return {k for k in a if before[slice(*a[k])] != after[slice(*b[k])]}


def test_place_lowers_c17_on_the_overlap_fixtures(tmp_path):
    for name in ('overlap', 'keepout'):
        svg = _svg(name)
        n0, _ = SHIM.c17_count(svg, '1')
        out = labels.place(svg, '1', _ctx(tmp_path))
        n1, d1 = SHIM.c17_count(out, '1')
        assert n1 < n0, name
    # the overlap sheet keeps only the locked loop number touching its bubble
    out = labels.place(_svg('overlap'), '1', _ctx(tmp_path))
    assert [(p['a'], p['b']) for p in SHIM.c17_count(out, '1')[1]['pairs']] == [('1101', 'symbol')]


def test_place_never_raises_c17_and_leaves_a_clean_sheet_alone(tmp_path):
    for name in SHEETS:
        svg = _svg(name)
        out = labels.place(svg, '1', _ctx(tmp_path))
        assert SHIM.c17_count(out, '1')[0] <= SHIM.c17_count(svg, '1')[0]
    clean = _svg('clean')
    assert labels.place(clean, '1', _ctx(tmp_path)) == clean


def test_only_label_and_leader_start_tags_change(tmp_path):
    for name in SHEETS:
        svg = _svg(name)
        out = labels.place(svg, '1', _ctx(tmp_path))
        assert svgedit.counts(out) == svgedit.counts(svg)
        idx = svgedit.index(svg)
        for key in _changed(svg, out):
            tag = svg[slice(*idx[key])]
            role = svgedit.get_attr(tag, 'data-role')
            if key[0] in ('text', 'tspan'):
                assert role in ('tag', 'label'), tag
            else:
                assert key[0] in ('line', 'polyline') and role in ('leader', 'label-leader'), tag
        # nothing outside the start tags changes
        strip = re.compile(r'<[A-Za-z][^>]*>')
        assert strip.sub('', svg) == strip.sub('', out)


def test_halo_copies_and_leaders_move_with_their_label(tmp_path):
    svg = _svg('overlap')
    out = labels.place(svg, '1', _ctx(tmp_path))
    texts = re.findall(r'<text [^>]*>V-1101</text>', out)
    assert len(texts) == 2
    xy = {re.search(r' x="([^"]+)" y="([^"]+)"', t).groups() for t in texts}
    assert len(xy) == 1 and xy != {('492', '403')}
    changed = _changed(svg, out)
    leader = [k for k in changed if k[0] == 'line' and 'data-role="leader"' in svg[slice(*svgedit.index(svg)[k])]]
    assert leader, 'the leadered tank label moved its leader'
    tag = out[slice(*svgedit.index(out)[leader[0]])]
    assert 'x2="1222" y2="480"' in tag  # the target end stays on the tank


def test_place_is_deterministic_and_writes_sorted_placements(tmp_path):
    a_dir, b_dir = tmp_path / 'a', tmp_path / 'b'
    a = labels.place(_svg('overlap'), '1', _ctx(tmp_path), out_dir=a_dir)
    b = labels.place(_svg('overlap'), '1', _ctx(tmp_path), out_dir=b_dir)
    assert a == b
    ca = (a_dir / 'placements_1.csv').read_text(encoding='utf-8')
    assert ca == (b_dir / 'placements_1.csv').read_text(encoding='utf-8')
    rows = list(csv.reader(io.StringIO(ca)))
    assert rows[0] == ['sheet', 'owner', 'text', 'dx', 'dy', 'leader', 'cost']
    body = rows[1:]
    assert len(body) == len(labels.last_stats['placements']) == 7
    assert [r[1:3] for r in body] == sorted(r[1:3] for r in body)
    assert {r[0] for r in body} == {'1'}
    assert [r[5] for r in body].count('yes') == 1


def _moved_boxes(before: str, after: str):
    old = {(it.name, it.nth): it for it in geom.read(before).items if it.kind == 'text'}
    for it in geom.read(after).items:
        if it.kind == 'text' and (it.x, it.y) != (old[(it.name, it.nth)].x, old[(it.name, it.nth)].y):
            yield it


def test_nothing_is_placed_in_the_keepouts(tmp_path):
    svg = _svg('keepout')
    ctx = _ctx(tmp_path)
    out = labels.place(svg, '1', ctx)
    moved = list(_moved_boxes(svg, out))
    assert moved
    for it in moved:
        for k in ctx.keepouts:
            assert not it.geom.intersects(box(*k.bounds())), it.text
    # block the escape the labels took: they must not go there either
    extra = Box(1850.0, 1340.0, 160.0, 50.0)
    ctx2 = _ctx(tmp_path, keepouts=list(ctx.keepouts) + [extra])
    out2 = labels.place(svg, '1', ctx2)
    assert SHIM.c17_count(out2, '1')[0] <= SHIM.c17_count(svg, '1')[0]
    for it in _moved_boxes(svg, out2):
        for k in ctx2.keepouts:
            assert not it.geom.intersects(box(*k.bounds())), it.text


def test_guard_rejects_moves_the_gate_dislikes(tmp_path, monkeypatch):
    svg = _svg('overlap')
    base_n, base_d = SHIM.c17_count(svg, '1')

    def hostile(text, sheet_id=''):
        n, d = SHIM.c17_count(text, sheet_id)
        if text == svg:
            return n, d
        extra = [{'a': 'moved', 'b': 'gate', 'bbox': [0.0, 0.0, 2448.0, 1584.0]}]
        return n + 10, {'pairs': d['pairs'] + extra, 'by': d['by']}

    monkeypatch.setattr(gates, 'c17_count', hostile)
    out = labels.place(svg, '1', _ctx(tmp_path))
    assert out == svg
    assert hostile(out, '1')[0] == base_n


def test_uninspectable_sheet_is_returned_unchanged(tmp_path, monkeypatch):
    monkeypatch.setattr(gates, 'c17_count', lambda svg, sheet_id='': (None, {}))
    svg = _svg('overlap')
    assert labels.place(svg, '1', _ctx(tmp_path)) == svg


def test_reader_measures_text_with_dejavu_widths():
    it = next(i for i in geom.read(_svg('clean')).items if i.kind == 'text' and i.text == 'V-1101')
    x0, y0, x1, y1 = it.geom.bounds
    assert x0 == pytest.approx(492.0)
    assert 20.0 < x1 - x0 < 35.0
    assert y1 - y0 == pytest.approx(8.0)
    assert it.role == 'tag' and it.owner == 'V-1101'
