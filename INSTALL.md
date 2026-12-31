# Kenforma — Installation Guide

**Ken 剣 + Forma — The blade that shapes**  
GPU-native, text-driven parametric CAD

---

## 1-Command Quick Install

- **Windows (PowerShell — full OCC + OpenBLAS + UI):**
  ```powershell
  powershell -ExecutionPolicy Bypass -File scripts\install_windows.ps1
  ```
- **Linux / macOS (Bash — `--occ` conda-forge or `--plain` `.venv`):**
  ```bash
  ./scripts/install_unix.sh --occ     # full OpenCASCADE (pythonocc-core=8.0.1.2)
  ./scripts/install_unix.sh --plain   # pure-Python 3.12 .venv
  ```

---

## Quick start (Linux)

A **venv is required**. Modern Debian / Ubuntu mark system Python as
externally managed; a bare `pip install` fails on purpose.

```bash
sudo apt update && sudo apt install -y python3.12 python3.12-venv python3-pip git
git clone https://github.com/Kenforma-foundation/kenforma.git
cd kenforma
python3.12 -m venv .venv
source .venv/bin/activate
pip install -e ".[ui]"
python -m kenforma.ui
```

`[ui]` already pulls PyQt6, QScintilla, and PyOpenGL.

**Windows (noted).** Python 3.12 from [python.org](https://python.org)
with **Add Python to PATH**, Git for Windows, then PowerShell (not Git
Bash): `py -3.12 -m venv .venv`, `.\.venv\Scripts\Activate.ps1`,
`pip install -e ".[ui]"`, `python -m kenforma.ui`. The CLI
(`kenforma check`, `run`, `tour`) no longer needs `PYTHONUTF8=1`; it
replaces unencodable status glyphs when the console is cp1252. The
test suite still needs `$env:PYTHONUTF8=1` (598 failures at the
default encoding). Pin the latest release with `git checkout v0.5.4`
(or the original first-hour baseline `git checkout v0.1.0`).

Hour path after install — sketch, a U/D/I boolean, a shop-sheet □ —
is [docs/first-hour.md](docs/first-hour.md). In the app: **Help → Hour
path tour** (guided dock) and **Help → First hour** (writeup). Open
`examples/first_hour.kenforma`, F5, or run `kenforma tour`.

The rest of this document covers prerequisites, GPU setup, and the
keyboard shortcut reference.

---

## Prerequisites

| Requirement | Version | Notes |
|---|---|---|
| Python | 3.12 | 3.11 dropped 2026-09-07 (Andrew's decision — the laptop is now the only test machine, and it has one 3.12 env); 3.13 not yet tested |
| Git | any recent | needed for autosave/commit |
| CUDA toolkit | 12.x (Linux / WSL2) | Native Windows gets CPU JAX plus GPU CuPy (`cupy-cuda12x[ctk]`); no system CUDA toolkit. JAX CUDA wheels are Linux-only. |

### macOS

```bash
# Python via Homebrew (recommended)
brew install python@3.12 git

# Or download from python.org — either works
```

### Windows

1. Download **Python 3.12** from [python.org](https://python.org)  
   ☑ Check **"Add Python to PATH"** during install

2. Download **Git for Windows** from [git-scm.com](https://git-scm.com)  
   Kenforma's autosave system calls `git` from the command line — it must be in PATH.

3. Open **PowerShell** or **Command Prompt** (not Git Bash) for install commands.
   `PYTHONUTF8=1` is no longer required for `kenforma check`, `run`, or
   `tour`. The test suite still needs `$env:PYTHONUTF8=1`.

### Linux / GCP

`python3.12-venv` is required. Without it, `python3.12 -m venv`
fails and a system `pip install` is refused (externally managed).

```bash
sudo apt update && sudo apt install -y python3.12 python3.12-venv python3-pip git
```

---

## Install

### Step 1 — Clone the repo

```bash
git clone https://github.com/Kenforma-foundation/kenforma.git
cd kenforma
```

Downstream users: pin the latest release with `git checkout v0.5.4`
(or the original first-hour baseline `git checkout v0.1.0`). Cloning `main` tracks development.

### Step 2 — Create a venv, then install (choose one)

```bash
python3.12 -m venv .venv
source .venv/bin/activate          # Windows: .\.venv\Scripts\Activate.ps1
```

**Minimal — core CAD kernel only (no UI, no GPU):**
```bash
pip install -e .
```

**Standard — core + UI (recommended for daily use):**
```bash
pip install -e ".[ui]"
```

**Development — everything except GPU:**
```bash
pip install -e ".[dev,ui]"
```

**Full — with GPU backends (requires CUDA 12):**
```bash
pip install -e ".[dev,ui,gpu]"
```

The occ and GPU tiers on a plain local checkout use the dev extra. The display tier also needs the ui extra:

```bash
pip install -e '.[dev]'
pip install -e '.[dev,ui]'
```

That installs pytest-timeout (pinned `>=2.2,<3` in `setup.py`). Without pytest-timeout the occ timeout does not apply: occ-marked tests are not limited, and the check that a collected occ test carries the marker skips. OpenCASCADE, CUDA, and a display are still separate installs (`pythonocc-core` is conda-only; see below).

> **Note on `PyQt6-QScintilla`**: If the pip install fails for
> `PyQt6-QScintilla` on Windows, try:
> ```
> pip install PyQt6 PyQt6-sip
> pip install PyQt6-QScintilla
> ```

### Step 3 — Verify

```bash
# Run the suite without the hardware tiers (OpenCASCADE, CUDA, a display)
# Windows: $env:PYTHONUTF8=1  (598 failures at the default encoding)
python -m pytest tests -q -m "not occ and not gpu and not display and not latex"

# Launch the app
python -m kenforma.ui
```

Expected counts are in [docs/STATUS.md](docs/STATUS.md) §3, measured with
the date and command used. They are not repeated here, so they cannot drift.

### Step 4 — Hour path

[docs/first-hour.md](docs/first-hour.md) is the install → sketch →
boolean → drawing path. In the app: **Help → Hour path tour** (guided
dock) and **Help → First hour** (writeup).

```bash
kenforma check examples/first_hour.kenforma
python -m kenforma.ui
# File → Open examples/first_hour.kenforma, then F5
```

That file is two sketches, two extrudes, and `part.union`. The sibling
sheet `docs/first-hour/first_hour.kendraw` consumes a shop-sheet □.
Drawing preview needs `pythonocc-core`; the part does not.

### Step 5 — Headless CLI, MCP & Docker quickstart

Run Kenforma headlessly in CI, scripts, or AI-agent workflows without launching Qt:

```bash
# Validate, inspect, export, analyze, diff, and render
kenforma check examples/first_hour.kenforma
kenforma export examples/filleted_block.kenforma --format glb --out out/block.glb
kenforma analyze examples/filleted_block.kenforma --mode dfm --json
kenforma diff examples/filleted_block.kenforma examples/open_box.kenforma --json
kenforma render examples/filleted_block.kenforma --views front_34 --out out/block.png

# Headless MCP server (209 CAD/CAE/CAM tools over stdio JSON-RPC 2.0)
kenforma mcp --list-tools
kenforma mcp --workspace . --allow-occ
```

Or run the turnkey OpenCASCADE 8.0.1.2 container (`Dockerfile` + `docker/environment-occ.yml`):

```bash
docker build -t kenforma .
docker run --rm kenforma check examples/first_hour.kenforma
```

---

## GPU setup

The GPU backends (JAX solver, CuPy SDF evaluator) are optional —
everything works on CPU without them. The `gpu`-marked tests activate
automatically when GPU packages are installed; run them with
`python -m pytest tests -q -m gpu`.

### Windows (NVIDIA laptop)

JAX publishes CUDA wheels for **Linux only**. Native Windows gets CPU
JAX plus GPU CuPy. GPU JAX needs
[WSL2](https://learn.microsoft.com/windows/wsl/).

The Qt viewport is WGL. Hybrid laptops render on Intel unless you set
the Windows per-app GPU preference to **High performance** on the base
`Python312\python.exe` (not the venv launcher). `QT_OPENGL` does not
override that. See [STEP export](#step-export-pythonocc-core).

```bash
# Linux / WSL2 — current JAX extra (not the retired jax[cuda12_pip] URL)
pip install "jax[cuda12]"

# CuPy. The [ctk] extra ships the CUDA runtime; no system CUDA toolkit.
# A 'CUDA path could not be detected' UserWarning is harmless.
pip install "cupy-cuda12x[ctk]"
```

Verify GPU JAX (Linux / WSL2) and CuPy (native Windows too):
```python
import jax; print(jax.devices())       # Linux / WSL2: gpu:0; native Windows: cpu
import cupy; print(cupy.cuda.runtime.runtimeGetVersion())
```

### GCP L4 instance (g2-standard-16)

Use the provided setup script — handles CUDA driver, JAX, CuPy,
clones the repo, runs tests, and runs the benchmark. The live
hardware runner `kf-runner-gpu-1` is this machine type (NVIDIA L4,
16 vCPU / 62 GiB) in `us-central1-b`. Filename `setup_gcp_t4.sh` is
historical.

```bash
# Create the instance
gcloud compute instances create kenforma-gpu \
  --zone=us-central1-a \
  --machine-type=g2-standard-16 \
  --accelerator=type=nvidia-l4,count=1 \
  --image-family=ubuntu-2204-lts \
  --image-project=ubuntu-os-cloud \
  --boot-disk-size=100GB \
  --maintenance-policy=TERMINATE

# SSH in and bootstrap
gcloud compute ssh kenforma-gpu --zone=us-central1-a
git clone https://github.com/Kenforma-foundation/kenforma.git
cd kenforma && bash scripts/setup_gcp_t4.sh
```

After setup, run the benchmark:
```bash
python scripts/run_benchmark.py --sdf-res 128 --solver-pts 12
```

### STEP export (pythonocc-core)

STEP export requires `pythonocc-core`, which is best installed via conda:

```bash
conda install -c conda-forge pythonocc-core=8.0.1.2
```

**Windows.** `pythonocc-core` 8.0.1.2 installs through conda-forge, not pip. Activate
the conda env and install `numpy`, `scipy`, and `PyQt6` from conda-forge in
that same env — pip wheels for those can collide on DLLs with the
conda OCC build. There is no working `pip install pythonocc-core` path
on native Windows.

- **MKL `0xc06d007f` crash workaround:** If NumPy/LAPACK crashes with Windows
  status `0xc06d007f` (`ERROR_PROC_NOT_FOUND`) inside a conda-forge environment
  using MKL, switch BLAS to OpenBLAS:
  ```bash
  conda install -c conda-forge "libblas=*=*openblas"
  ```
- **`PyQt6` + `conda-forge` coexistence (`icuuc.dll`):** When PyPI `PyQt6-Qt6`
  (e.g. `6.12.1`) is installed alongside a conda-forge env, conda's
  `Library\bin\icuuc.dll` can shadow Windows' system `icuuc.dll` and trigger a
  `DLL load failed while importing QtCore` error. `kenforma.ui.launch()`
  automatically preloads `%SystemRoot%\System32\icuuc.dll` before importing
  PyQt6; for best stability on Windows, prefer `PyQt6` from `conda-forge` in
  the same environment.

To render the viewport on the NVIDIA GPU (hybrid laptops default to
Intel), set the Windows per-app Graphics preference to **High
performance** on the **base** `Python312\python.exe` (the interpreter
under `C:\Users\...\AppData\Local\Programs\Python\Python312\`, not the
venv's `Scripts\python.exe` launcher). The venv launcher re-execs the
base interpreter, so a preference on the venv exe does nothing.
`QT_OPENGL` does not change which GPU Qt uses.

---

## Running the app

```bash
python -m kenforma.ui
```

On macOS you can make a launcher:
```bash
echo '#!/bin/bash\ncd ~/kenforma && python -m kenforma.ui' > ~/kenforma.sh
chmod +x ~/kenforma.sh
```

---

## Keyboard shortcuts

Help → Keyboard Shortcuts (`Ctrl+?`) is the in-app sheet. Palette is
`Ctrl+K` / viewport `S`. Save stays `Ctrl+S`. The sheet shows the Linux
chord (`Ctrl`). On macOS that is the Command key.

Shortcuts that are a plain letter or a hold do not fire while a text
field or the code editor has focus. The key types into that field
instead. That covers `S`, `F`, `I`, `Hold M`, and the numpad view keys.

Hold M also has to be aimed at the 3D view: the pointer is over that
view, or the 3D view has focus. Otherwise the hold does not latch.
Click the 3D view.

### Always-tier

These stay in `Ctrl+?` and here.

| Shortcut | Action |
|---|---|
| `Ctrl+K` | Command palette — long-tail tools (icon + stem toolbar stays ≤12) |
| `S` | Command palette over the 3D view (types S in the editor; Save stays Ctrl+S) |
| `Ctrl+S` | Save — not the palette |
| `Home` | Home — restore the known-good camera (3D view) |
| `F` | Fit — frame the selection or the whole model (3D view) |
| `I` | I — insert the hovered face id (3D view) |
| `Hold M` | Hold-to-mate while the pointer is over the 3D view, or the 3D view has focus; release leaves. Otherwise click the 3D view |

### File

| Shortcut | Action |
|---|---|
| `Ctrl+N` | New document |
| `Ctrl+O` | Open a file |
| `Ctrl+1 … Ctrl+9` | Open recent file 1–9 |
| `Ctrl+W` | Close the document |
| `Ctrl+S` | Save |
| `Ctrl+Shift+S` | Save as a new file |
| `Ctrl+Q` | Quit, after asking about unsaved work |

### Run

| Shortcut | Action |
|---|---|
| `F5` | Run the script |
| `F6` | Run the script and solve constraints |

### Git

| Shortcut | Action |
|---|---|
| `Ctrl+Shift+G` | Commit with a message you type |
| Git → Commit and Push | Commit with a message, then push to the upstream branch. No keyboard shortcut. Not on the Ctrl+? sheet. |

### View

| Shortcut | Action |
|---|---|
| `Ctrl+\` | Show or hide the 3D view |
| `Ctrl+E` | Show or hide the code editor |
| `Numpad 1 / 3 / 7 / 0` | Front, Right, Top, or Isometric unless a text field has focus |
| `ViewCube` | Click Front, Top, Right, or any face, edge, or corner |
| `Shift+F10 / Menu` | Open the context menu for the selection |
| `Ctrl+Shift+8` | Look normal to the sitting sketch plane |
| `Ctrl+Shift+F` | Show or hide Named faces |
| `Ctrl+Shift+E` | Show or hide the Feature DAG panel |
| `Ctrl+Shift+J` | Show or hide the JARVIS panel |
| `Ctrl+Shift+I` | Show or hide Interference |
| `Ctrl+Shift+T` | Show or hide the PMI inspector |
| `Ctrl+Shift+3` | Show or hide 3D presentation labels |
| `Ctrl+Shift+4` | Show or hide mate distances |

### Sketch

| Shortcut | Action |
|---|---|
| `L / R / C / A / D / T / E` | Line, Rectangle, Circle, Arc, Dimension, Trim, Extend, while sketching |
| `S` | Toggle snap, while sketching |

### Model

| Shortcut | Action |
|---|---|
| `Ctrl+M` | Turn mate mode on or off |
| `Ctrl+Shift+H` | Place a hole on the selected face |
| `Ctrl+Shift+B` | Suppress or unsuppress the selected feature |
| `Ctrl+Z` | Undo the last edit in the focused pane |
| `Ctrl+Y` | Bring back the last undo |
| `Ctrl+Shift+Z` | Bring back the last undo |

### Help

| Shortcut | Action |
|---|---|
| `Ctrl+?` | Show this shortcut list |

### Viewport (3D)

Orbit, pan, zoom, and the click menus in this table are not on the Ctrl+? sheet.

| Action | Control |
|---|---|
| Orbit | Middle drag |
| Orbit (trackpad) | Alt+Left drag |
| Pan | Right drag |
| Zoom | Scroll wheel |
| Box-select | Left drag |
| Context menu | Right click, or `Shift+F10 / Menu` in the 3D view |
| Radial menu | Right hold |
| Home / Fit | `Home` / `F` (3D view) |
| Front / Right / Top / Isometric | `Numpad 1 / 3 / 7 / 0` unless a text field has focus. In a text field they type the digit. |

### Viewport (sketch preview)

These controls are not on the Ctrl+? sheet.

| Action | Control |
|---|---|
| Zoom | Scroll wheel |
| Pan | Left drag |
| Fit to sketch | Right click |

### Named faces panel

These controls are not on the Ctrl+? sheet.

| Action | Control |
|---|---|
| Copy the face id to the clipboard | Double-click the row (or right click → Copy face id) |
| Rename a face | Double-click the **Alias** cell, or `F2` (not on the Ctrl+? sheet), or right click → Rename alias |
| Clear an alias | Empty the **Alias** cell, or right click → Clear alias |
| Narrow the list | Type in the filter box (matches id and alias) |
| Sort | Click a column header; click again to reverse |

### Drawing

| Shortcut | Action |
|---|---|
| `F` | Fit the sheet |
| `Ctrl+Shift+D` | Suggest dimensions on the open drawing |
| `Ctrl+K` | Open the Command palette |

### Suggest dimensions panel

These controls are not on the Ctrl+? sheet.

| Action | Control |
|---|---|
| Insert one suggestion at the cursor | Double-click the row (or right click → Insert at cursor) |
| Insert every suggestion | **Insert all at cursor** |
| Copy the whole output | **Copy all** |
| Copy one snippet | Right click → Copy this block |

### Assembly view

These controls are not on the Ctrl+? sheet.

| Action | Control |
|---|---|
| See through a part | Right click it → **Transparent** (click again to make it opaque) |
| Open a part's source | Right click it → **Open** |

### Drawing preview

These controls are not on the Ctrl+? sheet.

| Action | Control |
|---|---|
| Zoom | Scroll wheel (zooms about the cursor) |
| Pan | Drag |
| Fit the sheet to the window | **Fit** |
| Actual size | **1:1** |
| Save the sheet | Export → **SVG…** or **PDF…** |

---

## Drawing preview

`F5` on a `.kendraw` renders the sheet and shows it in a **Drawing** tab
beside the 3D view, so you can see the drawing without exporting it and
opening it in something else. Wheel to zoom, drag to pan, **Fit** and
**1:1** for the two views you actually want.

The render happens on a background thread, so the window stays live
while an orthographic view projects. Your zoom and pan survive a re-run.

**The header always states what did not draw.** An annotation the
backend cannot place is skipped, and the sheet still renders without it
— which looks finished. So the tab header reads `3 annotations skipped`
in amber whenever anything was, and every reason is listed in the error
panel. A sheet that says `complete` had nothing skipped.

**Export → SVG…** and **Export → PDF…** write the current drawing
wherever you choose, remembering the folder the same way STEP export
does. If the sheet was incomplete, the confirmation says so — you are
about to send that file to somebody.

Needs `PyQt6.QtSvgWidgets`, which ships with the standard PyQt6 wheel;
no extra install. If it is ever missing, the tab explains itself and
Export → SVG… still works.

---

## Assembly view — right-click a part

In an assembly, right-clicking any row of a part instance — its name,
its source file, its transform — offers two things for that one part:

- **Transparent** toggles it see-through so you can inspect what it
  encloses. The row shows `◍` and the alpha while it is transparent;
  right-click and untick to make it opaque again. The 3D view updates
  with it.
- **Open** loads that part's `.kenforma` in the editor. It is greyed
  out, with the reason in its tooltip, if the file has been moved or
  deleted. Unsaved changes are confirmed first, exactly as File → Open
  does.

Transparency set this way lives on the running assembly: pressing `F5`
rebuilds the instances and they come back opaque. To make it stick,
write it into the `.kenforma`:

```python
casing = asm.insert('casing.kenforma')
casing.set_transparency(0.3)
```

---

## Named faces panel

`.kendraw` drawings anchor views and dimensions to **named faces** —
`Boss1.top`, `Cut1.wall`, `HolePattern.instance_3.Cut1.wall`,
`Boss1.side_2`. The **Named faces** panel docks on the right edge of the
window and lists every named face of the part that last ran, so you can
read the identifiers instead of deriving them.

Each row shows the face id, its alias if it has one, the surface kind
(`planar`, `cylindrical`, … or `—` when the kernel cannot predict it
yet), the feature that created the face, and its status. The panel
refreshes after every successful run (`F5`) and empties on a failed run
or an assembly file.

Faces a later feature changed stay in the list with their status rather
than disappearing: `split` (cut into pieces that have their own ids),
`removed` (cut clean away), `interior` (welded inside a boolean),
`merged` (combined with another face — these get a deliberately ugly
generated id and want an alias). Those rows are dimmed. If a `.kendraw`
stops finding a face, this is where you see why.

Renaming in the panel is a scratchpad: the alias lives on the in-memory
part and the next run rebuilds the part from the file. To keep an alias,
write it into the `.kenforma` file:

```python
part.rename_face('Boss1.top', 'mounting_face')
```

Invalid aliases (dots, a leading digit, a name already in use, or
anything shaped like a generated identifier such as `extrude_0`) are
refused by the face registry and reported in the status bar — the panel
never interrupts you with a dialog.

Toggle the panel from **View → Named Faces** (`Ctrl+Shift+F`); the
choice is remembered between sessions.

---

## JARVIS

**View → JARVIS** (`Ctrl+Shift+J`) opens an offline panel that runs
named CAD tools and shipped look-loop fixtures against a sandbox
`Part`. No live LLM. No `exec`. It does not write the editor buffer
and does not mutate the viewport part. The first click that cannot
surprise anyone is `list_features` on an empty sandbox; the shipped
fixture is `block_then_hole_repair`.

---

## Suggest dimensions

`.kendraw` drawings can be opened in the editor like any other file
(they are Python too), and `F5` runs them. **Drawing → Suggest
dimensions…** (`Ctrl+Shift+D`, **Draw** on the icon+stem toolbar) runs the auto-dim
pipeline on the open drawing — the same pipeline as
`kenforma autodim drawings/bracket.kendraw` — and shows what it proposes
in a panel docked beside Named faces.

The action is enabled only while a `.kendraw` is open. The run happens
on a worker thread, so the window stays responsive on a part that takes
a few seconds; progress, failures and gate refusals appear in the status
bar and the error panel rather than in a dialog.

The panel lists one row per block:

- the **imports** the snippets need,
- one row per suggested dimension, labelled by the faces it anchors to
  (`diametral · Cut1.wall`, `linear · Boss1.side_0 → Boss1.side_2`),
- one row per note — things the rules noticed but could not dimension.
  Notes are commentary, not code, so they are dimmed and cannot be
  inserted.

Double-click a row to insert that one suggestion at the editor's cursor,
so you can accept a scheme piece by piece. **Insert all at cursor**
writes the imports plus every suggestion; **Copy all** puts the whole
output on the clipboard. The full text is shown read-only underneath.

The embedded AI panel, the API-key setting, and the Suggest dimensions
**AI polish** checkbox were removed before the public release
(2026-09-26). Suggest dimensions stays the deterministic pipeline.

---

## Settings from an older install

An older install may have left a settings store under a previous
organisation name. Kenforma does not open that store. You can delete
it by hand.

---

## Where file dialogs open

Open and Save start in the folder of the file you have open, or failing
that the folder you last used, or failing that your projects directory.

**Export → STEP remembers its own folder, separately.** STEP output
rarely belongs beside the `.kenforma` that produced it, so exporting
somewhere does not send your next Open dialog there — and vice versa.
The first export of a fresh install starts where your documents are;
after that it returns to wherever you last exported. Both memories
survive closing the app.

---

## Project configuration — `kenforma.toml`

The organisation name that lands in a drawing's title block and in a
STEP file's header comes from a `kenforma.toml` at the root of your
project. It is found the way git finds `.git`: by walking up from the
file being run until it appears.

```toml
[organisation]
name = "Acme Engineering"
```

The name belongs to the *project*, not to your machine — two people
working on the same repository must stamp identical output, and a
setting in each person's preferences cannot promise that. The file is
also reviewable and diffable, which a registry key is not.

**With no file, the name is Kenforma.** A name set in this file
replaces that default. A per-drawing `customer` still overrides both.

A missing, unreadable or malformed file logs a warning and falls back
to Kenforma. A typo in configuration never stops an export that was
otherwise going to succeed — the sheet is still correct engineering,
and the wrong name on it is visible.

The `[ai]` provider block (hosted model, local Ollama, API key) was
removed before the public release (2026-09-26). `kenforma.toml` now
carries only the organisation name.

---

## What a run resets

The panels let you change three things that are not in your source
file. All three are a **scratchpad**: `F5` re-executes the file, builds
a fresh part or assembly, and the fresh objects know nothing about what
you clicked. The status bar says so each time, in the same words.

| What you changed | Where | To keep it, write into the file |
|---|---|---|
| A face alias | Named faces panel | `part.rename_face('Boss1.top', 'seat')` |
| An instance's transparency | Assembly view, right-click | `casing.set_transparency(0.3)` |
| An instance's visibility | Assembly tree or viewport, Hide / Isolate | — no file form yet |
| A reference plane's visibility | Feature tree, eye toggle | — no file form yet |

Two things in the feature tree are **not** scratchpad and do survive a
run: **suppression** and the **rollback bar**. Both trigger a rerun
when you toggle them, and the panel re-applies them by feature name
afterwards — otherwise the toggle would undo itself.

---

## Save / autosave model

Kenforma keeps unsaved work in a crash-recovery file, not in the designs folder:

- **New document** → the blank Part is written to the recovery cache, not `~/kenforma-designs`. File → Save starts in `~/kenforma-designs` (or the projects directory you set) and suggests a name. That is the only time a file appears there.
- **500ms after you stop typing** → if the document has text and has not been saved, the text is written to the platform cache (`~/.cache/kenforma/recovery` on Linux, `~/Library/Caches/Kenforma/recovery` on macOS, `%LOCALAPPDATA%\Kenforma\Kenforma\recovery` on Windows). This runs whether or not Auto is checked. Auto reruns the model; it is not what writes the recovery file. The file is a real `.kenforma`. Saving, File → New, or closing the document deletes it. Empty documents do not create a file. A blank Part that already has source is recovery too: it still does not appear under `~/kenforma-designs` until you save.
- Empty `unsaved_*.kenforma` files already in `~/kenforma-designs` are left where they are. Nothing in the app deletes them. This lists the zero-byte ones: `find ~/kenforma-designs -name 'unsaved_*.kenforma' -size 0`. Deleting is a separate step you choose to run yourself: `find ~/kenforma-designs -name 'unsaved_*.kenforma' -size 0 -delete`
- **`Ctrl+Shift+G`** → an untitled document asks you to save first. A saved document prompts for a commit message and commits. Nothing in the editor commits by itself.
- **File → Save** → writes the document at the path you choose and deletes the recovery file.
- **App close** → asks about unsaved work. A clean close deletes the recovery file. It does not commit.

---

## Project structure

```
kenforma/
├── kenforma/
│   ├── units/          UnitSystem, AST transformer (pint)
│   ├── sketch/         2D constraint sketcher (6 submodules)
│   ├── solver/         Variational constraint solver (scipy / JAX)
│   ├── part/           Part, Material, FeatureNode
│   ├── assembly/       Assembly, PartInstance, MateConstraint, mate solver
│   ├── geometry/       NamedFace, NamedEdge, FaceRegistry, tag propagation
│   ├── runner.py       KenformaRunner, RunResult, classification, CLI
│   ├── export/         STEP exporter (OpenCASCADE via pythonocc-core)
│   ├── drawing/        .kendraw → SVG / PDF: views, annotations, auto-dim
│   ├── collab/         cross-repo pulls: pins, cache, `kenforma pull`
│   ├── ai/             offline JARVIS tools and look-loop fixtures (no live LLM)
│   ├── gpu/            CuPy SDF evaluator, JAX solver backend, raymarcher
│   └── ui/             Qt6 app — editor, viewport, error panel, assembly view
├── examples/
│   ├── first_hour.kenforma     ← Wave 219 hour path
│   ├── bracket.kenforma
│   ├── mount_plate.kenforma
│   ├── engine_mount.kenforma   ← assembly example
│   ├── bolt_stack.kenforma
│   └── angle_bracket.kenforma
├── drawings/           .kendraw drawing files (bracket, coffee_mug)
├── tests/              suite across three hardware tiers — see pytest.ini
├── scripts/
│   ├── setup_gcp_t4.sh
│   └── run_benchmark.py
└── docs/               STATUS.md, ROADMAP.md, decisions.md, design docs
```

---

## Parts from another repository

An assembly can pin a part that lives in someone else's repo — the
structures team's bracket, say — and build against an exact commit of
it. There is no server and no database: it is a git fetch into a local
cache.

```bash
# In the assembly, pin the part (url, path inside that repo, and the
# ref you intend to follow), then:
kenforma pull mount.kenforma --status     # what is pinned; fetches nothing
kenforma pull mount.kenforma --update     # resolve the ref, record the commit
kenforma pull mount.kenforma              # fetch what the pins already name
kenforma run  mount.kenforma
```

`--update` writes the commit, the content hash and the classification
back into your assembly file, so a code review sees a dependency move.
`kenforma run` never reaches the network: it reads the cache and, if
something is missing, names the command that fixes it.

**Cache location.** `~/.kenforma/cache`, or `$KENFORMA_CACHE_DIR`. One
blobless mirror per remote plus each pulled file stored by commit.
Deleting it costs one pull.

**Controlled parts have no default location.** Pulling an
`ITAR CONTROLLED` or `CLASSIFIED` part is refused until
`KENFORMA_CONTROLLED_CACHE_DIR` names a location cleared to hold that
data — there is deliberately no default, because guessing one would
write controlled data somewhere it does not belong and do it quietly.
On a machine where `CI` is set, a controlled pull is refused outright
unless a human has also set `KENFORMA_ALLOW_CONTROLLED_IN_CI` there.

That location holds the **git mirror** too, not just the extracted
file. A bare mirror sounds like metadata and is not: a blobless clone is
a promisor clone, so asking it for a missing file fetches and keeps it,
and a `file://` remote hands over every blob on the first fetch anyway.
So a remote that has ever served a controlled part is mirrored under the
controlled root, and first contact with an unknown remote happens in a
throwaway location that is promoted or discarded once the header has
been read. `kenforma pull --purge-controlled` empties that root, mirrors
included.

The full walkthrough, with real output and every error message,
is [`docs/collaboration-walkthrough.md`](docs/collaboration-walkthrough.md).
Run it yourself in a temp directory with
`python scripts/collaboration_demo.py`.

---

## ITAR note

Every `.kenforma` file carries a `Classification:` header, and the runner
reads it. `export_step` refuses a part marked `ITAR CONTROLLED` unless
called with `allow_itar=True`. Assemblies referencing a controlled part
inherit the classification.

A part pulled from **another repository** is stricter than that: it may
not enter an assembly that has not declared itself at least as
controlled, and there is no flag to override it. The way through is to
put `# Classification: ITAR CONTROLLED` in the consuming assembly's own
header — a reviewable edit in the repo rather than a line of shell
history. A local `insert()` inside one repository still escalates as
above; the boundary is about parts arriving from somewhere you are not
looking.

Three shipped examples — `nozzle.kenforma`, `turbine_vane.kenforma` and
`turbopump_impeller.kenforma` — carry ITAR tags to exercise that workflow.
None contains controlled data, and all three are tracked in the repo;
`.gitignore` has no ITAR entries. Real controlled geometry belongs in a
private repo, gitignored, or both.

---

## Assembly compile cache

The first open of an assembly compiles the mate energy. A later open in
a new process reads that compiled program back instead of compiling it
again. The cache is on only while that energy compiles; afterwards JAX's
previous cache directory, enable flag, and size thresholds are restored,
so a sketch solved later in the same process does not write its
dimensions into the cache. A sketch compile on another thread takes
the same lock and waits for that restore. The warm-up waits for a
sketch compile that is already running: at most about 113 ms on the
shipped examples, and 56.6 s behind a synthetic 200-residual compile.

**Where it lives.** `~/.cache/kenforma/jax` on Linux, or
`$XDG_CACHE_HOME/kenforma/jax` when that is set. macOS uses
`~/Library/Caches/Kenforma/jax`. Windows uses
`%LOCALAPPDATA%\Kenforma\Kenforma\jax`. Inside that directory each JAX
and jaxlib version has its own subdirectory, and each assembly-energy
version has a `vN` directory under that. A newer energy version removes
the old `vN` directories for that same JAX install. A different JAX
version keeps its own subdirectory.

**Controlled assemblies.** An ITAR or stricter assembly does not use the
directory above. It writes under `$KENFORMA_CONTROLLED_CACHE_DIR/jax`
when that variable is set. When it is not set, the compile is not
cached. Controlled mate values are never written into the ordinary user
cache.

**Cap.** The 2 GiB cap applies to each JAX-version directory on its
own, not to the cache root as a whole. When the `filelock` package is
installed, JAX enforces that limit inside the directory in use. Without
`filelock`, Kenforma deletes the oldest cache files in that directory
until it is under the cap. Directories left by older JAX versions are
never pruned. They do not count toward the cap of the version now in
use, and nothing removes them.

**Turning it off.** `KENFORMA_JAX_CACHE=0` or `KENFORMA_CACHE=0` leaves
the cache off. It is also off when `CI` is set, including when
`KENFORMA_ALLOW_CONTROLLED_IN_CI` is set. The test suite sets
`KENFORMA_JAX_CACHE=0` so a test run does not fill `~/.cache`. A
directory that cannot be created is logged once and the open continues.

---

## Troubleshooting

**`ModuleNotFoundError: No module named 'PyQt6'`**
```bash
pip install PyQt6 PyQt6-QScintilla
```

**`ModuleNotFoundError: No module named 'PyQt6.Qsci'`**  
QScintilla wasn't installed. On some platforms:
```bash
pip install PyQt6-QScintilla
# or
conda install -c conda-forge pyqt pyqtscintilla
```

**`git: command not found` (autosave falls back silently)**  
Install Git and ensure it's in PATH. On Windows: Git for Windows.

**`AssemblyError: ... __file__ is not defined`**  
Older syntax — update to use `base_path=__file__` in Assembly constructor.
The runner injects `__file__` automatically.

**Tests are skipped or deselected**  
Normal. The suite spans four hardware tiers, marked `occ`, `gpu`,
`display` and `latex` in `pytest.ini`. Without OpenCASCADE, CUDA, a
display or LaTeX they are deselected by the command above. Install the
matching dependency to activate a tier, or run everything with a plain
`python -m pytest tests` on a machine that has all four.

**App is slow on first run**  
Normal — pint and sympy have slow first imports (~2–3s). Subsequent
runs are fast.
