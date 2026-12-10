"""End-to-end build of examples/pid/demo_loop in a temporary directory."""

from __future__ import annotations

import shutil
from pathlib import Path

import pytest

pytest.importorskip('networkx')
pytest.importorskip('yaml')
pytest.importorskip('reportlab')

from kenforma.pid.cycle import build_pass, check_pass, diff_passes, freeze_pass, new_pass
from kenforma.pid.errors import PidError
from kenforma.pid.generate import verify_md5sums
from kenforma.pid.model import FORBIDDEN_DIR_NAMES, load_project

REPO = Path(__file__).resolve().parent.parent
EXAMPLE = REPO / 'examples' / 'pid' / 'demo_loop'


def test_example_tree_is_present():
    assert EXAMPLE.is_dir()
    assert (EXAMPLE / 'passes' / 'pass-01' / 'source' / 'tags.yaml').is_file()
    assert (EXAMPLE / 'patches' / 'pass-02.py').is_file()
    assert (EXAMPLE / 'README.md').is_file()


def test_forbidden_output_dir_names():
    assert 'out' in FORBIDDEN_DIR_NAMES
    assert 'build' in FORBIDDEN_DIR_NAMES
    assert 'dist' in FORBIDDEN_DIR_NAMES
    assert 'target' in FORBIDDEN_DIR_NAMES


def test_end_to_end_demo_loop(tmp_path):
    root = tmp_path / 'demo_loop'
    shutil.copytree(EXAMPLE, root, ignore=shutil.ignore_patterns('generated', 'frozen-outputs', 'pass-02'))
    pass1 = root / 'passes' / 'pass-01'
    report = build_pass(pass1)
    assert report.ok, report.lines()
    generated = pass1 / 'generated'
    assert (generated / 'sheet.pdf').is_file()
    assert (generated / 'line_list.csv').is_file()
    assert (generated / 'line_list.md').is_file()
    assert (generated / 'valve_list.csv').is_file()
    assert (generated / 'instrument_list.csv').is_file()
    assert (generated / 'equipment_list.csv').is_file()
    assert (generated / 'bom.csv').is_file()
    assert (generated / 'cause_and_effect.md').is_file()
    assert (generated / 'CHANGES').is_file()
    assert (generated / 'MD5SUMS').is_file()
    assert verify_md5sums(generated) == []
    check = check_pass(pass1)
    assert check.ok, check.lines()

    pass2 = root / 'passes' / 'pass-02'
    new_pass(pass1, root / 'patches' / 'pass-02.py', pass2)
    report2 = build_pass(pass2)
    assert report2.ok, report2.lines()
    assert verify_md5sums(pass2 / 'generated') == []
    project2 = load_project(pass2)
    assert project2.tags['FI-1001'].status == 'RETIRED'
    assert project2.tags['TI-1002'].live
    assert any(item.tag == 'FI-1001' for item in project2.retired)
    assert project2.changelog[-1].id == '003'
    assert project2.changelog[0].text.startswith('Initial')

    written = diff_passes(pass1, pass2)
    assert any(path.suffix == '.pdf' for path in written)
    assert any(path.suffix == '.png' for path in written)
    for path in written:
        assert path.is_file()
        assert path.stat().st_size > 0

    frozen = freeze_pass(pass2)
    assert (frozen / 'FROZEN.json').is_file()
    assert (frozen / 'sheet.pdf').is_file()
    assert (frozen / 'MD5SUMS').is_file()
    assert frozen.parent.name == 'frozen-outputs'


def test_new_pass_never_overwrites(tmp_path):
    root = tmp_path / 'demo_loop'
    shutil.copytree(EXAMPLE, root, ignore=shutil.ignore_patterns('generated', 'frozen-outputs', 'pass-02'))
    dest = root / 'passes' / 'pass-02'
    new_pass(root / 'passes' / 'pass-01', root / 'patches' / 'pass-02.py', dest)
    with pytest.raises(PidError, match='overwrite'):
        new_pass(root / 'passes' / 'pass-01', root / 'patches' / 'pass-02.py', dest)


def test_refuses_forbidden_folder_name(tmp_path):
    with pytest.raises(PidError, match='refused'):
        build_pass(tmp_path / 'out')
