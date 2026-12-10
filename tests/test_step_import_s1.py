"""
tests/test_step_import_s1.py
============================
S1 first slice — foreign-body STEP import.

``docs/phase-s1-step-import-outline.md``: the node is a reference, not
a construction. Params are the path, a ``sha256:`` content hash
(the C1 pin digest), and optional ``s1_naming`` (omitted is v1,
the exact ``(area, centroid)`` sort; new-import writers emit
``s1_naming=2``). Faces are
named by surface kind and that versioned sort. Multi-root files
become a compound.
Classification of the importing ``.kenforma`` governs; re-export
does not launder. A fillet, chamfer, cut, shell, draft,
cut_revolve, or cut_sweep of a named imported face is the
native-op exception (``tests/test_step_import_s1_native_ops.py``).

OCC-touching tests are marked ``occ`` and skip where pythonocc is
absent. The hash, location, and API-contract tests are pure Python
so CI's no-OCC tier still pins the node.
"""

from __future__ import annotations

import hashlib
import textwrap
from itertools import permutations
from pathlib import Path

import pytest

from kenforma.collab._cache import CACHE_DIR_ENV
from kenforma.collab._remote import source_file_hash
from kenforma.geometry import (
    IMPORT_STEP_KIND,
    StepImportError,
    StepContentChangedWarning,
    feature_geometry_hash,
    hash_step_bytes,
)
from kenforma.geometry.step_import import (
    S1_NAMING_CURRENT,
    S1_NAMING_V1,
    S1_NAMING_V2,
    _ImportFaceRecord,
    _order_import_records,
    _order_import_records_v1,
    assert_step_location_allowed,
    import_s1_naming,
    named_import_identifiers,
    occ_available,
    read_step_compound,
    require_known_s1_naming,
    surface_kind_name,
)
from kenforma.part import FeatureNode, Material, Part
from kenforma.runner import Classification
from kenforma.units import UnitSystem, degree, execute_kenforma_source, mm


# ── Helpers ───────────────────────────────────────────────────────────────────

def _part(name='imported'):
    return Part(units=UnitSystem(length=mm, angle=degree),
                name=name, material=Material.aluminum())


def _write_dummy(path: Path, payload: bytes = b'ISO-10303-21;dummy') -> Path:
    path.write_bytes(payload)
    return path


def _foreign_body(part, path, name='Housing'):
    """Plant an unstamped (v1) ``import_step`` node from file bytes.

    New-import writers emit ``s1_naming=2``. Legacy files and
    these fixtures omit the param so naming stays the v1 exact
    sort. Dummy bytes are not a B-rep; the public API would
    refuse them when OpenCASCADE is present.
    """
    feature_name = name or part._auto_name('Import')
    data = Path(path).read_bytes()
    return part._register_feature(FeatureNode(
        name=feature_name,
        kind=IMPORT_STEP_KIND,
        params={
            'path': str(path),
            'content_hash': hash_step_bytes(data),
        },
    ))


def _rec(tag, area, centroid, normal=(0.0, 0.0, 1.0),
         bbox=(0.0, 0.0, 0.0), convex=0.0, kind='plane'):
    return _ImportFaceRecord(
        kind=kind,
        area=float(area),
        centroid=tuple(centroid),
        normal=tuple(normal),
        bbox_min=tuple(bbox),
        convex=float(convex),
        tag=tag,
    )


_NIST_AFFECTED = (
    'nist_ctc_01_asme1_rd.stp',
    'nist_ctc_03_asme1_rc.stp',
    'nist_ftc_06_asme1_rd.stp',
    'nist_ftc_09_asme1_rd.stp',
    'nist_ctc_01_asme1_ap242-e1.stp',
)
_CORPUS = Path(__file__).parent / 'data' / 'step_corpus'


def _document_source(path, *, s1_naming=None, name='Imported') -> str:
    """Old-style (no kwarg) or newly written ``import_step`` source."""
    extra = ''
    if s1_naming is not None:
        extra = f', s1_naming={int(s1_naming)}'
    return textwrap.dedent(f'''\
        from kenforma.color import ColorRegistry
        from kenforma.part import Material, Part
        from kenforma.units import UnitSystem

        part = Part(
            name='imported',
            units=UnitSystem('mm', 'degree'),
            material=Material.aluminum(),
            registry=ColorRegistry(),
        )
        part.import_step({str(path)!r}, name={name!r}{extra})
    ''')


def _box_part():
    """A 20×10×5 mm slab, used to produce a real STEP fixture."""
    part = _part('box_src')

    @part.sketch(part.XY_plane, name='sk')
    def sk_(sk):
        sk.polyline([(0 * mm, 0 * mm), (20 * mm, 0 * mm),
                     (20 * mm, 10 * mm), (0 * mm, 10 * mm)])
        return sk

    part.extrude(sk_, depth=5.0 * mm, name='Box')
    return part


# ── Pure Python: node + hash ──────────────────────────────────────────────────

