# U8 — Visible-only and occlusion-aware picking

GPU approved the spec at `90ca2341` (PR comment 5846793882). UI has
no objection to the minimal placement named below. The code in this
change implements that spec.

Base: `main` `52521a08cb968fd7ba30966bd5b909aadceb5b7d`.

Rows (exact matrix names):

- Pick-buffer visible-only selection
- Occlusion-aware picks

## What already ships

Box-select is left-drag, window vs crossing, with Auto / Instances /
Faces on the viewport header and under View ▸ Box-select
(`kenforma/ui/box_filter.py`, `kenforma/ui/mainwindow.py`
`_setup_box_filter`, registry rows `box:Auto` / `box:Instances` /
`box:Faces` in `kenforma/ui/drawing_buckets.py`). Where the new
controls sit is the UI seat's call.

When an assembly pick pass can be read, the rubber-band keeps an
instance or named face only if that id wrote a pixel inside the
rectangle (`KenformaGLViewport._pick_visible_for_box` →
`kenforma.ui.box_select.hits(..., visible=PickVisible)`). Click and
box share `_read_pick_region`. A successful empty read is a miss, not
a fallback (`tests/test_ui_box_select.py::TestPickVisible`).

The pick pixel is RGBA8: instance id plus packed depth
(`kenforma/gpu/face_pick.py`). It has no spare bits for a cap flag.
Faces are resolved on the CPU from that depth. Edges are resolved the
same way, but only for a click (`pick_edge_at` →
`kenforma/gpu/edge_pick.py`, tolerance `DEFAULT_TOLERANCE_M`, 0.1 mm).
A box does not emit edges. There is no lasso.

#2599 binds the clip program for a pick
(`test_pick_with_a_clip_uses_the_clip_program`) and the pick hop stops
on a cap (`uClipEnabled != 0 && onSectionCap`). A click and a
buffer-backed box already follow the clipped image. This row adds the
no-buffer path and the rules below.

## Gaps against the row text

1. **AABB fallback still selects hidden geometry.** `hits(..., visible=None)`
   calls `drop_occluded`, which drops a target only when another
   same-kind screen AABB fully contains it. A peek that sticks out is
   kept. The fallback also ignores the clip plane. A part run never
   reads a buffer: `_read_pick_rect` returns None when
   `_assembly_instances` is empty.

2. **A click can select an occluded entity.** `pick_at` and
   `pick_face_at` fall through to `pick_instance_host` when the 1×1
   read is None. That is `pick_instance_along_ray`. The face result is
   tagged `reason='host aabb'`. That helper stays for orbit-select and
   the render benchmark. Selection stops calling it.

3. **A transparent housing disappears from a box.** The shade path and
   debug mode 4 composite below `0.999`. The pick hop walks through
   only while `alpha < 0.5`. One pick pixel holds one id, so raising
   the hop gate without a second pass would stop a box from ever
   containing the housing.

4. **Nothing in the selection UI says which rule is on.** There is no
   select-through control and no lasso. Placement waits on the UI seat.

## Acceptance

1. **Visible-only is the default for box and lasso.** Select through
   off. A body, face, or edge is kept only when it is visible inside
   the gesture, as W1 and E1 define. A peek covered at every pixel is
   absent. A hole keeps the back body when its id is in the buffer.
   **Test:** `tests/test_ui_box_select.py` — front body plus a
   sticking-out peek, buffer names only the front, peek absent for the
   rectangle and the lasso. The hole fixture keeps the back body.

2. **Select through is a selection-UI control, off by default.** UI
   places it. On, the gesture may also keep a body, face, or edge that
   passes the geometric test but wrote no pixel. Hidden instances
   (`visible` false, no part, or transparency ≤ 0) and inactive faces
   still drop. A click ignores the toggle. Select through never
   brings back clipped geometry (C2). **Test:** the peek fixture, flag
   off then on. A body entirely on the discarded side of the clip stays
   absent with the flag on.

3. **Lasso is a reachable gesture.** UI places the control. The stroke
   closes. Window vs crossing follows W1, with the polygon in place of
   the rectangle. The stroke is drawn on the 3D view. **Test:** a point
   inside the polygon hits and a point outside misses, both directions.

