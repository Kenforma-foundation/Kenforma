"""
kenforma.drawing.layout.title_block
====================================
Tiny Mustache-style ``{{slot}}`` template engine for title blocks.

The template is a literal text file (SVG, LaTeX, whatever the backend
asks for) with ``{{slot_name}}`` placeholders. ``render(template_text,
slots)`` substitutes the slots and returns the filled text.

Design choices
--------------
- **Mustache-style**, not Python's ``str.format``. Native ``{...}``
  would collide with CSS in SVG templates and with curly braces in
  LaTeX. The double-brace form is unambiguous.
- **Missing slots render as empty string**, not as the literal
  ``{{slot_name}}``. Unfilled fields disappear from the rendered
  title block — this is what the architecture doc calls "silently
  strip" so an Author=None doesn't print "Author: {{author}}".
- **Unknown slots in the template don't error.** Users can add slots
  to their custom templates without registering them in code.
- **No escaping/quoting**. Slot values are inserted verbatim. The
  caller's responsibility to pre-escape if the template language
  needs it (e.g. ``&amp;`` for SVG attribute values). The SVG backend
  XML-escapes slot values before passing them in.

The slot mapping for ``render_y14_1_title_block(drawing)`` is the
canonical slot set the built-in template uses. Other templates can
use any slot names — render() just substitutes whatever's in the
``slots`` dict.

One slot is not a plain field: ``notes`` is published both raw and
pre-wrapped, as ``notes_1`` … ``notes_N``, because a sentence is still
longer than one title-block row. See "The NOTES cell" below — the
wrap lives here so all three backends break a note in the same places.

See ``docs/phase-d2-drawings-design.md`` §J Title block.
"""

from __future__ import annotations

import logging
import re
from dataclasses import dataclass
from datetime import date as _date
from pathlib import Path
from typing import TYPE_CHECKING

from kenforma.drawing.layout.lead_rulings import sheet_scale_words

if TYPE_CHECKING:
    from kenforma.drawing.document import Drawing

logger = logging.getLogger(__name__)


# ── Slot substitution ────────────────────────────────────────────────────────

#: Match ``{{slot_name}}`` allowing whitespace inside the braces:
#: ``{{author}}``, ``{{ author }}``, ``{{ drawing_number }}`` all valid.
_SLOT_RE = re.compile(r'\{\{\s*([a-zA-Z_][a-zA-Z0-9_]*)\s*\}\}')

#: Match HTML/XML comments — multi-line, non-greedy. Template authors
#: document intent in comments; those don't belong in rendered output.
_COMMENT_RE = re.compile(r'<!--.*?-->', re.DOTALL)


def render(template_text: str, slots: dict) -> str:
    """Substitute ``{{slot}}`` placeholders in ``template_text``.

    Parameters
    ----------
    template_text
        The template body. Any ``{{slot_name}}`` is candidate for
        substitution; everything else passes through.
    slots
        Mapping of slot name → value. Values are converted via
        ``str(value)``. Slots not present in this dict (or whose
        value is None) render as empty string.

    Returns
    -------
    str
        The filled template, with HTML/XML comments (``<!-- ... -->``)
        stripped — template authors use comments to document layout
        intent; they don't belong in the rendered output.
    """
    def _sub(m: re.Match) -> str:
        name = m.group(1)
        val = slots.get(name)
        if val is None:
            return ''
        return str(val)

    filled = _SLOT_RE.sub(_sub, template_text)
    # Strip HTML/XML comments (template-author notes, not output content)
    filled = _COMMENT_RE.sub('', filled)
    return filled


def load_template(path: 'str | Path') -> str:
    """Read a template file from disk.

    Separate from ``render`` so callers can cache the template text
    if they're rendering many drawings with the same template.
    """
    return Path(path).read_text(encoding='utf-8')


# ── The NOTES cell ────────────────────────────────────────────────────────────
#
# The NOTES slot ran off the sheet from the day the title block existed:
# every backend drew ``{{notes}}`` as one unwrapped line starting at the
# cell's left edge, so a note longer than the cell simply kept going —
# through the sheet border and off the paper. STATUS §4 item 17.
#
# The fix is to wrap, and to wrap *here* rather than in each backend.
# Three backends agreeing on a computation is weaker than three backends
# consuming one: ``slots_for_drawing`` publishes ``notes_1`` … ``notes_N``
# and the SVG template, the PDF backend and the LaTeX label table each
# draw the lines they are handed. There is one wrap, so there is nothing
# to disagree about.
#
# The width is counted in characters rather than measured, using the same
# ``FCF_CHAR_WIDTH_FACTOR`` estimate every feature control frame's cell
# sizing uses. It is an estimate — but a *deterministic* one, which is
# the property that matters: a note wraps identically in SVG, PDF and
# TikZ, whose real font metrics differ.

from kenforma.config import organisation_name
from kenforma.drawing.annotation.gdt import FCF_CHAR_WIDTH_FACTOR

#: Identifying-field capital height, mm. Decision 8 / Y14.2: the
#: drawing title, drawing number and customer letter at 5.0 mm
#: capitals regardless of sheet size (#593). The secondary values
#: (author, date, scale, projection) use the same height once the
#: block is tall enough for them (#614). Leftover captions that
#: pack at that height — CUSTOMER, TITLE, DRAWN, DATE, SHEET
#: SIZE (#619), then SCALE and PROJECTION after the title-row
#: move (#629), then DRAWING NO. after the top-row lift (#643),
#: then NOTES after the leftover-4 band — letter the same way.
#: REV stays em-sized: converting that wrap still shrinks the
#: 34-character cell below the draft marking (measured in
#: ``tests/test_drawing_title_block.py``).
TITLE_BLOCK_IDENTIFYING_HEIGHT_MM: float = 5.0

#: Millimetres the 180 × 50 mm Y14.1 block grew so those secondary
#: values can letter at 5.0 mm capitals. The identifying fields keep
#: the #593 pitch, lifted with the top of the block.
TITLE_BLOCK_SECONDARY_LIFT_MM: float = 6.0

#: Millimetres the 180 × 56 mm block grew so DRAWING NO. can letter
#: at 5.0 mm capitals without stacking into REV. The extra height
#: goes on the top of the frame; the 14 mm title row and the 26 mm
#: DRAWN / DATE / SHEET SIZE cell stay the #614 / #629 pitch.
TITLE_BLOCK_TOP_LIFT_MM: float = 6.0

#: Millimetres the 180 × 62 mm block grew so NOTES + the three note
#: lines can letter at 5.0 mm capitals. Four 5.0 mm rows need a
#: 7 mm pitch (same as DRAWN / DATE) and a cell wider than 52 mm
#: to keep the 34-character wrap; they cannot share the 26 mm
#: SHEET SIZE column, so they sit in their own full-width band
#: under the #614 / #629 bottom cell. The extra height goes on
#: the bottom of the frame; the 22 mm top row, the 14 mm title
#: row, and the 26 mm DRAWN / DATE / SHEET SIZE cell keep their
#: pitch. REV stays em-sized so the 34-character cell still
#: holds the draft marking.
TITLE_BLOCK_NOTES_BAND_MM: float = 30.0

#: Outer frame, title-block-local mm. Shared by the SVG template, the
#: three looped backends, and auto-layout's keep-out.
#:
#: 190, not 180. The ASME A/B/C revision floor is 3 mm and the row
#: stores a 2.5 mm em, so the placed em is 3. ``REV AA — DRAFT: GD&T
#: NOT TYPESET`` is 58.2 mm at that em. Text starts at x=124 and the
#: right inset keeps it off the outer rule, so the frame has to
#: reach 190 mm. The height is unchanged. A D/E sheet's 6 mm revision
#: floor still does not hold that draft marking; that sheet reports
#: the identifier from ``check()``.
TITLE_BLOCK_WIDTH_MM: float = 190.0
TITLE_BLOCK_HEIGHT_MM: float = (
    50.0 + TITLE_BLOCK_SECONDARY_LIFT_MM + TITLE_BLOCK_TOP_LIFT_MM
    + TITLE_BLOCK_NOTES_BAND_MM
)

#: Slot keys that letter at :data:`TITLE_BLOCK_IDENTIFYING_HEIGHT_MM`
#: as a **capital-letter height**, matching #556's sheet-lettering
#: backends. Decision 8 named these three; do not add to this set
#: without an Andrew decision.
TITLE_BLOCK_IDENTIFYING_KEYS: frozenset = frozenset({
    'title', 'drawing_number', 'customer',
})

#: Secondary values that now also letter at 5.0 mm capitals. SCALE
#: / PROJECTION captions sit with them in the title row — four
#: 5.0 mm rows cannot pack with DRAWN / DATE in the 26 mm cell.
TITLE_BLOCK_SECONDARY_KEYS: frozenset = frozenset({
    'author', 'date', 'scale', 'projection',
})

#: Leftover captions that pack at 5.0 mm capitals without dropping
#: a field or a note line. SCALE / PROJECTION moved into the title
#: row so they no longer share the 26 mm cell with DRAWN / DATE.
#: DRAWING NO. packs with REV once the top row is 22 mm. NOTES
#: sits in the leftover-4 full-width band with the note lines.
TITLE_BLOCK_CAPTION_KEYS: frozenset = frozenset({
    'CUSTOMER', 'TITLE', 'DRAWN', 'DATE', 'SHEET SIZE',
    'SCALE', 'PROJECTION', 'DRAWING NO.', 'NOTES', 'CAGE CODE',
})

#: Note-line values that now letter at 5.0 mm capitals in the
#: leftover-4 band. The wrap is counted at the capital em so the
#: 34-character draft-marking floor still holds in the wide cell.
TITLE_BLOCK_NOTES_KEYS: frozenset = frozenset({
    'notes_1', 'notes_2', 'notes_3',
})

#: Leftover *values* that now letter at 5.0 mm capitals. sheet_size
#: sits at the DRAWN / DATE value pitch in the 26 mm cell; the
#: note lines sit in the leftover-4 band with NOTES.
TITLE_BLOCK_LEFTOVER_VALUE_KEYS: frozenset = frozenset({
    'sheet_size',
}) | TITLE_BLOCK_NOTES_KEYS

