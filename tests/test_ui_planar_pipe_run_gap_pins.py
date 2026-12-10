"""
tests/test_ui_planar_pipe_run_gap_pins.py
=========================================
Model pins for paths the Ctrl+K Planar Surface… (#4614) and Pipe Run…
(#4613) dialog suites left open (QA2 FU3 on #4614, QA2 LOW M18 on
#4613). Qt-free; no OpenCASCADE needed (the cold evaluator is stubbed).

- A sketch with no geometry at all refuses with ``NEED_PROFILE`` on the
  sketch field, read from the source when the live part has not
  registered the sketch yet.
- ``_evaluate_error_message`` wraps the kernel sentence in
  ``BUILD_FAILED`` ("Couldn't build the surface: ..."), lower-cases a
  leading "A planar surface", and stays silent when OCC is missing.
- An evaluate that builds no surface body refuses with the
  ``EMPTY_SURFACE`` reason inside ``BUILD_FAILED``.
- ``apply_pipe_run_to_window`` re-runs the kernel preflight itself: a
  run the kernel refuses returns that refusal and writes nothing, even
  when a caller skips the dialog.
"""

from __future__ import annotations

from types import SimpleNamespace

import pytest

import kenforma.ui.product_pipe_run as P
import kenforma.ui.product_planar_surface as M
from kenforma.ui.picking import Refusal

OPEN_SOURCE = """\
from kenforma.units import mm
from kenforma.part import Part

part = Part(name='plate')


@part.sketch(part.XY_plane, name='Blank')
def blank(sk):
    return sk


@part.sketch(part.XY_plane, name='Outer')
def outer(sk):
    sk.polyline([(0 * mm, 0 * mm), (10 * mm, 0 * mm),
                 (10 * mm, 20 * mm), (0 * mm, 20 * mm)])
    return sk
"""


def _line(token):
    for option in M.list_sketches(OPEN_SOURCE, None):
        if option.token == token:
            return option.lineno
    raise AssertionError(token)


def _namespace(source=OPEN_SOURCE):
    scope = {}
    exec(compile(source, '<src>', 'exec'), scope)  # noqa: S102
    return scope


class TestNeedProfile:
    def test_blank_sketch_refuses_from_source(self):
        spec, error, field = M.validate_planar_surface_input(
            sketch_token='blank', sketch_lineno=_line('blank'),
            source=OPEN_SOURCE)
        assert spec is None
        assert error == M.NEED_PROFILE
        assert error == 'Draw a closed profile in the sketch first.'
        assert field == M.FIELD_SKETCH == 'sketch'

    def test_unregistered_sketch_falls_back_to_source(self):
        # A decorated sketch no call has used is not on the live part
        # yet, so the probe reads it from the source instead.
        part = _namespace()['part']
        assert M._option_has_profile(part, '', 'blank') is None
        spec, error, field = M.validate_planar_surface_input(
            sketch_token='blank', sketch_lineno=_line('blank'), part=part,
            source=OPEN_SOURCE)
        assert (spec, error, field) == (None, M.NEED_PROFILE, 'sketch')

    def test_closed_sketch_is_not_need_profile(self):
        spec, error, field = M.validate_planar_surface_input(
            sketch_token='outer', sketch_lineno=_line('outer'), source=OPEN_SOURCE)
        assert spec is not None
        assert error != M.NEED_PROFILE
        assert field == ''

    def test_profile_probe_is_tri_state(self):
        assert M._option_has_profile(None, OPEN_SOURCE, 'blank') \
            is False
        assert M._option_has_profile(None, OPEN_SOURCE, 'outer') is True
        assert M._option_has_profile(None, '', 'outer') is None


class TestBuildFailedCopy:
    def test_kernel_sentence_is_wrapped(self):
        got = M._evaluate_error_message(ValueError('the loop crosses itself'))
        assert got == "Couldn't build the surface: the loop crosses itself"
        assert got == M.BUILD_FAILED.format(reason='the loop crosses itself')

    def test_leading_a_planar_surface_is_lower_cased(self):
        got = M._evaluate_error_message(
            ValueError('A planar surface needs a flat loop.'))
        assert got == ("Couldn't build the surface: "
                       'a planar surface needs a flat loop.')

    @pytest.mark.parametrize('text', [
        'pythonocc-core is required for STEP export',
        "No module named 'OCC'",
    ])
    def test_missing_occ_is_silent(self, text):
        assert M._evaluate_error_message(ImportError(text)) == ''


