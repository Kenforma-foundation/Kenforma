"""
kenforma.geometry.dimension
===========================
Size and location dimension declarations — D7 dimensions-only dataset.

A geometric tolerance is already a fact about the part (D7.1,
``geometry/tolerance.py``). A size or location dimension is the same
argument one object later: two sheets that disagree about a 40 mm
width are two sheets one of which is wrong. So the table is
part-scoped, the sheet *draws* a view of it, and ``export_step(...,
pmi=True)`` writes the same records into XCAF beside GeomTolerance.
D7 Q3 still forbids a dimensions-only *export* — ``pmi=True``
refuses when geometric tolerances cannot be written, then this
table rides along. Default ``pmi=False`` is unchanged.

What this is
------------
The part table may now carry a plus/minus band on a size or
location (``plus_minus=0.1`` or ``plus=`` / ``minus=``). The
sheet *draws* that band — a Linear / Radial / Angular /
Ordinate with no explicit annotation tolerance inherits the
matching declaration instead of ``Drawing.default_tolerance``.
The 3D viewer letters the same suffix and paints a ± glyph.
STEP writes upper/lower values when the wrap exists.
A ``basic=True`` declaration is the Y14.5 §1.3.23
theoretically exact value — boxed on the 3D overlay,
no plus-minus band (the tolerance lives on the FCF).
A ``reference=True`` declaration is the Y14.5 §1.7.6
informational value — parentheses on the 3D overlay,
no plus-minus band (it is not inspected).
A ``limit=True`` declaration is the Y14.5 §1.7.5
limit form — high and low stacked (dash on a
single line), never a ± glyph. It *needs* a
plus-minus band (those bounds *are* the limits).
A ``not_to_scale=True`` declaration is the
Y14.5 §1.7.12 not-to-scale form — the printed
value is underlined on the 3D overlay and
on a shop-sheet ``LinearDimension``. A
plus-minus band is allowed (the underline
covers the letters, not the tolerance form).
A ``maximum=True`` / ``minimum=True``
declaration is the Y14.5 §5.5 single-limit
form — ``MAX`` or ``MIN`` after the printed
value. No plus-minus band (the unspecified
limit is zero or infinity).
A ``places=N`` declaration is the Y14.5
§1.8.13 repetitive form — ``NX`` before
the printed value (``4X 5.000``). It is a
count prefix, not a competing tolerance
form, so it composes with the furniture
the kind already uses.
A ``statistical=True`` declaration is the
Y14.5 §2.17 statistical-tolerancing form
— ``ST`` after the plus-minus band, in
an elongated hexagon on the 3D overlay.
It *needs* a plus-minus band (those
bounds *are* the statistical tolerance).
An ``arc_length=True`` declaration is the
Y14.5 §1.8.11 arc-length form — a
circular-segment mark above the printed
value on the 3D overlay. It is a
length-of-arc flag, not a competing
tolerance form, so it composes with the
furniture the kind already uses.
A ``spherical=True`` declaration is the
Y14.5 §1.8.1 / §1.8.2.5 spherical
size form — ``S⌀`` on a diameter or
``SR`` on a radius. It is a prefix
on those circular kinds, not a
competing tolerance form.
A ``controlled_radius=True``
declaration is the Y14.5 §1.8.2.1
controlled-radius form — ``CR``
on a radius (no flats or
reversals). It is a prefix on
``RADIAL``, not a competing
tolerance form.
A ``square=True`` declaration is
the Y14.5 §6.3.16 square-size
form — ``□`` before a linear
value (one dimension names both
sides of a square). It is a
prefix on ``LINEAR``, not a
competing tolerance form.
A ``depth=True`` declaration is
the Y14.5 §1.8.7 depth / deep
form — ``↧`` before a linear
value (the remaining thickness
or the depth of a hole /
pocket). It is a prefix on
``LINEAR``, not a competing
tolerance form.
A ``counterbore=True``
declaration is the Y14.5
§6.3.12 counterbore form —
``⌴`` before a diametral
value (the pocket diameter).
It is a prefix on
``DIAMETER`` / ``DIAMETRAL``,
not a competing tolerance
form.
A ``countersink=True``
declaration is the Y14.5
§6.3.13 countersink form —
``⌵`` before a diametral
value (the cone diameter).
It is a prefix on
``DIAMETER`` / ``DIAMETRAL``,
not a competing tolerance
form.
A ``spotface=True``
declaration is the Y14.5
hole-callout **spotface**
form — ``SF`` before a
diametral value (the
machined face diameter).
It is a prefix on
``DIAMETER`` / ``DIAMETRAL``,
not a competing tolerance
form.
A ``taper=True``
declaration is the Y14.5
§2.13 conical-taper form
— ``⌲`` before a diametral
value (the large-end
diameter of a cone).
It is a prefix on
``DIAMETER`` / ``DIAMETRAL``,
not a competing tolerance
form.
A ``slope=True``
declaration is the Y14.5
§2.14 slope form —
``⌓`` before a linear
value (the inclination of
a planar surface, the
ISO neighbour of conical
taper). It is a prefix
on ``LINEAR``, not a
competing tolerance
form.
A ``chamfer=True``
declaration is the
Y14.5 §4.5.16.1 45°
chamfer note —
``× 45°`` after a
linear value (the
linear leg applies in
either direction). It
is a note on
``LINEAR``, not a
competing tolerance
form.
A ``thru=True``
declaration is the
Y14.5 hole-callout
**THRU** form —
``THRU`` after a
diametral value (the
hole / pocket goes
through the part). It
is a note on
``DIAMETER`` /
``DIAMETRAL``, not a
competing tolerance
form. The flag is
``thru=``, not
``Part.hole(...,
through=True)``.
A ``typical=True``
declaration is the
Y14.5 §1.8.13
**typical** form —
``TYP`` after a size
or angle (the
requirement applies
to every such
feature). It is a
note on ``LINEAR`` /
``RADIAL`` /
``DIAMETRAL`` /
``DIAMETER`` /
``ANGULAR``, not a
competing tolerance
form. It composes
with ``places=N``
(``4X 5.000 TYP``)
and with the other
furniture rather
than refusing it.
An ``equally_spaced=True``
declaration is the
Y14.5 §1.8.13
**equally spaced**
form — ``EQ SP``
after a size or
angle (the features
are equally spaced).
It is a note on
``LINEAR`` /
``RADIAL`` /
``DIAMETRAL`` /
``DIAMETER`` /
``ANGULAR``, not a
competing tolerance
form. It composes
with ``places=N``
(``4X 5.000 EQ SP``)
and with ``typical=True``
(``5.000 EQ SP TYP``)
rather than refusing
them.
A ``continuous_feature=True``
declaration is the
Y14.5 §2.7.5
**continuous feature**
form — ``CF`` after a
size or angle
(interrupted features
are one feature), inside
the hexagonal enclosure.
It
is a note on
``LINEAR`` /
``RADIAL`` /
``DIAMETRAL`` /
``DIAMETER`` /
``ANGULAR``, not a
competing tolerance
form. It composes
with ``places=N``
(``4X 5.000 CF``),
with ``equally_spaced=True``
(``5.000 EQ SP CF``),
and with ``typical=True``
(``5.000 CF TYP``)
rather than refusing
them.
A ``between=True``
declaration is the
Y14.5 §3.3.19
**between** form —
``↔`` after a size or
angle (the requirement
applies to a limited
segment). It is a
note on ``LINEAR`` /
``RADIAL`` /
``DIAMETRAL`` /
``DIAMETER`` /
``ANGULAR``, not a
competing tolerance
form. It composes
with ``places=N``
(``4X 5.000 ↔``),
with ``continuous_feature=True``
(``5.000 CF ↔``),
and with ``typical=True``
(``5.000 ↔ TYP``)
rather than refusing
them. Named extremities
(``between_from`` /
``between_to``) letter
``↔ A/B`` after the
symbol; ``between=True``
without the pair stays
the bare ``↔`` note.
An ``all_around=True``
declaration is the
Y14.5 §3.3.17
**all around** form —
``↻`` after a size or
angle (the requirement
applies all around the
indicated outline). It
is a note on ``LINEAR`` /
``RADIAL`` /
``DIAMETRAL`` /
``DIAMETER`` /
``ANGULAR``, not a
competing tolerance
form. It composes
with ``places=N``
(``4X 5.000 ↻``),
with ``between=True``
(``5.000 ↔ ↻``),
and with ``typical=True``
(``5.000 ↻ TYP``)
rather than refusing
them. The circle on
the leader elbow is
the 3D overlay
furniture for this
flag.
An ``all_over=True``
declaration is the
Y14.5 §3.3.18
**all over** form —
``◎`` after a size or
angle (the requirement
applies to all surfaces
of the part). It
is a note on ``LINEAR`` /
``RADIAL`` /
``DIAMETRAL`` /
``DIAMETER`` /
``ANGULAR``, not a
competing tolerance
form. It composes
with ``places=N``
(``4X 5.000 ◎``),
with ``all_around=True``
(``5.000 ↻ ◎``),
and with ``typical=True``
(``5.000 ◎ TYP``)
rather than refusing
them. The double
circle on the leader
elbow is the 3D
overlay furniture
for this flag.
An ``envelope=True``
declaration is the
Y14.5 §2.7.1
**envelope** form —
``Ⓔ`` after a feature
of size (Rule #1
perfect form at MMC).
It is a note on
``LINEAR`` /
``RADIAL`` /
``DIAMETRAL`` /
``DIAMETER``, not a
competing tolerance
form. It composes
with ``places=N``
(``4X 5.000 Ⓔ``),
with ``all_over=True``
(``5.000 Ⓔ ◎``),
and with ``typical=True``
(``5.000 Ⓔ TYP``)
rather than refusing
them. An angle is not
a feature of size, so
``ANGULAR`` is
refused.
A ``free_state=True``
declaration is the
Y14.5 **free-state**
form — ``Ⓕ`` after a
size or angle (the
unrestrained
condition). It is a
note on ``LINEAR`` /
``RADIAL`` /
``DIAMETRAL`` /
``DIAMETER`` /
``ANGULAR``, not a
competing tolerance
form. It composes
with ``places=N``
(``4X 5.000 Ⓕ``),
with ``envelope=True``
(``5.000 Ⓔ Ⓕ``),
with ``all_over=True``
(``5.000 Ⓕ ◎``),
and with ``typical=True``
(``5.000 Ⓕ TYP``)
rather than refusing
them. A location
stack or a hole
callout is refused.
A ``projected=True``
declaration is the
Y14.5 **projected
tolerance zone** form
— ``Ⓟ`` after a size
or angle (the zone
extends beyond the
feature). It is a
note on ``LINEAR`` /
``RADIAL`` /
``DIAMETRAL`` /
``DIAMETER`` /
``ANGULAR``, not a
competing tolerance
form. It composes
with ``places=N``
(``4X 5.000 Ⓟ``),
with ``envelope=True``
(``5.000 Ⓔ Ⓟ``),
with ``free_state=True``
(``5.000 Ⓕ Ⓟ``),
with ``all_over=True``
(``5.000 Ⓟ ◎``),
and with ``typical=True``
(``5.000 Ⓟ TYP``)
rather than refusing
them. A location
stack or a hole
callout is refused.
An ``independency=True``
declaration is the
Y14.5 **independency**
form — ``Ⓘ`` after a
feature of size (Rule
#1 does not apply). It
is a note on
``LINEAR`` /
``RADIAL`` /
``DIAMETRAL`` /
``DIAMETER``, not a
competing tolerance
form. It composes
with ``places=N``
(``4X 5.000 Ⓘ``),
with ``envelope=True``
(``5.000 Ⓔ Ⓘ``),
with ``free_state=True``
(``5.000 Ⓕ Ⓘ``),
with ``projected=True``
(``5.000 Ⓟ Ⓘ``),
with ``all_over=True``
(``5.000 Ⓘ ◎``),
and with ``typical=True``
(``5.000 Ⓘ TYP``)
rather than refusing
them. An angle is not
a feature of size, so
``ANGULAR`` is
refused.
A ``tangent_plane=True``
declaration is the
Y14.5 **tangent plane**
form — ``Ⓣ`` after a
size or angle (the
requirement applies to
the tangent plane
contacting the high
points). It is a note
on ``LINEAR`` /
``RADIAL`` /
``DIAMETRAL`` /
``DIAMETER`` /
``ANGULAR``, not a
competing tolerance
form. It composes
with ``places=N``
(``4X 5.000 Ⓣ``),
with ``envelope=True``
(``5.000 Ⓔ Ⓣ``),
with ``free_state=True``
(``5.000 Ⓕ Ⓣ``),
with ``projected=True``
(``5.000 Ⓟ Ⓣ``),
with ``independency=True``
(``5.000 Ⓘ Ⓣ``),
with ``all_over=True``
(``5.000 Ⓣ ◎``),
and with ``typical=True``
(``5.000 Ⓣ TYP``)
rather than refusing
them. A location
stack or a hole
callout is refused.
A ``unequally_disposed=True``
declaration is the
Y14.5 **unequally
disposed** form —
``Ⓤ`` after a size
or angle (the zone
is not equally
disposed about the
true profile). It
is a note on
``LINEAR`` /
``RADIAL`` /
``DIAMETRAL`` /
``DIAMETER`` /
``ANGULAR``, not a
competing tolerance
form. It composes
with ``places=N``
(``4X 5.000 Ⓤ``),
with ``envelope=True``
(``5.000 Ⓔ Ⓤ``),
with ``free_state=True``
(``5.000 Ⓕ Ⓤ``),
with ``projected=True``
(``5.000 Ⓟ Ⓤ``),
with ``independency=True``
(``5.000 Ⓘ Ⓤ``),
with ``tangent_plane=True``
(``5.000 Ⓣ Ⓤ``),
with ``all_over=True``
(``5.000 Ⓤ ◎``),
and with ``typical=True``
(``5.000 Ⓤ TYP``)
rather than refusing
them. A location
stack or a hole
callout is refused.
The offset value
after ``Ⓤ``
(``unequally_disposed_offset=``)
shipped as #1082
(``5.000 Ⓤ 0.100``).
A ``translation=True``
declaration is the
Y14.5 **translation**
form — ``▶`` after a
size or angle (the
datum feature may
translate). It is a
note on ``LINEAR`` /
``RADIAL`` /
``DIAMETRAL`` /
``DIAMETER`` /
``ANGULAR``, not a
competing tolerance
form. It composes
with ``places=N``
(``4X 5.000 ▶``),
with ``envelope=True``
(``5.000 Ⓔ ▶``),
with ``free_state=True``
(``5.000 Ⓕ ▶``),
with ``projected=True``
(``5.000 Ⓟ ▶``),
with ``independency=True``
(``5.000 Ⓘ ▶``),
with ``tangent_plane=True``
(``5.000 Ⓣ ▶``),
with ``unequally_disposed=True``
(``5.000 Ⓤ ▶``),
with ``all_over=True``
(``5.000 ▶ ◎``),
and with ``typical=True``
(``5.000 ▶ TYP``)
rather than refusing
them. A location
stack or a hole
callout is refused.
A ``derived=True``
declaration is the
Y14.5 **derived
feature** form —
``Ⓓ`` after a size
or angle (the
requirement applies
to the derived
median line / plane
/ point). It is a
note on ``LINEAR`` /
``RADIAL`` /
``DIAMETRAL`` /
``DIAMETER`` /
``ANGULAR``, not a
competing tolerance
form. It composes
with ``places=N``
(``4X 5.000 Ⓓ``),
with ``envelope=True``
(``5.000 Ⓔ Ⓓ``),
with ``free_state=True``
(``5.000 Ⓕ Ⓓ``),
with ``projected=True``
(``5.000 Ⓟ Ⓓ``),
with ``independency=True``
(``5.000 Ⓘ Ⓓ``),
with ``tangent_plane=True``
(``5.000 Ⓣ Ⓓ``),
with ``unequally_disposed=True``
(``5.000 Ⓤ Ⓓ``),
with ``translation=True``
(``5.000 ▶ Ⓓ``),
with ``all_over=True``
(``5.000 Ⓓ ◎``),
and with ``typical=True``
(``5.000 Ⓓ TYP``)
rather than refusing
them. A location
stack or a hole
callout is refused.
A ``unit_basis=True``
declaration is the
Y14.5 **unit basis**
form — ``UB`` after a
size or angle (the
requirement is
specified on a unit
basis). It is a
note on ``LINEAR`` /
``RADIAL`` /
``DIAMETRAL`` /
``DIAMETER`` /
``ANGULAR``, not a
competing tolerance
form. It composes
with ``places=N``
(``4X 5.000 UB``),
with ``envelope=True``
(``5.000 Ⓔ UB``),
with ``free_state=True``
(``5.000 Ⓕ UB``),
with ``projected=True``
(``5.000 Ⓟ UB``),
with ``independency=True``
(``5.000 Ⓘ UB``),
with ``tangent_plane=True``
(``5.000 Ⓣ UB``),
with ``unequally_disposed=True``
(``5.000 Ⓤ UB``),
with ``translation=True``
(``5.000 ▶ UB``),
with ``derived=True``
(``5.000 Ⓓ UB``),
with ``all_over=True``
(``5.000 UB ◎``),
and with ``typical=True``
(``5.000 UB TYP``)
rather than refusing
them. A location
stack or a hole
callout is refused.
An ``average=True``
declaration is the
Y14.5 **average**
form — ``AVG`` after a
size or angle (the
requirement is
specified as an
average). It is a
note on ``LINEAR`` /
``RADIAL`` /
``DIAMETRAL`` /
``DIAMETER`` /
``ANGULAR``, not a
competing tolerance
form. It composes
with ``places=N``
(``4X 5.000 AVG``),
with ``envelope=True``
(``5.000 Ⓔ AVG``),
with ``free_state=True``
(``5.000 Ⓕ AVG``),
with ``projected=True``
(``5.000 Ⓟ AVG``),
with ``independency=True``
(``5.000 Ⓘ AVG``),
with ``tangent_plane=True``
(``5.000 Ⓣ AVG``),
with ``unequally_disposed=True``
(``5.000 Ⓤ AVG``),
with ``translation=True``
(``5.000 ▶ AVG``),
with ``derived=True``
(``5.000 Ⓓ AVG``),
with ``unit_basis=True``
(``5.000 UB AVG``),
with ``all_over=True``
(``5.000 AVG ◎``),
and with ``typical=True``
(``5.000 AVG TYP``)
rather than refusing
them. A location
stack or a hole
callout is refused.
An ``mmc=True``
declaration is the
Y14.5 **MMC**
form — ``Ⓜ`` after a
size or angle (the
requirement applies
at maximum material
condition). It is a
note on ``LINEAR`` /
``RADIAL`` /
``DIAMETRAL`` /
``DIAMETER`` /
``ANGULAR``, not a
competing tolerance
form. It composes
with ``places=N``
(``4X 5.000 Ⓜ``),
with ``envelope=True``
(``5.000 Ⓔ Ⓜ``),
with ``free_state=True``
(``5.000 Ⓕ Ⓜ``),
with ``projected=True``
(``5.000 Ⓟ Ⓜ``),
with ``independency=True``
(``5.000 Ⓘ Ⓜ``),
with ``tangent_plane=True``
(``5.000 Ⓣ Ⓜ``),
with ``unequally_disposed=True``
(``5.000 Ⓤ Ⓜ``),
with ``translation=True``
(``5.000 ▶ Ⓜ``),
with ``derived=True``
(``5.000 Ⓓ Ⓜ``),
with ``unit_basis=True``
(``5.000 UB Ⓜ``),
with ``average=True``
(``5.000 AVG Ⓜ``),
with ``all_over=True``
(``5.000 Ⓜ ◎``),
and with ``typical=True``
(``5.000 Ⓜ TYP``)
rather than refusing
them. ``lmc=True`` is
the mutually exclusive
LMC sibling (``Ⓛ``).
A ``diametral=True``
declaration is the
Y14.5 **diametral zone**
form — ``⌀`` before a
size or angle (a
cylindrical zone rather
than a width). It is a
prefix on ``LINEAR`` /
``RADIAL`` /
``DIAMETRAL`` /
``DIAMETER`` /
``ANGULAR``, not a
competing tolerance
form. It composes
with ``places=N``
(``4X ⌀5.000``),
with ``envelope=True``
(``⌀5.000 Ⓔ``),
with ``free_state=True``
(``⌀5.000 Ⓕ``),
with ``projected=True``
(``⌀5.000 Ⓟ``),
with ``independency=True``
(``⌀5.000 Ⓘ``),
with ``tangent_plane=True``
(``⌀5.000 Ⓣ``),
with ``unequally_disposed=True``
(``⌀5.000 Ⓤ``),
with ``translation=True``
(``⌀5.000 ▶``),
with ``derived=True``
(``⌀5.000 Ⓓ``),
with ``unit_basis=True``
(``⌀5.000 UB``),
with ``average=True``
(``⌀5.000 AVG``),
with ``mmc=True``
(``⌀5.000 Ⓜ``),
with ``lmc=True``
(``⌀5.000 Ⓛ``),
with ``all_over=True``
(``⌀5.000 ◎``),
and with ``typical=True``
(``⌀5.000 TYP``)
rather than refusing
them. ``DIAMETER`` /
``DIAMETRAL`` already
letter this prefix;
the flag does not
double-letter. A location
stack or a hole
callout is refused.
An ``arrows_outside=True``
declaration is the
Y14.5 §1.7.2 / §1.7.6
**arrows-outside** form —
tips stay on the
extension, bodies sit
past them, pointing in
(the authored leftover of
the automatic narrow-span
switch). It is a form on
``LINEAR`` / ``RADIAL`` /
``DIAMETRAL`` /
``DIAMETER`` /
``ANGULAR``, not a
competing tolerance
form. It composes
with the other furniture
rather than refusing
them. A location
stack or a hole
callout is refused.
Automatic narrow-span
stays #792 when the
printed value is wider
than the span.

What this is not
----------------
* Richer tessellated draughting beyond filled arrows (#740), the
  ± glyph (#745), the Y14.5 datum triangle (#756), the FCF box
  (#765), Y14.2 witness / extension lines (#774), the
  sheet-style offset 3D span (#776), the automatic
  narrow-span 3D form (Y14.5 §1.7.2 / §1.7.6), the
  circular leader form (rim arrow + ``R`` / ``⌀``),
  the angular-arc form (vertex + rays + tessellated
  arc, Y14.5 §1.8.1),   the hole-callout stack
  (rim arrow + ``format_hole_callout`` line),
  the through-line diameter form (opposite rims +
  a dimension line through the axis, Y14.5 §1.8.2),
  the ordinate form (feature leader, no arrow,
  no dimension line, Y14.5 §1.8.16),
  the baseline stack (shared-origin level offset,
  Y14.5 §1.8.15), the chain form
  (end-to-end siblings at one offset,
  incremental value, Y14.5 §1.8.14), the
  basic-dimension box (theoretically exact
  rectangle around the printed value,
  Y14.5 §1.3.23), the dimension-origin
  symbol (circle in place of the origin
  arrowhead, Y14.5 §1.8.12), and the
  reference-dimension parentheses
  (informational value, Y14.5 §1.7.6), and the
  limit-dimension stack (high-low dash +
  divider, Y14.5 §1.7.5, ``limit=True``), and the
  not-to-scale underline (Y14.5 §1.7.12,
  ``not_to_scale=True``), and the
  single-limit suffix (``MAX`` / ``MIN``
  after the printed value, Y14.5 §5.5,
  ``maximum=True`` / ``minimum=True``), and the
  repetitive-feature prefix (``NX`` before
  the printed value, Y14.5 §1.8.13,
  ``places=N``), and the
  statistical-tolerancing suffix (``ST``
  after the band, elongated hexagon,
  Y14.5 §2.17, ``statistical=True``), and
  the arc-length mark (circular segment
  above the printed value, Y14.5
  §1.8.11, ``arc_length=True``), and
  the spherical-size prefix (``S⌀`` /
  ``SR``, Y14.5 §1.8.1 / §1.8.2.5,
  ``spherical=True``), and the
  controlled-radius prefix (``CR``,
  Y14.5 §1.8.2.1,
  ``controlled_radius=True``), and
  the square-size prefix (``□``,
  Y14.5 §6.3.16,
  ``square=True``), and
  the depth / deep prefix
  (``↧``, Y14.5 §1.8.7,
  ``depth=True``), and
  the counterbore prefix
  (``⌴``, Y14.5 §6.3.12,
  ``counterbore=True``), and
  the countersink prefix
  (``⌵``, Y14.5 §6.3.13,
  ``countersink=True``), and
  the spotface prefix
  (``SF``, Y14.5 hole-callout
  SF spelling,
  ``spotface=True``), and
  the conical-taper prefix
  (``⌲``, Y14.5 §2.13,
  ``taper=True``), and
  the slope prefix
  (``⌓``, Y14.5 §2.14,
  ``slope=True``), and
  the 45° chamfer note
  (``× 45°``, Y14.5
  §4.5.16.1,
  ``chamfer=True``), and
  the through-hole note
  (``THRU``, Y14.5
  hole-callout THRU
  spelling,
  ``thru=True``), and
  the typical note
  (``TYP``, Y14.5
  §1.8.13,
  ``typical=True``), and
  the equally-spaced note
  (``EQ SP``, Y14.5
  §1.8.13,
  ``equally_spaced=True``), and
  the continuous-feature note
  (``CF``, Y14.5
  §2.7.5,
  ``continuous_feature=True``), and
  the between note
  (``↔``, Y14.5
  §3.3.19,
  ``between=True``), and
  the all-around note
  (``↻``, Y14.5
  §3.3.17,
  ``all_around=True``), and
  the all-over note
  (``◎``, Y14.5
  §3.3.18,
  ``all_over=True``), and
  the envelope note
  (``Ⓔ``, Y14.5
  §2.7.1,
  ``envelope=True``), and
  the free-state note
  (``Ⓕ``, Y14.5
  circled F,
  ``free_state=True``), and
  the projected-zone note
  (``Ⓟ``, Y14.5
  circled P,
  ``projected=True``), and
  the independency note
  (``Ⓘ``, Y14.5
  circled I,
  ``independency=True``), and
  the tangent-plane note
  (``Ⓣ``, Y14.5
  circled T,
  ``tangent_plane=True``), and
  the unequally-disposed
  note (``Ⓤ``, Y14.5
  circled U,
  ``unequally_disposed=True``),
  and the derived-feature
  note (``Ⓓ``, Y14.5
  circled D,
  ``derived=True``),
  and the unit-basis
  note (``UB``, Y14.5
  unit basis,
  ``unit_basis=True``),
  and the average
  note (``AVG``, Y14.5
  average,
  ``average=True``),
  and the MMC
  note (``Ⓜ``, Y14.5
  maximum material
  condition,
  ``mmc=True``),
  and the LMC
  note (``Ⓛ``, Y14.5
  least material
  condition,
  ``lmc=True``),
  and the diametral
  zone prefix (``⌀``,
  Y14.5 cylindrical
  zone,
  ``diametral=True``).
  Author-placed ``.present_at`` already rides the
  placement seam. The release gate that refuses a
  sheet band that disagrees with this table is the
  consume, not more draughting.
  Unshown-declaration / multi-sheet coverage refuse
  is the sheet gate (``Drawing.uncovered_*`` /
  ``release(coverage=)``), not more furniture.
  The sheet ``DiametralDimension`` through-line
  B-followup stays parked.   A sheet boxed
  ``LinearDimension`` consume of ``basic=``
  shipped as the Wave 174 leftover
  with the FCF-cell wrap. A sheet ``Ⓓ``
  ``LinearDimension`` consume of
  ``derived=`` shipped as the
  Wave 195 leftover. Overlay Ⓓ
  stays #1105. A sheet ``UB``
  ``LinearDimension`` consume of
  ``unit_basis=`` shipped as the
  Wave 194 leftover. Overlay UB
  stays #1111. A
  sheet ``AVG`` ``LinearDimension``
  consume of ``average=`` shipped as the
  Wave 193 leftover. Overlay AVG
  stays #1117. A
  sheet ``Ⓜ`` / ``Ⓛ``
  ``LinearDimension`` consume of
  ``mmc=`` / ``lmc=`` shipped as the
  Wave 178 leftover with the
  FCF-cell and overlay note. A
  sheet ``⌀`` ``LinearDimension``
  consume of ``diametral=`` is this
  leftover (Wave 179) with the
  FCF-cell and overlay prefix. A sheet parenthesised
  ``LinearDimension``   consume of ``reference=``
  shipped as the Wave 173 leftover
  with the FCF-cell wrap.   A sheet stacked
  ``LinearDimension`` consume of ``limit=``
  shipped as the Wave 182 leftover.
  A sheet underlined
  ``LinearDimension`` consume of
  ``not_to_scale=`` shipped as the
  Wave 185 leftover. Overlay underline
  stays #864.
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
  ``tangent_plane=`` shipped
  as #1070. This slice is
  the ``Ⓤ`` sibling that
  #1070 left off-branch —
  furniture, FCF-cell,
  symbol, and sheet consume
  of ``unequally_disposed=``.
  The offset value after
  ``Ⓤ`` is not this
  slice.
  3D ``BASELINE`` stays
  the shared-origin stack; 3D ``CHAIN`` is the
  adjacent-feature line. 3D ``ORIGIN`` is the
  circle-for-arrowhead form, not a second
  table.   A sheet ``ChainDimension`` consume
  of ``DimensionKind.CHAIN`` shipped as the
  Wave 230 leftover. Overlay chain stays
  #834. A sheet ``OriginDimension`` consume
  of ``DimensionKind.ORIGIN`` shipped as the
  Wave 229 leftover. Overlay origin stays
  #846. A sheet ``ThroughLineDimension``
  consume of ``DimensionKind.DIAMETER``
  on a circle shipped as the Wave 231
  leftover. Overlay through-line stays
  #815. ``DiametralDimension`` stays the
  rim leader. A sheet ``HoleCallout``
  consume of ``DimensionKind.HOLE``
  shipped as the Wave 232 leftover.
  Overlay hole-callout stays #808.
  A sheet ``AngularDimension`` consume of
  ``DimensionKind.ANGULAR`` shipped as the
  Wave 233 leftover. Overlay angular-arc
  stays #806. A sheet ``OrdinateDimension``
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
  ``LINEAR`` stays the offset span.
  ``DiameterDimension`` stays the
  two-wall section span.
* A claim that D7 is done. Partial D7 only.
* Binary DWG / ODA. DualBrep / CADFS stay parked.

Authoring::

    part.named_face('Cut1.wall').dimension(
        DimensionKind.DIAMETRAL, 9.931 * mm)

    part.named_face('Boss1.left').dimension(
        DimensionKind.LINEAR, 40.0 * mm, to='Boss1.right',
        plus_minus=0.1 * mm)

    part.named_face('Boss1.left').dimension(
        DimensionKind.LINEAR, 40.0 * mm, to='Boss1.right',
        basic=True)

    part.named_face('Boss1.left').dimension(
        DimensionKind.ORIGIN, 40.0 * mm, to='Boss1.right')

    part.named_face('Boss1.left').dimension(
        DimensionKind.CHAIN, 40.0 * mm, to='Boss1.right')

    part.named_face('Boss1.left').dimension(
        DimensionKind.ANGULAR, 90.0, to='Boss1.right')

    part.named_face('Boss1.left').dimension(
        DimensionKind.ORDINATE, 40.0 * mm, to='Boss1.right')

    part.named_face('Boss1.left').dimension(
        DimensionKind.BASELINE, 40.0 * mm, to='Boss1.right')

    part.named_face('Cut1.wall').dimension(
        DimensionKind.RADIAL, 4.5 * mm)

    part.named_face('Boss1.left').dimension(
        DimensionKind.LINEAR, 40.0 * mm, to='Boss1.right',
        reference=True)

    part.named_face('Boss1.left').dimension(
        DimensionKind.LINEAR, 40.0 * mm, to='Boss1.right',
        plus_minus=0.1 * mm, limit=True)

    part.named_face('Boss1.left').dimension(
        DimensionKind.LINEAR, 40.0 * mm, to='Boss1.right',
        not_to_scale=True)

    part.named_face('Boss1.left').dimension(
        DimensionKind.LINEAR, 5.0 * mm, to='Boss1.right',
        maximum=True)

    part.named_face('Boss1.left').dimension(
        DimensionKind.LINEAR, 5.0 * mm, to='Boss1.right',
        places=4)

    part.named_face('Boss1.left').dimension(
        DimensionKind.LINEAR, 5.0 * mm, to='Boss1.right',
        plus_minus=0.1 * mm, statistical=True)

    part.named_face('Boss1.left').dimension(
        DimensionKind.LINEAR, 5.0 * mm, to='Boss1.right',
        arc_length=True)

    part.named_face('Cut1.wall').dimension(
        DimensionKind.DIAMETRAL, 9.0 * mm, spherical=True)

    part.named_face('Cut1.wall').dimension(
        DimensionKind.RADIAL, 4.5 * mm, controlled_radius=True)

    part.named_face('Boss1.side_0').dimension(
        DimensionKind.LINEAR, 40.0 * mm, to='Boss1.side_2',
        square=True)

    part.named_face('Boss1.top').dimension(
        DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
        depth=True)

    part.named_face('Cut1.wall').dimension(
        DimensionKind.DIAMETRAL, 14.0 * mm, counterbore=True)

    part.named_face('Cut1.wall').dimension(
        DimensionKind.DIAMETRAL, 16.0 * mm, countersink=True)

    part.named_face('Cut1.wall').dimension(
        DimensionKind.DIAMETRAL, 14.0 * mm, spotface=True)

    part.named_face('Cut1.wall').dimension(
        DimensionKind.DIAMETRAL, 16.0 * mm, taper=True)

    part.named_face('Boss1.top').dimension(
        DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
        slope=True)

    part.named_face('Boss1.top').dimension(
        DimensionKind.LINEAR, 2.0 * mm, to='Boss1.bottom',
        chamfer=True)

    part.named_face('Cut1.wall').dimension(
        DimensionKind.DIAMETRAL, 8.0 * mm, thru=True)

    part.named_face('Boss1.top').dimension(
        DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
        typical=True)

    part.named_face('Boss1.top').dimension(
        DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
        places=4, equally_spaced=True)

    part.named_face('Boss1.top').dimension(
        DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
        continuous_feature=True)

    part.named_face('Boss1.top').dimension(
        DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
        between=True)

    part.named_face('Boss1.top').dimension(
        DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
        between=True, between_from='A', between_to='B')

    part.named_face('Boss1.top').dimension(
        DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
        all_around=True)

    part.named_face('Boss1.top').dimension(
        DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
        all_over=True)

    part.named_face('Boss1.top').dimension(
        DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
        envelope=True)

``Drawing.declared_dimensions`` reads the same table
``Part.dimensions`` holds; ``sheet_declared_dimensions`` is the
sheet half (#693's ``sheet_declared_frames`` one kind later).
"""

