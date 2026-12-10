# Phase C1 — Pull-based part collaboration

**Status:** Decisions locked (Andrew, 2026-09-06). **C1.a – C1.e shipped**, `--purge-controlled` included. Round nine moved controlled mirrors under the controlled root, closing the gap where a fetch wrote controlled git objects into the ordinary cache.
**Scope:** Cross-repo part references for assemblies: pull a part from another git repo, pin the commit, verify the source, and refuse to cross an export-control boundary silently.
**Sponsor:** Andrew — this is the README's headline collaboration claim, unimplemented since the project started.
**Effort estimate:** five commits (C1.a – C1.e), ~900 lines of code and ~70 tests, no new runtime dependency.
**Author:** seat 6 (AI and collaboration), 2026-09-06.

## Decisions (locked)

Andrew decided all six open questions on 2026-09-06, following the planner
seat's recommendations recorded below. They are settled; the rest of this
document is written to match them, and code that contradicts one of them is
wrong rather than a variation.

| # | Decision | What it means in the code |
|---|---|---|
| 1 | **No flag override.** A controlled part may not be pulled into an uncontrolled assembly, and no flag changes that. | The only way through is the consuming assembly declaring its own classification — a diffable edit, not shell history. C1.d. |
| 2 | **Controlled parts have no default cache location.** Refuse to cache one until a location is configured. | `KENFORMA_CONTROLLED_CACHE_DIR` has no default; unset is `ControlledCacheUnconfiguredError`, not `$HOME`. Shipped in C1.b. |
| 3 | **`ref` is required.** No default. | `RemotePart(ref=...)` raises without it. Shipped in C1.a. |
| 4 | **`file://` is first-class**, with the same classification check as any other transport. | In `ALLOWED_SCHEMES`; the tests and the worked example use it, and so may users. Shipped in C1.a/b. |
| 5 | **Re-verify the classification on every load from the cache**, and record it in the pin. | The pin carries `classification=`; a pull that finds a different one at the same commit is a hard error. Shipped in C1.b for the pull path; the load path is C1.c. |
| 6 | **`kenforma pull` refuses in CI on a controlled part**, unless a human sets the override on that runner. | `CI` set plus controlled is `ControlledPullRefusedError` unless `KENFORMA_ALLOW_CONTROLLED_IN_CI` is set. Shipped in C1.b. |

The prerequisite this phase was blocked on — the runner never attaching a
classification to the Part, so `export_step`'s ITAR gate could not fire — landed
in the kernel seat's PR #25, together with a header scan that covers the whole
leading comment block. C1.d is unblocked.

## What this document is

The README says:

> **Pull-based collaboration.** The intent: assembly owners pull parts from team git repos like kernel maintainers pull from subsystem trees, with no central PLM database. Parts and drawings are already plain text in git; the cross-repo pull workflow is roadmap, not shipped.

This document turns that paragraph into a buildable design. It covers the data model, the pull operation, the runner changes, the export-control rules, and the git plumbing, and it ends with the questions only Andrew can answer.

It deliberately does **not** design a PLM system, a part-numbering scheme, or a release-approval workflow. The unit of exchange is a `.kenforma` file in someone else's git repo, pinned by commit — nothing more.

## Motivation

Today an assembly can only insert parts that sit in the same checkout:

```python
assembly = Assembly(name='stack', units=units, base_path=__file__)
plate = assembly.insert('mount_plate.kenforma', name='plate')
```

`Assembly.insert` resolves `source` against `base_path` and runs the file (`kenforma/assembly/__init__.py`). A part maintained by another engineer, in another repo, has exactly three options today, and all three are bad:

1. **Copy the file in.** The copy drifts the moment the owner changes theirs, and nothing records where it came from.
2. **Git submodule.** Works, but submodules pin a whole repo, not a part, and every consumer has to understand submodule mechanics to update one bracket.
3. **Monorepo.** Puts every customer's and every subsystem's parts in one repo, which is exactly what the ITAR boundary makes impossible.

Meanwhile the drawings side already solved the *pinning* half of this problem for a single repo. `Drawing.load_part` (`kenforma/drawing/document.py`) takes `git_ref`, `file_hash` and `geometry_hash`, computes the SHA-256 of the source it actually loaded, and on mismatch either rewrites the pin in the `.kendraw` (draft mode) or raises `PartHashMismatchError` (strict mode, `--no-update-pins`). That is the pattern this phase extends across a repo boundary: **the same three pins, plus a URL and a ref.**

