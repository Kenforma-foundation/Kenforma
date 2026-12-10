"""
tests/test_occ_gate_watchdog.py
===============================
The occ gate's side cap and teardown watchdog (``ci/occ-gate/run.sh``),
and how ``ci/occ_gate.py`` classifies what they leave behind.

#2706's 8.0.1 head side printed ``[100%]`` with no F or E, then hung in
pytest teardown waiting for its xdist workers until the 840 s cap
killed it: a hang read as a timeout. Lead's ruling (the 30-minute cap
measured on 8.0.1):

* the affected-set cap is 45 min (the workflow pins live in
  test_pr_tier.py: ci/tiers.conf PR_TIER_SIDE_MINUTES); run.sh's default
  cap is 45 too (test_occ_gate_workflow.py), and the checkpoint and release
  full runs set their own 45;
* once the log shows ``[100%]``, the run gets 120 s of grace, then
  run.sh dumps the worker stacks, kills the tree, and the summary says
  INFRA (teardown hang), not TIMEOUT;
* a run that hits the cap before ``[100%]`` is TIMEOUT; a normal finish
  is PASS or FAIL.

Every case drives the real run.sh against a fake ``venv/bin/python``
that writes a synthetic pytest log (and junit), then reads the result
with the real helper. Mutants of run.sh prove the grace and the
``[100%]`` detection each matter. Owned by the QA seat. Tmp dirs and
short sleeps only (the grace and cap are shrunk through run.sh's env).
"""

from __future__ import annotations

import importlib.util
import os
import re
import shutil
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest


REPO_ROOT = Path(__file__).resolve().parent.parent
RUN_SH = REPO_ROOT / 'ci' / 'occ-gate' / 'run.sh'
HELPER = REPO_ROOT / 'ci' / 'occ_gate.py'
#: The three OCC tiers that call run.sh.
PR_TIER = REPO_ROOT / '.github' / 'workflows' / 'pr-tier.yml'
CHECKPOINT = REPO_ROOT / '.github' / 'workflows' / 'checkpoint.yml'
RELEASE = REPO_ROOT / '.github' / 'workflows' / 'release.yml'

_spec = importlib.util.spec_from_file_location('occ_gate_wd', HELPER)
occ_gate = importlib.util.module_from_spec(_spec)
sys.modules['occ_gate_wd'] = occ_gate
_spec.loader.exec_module(occ_gate)

pytestmark = pytest.mark.skipif(
    sys.platform != 'linux' or not shutil.which('timeout') or not shutil.which('ps'),
    reason='run.sh needs Linux, coreutils timeout and procps ps')

GRACE = 4          # seconds; run.sh's default is 120
CAP = 20           # seconds; well above GRACE so a hang is the watchdog's
TEARDOWN = 1.0     # a normal run's teardown after [100%], inside GRACE
T1, T2 = 'tests/test_a.py::test_one', 'tests/test_a.py::test_two'

# The fake interpreter: `python -m pytest ... --junitxml=<path>`.
FAKE = r'''#!{python}
import os, subprocess, sys, time
mode = os.environ['FAKE_PYTEST_MODE']
junit = next(a.split('=', 1)[1] for a in sys.argv if a.startswith('--junitxml='))
def out(line):
    print(line, flush=True)
def write_junit(cases):
    rows = ''.join(
        '<testcase classname="tests.test_a" name="%s">%s</testcase>'
        % (name, '<failure message="boom">x</failure>' if bad else '')
        for name, bad in cases)
    with open(junit, 'w') as fh:
        fh.write('<?xml version="1.0"?><testsuites><testsuite>%s'
                 '</testsuite></testsuites>' % rows)
out('bringing up nodes...')
out('.                                                        [ 50%]')
if mode == 'slow':                        # never reaches [100%]
    time.sleep(120)
    sys.exit(0)
if mode == 'fail':
    out('F                                                        [100%]')
else:
    out('.                                                        [100%]')
if mode == 'hang':                        # a worker that never exits
    worker = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(40)'])
    worker.wait()
    sys.exit(0)
time.sleep({teardown})                    # a normal, short teardown
write_junit([('test_one', mode == 'fail'), ('test_two', False)])
out('FAILED tests/test_a.py::test_one' if mode == 'fail' else '2 passed')
sys.exit(1 if mode == 'fail' else 0)
'''


