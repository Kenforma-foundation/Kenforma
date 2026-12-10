#!/usr/bin/env python3
"""The PR tier's test selection: affected tests, import neighbours, smoke.

    python3 ci/affected.py --base <sha> --head <sha> [--json F] [--markdown F]
    python3 ci/affected.py --changed kenforma/part/core.py [...]   # no git

.github/workflows/pr-tier.yml runs it on a cpu runner against the PR's
merge commit (base = its first parent, main). ci/checkpoint.py imports
it to name a missing mapping edge. Stdlib only, Python 3.8+, no network.
The same tree and the same changed paths give the same list, in sorted
order: nothing here reads the clock, the environment or a test result.
Pinned by tests/test_pr_tier.py.

What a changed path touches (each reason is printed next to the test):

1. ``changed``: a changed ``tests/**/test_*.py`` file itself.
2. ``imports``: a test file that imports a changed ``.py`` module
   (kenforma or a tests/ helper). Imports come from an ``ast`` walk of
   every ``.py`` file under ``kenforma/`` and ``tests/``, relative imports
   resolved. ``from pkg import Name`` follows ``pkg/__init__.py``'s
   re-exports (``from .sub import Name``) to the module that defines
   ``Name``, so a package ``__init__`` is not a hub: without that, one
   edit under ``kenforma/part/`` would reach every test that says
   ``from kenforma import Part``.
3. ``map``: a rule in ci/affected_map.txt, for edges no import shows
   (a test that globs ``examples/*.kenforma``, conftest.py, pytest.ini).
4. ``literal``: a test whose string constants name a changed file's
   basename (``'bracket.kendraw'``, ``'render_sheets.py'``), for a
   changed path that is not an importable module.

Import neighbours (``PR_TIER_NEIGHBOUR_HOPS`` in ci/tiers.conf, 1): a
test file that imports a module which imports a changed module. With 1
hop the neighbours are tests one module removed from the change; 2
would add tests two modules removed.

Then the fixed smoke set (ci/pr_tier_smoke.txt) is added, and the list
is cut to files that carry the ``occ`` marker (the same regex as QA's
box-side affected builder): the tier runs ``-m occ``, and ci and
hardware quick already run every non-occ test on the head. The files
dropped for having no occ test are listed, not hidden.
"""

from __future__ import annotations

import argparse
import ast
import json
import re
import subprocess
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
MAP_FILE = 'ci/affected_map.txt'
SMOKE_FILE = 'ci/pr_tier_smoke.txt'
TIERS_FILE = 'ci/tiers.conf'
#: The areas the fixed smoke set must cover (Lead 2, 2026-09-28 20:52 CT).
SMOKE_AREAS = ('file-open', 'sketch', 'extrude', 'drawing-export', 'render')
#: QA's box-side builder (pr2789g/build_affected.py) used this to find
#: occ test files; kept as is so the two agree.
OCC_MARK = re.compile(r'mark\.occ\b|pytestmark\s*=.*\bocc\b')
SOURCE_ROOTS = ('kenforma', 'tests')
REEXPORT_DEPTH = 6
#: One import statement: ``from x import (...)`` across lines, or one
#: line with backslash continuations.
IMPORT_LINE = re.compile(
    r'^[ \t]*((?:from[ \t]+[.\w]+[ \t]+import[ \t]*\([^)]*\))'
    r'|(?:(?:from[ \t]+[.\w]+[ \t]+)?import[ \t]+[^\n#;]*(?:\\\n[^\n#;]*)*))',
    re.M)
QUOTED = re.compile(r"'([^'\\\n]{1,200})'")
QUOTED2 = re.compile(r'"([^"\\\n]{1,200})"')


# ── config and data files ─────────────────────────────────────────────
def read_conf(repo: Path = REPO) -> dict:
    """ci/tiers.conf: KEY=VALUE lines (bash can source it too)."""
    out = {}
    for raw in (Path(repo) / TIERS_FILE).read_text(encoding='utf-8').splitlines():
        line = raw.strip()
        if not line or line.startswith('#'):
            continue
        key, sep, value = line.partition('=')
        if not sep or not re.fullmatch(r'[A-Z][A-Z0-9_]*', key):
            raise ValueError(f'{TIERS_FILE}: bad line {raw!r}')
        out[key] = value
    return out


def glob_re(pattern: str) -> re.Pattern:
    """A repo-path glob: ``**`` crosses ``/``, ``*`` and ``?`` do not."""
    out, i = [], 0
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
        elif pattern[i] == '?':
            out.append('[^/]')
            i += 1
        else:
            out.append(re.escape(pattern[i]))
            i += 1
    return re.compile(''.join(out) + r'\Z')