## What already exists to build on

| Existing thing | Where | What C1 reuses |
|---|---|---|
| `PartRef(path, git_ref, file_hash, geometry_hash, part)` | `kenforma/drawing/document.py` | The pin record shape. C1 adds a remote origin to it rather than inventing a parallel type. |
| `Drawing.load_part` hash check, warn-and-rewrite, strict mode | same file | The verification and the draft/released split, applied to a pulled file. |
| `_autocommit_kendraw` — `subprocess.run(['git', ...], cwd=repo, capture_output=True)` with soft failure | `kenforma/drawing/_runner.py` | The git plumbing convention (see "Git plumbing" below). |
| `Assembly.insert(source, name)` and `PartInstance` | `kenforma/assembly/__init__.py` | The insertion point for a remote source. |
| `detect_classification` / `Classification` | `kenforma/runner.py` | The single source of truth for export control. |
| `ensure_cloud_llm_allowed`, `classification_of_file`, `CloudPolicyError` | `kenforma/ai/_policy.py` | The refusal shape: a policy error distinct from an I/O error, raised before the boundary is crossed. |

Nothing in C1 requires new geometry, solver or rendering work.

## Surface area

Two new things a user sees.

**1. A remote source in an assembly.** The existing call keeps working unchanged; a remote part is a different argument shape, not a different method:

```python
assembly = Assembly(name='engine_mount', units=units, base_path=__file__)

# Local, unchanged.
plate = assembly.insert('mount_plate.kenforma', name='plate')

# Remote: another repo, pinned.
bracket = assembly.insert(
    RemotePart(
        url       = 'https://github.com/example-org/brackets.git',
        path      = 'parts/l_bracket.kenforma',
        ref       = 'main',                       # branch, tag or SHA
        commit    = 'a3b2c918e4d5f8c2b1a09f81',   # resolved pin
        file_hash = 'sha256:e4d5f8c2...',
    ),
    name = 'bracket',
)
```

**2. A CLI to manage the pins**, mirroring how a maintainer actually works:

```
kenforma pull <assembly.kenforma>          # fetch every remote part at its pin
kenforma pull <assembly.kenforma> --update # move pins to the tip of each ref
kenforma pull --status <assembly.kenforma> # what is pinned, what moved, no fetch
```

`kenforma run` and the UI never fetch. They resolve from the local cache and fail with an instruction to run `kenforma pull` if a pinned commit is missing. Network access is an explicit user action, never a side effect of opening a file — the same stance `--ai` takes for the API.

## Data model

```python
@dataclass(frozen=True)
class RemotePart:
    """Where a part lives when it is not in this repo."""
    url:           str                    # https:// or ssh:// or file://
    path:          str                    # repo-relative path to the .kenforma
    ref:           str                    # branch or tag to follow — REQUIRED
    commit:        Optional[str] = None   # the pinned commit (40-hex)
    file_hash:     Optional[str] = None   # sha256 of the source at `commit`
    classification: Optional[str] = None  # recorded at pull time, see below
    geometry_hash: Optional[str] = None   # reserved, D6 canonical form
    name:          Optional[str] = None   # instance name, advisory until C1.c
```

Three deliberate choices:

- **`ref` and `commit` are both stored.** `ref` is intent ("follow the release branch"); `commit` is fact ("this is what we built against"). `kenforma pull --update` moves `commit` to the tip of `ref`; nothing else ever moves it. This is the same split as a lockfile and a version range, and it is what makes a rebuild reproducible.
- **`file_hash` is verified, not trusted.** After checkout, the pulled file's SHA-256 must equal `file_hash`, exactly as `Drawing.load_part` checks today. A commit pin plus a content hash catches both a moved branch and a rewritten history.
- ~~**`geometry_hash` is carried but not computed.**~~ *(Stale since 2026-09-08.)* It is computed now. The canonical form arrived as `kenforma/geometry/hashing.py` (kernel seat, round ten), the check on load arrived with round nine's `Assembly._verify_geometry_pin`, and the producer that makes both mean anything is `kenforma pull --record-geometry` (PR #271), with `--rerecord` for a deliberate shape change (PR #277). The prediction held: the field was stored in C1's format and filled later **without a format change**.

