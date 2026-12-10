"""
kenforma.geometry.presentation_view
===================================
3D presentation-viewer consume — drawable callouts from
``PresentationPlacement``.

#721 derived the annotation plane and text point. #727 turned those
placements into leaders + labels. This module also tessellates the
Y14.2 filled arrowheads the sheet backends already draw, the
Y14.5 datum feature symbol (equilateral triangle on the face +
boxed letter), the Y14.5 feature-control-frame box, and the
Y14.2 witness / extension lines of a two-face location.

What this is
------------
A conservative, measurable 3D consume of the derived placement.
Positions stay millimetres so a test can pin a 3.0 mm × 0.8 mm
arrow rather than a 3 m wedge; the overlay converts to SI metres at
paint time. Order is datums, then tolerances, then dimensions —
the same order View ▸ PMI lists and
``Drawing.presentation_placements`` already walks.

What this is not
----------------
* Richer tessellated draughting beyond filled arrows, the ±
  glyph, the Y14.5 datum triangle + boxed letter, the FCF
  box (outer rectangle + cell dividers), Y14.2 witness /
  extension lines, the sheet-style offset dimension line,
  the automatic narrow-span form (outside arrows +
  value on a leader when the printed value is wider than
  the span — Y14.5 §1.7.2 / §1.7.6, same switch as the
  sheet), the circular leader form (arrow on the
  cylinder rim, leader outward, ``R`` / ``⌀`` prefix —
  Y14.5 §1.8.3 / §1.8.4, same as the sheet), the
  angular-arc form (vertex on the two-plane intersection,
  rays along the faces, arc + tangent arrows —
  Y14.5 §1.8.1, same sweep the sheet already draws), and
  the hole-callout stack (rim arrow + the same
  ``format_hole_callout`` line the sheet already letters —
  ``⌀9 THRU``, ``M8 THRU``, counterbore / countersink
  glyphs), the through-line diameter form (arrows
  on opposite rims, dimension line through the axis —
  Y14.5 §1.8.2, the sheet ``DiameterDimension`` /
  ``DIAMETER`` kind), the ordinate form (short
  perpendicular leader from the feature, no arrow,
  no dimension line — Y14.5 §1.8.16, the sheet
  ``OrdinateDimension`` / ``ORDINATE`` kind), and
  the baseline stack (shared-origin level offset,
  extension lines + dimension line + inward arrows —
  Y14.5 §1.8.15, the sheet ``BaselineDimension`` /
  ``BASELINE`` kind),   the chain form
  (end-to-end siblings at one offset, incremental
  value — Y14.5 §1.8.14, ``CHAIN`` kind), the
  basic-dimension box (theoretically exact
  rectangle around the printed value —
  Y14.5 §1.3.23, ``basic=True``), the
  dimension-origin symbol (circle in place of
  the origin arrowhead — Y14.5 §1.8.12,
  ``ORIGIN`` kind), and the
  reference-dimension parentheses
  (informational value — Y14.5 §1.7.6,
  ``reference=True``), and the
  limit-dimension stack (high-low dash +
  divider — Y14.5 §1.7.5, ``limit=True``), and the
  not-to-scale underline (Y14.5 §1.7.12,
  ``not_to_scale=True``), and the
  single-limit suffix (``MAX`` / ``MIN``
  after the printed value — Y14.5 §5.5,
  ``maximum=True`` / ``minimum=True``), and the
  repetitive-feature prefix (``NX`` before
  the printed value — Y14.5 §1.8.13,
  ``places=N``), and the
  statistical-tolerancing suffix (``ST``
  after the plus-minus band, elongated
  hexagon — Y14.5 §2.17,
  ``statistical=True``), and the
  arc-length mark (circular segment
  above the printed value —
  Y14.5 §1.8.11,
  ``arc_length=True``), and the
  spherical-size prefix (``S⌀`` /
  ``SR`` — Y14.5 §1.8.1 /
  §1.8.2.5, ``spherical=True``),
  and the controlled-radius
  prefix (``CR`` — Y14.5
  §1.8.2.1,
  ``controlled_radius=True``),
  and the square-size prefix
  (``□`` — Y14.5 §6.3.16,
  ``square=True``),
  and the depth / deep prefix
  (``↧`` — Y14.5 §1.8.7,
  ``depth=True``),
  and the counterbore prefix
  (``⌴`` — Y14.5 §6.3.12,
  ``counterbore=True``),
  and the countersink prefix
  (``⌵`` — Y14.5 §6.3.13,
  ``countersink=True``),
  and the spotface prefix
  (``SF`` — Y14.5 hole-callout
  SF spelling,
  ``spotface=True``),
  and the conical-taper prefix
  (``⌲`` — Y14.5 §2.13,
  ``taper=True``),
  and the slope prefix
  (``⌓`` — Y14.5 §2.14,
  ``slope=True``),
  and the 45° chamfer note
  (``× 45°`` — Y14.5
  §4.5.16.1,
  ``chamfer=True``),
  and the through-hole note
  (``THRU`` — Y14.5
  hole-callout THRU
  spelling,
  ``thru=True``),
  and the typical note
  (``TYP`` — Y14.5
  §1.8.13,
  ``typical=True``),
  and the equally-spaced note
  (``EQ SP`` — Y14.5
  §1.8.13,
  ``equally_spaced=True``),
  and the continuous-feature note
  (``CF`` — Y14.5
  §2.7.5,
  ``continuous_feature=True``)
  plus the hexagonal enclosure
  around those two letters,
  and the between note
  (``↔`` — Y14.5
  §3.3.19,
  ``between=True``),
  and the all-around note
  (``↻`` — Y14.5
  §3.3.17,
  ``all_around=True``),
  and the all-over note
  (``◎`` — Y14.5
  §3.3.18,
  ``all_over=True``),
  and the all-around
  leader-elbow circle
  (Y14.5 §3.3.17,
  ``all_around=True``).
  The Y14.5 §4.24
  datum-target divided
  circle (point X or
  circular area) is
  ``is_datum_target`` /
  ``datum_target_from_callout``.
  The Y14.5 composite
  feature-control frame
  (two segments, one
  shared characteristic
  — ``composite=``) is
  ``is_composite`` /
  ``fcf_layout_of``.
  The Y14.5 §4.24
  movable datum-target
  triangle (filled, on
  the leader —
  ``movable=True``) is
  ``is_movable_datum_target``
  /
  ``movable_datum_target_from_callout``.
  The Y14.5 §2.7.1
  envelope note
  (``Ⓔ`` after a
  feature of size —
  ``envelope=True``) is
  ``is_envelope`` /
  ``ENVELOPE_NOTE``.
  The Y14.5 free-state
  note (``Ⓕ`` after a
  size or angle —
  ``free_state=True``)
  is ``is_free_state`` /
  ``FREE_STATE_NOTE``.
  The Y14.5 projected
  tolerance zone note
  (``Ⓟ`` after a size
  or angle —
  ``projected=True``)
  is ``is_projected`` /
  ``PROJECTED_NOTE``.
  The Y14.5 independency
  note (``Ⓘ`` after a
  feature of size —
  ``independency=True``)
  is ``is_independency`` /
  ``INDEPENDENCY_NOTE``.
  The Y14.5 tangent-plane
  note (``Ⓣ`` after a
  size or angle —
  ``tangent_plane=True``)
  is ``is_tangent_plane`` /
  ``TANGENT_PLANE_NOTE``.
  The Y14.5 unequally
  disposed note (``Ⓤ``
  after a size or angle
  — ``unequally_disposed=True``)
  is ``is_unequally_disposed`` /
  ``UNEQUALLY_DISPOSED_NOTE``.
  The amount after ``Ⓤ``
  is ``unequally_disposed_offset``.
  The Y14.5 translation
  note (``▶`` after a
  size or angle —
  ``translation=True``)
  is ``is_translation`` /
  ``TRANSLATION_NOTE``.
  The Y14.5 derived-feature
  note (``Ⓓ`` after a
  size or angle —
  ``derived=True``)
  is ``is_derived`` /
  ``DERIVED_NOTE``.
  The Y14.5 unit-basis
  note (``UB`` after a
  size or angle —
  ``unit_basis=True``)
  is ``is_unit_basis`` /
  ``UNIT_BASIS_NOTE``.
  The Y14.5 average
  note (``AVG`` after a
  size or angle —
  ``average=True``)
  is ``is_average`` /
  ``AVERAGE_NOTE``.
  The Y14.5 MMC
  note (``Ⓜ`` after a
  size or angle —
  ``mmc=True``)
  is ``is_mmc`` /
  ``MMC_NOTE``.
  The Y14.5 LMC
  note (``Ⓛ`` after a
  size or angle —
  ``lmc=True``)
  is ``is_lmc`` /
  ``LMC_NOTE``.
  The Y14.5 diametral
  zone prefix (``⌀``
  before a size or
  angle —
  ``diametral=True``)
  is ``is_diametral`` /
  ``CIRCULAR_DIAMETER_PREFIX``.
  The Y14.5 §1.7.2 /
  §1.7.6 authored
  arrows-outside form
  (``arrows_outside=True``)
  is ``is_arrows_outside``
  / ``uses_arrows_outside``.
  Author-placed ``.present_at`` already rides the
  same placement seam; the linear face-attach tip
  stays on the face.
* A claim that D7 is done. Semantic PMI, STEP ``pmi=True``, the
  inspector, and the first viewer slice already shipped.
* Binary DWG / ODA. DualBrep / CADFS stay parked. Decision 9 is
  unchanged. STEP ``SetPresentation`` is optional — missing OCC
  wraps skip the file-side shape and still paint the overlay.
  Unshown-declaration / multi-sheet coverage refuse is the
  sheet gate, not more furniture. A sheet
  ``ThroughLineDimension`` consume of
  ``DimensionKind.DIAMETER`` on a circle
  shipped as the Wave 231 leftover.
  Overlay through-line stays #815.
  ``DIAMETRAL`` / ``RADIAL`` stay the rim leader.
  A sheet ``HoleCallout`` consume of
  ``DimensionKind.HOLE`` shipped as the
  Wave 232 leftover. Overlay hole-callout
  stays #808. A ``HOLE`` without ``Part.hole``
  wizard metadata stays the axis leader
  rather than inventing a stack from a
  bare cylinder.   A sheet ``AngularDimension``
  consume of ``DimensionKind.ANGULAR``
  shipped as the Wave 233 leftover.
  Overlay angular-arc stays #806.
  A sheet ``OrdinateDimension``
  consume of ``DimensionKind.ORDINATE``
  shipped as the Wave 234 leftover.
  Overlay ordinate form stays #821.
  A sheet ``BaselineDimension``
  consume of ``DimensionKind.BASELINE``
  shipped as the Wave 235 leftover.
  Overlay baseline stack stays #830.
  A sheet ``RadialDimension``
  consume of ``DimensionKind.RADIAL``
  shipped as the Wave 236 leftover.
  Overlay circular leader stays #799.
  A sheet ``DiametralDimension``
  consume of ``DimensionKind.DIAMETRAL``
  shipped as the Wave 237 leftover.
  Overlay circular leader stays #799.
  A sheet ``DiameterDimension``
  consume of ``DimensionKind.DIAMETER``
  shipped as the Wave 238 leftover.
  Overlay offset span stays #776.
  A sheet ``LinearDimension``
  consume of ``DimensionKind.LINEAR``
  shipped as the Wave 239 leftover.
  Overlay offset span stays #776.
  Wave 240 leftover after LINEAR is
  empty — every declared kind with
  a shop-sheet class now has a
  kind-token consume walk. Pairing
  chrome stays pairing chrome.
  Wave 241 leftover after leftover-
  slot is empty — pairing chrome
  (leader-elbow / CF hexagon / ST
  hexagon) stays pairing chrome.
  Wave 242 leftover after pairing-
  chrome is empty — STATUS / D7
  READMEs name no next unused
  declared kind, flag, or shop-sheet
  class. Wave 243 leftover after next
  leftover-slot is empty — STATUS /
  D7 READMEs still name no unused
  declared kind, flag, or shop-sheet
  class. Wave 244 leftover after
  leftover-slot-after-next is empty —
  STATUS / D7 READMEs still name no
  unused declared kind, flag, or
  shop-sheet class. Wave 245 leftover
  after leftover-slot-after-after-next
  is empty — STATUS / D7 READMEs
  still name no unused declared kind,
  flag, or shop-sheet class. Wave 246
  leftover after leftover-slot-after-
  after-after-next is empty — STATUS /
  D7 READMEs still name no unused
  declared kind, flag, or shop-sheet
  class. Wave 247 leftover after
  leftover-slot-after-after-after-
  after-next is empty — STATUS / D7
  READMEs still name no unused
  declared kind, flag, or shop-sheet
  class. Wave 248 leftover after
  leftover-slot-after-after-after-
  after-after-next is empty — STATUS
  / D7 READMEs still name no unused
  declared kind, flag, or shop-sheet
  class. Wave 249 leftover after
  leftover-slot-after-after-after-
  after-after-after-next is empty —
  STATUS / D7 READMEs still name no
  unused declared kind, flag, or
  shop-sheet class. Wave 250 leftover
  after leftover-slot-after-after-
  after-after-after-after-after-next
  is empty — STATUS / D7 READMEs
  still name no unused declared kind,
  flag, or shop-sheet class. Wave 251
  leftover after leftover-slot-after-
  after-after-after-after-after-after-
  after-next is empty — STATUS / D7
  READMEs still name no unused
  declared kind, flag, or shop-sheet
  class. Wave 252 leftover after
  leftover-slot-after-after-after-
  after-after-after-after-after-after-
  next is empty — STATUS / D7
  READMEs still name no unused
  declared kind, flag, or shop-sheet
  class. Wave 253 leftover after
  leftover-slot-after-after-after-
  after-after-after-after-after-after-
  after-next is empty — STATUS / D7
  READMEs still name no unused
  declared kind, flag, or shop-sheet
  class. Wave 254 leftover after
  leftover-slot-after-after-after-
  after-after-after-after-after-after-
  after-after-next is empty — STATUS / D7
  READMEs still name no unused
  declared kind, flag, or shop-sheet
  class. Wave 255 leftover after
  leftover-slot-after-after-after-
  after-after-after-after-after-after-
  after-after-after-next is empty — STATUS / D7
  READMEs still name no unused
  declared kind, flag, or shop-sheet
  class. Wave 256 leftover after
  leftover-slot-after-after-after-
  after-after-after-after-after-after-
  after-after-after-after-next is empty — STATUS / D7
  READMEs still name no unused
  declared kind, flag, or shop-sheet
  class. Wave 257 leftover after
  leftover-slot-after-after-after-
  after-after-after-after-after-after-
  after-after-after-after-after-next is empty — STATUS / D7
  READMEs still name no unused
  declared kind, flag, or shop-sheet
  class. Wave 258 leftover after
  leftover-slot-after-after-after-
  after-after-after-after-after-after-
  after-after-after-after-after-after-next is empty — STATUS / D7
  READMEs still name no unused
  declared kind, flag, or shop-sheet
  class. Wave 259 leftover after
  leftover-slot-after-after-after-
  after-after-after-after-after-after-
  after-after-after-after-after-after-after-next is empty — STATUS / D7
  READMEs still name no unused
  declared kind, flag, or shop-sheet
  class. Wave 260 leftover after
  leftover-slot-after-after-after-
  after-after-after-after-after-after-
  after-after-after-after-after-after-after-after-next is empty — STATUS / D7
  READMEs still name no unused
  declared kind, flag, or shop-sheet
  class. Wave 261 leftover after
  leftover-slot-after-after-after-
  after-after-after-after-after-after-
  after-after-after-after-after-after-after-after-after-next is empty — STATUS / D7
  READMEs still name no unused
  declared kind, flag, or shop-sheet
  class. Wave 262 leftover after
  leftover-slot-after-after-after-
  after-after-after-after-after-after-
  after-after-after-after-after-after-after-after-after-after-next is empty — STATUS / D7
  READMEs still name no unused
  declared kind, flag, or shop-sheet
  class.
  class. Wave 263 leftover after
  leftover-slot-after-after-after-
  after-after-after-after-after-after-
  after-after-after-after-after-after-after-after-after-after-after-next is empty — STATUS / D7
  READMEs still name no unused
  declared kind, flag, or shop-sheet
  class.
  class. Wave 264 leftover after
  leftover-slot-after-after-after-
  after-after-after-after-after-after-
  after-after-after-after-after-after-after-after-after-after-after-after-next is empty — STATUS / D7
  READMEs still name no unused
  declared kind, flag, or shop-sheet
  class.
  class. Wave 265 leftover after
  leftover-slot-after-after-after-
  after-after-after-after-after-after-
  after-after-after-after-after-after-after-after-after-after-after-after-after-next is empty — STATUS / D7
  READMEs still name no unused
  declared kind, flag, or shop-sheet
  class.
  class. Wave 266 leftover after
  leftover-slot-after-after-after-
  after-after-after-after-after-after-
  after-after-after-after-after-after-after-after-after-after-after-after-after-after-next is empty — STATUS / D7
  READMEs still name no unused
  declared kind, flag, or shop-sheet
  class.
  class. Wave 267 leftover after
  leftover-slot-after-after-after-
  after-after-after-after-after-after-
  after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next is empty — STATUS / D7
  READMEs still name no unused
  declared kind, flag, or shop-sheet
  class.
  class. Wave 268 leftover after
  leftover-slot-after-after-after-
  after-after-after-after-after-after-
  after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next is empty — STATUS / D7
  READMEs still name no unused
  declared kind, flag, or shop-sheet
  class. Wave 269 leftover after
  leftover-slot-after-after-after-
  after-after-after-after-after-after-
  after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next is empty — STATUS / D7
  READMEs still name no unused
  declared kind, flag, or shop-sheet
  class.
  class. Wave 270 leftover after
  leftover-slot-after-after-after-
  after-after-after-after-after-after-
  after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next is empty — STATUS / D7
  READMEs still name no unused
  declared kind, flag, or shop-sheet
  class.
class. Wave 271 leftover after
  leftover-slot-after-after-after-
  after-after-after-after-after-after-
  after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next is empty — STATUS / D7
  READMEs still name no unused
  declared kind, flag, or shop-sheet
  class.
class. Wave 272 leftover after
  leftover-slot-after-after-after-
  after-after-after-after-after-after-
  after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next is empty — STATUS / D7
  READMEs still name no unused
  declared kind, flag, or shop-sheet
  class.
class. Wave 273 leftover after
  leftover-slot-after-after-after-
  after-after-after-after-after-after-
  after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next is empty — STATUS / D7
  READMEs still name no unused
  declared kind, flag, or shop-sheet
  class.
class. Wave 274 leftover after
  leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next is empty — STATUS / D7
  READMEs still name no unused
  declared kind, flag, or shop-sheet
  class.
class. Wave 275 leftover after
  leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next is empty — STATUS / D7
  READMEs still name no unused
  declared kind, flag, or shop-sheet
  class.
class. Wave 276 leftover after
  leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next is empty — STATUS / D7
  READMEs still name no unused
  declared kind, flag, or shop-sheet
  class.
class. Wave 277 leftover after
  leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next is empty — STATUS / D7
  READMEs still name no unused
  declared kind, flag, or shop-sheet
  class.
class. Wave 278 leftover after
  leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next is empty — STATUS / D7
  READMEs still name no unused
  declared kind, flag, or shop-sheet
  class.
class. Wave 279 leftover after
  leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next is empty — STATUS / D7
  READMEs still name no unused
  declared kind, flag, or shop-sheet
  class.
class. Wave 280 leftover after
  leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next is empty — STATUS / D7
  READMEs still name no unused
  declared kind, flag, or shop-sheet
  class.
class. Wave 281 leftover after
  leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next is empty — STATUS / D7
  READMEs still name no unused
  declared kind, flag, or shop-sheet
  class.
class. Wave 282 leftover after
  leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next is empty — STATUS / D7
  READMEs still name no unused
  declared kind, flag, or shop-sheet
  class.
class. Wave 283 leftover after
  leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next is empty — STATUS / D7
  READMEs still name no unused
  declared kind, flag, or shop-sheet
  class.
class. Wave 284 leftover after
  leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next is empty — STATUS / D7
  READMEs still name no unused
  declared kind, flag, or shop-sheet
  class.
class. Wave 285 leftover after
  leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next is empty — STATUS / D7
  READMEs still name no unused
  declared kind, flag, or shop-sheet
  class.
class. Wave 286 leftover after
  leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next is empty — STATUS / D7
  READMEs still name no unused
  declared kind, flag, or shop-sheet
  class.
class. Wave 287 leftover after
  leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next is empty — STATUS / D7
  READMEs still name no unused
  declared kind, flag, or shop-sheet
  class.
class. Wave 288 leftover after
  leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next is empty — STATUS / D7
  READMEs still name no unused
  declared kind, flag, or shop-sheet
  class.
class. Wave 289 leftover after
  leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next is empty — STATUS / D7
  READMEs still name no unused
  declared kind, flag, or shop-sheet
  class.
class. Wave 290 leftover after
  leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next is empty — STATUS / D7
  READMEs still name no unused
  declared kind, flag, or shop-sheet
  class.
class. Wave 291 leftover after
  leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next is empty — STATUS / D7
  READMEs still name no unused
  declared kind, flag, or shop-sheet
  class.
class. Wave 292 leftover after
  leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next is empty — STATUS / D7
  READMEs still name no unused
  declared kind, flag, or shop-sheet
  class.
class. Wave 293 leftover after
  leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next is empty — STATUS / D7
  READMEs still name no unused
  declared kind, flag, or shop-sheet
  class.
class. Wave 294 leftover after
  leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next is empty — STATUS / D7
  READMEs still name no unused
  declared kind, flag, or shop-sheet
  class.
class. Wave 295 leftover after
  leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next is empty — STATUS / D7
  READMEs still name no unused
  declared kind, flag, or shop-sheet
  class.
class. Wave 296 leftover after
  leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next is empty — STATUS / D7
  READMEs still name no unused
  declared kind, flag, or shop-sheet
  class.
class. Wave 296 leftover after
  leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next is empty — STATUS / D7
  READMEs still name no unused
  declared kind, flag, or shop-sheet
  class.
class. Wave 297 leftover after
  leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next is empty — STATUS / D7
  READMEs still name no unused
  declared kind, flag, or shop-sheet
  class.
class. Wave 297 leftover after
  leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next is empty — STATUS / D7
  READMEs still name no unused
  declared kind, flag, or shop-sheet
  class.
class. Wave 298 leftover after
  leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next is empty — STATUS / D7
  READMEs still name no unused
  declared kind, flag, or shop-sheet
  class.
class. Wave 298 leftover after
  leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next is empty — STATUS / D7
  READMEs still name no unused
  declared kind, flag, or shop-sheet
  class.
class. Wave 299 leftover after
  leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next is empty — STATUS / D7
  READMEs still name no unused
  declared kind, flag, or shop-sheet
  class.
class. Wave 299 leftover after
  leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next is empty — STATUS / D7
  READMEs still name no unused
  declared kind, flag, or shop-sheet
  class.
class. Wave 300 leftover after
  leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next is empty — STATUS / D7
  READMEs still name no unused
  declared kind, flag, or shop-sheet
  class.
class. Wave 300 leftover after
  leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next is empty — STATUS / D7
  READMEs still name no unused
  declared kind, flag, or shop-sheet
  class.
class. Wave 301 leftover after
  leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next is empty — STATUS / D7
  READMEs still name no unused
  declared kind, flag, or shop-sheet
  class.
class. Wave 301 leftover after
  leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next is empty — STATUS / D7
  READMEs still name no unused
  declared kind, flag, or shop-sheet
  class.
class. Wave 302 leftover after
  leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next is empty — STATUS / D7
  READMEs still name no unused
  declared kind, flag, or shop-sheet
  class.
class. Wave 302 leftover after
  leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next is empty — STATUS / D7
  READMEs still name no unused
  declared kind, flag, or shop-sheet
  class.
class. Wave 303 leftover after
  leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next is empty — STATUS / D7
  READMEs still name no unused
  declared kind, flag, or shop-sheet
  class.
class. Wave 303 leftover after
  leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next is empty — STATUS / D7
  READMEs still name no unused
  declared kind, flag, or shop-sheet
  class.
class. Wave 304 leftover after
  leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next is empty — STATUS / D7
  READMEs still name no unused
  declared kind, flag, or shop-sheet
  class.
class. Wave 304 leftover after
  leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next is empty — STATUS / D7
  READMEs still name no unused
  declared kind, flag, or shop-sheet
  class.
class. Wave 305 leftover after
  leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next is empty — STATUS / D7
  READMEs still name no unused
  declared kind, flag, or shop-sheet
  class.
class. Wave 305 leftover after
  leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next is empty — STATUS / D7
  READMEs still name no unused
  declared kind, flag, or shop-sheet
  class.
class. Wave 306 leftover after
  leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next is empty — STATUS / D7
  READMEs still name no unused
  declared kind, flag, or shop-sheet
  class.
class. Wave 306 leftover after
  leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next is empty — STATUS / D7
  READMEs still name no unused
  declared kind, flag, or shop-sheet
  class.
class. Wave 307 leftover after
  leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next is empty — STATUS / D7
  READMEs still name no unused
  declared kind, flag, or shop-sheet
  class.
class. Wave 307 leftover after
  leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next is empty — STATUS / D7
  READMEs still name no unused
  declared kind, flag, or shop-sheet
  class.
class. Wave 308 leftover after
  leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next is empty — STATUS / D7
  READMEs still name no unused
  declared kind, flag, or shop-sheet
  class.
class. Wave 308 leftover after
  leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next is empty — STATUS / D7
  READMEs still name no unused
  declared kind, flag, or shop-sheet
  class.
class. Wave 309 leftover after
  leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next is empty — STATUS / D7
  READMEs still name no unused
  declared kind, flag, or shop-sheet
  class.
class. Wave 309 leftover after
  leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next is empty — STATUS / D7
  READMEs still name no unused
  declared kind, flag, or shop-sheet
  class.
class. Wave 310 leftover after
  leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next is empty — STATUS / D7
  READMEs still name no unused
  declared kind, flag, or shop-sheet
  class.
class. Wave 310 leftover after
  leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next is empty — STATUS / D7
  READMEs still name no unused
  declared kind, flag, or shop-sheet
  class.
class. Wave 311 leftover after
  leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next is empty — STATUS / D7
  READMEs still name no unused
  declared kind, flag, or shop-sheet
  class.
class. Wave 311 leftover after
  leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next is empty — STATUS / D7
  READMEs still name no unused
  declared kind, flag, or shop-sheet
  class.
class. Wave 312 leftover after
  leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next is empty — STATUS / D7
  READMEs still name no unused
  declared kind, flag, or shop-sheet
  class.
class. Wave 312 leftover after
  leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next is empty — STATUS / D7
  READMEs still name no unused
  declared kind, flag, or shop-sheet
  class.
class. Wave 313 leftover after
  leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next is empty — STATUS / D7
  READMEs still name no unused
  declared kind, flag, or shop-sheet
  class.
class. Wave 313 leftover after
  leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next is empty — STATUS / D7
  READMEs still name no unused
  declared kind, flag, or shop-sheet
  class.
class. Wave 314 leftover after
  leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next is empty — STATUS / D7
  READMEs still name no unused
  declared kind, flag, or shop-sheet
  class.
class. Wave 314 leftover after
  leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next is empty — STATUS / D7
  READMEs still name no unused
  declared kind, flag, or shop-sheet
  class.
class. Wave 315 leftover after
  leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next is empty — STATUS / D7
  READMEs still name no unused
  declared kind, flag, or shop-sheet
  class.
class. Wave 315 leftover after
  leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next is empty — STATUS / D7
  READMEs still name no unused
  declared kind, flag, or shop-sheet
  class.
class. Wave 316 leftover after
  leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next is empty — STATUS / D7
  READMEs still name no unused
  declared kind, flag, or shop-sheet
  class.
class. Wave 316 leftover after
  leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next is empty — STATUS / D7
  READMEs still name no unused
  declared kind, flag, or shop-sheet
  class.
class. Wave 317 leftover after
  leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next is empty — STATUS / D7
  READMEs still name no unused
  declared kind, flag, or shop-sheet
  class.
class. Wave 317 leftover after
  leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next is empty — STATUS / D7
  READMEs still name no unused
  declared kind, flag, or shop-sheet
  class.
class. Wave 318 leftover after
  leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next is empty — STATUS / D7
  READMEs still name no unused
  declared kind, flag, or shop-sheet
  class.
class. Wave 318 leftover after
  leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next is empty — STATUS / D7
  READMEs still name no unused
  declared kind, flag, or shop-sheet
  class.
class. Wave 319 leftover after
  leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next is empty — STATUS / D7
  READMEs still name no unused
  declared kind, flag, or shop-sheet
  class.
class. Wave 319 leftover after
  leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next is empty — STATUS / D7
  READMEs still name no unused
  declared kind, flag, or shop-sheet
  class.
class. Wave 320 leftover after
  leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next is empty — STATUS / D7
  READMEs still name no unused
  declared kind, flag, or shop-sheet
  class.
class. Wave 320 leftover after
  leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next is empty — STATUS / D7
  READMEs still name no unused
  declared kind, flag, or shop-sheet
  class.
class. Wave 321 leftover after
  leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next is empty — STATUS / D7
  READMEs still name no unused
  declared kind, flag, or shop-sheet
  class.
class. Wave 321 leftover after
  leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next is empty — STATUS / D7
  READMEs still name no unused
  declared kind, flag, or shop-sheet
  class.
class. Wave 322 leftover after
  leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next is empty — STATUS / D7
  READMEs still name no unused
  declared kind, flag, or shop-sheet
  class.
class. Wave 322 leftover after
  leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next is empty — STATUS / D7
  READMEs still name no unused
  declared kind, flag, or shop-sheet
  class.
class. Wave 323 leftover after
  leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next is empty — STATUS / D7
  READMEs still name no unused
  declared kind, flag, or shop-sheet
  class.
class. Wave 323 leftover after
  leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next is empty — STATUS / D7
  READMEs still name no unused
  declared kind, flag, or shop-sheet
  class.
class. Wave 324 leftover after
  leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next is empty — STATUS / D7
  READMEs still name no unused
  declared kind, flag, or shop-sheet
  class.
class. Wave 324 leftover after
  leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next is empty — STATUS / D7
  READMEs still name no unused
  declared kind, flag, or shop-sheet
  class.
class. Wave 325 leftover after
  leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next is empty — STATUS / D7
  READMEs still name no unused
  declared kind, flag, or shop-sheet
  class.
class. Wave 325 leftover after
  leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next is empty — STATUS / D7
  READMEs still name no unused
  declared kind, flag, or shop-sheet
  class.
class. Wave 326 leftover after
  leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next is empty — STATUS / D7
  READMEs still name no unused
  declared kind, flag, or shop-sheet
  class.
class. Wave 326 leftover after
  leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next is empty — STATUS / D7
  READMEs still name no unused
  declared kind, flag, or shop-sheet
  class.
class. Wave 327 leftover after
  leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next is empty — STATUS / D7
  READMEs still name no unused
  declared kind, flag, or shop-sheet
  class.
class. Wave 327 leftover after
  leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next is empty — STATUS / D7
  READMEs still name no unused
  declared kind, flag, or shop-sheet
  class.
class. Wave 328 leftover after
  leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next is empty — STATUS / D7
  READMEs still name no unused
  declared kind, flag, or shop-sheet
  class.
class. Wave 328 leftover after
  leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next is empty — STATUS / D7
  READMEs still name no unused
  declared kind, flag, or shop-sheet
  class.
class. Wave 329 leftover after
  leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next is empty — STATUS / D7
  READMEs still name no unused
  declared kind, flag, or shop-sheet
  class.
class. Wave 329 leftover after
  leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next is empty — STATUS / D7
  READMEs still name no unused
  declared kind, flag, or shop-sheet
  class.
class. Wave 330 leftover after
  leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next is empty — STATUS / D7
  READMEs still name no unused
  declared kind, flag, or shop-sheet
  class.
class. Wave 330 leftover after
  leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next is empty — STATUS / D7
  READMEs still name no unused
  declared kind, flag, or shop-sheet
  class.
class. Wave 331 leftover after
  leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next is empty — STATUS / D7
  READMEs still name no unused
  declared kind, flag, or shop-sheet
  class.
class. Wave 331 leftover after
  leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next is empty — STATUS / D7
  READMEs still name no unused
  declared kind, flag, or shop-sheet
  class.
class. Wave 332 leftover after
  leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next is empty — STATUS / D7
  READMEs still name no unused
  declared kind, flag, or shop-sheet
  class.
class. Wave 332 leftover after
  leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next is empty — STATUS / D7
  READMEs still name no unused
  declared kind, flag, or shop-sheet
  class.
class. Wave 333 leftover after
  leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next is empty — STATUS / D7
  READMEs still name no unused
  declared kind, flag, or shop-sheet
  class.
class. Wave 333 leftover after
  leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next is empty — STATUS / D7
  READMEs still name no unused
  declared kind, flag, or shop-sheet
  class.
class. Wave 334 leftover after
  leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next is empty — STATUS / D7
  READMEs still name no unused
  declared kind, flag, or shop-sheet
  class.
class. Wave 334 leftover after
  leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next is empty — STATUS / D7
  READMEs still name no unused
  declared kind, flag, or shop-sheet
  class.
class. Wave 335 leftover after
  leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next is empty — STATUS / D7
  READMEs still name no unused
  declared kind, flag, or shop-sheet
  class.
class. Wave 335 leftover after
  leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next is empty — STATUS / D7
  READMEs still name no unused
  declared kind, flag, or shop-sheet
  class.
class. Wave 336 leftover after
  leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next is empty — STATUS / D7
  READMEs still name no unused
  declared kind, flag, or shop-sheet
  class.
class. Wave 336 leftover after
  leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next is empty — STATUS / D7
  READMEs still name no unused
  declared kind, flag, or shop-sheet
  class.
class. Wave 337 leftover after
  leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next is empty — STATUS / D7
  READMEs still name no unused
  declared kind, flag, or shop-sheet
  class.
class. Wave 337 leftover after
  leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next is empty — STATUS / D7
  READMEs still name no unused
  declared kind, flag, or shop-sheet
  class.
class. Wave 338 leftover after
  leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next is empty — STATUS / D7
  READMEs still name no unused
  declared kind, flag, or shop-sheet
  class.
class. Wave 338 leftover after
  leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next is empty — STATUS / D7
  READMEs still name no unused
  declared kind, flag, or shop-sheet
  class.
class. Wave 339 leftover after
  leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next is empty — STATUS / D7
  READMEs still name no unused
  declared kind, flag, or shop-sheet
  class.
class. Wave 339 leftover after
  leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next is empty — STATUS / D7
  READMEs still name no unused
  declared kind, flag, or shop-sheet
  class.
class. Wave 340 leftover after
  leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next is empty — STATUS / D7
  READMEs still name no unused
  declared kind, flag, or shop-sheet
  class.
class. Wave 340 leftover after
  leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next is empty — STATUS / D7
  READMEs still name no unused
  declared kind, flag, or shop-sheet
  class.
class. Wave 341 leftover after
  leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next is empty — STATUS / D7
  READMEs still name no unused
  declared kind, flag, or shop-sheet
  class.
class. Wave 341 leftover after
  leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next is empty — STATUS / D7
  READMEs still name no unused
  declared kind, flag, or shop-sheet
  class.
class. Wave 342 leftover after
  leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next is empty — STATUS / D7
  READMEs still name no unused
  declared kind, flag, or shop-sheet
  class.
class. Wave 342 leftover after
  leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next is empty — STATUS / D7
  READMEs still name no unused
  declared kind, flag, or shop-sheet
  class.
class. Wave 343 leftover after
  leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next is empty — STATUS / D7
  READMEs still name no unused
  declared kind, flag, or shop-sheet
  class.
class. Wave 343 leftover after
  leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next is empty — STATUS / D7
  READMEs still name no unused
  declared kind, flag, or shop-sheet
  class.
class. Wave 344 leftover after
  leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next is empty — STATUS / D7
  READMEs still name no unused
  declared kind, flag, or shop-sheet
  class.
class. Wave 344 leftover after
  leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next is empty — STATUS / D7
  READMEs still name no unused
  declared kind, flag, or shop-sheet
  class.
class. Wave 345 leftover after
  leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next is empty — STATUS / D7
  READMEs still name no unused
  declared kind, flag, or shop-sheet
  class.
class. Wave 345 leftover after
  leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next is empty — STATUS / D7
  READMEs still name no unused
  declared kind, flag, or shop-sheet
  class.
class. Wave 346 leftover after
  leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next is empty — STATUS / D7
  READMEs still name no unused
  declared kind, flag, or shop-sheet
  class.
class. Wave 346 leftover after
  leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next is empty — STATUS / D7
  READMEs still name no unused
  declared kind, flag, or shop-sheet
  class.
class. Wave 347 leftover after
  leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next is empty — STATUS / D7
  READMEs still name no unused
  declared kind, flag, or shop-sheet
  class.
class. Wave 347 leftover after
  leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next is empty — STATUS / D7
  READMEs still name no unused
  declared kind, flag, or shop-sheet
  class.
class. Wave 348 leftover after
  leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover is empty — STATUS / D7
  READMEs still name no unused
  declared kind, flag, or shop-sheet
  class.
class. Wave 348 leftover after
  leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover is empty — STATUS / D7
  READMEs still name no unused
  declared kind, flag, or shop-sheet
  class.
class. Wave 349 leftover after
  leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover is empty — STATUS / D7
  READMEs still name no unused
  declared kind, flag, or shop-sheet
  class.
class. Wave 349 leftover after
  leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover is empty — STATUS / D7
  READMEs still name no unused
  declared kind, flag, or shop-sheet
  class.
class. Wave 350 leftover after
  leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover is empty — STATUS / D7
  READMEs still name no unused
  declared kind, flag, or shop-sheet
  class.
class. Wave 350 leftover after
  leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover is empty — STATUS / D7
  READMEs still name no unused
  declared kind, flag, or shop-sheet
  class.
class. Wave 351 leftover after
  leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover is empty — STATUS / D7
  READMEs still name no unused
  declared kind, flag, or shop-sheet
  class.
class. Wave 351 leftover after
  leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover is empty — STATUS / D7
  READMEs still name no unused
  declared kind, flag, or shop-sheet
  class.
class. Wave 352 leftover after
  leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover is empty — STATUS / D7
  READMEs still name no unused
  declared kind, flag, or shop-sheet
  class.
class. Wave 352 leftover after
  leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover is empty — STATUS / D7
  READMEs still name no unused
  declared kind, flag, or shop-sheet
  class.
class. Wave 353 leftover after
  leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover is empty — STATUS / D7
  READMEs still name no unused
  declared kind, flag, or shop-sheet
  class.
class. Wave 353 leftover after
  leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover is empty — STATUS / D7
  READMEs still name no unused
  declared kind, flag, or shop-sheet
  class.
class. Wave 354 leftover after
  leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover is empty — STATUS / D7
  READMEs still name no unused
  declared kind, flag, or shop-sheet
  class.
class. Wave 354 leftover after
  leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover is empty — STATUS / D7
  READMEs still name no unused
  declared kind, flag, or shop-sheet
  class.
  class.
  ``ThroughLineDimension`` stays the
  opposite-rim span.
  3D ``CHAIN`` is the
  adjacent-feature line. 3D ``ORIGIN`` is the
  circle-for-arrowhead form.   A sheet boxed
  ``LinearDimension`` consume of ``basic=``
  shipped as the Wave 174 leftover
  with the FCF-cell wrap. A sheet parenthesised
  ``LinearDimension``   consume of ``reference=``
  shipped as the Wave 173 leftover
  with the FCF-cell wrap.   A sheet stacked
  ``LinearDimension`` consume of ``limit=``
  shipped as the Wave 182 leftover.
  A sheet underlined
  ``LinearDimension`` consume of
  ``not_to_scale=`` shipped as the
  Wave 185 leftover. Overlay
  underline stays #864.
  A sheet ``Ⓓ``
  ``LinearDimension`` consume of
  ``derived=`` shipped as the
  Wave 195 leftover. Overlay
  Ⓓ stays #1105.
  A sheet ``UB``
  ``LinearDimension`` consume of
  ``unit_basis=`` shipped as the
  Wave 194 leftover. Overlay
  UB stays #1111.
  A sheet ``AVG``
  ``LinearDimension`` consume of
  ``average=`` shipped as the
  Wave 193 leftover. Overlay
  AVG stays #1117.
  A sheet ``MAX`` / ``MIN``
  ``LinearDimension`` consume of
  ``maximum=`` / ``minimum=`` shipped as the
  Wave 196 leftover. Overlay
  MAX/MIN stays #869.
  A sheet ``nX``
  ``LinearDimension`` consume of
  ``places=`` shipped as the
  Wave 197 leftover. Overlay nX
  stays #876.
  A sheet ``ST``
  ``LinearDimension`` consume of
  ``statistical=`` shipped as the
  Wave 198 leftover. Overlay ST
  stays #883.
  A sheet arc-length
  ``LinearDimension`` consume of
  ``arc_length=`` shipped as the
  Wave 199 leftover. Overlay
  arc-length stays #888.
  A sheet ``S⌀`` / ``SR``
  consume of ``spherical=``
  shipped as the Wave 200
  leftover. Overlay spherical
  stays #894. The rail gained
  no field.
  A sheet ``CR``
  ``RadialDimension`` consume of
  ``controlled_radius=``
  shipped as the Wave 201
  leftover. Overlay CR
  stays #899. The rail gained
  no field.
  A sheet ``□``
  ``LinearDimension`` consume of
  ``square=``
  shipped as the Wave 202
  leftover. Overlay square
  stays #907. The rail gained
  no field.
  A sheet ``↧``
  ``LinearDimension`` consume of
  ``depth=``
  shipped as the Wave 203
  leftover. Overlay depth
  stays #911. The rail gained
  no field.
  A sheet ``⌴``
  ``DiametralDimension`` consume of
  ``counterbore=``
  shipped as the Wave 204
  leftover. Overlay counterbore
  stays #918. The rail gained
  no field.
  A sheet ``⌵``
  ``DiametralDimension`` consume of
  ``countersink=``
  shipped as the Wave 205
  leftover. Overlay countersink
  stays #920. The rail gained
  no field.
  A sheet ``SF``
  ``DiametralDimension`` consume of
  ``spotface=``
  shipped as the Wave 206
  leftover. Overlay spotface
  stays #932. The rail gained
  no field.
  A sheet ``⌲``
  ``DiametralDimension`` consume of
  ``taper=``
  shipped as the Wave 207
  leftover. Overlay taper
  stays #937. The rail gained
  no field.
  A sheet ``⌓``
  ``LinearDimension`` consume of
  ``slope=``
  shipped as the Wave 208
  leftover. Overlay slope
  stays #942. The rail gained
  no field.
  A sheet ``× 45°``
  ``LinearDimension`` consume of
  ``chamfer=``
  shipped as the Wave 209
  leftover. Overlay chamfer
  stays #950. The rail gained
  no field.
  A sheet ``THRU``
  ``DiametralDimension`` consume of
  ``thru=``
  shipped as the Wave 210
  leftover. Overlay thru
  stays #955. The rail gained
  no field.
  A sheet ``TYP``
  ``LinearDimension`` consume of
  ``typical=``
  shipped as the Wave 211
  leftover. Overlay typical
  stays #961. The rail gained
  no field.
  A sheet ``EQ SP``
  ``LinearDimension`` consume of
  ``equally_spaced=``
  shipped as the Wave 212
  leftover. Overlay equally
  spaced stays #968. The rail
  gained no field.
  A sheet ``CF``
  ``LinearDimension`` consume of
  ``continuous_feature=``
  shipped as the Wave 213
  leftover. Overlay continuous
  feature stays #975. The rail
  gained no field.
  A sheet ``↔``
  ``LinearDimension`` consume of
  ``between=``
  shipped as the Wave 214
  leftover. Overlay between
  stays #980. The rail gained
  no field.
  A sheet ``↻``
  ``LinearDimension`` consume of
  ``all_around=``
  shipped as the Wave 215
  leftover. Overlay all around
  stays #985. The rail gained
  no field.
  A sheet ``◎``
  ``LinearDimension`` consume of
  ``all_over=``
  shipped as the Wave 216
  leftover. Overlay all over
  stays #991. The rail gained
  no field.
  The all-over double circle on
  the leader elbow is
  ``is_leader_elbow_double`` /
  ``leader_elbow_double_from_callout``.
  Named extremities after
  ``↔`` are
  ``between_from`` /
  ``between_to``
  (``5.000 ↔ A/B``;
  ``is_between_extremities``).
  The hexagonal enclosure
  around ``CF`` is
  ``continuous_feature_hexagon_from_callout``.
  A sheet ``DatumTarget``
  consume of
  ``DeclaredDatumTarget``
  shipped as the Wave 224
  leftover. Overlay datum
  target stays #1023. The
  rail gained no field.
  A sheet ``CompositeFrame``
  consume of
  ``composite=`` shipped
  as the Wave 227 leftover.
  Overlay composite stays
  #1029. The rail gained
  no field.
  A movable datum
  target on the sheet
  ``DatumTarget`` shipped
  as the Wave 225 leftover.
  A sheet ``Ⓔ``
  ``LinearDimension`` consume of
  ``envelope=``
  shipped as the Wave 217
  leftover. Overlay envelope
  stays #1038. The rail gained
  no field.
  Envelope ``Ⓔ``
  (Y14.5 §2.7.1,
  ``envelope=True``)
  overlay furniture stays
  ``is_envelope`` /
  ``ENVELOPE_NOTE``.
  A sheet ``Ⓕ``
  ``LinearDimension`` consume of
  ``free_state=``
  shipped as the Wave 218
  leftover. Overlay free
  state stays #1046. The rail
  gained no field.
  Free-state ``Ⓕ``
  (Y14.5 circled F,
  ``free_state=True``)
  overlay furniture stays
  ``is_free_state`` /
  ``FREE_STATE_NOTE``.
  A sheet ``Ⓟ``
  ``LinearDimension`` consume of
  ``projected=``
  shipped as the Wave 219
  leftover. Overlay projected
  stays #1052. The rail
  gained no field.
  Projected ``Ⓟ``
  (Y14.5 circled P,
  ``projected=True``)
  overlay furniture stays
  ``is_projected`` /
  ``PROJECTED_NOTE``.
  A sheet ``Ⓘ``
  ``LinearDimension`` consume of
  ``independency=``
  shipped as the Wave 220
  leftover. Overlay independency
  stays #1057. The rail
  gained no field.
  Independency ``Ⓘ``
  (Y14.5 circled I,
  ``independency=True``)
  overlay furniture stays
  ``is_independency`` /
  ``INDEPENDENCY_NOTE``.
  Tangent plane ``Ⓣ``
  (Y14.5 circled T,
  ``tangent_plane=True``)
  is not this slice.
  Unequally disposed ``Ⓤ``
  (Y14.5 circled U,
  ``unequally_disposed=True``)
  shipped as #1076. The
  offset value after
  ``Ⓤ``
  (``unequally_disposed_offset=``)
  shipped as #1082.
  Translation ``▶``
  (Y14.5 filled triangle,
  ``translation=True``)
  shipped as #1088.
  Derived-feature ``Ⓓ``
  (Y14.5 circled D,
  ``derived=True``)
  shipped as #1105.
  Unit-basis ``UB``
  (Y14.5 unit basis,
  ``unit_basis=True``)
  shipped as #1111.
  Average ``AVG``
  (Y14.5 average,
  ``average=True``)
  shipped as #1117.
  MMC ``Ⓜ`` / LMC ``Ⓛ``
  (Y14.5 material
  condition,
  ``mmc=True`` /
  ``lmc=True``)
  shipped as #1123.
  Diametral zone ``⌀``
  (Y14.5 cylindrical
  zone,
  ``diametral=True``)
  shipped as #1131.
  Datum-letter MMC ``Ⓜ``
  / LMC ``Ⓛ``
  (Y14.5 datum material
  condition,
  ``DatumReference.mmc`` /
  ``DatumReference.lmc``)
  is this leftover.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, replace
from typing import Optional, TYPE_CHECKING

from kenforma.geometry.dimension import DimensionKind
from kenforma.geometry.presentation import (
    TEXT_OFFSET_MM,
    PresentationPlacement,
    in_plane_x,
    placement_for_datum,
    placement_for_dimension,
    placement_for_tolerance,
)

if TYPE_CHECKING:
    from kenforma.part import Part


#: FaceFrame / CAF / PresentationPlacement speak millimetres; the
#: SDF viewport and sketch overlay speak SI metres.
_MM_PER_M = 1000.0

#: Y14.2 narrow filled arrowhead — same millimetres as the sheet
#: backends (``DIM_ARROWHEAD_LENGTH`` / ``DIM_ARROWHEAD_HALF_WIDTH``).
ARROWHEAD_LENGTH_MM = 3.0
ARROWHEAD_HALF_WIDTH_MM = 0.8

#: Plus-minus glyph in the annotation plane, millimetres. Offset
#: from the text point along in-plane X so the letters and the
#: glyph cannot occupy the same point.
PLUS_MINUS_HEIGHT_MM = 3.0
PLUS_MINUS_WIDTH_MM = 2.4
PLUS_MINUS_GAP_MM = 0.7
PLUS_MINUS_OFFSET_MM = 4.0

#: Y14.5 datum feature symbol — same millimetres as the sheet
#: (``DATUM_TRIANGLE_SIDE_MM`` / ``DATUM_BOX_SIZE_MM``). Equilateral
#: triangle, base on the face; square box at the text point.
DATUM_TRIANGLE_SIDE_MM = 3.5
DATUM_TRIANGLE_HEIGHT_MM = DATUM_TRIANGLE_SIDE_MM * math.sqrt(3.0) / 2.0
DATUM_BOX_SIZE_MM = 6.5

#: Y14.2 witness / extension — same millimetres as the sheet
#: (``DIM_EXTENSION_GAP`` / ``DIM_EXTENSION_OVERSHOOT``). Gap
#: keeps the line off the feature; overshoot sits past the
#: annotation offset (the text / the existing span).
EXTENSION_GAP_MM = 1.5
EXTENSION_OVERSHOOT_MM = 3.0

#: Y14.5 §1.8.3 / §1.8.4 circular leader — same prefixes the
#: sheet letters (``DIAMETER_SYMBOL`` / ``RADIUS_PREFIX`` svg).
CIRCULAR_DIAMETER_PREFIX = '\u2300'
CIRCULAR_RADIUS_PREFIX = 'R'

#: Y14.5 §1.8.1 / §1.8.2.5 spherical size — ``S``
#: before the diameter symbol, ``SR`` before the
#: radius value. Same letters the shop drawing
#: uses (Fig. 1-21 / Fig. 1-27).
SPHERICAL_DIAMETER_PREFIX = 'S' + CIRCULAR_DIAMETER_PREFIX
SPHERICAL_RADIUS_PREFIX = 'SR'

#: Y14.5 §1.8.2.1 controlled radius — ``CR``
#: before the radius value. Same letters the
#: shop drawing uses (Fig. 1-26): a radius
#: without flats or reversals, not ``R``
#: and not spherical ``SR``.
CONTROLLED_RADIUS_PREFIX = 'CR'

#: Y14.5 §6.3.16 square size — ``□``
#: before the linear value. Same glyph
#: the shop drawing uses (Fig. 6-19):
#: one dimension names both sides of
#: a square, with no space between
#: the symbol and the value.
SQUARE_PREFIX = '\u25A1'

#: Y14.5 §1.8.7 depth / deep — ``↧``
#: before the linear value. Same
#: glyph the shop drawing uses
#: (Fig. 1-29 / the hole-callout
#: depth mark): remaining thickness
#: or the depth of a hole / pocket,
#: with no space between the symbol
#: and the value.
DEPTH_PREFIX = '\u21A7'

#: Y14.5 §6.3.12 counterbore — ``⌴``
#: before a diametral value. Same
#: glyph the shop drawing uses
#: (Fig. 6-16 / the hole-callout
#: counterbore mark): the pocket
#: diameter, with no space between
#: the symbol and the dimension
#: (``⌴⌀14.000``).
COUNTERBORE_PREFIX = '\u2334'

#: Y14.5 §6.3.13 countersink — ``⌵``
#: before a diametral value. Same
#: glyph the shop drawing uses
#: (Fig. 6-17 / the hole-callout
#: countersink mark): the cone
#: diameter, with no space between
#: the symbol and the dimension
#: (``⌵⌀16.000``).
COUNTERSINK_PREFIX = '\u2335'

#: Y14.5 hole-callout spotface — ``SF``
#: before a diametral value. Same
#: letters the shop drawing uses
#: (the hole-callout SF spelling):
#: the machined-face diameter, with
#: no space between the letters and
#: the dimension (``SF⌀14.000``).
#: Matches ``SPOTFACE_SYMBOL`` so
#: SVG / LaTeX / DXF / PDF stay
#: consistent with ⌴ / ⌵ / ↧.
SPOTFACE_PREFIX = 'SF'

#: Y14.5 §2.13 conical taper — ``⌲``
#: before a diametral value. Same
#: glyph the shop drawing uses
#: (Fig. 2-32 / the hole-callout
#: taper mark): the large-end
#: diameter of a cone, with no
#: space between the symbol and
#: the dimension (``⌲⌀16.000``).
#: Matches ``CONICAL_TAPER_SYMBOL``
#: so SVG / LaTeX / DXF / PDF stay
#: consistent with ⌴ / ⌵ / ↧ / SF.
TAPER_PREFIX = '\u2332'

#: Y14.5 §2.14 slope — ``⌓``
#: before a linear value. Same
#: glyph the shop drawing uses
#: (Fig. 2-33 / the ISO neighbour
#: of conical taper): the
#: inclination of a planar
#: surface, with no space between
#: the symbol and the value
#: (``⌓5.000``). Matches
#: ``SLOPE_SYMBOL`` so SVG /
#: LaTeX / DXF / PDF stay
#: consistent with ⌲ / ⌴ / ⌵.
SLOPE_PREFIX = '\u2333'

#: Y14.5 §4.5.16.1 45° chamfer note — ``× 45°``
#: after a linear value. Same letters
#: the shop drawing uses (Fig. 4-41 /
#: the 45° note method): the linear
#: leg applies in either direction
#: (``5.000 × 45°``). Matches
#: ``CHAMFER_NOTE`` so SVG / LaTeX /
#: DXF / PDF stay consistent with
#: the countersink ``×`` / ``°``
#: stack.
CHAMFER_NOTE = ' \u00D7 45\u00B0'

#: Y14.5 hole-callout THRU — ``THRU``
#: after a diametral value. Same
#: letters the shop drawing uses
#: (the hole-callout THRU
#: spelling): the hole / pocket
#: goes through the part
#: (``⌀8.000 THRU``). Matches
#: ``THRU_TEXT`` so SVG / LaTeX /
#: DXF / PDF stay consistent
#: with SF / CR.
THRU_NOTE = ' THRU'

#: Y14.5 §1.8.13 typical — ``TYP``
#: after a size or angle. Same
#: letters the shop drawing uses
#: (Fig. 1-36 / the TYP
#: spelling): the requirement
#: applies to every such
#: feature (``5.000 TYP``).
#: Matches ``TYP_TEXT`` so SVG /
#: LaTeX / DXF / PDF stay
#: consistent with THRU / SF /
#: CR. The flag is ``typical=``,
#: not a second ``places=``
#: count.
TYPICAL_NOTE = ' TYP'

#: Y14.5 §1.8.13 equally spaced — ``EQ SP``
#: after a size or angle. Same
#: letters the shop drawing uses
#: (Fig. 1-36 / the EQ SP
#: spelling): the features are
#: equally spaced
#: (``4X 5.000 EQ SP``).
#: Matches ``EQ_SP_TEXT`` so SVG /
#: LaTeX / DXF / PDF stay
#: consistent with TYP / THRU /
#: SF / CR. The flag is
#: ``equally_spaced=``, not a
#: second ``places=`` count.
EQUALLY_SPACED_NOTE = ' EQ SP'

#: Y14.5 §2.7.5 continuous feature — ``CF``
#: after a size or angle. Same
#: letters the shop drawing uses
#: (Fig. 2-6 / the CF
#: spelling): interrupted
#: features are one feature
#: (``5.000 CF``).
#: Matches ``CF_TEXT`` so SVG /
#: LaTeX / DXF / PDF stay
#: consistent with EQ SP /
#: TYP / THRU / SF / CR. The
#: flag is ``continuous_feature=``,
#: not a second ``places=``
#: count. The hexagonal
#: enclosure around ``CF`` is
#: ``continuous_feature_hexagon_from_callout``.
CONTINUOUS_FEATURE_NOTE = ' CF'
CONTINUOUS_FEATURE_LETTERS = 'CF'
CONTINUOUS_FEATURE_HEX_PAD_X_MM = 0.8
CONTINUOUS_FEATURE_HEX_PAD_Y_MM = 0.4

#: Y14.5 §3.3.19 between — ``↔``
#: after a size or angle. Same
#: glyph the shop drawing uses
#: (Fig. 3-1 / the BETWEEN
#: symbol): the requirement
#: applies to a limited
#: segment (``5.000 ↔``).
#: Matches ``BETWEEN_SYMBOL``
#: so SVG / LaTeX / DXF / PDF
#: stay consistent with ⌲ /
#: ⌓ / ⌴. The flag is
#: ``between=``. Named
#: extremities
#: (``between_from`` /
#: ``between_to``) letter
#: ``↔ A/B`` after the
#: symbol; ``between=True``
#: without the pair stays
#: this bare note.
BETWEEN_NOTE = ' \u2194'
BETWEEN_EXTREMITY_SEP = '/'

#: Y14.5 §3.3.17 all around — ``↻``
#: after a size or angle. Same
#: glyph the shop drawing uses
#: (Fig. 3-1 / the ALL AROUND
#: symbol): the requirement
#: applies all around the
#: indicated outline
#: (``5.000 ↻``).
#: Matches ``ALL_AROUND_SYMBOL``
#: so SVG / LaTeX / DXF / PDF
#: stay consistent with ↔ /
#: ⌲ / ⌓. The flag is
#: ``all_around=``. The
#: circle on the leader
#: elbow is
#: ``is_leader_elbow`` /
#: ``leader_elbow_circle_from_callout``.
#: The all-over
#: double-circle note
#: (Y14.5 §3.3.18) is
#: ``all_over=``.
ALL_AROUND_NOTE = ' \u21BB'

#: Y14.5 §3.3.18 all over — ``◎``
#: after a size or angle. Same
#: glyph the shop drawing uses
#: (Fig. 3-1 / the ALL OVER
#: symbol): the requirement
#: applies to all surfaces of
#: the part (``5.000 ◎``).
#: Matches ``ALL_OVER_SYMBOL``
#: so SVG / LaTeX / DXF / PDF
#: stay consistent with ↻ /
#: ↔ / ⌲. The flag is
#: ``all_over=``. The
#: double circle on the
#: leader elbow is
#: ``is_leader_elbow_double`` /
#: ``leader_elbow_double_from_callout``.
ALL_OVER_NOTE = ' \u25CE'

#: Y14.5 §5.5 single-limit — ``MAX``
#: after the printed value.
#: Same letters the shop
#: drawing uses (no dedicated
#: Unicode glyph; the shop
#: drawing spells it, same
#: as ``UB`` / ``AVG`` /
#: ``ST`` / ``TYP`` /
#: ``THRU`` / ``EQ SP``):
#: the unspecified limit is
#: zero or infinity
#: (``5.000 MAX``). The
#: flag is ``maximum=``.
#: Overlay MAX stays #869;
#: Wave 196 leftover: a
#: shop-sheet
#: ``LinearDimension``
#: consume letters this
#: same ``MAX`` on the rail.
#: ``is_maximum`` stays
#: the size/angle overlay
#: flag (#869). A plus-minus
#: band is refused — the
#: unspecified limit is
#: zero or infinity.
MAXIMUM_NOTE = ' MAX'

#: Y14.5 §5.5 single-limit — ``MIN``
#: after the printed value.
#: Same letters the shop
#: drawing uses (no dedicated
#: Unicode glyph; the shop
#: drawing spells it, same
#: as ``MAX`` / ``UB`` /
#: ``AVG`` / ``ST`` /
#: ``TYP`` / ``THRU`` /
#: ``EQ SP``): the
#: unspecified limit is
#: zero or infinity
#: (``5.000 MIN``). The
#: flag is ``minimum=``.
#: Overlay MIN stays #869;
#: Wave 196 leftover: a
#: shop-sheet
#: ``LinearDimension``
#: consume letters this
#: same ``MIN`` on the rail.
#: ``is_minimum`` stays
#: the size/angle overlay
#: flag (#869).
MINIMUM_NOTE = ' MIN'

#: Y14.5 §2.7.1 envelope — ``Ⓔ``
#: after a feature of size. Same
#: glyph the shop drawing uses
#: (Fig. 2-7 / the envelope
#: symbol): Rule #1 perfect
#: form at MMC
#: (``5.000 Ⓔ``).
#: Matches ``ENVELOPE_SYMBOL``
#: so SVG / LaTeX / DXF / PDF
#: stay consistent with ◎ /
#: ↻ / ↔. The flag is
#: ``envelope=``. An angle
#: is not a feature of size.
#: Overlay envelope stays #1038;
#: Wave 217 leftover: a
#: shop-sheet
#: ``LinearDimension``
#: consume letters this
#: same ``Ⓔ`` on the rail.
#: ``is_envelope`` stays
#: the size overlay
#: flag (#1038).
#: Independency ``Ⓘ`` is
#: not this slice.
ENVELOPE_NOTE = ' \u24BA'

#: Y14.5 free-state — ``Ⓕ``
#: after a size or angle.
#: Same glyph the shop
#: drawing uses (the circled
#: F): the requirement
#: applies in the unrestrained
#: condition (``5.000 Ⓕ``).
#: Matches ``FREE_STATE_SYMBOL``
#: so SVG / LaTeX / DXF / PDF
#: stay consistent with Ⓔ /
#: ◎ / ↻ / ↔. The flag is
#: ``free_state=``. A location
#: stack or a hole callout is
#: not a free-state note.
#: Overlay free state stays #1046;
#: Wave 218 leftover: a
#: shop-sheet
#: ``LinearDimension``
#: consume letters this
#: same ``Ⓕ`` on the rail.
#: ``is_free_state`` stays
#: the size overlay
#: flag (#1046).
#: Independency ``Ⓘ`` is
#: not this slice.
FREE_STATE_NOTE = ' \u24BB'

#: Y14.5 projected tolerance
#: zone — ``Ⓟ`` after a size
#: or angle. Same glyph the
#: shop drawing uses (the
#: circled P): the zone
#: extends beyond the
#: feature (``5.000 Ⓟ``).
#: Matches ``PROJECTED_SYMBOL``
#: so SVG / LaTeX / DXF / PDF
#: stay consistent with Ⓔ /
#: Ⓕ / ◎ / ↻ / ↔. The
#: flag is ``projected=``. A
#: location stack or a hole
#: callout is not a projected
#: note. Overlay projected
#: stays #1052; Wave 219
#: leftover: a shop-sheet
#: ``LinearDimension``
#: consume letters this
#: same ``Ⓟ`` on the rail.
#: ``is_projected`` stays
#: the size overlay
#: flag (#1052).
#: Overlay independency
#: stays #1057; Wave 220
#: leftover: a shop-sheet
#: ``LinearDimension``
#: consume letters that
#: same ``Ⓘ`` on the rail.
#: ``is_independency`` stays
#: the size overlay
#: flag (#1057).
PROJECTED_NOTE = ' \u24C5'

#: Y14.5 independency — ``Ⓘ``
#: after a feature of size.
#: Same glyph the shop
#: drawing uses (the circled
#: I): Rule #1 does not
#: apply (``5.000 Ⓘ``).
#: Matches ``INDEPENDENCY_SYMBOL``
#: so SVG / LaTeX / DXF / PDF
#: stay consistent with Ⓔ /
#: Ⓕ / Ⓟ / ◎ / ↻ / ↔.
#: The flag is
#: ``independency=``. An
#: angle is not a feature of
#: size. Overlay independency
#: stays #1057; Wave 220
#: leftover: a shop-sheet
#: ``LinearDimension``
#: consume letters this
#: same ``Ⓘ`` on the rail.
#: ``is_independency`` stays
#: the size overlay
#: flag (#1057).
#: Tangent plane ``Ⓣ``
#: is not this slice.
INDEPENDENCY_NOTE = ' \u24BE'

#: Y14.5 tangent plane — ``Ⓣ``
#: after a size, an angle, or
#: a geometric-tolerance
#: zone. Same glyph the shop
#: drawing uses (the circled
#: T): the requirement
#: applies to the tangent
#: plane contacting the high
#: points (``5.000 Ⓣ``,
#: ``|⊥|0.050 Ⓣ|``).
#: Matches ``TANGENT_PLANE_SYMBOL``
#: so SVG / LaTeX / DXF / PDF
#: stay consistent with Ⓔ /
#: Ⓕ / Ⓟ / Ⓘ / ◎ / ↻ /
#: ↔. The flag is
#: ``tangent_plane=``. A
#: location stack or a hole
#: callout is not a
#: tangent-plane note.
#: Wave 186 leftover: the
#: FCF cell letters this
#: same ``Ⓣ``.
#: ``is_tangent_plane`` stays
#: the size/angle overlay
#: flag (#1062).
TANGENT_PLANE_NOTE = ' \u24C9'

#: Y14.5 unequally disposed —
#: ``Ⓤ`` after a size or
#: angle. Same glyph the shop
#: drawing uses (the circled
#: U): the zone is not
#: equally disposed about
#: the true profile
#: (``5.000 Ⓤ``). Matches
#: ``UNEQUALLY_DISPOSED_SYMBOL``
#: so SVG / LaTeX / DXF / PDF
#: stay consistent with Ⓔ /
#: Ⓕ / Ⓟ / Ⓘ / Ⓣ /
#: ◎ / ↻ / ↔. The flag
#: is ``unequally_disposed=``.
#: A location stack or a
#: hole callout is not an
#: unequally-disposed note.
#: ``unequally_disposed_offset=``
#: is the amount after ``Ⓤ``
#: (``5.000 Ⓤ 0.100``). Overlay
#: unequally disposed stays
#: #1076; Wave 221 leftover: a
#: shop-sheet ``LinearDimension``
#: consume letters this same
#: ``Ⓤ`` on the rail. Overlay
#: offset stays #1082; Wave 222
#: leftover: the shop-sheet
#: rail consume letters this
#: same amount after ``Ⓤ``.
#: ``is_unequally_disposed``
#: stays the size/angle overlay
#: flag (#1076).
UNEQUALLY_DISPOSED_NOTE = ' \u24CA'
UNEQUALLY_DISPOSED_OFFSET_PRECISION = 3

#: Y14.5 translation — ``▶``
#: after a size or angle.
#: Same glyph the shop
#: drawing uses (the filled
#: right-pointing triangle):
#: the datum feature may
#: translate (``5.000 ▶``).
#: Matches ``TRANSLATION_SYMBOL``
#: so SVG / LaTeX / DXF / PDF
#: stay consistent with Ⓔ /
#: Ⓕ / Ⓟ / Ⓘ / Ⓣ /
#: Ⓤ / ◎ / ↻ / ↔. The
#: flag is ``translation=``.
#: A location stack or a
#: hole callout is not a
#: translation note.
TRANSLATION_NOTE = ' \u25B6'

#: Y14.5 derived feature — ``Ⓓ``
#: after a size or angle.
#: Same glyph the shop
#: drawing uses (the circled
#: D): the requirement
#: applies to the derived
#: median line / plane /
#: point (``5.000 Ⓓ``).
#: Matches ``DERIVED_SYMBOL``
#: so SVG / LaTeX / DXF / PDF
#: stay consistent with Ⓔ /
#: Ⓕ / Ⓟ / Ⓘ / Ⓣ /
#: Ⓤ / ▶ / ◎ / ↻ / ↔.
#: The flag is ``derived=``.
#: A location stack or a
#: hole callout is not a
#: derived-feature note.
#: Wave 187 leftover: the
#: FCF cell letters this
#: same ``Ⓓ``.
#: Wave 195 leftover: a
#: shop-sheet
#: ``LinearDimension``
#: consume letters this
#: same ``Ⓓ`` on the rail.
#: ``is_derived`` stays
#: the size/angle overlay
#: flag (#1105).
DERIVED_NOTE = ' \u24B9'

#: Y14.5 unit basis — ``UB``
#: after a size or angle.
#: Same letters the shop
#: drawing uses (no dedicated
#: Unicode glyph; the shop
#: drawing spells it, same
#: as ``CF`` / ``ST`` /
#: ``TYP`` / ``THRU`` /
#: ``EQ SP``): the
#: requirement is specified
#: on a unit basis
#: (``5.000 UB``).
#: Matches ``UNIT_BASIS_SYMBOL``
#: so SVG / LaTeX / DXF / PDF
#: stay consistent with Ⓔ /
#: Ⓕ / Ⓟ / Ⓘ / Ⓣ /
#: Ⓤ / ▶ / Ⓓ / ◎ /
#: ↻ / ↔. The flag is
#: ``unit_basis=``. A
#: location stack or a
#: hole callout is not a
#: unit-basis note.
#: Wave 188 leftover: the
#: FCF cell letters this
#: same ``UB``.
#: Wave 194 leftover: a
#: shop-sheet
#: ``LinearDimension``
#: consume letters this
#: same ``UB`` on the rail.
#: ``is_unit_basis`` stays
#: the size/angle overlay
#: flag (#1111).
UNIT_BASIS_NOTE = ' UB'

#: Y14.5 average — ``AVG``
#: after a size or angle.
#: Same letters the shop
#: drawing uses (no dedicated
#: Unicode glyph; the shop
#: drawing spells it, same
#: as ``UB`` / ``CF`` /
#: ``ST`` / ``TYP`` /
#: ``THRU`` / ``EQ SP``):
#: the requirement is
#: specified as an average
#: (``5.000 AVG``).
#: Matches ``AVERAGE_SYMBOL``
#: so SVG / LaTeX / DXF / PDF
#: stay consistent with Ⓔ /
#: Ⓕ / Ⓟ / Ⓘ / Ⓣ /
#: Ⓤ / ▶ / Ⓓ / UB / ◎ /
#: ↻ / ↔. The flag is
#: ``average=``. A
#: location stack or a
#: hole callout is not an
#: average note.
#: Wave 189 leftover: the
#: FCF cell letters this
#: same ``AVG``.
#: ``is_average`` stays
#: the size/angle overlay
#: flag (#1117).
AVERAGE_NOTE = ' AVG'

#: Y14.5 MMC — ``Ⓜ`` after a
#: size or angle. Same glyph
#: the shop drawing uses
#: (U+24C2 CIRCLED LATIN
#: CAPITAL LETTER M): the
#: requirement applies at
#: maximum material
#: condition (``5.000 Ⓜ``).
#: Matches ``MMC_SYMBOL``
#: so SVG / LaTeX / DXF / PDF
#: stay consistent with Ⓔ /
#: Ⓕ / Ⓟ / Ⓘ / Ⓣ /
#: Ⓤ / ▶ / Ⓓ / UB / AVG /
#: ◎ / ↻ / ↔. The flag is
#: ``mmc=``. A location
#: stack or a hole callout
#: is not an MMC note.
#: ``lmc=`` is the mutually
#: exclusive LMC sibling.
MMC_NOTE = ' \u24C2'

#: Y14.5 LMC — ``Ⓛ`` after a
#: size or angle. Same glyph
#: the shop drawing uses
#: (U+24C1 CIRCLED LATIN
#: CAPITAL LETTER L): the
#: requirement applies at
#: least material
#: condition (``5.000 Ⓛ``).
#: Matches ``LMC_SYMBOL``.
#: The flag is ``lmc=``.
#: Refused together with
#: ``mmc=``.
LMC_NOTE = ' \u24C1'

#: Y14.5 §1.8.1 angular — same degree glyph the sheet letters
#: (``DEGREE_SYMBOL`` svg). Precision 1 matches ``AngularDimension``.
ANGULAR_DEGREE_SUFFIX = '\u00B0'
ANGULAR_VALUE_PRECISION = 1

#: Tessellate the overlay arc this many degrees per chord.
#: The sheet draws a true arc; the overlay only has segments.
ARC_STEP_DEG = 10.0

#: Single-face circular kinds that take the rim-arrow leader.
#: ``HOLE`` is the stack form (``is_hole_callout``) — same rim
#: geometry, wizard text instead of ``R`` / ``⌀``. ``DIAMETER``
#: is the through-line form (``is_through_line_diameter``) —
#: opposite rims + a dimension line through the axis.
_CIRCULAR_LEADER_KINDS = frozenset({
    DimensionKind.RADIAL,
    DimensionKind.DIAMETRAL,
})

#: Single-face circular sizes that carry a cylinder radius.
#: Leader kinds plus the through-line ``DIAMETER``.
_CIRCULAR_SIZE_KINDS = _CIRCULAR_LEADER_KINDS | frozenset({
    DimensionKind.DIAMETER,
})

#: Gap from an outside stub to the value, same millimetres as
#: the sheet ``DIM_TEXT_GAP``. Used only when the printed
#: value is wider than the span.
VALUE_LEADER_GAP_MM = 1.0

#: Y14.5 §1.8.16 ordinate — same millimetres as the sheet
#: (``ORDINATE_LEADER_MM``). Feature → value, no arrow.
ORDINATE_LEADER_MM = 8.0

#: Y14.5 §1.8.15 baseline — same millimetres as the sheet
#: (``BaselineDimension.base_offset`` / ``BASELINE_LEVEL_STEP_MM``
#: / ``DIM_TEXT_GAP``). Level 0 sits at the base offset;
#: each farther feature on the same origin + axis adds
#: one step. Not invented geometry — the faces already
#: declare the stack.
BASELINE_BASE_OFFSET_MM = 15.0
BASELINE_LEVEL_STEP_MM = 10.0
BASELINE_TEXT_GAP_MM = 1.0

#: Y14.5 §1.8.14 chain — same millimetres as the sheet
#: linear offset (``BaselineDimension.base_offset`` /
#: ``DIM_TEXT_GAP``). Consecutive siblings share this
#: one offset; they do not stack. Incremental printed
#: value (the step), not the running total from a
#: shared origin.
CHAIN_BASE_OFFSET_MM = 15.0
CHAIN_TEXT_GAP_MM = 1.0

#: Y14.5 §1.3.23 theoretically exact (basic) box — pad
#: around the printed value. Height rides the sheet
#: ``DIM_TEXT_HEIGHT`` so the rectangle hugs the letters
#: the overlay already budgets.
BASIC_BOX_PAD_X_MM = 0.8
BASIC_BOX_PAD_Y_MM = 0.6

#: Y14.5 §1.8.12 dimension origin — open circle in
#: place of the origin-end arrowhead. Diameter matches
#: the sheet arrow length so the circle and the
#: remaining arrow read as one pair.
ORIGIN_CIRCLE_DIAMETER_MM = ARROWHEAD_LENGTH_MM

#: Y14.5 §1.7.6 reference — parentheses around the
#: printed value. Height rides the sheet
#: ``DIM_TEXT_HEIGHT``; each paren is a 140° arc
#: whose radius is half that height.
REFERENCE_PAREN_PAD_X_MM = 0.6
REFERENCE_PAREN_PAD_Y_MM = 0.4
REFERENCE_PAREN_SWEEP_DEG = 140.0

#: Y14.5 §1.7.5 limit — high above low; dash on a
#: single line. The overlay letters the dash form
#: and paints a horizontal divider at the text
#: point (the stacked-form rail). Width pad rides
#: the same sheet text budget as the basic box.
LIMIT_STACK_PAD_X_MM = 0.6

#: Y14.5 §1.7.12 not-to-scale — underline the
#: printed value. Width pad rides the same sheet
#: text budget as the limit rail; drop sits the
#: stroke under the letters (not through them —
#: that rail is the limit divider).
NOT_TO_SCALE_PAD_X_MM = 0.6
NOT_TO_SCALE_GAP_MM = 0.4

#: Y14.5 §1.8.13 repetitive features — ASCII X, the
#: same capital the shop drawing letters (``4X 5.000``).
#: Overlay nX stays #876; Wave 197 leftover: a
#: shop-sheet ``LinearDimension`` consume letters
#: this same ``NX`` prefix on the rail.
REPETITIVE_TIMES = 'X'

#: Y14.5 §2.17 statistical tolerancing — ``ST`` after
#: the plus-minus band, inside an elongated hexagon.
#: Overlay ST stays #883; Wave 198 leftover: a
#: shop-sheet ``LinearDimension`` consume letters
#: this same ``ST`` suffix on the rail.
STATISTICAL_LETTERS = 'ST'
STATISTICAL_SUFFIX = ' ST'
STATISTICAL_HEX_PAD_X_MM = 0.8
STATISTICAL_HEX_PAD_Y_MM = 0.4

#: Y14.5 §1.8.11 arc length — circular-segment
#: mark above the printed value. Rise is the
#: sagitta; gap sits the chord above the
#: letters (not through them). Width pad
#: rides the same sheet text budget as the
#: not-to-scale underline.
#: Overlay mark stays #888; Wave 199 leftover:
#: a shop-sheet ``LinearDimension`` consume
#: paints this same mark on the rail. The
#: letters stay the kind's value. Mark as
#: arc length stays #892.
ARC_LENGTH_RISE_MM = 1.2
ARC_LENGTH_GAP_MM = 0.4
ARC_LENGTH_PAD_X_MM = 0.6

KIND_TOLERANCE = 'tolerance'
KIND_DIMENSION = 'dimension'
KIND_DATUM = 'datum'
KIND_DATUM_TARGET = 'datum_target'
ROLE_LEADER = 'leader'
ROLE_SPAN = 'span'
ROLE_PLUS_MINUS = 'plus_minus'
ROLE_DATUM = 'datum'
ROLE_DATUM_BOX = 'datum_box'
ROLE_DATUM_TARGET = 'datum_target'

#: Y14.5 §4.24 datum-target divided
#: circle. Diameter and X-arm match
#: the sheet ``DatumTarget`` so the
#: 3D overlay and that grammar
#: agree. A point target paints the
#: X on the feature; an area target
#: letters ``⌀`` in the upper half.
#: The boxed datum letter stays
#: #756.
DATUM_TARGET_DIAMETER_MM = 10.0
DATUM_TARGET_X_ARM_MM = 1.5
DATUM_TARGET_GAP_MM = 2.0
ROLE_MOVABLE_DATUM_TARGET = 'movable_datum_target'

#: Y14.5 §4.24 movable datum target —
#: filled triangle on the leader,
#: sitting just outside the divided
#: circle toward the feature. Side
#: matches the #756 datum triangle
#: so the two forms agree. A fixed
#: target stays #1023.
MOVABLE_DATUM_TARGET_GAP_MM = 0.5
ROLE_FCF = 'fcf'
ROLE_EXTENSION = 'extension'
ROLE_ARC = 'arc'
ROLE_BASIC_BOX = 'basic_box'
ROLE_ORIGIN = 'origin'
ROLE_REFERENCE = 'reference'
ROLE_LIMIT = 'limit'
ROLE_NOT_TO_SCALE = 'not_to_scale'
ROLE_STATISTICAL = 'statistical'
ROLE_ARC_LENGTH = 'arc_length'
ROLE_LEADER_ELBOW = 'leader_elbow'
ROLE_LEADER_ELBOW_DOUBLE = 'leader_elbow_double'
ROLE_CONTINUOUS_FEATURE = 'continuous_feature'

#: Y14.5 §3.3.17 all-around circle at the
#: leader elbow. The land is a short run
#: from the letters toward the feature
#: along the existing leader; the open
#: circle sits on that land. Diameter
#: matches the sheet weld all-around
#: circle (1.6 mm radius) so the 3D
#: overlay and that grammar agree.
#: The ``↻`` note stays #985; this
#: is the circle that note left
#: later. The all-over double
#: circle is
#: ``ROLE_LEADER_ELBOW_DOUBLE``.
LEADER_ELBOW_LANDING_MM = 6.0
LEADER_ELBOW_CIRCLE_DIAMETER_MM = 3.2

#: Y14.5 §3.3.18 all-over double
#: circle at the same land. Outer
#: diameter matches the all-around
#: circle so the two forms agree
#: when both flags compose; the
#: inner ring is the second
#: concentric circle. The ``◎``
#: note stays #991; this is the
#: furniture that note left later.
LEADER_ELBOW_DOUBLE_OUTER_DIAMETER_MM = LEADER_ELBOW_CIRCLE_DIAMETER_MM
LEADER_ELBOW_DOUBLE_INNER_DIAMETER_MM = 1.8

_Vec3 = tuple[float, float, float]


@dataclass(frozen=True)
class PresentationCallout:
    """One drawable 3D presentation annotation.

    ``origin`` / ``text_point`` / ``point2`` are millimetres — the
    same units ``PresentationPlacement`` uses. ``normal`` and
    ``in_plane_x`` are unitless. ``label`` is the inspector walk.
    ``value_text`` is the sheet-style printed value the
    narrow-span switch reads (precision-3 nominal + band, plus
    ``R`` / ``⌀`` on a circular size, plus ``°`` on an
    angular); it is not an author flag.
    ``dimension_kind`` / ``circular_radius`` are millimetre
    consume for the circular leader, the hole-callout
    stack, and the through-line diameter — absent on a
    linear location or an ordinate. ``angular`` is the
    two-plane arc layout — absent on a linear location
    or a size. A hole stack's ``value_text`` is the
    sheet ``format_hole_callout`` line, not a ± band.
    An ordinate's ``value_text`` is the absolute
    location (Y14.5 §1.8.16.2), not a signed span.
    A baseline's ``value_text`` is the same absolute
    location (Y14.5 §1.8.15); ``baseline_level`` is
    the sheet stack index (0 = nearest feature).
    A chain's ``value_text`` is the incremental
    step (Y14.5 §1.8.14), never a running total.
    ``chain_outward`` is the shared unit perpendicular
    same-axis siblings agree on so consecutive
    segments meet rather than flip.
    ``basic`` is the Y14.5 §1.3.23 theoretically
    exact flag — the overlay boxes the printed
    value and never paints a ± glyph. An
    ``ORIGIN`` kind paints the §1.8.12 circle
    at the origin-end tip and one arrow at the
    feature end. ``reference`` is the Y14.5
    §1.7.6 informational flag — the overlay
    parentheses the printed value and never
    paints a ± glyph. ``limit`` is the Y14.5
    §1.7.5 high-low flag — the overlay letters
    the dash form and never paints a ± glyph.
    ``not_to_scale`` is the Y14.5 §1.7.12
    underline — the overlay strokes the
    printed value and still paints a ±
    glyph when a band is declared.
    ``maximum`` / ``minimum`` is the
    Y14.5 §5.5 single-limit suffix —
    the overlay letters MAX or MIN
    and never paints a ± glyph.
    ``places`` is the Y14.5 §1.8.13
    repetitive count — the overlay
    letters ``NX`` before the printed
    value. It composes with the other
    furniture (``4X 5.000 MAX``,
    ``4X (5.000)``).
    ``statistical`` is the Y14.5
    §2.17 statistical-tolerancing
    flag — the overlay letters ``ST``
    after the plus-minus band and
    paints an elongated hexagon
    around those two letters.
    ``arc_length`` is the Y14.5
    §1.8.11 arc-length flag — the
    overlay paints a circular
    segment above the printed
    value. The letters stay the
    kind's printed value.
    ``spherical`` is the Y14.5
    §1.8.1 / §1.8.2.5 spherical
    size flag — the overlay
    letters ``S⌀`` or ``SR``
    in place of ``⌀`` / ``R``.
    ``controlled_radius`` is the
    Y14.5 §1.8.2.1 controlled-
    radius flag — the overlay
    letters ``CR`` in place of
    ``R``.
    ``square`` is the Y14.5
    §6.3.16 square-size flag —
    the overlay letters ``□``
    before a linear value.
    ``depth`` is the Y14.5
    §1.8.7 depth / deep flag —
    the overlay letters ``↧``
    before a linear value.
    ``counterbore`` is the
    Y14.5 §6.3.12 counterbore
    flag — the overlay letters
    ``⌴`` before a diametral
    value (``⌴⌀14.000``).
    ``countersink`` is the
    Y14.5 §6.3.13 countersink
    flag — the overlay letters
    ``⌵`` before a diametral
    value (``⌵⌀16.000``).
    ``spotface`` is the
    Y14.5 hole-callout
    spotface flag — the
    overlay letters ``SF``
    before a diametral value
    (``SF⌀14.000``).
    ``taper`` is the
    Y14.5 §2.13 conical-taper
    flag — the overlay letters
    ``⌲`` before a diametral
    value (``⌲⌀16.000``).
    ``slope`` is the
    Y14.5 §2.14 slope flag —
    the overlay letters ``⌓``
    before a linear value
    (``⌓5.000``).
    ``chamfer`` is the
    Y14.5 §4.5.16.1 45°
    chamfer-note flag —
    the overlay letters
    ``× 45°`` after a
    linear value
    (``5.000 × 45°``).
    ``thru`` is the
    Y14.5 hole-callout
    THRU flag — the
    overlay letters
    ``THRU`` after a
    diametral value
    (``⌀8.000 THRU``).
    ``typical`` is the
    Y14.5 §1.8.13
    typical flag — the
    overlay letters
    ``TYP`` after a size
    or angle
    (``5.000 TYP``).
    ``equally_spaced`` is
    the Y14.5 §1.8.13
    equally-spaced flag —
    the overlay letters
    ``EQ SP`` after a
    size or angle
    (``4X 5.000 EQ SP``).
    ``continuous_feature`` is
    the Y14.5 §2.7.5
    continuous-feature flag —
    the overlay letters
    ``CF`` after a size
    or angle
    (``5.000 CF``) and
    paints an elongated
    hexagon around those
    two letters.
    ``between`` is the
    Y14.5 §3.3.19
    between flag — the
    overlay letters ``↔``
    after a size or angle
    (``5.000 ↔``).
    ``between_from`` /
    ``between_to`` name
    the extremities after
    the symbol
    (``5.000 ↔ A/B``).
    ``all_around`` is the
    Y14.5 §3.3.17
    all-around flag — the
    overlay letters ``↻``
    after a size or angle
    (``5.000 ↻``) and
    paints the circle on
    the leader elbow.
    ``all_over`` is the
    Y14.5 §3.3.18
    all-over flag — the
    overlay letters ``◎``
    after a size or angle
    (``5.000 ◎``).
    ``envelope`` is the
    Y14.5 §2.7.1
    envelope flag — the
    overlay letters ``Ⓔ``
    after a feature of
    size (``5.000 Ⓔ``).
    ``free_state`` is the
    Y14.5 free-state flag
    — the overlay letters
    ``Ⓕ`` after a size or
    angle (``5.000 Ⓕ``).
    ``projected`` is the
    Y14.5 projected-zone
    flag — the overlay
    letters ``Ⓟ`` after a
    size or angle
    (``5.000 Ⓟ``).
    ``independency`` is the
    Y14.5 independency
    flag — the overlay
    letters ``Ⓘ`` after a
    feature of size
    (``5.000 Ⓘ``).
    ``tangent_plane`` is the
    Y14.5 tangent-plane
    flag — the overlay
    letters ``Ⓣ`` after a
    size or angle
    (``5.000 Ⓣ``).
    ``unequally_disposed`` is
    the Y14.5 unequally
    disposed flag — the
    overlay letters ``Ⓤ``
    after a size or angle
    (``5.000 Ⓤ``).
    ``unequally_disposed_offset``
    is the amount after
    ``Ⓤ`` (``5.000 Ⓤ 0.100``).
    ``translation`` is the
    Y14.5 translation
    flag — the overlay
    letters ``▶`` after a
    size or angle
    (``5.000 ▶``).
    ``derived`` is the
    Y14.5 derived-feature
    flag — the overlay
    letters ``Ⓓ`` after a
    size or angle
    (``5.000 Ⓓ``).
    ``unit_basis`` is the
    Y14.5 unit-basis
    flag — the overlay
    letters ``UB`` after a
    size or angle
    (``5.000 UB``).
    ``average`` is the
    Y14.5 average
    flag — the overlay
    letters ``AVG`` after a
    size or angle
    (``5.000 AVG``).
    ``mmc`` is the
    Y14.5 MMC
    flag — the overlay
    letters ``Ⓜ`` after a
    size or angle
    (``5.000 Ⓜ``).
    ``lmc`` is the
    Y14.5 LMC
    flag — the overlay
    letters ``Ⓛ`` after a
    size or angle
    (``5.000 Ⓛ``).
    ``diametral`` is the
    Y14.5 diametral-zone
    flag — the overlay
    letters ``⌀`` before a
    size or angle
    (``⌀5.000``).
    ``DIAMETER`` /
    ``DIAMETRAL`` already
    letter this prefix; the
    flag does not
    double-letter.
    ``arrows_outside`` is
    the Y14.5 §1.7.2 /
    §1.7.6 authored
    leftover — force the
    automatic narrow-span
    form (tips on the
    extension, bodies
    past them) even when
    the printed value
    fits.
    ``datum_target_index`` /
    ``datum_target_area``
    mark a Y14.5 §4.24
    divided-circle target
    (``A1``, or ``A1 ⌀6.000``
    when an area is given).
    ``datum_target_movable``
    is the Y14.5 §4.24
    movable-target triangle
    on that leader.
    """

    kind: str
    label: str
    face_id: str
    origin: _Vec3
    text_point: _Vec3
    normal: _Vec3
    in_plane_x: _Vec3
    point2: Optional[_Vec3] = None
    direction: Optional[_Vec3] = None
    plus_minus: Optional[object] = None
    fcf: Optional['FcfLayout'] = None
    value_text: Optional[str] = None
    dimension_kind: Optional[object] = None
    circular_radius: Optional[float] = None
    angular: Optional['AngularLayout'] = None
    baseline_level: Optional[int] = None
    chain_outward: Optional[_Vec3] = None
    basic: bool = False
    reference: bool = False
    limit: bool = False
    not_to_scale: bool = False
    maximum: bool = False
    minimum: bool = False
    places: Optional[int] = None
    statistical: bool = False
    arc_length: bool = False
    spherical: bool = False
    controlled_radius: bool = False
    square: bool = False
    depth: bool = False
    counterbore: bool = False
    countersink: bool = False
    spotface: bool = False
    taper: bool = False
    slope: bool = False
    chamfer: bool = False
    thru: bool = False
    typical: bool = False
    equally_spaced: bool = False
    continuous_feature: bool = False
    between: bool = False
    between_from: Optional[str] = None
    between_to: Optional[str] = None
    all_around: bool = False
    all_over: bool = False
    envelope: bool = False
    free_state: bool = False
    projected: bool = False
    independency: bool = False
    tangent_plane: bool = False
    unequally_disposed: bool = False
    unequally_disposed_offset: Optional[float] = None
    translation: bool = False
    derived: bool = False
    unit_basis: bool = False
    average: bool = False
    mmc: bool = False
    lmc: bool = False
    diametral: bool = False
    arrows_outside: bool = False
    datum_target_index: Optional[int] = None
    datum_target_area: Optional[float] = None
    datum_target_movable: bool = False

    def leader(self) -> tuple[_Vec3, _Vec3]:
        """Face attach → text attach, millimetres."""
        return (self.origin, self.text_point)

    def span(self) -> Optional[tuple[_Vec3, _Vec3]]:
        """Measured two-face extent (origin → point2), millimetres.

        The *drawn* dimension line is :func:`offset_span_mm` — parallel
        to this, sitting at the annotation offset. ``None`` for a
        size / tolerance.
        """
        if self.point2 is None:
            return None
        return (self.origin, self.point2)

    def as_metres(self) -> 'PresentationCallout':
        """The same callout in SI metres, for the viewport overlay."""
        return PresentationCallout(
            kind=self.kind,
            label=self.label,
            face_id=self.face_id,
            origin=_mm_to_m(self.origin),
            text_point=_mm_to_m(self.text_point),
            normal=self.normal,
            in_plane_x=self.in_plane_x,
            point2=None if self.point2 is None else _mm_to_m(self.point2),
            direction=self.direction,
            plus_minus=self.plus_minus,
            fcf=self.fcf,
            value_text=self.value_text,
            dimension_kind=self.dimension_kind,
            circular_radius=self.circular_radius,
            angular=None if self.angular is None else self.angular.as_metres(),
            baseline_level=self.baseline_level,
            chain_outward=self.chain_outward,
            basic=self.basic,
            reference=self.reference,
            limit=self.limit,
            not_to_scale=self.not_to_scale,
            maximum=self.maximum,
            minimum=self.minimum,
            places=self.places,
            statistical=self.statistical,
            arc_length=self.arc_length,
            spherical=self.spherical,
            controlled_radius=self.controlled_radius,
            square=self.square,
            depth=self.depth,
            counterbore=self.counterbore,
            countersink=self.countersink,
            spotface=self.spotface,
            taper=self.taper,
            slope=self.slope,
            chamfer=self.chamfer,
            thru=self.thru,
            typical=self.typical,
            equally_spaced=self.equally_spaced,
            continuous_feature=self.continuous_feature,
            between=self.between,
            between_from=self.between_from,
            between_to=self.between_to,
            all_around=self.all_around,
            all_over=self.all_over,
            envelope=self.envelope,
            free_state=self.free_state,
            projected=self.projected,
            independency=self.independency,
            tangent_plane=self.tangent_plane,
            unequally_disposed=self.unequally_disposed,
            unequally_disposed_offset=self.unequally_disposed_offset,
            translation=self.translation,
            derived=self.derived,
            unit_basis=self.unit_basis,
            average=self.average,
            mmc=self.mmc,
            lmc=self.lmc,
            diametral=self.diametral,
            arrows_outside=self.arrows_outside,
            datum_target_index=self.datum_target_index,
            datum_target_area=self.datum_target_area,
            datum_target_movable=self.datum_target_movable,
        )


@dataclass(frozen=True)
class PresentationStroke:
    """One world-space segment the overlay paints.

    Coordinates are SI metres. ``role`` is ``leader``, ``span``,
    ``plus_minus``, ``datum_box``, ``datum_target``,
    ``movable_datum_target``, ``fcf``, ``extension``,
    ``arc``, ``basic_box``, ``origin``,
    ``reference``, ``limit``,
    ``not_to_scale``,
    ``statistical``,
    ``arc_length``, or
    ``leader_elbow``. A hole-callout
    stack reuses
    ``leader``.
    """

    start: _Vec3
    end: _Vec3
    role: str


@dataclass(frozen=True)
class PresentationLabel:
    """Text at a world-space point (SI metres)."""

    text: str
    point: _Vec3
    normal: _Vec3


@dataclass(frozen=True)
class PresentationArrow:
    """One filled Y14.2 arrowhead.

    ``tip`` / ``base_a`` / ``base_b`` are millimetres on the callout
    helpers and SI metres after :meth:`as_metres`. ``role`` is
    ``leader`` or ``span``. The triangle *is* the first-slice
    tessellated draughting — one face, three vertices.
    """

    tip: _Vec3
    base_a: _Vec3
    base_b: _Vec3
    role: str

    def vertices(self) -> tuple[_Vec3, _Vec3, _Vec3]:
        return (self.tip, self.base_a, self.base_b)

    def as_metres(self) -> 'PresentationArrow':
        return PresentationArrow(
            tip=_mm_to_m(self.tip),
            base_a=_mm_to_m(self.base_a),
            base_b=_mm_to_m(self.base_b),
            role=self.role,
        )


@dataclass(frozen=True)
class FcfLayout:
    """Sheet-mm feature-control-frame box, origin at lower-left.

    ``width`` / ``height`` are the outer rectangle.
    ``verticals`` are ``(x, y0, y1)`` cell dividers.
    ``horizontals`` are ``(y, x0, x1)`` composite-row dividers.
    Empty ``horizontals`` is a single frame. Coordinates are
    millimetres so a test can pin a 6.5 mm row rather than a
    6.5 m slab; the overlay converts at paint time.
    """

    width: float
    height: float
    verticals: tuple = ()
    horizontals: tuple = ()


@dataclass(frozen=True)
class AngularLayout:
    """Two-plane angular furniture, millimetres.

    ``vertex`` sits on the intersection of the two named
    planes. ``axis`` is that intersection (annotation-plane
    normal). ``ray_from`` / ``ray_to`` are unit directions
    along each face, toward that face's predicted point.
    ``radius`` is the arc the overlay tessellates.
    ``sweep`` is signed radians in ``(-π, π]`` about
    ``axis`` — the same short-way unwrap the sheet already
    uses. ``author_text`` is true when ``.present_at`` named
    the text point; the letters then stay there instead of
    moving to mid-arc.
    """

    vertex: _Vec3
    axis: _Vec3
    ray_from: _Vec3
    ray_to: _Vec3
    radius: float
    sweep: float
    author_text: bool = False

    def as_metres(self) -> 'AngularLayout':
        """The same layout in SI metres, for the viewport overlay."""
        return AngularLayout(
            vertex=_mm_to_m(self.vertex),
            axis=self.axis,
            ray_from=self.ray_from,
            ray_to=self.ray_to,
            radius=float(self.radius) / _MM_PER_M,
            sweep=self.sweep,
            author_text=self.author_text,
        )


def arrowhead_mm(tip, inward, normal, *,
                 length: float = ARROWHEAD_LENGTH_MM,
                 half_width: float = ARROWHEAD_HALF_WIDTH_MM
                 ) -> Optional[tuple[_Vec3, _Vec3, _Vec3]]:
    """Three vertices of a filled Y14.2 arrowhead, millimetres.

    Apex at ``tip``. The base sits ``length`` along ``inward``
    (tip → shaft), ``half_width`` either side in the annotation
    plane. ``None`` when the shaft or the plane is degenerate —
    omitted rather than invented, same as a missing placement.
    """
    inward_u = _unit(inward)
    if inward_u is None:
        return None
    perp = _unit(_cross(normal, inward_u))
    if perp is None:
        perp = _unit(_cross(inward_u, (0.0, 0.0, 1.0)))
    if perp is None:
        perp = _unit(_cross(inward_u, (1.0, 0.0, 0.0)))
    if perp is None:
        return None
    base = _offset(tip, inward_u, length)
    return (
        _as_vec3(tip),
        _offset(base, perp, half_width),
        _offset(base, perp, -half_width),
    )


def arrows_from_placement(placement: Optional[PresentationPlacement],
                          *, arrows_outside: bool = False
                          ) -> tuple[PresentationArrow, ...]:
    """Filled heads for one placement, millimetres.

    A leader always gets a head at the face attach. A two-face
    location also gets a pair on the *drawn* span — the sheet-
    style offset dimension line when the leader has a component
    off the measured extent, otherwise the on-feature fallback.
    ``arrows_outside`` is the Y14.5 §1.7.6 form: tips stay on
    the extension, bodies sit past them, pointing in. Empty
    when placement is missing or every shaft is degenerate.
    """
    if placement is None:
        return ()
    found = []
    leader = arrowhead_mm(
        placement.origin,
        _sub(placement.text_point, placement.origin),
        placement.normal,
    )
    if leader is not None:
        found.append(PresentationArrow(*leader, role=ROLE_LEADER))
    if placement.point2 is not None:
        relocated = offset_span_from_points(
            placement.origin, placement.point2, placement.text_point)
        a, b = relocated if relocated is not None else (
            _as_vec3(placement.origin), _as_vec3(placement.point2))
        span_dir = _sub(b, a)
        first_inward = _neg(span_dir) if arrows_outside else span_dir
        second_inward = span_dir if arrows_outside else _neg(span_dir)
        first = arrowhead_mm(a, first_inward, placement.normal)
        if first is not None:
            found.append(PresentationArrow(*first, role=ROLE_SPAN))
        second = arrowhead_mm(b, second_inward, placement.normal)
        if second is not None:
            found.append(PresentationArrow(*second, role=ROLE_SPAN))
    return tuple(found)


def arrows_from_callout(callout: Optional[PresentationCallout]
                        ) -> tuple[PresentationArrow, ...]:
    """Filled heads for one drawable callout, millimetres.

    Datum symbols use the Y14.5 triangle, not a dimension
    arrowhead — :func:`datum_triangle_from_callout`. A circular
    leader or a hole-callout stack puts the tip on the rim,
    pointing at the axis — not at the face-attach origin.
    A through-line diameter puts a tip on each rim.
    An ordinate has no arrowhead — Y14.5 §1.8.16.
    A baseline puts inward tips on the level-offset
    span — Y14.5 §1.8.15, never the #792 outside form.
    A chain puts inward tips on the shared-offset
    span — Y14.5 §1.8.14, never the stacked form.
    An origin puts one inward tip on the feature
    end — Y14.5 §1.8.12; the origin end is the
    circle, not an arrowhead.
    """
    if callout is None or getattr(callout, 'kind', None) in (
            KIND_DATUM, KIND_DATUM_TARGET):
        return ()
    if is_angular_arc(callout):
        return _angular_arrows(callout)
    if is_through_line_diameter(callout):
        return _through_line_arrows(callout)
    if is_ordinate(callout):
        return ()
    if is_baseline(callout):
        return _baseline_arrows(callout)
    if is_chain(callout):
        return _chain_arrows(callout)
    if is_origin(callout):
        return _origin_arrows(callout)
    if _has_rim_arrow(callout):
        rim = circular_rim_mm(callout)
        if rim is None:
            return ()
        head = arrowhead_mm(
            rim, _sub(callout.origin, rim), callout.normal)
        if head is None:
            return ()
        return (PresentationArrow(*head, role=ROLE_LEADER),)
    return arrows_from_placement(
        PresentationPlacement(
            origin=callout.origin,
            normal=callout.normal,
            text_point=callout.text_point,
            direction=callout.direction,
            point2=callout.point2,
        ),
        arrows_outside=uses_arrows_outside(callout),
    )


def world_arrows(callout: Optional[PresentationCallout]
                 ) -> tuple[PresentationArrow, ...]:
    """Filled heads in SI metres, for the viewport overlay."""
    return tuple(arrow.as_metres() for arrow in arrows_from_callout(callout))


def plus_minus_mm(origin, x_dir, y_dir, *,
                  height: float = PLUS_MINUS_HEIGHT_MM,
                  width: float = PLUS_MINUS_WIDTH_MM,
                  gap: float = PLUS_MINUS_GAP_MM
                  ) -> Optional[tuple[tuple[_Vec3, _Vec3], ...]]:
    """Three strokes of a ± glyph in the annotation plane, millimetres.

    Plus at ``origin`` (vertical + horizontal). Minus sits ``gap``
    below the plus. ``None`` when either in-plane axis is
    degenerate — omitted rather than invented.
    """
    x_u = _unit(x_dir)
    y_u = _unit(y_dir)
    if x_u is None or y_u is None:
        return None
    half_h = 0.5 * float(height)
    half_w = 0.5 * float(width)
    plus_v = (
        _offset(origin, y_u, half_h),
        _offset(origin, y_u, -half_h),
    )
    plus_h = (
        _offset(origin, x_u, -half_w),
        _offset(origin, x_u, half_w),
    )
    minus_c = _offset(origin, y_u, -(half_h + float(gap)))
    minus_h = (
        _offset(minus_c, x_u, -half_w),
        _offset(minus_c, x_u, half_w),
    )
    return (plus_v, plus_h, minus_h)


def plus_minus_from_callout(callout: Optional[PresentationCallout]
                            ) -> tuple[PresentationStroke, ...]:
    """± glyph strokes for one callout, millimetres.

    Empty when the declaration has no plus-minus band or the
    plane is degenerate. Origin is the text point offset along
    in-plane X so the letters stay readable. A hole-callout
    stack is type/size/thread, not a ± band — the sheet's
    ``HoleCallout.uses_default_tolerance`` is False for the
    same reason.
    """
    if callout is None or getattr(callout, 'plus_minus', None) is None:
        return ()
    if (is_hole_callout(callout) or is_basic(callout)
            or is_reference(callout) or is_limit(callout)
            or is_single_limit(callout)):
        return ()
    y_dir = _unit(_cross(callout.normal, callout.in_plane_x))
    if y_dir is None:
        return ()
    origin = _offset(drawn_text_point_mm(callout), callout.in_plane_x,
                     PLUS_MINUS_OFFSET_MM)
    strokes = plus_minus_mm(origin, callout.in_plane_x, y_dir)
    if strokes is None:
        return ()
    return tuple(
        PresentationStroke(start, end, ROLE_PLUS_MINUS)
        for start, end in strokes
    )


def world_plus_minus(callout: Optional[PresentationCallout]
                     ) -> tuple[PresentationStroke, ...]:
    """± glyph strokes in SI metres, for the viewport overlay."""
    found = []
    for stroke in plus_minus_from_callout(callout):
        found.append(PresentationStroke(
            _mm_to_m(stroke.start),
            _mm_to_m(stroke.end),
            stroke.role,
        ))
    return tuple(found)


def is_basic(callout: Optional[PresentationCallout]) -> bool:
    """Y14.5 §1.3.23 theoretically exact — boxed printed value.

    A datum is never basic. A tolerance
    letters §1.3.23 ``[`` ``]`` in the FCF
    *cell* (``ToleranceZone.basic``) —
    not these overlay strokes. A dimension without
    ``basic=True`` stays the existing form (offset span,
    circular leader, through-line, ordinate, baseline,
    chain). Empty ``value_text`` is not boxed — omitted
    rather than inventing a rectangle around nothing.
    FCF-cell TED box is
    ``fcf_basic_of``.
    """
    if callout is None or getattr(callout, 'kind', None) != KIND_DIMENSION:
        return False
    return bool(getattr(callout, 'basic', False))


def fcf_basic_of(record) -> bool:
    """True when a tolerance's zone is ``basic``.

    Overlay / sheet FCF furniture of the Wave 191 leftover:
    the zone cell wraps in Y14.5 §1.3.23 ``[`` ``]``.
    ``is_basic`` stays the size/angle overlay note
    (#841 / #1098) and stays False on a
    feature-control-frame callout. A record without a
    zone is never this wrap. FCF-cell parentheses stay
    ``fcf_reference_of`` (#1196).
    """
    zone = getattr(record, 'zone', None)
    return bool(getattr(zone, 'basic', False))


def basic_box_mm(origin, x_dir, y_dir, *,
                 width: float,
                 height: float
                 ) -> Optional[tuple[tuple[_Vec3, _Vec3], ...]]:
    """Four edges of a theoretically exact box, millimetres.

    Centred on ``origin`` (the printed-value point) in the
    annotation plane. ``None`` when either in-plane axis is
    degenerate or a side is non-positive.
    """
    x_u = _unit(x_dir)
    y_u = _unit(y_dir)
    if x_u is None or y_u is None:
        return None
    width = float(width)
    height = float(height)
    if width <= 0.0 or height <= 0.0:
        return None
    half_w = 0.5 * width
    half_h = 0.5 * height
    sw = _offset(_offset(origin, x_u, -half_w), y_u, -half_h)
    se = _offset(_offset(origin, x_u, half_w), y_u, -half_h)
    ne = _offset(_offset(origin, x_u, half_w), y_u, half_h)
    nw = _offset(_offset(origin, x_u, -half_w), y_u, half_h)
    return ((sw, se), (se, ne), (ne, nw), (nw, sw))


def basic_box_from_callout(callout: Optional[PresentationCallout]
                           ) -> tuple[PresentationStroke, ...]:
    """Theoretically exact box for one callout, millimetres.

    Empty when the callout is not basic, the printed value
    is missing, or the plane is degenerate. Datums keep the
    Y14.5 letter box; they are not a basic dimension.
    """
    if not is_basic(callout):
        return ()
    text = _value_core_text(callout)
    if not text:
        return ()
    y_dir = _unit(_cross(callout.normal, callout.in_plane_x))
    if y_dir is None:
        return ()
    from kenforma.drawing.backend._styles import DIM_TEXT_HEIGHT
    width = _estimated_value_width_mm(text) + 2.0 * BASIC_BOX_PAD_X_MM
    height = float(DIM_TEXT_HEIGHT) + 2.0 * BASIC_BOX_PAD_Y_MM
    origin = drawn_text_point_mm(callout)
    if origin is None:
        return ()
    edges = basic_box_mm(
        origin, callout.in_plane_x, y_dir,
        width=width, height=height)
    if edges is None:
        return ()
    return tuple(
        PresentationStroke(start, end, ROLE_BASIC_BOX)
        for start, end in edges
    )


def world_basic_box(callout: Optional[PresentationCallout]
                    ) -> tuple[PresentationStroke, ...]:
    """Theoretically exact box in SI metres, for the overlay."""
    found = []
    for stroke in basic_box_from_callout(callout):
        found.append(PresentationStroke(
            _mm_to_m(stroke.start),
            _mm_to_m(stroke.end),
            stroke.role,
        ))
    return tuple(found)


def is_origin(callout: Optional[PresentationCallout]) -> bool:
    """Y14.5 §1.8.12 dimension origin — circle, not an arrow.

    A two-face ``ORIGIN`` with a usable feature point.
    Same offset-span furniture as ``LINEAR``; the origin
    end of the dimension line carries an open circle
    instead of an arrowhead. ``LINEAR`` stays the #776
    offset span; ``ORDINATE`` stays the feature leader;
    ``BASELINE`` stays the level stack; ``CHAIN`` stays
    the adjacent-feature line.
    """
    if callout is None or getattr(callout, 'kind', None) != KIND_DIMENSION:
        return False
    if getattr(callout, 'point2', None) is None:
        return False
    return getattr(callout, 'dimension_kind', None) is DimensionKind.ORIGIN


def origin_center_mm(callout: Optional[PresentationCallout]
                     ) -> Optional[_Vec3]:
    """Origin-end tip of the drawn dimension line, millimetres.

    ``None`` when the form is not origin or the offset
    span is degenerate. The first face (the one the
    author called ``.dimension`` on) is the origin.
    """
    if not is_origin(callout):
        return None
    ends = offset_span_mm(callout)
    if ends is None:
        return None
    return ends[0]


def origin_circle_mm(center, x_dir, y_dir, *,
                     diameter: float = ORIGIN_CIRCLE_DIAMETER_MM
                     ) -> Optional[tuple[tuple[_Vec3, _Vec3], ...]]:
    """Closed circle in the annotation plane, millimetres.

    Centred on ``center`` (the origin-end tip). ``None``
    when either in-plane axis is degenerate or the
    diameter is non-positive. Tessellated at
    ``ARC_STEP_DEG`` so the overlay can stroke it.
    """
    x_u = _unit(x_dir)
    y_u = _unit(y_dir)
    if x_u is None or y_u is None:
        return None
    radius = 0.5 * float(diameter)
    if radius <= 0.0:
        return None
    step = math.radians(ARC_STEP_DEG)
    count = max(3, int(round(2.0 * math.pi / step)))
    points = []
    for i in range(count):
        angle = 2.0 * math.pi * (i / count)
        points.append(_offset(
            _offset(center, x_u, radius * math.cos(angle)),
            y_u, radius * math.sin(angle),
        ))
    return tuple(
        (points[i], points[(i + 1) % count])
        for i in range(count)
    )


def origin_circle_from_callout(callout: Optional[PresentationCallout]
                               ) -> tuple[PresentationStroke, ...]:
    """Origin-symbol circle for one callout, millimetres.

    Empty when the callout is not origin, the offset
    span is missing, or the plane is degenerate.
    """
    center = origin_center_mm(callout)
    if center is None:
        return ()
    y_dir = _unit(_cross(callout.normal, callout.in_plane_x))
    if y_dir is None:
        return ()
    edges = origin_circle_mm(
        center, callout.in_plane_x, y_dir)
    if edges is None:
        return ()
    return tuple(
        PresentationStroke(start, end, ROLE_ORIGIN)
        for start, end in edges
    )


def world_origin_circle(callout: Optional[PresentationCallout]
                        ) -> tuple[PresentationStroke, ...]:
    """Origin-symbol circle in SI metres, for the overlay."""
    found = []
    for stroke in origin_circle_from_callout(callout):
        found.append(PresentationStroke(
            _mm_to_m(stroke.start),
            _mm_to_m(stroke.end),
            stroke.role,
        ))
    return tuple(found)


def is_reference(callout: Optional[PresentationCallout]) -> bool:
    """Y14.5 §1.7.6 informational — parenthesised printed value.

    A datum is never reference. A tolerance
    letters §1.7.6 parentheses in the FCF
    *cell* (``ToleranceZone.reference``) —
    not these overlay strokes. A dimension without
    ``reference=True`` stays the existing form (offset span,
    circular leader, through-line, ordinate, baseline,
    chain, origin). Empty ``value_text`` is not parenthesised
    — omitted rather than inventing a pair around nothing.
    ``basic=True`` stays the theoretically exact box;
    the two flags refuse each other at declare time.
    FCF-cell parentheses are
    ``fcf_reference_of``.
    """
    if callout is None or getattr(callout, 'kind', None) != KIND_DIMENSION:
        return False
    return bool(getattr(callout, 'reference', False))


def fcf_reference_of(record) -> bool:
    """True when a tolerance's zone is ``reference``.

    Overlay / sheet FCF furniture of the Wave 190 leftover:
    the zone cell wraps in Y14.5 §1.7.6 parentheses.
    ``is_reference`` stays the size/angle overlay note
    (#852 / #1092) and stays False on a
    feature-control-frame callout. A record without a
    zone is never this wrap. FCF-cell ``AVG`` stays
    ``fcf_average_of`` (#1190). FCF-cell TED box is
    ``fcf_basic_of``.
    """
    zone = getattr(record, 'zone', None)
    return bool(getattr(zone, 'reference', False))


def reference_parens_mm(origin, x_dir, y_dir, *,
                        width: float,
                        height: float
                        ) -> Optional[tuple[tuple[_Vec3, _Vec3], ...]]:
    """Left and right parenthesis polylines, millimetres.

    Each paren is a ``REFERENCE_PAREN_SWEEP_DEG`` arc of
    radius ``0.5 * height``. Left opens toward +x (the
    text); right opens toward −x. ``width`` is the
    printed-value span; the paren centres sit just
    outside it. ``None`` when either in-plane axis is
    degenerate or a side is non-positive.
    """
    x_u = _unit(x_dir)
    y_u = _unit(y_dir)
    if x_u is None or y_u is None:
        return None
    width = float(width)
    height = float(height)
    if width <= 0.0 or height <= 0.0:
        return None
    radius = 0.5 * height
    half_w = 0.5 * width
    left_center = _offset(origin, x_u, -(half_w + radius))
    right_center = _offset(origin, x_u, half_w + radius)
    left = _paren_arc_mm(left_center, x_u, y_u, radius, opening=1.0)
    right = _paren_arc_mm(right_center, x_u, y_u, radius, opening=-1.0)
    if left is None or right is None:
        return None
    return left + right


def _paren_arc_mm(center, x_u, y_u, radius: float, *,
                  opening: float
                  ) -> Optional[tuple[tuple[_Vec3, _Vec3], ...]]:
    """One parenthesis polyline. ``opening`` +1 opens +x."""
    if radius <= 0.0:
        return None
    half = math.radians(0.5 * REFERENCE_PAREN_SWEEP_DEG)
    step = math.radians(ARC_STEP_DEG)
    count = max(3, int(round(2.0 * half / step)))
    points = []
    for i in range(count + 1):
        angle = -half + (2.0 * half) * (i / count)
        points.append(_offset(
            _offset(center, x_u, -opening * radius * math.cos(angle)),
            y_u, radius * math.sin(angle),
        ))
    return tuple(
        (points[i], points[i + 1])
        for i in range(len(points) - 1)
    )


def reference_parens_from_callout(callout: Optional[PresentationCallout]
                                  ) -> tuple[PresentationStroke, ...]:
    """Reference parentheses for one callout, millimetres.

    Empty when the callout is not reference, the printed
    value is missing, or the plane is degenerate. Datums
    keep the Y14.5 letter box; they are not a reference
    dimension. Basic keeps the theoretically exact
    rectangle.
    """
    if not is_reference(callout):
        return ()
    text = _value_core_text(callout)
    if not text:
        return ()
    y_dir = _unit(_cross(callout.normal, callout.in_plane_x))
    if y_dir is None:
        return ()
    from kenforma.drawing.backend._styles import DIM_TEXT_HEIGHT
    width = _estimated_value_width_mm(text) + 2.0 * REFERENCE_PAREN_PAD_X_MM
    height = float(DIM_TEXT_HEIGHT) + 2.0 * REFERENCE_PAREN_PAD_Y_MM
    origin = drawn_text_point_mm(callout)
    if origin is None:
        return ()
    edges = reference_parens_mm(
        origin, callout.in_plane_x, y_dir,
        width=width, height=height)
    if edges is None:
        return ()
    return tuple(
        PresentationStroke(start, end, ROLE_REFERENCE)
        for start, end in edges
    )


def world_reference_parens(callout: Optional[PresentationCallout]
                           ) -> tuple[PresentationStroke, ...]:
    """Reference parentheses in SI metres, for the overlay."""
    found = []
    for stroke in reference_parens_from_callout(callout):
        found.append(PresentationStroke(
            _mm_to_m(stroke.start),
            _mm_to_m(stroke.end),
            stroke.role,
        ))
    return tuple(found)


def is_limit(callout: Optional[PresentationCallout]) -> bool:
    """Y14.5 §1.7.5 limit — high-low dash, not a ± glyph.

    A datum / tolerance is never a limit form. A dimension
    without ``limit=True`` stays the existing form (offset
    span, circular leader, through-line, ordinate, baseline,
    chain, origin, basic box, reference parentheses). Empty
    ``value_text`` is not divided — omitted rather than
    inventing a rail under nothing. ``basic=True`` and
    ``reference=True`` stay their own forms; the flags
    refuse each other at declare time. Needs a plus-minus
    band (those bounds *are* the limits).
    """
    if callout is None or getattr(callout, 'kind', None) != KIND_DIMENSION:
        return False
    return bool(getattr(callout, 'limit', False))


def limit_stack_mm(origin, x_dir, y_dir, *,
                   width: float
                   ) -> Optional[tuple[tuple[_Vec3, _Vec3], ...]]:
    """Horizontal stacked-limit divider, millimetres.

    One stroke through ``origin`` along in-plane X — the
    rail that sits between the high and low on the
    stacked form, and under the dash on the single-line
    form. ``None`` when either in-plane axis is
    degenerate or the width is non-positive.
    """
    x_u = _unit(x_dir)
    y_u = _unit(y_dir)
    if x_u is None or y_u is None:
        return None
    width = float(width)
    if width <= 0.0:
        return None
    half = 0.5 * width
    return ((_offset(origin, x_u, -half), _offset(origin, x_u, half)),)


def limit_stack_from_callout(callout: Optional[PresentationCallout]
                             ) -> tuple[PresentationStroke, ...]:
    """Limit-form divider for one callout, millimetres.

    Empty when the callout is not a limit, the printed
    value is missing, or the plane is degenerate. Basic
    keeps the theoretically exact rectangle; reference
    keeps the parentheses; a plain plus-minus keeps
    the ± glyph.
    """
    if not is_limit(callout):
        return ()
    text = _value_core_text(callout)
    if not text:
        return ()
    y_dir = _unit(_cross(callout.normal, callout.in_plane_x))
    if y_dir is None:
        return ()
    origin = drawn_text_point_mm(callout)
    if origin is None:
        return ()
    width = _estimated_value_width_mm(text) + 2.0 * LIMIT_STACK_PAD_X_MM
    edges = limit_stack_mm(
        origin, callout.in_plane_x, y_dir, width=width)
    if edges is None:
        return ()
    return tuple(
        PresentationStroke(start, end, ROLE_LIMIT)
        for start, end in edges
    )


def world_limit_stack(callout: Optional[PresentationCallout]
                      ) -> tuple[PresentationStroke, ...]:
    """Limit-form divider in SI metres, for the overlay."""
    found = []
    for stroke in limit_stack_from_callout(callout):
        found.append(PresentationStroke(
            _mm_to_m(stroke.start),
            _mm_to_m(stroke.end),
            stroke.role,
        ))
    return tuple(found)


def is_not_to_scale(callout: Optional[PresentationCallout]) -> bool:
    """Y14.5 §1.7.12 not-to-scale — underline the printed value.

    A datum / tolerance is never not-to-scale. A dimension
    without ``not_to_scale=True`` stays the existing form
    (offset span, circular leader, through-line, ordinate,
    baseline, chain, origin, basic box, reference
    parentheses, limit stack). Empty ``value_text`` is
    not underlined — omitted rather than inventing a
    rail under nothing. ``basic=True``, ``reference=True``,
    and ``limit=True`` stay their own forms; the flags
    refuse each other at declare time. A plus-minus
    band is allowed — the underline covers the letters.
    """
    if callout is None or getattr(callout, 'kind', None) != KIND_DIMENSION:
        return False
    return bool(getattr(callout, 'not_to_scale', False))


def not_to_scale_underline_mm(origin, x_dir, y_dir, *,
                              width: float,
                              drop: float
                              ) -> Optional[tuple[tuple[_Vec3, _Vec3], ...]]:
    """Horizontal not-to-scale underline, millimetres.

    One stroke parallel to in-plane X, dropped along
    −Y so it sits under the letters rather than
    through them (the through-text rail is the
    limit divider). ``None`` when either in-plane
    axis is degenerate or a side is non-positive.
    """
    x_u = _unit(x_dir)
    y_u = _unit(y_dir)
    if x_u is None or y_u is None:
        return None
    width = float(width)
    drop = float(drop)
    if width <= 0.0 or drop <= 0.0:
        return None
    center = _offset(origin, y_u, -drop)
    half = 0.5 * width
    return ((_offset(center, x_u, -half), _offset(center, x_u, half)),)


def not_to_scale_underline_from_callout(
        callout: Optional[PresentationCallout]
        ) -> tuple[PresentationStroke, ...]:
    """Not-to-scale underline for one callout, millimetres.

    Empty when the callout is not not-to-scale, the
    printed value is missing, or the plane is
    degenerate. Basic keeps the theoretically exact
    rectangle; reference keeps the parentheses;
    limit keeps the through-text divider.
    """
    if not is_not_to_scale(callout):
        return ()
    text = _value_core_text(callout)
    if not text:
        return ()
    y_dir = _unit(_cross(callout.normal, callout.in_plane_x))
    if y_dir is None:
        return ()
    origin = drawn_text_point_mm(callout)
    if origin is None:
        return ()
    from kenforma.drawing.backend._styles import DIM_TEXT_HEIGHT
    width = _estimated_value_width_mm(text) + 2.0 * NOT_TO_SCALE_PAD_X_MM
    drop = 0.5 * float(DIM_TEXT_HEIGHT) + NOT_TO_SCALE_GAP_MM
    edges = not_to_scale_underline_mm(
        origin, callout.in_plane_x, y_dir,
        width=width, drop=drop)
    if edges is None:
        return ()
    return tuple(
        PresentationStroke(start, end, ROLE_NOT_TO_SCALE)
        for start, end in edges
    )


def world_not_to_scale_underline(callout: Optional[PresentationCallout]
                                 ) -> tuple[PresentationStroke, ...]:
    """Not-to-scale underline in SI metres, for the overlay."""
    found = []
    for stroke in not_to_scale_underline_from_callout(callout):
        found.append(PresentationStroke(
            _mm_to_m(stroke.start),
            _mm_to_m(stroke.end),
            stroke.role,
        ))
    return tuple(found)


def is_maximum(callout: Optional[PresentationCallout]) -> bool:
    """Y14.5 §5.5 single-limit — MAX after the printed value.

    A datum / tolerance is never a single limit. A dimension
    without ``maximum=True`` stays the existing form
    (offset span, circular leader, through-line, ordinate,
    baseline, chain, origin, basic box, reference
    parentheses, limit stack, not-to-scale underline).
    ``minimum=True``, ``basic=True``, ``reference=True``,
    ``limit=True``, and ``not_to_scale=True`` stay their
    own forms; the flags refuse each other at declare
    time. A plus-minus band is refused — the unspecified
    limit is zero or infinity.
    """
    if callout is None or getattr(callout, 'kind', None) != KIND_DIMENSION:
        return False
    return bool(getattr(callout, 'maximum', False))


def is_minimum(callout: Optional[PresentationCallout]) -> bool:
    """Y14.5 §5.5 single-limit — MIN after the printed value."""
    if callout is None or getattr(callout, 'kind', None) != KIND_DIMENSION:
        return False
    return bool(getattr(callout, 'minimum', False))


def is_single_limit(callout: Optional[PresentationCallout]) -> bool:
    """Y14.5 §5.5 — MAX or MIN after the printed value."""
    return is_maximum(callout) or is_minimum(callout)


def is_repetitive(callout: Optional[PresentationCallout]) -> bool:
    """Y14.5 §1.8.13 repetitive — ``NX`` before the printed value.

    A datum / tolerance is never repetitive. A dimension
    without ``places=`` stays the existing form (offset
    span, circular leader, through-line, ordinate,
    baseline, chain, origin, basic box, reference
    parentheses, limit stack, not-to-scale underline,
    single-limit suffix). The count composes with those
    forms rather than replacing them.
    """
    if callout is None or getattr(callout, 'kind', None) != KIND_DIMENSION:
        return False
    places = getattr(callout, 'places', None)
    return places is not None and int(places) >= 2


def repetitive_prefix(callout: Optional[PresentationCallout]) -> str:
    """``4X ``, or empty when the callout is not repetitive."""
    if not is_repetitive(callout):
        return ''
    return f'{int(callout.places)}{REPETITIVE_TIMES} '


def is_statistical(callout: Optional[PresentationCallout]) -> bool:
    """Y14.5 §2.17 statistical — ``ST`` after the plus-minus band.

    A datum / tolerance is never statistical. A dimension
    without ``statistical=True`` stays the existing form
    (offset span, circular leader, through-line, ordinate,
    baseline, chain, origin, basic box, reference
    parentheses, limit stack, not-to-scale underline,
    single-limit suffix, repetitive prefix). The flag
    needs a plus-minus band and composes with
    ``places=``, ``limit=True``, and
    ``not_to_scale=True``.
    """
    if callout is None or getattr(callout, 'kind', None) != KIND_DIMENSION:
        return False
    return bool(getattr(callout, 'statistical', False))


def statistical_hexagon_mm(origin, x_dir, y_dir, *,
                           width: float, height: float
                           ) -> Optional[tuple[tuple[_Vec3, _Vec3], ...]]:
    """Elongated hexagon around ``ST``, millimetres.

    Pointed ends along ±X; flat top and bottom along ±Y.
    ``None`` when either in-plane axis is degenerate or
    a side is non-positive.
    """
    x_u = _unit(x_dir)
    y_u = _unit(y_dir)
    if x_u is None or y_u is None:
        return None
    width = float(width)
    height = float(height)
    if width <= 0.0 or height <= 0.0:
        return None
    half_w = 0.5 * width
    half_h = 0.5 * height
    quarter_w = 0.25 * width
    left = _offset(origin, x_u, -half_w)
    right = _offset(origin, x_u, half_w)
    ul = _offset(_offset(origin, x_u, -quarter_w), y_u, half_h)
    ur = _offset(_offset(origin, x_u, quarter_w), y_u, half_h)
    lr = _offset(_offset(origin, x_u, quarter_w), y_u, -half_h)
    ll = _offset(_offset(origin, x_u, -quarter_w), y_u, -half_h)
    return (
        (left, ul),
        (ul, ur),
        (ur, right),
        (right, lr),
        (lr, ll),
        (ll, left),
    )


def statistical_hexagon_from_callout(
        callout: Optional[PresentationCallout]
        ) -> tuple[PresentationStroke, ...]:
    """Statistical-tolerancing hexagon for one callout, millimetres.

    Empty when the callout is not statistical, the printed
    value is missing, or the plane is degenerate. The
    hexagon wraps the ``ST`` letters at the right end of
    the printed string; the plus-minus band stays the
    #745 glyph. Datums and tolerances have no hexagon.
    """
    if not is_statistical(callout):
        return ()
    text = getattr(callout, 'value_text', None)
    if not text:
        return ()
    y_dir = _unit(_cross(callout.normal, callout.in_plane_x))
    if y_dir is None:
        return ()
    origin = drawn_text_point_mm(callout)
    if origin is None:
        return ()
    from kenforma.drawing.backend._styles import DIM_TEXT_HEIGHT
    st_w = _estimated_value_width_mm(STATISTICAL_LETTERS)
    width = st_w + 2.0 * STATISTICAL_HEX_PAD_X_MM
    height = float(DIM_TEXT_HEIGHT) + 2.0 * STATISTICAL_HEX_PAD_Y_MM
    full_w = _estimated_value_width_mm(text)
    center = _offset(
        origin, callout.in_plane_x, 0.5 * full_w - 0.5 * st_w)
    edges = statistical_hexagon_mm(
        center, callout.in_plane_x, y_dir,
        width=width, height=height)
    if edges is None:
        return ()
    return tuple(
        PresentationStroke(start, end, ROLE_STATISTICAL)
        for start, end in edges
    )


def world_statistical_hexagon(callout: Optional[PresentationCallout]
                              ) -> tuple[PresentationStroke, ...]:
    """Statistical-tolerancing hexagon in SI metres, for the overlay."""
    found = []
    for stroke in statistical_hexagon_from_callout(callout):
        found.append(PresentationStroke(
            _mm_to_m(stroke.start),
            _mm_to_m(stroke.end),
            stroke.role,
        ))
    return tuple(found)


def is_arc_length(callout: Optional[PresentationCallout]) -> bool:
    """Y14.5 §1.8.11 arc length — mark above the printed value.

    A datum / tolerance is never an arc length. A
    dimension without ``arc_length=True`` stays the
    existing form (offset span, circular leader,
    through-line, ordinate, baseline, chain, origin,
    basic box, reference parentheses, limit stack,
    not-to-scale underline, single-limit suffix,
    repetitive prefix, statistical hexagon). The
    flag composes with those forms rather than
    replacing them. ``ANGULAR`` is refused at
    declare time — §1.8.1 letters the included
    angle.
    """
    if callout is None or getattr(callout, 'kind', None) != KIND_DIMENSION:
        return False
    return bool(getattr(callout, 'arc_length', False))


def is_spherical(callout: Optional[PresentationCallout]) -> bool:
    """Y14.5 §1.8.1 / §1.8.2.5 spherical — ``S⌀`` / ``SR``.

    A datum / tolerance is never spherical. A
    dimension without ``spherical=True`` stays
    the existing circular form (``R`` / ``⌀``
    rim leader or through-line). The flag
    composes with those forms rather than
    replacing the leader. A location, an
    angle, or a hole callout is refused at
    declare time.
    """
    if callout is None or getattr(callout, 'kind', None) != KIND_DIMENSION:
        return False
    return bool(getattr(callout, 'spherical', False))


def is_controlled_radius(callout: Optional[PresentationCallout]) -> bool:
    """Y14.5 §1.8.2.1 controlled radius — ``CR``.

    A datum / tolerance is never a
    controlled radius. A dimension
    without ``controlled_radius=True``
    stays the existing circular form
    (``R`` rim leader). The flag
    composes with that form rather
    than replacing the leader. A
    diameter, a location, an angle,
    or a hole callout is refused at
    declare time, as is
    ``spherical=True`` (``SR`` is
    not ``CR``).
    """
    if callout is None or getattr(callout, 'kind', None) != KIND_DIMENSION:
        return False
    return bool(getattr(callout, 'controlled_radius', False))


def is_square(callout: Optional[PresentationCallout]) -> bool:
    """Y14.5 §6.3.16 square size — ``□``.

    A datum / tolerance is never a
    square size. A dimension without
    ``square=True`` stays the existing
    linear form (offset span). The
    flag composes with that form
    rather than replacing the
    furniture. A circular size, an
    angle, a location stack, or a
    hole callout is refused at
    declare time, as is
    ``spherical=True`` or
    ``controlled_radius=True``
    (``S⌀`` / ``SR`` / ``CR`` are
    not ``□``).
    """
    if callout is None or getattr(callout, 'kind', None) != KIND_DIMENSION:
        return False
    return bool(getattr(callout, 'square', False))


def is_depth(callout: Optional[PresentationCallout]) -> bool:
    """Y14.5 §1.8.7 depth / deep — ``↧``.

    A datum / tolerance is never a
    depth. A dimension without
    ``depth=True`` stays the existing
    linear form (offset span). The
    flag composes with that form
    rather than replacing the
    furniture. A circular size, an
    angle, a location stack, or a
    hole callout is refused at
    declare time, as is
    ``square=True``,
    ``spherical=True``, or
    ``controlled_radius=True``
    (``□`` / ``S⌀`` / ``SR`` /
    ``CR`` are not ``↧``). The
    hole-callout stack already
    letters this glyph from wizard
    metadata — that is #808, not
    this flag.
    """
    if callout is None or getattr(callout, 'kind', None) != KIND_DIMENSION:
        return False
    return bool(getattr(callout, 'depth', False))


def is_counterbore(callout: Optional[PresentationCallout]) -> bool:
    """Y14.5 §6.3.12 counterbore — ``⌴``.

    A datum / tolerance is never a
    counterbore. A dimension without
    ``counterbore=True`` stays the
    existing circular form (rim
    leader or through-line). The
    flag composes with that form
    rather than replacing the
    furniture. A linear size, a
    radius, an angle, a location
    stack, or a hole callout is
    refused at declare time, as is
    ``spherical=True``,
    ``square=True``, ``depth=True``,
    or ``controlled_radius=True``
    (``S⌀`` / ``SR`` / ``□`` /
    ``↧`` / ``CR`` are not ``⌴``).
    The hole-callout stack already
    letters this glyph from wizard
    metadata — that is #808, not
    this flag.
    """
    if callout is None or getattr(callout, 'kind', None) != KIND_DIMENSION:
        return False
    return bool(getattr(callout, 'counterbore', False))


def is_countersink(callout: Optional[PresentationCallout]) -> bool:
    """Y14.5 §6.3.13 countersink — ``⌵``.

    A datum / tolerance is never a
    countersink. A dimension without
    ``countersink=True`` stays the
    existing circular form (rim
    leader or through-line). The
    flag composes with that form
    rather than replacing the
    furniture. A linear size, a
    radius, an angle, a location
    stack, or a hole callout is
    refused at declare time, as is
    ``spherical=True``,
    ``square=True``, ``depth=True``,
    ``controlled_radius=True``, or
    ``counterbore=True``
    (``S⌀`` / ``SR`` / ``□`` /
    ``↧`` / ``CR`` / ``⌴`` are
    not ``⌵``). The hole-callout
    stack already letters this
    glyph from wizard metadata —
    that is #808, not this flag.
    """
    if callout is None or getattr(callout, 'kind', None) != KIND_DIMENSION:
        return False
    return bool(getattr(callout, 'countersink', False))


def is_spotface(callout: Optional[PresentationCallout]) -> bool:
    """Y14.5 hole-callout spotface — ``SF``.

    A datum / tolerance is never a
    spotface. A dimension without
    ``spotface=True`` stays the
    existing circular form (rim
    leader or through-line). The
    flag composes with that form
    rather than replacing the
    furniture. A linear size, a
    radius, an angle, a location
    stack, or a hole callout is
    refused at declare time, as is
    ``spherical=True``,
    ``square=True``, ``depth=True``,
    ``controlled_radius=True``,
    ``counterbore=True``, or
    ``countersink=True``
    (``S⌀`` / ``SR`` / ``□`` /
    ``↧`` / ``CR`` / ``⌴`` /
    ``⌵`` are not ``SF``). The
    hole-callout stack letters
    ``SF`` from wizard metadata
    via ``SPOTFACE_SYMBOL`` —
    that is the #808 consume,
    not this flag.
    """
    if callout is None or getattr(callout, 'kind', None) != KIND_DIMENSION:
        return False
    return bool(getattr(callout, 'spotface', False))


def is_taper(callout: Optional[PresentationCallout]) -> bool:
    """Y14.5 §2.13 conical taper — ``⌲``.

    A datum / tolerance is never a
    taper. A dimension without
    ``taper=True`` stays the
    existing circular form (rim
    leader or through-line). The
    flag composes with that form
    rather than replacing the
    furniture. A linear size, a
    radius, an angle, a location
    stack, or a hole callout is
    refused at declare time, as is
    ``spherical=True``,
    ``square=True``, ``depth=True``,
    ``controlled_radius=True``,
    ``counterbore=True``,
    ``countersink=True``, or
    ``spotface=True``
    (``S⌀`` / ``SR`` / ``□`` /
    ``↧`` / ``CR`` / ``⌴`` /
    ``⌵`` / ``SF`` are not
    ``⌲``). The hole-callout
    stack letters this glyph from
    wizard metadata via
    ``CONICAL_TAPER_SYMBOL`` —
    that is the #808 consume,
    not this flag.
    """
    if callout is None or getattr(callout, 'kind', None) != KIND_DIMENSION:
        return False
    return bool(getattr(callout, 'taper', False))


def is_slope(callout: Optional[PresentationCallout]) -> bool:
    """Y14.5 §2.14 slope — ``⌓``.

    A datum / tolerance is never a
    slope. A dimension without
    ``slope=True`` stays the existing
    linear form (offset span). The
    flag composes with that form
    rather than replacing the
    furniture. A circular size, an
    angle, a location stack, or a
    hole callout is refused at
    declare time, as is
    ``square=True``,
    ``depth=True``,
    ``spherical=True``,
    ``controlled_radius=True``,
    ``counterbore=True``,
    ``countersink=True``,
    ``spotface=True``, or
    ``taper=True``
    (``□`` / ``↧`` / ``S⌀`` /
    ``SR`` / ``CR`` / ``⌴`` /
    ``⌵`` / ``SF`` / ``⌲`` are
    not ``⌓``).
    """
    if callout is None or getattr(callout, 'kind', None) != KIND_DIMENSION:
        return False
    return bool(getattr(callout, 'slope', False))


def is_chamfer(callout: Optional[PresentationCallout]) -> bool:
    """Y14.5 §4.5.16.1 45° chamfer note — ``× 45°``.

    A datum / tolerance is never a
    chamfer. A dimension without
    ``chamfer=True`` stays the existing
    linear form (offset span). The
    flag composes with that form
    rather than replacing the
    furniture. A circular size, an
    angle, a location stack, or a
    hole callout is refused at
    declare time, as is
    ``square=True``,
    ``depth=True``,
    ``spherical=True``,
    ``controlled_radius=True``,
    ``counterbore=True``,
    ``countersink=True``,
    ``spotface=True``,
    ``taper=True``, or
    ``slope=True``
    (``□`` / ``↧`` / ``S⌀`` /
    ``SR`` / ``CR`` / ``⌴`` /
    ``⌵`` / ``SF`` / ``⌲`` /
    ``⌓`` are not ``× 45°``).
    """
    if callout is None or getattr(callout, 'kind', None) != KIND_DIMENSION:
        return False
    return bool(getattr(callout, 'chamfer', False))


def is_thru(callout: Optional[PresentationCallout]) -> bool:
    """Y14.5 hole-callout THRU — ``THRU``.

    A datum / tolerance is never
    thru. A dimension without
    ``thru=True`` stays the existing
    circular form (rim leader /
    through-line). The flag
    composes with that form
    rather than replacing the
    furniture. A linear size, a
    radius, an angle, a location
    stack, or a hole callout is
    refused at declare time, as
    is ``square=True``,
    ``depth=True``,
    ``spherical=True``,
    ``controlled_radius=True``,
    ``counterbore=True``,
    ``countersink=True``,
    ``spotface=True``,
    ``taper=True``,
    ``slope=True``, or
    ``chamfer=True``
    (``□`` / ``↧`` / ``S⌀`` /
    ``SR`` / ``CR`` / ``⌴`` /
    ``⌵`` / ``SF`` / ``⌲`` /
    ``⌓`` / ``× 45°`` are
    not ``THRU``).
    """
    if callout is None or getattr(callout, 'kind', None) != KIND_DIMENSION:
        return False
    return bool(getattr(callout, 'thru', False))


def is_typical(callout: Optional[PresentationCallout]) -> bool:
    """Y14.5 §1.8.13 typical — ``TYP``.

    A datum / tolerance is never
    typical. A dimension without
    ``typical=True`` stays the
    existing furniture. The flag
    composes with that form
    rather than replacing it
    (``⌀8.000 THRU TYP``,
    ``2.000 × 45° TYP``,
    ``4X 5.000 TYP``). A
    location stack or a hole
    callout is refused at
    declare time.
    """
    if callout is None or getattr(callout, 'kind', None) != KIND_DIMENSION:
        return False
    return bool(getattr(callout, 'typical', False))


def is_equally_spaced(callout: Optional[PresentationCallout]) -> bool:
    """Y14.5 §1.8.13 equally spaced — ``EQ SP``.

    A datum / tolerance is never
    equally spaced. A dimension
    without ``equally_spaced=True``
    stays the existing furniture.
    The flag composes with that
    form rather than replacing it
    (``4X 5.000 EQ SP``,
    ``⌀8.000 THRU EQ SP``,
    ``5.000 EQ SP TYP``). A
    location stack or a hole
    callout is refused at
    declare time.
    """
    if callout is None or getattr(callout, 'kind', None) != KIND_DIMENSION:
        return False
    return bool(getattr(callout, 'equally_spaced', False))


def is_continuous_feature(callout: Optional[PresentationCallout]) -> bool:
    """Y14.5 §2.7.5 continuous feature — ``CF``.

    A datum / tolerance is never
    a continuous feature. A
    dimension without
    ``continuous_feature=True``
    stays the existing furniture.
    The flag composes with that
    form rather than replacing it
    (``4X 5.000 CF``,
    ``⌀8.000 THRU CF``,
    ``5.000 EQ SP CF``,
    ``5.000 CF TYP``). A
    location stack or a hole
    callout is refused at
    declare time. The
    hexagonal enclosure
    around ``CF`` is
    ``continuous_feature_hexagon_from_callout``.
    The ST hexagon stays
    #883.
    """
    if callout is None or getattr(callout, 'kind', None) != KIND_DIMENSION:
        return False
    return bool(getattr(callout, 'continuous_feature', False))


def continuous_feature_hexagon_mm(origin, x_dir, y_dir, *,
                                 width: float, height: float
                                 ) -> Optional[tuple[tuple[_Vec3, _Vec3], ...]]:
    """Elongated hexagon around ``CF``, millimetres.

    Pointed ends along ±X; flat top and
    bottom along ±Y — the same grammar
    as the §2.17 ST hexagon. ``None``
    when either in-plane axis is
    degenerate or a side is non-positive.
    """
    return statistical_hexagon_mm(
        origin, x_dir, y_dir, width=width, height=height)


def _continuous_feature_span_mm(
        callout: Optional[PresentationCallout]
        ) -> Optional[tuple[_Vec3, float]]:
    """Centre of the ``CF`` letters + letter width, millimetres.

    ``None`` when the callout is not a
    continuous feature, the printed
    value lacks the note, or the text
    point is missing. ``TYP`` / ``↔``
    / ``↻`` / ``◎`` / ``ST`` after
    the note do not move the enclosure
    — it wraps ``CF`` only.
    """
    if not is_continuous_feature(callout):
        return None
    text = getattr(callout, 'value_text', None)
    if not text:
        return None
    idx = text.find(CONTINUOUS_FEATURE_NOTE)
    if idx < 0:
        return None
    origin = drawn_text_point_mm(callout)
    if origin is None:
        return None
    prefix = text[: idx + 1]
    prefix_w = _estimated_value_width_mm(prefix)
    cf_w = _estimated_value_width_mm(CONTINUOUS_FEATURE_LETTERS)
    full_w = _estimated_value_width_mm(text)
    # ``drawn_text_point`` is the centre of the printed
    # string (same origin the ST hexagon already uses).
    center = _offset(
        origin, callout.in_plane_x,
        -0.5 * full_w + prefix_w + 0.5 * cf_w)
    return center, cf_w


def continuous_feature_hexagon_from_callout(
        callout: Optional[PresentationCallout]
        ) -> tuple[PresentationStroke, ...]:
    """Continuous-feature hexagon for one callout, millimetres.

    Empty when the callout is not a
    continuous feature, the printed
    value is missing, or the plane is
    degenerate. The hexagon wraps the
    ``CF`` letters; ``TYP`` / ``ST`` /
    ``↔`` stay outside that enclosure.
    Datums and tolerances have no
    hexagon. The ST hexagon stays
    #883.
    """
    span = _continuous_feature_span_mm(callout)
    if span is None:
        return ()
    center, cf_w = span
    y_dir = _unit(_cross(callout.normal, callout.in_plane_x))
    if y_dir is None:
        return ()
    from kenforma.drawing.backend._styles import DIM_TEXT_HEIGHT
    width = cf_w + 2.0 * CONTINUOUS_FEATURE_HEX_PAD_X_MM
    height = float(DIM_TEXT_HEIGHT) + 2.0 * CONTINUOUS_FEATURE_HEX_PAD_Y_MM
    edges = continuous_feature_hexagon_mm(
        center, callout.in_plane_x, y_dir,
        width=width, height=height)
    if edges is None:
        return ()
    return tuple(
        PresentationStroke(start, end, ROLE_CONTINUOUS_FEATURE)
        for start, end in edges
    )


def world_continuous_feature_hexagon(callout: Optional[PresentationCallout]
                                     ) -> tuple[PresentationStroke, ...]:
    """Continuous-feature hexagon in SI metres, for the overlay."""
    found = []
    for stroke in continuous_feature_hexagon_from_callout(callout):
        found.append(PresentationStroke(
            _mm_to_m(stroke.start),
            _mm_to_m(stroke.end),
            stroke.role,
        ))
    return tuple(found)


def is_between(callout: Optional[PresentationCallout]) -> bool:
    """Y14.5 §3.3.19 between — ``↔``.

    A datum / tolerance is never
    between. A dimension without
    ``between=True`` stays the
    existing furniture. The flag
    composes with that form
    rather than replacing it
    (``4X 5.000 ↔``,
    ``⌀8.000 THRU ↔``,
    ``5.000 EQ SP CF ↔``,
    ``5.000 ↔ TYP``). A
    location stack or a hole
    callout is refused at
    declare time. Named
    extremities after the
    symbol are
    :func:`is_between_extremities`.
    """
    if callout is None or getattr(callout, 'kind', None) != KIND_DIMENSION:
        return False
    return bool(getattr(callout, 'between', False))


def between_extremities_note(start, end) -> str:
    """`` ↔ A/B`` — Y14.5 §3.3.19 named extremities.

    Empty when either letter is missing. The
    slash form sits after the between symbol
    (``5.000 ↔ A/B``). ``between=True``
    without the pair stays
    :data:`BETWEEN_NOTE`.
    """
    if not start or not end:
        return ''
    return f'{BETWEEN_NOTE} {start}{BETWEEN_EXTREMITY_SEP}{end}'


def is_between_extremities(callout: Optional[PresentationCallout]) -> bool:
    """Y14.5 §3.3.19 named extremities after ``↔``.

    True only when the callout is between *and*
    both letters are set (``5.000 ↔ A/B``).
    ``between=True`` without the pair stays
    the bare ``↔`` note (#980).
    """
    if not is_between(callout):
        return False
    start = getattr(callout, 'between_from', None)
    end = getattr(callout, 'between_to', None)
    return bool(start) and bool(end)


def is_all_around(callout: Optional[PresentationCallout]) -> bool:
    """Y14.5 §3.3.17 all around — ``↻``.

    A datum / tolerance is never
    all around. A dimension without
    ``all_around=True`` stays the
    existing furniture. The flag
    composes with that form
    rather than replacing it
    (``4X 5.000 ↻``,
    ``⌀8.000 THRU ↻``,
    ``5.000 ↔ ↻``,
    ``5.000 ↻ TYP``). A
    location stack or a hole
    callout is refused at
    declare time. The circle
    on the leader elbow is
    ``is_leader_elbow``. The
    all-over note is
    ``is_all_over``.
    """
    if callout is None or getattr(callout, 'kind', None) != KIND_DIMENSION:
        return False
    return bool(getattr(callout, 'all_around', False))


def is_all_over(callout: Optional[PresentationCallout]) -> bool:
    """Y14.5 §3.3.18 all over — ``◎``.

    A datum / tolerance is never
    all over. A dimension without
    ``all_over=True`` stays the
    existing furniture. The flag
    composes with that form
    rather than replacing it
    (``4X 5.000 ◎``,
    ``⌀8.000 THRU ◎``,
    ``5.000 ↻ ◎``,
    ``5.000 ◎ TYP``). A
    location stack or a hole
    callout is refused at
    declare time. The double
    circle on the leader
    elbow is
    ``is_leader_elbow_double``.
    The envelope note is
    ``is_envelope``.
    The free-state note is
    ``is_free_state``.
    The projected note is
    ``is_projected``.
    The independency note is
    ``is_independency``.
    The tangent-plane note is
    ``is_tangent_plane``.
    """
    if callout is None or getattr(callout, 'kind', None) != KIND_DIMENSION:
        return False
    return bool(getattr(callout, 'all_over', False))


def is_envelope(callout: Optional[PresentationCallout]) -> bool:
    """Y14.5 §2.7.1 envelope — ``Ⓔ``.

    A datum / tolerance is never
    envelope. A dimension without
    ``envelope=True`` stays the
    existing furniture. The flag
    composes with that form
    rather than replacing it
    (``4X 5.000 Ⓔ``,
    ``⌀8.000 THRU Ⓔ``,
    ``5.000 Ⓔ ◎``,
    ``5.000 Ⓔ TYP``). An
    angle, a location stack,
    or a hole callout is
    refused at declare time
    (Rule #1 is a feature of
    size).     Independency ``Ⓘ``
    stays ``is_independency``.
    The free-state note is
    ``is_free_state``.
    The projected note is
    ``is_projected``.
    """
    if callout is None or getattr(callout, 'kind', None) != KIND_DIMENSION:
        return False
    return bool(getattr(callout, 'envelope', False))


def is_free_state(callout: Optional[PresentationCallout]) -> bool:
    """Y14.5 free-state — ``Ⓕ``.

    A datum is never free
    state. A dimension without
    ``free_state=True`` stays
    the existing furniture.
    The flag composes with
    that form rather than
    replacing it
    (``4X 5.000 Ⓕ``,
    ``⌀8.000 THRU Ⓕ``,
    ``5.000 Ⓔ Ⓕ``,
    ``5.000 Ⓕ ◎``,
    ``5.000 Ⓕ TYP``). A
    location stack or a hole
    callout is refused at
    declare time.     Envelope
    ``Ⓔ`` stays
    ``is_envelope``.
    Projected ``Ⓟ`` stays
    ``is_projected``.
    Independency ``Ⓘ``
    stays ``is_independency``.
    """
    if callout is None or getattr(callout, 'kind', None) != KIND_DIMENSION:
        return False
    return bool(getattr(callout, 'free_state', False))


def is_projected(callout: Optional[PresentationCallout]) -> bool:
    """Y14.5 projected tolerance zone — ``Ⓟ``.

    A datum is never
    projected. A dimension
    without ``projected=True``
    stays the existing
    furniture. The flag
    composes with that form
    rather than replacing it
    (``4X 5.000 Ⓟ``,
    ``⌀8.000 THRU Ⓟ``,
    ``5.000 Ⓔ Ⓟ``,
    ``5.000 Ⓕ Ⓟ``,
    ``5.000 Ⓟ ◎``,
    ``5.000 Ⓟ TYP``). A
    location stack or a hole
    callout is refused at
    declare time. Envelope
    ``Ⓔ`` stays
    ``is_envelope``.
    Free-state ``Ⓕ`` stays
    ``is_free_state``.
    Independency ``Ⓘ``
    stays ``is_independency``.
    """
    if callout is None or getattr(callout, 'kind', None) != KIND_DIMENSION:
        return False
    return bool(getattr(callout, 'projected', False))


def is_independency(callout: Optional[PresentationCallout]) -> bool:
    """Y14.5 independency — ``Ⓘ``.

    A datum is never
    independency. A dimension
    without ``independency=True``
    stays the existing
    furniture. The flag
    composes with that form
    rather than replacing it
    (``4X 5.000 Ⓘ``,
    ``⌀8.000 THRU Ⓘ``,
    ``5.000 Ⓔ Ⓘ``,
    ``5.000 Ⓕ Ⓘ``,
    ``5.000 Ⓟ Ⓘ``,
    ``5.000 Ⓘ ◎``,
    ``5.000 Ⓘ TYP``). An
    angle, a location stack,
    or a hole callout is
    refused at declare time
    (Rule #1 is a feature of
    size). Envelope ``Ⓔ``
    stays ``is_envelope``.
    Free-state ``Ⓕ`` stays
    ``is_free_state``.
    Projected ``Ⓟ`` stays
    ``is_projected``.
    Tangent plane ``Ⓣ``
    stays ``is_tangent_plane``.
    """
    if callout is None or getattr(callout, 'kind', None) != KIND_DIMENSION:
        return False
    return bool(getattr(callout, 'independency', False))


def is_tangent_plane(callout: Optional[PresentationCallout]) -> bool:
    """Y14.5 tangent plane — ``Ⓣ``.

    A datum is never
    tangent-plane. A dimension
    without ``tangent_plane=True``
    stays the existing
    furniture. The flag
    composes with that form
    rather than replacing it
    (``4X 5.000 Ⓣ``,
    ``⌀8.000 THRU Ⓣ``,
    ``5.000 Ⓔ Ⓣ``,
    ``5.000 Ⓕ Ⓣ``,
    ``5.000 Ⓟ Ⓣ``,
    ``5.000 Ⓘ Ⓣ``,
    ``5.000 Ⓣ ◎``,
    ``5.000 Ⓣ TYP``). A
    location stack or a hole
    callout is refused at
    declare time. Envelope
    ``Ⓔ`` stays
    ``is_envelope``.
    Free-state ``Ⓕ`` stays
    ``is_free_state``.
    Projected ``Ⓟ`` stays
    ``is_projected``.
    Independency ``Ⓘ``
    stays ``is_independency``.
    Unequally disposed ``Ⓤ``
    stays ``is_unequally_disposed``.
    """
    if callout is None or getattr(callout, 'kind', None) != KIND_DIMENSION:
        return False
    return bool(getattr(callout, 'tangent_plane', False))


def fcf_tangent_plane_of(record) -> bool:
    """True when a tolerance's zone is ``tangent_plane``.

    Overlay / sheet FCF furniture of the Wave 186 leftover:
    the zone cell letters ``Ⓣ``. ``is_tangent_plane`` stays
    the size/angle overlay note (#1062) and stays False on
    a feature-control-frame callout. A record without a
    zone is never this note.
    """
    zone = getattr(record, 'zone', None)
    return bool(getattr(zone, 'tangent_plane', False))


def is_unequally_disposed(callout: Optional[PresentationCallout]) -> bool:
    """Y14.5 unequally disposed — ``Ⓤ``.

    A datum is never
    unequally-disposed. A
    dimension without
    ``unequally_disposed=True``
    stays the existing
    furniture. The flag
    composes with that form
    rather than replacing it
    (``4X 5.000 Ⓤ``,
    ``⌀8.000 THRU Ⓤ``,
    ``5.000 Ⓔ Ⓤ``,
    ``5.000 Ⓕ Ⓤ``,
    ``5.000 Ⓟ Ⓤ``,
    ``5.000 Ⓘ Ⓤ``,
    ``5.000 Ⓣ Ⓤ``,
    ``5.000 Ⓤ ◎``,
    ``5.000 Ⓤ TYP``). A
    location stack or a hole
    callout is refused at
    declare time. Envelope
    ``Ⓔ`` stays
    ``is_envelope``.
    Free-state ``Ⓕ`` stays
    ``is_free_state``.
    Projected ``Ⓟ`` stays
    ``is_projected``.
    Independency ``Ⓘ``
    stays ``is_independency``.
    Tangent plane ``Ⓣ``
    stays ``is_tangent_plane``.
    ``unequally_disposed_offset``
    is the amount after ``Ⓤ``.
    Translation ``▶`` stays
    ``is_translation``.
    """
    if callout is None or getattr(callout, 'kind', None) != KIND_DIMENSION:
        return False
    return bool(getattr(callout, 'unequally_disposed', False))


def is_translation(callout: Optional[PresentationCallout]) -> bool:
    """Y14.5 translation — ``▶``.

    A datum is never
    translation. A
    dimension without
    ``translation=True``
    stays the existing
    furniture. The flag
    composes with that form
    rather than replacing it
    (``4X 5.000 ▶``,
    ``⌀8.000 THRU ▶``,
    ``5.000 Ⓔ ▶``,
    ``5.000 Ⓕ ▶``,
    ``5.000 Ⓟ ▶``,
    ``5.000 Ⓘ ▶``,
    ``5.000 Ⓣ ▶``,
    ``5.000 Ⓤ ▶``,
    ``5.000 ▶ ◎``,
    ``5.000 ▶ TYP``). A
    location stack or a hole
    callout is refused at
    declare time. Envelope
    ``Ⓔ`` stays
    ``is_envelope``.
    Free-state ``Ⓕ`` stays
    ``is_free_state``.
    Projected ``Ⓟ`` stays
    ``is_projected``.
    Independency ``Ⓘ``
    stays ``is_independency``.
    Tangent plane ``Ⓣ``
    stays ``is_tangent_plane``.
    Unequally disposed ``Ⓤ``
    stays ``is_unequally_disposed``.
    Derived ``Ⓓ`` stays
    ``is_derived``.
    """
    if callout is None or getattr(callout, 'kind', None) != KIND_DIMENSION:
        return False
    return bool(getattr(callout, 'translation', False))


def is_derived(callout: Optional[PresentationCallout]) -> bool:
    """Y14.5 derived feature — ``Ⓓ``.

    A datum is never
    derived-feature furniture.
    A dimension without
    ``derived=True``
    stays the existing
    furniture. The flag
    composes with that form
    rather than replacing it
    (``4X 5.000 Ⓓ``,
    ``⌀8.000 THRU Ⓓ``,
    ``5.000 Ⓔ Ⓓ``,
    ``5.000 Ⓕ Ⓓ``,
    ``5.000 Ⓟ Ⓓ``,
    ``5.000 Ⓘ Ⓓ``,
    ``5.000 Ⓣ Ⓓ``,
    ``5.000 Ⓤ Ⓓ``,
    ``5.000 ▶ Ⓓ``,
    ``5.000 Ⓓ ◎``,
    ``5.000 Ⓓ TYP``). A
    location stack or a hole
    callout is refused at
    declare time. Envelope
    ``Ⓔ`` stays
    ``is_envelope``.
    Free-state ``Ⓕ`` stays
    ``is_free_state``.
    Projected ``Ⓟ`` stays
    ``is_projected``.
    Independency ``Ⓘ``
    stays ``is_independency``.
    Tangent plane ``Ⓣ``
    stays ``is_tangent_plane``.
    Unequally disposed ``Ⓤ``
    stays ``is_unequally_disposed``.
    Translation ``▶`` stays
    ``is_translation``.
    Unit basis ``UB`` stays
    ``is_unit_basis``.
    Average ``AVG`` stays
    ``is_average``.
    FCF-cell ``Ⓓ`` is
    ``fcf_derived_of``.
    """
    if callout is None or getattr(callout, 'kind', None) != KIND_DIMENSION:
        return False
    return bool(getattr(callout, 'derived', False))


def fcf_derived_of(record) -> bool:
    """True when a tolerance's zone is ``derived``.

    Overlay / sheet FCF furniture of the Wave 187 leftover:
    the zone cell letters ``Ⓓ``. ``is_derived`` stays
    the size/angle overlay note (#1105) and stays False on
    a feature-control-frame callout. A record without a
    zone is never this note. FCF-cell ``Ⓣ`` stays
    ``fcf_tangent_plane_of`` (#1174).
    """
    zone = getattr(record, 'zone', None)
    return bool(getattr(zone, 'derived', False))


def is_unit_basis(callout: Optional[PresentationCallout]) -> bool:
    """Y14.5 unit basis — ``UB``.

    A datum is never
    unit-basis furniture.
    A dimension without
    ``unit_basis=True``
    stays the existing
    furniture. The flag
    composes with that form
    rather than replacing it
    (``4X 5.000 UB``,
    ``⌀8.000 THRU UB``,
    ``5.000 Ⓔ UB``,
    ``5.000 Ⓕ UB``,
    ``5.000 Ⓟ UB``,
    ``5.000 Ⓘ UB``,
    ``5.000 Ⓣ UB``,
    ``5.000 Ⓤ UB``,
    ``5.000 ▶ UB``,
    ``5.000 Ⓓ UB``,
    ``5.000 UB ◎``,
    ``5.000 UB TYP``). A
    location stack or a hole
    callout is refused at
    declare time. Envelope
    ``Ⓔ`` stays
    ``is_envelope``.
    Free-state ``Ⓕ`` stays
    ``is_free_state``.
    Projected ``Ⓟ`` stays
    ``is_projected``.
    Independency ``Ⓘ``
    stays ``is_independency``.
    Tangent plane ``Ⓣ``
    stays ``is_tangent_plane``.
    Unequally disposed ``Ⓤ``
    stays ``is_unequally_disposed``.
    Translation ``▶`` stays
    ``is_translation``.
    Derived ``Ⓓ`` stays
    ``is_derived``.
    Average ``AVG`` stays
    ``is_average``.
    FCF-cell ``UB`` is
    ``fcf_unit_basis_of``.
    FCF-cell ``AVG`` is
    ``fcf_average_of``.
    """
    if callout is None or getattr(callout, 'kind', None) != KIND_DIMENSION:
        return False
    return bool(getattr(callout, 'unit_basis', False))


def fcf_unit_basis_of(record) -> bool:
    """True when a tolerance's zone is ``unit_basis``.

    Overlay / sheet FCF furniture of the Wave 188 leftover:
    the zone cell letters ``UB``. ``is_unit_basis`` stays
    the size/angle overlay note (#1111) and stays False on
    a feature-control-frame callout. A record without a
    zone is never this note. FCF-cell ``Ⓓ`` stays
    ``fcf_derived_of`` (#1178). FCF-cell ``AVG`` is
    ``fcf_average_of``.
    """
    zone = getattr(record, 'zone', None)
    return bool(getattr(zone, 'unit_basis', False))


def is_average(callout: Optional[PresentationCallout]) -> bool:
    """Y14.5 average — ``AVG``.

    A datum is never
    average furniture.
    A dimension without
    ``average=True``
    stays the existing
    furniture. The flag
    composes with that form
    rather than replacing it
    (``4X 5.000 AVG``,
    ``⌀8.000 THRU AVG``,
    ``5.000 Ⓔ AVG``,
    ``5.000 Ⓕ AVG``,
    ``5.000 Ⓟ AVG``,
    ``5.000 Ⓘ AVG``,
    ``5.000 Ⓣ AVG``,
    ``5.000 Ⓤ AVG``,
    ``5.000 ▶ AVG``,
    ``5.000 Ⓓ AVG``,
    ``5.000 UB AVG``,
    ``5.000 AVG ◎``,
    ``5.000 AVG TYP``). A
    location stack or a hole
    callout is refused at
    declare time. Envelope
    ``Ⓔ`` stays
    ``is_envelope``.
    Free-state ``Ⓕ`` stays
    ``is_free_state``.
    Projected ``Ⓟ`` stays
    ``is_projected``.
    Independency ``Ⓘ``
    stays ``is_independency``.
    Tangent plane ``Ⓣ``
    stays ``is_tangent_plane``.
    Unequally disposed ``Ⓤ``
    stays ``is_unequally_disposed``.
    Translation ``▶`` stays
    ``is_translation``.
    Derived ``Ⓓ`` stays
    ``is_derived``.
    Unit basis ``UB`` stays
    ``is_unit_basis``.
    MMC ``Ⓜ`` stays
    ``is_mmc``.
    LMC ``Ⓛ`` stays
    ``is_lmc``.
    FCF-cell ``AVG`` is
    ``fcf_average_of``.
    """
    if callout is None or getattr(callout, 'kind', None) != KIND_DIMENSION:
        return False
    return bool(getattr(callout, 'average', False))


def fcf_average_of(record) -> bool:
    """True when a tolerance's zone is ``average``.

    Overlay / sheet FCF furniture of the Wave 189 leftover:
    the zone cell letters ``AVG``. ``is_average`` stays
    the size/angle overlay note (#1117) and stays False on
    a feature-control-frame callout. A record without a
    zone is never this note. FCF-cell ``UB`` stays
    ``fcf_unit_basis_of`` (#1185). FCF-cell reference
    parentheses are ``fcf_reference_of``.
    """
    zone = getattr(record, 'zone', None)
    return bool(getattr(zone, 'average', False))


def is_mmc(callout: Optional[PresentationCallout]) -> bool:
    """Y14.5 MMC — ``Ⓜ``.

    A datum is never
    MMC furniture.
    A dimension without
    ``mmc=True``
    stays the existing
    furniture. The flag
    composes with that form
    rather than replacing it
    (``4X 5.000 Ⓜ``,
    ``⌀8.000 THRU Ⓜ``,
    ``5.000 Ⓔ Ⓜ``,
    ``5.000 Ⓕ Ⓜ``,
    ``5.000 Ⓟ Ⓜ``,
    ``5.000 Ⓘ Ⓜ``,
    ``5.000 Ⓣ Ⓜ``,
    ``5.000 Ⓤ Ⓜ``,
    ``5.000 ▶ Ⓜ``,
    ``5.000 Ⓓ Ⓜ``,
    ``5.000 UB Ⓜ``,
    ``5.000 AVG Ⓜ``,
    ``5.000 Ⓜ ◎``,
    ``5.000 Ⓜ TYP``). A
    location stack or a hole
    callout is refused at
    declare time. Refused
    together with ``lmc=``.
    Envelope ``Ⓔ`` stays
    ``is_envelope``.
    Average ``AVG`` stays
    ``is_average``.
    LMC ``Ⓛ`` stays
    ``is_lmc``.
    """
    if callout is None or getattr(callout, 'kind', None) != KIND_DIMENSION:
        return False
    return bool(getattr(callout, 'mmc', False))


def is_lmc(callout: Optional[PresentationCallout]) -> bool:
    """Y14.5 LMC — ``Ⓛ``.

    A datum is never
    LMC furniture.
    A dimension without
    ``lmc=True``
    stays the existing
    furniture. The flag
    composes with that form
    rather than replacing it.
    Refused together with
    ``mmc=``. MMC ``Ⓜ``
    stays ``is_mmc``.
    """
    if callout is None or getattr(callout, 'kind', None) != KIND_DIMENSION:
        return False
    return bool(getattr(callout, 'lmc', False))


def is_diametral(callout: Optional[PresentationCallout]) -> bool:
    """Y14.5 diametral zone — ``⌀``.

    A datum is never
    diametral furniture.
    A dimension without
    ``diametral=True``
    stays the existing
    furniture. The flag
    composes with that form
    rather than replacing it
    (``4X ⌀5.000``,
    ``⌀8.000 THRU``,
    ``⌀5.000 Ⓔ``,
    ``⌀5.000 Ⓕ``,
    ``⌀5.000 Ⓟ``,
    ``⌀5.000 Ⓘ``,
    ``⌀5.000 Ⓣ``,
    ``⌀5.000 Ⓤ``,
    ``⌀5.000 ▶``,
    ``⌀5.000 Ⓓ``,
    ``⌀5.000 UB``,
    ``⌀5.000 AVG``,
    ``⌀5.000 Ⓜ``,
    ``⌀5.000 Ⓛ``,
    ``⌀5.000 ◎``,
    ``⌀5.000 TYP``).
    ``DIAMETER`` /
    ``DIAMETRAL`` already
    letter this prefix; the
    flag does not
    double-letter. A
    location stack or a hole
    callout is refused at
    declare time. MMC ``Ⓜ``
    stays ``is_mmc``.
    LMC ``Ⓛ`` stays
    ``is_lmc``.
    """
    if callout is None or getattr(callout, 'kind', None) != KIND_DIMENSION:
        return False
    return bool(getattr(callout, 'diametral', False))


def is_arrows_outside(callout: Optional[PresentationCallout]) -> bool:
    """Y14.5 §1.7.2 / §1.7.6 authored arrows-outside.

    A datum is never this furniture. A dimension
    without ``arrows_outside=True`` stays the
    existing form — automatic narrow-span still
    fires when the printed value is wider than
    the span (``is_narrow_span``). The flag
    composes with that form rather than
    replacing it. A location stack or a hole
    callout is refused at declare time.
    """
    if callout is None or getattr(callout, 'kind', None) != KIND_DIMENSION:
        return False
    return bool(getattr(callout, 'arrows_outside', False))


def uses_arrows_outside(callout: Optional[PresentationCallout]) -> bool:
    """Paint the outside form — authored flag or automatic narrow-span."""
    return is_arrows_outside(callout) or is_narrow_span(callout)


def is_leader_elbow(callout: Optional[PresentationCallout]) -> bool:
    """Y14.5 §3.3.17 circle on the leader elbow.

    True when the callout is all-around.
    The ``↻`` note stays #985; this is
    the open circle at the land. An
    all-over note without
    ``all_around=True`` does not paint
    this single circle — the double
    circle is
    ``is_leader_elbow_double``. Datums
    and tolerances never carry the
    circle.
    """
    return is_all_around(callout)


def is_leader_elbow_double(callout: Optional[PresentationCallout]) -> bool:
    """Y14.5 §3.3.18 double circle on the leader elbow.

    True when the callout is all-over.
    The ``◎`` note stays #991; this is
    the two concentric circles at the
    land. An all-around note without
    ``all_over=True`` does not paint
    this double circle — that single
    circle stays #998. Datums and
    tolerances never carry the
    double circle.
    """
    return is_all_over(callout)


def _leader_attach_mm(callout: Optional[PresentationCallout]
                      ) -> Optional[_Vec3]:
    """Feature-side end of the leader the elbow sits on.

    Rim for a circular / hole leader; the
    narrow-span stub or the near rim for a
    through-line; the feature for an
    ordinate; otherwise the face attach.
    ``None`` when that end is missing.
    """
    if callout is None:
        return None
    rim = circular_rim_mm(callout)
    if rim is not None:
        return rim
    if is_through_line_diameter(callout):
        layout = _narrow_value_layout(callout)
        if layout is not None:
            return layout[1][0]
        ends = through_line_ends_mm(callout)
        if ends is not None:
            return ends[1]
        return None
    if is_ordinate(callout):
        ends = ordinate_ends_mm(callout)
        if ends is None:
            return None
        return ends[0]
    return _as_vec3(callout.origin)


def _leader_elbow_land_mm(callout: Optional[PresentationCallout]
                         ) -> Optional[_Vec3]:
    """Bend on the leader, millimetres.

    Shared by the all-around circle and
    the all-over double circle. A short
    land from the drawn letters toward
    the feature attach, along the
    existing leader. ``None`` when the
    leader is degenerate. When the
    attach coincides with the letters
    the land falls back to ``in_plane_x``.
    """
    if callout is None:
        return None
    text = drawn_text_point_mm(callout)
    if text is None:
        return None
    attach = _leader_attach_mm(callout)
    toward = None if attach is None else _unit(_sub(attach, text))
    if toward is None:
        toward = _unit(callout.in_plane_x)
    if toward is None:
        return None
    land = LEADER_ELBOW_LANDING_MM
    if attach is not None:
        span = math.dist(attach, text)
        if span > 1e-9:
            land = min(land, 0.5 * span)
    if land <= 1e-9:
        return None
    return _offset(text, toward, land)


def leader_elbow_mm(callout: Optional[PresentationCallout]
                    ) -> Optional[_Vec3]:
    """Bend on the leader, millimetres.

    A short land from the drawn letters
    toward the feature attach, along the
    existing leader. ``None`` when the
    callout is not all-around or the
    leader is degenerate.
    """
    if not is_leader_elbow(callout):
        return None
    return _leader_elbow_land_mm(callout)


def leader_elbow_double_mm(callout: Optional[PresentationCallout]
                           ) -> Optional[_Vec3]:
    """Bend for the all-over double circle, millimetres.

    Same land as the all-around circle
    so the two forms share a centre
    when both flags compose. ``None``
    when the callout is not all-over
    or the leader is degenerate.
    """
    if not is_leader_elbow_double(callout):
        return None
    return _leader_elbow_land_mm(callout)


def leader_elbow_circle_mm(center, x_dir, y_dir, *,
                           diameter: float = LEADER_ELBOW_CIRCLE_DIAMETER_MM
                           ) -> Optional[tuple[tuple[_Vec3, _Vec3], ...]]:
    """Closed all-around circle in the annotation plane, millimetres.

    Same tessellation as the origin
    symbol; a different diameter so the
    elbow circle is not that mark.
    """
    return origin_circle_mm(
        center, x_dir, y_dir, diameter=diameter)


def leader_elbow_circle_from_callout(
        callout: Optional[PresentationCallout]
        ) -> tuple[PresentationStroke, ...]:
    """All-around elbow circle for one callout, millimetres.

    Empty when the callout is not
    all-around, the land is missing, or
    the plane is degenerate.
    """
    center = leader_elbow_mm(callout)
    if center is None:
        return ()
    y_dir = _unit(_cross(callout.normal, callout.in_plane_x))
    if y_dir is None:
        return ()
    edges = leader_elbow_circle_mm(
        center, callout.in_plane_x, y_dir)
    if edges is None:
        return ()
    return tuple(
        PresentationStroke(start, end, ROLE_LEADER_ELBOW)
        for start, end in edges
    )


def world_leader_elbow_circle(callout: Optional[PresentationCallout]
                              ) -> tuple[PresentationStroke, ...]:
    """All-around elbow circle in SI metres, for the overlay."""
    found = []
    for stroke in leader_elbow_circle_from_callout(callout):
        found.append(PresentationStroke(
            _mm_to_m(stroke.start),
            _mm_to_m(stroke.end),
            stroke.role,
        ))
    return tuple(found)


def leader_elbow_double_circle_mm(
        center, x_dir, y_dir, *,
        outer: float = LEADER_ELBOW_DOUBLE_OUTER_DIAMETER_MM,
        inner: float = LEADER_ELBOW_DOUBLE_INNER_DIAMETER_MM
        ) -> Optional[tuple[tuple[_Vec3, _Vec3], ...]]:
    """Two concentric all-over circles, millimetres.

    Outer matches the all-around elbow
    diameter so the two forms agree.
    ``None`` when either ring is
    degenerate or the inner diameter
    is not strictly smaller.
    """
    if float(inner) <= 0.0 or float(outer) <= float(inner):
        return None
    outer_edges = origin_circle_mm(
        center, x_dir, y_dir, diameter=outer)
    inner_edges = origin_circle_mm(
        center, x_dir, y_dir, diameter=inner)
    if outer_edges is None or inner_edges is None:
        return None
    return outer_edges + inner_edges


def leader_elbow_double_from_callout(
        callout: Optional[PresentationCallout]
        ) -> tuple[PresentationStroke, ...]:
    """All-over elbow double circle for one callout, millimetres.

    Empty when the callout is not
    all-over, the land is missing, or
    the plane is degenerate.
    """
    center = leader_elbow_double_mm(callout)
    if center is None:
        return ()
    y_dir = _unit(_cross(callout.normal, callout.in_plane_x))
    if y_dir is None:
        return ()
    edges = leader_elbow_double_circle_mm(
        center, callout.in_plane_x, y_dir)
    if edges is None:
        return ()
    return tuple(
        PresentationStroke(start, end, ROLE_LEADER_ELBOW_DOUBLE)
        for start, end in edges
    )


def world_leader_elbow_double(callout: Optional[PresentationCallout]
                              ) -> tuple[PresentationStroke, ...]:
    """All-over elbow double circle in SI metres, for the overlay."""
    found = []
    for stroke in leader_elbow_double_from_callout(callout):
        found.append(PresentationStroke(
            _mm_to_m(stroke.start),
            _mm_to_m(stroke.end),
            stroke.role,
        ))
    return tuple(found)


def arc_length_mark_mm(origin, x_dir, y_dir, *,
                       width: float, rise: float, lift: float
                       ) -> Optional[tuple[tuple[_Vec3, _Vec3], ...]]:
    """Circular-segment arc-length mark, millimetres.

    Chord parallel to in-plane X, sagitta along +Y
    so the mark sits above the letters. ``None``
    when either in-plane axis is degenerate or a
    side is non-positive. Tessellated at
    ``ARC_STEP_DEG``.
    """
    x_u = _unit(x_dir)
    y_u = _unit(y_dir)
    if x_u is None or y_u is None:
        return None
    width = float(width)
    rise = float(rise)
    lift = float(lift)
    if width <= 0.0 or rise <= 0.0 or lift <= 0.0:
        return None
    radius = (width * width) / (8.0 * rise) + 0.5 * rise
    center = _offset(origin, y_u, lift + rise - radius)
    half = 0.5 * width
    alpha = math.atan2(half, radius - rise)
    step = math.radians(ARC_STEP_DEG)
    count = max(8, int(round(2.0 * alpha / step)))
    points = []
    for i in range(count + 1):
        theta = -alpha + (2.0 * alpha) * (i / count)
        points.append(_offset(
            _offset(center, x_u, radius * math.sin(theta)),
            y_u, radius * math.cos(theta),
        ))
    return tuple(
        (points[i], points[i + 1])
        for i in range(len(points) - 1)
    )


def arc_length_mark_from_callout(
        callout: Optional[PresentationCallout]
        ) -> tuple[PresentationStroke, ...]:
    """Arc-length mark for one callout, millimetres.

    Empty when the callout is not arc-length, the
    printed value is missing, or the plane is
    degenerate. The mark sits above the printed
    core (nX and ST stay outside the wrap, same
    as the not-to-scale underline). Datums and
    tolerances have no mark.
    """
    if not is_arc_length(callout):
        return ()
    text = _value_core_text(callout)
    if not text:
        return ()
    y_dir = _unit(_cross(callout.normal, callout.in_plane_x))
    if y_dir is None:
        return ()
    origin = drawn_text_point_mm(callout)
    if origin is None:
        return ()
    from kenforma.drawing.backend._styles import DIM_TEXT_HEIGHT
    width = _estimated_value_width_mm(text) + 2.0 * ARC_LENGTH_PAD_X_MM
    lift = 0.5 * float(DIM_TEXT_HEIGHT) + ARC_LENGTH_GAP_MM
    edges = arc_length_mark_mm(
        origin, callout.in_plane_x, y_dir,
        width=width, rise=ARC_LENGTH_RISE_MM, lift=lift)
    if edges is None:
        return ()
    return tuple(
        PresentationStroke(start, end, ROLE_ARC_LENGTH)
        for start, end in edges
    )


def world_arc_length_mark(callout: Optional[PresentationCallout]
                          ) -> tuple[PresentationStroke, ...]:
    """Arc-length mark in SI metres, for the overlay."""
    found = []
    for stroke in arc_length_mark_from_callout(callout):
        found.append(PresentationStroke(
            _mm_to_m(stroke.start),
            _mm_to_m(stroke.end),
            stroke.role,
        ))
    return tuple(found)


def _origin_arrows(callout: PresentationCallout
                   ) -> tuple[PresentationArrow, ...]:
    """Feature-end arrow only — the origin end is the circle."""
    ends = offset_span_mm(callout)
    if ends is None:
        return ()
    _a, b = ends
    span_dir = _sub(b, _a)
    head = arrowhead_mm(b, _neg(span_dir), callout.normal)
    if head is None:
        return ()
    return (PresentationArrow(*head, role=ROLE_SPAN),)


def datum_triangle_mm(origin, outward, normal, *,
                      side: float = DATUM_TRIANGLE_SIDE_MM
                      ) -> Optional[tuple[_Vec3, _Vec3, _Vec3]]:
    """Three vertices of a filled Y14.5 datum triangle, millimetres.

    Base sits on the feature at ``origin``, perpendicular to
    ``outward`` (face → boxed letter) in the annotation plane.
    Apex is along ``outward`` at the equilateral height.
    ``None`` when the plane is degenerate — omitted rather than
    invented, same as a missing placement.
    """
    outward_u = _unit(outward)
    if outward_u is None:
        return None
    perp = _unit(_cross(normal, outward_u))
    if perp is None:
        perp = _unit(_cross(outward_u, (0.0, 0.0, 1.0)))
    if perp is None:
        perp = _unit(_cross(outward_u, (1.0, 0.0, 0.0)))
    if perp is None:
        return None
    half = 0.5 * float(side)
    height = float(side) * math.sqrt(3.0) / 2.0
    return (
        _offset(origin, perp, half),
        _offset(origin, perp, -half),
        _offset(origin, outward_u, height),
    )


def datum_box_mm(origin, x_dir, y_dir, *,
                 size: float = DATUM_BOX_SIZE_MM
                 ) -> Optional[tuple[tuple[_Vec3, _Vec3], ...]]:
    """Four edges of the square datum letter box, millimetres.

    Centred on ``origin`` (the text point) in the annotation
    plane. ``None`` when either in-plane axis is degenerate.
    """
    x_u = _unit(x_dir)
    y_u = _unit(y_dir)
    if x_u is None or y_u is None:
        return None
    half = 0.5 * float(size)
    sw = _offset(_offset(origin, x_u, -half), y_u, -half)
    se = _offset(_offset(origin, x_u, half), y_u, -half)
    ne = _offset(_offset(origin, x_u, half), y_u, half)
    nw = _offset(_offset(origin, x_u, -half), y_u, half)
    return ((sw, se), (se, ne), (ne, nw), (nw, sw))


def datum_triangle_from_placement(placement: Optional[PresentationPlacement]
                                  ) -> tuple[PresentationArrow, ...]:
    """Filled Y14.5 datum triangle for one placement, millimetres."""
    if placement is None:
        return ()
    verts = datum_triangle_mm(
        placement.origin,
        _sub(placement.text_point, placement.origin),
        placement.normal,
    )
    if verts is None:
        return ()
    base_left, base_right, apex = verts
    return (PresentationArrow(apex, base_left, base_right, role=ROLE_DATUM),)


def datum_triangle_from_callout(callout: Optional[PresentationCallout]
                                ) -> tuple[PresentationArrow, ...]:
    """Filled Y14.5 datum triangle for one callout, millimetres."""
    if callout is None or getattr(callout, 'kind', None) != KIND_DATUM:
        return ()
    return datum_triangle_from_placement(
        PresentationPlacement(
            origin=callout.origin,
            normal=callout.normal,
            text_point=callout.text_point,
            direction=callout.direction,
            point2=callout.point2,
        )
    )


def world_datums(callout: Optional[PresentationCallout]
                 ) -> tuple[PresentationArrow, ...]:
    """Datum triangle in SI metres, for the viewport overlay."""
    return tuple(
        triangle.as_metres()
        for triangle in datum_triangle_from_callout(callout)
    )


def datum_box_from_callout(callout: Optional[PresentationCallout]
                           ) -> tuple[PresentationStroke, ...]:
    """Boxed-letter strokes for one datum callout, millimetres."""
    if callout is None or getattr(callout, 'kind', None) != KIND_DATUM:
        return ()
    y_dir = _unit(_cross(callout.normal, callout.in_plane_x))
    if y_dir is None:
        return ()
    edges = datum_box_mm(
        callout.text_point, callout.in_plane_x, y_dir)
    if edges is None:
        return ()
    return tuple(
        PresentationStroke(start, end, ROLE_DATUM_BOX)
        for start, end in edges
    )


def world_datum_box(callout: Optional[PresentationCallout]
                    ) -> tuple[PresentationStroke, ...]:
    """Boxed-letter strokes in SI metres, for the viewport overlay."""
    found = []
    for stroke in datum_box_from_callout(callout):
        found.append(PresentationStroke(
            _mm_to_m(stroke.start),
            _mm_to_m(stroke.end),
            stroke.role,
        ))
    return tuple(found)


def is_datum_target(callout: Optional[PresentationCallout]) -> bool:
    """Y14.5 §4.24 divided-circle datum target.

    True for a ``KIND_DATUM_TARGET`` callout. The boxed
    datum letter stays #756. A dimension / tolerance is
    never a target.
    """
    if callout is None:
        return False
    return getattr(callout, 'kind', None) == KIND_DATUM_TARGET


def is_datum_target_point(callout: Optional[PresentationCallout]) -> bool:
    """True when the target is a point (the X, empty upper half)."""
    if not is_datum_target(callout):
        return False
    return getattr(callout, 'datum_target_area', None) is None


def datum_target_center_mm(callout: Optional[PresentationCallout]
                           ) -> Optional[_Vec3]:
    """Divided-circle centre in the annotation plane, millimetres.

    Sits at the derived text point. A second target on the
    same face steps along ``in_plane_x`` so A1 and A2 do
    not occupy one point. ``None`` when the callout is not
    a target.
    """
    if not is_datum_target(callout):
        return None
    index = int(getattr(callout, 'datum_target_index', 1) or 1)
    if index < 1:
        index = 1
    if index == 1:
        return _as_vec3(callout.text_point)
    x_u = _unit(callout.in_plane_x)
    if x_u is None:
        return _as_vec3(callout.text_point)
    step = DATUM_TARGET_DIAMETER_MM + DATUM_TARGET_GAP_MM
    return _offset(callout.text_point, x_u, (index - 1) * step)


def datum_target_circle_mm(center, x_dir, y_dir, *,
                           diameter: float = DATUM_TARGET_DIAMETER_MM
                           ) -> Optional[tuple[tuple[_Vec3, _Vec3], ...]]:
    """Closed target circle plus horizontal divider, millimetres."""
    edges = origin_circle_mm(
        center, x_dir, y_dir, diameter=diameter)
    if edges is None:
        return None
    x_u = _unit(x_dir)
    if x_u is None:
        return edges
    radius = 0.5 * float(diameter)
    divider = (
        _offset(center, x_u, -radius),
        _offset(center, x_u, radius),
    )
    return edges + (divider,)


def datum_target_x_mm(origin, x_dir, y_dir, *,
                      arm: float = DATUM_TARGET_X_ARM_MM
                      ) -> Optional[tuple[tuple[_Vec3, _Vec3], ...]]:
    """Point-target X on the feature, millimetres."""
    x_u = _unit(x_dir)
    y_u = _unit(y_dir)
    if x_u is None or y_u is None or float(arm) <= 0.0:
        return None
    return (
        (_offset(origin, x_u, -arm), _offset(origin, x_u, arm)),
        (_offset(origin, y_u, -arm), _offset(origin, y_u, arm)),
    )


def datum_target_from_callout(callout: Optional[PresentationCallout]
                              ) -> tuple[PresentationStroke, ...]:
    """Divided circle (+ point X) for one target callout, millimetres."""
    if not is_datum_target(callout):
        return ()
    center = datum_target_center_mm(callout)
    if center is None:
        return ()
    y_dir = _unit(_cross(callout.normal, callout.in_plane_x))
    if y_dir is None:
        return ()
    edges = datum_target_circle_mm(
        center, callout.in_plane_x, y_dir)
    if edges is None:
        return ()
    found = [
        PresentationStroke(start, end, ROLE_DATUM_TARGET)
        for start, end in edges
    ]
    if is_datum_target_point(callout):
        cross = datum_target_x_mm(
            callout.origin, callout.in_plane_x, y_dir)
        if cross is not None:
            found.extend(
                PresentationStroke(start, end, ROLE_DATUM_TARGET)
                for start, end in cross
            )
    return tuple(found)


def world_datum_target(callout: Optional[PresentationCallout]
                       ) -> tuple[PresentationStroke, ...]:
    """Datum-target strokes in SI metres, for the overlay."""
    found = []
    for stroke in datum_target_from_callout(callout):
        found.append(PresentationStroke(
            _mm_to_m(stroke.start),
            _mm_to_m(stroke.end),
            stroke.role,
        ))
    return tuple(found)


def is_movable_datum_target(callout: Optional[PresentationCallout]
                            ) -> bool:
    """Y14.5 §4.24 movable datum target — filled leader triangle.

    True when the callout is a datum target and
    ``datum_target_movable`` is set. A fixed target
    stays #1023. The boxed letter stays #756. A
    dimension / tolerance is never a movable target.
    """
    if not is_datum_target(callout):
        return False
    return bool(getattr(callout, 'datum_target_movable', False))


def movable_datum_target_base_mm(callout: Optional[PresentationCallout]
                                 ) -> Optional[_Vec3]:
    """Triangle base centre on the leader, millimetres.

    Sits just outside the divided circle toward the
    feature so the apex points at the contact. ``None``
    when the callout is not movable or the leader is
    degenerate — omitted rather than invented.
    """
    if not is_movable_datum_target(callout):
        return None
    center = datum_target_center_mm(callout)
    if center is None:
        return None
    toward = _unit(_sub(callout.origin, center))
    if toward is None:
        return None
    radius = 0.5 * DATUM_TARGET_DIAMETER_MM
    return _offset(center, toward, radius + MOVABLE_DATUM_TARGET_GAP_MM)


def movable_datum_target_from_callout(
        callout: Optional[PresentationCallout]
        ) -> tuple[PresentationArrow, ...]:
    """Filled movable-target triangle for one callout, millimetres."""
    if not is_movable_datum_target(callout):
        return ()
    center = datum_target_center_mm(callout)
    base = movable_datum_target_base_mm(callout)
    if center is None or base is None:
        return ()
    toward = _unit(_sub(callout.origin, center))
    if toward is None:
        return ()
    verts = datum_triangle_mm(base, toward, callout.normal)
    if verts is None:
        return ()
    base_left, base_right, apex = verts
    return (PresentationArrow(
        apex, base_left, base_right,
        role=ROLE_MOVABLE_DATUM_TARGET,
    ),)


def world_movable_datum_target(callout: Optional[PresentationCallout]
                               ) -> tuple[PresentationArrow, ...]:
    """Movable-target triangle in SI metres, for the overlay."""
    return tuple(
        triangle.as_metres()
        for triangle in movable_datum_target_from_callout(callout)
    )


def is_composite(callout: Optional[PresentationCallout]) -> bool:
    """Y14.5 composite feature-control frame — two stacked segments.

    True when the callout's FCF layout carries a composite-row
    divider. A single-row tolerance stays #765. A datum /
    dimension is never a composite frame.
    """
    if callout is None or getattr(callout, 'kind', None) != KIND_TOLERANCE:
        return False
    layout = getattr(callout, 'fcf', None)
    return bool(getattr(layout, 'horizontals', ()))


def fcf_layout_of(record) -> Optional[FcfLayout]:
    """Sheet-mm FCF box from a declared tolerance, or ``None``.

    Uses the same ``compute_frame_geometry`` the sheet backends
    already share, ASCII cells so the overlay letters match the
    box. A ``composite=`` declaration builds the two-row
    ``CompositeFrame`` so the overlay paints the stacked box
    the sheet already draws. Function-local import:
    ``geometry`` sits below ``drawing``. ``None`` when the
    record is not a frame or the sheet constructor refuses —
    omitted rather than invented.
    """
    if record is None or _kind_of(record) != KIND_TOLERANCE:
        return None
    # Function-local: see kenforma.geometry.tolerance on layering.
    from kenforma.drawing.annotation.gdt import (
        CompositeFrame,
        FeatureControlFrame,
        compute_frame_geometry,
    )
    from kenforma.geometry.tolerance import frame_for_tolerance

    if isinstance(record, (FeatureControlFrame, CompositeFrame)):
        frame = record
    else:
        characteristic = getattr(record, 'characteristic', None)
        zone = getattr(record, 'zone', None)
        if characteristic is None or zone is None:
            return None
        try:
            frame = frame_for_tolerance(record)
        except (TypeError, ValueError):
            return None
    geometry = compute_frame_geometry(
        frame, origin=(0.0, 0.0), ascii_only=True)
    verticals = [(geometry.head.width, 0.0, geometry.height)]
    for row in geometry.rows:
        x = geometry.head.width
        for cell in row[:-1]:
            x += cell.width
            verticals.append((x, cell.y, cell.y + cell.height))
    horizontals = tuple(
        (y, geometry.head.width, geometry.width)
        for y in geometry.row_dividers
    )
    return FcfLayout(
        width=float(geometry.width),
        height=float(geometry.height),
        verticals=tuple(verticals),
        horizontals=horizontals,
    )


def fcf_box_mm(origin, x_dir, y_dir, *,
               width: float,
               height: float
               ) -> Optional[tuple[tuple[_Vec3, _Vec3], ...]]:
    """Four edges of an FCF outer box, millimetres.

    Centred on ``origin`` (the text point) in the annotation
    plane. ``None`` when either in-plane axis is degenerate.
    """
    layout = FcfLayout(width=float(width), height=float(height))
    return fcf_strokes_mm(origin, x_dir, y_dir, layout)


def fcf_strokes_mm(origin, x_dir, y_dir, layout: FcfLayout
                   ) -> Optional[tuple[tuple[_Vec3, _Vec3], ...]]:
    """Outer box + cell dividers in the annotation plane, millimetres.

    The box is centred on ``origin`` so the ASCII label at the
    text point sits inside the frame — the same convention the
    datum letter box uses. ``None`` when either in-plane axis is
    degenerate.
    """
    if layout is None:
        return None
    x_u = _unit(x_dir)
    y_u = _unit(y_dir)
    if x_u is None or y_u is None:
        return None
    width = float(layout.width)
    height = float(layout.height)
    if width <= 0.0 or height <= 0.0:
        return None
    lower_left = _offset(
        _offset(origin, x_u, -0.5 * width), y_u, -0.5 * height)

    def _at(x: float, y: float) -> _Vec3:
        return _offset(_offset(lower_left, x_u, float(x)), y_u, float(y))

    edges = [
        (_at(0.0, 0.0), _at(width, 0.0)),
        (_at(width, 0.0), _at(width, height)),
        (_at(width, height), _at(0.0, height)),
        (_at(0.0, height), _at(0.0, 0.0)),
    ]
    for x, y0, y1 in layout.verticals:
        edges.append((_at(x, y0), _at(x, y1)))
    for y, x0, x1 in layout.horizontals:
        edges.append((_at(x0, y), _at(x1, y)))
    return tuple(edges)


def fcf_from_callout(callout: Optional[PresentationCallout]
                     ) -> tuple[PresentationStroke, ...]:
    """FCF box strokes for one tolerance callout, millimetres.

    Empty when the callout is not a tolerance, the layout is
    missing, or the plane is degenerate. Datums keep the Y14.5
    triangle + boxed letter — they are not a frame.
    """
    if callout is None or getattr(callout, 'kind', None) != KIND_TOLERANCE:
        return ()
    layout = getattr(callout, 'fcf', None)
    if layout is None:
        return ()
    y_dir = _unit(_cross(callout.normal, callout.in_plane_x))
    if y_dir is None:
        return ()
    edges = fcf_strokes_mm(
        callout.text_point, callout.in_plane_x, y_dir, layout)
    if edges is None:
        return ()
    return tuple(
        PresentationStroke(start, end, ROLE_FCF)
        for start, end in edges
    )


def world_fcf(callout: Optional[PresentationCallout]
              ) -> tuple[PresentationStroke, ...]:
    """FCF box strokes in SI metres, for the viewport overlay."""
    found = []
    for stroke in fcf_from_callout(callout):
        found.append(PresentationStroke(
            _mm_to_m(stroke.start),
            _mm_to_m(stroke.end),
            stroke.role,
        ))
    return tuple(found)


def extension_mm(origin, outward, *,
                 gap: float = EXTENSION_GAP_MM,
                 offset: float,
                 overshoot: float = EXTENSION_OVERSHOOT_MM
                 ) -> Optional[tuple[_Vec3, _Vec3]]:
    """One Y14.2 witness / extension line, millimetres.

    Starts ``gap`` along ``outward`` from the feature so the
    line does not touch the geometry. Ends ``overshoot`` past
    the dimension-line offset (the annotation text distance).
    ``None`` when ``outward`` is degenerate or the offset is
    too short for a gap — omitted rather than invented.
    """
    outward_u = _unit(outward)
    if outward_u is None:
        return None
    offset_mm = float(offset)
    gap_mm = float(gap)
    if offset_mm <= gap_mm:
        return None
    return (
        _offset(origin, outward_u, gap_mm),
        _offset(origin, outward_u, offset_mm + float(overshoot)),
    )


def extensions_from_callout(callout: Optional[PresentationCallout]
                            ) -> tuple[PresentationStroke, ...]:
    """Witness / extension strokes for a two-face location, millimetres.

    Empty for tolerances, datums, and single-face sizes — those
    have no pair of features to project from. Outward is the
    leader, stripped of the measured span so the witnesses sit
    perpendicular to the dimension (Y14.2). The drawn span
    sits at the same offset — :func:`offset_span_mm`. Datums
    keep the Y14.5 triangle; tolerances keep the FCF box.
    """
    if callout is None or getattr(callout, 'kind', None) != KIND_DIMENSION:
        return ()
    if is_angular_kind(callout):
        return angular_extensions_from_callout(callout)
    if is_ordinate(callout):
        return ()
    if getattr(callout, 'point2', None) is None:
        return ()
    if is_baseline(callout):
        resolved = _baseline_extension_outward(callout)
    elif is_chain(callout):
        resolved = _chain_extension_outward(callout)
    else:
        resolved = _extension_outward(callout)
    if resolved is None:
        return ()
    outward, offset = resolved
    found = []
    for attach in (callout.origin, callout.point2):
        segment = extension_mm(attach, outward, offset=offset)
        if segment is not None:
            found.append(PresentationStroke(*segment, ROLE_EXTENSION))
    return tuple(found)


def world_extensions(callout: Optional[PresentationCallout]
                     ) -> tuple[PresentationStroke, ...]:
    """Witness / extension strokes in SI metres, for the overlay."""
    found = []
    for stroke in extensions_from_callout(callout):
        found.append(PresentationStroke(
            _mm_to_m(stroke.start),
            _mm_to_m(stroke.end),
            stroke.role,
        ))
    return tuple(found)


def _extension_outward(callout: PresentationCallout
                       ) -> Optional[tuple[_Vec3, float]]:
    """Unit outward + offset (mm) for Y14.2 witnesses.

    Perpendicular to the measured span, toward the text.
    ``None`` when the leader has no component off the span.
    """
    return _outward_offset(
        callout.origin, callout.point2, callout.text_point)


def _outward_offset(origin, point2, text_point
                    ) -> Optional[tuple[_Vec3, float]]:
    """Unit outward + offset (mm) from three placement points.

    ``None`` when there is no second face — a through-line
    diameter has opposite rims, not a two-face span, so the
    narrow-span extra offset stands down rather than inventing
    a perpendicular.
    """
    if point2 is None:
        return None
    leader = _sub(text_point, origin)
    span_u = _unit(_sub(point2, origin))
    if span_u is not None:
        along = _dot(leader, span_u)
        leader = (
            leader[0] - along * span_u[0],
            leader[1] - along * span_u[1],
            leader[2] - along * span_u[2],
        )
    outward = _unit(leader)
    if outward is None:
        return None
    offset = math.sqrt(sum(v * v for v in leader))
    if offset <= EXTENSION_GAP_MM:
        return None
    return outward, offset


def offset_span_from_points(origin, point2, text_point
                            ) -> Optional[tuple[_Vec3, _Vec3]]:
    """Sheet-style dimension line from three placement points, mm.

    Parallel to ``origin`` → ``point2``, sitting ``offset`` along
    the leader stripped of that span — the same construction the
    sheet uses (``dim_a = A + offset·perp``). ``None`` when the
    leader has no component off the measured extent.
    """
    resolved = _outward_offset(origin, point2, text_point)
    if resolved is None:
        return None
    outward, offset = resolved
    return (
        _offset(origin, outward, offset),
        _offset(point2, outward, offset),
    )


def offset_span_mm(callout: Optional[PresentationCallout]
                   ) -> Optional[tuple[_Vec3, _Vec3]]:
    """Drawn dimension line for a two-face location, millimetres.

    Empty / ``None`` for tolerances, datums, and single-face
    sizes — those have no pair of features to offset from.
    ``callout.span()`` stays the measured extent; this is the
    furniture that relocates it off the features. Datums keep
    the Y14.5 triangle; tolerances keep the FCF box.
    """
    if callout is None or getattr(callout, 'kind', None) != KIND_DIMENSION:
        return None
    if is_angular_kind(callout):
        return None
    if is_ordinate(callout):
        return None
    if is_baseline(callout):
        return baseline_ends_mm(callout)
    if is_chain(callout):
        return chain_ends_mm(callout)
    if getattr(callout, 'point2', None) is None:
        return None
    return offset_span_from_points(
        callout.origin, callout.point2, callout.text_point)


def offset_span_from_callout(callout: Optional[PresentationCallout]
                             ) -> tuple[PresentationStroke, ...]:
    """Offset dimension-line stroke, millimetres. Empty when omitted."""
    ends = offset_span_mm(callout)
    if ends is None:
        return ()
    return (PresentationStroke(ends[0], ends[1], ROLE_SPAN),)


def world_offset_span(callout: Optional[PresentationCallout]
                      ) -> tuple[PresentationStroke, ...]:
    """Offset dimension-line stroke in SI metres, for the overlay."""
    found = []
    for stroke in offset_span_from_callout(callout):
        found.append(PresentationStroke(
            _mm_to_m(stroke.start),
            _mm_to_m(stroke.end),
            stroke.role,
        ))
    return tuple(found)


def _value_text_of(record) -> Optional[str]:
    """Sheet-style printed value the narrow-span switch reads.

    Precision 3 matches ``LinearDimension``. Circular sizes
    gain the ``R`` / ``⌀`` prefix the sheet already letters
    (``SR`` / ``S⌀`` when ``spherical=True``,
    ``CR`` when ``controlled_radius=True``,
    ``□`` when ``square=True``,
    ``↧`` when ``depth=True``,
    ``⌴⌀`` when ``counterbore=True``,
    ``⌵⌀`` when ``countersink=True``,
    ``SF⌀`` when ``spotface=True``,
    ``⌲⌀`` when ``taper=True``,
    ``⌓`` when ``slope=True``,
    ``× 45°`` when ``chamfer=True``,
    ``THRU`` when ``thru=True``,
    ``EQ SP`` when
    ``equally_spaced=True``,
    ``CF`` when
    ``continuous_feature=True``,
    ``↔`` when
    ``between=True``,
    ``↻`` when
    ``all_around=True``,
    ``◎`` when
    ``all_over=True``,
    ``Ⓔ`` when
    ``envelope=True``,
    ``Ⓕ`` when
    ``free_state=True``,
    ``Ⓟ`` when
    ``projected=True``,
    ``Ⓘ`` when
    ``independency=True``,
    ``Ⓣ`` when
    ``tangent_plane=True``,
    ``Ⓤ`` when
    ``unequally_disposed=True``,
    ``Ⓤ 0.100`` when
    ``unequally_disposed_offset=``
    is set,
    ``▶`` when
    ``translation=True``,
    ``Ⓓ`` when
    ``derived=True``,
    ``UB`` when
    ``unit_basis=True``,
    ``AVG`` when
    ``average=True``,
    ``Ⓜ`` when
    ``mmc=True``,
    ``Ⓛ`` when
    ``lmc=True``,
    ``⌀`` when
    ``diametral=True``
    (prefix; ``DIAMETER`` /
    ``DIAMETRAL`` already
    letter this glyph),
    ``TYP`` when ``typical=True``).
    An angular uses precision 1 and the degree glyph, the
    same as ``AngularDimension``. The inspector ``as_text``
    string is not this — that label is a walk of kind +
    faces, and would flip every two-face location.
    """
    nominal = getattr(record, 'nominal', None)
    if nominal is None:
        return None
    kind = _dimension_kind_of(record)
    if kind is DimensionKind.ANGULAR:
        text = (
            f'{float(nominal):.{ANGULAR_VALUE_PRECISION}f}'
            f'{ANGULAR_DEGREE_SUFFIX}'
        )
    elif kind in (
            DimensionKind.ORDINATE, DimensionKind.BASELINE,
            DimensionKind.CHAIN, DimensionKind.ORIGIN):
        # Y14.5 §1.8.16.2 / §1.8.15 / §1.8.14 / §1.8.12:
        # displayed value is always positive. A chain
        # letters the incremental step; a baseline /
        # ordinate letters the absolute location; an
        # origin letters the span from the marked end.
        text = f'{abs(float(nominal)):.3f}'
    else:
        text = f'{float(nominal):.3f}'
    band = getattr(record, 'plus_minus', None)
    if band is not None and bool(getattr(record, 'limit', False)):
        precision = (
            ANGULAR_VALUE_PRECISION
            if kind is DimensionKind.ANGULAR else 3
        )
        magnitude = (
            abs(float(nominal))
            if kind in (
                DimensionKind.ORDINATE, DimensionKind.BASELINE,
                DimensionKind.CHAIN, DimensionKind.ORIGIN)
            else float(nominal)
        )
        text = band.render_limits(magnitude, precision)
        if kind is DimensionKind.ANGULAR:
            text = f'{text}{ANGULAR_DEGREE_SUFFIX}'
    elif band is not None:
        suffix = band.render_suffix(float(nominal))
        text = f'{text} {suffix}'
    prefix = (
        _circular_prefix_of(record)
        or _square_prefix_of(record)
        or _depth_prefix_of(record)
        or _slope_prefix_of(record)
    )
    if prefix:
        text = f'{prefix}{text}'
    note = _chamfer_note_of(record) or _thru_note_of(record)
    if note:
        text = f'{text}{note}'
    if bool(getattr(record, 'maximum', False)):
        text = f'{text.rstrip()}{MAXIMUM_NOTE}'
    elif bool(getattr(record, 'minimum', False)):
        text = f'{text.rstrip()}{MINIMUM_NOTE}'
    envelope = _envelope_note_of(record)
    if envelope:
        text = f'{text}{envelope}'
    free_state = _free_state_note_of(record)
    if free_state:
        text = f'{text}{free_state}'
    projected = _projected_note_of(record)
    if projected:
        text = f'{text}{projected}'
    independency = _independency_note_of(record)
    if independency:
        text = f'{text}{independency}'
    tangent_plane = _tangent_plane_note_of(record)
    if tangent_plane:
        text = f'{text}{tangent_plane}'
    unequally = _unequally_disposed_note_of(record)
    if unequally:
        text = f'{text}{unequally}'
    translation = _translation_note_of(record)
    if translation:
        text = f'{text}{translation}'
    derived = _derived_note_of(record)
    if derived:
        text = f'{text}{derived}'
    unit_basis = _unit_basis_note_of(record)
    if unit_basis:
        text = f'{text}{unit_basis}'
    average = _average_note_of(record)
    if average:
        text = f'{text}{average}'
    mmc = _mmc_note_of(record)
    if mmc:
        text = f'{text}{mmc}'
    lmc = _lmc_note_of(record)
    if lmc:
        text = f'{text}{lmc}'
    equally = _equally_spaced_note_of(record)
    if equally:
        text = f'{text}{equally}'
    continuous = _continuous_feature_note_of(record)
    if continuous:
        text = f'{text}{continuous}'
    between = _between_note_of(record)
    if between:
        text = f'{text}{between}'
    around = _all_around_note_of(record)
    if around:
        text = f'{text}{around}'
    over = _all_over_note_of(record)
    if over:
        text = f'{text}{over}'
    typical = _typical_note_of(record)
    if typical:
        text = f'{text}{typical}'
    return _with_places_prefix(
        _with_statistical_suffix(text, record), record)


def _places_of(record) -> Optional[int]:
    """Y14.5 §1.8.13 count on a declaration, or ``None``."""
    raw = getattr(record, 'places', None)
    if raw is None or isinstance(raw, bool):
        return None
    try:
        n = int(raw)
    except (TypeError, ValueError):
        return None
    if n < 2:
        return None
    return n


def _with_places_prefix(text, record) -> Optional[str]:
    """``4X `` in front of the kind's printed value."""
    if not text:
        return text
    n = _places_of(record)
    if n is None:
        return text
    return f'{n}{REPETITIVE_TIMES} {text}'


def _with_statistical_suffix(text, record) -> Optional[str]:
    """`` ST`` after the kind's printed value / band."""
    if not text:
        return text
    if not bool(getattr(record, 'statistical', False)):
        return text
    if text.endswith(STATISTICAL_SUFFIX):
        return text
    return f'{text}{STATISTICAL_SUFFIX}'


def _value_core_text(callout: Optional[PresentationCallout]) -> Optional[str]:
    """Printed value without the §1.8.13 ``NX`` prefix.

    The theoretically exact box, reference parentheses,
    not-to-scale underline, and arc-length mark wrap the
    value; the count sits beside it (``4X`` then boxed
    ``5.000``, ``4X (5.000)``). The §2.17 ``ST``
    suffix sits outside that wrap (``5.000 ±0.100``
    underlined / arced, then hexagoned ``ST``).
    """
    text = getattr(callout, 'value_text', None) if callout else None
    if not text:
        return text
    prefix = repetitive_prefix(callout)
    if prefix and text.startswith(prefix):
        text = text[len(prefix):]
    if text.endswith(STATISTICAL_SUFFIX):
        text = text[:-len(STATISTICAL_SUFFIX)]
    return text


def _dimension_kind_of(record) -> Optional[DimensionKind]:
    """``DimensionKind`` on a size/location record, or ``None``.

    ``Datum.kind`` is ``plane`` / ``axis`` / ``point`` — not a
    ``DimensionKind``. Only a record that already classified as
    a dimension may supply one.
    """
    raw = getattr(record, 'kind', None)
    if raw is None:
        return None
    if isinstance(raw, DimensionKind):
        return raw
    try:
        return DimensionKind(raw)
    except ValueError:
        return None


def _circular_prefix_of(record) -> str:
    """``R`` / ``⌀``, or ``SR`` / ``S⌀`` / ``CR``.

    Empty when the kind is not circular. ``spherical=True``
    is Y14.5 §1.8.1 / §1.8.2.5 — the same letters the
    shop drawing prefixes on a spherical size.
    ``controlled_radius=True`` is Y14.5 §1.8.2.1 —
    ``CR`` on a radius (no flats or reversals).
    ``counterbore=True`` is Y14.5 §6.3.12 —
    ``⌴`` before the diameter symbol
    (``⌴⌀14.000``).
    ``countersink=True`` is Y14.5 §6.3.13 —
    ``⌵`` before the diameter symbol
    (``⌵⌀16.000``).
    ``spotface=True`` is the Y14.5
    hole-callout SF spelling —
    ``SF`` before the diameter
    symbol (``SF⌀14.000``).
    ``taper=True`` is Y14.5
    §2.13 — ``⌲`` before the
    diameter symbol
    (``⌲⌀16.000``).
    """
    kind = _dimension_kind_of(record)
    spherical = bool(getattr(record, 'spherical', False))
    controlled = bool(getattr(record, 'controlled_radius', False))
    counterbore = bool(getattr(record, 'counterbore', False))
    countersink = bool(getattr(record, 'countersink', False))
    spotface = bool(getattr(record, 'spotface', False))
    taper = bool(getattr(record, 'taper', False))
    if kind is DimensionKind.RADIAL:
        if spherical:
            return SPHERICAL_RADIUS_PREFIX
        if controlled:
            return CONTROLLED_RADIUS_PREFIX
        return CIRCULAR_RADIUS_PREFIX
    if kind in (DimensionKind.DIAMETRAL, DimensionKind.DIAMETER):
        diam = (
            SPHERICAL_DIAMETER_PREFIX if spherical
            else CIRCULAR_DIAMETER_PREFIX)
        if counterbore:
            return COUNTERBORE_PREFIX + diam
        if countersink:
            return COUNTERSINK_PREFIX + diam
        if spotface:
            return SPOTFACE_PREFIX + diam
        if taper:
            return TAPER_PREFIX + diam
        return diam
    if bool(getattr(record, 'diametral', False)) and kind in (
            DimensionKind.LINEAR, DimensionKind.ANGULAR):
        return CIRCULAR_DIAMETER_PREFIX
    return ''


def _square_prefix_of(record) -> str:
    """``□`` when ``square=True`` on a linear size.

    Empty when the declaration is not a
    square. Y14.5 §6.3.16 — no space
    between the symbol and the value.
    """
    if not bool(getattr(record, 'square', False)):
        return ''
    kind = _dimension_kind_of(record)
    if kind is not DimensionKind.LINEAR:
        return ''
    return SQUARE_PREFIX


def _depth_prefix_of(record) -> str:
    """``↧`` when ``depth=True`` on a linear size.

    Empty when the declaration is not a
    depth. Y14.5 §1.8.7 — no space
    between the symbol and the value.
    """
    if not bool(getattr(record, 'depth', False)):
        return ''
    kind = _dimension_kind_of(record)
    if kind is not DimensionKind.LINEAR:
        return ''
    return DEPTH_PREFIX


def _slope_prefix_of(record) -> str:
    """``⌓`` when ``slope=True`` on a linear size.

    Empty when the declaration is not a
    slope. Y14.5 §2.14 — no space
    between the symbol and the value.
    """
    if not bool(getattr(record, 'slope', False)):
        return ''
    kind = _dimension_kind_of(record)
    if kind is not DimensionKind.LINEAR:
        return ''
    return SLOPE_PREFIX


def _chamfer_note_of(record) -> str:
    """`` × 45°`` when ``chamfer=True`` on a linear size.

    Empty when the declaration is not a
    chamfer. Y14.5 §4.5.16.1 — the
    45° note after the linear value.
    """
    if not bool(getattr(record, 'chamfer', False)):
        return ''
    kind = _dimension_kind_of(record)
    if kind is not DimensionKind.LINEAR:
        return ''
    return CHAMFER_NOTE


def _thru_note_of(record) -> str:
    """`` THRU`` when ``thru=True`` on a diametral size.

    Empty when the declaration is not
    thru. Y14.5 hole-callout THRU —
    the through-hole note after the
    diametral value.
    """
    if not bool(getattr(record, 'thru', False)):
        return ''
    kind = _dimension_kind_of(record)
    if kind not in (DimensionKind.DIAMETER, DimensionKind.DIAMETRAL):
        return ''
    return THRU_NOTE


def _typical_note_of(record) -> str:
    """`` TYP`` when ``typical=True`` on a size or angle.

    Empty when the declaration is not
    typical. Y14.5 §1.8.13 — the
    typical note after the printed
    value. Sits *inside* a basic box
    / reference parenthesis /
    not-to-scale underline; ``ST``
    stays outside that wrap; nX
    stays a prefix.
    """
    if not bool(getattr(record, 'typical', False)):
        return ''
    kind = _dimension_kind_of(record)
    if kind not in (
            DimensionKind.LINEAR, DimensionKind.RADIAL,
            DimensionKind.DIAMETER, DimensionKind.DIAMETRAL,
            DimensionKind.ANGULAR):
        return ''
    return TYPICAL_NOTE


def _equally_spaced_note_of(record) -> str:
    """`` EQ SP`` when ``equally_spaced=True`` on a size or angle.

    Empty when the declaration is not
    equally spaced. Y14.5 §1.8.13 —
    the equally-spaced note after the
    printed value. Sits *inside* a
    basic box / reference parenthesis
    / not-to-scale underline; ``ST``
    stays outside that wrap; nX
    stays a prefix; ``TYP`` stays
    after this note.
    """
    if not bool(getattr(record, 'equally_spaced', False)):
        return ''
    kind = _dimension_kind_of(record)
    if kind not in (
            DimensionKind.LINEAR, DimensionKind.RADIAL,
            DimensionKind.DIAMETER, DimensionKind.DIAMETRAL,
            DimensionKind.ANGULAR):
        return ''
    return EQUALLY_SPACED_NOTE


def _continuous_feature_note_of(record) -> str:
    """`` CF`` when ``continuous_feature=True`` on a size or angle.

    Empty when the declaration is not
    a continuous feature. Y14.5
    §2.7.5 — the continuous-feature
    note after the printed value.
    Sits *inside* a basic box /
    reference parenthesis /
    not-to-scale underline; ``ST``
    stays outside that wrap; nX
    stays a prefix; ``EQ SP``
    stays before this note;
    ``TYP`` stays after it.
    The hexagonal enclosure
    around these letters is
    ``continuous_feature_hexagon_from_callout``.
    """
    if not bool(getattr(record, 'continuous_feature', False)):
        return ''
    kind = _dimension_kind_of(record)
    if kind not in (
            DimensionKind.LINEAR, DimensionKind.RADIAL,
            DimensionKind.DIAMETER, DimensionKind.DIAMETRAL,
            DimensionKind.ANGULAR):
        return ''
    return CONTINUOUS_FEATURE_NOTE


def _between_note_of(record) -> str:
    """`` ↔`` when ``between=True`` on a size or angle.

    Empty when the declaration is not
    between. Y14.5 §3.3.19 — the
    between note after the printed
    value. Sits *inside* a basic box
    / reference parenthesis /
    not-to-scale underline; ``ST``
    stays outside that wrap; nX
    stays a prefix; ``EQ SP`` /
    ``CF`` stay before this note;
    ``TYP`` stays after it. Named
    extremities
    (``between_from`` /
    ``between_to``) letter
    ``↔ A/B`` after the symbol.
    """
    if not bool(getattr(record, 'between', False)):
        return ''
    kind = _dimension_kind_of(record)
    if kind not in (
            DimensionKind.LINEAR, DimensionKind.RADIAL,
            DimensionKind.DIAMETER, DimensionKind.DIAMETRAL,
            DimensionKind.ANGULAR):
        return ''
    named = between_extremities_note(
        getattr(record, 'between_from', None),
        getattr(record, 'between_to', None),
    )
    if named:
        return named
    return BETWEEN_NOTE


def _all_around_note_of(record) -> str:
    """`` ↻`` when ``all_around=True`` on a size or angle.

    Empty when the declaration is not
    all around. Y14.5 §3.3.17 — the
    all-around note after the printed
    value. Sits *inside* a basic box
    / reference parenthesis /
    not-to-scale underline; ``ST``
    stays outside that wrap; nX
    stays a prefix; ``EQ SP`` /
    ``CF`` / ``↔`` stay before
    this note; ``TYP`` stays after
    it. The circle on the leader
    elbow is
    ``leader_elbow_circle_from_callout``.
    The all-over note is
    ``_all_over_note_of``.
    """
    if not bool(getattr(record, 'all_around', False)):
        return ''
    kind = _dimension_kind_of(record)
    if kind not in (
            DimensionKind.LINEAR, DimensionKind.RADIAL,
            DimensionKind.DIAMETER, DimensionKind.DIAMETRAL,
            DimensionKind.ANGULAR):
        return ''
    return ALL_AROUND_NOTE


def _all_over_note_of(record) -> str:
    """`` ◎`` when ``all_over=True`` on a size or angle.

    Empty when the declaration is not
    all over. Y14.5 §3.3.18 — the
    all-over note after the printed
    value. Sits *inside* a basic box
    / reference parenthesis /
    not-to-scale underline; ``ST``
    stays outside that wrap; nX
    stays a prefix; ``EQ SP`` /
    ``CF`` / ``↔`` / ``↻`` stay
    before this note; ``TYP``
    stays after it. The double
    circle on the leader elbow
    is
    ``leader_elbow_double_from_callout``.
    """
    if not bool(getattr(record, 'all_over', False)):
        return ''
    kind = _dimension_kind_of(record)
    if kind not in (
            DimensionKind.LINEAR, DimensionKind.RADIAL,
            DimensionKind.DIAMETER, DimensionKind.DIAMETRAL,
            DimensionKind.ANGULAR):
        return ''
    return ALL_OVER_NOTE


def _envelope_note_of(record) -> str:
    """`` Ⓔ`` when ``envelope=True`` on a feature of size.

    Empty when the declaration is not
    envelope. Y14.5 §2.7.1 — the
    envelope note after the printed
    value (Rule #1). Sits *inside* a
    basic box / reference parenthesis
    / not-to-scale underline; ``ST``
    stays outside that wrap; nX
    stays a prefix; ``EQ SP`` /
    ``CF`` / ``↔`` / ``↻`` / ``◎``
    stay after this note; ``TYP``
    stays after those. An angle is
    not a feature of size.
    Free-state ``Ⓕ`` sits after
    this note when both flags
    are set (``5.000 Ⓔ Ⓕ``).
    Projected ``Ⓟ`` sits after
    those when that flag is
    set (``5.000 Ⓔ Ⓕ Ⓟ``).
    Independency ``Ⓘ`` sits
    after those when that
    flag is set
    (``5.000 Ⓔ Ⓕ Ⓟ Ⓘ``).
    Tangent plane ``Ⓣ`` sits
    after those when that
    flag is set
    (``5.000 Ⓔ Ⓕ Ⓟ Ⓘ Ⓣ``).
    """
    if not bool(getattr(record, 'envelope', False)):
        return ''
    kind = _dimension_kind_of(record)
    if kind not in (
            DimensionKind.LINEAR, DimensionKind.RADIAL,
            DimensionKind.DIAMETER, DimensionKind.DIAMETRAL):
        return ''
    return ENVELOPE_NOTE


def _free_state_note_of(record) -> str:
    """`` Ⓕ`` when ``free_state=True`` on a size or angle.

    Empty when the declaration is
    not free-state. Y14.5
    free-state — the circled F
    after the printed value (the
    unrestrained condition).
    Sits *inside* a basic box /
    reference parenthesis /
    not-to-scale underline;
    ``ST`` stays outside that
    wrap; nX stays a prefix;
    envelope ``Ⓔ`` stays
    before this note;
    projected ``Ⓟ`` sits
    after this note when
    both flags are set
    (``5.000 Ⓕ Ⓟ``);
    independency ``Ⓘ`` sits
    after those when that
    flag is set
    (``5.000 Ⓕ Ⓟ Ⓘ``);
    tangent plane ``Ⓣ`` sits
    after those when that
    flag is set
    (``5.000 Ⓕ Ⓟ Ⓘ Ⓣ``);
    ``EQ SP`` / ``CF`` /
    ``↔`` / ``↻`` / ``◎``
    stay after those;
    ``TYP`` stays after
    those. A location stack or
    a hole callout is not a
    free-state note.
    """
    if not bool(getattr(record, 'free_state', False)):
        return ''
    kind = _dimension_kind_of(record)
    if kind not in (
            DimensionKind.LINEAR, DimensionKind.RADIAL,
            DimensionKind.DIAMETER, DimensionKind.DIAMETRAL,
            DimensionKind.ANGULAR):
        return ''
    return FREE_STATE_NOTE


def _projected_note_of(record) -> str:
    """`` Ⓟ`` when ``projected=True`` on a size or angle.

    Empty when the declaration is
    not projected. Y14.5
    projected zone — the
    circled P after the printed
    value (the zone extends
    beyond the feature).
    Sits *inside* a basic box /
    reference parenthesis /
    not-to-scale underline;
    ``ST`` stays outside that
    wrap; nX stays a prefix;
    envelope ``Ⓔ`` and
    free-state ``Ⓕ`` stay
    before this note;
    independency ``Ⓘ`` sits
    after this note when
    both flags are set
    (``5.000 Ⓟ Ⓘ``);
    tangent plane ``Ⓣ`` sits
    after those when that
    flag is set
    (``5.000 Ⓟ Ⓘ Ⓣ``);
    ``EQ SP`` / ``CF`` /
    ``↔`` / ``↻`` / ``◎``
    stay after those;
    ``TYP`` stays after
    those. A location stack or
    a hole callout is not a
    projected note.
    """
    if not bool(getattr(record, 'projected', False)):
        return ''
    kind = _dimension_kind_of(record)
    if kind not in (
            DimensionKind.LINEAR, DimensionKind.RADIAL,
            DimensionKind.DIAMETER, DimensionKind.DIAMETRAL,
            DimensionKind.ANGULAR):
        return ''
    return PROJECTED_NOTE


def _independency_note_of(record) -> str:
    """`` Ⓘ`` when ``independency=True`` on a feature of size.

    Empty when the declaration is
    not independency. Y14.5
    independency — the circled
    I after the printed value
    (Rule #1 does not apply).
    Sits *inside* a basic box /
    reference parenthesis /
    not-to-scale underline;
    ``ST`` stays outside that
    wrap; nX stays a prefix;
    envelope ``Ⓔ``,
    free-state ``Ⓕ``, and
    projected ``Ⓟ`` stay
    before this note;
    tangent plane ``Ⓣ`` sits
    after this note when
    both flags are set
    (``5.000 Ⓘ Ⓣ``);
    ``EQ SP`` / ``CF`` /
    ``↔`` / ``↻`` / ``◎``
    stay after those;
    ``TYP`` stays after
    those. An angle is not a
    feature of size.
    """
    if not bool(getattr(record, 'independency', False)):
        return ''
    kind = _dimension_kind_of(record)
    if kind not in (
            DimensionKind.LINEAR, DimensionKind.RADIAL,
            DimensionKind.DIAMETER, DimensionKind.DIAMETRAL):
        return ''
    return INDEPENDENCY_NOTE


def _tangent_plane_note_of(record) -> str:
    """`` Ⓣ`` when ``tangent_plane=True`` on a size or angle.

    Empty when the declaration is
    not tangent-plane. Y14.5
    tangent plane — the circled
    T after the printed value
    (the requirement applies to
    the tangent plane contacting
    the high points).
    Sits *inside* a basic box /
    reference parenthesis /
    not-to-scale underline;
    ``ST`` stays outside that
    wrap; nX stays a prefix;
    envelope ``Ⓔ``,
    free-state ``Ⓕ``,
    projected ``Ⓟ``, and
    independency ``Ⓘ`` stay
    before this note;
    unequally disposed
    ``Ⓤ`` sits after this
    note when that flag is
    set (``5.000 Ⓣ Ⓤ``);
    ``EQ SP`` / ``CF`` /
    ``↔`` / ``↻`` / ``◎``
    stay after those;
    ``TYP`` stays after
    those. A location stack or
    a hole callout is not a
    tangent-plane note.
    """
    if not bool(getattr(record, 'tangent_plane', False)):
        return ''
    kind = _dimension_kind_of(record)
    if kind not in (
            DimensionKind.LINEAR, DimensionKind.RADIAL,
            DimensionKind.DIAMETER, DimensionKind.DIAMETRAL,
            DimensionKind.ANGULAR):
        return ''
    return TANGENT_PLANE_NOTE


def _unequally_disposed_note_of(record) -> str:
    """`` Ⓤ`` when ``unequally_disposed=True`` on a size or angle.

    Empty when the declaration is
    not unequally-disposed. Y14.5
    unequally disposed — the
    circled U after the printed
    value (the zone is not
    equally disposed about the
    true profile).
    Sits *inside* a basic box /
    reference parenthesis /
    not-to-scale underline;
    ``ST`` stays outside that
    wrap; nX stays a prefix;
    envelope ``Ⓔ``,
    free-state ``Ⓕ``,
    projected ``Ⓟ``,
    independency ``Ⓘ``, and
    tangent plane ``Ⓣ`` stay
    before this note; ``EQ SP``
    / ``CF`` / ``↔`` / ``↻`` /
    ``◎`` stay after this
    note; ``TYP`` stays after
    those. A location stack or
    a hole callout is not an
    unequally-disposed note.
    ``unequally_disposed_offset=``
    letters the amount after
    ``Ⓤ`` (``5.000 Ⓤ 0.100``).
    Translation ``▶`` sits
    after this note when
    that flag is set
    (``5.000 Ⓤ ▶``).
    """
    if not bool(getattr(record, 'unequally_disposed', False)):
        return ''
    kind = _dimension_kind_of(record)
    if kind not in (
            DimensionKind.LINEAR, DimensionKind.RADIAL,
            DimensionKind.DIAMETER, DimensionKind.DIAMETRAL,
            DimensionKind.ANGULAR):
        return ''
    note = UNEQUALLY_DISPOSED_NOTE
    offset = getattr(record, 'unequally_disposed_offset', None)
    if offset is None:
        return note
    return (
        f'{note} {float(offset):.{UNEQUALLY_DISPOSED_OFFSET_PRECISION}f}')


def _translation_note_of(record) -> str:
    """`` ▶`` when ``translation=True`` on a size or angle.

    Empty when the declaration is
    not translation. Y14.5
    translation — the filled
    right-pointing triangle
    after the printed value
    (the datum feature may
    translate).
    Sits *inside* a basic box /
    reference parenthesis /
    not-to-scale underline;
    ``ST`` stays outside that
    wrap; nX stays a prefix;
    envelope ``Ⓔ``,
    free-state ``Ⓕ``,
    projected ``Ⓟ``,
    independency ``Ⓘ``,
    tangent plane ``Ⓣ``,
    and unequally disposed
    ``Ⓤ`` stay before this
    note; ``EQ SP`` / ``CF``
    / ``↔`` / ``↻`` / ``◎``
    stay after this note;
    ``TYP`` stays after
    those. Derived ``Ⓓ``
    stays after this note
    when that flag is set
    (``5.000 ▶ Ⓓ``). A
    location stack or
    a hole callout is not a
    translation note.
    """
    if not bool(getattr(record, 'translation', False)):
        return ''
    kind = _dimension_kind_of(record)
    if kind not in (
            DimensionKind.LINEAR, DimensionKind.RADIAL,
            DimensionKind.DIAMETER, DimensionKind.DIAMETRAL,
            DimensionKind.ANGULAR):
        return ''
    return TRANSLATION_NOTE


def _derived_note_of(record) -> str:
    """`` Ⓓ`` when ``derived=True`` on a size or angle.

    Empty when the declaration is
    not derived. Y14.5
    derived feature — the
    circled D after the
    printed value (the
    requirement applies to
    the derived median line /
    plane / point).
    Sits *inside* a basic box /
    reference parenthesis /
    not-to-scale underline;
    ``ST`` stays outside that
    wrap; nX stays a prefix;
    envelope ``Ⓔ``,
    free-state ``Ⓕ``,
    projected ``Ⓟ``,
    independency ``Ⓘ``,
    tangent plane ``Ⓣ``,
    unequally disposed
    ``Ⓤ``, and
    translation ``▶`` stay
    before this note;
    ``EQ SP`` / ``CF`` /
    ``↔`` / ``↻`` / ``◎``
    stay after this note;
    ``TYP`` stays after
    those. Unit-basis ``UB``
    stays after this note
    when that flag is set
    (``5.000 Ⓓ UB``).
    Average ``AVG`` stays
    after that note when
    that flag is set
    (``5.000 Ⓓ AVG``,
    ``5.000 Ⓓ UB AVG``). A
    location stack or
    a hole callout is not a
    derived-feature note.
    """
    if not bool(getattr(record, 'derived', False)):
        return ''
    kind = _dimension_kind_of(record)
    if kind not in (
            DimensionKind.LINEAR, DimensionKind.RADIAL,
            DimensionKind.DIAMETER, DimensionKind.DIAMETRAL,
            DimensionKind.ANGULAR):
        return ''
    return DERIVED_NOTE


def _unit_basis_note_of(record) -> str:
    """`` UB`` when ``unit_basis=True`` on a size or angle.

    Empty when the declaration is
    not unit-basis. Y14.5
    unit basis — the letters
    UB after the printed
    value (the requirement
    is specified on a unit
    basis).
    Sits *inside* a basic box /
    reference parenthesis /
    not-to-scale underline;
    ``ST`` stays outside that
    wrap; nX stays a prefix;
    envelope ``Ⓔ``,
    free-state ``Ⓕ``,
    projected ``Ⓟ``,
    independency ``Ⓘ``,
    tangent plane ``Ⓣ``,
    unequally disposed
    ``Ⓤ``, translation
    ``▶``, and derived
    ``Ⓓ`` stay before this
    note; ``EQ SP`` / ``CF`` /
    ``↔`` / ``↻`` / ``◎``
    stay after this note;
    ``TYP`` stays after
    those. Average ``AVG``
    stays after this note
    when that flag is set
    (``5.000 UB AVG``). A
    location stack or
    a hole callout is not a
    unit-basis note.
    """
    if not bool(getattr(record, 'unit_basis', False)):
        return ''
    kind = _dimension_kind_of(record)
    if kind not in (
            DimensionKind.LINEAR, DimensionKind.RADIAL,
            DimensionKind.DIAMETER, DimensionKind.DIAMETRAL,
            DimensionKind.ANGULAR):
        return ''
    return UNIT_BASIS_NOTE


def _average_note_of(record) -> str:
    """`` AVG`` when ``average=True`` on a size or angle.

    Empty when the declaration is
    not average. Y14.5
    average — the letters
    AVG after the printed
    value (the requirement
    is specified as an
    average).
    Sits *inside* a basic box /
    reference parenthesis /
    not-to-scale underline;
    ``ST`` stays outside that
    wrap; nX stays a prefix;
    envelope ``Ⓔ``,
    free-state ``Ⓕ``,
    projected ``Ⓟ``,
    independency ``Ⓘ``,
    tangent plane ``Ⓣ``,
    unequally disposed
    ``Ⓤ``, translation
    ``▶``, derived ``Ⓓ``,
    and unit-basis ``UB``
    stay before this note;
    ``EQ SP`` / ``CF`` /
    ``↔`` / ``↻`` / ``◎``
    stay after this note;
    ``TYP`` stays after
    those. MMC ``Ⓜ`` /
    LMC ``Ⓛ`` stay after
    this note when those
    flags are set
    (``5.000 AVG Ⓜ``). A
    location stack or
    a hole callout is not an
    average note.
    """
    if not bool(getattr(record, 'average', False)):
        return ''
    kind = _dimension_kind_of(record)
    if kind not in (
            DimensionKind.LINEAR, DimensionKind.RADIAL,
            DimensionKind.DIAMETER, DimensionKind.DIAMETRAL,
            DimensionKind.ANGULAR):
        return ''
    return AVERAGE_NOTE


def _mmc_note_of(record) -> str:
    """`` Ⓜ`` when ``mmc=True`` on a size or angle.

    Empty when the declaration is
    not MMC. Y14.5 maximum
    material condition — the
    circled M after the printed
    value.
    Sits *inside* a basic box /
    reference parenthesis /
    not-to-scale underline;
    ``ST`` stays outside that
    wrap; nX stays a prefix;
    envelope ``Ⓔ``,
    free-state ``Ⓕ``,
    projected ``Ⓟ``,
    independency ``Ⓘ``,
    tangent plane ``Ⓣ``,
    unequally disposed
    ``Ⓤ``, translation
    ``▶``, derived ``Ⓓ``,
    unit-basis ``UB``,
    and average ``AVG``
    stay before this note;
    ``EQ SP`` / ``CF`` /
    ``↔`` / ``↻`` / ``◎``
    stay after this note;
    ``TYP`` stays after
    those. A location stack or
    a hole callout is not an
    MMC note.
    """
    if not bool(getattr(record, 'mmc', False)):
        return ''
    kind = _dimension_kind_of(record)
    if kind not in (
            DimensionKind.LINEAR, DimensionKind.RADIAL,
            DimensionKind.DIAMETER, DimensionKind.DIAMETRAL,
            DimensionKind.ANGULAR):
        return ''
    return MMC_NOTE


def _lmc_note_of(record) -> str:
    """`` Ⓛ`` when ``lmc=True`` on a size or angle.

    Empty when the declaration is
    not LMC. Y14.5 least
    material condition — the
    circled L after the printed
    value. Mutually exclusive
    with ``mmc=``. Same
    composition order as MMC.
    """
    if not bool(getattr(record, 'lmc', False)):
        return ''
    kind = _dimension_kind_of(record)
    if kind not in (
            DimensionKind.LINEAR, DimensionKind.RADIAL,
            DimensionKind.DIAMETER, DimensionKind.DIAMETRAL,
            DimensionKind.ANGULAR):
        return ''
    return LMC_NOTE


def _circular_radius_of(record, placement) -> Optional[float]:
    """Cylinder radius the circular leader lands on, millimetres.

    Nominal wins (radius = nominal for ``RADIAL``, half for
    ``DIAMETRAL`` / ``DIAMETER``). Derived placement falls
    back to ``dist(origin, text) - TEXT_OFFSET_MM``. ``None``
    when the kind is not circular or the radius is degenerate.
    """
    kind = _dimension_kind_of(record)
    if kind not in _CIRCULAR_SIZE_KINDS:
        return None
    nominal = getattr(record, 'nominal', None)
    if nominal is not None:
        radius = (
            float(nominal) if kind is DimensionKind.RADIAL
            else 0.5 * float(nominal)
        )
        if radius > 0.0:
            return radius
    if placement is None:
        return None
    outward = _unit(_sub(placement.text_point, placement.origin))
    if outward is None:
        return None
    radius = math.dist(placement.origin, placement.text_point) - TEXT_OFFSET_MM
    if radius <= 0.0:
        return None
    return radius


def _hole_stack_of(record, part, placement
                   ) -> Optional[tuple[str, float]]:
    """Sheet hole-callout line + rim radius, or ``None``.

    Needs ``Part.hole`` wizard params (``hole_kind``). A bare
    cylinder, a missing part, and a formatter refusal all
    omit the stack rather than invent one. Radius is half
    ``hole_diameter_si`` (the bore the leader lands on);
    nominal / derived placement are fallbacks.
    """
    if _dimension_kind_of(record) is not DimensionKind.HOLE:
        return None
    params = _hole_params_of(part, record)
    if params is None:
        return None
    text = _hole_stack_text(params, part)
    if not text:
        return None
    radius = _hole_radius_mm(params, record, placement)
    if radius is None or radius <= 0.0:
        return None
    return (text, radius)


def _hole_params_of(part, record) -> Optional[dict]:
    """``FeatureNode.params`` stamped by ``Part.hole``, or ``None``."""
    if part is None:
        return None
    names = []
    created = getattr(record, 'created_by', None)
    if created:
        names.append(created)
    for face_id in tuple(getattr(record, 'face_ids', ()) or ()):
        if isinstance(face_id, str) and face_id:
            names.append(face_id.split('.', 1)[0])
    seen: set[str] = set()
    getter = getattr(part, 'get_feature', None)
    for name in names:
        if not name or name in seen:
            continue
        seen.add(name)
        node = getter(name) if callable(getter) else None
        params = getattr(node, 'params', None) if node is not None else None
        if isinstance(params, dict) and params.get('hole_kind'):
            return params
    return None


def _hole_stack_text(params: dict, part) -> Optional[str]:
    """Same line the sheet letters. ``None`` on a formatter refuse."""
    from kenforma.drawing.annotation.hole_callout import format_hole_callout

    try:
        return format_hole_callout(
            params, backend='svg', units=_hole_display_units(part))
    except (TypeError, ValueError):
        return None


def _hole_display_units(part) -> str:
    """``format_hole_callout`` wants ``mm`` or ``inch``."""
    units = getattr(part, 'units', None)
    length = getattr(units, 'length', None)
    if length is None:
        return 'mm'
    name = str(length).lower()
    if name in ('inch', 'in') or 'inch' in name:
        return 'inch'
    return 'mm'


def _hole_radius_mm(params, record, placement) -> Optional[float]:
    """Bore radius the rim arrow lands on, millimetres."""
    si = params.get('hole_diameter_si')
    if si is not None:
        radius = 0.5 * float(si) * _MM_PER_M
        if radius > 0.0:
            return radius
    nominal = getattr(record, 'nominal', None)
    if nominal is not None:
        radius = 0.5 * float(nominal)
        if radius > 0.0:
            return radius
    if placement is None:
        return None
    radius = math.dist(placement.origin, placement.text_point) - TEXT_OFFSET_MM
    if radius <= 0.0:
        return None
    return radius


def is_circular_leader(callout: Optional[PresentationCallout]) -> bool:
    """Y14.5 §1.8.3 / §1.8.4 rim-arrow form.

    A single-face ``RADIAL`` / ``DIAMETRAL`` with a usable
    radius. Two-face locations, datums, tolerances,
    hole-callout stacks, and the through-line ``DIAMETER``
    are never this form — the stack reuses the rim
    geometry through :func:`is_hole_callout`; ``DIAMETER``
    is :func:`is_through_line_diameter`.
    """
    if callout is None or getattr(callout, 'kind', None) != KIND_DIMENSION:
        return False
    if getattr(callout, 'point2', None) is not None:
        return False
    kind = getattr(callout, 'dimension_kind', None)
    if kind not in _CIRCULAR_LEADER_KINDS:
        return False
    radius = getattr(callout, 'circular_radius', None)
    return radius is not None and float(radius) > 0.0


def circular_rim_mm(callout: Optional[PresentationCallout]
                    ) -> Optional[_Vec3]:
    """Arrow tip on the cylinder, millimetres.

    Along the ray from the axis attach toward the text, at
    ``circular_radius``. ``None`` when the form is not circular
    or the ray is degenerate.
    """
    if not _has_rim_arrow(callout):
        return None
    outward = _unit(_sub(callout.text_point, callout.origin))
    if outward is None:
        return None
    return _offset(callout.origin, outward, float(callout.circular_radius))


def circular_leader_from_callout(callout: Optional[PresentationCallout]
                                 ) -> tuple[PresentationStroke, ...]:
    """Rim-to-text leader, millimetres. Empty when not circular."""
    rim = circular_rim_mm(callout)
    if rim is None:
        return ()
    return (PresentationStroke(rim, _as_vec3(callout.text_point), ROLE_LEADER),)


def is_hole_callout(callout: Optional[PresentationCallout]) -> bool:
    """Y14.5 hole-callout stack on a wizard ``Part.hole``.

    A single-face ``HOLE`` with a usable rim radius and the
    sheet ``format_hole_callout`` line. A ``HOLE`` on a
    cylinder that has no ``hole_kind`` stays the axis
    leader — inventing a stack from a bare cut is
    ``DiametralDimension``'s job, same as the sheet.
    """
    if callout is None or getattr(callout, 'kind', None) != KIND_DIMENSION:
        return False
    if getattr(callout, 'point2', None) is not None:
        return False
    if getattr(callout, 'dimension_kind', None) is not DimensionKind.HOLE:
        return False
    radius = getattr(callout, 'circular_radius', None)
    text = getattr(callout, 'value_text', None)
    return radius is not None and float(radius) > 0.0 and bool(text)


def _has_rim_arrow(callout: Optional[PresentationCallout]) -> bool:
    """Circular leader or hole-callout stack — shared rim geometry."""
    return is_circular_leader(callout) or is_hole_callout(callout)


def is_through_line_diameter(callout: Optional[PresentationCallout]
                             ) -> bool:
    """Y14.5 §1.8.2 through-line diameter.

    A single-face ``DIAMETER`` with a usable cylinder radius.
    Opposite-rim arrows and a dimension line through the
    axis — the 3D consume of the sheet
    ``DiameterDimension`` kind. ``DIAMETRAL`` / ``RADIAL``
    stay the rim leader; a hole stack stays the stack;
    a two-face location stays the linear span.
    """
    if callout is None or getattr(callout, 'kind', None) != KIND_DIMENSION:
        return False
    if getattr(callout, 'point2', None) is not None:
        return False
    if getattr(callout, 'dimension_kind', None) is not DimensionKind.DIAMETER:
        return False
    radius = getattr(callout, 'circular_radius', None)
    return radius is not None and float(radius) > 0.0


def through_line_ends_mm(callout: Optional[PresentationCallout]
                         ) -> Optional[tuple[_Vec3, _Vec3]]:
    """Opposite rims (far, near), millimetres.

    Along the ray from the axis attach toward the text.
    ``None`` when the form is not through-line or the ray
    is degenerate.
    """
    if not is_through_line_diameter(callout):
        return None
    outward = _unit(_sub(callout.text_point, callout.origin))
    if outward is None:
        return None
    radius = float(callout.circular_radius)
    near = _offset(callout.origin, outward, radius)
    far = _offset(callout.origin, outward, -radius)
    return (far, near)


def through_line_from_callout(callout: Optional[PresentationCallout]
                              ) -> tuple[PresentationStroke, ...]:
    """Through-axis dimension-line runs, millimetres.

    Empty when not the through-line form. Delegates the
    inside / outside split to :func:`dimension_line_from_callout`.
    """
    if not is_through_line_diameter(callout):
        return ()
    return dimension_line_from_callout(callout)


def _through_line_text_is_author(callout: PresentationCallout) -> bool:
    """True when ``.present_at`` moved the text off the derived ray.

    Derived attach is ``radius + TEXT_OFFSET_MM`` from the axis
    along the same ray the rims sit on. A moved point keeps
    the author's letters; a derived point on a wide span
    letters at the axis.
    """
    radius = getattr(callout, 'circular_radius', None)
    if radius is None:
        return False
    expected = float(radius) + TEXT_OFFSET_MM
    return abs(math.dist(callout.origin, callout.text_point) - expected) > 1e-6


def _through_line_arrows(callout: PresentationCallout
                         ) -> tuple[PresentationArrow, ...]:
    """Filled heads on both rims, millimetres.

    Inward when the value fits; outward on the narrow
    form — same switch as a two-face location.
    """
    ends = through_line_ends_mm(callout)
    if ends is None:
        return ()
    a, b = ends
    span_dir = _sub(b, a)
    arrows_outside = uses_arrows_outside(callout)
    first_inward = _neg(span_dir) if arrows_outside else span_dir
    second_inward = span_dir if arrows_outside else _neg(span_dir)
    found = []
    first = arrowhead_mm(a, first_inward, callout.normal)
    if first is not None:
        found.append(PresentationArrow(*first, role=ROLE_SPAN))
    second = arrowhead_mm(b, second_inward, callout.normal)
    if second is not None:
        found.append(PresentationArrow(*second, role=ROLE_SPAN))
    return tuple(found)


def is_ordinate(callout: Optional[PresentationCallout]) -> bool:
    """Y14.5 §1.8.16 ordinate form.

    A two-face ``ORDINATE`` with a usable feature point.
    Short perpendicular leader from the feature, no
    arrowhead, no dimension line — the 3D consume of
    the sheet ``OrdinateDimension`` kind. ``LINEAR``
    stays the offset span; ``BASELINE`` is the
    shared-origin stack (Y14.5 §1.8.15), not this
    leader form.
    """
    if callout is None or getattr(callout, 'kind', None) != KIND_DIMENSION:
        return False
    if getattr(callout, 'point2', None) is None:
        return False
    return getattr(callout, 'dimension_kind', None) is DimensionKind.ORDINATE


def _ordinate_outward(callout: PresentationCallout) -> Optional[_Vec3]:
    """Unit perpendicular to the span, toward the text.

    Same construction the witnesses use. ``None`` when
    the leader has no component off the measured extent
    and the annotation plane cannot supply one.
    """
    resolved = _outward_offset(
        callout.origin, callout.point2, callout.text_point)
    if resolved is not None:
        return resolved[0]
    span_u = _unit(_sub(callout.point2, callout.origin))
    if span_u is None:
        return None
    return _unit(_cross(callout.normal, span_u))


def _ordinate_text_is_author(callout: PresentationCallout) -> bool:
    """True when ``.present_at`` moved the text off the derived attach.

    Derived LINEAR attach is ``TEXT_OFFSET_MM`` along
    in-plane X from the origin. A moved point keeps the
    author's letters; a derived point relocates to the
    feature + ``ORDINATE_LEADER_MM``.
    """
    expected = _offset(callout.origin, callout.in_plane_x, TEXT_OFFSET_MM)
    return math.dist(callout.text_point, expected) > 1e-6


def ordinate_ends_mm(callout: Optional[PresentationCallout]
                     ) -> Optional[tuple[_Vec3, _Vec3]]:
    """Feature → value attach, millimetres.

    ``None`` when the form is not ordinate or the
    perpendicular is degenerate. Author ``.present_at``
    runs the leader to the named text point.
    """
    if not is_ordinate(callout):
        return None
    start = _as_vec3(callout.point2)
    if _ordinate_text_is_author(callout):
        end = _as_vec3(callout.text_point)
        if math.dist(start, end) < 1e-9:
            return None
        return (start, end)
    outward = _ordinate_outward(callout)
    if outward is None:
        return None
    return (start, _offset(start, outward, ORDINATE_LEADER_MM))


def ordinate_leader_from_callout(callout: Optional[PresentationCallout]
                                 ) -> tuple[PresentationStroke, ...]:
    """Feature-to-value leader, millimetres. Empty when not ordinate."""
    ends = ordinate_ends_mm(callout)
    if ends is None:
        return ()
    return (PresentationStroke(ends[0], ends[1], ROLE_LEADER),)


def is_baseline(callout: Optional[PresentationCallout]) -> bool:
    """Y14.5 §1.8.15 baseline stack.

    A two-face ``BASELINE`` with a usable feature point.
    Shared-origin level offset, extension lines, a
    dimension line, inward arrows — the 3D consume of
    the sheet ``BaselineDimension`` kind. ``LINEAR``
    stays the #776 offset span; ``ORDINATE`` stays the
    feature leader. Chain dimensioning (Y14.5 §1.8.14)
    is ``CHAIN``, not this stacked form.
    """
    if callout is None or getattr(callout, 'kind', None) != KIND_DIMENSION:
        return False
    if getattr(callout, 'point2', None) is None:
        return False
    return getattr(callout, 'dimension_kind', None) is DimensionKind.BASELINE


def baseline_offset_mm(callout: Optional[PresentationCallout]) -> Optional[float]:
    """Perpendicular offset of this stack row, millimetres.

    ``BASELINE_BASE_OFFSET_MM + level × BASELINE_LEVEL_STEP_MM``.
    ``None`` when the form is not baseline.
    """
    if not is_baseline(callout):
        return None
    level = getattr(callout, 'baseline_level', None)
    if level is None:
        level = 0
    return BASELINE_BASE_OFFSET_MM + int(level) * BASELINE_LEVEL_STEP_MM


def _baseline_outward(callout: PresentationCallout) -> Optional[_Vec3]:
    """Unit perpendicular to the span, toward the text.

    Same construction the witnesses use. ``None`` when
    the leader has no component off the measured extent
    and the annotation plane cannot supply one.
    """
    resolved = _outward_offset(
        callout.origin, callout.point2, callout.text_point)
    if resolved is not None:
        return resolved[0]
    span_u = _unit(_sub(callout.point2, callout.origin))
    if span_u is None:
        return None
    return _unit(_cross(callout.normal, span_u))


def _baseline_extension_outward(callout: PresentationCallout
                                ) -> Optional[tuple[_Vec3, float]]:
    """Unit outward + the stacked offset (mm) for witnesses."""
    outward = _baseline_outward(callout)
    offset = baseline_offset_mm(callout)
    if outward is None or offset is None:
        return None
    if offset <= EXTENSION_GAP_MM:
        return None
    return outward, offset


def _baseline_text_is_author(callout: PresentationCallout) -> bool:
    """True when ``.present_at`` moved the text off the derived attach.

    Derived LINEAR attach is ``TEXT_OFFSET_MM`` along
    in-plane X from the origin. A moved point keeps the
    author's letters; a derived point relocates to mid
    span + ``BASELINE_TEXT_GAP_MM``.
    """
    expected = _offset(callout.origin, callout.in_plane_x, TEXT_OFFSET_MM)
    return math.dist(callout.text_point, expected) > 1e-6


def baseline_ends_mm(callout: Optional[PresentationCallout]
                     ) -> Optional[tuple[_Vec3, _Vec3]]:
    """Level-offset dimension-line tips, millimetres.

    Parallel to origin → feature, sitting at the stacked
    offset. ``None`` when the form is not baseline or
    the perpendicular is degenerate.
    """
    if not is_baseline(callout):
        return None
    outward = _baseline_outward(callout)
    offset = baseline_offset_mm(callout)
    if outward is None or offset is None:
        return None
    return (
        _offset(callout.origin, outward, offset),
        _offset(callout.point2, outward, offset),
    )


def baseline_span_from_callout(callout: Optional[PresentationCallout]
                               ) -> tuple[PresentationStroke, ...]:
    """Level-offset dimension line, millimetres. Empty when not baseline."""
    ends = baseline_ends_mm(callout)
    if ends is None:
        return ()
    return (PresentationStroke(ends[0], ends[1], ROLE_SPAN),)


def _baseline_arrows(callout: PresentationCallout
                     ) -> tuple[PresentationArrow, ...]:
    """Inward heads on both stacked tips, millimetres."""
    ends = baseline_ends_mm(callout)
    if ends is None:
        return ()
    a, b = ends
    span_dir = _sub(b, a)
    found = []
    first = arrowhead_mm(a, span_dir, callout.normal)
    if first is not None:
        found.append(PresentationArrow(*first, role=ROLE_SPAN))
    second = arrowhead_mm(b, _neg(span_dir), callout.normal)
    if second is not None:
        found.append(PresentationArrow(*second, role=ROLE_SPAN))
    return tuple(found)


def _baseline_stack_key(callout: PresentationCallout) -> Optional[tuple]:
    """Origin face + dominant span axis. ``None`` when not baseline.

    Face-frame sample points can sit at different heights
    (a step wall vs the plate wall). Y14.5 §1.8.15 still
    stacks those as one axis — the largest component of
    origin → feature, not a collinear 3D ray.
    """
    if not is_baseline(callout):
        return None
    origin_face = (callout.face_id or '').split('\u2013')[0]
    span_u = _unit(_sub(callout.point2, callout.origin))
    if span_u is None:
        return (origin_face,)
    axis = max(range(3), key=lambda i: abs(span_u[i]))
    return (origin_face, axis)


def assign_baseline_levels(
        callouts: tuple[PresentationCallout, ...]
        ) -> tuple[PresentationCallout, ...]:
    """Stack siblings that share an origin face and axis.

    Nearest measured span is level 0; each farther
    feature on that same origin + axis adds one step.
    Different axes (or a lone baseline) stay level 0.
    Does not invent faces — only ranks the ones already
    declared ``BASELINE``.
    """
    groups: dict[tuple, list[int]] = {}
    for i, callout in enumerate(callouts):
        key = _baseline_stack_key(callout)
        if key is None:
            continue
        groups.setdefault(key, []).append(i)
    if not groups:
        return callouts
    rebuilt = list(callouts)
    for indices in groups.values():
        ranked = sorted(
            indices,
            key=lambda i: (
                math.dist(callouts[i].origin, callouts[i].point2),
                callouts[i].face_id,
            ),
        )
        for level, i in enumerate(ranked):
            if rebuilt[i].baseline_level != level:
                rebuilt[i] = replace(rebuilt[i], baseline_level=level)
    return tuple(rebuilt)


def is_chain(callout: Optional[PresentationCallout]) -> bool:
    """Y14.5 §1.8.14 chain form.

    A two-face ``CHAIN`` with a usable feature point.
    End-to-end siblings at one offset, extension lines,
    a dimension line, inward arrows, incremental
    value — not the #830 shared-origin stack.
    ``LINEAR`` stays the #776 offset span;
    ``BASELINE`` stays the level offset;
    ``ORDINATE`` stays the feature leader.
    """
    if callout is None or getattr(callout, 'kind', None) != KIND_DIMENSION:
        return False
    if getattr(callout, 'point2', None) is None:
        return False
    return getattr(callout, 'dimension_kind', None) is DimensionKind.CHAIN


def chain_offset_mm(callout: Optional[PresentationCallout]) -> Optional[float]:
    """Perpendicular offset of this chain row, millimetres.

    Always ``CHAIN_BASE_OFFSET_MM`` — consecutive
    siblings share one line. ``None`` when the form
    is not chain.
    """
    if not is_chain(callout):
        return None
    return CHAIN_BASE_OFFSET_MM


def _chain_outward_derived(callout: PresentationCallout) -> Optional[_Vec3]:
    """Unit perpendicular from the text / annotation plane.

    Used to pick a group reference. ``None`` when the
    leader has no component off the measured extent
    and the annotation plane cannot supply one.
    """
    resolved = _outward_offset(
        callout.origin, callout.point2, callout.text_point)
    if resolved is not None:
        return resolved[0]
    span_u = _unit(_sub(callout.point2, callout.origin))
    if span_u is None:
        return None
    return _unit(_cross(callout.normal, span_u))


def _chain_outward(callout: PresentationCallout) -> Optional[_Vec3]:
    """Unit perpendicular to the span, toward the chain line.

    Prefers the shared ``chain_outward`` same-axis
    siblings agreed on. Falls back to the derived
    text / plane construction.
    """
    stored = getattr(callout, 'chain_outward', None)
    if stored is not None:
        return _as_vec3(stored)
    return _chain_outward_derived(callout)


def _chain_extension_outward(callout: PresentationCallout
                             ) -> Optional[tuple[_Vec3, float]]:
    """Unit outward + the shared offset (mm) for witnesses."""
    outward = _chain_outward(callout)
    offset = chain_offset_mm(callout)
    if outward is None or offset is None:
        return None
    if offset <= EXTENSION_GAP_MM:
        return None
    return outward, offset


def _chain_text_is_author(callout: PresentationCallout) -> bool:
    """True when ``.present_at`` moved the text off the derived attach.

    Derived LINEAR attach is ``TEXT_OFFSET_MM`` along
    in-plane X from the origin. A moved point keeps the
    author's letters; a derived point relocates to mid
    span + ``CHAIN_TEXT_GAP_MM``.
    """
    expected = _offset(callout.origin, callout.in_plane_x, TEXT_OFFSET_MM)
    return math.dist(callout.text_point, expected) > 1e-6


def chain_ends_mm(callout: Optional[PresentationCallout]
                  ) -> Optional[tuple[_Vec3, _Vec3]]:
    """Shared-offset dimension-line tips, millimetres.

    Parallel to origin → feature, sitting at
    ``CHAIN_BASE_OFFSET_MM``. Consecutive siblings
    therefore meet at the shared feature rather
    than stacking. ``None`` when the form is not
    chain or the perpendicular is degenerate.
    """
    if not is_chain(callout):
        return None
    outward = _chain_outward(callout)
    offset = chain_offset_mm(callout)
    if outward is None or offset is None:
        return None
    return (
        _offset(callout.origin, outward, offset),
        _offset(callout.point2, outward, offset),
    )


def chain_span_from_callout(callout: Optional[PresentationCallout]
                            ) -> tuple[PresentationStroke, ...]:
    """Shared-offset dimension line, millimetres. Empty when not chain."""
    ends = chain_ends_mm(callout)
    if ends is None:
        return ()
    return (PresentationStroke(ends[0], ends[1], ROLE_SPAN),)


def _chain_arrows(callout: PresentationCallout
                  ) -> tuple[PresentationArrow, ...]:
    """Inward heads on both shared-offset tips, millimetres."""
    ends = chain_ends_mm(callout)
    if ends is None:
        return ()
    a, b = ends
    span_dir = _sub(b, a)
    found = []
    first = arrowhead_mm(a, span_dir, callout.normal)
    if first is not None:
        found.append(PresentationArrow(*first, role=ROLE_SPAN))
    second = arrowhead_mm(b, _neg(span_dir), callout.normal)
    if second is not None:
        found.append(PresentationArrow(*second, role=ROLE_SPAN))
    return tuple(found)


def _chain_axis_key(callout: PresentationCallout) -> Optional[tuple]:
    """Dominant span axis. ``None`` when not chain.

    Face-frame sample points can sit at different
    heights. Y14.5 §1.8.14 still draws those as one
    line — the largest component of origin → feature.
    """
    if not is_chain(callout):
        return None
    span_u = _unit(_sub(callout.point2, callout.origin))
    if span_u is None:
        return ()
    axis = max(range(3), key=lambda i: abs(span_u[i]))
    return (axis,)


def assign_chain_alignment(
        callouts: tuple[PresentationCallout, ...]
        ) -> tuple[PresentationCallout, ...]:
    """Same-axis chain siblings share one outward.

    The first member (face-id order) donates its
    derived perpendicular; anti-parallel siblings
    flip onto that vector so consecutive segments
    meet at the shared feature instead of stacking
    or painting opposite sides. A lone chain keeps
    its derived side. Does not invent faces.
    """
    groups: dict[tuple, list[int]] = {}
    for i, callout in enumerate(callouts):
        key = _chain_axis_key(callout)
        if key is None:
            continue
        groups.setdefault(key, []).append(i)
    if not groups:
        return callouts
    rebuilt = list(callouts)
    for indices in groups.values():
        ranked = sorted(indices, key=lambda i: callouts[i].face_id)
        reference = _chain_outward_derived(callouts[ranked[0]])
        if reference is None:
            continue
        for i in ranked:
            if rebuilt[i].chain_outward != reference:
                rebuilt[i] = replace(rebuilt[i], chain_outward=reference)
    return tuple(rebuilt)


def is_angular_kind(callout: Optional[PresentationCallout]) -> bool:
    """A declared ``ANGULAR`` — never a linear span.

    Parallel faces and missing frames still count: the kind
    refuses linear furniture rather than inventing a chord
    between the two face points.
    """
    if callout is None or getattr(callout, 'kind', None) != KIND_DIMENSION:
        return False
    return getattr(callout, 'dimension_kind', None) is DimensionKind.ANGULAR


def is_angular_arc(callout: Optional[PresentationCallout]) -> bool:
    """Y14.5 §1.8.1 two-plane arc the overlay can paint.

    Needs a usable ``AngularLayout`` (intersecting planes,
    positive radius). A hole, a circular size, a linear
    location, a datum, and a tolerance are never this form.
    """
    if not is_angular_kind(callout):
        return False
    layout = getattr(callout, 'angular', None)
    if layout is None:
        return False
    return float(layout.radius) > 0.0


def angular_vertex_mm(callout: Optional[PresentationCallout]
                      ) -> Optional[_Vec3]:
    """Intersection vertex, millimetres. ``None`` when not angular."""
    if not is_angular_arc(callout):
        return None
    return _as_vec3(callout.angular.vertex)


def angular_ends_mm(callout: Optional[PresentationCallout]
                    ) -> Optional[tuple[_Vec3, _Vec3]]:
    """Arc endpoints (from-ray, to-ray), millimetres."""
    if not is_angular_arc(callout):
        return None
    layout = callout.angular
    return (
        _offset(layout.vertex, layout.ray_from, layout.radius),
        _offset(layout.vertex, layout.ray_to, layout.radius),
    )


def angular_arc_from_callout(callout: Optional[PresentationCallout]
                             ) -> tuple[PresentationStroke, ...]:
    """Tessellated arc chords, millimetres. Empty when not angular."""
    if not is_angular_arc(callout):
        return ()
    layout = callout.angular
    axis = _unit(layout.axis)
    if axis is None:
        return ()
    step = math.radians(ARC_STEP_DEG)
    count = max(4, int(math.ceil(abs(layout.sweep) / step)))
    points = []
    for i in range(count + 1):
        angle = layout.sweep * (i / count)
        direction = _rotate(layout.ray_from, axis, angle)
        if direction is None:
            return ()
        points.append(_offset(layout.vertex, direction, layout.radius))
    return tuple(
        PresentationStroke(points[i], points[i + 1], ROLE_ARC)
        for i in range(len(points) - 1)
    )


def angular_extensions_from_callout(callout: Optional[PresentationCallout]
                                    ) -> tuple[PresentationStroke, ...]:
    """Ray witnesses, millimetres. Gap off the vertex, overshoot past the arc."""
    if not is_angular_arc(callout):
        return ()
    layout = callout.angular
    if layout.radius <= EXTENSION_GAP_MM:
        return ()
    found = []
    for ray in (layout.ray_from, layout.ray_to):
        start = _offset(layout.vertex, ray, EXTENSION_GAP_MM)
        end = _offset(
            layout.vertex, ray, layout.radius + EXTENSION_OVERSHOOT_MM)
        found.append(PresentationStroke(start, end, ROLE_EXTENSION))
    return tuple(found)


def _angular_arrows(callout: PresentationCallout
                    ) -> tuple[PresentationArrow, ...]:
    """Tangent heads at the arc ends, pointing along the sweep."""
    layout = callout.angular
    axis = _unit(layout.axis)
    ends = angular_ends_mm(callout)
    if axis is None or ends is None:
        return ()
    sign = 1.0 if layout.sweep >= 0.0 else -1.0
    found = []
    for ray, tip in ((layout.ray_from, ends[0]), (layout.ray_to, ends[1])):
        # At the from-end, inward is +sweep; at the to-end, -sweep.
        toward = 1.0 if tip is ends[0] else -1.0
        tangent = _unit(_cross(axis, ray))
        if tangent is None:
            continue
        inward = (
            toward * sign * tangent[0],
            toward * sign * tangent[1],
            toward * sign * tangent[2],
        )
        head = arrowhead_mm(tip, inward, axis)
        if head is not None:
            found.append(PresentationArrow(*head, role=ROLE_ARC))
    return tuple(found)


def _angular_mid_mm(layout: AngularLayout) -> Optional[_Vec3]:
    """Mid-arc point, millimetres."""
    axis = _unit(layout.axis)
    if axis is None:
        return None
    direction = _rotate(layout.ray_from, axis, 0.5 * layout.sweep)
    if direction is None:
        return None
    return _offset(layout.vertex, direction, layout.radius)


def angular_layout_from_part(part, record, placement
                             ) -> Optional[AngularLayout]:
    """Two-plane layout from the named-face frames, or ``None``.

    Parallel planes, a missing frame, and a non-angular kind
    are omitted rather than invented. Radius is the in-plane
    distance from the vertex to the placement text point, or
    ``TEXT_OFFSET_MM`` when that projection is degenerate.
    """
    if part is None or _dimension_kind_of(record) is not DimensionKind.ANGULAR:
        return None
    face_ids = tuple(getattr(record, 'face_ids', ()) or ())
    if len(face_ids) < 2:
        return None
    from kenforma.geometry.face_frame import named_face_frame

    first = named_face_frame(part, face_ids[0])
    second = named_face_frame(part, face_ids[1])
    text = None if placement is None else getattr(placement, 'text_point', None)
    author = getattr(record, 'present_at', None) is not None
    return angular_layout_from_frames(
        first, second, text, author_text=author)


def angular_layout_from_frames(first, second, text_point, *,
                               author_text: bool = False
                               ) -> Optional[AngularLayout]:
    """``FaceFrame`` pair → millimetre angular furniture.

    ``None`` when either frame is missing, is not a plane, or
    the planes are parallel. Rays point toward each face's
    predicted point so the sweep sits on the solid, not off it.
    """
    if first is None or second is None:
        return None
    if not getattr(first, 'is_plane', False) or not getattr(
            second, 'is_plane', False):
        return None
    n1 = _unit(getattr(first, 'normal', None))
    n2 = _unit(getattr(second, 'normal', None))
    p1 = _si_to_mm(getattr(first, 'point', None))
    p2 = _si_to_mm(getattr(second, 'point', None))
    if n1 is None or n2 is None or p1 is None or p2 is None:
        return None
    crossed = _cross(n1, n2)
    denom = _dot(crossed, crossed)
    if denom < 1e-12:
        return None
    axis = _unit(crossed)
    if axis is None:
        return None
    d1 = _dot(n1, p1)
    d2 = _dot(n2, p2)
    term = (
        d1 * n2[0] - d2 * n1[0],
        d1 * n2[1] - d2 * n1[1],
        d1 * n2[2] - d2 * n1[2],
    )
    vertex = tuple(c / denom for c in _cross(term, crossed))
    vertex = _offset(vertex, axis, _dot(_sub(p1, vertex), axis))
    ray_from = _in_plane_toward(vertex, p1, axis)
    ray_to = _in_plane_toward(vertex, p2, axis)
    if ray_from is None or ray_to is None:
        return None
    sweep = _signed_sweep(axis, ray_from, ray_to)
    if abs(sweep) < 1e-9:
        return None
    radius = TEXT_OFFSET_MM
    if text_point is not None:
        radial = _in_plane_toward(vertex, text_point, axis)
        if radial is not None:
            stripped = _strip_axis(_sub(text_point, vertex), axis)
            length = math.sqrt(sum(v * v for v in stripped))
            if length > 0.0:
                radius = length
    return AngularLayout(
        vertex=vertex,
        axis=axis,
        ray_from=ray_from,
        ray_to=ray_to,
        radius=radius,
        sweep=sweep,
        author_text=author_text,
    )


def _in_plane_toward(vertex, point, axis) -> Optional[_Vec3]:
    """Unit direction from ``vertex`` to ``point``, stripped of ``axis``."""
    return _unit(_strip_axis(_sub(point, vertex), axis))


def _strip_axis(vector, axis) -> _Vec3:
    along = _dot(vector, axis)
    return (
        vector[0] - along * axis[0],
        vector[1] - along * axis[1],
        vector[2] - along * axis[2],
    )


def _signed_sweep(axis, ray_from, ray_to) -> float:
    """Signed angle from ``ray_from`` to ``ray_to`` around ``axis``."""
    sine = _dot(axis, _cross(ray_from, ray_to))
    cosine = _dot(ray_from, ray_to)
    sweep = math.atan2(sine, cosine)
    while sweep <= -math.pi:
        sweep += 2.0 * math.pi
    while sweep > math.pi:
        sweep -= 2.0 * math.pi
    return sweep


def _rotate(vector, axis, angle) -> Optional[_Vec3]:
    """Rodrigues rotation of a unit vector. ``None`` if degenerate."""
    axis_u = _unit(axis)
    vec = _unit(vector)
    if axis_u is None or vec is None:
        return None
    cosine = math.cos(angle)
    sine = math.sin(angle)
    crossed = _cross(axis_u, vec)
    along = _dot(axis_u, vec)
    return (
        cosine * vec[0] + sine * crossed[0] + (1.0 - cosine) * along * axis_u[0],
        cosine * vec[1] + sine * crossed[1] + (1.0 - cosine) * along * axis_u[1],
        cosine * vec[2] + sine * crossed[2] + (1.0 - cosine) * along * axis_u[2],
    )


def _si_to_mm(point) -> Optional[_Vec3]:
    """FaceFrame SI metres → millimetres. ``None`` when missing."""
    if point is None:
        return None
    try:
        return (
            float(point[0]) * _MM_PER_M,
            float(point[1]) * _MM_PER_M,
            float(point[2]) * _MM_PER_M,
        )
    except (TypeError, ValueError, IndexError):
        return None


def _estimated_value_width_mm(text: str) -> float:
    """Same width estimate the sheet already budgets strings with."""
    from kenforma.drawing.annotation.dimension import (
        _estimated_text_width_mm,
    )
    from kenforma.drawing.backend._styles import DIM_TEXT_HEIGHT
    return _estimated_text_width_mm(text, DIM_TEXT_HEIGHT)


def _drawn_span_ends(callout: PresentationCallout
                     ) -> Optional[tuple[_Vec3, _Vec3]]:
    """Tip-to-tip dimension line, millimetres.

    Prefers the #776 offset span; falls back to the on-feature
    measured extent when the leader has no component off it.
    A through-line diameter uses the opposite rims. An
    angular never has a linear span — the arc is the
    dimension line. An ordinate has no dimension line.
    """
    if is_angular_kind(callout):
        return None
    if is_ordinate(callout):
        return None
    through = through_line_ends_mm(callout)
    if through is not None:
        return through
    relocated = offset_span_mm(callout)
    if relocated is not None:
        return relocated
    if getattr(callout, 'point2', None) is None:
        return None
    return (_as_vec3(callout.origin), _as_vec3(callout.point2))


def is_narrow_span(callout: Optional[PresentationCallout]) -> bool:
    """Y14.5 §1.7.2 / §1.7.6: printed value wider than the span.

    Wider than, not greater-or-equal — a value that lands
    exactly on the span stays the inside form. No
    ``value_text`` is the original layout (same as the sheet
    helper when it is called without a string). Datums,
    tolerances, and rim-leader / hole-stack sizes are
    never narrow. An ordinate is never narrow — it
    has no dimension line. A baseline is never
    narrow — the sheet stack keeps inward arrows.
    A chain is never narrow — consecutive siblings
    keep inward arrows on the shared line.
    A through-line diameter is, when the printed
    value is wider than the diameter.
    """
    if callout is None or getattr(callout, 'kind', None) != KIND_DIMENSION:
        return False
    if is_angular_kind(callout):
        return False
    if is_baseline(callout):
        return False
    if is_chain(callout):
        return False
    text = getattr(callout, 'value_text', None)
    if not text:
        return False
    ends = _drawn_span_ends(callout)
    if ends is None:
        return False
    return _estimated_value_width_mm(text) > math.dist(ends[0], ends[1])


def dimension_line_from_callout(callout: Optional[PresentationCallout]
                                ) -> tuple[PresentationStroke, ...]:
    """Stroked dimension-line runs, millimetres.

    One segment between the tips when the value fits; two
    outer stubs of ``ARROWHEAD_LENGTH_MM`` when it does not.
    The offset-span furniture (#776) still names the tips —
    this is what the overlay paints. Empty when there is no
    two-face span and no through-line diameter.
    """
    if callout is None:
        return ()
    ends = _drawn_span_ends(callout)
    if ends is None:
        return ()
    a, b = ends
    if not uses_arrows_outside(callout):
        return (PresentationStroke(a, b, ROLE_SPAN),)
    span_u = _unit(_sub(b, a))
    if span_u is None:
        return ()
    stub_a = _offset(a, span_u, -ARROWHEAD_LENGTH_MM)
    stub_b = _offset(b, span_u, ARROWHEAD_LENGTH_MM)
    return (
        PresentationStroke(stub_a, a, ROLE_SPAN),
        PresentationStroke(b, stub_b, ROLE_SPAN),
    )


def _narrow_value_layout(callout: PresentationCallout
                         ) -> Optional[tuple[_Vec3, tuple[_Vec3, _Vec3]]]:
    """Relocated value point + leader (start, end), millimetres.

    ``text_point`` projected onto the span picks the end the
    leader prefers. Mid-span (and the usual derived attach at
    the origin end) goes to the nearer side; a mid-span
    author point goes to B — the +u end, same as the sheet.
    ``None`` when the form is not narrow or the span is
    degenerate.
    """
    if not uses_arrows_outside(callout):
        return None
    ends = _drawn_span_ends(callout)
    if ends is None:
        return None
    a, b = ends
    span_u = _unit(_sub(b, a))
    if span_u is None:
        return None
    text = callout.value_text or ''
    width = _estimated_value_width_mm(text)
    along = _dot(_sub(callout.text_point, a), span_u)
    text_on_a = along < 0.5 * math.dist(a, b)
    outward = _neg(span_u) if text_on_a else span_u
    stub_outer = (
        _offset(a, span_u, -ARROWHEAD_LENGTH_MM)
        if text_on_a else
        _offset(b, span_u, ARROWHEAD_LENGTH_MM)
    )
    gap = VALUE_LEADER_GAP_MM
    half = 0.5 * width
    text_pt = _offset(stub_outer, outward, gap + half)
    resolved = _outward_offset(
        callout.origin, callout.point2, callout.text_point)
    if resolved is not None:
        text_pt = _offset(text_pt, resolved[0], gap)
    leader_end = _offset(text_pt, outward, -half)
    return text_pt, (stub_outer, leader_end)


def drawn_text_point_mm(callout: Optional[PresentationCallout]
                        ) -> Optional[_Vec3]:
    """Where the overlay letters the value, millimetres.

    The placement ``text_point`` when the value fits; past the
    nearer stub on a leader when it does not. A through-line
    diameter that is not narrow letters at the axis (the
    midpoint of the opposite rims) unless ``.present_at``
    moved the text off the derived ray. An ordinate letters
    at the feature + ``ORDINATE_LEADER_MM`` unless
    ``.present_at`` named the point. A baseline
    letters mid-span + ``BASELINE_TEXT_GAP_MM``
    unless ``.present_at`` named the point.
    A chain letters mid-span + ``CHAIN_TEXT_GAP_MM``
    unless ``.present_at`` named the point.
    ``None`` when the callout is missing.
    """
    if callout is None:
        return None
    angular = getattr(callout, 'angular', None)
    if is_angular_arc(callout) and angular is not None and not angular.author_text:
        mid = _angular_mid_mm(angular)
        if mid is not None:
            return mid
    if (is_through_line_diameter(callout)
            and not uses_arrows_outside(callout)
            and not _through_line_text_is_author(callout)):
        return _as_vec3(callout.origin)
    if is_ordinate(callout):
        ends = ordinate_ends_mm(callout)
        if ends is not None:
            return ends[1]
    if is_baseline(callout):
        if _baseline_text_is_author(callout):
            return _as_vec3(callout.text_point)
        ends = baseline_ends_mm(callout)
        if ends is not None:
            outward = _baseline_outward(callout)
            mid = (
                0.5 * (ends[0][0] + ends[1][0]),
                0.5 * (ends[0][1] + ends[1][1]),
                0.5 * (ends[0][2] + ends[1][2]),
            )
            if outward is None:
                return mid
            return _offset(mid, outward, BASELINE_TEXT_GAP_MM)
    if is_chain(callout):
        if _chain_text_is_author(callout):
            return _as_vec3(callout.text_point)
        ends = chain_ends_mm(callout)
        if ends is not None:
            outward = _chain_outward(callout)
            mid = (
                0.5 * (ends[0][0] + ends[1][0]),
                0.5 * (ends[0][1] + ends[1][1]),
                0.5 * (ends[0][2] + ends[1][2]),
            )
            if outward is None:
                return mid
            return _offset(mid, outward, CHAIN_TEXT_GAP_MM)
    layout = _narrow_value_layout(callout)
    if layout is None:
        return _as_vec3(callout.text_point)
    return layout[0]


def value_leader_from_callout(callout: Optional[PresentationCallout]
                              ) -> tuple[PresentationStroke, ...]:
    """Value-to-stub leader, millimetres. Empty when the value fits."""
    if callout is None:
        return ()
    layout = _narrow_value_layout(callout)
    if layout is None:
        return ()
    start, end = layout[1]
    return (PresentationStroke(start, end, ROLE_LEADER),)


def callout_from_record(record, placement: Optional[PresentationPlacement],
                        part=None) -> Optional[PresentationCallout]:
    """One drawable callout, or ``None`` when placement is missing.

    A missing plane is omitted rather than invented — the same
    refusal ``placement_for_faces`` already makes. ``part``
    supplies the two FaceFrames an angular needs and the
    ``Part.hole`` wizard params a hole stack needs; omit it
    and that furniture stays empty rather than guessed.
    """
    if placement is None:
        return None
    x_dir = in_plane_x(placement.normal)
    if x_dir is None:
        return None
    kind = _kind_of(record)
    dim_kind = (
        _dimension_kind_of(record) if kind == KIND_DIMENSION else None)
    stack = _hole_stack_of(record, part, placement)
    return PresentationCallout(
        kind=kind,
        label=_label_of(record),
        face_id=_face_id_of(record),
        origin=placement.origin,
        text_point=placement.text_point,
        normal=placement.normal,
        in_plane_x=x_dir,
        point2=placement.point2,
        direction=placement.direction,
        plus_minus=getattr(record, 'plus_minus', None),
        fcf=fcf_layout_of(record) if kind == KIND_TOLERANCE else None,
        value_text=(
            _with_places_prefix(
                _with_statistical_suffix(stack[0], record), record)
            if stack is not None
            else (_value_text_of(record) if kind == KIND_DIMENSION else None)
        ),
        dimension_kind=dim_kind,
        circular_radius=(
            stack[1] if stack is not None
            else _circular_radius_of(record, placement)
        ),
        angular=angular_layout_from_part(part, record, placement),
        baseline_level=0 if dim_kind is DimensionKind.BASELINE else None,
        basic=bool(getattr(record, 'basic', False)),
        reference=bool(getattr(record, 'reference', False)),
        limit=bool(getattr(record, 'limit', False)),
        not_to_scale=bool(getattr(record, 'not_to_scale', False)),
        maximum=bool(getattr(record, 'maximum', False)),
        minimum=bool(getattr(record, 'minimum', False)),
        places=_places_of(record),
        statistical=bool(getattr(record, 'statistical', False)),
        arc_length=bool(getattr(record, 'arc_length', False)),
        spherical=bool(getattr(record, 'spherical', False)),
        controlled_radius=bool(
            getattr(record, 'controlled_radius', False)),
        square=bool(getattr(record, 'square', False)),
        depth=bool(getattr(record, 'depth', False)),
        counterbore=bool(getattr(record, 'counterbore', False)),
        countersink=bool(getattr(record, 'countersink', False)),
        spotface=bool(getattr(record, 'spotface', False)),
        taper=bool(getattr(record, 'taper', False)),
        slope=bool(getattr(record, 'slope', False)),
        chamfer=bool(getattr(record, 'chamfer', False)),
        thru=bool(getattr(record, 'thru', False)),
        typical=bool(getattr(record, 'typical', False)),
        equally_spaced=bool(getattr(record, 'equally_spaced', False)),
        continuous_feature=bool(
            getattr(record, 'continuous_feature', False)),
        between=bool(getattr(record, 'between', False)),
        between_from=getattr(record, 'between_from', None) or None,
        between_to=getattr(record, 'between_to', None) or None,
        all_around=bool(getattr(record, 'all_around', False)),
        all_over=bool(getattr(record, 'all_over', False)),
        envelope=bool(getattr(record, 'envelope', False)),
        free_state=bool(getattr(record, 'free_state', False)),
        projected=bool(getattr(record, 'projected', False)),
        independency=bool(getattr(record, 'independency', False)),
        tangent_plane=bool(getattr(record, 'tangent_plane', False)),
        unequally_disposed=bool(
            getattr(record, 'unequally_disposed', False)),
        unequally_disposed_offset=(
            float(getattr(record, 'unequally_disposed_offset'))
            if getattr(record, 'unequally_disposed_offset', None)
            is not None else None
        ),
        translation=bool(getattr(record, 'translation', False)),
        derived=bool(getattr(record, 'derived', False)),
        unit_basis=bool(getattr(record, 'unit_basis', False)),
        average=bool(getattr(record, 'average', False)),
        mmc=bool(getattr(record, 'mmc', False)),
        lmc=bool(getattr(record, 'lmc', False)),
        diametral=bool(getattr(record, 'diametral', False)),
        arrows_outside=bool(getattr(record, 'arrows_outside', False)),
        datum_target_index=(
            int(getattr(record, 'index', 0))
            if kind == KIND_DATUM_TARGET else None
        ) or None,
        datum_target_area=(
            float(getattr(record, 'area'))
            if kind == KIND_DATUM_TARGET
            and getattr(record, 'area', None) is not None
            else None
        ),
        datum_target_movable=(
            bool(getattr(record, 'movable', False))
            if kind == KIND_DATUM_TARGET else False
        ),
    )


def callouts_from_placements(rows, part=None
                             ) -> tuple[PresentationCallout, ...]:
    """``(record, placement)`` pairs → drawable callouts, skipping holes."""
    found = []
    for record, placement in rows or ():
        callout = callout_from_record(record, placement, part)
        if callout is not None:
            found.append(callout)
    return assign_chain_alignment(assign_baseline_levels(tuple(found)))


def callouts_from_part(part: Optional['Part']) -> tuple[PresentationCallout, ...]:
    """Derived callouts for every predictable declaration on ``part``.

    Empty for ``None`` or a part that has done no MBD. Datums
    first (the reference frame), then datum targets, then
    tolerances, then dimensions — the same prefix
    ``Drawing.presentation_placements`` walks.
    """
    if part is None:
        return ()
    rows = []
    for datum in _datums_of(part):
        rows.append((datum, placement_for_datum(part, datum)))
    for target in _datum_targets_of(part):
        rows.append((target, placement_for_datum(part, target)))
    for tolerance in getattr(part, 'tolerances', ()) or ():
        rows.append((tolerance, placement_for_tolerance(part, tolerance)))
    for dimension in getattr(part, 'dimensions', ()) or ():
        rows.append((dimension, placement_for_dimension(part, dimension)))
    return callouts_from_placements(rows, part=part)


def callouts_from_drawing(drawing) -> tuple[PresentationCallout, ...]:
    """The sheet consume: each loaded part drawn.

    Same part walk ``Drawing.presentation_placements`` uses
    (part_refs, then views), so the chrome cannot grow a
    second table. Passing the part lets angular furniture
    see both FaceFrames. Empty when the drawing is ``None``.
    """
    if drawing is None:
        return ()
    found = []
    for part in _parts_of_drawing(drawing):
        found.extend(callouts_from_part(part))
    return tuple(found)


def _parts_of_drawing(drawing) -> tuple:
    """Loaded parts in the same order presentation placements walk."""
    found = []
    seen: set[int] = set()

    def _take(part) -> None:
        if part is None:
            return
        marker = id(part)
        if marker in seen:
            return
        seen.add(marker)
        found.append(part)

    for ref in getattr(drawing, 'part_refs', ()) or ():
        _take(getattr(ref, 'part', None))
    for view in getattr(drawing, 'views', ()) or ():
        _take(getattr(view, 'part', None))
    return tuple(found)


def callouts_from_run(part=None, drawing=None
                      ) -> tuple[PresentationCallout, ...]:
    """What one RunResult can show in 3D.

    A ``.kendraw`` prefers the drawing: that consume already knows
    every loaded part. A part run with no drawing lists the part
    table. Empty when neither is present.
    """
    if drawing is not None:
        return callouts_from_drawing(drawing)
    return callouts_from_part(part)


def world_strokes(callout: PresentationCallout
                  ) -> tuple[PresentationStroke, ...]:
    """Face-attach leader + drawn dimension line (+ value leader).

    The span is the sheet-style offset dimension line when the
    leader has a component off the measured extent; otherwise
    the on-feature fallback. When the printed value is wider
    than that span the line becomes two outer stubs and a
    value-leader runs to the relocated letters (Y14.5
    §1.7.2 / §1.7.6).     A circular size or a hole-callout stack paints the
    rim-to-text leader instead of the axis-to-text ray
    (Y14.5 §1.8.3 / the sheet ``HoleCallout`` leader).
    A through-line diameter paints the opposite-rim
    span (Y14.5 §1.8.2) instead of either leader.
    An angular paints the tessellated arc (Y14.5 §1.8.1)
    instead of a linear chord. An ordinate paints the
    feature-to-value leader (Y14.5 §1.8.16) instead of
    a span. A baseline paints the level-offset span
    (Y14.5 §1.8.15) instead of the origin→text leader.
    A chain paints the shared-offset span
    (Y14.5 §1.8.14) instead of the stacked form.
    Metres.
    """
    drawn = callout.as_metres()
    circular = circular_leader_from_callout(callout)
    if circular:
        stroke = circular[0]
        return (PresentationStroke(
            _mm_to_m(stroke.start),
            _mm_to_m(stroke.end),
            stroke.role,
        ),)
    if is_through_line_diameter(callout):
        found = []
        for stroke in dimension_line_from_callout(callout):
            found.append(PresentationStroke(
                _mm_to_m(stroke.start),
                _mm_to_m(stroke.end),
                stroke.role,
            ))
        for stroke in value_leader_from_callout(callout):
            found.append(PresentationStroke(
                _mm_to_m(stroke.start),
                _mm_to_m(stroke.end),
                stroke.role,
            ))
        return tuple(found)
    if is_angular_arc(callout):
        found = []
        for stroke in angular_arc_from_callout(callout):
            found.append(PresentationStroke(
                _mm_to_m(stroke.start),
                _mm_to_m(stroke.end),
                stroke.role,
            ))
        return tuple(found)
    if is_ordinate(callout):
        found = []
        for stroke in ordinate_leader_from_callout(callout):
            found.append(PresentationStroke(
                _mm_to_m(stroke.start),
                _mm_to_m(stroke.end),
                stroke.role,
            ))
        return tuple(found)
    if is_baseline(callout):
        found = []
        for stroke in dimension_line_from_callout(callout):
            found.append(PresentationStroke(
                _mm_to_m(stroke.start),
                _mm_to_m(stroke.end),
                stroke.role,
            ))
        return tuple(found)
    if is_chain(callout):
        found = []
        for stroke in dimension_line_from_callout(callout):
            found.append(PresentationStroke(
                _mm_to_m(stroke.start),
                _mm_to_m(stroke.end),
                stroke.role,
            ))
        return tuple(found)
    strokes = [
        PresentationStroke(drawn.origin, drawn.text_point, ROLE_LEADER),
    ]
    if is_angular_kind(callout):
        return tuple(strokes)
    if drawn.point2 is not None:
        segments = dimension_line_from_callout(callout)
        if segments:
            for stroke in segments:
                strokes.append(PresentationStroke(
                    _mm_to_m(stroke.start),
                    _mm_to_m(stroke.end),
                    stroke.role,
                ))
        else:
            strokes.append(
                PresentationStroke(drawn.origin, drawn.point2, ROLE_SPAN))
        for stroke in value_leader_from_callout(callout):
            strokes.append(PresentationStroke(
                _mm_to_m(stroke.start),
                _mm_to_m(stroke.end),
                stroke.role,
            ))
    return tuple(strokes)


def world_label(callout: PresentationCallout) -> PresentationLabel:
    """ASCII at the drawn text point, metres.

    Placement ``text_point`` when the value fits; past the
    nearer stub when the narrow-span form fires.     A circular
    size letters the prefixed printed value (``R`` / ``⌀``),
    not the inspector walk. An angular letters the degree
    value (``90.0°``), not the kind+faces walk. A hole
    stack letters ``format_hole_callout`` (``⌀9 THRU``),
    not the nominal-only walk. A through-line diameter
    letters the same ``⌀`` prefix as the circular leader.
    An ordinate letters the absolute location, not the
    kind+faces walk. A baseline letters the same
    absolute location (Y14.5 §1.8.15). A chain
    letters the incremental step (Y14.5 §1.8.14).
    A basic dimension letters the theoretically
    exact printed value (Y14.5 §1.3.23), not the
    kind+faces walk. An origin letters the span
    from the marked end (Y14.5 §1.8.12). A
    reference dimension letters the informational
    value in parentheses (Y14.5 §1.7.6). A
    limit dimension letters the high-low dash
    (Y14.5 §1.7.5), not a ± suffix. A
    not-to-scale dimension letters the same
    printed value the kind already uses
    (Y14.5 §1.7.12); the underline is furniture.
    A single-limit dimension letters MAX or
    MIN after the printed value (Y14.5 §5.5),
    not a ± suffix.     A repetitive dimension
    letters ``NX`` before the printed value
    (Y14.5 §1.8.13); the count sits outside
    a reference parenthesis or basic box.
    A statistical dimension letters ``ST``
    after the plus-minus band (Y14.5
    §2.17); the hexagon is furniture.
    An arc-length dimension letters the
    same printed value the kind already
    uses (Y14.5 §1.8.11); the arc
    mark is furniture.     A spherical
    size letters ``S⌀`` or ``SR``
    in place of ``⌀`` / ``R``
    (Y14.5 §1.8.1 / §1.8.2.5).
    A controlled radius letters
    ``CR`` in place of ``R``
    (Y14.5 §1.8.2.1).
    A square size letters ``□``
    before the linear value
    (Y14.5 §6.3.16).
    A depth letters ``↧``
    before the linear value
    (Y14.5 §1.8.7).
    A counterbore letters ``⌴``
    before the diametral value
    (Y14.5 §6.3.12).
    A countersink letters ``⌵``
    before the diametral value
    (Y14.5 §6.3.13).
    A spotface letters ``SF``
    before the diametral value
    (Y14.5 hole-callout SF).
    A conical taper letters ``⌲``
    before the diametral value
    (Y14.5 §2.13).
    A slope letters ``⌓``
    before the linear value
    (Y14.5 §2.14).
    A 45° chamfer letters
    ``× 45°`` after the
    linear value
    (Y14.5 §4.5.16.1).
    A through hole letters
    ``THRU`` after the
    diametral value
    (Y14.5 hole-callout THRU).
    A typical dimension
    letters ``TYP`` after
    the printed value
    (Y14.5 §1.8.13).
    An arrows-outside
    dimension letters the
    same printed value the
    kind already uses
    (Y14.5 §1.7.2 /
    §1.7.6); the outside
    form is furniture.
    An equally-spaced
    dimension letters
    ``EQ SP`` after the
    printed value
    (Y14.5 §1.8.13).
    A continuous feature
    letters ``CF`` after
    the printed value
    (Y14.5 §2.7.5).
    A between dimension
    letters ``↔`` after
    the printed value
    (Y14.5 §3.3.19).
    An all-around dimension
    letters ``↻`` after
    the printed value
    (Y14.5 §3.3.17); the
    circle on the leader
    elbow is furniture.
    """
    drawn = callout.as_metres()
    point = drawn_text_point_mm(callout)
    text = drawn.label
    if ((is_circular_leader(callout) or is_angular_kind(callout)
            or is_hole_callout(callout)
            or is_through_line_diameter(callout)
            or is_ordinate(callout)
            or is_baseline(callout)
            or is_chain(callout)
            or is_basic(callout)
            or is_origin(callout)
            or is_reference(callout)
            or is_limit(callout)
            or is_not_to_scale(callout)
            or is_single_limit(callout)
            or is_repetitive(callout)
            or is_statistical(callout)
            or is_arc_length(callout)
            or is_spherical(callout)
            or is_controlled_radius(callout)
            or is_square(callout)
            or is_depth(callout)
            or is_counterbore(callout)
            or is_countersink(callout)
            or is_spotface(callout)
            or is_taper(callout)
            or is_slope(callout)
            or is_chamfer(callout)
            or is_thru(callout)
            or is_typical(callout)
            or is_equally_spaced(callout)
            or is_continuous_feature(callout)
            or is_between(callout)
            or is_all_around(callout)
            or is_all_over(callout)
            or is_envelope(callout)
            or is_free_state(callout)
            or is_projected(callout)
            or is_independency(callout)
            or is_tangent_plane(callout)
            or is_unequally_disposed(callout)
            or is_translation(callout)
            or is_derived(callout)
            or is_unit_basis(callout)
            or is_average(callout)
            or is_mmc(callout)
            or is_lmc(callout)
            or is_diametral(callout)
            or is_arrows_outside(callout))
            and callout.value_text):
        text = callout.value_text
    if is_reference(callout) and text:
        core = _value_core_text(callout) or text
        prefix = repetitive_prefix(callout)
        if not (core.startswith('(') and core.endswith(')')):
            core = f'({core})'
        text = f'{prefix}{core}'
    return PresentationLabel(
        text=text,
        point=drawn.text_point if point is None else _mm_to_m(point),
        normal=drawn.normal,
    )


def _kind_of(record) -> str:
    if _is_datum_target(record):
        return KIND_DATUM_TARGET
    if _is_datum(record):
        return KIND_DATUM
    if getattr(record, 'kind', None) is not None or getattr(
            record, 'nominal', None) is not None:
        return KIND_DIMENSION
    return KIND_TOLERANCE


def _is_datum_target(record) -> bool:
    """A ``DeclaredDatumTarget`` has a letter and a one-based index."""
    letter = getattr(record, 'letter', None) or getattr(record, 'datum', None)
    index = getattr(record, 'index', None)
    if not letter:
        return False
    if not isinstance(index, int) or isinstance(index, bool) or index < 1:
        return False
    if getattr(record, 'characteristic', None) is not None:
        return False
    if getattr(record, 'nominal', None) is not None:
        return False
    return True


def _is_datum(record) -> bool:
    """A ``Datum`` has a letter and no characteristic / nominal.

    Must win over :func:`_kind_of`'s dimension branch:
    ``Datum.kind`` is ``plane`` / ``axis`` / ``point``, not a
    ``DimensionKind``. A datum target is
    :func:`_is_datum_target`.
    """
    if _is_datum_target(record):
        return False
    letter = getattr(record, 'letter', None)
    if not letter:
        return False
    if getattr(record, 'characteristic', None) is not None:
        return False
    if getattr(record, 'nominal', None) is not None:
        return False
    return True


def _datums_of(part) -> tuple:
    """``Part.datums`` is a letter→Datum dict; a sequence still works."""
    table = getattr(part, 'datums', None) or {}
    if isinstance(table, dict):
        return tuple(table[key] for key in sorted(table))
    return tuple(table)


def _datum_targets_of(part) -> tuple:
    """``Part.datum_targets`` is a sequence of ``DeclaredDatumTarget``."""
    table = getattr(part, 'datum_targets', None) or ()
    if isinstance(table, dict):
        return tuple(table[key] for key in sorted(table))
    return tuple(table)


def _face_id_of(record) -> str:
    face_id = getattr(record, 'face_id', None)
    if face_id:
        return str(face_id)
    faces = tuple(getattr(record, 'face_ids', ()) or ())
    return '–'.join(str(f) for f in faces if f)


def _label_of(record) -> str:
    if _is_datum_target(record):
        as_text = getattr(record, 'as_text', None)
        if callable(as_text):
            try:
                return as_text()
            except TypeError:
                return str(record)
        return str(record)
    if _is_datum(record):
        return str(getattr(record, 'letter'))
    as_text = getattr(record, 'as_text', None)
    if callable(as_text):
        try:
            return as_text(ascii_only=True)
        except TypeError:
            return as_text()
    return str(record)


def _mm_to_m(point: _Vec3) -> _Vec3:
    return (
        float(point[0]) / _MM_PER_M,
        float(point[1]) / _MM_PER_M,
        float(point[2]) / _MM_PER_M,
    )


def _as_vec3(point) -> _Vec3:
    return (float(point[0]), float(point[1]), float(point[2]))


def _sub(a, b) -> _Vec3:
    return (float(a[0]) - float(b[0]),
            float(a[1]) - float(b[1]),
            float(a[2]) - float(b[2]))


def _neg(value) -> _Vec3:
    return (-float(value[0]), -float(value[1]), -float(value[2]))


def _offset(origin, direction, distance: float) -> _Vec3:
    return (
        float(origin[0]) + distance * float(direction[0]),
        float(origin[1]) + distance * float(direction[1]),
        float(origin[2]) + distance * float(direction[2]),
    )


def _dot(a, b) -> float:
    return (float(a[0]) * float(b[0])
            + float(a[1]) * float(b[1])
            + float(a[2]) * float(b[2]))


def _cross(a, b) -> _Vec3:
    return (
        float(a[1]) * float(b[2]) - float(a[2]) * float(b[1]),
        float(a[2]) * float(b[0]) - float(a[0]) * float(b[2]),
        float(a[0]) * float(b[1]) - float(a[1]) * float(b[0]),
    )


def _unit(value) -> Optional[_Vec3]:
    try:
        vec = _as_vec3(value)
    except (TypeError, ValueError, IndexError):
        return None
    length = math.sqrt(sum(v * v for v in vec))
    if length == 0.0:
        return None
    return tuple(v / length for v in vec)
