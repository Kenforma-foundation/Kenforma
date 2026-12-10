# The probe residual — a decision for Andrew

**Status:** measured; option D built, the question still open. Written
2026-09-09 by seat 6 against `main` at `0cb5504`; `KENFORMA_PROBE_DIR`
shipped the same day.

**Scope:** one decision, not a phase. `docs/STATUS.md` has carried it since
round nine as *"per-classification git mirrors close the export-control gap
in the mirror path. One residual: the probe still runs in a temp dir."* This
note says exactly what that sentence means, because a residual nobody has
measured is a residual nobody can decide about.

**What shipping option D did and did not settle.** It did not change what
transits, what is refused, or where anything lands on a machine that names
nothing — §2's measurement stands unchanged. It gave the transit a *place an
operator chooses*, which every answer in §3 needs: D is the answer if the
transit is acceptable, and the mechanism for naming a cleared location if it
is not. **§4 is still the question**, and shipping a knob is not an answer to
it.

---

## 1. What the probe is for

Reading a file out of git means fetching it, and a fetch writes objects —
into a mirror whose location has to be chosen *before* anyone knows what the
file is. Round nine's fix was to make first contact with an unknown remote
happen in a throwaway directory outside the ordinary cache, and then install
those objects into whichever root the classification chooses, or remove them
with the probe if the pull is refused (`kenforma/collab/_pull.py`,
`_obtain` / `_install_probe`).

**Where the probe goes depends on what is configured.** With
`KENFORMA_CONTROLLED_CACHE_DIR` set, it goes under that root — the one
location on the machine cleared to hold controlled data, which is where the
objects would have ended up anyway. With nothing configured, it goes to a
system temporary directory.

That second case is the residual, and it has a sharp shape: **the machines
it happens on are exactly the machines not cleared for controlled data.** A
configured machine never takes this path.

## 2. What actually transits, measured

Reproduced with a throwaway `file://` repository serving one
`ITAR CONTROLLED` part, `KENFORMA_CONTROLLED_CACHE_DIR` unset, `TMPDIR`
pointed at an observable directory, and `shutil.rmtree` instrumented to look
inside the probe at the moment it is removed:

| | |
|---|---|
| Probe location | `$TMPDIR/kenforma-probe-XXXXXXXX`, from `tempfile.mkdtemp` (mode `0700`) |
| Contents at removal | a real git mirror — 24 files, ~29 KB for a three-part repository |
| Controlled source recoverable? | **Yes.** The blob was read back out of the mirror with `git cat-file`, header and body intact |
| Outcome of the pull | refused, `ControlledCacheUnconfiguredError` |
| Left behind afterwards | **nothing** — the `finally` removes the probe on every path, refusal included |

So the honest statement is: *an ITAR-classified source is written to a
mode-0700 directory under `$TMPDIR`, is readable there for the duration of
one pull, and is then unlinked.* Not "metadata". Not "left lying around"
either.

Two things that make it worse than the numbers suggest, and one that makes it
better:

- **`file://` and any transport without filtering support bring every blob**,
  not just the one being read — the same fact `kenforma/collab/_cache.py`
  records about mirrors generally. A probe of a 400-part controlled
  repository holds all 400.
- **Unlinking is not erasing.** On a disk-backed `/tmp`, the blocks survive
  the `rmtree` until they are reused.
- **The window is one pull**, and the directory is not readable by other
  users.

## 3. The options

**A. Document it and change nothing.** Defensible: the window is short, the
mode is `0700`, and every path removes the probe. It is also the option that
leaves an ITAR file written to a location nobody chose, on a machine nobody
cleared.

**B. Refuse before fetching.** Cannot be done in general — refusing needs the
classification, which needs the fetch. The case where it *can* be done is
already done: a remote already known to serve controlled parts skips the
probe entirely (`_cache.repo_classification`), so this option adds nothing.

**C. Probe inside the ordinary cache root instead.** Rejected, and by
Andrew's own decision 2: controlled sources must not sit in the ordinary
cache. It is the same objection at a worse address, since that directory
persists by design and `$TMPDIR` at least conventionally does not.

**D. Let the operator name the probe location — `KENFORMA_PROBE_DIR`,
defaulting to `$TMPDIR`.** Does not remove the transit; makes it *reviewable*
and *placeable*. An operator who has an encrypted or memory-backed scratch
directory can say so, in the same shape as
`KENFORMA_CONTROLLED_CACHE_DIR` — one environment variable, no flag, no
argument any caller has to remember. **Recommended, and shipped.**

Three details settled in the building, each with a reason:

- **A configured controlled root still wins.** It is the location already
  cleared to hold controlled data, and where the objects are installed
  anyway; a hint must never move them somewhere less cleared.
- **Set-but-unusable raises**, rather than falling back to `$TMPDIR`. A
  setting that silently reverts is worse than no setting, because the
  operator believes they placed the transit and did not. This seat shipped
  that exact defect once (`[ai] ollama_url` resolved and was passed to
  nobody), which is why it is asserted here rather than assumed.
- **An environment variable, not a `kenforma.toml` key**, like both cache
  roots: where a machine may hold data is a property of the machine, not of
  a project that gets cloned onto it.

**E. Require a probe location before any first contact.** The strictest
reading: no unknown remote is touched until the operator names a scratch
location. It also breaks the ordinary case — pulling an uncontrolled part on
a machine with nothing configured — which is most pulls. Rejected: it charges
every user to protect a case that only arises on machines that will refuse
the pull anyway.

**F. Default the probe to a memory-backed directory where one exists**
(`/dev/shm` on Linux). Removes the disk-block concern entirely and costs the
user nothing. The caveat is why it is not the recommendation on its own: it
is platform-specific, silently different between machines, and "usually
RAM" is a guarantee that reads stronger than it is. Good *with* D — as the
default D falls back to — if Andrew wants the stronger property.

## 4. The question

**Is a one-pull transit through a mode-0700 directory under `$TMPDIR`
acceptable for an ITAR-classified source, on a machine that has not been
cleared to hold one?**

That is a compliance judgement rather than an engineering one, which is why
it is here rather than in a PR. The engineering is small either way: D is an
environment variable and a docstring, D+F adds a platform check.

If the answer is "no, and it must not happen at all", the honest consequence
is that first contact with an *unknown* remote requires a cleared scratch
location — option E — and that pulling uncontrolled parts on an unconfigured
machine stops working. That trade should be made deliberately rather than
discovered.

## 5. What this note does not change

Nothing is refused that was not refused before, and nothing is written that
was not written before. `docs/STATUS.md`'s one-line mention is accurate as
far as it goes; this is what it goes to.

`probe_dir` also had no tests at all before this — the function that decides
where an as-yet-unclassified part's bytes sit had not one assertion on any of
its branches. `tests/test_collab_probe.py` is the first, and it pins the
default as carefully as the new setting, because the machines this matters on
are the ones that configure nothing.
