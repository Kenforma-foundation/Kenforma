"""
tests/test_step_drawing_view_12d.py
===================================
Backlog 12d — a headless STEP import produces a drawing view.

12a (#2510) is the licence-clean NIST corpus and manifest.
This file takes each readable ``tests/data/step_corpus/`` entry
through ``Part.import_step`` and the existing drawing API that
native parts already use: ``OrthographicView(part, projection=...)``
registered on a ``Drawing``, then ``view.hidden_line_data()``.

Front, top, and iso are the same named views a ``.kendraw``
constructs (see ``drawings/bracket.kendraw`` and
``kenforma.drawing.view.orthographic.PROJECTION_DIRECTIONS``).
No new public API. No writer or file-format change.

For each readable file and each of those three projections:

- the view builds
- hidden-line output has visible edges (count > 0)
- views whose solid hides an edge also have hidden edges (count > 0)
- the view's 2D bbox matches the projection of the body's
  vertices and edges (see the bbox note below)
- two fresh views produce the same edge count and the same
  sorted-coordinate digest

``Drawing.export(..., backend='svg')`` is the existing headless
export path. One smoke writes a non-empty SVG under ``tmp_path``.

Bbox note
---------
The body box is ``BRepBndLib.AddOptimal`` (not ``Add``). ``Add``
over-bounds curved geometry: ``nist_ftc_11_asme1_rb.stp`` is a
disc of radius 31.5 mm, but ``Add`` reports ±34.095
(31.5 / cos 22.5°). ``AddOptimal`` recovers ±31.5.

On the analytic files (plane / cylinder / cone only) the HLR
visible bbox equals the 2D box of every vertex plus 65 samples
per edge, projected through the same HLR projector. OCC measured
about 1e-14 mm; the test uses 1e-9 relative plus a tiny absolute
floor. ``nist_ctc_01_asme1_rd.stp`` iso is the one analytic
exception: a hidden vertex at (-400, 225, 0) sits 12 mm above
the visible silhouette, so xmin / ymin / xmax still match the
vertex/edge box and ymax is only an upper bound.

HLR and these exact references drop free construction wires,
edges and vertices — the invisible ``GEOMETRIC_CURVE_SET``
content NIST files carry. ``_evaluate_compound`` uses the same
``_faces_only_compound`` filter drawing views use, so the
vertex/edge box is the solid, not the construction envelope.

``nist_ftc_11_asme1_rb.stp`` is a disc (2 plane + 2 cylinder +
2 torus), not a plate missing its box corners. With
``AddOptimal`` its front and top views use the same exact
component check against the projected optimal box. Its iso
view has a torus silhouette past the edge samples; the check
there is a lower bound against the vertex/edge box and an
upper bound against the projected AddOptimal box, both with
slack ``1e-4 × diagonal``.

HLR runs in worker processes so the file stays under 60 s.
The OCC class is marked ``occ``. Manifest-shape checks do not
import OpenCASCADE and are unmarked so the default tier runs
them.
"""

from __future__ import annotations

import hashlib
import json
import os
from concurrent.futures import ProcessPoolExecutor
from multiprocessing import get_context
from pathlib import Path

import pytest

from kenforma.geometry.step_import import hash_step_bytes
from kenforma.part import Material, Part
from kenforma.units import UnitSystem, degree, mm


CORPUS = Path(__file__).parent / 'data' / 'step_corpus'
MANIFEST_PATH = CORPUS / 'manifest.json'
FEATURE_NAME = 'Imported'

PROJECTIONS = ('front', 'top', 'iso')

#: Plane / cylinder / cone only. HLR bbox == vertex/edge projection
#: on every view except ctc_01 iso (a hidden vertex sticks out).
_ANALYTIC_FILES = {
    'nist_ctc_01_asme1_rd.stp',
    'nist_ctc_03_asme1_rc.stp',
    'nist_ftc_06_asme1_rd.stp',
    'nist_ftc_09_asme1_rd.stp',
    'nist_ctc_01_asme1_ap242-e1.stp',
}

#: Hidden vertex on this iso view sits outside the visible silhouette.
_ANALYTIC_ISO_HIDDEN_VERTEX = 'nist_ctc_01_asme1_rd.stp'

DISC_FILE = 'nist_ftc_11_asme1_rb.stp'
SMOKE_FILE = DISC_FILE

