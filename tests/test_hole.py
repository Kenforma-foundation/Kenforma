"""
tests/test_hole.py
==================
The Hole Wizard–class size chart.

``kenforma.hole.hole_spec`` is the lookup ``Part.hole`` uses: a fastener
size becomes clearance / tap-drill / counterbore / countersink numbers
plus an optional thread spec. Pure Python — no Qt, no OCC.

Run with:
    pytest tests/test_hole.py -v
"""

from __future__ import annotations

import pytest

from kenforma.hole import (
    HOLE_KINDS, HOLE_WIZARD_KINDS, SLOT_HOLE_KINDS, METRIC_SIZES, UN_SIZES,
    common_sizes, countersink_cone, countersink_export_cone, default_size,
    hole_chart_note, hole_spec,
)


class TestHoleSpec:

    def test_metric_simple_is_iso_273_medium(self):
        row = hole_spec('M8', kind='simple')
        assert row.kind == 'simple'
        assert row.standard == 'ISO'
        assert row.fit == 'medium'
        assert row.size == 'M8'
        assert row.clearance_dia_mm == pytest.approx(9.0, abs=1e-6)
        assert row.thread is not None
        assert row.thread.name == 'M8'

    def test_tapped_uses_the_tap_drill(self):
        row = hole_spec('M8x1.25', kind='tapped')
        assert row.kind == 'tapped'
        assert row.bore_dia == pytest.approx(row.tap_drill)
        assert row.tap_drill_mm == pytest.approx(row.thread.tap_drill_mm)

    def test_counterbore_is_a_socket_head_pocket(self):
        row = hole_spec('M8', kind='counterbore')
        assert row.counterbore_dia * 25.4 == pytest.approx(14.0, abs=1e-6)
        assert row.counterbore_depth * 25.4 == pytest.approx(8.6, abs=1e-6)

    def test_countersink_is_twice_nominal_at_90(self):
        row = hole_spec('M8', kind='countersink')
        assert row.countersink_dia * 25.4 == pytest.approx(16.0, abs=1e-6)
        assert row.countersink_angle_deg == 90.0

    def test_un_simple_is_asme_normal_fit(self):
        row = hole_spec('1/4-20', kind='simple')
        assert row.standard == 'UN'
        assert row.fit == 'normal'
        assert row.size == '1/4'
        assert row.clearance_dia == pytest.approx(0.281, abs=1e-4)
        assert row.thread.name == '1/4-20'

    def test_un_countersink_is_82_degrees(self):
        row = hole_spec('#10-24', kind='countersink')
        assert row.countersink_angle_deg == 82.0
        assert row.size == '#10'
        # Pinned: omitted fit is the B18.2.8 normal, not the old 0.196 in.
        assert row.bore_dia == pytest.approx(0.221, abs=1e-6)

    def test_countersink_cone_depth_is_the_truncated_cone(self):
        depth, r_large, r_small = countersink_cone(16.0, 9.0, 90.0)
        assert r_large == pytest.approx(8.0)
        assert r_small == pytest.approx(4.5)
        assert depth == pytest.approx(3.5)

    def test_export_cone_reads_the_viewport_stamps(self):
        r_large, r_small, depth, angle = countersink_export_cone({
            'hole_role': 'countersink',
            'hole_countersink_dia_si': 0.016,
            'hole_diameter_si': 0.009,
            'hole_countersink_angle_deg': 90.0,
            'hole_countersink_depth_si': 0.0035,
        })
        assert r_large == pytest.approx(0.008)
        assert r_small == pytest.approx(0.0045)
        assert depth == pytest.approx(0.0035)
        assert angle == 90.0

    def test_export_cone_refuses_a_bore_sibling(self):
        with pytest.raises(ValueError, match="hole_role='countersink'"):
            countersink_export_cone({
                'hole_role': 'bore',
                'hole_countersink_dia_si': 0.016,
                'hole_diameter_si': 0.009,
                'hole_countersink_angle_deg': 90.0,
            })

    def test_export_cone_refuses_missing_stamps(self):
        with pytest.raises(ValueError, match='missing #656 cone stamps'):
            countersink_export_cone({'hole_role': 'countersink'})

    def test_export_cone_refuses_a_degenerate_frustum(self):
        with pytest.raises(ValueError, match='truncated cone'):
            countersink_export_cone({
                'hole_role': 'countersink',
                'hole_countersink_dia_si': 0.009,
                'hole_diameter_si': 0.009,
                'hole_countersink_angle_deg': 90.0,
                'hole_countersink_depth_si': 0.0035,
            })

    def test_chart_note_names_the_sink(self):
        assert '90°' in hole_chart_note('countersink', 'M8', unit='mm')
        assert '16' in hole_chart_note('countersink', 'M8', unit='mm')
        assert hole_chart_note('countersink', 'nonsense', unit='mm') == ''

    def test_thread_override(self):
        row = hole_spec('M8', kind='tapped', thread='M8x1')
        assert row.thread.name == 'M8x1'

    def test_unknown_kind(self):
        with pytest.raises(ValueError, match='Unknown hole kind'):
            hole_spec('M8', kind='wizard')

    def test_slot_kinds_share_the_circular_chart(self):
        simple = hole_spec('M8', kind='simple')
        slot = hole_spec('M8', kind='slot')
        assert slot.kind == 'slot'
        assert slot.clearance_dia == simple.clearance_dia
        cbore = hole_spec('M8', kind='counterbore')
        cbore_slot = hole_spec('M8', kind='counterbore_slot')
        assert cbore_slot.kind == 'counterbore_slot'
        assert cbore_slot.counterbore_dia == cbore.counterbore_dia
        csk = hole_spec('M8', kind='countersink')
        csk_slot = hole_spec('M8', kind='countersink_slot')
        assert csk_slot.kind == 'countersink_slot'
        assert csk_slot.countersink_dia == csk.countersink_dia

    def test_unknown_size(self):
        with pytest.raises(ValueError):
            hole_spec('nonsense', kind='simple')

    def test_empty_size(self):
        with pytest.raises(ValueError, match='empty'):
            hole_spec('', kind='simple')


