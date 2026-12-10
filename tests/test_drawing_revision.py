"""
tests/test_drawing_revision.py
===============================
Revision letters, the history a drawing records, and the block that
draws it — D6 item 5.

What Andrew settled
-------------------
Q3 in ``docs/phase-d6-outline.md`` §4: revision letters are **recorded,
never gating**. So the tests below assert two things that look like
opposites and are not:

* ``release()`` **records** — it writes ``release_info`` with the
  current level, so a released sheet says what it was released at;
* ``release()`` **never refuses** — releasing twice at the same level is
  allowed, because the gate Andrew removed lived exactly there.

A test that only asserted the first would pass against a version that
refuses, which is the thing being ruled out.

The two traps
-------------
**The letter rules are not the datum letter rules.** Y14.5 excludes I, O
and Q; Y14.35 excludes I, O, Q, S, X and Z. ``validate_datum_letter`` is
right there and already tested, and reusing it would silently admit S, X
and Z. One test below accepts a letter through the datum validator and
rejects it through this one, so the difference is pinned rather than
implied.

**The block is anchored at its top.** Every other block on the sheet is
anchored at its lower-left; this one is not, because a revision block
gains a row every time the drawing is revised, and anchoring at the
bottom moves every row already on the sheet. That is asserted directly
rather than left as a comment: the header and the existing rows must
land on the same coordinates before and after a revision is added.
"""

from __future__ import annotations

from datetime import date

import pytest

from kenforma.drawing import Drawing, DrawingMetadata, Sheet
from kenforma.drawing.annotation import (                     # noqa: E402
    RevisionBlock,
    compute_revision_block_geometry,
)
from kenforma.drawing.annotation.revision_block import (       # noqa: E402
    REVISION_COLUMNS,
    REVISION_ROW_HEIGHT_MM,
)
from kenforma.drawing.revision import (                        # noqa: E402
    ORIGINAL_ISSUE,
    RESERVED_REVISION_LETTERS,
    REVISION_LETTERS,
    Revision,
    next_revision_letter,
    validate_revision_letter,
)


# ── The letter rules ─────────────────────────────────────────────────────────

class TestTheLetterRules:

    @pytest.mark.parametrize('letter', sorted(RESERVED_REVISION_LETTERS))
    def test_y14_35_reserves_six_letters(self, letter):
        with pytest.raises(ValueError, match='Y14.35'):
            validate_revision_letter(letter)

    @pytest.mark.parametrize('letter', ['S', 'X', 'Z'])
    def test_the_datum_validator_would_have_let_these_through(self, letter):
        """The trap, pinned.

        Y14.5's datum rule excludes I, O and Q. Reusing it here — it is
        right there, it is tested, and it looks like the same rule —
        would admit exactly these three.
        """
        from kenforma.drawing.annotation.gdt import validate_datum_letter

        assert validate_datum_letter(letter) == letter      # legal as a datum
        with pytest.raises(ValueError):
            validate_revision_letter(letter)                # not as a revision

    def test_the_error_says_which_standard_and_which_letters(self):
        with pytest.raises(ValueError) as excinfo:
            validate_revision_letter('S')
        message = str(excinfo.value)
        assert 'Y14.35' in message
        assert 'Y14.5' in message, (
            'the message has to say the two lists differ, or the next '
            'person reads it as a typo in the datum rule')

    def test_the_original_issue_is_a_dash(self):
        assert validate_revision_letter(ORIGINAL_ISSUE) == ORIGINAL_ISSUE

    def test_a_letter_is_normalised(self):
        assert validate_revision_letter('  b ') == 'B'

    @pytest.mark.parametrize('bad', ['', '1', 'A1', 'B-', 3, None])
    def test_a_non_letter_is_refused(self, bad):
        with pytest.raises(ValueError):
            validate_revision_letter(bad)

    def test_twenty_letters_are_legal(self):
        assert len(REVISION_LETTERS) == 20
        assert ''.join(REVISION_LETTERS) == 'ABCDEFGHJKLMNPRTUVWY'


class TestTheSequence:

    def test_nothing_yet_gives_a(self):
        assert next_revision_letter(None) == 'A'
        assert next_revision_letter(ORIGINAL_ISSUE) == 'A'

    def test_it_skips_the_reserved_letters(self):
        assert next_revision_letter('H') == 'J'      # not I
        assert next_revision_letter('N') == 'P'      # not O
        assert next_revision_letter('P') == 'R'      # not Q
        assert next_revision_letter('R') == 'T'      # not S
        assert next_revision_letter('W') == 'Y'      # not X

    def test_it_doubles_up_after_y(self):
        """``Z`` is excluded, so ``Y`` is the last single letter."""
        assert next_revision_letter('Y') == 'AA'
        assert next_revision_letter('AA') == 'AB'

    def test_the_first_twenty_four_are_what_a_shop_expects(self):
        out, letter = [], None
        for _ in range(24):
            letter = next_revision_letter(letter)
            out.append(letter)
        assert out == list('ABCDEFGHJKLMNPRTUVWY') + ['AA', 'AB', 'AC', 'AD']