**Where the pins live.** In the assembly `.kenforma` file itself, as arguments — not in a side-car lockfile. This mirrors `.kendraw`, keeps one file to review in a PR, and means a diff shows exactly which part moved and to what. `kenforma pull --update` rewrites those arguments in place using the same mechanism as `_rewrite_hash_in_kendraw`.

## The pull operation

**Cache layout.** One bare mirror per remote URL, plus a worktree-free checkout per commit:

```
~/.kenforma/cache/
  repos/<sha1-of-url>/          # bare mirror, fetched with --filter=blob:none
  parts/<commit>/<path>         # extracted file, content-addressed by commit
  index.json                    # url → mirror dir, last fetch time
```

Under the user's home, not in the consuming repo: a cache is not project state, and it must never end up in someone's `git add -A`. The path is overridable with `KENFORMA_CACHE_DIR` for CI.

**Controlled parts do not go there.** Per decision 2 they are written only under `KENFORMA_CONTROLLED_CACHE_DIR`, in the same `parts/<commit>/<path>` shape with its own `index.json`, with `0700` on the directories and `0600` on the file. That is hygiene — it keeps a controlled part out of a careless `ls` — and it is not a security boundary; the boundary is the location the operator chose. When the variable is unset there is no fallback and the pull is refused.

**Algorithm** for one `RemotePart`:

1. **Resolve the mirror.** Create or reuse `repos/<hash>`; `git init --bare` plus `git remote add origin <url>` on first use.
2. **Fetch.** `git fetch --filter=blob:none origin <ref>` (partial clone keeps a 2 GB history from costing 2 GB). Skip entirely when `commit` is already present in the mirror and `--update` was not passed — the common case is offline and instant.
3. **Resolve the pin.** With `--update`, `git rev-parse FETCH_HEAD` becomes the new `commit`. Without it, the recorded `commit` is used and a missing object is an error naming `kenforma pull`.
4. **Extract one file, into memory.** `git cat-file blob <commit>:<path>`, read as bytes. No worktree, no checkout of the whole repo: an assembly that needs one bracket from a 400-part repo pays for one bracket. **Not to disk yet** — decision 2 means the classification decides where the file may be written, and reading it out to a default location first would defeat that. (This corrects the first draft of this document, which extracted and then classified.)
5. **Verify.** SHA-256 the bytes. A mismatch against a recorded `file_hash` at the *same* commit is a hard error, always — unlike the local draft-mode rewrite, it means the upstream history changed under a pin, which is never a formatting nit. A new commit may legitimately carry new content.
6. **Classify.** Read the `# Classification:` header of the extracted source. A classification that differs from the one recorded in the pin, at the same commit, is a hard error (decision 5).
7. **Place.** Ask the cache where this classification may be written: the normal cache for UNCONTROLLED, `KENFORMA_CONTROLLED_CACHE_DIR` for anything else, a refusal when that is unset (decision 2), and a refusal when `CI` is set without the override (decision 6). Only then does anything reach disk.
8. **Record.** Write back `commit`, `file_hash` and `classification` if `--update` was passed, editing the pin's keyword values in place so comments and alignment survive.

**Offline is the normal case.** After one pull, every subsequent `kenforma run` reads `parts/<commit>/<path>` and never touches the network. A cold cache plus no network is a clear error, not a hang.

## What changes on the assembly side of the runner

- `Assembly.insert` accepts a `RemotePart` as well as a `str`. For a `RemotePart` it resolves through the cache, then continues down the existing path — `_resolve_part` runs the file and builds a `PartInstance` exactly as it does now. The instance records its origin, and `assembly.summary()` prints it: `bracket ← parts/l_bracket.kenforma from example-org/brackets.git@db88fa419f`. Shipped.
- `KenformaRunner.run` gains no fetch logic. A missing cache entry raises `RemotePartUnavailableError` whose message is the `kenforma pull` command to run.
- `RunResult` gains `remote_parts: list[RemotePart]` so the UI and CI can show what an assembly depends on without re-parsing the file.
- `Assembly.classification` must start reading the pulled sources' headers (see the prerequisite below) rather than guessing from filenames.

## ITAR across repo boundaries

This is the part that has to be right before any of it ships.

**The rule.** A part's classification travels with the part, and an assembly is at least as controlled as its most controlled part. Concretely, at pull time:

