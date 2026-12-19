"""Tests for Issue #211: Kenforma -> Blender lookdev sidecar, CLI, bridge, and Qt action."""

from __future__ import annotations

import os
from pathlib import Path
import sys
import tomllib
from unittest.mock import patch

import pytest

from kenforma import runner as kf_runner
from kenforma.blender.bridge_script import (
    SKY_TYPE_FALLBACK,
    match_material_rule,
    parse_bridge_args,
)
from kenforma.blender.launcher import (
    BlenderNotFoundError,
    build_blender_command,
    export_for_blender,
    find_blender_binary,
)
from kenforma.blender.sidecar import (
    ExportConfig,
    KenblendConfig,
    discover_kenblend,
    generate_starter_kenblend,
    load_kenblend,
)

SAMPLE_PART = """# Classification: UNCONTROLLED
from kenforma.color import ColorRegistry
from kenforma.part import Material, Part
from kenforma.units import UnitSystem, mm

part = Part(
    name='BlenderDemoPart',
    units=UnitSystem('mm', 'degree'),
    material=Material.steel(),
    registry=ColorRegistry(),
)

@part.sketch(part.XY_plane)
def base_sk(sk):
    sk.polyline([(0.0 * mm, 0.0 * mm), (50.0 * mm, 0.0 * mm), (50.0 * mm, 30.0 * mm), (0.0 * mm, 30.0 * mm)])
    return sk

part.extrude(base_sk, depth=12.0 * mm, name='Body')
"""


def _invoke_cli(monkeypatch: pytest.MonkeyPatch, argv: list[str], capsys) -> tuple[int, str, str]:
    monkeypatch.setattr(sys, 'argv', ['kenforma'] + argv)
    with pytest.raises(SystemExit) as exc:
        kf_runner.main()
    cap = capsys.readouterr()
    return int(exc.value.code), cap.out, cap.err


def test_kenblend_sidecar_load_defaults_discover_and_roundtrip(tmp_path: Path) -> None:
    part_file = tmp_path / 'chassis.kenforma'
    part_file.write_text(SAMPLE_PART, encoding='utf-8')
    assert discover_kenblend(part_file) is None

    toml_str = generate_starter_kenblend(
        part_file,
        instance_names=('Frame_L', 'Frame_R'),
        material_names=('Steel 4130', 'Aluminum 6061-T6'),
    )
    parsed = tomllib.loads(toml_str)
    assert parsed['schema_version'] == 1
    assert 'hero' in parsed['views']

    sidecar_path = tmp_path / 'chassis.kenblend.toml'
    sidecar_path.write_text(toml_str, encoding='utf-8')
    assert discover_kenblend(part_file) == sidecar_path

    cfg = load_kenblend(sidecar_path)
    assert isinstance(cfg, KenblendConfig)
    assert cfg.export.linear_deflection_mm == pytest.approx(0.25)
    assert cfg.environment.preset == 'studio_dark'
    assert cfg.ground.preset == 'shadow_catcher'
    assert len(cfg.materials) == 2
    assert cfg.materials[0].match == '*Steel 4130*'
    assert 'hero' in cfg.views and 'iso' in cfg.views

    minimal = tmp_path / 'minimal.kenblend.toml'
    minimal.write_text('schema_version = 1\n', encoding='utf-8')
    min_cfg = load_kenblend(minimal)
    assert min_cfg.environment.preset == 'studio_dark'
    assert min_cfg.ground.preset == 'shadow_catcher'
    assert min_cfg.materials == ()


def test_cli_init_blender_and_export_for_blender(tmp_path: Path, monkeypatch, capsys) -> None:
    part_file = tmp_path / 'bracket.kenforma'
    part_file.write_text(SAMPLE_PART, encoding='utf-8')

    code, out, err = _invoke_cli(monkeypatch, ['init-blender', str(part_file)], capsys)
    assert code == 0, err
    expected_sidecar = tmp_path / 'bracket.kenblend.toml'
    assert expected_sidecar.is_file()
    assert 'bracket.kenblend.toml' in out
    cfg = load_kenblend(expected_sidecar)
    assert any('Steel 4130' in m.match for m in cfg.materials)

    code_dup, _, err_dup = _invoke_cli(monkeypatch, ['init-blender', str(part_file)], capsys)
    assert code_dup == 1
    assert 'already exists' in err_dup

    code_force, _, err_force = _invoke_cli(
        monkeypatch, ['init-blender', str(part_file), '--force'], capsys
    )
    assert code_force == 0, err_force

    glb_path = export_for_blender(
        part_file,
        config=KenblendConfig(export=ExportConfig(use_occ=False)),
    )
    assert glb_path == tmp_path / '.kenforma_cache' / 'bracket.glb'
    assert glb_path.is_file() and glb_path.stat().st_size > 50