# ── The record ───────────────────────────────────────────────────────────────

class TestARevisionRow:

    def test_it_needs_a_description(self):
        """The one thing the block exists to carry."""
        with pytest.raises(ValueError, match='description'):
            Revision(letter='A', description='   ')

    def test_the_date_defaults_to_today(self):
        assert Revision(letter='A', description='x').date == date.today()

    def test_an_iso_string_is_accepted(self):
        rev = Revision(letter='A', description='x', date='2026-09-07')
        assert rev.date == date(2026, 9, 7)

    def test_the_letter_is_validated_on_construction(self):
        with pytest.raises(ValueError):
            Revision(letter='Q', description='x')


class TestTheHistoryOnADrawing:

    def test_nothing_recorded_reads_as_the_original_issue(self):
        """A dash rather than blank, so a sheet at its original issue is
        distinguishable from one whose revision field was forgotten."""
        assert Drawing(sheet=Sheet.B()).current_revision() == ORIGINAL_ISSUE

    def test_revise_appends_in_declaration_order(self):
        d = Drawing(sheet=Sheet.B())
        d.revise('A', 'Initial release')
        d.revise('B', 'Hole pattern moved 2 mm aft')

        assert [r.letter for r in d.revisions] == ['A', 'B']
        assert d.current_revision() == 'B'

    def test_the_same_letter_twice_is_refused(self):
        """A history that disagrees with itself, printed on the sheet."""
        d = Drawing(sheet=Sheet.B())
        d.revise('A', 'Initial release')
        with pytest.raises(ValueError, match='already recorded'):
            d.revise('A', 'Something else')

    def test_out_of_order_is_allowed(self):
        """Andrew's Q3 made the letter a record, not a gate, and an
        author transcribing an older drawing's history has a real reason
        to enter rows in whatever order they have them."""
        d = Drawing(sheet=Sheet.B())
        d.revise('C', 'Transcribed from the paper original')
        d.revise('A', 'Transcribed from the paper original')

        assert [r.letter for r in d.revisions] == ['C', 'A']


class TestReleaseRecordsAndDoesNotGate:
    """Both halves, because either alone passes against the wrong code."""

    def _drawing(self):
        d = Drawing(sheet=Sheet.B(), metadata=DrawingMetadata(title='t'))
        d.revise('A', 'Initial release')
        return d

    def test_it_records_the_level(self, tmp_path):
        d = self._drawing()
        d.release(tmp_path / 'a.svg', backend='svg')

        assert d.release_info is not None
        assert d.release_info.revision == 'A'
        assert d.release_info.released_date == date.today()

    def test_an_unrevised_drawing_records_the_original_issue(self, tmp_path):
        d = Drawing(sheet=Sheet.B())
        d.release(tmp_path / 'a.svg', backend='svg')

        assert d.release_info.revision == ORIGINAL_ISSUE

    def test_releasing_twice_at_one_level_is_not_refused(self, tmp_path):
        """The gate Andrew's Q3 removed lived exactly here."""
        d = self._drawing()
        d.release(tmp_path / 'a.svg', backend='svg')
        d.release(tmp_path / 'b.svg', backend='svg')        # must not raise

        assert d.release_info.revision == 'A'

    def test_nothing_signs_anything_off(self, tmp_path):
        """Q3 removed the sign-off chain; the field is inert, not
        broken, and a test says so rather than leaving it looking like a
        feature that does not work."""
        d = self._drawing()
        d.release(tmp_path / 'a.svg', backend='svg')

        assert d.release_info.signed_off_by == []


# ── The block ────────────────────────────────────────────────────────────────

def _block(letters_and_text, pos=(300.0, 260.0)):
    d = Drawing(sheet=Sheet.B())
    for letter, text in letters_and_text:
        d.revise(letter, text, date='2026-09-07')
    return d, RevisionBlock(revisions=d.revisions, pos=pos)


