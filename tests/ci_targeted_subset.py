"""
tests/ci_targeted_subset.py
===========================
The explicit file list for ci.yml's ``targeted`` job.

``hardware.yml`` ``quick`` only starts when a pull request touches its
path allowlist (``kenforma/**``, ``tests/**``, ``examples/**``,
``drawings/**``, ``scripts/**``, ``skills/**``, ``setup.py``,
``pytest.ini``, ``ruff.toml``, ``kenforma.toml``, ``ci/**``,
``.github/workflows/hardware.yml``). A pull request that touches only
``docs/**``, root markdown, ``.github/**`` other than ``hardware.yml``,
``.gitleaksignore``, ``fem/``, ``spikes/`` and so on runs no tests
there. This list is the tests that read those paths, so the laptop
still executes them.

Why a constant of files, not a ``targeted`` marker
--------------------------------------------------
The outside read is usually the point of the module (a docs pin, a
workflow pin, a license pin). A marker would have to be repeated on
every such test, including the hundreds of doc pins inside
``tests/test_gl_render_benchmark.py``, and would drift the first time
someone added a pin and forgot the mark. One tuple, checked against a
scan of the tree, cannot drift quietly. The scan is the definition of
"reads a non-allowlisted path"; the tuple is what the workflow runs.

How the scan finds them
-----------------------
An AST walk of ``tests/test_*.py`` (not a grep for the letters
``docs/``, which misses ``REPO / 'docs' / ...`` and hits comments).
A read is ``read_text`` / ``read_bytes`` / ``Path.open`` / builtin
``open``, ``importlib.util.spec_from_file_location`` (the audit spike
and the FEM mesh generators are loaded that way), or a local helper
whose body does those (``_text``, ``_repo_text``). A ``Path.rglob`` or
``Path.glob`` counts too, including one whose receiver is built in a
loop over directory-name literals (``for directory in ('docs', ...):
base.rglob('*')``). A module-level helper that reads a string
argument does too: ``helper('README.md')`` when ``helper`` joins that
argument onto a path and calls ``read_text``. ``os.walk`` is not
modeled. The path is resolved through ``Path(__file__)``
parents, ``/`` joins, assignments, and one level of imported path
factories (``first_hour_paths``, ``hour_path_paths``) by parsing the
module they live in — the path strings are in
``kenforma/ui/first_hour.py``, not in the test.

A path is outside the allowlist when ``tests.test_hardware_path_filter.collects``
is false. That is the same glob as ``hardware.yml``, so
``.github/workflows/hardware.yml`` does not by itself put a test on
this list (``tests/test_coverage_ownership_map.py`` only reads that
file). ``ci.yml`` does.

Not on the list from this scan: ``tests/test_repo_path_length.py`` and
``tests/test_repo_file_size.py``. They enumerate the git index; they
do not open a named outside file. ``ci.yml`` already runs them as
stdlib steps on every pull request. Docstring mentions and assertion
substrings (``'docs/STATUS.md' not in text``) are not reads.

No ``.gitleaksignore`` reader and no ``docs/team-plan.md`` or
``docs/backlog.md`` reader turned up. ``tests/test_hardware_path_filter.py``
names ``.gitleaksignore`` as a path that must not wake ``hardware.yml``;
it does not open the file. ``docs/team-plan.md`` is cited in comments
(``tests/test_f811_graduation.py``). Searched 2026-09-26.

``tests/test_repo_path_length.py`` is not repeated here. The secret-scan
job runs it with system ``python3``.

Node-level exclusions
---------------------
The list is change-independent: ``ci.yml`` runs every file on it for
every ready pull request, docs-only ones included, because the job has
no ``paths`` filter and never looks at the diff. A file lands on the
list whole, for its outside reads. ``TARGETED_DESELECT`` takes single
node ids back out of those files, and ``targeted_pytest_args`` is what
the workflow hands pytest: the files, then one ``--deselect`` per node.
It is for a test that fails on runner load and that ``hardware.yml``
already runs. The test itself is not marked, skipped or xfailed, and
``hardware.yml`` is untouched, so its tiers still collect the node.
"""

from __future__ import annotations

import ast
from pathlib import Path

from tests.test_hardware_path_filter import collects


REPO_ROOT = Path(__file__).resolve().parent.parent