def test_find_blender_binary_and_build_command(tmp_path: Path, monkeypatch) -> None:
    fake_bin = tmp_path / 'blender'
    fake_bin.write_text('#!/bin/sh\n', encoding='utf-8')
    monkeypatch.setenv('KENFORMA_BLENDER_BIN', str(fake_bin))
    assert find_blender_binary() == fake_bin

    glb = tmp_path / 'part.glb'
    look = tmp_path / 'part.kenblend.toml'
    cmd_live = build_blender_command(glb, look_path=look, render=False, watch=True)
    assert cmd_live[0] == str(fake_bin)
    assert '--background' not in cmd_live
    assert '--python' in cmd_live
    assert '--watch' in cmd_live

    cmd_render = build_blender_command(
        glb, look_path=look, render=True, views=('hero', 'iso'), out_dir=tmp_path / 'renders'
    )
    assert '--background' in cmd_render
    assert '--render' in cmd_render
    assert '--views' in cmd_render and 'hero,iso' in cmd_render
    assert '--no-watch' in cmd_render

    monkeypatch.setenv('KENFORMA_BLENDER_BIN', str(tmp_path / 'missing_blender'))
    with pytest.raises(BlenderNotFoundError, match='KENFORMA_BLENDER_BIN'):
        find_blender_binary()

    monkeypatch.delenv('KENFORMA_BLENDER_BIN', raising=False)
    with patch('kenforma.blender.launcher.shutil.which', return_value=None), patch(
        'kenforma.blender.launcher._standard_blender_paths', return_value=[]
    ):
        with pytest.raises(BlenderNotFoundError, match='https://www.blender.org/download/'):
            find_blender_binary()


def test_bridge_script_arg_parsing_and_fnmatch_rules() -> None:
    ns = parse_bridge_args([
        '--background', '--python', 'bridge_script.py', '--',
        '--glb', '/tmp/demo.glb', '--look', '/tmp/demo.kenblend.toml',
        '--render', '--views', 'hero,iso', '--out', '/tmp/renders', '--no-watch',
    ])
    assert ns.glb == '/tmp/demo.glb'
    assert ns.look == '/tmp/demo.kenblend.toml'
    assert ns.render is True
    assert ns.views == 'hero,iso'
    assert ns.out == '/tmp/renders'
    assert ns.watch is False
    assert SKY_TYPE_FALLBACK == ('MULTIPLE_SCATTERING', 'NISHITA', 'HOSEK_WILKIE')

    rules = [
        {'match': '*Steel*', 'metallic': 0.95},
        {'match': '*Glass*', 'transmission': 0.9, 'ior': 1.52},
    ]
    assert match_material_rule('AISI_steel_4130', rules) == rules[0]
    assert match_material_rule('Canopy_Glass_01', rules) == rules[1]
    assert match_material_rule('Rubber_Tire', rules) is None


def test_ui_blender_action_offscreen_qt_and_missing_binary_dialog(tmp_path: Path, monkeypatch) -> None:
    pytest.importorskip('PyQt6.QtWidgets')
    os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
    from PyQt6.QtWidgets import QApplication, QWidget
    from kenforma.ui.blender_action import make_open_in_blender_action

    app = QApplication.instance() or QApplication([])
    assert app is not None
    parent = QWidget()
    messages: list[tuple[str, str]] = []
    action = make_open_in_blender_action(
        parent,
        lambda: str(tmp_path / 'demo.kenforma'),
        show_message=lambda title, body: messages.append((title, body)),
    )
    assert action.objectName() == 'actionViewInBlender'
    assert 'Blender' in action.text()

    with patch(
        'kenforma.ui.blender_action.launch_blender',
        side_effect=BlenderNotFoundError('Blender not found'),
    ):
        action.trigger()
    assert len(messages) == 1
    assert 'Blender Not Found' in messages[0][0]
    assert 'blender.org' in messages[0][1]


def test_zero_occ_and_zero_bpy_eager_import_hygiene() -> None:
    assert 'bpy' not in sys.modules
    # Re-importing kenforma.blender must never require OCC or bpy.
    import kenforma.blender  # noqa: F401

    assert 'bpy' not in sys.modules