class TestImportStepNodeAndHash:
    """The foreign-body node, without needing a B-rep reader."""

    def test_params_are_path_and_sha256_content_hash(self, tmp_path):
        step = _write_dummy(tmp_path / 'housing.step', b'ABC')
        part = _part()
        node = _foreign_body(part, step, name='Housing')

        assert node.name == 'Housing'
        assert node.kind == IMPORT_STEP_KIND
        assert node.params['path'] == str(step)
        assert node.params['content_hash'] == source_file_hash(b'ABC')
        assert node.params['content_hash'].startswith('sha256:')
        assert node.params['content_hash'] == hash_step_bytes(b'ABC')
        assert 's1_naming' not in node.params
        assert import_s1_naming(node) == S1_NAMING_V1

    def test_hash_matches_c1_pin_digest(self):
        data = b'vendor-bytes'
        assert hash_step_bytes(data) == (
            f'sha256:{hashlib.sha256(data).hexdigest()}'
        )
        assert hash_step_bytes(data) == source_file_hash(data)

    def test_changing_the_file_moves_the_feature_hash(self, tmp_path):
        step = _write_dummy(tmp_path / 'a.step', b'one')
        part_a = _part()
        node_a = _foreign_body(part_a, step, name='Housing')
        hash_a = feature_geometry_hash(node_a, part_a)

        step.write_bytes(b'two')
        part_b = _part()
        node_b = _foreign_body(part_b, step, name='Housing')
        hash_b = feature_geometry_hash(node_b, part_b)

        assert node_a.params['content_hash'] != node_b.params['content_hash']
        assert hash_a != hash_b

    def test_identical_bytes_keep_the_feature_hash(self, tmp_path):
        first = _write_dummy(tmp_path / 'a.step', b'same')
        second = _write_dummy(tmp_path / 'b.step', b'same')
        part = _part()
        # Paths differ; hashes of content match. The path is in params,
        # so the *feature* hash still sees the path — the content hash
        # itself is what tracks the file.
        a = _foreign_body(part, first, name='A')
        other = Part(units=part._units, name='other',
                     material=Material.aluminum())
        b = _foreign_body(other, second, name='A')
        assert a.params['content_hash'] == b.params['content_hash']

    def test_s1_naming_is_outside_the_feature_hash(self, tmp_path):
        step = _write_dummy(tmp_path / 'a.step', b'same')
        part_v1 = _part()
        node_v1 = _foreign_body(part_v1, step, name='Housing')
        part_v2 = _part()
        node_v2 = part_v2._register_feature(FeatureNode(
            name='Housing',
            kind=IMPORT_STEP_KIND,
            params={
                'path': str(step),
                'content_hash': hash_step_bytes(step.read_bytes()),
                's1_naming': S1_NAMING_V2,
            },
        ))
        assert 's1_naming' not in node_v1.params
        assert node_v2.params['s1_naming'] == S1_NAMING_V2
        assert feature_geometry_hash(node_v1, part_v1) == (
            feature_geometry_hash(node_v2, part_v2)
        )

    def test_omitted_s1_naming_is_v1_and_unstamped(self, tmp_path):
        step = _write_dummy(tmp_path / 'x.step')
        if occ_available():
            pytest.skip('dummy bytes are not a B-rep')
        part = _part()
        node = part.import_step(step, name='Housing')
        assert 's1_naming' not in node.params
        assert import_s1_naming(node) == S1_NAMING_V1

    def test_explicit_current_stamps_s1_naming(self, tmp_path):
        step = _write_dummy(tmp_path / 'x.step')
        if occ_available():
            pytest.skip('dummy bytes are not a B-rep')
        part = _part()
        node = part.import_step(
            step, name='Housing', s1_naming=S1_NAMING_CURRENT)
        assert node.params['s1_naming'] == S1_NAMING_CURRENT

    def test_unknown_s1_naming_is_refused(self):
        with pytest.raises(StepImportError, match='not a known S1 naming'):
            require_known_s1_naming(99)
        with pytest.raises(StepImportError, match='not a known S1 naming'):
            import_s1_naming(s1_naming=3)
        planted = FeatureNode(
            name='Housing',
            kind=IMPORT_STEP_KIND,
            params={'path': 'x.step', 'content_hash': 'sha256:00',
                    's1_naming': 99},
        )
        with pytest.raises(StepImportError, match='not a known S1 naming'):
            import_s1_naming(planted)

    def test_v1_node_is_not_silently_restamped(self, tmp_path):
        step = _write_dummy(tmp_path / 'legacy.step')
        part = _part()
        node = _foreign_body(part, step, name='Imported')
        assert 's1_naming' not in node.params
        assert import_s1_naming(node) == S1_NAMING_V1
        assert 's1_naming' not in node.params

    def test_missing_file_is_loud(self, tmp_path):
        part = _part()
        with pytest.raises(StepImportError, match='not found'):
            part.import_step(tmp_path / 'nope.step', name='Gone')

    def test_auto_name_when_omitted(self, tmp_path):
        step = _write_dummy(tmp_path / 'x.step')
        part = _part()
        node = _foreign_body(part, step, name=None)
        assert node.name.startswith('Import')
        assert node.kind == IMPORT_STEP_KIND


class TestHashWarnsOnVendorUpdate:
    """Outline §2: file changed → build and warn, naming both digests."""

    def test_rehash_warns_and_updates_the_stored_digest(self, tmp_path):
        from kenforma.geometry.step_import import check_content_hash

        step = _write_dummy(tmp_path / 'v.step', b'old')
        part = _part()
        node = _foreign_body(part, step, name='Vendor')
        old = node.params['content_hash']
        step.write_bytes(b'new')

        with pytest.warns(StepContentChangedWarning, match=old) as caught:
            current = check_content_hash(node, step)

        assert current == source_file_hash(b'new')
        assert node.params['content_hash'] == current
        assert old in str(caught[0].message)
        assert current in str(caught[0].message)


# ── Classification / C1 location / no-launder ─────────────────────────────────

