"""
tests/test_drawing_annotation_gdt_occ.py
========================================
Phase D5.3 on real geometry — ``ViewFace`` resolution and feature
control frame rendering against an OCC part.

The pure-Python half (``test_drawing_annotation_gdt_anchor.py``) proves
the anchoring rules and the frame arithmetic. This file proves the one
thing a stub cannot: that the two resolution paths behave on a B-rep
the way the design says they will.

What it is actually watching for
--------------------------------
The design doc rates "``ViewFace`` inherits the anchor problem" as
*certain*, and says to treat any new anchor type as guilty until it has
been tested against an edge-on face and a back-facing one. It is
certain because this seat has now lost annotations to it three times:

  - PR #16 — four bracket auto-dim intents anchored on faces that go
    edge-on in their view, silently skipped.
  - PR #23 — ``NamedFace.edges`` returned [] for every face on every
    real part, because ``propagate_all`` dropped the registry's part
    back-reference. The fallback these tests rely on did not work in
    production at all.
  - PR #29 — ``coffee_mug.kendraw`` shipped for months with its only
    dimension missing: ``Handle.bottom`` had been consumed by the union
    with the mug body and was not in the B-rep.

So the three cases below are not hypotheticals dressed up as tests.
They are the three shapes that failure has actually taken, and each one
is pinned against a face on a real part where it genuinely occurs:

  - ``Boss1.top`` in the top view      — visible, resolves through HLR.
  - ``Boss1.side_3`` in the top view   — edge-on, resolves through edges.
  - ``Boss1.bottom`` in the top view   — back-facing, resolves through edges.
  - ``Slot1.bottom`` in any view        — consumed by the cut, resolves
                                          through neither, and must be a
                                          recorded skip rather than a
                                          silent loss or a dead render.

Marked ``occ``: every test builds a part and runs the HLR pipeline.
"""

from __future__ import annotations

import pytest

from kenforma.drawing.view._hidden_line import _occ_available

pytestmark = [
    pytest.mark.occ,
    pytest.mark.skipif(
        not _occ_available(),
        reason='pythonocc-core not available; ViewFace OCC paths skipped.',
    ),
]


# ── Imports past skipif ───────────────────────────────────────────────────────

from kenforma.drawing import Drawing, OrthographicView, Sheet      # noqa: E402
from kenforma.drawing.annotation import (                          # noqa: E402
    BilateralTol,
    Characteristic,
    DatumReference,
    DiametralDimension,
    FeatureControlFrame,
    Modifier,
    ToleranceZone,
)
from kenforma.drawing.backend import get_backend                   # noqa: E402
from kenforma.drawing.backend._backend_base import AnchorUnresolved  # noqa: E402
from kenforma.drawing.view.orthographic import (                   # noqa: E402
    FACE_REGION_FROM_EDGES,
    FACE_REGION_FROM_POLYLINES,
    UnboundFaceError,
)

# The plate-with-hole fixture, shared with the radial OCC tests rather
# than rebuilt here: its docstring records two construction details the
# face binder is sensitive to, and a second copy would drift from them.
from tests.test_drawing_annotation_radial_occ import (              # noqa: E402
    _make_plate_with_hole,
)


# ── Fixtures ──────────────────────────────────────────────────────────────────

@pytest.fixture(scope='module')
def plate():
    """One plate for the whole module — the part build and each view's
    HLR run are the expensive part, and nothing here mutates it.

    A, B and C are declared because D5.1 made the frame's render-time
    datum check live: it stands down only while no part in the drawing
    can answer "which letters are declared", and this part now can.
    Two tests here used to cite A/B/C on a part that declared nothing
    and rendered anyway; they are now recorded skips, correctly, and
    the fixture carries the reference frame a real drawing would have.

    The letters follow the bracket's, per design doc §10 answer 1 —
    A the mounting plane, B and C the two locating flanks.
    """
    part = _make_plate_with_hole(with_absent_face=True)
    part.named_face('Boss1.bottom').as_datum('A')
    part.named_face('Boss1.side_3').as_datum('B')
    part.named_face('Boss1.side_0').as_datum('C')
    return part


def _top_view(plate) -> OrthographicView:
    return OrthographicView(part=plate, projection='top', pos=(150.0, 150.0))


def _drawing(plate, view, *annotations) -> Drawing:
    d = Drawing(sheet=Sheet.B())
    d.views.append(view)
    d.annotations.extend(annotations)
    return d


def _render(drawing, tmp_path, name='out.svg', **kw):
    backend = get_backend('svg')
    out = tmp_path / name
    backend.render(drawing, out, **kw)
    return backend, out


# ── Resolution against a real B-rep ───────────────────────────────────────────

