# Phase D4.1 — Drawing autocommit on render

**Status:** Design. Code follows.
**Scope:** ~1 commit. Adds opt-in git autocommit to `kenforma draw`.
**Sponsor:** Andrew. Avoid losing intermediate drawing-edit work; create a recoverable history of .kendraw revisions for review and audit.
**Effort estimate:** 1 commit, ~200 lines code + ~10 tests.

## What this document is

A small interim phase inserted between D3 (drawing pipeline complete) and the original D4 (auto-dimensioning). D4.1 is *not* part of the original drawings roadmap — it's a workflow convenience that surfaced as a real need once D3 was usable.

D4.1 does **not** preempt D6 (formal release management with revision letters and sign-off chains). D4.1 is strictly "never lose work" — same scope as `.kenforma`'s existing autosave but applied to `.kendraw`.

## Motivation

`.kenforma` files already get autocommitted every 500ms via the Qt UI (`kenforma/ui/mainwindow.py::_autosave` + `_git_commit`). That plumbing has been in production since the kenforma UI shipped and works well — every keystroke effectively becomes a git revision.

`.kendraw` files don't have a UI yet. They're edited as text files (vim, VS Code, etc.) and rendered via `kenforma draw <file>.kendraw`. There's no autosave path. If Andrew edits a drawing, renders, edits again, renders again, only the final state survives — intermediate dimensioning iterations are lost.

The smallest fix: hook into `kenforma draw`'s existing post-render flow. Every render is a natural commit boundary (the user has just produced a renderable, working drawing).

## Surface area

The CLI surface is `kenforma draw`. Three commands could plausibly trigger commits; D4.1 only changes one of them:

