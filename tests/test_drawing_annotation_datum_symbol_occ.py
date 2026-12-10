"""
tests/test_drawing_annotation_datum_symbol_occ.py
=================================================
Phase D5.4 on real geometry — datum symbols against a declared part.

The pure-Python half proves the geometry and the two agreement rules
against stub parts. This proves the thing a stub cannot: that the rules
line up with what ``Part.datums`` actually holds after D5.1, on faces
that really exist, in a view that really projects.

The agreement check is the point
--------------------------------
``DatumFeatureSymbol`` is the only annotation in the drawing package
that can contradict the model rather than merely fail to resolve. A
frame citing datum A asks a question; a symbol *placing* datum A gives
an answer, and if it gives a different answer than
``part.named_face(...).as_datum('A')`` did, the drawing and the model
disagree about where the reference frame starts — with every tolerance
measured from A landing in the wrong place while reading as correct.

So the interesting tests here are the two contradictions, on real
faces: the letter nobody declared, and the right letter on the wrong
face.

Marked ``occ``: every test builds a part and runs the HLR pipeline.
"""

from __future__ import annotations

import pytest

from kenforma.drawing.view._hidden_line import _occ_available

pytestmark = [
    pytest.mark.occ,
    pytest.mark.skipif(
        not _occ_available(),
        reason='pythonocc-core not available; datum symbol OCC paths skipped.',
    ),
]


# ── Imports past skipif ───────────────────────────────────────────────────────

from kenforma.drawing import Drawing, OrthographicView, Sheet         # noqa: E402
from kenforma.drawing.annotation import (                             # noqa: E402
    DatumFeatureSymbol,
    DatumTarget,
)
from kenforma.drawing.annotation.datum_symbol import (                # noqa: E402
    DATUM_TRIANGLE_HEIGHT_MM,
    compute_datum_symbol_geometry,
)
from kenforma.drawing.backend import get_backend                      # noqa: E402
from kenforma.drawing.backend._backend_base import AnchorUnresolved   # noqa: E402
from kenforma.drawing.view.orthographic import UnboundFaceError       # noqa: E402

from tests.test_drawing_annotation_radial_occ import (                # noqa: E402
    _make_plate_with_hole,
)


# ── Fixtures ──────────────────────────────────────────────────────────────────

def _declared_plate():
    """A plate whose reference frame is declared on the part.

    A = Boss1.bottom (the mounting plane), B = Boss1.side_3,
    C = Boss1.side_0 — the bracket's, per design doc §10 answer 1.
    """
    part = _make_plate_with_hole(with_absent_face=True)
    part.named_face('Boss1.bottom').as_datum('A')
    part.named_face('Boss1.side_3').as_datum('B')
    part.named_face('Boss1.side_0').as_datum('C')
    return part


@pytest.fixture(scope='module')
def plate():
    return _declared_plate()


def _view(part) -> OrthographicView:
    return OrthographicView(part=part, projection='top', pos=(150.0, 150.0))


def _drawing(view, *annotations) -> Drawing:
    d = Drawing(sheet=Sheet.B())
    d.views.append(view)
    d.annotations.extend(annotations)
    return d


def _render(drawing, tmp_path, name='out.svg', **kw):
    backend = get_backend('svg')
    out = tmp_path / name
    backend.render(drawing, out, **kw)
    return backend, out


# ── Symbols on real, declared faces ───────────────────────────────────────────

