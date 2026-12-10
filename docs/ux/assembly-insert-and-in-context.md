# Assembly: Insert part… and Insert new part…

Owner: Kenforma UX. Conformed at 0a576d76. UI seat implements against this file.

Matrix row: **Top-down + bottom-up** (`docs/competitive-feature-matrix.md` L111,
must-have, 1 point). Issue #2762. Seat: UI. Launched by Planner for Lead 2.

This spec is the user-facing contract. The kernel and emit details that
already shipped live in `docs/design/sc-topdown-insert-part.md`. Where
they differ on a user-visible string, this file wins after UX conforms.

**Phase 1 (this PR):** Insert part… end to end.
**Phase 2:** Insert new part… (in-context). The command is present and
disabled until that slice ships. The wording below is what phase 2
must implement; it is not optional colour.

---

## 0. Today on main `5db6e3b3`

An assembly is a Python file. `Assembly.insert(path, name=…)` already
places a local `.kenforma` part at identity. `insert(..., context=)`
already binds a host face or datum for a child authored in context.
`PartInstance.set_pose` already writes placement. The U6 triad
(`#2635`) already moves an instance and commits through
`KenformaEditor.replace_spans`.

None of that is reachable from the assembly UI without typing. File →
New is a blank **Part**. File → Open Recent is not a part picker. The
assembly tree's empty space offers no menu
(`assembly_actions.context_menu_entries(None)` is `[]`). The instance
menu is Move / Transparent / Open.

The file is the model. The UI writes the same source the runner already
executes. It does not add a second in-memory assembly.

---

## 1. Principles

1. **The file is the model.** OK writes source. Esc writes nothing.
   One OK is one undo step. The viewport and the tree show what the
   last run built, not a shadow copy of the insert.
2. **Existing API only.** Insert part… writes `assembly.insert('…', name='…')`.
   Phase 2 writes the same call plus optional `context=` and, when the
   host is not at identity, `name.set_pose(...)` on the next line.
   No new public keyword, and no new file format, in either phase.
3. **Assembly only.** Both commands live on an open, saved assembly.
   A part document keeps the rows visible and disabled. A drawing hides
   them.
4. **Identity, then the triad.** Insert part… does not guess a pose.
   Instances land at the origin. The U6 triad then walks each new name
   so they do not stay stacked. Picked-face placement belongs to
   Insert new part… (phase 2), not to this dialog.
5. **First instance is not grounded.** Insert does not write
   `mate_fixed` or `.fixed()`. Grounding is a later mate, or the
   optional Mate-after-insert latch.
6. **Never by colour alone.** A disabled row keeps its icon and a
   tooltip that names the reason in one short sentence.

---

## 2. Where the commands live

Titles: `Insert part…` and `Insert new part…`.
Undo labels: `Insert part` and `Insert new part`.
Palette keys: `insert_part` and `new_part_in_context`.
Keywords (both): `insert`, `component`, `assembly`, `in context`,
`top-down`, `new component`.

| Surface | What appears |
|---|---|
| Command palette (Ctrl+K) | Both rows. Assembly context. |
| File menu | Both rows, immediately after Open Recent. |
| Assembly tree, empty space | The same two rows. |
| Assembly tree, on an instance | Unchanged: Move, Transparent, Open. |
| Primary toolbar | Neither. The bar stays at 11 / 12. |
| Keyboard sheet | Neither. No new chord. 38 / 40 stays. |

Glyphs (`primary_icons.icon_for`): `insert_part` is a part box with an
inbound arrow. `insert_new_part` is the same box with a plus. Palette,
File, and empty-tree rows carry those glyphs.

File → New stays a blank Part. This spec does not add File → New
Assembly.

---

## 3. Insert part…

Dialog title `Insert part…`. Modal `QDialog`. Esc and Cancel write
nothing. The buffer after Esc is byte-identical to the buffer before
the dialog opened.

### 3.1 When the command is available

| Document | Row | Reason (tooltip, exact) |
|---|---|---|
| Saved assembly | Enabled | *(empty)* |
| Unsaved assembly (`_file_path` is None) | Visible, disabled | `Save the assembly first, then insert a part.` |
| Part | Visible, disabled | `Open an assembly first, then insert a part.` |
| Drawing | Hidden | — |

Choosing the command while it is disabled posts the same sentence on
the status line and writes nothing.

### 3.2 The dialog

