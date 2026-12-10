"""Tracked paths stay within 200 characters.

Windows clones fail when a path exceeds MAX_PATH (260). The ceiling
here is 200 characters so a checkout that is itself nested still
fits. ``git ls-files -z`` is the tracked set; character length matches
``awk '{ print length }'`` on these ASCII paths.

Pytest skips when the git executable is missing. ``python3
tests/test_repo_path_length.py`` is the same check without pytest, for
ci.yml's secret-scan job (system python3, self-hosted runner).
``hardware.yml`` collects this module via
``pytest tests`` (quick and full). ``.github/workflows/ci.yml`` runs
the script on every pull request, including docs-only ones, because
that laptop job does not collect ``docs/``.
"""

from __future__ import annotations

import shutil
import subprocess
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
MAX_TRACKED_PATH_CHARS = 200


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


def paths_over_limit(
    paths: list[str],
    limit: int = MAX_TRACKED_PATH_CHARS,
) -> list[str]:
    """Paths whose character length is greater than ``limit``, longest first."""
    return sorted((path for path in paths if len(path) > limit), key=len, reverse=True)


def test_limit_is_200_characters():
    assert MAX_TRACKED_PATH_CHARS == 200
    short = 'a' * 200
    long = 'a' * 201
    assert paths_over_limit([short, long]) == [long]
    assert paths_over_limit([short]) == []


def test_tracked_paths_are_at_most_200_characters():
    if shutil.which('git') is None:
        import pytest
        pytest.skip('git is unavailable')
    offenders = paths_over_limit(git_ls_files(REPO_ROOT))
    if not offenders:
        return
    longest = offenders[0]
    shown = longest if len(longest) <= 80 else longest[:48] + '…' + longest[-24:]
    raise AssertionError(
        f'{len(offenders)} tracked path(s) exceed {MAX_TRACKED_PATH_CHARS} '
        f'characters; longest is {len(longest)}: {shown}'
    )


def main() -> int:
    if shutil.which('git') is None:
        print('skip: git is unavailable', file=sys.stderr)
        return 0
    try:
        offenders = paths_over_limit(git_ls_files(REPO_ROOT))
    except RuntimeError as exc:
        print(f'git ls-files failed: {exc}', file=sys.stderr)
        return 1
    if not offenders:
        print(f'ok: every tracked path is at most {MAX_TRACKED_PATH_CHARS} characters')
        return 0
    print(
        f'{len(offenders)} tracked path(s) exceed {MAX_TRACKED_PATH_CHARS} characters',
        file=sys.stderr,
    )
    for path in offenders[:10]:
        shown = path if len(path) <= 120 else path[:48] + '…' + path[-24:]
        print(f'{len(path):4d}  {shown}', file=sys.stderr)
    return 1


if __name__ == '__main__':
    raise SystemExit(main())
