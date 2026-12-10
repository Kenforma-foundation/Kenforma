"""
kenforma.drawing.backend._tikz_symbols
======================================
The Python half of the Y14.5 TikZ symbol library — Phase D5.6.

``_tikz_y14_5.tex`` next to this file defines one at-position macro per
Y14.5 symbol. This module is what the LaTeX backend uses to name them:
which macro draws which ``Characteristic``, how a call to one is
spelled, and how the library gets from the installed package to a
directory a ``.tex`` can ``\\input`` it from.

Why the two halves are pinned to each other
-------------------------------------------
A macro rename on either side is a compile error in a released drawing
and nothing earlier. ``tests/test_drawing_tikz_library.py`` asserts the
two sets are equal in both directions — every macro Python can emit is
defined in the ``.tex``, and every macro the ``.tex`` defines is one
Python can emit — so the rename fails in the suite instead.

That is also why ``SYMBOL_MACROS`` is keyed by the ``Characteristic``
enum rather than being a list of names: a fifteenth characteristic
would be a ``KeyError`` at the point of use, and a test asserts the
mapping is total.

What this module does not do
----------------------------
It computes nothing. A frame's boxes, dividers and cell centres come
from ``annotation.gdt.compute_frame_geometry`` in sheet millimetres,
exactly as they do for SVG and PDF, and the backend passes those
numbers to these macros. The design doc's §9 risk — "TikZ output
diverges from SVG placement" — is a test rather than a hope only for as
long as no coordinate is invented on this side of the line.

The sizing contract
-------------------
Every macro draws inside a square of side ``\\kfsymh`` centred on the
given point (``SYMBOL_BOX_FACTOR`` below), and the backend sets
``\\kfsymh`` to the frame's text height. That is what lets a frame's
characteristic compartment be sized by the same rule SVG and PDF use
for a one-character cell — which lands on ``FCF_MIN_CELL_WIDTH_MM`` —
without asking TeX anything.
"""

from __future__ import annotations

import re
import shutil
from pathlib import Path

from kenforma.drawing.annotation.gdt import Characteristic, Modifier
from kenforma.drawing.backend._styles import fmt


# ── Where the library lives ───────────────────────────────────────────────────

#: Filename of the library, both as package data and as written beside a
#: generated document. Underscored as the design doc names it; verified
#: to survive ``\input{_tikz_y14_5.tex}`` under pdflatex, where a
#: catcode-8 underscore in a filename is a fair thing to be suspicious
#: of and turns out to be fine.
TIKZ_LIBRARY_FILENAME: str = '_tikz_y14_5.tex'

#: The library as installed. ``Path(__file__).parent`` rather than
#: ``importlib.resources`` because the rest of the package addresses its
#: data the same way (``autodim/rubric_template.md``), and because a
#: caller genuinely wants a real path here — the file is copied, not
#: read.
TIKZ_LIBRARY_PATH: Path = Path(__file__).parent / TIKZ_LIBRARY_FILENAME


def library_source() -> str:
    """The library's text, as shipped."""
    return TIKZ_LIBRARY_PATH.read_text(encoding='utf-8')


def install_library(directory: 'str | Path') -> Path:
    """Copy the library into ``directory`` and return where it landed.

    A generated document ``\\input``s the library by bare filename, so
    the two travel together: a released ``.tex`` plus this file is a
    self-contained pair that compiles on any machine with TeX Live,
    with no kenforma install and no absolute path baked into the
    source. Absolute paths were the alternative and they break the
    moment the drawing is emailed to a vendor.

    Overwrites, deliberately. The library is package data, so the copy
    beside a regenerated drawing should be the installed version rather
    than whatever an older release left there.
    """
    directory = Path(directory)
    directory.mkdir(parents=True, exist_ok=True)
    target = directory / TIKZ_LIBRARY_FILENAME
    shutil.copyfile(TIKZ_LIBRARY_PATH, target)
    return target


# ── The macros ────────────────────────────────────────────────────────────────