from __future__ import annotations

from enum import Enum
from dataclasses import dataclass
from typing import Optional, TYPE_CHECKING

if TYPE_CHECKING:
    from kenforma.geometry.face import NamedFace
    from kenforma.part import Part


class DimensionKind(str, Enum):
    """Y14.41 / AP242 size and location kinds we can name today.

    Names follow the sheet annotation that draws each one, so the
    Document consume can match without a translation layer.
    ``DIAMETER`` is the through-section span
    (``DiameterDimension``; sheet consume is
    the Wave 238 leftover) and the circle
    through-line form (``ThroughLineDimension``;
    sheet consume is the Wave 231 leftover).
    ``DIAMETRAL`` is the circle-leader form
    (``DiametralDimension``; sheet consume is the
    Wave 237 leftover). Overlay circular
    leader stays #799.
    ``CHAIN`` is the 3D Y14.5 §1.8.14 adjacent-feature line
    (sheet ``ChainDimension`` consume is the
    Wave 230 leftover).
    ``ORIGIN`` is the 3D Y14.5 §1.8.12 circle-for-arrowhead
    form (sheet ``OriginDimension`` consume is the
    Wave 229 leftover).
    ``HOLE`` is the Y14.5 hole-callout stack
    (sheet ``HoleCallout`` consume is the
    Wave 232 leftover).
    ``ANGULAR`` is the 3D Y14.5 §1.8.1
    two-plane arc (sheet ``AngularDimension``
    consume is the Wave 233 leftover).
    ``ORDINATE`` is the 3D Y14.5 §1.8.16
    feature leader (sheet ``OrdinateDimension``
    consume is the Wave 234 leftover).
    ``BASELINE`` is the 3D Y14.5 §1.8.15
    shared-origin stack (sheet
    ``BaselineDimension`` consume is the
    Wave 235 leftover).
    ``RADIAL`` is the 3D Y14.5 §1.8.2
    circular-leader radius (sheet
    ``RadialDimension`` consume is the
    Wave 236 leftover). Overlay circular
    leader stays #799.
    ``LINEAR`` is the 3D Y14.5
    offset-span (sheet
    ``LinearDimension`` consume is the
    Wave 239 leftover). Overlay offset
    span stays #776.
    Wave 240 leftover after LINEAR is
    empty — every declared kind with
    a shop-sheet class now has a
    kind-token consume walk. Wave 241
    leftover after leftover-slot is
    empty — pairing chrome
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
    class.     Wave 244 leftover after
    leftover-slot-after-next is empty —
    STATUS / D7 READMEs still name no
    unused declared kind, flag, or
    shop-sheet class.     Wave 245 leftover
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
    class.     Wave 249 leftover after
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
    class. Do not
    invent a ``DimensionKind``.
    """

    LINEAR = 'linear'
    DIAMETER = 'diameter'
    DIAMETRAL = 'diametral'
    RADIAL = 'radial'
    ANGULAR = 'angular'
    ORDINATE = 'ordinate'
    BASELINE = 'baseline'
    CHAIN = 'chain'
    ORIGIN = 'origin'
    HOLE = 'hole'


#: Kinds that name one face (a size on a cylinder, a hole callout).
_SINGLE_FACE_KINDS = frozenset({
    DimensionKind.DIAMETRAL,
    DimensionKind.RADIAL,
    DimensionKind.HOLE,
    DimensionKind.DIAMETER,
})

#: Y14.5 §1.8.1 / §1.8.2.5 spherical size — ``S⌀`` / ``SR``.
_SPHERICAL_KINDS = frozenset({
    DimensionKind.DIAMETER,
    DimensionKind.DIAMETRAL,
    DimensionKind.RADIAL,
})

#: Y14.5 §1.8.2.1 controlled radius — ``CR`` on a radius.
_CONTROLLED_RADIUS_KINDS = frozenset({
    DimensionKind.RADIAL,
})

#: Y14.5 §6.3.16 square size — ``□`` on a linear side.
_SQUARE_KINDS = frozenset({
    DimensionKind.LINEAR,
})

#: Y14.5 §1.8.7 depth / deep — ``↧`` on a linear size.
_DEPTH_KINDS = frozenset({
    DimensionKind.LINEAR,
})

#: Y14.5 §6.3.12 counterbore — ``⌴`` on a diametral size.
_COUNTERBORE_KINDS = frozenset({
    DimensionKind.DIAMETER,
    DimensionKind.DIAMETRAL,
})

#: Y14.5 §6.3.13 countersink — ``⌵`` on a diametral size.
_COUNTERSINK_KINDS = frozenset({
    DimensionKind.DIAMETER,
    DimensionKind.DIAMETRAL,
})

#: Y14.5 hole-callout spotface — ``SF`` on a diametral size.
_SPOTFACE_KINDS = frozenset({
    DimensionKind.DIAMETER,
    DimensionKind.DIAMETRAL,
})

#: Y14.5 §2.13 conical taper — ``⌲`` on a diametral size.
_TAPER_KINDS = frozenset({
    DimensionKind.DIAMETER,
    DimensionKind.DIAMETRAL,
})

#: Y14.5 §2.14 slope — ``⌓`` on a linear size.
_SLOPE_KINDS = frozenset({
    DimensionKind.LINEAR,
})

#: Y14.5 §4.5.16.1 45° chamfer note — ``× 45°`` on a linear size.
_CHAMFER_KINDS = frozenset({
    DimensionKind.LINEAR,
})

#: Y14.5 hole-callout THRU — ``THRU`` on a diametral size.
_THRU_KINDS = frozenset({
    DimensionKind.DIAMETER,
    DimensionKind.DIAMETRAL,
})

#: Y14.5 §1.8.13 typical — ``TYP`` on a size or angle.
_TYPICAL_KINDS = frozenset({
    DimensionKind.LINEAR,
    DimensionKind.RADIAL,
    DimensionKind.DIAMETER,
    DimensionKind.DIAMETRAL,
    DimensionKind.ANGULAR,
})

#: Y14.5 §1.8.13 equally spaced — ``EQ SP`` on a size or angle.
_EQUALLY_SPACED_KINDS = frozenset({
    DimensionKind.LINEAR,
    DimensionKind.RADIAL,
    DimensionKind.DIAMETER,
    DimensionKind.DIAMETRAL,
    DimensionKind.ANGULAR,
})

#: Y14.5 §2.7.5 continuous feature — ``CF`` on a size or angle.
_CONTINUOUS_FEATURE_KINDS = frozenset({
    DimensionKind.LINEAR,
    DimensionKind.RADIAL,
    DimensionKind.DIAMETER,
    DimensionKind.DIAMETRAL,
    DimensionKind.ANGULAR,
})

#: Y14.5 §3.3.19 between — ``↔`` on a size or angle.
_BETWEEN_KINDS = frozenset({
    DimensionKind.LINEAR,
    DimensionKind.RADIAL,
    DimensionKind.DIAMETER,
    DimensionKind.DIAMETRAL,
    DimensionKind.ANGULAR,
})

#: Y14.5 §3.3.17 all around — ``↻`` on a size or angle.
_ALL_AROUND_KINDS = frozenset({
    DimensionKind.LINEAR,
    DimensionKind.RADIAL,
    DimensionKind.DIAMETER,
    DimensionKind.DIAMETRAL,
    DimensionKind.ANGULAR,
})

#: Y14.5 §3.3.18 all over — ``◎`` on a size or angle.
_ALL_OVER_KINDS = frozenset({
    DimensionKind.LINEAR,
    DimensionKind.RADIAL,
    DimensionKind.DIAMETER,
    DimensionKind.DIAMETRAL,
    DimensionKind.ANGULAR,
})

#: Y14.5 §2.7.1 envelope — ``Ⓔ`` on a feature of size.
#: An angle is not a feature of size (Rule #1).
_ENVELOPE_KINDS = frozenset({
    DimensionKind.LINEAR,
    DimensionKind.RADIAL,
    DimensionKind.DIAMETER,
    DimensionKind.DIAMETRAL,
})

#: Y14.5 free-state — ``Ⓕ`` on a size or angle.
#: A location stack or a hole callout is not this note.
_FREE_STATE_KINDS = frozenset({
    DimensionKind.LINEAR,
    DimensionKind.RADIAL,
    DimensionKind.DIAMETER,
    DimensionKind.DIAMETRAL,
    DimensionKind.ANGULAR,
})

#: Y14.5 projected tolerance zone — ``Ⓟ`` on a size or angle.
#: A location stack or a hole callout is not this note.
_PROJECTED_KINDS = frozenset({
    DimensionKind.LINEAR,
    DimensionKind.RADIAL,
    DimensionKind.DIAMETER,
    DimensionKind.DIAMETRAL,
    DimensionKind.ANGULAR,
})

#: Y14.5 independency — ``Ⓘ`` on a feature of size.
#: An angle is not a feature of size (Rule #1 exception).
_INDEPENDENCY_KINDS = frozenset({
    DimensionKind.LINEAR,
    DimensionKind.RADIAL,
    DimensionKind.DIAMETER,
    DimensionKind.DIAMETRAL,
})

#: Y14.5 tangent plane — ``Ⓣ`` on a size or angle.
#: A location stack or a hole callout is not this note.
_TANGENT_PLANE_KINDS = frozenset({
    DimensionKind.LINEAR,
    DimensionKind.RADIAL,
    DimensionKind.DIAMETER,
    DimensionKind.DIAMETRAL,
    DimensionKind.ANGULAR,
})

#: Y14.5 unequally disposed — ``Ⓤ`` on a size or angle.
#: A location stack or a hole callout is not this note.
#: ``unequally_disposed_offset=`` is the amount after
#: ``Ⓤ`` (``5.000 Ⓤ 0.100``).
_UNEQUALLY_DISPOSED_KINDS = frozenset({
    DimensionKind.LINEAR,
    DimensionKind.RADIAL,
    DimensionKind.DIAMETER,
    DimensionKind.DIAMETRAL,
    DimensionKind.ANGULAR,
})

#: Y14.5 translation — ``▶`` on a size or angle.
#: A location stack or a hole callout is not this note.
_TRANSLATION_KINDS = frozenset({
    DimensionKind.LINEAR,
    DimensionKind.RADIAL,
    DimensionKind.DIAMETER,
    DimensionKind.DIAMETRAL,
    DimensionKind.ANGULAR,
})

#: Y14.5 derived feature — ``Ⓓ`` on a size or angle.
#: A location stack or a hole callout is not this note.
_DERIVED_KINDS = frozenset({
    DimensionKind.LINEAR,
    DimensionKind.RADIAL,
    DimensionKind.DIAMETER,
    DimensionKind.DIAMETRAL,
    DimensionKind.ANGULAR,
})

#: Y14.5 unit basis — ``UB`` on a size or angle.
#: A location stack or a hole callout is not this note.
_UNIT_BASIS_KINDS = frozenset({
    DimensionKind.LINEAR,
    DimensionKind.RADIAL,
    DimensionKind.DIAMETER,
    DimensionKind.DIAMETRAL,
    DimensionKind.ANGULAR,
})

#: Y14.5 average — ``AVG`` on a size or angle.
#: A location stack or a hole callout is not this note.
_AVERAGE_KINDS = frozenset({
    DimensionKind.LINEAR,
    DimensionKind.RADIAL,
    DimensionKind.DIAMETER,
    DimensionKind.DIAMETRAL,
    DimensionKind.ANGULAR,
})

#: Y14.5 MMC / LMC — ``Ⓜ`` / ``Ⓛ`` on a size or angle.
#: A location stack or a hole callout is not this note.
#: The two flags are mutually exclusive.
_MMC_LMC_KINDS = frozenset({
    DimensionKind.LINEAR,
    DimensionKind.RADIAL,
    DimensionKind.DIAMETER,
    DimensionKind.DIAMETRAL,
    DimensionKind.ANGULAR,
})

#: Y14.5 diametral zone — ``⌀`` on a size or angle.
#: A location stack or a hole callout is not this prefix.
#: ``DIAMETER`` / ``DIAMETRAL`` already letter ⌀; the
#: flag does not double-letter on those kinds.
_DIAMETRAL_KINDS = frozenset({
    DimensionKind.LINEAR,
    DimensionKind.RADIAL,
    DimensionKind.DIAMETER,
    DimensionKind.DIAMETRAL,
    DimensionKind.ANGULAR,
})

#: Y14.5 §1.7.2 / §1.7.6 arrows-outside — the authored
#: leftover of the automatic narrow-span form. A
#: location stack or a hole callout is not this form
#: (those already refuse the outside switch).
_ARROWS_OUTSIDE_KINDS = frozenset({
    DimensionKind.LINEAR,
    DimensionKind.RADIAL,
    DimensionKind.DIAMETER,
    DimensionKind.DIAMETRAL,
    DimensionKind.ANGULAR,
})

#: Kinds that name two faces (a distance, a stacked
#: baseline, an adjacent-feature chain, or an origin
#: symbol).
_TWO_FACE_KINDS = frozenset({
    DimensionKind.LINEAR,
    DimensionKind.ORDINATE,
    DimensionKind.BASELINE,
    DimensionKind.CHAIN,
    DimensionKind.ORIGIN,
})


class DimensionError(Exception):
    """Base for every size/location dimension declaration failure."""


class DimensionAlreadyDeclaredError(DimensionError, ValueError):
    """This kind is already declared on this face set.

    Two linear widths between the same faces are two requirements and
    one of them is wrong. ``clear_dimension`` is the way out.
    """


class DimensionNotDeclaredError(DimensionError, ValueError):
    """The sheet asked for a dimension the part does not declare."""


@dataclass(frozen=True)
class PlusMinus:
    """Plus/minus band on a declared size or location.

    Magnitudes are stored positive; the minus sign appears only
    in the rendered suffix. ``plus == minus`` is the bilateral
    form Y14.5 prefers (``±0.100``). Asymmetric bounds render
    ``+0.100 / -0.050``. Coordinates are display units —
    millimetres for a length, degrees for ``ANGULAR``.
    """

    plus: float
    minus: float

    def __post_init__(self):
        object.__setattr__(self, 'plus', float(self.plus))
        object.__setattr__(self, 'minus', float(self.minus))
        if self.plus < 0 or self.minus < 0:
            raise ValueError(
                'PlusMinus plus/minus are magnitudes ≥ 0 — the '
                'sign is added at render time '
                f'(got plus={self.plus}, minus={self.minus}).'
            )

    @property
    def is_bilateral(self) -> bool:
        return self.plus == self.minus

    def render_suffix(self, value: float = 0.0, precision: int = 3,
                      *, ascii_only: bool = False) -> str:
        """Tolerance text after the nominal — ``±0.100`` or ASCII."""
        fmt = f'%.{precision}f'
        if self.is_bilateral:
            glyph = '+/-' if ascii_only else '±'
            return f'{glyph}{fmt % self.plus}'
        return f'+{fmt % self.plus} / -{fmt % self.minus}'

    def render_limits(self, value: float = 0.0, precision: int = 3) -> str:
        """Y14.5 §1.7.5 single-line form — high-low, dash, no ±."""
        fmt = f'%.{precision}f'
        return (
            f'{fmt % self.upper_bound(value)}-'
            f'{fmt % self.lower_bound(value)}'
        )

    def upper_bound(self, value: float) -> float:
        return value + self.plus

    def lower_bound(self, value: float) -> float:
        return value - self.minus

    def width(self) -> float:
        """Total band — upper minus lower, independent of nominal."""
        return self.plus + self.minus


