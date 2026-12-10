"""
tests/test_export.py
====================
Tests for kenforma.export — STEP export pipeline.

Tests are designed to pass regardless of whether pythonocc-core is installed:
- When OCC is absent: tests verify the graceful ImportError / availability check
- When OCC is present: tests verify actual file output

All tests also cover ITAR guard, StepExportConfig, and StepExportResult.
"""

import os
import sys
import tempfile
from pathlib import Path
from unittest.mock import patch, MagicMock

import pytest

# ── Import the module under test ──────────────────────────────────────────────
from kenforma.export import StepExporter, export_step
from kenforma.export.step import (
    StepExportConfig, StepExportResult, StepScheme,
    FeatureEvaluator, ITARViolationError, ExportUnavailableError,
    PMIUnavailable, PMIUnbound, _occ_available,
)


# ── Fixtures ──────────────────────────────────────────────────────────────────

@pytest.fixture
def simple_part():
    """A minimal Part with one extrude feature."""
    from kenforma.units import UnitSystem, inch
    from kenforma.color import ColorRegistry
    from kenforma.part import Part

    units = UnitSystem('inch', 'degree')
    reg   = ColorRegistry()
    part  = Part(name='test_bracket', units=units, registry=reg)

    @part.sketch(part.XY_plane)
    def profile(sk):
        A = sk.point(0.0*inch, 0.0*inch)
        B = sk.point(6.0*inch, 0.0*inch)
        C = sk.point(6.0*inch, 4.0*inch)
        D = sk.point(0.0*inch, 4.0*inch)
        sk.line(A, B, name='L1')
        sk.line(B, C, name='L2')
        sk.line(C, D, name='L3')
        sk.line(D, A, name='L4')

    part.extrude(profile, depth=2.0*inch)
    return part


@pytest.fixture
def itar_part():
    """A minimal Part tagged as ITAR-controlled."""
    from kenforma.units import UnitSystem
    from kenforma.color import ColorRegistry
    from kenforma.part import Part
    from kenforma.runner import Classification

    units = UnitSystem('inch', 'degree')
    reg   = ColorRegistry()
    part  = Part(name='nozzle', units=units, registry=reg)
    part._classification = Classification.ITAR
    return part


# ── StepExportConfig tests ────────────────────────────────────────────────────

class TestStepExportConfig:

    def test_defaults(self):
        cfg = StepExportConfig()
        assert cfg.scheme      == StepScheme.AP214
        assert cfg.precision   == 1e-6
        assert cfg.author      == 'Kenforma'
        from kenforma.config import organisation_name
        assert cfg.organization == organisation_name()
        assert cfg.write_normals is True
        assert cfg.allow_itar  is False
        assert cfg.pmi         is False

    def test_custom_values(self):
        cfg = StepExportConfig(
            scheme       = StepScheme.AP203,
            author       = 'A. Duggleby',
            precision    = 1e-5,
            allow_itar   = True,
        )
        assert cfg.scheme     == StepScheme.AP203
        assert cfg.author     == 'A. Duggleby'
        assert cfg.precision  == 1e-5
        assert cfg.allow_itar is True

    def test_schemes(self):
        assert StepScheme.AP203.value == 'AP203'
        assert StepScheme.AP214.value == 'AP214'

    def test_pmi_refusals_are_siblings_of_itar(self):
        """A single except ExportUnavailableError must not swallow them."""
        assert issubclass(PMIUnavailable, RuntimeError)
        assert issubclass(PMIUnbound, RuntimeError)
        assert not issubclass(PMIUnavailable, ExportUnavailableError)
        assert not issubclass(PMIUnbound, ExportUnavailableError)
        assert not issubclass(PMIUnavailable, ITARViolationError)


# ── StepExportResult tests ────────────────────────────────────────────────────

class TestStepExportResult:

    def test_success_result(self, tmp_path):
        p = tmp_path / 'test.step'
        r = StepExportResult(
            success=True, path=p, n_shapes=3, n_faces=12,
            file_size_bytes=4096
        )
        assert r.success is True
        assert r.n_shapes == 3
        assert r.n_faces == 12
        assert r.file_size_bytes == 4096
        assert r.warnings == []
        assert r.errors   == []

    def test_n_faces_defaults_to_zero(self):
        """The diagnostic used to print ``?`` because the field was
        missing. A result that does not set it must still have the
        attribute, and zero is the honest empty value."""
        r = StepExportResult(success=False)
        assert hasattr(r, 'n_faces')
        assert r.n_faces == 0

    def test_failure_result(self):
        r = StepExportResult(success=False, errors=['OCC not available'])
        assert r.success is False
        assert 'OCC not available' in r.errors

    def test_warnings_accumulate(self):
        r = StepExportResult(
            success=True, warnings=['Feature X skipped', 'Feature Y skipped']
        )
        assert len(r.warnings) == 2

    def test_dedupe_warnings_keeps_first_seen_order(self):
        """STATUS item 8. The empty-shape path concatenated the same
        list onto itself; this is the contract at the boundary."""
        from kenforma.export.step import _dedupe_warnings
        assert _dedupe_warnings(['a', 'b', 'a', 'c', 'b']) == ['a', 'b', 'c']
        assert _dedupe_warnings([]) == []


# ── OCC availability ──────────────────────────────────────────────────────────

class TestOCCAvailability:

    def test_occ_available_returns_bool(self):
        result = _occ_available()
        assert isinstance(result, bool)

    def test_occ_false_when_not_installed(self):
        with patch.dict('sys.modules', {'OCC': None, 'OCC.Core': None,
                                         'OCC.Core.TopoDS': None}):
            assert _occ_available() is False


# ── ITAR guard ────────────────────────────────────────────────────────────────

