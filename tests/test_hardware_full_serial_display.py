"""
tests/test_hardware_full_serial_display.py
=========================================
hardware.yml ``full``: the serial GPU/display/latex step must not
inherit the laptop's ``DISPLAY=:1``, and every gpu/display test that
skips under that step's offscreen QPA must be collected by a later
step that can actually run it.

#3478: the self-hosted laptop runner carries ``DISPLAY=:1`` and the
gdm ``XAUTHORITY``. The serial step sets ``QT_QPA_PLATFORM=offscreen``
and used to inherit both; that mix is the TestTheLaunchPath /
``no OpenGL display`` crash (#3481). The xvfb steps already unset
``DISPLAY``. This pin parses the serial step and requires the same
clear (``unset DISPLAY`` and ``unset XAUTHORITY`` as their own
commands; the step env must not set either).

#3458: four gpu/display nodes skip under offscreen and no later xvfb
step selected them (loft blade-row is gpu-marked and skips llvmpipe;
face_pick's alpha-boundary is gpu-marked; the radial-menu pair is
display-marked but not on ``GL_VIEWPORT_FILES``). The pin walks the
test tree for gpu/display tests whose skip reasons are the offscreen
GL refusals, then parses every full-job step after the serial one
and checks that some later step collects each skipper on a host that
can run it (xcb; not llvmpipe when the test itself skips software
GL). The four #3458 nodeids must be in that set. Pytest treats a
skip as green, so the host step also runs ``--check-log`` here and
fails unless every one of those four printed ``PASSED``.

Owned by the QA seat. Parses hardware.yml; does not grep the file as
a blob. Mutants of current main must fail.
"""

from __future__ import annotations

import argparse
import ast
import copy
import functools
import re
import shlex
import sys
from dataclasses import dataclass, field
from pathlib import Path


REPO_ROOT = Path(__file__).resolve().parent.parent
HARDWARE = REPO_ROOT / '.github' / 'workflows' / 'hardware.yml'
SERIAL = 'GPU and display tiers'
HOST = 'Offscreen-skip GL widgets (xcb, session display)'
SERIAL_MARKER = 'gpu or display'
TIER_MARKS = frozenset({'gpu', 'display', 'latex'})

ISSUE_3458_NODEIDS = (
    'tests/test_gl_loft_viewport_coverage.py::test_blade_row_frame_budget',
    'tests/test_gpu_face_pick.py::test_alpha_boundary_walks_through_0_998_only',
    'tests/test_ui_radial_menu_wiring.py::'
    'test_a_right_click_on_the_gl_widget_becomes_a_signal',
    'tests/test_ui_radial_menu_wiring.py::'
    'test_qts_own_context_menu_event_is_swallowed',
)

OFFSCREEN_SKIP_PREFIXES = (
    'no OpenGL display',
    'no OpenGL widget on this platform',
    'no GL widget on this build',
    'QOpenGLWidget aborts',
    'QOpenGLWidget cannot bind',
    'no offscreen GL widget context',
)
SOFTWARE_SKIP_NEEDLES = (
    'software renderer',
    '33 ms blade-row budget is a hardware number',
)

_PASSED = re.compile(
    r'(?P<nodeid>tests/\S+::[A-Za-z0-9_]+)\s+PASSED\b')
_SKIPPED = re.compile(
    r'(?P<nodeid>tests/\S+::[A-Za-z0-9_]+)\s+SKIPPED\b')
_PASSED_LEAD = re.compile(
    r'\bPASSED\s+(?P<nodeid>tests/\S+::[A-Za-z0-9_]+)\b')
_SKIPPED_LEAD = re.compile(
    r'\bSKIPPED\s+(?P<nodeid>tests/\S+::[A-Za-z0-9_]+)\b')


