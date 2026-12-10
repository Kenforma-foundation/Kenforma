"""Design tables: spreadsheet / CSV driver for part configurations.

B-rep volume lives in ``tests/test_part_configurations_occ.py``.
"""

from __future__ import annotations

import pytest

import math

from kenforma.part import Material, Part
from kenforma.part.design_table import (
    DESIGN_TABLE_VERSION,
    design_table_to_csv,
    parse_design_table,
)
from kenforma.part.configuration import DEFAULT_CONFIGURATION_NAME
from kenforma.part.feature_names import FeatureNameError
from kenforma.runner import KenformaRunner
from kenforma.units import UnitSystem, degree, mm


def _part(name='block'):
    return Part(
        units=UnitSystem(length=mm, angle=degree),
        name=name,
        material=Material.aluminum(),
    )


def _box(part, *, size=10.0, depth=10.0, name='Pad', hole=False):
    zero = 0.0 * mm
    side = size * mm

    @part.sketch(part.XY_plane, name=f'{name}_profile')
    def profile(sk, zero=zero, side=side):
        sk.polyline(
            [(zero, zero), (side, zero), (side, side), (zero, side)],
            name='outline',
        )
        return sk

    pad = part.extrude(profile, depth=depth * mm, name=name)
    hole_feat = None
    if hole:
        r = 2.0 * mm

        @part.sketch(part.XY_plane, name=f'{name}_hole')
        def hole_profile(sk, r=r):
            o = sk.point(5.0 * mm, 5.0 * mm, name='O')
            sk.circle(o, radius=r, name='C')
            return sk

        hole_feat = part.cut_extrude(hole_profile, depth=depth * mm, name='Hole')
    return pad, hole_feat


_THIN_TABLE = [
    ['$CONFIGURATION', 'Pad.depth', '$STATE@Hole'],
    ['Default', 10.0 * mm, 'U'],
    ['Thin', 4.0 * mm, 'S'],
]


