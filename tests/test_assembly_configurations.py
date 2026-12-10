"""Assembly configurations: per-instance part config, suppress, mates.

B-rep volume and bbox live in ``tests/test_assembly_configurations_occ.py``.
"""

from __future__ import annotations

import pickle
import re
from pathlib import Path

import pytest

from kenforma.assembly import Assembly, AssemblyConfiguration
from kenforma.assembly.configuration import (
    INSTANCE_UNKNOWN,
    MATE_UNKNOWN,
    RESERVED_CONFIG_ID_NAME,
    StaleAssemblyOverride,
    instance_config_key,
    is_config_id_key,
    mate_config_key,
)
from kenforma.export import ITARViolationError, export_step
from kenforma.part.configuration import (
    CONFIGURATION_ACTIVE_LOCKED,
    CONFIGURATION_DEFAULT_LOCKED,
    CONFIGURATION_EXISTS,
    DEFAULT_CONFIGURATION_NAME,
)
from kenforma.runner import Classification, KenformaRunner
from kenforma.units import UnitSystem, degree, mm


EXAMPLES = Path(__file__).parent.parent / 'examples'


_PART_TWO_CONFIGS = """\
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
part.add_configuration('Thin')
part.configure('Thin', overrides={'Pad': {'depth': 4.0 * mm}})
"""


def _units():
    return UnitSystem(length=mm, angle=degree)


def _write_part(tmp_path, name='block.kenforma', source=_PART_TWO_CONFIGS):
    path = tmp_path / name
    path.write_text(source, encoding='utf-8')
    return path


def _hashify_config_keys(bag):
    """Rewrite ``$<id>`` keys to the unmerged a10257f0 ``#<id>`` form."""
    out = {}
    for key, value in (bag or {}).items():
        if (
            isinstance(key, str)
            and len(key) > 1
            and key.startswith('$')
            and key[1:].isascii()
            and key[1:].isdigit()
        ):
            out['#' + key[1:]] = value
        else:
            out[key] = value
    return out


def _assembly(tmp_path, *, n=2, offset=True):
    _write_part(tmp_path)
    asm = Assembly(name='stack', units=_units(), base_path=tmp_path)
    first = asm.insert('block.kenforma', name='block_1')
    first.fixed()
    second = None
    if n > 1:
        second = asm.insert('block.kenforma', name='block_2')
        if offset:
            second.translate(20.0 * mm, 0.0 * mm, 0.0 * mm)
        asm.mate_distance(
            first.face('+X'),
            second.face('-X'),
            20.0 * mm,
            name='gap',
        )
    return asm, first, second


def _file_two_configs(tmp_path) -> str:
    _write_part(tmp_path)
    return f"""\
from kenforma.assembly import Assembly
from kenforma.units import UnitSystem, mm

assembly = Assembly(
    name='stack',
    units=UnitSystem('mm', 'degree'),
    base_path={str(tmp_path)!r},
)
block_1 = assembly.insert('block.kenforma', name='block_1')
block_1.fixed()
block_2 = assembly.insert('block.kenforma', name='block_2')
block_2.translate(20.0 * mm, 0.0 * mm, 0.0 * mm)
assembly.mate_distance(
    block_1.face('+X'),
    block_2.face('-X'),
    20.0 * mm,
    name='gap',
)
assembly.add_configuration('Collapsed')
assembly.configure(
    'Collapsed',
    components={{'block_1': 'Thin'}},
    suppress=['block_2'],
    suppress_mates=['gap'],
    mate_overrides={{'gap': {{'offset': 8.0 * mm}}}},
)
assembly.activate_configuration('Collapsed')
"""


class TestDefaultTable:
    def test_new_assembly_is_one_default(self, tmp_path):
        asm = Assembly(name='empty', units=_units(), base_path=tmp_path)
        assert asm.configurations == (DEFAULT_CONFIGURATION_NAME,)
        assert asm.active_configuration == DEFAULT_CONFIGURATION_NAME
        cfg = asm.configuration('Default')
        assert isinstance(cfg, AssemblyConfiguration)
        assert cfg.name == 'Default'
        assert cfg.component_configs == {}
        assert cfg.suppress_overrides == {}
        assert cfg.mate_overrides == {}
        assert cfg.mate_suppress_overrides == {}

    def test_old_example_loads_as_default(self):
        result = KenformaRunner().run(str(EXAMPLES / 'engine_mount.kenforma'))
        assert result.success and result.assembly is not None
        asm = result.assembly
        assert asm.configurations == ('Default',)
        assert asm.active_configuration == 'Default'
        assert asm.configuration_overrides('Default') == {
            'components': {},
            'suppress': {},
            'mates': {},
            'mate_suppress': {},
        }

    def test_old_example_geometry_hash_is_stable(self):
        from kenforma.geometry.assembly_hashing import assembly_geometry_hash

        first = KenformaRunner().run(str(EXAMPLES / 'engine_mount.kenforma'))
        second = KenformaRunner().run(str(EXAMPLES / 'engine_mount.kenforma'))
        assert first.assembly is not None and second.assembly is not None
        assert assembly_geometry_hash(first.assembly) == (
            assembly_geometry_hash(second.assembly)
        )


