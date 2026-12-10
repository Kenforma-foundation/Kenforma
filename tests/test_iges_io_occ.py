"""
tests/test_iges_io_occ.py
=========================
IGES round-trip, units, committed fixtures, fallback, and refusals.

OCC 8.0.1.2. Volume and face count absorb IGES/OCC noise the same
way the STEP S1 round-trip does.
"""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import pytest

from kenforma.export import export_iges
from kenforma.export._step.occ_util import _count_faces
from kenforma.export.iges import IgesExportConfig
from kenforma.geometry.iges_import import (
    CAF_FALLBACK_SENTENCE,
    CAF_LOSS_SENTENCE,
    MULTI_BODY_SENTENCE,
    IgesImportError,
    IgesImportWarning,
    InterfaceStaticGuard,
    classify_iges_shape,
    clear_iges_read_cache,
    count_iges_directory_type,
    occ_available,
    parse_iges_global_section,
    read_iges_compound,
)
from kenforma.part import Material, Part
from kenforma.runner import KenformaRunner
from kenforma.units import UnitSystem, inch, mm


pytestmark = pytest.mark.occ

REPO = Path(__file__).resolve().parent.parent
FIXTURE = REPO / 'tests' / 'data' / 'iges_corpus' / 'box_face_20x10.igs'
INCH_FIXTURE = REPO / 'tests' / 'data' / 'iges_corpus' / 'inch_face_1x1.igs'
TWO_FACES = REPO / 'tests' / 'data' / 'iges_corpus' / 'two_faces.igs'
TWO_BOXES = REPO / 'tests' / 'data' / 'iges_corpus' / 'two_boxes_10.igs'
NURBS_FACE = REPO / 'tests' / 'data' / 'iges_corpus' / 'nurbs_face_20x10.igs'
FILLETED = REPO / 'examples' / 'filleted_block.kenforma'

VOLUME_ABS_MM3 = 1e-2
VOLUME_REL = 1e-6


def _require_occ():
    if not occ_available():
        pytest.skip('pythonocc-core is required for IGES I/O')


def _part(name='imported'):
    return Part(
        units=UnitSystem('mm', 'degree'),
        name=name,
        material=Material.aluminum(),
    )


def _box_part():
    """20×10×5 mm slab — 1000 mm³, 6 faces."""
    part = _part('box_src')

    @part.sketch(part.XY_plane, name='sk')
    def sk_(sk):
        sk.polyline([(0 * mm, 0 * mm), (20 * mm, 0 * mm),
                     (20 * mm, 10 * mm), (0 * mm, 10 * mm)])
        return sk

    part.extrude(sk_, depth=5.0 * mm, name='Box')
    return part


def _inch_cube():
    """1 inch cube authored in inches."""
    part = Part(
        name='inch_cube',
        units=UnitSystem('inch', 'degree'),
        material=Material.aluminum(),
    )
    zero = 0.0 * inch
    side = 1.0 * inch

    @part.sketch(part.XY_plane)
    def profile(sk):
        sk.polyline([
            (zero, zero), (side, zero), (side, side), (zero, side),
        ])
        return sk

    part.extrude(profile, depth=side, name='Cube')
    return part


def _volume_mm3(shape) -> float:
    from OCC.Core.BRepGProp import brepgprop
    from OCC.Core.GProp import GProp_GProps

    props = GProp_GProps()
    brepgprop.VolumeProperties(shape, props)
    return float(props.Mass())


def _bbox_mm(shape):
    from OCC.Core.Bnd import Bnd_Box
    from OCC.Core.BRepBndLib import brepbndlib

    box = Bnd_Box()
    brepbndlib.Add(shape, box)
    return box.Get()


def _evaluate(part):
    from kenforma.export.step import FeatureEvaluator

    compound, shapes = FeatureEvaluator(part).evaluate()
    return compound, shapes


