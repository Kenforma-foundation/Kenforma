"""
tests/test_step_import_invisibility.py
======================================
#3224 — STEP import honours INVISIBILITY so hidden construction
wireframe never enters the model.

A fixture with a visible solid plus INVISIBILITY-marked construction
curves imports as the solid only. The count of edges and wires not
owned by a face is pinned at 0. A drawing view of that import is
identical with and without the ``_hidden_line`` solids/shells/faces
filter (the filter stays as a backstop). Visible standalone
wireframe, not marked invisible, still imports.

No new public API. OCC 8.0+ only (``occ`` marker).
"""

from __future__ import annotations

import hashlib
import re
from pathlib import Path

import pytest

from kenforma.geometry.step_import import read_step_compound
from kenforma.part import Material, Part
from kenforma.units import UnitSystem, degree, mm


CONSTRUCTION_START = (100.0, 0.0, 0.0)
CONSTRUCTION_END = (200.0, 0.0, 0.0)

#: Acceptance pin: solid + hidden construction → no free edges / wires.
PINNED_FREE_EDGES_AND_WIRES = 0


def _part(name='imported'):
    return Part(
        units=UnitSystem(length=mm, angle=degree),
        name=name,
        material=Material.aluminum(),
    )


def _write_box_and_construction_edge(path: Path, *, hide_edge: bool) -> Path:
    """Box plus a far free edge; optionally stamp STEP INVISIBILITY."""
    from OCC.Core.BRepBuilderAPI import BRepBuilderAPI_MakeEdge
    from OCC.Core.BRepPrimAPI import BRepPrimAPI_MakeBox
    from OCC.Core.STEPControl import STEPControl_AsIs, STEPControl_Writer
    from OCC.Core.gp import gp_Pnt

    box = BRepPrimAPI_MakeBox(10.0, 10.0, 10.0).Solid()
    edge = BRepBuilderAPI_MakeEdge(
        gp_Pnt(*CONSTRUCTION_START), gp_Pnt(*CONSTRUCTION_END),
    ).Edge()
    writer = STEPControl_Writer()
    writer.Transfer(box, STEPControl_AsIs)
    writer.Transfer(edge, STEPControl_AsIs)
    writer.Write(str(path))
    if hide_edge:
        _ensure_invisibility(path)
    return path


def _ensure_invisibility(path: Path) -> None:
    """XDE-write visibility if the wrap emits it; else stamp the STEP text."""
    text = path.read_text(encoding='utf-8', errors='replace')
    if re.search(r'\bINVISIBILITY\s*\(', text):
        return
    if _try_xde_hidden_rewrite(path):
        text = path.read_text(encoding='utf-8', errors='replace')
        if re.search(r'\bINVISIBILITY\s*\(', text):
            return
    target = _construction_entity_id(text)
    path.write_text(_stamp_invisibility(text, target), encoding='utf-8')