class TestComponentResolution:
    def test_factory_then_override(self, tmp_path):
        asm, first, second = _assembly(tmp_path)
        assert first.part.active_configuration == 'Default'
        assert first.part.get_feature('Pad').params['depth_si'] == pytest.approx(0.010)
        asm.add_configuration('Collapsed')
        asm.set_component_configuration('Collapsed', 'block_1', 'Thin')
        assert asm.resolved_component_configuration(
            'block_1', config='Default') == 'Default'
        assert asm.resolved_component_configuration(
            'block_1', config='Collapsed') == 'Thin'
        assert first.part.active_configuration == 'Default'
        asm.activate_configuration('Collapsed')
        assert asm.active_configuration == 'Collapsed'
        assert first.part.active_configuration == 'Thin'
        assert first.part.get_feature('Pad').params['depth_si'] == pytest.approx(0.004)
        asm.activate_configuration('Default')
        assert first.part.active_configuration == 'Default'
        assert first.part.get_feature('Pad').params['depth_si'] == pytest.approx(0.010)

    def test_insert_configuration_is_factory(self, tmp_path):
        _write_part(tmp_path)
        asm = Assembly(name='stack', units=_units(), base_path=tmp_path)
        inst = asm.insert(
            'block.kenforma', name='block_1', configuration='Thin')
        assert inst.part.active_configuration == 'Thin'
        assert asm.resolved_component_configuration('block_1') == 'Thin'
        asm.add_configuration('Stock')
        asm.set_component_configuration('Stock', 'block_1', 'Default')
        asm.activate_configuration('Stock')
        assert inst.part.active_configuration == 'Default'
        asm.activate_configuration('Default')
        assert inst.part.active_configuration == 'Thin'

    def test_insert_unknown_configuration_refuses(self, tmp_path):
        _write_part(tmp_path)
        asm = Assembly(name='stack', units=_units(), base_path=tmp_path)
        with pytest.raises(ValueError, match="has no configuration named 'Nope'"):
            asm.insert('block.kenforma', name='block_1', configuration='Nope')

    def test_unknown_part_configuration_refuses(self, tmp_path):
        asm, first, _ = _assembly(tmp_path, n=1, offset=False)
        asm.add_configuration('Collapsed')
        with pytest.raises(ValueError, match="has no configuration named 'Nope'"):
            asm.set_component_configuration('Collapsed', 'block_1', 'Nope')

    def test_unknown_instance_refuses(self, tmp_path):
        asm, _, _ = _assembly(tmp_path, n=1, offset=False)
        asm.add_configuration('Collapsed')
        with pytest.raises(ValueError, match=INSTANCE_UNKNOWN.format(name='Nope')):
            asm.set_component_configuration('Collapsed', 'Nope', 'Thin')


class TestSuppressResolution:
    def test_suppress_on_default_is_this_configuration(self, tmp_path):
        asm, first, second = _assembly(tmp_path)
        second.suppressed = True
        assert second.suppressed is True
        assert asm.resolved_suppressed('block_2', config='Default') is True
        asm.add_configuration('Open')
        assert asm.resolved_suppressed('block_2', config='Open') is False
        asm.activate_configuration('Open')
        assert second.suppressed is False
        asm.activate_configuration('Default')
        assert second.suppressed is True

    def test_copy_from_copies_suppress(self, tmp_path):
        asm, first, second = _assembly(tmp_path)
        second.suppressed = True
        asm.add_configuration('Copy', copy_from='Default')
        assert asm.resolved_suppressed('block_2', config='Copy') is True

    def test_set_configuration_suppressed(self, tmp_path):
        asm, first, second = _assembly(tmp_path)
        asm.add_configuration('Collapsed')
        asm.set_configuration_suppressed('Collapsed', 'block_2', True)
        assert second.suppressed is False
        asm.activate_configuration('Collapsed')
        assert second.suppressed is True
        assert asm.resolved_suppressed('block_2') is True


class TestMateOverrides:
    def test_offset_override_and_suppress(self, tmp_path):
        asm, first, second = _assembly(tmp_path)
        gap = asm.get_mate('gap')
        assert gap.offset_si == pytest.approx(0.020)
        assert gap.suppressed is False
        asm.add_configuration('Collapsed')
        asm.configure(
            'Collapsed',
            suppress_mates=['gap'],
            mate_overrides={'gap': {'offset': 8.0 * mm}},
        )
        assert gap.offset_si == pytest.approx(0.020)
        assert gap.suppressed is False
        asm.activate_configuration('Collapsed')
        assert gap.offset_si == pytest.approx(0.008)
        assert gap.suppressed is True
        asm.activate_configuration('Default')
        assert gap.offset_si == pytest.approx(0.020)
        assert gap.suppressed is False

    def test_resolved_mate_suppressed_by_name(self, tmp_path):
        asm, _, _ = _assembly(tmp_path)
        asm.add_configuration('Collapsed')
        asm.set_mate_suppressed('Collapsed', 'gap', True)
        assert asm.resolved_mate_suppressed('gap', config='Collapsed') is True
        assert asm.resolved_mate_suppressed('gap', config='Default') is False
        gap = asm.get_mate('gap')
        assert asm.resolved_mate_suppressed(gap, config='Collapsed') is True

    def test_unknown_mate_refuses(self, tmp_path):
        asm, _, _ = _assembly(tmp_path)
        asm.add_configuration('Collapsed')
        with pytest.raises(ValueError, match=MATE_UNKNOWN.format(name='Nope')):
            asm.set_mate_override('Collapsed', 'Nope', 'offset', 8.0 * mm)

    def test_unknown_mate_param_refuses(self, tmp_path):
        asm, _, _ = _assembly(tmp_path)
        asm.add_configuration('Collapsed')
        with pytest.raises(ValueError, match='has no parameter'):
            asm.set_mate_override('Collapsed', 'gap', 'nope', 8.0 * mm)

    def test_quantity_required_for_public_offset(self, tmp_path):
        asm, _, _ = _assembly(tmp_path)
        asm.add_configuration('Collapsed')
        with pytest.raises(TypeError, match='length Quantity'):
            asm.set_mate_override('Collapsed', 'gap', 'offset', 8)

    def test_clear_mate_override_restores_factory(self, tmp_path):
        asm, _, _ = _assembly(tmp_path)
        gap = asm.get_mate('gap')
        asm.add_configuration('Collapsed')
        asm.set_mate_override('Collapsed', 'gap', 'offset', 8.0 * mm)
        asm.activate_configuration('Collapsed')
        assert gap.offset_si == pytest.approx(0.008)
        asm.clear_mate_override('Collapsed', 'gap', 'offset')
        assert gap.offset_si == pytest.approx(0.020)