def _assert_volume_and_faces(shape, volume_mm3, n_faces):
    got_vol = _volume_mm3(shape)
    got_faces = _count_faces(shape)
    assert got_faces == n_faces, (got_faces, n_faces)
    assert got_vol == pytest.approx(
        volume_mm3, abs=VOLUME_ABS_MM3, rel=VOLUME_REL)


@pytest.fixture(autouse=True)
def _clear_iges_cache():
    clear_iges_read_cache()
    yield
    clear_iges_read_cache()


class TestBoxRoundTrip:
    def test_volume_and_face_count_survive_iges(self, tmp_path):
        _require_occ()
        source = _box_part()
        src_shape, src_shapes = _evaluate(source)
        assert src_shapes
        src_vol = _volume_mm3(src_shape)
        src_faces = _count_faces(src_shape)
        assert src_vol == pytest.approx(1000.0, abs=VOLUME_ABS_MM3)
        assert src_faces == 6

        path = tmp_path / 'box.igs'
        result = export_iges(source, path)
        assert result.success, result.errors
        assert path.is_file() and path.stat().st_size > 0
        assert result.n_faces == 6
        assert result.body_kind == 'solid'

        imported = _part('box_dst')
        node = imported.import_iges(path, name='Imported')
        assert node.kind == 'import_iges'
        dst_shape, dst_shapes = _evaluate(imported)
        assert dst_shapes
        _assert_volume_and_faces(dst_shape, src_vol, src_faces)
        names = [face.identifier for face in imported.named_faces()]
        assert any(name.startswith('Imported.plane_') for name in names)


class TestFilletedBlockRoundTrip:
    def test_volume_and_face_count_survive_iges(self, tmp_path):
        _require_occ()
        run = KenformaRunner().run(str(FILLETED))
        assert run.success and run.part is not None
        src_shape, src_shapes = _evaluate(run.part)
        assert src_shapes
        src_vol = _volume_mm3(src_shape)
        src_faces = _count_faces(src_shape)
        assert src_vol > 0
        assert src_faces > 6

        path = tmp_path / 'filleted_block.igs'
        result = export_iges(run.part, path)
        assert result.success, result.errors

        imported = _part('fillet_dst')
        imported.import_iges(path, name='Imported')
        dst_shape, _dst_shapes = _evaluate(imported)
        _assert_volume_and_faces(dst_shape, src_vol, src_faces)


class TestCommittedFixture:
    def test_the_shipped_face_imports_as_open(self):
        _require_occ()
        with pytest.warns(IgesImportWarning, match='not a closed solid'):
            result = read_iges_compound(FIXTURE)
        assert result.shape is not None and not result.shape.IsNull()
        assert result.body_kind in {'faces', 'shell'}
        assert result.n_solids == 0
        assert result.n_faces >= 1
        x0, y0, z0, x1, y1, z1 = _bbox_mm(result.shape)
        assert (x1 - x0) == pytest.approx(20.0, abs=1e-3)
        assert (y1 - y0) == pytest.approx(10.0, abs=1e-3)

        part = _part('fixture')
        with pytest.warns(IgesImportWarning):
            part.import_iges(FIXTURE, name='Sheet')
        names = [face.identifier for face in part.named_faces()]
        assert names
        assert all(name.startswith('Sheet.') for name in names)
        node = part.get_feature('Sheet')
        assert node.params.get('body_kind') in {
            'faces', 'shell',
        }
        stored = node.params.get('_iges_import_warnings') or []
        assert any('not a closed solid' in text for text in stored)


