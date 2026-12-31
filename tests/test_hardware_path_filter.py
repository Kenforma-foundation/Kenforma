"""
tests/test_hardware_path_filter.py
==================================
The laptop job's collected path, pinned.

``hardware.yml``'s ``quick`` job is the only PR gate that occupies
Andrew's self-hosted runner. A 21-PR round that also fires on every
docs-only change queues that machine twice per unit of work
(STATUS.md §4 item 1). The collected path is therefore an allowlist
of what pytest collects from, or what the job itself reads — not an
ignore list that also skipped ``skills/**``, which this suite pins.

This file is the second reader of that list. A glob added to the
workflow and not here, or dropped here and left in the workflow, fails
in CI. ``ci.yml`` is asserted to stay unfiltered: a docs-only PR
still runs gitleaks, on the self-hosted runner since 2026-09-25.

No suite count lives here. Counts go stale the moment a test lands;
the filter is a set of paths.

Owned by the QA seat. Pure Python; reads the two workflow files.
"""

from __future__ import annotations

import copy
import re
import subprocess
import tempfile
from pathlib import Path

import pytest


REPO_ROOT = Path(__file__).resolve().parent.parent
HARDWARE = REPO_ROOT / '.github' / 'workflows' / 'hardware.yml'
CI = REPO_ROOT / '.github' / 'workflows' / 'ci.yml'

#: The collected path. One glob per thing the hardware job can see
#: change a result. Directory globs end in ``/**`` so a file at the
#: directory itself is not a match, matching GitHub's filter.
COLLECTED_PATHS = (
    'kenforma/**',
    'tests/**',
    'examples/**',
    'drawings/**',
    'scripts/**',
    'skills/**',
    'setup.py',
    'pytest.ini',
    'ruff.toml',
    'kenforma.toml',
    'ci/**',
    '.github/workflows/hardware.yml',
)

#: Paths that must not, by themselves, wake the laptop. Docs-only CI
#: is gitleaks on ci.yml (self-hosted since 2026-09-25), not this job.
DOCS_ONLY = (
    'docs/STATUS.md',
    'docs/self-hosted-runner.md',
    'ROADMAP.md',
    'README.md',
    'LICENSE',
    'LICENSE.kernel',
    'LICENSE.desktop',
    'DCO.txt',
    'CONTRIBUTING.md',
    '.gitignore',
    '.gitleaksignore',
    '.github/workflows/ci.yml',
)


def _quoted_block(text: str, heading: str, key: str) -> list[str]:
    """The quoted list under ``on.<heading>.<key>``.

    Indent parser, not a YAML library: a short quoted list does not
    justify a PyYAML dependency the rest of the suite does not carry.
    A relocated or unquoted block returns empty and fails the pin.
    """
    lines = text.splitlines()
    in_on = False
    in_heading = False
    in_key = False
    found: list[str] = []
    item = re.compile(r"^      - '([^']+)'\s*$")
    for line in lines:
        if line == 'on:':
            in_on = True
            continue
        if not in_on:
            continue
        if line and not line.startswith(' ') and not line.startswith('#'):
            break
        stripped = line.lstrip('# ').rstrip() if line.lstrip().startswith('#') else line
        if stripped == f'  {heading}:':
            in_heading = True
            in_key = False
            continue
        if in_heading and stripped.startswith('  ') and not stripped.startswith('    ') and stripped.endswith(':'):
            if stripped != f'  {heading}:':
                in_heading = False
                in_key = False
            continue
        if in_heading and stripped == f'    {key}:':
            in_key = True
            continue
        if in_key:
            if stripped.startswith('    ') and stripped.endswith(':') and not stripped.startswith('      '):
                break
            if stripped.startswith('  ') and not stripped.startswith('    '):
                break
            match = item.match(line)
            if match:
                found.append(match.group(1))
            elif line.strip() and not line.lstrip().startswith('#'):
                # An unquoted or differently-indented item: fail loud.
                found.append(line)
    return found


def _glob_to_re(pattern: str) -> re.Pattern[str]:
    """GitHub-style glob: ``**`` crosses slashes, ``*`` does not."""
    out = ['^']
    i = 0
    while i < len(pattern):
        if pattern.startswith('**/', i):
            out.append('(?:.*/)?')
            i += 3
        elif pattern.startswith('**', i):
            out.append('.*')
            i += 2
        elif pattern[i] == '*':
            out.append('[^/]*')
            i += 1
        else:
            out.append(re.escape(pattern[i]))
            i += 1
    out.append('$')
    return re.compile(''.join(out))


_COMPILED = tuple(_glob_to_re(p) for p in COLLECTED_PATHS)


def collects(path: str) -> bool:
    """Whether ``path`` (repo-relative, posix) is on the collected path."""
    return any(rx.match(path) for rx in _COMPILED)


def hardware_would_run(changed: list[str]) -> bool:
    """GitHub's rule: one matching file is enough to start the workflow."""
    return any(collects(path) for path in changed)


class TestTheWorkflowPinsTheAllowlist:

    def test_the_live_file_is_where_github_reads_it(self):
        assert HARDWARE.is_file()

    def test_pull_request_uses_paths_not_paths_ignore(self):
        text = HARDWARE.read_text(encoding='utf-8')
        assert _quoted_block(text, 'pull_request', 'paths-ignore') == []
        assert _quoted_block(text, 'pull_request', 'paths') == list(COLLECTED_PATHS)

    def test_push_to_main_is_unfiltered(self):
        text = HARDWARE.read_text(encoding='utf-8')
        assert _quoted_block(text, 'push', 'paths') == []
        assert _quoted_block(text, 'push', 'paths-ignore') == []
        assert re.search(r'^  push:\n    branches: \[main\]$', text, re.M)

    def test_the_comment_does_not_claim_to_match_ci(self):
        # The previous ignore-list comment said "matching ci.yml".
        # ci.yml is unfiltered on purpose; that sentence was a lie.
        text = HARDWARE.read_text(encoding='utf-8')
        assert 'matching ci.yml' not in text


