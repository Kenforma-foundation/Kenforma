"""Tests for Wave 6A public DX: Dockerfile, environment-occ.yml, showcase_pipeline, and MCP tool catalog."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest

from kenforma.mcp.server import TOOL_NAMES
from kenforma.mcp.tool_catalog import (
    CATEGORY_DESCRIPTIONS,
    CATEGORY_ORDER,
    classify_tool,
    format_tool_catalog,
    get_tools_by_category,
    list_tool_categories,
)

REPO_ROOT = Path(__file__).resolve().parent.parent


def test_mcp_tool_catalog_covers_all_206_tools() -> None:
    grouped = get_tools_by_category()
    assert tuple(grouped.keys()) == CATEGORY_ORDER == list_tool_categories()
    assert set(CATEGORY_DESCRIPTIONS.keys()) == set(CATEGORY_ORDER)

    flattened = [name for tools in grouped.values() for name in tools]
    assert len(flattened) == len(TOOL_NAMES) == 209
    assert set(flattened) == set(TOOL_NAMES)
    for cat, tools in grouped.items():
        assert len(tools) > 0, f'Category {cat!r} should not be empty'
        for name in tools:
            assert classify_tool(name) == cat


def test_mcp_tool_catalog_filter_and_error() -> None:
    sub = get_tools_by_category(category='export_interop')
    assert list(sub.keys()) == ['export_interop']
    assert 'kenforma_gltf_pbr_export' in sub['export_interop']

    txt = format_tool_catalog(category='export_interop', as_json=False)
    assert '[export_interop]' in txt
    assert 'kenforma_gltf_pbr_export' in txt

    parsed = json.loads(format_tool_catalog(category='export_interop', as_json=True))
    assert parsed['total_tools'] == len(sub['export_interop'])
    assert 'export_interop' in parsed['categories']

    with pytest.raises(ValueError, match='Unknown MCP tool category'):
        get_tools_by_category(category='not_a_real_category')


def test_cli_mcp_list_tools_and_category_filter() -> None:
    proc = subprocess.run(
        [sys.executable, '-m', 'kenforma.runner', 'mcp', '--list-tools', '--json'],
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0, proc.stderr
    data = json.loads(proc.stdout)
    assert data['total_tools'] == 209
    assert set(data['categories'].keys()) == set(CATEGORY_ORDER)

    proc_cat = subprocess.run(
        [
            sys.executable,
            '-m',
            'kenforma.runner',
            'mcp',
            '--list-tools',
            '--category',
            'cad_core',
            '--json',
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc_cat.returncode == 0, proc_cat.stderr
    cat_data = json.loads(proc_cat.stdout)
    assert list(cat_data['categories'].keys()) == ['cad_core']
    assert 'kenforma_check' in cat_data['categories']['cad_core']['tools']


def test_showcase_pipeline_runs_end_to_end(tmp_path: Path) -> None:
    sys.path.insert(0, str(REPO_ROOT / 'examples'))
    try:
        import showcase_pipeline

        summary = showcase_pipeline.run_showcase(tmp_path, use_occ=False)
    finally:
        if str(REPO_ROOT / 'examples') in sys.path:
            sys.path.remove(str(REPO_ROOT / 'examples'))

    assert summary['part_name'] == 'ShowcaseBracket'
    assert summary['n_features'] == 5
    assert summary['exports']['glb_bytes'] > 0
    assert summary['exports']['threemf_bytes'] > 0
    assert summary['exports']['usda_bytes'] > 0
    assert summary['dfm_passed'] is True
    assert summary['cnc_unit_cost_usd'] > 0.0
    assert summary['release_verdict'] in ('GO', 'CONDITIONAL', 'NO_GO')
    assert len(summary['release_seal']) == 64


def test_dockerfile_and_conda_occ_environment_are_valid() -> None:
    dockerfile = (REPO_ROOT / 'Dockerfile').read_text(encoding='utf-8')
    assert 'FROM condaforge/miniforge3' in dockerfile
    assert 'pythonocc-core=8.0.1.2' in dockerfile
    assert 'ENTRYPOINT ["kenforma"]' in dockerfile

    env_yml = (REPO_ROOT / 'docker' / 'environment-occ.yml').read_text(encoding='utf-8')
    assert 'conda-forge' in env_yml
    assert 'python=3.12' in env_yml
    assert 'pythonocc-core=8.0.1.2' in env_yml
