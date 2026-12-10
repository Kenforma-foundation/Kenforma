"""Tracked files stay within 1 MB, with a shrinking ratchet.

``MAX_TRACKED_FILE_BYTES`` is 1_000_000. A tracked file over that limit
fails unless it is in ``REAL_ASSET_ALLOW`` (a genuine binary asset, each
with a one-line reason) or in ``KNOWN_OVERSIZE`` at a recorded size it
has not grown past. ``KNOWN_OVERSIZE`` may only shrink: each SG3a/SG3b
PR removes its own entries. A listed file that is now at or under the
limit is a stale entry and fails until it is removed. A listed file
that shrank but is still over the limit passes; the note asks for the
recorded size to be lowered.

Enumeration is ``git ls-files -z``, the same tracked set as
``tests/test_repo_path_length.py``. Sizes are HEAD blob sizes from
``git ls-tree -r -l``. Pytest skips when the git executable is missing.
``python3 tests/test_repo_file_size.py`` is the same check without
pytest, for ci.yml's secret-scan job (system python3, self-hosted
runner). ``hardware.yml`` collects this module
via ``pytest tests`` (quick and full). ``.github/workflows/ci.yml`` runs
the script on every pull request, including docs-only ones, because
that laptop job does not collect ``docs/``.
"""

from __future__ import annotations

import shutil
import subprocess
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
MAX_TRACKED_FILE_BYTES = 1_000_000

# Genuine binary assets exempt from the limit. Empty until one exists.
# Each value is a one-line reason the file is a real asset rather than
# generated source. The check reads membership only.
REAL_ASSET_ALLOW: dict[str, str] = {}

# This dict may only shrink. Each SG3a/SG3b PR removes its own entries.
# Do not add a path, and do not raise a recorded size. Sorted by path.
# Sizes are HEAD blob bytes (`git ls-tree -r -l`) at origin/main
# ef6e01596380af65b7fe885522a10bda1e4b266b.
KNOWN_OVERSIZE: dict[str, int] = {
    'scripts/run_render_benchmark.py': 5627149,  #2791/G23
}


def git_ls_files(root: Path) -> list[str]:
    """Repo-relative tracked paths. Raises if git cannot list them."""
    git = shutil.which('git')
    if git is None:
        raise FileNotFoundError('git')
    proc = subprocess.run(
        [git, 'ls-files', '-z'],
        cwd=root,
        check=False,
        capture_output=True,
    )
    if proc.returncode != 0:
        detail = proc.stderr.decode('utf-8', 'replace').strip()
        raise RuntimeError(detail or 'git ls-files failed')
    return [
        part.decode('utf-8', 'surrogateescape')
        for part in proc.stdout.split(b'\0')
        if part
    ]


def git_head_blob_sizes(root: Path) -> dict[str, int]:
    """HEAD blob byte sizes from ``git ls-tree -r -l -z``.

    A gitlink (submodule) has no blob size and is recorded as 0.
    """
    git = shutil.which('git')
    if git is None:
        raise FileNotFoundError('git')
    proc = subprocess.run(
        [git, 'ls-tree', '-r', '-l', '-z', 'HEAD'],
        cwd=root,
        check=False,
        capture_output=True,
    )
    if proc.returncode != 0:
        detail = proc.stderr.decode('utf-8', 'replace').strip()
        raise RuntimeError(detail or 'git ls-tree failed')
    sizes: dict[str, int] = {}
    for record in proc.stdout.split(b'\0'):
        if not record:
            continue
        meta, sep, path_b = record.partition(b'\t')
        if not sep:
            raise RuntimeError('git ls-tree record missing a path')
        token = meta.split()[-1]
        size = 0 if token == b'-' else int(token)
        sizes[path_b.decode('utf-8', 'surrogateescape')] = size
    return sizes


def _index_blob_size(root: Path, path: str) -> int:
    """Byte size of a path that is tracked in the index but not in HEAD."""
    git = shutil.which('git')
    if git is None:
        raise FileNotFoundError('git')
    proc = subprocess.run(
        [git, 'cat-file', '-s', f':{path}'],
        cwd=root,
        check=False,
        capture_output=True,
    )
    if proc.returncode != 0:
        detail = proc.stderr.decode('utf-8', 'replace').strip()
        raise RuntimeError(detail or f'git cat-file failed for {path}')
    return int(proc.stdout.strip())


