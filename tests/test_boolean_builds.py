"""
tests/test_boolean_builds.py
============================
Union / Difference / Intersection build real solids.

Decision 9 (2026-09-13 warn-and-write) is superseded 2026-09-20.
Those three public ``Part`` ops have left ``UNBUILT_FEATURE_KINDS``
and ``BOOLEAN_STEP_WARN_KINDS``. ``FeatureEvaluator`` runs
``BRepAlgoAPI_Fuse`` / ``Cut`` / ``Common`` on the operand seed
solids; the GLSL compiler emits ``sdf_union`` / ``sdf_subtract`` /
``sdf_intersect`` so the viewport and the STEP solid agree on the
two-box seed.

What is in this slice
---------------------
* Two solid operands (extrude seeds) → a real B-rep with volume.
* N-ary union (fold Fuse).
* Clear ``FeatureBuildError`` / ``ValueError`` for empty
  intersection, missing seeds, a cut used as a body, and
  ``smooth_union``.
* ``merge=False`` registers (``params['merge']``) and builds a
  compound; volume and STEP pins live in
  ``tests/test_multibody_union.py``.

What is not
-----------
* DualBrep / CADFS (parked).
* Named-face INTERIOR on union and REMOVED on intersection (18b)
  live in ``tests/test_propagation_union.py`` and
  ``tests/test_propagation_intersection.py``. Difference is
  ``tests/test_propagation_difference.py``.
* UI chrome / boolean dialog.
* ``smooth_union`` (still unbuilt; refuses).
"""

from __future__ import annotations

from pathlib import Path

import pytest

from kenforma.export.step import BOOLEAN_STEP_WARN_KINDS
from kenforma.geometry._propagation import (
    BOOLEAN_BUILD_KINDS,
    UNBUILT_FEATURE_KINDS,
    boolean_operand_names,
)
from kenforma.part import FeatureNode, Material, Part
from kenforma.units import UnitSystem, degree, inch, mm
from kenforma.ui.gl.compiler import GlslSdfCompiler

REPO_ROOT = Path(__file__).resolve().parent.parent

#: Two 2 in × 2 in × 1 in plates overlapping in a 1 in cube.
#: 1 in³ = 25.4³ mm³ = 16387.064 mm³.
_IN3_MM3 = 25.4 ** 3
_UNION_MM3 = 7.0 * _IN3_MM3
_DIFF_MM3 = 3.0 * _IN3_MM3
_INTER_MM3 = 1.0 * _IN3_MM3


def two_boxes(*, kind=None, merge=True):
    """Two overlapping plates, optionally closed with one boolean.

    The overlap is the point of the fixture: a real difference
    shrinks the solid, a real intersection shrinks it further, and
    a skipped op would leave the sequential-extrude fuse.
    """
    part = Part(units=UnitSystem(length=inch, angle=degree),
                name='boolean_probe', material=Material.aluminum())

    @part.sketch(part.XY_plane, name='a_sk')
    def a_sk(sk):
        sk.polyline([(0 * inch, 0 * inch), (2 * inch, 0 * inch),
                     (2 * inch, 2 * inch), (0 * inch, 2 * inch)])
        return sk

    a = part.extrude(a_sk, depth=1 * inch, name='A')

    @part.sketch(part.XY_plane, name='b_sk')
    def b_sk(sk):
        sk.polyline([(1 * inch, 1 * inch), (3 * inch, 1 * inch),
                     (3 * inch, 3 * inch), (1 * inch, 3 * inch)])
        return sk

    b = part.extrude(b_sk, depth=1 * inch, name='B')

    if kind == 'union':
        part.union(a, b, merge=merge, name='Op')
    elif kind == 'difference':
        part.difference(a, b, name='Op')
    elif kind == 'intersection':
        part.intersection(a, b, name='Op')
    elif kind == 'smooth_union':
        part.smooth_union(a, b, blend_radius=0.1 * inch, name='Op')
    elif kind is not None:
        raise AssertionError(f'unknown boolean kind {kind!r}')
    return part


def disjoint_boxes():
    """Two plates that do not overlap — empty intersection."""
    part = Part(units=UnitSystem(length=inch, angle=degree),
                name='disjoint_probe', material=Material.aluminum())

    @part.sketch(part.XY_plane, name='a_sk')
    def a_sk(sk):
        sk.polyline([(0 * inch, 0 * inch), (1 * inch, 0 * inch),
                     (1 * inch, 1 * inch), (0 * inch, 1 * inch)])
        return sk

    a = part.extrude(a_sk, depth=1 * inch, name='A')

    @part.sketch(part.XY_plane, name='b_sk')
    def b_sk(sk):
        sk.polyline([(3 * inch, 0 * inch), (4 * inch, 0 * inch),
                     (4 * inch, 1 * inch), (3 * inch, 1 * inch)])
        return sk

    b = part.extrude(b_sk, depth=1 * inch, name='B')
    part.intersection(a, b, name='Op')
    return part


