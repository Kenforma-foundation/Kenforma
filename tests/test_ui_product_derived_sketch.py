"""
tests/test_ui_product_derived_sketch.py
======================================
Ctrl+K Derived Sketch… — discovery, emit, preflight, and form.

Qt-free pins cover emit, validation, preflight, and disabled
reasons. Qt tests drive the dialog. Screenshots are
``widget.grab()`` under ``/tmp/batch-l9-derived-sketch-*.png``.
Copied geometry is a live-linked derived sketch, not an independent
profile. Fixtures are ordinary CAD source.
"""

from __future__ import annotations

import os
import sys
from types import SimpleNamespace

import pytest

from kenforma.runner import KenformaRunner
from kenforma.ui.feature_name import feature_name_message, names_in_use
from kenforma.ui.picking import Refusal
from kenforma.ui.product_command_loader import (
    _clear_product_command_cache,
    discover_product_commands,
)
from kenforma.ui.product_derived_sketch import (
    ASSEMBLY_DISABLED,
    DERIVED_SKETCH_KEYWORDS,
    EMPTY_SOURCE,
    FILE_CHANGED,
    KEY_DERIVED_SKETCH,
    NEED_FACE,
    NEED_SKETCH_DISABLED,
    PREVIEW_TIP,
    TITLE_DERIVED_SKETCH,
    UNCHANGED,
    DerivedSketchSpec,
    apply_derived_sketch,
    apply_derived_sketch_to_window,
    default_derived_name,
    derived_sketch_command_enabled,
    derived_sketch_disabled_reason,
    format_derived_sketch_call,
    frame_summary_text,
    link_badge_text,
    list_source_candidates,
    next_derived_name,
    normalize_number_text,
    offset_decimal_comma_message,
    offset_not_finite_message,
    preflight_derived_sketch,
    sketch_has_profile,
    validate_derived_sketch,
)
from kenforma.ui.product_extrude_conditions import list_named_faces
from kenforma.ui.source_undo import SourceUndoStack


HOST = """\
from kenforma.color import ColorRegistry
from kenforma.part import Material, Part
from kenforma.units import UnitSystem, mm

part = Part(
    name='pad',
    units=UnitSystem('mm', 'degree'),
    material=Material.aluminum(),
    registry=ColorRegistry(),
)
side = 10.0 * mm
zero = 0.0 * mm

@part.sketch(part.XY_plane, name='PadProfile')
def pad_profile(sk):
    sk.polyline(
        [(zero, zero), (side, zero), (side, side), (zero, side)],
        name='outline',
    )
    return sk

part.extrude(pad_profile, depth=8.0 * mm, name='Pad')
"""

HOST_FILE = """\
from pathlib import Path
from kenforma.color import ColorRegistry
from kenforma.part import Material, Part
from kenforma.units import UnitSystem, mm

_HERE = Path(__file__).name
_TWO = math.sqrt(4.0)
_ONE = int(np.array([1]).shape[0])

part = Part(
    name='pad',
    units=UnitSystem('mm', 'degree'),
    material=Material.aluminum(),
    registry=ColorRegistry(),
)
side = 10.0 * mm
zero = 0.0 * mm

@part.sketch(part.XY_plane, name='PadProfile')
def pad_profile(sk):
    sk.polyline(
        [(zero, zero), (side, zero), (side, side), (zero, side)],
        name='outline',
    )
    return sk

part.extrude(pad_profile, depth=8.0 * mm, name='Pad')
"""

HOST_3D = HOST + "\npart.sketch_3d(name='Path3D')\n"

HOST_GHOST = HOST + """
@part.sketch(part.XY_plane, name='Ghost')
def ghost(sk):
    return sk
"""

HOST_INCH = """\
from kenforma.color import ColorRegistry
from kenforma.part import Material, Part
from kenforma.units import UnitSystem, inch

part = Part(
    name='pad',
    units=UnitSystem('inch', 'degree'),
    material=Material.aluminum(),
    registry=ColorRegistry(),
)
side = 1.0 * inch
zero = 0.0 * inch

@part.sketch(part.XY_plane, name='PadProfile')
def pad_profile(sk):
    sk.polyline(
        [(zero, zero), (side, zero), (side, side), (zero, side)],
        name='outline',
    )
    return sk

part.extrude(pad_profile, depth=0.25 * inch, name='Pad')
"""

HOST_CM = HOST_INCH.replace('inch', 'cm').replace(
    "UnitSystem('cm', 'degree')", "UnitSystem('cm', 'degree')")

HOST_METER = """\
from kenforma.color import ColorRegistry
from kenforma.part import Material, Part
from kenforma.units import UnitSystem, meter

part = Part(
    name='pad',
    units=UnitSystem('m', 'degree'),
    material=Material.aluminum(),
    registry=ColorRegistry(),
)
side = 0.01 * meter
zero = 0.0 * meter

@part.sketch(part.XY_plane, name='PadProfile')
def pad_profile(sk):
    sk.polyline(
        [(zero, zero), (side, zero), (side, side), (zero, side)],
        name='outline',
    )
    return sk

part.extrude(pad_profile, depth=0.008 * meter, name='Pad')
"""

HOST_UNITS_ALIAS = """\
from kenforma.color import ColorRegistry
from kenforma.part import Material, Part
import kenforma.units as u

part = Part(
    name='pad',
    units=u.UnitSystem('inch', 'degree'),
    material=Material.aluminum(),
    registry=ColorRegistry(),
)
side = 1.0 * u.inch
zero = 0.0 * u.inch

@part.sketch(part.XY_plane, name='PadProfile')
def pad_profile(sk):
    sk.polyline(
        [(zero, zero), (side, zero), (side, side), (zero, side)],
        name='outline',
    )
    return sk

part.extrude(pad_profile, depth=0.25 * u.inch, name='Pad')
"""

HOST_METER_AS_M = """\
from kenforma.color import ColorRegistry
from kenforma.part import Material, Part
from kenforma.units import UnitSystem, meter as m

part = Part(
    name='pad',
    units=UnitSystem('m', 'degree'),
    material=Material.aluminum(),
    registry=ColorRegistry(),
)
side = 0.01 * m
zero = 0.0 * m

@part.sketch(part.XY_plane, name='PadProfile')
def pad_profile(sk):
    sk.polyline(
        [(zero, zero), (side, zero), (side, side), (zero, side)],
        name='outline',
    )
    return sk

part.extrude(pad_profile, depth=0.008 * m, name='Pad')
"""

