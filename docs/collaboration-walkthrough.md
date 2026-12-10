# Pulling parts from another repository

**Audience:** anyone building an assembly out of parts somebody else maintains.
**Status:** phases C1.a–C1.e are shipped and this describes them, including the export-control boundary (C1.d).
**Design and decisions:** `docs/phase-c1-collaboration-design.md`.

## The idea

Kenforma parts are text in git, so sharing one should be a git operation, not a database. An assembly names a part in someone else's repository, pins the exact commit it was built against, and pulls that commit into a local cache. No central PLM, no submodules, no copies that quietly drift.

The parts of that sentence that carry weight:

- **Pinned.** You build against a commit, not against whatever the branch says today. The pin lives in your assembly file, so a code review sees a dependency move.
- **Pulled explicitly.** `kenforma pull` reaches the network. `kenforma run` never does — it reads the cache and tells you what to run if something is missing. Opening a file should not start a fetch.
- **Verified.** Every pull re-checks the content hash and the classification recorded in the pin. So does every load from the cache.

## Try it in one command

```
python scripts/collaboration_demo.py
```

That builds two throwaway git repositories in a temporary directory — a "structures team" repo that owns a bracket, an "engine team" repo whose assembly pins it — walks the whole workflow, ends by showing the export-control boundary refuse a controlled part, and deletes them afterwards (`--keep` leaves them). Nothing touches the network, your home directory, or any repository you care about; the remotes are `file://` URLs into the temp directory and the cache is redirected there too, and the "controlled" part it publishes is the same synthetic bracket with an ITAR header on it.

The rest of this page is that script, explained.

## The walkthrough

### 1. Write the pin

In the assembly, name the repository, the file inside it, and the ref you intend to follow:

```python
from kenforma.assembly import Assembly
from kenforma.collab   import RemotePart

assembly = Assembly(name='mount', units=units, base_path=__file__)

bracket_pin = RemotePart(
    url  = 'https://github.com/example-org/brackets.git',
    path = 'parts/l_bracket.kenforma',
    ref  = 'release-1',        # required: say what you are following
    name = 'bracket',
)

bracket = assembly.insert(bracket_pin)
bracket.fixed()
```

`ref` has no default. A branch or tag is a statement of intent — "I follow the release tag", "I track main" — and a pin that does not state it is one nobody can reason about later when it moves.

`url` may be `https://`, `ssh://` or `file://`. `file://` is a first-class transport, not a testing convenience: two repositories on one machine is a real workflow.

### 2. Ask what is pinned

```
$ kenforma pull mount.kenforma --status
  line 16: file:///…/brackets-repo@release-1 parts/l_bracket.kenforma (unpinned)
           [classification not recorded] — unpinned
```

`--status` fetches nothing, so it works offline. Right now the pin names a ref and no commit: there is nothing yet to build against.

### 3. Running it now fails, and says how to fix it

```
$ kenforma run mount.kenforma
Status:         ❌ FAILED
  ✗ Execution error: parts/l_bracket.kenforma from file:///…/brackets-repo@release-1
    has no commit pinned. Run `kenforma pull <assembly> --update` to resolve it.
```

This is deliberate. Resolving a remote part reads the local cache and never fetches, so a run cannot surprise you with a network call — or with a different part than you had yesterday. When something is missing, the error names the command that fixes it.

### 4. Pull, and record what was pulled

```
$ kenforma pull mount.kenforma --update
  file:///…/brackets-repo@release-1 parts/l_bracket.kenforma
      → db88fa419f [UNCONTROLLED] (updated)
1 part(s) pulled, 1 pin(s) updated in mount.kenforma
```

`--update` resolves the ref to a commit and writes three things back into your file:

```python
bracket_pin = RemotePart(
    url  = 'file:///…/brackets-repo',   # the structures team's repo
    path = 'parts/l_bracket.kenforma',
    ref  = 'release-1',
    name = 'bracket',
    commit = 'db88fa419f86f288fbe38bcc0b650d7738a9d887',
    file_hash = 'sha256:03d64fd2fabcb24757b0d66389466c72ed5a5ee02f803688aba41e5ec8a1f2ba',
    classification = 'UNCONTROLLED',
)
```

Your comments and formatting survive — the rewrite edits those keyword values and nothing else. It never touches `url`, `path` or `ref`: `--update` records what it pulled, not what you asked for.

Commit that diff. It is the whole point: a reviewer can see which part moved and to what.

