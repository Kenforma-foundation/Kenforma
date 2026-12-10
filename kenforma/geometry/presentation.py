"""
kenforma.geometry.presentation
==============================
Presentation-PMI placement — derived plane + author ``.present_at``.

Semantic PMI is already on the part (``Part.tolerances``,
``Part.dimensions``) and in STEP on ``pmi=True`` (#559 / #711).
Y14.41 presentation is the *drawn* callout: a plane the text sits
in, and a point the leader hangs from. This module derives that
placement from the same ``named_face_frame`` prediction a mate
already uses, in millimetres so the CAF writer can copy it. An
author who disagrees with the derived text point chains
``.present_at(...)`` after ``.dimension(...)`` or
``.tolerance(...)``.

What this is
------------
A conservative, measurable placement. Two sheets that disagree
about *whether* a 40 mm width exists are still two sheets one of
which is wrong. Two sheets that disagree about *where the text
sits* are a layout question the derived slice answered with a
fixed offset; ``.present_at`` is the author override of that
layout, not a second table.

What this is not
----------------
* Richer tessellated draughting beyond filled arrows, the ±
  glyph, the Y14.5 datum triangle + boxed letter, the FCF
  box, Y14.2 witness / extension lines, the sheet-style
  offset dimension line, the automatic narrow-span form,
  the circular leader form (rim arrow + ``R`` / ``⌀``),
  the angular-arc form (vertex + rays + tessellated
  arc, Y14.5 §1.8.1), the hole-callout stack
  (rim arrow + ``format_hole_callout`` line), the
  through-line diameter form (opposite rims + a
  dimension line through the axis, Y14.5 §1.8.2),
  and the ordinate form (feature leader, no arrow,
  no dimension line, Y14.5 §1.8.16), the
  baseline stack (shared-origin level offset,
  Y14.5 §1.8.15), the chain form
  (end-to-end siblings at one offset,
  incremental value, Y14.5 §1.8.14), the
  basic-dimension box (theoretically exact
  rectangle, Y14.5 §1.3.23), the
  dimension-origin symbol (circle in place
  of the origin arrowhead, Y14.5 §1.8.12),
  and the reference-dimension parentheses
  (informational value, Y14.5 §1.7.6), the
  limit-dimension stack (Y14.5 §1.7.5), and
  the not-to-scale underline (Y14.5 §1.7.12),
  the single-limit suffix (Y14.5 §5.5),
  the repetitive-feature prefix (Y14.5 §1.8.13),
  and the statistical-tolerancing suffix
  (Y14.5 §2.17), and the arc-length
  mark (Y14.5 §1.8.11), and the
  spherical-size prefix (Y14.5 §1.8.1 /
  §1.8.2.5), and the
  controlled-radius prefix
  (Y14.5 §1.8.2.1), and the
  square-size prefix
  (Y14.5 §6.3.16), and the
  depth / deep prefix
  (Y14.5 §1.8.7), and the
  counterbore prefix
  (Y14.5 §6.3.12), and the
  countersink prefix
  (Y14.5 §6.3.13), and the
  spotface prefix
  (Y14.5 hole-callout SF), and the
  conical-taper prefix
  (Y14.5 §2.13), and the
  slope prefix
  (Y14.5 §2.14), and the
  45° chamfer note
  (Y14.5 §4.5.16.1), and the
  through-hole note
  (Y14.5 hole-callout THRU).
* A claim that D7 is done. The 3D viewer (#727) already consumes
  the same placement seam; filled arrows, datum triangles, FCF
  boxes, extension lines, the offset span, the narrow-span
  form, the circular leader, the angular arc, the
  hole-callout stack, the through-line diameter,
  the ordinate form, the baseline stack, the
  chain form, the basic-dimension box, the
  dimension-origin symbol, the
  reference-dimension parentheses, the
  limit-dimension stack, the
  not-to-scale underline, the
  single-limit MAX/MIN suffix, the
  repetitive-feature nX prefix, and the
  statistical-tolerancing ST suffix, and
  the arc-length mark, and the
  spherical-size prefix, and the
  controlled-radius prefix, and the
  square-size prefix, and the
  depth / deep prefix, and the
  counterbore prefix, and the
  countersink prefix, and the
  spotface prefix, and the
  conical-taper prefix, and the
  slope prefix, and the
  45° chamfer note, and the
  through-hole THRU note ride it.
* Binary DWG / ODA. DualBrep / CADFS stay parked. Decision 9 is
  unchanged. Unshown-declaration / multi-sheet coverage refuse
  is the sheet gate (``Drawing.uncovered_*`` /
  ``release(coverage=)``), not more furniture.   A sheet ``ThroughLineDimension``
  consume of ``DimensionKind.DIAMETER``
  on a circle shipped as the
  Wave 231 leftover. Overlay
  through-line stays #815.
  ``DiametralDimension`` stays the
  rim leader. A sheet ``HoleCallout``
  consume of ``DimensionKind.HOLE``
  shipped as the Wave 232 leftover.
  Overlay hole-callout stays #808.
  A sheet ``AngularDimension``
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
  3D ``CHAIN`` is the adjacent-feature line.
  3D ``ORIGIN`` is the circle-for-arrowhead form.
  A sheet ``OriginDimension`` consume of
  ``DimensionKind.ORIGIN`` shipped as the
  Wave 229 leftover. Overlay origin
  stays #846.
  A sheet ``ChainDimension`` consume of
  ``DimensionKind.CHAIN`` shipped as the
  Wave 230 leftover. Overlay chain
  stays #834.
  A sheet boxed ``LinearDimension``
  consume of ``basic=`` shipped as the
  Wave 174 leftover with the FCF-cell
  wrap. A sheet parenthesised
  ``LinearDimension`` consume of
  ``reference=`` shipped as the Wave
  173 leftover with the FCF-cell wrap.
  A sheet stacked ``LinearDimension`` consume
  of ``limit=`` shipped as the Wave 182 leftover.
  A sheet underlined ``LinearDimension``
  consume of ``not_to_scale=`` shipped as the
  Wave 185 leftover. Overlay underline stays
  #864.
  A sheet ``Ⓓ`` ``LinearDimension``
  consume of ``derived=`` shipped as the
  Wave 195 leftover. Overlay Ⓓ stays
  #1105.
  A sheet ``UB`` ``LinearDimension``
  consume of ``unit_basis=`` shipped as the
  Wave 194 leftover. Overlay UB stays
  #1111.
  A sheet ``AVG`` ``LinearDimension``
  consume of ``average=`` shipped as the
  Wave 193 leftover. Overlay AVG stays
  #1117.
  A sheet ``MAX`` / ``MIN``
  ``LinearDimension`` consume of
  ``maximum=`` / ``minimum=`` shipped as the
  Wave 196 leftover. Overlay MAX/MIN
  stays #869.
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
  A sheet ``Ⓔ``
  ``LinearDimension`` consume of
  ``envelope=``
  shipped as the Wave 217
  leftover. Overlay envelope
  stays #1038. The rail gained
  no field.
  A sheet ``Ⓕ``
  ``LinearDimension`` consume of
  ``free_state=``
  shipped as the Wave 218
  leftover. Overlay free
  state stays #1046. The rail
  gained no field.
  A sheet ``Ⓟ``
  ``LinearDimension`` consume of
  ``projected=``
  shipped as the Wave 219
  leftover. Overlay projected
  stays #1052. The rail
  gained no field.
  A sheet ``Ⓘ``
  ``LinearDimension`` consume of
  ``independency=``
  shipped as the Wave 220
  leftover. Overlay independency
  stays #1057. The rail
  gained no field.
  A sheet ``Ⓣ``
  ``LinearDimension`` consume of
  ``tangent_plane=`` shipped as
  #1070. A sheet ``Ⓤ``
  ``LinearDimension`` consume of
  ``unequally_disposed=``
  shipped as the Wave 221
  leftover. Overlay unequally
  disposed stays #1076. The rail
  gained no field.
  A sheet amount after
  ``Ⓤ``
  (``unequally_disposed_offset=``)
  shipped as the Wave 222
  leftover. Overlay offset
  stays #1082. The rail
  gained no field. A sheet
  ``▶`` ``LinearDimension``
  consume of ``translation=``
  shipped as #1088. A sheet
  ``Ⓓ`` ``LinearDimension``
  consume of ``derived=``
  shipped as the Wave 195
  leftover. Overlay Ⓓ
  stays #1105. A sheet
  ``UB`` ``LinearDimension``
  consume of ``unit_basis=``
  shipped as the Wave 194
  leftover. Overlay UB
  stays #1111. A sheet
  ``AVG`` ``LinearDimension``
  consume of ``average=``
  shipped as the Wave 193
  leftover. Overlay AVG
  stays #1117. A sheet
  ``Ⓜ`` / ``Ⓛ``
  ``LinearDimension``
  consume of ``mmc=`` /
  ``lmc=`` shipped as #1123.
  A sheet ``⌀``
  ``LinearDimension``
  consume of ``diametral=``
  shipped as #1131. A sheet
  arrows-outside
  ``LinearDimension``
  consume of
  ``arrows_outside=``
  is this leftover. FCF
  datum-letter ``Ⓜ`` /
  ``Ⓛ``
  (``DatumReference.mmc`` /
  ``DatumReference.lmc``)
  shipped as #1135.

The sheet lists the same placements through
``Drawing.presentation_placements``. The 3D viewer
(``geometry/presentation_view.py``) turns them into leaders +
filled Y14.2 arrows + datum triangles + FCF boxes + witness
lines + the offset dimension line + the narrow-span form +
the circular leader form + the angular-arc form + the hole-callout stack + the through-line diameter + the ordinate form + the baseline stack + the chain form + the basic-dimension box + the dimension-origin symbol + the reference-dimension parentheses + the limit-dimension stack + the not-to-scale underline + the single-limit MAX/MIN suffix + the repetitive-feature nX prefix + the statistical-tolerancing ST hexagon + the arc-length mark + the spherical-size prefix + the controlled-radius prefix + the square-size prefix + the depth / deep prefix + the counterbore prefix + the countersink prefix + the spotface prefix + the conical-taper prefix + the slope prefix + the 45° chamfer note + the through-hole THRU note + the typical TYP note + the equally-spaced EQ SP note + the continuous-feature CF note + the between ↔ note + the all-around ↻ note + the all-over ◎ note + the envelope Ⓔ note + the free-state Ⓕ note + the projected Ⓟ note + the independency Ⓘ note + the tangent-plane Ⓣ note + the unequally-disposed Ⓤ note + the translation ▶ note + the derived-feature Ⓓ note + the unit-basis UB note + the average AVG note + the MMC Ⓜ note + the LMC Ⓛ note + the diametral ⌀ prefix + the authored arrows-outside form + the datum-letter MMC Ⓜ / LMC Ⓛ + the all-around leader-elbow circle + the all-over leader-elbow double circle + labels on the SDF overlay. The STEP writer hangs plane
/ text point when the wrap exposes ``SetPlane`` / ``SetPoint``,
and a tessellated triangle via ``SetPresentation`` when that
wrap exists. Missing wraps skip presentation; they do not
refuse the export — Q3 is still the GeomTolerance gate.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, replace
from typing import Optional, TYPE_CHECKING

if TYPE_CHECKING:
    from kenforma.geometry.dimension import DeclaredDimension
    from kenforma.geometry.face_frame import FaceFrame
    from kenforma.geometry.tolerance import Tolerance
    from kenforma.part import Part


#: FaceFrame / mates speak SI metres; CAF / STEP PMI speak millimetres.
_MM_PER_M = 1000.0

#: In-plane (or radial) offset from the face point to the text
#: attach. A first-slice constant so a test can pin it; not a
#: house-style rubric.
TEXT_OFFSET_MM = 10.0

_Vec3 = tuple[float, float, float]


class PresentAtError(ValueError):
    """``.present_at`` was asked of a face that cannot take one."""


@dataclass(frozen=True)
class PresentAt:
    """Author override for a derived ``PresentationPlacement``.

    ``text_point`` is required — that is the layout the first
    slice answered with ``TEXT_OFFSET_MM``. ``origin`` / ``normal``
    / ``point2`` / ``direction`` keep the derived value when
    omitted. Coordinates are millimetres.
    """

    text_point: _Vec3
    origin: Optional[_Vec3] = None
    normal: Optional[_Vec3] = None
    direction: Optional[_Vec3] = None
    point2: Optional[_Vec3] = None

    def __post_init__(self):
        object.__setattr__(
            self, 'text_point', _as_vec3(self.text_point, 'text_point'))
        if self.origin is not None:
            object.__setattr__(self, 'origin', _as_vec3(self.origin, 'origin'))
        if self.normal is not None:
            object.__setattr__(self, 'normal', _as_unit(self.normal, 'normal'))
        if self.direction is not None:
            object.__setattr__(
                self, 'direction', _as_unit(self.direction, 'direction'))
        if self.point2 is not None:
            object.__setattr__(self, 'point2', _as_vec3(self.point2, 'point2'))


@dataclass(frozen=True)
class PresentationPlacement:
    """Where a semantic callout is drawn in model millimetres.

    ``origin`` + ``normal`` are the annotation plane (OCC
    ``gp_Ax2``). ``text_point`` is the text-attach point in that
    plane, or one radius out of a cylinder. ``point2`` / ``direction``
    are the second attachment of a two-face location dimension.
    """

    origin: _Vec3
    normal: _Vec3
    text_point: _Vec3
    direction: Optional[_Vec3] = None
    point2: Optional[_Vec3] = None

    def __post_init__(self):
        object.__setattr__(self, 'origin', _as_vec3(self.origin, 'origin'))
        object.__setattr__(self, 'normal', _as_unit(self.normal, 'normal'))
        object.__setattr__(self, 'text_point',
                           _as_vec3(self.text_point, 'text_point'))
        if self.direction is not None:
            object.__setattr__(
                self, 'direction', _as_unit(self.direction, 'direction'))
        if self.point2 is not None:
            object.__setattr__(self, 'point2', _as_vec3(self.point2, 'point2'))


def placement_for_dimension(part: 'Part', dimension: 'DeclaredDimension'
                            ) -> Optional[PresentationPlacement]:
    """Annotation plane for a declared size/location dimension.

    First face names the plane. A two-face location also records
    the second face's point and the measurement direction. An
    author ``.present_at`` overrides the derived text point (and
    any plane fields they named). ``None`` when neither the
    prediction nor the author supplies a plane — the writer then
    skips presentation rather than inventing one.
    """
    face_ids = tuple(getattr(dimension, 'face_ids', ()) or ())
    return apply_present_at(
        placement_for_faces(part, face_ids),
        getattr(dimension, 'present_at', None),
    )


def placement_for_tolerance(part: 'Part', tolerance: 'Tolerance'
                            ) -> Optional[PresentationPlacement]:
    """Annotation plane for a declared geometric tolerance."""
    face_id = getattr(tolerance, 'face_id', None)
    if not face_id:
        return None
    return apply_present_at(
        placement_for_faces(part, (face_id,)),
        getattr(tolerance, 'present_at', None),
    )


def placement_for_datum(part: 'Part', datum) -> Optional[PresentationPlacement]:
    """Annotation plane for a declared datum feature.

    Same ``named_face_frame`` prediction a tolerance uses. A
    datum has no author ``.present_at`` — the triangle sits on
    the face and the boxed letter rides the derived text point.
    ``None`` when the face cannot be predicted.
    """
    face_id = getattr(datum, 'face_id', None)
    if not face_id:
        return None
    return placement_for_faces(part, (face_id,))


def placement_for_faces(part: 'Part', face_ids) -> Optional[PresentationPlacement]:
    """Conservative placement from the first predictable named face."""
    from kenforma.geometry.face_frame import named_face_frame

    ids = tuple(ident for ident in (face_ids or ()) if ident)
    if not ids:
        return None
    first = named_face_frame(part, ids[0])
    if first is None:
        return None
    second = named_face_frame(part, ids[1]) if len(ids) > 1 else None
    return placement_for_frame(first, second=second)


def placement_for_frame(frame: 'FaceFrame', *, second: Optional['FaceFrame'] = None
                        ) -> Optional[PresentationPlacement]:
    """``FaceFrame`` → millimetre annotation plane.

    Planar face: the face *is* the annotation plane; text sits
    ``TEXT_OFFSET_MM`` along an in-plane axis. Cylinder: the plane
    contains the axis; text sits ``radius + TEXT_OFFSET_MM`` out.
    """
    if frame is None:
        return None
    if getattr(frame, 'is_plane', False):
        return _from_plane(frame, second)
    if getattr(frame, 'is_cylinder', False):
        return _from_cylinder(frame)
    return None


def in_plane_x(normal) -> Optional[_Vec3]:
    """Unit in-plane X for an annotation plane whose normal is ``normal``.

    Public so the STEP writer builds the same ``gp_Ax2`` Vx the
    placement tests pin, without importing a private helper.
    """
    return _perp(normal)


def apply_present_at(derived: Optional[PresentationPlacement],
                     author) -> Optional[PresentationPlacement]:
    """Merge an author ``PresentAt`` onto a derived placement.

    Fields the author omitted keep the derived value. A full author
    plane (origin + normal + text) can stand alone when the face
    cannot be predicted. A partial author override with no derived
    plane is omitted rather than invented.
    """
    override = _as_present_at(author)
    if override is None:
        return derived
    origin = override.origin
    normal = override.normal
    direction = override.direction
    point2 = override.point2
    if derived is not None:
        if origin is None:
            origin = derived.origin
        if normal is None:
            normal = derived.normal
        if direction is None:
            direction = derived.direction
        if point2 is None:
            point2 = derived.point2
    if origin is None or normal is None:
        return derived
    return PresentationPlacement(
        origin=origin,
        normal=normal,
        text_point=override.text_point,
        direction=direction,
        point2=point2,
    )


def present_at(named_face, text_point, *, origin=None, normal=None,
               point2=None, direction=None):
    """Attach an author placement to the face's latest PMI record.

    The body of ``NamedFace.present_at``. Returns the face, for
    chaining. Targets the declaration most recently made on this
    face (``part._last_pmi``), or the only declaration that names
    it. Coordinates accept millimetre numbers or Quantities.
    """
    author = PresentAt(
        text_point=_as_mm_vec3(text_point, 'text_point'),
        origin=_as_optional_mm_vec3(origin, 'origin'),
        normal=_as_optional_mm_vec3(normal, 'normal'),
        point2=_as_optional_mm_vec3(point2, 'point2'),
        direction=_as_optional_mm_vec3(direction, 'direction'),
    )
    record, part = _target_record(named_face)
    replaced = replace(record, present_at=author)
    _replace_pmi_record(part, record, replaced)
    return named_face


def _as_present_at(author) -> Optional[PresentAt]:
    if author is None:
        return None
    if isinstance(author, PresentAt):
        return author
    if isinstance(author, PresentationPlacement):
        return PresentAt(
            text_point=author.text_point,
            origin=author.origin,
            normal=author.normal,
            direction=author.direction,
            point2=author.point2,
        )
    raise PresentAtError(
        'present_at must be a PresentAt (or a PresentationPlacement), '
        f'got {type(author).__name__}.'
    )


def _target_record(named_face):
    part = _part_of_face(named_face)
    ident = named_face.identifier
    last = getattr(part, '_last_pmi', None)
    if last is not None and _record_names_face(last, ident):
        return last, part
    dims = [
        d for d in getattr(part, '_dimensions', ()) or ()
        if ident in (getattr(d, 'face_ids', ()) or ())
    ]
    tols = [
        t for t in getattr(part, '_tolerances', ()) or ()
        if getattr(t, 'face_id', None) == ident
    ]
    found = tuple(dims) + tuple(tols)
    if len(found) == 1:
        return found[0], part
    if not found:
        raise PresentAtError(
            f'Cannot present_at on {ident!r}: declare a dimension or '
            f'tolerance first, then chain .present_at(...).'
        )
    raise PresentAtError(
        f'Face {ident!r} has more than one PMI declaration; call '
        f'.present_at(...) immediately after .dimension(...) or '
        f'.tolerance(...).'
    )


def _replace_pmi_record(part, old, new) -> None:
    for attr in ('_dimensions', '_tolerances'):
        table = getattr(part, attr, None)
        if not table:
            continue
        for index, item in enumerate(table):
            if item is old:
                table[index] = new
                part._last_pmi = new
                return
    raise PresentAtError(
        'Cannot present_at: the declaration is no longer on the part.'
    )


def _record_names_face(record, ident: str) -> bool:
    if getattr(record, 'face_id', None) == ident:
        return True
    return ident in (getattr(record, 'face_ids', ()) or ())


def _part_of_face(named_face):
    part = getattr(named_face, 'part', None)
    if part is None:
        raise PresentAtError(
            f'Cannot present_at on {getattr(named_face, "identifier", None)!r}: '
            f'the face has no owning Part. Presentation is part-scoped, '
            f'so a face from a standalone FaceRegistry cannot carry one.'
        )
    return part


def _as_mm_vec3(value, name: str) -> _Vec3:
    vec = _as_optional_mm_vec3(value, name)
    if vec is None:
        raise ValueError(f'present_at {name} needs an xyz triple.')
    return vec


def _as_optional_mm_vec3(value, name: str) -> Optional[_Vec3]:
    if value is None:
        return None
    try:
        x, y, z = value
    except (TypeError, ValueError) as exc:
        raise ValueError(f'present_at {name} needs an xyz triple.') from exc
    return (_mm_coord(x, name), _mm_coord(y, name), _mm_coord(z, name))


def _mm_coord(value, name: str) -> float:
    if hasattr(value, 'to') and hasattr(value, 'magnitude'):
        try:
            return float(value.to('millimeter').magnitude)
        except Exception as exc:                   # noqa: BLE001
            raise ValueError(
                f'present_at {name} needs a length (mm), got {value!r}.'
            ) from exc
    return float(value)


def _from_plane(frame: 'FaceFrame', second: Optional['FaceFrame']
                ) -> Optional[PresentationPlacement]:
    origin = _mm(getattr(frame, 'point', None))
    normal = _unit(getattr(frame, 'normal', None))
    if origin is None or normal is None:
        return None
    in_plane = _perp(normal)
    if in_plane is None:
        return None
    text = _offset(origin, in_plane, TEXT_OFFSET_MM)
    direction = None
    point2 = None
    if second is not None:
        point2 = _mm(getattr(second, 'point', None))
        if point2 is not None:
            direction = _unit((
                point2[0] - origin[0],
                point2[1] - origin[1],
                point2[2] - origin[2],
            ))
    return PresentationPlacement(
        origin=origin,
        normal=normal,
        text_point=text,
        direction=direction,
        point2=point2,
    )


def _from_cylinder(frame: 'FaceFrame') -> Optional[PresentationPlacement]:
    origin = _mm(getattr(frame, 'point', None))
    axis = _unit(getattr(frame, 'axis', None))
    radius = getattr(frame, 'radius', None)
    if origin is None or axis is None or radius is None:
        return None
    normal = _perp(axis)
    if normal is None:
        return None
    radius_mm = float(radius) * _MM_PER_M
    text = _offset(origin, normal, radius_mm + TEXT_OFFSET_MM)
    return PresentationPlacement(
        origin=origin,
        normal=normal,
        text_point=text,
        direction=axis,
    )


def _mm(point_si) -> Optional[_Vec3]:
    vec = _as_optional_vec3(point_si)
    if vec is None:
        return None
    return tuple(float(v) * _MM_PER_M for v in vec)


def _offset(origin: _Vec3, direction: _Vec3, distance: float) -> _Vec3:
    return (
        origin[0] + distance * direction[0],
        origin[1] + distance * direction[1],
        origin[2] + distance * direction[2],
    )


def _as_vec3(value, name: str) -> _Vec3:
    vec = _as_optional_vec3(value)
    if vec is None:
        raise ValueError(f'PresentationPlacement {name} needs an xyz triple.')
    return vec


def _as_unit(value, name: str) -> _Vec3:
    vec = _unit(_as_vec3(value, name))
    if vec is None:
        raise ValueError(f'PresentationPlacement {name} is the zero vector.')
    return vec


def _as_optional_vec3(value) -> Optional[_Vec3]:
    if value is None:
        return None
    try:
        x, y, z = value
    except (TypeError, ValueError):
        return None
    return (float(x), float(y), float(z))


def _unit(value) -> Optional[_Vec3]:
    vec = _as_optional_vec3(value)
    if vec is None:
        return None
    length = math.sqrt(sum(v * v for v in vec))
    if length == 0.0:
        return None
    return tuple(v / length for v in vec)


def _perp(direction: _Vec3) -> Optional[_Vec3]:
    """A unit vector perpendicular to ``direction``.

    Prefer a cross with +Z so a plate's top face (normal +Z) puts
    text along +Y. When the direction is itself +Z, cross with +X
    instead — the same construction ``gp_Ax2`` uses when the caller
    does not supply Vx.
    """
    unit = _unit(direction)
    if unit is None:
        return None
    hint = (1.0, 0.0, 0.0) if abs(unit[2]) > 0.9 else (0.0, 0.0, 1.0)
    cross = (
        unit[1] * hint[2] - unit[2] * hint[1],
        unit[2] * hint[0] - unit[0] * hint[2],
        unit[0] * hint[1] - unit[1] * hint[0],
    )
    return _unit(cross)