class TestLoneType128Nurbs:
    def test_a_well_formed_lone_128_imports_as_a_face(self, tmp_path):
        """Well-formed bilinear 128 (U/V ranges present) is an open face."""
        _require_occ()
        with pytest.warns(IgesImportWarning, match='not a closed solid') as caught:
            result = read_iges_compound(NURBS_FACE)
        assert result.shape is not None and not result.shape.IsNull()
        assert result.n_faces >= 1
        assert result.n_skipped == 0
        assert result.body_kind in {'faces', 'shell'}
        texts = [str(w.message) for w in caught] + list(result.warnings)
        assert not any('B-spline' in text for text in texts)
        x0, y0, z0, x1, y1, z1 = _bbox_mm(result.shape)
        assert (x1 - x0) == pytest.approx(20.0, abs=1e-3)
        assert (y1 - y0) == pytest.approx(10.0, abs=1e-3)

        target = tmp_path / 'nurbs.igs'
        target.write_bytes(NURBS_FACE.read_bytes())
        source = tmp_path / 'nurbs.kenforma'
        source.write_text(
            "from kenforma.part import Material, Part\n"
            "from kenforma.units import UnitSystem\n"
            "part = Part(name='nurbs', units=UnitSystem('mm', 'degree'), "
            "material=Material.aluminum())\n"
            f"part.import_iges({str(target)!r}, name='Nurbs')\n",
            encoding='utf-8',
        )
        run = KenformaRunner().run(str(source))
        assert run.success, run.errors
        assert not any('B-spline' in text for text in (run.warnings or []))
        node = run.part.get_feature('Nurbs')
        assert int(node.params.get('n_skipped') or 0) == 0
        assert node.params.get('body_kind') in {'faces', 'shell'}


def _iges_section_lines(text, section):
    return [
        line for line in text.splitlines()
        if len(line) >= 73 and line[72] == section
    ]


def _append_iges_entities(base_text, extra_text) -> str:
    """Append extra D/P entities onto base. Remap sequences only."""
    start_lines = _iges_section_lines(base_text, 'S') or _iges_section_lines(
        extra_text, 'S')
    global_lines = _iges_section_lines(base_text, 'G')
    base_d = _iges_section_lines(base_text, 'D')
    extra_d = _iges_section_lines(extra_text, 'D')
    base_p = _iges_section_lines(base_text, 'P')
    extra_p = _iges_section_lines(extra_text, 'P')
    d_off = len(base_d)
    p_off = len(base_p)
    new_d = []
    for index, line in enumerate(extra_d, 1):
        payload = line[:72]
        if index % 2 == 1:
            try:
                pstart = int(payload[8:16]) + p_off
                payload = f'{payload[:8]}{pstart:8d}{payload[16:]}'
            except ValueError:
                pass
        new_d.append(f'{payload:<72}D{d_off + index:7d}')
    new_p = []
    for index, line in enumerate(extra_p, 1):
        try:
            de = int(line[64:72]) + d_off
        except ValueError:
            de = d_off + 1
        payload = f'{line[:64]}{de:8d}'
        new_p.append(f'{payload:<72}P{p_off + index:7d}')
    terminate = (
        f'{"S":>8}{len(start_lines):7d}{"G":>8}{len(global_lines):7d}'
        f'{"D":>8}{d_off + len(extra_d):7d}{"P":>8}{p_off + len(extra_p):7d}'
    )
    lines = (
        start_lines + global_lines + base_d + new_d + base_p + new_p
        + [f'{terminate:<72}T{1:7d}']
    )
    return '\n'.join(lines) + '\n'


class TestSolidPlusLoneType128:
    def test_a_solid_plus_a_well_formed_lone_128_does_not_warn(self, tmp_path):
        """A transferred lone 128 next to a solid is not B-spline loss."""
        _require_occ()
        merged = tmp_path / 'solid_plus_128.igs'
        merged.write_text(
            _append_iges_entities(
                TWO_BOXES.read_text(encoding='ascii'),
                NURBS_FACE.read_text(encoding='ascii'),
            ),
            encoding='ascii',
        )
        assert count_iges_directory_type(merged, 186) == 2
        assert count_iges_directory_type(merged, 128) == 13
        with pytest.warns(IgesImportWarning) as caught:
            result = read_iges_compound(merged)
        texts = [str(w.message) for w in caught] + list(result.warnings)
        assert not any('B-spline' in text for text in texts)
        assert result.n_skipped == 0
        assert result.n_solids == 2
        assert result.n_faces >= 1


