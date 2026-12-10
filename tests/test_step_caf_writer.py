"""
tests/test_step_caf_writer.py
=============================
STEP 4d: the CAF writer path, G1 on tangent edges, ``n_faces``, and
warnings that appear once.

ROADMAP pillar 4 scoped this slice as ``STEPCAFControl_Writer``, G1
on tangent edges, the duplicate-warning bug, and ``n_faces`` on
``StepExportResult``. STEP 4e (``XCAFDoc_GeomTolerance`` / D7 named
faces) lives in ``tests/test_step_geom_tolerance.py``. Per-face
XCAF colour lives in ``tests/test_step_xcaf_face_color.py``. This
file keeps pinning the 4d path: CAF writer, G1, ``n_faces``, one
warning.

What is pinned here, and why each one is a way this could go wrong
without anything failing:

- **The writer is CAF.** A file still comes out if the path quietly
  fell back to ``STEPControl_Writer``; the header tests would still
  pass. The construction is what 4d actually shipped.
- **G1 is encoded on tangent edges.** HLR classifies an edge as
  smooth only when the B-rep says so. A finite-angle cylinder–cone
  junction is a kink, not G1; a cylinder fused to a sphere at the
  equator is G1; a box has no G1 edges. Both sides, so a helper
  that marks every coaxial join (or nothing) fails.
- **``n_faces`` is a number.** ``diagnose_step_export.py`` and
  ``generate_step_round1.py`` already read the attribute; a missing
  one printed ``?``.
- **A warning appears once.** The empty-shape path concatenated
  ``evaluator.warnings`` onto a list that already held them.

Requires pythonocc-core; skipped where OCC isn't installed.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from kenforma.part import FeatureNode, FeatureStatus, Material, Part
from kenforma.units import UnitSystem, degree, inch, mm

pytestmark = pytest.mark.occ

pytest.importorskip(
    'OCC.Core', reason='pythonocc-core required for STEP export')


REPO_ROOT = Path(__file__).resolve().parent.parent


def _box_part(name='caf_box'):
    part = Part(units=UnitSystem(length=inch, angle=degree),
                name=name, material=Material.aluminum())

    @part.sketch(part.XY_plane, name='sk')
    def sk_(sk):
        sk.polyline([(0 * inch, 0 * inch), (2 * inch, 0 * inch),
                     (2 * inch, 2 * inch), (0 * inch, 2 * inch)])
        return sk

    part.extrude(sk_, depth=1.0 * inch, name='Box')
    return part


def _cylinder_cone_part():
    """Two stacked sweeps that meet at a matching radius.

    The join circle is a kink of ``atan(0.25)`` — the pipe-reducer
    stub. Same radius and a shared plane do not make it G1. A box
    has none of these edges.
    """
    part = Part(units=UnitSystem(length=mm, angle=degree),
                name='caf_reducer', material=Material.aluminum())

    @part.sketch(part.XY_plane, name='cyl_a')
    def cyl_a(sk):
        o = sk.point(0 * mm, 0 * mm)
        sk.circle(o, radius=10 * mm)
        return sk

    @part.sketch(part.XY_plane, name='cyl_b')
    def cyl_b(sk):
        o = sk.point(0 * mm, 0 * mm)
        sk.circle(o, radius=10 * mm)
        return sk

    part.sweep(cyl_a, cyl_b, length=20 * mm, name='Stub')

    @part.sketch(part.XY_plane, name='cone_a')
    def cone_a(sk):
        o = sk.point(0 * mm, 0 * mm)
        sk.circle(o, radius=10 * mm)
        return sk

    @part.sketch(part.XY_plane, name='cone_b')
    def cone_b(sk):
        o = sk.point(0 * mm, 0 * mm)
        sk.circle(o, radius=5 * mm)
        return sk

    part.sweep(cone_a, cone_b, length=20 * mm, name='Taper')
    return part


def _empty_part_with_a_warning():
    """No solid, but the evaluator has something to say.

    The empty-shape return used to attach ``evaluator.warnings``
    twice. A part that produces a warning *and* no shapes is the
    path that made every message print twice.
    """
    part = Part(units=UnitSystem(length=inch, angle=degree),
                name='empty_warn', material=Material.aluminum())
    part._features.append(FeatureNode(
        name='mystery', kind='teleport', params={},
        status=FeatureStatus.COMPUTED,
    ))
    return part


def _evaluate(part):
    from kenforma.export.step import FeatureEvaluator
    evaluator = FeatureEvaluator(part)
    compound, solids = evaluator.evaluate()
    return compound, solids, list(evaluator.warnings)


def _export(part, path):
    from kenforma.export.step import export_step
    return export_step(part, path)


def _g1_joints(shape):
    """G1 edges that join two different faces — not a cylinder seam."""
    from kenforma.export.step import _count_g1_edges
    return _count_g1_edges(shape, include_seams=False)


def _countersink_fixture():
    """Cylinder r5 fused to a 45° cone 5→10 — KR-A's B2 probe body."""
    from OCC.Core.BRepAlgoAPI import BRepAlgoAPI_Fuse
    from OCC.Core.BRepPrimAPI import (
        BRepPrimAPI_MakeCone, BRepPrimAPI_MakeCylinder,
    )
    from OCC.Core.gp import gp_Ax2, gp_Dir, gp_Pnt

    return BRepAlgoAPI_Fuse(
        BRepPrimAPI_MakeCylinder(
            gp_Ax2(gp_Pnt(0.0, 0.0, 0.0), gp_Dir(0.0, 0.0, 1.0)),
            5.0, 15.0,
        ).Shape(),
        BRepPrimAPI_MakeCone(
            gp_Ax2(gp_Pnt(0.0, 0.0, 15.0), gp_Dir(0.0, 0.0, 1.0)),
            5.0, 10.0, 5.0,
        ).Shape(),
    ).Shape()


