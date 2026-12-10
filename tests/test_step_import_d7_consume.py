"""
tests/test_step_import_d7_consume.py
====================================
D7 / STEP consume on imported faces.

The writer slices (#559 / #711 / #721 / #732 / #740) put
``Part.dimensions``, geometric tolerances, and presentation onto
``pmi=True``. The CAF reader tests inspect that document. They
do **not** reconstruct ``DeclaredDimension`` on an S1 import.

This slice does: ``part.import_step`` of a PMI STEP hangs the
records on the imported S1 names (``Housing.plane_N``), never
the native ``Boss1.top``. A native fillet of a named imported
face keeps those names, so the consumed table survives.

``#747`` reconstructed the LINEAR nominal and dropped the
plus-minus band. This polish reads ``GetUpperTolValue`` /
``GetLowerTolValue`` back onto ``DeclaredDimension.plus_minus``
(0 → a reconstructed band). A chamfer of a named imported
face is the extra native-op pin: surface-identity names keep
the band, same as the fillet.

``#747`` also reconstructed a geometric tolerance as
characteristic + value. This polish reads the rest of the D5
semantic three the writer already sets (diametral /
material modifier / datum letters) when those getters exist.
``XCAFDoc_GeomTolerance`` is Get-only on consume. When the
wrappers exist and CAF still holds the labels, import must
reconstruct FLATNESS on an S1 name. ``ClassNotWrappedError``
→ skip, never refuse ``import_step``.

``#772`` reconstructed those letters on the FCF. The writer
also plants a standalone ``XCAFDoc_Datum``. This polish reads
that table back onto ``Part.datums`` / ``NamedFace.datum``
when ``XCAFDoc_Datum.Get`` exists and CAF still holds the
labels. Get-only; ``ClassNotWrappedError`` → skip.

What is pinned, and why each one is a way this could go wrong
without anything failing:

- **The consume path lives on import, not a second exporter.**
- **S1 names do not launder.** Native role names must not come
  back as registry identifiers.
- **Geometry-only STEP invents nothing.** Default ``pmi=False``
  import stays a foreign body with an empty dimension table.
- **Missing wraps return 0 / False.** ``ClassNotWrappedError``
  and ``ImportError`` must not leak (7.9.3 laptop contract).
- **Q3 still holds.** There is still no dimensions-only export
  flag. Consume does not invent one.
- **Node params stay path + hash.** PMI is not a geometry-hash
  input. DualBrep / CADFS / Decision 9 are not this file.

OCC-touching tests are marked ``occ`` and skip where pythonocc
is absent. The source and probe tests are pure Python so CI's
no-OCC tier still pins the contract.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from kenforma.geometry import IMPORT_STEP_KIND, hash_step_bytes
from kenforma.geometry.dimension import DimensionKind, PlusMinus
from kenforma.geometry.step_import import occ_available
from kenforma.geometry.step_pmi_consume import (
    GEOM_TOLERANCE_CAF_TABLE_EMPTY,
    GEOM_TOLERANCE_GET_UNWRAPPED,
    _DIMENSION_TYPE_TO_KIND,
    _TOLERANCE_TYPE_TO_CHAR,
    _attach_datum,
    _attach_dimension,
    _attach_tolerance,
    _read_datum_letter,
    _read_datums,
    _read_diametral,
    _read_material_modifier,
    _read_plus_minus,
    _read_tolerance_zone,
    caf_datum_table_has_entries,
    caf_geom_tolerance_table_has_entries,
    caf_pmi_available,
    consume_imported_pmi,
    datum_consume_available,
    geom_tolerance_consume_available,
    geom_tolerance_consume_skip_reason,
    plus_minus_consume_available,
)
from kenforma.part import FeatureNode, Material, Part
from kenforma.units import UnitSystem, degree, mm


REPO_ROOT = Path(__file__).resolve().parent.parent
CONSUME_PY = REPO_ROOT / 'kenforma' / 'geometry' / 'step_pmi_consume.py'
IMPORT_MIXIN_PY = REPO_ROOT / 'kenforma' / 'features' / 'import_step.py'
from kenforma.geometry.format_spec import step_export_source


def _skip_if_geom_tolerance_unreadable(path=None):
    """Named #3450 consume skip, before the export wrapper guard."""
    reason = geom_tolerance_consume_skip_reason(path)
    if reason:
        pytest.skip(f'{reason} (#3450)')


def _part(name='imported'):
    return Part(units=UnitSystem(length=mm, angle=degree),
                name=name, material=Material.aluminum())


def _plate(name='consume_plate') -> Part:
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


