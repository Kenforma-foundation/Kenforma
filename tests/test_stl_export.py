"""
tests/test_stl_export.py
========================
STL export refusals, without pythonocc-core.

The three sentences are pinned with ``==``. A missing pythonocc-core
is ``ExportUnavailableError`` whose text is that sentence, not an
ImportError traceback. An empty part and a failed build share one
sentence. A non-positive or non-finite deflection, linear or angular,
is the third.

``export_stl(part, path, ...)`` is the function, the same shape as
``export_step``. ``Part`` has neither method. The runner has no
export subcommand, and this file does not add one.
"""

from __future__ import annotations

import math
from pathlib import Path

import pytest

from kenforma.export import (
    ExportError,
    ExportUnavailableError,
    ITARViolationError,
    export_stl,
)
from kenforma.export.step import FeatureBuildError
from kenforma.export.stl import (
    BAD_DEFLECTION_SENTENCE,
    COUNT_MISMATCH_SENTENCE,
    EMPTY_OR_FAILED_SENTENCE,
    INVALID_SOLID_SENTENCE,
    NO_OCC_SENTENCE,
    NULL_TRIANGULATION_SENTENCE,
    STL_DEFLECTION_OF_DIAGONAL,
    STL_HEADER,
    STL_UNITS,
)
from kenforma.part import Part
from kenforma.runner import Classification
from kenforma.units import UnitSystem, mm, radian


REPO = Path(__file__).resolve().parent.parent


def _box():
    """A 10 mm cube in the feature tree. Not evaluated."""
    part = Part(name='box', units=UnitSystem('mm', 'degree'))

    @part.sketch(part.XY_plane)
    def profile(sk):
        sk.polyline([
            (0 * mm, 0 * mm), (10 * mm, 0 * mm),
            (10 * mm, 10 * mm), (0 * mm, 10 * mm),
        ])
        return sk

    part.extrude(profile, depth=10 * mm, name='Box')
    return part


class TestTheEntryPointMatchesStep:
    def test_export_stl_is_a_function_like_export_step(self):
        import kenforma.export as pkg
        from kenforma.part import Part as PartCls

        assert callable(pkg.export_stl)
        assert callable(pkg.export_step)
        assert not hasattr(PartCls, 'export_stl')
        assert not hasattr(PartCls, 'export_step')

    def test_the_runner_has_no_export_subcommand(self):
        """STEP is not a runner command, so STL is not one either."""
        source = (REPO / 'kenforma' / 'runner.py').read_text(encoding='utf-8')
        assert 'export_stl' not in source
        assert "add_parser(\n        'export'" not in source

    def test_the_mesh_call_is_brepmesh_and_stlapi_writer(self):
        source = (REPO / 'kenforma' / 'export' / 'stl.py').read_text(
            encoding='utf-8')
        assert 'BRepMesh_IncrementalMesh' in source
        assert 'BRep_Tool.Triangulation' in source
        assert 'StlAPI_Writer' in source
        assert 'units=mm' in source
        assert 'watertight per body' in source.lower()
        assert STL_UNITS == 'millimetres'
        assert STL_DEFLECTION_OF_DIAGONAL == 0.001

    def test_step_py_is_not_the_stl_writer(self):
        from kenforma.geometry.format_spec import step_export_source
        source = step_export_source()
        assert 'StlAPI_Writer' not in source
        assert 'export_stl' not in source


class TestNoPythonoccIsASentence:
    def test_the_sentence_names_pythonocc_and_is_not_an_importerror(
            self, tmp_path, monkeypatch):
        monkeypatch.setattr(
            'kenforma.export.stl._occ_available', lambda: False)
        with pytest.raises(ExportUnavailableError) as caught:
            export_stl(_box(), tmp_path / 'box.stl')
        assert str(caught.value) == NO_OCC_SENTENCE
        assert isinstance(caught.value, ExportUnavailableError)
        assert not isinstance(caught.value, ImportError)
        assert 'Traceback' not in str(caught.value)
        assert 'pythonocc' in str(caught.value)

    def test_the_real_probe_does_not_leak_importerror(self, tmp_path):
        import kenforma.export.stl as stl

        if stl._occ_available():
            pytest.skip('pythonocc-core is installed')
        with pytest.raises(ExportUnavailableError) as caught:
            export_stl(_box(), tmp_path / 'box.stl')
        assert str(caught.value) == NO_OCC_SENTENCE
        assert not isinstance(caught.value, ImportError)


