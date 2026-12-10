# SPDX-License-Identifier: AGPL-3.0-only
"""Sheet partitioner: synthetic graphs (pins, determinism, ILP gap, capacity) and the example skid.

The example has no emitter yet, so ``_source`` builds a hand ``SourceDrawing``:
pinned tags on a grid in one block per sheet, and each auto tag drawn beside
the item the whole-system drawing places it next to.
"""

from __future__ import annotations

import dataclasses
from pathlib import Path

import pytest

pytest.importorskip('yaml')
pytest.importorskip('networkx')
pytest.importorskip('scipy')

from kenforma.pid.drawing_set import load_drawing_set  # noqa: E402
from kenforma.pid.emit.types import SourceDrawing  # noqa: E402
from kenforma.pid.errors import PidError  # noqa: E402
from kenforma.pid.layoutopt.partition import graph_from_drawing_set, partition  # noqa: E402
from kenforma.pid.layoutopt.partopt import synth  # noqa: E402
from kenforma.pid.layoutopt.partopt.ilp import solve_ilp  # noqa: E402
from kenforma.pid.layoutopt.partopt.problem import build_problem  # noqa: E402
from kenforma.pid.layoutopt.partopt.propose import heuristic, tag_assignment  # noqa: E402
from kenforma.pid.layoutopt.partopt.state import State  # noqa: E402
from kenforma.pid.sheetset import Box  # noqa: E402

REPO = Path(__file__).resolve().parent.parent
PASS = REPO / 'examples' / 'pid' / 'utility_skid' / 'passes' / 'pass-01'

# auto tag -> the item it is drawn beside in the hand source drawing
BESIDE = {
    'FE-1101': 'V-1110',
    'FT-1101': 'V-1110',
    'XV-2101': 'TK-2101',
    'V-3104': 'FI-3101',
    'V-3105': 'TK-3101',
    'V-3107': 'PCV-3101',
}
EXPECTED_FLAGS = [
    ('A', '2"-FW-1111', '1', '2'),
    ('B', '1-1/2"-CWS-3105', '3', '2'),
    ('C', '1-1/2"-CWR-3106', '2', '3'),
    ('D', '1/2"-IA-3110', '3', '2'),
]
EXPECTED_AUTO = {'FE-1101': '1', 'FT-1101': '1', 'XV-2101': '2', 'V-3104': '3', 'V-3105': '3', 'V-3107': '3'}