#: The CAGE code value. 5.0 mm capitals, same pitch as the drawing
#: number it sits beside. Not one of Decision 8's three identifying
#: keys — those stay title, drawing number, and customer.
TITLE_BLOCK_CAGE_KEYS: frozenset = frozenset({'cage'})

#: Left edge of the SCALE cell in the title row, mm. The 14 mm
#: title row is the only leftover band that can hold a caption +
#: value at 5.0 mm; 30 mm is enough for SCALE, and the existing
#: 60 mm column at x=120 holds PROJECTION plus "Third Angle".
TITLE_BLOCK_SCALE_COL_MM: float = 90.0

#: Left rule of the CAGE CODE cell, mm. The cell is the 48 mm strip
#: of the identification row immediately left of DRAWING NO. (the
#: x=120 column). "CAGE CODE" at 5.0 mm capitals is about 36.9 mm;
#: text starts 4 mm in, the same inset the other captions use, and
#: stops short of x=120. Customer and DRAWING NO. text stay at x=4
#: and x=124. The rule runs only through the identification row, so
#: the title row and the bands under it do not move. The 180 × 92
#: block does not grow.
TITLE_BLOCK_CAGE_COL_MM: float = 72.0

#: Customer value width, mm. The value starts at the 4 mm inset and
#: stops at the CAGE rule. Before that rule the cell ran to x=120
#: (116 mm). A name longer than this budget used to cross into the
#: CAGE caption.
CUSTOMER_CELL_WIDTH_MM: float = TITLE_BLOCK_CAGE_COL_MM - 4.0

#: Characters the customer value holds, floored the same way as
#: :data:`NOTES_CHARS_PER_LINE`: cell width divided by the 5.0 mm
#: capital em times :data:`FCF_CHAR_WIDTH_FACTOR`. A partial character
#: does not fit. The 0.731 is ``CAPITAL_HEIGHT_PER_EM``, inlined so
#: this module does not import ``backend._styles`` at load time.
CUSTOMER_CHARS: int = int(
    CUSTOMER_CELL_WIDTH_MM // (
        (TITLE_BLOCK_IDENTIFYING_HEIGHT_MM / 0.731) * FCF_CHAR_WIDTH_FACTOR)
)

#: CAGE value width, mm. The value starts 4 mm into the cell and stops
#: at the drawing-number rule (x=120). About 10 capitals.
CAGE_CELL_WIDTH_MM: float = 120.0 - (TITLE_BLOCK_CAGE_COL_MM + 4.0)

#: A CAGE / NCAGE code is five characters. Longer than this is a
#: ``check()`` finding (``title_block_cage``) and an export warning.
#: The cell can hold more than five capitals; this is the format
#: rule, not the ink budget. An overlong code is still drawn whole.
#: Identifier fields are not cut with an ellipsis.
CAGE_CHARS: int = 5

#: Sheet-1 drawing-number value, mm. Text starts at x=124 and the
#: block ends at :data:`TITLE_BLOCK_WIDTH_MM` (190).
DRAWING_NUMBER_CELL_WIDTH_MM: float = TITLE_BLOCK_WIDTH_MM - 124.0

#: Continuation drawing-number value, mm. Text starts at x=4 and the
#: CAGE rule is at x=72. Wider than sheet 1's cell, so a number that
#: fits sheet 1 fits the reduced block.
CONTINUATION_DRAWING_NUMBER_CELL_WIDTH_MM: float = (
    TITLE_BLOCK_CAGE_COL_MM - 4.0
)

#: Every *value* row that stores a capital height in
#: ``TITLE_BLOCK_LABELS``. Captions are named separately — they
#: have ``key is None``.
TITLE_BLOCK_FIVE_MM_KEYS: frozenset = (
    TITLE_BLOCK_IDENTIFYING_KEYS
    | TITLE_BLOCK_SECONDARY_KEYS
    | TITLE_BLOCK_LEFTOVER_VALUE_KEYS
    | TITLE_BLOCK_CAGE_KEYS
)

#: The one copy of the Lead's 2026-09-24 reading of the sheet-field
#: and continuation-block lettering. Comments that need the citation
#: point here. ``docs/decisions.md`` holds the decision entry.
LEAD_Y14_1_READING: str = (
    'per Lead reading of ASME Y14.1 / Y14.2, clause to be confirmed'
)

#: ``SHEET n OF m`` capital height, mm. 3.0, not 5.0 and not an em.
#:
#: The height is the Lead reading in :data:`LEAD_Y14_1_READING`.
#: Width is the DejaVu advance table, not ``len * em * 0.6``.
#: "SHEET 99 OF 99" and "SHEET 999 OF 999" at this capital fit the
#: column of the 190 mm frame (text at x=124, right inset 4 mm).
#: The baseline stays 37 mm, the cap top is 40 mm, and the
#: size-value baseline stays 44 mm.
SHEET_FIELD_CAPITAL_MM: float = 3.0

#: The one row that stores :data:`SHEET_FIELD_CAPITAL_MM`. Not part of
#: :data:`TITLE_BLOCK_FIVE_MM_KEYS` — those rows are 5.0 mm.
TITLE_BLOCK_SHEET_CAPITAL_KEYS: frozenset = frozenset({'sheet'})

#: Captions that exist only on the reduced continuation block and
#: letter at 5.0 mm capitals. SCALE is already in
#: :data:`TITLE_BLOCK_CAPTION_KEYS`. The band's caption is SIZE, not
#: SHEET SIZE. CAGE CODE is on this block too, and it letters through
#: :data:`TITLE_BLOCK_CAPTION_KEYS` — the same caption as sheet 1.
CONTINUATION_CAPTION_KEYS: frozenset = frozenset({'SIZE'})


def title_block_size_is_capital_height(key, literal=None) -> bool:
    """True when this row letters at a Y14.2 capital height.

    5.0 mm rows are :data:`TITLE_BLOCK_FIVE_MM_KEYS` and
    :data:`TITLE_BLOCK_CAPTION_KEYS`. ``SHEET n OF m`` is 3.0 mm
    (:data:`TITLE_BLOCK_SHEET_CAPITAL_KEYS`). The reduced block's
    SIZE caption is :data:`CONTINUATION_CAPTION_KEYS`. See
    :data:`LEAD_Y14_1_READING`.
    """
    if key in TITLE_BLOCK_FIVE_MM_KEYS or key in TITLE_BLOCK_SHEET_CAPITAL_KEYS:
        return True
    if key is not None:
        return False
    return (
        literal in TITLE_BLOCK_CAPTION_KEYS
        or literal in CONTINUATION_CAPTION_KEYS
    )


def title_block_em_size(key, size: float, literal=None) -> float:
    """The em an em-based backend should set for this row.

    Identifying fields, secondary values, leftover values in
    :data:`TITLE_BLOCK_LEFTOVER_VALUE_KEYS`, the leftover captions
    in :data:`TITLE_BLOCK_CAPTION_KEYS`, and ``SHEET n OF m``
    (:data:`SHEET_FIELD_CAPITAL_MM`) store a capital height in the
    label table; SVG ``font-size``, reportlab ``setFont`` and TikZ
    ``\\fontsize`` convert it the same way annotation lettering
    does. REV still means the em it has always meant.
    """
    if title_block_size_is_capital_height(key, literal):
        from kenforma.drawing.backend._styles import lettering_em_size
        return lettering_em_size(size)
    return size


#: Lettering height of a note line, mm. A **capital-letter height**
#: matching :data:`TITLE_BLOCK_IDENTIFYING_HEIGHT_MM` — the leftover-4
#: band is wide enough that the wrap still holds 34 characters at
#: this pitch. The general letter floor is 2.5 mm
#: (:data:`TITLE_BLOCK_GENERAL_FLOOR_MM`); 5.0 mm is the title-block
#: capital.
NOTES_TEXT_SIZE_MM: float = TITLE_BLOCK_IDENTIFYING_HEIGHT_MM

#: Left edge of the NOTES band, mm. Full-width under the 26 mm
#: DRAWN / DATE / SHEET SIZE cell, same 4 mm inset the other
#: left-column captions use.
NOTES_TEXT_X_MM: float = 4.0

#: Usable width of the NOTES band, mm. The band spans the block;
#: text starts at :data:`NOTES_TEXT_X_MM` and stops 4 mm
#: short of the right edge. 52 mm at 5.0 mm capitals could not
#: hold 34 characters (that is why leftover 4 could not share
#: the SHEET SIZE column).
NOTES_CELL_WIDTH_MM: float = (
    TITLE_BLOCK_WIDTH_MM - NOTES_TEXT_X_MM - 4.0
)

#: How many lines the cell has room for. The NOTES cell carries six rows
#: where its neighbours carry four, so its rows are pitched to its own
#: contents (see the three renderers). Raising this means finding the
#: millimetres first.
NOTES_MAX_LINES: int = 3

#: Appended to the last line when the note does not fit. ASCII, not
#: U+2026: the LaTeX backend renders with ``ascii_glyphs``, and an
#: unmapped character there is a compile failure rather than a box.
NOTES_ELLIPSIS: str = '...'

#: General letter floor, mm, for fields the provisional table does
#: not raise. Headings included. Unverified against the standard
#: text; see backlog. Not a citation of a clause.
#:
#: The size actually used is ``max(template nominal, floor)``. A
#: floor above the nominal raises the letter; it is never a shrink
#: target that sits above the nominal. Capital-height rows store a
#: capital, so the floor is a capital height. The revision row
#: stores an em, and the floor is applied to that same stored
#: number.
TITLE_BLOCK_GENERAL_FLOOR_MM: float = 2.5
TITLE_BLOCK_MIN_LETTER_MM: float = TITLE_BLOCK_GENERAL_FLOOR_MM

#: ASME raised floors, mm. Drawing number, CAGE, size (``sheet_size``),
#: rev and title. A/B/C versus D/E, from the sheet-size label.
#: Provisional, unverified against the standard text; see backlog.
TITLE_BLOCK_ASME_ABC_FLOOR_MM: float = 3.0
TITLE_BLOCK_ASME_DE_FLOOR_MM: float = 6.0