| Part classification | Assembly classification | Behaviour |
|---|---|---|
| UNCONTROLLED | any | Pull proceeds. |
| ITAR / CLASSIFIED | ITAR / CLASSIFIED (same or higher) | Pull proceeds; the pin records the classification. |
| ITAR / CLASSIFIED | UNCONTROLLED | **Refused.** `ClassificationBoundaryError`, naming the part, its classification, and the assembly's. |

The refusal is not overridable by a flag. It is overridable only by the consuming assembly declaring itself controlled — that is, by the user editing their own `# Classification:` header, which is a deliberate, reviewable, diffable act by someone who is asserting they may hold the data. `--allow-itar`-style flags are exactly the wrong shape here: a flag lives in shell history, a header lives in the repo.

**A pulled controlled part is also a cache problem.** Controlled sources must not sit in `~/.kenforma/cache` for an uncontrolled project to stumble over. Andrew's decision 2 settles where they go instead: an operator-chosen location in `KENFORMA_CONTROLLED_CACHE_DIR`, and no pull at all until one is set. C1.b ships that, with `0700` on the directories, `0600` on the file, and the classification recorded in that root's own `index.json`. The permissions are hygiene, not a security boundary — the boundary is the location the operator chose — and the code says so where it does it. `kenforma pull --purge-controlled` ships with C1.d and empties that root again.

**What C1.b did not settle, and still has not:** the git mirror. It lives under `$KENFORMA_CACHE_DIR`, the *uncontrolled* root, and it holds the controlled blob — a blobless clone is a promisor clone, so `read_blob`'s `git cat-file` fetches the missing blob and keeps it. See the C1.d entry below for the measurement. So this paragraph's own first sentence is not true today.

**The two prerequisites this phase depended on have landed.** When this document was written, `Assembly.classification` decided ITAR by looking for "itar" in a source *filename* and never read the `# Classification:` header, and `export_step`'s ITAR gate read a `part._classification` that nothing outside a test ever set — so the shipped `examples/nozzle.kenforma` exported to STEP with `allow_itar=False` and no error. The kernel seat's PR #25 fixed both: the runner attaches `Classification` to every Part it builds, `Assembly.classification_level` combines the assembly's own header with its parts', and the header scan now covers the whole leading comment block (which turned up `examples/turbopump_impeller.kenforma`, declared ITAR on line 22 and read as uncontrolled by every gate in the system). C1.d's boundary rule can be built on those.

**One thing to keep straight when building C1.d.** `kenforma.runner.read_classification_header` fails *open* — an unreadable file reads as UNCONTROLLED — because an assembly must still be able to report on a part that failed to build. `kenforma.ai.classification_of_file` fails *closed* and raises. Reporting may guess; a gate may not. C1.d should gate on the fail-closed reader or on a Part the runner built, never on the reporting one.

## Git plumbing

**Decision: `subprocess` against the system `git`, not a library.**

- It is what the repo already does. `_autocommit_kendraw` shells out with `subprocess.run(['git', ...], cwd=repo, capture_output=True, text=True)` and treats a non-zero return as a soft failure. One convention beats two.
- No new dependency. `GitPython` is a wrapper over the same binary with a heavier failure surface; `dulwich` is a pure-Python reimplementation that would take on protocol bugs that `git` itself does not have.
- Partial clone (`--filter=blob:none`) and `cat-file` are one-line invocations of the real client and mature there.
- The user's existing credentials, SSH agent, `~/.gitconfig`, proxies, and corporate CA bundle all work with no code from us. This matters more than anything else on the list: a library that reimplements auth will get the user's setup wrong.

Rules the implementation must follow, all of them enforceable in review:

