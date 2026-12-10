# Release notes

## Unreleased

- Drawing sheet scales: the LaTeX `% Sheet:` header now prints the same
  words as the title block for every numeric scale, so `2` reads `2:1`
  and `0.5` reads `1:2` (was `2` and `0.5`). A float16 / float32 scale
  reads as typed (`np.float32(0.1)` is `0.1`, not `0.10000000149011612`),
  and its stored ratio and printed words come from that one value
  (`np.float16(65504)` stores and prints `65500`).
- Angular dimensions now letter and draw the reflex sweep when `pos`
  lies outside the minor sector (for example rays at 0°/225° with
  `pos` in Q1 now read 225°).
- pythonocc-core pin is 8.0.1.2 (conda-forge wrapper patch on OCCT 8.0.1).
  Linux and Windows use the same wrapper; the OCCT kernel stays 8.0.1.
  `XCAFDoc_GeomTolerance` is still unwrapped. The occ-gate lock is a
  full re-solve (~90 packages); `occt-8.0.1-all_hbfeb9d6_201` is
  unchanged. The geometry `disk_cache` key includes `OCC.VERSION`, so
  every on-disk B-rep cache entry is invalidated once.
- Named views are Z-up. Old Y-up files now open lying on their back;
  there is no up-axis setting yet, and shipped examples are Z-up.
- Hole callouts now follow ASME Y14.5-2018 §1.6: millimetre whole numbers drop '.0' (⌀9), millimetre values under 1 keep their leading zero (⌀0.5), and inch values under 1 drop the leading zero (⌀.562). ISO sheets follow the millimetre rule.
- Named drawing views follow the FreeCAD/NX/Fusion Z-up convention
  (front looks from −Y). The ten in-repo sheets are converted in place.
- Exported circle sweeps now sit on their sketched path, where before
  they were offset by one tube radius. Kernel parameter hashes do not
  move. The `pipe_expansion_loop` example's exported STEP does: it
  moves by 30.16 mm onto that path.
- A circle drawn in the path's own plane is turned perpendicular to
  the spine and still exports a solid. A sweep that would export a
  solid with no volume is refused. A circle whose centre is more than
  1e-6 m from the spine wire is swept where it was sketched, with a
  warning.
- Fixes wrong output where a sketch with a circle plus other loops kept only the circle.
- `transparency_inner` now builds one valid solid; the vane roots overlap the hub wall instead of touching it.
- Fusing every copy of an additive circular or linear pattern in one boolean changes explorer face order against the previous build: on the lofted turbine proxy, 783 of 817 faces move and the volume shifts by 0.00148 mm³. Cut patterns of disjoint tools use one boolean when the tool AABBs miss.
- Adding `Part.vent` reserves the `vent_<N>` identifier pattern (for
  example `vent_1`). A user alias that was accepted before #4200 is
  now refused, the same house rule as `mounting_boss`.

## Known limitations

- Booleans: fuse/common results on some imported solids are not yet drop-checked for lost volume (#2995); Difference is guarded.
