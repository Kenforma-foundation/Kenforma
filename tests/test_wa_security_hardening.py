"""Tests for Wave A PR A2/3: HMAC-signed Part disk cache & safe AST math evaluator."""

from __future__ import annotations

import math
import os
from pathlib import Path
import pickle
import stat
import sys
from unittest.mock import patch

import pytest

from kenforma.assembly._part_disk_cache import (
    compute_part_disk_cache_key,
    load_part_snapshot,
    part_disk_cache_dir,
    save_part_snapshot,
    sha256_file,
)
from kenforma.runner import KenformaRunner
from kenforma.utils.safe_math import safe_eval_math

REPO_ROOT = Path(__file__).resolve().parent.parent


def test_part_disk_cache_hmac_rejects_tampered_and_unsigned_before_unpickle(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    cache_dir = tmp_path / 'cache' / 'part_cache'
    monkeypatch.setenv('KENFORMA_PART_CACHE_DIR', str(cache_dir))

    ex_path = REPO_ROOT / 'examples' / 'first_hour.kenforma'
    res = KenformaRunner().run(str(ex_path))
    assert res.success and res.part is not None

    key = compute_part_disk_cache_key(
        ex_path,
        source_sha256=sha256_file(ex_path),
        parameters=None,
        params=None,
        configuration=None,
        runner_fp=('hmac-test',),
    )
    assert save_part_snapshot(key, res.part, ex_path) is True

    key_file = part_disk_cache_dir().parent / '.part_cache_key'
    assert key_file.is_file()
    if sys.platform != 'win32':
        mode = stat.S_IMODE(os.stat(key_file).st_mode)
        assert mode == 0o600

    # Valid signed snapshot loads cleanly
    assert load_part_snapshot(key) is not None

    # Flip 1 byte in the payload -> rejected BEFORE pickle.loads is ever called!
    kfpkl = cache_dir / f'{key}.kfpkl'
    raw = bytearray(kfpkl.read_bytes())
    raw[-1] ^= 0xFF
    kfpkl.write_bytes(bytes(raw))
    with patch.object(pickle, 'loads', side_effect=AssertionError('pickle.loads must not be called on tampered file')):
        assert load_part_snapshot(key) is None

    # Unsigned legacy pickle file -> rejected BEFORE pickle.loads is ever called!
    kfpkl.write_bytes(pickle.dumps({'schema_version': 1, 'dep_hashes': {}, 'part': res.part}))
    with patch.object(pickle, 'loads', side_effect=AssertionError('pickle.loads must not be called on unsigned file')):
        assert load_part_snapshot(key) is None


def test_safe_eval_math_valid_expressions_and_variables() -> None:
    assert safe_eval_math('2 + 3 * 4') == pytest.approx(14.0)
    assert safe_eval_math('(10 - 4) / 2 + 2**3') == pytest.approx(11.0)
    assert safe_eval_math('-sqrt(16) + cos(0) * pi') == pytest.approx(-4.0 + math.pi)
    assert safe_eval_math('max(w, h) * 0.5 + atan2(1, 1)', {'w': 40.0, 'h': 25.0}) == pytest.approx(
        20.0 + math.pi / 4.0
    )
    assert safe_eval_math('radians(180)') == pytest.approx(math.pi)
    assert safe_eval_math('hypot(3, 4)') == pytest.approx(5.0)


@pytest.mark.parametrize(
    'bad_expr',
    [
        "__import__('os').system('echo pwned')",
        '(lambda: 1)()',
        '().__class__.__bases__',
        "open('/etc/passwd')",
        '[x for x in range(5)]',
        '9**9**9',
        'pow(2, 5000)',
        'math.sin(1)',
        'unknown_var + 1',
        '',
        'True + 1',
    ],
)
def test_safe_eval_math_blocks_code_injection_and_dos(bad_expr: str) -> None:
    with pytest.raises(ValueError):
        safe_eval_math(bad_expr)
