# U9 — Keyboard shortcuts consistency (phase 1 spec)

Matrix row: **Keyboard shortcuts consistency** (`docs/competitive-feature-matrix.md`).
Seat: UI. Branch: `cursor/sc-u9-shortcuts`. Base: `52521a08`.

This note is the phase-1 spec. It is not the implementation.

## What already ships

One `QAction` per shared command, so Qt does not drop an ambiguous chord (`tests/test_ui_shortcuts.py`, the #221 fix). `Ctrl+?` opens a sheet of 36 rows, cap 40, painted from `HELP_CHORDS` in `kenforma/ui/primary_chrome.py` by `kenforma/ui/shortcut_sheet.py`. A drawing drops chords that do not apply (`drawing_context.shortcut_sheet_html`).

The check that each listed chord is registered is an offscreen display test plus a source pin that reads `mainwindow.py` and `viewport_keys.py` as text (`tests/test_shortcut_sheet.py`). That is not a pass that every live binding is unique inside one context and that each sheet row matches the binding the window actually fires.

## Row closes when

A user can open **Help → Keyboard Shortcuts** (`Ctrl+?`) and read a sheet generated from the one registry. The same registry is what the window binds.

1. **No duplicate inside one context.** A display test builds a main window and collects live bindings: every reachable `QAction` shortcut, the viewport `QShortcut`s (`S`, `Home`, `F`, `I`), the application key filter (Hold M, numpad 1/3/7/0), dock-local keys (feature-tree F2, named-face F2, assembly `*` / `-`, palette Up/Down/Esc, radial Esc), and the code editor's commands. The AI-panel Ctrl+Enter binding was removed before the public release (2026-09-26). The same chord bound to two different commands in the same context fails the test. The same command on two chords is allowed (Ctrl+Y and Ctrl+Shift+Z are both redo). One chord that branches by context is allowed when the sheet lists each branch. The allowed context branches are `F` and `Home`, in that order: `F` fits the model on the 3D tab and the sheet on the Drawing tab; `Home` restores the camera on the 3D view and shows the whole sheet on the Drawing tab. `Ctrl+K` is the one palette action.
2. **Sheet rows match the live binding.** For every painted row, the test resolves the chord on the window (not by reading source) and checks the command. Hold M, the numpad views, the ViewCube click, and Ctrl+1…9 are included. A row whose chord is missing, or whose command is a different one, fails.
3. **Ctrl+Shift+T is the PMI inspector, including in the code editor.** Today QScintilla binds Ctrl+Shift+T to "Copy current line" and accepts that `ShortcutOverride`, so the editor wins and the sheet's PMI row does not fire. The editor drops that one key. Ctrl+C still copies a selection. The PMI action stays `Ctrl+Shift+T`. Proof: with the code editor focused, Ctrl+Shift+T toggles the PMI dock and does not copy the line.
4. **Home stays the function on `52521a08`.** `activate_home` is not edited. On the Drawing tab it shows the whole sheet. On the 3D view it restores the camera. It does not switch tabs. A key that jumped from the sheet to the model would be a separate named command, and that command is out of scope. `test_f_fits_sheet_and_chip_reads_drawing` stays as it is, and this unit does not edit that file. The Home row lists both branches as the literal `Restore the camera in the 3D view, or fit the sheet on the Drawing tab`. The conflict test asserts that string and allows `Home` as a context branch next to `F`.
5. **Two reservations, taken from code plus one confirmed hold.** The conflict test refuses a resolution that assigns either of these to another command:
   - `Ctrl+Shift+B` — Suppress / Unsuppress feature (U5, #2626). Bound to Suppress on the window QAction. PMI stays `Ctrl+Shift+T`.
   - `L`, `R`, `C`, `A` — sketch Line, Rectangle, Circle, Arc (#2602). Context: a sketch is active and the key is delivered to the 3D view, with no Ctrl, Alt, or Shift. This PR does not edit #2602's files and does not arm the tools. The conflict test checks each letter on its own. The sheet paints them as one row once they exist: `L / R / C / A` — `Line, Rectangle, Circle, Arc, while sketching`. Until then the honest sketch sentence stays. A "While sketching" group, and reserving `D` for Sketch Dimension, belong to #2602. The 40-row cap wins, so the letters stay one row.
   `Ctrl+Shift+H` and `Ctrl+Shift+J` are whatever this main binds. They are not extra reservations.
6. **The sheet has one list, and stays at or under 40 rows.** `HELP_CHORDS` stays the only painted list. The registry's sheet rows are that tuple, not a second copy. `shortcut_sheet.py` keeps painting it. Today that is 36 rows. U5 adds one row for `Ctrl+Shift+B`. The four sketch letters are one further row, not four. 36 + 1 + 1 = 38.

Ctrl+Y and Ctrl+Shift+Z both stay. SolidWorks and NX redo with Ctrl+Y; Fusion on macOS redoes with Command+Shift+Z. They do not agree on one chord.

## Audit

Painted sheet: 36 rows from `HELP_CHORDS`. Sketch tools: one sentence, no keys, in `shortcut_sheet.py`.

### Window chords (one QAction each)

| Chord | Command | Notes |
|---|---|---|
| Ctrl+N / O / S | New, Open, Save | `QKeySequence.StandardKey` |
| Ctrl+W | Close | |
| Ctrl+Shift+S | Save as | |
| Ctrl+Q | Quit | |
| Ctrl+Shift+G | Commit | Ctrl+Shift+P is unbound on purpose |
| Ctrl+\ | Show or hide the 3D view | one backslash |
| Ctrl+E | Show or hide the code editor | `WindowShortcut`; editor does not take this chord |
| Ctrl+K | Command palette | also listed under Drawing; one action |
| F5 / F6 | Run / Run and solve | |
| Ctrl+M | Mate mode | not Hold M |
| Ctrl+Shift+H | Place a hole on the selected face | Code: `CHORD_HOLE` on `&Hole…` / palette `Hole…`. **Mismatch:** a withdrawn note called this Hole Wizard. The Features menu says this path is not a SW Hole Wizard |
| Ctrl+Shift+B | Suppress | **Bound to Suppress** on the window QAction (U5 #2626). |
| Ctrl+Shift+F / E / I | Named faces, Feature DAG, Interference | |
| Ctrl+Shift+J | Show or hide the JARVIS panel | Code: `CHORD_JARVIS` on View `&JARVIS` / palette `JARVIS`. No mismatch with the code |
| Ctrl+Shift+T | PMI inspector | **conflicts with the editor; see below.** Stays this chord |
| Ctrl+Shift+3 / 4 | Presentation labels, mate distances | |
| Ctrl+Shift+D | Suggest dimensions | |
| Ctrl+Z | Undo, by focus | editor also binds Ctrl+Z to undo (same command) |
| Ctrl+Y, Ctrl+Shift+Z | Redo, by focus | two chords, one command; Linux editor redo is Ctrl+Y only |
| Ctrl+? | This sheet | |
| Ctrl+1 … Ctrl+9 | Open recent file | bound when the files exist |

### Viewport QShortcuts (3D view and its children)

| Chord | Command | Context branch |
|---|---|---|
| S | Command palette | editor still types S |
| F | Fit | 3D: fit the model. Drawing tab: fit the sheet |
| Home | Restore the camera in the 3D view, or fit the sheet on the Drawing tab | Behaviour stays. `activate_home` already branches. The sheet row changes to that literal |
| I | Insert the hovered face id | editor still types I |

### Application key filter (`viewport_keys.py`)

| Chord | Command | When it fires |
|---|---|---|
| Hold M | Hold-to-mate | not a text field; pointer over the 3D view or that view focused. Inert in a drawing document. Ctrl+M is not this |
| Numpad 1 / 3 / 7 / 0 | Front, Right, Top, Isometric | keypad modifier required; inert in a text field and on the Drawing tab |

### Dock-local (not on the sheet; INSTALL.md says so)

| Chord | Where | Command |
|---|---|---|
| F2 | Feature tree | Rename the selected feature |
| F2 | Named-faces panel | Edit the alias (`EditKeyPressed`) |
| `*` / `-` | Assembly tree | Expand all / collapse all |
| Esc, Up, Down | Command palette | Close, move the selection |
| Esc | Radial menu | Close |
| Enter / Esc | Feature-tree rename editor | Commit / cancel |
| Esc, Enter | Main window | Cancel solve, leave mate, leave sketch, clear selection; Enter commits a mate snap. First match wins |

### Code editor (snapshot of QScintilla defaults that meet a Kenforma chord)

The conflict test does not copy this table. It reads the live `QsciCommandSet` on the window's editor.

| Chord | Editor command | Kenforma command | Same command? |
|---|---|---|---|
| Ctrl+Z | Undo | Undo | yes |
| Ctrl+Y | Redo | Redo | yes |
| Ctrl+Shift+Z | not bound on Linux (macOS redo) | Redo | yes where both exist |
| Ctrl+Shift+T | Copy current line | PMI inspector | **no — conflict** |
| Ctrl+Shift+L | Delete line | not used | editor keeps it |
| Ctrl+L / Ctrl+T / Ctrl+D / Ctrl+U | line cut, transpose, duplicate, case | not used | editor keeps them |
| Home | Start of line | viewport Home only | different contexts |

Ctrl+B is not a binding. Box select is left-drag. The comment in `primary_chrome.py` that says Ctrl+B is box select is stale and is not a chord. Ctrl+Shift+B is a different chord: bound to Suppress on the window QAction.

### Code vs withdrawn notes

Read from `52521a08`, not from a planner note. The conflict test reserves only the confirmed holds (Ctrl+Shift+B, and L/R/C/A).

| Chord | Bound in the code | Withdrawn note | Mismatch |
|---|---|---|---|
| Ctrl+Shift+H | `CHORD_HOLE` = `Ctrl+Shift+H` on `_hole_action` (`&Hole…`). Tooltip and sheet: "Place a hole on the selected face". Palette title `Hole…`. Features menu comment: first-slice hole path, not a SW Hole Wizard | Hole Wizard | **Yes.** The code does not name a Hole Wizard |
| Ctrl+Shift+J | `CHORD_JARVIS` = `Ctrl+Shift+J` on the View toggle `&JARVIS`. Sheet: "Show or hide the JARVIS panel". Palette title `JARVIS` | (ignored) | **No.** The code is the binding |
| Ctrl+Shift+B | Window QAction `_suppress_action` / `CHORD_SUPPRESS` | Suppress / Unsuppress (U5 #2626) | **No.** Bound to Suppress |

### Reserved bindings

The conflict test includes this table. A resolution that binds one of these chords to a different command fails. The Home and PMI fixes do not use them.

| Chord | Command | Owner | On this main |
|---|---|---|---|
| Ctrl+Shift+B | Suppress / Unsuppress feature | U5 #2626 | Bound to Suppress. Do not give it to PMI or any other command |
| L | Line | #2602 | not armed here. Sketch active, key delivered to the 3D view, no modifiers. Own check in the conflict test |
| R | Rectangle | #2602 | same context. Own check |
| C | Circle | #2602 | same context. Own check |
| A | Arc | #2602 | same context. Own check |

L, R, C, and A do not overlap S, F, I, M, or Home. Ctrl+C and Ctrl+A stay editor copy and select-all. Source on that branch: `SKETCH_TOOL_LETTERS` in `kenforma/ui/viewport_keys.py` and the context-menu rows in `kenforma/ui/context_menu.py`. The sheet lists them as one row, `L / R / C / A` — `Line, Rectangle, Circle, Arc, while sketching`, so the painted count with U5's Ctrl+Shift+B row is 38.

## Conflicts to resolve

1. **Ctrl+Shift+T in the code editor.** Two commands, one context. The editor accepts the override, so PMI does not toggle and the line is copied. The sheet, INSTALL.md, and the PMI action all say PMI. SW, NX, and Fusion do not use this chord for an editor line-copy. Clear QScintilla `LineCopy` in `KenformaEditor` so the window chord is the only one. PMI stays `Ctrl+Shift+T`. It does not move to `Ctrl+Shift+B` (reserved for U5 #2626).
2. **Home row text.** `activate_home` on `52521a08` stays byte for byte. On the Drawing tab, Home shows the whole sheet. On the 3D view, Home restores the camera. The sheet row is the literal `Restore the camera in the 3D view, or fit the sheet on the Drawing tab`. `Home` is an allowed context branch next to `F`. A sheet-to-model key is a separate named command and is out of scope.

## Implementation plan (after approval)

UI seat. `kenforma/ui/drawing_context.py` and `tests/test_ui_drawing_context.py` are not in this plan, so there is no overlap with #2602 on those files. `activate_home` stays the function on `52521a08`. Sketch-letter files on #2602 stay untouched. The Home string is the one `HelpChord` for `CHORD_HOME` in `primary_chrome.py`. The stale "Ctrl+B is box select" comment is deleted by whichever later edit touches that comment, not by this spec.

| File | Change |
|---|---|
| `kenforma/ui/shortcut_registry.py` | New. Contexts and expected commands. Allowed context branches: `F`, then `Home`. Reserved: Ctrl+Shift+B (U5, one future sheet row) and L/R/C/A checked per letter, painted as one row `L / R / C / A` / `Line, Rectangle, Circle, Arc, while sketching` once armed. Ctrl+Shift+H and Ctrl+Shift+J come from the live hole and JARVIS actions. Sheet rows are `HELP_CHORDS`, not a copy |
| `kenforma/ui/primary_chrome.py` | Home action text becomes `Restore the camera in the 3D view, or fit the sheet on the Drawing tab` |
| `kenforma/ui/shortcut_sheet.py` | Paint from the registry's sheet rows (still `HELP_CHORDS`). Assert the Home literal |
| `kenforma/ui/editor.py` | Clear the LineCopy key (Ctrl+Shift+T) |
| `tests/test_shortcut_conflicts.py` | New, `display`. Fails on a duplicate in one context and on a sheet row that does not match the live binding, including the Home literal. Allowed context branches are `F` and `Home`. The editor half is the live `QsciCommandSet` from the window's editor (`standardCommands()`), not a copy of the audit table. Fails if a resolution takes Ctrl+Shift+B. Checks L, R, C, and A each on its own. Hole and JARVIS are the live actions. Drives the window; does not pin source text |

UI entry: **Help → Keyboard Shortcuts** (`Ctrl+?`). The behaviour change is Ctrl+Shift+T in the code editor. Home on a drawing still shows the whole sheet; the sheet row names both contexts.

## Out of scope

- A command that leaves the drawing sheet for the 3D model. `Ctrl+\` already toggles the 3D view. Home does not gain that side effect.
- Reserving `D` for Sketch Dimension. That letter belongs to #2602.
- A "While sketching" sheet group. It waits until #2602 arms the letters. The cap stays 40, and L/R/C/A remain one row (planned total 38 with U5's Ctrl+Shift+B row).

Shared registry: `HELP_CHORDS` stays the sheet list; palette shortcut strings stay (PMI remains Ctrl+Shift+T). `TARGETED_SUBSET` stays as it is if the new test does not read `docs/`, README, or CI YAML. `tests/test_shortcut_sheet.py` already covers INSTALL.md.

Hardware quick run: pending until the laptop display tier runs the new test on the tip.
