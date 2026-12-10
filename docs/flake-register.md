# Flake register

Owned by QA (`docs/team-plan.md` §3 item 4, test hygiene). This is a
diagnostic ledger, not a skip list: **nothing here is skipped,
disabled, or marked `xfail`, except a rule-3 quarantine** (Andrew,
2026-10-02 / 2026-10-31: `@pytest.mark.quarantine(issue="#N")` as
a non-strict xfail, plus a ticket, removed when the ticket closes;
policy in `docs/ci-quarantine.md`). An entry exists so the next person who sees
the same test fail once does not have to re-derive whether it is a known,
understood timing sensitivity or a new bug — and so a pattern across
entries (the same fixed timeout, the same resource, the same job shape)
gets noticed instead of re-discovered per incident. `xfail(strict=True)`
remains the only sanctioned "known broken" (`docs/handoffs/seat-qa-
2026-09-07.md` §2.7); this is for the different case of a test that is
*not* broken — it asserts something true — but has a resource- or
timing-dependent margin that a shared, contended machine can exceed.

An entry is closed (moved to §2) once the owning seat lands a fix, or
QA/the lead decide the margin is fine as-is and say why.

## 1. Open

### `tests/test_ui_sketch_typed_dimension_display.py::test_not_created_status_sticks_after_real_auto_run_on_extrude` — xvfb quick: Edit diverged replaces the sticky not-created status (#3613, quarantined 2026-11-01)

Fails on hardware quick's xvfb display tier for unrelated PRs (#3581, #3605, #3584, #3606); passes on the real display in main full 41366669456. Owner: UI seat. Details and runs in #3613.

### Heap corruption in the Qt/PyQt object lifecycle — `tests/test_ui_shortcuts.py` is the detector, not the cause

**Renamed, 2026-09-09**, per the UI seat's own request in the entry
below: the original title tied this to one parametrize case
(`[_close_action]`) and to a `QAction` use-after-free, and both are now
established wrong — see "It is not a `QAction` use-after-free" below.
The defect is heap corruption somewhere in the Qt/PyQt object lifecycle;
`test_ui_shortcuts.py` merely touches the most `QAction`/`QKeySequence`
memory per second of anything in the suite, so it surfaces there most
often. Kept as one entry rather than split, since every occurrence below
is the same underlying corruption read from a different site.

**Owner:** seat 5 (UI), diagnostic only — nothing to fix without a crash
signature. QA does not rewrite another seat's test.

**The family, named plainly: a stale sip wrapper from a window another
file built.** `findChildren(QAction)` does not filter on the C++ type
— PyQt's sip layer returns whichever wrapper is already registered for
an address and only checks the Python-side type afterwards, so a
`QAction` wrapper that outlives its C++ object can be handed back by a
*different* window's `findChildren` once something reuses that
address (#427's mechanism, below). The detector is therefore never a
fixed file: it is whichever `tests/test_ui_*.py` test happens to walk
a fresh window's actions after enough earlier windows have died —
established across #367 (first occurrence), #404/#405 (ruled out a
plain `QAction` use-after-free, found the type confusion instead),
#416 (named the dock's `toggleViewAction` as a holder and found the
crash needs *history*, not concurrency), #423 (teardown hygiene,
eliminated as a cause, measured the true serial rate at 92%), and
#427 (the mechanism itself — three holders, a partial fix taking the
rate from 11/12 to 5/12, still open).

