# Phase U2 — Selection and context

Status: **all five steps shipped, 2026-09-09**; the verdict is Andrew's
and `docs/u2-laptop-checklist.md` is how it gets made. Author: seat 5
(UI), 2026-09-09. Written after Andrew tried the wheel on his laptop.
**Verdict on the old model: "not great."**

| Step | What shipped | PR |
|---|---|---|
| 1. Right-button gesture split | click → menu, hold → ring, drag → pan | #343 |
| 2. Two-level emphasis and hover | face **and** part marked; hover pre-selects; Ctrl-click adds; Esc clears | #372 |
| 3. Context menu and toolbar | four targets; a button strip inside the menu | #386 |
| 4. Quick mates | only the kinds that fit the pair, one click applies | #393 |
| 5. The radial on hold | six directions that never move | #403 |
| — Properties | the fourth omitted row; needed nothing from anyone | #399 |
| — Fit | on the GPU seat's `fit_scene()` | this PR, #397 |

**Still not built, all three asks of the GPU seat:** *Zoom to* (needs a
per-object bbox and a camera fit), *Hide* (the renderer has no
visibility concept at all — transparency is a different statement), and
*Front / Top / Right* (`OrbitCamera.azimuth`/`.elevation` are public but
the widget's `_camera` is not).

**Parallel and Tangent — and a UI change they will need.** The kernel
seat is adding both in #413 (`mate_parallel`, `mate_tangent`). Parallel
drops straight into the palette. **Tangent does not**, and it is worth
knowing before that merges rather than after:
`mate_controller.MateKind` carries **one** `entity` and **one** `wants`,
and `_availability` tests *both* picks against that single `wants` —

    wrong = [p for p in self._picks
             if p.kind not in (kind.wants, UNKNOWN_KIND)]

Tangent is plane **+** cylinder, a mixed pair, so it cannot be expressed
in that shape at all: `MateKind` needs a side each. Its radius is a
second problem and a smaller one — it is neither of the two parameters
the palette knows, and it should come from the *cylinder the user
picked* rather than be typed, since the pick already names a face whose
radius the kernel knows. Both are this seat's work, on `PALETTE`, which
is a fixed tuple of six: **new kernel mates do not appear in the UI on
their own.**

**Defect 1.** A right-click opens the wheel *and* starts the pan, so the
two fight. Located: `ui/gl/viewport.py` pans on any right- or
middle-button move with **no dead zone and no press/hold
discrimination**, while `KenformaViewport.eventFilter` turns the same
press into a `ContextMenu`. Both are right, separately.

**Defect 2.** A click emphasises the whole part; Andrew wants the part
and the picked face marked differently.

**Direction**, his words: SolidWorks and NX are "the industry grade UI
experience where you click on faces and mate; the right click in those
UI brings up a host of menus." The wheel stays, on NX's gesture for it.

## The mouse model

Target is whatever the cursor is over. A "click" is press and release
inside the dead zone; a "drag" is past it.

| Button | Press → release (click) | Hold (~250 ms, still) | Drag past dead zone |
|---|---|---|---|
| Left | **Select** the face under the cursor | — | Orbit *(today; see below)* |
| Right | **Context menu + context toolbar** for the target | **Radial menu** | Pan |
| Middle | — | — | Pan *(today; see below)* |
| Ctrl+Left | **Add to selection** | — | — |

Hover pre-highlights the face under the cursor (SolidWorks *dynamic
highlight*, NX *preselection*). `Esc` clears the selection.

**One disagreement to settle.** The brief says "middle button orbit is
unchanged". It is not orbit today: **left**-drag orbits, middle- and
right-drag pan. SolidWorks and NX orbit on the middle button and keep
the left for selection only. So: keep today's left-drag orbit (cheapest,
costs the left button for a future box-select), or adopt the industry
model (matches his hands, changes a gesture he uses now). Nothing below
depends on which; the table records today's as the default.

## Emphasis levels

Three, configurable, distinct. Today's two are **exclusive** —
`set_highlight_face` selects the instance first, and selecting clears
the highlight — so a part and a face can never both be marked. That
exclusivity *is* defect 2.

| Level | What it marks | Look | Shader input |
|---|---|---|---|
| Selected face | the picked face | solid fill tint | *new* — a face, not the instance's |
| Selected part | its parent part | light whole-part tint or outline | `uSelectedInstance` (exists) |
| Hovered face | the face under the cursor | fainter pre-selection tint | *new* — plus a cheap hover pick |

## Context menu, per target

| Target | Toolbar (4–5, most used) | Menu adds |
|---|---|---|
| Face, part run | Copy id · Insert id · Zoom to · Hide | Rename face, section through it, properties |
| Face, in an assembly | Copy id · Insert id · **Mate to…** · Zoom to | Open this part, transparency, hide instance |
| Instance | Open · Transparent · Hide · Zoom to | Mate two faces, properties |
| Empty space | Fit · Front/Top/Right · Section | Named faces dock, mate mode, mode toggles |

## Quick mates

Two faces selected pops a list at the cursor of **only the kinds that
apply to that pair**; one click applies. Same emission and preview code
as mate mode, which stays as the explicit path on Ctrl+M.

| Pair | Offered |
|---|---|
| plane + plane | Coincident, Parallel, Distance |
| cylinder + cylinder | Concentric, Distance |
| plane + cylinder | Tangent |
| cone / other | none — fall back to Ctrl+M, and say why |

