# STEP Export Round 1 — NX Validation Checklist

This checklist walks through 8 representative parts exported via
`scripts/generate_step_round1.py` and identifies what to verify in
NX (or SolidWorks/Inventor — any STEP AP203/AP214-compliant reader).
The goal is to surface STEP-emitter defects against a real CAD kernel
before the next round of standards-method work depends on the export
path.

## Prerequisites

```bash
# Install pythonocc-core in your kenforma environment
conda install -c conda-forge pythonocc-core

# Generate the STEP files
cd ~/Documents/Projects/kenforma         # your local checkout
python scripts/generate_step_round1.py
```

The generator writes `.step` files to `step_round1_output/` and prints
a per-file diagnostic banner so any export-side failures surface before
you open NX.

## How to use this checklist

For each part below:

1. Open the listed `.step` file in NX.
2. Work through the **Verify** list — these are the per-part checks.
3. Mark each item ✓ (pass) / ⨯ (fail) / ⚠ (concerning but not blocking).
4. For any ⨯ or ⚠, jot a one-line note about what you saw — file/face
   coordinates, dimension mismatch, missing tag, etc. These become the
   STEP Round 2 work items.

The **Common to every export** section below contains checks that apply
to all 8 parts; do those once at the start.

---

## Common to every export

These hold for every kenforma STEP regardless of feature set:

- [ ] **Units.** Header reports SI metres. NX import should auto-detect
      and the model tree should show dimensions in mm (or whatever your
      NX session default is) after scaling from m. A dimension that
      should be 4" reads as 101.6 mm.
- [ ] **Orientation.** Z-axis is up. XY plane is the ground plane.
      Parts that have a "bottom" face (flanges, plates, brackets)
      should rest on XY.
- [ ] **Classification metadata.** STEP header includes the
      classification string ('UNCONTROLLED' or 'ITAR CONTROLLED'). NX
      may not surface this in the UI; check the raw `.step` text:
      ```
      grep -i 'classification\|UNCONTROLLED\|ITAR' step_round1_output/<name>.step
      ```
- [ ] **Author/description.** STEP `HEADER` block contains the file
      description and author from the .kenforma file's comment block.
- [ ] **B-rep validity.** Run NX's "Examine Geometry" tool on each
      imported part. Expected: no errors, no self-intersections, no
      faces with non-manifold edges, no zero-area faces.
- [ ] **Single solid body.** Each non-assembly export should produce
      exactly one body in NX's Part Navigator. Multiple disconnected
      bodies indicate a boolean-fuse defect.

---

## 1. `bracket.kenforma` — flat extrude + hole pattern

**File:** `step_round1_output/bracket.step`
**Coverage:** simplest case — single XY extrude with a `pattern_linear`
of `cut_extrude` bolt holes. If this fails, the basic extrude→STEP
path is broken.

**Verify:**

- [ ] Outer outline is a 6.0" × 4.0" rectangle (152.4 × 101.6 mm).
- [ ] Thickness is 0.25" (6.35 mm).
- [ ] Four through-holes of diameter 0.375" (9.525 mm), positioned
      in a 4-instance linear pattern along +X.
- [ ] Each hole pierces all the way through — no cosmetic dimples.
      (This is the cut-overshoot rule applied; failure here means
      the depth field was lost in translation.)
- [ ] Hole circumferences are circular, not faceted. (Kenforma's SDF
      renders circles as smooth circles via signed distance; the STEP
      emitter should produce a proper `CYLINDRICAL_SURFACE` rather
      than a tessellated approximation.)

---

## 2. `pipe_reducer.kenforma` — sweep frustums + through-bore

**File:** `step_round1_output/pipe_reducer.step`
**Coverage:** the only multi-`sweep` part in the set. Three frustum
stages with a through-bore. Tests `sweep` + `cut_sweep` STEP emission.

**Verify:**

- [ ] Three distinct frustum stages stacked along +Z, total length
      ~5.5" (139.7 mm).
- [ ] Each stage has both an outer cone (sweep) and an inner cone
      (cut_sweep) — confirming the cut_sweep STEP path produces a
      proper hollow.
- [ ] Bore is continuous from top to bottom (no plugs at the
      stage transitions).
