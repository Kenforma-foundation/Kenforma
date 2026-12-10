# NX import checklist

**Owner:** QA seat (docs/team-plan.md §2, seat Q; §3 item 6).
**Supersedes nothing.** `docs/step_round1_checklist.md` is the per-part
Round 1 walkthrough and stays as it is. This document is the procedure
around it: what a machine checks before anybody opens NX, what is left
for a person, and how to record the answer.

---

## 1. Why there are two halves

The Round 1 checklist has never been run. ROADMAP has carried it as the
last big unverified item since May, and the reason is not neglect — it
needs a licensed NX seat and an afternoon, which is a scarce thing to
spend on questions a script can answer.

Most of what it asks is not a judgement call. *Does the header declare a
unit. Is the solid closed. Is an ITAR part refused.* Those are yes/no
facts about bytes on disk. What genuinely needs a person is the rest:
does the geometry look like the part, are the named faces where the
drawing says, does a 4-inch dimension measure 4 inches in a real reader.

So the work splits:

| | who | where |
|---|---|---|
| **Pre-flight** — structure, units, shells, the ITAR gate | CI, every PR | `tests/test_step_nx_preflight.py` |
| **Import session** — geometry, faces, dimensions, tolerances | a person, in NX | `docs/step_round1_checklist.md` + §4 below |

The pre-flight failing means NX will reject or misread the file, and the
session should not start. The pre-flight passing means the session starts
from a file that is at least structurally sound — which is the only thing
it was ever reasonable to ask a script for.

---

## 2. The pre-flight, and what each check is standing in for

`tests/test_step_nx_preflight.py`, marked `occ`, 136 test items over the
21 shipped examples that export as a Part. It runs in about 9 seconds in
the `occ` CI job and on the laptop.

| check | what NX does if it fails |
|---|---|
| **Schema is AP203/AP214** | A reader that does not know the schema will not open the file. |
| **A metric `LENGTH_UNIT` is declared** | With no unit in the header, NX imports at an arbitrary scale. |
| **Declared unit agrees with the geometry** | The classic disaster: geometry in metres, header saying millimetres. Imports 1000× too small and looks entirely plausible until somebody measures a hole. |
| **`CLOSED_SHELL` present, no `OPEN_SHELL`, no `SHELL_BASED_SURFACE_MODEL`** | An open shell imports as a sheet body: no mass properties, no booleans, no machining. It opens fine and is useless. |
| **At least one `ADVANCED_FACE`** | A structurally valid file with no faces is an empty model. |
| **ITAR examples refused without `allow_itar`, and no file written** | A gate that fails open is worse than no gate. |
| **ITAR examples export *with* `allow_itar`** | A gate that fails closed blocks the deliberate path. |
| **An uncontrolled part is not gated** | Same, in the other direction. |

### One detail worth keeping

The scale check measures **`VERTEX_POINT` coordinates only**, not every
`CARTESIAN_POINT`. A STEP file is full of points that are not on the
solid: every `AXIS2_PLACEMENT_3D` carries an origin, and that origin sits
wherever the local frame was defined. `coffee_mug.kenforma` has two at
z = −609.6 mm — exactly −24 inches, a revolve axis frame — while the mug
is 101.6 mm tall. Measuring every point called that a 6× scale error;
measuring vertices puts it at 1.00.

Across the 21 exporting examples the vertex measure agrees with the
part's own `bbox_si()` to within 10% — 1.00 for twenty of them, 0.90 for
`volute_casing`, whose extreme lies on a smooth surface rather than at a
vertex. The assertion band is 0.5–2.0, so there is better than 40%
headroom, and a unit error (10×, 25.4×, 1000×) is caught with orders of
magnitude to spare. Verified by mutation: rewriting a real export's
header from `.MILLI.` to bare `.METRE.` gives ratio 1000 and fails;
`.CENTI.` gives 10 and fails; deleting the unit fails with its own
message.

### Running it by hand

```bash
# In an environment with pythonocc-core:
python -m pytest tests/test_step_nx_preflight.py -q

# Or just the gate:
python -m pytest tests/test_step_nx_preflight.py -q -k ITARGate
```

---

## 3. What the pre-flight does *not* cover

Stated plainly, because a green pre-flight is easy to mistake for a
validated export:

- **Geometric correctness.** Nothing here knows whether the shape is the
  shape you meant. A part that exports as a structurally perfect closed
  solid of the wrong geometry passes every check above.
- **Named faces.** STEPCAF face names are Round 2 (`step_round1_checklist.md`
  §"Deferred"); nothing checks that a face called `Boss1.top` arrives in
  NX under any name at all.
- **Tolerances and PMI.** Not exported yet.
- **Assemblies.** `export_step` takes a Part. Five shipped examples are
  assemblies (`angle_bracket`, `bolt_stack`, `engine_mount`,
  `rocker_arm`, `transparency_demo`) and have no STEP path through this
  test. Their export is a separate piece of work.
- **Whether NX actually opens it.** No reader runs in CI. Everything here
  is inference from the file's structure against the standard.

---

## 4. The import session

Do this when the pre-flight is green and something has changed in the
export path — a new feature kind, a change to `kenforma/export/step.py`,
or before a release.

**Before you start.** Confirm CI's `occ` job is green on the commit you
are exporting from. If the pre-flight is red, fix that first; the session
will only rediscover it more slowly.

**1. Generate.**

```bash
conda activate kenforma
python scripts/generate_step_round1.py     # writes step_round1_output/
```

**2. Work `docs/step_round1_checklist.md`.** It has the per-part
"Verify" lists and the common section. Mark each ✓ / ⨯ / ⚠ and write a
one-line note for anything that is not ✓ — file, face, coordinate,
measured value against expected.

**3. Measure at least one known dimension per part** against the source
`.kenforma`. This is the check the pre-flight cannot do and the one most
likely to catch a real defect. A 4-inch bolt circle should measure
101.6 mm.

**4. Record the result** as `docs/nx-session-YYYY-MM-DD.md`: the commit
exported from, the NX version, one line per part, and every ⨯ or ⚠ with
its note. A session with no findings is still worth recording — "clean at
`abc1234`" is the sentence that lets the next person skip re-verifying
what has not changed.

**5. File what you found.** Each ⨯ becomes a work item for seat 2 (the
OCC/B-rep seat). Anything the pre-flight *should* have caught but did not
is a QA item: tell the QA seat and it becomes a new assertion here, so
the same defect cannot reach a person twice.

---

## 5. ITAR

Three shipped examples are ITAR-classified: `nozzle`, `turbine_vane`,
`turbopump_impeller`. The pre-flight asserts that all three are refused
by `export_step` without `allow_itar=True`, and that no file is written
when they are refused.

**Do not carry their STEP files off the machine.** If a session needs
them, export with `allow_itar=True` into a local scratch directory,
verify, and delete. `.gitignore` already keeps `turbine_vane.kenforma`
out of the repo; the exported geometry deserves the same care and has no
such automatic protection.
