"""
tests/test_thread_feature.py
===========================
Part.thread registers a modelled thread, refuses bad inputs without
moving state (including auto-names), and survives undo / pickle /
save-load. B-rep volume is ``tests/test_thread_feature_occ.py``.
"""

from __future__ import annotations

import math
import pickle
import textwrap

import pytest

from kenforma.geometry._propagation import UNBUILT_FEATURE_KINDS
from kenforma.part import Material, Part, _PUBLIC_PART_METHODS
from kenforma.part.feature_names import next_auto_name
from kenforma.part.thread import (
    BAD_METHOD,
    DIAMETER_MISMATCH,
    DIAMETER_TOL_SI,
    NEGATIVE_OFFSET,
    NONFINITE_OFFSET,
    NONPOSITIVE_LENGTH,
    NOT_AN_EDGE,
    NOT_CIRCULAR,
    SPAN_EXCEEDED,
    TAP_ON_EXTERNAL,
    THREAD_VIEWPORT_UNAVAILABLE,
    expected_host_diameters,
    iso_68_1_minor_si,
    thread_params_from_dump,
)
from kenforma.units import UnitSystem, degree, execute_kenforma_source, mm


def _iso_minor_radius_mm(major_mm=6.0, pitch_mm=1.0):
    return iso_68_1_minor_si(major_mm * 1e-3, pitch_mm * 1e-3) * 500.0


def _shaft(*, radius_mm=None, depth_mm=20.0):
    if radius_mm is None:
        radius_mm = _iso_minor_radius_mm()
    part = Part(
        name='shaft',
        units=UnitSystem(length=mm, angle=degree),
        material=Material.aluminum(),
    )

    @part.sketch(part.XY_plane, name='outline')
    def outline(sk):
        c = sk.point(0 * mm, 0 * mm)
        sk.circle(c, radius=radius_mm * mm)
        return sk

    part.extrude(outline, depth=depth_mm * mm, name='Boss')
    return part


def _box():
    part = Part(
        name='block',
        units=UnitSystem(length=mm, angle=degree),
        material=Material.aluminum(),
    )

    @part.sketch(part.XY_plane, name='outline')
    def outline(sk):
        sk.polyline([
            (0 * mm, 0 * mm), (20 * mm, 0 * mm),
            (20 * mm, 20 * mm), (0 * mm, 20 * mm),
        ])
        return sk

    part.extrude(outline, depth=10 * mm, name='Boss')
    return part


def _state(part):
    names = [feature.name for feature in part.features]
    return {
        'names': names,
        'kinds': [feature.kind for feature in part.features],
        'n_features': part.n_features,
        'faces': {face.identifier for face in part.named_faces()},
        'next_thread': next_auto_name(part, 'thread'),
        'counters': dict(getattr(part, '_counters', {}) or {}),
        'bodies': tuple(id(feature) for feature in part.features),
        'name_map': {name: id(part.get_feature(name)) for name in names},
        'document_hash': part.geometry_hash,
    }


class TestTheUnbuiltKindsLeaveThreadOut:

    def test_thread_is_not_in_it(self):
        assert 'thread' not in UNBUILT_FEATURE_KINDS

    def test_the_evaluator_handles_it_before_the_stub_branch(self):
        from kenforma.features import get_feature
        from kenforma.geometry.format_spec import step_export_source
        source = step_export_source()
        spec = get_feature('thread')
        assert spec is not None and spec.occ_eval == 'kenforma.features.thread:eval_thread'
        assert 'def apply_thread(' in source
        assert 'def build_thread_tool(' in source


