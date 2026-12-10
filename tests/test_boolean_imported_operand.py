"""
tests/test_boolean_imported_operand.py
=====================================
15a. Difference with an imported (S1) body as an operand.
#3450. Union and Intersection of an imported operand.

A public Cut / Fuse / Common whose operand is an imported STEP
solid builds a real OCC boolean. STEP writes that solid, not a
compound of the pre-boolean import. Tangent or coplanar
imported-operand failures raise ``BooleanBuildError`` and write
no STEP.

Non-OCC tests pin the API and the ``BooleanBuildError`` path.
The volume / face / edge / round-trip half is ``pytest -m occ``.
"""

from __future__ import annotations

import math

import pytest

from kenforma.geometry import IMPORT_STEP_KIND, FaceStatus, hash_step_bytes
from kenforma.part import FeatureNode, Material, Part
from kenforma.units import UnitSystem, degree, mm


# 20 mm × 10 mm × 5 mm slab from the S1 native-op fixture.
_BOX_MM3 = 20.0 * 10.0 * 5.0
# Through cylinder, fully inside the slab in XY, same height.
_CYL_R_MM = 2.0
_CYL_H_MM = 5.0
_CYL_MM3 = math.pi * _CYL_R_MM ** 2 * _CYL_H_MM
_CUT_MM3 = _BOX_MM3 - _CYL_MM3
# Overhang pin: 5 mm past each cap of the 5 mm slab. Union adds
# the two nubs; intersection is still the through cylinder.
_OVERHANG_MM = 5.0
_PIN_EXTRA_MM3 = math.pi * _CYL_R_MM ** 2 * (2.0 * _OVERHANG_MM)
_UNION_OVERHANG_MM3 = _BOX_MM3 + _PIN_EXTRA_MM3
# KR-A S5 / review 5604210551: exact face / edge pins measured
# on OCC 8.0.1. Overhang union is a seamed through-cylinder
# (10 faces, 18 unique edges) on both the imported and native
# path. Intersection of the same pair is the through cylinder
# (3 faces, 3 edges — the extra edge is the seam).
_UNION_OVERHANG_FACES = 10
_UNION_OVERHANG_EDGES = 18
_INTERSECT_CYL_FACES = 3
_INTERSECT_CYL_EDGES = 3
# Self-fuse of two overlapping 10 mm cubes is 14 faces / 28
# edges, same as native Fuse of those cubes. Union with a
# contained tool is 22 / 44 on both imported and native —
# OCC Fuse keeps the internal tool faces. UnifySameDomain
# would collapse that to a 6-face box; native Fuse does not
# (no SimplifyResult / UnifySameDomain).
_OVERLAP_SELF_FUSE_FACES = 14
_OVERLAP_SELF_FUSE_EDGES = 28
_OVERLAP_CONTAINED_FACES = 22
_OVERLAP_CONTAINED_EDGES = 44
# Touching pair self-fuse: 10 faces, 20 unique edges, 40
# face-edge uses. Contained-tool union: 18 / 36. Far tool: 16.
_TOUCHING_SELF_FUSE_FACES = 10
_TOUCHING_SELF_FUSE_EDGES = 20
_TOUCHING_SELF_FUSE_EDGE_USES = 40
_TOUCHING_CONTAINED_FACES = 18
_TOUCHING_CONTAINED_EDGES = 36
_TOUCHING_PLUS_FAR_FACES = 16
# 1e-6 relative is the 15a pin. OCC Cut of a through cylinder
# inside a rectangular slab is analytic; looser would hide a
# compound-the-import-back-on failure (~2× volume). Same
# tolerance for Union / Intersection of the same fixtures.
_VOLUME_REL = 1e-6
# KR-A / QA2: the 174-case sweep has exactly these refusals.
_SWEEP_MATCHED = 171
_SWEEP_EMPTY_RESULT = 3


def _part(name='imported_cut'):
    return Part(
        units=UnitSystem(length=mm, angle=degree),
        name=name,
        material=Material.aluminum(),
    )


def _box_part():
    part = _part('box_src')

    @part.sketch(part.XY_plane, name='sk')
    def sk_(sk):
        sk.polyline([
            (0 * mm, 0 * mm), (20 * mm, 0 * mm),
            (20 * mm, 10 * mm), (0 * mm, 10 * mm),
        ])
        return sk

    part.extrude(sk_, depth=5.0 * mm, name='Box')
    return part


def _cyl_part():
    part = _part('cyl_src')

    @part.sketch(part.XY_plane, name='sk')
    def sk_(sk):
        sk.circle(sk.point(10 * mm, 5 * mm), _CYL_R_MM * mm)
        return sk

    part.extrude(sk_, depth=_CYL_H_MM * mm, name='Pin')
    return part


def _dummy_import(part, name='Housing'):
    return part._register_feature(FeatureNode(
        name=name,
        kind=IMPORT_STEP_KIND,
        params={
            'path': 'dummy.step',
            'content_hash': hash_step_bytes(b'ISO-10303-21;dummy'),
        },
    ))


def _native_cylinder(part, name='Pin'):
    @part.sketch(part.XY_plane, name=f'{name}_sk')
    def pin(sk):
        sk.circle(sk.point(10 * mm, 5 * mm), _CYL_R_MM * mm)
        return sk

    return part.extrude(pin, depth=_CYL_H_MM * mm, name=name)


def _overhang_pin(part, name='Pin', overhang_mm=5.0):
    """Cylinder that sticks out past the 5 mm slab on both caps."""
    start = part.offset_plane(
        part.XY_plane, offset=(-overhang_mm) * mm, name=f'{name}_plane')

    @part.sketch(start, name=f'{name}_sk')
    def pin(sk):
        sk.circle(sk.point(10 * mm, 5 * mm), _CYL_R_MM * mm)
        return sk

    return part.extrude(
        pin, depth=(_CYL_H_MM + 2.0 * overhang_mm) * mm, name=name)


def _native_box(part, name='Box'):
    @part.sketch(part.XY_plane, name=f'{name}_sk')
    def box(sk):
        sk.polyline([
            (0 * mm, 0 * mm), (20 * mm, 0 * mm),
            (20 * mm, 10 * mm), (0 * mm, 10 * mm),
        ])
        return sk

    return part.extrude(box, depth=5.0 * mm, name=name)


def _offset_box(part, name, origin, size, depth):
    """Axis-aligned box from ``origin`` with XY ``size`` and ``depth`` mm."""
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


def _volume(shape) -> float:
    from OCC.Core.BRepGProp import brepgprop
    from OCC.Core.GProp import GProp_GProps

    props = GProp_GProps()
    brepgprop.VolumeProperties(shape, props)
    return props.Mass()


def _n_faces(shape) -> int:
    from kenforma.geometry.step_import import iter_faces
    return len(iter_faces(shape))


def _n_solids(shape) -> int:
    from kenforma.export.step import FeatureEvaluator

    return FeatureEvaluator._imported_shape_solid_count(shape)


def _n_edges(shape) -> int:
    from OCC.Core.TopAbs import TopAbs_EDGE
    from OCC.Core.TopExp import TopExp_Explorer
    from OCC.Core.TopTools import TopTools_IndexedMapOfShape

    seen = TopTools_IndexedMapOfShape()
    walk = TopExp_Explorer(shape, TopAbs_EDGE)
    while walk.More():
        seen.Add(walk.Current())
        walk.Next()
    return int(seen.Size())


def _n_face_edges(shape) -> int:
    """Edge uses walked per face. KR-A's touching-union 40."""
    from OCC.Core.TopAbs import TopAbs_EDGE, TopAbs_FACE
    from OCC.Core.TopExp import TopExp_Explorer

    n = 0
    faces = TopExp_Explorer(shape, TopAbs_FACE)
    while faces.More():
        walk = TopExp_Explorer(faces.Current(), TopAbs_EDGE)
        while walk.More():
            n += 1
            walk.Next()
        faces.Next()
    return n


def _first_face(shape):
    from OCC.Core.TopAbs import TopAbs_FACE
    from OCC.Core.TopExp import TopExp_Explorer
    from OCC.Core.TopoDS import topods

    walk = TopExp_Explorer(shape, TopAbs_FACE)
    assert walk.More(), 'shape has no face'
    return topods.Face(walk.Current())


def _free_edge():
    from OCC.Core.BRepBuilderAPI import BRepBuilderAPI_MakeEdge
    from OCC.Core.gp import gp_Pnt

    return BRepBuilderAPI_MakeEdge(
        gp_Pnt(40.0, 0.0, 0.0), gp_Pnt(50.0, 0.0, 0.0)).Edge()


def _overhang_cyl_part():
    part = _part('overhang_src')
    _overhang_pin(part, overhang_mm=_OVERHANG_MM)
    return part


def _active(part):
    return {
        face.identifier for face in part.all_named_faces()
        if face.status is FaceStatus.ACTIVE
    }


def _removed(part):
    return {
        face.identifier for face in part.all_named_faces()
        if face.status is FaceStatus.REMOVED
    }


def _bind_named(part, compound):
    """``{identifier: (occ_face, ...)}`` via the drawing binder."""
    from kenforma.drawing.binding import assign_matches_multi, expected_attrs
    from kenforma.drawing.binding.occ_attrs import occ_face_attrs, seam_split_groups
    from kenforma.geometry.step_import import iter_faces

    faces = list(iter_faces(compound))
    occ_pairs = [(face, occ_face_attrs(face)) for face in faces]
    groups = seam_split_groups(faces)
    predicted = [
        (named, expected_attrs(named, part))
        for named in part.all_named_faces()
    ]
    assignments = assign_matches_multi(predicted, occ_pairs, groups=groups)
    return {named.identifier: occ for named, occ in assignments.items()}


def _invalid_box_solid():
    """A 20×10×5 mm box with one face reversed — ``BRepCheck`` fails."""
    from OCC.Core.BRep import BRep_Builder
    from OCC.Core.BRepBuilderAPI import BRepBuilderAPI_MakeSolid
    from OCC.Core.BRepCheck import BRepCheck_Analyzer
    from OCC.Core.BRepPrimAPI import BRepPrimAPI_MakeBox
    from OCC.Core.TopAbs import TopAbs_FACE
    from OCC.Core.TopExp import TopExp_Explorer
    from OCC.Core.TopoDS import TopoDS_Shell, topods

    box = BRepPrimAPI_MakeBox(20.0, 10.0, 5.0).Shape()
    builder = BRep_Builder()
    shell = TopoDS_Shell()
    builder.MakeShell(shell)
    walk = TopExp_Explorer(box, TopAbs_FACE)
    flipped = False
    while walk.More():
        face = topods.Face(walk.Current())
        if not flipped:
            face = topods.Face(face.Reversed())
            flipped = True
        builder.Add(shell, face)
        walk.Next()
    solid = BRepBuilderAPI_MakeSolid(shell).Solid()
    if BRepCheck_Analyzer(solid).IsValid():
        # Some OCC builds accept a reversed face. Drop a face instead.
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
        solid = BRepBuilderAPI_MakeSolid(shell).Solid()
    assert not BRepCheck_Analyzer(solid).IsValid()
    return solid


def _write_shell_step(path, *, closed: bool):
    """Write a box-derived shell STEP with no ``TopAbs_SOLID``."""
    from OCC.Core.BRep import BRep_Builder
    from OCC.Core.BRepPrimAPI import BRepPrimAPI_MakeBox
    from OCC.Core.IFSelect import IFSelect_RetDone
    from OCC.Core.STEPControl import STEPControl_AsIs, STEPControl_Writer
    from OCC.Core.TopAbs import TopAbs_FACE, TopAbs_SHELL
    from OCC.Core.TopExp import TopExp_Explorer
    from OCC.Core.TopoDS import TopoDS_Shell

    box = BRepPrimAPI_MakeBox(20.0, 10.0, 5.0).Shape()
    builder = BRep_Builder()
    shell = TopoDS_Shell()
    builder.MakeShell(shell)
    if closed:
        walk = TopExp_Explorer(box, TopAbs_SHELL)
        assert walk.More(), 'box has no shell'
        from OCC.Core.TopoDS import topods
        shell = topods.Shell(walk.Current())
    else:
        walk = TopExp_Explorer(box, TopAbs_FACE)
        skipped = False
        while walk.More():
            if not skipped:
                skipped = True
            else:
                builder.Add(shell, walk.Current())
            walk.Next()
    writer = STEPControl_Writer()
    assert int(writer.Transfer(shell, STEPControl_AsIs)) == int(IFSelect_RetDone)
    assert int(writer.Write(str(path))) == int(IFSelect_RetDone)
    return path


# ── Policy / API, no OpenCASCADE ─────────────────────────────────────────────