4. **W1 — window vs crossing under visible-only.** Crossing selects an
   entity with at least one visible pixel inside the rectangle (or
   inside the lasso polygon). Window requires the whole screen AABB
   inside the gesture and at least one visible pixel. A mostly hidden
   body that only pokes in is not window-selected. **Test:**
   `tests/test_ui_box_select.py` — one visible pixel inside a window
   that does not contain the AABB is a miss; the same pixel under a
   crossing drag is a hit; a window that contains the AABB and one
   visible pixel is a hit.

5. **E1 — edge visibility.** Candidate edges are the edges of bodies
   whose ids appear in the rectangle. A straight edge is sampled
   about every 2 px. A curved edge is `curve.Value(u)` at each
   sample, with the count chosen so the projected spacing is about
   2 px and at least 8 samples — not 8 chords. Each sample's eye
   distance is that 3-D point dotted onto its pixel ray. The pixel
   index is `floor` (pixel `i` spans `[i, i+1)`); `round` misses the
   right and top outline of every body. The test searches the 3×3
   neighbourhood. A neighbour passes when it holds the owner id and
   `buffer_t >= sample_t - eps`, with
   `eps = max(along_ray_tolerance_m, 2 * pixel_m)` and
   `pixel_m(t) = 2 * t * tan(fov/2) / fb_h`. A two-sided 0.1 mm
   window misses a tilted face. A cap pixel adds nothing. A sample
   on the discarded side of the clip plane is skipped. The edge is
   kept only when at least one sample passes. The tolerance inside
   `eps` is `along_ray_tolerance_m`: `max(DEFAULT_TOLERANCE_M, one
   packed-depth step)`. The step is `pick_depth_scale / 65535` on
   the 16-bit pack and `/ 255` on the 8-bit pack — the same step C1
   uses. Crossing needs at least one visible sample in the
   rectangle or lasso. Window needs the whole projected edge box
   inside and at least one visible sample. An edge with no visible
   sample is absent. A test-row straight `(p0, p1)` with an
   endpoint behind the eye returns an empty chain and the edge is
   dropped. That row shape is not live. The live path is the
   `curve.Value` points, and a point that does not project is
   skipped. The live screen box is the projected `Bnd_Box`.
   Any corner behind the eye makes `screen_box_known` false: window
   drops the edge, crossing still keeps a buffer-named edge.
   **Test:** `tests/test_gpu_face_pick.py` rasterises a depth buffer
   from the face plane (not an exact-pixel stub). A 45-degree plate
   keeps all four outline edges that are showing; an occluder drops
   the hidden edge; a circular edge is kept. The cap test stays. A
   stubbed buffer still drops a hidden edge and keeps a visible edge
   the deduped hits miss.

6. **A click never selects an occluded entity. F1.** A click uses the
   pick buffer only. A failed read is a miss (`instance_index=-1`),
   logged once at debug level. With `_error` set, the result is a miss
   and nothing raises. It does not call `pick_instance_host`.
   **Test:** `tests/test_gpu_face_pick.py` — a failed read, with an
   AABB the ray would hit, is a miss rather than `reason='host aabb'`,
   and the debug log fires once.

7. **The AABB fallback cannot return a hidden face.** When no buffer
   was read, a farther target is dropped only when a closer same-kind
   target's screen box contains it and the depths do not overlap.
   Overlap is not enough: a large plate behind a small bolt stays
   selectable. A peek that sticks out stays. A buffer read, including
   an empty one, still wins. A part run reads the pick buffer too.
   **C2:** a target whose world AABB lies entirely on the discarded
   side of the clip drops; a target that straddles the plane stays.
   Select through does not override that drop.
   **Test:** `tests/test_ui_box_select.py` — `test_a_peek_stays`; a
   fully contained back box drops; a fully discarded AABB is absent
   and a straddling AABB stays, with select-through on and off.