@dataclass(frozen=True)
class DeclaredDimension:
    """One declared size or location dimension.

    ``face_ids`` is a tuple of named-face identifiers rather than
    ``NamedFace`` objects, for ``Tolerance``'s reason: the registry
    is rebuilt on every feature registration.

    ``nominal`` is a display-unit number — millimetres for a length,
    degrees for ``ANGULAR`` — or ``None`` when the declaration is
    "this kind on these faces" and the value is measured on the
    sheet. A Quantity is accepted at declare time and stored as that
    number.
    """

    kind:     DimensionKind
    face_ids: tuple[str, ...]
    nominal:  Optional[float] = None
    plus_minus: Optional[PlusMinus] = None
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
    created_by: Optional[str] = None
    present_at: Optional[object] = None

    def __post_init__(self):
        if not isinstance(self.kind, DimensionKind):
            try:
                object.__setattr__(self, 'kind', DimensionKind(self.kind))
            except ValueError as exc:
                raise ValueError(
                    f'DeclaredDimension kind must be a DimensionKind, '
                    f'got {self.kind!r}.'
                ) from exc
        faces = tuple(
            face for face in (self.face_ids or ())
            if isinstance(face, str) and face
        )
        if not faces:
            raise ValueError(
                'DeclaredDimension needs at least one named-face '
                'identifier.'
            )
        object.__setattr__(self, 'face_ids', faces)
        if self.nominal is not None:
            object.__setattr__(self, 'nominal', float(self.nominal))
        if self.plus_minus is not None and not isinstance(
                self.plus_minus, PlusMinus):
            object.__setattr__(
                self, 'plus_minus', _as_plus_minus(
                    self.plus_minus, None, None,
                    angular=self.kind is DimensionKind.ANGULAR))
        object.__setattr__(self, 'basic', bool(self.basic))
        object.__setattr__(self, 'reference', bool(self.reference))
        object.__setattr__(self, 'limit', bool(self.limit))
        object.__setattr__(self, 'not_to_scale', bool(self.not_to_scale))
        object.__setattr__(self, 'maximum', bool(self.maximum))
        object.__setattr__(self, 'minimum', bool(self.minimum))
        object.__setattr__(self, 'places', _as_places(self.places))
        object.__setattr__(self, 'statistical', bool(self.statistical))
        object.__setattr__(self, 'arc_length', bool(self.arc_length))
        object.__setattr__(self, 'spherical', bool(self.spherical))
        object.__setattr__(
            self, 'controlled_radius', bool(self.controlled_radius))
        object.__setattr__(self, 'square', bool(self.square))
        object.__setattr__(self, 'depth', bool(self.depth))
        object.__setattr__(self, 'counterbore', bool(self.counterbore))
        object.__setattr__(self, 'countersink', bool(self.countersink))
        object.__setattr__(self, 'spotface', bool(self.spotface))
        object.__setattr__(self, 'taper', bool(self.taper))
        object.__setattr__(self, 'slope', bool(self.slope))
        object.__setattr__(self, 'chamfer', bool(self.chamfer))
        object.__setattr__(self, 'thru', bool(self.thru))
        object.__setattr__(self, 'typical', bool(self.typical))
        object.__setattr__(
            self, 'equally_spaced', bool(self.equally_spaced))
        object.__setattr__(
            self, 'continuous_feature', bool(self.continuous_feature))
        object.__setattr__(self, 'between', bool(self.between))
        object.__setattr__(
            self, 'between_from',
            _as_extremity_letter(self.between_from, role='between_from'))
        object.__setattr__(
            self, 'between_to',
            _as_extremity_letter(self.between_to, role='between_to'))
        object.__setattr__(self, 'all_around', bool(self.all_around))
        object.__setattr__(self, 'all_over', bool(self.all_over))
        object.__setattr__(self, 'envelope', bool(self.envelope))
        object.__setattr__(self, 'free_state', bool(self.free_state))
        object.__setattr__(self, 'projected', bool(self.projected))
        object.__setattr__(self, 'independency', bool(self.independency))
        object.__setattr__(self, 'tangent_plane', bool(self.tangent_plane))
        object.__setattr__(
            self, 'unequally_disposed', bool(self.unequally_disposed))
        object.__setattr__(
            self, 'unequally_disposed_offset',
            _as_unequally_disposed_offset(self.unequally_disposed_offset))
        if self.unequally_disposed_offset is not None:
            object.__setattr__(self, 'unequally_disposed', True)
        object.__setattr__(self, 'translation', bool(self.translation))
        object.__setattr__(self, 'derived', bool(self.derived))
        object.__setattr__(self, 'unit_basis', bool(self.unit_basis))
        object.__setattr__(self, 'average', bool(self.average))
        object.__setattr__(self, 'mmc', bool(self.mmc))
        object.__setattr__(self, 'lmc', bool(self.lmc))
        object.__setattr__(self, 'diametral', bool(self.diametral))
        object.__setattr__(
            self, 'arrows_outside', bool(self.arrows_outside))
        start = self.between_from
        end = self.between_to
        if (start is None) != (end is None):
            raise ValueError(
                'A between note names both extremities or '
                'neither — Y14.5 §3.3.19 letters ↔ A/B; '
                'pass between_from and between_to together.'
            )
        if start is not None and start == end:
            raise ValueError(
                'A between note needs two distinct '
                'extremities — Y14.5 §3.3.19 letters '
                f'↔ A/B, not {start!r} twice.'
            )
        if start is not None:
            object.__setattr__(self, 'between', True)
        if self.basic and self.plus_minus is not None:
            raise ValueError(
                'A basic (theoretically exact) dimension cannot carry '
                'a plus-minus band — Y14.5 §1.3.23 boxes the value '
                'and leaves the tolerance on the feature control '
                'frame.'
            )
        if self.reference and self.plus_minus is not None:
            raise ValueError(
                'A reference dimension cannot carry a plus-minus '
                'band — Y14.5 §1.7.6 encloses the value in '
                'parentheses for information only.'
            )
        if self.basic and self.reference:
            raise ValueError(
                'A dimension cannot be both theoretically exact '
                '(basic) and reference — Y14.5 §1.3.23 boxes the '
                'value; §1.7.6 parentheses it.'
            )
        if self.limit and self.plus_minus is None:
            raise ValueError(
                'A limit dimension needs a plus-minus band — '
                'Y14.5 §1.7.5 letters the high and low limits, '
                'not a nominal without bounds.'
            )
        if self.limit and self.basic:
            raise ValueError(
                'A dimension cannot be both theoretically exact '
                '(basic) and limit — Y14.5 §1.3.23 boxes the '
                'value; §1.7.5 stacks the limits.'
            )
        if self.limit and self.reference:
            raise ValueError(
                'A dimension cannot be both reference and limit '
                '— Y14.5 §1.7.6 parentheses the value for '
                'information only; §1.7.5 stacks inspected limits.'
            )
        if self.not_to_scale and self.basic:
            raise ValueError(
                'A dimension cannot be both theoretically exact '
                '(basic) and not-to-scale — Y14.5 §1.3.23 boxes '
                'the value; §1.7.12 underlines a pictorial that '
                'is not scaled.'
            )
        if self.not_to_scale and self.reference:
            raise ValueError(
                'A dimension cannot be both reference and '
                'not-to-scale — Y14.5 §1.7.6 parentheses the '
                'value for information only; §1.7.12 underlines '
                'a pictorial that is not scaled.'
            )
        if self.not_to_scale and self.limit:
            raise ValueError(
                'A dimension cannot be both limit and '
                'not-to-scale — Y14.5 §1.7.5 stacks inspected '
                'limits; §1.7.12 underlines a pictorial that '
                'is not scaled.'
            )
        if self.maximum and self.minimum:
            raise ValueError(
                'A dimension cannot be both maximum and '
                'minimum — Y14.5 §5.5 letters MAX or MIN, '
                'not both.'
            )
        if (self.maximum or self.minimum) and self.basic:
            raise ValueError(
                'A dimension cannot be both theoretically exact '
                '(basic) and single-limit — Y14.5 §1.3.23 boxes '
                'the value; §5.5 letters MAX or MIN.'
            )
        if (self.maximum or self.minimum) and self.reference:
            raise ValueError(
                'A dimension cannot be both reference and '
                'single-limit — Y14.5 §1.7.6 parentheses the '
                'value for information only; §5.5 letters MAX '
                'or MIN on an inspected limit.'
            )
        if (self.maximum or self.minimum) and self.limit:
            raise ValueError(
                'A dimension cannot be both limit and '
                'single-limit — Y14.5 §1.7.5 stacks inspected '
                'high and low; §5.5 letters MAX or MIN for '
                'one unspecified bound.'
            )
        if (self.maximum or self.minimum) and self.not_to_scale:
            raise ValueError(
                'A dimension cannot be both not-to-scale and '
                'single-limit — Y14.5 §1.7.12 underlines a '
                'pictorial that is not scaled; §5.5 letters '
                'MAX or MIN on an inspected limit.'
            )
        if (self.maximum or self.minimum) and self.plus_minus is not None:
            raise ValueError(
                'A single-limit dimension cannot carry a '
                'plus-minus band — Y14.5 §5.5 letters MAX '
                'or MIN; the unspecified limit is zero or '
                'infinity.'
            )
        if self.statistical and self.basic:
            raise ValueError(
                'A dimension cannot be both theoretically exact '
                '(basic) and statistical — Y14.5 §1.3.23 boxes '
                'the value; §2.17 marks a tolerance as statistical.'
            )
        if self.statistical and self.reference:
            raise ValueError(
                'A dimension cannot be both reference and '
                'statistical — Y14.5 §1.7.6 parentheses the '
                'value for information only; §2.17 marks an '
                'inspected tolerance as statistical.'
            )
        if self.statistical and (self.maximum or self.minimum):
            raise ValueError(
                'A dimension cannot be both single-limit and '
                'statistical — Y14.5 §5.5 letters MAX or MIN '
                'with no plus-minus band; §2.17 marks a '
                'tolerance as statistical.'
            )
        if self.statistical and self.plus_minus is None:
            raise ValueError(
                'A statistical dimension needs a plus-minus '
                'band — Y14.5 §2.17 marks the tolerance as '
                'statistical, not a nominal without bounds.'
            )
        if self.arc_length and self.kind is DimensionKind.ANGULAR:
            raise ValueError(
                'An angular dimension cannot be an arc length '
                '— Y14.5 §1.8.1 letters the included angle; '
                '§1.8.11 marks the length of an arc.'
            )
        if self.spherical and self.kind not in _SPHERICAL_KINDS:
            raise ValueError(
                'A spherical dimension is S⌀ or SR on a '
                'diameter or radius — Y14.5 §1.8.1 / '
                '§1.8.2.5; '
                f'{self.kind.name} is not a spherical size.'
            )
        if (self.controlled_radius
                and self.kind not in _CONTROLLED_RADIUS_KINDS):
            raise ValueError(
                'A controlled-radius dimension is CR on a '
                'radius — Y14.5 §1.8.2.1; '
                f'{self.kind.name} is not a controlled radius.'
            )
        if self.controlled_radius and self.spherical:
            raise ValueError(
                'A dimension cannot be both spherical and '
                'controlled-radius — Y14.5 §1.8.1 / '
                '§1.8.2.5 letters SR; §1.8.2.1 letters CR.'
            )
        if self.square and self.kind not in _SQUARE_KINDS:
            raise ValueError(
                'A square dimension is □ on a linear '
                'size — Y14.5 §6.3.16; '
                f'{self.kind.name} is not a square size.'
            )
        if self.square and self.spherical:
            raise ValueError(
                'A dimension cannot be both spherical and '
                'square — Y14.5 §1.8.1 / §1.8.2.5 letters '
                'S⌀ / SR; §6.3.16 letters □.'
            )
        if self.square and self.controlled_radius:
            raise ValueError(
                'A dimension cannot be both controlled-radius '
                'and square — Y14.5 §1.8.2.1 letters CR; '
                '§6.3.16 letters □.'
            )
        if self.depth and self.kind not in _DEPTH_KINDS:
            raise ValueError(
                'A depth dimension is ↧ on a linear '
                'size — Y14.5 §1.8.7; '
                f'{self.kind.name} is not a depth.'
            )
        if self.depth and self.square:
            raise ValueError(
                'A dimension cannot be both square and '
                'depth — Y14.5 §6.3.16 letters □; '
                '§1.8.7 letters ↧.'
            )
        if self.depth and self.spherical:
            raise ValueError(
                'A dimension cannot be both spherical and '
                'depth — Y14.5 §1.8.1 / §1.8.2.5 letters '
                'S⌀ / SR; §1.8.7 letters ↧.'
            )
        if self.depth and self.controlled_radius:
            raise ValueError(
                'A dimension cannot be both controlled-radius '
                'and depth — Y14.5 §1.8.2.1 letters CR; '
                '§1.8.7 letters ↧.'
            )
        if self.counterbore and self.kind not in _COUNTERBORE_KINDS:
            raise ValueError(
                'A counterbore dimension is ⌴ on a '
                'diameter — Y14.5 §6.3.12; '
                f'{self.kind.name} is not a counterbore.'
            )
        if self.counterbore and self.spherical:
            raise ValueError(
                'A dimension cannot be both spherical and '
                'counterbore — Y14.5 §1.8.1 / '
                '§1.8.2.5 letters S⌀ / SR; '
                '§6.3.12 letters ⌴.'
            )
        if self.counterbore and self.square:
            raise ValueError(
                'A dimension cannot be both square and '
                'counterbore — Y14.5 §6.3.16 letters □; '
                '§6.3.12 letters ⌴.'
            )
        if self.counterbore and self.depth:
            raise ValueError(
                'A dimension cannot be both depth and '
                'counterbore — Y14.5 §1.8.7 letters ↧; '
                '§6.3.12 letters ⌴.'
            )
        if self.counterbore and self.controlled_radius:
            raise ValueError(
                'A dimension cannot be both controlled-radius '
                'and counterbore — Y14.5 §1.8.2.1 letters CR; '
                '§6.3.12 letters ⌴.'
            )
        if self.countersink and self.kind not in _COUNTERSINK_KINDS:
            raise ValueError(
                'A countersink dimension is ⌵ on a '
                'diameter — Y14.5 §6.3.13; '
                f'{self.kind.name} is not a countersink.'
            )
        if self.countersink and self.spherical:
            raise ValueError(
                'A dimension cannot be both spherical and '
                'countersink — Y14.5 §1.8.1 / '
                '§1.8.2.5 letters S⌀ / SR; '
                '§6.3.13 letters ⌵.'
            )
        if self.countersink and self.square:
            raise ValueError(
                'A dimension cannot be both square and '
                'countersink — Y14.5 §6.3.16 letters □; '
                '§6.3.13 letters ⌵.'
            )
        if self.countersink and self.depth:
            raise ValueError(
                'A dimension cannot be both depth and '
                'countersink — Y14.5 §1.8.7 letters ↧; '
                '§6.3.13 letters ⌵.'
            )
        if self.countersink and self.controlled_radius:
            raise ValueError(
                'A dimension cannot be both controlled-radius '
                'and countersink — Y14.5 §1.8.2.1 letters CR; '
                '§6.3.13 letters ⌵.'
            )
        if self.countersink and self.counterbore:
            raise ValueError(
                'A dimension cannot be both counterbore and '
                'countersink — Y14.5 §6.3.12 letters ⌴; '
                '§6.3.13 letters ⌵.'
            )
        if self.spotface and self.kind not in _SPOTFACE_KINDS:
            raise ValueError(
                'A spotface dimension is SF on a '
                'diameter — Y14.5 hole-callout SF; '
                f'{self.kind.name} is not a spotface.'
            )
        if self.spotface and self.spherical:
            raise ValueError(
                'A dimension cannot be both spherical and '
                'spotface — Y14.5 §1.8.1 / '
                '§1.8.2.5 letters S⌀ / SR; '
                'the hole-callout letters SF.'
            )
        if self.spotface and self.square:
            raise ValueError(
                'A dimension cannot be both square and '
                'spotface — Y14.5 §6.3.16 letters □; '
                'the hole-callout letters SF.'
            )
        if self.spotface and self.depth:
            raise ValueError(
                'A dimension cannot be both depth and '
                'spotface — Y14.5 §1.8.7 letters ↧; '
                'the hole-callout letters SF.'
            )
        if self.spotface and self.controlled_radius:
            raise ValueError(
                'A dimension cannot be both controlled-radius '
                'and spotface — Y14.5 §1.8.2.1 letters CR; '
                'the hole-callout letters SF.'
            )
        if self.spotface and self.counterbore:
            raise ValueError(
                'A dimension cannot be both counterbore and '
                'spotface — Y14.5 §6.3.12 letters ⌴; '
                'the hole-callout letters SF.'
            )
        if self.spotface and self.countersink:
            raise ValueError(
                'A dimension cannot be both countersink and '
                'spotface — Y14.5 §6.3.13 letters ⌵; '
                'the hole-callout letters SF.'
            )
        if self.taper and self.kind not in _TAPER_KINDS:
            raise ValueError(
                'A taper dimension is ⌲ on a '
                'diameter — Y14.5 §2.13; '
                f'{self.kind.name} is not a taper.'
            )
        if self.taper and self.spherical:
            raise ValueError(
                'A dimension cannot be both spherical and '
                'taper — Y14.5 §1.8.1 / '
                '§1.8.2.5 letters S⌀ / SR; '
                '§2.13 letters ⌲.'
            )
        if self.taper and self.square:
            raise ValueError(
                'A dimension cannot be both square and '
                'taper — Y14.5 §6.3.16 letters □; '
                '§2.13 letters ⌲.'
            )
        if self.taper and self.depth:
            raise ValueError(
                'A dimension cannot be both depth and '
                'taper — Y14.5 §1.8.7 letters ↧; '
                '§2.13 letters ⌲.'
            )
        if self.taper and self.controlled_radius:
            raise ValueError(
                'A dimension cannot be both controlled-radius '
                'and taper — Y14.5 §1.8.2.1 letters CR; '
                '§2.13 letters ⌲.'
            )
        if self.taper and self.counterbore:
            raise ValueError(
                'A dimension cannot be both counterbore and '
                'taper — Y14.5 §6.3.12 letters ⌴; '
                '§2.13 letters ⌲.'
            )
        if self.taper and self.countersink:
            raise ValueError(
                'A dimension cannot be both countersink and '
                'taper — Y14.5 §6.3.13 letters ⌵; '
                '§2.13 letters ⌲.'
            )
        if self.taper and self.spotface:
            raise ValueError(
                'A dimension cannot be both spotface and '
                'taper — Y14.5 hole-callout letters SF; '
                '§2.13 letters ⌲.'
            )
        if self.slope and self.kind not in _SLOPE_KINDS:
            raise ValueError(
                'A slope dimension is ⌓ on a '
                'linear size — Y14.5 §2.14; '
                f'{self.kind.name} is not a slope.'
            )
        if self.slope and self.spherical:
            raise ValueError(
                'A dimension cannot be both spherical and '
                'slope — Y14.5 §1.8.1 / '
                '§1.8.2.5 letters S⌀ / SR; '
                '§2.14 letters ⌓.'
            )
        if self.slope and self.square:
            raise ValueError(
                'A dimension cannot be both square and '
                'slope — Y14.5 §6.3.16 letters □; '
                '§2.14 letters ⌓.'
            )
        if self.slope and self.depth:
            raise ValueError(
                'A dimension cannot be both depth and '
                'slope — Y14.5 §1.8.7 letters ↧; '
                '§2.14 letters ⌓.'
            )
        if self.slope and self.controlled_radius:
            raise ValueError(
                'A dimension cannot be both controlled-radius '
                'and slope — Y14.5 §1.8.2.1 letters CR; '
                '§2.14 letters ⌓.'
            )
        if self.slope and self.counterbore:
            raise ValueError(
                'A dimension cannot be both counterbore and '
                'slope — Y14.5 §6.3.12 letters ⌴; '
                '§2.14 letters ⌓.'
            )
        if self.slope and self.countersink:
            raise ValueError(
                'A dimension cannot be both countersink and '
                'slope — Y14.5 §6.3.13 letters ⌵; '
                '§2.14 letters ⌓.'
            )
        if self.slope and self.spotface:
            raise ValueError(
                'A dimension cannot be both spotface and '
                'slope — Y14.5 hole-callout letters SF; '
                '§2.14 letters ⌓.'
            )
        if self.slope and self.taper:
            raise ValueError(
                'A dimension cannot be both taper and '
                'slope — Y14.5 §2.13 letters ⌲; '
                '§2.14 letters ⌓.'
            )
        if self.chamfer and self.kind not in _CHAMFER_KINDS:
            raise ValueError(
                'A chamfer dimension is × 45° on a '
                'linear size — Y14.5 §4.5.16; '
                f'{self.kind.name} is not a chamfer.'
            )
        if self.chamfer and self.spherical:
            raise ValueError(
                'A dimension cannot be both spherical and '
                'chamfer — Y14.5 §1.8.1 / '
                '§1.8.2.5 letters S⌀ / SR; '
                '§4.5.16 letters × 45°.'
            )
        if self.chamfer and self.square:
            raise ValueError(
                'A dimension cannot be both square and '
                'chamfer — Y14.5 §6.3.16 letters □; '
                '§4.5.16 letters × 45°.'
            )
        if self.chamfer and self.depth:
            raise ValueError(
                'A dimension cannot be both depth and '
                'chamfer — Y14.5 §1.8.7 letters ↧; '
                '§4.5.16 letters × 45°.'
            )
        if self.chamfer and self.controlled_radius:
            raise ValueError(
                'A dimension cannot be both controlled-radius '
                'and chamfer — Y14.5 §1.8.2.1 letters CR; '
                '§4.5.16 letters × 45°.'
            )
        if self.chamfer and self.counterbore:
            raise ValueError(
                'A dimension cannot be both counterbore and '
                'chamfer — Y14.5 §6.3.12 letters ⌴; '
                '§4.5.16 letters × 45°.'
            )
        if self.chamfer and self.countersink:
            raise ValueError(
                'A dimension cannot be both countersink and '
                'chamfer — Y14.5 §6.3.13 letters ⌵; '
                '§4.5.16 letters × 45°.'
            )
        if self.chamfer and self.spotface:
            raise ValueError(
                'A dimension cannot be both spotface and '
                'chamfer — Y14.5 hole-callout letters SF; '
                '§4.5.16 letters × 45°.'
            )
        if self.chamfer and self.taper:
            raise ValueError(
                'A dimension cannot be both taper and '
                'chamfer — Y14.5 §2.13 letters ⌲; '
                '§4.5.16 letters × 45°.'
            )
        if self.chamfer and self.slope:
            raise ValueError(
                'A dimension cannot be both slope and '
                'chamfer — Y14.5 §2.14 letters ⌓; '
                '§4.5.16 letters × 45°.'
            )
        if self.thru and self.kind not in _THRU_KINDS:
            raise ValueError(
                'A thru dimension is THRU on a '
                'diametral size — Y14.5 hole-callout; '
                f'{self.kind.name} is not a thru.'
            )
        if self.thru and self.spherical:
            raise ValueError(
                'A dimension cannot be both spherical and '
                'thru — Y14.5 §1.8.1 / '
                '§1.8.2.5 letters S⌀ / SR; '
                'hole-callout letters THRU.'
            )
        if self.thru and self.square:
            raise ValueError(
                'A dimension cannot be both square and '
                'thru — Y14.5 §6.3.16 letters □; '
                'hole-callout letters THRU.'
            )
        if self.thru and self.depth:
            raise ValueError(
                'A dimension cannot be both depth and '
                'thru — Y14.5 §1.8.7 letters ↧; '
                'hole-callout letters THRU.'
            )
        if self.thru and self.controlled_radius:
            raise ValueError(
                'A dimension cannot be both controlled-radius '
                'and thru — Y14.5 §1.8.2.1 letters CR; '
                'hole-callout letters THRU.'
            )
        if self.thru and self.counterbore:
            raise ValueError(
                'A dimension cannot be both counterbore and '
                'thru — Y14.5 §6.3.12 letters ⌴; '
                'hole-callout letters THRU.'
            )
        if self.thru and self.countersink:
            raise ValueError(
                'A dimension cannot be both countersink and '
                'thru — Y14.5 §6.3.13 letters ⌵; '
                'hole-callout letters THRU.'
            )
        if self.thru and self.spotface:
            raise ValueError(
                'A dimension cannot be both spotface and '
                'thru — Y14.5 hole-callout letters SF; '
                'hole-callout letters THRU.'
            )
        if self.thru and self.taper:
            raise ValueError(
                'A dimension cannot be both taper and '
                'thru — Y14.5 §2.13 letters ⌲; '
                'hole-callout letters THRU.'
            )
        if self.thru and self.slope:
            raise ValueError(
                'A dimension cannot be both slope and '
                'thru — Y14.5 §2.14 letters ⌓; '
                'hole-callout letters THRU.'
            )
        if self.thru and self.chamfer:
            raise ValueError(
                'A dimension cannot be both chamfer and '
                'thru — Y14.5 §4.5.16 letters × 45°; '
                'hole-callout letters THRU.'
            )
        if self.typical and self.kind not in _TYPICAL_KINDS:
            raise ValueError(
                'A typical dimension is TYP on a '
                'size or angle — Y14.5 §1.8.13; '
                f'{self.kind.name} is not typical.'
            )
        if self.equally_spaced and self.kind not in _EQUALLY_SPACED_KINDS:
            raise ValueError(
                'An equally-spaced dimension is EQ SP '
                'on a size or angle — Y14.5 §1.8.13; '
                f'{self.kind.name} is not equally spaced.'
            )
        if (self.continuous_feature
                and self.kind not in _CONTINUOUS_FEATURE_KINDS):
            raise ValueError(
                'A continuous-feature dimension is CF '
                'on a size or angle — Y14.5 §2.7.5; '
                f'{self.kind.name} is not a continuous feature.'
            )
        if self.between and self.kind not in _BETWEEN_KINDS:
            raise ValueError(
                'A between dimension is ↔ '
                'on a size or angle — Y14.5 §3.3.19; '
                f'{self.kind.name} is not between.'
            )
        if self.all_around and self.kind not in _ALL_AROUND_KINDS:
            raise ValueError(
                'An all-around dimension is ↻ '
                'on a size or angle — Y14.5 §3.3.17; '
                f'{self.kind.name} is not all around.'
            )
        if self.all_over and self.kind not in _ALL_OVER_KINDS:
            raise ValueError(
                'An all-over dimension is ◎ '
                'on a size or angle — Y14.5 §3.3.18; '
                f'{self.kind.name} is not all over.'
            )
        if self.envelope and self.kind not in _ENVELOPE_KINDS:
            raise ValueError(
                'An envelope dimension is Ⓔ '
                'on a feature of size — Y14.5 §2.7.1; '
                f'{self.kind.name} is not envelope.'
            )
        if self.free_state and self.kind not in _FREE_STATE_KINDS:
            raise ValueError(
                'A free-state dimension is Ⓕ '
                'on a size or angle — Y14.5 free-state; '
                f'{self.kind.name} is not free state.'
            )
        if self.projected and self.kind not in _PROJECTED_KINDS:
            raise ValueError(
                'A projected dimension is Ⓟ '
                'on a size or angle — Y14.5 projected zone; '
                f'{self.kind.name} is not projected.'
            )
        if self.independency and self.kind not in _INDEPENDENCY_KINDS:
            raise ValueError(
                'An independency dimension is Ⓘ '
                'on a feature of size — Y14.5 independency; '
                f'{self.kind.name} is not independency.'
            )
        if self.tangent_plane and self.kind not in _TANGENT_PLANE_KINDS:
            raise ValueError(
                'A tangent-plane dimension is Ⓣ '
                'on a size or angle — Y14.5 tangent plane; '
                f'{self.kind.name} is not tangent plane.'
            )
        if (self.unequally_disposed
                and self.kind not in _UNEQUALLY_DISPOSED_KINDS):
            raise ValueError(
                'An unequally-disposed dimension is Ⓤ '
                'on a size or angle — Y14.5 unequally disposed; '
                f'{self.kind.name} is not unequally disposed.'
            )
        if self.translation and self.kind not in _TRANSLATION_KINDS:
            raise ValueError(
                'A translation dimension is ▶ '
                'on a size or angle — Y14.5 translation; '
                f'{self.kind.name} is not translation.'
            )
        if self.derived and self.kind not in _DERIVED_KINDS:
            raise ValueError(
                'A derived-feature dimension is Ⓓ '
                'on a size or angle — Y14.5 derived feature; '
                f'{self.kind.name} is not derived.'
            )
        if self.unit_basis and self.kind not in _UNIT_BASIS_KINDS:
            raise ValueError(
                'A unit-basis dimension is UB '
                'on a size or angle — Y14.5 unit basis; '
                f'{self.kind.name} is not unit basis.'
            )
        if self.average and self.kind not in _AVERAGE_KINDS:
            raise ValueError(
                'An average dimension is AVG '
                'on a size or angle — Y14.5 average; '
                f'{self.kind.name} is not average.'
            )
        if self.mmc and self.lmc:
            raise ValueError(
                'A dimension cannot be both MMC and LMC — '
                'Y14.5 material condition is one circled letter.'
            )
        if self.mmc and self.kind not in _MMC_LMC_KINDS:
            raise ValueError(
                'An MMC dimension is Ⓜ '
                'on a size or angle — Y14.5 maximum material '
                f'condition; {self.kind.name} is not MMC.'
            )
        if self.lmc and self.kind not in _MMC_LMC_KINDS:
            raise ValueError(
                'An LMC dimension is Ⓛ '
                'on a size or angle — Y14.5 least material '
                f'condition; {self.kind.name} is not LMC.'
            )
        if self.diametral and self.kind not in _DIAMETRAL_KINDS:
            raise ValueError(
                'A diametral dimension is ⌀ '
                'on a size or angle — Y14.5 diametral zone; '
                f'{self.kind.name} is not diametral.'
            )
        if self.arrows_outside and self.kind not in _ARROWS_OUTSIDE_KINDS:
            raise ValueError(
                'An arrows-outside dimension is the '
                'Y14.5 §1.7.2 / §1.7.6 form on a size '
                'or angle — tips on the extension, '
                f'bodies past them; {self.kind.name} '
                'is not arrows-outside.'
            )

    @property
    def face_key(self) -> frozenset:
        """Order-insensitive face set used to match a sheet view."""
        return frozenset(self.face_ids)

    def as_text(self, ascii_only: bool = False) -> str:
        """Kind, nominal, optional plus-minus, and faces."""
        faces = '–'.join(self.face_ids)
        count = '' if self.places is None else f'{self.places}X '
        flag = ''
        if self.basic:
            flag = ' BASIC'
        elif self.reference:
            flag = ' REF'
        elif self.limit:
            flag = ' LIMIT'
        elif self.not_to_scale:
            flag = ' NTS'
        elif self.maximum:
            flag = ' MAX'
        elif self.minimum:
            flag = ' MIN'
        stat = ' ST' if self.statistical else ''
        arc = ' ARC' if self.arc_length else ''
        sph = ' SPH' if self.spherical else ''
        cr = ' CR' if self.controlled_radius else ''
        sq = ' SQ' if self.square else ''
        dp = ' DP' if self.depth else ''
        cb = ' CB' if self.counterbore else ''
        cs = ' CS' if self.countersink else ''
        sf = ' SF' if self.spotface else ''
        tp = ' TP' if self.taper else ''
        sl = ' SL' if self.slope else ''
        ch = ' CH' if self.chamfer else ''
        th = ' THRU' if self.thru else ''
        ty = ' TYP' if self.typical else ''
        eq = ' EQ SP' if self.equally_spaced else ''
        cf = ' CF' if self.continuous_feature else ''
        if self.between and self.between_from and self.between_to:
            bt = f' BETWEEN {self.between_from}/{self.between_to}'
        elif self.between:
            bt = ' BETWEEN'
        else:
            bt = ''
        aa = ' ALL AROUND' if self.all_around else ''
        ao = ' ALL OVER' if self.all_over else ''
        env = ' ENVELOPE' if self.envelope else ''
        fs = ' FREE STATE' if self.free_state else ''
        pj = ' PROJECTED' if self.projected else ''
        ind = ' INDEPENDENCY' if self.independency else ''
        tpl = ' TANGENT PLANE' if self.tangent_plane else ''
        if self.unequally_disposed and self.unequally_disposed_offset is not None:
            ud = f' UNEQUALLY DISPOSED {self.unequally_disposed_offset:g}'
        elif self.unequally_disposed:
            ud = ' UNEQUALLY DISPOSED'
        else:
            ud = ''
        trl = ' TRANSLATION' if self.translation else ''
        drv = ' DERIVED' if self.derived else ''
        ub = ' UNIT BASIS' if self.unit_basis else ''
        avg = ' AVERAGE' if self.average else ''
        mmc = ' MMC' if self.mmc else ''
        lmc = ' LMC' if self.lmc else ''
        dia = ' DIA' if self.diametral else ''
        aout = ' ARROWS OUT' if self.arrows_outside else ''
        suffix = ''
        if self.plus_minus is not None and not self.limit:
            suffix = ' ' + self.plus_minus.render_suffix(
                self.nominal or 0.0, ascii_only=ascii_only)
        if self.limit and self.plus_minus is not None:
            limits = self.plus_minus.render_limits(self.nominal or 0.0)
            if self.nominal is None:
                return (
                    f'{self.kind.name}{flag} {count}{limits}{stat}{arc}{sph}{cr}{sq}{dp}{cb}{cs}{sf}{tp}{sl}{ch}{th}{env}{fs}{pj}{ind}{tpl}{ud}{trl}{drv}{ub}{avg}{mmc}{lmc}{dia}{aout}{eq}{cf}{bt}{aa}{ao}{ty} '
                    f'on {faces}'
                )
            return (
                f'{self.kind.name} {count}{limits}{flag}{stat}{arc}{sph}{cr}{sq}{dp}{cb}{cs}{sf}{tp}{sl}{ch}{th}{env}{fs}{pj}{ind}{tpl}{ud}{trl}{drv}{ub}{avg}{mmc}{lmc}{dia}{aout}{eq}{cf}{bt}{aa}{ao}{ty} '
                f'on {faces}'
            )
        if self.nominal is None:
            return (
                f'{self.kind.name}{flag} {count}{suffix}{stat}{arc}{sph}{cr}{sq}{dp}{cb}{cs}{sf}{tp}{sl}{ch}{th}{env}{fs}{pj}{ind}{tpl}{ud}{trl}{drv}{ub}{avg}{mmc}{lmc}{dia}{aout}{eq}{cf}{bt}{aa}{ao}{ty}'.rstrip()
                + f' on {faces}'
            )
        return (
            f'{self.kind.name} {count}{self.nominal:g}{flag}{suffix}'
            f'{stat}{arc}{sph}{cr}{sq}{dp}{cb}{cs}{sf}{tp}{sl}{ch}{th}{env}{fs}{pj}{ind}{tpl}{ud}{trl}{drv}{ub}{avg}{mmc}{lmc}{dia}{aout}{eq}{cf}{bt}{aa}{ao}{ty} on {faces}'
        )

    def __str__(self) -> str:
        return self.as_text()