class TestActivateRebuild:
    def test_switch_rebuilds_part_config_and_suppress(self, tmp_path):
        asm, first, second = _assembly(tmp_path)
        asm.add_configuration('Collapsed')
        asm.configure(
            'Collapsed',
            components={'block_1': {'configuration': 'Thin'}},
            suppress=['block_2'],
            suppress_mates=['gap'],
        )
        asm.activate_configuration('Collapsed')
        assert first.part.get_feature('Pad').params['depth_si'] == pytest.approx(0.004)
        assert second.suppressed is True
        assert asm.get_mate('gap').suppressed is True
        asm.activate_configuration('Default')
        assert first.part.get_feature('Pad').params['depth_si'] == pytest.approx(0.010)
        assert second.suppressed is False
        assert asm.get_mate('gap').suppressed is False

    def test_rebuild_is_deterministic(self, tmp_path):
        from kenforma.geometry.assembly_hashing import assembly_geometry_hash

        asm, first, second = _assembly(tmp_path)
        asm.add_configuration('Collapsed')
        asm.configure(
            'Collapsed',
            components={'block_1': 'Thin'},
            suppress=['block_2'],
        )
        hashes = []
        depths = []
        flags = []
        for _ in range(3):
            asm.activate_configuration('Collapsed')
            hashes.append(assembly_geometry_hash(asm))
            depths.append(first.part.get_feature('Pad').params['depth_si'])
            flags.append(second.suppressed)
            asm.activate_configuration('Default')
        assert len(set(hashes)) == 1
        assert depths == [pytest.approx(0.004)] * 3
        assert flags == [True, True, True]
        asm.activate_configuration('Default')
        default_hash = assembly_geometry_hash(asm)
        asm.activate_configuration('Collapsed')
        asm.activate_configuration('Default')
        assert assembly_geometry_hash(asm) == default_hash

    def test_activate_unknown_refuses(self, tmp_path):
        asm = Assembly(name='empty', units=_units(), base_path=tmp_path)
        with pytest.raises(ValueError, match="No configuration is named 'Nope'."):
            asm.activate_configuration('Nope')

    def test_activate_already_active_is_noop(self, tmp_path):
        asm, first, _ = _assembly(tmp_path, n=1, offset=False)
        asm.add_configuration('Collapsed')
        asm.set_component_configuration('Collapsed', 'block_1', 'Thin')
        asm._undo_stack.clear()
        asm._undo_labels.clear()
        asm._redo_stack.clear()
        asm._redo_labels.clear()
        asm.activate_configuration('Default')
        assert asm._undo_stack == []
        asm.activate_configuration('Collapsed')
        assert len(asm._undo_stack) == 1
        asm.activate_configuration('Collapsed')
        assert len(asm._undo_stack) == 1
        assert asm.active_configuration == 'Collapsed'


class TestTableEdits:
    def test_duplicate_name_refuses(self, tmp_path):
        asm = Assembly(name='empty', units=_units(), base_path=tmp_path)
        asm.add_configuration('Collapsed')
        with pytest.raises(ValueError, match=CONFIGURATION_EXISTS.format(name='Collapsed')):
            asm.add_configuration('Collapsed')

    def test_cannot_remove_default(self, tmp_path):
        asm = Assembly(name='empty', units=_units(), base_path=tmp_path)
        asm.add_configuration('Collapsed')
        with pytest.raises(ValueError, match=CONFIGURATION_DEFAULT_LOCKED):
            asm.remove_configuration('Default')

    def test_cannot_remove_active(self, tmp_path):
        asm = Assembly(name='empty', units=_units(), base_path=tmp_path)
        asm.add_configuration('Collapsed')
        asm.activate_configuration('Collapsed')
        with pytest.raises(ValueError, match=CONFIGURATION_ACTIVE_LOCKED.format(name='Collapsed')):
            asm.remove_configuration('Collapsed')

    def test_remove_and_rename(self, tmp_path):
        asm = Assembly(name='empty', units=_units(), base_path=tmp_path)
        asm.add_configuration('Collapsed')
        asm.add_configuration('Wide')
        asm.remove_configuration('Wide')
        assert asm.configurations == ('Default', 'Collapsed')
        asm.rename_configuration('Collapsed', 'Compact')
        assert asm.configurations == ('Default', 'Compact')
        asm.activate_configuration('Compact')
        asm.rename_configuration('Compact', 'Collapsed')
        assert asm.active_configuration == 'Collapsed'

    def test_empty_name_refuses(self, tmp_path):
        asm = Assembly(name='empty', units=_units(), base_path=tmp_path)
        with pytest.raises(ValueError, match='non-empty'):
            asm.add_configuration('   ')