def _source(ds, routed: bool = False) -> SourceDrawing:
    x0 = {'1': 0.0, '2': 1400.0, '3': 2800.0}
    by_sheet: dict[str, list[str]] = {}
    for name, info in sorted(ds.tags.items()):
        if info.pin is not None:
            by_sheet.setdefault(info.pin, []).append(name)
    pos = {}
    for sheet, names in by_sheet.items():
        for k, name in enumerate(names):
            pos[name] = (x0[sheet] + 100.0 + 150.0 * (k % 6), 100.0 + 150.0 * (k // 6))
    for k, (name, near) in enumerate(sorted(BESIDE.items())):
        pos[name] = (pos[near][0] + 45.0 + 10.0 * k, pos[near][1] + 45.0)
    footprints = {name: Box(p[0] - 24.0, p[1] - 24.0, 48.0, 48.0) for name, p in pos.items()}
    routes = {}
    if routed:
        for info in ds.connections:
            conn = ds.project.connections[info.index]
            a, b = pos[conn.from_ref.tag], pos[conn.to_ref.tag]
            routes[info.id] = [a, (b[0], a[1]), b]
    return SourceDrawing(svg='', width=4400.0, height=1600.0, positions=pos, footprints=footprints, routes=routes)


@pytest.fixture(scope='module')
def ds():
    return load_drawing_set(PASS)


@pytest.fixture(scope='module')
def result(ds):
    return partition(ds, _source(ds))


# ---------------------------------------------------------------- example
def test_example_gives_exactly_the_four_flag_pairs(result):
    got = [(f.letter, f.line, f.a, f.b) for f in result.flags]
    assert got == EXPECTED_FLAGS
    assert [f.edges for f in result.flags] == [('C-0028',), ('C-0068',), ('C-0069',), ('C-0081',)]
    assert [f.phrase for f in result.flags] == ['filtered water', 'cooling water', 'cooling water', 'instrument air']


def test_example_auto_assignments_and_pins(ds, result):
    assert {t: result.assignment[t] for t in EXPECTED_AUTO} == EXPECTED_AUTO
    assert set(result.assignment) == set(ds.project.tags)
    for name, sheet in ds.pinned().items():
        assert result.assignment[name] == sheet, name
    # the home map of the shared example test
    home = dict(ds.pinned(), **EXPECTED_AUTO)
    assert result.assignment == home


def test_example_cut_lines_are_the_flag_lines(ds, result):
    a = result.assignment
    cut = {e.line_number for e in ds.project.connections if a[e.from_ref.tag] != a[e.to_ref.tag]}
    assert cut == {f.line for f in result.flags}
    assert result.stats['flag_pairs'] == 4
    assert result.stats['cut_signals'] == 0


def test_example_capacity_and_stats(result):
    st = result.stats
    assert st['feasible']
    for load, cap in zip(st['load_pt2'], st['capacity_pt2']):
        assert load <= cap
    assert st['tags_per_sheet'] == {'1': 28, '2': 24, '3': 25}
    assert st['free_supernodes'] == 6


def test_example_is_deterministic(ds, result):
    again = partition(ds, _source(ds))
    assert again.assignment == result.assignment
    assert again.flags == result.flags
    assert again.stats == result.stats


def test_example_routed_source_gives_the_same_partition(ds, result):
    routed = partition(ds, _source(ds, routed=True))
    assert routed.assignment == result.assignment
    assert routed.flags == result.flags


def test_letters_follow_lowest_connection_id_when_not_pinned(ds):
    src = _source(ds)
    free = partition(dataclasses.replace(ds, flag_pins={}), src)
    assert [(f.letter, f.line) for f in free.flags] == [(x[0], x[1]) for x in EXPECTED_FLAGS]
    one = partition(dataclasses.replace(ds, flag_pins={'1/2"-IA-3110': 'A'}), src)
    assert [(f.letter, f.line) for f in one.flags] == [
        ('A', '1/2"-IA-3110'), ('B', '2"-FW-1111'), ('C', '1-1/2"-CWS-3105'), ('D', '1-1/2"-CWR-3106'),
    ]
    # a pinned letter is never reissued to another line
    skip = partition(dataclasses.replace(ds, flag_pins={'2"-FW-1111': 'B'}), src)
    assert [(f.letter, f.line) for f in skip.flags] == [
        ('A', '1-1/2"-CWS-3105'), ('B', '2"-FW-1111'), ('C', '1-1/2"-CWR-3106'), ('D', '1/2"-IA-3110'),
    ]


def test_graph_from_drawing_set(ds):
    g = graph_from_drawing_set(ds, _source(ds))
    assert len(g.nodes) == 77
    assert len(g.edges) == 81
    assert g.sheets == ['1', '2', '3']
    assert len(g.zones) == 71
    assert g.nodes['FE-1101'].pin is None and g.nodes['FE-1101'].cur == '1'
    assert g.nodes['TK-2101'].area == pytest.approx(48.0 * 48.0)


def test_partition_pin_conflicting_with_a_tag_pin_is_an_error(ds):
    part = dataclasses.replace(ds.sheets.partition, pins={'TK-2101': '1'})
    bad = dataclasses.replace(ds, sheets=dataclasses.replace(ds.sheets, partition=part))
    with pytest.raises(PidError):
        partition(bad, _source(ds))


# ---------------------------------------------------------------- synthetic
@pytest.mark.parametrize('seed', [1, 2, 3, 4])
def test_synthetic_pins_honoured_and_deterministic(seed):
    g = synth.random_graph(seed)
    cfg = synth.cfg(g.sheets)
    pb = build_problem(g, cfg)
    (_, st), _ = heuristic(pb, ils_iters=10, seed=seed)
    tags = tag_assignment(pb, st.a)
    for t, n in g.nodes.items():
        if n.pin is not None:
            assert tags[t] == n.pin
    pb2 = build_problem(synth.random_graph(seed), synth.cfg(g.sheets))
    (_, st2), rec2 = heuristic(pb2, ils_iters=10, seed=seed)
    assert st2.a == st.a
    assert st2.breakdown() == st.breakdown()


@pytest.mark.parametrize('seed, capped', [(11, False), (12, False), (13, False), (7, True), (10, True)])
def test_synthetic_heuristic_within_one_percent_of_ilp(seed, capped):
    g = synth.random_graph(seed, n=18 if not capped else 21)
    total = sum(n.area for n in g.nodes.values())
    cap = [total / 3 * 1.08] * 3 if capped else None
    cfg = synth.cfg(g.sheets, gamma_len=0.0 if capped else 1.0, locality=0.0, cap=cap, flag=50.0 if capped else 10.0)
    pb = build_problem(g, cfg)
    (_, st), _ = heuristic(pb, ils_iters=20, seed=seed)
    exact = solve_ilp(pb, time_limit=60.0)
    assert exact['status'] == 0, exact['message']
    ref = State(pb, exact['assign']).objective()
    assert ref == pytest.approx(exact['obj'], rel=1e-6, abs=1e-6)
    assert st.objective() <= ref * 1.01 + 1e-9


def test_synthetic_capacity_is_respected():
    g = synth.random_graph(7, n=21)
    total = sum(n.area for n in g.nodes.values())
    cap = [total / 3 * 1.08] * 3
    pb = build_problem(g, synth.cfg(g.sheets, cap=cap, flag=50.0))
    (_, st), _ = heuristic(pb, ils_iters=10)
    assert st.feasible()
    assert all(load <= c + 1e-6 for load, c in zip(st.load, cap))
    exact = solve_ilp(pb, time_limit=60.0)
    assert exact['status'] == 0
    assert all(load <= c + 1e-6 for load, c in zip(State(pb, exact['assign']).load, cap))


def test_synthetic_group_lands_on_one_sheet():
    g = synth.random_graph(5)
    members = ['XV-1104', 'XV-1112', 'XV-1120']
    pb = build_problem(g, synth.cfg(g.sheets, groups=[{'name': 'skid', 'tags': members}]))
    (_, st), _ = heuristic(pb, ils_iters=5)
    tags = tag_assignment(pb, st.a)
    assert len({tags[t] for t in members}) == 1


def test_crossing_counts_one_flag_per_shared_trunk():
    # one line, two edges sharing a trunk that crosses the zone boundary once
    nodes = {
        'XV-1101': {'pin': '1', 'pos': (100.0, 100.0)},
        'XV-1102': {'pin': '2', 'pos': (900.0, 100.0)},
        'XV-1103': {'pin': '2', 'pos': (900.0, 300.0)},
    }
    edges = [('C-0001', 'L-1101', 'XV-1101', 'XV-1102', 'process'),
             ('C-0002', 'L-1101', 'XV-1101', 'XV-1103', 'process')]
    zones = [('1', (100.0, 100.0)), ('2', (900.0, 100.0)), ('2', (900.0, 300.0))]
    routes = {'C-0001': [(100.0, 100.0), (900.0, 100.0)],
              'C-0002': [(100.0, 100.0), (600.0, 100.0), (600.0, 300.0), (900.0, 300.0)]}
    g = synth.graph(['1', '2'], nodes, edges, zones=zones, routes=routes)
    pb = build_problem(g, synth.cfg(['1', '2']))
    st = State(pb, pb.cur)
    assert st.flags == 1
    assert st.pairs == 1