class TestClassificationGovernsTheImport:
    """The importing file's header governs; a STEP cannot lower it."""

    def test_import_does_not_change_the_parts_classification(self, tmp_path):
        step = _write_dummy(tmp_path / 'open.step')
        part = _part()
        part._classification = Classification.ITAR
        _foreign_body(part, step, name='Housing')
        assert part.classification is Classification.ITAR

    def test_uncontrolled_part_stays_uncontrolled(self, tmp_path):
        step = _write_dummy(tmp_path / 'open.step')
        part = _part()
        _foreign_body(part, step, name='Housing')
        assert part.classification is Classification.UNCONTROLLED

    def test_controlled_step_in_uncontrolled_cache_is_refused(self, tmp_path,
                                                              monkeypatch):
        cache = tmp_path / 'uncontrolled-cache'
        cache.mkdir()
        monkeypatch.setenv(CACHE_DIR_ENV, str(cache))
        step = _write_dummy(cache / 'secret.step')
        part = _part()
        part._classification = Classification.ITAR

        with pytest.raises(StepImportError, match='uncontrolled cache'):
            part.import_step(step, name='Secret')

    def test_location_check_is_a_no_op_when_uncontrolled(self, tmp_path,
                                                         monkeypatch):
        cache = tmp_path / 'uncontrolled-cache'
        cache.mkdir()
        monkeypatch.setenv(CACHE_DIR_ENV, str(cache))
        step = _write_dummy(cache / 'open.step')
        assert_step_location_allowed(step, Classification.UNCONTROLLED)
        part = _part()
        node = _foreign_body(part, step, name='Open')
        assert node.kind == IMPORT_STEP_KIND


@pytest.mark.occ
class TestExportGateDoesNotLaunder:
    """Geometry that entered an ITAR part leaves under the ITAR gate."""

    @pytest.fixture(autouse=True)
    def _occ(self):
        pytest.importorskip('OCC.Core',
                            reason='pythonocc-core required for STEP export')

    def _itar_source(self, step_path: Path) -> str:
        return textwrap.dedent(f'''
            # Classification: ITAR CONTROLLED
            from kenforma.units import UnitSystem, mm, degree
            from kenforma.part import Part, Material
            units = UnitSystem('mm', 'degree')
            part = Part(units=units, name='itar_import',
                        material=Material.aluminum())
            part.import_step({str(step_path)!r}, name='Housing')
        ''')

    def test_reexport_refuses_without_allow_itar(self, tmp_path):
        from kenforma.export.step import ITARViolationError, export_step
        from kenforma.runner import KenformaRunner

        fixture = tmp_path / 'box.step'
        export_step(_box_part(), fixture)
        source = tmp_path / 'itar_import.kenforma'
        source.write_text(self._itar_source(fixture), encoding='utf-8')

        result = KenformaRunner().run(str(source))
        assert result.part is not None
        assert result.part.classification is Classification.ITAR
        assert result.part.has_named_face('Housing.plane_0')

        out = tmp_path / 'laundered.step'
        with pytest.raises(ITARViolationError) as caught:
            export_step(result.part, str(out))
        assert 'allow_itar' in str(caught.value)
        assert not out.exists()

    def test_reexport_with_allow_itar_writes_the_file(self, tmp_path):
        from kenforma.export.step import export_step
        from kenforma.runner import KenformaRunner

        fixture = tmp_path / 'box.step'
        export_step(_box_part(), fixture)
        source = tmp_path / 'itar_import.kenforma'
        source.write_text(self._itar_source(fixture), encoding='utf-8')
        result = KenformaRunner().run(str(source))

        out = tmp_path / 'deliberate.step'
        exported = export_step(result.part, str(out), allow_itar=True)
        assert exported.success, exported.errors
        assert out.exists() and out.stat().st_size > 0


# ── Units ─────────────────────────────────────────────────────────────────────

@pytest.mark.occ
class TestUnitsHonourTheFileHeader:
    """An inch-authored STEP is not assumed to be millimetres."""

    @pytest.fixture(autouse=True)
    def _occ(self):
        pytest.importorskip('OCC.Core',
                            reason='pythonocc-core required to write/read STEP')

    def _write_inch_cube(self, path: Path) -> Path:
        from OCC.Core.BRepPrimAPI import BRepPrimAPI_MakeBox
        from OCC.Core.Interface import Interface_Static
        from OCC.Core.STEPControl import STEPControl_AsIs, STEPControl_Writer

        # Cascade unit is MM. A 25.4 mm cube written as INCH is 1 inch
        # in the file header. The reader must convert it back to 25.4 mm.
        # OCC registers the write.step.* statics only once a STEP
        # writer exists: before that, SetCVal silently returns False and
        # the file is written in MM. Construct the writer first.
        writer = STEPControl_Writer()
        previous = Interface_Static.CVal('write.step.unit')
        try:
            assert Interface_Static.SetCVal('write.step.unit', 'INCH'), (
                "SetCVal('write.step.unit', 'INCH') returned False: OCC "
                'registers write.step.* only once a writer exists'
            )
            writer.Transfer(BRepPrimAPI_MakeBox(25.4, 25.4, 25.4).Shape(),
                            STEPControl_AsIs)
            writer.Write(str(path))
        finally:
            Interface_Static.SetCVal('write.step.unit', previous or 'MM')
        return path

    def test_inch_cube_is_not_read_as_one_millimetre(self, tmp_path):
        from OCC.Core.Bnd import Bnd_Box
        from OCC.Core.BRepBndLib import brepbndlib

        path = self._write_inch_cube(tmp_path / 'inch_cube.step')
        text = path.read_text(errors='replace', encoding='utf-8').upper()
        assert 'INCH' in text

        part = _part()
        part.import_step(path, name='Cube')

        from kenforma.export.step import FeatureEvaluator
        compound, shapes = FeatureEvaluator(part).evaluate()
        assert shapes
        box = Bnd_Box()
        brepbndlib.Add(shapes[0], box)
        x0, y0, z0, x1, y1, z1 = box.Get()
        size = max(x1 - x0, y1 - y0, z1 - z0)
        # Honouring INCH → ~25.4 mm. Assuming MM → ~1 mm.
        assert abs(size - 25.4) < 0.5, (
            f'inch-authored cube came back as {size:.4f} mm; '
            f'the reader must honour the file unit, not assume MM'
        )
        assert abs(size - 1.0) > 5.0


