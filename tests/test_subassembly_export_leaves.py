"""
tests/test_subassembly_export_leaves.py
=======================================
Parts inside inserted subassemblies are exported and classified
(Andrew ruling 18:34 CT Nov 28 as relayed by Lead 2: "Yes, fix
subassembly export and the ITAR check together, including the two new
errors").

One walker, ``iter_world_leaves``, feeds ``classification_level``,
STL, and STEP / IGES (flat: leaves under the root at world
transforms). A suppressed subassembly and its descendants are not
exported; classification still counts them, as it counts suppressed
direct parts, and it also counts a nested subassembly file's own
header (HIGH-1: an ITAR-headed file of plain parts must not leak).

The two approved success-to-error changes are pinned here:
(a) a parent whose only controlled content sits in a subassembly now
refuses without ``allow_itar``; (b) a nested part that fails to mesh
now fails the STL export instead of being dropped.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from kenforma.assembly import Assembly
from kenforma.assembly.subassembly import iter_world_leaves
from kenforma.export import (
    ExportError, ITARViolationError, export_iges, export_step, export_stl,
)
from kenforma.export.stl import EMPTY_OR_FAILED_SENTENCE
from kenforma.runner import Classification
from kenforma.units import degree, mm

from tests.test_stl_export_suppressed import _parse_binary_stl, _x_extent_mm
from tests.test_subassembly import _BLOCK, _SLIDER, _parent, _units

_ITAR_HEADER = '# Classification: ITAR\n'

_STL_ITAR = (
    "Part 'parent' is ITAR CONTROLLED. Set allow_itar=True to override.")
_STEP_ITAR = (
    "Assembly 'parent' is ITAR CONTROLLED. "
    "Set allow_itar=True in StepExportConfig to override.")
_IGES_ITAR = (
    "Assembly 'parent' is ITAR CONTROLLED. "
    "Set allow_itar=True in IgesExportConfig to override.")

_MID = """\
from kenforma.assembly import Assembly
from kenforma.units import UnitSystem

assembly = Assembly(name='mid', units=UnitSystem('mm', 'degree'))
assembly.insert_assembly('slider.kenforma', name='inner')
"""

_MID_POSED = """\
from kenforma.assembly import Assembly
from kenforma.units import UnitSystem, mm, degree

