"""
tests/test_step_presentation_pmi.py
===================================
First presentation-PMI writer slice: annotation plane + text point
on the same XCAF objects #711 already writes.

#711 put ``Part.dimensions`` onto ``pmi=True``. This slice hangs
``SetPlane`` / ``SetPoint`` on those objects when the wrap exists.
Missing presentation setters skip; they do not refuse the export.
Q3 is still the GeomTolerance gate. Default ``pmi=False`` stays
geometry.

What is pinned here, and why each one is a way this could go wrong
without anything failing:

- **The writer path grew presentation, not a second exporter.**
- **There is still no dimensions-only / presentation-only flag.**
- **Q3 still holds.** ``geom_tolerance_available`` is the first gate.
- **A missing wrap does not refuse.** ``presentation_available``
  returning False must not change ``pmi=True`` success.
- **When the wrap exists, the CAF object reports a plane** whose
  origin z is the 5 mm top face, not 0.005 m.
- **No DualBrep / ODA / binary DWG.** Filled-arrow draughting
  is optional ``SetPresentation``; missing wraps skip.

OCC tests skip where pythonocc-core is not installed. The source
and probe tests do not need it.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from kenforma.export.step import (
    _attach_pmi,
    _bind_active_faces,
    _xcaf_document_with_shape,
    datum_draughting_available,
    dimension_available,
    draughting_available,
    export_step,
    geom_tolerance_available,
    plus_minus_available,
    presentation_available,
    xcaf_dimension_planes,
    xcaf_dimension_presentations,
    xcaf_dimension_values,
)
from kenforma.geometry.dimension import DimensionKind
from kenforma.part import Material, Part
from kenforma.units import UnitSystem, mm


REPO_ROOT = Path(__file__).resolve().parent.parent
from kenforma.geometry.format_spec import step_export_source


def _plate(name='pres_step') -> Part:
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


def _plate_with_height() -> Part:
    part = _plate()
    part.named_face('Boss1.top').dimension(
        DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom')
    return part


class TestTheWriterPathGrewPresentation:
    def test_apply_presentation_is_on_the_pmi_path(self):
        source = step_export_source()
        assert 'def _apply_presentation(' in source
        assert 'def presentation_available(' in source
        assert 'def draughting_available(' in source
        assert 'def _apply_draughting(' in source
        assert 'def datum_draughting_available(' in source
        assert 'def _apply_datum_draughting(' in source
        assert 'def plus_minus_available(' in source
        assert 'def _apply_plus_minus(' in source
        assert 'SetPlane' in source
        assert 'SetPoint' in source
        assert 'SetPresentation' in source
        assert 'SetUpperTolValue' in source
        assert '_apply_presentation(obj, placement)' in source
        assert '_apply_draughting(obj, placement)' in source
        assert '_apply_datum_draughting(obj, placement)' in source
        assert '_apply_plus_minus(obj, getattr(dimension, \'plus_minus\', None))' in source

    def test_there_is_no_presentation_only_export_flag(self):
        source = step_export_source()
        assert 'pmi:        bool = False' in source
        assert 'presentation: bool' not in source
        assert 'dimensions: bool' not in source

    def test_q3_still_requires_the_geom_tolerance_wrapper(self):
        source = step_export_source()
        assert 'if self._config.pmi and not geom_tolerance_available()' in source
        assert 'if self._config.pmi and not presentation_available()' not in source
        assert 'if self._config.pmi and not draughting_available()' not in source
        assert 'if self._config.pmi and not datum_draughting_available()' not in source
        assert 'if self._config.pmi and not plus_minus_available()' not in source

    def test_the_3d_viewer_is_not_this_file(self):
        source = step_export_source()
        # DualBrep / CADFS stay parked. Leftover remnant notes
        # may name the park; a class, import, or call would be
        # the implementation this pin refuses.
        assert 'class DualBrep' not in source
        assert 'import DualBrep' not in source
        assert 'from DualBrep' not in source
        assert 'DualBrep(' not in source
        assert 'class CADFS' not in source
        assert 'import CADFS' not in source
        assert 'from CADFS' not in source
        assert 'CADFS(' not in source
        assert 'ODA' not in source
        assert 'AC10' not in source


class TestTheProbeDoesNotLeak:
    def test_presentation_available_returns_a_bool(self):
        assert presentation_available() in (True, False)

    def test_draughting_available_returns_a_bool(self):
        """Must not leak ClassNotWrappedError / ImportError."""
        assert draughting_available() in (True, False)

    def test_plus_minus_available_returns_a_bool(self):
        """Must not leak ClassNotWrappedError / ImportError."""
        assert plus_minus_available() in (True, False)

    def test_datum_draughting_available_returns_a_bool(self):
        """Must not leak ClassNotWrappedError / ImportError."""
        assert datum_draughting_available() in (True, False)

    def test_the_draughting_probe_catches_the_unwrapped_class(self):
        source = step_export_source()
        assert 'ClassNotWrappedError' in source
        assert 'def draughting_available(' in source
        assert 'except _pmi_unwrapped_errors():' in source
        body = source.split('def draughting_available(', 1)[1]
        body = body.split('def _face_label_value(', 1)[0]
        assert 'return False' in body
        assert 'ClassNotWrappedError' in source

    def test_a_false_probe_does_not_change_the_pmi_gate(self):
        """Missing SetPlane / SetPresentation must not become PMIUnavailable."""
        source = step_export_source()
        assert 'they do not refuse' in source or (
            'Missing wraps skip presentation' in source
            or 'skip presentation' in source
        )


class TestPmiFalseStaysGeometry:
    def test_default_export_has_no_dimensional_entities(self, tmp_path):
        pytest.importorskip('OCC.Core', reason='pythonocc-core required')
        path = tmp_path / 'geom.step'
        result = export_step(_plate_with_height(), path)
        assert result.success, result.errors
        text = path.read_text(errors='replace', encoding='utf-8')
        assert 'DIMENSIONAL_SIZE' not in text
        assert 'DIMENSIONAL_LOCATION' not in text
        assert 'GEOMETRIC_TOLERANCE' not in text


class TestPmiTrueWritesAPlane:
    def test_caf_dimension_reports_the_top_face_plane(self, tmp_path):
        pytest.importorskip('OCC.Core', reason='pythonocc-core required')
        if not geom_tolerance_available() or not dimension_available():
            pytest.skip('XCAF dimension / GeomTolerance wrapper missing')
        if not presentation_available():
            pytest.skip('DimensionObject.SetPlane / SetPoint not wrapped')

        # Inspect via a CAF reader after Write. A wrap that drops
        # presentation on the wire still has the in-memory test.
        part = _plate_with_height()
        path = tmp_path / 'pres.step'
        # Reach the in-memory document by exporting; then read back
        # planes from a CAF reader when Transfer keeps them.
        result = export_step(part, path, pmi=True)
        assert result.success, result.errors

        from OCC.Core.STEPCAFControl import STEPCAFControl_Reader
        from OCC.Core.TDocStd import TDocStd_Document
        from OCC.Core.XCAFApp import XCAFApp_Application

        app = XCAFApp_Application.GetApplication()
        doc = TDocStd_Document('MDTV-XCAF')
        app.NewDocument('MDTV-XCAF', doc)
        reader = STEPCAFControl_Reader()
        if not reader.ReadFile(str(path)):
            pytest.skip('STEPCAFControl_Reader refused the file')
        transferred = reader.Transfer(doc)
        if transferred is False:
            pytest.skip('STEPCAFControl_Reader.Transfer refused')
        planes = xcaf_dimension_planes(doc)
        if not planes:
            pytest.skip('CAF reader did not rehydrate dimension planes')
        origins = [origin for origin, _normal in planes]
        assert any(abs(origin[2] - 5.0) < 1e-6 for origin in origins), origins
        assert all(abs(origin[2] - 0.005) > 1e-4 for origin in origins), (
            'looks like metres'
        )

    def test_the_in_memory_document_gets_the_plane_before_write(self):
        """Don't depend on the CAF reader keeping presentation.

        Build the same document ``export_step`` builds and inspect
        it before ``Write``. A writer that filled SetValue but
        skipped SetPlane would still pass the STEP-text tests.
        """
        pytest.importorskip('OCC.Core', reason='pythonocc-core required')
        if not geom_tolerance_available() or not dimension_available():
            pytest.skip('XCAF dimension / GeomTolerance wrapper missing')
        if not presentation_available():
            pytest.skip('DimensionObject.SetPlane / SetPoint not wrapped')

        from kenforma.export.step import FeatureEvaluator

        part = _plate_with_height()
        compound, _shapes = FeatureEvaluator(part).evaluate()
        bindings = _bind_active_faces(compound, part)
        doc, face_labels = _xcaf_document_with_shape(
            compound, part.name, part=part, bindings=bindings)
        _attach_pmi(doc, part, face_labels)

        values = xcaf_dimension_values(doc)
        assert any(abs(value - 5.0) < 1e-6 for value in values), values
        planes = xcaf_dimension_planes(doc)
        assert planes, 'SetPlane was not applied on the CAF object'
        assert any(abs(origin[2] - 5.0) < 1e-6 for origin, _ in planes), planes
        assert all(abs(origin[2] - 0.005) > 1e-4 for origin, _ in planes), (
            'looks like metres'
        )


class TestDraughtingIsOptional:
    def test_probe_returns_false_when_set_presentation_is_not_wrapped(
            self, monkeypatch):
        """7.9.3-style ClassNotWrappedError must not leak."""
        import sys
        import types

        from kenforma.export import step

        class FakeUnwrapped(Exception):
            pass

        class BoomMeta(type):
            def __getattribute__(cls, name):
                raise FakeUnwrapped('SetPresentation not wrapped')

        class FakeDimensionObject(metaclass=BoomMeta):
            pass

        monkeypatch.setattr(
            step, '_pmi_unwrapped_errors',
            lambda: (ImportError, AttributeError, FakeUnwrapped),
        )
        xcaf_dt = types.ModuleType('OCC.Core.XCAFDimTolObjects')
        xcaf_dt.XCAFDimTolObjects_DimensionObject = FakeDimensionObject
        occ_core = types.ModuleType('OCC.Core')
        occ_core.XCAFDimTolObjects = xcaf_dt
        occ = types.ModuleType('OCC')
        occ.Core = occ_core
        monkeypatch.setitem(sys.modules, 'OCC', occ)
        monkeypatch.setitem(sys.modules, 'OCC.Core', occ_core)
        monkeypatch.setitem(
            sys.modules, 'OCC.Core.XCAFDimTolObjects', xcaf_dt)

        assert step.draughting_available() is False

    def test_probe_returns_false_when_datum_set_presentation_is_not_wrapped(
            self, monkeypatch):
        """7.9.3-style ClassNotWrappedError must not leak."""
        import sys
        import types

        from kenforma.export import step

        class FakeUnwrapped(Exception):
            pass

        class BoomMeta(type):
            def __getattribute__(cls, name):
                raise FakeUnwrapped('SetPresentation not wrapped')

        class FakeDatumObject(metaclass=BoomMeta):
            pass

        monkeypatch.setattr(
            step, '_pmi_unwrapped_errors',
            lambda: (ImportError, AttributeError, FakeUnwrapped),
        )
        xcaf_dt = types.ModuleType('OCC.Core.XCAFDimTolObjects')
        xcaf_dt.XCAFDimTolObjects_DatumObject = FakeDatumObject
        occ_core = types.ModuleType('OCC.Core')
        occ_core.XCAFDimTolObjects = xcaf_dt
        occ = types.ModuleType('OCC')
        occ.Core = occ_core
        monkeypatch.setitem(sys.modules, 'OCC', occ)
        monkeypatch.setitem(sys.modules, 'OCC.Core', occ_core)
        monkeypatch.setitem(
            sys.modules, 'OCC.Core.XCAFDimTolObjects', xcaf_dt)

        assert step.datum_draughting_available() is False

    def test_probe_returns_false_when_plus_minus_is_not_wrapped(
            self, monkeypatch):
        """7.9.3-style ClassNotWrappedError must not leak."""
        import sys
        import types

        from kenforma.export import step

        class FakeUnwrapped(Exception):
            pass

        class BoomMeta(type):
            def __getattribute__(cls, name):
                raise FakeUnwrapped('SetUpperTolValue not wrapped')

        class FakeDimensionObject(metaclass=BoomMeta):
            pass

        monkeypatch.setattr(
            step, '_pmi_unwrapped_errors',
            lambda: (ImportError, AttributeError, FakeUnwrapped),
        )
        xcaf_dt = types.ModuleType('OCC.Core.XCAFDimTolObjects')
        xcaf_dt.XCAFDimTolObjects_DimensionObject = FakeDimensionObject
        occ_core = types.ModuleType('OCC.Core')
        occ_core.XCAFDimTolObjects = xcaf_dt
        occ = types.ModuleType('OCC')
        occ.Core = occ_core
        monkeypatch.setitem(sys.modules, 'OCC', occ)
        monkeypatch.setitem(sys.modules, 'OCC.Core', occ_core)
        monkeypatch.setitem(
            sys.modules, 'OCC.Core.XCAFDimTolObjects', xcaf_dt)

        assert step.plus_minus_available() is False

    def test_in_memory_document_gets_the_shape_when_wrapped(self):
        pytest.importorskip('OCC.Core', reason='pythonocc-core required')
        if not geom_tolerance_available() or not dimension_available():
            pytest.skip('XCAF dimension / GeomTolerance wrapper missing')
        if not draughting_available():
            pytest.skip('DimensionObject.SetPresentation not wrapped')

        from kenforma.export.step import FeatureEvaluator

        part = _plate_with_height()
        compound, _shapes = FeatureEvaluator(part).evaluate()
        bindings = _bind_active_faces(compound, part)
        doc, face_labels = _xcaf_document_with_shape(
            compound, part.name, part=part, bindings=bindings)
        _attach_pmi(doc, part, face_labels)
        assert xcaf_dimension_presentations(doc) >= 1
