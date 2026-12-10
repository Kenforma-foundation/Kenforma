"""
tests/test_drawing_radial_on_fillet.py
=======================================
``R6.000`` on a fillet — Phase K1's outline §5, the drawings half.

What this is, and what it is not
--------------------------------
§5 sizes this as *"anchoring an existing annotation to a new face rather
than building one"*, and that is right: measured before writing a line
of it, ``RadialDimension`` already resolves a K1 rounding face and
prints its radius. **Nothing here makes it work.** What was missing was
that nothing said so — no test anchored a radius callout to a fillet,
and no shipped drawing carries one, so the whole path from
``part.fillet(...)`` to ``R6.000`` on a sheet was unexercised and free
to break silently.

That is the gap `gusset_weldment` closed for weld symbols, one phase
later, and it closes the same way: coverage first, a shipped sheet when
there is a part to hang it on. **No example part is filleted** —
every ``fillet``/``chamfer`` in ``examples/`` is prose in a comment
(fillet *welds*, a chamfer described in text) — and `examples/` is the
kernel seat's directory, so the shipped-sheet half is routed rather
than done here. Putting a radius callout on an unfilleted part would be
a false instruction on a real drawing, which is the trade the weldment
sheet's own header refused.

The refusal is the interesting half
-----------------------------------
A fillet is a quarter-cylinder, and its radius is only visible in a
view looking **along its axis**. Filleting a rectangular face makes four
of them at right angles, so in any one orthographic view two show their
radius and two do not — and the two that do not are refused by name
rather than dimensioned with a wrong number. That is pinned here
(``TestTheWrongViewIsRefused``) because it is the behaviour a future
"fix" would most plausibly break: the refusal reads like a bug until you
notice that the alternative is ``R6.000`` printed against an edge whose
radius that view cannot show.
"""

from __future__ import annotations

import re

import pytest

pytestmark = pytest.mark.occ

#: The radius the fixtures round to, and the one the callout must print.
#: Parametrized in ``test_the_value_is_the_fillets_own_radius`` rather
#: than trusted once: a hard-coded or half-scaled value passes a single
#: case and fails the moment the number changes.
FILLET_RADIUS_MM = 6.0


def _filleted_part(radius_mm: float = FILLET_RADIUS_MM):
    """A 60 x 40 x 10 plate with its top face rounded all round.

    Four rounding faces, ``Boss1.top.side_0.fillet`` through
    ``side_3``, which is K1's derivable naming (`docs/phase-k1-fillet-
    chamfer-outline.md` §2) and the reason §5 calls this anchoring
    rather than building.
    """
    pytest.importorskip('OCC.Core', reason='pythonocc-core required')

    from kenforma.color import ColorRegistry
    from kenforma.part import Material, Part
    from kenforma.units import UnitSystem, mm

    part = Part(name='filleted', units=UnitSystem('mm', 'degree'),
                material=Material.steel(), registry=ColorRegistry())

    @part.sketch(part.XY_plane)
    def base(sk):
        A = sk.point(0.0 * mm, 0.0 * mm)
        B = sk.point(60.0 * mm, 0.0 * mm)
        C = sk.point(60.0 * mm, 40.0 * mm)
        D = sk.point(0.0 * mm, 40.0 * mm)
        L1, L2 = sk.line(A, B), sk.line(B, C)
        L3, L4 = sk.line(C, D), sk.line(D, A)
        sk.constrain(sk.coincident(A, sk.origin),
                     sk.horizontal(L1), sk.horizontal(L3),
                     sk.vertical(L2), sk.vertical(L4),
                     sk.length(L1) == 60.0 * mm,
                     sk.length(L2) == 40.0 * mm)
        return sk

    part.extrude(base, depth=10.0 * mm, name='Boss1')
    part.fillet(part.named_face('Boss1.top'), radius=radius_mm * mm,
                name='Fillet1')
    return part


def _sheet_with_callout(part, face_id: str, *, scale=None):
    """A front view and one radius callout on ``face_id``."""
    from kenforma.drawing import (
        BilateralTol, Drawing, OrthographicView, Sheet,
    )
    from kenforma.drawing.annotation import RadialDimension

    drawing = Drawing(sheet=Sheet.B())
    view = drawing.view(OrthographicView(part=part, projection='front',
                                         pos=(216, 150), scale=scale))
    drawing.annotate(RadialDimension(
        circle=view.circle(part.named_face(face_id)),
        pos=(120, 200),
        tolerance=BilateralTol(0.05),
    ))
    return drawing


def _radius_texts(svg: str) -> list:
    return re.findall(r'>(R[\d.]+[^<]*)</text>', svg)


#: The two of the four whose axis runs along the view direction in a
#: front view, so their radius is the thing that view shows.
FACING = ('Boss1.top.side_1.fillet', 'Boss1.top.side_3.fillet')

#: And the two at right angles to them, which it does not.
EDGE_ON = ('Boss1.top.side_0.fillet', 'Boss1.top.side_2.fillet')