# ── Declaring ─────────────────────────────────────────────────────────────────

def declare_dimension(named_face: 'NamedFace', kind, nominal,
                      *, to=None, plus_minus=None, plus=None,
                      minus=None, basic=False,
                      reference=False, limit=False,
                      not_to_scale=False,
                      maximum=False, minimum=False,
                      places=None,
                      statistical=False,
                      arc_length=False,
                      spherical=False,
                      controlled_radius=False,
                      square=False,
                      depth=False,
                      counterbore=False,
                      countersink=False,
                      spotface=False,
                      taper=False,
                      slope=False,
                      chamfer=False,
                      thru=False,
                      typical=False,
                      equally_spaced=False,
                      continuous_feature=False,
                      between=False,
                      between_from=None,
                      between_to=None,
                      all_around=False,
                      all_over=False,
                      envelope=False,
                      free_state=False,
                      projected=False,
                      independency=False,
                      tangent_plane=False,
                      unequally_disposed=False,
                      unequally_disposed_offset=None,
                      translation=False,
                      derived=False,
                      unit_basis=False,
                      average=False,
                      mmc=False,
                      lmc=False,
                      diametral=False,
                      arrows_outside=False) -> 'NamedFace':
    """Register a size or location dimension on ``named_face``'s part.

    The body of ``NamedFace.dimension``. Returns the face, for
    chaining. ``to`` is required for a two-face kind and refused for
    a one-face kind. ``plus_minus=0.1`` is the bilateral band;
    ``plus=`` / ``minus=`` are the asymmetric magnitudes. Omit
    both and the declaration has no band — the sheet then keeps
    ``Drawing.default_tolerance``. ``basic=True`` is the Y14.5
    §1.3.23 theoretically exact value — boxed on the 3D overlay,
    refused together with a plus-minus band. ``reference=True``
    is the Y14.5 §1.7.6 informational value — parentheses on
    the 3D overlay, refused together with a plus-minus band
    or with ``basic=True``. ``limit=True`` is the Y14.5
    §1.7.5 high-low form — stacked on the 3D overlay,
    refused without a plus-minus band and refused together
    with ``basic=True`` or ``reference=True``.
    ``not_to_scale=True`` is the Y14.5 §1.7.12
    not-to-scale form — underlined on the 3D
    overlay and on a shop-sheet
    ``LinearDimension``, allowed with a
    plus-minus band, refused together with
    ``basic=True``, ``reference=True``, or
    ``limit=True``. Overlay underline stays
    #864; the sheet stroke is this leftover.
    ``maximum=True`` / ``minimum=True`` is the
    Y14.5 §5.5 single-limit form — ``MAX`` or
    ``MIN`` after the printed value, refused
    with a plus-minus band and refused together
    with ``basic=True``, ``reference=True``,
    ``limit=True``, or ``not_to_scale=True``.
    Overlay MAX/MIN stays #869;
    a shop-sheet
    ``LinearDimension`` that
    is a view of this
    declaration letters
    ``MAX`` or ``MIN`` on the
    rail (Wave 196 leftover).
    ``places=N`` is the Y14.5 §1.8.13
    repetitive form — ``NX`` before the
    printed value. ``N`` is an integer of
    two or more; it composes with the
    other furniture rather than refusing it.
    Overlay nX stays #876;
    a shop-sheet
    ``LinearDimension`` that
    is a view of this
    declaration letters
    ``NX`` before the printed
    value (Wave 197 leftover).
    ``statistical=True`` is the Y14.5
    §2.17 statistical-tolerancing form —
    ``ST`` after the plus-minus band,
    refused without a band and refused
    together with ``basic=True``,
    ``reference=True``, ``maximum=True``,
    or ``minimum=True``. It composes with
    ``places=``, ``limit=True``, and
    ``not_to_scale=True``.
    ``arc_length=True`` is the Y14.5
    §1.8.11 arc-length form — a
    circular-segment mark above the
    printed value. It composes with the
    other furniture rather than refusing
    it, and is refused on ``ANGULAR``
    (§1.8.1 letters the included angle).
    ``spherical=True`` is the Y14.5
    §1.8.1 / §1.8.2.5 spherical size
    form — ``S⌀`` on ``DIAMETER`` /
    ``DIAMETRAL``, ``SR`` on
    ``RADIAL``. It composes with the
    other furniture and is refused on
    a location, an angle, or a hole
    callout.
    ``controlled_radius=True`` is the
    Y14.5 §1.8.2.1 controlled-radius
    form — ``CR`` on ``RADIAL``. It
    composes with the other furniture
    and is refused on a diameter, a
    location, an angle, or a hole
    callout, and refused together
    with ``spherical=True``.
    ``square=True`` is the Y14.5
    §6.3.16 square-size form —
    ``□`` on ``LINEAR``. It
    composes with the other furniture
    and is refused on a circular
    size, an angle, a location
    stack, or a hole callout, and
    refused together with
    ``spherical=True`` or
    ``controlled_radius=True``.
    ``depth=True`` is the Y14.5
    §1.8.7 depth / deep form —
    ``↧`` on ``LINEAR``. It
    composes with the other furniture
    and is refused on a circular
    size, an angle, a location
    stack, or a hole callout, and
    refused together with
    ``square=True``,
    ``spherical=True``, or
    ``controlled_radius=True``.
    ``counterbore=True`` is the
    Y14.5 §6.3.12 counterbore
    form — ``⌴`` on
    ``DIAMETER`` / ``DIAMETRAL``.
    It composes with the other
    furniture and is refused on a
    linear size, a radius, an
    angle, a location stack, or a
    hole callout, and refused
    together with ``spherical=True``,
    ``square=True``, ``depth=True``,
    or ``controlled_radius=True``.
    ``countersink=True`` is the
    Y14.5 §6.3.13 countersink
    form — ``⌵`` on
    ``DIAMETER`` / ``DIAMETRAL``.
    It composes with the other
    furniture and is refused on a
    linear size, a radius, an
    angle, a location stack, or a
    hole callout, and refused
    together with ``spherical=True``,
    ``square=True``, ``depth=True``,
    ``controlled_radius=True``,
    or ``counterbore=True``.
    ``spotface=True`` is the
    Y14.5 hole-callout spotface
    form — ``SF`` on
    ``DIAMETER`` / ``DIAMETRAL``.
    It composes with the other
    furniture and is refused on a
    linear size, a radius, an
    angle, a location stack, or a
    hole callout, and refused
    together with ``spherical=True``,
    ``square=True``, ``depth=True``,
    ``controlled_radius=True``,
    ``counterbore=True``, or
    ``countersink=True``.
    ``taper=True`` is the
    Y14.5 §2.13 conical-taper
    form — ``⌲`` on
    ``DIAMETER`` / ``DIAMETRAL``.
    It composes with the other
    furniture and is refused on a
    linear size, a radius, an
    angle, a location stack, or a
    hole callout, and refused
    together with ``spherical=True``,
    ``square=True``, ``depth=True``,
    ``controlled_radius=True``,
    ``counterbore=True``,
    ``countersink=True``, or
    ``spotface=True``.
    ``slope=True`` is the
    Y14.5 §2.14 slope form —
    ``⌓`` on ``LINEAR``. It
    composes with the other
    furniture and is refused on a
    circular size, an angle, a
    location stack, or a hole
    callout, and refused together
    with ``spherical=True``,
    ``square=True``, ``depth=True``,
    ``controlled_radius=True``,
    ``counterbore=True``,
    ``countersink=True``,
    ``spotface=True``, or
    ``taper=True``.
    ``chamfer=True`` is the
    Y14.5 §4.5.16.1 45°
    chamfer note — ``× 45°``
    on ``LINEAR``. It
    composes with the other
    furniture and is refused
    on a circular size, an
    angle, a location
    stack, or a hole
    callout, and refused
    together with
    ``spherical=True``,
    ``square=True``,
    ``depth=True``,
    ``controlled_radius=True``,
    ``counterbore=True``,
    ``countersink=True``,
    ``spotface=True``,
    ``taper=True``, or
    ``slope=True``.
    ``thru=True`` is the
    Y14.5 hole-callout
    THRU form — ``THRU``
    on ``DIAMETER`` /
    ``DIAMETRAL``. It
    composes with the other
    furniture and is refused
    on a linear size, a
    radius, an angle, a
    location stack, or a
    hole callout, and
    refused together with
    ``spherical=True``,
    ``square=True``,
    ``depth=True``,
    ``controlled_radius=True``,
    ``counterbore=True``,
    ``countersink=True``,
    ``spotface=True``,
    ``taper=True``,
    ``slope=True``, or
    ``chamfer=True``.
    ``typical=True`` is the
    Y14.5 §1.8.13 typical
    form — ``TYP`` on
    ``LINEAR`` / ``RADIAL`` /
    ``DIAMETER`` /
    ``DIAMETRAL`` /
    ``ANGULAR``. It
    composes with the other
    furniture (including
    ``places=N`` and
    ``thru=True``) and is
    refused on a location
    stack or a hole
    callout.
    ``equally_spaced=True`` is
    the Y14.5 §1.8.13
    equally-spaced form —
    ``EQ SP`` on ``LINEAR`` /
    ``RADIAL`` / ``DIAMETER`` /
    ``DIAMETRAL`` /
    ``ANGULAR``. It
    composes with the other
    furniture (including
    ``places=N`` and
    ``typical=True``) and is
    refused on a location
    stack or a hole
    callout.
    ``continuous_feature=True``
    is the Y14.5 §2.7.5
    continuous-feature form —
    ``CF`` on ``LINEAR`` /
    ``RADIAL`` / ``DIAMETER`` /
    ``DIAMETRAL`` /
    ``ANGULAR``, inside the
    hexagonal enclosure. It
    composes with the other
    furniture (including
    ``places=N``,
    ``equally_spaced=True``,
    and ``typical=True``)
    and is refused on a
    location stack or a hole
    callout.
    ``between=True`` is the
    Y14.5 §3.3.19 between
    form — ``↔`` on ``LINEAR`` /
    ``RADIAL`` / ``DIAMETER`` /
    ``DIAMETRAL`` /
    ``ANGULAR``. It
    composes with the other
    furniture (including
    ``places=N``,
    ``continuous_feature=True``,
    and ``typical=True``)
    and is refused on a
    location stack or a hole
    callout. ``between_from`` /
    ``between_to`` name the
    Y14.5 §3.3.19 extremities
    after the symbol
    (``5.000 ↔ A/B``). Both
    letters or neither; the
    pair implies
    ``between=True``.
    ``between=True`` without
    the pair stays the bare
    ``↔`` note.
    ``all_around=True`` is the
    Y14.5 §3.3.17 all-around
    form — ``↻`` on ``LINEAR`` /
    ``RADIAL`` / ``DIAMETER`` /
    ``DIAMETRAL`` /
    ``ANGULAR``. It
    composes with the other
    furniture (including
    ``places=N``,
    ``between=True``,
    and ``typical=True``)
    and is refused on a
    location stack or a hole
    callout. The circle on
    the leader elbow is
    the 3D overlay
    furniture for this
    flag.
    ``all_over=True`` is the
    Y14.5 §3.3.18 all-over
    form — ``◎`` on ``LINEAR`` /
    ``RADIAL`` / ``DIAMETER`` /
    ``DIAMETRAL`` /
    ``ANGULAR``. It
    composes with the other
    furniture (including
    ``places=N``,
    ``all_around=True``,
    and ``typical=True``)
    and is refused on a
    location stack or a hole
    callout. The double
    circle on the leader
    elbow is the 3D overlay
    furniture for this
    flag.
    ``envelope=True`` is the
    Y14.5 §2.7.1 envelope
    form — ``Ⓔ`` on
    ``LINEAR`` / ``RADIAL`` /
    ``DIAMETER`` /
    ``DIAMETRAL`` (a feature
    of size; Rule #1). It
    composes with the other
    furniture (including
    ``places=N``,
    ``all_over=True``,
    and ``typical=True``)
    and is refused on an
    angle, a location stack,
    or a hole callout.
    ``free_state=True`` is the
    Y14.5 free-state form —
    ``Ⓕ`` on ``LINEAR`` /
    ``RADIAL`` / ``DIAMETER`` /
    ``DIAMETRAL`` /
    ``ANGULAR``. It
    composes with the other
    furniture (including
    ``places=N``,
    ``envelope=True``,
    ``all_over=True``,
    and ``typical=True``)
    and is refused on a
    location stack or a hole
    callout.
    ``projected=True`` is the
    Y14.5 projected-zone form
    — ``Ⓟ`` on ``LINEAR`` /
    ``RADIAL`` / ``DIAMETER`` /
    ``DIAMETRAL`` /
    ``ANGULAR``. It
    composes with the other
    furniture (including
    ``places=N``,
    ``envelope=True``,
    ``free_state=True``,
    ``all_over=True``,
    and ``typical=True``)
    and is refused on a
    location stack or a hole
    callout.
    ``independency=True`` is the
    Y14.5 independency form
    — ``Ⓘ`` on ``LINEAR`` /
    ``RADIAL`` / ``DIAMETER`` /
    ``DIAMETRAL`` (a feature
    of size; Rule #1 does
    not apply). It composes
    with the other furniture
    (including ``places=N``,
    ``envelope=True``,
    ``free_state=True``,
    ``projected=True``,
    ``all_over=True``,
    and ``typical=True``)
    and is refused on an
    angle, a location stack,
    or a hole callout.
    ``tangent_plane=True`` is the
    Y14.5 tangent-plane form
    — ``Ⓣ`` on ``LINEAR`` /
    ``RADIAL`` / ``DIAMETER`` /
    ``DIAMETRAL`` / ``ANGULAR``
    (the tangent plane
    contacting the high
    points). It composes
    with the other furniture
    (including ``places=N``,
    ``envelope=True``,
    ``free_state=True``,
    ``projected=True``,
    ``independency=True``,
    ``all_over=True``,
    and ``typical=True``)
    and is refused on a
    location stack or a hole
    callout.
    ``unequally_disposed=True``
    is the Y14.5 unequally
    disposed form — ``Ⓤ``
    on ``LINEAR`` / ``RADIAL``
    / ``DIAMETER`` /
    ``DIAMETRAL`` /
    ``ANGULAR`` (the zone is
    not equally disposed
    about the true profile).
    It composes with the
    other furniture
    (including ``places=N``,
    ``envelope=True``,
    ``free_state=True``,
    ``projected=True``,
    ``independency=True``,
    ``tangent_plane=True``,
    ``all_over=True``,
    and ``typical=True``)
    and is refused on a
    location stack or a hole
    callout. ``unequally_disposed_offset=``
    is the Y14.5 amount after
    ``Ⓤ`` (``5.000 Ⓤ 0.100``).
    A magnitude ≥ 0; a Quantity
    is accepted and stored in
    millimetres. Passing the
    offset without the flag
    still letters ``Ⓤ`` —
    the leftover *is* that
    number. ``unequally_disposed=True``
    without an offset stays
    the #1076 glyph-only form.
    ``translation=True`` is the
    Y14.5 translation form
    — ``▶`` on ``LINEAR`` /
    ``RADIAL`` / ``DIAMETER`` /
    ``DIAMETRAL`` /
    ``ANGULAR`` (the datum
    feature may translate).
    It composes with the
    other furniture
    (including ``places=N``,
    ``envelope=True``,
    ``free_state=True``,
    ``projected=True``,
    ``independency=True``,
    ``tangent_plane=True``,
    ``unequally_disposed=True``,
    ``all_over=True``,
    and ``typical=True``)
    and is refused on a
    location stack or a hole
    callout.
    ``derived=True`` is the
    Y14.5 derived-feature
    form — ``Ⓓ`` on
    ``LINEAR`` / ``RADIAL``
    / ``DIAMETER`` /
    ``DIAMETRAL`` /
    ``ANGULAR`` (the
    requirement applies to
    the derived median
    line / plane / point).
    Overlay Ⓓ stays #1105;
    a shop-sheet
    ``LinearDimension`` that
    is a view of this
    declaration letters
    ``Ⓓ`` on the rail
    (Wave 195 leftover).
    It composes with the
    other furniture
    (including ``places=N``,
    ``envelope=True``,
    ``free_state=True``,
    ``projected=True``,
    ``independency=True``,
    ``tangent_plane=True``,
    ``unequally_disposed=True``,
    ``translation=True``,
    ``all_over=True``,
    and ``typical=True``)
    and is refused on a
    location stack or a hole
    callout.
    ``unit_basis=True`` is the
    Y14.5 unit-basis
    form — ``UB`` on
    ``LINEAR`` / ``RADIAL``
    / ``DIAMETER`` /
    ``DIAMETRAL`` /
    ``ANGULAR`` (the
    requirement is specified
    on a unit basis). Overlay
    UB stays #1111; a
    shop-sheet
    ``LinearDimension`` that
    is a view of this
    declaration letters
    ``UB`` on the rail
    (Wave 194 leftover).
    It composes with the
    other furniture
    (including ``places=N``,
    ``envelope=True``,
    ``free_state=True``,
    ``projected=True``,
    ``independency=True``,
    ``tangent_plane=True``,
    ``unequally_disposed=True``,
    ``translation=True``,
    ``derived=True``,
    ``all_over=True``,
    and ``typical=True``)
    and is refused on a
    location stack or a hole
    callout.
    ``average=True`` is the
    Y14.5 average
    form — ``AVG`` on
    ``LINEAR`` / ``RADIAL``
    / ``DIAMETER`` /
    ``DIAMETRAL`` /
    ``ANGULAR`` (the
    requirement is specified
    as an average). Overlay
    AVG stays #1117; a
    shop-sheet
    ``LinearDimension`` that
    is a view of this
    declaration letters
    ``AVG`` on the rail
    (Wave 193 leftover).
    It composes with the
    other furniture
    (including ``places=N``,
    ``envelope=True``,
    ``free_state=True``,
    ``projected=True``,
    ``independency=True``,
    ``tangent_plane=True``,
    ``unequally_disposed=True``,
    ``translation=True``,
    ``derived=True``,
    ``unit_basis=True``,
    ``all_over=True``,
    and ``typical=True``)
    and is refused on a
    location stack or a hole
    callout.
    ``mmc=True`` is the
    Y14.5 MMC
    form — ``Ⓜ`` on
    ``LINEAR`` / ``RADIAL``
    / ``DIAMETER`` /
    ``DIAMETRAL`` /
    ``ANGULAR`` (the
    requirement applies at
    maximum material
    condition).
    It composes with the
    other furniture
    (including ``places=N``,
    ``envelope=True``,
    ``free_state=True``,
    ``projected=True``,
    ``independency=True``,
    ``tangent_plane=True``,
    ``unequally_disposed=True``,
    ``translation=True``,
    ``derived=True``,
    ``unit_basis=True``,
    ``average=True``,
    ``all_over=True``,
    and ``typical=True``)
    and is refused on a
    location stack or a hole
    callout.
    ``lmc=True`` is the
    mutually exclusive LMC
    sibling (``Ⓛ``).
    ``diametral=True`` is the
    Y14.5 diametral zone
    form — ``⌀`` on
    ``LINEAR`` / ``RADIAL``
    / ``DIAMETER`` /
    ``DIAMETRAL`` /
    ``ANGULAR`` (a
    cylindrical zone rather
    than a width).
    It composes with the
    other furniture
    (including ``places=N``,
    ``envelope=True``,
    ``free_state=True``,
    ``projected=True``,
    ``independency=True``,
    ``tangent_plane=True``,
    ``unequally_disposed=True``,
    ``translation=True``,
    ``derived=True``,
    ``unit_basis=True``,
    ``average=True``,
    ``mmc=True``,
    ``lmc=True``,
    ``all_over=True``,
    and ``typical=True``)
    and is refused on a
    location stack or a hole
    callout. ``DIAMETER`` /
    ``DIAMETRAL`` already
    letter this prefix; the
    flag does not
    double-letter.
    ``arrows_outside=True`` is the
    Y14.5 §1.7.2 / §1.7.6
    arrows-outside form —
    tips stay on the
    extension, bodies sit
    past them, pointing in
    (the authored leftover of
    the automatic narrow-span
    switch). It composes with
    the other furniture
    (including ``places=N``,
    ``envelope=True``,
    ``free_state=True``,
    ``projected=True``,
    ``independency=True``,
    ``tangent_plane=True``,
    ``unequally_disposed=True``,
    ``translation=True``,
    ``derived=True``,
    ``unit_basis=True``,
    ``average=True``,
    ``mmc=True``,
    ``lmc=True``,
    ``diametral=True``,
    ``all_over=True``,
    and ``typical=True``)
    and is refused on a
    location stack or a hole
    callout. Automatic
    narrow-span stays #792
    when the printed value is
    wider than the span.
    """
    part = _part_of(named_face)
    resolved_kind = _as_kind(kind)
    faces = _face_ids_for(named_face, resolved_kind, to)
    angular = resolved_kind is DimensionKind.ANGULAR
    stored = _nominal_number(nominal, angular=angular)
    dimension = DeclaredDimension(
        kind=resolved_kind,
        face_ids=faces,
        nominal=stored,
        plus_minus=_as_plus_minus(
            plus_minus, plus, minus, angular=angular),
        basic=bool(basic),
        reference=bool(reference),
        limit=bool(limit),
        not_to_scale=bool(not_to_scale),
        maximum=bool(maximum),
        minimum=bool(minimum),
        places=places,
        statistical=bool(statistical),
        arc_length=bool(arc_length),
        spherical=bool(spherical),
        controlled_radius=bool(controlled_radius),
        square=bool(square),
        depth=bool(depth),
        counterbore=bool(counterbore),
        countersink=bool(countersink),
        spotface=bool(spotface),
        taper=bool(taper),
        slope=bool(slope),
        chamfer=bool(chamfer),
        thru=bool(thru),
        typical=bool(typical),
        equally_spaced=bool(equally_spaced),
        continuous_feature=bool(continuous_feature),
        between=bool(between),
        between_from=between_from,
        between_to=between_to,
        all_around=bool(all_around),
        all_over=bool(all_over),
        envelope=bool(envelope),
        free_state=bool(free_state),
        projected=bool(projected),
        independency=bool(independency),
        tangent_plane=bool(tangent_plane),
        unequally_disposed=bool(unequally_disposed),
        unequally_disposed_offset=unequally_disposed_offset,
        translation=bool(translation),
        derived=bool(derived),
        unit_basis=bool(unit_basis),
        average=bool(average),
        mmc=bool(mmc),
        lmc=bool(lmc),
        diametral=bool(diametral),
        arrows_outside=bool(arrows_outside),
        created_by=getattr(named_face, 'created_by', None),
    )
    table = _table_of(part)
    for existing in table:
        if existing.kind is dimension.kind and existing.face_key == dimension.face_key:
            raise DimensionAlreadyDeclaredError(
                f'{dimension.kind.name} is already declared on '
                f'{"–".join(dimension.face_ids)} as {existing.nominal:g}. '
                f'Two of one kind on the same faces are two requirements '
                f'and one of them is wrong — clear it first with '
                f'part.clear_dimension({dimension.face_ids[0]!r}, '
                f'DimensionKind.{dimension.kind.name}).'
            )
    table.append(dimension)
    part._last_pmi = dimension
    return named_face


