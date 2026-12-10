"""
tests/test_step_foreign_corpus.py
=================================
Backlog 12a — STEP import on a foreign corpus.

Kenforma's own eight exports are covered elsewhere. This corpus is
NIST MBE PMI models, which are United States government public
domain. ``tests/data/step_corpus/manifest.json`` records, for each
file, the source, the license, the ``sha256:`` digest, and the solid
count, face count, volume, area, bounding box, and length unit
measured by :func:`kenforma.geometry.step_import.read_step_compound`.

That function is the reader ``Part.import_step`` calls
(``STEPControl_Reader``). Volume, area, and the bounding box are in
the manifest's ``measurement_unit`` (millimetres), which is the
OpenCASCADE session unit after the reader honours the file's own
``length_unit``. An inch-authored NIST file is not treated as
millimetres.

Expected volume and area were measured with pythonocc-core 8.0.1
(OCCT 8.0.1); that pair is the manifest's top-level
``measured_with`` field. The team environment is pythonocc-core
7.9.3, so volume and area match at 1e-5 relative. Solid count, face
count, and ``BRepCheck_Analyzer`` validity stay exact.

A file that cannot load raises :class:`StepImportError`. The
truncated FTC-11 excerpt is there so that failure is asserted, not
skipped. A real import bug is recorded on the entry as
``status: known_failing`` with ``error_class`` and still has to raise
that class — it is not a silent pass.

Backlog 12b. Bounding-box checks use an absolute floor,
``max(rtol*|v|, 1e-6 * part diagonal)``. The relative tolerance
is ``1e-5``. After transfer, ``read_step_compound`` raises
:class:`StepImportError` when ``BRepCheck_Analyzer`` reports
invalid, when a solid or a ``CLOSED_SHELL`` has free edges, or
when the max shape tolerance is over ``1e-3`` times the bbox
diagonal. An open sheet and an ``OPEN_SHELL`` are not refused
for having a boundary. The two synthetic fixtures (a
``CLOSED_SHELL`` missing one face, a vertex moved 3 mm) are
that refusal. A raw reader exception is wrapped, and a missing
pythonocc-core raises :class:`StepImportUnavailableError`.
The reader's own ``FixShape`` pass still reorients a reversed
face before these checks; pythonocc cannot turn that pass off.

Marked ``occ`` so ``pytest -m occ`` selects them. The digest and
manifest-shape checks do not import OpenCASCADE. The load,
``BRepCheck_Analyzer``, and measure checks skip when pythonocc-core
is absent.
"""

from __future__ import annotations

import json
import math
import sys
from pathlib import Path

import pytest

from kenforma.geometry.step_import import (
    StepImportError,
    hash_step_bytes,
    iter_faces,
    read_step_compound,
)


CORPUS = Path(__file__).parent / 'data' / 'step_corpus'
MANIFEST_PATH = CORPUS / 'manifest.json'

#: Volume and area. 1e-5 relative: the manifest was measured on
#: pythonocc-core 8.0.1 and the team environment is 7.9.3.
_VOLUME_AREA_REL_TOL = 1e-5

#: Bounding-box components. Relative tolerance 1e-5, plus an
#: absolute floor of 1e-6 times the part diagonal so a
#: sub-nanometre wobble on a large part is not a failure and a
#: millimetre-scale shift is.
_BBOX_REL_TOL = 1e-5
_BBOX_ABS_FLOOR_PER_DIAGONAL = 1e-6

_REQUIRED = (
    'file',
    'source_url',
    'license',
    'sha256',
    'solid_count',
    'face_count',
    'volume',
    'area',
    'bounding_box',
    'length_unit',
    'measurement_unit',
    'status',
)
_STATUSES = ('ok', 'unreadable', 'known_failing')
_PAYLOAD_SUFFIXES = ('.stp', '.step')


def _manifest() -> dict:
    return json.loads(MANIFEST_PATH.read_text(encoding='utf-8'))


def _entries() -> list[dict]:
    return _manifest()['files']


def _ids(entry: dict) -> str:
    return entry['file']


def _error_class(name: str):
    """The named exception, which has to live on the import module."""
    import kenforma.geometry.step_import as step_import

    cls = getattr(step_import, name, None)
    if not isinstance(cls, type) or not issubclass(cls, Exception):
        raise AssertionError(
            f'{name} is not an exception class on '
            f'kenforma.geometry.step_import'
        )
    return cls


def _close_rel(actual: float, expected: float, tol: float) -> bool:
    scale = max(abs(actual), abs(expected))
    if scale == 0.0:
        return actual == expected
    return abs(actual - expected) <= tol * scale