class TestImportedOperandPolicy:

    def test_boolean_build_error_is_public_and_a_feature_build_error(self):
        import pickle

        from kenforma import BooleanBuildError as top
        from kenforma.export import BooleanBuildError as pkg
        from kenforma.export.step import BooleanBuildError, FeatureBuildError

        assert top is BooleanBuildError
        assert pkg is BooleanBuildError
        assert issubclass(BooleanBuildError, FeatureBuildError)
        assert type(BooleanBuildError(
            'probe', op='difference', operands=('A', 'B'),
            reason='tangent',
        )) is BooleanBuildError
        first = RuntimeError('exact')
        retry = RuntimeError('fuzzy')
        err = BooleanBuildError(
            'probe', op='difference', operands=['Housing', 'Cutter'],
            reason='coplanar',
            first_error=first,
            retry_error=retry,
        )
        assert err.op == 'difference'
        assert err.operands == ('Housing', 'Cutter')
        assert err.reason == 'coplanar'
        assert err.first_error is first
        assert err.retry_error is retry
        assert isinstance(err, FeatureBuildError)
        restored = pickle.loads(pickle.dumps(err))
        assert type(restored) is BooleanBuildError
        assert restored.op == 'difference'
        assert restored.operands == ('Housing', 'Cutter')
        assert restored.reason == 'coplanar'
        assert str(restored.first_error) == 'exact'
        assert str(restored.retry_error) == 'fuzzy'

        class _UnpickleableOcc(Exception):
            def __reduce__(self):
                raise TypeError('cannot pickle OCC exception')

        occ = BooleanBuildError(
            'probe', op='difference', operands=('Housing', 'Cutter'),
            reason='invalid_result',
            first_error=_UnpickleableOcc('Standard_Failure'),
            retry_error=_UnpickleableOcc('BRepAlgoAPI'),
        )
        occ_restored = pickle.loads(pickle.dumps(occ))
        assert type(occ_restored) is BooleanBuildError
        assert type(occ_restored.first_error) is RuntimeError
        assert type(occ_restored.retry_error) is RuntimeError
        assert '_UnpickleableOcc: Standard_Failure' in str(
            occ_restored.first_error)
        assert '_UnpickleableOcc: BRepAlgoAPI' in str(
            occ_restored.retry_error)

    def test_fuzzy_retry_tolerance_is_fixed_and_set_once(self):
        from pathlib import Path

        from kenforma.export.step import _BOOLEAN_FUZZY_TOLERANCE_MM
        from kenforma.geometry.format_spec import step_export_source

        assert _BOOLEAN_FUZZY_TOLERANCE_MM == 1e-6
        root = Path(__file__).resolve().parent.parent
        source = step_export_source()
        pattern = (
            root / 'kenforma' / 'export' / '_pattern_boolean.py'
        ).read_text(encoding='utf-8')
        assert source.count('op.SetFuzzyValue') == 0
        assert pattern.count('op.SetFuzzyValue') == 1
        assert 'op.SetFuzzyValue(float(fuzzy))' in pattern
        assert source.count('_BOOLEAN_FUZZY_TOLERANCE_MM') >= 2
        assert 'HasWarnings' in source
        assert 'negative volume' in source

    def test_haswarnings_of_kept_attempt_land_in_step_export_result(self):
        """Builder HasWarnings from the kept attempt only.

        A discarded first attempt's warnings must not appear on a
        successful export.
        """
        from kenforma.export.step import (
            FeatureEvaluator, StepExportResult, _forward_boolean_op_warnings,
        )

        class _Solid:
            def IsNull(self):
                return False

        class _Op:
            def HasWarnings(self):
                return True

            def DumpWarningsToString(self):
                return 'KEPT_RETRY'

        forwarded = []
        _forward_boolean_op_warnings(forwarded, _Op(), 'difference')
        assert forwarded
        assert 'KEPT_RETRY' in forwarded[0]

        ev = FeatureEvaluator(_part())
        node = FeatureNode(name='Cut', kind='difference', params={})

        def fake_op(kind, a, b, fuzzy=None, warnings=None):
            if warnings is not None:
                if fuzzy is None:
                    warnings.append(
                        'BRepAlgoAPI difference reported warnings: '
                        'DISCARDED_FIRST')
                    raise RuntimeError('exact failed')
                warnings.append(
                    'BRepAlgoAPI difference reported warnings: KEPT_RETRY')
            return _Solid()

        ev._boolean_op = fake_op
        ev._shape_is_valid = lambda shape: True
        ev._solid_volume = lambda shape: 1.0
        ev._imported_shape_solid_count = lambda shape: 1
        result = ev._boolean_imported_operands(
            node, ('Housing', 'Cutter'), (object(), object()))
        assert result is not None
        exported = StepExportResult(success=True, warnings=list(ev.warnings))
        joined = '\n'.join(exported.warnings)
        assert 'KEPT_RETRY' in joined
        assert 'DISCARDED_FIRST' not in joined
        assert any(
            'BRepAlgoAPI difference reported warnings' in item
            for item in exported.warnings
        )

    def test_fuzzy_retry_succeeds_on_second_attempt_and_warns(self):
        """Monkeypatched ``_boolean_op``: first fail, fuzzy success is kept.

        1e-6 mm rarely rescues a real mismatch; this does not call OCC.
        """
        from kenforma.export.step import (
            FeatureEvaluator, _BOOLEAN_FUZZY_TOLERANCE_MM,
        )

        ev = FeatureEvaluator(_part())
        node = FeatureNode(name='Cut', kind='difference', params={})
        names = ('Housing', 'Cutter')
        shapes = (object(), object())

        class _Solid:
            def IsNull(self):
                return False

        sentinel = _Solid()
        calls = []

        def fake_op(kind, a, b, fuzzy=None, warnings=None):
            calls.append(fuzzy)
            if fuzzy is None:
                raise RuntimeError('exact failed')
            return sentinel

        ev._boolean_op = fake_op
        ev._shape_is_valid = lambda shape: True
        ev._solid_volume = lambda shape: 1.0
        ev._imported_shape_solid_count = lambda shape: 1

        result = ev._boolean_imported_operands(node, names, shapes)
        assert result is sentinel
        assert calls == [None, _BOOLEAN_FUZZY_TOLERANCE_MM]
        assert ev.warnings == [
            "'Cut': difference of imported operands built only with "
            f"SetFuzzyValue({_BOOLEAN_FUZZY_TOLERANCE_MM}) mm"
        ]

    def test_fuzzy_retry_raises_boolean_build_error_when_both_fail(self):
        from kenforma.export.step import (
            BooleanBuildError, FeatureBuildError, FeatureEvaluator,
            _BOOLEAN_FUZZY_TOLERANCE_MM,
        )

        ev = FeatureEvaluator(_part())
        node = FeatureNode(name='Cut', kind='difference', params={})
        names = ('Housing', 'Cutter')
        shapes = (object(), object())
        calls = []

        def fake_op(kind, a, b, fuzzy=None, warnings=None):
            calls.append(fuzzy)
            raise RuntimeError(f'fail fuzzy={fuzzy!r}')

        ev._boolean_op = fake_op
        with pytest.raises(BooleanBuildError) as caught:
            ev._boolean_imported_operands(node, names, shapes)
        err = caught.value
        assert isinstance(err, FeatureBuildError)
        assert calls == [None, _BOOLEAN_FUZZY_TOLERANCE_MM]
        assert err.op == 'difference'
        assert err.operands == names
        assert err.reason == 'invalid_result'
        assert err.first_error is not None
        assert err.retry_error is not None
        assert err.__cause__ is err.retry_error
        assert err.retry_error.__cause__ is err.first_error
        assert 'fail fuzzy=None' in str(err.first_error)
        assert f'fail fuzzy={_BOOLEAN_FUZZY_TOLERANCE_MM!r}' in str(
            err.retry_error)

    def test_negative_volume_is_invalid_result(self):
        from kenforma.export.step import BooleanBuildError, FeatureEvaluator

        ev = FeatureEvaluator(_part())
        node = FeatureNode(name='Cut', kind='difference', params={})
        names = ('Housing', 'Cutter')
        shapes = (object(), object())

        class _Solid:
            def IsNull(self):
                return False

        ev._boolean_op = lambda kind, a, b, fuzzy=None, warnings=None: _Solid()
        ev._shape_is_valid = lambda shape: True
        ev._solid_volume = lambda shape: -1.0
        ev._imported_shape_solid_count = lambda shape: 1
        with pytest.raises(BooleanBuildError) as caught:
            ev._boolean_imported_operands(node, names, shapes)
        assert caught.value.reason == 'invalid_result'

    def _stub_imported_cut(self, *, result_volume, tool_volumes=(5.0,)):
        """Evaluator whose imported Cut returns a dummy solid.

        ``tool_volumes`` is one mm³ per tool. The one-tool default
        (base 10, tool 5) is the #3223 pin.
        """
        from kenforma.export.step import FeatureEvaluator

        ev = FeatureEvaluator(_part())
        node = FeatureNode(name='Cut', kind='difference', params={})
        if len(tool_volumes) == 1:
            names = ('Housing', 'Cutter')
        else:
            names = ('Housing',) + tuple(
                f'Cutter{i + 1}' for i in range(len(tool_volumes)))
        base = object()
        tools = tuple(object() for _ in tool_volumes)

        class _Solid:
            def IsNull(self):
                return False

        sentinel = _Solid()
        calls = []
        seen_tools = []

        def fake_op(kind, a, b, fuzzy=None, warnings=None):
            calls.append(fuzzy)
            seen_tools.append(b)
            return sentinel

        ev._boolean_op = fake_op
        ev._shape_is_valid = lambda shape: True
        ev._imported_shape_solid_count = lambda shape: 1

        by_tool = {id(tool): vol for tool, vol in zip(tools, tool_volumes)}

        def vol(shape):
            if shape is base:
                return 10.0
            tool_vol = by_tool.get(id(shape))
            if tool_vol is not None:
                return tool_vol
            return result_volume(shape, sentinel)

        ev._solid_volume = vol
        ev._stub_tools_seen = seen_tools
        return ev, node, names, (base,) + tools, sentinel, calls

    def test_cut_volume_bounds_fail_is_invalid_result_and_retries(self):
        """#2867 bounds on an imported Cut are invalid_result + retry."""
        from kenforma.export.step import (
            BooleanBuildError, FeatureBuildError,
            _BOOLEAN_FUZZY_TOLERANCE_MM,
        )

        ev, node, names, shapes, _sentinel, calls = self._stub_imported_cut(
            result_volume=lambda shape, sentinel: 100.0)

        with pytest.raises(BooleanBuildError) as caught:
            ev._boolean_imported_operands(node, names, shapes)
        err = caught.value
        assert type(err) is BooleanBuildError
        assert isinstance(err, FeatureBuildError)
        assert err.reason == 'invalid_result'
        assert err.op == 'difference'
        assert err.operands == names
        assert calls == [None, _BOOLEAN_FUZZY_TOLERANCE_MM]
        assert err.first_error is not None
        assert err.retry_error is not None
        assert 'volume-inconsistent' in str(err.first_error)
        assert 'volume-inconsistent' in str(err.retry_error)
        assert 'larger than the base' in str(err.first_error)

    def test_cut_over_removal_is_invalid_result_and_retries(self):
        """Result smaller than base minus tool is also invalid_result."""
        from kenforma.export.step import (
            BooleanBuildError, _BOOLEAN_FUZZY_TOLERANCE_MM,
        )

        ev, node, names, shapes, _sentinel, calls = self._stub_imported_cut(
            result_volume=lambda shape, sentinel: 1.0)

        with pytest.raises(BooleanBuildError) as caught:
            ev._boolean_imported_operands(node, names, shapes)
        err = caught.value
        assert err.reason == 'invalid_result'
        assert calls == [None, _BOOLEAN_FUZZY_TOLERANCE_MM]
        assert err.first_error is not None
        assert err.retry_error is not None
        assert 'removed more than the tool' in str(err.first_error)

    def test_two_tool_imported_difference_uses_summed_tool_volume(self):
        """Base 10 minus tools 3+3 with result 4 is in bounds only as a sum.

        The per-tool check (10 − 3 = 7 > 4) wrongly refuses this.
        """
        ev, _node, _names, shapes, sentinel, _calls = self._stub_imported_cut(
            result_volume=lambda shape, s: 4.0,
            tool_volumes=(3.0, 3.0),
        )
        result, failure, cause, _warns = ev._try_imported_boolean(
            'difference', list(shapes))
        assert result is sentinel
        assert failure is None
        assert cause is None

    def test_two_tool_imported_difference_over_removal_still_refuses(self):
        """Result 3 is below base 10 minus tools 3+3, so still invalid."""
        from kenforma.export.step import (
            BooleanBuildError, _BOOLEAN_FUZZY_TOLERANCE_MM,
        )

        ev, node, names, shapes, _sentinel, calls = self._stub_imported_cut(
            result_volume=lambda shape, s: 3.0,
            tool_volumes=(3.0, 3.0),
        )
        with pytest.raises(BooleanBuildError) as caught:
            ev._boolean_imported_operands(node, names, shapes)
        err = caught.value
        assert err.reason == 'invalid_result'
        assert calls == [None, _BOOLEAN_FUZZY_TOLERANCE_MM]
        assert err.first_error is not None
        assert err.retry_error is not None
        assert '6.000' in str(err.first_error)
        assert '6.000' in str(err.retry_error)
        assert 'removed more than' in str(err.first_error)

    def test_two_tool_imported_difference_overlapping_tools_not_refused(self):
        """Base 10, tools 5+5, result 3 sits below 10 − max(tool).

        An overlap would give that volume. The per-tool bound
        (10 − 5 = 5 > 3) wrongly refuses; the sum (10 − 10 = 0)
        accepts.
        """
        ev, _node, _names, shapes, sentinel, _calls = self._stub_imported_cut(
            result_volume=lambda shape, s: 3.0,
            tool_volumes=(5.0, 5.0),
        )
        result, failure, cause, _warns = ev._try_imported_boolean(
            'difference', list(shapes))
        assert result is sentinel
        assert failure is None
        assert cause is None

    def test_two_tool_imported_difference_cuts_every_tool(self):
        """Neither tool is dropped from the imported Cut."""
        ev, _node, _names, shapes, sentinel, _calls = self._stub_imported_cut(
            result_volume=lambda shape, s: 4.0,
            tool_volumes=(3.0, 3.0),
        )
        result, failure, _cause, _warns = ev._try_imported_boolean(
            'difference', list(shapes))
        assert result is sentinel
        assert failure is None
        collected = []
        for item in ev._stub_tools_seen:
            if isinstance(item, (list, tuple)):
                collected.extend(item)
            else:
                collected.append(item)
        assert shapes[1] in collected
        assert shapes[2] in collected

    def test_single_tool_imported_cut_bounds_unchanged(self):
        """One-tool over-removal text stays the #3223 message."""
        ev, _node, _names, shapes, _sentinel, _calls = self._stub_imported_cut(
            result_volume=lambda shape, sentinel: 1.0)
        _result, failure, cause, _warns = ev._try_imported_boolean(
            'difference', list(shapes))
        assert failure == 'invalid_result'
        assert str(cause) == (
            'BRepAlgoAPI difference volume 1.000 mm3 removed '
            'more than the tool 5.000 mm3 from the '
            'base 10.000 mm3. The operation is '
            'volume-inconsistent.'
        )

    def test_public_difference_with_three_operands_is_not_count_refused(self):
        """#3233: ``_apply_boolean`` no longer stops Difference at two."""
        from kenforma.export.step import FeatureEvaluator

        part = _part()
        base = part._register_feature(FeatureNode(
            name='Housing', kind='extrude', params={}))
        cutter = part._register_feature(FeatureNode(
            name='Cutter', kind='extrude', params={}))
        extra = part._register_feature(FeatureNode(
            name='Extra', kind='extrude', params={}))
        node = part.difference(base, cutter, extra, name='Cut')
        ev = FeatureEvaluator(part)
        dummy = object()
        cuts = []

        def stub_cut(a, b):
            cuts.append((a, b))
            return dummy

        ev._seed_placements = lambda seed_node, feat_name: (
            dummy, True, [None])
        ev._apply_transform = lambda shape, placement, copy=True: dummy
        ev._cut = stub_cut
        ev._require_boolean_solid = lambda node, result: None
        ev._cache_seed_shape = lambda *args, **kwargs: None
        result = ev._apply_boolean(node, None)
        assert result is dummy
        assert len(cuts) == 2

    def test_public_difference_registers_n_tools(self):
        """Users write ``difference(base, tool1, tool2, …)``."""
        from kenforma.geometry._propagation import boolean_operand_names

        part = _part()
        base = _native_box(part)
        pin = _native_cylinder(part, name='Pin')
        extra = _native_cylinder(part, name='Extra')
        node = part.difference(base, pin, extra, name='Cut')
        assert node.kind == 'difference'
        assert node.params == {'base': 'Box', 'tools': ['Pin', 'Extra']}
        assert boolean_operand_names(node) == ['Box', 'Pin', 'Extra']
        assert list(node.children) == [base, pin, extra]

    def test_public_difference_one_tool_params_stay_base_and_tool(self):
        """One-tool params stay ``{'base', 'tool'}``."""
        part = _part()
        imported = _dummy_import(part)
        pin = _native_cylinder(part)
        node = part.difference(imported, pin, name='Cut')
        assert node.params == {'base': 'Housing', 'tool': 'Pin'}

    def test_public_difference_refuses_a_base_with_no_tool(self):
        part = _part()
        base = _dummy_import(part)
        with pytest.raises(ValueError, match='at least one tool'):
            part.difference(base, name='Cut')

    def test_as_boolean_tools_handles_iterables_and_one_element_slice(self):
        """QA2 N2: non-list iterables and ``shapes[1:]`` of length 1."""
        from kenforma.export.step import _as_boolean_tools

        assert _as_boolean_tools(['Cutter']) == ('Cutter',)
        assert _as_boolean_tools(('Cutter', 'Extra')) == ('Cutter', 'Extra')
        assert _as_boolean_tools(name for name in ('Cutter', 'Extra')) == (
            'Cutter', 'Extra')
        assert _as_boolean_tools('Cutter') == ('Cutter',)
        assert _as_boolean_tools(None) == ()

        class _Once:
            def __init__(self, item):
                self._item = item

            def __iter__(self):
                yield self._item

        assert _as_boolean_tools(_Once('Cutter')) == ('Cutter',)

        class _Shape:
            def IsNull(self):
                return False

        shape = _Shape()
        assert _as_boolean_tools(shape) == (shape,)

    def test_one_tool_over_removal_text_identical_for_bare_shape_and_slice(self):
        """One-tool #3223 text stays byte-identical for a 1-element slice."""
        ev, _node, _names, shapes, _sentinel, _calls = self._stub_imported_cut(
            result_volume=lambda shape, sentinel: 1.0)
        base, tool = shapes[0], shapes[1]
        expected = (
            'BRepAlgoAPI difference volume 1.000 mm3 removed '
            'more than the tool 5.000 mm3 from the '
            'base 10.000 mm3. The operation is '
            'volume-inconsistent.'
        )
        from_slice = ev._imported_cut_volume_failure(
            'difference', 1.0, base, shapes[1:])
        from_bare = ev._imported_cut_volume_failure(
            'difference', 1.0, base, tool)
        from_iter = ev._imported_cut_volume_failure(
            'difference', 1.0, base, (t for t in shapes[1:]))
        assert str(from_slice) == expected
        assert str(from_bare) == expected
        assert str(from_iter) == expected

    def test_cut_volume_bounds_fail_then_retry_succeeds_and_warns(self):
        """First attempt fails the bounds; fuzzy retry that passes is kept."""
        from kenforma.export.step import (
            FeatureEvaluator, StepExportResult, _BOOLEAN_FUZZY_TOLERANCE_MM,
        )

        class _Solid:
            def IsNull(self):
                return False

        first_solid, retry_solid = _Solid(), _Solid()
        ev = FeatureEvaluator(_part())
        node = FeatureNode(name='Cut', kind='difference', params={})
        names = ('Housing', 'Cutter')
        base, tool = object(), object()
        calls = []

        def fake_op(kind, a, b, fuzzy=None, warnings=None):
            calls.append(fuzzy)
            return first_solid if fuzzy is None else retry_solid

        ev._boolean_op = fake_op
        ev._shape_is_valid = lambda shape: True
        ev._imported_shape_solid_count = lambda shape: 1

        def vol(shape):
            if shape is base:
                return 10.0
            if shape is tool:
                return 5.0
            if shape is first_solid:
                return 100.0
            if shape is retry_solid:
                return 6.0
            return 0.0

        ev._solid_volume = vol
        result = ev._boolean_imported_operands(node, names, (base, tool))
        assert result is retry_solid
        assert calls == [None, _BOOLEAN_FUZZY_TOLERANCE_MM]
        exported = StepExportResult(success=True, warnings=list(ev.warnings))
        assert exported.warnings == [
            "'Cut': difference of imported operands built only with "
            f"SetFuzzyValue({_BOOLEAN_FUZZY_TOLERANCE_MM}) mm"
        ]

    def test_apply_boolean_volume_bounds_are_boolean_build_error(self):
        """The post-success FeatureBuildError path is gone for imports."""
        from kenforma.export.step import (
            BooleanBuildError, FeatureBuildError, FeatureEvaluator,
            _BOOLEAN_FUZZY_TOLERANCE_MM,
        )

        part = _part()
        imported = _dummy_import(part)
        pin = _native_cylinder(part)
        node = part.difference(imported, pin, name='Cut')
        ev = FeatureEvaluator(part)

        class _Solid:
            def IsNull(self):
                return False

        base, tool, result = object(), object(), _Solid()
        calls = []

        ev._imported_operand_shape = lambda *_a, **_k: (0, base)
        ev._require_imported_operand_solid = lambda *_a, **_k: None
        ev._seed_placements = lambda seed_node, feat_name: (
            tool, True, [None])
        ev._apply_transform = lambda shape, placement, copy=True: tool

        def fake_op(kind, a, b, fuzzy=None, warnings=None):
            calls.append(fuzzy)
            return result

        ev._boolean_op = fake_op
        ev._shape_is_valid = lambda shape: True
        ev._imported_shape_solid_count = lambda shape: 1

        def vol(shape):
            if shape is base:
                return 10.0
            if shape is tool:
                return 5.0
            return 100.0

        ev._solid_volume = vol
        ev._cache_seed_shape = lambda *_a, **_k: None
        ev._consume_imported_operands = lambda *_a, **_k: None

        with pytest.raises(BooleanBuildError) as caught:
            ev._apply_boolean(node, None)
        err = caught.value
        assert type(err) is BooleanBuildError
        assert isinstance(err, FeatureBuildError)
        assert err.reason == 'invalid_result'
        assert calls == [None, _BOOLEAN_FUZZY_TOLERANCE_MM]
        assert err.first_error is not None
        assert err.retry_error is not None

    def test_native_cut_volume_bounds_stay_feature_build_error(self):
        """Native #2867 cut bounds stay FeatureBuildError, not Boolean."""
        from kenforma.export.step import BooleanBuildError, FeatureBuildError

        ev, _node, _names, _shapes, _sentinel, _calls = (
            self._stub_imported_cut(result_volume=lambda shape, s: 100.0))
        ev._cached_solid_volume = lambda shape: {
            'result': 100.0, 'base': 10.0, 'tool': 5.0,
        }[shape]
        with pytest.raises(FeatureBuildError) as caught:
            ev._validate_boolean_volumes(
                'cut', 'result', ['base', 'tool'])
        assert type(caught.value) is FeatureBuildError
        assert not isinstance(caught.value, BooleanBuildError)
        assert 'larger than the base' in str(caught.value)

    def test_native_difference_does_not_call_boolean_op(self):
        from kenforma.export.step import FeatureEvaluator

        part = _part()
        base = part._register_feature(FeatureNode(
            name='Box', kind='extrude', params={}))
        tool = part._register_feature(FeatureNode(
            name='Pin', kind='extrude', params={}))
        node = part.difference(base, tool, name='Cut')
        ev = FeatureEvaluator(part)
        calls = []
        dummy = object()

        def spy_op(*_args, **_kwargs):
            calls.append(True)
            raise AssertionError(
                '_boolean_op should not run on a native Difference')

        ev._boolean_op = spy_op
        ev._seed_placements = lambda seed_node, feat_name: (
            dummy, True, [None])
        ev._apply_transform = lambda shape, placement, copy=True: dummy
        ev._cut = lambda a, b: dummy
        ev._require_boolean_solid = lambda node, result: None
        ev._cache_seed_shape = lambda *args, **kwargs: None

        result = ev._apply_boolean(node, None)
        assert result is dummy
        assert calls == []

    def test_difference_registers_an_imported_base(self):
        part = _part()
        imported = _dummy_import(part)
        pin = _native_cylinder(part)
        node = part.difference(imported, pin, name='Cut')
        assert node.kind == 'difference'
        assert node.params == {'base': 'Housing', 'tool': 'Pin'}

    def test_difference_registers_an_imported_tool(self):
        part = _part()
        box = _native_box(part)
        imported = _dummy_import(part, name='Cutter')
        node = part.difference(box, imported, name='Cut')
        assert node.kind == 'difference'
        assert node.params == {'base': 'Box', 'tool': 'Cutter'}

    def test_union_and_intersection_still_register_the_feature(self):
        """The API accepts the feature. Evaluate runs the imported path."""
        part = _part()
        imported = _dummy_import(part)
        pin = _native_cylinder(part)
        joined = part.union(imported, pin, name='Join')
        meet = part.intersection(imported, pin, name='Meet')
        assert joined.kind == 'union'
        assert meet.kind == 'intersection'

    def test_source_no_longer_refuses_imported_union_or_intersection(self):
        """#3450: the 15a Union / Intersection refuse is gone."""
        from kenforma.geometry.format_spec import step_export_source
        source = step_export_source()
        assert 'S1 compounds imports and never fuses them' not in source
        assert 'of an import is refused rather than' not in source
        assert "welding the foreign B-rep into the native solid" not in source

    def test_source_refuses_a_free_face_by_name(self):
        """#3462 S3: prepare names the free face rather than dropping it."""
        from pathlib import Path

        from kenforma.export import _imported_boolean as module

        text = Path(module.__file__).read_text(encoding='utf-8')
        assert "'imported operand contains a free face, shell, '" in text
        assert "'edge, wire or vertex'" in text
        assert 'def _imported_operand_has_free_face' in text
        assert 'def _imported_operand_free_children' in text

    def test_apply_boolean_imported_union_uses_imported_path(self):
        from kenforma.export.step import FeatureEvaluator

        part = _part()
        imported = _dummy_import(part)
        pin = _native_cylinder(part)
        node = part.union(imported, pin, name='Join')
        ev = FeatureEvaluator(part)
        sentinel = object()
        calls = []

        def fake_imported(node, names, shapes):
            calls.append((node.kind, tuple(names), len(shapes)))
            return sentinel

        ev._boolean_imported_operands = fake_imported
        ev._imported_operand_shape = lambda *_a, **_k: (0, object())
        ev._require_imported_operand_solid = lambda *_a, **_k: None
        ev._seed_placements = lambda seed_node, feat_name: (
            object(), True, [None])
        ev._apply_transform = lambda shape, placement, copy=True: object()
        ev._cache_seed_shape = lambda *_a, **_k: None
        ev._consume_imported_operands = lambda *_a, **_k: None

        result = ev._apply_boolean(node, None)
        assert result is sentinel
        assert calls == [('union', ('Housing', 'Pin'), 2)]

    def test_apply_boolean_imported_intersection_uses_imported_path(self):
        from kenforma.export.step import FeatureEvaluator

        part = _part()
        imported = _dummy_import(part)
        pin = _native_cylinder(part)
        node = part.intersection(imported, pin, name='Meet')
        ev = FeatureEvaluator(part)
        sentinel = object()
        calls = []

        def fake_imported(node, names, shapes):
            calls.append((node.kind, tuple(names), len(shapes)))
            return sentinel

        ev._boolean_imported_operands = fake_imported
        ev._imported_operand_shape = lambda *_a, **_k: (0, object())
        ev._require_imported_operand_solid = lambda *_a, **_k: None
        ev._seed_placements = lambda seed_node, feat_name: (
            object(), True, [None])
        ev._apply_transform = lambda shape, placement, copy=True: object()
        ev._cache_seed_shape = lambda *_a, **_k: None
        ev._consume_imported_operands = lambda *_a, **_k: None

        result = ev._apply_boolean(node, None)
        assert result is sentinel
        assert calls == [('intersection', ('Housing', 'Pin'), 2)]

    def test_imported_union_too_large_is_invalid_result_and_retries(self):
        """Result past the sum of the operands is invalid_result."""
        from kenforma.export.step import (
            BooleanBuildError, FeatureBuildError, FeatureEvaluator,
            _BOOLEAN_FUZZY_TOLERANCE_MM,
        )

        ev = FeatureEvaluator(_part())
        node = FeatureNode(name='Join', kind='union', params={})
        names = ('Housing', 'Boss')
        left, right = object(), object()
        calls = []

        class _Solid:
            def IsNull(self):
                return False

        huge = _Solid()

        def fake_op(kind, a, b, fuzzy=None, warnings=None):
            calls.append(fuzzy)
            return huge

        ev._boolean_op = fake_op
        ev._shape_is_valid = lambda shape: True
        ev._imported_shape_solid_count = lambda shape: 1

        def vol(shape):
            if shape is left:
                return 10.0
            if shape is right:
                return 5.0
            return 100.0

        ev._solid_volume = vol
        with pytest.raises(BooleanBuildError) as caught:
            ev._boolean_imported_operands(node, names, (left, right))
        err = caught.value
        assert type(err) is BooleanBuildError
        assert isinstance(err, FeatureBuildError)
        assert err.reason == 'invalid_result'
        assert err.op == 'union'
        assert err.operands == names
        assert calls == [None, _BOOLEAN_FUZZY_TOLERANCE_MM]
        assert 'exceeds the sum of its operands' in str(err.first_error)

    def test_imported_intersection_too_large_is_invalid_result_and_retries(
            self):
        """Result past the smaller operand is invalid_result."""
        from kenforma.export.step import (
            BooleanBuildError, FeatureEvaluator, _BOOLEAN_FUZZY_TOLERANCE_MM,
        )

        ev = FeatureEvaluator(_part())
        node = FeatureNode(name='Meet', kind='intersection', params={})
        names = ('Housing', 'Pin')
        left, right = object(), object()
        calls = []

        class _Solid:
            def IsNull(self):
                return False

        huge = _Solid()

        def fake_op(kind, a, b, fuzzy=None, warnings=None):
            calls.append(fuzzy)
            return huge

        ev._boolean_op = fake_op
        ev._shape_is_valid = lambda shape: True
        ev._imported_shape_solid_count = lambda shape: 1

        def vol(shape):
            if shape is left:
                return 10.0
            if shape is right:
                return 5.0
            return 8.0

        ev._solid_volume = vol
        with pytest.raises(BooleanBuildError) as caught:
            ev._boolean_imported_operands(node, names, (left, right))
        err = caught.value
        assert err.reason == 'invalid_result'
        assert err.op == 'intersection'
        assert err.operands == names
        assert calls == [None, _BOOLEAN_FUZZY_TOLERANCE_MM]
        assert 'exceeds the smaller operand' in str(err.first_error)

    def test_imported_boolean_mixin_holds_union_and_intersection_bounds(self):
        """Volume bounds live on ImportedBoolean, mixed into FeatureEvaluator.

        Without the mixin, FeatureEvaluator would not have
        ``_imported_boolean_volume_failure`` and an inlined copy
        would grow ``step.py`` past the 1e6-byte tracked-file gate.
        """
        from kenforma.export._imported_boolean import ImportedBoolean
        from kenforma.export.step import FeatureEvaluator

        assert issubclass(FeatureEvaluator, ImportedBoolean)

        class _Stub(ImportedBoolean):
            def _solid_volume(self, shape):
                return {'a': 10.0, 'b': 5.0}[shape]

            def _boolean_volume_tol(self, *volumes):
                return 1e-6

            def _imported_cut_volume_failure(self, kind, volume, base, tools):
                return RuntimeError('cut')

        stub = _Stub()
        too_big = stub._imported_boolean_volume_failure(
            'union', 100.0, ('a', 'b'))
        assert 'exceeds the sum of its operands' in str(too_big)
        too_small = stub._imported_boolean_volume_failure(
            'union', 4.0, ('a', 'b'))
        assert 'smaller than its largest operand' in str(too_small)
        meet = stub._imported_boolean_volume_failure(
            'intersection', 8.0, ('a', 'b'))
        assert 'exceeds the smaller operand' in str(meet)
        assert stub._imported_boolean_volume_failure(
            'union', 12.0, ('a', 'b')) is None
        assert stub._imported_boolean_volume_failure(
            'intersection', 4.0, ('a', 'b')) is None
        assert str(stub._imported_boolean_volume_failure(
            'difference', 1.0, ('a', 'b'))) == 'cut'

    def test_self_fuse_is_a_noop_for_one_solid(self):
        from kenforma.export.step import FeatureEvaluator

        ev = FeatureEvaluator(_part())
        one = object()
        ev._imported_operand_solids = lambda shape: [one]
        assert ev._self_fuse_imported_operand(one) is one

    def test_self_fuse_fuses_overlapping_children_before_the_public_op(self):
        from kenforma.export.step import FeatureEvaluator

        left, right, fused = object(), object(), object()
        calls = []

        def fake_op(kind, a, b, fuzzy=None, warnings=None):
            calls.append((kind, a, b, fuzzy))
            return fused

        ev = FeatureEvaluator(_part())
        ev._imported_operand_solids = lambda shape: [left, right]
        ev._boolean_op = fake_op
        ev._shape_is_valid = lambda shape: True
        assert ev._self_fuse_imported_operand(object()) is fused
        assert calls == [('union', left, right, None)]

    def test_self_fuse_failure_is_invalid_result_named_overlap(self):
        from kenforma.export.step import BooleanBuildError, FeatureEvaluator

        ev = FeatureEvaluator(_part())
        ev._imported_operand_solids = lambda shape: [object(), object()]

        def boom(kind, a, b, fuzzy=None, warnings=None):
            raise RuntimeError('bop')

        ev._boolean_op = boom
        node = FeatureNode(name='Join', kind='union', params={})
        with pytest.raises(BooleanBuildError) as caught:
            ev._boolean_imported_operands(
                node, ('Housing', 'Pin'), (object(), object()))
        err = caught.value
        assert err.reason == 'invalid_result'
        assert err.op == 'union'
        assert 'could not be fused' in str(err.first_error)
        assert 'overlap' in str(err.first_error)

    def test_volume_bounds_use_self_fused_material_not_the_child_sum(self):
        """GProp of overlapping children sums 20; true material is 15."""
        from kenforma.export.step import BooleanBuildError, FeatureEvaluator

        compound, tool = object(), object()
        fused_import = object()

        class _Solid:
            def IsNull(self):
                return False

        huge = _Solid()
        ev = FeatureEvaluator(_part())
        ev._imported_operand_solids = lambda shape: (
            [object(), object()] if shape is compound else [shape])
        calls = []

        def fake_op(kind, a, b, fuzzy=None, warnings=None):
            calls.append((kind, a, b, fuzzy))
            if b is tool or a is fused_import:
                return huge
            return fused_import

        ev._boolean_op = fake_op
        ev._shape_is_valid = lambda shape: True
        ev._imported_shape_solid_count = lambda shape: 1

        def vol(shape):
            if shape is compound:
                return 20.0
            if shape is fused_import:
                return 15.0
            if shape is tool:
                return 5.0
            return 18.0

        ev._solid_volume = vol
        node = FeatureNode(name='Join', kind='union', params={})
        result = ev._boolean_imported_operands(
            node, ('Housing', 'Pin'), (compound, tool))
        assert result is huge
        assert not any(a is compound and b is tool for _, a, b, _ in calls)
        assert any(b is tool and a is fused_import for _, a, b, _ in calls)

        skipped = FeatureEvaluator(_part())
        skipped._imported_operand_solids = lambda shape: [shape]
        skipped._boolean_op = (
            lambda kind, a, b, fuzzy=None, warnings=None: huge)
        skipped._shape_is_valid = lambda shape: True
        skipped._imported_shape_solid_count = lambda shape: 1
        skipped._solid_volume = lambda shape: (
            20.0 if shape is compound else (5.0 if shape is tool else 18.0))
        with pytest.raises(BooleanBuildError) as caught:
            skipped._boolean_imported_operands(
                node, ('Housing', 'Pin'), (compound, tool))
        assert caught.value.reason == 'invalid_result'
        assert 'smaller than its largest operand' in str(
            caught.value.first_error)

    def test_self_fuse_fuzzy_retry_is_kept(self):
        """QA2 N6: first Fuse fails; SetFuzzyValue(1e-6) success is kept."""
        from kenforma.export.step import (
            FeatureEvaluator, _BOOLEAN_FUZZY_TOLERANCE_MM,
        )

        left, right, fused = object(), object(), object()
        calls = []

        def fake_op(kind, a, b, fuzzy=None, warnings=None):
            calls.append(fuzzy)
            if fuzzy is None:
                raise RuntimeError('exact fail')
            return fused

        ev = FeatureEvaluator(_part())
        ev._imported_operand_solids = lambda shape: [left, right]
        ev._boolean_op = fake_op
        ev._shape_is_valid = lambda shape: True
        ev._imported_operand_has_free_face = lambda shape: False
        assert ev._self_fuse_imported_operand(object()) is fused
        assert calls == [None, _BOOLEAN_FUZZY_TOLERANCE_MM]

    def test_free_face_is_invalid_result_for_one_or_two_solids(self):
        """#3462 S3: 1-solid and 2-solid + free face both refuse by name."""
        from kenforma.export.step import BooleanBuildError, FeatureEvaluator

        for n_solids in (1, 2):
            ev = FeatureEvaluator(_part())
            ev._imported_operand_has_free_face = lambda shape: True
            ev._imported_operand_solids = (
                lambda shape, n=n_solids: [object()] * n)
            node = FeatureNode(name='Join', kind='union', params={})
            with pytest.raises(BooleanBuildError) as caught:
                ev._boolean_imported_operands(
                    node, ('Housing', 'Pin'), (object(), object()))
            err = caught.value
            assert err.reason == 'invalid_result'
            assert err.op == 'union'
            assert 'free face' in str(err.first_error)

    def test_free_child_detector_fails_closed_on_explore_error(self):
        """KR-A S2: an explore exception is a refuse, not a pass."""
        from kenforma.export.step import FeatureEvaluator

        ev = FeatureEvaluator(_part())

        def boom(shape):
            raise RuntimeError('explore failed')

        ev._imported_operand_free_children = boom

        class _Shape:
            def IsNull(self):
                return False

        assert ev._imported_operand_has_free_face(_Shape()) is True

    def test_intersection_docstring_has_no_run_of_spaces(self):
        """QA2 N7: 'An imported', not 'An         imported'."""
        assert 'An         imported' not in (Part.intersection.__doc__ or '')
        assert 'An imported' in (Part.intersection.__doc__ or '')