#: What ``ci.yml`` runs. Every file the scan reports is here. Extras
#: would be hash pins and goldens that already run on code PRs; none
#: are included — the outside-read files are the budget.
TARGETED_SUBSET: tuple[str, ...] = (
    'tests/test_agents_md.py',
    'tests/test_audit_face_binding.py',
    'tests/test_cadfs_fillet.py',
    'tests/test_check_skip_tokens.py',
    'tests/test_checkpoint_tier.py',
    'tests/test_ci_concurrency.py',
    'tests/test_ci_targeted_subset.py',
    'tests/test_ci_triggers.py',
    'tests/test_classify_worker_crash.py',
    'tests/test_d1_doc_matches_the_tree.py',
    'tests/test_disk_cache.py',
    'tests/test_docs_relative_md_links.py',
    'tests/test_drawing_professional_rubric.py',
    'tests/test_drawing_title_block_fit.py',
    'tests/test_fem_lifting_eye_smoke.py',
    'tests/test_fem_linear_static.py',
    'tests/test_fem_pipe_expansion_loop_smoke.py',
    'tests/test_fem_study_mesh.py',
    'tests/test_first_hour_path.py',
    'tests/test_format_spec_v01.py',
    'tests/test_gitleaks_allowlist.py',
    'tests/test_gl_render_benchmark.py',
    'tests/test_gl_sdf_bool_cull.py',
    'tests/test_gpu_orbit_sweep.py',
    'tests/test_hardware_install_isolation.py',
    'tests/test_hardware_manifest.py',
    'tests/test_hardware_occ_env.py',
    'tests/test_hardware_path_filter.py',
    'tests/test_hour_path.py',
    'tests/test_how_the_kernel_works.py',
    'tests/test_licence_map.py',
    'tests/test_license_dco.py',
    'tests/test_micro_turbojet_docs.py',
    'tests/test_occ_gate_watchdog.py',
    'tests/test_occ_gate_workflow.py',
    'tests/test_parity_rescore_v12.py',
    'tests/test_parity_rescore_v13.py',
    'tests/test_parity_rescore_v14.py',
    'tests/test_parity_rescore_v15.py',
    'tests/test_parity_rescore_v16.py',
    'tests/test_parity_rescore_v17.py',
    'tests/test_parity_rescore_v18.py',
    'tests/test_parity_rescore_v19.py',
    'tests/test_pid_ci.py',
    'tests/test_pr_tier.py',
    'tests/test_primary_chrome.py',
    'tests/test_probe_workflow.py',
    'tests/test_profile_castle_build.py',
    'tests/test_quarantine_marker.py',
    'tests/test_real_part_benchmarks.py',
    'tests/test_release_tier.py',
    'tests/test_render_benchmark_workflow.py',
    'tests/test_render_examples_workflow.py',
    'tests/test_runner_labels.py',
    'tests/test_shortcut_sheet.py',
    'tests/test_sketch_point_arguments.py',
    'tests/test_starter_examples_check_clean.py',
    'tests/test_step_face_names.py',
    'tests/test_ui_code_editor_pane.py',
    'tests/test_ui_drawing_context.py',
    'tests/test_ui_mainwindow.py',
    'tests/test_unspecified_encoding.py',
    'tests/test_v040_dx_and_mcp_catalog.py',
    'tests/test_vent_release_notes.py',
    'tests/test_visit_exodus_smoke.py',
    'tests/test_w18_onboarding_docs_smoke.py',
    'tests/test_w20_public_dist_audit.py',
    'tests/test_w49_cybercar_ai_showcase.py',
    'tests/test_wc_installer_scripts.py',
)

