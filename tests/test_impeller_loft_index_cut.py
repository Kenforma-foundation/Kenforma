"""Source and geometry pins for #3275 (10-station impeller loft).

The OCC behaviour pin is ``test_impeller_loft_index_cut_occ.py``.
These tests run in the plain tier and do not need OpenCASCADE.
"""

from __future__ import annotations

import inspect
from pathlib import Path
from types import SimpleNamespace

import pytest

from kenforma.export.step import (
    FeatureBuildError,
    FeatureEvaluator,
    _BOOLEAN_FUZZY_TOLERANCE_MM,
    _HEAL_MAX_TOLERANCE_MM,
)
from kenforma.geometry.format_spec import step_export_source
from kenforma.part import Material, Part
from kenforma.units import UnitSystem
from tests.impeller_ten_station import (
    COMPRESSOR,
    N_VERTS,
    compressor_stations,
    compressor_strip,
    ten_station_impeller_part,
)
from tests.test_bladerow_perf import _pre_change_second_build

REPO_ROOT = Path(__file__).resolve().parent.parent
PATTERN_PY = REPO_ROOT / 'kenforma' / 'export' / '_pattern_boolean.py'
OCC_PIN = REPO_ROOT / 'tests' / 'test_impeller_loft_index_cut_occ.py'


def _evaluator():
    part = Part(
        name='pin',
        units=UnitSystem('mm', 'degree'),
        material=Material.aluminum(),
    )
    return FeatureEvaluator(part)


def test_ten_station_table_matches_cc6009fe():
    """The pin rebuilds the failing 10-station tree, not the 5-station fuse."""
    assert COMPRESSOR['stations_mm'] == (
        0.5, 1.25, 2.0, 3.0, 4.5, 5.5, 6.5, 8.0, 9.3, 10.3)
    assert COMPRESSOR['stations_mm'][-1] > COMPRESSOR['hub_mm']['exit_z']
    assert COMPRESSOR['continuity'] == 'C1'
    assert COMPRESSOR['max_edge_slope'] == 3.0
    assert COMPRESSOR['bury_mm'] == 0.4
    assert len(compressor_stations()) == 10
    strip = compressor_strip(10.3)
    assert len(strip) == N_VERTS


def test_ten_station_part_registers_loft_and_index_cut():
    part = ten_station_impeller_part()
    assert part.get_feature('Blade').kind == 'loft'
    assert part.get_feature('Blade').params.get('continuity') == 'C1'
    assert len(part.get_feature('Blade').params.get('sketches') or []) == 10
    assert part.get_feature('Index').kind == 'cut_extrude'
    assert part.get_feature('Blades').kind == 'pattern_circular'


def test_native_boolean_heals_and_retries_fuzzy_once():
    """#3275: native fuse/cut share the imported 1e-6 mm fuzzy site."""
    source = step_export_source()
    pattern = PATTERN_PY.read_text(encoding='utf-8')
    assert 'def _heal_brep_solid(' in source
    assert 'def _copy_brep_solid(' in source
    assert 'def _native_boolean(' in source
    assert 'def _finish_unguided_loft(' in source
    assert 'def _thru_sections_solid(' in source
    assert source.count('op.SetFuzzyValue') == 0
    assert pattern.count('op.SetFuzzyValue') == 1
    assert 'op.SetFuzzyValue(float(fuzzy))' in pattern
    assert '_BOOLEAN_FUZZY_TOLERANCE_MM' in source
    assert 'volume-inconsistent' in source
    assert "recovery=fuzzy" in source
    assert "recovery=heal-only" in source
    assert "recovery=C0" in source
    assert "params.get('continuity') != 'C1'" in source
    assert "c0['continuity'] = 'C0'" in source
    assert 'return self._native_boolean(\'cut\'' in source
    assert 'return self._native_boolean(\'fuse\'' in source
    assert '_loft_built_continuity' in source
    assert 'SetNonDestructive' in source
    assert '_cut_tool_is_missing' in source


def test_heal_brep_solid_copies_and_caps_tolerance():
    """Fold-1: heal a copy; ShapeFix max tolerance is 1e-4 mm."""
    assert _HEAL_MAX_TOLERANCE_MM == 1e-4
    source = inspect.getsource(FeatureEvaluator._heal_brep_solid)
    assert '_copy_brep_solid' in source
    assert 'SetMaxTolerance(_HEAL_MAX_TOLERANCE_MM)' in source
    assert 'except RuntimeError' in source
    copy_src = inspect.getsource(FeatureEvaluator._copy_brep_solid)
    assert 'BRepBuilderAPI_Copy' in copy_src


def test_occ_pin_is_occ_marked_and_builds_the_index_cut():
    text = OCC_PIN.read_text(encoding='utf-8')
    assert 'pytest.mark.occ' in text
    assert 'ten_station_impeller_part' in text
    assert 'Index' in text
    assert 'BRepCheck' in text
    assert '#3275' in text
    assert 'recovery=' in text
    assert 'degenerate' in text
    assert 'impeller_build' in text
    assert 'before_index' in text