class TestImportedOperandFaceStatus:

    def test_an_imported_base_is_unreadable_so_nothing_is_removed(self):
        part = _part('imported_base')
        imported = _dummy_import(part)
        pin = _native_cylinder(part)
        part.difference(imported, pin, name='Cut')
        assert _removed(part) == set()
        assert 'Pin.top' in _active(part)
        assert 'Pin.bottom' in _active(part)
        assert 'Pin.lateral' in _active(part)

    def test_an_imported_tool_is_unreadable_so_nothing_is_removed(self):
        part = _part('imported_tool')
        box = _native_box(part)
        imported = _dummy_import(part, name='Cutter')
        part.difference(box, imported, name='Cut')
        assert _removed(part) == set()
        assert {'Box.top', 'Box.bottom'} <= _active(part)


# ── Against the solid OpenCASCADE actually builds ────────────────────────────


@pytest.mark.occ
class TestImportedOperandCutBuilds:
    """Volume, names, and STEP of the Cut — not the pre-boolean import."""

    def setup_method(self):
        pytest.importorskip(
            'OCC.Core',
            reason='pythonocc-core required for imported-operand Cut')

    def _import_box(self, tmp_path, name='Housing'):
        from kenforma.export.step import export_step

        fixture = tmp_path / 'box.step'
        written = export_step(_box_part(), fixture)
        assert written.success, written.errors
        part = _part()
        imported = part.import_step(fixture, name=name)
        return part, fixture, imported

    def _import_cyl(self, tmp_path, name='Housing'):
        from kenforma.export.step import export_step

        fixture = tmp_path / 'cyl.step'
        written = export_step(_cyl_part(), fixture)
        assert written.success, written.errors
        part = _part()
        imported = part.import_step(fixture, name=name)
        return part, fixture, imported

    def _evaluate(self, part):
        from kenforma.export.step import FeatureEvaluator

        compound, solids = FeatureEvaluator(part).evaluate()
        assert solids, 'evaluate returned no solid'
        return compound, solids[0]

    def _assert_cut_solid(self, solid, *, pre_boolean_mm3, extra_mm3):
        volume = _volume(solid)
        faces = _n_faces(solid)
        assert volume == pytest.approx(_CUT_MM3, rel=_VOLUME_REL)
        assert volume != pytest.approx(pre_boolean_mm3, rel=1e-4)
        assert volume != pytest.approx(pre_boolean_mm3 + extra_mm3, rel=1e-4)
        assert faces >= 7
        assert faces != 6
        return volume, faces

    def test_imported_base_minus_native_cylinder(
            self, tmp_path):
        from kenforma.export.step import export_step
        from kenforma.geometry.step_import import (
            identity_import_assignments,
            named_import_face_pairs,
            read_step_compound,
            same_surface_identity,
        )

        part, fixture, imported = self._import_box(tmp_path)
        before, import_solid = self._evaluate(part)
        vol_before = _volume(import_solid)
        assert vol_before == pytest.approx(_BOX_MM3, rel=_VOLUME_REL)
        assert _n_faces(import_solid) == 6

        original, _n = read_step_compound(fixture)
        original_pairs = dict(named_import_face_pairs(original, 'Housing'))
        s1_before = [
            face.identifier for face in part.named_faces()
            if face.identifier.startswith('Housing.')
        ]
        assert s1_before
        assert all(name in original_pairs for name in s1_before)
        assert _removed(part) == set()

        pin = _native_cylinder(part)
        part.difference(imported, pin, name='Cut')

        # Coplanar through-cut: native Difference leaves the tool
        # caps ACTIVE (tests/test_propagation_difference.py
        # TestFlushAndCoplanarCaps). An imported base is unreadable
        # as a prism, so the same names stay ACTIVE — no extra
        # REMOVED, no invented ghosts.
        assert _removed(part) == set()
        assert {'Pin.top', 'Pin.bottom', 'Pin.lateral'} <= _active(part)
        s1_after = [
            face.identifier for face in part.named_faces()
            if face.identifier.startswith('Housing.')
        ]
        assert s1_after == s1_before
        for identifier in s1_before:
            assert part.named_face(identifier).status is FaceStatus.ACTIVE

        compound, cut_solid = self._evaluate(part)
        vol_cut, faces_cut = self._assert_cut_solid(
            cut_solid, pre_boolean_mm3=vol_before, extra_mm3=_CYL_MM3)

        assignments = identity_import_assignments(part, compound)
        side_names = [
            name for name, source in original_pairs.items()
            if '.plane_' in name
        ]
        bound_sides = 0
        for identifier in side_names:
            named = part.named_face(identifier)
            bound = assignments.get(named)
            if bound is None:
                continue
            assert same_surface_identity(bound[0], original_pairs[identifier])
            bound_sides += 1
        # Four side planes are untouched. Top and bottom keep the
        # same plane equation (a hole is a remnant, not a rename).
        assert bound_sides >= 4, s1_after

        out = tmp_path / 'cut.step'
        result = export_step(part, out)
        assert result.success, result.errors
        assert out.exists() and out.stat().st_size > 0
        assert out.read_bytes() != fixture.read_bytes()

        reread, _n_roots = read_step_compound(out)
        vol_reread = _volume(reread)
        assert vol_reread == pytest.approx(vol_cut, rel=_VOLUME_REL)
        assert vol_reread == pytest.approx(_CUT_MM3, rel=_VOLUME_REL)
        assert vol_reread != pytest.approx(_BOX_MM3, rel=1e-4)
        assert _n_faces(reread) == faces_cut

    def test_native_box_minus_imported_cylinder(self, tmp_path):
        from kenforma.export.step import export_step
        from kenforma.geometry.step_import import read_step_compound

        part, fixture, imported = self._import_cyl(tmp_path)
        box = _native_box(part)
        part.difference(box, imported, name='Cut')

        assert _removed(part) == set()
        s1 = [
            face.identifier for face in part.named_faces()
            if face.identifier.startswith('Housing.')
        ]
        assert s1
        for identifier in s1:
            assert part.named_face(identifier).status is FaceStatus.ACTIVE
        assert {'Box.top', 'Box.bottom'} <= _active(part)

        compound, cut_solid = self._evaluate(part)
        vol_cut, faces_cut = self._assert_cut_solid(
            cut_solid, pre_boolean_mm3=_BOX_MM3, extra_mm3=_CYL_MM3)

        # Round 2 N2 (Kernel 5884090088): the real bind path for
        # imported names is identity_import_assignments, used by
        # NamedFace.occ_faces() and the view binder. Round 1 asserted
        # through the drawing matcher, which never lets two names
        # claim one face, so it could not fail.
        from kenforma.drawing.view._hidden_line import _index_faces
        from kenforma.geometry.step_import import same_occ_face

        box_caps = []
        for name in ('Box.top', 'Box.bottom'):
            box_caps.extend(part.named_face(name).occ_faces())
        assert box_caps, 'Box caps must bind so the N2 check is real'

        plane_names = [
            identifier for identifier in s1 if '.plane_' in identifier
        ]
        assert plane_names
        for identifier in plane_names:
            resolved = part.named_face(identifier).occ_faces()
            # After the Cut the imported caps are gone. Honest bind
            # is their own remnants or nothing — never Box.top /
            # Box.bottom (same infinite plane, larger extent).
            for face in resolved:
                assert all(
                    not same_occ_face(face, box_face)
                    for box_face in box_caps
                ), (identifier, 'occ_faces() bound a Box cap')

        _invert, view_assigned = _index_faces(part, compound)
        for identifier in plane_names:
            named = part.named_face(identifier)
            for face in view_assigned.get(named, ()):
                assert all(
                    not same_occ_face(face, box_face)
                    for box_face in box_caps
                ), (identifier, 'view binder bound a Box cap')

        out = tmp_path / 'cut_reverse.step'
        result = export_step(part, out)
        assert result.success, result.errors
        assert out.read_bytes() != fixture.read_bytes()
        reread, _n = read_step_compound(out)
        assert _volume(reread) == pytest.approx(vol_cut, rel=_VOLUME_REL)
        assert _volume(reread) != pytest.approx(_CYL_MM3, rel=1e-4)
        assert _n_faces(reread) == faces_cut

    def test_thin_wall_pocket_top_still_binds_after_a_cut(self, tmp_path):
        """Kernel 5884239187: a thin ring keeps its imported name.

        Imported 60 x 40 x 10 box with a 56 x 36 x 5 pocket. The top
        is a 2 mm ring that no 7 x 7 interior grid point lands on. A
        native pin through the wall edits the ring, so the bind goes
        through the plane fallback and ``_imported_plane_extent_allows``.
        A face with no interior sample must keep the match, as it does
        on main.
        """
        from OCC.Core.BRepAlgoAPI import BRepAlgoAPI_Cut
        from OCC.Core.BRepGProp import brepgprop
        from OCC.Core.BRepPrimAPI import BRepPrimAPI_MakeBox
        from OCC.Core.GProp import GProp_GProps
        from OCC.Core.IFSelect import IFSelect_RetDone
        from OCC.Core.STEPControl import STEPControl_AsIs, STEPControl_Writer
        from OCC.Core.gp import gp_Pnt

        from kenforma.drawing.binding.occ_attrs import occ_face_attrs
        from kenforma.geometry.step_import import (
            named_import_face_pairs,
            read_step_compound,
            surface_kind_name,
        )

        outer = BRepPrimAPI_MakeBox(60.0, 40.0, 10.0).Shape()
        pocket = BRepPrimAPI_MakeBox(
            gp_Pnt(2.0, 2.0, 5.0), gp_Pnt(58.0, 38.0, 10.0)).Shape()
        cut = BRepAlgoAPI_Cut(outer, pocket)
        cut.Build()
        assert cut.IsDone()
        fixture = tmp_path / 'pocket.step'
        writer = STEPControl_Writer()
        assert int(writer.Transfer(cut.Shape(), STEPControl_AsIs)) == int(
            IFSelect_RetDone)
        assert int(writer.Write(str(fixture))) == int(IFSelect_RetDone)

        def _is_top_ring(face):
            if surface_kind_name(face) != 'plane':
                return False
            bbox = occ_face_attrs(face).get('bbox')
            return (bbox is not None
                    and abs(bbox[2] - 10.0) < 1e-3
                    and abs(bbox[5] - 10.0) < 1e-3)

        original, _n = read_step_compound(fixture)
        tops = [
            name for name, face in named_import_face_pairs(original, 'Housing')
            if _is_top_ring(face)
        ]
        assert len(tops) == 1, tops
        top_name = tops[0]

        part = _part('thin_wall')
        imported = part.import_step(fixture, name='Housing')

        @part.sketch(part.XY_plane, name='Pin_sk')
        def pin_sk(sk):
            sk.circle(sk.point(1 * mm, 20 * mm), 0.5 * mm)
            return sk

        pin = part.extrude(pin_sk, depth=10.0 * mm, name='Pin')
        part.difference(imported, pin, name='Cut')

        _compound, solid = self._evaluate(part)
        ring_mm2 = 60.0 * 40.0 - 56.0 * 36.0
        hole_mm2 = math.pi * 0.5 ** 2
        expected_mm3 = (60.0 * 40.0 * 10.0 - 56.0 * 36.0 * 5.0
                        - hole_mm2 * 10.0)
        assert _volume(solid) == pytest.approx(expected_mm3, rel=_VOLUME_REL)

        bound = part.named_face(top_name).occ_faces()
        assert bound, (top_name, 'thin ring lost its imported name')
        for face in bound:
            assert _is_top_ring(face), top_name
        props = GProp_GProps()
        brepgprop.SurfaceProperties(bound[0], props)
        # The edited ring, not the pre-Cut import face.
        assert props.Mass() == pytest.approx(
            ring_mm2 - hole_mm2, rel=_VOLUME_REL)

    def _assert_boolean_build_error(
            self, tmp_path, part, *, op, operands, reason):
        from kenforma.export.step import (
            BooleanBuildError, FeatureBuildError, FeatureEvaluator,
            _boolean_build_error_message, export_step,
        )

        with pytest.raises(BooleanBuildError) as caught:
            FeatureEvaluator(part).evaluate()
        err = caught.value
        assert type(err) is BooleanBuildError
        assert isinstance(err, FeatureBuildError)
        assert err.op == op
        assert err.operands == operands
        assert err.reason == reason
        assert err.first_error is not None
        assert err.retry_error is not None
        assert err.__cause__ is err.retry_error
        assert str(err) == _boolean_build_error_message(
            'Cut', op, operands, reason)
        out = tmp_path / 'refused.step'
        result = export_step(part, out)
        assert result.success is False
        assert not out.exists()
        return err

    def test_tangent_imported_cylinder_raises_boolean_build_error(
            self, tmp_path):
        """Imported r=5 cylinder inside an r=10 tool, internally
        tangent (axes parallel, offset by the radius difference).
        Difference is empty; reason is tangent, not empty."""
        from kenforma.export.step import export_step

        src = _part('cyl_src')

        @src.sketch(src.XY_plane, name='sk')
        def sk_(sk):
            sk.circle(sk.point(10 * mm, 5 * mm), 5.0 * mm)
            return sk

        src.extrude(sk_, depth=5.0 * mm, name='Pin')
        fixture = tmp_path / 'small_cyl.step'
        assert export_step(src, fixture).success

        part = _part()
        imported = part.import_step(fixture, name='Housing')

        @part.sketch(part.XY_plane, name='Cutter_sk')
        def cutter(sk):
            sk.circle(sk.point(10 * mm, 10 * mm), 10.0 * mm)
            return sk

        tool = part.extrude(cutter, depth=5.0 * mm, name='Cutter')
        part.difference(imported, tool, name='Cut')
        self._assert_boolean_build_error(
            tmp_path, part,
            op='difference',
            operands=('Housing', 'Cutter'),
            reason='tangent',
        )

    def test_coplanar_imported_box_raises_boolean_build_error(
            self, tmp_path):
        """Imported box minus an identical native box. Empty, coplanar."""
        part, _fixture, imported = self._import_box(tmp_path)
        twin = _native_box(part, name='Twin')
        part.difference(imported, twin, name='Cut')
        self._assert_boolean_build_error(
            tmp_path, part,
            op='difference',
            operands=('Housing', 'Twin'),
            reason='coplanar',
        )

    def test_invalid_import_plus_coplanar_tool_is_invalid_result(
            self, tmp_path):
        """A BRepCheck-invalid imported box plus a touching twin is
        ``invalid_result``, not ``coplanar``."""
        from kenforma.export.step import FeatureEvaluator

        part, _fixture, imported = self._import_box(tmp_path)
        twin = _native_box(part, name='Twin')
        part.difference(imported, twin, name='Cut')
        bad = _invalid_box_solid()
        ev = FeatureEvaluator(part)
        original = ev._imported_operand_shape

        def wrap(node, feat_name, seed_node):
            index, _shape = original(node, feat_name, seed_node)
            return index, bad

        ev._imported_operand_shape = wrap
        from kenforma.export.step import BooleanBuildError

        with pytest.raises(BooleanBuildError) as caught:
            ev.evaluate()
        assert caught.value.reason == 'invalid_result'
        assert caught.value.op == 'difference'
        assert caught.value.operands == ('Housing', 'Twin')

    def test_boolean_build_error_leaves_a_preexisting_step_file(
            self, tmp_path):
        from kenforma.export.step import export_step

        part, _fixture, imported = self._import_box(tmp_path)
        twin = _native_box(part, name='Twin')
        part.difference(imported, twin, name='Cut')
        out = tmp_path / 'out.step'
        marker = b'ISO-10303-21;PREEXISTING'
        out.write_bytes(marker)
        stamp = out.stat().st_mtime_ns
        result = export_step(part, out)
        assert result.success is False
        assert out.read_bytes() == marker
        assert out.stat().st_mtime_ns == stamp

    def test_cut_name_and_operands_survive_a_cache_hit(self, tmp_path):
        from kenforma.export.step import FeatureEvaluator
        from kenforma.geometry.brep_cache import (
            builds, clear, install, uninstall,
        )

        part, _fixture, imported = self._import_box(tmp_path)
        pin = _native_cylinder(part)
        cut = part.difference(imported, pin, name='Cut')
        clone = part.independent_copy()
        clear()
        install()
        try:
            FeatureEvaluator(clone).evaluate()
            after_first = builds()
            assert after_first >= 1
            FeatureEvaluator(clone).evaluate()
            assert builds() == after_first
            assert clone.get_feature('Cut').name == cut.name
            assert clone.get_feature('Cut').params == {
                'base': 'Housing', 'tool': 'Pin',
            }
            assert clone.get_feature('Housing').name == 'Housing'
            assert clone.get_feature('Pin').name == 'Pin'
        finally:
            uninstall()
            clear()

    def test_contained_imported_box_without_face_contact_is_empty_result(
            self, tmp_path):
        """A larger tool that swallows the import with a gap on every
        face stays ``empty_result``. Sharing XY at authoring time is
        not ``coplanar`` — the face regions do not touch."""
        part, _fixture, imported = self._import_box(tmp_path)
        start = part.offset_plane(
            part.XY_plane, offset=(-5.0) * mm, name='envelope_plane')

        @part.sketch(start, name='Envelope_sk')
        def envelope(sk):
            sk.polyline([
                ((-5) * mm, (-5) * mm), (25 * mm, (-5) * mm),
                (25 * mm, 15 * mm), ((-5) * mm, 15 * mm),
            ])
            return sk

        tool = part.extrude(envelope, depth=15.0 * mm, name='Envelope')
        part.difference(imported, tool, name='Cut')
        self._assert_boolean_build_error(
            tmp_path, part,
            op='difference',
            operands=('Housing', 'Envelope'),
            reason='empty_result',
        )

    def test_two_tool_imported_difference_analytic_volume(self):
        """Box minus two disjoint imported boxes through the multi-tool Cut."""
        from OCC.Core.BRepPrimAPI import BRepPrimAPI_MakeBox
        from OCC.Core.gp import gp_Pnt
        from kenforma.export.step import FeatureEvaluator

        base = BRepPrimAPI_MakeBox(20.0, 10.0, 10.0).Shape()
        tool_a = BRepPrimAPI_MakeBox(
            gp_Pnt(1.0, 1.0, 1.0), 4.0, 4.0, 4.0).Shape()
        tool_b = BRepPrimAPI_MakeBox(
            gp_Pnt(10.0, 1.0, 1.0), 4.0, 4.0, 4.0).Shape()
        ev = FeatureEvaluator(_part())
        result, failure, cause, _warns = ev._try_imported_boolean(
            'difference', [base, tool_a, tool_b])
        assert failure is None, cause
        assert result is not None
        expected = 20.0 * 10.0 * 10.0 - 2.0 * (4.0 ** 3)
        assert _volume(result) == pytest.approx(expected, rel=_VOLUME_REL)

    def test_two_tool_imported_difference_overlapping_tools_analytic_volume(self):
        """Overlapping 6×4×4 tools: Cut is base − union, not the sum."""
        from OCC.Core.BRepPrimAPI import BRepPrimAPI_MakeBox
        from OCC.Core.gp import gp_Pnt
        from kenforma.export.step import FeatureEvaluator

        base = BRepPrimAPI_MakeBox(20.0, 10.0, 10.0).Shape()
        tool_a = BRepPrimAPI_MakeBox(
            gp_Pnt(1.0, 1.0, 1.0), 6.0, 4.0, 4.0).Shape()
        tool_b = BRepPrimAPI_MakeBox(
            gp_Pnt(4.0, 1.0, 1.0), 6.0, 4.0, 4.0).Shape()
        ev = FeatureEvaluator(_part())
        result, failure, cause, _warns = ev._try_imported_boolean(
            'difference', [base, tool_a, tool_b])
        assert failure is None, cause
        assert result is not None
        # Union 144, sum 192. Per-tool 2000 − 96 = 1904 would refuse 1856.
        expected = 20.0 * 10.0 * 10.0 - 144.0
        assert _volume(result) == pytest.approx(expected, rel=_VOLUME_REL)

    def test_two_tool_imported_difference_tool_partly_outside_base_analytic_volume(self):
        """One 6×4×4 tool crosses x=20; only the 3×4×4 inside is removed."""
        from OCC.Core.BRepPrimAPI import BRepPrimAPI_MakeBox
        from OCC.Core.gp import gp_Pnt
        from kenforma.export.step import FeatureEvaluator

        base = BRepPrimAPI_MakeBox(20.0, 10.0, 10.0).Shape()
        tool_a = BRepPrimAPI_MakeBox(
            gp_Pnt(1.0, 1.0, 1.0), 4.0, 4.0, 4.0).Shape()
        tool_b = BRepPrimAPI_MakeBox(
            gp_Pnt(17.0, 1.0, 1.0), 6.0, 4.0, 4.0).Shape()
        ev = FeatureEvaluator(_part())
        result, failure, cause, _warns = ev._try_imported_boolean(
            'difference', [base, tool_a, tool_b])
        assert failure is None, cause
        assert result is not None
        inside_a = 4.0 ** 3
        inside_b = 3.0 * 4.0 * 4.0
        expected = 20.0 * 10.0 * 10.0 - inside_a - inside_b
        assert _volume(result) == pytest.approx(expected, rel=_VOLUME_REL)

    def test_classifier_reads_every_operand_not_only_first_two(self):
        """Kernel N1: a third invalid operand is not ignored."""
        from OCC.Core.BRepPrimAPI import BRepPrimAPI_MakeBox
        from OCC.Core.gp import gp_Pnt
        from kenforma.export.step import _classify_imported_boolean_reason

        box_a = BRepPrimAPI_MakeBox(
            gp_Pnt(0.0, 0.0, 0.0), 10.0, 10.0, 10.0).Shape()
        box_b = BRepPrimAPI_MakeBox(
            gp_Pnt(20.0, 0.0, 0.0), 10.0, 10.0, 10.0).Shape()
        invalid = _invalid_box_solid()
        assert _classify_imported_boolean_reason(
            (box_a, box_b), 'empty_result') == 'empty_result'
        assert _classify_imported_boolean_reason(
            (box_a, box_b, invalid), 'empty_result') == 'invalid_result'

    def test_boolean_op_accepts_non_list_tool_iterable(self):
        """QA2 N2: a generator of tools is cut, not treated as one shape."""
        from OCC.Core.BRepPrimAPI import BRepPrimAPI_MakeBox
        from OCC.Core.gp import gp_Pnt
        from kenforma.export.step import FeatureEvaluator

        base = BRepPrimAPI_MakeBox(20.0, 10.0, 10.0).Shape()
        tool_a = BRepPrimAPI_MakeBox(
            gp_Pnt(1.0, 1.0, 1.0), 4.0, 4.0, 4.0).Shape()
        tool_b = BRepPrimAPI_MakeBox(
            gp_Pnt(10.0, 1.0, 1.0), 4.0, 4.0, 4.0).Shape()
        result = FeatureEvaluator._boolean_op(
            'difference', base, (tool for tool in (tool_a, tool_b)))
        expected = 20.0 * 10.0 * 10.0 - 2.0 * (4.0 ** 3)
        assert _volume(result) == pytest.approx(expected, rel=_VOLUME_REL)

    def test_boolean_op_accepts_one_element_tool_slice(self):
        """QA2 N2: ``shapes[1:]`` of length 1 is one tool, not a wrapper."""
        from OCC.Core.BRepPrimAPI import BRepPrimAPI_MakeBox
        from OCC.Core.gp import gp_Pnt
        from kenforma.export.step import FeatureEvaluator

        base = BRepPrimAPI_MakeBox(20.0, 10.0, 10.0).Shape()
        tool = BRepPrimAPI_MakeBox(
            gp_Pnt(1.0, 1.0, 1.0), 4.0, 4.0, 4.0).Shape()
        shapes = [base, tool]
        result = FeatureEvaluator._boolean_op(
            'difference', shapes[0], shapes[1:])
        expected = 20.0 * 10.0 * 10.0 - (4.0 ** 3)
        assert _volume(result) == pytest.approx(expected, rel=_VOLUME_REL)

    def test_public_n_tool_imported_difference_overlapping_analytic_volume(
            self, tmp_path):
        """Public ``difference(base, t1, t2)``: overlapping tools, analytic."""
        from kenforma.export.step import FeatureEvaluator

        part, _fixture, imported = self._import_box(tmp_path)
        tool_a = _offset_box(
            part, name='ToolA', origin=(1.0, 1.0), size=(6.0, 4.0),
            depth=4.0)
        tool_b = _offset_box(
            part, name='ToolB', origin=(4.0, 1.0), size=(6.0, 4.0),
            depth=4.0)
        part.difference(imported, tool_a, tool_b, name='Cut')
        _compound, solid = self._evaluate(part)
        # Each tool is 96 mm³; XY overlap is 3×4×4 = 48. Union 144.
        expected = _BOX_MM3 - 144.0
        assert _volume(solid) == pytest.approx(expected, rel=_VOLUME_REL)

    def test_public_n_tool_imported_difference_tool_partly_outside_analytic_volume(
            self, tmp_path):
        """Public N-tool Cut: one tool crosses the base, analytic volume."""
        part, _fixture, imported = self._import_box(tmp_path)
        tool_a = _offset_box(
            part, name='ToolA', origin=(1.0, 1.0), size=(4.0, 4.0),
            depth=4.0)
        tool_b = _offset_box(
            part, name='ToolB', origin=(17.0, 1.0), size=(6.0, 4.0),
            depth=4.0)
        part.difference(imported, tool_a, tool_b, name='Cut')
        _compound, solid = self._evaluate(part)
        inside_a = 4.0 * 4.0 * 4.0
        inside_b = 3.0 * 4.0 * 4.0
        expected = _BOX_MM3 - inside_a - inside_b
        assert _volume(solid) == pytest.approx(expected, rel=_VOLUME_REL)

    def test_disjoint_z0_boxes_classify_empty_result(self):
        """Two XY boxes on z=0, separated along x: empty, not coplanar.

        They share an unbounded plane. Bounded-contact keeps
        ``empty_result``. At a37444da this was ``coplanar``.
        """
        from OCC.Core.BRepPrimAPI import BRepPrimAPI_MakeBox
        from OCC.Core.gp import gp_Pnt
        from kenforma.export.step import _classify_imported_boolean_reason

        box_a = BRepPrimAPI_MakeBox(gp_Pnt(0.0, 0.0, 0.0), 10.0, 10.0, 10.0).Shape()
        box_b = BRepPrimAPI_MakeBox(gp_Pnt(20.0, 0.0, 0.0), 10.0, 10.0, 10.0).Shape()
        assert _classify_imported_boolean_reason(
            (box_a, box_b), 'empty_result') == 'empty_result'

    def test_parallel_cylinders_disjoint_along_axis_classify_empty(self):
        """Infinite surfaces tangent; bounded faces miss along z."""
        from OCC.Core.BRepPrimAPI import BRepPrimAPI_MakeCylinder
        from OCC.Core.gp import gp_Ax2, gp_Dir, gp_Pnt
        from kenforma.export.step import _classify_imported_boolean_reason

        cyl_a = BRepPrimAPI_MakeCylinder(
            gp_Ax2(gp_Pnt(0.0, 0.0, 0.0), gp_Dir(0.0, 0.0, 1.0)),
            5.0, 10.0,
        ).Shape()
        cyl_b = BRepPrimAPI_MakeCylinder(
            gp_Ax2(gp_Pnt(10.0, 0.0, 20.0), gp_Dir(0.0, 0.0, 1.0)),
            5.0, 10.0,
        ).Shape()
        assert _classify_imported_boolean_reason(
            (cyl_a, cyl_b), 'empty_result') == 'empty_result'

    def test_imported_fixture_cut_volume_bounds_are_invalid_result(
            self, tmp_path, monkeypatch):
        """Existing imported-box Cut: a too-large result is invalid_result."""
        from OCC.Core.BRepPrimAPI import BRepPrimAPI_MakeBox
        from kenforma.export.step import BooleanBuildError, FeatureEvaluator

        part, _fixture, imported = self._import_box(tmp_path)
        pin = _native_cylinder(part)
        part.difference(imported, pin, name='Cut')
        huge = BRepPrimAPI_MakeBox(200.0, 200.0, 200.0).Shape()
        monkeypatch.setattr(
            FeatureEvaluator,
            '_boolean_op',
            staticmethod(
                lambda kind, a, b, fuzzy=None, warnings=None: huge),
        )
        with pytest.raises(BooleanBuildError) as caught:
            FeatureEvaluator(part).evaluate()
        assert caught.value.reason == 'invalid_result'
        assert caught.value.op == 'difference'
        assert caught.value.operands == ('Housing', 'Pin')
        assert caught.value.first_error is not None
        assert caught.value.retry_error is not None

    def _import_overhang(self, tmp_path, name='Pin'):
        from kenforma.export.step import export_step

        fixture = tmp_path / 'overhang.step'
        written = export_step(_overhang_cyl_part(), fixture)
        assert written.success, written.errors
        part = _part()
        imported = part.import_step(fixture, name=name)
        return part, fixture, imported

    def _assert_union_overhang(self, solid, *, pre_boolean_mm3, extra_mm3):
        volume = _volume(solid)
        faces = _n_faces(solid)
        edges = _n_edges(solid)
        assert volume == pytest.approx(_UNION_OVERHANG_MM3, rel=_VOLUME_REL)
        assert volume != pytest.approx(pre_boolean_mm3, rel=1e-4)
        assert volume != pytest.approx(pre_boolean_mm3 + extra_mm3, rel=1e-4)
        assert faces == _UNION_OVERHANG_FACES
        assert edges == _UNION_OVERHANG_EDGES
        return volume, faces, edges

    def _assert_intersect_cylinder(self, solid, *, pre_boolean_mm3):
        volume = _volume(solid)
        faces = _n_faces(solid)
        edges = _n_edges(solid)
        assert volume == pytest.approx(_CYL_MM3, rel=_VOLUME_REL)
        assert volume != pytest.approx(pre_boolean_mm3, rel=1e-4)
        assert faces == _INTERSECT_CYL_FACES
        assert edges == _INTERSECT_CYL_EDGES
        return volume, faces, edges

    def test_imported_base_union_native_overhang_pin(self, tmp_path):
        """Imported box ∪ protruding pin: volume grows by the two nubs."""
        from kenforma.export.step import export_step
        from kenforma.geometry.step_import import read_step_compound

        part, fixture, imported = self._import_box(tmp_path)
        pin = _overhang_pin(part, overhang_mm=_OVERHANG_MM)
        part.union(imported, pin, name='Join')

        _compound, solid = self._evaluate(part)
        vol, faces, edges = self._assert_union_overhang(
            solid, pre_boolean_mm3=_BOX_MM3,
            extra_mm3=_CYL_MM3 + _PIN_EXTRA_MM3)
        out = tmp_path / 'union.step'
        result = export_step(part, out)
        assert result.success, result.errors
        assert out.exists() and out.stat().st_size > 0
        assert out.read_bytes() != fixture.read_bytes()
        reread, _n = read_step_compound(out)
        assert _volume(reread) == pytest.approx(vol, rel=_VOLUME_REL)
        assert _n_faces(reread) == faces
        assert _n_edges(reread) == edges

    def test_native_box_union_imported_overhang_pin(self, tmp_path):
        """Roles reversed: native box ∪ imported overhang pin."""
        from kenforma.export.step import export_step
        from kenforma.geometry.step_import import read_step_compound

        part, fixture, imported = self._import_overhang(tmp_path)
        box = _native_box(part)
        part.union(box, imported, name='Join')

        _compound, solid = self._evaluate(part)
        vol, faces, edges = self._assert_union_overhang(
            solid, pre_boolean_mm3=_BOX_MM3,
            extra_mm3=_CYL_MM3 + _PIN_EXTRA_MM3)
        out = tmp_path / 'union_reverse.step'
        result = export_step(part, out)
        assert result.success, result.errors
        assert out.read_bytes() != fixture.read_bytes()
        reread, _n = read_step_compound(out)
        assert _volume(reread) == pytest.approx(vol, rel=_VOLUME_REL)
        assert _n_faces(reread) == faces
        assert _n_edges(reread) == edges

    def test_imported_base_intersect_native_cylinder(self, tmp_path):
        """Imported box ∩ through cylinder: analytic cylinder volume."""
        from kenforma.export.step import export_step
        from kenforma.geometry.step_import import read_step_compound

        part, fixture, imported = self._import_box(tmp_path)
        pin = _native_cylinder(part)
        part.intersection(imported, pin, name='Meet')

        _compound, solid = self._evaluate(part)
        vol, faces, edges = self._assert_intersect_cylinder(
            solid, pre_boolean_mm3=_BOX_MM3)
        out = tmp_path / 'intersect.step'
        result = export_step(part, out)
        assert result.success, result.errors
        assert out.read_bytes() != fixture.read_bytes()
        reread, _n = read_step_compound(out)
        assert _volume(reread) == pytest.approx(vol, rel=_VOLUME_REL)
        assert _n_faces(reread) == faces
        assert _n_edges(reread) == edges

    def test_native_box_intersect_imported_cylinder(self, tmp_path):
        """Roles reversed: native box ∩ imported cylinder."""
        from kenforma.export.step import export_step
        from kenforma.geometry.step_import import read_step_compound

        part, fixture, imported = self._import_cyl(tmp_path)
        box = _native_box(part)
        part.intersection(box, imported, name='Meet')

        _compound, solid = self._evaluate(part)
        vol, faces, edges = self._assert_intersect_cylinder(
            solid, pre_boolean_mm3=_BOX_MM3)
        out = tmp_path / 'intersect_reverse.step'
        result = export_step(part, out)
        assert result.success, result.errors
        assert out.read_bytes() != fixture.read_bytes()
        reread, _n = read_step_compound(out)
        assert _volume(reread) == pytest.approx(vol, rel=_VOLUME_REL)
        assert _n_faces(reread) == faces
        assert _n_edges(reread) == edges

    def test_both_operands_imported_union_and_intersection(self, tmp_path):
        """Import ∪ import and import ∩ import reuse the Difference fixtures."""
        from kenforma.export.step import export_step
        from kenforma.geometry.step_import import read_step_compound

        box_path = tmp_path / 'box.step'
        pin_path = tmp_path / 'overhang.step'
        cyl_path = tmp_path / 'cyl.step'
        assert export_step(_box_part(), box_path).success
        assert export_step(_overhang_cyl_part(), pin_path).success
        assert export_step(_cyl_part(), cyl_path).success

        joined = _part()
        housing = joined.import_step(box_path, name='Housing')
        pin = joined.import_step(pin_path, name='Pin')
        joined.union(housing, pin, name='Join')
        _compound, solid = self._evaluate(joined)
        vol, faces, edges = self._assert_union_overhang(
            solid, pre_boolean_mm3=_BOX_MM3,
            extra_mm3=_CYL_MM3 + _PIN_EXTRA_MM3)
        out = tmp_path / 'both_union.step'
        result = export_step(joined, out)
        assert result.success, result.errors
        reread, _n = read_step_compound(out)
        assert _volume(reread) == pytest.approx(vol, rel=_VOLUME_REL)
        assert _n_faces(reread) == faces
        assert _n_edges(reread) == edges

        meet = _part()
        housing = meet.import_step(box_path, name='Housing')
        cyl = meet.import_step(cyl_path, name='Pin')
        meet.intersection(housing, cyl, name='Meet')
        _compound, solid = self._evaluate(meet)
        vol, faces, edges = self._assert_intersect_cylinder(
            solid, pre_boolean_mm3=_BOX_MM3)
        out = tmp_path / 'both_intersect.step'
        result = export_step(meet, out)
        assert result.success, result.errors
        reread, _n = read_step_compound(out)
        assert _volume(reread) == pytest.approx(vol, rel=_VOLUME_REL)
        assert _n_faces(reread) == faces
        assert _n_edges(reread) == edges

    def test_disjoint_imported_intersection_is_empty_result(self, tmp_path):
        from kenforma.export.step import BooleanBuildError, FeatureEvaluator

        part, _fixture, imported = self._import_box(tmp_path)
        far = _offset_box(
            part, 'Far', origin=(40.0, 0.0), size=(20.0, 10.0), depth=5.0)
        part.intersection(imported, far, name='Meet')
        with pytest.raises(BooleanBuildError) as caught:
            FeatureEvaluator(part).evaluate()
        assert caught.value.reason == 'empty_result'
        assert caught.value.op == 'intersection'
        assert caught.value.operands == ('Housing', 'Far')

    def test_imported_union_volume_bounds_are_invalid_result(
            self, tmp_path, monkeypatch):
        from OCC.Core.BRepPrimAPI import BRepPrimAPI_MakeBox
        from kenforma.export.step import BooleanBuildError, FeatureEvaluator

        part, _fixture, imported = self._import_box(tmp_path)
        pin = _overhang_pin(part, overhang_mm=_OVERHANG_MM)
        part.union(imported, pin, name='Join')
        huge = BRepPrimAPI_MakeBox(200.0, 200.0, 200.0).Shape()
        monkeypatch.setattr(
            FeatureEvaluator,
            '_boolean_op',
            staticmethod(
                lambda kind, a, b, fuzzy=None, warnings=None: huge),
        )
        with pytest.raises(BooleanBuildError) as caught:
            FeatureEvaluator(part).evaluate()
        assert caught.value.reason == 'invalid_result'
        assert caught.value.op == 'union'
        assert caught.value.operands == ('Housing', 'Pin')
        assert caught.value.first_error is not None
        assert caught.value.retry_error is not None

    def test_fillet_after_union_says_union_consumed_the_import(
            self, tmp_path):
        from kenforma.export.step import FeatureBuildError, FeatureEvaluator

        part, _fixture, imported = self._import_box(tmp_path)
        pin = _overhang_pin(part, overhang_mm=_OVERHANG_MM)
        part.union(imported, pin, name='Join')
        host = part.named_face('Housing.plane_5')
        part.fillet(host, radius=1.0 * mm, name='Round')
        with pytest.raises(FeatureBuildError) as caught:
            FeatureEvaluator(part).evaluate()
        message = str(caught.value)
        assert "union 'Join' consumed the import" in message
        assert 'no solid exists' not in message.lower()

    def test_disjoint_imported_union_is_the_sum(self, tmp_path):
        """Disjoint Fuse is the sum, not a refuse."""
        from kenforma.export.step import export_step
        from kenforma.geometry.step_import import read_step_compound

        part, _fixture, imported = self._import_box(tmp_path)
        far = _offset_box(
            part, 'Far', origin=(40.0, 0.0), size=(20.0, 10.0), depth=5.0)
        part.union(imported, far, name='Join')
        _compound, solid = self._evaluate(part)
        volume = _volume(solid)
        assert volume == pytest.approx(2.0 * _BOX_MM3, rel=_VOLUME_REL)
        assert _n_solids(solid) == 2
        out = tmp_path / 'disjoint_union.step'
        result = export_step(part, out)
        assert result.success, result.errors
        reread, _n = read_step_compound(out)
        assert _volume(reread) == pytest.approx(volume, rel=_VOLUME_REL)

    def test_imported_shell_intersection_operand_refuses_and_writes_no_step(
            self, tmp_path):
        from kenforma.export.step import (
            FeatureBuildError, FeatureEvaluator, export_step,
        )

        path = tmp_path / 'open_shell.step'
        _write_shell_step(path, closed=False)
        part = _part()
        imported = part.import_step(path, name='Housing')
        pin = _native_cylinder(part)
        part.intersection(imported, pin, name='Meet')
        with pytest.raises(FeatureBuildError) as caught:
            FeatureEvaluator(part).evaluate()
        message = str(caught.value)
        assert "'Meet'" in message
        assert "operand 'Housing' is an imported shell, not a solid" in message
        out = tmp_path / 'refused_intersection.step'
        result = export_step(part, out)
        assert result.success is False
        assert not out.exists()

    def test_imported_box_union_native_on_offset_plane(self, tmp_path):
        """Moved native operand: sketch plane offset +2 mm, depth 5 mm."""
        from kenforma.export.step import export_step
        from kenforma.geometry.step_import import read_step_compound

        part, fixture, imported = self._import_box(tmp_path)
        start = part.offset_plane(
            part.XY_plane, offset=2.0 * mm, name='raised_plane')

        @part.sketch(start, name='raised_sk')
        def raised_sk(sk):
            sk.polyline([
                (0 * mm, 0 * mm), (20 * mm, 0 * mm),
                (20 * mm, 10 * mm), (0 * mm, 10 * mm),
            ])
            return sk

        raised = part.extrude(raised_sk, depth=5.0 * mm, name='Raised')
        part.union(imported, raised, name='Join')
        _compound, solid = self._evaluate(part)
        # Import occupies z=0..5; the offset extrude occupies z=2..7.
        volume = _volume(solid)
        assert volume == pytest.approx(1400.0, rel=_VOLUME_REL)
        assert _n_solids(solid) == 1
        out = tmp_path / 'offset_union.step'
        result = export_step(part, out)
        assert result.success, result.errors
        reread, _n = read_step_compound(out)
        assert _volume(reread) == pytest.approx(volume, rel=_VOLUME_REL)
        assert raised is not None
        assert fixture.exists()

    def test_imported_shell_union_operand_refuses_and_writes_no_step(
            self, tmp_path):
        from kenforma.export.step import (
            FeatureBuildError, FeatureEvaluator, export_step,
        )

        path = tmp_path / 'open_shell.step'
        _write_shell_step(path, closed=False)
        part = _part()
        imported = part.import_step(path, name='Housing')
        pin = _native_cylinder(part)
        part.union(imported, pin, name='Join')
        with pytest.raises(FeatureBuildError) as caught:
            FeatureEvaluator(part).evaluate()
        message = str(caught.value)
        assert "'Join'" in message
        assert "operand 'Housing' is an imported shell, not a solid" in message
        out = tmp_path / 'refused_union.step'
        result = export_step(part, out)
        assert result.success is False
        assert not out.exists()

    def test_overhanging_pin_caps_stay_active_and_do_not_bind(
            self, tmp_path):
        from kenforma.export.step import FeatureEvaluator

        part, _fixture, imported = self._import_box(tmp_path)
        pin = _overhang_pin(part)
        part.difference(imported, pin, name='Cut')

        # Documented Difference contract for unreadable operands (Lead 2, 2026-09-29). A stricter OCC-decided status rule for imported operands is follow-up #2847 (Kernel review 5883867112).
        assert 'Pin.top' in _active(part)
        assert 'Pin.bottom' in _active(part)
        assert _removed(part) == set()
        assert part.named_face('Pin.top').occ_face() is None
        assert part.named_face('Pin.bottom').occ_face() is None

        compound, _solids = FeatureEvaluator(part).evaluate()
        bound = _bind_named(part, compound)
        assert 'Pin.top' not in bound
        assert 'Pin.bottom' not in bound

    def test_both_operands_imported_cuts_the_analytic_volume(
            self, tmp_path):
        """Both operands imported take the same Cut path as a mixed pair."""
        from kenforma.export.step import export_step
        from kenforma.geometry.step_import import read_step_compound

        box_path = tmp_path / 'box.step'
        cyl_path = tmp_path / 'cyl.step'
        assert export_step(_box_part(), box_path).success
        assert export_step(_cyl_part(), cyl_path).success
        part = _part()
        housing = part.import_step(box_path, name='Housing')
        pin = part.import_step(cyl_path, name='Pin')
        part.difference(housing, pin, name='Cut')

        _compound, cut_solid = self._evaluate(part)
        vol_cut, faces_cut = self._assert_cut_solid(
            cut_solid, pre_boolean_mm3=_BOX_MM3, extra_mm3=_CYL_MM3)
        out = tmp_path / 'both.step'
        result = export_step(part, out)
        assert result.success, result.errors
        reread, _n = read_step_compound(out)
        assert _volume(reread) == pytest.approx(vol_cut, rel=_VOLUME_REL)
        assert _n_faces(reread) == faces_cut

    @pytest.mark.parametrize('closed', [True, False], ids=['closed', 'open'])
    def test_imported_shell_operand_refuses_and_writes_no_step(
            self, tmp_path, closed):
        from kenforma.export.step import (
            FeatureBuildError, FeatureEvaluator, export_step,
        )

        path = tmp_path / ('closed_shell.step' if closed else 'open_shell.step')
        _write_shell_step(path, closed=closed)
        part = _part()
        imported = part.import_step(path, name='Housing')
        pin = _native_cylinder(part)
        part.difference(imported, pin, name='Cut')
        with pytest.raises(FeatureBuildError) as caught:
            FeatureEvaluator(part).evaluate()
        message = str(caught.value)
        assert "'Cut'" in message
        assert "operand 'Housing' is an imported shell, not a solid" in message
        out = tmp_path / 'refused.step'
        result = export_step(part, out)
        assert result.success is False
        assert not out.exists()

    def test_fillet_after_cut_says_difference_consumed_the_import(
            self, tmp_path):
        from kenforma.export.step import FeatureBuildError, FeatureEvaluator

        part, _fixture, imported = self._import_box(tmp_path)
        pin = _native_cylinder(part)
        part.difference(imported, pin, name='Cut')
        host = part.named_face('Housing.plane_5')
        part.fillet(host, radius=1.0 * mm, name='Round')
        with pytest.raises(FeatureBuildError) as caught:
            FeatureEvaluator(part).evaluate()
        message = str(caught.value)
        assert "difference 'Cut' consumed the import" in message
        assert 'no solid exists' not in message.lower()
        assert 'has none yet' not in message.lower()

    def test_chamfer_after_cut_says_difference_consumed_the_import(
            self, tmp_path):
        from kenforma.export.step import FeatureBuildError, FeatureEvaluator

        part, _fixture, imported = self._import_box(tmp_path)
        pin = _native_cylinder(part)
        part.difference(imported, pin, name='Cut')
        host = part.named_face('Housing.plane_5')
        part.chamfer(host, distance=0.5 * mm, name='Break')
        with pytest.raises(FeatureBuildError) as caught:
            FeatureEvaluator(part).evaluate()
        message = str(caught.value)
        assert "difference 'Cut' consumed the import" in message
        assert 'no solid exists' not in message.lower()

    def test_draft_after_cut_says_difference_consumed_the_import(
            self, tmp_path):
        from kenforma.export.step import FeatureBuildError, FeatureEvaluator

        part, _fixture, imported = self._import_box(tmp_path)
        pin = _native_cylinder(part)
        part.difference(imported, pin, name='Cut')
        sides = [part.named_face(f'Housing.plane_{i}') for i in range(4)]
        part.draft(
            sides, 5.0 * degree, direction='+Z',
            neutral=part.named_face('Housing.plane_4'),
            name='Taper',
        )
        with pytest.raises(FeatureBuildError) as caught:
            FeatureEvaluator(part).evaluate()
        message = str(caught.value)
        assert "difference 'Cut' consumed the import" in message
        assert 'no solid exists' not in message.lower()
        assert 'has none yet' not in message.lower()

    def test_consumed_slot_helpers_refuse(self, tmp_path):
        from kenforma.export.step import FeatureBuildError, FeatureEvaluator

        part, _fixture, imported = self._import_box(tmp_path)
        pin = _native_cylinder(part)
        part.difference(imported, pin, name='Cut')

        ev = FeatureEvaluator(part)
        ev.evaluate()
        cut_node = part.get_feature('Cut')
        with pytest.raises(FeatureBuildError) as cut_err:
            ev._cut_imported_bodies(cut_node, None)
        assert "difference 'Cut' consumed the import" in str(cut_err.value)

        with pytest.raises(FeatureBuildError) as shell_err:
            ev._shell_imported_bodies(cut_node, {'thickness_si': 0.001})
        assert "difference 'Cut' consumed the import" in str(shell_err.value)

        host = part.named_face('Housing.plane_5')
        part.chamfer(host, distance=0.5 * mm, name='Break')
        chamfer_node = part.get_feature('Break')
        with pytest.raises(FeatureBuildError) as round_err:
            ev._imported_solid_for_rounding(
                chamfer_node, chamfer_node.params)
        assert "difference 'Cut' consumed the import" in str(round_err.value)
        assert 'no solid exists' not in str(round_err.value).lower()