#: Node ids that ``ci.yml`` deselects from files on ``TARGETED_SUBSET``.
#: Each one fails on runner load, not on a change, and each still
#: collects in ``hardware.yml``: quick's pure-Python tier and full's
#: pure+occ tier select it by marker expression and deselect nothing.
#: The node is marked ``timing``: quick on the T4
#: (``KF_RUNNER_KIND=cloud-gpu``) skips it with a reason. Laptop
#: quick also runs ``-n 8``, so ``PYTEST_XDIST_WORKER`` is set and
#: both CPU-ratio tests are collected then SKIPPED. Only
#: laptop-display's isolated serial step runs them; that job is
#: ``workflow_dispatch`` only (Andrew 2026-11-21), so no PR-tier
#: job runs these pins.
#: ``tests/test_ci_targeted_subset.py`` pins both halves. The rest of
#: each file (the doc pins the file is listed for) still runs here.
#:
#: ``TestTheScaleSuite::test_one_thousand_brackets_report_cpu_times``
#: (the GPU seat's file; QA owns only this harness) asserts
#: ``refit_ms < compile_ms`` and ``refit_ms < bvh_build_ms``. Those are
#: wall-clock readings from one run compared with each other, so load
#: on the shared cpu runners under ``-n 4`` closes the gap. #2700's ci
#: run 36291789525 (docs-only) read refit 46.8 ms against bvh 45.4 ms
#: and went red. It failed 6 of 129 targeted runs on 2026-09-26/27,
#: all on kf-runner-cpu-2 or aduggleby-cpu-2.
#: ``test_a_threefold_refit_still_fails_the_cpu_budget`` is the same
#: harness: a 3× refit must miss that budget. On run 36347739171 the
#: threefold samples stayed inside it, so the expected AssertionError
#: did not fire. hw full 38990830226 DID NOT RAISE again (~1.44×
#: quiet headroom under ``-n 8``). Only full's isolated serial step
#: runs both (trade-off: PR hardware quick skips them).
TARGETED_DESELECT: tuple[str, ...] = (
    # Fresh venv plus the doc's `pip install -e '.[dev]'`. hardware.yml
    # quick still runs it (no occ/gpu/display/latex marker). This job
    # deselects that node.
    'tests/test_agents_md.py::test_agents_md_install_lines',
    'tests/test_gl_render_benchmark.py::TestTheScaleSuite::'
    'test_a_threefold_refit_still_fails_the_cpu_budget',
    'tests/test_gl_render_benchmark.py::TestTheScaleSuite::'
    'test_one_thousand_brackets_report_cpu_times',
)


def targeted_pytest_args() -> tuple[str, ...]:
    """The pytest arguments ``ci.yml``'s targeted job runs, one per line.

    The files on ``TARGETED_SUBSET``, then ``--deselect=<node id>`` for
    each ``TARGETED_DESELECT`` entry. Empty when ``TARGETED_SUBSET`` is
    empty, so the workflow's empty-list guard still refuses: a
    ``--deselect`` with no file would let pytest collect all of
    ``tests/``.
    """
    if not TARGETED_SUBSET:
        return ()
    return TARGETED_SUBSET + tuple(
        f'--deselect={node}' for node in TARGETED_DESELECT
    )


class _Unk:
    def __bool__(self) -> bool:
        return False


UNK = _Unk()


class Rel:
    """A repo-relative path. Truthy even at the repo root: a Path is."""

    __slots__ = ('parts',)

    def __init__(self, parts: tuple[str, ...]):
        self.parts = parts

    def __bool__(self) -> bool:
        return True

    def __repr__(self) -> str:
        return '/'.join(self.parts) or '.'


def _split_rel(text: str) -> Rel | _Unk:
    if not text or text.startswith('/') or text.startswith('\\'):
        return UNK
    # Prose and HTML are not paths. A real relative path in this tree
    # has no whitespace.
    if any(ch.isspace() for ch in text):
        return UNK
    parts: list[str] = []
    for piece in text.split('/'):
        if piece in ('', '.'):
            continue
        if piece == '..':
            if parts:
                parts.pop()
            continue
        parts.append(piece)
    return Rel(tuple(parts))


def _join(left: object, right: object) -> object:
    if not isinstance(left, Rel) or not isinstance(right, Rel):
        return UNK
    parts = list(left.parts)
    for piece in right.parts:
        if piece == '..':
            if parts:
                parts.pop()
        elif piece not in ('', '.'):
            parts.append(piece)
    return Rel(tuple(parts))


def _parent(rel: Rel) -> Rel:
    if not rel.parts:
        return rel
    return Rel(rel.parts[:-1])


def _parents_index(rel: Rel, index: int) -> Rel:
    drop = index + 1
    if drop >= len(rel.parts):
        return Rel(())
    return Rel(rel.parts[:-drop])