#: Vertex + per-edge samples. OCC's 12d review used 65.
_EDGE_SAMPLES = 65

#: Exact HLR-vs-vertex/edge match. OCC measured ~1e-14 mm;
#: 1e-12 was tight near 0.0, so the floor is 1e-9 mm.
EXACT_REL = 1e-9
EXACT_ABS_FLOOR = 1e-9

#: Residual ``AddOptimal`` gap (~1e-7 mm) on the disc's axis views.
ADDOPT_ABS_FLOOR = 1e-6

#: Iso of the disc: HLR chords sit inside the torus arc.
ISO_ARC_SLACK_PER_DIAGONAL = 1e-4


def _manifest() -> dict:
    return json.loads(MANIFEST_PATH.read_text(encoding='utf-8'))


def _entries() -> list[dict]:
    return _manifest()['files']


def _ok_entries() -> list[dict]:
    return [entry for entry in _entries() if entry['status'] == 'ok']


def _ids(entry: dict) -> str:
    return entry['file']


def _make_part(name='imported'):
    return Part(
        units=UnitSystem(length=mm, angle=degree),
        name=name,
        material=Material.aluminum(),
    )


def _n_visible(data) -> int:
    return (
        len(data.visible_sharp)
        + len(data.visible_smooth)
        + len(data.visible_outline)
    )


def _n_hidden(data) -> int:
    return len(data.hidden_sharp) + len(data.hidden_smooth)


def _sorted_coords(data) -> tuple:
    """All HLR sample points, sorted, for a determinism digest."""
    points = []
    for polyline in (
        data.visible_sharp
        + data.visible_smooth
        + data.visible_outline
        + data.hidden_sharp
        + data.hidden_smooth
    ):
        for x, y in polyline:
            points.append((float(x), float(y)))
    points.sort()
    return tuple(points)


def _coord_digest(points: tuple) -> str:
    blob = repr(points).encode('utf-8')
    return hashlib.sha256(blob).hexdigest()


def _evaluate_compound(part):
    from kenforma.export.step import FeatureEvaluator
    from kenforma.drawing.view._hidden_line import _faces_only_compound

    compound, shapes = FeatureEvaluator(part).evaluate()
    assert shapes, 'import_step produced no solid for HLR'
    return _faces_only_compound(compound)


def _body_bbox_mm(compound) -> tuple[float, ...]:
    """OCC AABB via ``AddOptimal``, millimetres (HLR units)."""
    from OCC.Core.BRepBndLib import brepbndlib
    from OCC.Core.Bnd import Bnd_Box

    box = Bnd_Box()
    brepbndlib.AddOptimal(compound, box, False, False)
    assert not box.IsVoid()
    return tuple(float(v) for v in box.Get())


def _project_aabb(bbox_mm, projector) -> tuple[float, float, float, float]:
    """Project the eight AABB corners through the view's HLR projector."""
    from OCC.Core.gp import gp_Pnt

    from kenforma.drawing.view._hidden_line import _project_point

    x0, y0, z0, x1, y1, z1 = bbox_mm
    xs, ys = [], []
    for x in (x0, x1):
        for y in (y0, y1):
            for z in (z0, z1):
                px, py = _project_point(projector, gp_Pnt(x, y, z))
                xs.append(px)
                ys.append(py)
    return (min(xs), min(ys), max(xs), max(ys))