#: One macro per Y14.5 geometric characteristic. Total over the enum,
#: and a test asserts it: a characteristic with no way to draw it would
#: otherwise be a KeyError in the middle of a release render.
SYMBOL_MACROS: dict = {
    Characteristic.STRAIGHTNESS:     'kfSymStraightnessAt',
    Characteristic.FLATNESS:         'kfSymFlatnessAt',
    Characteristic.CIRCULARITY:      'kfSymCircularityAt',
    Characteristic.CYLINDRICITY:     'kfSymCylindricityAt',
    Characteristic.PROFILE_LINE:     'kfSymProfileLineAt',
    Characteristic.PROFILE_SURFACE:  'kfSymProfileSurfaceAt',
    Characteristic.ANGULARITY:       'kfSymAngularityAt',
    Characteristic.PERPENDICULARITY: 'kfSymPerpendicularityAt',
    Characteristic.PARALLELISM:      'kfSymParallelismAt',
    Characteristic.POSITION:         'kfSymPositionAt',
    Characteristic.CONCENTRICITY:    'kfSymConcentricityAt',
    Characteristic.SYMMETRY:         'kfSymSymmetryAt',
    Characteristic.CIRCULAR_RUNOUT:  'kfSymCircularRunoutAt',
    Characteristic.TOTAL_RUNOUT:     'kfSymTotalRunoutAt',
}

#: The two material modifiers that are drawn. ``Modifier.RFS`` is absent
#: on purpose and ``modifier_macro`` returns None for it: Y14.5
#: expresses regardless-of-feature-size by the *absence* of a modifier,
#: and a ``\\kfSymRFSAt`` that drew nothing would be a second spelling
#: of that — which is how drawings start disagreeing with themselves.
MODIFIER_MACROS: dict = {
    Modifier.MMC: 'kfSymMMCAt',
    Modifier.LMC: 'kfSymLMCAt',
}

#: The diameter prefix inside a tolerance compartment. Not a
#: characteristic — it qualifies the zone — but it is drawn by the same
#: rules and occupies the same square.
DIAMETER_MACRO: str = 'kfSymDiameterAt'

#: Y14.5 tangent plane — circled T in the FCF zone cell.
#: Wave 186 leftover: ``tangent_plane=True`` on a
#: ``ToleranceZone`` / ``NamedFace.tolerance`` emits this
#: constructed furniture on the released sheet. Same
#: ``kfCircledLetterAt`` MMC / LMC already use; the letter
#: is T. Dimension-letter ``Ⓣ`` stays #1062.
TANGENT_PLANE_MACRO: str = 'kfSymTangentPlaneAt'

#: Y14.5 derived feature — circled D in the FCF zone cell.
#: Wave 187 leftover: ``derived=True`` on a
#: ``ToleranceZone`` / ``NamedFace.tolerance`` emits this
#: constructed furniture on the released sheet. Same
#: ``kfCircledLetterAt`` MMC / LMC / tangent plane already
#: use; the letter is D. Dimension-letter ``Ⓓ`` stays
#: #1105. FCF-cell ``Ⓣ`` stays #1174.
DERIVED_MACRO: str = 'kfSymDerivedAt'

#: Shared by MMC and LMC; named here so the two-way macro check counts
#: it rather than reporting it as an orphan in the ``.tex``.
CIRCLED_LETTER_MACRO: str = 'kfCircledLetterAt'

#: Sets the nominal symbol height and the runout arrowhead dimensions.
SET_HEIGHT_MACRO: str = 'kfSetSymbolHeight'

#: The library's stroke weight, as a macro rather than a literal so
#: every symbol is restyled in one place. Named here so the two-way
#: macro check counts it — and so ``STROKE_WIDTH_MM`` below has
#: something to be checked against.
STROKE_MACRO: str = 'kfstroke'

#: Type size of the letter inside a circled modifier, as a scale factor
#: on the document font.
SYMBOL_SCALE_MACRO: str = 'kfsymscale'

#: What ``\\kfstroke`` is set to. Duplicated from the ``.tex`` on
#: purpose, with a test asserting the two agree: Y14.2 draws GD&T
#: furniture at the weight of a dimension line, and a TikZ frame whose
#: box was drawn at ``FCF_STROKE_WIDTH_MM`` while its symbols came out
#: at some other weight would look wrong in a way nobody would think to
#: look for.
STROKE_WIDTH_MM: float = 0.25