class TestOfferedSizes:

    def test_kinds_are_the_four(self):
        assert HOLE_KINDS == ('simple', 'tapped', 'counterbore', 'countersink')
        assert SLOT_HOLE_KINDS == (
            'slot', 'counterbore_slot', 'countersink_slot')
        assert 'advanced' in HOLE_WIZARD_KINDS

    def test_metric_file_lists_metric_first(self):
        sizes = common_sizes(unit='mm')
        assert sizes[:3] == METRIC_SIZES[:3]
        assert '1/4-20' in sizes

    def test_inch_file_lists_un_first(self):
        sizes = common_sizes(unit='inch')
        assert sizes[:3] == UN_SIZES[:3]
        assert 'M8' in sizes

    def test_default_size_follows_the_file_unit(self):
        assert default_size(unit='mm') == 'M8'
        assert default_size(unit='inch') == '1/4-20'

    def test_standard_lists_one_chart(self):
        assert common_sizes(standard='ISO') == METRIC_SIZES
        assert common_sizes(standard='ANSI') == UN_SIZES
        assert '1/4-20' not in common_sizes(standard='ISO')
        assert 'M8' not in common_sizes(standard='ANSI')


# ISO 273:1979 fine / medium / coarse, millimetres. Published literals,
# not the dict in kenforma.hole_data.
_ISO_273_MM = {
    'M3':  (3.2,  3.4,  3.6),
    'M4':  (4.3,  4.5,  4.8),
    'M5':  (5.3,  5.5,  5.8),
    'M6':  (6.4,  6.6,  7.0),
    'M8':  (8.4,  9.0,  10.0),
    'M10': (10.5, 11.0, 12.0),
    'M12': (13.0, 13.5, 14.5),
    'M14': (15.0, 15.5, 16.5),
    'M16': (17.0, 17.5, 18.5),
    'M18': (19.0, 20.0, 21.0),
    'M20': (21.0, 22.0, 24.0),
    'M22': (23.0, 24.0, 26.0),
    'M24': (25.0, 26.0, 28.0),
    'M27': (28.0, 30.0, 32.0),
    'M30': (31.0, 33.0, 35.0),
}
_ISO_FIT_NAMES = ('fine', 'medium', 'coarse')

# ASME B18.2.8-1999 Table 2 close / normal / loose minima, inches.
_B18_2_8_IN = {
    '#6':   (0.154, 0.170, 0.185),
    '#8':   (0.180, 0.196, 0.213),
    '#10':  (0.206, 0.221, 0.238),
    '1/4':  (0.266, 0.281, 0.297),
    '5/16': (0.328, 0.344, 0.359),
    '3/8':  (0.391, 0.406, 0.422),
    '7/16': (0.453, 0.469, 0.484),
    '1/2':  (0.531, 0.562, 0.609),
    '5/8':  (0.656, 0.688, 0.734),
    '3/4':  (0.781, 0.812, 0.906),
    '7/8':  (0.906, 0.938, 1.031),
    '1':    (1.031, 1.094, 1.156),
}
_UN_FIT_NAMES = ('close', 'normal', 'loose')

# Kenforma legacy normals. No B18.2.8 row.
_LEGACY_NORMAL_IN = {'#12': 0.221, '9/16': 0.594}


