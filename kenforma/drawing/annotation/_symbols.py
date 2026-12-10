"""
kenforma.drawing.annotation._symbols
====================================
Backend-aware engineering-symbol registry — single source of truth for
glyphs that differ between SVG (unicode) and future LaTeX output.

B4 populates this for the radial / diametral dimension prefixes. Thread
C's LaTeX backend will read the ``'latex'`` entries without any
B-thread changes. The ``'latex'`` strings reference the macros they use
in comments so a future preamble-builder can collect the required
``\\usepackage{...}`` lines automatically.

Adding new symbols
------------------
Each entry is a dict keyed by backend name:

  SYMBOL_NAME = {
      'svg':   '<unicode glyph>',
      'latex': r'<LaTeX macro>',   # plus the \\usepackage{...} it needs
  }

Callers do ``SYMBOL_NAME[backend.name]`` to pick the right glyph at
render time. The SVG backend's ``name`` attribute is ``'svg'``; the
LaTeX backend will use ``'latex'`` when it arrives.

Convention notes
----------------
- Diameter symbol: ``\\diameter`` from ``wasysym``. The engineering
  standard glyph for Y14.5 diametral dimensions. ``wasysym``'s
  ``\\diameter`` is sized correctly for text-mode use and matches the
  surrounding text height. (``\\varnothing`` from ``amssymb`` looks
  similar but is math-mode-only — a small wart for engineering text.)
- Radius prefix: just the letter ``R``. No symbol difference between
  backends; included here for symmetry so render code consults the
  registry uniformly.
- ``\\pm`` for tolerance suffixes: tracked in
  ``annotation/tolerance.py`` rather than here, since the tolerance
  classes own their suffix rendering. If Thread C wants to centralize
  that too, this module is where it lands.
"""

from __future__ import annotations


# ── Symbol registry ───────────────────────────────────────────────────────────

#: Y14.5 diametral zone — the
#: diameter sign ``⌀`` (U+2300)
#: before a size, an angle, or
#: a geometric-tolerance zone
#: (``⌀5.000``, ``|⌖|⌀0.100|``).
#: ``diametral=`` is the Wave 179
#: leftover flag on
#: ``DeclaredDimension`` /
#: ``NamedFace.tolerance``.
#: ``ToleranceZone.diametral``
#: already letters this prefix
#: in the FCF cell; the leftover
#: does not double-letter.
#: ``DIAMETER`` / ``DIAMETRAL``
#: size kinds already carry the
#: same glyph. Every backend that
#: already carries ⌀ for circular
#: leaders carries this the same
#: way.
DIAMETER_SYMBOL: dict = {
    'svg':   '\u2300',          # U+2300 DIAMETER SIGN
    'latex': r'\diameter',      # requires \usepackage{wasysym}
    # DXF keeps the Unicode character here and the backend rewrites it
    # to the ``%%c`` control code on the way out, so every string it
    # draws goes through one translation rather than the registry
    # covering some of them and author-written notes covering none.
}

RADIUS_PREFIX: dict = {
    'svg':   'R',
    'latex': r'R',
}

DEGREE_SYMBOL: dict = {
    'svg':   '\u00B0',          # U+00B0 DEGREE SIGN
    'latex': r'^{\circ}',       # math-mode degree; render in $...$ or \(\)
}

#: Y14.5 hole-callout stack. There is no wasysym macro for these;
#: Unicode is what the shop drawing prints, and every backend that
#: already carries ⌀ can carry these the same way.
COUNTERBORE_SYMBOL: dict = {
    'svg':   '\u2334',          # U+2334 COUNTERBORE
    'latex': '\u2334',
}

COUNTERSINK_SYMBOL: dict = {
    'svg':   '\u2335',          # U+2335 COUNTERSINK
    'latex': '\u2335',
}

#: Y14.5 §2.13 conical taper — U+2332 CONICAL TAPER (the ISO
#: drafting neighbour of ⌴ / ⌵). Every backend that already
#: carries those hole-callout glyphs carries this the same way.
CONICAL_TAPER_SYMBOL: dict = {
    'svg':   '\u2332',          # U+2332 CONICAL TAPER
    'latex': '\u2332',
}