class TestRunnerSurfacesWarnings:
    def test_run_lists_the_open_body_warning(self, tmp_path):
        _require_occ()
        target = tmp_path / 'sheet.igs'
        target.write_bytes(FIXTURE.read_bytes())
        source = tmp_path / 'sheet.kenforma'
        source.write_text(
            "from kenforma.part import Material, Part\n"
            "from kenforma.units import UnitSystem\n"
            "part = Part(name='sheet', units=UnitSystem('mm', 'degree'), "
            "material=Material.aluminum())\n"
            f"part.import_iges({str(target)!r}, name='Sheet')\n",
            encoding='utf-8',
        )
        result = KenformaRunner().run(str(source))
        assert result.success, result.errors
        assert result.warnings
        assert any('not a closed solid' in text for text in result.warnings)
        assert any("Feature 'Sheet'" in text for text in result.warnings)


class TestUnits:
    def test_mm_export_stamps_mm_and_round_trips(self, tmp_path):
        _require_occ()
        source = _box_part()
        path = tmp_path / 'box_mm.igs'
        result = export_iges(source, path, unit='MM')
        assert result.success, result.errors
        info = parse_iges_global_section(
            path.read_text(encoding='ascii', errors='replace'))
        assert info['unit_flag'] == 2 or (
            info['unit_name'] or '').upper().startswith('MM')

        imported = _part('mm_dst')
        imported.import_iges(path, name='Imported')
        dst_shape, _ = _evaluate(imported)
        _assert_volume_and_faces(dst_shape, 1000.0, 6)

    def test_inch_export_stamps_inch_and_reimport_is_still_a_metre_cube(
            self, tmp_path):
        _require_occ()
        source = _inch_cube()
        src_shape, _ = _evaluate(source)
        src_vol = _volume_mm3(src_shape)
        assert src_vol == pytest.approx(16387.064, rel=1e-5)

        path = tmp_path / 'cube_inch.igs'
        result = export_iges(
            source, path, config=IgesExportConfig(unit='INCH'))
        assert result.success, result.errors
        info = parse_iges_global_section(
            path.read_text(encoding='ascii', errors='replace'))
        assert info['unit_flag'] == 1 or (
            info['unit_name'] or '').upper() in {'IN', 'INCH'}

        imported = _part('inch_dst')
        imported.import_iges(path, name='Imported')
        dst_shape, _ = _evaluate(imported)
        _assert_volume_and_faces(dst_shape, src_vol, 6)
        x0, y0, z0, x1, y1, z1 = _bbox_mm(dst_shape)
        assert (x1 - x0) == pytest.approx(25.4, abs=1e-2)
        assert (y1 - y0) == pytest.approx(25.4, abs=1e-2)
        assert (z1 - z0) == pytest.approx(25.4, abs=1e-2)

    def test_committed_inch_face_is_25_4_mm_on_an_edge(self):
        _require_occ()
        with pytest.warns(IgesImportWarning):
            result = read_iges_compound(INCH_FIXTURE)
        x0, y0, z0, x1, y1, z1 = _bbox_mm(result.shape)
        assert (x1 - x0) == pytest.approx(25.4, abs=1e-2)
        assert (y1 - y0) == pytest.approx(25.4, abs=1e-2)


class TestBadFile:
    def test_a_truncated_file_names_the_path(self, tmp_path):
        _require_occ()
        bad = tmp_path / 'broken.igs'
        bad.write_text('this is not IGES\n', encoding='ascii')
        with pytest.raises(IgesImportError) as caught:
            read_iges_compound(bad)
        message = str(caught.value)
        assert 'broken.igs' in message
        assert 'Traceback' not in message
        assert 'could not be read' in message or 'no transferable' in message

        part = _part('bad')
        with pytest.raises(IgesImportError) as caught:
            part.import_iges(bad, name='Nope')
        assert 'broken.igs' in str(caught.value)
        assert 'Traceback' not in str(caught.value)