def _try_xde_hidden_rewrite(path: Path) -> bool:
    """Rebuild the fixture through XDE SetVisibility / an invisible layer."""
    try:
        from OCC.Core.BRepBuilderAPI import BRepBuilderAPI_MakeEdge
        from OCC.Core.BRepPrimAPI import BRepPrimAPI_MakeBox
        from OCC.Core.IFSelect import IFSelect_RetDone
        from OCC.Core.STEPCAFControl import STEPCAFControl_Writer
        from OCC.Core.TDocStd import TDocStd_Document
        from OCC.Core.XCAFApp import XCAFApp_Application
        from OCC.Core.XCAFDoc import XCAFDoc_DocumentTool
        from OCC.Core.gp import gp_Pnt
    except Exception:
        return False
    try:
        app = XCAFApp_Application.GetApplication()
        doc = TDocStd_Document('MDTV-XCAF')
        app.NewDocument('MDTV-XCAF', doc)
        shape_tool = XCAFDoc_DocumentTool.ShapeTool(doc.Main())
        color_tool = XCAFDoc_DocumentTool.ColorTool(doc.Main())
        box = BRepPrimAPI_MakeBox(10.0, 10.0, 10.0).Solid()
        edge = BRepBuilderAPI_MakeEdge(
            gp_Pnt(*CONSTRUCTION_START), gp_Pnt(*CONSTRUCTION_END),
        ).Edge()
        shape_tool.AddShape(box, False)
        edge_label = shape_tool.AddShape(edge, False)
        setter = getattr(color_tool, 'SetVisibility', None)
        if callable(setter):
            setter(edge_label, False)
        layer_tool = getattr(XCAFDoc_DocumentTool, 'LayerTool', None)
        if callable(layer_tool):
            layers = layer_tool(doc.Main())
            add = getattr(layers, 'AddLayer', None)
            set_vis = getattr(layers, 'SetVisibility', None)
            set_layer = getattr(layers, 'SetLayer', None)
            if callable(add) and callable(set_vis):
                layer = add('construction')
                set_vis(layer, False)
                if callable(set_layer):
                    try:
                        set_layer(edge_label, layer)
                    except Exception:
                        try:
                            set_layer(edge, 'construction')
                        except Exception:
                            pass
        writer = STEPCAFControl_Writer()
        for name in ('SetColorMode', 'SetLayerMode'):
            flag = getattr(writer, name, None)
            if callable(flag):
                flag(True)
        if writer.Transfer(doc) is False:
            return False
        status = writer.Write(str(path))
        if status is False or int(status) != int(IFSelect_RetDone):
            return False
        return True
    except Exception:
        return False


def _construction_entity_id(text: str) -> int:
    curve_sets = re.findall(r'#(\d+)\s*=\s*GEOMETRIC_CURVE_SET\b', text)
    if curve_sets:
        return int(curve_sets[-1])
    point_id = _cartesian_point_id_near(text, CONSTRUCTION_START[0])
    if point_id is not None:
        for match in re.finditer(
                r'#(\d+)\s*=\s*EDGE_CURVE\s*\(([^;]+)\)', text):
            if f'#{point_id}' in match.group(2):
                return int(match.group(1))
        for match in re.finditer(
                r'#(\d+)\s*=\s*TRIMMED_CURVE\s*\(([^;]+)\)', text):
            if f'#{point_id}' in match.group(2):
                return int(match.group(1))
    edges = re.findall(r'#(\d+)\s*=\s*EDGE_CURVE\b', text)
    if edges:
        return int(edges[-1])
    trimmed = re.findall(r'#(\d+)\s*=\s*TRIMMED_CURVE\b', text)
    if trimmed:
        return int(trimmed[-1])
    raise AssertionError('no construction curve entity in STEP text')


def _cartesian_point_id_near(text: str, x: float):
    for match in re.finditer(
            r'#(\d+)\s*=\s*CARTESIAN_POINT\s*\(([^;]+)\)', text, re.I):
        blob = match.group(2)
        if _blob_has_coordinate(blob, x):
            return int(match.group(1))
    return None


def _blob_has_coordinate(blob: str, value: float) -> bool:
    if re.search(rf'\b{int(value)}(?:\.0*)?\b', blob):
        return True
    return re.search(r'1\.0*E\+0*2', blob, re.I) is not None and value == 100.0


def _stamp_invisibility(text: str, target_id: int) -> str:
    ids = [int(num) for num in re.findall(r'#(\d+)\s*=', text)]
    nxt = (max(ids) if ids else 0) + 1
    styled, assign, style, font, colour, layer, invis = range(nxt, nxt + 7)
    block = (
        f"#{styled}=STYLED_ITEM('',(#{assign}),#{target_id});\n"
        f"#{assign}=PRESENTATION_STYLE_ASSIGNMENT((#{style}));\n"
        f"#{style}=CURVE_STYLE('',#{font},POSITIVE_LENGTH_MEASURE(0.1),"
        f"#{colour});\n"
        f"#{font}=DRAUGHTING_PRE_DEFINED_CURVE_FONT('continuous');\n"
        f"#{colour}=COLOUR_RGB('',0.,0.,0.);\n"
        f"#{layer}=PRESENTATION_LAYER_ASSIGNMENT('construction',"
        f"'hidden',(#{target_id}));\n"
        f"#{invis}=INVISIBILITY((#{styled},#{layer}));\n"
    )
    idx = text.rfind('ENDSEC;')
    if idx < 0:
        raise AssertionError('STEP text has no ENDSEC to stamp')
    return text[:idx] + block + text[idx:]