#: Y14.5 §2.14 slope — U+2333 SLOPE (the ISO drafting
#: neighbour of ⌲ / ⌴). Every backend that already
#: carries those glyphs carries this the same way.
SLOPE_SYMBOL: dict = {
    'svg':   '\u2333',          # U+2333 SLOPE
    'latex': '\u2333',
}

#: Y14.5 §4.5.16.1 45° chamfer note — linear value
#: then ``× 45°`` (the shop-drawing note, same
#: ``TIMES_SYMBOL`` / ``DEGREE_SYMBOL`` the
#: countersink stack already letters). Every
#: backend that already carries those glyphs
#: carries this the same way.
CHAMFER_NOTE: dict = {
    'svg':   ' \u00D7 45\u00B0',
    'latex': ' \u00D7 45\u00B0',
}

DEPTH_SYMBOL: dict = {
    'svg':   '\u21A7',          # U+21A7 DOWNWARDS ARROW FROM BAR
    'latex': '\u21A7',
}

#: Y14.5 hole-callout spotface — the letters ``SF`` (no dedicated
#: Unicode glyph; the shop drawing spells it, same as ``THRU`` /
#: ``CR``). Every backend that already carries ⌴ / ⌵ / ↧
#: carries these letters the same way.
SPOTFACE_SYMBOL: dict = {
    'svg':   'SF',
    'latex': 'SF',
}

THRU_TEXT: dict = {
    'svg':   'THRU',
    'latex': 'THRU',
}

#: Y14.6 left-hand thread — the letters ``LH`` (no dedicated
#: Unicode glyph; the shop drawing spells it, same as ``THRU``
#: / ``SF`` / ``CR``). Right-hand is the default and is
#: omitted. ``thread_hand='left'`` (or ``hand='left'``) is
#: the Kernel stamp; every backend that already carries
#: those hole-callout letters carries these the same way.
LH_TEXT: dict = {
    'svg':   'LH',
    'latex': 'LH',
}

#: Y14.5 §1.8.13 typical — the letters ``TYP`` (no dedicated
#: Unicode glyph; the shop drawing spells it, same as ``THRU`` /
#: ``SF`` / ``CR``). Every backend that already carries those
#: hole-callout letters carries these the same way.
TYP_TEXT: dict = {
    'svg':   'TYP',
    'latex': 'TYP',
}

#: Y14.5 §1.8.13 equally spaced — the letters ``EQ SP``
#: (no dedicated Unicode glyph; the shop drawing spells
#: it, same as ``TYP`` / ``THRU`` / ``SF`` / ``CR``).
#: Every backend that already carries those hole-callout
#: letters carries these the same way.
EQ_SP_TEXT: dict = {
    'svg':   'EQ SP',
    'latex': 'EQ SP',
}

#: Y14.5 §2.7.5 continuous feature — the letters ``CF``
#: (no dedicated Unicode glyph; the shop drawing spells
#: it, same as ``EQ SP`` / ``TYP`` / ``THRU`` /
#: ``SF`` / ``CR``). Every backend that already
#: carries those hole-callout letters carries these
#: the same way. The hexagonal enclosure around
#: ``CF`` is the 3D overlay furniture
#: ``continuous_feature_hexagon_from_callout``.
CF_TEXT: dict = {
    'svg':   'CF',
    'latex': 'CF',
}

#: Y14.5 §3.3.19 between — the double-headed
#: arrow ``↔`` (U+2194 LEFT RIGHT ARROW).
#: The shop drawing uses this glyph after a
#: size or angle to mark a limited segment
#: (``5.000 ↔``). Named extremities
#: (``between_from`` / ``between_to``)
#: letter ``↔ A/B`` after the symbol
#: on the shop-sheet rail (Wave 228)
#: as well as the overlay.
#: Every backend
#: that already carries ⌲ / ⌓ / ⌴
#: carries this the same way.
BETWEEN_SYMBOL: dict = {
    'svg':   '\u2194',          # U+2194 LEFT RIGHT ARROW
    'latex': '\u2194',
}