### 5. Build

```
$ kenforma run mount.kenforma
Classification: UNCONTROLLED
Status:         ✅ OK
Assembly:       'mount'
Instances:      1
```

`Assembly.insert` resolved the pin out of the cache. `RunResult.remote_parts` lists what an assembly actually resolved, so tooling can report dependencies without re-parsing the file.

### 6. Pull again — nothing happens

```
$ kenforma pull mount.kenforma
  file:///…/brackets-repo@release-1 parts/l_bracket.kenforma
      → db88fa419f [UNCONTROLLED] (cached)
```

The commit is already in the cache, so this is offline and instant. It still verifies: the content hash and the classification must match the pin.

### 7. Pin the geometry, not just the file

```
$ kenforma pull mount.kenforma --record-geometry
  line 6: parts/l_bracket.kenforma ← sha256:2f6c…
1 pin(s) recorded in mount.kenforma
```

The pin now carries `geometry_hash` as well as `file_hash`, and every later build checks it. **The two catch different things.** `file_hash` catches the bytes changing under an unchanged commit. `geometry_hash` catches the part changing *shape* when you move the pin forward — an upstream commit whose source is perfectly valid and whose solid is not the one you designed around. `--update` alone would take that without comment.

It is the only `pull` option that runs anything, because the hash is of the evaluated part and no amount of parsing can know it. It builds each pinned part on its own, out of the cache — the same code `kenforma run mount.kenforma` executes and no more — and records nothing for a part that did not build.

### 8. Take a newer upstream, on purpose

```
$ kenforma pull mount.kenforma --update
$ kenforma run mount.kenforma
ERROR: the geometry of parts/l_bracket.kenforma does not match its pin.
```

**That refusal is the feature.** `--update` moved the pin forward and the part on the other end is a different solid — a taller bracket, a moved hole — which `file_hash` cannot see and which your assembly was not designed around. Look at what changed. Then, if it is what you wanted:

```
$ kenforma pull mount.kenforma --record-geometry --rerecord
  line 6: parts/l_bracket.kenforma sha256:2f6c… → sha256:8b41… (shape changed, accepted)
```

`--rerecord` is off by default and does nothing on a pin whose shape has not moved. Accepting a shape change is meant to be something you did, not something that happened.

### 9. A teammate clones your repo

They get the pin in the file, run `kenforma pull mount.kenforma`, and build against exactly the commit you did — not the tip of `release-1`, which may have moved.

## Everyday commands

| Command | What it does |
|---|---|
| `kenforma pull <assembly>` | Fetch every pin at the commit it names, verify, cache. Pins never move. |
| `kenforma pull <assembly> --update` | Move each pin to the tip of its `ref` and rewrite the pin in place. |
| `kenforma pull <assembly> --status` | What is pinned and what is cached, whether each pin's geometry is pinned, and how many parts each pin holds of its own — walked as far as the cache goes. A branch ends where the cache does, which is what a pull would have to fetch. Fetches nothing; works offline. |
| `kenforma pull <assembly> --record-geometry` | Build each pinned part and record its `geometry_hash`. The one option that runs anything. |
| `kenforma pull <assembly> --record-geometry --rerecord` | Accept a shape change after `--update`, replacing the recorded hash. |
| `kenforma pull <assembly> --no-recursive` | Stop at one level: do not follow the pins inside what is pulled, and do not walk them in `--status` either. |
| `kenforma pull <assembly> --timeout 120` | Give a slow remote longer than the 60-second default. |

Taking a newer upstream release is two edits, not one: change `ref` if you are moving to a different tag, then `--update` to record the commit it resolves to.

**Where things are cached.** `~/.kenforma/cache`, or `$KENFORMA_CACHE_DIR` if you set it. One bare mirror per remote (a blobless partial clone, so a 400-part repo does not cost 400 parts to read one bracket), plus each pulled file stored by commit. It is a cache, not project state: deleting it costs one pull.

**A controlled remote is cached somewhere else entirely** — mirror included. See "Export control" below.

**First contact with an unknown remote is a special case**, because a fetch writes objects before anyone can know what they are. Those go to a throwaway probe, which is removed either way — into `$KENFORMA_CONTROLLED_CACHE_DIR` when one is configured, and otherwise into `$KENFORMA_PROBE_DIR` if you name one, or a system temporary directory if you do not. What that transit actually consists of is measured in [docs/collab-probe-residual.md](collab-probe-residual.md); naming a location is how you place it somewhere you have cleared.