def check_offscreen_skip_gl_log(text: str) -> list[str]:
    """Problems in a ``-v`` pytest log. Empty means the four passed."""
    passed = {match.group('nodeid') for match in _PASSED.finditer(text)}
    passed.update(match.group('nodeid') for match in _PASSED_LEAD.finditer(text))
    skipped = {match.group('nodeid') for match in _SKIPPED.finditer(text)}
    skipped.update(
        match.group('nodeid') for match in _SKIPPED_LEAD.finditer(text))
    problems: list[str] = []
    for nodeid in ISSUE_3458_NODEIDS:
        if nodeid in skipped:
            problems.append(f'{nodeid} SKIPPED')
        elif nodeid not in passed:
            problems.append(f'{nodeid} did not PASS')
    return problems


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog='tests.test_hardware_full_serial_display')
    parser.add_argument('--check-log', required=True, type=Path)
    args = parser.parse_args(argv)
    text = args.check_log.read_text(encoding='utf-8', errors='replace')
    problems = check_offscreen_skip_gl_log(text)
    if problems:
        print('offscreen-skip GL widgets: FAIL', file=sys.stderr)
        for item in problems:
            print(item, file=sys.stderr)
        return 1
    print(
        f'offscreen-skip GL widgets: {len(ISSUE_3458_NODEIDS)} PASSED, '
        '0 SKIPPED')
    return 0


def _load() -> dict:
    import yaml
    return yaml.safe_load(HARDWARE.read_text(encoding='utf-8'))


def _named(doc: dict, name: str) -> dict:
    found: list[dict] = []
    for job_name in ('full', 'laptop-display'):
        job = doc['jobs'].get(job_name)
        if not job:
            continue
        found.extend(s for s in job['steps'] if s.get('name') == name)
    assert len(found) == 1, (name, len(found))
    return found[0]


def _code_lines(run: str) -> list[str]:
    """Non-comment shell commands, so a mention in a comment does not pin."""
    lines: list[str] = []
    for raw in run.splitlines():
        stripped = raw.strip()
        if not stripped or stripped.startswith('#'):
            continue
        lines.append(stripped)
    return lines


def _pytest_invocations(run: str) -> list[list[str]]:
    joined = re.sub(r'\\\n', ' ', run)
    found: list[list[str]] = []
    for line in joined.splitlines():
        if '-m pytest' not in line or line.lstrip().startswith('#'):
            continue
        found.append(shlex.split(line, comments=True))
    return found


def _marker_expr(words: list[str]) -> str | None:
    exprs: list[str] = []
    i = 0
    while i < len(words):
        if words[i] == '-m' and i + 1 < len(words):
            value = words[i + 1]
            if value != 'pytest':
                exprs.append(value.strip('\'"'))
            i += 2
            continue
        i += 1
    if not exprs:
        return None
    if len(exprs) != 1:
        raise AssertionError(f'multiple -m filters: {exprs}')
    return exprs[0]


def marker_matches(expr: str | None, marks: set[str]) -> bool:
    """Evaluate a pytest ``-m`` expression against a set of mark names."""
    if not expr:
        return True

    tree = ast.parse(expr, mode='eval')

    def ev(node: ast.AST) -> bool:
        if isinstance(node, ast.Expression):
            return ev(node.body)
        if isinstance(node, ast.Name):
            return node.id in marks
        if isinstance(node, ast.BoolOp):
            if isinstance(node.op, ast.And):
                return all(ev(value) for value in node.values)
            if isinstance(node.op, ast.Or):
                return any(ev(value) for value in node.values)
        if isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.Not):
            return not ev(node.operand)
        raise AssertionError(f'unsupported marker expression: {expr!r}')

    return ev(tree)


def _string_value(node: ast.AST, constants: dict[str, str]) -> str | None:
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return node.value
    if isinstance(node, ast.JoinedStr):
        parts: list[str] = []
        for value in node.values:
            if isinstance(value, ast.Constant) and isinstance(value.value, str):
                parts.append(value.value)
            elif isinstance(value, ast.FormattedValue):
                parts.append('')
        return ''.join(parts) if parts else None
    if isinstance(node, ast.Name):
        return constants.get(node.id)
    if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Add):
        left = _string_value(node.left, constants)
        right = _string_value(node.right, constants)
        if left is not None and right is not None:
            return left + right
    return None


def _module_string_constants(tree: ast.Module) -> dict[str, str]:
    constants: dict[str, str] = {}
    for node in tree.body:
        if not isinstance(node, ast.Assign) or len(node.targets) != 1:
            continue
        target = node.targets[0]
        if not isinstance(target, ast.Name):
            continue
        value = _string_value(node.value, constants)
        if value is not None:
            constants[target.id] = value
    return constants


def _call_name(func: ast.AST) -> str:
    if isinstance(func, ast.Name):
        return func.id
    if isinstance(func, ast.Attribute):
        return func.attr
    return ''