def git_tracked_sizes(root: Path) -> dict[str, int]:
    """Tracked path to blob byte size.

    The path set is ``git ls-files -z``. Sizes are HEAD blob sizes.
    A path present in the index and absent from HEAD is sized from
    the index blob, so a file that has not been committed yet is
    still checked.
    """
    paths = git_ls_files(root)
    head = git_head_blob_sizes(root)
    sizes: dict[str, int] = {}
    for path in paths:
        if path in head:
            sizes[path] = head[path]
        else:
            sizes[path] = _index_blob_size(root, path)
    return sizes


def check_sizes(
    sizes: dict[str, int],
    limit: int = MAX_TRACKED_FILE_BYTES,
    allow: dict[str, str] | set[str] | None = None,
    known: dict[str, int] | None = None,
) -> list[str]:
    """Violation messages. Empty means the tree passes.

    Three failures:

    * an unlisted, non-allowed file is over ``limit``;
    * a listed file has grown past its recorded size;
    * a listed file is at or under ``limit`` (or no longer tracked)
      and is still listed — a stale entry to remove.

    A listed file that shrank but is still over ``limit`` is not a
    violation. ``shrink_suggestions`` names it and asks for the
    recorded size to be lowered. An allow-listed path is exempt from
    the limit only when it is not in ``known``; a ratchet entry is
    still enforced.
    """
    if allow is None:
        allow = REAL_ASSET_ALLOW
    if known is None:
        known = KNOWN_OVERSIZE
    violations: list[str] = []
    for path, size in sizes.items():
        if path in known:
            recorded = known[path]
            if size <= limit:
                violations.append(
                    f'{path} is {size} bytes, at or under the {limit}-byte '
                    f'limit, but still listed in KNOWN_OVERSIZE '
                    f'(recorded {recorded} bytes); remove the stale entry'
                )
            elif size > recorded:
                violations.append(
                    f'{path} is {size} bytes, grown past its recorded '
                    f'KNOWN_OVERSIZE size of {recorded} bytes'
                )
        elif size > limit and path not in allow:
            violations.append(
                f'{path} is {size} bytes, over the {limit}-byte limit; '
                f'not allow-listed and not in KNOWN_OVERSIZE'
            )
    for path, recorded in known.items():
        if path not in sizes:
            violations.append(
                f'{path} is 0 bytes (not tracked), at or under the '
                f'{limit}-byte limit, but still listed in KNOWN_OVERSIZE '
                f'(recorded {recorded} bytes); remove the stale entry'
            )
    return sorted(violations)


def shrink_suggestions(
    sizes: dict[str, int],
    limit: int = MAX_TRACKED_FILE_BYTES,
    known: dict[str, int] | None = None,
) -> list[str]:
    """Notes for listed files that shrank and are still over ``limit``.

    Not violations. Each message asks for the recorded size to be lowered.
    """
    if known is None:
        known = KNOWN_OVERSIZE
    notes: list[str] = []
    for path in sorted(known):
        if path not in sizes:
            continue
        size = sizes[path]
        recorded = known[path]
        if limit < size < recorded:
            notes.append(
                f'{path} is {size} bytes, still over the {limit}-byte limit '
                f'but under its recorded KNOWN_OVERSIZE size of {recorded} '
                f'bytes; lower the recorded size'
            )
    return notes


def test_limit_is_1_000_000_bytes():
    assert MAX_TRACKED_FILE_BYTES == 1_000_000
    at_limit = {'boundary.py': 1_000_000}
    over = {'boundary.py': 1_000_001}
    assert check_sizes(at_limit, MAX_TRACKED_FILE_BYTES, {}, {}) == []
    failed = check_sizes(over, MAX_TRACKED_FILE_BYTES, {}, {})
    assert len(failed) == 1
    assert 'boundary.py' in failed[0]
    assert '1000001' in failed[0]
    assert '1000000' in failed[0]