def _world(tmp: Path, run_sh: Path) -> dict:
    ci = tmp / 'gatetools' / 'ci'
    (ci / 'occ-gate').mkdir(parents=True)
    shutil.copy(run_sh, ci / 'occ-gate' / 'run.sh')
    shutil.copy(HELPER, ci / 'occ_gate.py')
    venv = tmp / 'venv' / 'bin'
    venv.mkdir(parents=True)
    fake = venv / 'python'
    fake.write_text(FAKE.format(python=sys.executable, teardown=TEARDOWN), encoding='utf-8')
    fake.chmod(0o755)
    (tmp / 'tree' / 'tests').mkdir(parents=True)
    (tmp / 'out').mkdir()
    (tmp / 'rt').mkdir()
    return {'run': ci / 'occ-gate' / 'run.sh', 'venv': tmp / 'venv',
            'tree': tmp / 'tree', 'out': tmp / 'out', 'rt': tmp / 'rt'}


def _side(w: dict, side: str, mode: str) -> None:
    env = {k: v for k, v in os.environ.items() if not k.startswith('OCC_GATE_')}
    env.update(OUT=str(w['out']), RUNNER_TEMP=str(w['rt']), OCC_GATE_WORKERS='2',
               OCC_GATE_TEARDOWN_GRACE=str(GRACE), OCC_GATE_SIDE_SECONDS=str(CAP),
               OCC_GATE_POLL_SECONDS='0.2', FAKE_PYTEST_MODE=mode)
    if mode == 'slow':
        env['OCC_GATE_SIDE_SECONDS'] = str(GRACE + 3)   # past the grace: a
        # watchdog that mistakes '[ 50%]' for '[100%]' would fire first
    subprocess.run(['bash', str(w['run']), 'side', '8.0.1.2', side, str(w['tree']),
                    str(w['venv'])], env=env, check=True, capture_output=True,
                   timeout=CAP + 90)


def _classify(tmp: Path, run_sh: Path, head_mode: str) -> dict:
    """Run head in ``head_mode`` and base normally; the helper's reading."""
    w = _world(tmp, run_sh)
    _side(w, 'head', head_mode)
    _side(w, 'base', 'pass')
    vdir = w['out'] / '8.0.1.2'
    res = occ_gate.version_result(vdir)
    return {'res': res, 'rc': (vdir / 'head.rc').read_text(encoding='utf-8').strip(),
            'log': (vdir / 'head.log').read_text(encoding='utf-8'),
            'stacks': (vdir / 'head.stacks').read_text(encoding='utf-8')
            if (vdir / 'head.stacks').exists() else None}


def _expectations_hold(tmp: Path, run_sh: Path) -> list[str]:
    """Every classification the ruling asks for; the list of broken ones."""
    broken = []
    with ThreadPoolExecutor(4) as pool:
        runs = {m: pool.submit(_classify, tmp / m, run_sh, m)
                for m in ('hang', 'slow', 'pass', 'fail')}
    hang, slow, ok, bad = (runs[m].result() for m in ('hang', 'slow', 'pass', 'fail'))
    if not (hang['rc'] == occ_gate.TEARDOWN_HANG_RC
            and hang['res']['state'] == 'infra'
            and hang['res']['infra_kinds'] == ['teardown-hang (8.0.1.2 head)']
            and hang['stacks'] and 'teardown hang' in hang['stacks']):
        broken.append(f"hang: rc {hang['rc']}, {hang['res'].get('infra_kinds')}")
    if not (slow['rc'] in occ_gate.TIMEOUT_RC and slow['res']['state'] == 'infra'
            and slow['res']['infra_kinds'] == ['timeout (8.0.1.2 head)']
            and slow['stacks'] is None):
        broken.append(f"slow: rc {slow['rc']}, {slow['res'].get('infra_kinds')}")
    if not (ok['rc'] == '0' and ok['res']['state'] == 'pass'
            and ok['res']['infra_kinds'] == [] and ok['stacks'] is None):
        broken.append(f"pass: rc {ok['rc']}, {ok['res']['state']}")
    if not (bad['rc'] == '1' and bad['res']['state'] == 'fail'
            and bad['res']['cmp']['head_only'] == [T1]):
        broken.append(f"fail: rc {bad['rc']}, {bad['res']['state']}")
    return broken


# ── the classification, end to end ─────────────────────────────────────
def test_a_log_that_reaches_100_then_hangs_is_infra_teardown_hang(tmp_path):
    got = _classify(tmp_path, RUN_SH, 'hang')
    assert got['rc'] == '199', got['rc']
    assert got['res']['state'] == 'infra', got['res']
    assert got['res']['infra_kinds'] == ['teardown-hang (8.0.1.2 head)']
    assert any('INFRA (teardown hang)' in p for p in got['res']['problems'])
    assert not any('TIMEOUT' in p for p in got['res']['problems'])
    # Exit 199 (not 124) says the watchdog, not the cap, ended it. That the
    # grace is honoured is proven by the 'no grace' mutant below: without
    # it the normal runs, whose teardown outlasts one poll, are killed.
    # Stacks: the process tree, then py-spy or faulthandler tracebacks.
    assert 'teardown hang' in got['stacks'] and 'PID' in got['stacks']
    if 'py-spy is not on this runner' in got['stacks']:
        assert 'Fatal Python error: Aborted' in got['log'], got['log'][-800:]
        assert 'Current thread' in got['log'] or 'Thread 0x' in got['log']