class TestSaveLoad:
    def test_file_round_trip(self, tmp_path):
        path = tmp_path / 'two.kenforma'
        path.write_text(_file_two_configs(tmp_path), encoding='utf-8')
        first = KenformaRunner().run(str(path))
        assert first.success and first.assembly is not None
        self._assert_collapsed(first.assembly)
        copy = tmp_path / 'two_reload.kenforma'
        copy.write_text(path.read_text(encoding='utf-8'), encoding='utf-8')
        second = KenformaRunner().run(str(copy))
        assert second.success and second.assembly is not None
        self._assert_collapsed(second.assembly)
        from kenforma.geometry.assembly_hashing import assembly_geometry_hash
        assert assembly_geometry_hash(first.assembly) == (
            assembly_geometry_hash(second.assembly)
        )

    def test_runner_configuration_flag(self, tmp_path):
        path = tmp_path / 'two.kenforma'
        path.write_text(_file_two_configs(tmp_path), encoding='utf-8')
        collapsed = KenformaRunner().run(str(path))
        default = KenformaRunner().run(str(path), configuration='Default')
        assert collapsed.assembly.active_configuration == 'Collapsed'
        assert default.success and default.assembly is not None
        assert default.assembly.active_configuration == 'Default'
        assert default.assembly.get_instance('block_1').part.get_feature(
            'Pad').params['depth_si'] == pytest.approx(0.010)
        assert default.assembly.get_instance('block_2').suppressed is False
        missing = KenformaRunner().run(str(path), configuration='Nope')
        assert missing.success is False
        assert missing.errors == ["No configuration is named 'Nope'."]

    def test_controlled_unknown_configuration_is_stamped(self, tmp_path):
        path = tmp_path / 'controlled.kenforma'
        path.write_text(
            '# Classification: ITAR CONTROLLED\n' + _file_two_configs(tmp_path),
            encoding='utf-8',
        )
        result = KenformaRunner().run(str(path), configuration='Nope')
        assert result.success is False
        assert result.errors == ["No configuration is named 'Nope'."]
        assert result.assembly is not None
        assert result.assembly._classification == Classification.ITAR
        assert result.assembly.classification == 'ITAR'
        assert result.assembly._source_path == path.resolve()
        with pytest.raises(ITARViolationError, match='allow_itar'):
            export_step(result.assembly, str(tmp_path / 'out.step'))

    def test_runner_does_not_activate_after_failed_run(self, tmp_path):
        broken = tmp_path / 'missing.kenforma'
        path = tmp_path / 'with_broken.kenforma'
        _write_part(tmp_path)
        path.write_text(
            _file_two_configs(tmp_path).rstrip()
            + f"""
assembly.insert({broken.name!r}, name='gone')
""",
            encoding='utf-8',
        )
        result = KenformaRunner().run(str(path), configuration='Default')
        assert result.assembly is not None
        assert result.errors
        assert result.assembly.active_configuration == 'Collapsed'
        assert any(
            "Configuration 'Default' was not applied because the run failed."
            in message
            for message in result.warnings
        )

    def test_old_file_via_execute_source(self):
        from kenforma.units import execute_kenforma_source

        source = (EXAMPLES / 'engine_mount.kenforma').read_text(encoding='utf-8')
        ns = execute_kenforma_source(
            source,
            extra_globals={'__file__': str(EXAMPLES / 'engine_mount.kenforma')},
            filename='<old>',
        )
        asm = ns['assembly']
        assert asm.configurations == ('Default',)
        assert asm.active_configuration == 'Default'

    @staticmethod
    def _assert_collapsed(asm):
        assert asm.configurations == ('Default', 'Collapsed')
        assert asm.active_configuration == 'Collapsed'
        assert asm.get_instance('block_1').part.get_feature(
            'Pad').params['depth_si'] == pytest.approx(0.004)
        assert asm.get_instance('block_2').suppressed is True
        assert asm.get_mate('gap').suppressed is True
        assert asm.resolved_component_configuration(
            'block_1', config='Default') == 'Default'