def _const_int(node: ast.AST) -> int | None:
    if isinstance(node, ast.Constant) and isinstance(node.value, int):
        return node.value
    return None


def _const_key(node: ast.AST) -> object:
    if isinstance(node, ast.Constant):
        return node.value
    return UNK


class _Mod:
    __slots__ = ('constants', 'functions', 'imports')

    def __init__(self) -> None:
        self.constants: dict[str, object] = {}
        self.functions: dict[str, ast.FunctionDef] = {}
        self.imports: dict[str, tuple[str, str]] = {}


_MODS: dict[str, _Mod] = {}


def _module_file(repo: Path, dotted_or_path: str) -> Path | None:
    if dotted_or_path.endswith('.py'):
        candidate = repo / dotted_or_path
    else:
        candidate = repo / (dotted_or_path.replace('.', '/') + '.py')
    if candidate.is_file():
        return candidate
    return None


def _load_mod(repo: Path, rel_py: str) -> _Mod:
    cached = _MODS.get(rel_py)
    if cached is not None:
        return cached
    mod = _Mod()
    _MODS[rel_py] = mod
    path = repo / rel_py
    if not path.is_file():
        return mod
    try:
        tree = ast.parse(path.read_text(encoding='utf-8'))
    except (OSError, SyntaxError):
        return mod
    for stmt in tree.body:
        if isinstance(stmt, ast.ImportFrom) and stmt.module:
            src = _module_file(repo, stmt.module)
            if src is None:
                continue
            src_rel = src.relative_to(repo).as_posix()
            for alias in stmt.names:
                local = alias.asname or alias.name
                mod.imports[local] = (src_rel, alias.name)
        elif isinstance(stmt, ast.FunctionDef):
            mod.functions[stmt.name] = stmt
        elif isinstance(stmt, ast.Assign):
            val = _eval(stmt.value, mod.constants, mod.imports, repo, None)
            for target in stmt.targets:
                if isinstance(target, ast.Name) and isinstance(val, Rel):
                    mod.constants[target.id] = val
        elif (
            isinstance(stmt, ast.AnnAssign)
            and isinstance(stmt.target, ast.Name)
            and stmt.value is not None
        ):
            val = _eval(stmt.value, mod.constants, mod.imports, repo, None)
            if isinstance(val, Rel):
                mod.constants[stmt.target.id] = val
    return mod


def _call_func(
    repo: Path,
    rel_py: str,
    func_name: str,
    args: list[object],
    depth: int,
) -> object:
    if depth > 4:
        return UNK
    mod = _load_mod(repo, rel_py)
    func = mod.functions.get(func_name)
    if func is None or len(func.body) > 40:
        return UNK
    local: dict[str, object] = dict(mod.constants)
    positional = func.args.args
    defaults = list(func.args.defaults)
    pad = len(positional) - len(defaults)
    for index, arg in enumerate(positional):
        if index < len(args):
            local[arg.arg] = args[index]
        elif index >= pad:
            local[arg.arg] = _eval(
                defaults[index - pad], local, mod.imports, repo, None, depth,
            )
        else:
            local[arg.arg] = None
    for stmt in func.body:
        if isinstance(stmt, ast.Return):
            value = None if stmt.value is None else _eval(
                stmt.value, local, mod.imports, repo, None, depth,
            )
            if isinstance(value, dict):
                return dict(value)
            return value
        if isinstance(stmt, ast.Assign):
            value = _eval(stmt.value, local, mod.imports, repo, None, depth)
            if isinstance(value, dict):
                value = dict(value)
            for target in stmt.targets:
                if isinstance(target, ast.Name):
                    local[target.id] = value
                elif (
                    isinstance(target, ast.Subscript)
                    and isinstance(target.value, ast.Name)
                    and isinstance(local.get(target.value.id), dict)
                ):
                    key = _const_key(target.slice)
                    if key is not UNK:
                        local[target.value.id][key] = value  # type: ignore[index]
        elif isinstance(stmt, ast.AnnAssign) and isinstance(stmt.target, ast.Name):
            if stmt.value is not None:
                local[stmt.target.id] = _eval(
                    stmt.value, local, mod.imports, repo, None, depth,
                )
        elif isinstance(stmt, (ast.If, ast.Expr)):
            continue
        else:
            return UNK
    return UNK