def _part_diagonal(box) -> float:
    """Diagonal of an axis-aligned box ``(xmin, ymin, zmin, xmax, ymax, zmax)``."""
    x0, y0, z0, x1, y1, z1 = box
    return math.hypot(x1 - x0, y1 - y0, z1 - z0)


def _close_bbox(actual: float, expected: float, rtol: float, diagonal: float) -> bool:
    """``atol = max(rtol*|v|, 1e-6 * part diagonal)``."""
    scale = max(abs(actual), abs(expected))
    atol = max(rtol * scale, _BBOX_ABS_FLOOR_PER_DIAGONAL * diagonal)
    return abs(actual - expected) <= atol


def _solid_count(shape) -> int:
    from OCC.Core.TopAbs import TopAbs_SOLID
    from OCC.Core.TopExp import TopExp_Explorer
    from OCC.Core.TopTools import TopTools_IndexedMapOfShape

    seen = TopTools_IndexedMapOfShape()
    walk = TopExp_Explorer(shape, TopAbs_SOLID)
    while walk.More():
        seen.Add(walk.Current())
        walk.Next()
    return int(seen.Size())


def _volume_area(shape) -> tuple[float, float]:
    from OCC.Core.BRepGProp import brepgprop
    from OCC.Core.GProp import GProp_GProps

    volume = GProp_GProps()
    area = GProp_GProps()
    brepgprop.VolumeProperties(shape, volume)
    brepgprop.SurfaceProperties(shape, area)
    return float(volume.Mass()), float(area.Mass())


def _bounding_box(shape) -> tuple[float, ...]:
    from OCC.Core.BRepBndLib import brepbndlib
    from OCC.Core.Bnd import Bnd_Box

    box = Bnd_Box()
    brepbndlib.Add(shape, box)
    assert not box.IsVoid()
    return tuple(float(v) for v in box.Get())


def _file_length_unit(path: Path) -> str:
    from OCC.Core.IFSelect import IFSelect_RetDone
    from OCC.Core.STEPControl import STEPControl_Reader
    from OCC.Core.TColStd import TColStd_SequenceOfAsciiString

    reader = STEPControl_Reader()
    status = reader.ReadFile(str(path))
    assert int(status) == int(IFSelect_RetDone), path
    lengths = TColStd_SequenceOfAsciiString()
    angles = TColStd_SequenceOfAsciiString()
    solid_angles = TColStd_SequenceOfAsciiString()
    reader.FileUnits(lengths, angles, solid_angles)
    names = []
    for index in range(1, lengths.Length() + 1):
        value = lengths.Value(index)
        names.append(
            value.ToCString() if hasattr(value, 'ToCString') else str(value)
        )
    assert names, path
    return names[0]


# ── Manifest shape and digests (no OpenCASCADE) ──────────────────────────────

