#!/usr/bin/env python3
"""Download the third-party drawing references into a gitignored cache.

Decision 2 (DIY, locked 2026-09-20) keeps the manifest and this opt-in
fetch in the tree permanently. The sheets themselves are not committed.

The manifest is ``docs/drawing-references/measurements.yaml`` (``files``).
Each entry has a URL, a SHA-256, a licence and a retrieval date. Nothing
in that list is committed. ``sha256`` is the downloaded file. A page
extract sets ``pages`` (qpdf page syntax, for example ``26`` or
``42-43``); the hash is checked on that download before qpdf runs, and
the extract is derived.

    python3 scripts/fetch_drawing_references.py
    python3 scripts/fetch_drawing_references.py --check
"""

from __future__ import annotations

import argparse
import hashlib
import shutil
import subprocess
import sys
import urllib.parse
import urllib.request
from pathlib import Path

import yaml

REPO = Path(__file__).resolve().parent.parent
MANIFEST = REPO / 'docs' / 'drawing-references' / 'measurements.yaml'
CACHE = REPO / '.cache' / 'drawing-references'

SKIP_REASON = (
    'drawing-reference cache is empty; '
    'run scripts/fetch_drawing_references.py'
)


def load_files() -> list:
    """Manifest entries. Each one is a dict with path, url, sha256."""
    data = yaml.safe_load(MANIFEST.read_text(encoding='utf-8'))
    files = data.get('files') or []
    if not files:
        raise SystemExit(f'{MANIFEST} has no files list')
    return files


def cache_path(entry: dict) -> Path:
    return CACHE / entry['path']


def source_cache_path(entry: dict) -> Path:
    """Downloaded file for a ``pages`` entry, before the extract."""
    name = Path(urllib.parse.urlparse(entry['url']).path).name or 'download'
    digest = hashlib.sha256(entry['url'].encode()).hexdigest()[:12]
    return CACHE / '_sources' / f'{digest}-{name}'


def hashed_path(entry: dict) -> Path:
    """The file whose bytes are ``entry['sha256']``.

    A ``pages`` entry hashes the download. The qpdf extract is derived
    and is not hashed.
    """
    if entry.get('pages'):
        return source_cache_path(entry)
    return cache_path(entry)


def cache_is_empty() -> bool:
    """True when no fetched sheet is on disk."""
    if not CACHE.is_dir():
        return True
    return not any(path.is_file() for path in CACHE.rglob('*'))


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open('rb') as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b''):
            digest.update(chunk)
    return digest.hexdigest()


def _download(url: str, dest: Path) -> None:
    dest.parent.mkdir(parents=True, exist_ok=True)
    request = urllib.request.Request(
        url, headers={'User-Agent': 'kenforma-drawing-references'},
    )
    with urllib.request.urlopen(request, timeout=120) as response:
        dest.write_bytes(response.read())


def _extract_pages(source: Path, dest: Path, pages: str) -> None:
    qpdf = shutil.which('qpdf')
    if qpdf is None:
        raise SystemExit('qpdf is required to extract pages from ' + str(source))
    dest.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run(
        [qpdf, str(source), '--pages', str(source), str(pages), '--', str(dest)],
        check=True,
    )


def _require_hash(path: Path, expected: str, label: str) -> None:
    got = sha256(path)
    if got != expected:
        path.unlink(missing_ok=True)
        raise SystemExit(f'{label}: SHA-256 {got} != {expected}')


def fetch_one(entry: dict, *, check_only: bool) -> None:
    """Download ``entry`` if needed and require the recorded SHA-256.

    The recorded hash is the download. When ``pages`` is set, that
    download is checked first and the extract is written afterwards.
    """
    expected = entry['sha256']
    pages = entry.get('pages')
    if pages:
        source = source_cache_path(entry)
        dest = cache_path(entry)
        if not (source.is_file() and sha256(source) == expected):
            if check_only:
                raise SystemExit(f'missing or stale source file: {source}')
            _download(entry['url'], source)
            _require_hash(source, expected, entry['path'])
        if dest.is_file() or check_only:
            return
        _extract_pages(source, dest, str(pages))
        return
    dest = cache_path(entry)
    if dest.is_file() and sha256(dest) == expected:
        return
    if check_only:
        raise SystemExit(f'missing or stale cache file: {dest}')
    _download(entry['url'], dest)
    _require_hash(dest, expected, entry['path'])


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        '--check', action='store_true',
        help='verify the cache; do not download',
    )
    args = parser.parse_args(argv)
    if args.check and cache_is_empty():
        print(SKIP_REASON)
        return 0
    for entry in load_files():
        fetch_one(entry, check_only=args.check)
        print(entry['path'])
    return 0


if __name__ == '__main__':
    sys.exit(main())