class TestCafFallback:
    def test_a_caf_loss_of_roots_falls_back(self, monkeypatch):
        _require_occ()
        import kenforma.geometry.iges_import as mod

        original_free = mod._free_shapes_from_doc

        def _one_free(doc):
            shapes = original_free(doc)
            return shapes[:1] if shapes else shapes

        monkeypatch.setattr(mod, '_free_shapes_from_doc', _one_free)
        monkeypatch.setattr(mod, '_n_roots_of', lambda reader: 3)
        with pytest.warns(IgesImportWarning) as caught:
            result = read_iges_compound(TWO_BOXES)
        assert result.shape is not None and not result.shape.IsNull()
        texts = [str(w.message) for w in caught]
        assert any('transferred' in text and 'root' in text for text in texts)
        assert any('falling back' in text for text in texts)
        assert CAF_LOSS_SENTENCE.split('{')[0] in texts[0] or any(
            'free shape' in text for text in texts)

    def test_a_caf_failure_warns_and_still_reads(self, monkeypatch):
        _require_occ()

        def _boom(path):
            return None, None, 'forced CAF miss'

        monkeypatch.setattr(
            'kenforma.geometry.iges_import._read_iges_caf', _boom)
        with pytest.warns(IgesImportWarning, match='falling back') as caught:
            result = read_iges_compound(FIXTURE)
        assert result.shape is not None and not result.shape.IsNull()
        assert result.used_caf is False
        texts = [str(w.message) for w in caught]
        assert any('Names and colours' in text for text in texts)
        assert any('forced CAF miss' in text for text in texts)
        assert CAF_FALLBACK_SENTENCE.split('{')[0] in texts[0] or any(
            'IGESCAFControl_Reader failed' in text for text in texts)


class TestMultiBodyImport:
    def test_two_disconnected_faces_are_kept_as_a_compound(self):
        _require_occ()
        with pytest.warns(IgesImportWarning, match='disconnected bodies') as caught:
            result = read_iges_compound(TWO_FACES)
        assert result.body_kind == 'compound'
        assert result.n_faces == 2
        assert result.n_solids == 0
        assert result.shape is not None and not result.shape.IsNull()
        texts = [str(w.message) for w in caught]
        assert any('not fused' in text for text in texts)
        assert any('Split the file' in text for text in texts)
        assert MULTI_BODY_SENTENCE.split('{')[0] in texts[0] or any(
            'disconnected bodies' in text for text in texts)

        part = _part('asm')
        with pytest.warns(IgesImportWarning, match='disconnected'):
            node = part.import_iges(TWO_FACES, name='Sheet')
        assert node.kind == 'import_iges'
        assert node.params['body_kind'] == 'compound'
        assert node.params['n_faces'] == 2
        assert node.params['_iges_import_warnings']


def _assert_two_closed_solids(result):
    assert result.n_solids == 2
    assert result.body_kind == 'compound'
    assert result.shape is not None and not result.shape.IsNull()
    assert _volume_mm3(result.shape) == pytest.approx(
        2000.0, abs=VOLUME_ABS_MM3, rel=VOLUME_REL)
    assert result.n_skipped == 0
    assert not any('not a closed solid' in w for w in result.warnings)
    assert not any('B-spline' in w for w in result.warnings)
    assert not any('skipped' in w.lower() for w in result.warnings)


def _write_two_boxes_igs(path, gap, *, brep_mode):
    from OCC.Core.BRepPrimAPI import BRepPrimAPI_MakeBox
    from OCC.Core.IGESControl import IGESControl_Writer
    from OCC.Core.gp import gp_Pnt

    with InterfaceStaticGuard(('write.iges.brep.mode', 'I', brep_mode)):
        writer = IGESControl_Writer()
        writer.AddShape(BRepPrimAPI_MakeBox(10, 10, 10).Solid())
        writer.AddShape(
            BRepPrimAPI_MakeBox(gp_Pnt(gap, 0, 0), 10, 10, 10).Solid())
        writer.Write(str(path))