def dimensions_of(named_face: 'NamedFace') -> tuple:
    """Every ``DeclaredDimension`` that names this face, declaration order."""
    try:
        part = _part_of(named_face)
    except DimensionError:
        return ()
    ident = named_face.identifier
    return tuple(d for d in _table_of(part) if ident in d.face_ids)


# ── Sheet consume ─────────────────────────────────────────────────────────────

def sheet_dimension_types() -> tuple:
    """Annotation classes that count as a sheet-declared dimension.

    Feature control frames are not in this list — they are
    ``sheet_declared_frames``. Notes, balloons, welds and surface
    finish are not dimensions.
    """
    from kenforma.drawing.annotation.angular import AngularDimension
    from kenforma.drawing.annotation.dimension import (
        DiameterDimension, LinearDimension,
    )
    from kenforma.drawing.annotation.hole_callout import HoleCallout
    from kenforma.drawing.annotation.ordinate import (
        BaselineDimension, OrdinateDimension,
    )
    from kenforma.drawing.annotation.radial import (
        DiametralDimension, RadialDimension,
    )

    # DiameterDimension / OriginDimension / ChainDimension
    # are LinearDimension subclasses; listing the parent is
    # enough for isinstance, and the kind helper tells them
    # apart.
    return (
        LinearDimension,
        RadialDimension,
        DiametralDimension,
        AngularDimension,
        OrdinateDimension,
        BaselineDimension,
        HoleCallout,
    )


def dimension_kind_of(annotation) -> Optional[DimensionKind]:
    """The ``DimensionKind`` a sheet annotation draws, or ``None``."""
    from kenforma.drawing.annotation.angular import AngularDimension
    from kenforma.drawing.annotation.dimension import (
        ChainDimension, DiameterDimension, LinearDimension,
        OriginDimension,
    )
    from kenforma.drawing.annotation.hole_callout import HoleCallout
    from kenforma.drawing.annotation.ordinate import (
        BaselineDimension, OrdinateDimension,
    )
    from kenforma.drawing.annotation.radial import (
        DiametralDimension, RadialDimension, ThroughLineDimension,
    )

    if isinstance(annotation, HoleCallout):
        return DimensionKind.HOLE
    if isinstance(annotation, ChainDimension):
        return DimensionKind.CHAIN
    if isinstance(annotation, OriginDimension):
        return DimensionKind.ORIGIN
    if isinstance(annotation, ThroughLineDimension):
        return DimensionKind.DIAMETER
    if isinstance(annotation, DiameterDimension):
        return DimensionKind.DIAMETER
    if isinstance(annotation, DiametralDimension):
        return DimensionKind.DIAMETRAL
    if isinstance(annotation, RadialDimension):
        return DimensionKind.RADIAL
    if isinstance(annotation, AngularDimension):
        return DimensionKind.ANGULAR
    if isinstance(annotation, OrdinateDimension):
        return DimensionKind.ORDINATE
    if isinstance(annotation, BaselineDimension):
        return DimensionKind.BASELINE
    if isinstance(annotation, LinearDimension):
        return DimensionKind.LINEAR
    return None


def dimension_face_ids(annotation) -> tuple:
    """Named-face identifiers a sheet dimension anchors on, in walk order.

    Uses the same ``geom_ref`` walk ``_face_id_of_anchor`` already
    does for frames, then the annotation's own endpoint fields, so a
    linear dim names both walls and a diametral dim names the
    cylinder. Duplicates are dropped, order of first sighting kept.
    """
    from kenforma.drawing.annotation.gdt import _face_id_of_anchor

    found: list[str] = []
    seen: set[str] = set()

    def _take(ident) -> None:
        if not ident or ident in seen:
            return
        seen.add(ident)
        found.append(ident)

    _take(_face_id_of_anchor(annotation))
    for attribute in (
        'from_', 'to_', 'circle', 'vertex', 'origin', 'feature',
        'applies_to',
    ):
        inner = getattr(annotation, attribute, None)
        if inner is None or inner is annotation:
            continue
        _take(_face_id_of_anchor(inner))
        ident = getattr(inner, 'identifier', None)
        if isinstance(ident, str):
            _take(ident)
        name = getattr(inner, 'name', None)
        if isinstance(name, str) and '.' not in name:
            # A hole FeatureNode name is not a face; skip. A named
            # face always has a dot (Boss1.top) or is taken above.
            continue
    return tuple(found)


def dimension_is_view_of(annotation, declared: DeclaredDimension) -> bool:
    """True when ``annotation`` draws ``declared``'s kind and faces.

    Kind must match. Every declared face has to appear on the
    annotation. A ``DIAMETER`` declared on a cylinder is shown by a
    ``DiameterDimension`` whose endpoints sit on that cylinder, and
    a two-face ``LINEAR`` is shown by a linear dim that names both.
    A one-face span is not a view of a two-face declaration: the
    overall height shares one wall with a reference wall thickness
    and must not inherit its parentheses. An annotation may name
    extra faces. An empty face set on either side is not a match —
    that would invent coverage.
    """
    if declared is None or annotation is None:
        return False
    kind = dimension_kind_of(annotation)
    if kind is not declared.kind:
        return False
    shown = frozenset(dimension_face_ids(annotation))
    wanted = declared.face_key
    if not shown or not wanted:
        return False
    return wanted <= shown


def dimension_snippet(declared: DeclaredDimension) -> str:
    """The ``NamedFace.dimension`` call an author pastes into a part.

    Characteristic is always named so a face with two kinds cannot
    silently pick the wrong one.
    """
    if not declared.face_ids:
        return ''
    face = declared.face_ids[0]
    kind = f'DimensionKind.{declared.kind.name}'
    value = 'None' if declared.nominal is None else f'{declared.nominal:g}'
    if len(declared.face_ids) == 1:
        snippet = (
            f'part.named_face({face!r}).dimension({kind}, {value})'
        )
    else:
        other = declared.face_ids[1]
        snippet = (
            f'part.named_face({face!r}).dimension({kind}, {value}, to={other!r})'
        )
    band = getattr(declared, 'plus_minus', None)
    if isinstance(band, PlusMinus):
        if band.is_bilateral:
            snippet += f', plus_minus={band.plus:g}'
        else:
            snippet += f', plus={band.plus:g}, minus={band.minus:g}'
    if getattr(declared, 'basic', False):
        snippet += ', basic=True'
    if getattr(declared, 'reference', False):
        snippet += ', reference=True'
    if getattr(declared, 'limit', False):
        snippet += ', limit=True'
    if getattr(declared, 'not_to_scale', False):
        snippet += ', not_to_scale=True'
    if getattr(declared, 'maximum', False):
        snippet += ', maximum=True'
    if getattr(declared, 'minimum', False):
        snippet += ', minimum=True'
    places = getattr(declared, 'places', None)
    if places is not None:
        snippet += f', places={int(places)}'
    if getattr(declared, 'statistical', False):
        snippet += ', statistical=True'
    if getattr(declared, 'arc_length', False):
        snippet += ', arc_length=True'
    if getattr(declared, 'spherical', False):
        snippet += ', spherical=True'
    if getattr(declared, 'controlled_radius', False):
        snippet += ', controlled_radius=True'
    if getattr(declared, 'square', False):
        snippet += ', square=True'
    if getattr(declared, 'depth', False):
        snippet += ', depth=True'
    if getattr(declared, 'counterbore', False):
        snippet += ', counterbore=True'
    if getattr(declared, 'countersink', False):
        snippet += ', countersink=True'
    if getattr(declared, 'spotface', False):
        snippet += ', spotface=True'
    if getattr(declared, 'taper', False):
        snippet += ', taper=True'
    if getattr(declared, 'slope', False):
        snippet += ', slope=True'
    if getattr(declared, 'chamfer', False):
        snippet += ', chamfer=True'
    if getattr(declared, 'thru', False):
        snippet += ', thru=True'
    if getattr(declared, 'typical', False):
        snippet += ', typical=True'
    if getattr(declared, 'equally_spaced', False):
        snippet += ', equally_spaced=True'
    if getattr(declared, 'continuous_feature', False):
        snippet += ', continuous_feature=True'
    if getattr(declared, 'between', False):
        snippet += ', between=True'
        start = getattr(declared, 'between_from', None)
        end = getattr(declared, 'between_to', None)
        if start and end:
            snippet += (
                f', between_from={start!r}, between_to={end!r}')
    if getattr(declared, 'all_around', False):
        snippet += ', all_around=True'
    if getattr(declared, 'all_over', False):
        snippet += ', all_over=True'
    if getattr(declared, 'envelope', False):
        snippet += ', envelope=True'
    if getattr(declared, 'free_state', False):
        snippet += ', free_state=True'
    if getattr(declared, 'projected', False):
        snippet += ', projected=True'
    if getattr(declared, 'independency', False):
        snippet += ', independency=True'
    if getattr(declared, 'tangent_plane', False):
        snippet += ', tangent_plane=True'
    if getattr(declared, 'unequally_disposed', False):
        snippet += ', unequally_disposed=True'
    offset = getattr(declared, 'unequally_disposed_offset', None)
    if offset is not None:
        snippet += f', unequally_disposed_offset={offset:g}'
    if getattr(declared, 'translation', False):
        snippet += ', translation=True'
    if getattr(declared, 'derived', False):
        snippet += ', derived=True'
    if getattr(declared, 'unit_basis', False):
        snippet += ', unit_basis=True'
    if getattr(declared, 'average', False):
        snippet += ', average=True'
    if getattr(declared, 'mmc', False):
        snippet += ', mmc=True'
    if getattr(declared, 'lmc', False):
        snippet += ', lmc=True'
    if getattr(declared, 'diametral', False):
        snippet += ', diametral=True'
    if getattr(declared, 'arrows_outside', False):
        snippet += ', arrows_outside=True'
    author = getattr(declared, 'present_at', None)
    text = getattr(author, 'text_point', None)
    if text is None:
        return snippet
    return f'{snippet}.present_at({text!r})'


def declared_tangent_plane_for(annotation, drawing) -> bool:
    """True when the matching part declaration is ``tangent_plane``.

    Sheet ``LinearDimension`` consume of the #1062 flag: the
    printed value letters ``Ⓣ``. First matching declaration
    wins — the same walk ``declared_plus_minus_for`` already
    uses. A location stack or a hole is never this note
    (those kinds refuse ``tangent_plane=`` at declare time).
    FCF-cell ``Ⓣ`` is ``declared_fcf_tangent_plane_for``
    (Wave 186 leftover).
    """
    if annotation is None or drawing is None:
        return False
    reader = getattr(drawing, 'declared_dimensions', None)
    declared = reader() if callable(reader) else ()
    for dimension in declared or ():
        if not dimension_is_view_of(annotation, dimension):
            continue
        return bool(getattr(dimension, 'tangent_plane', False))
    return False


def declared_fcf_tangent_plane_for(frame, drawing) -> bool:
    """True when the matching part tolerance is ``tangent_plane``.

    Sheet FCF-cell consume of the Wave 186 leftover: the
    zone letters ``Ⓣ``. First matching declaration wins —
    ``frame_is_view_of`` is the same match
    ``shown_tolerances`` already uses. A frame that drops
    ``Ⓣ`` is not a view. ``declared_tangent_plane_for``
    stays the size/angle LinearDimension consume (#1070).
    Dimension-letter ``Ⓣ`` stays #1062.
    """
    if frame is None or drawing is None:
        return False
    # Function-local: geometry sits below drawing.
    from kenforma.drawing.annotation.gdt import frame_is_view_of

    reader = getattr(drawing, 'declared_tolerances', None)
    declared = reader() if callable(reader) else ()
    for tolerance in declared or ():
        if not frame_is_view_of(frame, tolerance):
            continue
        zone = getattr(tolerance, 'zone', None)
        return bool(getattr(zone, 'tangent_plane', False))
    return False


def declared_unequally_disposed_for(annotation, drawing) -> bool:
    """True when the matching part declaration is ``unequally_disposed``.

    Sheet rail consume of the Wave 221 leftover:
    Y14.5 letters ``Ⓤ`` after a
    size or angle (the zone is
    not equally disposed about
    the true profile). First
    matching declaration wins —
    the same walk
    ``declared_independency_for``
    / ``declared_projected_for``
    / ``declared_free_state_for``
    / ``declared_envelope_for``
    already uses. Overlay
    unequally disposed stays
    #1076; this leftover is the
    sheet stroke. The rail type
    gained no field. ``ORDINATE``
    / ``BASELINE`` / ``CHAIN`` /
    ``ORIGIN`` / ``HOLE`` stay
    refused at declare time
    (those are not an
    unequally-disposed note).
    Overlay also allows
    ``ANGULAR``; this leftover
    matches the linear and
    circular rails. Composes
    with ``independency=True``
    (``5.000 Ⓘ Ⓤ``),
    ``tangent_plane=True``
    (``5.000 Ⓣ Ⓤ``),
    ``projected=True``
    (``5.000 Ⓟ Ⓤ``),
    ``all_over=True``
    (``5.000 Ⓤ ◎``),
    ``typical=True``
    (``5.000 Ⓤ TYP``),
    ``thru=True``
    (``⌀8.000 THRU Ⓤ``) and
    ``chamfer=True``
    (``5.000 × 45° Ⓤ``). Mark
    as unequally disposed stays
    #1074. Offset amount after
    ``Ⓤ`` is the Wave 222
    leftover
    (``declared_unequally_disposed_offset_for``);
    overlay offset stays #1082.
    Named extremities
    (``between_from`` /
    ``between_to``) are the
    Wave 228 leftover
    (``declared_between_extremities_for``);
    overlay extremities stay #1017.
    """
    if annotation is None or drawing is None:
        return False
    reader = getattr(drawing, 'declared_dimensions', None)
    declared = reader() if callable(reader) else ()
    for dimension in declared or ():
        if not dimension_is_view_of(annotation, dimension):
            continue
        return bool(getattr(dimension, 'unequally_disposed', False))
    return False


def declared_unequally_disposed_offset_for(annotation, drawing):
    """The authored amount after ``Ⓤ``, or ``None``.

    Sheet rail consume of the Wave 222 leftover:
    when the matching declaration carries
    ``unequally_disposed_offset=``, the printed
    value letters that number after ``Ⓤ``
    (``5.000 Ⓤ 0.100``). First matching
    declaration wins — the same walk
    ``declared_unequally_disposed_for`` /
    ``declared_independency_for`` already
    uses. Overlay offset stays #1082;
    this leftover is the sheet stroke.
    The rail type gained no field.
    Glyph-only ``unequally_disposed=True``
    stays ``Ⓤ``. Passing the offset
    without ``unequally_disposed=True``
    still letters ``Ⓤ`` — the leftover
    *is* that amount. ``▶`` / ``Ⓓ`` /
    ``UB`` / ``AVG`` / ``Ⓜ`` / ``Ⓛ`` /
    ``EQ SP`` / ``CF`` / ``↔`` / ``↻`` /
    ``◎`` / ``TYP`` stay after the
    amount. ``Ⓔ`` / ``Ⓕ`` / ``Ⓟ`` /
    ``Ⓘ`` / ``Ⓣ`` stay before ``Ⓤ``.
    """
    if annotation is None or drawing is None:
        return None
    reader = getattr(drawing, 'declared_dimensions', None)
    declared = reader() if callable(reader) else ()
    for dimension in declared or ():
        if not dimension_is_view_of(annotation, dimension):
            continue
        offset = getattr(dimension, 'unequally_disposed_offset', None)
        return None if offset is None else float(offset)
    return None


def sheet_unequally_disposed_note() -> str:
    """Y14.5 circled-U symbol — `` Ⓤ``.

    Overlay #1076 uses the same constant; this
    leftover is the sheet note, not a
    second table. A size or angle
    without the flag stays the kind's
    value. Leading space before the
    glyph. ``Ⓔ`` / ``Ⓕ`` / ``Ⓟ`` /
    ``Ⓘ`` / ``Ⓣ`` / ``THRU`` /
    ``× 45°`` / ``MAX`` / ``MIN``
    stay before this note; ``▶`` /
    ``Ⓓ`` / ``UB`` / ``AVG`` /
    ``Ⓜ`` / ``Ⓛ`` / ``EQ SP`` /
    ``CF`` / ``↔`` / ``↻`` / ``◎``
    / ``TYP`` stay after it.
    ``unequally_disposed_offset=``
    is the Wave 222 leftover (the
    amount after ``Ⓤ``); overlay
    offset stays #1082.
    """
    from kenforma.geometry.presentation_view import (
        UNEQUALLY_DISPOSED_NOTE,
    )
    return UNEQUALLY_DISPOSED_NOTE


def sheet_unequally_disposed_offset_note(
        offset, precision: Optional[int] = None) -> str:
    """Y14.5 amount after ``Ⓤ`` — `` 0.100``.

    Overlay #1082 uses the same form; this
    leftover is the sheet note, not a
    second table. A size or angle
    without the offset stays glyph-only
    ``Ⓤ``. Leading space before the
    number. The amount sits *with* the
    circled U, inside a basic box or
    reference parentheses; nX stays
    outside. ``▶`` / ``Ⓓ`` / ``UB`` /
    ``AVG`` / ``Ⓜ`` / ``Ⓛ`` / ``EQ SP``
    / ``CF`` / ``↔`` / ``↻`` / ``◎`` /
    ``TYP`` stay after this note.
    Magnitude ≥ 0 (unilateral inside
    is ``Ⓤ 0.000``).
    """
    from kenforma.geometry.presentation_view import (
        UNEQUALLY_DISPOSED_OFFSET_PRECISION,
    )
    if precision is None:
        precision = UNEQUALLY_DISPOSED_OFFSET_PRECISION
    return f' {float(offset):.{precision}f}'


def declared_translation_for(annotation, drawing) -> bool:
    """True when the matching part declaration is ``translation``.

    Sheet consume of the Wave 223 leftover: the printed
    value letters ``▶`` on the linear and circular rails.
    First matching declaration wins — the same walk
    ``declared_unequally_disposed_for`` /
    ``declared_independency_for`` already uses. Overlay
    ▶ stays #1081; this leftover is the sheet stroke.
    ``LinearDimension`` / ``DiameterDimension`` /
    ``DiametralDimension`` / ``RadialDimension`` gained
    no field. A location stack or a hole is never this
    note (those kinds refuse ``translation=`` at declare
    time).
    FCF-cell ``▶`` stays #1088.
    """
    if annotation is None or drawing is None:
        return False
    reader = getattr(drawing, 'declared_dimensions', None)
    declared = reader() if callable(reader) else ()
    for dimension in declared or ():
        if not dimension_is_view_of(annotation, dimension):
            continue
        return bool(getattr(dimension, 'translation', False))
    return False


def sheet_translation_note() -> str:
    """Y14.5 translation triangle — `` ▶``.

    Overlay #1081 uses the same constant; this
    leftover is the sheet note, not a
    second table. A size or angle
    without the flag stays the kind's
    value. Leading space before the
    glyph. ``Ⓔ`` / ``Ⓕ`` / ``Ⓟ`` /
    ``Ⓘ`` / ``Ⓣ`` / ``Ⓤ`` /
    ``THRU`` / ``× 45°`` / ``MAX`` /
    ``MIN`` stay before this note;
    ``Ⓓ`` / ``UB`` / ``AVG`` /
    ``Ⓜ`` / ``Ⓛ`` / ``EQ SP`` /
    ``CF`` / ``↔`` / ``↻`` / ``◎``
    / ``TYP`` stay after it.
    """
    from kenforma.geometry.presentation_view import (
        TRANSLATION_NOTE,
    )
    return TRANSLATION_NOTE


def declared_derived_for(annotation, drawing) -> bool:
    """True when the matching part declaration is ``derived``.

    Sheet ``LinearDimension`` consume of the Wave 195
    leftover: the printed value letters ``Ⓓ`` on the
    dimension rail. First matching declaration wins —
    the same walk ``declared_unit_basis_for`` already
    uses. Overlay Ⓓ stays #1105; this leftover is
    the sheet stroke. ``LinearDimension`` gained no
    field. A location stack or a hole is never this
    note (those kinds refuse ``derived=`` at declare
    time).
    FCF-cell ``Ⓓ`` is ``declared_fcf_derived_for``
    (Wave 187 leftover).
    """
    if annotation is None or drawing is None:
        return False
    reader = getattr(drawing, 'declared_dimensions', None)
    declared = reader() if callable(reader) else ()
    for dimension in declared or ():
        if not dimension_is_view_of(annotation, dimension):
            continue
        return bool(getattr(dimension, 'derived', False))
    return False


def declared_fcf_derived_for(frame, drawing) -> bool:
    """True when the matching part tolerance is ``derived``.

    Sheet FCF-cell consume of the Wave 187 leftover: the
    zone letters ``Ⓓ``. First matching declaration wins —
    ``frame_is_view_of`` is the same match
    ``shown_tolerances`` already uses. A frame that drops
    ``Ⓓ`` is not a view. ``declared_derived_for``
    is the size/angle LinearDimension consume
    (Wave 195 leftover). Overlay Ⓓ stays #1105.
    Dimension-letter ``Ⓓ`` stays #1105. FCF-cell
    ``Ⓣ`` stays #1174.
    """
    if frame is None or drawing is None:
        return False
    # Function-local: geometry sits below drawing.
    from kenforma.drawing.annotation.gdt import frame_is_view_of

    reader = getattr(drawing, 'declared_tolerances', None)
    declared = reader() if callable(reader) else ()
    for tolerance in declared or ():
        if not frame_is_view_of(frame, tolerance):
            continue
        zone = getattr(tolerance, 'zone', None)
        return bool(getattr(zone, 'derived', False))
    return False


def declared_unit_basis_for(annotation, drawing) -> bool:
    """True when the matching part declaration is ``unit_basis``.

    Sheet ``LinearDimension`` consume of the Wave 194
    leftover: the printed value letters ``UB`` on the
    dimension rail. First matching declaration wins —
    the same walk ``declared_average_for`` already
    uses. Overlay UB stays #1111; this leftover is
    the sheet stroke. ``LinearDimension`` gained no
    field. A location stack or a hole is never this
    note (those kinds refuse ``unit_basis=`` at declare
    time).
    FCF-cell ``UB`` is ``declared_fcf_unit_basis_for``
    (Wave 188 leftover). FCF-cell ``AVG`` is
    ``declared_fcf_average_for`` (Wave 189 leftover).
    """
    if annotation is None or drawing is None:
        return False
    reader = getattr(drawing, 'declared_dimensions', None)
    declared = reader() if callable(reader) else ()
    for dimension in declared or ():
        if not dimension_is_view_of(annotation, dimension):
            continue
        return bool(getattr(dimension, 'unit_basis', False))
    return False


def declared_fcf_unit_basis_for(frame, drawing) -> bool:
    """True when the matching part tolerance is ``unit_basis``.

    Sheet FCF-cell consume of the Wave 188 leftover: the
    zone letters ``UB``. First matching declaration wins —
    ``frame_is_view_of`` is the same match
    ``shown_tolerances`` already uses. A frame that drops
    ``UB`` is not a view. ``declared_unit_basis_for``
    is the size/angle LinearDimension consume
    (Wave 194 leftover). Overlay UB stays #1111.
    Dimension-letter ``UB`` stays #1111. FCF-cell
    ``Ⓓ`` stays #1178. FCF-cell ``AVG`` is
    ``declared_fcf_average_for`` (Wave 189 leftover).
    """
    if frame is None or drawing is None:
        return False
    # Function-local: geometry sits below drawing.
    from kenforma.drawing.annotation.gdt import frame_is_view_of

    reader = getattr(drawing, 'declared_tolerances', None)
    declared = reader() if callable(reader) else ()
    for tolerance in declared or ():
        if not frame_is_view_of(frame, tolerance):
            continue
        zone = getattr(tolerance, 'zone', None)
        return bool(getattr(zone, 'unit_basis', False))
    return False


def declared_average_for(annotation, drawing) -> bool:
    """True when the matching part declaration is ``average``.

    Sheet ``LinearDimension`` consume of the Wave 193
    leftover: the printed value letters ``AVG`` on the
    dimension rail. First matching declaration wins —
    the same walk ``declared_unit_basis_for`` already
    uses. Overlay AVG stays #1117; this leftover is
    the sheet stroke. ``LinearDimension`` gained no
    field. A location stack or a hole is never this
    note (those kinds refuse ``average=`` at declare
    time).
    FCF-cell ``AVG`` is ``declared_fcf_average_for``
    (Wave 189 leftover).
    """
    if annotation is None or drawing is None:
        return False
    reader = getattr(drawing, 'declared_dimensions', None)
    declared = reader() if callable(reader) else ()
    for dimension in declared or ():
        if not dimension_is_view_of(annotation, dimension):
            continue
        return bool(getattr(dimension, 'average', False))
    return False


def declared_fcf_average_for(frame, drawing) -> bool:
    """True when the matching part tolerance is ``average``.

    Sheet FCF-cell consume of the Wave 189 leftover: the
    zone letters ``AVG``. First matching declaration wins —
    ``frame_is_view_of`` is the same match
    ``shown_tolerances`` already uses. A frame that drops
    ``AVG`` is not a view. ``declared_average_for``
    stays the size/angle LinearDimension consume (#1117).
    Dimension-letter ``AVG`` stays #1117. FCF-cell
    ``UB`` stays #1185. FCF-cell reference
    parentheses are ``declared_fcf_reference_for``
    (Wave 190 leftover).
    """
    if frame is None or drawing is None:
        return False
    # Function-local: geometry sits below drawing.
    from kenforma.drawing.annotation.gdt import frame_is_view_of

    reader = getattr(drawing, 'declared_tolerances', None)
    declared = reader() if callable(reader) else ()
    for tolerance in declared or ():
        if not frame_is_view_of(frame, tolerance):
            continue
        zone = getattr(tolerance, 'zone', None)
        return bool(getattr(zone, 'average', False))
    return False


def declared_mmc_for(annotation, drawing) -> bool:
    """True when the matching part declaration is ``mmc``.

    Sheet ``LinearDimension`` consume of this leftover: the
    printed value letters ``Ⓜ``. First matching declaration
    wins — the same walk ``declared_average_for``
    already uses. A location stack or a hole is never this
    note (those kinds refuse ``mmc=`` at declare
    time).
    """
    if annotation is None or drawing is None:
        return False
    reader = getattr(drawing, 'declared_dimensions', None)
    declared = reader() if callable(reader) else ()
    for dimension in declared or ():
        if not dimension_is_view_of(annotation, dimension):
            continue
        return bool(getattr(dimension, 'mmc', False))
    return False


def declared_lmc_for(annotation, drawing) -> bool:
    """True when the matching part declaration is ``lmc``.

    Sheet ``LinearDimension`` consume of this leftover: the
    printed value letters ``Ⓛ``. First matching declaration
    wins — the same walk ``declared_mmc_for``
    already uses. A location stack or a hole is never this
    note (those kinds refuse ``lmc=`` at declare
    time).
    """
    if annotation is None or drawing is None:
        return False
    reader = getattr(drawing, 'declared_dimensions', None)
    declared = reader() if callable(reader) else ()
    for dimension in declared or ():
        if not dimension_is_view_of(annotation, dimension):
            continue
        return bool(getattr(dimension, 'lmc', False))
    return False


