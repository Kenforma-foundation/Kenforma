# D7 datum-letter MMC / LMC furniture (Wave 180)

**Status:** one furniture + FCF-cell / overlay leftover, not full D7.
**Seat:** 3 (Drawings).
**STATUS.md:** left for Planner.

## What shipped

The #1131 leftover sibling: authored `DatumReference.mmc=True` /
`lmc=True` now letters Y14.5 **datum-letter MMC** `Ⓜ` /
**LMC** `Ⓛ` in the FCF datum cell and on the 3D overlay
label. Mark-as-datum-MMC/LMC UI stays the chrome pairing —
this seat does not re-do that chrome.

`mmc=True` on a datum reference paints the MMC form:

* `Ⓜ` after the datum letter (`BⓂ`, ASCII `B(M)`)
* the same FCF cell / overlay box the letter already uses
* Modifier.MMC already letters this glyph; the flag does
  not double-letter when the modifier already carries that
  circled letter
* refused together with `lmc=True`
* refused with modifier LMC (and the LMC sibling with
  modifier MMC)

FCF-cell / overlay consume of the same flags:

* `NamedFace.tolerance(..., datum_mmc='B')` and
  `DatumReference('B', mmc=True)` letter `Ⓜ` in the
  datum cell (`|⊥|0.050|A|BⓂ|`, ASCII `|PERP|0.050|A|B(M)|`).
  Zone MMC stays in the zone cell (`0.050 Ⓜ`).
* `lmc=True` / `datum_lmc=` letters `Ⓛ` / `(L)` the
  same way.
* `FeatureControlFrame.of` / `frame_for_tolerance` pass
  that datum through — the same cell the sheet already
  draws.
* The 3D FCF overlay box sizes from the ASCII form
  (`B(M)` / `B(L)`), same as zone MMC `(M)`.
* `_semantic_three` includes the flags so a sheet frame
  that drops datum Ⓜ / Ⓛ is not a view of the
  declaration.
* Overlay labels use `DatumReference.as_text()` so a
  leftover (or an existing modifier) is not dropped
  (`POSITION 0.200 on Boss1.side_0 → A BⓂ C`).
* A plain datum letter without `mmc=` / `lmc=` stays
  unchanged.

`datum_mmc=` / `datum_lmc=` take a letter or a sequence
of letters already in `datums` / `composite_datums`.

Zone `mmc=True` / `lmc=True` stay #1123 (`Ⓜ` / `Ⓛ`
after the zone value). Diametral `⌀` stays #1131.
Mark-as-datum-MMC/LMC stays the UI chrome sibling.

The smallest honest author switch is
`DatumReference.mmc` / `DatumReference.lmc` plus
`NamedFace.tolerance(..., datum_mmc=)` /
`datum_lmc=` — the same note-composition seam zone
MMC used — plus the FCF-cell / overlay consume.

SI millimetre furniture; overlay still converts to metres at
paint time. `.present_at` keeps the author's letters; the
note still marks the declared faces, not a second
table.

## Why this leftover

Planner lock for Wave 180: D7 datum-letter MMC Ⓜ / LMC Ⓛ
furniture pairing Mark as datum MMC/LMC — first unused
honest sibling after diametral ⌀ (#1131). Envelope Ⓔ,
free state Ⓕ, projected Ⓟ, independency Ⓘ, tangent
plane Ⓣ, unequally disposed Ⓤ, the Ⓤ offset,
translation ▶, reference parentheses, the TED box,
derived Ⓓ, unit-basis UB, average AVG, zone MMC / LMC,
and diametral ⌀ already letter in the FCF cell / on the
sheet. Overlay circled-letter notes stay the D7 symbol
family. UI Mark-as-datum-MMC/LMC is the pairing chrome,
not this seat.

## What this is not

* Full D7
* A redo of Wave 179 #1131 (D7 diametral zone furniture)
* A redo of Wave 179 #1128 (Mark-as-diametral UI)
* A redo of Wave 178 #1123 (D7 zone MMC/LMC furniture)
* A redo of Wave 178 #1122 (Mark-as-MMC/LMC UI)
* A redo of Modifier.MMC / LMC on the existing
  `DatumReference.modifier` field (that glyph stays
  after the letter; this leftover is the boolean
  sibling after diametral)
* Mark-as-datum-MMC/LMC UI (chrome sibling; do not re-do)
* Binary DWG / ODA
* DualBrep / CADFS
* A Decision 9 change