def test_native_boolean_does_not_fuzzy_retry_a_dropped_fuse():
    """#2812 must still refuse; fuzzy is not a second chance on fuse."""
    ev = _evaluator()
    calls = []

    def fake_op(kind, a, b, fuzzy=None, warnings=None, parallel=False,
                 report_out=None, use_obb=False):
        calls.append(fuzzy)
        return object()

    ev._boolean_op = fake_op
    ev._shape_is_valid = lambda shape: True
    ev._heal_brep_solid = lambda shape: shape

    def refuse(*_args, **_kwargs):
        raise FeatureBuildError(
            "boolean fuse silently dropped an operand "
            "(8.000 mm3 not in the result 1000.000 mm3)."
        )

    ev._validate_boolean_result = refuse
    with pytest.raises(FeatureBuildError, match='silently dropped'):
        ev._native_boolean('fuse', object(), object())
    assert calls == [None]


def test_native_boolean_retries_fuzzy_on_a_volume_inconsistent_cut():
    """The index-hole failure is a cut. One 1e-6 mm retry, then keep."""
    ev = _evaluator()
    calls = []
    kept = object()

    def fake_op(kind, a, b, fuzzy=None, warnings=None, parallel=False,
                 report_out=None, use_obb=False):
        calls.append(fuzzy)
        return object() if fuzzy is None else kept

    ev._boolean_op = fake_op
    ev._shape_is_valid = lambda shape: True
    ev._heal_brep_solid = lambda shape: shape
    ev._solid_volume = lambda shape: 80.0 if shape is kept else 90.0

    def validate(op_name, result, *operands, inclusion=True, valid=None):
        if result is not kept:
            raise FeatureBuildError(
                'boolean cut volume 100.000 mm3 is larger than the '
                'base 90.000 mm3. The operation is volume-inconsistent.'
            )

    ev._validate_boolean_result = validate
    assert ev._native_boolean('cut', object(), object()) is kept
    assert calls == [None, _BOOLEAN_FUZZY_TOLERANCE_MM]
    assert any('recovery=fuzzy' in w for w in ev.warnings)


def test_native_boolean_exact_path_does_not_heal_or_warn():
    """N5: a valid exact boolean is fuzzy=None, no heal, no warning."""
    ev = _evaluator()
    calls = []
    heals = []
    kept = object()

    def fake_op(kind, a, b, fuzzy=None, warnings=None, parallel=False,
                 report_out=None, use_obb=False):
        calls.append(fuzzy)
        return kept

    ev._boolean_op = fake_op
    ev._shape_is_valid = lambda shape: True
    ev._heal_brep_solid = lambda shape: heals.append(shape) or shape
    ev._validate_boolean_result = lambda *args, **kwargs: None
    assert ev._native_boolean('fuse', object(), object()) is kept
    assert calls == [None]
    assert heals == []
    assert ev.warnings == []


def test_native_boolean_sets_used_fuzzy_before_the_attempt():
    """N2: a raised first fuzzy attempt must not try fuzzy again."""
    ev = _evaluator()
    calls = []
    exact = object()

    def fake_op(kind, a, b, fuzzy=None, warnings=None, parallel=False,
                 report_out=None, use_obb=False):
        calls.append(fuzzy)
        if fuzzy is None:
            return exact
        raise RuntimeError('fuzzy raised')

    ev._boolean_op = fake_op
    ev._shape_is_valid = lambda shape: False
    ev._heal_brep_solid = lambda shape: shape

    def validate(*_args, **_kwargs):
        raise FeatureBuildError(
            'boolean cut volume 100.000 mm3 is larger than the '
            'base 90.000 mm3. The operation is volume-inconsistent.'
        )

    ev._validate_boolean_result = validate
    with pytest.raises(FeatureBuildError, match='volume-inconsistent'):
        ev._native_boolean('cut', object(), object())
    assert calls == [None, _BOOLEAN_FUZZY_TOLERANCE_MM]


def test_native_boolean_heal_only_names_recovery():
    """A7: heal-only success names recovery=heal-only."""
    ev = _evaluator()
    exact = object()
    healed = object()
    calls = []

    def fake_op(kind, a, b, fuzzy=None, warnings=None, parallel=False,
                 report_out=None, use_obb=False):
        calls.append(fuzzy)
        return exact

    ev._boolean_op = fake_op
    ev._shape_is_valid = lambda shape: shape is healed
    ev._heal_brep_solid = lambda shape: healed
    ev._validate_boolean_result = lambda *args, **kwargs: None
    ev._solid_volume = lambda shape: 10.0
    assert ev._native_boolean('fuse', object(), object()) is healed
    assert calls == [None]
    assert any('recovery=heal-only' in w for w in ev.warnings)
    assert not any('recovery=fuzzy' in w for w in ev.warnings)


