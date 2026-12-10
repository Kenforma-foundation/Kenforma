"""Part configurations: overrides, suppress, save/load, undo, determinism.

B-rep volume lives in ``tests/test_part_configurations_occ.py``.
"""

from __future__ import annotations

import copy
import pickle
from pathlib import Path

import pytest

from kenforma.export import ITARViolationError, export_step
from kenforma.part import FeatureNode, Material, Part
from kenforma.part.active import skipped_dependents
from kenforma.part.configuration import (
    CONFIGURATION_ACTIVE_LOCKED,
    CONFIGURATION_DEFAULT_LOCKED,
    CONFIGURATION_EXISTS,
    CONFIGURATION_TABLE_NOT_DICT,
    CONFIGURATION_TABLE_VERSION,
    DEFAULT_CONFIGURATION_NAME,
    PartConfiguration,
    StaleConfigurationOverride,
    dimension_key,
    empty_configuration_table,
    factory_dimensions,
    feature_config_key,
    is_config_id_key,
    parse_configuration_table,
    resolved_param,
    resolved_suppressed,
)
from kenforma.part.feature_names import FeatureNameError
from kenforma.runner import Classification, KenformaRunner
from kenforma.units import UnitSystem, degree, mm


EXAMPLES = Path(__file__).parent.parent / 'examples'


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


def _constrained_flange(part):
    width = 6.0 * mm
    height = 4.0 * mm

    @part.sketch(part.XY_plane, name='flange_profile')
    def flange_profile(sk):
        a = sk.point(0.0 * mm, 0.0 * mm, name='A')
        b = sk.point(width, 0.0 * mm, name='B')
        c = sk.point(width, height, name='C')
        d = sk.point(0.0 * mm, height, name='D')
        l1 = sk.line(a, b, name='L1')
        l2 = sk.line(b, c, name='L2')
        l3 = sk.line(c, d, name='L3')
        l4 = sk.line(d, a, name='L4')
        sk.constrain(
            sk.coincident(a, sk.origin),
            sk.horizontal(l1), sk.horizontal(l3),
            sk.vertical(l2), sk.vertical(l4),
            sk.length(l1) == width,
            sk.length(l2) == height,
        )
        return sk

    return part.extrude(flange_profile, depth=2.0 * mm, name='Boss1')


_FILE_TWO_CONFIGS = """\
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
part.add_configuration('Thin')
part.configure(
    'Thin',
    overrides={'Pad': {'depth': 4.0 * mm}},
    suppress=['Hole'],
)
part.activate_configuration('Thin')
"""


class TestDefaultTable:
    def test_new_part_is_one_default(self):
        part = _part()
        assert part.configurations == (DEFAULT_CONFIGURATION_NAME,)
        assert part.active_configuration == DEFAULT_CONFIGURATION_NAME
        cfg = part.configuration('Default')
        assert isinstance(cfg, PartConfiguration)
        assert cfg.name == 'Default'
        assert cfg.param_overrides == {}
        assert cfg.suppress_overrides == {}

    def test_old_example_loads_as_default(self):
        result = KenformaRunner().run(str(EXAMPLES / 'filleted_block.kenforma'))
        assert result.success and result.part is not None
        part = result.part
        assert part.configurations == ('Default',)
        assert part.active_configuration == 'Default'
        assert part.configuration_overrides('Default') == {
            'params': {},
            'suppress': {},
        }

    def test_old_example_geometry_hash_is_unchanged(self):
        from kenforma.geometry.hashing import part_geometry_hash

        result = KenformaRunner().run(str(EXAMPLES / 'filleted_block.kenforma'))
        assert result.part is not None
        assert part_geometry_hash(result.part) == (
            'sha256:13add38db0dd1e9705be4ea89378816b1cda5730c748d081d87b0eb3472945a1'
        )


