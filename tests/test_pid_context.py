# SPDX-License-Identifier: AGPL-3.0-only
"""Layout run context built from the example drawing set and a hand assignment."""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path

import pytest

pytest.importorskip('yaml')

from kenforma.pid.drawing_set import Flag, load_drawing_set  # noqa: E402
from kenforma.pid.layoutopt.context import (  # noqa: E402
    EDGE_KEYS,
    FLAG_ROW_KEYS,
    FRAME_D,
    PAGE_D,
    TITLE_BLOCK_D,
    Context,
)
from kenforma.pid.model import RetiredTag  # noqa: E402
from kenforma.pid.sheetset import Box  # noqa: E402

REPO = Path(__file__).resolve().parent.parent
PASS = REPO / 'examples' / 'pid' / 'utility_skid' / 'passes' / 'pass-01'
AUTO_HOME = {'FE-1101': '1', 'FT-1101': '1', 'XV-2101': '2', 'V-3104': '3', 'V-3105': '3', 'V-3107': '3'}
CUT = {
    'C-0028': ('2"-FW-1111', '1>2', 'A'),
    'C-0068': ('1-1/2"-CWS-3105', '3>2', 'B'),
    'C-0069': ('1-1/2"-CWR-3106', '2>3', 'C'),
    'C-0081': ('1/2"-IA-3110', '3>2', 'D'),
}


def _flags() -> list[Flag]:
    return [
        Flag('D', '1/2"-IA-3110', 'INSTRUMENT AIR', ('C-0081',), '3', '2'),
        Flag('A', '2"-FW-1111', 'FILTERED WATER', ('C-0028',), '1', '2'),
        Flag('B', '1-1/2"-CWS-3105', 'COOLING WATER SUPPLY', ('C-0068',), '3', '2'),
        Flag('C', '1-1/2"-CWR-3106', 'COOLING WATER RETURN', ('C-0069',), '2', '3'),
    ]


@pytest.fixture(scope='module')
def ds():
    return load_drawing_set(PASS)


def _home(ds) -> dict[str, str]:
    return dict(ds.pinned(), **AUTO_HOME)


def _build(ds, assignment=None, flags=None, tmp=Path('generated')):
    return Context.build(ds, _home(ds) if assignment is None else assignment,
                         _flags() if flags is None else flags, tmp, 'demo')


def test_context_on_example(ds, tmp_path):
    ctx = _build(ds, tmp=tmp_path)
    assert len(ctx.edges) == 81 and ctx.retired_edges == [] and ctx.retired_tags == set()
    for edge in ctx.edges:
        assert tuple(edge) == EDGE_KEYS
        assert all(isinstance(v, str) for v in edge.values())
    cut = {e['edge_id']: (e['line_no'], e['sheet'], e['flag']) for e in ctx.edges if '>' in e['sheet']}
    assert cut == CUT
    assert all(e['flag'] == '' for e in ctx.edges if '>' not in e['sheet'])
    assert all(e['sheet'] in ('1', '2', '3') for e in ctx.edges if '>' not in e['sheet'])
    assert {e['class'] for e in ctx.edges} >= {'process', 'tap', 'signal', 'utility'}

    assert len(ctx.rows) == 4
    assert [r['letter'] for r in ctx.rows] == ['A', 'B', 'C', 'D']
    assert all(tuple(r) == FLAG_ROW_KEYS and isinstance(r['edges'], list) for r in ctx.rows)
    assert ctx.by_letter['A']['line'] == '2"-FW-1111'
    assert ctx.by_letter['B']['line'] == '1-1/2"-CWS-3105'
    assert ctx.by_letter['C']['line'] == '1-1/2"-CWR-3106'
    assert ctx.by_letter['D']['line'] == '1/2"-IA-3110'

    assert ctx.process_sheets == ('1', '2', '3')
    assert ctx.overview_sheets == ('OV',) and ctx.text_sheets == ()
    assert ctx.is_process('2') and not ctx.is_process('OV')
    assert ctx.register_tags == set(ds.project.tags) and len(ctx.register_tags) == 77
    assert ctx.equipment_tags >= {'TK-1101', 'P-2101', 'HX-2101'}
    assert all(ds.project.tags[t].type in {'tank', 'vessel', 'pump', 'heat_exchanger', 'compressor',
                                           'exchanger', 'filter', 'mixer', 'receiver', 'cooler'}
               for t in ctx.equipment_tags)
    assert ctx.assignment == _home(ds)
    assert ctx.sheet_of_tag('XV-2101') == '2' and ctx.sheet_of_tag('NOPE-0001') is None
    assert ctx.sheet_svg('2') == tmp_path / 'sheets' / 'demo_sheet2.svg'

    assert ctx.page == PAGE_D == Box(0.0, 0.0, 2448.0, 1584.0)
    assert ctx.frame == FRAME_D == Box(36.0, 36.0, 2376.0, 1512.0)
    assert ctx.title_block == TITLE_BLOCK_D == Box(1836.0, 1404.0, 576.0, 144.0)
    assert ctx.keepouts == (TITLE_BLOCK_D,)


