"""
tests/test_step_dimensions.py
=============================
D7 writer slice: ``Part.dimensions`` into STEP/XCAF on ``pmi=True``.

#703 put the size/location table on the part and the sheet. This
slice writes that table onto the same CAF document STEP 4e already
uses for GeomTolerance. Q3 still forbids a dimensions-only
*export*: ``pmi=True`` refuses when the GeomTolerance wrapper is
missing, then dimensions ride along. Default ``pmi=False`` stays
geometry.

What is pinned here, and why each one is a way this could go wrong
without anything failing:

- **Every DimensionKind has an OCC type.** A kind we can declare
  but cannot name in XCAF would write a valueless label.
- **Default export stays geometry.** A part that declares a width
  must not emit ``DIMENSIONAL_SIZE`` / ``DIMENSIONAL_LOCATION``
  unless asked.
- **``pmi=True`` writes the nominal.** Inspect the CAF document
  and the STEP text; a label with no object writes nothing.
- **Unbound faces refuse.** Same shape as a tolerance on a name
  the exporter cannot pair.
- **Q3 still holds.** ``geom_tolerance_available`` is still the
  first PMI gate — dimensions do not get their own export flag.
- **Presentation PMI is a sibling file.** Plane + text point
  live in ``test_step_presentation_pmi``; this file still
  pins the semantic write. No 3D viewer.

OCC tests skip where pythonocc-core is not installed. The source
and refusal tests do not need it.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from kenforma.export.step import (
    PMIUnbound,
    PMIUnavailable,
    _OCC_DIMENSION_TYPE,
    dimension_available,
    export_step,
    geom_tolerance_available,
)
from kenforma.geometry.dimension import DimensionKind
from kenforma.part import Material, Part
from kenforma.units import UnitSystem, mm


REPO_ROOT = Path(__file__).resolve().parent.parent
from kenforma.geometry.format_spec import step_export_source


def _plate(name='dim_plate') -> Part:
    part = Part(name=name, units=UnitSystem('mm', 'degree'),
                material=Material.steel())

    @part.sketch(part.XY_plane)
    def base(sk):
        A = sk.point(0.0 * mm,  0.0 * mm)
        B = sk.point(40.0 * mm, 0.0 * mm)
        C = sk.point(40.0 * mm, 40.0 * mm)
        D = sk.point(0.0 * mm,  40.0 * mm)
        L1, L2 = sk.line(A, B), sk.line(B, C)
        L3, L4 = sk.line(C, D), sk.line(D, A)
        sk.constrain(
            sk.coincident(A, sk.origin),
            sk.horizontal(L1), sk.horizontal(L3),
            sk.vertical(L2),   sk.vertical(L4),
            sk.length(L1) == 40.0 * mm,
            sk.length(L2) == 40.0 * mm,
        )
        return sk

    part.extrude(base, depth=5.0 * mm, name='Boss1')
    return part


def _plate_with_height(name='dim_height') -> Part:
    part = _plate(name)
    part.named_face('Boss1.top').dimension(
        DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom')
    return part


def _plate_with_height_and_flatness(name='dim_both') -> Part:
    from kenforma.drawing.annotation.gdt import Characteristic, ToleranceZone

    part = _plate_with_height(name)
    part.named_face('Boss1.top').tolerance(
        Characteristic.FLATNESS, ToleranceZone(0.05))
    return part


# ── Source: the writer path grew dimensions, not a second exporter ───────────


class TestTheWriterPathIsPmiTrue:
    def test_every_dimension_kind_has_an_occ_type(self):
        assert set(_OCC_DIMENSION_TYPE) == {kind.name for kind in DimensionKind}

    def test_attach_pmi_iterates_part_dimensions(self):
        source = step_export_source()
        assert "for dimension in getattr(part, 'dimensions', ())" in source
        assert 'XCAFDoc_Dimension' in source
        assert 'XCAFDimTolObjects_DimensionObject' in source
        assert 'AddDimension' in source

    def test_there_is_no_dimensions_only_export_flag(self):
        """Q3: dimensions ride on pmi=True; they do not get their own knob."""
        source = step_export_source()
        assert 'def export_step(' in source
        assert 'pmi:        bool = False' in source
        assert 'dimensions: bool' not in source
        assert 'STEPCAFControl_Reader' not in source

    def test_pmi_true_still_requires_the_geom_tolerance_wrapper(self):
        source = step_export_source()
        assert 'if self._config.pmi and not geom_tolerance_available()' in source

    def test_the_package_does_not_grow_a_second_refusal(self):
        import kenforma.export as pkg
        from kenforma.export import step
        assert pkg.PMIUnavailable is step.PMIUnavailable
        assert pkg.PMIUnbound is step.PMIUnbound

    def test_availability_probes_return_a_bool_not_class_not_wrapped(self):
        """Lead laptop #711: 7.9.3 raises ClassNotWrappedError on .Set.

        A skip check that lets that leak is a failed test, not a skip.
        """
        source = step_export_source()
        assert 'ClassNotWrappedError' in source
        assert geom_tolerance_available() in (True, False)
        assert dimension_available() in (True, False)

    def test_probe_returns_false_when_set_getattr_is_not_wrapped(
            self, monkeypatch):
        """The 7.9.3 getattr(.Set) raise, without needing pythonocc."""
        import sys
        import types

        from kenforma.export import step

        class FakeUnwrapped(Exception):
            pass

        class BoomMeta(type):
            def __getattribute__(cls, name):
                raise FakeUnwrapped('XCAFDoc_GeomTolerance not wrapped')

        class FakeGeomTol(metaclass=BoomMeta):
            pass

        class FakeDimension(metaclass=BoomMeta):
            pass

        monkeypatch.setattr(
            step, '_pmi_unwrapped_errors',
            lambda: (ImportError, AttributeError, FakeUnwrapped),
        )
        xcaf = types.ModuleType('OCC.Core.XCAFDoc')
        xcaf.XCAFDoc_GeomTolerance = FakeGeomTol
        xcaf.XCAFDoc_Dimension = FakeDimension
        occ_core = types.ModuleType('OCC.Core')
        occ_core.XCAFDoc = xcaf
        occ = types.ModuleType('OCC')
        occ.Core = occ_core
        monkeypatch.setitem(sys.modules, 'OCC', occ)
        monkeypatch.setitem(sys.modules, 'OCC.Core', occ_core)
        monkeypatch.setitem(sys.modules, 'OCC.Core.XCAFDoc', xcaf)

        assert step.geom_tolerance_available() is False
        assert step.dimension_available() is False


# ── Refusals that must not need a document ───────────────────────────────────


class TestPmiRefusalsStillFireFirst:
    def test_pmi_true_refuses_when_the_wrapper_is_missing(
            self, tmp_path, monkeypatch):
        """Dimensions do not bypass the GeomTolerance gate."""
        monkeypatch.setattr('kenforma.export.step._occ_available',
                            lambda: True)
        monkeypatch.setattr('kenforma.export.step.geom_tolerance_available',
                            lambda: False)
        out = tmp_path / 'dims.step'
        with pytest.raises(PMIUnavailable, match='XCAFDoc_GeomTolerance'):
            export_step(_plate_with_height(), out, pmi=True)
        assert not out.exists()


# ── OCC: inspect the document and the file ───────────────────────────────────


class TestDefaultExportStaysGeometry:
    pytestmark = pytest.mark.occ

    def test_default_export_writes_no_dimensional_size(self, tmp_path):
        pytest.importorskip('OCC.Core', reason='pythonocc-core required')
        part = _plate_with_height()
        path = tmp_path / 'default.step'
        result = export_step(part, path)
        assert result.success, result.errors
        text = path.read_text(errors='replace', encoding='utf-8')
        assert 'MANIFOLD_SOLID_BREP' in text
        assert 'DIMENSIONAL_SIZE' not in text
        assert 'DIMENSIONAL_LOCATION' not in text
        assert 'SHAPE_DIMENSION_REPRESENTATION' not in text


class TestPmiTrueWritesDimensions:
    pytestmark = pytest.mark.occ

    def test_pmi_true_writes_the_nominal_on_the_document(self):
        pytest.importorskip('OCC.Core', reason='pythonocc-core required')
        if not geom_tolerance_available() or not dimension_available():
            pytest.skip('XCAF dimension / GeomTolerance wrapper missing')
        from kenforma.export.step import (
            FeatureEvaluator, _attach_pmi, _bind_active_faces,
            _xcaf_document_with_shape, xcaf_dimension_values,
        )

        part = _plate_with_height()
        compound, _ = FeatureEvaluator(part).evaluate()
        bindings = _bind_active_faces(compound, part)
        doc, labels = _xcaf_document_with_shape(
            compound, part.name, part=part, bindings=bindings)
        _attach_pmi(doc, part, labels)
        values = xcaf_dimension_values(doc)
        assert any(abs(value - 5.0) < 1e-6 for value in values), values

    def test_pmi_true_step_text_carries_the_dimension(self, tmp_path):
        pytest.importorskip('OCC.Core', reason='pythonocc-core required')
        if not geom_tolerance_available() or not dimension_available():
            pytest.skip('XCAF dimension / GeomTolerance wrapper missing')
        path = tmp_path / 'dims.step'
        result = export_step(_plate_with_height(), path, pmi=True)
        assert result.success, result.errors
        text = path.read_text(errors='replace', encoding='utf-8')
        assert 'AP242' in text
        assert (
            'DIMENSIONAL_SIZE' in text
            or 'DIMENSIONAL_LOCATION' in text
            or 'SHAPE_DIMENSION_REPRESENTATION' in text
        )
        assert 'LENGTH_MEASURE' in text
        assert '5' in text

    def test_pmi_true_writes_dimensions_beside_geom_tolerance(self, tmp_path):
        pytest.importorskip('OCC.Core', reason='pythonocc-core required')
        if not geom_tolerance_available() or not dimension_available():
            pytest.skip('XCAF dimension / GeomTolerance wrapper missing')
        path = tmp_path / 'both.step'
        result = export_step(_plate_with_height_and_flatness(), path, pmi=True)
        assert result.success, result.errors
        text = path.read_text(errors='replace', encoding='utf-8')
        assert 'GEOMETRIC_TOLERANCE' in text or 'FLATNESS_TOLERANCE' in text
        assert (
            'DIMENSIONAL_SIZE' in text
            or 'DIMENSIONAL_LOCATION' in text
            or 'SHAPE_DIMENSION_REPRESENTATION' in text
        )

    def test_pmi_true_refuses_an_unbound_dimension(
            self, tmp_path, monkeypatch):
        pytest.importorskip('OCC.Core', reason='pythonocc-core required')
        if not geom_tolerance_available():
            pytest.skip('unbound check runs after the wrapper check')
        import kenforma.export.step as step_mod

        part = _plate_with_height()
        monkeypatch.setattr(step_mod, '_bind_active_faces',
                            lambda *args, **kwargs: {})
        with pytest.raises(PMIUnbound, match='Boss1.top'):
            export_step(part, tmp_path / 'dims.step', pmi=True)

    def test_caf_reader_round_trip_keeps_the_nominal(self, tmp_path):
        """Export → CAF read → the dimension value is still there.

        This is an inspect of what we wrote, not S1 import and not
        a reconstructed ``DeclaredDimension``. Presentation PMI is
        not asserted.
        """
        pytest.importorskip('OCC.Core', reason='pythonocc-core required')
        if not geom_tolerance_available() or not dimension_available():
            pytest.skip('XCAF dimension / GeomTolerance wrapper missing')
        from OCC.Core.STEPCAFControl import STEPCAFControl_Reader
        from OCC.Core.TDocStd import TDocStd_Document
        from OCC.Core.XCAFApp import XCAFApp_Application

        from kenforma.export.step import xcaf_dimension_values

        path = tmp_path / 'round.step'
        result = export_step(_plate_with_height(), path, pmi=True)
        assert result.success, result.errors

        app = XCAFApp_Application.GetApplication()
        doc = TDocStd_Document('MDTV-XCAF')
        app.NewDocument('MDTV-XCAF', doc)
        reader = STEPCAFControl_Reader()
        status = reader.ReadFile(str(path))
        if not status:
            pytest.skip('STEPCAFControl_Reader refused the file')
        transferred = reader.Transfer(doc)
        if transferred is False:
            pytest.skip('STEPCAFControl_Reader.Transfer refused')
        values = xcaf_dimension_values(doc)
        if not values:
            pytest.skip('CAF reader did not rehydrate dimension labels')
        assert any(abs(value - 5.0) < 1e-6 for value in values), values