class TestCiStaysUnfiltered:
    """Docs-only CI is gitleaks. Filtering ci.yml would drop that."""

    def test_ci_yml_has_no_path_filter(self):
        text = CI.read_text(encoding='utf-8')
        assert 'paths:' not in text
        assert 'paths-ignore:' not in text

    def test_ci_yml_still_has_gitleaks(self):
        text = CI.read_text(encoding='utf-8')
        assert 'gitleaks' in text
        assert 'pull_request:' in text


class TestEachGlobStillNamesSomething:
    """A glob that matches nothing is a filter that has gone stale."""

    @pytest.mark.parametrize('pattern', COLLECTED_PATHS)
    def test_the_pattern_has_a_target(self, pattern):
        if pattern.endswith('/**'):
            directory = REPO_ROOT / pattern[:-3]
            assert directory.is_dir(), (
                f'{pattern} is on the collected path but {directory} '
                f'is not a directory. Drop the glob or restore the tree.'
            )
            assert any(directory.rglob('*')), (
                f'{pattern} names an empty directory; the glob collects '
                f'nothing.'
            )
        else:
            target = REPO_ROOT / pattern
            assert target.is_file(), (
                f'{pattern} is on the collected path but {target} is '
                f'not a file. Drop the glob or restore the tree.'
            )


class TestTheAllowlistIsTheCollectedPath:
    """Behaviour, not a count. One file on the list is enough."""

    @pytest.mark.parametrize('path', (
        'kenforma/runner.py',
        'tests/test_hardware_path_filter.py',
        'examples/bracket.kenforma',
        'drawings/bracket.kendraw',
        'scripts/coverage_report.py',
        'skills/kenforma-author/SKILL.md',
        'setup.py',
        'pytest.ini',
        'ruff.toml',
        'kenforma.toml',
        'ci/constraints-qt.txt',
        '.github/workflows/hardware.yml',
    ))
    def test_a_suite_path_collects(self, path):
        assert collects(path), path
        assert hardware_would_run([path])

    @pytest.mark.parametrize('path', DOCS_ONLY)
    def test_a_docs_only_path_does_not_collect(self, path):
        assert not collects(path), path

    def test_a_docs_only_pr_does_not_wake_the_laptop(self):
        assert not hardware_would_run(list(DOCS_ONLY))

    def test_mixed_docs_and_code_does_wake_the_laptop(self):
        assert hardware_would_run(['docs/STATUS.md', 'kenforma/runner.py'])

    def test_a_skill_markdown_file_still_collects(self):
        # The old paths-ignore of **/*.md skipped this. The suite pins
        # the skills; a rename there is a cloud-tier failure.
        assert collects('skills/kenforma-debug/SKILL.md')

    def test_a_draft_workflow_under_docs_does_not_collect(self):
        assert not collects('docs/draft-workflows/hardware.yml')


# The xvfb display step and the full job's display-tier gate. Parsed,
# not grepped: a whole-file search stays green when one job drops the
# condition. Each mutant below is one assertion with the YAML changed.

_APT = (
    'sudo apt-get install -y xvfb libxcb-cursor0 libxkbcommon-x11-0 '
    'libxcb-icccm4 libxcb-keysyms1 libxcb-xkb1 libgl1-mesa-dri '
    'libegl1 libegl-mesa0'
)
_STEP3_IF = "${{ !cancelled() && steps.install.outcome == 'success' }}"
_XVFB_IF = (
    "${{ !cancelled() && steps.install.outcome == 'success' "
    "&& steps.record.outcome == 'success' "
    "&& steps.xvfb.outputs.ready == 'true' }}"
)
_MARKER = "-m 'display and not occ and not gpu'"
_CPU_DISPLAY_CONTINUE = (
    "${{ runner.name == 'kf-runner-cpu-1' "
    "|| runner.name == 'kf-runner-cpu-2' "
    "|| runner.name == 'kf-runner-gate-3' "
    "|| runner.name == 'kf-runner-gate-4' "
    "|| runner.name == 'kf-runner-quick-5' }}"
)
_XVFB_PRINT_IF = (
    "failure() || cancelled() || steps.xvfb_display.outcome == 'failure'"
)
_XVFB_CRASH_IF = 'always()'
_DISPLAY_TICKET = '#3579'
_QT_PINS = (
    'PyQt6==6.11.0',
    'PyQt6-Qt6==6.11.2',
    'PyQt6-sip==13.12.0',
    'PyQt6-QScintilla==2.14.1',
    'PyOpenGL==3.1.10',
    'PyOpenGL_accelerate==3.1.10',
)
_QUICK_STEPS = (
    'Runner kind',
    'Preflight conda',
    'Install kenforma and the test tools',
    'Check pythonocc-core version',
    'Record Qt and PyOpenGL versions',
    'ruff check',
    'ruff check (advisory, full tree)',
    'Pre-warm the assertion-rewrite cache',
    'Select PR plain-tier and display scope',
    'Pure-Python tier',
    'Probe xvfb and xcb libraries',
    'Quick display tier (xvfb, llvmpipe)',
    'Print xvfb log',
    'Upload xvfb crash logs',
    'JAX pins (CPU jax)',
    'Remove job-local venv',
)
_FULL_STEPS = (
    'Runner kind',
    'Preflight conda',
    'Install kenforma and the test tools',
    'Check pythonocc-core version',
    'Record Qt and PyOpenGL versions',
    'Environment manifest',
    'ruff check',
    'Pure-Python and occ tiers',
    'GPU and display tiers',
    'Probe xvfb and xcb libraries',
    'Quick display tier (xvfb, llvmpipe)',
    'OCC display pins (xvfb, llvmpipe)',
    'Assembly mate solver benchmark',
    'Remove job-local venv',
)