def _count_free_edges_and_wires(shape) -> int:
    """Edges and wires not owned by a face — the #3224 pin."""
    from OCC.Core.TopAbs import TopAbs_EDGE, TopAbs_FACE, TopAbs_WIRE
    from OCC.Core.TopExp import TopExp_Explorer
    from OCC.Core.TopTools import TopTools_IndexedMapOfShape

    wires = TopTools_IndexedMapOfShape()
    walk = TopExp_Explorer(shape, TopAbs_WIRE, TopAbs_FACE)
    while walk.More():
        wires.Add(walk.Current())
        walk.Next()
    edges = TopTools_IndexedMapOfShape()
    walk = TopExp_Explorer(shape, TopAbs_EDGE, TopAbs_FACE)
    while walk.More():
        edges.Add(walk.Current())
        walk.Next()
    return int(wires.Size()) + int(edges.Size())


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


def _evaluate_compound(part):
    from kenforma.export.step import FeatureEvaluator

    compound, shapes = FeatureEvaluator(part).evaluate()
    assert shapes, 'import_step produced no solid'
    return compound


def _sorted_hlr_coords(data) -> tuple:
    points = []
    for polyline in (
        data.visible_sharp
        + data.visible_smooth
        + data.visible_outline
        + data.hidden_sharp
        + data.hidden_smooth
    ):
        for x, y in polyline:
            points.append((round(float(x), 6), round(float(y), 6)))
    points.sort()
    return tuple(points)


def _coord_digest(points: tuple) -> str:
    return hashlib.sha256(repr(points).encode('utf-8')).hexdigest()


def _hlr_on(part, compound, look_dir, *, apply_faces_filter: bool):
    from kenforma.drawing.view._hidden_line import (
        _extract_and_bind,
        _faces_only_compound,
        _index_faces,
        _run_hlr,
    )

    source = _faces_only_compound(compound) if apply_faces_filter else compound
    face_pairs, assignments = _index_faces(part, compound)
    hlr_to_shape, projector = _run_hlr(source, look_dir)
    return _extract_and_bind(
        hlr_to_shape,
        face_pairs=face_pairs,
        projector=projector,
        edge_samples=32,
        look_dir=look_dir,
        assignments=assignments,
    )


class TestStampInvisibilityText:
    def test_stamp_writes_invisibility_and_layer(self):
        sample = (
            "ISO-10303-21;\nHEADER;\nENDSEC;\nDATA;\n"
            "#10=EDGE_CURVE('',#11,#12,#13,.T.);\n"
            "ENDSEC;\nEND-ISO-10303-21;\n"
        )
        stamped = _stamp_invisibility(sample, 10)
        assert 'INVISIBILITY' in stamped
        assert 'PRESENTATION_LAYER_ASSIGNMENT' in stamped
        assert '#10' in stamped
        assert stamped.count('ENDSEC;') == 2