DIALOG = 'kenforma.ui.product_derived_sketch_dialog'
SHOT_PREFIX = '/tmp/batch-l9-derived-sketch'

# Copied from feature_name_message(names_in_use(part), '').
BLANK_NAME = 'A feature name cannot be empty.'


def _run(source: str):
    result = KenformaRunner().run_source(source)
    assert result.success and result.part is not None, list(result.errors or [])
    return result.part


def _plain_exec(source: str):
    namespace = {'__name__': '<derived_sketch_test>'}
    exec(compile(source, '<derived_sketch_test>', 'exec'), namespace, namespace)
    return namespace


def _require_qt():
    from ._qt import require_qt
    os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
    require_qt(allow_module_level=False)


@pytest.fixture
def qapp():
    _require_qt()
    from PyQt6.QtWidgets import QApplication
    yield QApplication.instance() or QApplication([])


def _teardown(dialog) -> None:
    if dialog is None:
        return
    try:
        dialog.close()
        dialog.deleteLater()
    except RuntimeError:
        pass
    from PyQt6.QtCore import QEvent
    from PyQt6.QtWidgets import QApplication
    app = QApplication.instance()
    if app is not None:
        QApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete.value)
        app.processEvents()


def _poly_si(part, name: str):
    node = next(feature for feature in part.features if feature.name == name)
    sketch = node.params['sketch']
    outline = next(iter(sketch._polylines.values()))
    return list(outline._points_si)


class DerivedHost:
    """Real SourceUndoStack plus the private host seams."""

    def __init__(self, source: str = HOST, *, assembly: bool = False):
        self._source = source
        self._part = _run(source)
        self._last_part = self._part
        self.stack = SourceUndoStack()
        self.rebuilds = 0
        self.writes: list[str] = []
        self.replace_ok = True
        self._last_source_replace_error = None
        self._editor = SimpleNamespace(
            text=lambda: self._source,
            go_to_line=lambda _line: None,
        )
        self._statusbar = SimpleNamespace(
            errors=[],
            show_error=lambda m: self._statusbar.errors.append(m),
        )
        self._mate_result = SimpleNamespace(assembly=object()) if assembly else None
        self._dirty = False
        self._viewport = None

    def _replace_feature_source(self, after, *, label):
        if not self.replace_ok:
            self._last_source_replace_error = 'replace refused'
            return False
        if after == self._source:
            return True
        self.stack.as_feature().push(label, self._source, after)
        self._source = after
        self.writes.append(label)
        self._dirty = True
        return True

    def _run_now_after_edit(self):
        self.rebuilds += 1
        self._part = _run(self._source)
        self._last_part = self._part

    def _feature_source_undo(self):
        return self.stack

    def undo(self):
        command = self.stack.undo()
        if command is None:
            return None
        self._source = command.before
        self._part = _run(self._source)
        self._last_part = self._part
        return command


class RealishHost(DerivedHost):
    """Mimics MainWindow._run: never raises; _last_part updates only on success."""

    def _run_now_after_edit(self):
        self.rebuilds += 1
        result = KenformaRunner().run_source(self._source)
        self._mate_result = result
        if result.success and result.part is not None:
            self._part = result.part
            self._last_part = result.part
        return None


def _spec(**kwargs) -> DerivedSketchSpec:
    values = dict(
        source='PadProfile',
        name='OnXZ',
        target_kind='plane',
        plane='XZ',
        offset=0.0,
        offset_text='0',
        face='',
        length_unit='mm',
        name_explicit=True,
    )
    values.update(kwargs)
    return DerivedSketchSpec(**values)


class TestDiscovery:
    def test_provider_is_discovered_once_and_bind_is_lazy(self):
        _clear_product_command_cache()
        sys.modules.pop(DIALOG, None)
        occ_before = {
            name for name in sys.modules
            if name == 'OCC' or name.startswith('OCC.')
        }
        first = discover_product_commands(force=True)
        rows = [cmd for cmd in first if cmd.spec.key == KEY_DERIVED_SKETCH]
        assert len(rows) == 1
        cmd = rows[0]
        assert cmd.spec.title == TITLE_DERIVED_SKETCH
        assert cmd.spec.title == 'Derived Sketch…'
        assert cmd.origin.endswith('.cmd_14_derived_sketch')
        assert cmd.spec.keywords == DERIVED_SKETCH_KEYWORDS
        assert cmd.spec.group == 'Features'
        assert cmd.spec.contexts == frozenset(('part',))
        assert cmd.spec.enabled is derived_sketch_command_enabled
        window = SimpleNamespace()
        trigger = cmd.bind(window)
        assert callable(trigger)
        assert DIALOG not in sys.modules
        occ_after = {
            name for name in sys.modules
            if name == 'OCC' or name.startswith('OCC.')
        }
        assert occ_after == occ_before

    def test_bind_does_not_import_dialog(self):
        _clear_product_command_cache()
        sys.modules.pop(DIALOG, None)
        cmd = next(
            row for row in discover_product_commands(force=True)
            if row.spec.key == KEY_DERIVED_SKETCH
        )
        cmd.bind(SimpleNamespace())
        assert DIALOG not in sys.modules

    def test_copy_sketch_hits_palette(self):
        from kenforma.ui.primary_chrome import filter_commands

        _clear_product_command_cache()
        specs = [row.spec for row in discover_product_commands(force=True)]
        hits = filter_commands('copy sketch', specs)
        assert any(cmd.key == KEY_DERIVED_SKETCH for cmd in hits)