class TestOverrideResolution:
    def test_factory_then_override(self):
        part = _part()
        pad, _ = _box(part, depth=10.0)
        assert pad.params['depth_si'] == pytest.approx(0.010)
        part.add_configuration('Thin')
        part.set_override('Thin', 'Pad', 'depth', 4.0 * mm)
        assert part.resolved_param('Pad', 'depth', config='Default') == pytest.approx(0.010)
        assert part.resolved_param('Pad', 'depth_si', config='Thin') == pytest.approx(0.004)
        assert part.resolved_param('Pad', 'depth', config='Thin') == pytest.approx(0.004)
        # Live tree is still Default until activate.
        assert pad.params['depth_si'] == pytest.approx(0.010)
        part.activate_configuration('Thin')
        assert part.active_configuration == 'Thin'
        assert pad.params['depth_si'] == pytest.approx(0.004)
        part.activate_configuration('Default')
        assert pad.params['depth_si'] == pytest.approx(0.010)

    def test_unknown_param_refuses(self):
        part = _part()
        _box(part)
        part.add_configuration('Thin')
        with pytest.raises(ValueError, match='has no parameter'):
            part.set_override('Thin', 'Pad', 'nope', 1.0 * mm)

    def test_unknown_feature_refuses(self):
        part = _part()
        _box(part)
        part.add_configuration('Thin')
        with pytest.raises(FeatureNameError, match="No feature is named 'Nope'"):
            part.set_override('Thin', 'Nope', 'depth', 4.0 * mm)

    def test_bare_number_for_depth_is_si(self):
        part = _part()
        pad, _ = _box(part, depth=10.0)
        part.add_configuration('Thin')
        part.set_override('Thin', 'Pad', 'depth_si', 0.004)
        part.activate_configuration('Thin')
        assert pad.params['depth_si'] == pytest.approx(0.004)

    def test_quantity_required_for_public_depth(self):
        part = _part()
        _box(part)
        part.add_configuration('Thin')
        with pytest.raises(TypeError, match='length Quantity'):
            part.set_override('Thin', 'Pad', 'depth', 4)

    def test_sketch_dimension_override_writes_the_constraint(self):
        part = _part()
        _constrained_flange(part)
        sketch = part.get_feature('flange_profile').params['sketch']
        length = next(
            expr for expr in sketch.constraints
            if expr.kind == 'length' and getattr(expr.lhs, 'name', None) == 'L1'
        )
        part.add_configuration('Wide')
        part.set_override('Wide', 'flange_profile', 'L1', 8.0 * mm)
        assert float(length.value.to(mm).magnitude) == pytest.approx(6.0)
        part.activate_configuration('Wide')
        live = part.get_feature('flange_profile').params['sketch']
        wide = next(
            expr for expr in live.constraints
            if expr.kind == 'length' and getattr(expr.lhs, 'name', None) == 'L1'
        )
        assert float(wide.value.to(mm).magnitude) == pytest.approx(8.0)
        part.activate_configuration('Default')
        restored = part.get_feature('flange_profile').params['sketch']
        back = next(
            expr for expr in restored.constraints
            if expr.kind == 'length' and getattr(expr.lhs, 'name', None) == 'L1'
        )
        assert float(back.value.to(mm).magnitude) == pytest.approx(6.0)


class TestSuppressResolution:
    def test_suppress_on_default_is_this_configuration(self):
        part = _part()
        _box(part, hole=True)
        hole = part.get_feature('Hole')
        part.suppress(hole)
        assert hole.suppressed is True
        assert part.resolved_suppressed('Hole', config='Default') is True
        part.add_configuration('Open')
        assert part.resolved_suppressed('Hole', config='Open') is False
        part.activate_configuration('Open')
        assert hole.suppressed is False
        part.activate_configuration('Default')
        assert hole.suppressed is True

    def test_copy_from_copies_suppress(self):
        part = _part()
        _box(part, hole=True)
        part.suppress('Hole')
        part.add_configuration('Copy', copy_from='Default')
        assert part.resolved_suppressed('Hole', config='Copy') is True

    def test_set_configuration_suppressed(self):
        part = _part()
        _box(part, hole=True)
        part.add_configuration('Thin')
        part.set_configuration_suppressed('Thin', 'Hole', True)
        assert part.get_feature('Hole').suppressed is False
        part.activate_configuration('Thin')
        assert part.get_feature('Hole').suppressed is True
        assert part.resolved_suppressed('Hole') is True

    def test_file_suppress_lands_on_default(self, tmp_path):
        path = tmp_path / 'suppressed.kenforma'
        path.write_text(
            'from kenforma.part import Part\n'
            'from kenforma.units import UnitSystem, mm\n'
            'part = Part(name="box", units=UnitSystem("mm", "degree"))\n'
            '@part.sketch(part.XY_plane, name="p")\n'
            'def p(sk):\n'
            '    z = 0 * mm; s = 10 * mm\n'
            '    sk.polyline([(z, z), (s, z), (s, s), (z, s)])\n'
            '    return sk\n'
            'part.extrude(p, depth=10 * mm, name="Pad")\n'
            'part.suppress("Pad")\n',
            encoding='utf-8',
        )
        result = KenformaRunner().run(str(path))
        assert result.success and result.part is not None
        part = result.part
        assert part.configurations == ('Default',)
        assert part.resolved_suppressed('Pad') is True
        assert part.get_feature('Pad').suppressed is True


class TestActivateRebuild:
    def test_switch_rebuilds_params_and_suppress(self):
        part = _part()
        pad, hole = _box(part, depth=10.0, hole=True)
        part.add_configuration('Thin')
        part.configure(
            'Thin',
            overrides={'Pad': {'depth': 4.0 * mm}},
            suppress=['Hole'],
        )
        part.set_active_configuration('Thin')
        assert pad.params['depth_si'] == pytest.approx(0.004)
        assert hole.suppressed is True
        part.set_active_configuration('Default')
        assert pad.params['depth_si'] == pytest.approx(0.010)
        assert hole.suppressed is False

    def test_set_active_is_activate(self):
        part = _part()
        part.add_configuration('Thin')
        part.set_active_configuration('Thin')
        assert part.active_configuration == 'Thin'
        part.activate_configuration('Default')
        assert part.active_configuration == 'Default'

    def test_rebuild_is_deterministic(self):
        from kenforma.geometry.hashing import part_geometry_hash

        part = _part()
        _box(part, depth=10.0, hole=True)
        part.add_configuration('Thin')
        part.configure(
            'Thin',
            overrides={'Pad.depth': 4.0 * mm},
            suppress=['Hole'],
        )
        hashes = []
        depths = []
        flags = []
        for _ in range(3):
            part.activate_configuration('Thin')
            hashes.append(part_geometry_hash(part))
            depths.append(part.get_feature('Pad').params['depth_si'])
            flags.append(part.get_feature('Hole').suppressed)
            part.activate_configuration('Default')
        assert len(set(hashes)) == 1
        assert depths == [pytest.approx(0.004)] * 3
        assert flags == [True, True, True]
        part.activate_configuration('Default')
        default_hash = part_geometry_hash(part)
        part.activate_configuration('Thin')
        part.activate_configuration('Default')
        assert part_geometry_hash(part) == default_hash

    def test_activate_unknown_refuses(self):
        part = _part()
        with pytest.raises(ValueError, match="No configuration is named 'Nope'."):
            part.activate_configuration('Nope')
        with pytest.raises(ValueError, match="No configuration is named 'Nope'."):
            part.set_active_configuration('Nope')