def _skip_strings(node: ast.AST, constants: dict[str, str]) -> list[str]:
    found: list[str] = []
    for child in ast.walk(node):
        if not isinstance(child, ast.Call):
            continue
        name = _call_name(child.func)
        if name == 'skip' and child.args:
            value = _string_value(child.args[0], constants)
            if value:
                found.append(value)
        if name == 'skipif':
            for keyword in child.keywords:
                if keyword.arg != 'reason':
                    continue
                value = _string_value(keyword.value, constants)
                if value:
                    found.append(value)
    return found


def _mark_names(node: ast.AST) -> set[str]:
    names: set[str] = set()
    if isinstance(node, ast.Attribute) and isinstance(node.value, ast.Attribute):
        if (
            isinstance(node.value.value, ast.Name)
            and node.value.value.id == 'pytest'
            and node.value.attr == 'mark'
        ):
            if node.attr not in {'skip', 'skipif', 'xfail', 'parametrize',
                                 'usefixtures', 'filterwarnings', 'timeout'}:
                names.add(node.attr)
    if isinstance(node, ast.Call):
        names.update(_mark_names(node.func))
    if isinstance(node, (ast.List, ast.Tuple)):
        for element in node.elts:
            names.update(_mark_names(element))
    return names


def _decorator_marks(decorators: list[ast.expr]) -> set[str]:
    found: set[str] = set()
    for decorator in decorators:
        found.update(_mark_names(decorator))
    return found


def _pytestmark(body: list[ast.stmt]) -> set[str]:
    found: set[str] = set()
    for node in body:
        if not isinstance(node, ast.Assign):
            continue
        if not any(
            isinstance(target, ast.Name) and target.id == 'pytestmark'
            for target in node.targets
        ):
            continue
        found.update(_mark_names(node.value))
    return found


def _called_names(func: ast.FunctionDef) -> set[str]:
    names: set[str] = set()
    for node in ast.walk(func):
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name):
            names.add(node.func.id)
    return names


def _is_offscreen_skip(reason: str) -> bool:
    return any(reason.startswith(prefix) or prefix in reason
               for prefix in OFFSCREEN_SKIP_PREFIXES)


def _skips_software(reason: str) -> bool:
    return any(needle in reason for needle in SOFTWARE_SKIP_NEEDLES)


@dataclass(frozen=True)
class Skipper:
    nodeid: str
    path: str
    marks: frozenset[str]
    skip_software: bool


@functools.lru_cache(maxsize=1)
def offscreen_skippers(repo: Path | None = None) -> list[Skipper]:
    """gpu/display/latex tests that skip under the serial offscreen QPA."""
    root = REPO_ROOT if repo is None else repo
    found: list[Skipper] = []
    for path in sorted((root / 'tests').glob('test_*.py')):
        rel = f'tests/{path.name}'
        source = path.read_text(encoding='utf-8')
        tree = ast.parse(source)
        constants = _module_string_constants(tree)
        helpers: dict[str, list[str]] = {}
        for node in tree.body:
            if isinstance(node, ast.FunctionDef) and not node.name.startswith('test_'):
                helpers[node.name] = _skip_strings(node, constants)
        module_marks = _pytestmark(tree.body)

        def consider(func: ast.FunctionDef, prefix: str, extra: set[str]) -> None:
            marks = module_marks | extra | _decorator_marks(func.decorator_list)
            if not (marks & TIER_MARKS):
                return
            reasons = list(_skip_strings(func, constants))
            for decorator in func.decorator_list:
                reasons.extend(_skip_strings(decorator, constants))
            for name in _called_names(func):
                reasons.extend(helpers.get(name, ()))
            if not any(_is_offscreen_skip(reason) for reason in reasons):
                return
            found.append(Skipper(
                nodeid=f'{prefix}{func.name}',
                path=rel,
                marks=frozenset(marks),
                skip_software=any(_skips_software(reason) for reason in reasons),
            ))

        for node in tree.body:
            if isinstance(node, ast.FunctionDef) and node.name.startswith('test_'):
                consider(node, f'{rel}::', set())
            if not isinstance(node, ast.ClassDef):
                continue
            class_marks = _decorator_marks(node.decorator_list) | _pytestmark(
                node.body)
            for func in node.body:
                if isinstance(func, ast.FunctionDef) and func.name.startswith('test_'):
                    consider(func, f'{rel}::{node.name}::', class_marks)
    return found


