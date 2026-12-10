"""
tests/test_step_geom_tolerance.py
=================================
STEP 4e: per-face CAF labels and the GeomTolerance writer path.

4d (#504) put ``STEPCAFControl_Writer`` in production. This slice
attaches D1 §C3 ``kenforma/face_name`` labels on every bound face,
and writes geometric tolerances only when ``export_step(..., pmi=True)``
and the pythonocc wrapper can carry a ``GeomToleranceObject`` onto a
label.

What is pinned here, and why each one is a way this could go wrong
without anything failing:

- **The D1 key is on the exporter.** A helper that names faces with
  ``TDataStd_Name`` alone would lose the documented attribute key.
- **Default export stays geometry.** ``pmi=False`` (the default) must
  not emit ``GEOMETRIC_TOLERANCE`` even when the part declares
  tolerances — D7 §5: a partial MBD dataset is worse than none, and
  the default path is the one every existing caller uses.
- **``pmi=True`` refuses when the wrapper cannot write.** pythonocc
  7.9.3 leaves ``XCAFDoc_GeomTolerance`` unwrapped; a label with no
  object writes nothing at all. The refusal names the class and the
  version.
- **ITAR still fires first.** D7 §6: if the PMI path can reach an
  XCAF document for a controlled part, the gate is in the wrong place.
- **S1 import is untouched.** 4e is a writer slice.

OCC tests skip where pythonocc-core is not installed. The source
and refusal tests do not need it.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from kenforma.export.step import (
    FACE_NAME_ATTRIBUTE,
    PMIUnbound,
    PMIUnavailable,
    StepExportConfig,
    _OCC_GEOM_TOLERANCE_TYPE,
    _face_label_value,
    _pmi_unavailable,
    _undeclared_pmi_datum_message,
    export_step,
    geom_tolerance_available,
)
from kenforma.part import Material, Part
from kenforma.units import UnitSystem, degree, inch, mm


REPO_ROOT = Path(__file__).resolve().parent.parent
from kenforma.geometry.format_spec import step_export_source


def _box_part(name='pmi_box'):
    part = Part(units=UnitSystem(length=inch, angle=degree),
                name=name, material=Material.aluminum())

    @part.sketch(part.XY_plane, name='sk')
    def sk_(sk):
        sk.polyline([(0 * inch, 0 * inch), (2 * inch, 0 * inch),
                     (2 * inch, 2 * inch), (0 * inch, 2 * inch)])
        return sk

    part.extrude(sk_, depth=1.0 * inch, name='Box')
    return part


def _box_with_flatness(name='pmi_flat'):
    from kenforma.drawing.annotation.gdt import Characteristic, ToleranceZone

    part = _box_part(name)
    part.named_face('Box.top').tolerance(
        Characteristic.FLATNESS, ToleranceZone(0.05))
    return part


def _box_with_position_missing_datums():
    from kenforma.drawing.annotation.gdt import (
        Characteristic, DatumReference, Modifier, ToleranceZone,
    )

    part = _box_part('pmi_undatumed')
    part.named_face('Box.side_0').tolerance(
        Characteristic.POSITION,
        ToleranceZone(0.1, diametral=True, modifier=Modifier.MMC),
        datums=(DatumReference('A'), DatumReference('B'), DatumReference('C')),
    )
    return part


class _FakeFace:
    def __init__(self, identifier, alias=None):
        self.identifier = identifier
        self.alias = alias

    @property
    def display_name(self):
        return self.alias if self.alias else self.identifier


# ── Source: 4e is the writer path, S1 is not ─────────────────────────────────


class TestTheWriterPathIsTheFourESlice:
    def test_the_documented_attribute_key_is_the_constant(self):
        assert FACE_NAME_ATTRIBUTE == 'kenforma/face_name'
        source = step_export_source()
        assert "FACE_NAME_ATTRIBUTE = 'kenforma/face_name'" in source

    def test_every_y14_5_characteristic_has_an_occ_type(self):
        from kenforma.drawing.annotation.gdt import Characteristic

        assert set(_OCC_GEOM_TOLERANCE_TYPE) == {c.name for c in Characteristic}

    def test_s1_import_is_not_in_the_exporter(self):
        source = step_export_source()
        assert 'STEPControl_Reader' not in source
        assert 'STEPCAFControl_Reader' not in source

    def test_face_label_value_prefers_the_alias(self):
        assert _face_label_value(_FakeFace('Box.top', alias='seating')) == 'seating'
        assert _face_label_value(_FakeFace('Box.top')) == 'Box.top'

    def test_pmi_unavailable_names_the_class_and_the_version(self):
        err = _pmi_unavailable()
        assert isinstance(err, PMIUnavailable)
        assert 'XCAFDoc_GeomTolerance' in str(err)
        assert 'pythonocc-core' in str(err)

    def test_undeclared_datum_message_matches_the_drawing_check(self):
        from kenforma.drawing.annotation.gdt import _check_datums_declared

        message = _undeclared_pmi_datum_message(['Z'], {'A', 'B'})
        source = Path(_check_datums_declared.__code__.co_filename).read_text(
            encoding='utf-8')
        assert 'Frame references datum' in source
        assert message.startswith('Frame references datum Z')
        assert "as_datum('Z')" in message

    def test_the_package_re_exports_the_pmi_refusals(self):
        import kenforma.export as pkg
        from kenforma.export import step
        assert pkg.PMIUnavailable is step.PMIUnavailable
        assert pkg.PMIUnbound is step.PMIUnbound

    def test_geom_tolerance_available_returns_a_bool(self):
        """Must not leak ClassNotWrappedError (pythonocc 7.9.3)."""
        assert geom_tolerance_available() in (True, False)


# ── Refusals that must not need a document ───────────────────────────────────


class TestPmiRefusalsFireBeforeADocument:
    def test_itar_with_pmi_raises_itar_not_pmi(self, tmp_path):
        """D7 §6: the existing gate fires first, on the same path."""
        from kenforma.export.step import ITARViolationError
        from kenforma.runner import Classification

        part = _box_part('secret')
        part._classification = Classification.ITAR
        with pytest.raises(ITARViolationError, match='ITAR'):
            export_step(part, tmp_path / 'secret.step', pmi=True)

    def test_itar_with_pmi_does_not_create_a_file(self, tmp_path):
        from kenforma.export.step import ITARViolationError
        from kenforma.runner import Classification

        part = _box_part('secret')
        part._classification = Classification.ITAR
        out = tmp_path / 'secret.step'
        with pytest.raises(ITARViolationError):
            export_step(part, out, pmi=True)
        assert not out.exists()

    def test_config_defaults_pmi_off(self):
        assert StepExportConfig().pmi is False

    def test_pmi_true_refuses_when_the_wrapper_is_missing(
            self, tmp_path, monkeypatch):
        """No document, no file — the wrapper check is the first PMI gate."""
        monkeypatch.setattr('kenforma.export.step._occ_available',
                            lambda: True)
        monkeypatch.setattr('kenforma.export.step.geom_tolerance_available',
                            lambda: False)
        out = tmp_path / 'pmi.step'
        with pytest.raises(PMIUnavailable, match='XCAFDoc_GeomTolerance'):
            export_step(_box_part(), out, pmi=True)
        assert not out.exists()


# ── OCC: labels on the document, PMI only when asked ─────────────────────────


class TestPerFaceLabelsGoOnTheDocument:
    pytestmark = pytest.mark.occ

    def test_a_box_export_binds_its_six_names(self):
        pytest.importorskip('OCC.Core', reason='pythonocc-core required')
        from kenforma.export.step import FeatureEvaluator, _bind_active_faces

        part = _box_part()
        compound, _ = FeatureEvaluator(part).evaluate()
        bindings = _bind_active_faces(compound, part)
        assert set(bindings) >= {
            'Box.top', 'Box.bottom',
            'Box.side_0', 'Box.side_1', 'Box.side_2', 'Box.side_3',
        }
        assert all(bindings[name] for name in bindings)

    def test_caf_document_has_a_subshape_label_per_bound_face(self):
        pytest.importorskip('OCC.Core', reason='pythonocc-core required')
        from kenforma.export.step import (
            FeatureEvaluator, _xcaf_document_with_shape, _bind_active_faces,
        )

        part = _box_part()
        part.named_face('Box.top').rename('seating')
        compound, _ = FeatureEvaluator(part).evaluate()
        bindings = _bind_active_faces(compound, part)
        _doc, labels = _xcaf_document_with_shape(
            compound, part.name, part=part, bindings=bindings)
        assert 'Box.top' in labels
        assert labels['Box.top']
        assert set(labels) >= {
            'Box.top', 'Box.bottom',
            'Box.side_0', 'Box.side_1', 'Box.side_2', 'Box.side_3',
        }

    def test_default_export_writes_geometry_without_geom_tolerance(
            self, tmp_path):
        pytest.importorskip('OCC.Core', reason='pythonocc-core required')
        part = _box_with_flatness()
        path = tmp_path / 'default.step'
        result = export_step(part, path)
        assert result.success, result.errors
        text = path.read_text(errors='replace', encoding='utf-8')
        assert 'MANIFOLD_SOLID_BREP' in text
        assert 'GEOMETRIC_TOLERANCE' not in text
        assert 'FLATNESS_TOLERANCE' not in text

    def test_default_export_still_names_the_part(self, tmp_path):
        pytest.importorskip('OCC.Core', reason='pythonocc-core required')
        path = tmp_path / 'named.step'
        result = export_step(_box_part('label_box'), path)
        assert result.success, result.errors
        assert 'label_box' in path.read_text(errors='replace', encoding='utf-8')


class TestPmiTrueRefusesOrWrites:
    pytestmark = pytest.mark.occ

    def test_pmi_true_without_a_wrapper_raises_unavailable(self, tmp_path):
        pytest.importorskip('OCC.Core', reason='pythonocc-core required')
        if geom_tolerance_available():
            pytest.skip('XCAFDoc_GeomTolerance is wrapped in this pythonocc')
        part = _box_with_flatness()
        with pytest.raises(PMIUnavailable, match='XCAFDoc_GeomTolerance'):
            export_step(part, tmp_path / 'pmi.step', pmi=True)
        assert not (tmp_path / 'pmi.step').exists()

    def test_pmi_true_with_a_wrapper_writes_geometric_tolerance(
            self, tmp_path):
        pytest.importorskip('OCC.Core', reason='pythonocc-core required')
        if not geom_tolerance_available():
            pytest.skip('XCAFDoc_GeomTolerance is not wrapped')
        part = _box_with_flatness()
        path = tmp_path / 'pmi.step'
        result = export_step(part, path, pmi=True)
        assert result.success, result.errors
        text = path.read_text(errors='replace', encoding='utf-8')
        assert 'AP242' in text
        assert 'GEOMETRIC_TOLERANCE' in text or 'FLATNESS_TOLERANCE' in text

    def test_pmi_true_refuses_an_undeclared_datum(self, tmp_path):
        pytest.importorskip('OCC.Core', reason='pythonocc-core required')
        if not geom_tolerance_available():
            pytest.skip('refusal of cited letters runs after the wrapper check')
        part = _box_with_position_missing_datums()
        with pytest.raises(ValueError, match='Frame references datum'):
            export_step(part, tmp_path / 'pmi.step', pmi=True)

    def test_pmi_true_refuses_an_unbound_tolerance(self, tmp_path, monkeypatch):
        pytest.importorskip('OCC.Core', reason='pythonocc-core required')
        if not geom_tolerance_available():
            pytest.skip('unbound check runs after the wrapper check')
        import kenforma.export.step as step_mod

        part = _box_with_flatness()
        monkeypatch.setattr(step_mod, '_bind_active_faces',
                            lambda *args, **kwargs: {})
        with pytest.raises(PMIUnbound, match='Box.top'):
            export_step(part, tmp_path / 'pmi.step', pmi=True)