class TestPartThread:

    def test_it_is_a_public_part_method(self):
        assert 'thread' in _PUBLIC_PART_METHODS

    def test_it_registers_the_feature(self):
        part = _shaft()
        node = part.thread(
            'Boss.top.edge_0', spec='M6x1', length=10 * mm,
            method='extrude', name='M6',
        )
        assert node.kind == 'thread'
        assert node.name == 'M6'
        assert node.method == 'thread'
        assert node.params['edge'] == 'Boss.top.edge_0'
        assert node.params['spec'] == 'M6'
        assert node.params['spec_authored'] == 'M6x1'
        assert node.params['length_si'] == pytest.approx(0.010)
        assert node.params['method'] == 'extrude'
        assert node.params['offset_si'] == pytest.approx(0.0)
        assert node.params['thread_pitch_si'] == pytest.approx(0.001)
        assert node.params['thread_major_si'] == pytest.approx(0.006)
        from kenforma.thread import thread_spec
        from kenforma.constants import INCH_TO_METER
        tap = float(thread_spec('M6x1').tap_drill * INCH_TO_METER)
        assert node.params['thread_tap_si'] == pytest.approx(tap)
        assert part.get_feature('M6') is node

    def test_auto_name_is_thread1(self):
        part = _shaft()
        node = part.thread(
            'Boss.top.edge_0', spec='M6x1', length=10 * mm,
            method='extrude',
        )
        assert node.name == 'Thread1'

    def test_cut_and_offset_are_stored(self):
        part = _shaft(radius_mm=3.0)
        node = part.thread(
            'Boss.top.edge_0', spec='M6x1', length=8 * mm,
            method='cut', offset=1 * mm, name='Tap',
        )
        assert node.params['method'] == 'cut'
        assert node.params['offset_si'] == pytest.approx(0.001)
        assert node.params['length_si'] == pytest.approx(0.008)

    def test_bare_zero_offset_is_accepted(self):
        part = _shaft()
        node = part.thread(
            'Boss.top.edge_0', spec='M6x1', length=10 * mm,
            method='extrude', offset=0,
        )
        assert node.params['offset_si'] == 0.0


class TestThreadRefusalsLeaveStateUnchanged:

    def test_bad_method_leaves_auto_name_and_tree_alone(self):
        part = _shaft()
        before = _state(part)
        with pytest.raises(ValueError) as caught:
            part.thread(
                'Boss.top.edge_0', spec='M6x1', length=10 * mm,
                method='nope',
            )
        assert str(caught.value) == BAD_METHOD.format(value='nope')
        assert _state(part) == before
        node = part.thread(
            'Boss.top.edge_0', spec='M6x1', length=10 * mm,
            method='extrude',
        )
        assert node.name == before['next_thread'] == 'Thread1'

    def test_bad_spec_leaves_state_unchanged(self):
        part = _shaft()
        before = _state(part)
        with pytest.raises(ValueError):
            part.thread(
                'Boss.top.edge_0', spec='M99x9', length=10 * mm,
                method='cut',
            )
        assert _state(part) == before

    def test_bad_edge_form_leaves_state_unchanged(self):
        part = _shaft()
        before = _state(part)
        with pytest.raises(ValueError) as caught:
            part.thread(
                'Boss.top', spec='M6x1', length=10 * mm, method='cut',
            )
        assert str(caught.value) == NOT_AN_EDGE.format(value='Boss.top')
        assert _state(part) == before

    def test_bare_length_is_a_type_error_and_does_not_name(self):
        part = _shaft()
        before = _state(part)
        with pytest.raises(TypeError, match='Quantity'):
            part.thread(
                'Boss.top.edge_0', spec='M6x1', length=10,
                method='extrude',
            )
        assert _state(part) == before

    def test_nonpositive_length_leaves_state_unchanged(self):
        part = _shaft()
        before = _state(part)
        with pytest.raises(ValueError) as caught:
            part.thread(
                'Boss.top.edge_0', spec='M6x1', length=0 * mm,
                method='extrude',
            )
        assert str(caught.value) == NONPOSITIVE_LENGTH
        assert _state(part) == before

    def test_m6_on_a_ten_mm_shaft_is_refused(self):
        part = _shaft(radius_mm=5.0)
        before = _state(part)
        with pytest.raises(ValueError) as caught:
            part.thread(
                'Boss.top.edge_0', spec='M6x1', length=10 * mm,
                method='extrude',
            )
        assert str(caught.value) == DIAMETER_MISMATCH.format(
            name='thread', spec='M6', spec_mm=6.0,
            edge='Boss.top.edge_0', edge_mm=10.0)
        assert _state(part) == before

    def test_cut_on_a_ten_mm_shaft_is_refused(self):
        part = _shaft(radius_mm=5.0)
        before = _state(part)
        with pytest.raises(ValueError) as caught:
            part.thread(
                'Boss.top.edge_0', spec='M6x1', length=10 * mm,
                method='cut',
            )
        assert 'Ø10.000 mm' in str(caught.value)
        assert _state(part) == before

    def test_negative_offset_leaves_state_unchanged(self):
        part = _shaft()
        before = _state(part)
        with pytest.raises(ValueError) as caught:
            part.thread(
                'Boss.top.edge_0', spec='M6x1', length=10 * mm,
                method='extrude', offset=-1 * mm,
            )
        assert str(caught.value) == NEGATIVE_OFFSET
        assert _state(part) == before

    def test_nonfinite_offset_leaves_state_unchanged(self):
        part = _shaft()
        before = _state(part)
        with pytest.raises(ValueError) as caught:
            part.thread(
                'Boss.top.edge_0', spec='M6x1', length=10 * mm,
                method='extrude', offset=math.inf * mm,
            )
        assert str(caught.value) == NONFINITE_OFFSET
        assert _state(part) == before

    def test_nonzero_bare_offset_is_a_type_error(self):
        part = _shaft()
        before = _state(part)
        with pytest.raises(TypeError, match='Quantity'):
            part.thread(
                'Boss.top.edge_0', spec='M6x1', length=10 * mm,
                method='extrude', offset=1,
            )
        assert _state(part) == before

    def test_offset_plus_length_past_the_cylinder_is_refused(self):
        part = _shaft(depth_mm=20.0)
        before = _state(part)
        with pytest.raises(ValueError) as caught:
            part.thread(
                'Boss.top.edge_0', spec='M6x1', length=15 * mm,
                method='extrude', offset=10 * mm,
            )
        assert str(caught.value) == SPAN_EXCEEDED.format(
            need=25.0, span=20.0)
        assert _state(part) == before

    def test_tap_on_an_external_extrude_is_refused(self):
        from kenforma.thread import thread_spec
        tap_mm = thread_spec('M6x1').tap_drill_mm
        part = _shaft(radius_mm=tap_mm / 2.0)
        before = _state(part)
        with pytest.raises(ValueError) as caught:
            part.thread(
                'Boss.top.edge_0', spec='M6x1', length=10 * mm,
                method='extrude',
            )
        assert str(caught.value) == TAP_ON_EXTERNAL
        assert _state(part) == before

    def test_a_line_edge_is_refused_at_the_call(self):
        part = _box()
        before = _state(part)
        with pytest.raises(ValueError) as caught:
            part.thread(
                'Boss.top.edge_0', spec='M6x1', length=10 * mm,
                method='cut',
            )
        assert NOT_CIRCULAR.split(';')[0].format(name='thread') in str(
            caught.value)
        assert _state(part) == before
        assert next_auto_name(part, 'thread') == before['next_thread']


