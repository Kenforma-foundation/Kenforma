"""
kenforma.ui.context_menu
========================
What a right-click offers, decided by what the cursor is over.

No Qt import: given a pick and a little state, this returns the entries
a menu should carry, so the decision is testable on the cloud tier and
the widget half stays a `QMenu` that shows a list.

U2 step 3. Step 1 split the right button so a click opens a menu at all;
that menu has shown **the same entries wherever you clicked** ever since,
which the design note calls out — SolidWorks and NX put "a host of menus"
under the right button precisely because each one is about the thing you
aimed at.

The five targets
----------------
From `docs/phase-u2-selection-and-context.md`'s table, plus the Edge
row that waited on the OCC-solid pick (#628):

* :data:`FACE_IN_PART` — a named face, in a part run. One body, no
  instance table, so nothing here is about instances. Fillet /
  Chamfer write the K1 whole-face form (every edge of that face);
  Draft / Shell write ``part.draft`` / ``part.shell`` on that
  handle; Mark as datum writes ``part.named_face(...).as_datum``;
  Declare tolerance writes ``part.named_face(...).tolerance``;
  Declare dimension writes ``part.named_face(...).dimension``;
  Paint this face writes ``part.named_face(...).set_color``;
  Place PMI here chains ``.present_at`` onto that face's last
  dimension or tolerance; Name this face writes
  ``part.rename_face`` (the Named faces panel still only
  scratchpads); Mark as not to scale writes
  ``not_to_scale=True`` onto that face's last dimension;
  Mark as MAX / MIN writes ``maximum=True`` or
  ``minimum=True`` onto that face's last dimension;
  Mark as nX writes ``places=N`` onto that face's
  last dimension; Mark as ST writes
  ``statistical=True`` onto that face's last
  dimension; Mark as ST hexagon writes
  ``statistical=True`` onto that face's last
  ``DeclaredDimension`` so the Y14.5 §2.17
  hexagonal enclosure around ST paints
  (not a redo of #887 Mark as ST or
  #1013 CF hexagon); Mark as origin circle
  rewrites that face's last LINEAR
  ``DeclaredDimension`` to
  ``DimensionKind.ORIGIN`` so the Y14.5
  §1.8.12 origin circle paints (not a
  redo of #1285 ST hexagon, #1274 MMC /
  LMC size, #887 Mark as ST, or #1013
  CF hexagon); Mark as chain form
  rewrites that face's last LINEAR
  ``DeclaredDimension`` to
  ``DimensionKind.CHAIN`` so the Y14.5
  §1.8.14 adjacent-feature line paints
  (not a redo of #1289 origin circle,
  #1285 ST hexagon, #846 origin overlay,
  or #834 chain overlay); Mark as baseline form
  rewrites that face's last LINEAR
  ``DeclaredDimension`` to
  ``DimensionKind.BASELINE`` so the Y14.5
  §1.8.15 shared-origin stack paints
  (not a redo of #1295 chain form,
  #1289 origin circle, #834 chain
  overlay, or #830 baseline overlay);   Mark as ordinate form
  rewrites that face's last LINEAR
  ``DeclaredDimension`` to
  ``DimensionKind.ORDINATE`` so the Y14.5
  §1.8.16 feature-to-value leader paints
  (not a redo of #1300 baseline form,
  #1295 chain form, #1289 origin
  circle, or #821 ordinate overlay); Mark as through-line diameter
  rewrites that face's last DIAMETRAL
  ``DeclaredDimension`` to
  ``DimensionKind.DIAMETER`` so the Y14.5
  §1.8.2 opposite-rim through-line paints
  (not a redo of #1309 ordinate form,
  #1300 baseline form, #1295 chain
  form, #1289 origin circle, #1252
  diametral size, #1128 FCF diametral,
  or #815 through-line overlay); Mark as hole callout
  rewrites that face's last DIAMETRAL
  ``DeclaredDimension`` to
  ``DimensionKind.HOLE`` so the Y14.5
  hole-callout stack paints (not a
  redo of #1319 through-line diameter,
  #1309 ordinate form, #1300 baseline
  form, #1295 chain form, #1289 origin
  circle, #1252 diametral size, #1128
  FCF diametral, Place hole, Mark as
  thru / counterbore / countersink /
  spotface, or #808 hole-callout
  overlay); Mark as angular arc
  rewrites that face's last LINEAR
  ``DeclaredDimension`` to
  ``DimensionKind.ANGULAR`` so the Y14.5
  §1.8.1 vertex-rays arc paints (not a
  redo of #1325 hole callout, #1319
  through-line diameter, #1309
  ordinate form, #1300 baseline form,
  #1295 chain form, #1289 origin
  circle, or #806 angular-arc
  overlay); Mark as radial
  rewrites that face's last DIAMETRAL
  ``DeclaredDimension`` to
  ``DimensionKind.RADIAL`` so the Y14.5
  §1.8.2 circular leader letters ``R``
  (not a redo of #1331 angular arc,
  #1325 hole callout, #1319
  through-line diameter, #1309
  ordinate form, #1300 baseline form,
  #1295 chain form, #1289 origin
  circle, #1252 diametral size,
  #1128 FCF diametral, or #799
  circular-leader overlay); Mark as diametral form
  rewrites that face's last RADIAL
  ``DeclaredDimension`` to
  ``DimensionKind.DIAMETRAL`` so the Y14.5
  §1.8.2 circular leader letters the
  diameter prefix (not a redo of #1339
  radial, #1331 angular arc, #1325 hole
  callout, #1319 through-line diameter,
  #1309 ordinate form, #1300 baseline
  form, #1295 chain form, #1289 origin
  circle, #1252 diametral size,
  #1128 FCF diametral, or #799
  circular-leader overlay); Mark as linear form
  rewrites that face's last ORIGIN
  ``DeclaredDimension`` to
  ``DimensionKind.LINEAR`` so the Y14.5
  offset span paints (not a redo of
  #1348 diametral form, #1339 radial,
  #1331 angular arc, #1325 hole
  callout, #1319 through-line diameter,
  #1309 ordinate form, #1300 baseline
  form, #1295 chain form, #1289 origin
  circle, #1252 diametral size,
  #1128 FCF diametral, #846 origin
  overlay, or #776 offset-span
  overlay); Mark as offset span
  rewrites that face's last CHAIN
  ``DeclaredDimension`` to
  ``DimensionKind.LINEAR`` so the Y14.5
  offset span paints from a chain (not
  a redo of #1353 linear form, #1348
  diametral form, #1339 radial,
  #1331 angular arc, #1325 hole
  callout, #1319 through-line diameter,
  #1309 ordinate form, #1300 baseline
  form, #1295 chain form, #1289 origin
  circle, #1252 diametral size,
  #1128 FCF diametral, #834 chain
  overlay, or #776 offset-span
  overlay); Mark as dimension line
  rewrites that face's last BASELINE
  ``DeclaredDimension`` to
  ``DimensionKind.LINEAR`` so the Y14.5
  dimension line paints from a baseline
  (not a redo of #1364 offset span,
  #1353 linear form, #1348 diametral
  form, #1339 radial, #1331 angular
  arc, #1325 hole callout, #1319
  through-line diameter, #1309
  ordinate form, #1300 baseline form,
  #1295 chain form, #1289 origin
  circle, #1252 diametral size,
  #1128 FCF diametral, #830 baseline
  overlay, or #776 offset-span
  overlay); Mark as arrowed span
  rewrites that face's last ORDINATE
  ``DeclaredDimension`` to
  ``DimensionKind.LINEAR`` so the Y14.5
  arrowed span paints from an ordinate
  (not a redo of #1372 dimension line,
  #1364 offset span, #1353 linear
  form, #1348 diametral form, #1339
  radial, #1331 angular arc, #1325
  hole callout, #1319 through-line
  diameter, #1309 ordinate form,
  #1300 baseline form, #1295 chain
  form, #1289 origin circle, #1252
  diametral size, #1128 FCF diametral,
  #821 ordinate overlay, or #776
  offset-span overlay); Mark as rim leader
  rewrites that face's last DIAMETER
  ``DeclaredDimension`` to
  ``DimensionKind.DIAMETRAL`` so the Y14.5
  rim leader paints from a through-line
  (not a redo of #1379 arrowed span,
  #1372 dimension line, #1364 offset
  span, #1353 linear form, #1348
  diametral form, #1339 radial, #1331
  angular arc, #1325 hole callout,
  #1319 through-line diameter, #1309
  ordinate form, #1300 baseline form,
  #1295 chain form, #1289 origin
  circle, #1252 diametral size,
  #1128 FCF diametral, #815
  through-line overlay, or #799
  circular-leader overlay); Mark as circular leader
  rewrites that face's last HOLE
  ``DeclaredDimension`` to
  ``DimensionKind.DIAMETRAL`` so the Y14.5
  circular leader paints from a hole
  callout (not a redo of #1384 rim
  leader, #1379 arrowed span, #1372
  dimension line, #1364 offset span,
  #1353 linear form, #1348 diametral
  form, #1339 radial, #1331 angular
  arc, #1325 hole callout, #1319
  through-line diameter, #1309
  ordinate form, #1300 baseline form,
  #1295 chain form, #1289 origin
  circle, #1252 diametral size,
  #1128 FCF diametral, #808
  hole-callout overlay, or #799
  circular-leader overlay); Mark as linear span
  rewrites that face's last ANGULAR
  ``DeclaredDimension`` to
  ``DimensionKind.LINEAR`` so the Y14.5
  linear span paints from an angular
  arc (not a redo of #1392 circular
  leader, #1384 rim leader, #1379
  arrowed span, #1372 dimension line,
  #1364 offset span, #1353 linear
  form, #1348 diametral form, #1339
  radial, #1331 angular arc, #1325
  hole callout, #1319 through-line
  diameter, #1309 ordinate form,
  #1300 baseline form, #1295 chain
  form, #1289 origin circle, #1252
  diametral size, #1128 FCF diametral,
  #806 angular-arc overlay, or #776
  offset-span overlay); Mark as origin arrowhead
  rewrites that face's last CHAIN
  ``DeclaredDimension`` to
  ``DimensionKind.ORIGIN`` so the Y14.5
  origin arrowhead paints from a chain
  (not a redo of #1402 linear span,
  #1392 circular leader, #1384 rim
  leader, #1379 arrowed span, #1372
  dimension line, #1364 offset span,
  #1353 linear form, #1348 diametral
  form, #1339 radial, #1331 angular
  arc, #1325 hole callout, #1319
  through-line diameter, #1309
  ordinate form, #1300 baseline form,
  #1295 chain form, #1289 origin
  circle, #1252 diametral size,
  #1128 FCF diametral, #846 origin
  overlay, or #834 chain overlay);
  Mark as adjacent-feature line
  rewrites that face's last BASELINE
  ``DeclaredDimension`` to
  ``DimensionKind.CHAIN`` so the Y14.5
  adjacent-feature line paints from a
  baseline (not a redo of #1407 origin
  arrowhead, #1402 linear span, #1392
  circular leader, #1384 rim leader,
  #1379 arrowed span, #1372 dimension
  line, #1364 offset span, #1353
  linear form, #1348 diametral form,
  #1339 radial, #1331 angular arc,
  #1325 hole callout, #1319
  through-line diameter, #1309
  ordinate form, #1300 baseline form,
  #1295 chain form, #1289 origin
  circle, #1252 diametral size,
  #1128 FCF diametral, #846 origin
  overlay, #834 chain overlay, or
  #830 baseline overlay);
  Mark as shared-origin stack
  rewrites that face's last ORDINATE
  ``DeclaredDimension`` to
  ``DimensionKind.BASELINE`` so the Y14.5
  shared-origin stack paints from an
  ordinate (not a redo of #1414
  adjacent-feature line, #1407 origin
  arrowhead, #1402 linear span, #1392
  circular leader, #1384 rim leader,
  #1379 arrowed span, #1372 dimension
  line, #1364 offset span, #1353
  linear form, #1348 diametral form,
  #1339 radial, #1331 angular arc,
  #1325 hole callout, #1319
  through-line diameter, #1309
  ordinate form, #1300 baseline form,
  #1295 chain form, #1289 origin
  circle, #1252 diametral size,
  #1128 FCF diametral, #846 origin
  overlay, #834 chain overlay, #830
  baseline overlay, or #821
  ordinate overlay);
  Mark as opposite-rim span
  rewrites that face's last HOLE
  ``DeclaredDimension`` to
  ``DimensionKind.DIAMETER`` so the Y14.5
  opposite-rim span paints from a hole
  callout (not a redo of #1423
  shared-origin stack, #1414
  adjacent-feature line, #1407 origin
  arrowhead, #1402 linear span, #1392
  circular leader, #1384 rim leader,
  #1379 arrowed span, #1372 dimension
  line, #1364 offset span, #1353
  linear form, #1348 diametral form,
  #1339 radial, #1331 angular arc,
  #1325 hole callout, #1319
  through-line diameter, #1309
  ordinate form, #1300 baseline form,
  #1295 chain form, #1289 origin
  circle, #1252 diametral size,
  #1128 FCF diametral, #815
  through-line overlay, or #808
  hole-callout overlay);
  Mark as arc length writes
  ``arc_length=True`` onto that face's last
  dimension; Mark as spherical writes
  ``spherical=True`` onto that face's last
  diameter or radius; Mark as CR writes
  ``controlled_radius=True`` onto that face's
  last radius; Mark as square writes
  ``square=True`` onto that face's last
  linear size; Mark as deep writes
  ``depth=True`` onto that face's last
  linear size; Mark as counterbore writes
  ``counterbore=True`` onto that face's last
  diameter; Mark as countersink writes
  ``countersink=True`` onto that face's last
  diameter; Mark as spotface writes
  ``spotface=True`` onto that face's last
  diameter; Mark as taper writes
  ``taper=True`` onto that face's last
  diameter; Mark as slope writes
  ``slope=True`` onto that face's last
  linear size; Mark as chamfer writes
  ``chamfer=True`` onto that face's last
  linear size; Mark as thru writes
  ``thru=True`` onto that face's last
  diameter; Mark as TYP writes
  ``typical=True`` onto that face's last
  size or angle; Mark as EQ SP writes
  ``equally_spaced=True`` onto that face's last
  size or angle; Mark as CF writes
  ``continuous_feature=True`` onto that face's last
  size or angle; Mark as between writes
  ``between=True`` onto that face's last
  size or angle; Mark as all around writes
  ``all_around=True`` onto that face's last
  size or angle; Mark as all over writes
  ``all_over=True`` onto that face's last
  size or angle; Mark as leader-elbow writes
  ``all_around=True`` onto that face's last
  size or angle so the overlay paints the
  #998 circle; Mark as double-circle writes
  ``all_over=True`` onto that face's last
  size or angle so the overlay paints the
  #1001 pair; Mark as CF hexagon writes
  ``continuous_feature=True`` onto that
  face's last size or angle so the overlay
  paints the #1009 hexagon; Mark as
  between A/B writes ``between_from`` /
  ``between_to`` onto that face's last
  size or angle so the overlay paints
  the #1017 ``↔ A/B`` pair; Mark as
  datum target writes
  ``part.named_face(...).datum_target``
  so the overlay paints the #1023
  divided circle; Mark as composite
  FCF writes ``composite=`` so the
  overlay paints the #1029 stacked
  frame; Mark as movable
  datum target writes
  ``datum_target(..., movable=True)``
  so the overlay paints the #1034
  leader triangle; Mark as envelope
  writes ``envelope=True`` onto that
  face's last feature-of-size
  dimension so the overlay paints
  the #1038 ``Ⓔ``; Mark as free
  state writes ``free_state=True``
  onto that face's last size or
  angle so the overlay paints the
  #1046 ``Ⓕ``; Mark as projected
  writes ``projected=True`` onto
  that face's last size or angle
  so the overlay paints the
  #1052 ``Ⓟ``; Mark as independency
  writes ``independency=True`` onto
  that face's last feature-of-size
  so the overlay paints the
  #1057 ``Ⓘ``; Mark as tangent plane
  writes ``tangent_plane=True`` onto
  that face's last size or angle
  so the overlay paints the
  #1062 ``Ⓣ``; Mark as unequally
  disposed writes
  ``unequally_disposed=True`` onto
  that face's last size or angle
  so the overlay paints the Wave
  170 ``Ⓤ``; Mark as translation
  writes ``translation=True`` onto
  that face's last size or angle
  so the overlay can paint the
  Y14.5 translation-modifier
  triangle (▶); Mark as FCF
  translation writes
  ``translation=True`` onto that
  face's last tolerance so
  FCF/tolerance translation can
  be authored (the FCF-cell
  triangle stays on Drawings
  Wave 172); Mark as FCF
  unequally disposed writes
  ``unequally_disposed=True``
  onto that face's last
  tolerance so FCF/tolerance
  unequally disposed can be
  authored (D7 FCF-cell Ⓤ
  already ships #1156; not a
  redo of #1074 dimension bool,
  #1154 offset, or #1085
  translation);   Mark as FCF
  unequally disposed offset
  writes
  ``unequally_disposed_offset=``
  onto that face's last
  tolerance so FCF/tolerance
  unequally disposed offset can
  be authored (D7 FCF-cell
  amount already ships #1161;
  not a redo of #1154 dimension
  offset, #1160 FCF bool, or
  #1161 FCF-cell amount);
  Mark as FCF
  tangent plane writes
  ``tangent_plane=True``
  onto that face's last
  tolerance so FCF/tolerance
  tangent plane can be
  authored (Drawings D7 FCF
  tangent-plane furniture is
  the sibling seat; not a
  redo of #1069 Mark as
  tangent plane or #1166 FCF
  unequally disposed offset);
  Mark as FCF
  derived writes
  ``derived=True``
  onto that face's last
  tolerance so FCF/tolerance
  derived can be
  authored (Drawings D7 FCF
  derived furniture is
  the sibling seat; not a
  redo of #1104 Mark as
  derived or #1173 FCF
  tangent plane);
  Mark as FCF
  unit-basis writes
  ``unit_basis=True``
  onto that face's last
  tolerance so FCF/tolerance
  unit-basis can be
  authored (Drawings D7 FCF
  unit-basis furniture is
  the sibling seat; not a
  redo of #1110 Mark as
  unit-basis or #1179 FCF
  derived);
  Mark as FCF
  average writes
  ``average=True``
  onto that face's last
  tolerance so FCF/tolerance
  average can be
  authored (Drawings D7 FCF
  average furniture is
  the sibling seat; not a
  redo of #1116 Mark as
  average or #1184 FCF
  unit-basis);
  Mark as FCF
  reference writes
  ``reference=True``
  onto that face's last
  tolerance so FCF/tolerance
  reference can be
  authored (Drawings D7 FCF
  reference furniture is
  the sibling seat; not a
  redo of #1091 Mark as
  reference or #1192 FCF
  average);
  Mark as FCF
  basic writes
  ``basic=True``
  onto that face's last
  tolerance so FCF/tolerance
  basic can be
  authored (Drawings D7 FCF
  basic furniture is
  the sibling seat; not a
  redo of #1097 Mark as
  basic or #1198 FCF
  reference);
  Mark as reference
  writes ``reference=True`` onto
  that face's last dimension so
  Y14.5 §1.7.6 informational
  parentheses can be authored
  (D7 sheet parentheses stay)
  on Drawings Wave 173);
  Mark as basic writes
  ``basic=True`` onto that
  face's last size or location
  dimension so Y14.5 §1.3.23
  theoretically exact can be
  authored (the Drawings TED
  box glyph stays on Drawings
  Wave 174);
  Mark as derived writes
  ``derived=True`` onto that
  face's last size or location
  dimension so a Y14.5 derived
  feature can be authored
  (the Drawings derived-feature
  furniture stays on Drawings
  Wave 175);
  Mark as unit-basis writes
  ``unit_basis=True`` onto that
  face's last size or location
  dimension so a Y14.5 unit-basis
  (UB) size or location can be
  authored (the Drawings
  unit-basis furniture stays on
  Drawings Wave 176);
  Mark as average writes
  ``average=True`` onto that
  face's last size or location
  dimension so a Y14.5 average
  (AVG) size or location can be
  authored (the Drawings
  average furniture stays on
  Drawings Wave 177);
  Mark as MMC / LMC writes
  ``modifier=Modifier.MMC`` or
  ``modifier=Modifier.LMC`` onto
  that face's last FCF zone so a
  Y14.5 MMC (Ⓜ) or LMC (Ⓛ)
  material condition can be
  authored (the Drawings Ⓜ / Ⓛ
  furniture stays on Drawings);
  Mark as diametral writes
  ``diametral=True`` onto that
  face's last FCF zone so a
  Y14.5 diametral (⌀) zone can
  be authored (the Drawings ⌀
  furniture stays on Drawings);
  Mark as datum MMC / LMC writes
  ``DatumReference.modifier``
  MMC / LMC onto that face's
  last FCF datum, independent
  of the zone MMC / LMC mark
  (the Drawings Ⓜ / Ⓛ
  furniture stays on Drawings);
  Mark as arrows outside writes
  ``arrows_outside=True`` onto
  that face's last
  ``DeclaredDimension`` so a
  Y14.5 §1.7.6 arrows-outside
  form can be authored (the
  Drawings narrow-span
  furniture stays on Drawings);
  Mark as limit writes
  ``limit=True`` onto that
  face's last
  ``DeclaredDimension`` so a
  Y14.5 §1.7.5 high-low form
  can be authored (D7 overlay
  #858 already paints the
  dash; not MAX/MIN #875;
  not arrows-outside #1142);
  Mark as unequally disposed
  offset writes
  ``unequally_disposed_offset=``
  onto that face's last
  ``DeclaredDimension`` so
  D7 #1082 can letter the
  amount after Ⓤ (not a
  redo of #1074 bool-only;
  not Mark as limit #1148);
  Mark as plus-minus writes
  ``plus_minus=`` onto that
  face's last
  ``DeclaredDimension`` so a
  PlusMinus band can be
  authored (#745 / #751);
  Mark as asymmetric
  plus/minus writes
  ``plus=`` / ``minus=`` onto
  that face's last
  ``DeclaredDimension`` so an
  asymmetric PlusMinus band
  can be authored (not a
  redo of #1225 plus-minus);
  Mark as diametral size writes
  ``diametral=True`` onto that
  face's last
  ``DeclaredDimension`` so a
  Y14.5 diametral (⌀) size
  form can be authored (not a
  redo of #1128 FCF diametral
  or #1239 asymmetric
  plus/minus);
  Mark as MMC / LMC size writes
  ``mmc=True`` or ``lmc=True``
  onto that face's last
  ``DeclaredDimension`` so a
  Y14.5 MMC (Ⓜ) or LMC (Ⓛ)
  size note can be authored
  (not a redo of #1122 FCF
  MMC / LMC, #1252 diametral
  size, #1239 asymmetric
  plus/minus, or #1225
  plus-minus);
  Mark as ST hexagon writes
  ``statistical=True`` onto that
  face's last
  ``DeclaredDimension`` so the
  Y14.5 §2.17 hexagonal
  enclosure around ST paints
  (not a redo of #887 Mark as
  ST, #1013 CF hexagon,
  #1274 MMC / LMC size,
  #1252 diametral size,
  #1122 FCF MMC / LMC, or
  #1128 FCF diametral);
  Mark as origin circle
  rewrites that face's last
  ``LINEAR`` ``DeclaredDimension``
  to ``DimensionKind.ORIGIN`` so
  the Y14.5 §1.8.12 origin
  circle paints (not a redo of
  #1285 ST hexagon, #1274
  MMC / LMC size, #887 Mark
  as ST, or #1013 CF hexagon);
  Mark as chain form
  rewrites that face's last
  ``LINEAR`` ``DeclaredDimension``
  to ``DimensionKind.CHAIN`` so
  the Y14.5 §1.8.14 chain form
  paints (not a redo of #1289
  origin circle, #1285 ST
  hexagon, #846 origin overlay,
  or #834 chain overlay);
  Mark as baseline form
  rewrites that face's last
  ``LINEAR`` ``DeclaredDimension``
  to ``DimensionKind.BASELINE`` so
  the Y14.5 §1.8.15 baseline form
  paints (not a redo of #1295
  chain form, #1289 origin
  circle, #834 chain overlay,
  or #830 baseline overlay);
  Mark as ordinate form
  rewrites that face's last
  ``LINEAR`` ``DeclaredDimension``
  to ``DimensionKind.ORDINATE`` so
  the Y14.5 §1.8.16 ordinate form
  paints (not a redo of #1300
  baseline form, #1295 chain
  form, #1289 origin circle,
  or #821 ordinate overlay);
  Mark as through-line diameter
  rewrites that face's last
  ``DIAMETRAL`` ``DeclaredDimension``
  to ``DimensionKind.DIAMETER`` so
  the Y14.5 §1.8.2 through-line
  paints (not a redo of #1309
  ordinate form, #1300 baseline
  form, #1295 chain form, #1289
  origin circle, #1252 diametral
  size, #1128 FCF diametral, or
  #815 through-line overlay);
  Mark as hole callout
  rewrites that face's last
  ``DIAMETRAL`` ``DeclaredDimension``
  to ``DimensionKind.HOLE`` so
  the Y14.5 hole-callout stack
  paints (not a redo of #1319
  through-line diameter, #1309
  ordinate form, #1300 baseline
  form, #1295 chain form, #1289
  origin circle, #1252 diametral
  size, #1128 FCF diametral,
  Place hole, Mark as thru /
  counterbore / countersink /
  spotface, or #808 hole-callout
  overlay);
  Mark as angular arc
  rewrites that face's last
  ``LINEAR`` ``DeclaredDimension``
  to ``DimensionKind.ANGULAR`` so
  the Y14.5 §1.8.1 angular arc
  paints (not a redo of #1325
  hole callout, #1319
  through-line diameter, #1309
  ordinate form, #1300 baseline
  form, #1295 chain form, #1289
  origin circle, or #806
  angular-arc overlay);
  Mark as radial
  rewrites that face's last
  ``DIAMETRAL`` ``DeclaredDimension``
  to ``DimensionKind.RADIAL`` so
  the Y14.5 §1.8.2 circular leader
  letters ``R`` (not a redo of
  #1331 angular arc, #1325 hole
  callout, #1319 through-line
  diameter, #1309 ordinate form,
  #1300 baseline form, #1295
  chain form, #1289 origin
  circle, #1252 diametral size,
  #1128 FCF diametral, or #799
  circular-leader overlay);
  Mark as diametral form
  rewrites that face's last
  ``RADIAL`` ``DeclaredDimension``
  to ``DimensionKind.DIAMETRAL`` so
  the Y14.5 §1.8.2 circular leader
  letters the diameter prefix (not
  a redo of #1339 radial, #1331
  angular arc, #1325 hole callout,
  #1319 through-line diameter,
  #1309 ordinate form, #1300
  baseline form, #1295 chain form,
  #1289 origin circle, #1252
  diametral size, #1128 FCF
  diametral, or #799
  circular-leader overlay);
  Mark as linear form
  rewrites that face's last
  ``ORIGIN`` ``DeclaredDimension``
  to ``DimensionKind.LINEAR`` so
  the Y14.5 offset span paints
  (not a redo of #1348 diametral
  form, #1339 radial, #1331
  angular arc, #1325 hole callout,
  #1319 through-line diameter,
  #1309 ordinate form, #1300
  baseline form, #1295 chain form,
  #1289 origin circle, #1252
  diametral size, #1128 FCF
  diametral, #846 origin overlay,
  or #776 offset-span overlay);
  Mark as offset span
  rewrites that face's last
  ``CHAIN`` ``DeclaredDimension``
  to ``DimensionKind.LINEAR`` so
  the Y14.5 offset span paints
  from a chain (not a redo of
  #1353 linear form, #1348
  diametral form, #1339 radial,
  #1331 angular arc, #1325 hole
  callout, #1319 through-line
  diameter, #1309 ordinate form,
  #1300 baseline form, #1295
  chain form, #1289 origin
  circle, #1252 diametral size,
  #1128 FCF diametral, #834
  chain overlay, or #776
  offset-span overlay);
  Place hole still
  needs a plane.
* :data:`FACE_IN_ASSEMBLY` — a named face on an instance. Everything the
  part run offers, plus what only makes sense with something to mate to
  and something to open.
* :data:`EDGE_IN_PART` / :data:`EDGE_IN_ASSEMBLY` — a named edge the
  solid could place under the cursor (``<face>.edge_<N>``). Offered
  only when :func:`kenforma.gpu.edge_pick.pick_edge_at` names one;
  a face-interior click, no-OCC, or a shared corner stay a face
  (or instance) target. Copy and Insert take the edge identifier;
  Fillet / Chamfer write ``part.fillet`` / ``part.chamfer`` on that
  named-edge handle (part run only, same drop as Place hole).
  Face-only rows (section, sketch, hole, rename, name, whole-face
  fillet / chamfer, draft, shell, datum, tolerance, dimension,
  paint, present, not-to-scale, single-limit, nX, ST,
  arc length, spherical, CR, square, deep,
  counterbore, countersink, spotface, taper, slope, chamfer, thru, TYP, EQ SP, CF, between, all around, all over, leader-elbow, double-circle, CF hexagon, between A/B, datum target, composite FCF, movable datum target, envelope, free state, projected, independency, tangent plane, unequally disposed, translation, FCF translation, FCF unequally disposed, FCF unequally disposed offset, FCF tangent plane, FCF derived, FCF unit-basis, reference, basic, derived, unit-basis, average, MMC / LMC, diametral, datum MMC / LMC, arrows outside, limit, unequally disposed offset, plus-minus, asymmetric plus/minus, diametral size, MMC / LMC size, ST hexagon, origin circle, chain form, baseline form, ordinate form, through-line diameter, hole callout, angular arc, radial, diametral form, linear form, offset span, dimension line, arrowed span, rim leader, circular leader, linear span, origin arrowhead, adjacent-feature line, shared-origin stack, opposite-rim span) are not offered.
* :data:`INSTANCE` — an instance the click hit, but no named face claimed
  the point. A real target: the part is a thing you can open, hide or
  make transparent without caring which face was under the cursor.
* :data:`EMPTY` — the click named nothing. Not an error and not a dead
  menu: the view-wide entries live here, which is where a user looks for
  them.

Why entries are dropped here and disabled in the ring
-----------------------------------------------------
``_viewport_ring_entries`` keeps an entry that cannot be used and greys
it out, and says why: *a ring teaches directions, and directions that
move with the situation teach nothing.* A menu is the opposite. It is
read top to bottom, it has no geometry to learn, and a row that can
never do anything is a row the eye has to skip every time. **So this
drops what does not apply and the ring does not**, and the two are right
for their own shapes rather than inconsistent with each other.

The one exception is an entry that is live in the *same* run — mate mode
needs an assembly, and an assembly is one F5 away — which keeps its row
with a reason, exactly as the ring does.

What is not here yet, and why
-----------------------------
The design note's table also lists **Zoom to**, **Hide** and
**Front / Top / Right**. **Hide** (and Isolate / Exit Isolate) now
live on an instance: they write the kernel ``hidden`` flag and a
session-only isolate snapshot, the same list the assembly tree uses.
**Zoom to** and the view presets are still GPU-seat work —
``OrbitCamera`` has no public way in from outside ``ui/gl/`` — and
they stay out rather than stubbed.

Two of that table have since arrived, from opposite directions.
**Properties** needed nothing from anyone, because a run already knows
the answer — see ``kenforma.ui.properties``. **Fit** needed the GPU
seat, who built ``fit_scene()`` for it (#397); the row is offered only
when the widget actually *has* that method, because a menu must not
carry a row that would raise on a viewport built before it, and this
seat cannot know which one it is talking to.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Optional

# ── the targets ───────────────────────────────────────────────────────

#: A named face in a part run — one body, no instance table.
FACE_IN_PART = 'face_in_part'
#: A named face on an instance of an assembly.
FACE_IN_ASSEMBLY = 'face_in_assembly'
#: A named edge in a part run — ``<face>.edge_<N>`` from the solid.
EDGE_IN_PART = 'edge_in_part'
#: A named edge on an instance of an assembly.
EDGE_IN_ASSEMBLY = 'edge_in_assembly'
#: An instance was hit, but no named face claimed the point.
INSTANCE = 'instance'
#: The click named nothing.
EMPTY = 'empty'
#: A sketch line, arc, circle, or point under the cursor.
SKETCH_ENTITY = 'sketch_entity'
SKETCH_DIMENSION = 'sketch_dimension'
#: An idle / unconsumed sketch stroke under the cursor (#3390).
IDLE_SKETCH = 'idle_sketch'

# ── the keys a caller dispatches on ───────────────────────────────────
#
# Never the label — the same rule the ring, the assembly menu and the
# mate palette already follow. The four that existed keep their spelling
# so one dispatcher serves the ring and the menu both.

KEY_COPY_ID = 'copy_id'
KEY_INSERT_ID = 'insert_id'
KEY_RENAME_FACE = 'rename_face'
KEY_SECTION_FACE = 'section_face'
KEY_MATE_MODE = 'mate_mode'
KEY_NAMED_FACES = 'named_faces'
KEY_MOVE_TRIAD = 'move_triad'
KEY_DRAG_FEATURE = 'drag_feature'
KEY_DRAG_SKETCH_DIMENSION = 'drag_sketch_dimension'
KEY_DRAG_MATE = 'drag_mate'
KEY_OPEN = 'open'
KEY_HIDE = 'hide'
KEY_ISOLATE = 'isolate'
KEY_EXIT_ISOLATE = 'exit_isolate'
KEY_TOGGLE_TRANSPARENCY = 'toggle_transparency'
KEY_FLEXIBLE = 'flexible'
KEY_PROPERTIES = 'properties'
KEY_FIT = 'fit'
KEY_HOME = 'home'
KEY_SKETCH_ON_FACE = 'sketch_on_face'
KEY_SKETCH_ON_PLANE = 'sketch_on_plane'
KEY_PLACE_HOLE = 'place_hole'
KEY_FILLET = 'fillet_edge'
KEY_CHAMFER = 'chamfer_edge'
KEY_DRAFT = 'draft_face'
KEY_SHELL = 'shell_face'
KEY_THICKEN = 'thicken_face'
KEY_OFFSET_FACE = 'offset_face'
KEY_DELETE_FACE = 'delete_face'
KEY_DATUM = 'mark_datum'
KEY_TOLERANCE = 'declare_tolerance'
KEY_DIMENSION = 'declare_dimension'
KEY_COLOR = 'paint_face'
KEY_PRESENT = 'place_pmi'
KEY_NAME_FACE = 'name_face'
KEY_NTS = 'mark_not_to_scale'
KEY_SL = 'mark_single_limit'
KEY_NX = 'mark_nx'
KEY_ST = 'mark_statistical'
KEY_AL = 'mark_arc_length'
KEY_SPH = 'mark_spherical'
KEY_CR = 'mark_controlled_radius'
KEY_SQ = 'mark_square'
KEY_DP = 'mark_deep'
KEY_CB = 'mark_counterbore'
KEY_CS = 'mark_countersink'
KEY_SF = 'mark_spotface'
KEY_TP = 'mark_taper'
KEY_SLO = 'mark_slope'
KEY_CHF = 'mark_chamfer'
KEY_THR = 'mark_thru'
KEY_TYP = 'mark_typical'
KEY_EQSP = 'mark_equally_spaced'
KEY_CF = 'mark_continuous_feature'
KEY_BTW = 'mark_between'
KEY_AA = 'mark_all_around'
KEY_AO = 'mark_all_over'
KEY_LE = 'mark_leader_elbow'
KEY_DC = 'mark_double_circle'
KEY_CFH = 'mark_continuous_feature_hexagon'
KEY_BTWE = 'mark_between_extremities'
KEY_DTT = 'mark_datum_target'
KEY_CFC = 'mark_composite_fcf'
KEY_MDT = 'mark_movable_datum_target'
KEY_ENV = 'mark_envelope'
KEY_FS = 'mark_free_state'
KEY_PRJ = 'mark_projected'
KEY_IND = 'mark_independency'
KEY_TPL = 'mark_tangent_plane'
KEY_UDP = 'mark_unequally_disposed'
KEY_TRL = 'mark_translation'
KEY_FTL = 'mark_fcf_translation'
KEY_FUD = 'mark_fcf_unequally_disposed'
KEY_FUDO = 'mark_fcf_unequally_disposed_offset'
KEY_FTP = 'mark_fcf_tangent_plane'
KEY_FDV = 'mark_fcf_derived'
KEY_FUB = 'mark_fcf_unit_basis'
KEY_FAV = 'mark_fcf_average'
KEY_FRF = 'mark_fcf_reference'
KEY_FBA = 'mark_fcf_basic'
KEY_REF = 'mark_reference'
KEY_BAS = 'mark_basic'
KEY_DRV = 'mark_derived'
KEY_UB = 'mark_unit_basis'
KEY_AVG = 'mark_average'
KEY_MMC = 'mark_mmc'
KEY_DIA = 'mark_diametral'
KEY_DMMC = 'mark_datum_mmc'
KEY_ARO = 'mark_arrows_outside'
KEY_LIM = 'mark_limit'
KEY_UDO = 'mark_unequally_disposed_offset'
KEY_PM = 'mark_plus_minus'
KEY_APM = 'mark_asymmetric_plus_minus'
KEY_DSZ = 'mark_diametral_size'
KEY_MSZ = 'mark_mmc_lmc_size'
KEY_STH = 'mark_statistical_hexagon'
KEY_ORI = 'mark_origin_circle'
KEY_CHN = 'mark_chain_form'
KEY_BSL = 'mark_baseline_form'
KEY_ODN = 'mark_ordinate_form'
KEY_TLD = 'mark_through_line_diameter'
KEY_HCS = 'mark_hole_callout'
KEY_AAR = 'mark_angular_arc'
KEY_RAD = 'mark_radial'
KEY_DLF = 'mark_diametral_form'
KEY_LNF = 'mark_linear_form'
KEY_OFS = 'mark_offset_span'
KEY_DLN = 'mark_dimension_line'
KEY_ARS = 'mark_arrowed_span'
KEY_RML = 'mark_rim_leader'
KEY_CRL = 'mark_circular_leader'
KEY_LSP = 'mark_linear_span'
KEY_OAH = 'mark_origin_arrowhead'
KEY_AFL = 'mark_adjacent_feature_line'
KEY_SOS = 'mark_shared_origin_stack'
KEY_ORS = 'mark_opposite_rim_span'
KEY_WRAP = 'wrap_face'

#: Sketch canvas, empty space, while a sketch is sitting. The order is
#: the menu order. A tool with no starter stays in the list, disabled.
KEY_SKETCH_END_CHAIN = 'sketch_end_chain'
KEY_SKETCH_LINE = 'sketch_line'
KEY_SKETCH_RECTANGLE = 'sketch_rectangle'
KEY_SKETCH_CIRCLE = 'sketch_circle'
KEY_SKETCH_ARC = 'sketch_arc'
KEY_SKETCH_CENTERLINE = 'sketch_centerline'
KEY_SKETCH_POINT = 'sketch_point'
KEY_SKETCH_SMART_DIMENSION = 'sketch_smart_dimension'
KEY_SKETCH_SELECT = 'sketch_select'
KEY_SKETCH_CLEAR_SELECTIONS = 'sketch_clear_selections'
KEY_SKETCH_CANCEL_SMART_DIMENSION = 'sketch_cancel_smart_dimension'
KEY_SKETCH_TRIM = 'sketch_trim'
KEY_SKETCH_IMPORT_DXF = 'sketch_import_dxf'
KEY_SKETCH_EXIT = 'sketch_exit'
#: Show / Hide an idle or unconsumed sketch from the viewport.
KEY_SKETCH_VISIBILITY = 'sketch_visibility'
#: Right-click on one sketch entity.
KEY_SKETCH_RELATION = 'sketch_relation'
#: Prefix for one Add-relation row. The kind is the suffix
#: (``sketch_relation_horizontal``). The group title is not a key.
KEY_SKETCH_RELATION_PREFIX = 'sketch_relation_'
KEY_SKETCH_TOGGLE_CONSTRUCTION = 'sketch_toggle_construction'
KEY_SKETCH_MIRROR = 'sketch_mirror'
KEY_SKETCH_OFFSET = 'sketch_offset'
KEY_SKETCH_MOVE = 'sketch_move'
KEY_SKETCH_COPY = 'sketch_copy'
KEY_SKETCH_ROTATE = 'sketch_rotate'
KEY_SKETCH_SCALE = 'sketch_scale'
KEY_SKETCH_STRETCH = 'sketch_stretch'
KEY_SKETCH_REPLACE = 'sketch_replace'
KEY_SKETCH_FILLET = 'sketch_fillet'
KEY_SKETCH_CHAMFER = 'sketch_chamfer'
KEY_SKETCH_DELETE = 'sketch_delete'
KEY_SKETCH_EDIT_VALUE = 'sketch_edit_value'
#: Driving/Reference waits on the S2c dimension UI. The slice id stays
#: in this comment and in the test id, not in the tooltip.
KEY_SKETCH_DRIVING = 'sketch_driving'

TIP_SKETCH_CENTERLINE = (
    'Centerline: draw a construction line (features ignore it)')
TIP_SKETCH_POINT = 'Point: place a sketch point'
#: S3 relation UI is not in this build. Once that command exists, and
#: fewer than two entities are selected, the reason is
#: ``Add relation: select two entities``. The slice id stays out of both.
TIP_SKETCH_RELATION = "Add relation isn't in this build yet"
#: Construction has no writer yet. The row stays listed.
TIP_SKETCH_CONSTRUCTION = (
    'Toggle construction geometry. Construction draws dashed, '
    'stays in constraints, and is ignored when extruding.')
TIP_SKETCH_ORIGIN_DELETE = 'The sketch origin cannot be deleted.'
TIP_SKETCH_ORIGIN_FILLET = 'The sketch origin cannot be filleted.'
TIP_SKETCH_ORIGIN_CHAMFER = 'The sketch origin cannot be chamfered.'
TIP_SKETCH_TOGGLE_CONSTRUCTION = TIP_SKETCH_CONSTRUCTION
TIP_SKETCH_MIRROR = (
    'Mirror the selected entities about the construction centerline.')
TIP_SKETCH_MIRROR_EMPTY = (
    'Select the entities and one construction centerline to mirror about.')
TIP_SKETCH_OFFSET = (
    'Offset the selected chain. The distance in the file updates '
    'the copies on the next run.')
TIP_SKETCH_OFFSET_EMPTY = (
    'Select a sketch line, arc, or circle chain first.')
from kenforma.ui.sketch_transform_tool import (  # noqa: E402
    TIP_SKETCH_COPY, TIP_SKETCH_MOVE, TIP_SKETCH_MOVE_EMPTY,
    TIP_SKETCH_ROTATE, TIP_SKETCH_SCALE, TIP_SKETCH_STRETCH,
)
TIP_SKETCH_REPLACE = (
    'Replace the first selected entity with the second. '
    'Relations and dimensions move to the replacement.')
TIP_SKETCH_REPLACE_EMPTY = (
    'Select the entity to replace, then the replacement.')
TIP_SKETCH_FILLET = 'Round the selected corner.'
TIP_SKETCH_CHAMFER = 'Cut the selected corner.'
#: Add-relation submenu, A–Z by visible label. UX §3 on #2921.
SKETCH_RELATION_LABELS = (
    ('coincident', 'Coincident'),
    ('collinear', 'Collinear'),
    ('concentric', 'Concentric'),
    ('distance', 'Distance'),
    ('equal', 'Equal'),
    ('fix', 'Fix'),
    ('horizontal', 'Horizontal'),
    ('midpoint', 'Midpoint'),
    ('parallel', 'Parallel'),
    ('perpendicular', 'Perpendicular'),
    ('symmetric', 'Symmetric'),
    ('tangent', 'Tangent'),
    ('vertical', 'Vertical'),
)
#: S2c. The tooltip does not name the slice.
TIP_SKETCH_DRIVING = "Driving and reference aren't in this build yet"
TIP_SKETCH_EDIT_ONE = 'Edit value: select one dimension'


@dataclass(frozen=True)
class Target:
    """What the cursor was over when the button went down.

    ``instance_name`` is None in a part run — one body, no instance
    table — which is an answer rather than a missing value, the same
    distinction the window's ``_highlight_index`` makes.
    """

    kind: str
    instance_name: Optional[str] = None
    identifier: Optional[str] = None

    @property
    def is_face(self) -> bool:
        return self.kind in (FACE_IN_PART, FACE_IN_ASSEMBLY)

    @property
    def is_edge(self) -> bool:
        return self.kind in (EDGE_IN_PART, EDGE_IN_ASSEMBLY)


@dataclass(frozen=True)
class MenuState:
    """What the window knows that the pick does not.

    Kept to plain flags so this module never has to reach into the
    window, and so a test can state a situation in one line.
    """

    in_assembly: bool = False
    mate_active: bool = False
    named_faces_open: bool = False
    #: A part run with a feature tree — the gizmo entries need one.
    has_part: bool = False
    draggable_parameter: str = ''
    draggable_sketch_dimension: bool = False
    #: A distance mate the empty-space *Drag mate* row would rewrite —
    #: the selected one, or the only distance mate in the assembly.
    draggable_mate: str = ''
    gizmo_on: bool = False
    sketch_dimension_on: bool = False
    #: True when the picked face can be cut along — a plane, not a
    #: cylinder. Unknown is True: the section refuses with its own
    #: reason, which is better than an entry that quietly is not there.
    face_is_sectionable: bool = True
    #: Whether the GL widget offers ``fit_scene``. False on a build with
    #: no viewport, and on a widget older than the one that added it —
    #: which is why the window asks with ``hasattr`` rather than
    #: assuming, exactly as ``_highlight_face`` has always asked about
    #: ``set_highlight_face``.
    can_fit: bool = False
    #: Home is the load-time restore. Offered with Fit (same widget
    #: vintage), or when a snapshot already exists so recovery is
    #: reachable even if ``fit_scene`` is missing.
    can_home: bool = False
    #: U1 item 4. True when the picked face is a plane a sketch can sit
    #: on. Unknown is True, same reason as ``face_is_sectionable``.
    face_is_sketchable: bool = True
    #: The View / empty-space mode that eats the next face click.
    sketch_on_plane_on: bool = False
    #: A ``.kendraw`` is open. The 3D tab then shows a short reference
    #: menu (§6.5) instead of the part-modelling face list. Part context
    #: leaves this false, so those rows stay exactly as they are.
    drawing_doc: bool = False
    #: A sketch overlay is sitting on a plane. Empty space and the host
    #: body then list the sketch tools. False leaves the view-wide menu
    #: as it was.
    sketch_active: bool = False
    #: A tool is armed, or an entity is in progress. Empty canvas then
    #: puts End chain above the tool list. False omits that row.
    sketch_chaining: bool = False
    #: Edit value on a dimension. False when the selection holds more
    #: than one dimension.
    sketch_single_dimension: bool = True
    #: The part rollback bar is parked on a feature. Move is then
    #: absent: the pose is not a placement of a rolled-back body.
    rollback_active: bool = False
    #: Sitting-sketch entity under the right-click. The entity menu
    #: hides and disables Add-relation rows from this and the selection.
    sketch_entity: object = None
    sketch_selection: tuple = ()
    #: ``curve``, ``endpoint``, ``midpoint``, ``centre``, or ``point``.
    sketch_hit_kind: str = ''
    #: Smart Dimension is the armed sketch tool.
    smart_dimension_active: bool = False
    #: Smart Dimension has at least one pick.
    smart_dimension_picks: bool = False
    #: Assembly isolate session is live. Instance menus then offer
    #: Exit Isolate instead of Isolate; empty space offers it too.
    isolating: bool = False
    #: The picked instance is hidden. Hide becomes Show.
    instance_hidden: bool = False
    #: The picked instance is a nested insert with ``set_flexible``.
    is_subassembly: bool = False
    #: That insert's child mates currently join the parent solve.
    subassembly_flexible: bool = False
    #: The picked idle sketch is hidden. Hide becomes Show (#3390).
    idle_sketch_hidden: bool = False
    #: True when the picked face is a cylinder a wrap can stamp.
    #: Unknown is False: Wrap is refused on a plane, and greying it
    #: in on a failed guess would add a row the 106-key pin omits.
    face_is_cylindrical: bool = False


@dataclass(frozen=True)
class MenuGroup:
    """One submenu on a part-face right-click.

    The title is never disabled — a grey QMenu cannot be opened, so a
    disabled member's tooltip would never be read. Omit the group when
    every member is hidden. Not a public CAD API; the window's QMenu
    fill is the only consumer besides tests.
    """

    title: str
    entries: tuple
    enabled: bool = True
    separator_before: bool = False


def _menu_leaves(entries):
    """RadialItems in menu order, walking one submenu level."""
    leaves = []
    for entry in entries:
        nested = getattr(entry, 'entries', None)
        if getattr(entry, 'title', None) is not None and nested is not None:
            leaves.extend(nested)
        else:
            leaves.append(entry)
    return leaves


def classify(pick, *, in_assembly: bool) -> Target:
    """What a pick result means, as one of the five targets.

    ``pick`` is anything carrying ``instance_name``/``face`` — the
    ``PickResult`` the GL widget returns, the ``FacePick`` its signal
    carries, or None for a click that hit nothing at all. An
    ``edge`` field, or a ``gpu.edge_pick.EdgePick`` (identifier
    ``<face>.edge_<N>`` plus ``face_identifier``), wins over the
    face: the click was on the curve, not the interior.

    A pick that hit an instance but named no face is :data:`INSTANCE`,
    not empty: the click did land on something, and the entries that do
    not need a face still apply. This is the distinction the old menu
    could not make, because it never asked.
    """
    if pick is None:
        return Target(EMPTY)

    name = getattr(pick, 'instance_name', None)
    index = getattr(pick, 'instance_index', None)
    edge = _edge_identifier(pick)
    if edge:
        return Target(EDGE_IN_ASSEMBLY if in_assembly else EDGE_IN_PART,
                      instance_name=name, identifier=edge)

    face = getattr(pick, 'face', None) or getattr(pick, 'identifier', None)

    if face:
        return Target(FACE_IN_ASSEMBLY if in_assembly else FACE_IN_PART,
                      instance_name=name, identifier=str(face))

    # No face. An instance still counts as a target — but only if one
    # was actually hit. A negative index is the widget's "nothing here",
    # and in a part run there is no instance to name either way.
    hit = name is not None or (isinstance(index, int) and index >= 0)
    if hit and in_assembly:
        return Target(INSTANCE, instance_name=name)
    return Target(EMPTY)


def entries_for(target: Target, state: MenuState) -> list:
    """The menu for ``target``, in the order it should read.

    Returns ``RadialItem``s — the type the ring, the assembly menu and
    the mate palette already converge on, so the window's existing
    ``_choose_from_menu`` shows these without knowing they are new.

    Ordered most-used first, which is the order the design note's
    "toolbar" column encodes: the four or five a user reaches for
    without looking, then the rest.
    """
    from kenforma.ui.radial_menu_model import RadialItem

    if state.drawing_doc:
        return _drawing_doc_entries(target, state)

    if target.kind == SKETCH_ENTITY:
        rows = sketch_entity_entries(
            entity=getattr(state, 'sketch_entity', None),
            selected=getattr(state, 'sketch_selection', ()) or (),
            hit_kind=str(getattr(state, 'sketch_hit_kind', '') or ''),
        )
        if getattr(state, 'smart_dimension_active', False):
            rows = [
                row for row in rows
                if getattr(row, 'key', '') != KEY_SKETCH_SMART_DIMENSION]
            return smart_dimension_tool_rows(
                picks=getattr(state, 'smart_dimension_picks', False),
            ) + rows
        return rows

    if target.kind == SKETCH_DIMENSION:
        return sketch_dimension_entries(
            can_edit=state.sketch_single_dimension)

    # A sitting sketch: the host body is the canvas. Classifying a
    # right-click on that face as FACE_IN_PART hid Line / Rectangle /
    # Circle after Sketch on Face (#3038, after #2919 nested the face
    # list). Sketch entity / dimension already returned above.
    if state.sketch_active:
        return sketch_canvas_entries(
            chaining=state.sketch_chaining,
            smart_dimension=getattr(state, 'smart_dimension_active', False),
            smart_dimension_picks=getattr(state, 'smart_dimension_picks', False),
        )

    if target.kind == IDLE_SKETCH:
        hidden = bool(getattr(state, 'idle_sketch_hidden', False))
        return [RadialItem(
            key=KEY_SKETCH_VISIBILITY,
            label='Hide',
            tooltip='Show this sketch' if hidden else 'Hide this sketch',
            short='Hide',
            checkable=True,
            checked=hidden,
        )]

    if target.kind == EMPTY:
        return _view_wide(state)

    entries: list = []
    if target.is_face:
        entries.extend(_face_entries(target, state))
    if target.is_edge:
        entries.extend(_edge_entries(target, state))
    if target.kind in (FACE_IN_ASSEMBLY, EDGE_IN_ASSEMBLY, INSTANCE):
        entries.extend(_instance_entries(state))
    if (target.kind == FACE_IN_PART
            and state.has_part and not state.in_assembly
            and not state.rollback_active):
        entries.append(RadialItem(
            key=KEY_MOVE_TRIAD, label='Move',
            tooltip='Drag this solid with the triad'))

    # Once, here, rather than in each group. A face on an instance is
    # both, and adding it in both put the row in the menu twice — caught
    # by the duplicate-key test rather than by a reader, which is what
    # that test is for. It describes whichever the click named, and the
    # window's ``_property_rows`` prefers the face for the same reason
    # the rest of the menu does: that is what the cursor was on.
    entries.append(RadialItem(
        key=KEY_PROPERTIES, label='Properties…',
        tooltip='What this is, and what the run knows about it'))
    entries.extend(_view_wide(state, on_a_target=True))
    leaves = [e for e in entries if isinstance(e, RadialItem)]
    if target.kind == FACE_IN_PART:
        return _nest_part_face(leaves)
    return leaves


#: How many buttons the context toolbar carries. The design note says
#: "4–5, most used"; five is the top of that range and the point where a
#: row of buttons is still read as a row rather than counted.
TOOLBAR_MAX = 5

#: The strip's face head before grouping. Rename and Section moved into
#: submenus; they stay on the buttons. Not a second command catalog —
#: leftover enabled leaves fill the remaining slots in menu order.
_TOOLBAR_FACE_HEAD = (
    KEY_COPY_ID, KEY_INSERT_ID, KEY_RENAME_FACE, KEY_SECTION_FACE,
    KEY_SKETCH_ON_FACE,
)

def _nest_part_face(leaves: list) -> list:
    """First-level rows and one-level groups for a part face.

    Sketch on Face, Features, View, Appearance, Notes, Properties.
    One submenu level. Assembly targets do not call this.
    """
    from kenforma.ui.face_menu import nest_part_face
    return nest_part_face(leaves)


def toolbar_entries(target: Target, state: MenuState) -> list:
    """The few commands that go in the row above the menu.

    SolidWorks and NX both put a short strip of buttons above the
    right-click menu — the ones you reach for without reading — and the
    design note's table has a "toolbar" column for exactly that. This is
    that column: the **head of the same list**, not a second list.

    Deriving it rather than declaring it is the whole point. A separate
    table would be a second place to add a command to, and the failure
    mode is silent: a toolbar offering something the menu below it does
    not, or the two drifting on what is enabled.

    Disabled entries are dropped here even though the menu keeps them.
    A greyed *row* still says what exists and why it cannot be used —
    its label and its reason are right there. A greyed *button* is a
    small square with no explanation, and it would push a usable command
    out of a five-slot row to say nothing.
    """
    if getattr(state, 'drawing_doc', False):
        return []
    if getattr(state, 'sketch_active', False):
        return []
    if getattr(target, 'kind', '') in (
            SKETCH_ENTITY, SKETCH_DIMENSION, IDLE_SKETCH):
        return []
    leaves = _menu_leaves(entries_for(target, state))
    enabled = [e for e in leaves if getattr(e, 'enabled', True)]
    if getattr(target, 'kind', '') in (FACE_IN_PART, FACE_IN_ASSEMBLY):
        by_key = {e.key: e for e in enabled}
        preferred = []
        seen = set()
        for key in _TOOLBAR_FACE_HEAD:
            item = by_key.get(key)
            if item is not None:
                preferred.append(item)
                seen.add(key)
        preferred.extend(e for e in enabled if e.key not in seen)
        return preferred[:TOOLBAR_MAX]
    return enabled[:TOOLBAR_MAX]


def _drawing_doc_entries(target: Target, state: MenuState) -> list:
    """Read-only reference menu on the 3D tab of a drawing document.

    At most eight rows. Part modelling, the 81 Mark-as modifiers, and
    the face-toolbar strip are not offered here. Part markup stays in
    Ctrl+K (Lead Q1); Modifiers… waits on the Drawings seat.
    """
    from kenforma.ui.radial_menu_model import RadialItem

    fit = RadialItem(
        key=KEY_FIT, label='Fit to view', enabled=bool(state.can_fit),
        tooltip='' if state.can_fit else 'No 3D view to frame')
    home = RadialItem(
        key=KEY_HOME, label='Home view', enabled=bool(state.can_home),
        tooltip='' if state.can_home else 'No saved view to restore')
    named = RadialItem(
        key=KEY_NAMED_FACES, label='Named faces',
        checked=state.named_faces_open)
    props = RadialItem(
        key=KEY_PROPERTIES, label='Properties…',
        tooltip='What this is, and what the run knows about it')

    if target.is_edge:
        edge = target.identifier or ''
        return [
            RadialItem(key=KEY_COPY_ID, label='Copy edge id',
                       tooltip=f'Put {edge} on the clipboard'),
            RadialItem(key=KEY_INSERT_ID, label='Insert edge id at cursor',
                       tooltip=f'Write {edge} where the editor caret is'),
            props, fit, home,
        ]
    if target.is_face:
        face = target.identifier or ''
        return [
            RadialItem(key=KEY_COPY_ID, label='Copy face id',
                       tooltip=f'Put {face} on the clipboard'),
            RadialItem(key=KEY_INSERT_ID, label='Insert face id at cursor',
                       tooltip=f'Write {face} where the editor caret is'),
            props, fit, home, named,
            RadialItem(key=KEY_OPEN, label='Open part to edit',
                       tooltip='Open the part this drawing references'),
        ]
    if target.kind == EMPTY:
        return [fit, home, named]
    return [props, fit, home, named]


def _edge_identifier(pick) -> Optional[str]:
    """The ``<face>.edge_<N>`` a pick named, or None.

    ``PickResult.edge`` is the production path. ``EdgePick`` from
    ``kenforma.gpu.edge_pick`` splits the same fact as
    ``identifier`` + ``face_identifier`` and has no ``face`` field
    — that shape is accepted so classify and a later caller do not
    disagree about what an edge pick is.
    """
    edge = getattr(pick, 'edge', None)
    if edge:
        return str(edge)
    ident = getattr(pick, 'identifier', None)
    face_id = getattr(pick, 'face_identifier', None)
    if (ident and face_id and not getattr(pick, 'face', None)
            and str(ident).startswith(f'{face_id}.edge_')):
        return str(ident)
    return None


# ── the three groups ──────────────────────────────────────────────────

def _face_entries(target: Target, state: MenuState) -> list:
    """What you can do with the face itself.

    Copy and Insert lead because they are the answer to the question a
    click asks — *what is this called* — and because a click reports and
    never copies (Andrew), so this menu is one of the two ways the
    identifier is actually taken.
    """
    from kenforma.ui.radial_menu_model import RadialItem

    face = target.identifier or ''
    entries = [
        RadialItem(key=KEY_COPY_ID, label='Copy face id',
                   tooltip=f'Put {face} on the clipboard'),
        RadialItem(key=KEY_INSERT_ID, label='Insert face id at cursor',
                   tooltip=f'Write {face} where the editor caret is'),
        RadialItem(key=KEY_RENAME_FACE, label='Rename in Named faces…',
                   tooltip='Edit this face’s alias in the Named faces '
                           'panel'),
        RadialItem(
            key=KEY_SECTION_FACE, label='Section through this face',
            enabled=bool(state.face_is_sectionable),
            tooltip='' if state.face_is_sectionable
                    else 'A cylinder gives an axis rather than a plane'),
    ]
    # Part-run only. A sketch is a fact about a part; an assembly has
    # no @part.sketch to sit one on. Dropped rather than greyed — the
    # same rule as Drag depth — because it cannot become live without
    # a different run.
    if not state.in_assembly and state.has_part:
        entries.append(RadialItem(
            key=KEY_SKETCH_ON_FACE, label='Sketch on this face',
            enabled=bool(state.face_is_sketchable),
            tooltip='' if state.face_is_sketchable
                    else 'A cylinder has an axis, not a plane a sketch '
                         'can sit on'))
        entries.append(RadialItem(
            key=KEY_PLACE_HOLE, label='Hole Wizard…',
            enabled=bool(state.face_is_sketchable),
            tooltip='' if state.face_is_sketchable
                    else 'A cylinder has an axis, not a plane a hole '
                         'can enter through'))
        # Whole-face fillet / chamfer. A face still means every
        # edge of that face — the K1 form the kernel already
        # builds. #802 wrote the named-edge rows; this is the
        # leftover face path. Not greyed on a cylinder: an axis
        # is not a plane a hole can enter, but every edge of a
        # cylindrical face is still a rounding selector.
        entries.append(RadialItem(
            key=KEY_FILLET, label='Fillet this face…',
            tooltip=f'Write part.fillet on {face}'))
        entries.append(RadialItem(
            key=KEY_CHAMFER, label='Chamfer this face…',
            tooltip=f'Write part.chamfer on {face}'))
        # Draft / shell. #814 wrote whole-face rounding; these
        # are the leftover named-face place rows. Edit already
        # names the faces / openings it leaves put. A cylinder
        # stays live: draft tilts the face the kernel named,
        # and a shell can open through any face, not only a
        # plane a hole can enter.
        entries.append(RadialItem(
            key=KEY_DRAFT, label='Draft this face…',
            tooltip=f'Write part.draft on {face}'))
        entries.append(RadialItem(
            key=KEY_SHELL, label='Shell this face…',
            tooltip=f'Write part.shell opening {face}'))
        entries.append(RadialItem(
            key=KEY_THICKEN, label='Thicken this face…',
            tooltip=f'Write part.thicken on {face}'))
        entries.append(RadialItem(
            key=KEY_OFFSET_FACE, label='Offset this face…',
            tooltip=f'Write part.offset_face on {face}'))
        entries.append(RadialItem(
            key=KEY_DELETE_FACE, label='Delete this face…',
            tooltip=f'Write part.delete_face on {face}'))
        if state.face_is_cylindrical:
            entries.append(RadialItem(
                key=KEY_WRAP, label='Wrap this face…',
                tooltip=f'Write part.wrap on {face}'))
        # Datum. #822 wrote draft / shell place; this is the leftover
        # named-face PMI row. The kernel already records
        # NamedFace.as_datum; examples write it by hand. A cylinder
        # stays live: Y14.5 lets a cylindrical face establish an axis.
        entries.append(RadialItem(
            key=KEY_DATUM, label='Mark as datum…',
            tooltip=f'Write part.named_face({face!r}).as_datum'))
        # Tolerance. #833 wrote as_datum; this is the leftover
        # named-face PMI row. The kernel already records
        # NamedFace.tolerance; examples write it by hand. A
        # cylinder stays live: cylindricity / position apply
        # to an axis, not only a plane.
        entries.append(RadialItem(
            key=KEY_TOLERANCE, label='Declare tolerance…',
            tooltip=f'Write part.named_face({face!r}).tolerance'))
        # Dimension. #839 wrote .tolerance; this is the leftover
        # named-face PMI row. The kernel already records
        # NamedFace.dimension; examples write it by hand. A
        # cylinder stays live: diametral / radial / diameter
        # name one face; LINEAR still needs to=.
        entries.append(RadialItem(
            key=KEY_DIMENSION, label='Declare dimension…',
            tooltip=f'Write part.named_face({face!r}).dimension'))
        # Paint. #845 wrote .dimension; this is the leftover
        # named-face appearance row. The kernel already records
        # NamedFace.set_color; STEP CAF writes COLOUR_RGB.
        # View tints stay QSettings. A cylinder stays live:
        # any named face can carry a colour.
        entries.append(RadialItem(
            key=KEY_COLOR, label='Paint this face…',
            tooltip=f'Write part.named_face({face!r}).set_color'))
        # Present. #851 wrote .set_color; this is the leftover
        # named-face PMI layout row. The kernel already records
        # NamedFace.present_at on the latest dimension or
        # tolerance; examples write it by hand. A cylinder stays
        # live: any named face that already carries PMI can park
        # the callout.
        entries.append(RadialItem(
            key=KEY_PRESENT, label='Place PMI here…',
            tooltip=f'Write part.named_face({face!r}).present_at'))
        # Name. #857 wrote .present_at; this is the leftover
        # named-face alias row. The kernel already records
        # Part.rename_face; examples write it by hand. The
        # Named faces panel still only scratchpads. A cylinder
        # stays live: any named face can carry an alias.
        # Rename face… stays the session-only cell editor.
        entries.append(RadialItem(
            key=KEY_NAME_FACE, label='Name this face in the file…',
            tooltip=f'Write part.rename_face({face!r}, …)'))
        # Not-to-scale. #863 wrote rename_face; this is the leftover
        # named-face PMI flag. The kernel already records
        # NamedFace.dimension(..., not_to_scale=True); drawings
        # underline it (#864). Examples write it by hand. A
        # cylinder stays live: any named face that already
        # carries a dimension can take the underline.
        entries.append(RadialItem(
            key=KEY_NTS, label='Mark as not to scale…',
            tooltip=f'Write not_to_scale=True on {face}'))
        # Single-limit. #870 wrote not_to_scale; this is the leftover
        # named-face PMI flag. The kernel already records
        # NamedFace.dimension(..., maximum=True) / minimum=True;
        # drawings letter MAX / MIN (#869; Y14.5 §5.5). Examples
        # write it by hand. A cylinder stays live: any named
        # face that already carries a dimension can take the
        # suffix. Declare dimension still writes the size
        # without MAX / MIN.
        entries.append(RadialItem(
            key=KEY_SL, label='Mark as MAX / MIN…',
            tooltip=f'Write maximum=True or minimum=True on {face}'))
        # Repetitive nX. #875 wrote maximum / minimum; this is
        # the leftover named-face PMI count. The kernel already
        # records NamedFace.dimension(..., places=N); drawings
        # letter NX (#876; Y14.5 §1.8.13). Examples write it
        # by hand. A cylinder stays live: any named face that
        # already carries a dimension can take the prefix.
        # The count composes with the other furniture.
        # Declare dimension still writes the size without nX.
        entries.append(RadialItem(
            key=KEY_NX, label='Mark as nX…',
            tooltip=f'Write places=N on {face}'))
        # Statistical ST. #880 wrote places; this is the leftover
        # named-face PMI flag. The kernel already records
        # NamedFace.dimension(..., statistical=True);
        # drawings letter ST (#883; Y14.5 §2.17). Examples
        # write it by hand. A cylinder stays live: any named
        # face that already carries a plus-minus dimension
        # can take the suffix. The mark composes with
        # places / limit / not-to-scale. Declare dimension
        # still writes the size without ST.
        entries.append(RadialItem(
            key=KEY_ST, label='Mark as ST…',
            tooltip=f'Write statistical=True on {face}'))
        # Arc length. #887 wrote statistical=True; this is the leftover
        # named-face PMI flag. The kernel already records
        # NamedFace.dimension(..., arc_length=True);
        # drawings paint the circular-segment mark (#888;
        # Y14.5 §1.8.11). Examples write it by hand. A
        # cylinder stays live: any named face that already
        # carries a non-angular dimension can take the
        # mark. The flag composes with the other furniture.
        # Declare dimension still writes the size without
        # the arc-length mark.
        entries.append(RadialItem(
            key=KEY_AL, label='Mark as arc length…',
            tooltip=f'Write arc_length=True on {face}'))
        # Spherical size. #892 wrote arc_length=True; this is
        # the leftover named-face PMI flag. The kernel already
        # records NamedFace.dimension(..., spherical=True);
        # drawings paint S⌀ / SR (#894; Y14.5 §1.8.1 /
        # §1.8.2.5). Examples write it by hand. A cylinder
        # stays live: any named face that already carries a
        # diameter or radius can take the prefix. The flag
        # composes with the other furniture. Declare
        # dimension still writes the size without the
        # spherical-size prefix.
        entries.append(RadialItem(
            key=KEY_SPH, label='Mark as spherical…',
            tooltip=f'Write spherical=True on {face}'))
        # Controlled radius. #898 wrote spherical=True; this is
        # the leftover named-face PMI flag. The kernel already
        # records NamedFace.dimension(..., controlled_radius=True);
        # drawings paint CR (#899; Y14.5 §1.8.2.1). Examples
        # write it by hand. A cylinder stays live: any named
        # face that already carries a radius can take the
        # prefix. The flag composes with the other furniture
        # and is refused together with spherical=True.
        # Declare dimension still writes the size without
        # the CR prefix.
        entries.append(RadialItem(
            key=KEY_CR, label='Mark as CR…',
            tooltip=f'Write controlled_radius=True on {face}'))
        # Square size. #905 wrote controlled_radius=True; this is
        # the leftover named-face PMI flag. The kernel already
        # records NamedFace.dimension(..., square=True);
        # drawings paint □ (#907; Y14.5 §6.3.16). Examples
        # write it by hand. A plate stays live: any named
        # face that already carries a linear size can take
        # the prefix. The flag composes with the other
        # furniture and is refused together with
        # spherical=True and controlled_radius=True.
        # Declare dimension still writes the size without
        # the □ prefix.
        entries.append(RadialItem(
            key=KEY_SQ, label='Mark as square…',
            tooltip=f'Write square=True on {face}'))
        # Depth / deep. #909 wrote square=True; this is the leftover
        # named-face PMI flag. The kernel already records
        # NamedFace.dimension(..., depth=True); drawings paint
        # ↧ (#911; Y14.5 §1.8.7). Examples write it by hand.
        # A plate stays live: any named face that already
        # carries a linear size can take the prefix. The flag
        # composes with the other furniture and is refused
        # together with square=True, spherical=True and
        # controlled_radius=True. Declare dimension still
        # writes the size without the ↧ prefix.
        entries.append(RadialItem(
            key=KEY_DP, label='Mark as deep…',
            tooltip=f'Write depth=True on {face}'))
        # Counterbore. #914 wrote depth=True; this is the leftover
        # named-face PMI flag. The kernel already records
        # NamedFace.dimension(..., counterbore=True); drawings
        # paint ⌴ (#918; Y14.5 §6.3.12). Examples write it by
        # hand. A hole wall stays live: any named face that
        # already carries a diametral size can take the prefix.
        # The flag composes with the other furniture and is
        # refused together with spherical=True, square=True,
        # depth=True and controlled_radius=True. Declare
        # dimension still writes the size without the ⌴
        # prefix.
        entries.append(RadialItem(
            key=KEY_CB, label='Mark as counterbore…',
            tooltip=f'Write counterbore=True on {face}'))
        # Countersink. #921 wrote counterbore=True; this is the leftover
        # named-face PMI flag. The kernel already records
        # NamedFace.dimension(..., countersink=True); drawings
        # paint ⌵ (#920; Y14.5 §6.3.13). Examples write it by
        # hand. A hole wall stays live: any named face that
        # already carries a diametral size can take the prefix.
        # The flag composes with the other furniture and is
        # refused together with spherical=True, square=True,
        # depth=True, controlled_radius=True and
        # counterbore=True. Declare dimension still writes
        # the size without the ⌵ prefix.
        entries.append(RadialItem(
            key=KEY_CS, label='Mark as countersink…',
            tooltip=f'Write countersink=True on {face}'))
        # Spotface. #928 wrote countersink=True; this is the leftover
        # named-face PMI flag. The kernel already records
        # NamedFace.dimension(..., spotface=True); drawings
        # paint SF (#932; Y14.5 hole-callout). Examples write
        # it by hand. A hole wall stays live: any named face
        # that already carries a diametral size can take the
        # prefix. The flag composes with the other furniture
        # and is refused together with spherical=True,
        # square=True, depth=True, controlled_radius=True,
        # counterbore=True and countersink=True. Declare
        # dimension still writes the size without the SF
        # prefix.
        entries.append(RadialItem(
            key=KEY_SF, label='Mark as spotface…',
            tooltip=f'Write spotface=True on {face}'))
        # Taper. #934 wrote spotface=True; this is the leftover
        # named-face PMI flag. The kernel already records
        # NamedFace.dimension(..., taper=True); drawings
        # paint ⌲ (#937; Y14.5 §2.13). Examples write
        # it by hand. A hole wall stays live: any named face
        # that already carries a diametral size can take the
        # prefix. The flag composes with the other furniture
        # and is refused together with spherical=True,
        # square=True, depth=True, controlled_radius=True,
        # counterbore=True, countersink=True and
        # spotface=True. Declare dimension still writes
        # the size without the ⌲ prefix.
        entries.append(RadialItem(
            key=KEY_TP, label='Mark as taper…',
            tooltip=f'Write taper=True on {face}'))
        # Slope. #941 wrote taper=True; this is the leftover
        # named-face PMI flag. The kernel already records
        # NamedFace.dimension(..., slope=True); drawings
        # paint ⌓ (#942; Y14.5 §2.14). Examples write
        # it by hand. A plate stays live: any named face
        # that already carries a linear size can take the
        # prefix. The flag composes with the other furniture
        # and is refused together with spherical=True,
        # square=True, depth=True, controlled_radius=True,
        # counterbore=True, countersink=True,
        # spotface=True and taper=True. Declare
        # dimension still writes the size without the
        # ⌓ prefix.
        entries.append(RadialItem(
            key=KEY_SLO, label='Mark as slope…',
            tooltip=f'Write slope=True on {face}'))
        # Chamfer note. #948 wrote slope=True; this is the leftover
        # named-face PMI flag. The kernel already records
        # NamedFace.dimension(..., chamfer=True); drawings
        # paint × 45° (#950; Y14.5 §4.5.16.1). Examples write
        # it by hand. A plate stays live: any named face
        # that already carries a linear size can take the
        # note. The flag composes with the other furniture
        # and is refused together with spherical=True,
        # square=True, depth=True, controlled_radius=True,
        # counterbore=True, countersink=True,
        # spotface=True, taper=True and slope=True. Declare
        # dimension still writes the size without the
        # × 45° note.
        entries.append(RadialItem(
            key=KEY_CHF, label='Mark as chamfer…',
            tooltip=f'Write chamfer=True on {face}'))
        # Thru note. #952 wrote chamfer=True; this is the leftover
        # named-face PMI flag. The kernel already records
        # NamedFace.dimension(..., thru=True); drawings
        # paint THRU (#955; Y14.5 hole-callout). Examples write
        # it by hand. A plate stays live: any named face
        # that already carries a diametral size can take the
        # note. The flag composes with the other furniture
        # and is refused together with spherical=True,
        # square=True, depth=True, controlled_radius=True,
        # counterbore=True, countersink=True,
        # spotface=True, taper=True, slope=True and
        # chamfer=True. Declare dimension still writes
        # the size without the THRU note. The flag is
        # thru=, not Part.hole(..., through=True).
        entries.append(RadialItem(
            key=KEY_THR, label='Mark as thru…',
            tooltip=f'Write thru=True on {face}'))
        # Typical note. #960 wrote thru=True; this is the leftover
        # named-face PMI flag. The kernel already records
        # NamedFace.dimension(..., typical=True); drawings
        # paint TYP (#961; Y14.5 §1.8.13). Examples write
        # it by hand. A plate stays live: any named face
        # that already carries a size or angle can take the
        # note. The flag composes with the other furniture
        # (places=N, thru=True, chamfer=True, and the rest)
        # and is refused on a location stack or a hole
        # callout. Declare dimension still writes the size
        # without the TYP note. The flag is typical=, not a
        # second places= count.
        entries.append(RadialItem(
            key=KEY_TYP, label='Mark as TYP…',
            tooltip=f'Write typical=True on {face}'))
        # Equally-spaced note. #965 wrote typical=True; this is the leftover
        # named-face PMI flag. The kernel already records
        # NamedFace.dimension(..., equally_spaced=True); drawings
        # paint EQ SP (#968; Y14.5 §1.8.13). Examples write
        # it by hand. A plate stays live: any named face
        # that already carries a size or angle can take the
        # note. The flag composes with the other furniture
        # (places=N, typical=True, thru=True, chamfer=True,
        # and the rest) and is refused on a location stack
        # or a hole callout. Declare dimension still writes
        # the size without the EQ SP note. The flag is
        # equally_spaced=, not a second places= count.
        entries.append(RadialItem(
            key=KEY_EQSP, label='Mark as EQ SP…',
            tooltip=f'Write equally_spaced=True on {face}'))
        # Continuous-feature note. #971 wrote equally_spaced=True;
        # this is the leftover named-face PMI flag. The kernel
        # already records NamedFace.dimension(...,
        # continuous_feature=True); drawings paint CF
        # inside the hexagon (#975 / Wave 159;
        # Y14.5 §2.7.5). Examples write it by hand. A
        # plate stays live: any named face that already
        # carries a size or angle can take the note. The
        # flag composes with the other furniture
        # (places=N, equally_spaced=True, typical=True,
        # thru=True, chamfer=True, and the rest) and is
        # refused on a location stack or a hole callout.
        # Declare dimension still writes the size without
        # the CF note. The flag is continuous_feature=,
        # not a second places= count.
        entries.append(RadialItem(
            key=KEY_CF, label='Mark as CF…',
            tooltip=f'Write continuous_feature=True on {face}'))
        # Between note. #977 wrote continuous_feature=True;
        # this is the leftover named-face PMI flag. The kernel
        # already records NamedFace.dimension(...,
        # between=True); drawings paint ↔
        # (#980; Y14.5 §3.3.19). Examples write it by hand. A
        # plate stays live: any named face that already
        # carries a size or angle can take the note. The
        # flag composes with the other furniture
        # (places=N, equally_spaced=True, typical=True,
        # continuous_feature=True, thru=True, chamfer=True,
        # and the rest) and is refused on a location stack
        # or a hole callout. Declare dimension still writes
        # the size without the ↔ note. Named
        # extremities after ↔ are between_from /
        # between_to on the declaration.
        entries.append(RadialItem(
            key=KEY_BTW, label='Mark as between…',
            tooltip=f'Write between=True on {face}'))
        # All-around note. #983 wrote between=True;
        # this is the leftover named-face PMI flag. The kernel
        # already records NamedFace.dimension(...,
        # all_around=True); drawings paint ↻
        # (#985; Y14.5 §3.3.17). Examples write it by hand. A
        # plate stays live: any named face that already
        # carries a size or angle can take the note. The
        # flag composes with the other furniture
        # (places=N, equally_spaced=True, typical=True,
        # continuous_feature=True, between=True, thru=True,
        # chamfer=True, and the rest) and is refused on a
        # location stack or a hole callout. Declare
        # dimension still writes the size without the ↻
        # note. The flag is all_around=. The 3D
        # overlay paints the circle on the leader
        # elbow; the all-over double circle
        # (Y14.5 §3.3.18) sits beside it when
        # all_over=True.
        entries.append(RadialItem(
            key=KEY_AA, label='Mark as all around…',
            tooltip=f'Write all_around=True on {face}'))
        # All-over note. #989 wrote all_around=True;
        # this is the leftover named-face PMI flag. The kernel
        # already records NamedFace.dimension(...,
        # all_over=True); drawings paint ◎
        # (#991; Y14.5 §3.3.18). Examples write it by hand. A
        # plate stays live: any named face that already
        # carries a size or angle can take the note. The
        # flag composes with the other furniture
        # (places=N, equally_spaced=True, typical=True,
        # continuous_feature=True, between=True,
        # all_around=True, thru=True, chamfer=True, and
        # the rest) and is refused on a location stack
        # or a hole callout. Declare dimension still
        # writes the size without the ◎ note. The
        # flag is all_over=. The 3D overlay
        # paints the double circle on the
        # leader elbow.
        entries.append(RadialItem(
            key=KEY_AO, label='Mark as all over…',
            tooltip=f'Write all_over=True on {face}'))
        # Leader-elbow circle. #996 wrote all_over=True;
        # this is the leftover #998 furniture. The kernel
        # already records NamedFace.dimension(...,
        # all_around=True); drawings paint the open
        # circle on the leader land (#998; Y14.5
        # §3.3.17; ROLE_LEADER_ELBOW). #989 already
        # writes that same flag for the ↻ note. This
        # row authors the circle — the flag is still
        # all_around=, not a new author switch, and
        # not the all-over double circle. A plate
        # stays live: any named face that already
        # carries a size or angle can take the
        # circle. The flag composes with the other
        # furniture (places=N, equally_spaced=True,
        # typical=True, continuous_feature=True,
        # between=True, all_over=True, thru=True,
        # chamfer=True, and the rest) and is refused
        # on a location stack or a hole callout.
        # Declare dimension still writes the size
        # without the circle.
        entries.append(RadialItem(
            key=KEY_LE, label='Mark as leader-elbow…',
            tooltip=f'Write all_around=True on {face} '
                    f'(leader-elbow circle)'))
        # Double circle on the leader elbow. #1003 wrote
        # all_around=True for the #998 single circle;
        # this is the leftover #1001 furniture. The
        # kernel already records NamedFace.dimension(...,
        # all_over=True); drawings paint the concentric
        # pair on the leader land (#1001; Y14.5
        # §3.3.18; ROLE_LEADER_ELBOW_DOUBLE). #996
        # already writes that same flag for the ◎
        # note. This row authors the pair — the flag
        # is still all_over=, not a new author
        # switch, and not the single leader-elbow
        # circle. A plate stays live: any named face
        # that already carries a size or angle can
        # take the pair. The flag composes with the
        # other furniture (places=N,
        # equally_spaced=True, typical=True,
        # continuous_feature=True, between=True,
        # all_around=True, thru=True, chamfer=True,
        # and the rest) and is refused on a location
        # stack or a hole callout. Declare dimension
        # still writes the size without the pair.
        entries.append(RadialItem(
            key=KEY_DC, label='Mark as double-circle…',
            tooltip=f'Write all_over=True on {face} '
                    f'(all-over double circle)'))
        # Hexagonal enclosure around CF. #1007 wrote
        # all_over=True for the #1001 pair; this is
        # the leftover #1009 furniture. The kernel
        # already records NamedFace.dimension(...,
        # continuous_feature=True); drawings paint
        # the elongated hexagon around CF (#1009;
        # Y14.5 §2.7.5; ROLE_CONTINUOUS_FEATURE).
        # #977 already writes that same flag for
        # the CF letters. This row authors the
        # hexagon — the flag is still
        # continuous_feature=, not a new author
        # switch, and not the CF letters alone.
        # A plate stays live: any named face that
        # already carries a size or angle can take
        # the hexagon. The flag composes with the
        # other furniture (places=N,
        # equally_spaced=True, typical=True,
        # between=True, all_around=True,
        # all_over=True, thru=True, chamfer=True,
        # and the rest) and is refused on a
        # location stack or a hole callout.
        # Declare dimension still writes the size
        # without the hexagon.
        entries.append(RadialItem(
            key=KEY_CFH, label='Mark as CF hexagon…',
            tooltip=f'Write continuous_feature=True on {face} '
                    f'(CF hexagon)'))
        # Named extremities after ↔. #1013 wrote
        # continuous_feature=True for the #1009
        # hexagon; this is the leftover #1017
        # furniture. The kernel already records
        # NamedFace.dimension(...,
        # between_from=, between_to=); drawings
        # paint ↔ A/B (#1017; Y14.5 §3.3.19).
        # #983 already writes between=True for
        # the bare ↔ note. This row authors
        # the pair — both letters or neither,
        # A–Z, I/O/Q reserved, letters differ.
        # The pair implies between=True. A
        # plate stays live: any named face that
        # already carries a size or angle can
        # take the pair. The keywords compose
        # with the other furniture (places=N,
        # equally_spaced=True, typical=True,
        # continuous_feature=True,
        # between=True, all_around=True,
        # all_over=True, thru=True,
        # chamfer=True, and the rest) and are
        # refused on a location stack or a
        # hole callout. Declare dimension still
        # writes the size without the pair.
        entries.append(RadialItem(
            key=KEY_BTWE, label='Mark as between A/B…',
            tooltip=f'Write between_from / between_to on {face} '
                    f'(↔ A/B)'))
        # Datum-target divided circle. #1020 wrote
        # between_from / between_to for the #1017
        # ↔ A/B pair; this is the leftover #1023
        # furniture. The kernel already records
        # NamedFace.datum_target(index, area=);
        # drawings paint the divided circle
        # (#1023; Y14.5 §4.24). #833 already
        # writes as_datum for the boxed letter.
        # This row authors the target — a
        # one-based index and an optional
        # circular area diameter. The face
        # must already carry as_datum. A
        # plate stays live: any named face
        # that already carries a datum letter
        # can take a target. The call
        # composes with as_datum, tolerance,
        # dimension, and the rest of the
        # furniture #1023 already sits
        # beside. Mark as datum still
        # writes the letter alone.
        entries.append(RadialItem(
            key=KEY_DTT, label='Mark as datum target…',
            tooltip=f'Write part.named_face({face!r}).datum_target'))
        # Composite / stacked FCF. #1026 wrote
        # datum_target for the #1023 divided
        # circle; this is the leftover #1029
        # furniture. The kernel already records
        # NamedFace.tolerance(..., composite=,
        # composite_datums=); drawings paint
        # the two-row feature-control frame
        # (#1029; Y14.5 composite). #839
        # already writes the upper segment
        # (#765 single-row box). This row
        # authors the lower, tighter zone.
        # The face must already carry a
        # tolerance. A looser lower zone is
        # refused. A plate stays live: any
        # named face that already carries a
        # tolerance can take the stacked
        # frame. The keywords compose with
        # datums=, present_at, as_datum /
        # datum_target on the same face, and
        # a second characteristic on another
        # call. Declare tolerance still
        # writes the upper segment alone.
        entries.append(RadialItem(
            key=KEY_CFC, label='Mark as composite FCF…',
            tooltip=f'Write composite= on {face} '
                    f'(stacked FCF)'))
        # Movable datum-target triangle. #1026
        # wrote datum_target for the #1023
        # divided circle; this is the leftover
        # #1034 furniture. The kernel already
        # records NamedFace.datum_target(...,
        # movable=True); drawings paint the
        # filled triangle on the leader
        # (#1034; Y14.5 §4.24). #1026 already
        # writes the fixed circle. This row
        # authors the movable form — the same
        # one-based index and optional area,
        # plus movable=True. The face must
        # already carry as_datum. A plate
        # stays live: any named face that
        # already carries a datum letter can
        # take a movable target. A fixed
        # target at that index stays the
        # circle — this chrome does not flip
        # it. The call composes with
        # as_datum, a fixed datum_target at
        # another index, tolerance,
        # dimension, and the rest of the
        # furniture #1034 already sits
        # beside. Mark as datum target still
        # writes the fixed circle.
        entries.append(RadialItem(
            key=KEY_MDT, label='Mark as movable datum target…',
            tooltip=f'Write part.named_face({face!r})'
                    f'.datum_target(..., movable=True)'))
        # Envelope Ⓔ. #1036 wrote movable
        # datum_target for the #1034
        # triangle; this is the leftover
        # #1038 furniture. The kernel
        # already records NamedFace.dimension(
        # ..., envelope=True); drawings
        # paint Ⓔ after a feature of size
        # (#1038; Y14.5 §2.7.1; Rule #1).
        # Declare dimension still writes
        # the size without the note. This
        # row authors the flag. A plate
        # stays live: any named face that
        # already carries a feature of
        # size (LINEAR / RADIAL /
        # DIAMETER / DIAMETRAL) can take
        # the note. ANGULAR, ordinate,
        # baseline, chain, origin, and
        # hole are refused — those are
        # not an envelope. The flag
        # composes with the other
        # furniture (places=N,
        # typical=True,
        # equally_spaced=True,
        # all_over=True, thru=True,
        # statistical=True, and the rest)
        # and is refused when the last
        # dimension already carries
        # envelope=. Independency Ⓘ
        # stays later.
        entries.append(RadialItem(
            key=KEY_ENV, label='Mark as envelope…',
            tooltip=f'Write envelope=True on {face} '
                    f'(\u24BA)'))
        # Free-state Ⓕ. #1044 wrote
        # envelope for the #1038 Ⓔ;
        # this is the leftover #1046
        # furniture. The kernel already
        # records NamedFace.dimension(
        # ..., free_state=True); drawings
        # paint Ⓕ after a size or angle
        # (#1046; Y14.5 free-state).
        # Declare dimension still writes
        # the size without the note. This
        # row authors the flag. A plate
        # stays live: any named face that
        # already carries a size or
        # angle (LINEAR / RADIAL /
        # DIAMETER / DIAMETRAL /
        # ANGULAR) can take the note.
        # Ordinate, baseline, chain,
        # origin, and hole are refused —
        # those are not a free-state
        # note. The flag composes with
        # the other furniture (places=N,
        # typical=True,
        # equally_spaced=True,
        # all_over=True, thru=True,
        # statistical=True,
        # envelope=True, and the rest)
        # and is refused when the last
        # dimension already carries
        # free_state=. Independency Ⓘ
        # and an FCF-cell Ⓕ stay later.
        entries.append(RadialItem(
            key=KEY_FS, label='Mark as free state…',
            tooltip=f'Write free_state=True on {face} '
                    f'(\u24BB)'))
        # Projected Ⓟ. #1049 wrote
        # free-state for the #1046 Ⓕ;
        # this is the leftover #1052
        # furniture. The kernel already
        # records NamedFace.dimension(
        # ..., projected=True); drawings
        # paint Ⓟ after a size or angle
        # (#1052; Y14.5 projected
        # tolerance zone). Declare
        # dimension still writes the
        # size without the note. This
        # row authors the flag. A plate
        # stays live: any named face that
        # already carries a size or
        # angle (LINEAR / RADIAL /
        # DIAMETER / DIAMETRAL /
        # ANGULAR) can take the note.
        # Ordinate, baseline, chain,
        # origin, and hole are refused —
        # those are not a projected-zone
        # note. The flag composes with
        # the other furniture (places=N,
        # typical=True,
        # equally_spaced=True,
        # all_over=True, thru=True,
        # statistical=True,
        # envelope=True,
        # free_state=True, and the rest)
        # and is refused when the last
        # dimension already carries
        # projected=. Independency Ⓘ
        # and an FCF-cell Ⓟ stay later.
        entries.append(RadialItem(
            key=KEY_PRJ, label='Mark as projected…',
            tooltip=f'Write projected=True on {face} '
                    f'(\u24C5)'))
        # Independency Ⓘ. #1055 wrote
        # projected for the #1052 Ⓟ;
        # this is the leftover #1057
        # furniture. The kernel already
        # records NamedFace.dimension(
        # ..., independency=True);
        # drawings paint Ⓘ after a
        # feature of size (#1057; Y14.5
        # independency — Rule #1 does
        # not apply). Declare dimension
        # still writes the size without
        # the note. This row authors the
        # flag. A plate stays live: any
        # named face that already
        # carries a feature of size
        # (LINEAR / RADIAL / DIAMETER /
        # DIAMETRAL) can take the note.
        # ANGULAR, ordinate, baseline,
        # chain, origin, and hole are
        # refused — those are not an
        # independency note. The flag
        # composes with the other
        # furniture (places=N,
        # typical=True,
        # equally_spaced=True,
        # all_over=True, thru=True,
        # statistical=True,
        # envelope=True,
        # free_state=True,
        # projected=True, and the rest)
        # and is refused when the last
        # dimension already carries
        # independency=. Tangent plane Ⓣ
        # and an FCF-cell Ⓘ stay later.
        entries.append(RadialItem(
            key=KEY_IND, label='Mark as independency…',
            tooltip=f'Write independency=True on {face} '
                    f'(\u24BE)'))
        # Tangent plane Ⓣ. #1061 wrote
        # independency for the #1057 Ⓘ;
        # this is the leftover #1062
        # furniture. The kernel already
        # records NamedFace.dimension(
        # ..., tangent_plane=True);
        # drawings paint Ⓣ after a
        # size or angle (#1062; Y14.5
        # tangent plane — the
        # requirement applies to the
        # tangent plane contacting the
        # high points). Declare
        # dimension still writes the
        # size without the note. This
        # row authors the flag. A plate
        # stays live: any named face
        # that already carries a size
        # or angle (LINEAR / RADIAL /
        # DIAMETER / DIAMETRAL /
        # ANGULAR) can take the note.
        # Ordinate, baseline, chain,
        # origin, and hole are refused
        # — those are not a
        # tangent-plane note. The flag
        # composes with the other
        # furniture (places=N,
        # typical=True,
        # equally_spaced=True,
        # all_over=True, thru=True,
        # statistical=True,
        # envelope=True,
        # free_state=True,
        # projected=True,
        # independency=True, and the
        # rest) and is refused when the
        # last dimension already
        # carries tangent_plane=. An
        # FCF-cell Ⓣ is Mark as
        # FCF tangent plane — not
        # this row.
        entries.append(RadialItem(
            key=KEY_TPL, label='Mark as tangent plane…',
            tooltip=f'Write tangent_plane=True on {face} '
                    f'(\u24C9)'))
        # Unequally disposed Ⓤ. #1069 wrote
        # tangent plane for the #1062 Ⓣ;
        # this is the leftover Wave 170
        # furniture. Drawings paint Ⓤ
        # after a size or angle (Y14.5
        # unequally disposed profile —
        # the zone is not equally
        # disposed about the true
        # profile). Declare dimension
        # still writes the size without
        # the note. This row authors the
        # flag. A plate stays live: any
        # named face that already
        # carries a size or angle
        # (LINEAR / RADIAL / DIAMETER /
        # DIAMETRAL / ANGULAR) can take
        # the note. Ordinate, baseline,
        # chain, origin, and hole are
        # refused — those are not an
        # unequally-disposed note. The
        # flag composes with the other
        # furniture (places=N,
        # typical=True,
        # equally_spaced=True,
        # all_over=True, thru=True,
        # statistical=True,
        # envelope=True,
        # free_state=True,
        # projected=True,
        # independency=True,
        # tangent_plane=True, and the
        # rest) and is refused when the
        # last dimension already
        # carries unequally_disposed=.
        # An FCF-cell Ⓤ stays later.
        entries.append(RadialItem(
            key=KEY_UDP, label='Mark as unequally disposed…',
            tooltip=f'Write unequally_disposed=True on {face} '
                    f'(\u24CA)'))
        # Translation ▶. #1074 wrote
        # unequally_disposed for the
        # Wave 170 Ⓤ; Planner locked
        # this leftover as the Y14.5
        # translation modifier — the
        # filled triangle that lets a
        # datum feature simulator
        # translate. Declare dimension
        # still writes the size without
        # the note. This row authors
        # the flag. A plate stays live:
        # any named face that already
        # carries a size or angle
        # (LINEAR / RADIAL / DIAMETER /
        # DIAMETRAL / ANGULAR) can take
        # the note. Ordinate, baseline,
        # chain, origin, and hole are
        # refused — those are not a
        # translation note. The flag
        # composes with the other
        # furniture (places=N,
        # typical=True,
        # equally_spaced=True,
        # all_over=True, thru=True,
        # statistical=True,
        # envelope=True,
        # free_state=True,
        # projected=True,
        # independency=True,
        # tangent_plane=True,
        # unequally_disposed=True, and
        # the rest) and is refused when
        # the last dimension already
        # carries translation=. An
        # FCF-cell ▶ stays later.
        # FCF-cell translation is
        # not this row.
        entries.append(RadialItem(
            key=KEY_TRL, label='Mark as translation…',
            tooltip=f'Write translation=True on {face} '
                    f'(\u25B6)'))
        # FCF / tolerance
        # translation. #1081 wrote
        # translation=True on the last
        # size or angle; Planner locked
        # Wave 172 as the leftover on
        # NamedFace.tolerance. This
        # row authors that flag.
        # Declare tolerance still
        # writes the frame without it.
        # The FCF-cell triangle itself
        # stays on Drawings Wave 172
        # — this chrome does not claim
        # that glyph. A plate stays
        # live: any named face that
        # already carries a tolerance
        # can take the flag. The flag
        # composes with datums=,
        # composite=, tangent_plane=,
        # unequally_disposed=, and
        # present_at, and is refused
        # when the last tolerance
        # already carries
        # translation=. Mark as
        # reference is not this
        # row.
        entries.append(RadialItem(
            key=KEY_FTL, label='Mark as FCF translation…',
            tooltip=f'Write translation=True on {face} '
                    f'(FCF / tolerance)'))
        # FCF / tolerance unequally
        # disposed. #1074 wrote
        # unequally_disposed=True on
        # the last size or angle;
        # Planner locked Wave 184 as
        # the leftover on
        # NamedFace.tolerance. This
        # row authors that flag.
        # Declare tolerance still
        # writes the frame without it.
        # D7 FCF-cell Ⓤ already
        # ships (#1156) — this chrome
        # does not claim that glyph.
        # A plate stays live: any
        # named face that already
        # carries a tolerance can
        # take the flag. The flag
        # composes with datums=,
        # composite=, tangent_plane=,
        # translation=, and
        # present_at, and is refused
        # when the last tolerance
        # already carries
        # unequally_disposed=. Not a
        # redo of #1074 dimension
        # bool, #1154 offset, or
        # #1085 FCF translation.
        # DualBrep / CADFS parked;
        # Decision 9 held.
        entries.append(RadialItem(
            key=KEY_FUD, label='Mark as FCF unequally disposed…',
            tooltip=f'Write unequally_disposed=True on {face} '
                    f'(FCF / tolerance)'))
        # FCF / tolerance unequally
        # disposed offset. #1154
        # wrote unequally_disposed_offset=
        # on the last size or angle;
        # #1160 wrote the FCF bool.
        # D7 FCF-cell amount already
        # ships (#1161). This row
        # authors the leftover amount
        # on NamedFace.tolerance.
        # Declare tolerance still
        # writes the frame without it.
        # A plate stays live: any
        # named face that already
        # carries a tolerance can
        # take the amount. Glyph-only
        # FCF Ⓤ composes — that is
        # the leftover after #1160.
        # The amount is refused when
        # the last tolerance already
        # carries unequally_disposed_offset=.
        # Not a redo of #1154
        # dimension offset, #1160
        # FCF bool, or #1161 FCF-cell
        # amount. DualBrep / CADFS
        # parked; Decision 9 held.
        entries.append(RadialItem(
            key=KEY_FUDO, label='Mark as FCF unequally disposed offset…',
            tooltip=f'Write unequally_disposed_offset= on {face} '
                    f'(FCF / tolerance \u24CA amount)'))
        # FCF / tolerance tangent
        # plane. #1069 wrote
        # tangent_plane=True on the
        # last size or angle; #1166
        # wrote FCF unequally
        # disposed offset.
        # Planner locked Wave 186
        # as the leftover on
        # NamedFace.tolerance. This
        # row authors that flag.
        # Declare tolerance still
        # writes the frame without it.
        # Drawings D7 FCF
        # tangent-plane furniture is
        # the sibling seat — this
        # chrome does not claim that
        # glyph. A plate stays live:
        # any named face that already
        # carries a tolerance can
        # take the flag. The flag
        # composes with datums=,
        # composite=, translation=,
        # unequally_disposed=, and
        # present_at, and is refused
        # when the last tolerance
        # already carries
        # tangent_plane=. Not a
        # redo of #1069 Mark as
        # tangent plane (dimension)
        # or #1166 FCF unequally
        # disposed offset.
        # DualBrep / CADFS parked;
        # Decision 9 held.
        entries.append(RadialItem(
            key=KEY_FTP, label='Mark as FCF tangent plane…',
            tooltip=f'Write tangent_plane=True on {face} '
                    f'(FCF / tolerance)'))
        # FCF / tolerance derived
        # feature. #1104 wrote
        # derived=True on the last
        # size or location; #1173
        # wrote FCF tangent plane.
        # Planner locked Wave 187
        # as the leftover on
        # NamedFace.tolerance. This
        # row authors that flag.
        # Declare tolerance still
        # writes the frame without it.
        # Drawings D7 FCF
        # derived furniture is
        # the sibling seat — this
        # chrome does not claim that
        # glyph. A plate stays live:
        # any named face that already
        # carries a tolerance can
        # take the flag. The flag
        # composes with datums=,
        # composite=, translation=,
        # unequally_disposed=,
        # tangent_plane=, and
        # present_at, and is refused
        # when the last tolerance
        # already carries
        # derived=. Not a
        # redo of #1104 Mark as
        # derived (dimension)
        # or #1173 FCF tangent
        # plane.
        # DualBrep / CADFS parked;
        # Decision 9 held.
        entries.append(RadialItem(
            key=KEY_FDV, label='Mark as FCF derived…',
            tooltip=f'Write derived=True on {face} '
                    f'(FCF / tolerance)'))
        # FCF / tolerance unit-basis.
        # #1110 wrote
        # unit_basis=True on the last
        # size or location; #1179
        # wrote FCF derived.
        # Planner locked Wave 188
        # as the leftover on
        # NamedFace.tolerance. This
        # row authors that flag.
        # Declare tolerance still
        # writes the frame without it.
        # Drawings D7 FCF
        # unit-basis furniture is
        # the sibling seat — this
        # chrome does not claim that
        # glyph. A plate stays live:
        # any named face that already
        # carries a tolerance can
        # take the flag. The flag
        # composes with datums=,
        # composite=, translation=,
        # unequally_disposed=,
        # tangent_plane=, derived=,
        # and present_at, and is
        # refused when the last
        # tolerance already carries
        # unit_basis=. Not a
        # redo of #1110 Mark as
        # unit-basis (dimension)
        # or #1179 FCF derived.
        # DualBrep / CADFS parked;
        # Decision 9 held.
        entries.append(RadialItem(
            key=KEY_FUB, label='Mark as FCF unit-basis…',
            tooltip=f'Write unit_basis=True on {face} '
                    f'(FCF / tolerance)'))
        # FCF / tolerance average.
        # #1116 wrote
        # average=True on the last
        # size or location; #1184
        # wrote FCF unit-basis.
        # Planner locked Wave 189
        # as the leftover on
        # NamedFace.tolerance. This
        # row authors that flag.
        # Declare tolerance still
        # writes the frame without it.
        # Drawings D7 FCF
        # average furniture is
        # the sibling seat — this
        # chrome does not claim that
        # glyph. A plate stays live:
        # any named face that already
        # carries a tolerance can
        # take the flag. The flag
        # composes with datums=,
        # composite=, translation=,
        # unequally_disposed=,
        # tangent_plane=, derived=,
        # unit_basis=, and
        # present_at, and is
        # refused when the last
        # tolerance already carries
        # average=. Not a
        # redo of #1116 Mark as
        # average (dimension)
        # or #1184 FCF
        # unit-basis.
        # DualBrep / CADFS parked;
        # Decision 9 held.
        entries.append(RadialItem(
            key=KEY_FAV, label='Mark as FCF average…',
            tooltip=f'Write average=True on {face} '
                    f'(FCF / tolerance)'))
        # FCF / tolerance reference.
        # #1091 wrote
        # reference=True on the last
        # size or location; #1192
        # wrote FCF average.
        # Planner locked Wave 190
        # as the leftover on
        # NamedFace.tolerance. This
        # row authors that flag.
        # Declare tolerance still
        # writes the frame without it.
        # Drawings D7 FCF
        # reference furniture is
        # the sibling seat — this
        # chrome does not claim that
        # glyph. A plate stays live:
        # any named face that already
        # carries a tolerance can
        # take the flag. The flag
        # composes with datums=,
        # composite=, translation=,
        # unequally_disposed=,
        # tangent_plane=, derived=,
        # unit_basis=, average=, and
        # present_at, and is
        # refused when the last
        # tolerance already carries
        # reference=. Not a
        # redo of #1091 Mark as
        # reference (dimension)
        # or #1192 FCF average.
        # DualBrep / CADFS parked;
        # Decision 9 held.
        entries.append(RadialItem(
            key=KEY_FRF, label='Mark as FCF reference…',
            tooltip=f'Write reference=True on {face} '
                    f'(FCF / tolerance)'))
        # FCF / tolerance basic.
        # #1097 wrote
        # basic=True on the last
        # size or location; #1198
        # wrote FCF reference.
        # Planner locked Wave 191
        # as the leftover on
        # NamedFace.tolerance. This
        # row authors that flag.
        # Declare tolerance still
        # writes the frame without it.
        # Drawings D7 FCF
        # basic furniture is
        # the sibling seat — this
        # chrome does not claim that
        # glyph. A plate stays live:
        # any named face that already
        # carries a tolerance can
        # take the flag. The flag
        # composes with datums=,
        # composite=, translation=,
        # unequally_disposed=,
        # tangent_plane=, derived=,
        # unit_basis=, average=, and
        # present_at, and is
        # refused when the last
        # tolerance already carries
        # basic=. Not a
        # redo of #1097 Mark as
        # basic (dimension)
        # or #1198 FCF reference.
        # DualBrep / CADFS parked;
        # Decision 9 held.
        entries.append(RadialItem(
            key=KEY_FBA, label='Mark as FCF basic…',
            tooltip=f'Write basic=True on {face} '
                    f'(FCF / tolerance)'))
        # Reference parentheses.
        # #1085 wrote
        # translation=True on the
        # last NamedFace.tolerance;
        # Planner locked Wave 173
        # as the leftover Y14.5
        # §1.7.6 informational
        # form. NamedFace.tolerance
        # does not take
        # reference= (a datum /
        # tolerance is never
        # reference); the sibling
        # pattern writes
        # reference=True on the
        # last size or location
        # dimension. Declare
        # dimension still writes
        # the size without the
        # parentheses. This row
        # authors the flag. A
        # plate stays live: any
        # named face that already
        # carries a dimension can
        # take the flag. basic=,
        # limit=, not_to_scale=,
        # maximum= / minimum=,
        # statistical=, and a
        # plus-minus band are
        # refused — the kernel
        # will not stack those
        # forms with §1.7.6. The
        # flag is refused when the
        # last dimension already
        # carries reference=. D7
        # sheet parentheses stay
        # on Drawings Wave 173 —
        # this chrome does not
        # claim that glyph. Mark
        # as basic is not this
        # row.
        entries.append(RadialItem(
            key=KEY_REF, label='Mark as reference…',
            tooltip=f'Write reference=True on {face} '
                    f'(Y14.5 §1.7.6)'))
        # Theoretically exact
        # (basic / TED). #1091
        # wrote reference=True on
        # the last size or
        # location dimension;
        # Planner locked Wave 174
        # as the leftover Y14.5
        # §1.3.23 boxed value.
        # NamedFace.tolerance
        # does not take basic=
        # (a datum / tolerance is
        # never theoretically
        # exact); the sibling
        # pattern writes
        # basic=True on the last
        # size or location
        # dimension. Declare
        # dimension still writes
        # the size without the
        # box. This row authors
        # the flag. A plate stays
        # live: any named face
        # that already carries a
        # dimension can take the
        # flag. reference=,
        # limit=, not_to_scale=,
        # maximum= / minimum=,
        # statistical=, and a
        # plus-minus band are
        # refused — the kernel
        # will not stack those
        # forms with §1.3.23. The
        # flag is refused when the
        # last dimension already
        # carries basic=. The
        # Drawings TED box glyph
        # stays on Drawings Wave
        # 174 — this chrome does
        # not claim that glyph.
        entries.append(RadialItem(
            key=KEY_BAS, label='Mark as basic…',
            tooltip=f'Write basic=True on {face} '
                    f'(Y14.5 §1.3.23)'))
        # Derived feature. #1097
        # wrote basic=True on the
        # last size or location
        # dimension; Planner
        # locked Wave 175 as the
        # leftover Y14.5 derived
        # feature (axis / median
        # plane / center point).
        # NamedFace.tolerance
        # does not take derived=
        # (this chrome authors
        # the size/location
        # sibling); the pattern
        # writes derived=True on
        # the last size or
        # location dimension.
        # Declare dimension still
        # writes the size without
        # the mark. This row
        # authors the flag. A
        # plate stays live: any
        # named face that already
        # carries a dimension can
        # take the flag.
        # reference= is refused
        # — informational
        # parentheses are not a
        # feature to derive from.
        # An angle is refused —
        # derived features come
        # from a size or
        # location. The flag is
        # refused when the last
        # dimension already
        # carries derived=. The
        # Drawings derived-feature
        # furniture stays on
        # Drawings Wave 175 —
        # this chrome does not
        # claim that glyph.
        entries.append(RadialItem(
            key=KEY_DRV, label='Mark as derived…',
            tooltip=f'Write derived=True on {face} '
                    f'(Y14.5 derived feature)'))
        # Unit basis. #1104 wrote
        # derived=True on the last
        # size or location
        # dimension; Planner
        # locked Wave 176 as the
        # leftover Y14.5 unit
        # basis (UB) — a size or
        # location specified per
        # unit of length or area.
        # The kernel has no other
        # UB authoring form; the
        # pattern writes
        # unit_basis=True on the
        # last size or location
        # dimension. Declare
        # dimension still writes
        # the size without the
        # mark. This row authors
        # the flag. A plate stays
        # live: any named face
        # that already carries a
        # dimension can take the
        # flag. reference= is
        # refused — informational
        # parentheses are not a
        # size to put on a unit
        # basis. An angle is
        # refused — unit basis
        # comes from a size or
        # location. The flag is
        # refused when the last
        # dimension already
        # carries unit_basis=.
        # The Drawings unit-basis
        # furniture stays on
        # Drawings Wave 176 —
        # this chrome does not
        # claim that glyph.
        entries.append(RadialItem(
            key=KEY_UB, label='Mark as unit-basis…',
            tooltip=f'Write unit_basis=True on {face} '
                    f'(Y14.5 unit basis)'))
        # Average. #1110 wrote
        # unit_basis=True on the last
        # size or location
        # dimension; Planner
        # locked Wave 177 as the
        # leftover Y14.5 average
        # (AVG) — a size or
        # location specified as an
        # average. The kernel has
        # no other AVG authoring
        # form; the pattern writes
        # average=True on the last
        # size or location
        # dimension. Declare
        # dimension still writes
        # the size without the
        # mark. This row authors
        # the flag. A plate stays
        # live: any named face
        # that already carries a
        # dimension can take the
        # flag. reference= is
        # refused — informational
        # parentheses are not a
        # size to put on an
        # average. An angle is
        # refused — average comes
        # from a size or
        # location. The flag is
        # refused when the last
        # dimension already
        # carries average=.
        # The Drawings average
        # furniture stays on
        # Drawings Wave 177 —
        # this chrome does not
        # claim that glyph.
        entries.append(RadialItem(
            key=KEY_AVG, label='Mark as average…',
            tooltip=f'Write average=True on {face} '
                    f'(Y14.5 average)'))
        # MMC / LMC. #1116 wrote
        # average=True on the last
        # size or location
        # dimension; Planner
        # locked Wave 178 as the
        # leftover Y14.5 MMC / LMC
        # (Ⓜ / Ⓛ) on the last
        # FCF zone. The kernel
        # already records
        # ToleranceZone(...,
        # modifier=Modifier.MMC)
        # / Modifier.LMC; Declare
        # tolerance still writes
        # the zone at RFS. This
        # row authors the
        # modifier. A plate stays
        # live: any named face
        # that already carries a
        # ToleranceZone can take
        # the mark. The flag is
        # refused when that last
        # zone already carries
        # modifier= MMC or LMC.
        # The Drawings Ⓜ / Ⓛ
        # furniture stays on
        # Drawings — this chrome
        # does not claim that
        # glyph. Not a redo of
        # #1116 average or #1110
        # unit-basis.
        entries.append(RadialItem(
            key=KEY_MMC, label='Mark as MMC / LMC…',
            tooltip=f'Write Modifier.MMC / Modifier.LMC on {face} '
                    f'(Y14.5 MMC / LMC)'))
        # Diametral. #1122 wrote
        # modifier= MMC / LMC on
        # the last FCF zone;
        # Planner locked Wave 179
        # as the leftover Y14.5
        # diametral (⌀) on that
        # same zone. The kernel
        # already records
        # ToleranceZone(...,
        # diametral=True);
        # Declare tolerance still
        # writes the zone without
        # the mark unless the
        # author ticks ⌀. This
        # row authors the prefix.
        # A plate stays live: any
        # named face that already
        # carries a ToleranceZone
        # on position /
        # concentricity / axis
        # straightness can take
        # the mark. The flag is
        # refused when that last
        # zone already carries
        # diametral=. The
        # Drawings ⌀ furniture
        # stays on Drawings —
        # this chrome does not
        # claim that glyph. Not a
        # redo of #1122 MMC / LMC
        # or #1116 average.
        entries.append(RadialItem(
            key=KEY_DIA, label='Mark as diametral…',
            tooltip=f'Write diametral=True on {face} '
                    f'(Y14.5 diametral)'))
        # Datum MMC / LMC. #1122
        # wrote modifier= MMC /
        # LMC on the last FCF
        # zone; #1128 wrote
        # diametral=True on that
        # same zone. Planner
        # locked Wave 180 as the
        # leftover Y14.5 datum
        # MMC / LMC (Ⓜ / Ⓛ) on
        # the last FCF datum —
        # independent of the
        # zone modifier. The
        # kernel already records
        # DatumReference(...,
        # Modifier.MMC) /
        # Modifier.LMC; Declare
        # tolerance still writes
        # bare letters. This row
        # authors the last-datum
        # modifier. A plate
        # stays live: any named
        # face that already
        # carries a datums=
        # tuple can take the
        # mark. The flag is
        # refused when that last
        # datum already carries
        # modifier= MMC or LMC.
        # The Drawings Ⓜ / Ⓛ
        # furniture stays on
        # Drawings — this chrome
        # does not claim that
        # glyph. Not a redo of
        # #1122 zone MMC / LMC
        # or #1128 diametral.
        entries.append(RadialItem(
            key=KEY_DMMC, label='Mark as datum MMC / LMC…',
            tooltip=f'Write DatumReference.modifier MMC / LMC on {face} '
                    f'(Y14.5 datum MMC / LMC)'))
        # Arrows outside. #1133 wrote
        # DatumReference.modifier MMC /
        # LMC on the last FCF datum;
        # #1128 wrote diametral=True
        # on the last FCF zone.
        # Planner locked Wave 181 as
        # the leftover Y14.5 §1.7.6
        # arrows-outside form on the
        # last DeclaredDimension.
        # Drawings already records
        # arrows_outside on a
        # narrow-span callout;
        # Declare dimension still
        # writes the size without
        # the mark. This row authors
        # the flag. A plate stays
        # live: any named face that
        # already carries a
        # dimension can take the
        # flag. The flag is refused
        # when the last dimension
        # already carries
        # arrows_outside=. The
        # Drawings narrow-span
        # furniture stays on
        # Drawings — this chrome
        # does not claim that
        # glyph. Not a redo of
        # #1133 datum MMC / LMC or
        # #1128 diametral.
        entries.append(RadialItem(
            key=KEY_ARO, label='Mark as arrows outside…',
            tooltip=f'Write arrows_outside=True on {face} '
                    f'(Y14.5 arrows outside)'))
        # Limit. #1142 wrote
        # arrows_outside=True on the
        # last DeclaredDimension;
        # Planner locked Wave 182 as
        # the leftover Y14.5 §1.7.5
        # high-low form. D7 overlay
        # #858 already paints the
        # dash; Declare dimension
        # still writes the size
        # without the stack. This
        # row authors limit=True on
        # the last
        # DeclaredDimension. A
        # plus-minus band is
        # required. basic=,
        # reference=,
        # not_to_scale=, and
        # maximum= / minimum= are
        # refused. statistical= and
        # places= compose. A plate
        # stays live: any named
        # face that already carries
        # a plus-minus dimension
        # can take the flag. The
        # flag is refused when the
        # last dimension already
        # carries limit=. Not
        # MAX/MIN #875. Not a redo
        # of arrows-outside #1142.
        # The Drawings high-low
        # furniture stays on
        # Drawings — this chrome
        # does not claim that
        # glyph.
        entries.append(RadialItem(
            key=KEY_LIM, label='Mark as limit…',
            tooltip=f'Write limit=True on {face} '
                    f'(Y14.5 §1.7.5)'))
        # Unequally disposed offset. #1074
        # wrote unequally_disposed=True
        # (glyph-only Ⓤ). D7 #1082
        # already letters the amount
        # after Ⓤ. This chrome writes
        # unequally_disposed_offset= on
        # the last DeclaredDimension.
        # A plate stays live: any named
        # face that already carries a
        # size or angle can take the
        # amount. Glyph-only Ⓤ
        # composes — that is the
        # leftover after #1074. The
        # amount is refused when the
        # last dimension already
        # carries unequally_disposed_offset=.
        # Not a redo of #1074 bool-only.
        # Not a redo of #1148 Mark as
        # limit. DualBrep / CADFS
        # parked; Decision 9 held.
        entries.append(RadialItem(
            key=KEY_UDO, label='Mark as unequally disposed offset…',
            tooltip=f'Write unequally_disposed_offset= on {face} '
                    f'(\u24CA amount)'))
        # Plus-minus. #745 wrote PlusMinus on
        # DeclaredDimension and the sheet
        # inherit; #751 consumes that band
        # from OCC. Planner locked Wave 193
        # as the leftover Mark-as chrome.
        # Declare dimension still writes the
        # size without plus_minus=. This
        # row authors the bilateral stamp
        # the drawings stack already
        # letters. A plate stays live: any
        # named face that already carries a
        # dimension can take the band.
        # basic=, reference=, and
        # maximum= / minimum= are refused.
        # The stamp is refused when the
        # last dimension already carries
        # plus_minus= / plus= / minus=.
        # Not a redo of #1217 hand toggle
        # or #1203 FCF basic. DualBrep /
        # CADFS parked; Decision 9 held.
        entries.append(RadialItem(
            key=KEY_PM, label='Mark as plus-minus…',
            tooltip=f'Write plus_minus= on {face} '
                    f'(PlusMinus band)'))
        # Asymmetric plus/minus. #1225 wrote the
        # bilateral plus_minus= stamp. The kernel
        # already accepts plus= / minus= as the
        # asymmetric form (#745 PlusMinus). Planner
        # locked Wave 194 as the leftover Mark-as
        # chrome. Declare dimension still writes the
        # size without a band. This row authors the
        # asymmetric stamp the drawings stack
        # already letters. A plate stays live: any
        # named face that already carries a
        # dimension can take the band. basic=,
        # reference=, and maximum= / minimum= are
        # refused. The stamp is refused when the
        # last dimension already carries
        # plus_minus= / plus= / minus=. Not a redo
        # of #1225 plus-minus, #1217 hand toggle,
        # or #1203 FCF basic. DualBrep / CADFS
        # parked; Decision 9 held.
        entries.append(RadialItem(
            key=KEY_APM, label='Mark as asymmetric plus/minus…',
            tooltip=f'Write plus= / minus= on {face} '
                    f'(asymmetric PlusMinus band)'))
        # Diametral size. #1128 wrote diametral=True
        # on the last FCF zone. #1239 wrote the
        # asymmetric plus= / minus= stamp. The
        # kernel already records
        # DeclaredDimension.diametral; Planner
        # locked Wave 195 as the leftover Mark-as
        # chrome. Declare dimension still writes
        # the size without diametral=. This row
        # authors the ⌀ size-form prefix the
        # drawings stack already letters. A plate
        # stays live: any named face that already
        # carries a size or angle can take the
        # mark. A location stack or a hole
        # callout is refused. The flag is refused
        # when the last dimension already carries
        # diametral=. DIAMETER / DIAMETRAL already
        # letter this prefix; the flag does not
        # double-letter. Not a redo of #1128
        # Mark as diametral on FCF zone, or #1239
        # asymmetric plus/minus. DualBrep / CADFS
        # parked; Decision 9 held.
        entries.append(RadialItem(
            key=KEY_DSZ, label='Mark as diametral size…',
            tooltip=f'Write diametral=True on {face} '
                    f'(Y14.5 diametral size ⌀)'))
        # #1122 wrote modifier=Modifier.MMC /
        # Modifier.LMC on the last FCF zone.
        # #1252 wrote diametral=True on the last
        # DeclaredDimension. The leftover Planner
        # lock: Y14.5 MMC / LMC size (Ⓜ / Ⓛ)
        # on that last DeclaredDimension. The
        # kernel already records
        # DeclaredDimension.mmc / lmc; Planner
        # locked Wave 196 as the leftover Mark-as
        # chrome. Declare dimension still writes
        # the size without mmc= / lmc=. This row
        # authors the circled material-condition
        # note the drawings stack already letters.
        # A plate stays live: any named face that
        # already carries a size or angle can take
        # the mark. A location stack or a hole
        # callout is refused. The flag is refused
        # when the last dimension already carries
        # mmc= or lmc=. Not a redo of #1122 Mark
        # as MMC / LMC on FCF zone, #1252
        # diametral size, #1239 asymmetric
        # plus/minus, or #1225 plus-minus.
        # DualBrep / CADFS parked; Decision 9
        # held.
        entries.append(RadialItem(
            key=KEY_MSZ, label='Mark as MMC / LMC size…',
            tooltip=f'Write mmc=True or lmc=True on {face} '
                    f'(Y14.5 MMC Ⓜ / LMC Ⓛ size)'))
        # ST hexagon. #887 wrote statistical=True
        # for the ST letters. #1013 wrote the CF
        # hexagon furniture leftover that cites
        # the same elongated-hexagon grammar.
        # After #1274 MMC / LMC size, every
        # DeclaredDimension letter flag already
        # has Mark-as chrome and the FCF
        # size-form duals are shipped. The
        # leftover: drawings already paint the
        # Y14.5 §2.17 hexagonal enclosure
        # around ST when statistical=True
        # (#883). This row authors that
        # hexagon — the flag is still
        # statistical=, not a new author
        # switch, and not the ST letters
        # alone. A plate stays live: any
        # named face that already carries a
        # plus-minus dimension can take the
        # hexagon. basic=, reference=, and
        # maximum= / minimum= are refused.
        # The flag is refused when the last
        # dimension already carries
        # statistical=. Not a redo of #887
        # Mark as ST, #1013 CF hexagon,
        # #1274 MMC / LMC size, #1252
        # diametral size, #1122 FCF MMC /
        # LMC, or #1128 FCF diametral.
        # DualBrep / CADFS parked; Decision 9
        # held.
        entries.append(RadialItem(
            key=KEY_STH, label='Mark as ST hexagon…',
            tooltip=f'Write statistical=True on {face} '
                    f'(Y14.5 ST hexagon)'))
        # Origin circle. After #1285 ST hexagon,
        # every DeclaredDimension letter flag
        # already has Mark-as chrome, the FCF
        # size-form duals are shipped, and the
        # letter+furniture pairs are shipped.
        # Declare dimension still omits ORIGIN.
        # The leftover: drawings already paint
        # the Y14.5 §1.8.12 origin circle when
        # the kind is ORIGIN (#846). This row
        # authors that circle — the kind is
        # still ORIGIN, not a new author
        # switch. A plate stays live: any
        # named face that already carries a
        # two-face LINEAR can take the mark.
        # A size, an angle, a location stack,
        # or a hole callout is refused. The
        # kind is refused when the last
        # dimension is already ORIGIN. Not a
        # redo of #1285 ST hexagon, #1274
        # MMC / LMC size, #887 Mark as ST,
        # or #1013 CF hexagon. DualBrep /
        # CADFS parked; Decision 9 held.
        entries.append(RadialItem(
            key=KEY_ORI, label='Mark as origin circle…',
            tooltip=f'Write DimensionKind.ORIGIN on {face} '
                    f'(Y14.5 origin circle)'))
        # Chain form. After #1289 origin circle,
        # every DeclaredDimension letter flag
        # already has Mark-as chrome, the FCF
        # size-form duals are shipped, the
        # letter+furniture pairs are shipped,
        # and ORIGIN (the only kind Declare
        # omits) is shipped. §1.8.13 nX / TYP /
        # EQ SP already have flags. The leftover:
        # drawings already paint the Y14.5
        # §1.8.14 chain form when the kind is
        # CHAIN (#834). This row authors that
        # adjacent-feature line — the kind is
        # still CHAIN, not a new author
        # switch. Declare already offers CHAIN
        # as a new dimension; this row rewrites
        # an existing LINEAR. A plate stays
        # live: any named face that already
        # carries a two-face LINEAR can take
        # the mark. A size, an angle, a
        # location stack, or a hole callout
        # is refused. The kind is refused when
        # the last dimension is already CHAIN.
        # Not a redo of #1289 origin circle,
        # #1285 ST hexagon, #846 origin overlay,
        # or #834 chain overlay. DualBrep /
        # CADFS parked; Decision 9 held.
        entries.append(RadialItem(
            key=KEY_CHN, label='Mark as chain form…',
            tooltip=f'Write DimensionKind.CHAIN on {face} '
                    f'(Y14.5 chain form)'))
        # Baseline form. After #1295 chain form,
        # every DeclaredDimension letter flag
        # already has Mark-as chrome, the FCF
        # size-form duals are shipped, the
        # letter+furniture pairs are shipped,
        # ORIGIN is shipped, and CHAIN is
        # shipped. §1.8.13 nX / TYP / EQ SP
        # already have flags. The leftover:
        # drawings already paint the Y14.5
        # §1.8.15 baseline form when the kind
        # is BASELINE (#830). This row authors
        # that shared-origin stack — the kind
        # is still BASELINE, not a new author
        # switch. Declare already offers
        # BASELINE as a new dimension; this
        # row rewrites an existing LINEAR. A
        # plate stays live: any named face
        # that already carries a two-face
        # LINEAR can take the mark. A size,
        # an angle, a location stack, or a
        # hole callout is refused. The kind
        # is refused when the last dimension
        # is already BASELINE. Not a redo of
        # #1295 chain form, #1289 origin
        # circle, #834 chain overlay, or
        # #830 baseline overlay. DualBrep /
        # CADFS parked; Decision 9 held.
        entries.append(RadialItem(
            key=KEY_BSL, label='Mark as baseline form…',
            tooltip=f'Write DimensionKind.BASELINE on {face} '
                    f'(Y14.5 baseline form)'))
        # Ordinate form. After #1300 baseline form,
        # every DeclaredDimension letter flag
        # already has Mark-as chrome, the FCF
        # size-form duals are shipped, the
        # letter+furniture pairs are shipped,
        # ORIGIN is shipped, CHAIN is
        # shipped, and BASELINE is shipped.
        # §1.8.13 nX / TYP / EQ SP already
        # have flags. The leftover:
        # drawings already paint the Y14.5
        # §1.8.16 ordinate form when the kind
        # is ORDINATE (#821). This row authors
        # that feature-to-value leader — the
        # kind is still ORDINATE, not a new
        # author switch. Declare already
        # offers ORDINATE as a new dimension;
        # this row rewrites an existing
        # LINEAR. A plate stays live: any
        # named face that already carries a
        # two-face LINEAR can take the mark.
        # A size, an angle, a location stack,
        # or a hole callout is refused. The
        # kind is refused when the last
        # dimension is already ORDINATE. Not
        # a redo of #1300 baseline form,
        # #1295 chain form, #1289 origin
        # circle, or #821 ordinate overlay.
        # DualBrep / CADFS parked; Decision
        # 9 held.
        entries.append(RadialItem(
            key=KEY_ODN, label='Mark as ordinate form…',
            tooltip=f'Write DimensionKind.ORDINATE on {face} '
                    f'(Y14.5 ordinate form)'))
        # Through-line diameter. After #1309 ordinate
        # form, every DeclaredDimension letter flag
        # already has Mark-as chrome, the FCF
        # size-form duals are shipped, the
        # letter+furniture pairs are shipped, and
        # the two-face location-form kinds (ORIGIN
        # / CHAIN / BASELINE / ORDINATE) are
        # shipped. Walking unused overlay
        # kind-forms backward from #821 ordinate:
        # next is #815 through-line diameter.
        # The leftover: drawings already paint
        # the Y14.5 §1.8.2 through-line when the
        # kind is DIAMETER (#815). This row
        # authors that opposite-rim span — the
        # kind is still DIAMETER, not a new
        # author switch. Declare already offers
        # DIAMETER as a new dimension; this row
        # rewrites an existing DIAMETRAL. A
        # cylinder stays live: any named face
        # that already carries a single-face
        # DIAMETRAL can take the mark. A linear
        # location, an angle, a location stack,
        # a radial size, or a hole callout is
        # refused. The kind is refused when the
        # last dimension is already DIAMETER.
        # Not a redo of #1309 ordinate form,
        # #1300 baseline form, #1295 chain
        # form, #1289 origin circle, #1252
        # diametral size, #1128 FCF diametral,
        # or #815 through-line overlay.
        # DualBrep / CADFS parked; Decision
        # 9 held.
        entries.append(RadialItem(
            key=KEY_TLD, label='Mark as through-line diameter…',
            tooltip=f'Write DimensionKind.DIAMETER on {face} '
                    f'(Y14.5 through-line diameter)'))
        # Hole-callout stack. After #1319 through-line
        # diameter, every DeclaredDimension letter flag
        # already has Mark-as chrome, the FCF
        # size-form duals are shipped, the
        # letter+furniture pairs are shipped, the
        # two-face location-form kinds (ORIGIN /
        # CHAIN / BASELINE / ORDINATE) are
        # shipped, and through-line diameter is
        # shipped. Walking unused overlay
        # kind-forms backward from #815
        # through-line: next is #808
        # hole-callout stack. The leftover:
        # drawings already paint the Y14.5
        # hole-callout stack when the kind is
        # HOLE (#808). This row authors that
        # wizard stack — the kind is still
        # HOLE, not a new author switch.
        # Declare already offers HOLE as a new
        # dimension; this row rewrites an
        # existing DIAMETRAL. A cylinder stays
        # live: any named face that already
        # carries a single-face DIAMETRAL can
        # take the mark. A linear location, an
        # angle, a location stack, a radial
        # size, or a through-line diameter is
        # refused. The kind is refused when the
        # last dimension is already HOLE. A
        # bare cylinder without Part.hole
        # wizard metadata stays the axis
        # leader — the overlay does not invent
        # a stack. Not a redo of #1319
        # through-line diameter, #1309
        # ordinate form, #1300 baseline form,
        # #1295 chain form, #1289 origin
        # circle, #1252 diametral size, #1128
        # FCF diametral, Place hole, Mark as
        # thru / counterbore / countersink /
        # spotface, or #808 hole-callout
        # overlay. DualBrep / CADFS parked;
        # Decision 9 held.
        entries.append(RadialItem(
            key=KEY_HCS, label='Mark as hole callout…',
            tooltip=f'Write DimensionKind.HOLE on {face} '
                    f'(Y14.5 hole-callout stack)'))
        # Angular arc. After #1325 hole callout,
        # every DeclaredDimension letter flag
        # already has Mark-as chrome, the FCF
        # size-form duals are shipped, the
        # letter+furniture pairs are shipped, the
        # two-face location-form kinds (ORIGIN /
        # CHAIN / BASELINE / ORDINATE) are
        # shipped, through-line diameter is
        # shipped, and hole callout is shipped.
        # Walking unused overlay kind-forms
        # backward from #808 hole-callout: next
        # is #806 angular-arc. The leftover:
        # drawings already paint the Y14.5
        # §1.8.1 angular arc when the kind is
        # ANGULAR (#806). This row authors that
        # vertex-rays arc — the kind is still
        # ANGULAR, not a new author switch.
        # Declare already offers ANGULAR as a
        # new dimension; this row rewrites an
        # existing LINEAR. A plate stays live:
        # any named face that already carries a
        # two-face LINEAR can take the mark. A
        # size, a location stack, a circular
        # size, a through-line diameter, or a
        # hole callout is refused. The kind is
        # refused when the last dimension is
        # already ANGULAR. Parallel faces omit
        # the arc rather than invent a chord.
        # Not a redo of #1325 hole callout,
        # #1319 through-line diameter, #1309
        # ordinate form, #1300 baseline form,
        # #1295 chain form, #1289 origin
        # circle, or #806 angular-arc overlay.
        # DualBrep / CADFS parked; Decision
        # 9 held.
        entries.append(RadialItem(
            key=KEY_AAR, label='Mark as angular arc…',
            tooltip=f'Write DimensionKind.ANGULAR on {face} '
                    f'(Y14.5 angular arc)'))
        # Radial / circular leader. After #1331 angular
        # arc, every DeclaredDimension letter flag
        # already has Mark-as chrome, the FCF
        # size-form duals are shipped, the
        # letter+furniture pairs are shipped, the
        # two-face location-form kinds (ORIGIN /
        # CHAIN / BASELINE / ORDINATE) are
        # shipped, through-line diameter is
        # shipped, hole callout is shipped, and
        # angular arc is shipped. Walking unused
        # overlay kind-forms backward from #806
        # angular-arc: next is #799 circular
        # leader. The leftover: drawings already
        # paint the Y14.5 §1.8.2 circular
        # leader when the kind is RADIAL (#799;
        # rim arrow + R prefix). This row
        # authors that R-prefix leader — the
        # kind is still RADIAL, not a new
        # author switch. Declare already offers
        # RADIAL as a new dimension; this row
        # rewrites an existing DIAMETRAL. A
        # cylinder stays live: any named face
        # that already carries a single-face
        # DIAMETRAL can take the mark. A linear
        # location, an angle, a location stack,
        # a through-line diameter, or a hole
        # callout is refused. The kind is
        # refused when the last dimension is
        # already RADIAL. Not a redo of #1331
        # angular arc, #1325 hole callout,
        # #1319 through-line diameter, #1309
        # ordinate form, #1300 baseline form,
        # #1295 chain form, #1289 origin
        # circle, #1252 diametral size, #1128
        # FCF diametral, or #799 circular-
        # leader overlay. DualBrep / CADFS
        # parked; Decision 9 held.
        entries.append(RadialItem(
            key=KEY_RAD, label='Mark as radial…',
            tooltip=f'Write DimensionKind.RADIAL on {face} '
                    f'(Y14.5 circular leader)'))
        # Diametral form / circular leader diameter.
        # After #1339 radial, every
        # DeclaredDimension letter flag
        # already has Mark-as chrome, the FCF
        # size-form duals are shipped, the
        # letter+furniture pairs are shipped, the
        # two-face location-form kinds (ORIGIN /
        # CHAIN / BASELINE / ORDINATE) are
        # shipped, through-line diameter is
        # shipped, hole callout is shipped,
        # angular arc is shipped, and radial is
        # shipped. Walking unused overlay
        # kind-forms after #799 circular-leader
        # RADIAL: the leftover is the same #799
        # rim leader when the kind is DIAMETRAL
        # (rim arrow + diameter prefix). This
        # row authors that diameter-prefix
        # leader — the kind is still DIAMETRAL,
        # not a new author switch. Declare
        # already offers DIAMETRAL as a new
        # dimension; this row rewrites an
        # existing RADIAL. A cylinder stays
        # live: any named face that already
        # carries a single-face RADIAL can take
        # the mark. A linear location, an
        # angle, a location stack, a
        # through-line diameter, or a hole
        # callout is refused. The kind is
        # refused when the last dimension is
        # already DIAMETRAL. Not a redo of
        # #1339 radial, #1331 angular arc,
        # #1325 hole callout, #1319
        # through-line diameter, #1309
        # ordinate form, #1300 baseline form,
        # #1295 chain form, #1289 origin
        # circle, #1252 diametral size, #1128
        # FCF diametral, or #799 circular-
        # leader overlay. DualBrep / CADFS
        # parked; Decision 9 held.
        entries.append(RadialItem(
            key=KEY_DLF, label='Mark as diametral form…',
            tooltip=f'Write DimensionKind.DIAMETRAL on {face} '
                    f'(Y14.5 diametral form)'))
        # After #1348 diametral form, every
        # letter flag already has Mark-as
        # chrome and ORIGIN / CHAIN /
        # BASELINE / ORDINATE / DIAMETER /
        # HOLE / ANGULAR / RADIAL /
        # DIAMETRAL are shipped. Walking
        # unused overlay kind-forms after
        # #799 circular-leader DIAMETRAL:
        # the leftover is #776 offset-span
        # when the kind is LINEAR (sheet-
        # style dimension line off the
        # features). ORIGIN stays the same
        # #776 span with the #846 open
        # circle. This row authors that
        # offset span — the kind is still
        # LINEAR, not a new author switch.
        # Declare already offers LINEAR as
        # a new dimension; this row
        # rewrites an existing ORIGIN. A
        # two-face location stays live:
        # any named face that already
        # carries an ORIGIN with to= can
        # take the mark. A circular size,
        # an angle, a location stack, a
        # through-line diameter, or a hole
        # callout is refused. The kind is
        # refused when the last dimension
        # is already LINEAR. Not a redo of
        # #1348 diametral form, #1339
        # radial, #1331 angular arc, #1325
        # hole callout, #1319 through-line
        # diameter, #1309 ordinate form,
        # #1300 baseline form, #1295 chain
        # form, #1289 origin circle, #1252
        # diametral size, #1128 FCF
        # diametral, #846 origin overlay,
        # or #776 offset-span overlay.
        # DualBrep / CADFS parked;
        # Decision 9 held.
        entries.append(RadialItem(
            key=KEY_LNF, label='Mark as linear form…',
            tooltip=f'Write DimensionKind.LINEAR on {face} '
                    f'(Y14.5 linear form)'))
        # After #1353 linear form, every
        # DimensionKind already has a Mark-as
        # kind rewrite and the same-overlay
        # pairs (ORIGIN ↔ LINEAR; RADIAL ↔
        # DIAMETRAL) are closed both ways.
        # Walking unused reverse kind-forms
        # in the order the forward series
        # shipped: origin circle's reverse
        # is linear form. Next unused
        # honest reverse is chain form's
        # reverse — CHAIN → LINEAR so the
        # #776 offset span paints from a
        # chain. ORIGIN stays #1353. A
        # two-face location stays live:
        # any named face that already
        # carries a CHAIN with to= can
        # take the mark. A circular size,
        # an angle, an origin, a baseline,
        # an ordinate, a through-line
        # diameter, or a hole callout is
        # refused. The kind is refused
        # when the last dimension is
        # already LINEAR. Not a redo of
        # #1353 linear form, #1348
        # diametral form, #1339 radial,
        # #1331 angular arc, #1325 hole
        # callout, #1319 through-line
        # diameter, #1309 ordinate form,
        # #1300 baseline form, #1295 chain
        # form, #1289 origin circle, #1252
        # diametral size, #1128 FCF
        # diametral, #834 chain overlay,
        # or #776 offset-span overlay.
        # DualBrep / CADFS parked;
        # Decision 9 held.
        entries.append(RadialItem(
            key=KEY_OFS, label='Mark as offset span…',
            tooltip=f'Write DimensionKind.LINEAR on {face} '
                    f'(Y14.5 offset span)'))
        # After #1364 offset span, every
        # DimensionKind already has a Mark-as
        # kind rewrite and the same-overlay
        # pairs plus chain form's reverse
        # are closed. Walking unused reverse
        # kind-forms in the order the
        # forward series shipped: origin
        # circle's reverse is linear form;
        # chain form's reverse is offset
        # span. Next unused honest reverse
        # is baseline form's reverse —
        # BASELINE → LINEAR so the #776
        # dimension line paints from a
        # shared-origin stack. ORIGIN stays
        # #1353. CHAIN stays #1364. A
        # two-face location stays live:
        # any named face that already
        # carries a BASELINE with to= can
        # take the mark. A circular size,
        # an angle, an origin, a chain, an
        # ordinate, a through-line
        # diameter, or a hole callout is
        # refused. The kind is refused
        # when the last dimension is
        # already LINEAR. Not a redo of
        # #1364 offset span, #1353 linear
        # form, #1348 diametral form,
        # #1339 radial, #1331 angular arc,
        # #1325 hole callout, #1319
        # through-line diameter, #1309
        # ordinate form, #1300 baseline
        # form, #1295 chain form, #1289
        # origin circle, #1252 diametral
        # size, #1128 FCF diametral, #830
        # baseline overlay, or #776
        # offset-span overlay. DualBrep /
        # CADFS parked; Decision 9 held.
        entries.append(RadialItem(
            key=KEY_DLN, label='Mark as dimension line…',
            tooltip=f'Write DimensionKind.LINEAR on {face} '
                    f'(Y14.5 dimension line)'))
        # After #1372 dimension line, every
        # DimensionKind already has a Mark-as
        # kind rewrite and the same-overlay
        # pairs plus chain form's reverse
        # plus baseline form's reverse are
        # closed. Walking unused reverse
        # kind-forms in the order the
        # forward series shipped: origin
        # circle's reverse is linear form;
        # chain form's reverse is offset
        # span; baseline form's reverse is
        # dimension line. Next unused
        # honest reverse is ordinate
        # form's reverse — ORDINATE →
        # LINEAR so the #776 arrowed span
        # paints from a feature leader.
        # ORIGIN stays #1353. CHAIN stays
        # #1364. BASELINE stays #1372. A
        # two-face location stays live:
        # any named face that already
        # carries an ORDINATE with to= can
        # take the mark. A circular size,
        # an angle, an origin, a chain, a
        # baseline, a through-line
        # diameter, or a hole callout is
        # refused. The kind is refused
        # when the last dimension is
        # already LINEAR. Not a redo of
        # #1372 dimension line, #1364
        # offset span, #1353 linear form,
        # #1348 diametral form, #1339
        # radial, #1331 angular arc, #1325
        # hole callout, #1319 through-line
        # diameter, #1309 ordinate form,
        # #1300 baseline form, #1295 chain
        # form, #1289 origin circle, #1252
        # diametral size, #1128 FCF
        # diametral, #821 ordinate
        # overlay, or #776 offset-span
        # overlay. DualBrep / CADFS
        # parked; Decision 9 held.
        entries.append(RadialItem(
            key=KEY_ARS, label='Mark as arrowed span…',
            tooltip=f'Write DimensionKind.LINEAR on {face} '
                    f'(Y14.5 arrowed span)'))
        # After #1379 arrowed span, every
        # DimensionKind already has a Mark-as
        # kind rewrite and the same-overlay
        # pairs plus chain / baseline /
        # ordinate form reverses are
        # closed. Walking unused reverse
        # kind-forms in the order the
        # forward series shipped: origin
        # circle's reverse is linear form;
        # chain form's reverse is offset
        # span; baseline form's reverse is
        # dimension line; ordinate form's
        # reverse is arrowed span. Next
        # unused honest reverse is
        # through-line diameter's reverse
        # — DIAMETER → DIAMETRAL so the
        # #799 rim leader paints from a
        # through-line. RADIAL stays
        # #1348. HOLE stays #1325. A
        # cylinder stays live: any named
        # face that already carries a
        # single-face DIAMETER (no to=)
        # can take the mark. A linear
        # location, an angle, a location
        # stack, a radial size, or a hole
        # callout is refused. The kind is
        # refused when the last dimension
        # is already DIAMETRAL. Not a redo
        # of #1379 arrowed span, #1372
        # dimension line, #1364 offset
        # span, #1353 linear form, #1348
        # diametral form, #1339 radial,
        # #1331 angular arc, #1325 hole
        # callout, #1319 through-line
        # diameter, #1309 ordinate form,
        # #1300 baseline form, #1295
        # chain form, #1289 origin
        # circle, #1252 diametral size,
        # #1128 FCF diametral, #815
        # through-line overlay, or #799
        # circular-leader overlay.
        # DualBrep / CADFS parked;
        # Decision 9 held.
        entries.append(RadialItem(
            key=KEY_RML, label='Mark as rim leader…',
            tooltip=f'Write DimensionKind.DIAMETRAL on {face} '
                    f'(Y14.5 rim leader)'))
        # After #1384 rim leader, every
        # DimensionKind already has a Mark-as
        # kind rewrite and the same-overlay
        # pairs plus chain / baseline /
        # ordinate / through-line form
        # reverses are closed. Walking
        # unused reverse kind-forms in the
        # order the forward series shipped:
        # origin circle's reverse is linear
        # form; chain form's reverse is
        # offset span; baseline form's
        # reverse is dimension line;
        # ordinate form's reverse is
        # arrowed span; through-line
        # diameter's reverse is rim leader.
        # Next unused honest reverse is
        # hole callout's reverse —
        # HOLE → DIAMETRAL so the #799
        # circular leader paints from a
        # hole-callout stack. DIAMETER
        # stays #1384. RADIAL stays
        # #1348. A cylinder stays live:
        # any named face that already
        # carries a single-face HOLE (no
        # to=) can take the mark. A linear
        # location, an angle, a location
        # stack, a through-line diameter,
        # or a radial size is refused. The
        # kind is refused when the last
        # dimension is already DIAMETRAL.
        # Not a redo of #1384 rim leader,
        # #1379 arrowed span, #1372
        # dimension line, #1364 offset
        # span, #1353 linear form, #1348
        # diametral form, #1339 radial,
        # #1331 angular arc, #1325 hole
        # callout, #1319 through-line
        # diameter, #1309 ordinate form,
        # #1300 baseline form, #1295
        # chain form, #1289 origin
        # circle, #1252 diametral size,
        # #1128 FCF diametral, #808
        # hole-callout overlay, or #799
        # circular-leader overlay.
        # DualBrep / CADFS parked;
        # Decision 9 held.
        entries.append(RadialItem(
            key=KEY_CRL, label='Mark as circular leader…',
            tooltip=f'Write DimensionKind.DIAMETRAL on {face} '
                    f'(Y14.5 circular leader)'))
        # After #1392 circular leader, every
        # DimensionKind already has a Mark-as
        # kind rewrite and the same-overlay
        # pairs plus chain / baseline /
        # ordinate / through-line / hole
        # callout form reverses are closed.
        # Walking unused reverse kind-forms
        # in the order the forward series
        # shipped: origin circle's reverse
        # is linear form; chain form's
        # reverse is offset span; baseline
        # form's reverse is dimension line;
        # ordinate form's reverse is
        # arrowed span; through-line
        # diameter's reverse is rim leader;
        # hole callout's reverse is
        # circular leader. Next unused
        # honest reverse is angular arc's
        # reverse — ANGULAR → LINEAR so
        # the #776 linear span paints from
        # a vertex-rays arc. #1331 already
        # rewrites LINEAR → ANGULAR and
        # leaves the author's numeric
        # token; this row is that kind
        # rewrite the other way. ORDINATE
        # stays #1379. BASELINE stays
        # #1372. CHAIN stays #1364. ORIGIN
        # stays #1353. HOLE stays #1392.
        # DIAMETER stays #1384. A two-face
        # location stays live: any named
        # face that already carries an
        # ANGULAR with to= can take the
        # mark. A circular size, a
        # location stack, a through-line
        # diameter, or a hole callout is
        # refused. The kind is refused
        # when the last dimension is
        # already LINEAR. Not a redo of
        # #1392 circular leader, #1384
        # rim leader, #1379 arrowed span,
        # #1372 dimension line, #1364
        # offset span, #1353 linear form,
        # #1348 diametral form, #1339
        # radial, #1331 angular arc, #1325
        # hole callout, #1319 through-line
        # diameter, #1309 ordinate form,
        # #1300 baseline form, #1295
        # chain form, #1289 origin
        # circle, #1252 diametral size,
        # #1128 FCF diametral, #806
        # angular-arc overlay, or #776
        # offset-span overlay.
        # DualBrep / CADFS parked;
        # Decision 9 held.
        entries.append(RadialItem(
            key=KEY_LSP, label='Mark as linear span…',
            tooltip=f'Write DimensionKind.LINEAR on {face} '
                    f'(Y14.5 linear span)'))
        # After #1402 linear span, every
        # specialized → generic reverse is
        # closed (radial's reverse was
        # already #1348). Walking unused
        # sibling reverse kind-forms in
        # the order the forward series
        # shipped: origin circle has no
        # previous specialized kind; chain
        # form's unused reverse (not
        # CHAIN → LINEAR, which stays
        # #1364) is CHAIN → ORIGIN so
        # the #846 origin arrowhead paints
        # from an adjacent-feature line.
        # LINEAR → ORIGIN stays #1289.
        # ORIGIN → LINEAR stays #1353.
        # A two-face location stays live:
        # any named face that already
        # carries a CHAIN with to= can
        # take the mark. A circular size,
        # an angle, a different location
        # stack, a through-line diameter,
        # or a hole callout is refused.
        # The kind is refused when the
        # last dimension is already
        # ORIGIN. Not a redo of #1402
        # linear span, #1392 circular
        # leader, #1384 rim leader, #1379
        # arrowed span, #1372 dimension
        # line, #1364 offset span, #1353
        # linear form, #1348 diametral
        # form, #1339 radial, #1331
        # angular arc, #1325 hole
        # callout, #1319 through-line
        # diameter, #1309 ordinate form,
        # #1300 baseline form, #1295
        # chain form, #1289 origin
        # circle, #1252 diametral size,
        # #1128 FCF diametral, #846
        # origin overlay, or #834 chain
        # overlay. DualBrep / CADFS
        # parked; Decision 9 held.
        entries.append(RadialItem(
            key=KEY_OAH, label='Mark as origin arrowhead…',
            tooltip=f'Write DimensionKind.ORIGIN on {face} '
                    f'(Y14.5 origin arrowhead)'))
        # After #1407 origin arrowhead, chain
        # form's unused reverse is closed.
        # Walking unused sibling reverse
        # kind-forms in the order the
        # forward series shipped: origin
        # circle has no previous specialized
        # kind; chain form's unused reverse
        # is CHAIN → ORIGIN (#1407). Next
        # unused honest leftover is baseline
        # form's unused reverse (not
        # BASELINE → LINEAR, which stays
        # #1372) — BASELINE → CHAIN so
        # the #834 adjacent-feature line
        # paints from a shared-origin stack.
        # LINEAR → CHAIN stays #1295.
        # CHAIN → LINEAR stays #1364.
        # BASELINE → LINEAR stays #1372.
        # CHAIN → ORIGIN stays #1407.
        # A two-face location stays live:
        # any named face that already
        # carries a BASELINE with to= can
        # take the mark. A circular size,
        # an angle, a different location
        # stack, a through-line diameter,
        # or a hole callout is refused.
        # The kind is refused when the
        # last dimension is already
        # CHAIN. Not a redo of #1407
        # origin arrowhead, #1402 linear
        # span, #1392 circular leader,
        # #1384 rim leader, #1379 arrowed
        # span, #1372 dimension line,
        # #1364 offset span, #1353 linear
        # form, #1348 diametral form,
        # #1339 radial, #1331 angular
        # arc, #1325 hole callout, #1319
        # through-line diameter, #1309
        # ordinate form, #1300 baseline
        # form, #1295 chain form, #1289
        # origin circle, #1252 diametral
        # size, #1128 FCF diametral, #846
        # origin overlay, #834 chain
        # overlay, or #830 baseline
        # overlay. DualBrep / CADFS
        # parked; Decision 9 held.
        entries.append(RadialItem(
            key=KEY_AFL, label='Mark as adjacent-feature line…',
            tooltip=f'Write DimensionKind.CHAIN on {face} '
                    f'(Y14.5 adjacent-feature line)'))
        # After #1414 adjacent-feature line, baseline
        # form's unused reverse is closed.
        # Walking unused sibling reverse
        # kind-forms in the order the
        # forward series shipped: origin
        # circle has no previous specialized
        # kind; chain form's unused reverse
        # is CHAIN → ORIGIN (#1407); baseline
        # form's unused reverse is BASELINE
        # → CHAIN (#1414). Next unused
        # honest leftover is ordinate
        # form's unused reverse (not
        # ORDINATE → LINEAR, which stays
        # #1379) — ORDINATE → BASELINE so
        # the #830 shared-origin stack
        # paints from a feature-to-value
        # leader. LINEAR → BASELINE stays
        # #1300. BASELINE → LINEAR stays
        # #1372. ORDINATE → LINEAR stays
        # #1379. BASELINE → CHAIN stays
        # #1414. CHAIN → ORIGIN stays
        # #1407. A two-face location stays
        # live: any named face that already
        # carries an ORDINATE with to= can
        # take the mark. A circular size,
        # an angle, a different location
        # stack, a through-line diameter,
        # or a hole callout is refused.
        # The kind is refused when the
        # last dimension is already
        # BASELINE. Not a redo of #1414
        # adjacent-feature line, #1407
        # origin arrowhead, #1402 linear
        # span, #1392 circular leader,
        # #1384 rim leader, #1379 arrowed
        # span, #1372 dimension line,
        # #1364 offset span, #1353 linear
        # form, #1348 diametral form,
        # #1339 radial, #1331 angular
        # arc, #1325 hole callout, #1319
        # through-line diameter, #1309
        # ordinate form, #1300 baseline
        # form, #1295 chain form, #1289
        # origin circle, #1252 diametral
        # size, #1128 FCF diametral, #846
        # origin overlay, #834 chain
        # overlay, #830 baseline overlay,
        # or #821 ordinate overlay.
        # DualBrep / CADFS parked;
        # Decision 9 held.
        entries.append(RadialItem(
            key=KEY_SOS, label='Mark as shared-origin stack…',
            tooltip=f'Write DimensionKind.BASELINE on {face} '
                    f'(Y14.5 shared-origin stack)'))
        # After #1423 closed ordinate form's
        # unused reverse (ORDINATE →
        # BASELINE), through-line diameter
        # has no previous circular
        # specialized kind — DIAMETER →
        # ORDINATE is not honest (a
        # single-face size is not a
        # two-face location). Next unused
        # sibling reverse is hole
        # callout's unused reverse (not
        # HOLE → DIAMETRAL, which stays
        # #1392) — HOLE → DIAMETER so
        # the #815 opposite-rim span
        # paints from a hole-callout
        # stack. DIAMETRAL → DIAMETER
        # stays #1319. HOLE → DIAMETRAL
        # stays #1392. DIAMETER →
        # DIAMETRAL stays #1384.
        # DIAMETRAL → HOLE stays #1325.
        # A cylinder stays live: any
        # named face that already carries
        # a single-face HOLE without to=
        # can take the mark. A linear
        # location, an angle, a location
        # stack, a radial size, or a
        # diametral rim leader is
        # refused. The kind is refused
        # when the last dimension is
        # already DIAMETER. Not a redo of
        # #1423 shared-origin stack,
        # #1414 adjacent-feature line,
        # #1407 origin arrowhead, #1402
        # linear span, #1392 circular
        # leader, #1384 rim leader, #1379
        # arrowed span, #1372 dimension
        # line, #1364 offset span, #1353
        # linear form, #1348 diametral
        # form, #1339 radial, #1331
        # angular arc, #1325 hole
        # callout, #1319 through-line
        # diameter, #1309 ordinate form,
        # #1300 baseline form, #1295
        # chain form, #1289 origin
        # circle, #1252 diametral size,
        # #1128 FCF diametral, #815
        # through-line overlay, or #808
        # hole-callout overlay. DualBrep
        # / CADFS parked; Decision 9
        # held.
        entries.append(RadialItem(
            key=KEY_ORS, label='Mark as opposite-rim span…',
            tooltip=f'Write DimensionKind.DIAMETER on {face} '
                    f'(Y14.5 opposite-rim span)'))
    return entries


def _edge_entries(target: Target, state: MenuState) -> list:
    """What you can do with the edge itself.

    Copy and Insert lead, same as a face: the click asked *what is
    this called*, and the identifier is ``<face>.edge_<N>`` —
    ``Part.named_edge`` already accepts it. Fillet / Chamfer follow
    in a part run — #802 wrote those rows. Face-only rows stay
    off: a section, a sketch, a hole, a rename, a name, a
    whole-face rounding, a draft, a shell, a datum, a
    tolerance, a dimension, a paint, a present, a
    not-to-scale mark, a MAX / MIN mark, an nX
    mark, an ST mark, an arc-length mark, a
    spherical-size mark, a CR mark, a
    square-size mark, a depth / deep
    mark, a counterbore mark, a
    countersink mark, a
    spotface mark, a
    taper mark, a
    slope mark, a
    chamfer note, a
    thru note, a
    TYP note, an
    EQ SP note, a
    CF note, a
    between note, an
    all-around note, an
    all-over note, a
    leader-elbow circle, a
    double circle, a
    CF hexagon, a
    between A/B pair, a
    datum target, a
    composite FCF, a
    movable datum target, an
    envelope note, a
    free-state note, a
    projected note, an
    independency note, a
    tangent-plane note, an
    unequally-disposed note, a
    translation note, an
    FCF translation note, an
    FCF unequally disposed
    note, an
    FCF unequally disposed
    offset, a
    reference note, a
    basic note, a
    derived note, a
    unit-basis note, an
    average note, an
    MMC / LMC note, a
    diametral note, a
    datum MMC / LMC note,
    an arrows-outside
    note, a limit
    note, an
    unequally-disposed
    offset, a
    plus-minus band,
    an
    asymmetric
    plus/minus band
    and a
    diametral-size
    prefix, an
    MMC / LMC size
    note, an
    ST hexagon
    and an
    origin circle
    and a
    chain form
    and a
    baseline form
    and an
    ordinate form
    and a
    through-line
    diameter
    and a
    hole callout
    and an
    angular arc
    and a
    radial
    and a
    diametral form
    and a
    linear form
    and an
    offset span
    and a
    dimension line
    and an
    arrowed span
    and a
    rim leader
    and a
    circular leader
    and a
    linear span
    and an
    origin arrowhead
    and an
    adjacent-feature
    line
    and a
    shared-origin
    stack
    and an
    opposite-rim
    span
    are facts about a
    face.
    """
    from kenforma.ui.radial_menu_model import RadialItem

    edge = target.identifier or ''
    entries = [
        RadialItem(key=KEY_COPY_ID, label='Copy edge id',
                   tooltip=f'Put {edge} on the clipboard'),
        RadialItem(key=KEY_INSERT_ID, label='Insert edge id at cursor',
                   tooltip=f'Write {edge} where the editor caret is'),
    ]
    # Part-run only. A fillet is a fact about a part; an assembly
    # has no ``part.fillet`` to write. Dropped rather than greyed —
    # the same rule as Place hole — because it cannot become live
    # without a different run.
    if not state.in_assembly and state.has_part:
        entries.append(RadialItem(
            key=KEY_FILLET, label='Fillet this edge…',
            tooltip=f'Write part.fillet on {edge}'))
        entries.append(RadialItem(
            key=KEY_CHAMFER, label='Chamfer this edge…',
            tooltip=f'Write part.chamfer on {edge}'))
    return entries


def _instance_entries(state: MenuState) -> list:
    """What you can do with the part the face is on.

    Hide / Isolate come from ``assembly_actions.visibility_entries``,
    the same list the assembly tree's own menu is built from, so the
    two cannot drift. Move, Open and Transparent keep the viewport
    wording they already had.
    """
    from kenforma.ui.assembly_actions import visibility_entries
    from kenforma.ui.radial_menu_model import RadialItem

    rows = [
        RadialItem(key=KEY_MOVE_TRIAD, label='Move',
                   tooltip='Drag this component with the triad'),
    ]
    for entry in visibility_entries(
            hidden=state.instance_hidden, isolating=state.isolating):
        rows.append(RadialItem(
            key=entry.key, label=entry.label, tooltip=entry.tooltip))
    rows.extend([
        RadialItem(key=KEY_TOGGLE_TRANSPARENCY, label='Transparent'),
    ])
    if state.is_subassembly:
        rows.append(RadialItem(
            key=KEY_FLEXIBLE, label='Flexible',
            checkable=True, checked=bool(state.subassembly_flexible),
            tooltip='Join this insert\'s child mates to the parent solve'))
    rows.append(RadialItem(
        key=KEY_OPEN, label='Open this part',
        tooltip='Open its .kenforma in the editor'))
    return rows


def _sketch_row(key: str, label: str, *, glyph: str, shortcut: str = '',
                short: str = '', enabled: bool = True, tooltip: str = '',
                separator_before: bool = False, checkable: bool = False,
                checked: bool = False):
    from kenforma.ui.radial_menu_model import RadialItem

    return RadialItem(
        key=key, label=label, enabled=enabled, tooltip=tooltip,
        glyph=glyph, shortcut=shortcut, short=short or label,
        separator_before=separator_before, checkable=checkable,
        checked=checked)


def smart_dimension_tool_rows(*, picks: bool = False) -> list:
    """Select / Clear Selections / Cancel while Smart Dimension is on."""
    rows = [
        _sketch_row(
            KEY_SKETCH_SELECT, 'Select', glyph='sketch_end_chain',
            short='Select',
            tooltip='End Smart Dimension and return to Select'),
    ]
    if picks:
        rows.append(_sketch_row(
            KEY_SKETCH_CLEAR_SELECTIONS, 'Clear Selections',
            glyph='sketch_point', short='Clear',
            tooltip='Drop the picks. Smart Dimension stays armed.'))
    rows.append(_sketch_row(
        KEY_SKETCH_CANCEL_SMART_DIMENSION, 'Cancel Smart Dimension',
        glyph='sketch_exit', short='Cancel',
        tooltip='Leave Smart Dimension.'))
    return rows


def sketch_canvas_entries(*, chaining: bool = False,
                          smart_dimension: bool = False,
                          smart_dimension_picks: bool = False) -> list:
    """Empty-canvas rows while a sketch is sitting, in menu order.

    Line, rectangle, circle, arc, Centerline, Point, Smart Dimension,
    trim, and exit call the starters the menu, the toolbar, and the
    palette already use. End chain is first only while a chain is in
    progress. Smart Dimension replaces End chain with Select / Cancel
    (and Clear Selections when picks are pending).

    Separators: End chain | Line through Point | Smart Dimension, Trim
    | Import DXF… | Exit Sketch. End chain's group is absent when
    nothing is chaining.
    """
    rows = []
    if smart_dimension:
        rows.extend(smart_dimension_tool_rows(picks=smart_dimension_picks))
    elif chaining:
        rows.append(_sketch_row(
            KEY_SKETCH_END_CHAIN, 'End chain', glyph='sketch_end_chain',
            short='End'))
    rows.extend([
        _sketch_row(
            KEY_SKETCH_LINE, 'Line', glyph='sketch_line', shortcut='L',
            short='Line', separator_before=chaining or smart_dimension),
        _sketch_row(
            KEY_SKETCH_RECTANGLE, 'Rectangle', glyph='sketch_rectangle',
            shortcut='R', short='Rect'),
        _sketch_row(
            KEY_SKETCH_CIRCLE, 'Circle', glyph='sketch_circle', shortcut='C',
            short='Circle'),
        _sketch_row(
            KEY_SKETCH_ARC, 'Arc', glyph='sketch_arc', shortcut='A',
            short='Arc'),
        _sketch_row(
            KEY_SKETCH_CENTERLINE, 'Centerline',
            glyph='sketch_centerline', short='Center',
            tooltip=TIP_SKETCH_CENTERLINE),
        _sketch_row(
            KEY_SKETCH_POINT, 'Point', glyph='sketch_point', short='Point',
            tooltip=TIP_SKETCH_POINT),
        _sketch_row(
            KEY_SKETCH_SMART_DIMENSION, 'Smart Dimension',
            glyph='sketch_dimension', shortcut='D', short='Dim',
            separator_before=True),
        _sketch_row(
            KEY_SKETCH_TRIM, 'Trim', glyph='sketch_trim', shortcut='T',
            short='Trim'),
        _sketch_row(
            KEY_SKETCH_IMPORT_DXF, 'Import DXF…', glyph='import_dxf',
            short='DXF', separator_before=True),
        _sketch_row(
            KEY_SKETCH_EXIT, 'Exit Sketch', glyph='sketch_exit', short='Exit',
            separator_before=True),
    ])
    return rows


def menu_groups(entries) -> list:
    """Labels split on ``separator_before``. The first row starts a group."""
    groups = []
    current = []
    for entry in entries:
        if getattr(entry, 'separator_before', False) and current:
            groups.append(current)
            current = []
        current.append(entry.label)
    if current:
        groups.append(current)
    return groups


def sketch_entity_entries(entity=None, selected=(), hit_kind: str = '') -> list:
    """Rows for a sketch line, arc, circle, or point.

    First level: Dimension, Delete, Construction Geometry,
    Properties…. Modify is one submenu (Mirror, Offset, Fillet,
    Chamfer, Trim, Replace). Add relation is one submenu, A–Z by label. A
    relation that cannot apply to this entity kind is hidden; one
    that still needs another entity is disabled with the Also-select
    tip; one the UI does not write yet says so. Construction
    Geometry is a top-level checkable row, checked when the aimed
    entity (or every selected toggleable entity) is already
    construction. Mirror Entities is enabled when the selection has
    entities plus one centerline.
    """
    from kenforma.ui.sketch_click import mirror_ready, selection_key
    from kenforma.ui.sketch_constraint import is_overlay_origin
    from kenforma.ui.sketch_entity_feedback import (
        construction_checked, hide_trim, overlay_kind, relation_row_state,
    )

    kind = overlay_kind(entity) if entity is not None else 'line'
    picked = list(selected or ())
    if entity is not None:
        key = selection_key(entity)
        in_selection = bool(
            key and any(selection_key(item) == key for item in picked))
        if in_selection:
            selected = tuple(picked)
        else:
            selected = (entity,)
    else:
        selected = tuple(picked)
    relations = []
    for rel, label in SKETCH_RELATION_LABELS:
        state = relation_row_state(rel, kind, selected)
        if state is None:
            continue
        enabled, tip = state
        relations.append(_sketch_row(
            KEY_SKETCH_RELATION_PREFIX + rel, label,
            glyph='sketch_relation', short=label,
            enabled=enabled, tooltip=tip))
    can_mirror = mirror_ready(selected, entity)
    rows = [
        _sketch_row(
            KEY_SKETCH_SMART_DIMENSION, 'Dimension',
            glyph='sketch_dimension', shortcut='D', short='Dim'),
    ]
    if kind in ('line', 'arc', 'circle', 'point'):
        from kenforma.ui.sketch_transform_tool import transform_targets

        can_move = bool(transform_targets(selected))
        tip = TIP_SKETCH_MOVE if can_move else TIP_SKETCH_MOVE_EMPTY
        rows.append(MenuGroup(
            title='Move Entities',
            entries=(
                _sketch_row(
                    KEY_SKETCH_MOVE, 'Move Entities', glyph='sketch_move',
                    short='Move', enabled=can_move, tooltip=tip),
                _sketch_row(
                    KEY_SKETCH_COPY, 'Copy Entities', glyph='sketch_copy',
                    short='Copy', enabled=can_move,
                    tooltip=TIP_SKETCH_COPY if can_move else TIP_SKETCH_MOVE_EMPTY),
                _sketch_row(
                    KEY_SKETCH_ROTATE, 'Rotate Entities', glyph='sketch_rotate',
                    short='Rotate', enabled=can_move,
                    tooltip=TIP_SKETCH_ROTATE if can_move else TIP_SKETCH_MOVE_EMPTY),
                _sketch_row(
                    KEY_SKETCH_SCALE, 'Scale Entities', glyph='sketch_scale',
                    short='Scale', enabled=can_move,
                    tooltip=TIP_SKETCH_SCALE if can_move else TIP_SKETCH_MOVE_EMPTY),
                _sketch_row(
                    KEY_SKETCH_STRETCH, 'Stretch Entities',
                    glyph='sketch_stretch', short='Stretch', enabled=can_move,
                    tooltip=TIP_SKETCH_STRETCH if can_move else TIP_SKETCH_MOVE_EMPTY),
            )))
    modify = []
    if kind in ('line', 'arc', 'circle', 'point'):
        modify.append(_sketch_row(
            KEY_SKETCH_MIRROR, 'Mirror Entities', glyph='sketch_mirror',
            short='Mirror', enabled=can_mirror,
            tooltip=TIP_SKETCH_MIRROR if can_mirror else TIP_SKETCH_MIRROR_EMPTY))
    if kind in ('line', 'arc', 'circle'):
        modify.append(_sketch_row(
            KEY_SKETCH_OFFSET, 'Offset Entities', glyph='sketch_offset',
            short='Offset', tooltip=TIP_SKETCH_OFFSET))
    origin_aimed = is_overlay_origin(entity)
    origin_only = bool(selected) and all(
        is_overlay_origin(item) for item in selected)
    if kind in ('line', 'point'):
        modify.append(_sketch_row(
            KEY_SKETCH_FILLET, 'Sketch Fillet', glyph='sketch_fillet',
            short='Fillet', enabled=not origin_only,
            tooltip=(TIP_SKETCH_ORIGIN_FILLET if origin_only
                     else TIP_SKETCH_FILLET)))
        modify.append(_sketch_row(
            KEY_SKETCH_CHAMFER, 'Sketch Chamfer', glyph='sketch_chamfer',
            short='Chamfer', enabled=not origin_only,
            tooltip=(TIP_SKETCH_ORIGIN_CHAMFER if origin_only
                     else TIP_SKETCH_CHAMFER)))
    if not hide_trim(entity=entity, hit_kind=hit_kind):
        modify.append(_sketch_row(
            KEY_SKETCH_TRIM, 'Trim here', glyph='sketch_trim', short='Trim'))
    if kind in ('line', 'arc', 'circle', 'point'):
        from kenforma.ui.picking import Refusal
        from kenforma.ui.sketch_replace import replace_targets
        can_replace = not isinstance(replace_targets(selected, entity), Refusal)
        modify.append(_sketch_row(
            KEY_SKETCH_REPLACE, 'Replace Entity', glyph='sketch_replace',
            short='Replace', enabled=can_replace,
            tooltip=TIP_SKETCH_REPLACE if can_replace
            else TIP_SKETCH_REPLACE_EMPTY))
    if modify:
        rows.append(MenuGroup(title='Modify', entries=tuple(modify)))
    rows.extend([
        _sketch_row(
            KEY_SKETCH_DELETE, 'Delete', glyph='sketch_delete', short='Delete',
            enabled=not origin_aimed,
            tooltip=TIP_SKETCH_ORIGIN_DELETE if origin_aimed else ''),
        _sketch_row(
            KEY_SKETCH_TOGGLE_CONSTRUCTION, 'Construction Geometry',
            glyph='sketch_construction', short='Constr',
            enabled=str(getattr(entity, 'name', '') or '') != 'origin',
            tooltip=TIP_SKETCH_CONSTRUCTION, checkable=True,
            checked=construction_checked(selected)),
        _sketch_row(
            KEY_PROPERTIES, 'Properties…', glyph='sketch_edit_value',
            short='Props'),
        MenuGroup(
            title='Add relation', entries=tuple(relations),
            separator_before=True),
    ])
    return rows


def sketch_dimension_entries(*, can_edit: bool = True) -> list:
    """Rows for a sketch dimension. No Toggle construction.

    Driving/Reference stays disabled until S2c. The tooltip does not
    name that slice.
    """
    return [
        _sketch_row(
            KEY_SKETCH_EDIT_VALUE, 'Edit value', glyph='sketch_edit_value',
            short='Edit', enabled=can_edit,
            tooltip='' if can_edit else TIP_SKETCH_EDIT_ONE),
        _sketch_row(
            KEY_SKETCH_DELETE, 'Delete', glyph='sketch_delete', short='Delete'),
        _sketch_row(
            KEY_SKETCH_DRIVING, 'Driving/Reference', glyph='sketch_driving',
            short='Driving', enabled=False, tooltip=TIP_SKETCH_DRIVING),
    ]


def _view_wide(state: MenuState, *, on_a_target: bool = False) -> list:
    """The entries that are about the view rather than about a thing.

    On empty space these are the whole menu. On a target they are the
    tail, after everything specific — a user who right-clicked a face
    wants the face's entries first, but should not have to click
    somewhere else to reach mate mode.
    """
    from kenforma.ui.radial_menu_model import RadialItem

    entries = [
        RadialItem(
            key=KEY_FIT, label='Fit to view',
            enabled=state.can_fit,
            tooltip='' if state.can_fit
                    else 'Run a part or an assembly first (F5)'),
        RadialItem(
            key=KEY_HOME, label='Home view',
            enabled=state.can_home,
            tooltip='' if state.can_home
                    else 'Run a part or an assembly first (F5)'),
        RadialItem(
            key=KEY_MATE_MODE, label='Mate two faces',
            enabled=state.in_assembly,
            checked=state.mate_active,
            # Kept with a reason rather than dropped: an assembly is one
            # F5 away, so this becomes live in the same session. The
            # module docstring says why that is the exception.
            tooltip='' if state.in_assembly else 'Run an assembly first (F5)'),
        RadialItem(key=KEY_NAMED_FACES, label='Named faces',
                   checked=state.named_faces_open),
    ]

    # Part-run-only, and dropped rather than greyed in an assembly: the
    # gesture drags a feature the tree has selected, and an assembly run
    # has no feature tree, so it could never become live without a
    # different run entirely.
    if not state.in_assembly and state.has_part and not on_a_target:
        if not state.sketch_active and not state.rollback_active:
            entries.append(RadialItem(
                key=KEY_MOVE_TRIAD, label='Move',
                tooltip='Drag this solid with the triad'))
        entries.append(RadialItem(
            key=KEY_SKETCH_ON_PLANE, label='Sketch on plane',
            enabled=True,
            checked=state.sketch_on_plane_on,
            tooltip='Pick a plane or a flat face; Esc cancels'))
        entries.append(RadialItem(
            key=KEY_DRAG_SKETCH_DIMENSION, label='Drag dimension',
            enabled=state.draggable_sketch_dimension,
            checked=state.sketch_dimension_on,
            tooltip='' if state.draggable_sketch_dimension
                    else 'Open a sketch tab whose profile carries a length '
                         'or radius constraint'))
        entries.append(RadialItem(
            key=KEY_DRAG_FEATURE,
            label=f'Drag {state.draggable_parameter}'
                  if state.draggable_parameter else 'Drag depth',
            enabled=bool(state.draggable_parameter),
            checked=state.gizmo_on,
            tooltip='' if state.draggable_parameter else
                    'Select a feature with a length — an extrude, a cut, a '
                    'fillet, a chamfer or a linear pattern'))
    # Assembly-run only, and dropped in a part run for the same reason
    # Drag depth is dropped here: the gesture rewrites a mate the list
    # has selected, and a part run has no mates. The ring does not grow
    # a seventh direction — six stay six.
    if state.in_assembly and not on_a_target:
        if state.isolating:
            entries.insert(0, RadialItem(
                key=KEY_EXIT_ISOLATE, label='Exit Isolate',
                tooltip='Restore visibility from before Isolate'))
        entries.append(RadialItem(
            key=KEY_DRAG_MATE,
            label=f'Drag {state.draggable_mate}'
                  if state.draggable_mate else 'Drag mate',
            enabled=bool(state.draggable_mate),
            checked=state.gizmo_on,
            tooltip='' if state.draggable_mate else
                    'Select a distance mate in the assembly list first'))
    return entries