class TestTwoSolidFixture:
    def test_committed_two_boxes_keep_both_solids_and_volume(self):
        _require_occ()
        text = TWO_BOXES.read_text(encoding='ascii')
        assert text.count('186,') == 2
        assert '150,' not in text
        with pytest.warns(IgesImportWarning) as caught:
            result = read_iges_compound(TWO_BOXES)
        _assert_two_closed_solids(result)
        texts = [str(w.message) for w in caught]
        assert any('disconnected' in text for text in texts)
        assert not any('not a closed solid' in text for text in texts)
        assert not any('B-spline' in text for text in texts)
        assert not any('skipped' in text.lower() for text in texts)
        assert result.n_skipped == 0

    def test_exported_apart_and_touching_boxes_stay_two_solids(self, tmp_path):
        _require_occ()
        for name, gap in (('apart', 20.0), ('touching', 10.0)):
            path = tmp_path / f'{name}.igs'
            _write_two_boxes_igs(path, gap, brep_mode=1)
            written = path.read_text(encoding='ascii', errors='replace')
            assert written.count('186') >= 2
            with pytest.warns(IgesImportWarning, match='disconnected'):
                result = read_iges_compound(path)
            _assert_two_closed_solids(result)


class TestSkippedRoots:
    def test_a_failed_root_is_skipped_and_counted(self, monkeypatch):
        _require_occ()
        original = __import__(
            'kenforma.geometry.iges_import', fromlist=['_read_iges_geometry']
        )._read_iges_geometry

        def _one_skip(path):
            shapes, n_roots, n_skipped, reader = original(path)
            if shapes:
                return shapes[:1], max(n_roots, 2), 1, reader
            return shapes, n_roots, n_skipped, reader

        monkeypatch.setattr(
            'kenforma.geometry.iges_import._read_iges_caf',
            lambda path: (None, None, 'skip-test'),
        )
        monkeypatch.setattr(
            'kenforma.geometry.iges_import._read_iges_geometry',
            _one_skip,
        )
        with pytest.warns(IgesImportWarning, match='skipped 1 of 2 roots'):
            result = read_iges_compound(FIXTURE)
        assert result.n_skipped == 1
        assert result.n_roots == 2
        assert result.shape is not None and not result.shape.IsNull()


class TestOpenShell:
    def test_five_faces_of_a_box_classify_as_open(self, tmp_path):
        _require_occ()
        source = _box_part()
        path = tmp_path / 'box.igs'
        assert export_iges(source, path).success
        result = read_iges_compound(path)
        from OCC.Core.TopAbs import TopAbs_FACE
        from OCC.Core.TopExp import TopExp_Explorer
        from OCC.Core.BRep import BRep_Builder
        from OCC.Core.TopoDS import TopoDS_Compound

        faces = []
        walk = TopExp_Explorer(result.shape, TopAbs_FACE)
        while walk.More():
            faces.append(walk.Current())
            walk.Next()
        assert len(faces) >= 5
        builder = BRep_Builder()
        compound = TopoDS_Compound()
        builder.MakeCompound(compound)
        for face in faces[:5]:
            builder.Add(compound, face)
        classified = classify_iges_shape(compound)
        assert classified.kind in {'shell', 'faces'}
        assert classified.n_solids == 0
        assert classified.n_faces >= 1

        from OCC.Core.IGESControl import IGESControl_Writer
        writer = IGESControl_Writer()
        for face in faces[:5]:
            writer.AddShape(face)
        open_path = tmp_path / 'open_shell.igs'
        writer.Write(str(open_path))
        with pytest.warns(IgesImportWarning, match='not a closed solid'):
            opened = read_iges_compound(open_path)
        assert opened.n_solids == 0
        assert opened.body_kind in {'shell', 'faces', 'compound'}