# ── The set is one definition, read by both sides ────────────────────────────


class TestTheUnbuiltKindsAreOneDefinition:

    def test_the_three_builders_are_not_in_it(self):
        assert not (BOOLEAN_BUILD_KINDS & UNBUILT_FEATURE_KINDS)

    def test_smooth_union_stays_in_it(self):
        assert UNBUILT_FEATURE_KINDS == frozenset({'smooth_union'})

    def test_the_warn_set_is_empty(self):
        """Decision 9 warn-and-write is revoked, not moved."""
        assert BOOLEAN_STEP_WARN_KINDS == frozenset()

    def test_the_evaluator_handles_them_before_the_stub_branch(self):
        from kenforma.features import get_feature
        from kenforma.geometry.format_spec import step_export_source
        source = step_export_source()
        for kind in ('union', 'difference', 'intersection'):
            spec = get_feature(kind)
            assert spec is not None and spec.occ_eval is not None
        assert 'def _apply_boolean(' in source
        assert 'BRepAlgoAPI_Fuse' in source
        assert 'BRepAlgoAPI_Cut' in source
        assert 'BRepAlgoAPI_Common' in source
        assert 'def _validate_boolean_result(' in source
        assert 'def _compound_union(' in source
        assert 'def _note_applied_feature(' in source
        assert '_SINGLE_SOLID_FEATURE_KINDS' not in source
        assert 'This slice builds one fused solid' not in source
        assert 'def _fuse_many(' in source
        assert 'def _fuse_parallel(' in source
        assert 'SetRunParallel' in source
        assert 'SetParallelMode(' not in source
        assert 'BRepCheck_Analyzer reports it invalid' in source
        assert 'silently dropped an operand' in source
        assert 'raise RuntimeError("BRepAlgoAPI_Fuse failed")' not in source
        assert 'raise RuntimeError("BRepAlgoAPI_Cut failed")' not in source
        assert 'raise RuntimeError("BRepAlgoAPI_Common failed")' not in source
        assert 'warning, not a refusal' not in source

    def test_every_kind_in_it_is_one_the_evaluator_skips(self):
        handled_earlier = {
            'extrude', 'cut_extrude', 'revolve', 'sweep',
            'pattern_linear', 'pattern_circular', 'mirror',
            'fillet', 'chamfer', 'loft', 'shell', 'draft', 'rib',
            'thicken', 'offset_face', 'delete_face',
            'union', 'difference', 'intersection',
        }
        assert not (UNBUILT_FEATURE_KINDS & handled_earlier)


class TestBooleanOperandNames:

    def test_union_reads_bodies(self):
        node = FeatureNode(name='Op', kind='union',
                           params={'bodies': ['A', 'B']})
        assert boolean_operand_names(node) == ['A', 'B']

    def test_difference_reads_base_then_tool(self):
        node = FeatureNode(name='Op', kind='difference',
                           params={'base': 'A', 'tool': 'B'})
        assert boolean_operand_names(node) == ['A', 'B']

    def test_difference_reads_base_then_every_tool(self):
        node = FeatureNode(name='Op', kind='difference',
                           params={'base': 'A', 'tools': ['B', 'C']})
        assert boolean_operand_names(node) == ['A', 'B', 'C']

    def test_intersection_reads_a_then_b(self):
        node = FeatureNode(name='Op', kind='intersection',
                           params={'a': 'A', 'b': 'B'})
        assert boolean_operand_names(node) == ['A', 'B']


# ── API, no OpenCASCADE ──────────────────────────────────────────────────────


