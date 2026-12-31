#!/usr/bin/env python3
"""Deterministic modulo sharding of pytest target files for CI matrix jobs.

Usage:
    python3 scripts/shard_pytest_targets.py --shard 0 --total 3 [--file-list path.txt | tests]
"""

from __future__ import annotations

import argparse
from pathlib import Path
import sys
from typing import Sequence


def discover_test_files(root: Path) -> list[str]:
    """Return sorted POSIX relative paths of ``test_*.py`` / ``*_test.py`` under ``root``."""
    if not root.exists():
        return []
    found: list[str] = []
    for p in root.rglob('*.py'):
        if '__pycache__' in p.parts:
            continue
        name = p.name
        if name.startswith('test_') or name.endswith('_test.py'):
            found.append(p.as_posix())
    return sorted(set(found))


def partition_targets(files: Sequence[str], shard: int, total: int) -> list[str]:
    """Return the deterministic ``i % total == shard`` slice of sorted, unique ``files``."""
    if total < 1:
        raise ValueError(f'total must be >= 1, got {total}')
    if not (0 <= shard < total):
        raise ValueError(f'shard must satisfy 0 <= shard < {total}, got {shard}')
    ordered = sorted({str(f).strip() for f in files if str(f).strip()})
    return [path for idx, path in enumerate(ordered) if idx % total == shard]


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description='Partition pytest targets into deterministic shards.')
    parser.add_argument('--shard', type=int, required=True, help='0-based shard index.')
    parser.add_argument('--total', type=int, default=3, help='Total number of shards (default: 3).')
    parser.add_argument('--file-list', type=Path, default=None, help='Newline-separated list of test files.')
    parser.add_argument('--test-dir', type=Path, default=Path('tests'), help='Test directory when --file-list is omitted.')
    args = parser.parse_args(list(argv) if argv is not None else None)

    if args.file_list is not None:
        raw = args.file_list.read_text(encoding='utf-8').splitlines()
        candidates = [line.strip() for line in raw if line.strip()]
    else:
        candidates = discover_test_files(args.test_dir)

    selected = partition_targets(candidates, shard=args.shard, total=args.total)
    for item in selected:
        print(item)
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