def _cylinder_cone_join(shape):
    """The first cylinder/cone shared edge and its two faces."""
    from kenforma.export.step import _two_adjacent_faces
    from OCC.Core.BRepAdaptor import BRepAdaptor_Surface
    from OCC.Core.GeomAbs import GeomAbs_Cone, GeomAbs_Cylinder
    from OCC.Core.TopAbs import TopAbs_EDGE, TopAbs_FACE
    from OCC.Core.TopExp import topexp
    from OCC.Core.TopTools import TopTools_IndexedDataMapOfShapeListOfShape
    from OCC.Core.TopoDS import topods

    ancestors = TopTools_IndexedDataMapOfShapeListOfShape()
    topexp.MapShapesAndAncestors(shape, TopAbs_EDGE, TopAbs_FACE, ancestors)
    want = {GeomAbs_Cylinder, GeomAbs_Cone}
    for i in range(1, ancestors.Size() + 1):
        edge = ancestors.FindKey(i)
        pair = _two_adjacent_faces(ancestors.FindFromIndex(i))
        if pair is None or pair[0].IsSame(pair[1]):
            continue
        f1, f2 = topods.Face(pair[0]), topods.Face(pair[1])
        kinds = {
            BRepAdaptor_Surface(f1, True).GetType(),
            BRepAdaptor_Surface(f2, True).GetType(),
        }
        if kinds == want:
            return edge, f1, f2
    raise AssertionError('no cylinder/cone join')


# ── The writer is CAF ────────────────────────────────────────────────────────


class TestTheWriterPathIsCafNotPlain:
    def test_step_py_constructs_the_caf_writer(self):
        source = (REPO_ROOT / 'kenforma' / 'export'
                  / 'step.py').read_text(encoding='utf-8')
        assert 'STEPCAFControl_Writer()' in source
        assert 'STEPControl_Writer()' not in source

    def test_a_box_still_writes_a_closed_solid(self, tmp_path):
        """Default (pmi=False) export is still AP214 geometry.

        4e attaches per-face CAF labels; it does not emit
        ``GEOMETRIC_TOLERANCE`` on this path. D7 §5: that entity
        appears only when ``pmi=True`` and the wrapper can write it.
        """
        path = tmp_path / 'box.step'
        result = _export(_box_part(), path)
        assert result.success, result.errors
        text = path.read_text(errors='replace', encoding='utf-8')
        assert 'MANIFOLD_SOLID_BREP' in text
        assert 'CLOSED_SHELL' in text
        assert 'GEOMETRIC_TOLERANCE' not in text


