# Handoff — planner seat (P), 2026-09-07

Written per `docs/team-plan.md` §7 as the last act of the first planner session,
rolling under the cost policy of 2026-09-07. **The replacement is a Sonnet 5
session reading this cold**, so the validation commands are spelled out in full
rather than described.

Ten rounds, eight merged PRs: **#5, #10, #17, #28, #30, #38, #49, #59, #73, #88,
#89** (the last still open as this is written).

---

## 1. Where the work stands

**Which file carries which record.** This is the first thing to know, because the
seat's whole job is keeping these four consistent with the tree and with each
other.

| File | What it is | Rewritten |
|---|---|---|
| `docs/STATUS.md` | **The** current-state document. Where anything disagrees with it, it wins. §3 verified numbers, §4 the numbered open-items table everything else points at, §5 the where-to-look map | Every round |
| `ROADMAP.md` | What is next, per seat, plus the phase roadmap and the next round's candidate list | Every round |
| `docs/decisions.md` | Dated decisions, newest first. **Superseded, never rewritten** | Appended |
| `docs/team-plan.md` | §2 seats and models, §4 working rules, §5 the per-round status table, §7 rollover | Sections as they change |

Two documents are narrower and authoritative inside their scope — do not restate
their numbers, cite them: `docs/face-binding-status.md` (OCC seat) and
`docs/drawings-architecture.md` (drawings phases).

**Phases.** C1 closed round seven. **D5 closed round nine and, with §11.6
confirmed, closes with nothing outstanding.** D6 is outlined in
`docs/phase-d6-outline.md` at ~2 to 2.7 weeks and starts in round ten with the
assembly drawing type.

**Nothing in §4 is waiting on Andrew** as of this handoff. That was not true for
most of the project's life, and it is worth keeping true.

---

## 2. What I know that the docs do not

### The validation pass, which is the seat's real deliverable

Four checks, run before every commit. They exist because each one caught
something the diff did not show. Run them as one script from the repo root:

```python
# save as /tmp/validate.py, run: python3 /tmp/validate.py
import re, pathlib
FILES = ['docs/STATUS.md','docs/decisions.md','ROADMAP.md','docs/team-plan.md',
         'README.md','DESIGN.md','INSTALL.md','docs/phase-d6-outline.md',
         'docs/drawings-architecture.md']
fail = []
st = pathlib.Path('docs/STATUS.md').read_text()
items = dict(re.findall(r'^\| (\d+) \| (.*?) \|', st, re.M))
STOP = set('the a an and or of to in on is are not it its that this for with as by from be no does'.split())
w = lambda x: {q for q in re.findall(r'[a-z_]{4,}', x.lower())} - STOP

for f in FILES:
    t = pathlib.Path(f).read_text()
    # 1. every relative markdown link resolves
    for m in re.finditer(r'\]\(([^)#][^)]*)\)', t):
        tgt = m.group(1).split('#')[0]
        if tgt.startswith(('http', 'mailto:')) or not tgt:
            continue
        if not (pathlib.Path(f).parent / tgt).resolve().exists():
            fail.append(f'{f}: dead link {tgt}')
    # 2. every "§4 item N" resolves AND its topic matches the item
    for m in re.finditer(r'STATUS(?:\.md)? §4 item (\d+)', t):
        n = m.group(1)
        if n not in items:
            fail.append(f'{f}: §4 item {n} does not exist'); continue
        if not (w(t[max(0, m.start() - 400):m.start()]) & w(items[n])):
            fail.append(f'{f}: §4 item {n} topic mismatch -> {items[n][:55]}')

# 3. STATUS header SHA and commit count agree with its own §3 table
hdr = re.search(r'HEAD when measured:\*\* `([0-9a-f]+)`.*?([\d,]+) commits', st, re.S)
tbl = re.search(r'\| Commits on `main` \| \*\*([\d,]+)\*\*', st)
if hdr.group(2) != tbl.group(1):
    fail.append(f'header {hdr.group(2)} != table {tbl.group(1)}')

# 4. team-plan section numbers ascend
nums = [int(n) for n in re.findall(r'^## (\d+)\.', pathlib.Path('docs/team-plan.md').read_text(), re.M)]
if nums != sorted(nums):
    fail.append(f'team-plan sections out of order: {nums}')

print('\n'.join(fail) if fail else 'ALL CHECKS PASS')
```

**Add a fifth, ad-hoc check every round** for whatever number just changed — a
regex for the *superseded* value, allowing lines that explicitly mark it as
historical. Examples that earned their place: `3,097 mates`, `527 of 704`,
`4,140`, `368 ms`, `no xfails remain`, `Needs Andrew`, `§11.6 still open`, and
any surviving `Venus` outside the three deliberate exceptions.