class TestXcafNameAndColor:
    def test_helpers_read_a_named_coloured_face(self, tmp_path):
        _require_occ()
        source = _box_part()
        source.named_face('Box.top').set_color((1.0, 0.0, 0.0))
        from kenforma.export._step.evaluator import FeatureEvaluator
        from kenforma.export._step.pmi import _bind_active_faces
        from kenforma.export._step.writer import _xcaf_document_with_shape
        from kenforma.geometry.iges_import import (
            _xcaf_color_of_face,
            _xcaf_name_of_face,
        )

        compound, _ = FeatureEvaluator(source).evaluate()
        bindings = _bind_active_faces(compound, source)
        doc, face_labels = _xcaf_document_with_shape(
            compound, 'box_src', part=source, bindings=bindings)
        assert face_labels
        found_name = False
        found_color = False
        from OCC.Core.TopAbs import TopAbs_FACE
        from OCC.Core.TopExp import TopExp_Explorer

        walk = TopExp_Explorer(compound, TopAbs_FACE)
        while walk.More():
            face = walk.Current()
            name = _xcaf_name_of_face(doc, face)
            color = _xcaf_color_of_face(doc, face)
            if name and 'top' in name.lower():
                found_name = True
            if color is not None and color[0] > 0.8 and color[1] < 0.2:
                found_color = True
            walk.Next()
        if not (found_name and found_color) and face_labels:
            from OCC.Core.XCAFDoc import XCAFDoc_DocumentTool
            shape_tool = XCAFDoc_DocumentTool.ShapeTool(doc.Main())
            for key, labels in face_labels.items():
                for lab in labels:
                    face = shape_tool.GetShape(lab)
                    name = _xcaf_name_of_face(doc, face) or key
                    color = _xcaf_color_of_face(doc, face)
                    if name and 'top' in str(name).lower():
                        found_name = True
                    if color is not None and color[0] > 0.8 and color[1] < 0.2:
                        found_color = True
        assert found_name
        assert found_color

        path = tmp_path / 'colored.igs'
        exported = export_iges(source, path)
        assert exported.success, exported.errors
        read = read_iges_compound(path)
        assert read.used_caf is True
        imported = _part('color_dst')
        imported.import_iges(path, name='Imported')
        faces = list(imported.named_faces())
        # IGESCAF 8.0.1.2 keeps the colour and drops the `top` name
        # (faces come back as S1 plane_*). Colour is required.
        red = next(
            (
                face for face in faces
                if getattr(face, 'color', None) is not None
                and face.color[0] > 0.8
                and face.color[1] < 0.2
                and face.color[2] < 0.2
            ),
            None,
        )
        assert red is not None, [
            (face.identifier, getattr(face, 'alias', None),
             getattr(face, 'color', None))
            for face in faces
        ]
        top = next(
            (
                face for face in faces
                if 'top' in (face.alias or '').lower()
                or face.identifier.endswith('.top')
            ),
            None,
        )
        if top is not None:
            rgb = getattr(top, 'color', None)
            assert rgb is not None
            assert rgb[0] > 0.8 and rgb[1] < 0.2 and rgb[2] < 0.2