1. **`kenforma draw <file>.kendraw`** — the canonical render command. D4.1 adds `--commit` here. No commit unless flag is passed.
2. **`kenforma draw <file>.kendraw --list-faces`** — diagnostic, no render output. No commit, even with `--commit`. (Listing faces shouldn't create a git commit.)
3. **In-UI .kendraw editing** — out of scope; the .kenforma UI doesn't open .kendraw files yet.

## Resolved design decisions

### A. Opt-in via `--commit` flag (locked)

Reasoning:
- Default-on changes existing behaviour silently — any existing CI / scripted render calls would start producing git commits.
- Andrew may legitimately render a drawing without wanting a commit (sanity check, "what does this look like" exploration).
- Per the .kenforma UI convention (Ctrl+Shift+G for *named* commits), explicit user intent triggers explicit commit actions. Background autosave there is the GUI affordance; CLI users have less guardrail and benefit from explicit gestures.

The flag is `--commit` (boolean, default `False`). When passed, the runner attempts a git autocommit after a successful render.

### B. Source-only commits (locked)

Only the `.kendraw` source file is staged. The rendered `.svg` / `.pdf` is **not** committed.

Reasoning:
- Matches the `.kenforma` convention (source committed, STEP exports gitignored).
- Rendered output is reproducible from source: anyone can `git checkout <sha> && kenforma draw <file>.kendraw` to re-render.
- Git history stays light. A drawing with 50 dimensioning iterations is 50 small text-file diffs, not 50 multi-MB PDFs.
- PDFs in git are review-noise: binary diffs aren't readable, and the storage cost is real.

Future work could add a `--commit-output` flag to commit the rendered file too — for cases where a reviewer needs to see the drawing at a SHA without re-running OCC. **Not in D4.1.** Add it if a clear need surfaces.

### C. Commit message format (locked)

The autocommit message is structured so `git log` is grep-friendly:

```
autodraw: drawings/bracket.kendraw

backend: pdf
part: examples/bracket.kenforma @ sha256:e4d5f8c2a1b3...
```

Fields:
- **Subject line**: `autodraw: <kendraw-path-relative-to-repo>`
- **Body**: `backend: <svg|pdf>` + one `part:` line per referenced part with the file-hash pin currently in effect

If a drawing references multiple parts, each gets its own `part:` line. If hashes aren't pinned yet, the line reads `part: <path> @ unpinned`.

Format chosen because:
- `autodraw:` subject-line prefix is greppable (matches the `.kenforma` UI's `autosave` convention pattern).
- Part hash in the message means `git log --grep "@ sha256:e4d5f8c2"` finds every render of a given part revision.
- Multi-line body keeps subject line short (the GitHub convention: 50 chars target).

### D. Git-repo discovery + nothing-to-commit behaviour (locked)

Same algorithm as the .kenforma UI's `_git_repo()`:
- Walk up from the .kendraw's parent directory looking for a `.git/` directory
- Bail silently if none found (the file isn't in a git repo)

If the .kendraw file is unchanged since the last commit, `git commit` will report "nothing to commit." We swallow that — it's not an error condition. (Andrew can render the same .kendraw 10 times; only the first creates a commit, the rest are no-ops.)

### E. Failure handling (locked)

Git commands can fail for many reasons (locked index, network issues, repo corruption). D4.1's failure stance is **soft**: log a warning, continue. A failed autocommit shouldn't cause the `kenforma draw` exit code to be non-zero. The render itself succeeded; that's the primary contract.

Failure cases handled:
- Not in a git repo → silent no-op (warning in verbose mode only)
- `git add` fails → log warning, skip commit
- `git commit` returns "nothing to commit" → silent no-op (success)
- `git commit` fails for other reasons → log warning

The Drawing source is already on disk by the time we attempt the commit; nothing the user did is lost.

## What's deferred

Explicitly **not** in D4.1:

- **Daemon / file-watcher mode** (`kenforma watch`). Useful for active editing sessions but a daemon design has its own concerns (signal handling, multi-file watch, debounce tuning). Add later if the friction is real.
- **In-UI .kendraw editing.** The .kenforma Qt UI doesn't open .kendraw files; when it does, it gets the same autosave behaviour as .kenforma files do now (the existing plumbing).
- **`--commit-output` flag** for committing the rendered file too. Add when there's a clear use case.
- **Revision letters / sign-off** — that's D6.
- **Push to remote** — git push is a separate user action. `--commit` only commits locally.
- **Pre-commit hooks** — let git's existing pre-commit infrastructure handle this. We just `git add` + `git commit`.

## Module layout

The change lives in `kenforma/drawing/_runner.py` — same module that already handles `kenforma draw`. No new module created.

Two new functions inside `_runner.py`:

- `_git_autocommit(kendraw_path, drawing, backend_name)` — the actual commit logic. Returns a small result struct (committed: bool, message: str | None, warnings: list[str]) for testability.
- `_find_git_repo(path)` — the upward-walk find-`.git/` helper. (Existing `.kenforma` UI has the same function in `mainwindow.py`; we duplicate rather than import because `_runner.py` shouldn't depend on UI code. Possible future refactor: move the helper to `kenforma/util/git.py`.)

The CLI argparse gets a new flag:
- `--commit` (boolean, store_true, default False)

`draw_kendraw_file()` gets a new keyword arg:
- `commit: bool = False`

## Tests

`tests/test_drawing_autocommit.py`:

1. **`test_no_commit_by_default`** — running without `--commit` produces no git activity.
2. **`test_commit_flag_creates_commit`** — temp git repo, .kendraw, render with `--commit`, verify `git log -1` shows the autocommit.
3. **`test_commit_message_format`** — verifies subject line is `autodraw:` + path, body has `backend:` and `part:` lines.
4. **`test_unchanged_kendraw_is_noop`** — render twice in a row; second commit is the "nothing to commit" no-op (no second SHA created).
5. **`test_not_in_git_repo_is_silent`** — `.kendraw` outside any git repo, `--commit` flag passed, no crash, no commit, warning logged.
6. **`test_failed_git_does_not_fail_render`** — corrupt git state, `--commit` passed, render succeeds, warning logged but exit code is 0.
7. **`test_part_hash_in_message`** — .kendraw with pinned part, autocommit message includes the part's file_hash.
8. **`test_unpinned_part_says_unpinned`** — .kendraw with no file_hash pin, autocommit message reads `part: <path> @ unpinned`.
9. **`test_list_faces_mode_does_not_commit`** — `--list-faces` + `--commit` together: no commit because no render output.
10. **`test_cli_help_documents_commit_flag`** — argparse help text includes the `--commit` flag and what it does.

All tests use `tmp_path` + `subprocess.run(['git', 'init'])` to create disposable git repos. No reliance on the real kenforma repo for git state.

## Future hooks D4.1 doesn't take but leaves room for

- **Auto-tag on `--release`** — D6's release flow could call the same autocommit machinery, then `git tag drawing-bracket-A` for revision letters.
- **Daemon mode** (`kenforma watch`) — a separate command that runs the file watcher; calls the same `_git_autocommit` helper.
- **`--commit-output`** — easy add: stage the output path alongside the kendraw, change the message body to mention both.

## What `kenforma draw --commit` looks like

```bash
$ kenforma draw drawings/bracket.kendraw --commit
Wrote drawings/bracket.svg
Committed: autodraw: drawings/bracket.kendraw (sha: a1b2c3d)
```

If unchanged:

```bash
$ kenforma draw drawings/bracket.kendraw --commit
Wrote drawings/bracket.svg
(no changes to commit)
```

If not in a git repo:

```bash
$ kenforma draw drawings/bracket.kendraw --commit
Wrote drawings/bracket.svg
Warning: --commit requested but drawings/ is not inside a git repo; skipping
```

## Where this fits

After D4.1: drawings have lightweight per-render version history. The auto-dim work (real D4, original roadmap) builds on top — when auto-dim suggests dimensions and Andrew accepts a set, the resulting .kendraw can be autocommitted with a meaningful message ("autodim: 6 dimensions added"). D4.1 is the substrate auto-dim writes onto.

D6's formal release management can call the same autocommit machinery as a building block, then add tags, sign-off metadata, and the geometry-hash freeze on top.