class _Evaluator:
    """Stub for ``kenforma.export.step.FeatureEvaluator``."""

    bodies: dict = {}
    raises = None

    def __init__(self, part, posed=False):
        self._surface_bodies = dict(type(self).bodies)

    def evaluate(self, use_cache=True):
        if type(self).raises is not None:
            raise type(self).raises


class _Null:
    def IsNull(self):
        return True


class _Shape:
    def IsNull(self):
        return False


@pytest.fixture
def evaluator(monkeypatch):
    step = pytest.importorskip('kenforma.export.step')

    class Stub(_Evaluator):
        bodies = {}
        raises = None

    monkeypatch.setattr(step, 'FeatureEvaluator', Stub)
    return Stub


class TestEmptySurface:
    @pytest.mark.parametrize('bodies', [{}, {'S': None}, {'S': _Null()}],
                             ids=['none', 'none-shape', 'null-shape'])
    def test_no_body_refuses_with_empty_surface(self, evaluator, bodies):
        evaluator.bodies = bodies
        got = M._surface_body_refusal(object())
        assert got == M.BUILD_FAILED.format(reason=M.EMPTY_SURFACE)
        assert got.startswith("Couldn't build the surface: ")

    def test_one_real_body_passes(self, evaluator):
        evaluator.bodies = {'S': _Null(), 'T': _Shape()}
        assert M._surface_body_refusal(object()) == ''

    def test_build_error_keeps_kernel_sentence(self, evaluator):
        evaluator.raises = RuntimeError('the loop crosses itself')
        assert M._surface_body_refusal(object()) == (
            "Couldn't build the surface: the loop crosses itself")


PIPE_SOURCE = """\
from kenforma.units import mm
from kenforma.part import Part

part = Part(name='plant')
"""


class _Window:
    def __init__(self):
        self.writes = []

    def _replace_feature_source(self, text, label=''):
        self.writes.append((text, label))
        return True


@pytest.fixture
def pipe_window(monkeypatch):
    window = _Window()
    part = _namespace(PIPE_SOURCE)['part']
    monkeypatch.setattr(P, 'disabled_reason', lambda w: '')
    monkeypatch.setattr(P, 'current_source', lambda w: PIPE_SOURCE)
    monkeypatch.setattr(P, 'window_part', lambda w: part)
    return window


REFUSED = [
    pytest.param(((0.0, 0.0, 0.0), (50.0, 0.0, 0.0), (50.0, 50.0, 0.0)),
                 2.0, 40, 'LR', None, id='leg-short'),
    pytest.param(((0.0, 0.0, 0.0), (300.0, 0.0, 0.0)), 0.125, 40, 'LR',
                 None, id='eighth-lr'),
    pytest.param(((0.0, 0.0, 0.0), (300.0, 0.0, 0.0), (300.0, 200.0, 0.0)),
                 2.0, 40, 'LR', 10.0, id='override-under-half-od'),
]


class TestApplyRePreflights:
    @pytest.mark.parametrize('points,nps,schedule,elbow,bend', REFUSED)
    def test_kernel_refusal_writes_nothing(
            self, pipe_window, points, nps, schedule, elbow, bend):
        spec = P.PipeRunSpec(points, nps, schedule, elbow, bend, '', 'mm')
        expected = P.preflight(spec)
        assert expected, 'row must be a kernel refusal'
        result = P.apply_pipe_run_to_window(pipe_window, spec)
        assert isinstance(result, Refusal)
        assert str(result) == expected
        assert pipe_window.writes == []

    def test_accepted_run_writes_once(self, pipe_window, monkeypatch):
        import kenforma.ui.rebuild_after_edit as R
        monkeypatch.setattr(R, 'run_after_edit', lambda w: SimpleNamespace(
            should_roll_back=False, message=''))
        spec = P.PipeRunSpec(
            ((0.0, 0.0, 0.0), (300.0, 0.0, 0.0), (300.0, 200.0, 0.0)),
            2.0, 40, 'LR', None, '', 'mm')
        assert P.preflight(spec) == ''
        result = P.apply_pipe_run_to_window(pipe_window, spec)
        assert isinstance(result, P.PipeRunEdit)
        assert len(pipe_window.writes) == 1