class TestDisabledReasons:
    def test_assembly_and_missing_sketch_literals(self):
        assembly = DerivedHost(assembly=True)
        assert derived_sketch_disabled_reason(assembly) == ASSEMBLY_DISABLED
        assert derived_sketch_disabled_reason(assembly) == (
            'Derived Sketch works on a part. Open a part document first.')
        assert derived_sketch_command_enabled(assembly) is False
        empty = SimpleNamespace(_last_part=None, _mate_result=None)
        assert derived_sketch_disabled_reason(empty) == NEED_SKETCH_DISABLED
        assert derived_sketch_disabled_reason(empty) == (
            'Derived Sketch needs a sketch to copy. Add a sketch and run the part first.')
        assert derived_sketch_command_enabled(empty) is False
        part = DerivedHost()
        assert derived_sketch_disabled_reason(part) == ''
        assert derived_sketch_command_enabled(part) is True


class TestDecision5:
    def test_behaviour_strings_are_literals(self):
        assert TITLE_DERIVED_SKETCH == 'Derived Sketch…'
        assert ASSEMBLY_DISABLED == (
            'Derived Sketch works on a part. Open a part document first.')
        assert NEED_SKETCH_DISABLED == (
            'Derived Sketch needs a sketch to copy. Add a sketch and run the part first.')
        assert PREVIEW_TIP == (
            'Preview after OK: the copy appears in the viewport when the part rebuilds.')
        assert UNCHANGED == (
            'The feature was not added. The feature tree is unchanged.')
        assert EMPTY_SOURCE == 'That sketch has no profile to copy.'
        assert NEED_FACE == 'Pick a planar face.'
        assert FILE_CHANGED == (
            'The file changed while Derived Sketch… was open.')


class TestEmit:
    def test_emit_xz_plane_on_keyword(self):
        text = format_derived_sketch_call('part', _spec())
        assert text == (
            "part.derived_sketch('PadProfile', on=part.XZ_plane, name='OnXZ')"
        )

    def test_emit_xy_offset_plane(self):
        text = format_derived_sketch_call('part', _spec(
            name='Lifted', plane='XY', offset=5.0, offset_text='5',
        ))
        assert text == (
            "part.derived_sketch('PadProfile', on=part.offset_plane("
            "part.XY_plane, 5 * mm), name='Lifted')"
        )

    def test_emit_face(self):
        text = format_derived_sketch_call('part', _spec(
            name='OnTop', target_kind='face', face='Pad.top',
        ))
        assert text == (
            "part.derived_sketch('PadProfile', on='Pad.top', name='OnTop')"
        )

    def test_omit_name_when_not_explicit(self):
        text = format_derived_sketch_call('part', _spec(
            name='DerivedPadProfile', name_explicit=False,
        ))
        assert text == "part.derived_sketch('PadProfile', on=part.XZ_plane)"
        assert 'name=' not in text

    def test_inch_format_never_emits_mm(self):
        text = format_derived_sketch_call('part', _spec(
            name='Lifted', plane='XY', offset=2.5, offset_text='2.5',
            length_unit='in',
        ))
        assert '* mm' not in text
        assert '* inch' in text


class TestCandidates:
    def test_source_candidates_exclude_3d_sketches(self):
        part = _run(HOST_3D)
        names = [row.name for row in list_source_candidates(HOST_3D, part)]
        assert 'PadProfile' in names
        assert 'Path3D' not in names
        assert all(row.kind != 'sketch_3d' for row in
                   list_source_candidates(HOST_3D, part))

    def test_source_candidates_list_sketches_then_derived(self):
        host = DerivedHost()
        apply_derived_sketch_to_window(host, _spec())
        names = [row.name for row in list_source_candidates(
            host._source, host._last_part)]
        assert names[0] == 'PadProfile'
        assert 'OnXZ' in names
        assert names.index('PadProfile') < names.index('OnXZ')

    def test_unused_ghost_and_empty_sketches_are_not_listed(self):
        part = _run(HOST_GHOST)
        names = [row.name for row in list_source_candidates(HOST_GHOST, part)]
        assert 'PadProfile' in names
        assert 'Ghost' not in names
        assert 'ghost' not in names
        empty = SimpleNamespace(
            _lines={}, _arcs={}, _circles={}, _ellipses={},
            _polylines={}, _conics={}, _parabolas={},
            _style_splines={}, _curves={},
            _constructions={'CL1': object()},
        )
        assert sketch_has_profile(empty) is False
        profile = SimpleNamespace(
            _lines={}, _arcs={}, _circles={}, _ellipses={},
            _polylines={'outline': object()}, _conics={}, _parabolas={},
            _style_splines={}, _curves={},
        )
        assert sketch_has_profile(profile) is True

    def test_empty_in_tree_sketch_is_not_listed(self):
        part = _run(HOST)
        empty_sketch = SimpleNamespace(
            _lines={}, _arcs={}, _circles={}, _ellipses={},
            _polylines={}, _conics={}, _parabolas={},
            _style_splines={}, _curves={},
            _constructions={'CL1': object()},
        )
        extra = SimpleNamespace(
            name='EmptySk', kind='sketch', method='user',
            params={'sketch': empty_sketch},
        )
        wrapped = SimpleNamespace(
            features=tuple(part.features) + (extra,),
        )
        names = [row.name for row in list_source_candidates(HOST, wrapped)]
        assert 'PadProfile' in names
        assert 'EmptySk' not in names
        assert 'empty_sk' not in names

    def test_empty_source_refuses_with_plain_copy(self):
        part = SimpleNamespace(features=[
            SimpleNamespace(
                name='EmptySk', kind='sketch', method='user',
                params={'sketch': SimpleNamespace(
                    _lines={}, _arcs={}, _circles={}, _ellipses={},
                    _polylines={}, _conics={}, _parabolas={},
                    _style_splines={}, _curves={},
                )},
            ),
        ])
        refused = validate_derived_sketch(
            _spec(source='EmptySk', name='Copy'), part=part)
        assert refused is not None
        assert refused[0] == 'That sketch has no profile to copy.'
        assert refused[0] == EMPTY_SOURCE