def _eval(
    node: ast.AST | None,
    env: dict[str, object],
    imports: dict[str, tuple[str, str]],
    repo: Path,
    this_file: Rel | None,
    depth: int = 0,
) -> object:
    if node is None:
        return UNK
    if isinstance(node, ast.Constant):
        if isinstance(node.value, str):
            return _split_rel(node.value)
        if node.value is None:
            return None
        return UNK
    if isinstance(node, ast.Name):
        if node.id == '__file__' and this_file is not None:
            return this_file
        if node.id in env:
            return env[node.id]
        imported = imports.get(node.id)
        if imported is not None:
            mod = _load_mod(repo, imported[0])
            if imported[1] in mod.constants:
                return mod.constants[imported[1]]
        return UNK
    if isinstance(node, ast.Attribute) and node.attr == 'parent':
        base = _eval(node.value, env, imports, repo, this_file, depth)
        if isinstance(base, Rel):
            return _parent(base)
        return UNK
    if isinstance(node, ast.Subscript):
        value = node.value
        if isinstance(value, ast.Attribute) and value.attr == 'parents':
            base = _eval(value.value, env, imports, repo, this_file, depth)
            index = _const_int(node.slice)
            if isinstance(base, Rel) and index is not None:
                return _parents_index(base, index)
            return UNK
        base = _eval(value, env, imports, repo, this_file, depth)
        key = _const_key(node.slice)
        if isinstance(base, dict) and key in base:
            return base[key]
        return UNK
    if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Div):
        return _join(
            _eval(node.left, env, imports, repo, this_file, depth),
            _eval(node.right, env, imports, repo, this_file, depth),
        )
    if isinstance(node, ast.BoolOp) and isinstance(node.op, ast.Or):
        last: object = UNK
        for value in node.values:
            last = _eval(value, env, imports, repo, this_file, depth)
            if last is UNK:
                return UNK
            if last:
                return last
        return last
    if isinstance(node, (ast.Tuple, ast.List)):
        return [
            _eval(elt, env, imports, repo, this_file, depth) for elt in node.elts
        ]
    if isinstance(node, ast.Dict):
        out: dict[object, object] = {}
        for key_node, value_node in zip(node.keys, node.values):
            if key_node is None:
                return UNK
            key = _const_key(key_node)
            if key is UNK:
                return UNK
            out[key] = _eval(value_node, env, imports, repo, this_file, depth)
        return out
    if isinstance(node, ast.Call):
        return _eval_call(node, env, imports, repo, this_file, depth)
    return UNK


def _eval_call(
    node: ast.Call,
    env: dict[str, object],
    imports: dict[str, tuple[str, str]],
    repo: Path,
    this_file: Rel | None,
    depth: int,
) -> object:
    func = node.func
    if isinstance(func, ast.Attribute) and func.attr in {
        'resolve', 'absolute', 'expanduser',
    }:
        return _eval(func.value, env, imports, repo, this_file, depth)
    if isinstance(func, ast.Attribute) and func.attr == 'joinpath':
        acc = _eval(func.value, env, imports, repo, this_file, depth)
        for arg in node.args:
            acc = _join(acc, _eval(arg, env, imports, repo, this_file, depth))
        return acc
    if isinstance(func, ast.Name) and func.id == 'Path':
        if node.args and isinstance(node.args[0], ast.Name) and node.args[0].id == '__file__':
            return this_file if this_file is not None else UNK
        if node.args:
            return _eval(node.args[0], env, imports, repo, this_file, depth)
        return UNK
    if isinstance(func, ast.Name) and func.id in {'repo_root'}:
        return Rel(())
    if isinstance(func, ast.Name) and func.id in imports:
        rel_py, orig = imports[func.id]
        if orig == 'repo_root':
            return Rel(())
        args = [
            _eval(arg, env, imports, repo, this_file, depth) for arg in node.args
        ]
        return _call_func(repo, rel_py, orig, args, depth + 1)
    if isinstance(func, ast.Name):
        # A factory defined in the same module being interpreted.
        # ``env`` here is the function local, which does not hold functions.
        return UNK
    return UNK