assembly = Assembly(name='mid', units=UnitSystem('mm', 'degree'))
inner = assembly.insert_assembly('slider.kenforma', name='inner')
inner.set_pose(0.0 * mm, 15.0 * mm, 0.0 * mm, rx=90 * degree)
"""


def _itar_parent(tmp_path: Path):
    """Parent (no header) with one direct plain block and a slider
    subassembly whose 'slider' block file is ITAR."""
    (tmp_path / 'block.kenforma').write_text(_BLOCK, encoding='utf-8')
    (tmp_path / 'itar_block.kenforma').write_text(
        '# Classification: ITAR\n' + _BLOCK, encoding='utf-8')
    (tmp_path / 'slider.kenforma').write_text(
        _SLIDER.replace(
            "slider = assembly.insert('block.kenforma'",
            "slider = assembly.insert('itar_block.kenforma'"),
        encoding='utf-8')
    asm = Assembly(name='parent', units=_units(), base_path=tmp_path)
    top = asm.insert('block.kenforma', name='top')
    top.translate(100.0 * mm, 0.0 * mm, 0.0 * mm)
    sub = asm.insert_assembly('slider.kenforma', name='slide')
    return asm, sub


def _with_top(tmp_path: Path):
    asm, sub = _parent(tmp_path)
    top = asm.insert('block.kenforma', name='top')
    top.translate(100.0 * mm, 0.0 * mm, 0.0 * mm)
    return asm, sub


def _names(asm, **kw):
    return [inst.name for inst in iter_world_leaves(asm, **kw)]


def _write_mid(tmp_path: Path, source: str = _MID) -> None:
    (tmp_path / 'mid.kenforma').write_text(source, encoding='utf-8')


def _itar_headed_slider(tmp_path: Path):
    """Parent inserts a slider file headed ITAR whose parts are plain."""
    (tmp_path / 'block.kenforma').write_text(_BLOCK, encoding='utf-8')
    (tmp_path / 'slider.kenforma').write_text(
        _ITAR_HEADER + _SLIDER, encoding='utf-8')
    asm = Assembly(name='parent', units=_units(), base_path=tmp_path)
    sub = asm.insert_assembly('slider.kenforma', name='slide')
    return asm, sub


def _itar_headed_grand(tmp_path: Path):
    """Depth 2: parent → mid → slider file headed ITAR, parts plain."""
    (tmp_path / 'block.kenforma').write_text(_BLOCK, encoding='utf-8')
    (tmp_path / 'slider.kenforma').write_text(
        _ITAR_HEADER + _SLIDER, encoding='utf-8')
    _write_mid(tmp_path)
    asm = Assembly(name='parent', units=_units(), base_path=tmp_path)
    outer = asm.insert_assembly('mid.kenforma', name='outer')
    return asm, outer


def _depth2_itar_leaf(tmp_path: Path):
    """Depth 2: the grandchild slider part file is ITAR, rest plain."""
    (tmp_path / 'block.kenforma').write_text(_BLOCK, encoding='utf-8')
    (tmp_path / 'itar_block.kenforma').write_text(
        _ITAR_HEADER + _BLOCK, encoding='utf-8')
    (tmp_path / 'slider.kenforma').write_text(
        _SLIDER.replace(
            "slider = assembly.insert('block.kenforma'",
            "slider = assembly.insert('itar_block.kenforma'"),
        encoding='utf-8')
    _write_mid(tmp_path)
    asm = Assembly(name='parent', units=_units(), base_path=tmp_path)
    outer = asm.insert_assembly('mid.kenforma', name='outer')
    return asm, outer


def _posed_depth2(tmp_path: Path):
    """Depth 2 with non-identity rotations on both nested inserts."""
    (tmp_path / 'block.kenforma').write_text(_BLOCK, encoding='utf-8')
    (tmp_path / 'slider.kenforma').write_text(_SLIDER, encoding='utf-8')
    _write_mid(tmp_path, _MID_POSED)
    asm = Assembly(name='parent', units=_units(), base_path=tmp_path)
    outer = asm.insert_assembly('mid.kenforma', name='outer')
    outer.set_pose(10.0 * mm, 0.0 * mm, 0.0 * mm, rz=90 * degree)
    return asm, outer


def _assert_itar_export_refused(asm, tmp_path: Path) -> None:
    with pytest.raises(ITARViolationError) as caught:
        export_stl(asm, tmp_path / 'out.stl')
    assert str(caught.value) == _STL_ITAR
    assert not (tmp_path / 'out.stl').exists()
    with pytest.raises(ITARViolationError) as caught:
        export_step(asm, tmp_path / 'out.step')
    assert str(caught.value) == _STEP_ITAR
    assert not (tmp_path / 'out.step').exists()
    with pytest.raises(ITARViolationError) as caught:
        export_iges(asm, tmp_path / 'out.igs')
    assert str(caught.value) == _IGES_ITAR
    assert not (tmp_path / 'out.igs').exists()


def _expected_leaf_boxes_mm(asm):
    import numpy as np
    boxes = []
    for inst in iter_world_leaves(asm):
        T = np.asarray(inst.transform, dtype=float)
        corners = []
        for dx in (0.0, 10.0):
            for dy in (0.0, 10.0):
                for dz in (0.0, 10.0):
                    p = np.array([dx, dy, dz], dtype=float)
                    world = T[:3, :3] @ p + T[:3, 3] * 1000.0
                    corners.append(world)
        xs, ys, zs = zip(*corners)
        boxes.append((min(xs), min(ys), min(zs), max(xs), max(ys), max(zs)))
    return boxes


def _read_solid_boxes_mm(path: Path):
    from OCC.Core.Bnd import Bnd_Box
    from OCC.Core.BRepBndLib import brepbndlib
    from OCC.Core.IFSelect import IFSelect_RetDone
    from OCC.Core.TopAbs import TopAbs_SOLID
    from OCC.Core.TopExp import TopExp_Explorer

    suffix = path.suffix.lower()
    if suffix in ('.igs', '.iges'):
        from OCC.Core.IGESControl import IGESControl_Reader
        reader = IGESControl_Reader()
    else:
        from OCC.Core.STEPControl import STEPControl_Reader
        reader = STEPControl_Reader()
    assert reader.ReadFile(str(path)) == IFSelect_RetDone
    reader.TransferRoots()
    shape = reader.OneShape()
    boxes = []
    explorer = TopExp_Explorer(shape, TopAbs_SOLID)
    while explorer.More():
        box = Bnd_Box()
        brepbndlib.Add(explorer.Current(), box, False)
        boxes.append(tuple(float(v) for v in box.Get()))
        explorer.Next()
    return boxes


def _assert_boxes_match(got, expected, *, abs=1e-3):
    assert len(got) == len(expected)

    def _key(box):
        return tuple(round(v, 6) for v in box)

    for a, b in zip(sorted(got, key=_key), sorted(expected, key=_key)):
        assert a == pytest.approx(b, abs=abs)


class TestWalker:

    def test_direct_then_nested(self, tmp_path):
        asm, sub = _with_top(tmp_path)
        assert _names(asm) == ['top', 'slide.base', 'slide.slider']

    def test_suppressed_subassembly_skipped_unless_asked(self, tmp_path):
        asm, sub = _with_top(tmp_path)
        sub.suppressed = True
        assert _names(asm) == ['top']
        assert _names(asm, include_suppressed=True) == [
            'top', 'slide.base', 'slide.slider']

    def test_leaf_transforms_are_world(self, tmp_path):
        asm, sub = _with_top(tmp_path)
        xs = {i.name: float(i.transform[0, 3]) * 1000.0
              for i in iter_world_leaves(asm)}
        assert xs == pytest.approx(
            {'top': 100.0, 'slide.base': 0.0, 'slide.slider': 25.0}, abs=1e-9)

    def test_depth_two_then_suppressed_grandchild(self, tmp_path):
        asm, outer = _posed_depth2(tmp_path)
        assert _names(asm) == ['outer.inner.base', 'outer.inner.slider']
        inner = outer.subassembly('inner')
        inner.suppressed = True
        assert _names(asm) == []
        assert _names(asm, include_suppressed=True) == [
            'outer.inner.base', 'outer.inner.slider']


class TestClassification:

    def test_itar_inside_subassembly_escalates_parent(self, tmp_path):
        asm, sub = _itar_parent(tmp_path)
        assert sub.assembly.classification_level is Classification.ITAR
        assert asm.classification_level is Classification.ITAR
        assert asm.classification == 'ITAR'

    def test_suppressed_itar_subassembly_still_counts(self, tmp_path):
        asm, sub = _itar_parent(tmp_path)
        sub.suppressed = True
        assert asm.classification_level is Classification.ITAR

    def test_plain_subassembly_stays_uncontrolled(self, tmp_path):
        asm, sub = _with_top(tmp_path)
        assert asm.classification_level is Classification.UNCONTROLLED

    def test_subassembly_only_parent_is_classified(self, tmp_path):
        (tmp_path / 'block.kenforma').write_text(_BLOCK, encoding='utf-8')
        (tmp_path / 'itar_block.kenforma').write_text(
            '# Classification: ITAR\n' + _BLOCK, encoding='utf-8')
        (tmp_path / 'slider.kenforma').write_text(
            _SLIDER.replace("'block.kenforma', name='base'",
                            "'itar_block.kenforma', name='base'"),
            encoding='utf-8')
        asm = Assembly(name='parent', units=_units(), base_path=tmp_path)
        asm.insert_assembly('slider.kenforma', name='slide')
        assert asm.classification_level is Classification.ITAR

    def test_runner_and_clash_escalate_itar_child_subassembly(
            self, tmp_path, monkeypatch):
        """KenformaRunner and clash both read classification_level.

        An ITAR part living only inside a child subassembly makes the
        parent RunResult ITAR, and clash's work_base refuses without a
        controlled cache root — the same lambda Assembly.clashes()
        passes through _resolve_classification.
        """
        from kenforma.assembly.clash import _resolve_classification
        from kenforma.runner import KenformaRunner
        from kenforma.tools.clash_subprocess import (
            ControlledRootError, work_base,
        )

        _itar_parent(tmp_path)
        parent_src = tmp_path / 'parent.kenforma'
        parent_src.write_text(
            "from kenforma.assembly import Assembly\n"
            "from kenforma.units import UnitSystem, mm\n"
            "\n"
            "assembly = Assembly(\n"
            "    name='parent', units=UnitSystem('mm', 'degree'),\n"
            ")\n"
            "top = assembly.insert('block.kenforma', name='top')\n"
            "top.translate(100.0 * mm, 0.0 * mm, 0.0 * mm)\n"
            "assembly.insert_assembly('slider.kenforma', name='slide')\n",
            encoding='utf-8',
        )
        result = KenformaRunner().run(str(parent_src))
        assert result.errors == []
        assert result.classification is Classification.ITAR
        assert result.assembly is not None
        assert result.assembly.classification_level is Classification.ITAR

        resolved = _resolve_classification(
            lambda: getattr(result.assembly, 'classification_level', None),
        )
        assert resolved is Classification.ITAR
        monkeypatch.delenv('KENFORMA_CONTROLLED_CACHE_DIR', raising=False)
        with pytest.raises(ControlledRootError):
            work_base(resolved)

    def test_itar_headed_subassembly_file_escalates_parent(self, tmp_path):
        asm, sub = _itar_headed_slider(tmp_path)
        assert sub.assembly._file_classification is Classification.ITAR
        assert asm.classification_level is Classification.ITAR
        _assert_itar_export_refused(asm, tmp_path)

    def test_itar_headed_subassembly_two_levels_deep(self, tmp_path):
        asm, outer = _itar_headed_grand(tmp_path)
        inner = outer.subassembly('inner')
        assert inner.assembly._file_classification is Classification.ITAR
        assert asm.classification_level is Classification.ITAR
        _assert_itar_export_refused(asm, tmp_path)

    def test_suppressed_itar_headed_grand_subassembly_still_escalates(
            self, tmp_path):
        asm, outer = _itar_headed_grand(tmp_path)
        inner = outer.subassembly('inner')
        inner.suppressed = True
        assert _names(asm) == []
        assert asm.classification_level is Classification.ITAR
        _assert_itar_export_refused(asm, tmp_path)

    def test_suppressed_itar_leaf_grand_subassembly_still_escalates(
            self, tmp_path):
        # Walker must recurse with include_suppressed; a one-level
        # walk would miss the ITAR grandchild part.
        asm, outer = _depth2_itar_leaf(tmp_path)
        inner = outer.subassembly('inner')
        inner.suppressed = True
        assert _names(asm) == []
        assert _names(asm, include_suppressed=True) == [
            'outer.inner.base', 'outer.inner.slider']
        assert asm.classification_level is Classification.ITAR
        _assert_itar_export_refused(asm, tmp_path)


class TestStlRefusalsPlain:

    def test_itar_subassembly_refused_without_allow_itar(self, tmp_path):
        # Approved new error (a): this exported before (UNCONTROLLED).
        asm, _sub = _itar_parent(tmp_path)
        with pytest.raises(ITARViolationError) as caught:
            export_stl(asm, tmp_path / 'out.stl')
        assert str(caught.value) == (
            "Part 'parent' is ITAR CONTROLLED. Set allow_itar=True to override.")
        assert not (tmp_path / 'out.stl').exists()

    def test_nested_part_that_fails_to_mesh_fails_export(
            self, tmp_path, monkeypatch):
        # Approved new error (b): a nested part that fails now errors.
        import kenforma.export.stl as stl
        asm, sub = _with_top(tmp_path)
        nested = sub.assembly.instances[1].part
        real = stl._part_solids

        def fake(part):
            if part is nested:
                return []
            return real(part)

        monkeypatch.setattr(stl, '_part_solids', fake)
        pytest.importorskip('OCC.Core', reason='pythonocc-core required')
        with pytest.raises(ExportError) as caught:
            export_stl(asm, tmp_path / 'out.stl')
        assert str(caught.value) == EMPTY_OR_FAILED_SENTENCE


@pytest.mark.occ
class TestExportsOcc:

    @pytest.fixture(autouse=True)
    def _occ(self):
        pytest.importorskip('OCC.Core', reason='pythonocc-core required')

    def test_stl_meshes_nested_parts(self, tmp_path):
        asm, _sub = _with_top(tmp_path)
        export_stl(asm, tmp_path / 'out.stl')
        tris = _parse_binary_stl(tmp_path / 'out.stl')
        assert len(tris) == 36
        assert _x_extent_mm(tris) == pytest.approx(110.0, abs=1e-3)

    def test_stl_subassembly_only_parent_exports(self, tmp_path):
        asm, _sub = _parent(tmp_path)
        export_stl(asm, tmp_path / 'out.stl')
        tris = _parse_binary_stl(tmp_path / 'out.stl')
        assert len(tris) == 24
        assert _x_extent_mm(tris) == pytest.approx(35.0, abs=1e-3)

    def test_stl_suppressed_subassembly_not_meshed(self, tmp_path):
        asm, sub = _with_top(tmp_path)
        sub.suppressed = True
        export_stl(asm, tmp_path / 'out.stl')
        tris = _parse_binary_stl(tmp_path / 'out.stl')
        assert len(tris) == 12
        assert _x_extent_mm(tris) == pytest.approx(10.0, abs=1e-3)

    def test_stl_itar_subassembly_with_allow_itar(self, tmp_path):
        asm, _sub = _itar_parent(tmp_path)
        export_stl(asm, tmp_path / 'out.stl', allow_itar=True)
        assert len(_parse_binary_stl(tmp_path / 'out.stl')) == 36

    def test_step_places_nested_parts_flat(self, tmp_path):
        from kenforma.export import export_step
        asm, _sub = _with_top(tmp_path)
        result = export_step(asm, tmp_path / 'out.step')
        assert result.success, result.errors
        assert result.n_shapes == 3

    def test_step_suppressed_subassembly_not_placed(self, tmp_path):
        from kenforma.export import export_step
        asm, sub = _with_top(tmp_path)
        sub.suppressed = True
        result = export_step(asm, tmp_path / 'out.step')
        assert result.n_shapes == 1

    def test_step_itar_subassembly_refused(self, tmp_path):
        from kenforma.export import export_step
        asm, _sub = _itar_parent(tmp_path)
        with pytest.raises(ITARViolationError):
            export_step(asm, tmp_path / 'out.step')
        assert not (tmp_path / 'out.step').exists()

    def test_iges_places_nested_parts(self, tmp_path):
        asm, _sub = _with_top(tmp_path)
        result = export_iges(asm, tmp_path / 'out.igs')
        assert result.success, result.errors
        assert result.n_shapes == 3

    def test_step_iges_depth_two_posed_world_boxes(self, tmp_path):
        asm, _outer = _posed_depth2(tmp_path)
        expected = _expected_leaf_boxes_mm(asm)
        assert len(expected) == 2

        step = tmp_path / 'out.step'
        result = export_step(asm, step)
        assert result.success, result.errors
        assert result.n_shapes == 2
        _assert_boxes_match(_read_solid_boxes_mm(step), expected)

        iges = tmp_path / 'out.igs'
        result = export_iges(asm, iges)
        assert result.success, result.errors
        assert result.n_shapes == 2
        _assert_boxes_match(_read_solid_boxes_mm(iges), expected)
