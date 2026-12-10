# Phase C2 — transitive pulls

**Status: closed, 2026-09-09.** Written 2026-09-08 by seat 6 against `main`
at `c7cb124`; C2.a (#299), C2.b (#307), C2.c (#313) and C2.d (#321) shipped
the same day, and the default Andrew chose landed the next.
**Prerequisite:** Phase C1, closed — `docs/phase-c1-collaboration-design.md`.
**Decisions:** §5's four questions were answered 2026-09-09, all as
recommended. Recorded there.

C1 pulls a part from another repository. This phase is what happens when the
part you pulled pins parts of its own.

---

## 1. What happens today, measured

C1's design doc says (§8): *"No transitive pulls. A pulled part that itself
pulls parts is out of scope for C1; it needs cycle detection and a lock
format. **C1 errors clearly if it sees one.**"*

**It does not.** `parse_pins` is called on the local assembly file and nowhere
else — never on a file that was just pulled — so nothing looks. Reproduced
with three throwaway `file://` repositories: repo A serves a part, repo B
serves an assembly pinning A, a local assembly pins B.

```
1. kenforma pull top.kenforma
   file:///…/repo_b@main asm/sub.kenforma → 6dd2c749b2 [UNCONTROLLED] (updated)
   1 part(s) pulled                      ← reports success

2. the pulled file carries 1 pin of its own   ← nobody looked

3. kenforma run top.kenforma
   sub.kenforma: Execution error: parts/l_bracket.kenforma at commit
   596d6d4812 is not in the local cache. Run `kenforma pull`.
```

Three things are wrong with that, in increasing order of cost:

- **The pull reports success on a tree that cannot be built.** A silent
  partial success is the failure mode C1 was careful to avoid everywhere
  else.
- **The error arrives at run time**, one layer down, naming the *inner*
  part — a file the user has never seen in their own assembly.
- **It names the command the user already ran.** `kenforma pull` on their
  assembly is exactly what produced this state, and running it again will
  produce it again. There is no sequence of documented commands that fixes
  it; the way out is to hand-write a pin for a repository you did not
  choose.

**The one thing that does hold is the important one.** The C1.d
classification boundary survives the extra layer, and this was measured
rather than assumed: an `UNCONTROLLED` sub-assembly pinning an `ITAR` part
is refused at the moment it inserts, *"Refusing to bring
parts/nozzle.kenforma … into assembly 'rig'"*, because `Assembly.insert`
checks every edge against the classification of the file that declares it.
Each edge is checked against its own declaring file, so the most restrictive
level along a path wins by construction. **C2 must not weaken that, and the
cheapest way not to is to reuse it rather than re-derive it.**

---

## 2. What the phase is

Make `kenforma pull` follow the pins in what it pulls, so that a pull either
produces a buildable tree or says exactly why it cannot.

Almost all of it already exists:

| Needed | Exists as | Note |
|---|---|---|
| Find pins in a pulled file | `parse_pins` | Static, no execution. Already used on the local file; C2 points it at the fetched bytes. |
| Fetch one pin | `pull_part` | Unchanged, including the probe, the write-root choice and the CI refusal. |
| Refuse an edge on classification | `pull_part(into=…)` | Given the *declaring* file's header, which is the rule §1 measured at run time. |
| Identify a node | `_pin_key` | `(url, path, ref, commit)`, already used by `--record-geometry`. |

What does not exist is the walk: a depth-first traversal with a visited set,
a path stack for cycles, and a report that names which repository each nested
part came from.

### 2.1 The walk

```
pull(file, into):
    for each pin parsed from file:
        result = pull_part(pin, into=into)          # C1, unchanged
        if key(pin) in path:  raise CycleError(path + [key])
        if key(pin) in seen:  continue              # a diamond, not a cycle
        pull(the pulled bytes, into=classification of the pulled bytes)
```

Two guards, doing different jobs. **`seen`** stops a diamond costing twice —
two parts pinning the same third part is ordinary, not an error. **`path`**
catches a genuine cycle and names the whole loop in the message, because "a
cycle was found" without the loop is a bug report the user cannot act on.

Depth-first, so a part is in the cache before the assembly that inserts it is
executed.

### 2.2 `into` is the declaring file's classification, not the root's

The nested pull's boundary argument is the classification of the file that
holds the pin, not of the assembly the user typed. That is not a relaxation:
§1 measured that a permissive middle layer does not launder a controlled
part, because the edge below it is checked against *that* middle layer, which
is itself only reachable if the edge above allowed it. Every edge checked
against its own declarer gives the most restrictive level along the path,
which is the property C1.d wanted.

Stating it the other way — always check against the root — would be
*stricter*, and wrong: it would refuse an `ITAR` sub-assembly's own `ITAR`
part when the root is `ITAR` too but the middle declares nothing. The rule
that matches load time is the rule to use, because pull time and load time
disagreeing is how a pull succeeds and a build fails.

### 2.3 No lock file

C1's note assumed one. It is not needed, and this is the design's one real
simplification: **a pin already names a commit**, so the transitive closure
is fully determined by content the pins already address. A lock file would be
a second, mutable copy of a graph that is already immutable — with the usual
consequence that the two disagree and nobody knows which is right.

`--update` moves only the pins in the local file. A nested pin moves when the
sub-assembly's own commit moves and not before, which is the whole point of
pinning a commit: the person who owns that assembly decides when its parts
move, exactly as you decide when theirs does.

---

## 3. What a user sees

```
$ kenforma pull mount.kenforma
  file:///…/brackets@release-1 parts/l_bracket.kenforma → db88fa419f [UNCONTROLLED]
  file:///…/frames@v2 asm/subframe.kenforma            → 41c7e0a982 [UNCONTROLLED]
    ← file:///…/rails@v1 parts/rail.kenforma           → 9e2b117c40 [UNCONTROLLED]
    ← file:///…/rails@v1 parts/bracket.kenforma        → 9e2b117c40 [UNCONTROLLED]
4 part(s) pulled from 3 repositories, 2 of them not named in mount.kenforma
```

The last clause is the part worth arguing over. A recursive pull fetches from
repositories the user never wrote down, which is a supply-chain fact and
should read as one: the count is stated whether or not anything went wrong.

**Shipped as a list rather than a count**, which is the one place the mock
above was too thin: a count tells a reader something happened and a URL tells
them what, and the difference matters most to the reader who was not
expecting either.

```
Fetched from 2 repositories mount.kenforma does not name:
    file:///…/rails
    file:///…/frames
```

`--status` answers the same question offline, from the cache alone, walking
as far as the cache goes:

```
$ kenforma pull mount.kenforma --status
  line 7: …/frames@v2 asm/subframe.kenforma (41c7e0a982) [UNCONTROLLED; geometry not pinned] — cached
      pins 2 part(s) of its own
    ← pinned inside: …/rails@v1 parts/rail.kenforma (9e2b117c40) […] — cached
```

A branch ends where the cache does, and that is the honest answer rather than
a gap: it is also exactly what a pull would have to go and fetch. Every row
carries its nested count even under `--no-recursive`, so "there is more down
there" is visible without the walk.

**Where a repository became controlled, the list says so** — decision 4:

```
Fetched from 2 repositories mount.kenforma does not name:
    file:///…/nozzles  [ITAR CONTROLLED — this machine now treats the whole repository as controlled]
    file:///…/rails
```

A cycle:

```
ERROR: parts/a.kenforma pins a part that pins it back:
    mount.kenforma
      → repo-a@main parts/a.kenforma
        → repo-b@main parts/b.kenforma
          → repo-a@main parts/a.kenforma   ← here
```

---

## 4. Plan

Four commits, each green on its own, none needing the next.

| | What | Value if the phase stalls here |
|---|---|---|
| **C2.a** | ~~Detect a nested pin and refuse~~ **report**, clearly, at pull time — *shipped, PR #299* | Replaces today's misleading run-time error. **Worth shipping alone**, and it is what C1's doc already claims happens. |
| **C2.b** | The recursive walk, with `seen` and the cycle guard — *shipped*, behind a flag then, the default now | Transitive pulls work. |
| **C2.c** | The report of §3, and `--no-recursive` — *shipped* | The supply-chain fact is visible; the opt-out exists. |
| **C2.d** | The boundary tests: a controlled edge under a permissive middle, ~~a cycle through a controlled repo~~, a diamond — *shipped* | The property §1 measured stays measured. |

**C2.d dropped one of its three cases.** A cycle through a controlled
repository cannot be built for the same reason any cycle cannot (see below),
so a test of it would be a test of a fabricated input pretending to be a real
one. The two that can be built are shipped, and the third case the walk
itself created — a diamond whose two arms have different clearances — is
shipped with them, because it is the one `seen` could have got wrong.

C2.a first is deliberate. If Andrew's answer to question **1** below is "not
by default", C2.a is the whole phase — and it is strictly better than today
either way. *(This paragraph said "question 2" when written; it is question 1
that decides the default, and question 2 is the depth limit.)*

### C2.a reports rather than refuses, and this table said refuse

Corrected on a measurement taken while building it: **pinning the nested
parts in your own assembly already works today**, because pulling them fills
the same cache the sub-assembly reads. A refusal was the obvious move and
would have broken the one workaround anybody has. What was wrong was never
that the pull happened — it was that it called an unbuildable tree a success.
So C2.a reports, names both fixes, and exits non-zero;
`TestTheWorkaroundStillWorks` pins the case a later refusal would break.

### What C2.b found: a cycle through pinned commits cannot exist

§2.1's cycle guard is insurance, not a fix for a reachable bug. For `A@x` to
pin `B@y` while `B@y` pins `A@x`, each commit's content would have to contain
the other's hash, and a hash covers the content that names it. C1's note
assumed cycle detection was what this phase needed; what it actually needed
is the **`seen`** set, because a diamond — two parts pinning the same third —
is ordinary and common. The guard stays, driven directly in tests rather than
through git, and would start earning its keep the day anything follows a ref
instead of a commit.

---

## 5. For Andrew — answered 2026-09-09

**All four as recommended.** What each one settled, and where it lives:

| | Decision | In code |
|---|---|---|
| 1 | **Recursive by default**, `--no-recursive` to opt out | `pull_assembly(recursive=True)`, and `status_assembly` with it — one flag, one meaning, both verbs |
| 2 | The depth limit of **8** stands | `MAX_PULL_DEPTH`, bounding the pull and the `--status` survey alike — **and, since 2026-09-09, said out loud by both** (see below) |
| 3 | A nested part's geometry hash is **reported, not failed** | As built: it lives in someone else's file and is not ours to write |
| 4 | A pull **may mark a repository the user never named as controlled** | The per-URL escalation `pull_part` already did; the report now says so on that repository's own line |

Answer 4 is the one worth reading twice. It is correct and it is surprising:
pulling one assembly can change how this machine treats a repository nobody
typed. So the fact is not left to be discovered in the cache layout — the
line that lists a repository the assembly does not name says, where it
applies, that the whole of it is now treated as controlled.

The original questions and their reasoning follow, unedited.

1. **Recursive by default, or behind `--recursive`?** *Answered: yes, by
   default.* Recommendation:
   **by default, with `--no-recursive` to opt out**, because today's default
   is a pull that reports success on a tree that cannot be built, and that is
   worse than fetching more than you asked for. The counter-argument is real
   and is why this is a question rather than a decision: a default-on
   recursive fetch reaches repositories the user did not name. §3's report
   exists to make that visible rather than to make it acceptable.

2. **A depth limit?** *Answered: 8 stands.* Shipped as `MAX_PULL_DEPTH`, and
   it bounds the `--status` survey as well as the pull.

   *"Bounds both" was true of coverage and not of reporting, and that gap
   was closed 2026-09-09.* The pull raises `this pin graph is deeper than 8
   levels` when a child lands past the limit; the survey stopped descending
   one hop earlier and returned its rows saying nothing, so `--status`
   showed a clean tree — exit 0 and all — for a graph the pull then refused.
   Wrong in the worst direction for a verb whose whole job is to preview the
   other one. A survey row now carries `depth_stopped`, the CLI prints the
   pull's own sentence beside the deepest row that still holds pins, and it
   exits non-zero, matching the rule `_report_nested` already set: exit 0
   only when the tree can actually be built. `--no-recursive` is not a depth
   stop — every row holds unwalked pins then, and the user asked for that.
   Recommendation: **8, with an error naming the chain.**
   Not because 8 is principled, but because an unbounded walk over other
   people's repositories should have a number somebody chose. A real
   assembly tree that needs more than 8 levels of cross-repository nesting is
   a thing to look at rather than to serve.

3. *Answered: report, do not fail.* **A nested part's `geometry_hash` cannot
   be recorded by us.** It lives in
   someone else's file. Recommendation: **report it, do not fail** —
   `--record-geometry` records what it can and names what it cannot, since
   the alternative is a command that can never succeed on a transitive tree.

4. *Answered: yes, wanted — and the report names it.* **Does a nested
   repository's classification get recorded?**
   `record_repo_classification` already escalates per URL, and a nested pull
   goes through `pull_part`, so this happens with no new code.
   Recommendation: **confirm that is wanted**, because it means pulling one
   assembly can mark a repository the user never named as controlled — which
   is correct, and surprising.

---

## 6. What this phase will not do

- **No push.** Unchanged from C1.
- **No lock file.** §2.3.
- **No version resolution.** Two pins on the same repository at different
  commits are two different parts and both are pulled. Choosing one is a
  package manager's job and this is not one: a CAD assembly that uses two
  revisions of a bracket is a legitimate assembly.
- **No de-duplication of identical parts across repositories.** The cache is
  keyed by commit and path; two repositories serving byte-identical files are
  two entries. Disk is cheaper than a wrong identity.
- **No change to what the boundary rule means.** C2 applies C1.d's rule at
  more edges; it does not redefine it.