#: ASME SCALE value floor on C, D and E sheets, mm (Andrew, 2026-11-24
#: ~15:35 CT: "raise the title-block SCALE value floor to 3.0 mm on
#: C/D/E ASME, keep 2.5 mm on A/B and ISO"). The provisional table's
#: "values at least 2.5 mm on A/B and 3 mm on C/D/E" (Lead,
#: 2026-09-25). Unverified against the standard text; see backlog.
TITLE_BLOCK_ASME_CDE_SCALE_FLOOR_MM: float = 3.0

#: ISO 3098 height for the drawing number and the title, mm.
#: Provisional, unverified against the standard text; see backlog.
#: Every ISO value used here is from the 3098 series (2.5 and 3.5;
#: 1.8, 5 and 7 are the rest of that series and are not a floor).
TITLE_BLOCK_ISO_RAISED_FLOOR_MM: float = 3.5

#: Identifier fields. They shrink to their floor and stop. They are
#: never wrapped and never cut with :data:`NOTES_ELLIPSIS`. If the
#: floor still does not fit, ``check()`` names the field and the
#: text is drawn unwrapped.
TITLE_BLOCK_IDENTIFIER_KEYS: frozenset = frozenset({
    'drawing_number', 'cage', 'sheet_size', 'revision', 'sheet',
})

#: Descriptive fields. Shrink, then a second line, then the ellipsis.
#: Nothing else wraps.
TITLE_BLOCK_DESCRIPTIVE_KEYS: frozenset = frozenset({
    'title', 'customer', 'author', 'material',
})

#: ASME fields on the raised row of the provisional table. ``sheet``
#: is an identifier, so it does not wrap, but its floor is the
#: general 2.5 mm row.
_ASME_RAISED_FLOOR_KEYS: frozenset = frozenset({
    'drawing_number', 'cage', 'sheet_size', 'revision', 'title',
})
_ISO_RAISED_FLOOR_KEYS: frozenset = frozenset({
    'drawing_number', 'title',
})

#: Title-block rule stroke, mm. The divider coordinate is the
#: centreline, so half of this lies inside the cell.
TITLE_BLOCK_RULE_STROKE_MM: float = 0.3

#: Right inset, mm. Matches the 4 mm left inset the labels use
#: (``x - cell_left``). It is wider than half of
#: :data:`TITLE_BLOCK_RULE_STROKE_MM`, which is what keeps ink off
#: the stroke. The fit budgets to ``cell_right -`` this inset.
TITLE_BLOCK_RIGHT_INSET_MM: float = 4.0

#: Vertical ink, as a fraction of the em. The same two fractions
#: ``TestEveryRowStaysInsideItsCell`` uses for the nominal pitch.
#: Width is the DejaVu advance table
#: (:func:`title_block_text_width_mm`) at the em the backends write
#: (:func:`title_block_drawn_em`). SVG, PDF and LaTeX share that
#: rectangle. DXF group 40 is the capital height (the em, on the
#: revision row) in the default ``txt`` style; ``txt`` advance is
#: not this table.
TITLE_BLOCK_CAP_EM: float = 0.72
TITLE_BLOCK_DESCENDER_EM: float = 0.21

#: Ink-to-ink gap when a value wraps onto a second line, mm.
TITLE_BLOCK_MIN_INK_GAP_MM: float = 0.5

#: Characters per line, floored — a partial character does not fit.
#: Counted at the capital em the note lines actually letter at, so
#: a 5.0 mm face in the wide band still holds the 34-character
#: draft-marking floor the 52 mm cell had at 2.5 mm em.
#:
#: The 0.731 is ``CAPITAL_HEIGHT_PER_EM``, inlined so this module
#: does not import ``backend._styles`` at load time (``svg.py``
#: imports us; ``backend/__init__.py`` imports ``svg``).
#: ``tests/test_drawing_title_block.py`` pins the result against
#: ``lettering_em_size``.
NOTES_CHARS_PER_LINE: int = int(
    NOTES_CELL_WIDTH_MM // (
        (NOTES_TEXT_SIZE_MM / 0.731) * FCF_CHAR_WIDTH_FACTOR)
)

#: Ink budget of the revision value, mm. Text starts at x=124 and
#: stops :data:`TITLE_BLOCK_RIGHT_INSET_MM` short of the frame.
#: On an ASME A/B/C sheet the placed size is the 3 mm floor, above
#: the 2.5 mm nominal em. ``REV AA — DRAFT: GD&T NOT TYPESET`` is
#: 58.1 mm of DejaVu ink at that em: it fits this budget and did not
#: fit the 52 mm budget of the 180 mm frame, which is why the frame
#: is 190 mm. A D/E sheet's 6 mm floor still does not fit; ``check()``
#: names ``revision``. The row does not wrap.
REVISION_CELL_WIDTH_MM: float = (
    TITLE_BLOCK_WIDTH_MM - 124.0 - TITLE_BLOCK_RIGHT_INSET_MM
)
REVISION_TEXT_SIZE_MM: float = 2.5

#: Historical character count at the 2.5 mm em and the 0.6 factor.
#: Not the ink capacity. The fit measures DejaVu advances against
#: :data:`REVISION_CELL_WIDTH_MM`. The D5 wording was 32 characters,
#: which with ``REV `` made 36 and ran off the sheet; the marking
#: was shortened. Tests of the field measure the ink, not this count.
REVISION_CELL_CHARS: int = int(
    52.0 // (REVISION_TEXT_SIZE_MM * FCF_CHAR_WIDTH_FACTOR)
)

#: The horizontal rule that closes the block's top row, title-block-local
#: mm. Named because the revision line sits directly on top of it and the
#: two numbers have to be reasoned about together — which, while they were
#: literals in four separate places, they were not.
#:
#: **40, not 37, then lifted with the leftover-4 band.** #593
#: dropped this from 37 → 34 mm so a 5.0 mm capital drawing-number
#: and the REV line both fitted inside the 50 mm block. The leftover
#: secondary values needed the extra
#: :data:`TITLE_BLOCK_SECONDARY_LIFT_MM` in the bottom cell, so the
#: divider (and the identifying pitch above it) lifted with the
#: block. The leftover-7 top row needed
#: :data:`TITLE_BLOCK_TOP_LIFT_MM` *above* this divider — the
#: divider stays 14 mm above the title-row floor so the title row
#: stays 14 mm. The leftover-4 NOTES band sits *below* the 26 mm
#: cell, so this divider lifts with that band. The top cell is
#: then still 22 mm.
TITLE_BLOCK_TOP_ROW_DIVIDER_MM: float = (
    34.0 + TITLE_BLOCK_SECONDARY_LIFT_MM + TITLE_BLOCK_NOTES_BAND_MM
)

#: Closes the DRAWN / DATE / SHEET SIZE row, title-block-local mm.
#: Was 20 mm in the 50 mm block; lifted with the frame so the
#: secondary values have a 26 mm cell, then lifted again with the
#: leftover-4 NOTES band underneath.
TITLE_BLOCK_BOTTOM_ROW_DIVIDER_MM: float = (
    20.0 + TITLE_BLOCK_SECONDARY_LIFT_MM + TITLE_BLOCK_NOTES_BAND_MM
)

#: Closes the leftover-4 NOTES band, title-block-local mm. The
#: band is 0…this; DRAWN / DATE / SHEET SIZE sit above it.
TITLE_BLOCK_NOTES_DIVIDER_MM: float = TITLE_BLOCK_NOTES_BAND_MM

#: Baseline of ``SHEET n OF m`` in the SHEET SIZE column, mm.
#: One caption/value pitch (7 mm) under the size letter. The line
#: letters at :data:`SHEET_FIELD_CAPITAL_MM` (3.0 mm capital, cap
#: top 40 mm). The size value stays one pitch above, baseline 44 mm.
#: A one-sheet render moves no existing row — only this line's
#: font size changes. The frame width is :data:`TITLE_BLOCK_WIDTH_MM`.
SHEET_FIELD_BASELINE_MM: float = TITLE_BLOCK_NOTES_DIVIDER_MM + 7.0

#: How far the revision line's baseline must sit above the divider it
#: shares a cell edge with — **0.6 × the lettering height**, which for
#: 2.5 mm text is 1.5 mm.
#:
#: Named because it was 0.5 mm by accident in three backends and
#: **−1.0 mm** in the SVG template, where the y=37 divider struck the
#: glyphs through on every sheet ever rendered — the same fault
#: ``NOTES_LINE_ROWS`` was written to avoid one cell over, "text that
#: does not cross a border". Two backends had it wrong in opposite
#: directions since ``22b0d45`` (Phase D3) and **nothing compared
#: them**, which is the actual defect: the note's three rows are pinned
#: across backends by ``TestNotesWrapParity`` and no other row was
#: pinned to anything. ``TestTheTemplateRowsAreTheSharedRows`` closes
#: that half; this constant closes the number.
#:
#: 0.6 rather than a millimetre count so it follows the lettering if
#: ``REVISION_TEXT_SIZE_MM`` ever moves. It is comfortably more than a
#: descender (~0.21 em), which the field cannot produce anyway — a
#: revision level is uppercase by ``validate_revision_letter`` and the
#: draft marking is a constant — but a rule that only holds because of
#: a fact somewhere else is a rule waiting to be broken.
REVISION_BASELINE_CLEARANCE_MM: float = 0.6 * REVISION_TEXT_SIZE_MM

#: Extra millimetres REV sits above that clearance so a hypothetical
#: 5.0 mm capital still clears PROJECTION's cap line on the title-row
#: side of the divider. The 0.6×em clearance only covers the 2.5 mm
#: em REV actually letters at; leftover 7 measures neighbours at
#: 5.0 mm, and 1.5 mm above the divider leaves a 0.06 mm gap. REV
#: stays em-sized; this only names the leftover-7 pitch.
REVISION_FIVE_MM_CLEARANCE_MM: float = 0.5