class TestTableEdits:
    def test_duplicate_name_refuses(self):
        part = _part()
        part.add_configuration('Thin')
        with pytest.raises(ValueError, match=CONFIGURATION_EXISTS.format(name='Thin')):
            part.add_configuration('Thin')

    def test_cannot_remove_default(self):
        part = _part()
        part.add_configuration('Thin')
        with pytest.raises(ValueError, match=CONFIGURATION_DEFAULT_LOCKED):
            part.remove_configuration('Default')

    def test_cannot_remove_active(self):
        part = _part()
        part.add_configuration('Thin')
        part.activate_configuration('Thin')
        with pytest.raises(ValueError, match=CONFIGURATION_ACTIVE_LOCKED.format(name='Thin')):
            part.remove_configuration('Thin')

    def test_remove_and_rename(self):
        part = _part()
        part.add_configuration('Thin')
        part.add_configuration('Fat')
        part.remove_configuration('Fat')
        assert part.configurations == ('Default', 'Thin')
        part.rename_configuration('Thin', 'Slim')
        assert part.configurations == ('Default', 'Slim')
        part.activate_configuration('Slim')
        part.rename_configuration('Slim', 'Thin')
        assert part.active_configuration == 'Thin'

    def test_empty_name_refuses(self):
        part = _part()
        with pytest.raises(ValueError, match='non-empty'):
            part.add_configuration('   ')

    def test_clear_override_restores_factory(self):
        part = _part()
        pad, _ = _box(part, depth=10.0)
        part.add_configuration('Thin')
        part.set_override('Thin', 'Pad', 'depth', 4.0 * mm)
        part.activate_configuration('Thin')
        assert pad.params['depth_si'] == pytest.approx(0.004)
        part.clear_override('Thin', 'Pad', 'depth')
        assert pad.params['depth_si'] == pytest.approx(0.010)