@dataclass
class LaterStep:
    name: str
    files: set[str] = field(default_factory=set)
    nodeids: set[str] = field(default_factory=set)
    collect_all: bool = False
    marker: str | None = None
    qpa: str = ''
    forces_software: bool = False
    unsets_display: bool = False


def _expand_file_lists(run: str) -> set[str]:
    files: set[str] = set()
    if 'tests.gl_viewport_files' in run:
        from tests.gl_viewport_files import GL_VIEWPORT_FILES, quick_xvfb_files
        if 'GL_VIEWPORT_FILES' in run:
            files.update(GL_VIEWPORT_FILES)
        if 'quick_xvfb_files' in run:
            files.update(quick_xvfb_files())
    if 'tests.occ_display_pins' in run or 'OCC_DISPLAY_FILE' in run:
        from tests.occ_display_pins import OCC_DISPLAY_FILE
        files.add(OCC_DISPLAY_FILE)
    return files


def _targets(words: list[str]) -> tuple[set[str], set[str], bool]:
    files: set[str] = set()
    nodeids: set[str] = set()
    collect_all = False
    for word in words:
        token = word.strip('\'"')
        if token.startswith('tests/') and '::' in token:
            nodeids.add(token)
        elif token in {'tests', 'tests/'}:
            collect_all = True
        elif token.startswith('tests/') and token.endswith('.py'):
            files.add(token)
    return files, nodeids, collect_all


def later_pytest_steps(doc: dict) -> list[LaterStep]:
    """Pytest steps in ``full`` after the serial GPU/display tier, plus
    laptop-display (the #3458 session-GL host moved there)."""
    steps = doc['jobs']['full']['steps']
    serial_at = next(
        index for index, step in enumerate(steps)
        if step.get('name') == SERIAL)
    later: list[LaterStep] = []
    extra = list(doc['jobs'].get('laptop-display', {}).get('steps') or [])
    for step in list(steps[serial_at + 1:]) + extra:
        run = step.get('run') or ''
        invocations = _pytest_invocations(run)
        if not invocations:
            continue
        env = step.get('env') or {}
        files: set[str] = set()
        nodeids: set[str] = set()
        collect_all = False
        markers: list[str] = []
        for words in invocations:
            more_files, more_nodeids, more_all = _targets(words)
            files.update(more_files)
            nodeids.update(more_nodeids)
            collect_all = collect_all or more_all
            marker = _marker_expr(words)
            if marker:
                markers.append(marker)
        files.update(_expand_file_lists(run))
        marker = markers[0] if markers else None
        later.append(LaterStep(
            name=str(step.get('name') or ''),
            files=files,
            nodeids=nodeids,
            collect_all=collect_all,
            marker=marker,
            qpa=str(env.get('QT_QPA_PLATFORM') or ''),
            forces_software=(
                str(env.get('LIBGL_ALWAYS_SOFTWARE')) == '1'
                or env.get('GALLIUM_DRIVER') == 'llvmpipe'
            ),
            unsets_display='unset DISPLAY' in _code_lines(run),
        ))
    return later


def step_collects(step: LaterStep, skipper: Skipper) -> bool:
    if step.marker is not None and not marker_matches(
            step.marker, set(skipper.marks)):
        return False
    if skipper.nodeid in step.nodeids:
        return True
    if any(
        skipper.nodeid == nodeid or skipper.nodeid.startswith(nodeid + '::')
        for nodeid in step.nodeids
    ):
        return True
    if skipper.path in step.files:
        return True
    return step.collect_all


def step_hosts(step: LaterStep, skipper: Skipper) -> bool:
    """True when the later step both collects the node and can run it."""
    if not step_collects(step, skipper):
        return False
    if step.qpa == 'offscreen':
        return False
    if step.qpa != 'xcb':
        return False
    if skipper.skip_software and (step.forces_software or step.unsets_display):
        return False
    return True


def unhosted_skippers(doc: dict, skippers: list[Skipper] | None = None) -> list[str]:
    nodes = skippers if skippers is not None else offscreen_skippers()
    later = later_pytest_steps(doc)
    missing: list[str] = []
    for skipper in nodes:
        if not any(step_hosts(step, skipper) for step in later):
            missing.append(skipper.nodeid)
    return missing