**Registered worker-crash file pattern** (`scripts/classify_worker_crash.py`
reads this so the register stays the single source — see that script's
own docstring): matched by glob, not an enumerated list, because the
mechanism above makes any file in the family a possible detector —
two names already proved too narrow once. Examples observed so far,
not a closed list: `test_ui_shortcuts.py` (#367, the busiest — 60
`QAction`s walked per test), `test_ui_feature_gizmo_wiring.py` (#368),
`test_ui_face_highlight_wiring.py` (#427), `test_ui_radial_menu_wiring.py`
(job 110636996935), and `test_ui_mainwindow.py` (job 110499805567,
CI 37156092458).
Adding a newly-observed file to this prose as another example is still
worth doing for a human reader, even though the pattern itself already
covers it.

<!-- known-crash-file-pattern: tests/test_ui_*.py -->

**Serial-tier sightings, hardware `full`, `QT_QPA_PLATFORM=offscreen`.**
Both on the laptop runner (`aduggleby`), GPU/display/latex tier
(`-n 1 --dist worksteal`), during the `window` fixture's
`KenformaMainWindow()` → `_setup_menu`. xdist reported
`worker 'gw0' crashed while running '<nodeid>'`, replaced the worker,
and the step stayed red. The same jobs also carried the triad
`GLError` (`test_ui_triad_paint.py`, #2942 d); that is a separate
failure and is not this entry.

* **job 110636996935**, 2026-10-02, run 36942496410, main `c5397308`.
  `tests/test_ui_radial_menu_wiring.py::test_the_palette_hands_back_its_own_entry_not_the_ring_item`
  at the `window` fixture (line 284). `Fatal Python error: Segmentation
  fault`, current thread at `kenforma/ui/mainwindow.py` line 13291 in
  `_setup_menu`, from `__init__` line 297. Then
  `[gw0] node down: Not properly terminated` and
  `replacing crashed worker gw0`. Serial tier, offscreen.

* **job 110499805567**, 2026-10-01, run 36900988211, main `6720750a`.
  `tests/test_ui_mainwindow.py::TestBranchesTheFirstPassMissed::test_rebuilding_the_recent_menu_before_it_exists_is_a_no_op`
  at the `window` fixture (line 164). Same stack shape:
  `mainwindow.py` line 13286 in `_setup_menu` (from `_box_filter_menu`
  line 10876, from `__init__` line 297). Serial tier, offscreen.

**One exact file outside the glob: `tests/test_drawing_menu.py`**
(added 2026-09-27, QA). This file is not `tests/test_ui_*.py`, but its
`_open` helper builds a real `KenformaMainWindow` (under `without_gl`)
for every test. So it is the same kind of detector the mechanism above
predicts: a test that builds a fresh window after earlier windows in
the same worker have died. The add is **deliberately narrow, per Lead
2's ruling (2026-09-27 19:15 CT, option (a))**: one exact file on its
own marker line, not a wider glob such as `tests/test_drawing_*.py`.
Every other file outside `tests/test_ui_*.py` still classifies as
`REGRESSION` when a worker crashes on it, even a file that also builds
a window. Three sightings, all on `kf-runner-gpu2`, hardware `quick`
(`pytest -n 8`, pure-Python tier):

* **#2750**, 2026-09-27 18:16 CT, run 36357457785 attempt 1, job
  108727911321 (PR head `1fc94ccf`, merge `f75f380f`).
  `test_drawing_menu.py::test_palette_only_rows_stay_in_ctrl_k`:
  `Fatal Python error: Segmentation fault`, current thread at
  `kenforma/ui/mainwindow.py` line 10659 in `_setup_menu` (on that
  tree, `em.addAction(act('Export &STEP…', ...))`), from `__init__`
  line 286, from `tests/test_drawing_menu.py` line 128 in `_open`, from
  line 775 in the test. Then `[gw2] node down: Not properly terminated`
  and `replacing crashed worker gw2`. The lead reran it.
* **#2743**, 2026-09-27 18:38 CT, run 36356401844 attempt 1, job
  108724882140 (PR head `4af0624b`, merge `22bf198f`).
  `test_drawing_menu.py::test_every_verb_and_bucket_row_is_on_the_menu_or_runs_from_ctrl_k`:
  the same stack shape. `mainwindow.py` line 10616 in `_setup_menu` (on
  that tree, `edit_menu.addAction(self._undo_action)`), from `__init__`
  line 286, from `test_drawing_menu.py` line 128 in `_open`, from line
  900 in the test. Then the same `[gw2] node down` and `replacing
  crashed worker gw2`.
* **#2671**, run 36360801568 (created 2026-09-27 19:04 CT; the crash
  itself at 19:10 CT), attempt 1, job 108737478414 (PR head `10db57d0`,
  merge `13d94702`).
  `test_drawing_menu.py::test_drawing_menus_show_tooltips`: the same
  stack shape. `mainwindow.py` line 10616 in `_setup_menu` (on that
  tree, `edit_menu.addAction(self._undo_action)`), from `__init__` line
  286, from `test_drawing_menu.py` line 128 in `_open`, from line 730 in
  the test. Then the same `[gw2] node down` and `replacing crashed
  worker gw2`.
* **#3101**, 2026-10-02, hardware full 37090115498 job 111108470279
  (main `6f5ded19`) and hardware quick. The same node,
  `test_drawing_menu.py::test_drawing_menus_show_tooltips`, now past
  `_open`: `Fatal Python error: Segmentation fault` in
  `kenforma/ui/drawing_context.py` around line 914,
  `_apply_history_button_focus`, then `[gw2] node down`. #3112
  restores the `toolTipsVisible()` pin, removes the #3103
  quarantine marker, and leaves this node **unmarked**, so
  hardware quick's Pure-Python step (`pytest -n 8`,
  `-m "not occ and not gpu and not display and not latex"`) is
  the step that collects it — the step that crashed. It is not
  on `QUICK_XVFB_EXTRA`. The GitHub issue stays open until a
  main hardware-full run shows this node PASSED with 0 node-down.
* **CI 37156092458**, 2026-10-03, targeted subset (`pytest -n 4`,
  `QT_QPA_PLATFORM=offscreen`).
  `tests/test_ui_mainwindow.py::TestToolbarUndoRedoBesideRun::test_editor_focus_toolbar_follows_editor_not_part`
  at the `window` fixture. `Fatal Python error: Segmentation fault`
  in `kenforma/ui/qt_alive.py` `apply_no_focus` (`setFocusPolicy`),
  from `apply_history_action_no_focus` ← `populate_toolbar` ←
  `_begin_blank_document` ← `KenformaMainWindow.__init__`, then
  `[gw0] node down`. QA2 identified this as the #3136 address-reuse
  family: sip interned a stale `QToolButton` at a reused address,
  `sip.isdeleted` was False. Not quarantined; product fix in #3165.
* **Hardware quick 37162799603**, 2026-10-04, xvfb/llvmpipe display
  tier on #3165 tip `f153f64f`.
  `tests/test_ui_centre_rectangle_display.py::test_a_centre_rectangle_writes_midpoint_sides`
  `Fatal Python error: Segmentation fault` in
  `kenforma/ui/sketch_normal_to.py` `lerp`, from pytestqt
  `_process_events`. **Branch-caused:** this PR added
  `window.deleteLater()` to `closing()`, which destroyed the window
  while the 300 ms entry tween was still live (Lead ruling). Not a
  main flake. Tween is now parented to the viewport and stopped on
  close; `closing()` no longer `deleteLater`s. Stays open until
  hardware quick on this PR is green.

The first three crash while the window builds its menus, at a `QAction`
being added. That matches the `QAction`/window-history type confusion
above. No stack gets past `_open` into the test's own body. The
fixture `tests/fixtures/worker_crash_logs/known_crash_drawing_menu.log`
is trimmed from the #2750 job log. #3101 is a later stack on the
same node, after `_open`, on the drawing toolbar rebuild.
`tests/fixtures/worker_crash_logs/known_crash_drawing_menu_glued_fatal.log`
is trimmed from hardware full 39289784814 job 118187114651 (#3457):
the Fatal line and `[gw7] node down` are glued onto pytest `-q`
progress dots, and the current thread is only pytest/xdist frames.
A registered-file `FAILED … worker 'gwN' crashed while running` line
is still `KNOWN_CRASH`. `[gwN] node down` is matched anywhere on the
line, not only at column 0, so a dotted node-down with zero
FAILED/ERROR lines is the same `KNOWN_CRASH` as a bare node-down
(this entry's "no test body on the stack" case). That widening is
pinned by `test_glued_progress_dots_node_down_alone_is_known_crash`.

<!-- known-crash-file-pattern: tests/test_drawing_menu.py -->

**Observed:** 2026-09-08, on the lead's integrated verification run of
main `8819cfa` plus thirteen merged PRs (#215, #234–#245): conda `occ`
env, PyQt6, `QT_QPA_PLATFORM=offscreen`, `pytest -n 4` — `pytest-xdist`
worker `gw1` **died** (the process, not the test) while running this
case. Not an assertion failure and not a hang: the worker simply stopped
reporting. The file passed alone, three runs of 22/22. A full suite
rerun afterward was clean: 8,457 passed, 27 skipped.

**Why this test, plausibly.** The `window` fixture is function-scoped
and builds a real `KenformaMainWindow()` — full GL viewport, editor,
docks — for every parametrize case, so this one test file constructs the
whole window repeatedly under offscreen Qt with a software (llvmpipe)
GL context. Llvmpipe is a CPU rasterizer sharing the same cores the
other seven `-n 4` workers are computing on; a crash in a native
library (Mesa, Qt's platform plugin) shows up as a dead process, not a
Python traceback, which is consistent with what was observed.

**Attempted, did not reproduce.** Ran the same combined tier (`not gpu
and not latex`, `-n 8`, this sandbox's own conda `occ` + PyQt6 +
llvmpipe env) three times: 8,437 passed, 0 failed, no crash, each time.
This sandbox is 4 cores oversubscribed at `-n 8` rather than whatever
core count the lead's run used at `-n 4` — contention shape differs, so
a clean result here does not clear the laptop of the same risk. No core
dump or Qt fatal message captured; nothing crashed to capture one from.

**Second occurrence, 2026-09-08 ~19:00 UTC.** The lead's next integrated
run hit the same class again — this time `[_run_action]`, not
`[_close_action]` — after #252 (a window-teardown helper) and #274
(removing close-as-commit) both merged. Still passes alone. **Rules out
both as the cause**: the crash predates both and recurs on a different
parametrize case of the same test, pointing at the shared mechanism
(function-scoped `window` fixture, real GL viewport, llvmpipe, `-n 4`)
rather than at either PR's own change. Two samples now, two different
`SHARED_ACTIONS` entries, same file, same fixture — a pattern, not a
coincidence, even though QA still cannot force it to reproduce.

**For the UI seat:** two one-off native-process crashes under parallel
`MainWindow` construction on software GL, on different cases of the
same parametrized test. The UI seat owns the next look — QA's own
attempts (3 tries, `-n 8`, own llvmpipe env) stay clean every time, so
this needs either the laptop's own core count/scheduling shape or
instrumentation (a core dump, or Qt's own fatal-message handler) that
QA's black-box `pytest` runs cannot capture from outside.

#### Reproduced, with a signature — UI seat, 2026-09-08

The UI seat took the next look QA asked for above, and it **does**
reproduce in that seat's cloud sandbox. Four things came out of it, and
the last two are the useful ones because they say what it is **not** —
including, with regret, the hypothesis this entry has carried from the
start.

**1. It reproduces, at about one run in three.** `pytest tests -k "ui_
or mate or assembly_context" -n 8`, python 3.12, PyQt6
`QT_QPA_PLATFORM=offscreen`, 4 cores: crashes in **4 of 12** runs.
`tests/test_ui_shortcuts.py` **alone** under `-n 8`: 0 of 6. That file
plus `test_ui_mainwindow.py`: 0 of 6. So it needs the wider mix, which
is why nobody caught it by re-running the file.

**2. A native stack, twice, at one line.** With `PYTHONFAULTHANDLER=1`:

    Current thread (most recent call first):
      File "tests/test_ui_shortcuts.py", line 90 in shortcut_map
      File "tests/test_ui_shortcuts.py", line 122 in test_the_shortcut_still_exists

and on the second capture, line 90 again from
`test_no_key_sequence_is_bound_to_two_actions`. Line 90 was
`for sequence in action.shortcuts():` — a **use-after-free of a
`QAction`** returned by `findChildren`, reached from two different
tests.

*(Line numbers, corrected by the successor session, 2026-09-09.
**The stack above is against `a679e44`, not against the tree.** The
`without_gl` fixture and the two tests that assert it — shipped in the
same PR that wrote this entry — went in above `shortcut_map`, so the
capture's own file had already moved by the time it was recorded here.
On `main` today the loop is **`tests/test_ui_shortcuts.py:101`**,
`shortcut_map` starts at 97, and `test_the_shortcut_still_exists` is
at 164; line 122 is now a docstring in a different test. The file has
not changed since, so these hold until it does. Whoever runs the
valgrind step: read `shortcut_map`, not a line number.)* That also explains why the crashing case keeps changing: this
file walks 49 `QAction`s on every one of its tests, so it is the
suite's most Qt-object-touching loop and therefore the *detector*, not
necessarily the cause.

**3. A crashed worker can pass silently.** In one run two workers died
(`gw7`, `gw1`) and the summary still read `1256 passed` — xdist rerun
the tests elsewhere and the only trace was a `[gwN] node down` line in
the scroll. That is the reason this went unnoticed for so long, and it
is worth QA's attention independently of the crash:
`--max-worker-restart=0` would turn a dead worker into a failed run
instead of a line nobody greps for.

**4. Software GL is not the cause — the entry's own hypothesis above
is wrong.** Two independent checks. In this sandbox the GL context is
never created at all: offscreen prints `QOpenGLWidget is not supported
on this platform` and the widget reports `context() is None` and
`isValid() is False` — and the crash still happens, so it cannot be
llvmpipe teardown *here*. And building this file's window **without**
the 3D viewport (the fix suggested for it) cut the rate but did not
remove it: **2 crashes in 32 runs** rather than 4 in 12. Worth having,
and shipped, but a mitigation and not a cure.

**Also tried, did not reproduce:** twelve build-show-close cycles of a
real window in one process; destroying three closed windows *during*
another window's `findChildren(QAction)` walk, which was the most
promising ordering hypothesis. Neither crashed. Memory was not the
cause either — 14.5 GB free, no OOM in `dmesg`.

**Still open**, and it is the UI seat's: what frees that `QAction`.

#### It is not a `QAction` use-after-free, and it is not about `-n 8` — UI seat, 2026-09-09

The successor session took the valgrind step this entry asks for, and
the first two things it found made the run unnecessary to *start* it.
Everything below is on `main` at `0c40207`, python 3.12, PyQt6
`QT_QPA_PLATFORM=offscreen`, 4 cores.

**1. It reproduces serially, better than it does under `-n 8`.**
`pytest tests -k "ui_" -q` — no xdist at all — crashes **8 times in
14**, in about 40 seconds a run. The `-n 8` figure this entry is built
on was 4 in 12. Two consequences, and the second is the useful one:

* **every "contention shape" argument above is moot.** Not llvmpipe
  contention, not oversubscribed cores, not `-n 4` versus `-n 8`, not
  the lead's core count. There is one process. This entry has spent
  three sessions reasoning about a variable that is not in the system.
* **valgrind and gdb become affordable.** A single 40-second process at
  a 57 % crash rate is a tractable target; `-n 8` across eight workers
  was not, which is why nobody ran them.

The `mate` and `assembly_context` halves of the old `-k` expression are
not needed either: `-k "ui_"` alone is the whole reproduction.

**2. The native stack, from a core dump. It is not the `QAction`.**
`ulimit -c unlimited` and gdb on the core:

    #5  QKeySequence::QKeySequence(QKeySequence const&) [libQt6Gui]
    #6  convertFrom_QList_0100QKeySequence     [PyQt6/QtGui]
    #7  sip_api_convert_from_new_type          [sip_core.c:8073]
    #8  meth_QAction_shortcuts                 [PyQt6/QtGui]

The faulting instruction is the first one in `QKeySequence`'s **copy
constructor** —

    => mov (%rsi),%rax        # rsi = 0x1
       mov %rax,(%rdi)
       lock addl $0x1,(%rax)  # d->ref.ref()

— with **`rsi = 0x1`**. That is the address of the *source*
`QKeySequence`, and it is 1. So `QAction::shortcuts()` returned, and
sip then walked, a `QList<QKeySequence>` whose element pointer is
garbage: not a dead `QAction` dereferenced to a null `d`-pointer, but a
list header holding a value that cannot be a pointer.

*(**This paragraph used to end "the `QAction`'s own storage was freed
and reused, and the list header inside it is now whatever landed
there." That was wrong, and item 6 below is the measurement that says
so.** It was a reasonable reading of a garbage pointer and it was not
tested; corrected here rather than left standing, because it is the
sentence a reader would act on.)*

It also bears on the finding this entry could never place: filtering
with `sip.isdeleted` caught **zero** dead actions and the crash
survived. sip's wrapper is telling the truth as it knows it — nothing
told sip the object went away. On the evidence in item 6, that may be
because nothing *did*.

**3. Four crash sites, and one of them runs no test at all.** Recorded
across the 8 crashes above plus one instrumented run:

| Site | What it was doing |
|---|---|
| `test_ui_shortcuts.py:101` (`shortcut_map`) | `action.shortcuts()` — 6 of 8 |
| `test_ui_shortcuts.py:204` | `a.shortcut()` over `findChildren` — 1 of 8 |
| `_pytest/runner.py:150` (`runtestprotocol`) | **between tests; no test body running** — 1 of 8 |
| `mainwindow.py:1993` (`_setup_menu`) | `hm.addAction(act(…, 'Ctrl+?'))`, building the Help menu in `test_ui_feature_gizmo_wiring`'s fixture |

The third row is the one that settles it. A segfault with no test body
on the stack cannot be a use-after-free of an action *this file* holds,
and the fourth is a window being **built**, not walked, in a different
file. `tests/test_ui_shortcuts.py` is confirmed as the suite's
detector: it is simply the code that touches the most
`QAction`/`QKeySequence` memory per second. **The defect is heap
corruption somewhere in the Qt/PyQt object lifecycle, surfacing
wherever that memory is next read.** Renaming it accordingly is QA's
call; the title above is now wrong in two ways.

**4. The garbage collector is not the trigger.** The one hypothesis
worth killing before reaching for valgrind, because it would have been
cheap and wrong to ship a fix for: a gc pass during the walk deleting
an owner out from under `findChildren`. Wrapping the loop in
`gc.disable()` / `gc.enable()`: **6 crashes in 12**, against 3 in 8
without. No effect. Do not add a `gc` guard to this file.

**5. valgrind memcheck: no use-after-free, and no crash.** The step
this entry has asked for since it was written, now that the serial
reproduction makes it affordable. In a `git worktree` pinned to
`669520e`, `PYTHONMALLOC=malloc`, `--freelist-vol=200000000`,
`--num-callers=30`, on `pytest tests -k "ui_" -q`:

* **1053 passed, 27 skipped, 0 failed in 27:55 — it did not segfault**;
* `ERROR SUMMARY: 8846 errors from 2 contexts`, and **both are benign
  Qt internals**: a 16-byte read 37 bytes into a 49-byte block under
  `QGuiApplicationPrivate::init` → `QObject::connect` (Qt's vectorised
  string compare over-reading a heap block), and uninitialised values
  in `QRasterPaintEngine::alphaPenBlt` under `drawText` (glyph-cache
  padding, which is why the count runs to thousands). Read the summary
  line, not a `grep` count: memcheck prints each context once.
* **Zero accesses to freed memory.** No "Address … is N bytes inside a
  block of size M free'd" anywhere in the run. A plain heap
  use-after-free is exactly what that line reports, with the freeing
  stack attached, which is what this step was for.

**Run two, same worktree, `--freelist-vol=400000000`: identical.**
1053 passed, 27 skipped, 0 failed in 20:51, no segfault, `ERROR
SUMMARY: 8846 errors from 2 contexts`, zero freed-block reports. **The
same 8846** — an error count that repeats to the digit across two runs
is a pair of deterministic contexts, which is what these two are, and
is the opposite of the behaviour of the thing being hunted.

**Two clean runs are evidence, not proof**, and the arithmetic belongs
in the entry rather than in the reader's head: at 8 crashes in 14 each
run had a 43 % chance of coming out clean anyway, so two is a 1-in-5
chance of a double miss. Better than even that memcheck genuinely does
not see this, not that it got lucky twice.

**What it does point at.** Memcheck *quarantines* freed blocks instead
of returning them to the allocator — that is the one configuration in
which nothing can be handed the dead `QAction`'s storage. The core dump
says the read was of **recycled** bytes (`rsi = 0x1`), not of a null or
poisoned `d`-pointer. So the absence of the crash *and* the absence of
a use-after-free report are the same fact, and they are consistent with
the diagnosis rather than against it: take away recycling and the crash
has nothing to read.

*(A warning for whoever runs the next one: the first attempt was
**invalid** and was thrown away. It was run in the working tree, and
editing that tree during the 28 minutes it takes changes the files
`inspect.getsource` and the linecache read — one test failed for that
reason alone. Use a worktree pinned to a commit, and leave it alone.)*

**What to do next**, in order:

1. ~~Two or three more memcheck runs.~~ **Done — two, both clean.**
   A third buys little: the odds are already better than even that the
   tool cannot see this, and the identical error counts say the two
   runs are measuring the same deterministic pair of Qt contexts rather
   than sampling anything.
2. **A second reproduction on the laptop**, to confirm the serial
   `-k "ui_"` shape is not an artifact of this sandbox. If it holds,
   the reproduction in this entry should be replaced with it outright:
   it is smaller, faster, deterministic in its command, and more than
   twice as likely to fire.
3. **Memcheck has stayed clean; stop asking it.** A defect that needs
   recycled memory is invisible to a tool that does not recycle, and
   more runs would only buy confidence in the wrong place. The next
   instrument is one that recycles *and* tracks — ASAN with a small
   quarantine — or Qt built with its own allocator checks.
4. **`--max-worker-restart=0`** is still worth doing (QA, item 3 above)
   but is no longer on this defect's critical path — the serial
   reproduction reports its crash honestly, with a non-zero exit and a
   faulthandler stack, and cannot silently pass.

**6. It is not a read of freed memory. Measured, with a control.**
The instrument the item above asked for — one that *recycles* and still
marks — turned out to be glibc itself. `MALLOC_PERTURB_=171` fills every
freed block with `0xAB` at `free()` and then hands it straight back out,
which is exactly the configuration memcheck cannot provide.

Run with `PYTHONMALLOC=malloc MALLOC_PERTURB_=171`, `-k "ui_"`, core
dumped on the second run:

* the crash is at `QAction::shortcuts()` itself this time,
  `lock addl $0x1,(%rdx)` — the refcount increment on the returned
  list's data block;
* **`rdx = 0x1`**. Not `0xABABABAB`;
* **the control passes**: the core contains **860,662** runs of sixteen
  consecutive `0xAB` bytes, so freed blocks demonstrably were being
  perturbed throughout the process.

If this were a `QAction` whose storage had been freed and handed back
out *while still free*, the pointer read from it would be
`0xABABABABABABABAB`. It never is.

**Eight cores, and the shape of the bad value is the finding.** The
faulting pointer — `rdx` at `QAction::shortcuts`, `rsi` at the
`QKeySequence` copy — across every core captured:

    0x0   0x1   0x1   0x1   0x7   0x41   0xffffffff00000001

*(An earlier draft of this section said the value was `1` every time and
called it structural. That was written on two samples and it is wrong:
it varies. What does not vary is everything below.)*

Every one is a **small integer, or a pair of 32-bit integers packed into
a word** — `0xffffffff00000001` is `-1` and `1` side by side, which is
the shape of a `QArrayData` header, whose first fields are an atomic
refcount (`-1` for a static, never-freed instance) and flags.

That is not what freed memory looks like, and not what random recycled
heap looks like either: recycled heap holds addresses, which are large.
These are **integer fields being read where a pointer was expected**.

Nor is it allocator metadata: glibc perturbs the user area and then
writes tcache's `next` and `key` into the first sixteen bytes, and with
safe-linking a `next` is a mangled address — a large value, never `7`.

**What this rules out and what it does not.** It rules out the simplest
reading — a dangling pointer into a block that is still on the free
list — because that block would be full of `0xAB`. It does **not** rule
out a dangling pointer into a block that has since been **reallocated
and constructed over**, and that possibility deserves saying plainly,
because it is also why both instruments so far have been blind to it:
memcheck permits a read of a validly allocated block, and perturbation
is wiped by whatever was constructed there next. A stale pointer to
memory that is *live again* is invisible to both.

**A fifth site, and it is a write.** Ten more perturbed runs, six
crashes: five at the `QKeySequence` copy and one at
**`QWidget::insertAction(QAction*, QAction*)`**. That last one matters
out of proportion to its frequency. `insertAction` is *building* a
menu — it is reached from `_setup_menu`, on an action `act(...)` has
just constructed — so it is not reading anything `findChildren`
returned, and it is not walking a list of old actions. It is putting a
brand-new action into a widget's action list and faulting.

That kills the last version of the original story. "A stale `QAction`
from `findChildren`" cannot explain a crash on an action that is
seconds old, in the code that creates it. What is common to every site
is now narrower and more specific than "touches Qt objects": **the
`QAction`/`QWidget` action-list machinery**, read from in
`shortcuts()`, written to in `insertAction`.

**7. It is type confusion. `findChildren(QAction)` hands back objects
that are not `QAction`s.** Of the two candidates above, the first — and
confirmed two independent ways.

**From a core caught at `QAction::shortcuts()`**, where `this` is still
in `rsi`:

    (gdb) info symbol *(long*)$rsi
    vtable for QTextDocumentLayout + 16 in section .data.rel.ro
        of .../PyQt6/Qt6/lib/libQt6Gui.so.6

The object `shortcuts()` was called on is a live **`QTextDocumentLayout`**.
Its fields, read as a `QList` header, are the integers item 6 lists.

**And without any core, which is the cheaper check.** Ask each object in
the walk what it thinks it is — one dereference, where `shortcuts()`
needs several:

    for action in window.findChildren(QAction):
        cls = action.metaObject().className()      # ← before shortcuts()

Four runs of `-k "ui_"` reported **`QTextDocument`**,
**`QTextImageHandler`** and **`QStyledItemDelegate`**. None is a
`QAction` subclass. (`QWidgetAction` also appears and **is** one — not a
symptom.) Repeated on `main` at `3d00daa`, `QTextDocument` comes back
there too, so **this is not caused by anything in the UI seat's recent
work**, and it does not need the crash to happen.

**Everything else in this entry follows from that.**

* **Memcheck** is silent because the block is *validly allocated* — to a
  live object of another type. It reports reads of **freed** blocks.
* **`MALLOC_PERTURB_`** shows nothing because the block was perturbed at
  `free()` and then **constructed over**; the `0xAB` is long gone.
* **`sip.isdeleted`** catches nothing because nothing told sip its
  `QAction` died.
* **The bad pointer is a small integer** because it is another object's
  field — a size, a flag, a refcount — read where a `QList`'s data
  pointer should be.

A stale pointer into memory that is **live again** is invisible to every
instrument tried here, which is why three of them agreed on nothing.

**The recurring family is a lead.** `QTextDocumentLayout`,
`QTextDocument`, `QTextImageHandler` — text-document machinery keeps
landing in the freed action's block. That is what `QTextEdit`,
`QToolTip` and any rich-text label allocate, and this window creates all
three.

**8. The dangling action is a dock's `toggleViewAction()` — the
predecessor's third guess, now measured.** The probe above, extended to
print the child's index and what sits there:

    idx=12/60  cls=QTextImageHandler      holders=[QTextDocumentLayout]
    idx=12/60  cls=QTextDocument          holders=[QWidgetTextControl]
    idx=12/60  cls=QStyledItemDelegate
    idx=12/60  cls=QStandardItemModel

**Always index 12 of 60**, and in the twenty-one healthy walks that slot
holds **`'Named &Faces'`**. Indices 13 and 14 shift by one in the same
runs, where the healthy list has **`'Suggest &Dimensions Panel'`**.

Both are dock toggles — `mainwindow.py:1896` and `:1963`:

    self._named_faces_action = dock.toggleViewAction()
    self._suggest_view_action = dock.toggleViewAction()

`docs/handoffs/seat-ui-2026-09-09.md` proposed exactly this as the third
thing to try: *"suspect the docks: `toggleViewAction()` returns an action
**owned by the dock**, and the named-face and suggest docks both hand one
to the menu, so a dock outliving or predeceasing its action is the shape
that fits."* It fits. That note was written on the shape of the code
rather than on evidence; this is the evidence.

The `holders` column is the recycled object's *own* parent — text and
item-view machinery — not the window's action list, which is the point:
the window's descendant tree still reaches a pointer whose block now
belongs to something else entirely.

**"Dangling" in this heading is wrong — see finding 10.** The object
named here is right and the index is right; the pointer is not dangling
and nothing is freed underneath the window. It is sip's wrapper for a
long-dead action, handed back for an address a later window reused.

**9. It takes another file's windows to produce it — which is why the
file alone never crashed.** The same probe, with only the reproduction
changed:

| Run | Bad objects |
|---|---|
| `pytest tests/test_ui_shortcuts.py`, ×4 | **none** |
| `pytest tests -k "ui_"`, ×2 | `QItemSelectionModel` ×2, `QTextFrame` |

So the stale pointer is **not** made by this file's own window. It needs
windows that other files built and let go first.

That closes the oldest loose end in this entry. The original observation
— *"`tests/test_ui_shortcuts.py` alone under `-n 8`: 0 of 6"* — was
recorded as evidence that the crash needed **concurrency**. It does not:
it needs **history**. The file alone is clean serially too, and the
difference was never the workers.

It also explains why this file is the detector. It walks 60 `QAction`s
per test; it is simply the first code to touch a pointer that some
earlier window left behind.

**What is left** is narrower again: **what destroys a dock's toggle
action while the window still reaches it?** The action is owned by the
`QDockWidget`, and the window keeps its own reference (`_named_faces_action`,
`_suggest_view_action`) and puts it on a menu — three holders for one
lifetime. A fix will be in that relationship, and it is worth writing a
test that *fails* on the stale pointer before writing one that fixes it:
the probe already is that test, in one line.

Item 9 says where to look for the destroyer, and it is not in this
file: it is in **how a window is let go**. `_ui_window.closing()` and
the note that *"one `KenformaMainWindow` is 141 `QWidget`s; `close()`
frees none"* are the same subject, and a wrapper that outlives its C++
object — or a C++ object freed while a wrapper still names it — would
produce exactly what items 7 to 9 measure. Start there rather than in
the dock.
The next step is to catch the **write** rather than the read — a
hardware watchpoint — or to check, at the moment of the crash, whether
the object still carries a plausible `QAction` vtable.

**Not claimed:** a root cause. What is now closed is *where* to look —
not at `findChildren`, not at xdist, and **not at freed memory**.

**Answered by finding 10** — and by the *second* half of the paragraph
above rather than the first. "A wrapper that outlives its C++ object"
is exactly it; "what destroys a dock's toggle action while the window
still reaches it" asks about a destruction that never happens. The
three-holders-for-one-lifetime framing sent the search into Qt
ownership, where there is nothing wrong to find.

**10. The mechanism, named: a stale sip wrapper, not heap corruption.**
Findings 7 to 9 got as far as *which* object goes bad — index 12 of 60,
the Named faces dock's `toggleViewAction()`, and only when another
file's windows came first — and left one question: *what destroys it
while the window still reaches it?* **The premise in that question is
wrong**, and that is this finding. Nothing is destroyed while a window
reaches it, and finding 8's closing sentence — "the window's descendant
tree still reaches a pointer whose block now belongs to something else
entirely" — is the half that needs correcting. The tree is fine. The
pointer is fine. The **wrapper** is stale.

`scripts/qaction_wrapper_probe.py` is the tool. It needs **no crash**,
reports from a run that finishes green, and hits within a run or two.
The decisive question it asks is not "what is this object" — both
candidate stories answer that the same way — but **which filter finds
it**:

    [12] addr=0x145b8810 isdeleted=False pytype=QAction
         metaObject=QWidgetTextControl
         found by filter: {'QAction': True, 'QWidgetTextControl': ...}
         this address last held: ('Named &Faces', '',
             'tests/test_ui_dimension_drag_wiring.py::
              test_connecting_twice_does_not_write_the_resize_twice')

`findChildren(QAction)` finds the address. `findChildren` for the class
the object actually **is** does not. So the filter is not the C++
metaObject — **PyQt converts each child with sip, which returns an
already registered wrapper if one exists for that address, and only
then type-checks on the Python side.**

That inverts the search:

* **Nothing is corrupt.** The child list is intact and the object at
  that address is a live, ordinary `QWidgetTextControl` (or
  `QTextDocument`, `QStyledItemDelegate`, `QBoxLayout`, `QScrollBar` —
  all seen across runs). No `QAction` is destroyed while a window still
  lists it as a child.
* **A dead action's wrapper outlived it.** The address last held
  `'Named &Faces'` — the Named faces dock's `toggleViewAction()`, so
  finding 8 named the right object for the wrong reason — belonging to
  a window from **another test file**, collected long before. Its C++ object died, sip's address
  book kept the wrapper, a **later window** allocated something else at
  that address, and that later window's `findChildren(QAction)` handed
  the stale wrapper back. The next method call on it reads a
  `QWidgetTextControl` as a `QAction`.
* **Every silent instrument is explained again, and better.**
  `sip.isdeleted` is False because sip was never told; memcheck and
  `MALLOC_PERTURB_` are silent because the block is live and validly
  owned; the bad pointer is a small integer because it is another
  object's field. Finding 7 said this; finding 8 says why, without
  needing corruption anywhere.
* **Finding 9 gets its plain reason.** Address reuse needs a prior
  free, and a *different* window's `QAction` has to have died first —
  which is exactly the measurement finding 9 recorded without being
  able to say why. It also predicts that the rate climbs as UI test
  files are added, and it does.

**What holds the stale wrapper: a dead menu or toolbar wrapper.** The
probe's referrer pass answers it:

    [14] addr=0x37bb1e90 pytype=QAction metaObject=QItemSelectionModel
         held by: QToolBar title=? deleted parent=? held by ['dict', 'list']

**PyQt keeps a Python reference, on the menu or toolbar wrapper, to
every action added to it** — so the action is not collected while the
menu could still show it. When the window's C++ side goes, those menu
and toolbar *wrappers* outlive it (`sip.isdeleted` already True) and go
on holding their action wrappers. `'(no recent files)'` and
`'Named &Faces'` both turn up this way: `_rebuild_recent_menu`'s rows
and a dock toggle, held by a menu and a toolbar that are themselves
already dead.

**Three fixes tried and measured, none of them working.** Recorded
because each rules something out, and the second rules out a whole
approach:

1. *Drop the window's own `QAction` attributes at teardown*, so those
   wrappers die at a known moment. Still crashed, in the same place —
   the window's named references are not what holds them.
2. *Walk `findChildren(QMenu)`/`(QToolBar)` and `clear()` each*, to
   break PyQt's reference. **The fix itself segfaulted**, inside
   `metaObject()`, before reaching `clear()`. So some stale wrappers
   point at memory that is not a live object at all, and **nothing
   `findChildren` returns can be touched — not even to ask what class
   it is**. Asking a stale *`QAction`* wrapper is safe, which is what
   made the probe possible; asking a stale `QWidget`-family one is not.
   Any fix that enumerates children is out.
3. *`gc.collect()` at teardown*, on the theory that the dead wrappers
   are cycle garbage (`dict` and `list` referrers suggest it). Still
   crashed. They are not garbage; something live still holds them.

**A fourth and fifth attempt, then a partial fix: 11 of 12 crashes
become 5 of 12.** There is not one holder, there are three, and the
probe's referrer pass named them one at a time — each attempt removed
one and the report moved to the next:

| Holder | How it holds the action | Released by |
|---|---|---|
| the window's `__dict__` | `_named_faces_action` and its kind | dropping those attributes |
| the **dock wrapper** | PyQt keeps a reference to what `toggleViewAction()` handed out, on the object it was asked of | dropping `_named_face_dock` and its kind |
| the **menu bar** | not an attribute at all — `_setup_menu` lets its local go — but it keeps every submenu wrapper, and each submenu keeps its actions | `window.menuBar().clear()` |

All three released, plus a `gc.collect()` so they die while their
addresses are still their own: **5 crashes in 12 serial runs, against
11 in 12 on the same commit measured the same way.** Nothing is reached
by enumeration — every holder comes from the live window's own
attributes or its own `menuBar()`, which attempt 2 showed is the only
safe way to reach anything.

**Not fixed, and the entry stays open.** Five in twelve is most of the
way, not all of it. What is left is visible in the probe: a `QMenu`,
held by a `QMenuBar`, still holding a stale action wrapper.

**What holds the dead window, followed to a name.** The probe walks
`gc.get_referrers` up until it reaches something a person could go and
edit, and the chain is short:

    QAction -> QMenu -> QMenuBar -> KenformaMainWindow -> method
        KenformaMainWindow._run_now
    QAction -> QMenu -> QMenuBar -> KenformaMainWindow -> cell -> tuple
        -> function _setup_section_actions.<locals>.<lambda>

It ends in `kenforma/ui/mainwindow.py` but **not in a registry that
never forgets** — it ends in ordinary signal connections. A bound
method holds the window; a lambda closes over it; PyQt keeps both on
the sender, which is a child of that same window. That is a reference
cycle, and a cycle whose links run through sip wrappers is one the
collector cannot always take apart.

**So the application is not defective and the fix is not in it.** A
running kenforma builds one window and keeps it for the life of the
process; nothing there wants collecting, and connecting a slot to an
action is not a mistake to correct. What turns that into a defect is a
*suite* that builds a window per test and lets each one go — 1,295 of
them in a `-k "ui_"` run. The cost lands on the tests, so the remedy
belongs there too.

**It is not only a crash — it can return a wrong answer.** One of the
seven surviving runs failed rather than crashed:
`test_the_shortcut_still_exists[Ctrl+M]`, with `Ctrl+M` simply absent
from `shortcut_map(window)`. The mechanism explains it exactly: when
the reused address belongs to a **live `QAction` of the new window**,
`findChildren` returns the stale wrapper *in place of* the real action,
so a shortcut that exists reads as missing. Before this fix that case
was almost unobservable, because the process usually died first. Anyone
who sees a lone assertion failure in `test_ui_shortcuts.py` should read
it as this defect rather than as a lost shortcut.

`findChildren(QAction)` is a **test-only** pattern here — `kenforma/`
calls `findChildren` once, for `QWidget`, in `ai_panel.py`. **This
entry originally drew the wrong conclusion from that**, saying the
blast radius was the suite rather than the application. Finding 12
shows otherwise: `findChildren` is where the corruption is easiest to
*see*, not the only place it can bite.

**11. Teardown hygiene is not the cause, and the rate is 92%, not
33%.**
Five test files built a window and tore it down inline, stopping
neither the run timer nor the render worker — the two process-killing
hazards `tests/_ui_window.closing()` exists for. Auditing for that
found two more: a second fixture in `test_ui_face_highlight_wiring.py`,
and `test_ui_mainwindow.py` itself, which had been closing its 206
windows for a day under a comment saying it deliberately did not
because closing aborted the interpreter (true until #274 removed the
git commit from `closeEvent`, stale since).

Routing all seven through the helper **changes nothing**. Two git
worktrees pinned to the commit before and the commit after, twelve
serial `QT_QPA_PLATFORM=offscreen pytest tests -k "ui_" -q` runs each:
**11 of 12 crashed both times.** Another hypothesis eliminated with a
number rather than an argument.

The other half of that measurement matters more than the result. An
earlier pass had 9 of 12 before and 8 of 12 after and called the
difference noise; it was, but the two halves had been run in different
working trees, so it was noise between *setups*. Matched, both are
11 of 12. **So finding 1's "about one run in three" is out of date** —
the rate on `main` at `8fac3ec` is 11 in 12. It has climbed as UI test
files were added through the session, which is consistent with
finding 9: the defect needs history, and more windows built before the
detector runs means more history.

Practical consequence for anyone measuring this next: a before-and-after
on a flaky number is worth nothing unless both halves run the same way,
and at 92% a *green* run is now the surprising outcome — three greens in
a row would be evidence of a fix where, at the old assumed rate, it
would have been evidence of nothing.

**12. The application is exposed too, and `findChildren` was never the
whole of it.** Replacing the two `findChildren(QAction)` walks in
`test_ui_shortcuts.py` with a walk of the menus a user can reach —
`window.actions()`, `menuBar().actions()` recursing through `menu()`,
and the one toolbar — took **0 crashes in 20 serial runs**, against 2
in 10 on `main`. A confirmation pass over ten more, after the same
treatment for `test_mate_wiring.py`, took **1**, and that one is the
finding:

    File "kenforma/ui/mainwindow.py", line 2406 in _setup_menu
    File "kenforma/ui/mainwindow.py", line 249 in __init__
    File "tests/test_ui_shortcuts.py", line 92 in window

Not a test walking anything. A window **being built**, at
`vm.addAction(act('Toggle &Viewport', …))`, which is finding 3's fourth
crash site (`QWidget::insertAction`) and the one that never had an
explanation.

It has one now, and it is finding 10 on the other side. sip's address
book is consulted for **every** conversion, not only the ones a test
asks for. `mb.addMenu('&View')` hands Qt's fresh `QMenu*` to sip; if a
dead `QAction`'s wrapper is still registered for that address, sip
returns **that** — a `QAction` wrapper naming a live `QMenu` — and
`vm.addAction(...)` then dispatches a `QAction` method against a
`QMenu`'s vtable. The process dies inside Qt with no test in the
frame.

**So the suite is not the blast radius, only the amplifier.** What the
tests supply is dead wrappers, thousands of them, from windows nobody
destroys; the application supplies the address reuse by building
another window. A real session builds one window and leaves few dead
wrappers behind, which is why nobody has seen this outside the suite —
but "no shipped code path calls `findChildren`" was never the
protection this entry claimed it was.

**Still not fixed, and 1 in 30 is not 0 in 30.** The two walk rewrites
are worth having on their own terms — they removed every
`QWidget`-family type enumeration from the `ui_` tests, and one of them
was adding a menu named `"x"` to the menu bar on every call to obtain a
class to enumerate — but they move the reader, not the cause. The
cause is still a wrapper that outlives its C++ object, and the fix is
still whatever stops that.

**13. `sip.delete` reaches zero stale wrappers and must not be used
anyway.** The two candidates were "release the holders" (finding 10)
and "tell sip the object died". The second works, and is disqualified
by the way it has to be reached.

Both were measured, in matched worktrees, with the probe as well as the
crash count:

| | stale wrappers, 3 probe runs | crashes |
|---|---|---|
| `main` | cap hit every run | 2 of 10 |
| `sip.delete` on each window's actions at teardown | 0, cap, 0 | 1 of 10 |
| plus `sip.delete` in `_rebuild_recent_menu` | **0, 0, 0** | 5 of 20 |

**Zero, stably.** Nothing else in this entry has managed that, and it
confirms the mechanism from the other end: tell sip and the wrappers
stop being handed back.

**And then one of those twenty runs crashed inside the fix:**

    File "kenforma/ui/mainwindow.py", line 3187 in _retire_recent_actions
    File "kenforma/ui/mainwindow.py", line 3146 in _rebuild_recent_menu
    File "kenforma/ui/mainwindow.py", line 2358 in _setup_menu
    File "kenforma/ui/mainwindow.py", line 249 in __init__

`sip.delete(action)` needs an action, and the only way to get one is
`menu.actions()` — **a sip conversion, which is the corrupted call.**
Hand it a stale wrapper and `sip.delete` destroys whatever really lives
at that address. In a test that is a segfault. In the application it is
worse and quieter: a live `QScrollBar` or `QTextDocument` deleted out
from under the widget that owns it, with nothing to say so.

So the remedy cannot be reached safely: **every route to the object
runs through the same conversion the defect corrupts.** That closes
both candidates, not just this one — releasing holders has to reach
them too.

The aggregate crash rates above are all within noise of each other at
these sample sizes (2 in 10, 1 in 10, 5 in 20), so nothing here claims
`sip.delete` raised the rate. The disqualifying evidence is the single
crash *inside* the fix, which is a defect the change introduced rather
than a rate it failed to move.

**What is left, and it is narrower than before.** A remedy has to
either (a) stop the wrapper existing — never convert these objects to
Python in the first place, which the suite cannot honour because it
asserts on them; or (b) come from inside PyQt, which knows the address
book and could invalidate on `QObject::destroyed` for objects it
wrapped but did not own. (b) is not this seat's code. **Nothing in
`kenforma/` or `tests/` has been found that fixes this without going
through the corrupted conversion**, and three sessions of attempts is
enough to say that as a finding rather than a status.

**14. The application's rebuild path is innocent, and destroying
windows promptly makes it four times worse.** Two measurements, one
window each, no test history — the kind this entry should have started
with.

**`_rebuild_recent_menu` does not leak.** It was the obvious suspect:
it destroys and recreates every row on each file open, more action
churn than anywhere else in the window. Eighteen rebuilds with real
recent files, checking every wrapper ever handed out:

    round 1..6: rows=5  children=6  old wrappers still reported alive=0

Zero, flat, every round. `QMenu.clear()` deletes the rows and PyQt is
told. **So the proposed fix — a fixed pool of recent-file actions kept
alive for the window's lifetime — would have added a pool, an update
path and an invariant to maintain, for a leak that is not there.**

**And a window destroyed at a known moment invalidates everything.**
`sip.delete` on the window marks the recent-file rows, the shared
actions and the dock toggles all deleted. sip is told correctly
whenever destruction happens deterministically. *(Careful with the
control here: `close()` does not destroy, so a wrapper reporting
`isdeleted = False` after `closing()` is right, not stale. An earlier
draft of this measurement read that as the defect.)*

So the source is narrowed to windows destroyed *non*-deterministically
— collected by Python inside a reference cycle, at an arbitrary later
moment — which is exactly the accumulation `tests/_ui_window.py`
documents.

**Then destroying them deterministically made it far worse.** Adding
`sip.delete(window)` to `closing()` — safe by construction, unlike
finding 13's, because the fixture holds the window directly and nothing
looked it up:

| | crashes |
|---|---|
| `main` | 2 of 10 |
| `sip.delete(window)` at teardown | **6 of 8** |

The `-k "ui_ or mainwindow"` tier, which passes 1346 tests repeatedly
on `main`, segfaulted 69 tests in — inside `_rebuild_recent_menu`,
building a **new** window.

**Which is the finding, and it inverts the intuition.** Freeing window
N's memory immediately means window N+1 reuses those addresses at once.
Deleting the window invalidates *its own* wrappers, but not one held
elsewhere — by an earlier window's already-dead menu, say. Prompt
destruction does not remove those collisions, it **schedules them
sooner**: an occasional address reuse becomes a near-certain one.
Tidying up faster makes this defect fire harder.

**Third remedy disqualified, and the pattern is now clear.** Findings
13 and 14 both reached their stated goal and were beaten by the route:
one had to read the corrupted conversion to find its target, the other
accelerated the reuse it was trying to prevent. What is left is
unchanged from finding 13 — never convert these objects to Python, or
fix it inside PyQt — and neither is reachable from this repository.

#### Other occurrences, tallied

- **`tests/test_ui_feature_gizmo_wiring.py::test_a_drag_rewrites_the_
  selected_features_constant`** — one worker taken down in the same
  crash family, reported in **#368** (GPU seat's rollover-note check):
  8 full-suite runs at `-n 8 --max-worker-restart=0`, 5 clean, 3 killed
  a worker inside `test_ui_shortcuts.py` (`test_the_shortcut_still_
  exists[F5]` ×2, `[F6]` ×1, `test_one_action_object_carries_each_
  shared_shortcut[_close_action]` ×1) and this test once — 1 of the 8
  runs. `test_ui_shortcuts.py` alone, 5 runs: 25 passed every time.
  Same shape as everywhere else: needs the wider mix, never alone.
- **Tonight's integrated run, 2026-09-09 ~06:30 UTC** (main `df29edf`
  plus thirteen PRs, #364–#376): the lead's conda `occ` env, `-n 4` —
  **9,759 passed, 63 skipped, 1 worker crash** in `test_ui_shortcuts.py`.
  `test_ui_shortcuts.py` alone, serially, 3 of 3: clean. Consistent with
  every prior data point — needs the wider suite under load, never
  reproduces alone.

#### The laptop's `quick` job has not run since about 00:50 UTC, 2026-09-09

Not a code or CI regression: the self-hosted runner is launched by hand
(`docs/team-plan.md` §3 item 1) and has simply been offline. Every PR
opened since then shows `quick` as **queued**, not failed — a queued
check is not evidence either way about this entry or any other, and
should not be read as "no crash since" or "still broken", only as
"not run". `docs/draft-workflows/hardware.yml`'s `--max-worker-restart=0`
draft (from this crash's own third finding above) is unchanged and
still waiting on Andrew to apply it; nothing in this pass touches it.

### `tests/test_ui_sketch_dof_nav.py::test_mixed_sketch_auto_rerun_keeps_edit_diverged` — #3073 200 ms real-clock DOF budget

**Owner:** UI. Product `AUTOMATIC_DIAGNOSIS_BUDGET_S` stays 0.200 s.
An automatic `DofSession.flush()` stops when the session clock hits
that deadline; the chip then reads `DOF check stopped after 200 ms.
Click the chip to finish it.` instead of the diagnosis. #2868 /
#3150 freeze that clock (`clock=lambda: 0.0`) on the other dof_nav
siblings; this test still used the wall clock.

Hardware `quick` (`pytest -n 8`, pure-Python):

* **run 37158592264**, 2026-10-03, PR #3158 tip `2e6a63f3`.
  `status_line` was the 200 ms stop chip, not `horizontal(L): redundant`.

### `tests/test_ui_sketch_dof_pending.py::test_rapid_window_churn_with_live_dof_children_does_not_crash` — 60 s `_dof_churn_subprocess` timeout family

**Owner:** UI. Flake, not a product regression. The node is R9:
eight sitting windows with live DOF children, then `deleteLater`
without `close()`, in a subprocess with `timeout=60`. Under a loaded
hw-full `-n 8` laptop the eight cold `KenformaMainWindow` + DOF
spawns can exceed that budget and raise `subprocess.TimeoutExpired`.
The test already dropped from twenty windows to eight after twenty
exceeded a 15 s hang guard on kf-runner-cpu-1 (38162775988). Other
`_dof_churn_subprocess(..., timeout=60)` siblings in this file are
the same family; this is the node that has timed out. Do not skip
or xfail.

Hardware `full`, laptop, Pure-Python and occ tiers (`pytest -n 8`):

* **push run 39041345408** (hw-full, main `4b32d8e5`). `FAILED
  tests/test_ui_sketch_dof_pending.py::test_rapid_window_churn_with_live_dof_children_does_not_crash`
  — `subprocess.TimeoutExpired` after 60 s.
* **run 39521479216** attempt 2 (hw-full, PR #3474 head `f674683e`).
  Same `TimeoutExpired` after 60 s. Lead 2: not caused by the head.

### `tests/test_ui_sketch_dof_pending.py::test_shutdown_all_after_deletelater_does_not_segfault` — 60 s `_dof_churn_subprocess` timeout family (new id)

**Owner:** UI. Same 60 s subprocess family as
`test_rapid_window_churn_with_live_dof_children_does_not_crash`.
Five sitting windows, `deleteLater` without `close()`, then
`_shutdown_all_viewport_dof()` twice. The hang is not a missing
segfault: `deleteLater` drops `_shutdown_dof_for_close` so
`_dof_dying` stays false, and a positive `waitForFinished` (or an
`os.kill(pid, 0)` poll that still sees a Unix zombie) sleeps the
full 2 s bound per child on the GUI thread. Do not skip or xfail.
Product fix: mark every live viewport dying first, call
`waitForFinished(0)` on each wait pass so Qt reaps its own child
(do not `waitpid` a Qt-owned pid), and reap app-parented leftover
`QProcess` children.

Hardware `full`, laptop, Pure-Python and occ tiers (`pytest -n 8`):

* **push run 39849577251**, 2026-10-22, main `5f9f1379`. `FAILED
  tests/test_ui_sketch_dof_pending.py::test_shutdown_all_after_deletelater_does_not_segfault`
  — `subprocess.TimeoutExpired` after 60 s. No `PIDS`/`LIVE` line;
  the child hung inside `_shutdown_all_viewport_dof` (or the spawn
  that feeds it). New id in this family. Fix in #3500. The first
  pid-poll used `os.kill(pid, 0)` and left Unix zombies; marking
  `_dof_dying` inside `_shutdown_dof` also made File → New /
  blank-document `clear()` refuse the next spawn. Hardware `quick`
  39879221075 then failed B14 window mid-check close/deleteLater
  (`CHILD 0` / `child still alive`). The helper now calls
  `waitForFinished(0)` on each pass and does not `waitpid` a
  Qt-owned child; sketch-exit shutdown no longer sets dying.

### `test_ui_mainwindow.py::TestToolbarUndoRedoBesideRun::test_editor_focus_toolbar_follows_editor_not_part` — #3136 address-reuse, #3165 (open until hardware quick is green)

**Open in #3165.** Not quarantined. Stays in §1 until hardware quick
on this PR is green; do not move to §2 yet. CI run 37156092458
(targeted subset, `pytest -n 4`, offscreen) hit `Fatal Python error:
Segmentation fault` then `[gw0] node down`. Stack:
`KenformaMainWindow.__init__` → `_begin_blank_document` →
`drawing_context.populate_toolbar` → `apply_history_action_no_focus`
→ `qt_alive.apply_no_focus` (`setFocusPolicy`). QA2 identified it as
the #3136 address-reuse family: `widgetForAction` interned a stale
`QToolButton` from a previous window in the same xdist worker;
`sip.isdeleted` was a false negative. Fix kept: `qt_alive` skips
`None` / dead wrappers (`shiboken6.isValid`, sip `isdeleted` +
`unwrapinstance`). `install_nofocus_button_style` was removed (B1:
a toolbar-parented `QProxyStyle` wrapping `app.style()` freed
`QApplication.style()` on teardown). `closing()` does not
`deleteLater` the window. Branch-caused follow-up: hardware quick
37162799603, `lerp` after teardown. The detector node stays unmarked.

### `tests/test_gl_render_benchmark.py::TestTheScaleSuite::test_a_threefold_refit_still_fails_the_cpu_budget` — 1.44× CPU-ratio mutant under `-n 8`

**Owner:** QA (harness; GPU owns the file). Flake, not a product
regression. `_assert_one_thousand_bracket_refit_cpu_budget` takes five
`time.process_time` samples and requires the refit median under 1.5×
the compile median and 1.5× the BVH median. The mutant patches
`_refit_once` to run the translation three times inside the timer.
Quiet headroom is only ~1.44× (2 × quiet refit/BVH 0.72 from 28.6 /
39.5 ms). Under `pytest -n 8` a contended window can inflate
compile/BVH past that tripled refit, so the expected `AssertionError`
(`refit samples ms=`) does not fire.

Hardware `full` (`pytest -n 8`, laptop, pure+occ):

* **run 38990830226**, 2026-10-17, main `13f1fd8a`. 1/30758 failed:
  `TestTheScaleSuite::test_a_threefold_refit_still_fails_the_cpu_budget`
  (DID NOT RAISE). Sibling
  `test_one_thousand_brackets_report_cpu_times` printed cpu-medians
  refit=61.0 compile=81.4 bvh=61.3 vs quiet 28.6/47.0/39.5.

Mitigation (test/CI only): retry the budget assertion up to 3 times
and return on the first `refit samples ms=` raise; skip both CPU-ratio
nodes when `PYTEST_XDIST_WORKER` is set. hardware.yml quick runs
`-n 8`, so both tests are collected then SKIPPED. Only full's isolated
serial step (`Isolated paint and CPU-ratio timing`, `-p no:xdist`)
runs them, and laptop-display is workflow_dispatch only (Andrew
2026-11-21), so no PR-tier job runs these pins. cloud-gpu still skips via
`KF_RUNNER_KIND`. The `not timing` marker filter is still not used.

### `tests/test_ui_extrude_place.py` — serial-tier worker segfault, recovered by the isolated rerun

**Owner:** UI (seat 5), diagnostic only. This is the "Heap corruption in
the Qt/PyQt object lifecycle" family above: the file matches the
register's existing `tests/test_ui_*.py` known-crash file pattern, so
`scripts/classify_worker_crash.py` returns `KNOWN_CRASH`, and
`scripts/rerun_known_worker_crashes.py` reruns the node once in a
fresh process (`-p no:xdist`, same `-m` / `--timeout` flags). Known-crash
nodes are still rerun when the same step has other non-crash FAILED
lines; those other reds still fail the step, and the output says the
known crashes were recovered. The step goes green only when every red
was a recovered known crash. Timeouts, OOM, and more than
`MAX_RECOVERED` (3) crashes still refuse the rerun. That is by design
(hardware.yml `GPU, display and latex tiers`, the pure+occ `-n 8`
step, and both jobs' xvfb display tiers). The node is not skipped,
xfailed, or deselected.

Hardware `full`, laptop (`aduggleby`), serial GPU/display/latex tier
(`-n 1 --dist worksteal --max-worker-restart 5`,
`QT_QPA_PLATFORM=offscreen`):

* **run 39074720537**, job 117519390341, 2026-10-17, PR #3448 head
  `d15676b6`.
  `test_second_sketch_by_identity_writes_its_function`: at 19:08 ET,
  `Fatal Python error: Segmentation fault`, current thread at
  `kenforma/ui/mainwindow.py` line 17978 in `_editor_is_focused` ←
  `_refresh_undo_redo_actions` (18461) ← `_on_text_changed` (16688) ←
  `editor.py` `_replace_utf8` / `replace_spans` ←
  `source_undo.apply_replace_spans` ← `_place_extrude_from_menu`
  (5759) ← test line 279. Then `[gw0] node down: Not properly
  terminated`, `FAILED … worker 'gw0' crashed`, and `replacing crashed
  worker gw0`. Tier summary: `1 failed, 3857 passed, 27 skipped`.
  `classify_worker_crash: KNOWN_CRASH`. The isolated rerun gave
  `1 passed in 1.42s`, then `::warning::known worker crash … isolated
  rerun passed` at 19:54 ET. Step green.
* **run 39062125742**, job 117482063370, 2026-10-17, PR #3448 head
  `d15676b6`. `test_select_sketch_extrude_writes_source_and_volume`
  crashed gw0 at 17:39 ET. `KNOWN_CRASH`, isolated rerun `1 passed`.
  (That run was still red, from the pure-tier snap-wiring flake
  below.)
* **run 38548829998**, job 115801501044, 2026-10-14, PR #3415 head
  `6489b024`. `test_select_sketch_extrude_writes_source_and_volume`
  crashed gw0 at 08:59 ET. `KNOWN_CRASH`, isolated rerun `1 passed`.
* **run 38307246241**, main `29bfa994` (cited in #3428).
  `test_select_sketch_extrude_writes_source_and_volume`: segfault,
  worker restart, isolated rerun passed.

At least one crash per hw-full run in this file since mid-October. If
a second crash lands in the same tier, it counts against
`MAX_RECOVERED` (3) and `--max-worker-restart 5`.

### `tests/test_ui_sketch_snap_wiring.py::test_line_circle_through_real_events`, `::test_arc_arc_writes_two_on_curve_in_one_undo_step`, `::test_line_circle_writes_two_on_curve_in_one_undo_step`, `::test_intersection_writes_two_on_curve_in_one_undo_step` — shared `QSettings` `sketchSnap` across xdist workers (#3460)

**Owner:** UI (seat 5). Flake, not a product regression. The file uses
the real user store `QSettings('Kenforma', 'Kenforma')`. `_window()`
writes `sketchSnap=True`, and `KenformaMainWindow` reads it onto
`_viewport.sketch_snap`. `test_s_toggles_and_snap_off_writes_no_relation`
writes `False` into the same store. Under xdist those tests run on
different workers at once, so a window can be built while another
worker has snap off: `_snap_uv` returns no target, the line is written
at the raw click (`LINE_CIRCLE_AT + 1 mm`, `19.0 * mm, 10.0 * mm`),
and `assert text.count('sk.on_curve(') == 2` gets `0`. The converse
race (toggle test reads `'true'`) reproduced locally on main once in
5 file runs (`-n 8 --dist worksteal`). Lead 2's analysis: PR #3415
comment 6169919200. Other UI files already isolate this store
(`tests/_ui_window.py`, `test_ui_extrude_place.py`). This file doesn't.
Suggested fix: a tmp ini per test/worker. Do not skip or xfail.

Hardware `full`, laptop, Pure-Python and occ tiers (`pytest -n 8`,
default `--dist load`):

* **run 38548829998**, job 115801501044, 2026-10-14 08:10 ET, PR
  #3415 head `6489b024`. `FAILED
  tests/test_ui_sketch_snap_wiring.py::test_line_circle_through_real_events
  - assert 0 == 2`. `classify_worker_crash: REGRESSION` (a real
  FAILED, not a crash), so the step stayed red, as it should. Passes
  alone and 5/5 at the head under `-n 8 --dist worksteal`.
* **run 39062125742**, job 117482063370, 2026-10-17 16:30 ET, PR
  #3448 head `d15676b6`. Same assert (`assert 0 == 2`), same
  `REGRESSION` verdict, step red. The hw-full rerun 39074720537 on the
  same head passed this node.
* **run 39253040376** (hw-full, PR #3454 head `a614e47a`,
  kernel-only). `tests/test_ui_sketch_snap_wiring.py` arc_arc case
  (`::test_arc_arc_writes_two_on_curve_in_one_undo_step`): `on_curve`
  count 0 vs 2. Same shared-`sketchSnap` QSettings race, now on a
  second test in the file. Laptop was loaded; CPU runner running
  alongside.
* **push run 39515251448** (hw-full, main `93835c1b`). `FAILED
  tests/test_ui_sketch_snap_wiring.py::test_line_circle_writes_two_on_curve_in_one_undo_step`,
  `on_curve` count 0 instead of 2. Lead 2: not caused by #3475. First
  sighting on main.
* **run 39521479216** (hw-full, PR #3474 head `f674683e`, Pure-Python
  tier). `FAILED
  tests/test_ui_sketch_snap_wiring.py::test_intersection_writes_two_on_curve_in_one_undo_step
  - assert 0 == 2`. Lead 2: not caused by the head.
* **push run 39849577251**, 2026-10-22, main `5f9f1379`. Same node
  again (`::test_intersection_writes_two_on_curve_in_one_undo_step`,
  `assert 0 == 2`). The written line was `sk.line(E, F)` with no
  `on_curve` — snap off at construct, not a late read. Same
  shared-`sketchSnap` race. Fix in #3500.

Tracked in #3460.

### `tests/test_ui_sketch_snap_wiring.py::test_endpoint_reuses_the_point_in_one_undo_step` — `'sk.line(B, '` missing (new id, #3460 family)

**Owner:** UI (seat 5). Same shared `QSettings` `sketchSnap` race as
the `on_curve` family above. `_emit_line` injects
`_snap_start_target`, but `_on_sketch_drawn` honors it only when
`viewport.sketch_snap` is on. A window built while another xdist
worker has written `sketchSnap=False` writes a raw
`line = sk.line(C, D)` instead of reusing `B`. Do not skip or xfail.
Product/test fix: a tmp ini per test (this file now matches
`tests/_ui_window.py` / `test_ui_extrude_place.py`) plus a pin that
a foreign user-store `False` must not drop reuse, and a pin that
`_refresh_relations_panel` interleaved inside `replace_spans` still
keeps `sk.line(B, `.

Hardware `full`, laptop, Pure-Python and occ tiers (`pytest -n 8`):

* **push run 39849577251**, 2026-10-22, main `5f9f1379`. `FAILED
  tests/test_ui_sketch_snap_wiring.py::test_endpoint_reuses_the_point_in_one_undo_step`
  — `'sk.line(B, '` missing; editor held `line = sk.line(C, D)`.
  New id. Same job as the intersection `0 == 2` sighting above.
  Fix in #3500.

### `tests/test_loft_skin.py::test_skin_cross_guard_under_0_1s_on_61x20_blade` — 0.1 s `perf_counter` guard under `-n 8`

**Owner:** Kernel. Flake, not a product regression. `@pytest.mark.timing`
pin: `first_ruled_skin_crossing` on a 61×20 NACA blade must return
`None` in under 0.1 s (`time.perf_counter`). Under a loaded hw-full
`-n 8` Pure-Python tier the wall clock can exceed that (0.116 s).
The guard is sound; the machine was contended. Do not skip or xfail.

Hardware `full`, laptop, Pure-Python and occ tiers (`pytest -n 8`):

* **run 39521479216** attempt 3 (hw-full, PR #3474 head `f674683e`,
  Pure-Python tier). `assert (None is None and 0.116… < 0.1)`.
  Lead 2: not caused by the head.

### Rule-3 quarantine: `test_ui_sketch_trim_preview.py::test_trim_hover_recomputes_when_geometry_under_the_same_name_changes` (#3243)

**Owner:** UI. PreviewMemo stayed stale when geometry under the same
name changed. Hardware quick 37302371385 on PR #3241 (unrelated Mate
toolbar, tip `bbf12819…`):
`assert second.spans[0].end[0] == pytest.approx(1.5 * INCH)` got
`0.0254` (`1.0 * INCH`, the first preview) vs expected `~0.0381`
(`1.5 * INCH`). Rule 3 (Andrew, 2026-10-02): this one node is marked
`@pytest.mark.quarantine(issue="#3243")` (non-strict xfail). The
`hardware.yml` `quarantine` job (workflow_dispatch only, Andrew
2026-11-21) still runs it and reports.
No product fix here. The rest of the file still runs.

### Rule-3 quarantine: `test_real_display_focus_workers.py::test_plain_n2_puts_the_real_display_focus_tests_on_one_worker` (#3567)

**Owner:** QA. Under plain `-n 2` the real-display focus group
must land on one worker. Main hardware full 37047806579 reported
`assert 1 == 0` (`counts={'gw0': 88, ...}`). First marked
`@pytest.mark.quarantine(issue="#3079")`; retargeted to #3567
(the dedicated ticket; #3079 is the family). Do not delete the test.

### CI-tier quarantine: cpu-runner display tier native segfault (Qt/llvmpipe) (#3579)

**Owner:** QA / UI. Hardware quick display on `kf-runner-cpu-1`
(1489 tests, `-p no:xdist`, Xvfb `DISPLAY=:128`, llvmpipe LLVM 23.1.3,
PyQt6 6.11.0, Qt 6.11.2) exits 139 (`Fatal Python error: Segmentation
fault`) about 35% through. Only pytest frames in the stack. Last
passing test:
`tests/test_ui_feature_name.py::TestTheWindowDoesNotWriteARefusal::test_rename_is_on_the_features_menu`
— teardown or the next setup. Example run 41317587105, job
124880881969. #3566 xvfb fix was 3 of 5 greens. A process-killing
native crash cannot take `@pytest.mark.quarantine`. The display step
is `continue-on-error` on CPU runner names only
(`docs/ci-quarantine.md`, #3579). Pure-Python stays required. GPU/laptop
display is unchanged. Do not skip the tier.

### Rule-3 quarantine: `tests/test_ui_extrude_place.py::test_select_sketch_extrude_writes_source_and_volume` (#3050)

**Owner:** UI. Serial-tier worker segfault in the Qt/PyQt object
lifecycle family (`docs/flake-register.md` §1; #3050). This one
node is marked `@pytest.mark.quarantine(issue="#3050")`. The rest
of the file still runs. Do not delete the test.

## 2. Closed

### `tests/test_ui_app.py::TestTheLaunchPath::test_launching_twice_is_safe` — `'LAUNCH_OK' in ''` (#3481; related #3478)

**Closed by harness fix, not quarantine.** **Owner:** QA (launch
harness; UI/GPU own the product launch). After #3478 / #3505 the
serial GPU/display/latex step unsets `DISPLAY` and `XAUTHORITY`, so
the offscreen-plus-gdm-`:1` mix is gone. The remaining flake under
laptop hw-full load was the child printing `LAUNCH_OK` into a
block-buffered pipe (`subprocess` `capture_output`) and then
SIGSEGV-ing in PyQt sip teardown (`returncode=-11`), so the parent
saw `assert 'LAUNCH_OK' in ''`. The launch script now
`print(..., flush=True)` and `os._exit(0)`; the fixture passes
`python -u`, sets `PYTHONUNBUFFERED=1`, and drops a leaked session
display when the inherited QPA is offscreen / minimal / vnc /
linuxfb. `tests/test_ui_app_launch_harness.py` pins that handshake
in the plain tier. Not skipped or xfailed.

Sightings (open entry, before the #3478 clear):

* **run 39253040376** (hw-full, PR #3454 head `a614e47a`).
* **run 39521479216** attempts 1 and 3 (hw-full, PR #3474 head
  `f674683e`), including sibling
  `test_the_application_constructs_and_shows_its_window`.

### tests/test_sketch_transform.py::TestConstraintsHoldAfterADrag::test_a_mirror_refuses_when_the_solved_point_differs_from_the_stored_one

**Closed by fix, not quarantine.** **Owner:** Kernel (fix tracked in #3489). Fails at line 964: `_SKETCH_CACHE` is keyed by id(), and ids can be reused after GC. Seen on main 1693a4cf in hw-full run 39722511444 (2026-10-22). The cache is now keyed by a per-sketch uuid with weakref finalize eviction. `test_a_new_sketch_never_hits_a_dead_sketchs_cache_entry` pins that a new sketch cannot warm-start from a collected one's entry.

### `tests/test_ui_sketch_smart_dimension.py::TestS2cUxReview::test_redundant_chip_selects_the_second_length_by_origin` — DOF-chip pending under `-n 8` (#3073)

**Closed by fix, not quarantine.** Hardware quick 37050318365 on #3063 and 37149576832 on #3133: `assert 'DOF pending' == 'Over-defined'`. Same family on #3161 hw quick 37159356461: `tests/test_ui_smart_dimension_notice.py::test_draw_dimensions_paints_reference_grey_and_redundant_warning` raised `'NoneType' object has no attribute 'findings'` because `current_report()` is `None` after an automatic `flush` that hit the budget. QA2: automatic `flush` stops when the real clock passes `AUTOMATIC_DIAGNOSIS_BUDGET_S` (200 ms); under load that is the correct pending chip, so a poll cannot recover it. The test (and siblings that assert a post-`flush` chip) now inject a frozen session clock so diagnosis finishes. Product budget unchanged.

### `test_drawing_menu.py::test_drawing_menus_show_tooltips` — rule-3 quarantine lifted (#3101, #3112)

**Closed in #3112.** #3103 marked this node
`@pytest.mark.quarantine(reason="#3101")` on main `d6789782` and
deselected it from CI. The stale-wrapper fix owns the toolbar button
and the `_setup_menu` QMenu; the `toolTipsVisible()` pin is restored
and unmarked so hardware quick's `-n 8` Pure-Python step collects it.
Marker removed. The GitHub issue stays open until a main hardware-full
run shows this node PASSED with 0 node-down.

### `test_ui_dmmc_wiring.py::TestPlaceDmmcWritesTheCall::test_an_assembly_run_refuses` — rule-3 quarantine lifted (#3109, root #3101, #3112)

**Closed in #3112.** Hardware full 37090115498 on main `6f5ded19`:
`Fatal Python error: Segmentation fault` in `mainwindow.py` line 13302
`_setup_menu` (`em.addAction(Export STEP)`), from the `window`
fixture, then `[gw0] node down`. Top frame is a plain `addAction`,
expected downstream of the same use-after-free; not shown. #3103
marked `@pytest.mark.quarantine(reason="#3109 (root #3101)")`. Marker
removed. The GitHub issue stays open under the same hardware-full bar.

### `test_ui_ori_wiring.py::TestPlaceOriWritesTheCall::test_drawing_menu_carries_the_row` — rule-3 quarantine lifted (#3108, root #3101, #3112)

**Closed in #3112.** Hardware full 37090115498 on main `6f5ded19`:
`Fatal Python error: Segmentation fault` in `drawing_context.py`
line 914 `_apply_history_button_focus`, then `[gw1] node down`. #3103
marked `@pytest.mark.quarantine(reason="#3108 (root #3101)")`. Marker
removed. The GitHub issue stays open under the same hardware-full bar.

### `tests/test_ai_panel_gate.py::TestSendRoutesByClassification::test_an_itar_file_never_reaches_the_hosted_provider` — a race, not a gate failure, and the test never asserted its own invariant

**Reported 2026-09-09** from the lead's integrated run (`-n 4`, 10,425
passed): this one failed with `provider.calls` holding a call to
`qwen2.5-coder:14b`. It passes serially 3 of 3, passes under
`-k "ui_ or ai_panel"` at `-n 4`, and passes on `main`; only full-suite
history reproduced it. The hypothesis attached to it was §1's stale
wrapper — the first wrong answer on a security gate.

**It is neither.** Reproduced deterministically in nine lines
(`scripts/itar_gate_race.py`), no history and no concurrency needed:

    immediately after _send():      calls = []
    after waiting for the worker:   calls = ['qwen2.5-coder:14b']
    get_provider called with:       [('ollama', Classification.ITAR)]

Two separate faults, both in the test:

1. **It raced a thread.** `_ApiWorker.run()` builds the provider and
   makes the call *off the GUI thread*; the assertion ran the instant
   `_send()` returned, before the worker had done anything. Green meant
   "the thread has not got there yet". Under load it does.
2. **An ITAR file is supposed to be sent.** Phase A1 routes controlled
   files to the **local** tier — `provider_for(ITAR)` returns
   `TIER_2_PROVIDER` by design, and `qwen2.5-coder:14b` is that tier's
   model. An empty call list was never the invariant, so the test would
   have passed just as well if the panel had asked for the *hosted*
   tier and the thread had been slow. **The one assertion protecting
   the export-control boundary could not observe a breach of it.**

Compounding both: `_install_provider` replaces `get_provider` with a
lambda that returns a provider for any name and ignores
`classification`. That function is the enforcement point — the panel
choosing a name is not what keeps a controlled file off a hosted
model, the factory refusing to build one is — so the stub had replaced
the guard with a yes-man.

**Fixed** by asserting what the invariant actually says: the factory is
recorded rather than stubbed blind, the worker is waited for, and the
test asserts the panel asked for `TIER_2_PROVIDER` with
`Classification.ITAR` and never the hosted tier. A second test covers
the half a stub can never reach — that the **real** `get_provider`
raises `CloudPolicyError` for a hosted build of an ITAR file.

**Not a stale wrapper, and §1's entry is unaffected.** No Qt lookup is
involved anywhere in the send path's routing decision: the
classification comes from the editor reader and the route from
`kenforma/ai/_policy.py`. The lesson §1 does share is the one about
green runs — a test that passes because something has not happened yet
is as uninformative as a suite that passes because it crashed early.


### `tests/test_gpu_sparse_mate_solver.py::TestExampleAssemblyParity::test_backends_agree_on_solved_transforms[bolt_stack.kenforma]` — fixed in #294, not environment-sensitive after all

**Correction to this entry, 2026-09-09**, caught while verifying the
kernel seat's own rollover note against the tree (its §4) rather than
by any seat asking directly — the entry below was superseded before
this pass even started, and stayed open only because nobody had
checked. `tests/test_gpu_sparse_mate_solver.py:114` reads **`'bolt_
stack.kenforma': 1e-7`** on `main` today, not the `1e-9` this entry's
title still names; the parametrize id has moved with it.

**What was actually happening, per the kernel seat (#294): two causes,
not one, and not environment sensitivity.** #261's grounding fix (the
warm-start entry above) stopped a re-derivation that had been making
the dense/sparse comparison vacuous — masking a real, always-present
difference: the dense backend's `solve_assembly` stops as soon as its
RMS residual clears its own `tol=1e-8` (measured 4.205e-09, sometimes
at iteration zero), while the sparse backend keeps going to 1.2e-15,
leaving `plate_top` 5.000e-09 apart between them — a full order of
magnitude looser than the `1e-9` the test was asserting. Not BLAS,
JAX-vs-CPU, or scipy version, as this entry speculated: the same
divergence on the same commit, previously invisible because the
grounding bug made the two backends agree on the wrong thing instead of
disagreeing correctly on the right one. **Fixed in #294** by widening
the test's own tolerance one decade (`1e-9` → `1e-7`), not by touching
either solver.

### `tests/test_suggest_dimensions_panel.py::TestWorkerRoundTrip::test_run_produces_a_result_and_settles` — fixed in #309, the cause was not the timer

**Original finding, 2026-09-08**: failed once on the lead's `-n 4`
integrated run of PRs #185–#189, passed alone every time, and again on
a second twelve-PR integrated run — a contention-dependent pattern QA
traced to the test's fixed 60-second `QTimer.singleShot` budget on
`SuggestDimensionsPanel`'s real OCC-backed worker thread, proposing
three robust forms for the UI seat to choose from.

**The real cause, found by the UI seat (#309): not the budget.**
`_AutodimWorker.run()` had no `try`, and PyQt calls `qFatal` — process
abort, exit 134/SIGABRT — on an exception escaping a `QThread.run()`.
A one-line stub that raises took the whole interpreter down mid-suite,
printing a traceback and nothing after it: under `pytest` that is a
dead worker with no failing test to explain it, exactly what "failed
once, passed on re-run" looks like from outside. The worker's own
docstring claimed to mirror `ai_panel.py`'s `_ApiWorker`, which *does*
wrap its body in `try/except` — this one had dropped the guard the
pattern it cited was built around.

**Fixed in #309**: the `try/except` restored, `_on_worker_finished`
added as a backstop so a run that ends without a result cannot leave
the header reading "working…", and the test's wait replaced with
`settle()` (a generous `QThread.wait` for genuinely being stuck, plus a
one-second pump for already-queued signals that costs microseconds
regardless of load). No fixed budget is spent on OCC work in the test
any more. A same-round commit ("Every QThread in `ui/` catches, and a
test that says so") generalised the guard and its test across
`kenforma/ui/`, per the pattern-gap this fix found.

### `tests/test_gl_render_benchmark.py::TestThePreflightEstimate::test_a_clamped_window_is_noticed_rather_than_fitted` — fixed in #357, was timing the machine, not the estimator

**Never previously registered** — found and fixed by the GPU seat in
the same pass, recorded here per the lead's ask rather than left with
no entry to close.

Failed about 3 runs in 5 under `-n 8` on the laptop, with nothing wrong
in `_preflight_estimate` itself. The test built a fake widget charging
a stated number of milliseconds via a real busy-wait, then asserted the
estimator recovered that number from `perf_counter` to within 50%; its
synthetic frame was 2.4 ms, and a 2.4 ms spin that gets descheduled
reads 5 ms and up under load — the assertion was measuring machine
contention, not the two-point-fit arithmetic the class actually cares
about.

**Fixed in #357**: `FakeView` now charges its cost to a counter
standing in for the estimator's module-global `time` (`Clock.
__getattr__` falls through to the real `time` for anything else), and
the bounds tighten from ±35%/±50% to floating-point equality — a
strictly stronger assertion, not a loosened one. A new `test_it_reads_
a_real_clock` keeps one real `perf_counter`-timed spin with a
lower-bound-only assertion, so the class could not silently stop timing
altogether. Incidentally deletes 21.7 s of busy-wait from the class
(~22 s → 0.52 s), removing a fair share of the contention the
neighbouring case was flaking on. Measured: the class run 10× under 8
competing busy-loops on 4 cores — 10/10 passed against the old test's
1 failure in the same 10 runs.

### `tests/test_assembly_solver.py::TestWarmStart::test_warm_start_flag_set[dense]` — was a real bug, not a flake, not `_GLOBAL_CACHE`

**Correction to this entry, 2026-09-08**, per the kernel seat's handoff
check (#276) flagging that the fix had landed (#261) while this entry
still attributed the failure to cache/process-shared state and called
the mechanism unproven. It was neither. **Closing with the corrected
diagnosis** rather than leaving a stale "open" entry pointing at the
wrong file.

**The real cause:** `solve_assembly` inferred which instance was
grounded by checking which ones were still at identity transform —
reading `inst.transform`, which the same function *writes* when it
applies a solution. So a second solve asked the grounding question of
different poses and got a different answer (on `engine_mount`: 2 free
instances, then 1 — the free vector went from 12 numbers to 6).
`_GLOBAL_CACHE` was never at fault: it correctly checked `len(cached)
== len(x_cold)` and refused a wrong-length vector, silently falling
back to cold start. Warm-starting had quietly stopped on the second
solve of **every** assembly grounded by inference (no `FIXED` mate),
not only the one this test names. **Fixed in #261** by inferring the
ground once per assembly and remembering it, including "nothing
grounded" — re-deriving it later from self-written poses was the whole
defect. Reproduces **serially**, with no `-n 8` needed — QA's earlier
"can't race across xdist workers, must be within-worker ordering"
mechanism trace was reasoning correctly about the wrong bug, since the
actual defect had nothing to do with process boundaries at all.

### `tests/test_drawing_weld.py::TestTheShippedWeldmentSheet` (5 cases) — a marker-filter artifact, not an environment gap

**Found while investigating the UI seat's #280 report** of five
failures in this file on a pip-`PyQt6`, no-OCC sandbox, against the
drawings seat's passing conda env — the lead asked whether it was a
font, cairo, or SVG-parser version difference. **It is none of those.**
The whole class is already `@pytest.mark.occ` (line 893) and correctly
fails with `HLRUnavailableError: pythonocc-core is required for HLR
projection` when run **without** the standard marker filter. Reproduced
directly: `pytest tests/test_drawing_weld.py -q` (no `-m`) → 5 failed,
108 passed, in a fresh pip-`PyQt6`-offscreen-no-OCC env built for this
check (`apt-get install libegl1 libgl1`, `pip install PyQt6`, no conda,
no `pythonocc-core`); the same env with the cloud tier's actual
selection, `pytest tests/test_drawing_weld.py -m "not occ and not gpu
and not display and not latex"`, gives **108 passed, 5 deselected** —
zero failures. The marker was already correct; whatever produced #280's
count ran the file (or the suite) without applying it. **A seat without
OCC can trust the drawings sweep** run the standard way; closing with
no action needed on the drawings seat's side.

## 3. Proposal: telling the known worker crash from a new regression, mechanically

Once `--max-worker-restart=0` lands (drafted, `docs/draft-workflows/
hardware.yml`, still unapplied), every worker death on an integration
run becomes a **hard failure of the whole run** — that is the point of
the flag, since today's silent rerun-and-report-clean is worse. But it
also erases a distinction the lead currently draws **by eye**: is this
red run §1's known, still-open heap corruption (three sessions'
diagnosis, no fix yet, not blocking on its own) — or an unrelated new
regression that happens to kill a worker too? The register exists so
that judgment call does not have to be re-made from scratch each time;
right now it still requires reading the crash location and comparing it
against this file's prose. Below is a way to make that comparison a
script's job instead of a reader's.

**Tier 1 — free, from the log alone.** pytest-xdist's own vocabulary
already separates the two shapes of red: a `FAILED`/`ERROR` line is a
Python-level assertion or exception; a `[gwN] node down` line is a
process that stopped reporting. pytest `-q` can glue that token onto
progress dots; `scripts/classify_worker_crash.py` matches it anywhere
on the line, so a dotted node-down with zero `FAILED`/`ERROR` is the
same known-crash shape as a bare node-down. A run with **at least one
`node down` and zero `FAILED`/`ERROR`** is crash-shaped, not
regression-shaped — recording that split costs nothing beyond grepping
output every integration run already produces. This alone does not confirm *which*
crash, but it already beats reading the whole transcript: a run mixing
a `node down` with a real `FAILED` elsewhere is never this entry, since
every occurrence recorded here (§1's tally and #368/#380's) has run
clean everywhere else.

**Tier 2 — a signature match, needs a core dump.** Tier 1 can't
distinguish this heap corruption from any other native crash that also
happens to leave no Python-level failure behind. #367 already did the
check that would: `ulimit -c unlimited`, gdb on the resulting core,
read the top frames. This entry's confirmed signature is three function
names — `QKeySequence::QKeySequence(QKeySequence const&)`,
`meth_QAction_shortcuts`, `convertFrom_QList_0100QKeySequence` — found
at the fault in every capture so far, even as the *crashing test*
moved across three sessions and four sites (§1's "four crash sites"
table). That instability is exactly why matching on the test name is
the wrong axis and matching on the fault site is the right one. A small
script (proposed path: `tools/classify_worker_crash.py`, core file in,
verdict out) that runs `gdb -batch -ex bt <core>` and checks whether
those three names appear in the backtrace turns #367's by-hand
diagnosis into a repeatable gate: **match → this entry, tally the
occurrence here, don't block the merge on it alone; no match (different
top frames, or Tier 1 didn't fire because a real `FAILED` was also
present) → a new regression, block and investigate** exactly as any
other red run would be.

**What this doesn't solve, stated rather than hidden.** Tier 2 needs
`ulimit -c unlimited` and a writable core-dump path on the laptop
runner, neither confirmed there yet — this is a proposal, not a shipped
gate. Until it's built, Tier 1 alone is still worth having: it turns
"any `node down` is ambiguous, read the transcript" into "a `node down`
with nothing else red is presumptively this family, worth a second
look before treating the run as newly broken" versus "a `node down`
alongside a real `FAILED` is definitely new" — a strictly better
starting point than eyeballing it, even before Tier 2 exists to make
the presumption a confirmation. **Owner: whoever next has laptop
access** to confirm `ulimit -c unlimited` and gdb are both available on
the self-hosted runner — QA can write the classifier script once that's
confirmed, but cannot confirm it from a sandbox with no laptop access
this round.