def _project_vertices_and_edges(compound, projector):
    """2D AABB of every vertex and 65 samples on every edge."""
    from OCC.Core.BRep import BRep_Tool
    from OCC.Core.BRepAdaptor import BRepAdaptor_Curve
    from OCC.Core.TopAbs import TopAbs_EDGE, TopAbs_VERTEX
    from OCC.Core.TopExp import TopExp_Explorer
    from OCC.Core.TopTools import TopTools_IndexedMapOfShape
    from OCC.Core.TopoDS import topods

    from kenforma.drawing.view._hidden_line import _project_point

    xs, ys = [], []
    verts = TopTools_IndexedMapOfShape()
    walk = TopExp_Explorer(compound, TopAbs_VERTEX)
    while walk.More():
        verts.Add(walk.Current())
        walk.Next()
    for i in range(1, verts.Size() + 1):
        pnt = BRep_Tool.Pnt(topods.Vertex(verts.FindKey(i)))
        px, py = _project_point(projector, pnt)
        xs.append(px)
        ys.append(py)

    edges = TopTools_IndexedMapOfShape()
    walk = TopExp_Explorer(compound, TopAbs_EDGE)
    while walk.More():
        edges.Add(walk.Current())
        walk.Next()
    for i in range(1, edges.Size() + 1):
        edge = topods.Edge(edges.FindKey(i))
        curve = BRepAdaptor_Curve(edge)
        u0 = curve.FirstParameter()
        u1 = curve.LastParameter()
        if abs(u1 - u0) < 1e-18:
            continue
        for k in range(_EDGE_SAMPLES):
            u = u0 + (u1 - u0) * k / (_EDGE_SAMPLES - 1)
            pnt = curve.Value(u)
            px, py = _project_point(projector, pnt)
            xs.append(px)
            ys.append(py)
    assert xs, 'imported solid had no projectable vertices or edges'
    return (min(xs), min(ys), max(xs), max(ys))


def _part_diagonal(box) -> float:
    x0, y0, z0, x1, y1, z1 = box
    return ((x1 - x0) ** 2 + (y1 - y0) ** 2 + (z1 - z0) ** 2) ** 0.5


def _close_exact(actual: float, expected: float) -> bool:
    """1e-9 relative plus a 1e-9 mm absolute floor."""
    scale = max(abs(actual), abs(expected))
    return abs(actual - expected) <= max(EXACT_REL * scale, EXACT_ABS_FLOOR)


def _close_addopt(actual: float, expected: float) -> bool:
    """Exact check against a projected ``AddOptimal`` box."""
    scale = max(abs(actual), abs(expected))
    return abs(actual - expected) <= max(EXACT_REL * scale, ADDOPT_ABS_FLOOR)


def _contains_lower(hlr, ref, slack: float) -> bool:
    """``hlr`` covers ``ref`` (HLR ⊇ vertex/edge), with arc slack."""
    return (
        hlr[0] <= ref[0] + slack
        and hlr[1] <= ref[1] + slack
        and hlr[2] >= ref[2] - slack
        and hlr[3] >= ref[3] - slack
    )


def _snapshot_view(data, compound, body_bbox, projector) -> dict:
    points = _sorted_coords(data)
    return {
        'n_visible': _n_visible(data),
        'n_hidden': _n_hidden(data),
        'n_polylines': data.n_polylines(),
        'digest': _coord_digest(points),
        'hlr_bbox': None if data.bbox is None else tuple(float(v) for v in data.bbox),
        'vertex_edge': _project_vertices_and_edges(compound, projector),
        'projected_optimal': _project_aabb(body_bbox, projector),
    }


def _project_one(job: dict) -> dict:
    """Import one corpus file and project front / top / iso twice."""
    from kenforma.drawing import (
        Drawing,
        DrawingMetadata,
        OrthographicView,
        Sheet,
    )

    source = Path(job['source'])
    part = _make_part(source.stem)
    part.import_step(source, name=FEATURE_NAME)
    compound = _evaluate_compound(part)
    body_bbox = _body_bbox_mm(compound)
    diagonal = _part_diagonal(body_bbox)

    views = {}
    for projection in PROJECTIONS:
        first = OrthographicView(part=part, projection=projection, pos=(0.0, 0.0))
        second = OrthographicView(part=part, projection=projection, pos=(0.0, 0.0))
        data_a = first.hidden_line_data()
        data_b = second.hidden_line_data()
        views[projection] = {
            'a': _snapshot_view(data_a, compound, body_bbox, first.projector()),
            'b': _snapshot_view(data_b, compound, body_bbox, second.projector()),
        }

    export = None
    if job.get('export_svg'):
        drawing = Drawing(
            sheet=Sheet.A(scale='1:2'),
            metadata=DrawingMetadata(title=source.stem),
        )
        drawing.view(
            OrthographicView(part=part, projection='front', pos=(80.0, 60.0)),
        )
        written = drawing.export(Path(job['export_svg']), backend='svg')
        export = {
            'path': str(written),
            'size': written.stat().st_size,
        }

    return {
        'file': job['file'],
        'body_bbox': body_bbox,
        'diagonal': diagonal,
        'views': views,
        'export': export,
    }