#: Y14.5 §3.3.17 all around — the
#: clockwise open-circle arrow
#: ``↻`` (U+21BB). The shop
#: drawing uses this glyph after
#: a size or angle to mark that
#: the requirement applies all
#: around the indicated outline
#: (``5.000 ↻``). The circle
#: on the leader elbow is the
#: 3D overlay furniture for
#: ``all_around=``. The all-over
#: note is ``ALL_OVER_SYMBOL``.
#: Every backend that
#: already carries ↔ / ⌲ /
#: ⌓ carries this the same way.
ALL_AROUND_SYMBOL: dict = {
    'svg':   '\u21BB',          # U+21BB CLOCKWISE OPEN CIRCLE ARROW
    'latex': '\u21BB',
}

#: Y14.5 §3.3.18 all over — the
#: bullseye ``◎`` (U+25CE). The
#: shop drawing uses this glyph
#: after a size or angle to mark
#: that the requirement applies
#: to all surfaces of the part
#: (``5.000 ◎``). The double
#: circle on the leader elbow
#: is the 3D overlay
#: furniture for
#: ``all_over=``. Every
#: backend that already
#: carries ↻ / ↔ / ⌲
#: carries this the same way.
ALL_OVER_SYMBOL: dict = {
    'svg':   '\u25CE',          # U+25CE BULLSEYE
    'latex': '\u25CE',
}

#: Y14.5 §2.7.1 envelope — the
#: circled E ``Ⓔ`` (U+24BA).
#: The shop drawing uses this
#: glyph after a feature of
#: size to invoke Rule #1
#: (``5.000 Ⓔ``). Every
#: backend that already
#: carries ◎ / ↻ / ↔
#: carries this the same way.
#: Independency ``Ⓘ`` is
#: not this symbol.
ENVELOPE_SYMBOL: dict = {
    'svg':   '\u24BA',          # U+24BA CIRCLED LATIN CAPITAL LETTER E
    'latex': '\u24BA',
}

#: Y14.5 free-state — the
#: circled F ``Ⓕ`` (U+24BB).
#: The shop drawing uses this
#: glyph after a size, an
#: angle, or a geometric
#: tolerance to mark the
#: unrestrained condition
#: (``5.000 Ⓕ``,
#: ``|⏥|0.050 Ⓕ|``). Every
#: backend that already
#: carries Ⓔ / ◎ / ↻ / ↔
#: carries this the same way.
#: Independency ``Ⓘ`` is
#: not this symbol.
FREE_STATE_SYMBOL: dict = {
    'svg':   '\u24BB',          # U+24BB CIRCLED LATIN CAPITAL LETTER F
    'latex': '\u24BB',
}

#: Y14.5 projected tolerance
#: zone — the circled P ``Ⓟ``
#: (U+24C5). The shop drawing
#: uses this glyph after a
#: size or angle to mark that
#: the zone is projected
#: beyond the feature
#: (``5.000 Ⓟ``). Every
#: backend that already
#: carries Ⓔ / Ⓕ / ◎ /
#: ↻ / ↔ carries this the
#: same way. Independency
#: ``Ⓘ`` is not this symbol.
PROJECTED_SYMBOL: dict = {
    'svg':   '\u24C5',          # U+24C5 CIRCLED LATIN CAPITAL LETTER P
    'latex': '\u24C5',
}

#: Y14.5 independency — the
#: circled I ``Ⓘ`` (U+24BE).
#: The shop drawing uses this
#: glyph after a feature of
#: size to invoke the
#: independency principle
#: (Rule #1 does not apply —
#: ``5.000 Ⓘ``). Every
#: backend that already
#: carries Ⓔ / Ⓕ / Ⓟ /
#: ◎ / ↻ / ↔ carries this
#: the same way.
INDEPENDENCY_SYMBOL: dict = {
    'svg':   '\u24BE',          # U+24BE CIRCLED LATIN CAPITAL LETTER I
    'latex': '\u24BE',
}