def _load_hardware() -> tuple[str, dict]:
    # Imported here so ``tests.ci_targeted_subset`` can import ``collects``
    # when PyYAML is missing. That module is what ci.yml collects.
    import yaml
    text = HARDWARE.read_text(encoding='utf-8')
    return text, yaml.safe_load(text)


def _named_step(job: dict, name: str) -> dict:
    for step in job['steps']:
        if step.get('name') == name:
            return step
    raise AssertionError(name)


def _strip_shell_comment(line: str) -> str:
    """Drop an unquoted ``#`` comment. ``${#arr[@]}`` is not one."""
    out: list[str] = []
    quote: str | None = None
    i = 0
    while i < len(line):
        ch = line[i]
        if quote == "'":
            out.append(ch)
            if ch == "'":
                quote = None
            i += 1
            continue
        if quote == '"':
            out.append(ch)
            if ch == '\\' and i + 1 < len(line):
                out.append(line[i + 1])
                i += 2
                continue
            if ch == '"':
                quote = None
            i += 1
            continue
        if ch in ("'", '"'):
            quote = ch
            out.append(ch)
            i += 1
            continue
        if ch == '#' and (not out or out[-1] in ' \t;'):
            break
        out.append(ch)
        i += 1
    return ''.join(out).rstrip()


def _shell_code(run: str) -> str:
    """Run-script lines with comments removed, so a flag in a comment fails."""
    return '\n'.join(
        _strip_shell_comment(line) for line in run.splitlines())


def _assert_xvfb_pytest_tee_captures_rc(run: str, job_name: str) -> None:
    """QA2 A1: ``pytest | tee || rc=$?`` is tee's 0 unless pipefail or PIPESTATUS.

    The capture has to live in the ``xvfb-run`` heredoc. The job step's
    outer ``set -o pipefail`` (quick) does not apply inside ``bash -c``.
    """
    body = _heredoc_body(run, 'XVFB')
    collapsed = body.replace('\\\n', ' ')
    assert '| tee "$log"' in collapsed, f'{job_name} xvfb pytest is not teed'
    has_pipefail = 'pipefail' in body
    has_pipestatus = 'PIPESTATUS' in body
    assert has_pipefail or has_pipestatus, (
        f'{job_name} xvfb: pytest | tee lacks pipefail or PIPESTATUS')


def _heredoc_body(run: str, name: str) -> str:
    """Body of a quoted ``<<'NAME'`` in a YAML-stripped run block."""
    marker = f"<<'{name}'"
    at = run.find(marker)
    if at < 0:
        raise AssertionError(f'missing {marker}')
    rest = run[at + len(marker):]
    if rest.startswith('\n'):
        rest = rest[1:]
    closer = f'\n{name}\n'
    end = rest.find(closer)
    if end < 0:
        if rest.endswith(f'\n{name}'):
            return rest[: -(len(name) + 1)]
        raise AssertionError(f'unclosed {name}')
    return rest[:end]


def _bash_n(script: str) -> None:
    """Fail unless ``bash -n`` accepts ``script``."""
    with tempfile.NamedTemporaryFile('w', suffix='.sh', delete=False) as handle:
        handle.write(script)
        path = handle.name
    try:
        done = subprocess.run(
            ['bash', '-n', path], capture_output=True, text=True, check=False)
    finally:
        Path(path).unlink(missing_ok=True)
    assert done.returncode == 0, done.stderr


def _extras_include_ui(code: str) -> bool:
    """``.[dev,ui]`` or the same extras in another order."""
    for match in re.finditer(r"""-e\s+(['"])\.\[([^'"]+)\]\1""", code):
        extras = {
            part.strip() for part in match.group(2).split(',') if part.strip()
        }
        if 'ui' in extras and 'dev' in extras:
            return True
    return False


# Advisory full-tree ruff is the pre-existing backlog gate. quick's
# rewrite cache pre-warm only saves time; the Pure-Python tier after it
# re-collects and reports any collection error (tests/test_runner_kind.py).
# Every other step in these jobs must fail the job when it fails,
# including the Qt pin record. The quick xvfb display step is
# continue-on-error on CPU runners only (CI-tier quarantine).
_ADVISORY_RUFF = {
    'quick-shard': 'ruff check (advisory, full tree)',
    'full': 'ruff check',
}
_NON_FATAL = {
    'quick-shard': (_ADVISORY_RUFF['quick-shard'], 'Pre-warm the assertion-rewrite cache'),
    'full': (_ADVISORY_RUFF['full'],),
}


def _assert_one_warn_and_skip_exit(code: str) -> None:
    """Exactly one ``exit 0``, and it is the warn-and-skip branch.

    The hard-fail switch (``KENFORMA_REQUIRE_XVFB=1`` then ``exit 1``)
    sits immediately before that ``exit 0``. Another ``exit 0`` — or
    turning the switch into ``exit 0`` — keeps the job green.
    """
    exits = [m.start() for m in re.finditer(r'\bexit\s+0\b', code)]
    assert len(exits) == 1, exits
    hard = [m.start() for m in re.finditer(r'\bexit\s+1\b', code)]
    assert hard, 'probe has no exit 1'
    assert any(pos < exits[0] for pos in hard)
    nearest = max(pos for pos in hard if pos < exits[0])
    window = code[max(0, nearest - 240):exits[0]]
    assert 'KENFORMA_REQUIRE_XVFB' in window
    assert 'ready=false' in code[:exits[0]]