class TestUndo:
    def test_activate_is_one_undo_step(self, tmp_path):
        asm, first, _ = _assembly(tmp_path, n=1, offset=False)
        asm.add_configuration('Collapsed')
        asm.set_component_configuration('Collapsed', 'block_1', 'Thin')
        asm._undo_stack.clear()
        asm._undo_labels.clear()
        asm._redo_stack.clear()
        asm._redo_labels.clear()
        asm.activate_configuration('Collapsed')
        assert first.part.get_feature('Pad').params['depth_si'] == pytest.approx(0.004)
        assert asm.undo() is True
        assert asm.active_configuration == 'Default'
        assert first.part.get_feature('Pad').params['depth_si'] == pytest.approx(0.010)
        assert asm.redo() is True
        assert asm.active_configuration == 'Collapsed'
        assert first.part.get_feature('Pad').params['depth_si'] == pytest.approx(0.004)

    def test_add_configuration_undo(self, tmp_path):
        asm, _, _ = _assembly(tmp_path, n=1, offset=False)
        asm._undo_stack.clear()
        asm._undo_labels.clear()
        asm.add_configuration('Collapsed')
        assert asm.configurations == ('Default', 'Collapsed')
        assert asm.undo() is True
        assert asm.configurations == ('Default',)

    def test_configure_is_one_undo_group(self, tmp_path):
        asm, first, second = _assembly(tmp_path)
        asm.add_configuration('Collapsed')
        asm._undo_stack.clear()
        asm._undo_labels.clear()
        asm.configure(
            'Collapsed',
            components={'block_1': 'Thin'},
            suppress=['block_2'],
        )
        assert asm.undo_history[-1] == 'configure Collapsed'
        asm.activate_configuration('Collapsed')
        assert first.part.get_feature('Pad').params['depth_si'] == pytest.approx(0.004)
        assert second.suppressed is True
        assert asm.undo() is True
        assert asm.undo() is True
        assert asm.configuration_overrides('Collapsed') == {
            'components': {},
            'suppress': {},
            'mates': {},
            'mate_suppress': {},
        }

    def test_undo_redo_configure_then_activate(self, tmp_path):
        asm, first, second = _assembly(tmp_path)
        asm.add_configuration('Collapsed')
        asm._undo_stack.clear()
        asm._undo_labels.clear()
        asm._redo_stack.clear()
        asm._redo_labels.clear()
        asm.configure(
            'Collapsed',
            components={'block_1': 'Thin'},
            suppress=['block_2'],
        )
        asm.activate_configuration('Collapsed')
        assert asm.active_configuration == 'Collapsed'
        assert first.part.get_feature('Pad').params['depth_si'] == pytest.approx(0.004)
        assert second.suppressed is True
        assert asm.undo() is True
        assert asm.active_configuration == 'Default'
        assert first.part.get_feature('Pad').params['depth_si'] == pytest.approx(0.010)
        assert second.suppressed is False
        assert asm.configuration_overrides('Collapsed')['components']
        assert asm.undo() is True
        assert asm.configuration_overrides('Collapsed') == {
            'components': {},
            'suppress': {},
            'mates': {},
            'mate_suppress': {},
        }
        assert asm.redo() is True
        assert asm.resolved_component_configuration(
            'block_1', config='Collapsed') == 'Thin'
        assert asm.resolved_suppressed('block_2', config='Collapsed') is True
        assert asm.active_configuration == 'Default'
        assert asm.redo() is True
        assert asm.active_configuration == 'Collapsed'
        assert first.part.get_feature('Pad').params['depth_si'] == pytest.approx(0.004)
        assert second.suppressed is True