def read_map(repo: Path = REPO) -> list[tuple[list[str], list[str], int]]:
    """ci/affected_map.txt: ``<changed glob>... -> <test glob>...`` lines."""
    rules = []
    text = (Path(repo) / MAP_FILE).read_text(encoding='utf-8')
    for number, raw in enumerate(text.splitlines(), 1):
        line = raw.split('#', 1)[0].strip()
        if not line:
            continue
        left, sep, right = line.partition(' -> ')
        if not sep or not left.split() or not right.split():
            raise ValueError(f'{MAP_FILE}:{number}: want "<glob>... -> <test glob>..."')
        rules.append((left.split(), right.split(), number))
    return rules


def read_smoke(repo: Path = REPO) -> list[tuple[str, str]]:
    """ci/pr_tier_smoke.txt: ``<area> <test file>`` lines, in file order."""
    out = []
    text = (Path(repo) / SMOKE_FILE).read_text(encoding='utf-8')
    for number, raw in enumerate(text.splitlines(), 1):
        line = raw.split('#', 1)[0].strip()
        if not line:
            continue
        parts = line.split()
        if len(parts) != 2 or parts[0] not in SMOKE_AREAS:
            raise ValueError(f'{SMOKE_FILE}:{number}: want "<area> <test file>", '
                             f'area one of {", ".join(SMOKE_AREAS)}')
        out.append((parts[0], parts[1]))
    return out


# ── the import graph ──────────────────────────────────────────────────
def module_name(rel: str) -> str:
    parts = rel[:-3].split('/')
    if parts[-1] == '__init__':
        parts = parts[:-1]
    return '.'.join(parts)


def is_test_file(rel: str) -> bool:
    return rel.startswith('tests/') and rel.rsplit('/', 1)[-1].startswith('test_') \
        and rel.endswith('.py')


class Graph:
    """Module files under kenforma/ and tests/, and what each imports."""

    def __init__(self, repo: Path = REPO):
        self.repo = Path(repo)
        self.files: dict[str, str] = {}          # module name -> rel path
        for root in SOURCE_ROOTS:
            for path in sorted((self.repo / root).rglob('*.py')):
                rel = path.relative_to(self.repo).as_posix()
                if '__pycache__' in rel:
                    continue
                self.files[module_name(rel)] = rel
        self.trees: dict[str, list] = {}
        self.texts: dict[str, str] = {}
        self._exports: dict[str, dict[str, str]] = {}
        self.deps: dict[str, set[str]] = {}
        for name, rel in self.files.items():
            self.deps[rel] = {self.files[m] for m in self._imports(name, rel)
                              if m in self.files}

    def text(self, rel: str) -> str:
        if rel not in self.texts:
            self.texts[rel] = (self.repo / rel).read_text(encoding='utf-8', errors='replace')
        return self.texts[rel]

    def statements(self, rel: str) -> list:
        """The file's import statements as ast nodes. Found by IMPORT_LINE
        and parsed one by one, not by parsing the whole file: the suite's
        test files are large and a full ``ast.walk`` of all of them took
        47 s on QA's box. An import inside a function counts; a line in a
        docstring that happens to read like an import counts too (it can
        only add a test, never drop one)."""
        if rel not in self.trees:
            nodes = []
            for match in IMPORT_LINE.finditer(self.text(rel)):
                snippet = match.group(1).replace('\\\n', ' ')
                try:
                    nodes.extend(ast.parse(snippet.strip()).body)
                except SyntaxError:
                    continue
            self.trees[rel] = [n for n in nodes
                               if isinstance(n, (ast.Import, ast.ImportFrom))]
        return self.trees[rel]

    def _package(self, name: str, rel: str) -> str:
        return name if rel.endswith('/__init__.py') else name.rpartition('.')[0]

    def _absolute(self, name: str, rel: str, node: ast.ImportFrom) -> str:
        if not node.level:
            return node.module or ''
        base = self._package(name, rel).split('.')
        if node.level > 1:
            base = base[:len(base) - (node.level - 1)]
        return '.'.join([*base, *([node.module] if node.module else [])])

    def exports(self, package: str) -> dict[str, str]:
        """Name -> module that defines it, for ``from X import Name`` lines
        in ``package``'s ``__init__.py``."""
        if package in self._exports:
            return self._exports[package]
        self._exports[package] = {}
        rel = self.files.get(package)
        table = {}
        if rel and rel.endswith('/__init__.py'):
            for node in self.statements(rel):
                if isinstance(node, ast.ImportFrom):
                    source = self._absolute(package, rel, node)
                    for alias in node.names:
                        if alias.name != '*':
                            table[alias.asname or alias.name] = (source, alias.name)
        resolved = {}
        for local, (source, original) in table.items():
            resolved[local] = self.resolve(source, original)
        self._exports[package] = resolved
        return resolved

    def resolve(self, source: str, name: str, depth: int = 0) -> str:
        """The module ``from source import name`` depends on."""
        if f'{source}.{name}' in self.files:
            return f'{source}.{name}'
        if depth < REEXPORT_DEPTH and self.files.get(source, '').endswith('/__init__.py'):
            found = self.exports(source).get(name)
            if found:
                return found
        return source

    def _imports(self, name: str, rel: str) -> set[str]:
        out = set()
        for node in self.statements(rel):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    out.add(alias.name)
            elif isinstance(node, ast.ImportFrom):
                source = self._absolute(name, rel, node)
                for alias in node.names:
                    out.add(source if alias.name == '*' else self.resolve(source, alias.name))
        out.discard(name)
        return out

    def importers(self, targets: set[str]) -> set[str]:
        return {rel for rel, deps in self.deps.items() if deps & targets}

    def literals(self, rel: str) -> set[str]:
        """Quoted strings in the file (one line, under 200 characters)."""
        return set(QUOTED.findall(self.text(rel))) | set(QUOTED2.findall(self.text(rel)))