def assert_hardware_display(text: str, doc: dict) -> None:
    """Pins for the xvfb step, the step-3 gate, and the Qt constraints."""
    assert "      - 'ci/**'" in text
    assert doc['env']['KENFORMA_REQUIRE_XVFB'] == '0'
    assert doc['jobs']['quick']['name'] == 'quick (pytest -n 8, pure-Python)'
    assert doc['jobs']['quick-shard'].get('timeout-minutes') == 60
    assert doc['jobs']['full']['name'] == (
        'full (pytest -n 8 + serial GPU/display)')
    for job_name, expected in (('quick-shard', _QUICK_STEPS), ('full', _FULL_STEPS)):
        job = doc['jobs'][job_name]
        names = [step.get('name') for step in job['steps'] if step.get('name')]
        assert names == list(expected), (job_name, names)
        for step in job['steps']:
            if step.get('name') in _NON_FATAL[job_name]:
                continue
            if (job_name == 'quick-shard'
                    and step.get('name') == 'Quick display tier (xvfb, llvmpipe)'):
                assert step.get('continue-on-error') == _CPU_DISPLAY_CONTINUE, (
                    step.get('continue-on-error'))
                continue
            assert step.get('continue-on-error') in (None, False), step.get('name')
        install = _named_step(job, 'Install kenforma and the test tools')
        assert install.get('id') == 'install'
        install_code = _shell_code(install['run'])
        assert '-c ci/constraints-qt.txt' in install_code
        assert _extras_include_ui(install_code), install_code
        record = _named_step(job, 'Record Qt and PyOpenGL versions')
        assert record.get('id') == 'record'
        record_code = _shell_code(record['run'])
        assert 'ci/record_qt_pins.py' in record_code
        assert 'ci/constraints-qt.txt' in record_code
        script = (REPO_ROOT / 'ci' / 'record_qt_pins.py').read_text(
            encoding='utf-8')
        searched = record_code + '\n' + script
        for token in (
            'QT_VERSION_STR', 'QLibraryInfo', 'importlib.metadata',
            'PyQt6-sip', 'PyOpenGL', 'sys.exit(1)',
        ):
            assert token in searched, token
        assert "version(" in searched
        assert 'sip ABI' in searched
        probe = _named_step(job, 'Probe xvfb and xcb libraries')
        assert probe.get('id') == 'xvfb'
        probe_code = _shell_code(probe['run'])
        assert '::warning::' in probe_code
        assert _APT in probe_code
        assert 'KENFORMA_REQUIRE_XVFB' in probe_code
        assert '/sbin/ldconfig' in probe_code
        assert 'ldconfig' not in probe_code.replace('/sbin/ldconfig', '')
        if job_name == 'quick-shard':
            assert 'Quick display tier skipped' in probe_code
        else:
            assert 'Full display tier skipped' in probe_code
            assert 'Quick display tier' not in probe_code
        _assert_one_warn_and_skip_exit(probe_code)
        if job_name == 'quick-shard':
            assert probe.get('if') == (
                "${{ !cancelled() && steps.install.outcome == 'success' "
                "&& steps.scope.outputs.run_xvfb == 'true' && matrix.shard == 0 }}"
            )
        else:
            assert probe.get('if') == _STEP3_IF
        xvfb = _named_step(job, 'Quick display tier (xvfb, llvmpipe)')
        expected_xvfb_if = (
            _XVFB_IF.replace(' }}', ' && matrix.shard == 0 }}')
            if job_name == 'quick-shard'
            else _XVFB_IF
        )
        assert xvfb.get('if') == expected_xvfb_if
        xvfb_code = _shell_code(xvfb['run'])
        assert 'xvfb-run -a' in xvfb_code
        assert '-p no:xdist' in xvfb_code
        assert _MARKER in xvfb_code
        assert 'tests.gl_viewport_files' in xvfb_code
        if job_name == 'quick-shard':
            assert xvfb.get('timeout-minutes') == 25
            assert xvfb.get('id') == 'xvfb_display'
            assert xvfb.get('continue-on-error') == _CPU_DISPLAY_CONTINUE
            assert 'quick_xvfb_files' in xvfb_code
            assert 'quick_xvfb_files is empty' in xvfb_code
            assert 'quick_xvfb_shard_files' not in xvfb_code
            assert 'quick_xvfb_shard_problems' not in xvfb_code
            assert 'LP_NUM_THREADS' not in xvfb_code
            assert '-n $((' not in xvfb_code
            assert 'XDG_CACHE_HOME' not in xvfb_code
            assert 'set -o pipefail' in xvfb_code
            assert '--kf-profile-fixtures' in xvfb_code
            assert '--basetemp=' in xvfb_code
            assert 'tee "$RUNNER_TEMP/xvfb.log"' in xvfb_code
            assert 'ulimit -c unlimited' in xvfb_code
            assert 'xvfb-cores' in xvfb_code
            assert 'xvfb-faulthandler.txt' in xvfb_code
            assert 'core.[0-9]*' in xvfb_code
            assert '-newer' in xvfb_code
            assert 'core_pattern' not in xvfb_code
            assert '/proc/sys/kernel/core_pattern' not in xvfb_code
            assert 'sudo tee' not in xvfb_code
            assert 'coredumpctl' not in xvfb_code
            assert '/var/lib/apport/coredump' not in xvfb_code
            assert "find \"$GITHUB_WORKSPACE\" \"$RUNNER_TEMP\"" in xvfb_code
            assert '/tmp' not in xvfb_code
            assert "-name 'core.*'" not in xvfb_code
            assert xvfb_code.count('xvfb-run -a') == 1
            assert "-s '-screen 0 1920x1080x24 +extension GLX +render -noreset'" in xvfb_code
            print_logs = _named_step(job, 'Print xvfb log')
            assert print_logs.get('if') == _XVFB_PRINT_IF
            assert 'xvfb.log' in _shell_code(print_logs['run'])
            upload = _named_step(job, 'Upload xvfb crash logs')
            assert upload.get('if') in (_XVFB_CRASH_IF, f'{_XVFB_CRASH_IF} && matrix.shard == 0')
            assert upload.get('uses', '').startswith('actions/upload-artifact@')
            upload_with = upload.get('with') or {}
            assert 'xvfb.log' in str(upload_with.get('path', ''))
            assert 'xvfb-pytest.log' in str(upload_with.get('path', ''))
            assert 'xvfb-faulthandler.txt' in str(upload_with.get('path', ''))
            assert 'xvfb-cores' in str(upload_with.get('path', ''))
            assert 'faulthandler' in str(upload_with.get('name', ''))
        else:
            assert 'GL_VIEWPORT_FILES' in xvfb_code
            assert 'quick_xvfb_files' not in xvfb_code
            assert 'quick_xvfb_shard_files' not in xvfb_code
            assert 'GL_VIEWPORT_FILES is empty' in xvfb_code
        assert 'scripts/rerun_known_worker_crashes.py' in xvfb_code
        assert '--log "$log"' in xvfb_code
        assert '--rc "$rc"' in xvfb_code
        _assert_xvfb_pytest_tee_captures_rc(xvfb['run'], job_name)
        assert 'unset DISPLAY' in xvfb_code
        assert "DISPLAY is xvfb's" in xvfb_code
        assert "number == '1'" in xvfb_code
        assert 'DISPLAY :1 is rejected' in xvfb_code
        assert 'DISPLAY=:1' not in xvfb_code
        assert 'MESA_GL_VERSION_OVERRIDE' not in xvfb_code
        assert '< <(python' not in xvfb_code
        assert 'files_status' in xvfb_code
        pytest_at = xvfb_code.find('pytest')
        assert pytest_at != -1
        assert '|| true' not in xvfb_code[pytest_at:]
        assert '||true' not in xvfb_code[pytest_at:].replace(' ', '')
        assert 'GL_RENDERER' in xvfb_code
        assert 'llvmpipe' in xvfb_code
        step_env = xvfb.get('env') or {}
        assert step_env.get('QT_QPA_PLATFORM') == 'xcb'
        assert str(step_env.get('LIBGL_ALWAYS_SOFTWARE')) == '1'
        assert step_env.get('GALLIUM_DRIVER') == 'llvmpipe'
        assert step_env.get('__GLX_VENDOR_LIBRARY_NAME') == 'mesa'
        assert step_env.get('__EGL_VENDOR_LIBRARY_FILENAMES', '').endswith(
            '50_mesa.json')
        assert 'DISPLAY' not in step_env
        if job_name == 'quick-shard':
            assert str(step_env.get('PYTHONFAULTHANDLER')) == '1'
            assert str(step_env.get('KENFORMA_VIEW_ANIM_MS')) == '0'
    assert 'contended for llvmpipe CPU' not in text
    assert 'per-shard XDG_CACHE_HOME' in text
    assert 'shared Mesa cache' in text
    assert _DISPLAY_TICKET in text
    assert 'docs/ci-quarantine.md' in text
    runner_docs = (REPO_ROOT / 'docs' / 'self-hosted-runner.md').read_text(
        encoding='utf-8')
    assert 'kernel.core_pattern=core.%p' in runner_docs
    assert 'Do not write `/proc/sys/kernel/core_pattern` from a workflow job' in (
        runner_docs)
    full = doc['jobs']['full']
    display = _named_step(full, 'GPU and display tiers')
    assert display.get('if') == _STEP3_IF
    assert display.get('continue-on-error') in (None, False)
    assert '-m "gpu or display"' in display['run']
    constraints = (REPO_ROOT / 'ci' / 'constraints-qt.txt').read_text(
        encoding='utf-8')
    for pin in _QT_PINS:
        assert pin in constraints