#: Where the revision line's baseline therefore is. **Derived, not
#: typed** — that is the whole point of the two constants above, and the
#: reason this is a name rather than a fifth copy of a number.
#: ``TITLE_BLOCK_LABELS`` and ``backend/pdf.py`` both read it; the SVG
#: template cannot, so a test compares the template to the table.
REVISION_BASELINE_MM: float = (
    TITLE_BLOCK_TOP_ROW_DIVIDER_MM
    + REVISION_BASELINE_CLEARANCE_MM
    + REVISION_FIVE_MM_CLEARANCE_MM
)

#: What the template puts in front of the field's value.
REVISION_FIELD_PREFIX: str = 'REV '

#: What joins the revision level to the draft marking when a GD&T draft
#: carries both. An em-dash, and the marking itself uses a colon rather
#: than a second one for that reason.
REVISION_MARKING_SEPARATOR: str = ' — '


#: ``(baseline y, slot key)`` per note line, in title-block-local mm,
#: top down at 7 mm pitch (the same caption/value pitch DRAWN / DATE
#: use at 5.0 mm). The PDF and LaTeX backends import this rather
#: than each spelling the rows out; the SVG template mirrors it, and
#: ``tests/test_drawing_title_block.py`` fails if it stops matching.
#:
#: The bottom line's baseline is 2 mm above the cell floor, which is
#: where a 5.0 mm capital's descenders stop — the point of this
#: exercise is text that does not cross a border.
NOTES_LINE_ROWS: tuple = (
    (16.0, 'notes_1'),
    (9.0, 'notes_2'),
    (2.0, 'notes_3'),
)

#: NOTES caption baseline in the leftover-4 band, 7 mm above
#: ``notes_1`` — the same caption/value pitch as TITLE / DRAWN.
NOTES_CAPTION_Y_MM: float = 23.0


def _wrap_paragraph(text: str, width: int) -> list:
    """Greedy word wrap of one whitespace-normalised paragraph.

    A word longer than ``width`` is hard-split rather than allowed to
    overhang: an unbroken 60-character part number is exactly the input
    that put the note through the sheet border in the first place.
    """
    lines: list = []
    current = ''
    for word in text.split():
        while len(word) > width:
            head, word = word[:width], word[width:]
            if current:
                lines.append(current)
                current = ''
            lines.append(head)
        if not current:
            current = word
        elif len(current) + 1 + len(word) <= width:
            current += ' ' + word
        else:
            lines.append(current)
            current = word
    if current:
        lines.append(current)
    return lines


def wrap_notes(text, *, width: int = NOTES_CHARS_PER_LINE,
               max_lines: int = NOTES_MAX_LINES,
               ellipsis: str = NOTES_ELLIPSIS) -> list:
    """Split a note into the lines the NOTES cell can hold.

    Explicit newlines are hard breaks; every other whitespace run
    collapses to one space — a stray newline reaching a backend is a
    broken SVG attribute or a TeX comment that swallows the rest of the
    document, so it never gets that far.

    Beyond ``max_lines`` the note is elided rather than dropped or
    overflowed: the last line ends in ``ellipsis`` so the sheet says the
    note is longer than the cell instead of quietly lying about it.

    Returns a list of at most ``max_lines`` strings, each at most
    ``width`` characters. An empty or missing note returns ``[]``.
    """
    if text is None:
        return []
    raw = str(text)
    if not raw.strip():
        return []

    lines: list = []
    for paragraph in raw.splitlines():
        if paragraph.strip():
            lines += _wrap_paragraph(paragraph, width)

    if len(lines) <= max_lines:
        return lines

    kept = lines[:max_lines]
    last = kept[-1]
    room = width - len(ellipsis)
    kept[-1] = (last[:room].rstrip() + ellipsis) if room > 0 else last[:width]
    return kept


# ── Drawing → slot dict ───────────────────────────────────────────────────────

def format_sheet_field(index: int, count: int) -> str:
    """The title-block spelling of sheet *n* of *m*.

    One string, not a caption plus a value: Y14.1 prints ``SHEET 2 OF 4``
    as the field a reader scans for, and every backend draws that
    string from the ``sheet`` slot.
    """
    return f'SHEET {index} OF {count}'


def sheet_position(drawing) -> tuple:
    """``(index, count)`` — 1-based sheet number and how many there are.

    A drawing with no continuation sheets is sheet 1 of 1. A
    continuation face (``DrawingSheet``) reports its place in
    ``owner.sheets``. A stand-in that has no ``sheets`` attribute is
    one sheet, which is what every drawing was before the container
    existed.
    """
    owner = getattr(drawing, 'owner', None)
    host = drawing if owner is None else owner
    sheets = getattr(host, 'sheets', None)
    if not sheets:
        return 1, 1
    sheets = tuple(sheets)
    if owner is None:
        return 1, len(sheets)
    for index, face in enumerate(sheets, start=1):
        if face is drawing:
            return index, len(sheets)
    return 1, len(sheets)


def slots_for_drawing(drawing: 'Drawing', *,
                      backend_name: str = None) -> dict:
    """Build the canonical slot dict from a ``Drawing``.

    Pulls every Y14-relevant field off the Drawing's metadata, sheet,
    and (when set) release info. Returns a dict ready to pass to
    ``render``.

    The slot names are the canonical set for the built-in Y14.1
    template. Custom templates may use a subset, a superset, or
    different names entirely — ``render`` is name-agnostic.

    ``backend_name`` lets the revision field carry the draft marking
    of design doc §6: a drawing whose GD&T was drawn by a backend that
    cannot typeset it is stamped, so a plain-font feature control frame
    is never mistakable for release output. Backends pass their own
    name; omitting it means "do not mark", which is what a caller
    building slots outside a render wants.
    """
    md = drawing.metadata
    sh = drawing.sheet

    today_iso = _date.today().isoformat()
    date_str = md.date.isoformat() if md.date else today_iso

    slots = {
        # Drawing identification
        'title':          md.title,
        'drawing_number': md.drawing_number,
        # D6 item 5: the declared history feeds the field. An author
        # who set `metadata.revision` by hand still wins — a sheet that
        # documents a different revision from the live part is a real
        # case, and the metadata field predates the history.
        'revision':       md.revision or drawing.current_revision(),
        'author':         md.author,
        'date':           date_str,
        'customer':       _customer_for(drawing),
        'notes':          md.notes,
        # Optional. None and a blank string both leave the cell empty.
        # The caption is not this slot, so an unset code never prints
        # the characters "None".
        'cage':           _cage_code(getattr(md, 'cage', None)),

        # Sheet info. ``sheet`` is "SHEET n OF m", filled from this
        # face's place in the drawing. An override still wins — it is
        # applied below, with the rest of the slot dict.
        'sheet_size':     _sheet_size_label(sh),
        # A numeric scale reads as a ratio, as the fit warning spells
        # it: 0.8 is '1:1.25', not '0.8' (Lead 2 Q1, #4348).
        'scale':          sheet_scale_words(sh.scale, sh),
        'projection':     _projection_label(sh.projection),
        'sheet':          format_sheet_field(*sheet_position(drawing)),

        # Convenience: the slot overrides from Sheet take precedence,
        # so the user can override anything via:
        #   Sheet.B(title_block_slot_overrides={'classification': 'ITAR'})
    }
    # The draft marking goes in before the user's overrides, so an
    # author who deliberately sets `revision` still wins — but they
    # have to say so, rather than getting an unmarked draft by
    # accident.
    from kenforma.drawing.document import DRAFT_GDT_MARKING, RELEASE_BACKEND

    if backend_name is not None and backend_name != RELEASE_BACKEND \
            and getattr(drawing, 'has_gdt', lambda: False)():
        # Both, now that both fit. This was tried when D6 item 5 wired
        # the revision field up, and reverted on seeing the render: the
        # cell holds 34 characters and 'REV ' plus the old 32-character
        # marking was already 36 before a letter joined it. Andrew's
        # answer was to shorten the marking, so the letter — which is
        # what a reader came to this field for — no longer has to be
        # dropped to make room for the warning they must not miss.
        from kenforma.drawing.revision import ORIGINAL_ISSUE

        current = slots.get('revision')
        slots['revision'] = (
            DRAFT_GDT_MARKING if not current or current == ORIGINAL_ISSUE
            else f'{current}{REVISION_MARKING_SEPARATOR}'
                 f'{DRAFT_GDT_MARKING}')

    slots.update(sh.title_block_slot_overrides)

    # The author's string is stored whole. Shrink, a second line, and
    # the ellipsis are applied when the field is placed
    # (``title_block_placed_runs``), so every backend draws the same
    # fitted lines. Cutting the slot here used to drop characters
    # before a smaller face had been tried.

    # Wrapped *after* the overrides, so a note set through
    # Sheet(title_block_slot_overrides={'notes': ...}) reaches the sheet
    # wrapped rather than as the one long line that used to run off it.
    # An override that names a `notes_N` slot directly still wins — it is
    # the only way to hand-set a line, and taking it away would make the
    # override dict a liar.
    lines = wrap_notes(slots.get('notes'))
    for i in range(NOTES_MAX_LINES):
        key = f'notes_{i + 1}'
        if key not in sh.title_block_slot_overrides:
            slots[key] = lines[i] if i < len(lines) else ''

    return slots


@dataclass(frozen=True)
class TitleBlockRun:
    """One line of title-block text, in title-block-local millimetres.

    ``size_mm`` is a capital height when ``capital`` is true and an em
    otherwise — the same convention as ``TITLE_BLOCK_LABELS``. ``cell``
    is the divider rectangle of the nominal row, and every line of a
    wrapped value keeps that rectangle even if its baseline moves.
    """

    text: str
    x: float
    baseline: float
    size_mm: float
    capital: bool
    bold: bool
    grey: bool
    key: str | None
    name: str
    nominal_x: float
    nominal_baseline: float
    nominal_size_mm: float
    cell: tuple
    truncated: bool
    #: True when an identifier was drawn unwrapped because it does not
    #: fit at its floor. ``check()`` names that field.
    overflow: bool = False


def title_block_drawn_em(size_mm: float, *, capital: bool) -> float:
    """The em SVG, PDF and LaTeX write for this row, in millimetres.

    DXF group 40 stores the capital height (or the em, on the revision
    row). The width estimate still uses this em: it is
    ``lettering_em_size`` for a capital-height row, passed through
    ``fmt`` so a width read back from a ``font-size`` attribute is the
    width this function returns. All four backends call it; none of
    them measure a font themselves.
    """
    from kenforma.drawing.backend._styles import fmt, lettering_em_size

    em = lettering_em_size(size_mm) if capital else float(size_mm)
    return float(fmt(em))