# ── selection ─────────────────────────────────────────────────────────
def _add(table: dict, key: str, reason: str) -> None:
    table.setdefault(key, set()).add(reason)


def select(
    changed,
    repo: Path = REPO,
    hops: int | None = None,
    occ_cap: int | None = None,
) -> dict:
    """The selection for these changed repo paths, as a JSON-able dict."""
    repo = Path(repo)
    conf = read_conf(repo)
    hops = int(conf['PR_TIER_NEIGHBOUR_HOPS']) if hops is None else hops
    if hops < 0:
        raise ValueError('neighbour hops must be 0 or more')
    cap = int(conf.get('PR_TIER_OCC_CAP', '0')) if occ_cap is None else occ_cap
    if cap < 0:
        raise ValueError('occ_cap must be 0 or more')
    graph = Graph(repo)
    tests = sorted(rel for rel in graph.deps if is_test_file(rel))
    changed = sorted(set(changed))
    modules = {c for c in changed if c in graph.deps}
    affected: dict[str, set] = {}
    for rel in changed:
        if is_test_file(rel) and rel in graph.deps:
            _add(affected, rel, 'changed')
    for rel in sorted(graph.importers(modules)):
        if is_test_file(rel):
            for dep in sorted(graph.deps[rel] & modules):
                _add(affected, rel, f'imports {dep}')
    for lefts, rights, number in read_map(repo):
        hit = [c for c in changed if any(glob_re(g).match(c) for g in lefts)]
        if not hit:
            continue
        for rel in tests:
            if any(glob_re(g).match(rel) for g in rights):
                _add(affected, rel, f'map line {number} ({hit[0]})')
    others = [c for c in changed if c not in graph.deps]
    if others:
        names = {c.rsplit('/', 1)[-1]: c for c in others}
        for rel in tests:
            found = graph.literals(rel)
            for base, path in sorted(names.items()):
                if base in found or path in found:
                    _add(affected, rel, f'literal {path}')
    neighbours: dict[str, set] = {}
    frontier = modules
    seen = set(modules)
    for hop in range(1, hops + 1):
        nxt = {rel for rel in graph.importers(frontier)
               if not is_test_file(rel)} - seen
        for rel in sorted(graph.importers(nxt)):
            if is_test_file(rel) and rel not in affected:
                for dep in sorted(graph.deps[rel] & nxt):
                    _add(neighbours, rel, f'hop {hop} via {dep}')
        seen |= nxt
        frontier = nxt
    smoke = read_smoke(repo)
    smoke_files = [f for _, f in smoke]

    def _split_occ(files: list[str]) -> tuple[list[str], list[str]]:
        t, d = [], []
        for rel in files:
            path = repo / rel
            if path.is_file() and OCC_MARK.search(path.read_text(encoding='utf-8', errors='replace')):
                t.append(rel)
            else:
                d.append(rel)
        return t, d

    wanted = sorted({*affected, *neighbours, *(f for _, f in smoke)})
    targets, dropped = _split_occ(wanted)
    capped_from_hops: int | None = None
    uncapped_occ_count: int | None = None
    if cap > 0 and hops > 0 and len(targets) > cap:
        capped_from_hops = hops
        uncapped_occ_count = len(targets)
        neighbours = {}
        wanted = sorted({*affected, *smoke_files})
        targets, dropped = _split_occ(wanted)
    out = {
        'changed': changed,
        'hops': 0 if capped_from_hops is not None else hops,
        'affected': {k: sorted(v) for k, v in sorted(affected.items())},
        'neighbours': {k: sorted(v) for k, v in sorted(neighbours.items())},
        'smoke': [{'area': a, 'file': f} for a, f in smoke],
        'dropped_no_occ': dropped,
        'targets': targets,
        'plain_targets': sorted({*affected, *smoke_files}),
    }
    if capped_from_hops is not None:
        out['capped_from_hops'] = capped_from_hops
        out['uncapped_occ_count'] = uncapped_occ_count
        out['occ_cap'] = cap
    return out