## What this needs from the GPU seat

1. **Three emphasis inputs, not two, and independent**: selected
   instance, selected face, hovered face, each with its own tint — and
   selecting an instance must stop clearing the face. Today
   `uSelectedInstance` plus the `uHighlightKind` block is two, and
   `set_selected_instance` clears the face by design.
2. **A hover pick cheap enough for mouse-move**, throttled here.
   `pick_face_at` renders a pick pass; hover needs a cheaper path *or* a
   documented cost, so the throttle comes from a number and not a guess.

## Order of work

1. **The right-button gesture split** — **shipped 2026-09-09.** The
   press is held; what happens next says what it was. Released inside
   the dead zone opens the menu; held past `RIGHT_HOLD_MS` opens the
   radial; moved past the dead zone hands the press to the GL widget's
   own `mousePressEvent`, so the pan runs on their code from where the
   drag was recognised rather than from the press. Qt's own
   `ContextMenu` event — which fires on the *press*, and was the other
   half of the defect — is off by policy and swallowed if a platform
   sends one anyway.
2. **Two-level emphasis**, once the GPU side lands.
3. Context menu and toolbar. 4. Quick mates. 5. The radial on hold.

The section entries the table above puts in two of those menus
("section through it", "Section" on empty space) **exist already** —
`View ▸ Section`, shipped 2026-09-09 on the GPU seat's #332 clip. Step 3
surfaces them where the cursor is rather than building them: a section
through *this* face is `_section_by_face` with the picked face instead
of the panel's selection, which is the one line that needs the hover
pick. They are not in the ring today because a ring teaches directions
and adding entries moves them.

`KENFORMA_RADIAL_MENU=0` stays until this lands — **and it has landed,
so the flag is now waiting on Andrew rather than on code.** It exists to
be the way back if the new gesture model is worse on his hardware, which
is exactly what `docs/u2-laptop-checklist.md` step 11 asks. Removing the
escape hatch before the verdict would be the wrong order; it comes out
on a yes.

## Open questions

| Question | Owner | Where it gets answered |
|---|---|---|
| Left-drag orbit, or the industry middle-button model? | Andrew | checklist steps 1–3 |
| Hold duration — NX uses ~250 ms; too short and a slow right-click opens the wheel | Andrew, on the laptop | checklist step 9 |
| Do the three tints get settings, or are they fixed? | Andrew | checklist steps 1–2 |
| Is the context toolbar worth it, or is the menu enough to start? | Andrew | checklist step 6 |
| Does `KENFORMA_RADIAL_MENU=0` come out now? | Andrew | checklist step 11 |

## Gap decisions, in one place

Everything the note did not say, decided by the seat rather than
deferred. Each is conventional, each is reversible, and each is one
function or one row to change if Andrew disagrees.

**The seven from #386 — the context menu and its toolbar — were
accepted by Andrew on 2026-09-09** and are marked below. They are
revisited only if `docs/u2-laptop-checklist.md` says they should be:
acceptance here is of the *decision*, not of how it feels on his
hardware, and the checklist is where the second question is answered.
The remaining five are still the seat's own and take the same route.

| Gap | SolidWorks / NX convention | Decided |
|---|---|---|
| Is the context toolbar worth it? | a 4–5 button strip above the menu | **Built it** — accepted 2026-09-09 |
| Toolbar beside the menu, or in it? | part of the same popup | **In it** — `exec` is modal and grabs the mouse, so a floating strip takes no clicks. Accepted 2026-09-09 |
| Toolbar on left-click selection too? | SolidWorks pops it on selection as well | **Right-click only for now** — the intrusive half, easy to add. Accepted 2026-09-09 |
| Disabled entries in the toolbar? | icon strips hide them | **Dropped** — a greyed row explains itself, a greyed button is a mute square. Accepted 2026-09-09 |
| Icons or labels on it? | icons | **Labels** — no icon set exists, and unlabelled squares are a puzzle. Accepted 2026-09-09 |
| "Edge" as a menu target | both pick edges | **Offered** on the OCC-having tier — viewport `pick_edge_at` names `<face>.edge_<N>` from the solid (`EdgeResolver`, #628). A face-interior click, no-OCC, or a shared corner stay a face (or instance) target. Route 2 `expected_edges` is uncalled. Copy / Insert take the edge identifier; section, sketch, hole and rename stay face-only. |
| Menu drops what does not apply; ring keeps it | both | **Both, deliberately** — a menu is read top to bottom so a dead row is noise; a ring is geometry the hand learns, so a moving direction misleads. Accepted 2026-09-09 |
| Ctrl-click on an already-selected face | toggles | **Toggles** — the only way to take a face back out |
| Does the quick-mate popup appear unbidden? | SolidWorks pops it on the second face | **Yes**, deferred one turn of the event loop so it does not open inside Qt's mouse-event delivery |
| Is *Fixed* a quick mate? | n/a | **No** — it uses one pick and ignores the other, which is surprising in a list that appeared because two faces were selected |
| Does the ring drop entries that can never be live in this run? | a game wheel is fixed | **No, reversing a prior decision** — six always, greyed with a reason. See #403 |
| Does `KENFORMA_RADIAL_MENU=0` come out with step 5? | n/a | **Not yet** — the flag exists to be the way back if the new model is worse on Andrew's hardware, which is the question the checklist has not answered |