def _cases():
    for entry in _ok_entries():
        for projection in PROJECTIONS:
            yield entry, projection


def _case_id(pair) -> str:
    entry, projection = pair
    return f'{entry["file"]}::{projection}'


def _view_has_hidden_geometry(filename: str, projection: str) -> bool:
    """A face-on disc has no hidden edges; every other corpus view does."""
    return not (filename == DISC_FILE and projection == 'top')


# ── Manifest (no OpenCASCADE) ────────────────────────────────────────────────


class TestStepDrawingViewManifest:
    """The 12d view list is the 12a readable corpus, nothing else.

    Unmarked so the default (non-occ) tier still checks the manifest.
    """

    def test_ok_entries_are_the_readable_corpus(self):
        listed = [_ids(entry) for entry in _ok_entries()]
        assert listed
        assert len(listed) == len(set(listed))
        for name in listed:
            path = CORPUS / name
            assert path.is_file()
            assert hash_step_bytes(path.read_bytes()).startswith('sha256:')
        unread = [
            entry['file'] for entry in _entries()
            if entry['status'] != 'ok'
        ]
        assert unread
        assert set(listed).isdisjoint(unread)

    def test_projections_are_the_native_named_views(self):
        from kenforma.drawing.view.orthographic import PROJECTION_DIRECTIONS

        assert set(PROJECTIONS) <= set(PROJECTION_DIRECTIONS)


# ── OCC: import → OrthographicView per readable file ─────────────────────────


@pytest.fixture(scope='module')
def corpus_views(tmp_path_factory):
    """Import and HLR-project every readable corpus file.

    Each file runs in its own process so the six HLR pairs overlap.
    Snapshots are plain dicts so the parent does not re-project.
    """
    pytest.importorskip(
        'OCC.Core',
        reason='pythonocc-core required for STEP drawing-view 12d',
    )
    out = tmp_path_factory.mktemp('step_12d')
    jobs = []
    for entry in _ok_entries():
        source = CORPUS / entry['file']
        job = {
            'file': entry['file'],
            'source': str(source),
        }
        if entry['file'] == SMOKE_FILE:
            job['export_svg'] = str(out / f'{source.stem}.svg')
        jobs.append(job)
    workers = min(len(jobs), os.cpu_count() or 2)
    with ProcessPoolExecutor(
        max_workers=workers,
        mp_context=get_context('spawn'),
    ) as pool:
        rows = list(pool.map(_project_one, jobs))
    views = {}
    for row in rows:
        views[row['file']] = row
    return views