def changed_paths(base: str, head: str, repo: Path = REPO) -> list[str]:
    out = subprocess.run(
        ['git', 'diff', '--name-only', '--no-renames', f'{base}', f'{head}'],
        cwd=repo, check=True, capture_output=True, text=True).stdout
    return sorted({line.strip() for line in out.splitlines() if line.strip()})


def markdown(sel: dict, limit: int = 60) -> str:
    occ = set(sel['targets'])
    smoke = {s['file'] for s in sel['smoke']}
    lines = ['### PR tier selection', '',
             f"- Changed paths: {len(sel['changed'])}",
             f"- Affected test files: {len(sel['affected'])} "
             f"({len(occ & set(sel['affected']))} with occ tests)",
             f"- Import neighbours ({sel['hops']} hop): {len(sel['neighbours'])} "
             f"({len(occ & set(sel['neighbours']))} with occ tests)",
             f'- Smoke files: {len(smoke)} (always run)',
             f"- Files run (`-m occ`): {len(sel['targets'])}",
             f"- Dropped, no occ test (ci and hardware quick run them): "
             f"{len(sel['dropped_no_occ'])}"]
    if sel.get('capped_from_hops') is not None:
        lines.append(
            f"- Fan-out cap (`PR_TIER_OCC_CAP={sel['occ_cap']}`): "
            f"`hops={sel['capped_from_hops']}` fanned out to {sel['uncapped_occ_count']} "
            f"OCC files; fell back to `hops=0` direct importers + smoke "
            f"({len(sel['targets'])} files). `checkpoint.yml` (batch-of-5 + auto-bisect) "
            f"covers the full OCC sweep."
        )
    lines.append('')
    rows = [(f, 'smoke' if f in smoke and f not in sel['affected'] and f not in sel['neighbours']
             else '; '.join(sel['affected'].get(f) or sel['neighbours'].get(f) or []))
            for f in sel['targets']]
    lines += ['| test file | why |', '|---|---|']
    lines += [f'| `{f}` | {why} |' for f, why in rows[:limit]]
    if len(rows) > limit:
        lines.append(f'| … | {len(rows) - limit} more in selection.json |')
    return '\n'.join(lines) + '\n'


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog='ci/affected.py', description=__doc__.split('\n', 1)[0])
    ap.add_argument('--repo', default=str(REPO))
    ap.add_argument('--base')
    ap.add_argument('--head')
    ap.add_argument('--changed', nargs='*')
    ap.add_argument('--hops', type=int, default=None)
    ap.add_argument('--occ-cap', type=int, default=None)
    ap.add_argument('--plain', action='store_true',
                    help='Print affected + smoke test files for plain-tier runs instead of OCC targets.')
    ap.add_argument('--json', dest='json_out')
    ap.add_argument('--markdown', dest='md_out')
    a = ap.parse_args(argv)
    repo = Path(a.repo)
    if a.changed is not None:
        changed = a.changed
    elif a.base and a.head:
        changed = changed_paths(a.base, a.head, repo)
    else:
        ap.error('give --base and --head, or --changed')
    sel = select(changed, repo, a.hops, occ_cap=a.occ_cap)
    if a.json_out:
        Path(a.json_out).write_text(json.dumps(sel, indent=1) + '\n', encoding='utf-8')
    if a.md_out:
        Path(a.md_out).write_text(markdown(sel), encoding='utf-8')
    print(' '.join(sel['plain_targets'] if a.plain else sel['targets']))
    return 0


if __name__ == '__main__':
    sys.exit(main())