class TestTheDisplayTierRunsUnderXvfb:

    def test_the_workflow_parses_and_pins_the_new_steps(self):
        text, doc = _load_hardware()
        assert_hardware_display(text, doc)

    def test_quick_xvfb_run_block_parses_under_bash_n(self):
        """QA2 N1: string pins passed on a script that did not parse."""
        _, doc = _load_hardware()
        xvfb = _named_step(
            doc['jobs']['quick-shard'], 'Quick display tier (xvfb, llvmpipe)')
        run = xvfb['run']
        _bash_n(run)
        body = _heredoc_body(run, 'XVFB')
        assert 'quick_xvfb_files' in body
        _bash_n(body)

    def test_every_excluded_importer_is_selected_by_quick_xvfb(self):
        """Hardware quick's xvfb step collects every display-marked stub.

        Unmarked excluded importers already run in the pure-Python
        tier. Names live in ``tests.gl_viewport_files``; the workflow
        reads that list. Duplicating a path here would let the two
        sources drift.
        """
        from tests.gl_viewport_files import (
            quick_xvfb_files,
            stubbed_gl_display_files,
        )
        _, doc = _load_hardware()
        xvfb = _named_step(
            doc['jobs']['quick-shard'], 'Quick display tier (xvfb, llvmpipe)')
        xvfb_code = _shell_code(xvfb['run'])
        assert 'quick_xvfb_files' in xvfb_code
        assert 'quick_xvfb_shard_files' not in xvfb_code
        assert 'quick_xvfb_shard_problems' not in xvfb_code
        missing = sorted(
            set(stubbed_gl_display_files()) - set(quick_xvfb_files()))
        assert missing == []
        assert 'tests/test_ui_box_select_wiring.py' in quick_xvfb_files()
        assert 'tests/test_ui_command_spec.py' in quick_xvfb_files()
        assert 'tests/test_ui_code_editor_pane.py' in quick_xvfb_files()
        assert 'tests/test_ui_feature_tree.py' in quick_xvfb_files()
        assert 'tests/test_ui_grouped_menu_display.py' in quick_xvfb_files()
        assert 'tests/test_ui_insert_part_display.py' in quick_xvfb_files()
        assert 'tests/test_ui_sketch_hv_snap_display.py' in quick_xvfb_files()
        assert 'tests/test_ui_history_toolbar.py' in quick_xvfb_files()
        assert 'tests/test_ui_dmmc_wiring.py' in quick_xvfb_files()
        assert 'tests/test_ui_hole_emit.py' in quick_xvfb_files()
        assert 'tests/test_ui_ori_wiring.py' in quick_xvfb_files()
        assert 'tests/test_ui_shell_g5_display.py' in quick_xvfb_files()
        assert 'tests/test_ui_draft_shell_wiring.py' in quick_xvfb_files()
        assert 'tests/test_ui_feature_edit_dialog.py' in quick_xvfb_files()
        assert 'tests/test_ui_feature_edit_wiring.py' in quick_xvfb_files()
        assert 'tests/test_drawing_menu.py' not in quick_xvfb_files()

    def test_each_new_assertion_fails_when_the_yaml_is_mutated(self):
        """One mutant per pin. A survivor means the assertion is decorative."""
        text, doc = _load_hardware()

        def dies(mutate_text=None, mutate_doc=None) -> None:
            trial_text = text
            trial = copy.deepcopy(doc)
            if mutate_text is not None:
                trial_text = mutate_text(trial_text)
            if mutate_doc is not None:
                mutate_doc(trial)
            try:
                assert_hardware_display(trial_text, trial)
            except AssertionError:
                return
            raise AssertionError('mutant survived')

        def xvfb(trial, job='quick-shard'):
            return _named_step(
                trial['jobs'][job], 'Quick display tier (xvfb, llvmpipe)')

        def probe(trial, job='quick-shard'):
            return _named_step(
                trial['jobs'][job], 'Probe xvfb and xcb libraries')

        def display(trial):
            return _named_step(
                trial['jobs']['full'], 'GPU and display tiers')

        dies(mutate_doc=lambda trial: display(trial).__setitem__('if', None))
        dies(mutate_doc=lambda trial: xvfb(trial).__setitem__(
            'run', xvfb(trial)['run'].replace('xvfb-run -a', 'bash -c')))
        dies(mutate_doc=lambda trial: xvfb(trial).__setitem__(
            'run', xvfb(trial)['run'].replace('-p no:xdist', '')))
        dies(mutate_doc=lambda trial: xvfb(trial).__setitem__(
            'run', xvfb(trial)['run'].replace(
                _MARKER, "-m 'not display'")))
        dies(mutate_doc=lambda trial: xvfb(trial).__setitem__(
            'run', xvfb(trial)['run'].replace("number == '1'", "number == '2'")))
        dies(mutate_doc=lambda trial: probe(trial).__setitem__(
            'run', probe(trial)['run'].replace(_APT, 'apt-get install -y xvfb')))
        dies(mutate_doc=lambda trial: trial['env'].__setitem__(
            'KENFORMA_REQUIRE_XVFB', '1'))
        dies(mutate_doc=lambda trial: xvfb(trial)['env'].__setitem__(
            'QT_QPA_PLATFORM', 'offscreen'))
        dies(mutate_doc=lambda trial: xvfb(trial)['env'].__setitem__(
            'DISPLAY', ''))
        dies(mutate_doc=lambda trial: _named_step(
            trial['jobs']['full'],
            'Install kenforma and the test tools').__setitem__('id', None))
        dies(mutate_doc=lambda trial: _named_step(
            trial['jobs']['quick-shard'],
            'Record Qt and PyOpenGL versions').__setitem__('id', None))
        dies(mutate_doc=lambda trial: xvfb(trial).__setitem__(
            'if', _XVFB_IF.replace(
                " && steps.record.outcome == 'success'", '')))
        dies(mutate_doc=lambda trial: _named_step(
            trial['jobs']['quick-shard'],
            'Install kenforma and the test tools').__setitem__(
            'run', "python -m pip install -e '.[dev]' -q"))
        dies(mutate_doc=lambda trial: _named_step(
            trial['jobs']['quick-shard'],
            'Install kenforma and the test tools').__setitem__(
            'run',
            "python -m pip install -e '.[dev,ui]' -q"
            "  # -c ci/constraints-qt.txt"))
        dies(mutate_doc=lambda trial: _named_step(
            trial['jobs']['quick-shard'],
            'Record Qt and PyOpenGL versions').__setitem__(
            'continue-on-error', True))
        dies(mutate_doc=lambda trial: xvfb(trial).__setitem__(
            'continue-on-error', True))
        dies(mutate_doc=lambda trial: probe(trial).__setitem__(
            'run', probe(trial)['run'].replace('exit 1', 'exit 0', 1)))
        dies(mutate_doc=lambda trial: probe(trial).__setitem__(
            'run', 'exit 0\n' + probe(trial)['run']))
        dies(mutate_doc=lambda trial: xvfb(trial).__setitem__(
            'run', xvfb(trial)['run'].replace(
                '--basetemp="$RUNNER_TEMP/xvfb/pt" -- "${cleaned[@]}"',
                '--basetemp="$RUNNER_TEMP/xvfb/pt" -- "${cleaned[@]}" || true')))
        dies(mutate_doc=lambda trial: _named_step(
            trial['jobs']['quick-shard'],
            'Record Qt and PyOpenGL versions').__setitem__(
            'run', _named_step(
                trial['jobs']['quick-shard'],
                'Record Qt and PyOpenGL versions')['run'].replace(
                'ci/constraints-qt.txt', 'qt-pins.txt')))
        dies(mutate_doc=lambda trial: probe(trial).__setitem__(
            'run', probe(trial)['run'].replace('/sbin/ldconfig', 'ldconfig')))
        dies(mutate_doc=lambda trial: xvfb(trial, 'full').__setitem__(
            'run', 'mapfile -t files < <(python -c "print()")\n'
            + xvfb(trial, 'full')['run']))
        dies(mutate_text=lambda raw: raw.replace("      - 'ci/**'\n", ''))
        dies(mutate_doc=lambda trial: xvfb(trial).__setitem__(
            'run', xvfb(trial)['run'].replace(
                'quick_xvfb_files', 'GL_VIEWPORT_FILES')))
        dies(mutate_doc=lambda trial: xvfb(trial).__setitem__(
            'run', 'export XDG_CACHE_HOME="$RUNNER_TEMP/xvfb/cache"\n'
            + xvfb(trial)['run']))
        dies(mutate_doc=lambda trial: xvfb(trial).__setitem__(
            'run', xvfb(trial)['run'].replace('set -o pipefail\n', '', 1)))
        dies(mutate_doc=lambda trial: xvfb(trial).__setitem__(
            'run', xvfb(trial)['run'].replace(
                ' --kf-profile-fixtures', '')))
        dies(mutate_doc=lambda trial: xvfb(trial).__setitem__(
            'run', xvfb(trial)['run'].replace('--basetemp=', '--rootdir=')))
        dies(mutate_doc=lambda trial: xvfb(trial).__setitem__(
            'run', xvfb(trial)['run'].replace(
                'tee "$RUNNER_TEMP/xvfb.log"', 'cat > "$RUNNER_TEMP/xvfb.log"')))
        dies(mutate_doc=lambda trial: xvfb(trial).__setitem__(
            'timeout-minutes', 4))
        dies(mutate_doc=lambda trial: xvfb(trial).__setitem__(
            'timeout-minutes', 6))
        dies(mutate_doc=lambda trial: xvfb(trial).__setitem__(
            'timeout-minutes', 10))
        dies(mutate_doc=lambda trial: xvfb(trial).__setitem__(
            'timeout-minutes', 15))
        dies(mutate_doc=lambda trial: trial['jobs']['quick-shard'].__setitem__(
            'timeout-minutes', 30))
        dies(mutate_doc=lambda trial: trial['jobs']['quick-shard'].__setitem__(
            'timeout-minutes', 45))
        dies(mutate_doc=lambda trial: _named_step(
            trial['jobs']['quick-shard'],
            'Print xvfb log').__setitem__('if', 'always()'))
        dies(mutate_doc=lambda trial: xvfb(trial, 'full').__setitem__(
            'run', xvfb(trial, 'full')['run'].replace(
                'GL_VIEWPORT_FILES', 'quick_xvfb_files')))
        dies(mutate_doc=lambda trial: xvfb(trial).__setitem__(
            'run', xvfb(trial)['run'].replace(
                'scripts/rerun_known_worker_crashes.py',
                'scripts/missing_rerun.py')))
        dies(mutate_doc=lambda trial: xvfb(trial, 'full').__setitem__(
            'run', xvfb(trial, 'full')['run'].replace(
                'scripts/rerun_known_worker_crashes.py',
                'scripts/missing_rerun.py')))
        # QA2 A1: inner heredoc pipefail/PIPESTATUS, both xvfb jobs.
        dies(mutate_doc=lambda trial: xvfb(trial).__setitem__(
            'run', xvfb(trial)['run'].replace('set -euo pipefail\n', '', 1)))
        dies(mutate_doc=lambda trial: xvfb(trial, 'full').__setitem__(
            'run', xvfb(trial, 'full')['run'].replace(
                'set -euo pipefail\n', '', 1)))
        dies(mutate_doc=lambda trial: xvfb(trial).__setitem__(
            'run', xvfb(trial)['run'].replace(
                "-s '-screen 0 1920x1080x24 +extension GLX +render -noreset' ",
                '')))
        dies(mutate_doc=lambda trial: xvfb(trial)['env'].pop(
            'PYTHONFAULTHANDLER', None))
        dies(mutate_doc=lambda trial: xvfb(trial)['env'].pop(
            'KENFORMA_VIEW_ANIM_MS', None))
        dies(mutate_doc=lambda trial: _named_step(
            trial['jobs']['quick-shard'],
            'Upload xvfb crash logs').__setitem__('uses', 'actions/download-artifact@v4'))
        dies(mutate_doc=lambda trial: xvfb(trial).pop('id', None))
        dies(mutate_doc=lambda trial: xvfb(trial).pop('continue-on-error', None))
        dies(mutate_doc=lambda trial: xvfb(trial).__setitem__(
            'continue-on-error',
            _CPU_DISPLAY_CONTINUE.replace(
                "runner.name == 'kf-runner-cpu-1' || ", '')))
        dies(mutate_doc=lambda trial: xvfb(trial).__setitem__(
            'continue-on-error',
            _CPU_DISPLAY_CONTINUE.replace(
                "|| runner.name == 'kf-runner-quick-5'",
                "|| runner.name == 'kf-runner-quick-5' "
                "|| runner.name == 'kf-runner-gpu2'")))
        dies(mutate_doc=lambda trial: xvfb(trial).__setitem__(
            'run', xvfb(trial)['run'].replace(
                'ulimit -c unlimited || true\n', '')))
        dies(mutate_doc=lambda trial: xvfb(trial).__setitem__(
            'run', xvfb(trial)['run'].replace('xvfb-cores', 'xvfb-misc')))
        dies(mutate_doc=lambda trial: xvfb(trial).__setitem__(
            'run', xvfb(trial)['run'].replace(
                'xvfb-faulthandler.txt', 'xvfb-misc.txt')))
        dies(mutate_doc=lambda trial: xvfb(trial).__setitem__(
            'run', xvfb(trial)['run'].replace('core.[0-9]*', 'core.*')))
        dies(mutate_doc=lambda trial: xvfb(trial).__setitem__(
            'run', xvfb(trial)['run'].replace(' -newer "$stamp"', '')))
        dies(mutate_doc=lambda trial: xvfb(trial).__setitem__(
            'run', xvfb(trial)['run'].replace(
                'find "$GITHUB_WORKSPACE" "$RUNNER_TEMP"',
                'find "$GITHUB_WORKSPACE" "$RUNNER_TEMP" /tmp')))
        dies(mutate_doc=lambda trial: xvfb(trial).__setitem__(
            'run',
            'echo "$RUNNER_TEMP/xvfb-cores/core.%p" '
            '> /proc/sys/kernel/core_pattern\n' + xvfb(trial)['run']))
        dies(mutate_doc=lambda trial: xvfb(trial).__setitem__(
            'run',
            'echo x | sudo tee /proc/sys/kernel/core_pattern\n'
            + xvfb(trial)['run']))
        dies(mutate_doc=lambda trial: _named_step(
            trial['jobs']['quick-shard'],
            'Print xvfb log').__setitem__('if', 'failure() || cancelled()'))
        dies(mutate_doc=lambda trial: _named_step(
            trial['jobs']['quick-shard'],
            'Upload xvfb crash logs').__setitem__(
            'if', _XVFB_PRINT_IF))
        dies(mutate_doc=lambda trial: _named_step(
            trial['jobs']['quick-shard'],
            'Upload xvfb crash logs').__setitem__(
            'if', 'failure() || cancelled()'))
        dies(mutate_doc=lambda trial: (_named_step(
            trial['jobs']['quick-shard'],
            'Upload xvfb crash logs')['with'].__setitem__(
            'path',
            '${{ runner.temp }}/xvfb.log\n'
            '${{ runner.temp }}/xvfb-pytest.log')))
        dies(mutate_text=lambda raw: raw.replace(_DISPLAY_TICKET, 'other ticket'))