class TestPreflight:
    def test_stale_rename_refuses_before_write(self):
        stale = _run(HOST)
        renamed = HOST.replace("name='PadProfile'", "name='Profile2'")
        result = apply_derived_sketch(renamed, _spec(), part=stale)
        assert isinstance(result, Refusal)
        assert result.message == UNCHANGED
        assert result.message == (
            'The feature was not added. The feature tree is unchanged.')
        assert result.fix == 'PadProfile is not in this part.'
        assert str(result) == (
            'The feature was not added. The feature tree is unchanged. '
            'PadProfile is not in this part.')
        assert str(result).count(
            'The feature was not added. The feature tree is unchanged.') == 1
        assert 'derived_sketch' not in renamed

    def test_preflight_self_cycle_is_plain_copy(self):
        from kenforma.part._derived_sketch import SELF_CYCLE
        from kenforma.ui.product_derived_sketch import _plain_kernel_message

        part = _run(HOST)
        message = preflight_derived_sketch(
            HOST, _spec(source='PadProfile', name='PadProfile'), part=part)
        expected = feature_name_message(names_in_use(part), 'PadProfile')
        assert message == expected
        assert 'Part.derived_sketch' not in (message or '')
        plain = _plain_kernel_message(ValueError(SELF_CYCLE.format(name='OnXZ')))
        assert plain == 'OnXZ cannot copy itself.'
        assert 'Part.derived_sketch' not in plain

    def test_preflight_duplicate_on_current_source(self):
        host = DerivedHost()
        apply_derived_sketch_to_window(host, _spec())
        message = preflight_derived_sketch(
            host._source, _spec(plane='YZ'), part=host._last_part)
        expected = feature_name_message(names_in_use(host._last_part), 'OnXZ')
        assert message == expected
        assert 'Part.derived_sketch' not in (message or '')


class TestValidation:
    def test_offset_abc_and_nan_literals(self):
        part = _run(HOST)
        before = HOST
        for raw in ('abc', 'nan'):
            spec = _spec(offset_text=raw, name='Lifted')
            refused = validate_derived_sketch(spec, part=part, source=HOST)
            assert refused is not None
            assert refused[0] == offset_not_finite_message('mm')
            assert refused[0] == 'Offset must be a number in mm.'
            assert refused[1] == 'offset'
            result = apply_derived_sketch(before, spec, part=part)
            assert isinstance(result, Refusal)
            assert result.message == 'Offset must be a number in mm.'
            assert result.fix == UNCHANGED
            assert result.fix == (
                'The feature was not added. The feature tree is unchanged.')
            assert before == HOST

    def test_offset_inch_sentence_spells_inches(self):
        assert offset_not_finite_message('in') == (
            'Offset must be a number in inches.')
        assert offset_not_finite_message('inch') == (
            'Offset must be a number in inches.')
        part = _run(HOST_INCH)
        refused = validate_derived_sketch(
            _spec(offset_text='abc', length_unit='in', name='Lifted'),
            part=part, source=HOST_INCH)
        assert refused is not None
        assert refused[0] == 'Offset must be a number in inches.'

    def test_decimal_comma_and_fullwidth_digits(self):
        assert offset_decimal_comma_message('2,5') == (
            'Use a point for decimals: 2.5, not 2,5.')
        pointed = offset_decimal_comma_message('２,５')
        assert pointed == 'Use a point for decimals: 2.5, not 2,5.'
        part = _run(HOST)
        refused = validate_derived_sketch(
            _spec(offset_text='2,5', name='Lifted'), part=part, source=HOST)
        assert refused is not None
        assert refused[0] == 'Use a point for decimals: 2.5, not 2,5.'
        result = apply_derived_sketch(
            HOST, _spec(offset_text='2,5', name='Lifted'), part=part)
        assert isinstance(result, Refusal)
        assert result.message == 'Use a point for decimals: 2.5, not 2,5.'
        assert result.fix == UNCHANGED

    def test_compatibility_digits_refuse_before_write(self):
        part = _run(HOST)
        before = HOST
        snapshot = before.encode('utf-8')
        assert normalize_number_text('10²') == '10²'
        assert normalize_number_text('5²') == '5²'
        for raw in ('10²', '5²'):
            spec = _spec(offset_text=raw, name='Lifted')
            refused = validate_derived_sketch(spec, part=part, source=before)
            assert refused is not None
            assert refused[0] == offset_not_finite_message('mm')
            assert refused[0] == 'Offset must be a number in mm.'
            assert refused[1] == 'offset'
            result = apply_derived_sketch(before, spec, part=part)
            assert isinstance(result, Refusal)
            assert result.message == 'Offset must be a number in mm.'
            assert result.fix == UNCHANGED
            assert result.fix == (
                'The feature was not added. The feature tree is unchanged.')
            assert before == HOST
            assert before.encode('utf-8') == snapshot
            assert 'derived_sketch' not in HOST

    def test_fullwidth_and_arabic_indic_fold_to_ascii(self):
        assert normalize_number_text('５') == '5'
        assert normalize_number_text('٥') == '5'
        assert normalize_number_text('١٢') == '12'
        part = _run(HOST)
        for raw, value in (('５', 5.0), ('٥', 5.0), ('١٢', 12.0)):
            spec = _spec(
                offset_text=raw, offset=value, name='Lifted', plane='XY',
            )
            assert validate_derived_sketch(
                spec, part=part, source=HOST) is None
            result = apply_derived_sketch(HOST, spec, part=part)
            assert not isinstance(result, Refusal)
            mag = '5' if value == 5.0 else '12'
            assert f'{mag} * mm' in result.text
            assert raw not in result.text

    def test_need_face_literal(self):
        part = _run(HOST)
        refused = validate_derived_sketch(
            _spec(name='OnTop', target_kind='face', face=''),
            part=part, source=HOST)
        assert refused is not None
        assert refused[0] == 'Pick a planar face.'
        assert refused[0] == NEED_FACE
        result = apply_derived_sketch(
            HOST, _spec(name='OnTop', target_kind='face', face=''), part=part)
        assert isinstance(result, Refusal)
        assert result.message == 'Pick a planar face.'
        assert result.fix == UNCHANGED

    def test_blank_name_uses_feature_name_message(self):
        part = _run(HOST)
        expected = feature_name_message(names_in_use(part), '')
        assert expected == BLANK_NAME
        refused = validate_derived_sketch(
            _spec(name=''), part=part, source=HOST)
        assert refused is not None
        assert refused[0] == BLANK_NAME
        result = apply_derived_sketch(HOST, _spec(name=''), part=part)
        assert isinstance(result, Refusal)
        assert result.message == BLANK_NAME
        assert result.fix == UNCHANGED

    def test_declared_unused_ghost_name_is_refused(self):
        part = _run(HOST_GHOST)
        refused = validate_derived_sketch(
            _spec(name='Ghost'), part=part, source=HOST_GHOST)
        assert refused is not None
        expected = feature_name_message(
            names_in_use(part) + ('Ghost',), 'Ghost')
        assert refused[0] == expected
        result = apply_derived_sketch(
            HOST_GHOST, _spec(name='Ghost'), part=part)
        assert isinstance(result, Refusal)
        assert 'Ghost' in result.message
        assert result.fix == UNCHANGED