def title_block_glyph_advance_em(codepoint: int, *, bold: bool) -> float:
    """Advance of one codepoint, in em, for the face the PDF draws.

    DejaVu Sans Bold when ``bold`` is set, DejaVu Sans otherwise.
    A codepoint the face does not contain is 1.0 em.
    """
    from kenforma.drawing.layout._dejavu_advances import (
        BOLD_ADVANCES,
        REGULAR_ADVANCES,
        UNITS_PER_EM,
    )

    table = BOLD_ADVANCES if bold else REGULAR_ADVANCES
    units = table.get(int(codepoint))
    if units is None:
        return 1.0
    return units / UNITS_PER_EM


def title_block_text_width_mm(text: str, size_mm: float, *,
                               capital: bool, bold: bool = False) -> float:
    """Width of ``text`` at ``size_mm``, by the one title-block rule.

    Sum of per-codepoint DejaVu advances times
    :func:`title_block_drawn_em`. Bold rows use DejaVu Sans Bold,
    which is the face the PDF backend draws for those rows. Unknown
    codepoints take 1.0 em. SVG, PDF, LaTeX and DXF all place from
    this width, so there is one answer.

    DXF group 40 is the capital height in the default ``STANDARD``
    style (``txt``), or the em on the revision row. ``txt``'s advance
    per capital is not this table, and this function does not claim
    that DXF ink matches the DejaVu width within 0.05 mm.
    """
    em = title_block_drawn_em(size_mm, capital=capital)
    return em * sum(
        title_block_glyph_advance_em(ord(ch), bold=bold) for ch in str(text)
    )


def title_block_text_extent_at_em(x: float, baseline: float, text: str,
                                   em: float, *, capital: bool,
                                   bold: bool = False) -> tuple:
    """Ink rectangle for text drawn at ``em`` millimetres.

    ``em`` is the number an SVG ``font-size``, a reportlab ``setFont``
    or a TikZ ``\\fontsize`` writes. Width is the DejaVu advance sum
    at that em (:func:`title_block_text_width_mm`). Capital-height
    rows take their cap from ``em * CAPITAL_HEIGHT_PER_EM``; the
    revision row takes it from :data:`TITLE_BLOCK_CAP_EM`.
    """
    from kenforma.drawing.backend._styles import CAPITAL_HEIGHT_PER_EM

    em = float(em)
    width = em * sum(
        title_block_glyph_advance_em(ord(ch), bold=bold) for ch in str(text)
    )
    if capital:
        ymin = baseline - TITLE_BLOCK_DESCENDER_EM * em
        ymax = baseline + em * CAPITAL_HEIGHT_PER_EM
    else:
        ymin = baseline - TITLE_BLOCK_DESCENDER_EM * em
        ymax = baseline + TITLE_BLOCK_CAP_EM * em
    return (x, ymin, x + width, ymax)


def title_block_text_extent(x: float, baseline: float, text: str,
                             size_mm: float, *, capital: bool,
                             bold: bool = False) -> tuple:
    """``(xmin, ymin, xmax, ymax)`` of the ink, title-block-local mm.

    The em is :func:`title_block_drawn_em`, so a rectangle measured
    from a rendered ``font-size`` and a rectangle measured from the
    placement agree.
    """
    return title_block_text_extent_at_em(
        x, baseline, text,
        title_block_drawn_em(size_mm, capital=capital),
        capital=capital,
        bold=bold,
    )


def title_block_ink_right(cell_right: float) -> float:
    """Right edge of the ink, short of the rule centreline.

    The clearance is the larger of :data:`TITLE_BLOCK_RIGHT_INSET_MM`
    and half of :data:`TITLE_BLOCK_RULE_STROKE_MM`. The inset is 4 mm,
    the same as the left inset, and it clears the 0.3 mm stroke.
    """
    clearance = max(
        TITLE_BLOCK_RIGHT_INSET_MM,
        TITLE_BLOCK_RULE_STROKE_MM / 2.0,
    )
    return float(cell_right) - clearance


def title_block_standard(sheet) -> str:
    """``'asme'`` or ``'iso'`` from the projection, until ``Sheet.standard``.

    ``third_angle`` is the ASME proxy and ``first_angle`` is the ISO
    proxy, the same key as #2661.
    """
    projection = getattr(sheet, 'projection', None) or 'third_angle'
    if projection == 'first_angle':
        return 'iso'
    return 'asme'


def title_block_letter_floor_mm(sheet, key) -> float:
    """Provisional minimum for ``key``, in the row's stored unit.

    Unverified against the standard text; see backlog. ASME raised
    fields are 3 mm on A/B/C and 6 mm on D/E. ISO drawing number and
    title are 3.5 mm. The ASME SCALE value is 3 mm on C/D/E. Everything
    else, headings included, is 2.5 mm. The standard comes from
    :func:`title_block_standard`.
    """
    if title_block_standard(sheet) == 'iso':
        if key in _ISO_RAISED_FLOOR_KEYS:
            return TITLE_BLOCK_ISO_RAISED_FLOOR_MM
        return TITLE_BLOCK_GENERAL_FLOOR_MM
    label = _sheet_size_label(sheet) if sheet is not None else ''
    if key in _ASME_RAISED_FLOOR_KEYS and label in ('D', 'E'):
        return TITLE_BLOCK_ASME_DE_FLOOR_MM
    if key in _ASME_RAISED_FLOOR_KEYS:
        return TITLE_BLOCK_ASME_ABC_FLOOR_MM
    if key == 'scale' and label in ('C', 'D', 'E'):
        return TITLE_BLOCK_ASME_CDE_SCALE_FLOOR_MM
    return TITLE_BLOCK_GENERAL_FLOOR_MM


def title_block_cell_rect(x: float, baseline: float, dividers,
                           width: float, height: float) -> tuple:
    """The divider rectangle that contains the point ``(x, baseline)``.

    ``(xmin, ymin, xmax, ymax)``. The probe sits just to the right of
    ``x`` so a glyph that starts on an inset, not on the rule, is
    charged to the cell it is drawn in. The sheet border of the block
    is the outer edge: ``0``, ``width``, ``0``, ``height``.
    """
    probe_x = x + 1e-6
    probe_y = baseline
    xs = [0.0, float(width)]
    ys = [0.0, float(height)]
    for (x0, y0), (x1, y1) in dividers:
        if abs(x0 - x1) < 1e-9:
            lo, hi = (y0, y1) if y0 <= y1 else (y1, y0)
            if lo < probe_y < hi:
                xs.append(x0)
        elif abs(y0 - y1) < 1e-9:
            lo, hi = (x0, x1) if x0 <= x1 else (x1, x0)
            if lo < probe_x < hi:
                ys.append(y0)
    left = max(value for value in xs if value <= probe_x)
    right = min(value for value in xs if value >= probe_x)
    bottom = max(value for value in ys if value <= probe_y)
    top = min(value for value in ys if value >= probe_y)
    return (left, bottom, right, top)


def _extent_inside(extent, cell) -> bool:
    """Ink lies in the cell, on the inset rectangle, with no slack.

    The right edge is :func:`title_block_ink_right`, not the rule
    centreline. There is no fit epsilon: a width that only fits by
    being 0.05 mm past the rule does not fit.
    """
    x0, y0, x1, y1 = extent
    c0, d0, c1, d1 = cell
    return (
        x0 >= c0 and y0 >= d0
        and x1 <= title_block_ink_right(c1) and y1 <= d1
    )


def _field_text(key, literal, slots) -> str:
    if key is None:
        return literal or ''
    if literal is None:
        value = slots.get(key)
        return '' if value is None else str(value)
    return literal.format(value=slots.get(key) or '')


def _width_mm(text, size, capital, bold) -> float:
    return title_block_text_width_mm(
        text, size, capital=capital, bold=bold)


def _fits_width(text, size, capital, bold, budget) -> bool:
    """One line's ink ends on or before the inset. No epsilon."""
    if not text:
        return True
    return _width_mm(text, size, capital, bold) <= budget


def _shrunk_size(text, budget, nominal, capital, bold, minimum):
    """Largest size in ``[minimum, nominal]`` whose one line fits.

    Returns ``minimum`` when even that size is wider than ``budget``.
    The caller treats that as "shrink reached the floor and the line
    still does not fit". Skipping this function leaves the starting
    size in place, and the line stays past the inset.
    """
    if _width_mm(text, minimum, capital, bold) > budget:
        return minimum
    lo = minimum
    hi = nominal
    best = minimum
    for _ in range(48):
        mid = (lo + hi) / 2.0
        if _width_mm(text, mid, capital, bold) <= budget:
            best = mid
            lo = mid
        else:
            hi = mid
    return best


def _hard_chunks(word, budget, size, capital, bold):
    if _width_mm(word, size, capital, bold) <= budget:
        return [word]
    chunks = []
    rest = word
    while rest:
        if _width_mm(rest, size, capital, bold) <= budget:
            chunks.append(rest)
            break
        lo, hi = 1, len(rest)
        while lo < hi:
            mid = (lo + hi + 1) // 2
            if _width_mm(rest[:mid], size, capital, bold) <= budget:
                lo = mid
            else:
                hi = mid - 1
        if lo < 1:
            chunks.append(rest[:1])
            rest = rest[1:]
            continue
        chunks.append(rest[:lo])
        rest = rest[lo:]
    return chunks


def _wrap_measured(text, budget, size, capital, bold):
    """Greedy wrap. Every returned line is at most ``budget`` wide."""
    words = str(text).split()
    if not words:
        return []
    lines = []
    current = ''
    for word in words:
        for piece in _hard_chunks(word, budget, size, capital, bold):
            candidate = piece if not current else current + ' ' + piece
            if _width_mm(candidate, size, capital, bold) <= budget:
                current = candidate
            else:
                if current:
                    lines.append(current)
                current = piece
    if current:
        lines.append(current)
    return lines