_OCC_DISPLAY_STEP = 'OCC display pins (xvfb, llvmpipe)'
_OCC_MARKER = "-m 'display and occ'"


def assert_occ_display_full_step(doc: dict) -> None:
    """hw full xvfb ``display and occ`` step. Lead 2 6067887156 MG1(a)."""
    from tests.occ_display_pins import OCC_DISPLAY_FILE

    quick = doc['jobs']['quick-shard']
    full = doc['jobs']['full']
    quick_names = [step.get('name') for step in quick['steps']]
    assert _OCC_DISPLAY_STEP not in quick_names
    step = _named_step(full, _OCC_DISPLAY_STEP)
    assert step.get('if') == _XVFB_IF
    assert step.get('timeout-minutes') == 12
    assert step.get('continue-on-error') in (None, False)
    env = step.get('env') or {}
    assert env.get('QT_QPA_PLATFORM') == 'xcb'
    assert str(env.get('LIBGL_ALWAYS_SOFTWARE')) == '1'
    assert env.get('GALLIUM_DRIVER') == 'llvmpipe'
    code = _shell_code(step['run'])
    assert 'xvfb-run -a' in code
    assert 'unset DISPLAY' in code
    assert _OCC_MARKER in code
    assert OCC_DISPLAY_FILE in code
    assert '-p no:xdist' in code
    assert ' -rs' in code or '\n-rs' in code
    assert '-m pytest' in code
    assert 'tests.occ_display_pins' in code
    assert '--check-log' in code
    pytest_at = code.find('pytest')
    assert '|| true' not in code[pytest_at:]