8. **T1 — transparent bodies stay selectable.** The click keeps today's
   rule: the first opaque surface behind wins, and the transparent
   body wins when nothing is behind it (the `t_next < 0` break). Box
   and lasso, on release, and only when the scene has a transparent
   instance, union a second pick pass that treats those bodies as
   opaque. One pixel still holds one id; the union is what makes the
   housing selectable. Second-pass ids are resolved from the second
   pass's own depth (N2). A housing id is not paired with the surface
   the first pass saw behind it. **Test:** `tests/test_gpu_face_pick.py`
   — an alpha 0.8 housing over an opaque part, click returns the part;
   click with nothing behind returns the housing; the box over both
   selects both; the housing depth is the second pass's.

9. **T2 — one threshold.** Shade composite, debug mode 4, and the pick
   hop share one GLSL constant whose value is the current `0.999`
   literal. The    hop stops treating `0.5` as opaque. Alpha `0.999` and `1.0` stay
   opaque (N4): the click does not walk through. **Test:** the same
   click and second-pass behaviour at alpha 0.5, 0.8, and 0.998, and
   the boundary at 0.999 and 1.0.

10. **C1 — a cap pixel names only its body.** No face and no edge come
    from a cap point. The CPU detects it: the reconstructed pick point
    lies on the clip plane within one packed-depth step
    (`pick_depth_scale / 65535` on the 16-bit depth pack, `/ 255` when
    the 24-bit id pack leaves 8 bits of depth). That step is
    `packed_depth_step_m`, and the compare is `along_ray_matches` —
    the helper E1 calls. On the 8-bit pack a face within one step of
    the plane reads as a cap (N3). The 8-bit pack is only used above
    65534 instances, and the exact fix is a shader-written cap bit on
    a 32-bit pick buffer, left as a named GPU follow-up. In Faces
    mode, cap pixels add no face. **Test:** `tests/test_gl_section_display.py` — a cap point
    names the body and returns no face and no edge; a point off the
    plane still resolves a face. `tests/test_gpu_face_pick.py` — half
    an 8-bit step matches on the 8-bit pack and not on the 16-bit pack.

11. **Section-clipped views follow the clipped image.** A click or a
    visible-only gesture on the discarded side does not select the
    removed solid. Item 8 of the first spec, narrowing decision
    2026-09-13 for selection only, stands with C1 and C2. The clip
    program #2599 already binds stays the gate.
    `test_pick_with_a_clip_uses_the_clip_program` stays green.

12. **R1 — full-resolution read.** Box and lasso read the band at
    framebuffer resolution, in device pixels. A downscaled pass is not
    used. Lasso reads the polygon's bounding rectangle and masks it on
    the CPU. The lasso y correction lives in `lasso_device_mask`:
    a device-pixel centre maps as `widget_h - (py + 0.5) / dpr`, with
    no extra widget pixel. The shared
    `kenforma.gpu.projection.gl_pixel_from_widget` stays exactly as
    #2602 wrote it, `(height - py - 1) * dpr + 0.5`. Do not move the
    lasso correction into that helper. **Test:** device pixel ratio 2
    — a widget-pixel polygon maps onto the device-pixel mask, the top
    and bottom rows stay inside, and a thin part that occupies one
    device pixel inside the band is kept.

13. **L1 — local latency, unscored.** On `examples/starfighter.kenforma`,
    report a 1×1 click read and a full-viewport box read. Each figure
    is the median of 10 after one warm-up. The full-viewport read is a
    full-resolution march of the pick shader. Also a full-viewport
    read on a scene with a transparent body
    (`examples/transparency_demo.kenforma`), so the T1 second pass is
    in the figure (N1). Local only. It does not move "Pick performance
    at scale" and it is not a Lead MEASURED card. **Test:**
    `scripts/measure_pick_latency.py` prints the numbers. No budget
    assertion. If the machine has no GL context the script says so
    and exits 0.

## P1 — shade parity

Behaviour changes in `kenforma/ui/gl/shaders.py` stay inside the
`uPickMode > 0` block, so shaded frames are byte-identical. The only
edits outside that block are the shared threshold constant and the
two existing `alpha < 0.999` sites (the shade composite and debug
mode 4) pointing at it. `marchThroughTransparent` is not rewritten.
Parity is a frame compare, not a diff of shader source (N5).
`test_unclipped_fit_frame_matches_mains_shader` and the section and
slab suites stay green.

