# SPDX-License-Identifier: Apache-2.0
"""Drawing-set format: off-sheet flag files round-trip, and connection classes derive."""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path

import pytest

pytest.importorskip('yaml')

from kenforma.pid.drawing_set import (  # noqa: E402
    CONNECTION_CLASSES,
    NEW_INSTRUMENT_TYPES,
    Flag,
    derive_class,
    load_drawing_set,
    load_offsheet_flags,
    write_offsheet_flags,
)
from kenforma.pid.errors import PidError  # noqa: E402
from kenforma.pid.model import INSTRUMENT_TYPES, Connection, PortRef, Tag  # noqa: E402

REPO = Path(__file__).resolve().parent.parent
PASS = REPO / 'examples' / 'pid' / 'utility_skid' / 'passes' / 'pass-01'

FLAGS = [
    Flag('D', '1/2"-IA-3110', 'INSTRUMENT AIR', ('C-0080',), '3', '1'),
    Flag('A', '2"-FW-1111', 'FILTERED WATER', ('C-0010', 'C-0011'), '1', '2'),
    Flag('C', '1-1/2"-CWR-3106', 'COOLING WATER RETURN', ('C-0061',), '2', '3'),
    Flag('B', '1-1/2"-CWS-3105', 'COOLING WATER SUPPLY', ('C-0060',), '3', '2'),
]


def test_flags_round_trip_sorted_and_byte_stable(tmp_path):
    path = tmp_path / 'generated' / 'offsheet_flags.yaml'
    write_offsheet_flags(path, FLAGS)
    first = path.read_bytes()
    loaded = load_offsheet_flags(path)
    assert [f.letter for f in loaded] == ['A', 'B', 'C', 'D']
    assert loaded == sorted(FLAGS, key=lambda f: f.letter)
    write_offsheet_flags(path, list(reversed(loaded)))
    assert path.read_bytes() == first
    text = first.decode('utf-8')
    assert text.startswith('flags:\n- letter: A\n  line: ')
    assert "edges: C-0010; C-0011\n" in text
    assert '  a:\n    sheet: \'1\'\n  b:\n    sheet: \'2\'\n' in text


def test_flag_row_shape_matches_to_dict(tmp_path):
    path = tmp_path / 'offsheet_flags.yaml'
    write_offsheet_flags(path, FLAGS[:1])
    from kenforma.pid.model import load_yaml

    assert load_yaml(path) == {'flags': [FLAGS[0].to_dict()]}


def test_flags_empty_and_missing(tmp_path):
    path = tmp_path / 'offsheet_flags.yaml'
    assert load_offsheet_flags(path) == []
    write_offsheet_flags(path, [])
    assert path.read_text(encoding='utf-8') == 'flags: []\n'
    assert load_offsheet_flags(path) == []


def test_duplicate_flag_letters_refused(tmp_path):
    path = tmp_path / 'offsheet_flags.yaml'
    with pytest.raises(PidError):
        write_offsheet_flags(path, [FLAGS[0], replace(FLAGS[1], letter='D')])
    path.write_text(
        'flags:\n- {letter: A, line: x, edges: C-0001}\n- {letter: A, line: y, edges: C-0002}\n',
        encoding='utf-8',
    )
    with pytest.raises(PidError):
        load_offsheet_flags(path)


def _with_edge(project, kind: str, to_type: str):
    project = project.copy()
    project.tags['XX-9001'] = Tag('XX-9001', 'pipe_item', '', '', '', '', 'PROPOSED', 'ASSUMED', ('a',))
    project.tags['XX-9002'] = Tag('XX-9002', to_type, '', '', '', '', 'PROPOSED', 'ASSUMED', ('a',))
    project.connections.append(Connection(
        PortRef('XX-9001', 'a'), PortRef('XX-9002', 'a'), '', '', '', 'L-9001', kind=kind,
    ))
    return project, len(project.connections) - 1


def test_derive_class_covers_every_derived_class():
    project = load_drawing_set(PASS).project
    seen = set()
    for kind, to_type, want in (
        ('signal', 'pressure_transmitter', 'signal'),
        ('process', 'pressure_transmitter', 'tap'),
        ('process', 'level_transmitter', 'tap'),
        ('process', 'tank', 'process'),
        ('process', 'filter', 'process'),
    ):
        p, index = _with_edge(project, kind, to_type)
        got = derive_class(p, index)
        assert got == want, (kind, to_type, got)
        seen.add(got)
    for t in sorted(INSTRUMENT_TYPES | NEW_INSTRUMENT_TYPES):
        p, index = _with_edge(project, 'process', t)
        assert derive_class(p, index) == 'tap', t
    assert seen == {'signal', 'tap', 'process'}
    assert seen <= CONNECTION_CLASSES


def test_example_explicit_classes_are_valid():
    ds = load_drawing_set(PASS)
    classes = {info.cls for info in ds.connections}
    assert classes <= CONNECTION_CLASSES
    assert {'process', 'signal'} <= classes


def test_a_normal_pass_is_not_a_drawing_set():
    demo = REPO / 'examples' / 'pid' / 'demo_loop' / 'passes' / 'pass-01'
    ds = load_drawing_set(demo)
    assert ds.sheets is None
    assert ds.project.title


def test_drawing_set_flag_without_sheets_yaml_is_not_a_drawing_set(tmp_path):
    source = tmp_path / 'pass-01' / 'source'
    source.mkdir(parents=True)
    (source / 'project.yaml').write_text(
        'pass_id: pass-01\ntitle: Flag only\nsheet: P-001\ndrawing_set: true\n',
        encoding='utf-8',
    )
    (source / 'tags.yaml').write_text(
        'tags:\n- {tag: TK-1001, type: tank, service: water, status: PROPOSED}\n',
        encoding='utf-8',
    )
    ds = load_drawing_set(tmp_path / 'pass-01')
    assert ds.sheets is None
