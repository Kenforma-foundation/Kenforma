# Box-select

Status: shipped on left-drag. Author: seat 5 (UI). `RIGHT_HOLD_MS`
stays 250; this does not reopen decision 3b.

Left-drag was freed by middle-orbit (#471 / decision 3a). A click is
still a click — the 7 px tolerance is unchanged. Past that, the drag
is a rubber-band, not an orbit and not a pan. Middle-drag still
orbits; right-drag still pans after the press/hold/drag split.

## What is selected

Kenforma's picking model is face-first on a click
(`FaceSelection`, parent instance tinted). The box-select filter bar
picks instance-grab vs face-filter without first selecting an
instance. Auto is the default (#533):

| Chrome | Scene | What the box grabs | Test |
|---|---|---|---|
| **Auto** | Assembly, zero or many instances selected | instances | projected world AABB |
| **Auto** | Assembly, exactly one instance already selected | that instance's named faces | projected face extent |
| **Instances** | Assembly | instances | projected world AABB |
| **Faces** | Assembly | named faces of every instance | projected face extent |
| (any) | **Part run** (one body, no instances) | named faces | projected face extent |

**Window** (drag left-to-right): the object's screen box must sit
entirely inside the rectangle. **Crossing** (drag right-to-left): it
need only intersect. That is NX / SolidWorks. A named face is its
projected extent — the creating feature's box flattened onto the
face — so a crossing drag that clips a large face without covering
its origin still grabs it, and a window that does not contain the
whole extent misses it. A face whose extent cannot be formed is
still a point at the frame origin. The band is solid for a window
and dashed for crossing.

Ctrl+box unions; a plain box replaces. An empty box clears, like a
click on empty space, unless Ctrl is held. Esc clears faces and
instances together. Mate mode ignores the box: that gesture is two
aimed clicks, and a rectangle must not dump a list into the session.

A box of many hits is **one gesture** (FreeCAD-style coalesce). The
status line updates once, and chrome undo records one `selection`
step, on mouse-up — not one message or one undo per object that
landed in the rectangle. Filter-bar Auto still keys off the count
written after that single apply. Viewport-focus Ctrl+Z stays on the
Part; chrome-focus Ctrl+Z rewinds the box.

The 3D view still emphasises the **latest** face or instance with
single-select chrome when the list is one. Two or more switch to a
**multi-tint**: every selected instance (or every parent of a
selected face) is marked with a softer sibling of the user's
selection tint (decision 3c). Hover stays the stored highlight tint.
The latest face of a multi-face box uses that multi colour rather
than the solid single-select fill, so a box of many faces does not
read as one primary click. The shader list holds 32 instance
indices; extras stay selected and the status line still carries the
real count.

The filter is chrome, not a program edit: switching Auto / Instances
/ Faces does not touch the file or the undo stack.

## Hidden and occluded

Projected AABBs include everything in the frustum, including what
the 3-D view is not showing. Hidden instances and inactive faces
are dropped from the target list before the rectangle, using what
the viewport already knows:

| Rule | Dropped when | How the viewport already knows |
|---|---|---|
| **Hidden instance** | no part, `visible` is False, or `transparency` ≤ 0 | `_assembly_instances` / `PartInstance.set_transparency` (0 is a hidden shell). Instance hide is not a tree eye yet; `visible` is the hook. |
| **Hidden face** | not ACTIVE (suppressed or consumed) | `named_faces()` / `FaceNotActiveError` — the same set a click names |

What is *on screen* prefers the pick-buffer the click already
uses — instance id in red/alpha, ray depth in green/blue — read
back over the rubber-band rather than one pixel:

| Form | Kept when | Used when |
|---|---|---|
| **Pick-buffer** | that instance or named face wrote at least one pixel inside the rectangle | an assembly pick pass can be read (`_read_pick_rect`) |
| **AABB fallback** | no same-kind target's screen AABB contains this one while sitting entirely in front | no pick pass (part run, no GL, readback failed) |

A peek that is still covered at every pixel drops. A part that
shows through a hole stays, even if its projected AABB sits
inside a closer one. Window vs crossing is still the projected
extent — the buffer answers visibility, not the NX/SW test.
Sketch-eye `FeatureNode.visible` is an overlay and does not hide
a solid. The AABB form is what the cloud tier asserts when no
buffer is supplied; the pick-visible set is asserted the same
way from decoded RGBA.

## Multi-tint

Decision 3c named two settings — selection and highlight. A box that
grabbed many instances does not invent a third picker. The multi
colours are derived from the stored selection tint (and the GPU
part tint), so a house-style selection colour still owns the box.

| Selection | Look |
|---|---|
| **One** face or instance | today's single-select chrome (`uSelFaceColor` / `uSelPartColor`) |
| **Two or more** instances | every listed instance, derived multi-part tint |
| **Two or more** faces | parent instances multi-tinted; latest face uses the derived multi-face colour |
| **Hover** | stored highlight tint, unchanged |

Filter-bar Auto still keys off `set_selected_instance_count`
(#533 / #536). Multi-tint is a separate write
(`set_selected_list` / `set_multi_emphasis`) so a multi-face box
does not flip Auto off face-filter of the latest instance.

## Follow-ups

- **`RIGHT_HOLD_MS`.** Still 250. Not this PR.