def assert_serial_clears_inherited_display(doc: dict) -> None:
    step = _named(doc, SERIAL)
    env = step.get('env') or {}
    assert env.get('QT_QPA_PLATFORM') == 'offscreen', env
    assert 'DISPLAY' not in env, env
    assert 'XAUTHORITY' not in env, env
    lines = _code_lines(step['run'])
    assert 'unset DISPLAY' in lines, lines
    assert 'unset XAUTHORITY' in lines, lines
    pytest_at = next(
        index for index, line in enumerate(lines) if '-m pytest' in line)
    assert lines.index('unset DISPLAY') < pytest_at
    assert lines.index('unset XAUTHORITY') < pytest_at
    words = _pytest_invocations(step['run'])
    assert words, step['run']
    assert _marker_expr(words[0]) == SERIAL_MARKER


def assert_later_steps_host_offscreen_skippers(doc: dict) -> None:
    skippers = offscreen_skippers()
    ids = {item.nodeid for item in skippers}
    missing_issue = [nodeid for nodeid in ISSUE_3458_NODEIDS if nodeid not in ids]
    assert missing_issue == [], missing_issue
    missing = unhosted_skippers(doc, skippers)
    assert missing == [], missing
    host = _named(doc, HOST)
    env = host.get('env') or {}
    assert env.get('QT_QPA_PLATFORM') == 'xcb', env
    assert env.get('LIBGL_ALWAYS_SOFTWARE') in (None, '', '0')
    assert env.get('GALLIUM_DRIVER') in (None, '')
    assert 'DISPLAY' not in env
    assert 'XAUTHORITY' not in env
    lines = _code_lines(host['run'])
    assert 'unset DISPLAY' not in lines
    assert 'unset XAUTHORITY' not in lines
    assert host.get('timeout-minutes') == 5, host.get('timeout-minutes')
    collected = set()
    invocations = _pytest_invocations(host['run'])
    assert invocations, host['run']
    for words in invocations:
        files, nodeids, _collect_all = _targets(words)
        collected.update(nodeids)
        collected.update(files)
        assert '-v' in words, words
    for nodeid in ISSUE_3458_NODEIDS:
        assert nodeid in collected, (nodeid, sorted(collected))
    # Pytest exit 0 on all-skip is #3458 again. --check-log must be a
    # real command (not a comment) and must run after pytest.
    pytest_at = next(
        index for index, line in enumerate(lines) if '-m pytest' in line)
    check_at = next(
        index for index, line in enumerate(lines)
        if 'tests.test_hardware_full_serial_display' in line
        and '--check-log' in line)
    assert check_at > pytest_at, lines


def assert_serial_display_isolation(doc: dict) -> None:
    assert_serial_clears_inherited_display(doc)
    assert_later_steps_host_offscreen_skippers(doc)


def test_marker_expression_parser_handles_the_workflow_filters():
    assert marker_matches('gpu or display or latex', {'gpu'})
    assert marker_matches('display and not occ and not gpu', {'display'})
    assert not marker_matches(
        'display and not occ and not gpu', {'display', 'gpu'})
    assert marker_matches('display and occ', {'display', 'occ'})
    assert not marker_matches('display and occ', {'display'})


def test_the_four_issue_tests_are_offscreen_skippers():
    ids = {item.nodeid for item in offscreen_skippers()}
    assert set(ISSUE_3458_NODEIDS) <= ids
    blade = next(
        item for item in offscreen_skippers()
        if item.nodeid == ISSUE_3458_NODEIDS[0])
    assert blade.skip_software
    assert 'gpu' in blade.marks and 'display' in blade.marks


def test_serial_step_unsets_display_and_xauthority():
    assert_serial_clears_inherited_display(_load())


def test_later_steps_collect_every_offscreen_gpu_display_skipper():
    assert_later_steps_host_offscreen_skippers(_load())


def test_current_main_serial_step_fails_the_pins():
    """The two bugs as they sit on main: inherited :1, four unhosted."""
    doc = _load()
    serial = _named(doc, SERIAL)
    serial['run'] = serial['run'].replace('unset DISPLAY\n', '')
    serial['run'] = serial['run'].replace('unset XAUTHORITY\n', '')
    try:
        assert_serial_clears_inherited_display(doc)
    except AssertionError:
        pass
    else:
        raise AssertionError('main-like serial step (no unset) survived')

    trial = _load()
    trial['jobs']['laptop-display']['steps'] = [
        step for step in trial['jobs']['laptop-display']['steps']
        if step.get('name') != HOST
    ]
    missing = unhosted_skippers(trial)
    assert set(ISSUE_3458_NODEIDS) <= set(missing), missing