## Export control

A part's classification travels with the part. It is read from the `# Classification:` header of the file that was actually pulled, and recorded in the pin.

**Controlled parts have no default cache location.** Pulling an `ITAR CONTROLLED` or `CLASSIFIED` part with no location configured is refused:

```
ERROR: Refusing to pull parts/nozzle_liner.kenforma from …@main: it is
ITAR CONTROLLED, and no controlled cache location is configured. Set
KENFORMA_CONTROLLED_CACHE_DIR to a location cleared to hold controlled
parts. There is deliberately no default: guessing one would write
controlled data somewhere it does not belong, and do it quietly.
```

Set `KENFORMA_CONTROLLED_CACHE_DIR` to a location that is cleared to hold that data, and the pull proceeds — into that location only, with restrictive permissions on the files. (Those permissions are hygiene; the location you chose is the boundary.)

**"That location only" includes the git mirror.** This is worth a paragraph, because a bare mirror sounds like metadata and is not. Kenforma clones with `--filter=blob:none`, which makes a *promisor* clone: asking it for a file that is not there fetches that file and keeps it. And a transport with no filtering support at all — `file://` among them — hands over every blob on the first fetch regardless. So a mirror of a repository that serves a controlled part holds that part's bytes, packed and compressed where no `ls` and no `grep` will show them, and holds them after the upstream repository is deleted.

A remote that has ever served a controlled part is therefore a **controlled remote**, and its whole mirror lives under `KENFORMA_CONTROLLED_CACHE_DIR` alongside the extracted parts. If a repository publishes both controlled and uncontrolled parts, the whole mirror is controlled — the objects are one store and cannot be told apart after the fact.

That leaves the question of how kenforma knows a part is controlled before it has fetched it, which it cannot. **First contact with a commit happens in a throwaway mirror**, outside the ordinary cache: the classification is read from there, and only then are the objects installed under the root that answer chose — or removed with the probe, if the answer is that this pull may not happen. Once a remote is known, the answer is remembered and the probe is skipped. The cost is one extra local object copy on a fetching pull; it adds no network round trip.

`kenforma pull --purge-controlled` empties the controlled root, mirrors and all.

**CI runners are refused by default.** When `CI` is set in the environment, pulling a controlled part is refused unless a human has set `KENFORMA_ALLOW_CONTROLLED_IN_CI` on that runner. You have been cleared to hold the data on your workstation; a runner has not, and a hosted runner is someone else's computer.

**The classification is re-verified, not trusted.** The pin records what was pulled. A later pull that finds a different classification at the same commit is a hard error, and so is loading a cached file whose header no longer matches its pin — the cache is the only copy a run ever reads, so that check happens on every load.

### The boundary rule

**A controlled part may not enter an assembly that has not declared itself.** Not with a flag, not with a confirmation, not with an environment variable — there is no override. The one way through is for the consuming assembly to declare its own classification in its header, which is a reviewable edit in a repository rather than a line of shell history.

Pull a controlled part into an assembly whose header says `UNCONTROLLED`, or has no header at all:

```
$ kenforma pull uncontrolled_mount.kenforma --update
ERROR: Refusing to bring parts/nozzle_liner.kenforma from
file:///…/brackets-repo@release-1 into the consuming assembly: the part
is ITAR CONTROLLED, and the assembly declares UNCONTROLLED.
There is no flag for this. The way through is for the assembly to
declare itself — put
    # Classification: ITAR CONTROLLED
in the assembly file's header comment, which is a reviewable edit by
someone asserting they may hold the data. A flag would live in shell
history; a header lives in the repo.
```

Your pin is untouched — `--update` did not record a commit for a part it would not let you have — and nothing of that part is on your disk, not the file and not the git objects behind it. The fetch that had to happen to read the part's header went into a throwaway location, and it was removed along with the refusal.

Do what it says, and the same pull proceeds:

```
$ kenforma pull mount.kenforma --update        # header now ITAR CONTROLLED
  file:///…/brackets-repo@release-1 parts/nozzle_liner.kenforma
      → d15349aa2c [ITAR CONTROLLED] (updated)
1 part(s) pulled, 1 pin(s) updated in mount.kenforma
```

**The rule in full:**