class TestPickleAndCopy:
    def test_pickle_round_trip_keeps_configs(self, tmp_path):
        asm, first, second = _assembly(tmp_path)
        asm.add_configuration('Collapsed')
        asm.configure(
            'Collapsed',
            components={'block_1': 'Thin'},
            suppress=['block_2'],
        )
        asm.activate_configuration('Collapsed')
        loaded = pickle.loads(pickle.dumps(asm))
        assert loaded.configurations == ('Default', 'Collapsed')
        assert loaded.active_configuration == 'Collapsed'
        assert loaded.get_instance('block_1').part.get_feature(
            'Pad').params['depth_si'] == pytest.approx(0.004)
        assert loaded.get_instance('block_2').suppressed is True
        loaded.activate_configuration('Default')
        assert loaded.get_instance('block_1').part.get_feature(
            'Pad').params['depth_si'] == pytest.approx(0.010)

    def test_old_pickle_without_config_fields_becomes_default(self, tmp_path):
        asm, _, _ = _assembly(tmp_path, n=1, offset=False)
        state = asm.__dict__.copy()
        state.pop('_configurations', None)
        state.pop('_active_configuration', None)
        state.pop('_config_factory', None)
        clone = Assembly.__new__(Assembly)
        clone.__setstate__(state)
        assert clone.configurations == ('Default',)
        assert clone.active_configuration == 'Default'
        assert clone.get_instance('block_1') is not None

    def test_old_pickle_without_ids_assigns_and_remaps(self, tmp_path):
        asm, _, _ = _assembly(tmp_path, n=1, offset=False)
        loaded = pickle.loads(pickle.dumps(asm))
        inst = loaded.get_instance('block_1')
        inst.__dict__.pop('_config_id', None)
        state = dict(loaded.__dict__)
        state.pop('_configurations', None)
        state.pop('_active_configuration', None)
        state.pop('_config_factory', None)
        state.pop('_next_config_id', None)
        clone = Assembly.__new__(Assembly)
        clone.__setstate__(state)
        key = instance_config_key(clone, clone.get_instance('block_1'))
        assert is_config_id_key(key)
        assert clone._next_config_id > clone.get_instance('block_1')._config_id

    def test_old_pickle_name_key_hash_two_remaps(self, tmp_path):
        _write_part(tmp_path)
        asm = Assembly(name='stack', units=_units(), base_path=tmp_path)
        named = asm.insert('block.kenforma', name='#2')
        asm.add_configuration('Collapsed')
        asm.set_component_configuration('Collapsed', named, 'Thin')
        loaded = pickle.loads(pickle.dumps(asm))
        inst = loaded.get_instance('#2')
        inst.__dict__.pop('_config_id', None)
        from kenforma.assembly.configuration import instance_factory_record
        state = dict(loaded.__dict__)
        state['_config_factory'] = {
            '#2': instance_factory_record(inst),
        }
        collapsed = [
            cfg for cfg in state['_configurations'] if cfg.name == 'Collapsed'
        ][0]
        collapsed.component_configs = {'#2': 'Thin'}
        collapsed.suppress_overrides = {}
        state.pop('_next_config_id', None)
        clone = Assembly.__new__(Assembly)
        clone.__setstate__(state)
        key = instance_config_key(clone, clone.get_instance('#2'))
        assert is_config_id_key(key)
        assert key != '#2'
        stored = clone.configuration_overrides('Collapsed')['components']
        assert stored == {key: 'Thin'}
        clone.activate_configuration('Collapsed')
        assert clone.get_instance('#2').part.active_configuration == 'Thin'

    def test_a10257f0_hash_id_keys_remap_to_dollar(self, tmp_path):
        asm, first, _ = _assembly(tmp_path, n=1, offset=False)
        asm.add_configuration('Collapsed')
        asm.set_component_configuration('Collapsed', first, 'Thin')
        loaded = pickle.loads(pickle.dumps(asm))
        inst = loaded.get_instance('block_1')
        cid = inst._config_id
        state = dict(loaded.__dict__)
        state['_config_factory'] = _hashify_config_keys(state['_config_factory'])
        for cfg in state['_configurations']:
            cfg.component_configs = _hashify_config_keys(cfg.component_configs)
            cfg.suppress_overrides = _hashify_config_keys(cfg.suppress_overrides)
            cfg.mate_suppress_overrides = _hashify_config_keys(
                cfg.mate_suppress_overrides)
            cfg.mate_overrides = _hashify_config_keys(cfg.mate_overrides)
        clone = Assembly.__new__(Assembly)
        clone.__setstate__(state)
        key = instance_config_key(clone, clone.get_instance('block_1'))
        assert key == f'${cid}'
        stored = clone.configuration_overrides('Collapsed')['components']
        assert stored == {key: 'Thin'}
        clone.activate_configuration('Collapsed')
        assert clone.get_instance('block_1').part.active_configuration == 'Thin'

    def test_a10257f0_hash_id_does_not_retarget_hash_two_name(self, tmp_path):
        _write_part(tmp_path)
        asm = Assembly(name='stack', units=_units(), base_path=tmp_path)
        named = asm.insert('block.kenforma', name='#2')
        other = asm.insert('block.kenforma', name='block_1')
        asm.add_configuration('Collapsed')
        asm.set_component_configuration('Collapsed', named, 'Thin')
        asm.set_configuration_suppressed('Collapsed', other, True)
        loaded = pickle.loads(pickle.dumps(asm))
        named_id = loaded.get_instance('#2')._config_id
        other_id = loaded.get_instance('block_1')._config_id
        assert named_id != other_id
        state = dict(loaded.__dict__)
        state['_config_factory'] = _hashify_config_keys(state['_config_factory'])
        for cfg in state['_configurations']:
            cfg.component_configs = _hashify_config_keys(cfg.component_configs)
            cfg.suppress_overrides = _hashify_config_keys(cfg.suppress_overrides)
        clone = Assembly.__new__(Assembly)
        clone.__setstate__(state)
        named_key = instance_config_key(clone, clone.get_instance('#2'))
        other_key = instance_config_key(clone, clone.get_instance('block_1'))
        assert named_key == f'${named_id}'
        assert other_key == f'${other_id}'
        stored = clone.configuration_overrides('Collapsed')
        assert stored['components'] == {named_key: 'Thin'}
        assert stored['suppress'] == {other_key: True}
        clone.activate_configuration('Collapsed')
        assert clone.get_instance('#2').part.active_configuration == 'Thin'
        assert clone.get_instance('block_1').suppressed is True

    def test_copy_does_not_share_tables(self, tmp_path):
        import copy

        asm, _, _ = _assembly(tmp_path, n=1, offset=False)
        asm.add_configuration('Collapsed')
        asm._undo_stack.clear()
        clone = copy.copy(asm)
        assert clone._configurations is not asm._configurations
        assert clone._config_factory is not asm._config_factory
        assert clone._undo_stack is not asm._undo_stack
        assert clone._undo_stack == []
        clone.add_configuration('Other')
        assert 'Other' not in asm.configurations
        assert clone.configurations == ('Default', 'Collapsed', 'Other')
        assert asm._undo_stack == []

    def test_deepcopy_preserves_unique_ids(self, tmp_path):
        import copy

        asm, first, second = _assembly(tmp_path)
        gap = asm.get_mate('gap')
        ids = [first._config_id, second._config_id, gap._config_id]
        clone = copy.deepcopy(asm)
        cloned = [
            clone.get_instance('block_1')._config_id,
            clone.get_instance('block_2')._config_id,
            clone.get_mate('gap')._config_id,
        ]
        assert cloned == ids
        assert len(set(cloned)) == len(cloned)
        assert clone._next_config_id > max(cloned)


class TestDrawn:
    def test_suppressed_instance_is_not_drawn(self, tmp_path):
        from kenforma.ui.box_select import instance_is_drawn

        asm, first, second = _assembly(tmp_path)
        assert instance_is_drawn(second) is True
        asm.add_configuration('Collapsed')
        asm.set_configuration_suppressed('Collapsed', 'block_2', True)
        asm.activate_configuration('Collapsed')
        assert instance_is_drawn(second) is False
        asm.activate_configuration('Default')
        assert instance_is_drawn(second) is True