- [ ] Outer cone surfaces should be `CONICAL_SURFACE` entities, not
      tessellated triangles.

---

## 3. `coffee_mug.kenforma` — mixed feature types

**File:** `step_round1_output/coffee_mug.step`
**Coverage:** the most feature-diverse single-part test. Outer body
revolve, handle extrude on YZ offset plane, interior cut_revolve,
finger hole cut_extrude. If a feature type's STEP path is broken,
this is where it'll show up first.

**Verify:**

- [ ] Hollow interior is open from the top (the cut_revolve cleared
      through). If the inside is solid, the cut_revolve depth wasn't
      converted correctly to OCC's coordinate frame.
- [ ] Handle is attached to the outer body (single connected solid),
      not floating.
- [ ] Finger hole pierces all the way through the handle —
      no cosmetic dimples on either face.
- [ ] Outer surface is one `SURFACE_OF_REVOLUTION`; the SDF renders
      it as a tapered cup (R=1.5" at base, R=1.75" at rim).
- [ ] Wall thickness on the body is 0.20" (5.08 mm) measured between
      outer and inner surfaces.

---

## 4. `b165_flange.kenforma` — ASME B16.5 RF flange

**File:** `step_round1_output/b165_flange.step`
**Coverage:** the most common standards method. Produces disc + hub +
central bore + bolt-circle pattern + raised face. Tests the chained
`flange()` macro through OCC.

**Verify:**

- [ ] Outer diameter matches the B16.5 table for the chosen NPS
      (look at the source for the size; e.g. NPS 4 / Class 150 →
      OD = 9.00" = 228.6 mm; check the bbox in the generator output
      to confirm).
- [ ] Disc thickness, hub length, bore diameter all match B16.5.
      Reference card: https://b16-flanges.com (or your ASME copy).
- [ ] Bolt holes pierce the disc but NOT the raised face (the raised
      face sits on top of the disc; bolts go around it).
- [ ] Raised face is a thin disc of diameter K (smaller than OD) with
      a height f (~0.06" / 1.6 mm) above the disc front face.
- [ ] Bolt-hole pattern: correct count (4 for NPS 1; 8 for NPS 4;
      12 for NPS 8) on a bolt-circle diameter from the B16.5 table.
- [ ] Flange-spec metadata in the STEP file (`grep flange_class
      step_round1_output/b165_flange.step` should find the entry).

---

## 5. `b165_rtj_flange.kenforma` — RTJ groove

**File:** `step_round1_output/b165_rtj_flange.step`
**Coverage:** RTJ variant. The key validation is the ring groove
geometry and the auto-selected ring number metadata.

**Verify:**

- [ ] All the RF checks from #4 apply (OD, thickness, bore, bolt
      pattern).
- [ ] Front face shows a circular raised portion of diameter K (the
      RTJ raised area, smaller than the standard RF raised area) with
      a machined groove cut into it. The groove cross-section is
      rectangular in kenforma v1 (the standard's 23° slopes are
      flagged as a limitation — see kenforma-author skill).
- [ ] The groove dimensions (pitch diameter P, width F, depth E,
      bottom radius R) match the B16.20 ring chart for the
      auto-selected ring. The ring number is recorded in the STEP
      metadata: `grep flange_rtj_ring step_round1_output/b165_rtj_flange.step`
- [ ] No bolt holes pierce the raised area where the ring sits.

---

## 6. `tapped_flange.kenforma` — cosmetic-thread metadata

**File:** `step_round1_output/tapped_flange.step`
**Coverage:** the only metadata-only feature in this set. Tapped holes
should render as tap-drill bores in NX (the geometric thread isn't
modelled) but with **cosmetic-thread annotations** that NX can pick
up from the STEP face tagging.

**Verify:**

- [ ] Four tapped holes through the flange, all M8x1.25.
- [ ] Each hole's geometric diameter equals the **tap drill** size,
      not the major diameter. M8x1.25 tap drill is ~6.8 mm
      (Ø6.8 mm bore).
- [ ] NX's "Thread Detail" tool (or equivalent) recognizes each bore
      as a cosmetic thread and displays the M8x1.25 callout. (This
      is the key validation: it confirms STEP `cosmetic_thread`
      metadata is being emitted correctly.)