#: Y14.5 tangent plane — the
#: circled T ``Ⓣ`` (U+24C9).
#: The shop drawing uses this
#: glyph after a size, an
#: angle, or a geometric
#: tolerance to mark that the
#: requirement applies to the
#: tangent plane contacting
#: the high points
#: (``5.000 Ⓣ``,
#: ``|⊥|0.050 Ⓣ|``). Every
#: backend that already
#: carries Ⓔ / Ⓕ / Ⓟ /
#: Ⓘ / ◎ / ↻ / ↔ carries
#: this the same way.
#: Wave 186 leftover: FCF /
#: ``NamedFace.tolerance(...,
#: tangent_plane=True)`` emits
#: this furniture in the zone
#: cell. Dimension-letter
#: ``Ⓣ`` stays #1062.
TANGENT_PLANE_SYMBOL: dict = {
    'svg':   '\u24C9',          # U+24C9 CIRCLED LATIN CAPITAL LETTER T
    'latex': '\u24C9',
}

#: Y14.5 unequally disposed —
#: the circled U ``Ⓤ``
#: (U+24CA). The shop
#: drawing uses this glyph
#: after a size, an angle,
#: or a geometric tolerance
#: to mark that the zone is
#: not equally disposed
#: about the true profile
#: (``5.000 Ⓤ``,
#: ``|⌓|0.050 Ⓤ|``). Every
#: backend that already
#: carries Ⓔ / Ⓕ / Ⓟ /
#: Ⓘ / Ⓣ / ◎ / ↻ / ↔
#: carries this the same
#: way. ``unequally_disposed_offset=``
#: is the amount after
#: ``Ⓤ``.
UNEQUALLY_DISPOSED_SYMBOL: dict = {
    'svg':   '\u24CA',          # U+24CA CIRCLED LATIN CAPITAL LETTER U
    'latex': '\u24CA',
}

#: Y14.5 translation modifier —
#: the filled right-pointing
#: triangle ``▶`` (U+25B6).
#: The shop drawing uses this
#: glyph after a size, an
#: angle, or a geometric
#: tolerance to mark that the
#: datum feature may translate
#: (``5.000 ▶``,
#: ``|⌓|0.050 ▶|``). Every
#: backend that already
#: carries Ⓔ / Ⓕ / Ⓟ /
#: Ⓘ / Ⓣ / Ⓤ / ◎ / ↻ /
#: ↔ carries this the same
#: way. ``translation=`` is
#: the flag.
TRANSLATION_SYMBOL: dict = {
    'svg':   '\u25B6',          # U+25B6 BLACK RIGHT-POINTING TRIANGLE
    'latex': '\u25B6',
}

#: Y14.5 derived feature —
#: the circled D ``Ⓓ``
#: (U+24B9). The shop
#: drawing uses this glyph
#: after a size, an angle,
#: or a geometric tolerance
#: to mark that the
#: requirement applies to
#: the derived median
#: line / plane / point
#: (``5.000 Ⓓ``,
#: ``|⊥|0.050 Ⓓ|``). Every
#: backend that already
#: carries Ⓔ / Ⓕ / Ⓟ /
#: Ⓘ / Ⓣ / Ⓤ / ▶ /
#: ◎ / ↻ / ↔ carries
#: this the same way.
#: Wave 187 leftover: FCF /
#: ``NamedFace.tolerance(...,
#: derived=True)`` emits
#: this furniture in the zone
#: cell. Dimension-letter
#: ``Ⓓ`` stays #1105.
#: ``derived=`` is the
#: flag.
DERIVED_SYMBOL: dict = {
    'svg':   '\u24B9',          # U+24B9 CIRCLED LATIN CAPITAL LETTER D
    'latex': '\u24B9',
}

#: Y14.5 unit basis —
#: the letters ``UB``
#: (no dedicated Unicode
#: glyph; the shop drawing
#: spells it, same as ``CF``
#: / ``ST`` / ``TYP`` /
#: ``THRU`` / ``EQ SP``).
#: After a size, an angle,
#: or a geometric tolerance
#: this marks that the
#: requirement is specified
#: on a unit basis
#: (``5.000 UB``,
#: ``|⌓|0.050 UB|``). Every
#: backend that already
#: carries Ⓔ / Ⓕ / Ⓟ /
#: Ⓘ / Ⓣ / Ⓤ / ▶ /
#: Ⓓ / ◎ / ↻ / ↔
#: carries these letters
#: the same way.
#: Wave 188 leftover: FCF /
#: ``NamedFace.tolerance(...,
#: unit_basis=True)`` emits
#: this furniture in the zone
#: cell. Dimension-letter
#: ``UB`` stays #1111.
#: ``unit_basis=`` is the
#: flag.
UNIT_BASIS_SYMBOL: dict = {
    'svg':   'UB',
    'latex': 'UB',
}

