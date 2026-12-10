"""
tests/test_drawing_suspended_release.py
========================================
The export/release asymmetry for a **suspended** datum or tolerance —
the drawing half of Andrew's decision of 2026-09-08.

Why this file exists
--------------------
The geometry half of that decision is a leniency: suppressing a feature
no longer raises on the annotations declared on its faces, because
suppression is a normal, reversible edit and losing a datum table to it
is not proportionate. Taken alone that is a hole — a part can now
declare a requirement its current geometry does not carry, and nothing
in ``kenforma/geometry/`` stops that part reaching a vendor.

This is what closes it, and it is D6's shape rather than a new one: the
stale geometry pin warns in ``export`` and is adjudicated in
``release``; the DXF gate lets a draft through and refuses a release.
So does this. **A draft renders, because a draft is the thing you look
at while the feature is switched off.** A release refuses, because a
controlled document is not the place to discover that half the callouts
were suspended.

The pair is the assertion. Either half on its own is wrong: refusing
the draft would undo the decision, and letting the release through
would make the leniency unsafe.

Kernel-level rather than sheet-level
------------------------------------
Most of these build a ``Drawing`` with a ``PartRef`` and no views. The
gate reads ``part.suspended_annotations`` and nothing else — not the
geometry, not the projection — so rendering a real sheet would test the
renderer, not the gate. The one end-to-end case at the bottom runs
``bracket_gdt``, the sheet that actually carries a datum frame and a
tolerance, and is marked ``occ`` for it.
"""

from __future__ import annotations

import tempfile
import warnings
from pathlib import Path

import pytest

from kenforma.color import ColorRegistry
from kenforma.drawing.annotation.gdt import Characteristic, ToleranceZone
from kenforma.drawing.document import Drawing, PartRef, ReleaseRefused
from kenforma.drawing.sheet import Sheet
from kenforma.geometry._suspension import SuspendedAnnotationWarning
from kenforma.part import Material, Part
from kenforma.units import UnitSystem, mm

DRAWINGS = Path(__file__).parent.parent / 'drawings'

FLAT = (Characteristic.FLATNESS, ToleranceZone(0.05))


# ── Fixtures ─────────────────────────────────────────────────────────────────

def _plate() -> Part:
    """``test_geometry_datum.py``'s plate, so a failure here reads
    against the same part the geometry tests use."""
    part = Part(name='plate', units=UnitSystem('mm', 'degree'),
                material=Material.steel(), registry=ColorRegistry())

    @part.sketch(part.XY_plane)
    def base(sk):
        A = sk.point(0.0 * mm,  0.0 * mm)
        B = sk.point(40.0 * mm, 0.0 * mm)
        C = sk.point(40.0 * mm, 40.0 * mm)
        D = sk.point(0.0 * mm,  40.0 * mm)
        L1, L2 = sk.line(A, B), sk.line(B, C)
        L3, L4 = sk.line(C, D), sk.line(D, A)
        sk.constrain(
            sk.coincident(A, sk.origin),
            sk.horizontal(L1), sk.horizontal(L3),
            sk.vertical(L2),   sk.vertical(L4),
            sk.length(L1) == 40.0 * mm,
            sk.length(L2) == 40.0 * mm,
        )
        return sk

    part.extrude(base, depth=5.0 * mm, name='Boss1')
    return part


def _suspended_part(*, datum=True, tolerance=False) -> Part:
    part = _plate()
    if datum:
        part.named_face('Boss1.bottom').as_datum('A')
    if tolerance:
        part.named_face('Boss1.top').tolerance(*FLAT)
    with warnings.catch_warnings():
        warnings.simplefilter('ignore', SuspendedAnnotationWarning)
        part.suppress(part.get_feature('Boss1'))
    return part


def _drawing(part) -> Drawing:
    drawing = Drawing(sheet=Sheet.B())
    drawing.add_part_ref(PartRef(path=Path('plate.kenforma'), part=part))
    return drawing


def _out(name='sheet.svg') -> Path:
    return Path(tempfile.mkdtemp()) / name


# ── What the drawing can see ─────────────────────────────────────────────────