@pytest.mark.occ
class TestImportedStepDrawingView:
    @pytest.fixture(autouse=True)
    def _occ(self):
        pytest.importorskip(
            'OCC.Core',
            reason='pythonocc-core required for STEP drawing-view 12d',
        )

    @pytest.mark.parametrize('pair', list(_cases()), ids=_case_id)
    def test_view_builds_visible_bbox_and_digest(self, corpus_views, pair):
        entry, projection = pair
        row = corpus_views[entry['file']]
        snap_a = row['views'][projection]['a']
        snap_b = row['views'][projection]['b']

        assert snap_a['n_visible'] > 0, (
            f"{entry['file']} {projection}: no visible HLR edges"
        )
        if _view_has_hidden_geometry(entry['file'], projection):
            assert snap_a['n_hidden'] > 0, (
                f"{entry['file']} {projection}: no hidden HLR edges "
                f'(drop-hidden mutant would pass)'
            )
        else:
            assert snap_a['n_hidden'] == 0

        assert snap_a['hlr_bbox'] is not None
        xmin, ymin, xmax, ymax = snap_a['hlr_bbox']
        assert xmax > xmin
        assert ymax > ymin

        hlr = snap_a['hlr_bbox']
        vertex_edge = snap_a['vertex_edge']
        optimal = snap_a['projected_optimal']
        filename = entry['file']

        if filename == DISC_FILE and projection == 'iso':
            # Disc iso: torus silhouette past the edge samples. HLR
            # must still cover the vertex/edge box and stay inside
            # the projected AddOptimal box; chords may sit inside
            # the true arc by 1e-4 × diagonal.
            slack = ISO_ARC_SLACK_PER_DIAGONAL * row['diagonal']
            assert _contains_lower(hlr, vertex_edge, slack), (
                f"{filename} {projection}: HLR bbox {hlr} does not "
                f'cover the vertex/edge projection {vertex_edge} '
                f'(arc slack {slack})'
            )
            assert _contains_lower(optimal, hlr, slack), (
                f"{filename} {projection}: HLR bbox {hlr} is not "
                f'contained in the projected AddOptimal box {optimal} '
                f'(arc slack {slack})'
            )
        elif filename == DISC_FILE:
            # Disc front/top: AddOptimal is ±31.5, and HLR matches
            # that projected box. (Add over-bounded to ±34.095.)
            for actual, expected in zip(hlr, optimal):
                assert _close_addopt(actual, expected), (
                    f"{filename} {projection}: HLR bbox component "
                    f'{actual} != projected AddOptimal {expected} '
                    f'(rtol {EXACT_REL}, floor {ADDOPT_ABS_FLOOR})'
                )
        elif (
            filename == _ANALYTIC_ISO_HIDDEN_VERTEX
            and projection == 'iso'
        ):
            # Hidden vertex (-400, 225, 0) sits above the visible
            # iso silhouette. The other three sides still match.
            for actual, expected, side in zip(
                hlr, vertex_edge, ('xmin', 'ymin', 'xmax', 'ymax'),
            ):
                if side == 'ymax':
                    assert actual <= expected + EXACT_ABS_FLOOR, (
                        f"{filename} {projection}: HLR ymax {actual} "
                        f'exceeds vertex/edge {expected}'
                    )
                    continue
                assert _close_exact(actual, expected), (
                    f"{filename} {projection}: HLR {side} {actual} "
                    f'!= vertex/edge {expected} (rtol {EXACT_REL})'
                )
        else:
            # Analytic files: HLR bbox == vertex/edge projection.
            for actual, expected in zip(hlr, vertex_edge):
                assert _close_exact(actual, expected), (
                    f"{filename} {projection}: HLR bbox component "
                    f'{actual} != vertex/edge {expected} '
                    f'(rtol {EXACT_REL}, floor {EXACT_ABS_FLOOR})'
                )

        assert snap_a['n_polylines'] == snap_b['n_polylines'], (
            f"{entry['file']} {projection}: polyline count "
            f"{snap_a['n_polylines']} != {snap_b['n_polylines']}"
        )
        assert snap_a['n_visible'] == snap_b['n_visible']
        assert snap_a['n_hidden'] == snap_b['n_hidden']
        assert snap_a['digest'] == snap_b['digest'], (
            f"{entry['file']} {projection}: HLR digest moved between "
            f'two builds'
        )

    def test_svg_export_writes_nonempty_file(self, corpus_views):
        """Existing ``Drawing.export(backend='svg')`` on an imported body."""
        row = corpus_views[SMOKE_FILE]
        assert row['export'] is not None
        path = Path(row['export']['path'])
        assert path.is_file()
        assert row['export']['size'] > 0
        assert path.stat().st_size == row['export']['size']
        text = path.read_text(encoding='utf-8')
        assert '<svg' in text


# ── OCC: imported construction wireframe is not a drawing edge ───────────────


WIREFRAME_CTC_01 = 'nist_ctc_01_asme1_rd.stp'
WIREFRAME_CTC_03 = 'nist_ctc_03_asme1_rc.stp'
WIREFRAME_FTC_06 = 'nist_ftc_06_asme1_rd.stp'

#: Measured at this head from a solids-only HLR of
#: nist_ctc_01_asme1_rd.stp front; not a specification value.
#: Construction envelope of the same view is ~1170 mm.
_CTC_01_SOLID_FRONT_WIDTH_MM = 800.0
_CTC_01_FRONT_WIDTH_ABS = 1.0

NATIVE_EXAMPLE = Path(__file__).parent.parent / 'examples' / 'filleted_block.kenforma'


def _import_corpus_part(filename: str):
    part = _make_part(Path(filename).stem)
    part.import_step(CORPUS / filename, name=FEATURE_NAME)
    return part


def _raw_compound(part):
    from kenforma.export.step import FeatureEvaluator

    compound, shapes = FeatureEvaluator(part).evaluate()
    assert shapes, 'import_step produced no solid for HLR'
    return compound


