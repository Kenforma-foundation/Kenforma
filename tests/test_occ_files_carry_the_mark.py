"""#4482 QA2 NIT: every ``tests/*_occ.py`` carries ``pytest.mark.occ``.

pr-tier's OCC shard collects with ``-m occ`` and ``ci/affected.py`` drops a
changed test file whose text has no occ mark ("Dropped, no occ test"). A
``*_occ.py`` file that loses its mark therefore stops running in the OCC
shard with every pin still green (#4474 / #4482). This pins the mark on the
whole ``*_occ.py`` family with the same ``OCC_MARK`` the selector uses.
No OCC import, no Qt.
"""

from __future__ import annotations

import importlib.util
import io
import re
import tokenize
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]


def _occ_mark():
    spec = importlib.util.spec_from_file_location(
        'kf_ci_affected', REPO_ROOT / 'ci' / 'affected.py')
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module.OCC_MARK


#: ``test_*`` files with an ``occ`` word in the stem that are CI/gate
#: tooling pins, not OCC tests (#4499 OCC LOW-1). Every other such file is
#: in the family, so ``test_occ_attrs_nest_loop.py`` and
#: ``test_pattern_instance_occ_edge.py`` are guarded too.
NOT_OCC = frozenset({
    'test_hardware_occ_env.py',
    'test_no_occ_shard.py',
    'test_occ_display_pins.py',
    'test_occ_gate_ezdxf_pin.py',
    'test_occ_gate_helper.py',
    'test_occ_gate_merge.py',
    'test_occ_gate_watchdog.py',
    'test_occ_gate_workflow.py',
})
_OCC_WORD = re.compile(r'(^|_)occ(_|$)')


def _occ_word_files():
    return sorted(
        path for path in (REPO_ROOT / 'tests').glob('test_*.py')
        if _OCC_WORD.search(path.stem))


def _occ_files():
    return [p for p in _occ_word_files() if p.name not in NOT_OCC]


def _live_code(text):
    """``text`` without comments, so a commented-out mark does not count
    (#4499 OCC LOW-2): ``-m occ`` only sees live marks."""
    lines = text.splitlines(keepends=True)
    for tok in tokenize.generate_tokens(io.StringIO(text).readline):
        if tok.type == tokenize.COMMENT:
            (row, col), (_, end) = tok.start, tok.end
            line = lines[row - 1]
            lines[row - 1] = line[:col] + ' ' * (end - col) + line[end:]
    return ''.join(lines)


def _carries_mark(text, mark):
    return bool(mark.search(_live_code(text)))


def test_the_occ_family_is_not_empty():
    assert len(_occ_files()) >= 100


def test_every_occ_file_carries_the_occ_mark():
    mark = _occ_mark()
    missing = [
        path.name for path in _occ_files()
        if not _carries_mark(path.read_text(encoding='utf-8',
                                            errors='replace'), mark)
    ]
    assert missing == [], f'*_occ.py without pytest.mark.occ: {missing}'


def test_the_family_covers_occ_word_files_beyond_the_suffix():
    names = {p.name for p in _occ_files()}
    for name in ('test_occ_attrs_nest_loop.py', 'test_occ_face_attrs_memo.py',
                 'test_pattern_instance_occ_edge.py',
                 'test_pattern_instance_occ_face.py'):
        assert name in names, name


def test_every_not_occ_name_is_a_real_occ_word_file():
    names = {p.name for p in _occ_word_files()}
    assert sorted(NOT_OCC - names) == []


def test_a_commented_out_mark_does_not_count():
    mark = _occ_mark()
    live = 'import pytest\npytestmark = pytest.mark.occ\n'
    dead = 'import pytest\n# pytestmark = pytest.mark.occ\n'
    assert _carries_mark(live, mark)
    assert mark.search(dead)
    assert not _carries_mark(dead, mark)