class TestUnits:
    def test_inch_cm_meter_and_aliases_plain_exec(self):
        cases = (
            (HOST_INCH, 'in', '* inch', '* mm'),
            (HOST_CM, 'cm', '* cm', '* mm'),
            (HOST_METER, 'm', '* meter', '* mm'),
            (HOST_UNITS_ALIAS, 'in', '* u.inch', '* mm'),
            (HOST_METER_AS_M, 'm', '* m', '* meter'),
        )
        for source, unit, want, forbidden in cases:
            part = _run(source)
            spec = _spec(
                name='Lifted', plane='XY', offset=2.5, offset_text='2.5',
                length_unit=unit,
            )
            edit = apply_derived_sketch(source, spec, part=part)
            assert not isinstance(edit, Refusal), (unit, edit)
            assert want in edit.text, edit.text
            assert forbidden not in edit.text, edit.text
            if unit in ('in', 'inch'):
                assert '* mm' not in edit.text
            _plain_exec(edit.text)

    def test_inch_document_never_emits_star_mm(self):
        part = _run(HOST_INCH)
        spec = _spec(
            name='Lifted', plane='XY', offset=0.2, offset_text='0.2',
            length_unit='in',
        )
        edit = apply_derived_sketch(HOST_INCH, spec, part=part)
        assert not isinstance(edit, Refusal), edit
        assert '* mm' not in edit.text
        assert '* inch' in edit.text
        _plain_exec(edit.text)


class TestRunnerPreflight:
    def test_file_np_math_document_derives(self):
        part = _run(HOST_FILE)
        edit = apply_derived_sketch(HOST_FILE, _spec(), part=part)
        assert not isinstance(edit, Refusal), edit
        assert "part.derived_sketch('PadProfile', on=part.XZ_plane, name='OnXZ')" in (
            edit.text)

    def test_next_derived_name_matches_kernel(self):
        part = _run(HOST)
        assert next_derived_name(part) == 'DerivedSketch1'
        part.derived_sketch('PadProfile', on=part.XZ_plane)
        assert next_derived_name(part) == 'DerivedSketch2'


class TestApply:
    def test_apply_inserts_after_last_part_line(self):
        host = DerivedHost()
        original = host._source
        edit = apply_derived_sketch_to_window(host, _spec())
        assert not isinstance(edit, Refusal), edit
        assert "part.derived_sketch('PadProfile', on=part.XZ_plane, name='OnXZ')" in (
            host._source)
        assert host._source.startswith(original.rstrip('\n'))
        assert host.rebuilds == 1
        assert [feature.name for feature in host._last_part.features][-1] == 'OnXZ'

    def test_omit_name_lets_kernel_name_it(self):
        host = DerivedHost()
        edit = apply_derived_sketch_to_window(
            host, _spec(name='DerivedPadProfile', name_explicit=False))
        assert not isinstance(edit, Refusal), edit
        assert "part.derived_sketch('PadProfile', on=part.XZ_plane)" in host._source
        assert "name='DerivedPadProfile'" not in host._source
        names = [feature.name for feature in host._last_part.features]
        assert any(name.startswith('DerivedSketch') for name in names)

    def test_taken_name_does_not_write(self):
        host = DerivedHost()
        apply_derived_sketch_to_window(host, _spec())
        after_first = host._source
        expected = feature_name_message(names_in_use(host._last_part), 'OnXZ')
        refused = apply_derived_sketch_to_window(host, _spec(plane='YZ'))
        assert isinstance(refused, Refusal)
        assert refused.message == expected
        assert refused.fix == UNCHANGED
        assert host._source == after_first

    def test_live_link_follows_source_and_undo_restores(self):
        host = DerivedHost()
        original = host._source
        edit = apply_derived_sketch_to_window(host, _spec())
        assert not isinstance(edit, Refusal), edit
        host._source = host._source.replace('side = 10.0 * mm', 'side = 20.0 * mm')
        host._run_now_after_edit()
        source_pts = _poly_si(host._last_part, 'PadProfile')
        derived_pts = _poly_si(host._last_part, 'OnXZ')
        assert len(source_pts) == len(derived_pts)
        for left, right in zip(source_pts, derived_pts):
            assert left[0] == pytest.approx(right[0], abs=1e-9)
            assert left[1] == pytest.approx(right[1], abs=1e-9)
        assert source_pts[1][0] == pytest.approx(0.02, abs=1e-9)
        taken = host.undo()
        assert taken is not None
        assert host._source == original

    def test_default_name_and_link_copy(self):
        assert default_derived_name('PadProfile') == 'DerivedPadProfile'
        badge = link_badge_text('PadProfile')
        assert badge == (
            'Live-linked to PadProfile. Every rebuild re-copies it; '
            'edit PadProfile to change this sketch. Deleting PadProfile is '
            'refused while this sketch uses it.'
        )
        assert frame_summary_text(
            'PadProfile', 'XY_plane', 'XZ_plane',
        ) == 'PadProfile on XY_plane → XZ_plane'

    def test_apply_sets_dirty(self):
        host = DerivedHost()
        host._dirty = False
        orig = host._replace_feature_source

        def wrapped(after, *, label):
            ok = orig(after, label=label)
            host._dirty = False
            return ok

        host._replace_feature_source = wrapped
        edit = apply_derived_sketch_to_window(host, _spec())
        assert not isinstance(edit, Refusal), edit
        assert host._dirty is True

    def test_rebuild_raise_rolls_back_and_restores_dirty(self):
        host = DerivedHost()
        prior = host._source
        host._dirty = False

        def boom():
            host.rebuilds += 1
            raise RuntimeError('rebuild exploded')

        host._run_now_after_edit = boom
        refused = apply_derived_sketch_to_window(host, _spec())
        assert isinstance(refused, Refusal)
        assert refused.message == UNCHANGED
        assert refused.message == (
            'The feature was not added. The feature tree is unchanged.')
        assert refused.fix == 'rebuild exploded'
        assert host._source == prior
        assert host._dirty is False
        assert host.stack.can_redo is False
        assert 'Part.derived_sketch' not in refused.message

    def test_realish_failed_rebuild_rolls_back(self):
        host = RealishHost()
        prior = host._source
        host._dirty = False

        def failed_rebuild():
            host.rebuilds += 1
            host._mate_result = SimpleNamespace(
                success=False, errors=['Pad.missing is not on this part.'],
                part=None, assembly=None, ok=False,
            )
            return None

        host._run_now_after_edit = failed_rebuild
        refused = apply_derived_sketch_to_window(host, _spec())
        assert isinstance(refused, Refusal)
        assert host._source == prior
        assert host._dirty is False
        assert host.stack.can_redo is False
        assert refused.message == UNCHANGED
        assert refused.message == (
            'The feature was not added. The feature tree is unchanged.')
        assert refused.fix == 'Pad.missing is not on this part.'
        assert 'Part.derived_sketch' not in refused.message

    def test_planar_filter_omits_non_plane(self, monkeypatch):
        from kenforma.ui.product_derived_sketch import list_planar_faces

        part = _run(HOST)
        names = list(list_named_faces(part))
        assert names

        class FakeFrame:
            def __init__(self, plane: bool):
                self.is_plane = plane

        def fake_frame(_part, ident):
            return FakeFrame(ident != names[0])

        monkeypatch.setattr(
            'kenforma.geometry.face_frame.named_face_frame', fake_frame)
        planar = list_planar_faces(part)
        assert names[0] not in planar
        assert set(planar) <= set(names)


