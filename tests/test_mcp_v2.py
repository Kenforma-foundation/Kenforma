"""
tests/test_mcp_v2.py
====================
Tests for Sprint 7 Track 1: AI-Native Platform Unification (``kenforma mcp`` v2)
and cooperative part rebuild cancellation (``RebuildCancelledError``).

Plain-tier tests cover ``RebuildCancelledError`` hierarchy, the 4 newly
unified MCP tools' schemas and workspace/OCC gates, ``kenforma_auto_drawing``
generation + ``kenforma_drawing_report`` round-trip, and zero-OCC / #2715
import hygiene.
``@pytest.mark.occ`` tests verify mid-rebuild cooperative cancellation,
``to_semantic_graph(with_occ=True, track_history=True)`` lineage counts,
``kenforma_dfm_report``, and ``kenforma_pmi_export`` / ``kenforma_pmi_read``
round-trip + ITAR refusal.
"""

from __future__ import annotations

import json
import os
from pathlib import Path
import subprocess
import sys

import pytest

from kenforma.export._step.errors import FeatureBuildError, RebuildCancelledError
from kenforma.mcp import TOOL_NAMES, KenformaMCPServer
from kenforma.part import Material, Part
from kenforma.units import UnitSystem, mm


_PART_SRC = """\
# Classification: UNCONTROLLED
from kenforma.color import ColorRegistry
from kenforma.part import Material, Part
from kenforma.units import UnitSystem, mm

part = Part(
    name='v2_block',
    units=UnitSystem('mm', 'degree'),
    material=Material.aluminum(),
    registry=ColorRegistry(),
)
zero = 0.0 * mm

@part.sketch(part.XY_plane)
def base_sk(sk):
    sk.polyline(
        [(zero, zero), (50.0 * mm, zero), (50.0 * mm, 40.0 * mm), (zero, 40.0 * mm)],
        name='outline',
    )
    return sk

part.extrude(base_sk, depth=20.0 * mm, name='Block')

@part.sketch(part.XY_plane)
def bore_sk(sk):
    sk.circle(sk.point(25.0 * mm, 20.0 * mm), 6.0 * mm, name='bore')
    return sk

part.cut_extrude(bore_sk, depth=20.0 * mm, direction='+Z', name='Bore')
"""

_ITAR_SRC = """\
# Classification: ITAR
from kenforma.color import ColorRegistry
from kenforma.part import Material, Part
from kenforma.units import UnitSystem, mm

part = Part(
    name='itar_v2',
    units=UnitSystem('mm', 'degree'),
    material=Material.aluminum(),
    registry=ColorRegistry(),
)
zero = 0.0 * mm

@part.sketch(part.XY_plane)
def base_sk(sk):
    sk.polyline([(zero, zero), (20.0 * mm, zero), (20.0 * mm, 20.0 * mm), (zero, 20.0 * mm)], name='o')
    return sk

part.extrude(base_sk, depth=10.0 * mm, name='Block')
"""


def _build_multi_feature_part() -> Part:
    part = Part(
        name='cancel_part',
        units=UnitSystem('mm', 'degree'),
        material=Material.aluminum(),
    )
    zero = 0.0 * mm

    @part.sketch(part.XY_plane)
    def pad_sk(sk):
        sk.polyline(
            [(zero, zero), (40.0 * mm, zero), (40.0 * mm, 40.0 * mm), (zero, 40.0 * mm)],
            name='outline',
        )
        return sk

    part.extrude(pad_sk, depth=15.0 * mm, name='Pad')
    part.fillet(part.named_face('Pad.top'), radius=2.0 * mm, name='TopFillet')
    return part


# ── Plain-tier MCP v2 & cancellation contract tests ──────────────────────────