class TestPartBoolean:

    def test_union_registers_the_feature(self):
        part = two_boxes(kind='union')
        node = part._feature_index['Op']
        assert node.kind == 'union'
        assert node.params['bodies'] == ['A', 'B']
        assert node.params['merge'] is True

    def test_difference_registers_the_feature(self):
        node = two_boxes(kind='difference')._feature_index['Op']
        assert node.kind == 'difference'
        assert node.params == {'base': 'A', 'tool': 'B'}

    def test_difference_registers_n_tools(self):
        part = two_boxes()
        a = part._feature_index['A']
        b = part._feature_index['B']

        @part.sketch(part.XY_plane, name='c_sk')
        def c_sk(sk):
            sk.polyline([(2 * inch, 0 * inch), (3 * inch, 0 * inch),
                         (3 * inch, 1 * inch), (2 * inch, 1 * inch)])
            return sk

        c = part.extrude(c_sk, depth=1 * inch, name='C')
        node = part.difference(a, b, c, name='Cut')
        assert node.kind == 'difference'
        assert node.params == {'base': 'A', 'tools': ['B', 'C']}
        assert boolean_operand_names(node) == ['A', 'B', 'C']

    def test_intersection_registers_the_feature(self):
        node = two_boxes(kind='intersection')._feature_index['Op']
        assert node.kind == 'intersection'
        assert node.params == {'a': 'A', 'b': 'B'}

    def test_union_registers_merge_false(self):
        part = two_boxes()
        a = part._feature_index['A']
        b = part._feature_index['B']
        node = part.union(a, b, merge=False, name='Bodies')
        assert node.kind == 'union'
        assert node.params['bodies'] == ['A', 'B']
        assert node.params['merge'] is False
        assert set(node.params) == {'bodies', 'merge'}

    def test_union_refuses_a_single_body(self):
        part = two_boxes()
        a = part._feature_index['A']
        with pytest.raises(ValueError, match='at least two'):
            part.union(a, name='Bad')

    def test_smooth_union_is_still_unbuilt(self):
        node = two_boxes(kind='smooth_union')._feature_index['Op']
        assert node.kind == 'smooth_union'
        assert node.kind in UNBUILT_FEATURE_KINDS


# ── Viewport ─────────────────────────────────────────────────────────────────


class TestTheViewportEmitsTheBoolean:

    def test_union_emits_sdf_union_of_the_operands(self):
        emitted = GlslSdfCompiler().compile(two_boxes(kind='union'))
        assert 'sdf_union' in emitted

    def test_n_tool_difference_emits_a_subtract_per_tool(self):
        part = two_boxes()
        a = part._feature_index['A']
        b = part._feature_index['B']

        @part.sketch(part.XY_plane, name='c_sk')
        def c_sk(sk):
            sk.polyline([(2 * inch, 0 * inch), (3 * inch, 0 * inch),
                         (3 * inch, 1 * inch), (2 * inch, 1 * inch)])
            return sk

        c = part.extrude(c_sk, depth=1 * inch, name='C')
        part.difference(a, b, c, name='Cut')
        emitted = GlslSdfCompiler().compile(part)
        assert emitted.count('sdf_subtract') >= 2

    def test_difference_emits_sdf_subtract(self):
        baseline = GlslSdfCompiler().compile(two_boxes())
        emitted = GlslSdfCompiler().compile(two_boxes(kind='difference'))
        assert emitted != baseline
        assert 'sdf_subtract' in emitted

    def test_intersection_emits_sdf_intersect(self):
        baseline = GlslSdfCompiler().compile(two_boxes())
        emitted = GlslSdfCompiler().compile(two_boxes(kind='intersection'))
        assert emitted != baseline
        assert 'sdf_intersect' in emitted

    def test_the_difference_field_is_negative_inside_a_and_positive_in_b_only(
            self):
        """The isosurface, not just the string.

        A − B keeps the non-overlapping half of A and drops the
        overlap and all of B. Units are SI metres.
        """
        from kenforma.gpu.glsl_eval import compile_part_field
        import numpy as np

        field = compile_part_field(two_boxes(kind='difference'))
        inside_a = field(np.array([[0.0127, 0.0127, 0.0127]]))
        in_overlap = field(np.array([[0.0381, 0.0381, 0.0127]]))
        only_b = field(np.array([[0.0635, 0.0635, 0.0127]]))
        assert inside_a[0] < 0.0
        assert in_overlap[0] > 0.0
        assert only_b[0] > 0.0

    def test_the_intersection_field_is_negative_only_in_the_overlap(self):
        from kenforma.gpu.glsl_eval import compile_part_field
        import numpy as np

        field = compile_part_field(two_boxes(kind='intersection'))
        inside_a = field(np.array([[0.0127, 0.0127, 0.0127]]))
        in_overlap = field(np.array([[0.0381, 0.0381, 0.0127]]))
        assert inside_a[0] > 0.0
        assert in_overlap[0] < 0.0

    def test_union_difference_and_intersection_are_listed_as_emitted(self):
        import kenforma.ui.gl.compiler as compiler
        doc = compiler.__doc__ or ''
        after = doc.split('Feature kinds this compiler emits', 1)[1]
        emit = after.split('Feature kinds this compiler skips', 1)[0]
        assert 'union' in emit
        assert 'difference' in emit
        assert 'intersection' in emit