**What each check has actually caught:**

- **Check 2 is the one that pays.** Six pointers in one round whose *numbers*
  resolved but whose *topics* did not, after §4 was renumbered — one pointed at
  an item I had deleted. A number-only check would have passed all six.
- **Check 3** caught a shipped internal inconsistency (PR #17): the STATUS header
  said one commit and §3 said another, because an edit script raised **before**
  its `p.write_text()`. See the trap below.
- **Check 4** caught §7 landing before §6.
- **Check 1** has never fired. Keep it anyway; it costs nothing.

### Three traps that have each bitten more than once

**The abort-before-write.** A Python edit script that asserts, then writes, loses
*everything* when the assert fails — including edits it made in memory before the
failure. This shipped a wrong STATUS header once and silently dropped a whole
ROADMAP edit another time. **Write one script per file, and end each with its own
`write_text()`.** Never batch several files behind one set of asserts.

**Shallow clones lie about history.** The sandbox clone is shallow. `git log`
will show you a commit as "the first" when it is only your clone's boundary. I
wrote a wrong commit hash into two documents this way, and the same trap has
caught three seats. **Run `git fetch --unshallow` before quoting any hash.**

**Internally consistent and wrong.** The worst error I shipped passed all four
checks: I claimed the `dev` extra was what stopped `osqp` skipping. It was
consistent across three documents and propagated forward two rounds. `osqp` is in
the `gpu` extra — `setup.py` says so. **The checks verify the docs agree with
each other. Only reading the source verifies they agree with the tree.**

### How to write the round record

- **Measure everything yourself**, in the sandbox, with the command recorded
  beside the number. Never copy a figure from a brief or a previous doc. Briefs
  have been wrong (PR #45 described as open when it had merged; benchmark figures
  quoted pre-fix), and catching that is the seat's value.
- **Mark anything needing OCC, CUDA, a display or TeX as explicitly unverified
  here.** The sandbox has none of them.
- **When a number changes, say why.** "3,097 mates → 2,098 mates" looks like a
  regression and is not: the concentric-mate fix changed how many constraints
  describe the same assembly. Free DOF (5,994) was unchanged and is the honest
  invariant. A number without its mechanism gets misquoted.
- **Never delete history.** Supersede: a stale doc moves to `docs/archive/` with
  a note at the top; a superseded number keeps its historical mention annotated.

### The pattern worth carrying

The project's highest-value findings all came from auditing the **mechanism**
rather than the results, and all of them were green at the time: 38 property
tests skipping for a missing `hypothesis`; the GL viewport tests skipping for a
missing `PyOpenGL`; a render benchmark timing CPU submission; **every PDF
arrowhead since D3 drawn mirrored**. Green means nothing asserted is failing. It
never means everything intended is running.

---

## 3. Open questions, with owners

| Question | Owner |
|---|---|
| §4 items 1 and 2 — the laptop queue, and the unpinned runner environment | Seat Q |
| §4 item 5 — the D1 doc correction (decided: in place) | Seat 1 |
| §4 item 16 — organisation config and the `QSettings` **migration**, which carries API keys and git tokens | Seat 5 |
| §4 item 17 — NOTES wrap (decided: wrap) | Seat 3 |
| Whether D6's ~2–2.7 week estimate holds — the assembly drawing type is the only untested part | Seat 3, round ten |
| Surface finish and weld symbols as a D5.9 — the D6 outline's one open recommendation | Andrew |

---

## 4. First three things I would do next

1. **Read `docs/STATUS.md` end to end, then `git log --oneline -30`**, and check
   the header SHA against `git rev-parse origin/main`. If they differ, the
   document is stale and re-measuring is the first task, not the second.
2. **Save the validation script above and run it.** It should print
   `ALL CHECKS PASS` on a clean tree. If it does not, that is a real finding
   before you have written a word.
3. **Write the round-ten record.** Round ten dispatched seven seats; the shape is
   in `ROADMAP.md`'s per-seat sections. Re-measure §3, update §4, append to
   `decisions.md`, refresh `team-plan.md` §5, and put the round-eleven candidates
   in `ROADMAP.md`. PR bodies are capped at 400 words plus tables (§4.4).

---

*One thing that is easy to miss: PRs have merged twice with no webhook reaching
this session. Both times the scheduled check-in caught it. Verify state with
`git merge-base --is-ancestor <sha> origin/main` rather than trusting an event
to arrive.*
