# SPDX-License-Identifier: Apache-2.0
"""Multi-sheet P&ID example: the shared fixture loads, checks clean, and the skeleton imports.

The example (examples/pid/utility_skid) is the fixture every drawing-set
ticket codes against, so its counts and expected flag lines are pinned here.
"""

from __future__ import annotations

import fnmatch
import importlib
from pathlib import Path

import pytest

pytest.importorskip('yaml')
pytest.importorskip('networkx')

from kenforma.pid.checks import (  # noqa: E402
    CheckReport,
    check_consistency,
    check_contradictions,
    check_graph,
    check_tag_convention,
)
from kenforma.pid.drawing_set import CONNECTION_CLASSES, load_drawing_set  # noqa: E402
from kenforma.pid.model import load_yaml  # noqa: E402

REPO = Path(__file__).resolve().parent.parent
PASS = REPO / 'examples' / 'pid' / 'utility_skid' / 'passes' / 'pass-01'
OWNERSHIP = REPO / 'docs' / 'pid-multisheet-ownership.yaml'

SKELETON_MODULES = (
    'kenforma.pid.sheetset',
    'kenforma.pid.drawing_set',
    'kenforma.pid.build_set',
    'kenforma.pid.emit',
    'kenforma.pid.emit.p0',
    'kenforma.pid.layoutopt.context',
    'kenforma.pid.layoutopt.scene',
    'kenforma.pid.layoutopt.lrules',
    'kenforma.pid.layoutopt.gates',
    'kenforma.pid.layoutopt.completeness',
    'kenforma.pid.layoutopt.partition',
    'kenforma.pid.layoutopt.labels',
    'kenforma.pid.layoutopt.svgedit',
    'kenforma.pid.layoutopt.partopt',
)


def test_example_loads_as_a_drawing_set():
    ds = load_drawing_set(PASS)
    project = ds.project
    assert len(project.tags) == 77
    assert len(project.connections) == 81
    assert len(project.interlocks) == 4
    assert ds.sheets.ids() == ['1', '2', '3']
    assert ds.sheets.overview_ids() == ['OV']
    assert ds.sheets.number('OV') == ds.sheets.count() == 4
    assert ds.sheets.label('2') == 'SHEET 2 OF 4'
    assert ds.sheets.paper_pt == (2448.0, 1584.0)
    assert ds.sheets.title_block.drawn_by == 'TBD'

    ids = [info.id for info in ds.connections]
    assert len(set(ids)) == len(ids) == len(project.connections)
    assert {info.cls for info in ds.connections} <= CONNECTION_CLASSES
    for edge in project.connections:
        for ref in (edge.from_ref, edge.to_ref):
            assert ref.port in project.tags[ref.tag].ports, ref.key()

    auto = sorted(name for name, info in ds.tags.items() if info.pin is None)
    assert auto == ['FE-1101', 'FT-1101', 'V-3104', 'V-3105', 'V-3107', 'XV-2101']
    pinned = ds.pinned()
    for name, sheet in pinned.items():
        assert name.split('-')[1][0] == sheet, name

    assert ds.flag_pins == {
        '2"-FW-1111': 'A',
        '1-1/2"-CWS-3105': 'B',
        '1-1/2"-CWR-3106': 'C',
        '1/2"-IA-3110': 'D',
    }
    # With FE-1101 on sheet 1, XV-2101 on 2 and V-3104/V-3105/V-3107 on 3,
    # exactly the four pinned lines cross a sheet boundary.
    home = dict(pinned, **{'FE-1101': '1', 'FT-1101': '1', 'XV-2101': '2',
                           'V-3104': '3', 'V-3105': '3', 'V-3107': '3'})
    cut = {e.line_number for e in project.connections if home[e.from_ref.tag] != home[e.to_ref.tag]}
    assert cut == set(ds.flag_pins)

    report = CheckReport()
    check_tag_convention(project, report)
    check_graph(project, report)
    check_consistency(project, None, report)
    check_contradictions(project, report)
    assert report.ok, report.lines()


def test_skeleton_imports():
    for name in SKELETON_MODULES:
        importlib.import_module(name)


def test_every_drawing_set_file_has_exactly_one_owner():
    data = load_yaml(OWNERSHIP)
    owners = data['owners']
    assert sorted(owners) == ['KP-1', 'KP-2', 'KP-3', 'KP-4']
    files: list[str] = []
    for scope in data['scopes']:
        path = REPO / scope
        found = [path] if path.is_file() else sorted(p for p in path.rglob('*') if p.is_file())
        files.extend(
            str(p.relative_to(REPO)) for p in found
            if '__pycache__' not in p.parts and p.suffix != '.pyc'
        )
    files.append(str(Path(__file__).resolve().relative_to(REPO)))
    assert files
    for rel in files:
        hits = [o for o, globs in owners.items() if any(fnmatch.fnmatch(rel, g) for g in globs)]
        assert len(hits) == 1, (rel, hits)
    for rel in data['frozen']:
        assert any(fnmatch.fnmatch(rel, g) for globs in owners.values() for g in globs), rel
