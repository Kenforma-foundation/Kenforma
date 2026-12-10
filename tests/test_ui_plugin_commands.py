"""Tests for Sprint 13 Track 1: Ctrl+K Plugin Commands & Snippet Emitters.

Covers:
- All 21 command specs (19 @register_feature plugins + DFM overlay + DesignTable)
- Unique cmd_id, normalized title, valid category/contexts, lookup by id & kind
- All 19 feature plugin kinds registered on ``Part``
- All 21 emitted ``.kenforma`` snippets parse via ``ast.parse`` AND pass
  ``kenforma_check`` cleanly
- Fresh-subprocess zero-OCC and zero-PyQt6 import probe.
"""

from __future__ import annotations

import ast
import subprocess
import sys

import pytest

from kenforma.part import Part
from kenforma.runner import kenforma_check
from kenforma.ui.product_commands.plugin_commands import (
    PLUGIN_COMMAND_SPECS,
    PluginCommandSpec,
    emit_plugin_snippet,
    get_plugin_command,
)

EXPECTED_19_PLUGIN_KINDS = (
    'scale',
    'dome',
    'filled_surface',
    'indent',
    'projected_curve',
    'split_line',
    'variable_helix',
    'center_of_mass',
    'split_part',
    'mirror_part',
    'mid_surface',
    'radiate_surface',
    'fillet_setback',
    'surface_sweep',
    'pattern_table',
    'insert_part',
    'deform',
    'stud',
    'snap_hook_groove',
)

EXPECTED_21_KINDS = EXPECTED_19_PLUGIN_KINDS + (
    'dfm_analysis_overlay',
    'design_table_config',
)

_BASE_BLOCK_HEADER = """# Classification: UNCONTROLLED
from kenforma.color import ColorRegistry
from kenforma.part import Material, Part
from kenforma.units import UnitSystem, mm

part = Part(
    name='cmd_probe',
    units=UnitSystem('mm', 'degree'),
    material=Material.aluminum(),
    registry=ColorRegistry(),
)

@part.sketch(part.XY_plane)
def profile(sk):
    sk.polyline(
        [(0.0 * mm, 0.0 * mm), (40.0 * mm, 0.0 * mm),
         (40.0 * mm, 30.0 * mm), (0.0 * mm, 30.0 * mm)],
        name='outline',
    )
    return sk

part.extrude(profile, depth=12.0 * mm, name='Block')
"""

_TOOL_PREAMBLE = """
@part.sketch(part.offset_plane(part.XY_plane, 8.0 * mm))
def tool_profile(sk):
    sk.polyline(
        [(10.0 * mm, 10.0 * mm), (20.0 * mm, 10.0 * mm),
         (20.0 * mm, 20.0 * mm), (10.0 * mm, 20.0 * mm)],
        name='tool_outline',
    )
    return sk

part.extrude(tool_profile, depth=10.0 * mm, name='Tool1')
"""


class TestPluginCommandSpecs:
    """Metadata, uniqueness, and registry coverage for all 21 Ctrl+K specs."""

    def test_all_21_specs_present_and_unique(self):
        assert len(PLUGIN_COMMAND_SPECS) == 21
        ids = [s.cmd_id for s in PLUGIN_COMMAND_SPECS]
        kinds = [s.kind for s in PLUGIN_COMMAND_SPECS]
        norm_titles = [s.title.strip().lower() for s in PLUGIN_COMMAND_SPECS]

        assert len(set(ids)) == 21
        assert len(set(kinds)) == 21
        assert len(set(norm_titles)) == 21
        assert tuple(kinds) == EXPECTED_21_KINDS

        for spec in PLUGIN_COMMAND_SPECS:
            assert isinstance(spec, PluginCommandSpec)
            assert spec.cmd_id == f'plugin.{spec.kind}'
            assert spec.category
            assert spec.keywords
            assert spec.contexts
            assert spec.description
            assert get_plugin_command(spec.cmd_id) is spec
            assert get_plugin_command(spec.kind) is spec

        with pytest.raises(KeyError):
            get_plugin_command('plugin.does_not_exist')

    def test_all_19_plugin_kinds_exist_on_part(self):
        for kind in EXPECTED_19_PLUGIN_KINDS:
            assert hasattr(Part, kind), f'Part.{kind} is missing'

    @pytest.mark.parametrize('kind', EXPECTED_21_KINDS)
    def test_emitted_snippet_parses_and_passes_kenforma_check(self, kind, tmp_path):
        snippet = emit_plugin_snippet(kind)
        # 1. Valid Python AST on its own
        ast.parse(snippet)

        # 2. Full .kenforma script passes kenforma_check cleanly (0 errors)
        preamble = _BASE_BLOCK_HEADER
        if kind == 'indent':
            preamble += _TOOL_PREAMBLE
        if kind == 'dfm_analysis_overlay':
            # DFM evaluation uses OCC; plain-tier verifies import & signature cleanly
            src = preamble + '\nfrom kenforma.analysis.dfm import run_dfm_report\nassert callable(run_dfm_report)\n'
        else:
            src = preamble + '\n' + snippet + '\n'

        kf_file = tmp_path / f'probe_{kind}.kenforma'
        kf_file.write_text(src, encoding='utf-8')
        rc = kenforma_check([str(kf_file)])
        assert rc == 0, f'{kind}: kenforma_check failed (exit={rc})'

    @pytest.mark.occ
    def test_dfm_overlay_emitted_snippet_runs_end_to_end(self, tmp_path):
        snippet = emit_plugin_snippet('dfm_analysis_overlay')
        kf_file = tmp_path / 'probe_dfm_occ.kenforma'
        kf_file.write_text(_BASE_BLOCK_HEADER + '\n' + snippet + '\n', encoding='utf-8')
        assert kenforma_check([str(kf_file)]) == 0


def test_fresh_subprocess_zero_occ_and_zero_qt_import_probe():
    code = (
        'import sys\n'
        'import kenforma.ui.product_commands.plugin_commands as pc\n'
        'assert len(pc.PLUGIN_COMMAND_SPECS) == 21\n'
        'bad = [m for m in sys.modules if m == "OCC" or m.startswith("OCC.") '
        'or m == "PyQt6" or m.startswith("PyQt6.")]\n'
        'assert not bad, f"Unexpected OCC/PyQt6 imports: {bad}"\n'
        'print("ZERO_OCC_QT_OK")\n'
    )
    proc = subprocess.run(
        [sys.executable, '-c', code],
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0, proc.stderr or proc.stdout
    assert 'ZERO_OCC_QT_OK' in proc.stdout