class TestSymbolsOnRealGeometry:

    def test_a_symbol_on_its_declared_face_renders(self, plate, tmp_path):
        view = _view(plate)
        symbol = DatumFeatureSymbol(
            datum='A',
            applies_to=view.face(plate.named_face('Boss1.bottom')),
            pos=(230.0, 190.0),
        )
        backend, out = _render(_drawing(view, symbol), tmp_path)

        assert backend.skipped == []
        assert '<desc>[A]</desc>' in out.read_text(encoding='utf-8')

    def test_a_symbol_on_an_edge_on_declared_face_renders(self, plate,
                                                          tmp_path):
        # B is Boss1.side_3, which goes edge-on in the top view and has
        # no projected polylines. D5.3's NamedEdge fallback is what
        # makes the anchor resolve; a datum symbol needs it just as
        # much as a frame does, and a datum on a flank is ordinary.
        view = _view(plate)
        face = plate.named_face('Boss1.side_3')
        assert face not in view.hidden_line_data().face_to_polylines

        symbol = DatumFeatureSymbol(datum='B', applies_to=view.face(face),
                                    pos=(240.0, 120.0))
        backend, out = _render(_drawing(view, symbol), tmp_path)

        assert backend.skipped == []
        assert '<desc>[B]</desc>' in out.read_text(encoding='utf-8')

    def test_the_triangle_sits_on_the_projected_face(self, plate):
        view = _view(plate)
        vf = view.face(plate.named_face('Boss1.bottom'))
        symbol = DatumFeatureSymbol(datum='A', applies_to=vf,
                                    pos=(230.0, 190.0))
        geom = compute_datum_symbol_geometry(symbol, _drawing(view, symbol))

        # The base midpoint is exactly the face's attachment on the
        # sheet, and the apex is one triangle-height further along.
        # `attach_on_sheet` and not `attach_point()`: since STATUS §4
        # item 21 the attachment depends on where the symbol sits, so a
        # comparison against the no-argument default would be comparing
        # the drawn result to a rule nothing uses.
        assert geom.attach_point == pytest.approx(
            vf.attach_on_sheet((230.0, 190.0)), abs=1e-6)
        import math
        assert math.dist(geom.attach_point, geom.triangle[2]) == \
            pytest.approx(DATUM_TRIANGLE_HEIGHT_MM)

    def test_a_target_renders_on_a_real_face(self, plate, tmp_path):
        view = _view(plate)
        target = DatumTarget(
            datum='A', index=1, area=6.0,
            applies_to=view.face(plate.named_face('Boss1.bottom')),
            pos=(250.0, 200.0),
        )
        backend, out = _render(_drawing(view, target), tmp_path)

        assert backend.skipped == []
        assert '<desc>(A1 ⌀6.000)</desc>' in out.read_text(encoding='utf-8')
    def test_a_symbol_on_a_consumed_face_is_a_recorded_skip(self, plate,
                                                            tmp_path):
        # Slot1.bottom is not in the B-rep. The letter check passes only
        # because the face is not declared — so this fails at the
        # anchor, and must still cost the sheet nothing.
        view = _view(plate)
        symbol = DatumFeatureSymbol(
            datum='A',
            applies_to=view.face(plate.named_face('Slot1.bottom')),
            pos=(230.0, 190.0),
        )
        backend, out = _render(_drawing(view, symbol), tmp_path)

        assert out.is_file()
        assert len(backend.skipped) == 1
        assert 'Slot1.bottom' in backend.skipped[0].reason
        assert '<!-- skipped DatumFeatureSymbol' in out.read_text(encoding='utf-8')

    def test_strict_mode_raises_on_the_same_symbol(self, plate, tmp_path):
        view = _view(plate)
        symbol = DatumFeatureSymbol(
            datum='A',
            applies_to=view.face(plate.named_face('Slot1.bottom')),
            pos=(230.0, 190.0),
        )
        backend = get_backend('svg')
        with pytest.raises((UnboundFaceError, AnchorUnresolved)):
            backend.render(_drawing(view, symbol), tmp_path / 's.svg',
                           strict=True)
        assert len(backend.skipped) == 1


# ── The drawing may not contradict the model ──────────────────────────────────