class TestThreadUndoAndRoundTrip:

    def test_undo_removes_the_feature(self):
        part = _shaft()
        part.thread(
            'Boss.top.edge_0', spec='M6x1', length=10 * mm,
            method='extrude', name='M6',
        )
        assert part.get_feature('M6') is not None
        assert part.undo()
        assert part.get_feature('M6') is None
        assert part.redo()
        assert part.get_feature('M6') is not None

    def test_pickle_round_trip_keeps_params(self):
        part = _shaft()
        part.thread(
            'Boss.top.edge_0', spec='M6x1', length=10 * mm,
            method='extrude', offset=1 * mm, name='M6',
        )
        restored = pickle.loads(pickle.dumps(part))
        node = restored.get_feature('M6')
        assert node.kind == 'thread'
        assert node.params['edge'] == 'Boss.top.edge_0'
        assert node.params['method'] == 'extrude'
        assert node.params['length_si'] == pytest.approx(0.010)
        assert node.params['offset_si'] == pytest.approx(0.001)
        assert node.params['thread_spec'] == 'M6'

    def test_format_save_load_round_trip(self):
        minor = _iso_minor_radius_mm()
        source = textwrap.dedent(f'''\
            from kenforma.part import Material, Part
            from kenforma.units import UnitSystem, mm

            part = Part(
                name='shaft',
                units=UnitSystem('mm', 'degree'),
                material=Material.aluminum(),
            )

            @part.sketch(part.XY_plane)
            def outline(sk):
                c = sk.point(0 * mm, 0 * mm)
                sk.circle(c, radius={minor!r} * mm)
                return sk

            part.extrude(outline, depth=20 * mm, name='Boss')
            part.thread(
                'Boss.top.edge_0', spec='M6x1', length=10 * mm,
                method='extrude', name='M6')
        ''')
        loaded = execute_kenforma_source(source)['part']
        node = loaded.get_feature('M6')
        assert node.kind == 'thread'
        assert node.params['edge'] == 'Boss.top.edge_0'
        assert node.params['method'] == 'extrude'
        assert node.params['length_si'] == pytest.approx(0.010)
        again = execute_kenforma_source(source)['part']
        assert again.get_feature('M6').params == node.params

    def test_to_dict_keeps_the_new_kind(self):
        part = _shaft(radius_mm=3.0)
        part.thread(
            'Boss.top.edge_0', spec='M6x1', length=10 * mm,
            method='cut', name='M6',
        )
        dumped = part.to_dict()
        kinds = [row['kind'] for row in dumped['features']]
        assert 'thread' in kinds
        row = next(item for item in dumped['features'] if item['name'] == 'M6')
        assert row['kind'] == 'thread'
        assert row['params']['method'] == 'cut'
        loaded = thread_params_from_dump(row['params'])
        assert loaded['method'] == 'cut'
        assert loaded['length_si'] == pytest.approx(0.010)
        assert loaded['thread_tap_si'] == pytest.approx(
            part.get_feature('M6').params['thread_tap_si'])


