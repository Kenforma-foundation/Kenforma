"""Tests for Issue #133: `kenforma render` (`--overlay`) uses live-OCC B-Rep tessellation."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent

_REV_A_SRC = """\
# Classification: UNCONTROLLED
from kenforma.color import ColorRegistry
from kenforma.part import Material, Part
from kenforma.units import UnitSystem, mm

part = Part(
    name='UprightRevA',
    units=UnitSystem('mm', 'degree'),
    material=Material.aluminum(),
    registry=ColorRegistry(),
)

@part.sketch(part.XY_plane)
def base_sk(sk):
    sk.polyline([
        (-50.0 * mm, -80.0 * mm),
        (50.0 * mm, -80.0 * mm),
        (50.0 * mm, 80.0 * mm),
        (-50.0 * mm, 80.0 * mm),
    ], name='outline')
    return sk

part.extrude(base_sk, depth=40.0 * mm, name='Body')

@part.sketch(part.XY_plane)
def bore_sk(sk):
    sk.circle(sk.point(0.0 * mm, 0.0 * mm), 24.0 * mm, name='hub_bore')
    return sk

part.cut_extrude(bore_sk, depth=45.0 * mm, name='HubBore')
"""

_REV_C_WITH_BOSS_SRC = _REV_A_SRC + """
@part.sketch(part.offset_plane(part.XY_plane, 40.0 * mm))
def boss_sk(sk):
    sk.polyline([
        (-40.0 * mm, -20.0 * mm),
        (40.0 * mm, -20.0 * mm),
        (40.0 * mm, 20.0 * mm),
        (-40.0 * mm, 20.0 * mm),
    ], name='boss_outline')
    return sk

part.extrude(boss_sk, depth=40.0 * mm, name='AddedBoss')
"""


def test_render_cli_runs_without_occ_fallback(tmp_path: Path) -> None:
    part_a = tmp_path / 'rev_a.kenforma'
    part_a.write_text(_REV_A_SRC, encoding='utf-8')
    out_png = tmp_path / 'rev_a.png'

    proc = subprocess.run(
        [
            sys.executable, '-m', 'kenforma.runner', 'render',
            str(part_a), '--views', 'front_34', '--out', str(out_png),
        ],
        cwd=str(REPO_ROOT),
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0, proc.stderr + proc.stdout
    data = json.loads(proc.stdout)
    assert data['ok'] is True
    assert out_png.is_file() and out_png.stat().st_size > 0


@pytest.mark.occ
def test_live_occ_render_overlay_detects_added_boss_regression(tmp_path: Path) -> None:
    pytest.importorskip('OCC.Core.BRepPrimAPI', reason='pythonocc-core required')

    rev_a = tmp_path / 'rev_a.kenforma'
    rev_c = tmp_path / 'rev_c.kenforma'
    rev_a.write_text(_REV_A_SRC, encoding='utf-8')
    rev_c.write_text(_REV_C_WITH_BOSS_SRC, encoding='utf-8')

    ref_png = tmp_path / 'ref_a.png'
    p_ref = subprocess.run(
        [
            sys.executable, '-m', 'kenforma.runner', 'render',
            str(rev_a), '--views', 'front_34', '--out', str(ref_png),
        ],
        cwd=str(REPO_ROOT),
        capture_output=True,
        text=True,
        check=False,
    )
    assert p_ref.returncode == 0, p_ref.stderr + p_ref.stdout
    assert ref_png.is_file()

    # 1. revA vs revA -> IoU == 1.0
    m_same = tmp_path / 'metrics_same.json'
    p_same = subprocess.run(
        [
            sys.executable, '-m', 'kenforma.runner', 'render',
            str(rev_a), '--views', 'front_34',
            '--overlay', str(ref_png),
            '--out', str(tmp_path / 'diff_same.png'),
            '--metrics-json', str(m_same),
        ],
        cwd=str(REPO_ROOT),
        capture_output=True,
        text=True,
        check=False,
    )
    assert p_same.returncode == 0, p_same.stderr + p_same.stdout
    same_data = json.loads(m_same.read_text(encoding='utf-8'))
    assert same_data['iou'] == pytest.approx(1.0, abs=1e-3)

    # 2. revC (+80x40x40 mm boss) vs revA -> clear regression (iou < 0.98)
    m_diff = tmp_path / 'metrics_diff.json'
    p_diff = subprocess.run(
        [
            sys.executable, '-m', 'kenforma.runner', 'render',
            str(rev_c), '--views', 'front_34',
            '--overlay', str(ref_png),
            '--out', str(tmp_path / 'diff_boss.png'),
            '--metrics-json', str(m_diff),
        ],
        cwd=str(REPO_ROOT),
        capture_output=True,
        text=True,
        check=False,
    )
    assert p_diff.returncode == 0, p_diff.stderr + p_diff.stdout
    diff_data = json.loads(m_diff.read_text(encoding='utf-8'))
    assert diff_data['iou'] < 0.98, f'Expected boss regression (iou < 0.98), got {diff_data}'
    assert diff_data['chamfer_edge_px'] > 0.0