def test_palette_opens_dialog(qapp, monkeypatch):
    from PyQt6.QtWidgets import QDialog

    from kenforma.ui.command_palette import bind_catalog

    host = DerivedHost()
    opened = []

    def fake_exec(self):
        opened.append(self)
        return QDialog.DialogCode.Rejected

    monkeypatch.setattr(QDialog, 'exec', fake_exec)
    sys.modules.pop(DIALOG, None)
    bound = bind_catalog(host, context='part')
    drawing = bind_catalog(host, context='drawing')
    assert all(row.spec.key != KEY_DERIVED_SKETCH for row in drawing)
    row = next(item for item in bound if item.spec.key == KEY_DERIVED_SKETCH)
    assert row.spec.title == TITLE_DERIVED_SKETCH
    assert row.spec.title == 'Derived Sketch…'
    assert DIALOG not in sys.modules
    row.trigger()
    assert len(opened) == 1
    _teardown(opened[0])


def test_dialog_literals_and_refusals(qapp):
    from kenforma.ui.product_derived_sketch_dialog import DerivedSketchDialog

    host = DerivedHost()
    dlg = DerivedSketchDialog(window=host)
    assert dlg.source_name() == 'PadProfile'
    assert dlg._name.text() == ''
    assert dlg._name.placeholderText() == 'DerivedSketch1'
    assert dlg._name.placeholderText() == next_derived_name(host._last_part)
    assert dlg._plane.currentData() == 'XZ'
    assert [dlg._plane.itemData(i) for i in range(dlg._plane.count())] == [
        'XY', 'YZ', 'XZ']
    assert dlg._badge.objectName() == 'derivedLinkBadge'
    assert dlg._badge.text() == link_badge_text('PadProfile')
    assert dlg._summary.objectName() == 'derivedFrameSummary'
    assert PREVIEW_TIP in dlg._preview_note.toolTip()
    assert PREVIEW_TIP == (
        'Preview after OK: the copy appears in the viewport when the part rebuilds.')
    dlg._offset.setText('abc')
    qapp.processEvents()
    assert dlg._ok.isEnabled() is False
    assert dlg.last_error == 'Offset must be a number in mm.'
    assert dlg.commit() is False
    assert dlg.last_error == 'Offset must be a number in mm.'
    assert dlg.focusWidget() is dlg._offset
    assert host._source == HOST
    dlg._offset.setText('2,5')
    qapp.processEvents()
    assert dlg._ok.isEnabled() is False
    assert dlg.last_error == 'Use a point for decimals: 2.5, not 2,5.'
    dlg._offset.setText('0')
    dlg._name.setText('')
    qapp.processEvents()
    assert dlg._ok.isEnabled() is True
    assert dlg.collect().name_explicit is False
    assert host._source == HOST
    _teardown(dlg)


def test_dialog_default_xz_omits_name(qapp):
    from kenforma.ui.product_derived_sketch_dialog import DerivedSketchDialog

    host = DerivedHost()
    dlg = DerivedSketchDialog(window=host)
    assert dlg._plane.currentData() == 'XZ'
    assert dlg._auto_name is True
    assert dlg._name.text() == ''
    assert dlg._name.placeholderText() == 'DerivedSketch1'
    assert dlg.commit() is True
    assert "part.derived_sketch('PadProfile', on=part.XZ_plane)" in host._source
    assert "name='DerivedPadProfile'" not in host._source
    assert "name='DerivedSketch1'" not in host._source
    names = [feature.name for feature in host._last_part.features]
    assert 'DerivedSketch1' in names
    _teardown(dlg)


def test_dialog_ok_writes_and_esc_does_not(qapp):
    from PyQt6.QtCore import Qt
    from PyQt6.QtTest import QTest

    from kenforma.ui.product_derived_sketch_dialog import DerivedSketchDialog

    host = DerivedHost()
    dlg = DerivedSketchDialog(window=host)
    dlg._plane.setCurrentIndex(dlg._plane.findData('XZ'))
    dlg._name.setText('OnXZ')
    dlg._auto_name = False
    assert dlg.commit() is True
    assert "name='OnXZ'" in host._source
    _teardown(dlg)

    host = DerivedHost()
    dlg = DerivedSketchDialog(window=host)
    dlg.show()
    qapp.processEvents()
    QTest.keyClick(dlg, Qt.Key.Key_Escape)
    qapp.processEvents()
    assert dlg.committed is False
    assert host._source == HOST
    assert host.writes == []
    _teardown(dlg)