def test_tracked_files_within_limit_or_ratcheted():
    if shutil.which('git') is None:
        import pytest
        pytest.skip('git is unavailable')
    assert list(KNOWN_OVERSIZE) == sorted(KNOWN_OVERSIZE)
    sizes = git_tracked_sizes(REPO_ROOT)
    violations = check_sizes(
        sizes,
        MAX_TRACKED_FILE_BYTES,
        REAL_ASSET_ALLOW,
        KNOWN_OVERSIZE,
    )
    # A listed file that shrank but is still over the limit is a note
    # from shrink_suggestions, not a violation. Do not fail on those.
    assert violations == [], '\n'.join(violations)


def test_unlisted_file_over_the_limit_fails():
    failed = check_sizes(
        {'new.py': 1_000_001, 'ok.py': 12},
        MAX_TRACKED_FILE_BYTES,
        {},
        {},
    )
    assert len(failed) == 1
    assert 'new.py' in failed[0]
    assert '1000001' in failed[0]
    assert 'KNOWN_OVERSIZE' in failed[0]
    assert 'ok.py' not in failed[0]


def test_known_file_grown_past_recorded_size_fails():
    known = {'big.py': 2_000_000}
    failed = check_sizes(
        {'big.py': 2_000_001},
        MAX_TRACKED_FILE_BYTES,
        {},
        known,
    )
    assert len(failed) == 1
    assert 'big.py' in failed[0]
    assert '2000001' in failed[0]
    assert '2000000' in failed[0]
    assert 'grown' in failed[0]
    held = check_sizes(
        {'big.py': 2_000_000},
        MAX_TRACKED_FILE_BYTES,
        {},
        known,
    )
    assert held == []
    assert shrink_suggestions(
        {'big.py': 2_000_000},
        MAX_TRACKED_FILE_BYTES,
        known,
    ) == []


def test_known_file_at_or_under_the_limit_is_stale():
    known = {'big.py': 2_000_000}
    at_limit = check_sizes(
        {'big.py': 1_000_000},
        MAX_TRACKED_FILE_BYTES,
        {},
        known,
    )
    assert len(at_limit) == 1
    assert 'big.py' in at_limit[0]
    assert '1000000' in at_limit[0]
    assert 'stale' in at_limit[0]
    missing = check_sizes({}, MAX_TRACKED_FILE_BYTES, {}, known)
    assert len(missing) == 1
    assert 'big.py' in missing[0]
    assert '0 bytes' in missing[0]
    assert 'stale' in missing[0]


def test_known_file_that_shrank_but_stays_over_passes():
    sizes = {'big.py': 1_500_000}
    known = {'big.py': 2_000_000}
    assert check_sizes(sizes, MAX_TRACKED_FILE_BYTES, {}, known) == []
    notes = shrink_suggestions(sizes, MAX_TRACKED_FILE_BYTES, known)
    assert len(notes) == 1
    assert 'big.py' in notes[0]
    assert '1500000' in notes[0]
    assert '2000000' in notes[0]
    assert 'lower the recorded size' in notes[0]


def test_allow_listed_large_file_passes():
    sizes = {'assets/font.bin': 5_000_000}
    allow = {'assets/font.bin': 'shipped font; not generated source'}
    assert check_sizes(sizes, MAX_TRACKED_FILE_BYTES, allow, {}) == []


def main() -> int:
    if shutil.which('git') is None:
        print('skip: git is unavailable', file=sys.stderr)
        return 0
    try:
        sizes = git_tracked_sizes(REPO_ROOT)
    except RuntimeError as exc:
        print(f'git ls-files failed: {exc}', file=sys.stderr)
        return 1
    violations = check_sizes(
        sizes,
        MAX_TRACKED_FILE_BYTES,
        REAL_ASSET_ALLOW,
        KNOWN_OVERSIZE,
    )
    for note in shrink_suggestions(
        sizes,
        MAX_TRACKED_FILE_BYTES,
        KNOWN_OVERSIZE,
    ):
        print(f'note: {note}')
    if not violations:
        print(
            f'ok: every tracked file is at most {MAX_TRACKED_FILE_BYTES} '
            f'bytes, or listed in KNOWN_OVERSIZE without having grown'
        )
        return 0
    print(
        f'{len(violations)} tracked-file size violation(s)',
        file=sys.stderr,
    )
    for item in violations:
        print(item, file=sys.stderr)
    return 1


if __name__ == '__main__':
    raise SystemExit(main())