def _write_compound_step(path, shapes):
    """Write a multi-solid compound STEP (not a fused body)."""
    from OCC.Core.BRep import BRep_Builder
    from OCC.Core.IFSelect import IFSelect_RetDone
    from OCC.Core.STEPControl import STEPControl_AsIs, STEPControl_Writer
    from OCC.Core.TopoDS import TopoDS_Compound

    builder = BRep_Builder()
    compound = TopoDS_Compound()
    builder.MakeCompound(compound)
    for shape in shapes:
        builder.Add(compound, shape)
    writer = STEPControl_Writer()
    assert int(writer.Transfer(compound, STEPControl_AsIs)) == int(
        IFSelect_RetDone)
    assert int(writer.Write(str(path))) == int(IFSelect_RetDone)
    return path


def _box_mm(origin, size):
    from OCC.Core.BRepPrimAPI import BRepPrimAPI_MakeBox
    from OCC.Core.gp import gp_Pnt

    ox, oy, oz = origin
    sx, sy, sz = size
    return BRepPrimAPI_MakeBox(gp_Pnt(ox, oy, oz), sx, sy, sz).Shape()


def _kra_box(x0, y0, z0, x1, y1, z1):
    """Axis-aligned box from two corners, KR-A ``overlap_sweep.py``."""
    from OCC.Core.BRepPrimAPI import BRepPrimAPI_MakeBox
    from OCC.Core.gp import gp_Pnt

    return BRepPrimAPI_MakeBox(
        gp_Pnt(x0, y0, z0), gp_Pnt(x1, y1, z1)).Shape()