def _ellipsis_line(text, budget, size, capital, bold):
    """``text`` cut so ``text + ellipsis`` is at most ``budget`` wide."""
    ellipsis = NOTES_ELLIPSIS
    if _width_mm(text, size, capital, bold) <= budget:
        return text
    if _width_mm(ellipsis, size, capital, bold) > budget:
        return _hard_chunks(text, budget, size, capital, bold)[0]
    lo, hi = 0, len(text)
    best = ellipsis
    while lo <= hi:
        mid = (lo + hi) // 2
        candidate = text[:mid].rstrip() + ellipsis
        if _width_mm(candidate, size, capital, bold) <= budget:
            best = candidate
            lo = mid + 1
        else:
            hi = mid - 1
    return best


def _force_ellipsis(text, budget, size, capital, bold):
    """A line that ends in the marker and is at most ``budget`` wide."""
    ellipsis = NOTES_ELLIPSIS
    if _width_mm(ellipsis, size, capital, bold) > budget:
        return _hard_chunks(text or ellipsis, budget, size, capital, bold)[0]
    lo, hi = 0, len(text)
    best = ellipsis
    while lo <= hi:
        mid = (lo + hi) // 2
        candidate = text[:mid].rstrip() + ellipsis
        if _width_mm(candidate, size, capital, bold) <= budget:
            best = candidate
            lo = mid + 1
        else:
            hi = mid - 1
    return best


def _with_ellipsis(lines, budget, size, capital, bold):
    kept = list(lines[:2])
    if not kept:
        return [NOTES_ELLIPSIS]
    kept[-1] = _force_ellipsis(kept[-1], budget, size, capital, bold)
    return kept


def _ink_below(size, capital):
    return (TITLE_BLOCK_DESCENDER_EM
            * title_block_drawn_em(size, capital=capital))


def _ink_above(size, capital):
    from kenforma.drawing.backend._styles import CAPITAL_HEIGHT_PER_EM

    em = title_block_drawn_em(size, capital=capital)
    if capital:
        return em * CAPITAL_HEIGHT_PER_EM
    return TITLE_BLOCK_CAP_EM * em


def _place_two(baseline, size, capital, ymin, ymax):
    """Baselines ``(upper, lower)`` inside ``[ymin, ymax]``, or None.

    The nominal baseline is kept for the upper line when the lower
    line still clears ``ymin``. Otherwise both lines pack up from
    ``ymin``.
    """
    above = _ink_above(size, capital)
    below = _ink_below(size, capital)
    pitch = below + above + TITLE_BLOCK_MIN_INK_GAP_MM
    if pitch <= 0:
        return None

    def _ok(upper, lower):
        if upper + above > ymax:
            return False
        if lower - below < ymin:
            return False
        if (upper - below) - (lower + above) < TITLE_BLOCK_MIN_INK_GAP_MM:
            return False
        return True

    lower = baseline - pitch
    if _ok(baseline, lower):
        return (baseline, lower)
    upper = ymin + below + pitch
    lower = ymin + below
    if _ok(upper, lower):
        return (upper, lower)
    return None


def _band_limits(cell, baseline, siblings):
    ymin, ymax = cell[1], cell[3]
    gap = TITLE_BLOCK_MIN_INK_GAP_MM
    for sib_baseline, sib_size, sib_capital in siblings:
        if sib_baseline > baseline:
            ink_lo = sib_baseline - _ink_below(sib_size, sib_capital)
            ymax = min(ymax, ink_lo - gap)
        elif sib_baseline < baseline:
            ink_hi = sib_baseline + _ink_above(sib_size, sib_capital)
            ymin = max(ymin, ink_hi + gap)
    return ymin, ymax


def _runs_for(lines, baselines, size, item, truncated, *, overflow=False):
    out = []
    for text, baseline in zip(lines, baselines):
        out.append(TitleBlockRun(
            text=text,
            x=item['x'],
            baseline=baseline,
            size_mm=size,
            capital=item['capital'],
            bold=item['bold'],
            grey=item['grey'],
            key=item['key'],
            name=item['name'],
            nominal_x=item['x'],
            nominal_baseline=item['y'],
            nominal_size_mm=item['size'],
            cell=item['cell'],
            truncated=truncated,
            overflow=overflow,
        ))
    return out


def _warn_truncated(name, lines):
    shown = lines[0] if len(lines) == 1 else ' / '.join(lines)
    logger.warning(
        'title block %s does not fit its cell and was truncated to %r',
        name, shown,
    )


def _warn_unwrapped(name, text):
    """The silent fallthrough: the whole string is drawn anyway."""
    logger.warning(
        'title block %s does not fit its cell; drawing %r unwrapped',
        name, text,
    )


def _lines_fit(item, lines, baselines, size, cell):
    x = item['x']
    capital = item['capital']
    bold = item['bold']
    extents = [
        title_block_text_extent(
            x, baseline, line, size, capital=capital, bold=bold)
        for baseline, line in zip(baselines, lines)
    ]
    return all(_extent_inside(ext, cell) for ext in extents)


def _fit_field(item, siblings, floor):
    """Place one field. Identifiers only shrink; descriptions may wrap.

    The starting size is ``max(nominal, floor)``. A floor above the
    nominal raises the letter. Shrink stops at the floor. Notes are
    exempt: their wrap already ran, and one line must not shrink
    alone. Descriptive fields (title, customer, author, material)
    then wrap and, if needed, take an ellipsis. Anything else that
    still does not fit is drawn unwrapped, with a warning.
    """
    text = item['text']
    baseline = item['y']
    nominal = float(item['size'])
    capital = item['capital']
    bold = item['bold']
    cell = item['cell']
    key = item['key']
    minimum = float(floor)
    size0 = max(nominal, minimum)
    budget = title_block_ink_right(cell[2]) - item['x']
    if budget <= 0 or not text:
        return []
    if key in TITLE_BLOCK_NOTES_KEYS:
        return _runs_for([text], [baseline], nominal, item, False)
    if _fits_width(text, size0, capital, bold, budget):
        return _runs_for([text], [baseline], size0, item, False)

    size = size0
    if size0 > minimum + 1e-12:
        size = _shrunk_size(
            text, budget, size0, capital, bold, minimum)
        if _fits_width(text, size, capital, bold, budget):
            return _runs_for([text], [baseline], size, item, False)

    if key in TITLE_BLOCK_IDENTIFIER_KEYS:
        return _runs_for(
            [text], [baseline], minimum, item, False, overflow=True)
    if key not in TITLE_BLOCK_DESCRIPTIVE_KEYS:
        _warn_unwrapped(item['name'], text)
        return _runs_for([text], [baseline], minimum, item, False)

    ymin, ymax = _band_limits(cell, baseline, siblings)
    lines = _wrap_measured(text, budget, minimum, capital, bold)
    if len(lines) == 2:
        placed = _place_two(baseline, minimum, capital, ymin, ymax)
        if placed is not None and _lines_fit(
                item, lines, placed, minimum, cell):
            return _runs_for(lines, list(placed), minimum, item, False)
    if len(lines) > 2:
        lines = _with_ellipsis(lines, budget, minimum, capital, bold)
        if len(lines) == 2:
            placed = _place_two(baseline, minimum, capital, ymin, ymax)
            if placed is not None and _lines_fit(
                    item, lines, placed, minimum, cell):
                _warn_truncated(item['name'], lines)
                return _runs_for(
                    lines, list(placed), minimum, item, True)
    clipped = _ellipsis_line(text, budget, minimum, capital, bold)
    if _fits_width(clipped, minimum, capital, bold, budget):
        extent = title_block_text_extent(
            item['x'], baseline, clipped, minimum,
            capital=capital, bold=bold)
        if _extent_inside(extent, cell):
            _warn_truncated(item['name'], [clipped])
            return _runs_for([clipped], [baseline], minimum, item, True)

    _warn_unwrapped(item['name'], text)
    return _runs_for([text], [baseline], size0, item, False)


def title_block_placed_runs(drawing, *, backend_name=None, slots=None):
    """The lines every backend draws for this sheet's title block.

    SVG, PDF, LaTeX and DXF consume this tuple. A second measurement
    in a backend would be a second answer. The width is the DejaVu
    advance table. DXF group 40 still stores the placed capital (the
    em, on the revision row) in the default ``txt`` style; that
    face's advance is not the DejaVu table, so DXF ink is not claimed
    to match within 0.05 mm.
    """
    if slots is None:
        slots = slots_for_drawing(drawing, backend_name=backend_name)
    cage = slots.get('cage')
    if cage and len(str(cage)) > CAGE_CHARS:
        logger.warning(
            'title block cage is %d characters; a CAGE code is %d (%r)',
            len(str(cage)), CAGE_CHARS, cage,
        )
    width, height, dividers, labels = title_block_spec(drawing.sheet)
    prepared = []
    for x, y, key, size, bold, literal in labels:
        text = _field_text(key, literal, slots)
        capital = title_block_size_is_capital_height(key, literal)
        cell = title_block_cell_rect(x, y, dividers, width, height)
        prepared.append({
            'x': x,
            'y': y,
            'key': key,
            'size': size,
            'bold': bold,
            'grey': literal is not None,
            'capital': capital,
            'text': text,
            'name': key if key is not None else literal,
            'cell': cell,
        })
    runs = []
    for item in prepared:
        if not item['text']:
            continue
        siblings = []
        for other in prepared:
            if other is item or not other['text']:
                continue
            if _same_cell(other['cell'], item['cell']):
                siblings.append((other['y'], other['size'], other['capital']))
        floor = title_block_letter_floor_mm(drawing.sheet, item['key'])
        runs.extend(_fit_field(item, siblings, floor))
    return tuple(runs)