def test_dialog_stale_rename_refuses_on_ok(qapp):
    from kenforma.ui.product_derived_sketch_dialog import DerivedSketchDialog

    host = RealishHost()
    host._source = HOST.replace("name='PadProfile'", "name='Profile2'")
    dlg = DerivedSketchDialog(window=host)
    dlg.show()
    qapp.processEvents()
    assert dlg.commit() is False
    assert dlg.last_error == (
        'The feature was not added. The feature tree is unchanged. '
        'PadProfile is not in this part.')
    assert dlg.last_error.count(
        'The feature was not added. The feature tree is unchanged.') == 1
    assert 'Part.derived_sketch' not in dlg.last_error
    assert 'derived_sketch' not in host._source
    _teardown(dlg)


def test_keystroke_does_not_preflight(qapp, monkeypatch):
    from kenforma.ui.product_derived_sketch_dialog import DerivedSketchDialog
    import kenforma.ui.product_derived_sketch as adapter

    calls = []
    original = adapter._run_proposed_source

    def spy(text, *, file_path=None):
        calls.append(1)
        return original(text, file_path=file_path)

    monkeypatch.setattr(adapter, '_run_proposed_source', spy)
    host = DerivedHost()
    dlg = DerivedSketchDialog(window=host)
    dlg.show()
    qapp.processEvents()
    assert calls == []
    dlg._offset.setText('1')
    qapp.processEvents()
    dlg._offset.setText('12')
    qapp.processEvents()
    dlg._name.setText('OnXZ')
    dlg._auto_name = False
    qapp.processEvents()
    assert calls == []
    assert dlg.commit() is True
    assert len(calls) == 1
    _teardown(dlg)


def test_file_changed_commit_guard(qapp):
    from kenforma.ui.product_derived_sketch_dialog import DerivedSketchDialog

    host = DerivedHost()
    dlg = DerivedSketchDialog(window=host)
    host._source = HOST + '\n# touched\n'
    assert dlg.commit() is False
    assert dlg.last_error == (
        'The file changed while Derived Sketch… was open.')
    assert dlg.last_error == FILE_CHANGED
    assert host.writes == []
    assert 'derived_sketch' not in host._source.replace('# touched', '')
    _teardown(dlg)


def test_need_face_live_and_literal(qapp):
    from kenforma.ui.product_derived_sketch_dialog import DerivedSketchDialog

    host = DerivedHost()
    dlg = DerivedSketchDialog(window=host)
    dlg._face_radio.setChecked(True)
    dlg._face.clear()
    qapp.processEvents()
    assert dlg._ok.isEnabled() is False
    assert dlg.last_error == 'Pick a planar face.'
    assert dlg.last_error == NEED_FACE
    assert dlg.commit() is False
    assert host._source == HOST
    _teardown(dlg)


def test_dialog_compatibility_digits_refuse_and_write_nothing(qapp):
    from kenforma.ui.product_derived_sketch_dialog import DerivedSketchDialog

    host = DerivedHost()
    dlg = DerivedSketchDialog(window=host)
    dlg.show()
    qapp.processEvents()
    for raw in ('10²', '5²'):
        dlg._offset.setText(raw)
        qapp.processEvents()
        assert dlg._ok.isEnabled() is False
        assert dlg.last_error == 'Offset must be a number in mm.'
        assert dlg.commit() is False
        assert dlg.committed is False
        assert host._source == HOST
        assert host.writes == []
        assert 'derived_sketch' not in host._source
    _teardown(dlg)


def test_dialog_rebuild_failure_is_not_success(qapp):
    from kenforma.ui.product_derived_sketch_dialog import DerivedSketchDialog

    host = DerivedHost()
    prior = host._source
    host._dirty = False

    def boom():
        host.rebuilds += 1
        raise RuntimeError('rebuild exploded')

    host._run_now_after_edit = boom
    dlg = DerivedSketchDialog(window=host)
    dlg._name.setText('OnXZ')
    dlg._auto_name = False
    assert dlg.commit() is False
    assert dlg.committed is False
    assert dlg.last_error == (
        'The feature was not added. The feature tree is unchanged. '
        'rebuild exploded')
    assert dlg._note.text() == dlg.last_error
    assert host._source == prior
    assert host._dirty is False
    assert host.stack.can_redo is False
    _teardown(dlg)


def test_dialog_live_ink_not_construct_red(qapp):
    from PyQt6.QtGui import QPalette
    from PyQt6.QtWidgets import QApplication

    from kenforma.ui.product_derived_sketch_dialog import (
        DerivedSketchDialog, _refusal_color,
    )
    from kenforma.ui.theme import (
        PALETTE_A_NAME, contrast_ratio, current_theme, set_current_theme,
    )

    previous = current_theme()
    previous_sheet = qapp.styleSheet()
    previous_palette = QPalette(qapp.palette())
    dlg = None
    try:
        set_current_theme(PALETTE_A_NAME, settings=None)
        host = DerivedHost()
        dlg = DerivedSketchDialog(window=host)
        dlg.show()
        qapp.processEvents()
        dlg._offset.setText('abc')
        qapp.processEvents()
        assert dlg._ok.isEnabled() is False
        scored = _refusal_color(dlg).name()
        bg = dlg.palette().color(QPalette.ColorRole.Window).name()
        assert contrast_ratio(scored, bg) >= 3.0
        sheet = dlg._note.styleSheet()
        assert scored.lower() in sheet.lower()
        assert 'font-weight: 600' in sheet
        dlg.hide()
        dlg.show()
        qapp.processEvents()
        assert 'font-weight: 600' in dlg._note.styleSheet()
        assert dlg._refusal_hex.lower() in dlg._note.styleSheet().lower()
    finally:
        set_current_theme(previous, settings=None)
        qapp.setStyleSheet(previous_sheet)
        qapp.setPalette(previous_palette)
        _teardown(dlg)
        QApplication.processEvents()