class TestSummary:
    def test_summary_names_the_active_row(self, tmp_path):
        asm, _, _ = _assembly(tmp_path, n=1, offset=False)
        asm.add_configuration('Collapsed')
        text = asm.summary()
        assert 'Configurations: Default, Collapsed (active Default)' in text
        dumped = asm.to_dict()
        assert dumped['configurations'] == ['Default', 'Collapsed']
        assert dumped['active_configuration'] == 'Default'


class TestStaleOverrideKeys:
    def test_delete_does_not_drop_or_retarget(self, tmp_path):
        asm, first, _ = _assembly(tmp_path, n=1, offset=False)
        asm.add_configuration('Collapsed')
        asm.set_component_configuration('Collapsed', first, 'Thin')
        first_key = instance_config_key(asm, first)
        assert is_config_id_key(first_key)
        asm.delete_instance(first)
        stale = asm.stale_configuration_overrides('Collapsed')
        assert stale == [
            StaleAssemblyOverride(
                configuration='Collapsed',
                target_key=first_key,
                kind='component',
            ),
        ]
        stored = asm.configuration_overrides('Collapsed')['components']
        assert first_key in stored
        assert stored[first_key] == 'Thin'
        replacement = asm.insert('block.kenforma', name='block_1')
        assert instance_config_key(asm, replacement) != first_key
        with pytest.warns(UserWarning, match='no longer on the assembly'):
            asm.activate_configuration('Collapsed')
        assert asm.stale_configuration_overrides('Collapsed') == stale
        assert first_key in asm.configuration_overrides('Collapsed')['components']
        assert replacement.part.active_configuration == 'Default'
        assert replacement.part.get_feature('Pad').params['depth_si'] == pytest.approx(0.010)

    def test_delete_mate_does_not_drop_or_retarget(self, tmp_path):
        asm, first, second = _assembly(tmp_path)
        gap = asm.get_mate('gap')
        asm.add_configuration('Collapsed')
        asm.set_mate_override('Collapsed', gap, 'offset', 8.0 * mm)
        gap_key = mate_config_key(asm, gap)
        assert is_config_id_key(gap_key)
        asm.delete_mate(gap)
        stale = asm.stale_configuration_overrides('Collapsed')
        assert any(row.target_key == gap_key and row.kind == 'mate_param'
                   for row in stale)
        stored = asm.configuration_overrides('Collapsed')['mates']
        assert gap_key in stored
        replacement = asm.mate_distance(
            first.face('+X'),
            second.face('-X'),
            20.0 * mm,
            name='gap',
        )
        assert mate_config_key(asm, replacement) != gap_key
        with pytest.warns(UserWarning, match='no longer on the assembly'):
            asm.activate_configuration('Collapsed')
        assert gap_key in asm.configuration_overrides('Collapsed')['mates']
        assert replacement.offset_si == pytest.approx(0.020)

    def test_insert_does_not_retarget_existing(self, tmp_path):
        asm, first, _ = _assembly(tmp_path, n=1, offset=False)
        asm.add_configuration('Collapsed')
        asm.set_component_configuration('Collapsed', first, 'Thin')
        first_key = instance_config_key(asm, first)
        extra = asm.insert('block.kenforma', name='block_2')
        assert instance_config_key(asm, extra) != first_key
        assert asm.stale_configuration_overrides('Collapsed') == []
        asm.activate_configuration('Collapsed')
        assert first.part.get_feature('Pad').params['depth_si'] == pytest.approx(0.004)
        assert extra.part.get_feature('Pad').params['depth_si'] == pytest.approx(0.010)


class TestStableIds:
    def test_hash_prefix_name_is_not_a_config_id(self, tmp_path):
        _write_part(tmp_path)
        asm = Assembly(name='stack', units=_units(), base_path=tmp_path)
        named = asm.insert('block.kenforma', name='#block')
        key = instance_config_key(asm, named)
        assert is_config_id_key(key)
        assert is_config_id_key('#block') is False
        assert is_config_id_key('$1') is True
        assert is_config_id_key('#1') is False
        asm.add_configuration('Collapsed')
        asm.set_component_configuration('Collapsed', named, 'Thin')
        stored = asm.configuration_overrides('Collapsed')['components']
        assert key in stored
        assert '#block' not in stored

    def test_hash_two_name_does_not_collide_with_id(self, tmp_path):
        _write_part(tmp_path)
        asm = Assembly(name='stack', units=_units(), base_path=tmp_path)
        named = asm.insert('block.kenforma', name='#2')
        extra = asm.insert('block.kenforma', name='block_2')
        named_key = instance_config_key(asm, named)
        extra_key = instance_config_key(asm, extra)
        assert is_config_id_key(named_key)
        assert is_config_id_key(extra_key)
        assert named_key != extra_key
        assert named_key != '#2'
        asm.add_configuration('Collapsed')
        asm.set_component_configuration('Collapsed', named, 'Thin')
        stored = asm.configuration_overrides('Collapsed')['components']
        assert stored[named_key] == 'Thin'
        assert '#2' not in stored
        assert extra_key not in stored

    def test_dollar_digits_name_is_refused(self, tmp_path):
        _write_part(tmp_path)
        asm = Assembly(name='stack', units=_units(), base_path=tmp_path)
        with pytest.raises(
            ValueError,
            match=re.escape(RESERVED_CONFIG_ID_NAME.format(name='$2')),
        ):
            asm.insert('block.kenforma', name='$2')
        first = asm.insert('block.kenforma', name='block_1')
        first.fixed()
        with pytest.raises(
            ValueError,
            match=re.escape(RESERVED_CONFIG_ID_NAME.format(name='$3')),
        ):
            asm.mate_fixed(first, name='$3')

    def test_non_ascii_digits_are_not_config_ids(self):
        assert is_config_id_key('$1') is True
        assert is_config_id_key('#1') is False
        assert is_config_id_key('$١') is False
        assert is_config_id_key('$²') is False


