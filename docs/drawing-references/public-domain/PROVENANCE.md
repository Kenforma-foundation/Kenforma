# Public-domain reference sheets

Retrieved 2026-09-26. These pages are not in the repository. Decision 2
(DIY, locked 2026-09-20) keeps the manifest and the opt-in fetch
permanently. The manifest in `../measurements.yaml` records the URL,
SHA-256, licence and retrieval date, and
`scripts/fetch_drawing_references.py` downloads
them into `.cache/drawing-references/`. The source record is a US
government work offered for public use, and no proprietary legend was
recovered from the file. A scan whose text layer is empty is still
that government file; it is not a claim that every stamp on the paper
was readable.

`sha256` in the manifest is the downloaded source file.
`scripts/fetch_drawing_references.py` checks that hash before
`qpdf --pages` writes the extract. The extract is derived: it was
not cropped, annotated, or resized, and it is not the hashed file.
The military-standard PDFs are the files EverySpec serves, copied whole.

| File | What it is | Source |
| --- | --- | --- |
| `cc-102.pdf` | NASA CR, catalyst-bed assembly, report PDF page 26 | https://ntrs.nasa.gov/api/citations/19760024821/downloads/19760024821.pdf |
| `cc-105.pdf` | Washers, report PDF page 33 | same NTRS PDF |
| `cc-121.pdf` | Threaded flange, report PDF page 73 | same NTRS PDF |
| `cc-129.pdf` | Cover panels, report PDF page 89 | same NTRS PDF |
| `cc-132.pdf` | Vacuum duct weldment, report PDF page 95 | same NTRS PDF |
| `cc-135.pdf` | Bracket, report PDF page 101 | same NTRS PDF |
| `gsfc-fig34.pdf` | GSFC-X-673-64-1F Figure 34, manual page 92 | https://s3vi.ndc.nasa.gov/ssri-kb/static/resources/NASA%20GSFC-X-673-64-1F.pdf |
| `mil-std-100g-fig200.pdf` | MIL-STD-100G Figures 200-1a and 200-1b, PDF pages 42–43 | https://ibiblio.org/apollo/Documents/assist.dla.mil/MIL_STD_100G.pdf |
| `larc-hub-p13.pdf` | LD-1168486 rB, Hub and Bushing Hardware. Four turned parts. PDF page 13 | https://ntrs.nasa.gov/api/citations/19990063541/downloads/19990063541.pdf |
| `larc-endcap-p25.pdf` | LC-1168499, End Cap Bearing and Lock Bracket. Revolved section and title block. PDF page 25 | same PDF |
| `larc-barrel.pdf` | Page 1 is 1284813 rA, CTA8.2B barrel trim (flat GD&T). Page 2 is 1284814 rA, the barrel assembly and BOM. PDF pages 61–62 | https://ntrs.nasa.gov/api/citations/20210024081/downloads/NASA-TM-20210024081.pdf |
| `ms20392f.pdf` | MS20392F clevis pin, the EverySpec PDF | https://everyspec.com/MS-Specs/MS2/MS20000-MS20999/download.php?spec=MS20392F.007616.PDF |
| `ms35338l.pdf` | MS35338L lock washer, the EverySpec PDF | https://everyspec.com/MS-Specs/MS3/MS35000-MS35999/download.php?spec=MS35338L.034227.pdf |

NTRS records used here carry the copyright field "Work of the US Gov.
Public Use Permitted." GSFC-X-673-64-1F and MIL-STD-100G are US
government standards. MS20392F and MS35338L are US military standards;
the text layer does not contain the word "proprietary".

These scans are reduced onto the report page. Their page box is not
the original sheet, so they are not in the millimetre bands. See
`../measurements.yaml`.