class TestEmptyOrFailedBuild:
    def test_an_empty_part_is_the_pinned_sentence(self, tmp_path):
        part = Part(name='empty', units=UnitSystem('mm', 'degree'))
        with pytest.raises(ExportError) as caught:
            export_stl(part, tmp_path / 'empty.stl')
        assert str(caught.value) == EMPTY_OR_FAILED_SENTENCE
        assert 'Traceback' not in str(caught.value)

    def test_an_empty_assembly_is_the_same_sentence(self, tmp_path):
        from kenforma.assembly import Assembly

        assembly = Assembly(name='empty', units=UnitSystem('mm', 'degree'))
        with pytest.raises(ExportError) as caught:
            export_stl(assembly, tmp_path / 'empty.stl')
        assert str(caught.value) == EMPTY_OR_FAILED_SENTENCE

    def test_a_failed_build_is_the_pinned_sentence_not_the_traceback(
            self, tmp_path, monkeypatch):
        monkeypatch.setattr(
            'kenforma.export.stl._occ_available', lambda: True)

        def explode(_model):
            raise RuntimeError('BRep_API exploded')

        monkeypatch.setattr(
            'kenforma.export.stl._solids_from_model', explode)
        with pytest.raises(ExportError) as caught:
            export_stl(_box(), tmp_path / 'bad.stl')
        assert str(caught.value) == EMPTY_OR_FAILED_SENTENCE
        assert 'BRep_API' not in str(caught.value)
        assert 'Traceback' not in str(caught.value)

    def test_a_feature_build_error_keeps_the_kernel_sentence(
            self, tmp_path, monkeypatch):
        monkeypatch.setattr(
            'kenforma.export.stl._occ_available', lambda: True)
        sentence = (
            "'Bore': sweep along spine 'centerline' failed."
        )

        def explode(_model):
            raise FeatureBuildError(sentence)

        monkeypatch.setattr(
            'kenforma.export.stl._solids_from_model', explode)
        with pytest.raises(ExportError) as caught:
            export_stl(_box(), tmp_path / 'bad.stl')
        assert str(caught.value) == sentence
        assert 'Traceback' not in str(caught.value)


class TestDeflectionRefusals:
    @pytest.mark.parametrize('bad', [
        0,
        0.0,
        -1.0,
        -0.0,
        math.nan,
        math.inf,
        -math.inf,
    ])
    def test_a_bad_linear_deflection_is_the_pinned_sentence(
            self, tmp_path, bad):
        with pytest.raises(ExportError) as caught:
            export_stl(_box(), tmp_path / 'bad.stl', deflection=bad)
        assert str(caught.value) == BAD_DEFLECTION_SENTENCE

    @pytest.mark.parametrize('bad', [0.0, -0.2, math.nan, math.inf])
    def test_a_bad_angular_deflection_is_the_same_sentence(
            self, tmp_path, bad):
        with pytest.raises(ExportError) as caught:
            export_stl(
                _box(), tmp_path / 'bad.stl', angular_deflection=bad)
        assert str(caught.value) == BAD_DEFLECTION_SENTENCE

    def test_a_zero_length_quantity_is_the_same_sentence(self, tmp_path):
        with pytest.raises(ExportError) as caught:
            export_stl(_box(), tmp_path / 'bad.stl', deflection=0 * mm)
        assert str(caught.value) == BAD_DEFLECTION_SENTENCE

    def test_a_non_finite_length_quantity_is_the_same_sentence(
            self, tmp_path):
        with pytest.raises(ExportError) as caught:
            export_stl(
                _box(), tmp_path / 'bad.stl', deflection=math.nan * mm)
        assert str(caught.value) == BAD_DEFLECTION_SENTENCE

    def test_a_positive_quantity_is_not_the_deflection_refusal(
            self, tmp_path, monkeypatch):
        """A usable deflection reaches the pythonocc check."""
        monkeypatch.setattr(
            'kenforma.export.stl._occ_available', lambda: False)
        with pytest.raises(ExportUnavailableError) as caught:
            export_stl(
                _box(),
                tmp_path / 'box.stl',
                deflection=0.2 * mm,
                angular_deflection=0.4 * radian,
            )
        assert str(caught.value) == NO_OCC_SENTENCE


class TestTheItarGateMatchesStep:
    def test_itar_is_refused_before_any_mesh(self, tmp_path):
        part = _box()
        part._classification = Classification.ITAR
        with pytest.raises(ITARViolationError) as caught:
            export_stl(part, tmp_path / 'controlled.stl')
        assert 'ITAR CONTROLLED' in str(caught.value)
        assert str(caught.value) != NO_OCC_SENTENCE
        assert not (tmp_path / 'controlled.stl').exists()

    def test_allow_itar_reaches_the_pythonocc_sentence(
            self, tmp_path, monkeypatch):
        monkeypatch.setattr(
            'kenforma.export.stl._occ_available', lambda: False)
        part = _box()
        part._classification = Classification.ITAR
        with pytest.raises(ExportUnavailableError) as caught:
            export_stl(
                part, tmp_path / 'controlled.stl', allow_itar=True)
        assert str(caught.value) == NO_OCC_SENTENCE


class TestNewRefusalSentencesArePinned:
    def test_null_triangulation_and_invalid_solid_are_sentences(self):
        assert NULL_TRIANGULATION_SENTENCE.startswith('STL export refuses')
        assert INVALID_SOLID_SENTENCE.startswith('STL export refuses')
        assert STL_HEADER == 'units=mm'
        assert 'BRepCheck-invalid' in INVALID_SOLID_SENTENCE
        assert 'triangulation' in NULL_TRIANGULATION_SENTENCE
        assert COUNT_MISMATCH_SENTENCE.startswith('STL export refuses')
        assert 'kept mesh' in COUNT_MISMATCH_SENTENCE