# ── The anchor exists ────────────────────────────────────────────────────────

class TestK1NamesTheFaceTheCalloutAnchorsOn:
    """§2's derivable naming, checked from the drawings side — because
    this is the sole reason §5 is small, and a rename would break the
    callout without breaking anything in the kernel's own tests."""

    def test_a_filleted_face_gains_one_rounding_face_per_edge(self):
        part = _filleted_part()
        rounds = sorted(f.identifier for f in part.named_faces()
                        if f.identifier.endswith('.fillet'))

        assert rounds == sorted(FACING + EDGE_ON)


# ── It draws, and draws the right number ─────────────────────────────────────

class TestTheCallout:

    @pytest.mark.parametrize('face_id', FACING)
    def test_it_renders_with_nothing_dropped(self, face_id, tmp_path):
        drawing = _sheet_with_callout(_filleted_part(), face_id)

        drawing.export(tmp_path / 'f.svg', backend='svg', strict=True)

        assert drawing.last_export_skips == ()

    @pytest.mark.parametrize('radius', [2.0, 6.0, 9.5])
    def test_the_value_is_the_fillets_own_radius(self, radius, tmp_path):
        """Parametrized so a constant cannot pass. This is also the
        assertion that would catch item 27's shape — a printed value
        read through a different transform than its geometry."""
        drawing = _sheet_with_callout(_filleted_part(radius), FACING[0])

        drawing.export(tmp_path / 'f.svg', backend='svg', strict=True)
        texts = _radius_texts((tmp_path / 'f.svg').read_text(encoding='utf-8'))

        assert texts == [f'R{radius:.3f} ±0.050']

    def test_a_scaled_view_still_prints_the_model_radius(self, tmp_path):
        """Item 27 again, directly: at 1:2 the callout is drawn half the
        size and still says what the part measures.

        ``scale`` is a ratio here. The ``'1:2'`` string ``Sheet`` takes
        for the same-named argument used to be accepted by a view and
        then raise from inside the SVG backend; found writing this test
        and fixed separately in ``View._normalise_scale``, so both forms
        work now — ``tests/test_drawing_view_scale.py`` is where that
        is pinned."""
        drawing = _sheet_with_callout(_filleted_part(), FACING[0],
                                      scale=0.5)

        drawing.export(tmp_path / 'f.svg', backend='svg', strict=True)
        texts = _radius_texts((tmp_path / 'f.svg').read_text(encoding='utf-8'))

        assert texts == [f'R{FILLET_RADIUS_MM:.3f} ±0.050']

    @pytest.mark.parametrize('backend,ext', [('svg', 'svg'), ('pdf', 'pdf'),
                                             ('latex', 'tex'), ('dxf', 'dxf')])
    def test_it_reaches_every_backend(self, backend, ext, tmp_path):
        """The coverage this path had none of. A radius callout that
        works only in SVG is a drawing that cannot be released, since
        LaTeX is the release backend."""
        if backend == 'pdf':
            pytest.importorskip('reportlab')
        if backend == 'dxf':
            pytest.importorskip('ezdxf')
        drawing = _sheet_with_callout(_filleted_part(), FACING[0])

        out = drawing.export(tmp_path / f'f.{ext}', backend=backend,
                             strict=True)

        assert out.stat().st_size > 0
        assert drawing.last_export_skips == ()


# ── The refusal ──────────────────────────────────────────────────────────────

class TestTheWrongViewIsRefused:
    """A fillet's radius is visible only along its axis. The two rounds
    running across the front view do not show theirs, and are refused
    rather than dimensioned with a number that view cannot support."""

    @pytest.mark.parametrize('face_id', EDGE_ON)
    def test_a_fillet_across_the_view_is_refused(self, face_id, tmp_path):
        drawing = _sheet_with_callout(_filleted_part(), face_id)

        with pytest.raises(ValueError, match='not parallel'):
            drawing.export(tmp_path / 'f.svg', backend='svg', strict=True)

    @pytest.mark.parametrize('face_id', EDGE_ON)
    def test_the_refusal_names_the_face_and_the_view(self, face_id,
                                                     tmp_path):
        """So the fix is obvious — dimension it in the view that looks
        along it — rather than reading as a broken annotation."""
        drawing = _sheet_with_callout(_filleted_part(), face_id)

        with pytest.raises(ValueError) as exc:
            drawing.export(tmp_path / 'f.svg', backend='svg', strict=True)

        assert face_id in str(exc.value)
        assert 'front' in str(exc.value)

    def test_the_two_that_face_the_view_are_not_refused(self, tmp_path):
        """Guarding the four above: if every fillet were refused they
        would pass while the callout did nothing at all."""
        for face_id in FACING:
            drawing = _sheet_with_callout(_filleted_part(), face_id)
            drawing.export(tmp_path / f'{face_id}.svg', backend='svg',
                           strict=True)
            assert _radius_texts((tmp_path / f'{face_id}.svg').read_text(encoding='utf-8'))
