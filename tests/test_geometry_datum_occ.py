"""
tests/test_geometry_datum_occ.py
================================
Phase D5.1 on real geometry — deriving a datum's kind from the surface.

Everything else about datums is pure arithmetic over the feature tree
and lives in ``test_geometry_datum.py``. One thing is not: what a face
*establishes*. A planar datum feature establishes a plane, a
cylindrical or conical one establishes an **axis**, a spherical one a
point — and that is a question about the B-rep surface, which needs
OCC to answer.

It matters downstream rather than being decoration. A position
tolerance referencing a cylindrical datum is measured from that
cylinder's axis, not from its surface; D5.4's datum feature symbol
attaches differently for an axis than for a plane. Getting it from the
geometry rather than from the author is what stops a drawing and its
model disagreeing about it.

Also here: the whole chain on the bracket's real reference frame, since
that is what D5.8 will ship and PR #42 pinned the three faces for.

Marked ``occ``: every test evaluates a part to a B-rep.
"""

from __future__ import annotations

import pytest

from kenforma.drawing.view._hidden_line import _occ_available

pytestmark = [
    pytest.mark.occ,
    pytest.mark.skipif(
        not _occ_available(),
        reason='pythonocc-core not available; datum kind derivation skipped.',
    ),
]


# ── Imports past skipif ───────────────────────────────────────────────────────

from kenforma.geometry._suspension import (                          # noqa: E402
    SuspendedAnnotationWarning,
)
from kenforma.geometry.datum import (                                # noqa: E402
    DATUM_KIND_AXIS,
    DATUM_KIND_PLANE,
    derive_datum_kind,
)

# The plate-with-hole fixture, shared rather than rebuilt: its docstring
# records two construction details the face binder is sensitive to.
from tests.test_drawing_annotation_radial_occ import (                # noqa: E402
    _make_plate_with_hole,
)


@pytest.fixture(scope='module')
def plate():
    """One plate for the module — the part build and the OCC evaluation
    are the expensive part, and only the last test mutates, on a copy."""
    return _make_plate_with_hole(with_absent_face=True)


# ── Kind derivation ───────────────────────────────────────────────────────────

class TestDeriveDatumKind:

    def test_a_planar_face_establishes_a_plane(self, plate):
        assert derive_datum_kind(plate.named_face('Boss1.top')) == \
            DATUM_KIND_PLANE

    def test_a_cylindrical_face_establishes_an_axis(self, plate):
        # Cut1.wall is the through-hole's bore. A position tolerance to
        # it is measured from its axis, so 'plane' would be wrong in a
        # way that reads as fine.
        assert derive_datum_kind(plate.named_face('Cut1.wall')) == \
            DATUM_KIND_AXIS

    def test_as_datum_derives_it_without_being_told(self, plate):
        part = _make_plate_with_hole(with_absent_face=True)
        part.named_face('Cut1.wall').as_datum('B')
        assert part.datums['B'].kind == DATUM_KIND_AXIS

    def test_an_explicit_kind_still_wins(self, plate):
        # The author knows something the surface does not — a bore used
        # as a locating plane, say.
        part = _make_plate_with_hole(with_absent_face=True)
        part.named_face('Cut1.wall').as_datum('B', kind=DATUM_KIND_PLANE)
        assert part.datums['B'].kind == DATUM_KIND_PLANE

    def test_an_unbindable_face_falls_back_to_plane(self, plate):
        # Slot1.bottom is the cut's inner cap — the through-hole opens
        # both ends, so it is not in the B-rep and cannot bind. Falling
        # back beats raising: the datum table is not where that failure
        # should surface, and validate_datum_table will speak to it.
        assert derive_datum_kind(plate.named_face('Slot1.bottom')) == \
            DATUM_KIND_PLANE

    def test_derivation_is_stable(self, plate):
        face = plate.named_face('Cut1.wall')
        assert derive_datum_kind(face) == derive_datum_kind(face)


# ── The bracket's reference frame, end to end ─────────────────────────────────

