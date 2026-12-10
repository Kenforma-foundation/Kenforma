# Professional drawing rubric

This rubric scores lettering height and line weight only. Those numbers
are read at run time from `kenforma/drawing/layout/lead_rulings.py`
(zone letters 3 mm, drawing number and title 5 mm on A/B/C and 6 mm on
D/E, visible lines 0.6 mm, thin lines 0.3 mm, no third weight). The
test imports that module. It does not re-declare the constants, and it
does not xfail a shipped sheet that misses one.

The System76 template and the Aleph Objects template are reference
samples, not normative. Their origin is
[`docs/drawing-references/measurements.yaml`](drawing-references/measurements.yaml)
and the attribution next to it. Measured deviations from the Lead
table are information. They are not votes and they are not failures.
Structural rows (view gap, dimension offset, sheet fraction, GD&T
frame height) are not in this rubric.

Third-party sheets are not in the repository. Decision 2 (DIY, locked
2026-09-20) keeps `measurements.yaml` and the opt-in fetch permanently.
The YAML records each file’s URL, SHA-256, licence and retrieval date.
`scripts/fetch_drawing_references.py` downloads them into the gitignored
cache `.cache/drawing-references/` and checks the hash. A test that
needs a cached file skips, with that reason, when the cache is empty.

The Launch chassis drawings `keyalu-001001.pdf`, `pn-000164.pdf` and
`pn-000338.pdf` are GPL-3, from that repository’s `LICENSE.md`, and are
listed under `gpl-3/` in the manifest. The other System76 and Aleph
sheets in the manifest are CC BY-SA, under `cc-by-sa/`.

## The only committed PDF

[`coffee_mug_b.pdf`](drawing-references/coffee_mug_b.pdf) is
produced by `scripts/render_coffee_mug_reference.py` from the
drawings-quality head named in
[`PROVENANCE.md`](drawing-references/PROVENANCE.md). MediaBox
1224 × 792 pt (17 × 11 in). The sheet is ANSI B at 1:2, the scale the
views are drawn at. It carries the views, the dimensions, the ISO
2768-m tolerance line, and the sample organisation. It has no cutting
plane and no section caption.

Command:

```
python3 scripts/render_coffee_mug_reference.py
```

## What was measured

High-confidence numbers come from vector PDFs whose page box is the
sheet. Capital height is the ink of all-caps text at 400 dpi, not the
PDF font em. On KEYALU-001001 a zone letter’s ink is 2.51 mm and the
font em is 3.49 mm. Uncertainty is ±0.07 mm. Line weight is the PDF
stroke width, ±0.02 mm.

Eight System76 drawings share one template. Continuation sheets of the
same drawing are recorded and are not a second sample. Reduced NASA,
MIL-STD, GSFC, and MS scans are not in these figures: the page box is
the report page, not the original sheet.

## Deviations from the Lead table

Information only. The Lead table is not retuned from these samples.

| Lead rule | These samples |
| --- | --- |
| Zone letters and numbers at least 3 mm | Ink 2.22–2.51 mm |
| Values at least 2.5 mm on A/B | Aleph ANSI A dimension ink is 2.22 mm. System76 A3 dimension ink is 3.49–4.70 mm |
| Drawing number and title at least 5 mm on A/B/C | Ink 3.43–4.70 mm on A3 and ANSI A |
| Notes at the 3 mm zone floor | General-note ink 1.78–2.38 mm |
| Visible and outline 0.6 mm | 0.50–0.51 mm |
| Thin 0.3 mm | 0.18–0.25 mm |
| Two weights only | A third width, 0.35–0.36 mm, is on both templates and is uncommon |

Labels at 2.03 mm on the System76 template sit on the Lead 2.0 mm
label floor. The Aleph labels at 1.84 mm are below it.

## Shipped sheets

Scored from the SVG the backends emit, against `lead_rulings.py`.
Capital height is `font-size × 0.731`. Zone notes are 3 mm. Drawing
number sits on the identifying floor (5 mm on these B and C sheets).
`coffee_mug` is the defining sheet: its title also holds that floor.
Other shipped titles may shrink under the title-block fit path.
Format strokes are 0.6 mm and 0.3 mm.

## Dropped

- DOD-STD-100D figures. The scout described the scans as poor, and a
  poor scan cannot support a millimetre height.
- MS24665F cotter pin. A second tabulated turned pin beside MS20392F.
- The LulzBot nozzle image. OCR read "CC BY-SA" and not the version.
  The link is in the YAML.
- The CERN White Rabbit front panel. CERN-OHL v1.2 is not an approved
  image licence. Link only.
- HAER La Esperanza sheet 2. Not retrieved, so not measured.
- The Aeroflex SXI package. It carries a proprietary legend. Not
  committed, and not copied.
- NIST FTC-06 and FTC-08. Each sheet is one 3D view with no title
  block. Links only. Frame height was not measured, and this rubric
  does not score GD&T.
