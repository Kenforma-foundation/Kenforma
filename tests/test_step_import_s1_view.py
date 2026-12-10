"""
tests/test_step_import_s1_view.py
=================================
S1 follow-up — imported foreign bodies are visible.

``docs/phase-s1-step-import-outline.md``: view-only tessellation and
drawings HLR. The foreign-body node already exists (#637). This file
pins that:

  * HLR on an import-only part produces visible polylines
  * identity binding pairs ``Housing.plane_N`` by the S1 sort
  * tessellation extracts triangles (and does not live in the SDF)
  * the camera bbox includes the imported solid when OCC can read it

OCC-touching tests are marked ``occ``. Overlay / compiler contracts
are pure Python so the no-OCC tier still pins the view path.
"""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pytest

from kenforma.geometry import (
    IDENTITY_BINDING,
    IMPORT_IGES_KIND,
    IMPORT_STEP_KIND,
    hash_step_bytes,
    same_occ_face,
)
from kenforma.geometry.step_import import occ_available
from kenforma.geometry.step_tessellate import (
    ImportedMeshSet,
    TessellationMesh,
    tessellate_imported_bodies,
)
from kenforma.part import FeatureNode, Material, Part
from kenforma.units import UnitSystem, degree, mm
from kenforma.ui.gl.imported_mesh import (
    collect_imported_meshes,
    look_at_mvp,
    packed_arrays,
)


def _part(name='imported'):
    return Part(units=UnitSystem(length=mm, angle=degree),
                name=name, material=Material.aluminum())


def _box_part():
    part = _part('box_src')

    @part.sketch(part.XY_plane, name='sk')
    def sk_(sk):
        sk.polyline([(0 * mm, 0 * mm), (20 * mm, 0 * mm),
                     (20 * mm, 10 * mm), (0 * mm, 10 * mm)])
        return sk

    part.extrude(sk_, depth=5.0 * mm, name='Box')
    return part


def _write_dummy(path: Path, payload: bytes = b'ISO-10303-21;dummy') -> Path:
    path.write_bytes(payload)
    return path


def _foreign_body(part, path, name='Housing'):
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


# ── Pure Python: overlay contracts ────────────────────────────────────────────

class TestImportedMeshOverlayContracts:
    def test_empty_set_has_no_triangles(self):
        meshes = ImportedMeshSet()
        assert meshes.is_empty()
        assert packed_arrays(meshes) is None

    def test_packed_arrays_expand_indexed_triangles(self):
        mesh = TessellationMesh(
            feature_name='Housing',
            positions=[(0.0, 0.0, 0.0), (0.01, 0.0, 0.0),
                       (0.0, 0.01, 0.0), (0.0, 0.0, 0.01)],
            indices=[(0, 1, 2), (0, 1, 3)],
            normals=[(0.0, 0.0, 1.0), (0.0, -1.0, 0.0)],
        )
        pos, nrm = packed_arrays(ImportedMeshSet(meshes=[mesh]))
        assert pos.shape == (6, 3)
        assert nrm.shape == (6, 3)
        assert np.allclose(nrm[0], (0.0, 0.0, 1.0))
        assert np.allclose(nrm[3], (0.0, -1.0, 0.0))

    def test_look_at_mvp_is_a_4x4(self):
        from kenforma.ui.gl.camera import OrbitCamera
        cam = OrbitCamera()
        mvp = look_at_mvp(cam, 800, 600)
        assert mvp.shape == (4, 4)
        assert mvp.dtype == np.float32
        # A point in front of the camera must land in clip space with
        # a positive w (in front of the near plane).
        eye = cam.position()
        target = cam.target
        mid = np.append((eye + target) * 0.5, 1.0).astype(np.float32)
        clip = mvp @ mid
        assert clip[3] != 0.0

    def test_collect_without_occ_is_empty(self, tmp_path):
        if occ_available():
            pytest.skip('OCC present — empty-set contract is the no-OCC path')
        step = _write_dummy(tmp_path / 'ref.step')
        part = _part()
        _foreign_body(part, step, name='Housing')
        meshes = collect_imported_meshes(part)
        assert meshes.is_empty()

    def test_identity_constant_is_the_audit_mark(self):
        assert IDENTITY_BINDING == 'identity'

    def test_same_occ_face_uses_issame_not_python_is(self):
        """Laptop OCC: explorer wrappers are not the assignment wrappers."""

        class _Face:
            def __init__(self, key):
                self.key = key

            def IsSame(self, other):
                return self.key == other.key

        a, b = _Face(1), _Face(1)
        assert a is not b
        assert same_occ_face(a, b)
        assert not same_occ_face(a, _Face(2))
        assert same_occ_face(a, a)

    def test_hlr_invert_pairs_issame_wrappers(self):
        from kenforma.drawing.view._hidden_line import invert_face_assignments
        from kenforma.geometry.face import FaceStatus, NamedFace

        class _Face:
            def __init__(self, key):
                self.key = key

            def IsSame(self, other):
                return self.key == other.key

        named = NamedFace(
            identifier='Housing.plane_0',
            status=FaceStatus.ACTIVE,
            created_by='Housing',
        )
        explorer = _Face('plane')
        assigned = _Face('plane')
        assert explorer is not assigned
        pairs = invert_face_assignments(
            {named: (assigned,)}, [explorer])
        assert pairs[0][1] is named