@pytest.mark.occ
class TestStepImportHonoursInvisibility:
    @pytest.fixture(autouse=True)
    def _occ(self):
        pytest.importorskip(
            'OCC.Core',
            reason='pythonocc-core required for STEP INVISIBILITY import',
        )

    def test_hidden_construction_does_not_enter_the_model(self, tmp_path):
        fixture = _write_box_and_construction_edge(
            tmp_path / 'hidden_wire.step', hide_edge=True)
        text = fixture.read_text(encoding='utf-8', errors='replace')
        assert re.search(r'\bINVISIBILITY\s*\(', text)

        shape, n_roots = read_step_compound(fixture)
        assert n_roots >= 1
        assert _solid_count(shape) == 1
        assert _count_free_edges_and_wires(shape) == PINNED_FREE_EDGES_AND_WIRES

        part = _part()
        part.import_step(fixture, name='Housing')
        imported = _evaluate_compound(part)
        assert _solid_count(imported) == 1
        assert _count_free_edges_and_wires(imported) == PINNED_FREE_EDGES_AND_WIRES
        planes = [
            face.identifier for face in part.named_faces()
            if face.identifier.startswith('Housing.plane_')
        ]
        assert len(planes) == 6

    def test_visible_standalone_wireframe_still_imports(self, tmp_path):
        fixture = _write_box_and_construction_edge(
            tmp_path / 'visible_wire.step', hide_edge=False)
        text = fixture.read_text(encoding='utf-8', errors='replace')
        assert not re.search(r'\bINVISIBILITY\s*\(', text)

        shape, _n_roots = read_step_compound(fixture)
        assert _solid_count(shape) == 1
        free = _count_free_edges_and_wires(shape)
        assert free >= 1

        part = _part()
        part.import_step(fixture, name='Housing')
        imported = _evaluate_compound(part)
        assert _count_free_edges_and_wires(imported) == free

    def test_drawing_matches_with_and_without_faces_filter(self, tmp_path):
        from kenforma.drawing.view.orthographic import PROJECTION_DIRECTIONS

        fixture = _write_box_and_construction_edge(
            tmp_path / 'hidden_hlr.step', hide_edge=True)
        part = _part()
        part.import_step(fixture, name='Housing')
        compound = _evaluate_compound(part)
        assert _count_free_edges_and_wires(compound) == PINNED_FREE_EDGES_AND_WIRES

        look = PROJECTION_DIRECTIONS['front']
        filtered = _hlr_on(part, compound, look, apply_faces_filter=True)
        raw = _hlr_on(part, compound, look, apply_faces_filter=False)
        assert filtered.n_polylines() > 0
        assert raw.n_polylines() == filtered.n_polylines()
        assert _coord_digest(_sorted_hlr_coords(raw)) == (
            _coord_digest(_sorted_hlr_coords(filtered))
        )

    def test_box_without_invisibility_is_unchanged(self, tmp_path):
        from OCC.Core.BRepPrimAPI import BRepPrimAPI_MakeBox
        from OCC.Core.STEPControl import STEPControl_AsIs, STEPControl_Writer

        path = tmp_path / 'box_only.step'
        writer = STEPControl_Writer()
        writer.Transfer(
            BRepPrimAPI_MakeBox(10.0, 10.0, 10.0).Solid(),
            STEPControl_AsIs,
        )
        writer.Write(str(path))
        shape, n_roots = read_step_compound(path)
        assert n_roots == 1
        assert _solid_count(shape) == 1
        assert _count_free_edges_and_wires(shape) == 0

    @pytest.mark.parametrize(
        'filename,face_count',
        [
            ('nist_ctc_01_asme1_rd.stp', 139),
            ('nist_ctc_03_asme1_rc.stp', 139),
            ('nist_ftc_06_asme1_rd.stp', 144),
        ],
    )
    def test_nist_related_wireframe_stays_in_the_model(
            self, filename, face_count):
        """INVISIBILITY on NIST PMI layers must not strip the B-rep."""
        from kenforma.geometry.step_import import iter_faces

        path = (
            Path(__file__).parent / 'data' / 'step_corpus' / filename
        )
        if not path.is_file():
            pytest.skip(f'{filename} is not in the corpus')
        shape, _n_roots = read_step_compound(path)
        assert _solid_count(shape) == 1
        assert len(iter_faces(shape)) == face_count
        assert _count_free_edges_and_wires(shape) > 0