class TestMCPv2Plain:

    def test_v2_tools_registered_and_occ_gated(self, tmp_path: Path):
        for tool in (
            'kenforma_dfm_report',
            'kenforma_pmi_export',
            'kenforma_pmi_read',
            'kenforma_auto_drawing',
        ):
            assert tool in TOOL_NAMES
        assert len(TOOL_NAMES) == 206

        (tmp_path / 'part.kenforma').write_text(_PART_SRC, encoding='utf-8')
        server = KenformaMCPServer(tmp_path, allow_occ=False)

        for tool, args in (
            ('kenforma_dfm_report', {'path': 'part.kenforma'}),
            ('kenforma_pmi_export', {'path': 'part.kenforma', 'out_path': 'out.step'}),
        ):
            res = server.call_tool(tool, args)
            assert res['ok'] is False
            assert res['error_type'] == 'OCCDisabledError'

    def test_auto_drawing_generates_valid_kendraw_and_enforces_jail(self, tmp_path: Path):
        (tmp_path / 'part.kenforma').write_text(_PART_SRC, encoding='utf-8')
        server = KenformaMCPServer(tmp_path, allow_occ=False)

        res = server.call_tool(
            'kenforma_auto_drawing',
            {
                'path': 'part.kenforma',
                'out_path': 'drawings/v2_block.kendraw',
                'title': 'V2 Block Sheet',
                'scale': '1:2',
            },
        )
        assert res['ok'] is True
        assert res['part_name'] == 'v2_block'
        assert res['n_active_faces'] >= 6
        assert 'Block.top' in res['active_faces']
        assert res['bbox_mm'] == pytest.approx([50.0, 40.0, 20.0], rel=1e-3)

        kendraw = tmp_path / 'drawings' / 'v2_block.kendraw'
        assert kendraw.is_file()

        # Generated .kendraw loads cleanly through kenforma_drawing_report
        rep = server.call_tool(
            'kenforma_drawing_report',
            {'path': 'drawings/v2_block.kendraw'},
        )
        assert rep['ok'] is True

        # Path traversal outside workspace refused
        esc = server.call_tool(
            'kenforma_auto_drawing',
            {'path': 'part.kenforma', 'out_path': '../escape.kendraw'},
        )
        assert esc['ok'] is False
        assert esc['error_type'] == 'WorkspaceJailError'

    def test_rebuild_cancelled_error_hierarchy_and_zero_occ_probe(self):
        assert issubclass(RebuildCancelledError, FeatureBuildError)
        env = dict(os.environ)
        env['MPLCONFIGDIR'] = '/tmp/mpl'
        code = (
            'import sys; '
            'from kenforma.mcp import KenformaMCPServer, TOOL_NAMES; '
            'from kenforma.export._step.errors import RebuildCancelledError; '
            'assert len(TOOL_NAMES) == 206; '
            'assert not any(m == "OCC" or m.startswith("OCC.") for m in sys.modules); '
            'assert not any(m.startswith("PyQt6") for m in sys.modules); '
            'print("MCP_V2_PROBE_OK")'
        )
        proc = subprocess.run(
            [sys.executable, '-c', code],
            capture_output=True,
            text=True,
            env=env,
            timeout=30,
            check=False,
        )
        assert proc.returncode == 0, proc.stderr
        assert 'MCP_V2_PROBE_OK' in proc.stdout


# ── OCC-backed cancellation, history lineage, DFM & PMI MCP tools ────────────