class TestDesignTableApply:
    def test_grid_creates_and_fills_rows(self):
        part = _part()
        _box(part, depth=10.0, hole=True)
        part.design_table(_THIN_TABLE, active='Thin')
        assert part.configurations == ('Default', 'Thin')
        assert part.active_configuration == 'Thin'
        assert part.get_feature('Pad').params['depth_si'] == pytest.approx(0.004)
        assert part.get_feature('Hole').suppressed is True
        assert part.resolved_param('Pad', 'depth', config='Default') == pytest.approx(0.010)
        assert part.resolved_suppressed('Hole', config='Default') is False

    def test_apply_design_table_is_the_same_walk(self):
        part = _part()
        _box(part, depth=10.0, hole=True)
        part.apply_design_table(_THIN_TABLE, active='Thin')
        assert part.active_configuration == 'Thin'
        assert part.get_feature('Pad').params['depth_si'] == pytest.approx(0.004)

    def test_keeps_unlisted_configurations(self):
        part = _part()
        _box(part, depth=10.0)
        part.add_configuration('Wide')
        part.set_override('Wide', 'Pad', 'depth', 20.0 * mm)
        part.design_table([
            ['$CONFIGURATION', 'Pad.depth'],
            ['Thin', 4.0 * mm],
        ])
        assert part.configurations == ('Default', 'Wide', 'Thin')
        assert part.resolved_param('Pad', 'depth', config='Wide') == pytest.approx(0.020)
        assert part.resolved_param('Pad', 'depth', config='Thin') == pytest.approx(0.004)

    def test_unknown_param_refuses_and_writes_nothing(self):
        part = _part()
        _box(part)
        with pytest.raises(ValueError, match='has no parameter'):
            part.design_table([
                ['$CONFIGURATION', 'Pad.nope'],
                ['Thin', 4.0 * mm],
            ])
        assert part.configurations == ('Default',)

    def test_dollar_active_column_selects_the_row(self):
        part = _part()
        _box(part, depth=10.0)
        part.design_table([
            ['$CONFIGURATION', 'Pad.depth', '$ACTIVE'],
            ['Default', 10.0 * mm, ''],
            ['Thin', 4.0 * mm, 'Y'],
        ])
        assert part.active_configuration == 'Thin'
        assert part.get_feature('Pad').params['depth_si'] == pytest.approx(0.004)

    def test_property_column_is_later_slice(self):
        part = _part()
        _box(part)
        with pytest.raises(
                ValueError,
                match='configuration property'):
            part.design_table([
                ['$CONFIGURATION', '$PARTNUMBER'],
                ['Thin', 'BLK-THIN'],
            ])
        assert part.configurations == ('Default',)

    def test_bad_state_refuses(self):
        part = _part()
        _box(part, hole=True)
        with pytest.raises(ValueError, match='is not S or U'):
            part.design_table([
                ['$CONFIGURATION', '$STATE@Hole'],
                ['Thin', 'maybe'],
            ])

    def test_records_form(self):
        part = _part()
        _box(part, depth=10.0, hole=True)
        part.design_table([
            {'$CONFIGURATION': 'Default', 'Pad.depth': 10.0 * mm, '$STATE@Hole': 'U'},
            {'$CONFIGURATION': 'Thin', 'Pad.depth': 4.0 * mm, '$STATE@Hole': 'S'},
        ], active='Thin')
        assert part.active_configuration == 'Thin'
        assert part.get_feature('Hole').suppressed is True

    def test_getter_round_trips(self):
        part = _part()
        _box(part, depth=10.0, hole=True)
        part.design_table(_THIN_TABLE, active='Thin')
        emitted = part.design_table()
        assert emitted['version'] == DESIGN_TABLE_VERSION
        assert emitted['active'] == 'Thin'
        assert emitted['headers'][0] == '$CONFIGURATION'
        assert 'Pad.depth' in emitted['headers']
        assert '$STATE@Hole' in emitted['headers']
        other = _part()
        _box(other, depth=10.0, hole=True)
        other.design_table(emitted, active='Thin')
        assert other.get_feature('Pad').params['depth_si'] == pytest.approx(0.004)
        assert other.get_feature('Hole').suppressed is True

    def test_csv_path_and_text(self, tmp_path):
        part = _part()
        _box(part, depth=10.0, hole=True)
        part.design_table(_THIN_TABLE, active='Thin')
        csv_text = design_table_to_csv(part.design_table())
        assert '$CONFIGURATION' in csv_text
        path = tmp_path / 'variants.csv'
        path.write_text(csv_text, encoding='utf-8')
        other = _part()
        _box(other, depth=10.0, hole=True)
        other.design_table(path, active='Thin')
        assert other.get_feature('Pad').params['depth_si'] == pytest.approx(0.004)
        third = _part()
        _box(third, depth=10.0, hole=True)
        third.design_table(csv_text, active='Thin')
        assert third.get_feature('Hole').suppressed is True

    def test_unit_string_cells(self):
        part = _part()
        _box(part, depth=10.0)
        part.design_table([
            ['$CONFIGURATION', 'Pad.depth'],
            ['Thin', '4 mm'],
        ], active='Thin')
        assert part.get_feature('Pad').params['depth_si'] == pytest.approx(0.004)

    def test_one_undo_group(self):
        part = _part()
        _box(part, depth=10.0, hole=True)
        part._undo_stack.clear()
        part._undo_labels.clear()
        part.design_table(_THIN_TABLE, active='Thin')
        assert part.undo_history[-1] == 'apply design table'
        assert part.active_configuration == 'Thin'
        assert part.undo() is True
        assert part.configurations == ('Default',)
        assert part.active_configuration == DEFAULT_CONFIGURATION_NAME
        assert part.get_feature('Pad').params['depth_si'] == pytest.approx(0.010)

    def test_file_round_trip(self, tmp_path):
        source = """\
from kenforma.color import ColorRegistry
from kenforma.part import Material, Part
from kenforma.units import UnitSystem, mm

part = Part(
    name='block',
    units=UnitSystem('mm', 'degree'),
    material=Material.aluminum(),
    registry=ColorRegistry(),
)
side = 10.0 * mm
zero = 0.0 * mm

@part.sketch(part.XY_plane, name='pad_profile')
def pad_profile(sk):
    sk.polyline(
        [(zero, zero), (side, zero), (side, side), (zero, side)],
        name='outline',
    )
    return sk

part.extrude(pad_profile, depth=10.0 * mm, name='Pad')

@part.sketch(part.XY_plane, name='hole_profile')
def hole_profile(sk):
    o = sk.point(5.0 * mm, 5.0 * mm, name='O')
    sk.circle(o, radius=2.0 * mm, name='C')
    return sk

part.cut_extrude(hole_profile, depth=10.0 * mm, name='Hole')
part.design_table([
    ['$CONFIGURATION', 'Pad.depth', '$STATE@Hole'],
    ['Default', 10.0 * mm, 'U'],
    ['Thin', 4.0 * mm, 'S'],
], active='Thin')
"""
        path = tmp_path / 'table.kenforma'
        path.write_text(source, encoding='utf-8')
        first = KenformaRunner().run(str(path))
        assert first.success and first.part is not None
        assert first.part.active_configuration == 'Thin'
        assert first.part.get_feature('Pad').params['depth_si'] == pytest.approx(0.004)
        copy = tmp_path / 'table_reload.kenforma'
        copy.write_text(path.read_text(encoding='utf-8'), encoding='utf-8')
        second = KenformaRunner().run(str(copy))
        assert second.success and second.part is not None
        from kenforma.geometry.hashing import part_geometry_hash
        assert part_geometry_hash(first.part) == part_geometry_hash(second.part)