class TestTheHeaderStillReachesTheFile:
    """CAF Transfer populates a different writer object than the
    vanilla path. The stamp has to follow it, or PR #111's header
    work silently stops reaching the file."""

    def test_author_and_part_name_are_in_file_name(self, tmp_path):
        from kenforma.export.step import StepExportConfig, export_step
        path = tmp_path / 'named.step'
        result = export_step(
            _box_part('header_caf'),
            path,
            config=StepExportConfig(
                author='A. Duggleby',
                organization='Contract Machining Ltd',
            ),
        )
        assert result.success, result.errors
        record = path.read_text(errors='replace', encoding='utf-8')
        start = record.index('FILE_NAME')
        folded = ' '.join(record[start:record.index(';', start)].split())
        assert 'header_caf' in folded
        assert 'A. Duggleby' in folded
        assert 'Contract Machining Ltd' in folded
        assert 'Open CASCADE Shape Model' not in folded


# ── G1 on tangent edges ──────────────────────────────────────────────────────


class TestG1IsEncodedOnTangentEdges:
    def test_a_box_has_no_g1_edges(self):
        from kenforma.export.step import _encode_g1_on_tangent_edges
        from OCC.Core.BRepPrimAPI import BRepPrimAPI_MakeBox

        box = BRepPrimAPI_MakeBox(10.0, 20.0, 5.0).Shape()
        _encode_g1_on_tangent_edges(box)
        assert _g1_joints(box) == 0

    def test_a_kinked_cylinder_cone_join_is_not_g1(self):
        """A finite-angle cylinder/cone join is a kink, not G1.

        The reducer's ``atan(0.25) ≈ 0.245 rad`` join and a 45°
        countersink/bore edge must stay C0. Marking them G1 moves
        the circle into ``visible_smooth`` and makes a later fillet
        refuse the edge.
        """
        from kenforma.export.step import _encode_g1_on_tangent_edges
        from OCC.Core.BRepAlgoAPI import BRepAlgoAPI_Fuse
        from OCC.Core.BRepPrimAPI import (
            BRepPrimAPI_MakeCone, BRepPrimAPI_MakeCylinder,
        )
        from OCC.Core.gp import gp_Ax2, gp_Dir, gp_Pnt

        reducer = BRepAlgoAPI_Fuse(
            BRepPrimAPI_MakeCylinder(
                gp_Ax2(gp_Pnt(0.0, 0.0, 0.0), gp_Dir(0.0, 0.0, 1.0)),
                10.0, 20.0,
            ).Shape(),
            BRepPrimAPI_MakeCone(
                gp_Ax2(gp_Pnt(0.0, 0.0, 20.0), gp_Dir(0.0, 0.0, 1.0)),
                10.0, 5.0, 20.0,
            ).Shape(),
        ).Shape()
        _encode_g1_on_tangent_edges(reducer)
        assert _g1_joints(reducer) == 0

        countersink = _countersink_fixture()
        _encode_g1_on_tangent_edges(countersink)
        assert _g1_joints(countersink) == 0

    def test_countersink_join_stays_c0_across_fifty_fresh_builds(self):
        """The 8.0.1 freed-normal bug marked this kink G1 in-process.

        Each pass builds and evaluates a new fuse so a reused
        ``gp_Dir`` cannot hide the overwrite.
        """
        from kenforma.export.step import _encode_g1_on_tangent_edges

        for _ in range(50):
            countersink = _countersink_fixture()
            _encode_g1_on_tangent_edges(countersink)
            assert _g1_joints(countersink) == 0

    def test_countersink_face_normals_differ(self):
        """The two countersink normals are 45° apart, not the same vector.

        On 8.0.1, returning ``props.Normal()`` after ``props`` dies
        made the second call overwrite the first, so the dot was 1.0.
        """
        from kenforma.export.step import _face_normal_at_edge_mid

        edge, f1, f2 = _cylinder_cone_join(_countersink_fixture())
        n1 = _face_normal_at_edge_mid(edge, f1)
        n2 = _face_normal_at_edge_mid(edge, f2)
        assert n1 is not None and n2 is not None
        assert abs(n1.Dot(n2)) == pytest.approx(0.7071, abs=1e-3)
        assert abs(n1.Dot(n2)) != pytest.approx(1.0, abs=1e-6)

    def test_a_tangent_cylinder_sphere_join_is_g1(self):
        """A finite-angle cylinder/cone pair cannot be G1.

        The generators meet at the cone half-angle, so the nearest
        honest tangent revolute join is a cylinder fused to a
        sphere at the equator — already G1 after EncodeRegularity.
        """
        from kenforma.export.step import _encode_g1_on_tangent_edges
        from OCC.Core.BRepAlgoAPI import BRepAlgoAPI_Fuse
        from OCC.Core.BRepPrimAPI import (
            BRepPrimAPI_MakeCylinder, BRepPrimAPI_MakeSphere,
        )
        from OCC.Core.gp import gp_Ax2, gp_Dir, gp_Pnt

        fused = BRepAlgoAPI_Fuse(
            BRepPrimAPI_MakeCylinder(
                gp_Ax2(gp_Pnt(0.0, 0.0, 0.0), gp_Dir(0.0, 0.0, 1.0)),
                10.0, 20.0,
            ).Shape(),
            BRepPrimAPI_MakeSphere(gp_Pnt(0.0, 0.0, 20.0), 10.0).Shape(),
        ).Shape()
        _encode_g1_on_tangent_edges(fused)
        assert _g1_joints(fused) >= 1

    def test_analytic_radii_disagree_off_the_matching_parallel(self):
        """The radius check compares each surface's own radius.

        Point-to-axis distance on two coaxial axes is the same
        number twice. Cylinder.Radius() vs the cone parallel at a
        narrower station can fail.
        """
        from kenforma.export.step import _revolute_radius_at
        from OCC.Core.BRepAdaptor import BRepAdaptor_Surface
        from OCC.Core.BRepPrimAPI import (
            BRepPrimAPI_MakeCone, BRepPrimAPI_MakeCylinder,
        )
        from OCC.Core.GeomAbs import GeomAbs_Cone, GeomAbs_Cylinder
        from OCC.Core.TopAbs import TopAbs_FACE
        from OCC.Core.TopExp import TopExp_Explorer
        from OCC.Core.TopoDS import topods
        from OCC.Core.gp import gp_Ax2, gp_Dir, gp_Pnt

        def lateral(shape, want):
            walk = TopExp_Explorer(shape, TopAbs_FACE)
            while walk.More():
                surf = BRepAdaptor_Surface(topods.Face(walk.Current()), True)
                if surf.GetType() == want:
                    return surf
                walk.Next()
            raise AssertionError(want)

        cyl = lateral(
            BRepPrimAPI_MakeCylinder(
                gp_Ax2(gp_Pnt(0.0, 0.0, 0.0), gp_Dir(0.0, 0.0, 1.0)),
                10.0, 20.0,
            ).Shape(),
            GeomAbs_Cylinder,
        )
        cone = lateral(
            BRepPrimAPI_MakeCone(
                gp_Ax2(gp_Pnt(0.0, 0.0, 20.0), gp_Dir(0.0, 0.0, 1.0)),
                10.0, 5.0, 20.0,
            ).Shape(),
            GeomAbs_Cone,
        )
        narrow = gp_Pnt(5.0, 0.0, 40.0)
        assert _revolute_radius_at(cyl, gp_Pnt(10.0, 0.0, 10.0)) == pytest.approx(10.0)
        assert _revolute_radius_at(cone, narrow) == pytest.approx(5.0)
        assert abs(_revolute_radius_at(cyl, narrow) - _revolute_radius_at(cone, narrow)) > 1e-3

    def test_evaluate_leaves_the_reducer_kink_sharp(self):
        """The reducer join stays C0 through the evaluator HLR reads."""
        compound, _solids, warnings = _evaluate(_cylinder_cone_part())
        assert warnings == []
        assert _g1_joints(compound) == 0

    def test_evaluate_leaves_a_box_sharp(self):
        compound, _solids, warnings = _evaluate(_box_part())
        assert warnings == []
        assert _g1_joints(compound) == 0

    def test_a_fillet_on_an_imported_countersink_bore_edge_succeeds(self, tmp_path):
        """0.5 mm fillet of the imported cone/bore join must run.

        Wrong G1 marking made ``_build_rounding`` raise ``There are
        no suitable edges for chamfer or fillet`` after
        ``_encode_g1_on_tangent_edges`` on the imported solid.
        """
        from kenforma.export.step import FeatureEvaluator, export_step

        src = Part(units=UnitSystem(length=mm, angle=degree),
                   name='csk_src', material=Material.aluminum())

        @src.sketch(src.XY_plane, name='plate')
        def plate(sk):
            sk.polyline([(0 * mm, 0 * mm), (40 * mm, 0 * mm),
                         (40 * mm, 40 * mm), (0 * mm, 40 * mm)])
            return sk

        src.extrude(plate, depth=12 * mm, name='Plate')
        top = src.offset_plane(src.XY_plane, offset=12 * mm)
        src.hole(plane=top, center=(20 * mm, 20 * mm),
                 kind='countersink', size='M8', through=True, name='CSink')
        path = tmp_path / 'csk.step'
        written = export_step(src, path)
        assert written.success, written.errors

        imported = Part(units=UnitSystem(length=mm, angle=degree),
                        name='csk_imp', material=Material.aluminum())
        imported.import_step(path, name='Housing')
        cone = next(
            face for face in imported.named_faces()
            if '.cone_' in face.identifier
        )
        cyl = next(
            face for face in imported.named_faces()
            if '.cylinder_' in face.identifier
        )
        cyl_radii = [
            edge.frame().radius for edge in cyl.edges
            if edge.frame() is not None and edge.frame().kind == 'circle'
        ]
        bore_r = min(cyl_radii)
        join = next(
            edge for edge in cone.edges
            if edge.frame() is not None and edge.frame().kind == 'circle'
            and abs(edge.frame().radius - bore_r) < 1e-9
        )
        pre, _solids = FeatureEvaluator(imported).evaluate()
        assert _g1_joints(pre) == 0
        imported.fillet(join, radius=0.5 * mm, name='R1')
        compound, solids = FeatureEvaluator(imported).evaluate()
        assert solids
        assert compound is not None