def _reader_params(func: ast.FunctionDef) -> set[str]:
    params = {arg.arg for arg in func.args.args}
    found: set[str] = set()
    for node in ast.walk(func):
        if not isinstance(node, ast.Call) or not isinstance(node.func, ast.Attribute):
            continue
        if node.func.attr not in {'read_text', 'read_bytes', 'open'}:
            continue
        if isinstance(node.func.value, ast.Name) and node.func.value.id in params:
            found.add(node.func.value.id)
    return found | _string_path_params(func)


def _string_path_params(func: ast.FunctionDef) -> set[str]:
    """Parameters whose value is joined into a path that is then read.

    ``def helper(rel): return (ROOT / rel).read_text()`` then
    ``helper('README.md')`` is a read of that string. ``os.walk`` is
    not this pattern and is not detected.
    """
    params = {arg.arg for arg in func.args.args}
    origin: dict[str, set[str]] = {name: {name} for name in params}

    def origins_of(node: ast.AST) -> set[str]:
        found: set[str] = set()
        for name in ast.walk(node):
            if isinstance(name, ast.Name) and name.id in origin:
                found.update(origin[name.id])
        return found

    reads: set[str] = set()

    def consider(node: ast.AST | None) -> None:
        if node is None:
            return
        if (
            isinstance(node, ast.Call)
            and isinstance(node.func, ast.Attribute)
            and node.func.attr in {'read_text', 'read_bytes', 'open'}
        ):
            reads.update(origins_of(node.func.value))
        elif (
            isinstance(node, ast.Call)
            and isinstance(node.func, ast.Name)
            and node.func.id == 'open'
            and node.args
        ):
            reads.update(origins_of(node.args[0]))

    for stmt in func.body:
        if (
            isinstance(stmt, ast.Assign)
            and len(stmt.targets) == 1
            and isinstance(stmt.targets[0], ast.Name)
        ):
            origin[stmt.targets[0].id] = origins_of(stmt.value)
            consider(stmt.value)
        elif (
            isinstance(stmt, ast.AnnAssign)
            and isinstance(stmt.target, ast.Name)
            and stmt.value is not None
        ):
            origin[stmt.target.id] = origins_of(stmt.value)
            consider(stmt.value)
        elif isinstance(stmt, ast.Return):
            consider(stmt.value)
        elif isinstance(stmt, ast.Expr):
            consider(stmt.value)
        else:
            for sub in ast.walk(stmt):
                consider(sub)
    return reads


def _is_root_joinpath_reader(func: ast.FunctionDef) -> bool:
    has_joinpath = False
    has_read = False
    has_file = False
    for node in ast.walk(func):
        if isinstance(node, ast.Attribute) and node.attr == 'joinpath':
            has_joinpath = True
        if isinstance(node, ast.Name) and node.id == '__file__':
            has_file = True
        if (
            isinstance(node, ast.Call)
            and isinstance(node.func, ast.Attribute)
            and node.func.attr in {'read_text', 'read_bytes'}
        ):
            has_read = True
    return has_joinpath and has_read and has_file


def _outside_walk_hit(rel: Rel) -> str | None:
    """A path under ``rel`` that ``hardware.yml`` quick does not collect.

    ``rel`` is the receiver of ``Path.glob`` / ``Path.rglob``. A walk of
    ``examples`` stays on the allowlist; a walk of ``docs`` does not.
    The repo root does not either: it contains ``README.md``.
    """
    sample = 'README.md' if not rel.parts else '/'.join(rel.parts + ('_walk',))
    if collects(sample):
        return None
    return sample


def _looks_like_repo_file(rel: Rel) -> bool:
    """A helper argument worth treating as a repo path.

    Short tokens (``'a'``, ``'.dxf'``, ``'tapped_flange'``) are not.
    ``README.md`` and ``docs/...`` are. ``os.walk`` never comes through
    here.
    """
    text = '/'.join(rel.parts)
    if text in {
        'README.md', 'ROADMAP.md', 'CONTRIBUTING.md', 'LICENSE',
        'LICENSE.kernel', 'LICENSE.desktop', 'DCO.txt',
    }:
        return True
    if text.startswith('.'):
        return False
    if '/' in text:
        return True
    return text.endswith(('.md', '.txt', '.toml', '.yml', '.yaml'))


def _record(value: object, hits: set[str]) -> None:
    if not isinstance(value, Rel) or not value.parts:
        return
    rel = '/'.join(value.parts)
    if not collects(rel):
        hits.add(rel)


