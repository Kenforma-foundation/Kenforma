# First hour — install → sketch → boolean → drawing

**Status:** Seat 5 bet #1 (Decision 4′ 0.1). Guided tour on top of
the Wave 219 leftover.
**Seat:** 5 (UI).
**STATUS.md:** left for Planner.

A new user on Linux should be able to install Kenforma, land a
sketch on a **named face**, land a union, and land a
drawing that binds to the **same face name**, in about an hour.
This is that path. It is not a tutorial rewrite of the tree, and
it is not a redo of #1450 JARVIS `suppress_feature`.

In-app: **Help → Hour path**. CLI: `kenforma tour`. Install steps
also live in [`INSTALL.md`](../INSTALL.md).

---

## What this hour covers

| Step | What you land | File |
| --- | --- | --- |
| Install | Linux venv + `pip install -e ".[ui]"` | [`INSTALL.md`](../INSTALL.md) |
| Sample | pad solid visible on cold open / Open hour-path sample | [`examples/first_hour.kenforma`](../examples/first_hour.kenforma) |
| Sketch | 20 × 20 boss on `Pad.top` via `plane_from_face` — no plane equation | same file |
| Extrude | Boss on that sketch — a new extrude or a changed depth | same file |
| Boolean | `part.union` (U of U/D/I) — real solid | same file |
| Drawing | □ on `Pad.side_0`→`Pad.side_2`; thickness on `Pad.top` | [`docs/first-hour/first_hour.kendraw`](first-hour/first_hour.kendraw) |

Windows is noted, not the primary path. GPU, STEP, and
`pythonocc-core` are later; F5 on the part does not need them.

Out of this hour: DualBrep / CADFS (parked), `smooth_union`
(unbuilt), FEM hosts (`lifting_eye`, `pipe_expansion_loop` —
those teach pad+cut / sweep, not U/D/I).

---

## 1. Install on Linux (~15 min)

Debian / Ubuntu. A **venv is required**: modern distros mark
system Python as externally managed, so a bare `pip install`
fails on purpose.

```bash
sudo apt update && sudo apt install -y python3.12 python3.12-venv python3-pip git
git clone https://github.com/Kenforma-foundation/kenforma.git
cd kenforma
git checkout v0.1.0   # pin a release; v0.1.1 is not tagged yet
python3.12 -m venv .venv
source .venv/bin/activate
pip install -e ".[ui]"
python -m kenforma.ui
```

A cold launch with no recent files opens the hour-path sample
so a solid is on screen immediately. Or: **File → Open hour-path
sample**, **Help → Hour path**, `kenforma tour`.

`[ui]` already pulls PyQt6, QScintilla, and PyOpenGL. Do not
add a second `pip install PyOpenGL`.

**Windows (noted, not this hour's primary path).** Python 3.12
from [python.org](https://python.org) with **Add Python to PATH**,
Git for Windows, then PowerShell (not Git Bash):

```powershell
git clone https://github.com/Kenforma-foundation/kenforma.git
cd kenforma
git checkout v0.1.0   # pin a release; v0.1.1 is not tagged yet
py -3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -e ".[ui]"
python -m kenforma.ui
```

If `PyQt6-QScintilla` fails on Windows, install PyQt6 + sip
first — see [`INSTALL.md`](../INSTALL.md).

Kernel only, no GUI: `pip install -e .` then
`kenforma tour` or `kenforma check examples/first_hour.kenforma`.

---

## 2. Sketch + union (~25 min)

**File → Open hour-path sample** (or `examples/first_hour.kenforma`).
Read it, then F5. In the tour dock, **Sketch Pad.top** sits the
overlay on that named face — you do not type a plane equation.

The tree is:

1. **Sketch** a 40 × 40 mm pad on `part.XY_plane`.
2. **Extrude** `Pad` 8 mm. That creates `Pad.top`.
3. **Sketch** a 20 × 20 mm boss on `part.plane_from_face('Pad.top')`.
4. **Extrude** `Boss` 16 mm (sits on the pad — the union is 24 mm).
5. **Union** `Pad ∪ Boss`. That is the U of U/D/I.

```python
@part.sketch(part.plane_from_face('Pad.top'))
def boss_profile(sk):
    ...
Joined = part.union(Pad, Boss, name='Joined')
```

The boss sits on `Pad.top` and shares no volume with the pad.
`difference(Pad, Boss)` removes no material: the volume stays
the pad's (the cut only splits `Pad.top`). `intersection(Pad, Boss)`
is refused (no solid volume; the operands do not overlap). This
file ships the union. `smooth_union` still refuses. DualBrep /
CADFS stay parked.

The viewport is SDF and does not need OpenCASCADE. Named faces
after F5: `Pad.top` is the sketch plane; `Pad.side_0` is the
Y = 0 flank (first polyline edge); `Pad.side_2` is the opposite
Y = 40 flank.

---

## 3. Drawing with the same face name (~20 min)

The part declares the square size **and** the thickness on the
sketch plane:

```python
part.named_face('Pad.side_0').dimension(
    DimensionKind.LINEAR, PAD, to='Pad.side_2',
    square=True,
)
part.named_face('Pad.top').dimension(
    DimensionKind.LINEAR, PAD_T, to='Pad.bottom',
)
```

Open `docs/first-hour/first_hour.kendraw` (tour: **Open drawing**).
The top-view `LinearDimension` consumes □ on the rail (`□40`).
The front-view `LinearDimension` binds to `Pad.top` — the same
noun the 3D sketch used. `Pad.top` is the face name, not the
named-view convention. Named views look from −Y for `front`
(FreeCAD / NX / Fusion, 2026-09-27); this sheet's hand positions
moved with that turn. `LinearDimension` gained no `square=`
field.

F5 on the `.kendraw` renders the sheet in the Drawing tab.
That preview needs `pythonocc-core` (conda-forge). Without OCC
the file still authors; `kenforma check` on the part still
passes. Honest install this hour does not wait on conda.

```bash
# optional, after the hour, if you want the sheet as SVG
conda install -c conda-forge pythonocc-core=8.0.1.2
kenforma draw docs/first-hour/first_hour.kendraw
```

This teaching sheet lives next to this writeup, not in
`drawings/`. The drawings sweep is an OCC HLR gate; union face
binding after a boolean is a known skip class (coffee_mug
Handle.bottom). This leftover pins the consume, not a new HLR
promise.

---

## Checks

`tests/test_first_hour_path.py` and `tests/test_hour_path.py`
are the machine surface:

- the example builds and teaches sketch on `Pad.top` → extrude → union
- the pad declares `square=True`; thickness is on `Pad.top`
- the teaching sheet loads that part and annotates a
  `LinearDimension` that consumes □ **and** names `Pad.top`
- `INSTALL.md` has the Linux venv steps and a Windows note
- Help → Hour path names the same files
- Help → Hour path / `kenforma tour` walk the same beats
- DualBrep / CADFS stay parked; this is not #1450

---

## What this leftover refuses

- **A JARVIS / agent-interface redo.** #1450 already shipped
  `suppress_feature` for one external assistant.
- **DualBrep / CADFS.** Parked indefinitely.
- **`smooth_union`.** Still in `UNBUILT_FEATURE_KINDS`.
- **FEM hosts as the first-hour part.** `lifting_eye` and
  `pipe_expansion_loop` are later teaching files.
- **Warn-and-write stub chrome.** Decision 9 is superseded —
  honest boolean is a real solid.