def title_block_check_findings(drawing):
    """``(kind, field)`` pairs for :func:`kenforma.drawing.commands.check`.

    ``title_block_cage`` is a CAGE code longer than :data:`CAGE_CHARS`.
    ``title_block_identifier`` is an identifier that does not fit at
    its floor; the text is drawn unwrapped and the field is named.

    The placement uses backend ``svg``. PDF, LaTeX and DXF stamp the
    same GD&T draft marking on a non-release export, so the check sees
    the revision text those backends draw.
    """
    slots = slots_for_drawing(drawing, backend_name='svg')
    found = []
    cage = slots.get('cage')
    if cage and len(str(cage)) > CAGE_CHARS:
        found.append(('title_block_cage', 'cage'))
    seen = set()
    for run in title_block_placed_runs(
            drawing, backend_name='svg', slots=slots):
        if run.overflow and run.key and run.key not in seen:
            seen.add(run.key)
            found.append(('title_block_identifier', run.key))
    return tuple(found)


def _same_cell(a, b) -> bool:
    return all(abs(left - right) < 1e-6 for left, right in zip(a, b))


def _cage_code(value):
    """The CAGE code to print, or ``None`` when the cell stays blank.

    ``None`` and a blank string both print nothing. Callers that have
    not grown a ``cage`` attribute (an older metadata object, a
    duck-typed stand-in) read as unset. The title-block label is a
    caption, drawn whether or not this returns a code.
    """
    if value is None:
        return None
    text = str(value).strip()
    return text or None


def _customer_for(drawing) -> str:
    """The organisation to print, resolved against the drawing's own file.

    ``DrawingMetadata`` fills an unset ``customer`` from
    ``kenforma.toml`` at construction, and at construction the only
    place it can look from is the **working directory** — a bare
    dataclass does not know where its ``.kendraw`` is. That makes the
    stamped organisation depend on where the tool was invoked rather
    than on which project the drawing belongs to: the same file run
    from its own project and from one directory up stamped the
    configured name and the shipped default respectively, measured.

    ``kenforma.toml``'s own comment says it is "found the way git finds
    ``.git``, by walking up from the file being run", and that "two
    people working on the same repository stamp identical output".
    This is where that becomes true for a drawing: once ``load_part``
    or the runner has told the ``Drawing`` where it came from, the
    fallback is resolved again from there.

    An author who named a customer is never second-guessed —
    ``customer_from_config`` is False for them and this returns their
    string untouched. That is the per-drawing override, and it beats
    the project's name by construction rather than by comparison.
    """
    md = drawing.metadata
    source = getattr(drawing, 'source_path', None)
    # getattr rather than an attribute access: a DrawingMetadata built
    # by an older pickle, or a duck-typed stand-in in a test, has no
    # such flag, and "assume the author meant it" is the safe reading.
    if source is None or not getattr(md, 'customer_from_config', False):
        return md.customer
    return organisation_name(source)


def _sheet_size_label(sheet) -> str:
    """Derive a human-readable sheet-size label from dimensions.

    Best-effort: matches the standard ANSI Y14.1 and Y14.1M sizes by
    width/height (within 0.5 mm tolerance). Falls back to "WxH mm"
    for custom sheets.
    """
    w, h = sheet.width_mm, sheet.height_mm
    # Order matters: check landscape AND portrait of each named size
    candidates = [
        ('A',  8.5 * 25.4, 11.0 * 25.4),
        ('B',   17 * 25.4, 11.0 * 25.4),
        ('C',   22 * 25.4, 17.0 * 25.4),
        ('D',   34 * 25.4, 22.0 * 25.4),
        ('E',   44 * 25.4, 34.0 * 25.4),
        ('A4',  297.0,      210.0),
        ('A3',  420.0,      297.0),
        ('A2',  594.0,      420.0),
        ('A1',  841.0,      594.0),
        ('A0', 1189.0,      841.0),
    ]
    eps = 0.5
    for label, cw, ch in candidates:
        if (abs(w - cw) < eps and abs(h - ch) < eps) or \
           (abs(w - ch) < eps and abs(h - cw) < eps):
            return label
    return f'{w:.0f}×{h:.0f} mm'


def _projection_label(projection: str) -> str:
    """Human-readable projection convention label."""
    return {
        'third_angle': 'Third Angle',
        'first_angle': 'First Angle',
    }.get(projection, projection)


# ── Title-block layout ────────────────────────────────────────────────────────
#
# The Y14.1 block as data rather than as a run of drawing calls, so
# every backend that cannot substitute into the SVG template draws the
# same numbers instead of its own transcription of them.
#
# They lived in ``backend/latex.py`` until the DXF backend became the
# third such consumer and importing the TikZ backend to read a table of
# millimetres stopped being defensible. ``latex.py`` re-exports them, so
# the name it published still resolves.

#: Internal dividers, in title-block-local mm.
TITLE_BLOCK_DIVIDERS: tuple = (
    ((0, TITLE_BLOCK_TOP_ROW_DIVIDER_MM),
     (TITLE_BLOCK_WIDTH_MM, TITLE_BLOCK_TOP_ROW_DIVIDER_MM)),
    ((0, TITLE_BLOCK_BOTTOM_ROW_DIVIDER_MM),
     (TITLE_BLOCK_WIDTH_MM, TITLE_BLOCK_BOTTOM_ROW_DIVIDER_MM)),
    ((0, TITLE_BLOCK_NOTES_DIVIDER_MM),
     (TITLE_BLOCK_WIDTH_MM, TITLE_BLOCK_NOTES_DIVIDER_MM)),
    ((60, TITLE_BLOCK_NOTES_DIVIDER_MM),
     (60, TITLE_BLOCK_BOTTOM_ROW_DIVIDER_MM)),
    ((TITLE_BLOCK_SCALE_COL_MM, TITLE_BLOCK_BOTTOM_ROW_DIVIDER_MM),
     (TITLE_BLOCK_SCALE_COL_MM, TITLE_BLOCK_TOP_ROW_DIVIDER_MM)),
    # Stops at the NOTES band: leftover 4 is full-width, so the
    # x=120 column no longer runs through NOTES.
    ((120, TITLE_BLOCK_NOTES_DIVIDER_MM),
     (120, TITLE_BLOCK_HEIGHT_MM)),
    # Identification row only. Customer text stays at x=4; DRAWING
    # NO. stays at x=124. The rows under y=70 are not split.
    ((TITLE_BLOCK_CAGE_COL_MM, TITLE_BLOCK_TOP_ROW_DIVIDER_MM),
     (TITLE_BLOCK_CAGE_COL_MM, TITLE_BLOCK_HEIGHT_MM)),
)

#: ``(x, y, slot key, size mm, bold, literal)``. A row with a key and a
#: literal formats the literal with ``{value}``; one with only a literal
#: is a fixed caption; one with only a key is the slot's text.
#:
#: The leftover-4 NOTES band carries the caption plus three wrapped
#: lines at a 7 mm pitch. DRAWN / DATE / SHEET SIZE keep the 26 mm
#: cell they had after #629; NOTES no longer shares that column.
#:
#: **The top row is anchored to the divider below it**, unlike every
#: other cell, which hangs from its own top edge. The revision line has
#: to clear the divider by ``REVISION_BASELINE_CLEARANCE_MM``. The
#: identifying values (customer, drawing number, title) letter at
#: :data:`TITLE_BLOCK_IDENTIFYING_HEIGHT_MM` capitals at the #593
#: pitch, re-pitched where a leftover caption now shares the cell at
#: 5.0 mm. Secondary values (author, date, scale, projection) keep
#: the #614 5.0 mm capital height. SCALE / PROJECTION captions sit
#: in the title row at the same 5.0 mm pitch as TITLE — four
#: 5.0 mm rows cannot pack with DRAWN / DATE in the 26 mm cell.
#: DRAWING NO. shares CUSTOMER's 5.0 mm pitch in the 22 mm top
#: cell; sheet_size shares the DRAWN / DATE value pitch. NOTES
#: and the note lines letter at 5.0 mm in the leftover-4 band.
#: REV stays 2.5 mm em so the wrap budget still holds the draft
#: marking. ``sheet`` (``SHEET n OF m``) letters at
#: :data:`SHEET_FIELD_CAPITAL_MM` (3.0 mm capital, about 4.10 mm em)
#: under the size letter. A 5.0 mm capital does not fit the 52 mm
#: column; 3.0 mm does, and the block does not grow.
#: ``TestEveryRowStaysInsideItsCell`` is the rule this satisfies.
#: See :data:`LEAD_Y14_1_READING`.
TITLE_BLOCK_LABELS: tuple = (
    (4,   51.0 + TITLE_BLOCK_TOP_LIFT_MM + TITLE_BLOCK_NOTES_BAND_MM, None,
     TITLE_BLOCK_IDENTIFYING_HEIGHT_MM, False, 'CUSTOMER'),
    (4,   44.0 + TITLE_BLOCK_TOP_LIFT_MM + TITLE_BLOCK_NOTES_BAND_MM, 'customer',
     TITLE_BLOCK_IDENTIFYING_HEIGHT_MM, True, None),
    (TITLE_BLOCK_CAGE_COL_MM + 4.0,
     51.0 + TITLE_BLOCK_TOP_LIFT_MM + TITLE_BLOCK_NOTES_BAND_MM, None,
     TITLE_BLOCK_IDENTIFYING_HEIGHT_MM, False, 'CAGE CODE'),
    (TITLE_BLOCK_CAGE_COL_MM + 4.0,
     44.0 + TITLE_BLOCK_TOP_LIFT_MM + TITLE_BLOCK_NOTES_BAND_MM, 'cage',
     TITLE_BLOCK_IDENTIFYING_HEIGHT_MM, True, None),
    (124, 51.0 + TITLE_BLOCK_TOP_LIFT_MM + TITLE_BLOCK_NOTES_BAND_MM, None,
     TITLE_BLOCK_IDENTIFYING_HEIGHT_MM, False, 'DRAWING NO.'),
    (124, 44.0 + TITLE_BLOCK_TOP_LIFT_MM + TITLE_BLOCK_NOTES_BAND_MM,
     'drawing_number',
     TITLE_BLOCK_IDENTIFYING_HEIGHT_MM, True, None),
    (124, REVISION_BASELINE_MM, 'revision', REVISION_TEXT_SIZE_MM, False,
     'REV {value}'),
    (4,   35.0 + TITLE_BLOCK_NOTES_BAND_MM, None,
     TITLE_BLOCK_IDENTIFYING_HEIGHT_MM, False, 'TITLE'),
    (4,   28.0 + TITLE_BLOCK_NOTES_BAND_MM, 'title',
     TITLE_BLOCK_IDENTIFYING_HEIGHT_MM, True, None),
    (94,  35.0 + TITLE_BLOCK_NOTES_BAND_MM, None,
     TITLE_BLOCK_IDENTIFYING_HEIGHT_MM, False, 'SCALE'),
    (94,  28.0 + TITLE_BLOCK_NOTES_BAND_MM, 'scale',
     TITLE_BLOCK_IDENTIFYING_HEIGHT_MM, False, None),
    (124, 35.0 + TITLE_BLOCK_NOTES_BAND_MM, None,
     TITLE_BLOCK_IDENTIFYING_HEIGHT_MM, False, 'PROJECTION'),
    (124, 28.0 + TITLE_BLOCK_NOTES_BAND_MM, 'projection',
     TITLE_BLOCK_IDENTIFYING_HEIGHT_MM, False, None),
    (4,   21.0 + TITLE_BLOCK_NOTES_BAND_MM, None,
     TITLE_BLOCK_IDENTIFYING_HEIGHT_MM, False, 'DRAWN'),
    (4,   14.0 + TITLE_BLOCK_NOTES_BAND_MM, 'author',
     TITLE_BLOCK_IDENTIFYING_HEIGHT_MM, False, None),
    (64,  21.0 + TITLE_BLOCK_NOTES_BAND_MM, None,
     TITLE_BLOCK_IDENTIFYING_HEIGHT_MM, False, 'DATE'),
    (64,  14.0 + TITLE_BLOCK_NOTES_BAND_MM, 'date',
     TITLE_BLOCK_IDENTIFYING_HEIGHT_MM, False, None),
    (124, 21.0 + TITLE_BLOCK_NOTES_BAND_MM, None,
     TITLE_BLOCK_IDENTIFYING_HEIGHT_MM, False, 'SHEET SIZE'),
    (124, 14.0 + TITLE_BLOCK_NOTES_BAND_MM, 'sheet_size',
     TITLE_BLOCK_IDENTIFYING_HEIGHT_MM, False, None),
    (124, SHEET_FIELD_BASELINE_MM, 'sheet', SHEET_FIELD_CAPITAL_MM, False,
     None),
    (NOTES_TEXT_X_MM, NOTES_CAPTION_Y_MM, None,
     TITLE_BLOCK_IDENTIFYING_HEIGHT_MM, False, 'NOTES'),
) + tuple(
    # The note's wrapped lines. Their heights and slot keys come from
    # layout/title_block.py, which is also what wrapped them — so the
    # note breaks in the same places and lands at the same heights in
    # all three backends, rather than in three places that agree.
    (NOTES_TEXT_X_MM, row_y, key, NOTES_TEXT_SIZE_MM, False, None)
    for row_y, key in NOTES_LINE_ROWS
)