class TestIso681BasicProfile:

    def test_external_tooth_near_the_root_is_0_727(self):
        pitch = 1.0
        height = (math.sqrt(3.0) / 2.0) * pitch
        depth = 5.0 * height / 8.0
        wide = pitch - pitch / 4.0
        narrow = pitch / 8.0
        # Exact 60° flanks: width at 0.02 mm above the root.
        near = wide - 2.0 * 0.02 * math.tan(math.radians(30.0))
        assert near == pytest.approx(0.727, abs=1e-3)
        area = 0.5 * (wide + narrow) * depth
        iso_area = 35.0 * pitch * height / 128.0
        assert area == pytest.approx(iso_area, rel=1e-12)


class TestThreadHostDiameterRules:

    def test_call_and_build_allow_the_same_diameters(self):
        from kenforma.constants import INCH_TO_METER
        from kenforma.thread import thread_spec

        spec = thread_spec('M6x1')
        major = float(spec.major_dia * INCH_TO_METER)
        pitch = float(spec.pitch * INCH_TO_METER)
        tap = float(spec.tap_drill * INCH_TO_METER)
        table_minor = float(spec.minor_dia * INCH_TO_METER)
        call = expected_host_diameters(
            major, pitch, tap, 'cut', True, spec.profile)
        build = expected_host_diameters(
            major, pitch, tap, 'cut', True, spec.profile)
        assert call == build
        allowed, on_major = call
        assert on_major is False
        assert any(abs(dia - tap) <= DIAMETER_TOL_SI for dia in allowed)
        old_build = expected_host_diameters(
            major, pitch, table_minor, 'cut', True, spec.profile)
        assert not any(
            abs(dia - tap) <= DIAMETER_TOL_SI for dia in old_build[0])

    def test_tap_is_not_an_external_extrude_host(self):
        from kenforma.constants import INCH_TO_METER
        from kenforma.thread import thread_spec

        spec = thread_spec('M6x1')
        major = float(spec.major_dia * INCH_TO_METER)
        pitch = float(spec.pitch * INCH_TO_METER)
        tap = float(spec.tap_drill * INCH_TO_METER)
        allowed, on_major = expected_host_diameters(
            major, pitch, tap, 'extrude', False, spec.profile)
        assert on_major is False
        assert not any(abs(dia - tap) <= DIAMETER_TOL_SI for dia in allowed)


class TestThreadViewport:

    def test_viewport_leaves_it_undrawn(self):
        from kenforma.part.face_ops import VIEWPORT_UNAVAILABLE_BY_KIND
        from kenforma.ui.gl.compiler import GlslSdfCompiler
        from kenforma.ui.gl.viewport import _undrawn_notice_text

        assert 'thread' in VIEWPORT_UNAVAILABLE_BY_KIND
        assert VIEWPORT_UNAVAILABLE_BY_KIND['thread'] == (
            THREAD_VIEWPORT_UNAVAILABLE)
        part = _shaft()
        part.thread(
            'Boss.top.edge_0', spec='M6x1', length=10 * mm,
            method='extrude', name='M6',
        )
        compiler = GlslSdfCompiler()
        compiler.compile(part)
        assert 'M6' in compiler._viewport_omissions
        reasons = [item[2] for item in compiler.last_undrawn
                   if item[0] == 'M6']
        assert reasons == [THREAD_VIEWPORT_UNAVAILABLE]
        notice = _undrawn_notice_text([
            ('M6', 'thread', THREAD_VIEWPORT_UNAVAILABLE)])
        assert notice == THREAD_VIEWPORT_UNAVAILABLE