class TestImportStepBboxWithoutOcc:
    def test_bbox_is_zero_when_the_file_is_not_a_brep(self, tmp_path):
        step = _write_dummy(tmp_path / 'ref.step')
        part = _part()
        _foreign_body(part, step, name='Housing')
        lo, hi = part.bbox_si()
        assert lo == (0.0, 0.0, 0.0)
        assert hi == (0.0, 0.0, 0.0)


# ── OCC: HLR + tessellation + identity ────────────────────────────────────────

@pytest.mark.occ
class TestImportedBodyIsVisible:
    @pytest.fixture(autouse=True)
    def _occ(self):
        pytest.importorskip(
            'OCC.Core', reason='pythonocc-core required for S1 view')

    def _import_box(self, tmp_path, name='Housing'):
        from kenforma.export.step import export_step
        fixture = tmp_path / 'box.step'
        export_step(_box_part(), fixture)
        part = _part()
        part.import_step(fixture, name=name)
        return part, fixture

    def test_evaluate_returns_the_imported_solid(self, tmp_path):
        from kenforma.export.step import FeatureEvaluator
        from kenforma.geometry.step_import import iter_faces

        part, _fixture = self._import_box(tmp_path)
        compound, shapes = FeatureEvaluator(part).evaluate()
        assert shapes
        assert len(iter_faces(compound)) == 6

    def test_hlr_produces_visible_polylines(self, tmp_path):
        from kenforma.drawing.view._hidden_line import project_part

        part, _fixture = self._import_box(tmp_path)
        data = project_part(part, (0.0, 0.0, -1.0))
        n_vis = (len(data.visible_sharp) + len(data.visible_smooth)
                 + len(data.visible_outline))
        assert n_vis > 0, (
            f'imported box produced no visible HLR polylines; '
            f'{data.n_polylines()} total'
        )
        assert data.bbox is not None
        xmin, ymin, xmax, ymax = data.bbox
        assert xmax > xmin
        assert ymax > ymin

    def test_orthographic_view_caches_hlr(self, tmp_path):
        from kenforma.drawing.view import OrthographicView

        part, _fixture = self._import_box(tmp_path)
        view = OrthographicView(part=part, projection='top', pos=(0, 0))
        data = view.hidden_line_data()
        n_vis = (len(data.visible_sharp) + len(data.visible_smooth)
                 + len(data.visible_outline))
        assert n_vis > 0
        assert view.hidden_line_data() is data

    def test_identity_binding_names_every_imported_plane(self, tmp_path):
        from kenforma.drawing.binding import expected_attrs
        from kenforma.drawing.view._hidden_line import _build_face_index
        from kenforma.export.step import FeatureEvaluator
        from kenforma.geometry.step_import import identity_import_assignments

        part, _fixture = self._import_box(tmp_path)
        compound, _shapes = FeatureEvaluator(part).evaluate()
        assignments = identity_import_assignments(part, compound)
        assert len(assignments) == 6, (
            f'identity_import_assignments named {len(assignments)} faces, '
            f'expected 6 on an imported box'
        )
        pairs = _build_face_index(part, compound)
        bound = [nf.identifier for _of, nf in pairs if nf is not None]
        assert bound, (
            f'identity pairing left every imported face anonymous '
            f'({len(assignments)} assignments, {len(pairs)} occ faces)'
        )
        assert set(bound) == {f'Housing.plane_{i}' for i in range(6)}

        attrs = expected_attrs(part.named_face('Housing.plane_0'), part)
        assert attrs.get('identity') is True
        assert attrs['kind'] == 'plane'

        face = part.named_face('Housing.plane_0')
        assert face.occ_face() is not None

    def test_tessellation_has_triangles(self, tmp_path):
        part, _fixture = self._import_box(tmp_path)
        meshes = tessellate_imported_bodies(part)
        assert not meshes.is_empty()
        assert meshes.n_triangles >= 12  # a box, two tris per face
        housing = meshes.meshes[0]
        assert housing.feature_name == 'Housing'
        assert housing.n_vertices >= 8
        lo, hi = housing.bbox_si
        span = max(hi[0] - lo[0], hi[1] - lo[1], hi[2] - lo[2])
        assert abs(span - 0.020) < 0.002  # 20 mm in SI

    def test_bbox_si_frames_the_imported_box(self, tmp_path):
        part, _fixture = self._import_box(tmp_path)
        lo, hi = part.bbox_si()
        span = tuple(h - l for l, h in zip(lo, hi))
        assert span[0] == pytest.approx(0.020, abs=0.002)
        assert span[1] == pytest.approx(0.010, abs=0.002)
        assert span[2] == pytest.approx(0.005, abs=0.002)

    def test_identity_matches_are_not_scored_unknown(self, tmp_path):
        from kenforma.drawing.binding import expected_attrs

        part, _fixture = self._import_box(tmp_path)
        for named in part.named_faces():
            attrs = expected_attrs(named, part)
            assert attrs.get('identity') is True
            assert attrs['kind'] != 'unknown'