- **Never build a shell string.** Always the list form, never `shell=True`.
- **Never embed a credential in a URL.** No token in a remote URL, no token in an error message, no token in `index.json`. Auth is the user's git config's job. (`kenforma/ui/ai_panel.py`'s `init_git_repo` tool does embed a token on request; that is a different, user-initiated path and is not a precedent for this one.)
- **Timeout every network call** (`subprocess.run(..., timeout=...)`, default 60 s, `--timeout` to override). A hung fetch must not hang the UI.
- **`git` version floor.** `--filter=blob:none` needs git ≥ 2.19; check once and fall back to a full fetch with a warning below that.
- **Every subprocess result is checked.** Unlike autocommit, a failed *pull* is fatal: the user asked for a part and did not get it.

## Phased plan

Each phase is one commit, green on its own, with its tests. No phase requires OpenCASCADE, CUDA or a display, so all of it runs on the cloud tier. C1.a and C1.b have shipped; the rest is written to the locked decisions.

**C1.a — `RemotePart`, the pins in the file, and the cache paths. ✅ Shipped 2026-09-06.**
`kenforma/collab/_remote.py` (the frozen dataclass, the scheme allowlist `https` / `ssh` / `file`, a required `ref`, full-length commits, `sha256:` hashes), `_pins.py` (an AST read of every `RemotePart(...)` call, and an in-place rewrite that replaces keyword *values* so comments and alignment survive), `_cache.py` (roots, mirror naming, the controlled-cache policy, the index). Parsing rather than importing is what lets `kenforma pull` read an assembly whose parts are not pulled yet — so every pin argument must be a literal, which also keeps pins readable in a diff.

**C1.b — the git layer and `kenforma pull`. ✅ Shipped 2026-09-06.**
`_git.py` (mirror creation, blobless fetch, `rev-parse`, `cat-file` into memory, a version floor for partial clone, a timeout on every call, list-form argv only) and `_pull.py` (`pull_part`, `pull_assembly`, `status_assembly`, and the `kenforma pull` subcommand with `--update`, `--status` and `--timeout`). Registering the subcommand is four lines in `kenforma/runner.py`, in the same shape as the drawing seat's subcommands.

Two things moved from the original plan. The CLI landed here rather than in C1.c, because `kenforma pull` needs nothing from the runner's resolution path and a shipped git layer with no way to invoke it is not worth testing. And extraction now happens into memory before classification, so no controlled byte reaches disk before the policy has run.

82 tests, all pure-Python: pin validation and rejection, the parser (positional arguments, non-literals, unknown fields, a missing ref, a file that would raise if executed), the rewriter (records a pull, preserves comments, replaces in place, touches only the named pin, refuses to edit url/path/ref), the cache and every branch of the controlled policy, the git layer against throwaway `file://` repos (branch, tag, missing ref, missing path, idempotent mirror, missing git, timeout, no shell), and the pull itself (unpinned resolve, pinned pull ignoring a moved tip, `--update` moving the pin, a second pull touching no network, an unreachable commit, a hash mismatch, a classification change under a pin, a controlled part refused and leaving nothing behind).

**C1.c — resolution at run time.** `Assembly.insert(RemotePart)` and `RunResult.remote_parts`. The cache read itself shipped with C1.b as `kenforma.collab.resolve_cached_part(part)`: it reads the cache, never fetches (an uncached pin is an error naming the pull command), and re-verifies the cached file's hash and classification on every load, which is the load-time half of decision 5 — the pull-time check catches what upstream did, this one catches a hand-edited cache, and the cache is the only copy the runner ever reads. What is left is the two call sites in `kenforma/runner.py` and `kenforma/assembly/__init__.py`, which belong to the kernel seat.

**C1.d — the classification boundary. ✅ Shipped.**
The boundary table above and `ClassificationBoundaryError`, with the rule in one function — `kenforma/collab/_boundary.py`'s `check_classification_boundary` — called from both places a part can enter an assembly, so the two cannot drift.

**Two call sites, and which one is load-bearing.** `pull_part(into=...)` runs the rule after the blob is classified in memory and before anything is written, which is what makes a refused pull leave no extracted file behind; `pull_assembly` supplies the assembly file's declared header, so every `kenforma pull` is checked. `Assembly.insert` runs the same rule at *load* time, against the bytes in the cache and before the part's source is executed. That second one is the gate that matters: it fires however the cache was filled, and a controlled part's source is itself controlled, so refusing before it runs is the point rather than a detail of ordering.

**`pull_part(into=None)` deliberately does not check.** Fetching a part into the operator's own vault composes it with nothing, and *where* a controlled part may live is a separate question `resolve_write_root` already answers (decision 2, and the CI refusal of decision 6). The boundary is about what may *hold* a part, which is a property of an assembly. Every path where composition actually happens names one.

**The assembly's own header, never its escalated level.** The check reads the `# Classification:` the author wrote, not `Assembly.classification_level` — gating on the escalated value would let the first controlled part through unlock every one after it. Escalation is unchanged and is what happens to whatever passes: an ITAR assembly inserting an ITAR part is ITAR, and the STEP export gate still reads that.

**Scope: cross-repo.** A local `Assembly.insert('part.kenforma')` still escalates, because a file in this repo is one the author already holds — no boundary is crossed. Extending the refusal to local inserts would be a larger behaviour change than this document specifies; it is a question for Andrew, not a default.

73 tests across `tests/test_collab_boundary.py` and `tests/test_collab_insert.py`: every row of the table against the rule itself; an ITAR part into an UNCONTROLLED assembly refused with no extracted file behind; the same pull into an ITAR assembly succeeding into the vault; a part whose header changes from UNCONTROLLED to ITAR upstream refused on the next `--update`, and accepted once the assembly declares itself; CLASSIFIED refused by an ITAR assembly; the refusal naming both classifications, the part, and the header edit that is the way through; no instance, no pin and no escalation left behind by a refused insert; the part's source proved not to have executed; and the CI override proved not to open the boundary.

**`kenforma pull --purge-controlled` ✅ Shipped**, in `kenforma/collab/_purge.py`. It takes no assembly — it is about the cache, not about any one file — empties `$KENFORMA_CONTROLLED_CACHE_DIR`, and asks before doing it (`--yes` to skip; refusing outright when stdin is not a terminal, so a script cannot delete controlled data by reaching a prompt nobody answers). A partial delete exits non-zero and names what survived.

**It also removes the git mirror of every repo that served a controlled part, and that turned up a live defect in C1.b.** `ensure_mirror` makes a blobless partial clone, which reads like the mirrors hold only metadata. They do not: a blobless clone is a *promisor* clone, so `git cat-file` lazily fetches a missing blob **and keeps it**, and `read_blob` does exactly that for every part pulled. The controlled source therefore lands in the mirror's object store under `$KENFORMA_CACHE_DIR` — the ordinary cache — which is what decision 2 exists to prevent.

Measured, not inferred: delete the upstream repository entirely and the mirror still answers `git cat-file` with the controlled file (`tests/test_collab_purge.py::TestTheMirrorsHoldControlledContent`). A byte-level grep of the cache finds nothing, because pack objects are zlib-compressed — which is why grepping is the wrong instrument, and an earlier draft of the purge reached the opposite, wrong conclusion from one.

**Purging is not a fix for this.** An ordinary `kenforma pull` of a controlled part leaves controlled bytes in the uncontrolled cache the moment it runs, whether or not anyone ever purges. The fix is in C1.b's git layer — mirror controlled repos under the controlled root, or fetch blobs through a location the policy chose — and is Andrew's call, not the purge command's.

**Fixed in round nine, not purged around.** `pull_part` reads the part into memory before classifying it, which is what keeps a controlled `.kenforma` file off the default cache path — but the `git fetch` that precedes the read wrote the commit into the bare mirror under `KENFORMA_CACHE_DIR`, and the `git cat-file` that followed lazily fetched that one blob into the same object store. Measured 2026-09-07 on a pull refused at the boundary: the part's blob was present in `~/.kenforma/cache/repos/<hash>` and readable with `git cat-file` afterwards, and readable still with the upstream repository deleted. A successful controlled pull left its objects there for exactly the same reason. Andrew's decision was to fix it in C1.b's git layer rather than sweep up after it.

**The rule now: a mirror's root is decided by the classification of the repository, not of one part.** A remote that has ever served a controlled part is a controlled remote and its whole mirror lives under `KENFORMA_CONTROLLED_CACHE_DIR`. A repository that mixes controlled and uncontrolled parts is controlled as a whole — the objects are one store and cannot be separated after the fact.

**Which leaves the ordering problem: the classification is inside a file that has to be fetched to be read.** So first contact with a commit happens in a throwaway mirror from `_cache.probe_dir()` — under the controlled root when one is configured, since that is the only cleared location on the machine, and a system temp directory otherwise, which is a case that ends in the "no controlled cache configured" refusal anyway. The blob is classified from the probe, the repository's level is recorded, `resolve_write_root` and the C1.d boundary both run, and only then are the probe's objects installed into the mirror the answer chose (`_git.transplant`, a local fetch of the one commit). The probe is removed on every path, success or refusal.

Three things keep the cost down. A remote already known controlled skips the probe entirely — its mirror is under the controlled root, which is where the probe would have put the objects. A pull whose commit and blob are already in the mirror reads them with `GIT_NO_LAZY_FETCH=1` and touches neither the network nor the disk, which is what keeps a repeat `kenforma pull` offline and instant. And the probe adds no network round trip: the remote is fetched exactly once either way. Measured on `file://` with a 50-part repository, a first pull went from 41 ms to 96 ms — the difference is a local `git init` and a local object copy — and a repeat pull from 4.9 ms to 5.5–8.1 ms.

The registry of what a remote serves lives in the **ordinary** index (`repos`, a URL and a level). It has to be readable when no controlled root is configured, which is exactly when the refusal must fire, and it holds no part of any controlled file. `--purge-controlled` reads it too, which is what lets it find a controlled mirror left in the ordinary cache by a kenforma older than this change.

**One residue, recorded rather than hidden.** With no controlled root configured, the probe is a system temporary directory. A controlled part fetched there is removed before the refusal is raised, so it is transient and never under `$KENFORMA_CACHE_DIR` — but the machine did hold it for the length of one fetch. The answer is the one the refusal already gives: a machine that pulls controlled parts configures the controlled root.

**C1.e — docs and the worked example. ✅ Shipped 2026-09-06.** `docs/collaboration-walkthrough.md` is the user-facing guide: the workflow step by step with real output, the everyday commands, the export-control rules, and a table of every error message with what to do about it. `scripts/collaboration_demo.py` is that walkthrough runnable — it builds the two throwaway repositories in a temp directory, walks the pull, and cleans up, so the reader can watch it work before writing a pin of their own. `tests/test_collaboration_demo.py` (6) runs the script on every suite, because a walkthrough that quietly stops working is worse than none: the reader cannot tell whether they made the mistake or the tool did.

One change from the plan: the worked example is a script rather than files under `examples/collaboration/`, because a committed example would need a `file://` URL that is only valid on the machine that wrote it, and an example nobody can run is not one.

**Completed 2026-09-07, once C1.d had merged.** The walkthrough's export-control section now states the boundary rule and quotes the real refusal — both the pull-time one and the load-time one — rather than the escalation behaviour that held before it. `assembly.summary()` prints a remote instance's pin instead of its cached file name, and `INSTALL.md` has a "Parts from another repository" section plus the boundary rule in its ITAR note. `tests/test_collaboration_demo.py` grew a `TestExportControlBoundary` class so the page's export-control claims are executed on every suite, not just written down.

## What this does NOT ship

- **No push.** Pulling is asymmetric on purpose: you consume someone's part, you do not write to their repo.
- **No transitive pulls.** A pulled part that itself pulls parts is out of scope for C1. ~~C1 errors clearly if it sees one.~~ *(Corrected 2026-09-08: it does not, and never did — `parse_pins` is never pointed at a pulled file, so the pull reports success and the failure surfaces at run time naming a part the user has never seen. Measured, with the reproduction, in `docs/phase-c2-transitive-pulls-design.md` §1, which is where the phase that fixes it is designed. The cycle detection this line anticipated is needed; the lock format is not — C2 §2.3.)*
- **No geometry-hash verification.** Field carried, D6 computes it.
- **No release/approval workflow.** That is D6's revision letters and sign-off chains, one layer up.
- **No credential management, no host allowlist, no signature verification.** Git's own auth, and whatever the user's `gitconfig` already enforces.
- **No UI.** CLI plus the assembly file. A "parts this assembly depends on" panel is a natural follow-up for seat 5 once `RunResult.remote_parts` exists.

## Open questions for Andrew — all six decided

Andrew decided every question below on 2026-09-06; the answers are in
"Decisions (locked)" at the top of this document, and the planner seat's
reasoning is kept in the section that follows. The questions are kept here in
their original form because the reasoning behind a decision is worth more later
than the decision alone.

1. **Does a controlled part in an uncontrolled assembly ever have a legitimate flag override?** → **No override.** The consuming assembly must declare its own classification. `export_step(allow_itar=True)` is the outlier and is a separate question.
2. **Where does the cache live on users' machines?** → **No default for controlled parts.** `KENFORMA_CONTROLLED_CACHE_DIR` must be set, and an unset value refuses the pull rather than guessing.
3. **Should `ref` default to `main`, or be required?** → **Required.**
4. **Is `file://` an acceptable first-class transport, or test-only?** → **First-class**, with the same classification check as any other scheme.
5. **How should a pulled part's classification be re-verified over time?** → **On every load from the cache**, with the classification recorded in the pin and any divergence a hard error.
6. **Should `kenforma pull` be able to run in CI on a controlled repo at all?** → **Refuse when `CI` is set**, overridable only by a variable a human sets on that runner.

## Planner review — recommendations on the six questions

Added by the planner seat, 2026-09-06. These are **recommendations, not
decisions**; every one is Andrew's to make, and they are the next batch for him
per `docs/team-plan.md` §4.3. Each is reasoned from the export-control decisions
already on record in `docs/decisions.md` — 2026-05-14 (cloud-LLM graduated
opt-in), 2026-09-06 (the ITAR gate enforced at the API level), and 2026-09-06
(classification attached by the runner, in flight).

**1. Should a controlled part in an uncontrolled assembly have a flag override?**
**Recommend: no override — keep the stricter rule, and revisit `export_step`'s
instead.** The doc's reasoning is right and matches the pattern already set:
`--ai` has no override at all, and the 2026-05-14 decision made the classification
header the thing that gates, precisely because a header is diffable and reviewable
where a flag is shell history. The asymmetry the question worries about is real
but points the other way — `export_step(allow_itar=True)` is the outlier, and
it predates the policy. Worth a separate question to Andrew rather than
loosening C1 to match the weaker precedent.

**2. Where does the cache live?**
**Recommend: ask Andrew, and until he answers, refuse to cache controlled parts
at all rather than guessing a path.** This is the one question where a wrong
default writes controlled data somewhere it should not be, and the design
already concedes that `cache/parts-controlled/` with `0700` is hygiene and not a
security boundary. `KENFORMA_CACHE_DIR` should be honoured, and the controlled
path should be a separate setting that has **no default** — an unset value is an
error, not `$HOME`. That converts a silent misplacement into a loud one.

**3. Should `ref` default to `main`, or be required?**
**Recommend: required.** The doc's own framing settles it — "the stricter option
is easy now and impossible later." A pin without a ref is a dependency whose
intent is unstated, and this is a tool whose pitch is that parts are versioned
like source. The friendliness cost is one keyword argument in a file the author
is already writing carefully.

**4. Is `file://` first-class or test-only?**
**Recommend: first-class, with the same classification check as any other
transport.** The risk the question names — pointing outside a controlled
boundary by accident — is a property of the *part's* classification, not the
scheme, and C1.d's boundary rule catches it identically over `file://` and
`https`. Making it test-only would mean the tests exercise a path the users
don't, which is the arrangement that hides bugs. Two repos on one machine is
also a real workflow.

**5. How is a pulled part's classification re-verified over time?**
**Recommend: check on every load from cache, and record the pinned
classification in the pin.** The doc calls the cheap option "catches nothing
new", which is true of the *upstream* file but not of the cached one: reading the
cached copy's header on load costs microseconds and catches local tampering, a
hand-edited cache, and a pin whose recorded classification no longer matches
what is on disk. Combine it with the pin recording the classification at pull
time — which C1.d already does — and any divergence is a hard error rather than
a warning nobody reads. A staleness warning is a reasonable third layer, but it
is process, and the other two are mechanism.

**6. Should `kenforma pull` run in CI on a controlled repo?**
**Recommend: refuse by default when `CI` is set, overridable only by an explicit
environment variable that a human sets on that runner.** This is genuinely
Andrew's call and I would not ship either way without him. The asymmetry that
argues for refusing: a developer pulling a controlled part onto their own
machine has already been cleared to hold it, and a CI runner has not — the
self-hosted laptop is Andrew's, but a hosted runner is someone else's computer.
Defaulting to refuse costs a deliberate opt-in on the one runner that should
have it; defaulting to allow costs a controlled extraction onto GitHub's
infrastructure, which is not recoverable.

**One thing the planner seat would add to the list.** The doc's two prerequisites
are both real and one of them is now the top open bug in `docs/STATUS.md` (§4
item 1) — the STEP ITAR gate reads a field nobody populates. Andrew has already
decided the fix. **C1.d should not merge before it lands**, and this document
should say so as a hard gate rather than a note, because C1's entire boundary
rule is built on a classification the codebase does not currently attach.

---

## Where this fits

C1 is independent of the drawings phases and of the AI provider work; it shares only the classification helper. It unblocks the README's collaboration claim and gives D6's release management something real to pin against — a released drawing that references a part in another repo needs exactly the `commit` + `file_hash` pair this phase introduces.

The obvious follow-on, once pulls exist, is the mirror image of this document: what a part *owner* publishes, and how a consumer learns that a new revision exists without polling. That is a separate design.
