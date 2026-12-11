"""Integration tests for Wave 1 CLI subcommands: export, analyze, diff."""

from __future__ import annotations

import json
from pathlib import Path
import sys
import pytest

from kenforma import runner as kf_runner


PART_REV_A = """# Classification: UNCONTROLLED
from kenforma.units import UnitSystem, mm, degree
from kenforma.part import Part, Material
from kenforma.color import ColorRegistry

part = Part(
    name='cli_bracket',
    units=UnitSystem('mm', 'degree'),
    material=Material.aluminum(),
    registry=ColorRegistry(),
)

@part.sketch(part.XY_plane)
def prof(sk):
    sk.polyline([(0.0 * mm, 0.0 * mm), (60.0 * mm, 0.0 * mm), (60.0 * mm, 40.0 * mm), (0.0 * mm, 40.0 * mm)])
    return sk

part.extrude(prof, depth=10.0 * mm, name='Base')
"""

PART_REV_B = PART_REV_A.replace("depth=10.0 * mm", "depth=16.0 * mm") + """
part.fillet(part.named_face('Base.top'), radius=2.0 * mm, name='TopFillet')
"""


def _invoke_cli(monkeypatch: pytest.MonkeyPatch, argv: list[str], capsys) -> tuple[int, str, str]:
    monkeypatch.setattr(sys, 'argv', ['kenforma'] + argv)
    with pytest.raises(SystemExit) as exc:
        kf_runner.main()
    cap = capsys.readouterr()
    return int(exc.value.code), cap.out, cap.err


@pytest.mark.parametrize('fmt,ext', [
    ('glb', '.glb'),
    ('3mf', '.3mf'),
    ('usda', '.usda'),
    ('dxf', '.dxf'),
    ('parasolid', '.x_t'),
])
def test_cli_export_pure_python_formats(tmp_path: Path, monkeypatch, capsys, fmt: str, ext: str) -> None:
    src = tmp_path / 'part_a.kenforma'
    src.write_text(PART_REV_A, encoding='utf-8')
    out_file = tmp_path / f'out{ext}'

    code, out, _ = _invoke_cli(
        monkeypatch, ['export', str(src), '--format', fmt, '--out', str(out_file)], capsys
    )
    assert code == 0
    assert out_file.is_file()
    assert out_file.stat().st_size > 50
    assert fmt in out


@pytest.mark.parametrize('mode', ['dfm', 'bom', 'fair', 'rfq', 'release-gate'])
def test_cli_analyze_all_modes_json(tmp_path: Path, monkeypatch, capsys, mode: str) -> None:
    src = tmp_path / 'part_a.kenforma'
    src.write_text(PART_REV_A, encoding='utf-8')

    code, out, _ = _invoke_cli(
        monkeypatch, ['analyze', str(src), '--mode', mode, '--json'], capsys
    )
    assert code == 0
    data = json.loads(out)
    assert data['mode'] == mode
    assert data['part_name'] == 'cli_bracket'
    assert 'passed' in data


def test_cli_diff_rev_a_vs_rev_b_json(tmp_path: Path, monkeypatch, capsys) -> None:
    rev_a = tmp_path / 'rev_a.kenforma'
    rev_b = tmp_path / 'rev_b.kenforma'
    rev_a.write_text(PART_REV_A, encoding='utf-8')
    rev_b.write_text(PART_REV_B, encoding='utf-8')

    code, out, _ = _invoke_cli(
        monkeypatch, ['diff', str(rev_a), str(rev_b), '--json'], capsys
    )
    assert code == 0
    delta = json.loads(out)
    assert delta['identical'] is False
    assert 'TopFillet' in delta['added_features']
    assert 'Base' in delta['modified_features']


@pytest.mark.occ
def test_cli_export_step_live_occ(tmp_path: Path, monkeypatch, capsys) -> None:
    src = tmp_path / 'part_a.kenforma'
    src.write_text(PART_REV_A, encoding='utf-8')
    out_step = tmp_path / 'part_a.step'

    code, out, _ = _invoke_cli(
        monkeypatch, ['export', str(src), '--format', 'step', '--out', str(out_step)], capsys
    )
    assert code == 0
    assert out_step.is_file()
    assert out_step.stat().st_size > 100
    assert 'Exported step' in out