class TestEveryFitRow:

    def test_every_iso_273_row(self):
        assert len(_ISO_273_MM) * len(_ISO_FIT_NAMES) == 45
        for size, triple in _ISO_273_MM.items():
            for fit, mm in zip(_ISO_FIT_NAMES, triple):
                row = hole_spec(size, kind='simple', fit=fit)
                assert row.fit == fit
                assert row.clearance_dia_mm == pytest.approx(mm, abs=1e-6)

    def test_every_b18_row_and_legacy_normal(self):
        assert len(_B18_2_8_IN) * len(_UN_FIT_NAMES) == 36
        for size, triple in _B18_2_8_IN.items():
            for fit, inches in zip(_UN_FIT_NAMES, triple):
                row = hole_spec(size, kind='simple', fit=fit)
                assert row.fit == fit
                assert row.clearance_dia == pytest.approx(inches, abs=1e-6)
        for size, inches in _LEGACY_NORMAL_IN.items():
            row = hole_spec(size, kind='simple', fit='normal')
            assert row.clearance_dia == pytest.approx(inches, abs=1e-6)

    def test_half_loose_and_number_10_close_can_fail(self):
        loose = hole_spec('1/2', kind='simple', fit='loose')
        close = hole_spec('#10', kind='simple', fit='close')
        normal = hole_spec('1/2', kind='simple', fit='normal')
        assert loose.clearance_dia == pytest.approx(0.609, abs=1e-6)
        assert close.clearance_dia == pytest.approx(0.206, abs=1e-6)
        assert normal.clearance_dia == pytest.approx(0.562, abs=1e-6)

    def test_coarse_and_close_chart_notes_name_the_diameter(self):
        coarse = hole_chart_note('simple', 'M8', unit='mm', fit='coarse')
        close = hole_chart_note('simple', '#10-24', unit='inch', fit='close')
        assert '10' in coarse
        assert '0.206' in close

    def test_fit_is_not_in_the_auto_name_token(self):
        medium = hole_spec('M8', kind='simple')
        coarse = hole_spec('M8', kind='simple', fit='coarse')
        assert medium.size == coarse.size == 'M8'
        assert medium.fit == 'medium'
        assert coarse.fit == 'coarse'


class TestFitRefusals:

    def test_close_on_number_12_raises(self):
        with pytest.raises(ValueError, match='legacy'):
            hole_spec('#12', kind='simple', fit='close')

    def test_loose_on_number_12_raises(self):
        with pytest.raises(ValueError, match='legacy'):
            hole_spec('#12', kind='simple', fit='loose')

    def test_close_on_nine_sixteenths_raises(self):
        with pytest.raises(ValueError, match='legacy'):
            hole_spec('9/16', kind='simple', fit='close')

    def test_loose_on_nine_sixteenths_raises(self):
        with pytest.raises(ValueError, match='legacy'):
            hole_spec('9/16', kind='simple', fit='loose')

    def test_other_standard_fit_raises(self):
        with pytest.raises(ValueError, match='ISO'):
            hole_spec('M8', kind='simple', fit='close')
        with pytest.raises(ValueError, match='UN'):
            hole_spec('1/4-20', kind='simple', fit='coarse')

    def test_tapped_hole_refuses_explicit_fit(self):
        with pytest.raises(ValueError, match='tapped'):
            hole_spec('M8', kind='tapped', fit='coarse')
        row = hole_spec('M8', kind='tapped')
        assert row.fit == 'medium'

    def test_custom_fit_on_a_chart_size_raises(self):
        with pytest.raises(ValueError, match='custom'):
            hole_spec('M8', kind='simple', fit='custom')

    def test_legacy_fit_raises(self):
        with pytest.raises(ValueError, match='UN'):
            hole_spec('1/4-20', kind='simple', fit='legacy')

    def test_a_blank_fit_is_the_omitted_class(self):
        assert hole_spec('M8', fit='').fit == 'medium'
        assert hole_spec('1/4-20', fit='').fit == 'normal'
        tapped = hole_spec('M8', kind='tapped', fit='')
        assert tapped.fit == 'medium'

    def test_a_missing_counterbore_names_the_size(self):
        for size in ('7/8', '#12', '9/16'):
            with pytest.raises(ValueError, match=size):
                hole_spec(size, kind='counterbore')


class TestHoleDataImportGuard:

    def test_importing_hole_data_is_stdlib_from_this_repo(self):
        """``hole_data`` loads only itself, from this checkout."""
        import os
        import subprocess
        import sys
        from pathlib import Path

        root = Path(__file__).resolve().parents[1]
        expected = (root / 'kenforma' / 'hole_data.py').resolve()
        code = (
            'import sys\n'
            'from pathlib import Path\n'
            'before = set(sys.modules)\n'
            'import kenforma.hole_data as data\n'
            'new = set(sys.modules) - before\n'
            'kenforma_mods = {\n'
            '    name for name in new\n'
            '    if name == "kenforma" or name.startswith("kenforma.")\n'
            '}\n'
            'assert kenforma_mods == {"kenforma", "kenforma.hole_data"}, '
            'kenforma_mods\n'
            'extra = set()\n'
            'for name in new:\n'
            '    if name == "kenforma" or name.startswith("kenforma."):\n'
            '        continue\n'
            '    extra.add(name.split(".", 1)[0])\n'
            'assert extra <= sys.stdlib_module_names, sorted(extra - '
            'sys.stdlib_module_names)\n'
            'for banned in ("OCC", "numpy", "kenforma.ui", "kenforma.hole", '
            '"kenforma.part", "kenforma.geometry"):\n'
            '    assert banned not in sys.modules, banned\n'
            f'assert Path(data.__file__).resolve() == Path({str(expected)!r})\n'
        )
        env = os.environ.copy()
        env['PYTHONPATH'] = str(root)
        subprocess.check_call(
            [sys.executable, '-c', code], cwd=str(root), env=env)
