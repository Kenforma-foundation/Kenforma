"""File, feature tree, Sketch on Plane, and sitting-sketch Import DXF. No display."""
from __future__ import annotations

from pathlib import Path

import ezdxf

from kenforma.ui.context_menu import KEY_SKETCH_IMPORT_DXF, sketch_canvas_entries
from kenforma.ui.dxf_import_source import (
    NEEDS_SKETCH, dxf_import_edits, dxf_import_ready, format_skip_summary,
)
from kenforma.ui.picking import Refusal
from kenforma.ui.primary_chrome import command_by_key

PART = (
    "from kenforma.units import mm, degree\n"
    "from kenforma.part import Part\n"
    "part = Part(name='plate')\n"
    "@part.sketch(part.XY_plane)\n"
    "def profile(sk):\n"
    "    return sk\n"
)


def test_palette_and_file_menu_import_dxf():
    row = command_by_key('import_dxf')
    assert row is not None
    assert (row.key, row.title, row.action_attr, row.group) == (
        'import_dxf', 'Import DXF…', '_import_dxf_action', 'File')
    ui_dir = Path(__file__).resolve().parents[1] / 'kenforma' / 'ui'
    src = (ui_dir / 'mainwindow.py').read_text(encoding='utf-8')
    sketch_src = (ui_dir / '_mw_sketch_tools.py').read_text(encoding='utf-8')
    assert "add_owned_menu(fm, '&Import'" in src
    assert 'im.addAction(self._import_dxf_action)' in src
    assert 'menu.addAction(self._import_dxf_sketch_action)' in src
    assert 'def _import_dxf(' in src
    assert 'dxf_import_ready' in src
    assert '_import_dxf_tree_action' not in src
    assert 'def _import_dxf_from_tree(' not in src
    assert 'dxf_import_requested' in src
    assert 'KEY_SKETCH_IMPORT_DXF' in (src + sketch_src)


def test_feature_tree_and_canvas_offer_import_dxf():
    from kenforma.ui.feature_tree_menu import COMMON_TREE_KEYS
    from kenforma.ui.grouped_menu import TREE_GROUPS
    assert 'import_dxf' in COMMON_TREE_KEYS
    assert TREE_GROUPS['import_dxf'] == 'common'
    tree = Path(__file__).resolve().parents[1].joinpath(
        'kenforma', 'ui', 'feature_tree.py').read_text(encoding='utf-8')
    assert "rows.append(('import_dxf', 'Import DXF…'))" in tree
    assert 'dxf_import_requested.emit' in tree
    labels = [entry.label for entry in sketch_canvas_entries()]
    assert 'Import DXF…' in labels
    keys = [entry.key for entry in sketch_canvas_entries()]
    assert KEY_SKETCH_IMPORT_DXF in keys
    assert keys.index(KEY_SKETCH_IMPORT_DXF) < keys.index('sketch_exit')


def test_no_part_or_no_sketch_is_the_same_sentence():
    assert NEEDS_SKETCH == 'Import DXF needs a sketch.'
    for part, name in ((None, 'profile'), (None, '')):
        got = dxf_import_ready(part, name)
        assert isinstance(got, Refusal)
        assert str(got) == NEEDS_SKETCH
    assert dxf_import_ready(object(), '') == ''
    assert dxf_import_ready(object(), 'profile') == 'profile'


def test_one_spline_skip_summary_contains_spline_and_1(tmp_path):
    doc = ezdxf.new('R2010')
    doc.header['$INSUNITS'] = 4
    doc.modelspace().add_line((0, 0), (4, 0))
    doc.modelspace().add_spline([(0, 0), (1, 1), (2, 0)])
    path = tmp_path / 'one_spline.dxf'
    doc.saveas(path)
    got = dxf_import_edits(PART, 'profile', path, units='mm', layer=None)
    assert not isinstance(got, Refusal), got
    assert got.summary == (
        'one_spline.dxf — $INSUNITS 4; using mm — Skipped: SPLINE 1')
    assert 'SPLINE 1' in got.summary
    assert format_skip_summary({('SPLINE', ''): 1}) == 'Skipped: SPLINE 1'