- **File.** A path field and a Browse… button. Browse is
  `QFileDialog`, filter `Parts (*.kenforma)`. The stored path is
  POSIX-relative to the assembly file's directory — the same string
  `insert` already takes. A RemotePart / `https` / `ssh` pin is out
  of scope (that stays the Python API).
- **Recent parts.** The same `recentFiles` list, capped at 10,
  filtered to files that are not this assembly and that assign
  `Part(` at module scope without constructing `Assembly(`. A recent
  assembly is omitted. Choosing a row fills the path; it does not
  insert until OK.
- **Instances.** Integer 1–99, default 1. One OK writes N `insert`
  lines. Names follow the existing rule `{stem}_{n}`
  (`bracket_1`, `bracket_2`, …), skipping names already bound in the
  file.
- **Mate after insert.** Checkbox, default off. When on, the existing
  Ctrl+M mate mode latches **after** the triad chain ends, with the
  first new instance selected. No mate call is written in the insert
  batch.
- **Placement on insert.** Not a field. Every new instance is identity
  (the origin). There is no "at the cursor" / "on the picked face"
  choice on this dialog. After OK the triad walks each new instance
  (section 5).
- **Note.** Exact: `Every new instance is identity (the origin). After OK the triad walks each new instance. Esc writes nothing.`

OK is disabled until the path field names an existing `.kenforma`
that is not this assembly.

### 3.3 What OK writes

Writer: `KenformaEditor.replace_spans(edits, *, label, source_undo=None)`.
Label: `Insert part`. Never `setText`. One OK is one undo step.

Place the new lines after the last module-scope
`{assembly}.insert(...)` on that assembly variable, or after the
`Assembly(...)` call when there is none. The receiver is the author's
assembly name, not a hard-coded `assembly`. Paths are the POSIX
relative string. Units already in the file stay; insert writes none.

Before:

```python
housing_1 = assembly.insert('housing.kenforma', name='housing_1')
```

After Insert part… of `bracket.kenforma`, count 2:

```python
housing_1 = assembly.insert('housing.kenforma', name='housing_1')
bracket_1 = assembly.insert('bracket.kenforma', name='bracket_1')
bracket_2 = assembly.insert('bracket.kenforma', name='bracket_2')
```

Re-run equals two typed inserts. `housing_1` is unchanged. No
`translate`, `rotate_*`, `set_pose`, or `mate_*` line is written in
this batch.

### 3.4 Status after OK

Same conjunction family as `Deleted L1 and L2.`:

- One: `Inserted bracket_1.`
- Two: `Inserted bracket_1 and bracket_2.`
- Three or more: `Inserted bracket_1, bracket_2, and bracket_3.`

The line posts after the write, before the triad chain starts.

---

## 4. Insert new part… (phase 2)

Panel title `Insert new part…`. Same assembly-only / saved-file gates,
with the word **part** replaced by **new part** in the two disabled
reasons:

- `Open an assembly first, then insert a new part.`
- `Save the assembly first, then insert a new part.`

Until phase 2 ships, the row stays in its slot, disabled, with
`Insert new part isn't in this build yet`. The menu never hides it
and never reflows. No slice code appears in that tooltip.

Phase 2 is a **non-modal** panel (never `exec()`), because the
viewport must stay live for a host pick.

### 4.1 Fields

- **Part name.** Default `Part`, then `Part_2` if that stem exists
  beside the assembly.
- **Save path.** Default `{assembly_dir}/{slug}.kenforma`.
- **Start sketch on (optional).** Display value `housing_1 › Boss1.top`
  or `housing_1 › XY`. Empty means zero slots (bottom-up: file +
  `insert` only). A clear control empties the slot.

The new file is the blank Part template with `Part(name=…)` set to
the chosen name and `# Classification: UNCONTROLLED` kept. Creating
the file is a disk write, not `replace_spans`. Undo does **not**
delete that file. The file is written on OK, not while the panel is
open. A second Insert new part that would overwrite a non-template
file refuses: `cover.kenforma already exists. Pick another name.`

### 4.2 Which assembly geometry the new part may use

Only a **named planar face** or a **datum plane** on a **local**
instance already in the file.

| Kind | Shown as | Written as |
|---|---|---|
| Named planar face (including `Boss1.side_N` this slice) | `housing_1 › Boss1.top` | `context={'sketch_plane': ('housing_1', 'Boss1.top', 'face')}` |
| Host datum `XY` / `XZ` / `YZ` | `housing_1 › XY` | `context={'sketch_plane': ('housing_1', 'XY_plane', 'plane')}` |