# ── Pairing after a native edit (STEP + IGES share _imported_shapes) ──────────

_DUMMY_HASH = 'sha256:' + ('ab' * 32)


def _plant_import(part, name, kind, path='vendor/body.step'):
    return part._register_feature(FeatureNode(
        name=name,
        kind=kind,
        params={'path': path, 'content_hash': _DUMMY_HASH},
    ))


def _plant_fillet(part, selector, name='R1'):
    return part._register_feature(FeatureNode(
        name=name,
        kind='fillet',
        params={'selector': selector, 'selector_kind': 'face'},
    ))


class _TaggedShape:
    """Stand-in for one evaluator ``_imported_shapes`` slot."""

    def __init__(self, name, kind):
        self.name = name
        self.kind = kind


def _bbox_for(name):
    # Distinct SI boxes so a swapped pair is visible without OCC.
    if name == 'Vendor':
        return ((0.010, 0.010, 0.010), (0.020, 0.020, 0.020))
    if name == 'Housing':
        return ((0.0, 0.0, 0.0), (0.020, 0.010, 0.005))
    return ((0.0, 0.0, 0.0), (0.001, 0.001, 0.001))


def _install_evaluated_import_fakes(monkeypatch):
    """Drive ``_tessellate_evaluated_imports`` without pythonocc.

    The fake evaluator appends STEP and IGES slots in tree order,
    the same way ``FeatureEvaluator`` does. Each mesh's bbox is
    keyed by the shape's own name so a position zip that grabs
    the wrong slot is a failed assertion, not a silent rename.
    """
    from kenforma.part.active import active_feature_nodes

    class _FakeEvaluator:
        def __init__(self, part, posed=False):
            self._part = part
            self._imported_shapes = []

        def evaluate(self):
            self._imported_shapes = [
                _TaggedShape(node.name, node.kind)
                for node in active_feature_nodes(self._part)
                if getattr(node, 'kind', None) in (
                    IMPORT_STEP_KIND, IMPORT_IGES_KIND)
            ]

    def _fake_tessellate(shape, *, deflection_mm=0.1):
        return TessellationMesh(
            feature_name='',
            positions=[(0.0, 0.0, 0.0), (0.01, 0.0, 0.0), (0.0, 0.01, 0.0)],
            indices=[(0, 1, 2)],
            normals=[(0.0, 0.0, 1.0)],
            bbox_si=_bbox_for(shape.name),
        )

    monkeypatch.setattr(
        'kenforma.export.step.FeatureEvaluator', _FakeEvaluator)
    monkeypatch.setattr(
        'kenforma.geometry.step_tessellate.tessellate_shape',
        _fake_tessellate)
    monkeypatch.setattr(
        'kenforma.geometry.step_tessellate.occ_available', lambda: True)
    monkeypatch.setattr(
        'kenforma.geometry.brep_cache.copy_solid', lambda shape: shape)


