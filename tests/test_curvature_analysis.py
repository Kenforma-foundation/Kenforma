"""
tests/test_curvature_analysis.py
================================
``analyze_curvature`` refusals, the Okabe–Ito ramp, and the compiler
overlay. OpenCASCADE samples live in
``tests/test_curvature_analysis_occ.py``.
"""

from __future__ import annotations

import hashlib

import pytest

from kenforma.analysis.clearance import AnalysisUnavailableError
from kenforma.analysis.contract import OCC_UNAVAILABLE
from kenforma.analysis.curvature import (
    KIND_GAUSSIAN,
    KIND_LABEL_GAUSSIAN,
    KIND_LABEL_MAX,
    KIND_LABEL_MEAN,
    KIND_LABEL_MIN,
    KIND_MAX,
    KIND_MEAN,
    KIND_MIN,
    RAMP_HI,
    RAMP_LO,
    UNKNOWN_KIND,
    CurvatureFace,
    CurvatureReport,
    analyze_curvature,
    kind_label,
    overlay_glsl,
    ramp_color,
    ramp_t,
)
from kenforma.analysis.draft import COLOR_NEGATIVE, COLOR_POSITIVE
from kenforma.color import srgb_to_linear
from kenforma.part import Material, Part
from kenforma.ui.gl.compiler import GlslSdfCompiler
from kenforma.units import UnitSystem, deg, mm

# Same pin as tests/test_draft_analysis.py (pre-PR overlay-off 10 mm box).
PRE_PR_OVERLAY_OFF_SHA256 = (
    '99a4add583e9ec04945fa294fe7e162cc157a449128a74e08687d24bd3553600'
)


def _box() -> Part:
    """A 10 mm cube on XY — the same probe as test_draft_analysis."""
    part = Part(
        name='curvature_probe',
        units=UnitSystem('mm', 'degree'),
        material=Material.aluminum(),
    )

    @part.sketch(part.XY_plane, name='outline')
    def outline(sk):
        sk.polyline([(0 * mm, 0 * mm), (10 * mm, 0 * mm),
                     (10 * mm, 10 * mm), (0 * mm, 10 * mm)])
        return sk

    part.extrude(outline, depth=10 * mm, name='Boss')
    return part


class TestRamp:
    def test_endpoints_are_okabe_ito(self):
        assert RAMP_LO == COLOR_NEGATIVE
        assert RAMP_HI == COLOR_POSITIVE
        assert ramp_color(0.0, 0.0, 1.0) == srgb_to_linear(COLOR_NEGATIVE)
        assert ramp_color(1.0, 0.0, 1.0) == srgb_to_linear(COLOR_POSITIVE)

    def test_mapping_is_pure_and_deterministic(self):
        lo = srgb_to_linear(COLOR_NEGATIVE)
        hi = srgb_to_linear(COLOR_POSITIVE)
        mid = ramp_color(0.5, 0.0, 1.0)
        assert mid == ramp_color(0.5, 0.0, 1.0)
        assert mid == pytest.approx(tuple(
            lo[i] + 0.5 * (hi[i] - lo[i]) for i in range(3)))
        assert ramp_t(0.25, 0.0, 1.0) == 0.25
        assert ramp_t(-1.0, 0.0, 1.0) == 0.0
        assert ramp_t(2.0, 0.0, 1.0) == 1.0
        assert ramp_t(3.0, 3.0, 3.0) == 0.5
        assert ramp_color(0.0, 0.0, 0.0) == ramp_color(1.0, 5.0, 5.0)


class TestUnknownKind:
    def test_unknown_kind_raises_the_pinned_sentence(self):
        with pytest.raises(ValueError) as caught:
            analyze_curvature(_box(), kind='principal')
        assert str(caught.value) == UNKNOWN_KIND

    def test_blank_and_title_case_are_unknown_or_folded(self):
        with pytest.raises(ValueError) as caught:
            analyze_curvature(_box(), kind='MeanCurvature')
        assert str(caught.value) == UNKNOWN_KIND
        with pytest.raises(ValueError) as caught:
            analyze_curvature(_box(), kind='')
        assert str(caught.value) == UNKNOWN_KIND


class TestNoOcc:
    def test_without_occ_raises_the_contract(self, monkeypatch):
        monkeypatch.setattr(
            'kenforma.analysis.curvature._occ_available', lambda: False)
        with pytest.raises(AnalysisUnavailableError) as caught:
            analyze_curvature(_box(), kind=KIND_MEAN)
        assert caught.value.code == 'occ_unavailable'
        assert str(caught.value) == OCC_UNAVAILABLE

    def test_kind_is_checked_before_occ(self, monkeypatch):
        monkeypatch.setattr(
            'kenforma.analysis.curvature._occ_available', lambda: False)
        with pytest.raises(ValueError) as caught:
            analyze_curvature(_box(), kind='nope')
        assert str(caught.value) == UNKNOWN_KIND


class TestPublicApi:
    def test_package_exports_the_curvature_names(self):
        import kenforma.analysis as analysis

        assert analysis.analyze_curvature is analyze_curvature
        assert analysis.CurvatureReport is CurvatureReport
        assert analysis.CurvatureFace is CurvatureFace