@pytest.mark.occ
class TestMCPv2OCC:

    def test_cooperative_rebuild_cancellation_mid_rebuild(self):
        from kenforma.export._step.evaluator import (
            FeatureEvaluator,
            RebuildCancelledError as EvalCancelled,
        )

        assert EvalCancelled is RebuildCancelledError
        part = _build_multi_feature_part()

        # Immediate cancellation before build starts
        ev0 = FeatureEvaluator(part, should_cancel=lambda: True)
        with pytest.raises(RebuildCancelledError):
            ev0.evaluate()

        # Mid-rebuild cancellation: allow initial + sketch + Pad, cancel before TopFillet
        calls = {'n': 0}

        def _cancel_on_fourth_poll() -> bool:
            calls['n'] += 1
            return calls['n'] >= 4

        ev1 = FeatureEvaluator(part)
        with pytest.raises(RebuildCancelledError) as exc_info:
            ev1.evaluate(should_cancel=_cancel_on_fourth_poll)
        assert exc_info.value.feature == 'TopFillet'

    def test_semantic_graph_with_occ_and_history_lineage(self):
        part = _build_multi_feature_part()
        graph = part.to_semantic_graph(with_occ=True, track_history=True)
        geom = graph['geometry']
        assert geom['volume_kind'] == 'brep'
        assert geom['brep_invariants']['ok'] is True
        assert geom['brep_invariants']['watertight'] is True
        assert geom['brep_invariants']['free_edges'] == 0
        assert 'euler_characteristic' in geom['brep_invariants']
        lineage = geom['history_lineage']
        assert lineage['n_active_ids'] >= 5
        assert 'Pad.top' in lineage['active_ids']

    def test_mcp_dfm_report_tool(self, tmp_path: Path):
        (tmp_path / 'part.kenforma').write_text(_PART_SRC, encoding='utf-8')
        server = KenformaMCPServer(tmp_path, allow_occ=True)

        res = server.call_tool(
            'kenforma_dfm_report',
            {'path': 'part.kenforma', 'min_draft_deg': 1.0, 'min_thickness_mm': 1.0},
        )
        assert res['ok'] is True
        report = res['report']
        assert 'draft' in report
        assert 'wall_thickness' in report
        assert 'internal_corners' in report
        # Strictly JSON-serializable
        assert json.loads(json.dumps(res))['ok'] is True

    def test_mcp_pmi_export_read_roundtrip_and_itar_gate(self, tmp_path: Path):
        (tmp_path / 'part.kenforma').write_text(_PART_SRC, encoding='utf-8')
        (tmp_path / 'itar.kenforma').write_text(_ITAR_SRC, encoding='utf-8')
        server = KenformaMCPServer(tmp_path, allow_occ=True)

        exp = server.call_tool(
            'kenforma_pmi_export',
            {
                'path': 'part.kenforma',
                'out_path': 'out/v2_block.step',
                'datums': [{'letter': 'A', 'face': 'Block.bottom'}],
                'gdt_frames': [
                    {
                        'characteristic': 'parallelism',
                        'tolerance_mm': 0.08,
                        'face': 'Block.top',
                        'datums': ['A'],
                        'name': 'ParTop',
                    },
                    {
                        'characteristic': 'position',
                        'tolerance_mm': 0.15,
                        'face': 'Bore.wall',
                        'modifier': 'MMC',
                        'datums': ['A'],
                        'diameter_zone': True,
                        'name': 'PosBore',
                    },
                ],
                'emit_json_sidecar': True,
            },
        )
        assert exp['ok'] is True
        assert exp['schema'] == 'AP242DIS'
        assert exp['n_datums'] == 1
        assert exp['n_gdt_frames'] == 2
        assert (tmp_path / 'out' / 'v2_block.step').is_file()
        assert (tmp_path / 'out' / 'v2_block.pmi.json').is_file()

        rd = server.call_tool('kenforma_pmi_read', {'path': 'out/v2_block.step'})
        assert rd['ok'] is True
        assert 'AP242' in rd['schema']
        assert rd['n_xcaf_dimtols'] >= 2
        assert {d['letter'] for d in rd['datums']} == {'A'}
        assert {f['name'] for f in rd['gdt_frames']} == {'ParTop', 'PosBore'}

        # ITAR part refused strictly (allow_itar=False)
        itar_res = server.call_tool(
            'kenforma_pmi_export',
            {
                'path': 'itar.kenforma',
                'out_path': 'out/itar.step',
                'datums': [{'letter': 'A', 'face': 'Block.bottom'}],
            },
        )
        assert itar_res['ok'] is False
        assert itar_res['error_type'] == 'ITARViolationError'
        assert not (tmp_path / 'out' / 'itar.step').exists()