class TestOccDisplayPinsOnFullXvfb:

    def test_full_has_the_display_and_occ_xvfb_step(self):
        _, doc = _load_hardware()
        assert_occ_display_full_step(doc)
        _bash_n(_named_step(
            doc['jobs']['full'], _OCC_DISPLAY_STEP)['run'])

    def test_each_occ_display_pin_fails_when_the_yaml_is_mutated(self):
        _, doc = _load_hardware()

        def dies(mutate) -> None:
            trial = copy.deepcopy(doc)
            mutate(trial)
            try:
                assert_occ_display_full_step(trial)
            except (AssertionError, KeyError, StopIteration):
                return
            raise AssertionError('mutant survived')

        def occ(trial):
            return _named_step(trial['jobs']['full'], _OCC_DISPLAY_STEP)

        dies(lambda trial: trial['jobs']['full']['steps'].remove(occ(trial)))
        dies(lambda trial: occ(trial).__setitem__('if', None))
        dies(lambda trial: occ(trial).__setitem__('timeout-minutes', 4))
        dies(lambda trial: occ(trial).__setitem__('continue-on-error', True))
        dies(lambda trial: occ(trial)['env'].__setitem__(
            'QT_QPA_PLATFORM', 'offscreen'))
        dies(lambda trial: occ(trial).__setitem__(
            'run', occ(trial)['run'].replace('xvfb-run -a', 'bash -c')))
        dies(lambda trial: occ(trial).__setitem__(
            'run', occ(trial)['run'].replace(
                _OCC_MARKER, "-m 'display and not occ and not gpu'")))
        dies(lambda trial: occ(trial).__setitem__(
            'run', occ(trial)['run'].replace(
                'tests.occ_display_pins', 'tests.missing_pins')))
        dies(lambda trial: occ(trial).__setitem__(
            'run', occ(trial)['run'].replace(' --check-log', '')))
        dies(lambda trial: occ(trial).__setitem__(
            'run', occ(trial)['run'].replace(' -rs', '')))