class TestDesignTableParse:
    def test_missing_name_column_refuses(self):
        with pytest.raises(ValueError, match='CONFIGURATION'):
            parse_design_table([
                ['Pad.depth'],
                [4.0 * mm],
            ])

    def test_dict_headers_and_active(self):
        payload = parse_design_table({
            'version': 1,
            'active': 'Thin',
            'headers': ['$CONFIGURATION', 'Pad.depth'],
            'rows': [
                ['Default', 10.0 * mm],
                ['Thin', 4.0 * mm],
            ],
        })
        assert payload['active'] == 'Thin'
        assert [row['name'] for row in payload['rows']] == ['Default', 'Thin']
        assert payload['rows'][1]['params']['Pad']['depth'] == 4.0 * mm


def _second_pad(part, *, depth=20.0, name='Pad'):
    zero = 0.0 * mm
    side = 10.0 * mm

    @part.sketch(part.XY_plane, name='pad_profile_2')
    def profile(sk, zero=zero, side=side):
        sk.polyline(
            [(zero, zero), (side, zero), (side, side), (zero, side)],
            name='outline2',
        )
        return sk

    return part.extrude(profile, depth=depth * mm, name=name)


class TestRound1FollowUps:
    def test_comma_decimal_raises(self):
        part = _part()
        _box(part)
        with pytest.raises(ValueError, match='comma'):
            part.design_table([
                ['$CONFIGURATION', 'Pad.depth'],
                ['Thin', '4,5 mm'],
            ])
        assert part.configurations == ('Default',)
        with pytest.raises(ValueError, match='comma'):
            parse_design_table(
                '$CONFIGURATION,Pad.depth\nThin,"1,000 mm"\n')

    def test_unknown_feature_raises(self):
        part = _part()
        _box(part)
        with pytest.raises(FeatureNameError, match="No feature is named 'Pda'"):
            part.design_table([
                ['$CONFIGURATION', 'Pda.depth'],
                ['Thin', 4.0 * mm],
            ])
        assert part.configurations == ('Default',)

    def test_ambiguous_feature_raises(self):
        part = _part()
        _box(part)
        _second_pad(part)
        with pytest.raises(FeatureNameError, match='Pad'):
            part.design_table([
                ['$CONFIGURATION', 'Pad.depth'],
                ['Thin', 4.0 * mm],
            ])
        assert part.configurations == ('Default',)

    def test_unitless_count_and_bool_cells(self):
        part = _part()
        pad, _ = _box(part)
        row = part.pattern_linear(
            pad, direction='+X', spacing=10 * mm, count=3, name='Row')
        part.design_table([
            ['$CONFIGURATION', 'Row.count', 'Pad.symmetric'],
            ['Many', '5', 'true'],
        ], active='Many')
        assert row.params['count'] == 5
        assert isinstance(row.params['count'], int)
        assert pad.params['symmetric'] is True

    def test_angle_csv_round_trips_in_model_units(self):
        part = _part()
        pad, _ = _box(part)
        ring = part.pattern_circular(
            pad, count=4, angle=90 * degree, name='Ring')
        part.design_table([
            ['$CONFIGURATION', 'Ring.angle'],
            ['Spun', '45 deg'],
        ], active='Spun')
        assert ring.params['angle_rad'] == pytest.approx(math.radians(45))
        emitted = part.design_table()
        csv_text = design_table_to_csv(emitted)
        assert 'deg' in csv_text
        assert '0.785' not in csv_text
        assert not re_search_metres_as_angle(csv_text)
        other = _part()
        other_pad, _ = _box(other)
        other.pattern_circular(
            other_pad, count=4, angle=90 * degree, name='Ring')
        other.design_table(csv_text, active='Spun')
        assert other.get_feature('Ring').params['angle_rad'] == pytest.approx(
            math.radians(45))

    def test_utf8_bom_is_stripped(self, tmp_path):
        part = _part()
        _box(part, depth=10.0)
        text = '\ufeff$CONFIGURATION,Pad.depth\nThin,4 mm\n'
        part.design_table(text, active='Thin')
        assert part.get_feature('Pad').params['depth_si'] == pytest.approx(0.004)
        path = tmp_path / 'bom.csv'
        path.write_bytes(b'\xef\xbb\xbf$CONFIGURATION,Pad.depth\nThin,6 mm\n')
        other = _part()
        _box(other, depth=10.0)
        other.design_table(path, active='Thin')
        assert other.get_feature('Pad').params['depth_si'] == pytest.approx(0.006)

    def test_occurrence_stem_splits_on_last_dot(self):
        part = _part()
        first, _ = _box(part, depth=10.0)
        second = _second_pad(part, depth=20.0)
        part.design_table([
            ['$CONFIGURATION', 'Pad.occ_2.depth'],
            ['Thin', 4.0 * mm],
        ], active='Thin')
        assert first.params['depth_si'] == pytest.approx(0.010)
        assert second.params['depth_si'] == pytest.approx(0.004)
        emitted = part.design_table()
        assert 'Pad.occ_2.depth' in emitted['headers']
        other = _part()
        _box(other, depth=10.0)
        other_second = _second_pad(other, depth=20.0)
        other.design_table(emitted, active='Thin')
        assert other_second.params['depth_si'] == pytest.approx(0.004)

    def test_duplicate_columns_refuse(self):
        part = _part()
        _box(part)
        with pytest.raises(ValueError, match='duplicate column'):
            part.design_table([
                ['$CONFIGURATION', 'Pad.depth', 'Pad.depth'],
                ['Thin', 4.0 * mm, 5.0 * mm],
            ])
        assert part.configurations == ('Default',)

    def test_nan_and_inf_refuse(self):
        part = _part()
        _box(part)
        with pytest.raises(ValueError, match='finite'):
            part.design_table([
                ['$CONFIGURATION', 'Pad.depth'],
                ['Thin', 'nan mm'],
            ])
        with pytest.raises(ValueError, match='finite'):
            part.design_table([
                ['$CONFIGURATION', 'Pad.depth'],
                ['Thin', 'inf mm'],
            ])
        assert part.configurations == ('Default',)

    def test_semicolon_delimiter_refuses_clearly(self):
        with pytest.raises(ValueError, match='semicolon-delimited'):
            parse_design_table(
                '$CONFIGURATION;Pad.depth\nThin;4 mm\n')

    def test_relative_csv_resolves_against_source_not_cwd(
            self, tmp_path, monkeypatch):
        src = tmp_path / 'src'
        cwd = tmp_path / 'cwd'
        src.mkdir()
        cwd.mkdir()
        (src / 'variants.csv').write_text(
            '$CONFIGURATION,Pad.depth\nThin,4 mm\n', encoding='utf-8')
        (cwd / 'variants.csv').write_text(
            '$CONFIGURATION,Pad.depth\nThin,9 mm\n', encoding='utf-8')
        source = """\
from kenforma.part import Material, Part
from kenforma.units import UnitSystem, mm
part = Part(
    name='block',
    units=UnitSystem('mm', 'degree'),
    material=Material.aluminum(),
)
zero = 0.0 * mm
side = 10.0 * mm
@part.sketch(part.XY_plane, name='pad_profile')
def pad_profile(sk):
    sk.polyline([(zero, zero), (side, zero), (side, side), (zero, side)])
    return sk
part.extrude(pad_profile, depth=10.0 * mm, name='Pad')
part.design_table('variants.csv', active='Thin')
"""
        kenforma = src / 'block.kenforma'
        kenforma.write_text(source, encoding='utf-8')
        monkeypatch.chdir(cwd)
        result = KenformaRunner().run(str(kenforma))
        assert result.success and result.part is not None
        assert result.part.get_feature('Pad').params['depth_si'] == pytest.approx(0.004)


