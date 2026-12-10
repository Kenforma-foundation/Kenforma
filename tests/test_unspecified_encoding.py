"""ci/check_unspecified_encoding.py — the #3320 stay-fixed gate.

Ruff PLW1514 is preview-only and misses variable receivers. The AST
walk in ci/ is what ci.yml's secret-scan job runs. Owned by QA; stdlib
plus pytest. The live kenforma/, ci/, tests/, and scripts/ trees must
stay clean.
"""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

import pytest
import yaml


REPO = Path(__file__).resolve().parent.parent
SCRIPT = REPO / 'ci' / 'check_unspecified_encoding.py'
CI = REPO / '.github' / 'workflows' / 'ci.yml'

_spec = importlib.util.spec_from_file_location('check_unspecified_encoding', SCRIPT)
check = importlib.util.module_from_spec(_spec)
sys.modules['check_unspecified_encoding'] = check
_spec.loader.exec_module(check)


def test_default_roots_cover_tests_and_scripts():
    assert check.DEFAULT_ROOTS == ('kenforma', 'ci', 'tests', 'scripts')


def test_live_product_trees_are_clean():
    assert check.scan_roots(REPO, list(check.DEFAULT_ROOTS)) == []
    assert check.main(['--root', str(REPO)]) == 0


def test_read_text_without_encoding_is_a_finding():
    source = 'from pathlib import Path\nPath("a").read_text()\n'
    assert check.findings_in_source(source) == ['2:0: read_text']


def test_read_text_with_utf8_is_clean():
    source = 'from pathlib import Path\nPath("a").read_text(encoding="utf-8")\n'
    assert check.findings_in_source(source) == []


def test_write_text_without_encoding_is_a_finding():
    source = 'p.write_text("x")\n'
    assert check.findings_in_source(source) == ['1:0: write_text']


def test_write_text_positional_encoding_is_clean():
    source = 'p.write_text("x", "utf-8")\n'
    assert check.findings_in_source(source) == []


def test_read_text_errors_only_is_a_finding():
    source = 'p.read_text(errors="replace")\n'
    assert check.findings_in_source(source) == ['1:0: read_text']


def test_open_text_without_encoding_is_a_finding():
    source = 'open("a", "r")\n'
    assert check.findings_in_source(source) == ['1:0: open']


def test_open_binary_is_clean():
    source = 'open("a", "rb")\nopen("a", mode="wb")\n'
    assert check.findings_in_source(source) == []


def test_path_open_binary_is_clean():
    source = 'path.open("rb")\npath.open("wb")\nPath("a").open(mode="ab")\n'
    assert check.findings_in_source(source) == []


def test_path_open_text_without_encoding_is_a_finding():
    source = 'path.open("w")\npath.open()\n'
    assert check.findings_in_source(source) == ['1:0: open', '2:0: open']


def test_image_open_is_clean():
    source = (
        'Image.open(png_path)\n'
        'PIL.Image.open(png_path)\n'
        'Image.open("sheet.png")\n'
    )
    assert check.findings_in_source(source) == []


def test_io_open_path_is_a_finding():
    assert check.findings_in_source('io.open("a.txt")\n') == ['1:0: open']


def test_codecs_open_path_is_a_finding():
    assert check.findings_in_source('codecs.open("a.txt")\n') == ['1:0: open']


def test_os_open_is_clean():
    source = 'import os\nos.open("a", os.O_RDONLY)\n'
    assert check.findings_in_source(source) == []


def test_encoding_none_is_a_finding():
    source = 'p.read_text(encoding=None)\n'
    assert check.findings_in_source(source) == ['1:0: read_text']


def test_wrapped_path_chain_is_a_finding():
    source = (
        '(root / "kenforma" / "export" / "step.py")'
        '.read_text()\n'
    )
    assert any(item.endswith('read_text') for item in check.findings_in_source(source))


def test_scan_file_reports_the_relative_path(tmp_path):
    target = tmp_path / 'kenforma' / 'sample.py'
    target.parent.mkdir()
    target.write_text('Path("a").read_text()\n', encoding='utf-8')
    found = check.scan_file(target, tmp_path)
    assert found == ['kenforma/sample.py:1:0: read_text']


def test_main_exits_1_on_a_finding(tmp_path, capsys):
    target = tmp_path / 'kenforma'
    target.mkdir()
    (target / 'bad.py').write_text('open("a")\n', encoding='utf-8')
    assert check.main(['--root', str(tmp_path), 'kenforma']) == 1
    out = capsys.readouterr().out
    assert 'FAIL kenforma/bad.py:1:0: open' in out


def test_main_exits_2_when_a_root_is_missing(tmp_path, capsys):
    assert check.main(['--root', str(tmp_path), 'missing']) == 2
    assert 'error:' in capsys.readouterr().err


def test_ci_yml_runs_the_check_in_the_secret_scan_job():
    doc = yaml.safe_load(CI.read_text(encoding='utf-8'))
    secrets = doc['jobs']['secrets']
    found = [
        step for step in secrets['steps']
        if 'ci/check_unspecified_encoding.py' in str(step.get('run', ''))
    ]
    assert len(found) == 1
    run = str(found[0]['run']).strip()
    assert run == (
        '"$RUNNER_TEMP/kf-python/bin/python3" ci/check_unspecified_encoding.py'
    )
    assert found[0].get('name') == 'Unspecified text encoding'
    names = [step.get('name') for step in secrets['steps']]
    assert names.index('Unspecified text encoding') > names.index('Tracked file size')
    assert 'continue-on-error' not in found[0]