#: Y14.5 average —
#: the letters ``AVG``
#: (no dedicated Unicode
#: glyph; the shop drawing
#: spells it, same as ``UB``
#: / ``CF`` / ``ST`` /
#: ``TYP`` / ``THRU`` /
#: ``EQ SP``). After a
#: size, an angle, or a
#: geometric tolerance this
#: marks that the
#: requirement is specified
#: as an average
#: (``5.000 AVG``,
#: ``|⌓|0.050 AVG|``). Every
#: backend that already
#: carries Ⓔ / Ⓕ / Ⓟ /
#: Ⓘ / Ⓣ / Ⓤ / ▶ /
#: Ⓓ / UB / ◎ / ↻ / ↔
#: carries these letters
#: the same way.
#: Wave 189 leftover: FCF /
#: ``NamedFace.tolerance(...,
#: average=True)`` emits
#: this furniture in the zone
#: cell. Dimension-letter
#: ``AVG`` stays #1117.
#: ``average=`` is the
#: flag.
AVERAGE_SYMBOL: dict = {
    'svg':   'AVG',
    'latex': 'AVG',
}

#: Y14.5 maximum material
#: condition — the circled M
#: ``Ⓜ`` (U+24C2). The shop
#: drawing uses this glyph
#: after a size, an angle,
#: or a geometric tolerance
#: to mark MMC
#: (``5.000 Ⓜ``,
#: ``|⌓|0.050 Ⓜ|``). Every
#: backend that already
#: carries Ⓔ / Ⓕ / Ⓟ /
#: Ⓘ / Ⓣ / Ⓤ / ▶ /
#: Ⓓ / UB / AVG / ◎ /
#: ↻ / ↔ carries this the
#: same way. ``mmc=`` is the
#: flag. ``lmc=`` is the
#: mutually exclusive LMC
#: sibling. Modifier.MMC
#: already letters this
#: glyph in the FCF cell
#: when the zone carries
#: that modifier; the flag
#: is the leftover sibling
#: after AVG, and does not
#: double-letter when the
#: modifier is already MMC.
MMC_SYMBOL: dict = {
    'svg':   '\u24C2',          # U+24C2 CIRCLED LATIN CAPITAL LETTER M
    'latex': '\u24C2',
}

#: Y14.5 least material
#: condition — the circled L
#: ``Ⓛ`` (U+24C1). The shop
#: drawing uses this glyph
#: after a size, an angle,
#: or a geometric tolerance
#: to mark LMC
#: (``5.000 Ⓛ``,
#: ``|⌓|0.050 Ⓛ|``). Every
#: backend that already
#: carries Ⓔ / Ⓕ / Ⓟ /
#: Ⓘ / Ⓣ / Ⓤ / ▶ /
#: Ⓓ / UB / AVG / Ⓜ /
#: ◎ / ↻ / ↔ carries this
#: the same way. ``lmc=`` is
#: the flag. Refused together
#: with ``mmc=``.
#: Modifier.LMC already
#: letters this glyph in the
#: FCF cell when the zone
#: carries that modifier;
#: the flag does not
#: double-letter when the
#: modifier is already LMC.
LMC_SYMBOL: dict = {
    'svg':   '\u24C1',          # U+24C1 CIRCLED LATIN CAPITAL LETTER L
    'latex': '\u24C1',
}

TIMES_SYMBOL: dict = {
    'svg':   '\u00D7',          # U+00D7 MULTIPLICATION SIGN (same as count)
    'latex': r'\times',
}


# ── Helpers ───────────────────────────────────────────────────────────────────

def glyph_for(symbol: dict, backend_name: str) -> str:
    """Return the glyph for a symbol in a given backend.

    Backend name defaults to ``'svg'`` when the registry entry doesn't
    cover the requested backend — keeps the user from getting a
    KeyError if Thread C extends the backend ecosystem before all the
    symbols are updated.
    """
    if backend_name in symbol:
        return symbol[backend_name]
    return symbol.get('svg', '')
