"""Regression tests for Issue #134: MCP kenforma_export glb/3mf & persistent cache stats."""
from __future__ import annotations

import os
from pathlib import Path
import subprocess
import sys

import pytest

from kenforma.geometry.disk_cache import (
    CACHE_DIR_ENV,
    _record_hit,
    _record_miss,
    _record_store,
    cache_stats,
    clear_cache,
    reset_stats,
)
from kenforma.mcp.server import KenformaMCPServer


_BLOCK_PART = """\
# Classification: UNCONTROLLED
from kenforma.color import ColorRegistry
from kenforma.part import Material, Part
from kenforma.units import UnitSystem, mm

part = Part(
    name='mcp_block',
    units=UnitSystem('mm', 'degree'),
    material=Material.aluminum(),
    registry=ColorRegistry(),
)

@part.sketch(part.XY_plane)
def base(sk):
    sk.polyline(
        [(0.0 * mm, 0.0 * mm), (50.0 * mm, 0.0 * mm), (50.0 * mm, 30.0 * mm), (0.0 * mm, 30.0 * mm)],
        name='outline',
    )
    return sk

part.extrude(base, depth=20.0 * mm, name='Body')
"""


def test_mcp_kenforma_export_schema_and_glb_3mf_roundtrip(tmp_path: Path):
    """Issue #134 (1): kenforma_export supports format='glb' and format='3mf' inside workspace jail."""
    part_file = tmp_path / "block.kenforma"
    part_file.write_text(_BLOCK_PART, encoding="utf-8")

    srv = KenformaMCPServer(tmp_path, allow_occ=True)
    # Schema must expose glb and 3mf in format enum
    resp = srv.handle_request({"jsonrpc": "2.0", "id": 1, "method": "tools/list"})
    tools = {t["name"]: t for t in resp["result"]["tools"]}
    fmt_enum = tools["kenforma_export"]["inputSchema"]["properties"]["format"]["enum"]
    assert "glb" in fmt_enum
    assert "3mf" in fmt_enum

    # Export GLB
    res_glb = srv._tool_export({"path": "block.kenforma", "out_path": "out/block.glb", "format": "glb"})
    assert res_glb["ok"] is True
    assert res_glb["format"] == "glb"
    glb_path = tmp_path / "out" / "block.glb"
    assert glb_path.is_file()
    assert glb_path.read_bytes()[:4] == b"glTF"
    assert res_glb["bytes"] == glb_path.stat().st_size

    # Export 3MF
    res_3mf = srv._tool_export({"path": "block.kenforma", "out_path": "out/block.3mf", "format": "3mf"})
    assert res_3mf["ok"] is True
    assert res_3mf["format"] == "3mf"
    tmf_path = tmp_path / "out" / "block.3mf"
    assert tmf_path.is_file()
    assert tmf_path.read_bytes()[:4] == b"PK\x03\x04"
    assert res_3mf["bytes"] == tmf_path.stat().st_size


def test_mcp_kenforma_export_glb_refuses_itar_part(tmp_path: Path):
    """allow_itar=False must remain strictly enforced for glb/3mf exports too."""
    itar_part = tmp_path / "itar_part.kenforma"
    itar_part.write_text(_BLOCK_PART.replace("UNCONTROLLED", "ITAR"), encoding="utf-8")

    srv = KenformaMCPServer(tmp_path, allow_occ=True)
    res = srv._tool_export({"path": "itar_part.kenforma", "out_path": "out/itar.glb", "format": "glb"})
    assert res["ok"] is False
    assert res.get("error_type") == "ITARViolationError"
    assert not (tmp_path / "out" / "itar.glb").exists()


def test_disk_cache_stats_persist_across_processes_and_reset_on_clear(tmp_path: Path, monkeypatch):
    """Issue #134 (2): hits/misses/stores persist in stats.json across fresh CLI processes."""
    cache_dir = tmp_path / "brep_cache"
    monkeypatch.setenv(CACHE_DIR_ENV, str(cache_dir))
    reset_stats()

    _record_miss()
    _record_store()
    _record_hit()
    _record_hit()

    # Simulate a brand-new process by zeroing in-process counters
    reset_stats()
    st = cache_stats(cache_dir)
    assert st["misses"] == 1
    assert st["stores"] == 1
    assert st["hits"] == 2

    # Verify fresh CLI subprocess `kenforma cache stats` reports the persisted counts
    env = os.environ.copy()
    env[CACHE_DIR_ENV] = str(cache_dir)
    env.pop("PYTEST_CURRENT_TEST", None)
    proc = subprocess.run(
        [sys.executable, "-m", "kenforma.runner", "cache", "stats"],
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0, proc.stderr
    assert "hits: 2" in proc.stdout
    assert "misses: 1" in proc.stdout
    assert "stores: 1" in proc.stdout

    # clear_cache must reset persisted stats.json back to 0
    clear_cache(cache_dir)
    st_after = cache_stats(cache_dir)
    assert st_after["hits"] == 0
    assert st_after["misses"] == 0
    assert st_after["stores"] == 0