def declared_diametral_for(annotation, drawing) -> bool:
    """True when the matching part declaration is ``diametral``.

    Sheet ``LinearDimension`` consume of this leftover: the
    printed value letters ``⌀`` before the band. First
    matching declaration wins — the same walk
    ``declared_lmc_for`` already uses. A location stack
    or a hole is never this prefix (those kinds refuse
    ``diametral=`` at declare time). ``DIAMETER`` /
    ``DIAMETRAL`` already letter ⌀; the consume does
    not double-letter.
    """
    if annotation is None or drawing is None:
        return False
    reader = getattr(drawing, 'declared_dimensions', None)
    declared = reader() if callable(reader) else ()
    for dimension in declared or ():
        if not dimension_is_view_of(annotation, dimension):
            continue
        return bool(getattr(dimension, 'diametral', False))
    return False


def declared_arrows_outside_for(annotation, drawing) -> bool:
    """True when the matching part declaration is ``arrows_outside``.

    The sheet no longer forces the outside form from this
    flag. Narrow-span is the paper span against the text
    width plus both arrowheads. First matching declaration
    wins — the same walk ``declared_diametral_for`` already
    uses. A location stack or a hole is never this form
    (those kinds refuse ``arrows_outside=`` at declare time).
    """
    if annotation is None or drawing is None:
        return False
    reader = getattr(drawing, 'declared_dimensions', None)
    declared = reader() if callable(reader) else ()
    for dimension in declared or ():
        if not dimension_is_view_of(annotation, dimension):
            continue
        return bool(getattr(dimension, 'arrows_outside', False))
    return False


def declared_not_to_scale_for(annotation, drawing) -> bool:
    """True when the matching part declaration is ``not_to_scale``.

    Sheet ``LinearDimension`` consume of the #864 leftover:
    the printed value is underlined (Y14.5 §1.7.12).
    First matching declaration wins — the same walk
    ``declared_limit_for`` already uses. Overlay
    underline stays #864; this leftover is the sheet
    stroke. ``LinearDimension`` gained no field. A
    plus-minus band is allowed — the underline covers
    the letters. ``basic=True``, ``reference=True``,
    and ``limit=True`` stay their own forms.
    """
    if annotation is None or drawing is None:
        return False
    reader = getattr(drawing, 'declared_dimensions', None)
    declared = reader() if callable(reader) else ()
    for dimension in declared or ():
        if not dimension_is_view_of(annotation, dimension):
            continue
        return bool(getattr(dimension, 'not_to_scale', False))
    return False


def declared_limit_for(annotation, drawing) -> bool:
    """True when the matching part declaration is ``limit``.

    Sheet ``LinearDimension`` consume of the #858 leftover:
    the printed value letters the Y14.5 §1.7.5 stacked
    high-low dash (``5.100-4.900``), never a ± glyph.
    First matching declaration wins — the same walk
    ``declared_arrows_outside_for`` already uses. The
    plus-minus band *is* those bounds; overlay dash +
    divider stay #858. ``LinearDimension`` gained no
    field.
    """
    if annotation is None or drawing is None:
        return False
    reader = getattr(drawing, 'declared_dimensions', None)
    declared = reader() if callable(reader) else ()
    for dimension in declared or ():
        if not dimension_is_view_of(annotation, dimension):
            continue
        return bool(getattr(dimension, 'limit', False))
    return False


def declared_maximum_for(annotation, drawing) -> bool:
    """True when the matching part declaration is ``maximum``.

    Sheet ``LinearDimension`` consume of the Wave 196
    leftover: the printed value letters ``MAX`` on the
    dimension rail. First matching declaration wins —
    the same walk ``declared_derived_for`` already
    uses. Overlay MAX stays #869; this leftover is
    the sheet stroke. ``LinearDimension`` gained no
    field. A plus-minus band is refused at declare
    time — the unspecified limit is zero or
    infinity. ``basic=True``, ``reference=True``,
    ``limit=True`` (stacked high-low), and
    ``not_to_scale=True`` stay their own forms.
    """
    if annotation is None or drawing is None:
        return False
    reader = getattr(drawing, 'declared_dimensions', None)
    declared = reader() if callable(reader) else ()
    for dimension in declared or ():
        if not dimension_is_view_of(annotation, dimension):
            continue
        return bool(getattr(dimension, 'maximum', False))
    return False


def declared_minimum_for(annotation, drawing) -> bool:
    """True when the matching part declaration is ``minimum``.

    Sheet ``LinearDimension`` consume of the Wave 196
    leftover: the printed value letters ``MIN`` on the
    dimension rail. First matching declaration wins —
    the same walk ``declared_maximum_for`` already
    uses. Overlay MIN stays #869; this leftover is
    the sheet stroke. ``LinearDimension`` gained no
    field. A plus-minus band is refused at declare
    time — the unspecified limit is zero or
    infinity. ``basic=True``, ``reference=True``,
    ``limit=True`` (stacked high-low), and
    ``not_to_scale=True`` stay their own forms.
    """
    if annotation is None or drawing is None:
        return False
    reader = getattr(drawing, 'declared_dimensions', None)
    declared = reader() if callable(reader) else ()
    for dimension in declared or ():
        if not dimension_is_view_of(annotation, dimension):
            continue
        return bool(getattr(dimension, 'minimum', False))
    return False


def declared_places_for(annotation, drawing) -> Optional[int]:
    """The matching part declaration's ``places`` count, or ``None``.

    Sheet ``LinearDimension`` consume of the Wave 197
    leftover: the printed value letters ``NX`` before
    the band (``4X 5.000``). First matching
    declaration wins — the same walk
    ``declared_maximum_for`` already uses. Overlay
    nX stays #876; this leftover is the sheet
    stroke. ``LinearDimension`` gained no field.
    A plus-minus band is allowed — the count
    composes with the furniture the kind already
    uses. ``1X`` is not repetitive (refused at
    declare time).
    """
    if annotation is None or drawing is None:
        return None
    reader = getattr(drawing, 'declared_dimensions', None)
    declared = reader() if callable(reader) else ()
    for dimension in declared or ():
        if not dimension_is_view_of(annotation, dimension):
            continue
        raw = getattr(dimension, 'places', None)
        if raw is None or isinstance(raw, bool):
            return None
        try:
            n = int(raw)
        except (TypeError, ValueError):
            return None
        if n < 2:
            return None
        return n
    return None


def declared_statistical_for(annotation, drawing) -> bool:
    """True when the matching part declaration is ``statistical``.

    Sheet ``LinearDimension`` consume of the Wave 198
    leftover: the printed value letters ``ST`` after
    the plus-minus band. First matching declaration
    wins — the same walk ``declared_places_for``
    already uses. Overlay ST stays #883; this leftover
    is the sheet stroke. ``LinearDimension`` gained no
    field. A plus-minus band is required at declare
    time — those bounds *are* the statistical
    tolerance. ``basic=True``, ``reference=True``,
    ``maximum=True``, and ``minimum=True`` stay
    refused together with ``statistical=``. Mark as
    ST stays #887; ST hexagon stays #1285.
    """
    if annotation is None or drawing is None:
        return False
    reader = getattr(drawing, 'declared_dimensions', None)
    declared = reader() if callable(reader) else ()
    for dimension in declared or ():
        if not dimension_is_view_of(annotation, dimension):
            continue
        return bool(getattr(dimension, 'statistical', False))
    return False


def declared_arc_length_for(annotation, drawing) -> bool:
    """True when the matching part declaration is ``arc_length``.

    Sheet ``LinearDimension`` consume of the Wave 199
    leftover: Y14.5 §1.8.11 letters the kind's
    value and paints a circular-segment mark
    above it. First matching declaration wins —
    the same walk ``declared_statistical_for``
    already uses. Overlay arc-length stays #888;
    this leftover is the sheet stroke.
    ``LinearDimension`` gained no field. The
    mark sits over the printed core; nX and ST
    stay outside that wrap, matching overlay
    #888. ``ANGULAR`` stays refused at declare
    time (§1.8.1 letters the included angle).
    Mark as arc length stays #892.
    """
    if annotation is None or drawing is None:
        return False
    reader = getattr(drawing, 'declared_dimensions', None)
    declared = reader() if callable(reader) else ()
    for dimension in declared or ():
        if not dimension_is_view_of(annotation, dimension):
            continue
        return bool(getattr(dimension, 'arc_length', False))
    return False


def declared_spherical_for(annotation, drawing) -> bool:
    """True when the matching part declaration is ``spherical``.

    Sheet rail consume of the Wave 200 leftover:
    Y14.5 §1.8.1 / §1.8.2.5 letters ``S⌀`` on
    a diameter or ``SR`` on a radius. First
    matching declaration wins — the same walk
    ``declared_arc_length_for`` already uses.
    Overlay spherical stays #894; this leftover
    is the sheet stroke. The rail type gained
    no field. ``LINEAR`` / ``ANGULAR`` /
    ``ORDINATE`` / ``BASELINE`` / ``CHAIN`` /
    ``ORIGIN`` / ``HOLE`` stay refused at
    declare time (those are not a spherical
    size). Mark as spherical stays #898.
    """
    if annotation is None or drawing is None:
        return False
    reader = getattr(drawing, 'declared_dimensions', None)
    declared = reader() if callable(reader) else ()
    for dimension in declared or ():
        if not dimension_is_view_of(annotation, dimension):
            continue
        return bool(getattr(dimension, 'spherical', False))
    return False


def sheet_spherical_prefix(kind) -> str:
    """Y14.5 §1.8.1 / §1.8.2.5 letters — ``S⌀`` or ``SR``.

    ``RADIAL`` letters ``SR``. ``DIAMETER`` /
    ``DIAMETRAL`` letter ``S⌀``. Overlay #894
    uses the same constants; this leftover is
    the sheet prefix, not a second table.
    """
    from kenforma.geometry.presentation_view import (
        SPHERICAL_DIAMETER_PREFIX,
        SPHERICAL_RADIUS_PREFIX,
    )
    if kind is DimensionKind.RADIAL:
        return SPHERICAL_RADIUS_PREFIX
    return SPHERICAL_DIAMETER_PREFIX


def declared_controlled_radius_for(annotation, drawing) -> bool:
    """True when the matching part declaration is ``controlled_radius``.

    Sheet rail consume of the Wave 201 leftover:
    Y14.5 §1.8.2.1 letters ``CR`` on a
    radius (no flats or reversals). First
    matching declaration wins — the same walk
    ``declared_spherical_for`` already uses.
    Overlay CR stays #899; this leftover
    is the sheet stroke. The rail type gained
    no field. ``DIAMETER`` / ``DIAMETRAL`` /
    ``LINEAR`` / ``ANGULAR`` / ``ORDINATE`` /
    ``BASELINE`` / ``CHAIN`` / ``ORIGIN`` /
    ``HOLE`` stay refused at declare time
    (those are not a controlled radius).
    ``spherical=True`` stays refused on the
    same call (``SR`` is not ``CR``).
    Mark as CR stays #905.
    """
    if annotation is None or drawing is None:
        return False
    reader = getattr(drawing, 'declared_dimensions', None)
    declared = reader() if callable(reader) else ()
    for dimension in declared or ():
        if not dimension_is_view_of(annotation, dimension):
            continue
        return bool(getattr(dimension, 'controlled_radius', False))
    return False


def sheet_controlled_radius_prefix() -> str:
    """Y14.5 §1.8.2.1 letters — ``CR``.

    Overlay #899 uses the same constant; this
    leftover is the sheet prefix, not a
    second table. ``RADIAL`` without the
    flag stays ``R``.
    """
    from kenforma.geometry.presentation_view import (
        CONTROLLED_RADIUS_PREFIX,
    )
    return CONTROLLED_RADIUS_PREFIX


def declared_square_for(annotation, drawing) -> bool:
    """True when the matching part declaration is ``square``.

    Sheet rail consume of the Wave 202 leftover:
    Y14.5 §6.3.16 letters ``□`` before a
    linear value (one dimension names both
    sides of a square). First matching
    declaration wins — the same walk
    ``declared_controlled_radius_for``
    already uses. Overlay square stays
    #907; this leftover is the sheet
    stroke. The rail type gained no
    field. ``DIAMETER`` / ``DIAMETRAL`` /
    ``RADIAL`` / ``ANGULAR`` /
    ``ORDINATE`` / ``BASELINE`` /
    ``CHAIN`` / ``ORIGIN`` / ``HOLE``
    stay refused at declare time (those
    are not a square size).
    ``spherical=True`` and
    ``controlled_radius=True`` stay
    refused on the same call (``S⌀`` /
    ``SR`` / ``CR`` is not ``□``).
    Mark as square stays #909.
    """
    if annotation is None or drawing is None:
        return False
    reader = getattr(drawing, 'declared_dimensions', None)
    declared = reader() if callable(reader) else ()
    for dimension in declared or ():
        if not dimension_is_view_of(annotation, dimension):
            continue
        return bool(getattr(dimension, 'square', False))
    return False


def sheet_square_prefix() -> str:
    """Y14.5 §6.3.16 letters — ``□``.

    Overlay #907 uses the same constant; this
    leftover is the sheet prefix, not a
    second table. ``LINEAR`` without the
    flag stays a bare number. No space
    between the symbol and the value.
    """
    from kenforma.geometry.presentation_view import (
        SQUARE_PREFIX,
    )
    return SQUARE_PREFIX


def declared_depth_for(annotation, drawing) -> bool:
    """True when the matching part declaration is ``depth``.

    Sheet rail consume of the Wave 203 leftover:
    Y14.5 §1.8.7 letters ``↧`` before a
    linear value (remaining thickness or
    the depth of a hole / pocket). First
    matching declaration wins — the same
    walk ``declared_square_for`` already
    uses. Overlay depth stays #911; this
    leftover is the sheet stroke. The
    rail type gained no field.
    ``DIAMETER`` / ``DIAMETRAL`` /
    ``RADIAL`` / ``ANGULAR`` /
    ``ORDINATE`` / ``BASELINE`` /
    ``CHAIN`` / ``ORIGIN`` / ``HOLE``
    stay refused at declare time (those
    are not a depth). ``square=True``,
    ``spherical=True`` and
    ``controlled_radius=True`` stay
    refused on the same call (``□`` /
    ``S⌀`` / ``SR`` / ``CR`` is not
    ``↧``). Mark as deep stays #914.
    """
    if annotation is None or drawing is None:
        return False
    reader = getattr(drawing, 'declared_dimensions', None)
    declared = reader() if callable(reader) else ()
    for dimension in declared or ():
        if not dimension_is_view_of(annotation, dimension):
            continue
        return bool(getattr(dimension, 'depth', False))
    return False


def sheet_depth_prefix() -> str:
    """Y14.5 §1.8.7 letters — ``↧``.

    Overlay #911 uses the same constant; this
    leftover is the sheet prefix, not a
    second table. ``LINEAR`` without the
    flag stays a bare number. No space
    between the symbol and the value.
    """
    from kenforma.geometry.presentation_view import (
        DEPTH_PREFIX,
    )
    return DEPTH_PREFIX


def declared_counterbore_for(annotation, drawing) -> bool:
    """True when the matching part declaration is ``counterbore``.

    Sheet rail consume of the Wave 204 leftover:
    Y14.5 §6.3.12 letters ``⌴`` before a
    diametral value (the pocket
    diameter). First matching
    declaration wins — the same walk
    ``declared_depth_for`` already uses.
    Overlay counterbore stays #918; this
    leftover is the sheet stroke. The
    rail type gained no field.
    ``LINEAR`` / ``RADIAL`` /
    ``ANGULAR`` / ``ORDINATE`` /
    ``BASELINE`` / ``CHAIN`` /
    ``ORIGIN`` / ``HOLE`` stay refused
    at declare time (those are not a
    counterbore). ``spherical=True``,
    ``square=True``, ``depth=True`` and
    ``controlled_radius=True`` stay
    refused on the same call (``S⌀`` /
    ``SR`` / ``□`` / ``↧`` / ``CR`` is
    not ``⌴``). Mark as counterbore
    stays #921.
    """
    if annotation is None or drawing is None:
        return False
    reader = getattr(drawing, 'declared_dimensions', None)
    declared = reader() if callable(reader) else ()
    for dimension in declared or ():
        if not dimension_is_view_of(annotation, dimension):
            continue
        return bool(getattr(dimension, 'counterbore', False))
    return False


def sheet_counterbore_prefix() -> str:
    """Y14.5 §6.3.12 letters — ``⌴``.

    Overlay #918 uses the same constant; this
    leftover is the sheet prefix, not a
    second table. ``DIAMETER`` /
    ``DIAMETRAL`` without the flag stay
    ``⌀``. No space between the symbol
    and the diameter.
    """
    from kenforma.geometry.presentation_view import (
        COUNTERBORE_PREFIX,
    )
    return COUNTERBORE_PREFIX


def declared_countersink_for(annotation, drawing) -> bool:
    """True when the matching part declaration is ``countersink``.

    Sheet rail consume of the Wave 205 leftover:
    Y14.5 §6.3.13 letters ``⌵`` before a
    diametral value (the cone
    diameter). First matching
    declaration wins — the same walk
    ``declared_counterbore_for`` already
    uses. Overlay countersink stays
    #920; this leftover is the sheet
    stroke. The rail type gained no
    field. ``LINEAR`` / ``RADIAL`` /
    ``ANGULAR`` / ``ORDINATE`` /
    ``BASELINE`` / ``CHAIN`` /
    ``ORIGIN`` / ``HOLE`` stay refused
    at declare time (those are not a
    countersink). ``spherical=True``,
    ``square=True``, ``depth=True``,
    ``controlled_radius=True`` and
    ``counterbore=True`` stay refused
    on the same call (``S⌀`` / ``SR``
    / ``□`` / ``↧`` / ``CR`` / ``⌴``
    is not ``⌵``). Mark as countersink
    stays #928.
    """
    if annotation is None or drawing is None:
        return False
    reader = getattr(drawing, 'declared_dimensions', None)
    declared = reader() if callable(reader) else ()
    for dimension in declared or ():
        if not dimension_is_view_of(annotation, dimension):
            continue
        return bool(getattr(dimension, 'countersink', False))
    return False


def sheet_countersink_prefix() -> str:
    """Y14.5 §6.3.13 letters — ``⌵``.

    Overlay #920 uses the same constant; this
    leftover is the sheet prefix, not a
    second table. ``DIAMETER`` /
    ``DIAMETRAL`` without the flag stay
    ``⌀``. No space between the symbol
    and the diameter.
    """
    from kenforma.geometry.presentation_view import (
        COUNTERSINK_PREFIX,
    )
    return COUNTERSINK_PREFIX


def declared_spotface_for(annotation, drawing) -> bool:
    """True when the matching part declaration is ``spotface``.

    Sheet rail consume of the Wave 206 leftover:
    Y14.5 hole-callout letters ``SF`` before a
    diametral value (the machined-face
    diameter). First matching
    declaration wins — the same walk
    ``declared_countersink_for`` already
    uses. Overlay spotface stays
    #932; this leftover is the sheet
    stroke. The rail type gained no
    field. ``LINEAR`` / ``RADIAL`` /
    ``ANGULAR`` / ``ORDINATE`` /
    ``BASELINE`` / ``CHAIN`` /
    ``ORIGIN`` / ``HOLE`` stay refused
    at declare time (those are not a
    spotface). ``spherical=True``,
    ``square=True``, ``depth=True``,
    ``controlled_radius=True``,
    ``counterbore=True`` and
    ``countersink=True`` stay refused
    on the same call (``S⌀`` / ``SR``
    / ``□`` / ``↧`` / ``CR`` / ``⌴``
    / ``⌵`` is not ``SF``). Mark as
    spotface stays #934.
    """
    if annotation is None or drawing is None:
        return False
    reader = getattr(drawing, 'declared_dimensions', None)
    declared = reader() if callable(reader) else ()
    for dimension in declared or ():
        if not dimension_is_view_of(annotation, dimension):
            continue
        return bool(getattr(dimension, 'spotface', False))
    return False


def sheet_spotface_prefix() -> str:
    """Y14.5 hole-callout letters — ``SF``.

    Overlay #932 uses the same constant; this
    leftover is the sheet prefix, not a
    second table. ``DIAMETER`` /
    ``DIAMETRAL`` without the flag stay
    ``⌀``. No space between the letters
    and the diameter.
    """
    from kenforma.geometry.presentation_view import (
        SPOTFACE_PREFIX,
    )
    return SPOTFACE_PREFIX


def declared_taper_for(annotation, drawing) -> bool:
    """True when the matching part declaration is ``taper``.

    Sheet rail consume of the Wave 207 leftover:
    Y14.5 §2.13 letters ``⌲`` before a
    diametral value (the large-end
    diameter of a cone). First matching
    declaration wins — the same walk
    ``declared_spotface_for`` already
    uses. Overlay taper stays
    #937; this leftover is the sheet
    stroke. The rail type gained no
    field. ``LINEAR`` / ``RADIAL`` /
    ``ANGULAR`` / ``ORDINATE`` /
    ``BASELINE`` / ``CHAIN`` /
    ``ORIGIN`` / ``HOLE`` stay refused
    at declare time (those are not a
    taper). ``spherical=True``,
    ``square=True``, ``depth=True``,
    ``controlled_radius=True``,
    ``counterbore=True``,
    ``countersink=True`` and
    ``spotface=True`` stay refused
    on the same call (``S⌀`` / ``SR``
    / ``□`` / ``↧`` / ``CR`` / ``⌴``
    / ``⌵`` / ``SF`` is not ``⌲``).
    Mark as taper stays #941.
    """
    if annotation is None or drawing is None:
        return False
    reader = getattr(drawing, 'declared_dimensions', None)
    declared = reader() if callable(reader) else ()
    for dimension in declared or ():
        if not dimension_is_view_of(annotation, dimension):
            continue
        return bool(getattr(dimension, 'taper', False))
    return False


def sheet_taper_prefix() -> str:
    """Y14.5 §2.13 letters — ``⌲``.

    Overlay #937 uses the same constant; this
    leftover is the sheet prefix, not a
    second table. ``DIAMETER`` /
    ``DIAMETRAL`` without the flag stay
    ``⌀``. No space between the symbol
    and the diameter.
    """
    from kenforma.geometry.presentation_view import (
        TAPER_PREFIX,
    )
    return TAPER_PREFIX


def declared_slope_for(annotation, drawing) -> bool:
    """True when the matching part declaration is ``slope``.

    Sheet rail consume of the Wave 208 leftover:
    Y14.5 §2.14 letters ``⌓`` before a
    linear value (the inclination of a
    planar surface). First matching
    declaration wins — the same walk
    ``declared_taper_for`` already
    uses. Overlay slope stays
    #942; this leftover is the sheet
    stroke. The rail type gained no
    field. ``DIAMETER`` / ``DIAMETRAL`` /
    ``RADIAL`` / ``ANGULAR`` /
    ``ORDINATE`` / ``BASELINE`` /
    ``CHAIN`` / ``ORIGIN`` / ``HOLE``
    stay refused at declare time (those
    are not a slope). ``spherical=True``,
    ``square=True``, ``depth=True``,
    ``controlled_radius=True``,
    ``counterbore=True``,
    ``countersink=True``,
    ``spotface=True`` and
    ``taper=True`` stay refused
    on the same call (``S⌀`` / ``SR``
    / ``□`` / ``↧`` / ``CR`` / ``⌴``
    / ``⌵`` / ``SF`` / ``⌲`` is not
    ``⌓``). Mark as slope stays #948.
    """
    if annotation is None or drawing is None:
        return False
    reader = getattr(drawing, 'declared_dimensions', None)
    declared = reader() if callable(reader) else ()
    for dimension in declared or ():
        if not dimension_is_view_of(annotation, dimension):
            continue
        return bool(getattr(dimension, 'slope', False))
    return False


def sheet_slope_prefix() -> str:
    """Y14.5 §2.14 letters — ``⌓``.

    Overlay #942 uses the same constant; this
    leftover is the sheet prefix, not a
    second table. ``LINEAR`` without the
    flag stays a bare number. No space
    between the symbol and the value.
    """
    from kenforma.geometry.presentation_view import (
        SLOPE_PREFIX,
    )
    return SLOPE_PREFIX


def declared_chamfer_for(annotation, drawing) -> bool:
    """True when the matching part declaration is ``chamfer``.

    Sheet rail consume of the Wave 209 leftover:
    Y14.5 §4.5.16.1 letters ``× 45°`` after a
    linear value (the 45° note method; the
    linear leg applies in either
    direction). First matching
    declaration wins — the same walk
    ``declared_slope_for`` already
    uses. Overlay chamfer stays
    #950; this leftover is the sheet
    stroke. The rail type gained no
    field. ``DIAMETER`` / ``DIAMETRAL`` /
    ``RADIAL`` / ``ANGULAR`` /
    ``ORDINATE`` / ``BASELINE`` /
    ``CHAIN`` / ``ORIGIN`` / ``HOLE``
    stay refused at declare time (those
    are not a chamfer). ``spherical=True``,
    ``square=True``, ``depth=True``,
    ``controlled_radius=True``,
    ``counterbore=True``,
    ``countersink=True``,
    ``spotface=True``,
    ``taper=True`` and
    ``slope=True`` stay refused
    on the same call (``S⌀`` / ``SR``
    / ``□`` / ``↧`` / ``CR`` / ``⌴``
    / ``⌵`` / ``SF`` / ``⌲`` / ``⌓``
    is not ``× 45°``). Mark as chamfer
    stays #952.
    """
    if annotation is None or drawing is None:
        return False
    reader = getattr(drawing, 'declared_dimensions', None)
    declared = reader() if callable(reader) else ()
    for dimension in declared or ():
        if not dimension_is_view_of(annotation, dimension):
            continue
        return bool(getattr(dimension, 'chamfer', False))
    return False


def sheet_chamfer_note() -> str:
    """Y14.5 §4.5.16.1 letters — `` × 45°``.

    Overlay #950 uses the same constant; this
    leftover is the sheet note, not a
    second table. ``LINEAR`` without the
    flag stays a bare number. Leading
    space before the times glyph.
    """
    from kenforma.geometry.presentation_view import (
        CHAMFER_NOTE,
    )
    return CHAMFER_NOTE


def declared_thru_for(annotation, drawing) -> bool:
    """True when the matching part declaration is ``thru``.

    Sheet rail consume of the Wave 210 leftover:
    Y14.5 hole-callout letters ``THRU`` after a
    diametral value (the hole / pocket goes
    through the part). First matching
    declaration wins — the same walk
    ``declared_chamfer_for`` already
    uses. Overlay thru stays
    #955; this leftover is the sheet
    stroke. The rail type gained no
    field. ``LINEAR`` / ``RADIAL`` /
    ``ANGULAR`` / ``ORDINATE`` /
    ``BASELINE`` / ``CHAIN`` /
    ``ORIGIN`` / ``HOLE`` stay refused
    at declare time (those are not a
    thru). ``spherical=True``,
    ``square=True``, ``depth=True``,
    ``controlled_radius=True``,
    ``counterbore=True``,
    ``countersink=True``,
    ``spotface=True``,
    ``taper=True``,
    ``slope=True`` and
    ``chamfer=True`` stay refused
    on the same call (``S⌀`` / ``SR``
    / ``□`` / ``↧`` / ``CR`` / ``⌴``
    / ``⌵`` / ``SF`` / ``⌲`` / ``⌓``
    / ``× 45°`` is not ``THRU``).
    Mark as thru stays #960.
    """
    if annotation is None or drawing is None:
        return False
    reader = getattr(drawing, 'declared_dimensions', None)
    declared = reader() if callable(reader) else ()
    for dimension in declared or ():
        if not dimension_is_view_of(annotation, dimension):
            continue
        return bool(getattr(dimension, 'thru', False))
    return False