def test_each_serial_display_mutant_fails_the_pin():
    doc = _load()

    def dies(mutate) -> None:
        trial = copy.deepcopy(doc)
        mutate(trial)
        try:
            assert_serial_display_isolation(trial)
        except (AssertionError, KeyError, StopIteration):
            return
        raise AssertionError('mutant survived')

    def serial(trial):
        return _named(trial, SERIAL)

    def host(trial):
        return _named(trial, HOST)

    dies(lambda trial: serial(trial).__setitem__(
        'run', serial(trial)['run'].replace('unset DISPLAY\n', '')))
    dies(lambda trial: serial(trial).__setitem__(
        'run', serial(trial)['run'].replace('unset XAUTHORITY\n', '')))
    dies(lambda trial: serial(trial)['env'].__setitem__('DISPLAY', ':1'))
    dies(lambda trial: serial(trial)['env'].__setitem__(
        'XAUTHORITY', '/run/user/1000/gdm/Xauthority'))
    dies(lambda trial: serial(trial)['env'].__setitem__(
        'QT_QPA_PLATFORM', 'xcb'))
    dies(lambda trial: trial['jobs']['laptop-display']['steps'].__setitem__(
        trial['jobs']['laptop-display']['steps'].index(host(trial)),
        {**host(trial), 'name': 'gone'}))
    dies(lambda trial: host(trial)['env'].__setitem__(
        'QT_QPA_PLATFORM', 'offscreen'))
    dies(lambda trial: host(trial)['env'].__setitem__(
        'LIBGL_ALWAYS_SOFTWARE', '1'))
    dies(lambda trial: host(trial)['env'].__setitem__(
        'GALLIUM_DRIVER', 'llvmpipe'))
    dies(lambda trial: host(trial).__setitem__(
        'run', host(trial)['run'] + '\nunset DISPLAY\n'))
    dies(lambda trial: host(trial).__setitem__(
        'run', host(trial)['run'].replace(ISSUE_3458_NODEIDS[0], '', 1)))
    dies(lambda trial: host(trial).__setitem__(
        'run', host(trial)['run'].replace(ISSUE_3458_NODEIDS[1], '', 1)))
    dies(lambda trial: host(trial).__setitem__('timeout-minutes', 4))
    dies(lambda trial: host(trial).__setitem__(
        'run', host(trial)['run'].replace(' --check-log', '')))
    dies(lambda trial: host(trial).__setitem__(
        'run', host(trial)['run'].replace(
            'tests.test_hardware_full_serial_display',
            'tests.missing_pins')))
    dies(lambda trial: host(trial).__setitem__(
        'run', host(trial)['run'].replace(' -v ', ' ')))


def test_check_log_requires_four_passed_and_rejects_a_skip():
    lines = [f'{nodeid} PASSED' for nodeid in ISSUE_3458_NODEIDS]
    assert check_offscreen_skip_gl_log('\n'.join(lines)) == []
    skipped = lines.copy()
    skipped[0] = skipped[0].replace('PASSED', 'SKIPPED')
    problems = check_offscreen_skip_gl_log('\n'.join(skipped))
    assert ISSUE_3458_NODEIDS[0] + ' SKIPPED' in problems
    missing = '\n'.join(lines[1:])
    assert any(
        'did not PASS' in item
        for item in check_offscreen_skip_gl_log(missing))
    all_skip = '\n'.join(
        f'{nodeid} SKIPPED' for nodeid in ISSUE_3458_NODEIDS)
    problems = check_offscreen_skip_gl_log(all_skip)
    assert len(problems) == 4
    assert all(item.endswith(' SKIPPED') for item in problems)


def test_check_log_cli_fails_when_all_four_skip(tmp_path):
    log = tmp_path / 'offscreen-skip-gl.log'
    log.write_text(
        '\n'.join(f'{nodeid} SKIPPED' for nodeid in ISSUE_3458_NODEIDS),
        encoding='utf-8')
    assert main(['--check-log', str(log)]) == 1
    log.write_text(
        '\n'.join(f'{nodeid} PASSED' for nodeid in ISSUE_3458_NODEIDS),
        encoding='utf-8')
    assert main(['--check-log', str(log)]) == 0


if __name__ == '__main__':
    raise SystemExit(main())