Preselection fills the field when the current selection is a legal
host. A pick button hides the panel, arms one-click pick, and posts
`Click a named planar face or datum plane. Esc returns to Insert new part.`
Esc during pick restores the panel and leaves the field as it was.

**Refused, exact text** (write nothing; stay in pick mode):

- Edge of any form: `Edges cannot be bound yet: every edge id is a list index.`
- Occurrence index: `Boss1.occ_2 is an occurrence index. It renumbers when the host changes. Bind a named face, not occ_N.`
- Ambiguous repeated stem: `Rib names more than one feature on housing_1. It rebinds if another Rib is added before it. Bind a named face, not a repeated name.`
- Canonical bounding-box face: `+Z is the bounding-box face. Bind a named face (Boss1.top), not a canonical direction.` Same sentence for `-Z`, `+X`, `-X`, `+Y`, `-Y` with that token in the first word.
- Cylinder: `housing_1 (Housing): Boss1.side is a cylinder, not a plane. A sketch has to sit on a planar face — a cylinder has an axis, not a plane.`
- Second host on the same child: `cover_1 binds housing_1 and base_1. Bind one host per new part.`
- Buffer changed since the last run: `Run the assembly first, then insert a new part on housing_1.`
- Host not solved: `housing_1 is not solved (the mate solver did not converge). Fix the mates, then insert a new part on it.`
- Host not yet inserted: `cover_1 cannot bind housing_1: housing_1 is not inserted above cover_1. The host insert must precede the child.`
- Self-bind: `cover_1 cannot bind itself. The host insert must precede the child.`

A RemotePart host, a vertex, and guessing a plane from an axis do not
fill the field.

### 4.3 How the reference is written

The assembly stores names, not a copied B-rep. `context=` is the
existing `Assembly.insert` keyword.

Host at identity:

```python
cover_1 = assembly.insert(
    'cover.kenforma',
    name='cover_1',
    context={'sketch_plane': ('housing_1', 'Boss1.top', 'face')},
)
```

Host at a non-identity solved pose — same `replace_spans` batch, next
line, `repr(float)` in the assembly's units (not the triad's
4-decimal form):

```python
cover_1 = assembly.insert(
    'cover.kenforma',
    name='cover_1',
    context={'sketch_plane': ('housing_1', 'Boss1.top', 'face')},
)
cover_1.set_pose(12.3456789 * mm, 0.0 * mm, 0.0 * mm, 0.0 * degree, 0.0 * degree, 37.123456789 * degree)
```

The `set_pose` copy is a snapshot. A later Move of the host does not
carry the child.

Zero slots (bottom-up) writes the one-line `insert` and no `context=`.

After OK: save the assembly, open the new file as the active
document, arm Sketch on Plane already placed. Status:

- Bound to a face: `cover_1 is empty. Sketch on Boss1.top to give it a shape.`
- Bound to a datum, or zero slots: `cover_1 is empty. Sketch on XY to give it a shape.`

The first accepted sketch on a face slot writes, on the **child**
buffer:

```python
@part.sketch(part.plane_from_face(context['sketch_plane'], name='sketch_plane'))
def Sketch1(sk):
    pass
```

A datum-bound or zero-slot first sketch writes the same `name=`
for parity with the face line (or `XZ_plane` / `YZ_plane`):

```python
@part.sketch(part.XY_plane, name='sketch_plane')
def Sketch1(sk):
    pass
```

Insert new part does not start the triad. Mate after insert is not
offered. Status after OK, before the child opens:

- Bound: `Inserted cover_1 on housing_1 › Boss1.top.`
- Zero slots: `Inserted cover_1.`

---

## 5. Placement after Insert part… (the triad chain)

After a successful write and one run, start the U6 triad on the
**first** new instance. Committing that Move starts the triad on the
next new name, in insert order, through all N. Each Move is its own
undo step. Count 1 is a chain of length 1.

N instances therefore do not sit stacked at the origin with only the
first one movable.

### Esc at each step