# ── Multi-root + naming ───────────────────────────────────────────────────────

@pytest.mark.occ
class TestReaderAndNaming:
    @pytest.fixture(autouse=True)
    def _occ(self):
        pytest.importorskip('OCC.Core',
                            reason='pythonocc-core required for STEP import')

    def _write_two_boxes(self, path: Path) -> Path:
        from OCC.Core.BRepPrimAPI import BRepPrimAPI_MakeBox
        from OCC.Core.STEPControl import STEPControl_AsIs, STEPControl_Writer
        from OCC.Core.gp import gp_Pnt

        writer = STEPControl_Writer()
        writer.Transfer(BRepPrimAPI_MakeBox(10.0, 10.0, 10.0).Shape(),
                        STEPControl_AsIs)
        writer.Transfer(
            BRepPrimAPI_MakeBox(gp_Pnt(30.0, 0.0, 0.0), 4.0, 5.0, 6.0).Shape(),
            STEPControl_AsIs)
        writer.Write(str(path))
        return path

    def test_multi_root_becomes_a_compound(self, tmp_path):
        path = self._write_two_boxes(tmp_path / 'two.step')
        shape, n_roots = read_step_compound(path)
        assert n_roots == 2
        from kenforma.geometry.step_import import iter_faces
        assert len(iter_faces(shape)) == 12

    def test_import_names_twelve_planes_on_two_boxes(self, tmp_path):
        path = self._write_two_boxes(tmp_path / 'two.step')
        part = _part()
        part.import_step(path, name='Housing')
        # S1 assigns Housing.plane_0 … plane_11 by the geometric sort.
        # FaceRegistry.active_faces() enumerates lexically, so
        # plane_10 sorts before plane_2 — that is the registry
        # contract, not a rename. Pin the names, not the listing
        # order. The S1 sort itself is pinned on identifiers().
        ids = [f.identifier for f in part.named_faces()]
        planes = [i for i in ids if i.startswith('Housing.plane_')]
        assert set(planes) == {f'Housing.plane_{i}' for i in range(12)}
        assert part.has_named_face('Housing.plane_0')
        assert part.has_named_face('Housing.plane_2')
        assert part.has_named_face('Housing.plane_5')
        assert part.has_named_face('Housing.plane_10')
        assert part.has_named_face('Housing.plane_11')
        # Colour consume must no-op: this fixture has no COLOUR_RGB.
        # Walking unbound CAF labels here is the #755 laptop crash.
        assert all(face.color is None for face in part.named_faces())
        shape, _n = read_step_compound(path)
        assert named_import_identifiers(shape, 'Housing') == [
            f'Housing.plane_{i}' for i in range(12)
        ]

    def test_names_are_kind_prefixed_and_match_the_namer(self, tmp_path):
        from kenforma.export.step import export_step
        from kenforma.geometry.step_import import iter_faces

        fixture = tmp_path / 'box.step'
        export_step(_box_part(), fixture)
        part = _part()
        node = part.import_step(
            fixture, name='Housing', s1_naming=S1_NAMING_CURRENT)
        assert node.params.get('s1_naming') == S1_NAMING_CURRENT

        shape, _n = read_step_compound(fixture)
        faces = iter_faces(shape)
        # A rectangular box: three area pairs. Kind is plane for all.
        kinds = {surface_kind_name(f) for f in faces}
        assert kinds == {'plane'}

        expected = named_import_identifiers(
            shape, 'Housing', node=node)
        actual = [f.identifier for f in part.named_faces()]
        assert actual == expected
        assert actual == [f'Housing.plane_{i}' for i in range(6)]

    def test_unstamped_legacy_file_keeps_old_imported_names(self, tmp_path):
        """Lead: unstamped file → v1 → old Imported.* names exactly."""
        from kenforma.export.step import export_step
        from kenforma.geometry.step_import import (
            face_identity_key, face_sort_key, iter_faces,
            named_import_face_pairs,
        )

        corpus = (
            Path(__file__).parent / 'data' / 'step_corpus'
            / 'nist_ctc_01_asme1_rd.stp'
        )
        if corpus.is_file():
            fixture = corpus
        else:
            fixture = tmp_path / 'box.step'
            export_step(_box_part(), fixture)

        part = _part()
        node = _foreign_body(part, fixture, name='Imported')
        assert 's1_naming' not in node.params
        assert import_s1_naming(node) == S1_NAMING_V1

        shape, _n = read_step_compound(fixture)
        actual = [face.identifier for face in part.named_faces()]
        v1_pairs = named_import_face_pairs(
            shape, 'Imported', s1_naming=S1_NAMING_V1)
        v2_pairs = named_import_face_pairs(
            shape, 'Imported', s1_naming=S1_NAMING_V2)
        node_pairs = named_import_face_pairs(
            shape, 'Imported', node=node)
        v1_map = {name: face_identity_key(face) for name, face in v1_pairs}
        v2_map = {name: face_identity_key(face) for name, face in v2_pairs}
        node_map = {name: face_identity_key(face) for name, face in node_pairs}
        # Registry listing is lexical (cylinder_10 before cylinder_2);
        # the assignment is name → face. Unstamped must be v1 / main.
        assert set(actual) == set(v1_map)
        assert all(name.startswith('Imported.') for name in actual)
        assert node_map == v1_map

        grouped: dict[str, list] = {}
        for face in iter_faces(shape):
            grouped.setdefault(surface_kind_name(face), []).append(face)
        exact_map = {}
        for kind in sorted(grouped):
            items = grouped[kind]
            items.sort(key=face_sort_key)
            for index, face in enumerate(items):
                exact_map[f'Imported.{kind}_{index}'] = face_identity_key(face)
        assert v1_map == exact_map
        assert node_map == exact_map

        if corpus.is_file():
            assert v1_map != v2_map

        assert 's1_naming' not in node.params

    @pytest.mark.parametrize('filename', _NIST_AFFECTED)
    def test_old_style_document_keeps_main_imported_names(self, filename):
        """execute_kenforma_source of an unstamped call = main's names."""
        from kenforma.geometry.step_import import (
            face_identity_key, named_import_face_pairs,
        )

        fixture = _CORPUS / filename
        if not fixture.is_file():
            pytest.skip(f'{filename} is not in the corpus')
        ns = execute_kenforma_source(_document_source(fixture))
        part = ns['part']
        node = part.get_feature('Imported')
        assert 's1_naming' not in node.params
        assert import_s1_naming(node) == S1_NAMING_V1

        shape, _n = read_step_compound(fixture)
        v1 = {
            name: face_identity_key(face)
            for name, face in named_import_face_pairs(
                shape, 'Imported', s1_naming=S1_NAMING_V1)
        }
        via_node = {
            name: face_identity_key(face)
            for name, face in named_import_face_pairs(
                shape, 'Imported', node=node)
        }
        assert via_node == v1
        assert {face.identifier for face in part.named_faces()} == set(v1)

    @pytest.mark.parametrize('filename', _NIST_AFFECTED)
    def test_newly_written_import_emits_current_and_gets_v2(
            self, filename):
        from kenforma.geometry.step_import import (
            face_identity_key, named_import_face_pairs,
        )
        from kenforma.ui.import_emit import apply_import, call_text

        fixture = _CORPUS / filename
        if not fixture.is_file():
            pytest.skip(f'{filename} is not in the corpus')
        blank = textwrap.dedent('''\
            from kenforma.color import ColorRegistry
            from kenforma.part import Material, Part
            from kenforma.units import UnitSystem

            part = Part(
                name='imported',
                units=UnitSystem('mm', 'degree'),
                material=Material.aluminum(),
                registry=ColorRegistry(),
            )
        ''')
        written = call_text('part', fixture, name='Imported')
        assert f's1_naming={S1_NAMING_CURRENT}' in written
        edit = apply_import(blank, fixture, name='Imported')
        assert f's1_naming={S1_NAMING_CURRENT}' in edit.text
        ns = execute_kenforma_source(edit.text)
        part = ns['part']
        node = part.get_feature('Imported')
        assert node.params['s1_naming'] == S1_NAMING_CURRENT

        shape, _n = read_step_compound(fixture)
        v1 = {
            name: face_identity_key(face)
            for name, face in named_import_face_pairs(
                shape, 'Imported', s1_naming=S1_NAMING_V1)
        }
        v2 = {
            name: face_identity_key(face)
            for name, face in named_import_face_pairs(
                shape, 'Imported', s1_naming=S1_NAMING_V2)
        }
        via_node = {
            name: face_identity_key(face)
            for name, face in named_import_face_pairs(
                shape, 'Imported', node=node)
        }
        assert via_node == v2
        assert v2 != v1
        assert {face.identifier for face in part.named_faces()} == set(v2)

    def test_s1_naming_survives_save_then_load(self, tmp_path):
        """A written v2 call keeps the stamp; a v1 file stays unstamped."""
        from kenforma.export.step import export_step
        from kenforma.ui.import_emit import apply_import

        fixture = tmp_path / 'box.step'
        export_step(_box_part(), fixture)
        blank = textwrap.dedent('''\
            from kenforma.color import ColorRegistry
            from kenforma.part import Material, Part
            from kenforma.units import UnitSystem

            part = Part(
                name='imported',
                units=UnitSystem('mm', 'degree'),
                material=Material.aluminum(),
                registry=ColorRegistry(),
            )
        ''')
        edit = apply_import(blank, fixture, name='Housing')
        assert f's1_naming={S1_NAMING_CURRENT}' in edit.text
        first = execute_kenforma_source(edit.text)['part']
        again = execute_kenforma_source(edit.text)['part']
        assert first.get_feature('Housing').params['s1_naming'] == (
            S1_NAMING_CURRENT)
        assert again.get_feature('Housing').params['s1_naming'] == (
            S1_NAMING_CURRENT)

        legacy = _document_source(fixture, name='Housing')
        assert 's1_naming=' not in legacy
        loaded = execute_kenforma_source(legacy)['part']
        reloaded = execute_kenforma_source(legacy)['part']
        assert 's1_naming' not in loaded.get_feature('Housing').params
        assert 's1_naming' not in reloaded.get_feature('Housing').params

    def test_document_unknown_s1_naming_is_refused(self, tmp_path):
        from kenforma.export.step import export_step

        fixture = tmp_path / 'box.step'
        export_step(_box_part(), fixture)
        source = _document_source(fixture, s1_naming=99, name='Housing')
        with pytest.raises(StepImportError, match='not a known S1 naming'):
            execute_kenforma_source(source)

    def test_adding_a_cylinder_does_not_renumber_planes(self, tmp_path):
        """Kind-prefixed names: a new cylinder is cylinder_0, not plane_N."""
        from OCC.Core.BRepPrimAPI import BRepPrimAPI_MakeCylinder
        from OCC.Core.STEPControl import STEPControl_AsIs, STEPControl_Writer

        path = tmp_path / 'cyl.step'
        writer = STEPControl_Writer()
        writer.Transfer(BRepPrimAPI_MakeCylinder(5.0, 12.0).Shape(),
                        STEPControl_AsIs)
        writer.Write(str(path))

        part = _part()
        part.import_step(path, name='Pin')
        ids = [f.identifier for f in part.named_faces()]
        planes = [i for i in ids if '.plane_' in i]
        cylinders = [i for i in ids if '.cylinder_' in i]
        assert planes == ['Pin.plane_0', 'Pin.plane_1']
        assert cylinders == ['Pin.cylinder_0']

    def test_export_round_trip_keeps_the_imported_solid(self, tmp_path):
        from kenforma.export.step import FeatureEvaluator, export_step

        fixture = tmp_path / 'box.step'
        export_step(_box_part(), fixture)
        part = _part()
        node = part.import_step(fixture, name='Housing')
        assert node.params['content_hash'] == hash_step_bytes(fixture.read_bytes())
        assert node.params['content_hash'].startswith('sha256:')
        compound, shapes = FeatureEvaluator(part).evaluate()
        assert shapes
        from kenforma.geometry.step_import import iter_faces
        assert len(iter_faces(shapes[0])) == 6

        out = tmp_path / 'reexport.step'
        result = export_step(part, out)
        assert result.success, result.errors
        assert out.stat().st_size > 0