class TestTheDrawingSeesTheSuspension:

    def test_it_reports_the_ref_and_the_suspension(self):
        drawing = _drawing(_suspended_part())

        (ref, suspension), = drawing.suspended_annotations()

        assert ref.path.name == 'plate.kenforma'
        assert (suspension.label, suspension.feature) == ('A', 'Boss1')

    def test_a_part_that_suppresses_nothing_reports_nothing(self):
        part = _plate()
        part.named_face('Boss1.bottom').as_datum('A')

        assert _drawing(part).suspended_annotations() == ()

    def test_a_drawing_with_no_parts_reports_nothing(self):
        # The overwhelmingly common case, and the one the gate must
        # cost nothing on.
        assert Drawing(sheet=Sheet.B()).suspended_annotations() == ()

    def test_a_ref_whose_part_never_loaded_is_skipped(self):
        # ``PartRef.part`` is populated by the loader *after* the
        # .kenforma source runs, so a ref can legitimately be sitting
        # there with no part on it.
        drawing = Drawing(sheet=Sheet.B())
        drawing.add_part_ref(PartRef(path=Path('plate.kenforma')))

        assert drawing.suspended_annotations() == ()


# ── A draft renders ──────────────────────────────────────────────────────────

class TestExportRenders:

    def test_it_writes_the_sheet(self):
        out = _out()

        assert _drawing(_suspended_part()).export(out, backend='svg') == out
        assert out.exists()

    def test_it_says_which_face_and_which_feature(self, caplog):
        # Naming only the annotation would leave the author hunting for
        # the toggle that suspended it.
        drawing = _drawing(_suspended_part())

        with caplog.at_level('WARNING'):
            drawing.export(_out(), backend='svg')

        logged = '\n'.join(r.getMessage() for r in caplog.records)
        assert 'Boss1.bottom' in logged
        assert "'Boss1'" in logged


# ── A release refuses ────────────────────────────────────────────────────────

class TestReleaseRefuses:

    def test_it_refuses(self):
        with pytest.raises(ReleaseRefused):
            _drawing(_suspended_part()).release(_out('sheet.tex'),
                                                backend='latex')

    def test_the_refusal_names_the_annotation_the_face_and_the_feature(self):
        with pytest.raises(ReleaseRefused) as exc:
            _drawing(_suspended_part()).release(_out('sheet.tex'),
                                                backend='latex')

        message = str(exc.value)
        assert 'Datum A' in message
        assert 'Boss1.bottom' in message
        assert "'Boss1'" in message

    def test_the_refusal_names_the_way_out(self):
        with pytest.raises(ReleaseRefused, match='(?i)unsuppress'):
            _drawing(_suspended_part()).release(_out('sheet.tex'),
                                                backend='latex')

    def test_it_lists_every_suspended_annotation(self):
        drawing = _drawing(_suspended_part(datum=True, tolerance=True))

        with pytest.raises(ReleaseRefused) as exc:
            drawing.release(_out('sheet.tex'), backend='latex')

        message = str(exc.value)
        assert '2 declared annotation' in message
        assert 'Boss1.top' in message

    def test_unsuppressing_lets_the_release_through(self):
        # The other half of the decision, at the end of the chain: the
        # annotation *returns*, so the sheet that was refused releases
        # with nothing else changed.
        part = _suspended_part()
        part.unsuppress(part.get_feature('Boss1'))
        out = _out('sheet.tex')

        assert _drawing(part).release(out, backend='latex') == out

    def test_a_part_that_suppresses_nothing_releases(self):
        part = _plate()
        part.named_face('Boss1.bottom').as_datum('A')
        out = _out('sheet.tex')

        assert _drawing(part).release(out, backend='latex') == out


# ── End to end, on the sheet that carries the real declarations ──────────────

@pytest.mark.occ
class TestBracketGdt:
    """``bracket_gdt`` declares two datums' worth of frames and two
    tolerances on ``examples/bracket.kenforma``, so it is the sheet
    where this actually bites."""

    def _sheet(self):
        pytest.importorskip('OCC.Core', reason='pythonocc-core required')
        from kenforma.drawing._runner import draw_kendraw_file

        result = draw_kendraw_file(DRAWINGS / 'bracket_gdt.kendraw',
                                   out=_out('preview.svg'), backend='svg')
        assert result.success, result.errors
        return result.drawing

    def test_suppressing_the_boss_refuses_the_release(self):
        drawing = self._sheet()
        part = drawing.part_refs[0].part

        with pytest.warns(SuspendedAnnotationWarning):
            part.suppress(part.get_feature('Boss1'))

        with pytest.raises(ReleaseRefused, match='suspended'):
            drawing.release(_out('bracket_gdt.tex'), backend='latex')

    def test_the_draft_still_renders(self):
        drawing = self._sheet()
        part = drawing.part_refs[0].part
        with pytest.warns(SuspendedAnnotationWarning):
            part.suppress(part.get_feature('Boss1'))
        out = _out('bracket_gdt.svg')

        assert drawing.export(out, backend='svg') == out
        assert out.exists()