class TestRound2FollowUps:
    @pytest.mark.parametrize('cell', [
        '1 500 mm',
        '12 000 mm',
        '4 5 mm',
        '4, 5 mm',
        '2 mm 3',
        '1\u00a0500 mm',
        '1\u202f500 mm',
        '1\u2009500 mm',
    ])
    def test_multi_number_quantity_refuses(self, cell):
        part = _part()
        _box(part)
        with pytest.raises(ValueError, match='more than one number|comma'):
            part.design_table([
                ['$CONFIGURATION', 'Pad.depth'],
                ['Thin', cell],
            ])
        assert part.configurations == ('Default',)

    def test_relative_csv_falls_back_to_cwd(self, tmp_path, monkeypatch):
        cwd = tmp_path / 'cwd'
        cwd.mkdir()
        name = 'cwd_only_variants.csv'
        (cwd / name).write_text(
            '$CONFIGURATION,Pad.depth\nThin,4 mm\n', encoding='utf-8')
        monkeypatch.chdir(cwd)
        part = _part()
        _box(part, depth=10.0)
        part.design_table(name, active='Thin')
        assert part.get_feature('Pad').params['depth_si'] == pytest.approx(0.004)

    def test_comma_in_free_text_string_param_is_kept(self):
        part = _part()
        pad, _ = _box(part)
        row = part.pattern_linear(
            pad, direction='+X', spacing=10 * mm, count=3, name='Row')
        part.design_table([
            ['$CONFIGURATION', 'Row.direction'],
            ['Alt', '1,2 leftover'],
        ], active='Alt')
        assert row.params['direction'] == '1,2 leftover'
        assert part.configurations == ('Default', 'Alt')

    def test_bare_scientific_parses_as_float(self):
        payload = parse_design_table([
            ['$CONFIGURATION', 'Row.count'],
            ['Many', '1e3'],
        ])
        value = payload['rows'][0]['params']['Row']['count']
        assert value == pytest.approx(1000.0)
        assert isinstance(value, float)
        part = _part()
        pad, _ = _box(part)
        row = part.pattern_linear(
            pad, direction='+X', spacing=10 * mm, count=3, name='Row')
        part.design_table([
            ['$CONFIGURATION', 'Row.count'],
            ['Many', '1e3'],
        ], active='Many')
        assert row.params['count'] == 1000
        assert isinstance(row.params['count'], int)


