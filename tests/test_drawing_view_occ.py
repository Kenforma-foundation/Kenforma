"""
tests/test_drawing_view_occ.py
===============================
End-to-end OCC tests for the HLR pipeline (Phase D2 Commits 3 + 3.5).

These tests require pythonocc-core. They run on Andrew's local
conda+pythonocc 7.9.3 environment but skip in CI / sandboxes that
don't have OCC installed.

Coverage:
1. ``project_part`` runs end-to-end on the four D1-validated shipped
   parts (bracket, coffee_mug, pipe_reducer, b165_flange).
2. The output HiddenLineData has non-degenerate polylines in
   the expected categories.
3. Bounding boxes are sensible (positive area, reasonable
   magnitude relative to part nominal dimensions).
4. Face binding (Commit 3.5) populates non-empty ``face_to_polylines``
   on every shipped part, and ``ViewPoint.resolve()`` returns a
   point inside the visible bbox.

Each part gets one projection for now (top view). D3 will add
multi-projection coverage. Each test is independent of the others
so a failure on one part doesn't cascade.
"""

from __future__ import annotations

from pathlib import Path

import pytest


pytestmark = pytest.mark.occ

# Skip the entire module if OCC isn't available
pytest.importorskip('OCC.Core', reason='pythonocc-core required for HLR tests')


from kenforma.drawing.view import OrthographicView, HiddenLineData
from kenforma.drawing.view._hidden_line import project_part
from kenforma.units import execute_kenforma_source


# ── Fixtures ──────────────────────────────────────────────────────────────────

REPO_ROOT = Path(__file__).parent.parent


def _load_part(name: str):
    """Execute a .kenforma file and return its Part."""
    source = (REPO_ROOT / 'examples' / f'{name}.kenforma').read_text(encoding='utf-8')
    ns = execute_kenforma_source(source)
    part = ns.get('part')
    assert part is not None, f'{name}.kenforma did not define a part variable'
    return part


# Each shipped part + the projection axis to use for testing. The
# four D1-validated parts from spike 2.
SHIPPED_PARTS = [
    ('bracket',      'top',   (0.0, 0.0, -1.0)),
    ('coffee_mug',   'front', (0.0, -1.0, 0.0)),
    ('pipe_reducer', 'right', (1.0, 0.0,  0.0)),
    ('b165_flange',  'top',   (0.0, 0.0, -1.0)),
]


@pytest.mark.parametrize('part_name,view_name,look_dir', SHIPPED_PARTS)
class TestProjectPartEndToEnd:
    """End-to-end HLR projection on each shipped part."""

    def test_returns_hidden_line_data(self, part_name, view_name, look_dir):
        part = _load_part(part_name)
        data = project_part(part, look_dir)
        assert isinstance(data, HiddenLineData)

    def test_produces_at_least_one_visible_polyline(
        self, part_name, view_name, look_dir,
    ):
        # A solid 3D part viewed orthographically must produce SOME
        # visible edges. A zero result means HLR failed or the part
        # is degenerate.
        part = _load_part(part_name)
        data = project_part(part, look_dir)
        n_vis = (len(data.visible_sharp) + len(data.visible_smooth)
                 + len(data.visible_outline))
        assert n_vis > 0, (
            f'{part_name} {view_name}: HLR produced no visible polylines. '
            f'HiddenLineData={data.n_polylines()} total polylines.'
        )

    def test_bbox_has_positive_area(
        self, part_name, view_name, look_dir,
    ):
        part = _load_part(part_name)
        data = project_part(part, look_dir)
        assert data.bbox is not None, (
            f'{part_name} {view_name}: bbox is None, meaning no visible '
            f'polylines. HLR likely failed.'
        )
        xmin, ymin, xmax, ymax = data.bbox
        assert xmax > xmin, f'bbox has zero/negative width: {data.bbox}'
        assert ymax > ymin, f'bbox has zero/negative height: {data.bbox}'

    def test_polylines_have_at_least_two_points(
        self, part_name, view_name, look_dir,
    ):
        # A degenerate polyline (single point) means edge discretization
        # broke. Spike 2 used 32 samples per edge; production matches.
        part = _load_part(part_name)
        data = project_part(part, look_dir)
        for category in ('visible_sharp', 'visible_smooth', 'visible_outline'):
            for polyline in getattr(data, category):
                assert len(polyline) >= 2, (
                    f'{part_name}: degenerate polyline in {category}'
                )