class TestViewFaceOnRealGeometry:

    def test_a_visible_face_resolves_through_hlr(self, plate):
        view = _top_view(plate)
        region = view.face(plate.named_face('Boss1.top')).resolve()
        assert region.source == FACE_REGION_FROM_POLYLINES
        # 40×40 plate, so the projected top face is 40 mm on a side.
        xmin, ymin, xmax, ymax = region.bbox
        assert xmax - xmin == pytest.approx(40.0, abs=0.01)
        assert ymax - ymin == pytest.approx(40.0, abs=0.01)

    def test_an_edge_on_face_resolves_through_its_edges(self, plate):
        # Boss1.side_3 is a side wall: parallel to the top view's look
        # direction, so it projects to a line and HLR gives it no
        # polylines at all. This is the PR #16 failure, and before D5.3
        # it was the end of the road for an anchor.
        view = _top_view(plate)
        face = plate.named_face('Boss1.side_3')
        assert face not in view.hidden_line_data().face_to_polylines

        region = view.face(face).resolve()
        assert region.source == FACE_REGION_FROM_EDGES
        xmin, ymin, xmax, ymax = region.bbox
        # It really is a line: zero extent across, full 40 mm along.
        assert xmax - xmin == pytest.approx(0.0, abs=0.01)
        assert ymax - ymin == pytest.approx(40.0, abs=0.01)

    def test_a_back_facing_face_resolves_through_its_edges(self, plate):
        # Boss1.bottom faces away from a top camera. No view of the
        # part from above can see it, so "try another projection" is
        # not an answer — the fallback is.
        view = _top_view(plate)
        face = plate.named_face('Boss1.bottom')
        assert face not in view.hidden_line_data().face_to_polylines

        region = view.face(face).resolve()
        assert region.source == FACE_REGION_FROM_EDGES
        # The underside of the plate has the same footprint as the top,
        # which is the check that the fallback found the right face and
        # not merely *a* set of points.
        top = view.face(plate.named_face('Boss1.top')).resolve()
        assert region.bbox == pytest.approx(top.bbox, abs=0.01)

    def test_a_consumed_face_resolves_through_neither(self, plate):
        # Slot1.bottom is the cut's inner cap: the through-hole opens
        # both ends, so the face is not in the B-rep and has no edges.
        # The coffee-mug shape of the failure (PR #29). Nothing can fix
        # this at the anchor layer, and the error says so rather than
        # implying a different view would help.
        view = _top_view(plate)
        face = plate.named_face('Slot1.bottom')
        assert face.edges == []
        with pytest.raises(UnboundFaceError) as exc:
            view.face(face).resolve()
        assert 'Slot1.bottom' in str(exc.value)
        assert 'NamedEdges' in str(exc.value)

    def test_the_attach_point_lands_inside_the_face(self, plate):
        view = _top_view(plate)
        region = view.face(plate.named_face('Boss1.top')).resolve()
        ax, ay = view.face(plate.named_face('Boss1.top')).attach_point()
        xmin, ymin, xmax, ymax = region.bbox
        assert xmin <= ax <= xmax
        assert ymin <= ay <= ymax

    def test_resolution_is_stable_across_calls(self, plate):
        # A git-native tool cannot have the same drawing export
        # differently twice.
        view = _top_view(plate)
        face = plate.named_face('Boss1.side_3')
        assert view.face(face).resolve() == view.face(face).resolve()


# ── Frames on a real drawing ──────────────────────────────────────────────────