def _bind_assign(
    stmt: ast.Assign | ast.AnnAssign,
    env: dict[str, object],
    imports: dict[str, tuple[str, str]],
    repo: Path,
    this_file: Rel,
) -> None:
    value_node = stmt.value
    if value_node is None:
        return
    value = _eval(value_node, env, imports, repo, this_file)
    if isinstance(value, dict):
        value = dict(value)
    targets: list[ast.AST]
    if isinstance(stmt, ast.Assign):
        targets = list(stmt.targets)
    else:
        targets = [stmt.target]
    for target in targets:
        if isinstance(target, ast.Name):
            env[target.id] = value


def _note_calls(
    node: ast.AST,
    env: dict[str, object],
    imports: dict[str, tuple[str, str]],
    repo: Path,
    this_file: Rel,
    readers: dict[str, tuple[list[str], set[str]]],
    root_helpers: set[str],
    hits: set[str],
) -> None:
    for sub in ast.walk(node):
        if not isinstance(sub, ast.Call):
            continue
        func = sub.func
        if isinstance(func, ast.Attribute) and func.attr in {
            'read_text', 'read_bytes', 'open',
        }:
            _record(_eval(func.value, env, imports, repo, this_file), hits)
        elif isinstance(func, ast.Name) and func.id == 'open' and sub.args:
            _record(_eval(sub.args[0], env, imports, repo, this_file), hits)
        elif isinstance(func, ast.Attribute) and func.attr == 'spec_from_file_location':
            if len(sub.args) >= 2:
                _record(_eval(sub.args[1], env, imports, repo, this_file), hits)
        elif isinstance(func, ast.Attribute) and func.attr in {'rglob', 'glob'}:
            base = _eval(func.value, env, imports, repo, this_file)
            if isinstance(base, Rel):
                hit = _outside_walk_hit(base)
                if hit is not None:
                    hits.add(hit)
        elif isinstance(func, ast.Name) and func.id in root_helpers:
            acc: object = Rel(())
            for arg in sub.args:
                acc = _join(acc, _eval(arg, env, imports, repo, this_file))
            _record(acc, hits)
        elif isinstance(func, ast.Name) and func.id in readers:
            order, read = readers[func.id]
            for index, name in enumerate(order):
                if name not in read or index >= len(sub.args):
                    continue
                value = _eval(sub.args[index], env, imports, repo, this_file)
                if isinstance(value, Rel) and not _looks_like_repo_file(value):
                    continue
                _record(value, hits)