# ── n_faces ──────────────────────────────────────────────────────────────────


class TestNFacesIsANumber:
    def test_a_box_reports_six_faces(self, tmp_path):
        result = _export(_box_part(), tmp_path / 'box.step')
        assert result.success, result.errors
        assert result.n_faces == 6
        assert result.n_shapes == 1

    def test_a_reducer_reports_a_positive_face_count(self, tmp_path):
        # OCC 7.9 fuses the shared disc. The closed solid is the
        # bottom cap, the cylinder, the cone, and the top cap —
        # four faces. Volume is the cylinder plus the frustum
        # (π·10²·20 + π·20/3·(10²+10·5+5²) ≈ 9948 mm³), so the
        # count is the merge, not a missing wall. The old ``> 6``
        # pin was that unmerged compound.
        result = _export(_cylinder_cone_part(), tmp_path / 'reducer.step')
        assert result.success, result.errors
        assert result.n_faces == 4
        assert isinstance(result.n_faces, int)

    def test_an_empty_export_reports_zero_faces(self, tmp_path):
        result = _export(_empty_part_with_a_warning(), tmp_path / 'empty.step')
        assert not result.success
        assert result.n_faces == 0
        assert result.n_shapes == 0


# ── Duplicate warnings ───────────────────────────────────────────────────────


class TestWarningsAppearOnce:
    def test_the_empty_path_does_not_double_the_warning(self, tmp_path):
        result = _export(_empty_part_with_a_warning(), tmp_path / 'empty.step')
        assert not result.success
        matching = [w for w in result.warnings
                    if 'teleport' in w or 'Unknown' in w]
        assert len(matching) == 1, result.warnings
        assert matching == list(dict.fromkeys(matching))

    def test_a_building_boolean_does_not_warn(self, tmp_path):
        from tests.test_boolean_builds import two_boxes
        result = _export(two_boxes(kind='union'), tmp_path / 'union.step')
        assert result.success, result.errors
        matching = [w for w in result.warnings if "'Op'" in w]
        assert matching == [], result.warnings
        assert result.warnings == list(dict.fromkeys(result.warnings))