def _compound_of(shapes):
    from OCC.Core.BRep import BRep_Builder
    from OCC.Core.TopoDS import TopoDS_Compound

    builder = BRep_Builder()
    compound = TopoDS_Compound()
    builder.MakeCompound(compound)
    for shape in shapes:
        builder.Add(compound, shape)
    return compound


def _fuse_all(shapes):
    from OCC.Core.BRepAlgoAPI import BRepAlgoAPI_Fuse

    result = shapes[0]
    for extra in shapes[1:]:
        op = BRepAlgoAPI_Fuse(result, extra)
        op.Build()
        result = op.Shape()
    return result


# Two 10 mm cubes overlapping 5 mm in X: GProp sum 2000, material 1500.
_OVERLAP_MATERIAL_MM3 = 1500.0
_OVERLAP_GPROP_SUM_MM3 = 2000.0


@pytest.mark.occ
class TestImportedMultiSolidBoolean:
    """KR-A B1: overlapping solids inside one import cannot export wrong."""

    def setup_method(self):
        pytest.importorskip(
            'OCC.Core',
            reason='pythonocc-core required for multi-solid import')

    def _import_compound(self, tmp_path, shapes, name='Housing'):
        path = tmp_path / f'{name}.step'
        _write_compound_step(path, shapes)
        part = _part()
        imported = part.import_step(path, name=name)
        return part, path, imported

    def _evaluate(self, part):
        from kenforma.export.step import FeatureEvaluator

        compound, solids = FeatureEvaluator(part).evaluate()
        assert solids, 'evaluate returned no solid'
        return compound, solids[0]

    def _overlapping_cubes(self):
        return (
            _box_mm((0.0, 0.0, 0.0), (10.0, 10.0, 10.0)),
            _box_mm((5.0, 0.0, 0.0), (10.0, 10.0, 10.0)),
        )

    def test_overlapping_import_union_disjoint_tool_uses_true_material(
            self, tmp_path):
        from kenforma.export.step import export_step
        from kenforma.geometry.step_import import read_step_compound

        part, fixture, imported = self._import_compound(
            tmp_path, self._overlapping_cubes())
        far = _offset_box(
            part, 'Far', origin=(-5.0, 0.0), size=(3.0, 10.0), depth=10.0)
        part.union(imported, far, name='Join')
        _compound, solid = self._evaluate(part)
        # Tool 3×10×10 = 300, disjoint from material 0..15.
        volume = _volume(solid)
        assert volume == pytest.approx(
            _OVERLAP_MATERIAL_MM3 + 300.0, rel=_VOLUME_REL)
        assert volume != pytest.approx(
            _OVERLAP_GPROP_SUM_MM3 + 300.0, rel=1e-4)
        assert _n_solids(solid) == 2
        out = tmp_path / 'overlap_disjoint_union.step'
        result = export_step(part, out)
        assert result.success, result.errors
        reread, _n = read_step_compound(out)
        assert _volume(reread) == pytest.approx(volume, rel=_VOLUME_REL)
        assert fixture.exists()

    def test_overlapping_import_union_contained_tool_is_one_solid(
            self, tmp_path):
        part, _fixture, imported = self._import_compound(
            tmp_path, self._overlapping_cubes())
        inside = _offset_box(
            part, 'Inside', origin=(2.0, 0.0), size=(6.0, 10.0), depth=10.0)
        part.union(imported, inside, name='Join')
        _compound, solid = self._evaluate(part)
        assert _volume(solid) == pytest.approx(
            _OVERLAP_MATERIAL_MM3, rel=_VOLUME_REL)
        assert _n_solids(solid) == 1
        assert _n_faces(solid) == _OVERLAP_CONTAINED_FACES
        assert _n_edges(solid) == _OVERLAP_CONTAINED_EDGES

    def test_overlapping_import_self_fuse_matches_native_pair(
            self, tmp_path):
        """Self-fuse of the import is 14/28, same as native Fuse.

        The contained-tool public union is 22/44 on both the
        imported and native kernel paths. UnifySameDomain would
        collapse either result to a 6-face box; native Fuse does
        not run it.
        """
        from kenforma.export.step import FeatureEvaluator
        from kenforma.geometry.step_import import read_step_compound

        _, fixture, _ = self._import_compound(
            tmp_path, self._overlapping_cubes())
        compound, _n = read_step_compound(fixture)
        fused = FeatureEvaluator(_part())._self_fuse_imported_operand(
            compound)
        assert _volume(fused) == pytest.approx(
            _OVERLAP_MATERIAL_MM3, rel=_VOLUME_REL)
        assert _n_solids(fused) == 1
        assert _n_faces(fused) == _OVERLAP_SELF_FUSE_FACES
        assert _n_edges(fused) == _OVERLAP_SELF_FUSE_EDGES
        native = _fuse_all(self._overlapping_cubes())
        assert _n_faces(native) == _OVERLAP_SELF_FUSE_FACES
        assert _n_edges(native) == _OVERLAP_SELF_FUSE_EDGES

    def test_overlapping_import_difference_uses_true_material(
            self, tmp_path):
        """QA2 N4 / KR-A S6: Difference is 1212 / 1500, not 1856 / 2000."""
        from kenforma.export.step import export_step
        from kenforma.geometry.step_import import read_step_compound

        children = self._overlapping_cubes()
        cases = (
            ((-5.0, 2.0), (3.0, 6.0), 8.0, 1500.0, 2000.0),
            ((2.0, 2.0), (6.0, 6.0), 8.0, 1212.0, 1856.0),
        )
        for origin, size, depth, expect, wrong in cases:
            part, fixture, imported = self._import_compound(
                tmp_path, children, name=f'D_{origin[0]}')
            tool = _offset_box(
                part, 'Tool', origin=origin, size=size, depth=depth)
            part.difference(imported, tool, name='Cut')
            _compound, solid = self._evaluate(part)
            volume = _volume(solid)
            assert volume == pytest.approx(expect, rel=_VOLUME_REL)
            assert volume != pytest.approx(wrong, rel=1e-4)
            out = tmp_path / f'diff_{origin[0]}.step'
            result = export_step(part, out)
            assert result.success, result.errors
            reread, _n = read_step_compound(out)
            assert _volume(reread) == pytest.approx(volume, rel=_VOLUME_REL)
            assert fixture.exists()

    def test_overlapping_import_intersection_contained_tool(
            self, tmp_path):
        part, _fixture, imported = self._import_compound(
            tmp_path, self._overlapping_cubes())
        inside = _offset_box(
            part, 'Inside', origin=(2.0, 0.0), size=(6.0, 10.0), depth=10.0)
        part.intersection(imported, inside, name='Meet')
        _compound, solid = self._evaluate(part)
        assert _volume(solid) == pytest.approx(600.0, rel=_VOLUME_REL)
        assert _n_solids(solid) == 1

    def test_kra_e2e_overlapping_import_volumes(self, tmp_path):
        """KR-A overlap_e2e.py: 1644 / 288 / 1500 mm³, not 2144 / 144."""
        from kenforma.export.step import export_step
        from kenforma.geometry.step_import import read_step_compound

        children = self._overlapping_cubes()
        cases = (
            ('union', (-5.0, 2.0), (3.0, 6.0), 8.0, 1644.0, 2),
            ('intersection', (2.0, 2.0), (6.0, 6.0), 8.0, 288.0, 1),
            ('union', (2.0, 2.0), (6.0, 6.0), 8.0, 1500.0, 1),
        )
        for op, origin, size, depth, expect, nsolids in cases:
            part, fixture, imported = self._import_compound(
                tmp_path, children, name=f'H_{op}_{origin[0]}')
            tool = _offset_box(
                part, 'Tool', origin=origin, size=size, depth=depth)
            getattr(part, op)(imported, tool, name='Op')
            _compound, solid = self._evaluate(part)
            volume = _volume(solid)
            assert volume == pytest.approx(expect, rel=_VOLUME_REL)
            assert volume != pytest.approx(
                _OVERLAP_GPROP_SUM_MM3 + (144.0 if expect == 1644.0 else 0.0),
                rel=1e-4)
            assert _n_solids(solid) == nsolids
            out = tmp_path / f'e2e_{op}_{origin[0]}.step'
            result = export_step(part, out)
            assert result.success, result.errors
            reread, _n = read_step_compound(out)
            assert _volume(reread) == pytest.approx(volume, rel=_VOLUME_REL)
            assert fixture.exists()

    def test_kra_overlap_sweep_zero_silent_mismatches(self):
        """KR-A overlap_sweep.py: 3 imports × 29 tools × 2 ops = 174.

        Every case matches the fused-first reference volume at rel
        1e-6, or raises ``BooleanBuildError``. QA2 N1 / KR-A N1:
        exactly 171 matches and 3 ``empty_result`` refusals, and
        a zero reference is ``empty_result``.
        """
        from OCC.Core.BRepAlgoAPI import BRepAlgoAPI_Common

        from kenforma.export.step import BooleanBuildError, FeatureEvaluator
        from kenforma.part import FeatureNode

        pairs = {
            'overlap x5-15': [
                _kra_box(0, 0, 0, 10, 10, 10),
                _kra_box(5, 0, 0, 15, 10, 10),
            ],
            'overlap corner': [
                _kra_box(0, 0, 0, 10, 10, 10),
                _kra_box(6, 6, 6, 16, 16, 16),
            ],
            'overlap 3 boxes': [
                _kra_box(0, 0, 0, 10, 10, 10),
                _kra_box(5, 0, 0, 15, 10, 10),
                _kra_box(10, 0, 0, 20, 10, 10),
            ],
        }
        tools = []
        for x0 in (-5, 2, 4, 6, 8, 11, 13):
            for width in (3, 6, 12, 25):
                tools.append(_kra_box(x0, 2, 2, x0 + width, 8, 8))
        tools.append(_kra_box(-5, -5, -5, 30, 30, 30))
        assert len(pairs) * len(tools) * 2 == 174

        ev = FeatureEvaluator(_part())
        silent = []
        n_ok = 0
        n_refused = 0
        refused_reasons = []
        for pname, children in pairs.items():
            compound = _compound_of(children)
            material = _fuse_all(children)
            for tool in tools:
                for kind in ('union', 'intersection'):
                    if kind == 'union':
                        ref = _volume(_fuse_all([material, tool]))
                    else:
                        common = BRepAlgoAPI_Common(material, tool)
                        common.Build()
                        ref = _volume(common.Shape())
                    node = FeatureNode(name='Op', kind=kind, params={})
                    try:
                        result = ev._boolean_imported_operands(
                            node, ('Housing', 'Tool'), [compound, tool])
                    except BooleanBuildError as err:
                        if ref <= 1e-6:
                            assert err.reason == 'empty_result', (
                                pname, kind, ref, err.reason)
                        else:
                            assert err.reason in (
                                'invalid_result', 'empty_result',
                                'tangent', 'coplanar')
                        refused_reasons.append(err.reason)
                        n_refused += 1
                        continue
                    assert ref > 1e-6, (pname, kind, ref)
                    got = _volume(result)
                    tol = _VOLUME_REL * max(1.0, abs(ref))
                    if abs(got - ref) > tol:
                        silent.append((pname, kind, ref, got))
                    else:
                        n_ok += 1
        assert silent == [], silent
        assert n_ok + n_refused == 174
        assert n_ok == _SWEEP_MATCHED
        assert n_refused == _SWEEP_EMPTY_RESULT
        assert refused_reasons == ['empty_result'] * _SWEEP_EMPTY_RESULT

    def test_touching_import_union_is_one_connected_component(self, tmp_path):
        part, _fixture, imported = self._import_compound(tmp_path, (
            _box_mm((0.0, 0.0, 0.0), (10.0, 10.0, 10.0)),
            _box_mm((10.0, 0.0, 0.0), (10.0, 10.0, 10.0)),
        ))
        far = _offset_box(
            part, 'Far', origin=(40.0, 0.0), size=(10.0, 10.0), depth=10.0)
        part.union(imported, far, name='Join')
        _compound, solid = self._evaluate(part)
        assert _volume(solid) == pytest.approx(3000.0, rel=_VOLUME_REL)
        assert _n_solids(solid) == 2
        assert _n_faces(solid) == _TOUCHING_PLUS_FAR_FACES

    def test_touching_import_self_fuse_has_ten_faces(self, tmp_path):
        """KR-A S5: self-fuse of the touching pair is 10 faces / 40 uses.

        Native Fuse of the same two cubes is also 10 / 20 / 40.
        Union with a contained tool is 18 / 36 on both paths —
        not a missing UnifySameDomain.
        """
        from kenforma.export.step import FeatureEvaluator
        from kenforma.geometry.step_import import read_step_compound

        part, fixture, _imported = self._import_compound(tmp_path, (
            _box_mm((0.0, 0.0, 0.0), (10.0, 10.0, 10.0)),
            _box_mm((10.0, 0.0, 0.0), (10.0, 10.0, 10.0)),
        ))
        compound, _n = read_step_compound(fixture)
        fused = FeatureEvaluator(_part())._self_fuse_imported_operand(
            compound)
        assert _volume(fused) == pytest.approx(2000.0, rel=_VOLUME_REL)
        assert _n_solids(fused) == 1
        assert _n_faces(fused) == _TOUCHING_SELF_FUSE_FACES
        assert _n_edges(fused) == _TOUCHING_SELF_FUSE_EDGES
        assert _n_face_edges(fused) == _TOUCHING_SELF_FUSE_EDGE_USES

        inside = _offset_box(
            part, 'Inside', origin=(2.0, 0.0), size=(6.0, 10.0), depth=10.0)
        part.union(_imported, inside, name='Join')
        _compound, solid = self._evaluate(part)
        assert _volume(solid) == pytest.approx(2000.0, rel=_VOLUME_REL)
        assert _n_solids(solid) == 1
        assert _n_faces(solid) == _TOUCHING_CONTAINED_FACES
        assert _n_edges(solid) == _TOUCHING_CONTAINED_EDGES

    def test_disjoint_solids_inside_one_import_keep_n_components(
            self, tmp_path):
        part, _fixture, imported = self._import_compound(tmp_path, (
            _box_mm((0.0, 0.0, 0.0), (10.0, 10.0, 10.0)),
            _box_mm((20.0, 0.0, 0.0), (10.0, 10.0, 10.0)),
        ))
        far = _offset_box(
            part, 'Far', origin=(40.0, 0.0), size=(10.0, 10.0), depth=10.0)
        part.union(imported, far, name='Join')
        _compound, solid = self._evaluate(part)
        assert _volume(solid) == pytest.approx(3000.0, rel=_VOLUME_REL)
        assert _n_solids(solid) == 3

    def test_nested_import_union_uses_outer_material(
            self, tmp_path):
        """QA2 N3 / KR-A N2: nested import builds 1500 mm³, 2 solids."""
        part, _fixture, imported = self._import_compound(tmp_path, (
            _box_mm((0.0, 0.0, 0.0), (10.0, 10.0, 10.0)),
            _box_mm((3.0, 3.0, 3.0), (4.0, 4.0, 4.0)),
        ))
        far = _offset_box(
            part, 'Far', origin=(20.0, 0.0), size=(5.0, 10.0), depth=10.0)
        part.union(imported, far, name='Join')
        _compound, solid = self._evaluate(part)
        # Outer 1000 + disjoint 5×10×10 = 1500; not 1000+64+500.
        assert _volume(solid) == pytest.approx(1500.0, rel=_VOLUME_REL)
        assert _n_solids(solid) == 2

    def test_kra_overlap_subset_goes_through_apply_boolean(self, tmp_path):
        """QA2 N2: a sweep subset is dispatched through ``_apply_boolean``."""
        from kenforma.export.step import BooleanBuildError, FeatureEvaluator

        part, _fixture, imported = self._import_compound(
            tmp_path, self._overlapping_cubes())
        inside = _offset_box(
            part, 'Inside', origin=(2.0, 0.0), size=(6.0, 10.0), depth=10.0)
        node = part.union(imported, inside, name='Join')
        ev = FeatureEvaluator(part)
        calls = []
        orig = ev._apply_boolean

        def wrapped(feature, current_solid):
            calls.append(feature.kind)
            return orig(feature, current_solid)

        ev._apply_boolean = wrapped
        _compound, solids = ev.evaluate()
        assert calls == ['union']
        assert _volume(solids[0]) == pytest.approx(
            _OVERLAP_MATERIAL_MM3, rel=_VOLUME_REL)
        assert node.name == 'Join'

        miss = _part()
        housing = miss.import_step(_fixture, name='Housing')
        far = _offset_box(
            miss, 'Far', origin=(-5.0, 2.0), size=(3.0, 6.0), depth=8.0)
        miss.intersection(housing, far, name='Meet')
        ev_miss = FeatureEvaluator(miss)
        miss_calls = []
        orig_miss = ev_miss._apply_boolean

        def wrapped_miss(feature, current_solid):
            miss_calls.append(feature.kind)
            return orig_miss(feature, current_solid)

        ev_miss._apply_boolean = wrapped_miss
        with pytest.raises(BooleanBuildError) as caught:
            ev_miss.evaluate()
        assert miss_calls == ['intersection']
        assert caught.value.reason == 'empty_result'

    def test_solid_plus_free_face_refuses_union_and_intersection(self, tmp_path):
        """#3462 S3: 1 solid + free face refuses by name, both ops."""
        from kenforma.export.step import BooleanBuildError, FeatureEvaluator

        box = _box_mm((0.0, 0.0, 0.0), (10.0, 10.0, 10.0))
        face = _first_face(_box_mm((20.0, 0.0, 0.0), (10.0, 10.0, 10.0)))
        path = tmp_path / 'solid_face.step'
        _write_compound_step(path, (box, face))
        for kind, name in (('union', 'Join'), ('intersection', 'Meet')):
            host = _part()
            imported = host.import_step(path, name='Housing')
            extra = _offset_box(
                host, 'Tool', origin=(2.0, 2.0), size=(6.0, 6.0), depth=8.0)
            getattr(host, kind)(imported, extra, name=name)
            with pytest.raises(BooleanBuildError) as caught:
                FeatureEvaluator(host).evaluate()
            assert caught.value.reason == 'invalid_result'
            assert 'free face' in str(caught.value.first_error)

    def test_two_solids_plus_free_face_refuses_instead_of_dropping(
            self, tmp_path):
        """#3462 S3: 2 overlapping solids + free face refuses, both ops."""
        from kenforma.export.step import BooleanBuildError, FeatureEvaluator

        children = list(self._overlapping_cubes())
        children.append(
            _first_face(_box_mm((40.0, 0.0, 0.0), (10.0, 10.0, 10.0))))
        path = tmp_path / 'overlap_face.step'
        _write_compound_step(path, children)
        for kind, name in (('union', 'Join'), ('intersection', 'Meet')):
            host = _part()
            imported = host.import_step(path, name='Housing')
            extra = _offset_box(
                host, 'Tool', origin=(2.0, 2.0), size=(6.0, 6.0), depth=8.0)
            getattr(host, kind)(imported, extra, name=name)
            with pytest.raises(BooleanBuildError) as caught:
                FeatureEvaluator(host).evaluate()
            assert caught.value.reason == 'invalid_result'
            assert 'free face' in str(caught.value.first_error)

    def test_in_memory_free_face_compound_refuses_prepare(self):
        """Kernel pin: the in-memory compound, no STEP round-trip."""
        from kenforma.export.step import BooleanBuildError, FeatureEvaluator
        from kenforma.part import FeatureNode

        box = _box_mm((0.0, 0.0, 0.0), (10.0, 10.0, 10.0))
        face = _first_face(_box_mm((20.0, 0.0, 0.0), (10.0, 10.0, 10.0)))
        compound = _compound_of((box, face))
        tool = _box_mm((2.0, 2.0, 0.0), (6.0, 6.0, 8.0))
        ev = FeatureEvaluator(_part())
        for kind in ('union', 'intersection', 'difference'):
            node = FeatureNode(name='Op', kind=kind, params={})
            with pytest.raises(BooleanBuildError) as caught:
                ev._boolean_imported_operands(
                    node, ('Housing', 'Tool'), [compound, tool])
            assert caught.value.reason == 'invalid_result'
            assert 'free face' in str(caught.value.first_error)
            assert ev._imported_operand_has_free_face(compound)
            assert not ev._imported_operand_has_free_face(box)

    def test_in_memory_free_edge_compound_refuses_prepare(self):
        """KR-A S1: free edge/wire/vertex refuse the same as a free face."""
        from OCC.Core.BRepBuilderAPI import (
            BRepBuilderAPI_MakeVertex, BRepBuilderAPI_MakeWire,
        )
        from OCC.Core.gp import gp_Pnt
        from kenforma.export.step import BooleanBuildError, FeatureEvaluator
        from kenforma.part import FeatureNode

        box = _box_mm((0.0, 0.0, 0.0), (10.0, 10.0, 10.0))
        edge = _free_edge()
        wire = BRepBuilderAPI_MakeWire(edge).Wire()
        vertex = BRepBuilderAPI_MakeVertex(gp_Pnt(40.0, 0.0, 0.0)).Vertex()
        tool = _box_mm((2.0, 2.0, 0.0), (6.0, 6.0, 8.0))
        ev = FeatureEvaluator(_part())
        assert not ev._imported_operand_has_free_face(box)
        for extra in (edge, wire, vertex):
            compound = _compound_of((box, extra))
            assert ev._imported_operand_has_free_face(compound)
            node = FeatureNode(name='Op', kind='union', params={})
            with pytest.raises(BooleanBuildError) as caught:
                ev._boolean_imported_operands(
                    node, ('Housing', 'Tool'), [compound, tool])
            assert caught.value.reason == 'invalid_result'
            assert 'free face' in str(caught.value.first_error)
        two = list(self._overlapping_cubes())
        two.append(_free_edge())
        compound = _compound_of(two)
        assert ev._imported_operand_has_free_face(compound)
        node = FeatureNode(name='Op', kind='intersection', params={})
        with pytest.raises(BooleanBuildError) as caught:
            ev._boolean_imported_operands(
                node, ('Housing', 'Tool'), [compound, tool])
        assert caught.value.reason == 'invalid_result'

    def test_detector_does_not_flag_a_plain_solid_or_seamed_sphere(self):
        """KR-A verified: box, cylinder, sphere are not free-child."""
        from OCC.Core.BRepPrimAPI import (
            BRepPrimAPI_MakeCylinder, BRepPrimAPI_MakeSphere,
        )
        from OCC.Core.gp import gp_Ax2, gp_Dir, gp_Pnt
        from kenforma.export.step import FeatureEvaluator

        ev = FeatureEvaluator(_part())
        box = _box_mm((0.0, 0.0, 0.0), (10.0, 10.0, 10.0))
        cyl = BRepPrimAPI_MakeCylinder(
            gp_Ax2(gp_Pnt(0.0, 0.0, 0.0), gp_Dir(0.0, 0.0, 1.0)),
            5.0, 10.0,
        ).Shape()
        sphere = BRepPrimAPI_MakeSphere(gp_Pnt(0.0, 0.0, 0.0), 5.0).Shape()
        assert not ev._imported_operand_has_free_face(box)
        assert not ev._imported_operand_has_free_face(cyl)
        assert not ev._imported_operand_has_free_face(sphere)
        pair = _compound_of((
            _box_mm((0.0, 0.0, 0.0), (10.0, 10.0, 10.0)),
            _box_mm((10.0, 0.0, 0.0), (10.0, 10.0, 10.0)),
        ))
        assert not ev._imported_operand_has_free_face(pair)