class TestStatics:
    def test_cascade_unit_is_present_and_read_iges_unit_is_not_forced(self):
        """IGES statics exist after ``InterfaceStaticGuard.__enter__``.

        This test enters the production guard and does not call
        ``_ensure_iges_controller_init`` itself. Removing Init from
        ``__enter__`` makes ``IsPresent`` / ``SetCVal`` fail in a
        fresh process.
        """
        _require_occ()
        from OCC.Core.Interface import Interface_Static

        with InterfaceStaticGuard(('xstep.cascade.unit', 'C', 'MM')):
            assert Interface_Static.IsPresent('xstep.cascade.unit')
            assert Interface_Static.IsPresent('write.iges.unit')
            assert Interface_Static.SetCVal('xstep.cascade.unit', 'MM')
            assert Interface_Static.SetCVal('write.iges.unit', 'MM')
        source = (
            REPO / 'kenforma' / 'geometry' / 'iges_import.py'
        ).read_text(encoding='utf-8')
        assert "SetCVal('read.iges.unit'" not in source

    def test_guard_sets_iges_statics_in_a_fresh_process(self):
        """``InterfaceStaticGuard.__enter__`` registers and writes statics.

        Runs in a subprocess with this process's PYTHONPATH and no
        prior IGES use, so a fixture or earlier test cannot hide a
        missing ``Init()`` in the guard.
        """
        _require_occ()
        script = (
            'from kenforma.geometry.iges_import import InterfaceStaticGuard\n'
            'from OCC.Core.Interface import Interface_Static\n'
            'with InterfaceStaticGuard(\n'
            "    ('xstep.cascade.unit', 'C', 'MM'),\n"
            "    ('write.iges.unit', 'C', 'INCH'),\n"
            "    ('write.iges.brep.mode', 'I', 1),\n"
            '):\n'
            "    assert Interface_Static.CVal('xstep.cascade.unit') == 'MM'\n"
            "    assert Interface_Static.CVal('write.iges.unit') == 'INCH'\n"
            "    assert int(Interface_Static.IVal('write.iges.brep.mode')) == 1\n"
        )
        result = subprocess.run(
            [sys.executable, '-c', script],
            env=os.environ.copy(),
            cwd=str(REPO),
            capture_output=True,
            text=True,
            timeout=60,
        )
        assert result.returncode == 0, result.stderr or result.stdout

    def test_export_restores_write_unit(self, tmp_path):
        _require_occ()
        from OCC.Core.Interface import Interface_Static

        with InterfaceStaticGuard():
            assert Interface_Static.SetCVal('write.iges.unit', 'MM')
            before = Interface_Static.CVal('write.iges.unit')
            result = export_iges(
                _box_part(), tmp_path / 'u.igs',
                config=IgesExportConfig(unit='INCH'))
            assert result.success, result.errors
            after = Interface_Static.CVal('write.iges.unit')
            assert after == before


class TestTessellateError:
    def test_a_failed_iges_body_is_named(self, tmp_path, monkeypatch):
        _require_occ()
        from kenforma.geometry.step_tessellate import tessellate_imported_bodies

        fixture = tmp_path / 'ok.igs'
        fixture.write_text(FIXTURE.read_text(encoding='ascii'), encoding='ascii')
        part = _part('tess')
        with pytest.warns(IgesImportWarning):
            part.import_iges(fixture, name='Sheet')

        def _boom(*_a, **_k):
            raise IgesImportError('forced tessellate miss for Sheet')

        monkeypatch.setattr(
            'kenforma.geometry.iges_import.read_iges_for_node', _boom)
        with pytest.warns(IgesImportWarning, match='could not be tessellated'):
            meshes = tessellate_imported_bodies(part)
        assert meshes.errors
        assert 'Sheet' in meshes.errors[0]
        assert meshes.is_empty()


class TestSolidPlusSheet:
    def test_a_solid_plus_a_loose_face_is_not_a_solid(self, tmp_path):
        _require_occ()
        from OCC.Core.BRep import BRep_Builder
        from OCC.Core.TopAbs import TopAbs_FACE
        from OCC.Core.TopExp import TopExp_Explorer
        from OCC.Core.TopoDS import TopoDS_Compound

        box_path = tmp_path / 'box.igs'
        assert export_iges(_box_part(), box_path).success
        solid = read_iges_compound(box_path)
        with pytest.warns(IgesImportWarning):
            sheet = read_iges_compound(FIXTURE)
        walk = TopExp_Explorer(sheet.shape, TopAbs_FACE)
        assert walk.More()
        builder = BRep_Builder()
        compound = TopoDS_Compound()
        builder.MakeCompound(compound)
        builder.Add(compound, solid.shape)
        builder.Add(compound, walk.Current())
        classified = classify_iges_shape(compound)
        assert classified.kind != 'solid'
        assert classified.n_solids == 1
        assert classified.n_faces > 6


class TestCacheCopies:
    def test_a_second_read_does_not_see_a_mutated_hash(self, tmp_path):
        _require_occ()
        path = tmp_path / 'sheet.igs'
        path.write_bytes(FIXTURE.read_bytes())
        with pytest.warns(IgesImportWarning):
            first = read_iges_compound(path)
        first.content_hash = 'sha256:caller'
        with pytest.warns(IgesImportWarning):
            second = read_iges_compound(path)
        assert second.content_hash != 'sha256:caller'