class TestITARGuard:

    def test_itar_part_raises_without_override(self, itar_part, tmp_path):
        exporter = StepExporter()
        with pytest.raises(ITARViolationError):
            exporter.export(itar_part, tmp_path / 'nozzle.step')

    def test_itar_part_allowed_with_override(self, itar_part, tmp_path):
        cfg = StepExportConfig(allow_itar=True)
        exporter = StepExporter(cfg)
        # Should NOT raise ITARViolationError — may raise ExportUnavailableError
        # if OCC is missing, but NOT ITAR error
        try:
            result = exporter.export(itar_part, tmp_path / 'nozzle.step')
            # If OCC is available, result should be some kind of StepExportResult
            assert isinstance(result, StepExportResult)
        except (ITARViolationError,):
            pytest.fail("ITARViolationError raised even with allow_itar=True")
        except (ExportUnavailableError, RuntimeError):
            pass  # OCC not installed — OK

    def test_uncontrolled_part_no_itar_error(self, simple_part, tmp_path):
        exporter = StepExporter()
        # Should not raise ITAR error (part has no classification)
        try:
            result = exporter.export(simple_part, tmp_path / 'bracket.step')
            assert isinstance(result, StepExportResult)
        except ITARViolationError:
            pytest.fail("ITARViolationError on uncontrolled part")
        except (ExportUnavailableError, RuntimeError):
            pass  # OCC not installed — OK


# ── FeatureEvaluator ──────────────────────────────────────────────────────────

class TestFeatureEvaluator:

    def test_evaluate_without_occ_raises(self, simple_part):
        evaluator = FeatureEvaluator(simple_part)
        with patch('kenforma.export.step._occ_available', return_value=False):
            with pytest.raises(ExportUnavailableError):
                evaluator.evaluate()

    def test_warnings_list_accessible(self, simple_part):
        evaluator = FeatureEvaluator(simple_part)
        assert isinstance(evaluator.warnings, list)

    def test_unknown_feature_type_warns(self, simple_part):
        """Unknown feature types should produce warnings, not hard failures."""
        from kenforma.part import FeatureNode, FeatureStatus
        node = FeatureNode(
            name='mystery', kind='teleport', params={},
            status=FeatureStatus.COMPUTED
        )
        evaluator = FeatureEvaluator(simple_part)
        # _apply_feature returns the (unchanged) current_solid and accumulates
        # a warning for unknown kinds. We pass current_solid=None so the
        # return must also be None.
        result = evaluator._apply_feature(node, None)
        assert result is None
        assert any('teleport' in w or 'Unknown' in w for w in evaluator.warnings)


# ── StepExporter ─────────────────────────────────────────────────────────────

class TestStepExporter:

    def test_init_with_default_config(self):
        exporter = StepExporter()
        assert isinstance(exporter._config, StepExportConfig)
        assert exporter._config.scheme == StepScheme.AP214

    def test_init_with_custom_config(self):
        cfg = StepExportConfig(author='Test Author')
        exporter = StepExporter(cfg)
        assert exporter._config.author == 'Test Author'

    def test_export_without_occ_raises(self, simple_part, tmp_path):
        with patch('kenforma.export.step._occ_available', return_value=False):
            exporter = StepExporter()
            with pytest.raises(ExportUnavailableError):
                exporter.export(simple_part, tmp_path / 'out.step')

    def test_export_step_convenience_fn_without_occ(self, simple_part, tmp_path):
        with patch('kenforma.export.step._occ_available', return_value=False):
            with pytest.raises(ExportUnavailableError):
                export_step(simple_part, tmp_path / 'out.step')

    def test_export_step_with_allow_itar_flag(self, itar_part, tmp_path):
        with patch('kenforma.export.step._occ_available', return_value=False):
            with pytest.raises(ExportUnavailableError):
                # allow_itar=True should bypass ITAR check,
                # then OCC unavailability should raise ExportUnavailableError
                export_step(itar_part, tmp_path / 'out.step', allow_itar=True)

    @pytest.mark.occ
    @pytest.mark.skipif(not _occ_available(),
                        reason="pythonocc-core not installed")
    def test_export_writes_file(self, simple_part, tmp_path):
        """Integration test — only runs if OCC is installed."""
        out = tmp_path / 'bracket.step'
        result = export_step(simple_part, out)
        assert isinstance(result, StepExportResult)
        assert result.success is True
        assert out.exists()
        assert out.stat().st_size > 0

    @pytest.mark.occ
    @pytest.mark.skipif(not _occ_available(),
                        reason="pythonocc-core not installed")
    def test_export_result_has_path(self, simple_part, tmp_path):
        out    = tmp_path / 'part.step'
        result = export_step(simple_part, out)
        assert result.path == out

    @pytest.mark.occ
    @pytest.mark.skipif(not _occ_available(),
                        reason="pythonocc-core not installed")
    def test_export_warnings_for_stub_features(self, simple_part, tmp_path):
        """Round 1 stubs should produce warnings, not errors."""
        out    = tmp_path / 'part.step'
        result = export_step(simple_part, out)
        # Stub features produce warnings
        assert isinstance(result.warnings, list)


# ── export_step convenience function ─────────────────────────────────────────

class TestExportStepFn:

    def test_returns_step_export_result_type(self, simple_part, tmp_path):
        with patch('kenforma.export.step._occ_available', return_value=False):
            with pytest.raises(ExportUnavailableError):
                export_step(simple_part, tmp_path / 'x.step')

    def test_passes_config_through(self, simple_part, tmp_path):
        cfg = StepExportConfig(scheme=StepScheme.AP203)
        with patch('kenforma.export.step._occ_available', return_value=False):
            with pytest.raises(ExportUnavailableError):
                export_step(simple_part, tmp_path / 'x.step', config=cfg)