#: Every symbol fits a square of side ``\\kfsymh`` centred on its point.
#: One, not "about one": the library's macros are written to the bound
#: and the LaTeX backend sizes the characteristic compartment against
#: it. Widening a symbol past the square without changing this is how
#: TikZ placement would start disagreeing with SVG and PDF.
SYMBOL_BOX_FACTOR: float = 1.0


def symbol_macro(characteristic: Characteristic) -> str:
    """The macro that draws ``characteristic``."""
    return SYMBOL_MACROS[characteristic]


def modifier_macro(modifier: Modifier):
    """The macro that draws ``modifier``, or ``None`` for RFS.

    ``None`` is the answer, not an omission — see ``MODIFIER_MACROS``.
    """
    return MODIFIER_MACROS.get(modifier)


# ── Emitting calls ────────────────────────────────────────────────────────────

def call_at(macro: str, x: float, y: float) -> str:
    """One at-position call, in sheet millimetres.

    ``fmt`` is the same formatter the SVG backend uses for every
    coordinate it writes, so a coordinate reads identically in the two
    outputs and a golden file for one is legible against the other. It
    also rules out the two things that would make generated TeX
    unreproducible: an exponent, which TikZ cannot parse as a
    coordinate, and a locale's decimal comma, which TikZ would read as
    a coordinate separator.
    """
    return f'\\{macro}{{{fmt(x)}}}{{{fmt(y)}}}'


def set_symbol_height(height_mm: float) -> str:
    """The call that sizes every symbol drawn after it."""
    return f'\\{SET_HEIGHT_MACRO}{{{fmt(height_mm)}mm}}'


def input_library() -> str:
    """The line a generated document uses to pull the library in."""
    return f'\\input{{{TIKZ_LIBRARY_FILENAME}}}'


# ── Reading the library back ──────────────────────────────────────────────────

#: Matches a ``\newcommand{\kfFoo}`` definition. Only ``\kf``-prefixed
#: names, so the check is about this library's surface rather than about
#: whatever a future preamble happens to define.
_NEWCOMMAND = re.compile(r'\\newcommand\{\\(kf[A-Za-z]*)\}')


def defined_macros(source: 'str | None' = None) -> frozenset:
    """Every ``\\kf...`` macro the library defines.

    Parsed rather than compiled, so the two-way check against
    ``SYMBOL_MACROS`` and friends runs on a machine with no TeX at all —
    which is every cloud runner. Compiling is what the ``latex``-marked
    smoke test is for, and it answers a different question: not "do the
    names line up" but "does this actually typeset".
    """
    if source is None:
        source = library_source()
    return frozenset(_NEWCOMMAND.findall(source))


def emittable_macros() -> frozenset:
    """Every macro this module can emit a call to.

    Drawing macros and the sizing setter — the things that appear in a
    generated ``.tex``. Kept as a function rather than a constant so it
    cannot drift from the collections above.
    """
    return frozenset(
        set(SYMBOL_MACROS.values())
        | set(MODIFIER_MACROS.values())
        | {DIAMETER_MACRO, TANGENT_PLANE_MACRO, DERIVED_MACRO,
           CIRCLED_LETTER_MACRO, SET_HEIGHT_MACRO}
    )


def known_macros() -> frozenset:
    """Every ``\\kf`` name this module accounts for.

    ``emittable_macros`` plus the style constants, which the library
    defines and a document never calls. The two-way check against the
    ``.tex`` uses this one: a macro nothing here knows about is an
    orphan whether or not it is meant to be called.
    """
    return emittable_macros() | {STROKE_MACRO, SYMBOL_SCALE_MACRO}


__all__ = [
    'CIRCLED_LETTER_MACRO',
    'DERIVED_MACRO',
    'DIAMETER_MACRO',
    'TANGENT_PLANE_MACRO',
    'MODIFIER_MACROS',
    'SET_HEIGHT_MACRO',
    'STROKE_MACRO',
    'STROKE_WIDTH_MM',
    'SYMBOL_BOX_FACTOR',
    'SYMBOL_MACROS',
    'SYMBOL_SCALE_MACRO',
    'TIKZ_LIBRARY_FILENAME',
    'TIKZ_LIBRARY_PATH',
    'call_at',
    'defined_macros',
    'emittable_macros',
    'input_library',
    'known_macros',
    'install_library',
    'library_source',
    'modifier_macro',
    'set_symbol_height',
    'symbol_macro',
]