@pytest.mark.occ
class TestForeignCorpusManifest:
    """The corpus on disk matches the manifest, byte for byte.

    Marked ``occ`` so ``pytest -m occ`` checks the digests with the
    load tests. The checks themselves do not import OpenCASCADE, so
    they still pass on a machine where the load tests skip.
    """

    def test_every_payload_is_listed_and_present(self):
        listed = [entry['file'] for entry in _entries()]
        assert len(listed) == len(set(listed))
        on_disk = {
            path.name for path in CORPUS.iterdir()
            if path.suffix.lower() in _PAYLOAD_SUFFIXES
        }
        assert on_disk == set(listed)
        for name in listed:
            assert (CORPUS / name).is_file()

    @pytest.mark.parametrize('entry', _entries(), ids=_ids)
    def test_required_fields_and_sha256(self, entry):
        missing = [key for key in _REQUIRED if key not in entry]
        assert missing == [], entry['file']
        assert entry['status'] in _STATUSES
        measured = _manifest()['measured_with']
        assert measured['pythonocc_core'] == '8.0.1'
        assert measured['occt'] == '8.0.1'
        assert entry['source_url']
        assert entry['license']
        assert entry['sha256'].startswith('sha256:')
        assert entry['measurement_unit'] == 'mm'
        assert entry['length_unit']
        path = CORPUS / entry['file']
        assert hash_step_bytes(path.read_bytes()) == entry['sha256']
        if entry['status'] == 'ok':
            assert isinstance(entry['solid_count'], int)
            assert isinstance(entry['face_count'], int)
            assert isinstance(entry['volume'], (int, float))
            assert isinstance(entry['area'], (int, float))
            assert len(entry['bounding_box']) == 6
            return
        assert entry['status'] in ('unreadable', 'known_failing')
        assert entry.get('error_class')
        assert entry['solid_count'] is None
        assert entry['face_count'] is None
        assert entry['volume'] is None
        assert entry['area'] is None
        assert entry['bounding_box'] is None
        _error_class(entry['error_class'])

    def test_bbox_tolerance_has_absolute_floor(self):
        """The floor is what accepts a near-zero gap the relative term rejects.

        On a coordinate of 100 mm, ``rtol`` is 1e-5 so a 1e-7 mm shift
        passes on the relative term alone, and a 2e-3 mm shift fails
        both terms. The floor is ``1e-6 * diagonal`` (0.0004 mm on a
        400 mm part). A coordinate of 0 against about 1e-9 passes only
        because of that floor: the relative term is ``1e-5 * 1e-9``.
        """
        diagonal = 400.0
        value = 100.0
        assert _close_bbox(value + 1e-7, value, _BBOX_REL_TOL, diagonal)
        assert _close_bbox(value - 1e-7, value, _BBOX_REL_TOL, diagonal)
        assert not _close_bbox(value + 2e-3, value, _BBOX_REL_TOL, diagonal)
        assert not _close_bbox(value - 2e-3, value, _BBOX_REL_TOL, diagonal)

        near = 1e-9
        relative = _BBOX_REL_TOL * max(abs(0.0), abs(near))
        assert near > relative
        assert _close_bbox(0.0, near, _BBOX_REL_TOL, diagonal)
        assert not _close_bbox(0.0, 1e-3, _BBOX_REL_TOL, diagonal)

    def test_invalid_open_shell_is_a_closed_shell_solid(self):
        """The missing-face fixture is a CLOSED_SHELL, not an open sheet."""
        text = (CORPUS / 'invalid_open_shell.stp').read_text(encoding='utf-8')
        assert 'CLOSED_SHELL' in text
        assert 'MANIFOLD_SOLID_BREP' in text
        assert 'OPEN_SHELL' not in text

    def test_missing_pythonocc_raises_unavailable(self, monkeypatch):
        """A failed ``import OCC`` is StepImportUnavailableError."""
        import kenforma.geometry as geometry
        from kenforma.geometry.step_import import StepImportUnavailableError

        assert geometry.StepImportUnavailableError is StepImportUnavailableError
        assert issubclass(StepImportUnavailableError, StepImportError)
        monkeypatch.setitem(sys.modules, 'OCC', None)
        path = CORPUS / 'nist_ftc_11_asme1_rb.stp'
        with pytest.raises(StepImportUnavailableError) as caught:
            read_step_compound(path)
        err = caught.value
        assert isinstance(err, StepImportError)
        message = str(err)
        assert 'pythonocc-core' in message
        assert 'install' in message.lower()


# ── Load, validity, and measured geometry ────────────────────────────────────