def test_a_log_without_100_that_hits_the_cap_is_timeout(tmp_path):
    got = _classify(tmp_path, RUN_SH, 'slow')
    assert got['rc'] == '124', got['rc']
    assert got['res']['state'] == 'infra'
    assert got['res']['infra_kinds'] == ['timeout (8.0.1.2 head)']
    assert any(p.startswith('head: TIMEOUT') for p in got['res']['problems'])
    assert not any('teardown hang' in p for p in got['res']['problems'])
    assert got['stacks'] is None


@pytest.mark.parametrize('mode, state', [('pass', 'pass'), ('fail', 'fail')])
def test_a_normal_finish_is_pass_or_fail(tmp_path, mode, state):
    got = _classify(tmp_path, RUN_SH, mode)
    assert got['rc'] == {'pass': '0', 'fail': '1'}[mode]
    assert got['res']['state'] == state, got['res']
    assert got['res']['infra_kinds'] == [] and got['res']['problems'] == []
    assert got['stacks'] is None     # the teardown ran out inside the grace


def test_the_summary_and_sticky_comment_name_the_kind(tmp_path):
    got = _classify(tmp_path, RUN_SH, 'hang')
    meta = {'head_sha': 'a' * 40, 'base_sha': 'b' * 40, 'workers': '4',
            'job_url': 'https://example.invalid/job'}
    md = occ_gate.render(meta, [got['res']], 'infra')
    assert '- Infra kind: teardown-hang (8.0.1.2 head)' in md
    assert 'INFRA (teardown hang)' in md and 'head.stacks' in md
    slow = _classify(tmp_path / 's', RUN_SH, 'slow')
    md = occ_gate.render(meta, [slow['res']], 'infra')
    assert '- Infra kind: timeout (8.0.1.2 head)' in md and 'teardown' not in md


# ── the settings, pinned ───────────────────────────────────────────────
def test_the_grace_is_120_s_and_the_workflow_does_not_shrink_it():
    code = RUN_SH.read_text(encoding='utf-8')
    assert 'grace="${OCC_GATE_TEARDOWN_GRACE:-120}"' in code
    assert "grep -q '\\[100%\\]'" in code
    assert 'TEARDOWN_HANG_RC=199' in code and occ_gate.TEARDOWN_HANG_RC == '199'
    assert 'PYTHONFAULTHANDLER=1' in code and 'py-spy dump --pid' in code
    wf = '\n'.join((PR_TIER.read_text(encoding='utf-8'),
                    CHECKPOINT.read_text(encoding='utf-8'),
                    RELEASE.read_text(encoding='utf-8')))
    for knob in ('OCC_GATE_TEARDOWN_GRACE', 'OCC_GATE_SIDE_SECONDS', 'OCC_GATE_POLL_SECONDS'):
        assert knob not in wf, knob
    assert not re.search(r'pip install[^\n]*py-spy|apt[^\n]*py-spy', wf)


# ── mutants: each must break at least one expectation ──────────────────
MUTANTS = {
    'no grace (kill at [100%])': ('- seen >= grace', '- seen >= 0'),
    'no [100%] detection': ("grep -q '\\[100%\\]'", "grep -q '\\[100%\\] never'"),
    '[100%] read as any progress': ("grep -q '\\[100%\\]'", "grep -q '%\\]'"),
    'hang reported as a timeout': ('echo "$TEARDOWN_HANG_RC"', 'echo 124'),
    'no stack dump': ('teardown_hang "$pid" "$log"', 'kill -KILL "$pid"'),
}


def test_control_meets_every_expectation(tmp_path):
    assert _expectations_hold(tmp_path, RUN_SH) == []


@pytest.mark.parametrize('name', sorted(MUTANTS))
def test_each_mutant_breaks_an_expectation(tmp_path, name):
    old, new = MUTANTS[name]
    code = RUN_SH.read_text(encoding='utf-8')
    assert code.count(old) == 1, (name, code.count(old))
    mutant = tmp_path / 'run.sh'
    mutant.write_text(code.replace(old, new), encoding='utf-8')
    assert _expectations_hold(tmp_path / 'w', mutant) != [], f'mutant survived: {name}'