class TestContradictionsAreRefused:

    def test_a_letter_the_part_never_declared(self, plate, tmp_path):
        view = _view(plate)
        symbol = DatumFeatureSymbol(
            datum='D',
            applies_to=view.face(plate.named_face('Boss1.top')),
            pos=(230.0, 190.0),
        )
        backend, out = _render(_drawing(view, symbol), tmp_path)

        assert len(backend.skipped) == 1
        reason = backend.skipped[0].reason
        assert 'datum D' in reason
        assert 'Declared: A, B, C' in reason
        assert '<desc>[D]</desc>' not in out.read_text(encoding='utf-8')

    def test_the_right_letter_on_the_wrong_face(self, plate, tmp_path):
        # The failure this check exists for. The part says A is
        # Boss1.bottom; the sheet would say A is Boss1.top. Both read
        # as authoritative, and every tolerance to A lands elsewhere.
        view = _view(plate)
        symbol = DatumFeatureSymbol(
            datum='A',
            applies_to=view.face(plate.named_face('Boss1.top')),
            pos=(230.0, 190.0),
        )
        backend, out = _render(_drawing(view, symbol), tmp_path)

        assert len(backend.skipped) == 1
        reason = backend.skipped[0].reason
        assert 'Boss1.top' in reason
        assert 'Boss1.bottom' in reason
        assert 'disagree' in reason
        assert '<desc>[A]</desc>' not in out.read_text(encoding='utf-8')

    def test_a_target_on_the_wrong_face_is_refused_too(self, plate,
                                                       tmp_path):
        view = _view(plate)
        target = DatumTarget(
            datum='A', index=1,
            applies_to=view.face(plate.named_face('Boss1.top')),
            pos=(230.0, 190.0),
        )
        backend, _ = _render(_drawing(view, target), tmp_path)
        assert len(backend.skipped) == 1
        assert 'disagree' in backend.skipped[0].reason

    def test_one_contradiction_does_not_cost_the_correct_symbols(
            self, plate, tmp_path):
        view = _view(plate)
        good = DatumFeatureSymbol(
            datum='A',
            applies_to=view.face(plate.named_face('Boss1.bottom')),
            pos=(230.0, 190.0))
        bad = DatumFeatureSymbol(
            datum='C',
            applies_to=view.face(plate.named_face('Boss1.side_3')),
            pos=(240.0, 120.0))          # C is declared on side_0
        backend, out = _render(_drawing(view, good, bad), tmp_path)

        assert len(backend.skipped) == 1
        assert '<desc>[A]</desc>' in out.read_text(encoding='utf-8')


# ── The whole reference frame on one sheet ────────────────────────────────────

def test_three_symbols_and_a_frame_referencing_them(tmp_path):
    """What D5.8's bracket drawing will do: declare A, B and C on the
    sheet and hang a position tolerance off all three."""
    from kenforma.drawing.annotation import (
        Characteristic, DatumReference, FeatureControlFrame, Modifier,
        ToleranceZone,
    )

    part = _declared_plate()
    view = _view(part)
    annotations = [
        DatumFeatureSymbol(datum='A',
                           applies_to=view.face(part.named_face('Boss1.bottom')),
                           pos=(230.0, 200.0)),
        DatumFeatureSymbol(datum='B',
                           applies_to=view.face(part.named_face('Boss1.side_3')),
                           pos=(240.0, 120.0)),
        DatumFeatureSymbol(datum='C',
                           applies_to=view.face(part.named_face('Boss1.side_0')),
                           pos=(100.0, 120.0)),
        FeatureControlFrame(
            characteristic=Characteristic.POSITION,
            zone=ToleranceZone(0.1, diametral=True, modifier=Modifier.MMC),
            datums=(DatumReference('A'), DatumReference('B', Modifier.MMC),
                    DatumReference('C')),
            applies_to=view.face(part.named_face('Cut1.wall')),
            pos=(250.0, 170.0),
        ),
    ]
    backend, out = _render(_drawing(view, *annotations), tmp_path,
                           strict=True)

    assert backend.skipped == []
    svg = out.read_text(encoding='utf-8')
    for desc in ('[A]', '[B]', '[C]', '|POS|D0.100(M)|A|B(M)|C|'):
        assert f'<desc>{desc}</desc>' in svg