@pytest.mark.occ
class TestForeignCorpusImport:
    """Open every corpus file through the product STEP reader."""

    @pytest.fixture(autouse=True)
    def _occ(self):
        pytest.importorskip(
            'OCC.Core',
            reason='pythonocc-core required for the foreign STEP corpus',
        )

    @pytest.mark.parametrize(
        'entry',
        [entry for entry in _entries() if entry['status'] == 'ok'],
        ids=_ids,
    )
    def test_readable_file_matches_manifest(self, entry):
        from OCC.Core.BRepCheck import BRepCheck_Analyzer

        path = CORPUS / entry['file']
        shape, _n_roots = read_step_compound(path)
        assert BRepCheck_Analyzer(shape).IsValid(), entry['file']
        assert _solid_count(shape) == entry['solid_count']
        assert len(iter_faces(shape)) == entry['face_count']
        volume, area = _volume_area(shape)
        assert _close_rel(volume, entry['volume'], _VOLUME_AREA_REL_TOL), (
            f"{entry['file']} volume {volume} != {entry['volume']}"
        )
        assert _close_rel(area, entry['area'], _VOLUME_AREA_REL_TOL), (
            f"{entry['file']} area {area} != {entry['area']}"
        )
        measured = _bounding_box(shape)
        expected_box = tuple(entry['bounding_box'])
        assert len(measured) == len(expected_box) == 6
        diagonal = _part_diagonal(expected_box)
        for actual, expected in zip(measured, expected_box):
            assert _close_bbox(actual, expected, _BBOX_REL_TOL, diagonal), (
                f"{entry['file']} bbox {measured} != {entry['bounding_box']}"
            )
        assert _file_length_unit(path) == entry['length_unit']

    @pytest.mark.parametrize(
        'entry',
        [
            entry for entry in _entries()
            if entry['status'] in ('unreadable', 'known_failing')
        ],
        ids=_ids,
    )
    def test_unreadable_file_raises_named_error(self, entry):
        """A bad file raises the manifest's error class.

        ``unreadable`` is the deliberate truncated fixture.
        ``known_failing`` is a real import bug, recorded rather than
        skipped: the test still requires that named exception.
        """
        from kenforma.part import Material, Part
        from kenforma.units import UnitSystem, degree, mm

        error_cls = _error_class(entry['error_class'])
        if entry['status'] == 'unreadable':
            assert issubclass(error_cls, StepImportError)
        path = CORPUS / entry['file']
        kwargs = {}
        if entry.get('error_match'):
            kwargs['match'] = entry['error_match']
        with pytest.raises(error_cls, **kwargs):
            read_step_compound(path)

        part = Part(
            units=UnitSystem(length=mm, angle=degree),
            name='foreign',
            material=Material.aluminum(),
        )
        with pytest.raises(error_cls, **kwargs):
            part.import_step(path, name='Foreign')
        assert part.n_features == 0

    def test_occ_failure_is_wrapped(self, monkeypatch):
        """ReadFile and TransferRoot exceptions become StepImportError.

        ``__cause__`` is the exception the reader raised. The file is
        the real FTC-11 corpus solid, so the monkeypatch is the only
        reason the call fails. Each patch is undone by
        ``monkeypatch.context()``. Putting the original ``ReadFile``
        back by hand breaks the 8.0.1 binding, and ``__cause__`` then
        names that ``TypeError`` instead of the reader failure.
        """
        from OCC.Core.STEPControl import STEPControl_Reader

        path = CORPUS / 'nist_ftc_11_asme1_rb.stp'

        class Boom(Exception):
            pass

        read_boom = Boom('ReadFile exploded')

        def _read_boom(self, *args, **kwargs):
            raise read_boom

        with monkeypatch.context() as patch:
            patch.setattr(STEPControl_Reader, 'ReadFile', _read_boom)
            with pytest.raises(StepImportError) as caught:
                read_step_compound(path)
        assert caught.value.__cause__ is read_boom

        transfer_boom = Boom('TransferRoot exploded')

        def _transfer_boom(self, *args, **kwargs):
            raise transfer_boom

        with monkeypatch.context() as patch:
            patch.setattr(STEPControl_Reader, 'TransferRoot', _transfer_boom)
            with pytest.raises(StepImportError) as caught:
                read_step_compound(path)
        assert caught.value.__cause__ is transfer_boom

    def test_single_face_sheet_imports(self, tmp_path):
        """A valid single-face sheet is not an open-shell failure."""
        from OCC.Core.BRepBuilderAPI import BRepBuilderAPI_MakeFace
        from OCC.Core.IFSelect import IFSelect_RetDone
        from OCC.Core.STEPControl import STEPControl_AsIs, STEPControl_Writer
        from OCC.Core.gp import gp_Dir, gp_Pln, gp_Pnt

        face = BRepBuilderAPI_MakeFace(
            gp_Pln(gp_Pnt(0.0, 0.0, 0.0), gp_Dir(0.0, 0.0, 1.0)),
            -5.0, 5.0, -5.0, 5.0,
        ).Face()
        path = tmp_path / 'sheet.stp'
        writer = STEPControl_Writer()
        assert int(writer.Transfer(face, STEPControl_AsIs)) == int(IFSelect_RetDone)
        assert int(writer.Write(str(path))) == int(IFSelect_RetDone)
        text = path.read_text(encoding='utf-8')
        assert 'OPEN_SHELL' in text
        assert 'SHELL_BASED_SURFACE_MODEL' in text
        shape, _n_roots = read_step_compound(path)
        assert len(iter_faces(shape)) == 1

    def test_open_shell_surface_model_imports(self, tmp_path):
        """An OPEN_SHELL of several faces imports. It is not a closed solid."""
        from OCC.Core.BRep import BRep_Builder
        from OCC.Core.BRepPrimAPI import BRepPrimAPI_MakeBox
        from OCC.Core.IFSelect import IFSelect_RetDone
        from OCC.Core.STEPControl import STEPControl_AsIs, STEPControl_Writer
        from OCC.Core.TopAbs import TopAbs_FACE
        from OCC.Core.TopExp import TopExp_Explorer
        from OCC.Core.TopoDS import TopoDS_Shell

        box = BRepPrimAPI_MakeBox(10.0, 10.0, 10.0).Shape()
        builder = BRep_Builder()
        shell = TopoDS_Shell()
        builder.MakeShell(shell)
        walk = TopExp_Explorer(box, TopAbs_FACE)
        skipped = False
        while walk.More():
            if not skipped:
                skipped = True
            else:
                builder.Add(shell, walk.Current())
            walk.Next()
        path = tmp_path / 'open_shell.stp'
        writer = STEPControl_Writer()
        assert int(writer.Transfer(shell, STEPControl_AsIs)) == int(IFSelect_RetDone)
        assert int(writer.Write(str(path))) == int(IFSelect_RetDone)
        text = path.read_text(encoding='utf-8')
        assert 'OPEN_SHELL' in text
        assert 'SHELL_BASED_SURFACE_MODEL' in text
        assert 'MANIFOLD_SOLID_BREP' not in text
        shape, _n_roots = read_step_compound(path)
        assert _solid_count(shape) == 0
        assert len(iter_faces(shape)) == 5

    def test_loose_closed_shell_beside_a_solid_is_refused(self, tmp_path):
        """A solid does not exempt a loose CLOSED_SHELL from the free-edge check."""
        from OCC.Core.BRep import BRep_Builder
        from OCC.Core.BRepPrimAPI import BRepPrimAPI_MakeBox
        from OCC.Core.IFSelect import IFSelect_RetDone
        from OCC.Core.STEPControl import STEPControl_AsIs, STEPControl_Writer
        from OCC.Core.TopAbs import TopAbs_FACE
        from OCC.Core.TopExp import TopExp_Explorer
        from OCC.Core.TopoDS import TopoDS_Compound, TopoDS_Shell

        box = BRepPrimAPI_MakeBox(10.0, 10.0, 10.0).Solid()
        builder = BRep_Builder()
        shell = TopoDS_Shell()
        builder.MakeShell(shell)
        walk = TopExp_Explorer(box, TopAbs_FACE)
        skipped = False
        while walk.More():
            if not skipped:
                skipped = True
            else:
                builder.Add(shell, walk.Current())
            walk.Next()
        shell.Closed(True)
        compound = TopoDS_Compound()
        builder.MakeCompound(compound)
        builder.Add(compound, box)
        builder.Add(compound, shell)
        path = tmp_path / 'solid_and_closed_shell.stp'
        writer = STEPControl_Writer()
        assert int(writer.Transfer(compound, STEPControl_AsIs)) == int(IFSelect_RetDone)
        assert int(writer.Write(str(path))) == int(IFSelect_RetDone)
        text = path.read_text(encoding='utf-8')
        assert text.count('CLOSED_SHELL') >= 2
        assert 'MANIFOLD_SOLID_BREP' in text
        with pytest.raises(StepImportError, match='free edges'):
            read_step_compound(path)

    @pytest.mark.xfail(
        strict=True,
        reason=(
            "STEPControl_Reader's default shape processing is FixShape "
            "(FromSTEP.exec.op). It reorients a reversed ADVANCED_FACE "
            "before the import checks run. pythonocc 7.9 does not wrap "
            "ShapeProcess::OperationsFlags or DE_ShapeFixParameters, so "
            "an empty read.step.sequence and SetShapeProcessFlags cannot "
            "disable that repair. The reader's own repair still runs."
        ),
    )
    def test_reversed_face_is_refused(self, tmp_path):
        """A STEP face stored reversed should fail the import check.

        This is expected to fail until the reader's FixShape pass can
        be turned off. ``strict=True`` makes an unexpected pass a
        failure, so the day the repair stops the test has to be updated.
        """
        import re

        from OCC.Core.BRepPrimAPI import BRepPrimAPI_MakeBox
        from OCC.Core.IFSelect import IFSelect_RetDone
        from OCC.Core.STEPControl import STEPControl_AsIs, STEPControl_Writer

        box = BRepPrimAPI_MakeBox(10.0, 10.0, 10.0).Solid()
        path = tmp_path / 'reversed_face.stp'
        writer = STEPControl_Writer()
        assert int(writer.Transfer(box, STEPControl_AsIs)) == int(IFSelect_RetDone)
        assert int(writer.Write(str(path))) == int(IFSelect_RetDone)
        text = path.read_text(encoding='utf-8')

        def _flip(match):
            flag = match.group(1)
            flipped = '.F.' if flag == '.T.' else '.T.'
            return match.group(0).replace(flag, flipped, 1)

        edited, count = re.subn(
            r"ADVANCED_FACE\([^;]*(\.[TF]\.)\);",
            _flip,
            text,
            count=1,
        )
        assert count == 1
        path.write_text(edited, encoding='utf-8')
        with pytest.raises(StepImportError):
            read_step_compound(path)