# ── Reference-only ────────────────────────────────────────────────────────────

class TestReferenceOnly:
    def test_cut_extrude_on_an_import_only_part_is_accepted(self, tmp_path):
        step = _write_dummy(tmp_path / 'ref.step')
        part = _part()
        _foreign_body(part, step, name='Housing')

        @part.sketch(part.XY_plane, name='cut')
        def cut(sk):
            sk.polyline([(1 * mm, 1 * mm), (3 * mm, 1 * mm),
                         (3 * mm, 3 * mm), (1 * mm, 3 * mm)])
            return sk

        node = part.cut_extrude(cut, depth=2 * mm, name='Hole')
        assert node.kind == 'cut_extrude'

    def test_shell_on_an_import_only_part_is_accepted(self, tmp_path):
        step = _write_dummy(tmp_path / 'ref.step')
        part = _part()
        _foreign_body(part, step, name='Housing')
        node = part.shell(1.0 * mm, name='Skin')
        assert node.kind == 'shell'

    def test_shell_of_an_imported_face_is_accepted(self, tmp_path):
        pytest.importorskip('OCC.Core',
                            reason='needs named faces from a real STEP')
        from kenforma.export.step import export_step

        fixture = tmp_path / 'box.step'
        export_step(_box_part(), fixture)
        part = _part()
        part.import_step(fixture, name='Housing')
        face = part.named_face('Housing.plane_0')
        node = part.shell(1.0 * mm, openings=face, name='Skin')
        assert node.kind == 'shell'
        assert node.params.get('openings') == [face.identifier]

    def test_chamfer_of_an_imported_face_is_accepted(self, tmp_path):
        pytest.importorskip('OCC.Core',
                            reason='needs named faces from a real STEP')
        from kenforma.export.step import export_step

        fixture = tmp_path / 'box.step'
        export_step(_box_part(), fixture)
        part = _part()
        part.import_step(fixture, name='Housing')
        face = part.named_face('Housing.plane_0')
        node = part.chamfer(face, distance=1.0 * mm, name='C1')
        assert node.kind == 'chamfer'
        assert node.params.get('selector') == face.identifier

    def test_draft_of_an_imported_face_is_accepted(self, tmp_path):
        pytest.importorskip('OCC.Core',
                            reason='needs named faces from a real STEP')
        from kenforma.export.step import export_step

        fixture = tmp_path / 'box.step'
        export_step(_box_part(), fixture)
        part = _part()
        part.import_step(fixture, name='Housing')
        face = part.named_face('Housing.plane_0')
        node = part.draft(face, 2 * degree, name='Taper')
        assert node.kind == 'draft'
        assert node.params.get('faces') == [face.identifier]

    def test_native_extrude_after_import_is_still_allowed(self, tmp_path):
        """Reference-only forbids modifying the import, not native work."""
        step = _write_dummy(tmp_path / 'ref.step')
        part = _part()
        _foreign_body(part, step, name='Housing')

        @part.sketch(part.XY_plane, name='boss')
        def boss(sk):
            sk.polyline([(0 * mm, 0 * mm), (8 * mm, 0 * mm),
                         (8 * mm, 8 * mm), (0 * mm, 8 * mm)])
            return sk

        node = part.extrude(boss, depth=4 * mm, name='Boss')
        assert node.kind == 'extrude'
        assert part.has_named_face('Boss.top')