def _solids_only_compound(compound):
    """Independent solids-only reference: not ``_faces_only_compound``."""
    from OCC.Core.BRep import BRep_Builder
    from OCC.Core.TopAbs import TopAbs_SOLID
    from OCC.Core.TopExp import TopExp_Explorer
    from OCC.Core.TopoDS import TopoDS_Compound, topods

    builder = BRep_Builder()
    solids = TopoDS_Compound()
    builder.MakeCompound(solids)
    walk = TopExp_Explorer(compound, TopAbs_SOLID)
    found = False
    while walk.More():
        builder.Add(solids, topods.Solid(walk.Current()))
        found = True
        walk.Next()
    assert found, 'imported STEP had no solid for the solid-only reference'
    return solids


def _project_look(part, look_dir, compound=None):
    from kenforma.drawing.view._hidden_line import _project_compound, project_part

    if compound is None:
        return project_part(part, look_dir)
    return _project_compound(part, compound, look_dir)


def _assembly_solids_only_front_width(assembly) -> float:
    """Independent solids-only assembly HLR width; not the drawing filter."""
    from OCC.Core.BRep import BRep_Builder
    from OCC.Core.BRepBuilderAPI import BRepBuilderAPI_Transform
    from OCC.Core.TopoDS import TopoDS_Compound

    from kenforma.drawing.view.assembly import _gp_trsf, transform_in_mm
    from kenforma.drawing.view._hidden_line import _extract_and_bind, _run_hlr
    from kenforma.drawing.view.orthographic import PROJECTION_DIRECTIONS
    from kenforma.export.step import FeatureEvaluator

    builder = BRep_Builder()
    whole = TopoDS_Compound()
    builder.MakeCompound(whole)
    for instance in assembly.instances:
        compound, shapes = FeatureEvaluator(instance.part).evaluate()
        assert shapes, f'{instance.name!r} produced no solid for HLR'
        solids = _solids_only_compound(compound)
        pose = transform_in_mm(instance.transform)
        xform = BRepBuilderAPI_Transform(solids, _gp_trsf(pose), True)
        builder.Add(whole, xform.Shape())

    look = PROJECTION_DIRECTIONS['front']
    hlr_to_shape, projector = _run_hlr(whole, look)
    data = _extract_and_bind(
        hlr_to_shape,
        face_pairs=[],
        projector=projector,
        edge_samples=32,
        look_dir=look,
    )
    assert data.bbox is not None
    return data.bbox[2] - data.bbox[0]