def test_context_is_deterministic(ds):
    a = _build(ds)
    b = _build(ds, assignment=dict(reversed(list(_home(ds).items()))), flags=list(reversed(_flags())))
    assert a == b


def test_terminals_fall_back_to_their_pin(ds):
    home = _home(ds)
    terminals = sorted(t.tag for t in ds.project.tags.values() if t.type in ('off_sheet', 'atmosphere'))
    assert len(terminals) == 7
    for tag in terminals:
        home.pop(tag)
    ctx = _build(ds, assignment=home)
    assert ctx.assignment == _home(ds)


def test_flag_letter_by_line_when_edges_absent(ds):
    flags = [replace(f, edges=()) for f in _flags()]
    ctx = _build(ds, flags=flags)
    assert {e['edge_id']: e['flag'] for e in ctx.edges if e['flag']} == {k: v[2] for k, v in CUT.items()}


def test_cut_without_flag_has_empty_letter(ds):
    ctx = _build(ds, flags=[f for f in _flags() if f.letter != 'D'])
    assert {e['edge_id'] for e in ctx.edges if '>' in e['sheet'] and not e['flag']} == {'C-0081'}


def test_missing_tag_raises(ds):
    home = _home(ds)
    del home['XV-2101']
    del home['FE-1101']
    with pytest.raises(ValueError) as err:
        _build(ds, assignment=home)
    assert 'FE-1101' in str(err.value) and 'XV-2101' in str(err.value)


def test_wrong_pin_raises(ds):
    home = dict(_home(ds), **{'TK-1101': '2'})
    with pytest.raises(ValueError, match='TK-1101: pinned to sheet'):
        _build(ds, assignment=home)


def test_overview_assignment_raises(ds):
    home = dict(_home(ds), **{'XV-2101': 'OV'})
    with pytest.raises(ValueError, match='XV-2101: assigned to .OV., which is not a process sheet'):
        _build(ds, assignment=home)


def test_unknown_tag_raises(ds):
    home = dict(_home(ds), **{'ZZ-9999': '1'})
    with pytest.raises(ValueError, match='ZZ-9999: assigned but not a live tag'):
        _build(ds, assignment=home)


def test_retired_tags_split_edges(ds):
    retired = replace(ds, project=ds.project.copy())
    retired.project.retired.append(RetiredTag('FT-1101', '1101', 'FT', 'pass-01', 'test'))
    home = _home(ds)
    del home['FT-1101']
    ctx = _build(retired, assignment=home)
    assert 'FT-1101' in ctx.retired_tags and 'FT-1101' not in ctx.register_tags
    dead = {e['edge_id'] for e in ctx.retired_edges}
    assert dead and all('FT-1101' in (e['from_tag'], e['to_tag']) for e in ctx.retired_edges)
    assert len(ctx.edges) + len(dead) == 81
    assert not any('FT-1101' in (e['from_tag'], e['to_tag']) for e in ctx.edges)


def test_portrait_geometry(ds):
    sheets = replace(ds.sheets, orientation='portrait')
    ctx = _build(replace(ds, sheets=sheets))
    assert ctx.page == Box(0.0, 0.0, 1584.0, 2448.0)
    assert ctx.frame == Box(36.0, 36.0, 1512.0, 2376.0)
    assert ctx.title_block == Box(972.0, 2268.0, 576.0, 144.0)
    assert ctx.keepouts == (ctx.title_block,)