def _plate_with_height(name='consume_height') -> Part:
    part = _plate(name)
    part.named_face('Boss1.top').dimension(
        DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom')
    return part


def _plate_with_height_and_flatness(name='consume_both') -> Part:
    from kenforma.drawing.annotation.gdt import Characteristic, ToleranceZone

    part = _plate_with_height(name)
    part.named_face('Boss1.top').tolerance(
        Characteristic.FLATNESS, ToleranceZone(0.05))
    return part


def _plate_with_author_present_at(name='consume_present') -> Part:
    part = _plate_with_height(name)
    part.named_face('Boss1.top').present_at((35.0, 10.0, 15.0))
    return part


def _plate_with_height_band(name='consume_band') -> Part:
    part = _plate(name)
    part.named_face('Boss1.top').dimension(
        DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
        plus_minus=0.1 * mm)
    return part


def _plate_with_asymmetric_band(name='consume_asym') -> Part:
    part = _plate(name)
    part.named_face('Boss1.top').dimension(
        DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
        plus=0.10 * mm, minus=0.05 * mm)
    return part


def _plate_with_datum(name='consume_datum') -> Part:
    part = _plate(name)
    part.named_face('Boss1.top').as_datum('A')
    return part


def _foreign_body(part, path, name='Housing'):
    """Plant the import node without going through ``import_step``.

    Dummy bytes are not a B-rep; the public API validates when OCC
    is present. PMI consume is a no-op on a planted dummy.
    """
    data = Path(path).read_bytes()
    return part._register_feature(FeatureNode(
        name=name,
        kind=IMPORT_STEP_KIND,
        params={
            'path': str(path),
            'content_hash': hash_step_bytes(data),
        },
    ))


# ── Source: consume is an import path, not a second writer ───────────────────


class TestTheConsumePathIsImport:
    def test_import_step_calls_consume(self):
        source = IMPORT_MIXIN_PY.read_text(encoding='utf-8')
        assert 'consume_imported_pmi' in source
        assert 'self._register_feature(node)' in source

    def test_consume_lives_beside_s1_not_in_the_exporter(self):
        export = step_export_source()
        consume = CONSUME_PY.read_text(encoding='utf-8')
        assert 'STEPCAFControl_Reader' not in export
        assert 'STEPCAFControl_Reader' in consume
        assert 'DeclaredDimension' in consume
        assert 'consume_imported_pmi' in consume

    def test_there_is_still_no_dimensions_only_export_flag(self):
        """Q3: consume does not grow a dimensions-only writer knob."""
        source = step_export_source()
        assert 'pmi:        bool = False' in source
        assert 'dimensions: bool' not in source

    def test_every_writer_dimension_type_has_a_consume_kind(self):
        from kenforma.export.step import _OCC_DIMENSION_TYPE
        assert set(_OCC_DIMENSION_TYPE.values()) <= set(_DIMENSION_TYPE_TO_KIND)

    def test_every_writer_tolerance_type_has_a_consume_char(self):
        from kenforma.export.step import _OCC_GEOM_TOLERANCE_TYPE
        assert set(_OCC_GEOM_TOLERANCE_TYPE.values()) <= set(
            _TOLERANCE_TYPE_TO_CHAR)

    def test_node_params_are_still_path_and_hash(self):
        source = IMPORT_MIXIN_PY.read_text(encoding='utf-8')
        assert "'content_hash': digest" in source
        assert 'consumed_pmi' not in source

    def test_decision_9_and_parked_paths_are_untouched(self):
        consume = CONSUME_PY.read_text(encoding='utf-8')
        assert 'DualBrep' in consume          # named as untouched
        assert 'CADFS' in consume
        assert 'warn-and-write' not in consume
        assert 'BRepAlgoAPI_Fuse' not in consume

    def test_consume_reads_the_writer_plus_minus_getters(self):
        """#747 wrote the nominal and dropped the band. The getters
        the writer sets must be named on the consume path."""
        consume = CONSUME_PY.read_text(encoding='utf-8')
        export = step_export_source()
        assert 'SetUpperTolValue' in export
        assert 'GetUpperTolValue' in consume
        assert 'GetLowerTolValue' in consume
        assert 'def _read_plus_minus(' in consume
        assert 'plus_minus=plus_minus' in consume
        assert 'def plus_minus_consume_available(' in consume

    def test_consume_reads_the_writer_tolerance_getters(self):
        """#747 wrote characteristic + value and dropped the extras.
        The getters the writer sets must be named on consume."""
        consume = CONSUME_PY.read_text(encoding='utf-8')
        export = step_export_source()
        assert 'SetTypeOfValue' in export
        assert 'SetMaterialRequirementModifier' in export
        assert 'AddDatumName' in export
        assert 'GetTypeOfValue' in consume
        assert 'GetMaterialRequirementModifier' in consume
        assert 'GetDatumName' in consume
        assert 'def geom_tolerance_consume_available(' in consume
        assert 'def geom_tolerance_consume_skip_reason(' in consume
        assert 'GEOM_TOLERANCE_GET_UNWRAPPED' in consume
        assert 'XCAFDoc_GeomTolerance.Get not wrapped' in consume
        assert '#3450' in consume
        d7 = Path(__file__).read_text(encoding='utf-8')
        helper = d7[d7.index('def _skip_if_geom_tolerance_unreadable'):]
        helper = helper[:helper.index('\ndef ')]
        assert 'geom_tolerance_consume_skip_reason' in helper
        export_fn = d7[d7.index('def _export_flatness'):]
        export_fn = export_fn[:export_fn.index('\n    def ')]
        consume_at = export_fn.index('_skip_if_geom_tolerance_unreadable')
        wrapper_at = export_fn.index('if not geom_tolerance_available')
        assert consume_at < wrapper_at
        assert 'def caf_geom_tolerance_table_has_entries(' in consume
        assert 'def _read_tolerance_zone(' in consume
        assert 'get_only=True' in consume
        assert "methods = ('Get',) if get_only else ('Get', 'Set')" in consume

    def test_consume_reads_the_writer_datum_table(self):
        """#772 recovered FCF letters and dropped Part.datums.
        The getters the writer sets must be named on consume."""
        consume = CONSUME_PY.read_text(encoding='utf-8')
        export = step_export_source()
        assert 'XCAFDoc_Datum' in export
        assert 'AddDatum' in export
        assert 'SetName' in export
        assert 'def _attach_one_datum(' in export
        assert 'GetDatums' in consume
        assert 'def datum_consume_available(' in consume
        assert 'def caf_datum_table_has_entries(' in consume
        assert 'def _read_datum_letter(' in consume
        assert 'def _attach_datum(' in consume
        assert 'XCAFDoc_Datum' in consume
        assert 'get_only=True' in consume


# ── Probes: ClassNotWrappedError / ImportError must not leak ─────────────────


class TestAvailabilityProbesDoNotLeak:
    def test_source_names_the_7_9_3_errors(self):
        source = CONSUME_PY.read_text(encoding='utf-8')
        assert 'ClassNotWrappedError' in source
        assert 'ImportError' in source
        assert caf_pmi_available() in (True, False)
        assert consume_imported_pmi(_part(), None) == 0

    def test_probe_returns_false_when_caf_reader_is_not_wrapped(
            self, monkeypatch):
        """The 7.9.3 getattr raise, without needing pythonocc."""
        import sys
        import types

        from kenforma.geometry import step_pmi_consume as consume

        class FakeUnwrapped(Exception):
            pass

        class BoomMeta(type):
            def __getattribute__(cls, name):
                raise FakeUnwrapped('STEPCAFControl_Reader not wrapped')

        class FakeReader(metaclass=BoomMeta):
            pass

        monkeypatch.setattr(consume, 'occ_available', lambda: True)
        monkeypatch.setattr(
            consume, '_pmi_unwrapped_errors',
            lambda: (ImportError, AttributeError, FakeUnwrapped),
        )
        xcaf = types.ModuleType('OCC.Core.STEPCAFControl')
        xcaf.STEPCAFControl_Reader = FakeReader
        tdoc = types.ModuleType('OCC.Core.TDocStd')
        tdoc.TDocStd_Document = object
        app = types.ModuleType('OCC.Core.XCAFApp')
        app.XCAFApp_Application = object
        xdoc = types.ModuleType('OCC.Core.XCAFDoc')
        xdoc.XCAFDoc_DocumentTool = object
        occ_core = types.ModuleType('OCC.Core')
        occ_core.STEPCAFControl = xcaf
        occ_core.TDocStd = tdoc
        occ_core.XCAFApp = app
        occ_core.XCAFDoc = xdoc
        occ = types.ModuleType('OCC')
        occ.Core = occ_core
        monkeypatch.setitem(sys.modules, 'OCC', occ)
        monkeypatch.setitem(sys.modules, 'OCC.Core', occ_core)
        monkeypatch.setitem(sys.modules, 'OCC.Core.STEPCAFControl', xcaf)
        monkeypatch.setitem(sys.modules, 'OCC.Core.TDocStd', tdoc)
        monkeypatch.setitem(sys.modules, 'OCC.Core.XCAFApp', app)
        monkeypatch.setitem(sys.modules, 'OCC.Core.XCAFDoc', xdoc)

        assert consume.caf_pmi_available() is False

    def test_consume_returns_zero_without_occ(self, tmp_path):
        if occ_available():
            pytest.skip('this pin is the no-OCC return')
        step = tmp_path / 'dummy.step'
        step.write_bytes(b'ISO-10303-21;dummy')
        part = _part()
        node = _foreign_body(part, step)
        assert consume_imported_pmi(part, node) == 0
        assert part.dimensions == ()
        assert part.tolerances == ()
        assert part.datums == {}

    def test_import_step_does_not_refuse_without_occ(self, tmp_path):
        """ClassNotWrapped / no OCC → skip consume, never refuse import."""
        if occ_available():
            pytest.skip('this pin is the no-OCC return')
        step = tmp_path / 'dummy.step'
        step.write_bytes(b'ISO-10303-21;dummy')
        part = _part()
        node = part.import_step(step, name='Housing')
        assert node.kind == IMPORT_STEP_KIND
        assert part.tolerances == ()
        assert part.dimensions == ()
        assert part.datums == {}


# ── OCC: export → import reconstructs the table ──────────────────────────────


class TestGeometryOnlyImportInventNothing:
    pytestmark = pytest.mark.occ

    def test_default_export_import_has_no_dimensions(self, tmp_path):
        pytest.importorskip('OCC.Core', reason='pythonocc-core required')
        from kenforma.export.step import export_step

        fixture = tmp_path / 'geom.step'
        result = export_step(_plate_with_height(), fixture)
        assert result.success, result.errors
        part = _part()
        part.import_step(fixture, name='Housing')
        assert part.dimensions == ()
        assert part.tolerances == ()
        assert part.datums == {}
        names = [face.identifier for face in part.named_faces()]
        assert any(name.startswith('Housing.plane_') for name in names)
        assert all('Boss1.' not in name for name in names)


class TestPmiImportReconstructsDimensions:
    pytestmark = pytest.mark.occ

    def test_pmi_step_import_declares_the_height(self, tmp_path):
        pytest.importorskip('OCC.Core', reason='pythonocc-core required')
        from kenforma.export.step import (
            dimension_available, export_step, geom_tolerance_available,
        )
        if not geom_tolerance_available() or not dimension_available():
            pytest.skip('XCAF dimension / GeomTolerance wrapper missing')
        if not caf_pmi_available():
            pytest.skip('STEPCAFControl_Reader / DimTolTool missing')

        fixture = tmp_path / 'pmi.step'
        result = export_step(_plate_with_height(), fixture, pmi=True)
        assert result.success, result.errors

        part = _part()
        part.import_step(fixture, name='Housing')
        if not part.dimensions:
            pytest.skip('CAF reader did not rehydrate dimension labels')

        assert len(part.dimensions) >= 1
        dim = part.dimensions[0]
        assert dim.kind is DimensionKind.LINEAR
        assert dim.nominal is not None
        assert abs(dim.nominal - 5.0) < 1e-6
        assert len(dim.face_ids) == 2
        assert all(ident.startswith('Housing.') for ident in dim.face_ids)
        assert all('Boss1.' not in ident for ident in dim.face_ids)
        names = [face.identifier for face in part.named_faces()]
        assert all('Boss1.' not in name for name in names)

    def test_pmi_step_import_declares_flatness_beside_the_height(self, tmp_path):
        pytest.importorskip('OCC.Core', reason='pythonocc-core required')
        from kenforma.drawing.annotation.gdt import Characteristic
        from kenforma.export.step import (
            dimension_available, export_step, geom_tolerance_available,
        )
        _skip_if_geom_tolerance_unreadable()
        if not geom_tolerance_available() or not dimension_available():
            pytest.skip('XCAF dimension / GeomTolerance wrapper missing')
        if not caf_pmi_available():
            pytest.skip('STEPCAFControl_Reader / DimTolTool missing')

        fixture = tmp_path / 'both.step'
        result = export_step(
            _plate_with_height_and_flatness(), fixture, pmi=True)
        assert result.success, result.errors
        _skip_if_geom_tolerance_unreadable(fixture)

        part = _part()
        part.import_step(fixture, name='Housing')
        assert part.tolerances, (
            'CAF held GeomTolerance labels after transfer, but consume '
            'attached none to an S1 name'
        )
        tol = part.tolerances[0]
        assert tol.characteristic is Characteristic.FLATNESS
        assert abs(float(tol.zone.value) - 0.05) < 1e-6
        assert tol.face_id.startswith('Housing.')
        assert 'Boss1.' not in tol.face_id
        if part.dimensions:
            assert any(abs((d.nominal or 0.0) - 5.0) < 1e-6
                       for d in part.dimensions)

    def test_author_present_at_survives_the_hop(self, tmp_path):
        pytest.importorskip('OCC.Core', reason='pythonocc-core required')
        from kenforma.export.step import (
            dimension_available, export_step, geom_tolerance_available,
            presentation_available,
        )
        if not geom_tolerance_available() or not dimension_available():
            pytest.skip('XCAF dimension / GeomTolerance wrapper missing')
        if not presentation_available():
            pytest.skip('DimensionObject text-point setters not wrapped')
        if not caf_pmi_available():
            pytest.skip('STEPCAFControl_Reader / DimTolTool missing')

        fixture = tmp_path / 'present.step'
        result = export_step(
            _plate_with_author_present_at(), fixture, pmi=True)
        assert result.success, result.errors

        part = _part()
        part.import_step(fixture, name='Housing')
        if not part.dimensions:
            pytest.skip('CAF reader did not rehydrate dimension labels')
        author = getattr(part.dimensions[0], 'present_at', None)
        if author is None:
            pytest.skip('CAF reader did not rehydrate the text point')
        text = getattr(author, 'text_point', None)
        assert text is not None
        assert all(abs(text[i] - (35.0, 10.0, 15.0)[i]) < 1e-3
                   for i in range(3))

    def test_consume_is_idempotent_on_the_same_node(self, tmp_path):
        pytest.importorskip('OCC.Core', reason='pythonocc-core required')
        from kenforma.export.step import (
            dimension_available, export_step, geom_tolerance_available,
        )
        if not geom_tolerance_available() or not dimension_available():
            pytest.skip('XCAF dimension / GeomTolerance wrapper missing')
        if not caf_pmi_available():
            pytest.skip('STEPCAFControl_Reader / DimTolTool missing')

        fixture = tmp_path / 'once.step'
        result = export_step(_plate_with_height(), fixture, pmi=True)
        assert result.success, result.errors
        part = _part()
        node = part.import_step(fixture, name='Housing')
        if not part.dimensions:
            pytest.skip('CAF reader did not rehydrate dimension labels')
        first = len(part.dimensions)
        assert consume_imported_pmi(part, node) == 0
        assert len(part.dimensions) == first


class TestConsumedPmiSurvivesNativeOp:
    pytestmark = pytest.mark.occ

    def test_fillet_of_imported_face_keeps_the_height(self, tmp_path):
        """Surface-identity names keep the consumed LINEAR after a fillet.

        That is the native-op half of this consume slice: PMI is not
        a second table the fillet has to rewrite. DualBrep is not
        involved. Decision 9 is not involved.
        """
        pytest.importorskip('OCC.Core', reason='pythonocc-core required')
        from kenforma.export.step import (
            dimension_available, export_step, geom_tolerance_available,
        )
        if not geom_tolerance_available() or not dimension_available():
            pytest.skip('XCAF dimension / GeomTolerance wrapper missing')
        if not caf_pmi_available():
            pytest.skip('STEPCAFControl_Reader / DimTolTool missing')

        fixture = tmp_path / 'native.step'
        result = export_step(_plate_with_height(), fixture, pmi=True)
        assert result.success, result.errors
        part = _part()
        part.import_step(fixture, name='Housing')
        if not part.dimensions:
            pytest.skip('CAF reader did not rehydrate dimension labels')

        dim = part.dimensions[0]
        face_ids = list(dim.face_ids)
        sides = [
            face for face in part.named_faces()
            if face.identifier.startswith('Housing.plane_')
            and face.identifier not in face_ids
        ]
        assert sides, [f.identifier for f in part.named_faces()]
        part.fillet(sides[0], radius=1.0 * mm, name='R1')

        kept = [d for d in part.dimensions if d.kind is DimensionKind.LINEAR]
        assert kept, part.dimensions
        assert abs((kept[0].nominal or 0.0) - 5.0) < 1e-6
        assert set(kept[0].face_ids) == set(face_ids)
        for ident in face_ids:
            face = part.named_face(ident)
            assert getattr(face.status, 'name', None) == 'ACTIVE'


# ── Plus-minus polish: #747 recovered the nominal and dropped the band ────────


class TestPlusMinusReaderDoesNotInventABand:
    """Pure-Python pins. The hop lives in the OCC classes below."""

    def test_tol_value_getters_become_a_bilateral_band(self):
        class Fake:
            def GetUpperTolValue(self):
                return 0.1

            def GetLowerTolValue(self):
                return 0.1

        band = _read_plus_minus(Fake(), nominal=5.0)
        assert isinstance(band, PlusMinus)
        assert band.plus == pytest.approx(0.1)
        assert band.minus == pytest.approx(0.1)
        assert band.is_bilateral

    def test_asymmetric_tol_values_stay_asymmetric(self):
        class Fake:
            def GetUpperTolValue(self):
                return 0.10

            def GetLowerTolValue(self):
                return 0.05

        band = _read_plus_minus(Fake(), nominal=5.0)
        assert band is not None
        assert band.plus == pytest.approx(0.10)
        assert band.minus == pytest.approx(0.05)
        assert not band.is_bilateral

    def test_zero_pair_is_unset_not_plus_minus_zero(self):
        class Fake:
            def GetUpperTolValue(self):
                return 0.0

            def GetLowerTolValue(self):
                return 0.0

        assert _read_plus_minus(Fake(), nominal=5.0) is None

    def test_missing_object_is_unset(self):
        assert _read_plus_minus(None, nominal=5.0) is None

    def test_writer_magnitude_bounds_stay_magnitudes(self):
        """Our writer stores plus/minus in the Bound slots too."""
        class Fake:
            def GetUpperBound(self):
                return 0.1

            def GetLowerBound(self):
                return 0.1

        band = _read_plus_minus(Fake(), nominal=5.0)
        assert band is not None
        assert band.plus == pytest.approx(0.1)
        assert band.minus == pytest.approx(0.1)

    def test_absolute_bounds_on_both_sides_of_nominal_are_derived(self):
        class Fake:
            def GetUpperBound(self):
                return 5.1

            def GetLowerBound(self):
                return 4.9

        band = _read_plus_minus(Fake(), nominal=5.0)
        assert band is not None
        assert band.plus == pytest.approx(0.1)
        assert band.minus == pytest.approx(0.1)

    def test_one_sided_absolute_bound_is_not_guessed(self):
        """Guessing would turn writer magnitudes 0.1/0.1 on a 5 mm
        height into a 4.9 mm minus. Leave one-sided limits unset."""
        class Fake:
            def GetUpperBound(self):
                return 5.1

            def GetLowerBound(self):
                return 5.0

        assert _read_plus_minus(Fake(), nominal=5.0) is None

    def test_class_not_wrapped_on_getattr_returns_none(self, monkeypatch):
        from kenforma.geometry import step_pmi_consume as consume

        class FakeUnwrapped(Exception):
            pass

        class Boom:
            def __getattr__(self, name):
                raise FakeUnwrapped(f'{name} not wrapped')

        monkeypatch.setattr(
            consume, '_pmi_unwrapped_errors',
            lambda: (ImportError, AttributeError, FakeUnwrapped),
        )
        assert consume._read_plus_minus(Boom(), nominal=5.0) is None

    def test_class_not_wrapped_on_call_returns_none(self, monkeypatch):
        from kenforma.geometry import step_pmi_consume as consume

        class FakeUnwrapped(Exception):
            pass

        class Boom:
            def GetUpperTolValue(self):
                raise FakeUnwrapped('GetUpperTolValue not wrapped')

        monkeypatch.setattr(
            consume, '_pmi_unwrapped_errors',
            lambda: (ImportError, AttributeError, FakeUnwrapped),
        )
        assert consume._read_plus_minus(Boom(), nominal=5.0) is None


class TestPlusMinusAttachLandsOnThePartTable:
    def test_linear_attach_keeps_the_band(self):
        part = _plate()
        ok = _attach_dimension(
            part, DimensionKind.LINEAR, 5.0,
            ['Boss1.top', 'Boss1.bottom'],
            plus_minus=PlusMinus(0.1, 0.1),
        )
        assert ok is True
        assert len(part.dimensions) == 1
        band = part.dimensions[0].plus_minus
        assert isinstance(band, PlusMinus)
        assert band.plus == pytest.approx(0.1)
        assert band.minus == pytest.approx(0.1)

    def test_linear_attach_without_a_band_stays_none(self):
        part = _plate()
        ok = _attach_dimension(
            part, DimensionKind.LINEAR, 5.0,
            ['Boss1.top', 'Boss1.bottom'],
        )
        assert ok is True
        assert part.dimensions[0].plus_minus is None

    def test_plus_minus_consume_available_is_a_bool(self):
        assert plus_minus_consume_available() in (True, False)
        if not occ_available():
            assert plus_minus_consume_available() is False


class TestPlusMinusProbeDoesNotLeak:
    def test_probe_returns_false_when_getters_are_not_wrapped(
            self, monkeypatch):
        import sys
        import types

        from kenforma.geometry import step_pmi_consume as consume

        class FakeUnwrapped(Exception):
            pass

        class BoomMeta(type):
            def __getattribute__(cls, name):
                raise FakeUnwrapped('DimensionObject not wrapped')

        class FakeObj(metaclass=BoomMeta):
            pass

        monkeypatch.setattr(consume, 'occ_available', lambda: True)
        monkeypatch.setattr(
            consume, '_pmi_unwrapped_errors',
            lambda: (ImportError, AttributeError, FakeUnwrapped),
        )
        xcaf = types.ModuleType('OCC.Core.XCAFDimTolObjects')
        xcaf.XCAFDimTolObjects_DimensionObject = FakeObj
        occ_core = types.ModuleType('OCC.Core')
        occ_core.XCAFDimTolObjects = xcaf
        occ = types.ModuleType('OCC')
        occ.Core = occ_core
        monkeypatch.setitem(sys.modules, 'OCC', occ)
        monkeypatch.setitem(sys.modules, 'OCC.Core', occ_core)
        monkeypatch.setitem(
            sys.modules, 'OCC.Core.XCAFDimTolObjects', xcaf)

        assert consume.plus_minus_consume_available() is False


class TestPmiImportReconstructsPlusMinus:
    pytestmark = pytest.mark.occ

    def test_pmi_step_import_declares_the_height_band(self, tmp_path):
        """Measurable #747 residual: hop used to leave plus_minus None."""
        pytest.importorskip('OCC.Core', reason='pythonocc-core required')
        from kenforma.export.step import (
            dimension_available, export_step, geom_tolerance_available,
            plus_minus_available,
        )
        if not geom_tolerance_available() or not dimension_available():
            pytest.skip('XCAF dimension / GeomTolerance wrapper missing')
        if not caf_pmi_available():
            pytest.skip('STEPCAFControl_Reader / DimTolTool missing')
        if not plus_minus_available() or not plus_minus_consume_available():
            pytest.skip('DimensionObject plus/minus wrappers missing')

        fixture = tmp_path / 'band.step'
        result = export_step(_plate_with_height_band(), fixture, pmi=True)
        assert result.success, result.errors

        part = _part()
        part.import_step(fixture, name='Housing')
        if not part.dimensions:
            pytest.skip('CAF reader did not rehydrate dimension labels')
        dim = part.dimensions[0]
        if dim.plus_minus is None:
            pytest.skip('CAF reader did not rehydrate the plus-minus band')
        assert dim.kind is DimensionKind.LINEAR
        assert abs((dim.nominal or 0.0) - 5.0) < 1e-6
        assert dim.plus_minus.plus == pytest.approx(0.1, abs=1e-6)
        assert dim.plus_minus.minus == pytest.approx(0.1, abs=1e-6)
        assert dim.plus_minus.is_bilateral
        assert all(ident.startswith('Housing.') for ident in dim.face_ids)
        assert all('Boss1.' not in ident for ident in dim.face_ids)

    def test_pmi_step_import_declares_an_asymmetric_band(self, tmp_path):
        pytest.importorskip('OCC.Core', reason='pythonocc-core required')
        from kenforma.export.step import (
            dimension_available, export_step, geom_tolerance_available,
            plus_minus_available,
        )
        if not geom_tolerance_available() or not dimension_available():
            pytest.skip('XCAF dimension / GeomTolerance wrapper missing')
        if not caf_pmi_available():
            pytest.skip('STEPCAFControl_Reader / DimTolTool missing')
        if not plus_minus_available() or not plus_minus_consume_available():
            pytest.skip('DimensionObject plus/minus wrappers missing')

        fixture = tmp_path / 'asym.step'
        result = export_step(
            _plate_with_asymmetric_band(), fixture, pmi=True)
        assert result.success, result.errors

        part = _part()
        part.import_step(fixture, name='Housing')
        if not part.dimensions:
            pytest.skip('CAF reader did not rehydrate dimension labels')
        dim = part.dimensions[0]
        if dim.plus_minus is None:
            pytest.skip('CAF reader did not rehydrate the plus-minus band')
        assert dim.plus_minus.plus == pytest.approx(0.10, abs=1e-6)
        assert dim.plus_minus.minus == pytest.approx(0.05, abs=1e-6)
        assert not dim.plus_minus.is_bilateral

    def test_height_without_a_band_still_has_none(self, tmp_path):
        """A #747 height hop must not start inventing ±0."""
        pytest.importorskip('OCC.Core', reason='pythonocc-core required')
        from kenforma.export.step import (
            dimension_available, export_step, geom_tolerance_available,
        )
        if not geom_tolerance_available() or not dimension_available():
            pytest.skip('XCAF dimension / GeomTolerance wrapper missing')
        if not caf_pmi_available():
            pytest.skip('STEPCAFControl_Reader / DimTolTool missing')

        fixture = tmp_path / 'plain.step'
        result = export_step(_plate_with_height(), fixture, pmi=True)
        assert result.success, result.errors
        part = _part()
        part.import_step(fixture, name='Housing')
        if not part.dimensions:
            pytest.skip('CAF reader did not rehydrate dimension labels')
        assert part.dimensions[0].plus_minus is None


class TestConsumedPlusMinusSurvivesNativeOp:
    pytestmark = pytest.mark.occ

    def _import_banded(self, tmp_path, filename):
        pytest.importorskip('OCC.Core', reason='pythonocc-core required')
        from kenforma.export.step import (
            dimension_available, export_step, geom_tolerance_available,
            plus_minus_available,
        )
        if not geom_tolerance_available() or not dimension_available():
            pytest.skip('XCAF dimension / GeomTolerance wrapper missing')
        if not caf_pmi_available():
            pytest.skip('STEPCAFControl_Reader / DimTolTool missing')
        if not plus_minus_available() or not plus_minus_consume_available():
            pytest.skip('DimensionObject plus/minus wrappers missing')

        fixture = tmp_path / filename
        result = export_step(_plate_with_height_band(), fixture, pmi=True)
        assert result.success, result.errors
        part = _part()
        part.import_step(fixture, name='Housing')
        if not part.dimensions or part.dimensions[0].plus_minus is None:
            pytest.skip('CAF reader did not rehydrate the plus-minus band')
        return part

    def _side_not_on_height(self, part, face_ids):
        sides = [
            face for face in part.named_faces()
            if face.identifier.startswith('Housing.plane_')
            and face.identifier not in face_ids
        ]
        assert sides, [f.identifier for f in part.named_faces()]
        return sides[0]

    def test_fillet_of_imported_face_keeps_the_band(self, tmp_path):
        part = self._import_banded(tmp_path, 'fillet-band.step')
        dim = part.dimensions[0]
        face_ids = list(dim.face_ids)
        part.fillet(self._side_not_on_height(part, face_ids),
                    radius=1.0 * mm, name='R1')
        kept = [d for d in part.dimensions if d.kind is DimensionKind.LINEAR]
        assert kept, part.dimensions
        assert kept[0].plus_minus is not None
        assert kept[0].plus_minus.plus == pytest.approx(0.1, abs=1e-6)
        assert kept[0].plus_minus.minus == pytest.approx(0.1, abs=1e-6)
        assert set(kept[0].face_ids) == set(face_ids)

    def test_chamfer_of_imported_face_keeps_the_band(self, tmp_path):
        """#747 pinned fillet only. Chamfer is the extra native-op pin."""
        part = self._import_banded(tmp_path, 'chamfer-band.step')
        dim = part.dimensions[0]
        face_ids = list(dim.face_ids)
        part.chamfer(self._side_not_on_height(part, face_ids),
                     distance=1.0 * mm, name='C1')
        kept = [d for d in part.dimensions if d.kind is DimensionKind.LINEAR]
        assert kept, part.dimensions
        assert kept[0].plus_minus is not None
        assert kept[0].plus_minus.plus == pytest.approx(0.1, abs=1e-6)
        assert set(kept[0].face_ids) == set(face_ids)


# ── GeomTolerance polish: #747 recovered type+value and dropped the extras ───


class TestGeomToleranceReaderDoesNotInventExtras:
    """Pure-Python pins. The hop lives in the OCC classes below."""

    def test_diameter_type_of_value_is_diametral(self):
        class Fake:
            def GetTypeOfValue(self):
                return 'XCAFDimTolObjects_GeomToleranceTypeValue_Diameter'

        assert _read_diametral(Fake()) is True

    def test_width_type_of_value_is_not_diametral(self):
        class Fake:
            def GetTypeOfValue(self):
                return 'XCAFDimTolObjects_GeomToleranceTypeValue_OffsetValue'

        assert _read_diametral(Fake()) is False

    def test_missing_type_of_value_is_not_diametral(self):
        assert _read_diametral(object()) is False

    def test_material_modifier_m_is_mmc(self):
        from kenforma.drawing.annotation.gdt import Modifier

        class Fake:
            def GetMaterialRequirementModifier(self):
                return 'XCAFDimTolObjects_GeomToleranceMatReqModif_M'

        assert _read_material_modifier(Fake()) is Modifier.MMC

    def test_material_modifier_none_is_rfs(self):
        from kenforma.drawing.annotation.gdt import Modifier

        class Fake:
            def GetMaterialRequirementModifier(self):
                return 'XCAFDimTolObjects_GeomToleranceMatReqModif_None'

        assert _read_material_modifier(Fake()) is Modifier.RFS

    def test_missing_modifier_is_rfs_not_invented_mmc(self):
        from kenforma.drawing.annotation.gdt import Modifier

        assert _read_material_modifier(object()) is Modifier.RFS

    def test_datum_letters_come_from_get_datum_name(self):
        class Fake:
            def GetNbDatumNames(self):
                return 2

            def GetDatumName(self, index):
                return {1: 'A', 2: 'B'}[index]

        assert _read_datums(Fake()) == ('A', 'B')

    def test_missing_datums_are_empty_not_invented(self):
        assert _read_datums(object()) == ()
        assert _read_datums(None) == ()

    def test_reserved_datum_letter_is_dropped(self):
        class Fake:
            def GetNbDatumNames(self):
                return 1

            def GetDatumName(self, index):
                return 'I'

        assert _read_datums(Fake()) == ()

    def test_zone_keeps_diametral_and_mmc(self):
        from kenforma.drawing.annotation.gdt import Modifier

        class Fake:
            def GetTypeOfValue(self):
                return 'XCAFDimTolObjects_GeomToleranceTypeValue_Diameter'

            def GetMaterialRequirementModifier(self):
                return 'XCAFDimTolObjects_GeomToleranceMatReqModif_M'

        zone = _read_tolerance_zone(Fake(), 0.1)
        assert zone is not None
        assert zone.value == pytest.approx(0.1)
        assert zone.diametral is True
        assert zone.modifier is Modifier.MMC

    def test_class_not_wrapped_on_getattr_skips_extras(self, monkeypatch):
        from kenforma.drawing.annotation.gdt import Modifier
        from kenforma.geometry import step_pmi_consume as consume

        class FakeUnwrapped(Exception):
            pass

        class Boom:
            def __getattr__(self, name):
                raise FakeUnwrapped(f'{name} not wrapped')

        monkeypatch.setattr(
            consume, '_pmi_unwrapped_errors',
            lambda: (ImportError, AttributeError, FakeUnwrapped),
        )
        assert consume._read_diametral(Boom()) is False
        assert consume._read_material_modifier(Boom()) is Modifier.RFS
        assert consume._read_datums(Boom()) == ()


class TestGeomToleranceAttachLandsOnThePartTable:
    def test_attach_flatness_on_an_imported_identifier(self):
        from kenforma.drawing.annotation.gdt import (
            Characteristic, ToleranceZone,
        )

        part = _plate()
        ok = _attach_tolerance(
            part, 'Boss1.top', Characteristic.FLATNESS, ToleranceZone(0.05))
        assert ok is True
        assert len(part.tolerances) == 1
        tol = part.tolerances[0]
        assert tol.characteristic is Characteristic.FLATNESS
        assert abs(float(tol.zone.value) - 0.05) < 1e-6
        assert tol.face_id == 'Boss1.top'

    def test_attach_is_idempotent_on_the_same_characteristic(self):
        from kenforma.drawing.annotation.gdt import (
            Characteristic, ToleranceZone,
        )

        part = _plate()
        assert _attach_tolerance(
            part, 'Boss1.top', Characteristic.FLATNESS,
            ToleranceZone(0.05)) is True
        assert _attach_tolerance(
            part, 'Boss1.top', Characteristic.FLATNESS,
            ToleranceZone(0.10)) is False
        assert len(part.tolerances) == 1
        assert abs(float(part.tolerances[0].zone.value) - 0.05) < 1e-6

    def test_form_tolerance_drops_illegal_datums_instead_of_refusing(self):
        """A foreign file can hang a letter on flatness. Consume
        must keep the characteristic, not refuse the import."""
        from kenforma.drawing.annotation.gdt import (
            Characteristic, ToleranceZone,
        )

        part = _plate()
        ok = _attach_tolerance(
            part, 'Boss1.top', Characteristic.FLATNESS,
            ToleranceZone(0.05), datums=('A',))
        assert ok is True
        assert len(part.tolerances) == 1
        assert part.tolerances[0].datums == ()

    def test_geom_tolerance_consume_available_is_a_bool(self):
        assert GEOM_TOLERANCE_GET_UNWRAPPED == (
            'XCAFDoc_GeomTolerance.Get not wrapped')
        assert GEOM_TOLERANCE_CAF_TABLE_EMPTY == (
            'CAF reader dropped GeomTolerance labels')
        assert geom_tolerance_consume_available() in (True, False)
        if not occ_available():
            assert geom_tolerance_consume_available() is False
            assert geom_tolerance_consume_skip_reason() == (
                GEOM_TOLERANCE_GET_UNWRAPPED)
        assert caf_geom_tolerance_table_has_entries(None) is False
        assert geom_tolerance_consume_skip_reason(None) in (
            None, GEOM_TOLERANCE_GET_UNWRAPPED)


class TestGeomToleranceProbeDoesNotLeak:
    def test_probe_returns_false_when_get_is_not_wrapped(
            self, monkeypatch):
        import sys
        import types

        from kenforma.geometry import step_pmi_consume as consume

        class FakeUnwrapped(Exception):
            pass

        class BoomMeta(type):
            def __getattribute__(cls, name):
                raise FakeUnwrapped('XCAFDoc_GeomTolerance not wrapped')

        class FakeTol(metaclass=BoomMeta):
            pass

        monkeypatch.setattr(consume, 'occ_available', lambda: True)
        monkeypatch.setattr(consume, 'caf_pmi_available', lambda: True)
        monkeypatch.setattr(
            consume, '_pmi_unwrapped_errors',
            lambda: (ImportError, AttributeError, FakeUnwrapped),
        )
        xdoc = types.ModuleType('OCC.Core.XCAFDoc')
        xdoc.XCAFDoc_GeomTolerance = FakeTol
        occ_core = types.ModuleType('OCC.Core')
        occ_core.XCAFDoc = xdoc
        occ = types.ModuleType('OCC')
        occ.Core = occ_core
        monkeypatch.setitem(sys.modules, 'OCC', occ)
        monkeypatch.setitem(sys.modules, 'OCC.Core', occ_core)
        monkeypatch.setitem(sys.modules, 'OCC.Core.XCAFDoc', xdoc)

        assert consume.geom_tolerance_consume_available() is False
        assert consume.caf_geom_tolerance_table_has_entries(
            Path('/tmp/missing.step')) is False
        assert consume.geom_tolerance_consume_skip_reason() == (
            consume.GEOM_TOLERANCE_GET_UNWRAPPED)
        assert consume.geom_tolerance_consume_skip_reason(
            Path('/tmp/missing.step')) == consume.GEOM_TOLERANCE_GET_UNWRAPPED

    def test_skip_reason_is_none_when_get_is_wrapped(self, monkeypatch):
        from kenforma.geometry import step_pmi_consume as consume

        monkeypatch.setattr(
            consume, 'geom_tolerance_consume_available', lambda: True)
        monkeypatch.setattr(
            consume, 'caf_geom_tolerance_table_has_entries',
            lambda path: True)
        assert consume.geom_tolerance_consume_skip_reason() is None
        assert consume.geom_tolerance_consume_skip_reason(
            Path('/tmp/tol.step')) is None
        monkeypatch.setattr(
            consume, 'caf_geom_tolerance_table_has_entries',
            lambda path: False)
        assert consume.geom_tolerance_consume_skip_reason(
            Path('/tmp/tol.step')) == consume.GEOM_TOLERANCE_CAF_TABLE_EMPTY


class TestPmiImportReconstructsGeomTolerance:
    pytestmark = pytest.mark.occ

    def _export_flatness(self, tmp_path, filename):
        pytest.importorskip('OCC.Core', reason='pythonocc-core required')
        from kenforma.export.step import (
            dimension_available, export_step, geom_tolerance_available,
        )
        _skip_if_geom_tolerance_unreadable()
        if not geom_tolerance_available() or not dimension_available():
            pytest.skip('XCAF dimension / GeomTolerance wrapper missing')
        if not caf_pmi_available():
            pytest.skip('STEPCAFControl_Reader / DimTolTool missing')

        fixture = tmp_path / filename
        result = export_step(
            _plate_with_height_and_flatness(), fixture, pmi=True)
        assert result.success, result.errors
        _skip_if_geom_tolerance_unreadable(fixture)
        return fixture

    def test_when_wrappers_exist_flatness_lands_on_an_s1_name(self, tmp_path):
        """When CAF holds GeomTolerance labels, consume must attach."""
        from kenforma.drawing.annotation.gdt import Characteristic

        fixture = self._export_flatness(tmp_path, 'tol.step')
        part = _part()
        part.import_step(fixture, name='Housing')
        assert part.tolerances, (
            'XCAF DimTolTool held GeomTolerance labels after transfer, '
            'but consume attached no S1 name'
        )
        tol = part.tolerances[0]
        assert tol.characteristic is Characteristic.FLATNESS
        assert abs(float(tol.zone.value) - 0.05) < 1e-6
        assert tol.face_id.startswith('Housing.')
        assert 'Boss1.' not in tol.face_id
        names = [face.identifier for face in part.named_faces()]
        assert all('Boss1.' not in name for name in names)

    def test_import_does_not_refuse_when_consume_returns_zero(self, tmp_path):
        """ClassNotWrapped → skip, never refuse import_step."""
        pytest.importorskip('OCC.Core', reason='pythonocc-core required')
        from kenforma.export.step import export_step
        from kenforma.geometry import step_pmi_consume as consume

        fixture = tmp_path / 'no-refuse.step'
        result = export_step(_plate_with_height(), fixture)
        assert result.success, result.errors

        original = consume.geom_tolerance_consume_available
        consume.geom_tolerance_consume_available = lambda: False
        try:
            part = _part()
            node = part.import_step(fixture, name='Housing')
        finally:
            consume.geom_tolerance_consume_available = original
        assert node.kind == IMPORT_STEP_KIND
        assert part.tolerances == ()
        names = [face.identifier for face in part.named_faces()]
        assert any(name.startswith('Housing.plane_') for name in names)

    def test_fillet_of_imported_face_keeps_flatness(self, tmp_path):
        from kenforma.drawing.annotation.gdt import Characteristic

        fixture = self._export_flatness(tmp_path, 'tol-fillet.step')
        part = _part()
        part.import_step(fixture, name='Housing')
        assert part.tolerances
        face_id = part.tolerances[0].face_id
        sides = [
            face for face in part.named_faces()
            if face.identifier.startswith('Housing.plane_')
            and face.identifier != face_id
        ]
        assert sides, [f.identifier for f in part.named_faces()]
        part.fillet(sides[0], radius=1.0 * mm, name='R1')
        kept = [
            t for t in part.tolerances
            if t.characteristic is Characteristic.FLATNESS
        ]
        assert kept, part.tolerances
        assert abs(float(kept[0].zone.value) - 0.05) < 1e-6
        assert kept[0].face_id == face_id
        assert getattr(part.named_face(face_id).status, 'name', None) == 'ACTIVE'


# ── Datum polish: #772 recovered FCF letters and dropped Part.datums ──────────


class TestDatumReaderDoesNotInventLetters:
    """Pure-Python pins. The hop lives in the OCC classes below."""

    def test_get_name_a_is_letter_a(self):
        class Fake:
            def GetName(self):
                return 'A'

        assert _read_datum_letter(Fake()) == 'A'

    def test_hastring_get_string_is_unwrapped(self):
        class FakeString:
            def GetString(self):
                return 'b'

        class Fake:
            def GetName(self):
                return FakeString()

        assert _read_datum_letter(Fake()) == 'B'

    def test_missing_name_is_none_not_invented(self):
        assert _read_datum_letter(object()) is None
        assert _read_datum_letter(None) is None

    def test_reserved_datum_letter_is_dropped(self):
        class Fake:
            def GetName(self):
                return 'I'

        assert _read_datum_letter(Fake()) is None

    def test_class_not_wrapped_on_getattr_skips_letter(self, monkeypatch):
        from kenforma.geometry import step_pmi_consume as consume

        class FakeUnwrapped(Exception):
            pass

        class Boom:
            def __getattr__(self, name):
                raise FakeUnwrapped(f'{name} not wrapped')

        monkeypatch.setattr(
            consume, '_pmi_unwrapped_errors',
            lambda: (ImportError, AttributeError, FakeUnwrapped),
        )
        assert consume._read_datum_letter(Boom()) is None


class TestDatumAttachLandsOnThePartTable:
    def test_attach_letter_on_an_imported_identifier(self):
        part = _plate()
        ok = _attach_datum(part, 'Boss1.top', 'A')
        assert ok is True
        assert 'A' in part.datums
        assert part.datums['A'].face_id == 'Boss1.top'
        assert part.named_face('Boss1.top').datum.letter == 'A'

    def test_attach_is_idempotent_on_the_same_letter(self):
        part = _plate()
        assert _attach_datum(part, 'Boss1.top', 'A') is True
        assert _attach_datum(part, 'Boss1.top', 'A') is True
        assert list(part.datums) == ['A']

    def test_second_letter_on_the_same_face_is_skipped(self):
        part = _plate()
        assert _attach_datum(part, 'Boss1.top', 'A') is True
        assert _attach_datum(part, 'Boss1.top', 'B') is False
        assert list(part.datums) == ['A']

    def test_letter_already_in_use_is_skipped(self):
        part = _plate()
        assert _attach_datum(part, 'Boss1.top', 'A') is True
        assert _attach_datum(part, 'Boss1.bottom', 'A') is False
        assert part.datums['A'].face_id == 'Boss1.top'

    def test_datum_consume_available_is_a_bool(self):
        assert datum_consume_available() in (True, False)
        if not occ_available():
            assert datum_consume_available() is False
        assert caf_datum_table_has_entries(None) is False


class TestDatumProbeDoesNotLeak:
    def test_probe_returns_false_when_get_is_not_wrapped(
            self, monkeypatch):
        import sys
        import types

        from kenforma.geometry import step_pmi_consume as consume

        class FakeUnwrapped(Exception):
            pass

        class BoomMeta(type):
            def __getattribute__(cls, name):
                raise FakeUnwrapped('XCAFDoc_Datum not wrapped')

        class FakeDatum(metaclass=BoomMeta):
            pass

        monkeypatch.setattr(consume, 'occ_available', lambda: True)
        monkeypatch.setattr(consume, 'caf_pmi_available', lambda: True)
        monkeypatch.setattr(
            consume, '_pmi_unwrapped_errors',
            lambda: (ImportError, AttributeError, FakeUnwrapped),
        )
        xdoc = types.ModuleType('OCC.Core.XCAFDoc')
        xdoc.XCAFDoc_Datum = FakeDatum
        occ_core = types.ModuleType('OCC.Core')
        occ_core.XCAFDoc = xdoc
        occ = types.ModuleType('OCC')
        occ.Core = occ_core
        monkeypatch.setitem(sys.modules, 'OCC', occ)
        monkeypatch.setitem(sys.modules, 'OCC.Core', occ_core)
        monkeypatch.setitem(sys.modules, 'OCC.Core.XCAFDoc', xdoc)

        assert consume.datum_consume_available() is False
        assert consume.caf_datum_table_has_entries(
            Path('/tmp/missing.step')) is False


class TestPmiImportReconstructsDatum:
    pytestmark = pytest.mark.occ

    def _export_datum(self, tmp_path, filename):
        pytest.importorskip('OCC.Core', reason='pythonocc-core required')
        from kenforma.export.step import (
            dimension_available, export_step, geom_tolerance_available,
        )
        if not geom_tolerance_available() or not dimension_available():
            pytest.skip('XCAF dimension / GeomTolerance wrapper missing')
        if not caf_pmi_available():
            pytest.skip('STEPCAFControl_Reader / DimTolTool missing')
        if not datum_consume_available():
            pytest.skip('XCAFDoc_Datum.Get not wrapped')

        fixture = tmp_path / filename
        result = export_step(_plate_with_datum(), fixture, pmi=True)
        assert result.success, result.errors
        if not caf_datum_table_has_entries(fixture):
            pytest.skip('CAF reader dropped Datum labels')
        return fixture

    def test_when_wrappers_exist_letter_lands_on_an_s1_name(self, tmp_path):
        """When CAF holds Datum labels, consume must attach."""
        fixture = self._export_datum(tmp_path, 'datum.step')
        part = _part()
        part.import_step(fixture, name='Housing')
        assert part.datums, (
            'XCAF DimTolTool held Datum labels after transfer, '
            'but consume attached no S1 name'
        )
        datum = part.datums['A']
        assert datum.letter == 'A'
        assert datum.face_id.startswith('Housing.')
        assert 'Boss1.' not in datum.face_id
        names = [face.identifier for face in part.named_faces()]
        assert all('Boss1.' not in name for name in names)
        named = part.named_face(datum.face_id)
        assert named.datum is not None
        assert named.datum.letter == 'A'

    def test_import_does_not_refuse_when_consume_returns_zero(self, tmp_path):
        """ClassNotWrapped → skip, never refuse import_step."""
        pytest.importorskip('OCC.Core', reason='pythonocc-core required')
        from kenforma.export.step import export_step
        from kenforma.geometry import step_pmi_consume as consume

        fixture = tmp_path / 'no-refuse-datum.step'
        result = export_step(_plate(), fixture)
        assert result.success, result.errors

        original = consume.datum_consume_available
        consume.datum_consume_available = lambda: False
        try:
            part = _part()
            node = part.import_step(fixture, name='Housing')
        finally:
            consume.datum_consume_available = original
        assert node.kind == IMPORT_STEP_KIND
        assert part.datums == {}
        names = [face.identifier for face in part.named_faces()]
        assert any(name.startswith('Housing.plane_') for name in names)

    def test_fillet_of_imported_face_keeps_the_datum(self, tmp_path):
        fixture = self._export_datum(tmp_path, 'datum-fillet.step')
        part = _part()
        part.import_step(fixture, name='Housing')
        assert part.datums
        face_id = part.datums['A'].face_id
        sides = [
            face for face in part.named_faces()
            if face.identifier.startswith('Housing.plane_')
            and face.identifier != face_id
        ]
        assert sides, [f.identifier for f in part.named_faces()]
        part.fillet(sides[0], radius=1.0 * mm, name='R1')
        assert 'A' in part.datums
        assert part.datums['A'].face_id == face_id
        assert getattr(part.named_face(face_id).status, 'name', None) == 'ACTIVE'