| Part | Assembly declares | |
|---|---|---|
| `UNCONTROLLED` | anything | proceeds |
| `ITAR CONTROLLED` / `CLASSIFIED` | the same or more restrictive | proceeds |
| `ITAR CONTROLLED` / `CLASSIFIED` | `UNCONTROLLED`, or nothing | **refused** |

"What the assembly declares" means its own header — never the classification it ends up with. Those differ, and the difference is the point: the escalated value takes the most restrictive of the assembly and everything already in it, so gating on that would let the first controlled part through the boundary unlock every one after it. The declaration has to come from the author.

**It fires again when you build, not only when you pull.** The cache is the only copy a run ever reads, so the same rule runs at load time against the bytes on disk:

```
$ kenforma run mount.kenforma          # header edited back to UNCONTROLLED
Classification: UNCONTROLLED
Status:         ❌ FAILED
  ✗ Execution error: Refusing to bring parts/nozzle_liner.kenforma from
    file:///…/brackets-repo@release-1 into assembly 'mount': the part is
    ITAR CONTROLLED, and the assembly declares UNCONTROLLED.
```

Downgrading the header after the fact does not get you a controlled part in an uncontrolled assembly; it gets you an assembly that will not build.

**This is a cross-repository rule.** A local `insert('parts/liner.kenforma')` still escalates rather than refusing — the assembly takes the most restrictive classification of everything in it, and every downstream gate reads that. Andrew's decision: the boundary is about parts arriving from somewhere else, where the author of the assembly may not know what they are pulling. Inside one repository, everything is already in front of you.

**Escalation still happens; it happens after this passes.** An assembly declaring `ITAR CONTROLLED` that inserts an ITAR part is ITAR, and STEP export and the AI paths all read that.

## When something goes wrong

| Message | What it means | What to do |
|---|---|---|
| `has no commit pinned` | The pin names a ref and nothing else. | `kenforma pull <assembly> --update`. |
| `is not in the local cache` | Nothing has pulled this commit here yet. | `kenforma pull <assembly>`. |
| `commit … is not reachable from …@<ref>` | The pinned commit is not an ancestor of that ref any more — a force-push, or a commit that was never pushed. | Find out what happened upstream. `--update` would move the pin to the tip, which is a decision, not a repair. |
| `does not match its pin` | The same commit has different content than when it was pinned: rewritten history, or an edited cache. | Do not re-pull past it. Someone has to look. |
| `is classified X, but its pin records Y` | The part's classification changed. | Treat it as an export-control event, not a formatting nit. |
| `RemotePart requires an explicit ref` | A pin with no `ref`. | Say what you are following. |
| `Refusing to bring … into …` | A controlled part, an assembly that has not declared itself. | Declare the assembly's classification in its header, or do not put that part in this assembly. There is no flag. |
| `must be a literal so the pin can be read without running the file` | A pin argument is computed at runtime. | Write it out. `kenforma pull` parses your assembly rather than executing it — it has to work before the parts it references exist. |

## What is not built yet

- **No push.** You consume someone's part; you do not write to their repository.
- **Transitive pulls happen by default** (Andrew, 2026-09-09). A pulled part that itself pins remote parts is followed depth-first, at most 8 levels, and the pull names every repository it reached that your assembly does not — including, where it applies, that this machine now treats one of them as controlled. `--no-recursive` stops at one level, and narrows `--status` the same way; the pull still *reads* the pins it did not follow, names any it cannot resolve, and **exits non-zero** rather than reporting success on a tree that will fail one layer down. Nested pins are never moved by `--update` — they name the commit their own assembly was written against, and that is not yours to move. Each edge is checked against the classification of the file that declares it, so a permissive middle layer cannot launder a controlled part ([design](phase-c2-transitive-pulls-design.md) §2.2).
- ~~**No geometry hash.**~~ Shipped: `--record-geometry` writes it, `--rerecord` accepts a deliberate change, and `Assembly.insert` checks it on every load. It needs the part built, so it is a separate command rather than part of `pull`.
- **No UI.** The CLI and the assembly file. A "what this assembly depends on" panel is a natural follow-up now that `RunResult.remote_parts` exists.

## Where to look next

- `docs/phase-c1-collaboration-design.md` — the design, the six locked decisions, and the phase plan.
- `scripts/collaboration_demo.py` — this walkthrough, runnable.
- `tests/test_collab_pull.py` — the behaviour, pinned down; `tests/test_collaboration_demo.py` keeps this page honest.