class TestSaveLoad:
    def test_file_round_trip(self, tmp_path):
        path = tmp_path / 'two.kenforma'
        path.write_text(_FILE_TWO_CONFIGS, encoding='utf-8')
        first = KenformaRunner().run(str(path))
        assert first.success and first.part is not None
        self._assert_thin(first.part)
        copy = tmp_path / 'two_reload.kenforma'
        copy.write_text(path.read_text(encoding='utf-8'), encoding='utf-8')
        second = KenformaRunner().run(str(copy))
        assert second.success and second.part is not None
        self._assert_thin(second.part)
        from kenforma.geometry.hashing import part_geometry_hash
        assert part_geometry_hash(first.part) == part_geometry_hash(second.part)

    def test_runner_configuration_flag(self, tmp_path):
        path = tmp_path / 'two.kenforma'
        path.write_text(_FILE_TWO_CONFIGS, encoding='utf-8')
        thin = KenformaRunner().run(str(path))
        default = KenformaRunner().run(str(path), configuration='Default')
        assert thin.part.active_configuration == 'Thin'
        assert default.success and default.part is not None
        assert default.part.active_configuration == 'Default'
        assert default.part.get_feature('Pad').params['depth_si'] == pytest.approx(0.010)
        assert default.part.get_feature('Hole').suppressed is False
        missing = KenformaRunner().run(str(path), configuration='Nope')
        assert missing.success is False
        assert missing.errors == ["No configuration is named 'Nope'."]

    def test_controlled_unknown_configuration_is_stamped(self, tmp_path):
        path = tmp_path / 'controlled.kenforma'
        path.write_text(
            '# Classification: ITAR CONTROLLED\n' + _FILE_TWO_CONFIGS,
            encoding='utf-8',
        )
        result = KenformaRunner().run(str(path), configuration='Nope')
        assert result.success is False
        assert result.errors == ["No configuration is named 'Nope'."]
        assert result.part is not None
        assert result.part._classification == Classification.ITAR
        assert result.part.classification == Classification.ITAR
        assert result.part._source_path == path.resolve()
        with pytest.raises(ITARViolationError, match='allow_itar'):
            export_step(result.part, str(tmp_path / 'out.step'))

    def test_runner_does_not_activate_after_failed_run(self, tmp_path):
        broken = tmp_path / 'broken.kenforma'
        broken.write_text('this is not python\n', encoding='utf-8')
        path = tmp_path / 'with_asm.kenforma'
        path.write_text(
            _FILE_TWO_CONFIGS.rstrip()
            + f'''
from kenforma.assembly import Assembly
assembly = Assembly(
    name='host',
    units=UnitSystem('mm', 'degree'),
    base_path={str(tmp_path)!r},
)
assembly.insert({broken.name!r}, name='child')
''',
            encoding='utf-8',
        )
        result = KenformaRunner().run(str(path), configuration='Default')
        assert result.part is not None
        assert result.errors
        # The file ends on Thin. Default must not be applied on a
        # run that already recorded errors.
        assert result.part.active_configuration == 'Thin'

    def test_old_file_via_execute_source(self):
        from kenforma.units import execute_kenforma_source

        source = (EXAMPLES / 'chamfered_block.kenforma').read_text(encoding='utf-8')
        ns = execute_kenforma_source(source, filename='<old>')
        part = ns['part']
        assert part.configurations == ('Default',)
        assert part.active_configuration == 'Default'

    def test_format_field_round_trip(self):
        part = _part()
        _box(part, depth=10.0, hole=True)
        part.add_configuration('Thin')
        part.configure(
            'Thin',
            overrides={'Pad': {'depth': 4.0 * mm}},
            suppress=['Hole'],
        )
        part.set_active_configuration('Thin')
        payload = part.configuration_table()
        other = _part()
        _box(other, depth=10.0, hole=True)
        other.apply_configuration_table(payload)
        self._assert_thin(other)
        dumped = part.to_dict()
        third = _part()
        _box(third, depth=10.0, hole=True)
        third.apply_configuration_table(dumped)
        self._assert_thin(third)

    def test_old_payload_without_table_is_noop(self):
        part = _part()
        _box(part, depth=10.0)
        part.apply_configuration_table(None)
        part.apply_configuration_table({})
        assert part.configurations == ('Default',)
        assert part.active_configuration == 'Default'
        assert part.get_feature('Pad').params['depth_si'] == pytest.approx(0.010)

    def test_names_only_payload_adds_empty_rows(self):
        part = _part()
        _box(part, depth=10.0)
        part.apply_configuration_table({
            'configurations': ['Default', 'Thin'],
            'active_configuration': 'Thin',
        })
        assert part.configurations == ('Default', 'Thin')
        assert part.active_configuration == 'Thin'
        assert part.get_feature('Pad').params['depth_si'] == pytest.approx(0.010)

    def test_format_field_unknown_param_refuses(self):
        part = _part()
        _box(part)
        with pytest.raises(ValueError, match='has no parameter'):
            part.apply_configuration_table({
                'active': 'Thin',
                'rows': [{
                    'name': 'Thin',
                    'params': {'Pad': {'nope': 1.0 * mm}},
                }],
            })
        assert part.configurations == ('Default',)

    def test_file_format_field_round_trip(self, tmp_path):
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
part.apply_configuration_table({
    'active': 'Thin',
    'rows': [
        {'name': 'Default'},
        {
            'name': 'Thin',
            'params': {'Pad': {'depth': 4.0 * mm}},
            'suppress': ['Hole'],
        },
    ],
})
"""
        path = tmp_path / 'table.kenforma'
        path.write_text(source, encoding='utf-8')
        first = KenformaRunner().run(str(path))
        assert first.success and first.part is not None
        self._assert_thin(first.part)
        copy = tmp_path / 'table_reload.kenforma'
        copy.write_text(path.read_text(encoding='utf-8'), encoding='utf-8')
        second = KenformaRunner().run(str(copy))
        assert second.success and second.part is not None
        self._assert_thin(second.part)
        from kenforma.geometry.hashing import part_geometry_hash
        assert part_geometry_hash(first.part) == part_geometry_hash(second.part)

    @staticmethod
    def _assert_thin(part):
        assert part.configurations == ('Default', 'Thin')
        assert part.active_configuration == 'Thin'
        assert part.get_feature('Pad').params['depth_si'] == pytest.approx(0.004)
        assert part.get_feature('Hole').suppressed is True
        assert part.resolved_param('Pad', 'depth', config='Default') == pytest.approx(0.010)


class TestUndo:
    def test_activate_is_one_undo_step(self):
        part = _part()
        pad, _ = _box(part, depth=10.0)
        part.add_configuration('Thin')
        part.set_override('Thin', 'Pad', 'depth', 4.0 * mm)
        # Drop the construction history so this activate is the tip.
        part._undo_stack.clear()
        part._undo_labels.clear()
        part._redo_stack.clear()
        part._redo_labels.clear()
        part.activate_configuration('Thin')
        assert part.get_feature('Pad').params['depth_si'] == pytest.approx(0.004)
        assert part.undo() is True
        assert part.active_configuration == 'Default'
        assert part.get_feature('Pad').params['depth_si'] == pytest.approx(0.010)
        assert part.redo() is True
        assert part.active_configuration == 'Thin'
        assert part.get_feature('Pad').params['depth_si'] == pytest.approx(0.004)

    def test_add_configuration_undo(self):
        part = _part()
        _box(part)
        part._undo_stack.clear()
        part._undo_labels.clear()
        part.add_configuration('Thin')
        assert part.configurations == ('Default', 'Thin')
        assert part.undo() is True
        assert part.configurations == ('Default',)

    def test_apply_configuration_table_is_one_undo_group(self):
        part = _part()
        _box(part, depth=10.0, hole=True)
        part.add_configuration('Thin')
        part.configure(
            'Thin',
            overrides={'Pad': {'depth': 4.0 * mm}},
            suppress=['Hole'],
        )
        part._undo_stack.clear()
        part._undo_labels.clear()
        other = _part()
        _box(other, depth=10.0, hole=True)
        other.apply_configuration_table(part.configuration_table())
        assert other.undo_history[-1] == 'apply configuration table'
        assert other.active_configuration == 'Default'
        other.set_active_configuration('Thin')
        assert other.get_feature('Pad').params['depth_si'] == pytest.approx(0.004)
        assert other.undo() is True
        assert other.undo() is True
        assert other.configurations == ('Default',)
        assert other.active_configuration == 'Default'

    def test_configure_is_one_undo_group(self):
        part = _part()
        pad, hole = _box(part, depth=10.0, hole=True)
        part.add_configuration('Thin')
        part._undo_stack.clear()
        part._undo_labels.clear()
        part.configure(
            'Thin',
            overrides={'Pad': {'depth': 4.0 * mm}},
            suppress=['Hole'],
        )
        assert part.undo_history[-1] == 'configure Thin'
        part.activate_configuration('Thin')
        assert pad.params['depth_si'] == pytest.approx(0.004)
        assert hole.suppressed is True
        # Undo activate, then the configure group.
        assert part.undo() is True
        assert part.undo() is True
        assert part.configuration_overrides('Thin') == {
            'params': {},
            'suppress': {},
        }

    def test_program_suppress_undo_restores_default_override(self):
        part = _part()
        _box(part, hole=True)
        part._undo_stack.clear()
        part._undo_labels.clear()
        part.suppress(part.get_feature('Hole'))
        assert part.resolved_suppressed('Hole') is True
        assert part.undo() is True
        assert part.resolved_suppressed('Hole') is False
        assert part.get_feature('Hole').suppressed is False


class TestPickleAndCopy:
    def test_pickle_round_trip_keeps_configs(self):
        part = _part()
        _box(part, depth=10.0, hole=True)
        part.add_configuration('Thin')
        part.configure(
            'Thin',
            overrides={'Pad': {'depth': 4.0 * mm}},
            suppress=['Hole'],
        )
        part.activate_configuration('Thin')
        loaded = pickle.loads(pickle.dumps(part))
        assert loaded.configurations == ('Default', 'Thin')
        assert loaded.active_configuration == 'Thin'
        assert loaded.get_feature('Pad').params['depth_si'] == pytest.approx(0.004)
        assert loaded.get_feature('Hole').suppressed is True
        loaded.activate_configuration('Default')
        assert loaded.get_feature('Pad').params['depth_si'] == pytest.approx(0.010)

    def test_old_pickle_without_config_fields_becomes_default(self):
        part = _part()
        _box(part)
        state = part.__dict__.copy()
        state.pop('_configurations', None)
        state.pop('_active_configuration', None)
        state.pop('_config_factory', None)
        clone = Part.__new__(Part)
        clone.__setstate__(state)
        assert clone.configurations == ('Default',)
        assert clone.active_configuration == 'Default'
        assert clone.get_feature('Pad') is not None

    def test_independent_copy_has_its_own_table(self):
        part = _part()
        _box(part, depth=10.0)
        part.add_configuration('Thin')
        part.set_override('Thin', 'Pad', 'depth', 4.0 * mm)
        clone = part.independent_copy()
        clone.activate_configuration('Thin')
        assert clone.get_feature('Pad').params['depth_si'] == pytest.approx(0.004)
        assert part.get_feature('Pad').params['depth_si'] == pytest.approx(0.010)
        assert part.active_configuration == 'Default'


class TestSummary:
    def test_feature_tree_names_the_active_row(self):
        part = _part()
        _box(part)
        part.add_configuration('Thin')
        text = part.feature_tree_summary()
        assert 'Configurations: Default, Thin (active Default)' in text
        dumped = part.to_dict()
        assert dumped['configurations'] == ['Default', 'Thin']
        assert dumped['active_configuration'] == 'Default'
        table = dumped['configuration_table']
        assert table['active'] == 'Default'
        assert [row['name'] for row in table['rows']] == ['Default', 'Thin']


class TestResolutionHelpers:
    def test_resolved_helpers_on_plain_records(self):
        cfg = PartConfiguration('Thin')
        cfg.param_overrides['Pad'] = {'depth_si': 0.004}
        cfg.suppress_overrides['Hole'] = True
        factory = {
            'Pad': {'params': {'depth_si': 0.010}, 'dimensions': {}, 'suppressed': False},
            'Hole': {'params': {}, 'dimensions': {}, 'suppressed': False},
        }
        assert resolved_param(factory['Pad'], cfg, 'Pad', 'depth_si') == 0.004
        empty = PartConfiguration('Default')
        assert resolved_param(factory['Pad'], empty, 'Pad', 'depth_si') == 0.010
        assert resolved_suppressed(factory['Hole'], cfg, 'Hole') is True
        assert resolved_suppressed(factory['Hole'], empty, 'Hole') is False

    def test_parse_configuration_table_empty_and_names(self):
        assert parse_configuration_table(None) == (None, [])
        assert parse_configuration_table({}) == (None, [])
        active, rows = parse_configuration_table({
            'configurations': ['Default', 'Thin'],
            'active_configuration': 'Thin',
        })
        assert active == 'Thin'
        assert [row['name'] for row in rows] == ['Default', 'Thin']
        assert empty_configuration_table()['active'] == DEFAULT_CONFIGURATION_NAME
        assert empty_configuration_table()['version'] == CONFIGURATION_TABLE_VERSION

    def test_parse_configuration_table_refuses_non_dict(self):
        with pytest.raises(TypeError, match=CONFIGURATION_TABLE_NOT_DICT.format(got='list')):
            parse_configuration_table([])

    def test_parse_configuration_table_refuses_unknown_version(self):
        with pytest.raises(ValueError, match='not supported'):
            parse_configuration_table({
                'version': 2,
                'rows': [{'name': 'Default'}],
            })


class TestInPlaceEditsRecordOnActive:
    def test_undo_group_depth_tweak_survives_switch(self):
        part = _part()
        pad, _ = _box(part, depth=10.0)
        part.add_configuration('Thin')
        part.activate_configuration('Thin')
        with part.undo_group('depth'):
            pad.params['depth_si'] = 0.004
        assert part.resolved_param('Pad', 'depth', config='Thin') == pytest.approx(0.004)
        part.activate_configuration('Default')
        assert part.get_feature('Pad').params['depth_si'] == pytest.approx(0.010)
        part.activate_configuration('Thin')
        assert part.get_feature('Pad').params['depth_si'] == pytest.approx(0.004)

    def test_edit_on_default_does_not_leak_to_sibling(self):
        part = _part()
        pad, _ = _box(part, depth=10.0)
        with part.undo_group('depth'):
            pad.params['depth_si'] = 0.006
        part.add_configuration('Thin')
        part.activate_configuration('Thin')
        assert part.get_feature('Pad').params['depth_si'] == pytest.approx(0.010)
        part.activate_configuration('Default')
        assert part.get_feature('Pad').params['depth_si'] == pytest.approx(0.006)


def _same_name_pad(part, *, depth=20.0):
    """A second extrude named Pad, registered after the first."""
    zero = 0.0 * mm
    side = 10.0 * mm

    @part.sketch(part.XY_plane, name='pad_profile_2')
    def profile(sk, zero=zero, side=side):
        sk.polyline(
            [(zero, zero), (side, zero), (side, side), (zero, side)],
            name='outline',
        )
        return sk

    return part.extrude(profile, depth=depth * mm, name='Pad')


class TestStaleOverrideKeys:
    def test_delete_does_not_drop_or_retarget(self):
        part = _part()
        first, _ = _box(part, depth=10.0)
        part.add_configuration('Thin')
        part.set_override('Thin', first, 'depth', 4.0 * mm)
        first_key = feature_config_key(part, first)
        second = _same_name_pad(part, depth=20.0)
        part.delete_feature(first)
        stale = part.stale_configuration_overrides('Thin')
        assert stale == [
            StaleConfigurationOverride(
                configuration='Thin',
                feature_key=first_key,
                kind='param',
                params=('depth_si',),
            ),
        ]
        stored = part.configuration_overrides('Thin')['params']
        assert first_key in stored
        assert stored[first_key]['depth_si'] == pytest.approx(0.004)
        with pytest.warns(UserWarning, match='no longer on the tree'):
            part.activate_configuration('Thin')
        assert part.stale_configuration_overrides('Thin') == stale
        assert first_key in part.configuration_overrides('Thin')['params']
        assert second.params['depth_si'] == pytest.approx(0.020)

    def test_insert_before_does_not_retarget(self):
        part = _part()
        first, _ = _box(part, depth=10.0)
        part.add_configuration('Thin')
        part.set_override('Thin', first, 'depth', 4.0 * mm)
        first_key = feature_config_key(part, first)
        inserted = FeatureNode(
            name='Pad',
            kind='extrude',
            params={'depth_si': 0.020, 'direction': '+Z', 'symmetric': False},
        )
        part.insert_feature(inserted, before=first)
        assert feature_config_key(part, first) == first_key
        assert feature_config_key(part, inserted) != first_key
        assert part.stale_configuration_overrides('Thin') == []
        part.activate_configuration('Thin')
        assert first.params['depth_si'] == pytest.approx(0.004)
        assert inserted.params['depth_si'] == pytest.approx(0.020)
        assert part.stale_configuration_overrides() == []


def _single_body_union(part):
    """A union of one body, then a pattern of that union.

    Matches ``tests/test_feature_suppress.py``: suppress the boss and
    the walk skips Join then the pattern. ``Part.union`` refuses
    fewer than two bodies, so the node is registered directly.
    """
    zero = 0.0 * mm
    side = 10.0 * mm

    @part.sketch(part.XY_plane, name='boss_sk')
    def profile(sk, zero=zero, side=side):
        sk.polyline(
            [(zero, zero), (side, zero), (side, side), (zero, side)],
        )
        return sk

    boss = part.extrude(profile, depth=10.0 * mm, name='Boss')
    joined = part._register_feature(FeatureNode(
        name='Join',
        kind='union',
        params={'bodies': [boss.name]},
        children=[boss],
    ))
    row = part.pattern_linear(
        joined, direction='+Y', spacing=10 * mm, count=3, name='UnionRow')
    return boss, joined, row


class TestSuppressParentWithDependents:
    def test_configure_suppress_parent_skips_dependents(self):
        part = _part('one_body')
        boss, joined, row = _single_body_union(part)
        part.add_configuration('Bare')
        part.configure('Bare', suppress=['Boss'])
        part.activate_configuration('Bare')
        assert boss.suppressed is True
        assert joined.suppressed is False
        assert row.suppressed is False
        assert skipped_dependents(part) == [
            (joined, "its body 'Boss' is suppressed"),
            (row, "its source 'Join' is skipped"),
        ]
        part.activate_configuration('Default')
        assert boss.suppressed is False
        assert skipped_dependents(part) == []


class TestActivateUndo:
    def test_activate_already_active_is_noop(self):
        part = _part()
        _box(part, depth=10.0)
        part.add_configuration('Thin')
        part.set_override('Thin', 'Pad', 'depth', 4.0 * mm)
        part._undo_stack.clear()
        part._undo_labels.clear()
        part._redo_stack.clear()
        part._redo_labels.clear()
        part.activate_configuration('Default')
        assert part._undo_stack == []
        part.activate_configuration('Thin')
        assert len(part._undo_stack) == 1
        assert part.get_feature('Pad').params['depth_si'] == pytest.approx(0.004)
        part.activate_configuration('Thin')
        assert len(part._undo_stack) == 1
        assert part.active_configuration == 'Thin'
        assert part.get_feature('Pad').params['depth_si'] == pytest.approx(0.004)

    def test_undo_redo_configure_then_activate(self):
        part = _part()
        _box(part, depth=10.0, hole=True)
        part.add_configuration('Thin')
        part._undo_stack.clear()
        part._undo_labels.clear()
        part._redo_stack.clear()
        part._redo_labels.clear()
        part.configure(
            'Thin',
            overrides={'Pad': {'depth': 4.0 * mm}},
            suppress=['Hole'],
        )
        part.activate_configuration('Thin')
        assert part.active_configuration == 'Thin'
        assert part.get_feature('Pad').params['depth_si'] == pytest.approx(0.004)
        assert part.get_feature('Hole').suppressed is True
        assert part.undo() is True
        assert part.active_configuration == 'Default'
        assert part.get_feature('Pad').params['depth_si'] == pytest.approx(0.010)
        assert part.get_feature('Hole').suppressed is False
        assert part.configuration_overrides('Thin')['params']
        assert part.undo() is True
        assert part.configuration_overrides('Thin') == {
            'params': {},
            'suppress': {},
        }
        assert part.redo() is True
        assert part.resolved_param('Pad', 'depth', config='Thin') == pytest.approx(0.004)
        assert part.resolved_suppressed('Hole', config='Thin') is True
        assert part.active_configuration == 'Default'
        assert part.redo() is True
        assert part.active_configuration == 'Thin'
        assert part.get_feature('Pad').params['depth_si'] == pytest.approx(0.004)
        assert part.get_feature('Hole').suppressed is True


class TestFactoryDimensionsByValue:
    def test_sketch_dimension_snapshot_is_a_copy(self):
        part = _part()
        _constrained_flange(part)
        node = part.get_feature('flange_profile')
        sketch = node.params['sketch']
        length = next(
            expr for expr in sketch.constraints
            if expr.kind == 'length' and getattr(expr.lhs, 'name', None) == 'L1'
        )
        dims = factory_dimensions(node)
        key = dimension_key(length)
        assert key in dims
        assert dims[key] is not length.value
        assert part.resolved_param('flange_profile', 'L1') is not length.value


class TestDegenerateConfigs:
    def test_all_features_suppressed(self):
        part = _part()
        _box(part, hole=True)
        part.add_configuration('Bare')
        for feat in part.features:
            part.set_configuration_suppressed('Bare', feat, True)
        part.activate_configuration('Bare')
        assert all(feat.suppressed for feat in part.features)
        part.activate_configuration('Default')
        assert all(not feat.suppressed for feat in part.features)

    def test_empty_part_non_default_activates(self):
        part = _part()
        part.add_configuration('Thin')
        part.activate_configuration('Thin')
        assert part.active_configuration == 'Thin'
        assert part.n_features == 0


class TestUndoDropsOverride:
    def test_undo_group_tweak_drops_the_recorded_override(self):
        part = _part()
        pad, _ = _box(part, depth=10.0)
        part.add_configuration('Thin')
        part.activate_configuration('Thin')
        part._undo_stack.clear()
        part._undo_labels.clear()
        part._redo_stack.clear()
        part._redo_labels.clear()
        with part.undo_group('depth'):
            pad.params['depth_si'] = 0.004
        assert part.resolved_param('Pad', 'depth', config='Thin') == pytest.approx(0.004)
        assert part.undo() is True
        assert part.get_feature('Pad').params['depth_si'] == pytest.approx(0.010)
        assert part.resolved_param('Pad', 'depth', config='Thin') == pytest.approx(0.010)
        thin = part.configuration_overrides('Thin')['params']
        pad_key = feature_config_key(part, part.get_feature('Pad'))
        assert pad_key not in thin or 'depth_si' not in thin.get(pad_key, {})


class TestConfigIdCopy:
    def test_deepcopied_node_gets_a_new_id_on_register(self):
        part = _part()
        first, _ = _box(part, depth=10.0)
        first_key = feature_config_key(part, first)
        clone = copy.deepcopy(first)
        assert getattr(clone, '_config_id', None) is None
        clone.name = 'Pad'
        part.insert_feature(clone, before=first)
        assert feature_config_key(part, first) == first_key
        assert feature_config_key(part, clone) != first_key
        assert is_config_id_key(feature_config_key(part, clone))

    def test_hash_prefix_name_is_not_a_config_id(self):
        part = _part()
        named, _ = _box(part, name='#Pad')
        key = feature_config_key(part, named)
        assert is_config_id_key(key)
        assert is_config_id_key('#Pad') is False
        assert is_config_id_key('#1') is True
        assert is_config_id_key('#١') is False
        assert is_config_id_key('#²') is False
        part.add_configuration('Thin')
        part.set_override('Thin', named, 'depth', 4.0 * mm)
        stored = part.configuration_overrides('Thin')['params']
        assert key in stored
        assert '#Pad' not in stored


class TestFormatFieldFollowUps:
    """S1 review follow-ups that the design-table slice owns."""

    def test_table_emits_version(self):
        part = _part()
        _box(part)
        payload = part.configuration_table()
        assert payload['version'] == CONFIGURATION_TABLE_VERSION
        assert 'active' in payload
        assert 'rows' in payload

    def test_stale_override_round_trips_with_warning(self):
        part = _part()
        first, _ = _box(part, depth=10.0)
        part.add_configuration('Thin')
        part.set_override('Thin', first, 'depth', 4.0 * mm)
        part.delete_feature(first)
        payload = part.configuration_table()
        stale_keys = [
            name for name in payload['rows'][1]['params']
            if str(name).startswith('#')
        ]
        assert stale_keys
        other = _part()
        _box(other, depth=10.0)
        with pytest.warns(UserWarning, match='no longer on the tree'):
            other.apply_configuration_table(payload)
        assert other.configurations == ('Default', 'Thin')
        assert other.active_configuration == 'Default'
        assert other.get_feature('Pad').params['depth_si'] == pytest.approx(0.010)

    def test_unknown_feature_name_still_raises(self):
        part = _part()
        _box(part)
        with pytest.raises(FeatureNameError, match="No feature is named 'Pda'"):
            part.apply_configuration_table({
                'rows': [{
                    'name': 'Thin',
                    'params': {'Pda': {'depth': 4.0 * mm}},
                }],
            })
        assert part.configurations == ('Default',)

    def test_apply_replaces_existing_rows_wholesale(self):
        part = _part()
        _box(part, depth=10.0)
        part.add_configuration('Thin')
        part.add_configuration('Wide')
        part.set_override('Thin', 'Pad', 'depth', 4.0 * mm)
        part.apply_configuration_table({
            'active': 'Thin',
            'rows': [
                {'name': 'Default'},
                {'name': 'Thin', 'params': {'Pad': {'depth': 6.0 * mm}}},
            ],
        })
        assert part.configurations == ('Default', 'Thin')
        assert part.active_configuration == 'Thin'
        assert part.get_feature('Pad').params['depth_si'] == pytest.approx(0.006)

    def test_empty_payload_pushes_no_undo(self):
        part = _part()
        _box(part)
        part._undo_stack.clear()
        part._undo_labels.clear()
        part.apply_configuration_table(None)
        part.apply_configuration_table({})
        assert part._undo_stack == []
        assert part.configurations == ('Default',)

    def test_stripped_duplicate_names_refuse(self):
        part = _part()
        _box(part)
        with pytest.raises(ValueError, match=CONFIGURATION_EXISTS.format(name='Thin')):
            part.apply_configuration_table({
                'rows': [
                    {'name': 'Thin'},
                    {'name': ' Thin '},
                ],
            })
        assert part.configurations == ('Default',)

    def test_dimension_quantity_in_to_dict_is_json_safe(self):
        import json

        part = _part()
        _constrained_flange(part)
        part.add_configuration('Wide')
        part.set_override('Wide', 'flange_profile', 'L1', 8.0 * mm)
        payload = part.to_dict()['configuration_table']
        dumped = json.dumps(payload)
        assert '__qty__' in dumped
        other = _part()
        _constrained_flange(other)
        other.apply_configuration_table(payload)
        other.set_active_configuration('Wide')
        live = other.get_feature('flange_profile').params['sketch']
        wide = next(
            expr for expr in live.constraints
            if expr.kind == 'length' and getattr(expr.lhs, 'name', None) == 'L1'
        )
        assert float(wide.value.to(mm).magnitude) == pytest.approx(8.0)