class TestFrameRendersOnRealGeometry:

    def test_flatness_by_leader_to_a_visible_surface(self, plate, tmp_path):
        # D5-2 form 2. A form tolerance, so no datums — which is also
        # what keeps this test independent of D5.1's datum table.
        view = _top_view(plate)
        frame = FeatureControlFrame(
            characteristic=Characteristic.FLATNESS,
            zone=ToleranceZone(0.05),
            applies_to=view.face(plate.named_face('Boss1.top')),
            pos=(240.0, 200.0),
        )
        backend, out = _render(_drawing(plate, view, frame), tmp_path)

        assert backend.skipped == []
        svg = out.read_text(encoding='utf-8')
        assert '<g class="feature-control-frame"' in svg
        assert '<desc>|FLT|0.050|</desc>' in svg
        assert '<polygon points=' in svg              # the leader arrowhead

    def test_the_leader_points_at_the_face_on_the_sheet(self, plate):
        from kenforma.drawing.annotation.gdt import _anchor_frame

        view = _top_view(plate)
        vf = view.face(plate.named_face('Boss1.top'))
        frame = FeatureControlFrame(
            characteristic=Characteristic.FLATNESS,
            zone=ToleranceZone(0.05), applies_to=vf, pos=(240.0, 200.0),
        )
        geom = _anchor_frame(frame, _drawing(plate, view, frame),
                             ascii_only=False)
        _, tip = geom.leader
        # Not the view position any more: since STATUS §4 item 21 the
        # leader lands on the face's outline, on the side the frame is
        # on. The frame is up and to the right of the view, so the tip
        # is too — and it is not the centre.
        assert tip == pytest.approx(vf.attach_on_sheet((240.0, 200.0)),
                                    abs=1e-6)
        assert tip[0] > view.pos[0] and tip[1] > view.pos[1]
        assert tip != pytest.approx(view.pos, abs=0.01)

    def test_a_frame_on_an_edge_on_face_renders(self, plate, tmp_path):
        # The headline of D5.3. Before the fallback this anchor
        # resolved to nothing and the frame was dropped with the sheet
        # still reporting success — the exact silent loss the drawings
        # sweep was written to catch.
        view = _top_view(plate)
        frame = FeatureControlFrame(
            characteristic=Characteristic.PERPENDICULARITY,
            zone=ToleranceZone(0.1),
            datums=(DatumReference('A'),),
            applies_to=view.face(plate.named_face('Boss1.side_3')),
            pos=(250.0, 120.0),
        )
        backend, out = _render(_drawing(plate, view, frame), tmp_path)

        assert backend.skipped == []
        assert '<desc>|PERP|0.100|A|</desc>' in out.read_text(encoding='utf-8')

    def test_position_beneath_a_real_diametral_dimension(self, plate,
                                                         tmp_path):
        # D5-2 form 1, on the feature of size it qualifies: the hole's
        # ⌀ callout with a position tolerance under it.
        view = _top_view(plate)
        hole = DiametralDimension(
            circle=view.circle(plate.named_face('Cut1.wall')),
            pos=(230.0, 185.0), tolerance=BilateralTol(0.025),
        )
        frame = FeatureControlFrame(
            characteristic=Characteristic.POSITION,
            zone=ToleranceZone(0.1, diametral=True, modifier=Modifier.MMC),
            datums=(DatumReference('A'), DatumReference('B', Modifier.MMC),
                    DatumReference('C')),
            applies_to=hole,
        )
        backend, out = _render(_drawing(plate, view, hole, frame), tmp_path)

        assert backend.skipped == []
        svg = out.read_text(encoding='utf-8')
        assert '<desc>|POS|D0.100(M)|A|B(M)|C|</desc>' in svg
        # Inherited placement: no leader, and the frame sits below the
        # dimension it hangs off.
        assert '<g class="feature-control-frame"' in svg
        from kenforma.drawing.annotation.gdt import _anchor_frame
        geom = _anchor_frame(frame, _drawing(plate, view, hole, frame),
                             ascii_only=False)
        assert geom.leader is None
        assert geom.origin[1] + geom.height < hole.pos[1]

    def test_a_frame_on_a_consumed_face_is_a_recorded_skip(self, plate,
                                                           tmp_path):
        # PR #29's contract on the new anchor type: the sheet still
        # renders, the loss is logged, recorded, and left in the file.
        view = _top_view(plate)
        frame = FeatureControlFrame(
            characteristic=Characteristic.FLATNESS,
            zone=ToleranceZone(0.05),
            applies_to=view.face(plate.named_face('Slot1.bottom')),
            pos=(240.0, 200.0),
        )
        backend, out = _render(_drawing(plate, view, frame), tmp_path)

        assert out.is_file()
        assert len(backend.skipped) == 1
        assert backend.skipped[0].annotation_type == 'FeatureControlFrame'
        assert 'Slot1.bottom' in backend.skipped[0].reason
        assert '<!-- skipped FeatureControlFrame' in out.read_text(encoding='utf-8')

    def test_strict_mode_raises_on_the_same_frame(self, plate, tmp_path):
        view = _top_view(plate)
        frame = FeatureControlFrame(
            characteristic=Characteristic.FLATNESS,
            zone=ToleranceZone(0.05),
            applies_to=view.face(plate.named_face('Slot1.bottom')),
            pos=(240.0, 200.0),
        )
        backend = get_backend('svg')
        with pytest.raises((UnboundFaceError, AnchorUnresolved)):
            backend.render(_drawing(plate, view, frame),
                           tmp_path / 'strict.svg', strict=True)
        assert len(backend.skipped) == 1

    def test_one_bad_frame_does_not_cost_the_good_one(self, plate, tmp_path):
        # The reason the skip is per-annotation: a drawing with one
        # unresolvable anchor still ships every other annotation.
        view = _top_view(plate)
        good = FeatureControlFrame(
            characteristic=Characteristic.FLATNESS,
            zone=ToleranceZone(0.05),
            applies_to=view.face(plate.named_face('Boss1.top')),
            pos=(240.0, 200.0),
        )
        bad = FeatureControlFrame(
            characteristic=Characteristic.CYLINDRICITY,
            zone=ToleranceZone(0.02),
            applies_to=view.face(plate.named_face('Slot1.bottom')),
            pos=(240.0, 160.0),
        )
        backend, out = _render(_drawing(plate, view, good, bad), tmp_path)

        assert len(backend.skipped) == 1
        assert '<desc>|FLT|0.050|</desc>' in out.read_text(encoding='utf-8')

    def test_export_is_byte_identical_across_runs(self, plate, tmp_path):
        view = _top_view(plate)
        frame = FeatureControlFrame(
            characteristic=Characteristic.FLATNESS,
            zone=ToleranceZone(0.05),
            applies_to=view.face(plate.named_face('Boss1.top')),
            pos=(240.0, 200.0),
        )
        _, first = _render(_drawing(plate, view, frame), tmp_path, 'a.svg')
        _, second = _render(_drawing(plate, view, frame), tmp_path, 'b.svg')
        assert first.read_text(encoding='utf-8') == second.read_text(encoding='utf-8')