class TestHeadlessOverlay:
    def test_off_matches_the_pre_pr_golden(self):
        part = _box()
        compiler = GlslSdfCompiler()
        baseline = compiler.compile(part)
        assert 'KF_HAS_CURVATURE_OVERLAY' not in baseline
        assert 'curvature_overlay_albedo' not in baseline
        assert compiler.last_curvature_overlay is None
        digest = hashlib.sha256(baseline.encode()).hexdigest()
        assert digest == PRE_PR_OVERLAY_OFF_SHA256
        compiler.curvature_overlay = None
        assert compiler.compile(part) == baseline

    def test_armed_overlay_appends_the_albedo(self):
        part = _box()
        report = CurvatureReport(
            kind=KIND_MEAN,
            faces=(CurvatureFace(name='Boss.top', min=0.0, max=0.0),),
        )
        compiler = GlslSdfCompiler()
        compiler.curvature_overlay = report
        glsl = compiler.compile(part)
        assert compiler.last_curvature_overlay is report
        assert '#define KF_HAS_CURVATURE_OVERLAY 1' in glsl
        assert 'vec3 curvature_overlay_albedo(vec3 p, vec3 n)' in glsl
        assert 'vec3 draft_overlay_albedo(vec3 p, vec3 n)' in glsl
        lo = srgb_to_linear(COLOR_NEGATIVE)
        hi = srgb_to_linear(COLOR_POSITIVE)
        assert f'vec3({lo[0]:.6f}, {lo[1]:.6f}, {lo[2]:.6f})' in glsl
        assert f'vec3({hi[0]:.6f}, {hi[1]:.6f}, {hi[2]:.6f})' in glsl
        assert overlay_glsl(report, part) in glsl

    def test_setting_curvature_clears_draft(self):
        part = _box()
        draft = part.draft_analysis(pull='Z', angle=1 * deg)
        curv = CurvatureReport(
            kind=KIND_GAUSSIAN,
            faces=(CurvatureFace(name='Boss.top', min=0.0, max=0.0),),
        )
        compiler = GlslSdfCompiler()
        compiler.draft_overlay = draft
        assert compiler.draft_overlay is draft
        compiler.curvature_overlay = curv
        assert compiler.curvature_overlay is curv
        assert compiler.draft_overlay is None
        glsl = compiler.compile(part)
        assert 'KF_HAS_CURVATURE_OVERLAY' in glsl
        assert 'KF_DRAFT_POS' not in glsl
        compiler.draft_overlay = draft
        assert compiler.draft_overlay is draft
        assert compiler.curvature_overlay is None
        again = compiler.compile(part)
        assert 'KF_HAS_DRAFT_OVERLAY' in again
        assert 'KF_HAS_CURVATURE_OVERLAY' not in again

    def test_kinds_are_the_four_names(self):
        assert (KIND_MEAN, KIND_GAUSSIAN, KIND_MAX, KIND_MIN) == (
            'mean', 'gaussian', 'max', 'min')

    def test_overlay_comments_say_magnitude(self):
        part = _box()
        mean = CurvatureReport(
            kind=KIND_MEAN,
            faces=(CurvatureFace(name='Boss.top', min=0.0, max=0.0),),
        )
        gauss = CurvatureReport(
            kind=KIND_GAUSSIAN,
            faces=(CurvatureFace(name='Boss.top', min=0.0, max=0.0),),
        )
        kmax = CurvatureReport(
            kind=KIND_MAX,
            faces=(CurvatureFace(name='Boss.top', min=0.0, max=0.0),),
        )
        kmin = CurvatureReport(
            kind=KIND_MIN,
            faces=(CurvatureFace(name='Boss.top', min=0.0, max=0.0),),
        )
        mean_glsl = overlay_glsl(mean, part)
        gauss_glsl = overlay_glsl(gauss, part)
        max_glsl = overlay_glsl(kmax, part)
        min_glsl = overlay_glsl(kmin, part)
        assert mean_glsl.splitlines()[0] == '// |H| mean (magnitude)'
        assert gauss_glsl.splitlines()[0] == '// |K| Gaussian (magnitude)'
        assert max_glsl.splitlines()[0] == '// |κ| max (magnitude)'
        assert min_glsl.splitlines()[0] == '// |κ| min (magnitude)'
        assert [
            line for line in mean_glsl.splitlines()
            if line.startswith('    // Boss.top')
        ] == ['    // Boss.top |H| mean 0']
        assert [
            line for line in gauss_glsl.splitlines()
            if line.startswith('    // Boss.top')
        ] == ['    // Boss.top |K| Gaussian 0']
        compiler = GlslSdfCompiler()
        compiler.curvature_overlay = mean
        compiled = compiler.compile(part)
        assert compiled.splitlines()[
            compiled.splitlines().index('// |H| mean (magnitude)')
        ] == '// |H| mean (magnitude)'
        assert overlay_glsl(mean, part) in compiled


class TestMagnitudeLabels:
    def test_kind_labels_are_magnitudes(self):
        assert KIND_LABEL_MEAN == '|H| mean'
        assert KIND_LABEL_GAUSSIAN == '|K| Gaussian'
        assert KIND_LABEL_MAX == '|κ| max'
        assert KIND_LABEL_MIN == '|κ| min'
        assert kind_label(KIND_MEAN) == '|H| mean'
        assert kind_label(KIND_GAUSSIAN) == '|K| Gaussian'
        assert kind_label(KIND_MAX) == '|κ| max'
        assert kind_label(KIND_MIN) == '|κ| min'
        assert kind_label('MEAN') == '|H| mean'