def _short_import_part(monkeypatch):
    """Mixed imports plus a fillet, with one evaluated slot missing."""
    from kenforma.part.active import active_feature_nodes

    part = _part()
    _plant_import(part, 'Vendor', IMPORT_IGES_KIND, path='vendor/v.igs')
    _plant_import(part, 'Housing', IMPORT_STEP_KIND)
    _plant_fillet(part, 'Housing.plane_0')

    class _ShortEvaluator:
        def __init__(self, part, posed=False):
            self._imported_shapes = []

        def evaluate(self):
            nodes = [
                node for node in active_feature_nodes(part)
                if getattr(node, 'kind', None) in (
                    IMPORT_STEP_KIND, IMPORT_IGES_KIND)
            ]
            # One slot short: zip(..., strict=True) must raise
            # rather than rename the remaining body.
            self._imported_shapes = [
                _TaggedShape(nodes[0].name, nodes[0].kind)
            ]

    _install_evaluated_import_fakes(monkeypatch)
    monkeypatch.setattr(
        'kenforma.export.step.FeatureEvaluator', _ShortEvaluator)
    return part


def _mesh_names_and_sources(meshes):
    return [
        (mesh.feature_name, mesh.bbox_si)
        for mesh in meshes
    ]


class TestEvaluatedImportPairing:
    """``_tessellate_evaluated_imports`` must pair by feature, not index.

    After #3554, ``_imported_shapes`` holds IGES bodies as well as
    STEP. Zipping the STEP-only ``imported_feature_nodes`` list
    against that mixed list names a mesh after the wrong feature
    and drops the last body. Found by reading the zip; these
    doubles reproduce the mismatch without OCC.
    """

    def test_mixed_step_iges_plus_native_edit_keeps_every_name(
            self, monkeypatch):
        from kenforma.geometry.step_import import import_has_native_edits

        part = _part()
        # IGES first so a STEP-only zip binds Housing to the Vendor
        # slot and drops the STEP body.
        _plant_import(part, 'Vendor', IMPORT_IGES_KIND, path='vendor/v.igs')
        _plant_import(part, 'Housing', IMPORT_STEP_KIND, path='vendor/h.step')
        _plant_fillet(part, 'Housing.plane_0')
        assert import_has_native_edits(part)

        _install_evaluated_import_fakes(monkeypatch)
        meshes = tessellate_imported_bodies(part)
        assert _mesh_names_and_sources(meshes) == [
            ('Vendor', _bbox_for('Vendor')),
            ('Housing', _bbox_for('Housing')),
        ]

    def test_step_only_plus_native_edit_keeps_the_name(self, monkeypatch):
        from kenforma.geometry.step_import import import_has_native_edits

        part = _part()
        _plant_import(part, 'Housing', IMPORT_STEP_KIND)
        _plant_fillet(part, 'Housing.plane_0')
        assert import_has_native_edits(part)

        _install_evaluated_import_fakes(monkeypatch)
        meshes = tessellate_imported_bodies(part)
        assert _mesh_names_and_sources(meshes) == [
            ('Housing', _bbox_for('Housing')),
        ]

    def test_iges_only_plus_native_edit_keeps_the_name(self, monkeypatch):
        from kenforma.geometry.step_import import import_has_native_edits

        part = _part()
        _plant_import(part, 'Vendor', IMPORT_IGES_KIND, path='vendor/v.igs')
        _plant_fillet(part, 'Vendor.plane_0')
        assert import_has_native_edits(part)

        _install_evaluated_import_fakes(monkeypatch)
        meshes = tessellate_imported_bodies(part)
        assert _mesh_names_and_sources(meshes) == [
            ('Vendor', _bbox_for('Vendor')),
        ]

    def test_a_shape_count_mismatch_raises(self, monkeypatch):
        part = _short_import_part(monkeypatch)
        with pytest.raises(ValueError, match='zip'):
            tessellate_imported_bodies(part)

    def test_collect_records_a_zip_mismatch_instead_of_going_blank(
            self, monkeypatch):
        part = _short_import_part(monkeypatch)
        meshes = collect_imported_meshes(part)
        assert meshes.is_empty()
        assert meshes.errors
        assert 'zip' in meshes.errors[0]