- [ ] If NX does NOT show cosmetic threads automatically, check the
      raw STEP for `thread_spec` annotations:
      ```
      grep -c 'thread_spec\|M8x1.25' step_round1_output/tapped_flange.step
      ```
      Expected count: 4 (one per hole) or higher.

---

## 7. `sae_manifold.kenforma` — hydraulic port

**File:** `step_round1_output/sae_manifold.step`
**Coverage:** SAE J1926 straight-thread o-ring boss port. Three
geometric features compose into one port: counterbore at entry,
threaded section (cosmetic), tap-drill bore below threads.

**Verify:**

- [ ] At the top face, a single circular counterbore is visible.
      Counterbore diameter matches the J1926 chart for the chosen
      dash size (the source uses `SAE-08` → Ø0.875" = 22.225 mm).
- [ ] Below the counterbore, a smaller-diameter threaded section.
      In NX, this should display as a single bore with a cosmetic
      thread spanning the threaded length.
- [ ] Below the threads, the bore continues at the tap-drill diameter
      down to the bottom of the manifold block.
- [ ] Port-spec metadata: `grep port_spec step_round1_output/sae_manifold.step`
      should find the SAE-08 entry.
- [ ] Bonus check: NX should recognize the port as a "tapped hole"
      with the appropriate thread spec. If not, the port_thread_spec
      tag may not be propagating to the STEP face annotation correctly.

---

## 8. `oring_endcap.kenforma` — AS568 face seal

**File:** `step_round1_output/oring_endcap.step`
**Coverage:** AS568 face seal o-ring groove cut into the front face
of a revolved endcap. The groove dimensions come from the Parker
O-Ring Handbook.

**Verify:**

- [ ] Endcap is a short cylinder (1.0" radius, 0.5" thick).
- [ ] Front face has a circular trough cut into it — the o-ring
      groove. The groove is bounded by an outer and inner cylinder.
- [ ] Groove dimensions (depth, width) match the AS568 table for the
      chosen spec (the source uses AS568-214 → CS = 0.139",
      groove depth ≈ 0.105", groove width ≈ 0.183").
- [ ] Groove ID = AS568-214 ID (0.984"); groove OD = ID + 2*CS (1.262").
- [ ] AS568 metadata in the STEP:
      `grep oring_spec step_round1_output/oring_endcap.step`
- [ ] NX's hole-feature recognition should treat the groove as a
      circular groove with rectangular cross-section. Edge radii are
      flagged as not modelled in kenforma v1; check that the corners
      are crisp rectangular (vs. spuriously rounded).

---

## Defect reporting

For each finding, capture:

1. **Part name** (e.g. `tapped_flange.kenforma`)
2. **What you expected** (from the checklist or B16.5 table)
3. **What NX showed** (dimension, face count, missing tag, etc.)
4. **Screenshot** if a visual defect (face orientation, missing
   geometry, B-rep error)
5. **Raw STEP grep output** for metadata-related defects

These become STEP Round 2 work items. Send the findings back to the
audit conversation (or open issues in the kenforma repo) and the next
session will prioritize fixes.

## Known limitations going into Round 1

These are already documented in the kenforma-author skill and don't
count as defects — they're things NX will display "wrong" by design:

- **Threads are cosmetic only.** Tapped holes render as tap-drill
  bores with cosmetic-thread metadata. NX/SolidWorks should pick up
  the metadata; helical thread geometry isn't modelled.
- **Hex heads are cylinders.** `head='hex'` in `thread_bolt()` renders
  as a cylinder at across-corners radius. Not faithful hex flats.
- **`blind=True` ignored in viewport, recorded in metadata.** All
  cut_extrudes render as through-cuts in kenforma's viewport. NX
  should respect the depth from the STEP.
- **Entry chamfers are tagged, not modelled.** Same metadata-only
  pattern.
- **RTJ groove walls are vertical** (the standard 23° slope is a v2
  item). Pitch diameter / width / depth / bottom radius are correct.
- **O-ring groove corners are sharp.** Edge radii from the Parker
  table are recorded in metadata for downstream cosmetic display.
- **Counterbore corner radius not modelled** for SAE ports.

If NX shows any of the above as "wrong," that's expected; flag it only
if the metadata isn't surfacing in the STEP file at all.