def _walk_block(
    body: list[ast.stmt],
    env: dict[str, object],
    imports: dict[str, tuple[str, str]],
    repo: Path,
    this_file: Rel,
    readers: dict[str, tuple[list[str], set[str]]],
    root_helpers: set[str],
    hits: set[str],
) -> None:
    for stmt in body:
        if isinstance(stmt, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            _walk_block(
                stmt.body, dict(env), imports, repo, this_file,
                readers, root_helpers, hits,
            )
            continue
        if isinstance(stmt, ast.If):
            _note_calls(
                stmt.test, env, imports, repo, this_file,
                readers, root_helpers, hits,
            )
            _walk_block(
                stmt.body, dict(env), imports, repo, this_file,
                readers, root_helpers, hits,
            )
            _walk_block(
                stmt.orelse, dict(env), imports, repo, this_file,
                readers, root_helpers, hits,
            )
            continue
        if isinstance(stmt, ast.For):
            iterable = _eval(stmt.iter, env, imports, repo, this_file)
            if (
                isinstance(stmt.target, ast.Name)
                and isinstance(iterable, list)
                and iterable
                and all(isinstance(item, Rel) for item in iterable)
            ):
                for item in iterable:
                    loop_env = dict(env)
                    loop_env[stmt.target.id] = item
                    _note_calls(
                        stmt.iter, loop_env, imports, repo, this_file,
                        readers, root_helpers, hits,
                    )
                    _walk_block(
                        stmt.body, loop_env, imports, repo, this_file,
                        readers, root_helpers, hits,
                    )
            else:
                _note_calls(
                    stmt.iter, env, imports, repo, this_file,
                    readers, root_helpers, hits,
                )
                _walk_block(
                    stmt.body, dict(env), imports, repo, this_file,
                    readers, root_helpers, hits,
                )
            continue
        if isinstance(stmt, ast.While):
            _walk_block(
                stmt.body, dict(env), imports, repo, this_file,
                readers, root_helpers, hits,
            )
            continue
        if isinstance(stmt, ast.Try):
            for part in (stmt.body, stmt.orelse, stmt.finalbody):
                _walk_block(
                    part, dict(env), imports, repo, this_file,
                    readers, root_helpers, hits,
                )
            for handler in stmt.handlers:
                _walk_block(
                    handler.body, dict(env), imports, repo, this_file,
                    readers, root_helpers, hits,
                )
            continue
        if isinstance(stmt, ast.With):
            for item in stmt.items:
                _note_calls(
                    item.context_expr, env, imports, repo, this_file,
                    readers, root_helpers, hits,
                )
            _walk_block(
                stmt.body, dict(env), imports, repo, this_file,
                readers, root_helpers, hits,
            )
            continue
        if isinstance(stmt, (ast.Assign, ast.AnnAssign)):
            if isinstance(stmt, ast.AnnAssign) and not isinstance(stmt.target, ast.Name):
                if stmt.value is not None:
                    _note_calls(
                        stmt.value, env, imports, repo, this_file,
                        readers, root_helpers, hits,
                    )
                continue
            _bind_assign(stmt, env, imports, repo, this_file)
            if stmt.value is not None:
                _note_calls(
                    stmt.value, env, imports, repo, this_file,
                    readers, root_helpers, hits,
                )
            continue
        _note_calls(
            stmt, env, imports, repo, this_file, readers, root_helpers, hits,
        )


def scan_source(repo: Path, rel: str, source: str) -> set[str]:
    """Outside-allowlist paths read by the module source at ``rel``.

    ``rel`` is repo-relative (``tests/test_synthetic.py``) so
    ``Path(__file__)`` resolves the same way as a real test file.
    """
    try:
        tree = ast.parse(source)
    except SyntaxError:
        return set()
    this_file = Rel(tuple(rel.split('/')))
    imports: dict[str, tuple[str, str]] = {}
    env: dict[str, object] = {}
    readers: dict[str, tuple[list[str], set[str]]] = {}
    root_helpers: set[str] = set()
    for stmt in tree.body:
        if isinstance(stmt, ast.ImportFrom) and stmt.module:
            src = _module_file(repo, stmt.module)
            if src is None:
                continue
            src_rel = src.relative_to(repo).as_posix()
            for alias in stmt.names:
                local = alias.asname or alias.name
                imports[local] = (src_rel, alias.name)
        elif isinstance(stmt, (ast.FunctionDef, ast.AsyncFunctionDef)):
            order = [arg.arg for arg in stmt.args.args]
            readers[stmt.name] = (order, _reader_params(stmt))
            if _is_root_joinpath_reader(stmt):
                root_helpers.add(stmt.name)
        elif isinstance(stmt, (ast.Assign, ast.AnnAssign)):
            # Bind before walking so a helper defined above a constant
            # still sees it. Runtime globals work that way too.
            if isinstance(stmt, ast.AnnAssign) and not isinstance(stmt.target, ast.Name):
                continue
            _bind_assign(stmt, env, imports, repo, this_file)
    hits: set[str] = set()
    _walk_block(tree.body, env, imports, repo, this_file, readers, root_helpers, hits)
    return hits


def _scan_file(repo: Path, path: Path) -> set[str]:
    try:
        source = path.read_text(encoding='utf-8')
    except OSError:
        return set()
    return scan_source(repo, path.relative_to(repo).as_posix(), source)


def outside_reading_test_files(repo: Path | None = None) -> tuple[str, ...]:
    """Sorted ``tests/test_*.py`` paths that read a non-allowlisted file.

    The scan is the pin. A new test that opens ``docs/`` or ``README.md``
    and is missing from ``TARGETED_SUBSET`` fails
    ``tests/test_ci_targeted_subset.py``.
    """
    root = repo if repo is not None else REPO_ROOT
    found: list[str] = []
    for path in sorted((root / 'tests').glob('test_*.py')):
        if _scan_file(root, path):
            found.append(path.relative_to(root).as_posix())
    return tuple(found)