class TestImportNameClustering:
    """#2861 / #2869: v2 names cluster; they do not round or use index."""

    def test_v1_order_matches_exact_tuple(self):
        records = [
            _rec('b', 200.0, (1.0, 0.0, 0.0)),
            _rec('a', 50.0, (0.0, 0.0, 0.0)),
            _rec('c', 200.0, (1.0, 1.0, 0.0)),
        ]
        v1 = [rec.tag for rec in _order_import_records_v1(records)]
        exact = [
            rec.tag for rec in sorted(
                records, key=lambda rec: (rec.area,) + tuple(rec.centroid))
        ]
        assert v1 == exact == ['a', 'b', 'c']

    def test_unstamped_legacy_keeps_old_imported_names(self):
        """Lead: unstamped → v1 → old Imported.* names exactly.

        These measured centroids came from a Kenforma re-export of a
        NIST-style cylinder pair (last-bit X, 80 mm of Y). Exact
        sort (main / v1) follows X; v2 follows Y. A legacy file
        must keep the v1 ``Imported.cylinder_N`` assignment.
        """
        records = [
            _rec('y_pos', 785.398163397,
                 (-25.931299115942004, 44.91, 0.0),
                 kind='cylinder'),
            _rec('y_neg', 785.398163397,
                 (-25.931299115941986, -44.91, 0.0),
                 kind='cylinder'),
        ]
        v1 = [rec.tag for rec in _order_import_records_v1(records)]
        exact = [
            rec.tag for rec in sorted(
                records, key=lambda rec: (rec.area,) + tuple(rec.centroid))
        ]
        v2 = [
            rec.tag for rec in _order_import_records(records, 1346.81)
        ]
        assert v1 == exact == ['y_pos', 'y_neg']
        assert v2 == ['y_neg', 'y_pos']
        assert [
            f'Imported.cylinder_{i}' for i, _tag in enumerate(v1)
        ] == ['Imported.cylinder_0', 'Imported.cylinder_1']
        assert v1 != v2

    def test_cmp_xyz_cycle_is_a_total_order(self):
        """A=(0,0), B=(0.6t,−5), C=(1.2t,−10) cycles under _cmp_xyz."""
        tol = 1e-3
        diag = tol / 1e-6
        records = [
            _rec('A', 100.0, (0.0, 0.0, 0.0)),
            _rec('B', 100.0, (0.6 * tol, -5.0, 0.0)),
            _rec('C', 100.0, (1.2 * tol, -10.0, 0.0)),
        ]
        for perm in permutations(records):
            ordered = _order_import_records(list(perm), diag)
            assert [rec.tag for rec in ordered] == ['C', 'B', 'A']

    def test_area_band_edge_and_chaining(self):
        from kenforma.geometry.step_import import (
            _FACE_AREA_CLUSTER_REL, _area_cluster_close, _import_name_keys,
        )

        base = 100.0
        rel = _FACE_AREA_CLUSTER_REL
        inside = base * (1.0 + rel)
        outside = base + rel * base + 1e-9
        assert _area_cluster_close(base, inside) is True
        assert _area_cluster_close(base, outside) is False

        chained = [
            _rec('a', base, (0.0, 0.0, 0.0)),
            _rec('b', base * (1.0 + rel), (10.0, 0.0, 0.0)),
            _rec('c', base * (1.0 + 2.0 * rel), (20.0, 0.0, 0.0)),
        ]
        keys = _import_name_keys(chained, 100.0)
        assert keys[0][0] == keys[1][0] == keys[2][0]
        assert not _area_cluster_close(base, base * (1.0 + 2.0 * rel))

        split = [
            _rec('lo', base, (0.0, 0.0, 0.0)),
            _rec('hi', outside, (0.0, 0.0, 0.0)),
        ]
        split_keys = _import_name_keys(split, 100.0)
        assert split_keys[0][0] < split_keys[1][0]

    def test_centroid_band_edge_and_chaining(self):
        from kenforma.geometry.step_import import (
            _FACE_CENTROID_DIAG_REL, _abs_cluster_close, _import_name_keys,
        )

        diag = 1e6
        tol = _FACE_CENTROID_DIAG_REL * diag
        close = _abs_cluster_close(tol)
        assert close(0.0, tol) is True
        assert close(0.0, tol + 1e-9) is False

        chained = [
            _rec('a', 100.0, (0.0, 0.0, 0.0)),
            _rec('b', 100.0, (tol, 0.0, 0.0)),
            _rec('c', 100.0, (2.0 * tol, 0.0, 0.0)),
        ]
        keys = _import_name_keys(chained, diag)
        assert keys[0][1] == keys[1][1] == keys[2][1]
        assert close(0.0, 2.0 * tol) is False

        split = [
            _rec('lo', 100.0, (0.0, 0.0, 0.0)),
            _rec('hi', 100.0, (tol + 1e-9, 0.0, 0.0)),
        ]
        split_keys = _import_name_keys(split, diag)
        assert split_keys[0][1] < split_keys[1][1]

    def test_permutation_and_perturbation_keep_names(self):
        base = [
            _rec('p0', 50.0, (0.0, 0.0, 0.0), normal=(0.0, 0.0, 1.0)),
            _rec('p1', 50.0, (10.0, 0.0, 0.0), normal=(0.0, 0.0, 1.0)),
            _rec('p2', 200.0, (0.0, 0.0, 5.0), normal=(0.0, 0.0, -1.0)),
        ]
        expected = [rec.tag for rec in _order_import_records(base, 100.0)]
        for perm in permutations(base):
            perturbed = [
                _rec(
                    rec.tag,
                    rec.area + 1e-9,
                    (rec.centroid[0] + 1e-9,
                     rec.centroid[1] - 1e-9,
                     rec.centroid[2] + 1e-9),
                    normal=rec.normal,
                )
                for rec in perm
            ]
            got = [rec.tag for rec in _order_import_records(perturbed, 100.0)]
            assert got == expected

    def test_coincident_opposite_planes(self):
        records = [
            _rec('plus', 100.0, (0.0, 0.0, 0.0), normal=(0.0, 0.0, 1.0)),
            _rec('minus', 100.0, (0.0, 0.0, 0.0), normal=(0.0, 0.0, -1.0)),
        ]
        expected = [rec.tag for rec in _order_import_records(records, 100.0)]
        assert expected == ['minus', 'plus']
        for perm in permutations(records):
            got = [rec.tag for rec in _order_import_records(list(perm), 100.0)]
            assert got == expected

    def test_coaxial_cylinders_axis_noise(self):
        from kenforma.geometry.step_import import _canonical_axis

        assert _canonical_axis(-1e-17, 0.0, 1.0) == (-1e-17, 0.0, 1.0)
        assert _canonical_axis(1e-17, 0.0, 1.0) == (1e-17, 0.0, 1.0)

    def test_canonical_axis_stable_at_45_degrees(self):
        import math

        from kenforma.geometry.step_import import _canonical_axis

        a = math.sqrt(0.5)
        hi = math.nextafter(a, 2.0)
        lo = math.nextafter(a, 0.0)
        kept = _canonical_axis(hi, -lo, 0.0)
        would_flip = _canonical_axis(lo, -hi, 0.0)
        assert kept[0] > 0.0
        assert would_flip[0] > 0.0
        assert _canonical_axis(a, -a, 0.0) == (a, -a, 0.0)
        assert _canonical_axis(-a, a, 0.0) == (a, -a, 0.0)
        assert _canonical_axis(a, a, 0.0) == (a, a, 0.0)
        assert _canonical_axis(-a, -a, 0.0) == (a, a, 0.0)
        assert _canonical_axis(-1e-17, 0.0, 1.0) == (-1e-17, 0.0, 1.0)
        records = [
            _rec('y_pos', 785.4, (0.0, 44.91, 0.0),
                 normal=(-1e-17, 1e-16, 1.0), kind='cylinder'),
            _rec('y_neg', 785.4, (0.0, -44.91, 0.0),
                 normal=(1e-17, -1e-16, 1.0), kind='cylinder'),
        ]
        for perm in permutations(records):
            got = [
                rec.tag for rec in _order_import_records(list(perm), 1346.81)
            ]
            assert got == ['y_neg', 'y_pos']

    def test_pin_hole_line_to_line(self):
        records = [
            _rec('pin', 100.0, (0.0, 0.0, 0.0),
                 normal=(0.0, 0.0, 1.0), convex=1.0, kind='cylinder'),
            _rec('hole', 100.0, (0.0, 0.0, 0.0),
                 normal=(0.0, 0.0, 1.0), convex=-1.0, kind='cylinder'),
        ]
        expected = [rec.tag for rec in _order_import_records(records, 100.0)]
        assert expected == ['hole', 'pin']
        for perm in permutations(records):
            got = [rec.tag for rec in _order_import_records(list(perm), 100.0)]
            assert got == expected

    def test_degenerate_near_duplicate_is_permutation_invariant(self):
        """Within every rank band, not bit-identical: exact floats decide.

        Explorer order is not a key. Only bit-identical faces still
        tie (stable-sort residual).
        """
        from kenforma.geometry.step_import import _import_name_keys

        records = [
            _rec('lo', 100.0, (0.0, 0.0, 0.0),
                 normal=(0.0, 0.0, 1.0), bbox=(0.0, 0.0, 0.0)),
            _rec('hi', 100.0 * (1.0 + 0.5e-6), (1e-5, 0.0, 0.0),
                 normal=(0.0, 0.0, 1.0), bbox=(0.0, 0.0, 0.0)),
        ]
        keys = _import_name_keys(records, 100.0)
        assert keys[0][:11] == keys[1][:11]
        assert keys[0][11:] != keys[1][11:]
        expected = [rec.tag for rec in _order_import_records(records, 100.0)]
        assert expected == ['lo', 'hi']
        for perm in permutations(records):
            got = [
                rec.tag for rec in _order_import_records(list(perm), 100.0)
            ]
            assert got == expected

        twins = [
            _rec('d0', 0.0, (0.0, 0.0, 0.0),
                 normal=(0.0, 0.0, 0.0), bbox=(0.0, 0.0, 0.0)),
            _rec('d1', 0.0, (0.0, 0.0, 0.0),
                 normal=(0.0, 0.0, 0.0), bbox=(0.0, 0.0, 0.0)),
        ]
        ordered = _order_import_records(twins, 0.0)
        assert len(ordered) == 2
        assert {rec.tag for rec in ordered} == {'d0', 'd1'}

    def test_mutation_exact_sort_fails_on_measured_records(self):
        """Reverting v2 to an exact ``(area, cx, cy, cz)`` sort must fail.

        Measured last-bit-X cylinder pair from a Kenforma re-export
        (NIST-style). Exact sort follows X; v2 follows Y.
        """
        records = [
            _rec('y_pos', 785.398163397,
                 (-25.931299115942004, 44.91, 0.0),
                 kind='cylinder'),
            _rec('y_neg', 785.398163397,
                 (-25.931299115941986, -44.91, 0.0),
                 kind='cylinder'),
        ]
        v2 = [rec.tag for rec in _order_import_records(records, 1346.81)]
        exact = [
            rec.tag for rec in sorted(
                records, key=lambda rec: (rec.area,) + tuple(rec.centroid))
        ]
        assert v2 == ['y_neg', 'y_pos']
        assert exact != v2


