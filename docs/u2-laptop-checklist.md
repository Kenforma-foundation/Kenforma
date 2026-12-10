# U2 on the laptop — ten minutes, in order

For Andrew. This is the page the U2 verdict gets made from: every step
says **what to do**, **what you should see**, and **which PR to blame**
if you see something else. Written by seat 5 (UI), 2026-09-09.

**Read this line first.** All eleven steps are on `main` now. Three of
them needed PRs that were open when this page was written — **#393**
(quick mates), **#399** (Properties) and the GPU seat's **#397**
(`fit_scene`, step 10) — and all three have since merged. If you are on
an older checkout, this says so in one block:

```bash
git log --oneline --grep="pull request #393 from" | head -1   # quick mates
git log --oneline --grep="pull request #399 from" | head -1   # Properties
git grep -n "def fit_scene" -- kenforma/ui/gl/                # step 10
```

Nothing prints for one of them → `git pull` and run it again. A step
whose code is absent is *absent*, not broken, and should be skipped
rather than reported.

**Setup.** `pip install -e .[ui]`, then `kenforma`, then open
`examples/bolt_stack.kenforma` (an assembly — steps 3 to 8 need one) and
press **F5**. Leave `KENFORMA_RADIAL_MENU` unset; it is the way back, and
step 11 is where you decide whether it can go.

---

## 1 — Hover (step 2, #372)

**Do:** move the pointer slowly across a face, without pressing anything.

**See:** the face under the cursor takes a faint tint, and it follows the
cursor from face to face. Nothing is selected: no part lights up, and the
status bar does not change.

**Blame #372** if the tint lags behind the cursor, sticks on a face you
have left, or if hovering selects anything.

## 2 — A plain left click (step 2, #372)

**Do:** click one face.

**See:** **two** levels at once — that face solidly tinted, and the whole
part it belongs to more lightly. The status bar names the face; its row
is selected in the Named faces panel.

**Blame #372** if only the part lights up and not the face. That was
Andrew's defect 2 and it is the thing step 2 exists to fix.

## 3 — Ctrl-click adds (step 2, #372)

**Do:** click a face on one part, then **Ctrl-click** a face on another.

**See:** the status bar ends with **(2 selected)**. The second face is the
one tinted — the view marks the latest, and the count says there are two.

**Then Ctrl-click the second face again.** It comes out; back to one.

**Blame #372** if Ctrl-click replaces instead of adding, or if the count
is missing.

## 4 — Quick mates (step 4, **#393**)

**Do:** with two faces selected as in step 3, wait a moment.

**See:** a short list pops at the cursor with **only the mates that fit
that pair** — two planar faces give Coincident, Distance, Angle. Click
one and it writes the mate into the file and previews it, exactly as
Ctrl+M does.

**Two faces that fit nothing** (a plane and a cylinder) pop nothing and
the status bar says why, pointing at Ctrl+M.

**Blame #393.** Note that **Parallel and Tangent are not offered and that
is correct** — this kernel has no such mate. Recorded as kernel work.

## 5 — Esc (step 2, #372)

**Do:** press **Esc**.

**See:** the selection clears, the tints go, the status bar says so.

## 6 — Right-click a face (step 3, #386)

**Do:** right-click *on a face*, and release without moving.

**See:** a row of buttons **above** a menu. The buttons are Copy face id,
Insert face id, Rename, Section, Open. The menu below carries those plus
Transparent, Properties, Mate two faces, Named faces.

**Blame #386** if the menu is the same wherever you click — that was the
defect step 3 fixes.

## 7 — Right-click a part, and empty space (step 3, #386)

**Do:** right-click on a part but *not* on a named face. Then right-click
the background.

**See:** on the part — Open and Transparent, and **no face rows**. On
empty space — Fit, Mate two faces, Named faces, and **nothing about a
thing**.

**Blame #386.** The middle case is the one worth checking: a click that
lands on a part but on no named face is still a click on something.

## 8 — Properties (**#399**)

**Do:** right-click a face → **Properties…**

**See:** its surface kind, the feature that made it, and whether it is
still on the finished shape. A face a later feature consumed reads
*"removed — a mate to it would not build"*, which is the answer to why a
mate or a section refused it.

## 9 — Hold for the ring (steps 1 and 5, #343 and #403)

**Do:** press the right button and **hold it still** for about a quarter
second.

**See:** the wheel, with **six** directions: Fit, Mate two faces, Named
faces, Drag dimension, Drag depth, Transparent, Open.

**Now the point of step 5.** Click a part, hold again — **the same six in
the same places**, with Transparent and Open now lit. Open a *part* file,
F5, hold again — **still the same six**, now with the two drag gestures
lit.

**Blame #403** if the ring changes size or if a direction moves. Before
#403 the third direction was Transparent in an assembly and Drag
dimension in a part editor, which is what it was for.

**Blame #343** if holding also starts a pan, or if a quick right-click
opens the wheel instead of the menu.

## 10 — Fit (this PR, on the GPU seat's #397)

**Do:** orbit and zoom until the part is off-screen, then right-click
empty space → **Fit to view**.

**See:** the scene framed again, **from the same angle** — Fit re-frames,
it does not reset your orbit.

If the row is greyed out, `fit_scene()` is not in your build; see the
`git grep` at the top.

## 11 — The verdict, and the flag

`KENFORMA_RADIAL_MENU=0` is still in, and this is the decision it is
waiting on. Run the whole list again with it set: every wheel becomes a
plain list menu and nothing else changes.

* **The new model is better** → say so and the flag comes out.
* **Something is worse on your hardware** → the flag is the way back
  while it is fixed; say which step.

The four open questions from the design note are also best answered from
here, and only step 12 needs no code:

| Question | Where you will have formed a view |
|---|---|
| Left-drag orbit, or the industry middle-button model? | steps 1–3 |
| Is 250 ms the right hold? | step 9 |
| Do the three emphasis tints need settings? | steps 1–2 |
| Was the context toolbar worth it, or is the menu enough? | step 6 |