# ── Reduced continuation block ────────────────────────────────────────────────
#
# Y14.1 lets a continuation sheet carry a shorter block. Kenforma does
# not do that unless the author asks: ``add_sheet()`` copies the full
# block (Lead ruling). Selecting ``CONTINUATION_TITLE_BLOCK`` — or
# ``add_sheet(..., continuation_block=True)`` — is what switches.
#
# Same width as the full block (:data:`TITLE_BLOCK_WIDTH_MM`), so the
# lower-right anchor the backends already compute does not move.
# Height is the full block's 22 mm identification cell (drawing
# number + CAGE code + REV) plus a
# 14 mm band: SIZE | SCALE | SHEET n OF m. No customer, title,
# drawn-by, date, or notes. The CAGE cell is the same 48 mm strip as
# sheet 1, and only in the identification cell — the bottom band does
# not move. See ``LEAD_Y14_1_READING``.

CONTINUATION_BLOCK_HEIGHT_MM: float = 36.0
#: Floor of the identification cell. 22 mm below the top of the block,
#: which is the full block's top-cell pitch (drawing number + REV).
CONTINUATION_BLOCK_DIVIDER_MM: float = (
    CONTINUATION_BLOCK_HEIGHT_MM - 22.0
)
CONTINUATION_REV_BASELINE_MM: float = (
    CONTINUATION_BLOCK_DIVIDER_MM
    + REVISION_BASELINE_CLEARANCE_MM
    + REVISION_FIVE_MM_CLEARANCE_MM
)
#: Caption and value, measured down from the top of the reduced block
#: the same way the full block measures them (5 mm and 12 mm).
CONTINUATION_DRAWING_NO_Y_MM: float = CONTINUATION_BLOCK_HEIGHT_MM - 5.0
CONTINUATION_DRAWING_NUMBER_Y_MM: float = CONTINUATION_BLOCK_HEIGHT_MM - 12.0
#: Three equal cells across the 14 mm band. Text is inset 4 mm, the
#: same inset DRAWN / DATE use, so the middle cell starts at 64 mm
#: and SHEET n OF m keeps the full block's x=124 column.
CONTINUATION_BAND_SPLIT_MM: float = 60.0
CONTINUATION_SCALE_X_MM: float = CONTINUATION_BAND_SPLIT_MM + 4.0
CONTINUATION_SHEET_X_MM: float = 124.0
#: Caption and value inside the band, copied from the full block's
#: 14 mm title row: caption 5 mm below the band top, value 7 mm
#: below the caption (2 mm above the floor). SHEET n OF m shares
#: the value baseline so the three data lines sit on one rule.
CONTINUATION_BAND_CAPTION_Y_MM: float = CONTINUATION_BLOCK_DIVIDER_MM - 5.0
CONTINUATION_BAND_VALUE_Y_MM: float = CONTINUATION_BAND_CAPTION_Y_MM - 7.0
CONTINUATION_SHEET_BASELINE_MM: float = CONTINUATION_BAND_VALUE_Y_MM

CONTINUATION_BLOCK_DIVIDERS: tuple = (
    ((0.0, CONTINUATION_BLOCK_DIVIDER_MM),
     (TITLE_BLOCK_WIDTH_MM, CONTINUATION_BLOCK_DIVIDER_MM)),
    ((CONTINUATION_BAND_SPLIT_MM, 0.0),
     (CONTINUATION_BAND_SPLIT_MM, CONTINUATION_BLOCK_DIVIDER_MM)),
    ((120.0, 0.0),
     (120.0, CONTINUATION_BLOCK_HEIGHT_MM)),
    # Identification cell only, same x as the full block. The 14 mm
    # SIZE | SCALE | SHEET band is not split.
    ((TITLE_BLOCK_CAGE_COL_MM, CONTINUATION_BLOCK_DIVIDER_MM),
     (TITLE_BLOCK_CAGE_COL_MM, CONTINUATION_BLOCK_HEIGHT_MM)),
)

CONTINUATION_BLOCK_LABELS: tuple = (
    (4.0, CONTINUATION_DRAWING_NO_Y_MM, None,
     TITLE_BLOCK_IDENTIFYING_HEIGHT_MM, False, 'DRAWING NO.'),
    (4.0, CONTINUATION_DRAWING_NUMBER_Y_MM, 'drawing_number',
     TITLE_BLOCK_IDENTIFYING_HEIGHT_MM, True, None),
    (TITLE_BLOCK_CAGE_COL_MM + 4.0, CONTINUATION_DRAWING_NO_Y_MM, None,
     TITLE_BLOCK_IDENTIFYING_HEIGHT_MM, False, 'CAGE CODE'),
    (TITLE_BLOCK_CAGE_COL_MM + 4.0, CONTINUATION_DRAWING_NUMBER_Y_MM, 'cage',
     TITLE_BLOCK_IDENTIFYING_HEIGHT_MM, True, None),
    (124.0, CONTINUATION_REV_BASELINE_MM, 'revision',
     REVISION_TEXT_SIZE_MM, False, 'REV {value}'),
    (4.0, CONTINUATION_BAND_CAPTION_Y_MM, None,
     TITLE_BLOCK_IDENTIFYING_HEIGHT_MM, False, 'SIZE'),
    (4.0, CONTINUATION_BAND_VALUE_Y_MM, 'sheet_size',
     TITLE_BLOCK_IDENTIFYING_HEIGHT_MM, False, None),
    (CONTINUATION_SCALE_X_MM, CONTINUATION_BAND_CAPTION_Y_MM, None,
     TITLE_BLOCK_IDENTIFYING_HEIGHT_MM, False, 'SCALE'),
    (CONTINUATION_SCALE_X_MM, CONTINUATION_BAND_VALUE_Y_MM, 'scale',
     TITLE_BLOCK_IDENTIFYING_HEIGHT_MM, False, None),
    (CONTINUATION_SHEET_X_MM, CONTINUATION_SHEET_BASELINE_MM, 'sheet',
     SHEET_FIELD_CAPITAL_MM, False, None),
)


def uses_continuation_title_block(sheet) -> bool:
    """True when ``sheet`` selects the reduced Y14.1 continuation block.

    Path equality with ``CONTINUATION_TITLE_BLOCK``. The full block
    stays the default; an author opts in by pointing ``title_block``
    at that template.
    """
    from kenforma.drawing.sheet import CONTINUATION_TITLE_BLOCK

    path = Path(getattr(sheet, 'title_block', ''))
    target = Path(CONTINUATION_TITLE_BLOCK)
    try:
        return path.resolve() == target.resolve()
    except OSError:
        return path == target


def title_block_spec(sheet) -> tuple:
    """``(width_mm, height_mm, dividers, labels)`` for this sheet.

    The full Y14.1 block, unless the sheet's template is the reduced
    continuation block. Width is :data:`TITLE_BLOCK_WIDTH_MM` either
    way, so the lower-right anchor does not move.
    """
    if uses_continuation_title_block(sheet):
        return (
            TITLE_BLOCK_WIDTH_MM,
            CONTINUATION_BLOCK_HEIGHT_MM,
            CONTINUATION_BLOCK_DIVIDERS,
            CONTINUATION_BLOCK_LABELS,
        )
    return (
        TITLE_BLOCK_WIDTH_MM,
        TITLE_BLOCK_HEIGHT_MM,
        TITLE_BLOCK_DIVIDERS,
        TITLE_BLOCK_LABELS,
    )