@pytest.mark.occ
class TestImportedStepDrawingDropsConstructionWireframe:
    """#2864: drawing HLR projects faces-bearing content only."""

    @pytest.fixture(autouse=True)
    def _occ(self):
        pytest.importorskip(
            'OCC.Core',
            reason='pythonocc-core required for STEP drawing-view wireframe',
        )

    def test_faces_only_compound_is_identity_when_nothing_to_drop(self):
        from kenforma.drawing.view._hidden_line import _faces_only_compound
        from kenforma.units import execute_kenforma_source

        part = execute_kenforma_source(NATIVE_EXAMPLE.read_text(encoding='utf-8'))['part']
        compound = _raw_compound(part)
        assert _faces_only_compound(compound) is compound

    def test_faces_only_compound_drops_a_free_edge(self):
        from OCC.Core.BRep import BRep_Builder
        from OCC.Core.BRepBuilderAPI import BRepBuilderAPI_MakeEdge
        from OCC.Core.BRepPrimAPI import BRepPrimAPI_MakeBox
        from OCC.Core.TopAbs import TopAbs_EDGE, TopAbs_SOLID, TopAbs_WIRE
        from OCC.Core.TopExp import TopExp_Explorer
        from OCC.Core.TopoDS import TopoDS_Compound
        from OCC.Core.gp import gp_Pnt

        from kenforma.drawing.view._hidden_line import _faces_only_compound

        box = BRepPrimAPI_MakeBox(10.0, 10.0, 10.0).Solid()
        edge = BRepBuilderAPI_MakeEdge(
            gp_Pnt(100.0, 0.0, 0.0), gp_Pnt(200.0, 0.0, 0.0),
        ).Edge()
        builder = BRep_Builder()
        mixed = TopoDS_Compound()
        builder.MakeCompound(mixed)
        builder.Add(mixed, box)
        builder.Add(mixed, edge)

        assert TopExp_Explorer(mixed, TopAbs_EDGE, TopAbs_WIRE).More()
        filtered = _faces_only_compound(mixed)
        assert filtered is not mixed
        assert TopExp_Explorer(filtered, TopAbs_SOLID).More()
        assert not TopExp_Explorer(filtered, TopAbs_EDGE, TopAbs_WIRE).More()

    def test_faces_only_compound_keeps_a_curve_only_compound(self):
        """Free curves and no solid/shell/face: keep the original."""
        from OCC.Core.BRep import BRep_Builder
        from OCC.Core.BRepBuilderAPI import BRepBuilderAPI_MakeEdge
        from OCC.Core.TopoDS import TopoDS_Compound
        from OCC.Core.gp import gp_Pnt

        from kenforma.drawing.view._hidden_line import _faces_only_compound

        edge = BRepBuilderAPI_MakeEdge(
            gp_Pnt(0.0, 0.0, 0.0), gp_Pnt(10.0, 0.0, 0.0),
        ).Edge()
        builder = BRep_Builder()
        curves = TopoDS_Compound()
        builder.MakeCompound(curves)
        builder.Add(curves, edge)

        assert _faces_only_compound(curves) is curves

    def test_assembly_front_width_matches_solids_only_with_ctc_01(self):
        """A 2-part assembly with ctc_01 construction wires matches solids."""
        from kenforma.assembly import Assembly, PartInstance
        from kenforma.drawing import AssemblyView
        from kenforma.units import execute_kenforma_source

        imported = _import_corpus_part(WIREFRAME_CTC_01)
        native = execute_kenforma_source(NATIVE_EXAMPLE.read_text(encoding='utf-8'))['part']
        assembly = Assembly(
            name='wireframe_asm', units=UnitSystem(length=mm, angle=degree),
        )
        assembly._instances.append(PartInstance(
            'imported', Path(WIREFRAME_CTC_01), imported, assembly._units,
        ))
        assembly._instances.append(PartInstance(
            'block', NATIVE_EXAMPLE, native, assembly._units,
        ))

        view = AssemblyView(assembly=assembly, projection='front', pos=(0.0, 0.0))
        data = view.hidden_line_data()
        assert data.bbox is not None
        width = data.bbox[2] - data.bbox[0]
        solid_width = _assembly_solids_only_front_width(assembly)
        assert width == pytest.approx(solid_width, abs=_CTC_01_FRONT_WIDTH_ABS)

    def test_ctc_01_front_width_matches_the_solid(self):
        from kenforma.drawing import OrthographicView
        from kenforma.drawing.view.orthographic import PROJECTION_DIRECTIONS

        part = _import_corpus_part(WIREFRAME_CTC_01)
        view = OrthographicView(part=part, projection='front', pos=(0.0, 0.0))
        data = view.hidden_line_data()
        assert data.bbox is not None
        width = data.bbox[2] - data.bbox[0]

        look = PROJECTION_DIRECTIONS['front']
        solid = _project_look(
            part, look, compound=_solids_only_compound(_raw_compound(part)),
        )
        assert solid.bbox is not None
        solid_width = solid.bbox[2] - solid.bbox[0]
        assert width == pytest.approx(solid_width, abs=_CTC_01_FRONT_WIDTH_ABS)
        assert width == pytest.approx(
            _CTC_01_SOLID_FRONT_WIDTH_MM, abs=_CTC_01_FRONT_WIDTH_ABS,
        )

    @pytest.mark.parametrize(
        'filename',
        [WIREFRAME_CTC_03, WIREFRAME_FTC_06],
        ids=lambda name: name,
    )
    def test_polyline_count_matches_solids_only_reference(self, filename):
        from kenforma.drawing import OrthographicView
        from kenforma.drawing.view.orthographic import PROJECTION_DIRECTIONS

        part = _import_corpus_part(filename)
        view = OrthographicView(part=part, projection='front', pos=(0.0, 0.0))
        drawn = view.hidden_line_data().n_polylines()
        look = PROJECTION_DIRECTIONS['front']
        solid = _project_look(
            part, look, compound=_solids_only_compound(_raw_compound(part)),
        )
        assert drawn == solid.n_polylines()
        assert drawn > 0
