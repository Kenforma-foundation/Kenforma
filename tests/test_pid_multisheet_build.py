# SPDX-License-Identifier: AGPL-3.0-only
"""End-to-end drawing-set build of examples/pid/utility_skid.

Runs ``build_set`` (and the ``build-set`` CLI) on a copy of the example and
checks every gate: detail sheets C17 = C24 = L1-L9 = 0 at 8 pt or more, the
overview C17 = C24 = 0 at 4 pt or more, completeness, exactly flags A-D,
determinism, and that the committed generated/ files match a rebuild.
"""

from __future__ import annotations

import shutil
from pathlib import Path

import pytest

pytest.importorskip('yaml')
pytest.importorskip('networkx')
pytest.importorskip('shapely')
pytest.importorskip('fontTools')
pytest.importorskip('cairosvg')

from kenforma.pid.model import load_project  # noqa: E402

REPO = Path(__file__).resolve().parent.parent
PASS = REPO / 'examples' / 'pid' / 'utility_skid' / 'passes' / 'pass-01'
AUTO_HOME = {'FE-1101': '1', 'FT-1101': '1', 'XV-2101': '2', 'V-3104': '3', 'V-3105': '3', 'V-3107': '3'}
FLAG_LINES = {'A': '2"-FW-1111', 'B': '1-1/2"-CWS-3105', 'C': '1-1/2"-CWR-3106', 'D': '1/2"-IA-3110'}
# Rebuilt bytes that must equal the committed generated/ files. The PDF is left
# out because its bytes depend on the installed cairo version.
NOT_PINNED = {'drawing_set.pdf'}


@pytest.fixture(scope='module', autouse=True)
def _without_pydexpi():
    """The committed generated/ set is the build without pyDEXPI (DEXPI_SKIPPED.txt).

    pyDEXPI writes random object ids, so dexpi.xml is never byte-stable; the
    real export is covered in test_pid_multisheet_dexpi.py.
    """
    import kenforma.pid.dexpi as dexpi

    with pytest.MonkeyPatch.context() as mp:
        mp.setattr(dexpi, 'pydexpi_available', lambda: False)
        yield


def _copy_pass(dest: Path) -> Path:
    target = dest / 'pass-01'
    shutil.copytree(PASS / 'source', target / 'source')
    return target


def _md5sums(pass_dir: Path) -> dict[str, str]:
    out = {}
    for line in (pass_dir / 'generated' / 'MD5SUMS').read_text(encoding='utf-8').splitlines():
        digest, _, name = line.partition('  ')
        out[name] = digest
    return out


@pytest.fixture(scope='module')
def built(tmp_path_factory):
    from kenforma.pid.build_set import build_set

    pass_dir = _copy_pass(tmp_path_factory.mktemp('set'))
    return pass_dir, build_set(pass_dir)


def test_build_set_gates_all_pass(built):
    _pass_dir, report = built
    assert report.sheets == ['1', '2', '3', 'OV']
    for sid in ('1', '2', '3'):
        g = report.gates[sid]
        assert (g.c17, g.c24) == (0, 0), sid
        assert not any(g.rules.values()), (sid, g.rules)
        assert report.font_floor[sid] >= 8.0
    ov = report.gates['OV']
    assert (ov.c17, ov.c24) == (0, 0)
    assert report.font_floor['OV'] >= 4.0
    assert report.completeness_ok
    assert report.ok, report.lines()


def test_build_set_flags_and_assignment(built):
    import json

    from kenforma.pid.drawing_set import load_offsheet_flags

    pass_dir, report = built
    gen = pass_dir / 'generated'
    flags = load_offsheet_flags(gen / 'offsheet_flags.yaml')
    assert {f.letter: f.line for f in flags} == FLAG_LINES
    assert report.flags == ['A', 'B', 'C', 'D']
    assignment = json.loads((gen / 'assignment.json').read_text(encoding='utf-8'))
    for tag, sheet in AUTO_HOME.items():
        assert assignment[tag] == sheet, tag