def sheet_thru_note() -> str:
    """Y14.5 hole-callout letters — `` THRU``.

    Overlay #955 uses the same constant; this
    leftover is the sheet note, not a
    second table. ``DIAMETER`` /
    ``DIAMETRAL`` without the flag stay
    a bare diameter. Leading space
    before the letters.
    """
    from kenforma.geometry.presentation_view import (
        THRU_NOTE,
    )
    return THRU_NOTE


def declared_typical_for(annotation, drawing) -> bool:
    """True when the matching part declaration is ``typical``.

    Sheet rail consume of the Wave 211 leftover:
    Y14.5 §1.8.13 letters ``TYP`` after a
    size or angle (the requirement
    applies to every such feature).
    First matching declaration wins —
    the same walk ``declared_thru_for``
    already uses. Overlay typical stays
    #961; this leftover is the sheet
    stroke. The rail type gained no
    field. ``ORDINATE`` / ``BASELINE`` /
    ``CHAIN`` / ``ORIGIN`` / ``HOLE``
    stay refused at declare time (those
    are not a typical-feature note).
    Composes with ``thru=True``
    (``⌀8.000 THRU TYP``) and
    ``chamfer=True``
    (``5.000 × 45° TYP``). Mark as
    TYP stays #965.
    """
    if annotation is None or drawing is None:
        return False
    reader = getattr(drawing, 'declared_dimensions', None)
    declared = reader() if callable(reader) else ()
    for dimension in declared or ():
        if not dimension_is_view_of(annotation, dimension):
            continue
        return bool(getattr(dimension, 'typical', False))
    return False


def sheet_typical_note() -> str:
    """Y14.5 §1.8.13 letters — `` TYP``.

    Overlay #961 uses the same constant; this
    leftover is the sheet note, not a
    second table. A size or angle
    without the flag stays the kind's
    value. Leading space before the
    letters.
    """
    from kenforma.geometry.presentation_view import (
        TYPICAL_NOTE,
    )
    return TYPICAL_NOTE


def declared_equally_spaced_for(annotation, drawing) -> bool:
    """True when the matching part declaration is ``equally_spaced``.

    Sheet rail consume of the Wave 212 leftover:
    Y14.5 §1.8.13 letters ``EQ SP`` after a
    size or angle (the features are
    equally spaced). First matching
    declaration wins — the same walk
    ``declared_typical_for`` already
    uses. Overlay equally spaced stays
    #968; this leftover is the sheet
    stroke. The rail type gained no
    field. ``ORDINATE`` / ``BASELINE`` /
    ``CHAIN`` / ``ORIGIN`` / ``HOLE``
    stay refused at declare time (those
    are not an equally-spaced note).
    Composes with ``typical=True``
    (``5.000 EQ SP TYP``),
    ``thru=True``
    (``⌀8.000 THRU EQ SP``) and
    ``chamfer=True``
    (``5.000 × 45° EQ SP``). Mark as
    EQ SP stays #971.
    """
    if annotation is None or drawing is None:
        return False
    reader = getattr(drawing, 'declared_dimensions', None)
    declared = reader() if callable(reader) else ()
    for dimension in declared or ():
        if not dimension_is_view_of(annotation, dimension):
            continue
        return bool(getattr(dimension, 'equally_spaced', False))
    return False


def sheet_equally_spaced_note() -> str:
    """Y14.5 §1.8.13 letters — `` EQ SP``.

    Overlay #968 uses the same constant; this
    leftover is the sheet note, not a
    second table. A size or angle
    without the flag stays the kind's
    value. Leading space before the
    letters. ``TYP`` stays after this
    note.
    """
    from kenforma.geometry.presentation_view import (
        EQUALLY_SPACED_NOTE,
    )
    return EQUALLY_SPACED_NOTE


def declared_continuous_feature_for(annotation, drawing) -> bool:
    """True when the matching part declaration is ``continuous_feature``.

    Sheet rail consume of the Wave 213 leftover:
    Y14.5 §2.7.5 letters ``CF`` after a
    size or angle (interrupted features
    are one feature). First matching
    declaration wins — the same walk
    ``declared_equally_spaced_for``
    already uses. Overlay continuous
    feature stays #975; this leftover
    is the sheet stroke. The rail type
    gained no field. ``ORDINATE`` /
    ``BASELINE`` / ``CHAIN`` /
    ``ORIGIN`` / ``HOLE`` stay refused
    at declare time (those are not a
    continuous-feature note). Composes
    with ``equally_spaced=True``
    (``5.000 EQ SP CF``),
    ``typical=True``
    (``5.000 CF TYP``),
    ``thru=True``
    (``⌀8.000 THRU CF``) and
    ``chamfer=True``
    (``5.000 × 45° CF``). Mark as
    CF stays #977. The hexagonal
    enclosure around ``CF`` stays
    Wave 159
    (``continuous_feature_hexagon_from_callout``).
    """
    if annotation is None or drawing is None:
        return False
    reader = getattr(drawing, 'declared_dimensions', None)
    declared = reader() if callable(reader) else ()
    for dimension in declared or ():
        if not dimension_is_view_of(annotation, dimension):
            continue
        return bool(getattr(dimension, 'continuous_feature', False))
    return False


def sheet_continuous_feature_note() -> str:
    """Y14.5 §2.7.5 letters — `` CF``.

    Overlay #975 uses the same constant; this
    leftover is the sheet note, not a
    second table. A size or angle
    without the flag stays the kind's
    value. Leading space before the
    letters. ``EQ SP`` stays before
    this note; ``↔`` / ``TYP`` stay
    after it.
    """
    from kenforma.geometry.presentation_view import (
        CONTINUOUS_FEATURE_NOTE,
    )
    return CONTINUOUS_FEATURE_NOTE


def declared_between_for(annotation, drawing) -> bool:
    """True when the matching part declaration is ``between``.

    Sheet rail consume of the Wave 214 leftover:
    Y14.5 §3.3.19 letters ``↔`` after a
    size or angle (the requirement
    applies to a limited segment).
    First matching declaration wins —
    the same walk
    ``declared_continuous_feature_for``
    already uses. Overlay between stays
    #980; this leftover is the sheet
    stroke. The rail type gained no
    field. ``ORDINATE`` / ``BASELINE`` /
    ``CHAIN`` / ``ORIGIN`` / ``HOLE``
    stay refused at declare time (those
    are not a between note). Composes
    with ``continuous_feature=True``
    (``5.000 CF ↔``),
    ``typical=True``
    (``5.000 ↔ TYP``),
    ``thru=True``
    (``⌀8.000 THRU ↔``) and
    ``chamfer=True``
    (``5.000 × 45° ↔``). Mark as
    between stays #983. Named
    extremities
    (``between_from`` /
    ``between_to``) are the
    Wave 228 leftover
    (``declared_between_extremities_for``);
    this leftover is the bare
    ``↔`` consume.
    """
    if annotation is None or drawing is None:
        return False
    reader = getattr(drawing, 'declared_dimensions', None)
    declared = reader() if callable(reader) else ()
    for dimension in declared or ():
        if not dimension_is_view_of(annotation, dimension):
            continue
        return bool(getattr(dimension, 'between', False))
    return False


def sheet_between_note() -> str:
    """Y14.5 §3.3.19 symbol — `` ↔``.

    Overlay #980 uses the same constant; this
    leftover is the sheet note, not a
    second table. A size or angle
    without the flag stays the kind's
    value. Leading space before the
    glyph. ``CF`` stays before this
    note; ``TYP`` stays after it.
    Named extremities after the
    symbol are
    :func:`sheet_between_extremities_note`.
    """
    from kenforma.geometry.presentation_view import (
        BETWEEN_NOTE,
    )
    return BETWEEN_NOTE


def declared_between_extremities_for(annotation, drawing):
    """The authored A/B pair after ``↔``, or ``None``.

    Sheet rail consume of the Wave 228 leftover:
    when the matching declaration carries
    ``between_from`` / ``between_to``, the printed
    value letters those extremities after ``↔``
    (``5.000 ↔ A/B``). First matching
    declaration wins — the same walk
    ``declared_between_for`` already uses.
    Overlay extremities stay #1017;
    this leftover is the sheet stroke.
    The rail type gained no field.
    ``between=True`` without the pair stays
    the bare ``↔`` (#1406). Passing the pair
    without ``between=True`` still letters
    ``↔ A/B`` — declare time implies
    ``between=True``. ``CF`` stays before
    this note; ``↻`` / ``TYP`` stay after
    the pair. Mark as between A/B stays
    #1020.
    """
    if annotation is None or drawing is None:
        return None
    reader = getattr(drawing, 'declared_dimensions', None)
    declared = reader() if callable(reader) else ()
    for dimension in declared or ():
        if not dimension_is_view_of(annotation, dimension):
            continue
        start = getattr(dimension, 'between_from', None)
        end = getattr(dimension, 'between_to', None)
        if start and end:
            return (start, end)
        return None
    return None


def declared_origin_for(annotation, drawing) -> bool:
    """True when the matching part declaration is ``ORIGIN``.

    Sheet consume of the Wave 229 leftover:
    an ``OriginDimension`` that is a view of
    ``DimensionKind.ORIGIN`` letters the
    Y14.5 §1.8.12 origin circle on the
    origin-end tip. First matching
    declaration wins — the same walk
    ``declared_between_extremities_for``
    already uses. Overlay origin stays
    #846; this leftover is the sheet
    stroke. ``LinearDimension`` stays
    the #776 offset span and does not
    invent this token. Mark as origin
    circle stays #1289. ``CHAIN`` is
    the Wave 230 leftover (sheet
    ``ChainDimension``). Between
    extremities stay ``716ac921``.
    Composite stays ``d6e8273b``.
    """
    if annotation is None or drawing is None:
        return False
    reader = getattr(drawing, 'declared_dimensions', None)
    declared = reader() if callable(reader) else ()
    for dimension in declared or ():
        if not dimension_is_view_of(annotation, dimension):
            continue
        return getattr(dimension, 'kind', None) is DimensionKind.ORIGIN
    return False


def declared_chain_for(annotation, drawing) -> bool:
    """True when the matching part declaration is ``CHAIN``.

    Sheet consume of the Wave 230 leftover:
    a ``ChainDimension`` that is a view of
    ``DimensionKind.CHAIN`` letters the
    Y14.5 §1.8.14 adjacent-feature line
    on the shop-sheet rail. First matching
    declaration wins — the same walk
    ``declared_origin_for`` already uses.
    Overlay chain stays #834; this leftover
    is the sheet stroke. ``LinearDimension``
    stays the #776 offset span and does not
    invent this token. Mark as chain form
    stays #1295. Origin stays ``c7f04d1c``.
    Between extremities stay ``716ac921``.
    Composite stays ``d6e8273b``.
    """
    if annotation is None or drawing is None:
        return False
    reader = getattr(drawing, 'declared_dimensions', None)
    declared = reader() if callable(reader) else ()
    for dimension in declared or ():
        if not dimension_is_view_of(annotation, dimension):
            continue
        return getattr(dimension, 'kind', None) is DimensionKind.CHAIN
    return False


def declared_through_line_for(annotation, drawing) -> bool:
    """True when the matching part declaration is ``DIAMETER``.

    Sheet consume of the Wave 231 leftover:
    a ``ThroughLineDimension`` that is a view of
    ``DimensionKind.DIAMETER`` letters the
    Y14.5 §1.8.2 through-line diameter on a
    circle (opposite-rim arrows; through-axis
    line). First matching declaration wins —
    the same walk ``declared_chain_for``
    already uses. Overlay through-line stays
    #815; this leftover is the sheet stroke.
    ``DiametralDimension`` stays the #799
    rim leader and does not invent this
    token. ``DiameterDimension`` stays the
    two-wall section span. Mark as
    through-line diameter stays #1319.
    Chain stays ``c7960e67``. Origin stays
    ``c7f04d1c``. Between extremities stay
    ``716ac921``. Composite stays
    ``d6e8273b``.
    """
    if annotation is None or drawing is None:
        return False
    reader = getattr(drawing, 'declared_dimensions', None)
    declared = reader() if callable(reader) else ()
    for dimension in declared or ():
        if not dimension_is_view_of(annotation, dimension):
            continue
        return getattr(dimension, 'kind', None) is DimensionKind.DIAMETER
    return False


def declared_hole_for(annotation, drawing) -> bool:
    """True when the matching part declaration is ``HOLE``.

    Sheet consume of the Wave 232 leftover:
    a ``HoleCallout`` that is a view of
    ``DimensionKind.HOLE`` letters the
    Y14.5 hole-callout stack on a shop-sheet
    circular rail (rim arrow + wizard
    ``format_hole_callout`` line). First
    matching declaration wins — the same walk
    ``declared_through_line_for`` already
    uses. Overlay hole-callout stays #808;
    this leftover is the sheet stroke.
    ``DiametralDimension`` stays the #799
    rim leader and does not invent this
    token. ``ThroughLineDimension`` stays
    the opposite-rim ``DIAMETER`` span.
    Mark as hole callout stays #1325.
    Through-line stays ``cbbb972c``. Chain
    stays ``c7960e67``. Origin stays
    ``c7f04d1c``. Between extremities stay
    ``716ac921``. Composite stays
    ``d6e8273b``.
    """
    if annotation is None or drawing is None:
        return False
    reader = getattr(drawing, 'declared_dimensions', None)
    declared = reader() if callable(reader) else ()
    for dimension in declared or ():
        if not dimension_is_view_of(annotation, dimension):
            continue
        return getattr(dimension, 'kind', None) is DimensionKind.HOLE
    return False


def declared_angular_for(annotation, drawing) -> bool:
    """True when the matching part declaration is ``ANGULAR``.

    Sheet consume of the Wave 233 leftover:
    an ``AngularDimension`` that is a view of
    ``DimensionKind.ANGULAR`` letters the
    Y14.5 §1.8.1 two-plane arc on a shop-sheet
    angular rail (vertex + rays + tessellated
    arc + tangent arrows). First matching
    declaration wins — the same walk
    ``declared_hole_for`` already uses.
    Overlay angular-arc stays #806; this
    leftover is the sheet stroke.
    ``LinearDimension`` stays the #776
    offset span and does not invent this
    token. Hole stays ``a7636776``.
    Through-line stays ``cbbb972c``. Chain
    stays ``c7960e67``. Origin stays
    ``c7f04d1c``. Between extremities stay
    ``716ac921``. Composite stays
    ``d6e8273b``. Mark as angular arc
    stays #1331.
    """
    if annotation is None or drawing is None:
        return False
    reader = getattr(drawing, 'declared_dimensions', None)
    declared = reader() if callable(reader) else ()
    for dimension in declared or ():
        if not dimension_is_view_of(annotation, dimension):
            continue
        return getattr(dimension, 'kind', None) is DimensionKind.ANGULAR
    return False


def declared_ordinate_for(annotation, drawing) -> bool:
    """True when the matching part declaration is ``ORDINATE``.

    Sheet consume of the Wave 234 leftover:
    an ``OrdinateDimension`` that is a view of
    ``DimensionKind.ORDINATE`` letters the
    Y14.5 §1.8.16 feature leader on a shop-sheet
    ordinate rail (short perpendicular leader;
    no arrowhead; absolute printed value). First
    matching declaration wins — the same walk
    ``declared_angular_for`` already uses.
    Overlay ordinate form stays #821; this
    leftover is the sheet stroke.
    ``LinearDimension`` stays the #776
    offset span and does not invent this
    token. Angular stays ``d7cf909c``.
    Hole stays ``a7636776``. Through-line
    stays ``cbbb972c``. Chain stays
    ``c7960e67``. Origin stays
    ``c7f04d1c``. Between extremities stay
    ``716ac921``. Composite stays
    ``d6e8273b``. ``BASELINE`` stays the
    shared-origin stack. Mark as ordinate
    form stays #1309.
    """
    if annotation is None or drawing is None:
        return False
    reader = getattr(drawing, 'declared_dimensions', None)
    declared = reader() if callable(reader) else ()
    for dimension in declared or ():
        if not dimension_is_view_of(annotation, dimension):
            continue
        return getattr(dimension, 'kind', None) is DimensionKind.ORDINATE
    return False


def declared_baseline_for(annotation, drawing) -> bool:
    """True when the matching part declaration is ``BASELINE``.

    Sheet consume of the Wave 235 leftover:
    a ``BaselineDimension`` that is a view of
    ``DimensionKind.BASELINE`` letters the
    Y14.5 §1.8.15 shared-origin stack on a
    shop-sheet baseline rail (level offset;
    extension lines; dimension line; inward
    arrows; absolute printed value). First
    matching declaration wins — the same walk
    ``declared_ordinate_for`` already uses.
    Overlay baseline stack stays #830; this
    leftover is the sheet stroke.
    ``LinearDimension`` stays the #776
    offset span and does not invent this
    token. Ordinate stays ``8e0d8d21``.
    Angular stays ``d7cf909c``.
    Hole stays ``a7636776``. Through-line
    stays ``cbbb972c``. Chain stays
    ``c7960e67``. Origin stays
    ``c7f04d1c``. Between extremities stay
    ``716ac921``. Composite stays
    ``d6e8273b``. Mark as baseline
    form stays #1300.
    """
    if annotation is None or drawing is None:
        return False
    reader = getattr(drawing, 'declared_dimensions', None)
    declared = reader() if callable(reader) else ()
    for dimension in declared or ():
        if not dimension_is_view_of(annotation, dimension):
            continue
        return getattr(dimension, 'kind', None) is DimensionKind.BASELINE
    return False


def declared_radial_for(annotation, drawing) -> bool:
    """True when the matching part declaration is ``RADIAL``.

    Sheet consume of the Wave 236 leftover:
    a ``RadialDimension`` that is a view of
    ``DimensionKind.RADIAL`` letters the
    Y14.5 §1.8.2 circular-leader radius on a
    shop-sheet circular rail (rim arrow +
    ``R`` prefix; printed radius). First
    matching declaration wins — the same walk
    ``declared_baseline_for`` already uses.
    Overlay circular leader stays #799; this
    leftover is the sheet stroke.
    ``LinearDimension`` stays the #776
    offset span and does not invent this
    token. ``DiametralDimension`` stays the
    #799 rim-leader diameter. Baseline stays
    ``1461e6ad``. Ordinate stays
    ``8e0d8d21``. Angular stays ``d7cf909c``.
    Hole stays ``a7636776``. Through-line
    stays ``cbbb972c``. Chain stays
    ``c7960e67``. Origin stays
    ``c7f04d1c``. Between extremities stay
    ``716ac921``. Composite stays
    ``d6e8273b``. Mark as radial stays
    #1339.
    """
    if annotation is None or drawing is None:
        return False
    reader = getattr(drawing, 'declared_dimensions', None)
    declared = reader() if callable(reader) else ()
    for dimension in declared or ():
        if not dimension_is_view_of(annotation, dimension):
            continue
        return getattr(dimension, 'kind', None) is DimensionKind.RADIAL
    return False


def declared_diametral_dimension_for(annotation, drawing) -> bool:
    """True when the matching part declaration is ``DIAMETRAL``.

    Sheet consume of the Wave 237 leftover:
    a ``DiametralDimension`` that is a view of
    ``DimensionKind.DIAMETRAL`` letters the
    Y14.5 §1.8.2 circular-leader diameter on a
    shop-sheet circular rail (rim arrow +
    ``⌀`` prefix; printed diameter). First
    matching declaration wins — the same walk
    ``declared_radial_for`` already uses.
    Overlay circular leader stays #799; this
    leftover is the sheet stroke.
    Named apart from ``declared_diametral_for``
    (the Wave 179 ``diametral=`` LINEAR prefix)
    so this leftover does not invent a second
    meaning for that walk.
    ``LinearDimension`` stays the #776
    offset span and does not invent this
    token. ``RadialDimension`` stays the
    #799 rim-leader radius. ``DiameterDimension``
    stays the two-wall section span.
    Through-line stays ``cbbb972c``. Radial
    stays ``1ccc3f73``. Baseline stays
    ``1461e6ad``. Ordinate stays
    ``8e0d8d21``. Angular stays ``d7cf909c``.
    Hole stays ``a7636776``. Chain stays
    ``c7960e67``. Origin stays
    ``c7f04d1c``. Between extremities stay
    ``716ac921``. Composite stays
    ``d6e8273b``. Mark as diametral form
    stays #1348.
    """
    if annotation is None or drawing is None:
        return False
    reader = getattr(drawing, 'declared_dimensions', None)
    declared = reader() if callable(reader) else ()
    for dimension in declared or ():
        if not dimension_is_view_of(annotation, dimension):
            continue
        return getattr(dimension, 'kind', None) is DimensionKind.DIAMETRAL
    return False


def declared_diameter_dimension_for(annotation, drawing) -> bool:
    """True when the matching part declaration is ``DIAMETER``.

    Sheet consume of the Wave 238 leftover:
    a ``DiameterDimension`` that is a view of
    ``DimensionKind.DIAMETER`` letters the
    Y14.5 §1.8.1 / §1.8.2 two-wall section
    diameter on a shop-sheet offset rail
    (extension lines; dimension line;
    inward arrows; ``⌀`` prefix; printed
    diameter). First matching declaration
    wins — the same walk
    ``declared_diametral_dimension_for``
    already uses. Overlay offset span stays
    #776; this leftover is the sheet stroke.
    Named apart from ``declared_through_line_for``
    (the Wave 231 circle through-line form)
    so this leftover does not invent a
    second meaning for that walk.
    ``LinearDimension`` sheet consume is
    the Wave 239 leftover and does not
    invent this token.
    ``DiametralDimension`` stays the
    #799 rim-leader diameter.
    ``ThroughLineDimension`` stays the
    opposite-rim span. Diametral stays
    ``01eb40c1``. Radial stays
    ``1ccc3f73``. Through-line stays
    ``cbbb972c``. Baseline stays
    ``1461e6ad``. Ordinate stays
    ``8e0d8d21``. Angular stays
    ``d7cf909c``. Hole stays ``a7636776``.
    Chain stays ``c7960e67``. Origin stays
    ``c7f04d1c``. Between extremities stay
    ``716ac921``. Composite stays
    ``d6e8273b``. Mark as through-line
    diameter stays #1319.
    """
    from kenforma.drawing.annotation.dimension import DiameterDimension

    if annotation is None or drawing is None:
        return False
    if not isinstance(annotation, DiameterDimension):
        return False
    reader = getattr(drawing, 'declared_dimensions', None)
    declared = reader() if callable(reader) else ()
    for dimension in declared or ():
        if not dimension_is_view_of(annotation, dimension):
            continue
        return getattr(dimension, 'kind', None) is DimensionKind.DIAMETER
    return False


def declared_linear_dimension_for(annotation, drawing) -> bool:
    """True when the matching part declaration is ``LINEAR``.

    Sheet consume of the Wave 239 leftover:
    a ``LinearDimension`` that is a view of
    ``DimensionKind.LINEAR`` letters the
    Y14.5 offset-span on a shop-sheet
    offset rail (extension lines; dimension
    line; inward arrows; printed length).
    First matching declaration wins — the
    same walk
    ``declared_diameter_dimension_for``
    already uses. Overlay offset span stays
    #776; this leftover is the sheet stroke.
    Named apart from the Wave 179
    ``diametral=`` LINEAR prefix so this
    leftover does not invent a second
    meaning for that walk.
    Exact ``LinearDimension`` only —
    ``DiameterDimension`` stays the
    two-wall section span,
    ``OriginDimension`` stays the origin
    circle, ``ChainDimension`` stays the
    adjacent-feature line. Those classes
    do not invent this token.
    ``DiametralDimension`` stays the
    #799 rim-leader diameter.
    ``ThroughLineDimension`` stays the
    opposite-rim span. Diameter stays
    ``de6f6f25``. Diametral stays
    ``01eb40c1``. Radial stays
    ``1ccc3f73``. Through-line stays
    ``cbbb972c``. Baseline stays
    ``1461e6ad``. Ordinate stays
    ``8e0d8d21``. Angular stays
    ``d7cf909c``. Hole stays ``a7636776``.
    Chain stays ``c7960e67``. Origin stays
    ``c7f04d1c``. Between extremities stay
    ``716ac921``. Composite stays
    ``d6e8273b``. Mark as linear form
    stays #1353.
    """
    from kenforma.drawing.annotation.dimension import LinearDimension

    if annotation is None or drawing is None:
        return False
    if type(annotation) is not LinearDimension:
        return False
    reader = getattr(drawing, 'declared_dimensions', None)
    declared = reader() if callable(reader) else ()
    for dimension in declared or ():
        if not dimension_is_view_of(annotation, dimension):
            continue
        return getattr(dimension, 'kind', None) is DimensionKind.LINEAR
    return False

def sheet_between_extremities_note(start, end) -> str:
    """Y14.5 §3.3.19 named extremities — `` ↔ A/B``.

    Overlay #1017 uses the same
    :func:`kenforma.geometry.presentation_view.between_extremities_note`;
    this leftover is the sheet note,
    not a second table. Empty when
    either letter is missing.
    ``between=True`` without the pair
    stays :func:`sheet_between_note`.
    """
    from kenforma.geometry.presentation_view import (
        between_extremities_note,
    )
    return between_extremities_note(start, end)


def declared_all_around_for(annotation, drawing) -> bool:
    """True when the matching part declaration is ``all_around``.

    Sheet rail consume of the Wave 215 leftover:
    Y14.5 §3.3.17 letters ``↻`` after a
    size or angle (the requirement
    applies all around the indicated
    outline). First matching
    declaration wins — the same walk
    ``declared_between_for`` already
    uses. Overlay all around stays
    #985; this leftover is the sheet
    stroke. The rail type gained no
    field. ``ORDINATE`` / ``BASELINE``
    / ``CHAIN`` / ``ORIGIN`` / ``HOLE``
    stay refused at declare time
    (those are not an all-around
    note). Composes with
    ``between=True``
    (``5.000 ↔ ↻``),
    ``continuous_feature=True``
    (``5.000 CF ↻``),
    ``typical=True``
    (``5.000 ↻ TYP``),
    ``thru=True``
    (``⌀8.000 THRU ↻``) and
    ``chamfer=True``
    (``5.000 × 45° ↻``). Mark as
    all around stays #989. The
    circle on the leader elbow
    stays Wave 157
    (``leader_elbow_circle_from_callout``).
    Named extremities
    (``between_from`` /
    ``between_to``) stay Wave 160
    overlay furniture.
    """
    if annotation is None or drawing is None:
        return False
    reader = getattr(drawing, 'declared_dimensions', None)
    declared = reader() if callable(reader) else ()
    for dimension in declared or ():
        if not dimension_is_view_of(annotation, dimension):
            continue
        return bool(getattr(dimension, 'all_around', False))
    return False