def test_dialog_14pt_target_not_clipped(qapp):
    from kenforma.ui.product_derived_sketch_dialog import DerivedSketchDialog

    host = DerivedHost()
    dlg = DerivedSketchDialog(window=host)
    dlg.setStyleSheet(dlg.styleSheet() + '\nQWidget { font-size: 14pt; }')
    dlg.show()
    qapp.processEvents()
    dlg._fit_layout()
    qapp.processEvents()
    hint = dlg.sizeHint()
    assert dlg.height() >= hint.height() - 1
    for widget in (
        dlg._plane_radio, dlg._offset_label, dlg._face_radio,
        dlg._target_box, dlg._badge,
    ):
        width = max(widget.width(), 1)
        hfw = widget.heightForWidth(width) if widget.hasHeightForWidth() else 0
        needed = max(hfw, widget.sizeHint().height())
        shortfall = needed - widget.height()
        assert shortfall <= 0
        assert widget.height() >= needed
        assert widget.height() >= 16
        if hfw > 0:
            assert widget.minimumHeight() >= hfw
        floor = max(hfw, widget.sizeHint().height())
        if floor > 0:
            assert widget.minimumHeight() >= floor
            assert widget.minimumHeight() != floor - 8
    badge = dlg._badge
    badge_hfw = badge.heightForWidth(max(badge.width(), 1))
    assert badge_hfw > 8
    assert badge.height() >= badge_hfw
    assert badge.minimumHeight() >= badge_hfw
    assert badge.minimumHeight() != badge_hfw - 8
    _teardown(dlg)


@pytest.mark.xdist_group('real_display_focus')
def test_tab_order_and_shift_tab(qapp):
    from PyQt6.QtCore import Qt
    from PyQt6.QtTest import QTest

    from kenforma.ui.product_derived_sketch_dialog import DerivedSketchDialog

    host = DerivedHost()
    dlg = DerivedSketchDialog(window=host)
    dlg.show()
    qapp.processEvents()
    dlg._source.setFocus()
    qapp.processEvents()
    forward = ['derivedSourceCombo']
    for _ in range(8):
        QTest.keyClick(dlg, Qt.Key.Key_Tab)
        qapp.processEvents()
        widget = dlg.focusWidget()
        if widget is None:
            break
        name = widget.objectName()
        if name and (not forward or forward[-1] != name):
            forward.append(name)
        if name == 'derivedCancel':
            break
    assert forward[0] == 'derivedSourceCombo'
    assert 'derivedPlaneRadio' in forward
    assert 'derivedPlaneCombo' in forward
    assert 'derivedOffsetEdit' in forward
    assert 'derivedNameEdit' in forward
    assert 'derivedOk' in forward
    assert 'derivedCancel' in forward
    assert forward.index('derivedSourceCombo') < forward.index('derivedPlaneRadio')
    assert forward.index('derivedPlaneRadio') < forward.index('derivedPlaneCombo')
    assert forward.index('derivedPlaneCombo') < forward.index('derivedOffsetEdit')
    assert forward.index('derivedOffsetEdit') < forward.index('derivedNameEdit')
    assert forward.index('derivedNameEdit') < forward.index('derivedOk')
    assert forward.index('derivedOk') < forward.index('derivedCancel')
    QTest.keyClick(dlg, Qt.Key.Key_Tab, Qt.KeyboardModifier.ShiftModifier)
    qapp.processEvents()
    assert dlg.focusWidget().objectName() == 'derivedOk'
    _teardown(dlg)


def _shot(widget, name: str) -> str:
    from PyQt6.QtWidgets import QApplication

    widget.show()
    widget.raise_()
    QApplication.processEvents()
    path = f'{SHOT_PREFIX}-{name}.png'
    grabbed = widget.grab()
    assert not grabbed.isNull(), name
    assert grabbed.save(path), path
    assert os.path.isfile(path) and os.path.getsize(path) > 0
    return path


@pytest.mark.xdist_group('app_chrome')
def test_offscreen_screenshots_plane_face_refusal(qapp):
    from PyQt6.QtCore import QEvent
    from PyQt6.QtGui import QPalette
    from PyQt6.QtWidgets import QApplication

    from kenforma.ui.product_derived_sketch_dialog import DerivedSketchDialog
    from kenforma.ui.theme import (
        PALETTE_A_NAME, PALETTE_B_NAME, current_theme, set_current_theme,
    )

    app = qapp
    previous_sheet = app.styleSheet()
    previous_palette = QPalette(app.palette())
    previous_theme = current_theme()
    dialogs = []
    shots = []
    try:
        app.setPalette(app.style().standardPalette())
        app.processEvents()
        host = DerivedHost()
        for theme in (PALETTE_A_NAME, PALETTE_B_NAME):
            set_current_theme(theme, settings=None)
            dlg = DerivedSketchDialog(window=host)
            dialogs.append(dlg)
            dlg._plane.setCurrentIndex(dlg._plane.findData('XZ'))
            dlg._name.setText('OnXZ')
            dlg._auto_name = False
            dlg.show()
            qapp.processEvents()
            shots.append(_shot(dlg, f'plane-{theme}'))
            dlg._face_radio.setChecked(True)
            top = dlg._face.findData('Pad.top')
            if top >= 0:
                dlg._face.setCurrentIndex(top)
            dlg._name.setText('OnTop')
            dlg._auto_name = False
            qapp.processEvents()
            shots.append(_shot(dlg, f'face-{theme}'))
            dlg._plane_radio.setChecked(True)
            dlg._offset.setText('abc')
            qapp.processEvents()
            assert dlg._ok.isEnabled() is False
            assert dlg.commit() is False
            qapp.processEvents()
            shots.append(_shot(dlg, f'refusal-{theme}'))
        set_current_theme(previous_theme, settings=None)
        app.setStyleSheet(previous_sheet)
        app.setPalette(previous_palette)
        assert app.styleSheet() == previous_sheet
        assert app.palette() == previous_palette
        assert current_theme() is previous_theme
    finally:
        for dlg in dialogs:
            _teardown(dlg)
        assert app.styleSheet() == previous_sheet
        assert app.palette() == previous_palette
        assert current_theme() is previous_theme
        set_current_theme(previous_theme, settings=None)
        app.setStyleSheet(previous_sheet)
        app.setPalette(previous_palette)
        QApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete.value)
        app.processEvents()
    assert len(shots) == 6