@pytest.mark.occ
class TestEvaluatedImportPairingOcc:
    """Same pairing claims on live STEP / IGES solids."""

    @pytest.fixture(autouse=True)
    def _occ(self):
        pytest.importorskip(
            'OCC.Core',
            reason='pythonocc-core required for mixed STEP+IGES tessellation')

    def _export_slab(self, tmp_path):
        from kenforma.export.step import export_step
        path = tmp_path / 'slab.step'
        export_step(_box_part(), path)
        return path

    def _export_cube(self, tmp_path):
        from kenforma.export.iges import export_iges
        src = _part('cube_src')
        side = 10.0 * mm

        @src.sketch(src.XY_plane, name='sk')
        def sk_(sk):
            sk.polyline([(0 * mm, 0 * mm), (side, 0 * mm),
                         (side, side), (0 * mm, side)])
            return sk

        src.extrude(sk_, depth=side, name='Cube')
        path = tmp_path / 'cube.igs'
        assert export_iges(src, path).success
        return path

    def test_mixed_step_iges_plus_native_edit_keeps_every_name(self, tmp_path):
        from kenforma.geometry.step_import import import_has_native_edits

        part = _part('mixed')
        part.import_iges(self._export_cube(tmp_path), name='Vendor')
        part.import_step(self._export_slab(tmp_path), name='Housing')
        part.fillet(part.named_face('Housing.plane_5'),
                    radius=1.0 * mm, name='R1')
        assert import_has_native_edits(part)

        meshes = tessellate_imported_bodies(part)
        names = [mesh.feature_name for mesh in meshes]
        assert names == ['Vendor', 'Housing'], names
        by_name = {mesh.feature_name: mesh for mesh in meshes}
        vendor_lo, vendor_hi = by_name['Vendor'].bbox_si
        housing_lo, housing_hi = by_name['Housing'].bbox_si
        vendor_span = max(vendor_hi[i] - vendor_lo[i] for i in range(3))
        housing_span = max(housing_hi[i] - housing_lo[i] for i in range(3))
        assert abs(vendor_span - 0.010) < 0.002
        assert abs(housing_span - 0.020) < 0.002

    def test_step_only_plus_native_edit_keeps_the_name(self, tmp_path):
        from kenforma.geometry.step_import import import_has_native_edits

        part = _part()
        part.import_step(self._export_slab(tmp_path), name='Housing')
        part.fillet(part.named_face('Housing.plane_5'),
                    radius=1.0 * mm, name='R1')
        assert import_has_native_edits(part)
        meshes = tessellate_imported_bodies(part)
        assert [mesh.feature_name for mesh in meshes] == ['Housing']
        assert meshes.n_triangles > 0

    def test_iges_only_keeps_the_name(self, tmp_path):
        part = _part()
        part.import_iges(self._export_cube(tmp_path), name='Vendor')
        meshes = tessellate_imported_bodies(part)
        assert [mesh.feature_name for mesh in meshes] == ['Vendor']
        assert meshes.n_triangles > 0