class TestTheBlockIsAnchoredAtItsTop:

    def test_adding_a_revision_leaves_the_existing_rows_where_they_were(self):
        """The reason ``pos`` names the upper-left corner.

        Revision C's sheet has to be revision B's sheet plus a line. If
        the block grew upward from a fixed bottom, every row already on
        it would move by one row height and the diff of the two sheets
        would be the whole block.
        """
        _, before = _block([('A', 'Initial release')])
        _, after = _block([('A', 'Initial release'),
                           ('B', 'Hole pattern moved 2 mm aft')])

        g_before = compute_revision_block_geometry(before)
        g_after = compute_revision_block_geometry(after)

        # Every text the one-row block placed is at the same coordinate
        # in the two-row block.
        placed_after = {(x, y, text) for x, y, text, _h, _b in g_after.texts}
        for x, y, text, _h, _b in g_before.texts:
            assert (x, y, text) in placed_after, (
                f'{text!r} moved when a revision was added; the block is '
                f'anchored at the wrong edge')

    def test_the_top_edge_does_not_move_and_the_bottom_does(self):
        _, one = _block([('A', 'x')])
        _, two = _block([('A', 'x'), ('B', 'y')])

        _, ymin1, _, ymax1 = compute_revision_block_geometry(one).bbox
        _, ymin2, _, ymax2 = compute_revision_block_geometry(two).bbox

        assert ymax1 == ymax2 == 260.0
        assert ymin2 == pytest.approx(ymin1 - REVISION_ROW_HEIGHT_MM)


class TestTheBlockLaysOutATable:

    def test_a_header_row_plus_one_row_per_revision(self):
        _, block = _block([('A', 'one'), ('B', 'two'), ('C', 'three')])
        geom = compute_revision_block_geometry(block)

        headings = [c[0] for c in REVISION_COLUMNS]
        placed = [t[2] for t in geom.texts]
        for heading in headings:
            assert heading in placed
        for letter in ('A', 'B', 'C'):
            assert letter in placed

    def test_the_block_is_as_wide_as_its_columns(self):
        _, block = _block([('A', 'x')])
        xmin, _, xmax, _ = compute_revision_block_geometry(block).bbox

        assert xmax - xmin == pytest.approx(
            sum(c[1] for c in REVISION_COLUMNS))

    def test_the_date_is_iso(self):
        """A shop on the other side of an ocean reads 03/04/26 as a
        different day from the one who drew it."""
        _, block = _block([('A', 'x')])
        placed = [t[2] for t in compute_revision_block_geometry(block).texts]

        assert '2026-09-07' in placed

    def test_an_overlong_description_is_elided_not_run_on(self):
        long = 'Hole pattern moved 2 mm aft and the boss diameter opened up'
        _, block = _block([('A', long)])
        placed = [t[2] for t in compute_revision_block_geometry(block).texts]

        drawn = [t for t in placed if t.startswith('Hole pattern')]
        assert drawn and drawn[0].endswith('...')
        assert len(drawn[0]) < len(long)

    def test_a_block_with_no_revisions_is_just_its_header(self):
        d = Drawing(sheet=Sheet.B())
        geom = compute_revision_block_geometry(
            RevisionBlock(revisions=d.revisions, pos=(300.0, 260.0)))

        assert len(geom.texts) == len(REVISION_COLUMNS)

    def test_it_refuses_to_be_built_without_revisions(self):
        with pytest.raises(ValueError, match='d.revisions'):
            RevisionBlock(pos=(0, 0))

    def test_it_carries_no_tolerance(self):
        _, block = _block([('A', 'x')])
        assert block.uses_default_tolerance() is False


class TestTheThreeBackendsDrawTheSameTable:
    """Placement computed once, formatted three times — the property that
    makes cross-backend parity structural rather than a matter of three
    careful edits."""

    def test_every_backend_is_handed_the_same_geometry(self, monkeypatch):
        import kenforma.drawing.annotation.revision_block as module

        _, block = _block([('A', 'Initial release'),
                           ('B', 'Hole pattern moved 2 mm aft')])
        seen = {}

        for name in ('svg', 'pdf', 'latex'):
            monkeypatch.setattr(
                module, f'_emit_revision_block_{name}',
                lambda backend, geom, _n=name: seen.__setitem__(_n, geom))

        block.render(object(), object())
        block.render_pdf(object(), object())
        block.render_latex(object(), object())

        assert set(seen) == {'svg', 'pdf', 'latex'}
        assert seen['svg'] == seen['pdf'] == seen['latex']

    def test_the_svg_emitter_draws_every_line_and_text(self):
        _, block = _block([('A', 'Initial release')])
        geom = compute_revision_block_geometry(block)

        class _Backend:
            def __init__(self):
                self.lines = []

            def emit_line(self, text):
                self.lines.append(text)

        backend = _Backend()
        module_svg = __import__(
            'kenforma.drawing.annotation.revision_block',
            fromlist=['_emit_revision_block_svg'])
        module_svg._emit_revision_block_svg(backend, geom)

        emitted = '\n'.join(backend.lines)
        assert emitted.count('<line ') == len(geom.lines)
        assert emitted.count('<text ') == len(geom.texts)
        assert 'class="revision-block"' in emitted