#2602 (`15f1cc2b`) closed without merging. It does not land on
main, so this branch is not rebased onto it. Camera, sketch, and
undo work from that branch is under review in #2658, #2659, and
#2660. This branch does not touch `kenforma/gpu/projection.py` or
`kenforma/ui/gl/camera.py`, and `gl_pixel_from_widget` stays as it
is. `screen_up` stays with those later units.

## Hands off

Accepted, and unchanged:

- #1826 `docs/gpu-1m-namedyamamotoclip-polish-2026-09-21.md`
- #1877 `docs/gpu-dense-castle-dice-tower-2026-09-22.md`,
  `kenforma/gpu/dense_castle_dice.py`, `scripts/run_render_benchmark.py`,
  `tests/test_gpu_dense_castle_dice_tower.py`
- the named-clip pads in `kenforma/gpu/live_tlas.py`
- `pick_instance_along_ray` kept for orbit-select and the benchmark
- no `kenforma/bvh.py` change

## UI placement

UI owns placement and had no objection to this minimal set. Flag for
the UI seat:

- Header bar: Edges joins the exclusive Auto / Instances / Faces
  group. Select through and Lasso are separate checks, off by default.
  The bar label matches the menu. View ▸ Box-select mirrors that,
  with a separator before the checks.
- Registry rows `box:Edges`, `box:Select through`, `box:Lasso`.
- A single edge from a gesture sets `_selected_edge_identifier` and
  clears `_selected_face_identifier`. Several edges are a status line
  and leave the edge handle empty. Fillet and Chamfer then refuse.
  They do not go through `apply_box`.
- Live edge window uses the projected `Bnd_Box` of the edge. A window
  over half of a long edge keeps nothing. A window around the whole
  box keeps it. Crossing over half keeps a buffer-named edge. A
  C-shaped lasso keeps an edge whose box sits inside the stroke. A
  corner behind the eye leaves the box unproven.
- On the 8-bit pack, a face within one packed-depth step of the clip
  plane reads as a cap: the body, no face, no edge. That pack is only
  used above 65534 instances. The exact fix is a shader-written cap
  bit on a 32-bit pick buffer, left as a named GPU follow-up.

## Implementation

GPU-owned:

- `kenforma/ui/gl/shaders.py` — as P1 and T2. Second pass is a uniform
  inside the pick block that treats alpha below the shared constant as
  opaque. Cap break stays.
- `kenforma/ui/gl/viewport.py` — part-run readback; failed read is a
  miss plus one debug log; box and lasso read the band at device-pixel
  resolution; one numpy lasso mask, built once and reused; second pass
  on release only when a transparent instance exists; cap test on the
  CPU before face or edge resolve; edge samples against the full
  buffer with floor, a 3×3 neighbourhood, and `curve.Value` on
  curved edges. `pick_instance_along_ray` is not called from selection.

UI seam, the minimal placement UI did not object to:

- `kenforma/ui/box_select.py` — W1, E1, C2, select-through, lasso
  polygon, bounded fallback. The shared along-ray helper lives in
  `kenforma/gpu/face_pick.py`; both the cap test and the edge sample
  test call it.
- `box_filter.py`, `ui/viewport.py`, `mainwindow.py`, and
  `drawing_buckets.py` rows `box:Edges`, `box:Select through`,
  `box:Lasso`.

Phase 2 verification, per the revised CI rule: plain tier head vs
base, `tests/test_helper_call_arity.py`, and ruff. No wait on
GitHub-hosted runs. Lead adds the laptop proof. Merge only by Lead.

## No-buffer fallback

GPU ruled at comment 5847497321 that the overlap form of `occludes()`
was not intended. Containment is restored. A farther body drops only
when a closer same-kind screen box contains it. A peek that sticks
out stays, including a large plate behind a small bolt.
`test_a_peek_stays` covers it.