# ── Against the solid OpenCASCADE actually builds ────────────────────────────


@pytest.mark.occ
class TestTheBooleanBuildsASolid:
    """Volume and B-rep presence, not a warn string.

    A skipped op on this fixture leaves the sequential-extrude fuse
    (7 in³). Difference is 3 in³; intersection is 1 in³. Matching
    the skip volume is how we would know the op did not fire.
    """

    def setup_method(self):
        pytest.importorskip(
            'OCC.Core', reason='pythonocc-core required for STEP evaluate')

    def _evaluate(self, part):
        from kenforma.export.step import FeatureEvaluator

        evaluator = FeatureEvaluator(part)
        compound, solids = evaluator.evaluate()
        return compound, solids, list(evaluator.warnings)

    def _measure(self, solid):
        from OCC.Core.BRepGProp import brepgprop
        from OCC.Core.GProp import GProp_GProps
        from OCC.Core.TopAbs import TopAbs_FACE, TopAbs_SOLID
        from OCC.Core.TopExp import TopExp_Explorer
        from OCC.Core.TopTools import TopTools_IndexedMapOfShape

        props = GProp_GProps()
        brepgprop.VolumeProperties(solid, props)
        faces, walk = TopTools_IndexedMapOfShape(), \
            TopExp_Explorer(solid, TopAbs_FACE)
        while walk.More():
            faces.Add(walk.Current())
            walk.Next()
        solids, swalk = TopTools_IndexedMapOfShape(), \
            TopExp_Explorer(solid, TopAbs_SOLID)
        while swalk.More():
            solids.Add(swalk.Current())
            swalk.Next()
        # A lone TopoDS_Solid is not walked as a child of itself.
        n_solids = solids.Size() or 1
        return props.Mass(), faces.Size(), n_solids

    def test_union_volume_is_the_fused_plates(self):
        _compound, solids, warnings = self._evaluate(two_boxes(kind='union'))
        assert len(solids) == 1
        volume, faces, n_solids = self._measure(solids[0])
        assert volume == pytest.approx(_UNION_MM3, rel=1e-5)
        assert faces >= 6
        assert n_solids >= 1
        assert not any('skipped' in w for w in warnings)
        assert not any('warning, not a refusal' in w for w in warnings)

    def _mm_box(self, part, name, origin, size, depth):
        ox, oy = origin
        sx, sy = size

        @part.sketch(part.XY_plane, name=f'{name}_sk')
        def box(sk):
            sk.polyline([
                (ox * mm, oy * mm), ((ox + sx) * mm, oy * mm),
                ((ox + sx) * mm, (oy + sy) * mm), (ox * mm, (oy + sy) * mm),
            ])
            return sk

        return part.extrude(box, depth=depth * mm, name=name)

    def test_public_n_tool_overlapping_analytic_volume(self):
        """Public ``difference(base, t1, t2)``: overlapping tools, analytic."""
        part = Part(units=UnitSystem(length=mm, angle=degree),
                    name='n_overlap', material=Material.aluminum())
        base = self._mm_box(part, 'Base', (0.0, 0.0), (20.0, 10.0), 10.0)
        tool_a = self._mm_box(part, 'ToolA', (1.0, 1.0), (6.0, 4.0), 4.0)
        tool_b = self._mm_box(part, 'ToolB', (4.0, 1.0), (6.0, 4.0), 4.0)
        part.difference(base, tool_a, tool_b, name='Cut')
        volume, _faces, n_solids = self._measure(
            self._evaluate(part)[1][0])
        # Union 144, not the sum 192.
        expected = 20.0 * 10.0 * 10.0 - 144.0
        assert n_solids >= 1
        assert volume == pytest.approx(expected, rel=1e-6)

    def test_public_n_tool_partly_outside_analytic_volume(self):
        """Public N-tool Cut: one tool crosses the base, analytic volume."""
        part = Part(units=UnitSystem(length=mm, angle=degree),
                    name='n_outside', material=Material.aluminum())
        base = self._mm_box(part, 'Base', (0.0, 0.0), (20.0, 10.0), 10.0)
        tool_a = self._mm_box(part, 'ToolA', (1.0, 1.0), (4.0, 4.0), 4.0)
        tool_b = self._mm_box(part, 'ToolB', (17.0, 1.0), (6.0, 4.0), 4.0)
        part.difference(base, tool_a, tool_b, name='Cut')
        volume, _faces, n_solids = self._measure(
            self._evaluate(part)[1][0])
        expected = 20.0 * 10.0 * 10.0 - (4.0 ** 3) - (3.0 * 4.0 * 4.0)
        assert n_solids >= 1
        assert volume == pytest.approx(expected, rel=1e-6)

    def test_difference_shrinks_the_solid(self):
        with_op = self._measure(self._evaluate(two_boxes(kind='difference'))[1][0])
        without = self._measure(self._evaluate(two_boxes())[1][0])
        assert with_op[0] == pytest.approx(_DIFF_MM3, rel=1e-5)
        assert without[0] == pytest.approx(_UNION_MM3, rel=1e-5)
        assert with_op[0] < without[0] - 1000.0
        assert with_op[1] >= 6

    def test_intersection_is_the_overlap_cube(self):
        volume, faces, n_solids = self._measure(
            self._evaluate(two_boxes(kind='intersection'))[1][0])
        assert volume == pytest.approx(_INTER_MM3, rel=1e-5)
        assert faces >= 6
        assert n_solids >= 1

    def test_union_matches_the_sequential_fuse_volume(self):
        """Union of the two seeds is the same solid sequential
        extrude already fused — and both are real, not a skip."""
        with_op = self._measure(self._evaluate(two_boxes(kind='union'))[1][0])
        without = self._measure(self._evaluate(two_boxes())[1][0])
        assert with_op[0] == pytest.approx(without[0], rel=1e-6)

    def test_export_writes_a_file_without_a_boolean_warning(
            self, tmp_path):
        from kenforma.export.step import export_step

        path = tmp_path / 'difference.step'
        result = export_step(two_boxes(kind='difference'), path)
        assert result.success, result.errors
        assert result.errors == []
        assert path.exists() and path.stat().st_size > 0
        assert not any('warning, not a refusal' in w
                       for w in result.warnings)

    def test_disjoint_intersection_is_refused(self):
        from kenforma.export.step import FeatureBuildError, FeatureEvaluator

        with pytest.raises(FeatureBuildError) as caught:
            FeatureEvaluator(disjoint_boxes()).evaluate()
        message = str(caught.value)
        assert "'Op'" in message
        assert 'intersection' in message
        assert 'volume' in message.lower() or 'empty' in message.lower()

    def test_smooth_union_is_refused(self):
        from kenforma.export.step import FeatureBuildError, FeatureEvaluator

        with pytest.raises(FeatureBuildError) as caught:
            FeatureEvaluator(two_boxes(kind='smooth_union')).evaluate()
        message = str(caught.value)
        assert "'Op'" in message
        assert 'smooth_union' in message
        assert 'does not build' in message

    def test_a_cut_operand_is_refused(self):
        from kenforma.export.step import FeatureBuildError, FeatureEvaluator

        part = Part(units=UnitSystem(length=inch, angle=degree),
                    name='cut_operand', material=Material.aluminum())

        @part.sketch(part.XY_plane, name='plate')
        def plate(sk):
            sk.polyline([(0 * inch, 0 * inch), (2 * inch, 0 * inch),
                         (2 * inch, 2 * inch), (0 * inch, 2 * inch)])
            return sk

        a = part.extrude(plate, depth=1 * inch, name='A')

        @part.sketch(part.XY_plane, name='hole')
        def hole(sk):
            sk.polyline([(0.5 * inch, 0.5 * inch), (1.5 * inch, 0.5 * inch),
                         (1.5 * inch, 1.5 * inch), (0.5 * inch, 1.5 * inch)])
            return sk

        cut = part.cut_extrude(hole, depth=1 * inch, name='Hole')
        part.union(a, cut, name='Op')
        with pytest.raises(FeatureBuildError) as caught:
            FeatureEvaluator(part).evaluate()
        assert 'cut' in str(caught.value).lower()

    def test_a_missing_operand_is_refused(self):
        from kenforma.export.step import FeatureBuildError, FeatureEvaluator

        part = two_boxes()
        part._register_feature(FeatureNode(
            name='Op', kind='difference',
            params={'base': 'A', 'tool': 'Missing'},
        ))
        with pytest.raises(FeatureBuildError) as caught:
            FeatureEvaluator(part).evaluate()
        assert 'Missing' in str(caught.value)