class TestReferenceFrameOnARealPart:

    def test_three_datums_declare_and_read_back(self):
        # A = Boss1.bottom, B = Boss1.side_3, C = Boss1.side_0 — the
        # design doc's §10 answer 1, and the faces PR #42 pinned.
        part = _make_plate_with_hole(with_absent_face=True)
        part.named_face('Boss1.bottom').as_datum('A')
        part.named_face('Boss1.side_3').as_datum('B')
        part.named_face('Boss1.side_0').as_datum('C')

        assert sorted(part.datums) == ['A', 'B', 'C']
        assert part.datum('A').face_id == 'Boss1.bottom'
        assert all(d.kind == DATUM_KIND_PLANE for d in part.datums.values())

    def test_the_faces_still_bind_after_declaring(self):
        # Declaring a datum evaluates the part to derive the kind, which
        # caches an OCC compound on the registry. Nothing downstream may
        # be disturbed by that.
        part = _make_plate_with_hole(with_absent_face=True)
        part.named_face('Boss1.bottom').as_datum('A')
        assert part.named_face('Boss1.bottom')._matched_occ_face() is not None
        assert len(part.named_face('Boss1.bottom').edges) > 0

    def test_a_declared_datum_survives_the_cut_that_follows_it(self):
        # The registry is rebuilt from scratch when Cut1 registers.
        part = _make_plate_with_hole(with_absent_face=True)
        part.named_face('Boss1.bottom').as_datum('A')
        assert part.datums['A'].face_id == 'Boss1.bottom'
        assert part.named_face('Boss1.bottom').datum.letter == 'A'

    def test_suppressing_the_boss_suspends_rather_than_dropping(self):
        # It used to refuse. Andrew's decision of 2026-09-08 made this
        # a suspension instead — suppression is a reversible edit and
        # the datum is waiting for a toggle, not dangling — and what
        # keeps that safe is that a *release* refuses while it is
        # suspended (``tests/test_drawing_suspended_release.py``).
        # Dropping it silently is still what must never happen, and
        # that is what this asserts on a real OCC part.
        part = _make_plate_with_hole(with_absent_face=True)
        part.named_face('Boss1.bottom').as_datum('A')

        with pytest.warns(SuspendedAnnotationWarning, match='Datum A'):
            part.suppress(part.get_feature('Boss1'))

        assert part.datums['A'].face_id == 'Boss1.bottom'
        assert part.suspended_datums['A'].feature == 'Boss1'

        part.unsuppress(part.get_feature('Boss1'))
        assert part.suspended_annotations == ()
        assert part.named_face('Boss1.bottom').datum.letter == 'A'


# ── The frame's render-time check, on a real drawing ──────────────────────────

def test_a_frame_citing_an_undeclared_datum_is_skipped_on_a_real_render(
        tmp_path):
    """D5.3's check stood down because no part could answer. D5.1 makes
    the part answer, so a frame citing a letter nobody declared is now a
    recorded skip on a real render rather than silently drawn."""
    from kenforma.drawing import Drawing, OrthographicView, Sheet
    from kenforma.drawing.annotation import (
        Characteristic, DatumReference, FeatureControlFrame, ToleranceZone,
    )
    from kenforma.drawing.backend import get_backend

    part = _make_plate_with_hole(with_absent_face=True)
    part.named_face('Boss1.bottom').as_datum('A')

    view = OrthographicView(part=part, projection='top', pos=(150.0, 150.0))
    drawing = Drawing(sheet=Sheet.B())
    drawing.views.append(view)
    drawing.annotations.append(FeatureControlFrame(
        characteristic=Characteristic.PERPENDICULARITY,
        zone=ToleranceZone(0.1),
        datums=(DatumReference('A'),),
        applies_to=view.face(part.named_face('Boss1.side_3')),
        pos=(250.0, 120.0),
    ))
    drawing.annotations.append(FeatureControlFrame(
        characteristic=Characteristic.PERPENDICULARITY,
        zone=ToleranceZone(0.1),
        datums=(DatumReference('D'),),
        applies_to=view.face(part.named_face('Boss1.side_3')),
        pos=(250.0, 90.0),
    ))

    backend = get_backend('svg')
    out = tmp_path / 'frames.svg'
    backend.render(drawing, out)

    # The declared one drew; the undeclared one is a recorded skip.
    svg = out.read_text(encoding='utf-8')
    assert '<desc>|PERP|0.100|A|</desc>' in svg
    assert '<desc>|PERP|0.100|D|</desc>' not in svg
    assert len(backend.skipped) == 1
    assert 'datum D' in backend.skipped[0].reason