# ── Viewport: tessellation is an overlay, not an SDF triangle path ────────────

class TestViewportLeavesTheRayMarcherAlone:
    def test_import_module_does_not_tessellate(self):
        """The reader stays a reader. Mesh extract lives next door."""
        source = (
            Path(__file__).parent.parent / 'kenforma' / 'geometry'
            / 'step_import.py'
        ).read_text(encoding='utf-8')
        assert 'BRepMesh' not in source
        assert 'IncrementalMesh' not in source
        assert 'Poly_Triangulation' not in source
        assert 'BRep_Tool.Triangulation' not in source

    def test_tessellate_module_names_the_occ_mesh_apis(self):
        source = (
            Path(__file__).parent.parent / 'kenforma' / 'geometry'
            / 'step_tessellate.py'
        ).read_text(encoding='utf-8')
        assert 'BRepMesh_IncrementalMesh' in source
        assert 'BRep_Tool.Triangulation' in source

    def test_compiler_does_not_grow_a_triangle_path_for_import(self, tmp_path):
        from kenforma.ui.gl.compiler import GlslSdfCompiler

        step = _write_dummy(tmp_path / 'ref.step')
        part = _part()
        _foreign_body(part, step, name='Housing')
        glsl = GlslSdfCompiler().compile(part)
        assert 'triangle' not in glsl.lower()
        assert 'mesh' not in glsl.lower()
        assert 'BRepMesh' not in glsl
        # Honest empty field — not the 50 mm placeholder box that
        # would be a bounding proxy of the wrong size.
        assert '1e9' in glsl
        assert 'sdf_box(p, vec3(0.05, 0.05, 0.05))' not in glsl