| Step | Esc does |
|---|---|
| Insert part… dialog | Cancel. Writes nothing. Buffer byte-identical. |
| Insert new part… panel (phase 2) | Cancel. Writes nothing. No new file on disk. |
| Host pick mode (phase 2) | Leaves pick mode. Restores the panel. Slot unchanged. No insert. |
| Triad on instance *k* of N, before that Move commits | Ends the chain. The current Move writes nothing. Already committed Moves stay. Instances *k…N* stay at the origin. Status: `Placed {k-1} of {N}. {rest} are at the origin.` |
| Last Move commits | Chain ends. No further triad. No `Placed` line. |
| Mate mode after the chain | Existing mate-mode Esc. Insert and every committed Move stay. |

Conjunctions for the leftover names match delete: one leftover uses
`is`; two use `and`; three or more use commas and `and`.

Examples:

- After committing `bracket_1` then Esc: `Placed 1 of 3. bracket_2 and bracket_3 are at the origin.`
- Esc on the first triad with no Move yet: `Placed 0 of 3. bracket_1, bracket_2, and bracket_3 are at the origin.`

Esc never deletes the new instances. The insert itself is already
one undo step.

---

## 6. Undo

One OK → one `replace_spans` → one Ctrl+Z restores the previous
assembly buffer byte for byte. `editor.is_modified()` is true after
the write. Redo restores the written buffer.

The command does not push `Part._undo_stack` and does not push
`ChromeUndoStack`.

A new part file (phase 2) is not removed on undo.

---

## 7. Error strings (Insert part…, exact)

Each refusal writes nothing. The status line shows the sentence.
Tests pin with `==`.

| When | Sentence |
|---|---|
| Part document | `Open an assembly first, then insert a part.` |
| Unsaved assembly | `Save the assembly first, then insert a part.` |
| Source does not parse | `{msg} on line {lineno} of this file.` plus `The part cannot be placed in source that does not parse. Fix the error and run again (F5).` |
| No `Assembly(...)` in the file | `This file has no Assembly to add a part to.` |
| Chosen path is this assembly | `That file is this assembly. Pick a part.` |
| Path is not an existing `.kenforma` | `Pick an existing .kenforma part.` |
| Path cannot be made relative to the assembly directory | `Pick a part next to the assembly, or in a folder under it.` |
| Count outside 1–99 | `Insert between 1 and 99 instances.` |
| Span changed under the writer | `The code at that span changed. Nothing was written.` |
| Insert new part, this build | `Insert new part isn't in this build yet` |

Phase 2 refusals are in section 4.2.

---

## 8. Out of scope

File → New Assembly. Edit in place (L112). Remote / controlled
cross-repo insert from the dialog. Writing mates inside the insert
undo. A new chord or a twelfth toolbar button. A document tab bar.
Recent-part thumbnails. Drag-and-drop from the OS. Insert a
subassembly from the dialog. Binding an edge. The same two rows on
the empty-viewport right-click. Grounding the first instance on
insert. Placement at the cursor or on a picked face for Insert
part… (that is the triad, then phase 2).

---

## 9. Acceptance

Plain tests (no Qt) in `tests/test_ui_insert_part.py` and
`tests/test_ui_insert_part_source.py`:

1. Insert of `bracket.kenforma`, count 2, writes the two `insert`
   calls in section 3.3 on the author's assembly variable, after the
   last existing insert.
2. Existing names are skipped (`bracket_1` already bound →
   `bracket_2`).
3. Esc / a cancelled plan leaves the buffer byte-identical.
4. One `replace_spans` with label `Insert part`. One undo restores
   the previous buffer. `setText` is not called.
5. Every refusal in section 7 writes nothing.
6. Recents omit assemblies, this assembly, and non-`Part(` files.
7. File / palette keys and titles. Palette key `new_part_in_context`.
   Keywords include `in context` / `top-down` / `component` /
   `new component`. Empty-tree rows. Instance menu unchanged.
   Glyphs `insert_part` / `insert_new_part`. No `PRIMARY_TOOLBAR` /
   `HELP_CHORDS` growth.
8. Insert new part is present and disabled with
   `Insert new part isn't in this build yet`.

Offscreen UI test in `tests/test_ui_insert_part_dialog.py`:

9. The dialog title is `Insert part…`. Browse filter is
   `Parts (*.kenforma)`. Count defaults to 1 and accepts 1–99.
   OK with a path and count 2 yields that plan. Esc / Cancel
   rejects and yields no plan.

Display (later, not this slice's gate): triad chain, `Placed k of N.`,
Mate after insert, and the Insert new part panel.