def test_native_boolean_heal_then_fuzzy_names_recovery_fuzzy():
    ev = _evaluator()
    exact = object()
    kept = object()
    heals = []
    calls = []

    def fake_op(kind, a, b, fuzzy=None, warnings=None, parallel=False,
                 report_out=None, use_obb=False):
        calls.append(fuzzy)
        return exact if fuzzy is None else kept

    ev._boolean_op = fake_op
    ev._shape_is_valid = lambda shape: shape is kept
    ev._heal_brep_solid = lambda shape: heals.append(shape) or shape
    ev._validate_boolean_result = lambda *args, **kwargs: None
    ev._solid_volume = lambda shape: 80.0 if shape is kept else 90.0
    assert ev._native_boolean('cut', object(), object()) is kept
    assert calls == [None, _BOOLEAN_FUZZY_TOLERANCE_MM]
    assert heals == [exact]
    assert any('recovery=fuzzy' in w for w in ev.warnings)


def test_recovered_cut_that_removes_no_volume_is_refused():
    """Brief: a recovered cut that misses the body is a refuse."""
    ev = _evaluator()
    kept = object()

    ev._boolean_op = lambda *args, **kwargs: kept
    ev._shape_is_valid = lambda shape: False
    ev._heal_brep_solid = lambda shape: shape
    ev._validate_boolean_result = lambda *args, **kwargs: None
    ev._solid_volume = lambda shape: 100.0
    with pytest.raises(FeatureBuildError, match='removed no material after retry'):
        ev._native_boolean('cut', object(), object())


def test_finish_unguided_loft_green_path_does_not_heal():
    ev = _evaluator()
    good = object()
    heals = []
    ev._shape_is_valid = lambda shape: True
    ev._heal_brep_solid = lambda shape: heals.append(shape) or shape
    node = SimpleNamespace(name='Blade', params={'continuity': 'C1'})
    out = ev._finish_unguided_loft(
        node, good, [], False, {'continuity': 'C1'}, False)
    assert out is good
    assert heals == []
    assert ev.warnings == []


def test_finish_unguided_loft_names_recovery_heal_only():
    ev = _evaluator()
    healed = object()
    ev._shape_is_valid = lambda shape: shape is healed
    ev._heal_brep_solid = lambda shape: healed
    node = SimpleNamespace(name='Blade', params={'continuity': 'C1'})
    out = ev._finish_unguided_loft(
        node, object(), [], False, {'continuity': 'C1'}, False)
    assert out is healed
    assert any('recovery=heal-only' in w for w in ev.warnings)


def test_finish_unguided_loft_names_recovery_c0():
    """QA2 NEW1: params stay C1; the evaluator records the C0 build."""
    ev = _evaluator()
    c0 = object()
    ev._shape_is_valid = lambda shape: shape is c0
    ev._heal_brep_solid = lambda shape: shape
    ev._thru_sections_solid = lambda *args, **kwargs: c0
    node = SimpleNamespace(name='Blade', params={'continuity': 'C1'})
    params = {'continuity': 'C1'}
    out = ev._finish_unguided_loft(node, object(), [], False, params, False)
    assert out is c0
    assert params['continuity'] == 'C1'
    assert node.params['continuity'] == 'C1'
    assert ev._loft_built_continuity['Blade'] == 'C0'
    assert any('recovery=C0' in w for w in ev.warnings)
    ev._warnings.clear()
    out2 = ev._finish_unguided_loft(node, object(), [], False, params, False)
    assert out2 is c0
    assert params['continuity'] == 'C1'
    assert node.params['continuity'] == 'C1'
    assert any('recovery=C0' in w for w in ev.warnings)


def test_compressor_row_identity_xfail_is_still_invalid_fuse():
    """N8: #2858 stays a strict xfail for the invalid fuse, not a heal pass.

    ``_validate_boolean_result`` still refuses a BRepCheck-invalid
    result after heal / fuzzy. Dropped-operand refusals are not
    retried. The compressor proxy loft is not C1, so the C0
    fallback does not rewrite it. ShapeFix is copy-only and
    capped at 1e-4 mm.
    """
    blade = (REPO_ROOT / 'tests' / 'test_bladerow_perf.py').read_text(
        encoding='utf-8')
    assert (
        '@pytest.mark.xfail(strict=True, '
        'reason="invalid compressor blade fuse, #2858")'
    ) in blade
    validate = inspect.getsource(FeatureEvaluator._validate_boolean_result)
    assert 'invalid solid' in validate
    native = inspect.getsource(FeatureEvaluator._native_boolean)
    assert "op_name != 'cut'" in native
    assert "'volume-inconsistent' not in str(exc)" in native
    fuse_parallel = inspect.getsource(FeatureEvaluator._fuse_parallel)
    assert '_native_boolean' in fuse_parallel
    assert '_validate_boolean_result' not in fuse_parallel
    native = inspect.getsource(FeatureEvaluator._native_boolean)
    assert '_validate_boolean_result' in native
    harness = inspect.getsource(_pre_change_second_build)
    assert '_replay_first_build' in harness
    assert 'len(args) >= 2' in harness