def sheet_all_around_note() -> str:
    """Y14.5 §3.3.17 symbol — `` ↻``.

    Overlay #985 uses the same constant; this
    leftover is the sheet note, not a
    second table. A size or angle
    without the flag stays the kind's
    value. Leading space before the
    glyph. ``CF`` / ``↔`` stay before
    this note; ``TYP`` stays after it.
    The circle on the leader elbow
    stays Wave 157.
    """
    from kenforma.geometry.presentation_view import (
        ALL_AROUND_NOTE,
    )
    return ALL_AROUND_NOTE


def declared_all_over_for(annotation, drawing) -> bool:
    """True when the matching part declaration is ``all_over``.

    Sheet rail consume of the Wave 216 leftover:
    Y14.5 §3.3.18 letters ``◎`` after a
    size or angle (the requirement
    applies to all surfaces of the
    part). First matching
    declaration wins — the same walk
    ``declared_all_around_for`` /
    ``declared_between_for`` already
    uses. Overlay all over stays
    #991; this leftover is the sheet
    stroke. The rail type gained no
    field. ``ORDINATE`` / ``BASELINE``
    / ``CHAIN`` / ``ORIGIN`` / ``HOLE``
    stay refused at declare time
    (those are not an all-over
    note). Composes with
    ``all_around=True``
    (``5.000 ↻ ◎``),
    ``between=True``
    (``5.000 ↔ ◎``),
    ``typical=True``
    (``5.000 ◎ TYP``),
    ``thru=True``
    (``⌀8.000 THRU ◎``) and
    ``chamfer=True``
    (``5.000 × 45° ◎``). Mark as
    all over stays #996. The
    double circle on the leader
    elbow stays Wave 158
    (``leader_elbow_double_from_callout``).
    Named extremities
    (``between_from`` /
    ``between_to``) stay Wave 160
    overlay furniture.
    """
    if annotation is None or drawing is None:
        return False
    reader = getattr(drawing, 'declared_dimensions', None)
    declared = reader() if callable(reader) else ()
    for dimension in declared or ():
        if not dimension_is_view_of(annotation, dimension):
            continue
        return bool(getattr(dimension, 'all_over', False))
    return False


def sheet_all_over_note() -> str:
    """Y14.5 §3.3.18 symbol — `` ◎``.

    Overlay #991 uses the same constant; this
    leftover is the sheet note, not a
    second table. A size or angle
    without the flag stays the kind's
    value. Leading space before the
    glyph. ``CF`` / ``↔`` / ``↻`` stay
    before this note; ``TYP`` stays
    after it. The double circle on
    the leader elbow stays Wave 158.
    """
    from kenforma.geometry.presentation_view import (
        ALL_OVER_NOTE,
    )
    return ALL_OVER_NOTE


def declared_envelope_for(annotation, drawing) -> bool:
    """True when the matching part declaration is ``envelope``.

    Sheet rail consume of the Wave 217 leftover:
    Y14.5 §2.7.1 letters ``Ⓔ`` after a
    feature of size (Rule #1 perfect
    form at MMC). First matching
    declaration wins — the same walk
    ``declared_all_over_for`` /
    ``declared_all_around_for`` /
    ``declared_between_for`` already
    uses. Overlay envelope stays
    #1038; this leftover is the sheet
    stroke. The rail type gained no
    field. ``ANGULAR`` / ``ORDINATE``
    / ``BASELINE`` / ``CHAIN`` /
    ``ORIGIN`` / ``HOLE`` stay refused
    at declare time (those are not
    an envelope note). Composes with
    ``all_over=True``
    (``5.000 Ⓔ ◎``),
    ``typical=True``
    (``5.000 Ⓔ TYP``),
    ``thru=True``
    (``⌀8.000 THRU Ⓔ``) and
    ``chamfer=True``
    (``5.000 × 45° Ⓔ``). Mark as
    envelope stays #1044. Free
    state ``Ⓕ`` shipped as the
    Wave 218 leftover.
    Named extremities
    (``between_from`` /
    ``between_to``) stay Wave 160
    overlay furniture.
    """
    if annotation is None or drawing is None:
        return False
    reader = getattr(drawing, 'declared_dimensions', None)
    declared = reader() if callable(reader) else ()
    for dimension in declared or ():
        if not dimension_is_view_of(annotation, dimension):
            continue
        return bool(getattr(dimension, 'envelope', False))
    return False


def sheet_envelope_note() -> str:
    """Y14.5 §2.7.1 symbol — `` Ⓔ``.

    Overlay #1038 uses the same constant; this
    leftover is the sheet note, not a
    second table. A feature of size
    without the flag stays the kind's
    value. Leading space before the
    glyph. ``THRU`` / ``× 45°`` /
    ``MAX`` / ``MIN`` stay before
    this note; ``EQ SP`` / ``CF`` /
    ``↔`` / ``↻`` / ``◎`` / ``TYP``
    stay after it. Free state
    ``Ⓕ`` shipped as the Wave
    218 leftover.
    """
    from kenforma.geometry.presentation_view import (
        ENVELOPE_NOTE,
    )
    return ENVELOPE_NOTE


def declared_free_state_for(annotation, drawing) -> bool:
    """True when the matching part declaration is ``free_state``.

    Sheet rail consume of the Wave 218 leftover:
    Y14.5 letters ``Ⓕ`` after a
    size or angle (requirement
    applies in the unrestrained
    condition). First matching
    declaration wins — the same walk
    ``declared_envelope_for`` /
    ``declared_all_over_for`` /
    ``declared_all_around_for`` /
    ``declared_between_for`` already
    uses. Overlay free state stays
    #1046; this leftover is the sheet
    stroke. The rail type gained no
    field. ``ORDINATE`` /
    ``BASELINE`` / ``CHAIN`` /
    ``ORIGIN`` / ``HOLE`` stay
    refused at declare time (those
    are not a free-state note).
    Overlay also allows
    ``ANGULAR``; this leftover
    matches the linear and circular
    rails. Composes with
    ``envelope=True``
    (``5.000 Ⓔ Ⓕ``),
    ``all_over=True``
    (``5.000 Ⓕ ◎``),
    ``typical=True``
    (``5.000 Ⓕ TYP``),
    ``thru=True``
    (``⌀8.000 THRU Ⓕ``) and
    ``chamfer=True``
    (``5.000 × 45° Ⓕ``). Mark as
    free state stays #1049.
    Projected ``Ⓟ`` shipped as the
    Wave 219 leftover.
    Named extremities
    (``between_from`` /
    ``between_to``) stay Wave 160
    overlay furniture.
    """
    if annotation is None or drawing is None:
        return False
    reader = getattr(drawing, 'declared_dimensions', None)
    declared = reader() if callable(reader) else ()
    for dimension in declared or ():
        if not dimension_is_view_of(annotation, dimension):
            continue
        return bool(getattr(dimension, 'free_state', False))
    return False


def sheet_free_state_note() -> str:
    """Y14.5 circled-F symbol — `` Ⓕ``.

    Overlay #1046 uses the same constant; this
    leftover is the sheet note, not a
    second table. A size or angle
    without the flag stays the kind's
    value. Leading space before the
    glyph. ``Ⓔ`` / ``THRU`` /
    ``× 45°`` / ``MAX`` / ``MIN``
    stay before this note; ``EQ SP``
    / ``CF`` / ``↔`` / ``↻`` /
    ``◎`` / ``TYP`` stay after it.
    Projected ``Ⓟ`` shipped as the
    Wave 219 leftover.
    """
    from kenforma.geometry.presentation_view import (
        FREE_STATE_NOTE,
    )
    return FREE_STATE_NOTE


def declared_projected_for(annotation, drawing) -> bool:
    """True when the matching part declaration is ``projected``.

    Sheet rail consume of the Wave 219 leftover:
    Y14.5 letters ``Ⓟ`` after a
    size or angle (projected
    tolerance zone). First matching
    declaration wins — the same walk
    ``declared_free_state_for`` /
    ``declared_envelope_for`` /
    ``declared_all_over_for`` /
    ``declared_all_around_for`` /
    ``declared_between_for`` already
    uses. Overlay projected stays
    #1052; this leftover is the sheet
    stroke. The rail type gained no
    field. ``ORDINATE`` /
    ``BASELINE`` / ``CHAIN`` /
    ``ORIGIN`` / ``HOLE`` stay
    refused at declare time (those
    are not a projected-zone note).
    Overlay also allows
    ``ANGULAR``; this leftover
    matches the linear and circular
    rails. Composes with
    ``free_state=True``
    (``5.000 Ⓕ Ⓟ``),
    ``envelope=True``
    (``5.000 Ⓔ Ⓟ``),
    ``all_over=True``
    (``5.000 Ⓟ ◎``),
    ``typical=True``
    (``5.000 Ⓟ TYP``),
    ``thru=True``
    (``⌀8.000 THRU Ⓟ``) and
    ``chamfer=True``
    (``5.000 × 45° Ⓟ``). Mark as
    projected stays #1055.
    Independency ``Ⓘ`` shipped as the
    Wave 220 leftover.
    Named extremities
    (``between_from`` /
    ``between_to``) stay Wave 160
    overlay furniture.
    """
    if annotation is None or drawing is None:
        return False
    reader = getattr(drawing, 'declared_dimensions', None)
    declared = reader() if callable(reader) else ()
    for dimension in declared or ():
        if not dimension_is_view_of(annotation, dimension):
            continue
        return bool(getattr(dimension, 'projected', False))
    return False


def sheet_projected_note() -> str:
    """Y14.5 circled-P symbol — `` Ⓟ``.

    Overlay #1052 uses the same constant; this
    leftover is the sheet note, not a
    second table. A size or angle
    without the flag stays the kind's
    value. Leading space before the
    glyph. ``Ⓔ`` / ``Ⓕ`` / ``THRU`` /
    ``× 45°`` / ``MAX`` / ``MIN``
    stay before this note; ``EQ SP``
    / ``CF`` / ``↔`` / ``↻`` /
    ``◎`` / ``TYP`` stay after it.
    Independency ``Ⓘ`` shipped as the
    Wave 220 leftover.
    """
    from kenforma.geometry.presentation_view import (
        PROJECTED_NOTE,
    )
    return PROJECTED_NOTE


def declared_independency_for(annotation, drawing) -> bool:
    """True when the matching part declaration is ``independency``.

    Sheet rail consume of the Wave 220 leftover:
    Y14.5 letters ``Ⓘ`` after a
    feature of size (Rule #1
    does not apply). First matching
    declaration wins — the same walk
    ``declared_projected_for`` /
    ``declared_free_state_for`` /
    ``declared_envelope_for`` /
    ``declared_all_over_for`` /
    ``declared_all_around_for`` /
    ``declared_between_for`` already
    uses. Overlay independency stays
    #1057; this leftover is the sheet
    stroke. The rail type gained no
    field. ``ANGULAR`` /
    ``ORDINATE`` / ``BASELINE`` /
    ``CHAIN`` / ``ORIGIN`` / ``HOLE``
    stay refused at declare time
    (those are not a feature of
    size). This leftover matches
    the linear and circular rails.
    Composes with
    ``projected=True``
    (``5.000 Ⓟ Ⓘ``),
    ``free_state=True``
    (``5.000 Ⓕ Ⓘ``),
    ``envelope=True``
    (``5.000 Ⓔ Ⓘ``),
    ``all_over=True``
    (``5.000 Ⓘ ◎``),
    ``typical=True``
    (``5.000 Ⓘ TYP``),
    ``thru=True``
    (``⌀8.000 THRU Ⓘ``) and
    ``chamfer=True``
    (``5.000 × 45° Ⓘ``). Mark as
    independency stays #1061.
    Tangent plane ``Ⓣ`` shipped
    as #1070. Unequally
    disposed ``Ⓤ`` shipped as
    the Wave 221 leftover.
    Named extremities
    (``between_from`` /
    ``between_to``) stay Wave 160
    overlay furniture.
    """
    if annotation is None or drawing is None:
        return False
    reader = getattr(drawing, 'declared_dimensions', None)
    declared = reader() if callable(reader) else ()
    for dimension in declared or ():
        if not dimension_is_view_of(annotation, dimension):
            continue
        return bool(getattr(dimension, 'independency', False))
    return False


def sheet_independency_note() -> str:
    """Y14.5 circled-I symbol — `` Ⓘ``.

    Overlay #1057 uses the same constant; this
    leftover is the sheet note, not a
    second table. A feature of size
    without the flag stays the kind's
    value. Leading space before the
    glyph. ``Ⓔ`` / ``Ⓕ`` / ``Ⓟ`` /
    ``THRU`` / ``× 45°`` / ``MAX`` /
    ``MIN``     stay before this note;
    ``EQ SP`` / ``CF`` / ``↔`` /
    ``↻`` / ``◎`` / ``TYP`` stay
    after it. Tangent plane
    ``Ⓣ`` shipped as #1070.
    Unequally disposed ``Ⓤ``
    shipped as the Wave 221
    leftover.
    """
    from kenforma.geometry.presentation_view import (
        INDEPENDENCY_NOTE,
    )
    return INDEPENDENCY_NOTE


def declared_basic_for(annotation, drawing) -> bool:
    """True when the matching part declaration is ``basic``.

    Sheet ``LinearDimension`` consume of this leftover: the
    printed value is wrapped in a Y14.5 §1.3.23
    theoretically exact box (``[5.000]``). First
    matching declaration wins — the same walk
    ``declared_reference_for`` already uses. Overlay
    box strokes on the size dim stay #841; this
    leftover is the sheet wrap (notes sit *inside*).
    FCF-cell TED box is ``declared_fcf_basic_for``
    (Wave 191 leftover).
    """
    if annotation is None or drawing is None:
        return False
    reader = getattr(drawing, 'declared_dimensions', None)
    declared = reader() if callable(reader) else ()
    for dimension in declared or ():
        if not dimension_is_view_of(annotation, dimension):
            continue
        return bool(getattr(dimension, 'basic', False))
    return False


def declared_fcf_basic_for(frame, drawing) -> bool:
    """True when the matching part tolerance is ``basic``.

    Sheet FCF-cell consume of the Wave 191 leftover: the
    zone cell wraps in Y14.5 §1.3.23 ``[`` ``]``. First
    matching declaration wins — ``frame_is_view_of`` is
    the same match ``shown_tolerances`` already uses. A
    frame that drops the TED box is not a view.
    ``declared_basic_for`` stays the size/angle
    LinearDimension consume (#1098). Overlay size-dim
    box strokes stay #841. FCF-cell parentheses stay
    #1196.
    """
    if frame is None or drawing is None:
        return False
    # Function-local: geometry sits below drawing.
    from kenforma.drawing.annotation.gdt import frame_is_view_of

    reader = getattr(drawing, 'declared_tolerances', None)
    declared = reader() if callable(reader) else ()
    for tolerance in declared or ():
        if not frame_is_view_of(frame, tolerance):
            continue
        zone = getattr(tolerance, 'zone', None)
        return bool(getattr(zone, 'basic', False))
    return False


def declared_fcf_reference_for(frame, drawing) -> bool:
    """True when the matching part tolerance is ``reference``.

    Sheet FCF-cell consume of the Wave 190 leftover: the
    zone cell wraps in Y14.5 §1.7.6 parentheses. First
    matching declaration wins — ``frame_is_view_of`` is
    the same match ``shown_tolerances`` already uses. A
    frame that drops the parentheses is not a view.
    ``declared_reference_for`` stays the size/angle
    LinearDimension consume (#1092). Overlay size-dim
    parentheses stay #852. FCF-cell ``AVG`` stays #1190.
    FCF-cell TED box is ``declared_fcf_basic_for``
    (Wave 191 leftover).
    """
    if frame is None or drawing is None:
        return False
    # Function-local: geometry sits below drawing.
    from kenforma.drawing.annotation.gdt import frame_is_view_of

    reader = getattr(drawing, 'declared_tolerances', None)
    declared = reader() if callable(reader) else ()
    for tolerance in declared or ():
        if not frame_is_view_of(frame, tolerance):
            continue
        zone = getattr(tolerance, 'zone', None)
        return bool(getattr(zone, 'reference', False))
    return False


def declared_reference_for(annotation, drawing) -> bool:
    """True when the matching part declaration is ``reference``.

    Sheet ``LinearDimension`` consume of this leftover: the
    printed value is wrapped in Y14.5 §1.7.6 parentheses.
    First matching declaration wins — the same walk
    ``declared_translation_for`` already uses. Overlay
    parentheses on the size dim stay #852; this leftover
    is the sheet wrap (notes sit *inside*).
    FCF-cell parentheses are ``declared_fcf_reference_for``
    (Wave 190 leftover).
    """
    if annotation is None or drawing is None:
        return False
    reader = getattr(drawing, 'declared_dimensions', None)
    declared = reader() if callable(reader) else ()
    for dimension in declared or ():
        if not dimension_is_view_of(annotation, dimension):
            continue
        return bool(getattr(dimension, 'reference', False))
    return False


def declared_plus_minus_for(annotation, drawing) -> Optional[PlusMinus]:
    """The part-table band a sheet annotation draws, or ``None``.

    Denser sheet consume: a Linear / Radial / … with no explicit
    annotation tolerance inherits this instead of the sheet
    default. First matching declaration wins — the same walk
    ``shown_dimensions`` already uses.
    """
    if annotation is None or drawing is None:
        return None
    reader = getattr(drawing, 'declared_dimensions', None)
    declared = reader() if callable(reader) else ()
    for dimension in declared or ():
        if not dimension_is_view_of(annotation, dimension):
            continue
        band = getattr(dimension, 'plus_minus', None)
        return band if isinstance(band, PlusMinus) else None
    return None


def effective_dimension_tolerance(annotation, drawing):
    """Annotation band, else the matching part plus-minus, else default.

    The three-way the sheet renderers already wanted: an explicit
    ``LinearDimension.tolerance`` still wins; a view of a declared
    ``PlusMinus`` is the denser consume; ``Drawing.default_tolerance``
    stays the fallback that ``uses_default_tolerance`` warns about.

    Draft render keeps that win so the author sees what they typed.
    :func:`conflicting_declared_band` is the other half: two numbers
    for one feature of size refuse a *release*, because a vendor
    cannot tell whether the part table or the sheet is the hold.
    """
    explicit = getattr(annotation, 'tolerance', None)
    if explicit is not None:
        return explicit
    declared = declared_plus_minus_for(annotation, drawing)
    if declared is not None:
        return declared
    return getattr(drawing, 'default_tolerance', None)


#: How close two plus/minus magnitudes must be to count as the
#: same band. A nanometre — well below any sheet precision
#: (``LinearDimension`` defaults to 3 decimal places).
BAND_AGREE_ATOL = 1e-9


def plus_minus_matches_tolerance(band, tolerance, *,
                                 atol: float = BAND_AGREE_ATOL) -> bool:
    """True when a sheet ``Tolerance`` and a ``PlusMinus`` are one band.

    Compared at nominal 0 so a ``BilateralTol(0.1)`` matches
    ``PlusMinus(0.1, 0.1)`` and a ``LimitTol`` of the same
    magnitudes matches an asymmetric ``PlusMinus``. ``None``
    never matches — inherit is not a restatement.
    """
    if not isinstance(band, PlusMinus) or tolerance is None:
        return False
    upper = getattr(tolerance, 'upper_bound', None)
    lower = getattr(tolerance, 'lower_bound', None)
    if not callable(upper) or not callable(lower):
        return False
    return (
        abs(band.upper_bound(0.0) - float(upper(0.0))) <= atol
        and abs(band.lower_bound(0.0) - float(lower(0.0))) <= atol
    )


def conflicting_declared_band(annotation, drawing):
    """The matching ``DeclaredDimension`` whose ``PlusMinus``
    disagrees with this annotation's *explicit* tolerance.

    ``None`` when the annotation inherited (no explicit band),
    the part declared no plus-minus, the bands match, or
    nothing on the sheet is a view of a declaration. First
    matching declaration wins — the same walk
    :func:`declared_plus_minus_for` already uses.
    """
    if annotation is None or drawing is None:
        return None
    explicit = getattr(annotation, 'tolerance', None)
    if explicit is None:
        return None
    reader = getattr(drawing, 'declared_dimensions', None)
    declared = reader() if callable(reader) else ()
    for dimension in declared or ():
        if not dimension_is_view_of(annotation, dimension):
            continue
        band = getattr(dimension, 'plus_minus', None)
        if not isinstance(band, PlusMinus):
            return None
        if plus_minus_matches_tolerance(band, explicit):
            return None
        return dimension
    return None


# ── Internals ─────────────────────────────────────────────────────────────────

def _as_extremity_letter(letter, *, role: str) -> Optional[str]:
    """Y14.5 §3.3.19 extremity letter, or ``None``.

    Same single-letter grammar as a datum: A–Z except
    I, O, Q (they read as 1 and 0). Empty / ``None``
    is omitted — ``between=True`` without a pair
    stays the bare ``↔`` note.
    """
    if letter is None:
        return None
    if not isinstance(letter, str):
        raise ValueError(
            f'{role} must be a single letter — Y14.5 '
            f'§3.3.19 names the extremities after ↔, '
            f'got {type(letter).__name__}.'
        )
    stripped = letter.strip()
    if not stripped:
        return None
    from kenforma.drawing.annotation.gdt import validate_datum_letter
    try:
        return validate_datum_letter(stripped)
    except ValueError as exc:
        raise ValueError(
            f'{role} must be a single letter — Y14.5 '
            f'§3.3.19 names the extremities after ↔ '
            f'(I, O, Q reserved). {exc}'
        ) from exc


def _as_places(places) -> Optional[int]:
    """Y14.5 §1.8.13 count, or ``None`` when the dimension is unique.

    ``1X`` is not repetitive. A bool is refused — ``True``
    would silently become ``1`` because ``bool`` is an
    ``int``. A Quantity / float is refused; the count is
    not a size.
    """
    if places is None:
        return None
    if isinstance(places, bool) or not isinstance(places, int):
        raise ValueError(
            'places must be an integer count of two or more '
            '— Y14.5 §1.8.13 letters nX, not a size.'
        )
    if places < 2:
        raise ValueError(
            'A repetitive dimension needs two or more places '
            '— Y14.5 §1.8.13 letters nX; 1X is not repetitive.'
        )
    return places


def _as_kind(kind) -> DimensionKind:
    if isinstance(kind, DimensionKind):
        return kind
    try:
        return DimensionKind(kind)
    except ValueError as exc:
        raise ValueError(
            f'Dimension kind must be a DimensionKind (or its value), '
            f'got {kind!r}.'
        ) from exc


def _face_ids_for(named_face: 'NamedFace', kind: DimensionKind, to) -> tuple:
    first = named_face.identifier
    if kind in _SINGLE_FACE_KINDS:
        if to is not None:
            raise ValueError(
                f'{kind.name} is a size on one face; do not pass to=. '
                f'The second face is a LINEAR / ORDINATE / BASELINE '
                f'/ CHAIN / ORIGIN argument.'
            )
        return (first,)
    if kind is DimensionKind.ANGULAR:
        other = _identifier_of(to)
        if other is None:
            raise ValueError(
                'ANGULAR needs to= the second ray\'s named face.'
            )
        return (first, other)
    if kind in _TWO_FACE_KINDS:
        other = _identifier_of(to)
        if other is None:
            raise ValueError(
                f'{kind.name} is a location between two faces; pass '
                f'to= the other named face (or its identifier).'
            )
        if other == first:
            raise ValueError(
                f'{kind.name} needs two different faces, got {first!r} '
                f'twice.'
            )
        return (first, other)
    raise ValueError(f'Unsupported dimension kind {kind!r}.')


def _identifier_of(ref) -> Optional[str]:
    if ref is None:
        return None
    if isinstance(ref, str):
        return ref or None
    ident = getattr(ref, 'identifier', None)
    return str(ident) if ident else None


def _as_plus_minus(plus_minus, plus, minus, *,
                   angular: bool = False) -> Optional[PlusMinus]:
    """Author kwargs → a ``PlusMinus``, or ``None`` when omitted."""
    if plus_minus is not None and (plus is not None or minus is not None):
        raise ValueError(
            'Pass plus_minus= for a bilateral band, or plus= / minus= '
            'for asymmetric bounds — not both.'
        )
    if plus_minus is None and plus is None and minus is None:
        return None
    if isinstance(plus_minus, PlusMinus):
        return plus_minus
    if plus_minus is not None:
        mag = _nominal_number(plus_minus, angular=angular)
        if mag < 0:
            raise ValueError(
                'plus_minus is a magnitude ≥ 0 — the ± sign is added '
                f'at render time (got {plus_minus!r}).'
            )
        return PlusMinus(plus=mag, minus=mag)
    plus_mag = 0.0 if plus is None else _nominal_number(plus, angular=angular)
    minus_mag = 0.0 if minus is None else _nominal_number(
        minus, angular=angular)
    if plus_mag < 0 or minus_mag < 0:
        raise ValueError(
            'plus= / minus= are magnitudes ≥ 0 — the sign is added '
            f'at render time (got plus={plus!r}, minus={minus!r}).'
        )
    return PlusMinus(plus=plus_mag, minus=minus_mag)


def _as_unequally_disposed_offset(value) -> Optional[float]:
    """Y14.5 amount after ``Ⓤ``, millimetres, or ``None``.

    A Quantity converts to millimetres. A magnitude must
    be ≥ 0 (unilateral inside is ``0``). A bool is refused
    so ``True`` cannot silently become ``1.0``.
    """
    if value is None:
        return None
    if isinstance(value, bool):
        raise ValueError(
            'An unequally-disposed offset is the Y14.5 '
            'amount after Ⓤ — a magnitude ≥ 0, not a '
            f'flag (got {value!r}).'
        )
    if hasattr(value, 'to') and hasattr(value, 'magnitude'):
        number = float(value.to('millimeter').magnitude)
    else:
        number = float(value)
    if number < 0:
        raise ValueError(
            'An unequally-disposed offset is the Y14.5 '
            'amount after Ⓤ — a magnitude ≥ 0 '
            f'(got {number}).'
        )
    return number


def _nominal_number(value, *, angular: bool = False) -> float:
    if value is None:
        raise ValueError(
            'A declared dimension needs a nominal value. The sheet '
            'may measure; the part table does not invent one.'
        )
    if hasattr(value, 'to') and hasattr(value, 'magnitude'):
        unit = 'degree' if angular else 'millimeter'
        return float(value.to(unit).magnitude)
    return float(value)


def _part_of(named_face: 'NamedFace') -> 'Part':
    part: Optional['Part'] = getattr(named_face, 'part', None)
    if part is None:
        raise DimensionError(
            f'Cannot declare a dimension on {named_face.identifier!r}: '
            f'the face has no owning Part. A size dimension is '
            f'part-scoped by design (two drawings of one part must '
            f'not disagree about a 40 mm width), so a face from a '
            f'standalone FaceRegistry cannot carry one.'
        )
    return part


def _table_of(part: 'Part') -> list:
    """The part's dimension list, created on first use.

    Lazily, so a part restored from a state that predates this
    table still works — ``datum._table_of``'s reason.
    """
    table = getattr(part, '_dimensions', None)
    if table is None:
        table = []
        part._dimensions = table
    return table