def test_build_set_outputs_are_relative_and_listed(built):
    pass_dir, _report = built
    gen = pass_dir / 'generated'
    for name in ('line_list.csv', 'valve_list.csv', 'instrument_list.csv', 'drawing_set.pdf',
                 'layout_report.json', 'build_report.txt', 'sheets/DEMO-0001_sheetOV.svg'):
        assert (gen / name).is_file(), name
    assert (gen / 'line_list.csv').read_text(encoding='utf-8').splitlines()[0].endswith(',sheet')
    for path in gen.rglob('*'):
        if path.is_file() and path.suffix in {'.svg', '.csv', '.md', '.json', '.yaml', '.txt'}:
            text = path.read_text(encoding='utf-8')
            assert str(pass_dir) not in text and '/home/' not in text, path.name
    from kenforma.pid.generate import verify_md5sums
    assert verify_md5sums(gen) == []


def test_build_set_is_deterministic_and_matches_committed(built, tmp_path):
    from kenforma.pid.cli import main

    pass_dir, _report = built
    again = _copy_pass(tmp_path)
    assert main(['build-set', str(again)]) == 0
    assert _md5sums(again) == _md5sums(pass_dir)
    committed = PASS / 'generated' / 'MD5SUMS'
    if committed.is_file():
        want = {k: v for k, v in _md5sums(PASS).items() if k not in NOT_PINNED}
        got = {k: v for k, v in _md5sums(again).items() if k not in NOT_PINNED}
        assert got == want


def test_overview_uses_the_given_assignment():
    from kenforma.pid.drawing_set import load_drawing_set
    from kenforma.pid.emit import emit_overview, emit_source
    from kenforma.pid.layoutopt.partition import partition

    ds = load_drawing_set(PASS)
    source = emit_source(ds)
    part = partition(ds, source)
    inferred = emit_overview(ds, 'OV', source, part.flags)
    given = emit_overview(ds, 'OV', source, part.flags, assignment=part.assignment)
    assert given == inferred  # the example's inference agrees with the partition
    moved = dict(part.assignment, **{'XV-2101': '1'})
    assert emit_overview(ds, 'OV', source, part.flags, assignment=moved) != given


def test_pdf_title_does_not_depend_on_file_name(tmp_path):
    from kenforma.pid.emit import write_set_pdf

    svg = ('<svg xmlns="http://www.w3.org/2000/svg" width="72" height="72" viewBox="0 0 72 72">'
           '<rect x="9" y="9" width="20" height="20"/></svg>')
    a, b = tmp_path / 'one.pdf', tmp_path / 'other_name.pdf'
    write_set_pdf([('1', svg)], a, title='Demo set')
    write_set_pdf([('1', svg)], b, title='Demo set')
    assert a.read_bytes() == b.read_bytes()
    assert b'other_name' not in b.read_bytes()


def test_load_project_without_optional_files(tmp_path):
    source = tmp_path / 'p1' / 'source'
    source.mkdir(parents=True)
    (source / 'tags.yaml').write_text(
        'tags:\n- {tag: TK-1001, type: tank, service: water, status: PROPOSED}\n', encoding='utf-8')
    project = load_project(tmp_path / 'p1')
    assert list(project.tags) == ['TK-1001']
    assert project.connections == [] and project.interlocks == [] and project.notes == []
    assert project.changelog == [] and project.retired == []


def test_build_set_on_a_normal_pass_is_not_a_drawing_set():
    from kenforma.pid.build_set import build_set
    from kenforma.pid.errors import PidError

    demo = REPO / 'examples' / 'pid' / 'demo_loop' / 'passes' / 'pass-01'
    with pytest.raises(PidError, match='not a drawing set') as exc:
        build_set(demo)
    message = str(exc.value)
    assert 'drawing_set: true' in message
    assert 'sheets.yaml' in message
    assert 'python -m kenforma.pid build' in message