class TestRound3FollowUps:
    @pytest.mark.parametrize('cell', ['m', 'mm', 'inch', 'deg'])
    def test_unit_only_cells_refuse(self, cell):
        part = _part()
        _box(part)
        with pytest.raises(ValueError, match='leading number|unit alone'):
            part.design_table([
                ['$CONFIGURATION', 'Pad.depth'],
                ['Thin', cell],
            ])
        assert part.configurations == ('Default',)

    def test_non_leading_number_refuses(self):
        cell = 'mm 3'
        part = _part()
        _box(part)
        with pytest.raises(ValueError, match='leading number|unit alone'):
            part.design_table([
                ['$CONFIGURATION', 'Pad.depth'],
                ['Thin', cell],
            ])
        assert part.configurations == ('Default',)

    @pytest.mark.parametrize('cell', ['mm**2', 'm^2', '3 mm**2', '3 mm^2'])
    def test_unit_power_refuses(self, cell):
        part = _part()
        _box(part)
        with pytest.raises(ValueError, match='unit power'):
            part.design_table([
                ['$CONFIGURATION', 'Pad.depth'],
                ['Thin', cell],
            ])
        assert part.configurations == ('Default',)

    def test_repeated_sign_refuses(self):
        part = _part()
        _box(part)
        with pytest.raises(ValueError, match='repeated sign'):
            part.design_table([
                ['$CONFIGURATION', 'Pad.depth'],
                ['Thin', '--3 mm'],
            ])
        assert part.configurations == ('Default',)

    def test_split_unit_refuses(self):
        part = _part()
        _box(part)
        with pytest.raises(ValueError, match='split unit'):
            part.design_table([
                ['$CONFIGURATION', 'Pad.depth'],
                ['Thin', '3 m m'],
            ])
        assert part.configurations == ('Default',)

    @pytest.mark.parametrize('cell', ['1,5', '1 500'])
    def test_unitless_locale_on_length_refuses(self, cell):
        part = _part()
        _box(part)
        with pytest.raises(ValueError, match='not a number'):
            part.design_table([
                ['$CONFIGURATION', 'Pad.depth'],
                ['Thin', cell],
            ])
        assert part.configurations == ('Default',)

    @pytest.mark.parametrize('cell', ['1,5', '1 500'])
    def test_unitless_locale_on_count_refuses(self, cell):
        part = _part()
        pad, _ = _box(part)
        part.pattern_linear(
            pad, direction='+X', spacing=10 * mm, count=3, name='Row')
        with pytest.raises(ValueError, match='not a number'):
            part.design_table([
                ['$CONFIGURATION', 'Row.count'],
                ['Many', cell],
            ])
        assert part.configurations == ('Default',)

    def test_unitless_locale_on_string_param_is_kept(self):
        part = _part()
        pad, _ = _box(part)
        row = part.pattern_linear(
            pad, direction='+X', spacing=10 * mm, count=3, name='Row')
        part.design_table([
            ['$CONFIGURATION', 'Row.direction'],
            ['Alt', '1 500 leftover'],
        ], active='Alt')
        assert row.params['direction'] == '1 500 leftover'
        assert part.configurations == ('Default', 'Alt')

    @pytest.mark.parametrize('cell', ['1.5', '1e-1', '2.5e0'])
    def test_count_non_integral_refuses(self, cell):
        part = _part()
        pad, _ = _box(part)
        part.pattern_linear(
            pad, direction='+X', spacing=10 * mm, count=3, name='Row')
        with pytest.raises(ValueError, match='integer'):
            part.design_table([
                ['$CONFIGURATION', 'Row.count'],
                ['Many', cell],
            ])
        assert part.configurations == ('Default',)

    @pytest.mark.parametrize('cell, metres', [
        ('4.0 * mm', 0.004),
        ('4 mm', 0.004),
        ('3mm', 0.003),
        ('-3 mm', -0.003),
    ])
    def test_leading_number_quantity_still_applies(self, cell, metres):
        part = _part()
        _box(part, depth=10.0)
        part.design_table([
            ['$CONFIGURATION', 'Pad.depth'],
            ['Thin', cell],
        ], active='Thin')
        assert part.get_feature('Pad').params['depth_si'] == pytest.approx(metres)

    @pytest.mark.parametrize('cell, expected', [
        ('1e3', 1000),
        ('5.0', 5),
        ('2e0', 2),
    ])
    def test_count_integral_float_coerces(self, cell, expected):
        part = _part()
        pad, _ = _box(part)
        row = part.pattern_linear(
            pad, direction='+X', spacing=10 * mm, count=3, name='Row')
        part.design_table([
            ['$CONFIGURATION', 'Row.count'],
            ['Many', cell],
        ], active='Many')
        assert row.params['count'] == expected
        assert isinstance(row.params['count'], int)


def re_search_metres_as_angle(csv_text: str) -> bool:
    """True if an angle cell was dumped as metres (the S3 bug)."""
    for line in csv_text.splitlines()[1:]:
        if ' m' in line or line.endswith('m'):
            if 'mm' not in line and 'deg' not in line:
                return True
    return False