class TestDegenerateConfigs:
    def test_all_instances_suppressed(self, tmp_path):
        asm, first, second = _assembly(tmp_path)
        asm.add_configuration('Bare')
        for inst in asm.instances:
            asm.set_configuration_suppressed('Bare', inst, True)
        asm.activate_configuration('Bare')
        assert all(inst.suppressed for inst in asm.instances)
        asm.activate_configuration('Default')
        assert all(not inst.suppressed for inst in asm.instances)

    def test_empty_assembly_non_default_activates(self, tmp_path):
        asm = Assembly(name='empty', units=_units(), base_path=tmp_path)
        asm.add_configuration('Collapsed')
        asm.activate_configuration('Collapsed')
        assert asm.active_configuration == 'Collapsed'
        assert asm.n_instances == 0


class TestSharedPartConflict:
    def test_pattern_clones_cannot_pick_different_part_configs(self, tmp_path):
        _write_part(tmp_path)
        asm = Assembly(name='row', units=_units(), base_path=tmp_path)
        seed = asm.insert('block.kenforma', name='seed')
        seed.fixed()
        pattern = asm.pattern_linear(
            seed, direction='+X', spacing=20.0 * mm, count=2, name='Row')
        clone = pattern.instance(1)
        assert clone.part is seed.part
        asm.add_configuration('Split')
        asm.set_component_configuration('Split', seed, 'Thin')
        asm.set_component_configuration('Split', clone, 'Default')
        asm._undo_stack.clear()
        asm._undo_labels.clear()
        with pytest.raises(ValueError, match='share a Part'):
            asm.activate_configuration('Split')
        assert asm.active_configuration == 'Default'
        assert seed.part.active_configuration == 'Default'
        assert seed.part.get_feature('Pad').params['depth_si'] == pytest.approx(0.010)
        assert asm._undo_stack == []

    def test_refused_activate_restores_partial_apply(self, tmp_path):
        asm, first, second = _assembly(tmp_path)
        asm.add_configuration('Collapsed')
        asm.set_component_configuration('Collapsed', 'block_1', 'Thin')
        key = instance_config_key(asm, second)
        cfg = asm._require_configuration('Collapsed')
        cfg.component_configs[key] = 'Nope'
        asm._undo_stack.clear()
        asm._undo_labels.clear()
        before_depth = first.part.get_feature('Pad').params['depth_si']
        with pytest.raises(ValueError, match="has no configuration named 'Nope'"):
            asm.activate_configuration('Collapsed')
        assert asm.active_configuration == 'Default'
        assert first.part.active_configuration == 'Default'
        assert first.part.get_feature('Pad').params['depth_si'] == pytest.approx(
            before_depth)
        assert asm._undo_stack == []


class TestActiveRowEdits:
    def test_direct_instance_suppress_records_and_undoes(self, tmp_path):
        asm, _, second = _assembly(tmp_path)
        asm._undo_stack.clear()
        asm._undo_labels.clear()
        second.suppressed = True
        assert second.suppressed is True
        assert asm.resolved_suppressed('block_2') is True
        assert asm.undo() is True
        assert second.suppressed is False
        assert asm.resolved_suppressed('block_2') is False

    def test_direct_mate_suppress_records_and_undoes(self, tmp_path):
        asm, _, _ = _assembly(tmp_path)
        gap = asm.get_mate('gap')
        asm._undo_stack.clear()
        asm._undo_labels.clear()
        gap.suppressed = True
        assert gap.suppressed is True
        assert asm.resolved_mate_suppressed('gap') is True
        assert asm.undo() is True
        assert gap.suppressed is False
        assert asm.resolved_mate_suppressed('gap') is False

    def test_direct_mate_param_records_and_undoes(self, tmp_path):
        asm, _, _ = _assembly(tmp_path)
        gap = asm.get_mate('gap')
        asm._undo_stack.clear()
        asm._undo_labels.clear()
        gap.offset_si = 0.008
        assert gap.offset_si == pytest.approx(0.008)
        assert asm.resolved_mate_param('gap', 'offset') == pytest.approx(0.008)
        assert asm.undo() is True
        assert gap.offset_si == pytest.approx(0.020)

    def test_direct_part_config_switch_records_and_undoes(self, tmp_path):
        asm, first, _ = _assembly(tmp_path, n=1, offset=False)
        asm._undo_stack.clear()
        asm._undo_labels.clear()
        first.part.activate_configuration('Thin')
        assert first.part.active_configuration == 'Thin'
        assert asm.resolved_component_configuration('block_1') == 'Thin'
        assert asm.undo() is True
        assert first.part.active_configuration == 'Default'
        assert asm.resolved_component_configuration('block_1') == 'Default'