class TestOrthographicViewEndToEnd:
    """OrthographicView's hidden_line_data() property triggers HLR
    lazily, caches the result, and feeds endpoint() resolution."""

    def test_lazy_hlr_then_cached(self):
        part = _load_part('bracket')
        v = OrthographicView(part=part, projection='top', pos=(0, 0))
        assert v._hidden_line_data is None    # not yet computed
        data1 = v.hidden_line_data()
        assert v._hidden_line_data is data1    # cached
        data2 = v.hidden_line_data()
        assert data2 is data1                  # same object, no recompute

    def test_endpoint_resolves_against_real_geometry(self):
        # Per the R1 resolution in Commit 3.5: face binding must
        # populate for shipped parts. This test asserts non-empty
        # face_to_polylines and that resolution lands inside the
        # visible bbox.
        part = _load_part('bracket')
        v = OrthographicView(part=part, projection='top', pos=(0, 0))
        data = v.hidden_line_data()

        assert data.face_to_polylines, (
            'face_to_polylines is empty — face binding (Commit 3.5) '
            'didn\'t populate. Either HLRBRep_HLRToShape per-shape '
            'overloads aren\'t wired in this pythonocc build, or the '
            'face_registry positional pairing diverged.'
        )

        # Pick any bound face and verify it resolves to a point inside
        # the visible bbox.
        face = next(iter(data.face_to_polylines))
        vp = v.endpoint(face, at='centroid')
        x, y = vp.resolve()
        xmin, ymin, xmax, ymax = data.bbox
        # 1 mm slop for the centroid potentially sitting just outside
        # the bbox of one face's polylines when other faces extend it.
        assert xmin - 1 <= x <= xmax + 1, f'centroid x={x} outside bbox {data.bbox}'
        assert ymin - 1 <= y <= ymax + 1, f'centroid y={y} outside bbox {data.bbox}'

    def test_face_binding_covers_meaningful_fraction(self):
        # Not every face binds — silhouette-only faces, degenerate
        # cases, post-split provenance. But "most" faces on a simple
        # part like bracket should bind. If face binding goes to zero
        # or near-zero, that's regression we want to catch.
        part = _load_part('bracket')
        v = OrthographicView(part=part, projection='top', pos=(0, 0))
        data = v.hidden_line_data()

        n_bound_faces = len(data.face_to_polylines)
        assert n_bound_faces >= 3, (
            f'Only {n_bound_faces} faces bound to projected polylines on '
            f'bracket/top — expected at least 3. Bracket has 11 total '
            f'faces and a top projection should see most of them.'
        )

    @pytest.mark.parametrize('part_name,view_name,look_dir', SHIPPED_PARTS)
    def test_face_binding_works_on_every_shipped_part(
        self, part_name, view_name, look_dir,
    ):
        # The win condition for Commit 3.5: face binding produces
        # non-empty results on every shipped part, not just bracket.
        part = _load_part(part_name)
        v = OrthographicView(
            part=part, projection=view_name, pos=(0, 0),
            look_dir=look_dir,
        )
        data = v.hidden_line_data()
        assert data.face_to_polylines, (
            f'{part_name} {view_name}: face_to_polylines is empty. '
            f'Commit 3.5\'s face-binding strategy needs review for this '
            f'part. Run with -v to see the HLR pipeline output for triage.'
        )
