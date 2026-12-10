#!/usr/bin/env python3
"""Report repeated feature names in Kenforma part and assembly files.

Parses ``.kenforma`` source. Does not build geometry, does not import
kenforma, and does not import OpenCASCADE. Reads the paths it is
given and writes nothing (findings go to stdout).

A part is reported when:

* two features would share a name under the historical auto-namer
  (the counter did not skip a name the user had already chosen), or
* an explicit ``name=`` equals the name that auto-namer would have
  produced for another feature.

Sketch names count as taken, the same way ``Part._auto_name`` skips
them. Assembly files are ``.kenforma`` files that ``insert`` parts;
those part paths are parsed too when this script is pointed at the
assembly.

Exit status: 0 when nothing above was found, 1 when it was, 2 when
a path could not be read or parsed.

Usage:
    python scripts/scan_duplicate_feature_names.py examples
    python scripts/scan_duplicate_feature_names.py path/to/part.kenforma
"""

from __future__ import annotations

import ast
import sys

sys.dont_write_bytecode = True

from pathlib import Path


# Fixed auto-name prefixes. ``Part._auto_name(prefix)`` produces
# ``{prefix}1``, ``{prefix}2``, … Helpers whose prefix depends on a
# runtime spec (hole, flange, thread, o-ring, SAE port) are recorded
# only when the source passes a constant ``name=``; an omitted name
# there is not guessed.
_AUTO_PREFIX = {
    'extrude': 'Boss',
    'cut_extrude': 'Cut',
    'union': 'Union',
    'difference': 'Diff',
    'intersection': 'Inter',
    'smooth_union': 'SmoothUnion',
    'sweep': 'Sweep',
    'cut_sweep': 'CutSweep',
    'revolve': 'Revolve',
    'cut_revolve': 'Revolve',
    'pattern_linear': 'Pat',
    'pattern_circular': 'CPat',
    'mirror': 'Mir',
    'loft': 'Loft',
    'shell': 'Skin',
    'draft': 'Draft',
    'fillet': 'Fillet',
    'chamfer': 'Chamfer',
    'import_step': 'Import',
}

# These create a feature, but the prefix is not a source constant
# unless ``name=`` is.
_NAMED_HELPERS = frozenset({
    'hole', 'thread_hole', 'thread_bolt', 'flange',
    'oring_groove', 'oring_groove_radial', 'sae_port',
})

_FEATURE_METHODS = frozenset(_AUTO_PREFIX) | _NAMED_HELPERS

_SUFFIX = '.kenforma'


def _duplicate_sentence() -> str:
    """The sentence in ``kenforma/part/feature_names.py``.

    Read as source. Importing kenforma would pull the part package
    (and, in the scanner test, is blocked on purpose).
    """
    path = Path(__file__).resolve().parents[1] / 'kenforma' / 'part' / 'feature_names.py'
    tree = ast.parse(path.read_text(encoding='utf-8'))
    for node in tree.body:
        if not isinstance(node, ast.Assign):
            continue
        for target in node.targets:
            if (isinstance(target, ast.Name)
                    and target.id == 'DUPLICATE_FEATURE_NAME_SENTENCE'
                    and isinstance(node.value, ast.Constant)
                    and isinstance(node.value.value, str)):
                return node.value.value
    raise RuntimeError(
        'DUPLICATE_FEATURE_NAME_SENTENCE is missing from '
        'kenforma/part/feature_names.py'
    )


_DUPLICATE_SENTENCE = _duplicate_sentence()


class _Dynamic:
    """A name the source computes. It does not collide with a constant."""

    def __init__(self, label: str) -> None:
        self.label = label

    def __repr__(self) -> str:
        return f'<dynamic {self.label}>'


class _Feature:
    def __init__(self, name, kind: str, line: int, auto: bool) -> None:
        self.name = name
        self.kind = kind
        self.line = line
        self.auto = auto

    @property
    def concrete(self) -> str | None:
        return self.name if isinstance(self.name, str) else None


def _const_str(node) -> str | None:
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return node.value
    return None


def _eval_name(node, env: dict):
    """A constant string, a dynamic name, or None if it is not a name."""
    if node is None:
        return None
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return node.value
    if isinstance(node, ast.Name):
        if node.id in env:
            return env[node.id]
        return _Dynamic(node.id)
    if isinstance(node, ast.JoinedStr):
        parts = []
        dynamic = False
        for value in node.values:
            if isinstance(value, ast.Constant) and isinstance(value.value, str):
                parts.append(value.value)
                continue
            dynamic = True
            if isinstance(value, ast.FormattedValue):
                inner = _eval_name(value.value, env)
                if isinstance(inner, str):
                    parts.append(inner)
                    continue
        if dynamic:
            return _Dynamic(''.join(parts) or 'fstring')
        return ''.join(parts)
    return _Dynamic(type(node).__name__)


def _call_name(func) -> tuple[str | None, str | None]:
    """``(receiver, method)`` for ``part.extrude``, else ``(None, None)``."""
    if isinstance(func, ast.Attribute) and isinstance(func.value, ast.Name):
        return func.value.id, func.attr
    return None, None


def _kw(call: ast.Call, name: str):
    for keyword in call.keywords:
        if keyword.arg == name:
            return keyword.value
    return None


class _Part:
    def __init__(self, label: str) -> None:
        self.label = label
        self.features: list[_Feature] = []
        self.counters: dict[str, int] = {}
        self.sketches: dict[str, tuple] = {}  # func name → (sketch name expr resolved later)

    def taken(self) -> set[str]:
        return {f.concrete for f in self.features if f.concrete is not None}

    def add(self, name, kind: str, line: int, *, auto: bool) -> None:
        self.features.append(_Feature(name, kind, line, auto))

    def auto(self, prefix: str, line: int, kind: str) -> None:
        """Historical counter: does not skip a name that is already taken.

        That is the collision this scanner exists to find. The runtime
        now skips; a file that needed the skip still wants a report.
        """
        n = self.counters.get(prefix, 0) + 1
        self.counters[prefix] = n
        self.add(f'{prefix}{n}', kind, line, auto=True)


def _range_bounds(call: ast.Call):
    """``(start, stop)`` for a literal range, or None."""
    if not isinstance(call.func, ast.Name) or call.func.id != 'range':
        return None
    args = call.args
    if len(args) == 1 and isinstance(args[0], ast.Constant) and isinstance(args[0].value, int):
        return 0, args[0].value
    if (len(args) >= 2 and isinstance(args[0], ast.Constant)
            and isinstance(args[1], ast.Constant)
            and isinstance(args[0].value, int) and isinstance(args[1].value, int)):
        return args[0].value, args[1].value
    return None


class _File:
    def __init__(self, path: Path, source: str) -> None:
        self.path = path
        self.tree = ast.parse(source, filename=str(path))
        self.functions: dict[str, ast.FunctionDef] = {}
        self.parts: dict[str, _Part] = {}
        self.inserts: list[str] = []
        self._collect_functions()
        self._walk_module()

    def _collect_functions(self) -> None:
        for node in self.tree.body:
            if isinstance(node, ast.FunctionDef):
                self.functions[node.name] = node

    def _part_for(self, receiver: str | None) -> _Part | None:
        if receiver in self.parts:
            return self.parts[receiver]
        if len(self.parts) == 1 and receiver not in self.functions:
            return next(iter(self.parts.values()))
        return None

    def _remember_part(self, target, call: ast.Call) -> None:
        if not isinstance(call.func, ast.Name) or call.func.id != 'Part':
            return
        if isinstance(target, ast.Name):
            self.parts[target.id] = _Part(target.id)

    def _sketch_from_decorator(self, fn: ast.FunctionDef, env: dict):
        for deco in fn.decorator_list:
            if not isinstance(deco, ast.Call):
                continue
            _recv, method = _call_name(deco.func)
            if method != 'sketch':
                continue
            explicit = _eval_name(_kw(deco, 'name'), env)
            if explicit is None and len(deco.args) >= 2:
                explicit = _eval_name(deco.args[1], env)
            return explicit if explicit is not None else fn.name
        return None

    def _register_sketch_func(self, part: _Part, fn: ast.FunctionDef, env, line: int) -> None:
        sketch_name = self._sketch_from_decorator(fn, env)
        if sketch_name is None:
            return
        part.add(sketch_name, 'sketch', line, auto=False)

    def _feature_call(self, part: _Part, method: str, call: ast.Call, env: dict) -> None:
        explicit = _eval_name(_kw(call, 'name'), env)
        # cut_revolve(sketch, name) allows the name as the second positional.
        if explicit is None and method == 'cut_revolve' and len(call.args) >= 2:
            maybe = _eval_name(call.args[1], env)
            if isinstance(maybe, str) or isinstance(maybe, _Dynamic):
                explicit = maybe
        kind = method
        line = call.lineno
        # A sketch function passed as the first argument is registered
        # when the feature runs, before the feature itself.
        if call.args:
            self._maybe_register_sketch_arg(part, call.args[0], env, line)
        if explicit is not None:
            part.add(explicit, kind, line, auto=False)
            return
        prefix = _AUTO_PREFIX.get(method)
        if prefix is None:
            # Dynamic helper prefix. An omitted name is not a Boss/Cut
            # collision we can see from the source.
            part.add(_Dynamic(method), kind, line, auto=True)
            return
        part.auto(prefix, line, kind)

    def _maybe_register_sketch_arg(self, part: _Part, arg, env, line: int) -> None:
        target = arg
        if isinstance(arg, ast.Call) and isinstance(arg.func, ast.Name):
            target = arg.func
        if not isinstance(target, ast.Name):
            return
        fn = self.functions.get(target.id)
        if fn is None:
            return
        # Already registered under this function's sketch name? The
        # decorator name is fixed for a module-level sketch; a helper
        # that defines the sketch inside the call registers a new one
        # every time, which this path does not see (the FunctionDef
        # walk inside the helper does).
        sketch_name = self._sketch_from_decorator(fn, env)
        if sketch_name is None:
            return
        if any(f.kind == 'sketch' and f.name == sketch_name for f in part.features):
            return
        part.add(sketch_name, 'sketch', fn.lineno, auto=False)

    def _call(self, call: ast.Call, env: dict) -> None:
        recv, method = _call_name(call.func)
        if method in ('insert', 'load_part'):
            for arg in call.args:
                text = _const_str(arg)
                if text and text.endswith(_SUFFIX):
                    self.inserts.append(text)
            path_kw = _kw(call, 'path')
            text = _const_str(path_kw) if path_kw is not None else None
            if text and text.endswith(_SUFFIX):
                self.inserts.append(text)
            return
        if method == 'Part' or (isinstance(call.func, ast.Name) and call.func.id == 'Part'):
            return
        part = self._part_for(recv)
        if part is not None and method in _FEATURE_METHODS:
            self._feature_call(part, method, call, env)
            return
        if isinstance(call.func, ast.Name) and call.func.id in self.functions:
            self._exec_function(self.functions[call.func.id], call, env)

    def _exec_function(self, fn: ast.FunctionDef, call: ast.Call, env: dict) -> None:
        local = dict(env)
        for index, arg in enumerate(fn.args.args):
            if index < len(call.args):
                local[arg.arg] = _eval_name(call.args[index], env)
        for keyword in call.keywords:
            if keyword.arg:
                local[keyword.arg] = _eval_name(keyword.value, env)
        self._exec_body(fn.body, local)

    def _exec_body(self, body, env: dict) -> None:
        for stmt in body:
            self._exec_stmt(stmt, env)

    def _exec_stmt(self, stmt, env: dict) -> None:
        if isinstance(stmt, ast.Assign):
            if len(stmt.targets) == 1:
                target = stmt.targets[0]
                if isinstance(stmt.value, ast.Call):
                    self._remember_part(target, stmt.value)
                    self._call(stmt.value, env)
                    return
            return
        if isinstance(stmt, ast.AnnAssign) and isinstance(stmt.value, ast.Call):
            self._remember_part(stmt.target, stmt.value)
            self._call(stmt.value, env)
            return
        if isinstance(stmt, ast.Expr) and isinstance(stmt.value, ast.Call):
            self._call(stmt.value, env)
            return
        if isinstance(stmt, ast.FunctionDef):
            self.functions.setdefault(stmt.name, stmt)
            # A sketch decorator inside a helper runs when the helper
            # runs, at definition time of the inner function — the
            # feature is registered when that function is *called*.
            # Record the decorator so the later call can see the name.
            return
        if isinstance(stmt, ast.For):
            self._exec_for(stmt, env)
            return
        if isinstance(stmt, ast.If):
            self._exec_body(stmt.body, env)
            self._exec_body(stmt.orelse, env)
            return
        if isinstance(stmt, ast.With):
            self._exec_body(stmt.body, env)
            return
        if isinstance(stmt, ast.Try):
            self._exec_body(stmt.body, env)
            return
        # Nested calls in other statements (a name= buried in a list
        # comprehension is not a feature registration).

    def _exec_for(self, stmt: ast.For, env: dict) -> None:
        target = stmt.target.id if isinstance(stmt.target, ast.Name) else None
        bounds = None
        if isinstance(stmt.iter, ast.Call):
            bounds = _range_bounds(stmt.iter)
        if bounds is not None and target is not None:
            start, stop = bounds
            count = stop - start
            # A literal range is unrolled, capped so a huge constant
            # cannot dominate a directory scan. Names that do not
            # depend on the index are identical on every pass; two
            # passes are enough to see the repeat, but a varying
            # f-string needs each index. Cap at 64 distinct passes
            # and, past that, one more pass with a dynamic index.
            if count <= 0:
                return
            limit = min(count, 64)
            for i in range(start, start + limit):
                local = dict(env)
                local[target] = str(i)
                self._exec_body(stmt.body, local)
            if count > limit:
                local = dict(env)
                local[target] = _Dynamic(target)
                self._exec_body(stmt.body, local)
            return
        # Unknown extent. A name that reads the loop target is
        # dynamic. A constant name is recorded twice so a loop that
        # repeats one explicit name is a finding.
        local = dict(env)
        if target is not None:
            local[target] = _Dynamic(target)
        before = None
        part = next(iter(self.parts.values()), None) if len(self.parts) == 1 else None
        if part is not None:
            before = len(part.features)
        self._exec_body(stmt.body, local)
        if part is None or before is None:
            return
        added = part.features[before:]
        constants = [f for f in added if isinstance(f.name, str)]
        if constants:
            # The loop bound is not a literal 0 or 1, so treat a
            # constant name inside it as repeated.
            for feature in constants:
                part.add(feature.name, feature.kind, feature.line, auto=feature.auto)

    def _walk_module(self) -> None:
        self._exec_body(self.tree.body, {})


def _feature_ordinals(features) -> dict[int, int]:
    """1-based ordinal among non-sketch features.

    The same count as ``kenforma.part.feature_names.feature_ordinals``.
    This script does not import kenforma, so the rule is repeated:
    sketches are not rows, and the first feature is position 1.
    """
    ordinal = 0
    out: dict[int, int] = {}
    for index, feature in enumerate(features):
        if feature.kind == 'sketch':
            continue
        ordinal += 1
        out[index] = ordinal
    return out


def _findings_for(part: _Part, path: Path) -> list[str]:
    groups: dict[str, list[_Feature]] = {}
    for index, feature in enumerate(part.features):
        if feature.concrete is None:
            continue
        groups.setdefault(feature.concrete, []).append(feature)
    ordinals = _feature_ordinals(part.features)
    lines = []
    for name, hits in groups.items():
        if len(hits) < 2:
            continue
        described = []
        for feature in hits:
            how = 'auto-name' if feature.auto else 'explicit'
            index = part.features.index(feature)
            if feature.kind == 'sketch':
                described.append(
                    f"sketch '{name}' ({how}, line {feature.line})"
                )
                continue
            described.append(
                f"position {ordinals[index]} "
                f"({feature.kind} '{name}', {how}, line {feature.line})"
            )
        if len(described) == 2:
            joined = f'{described[0]} and {described[1]}'
        else:
            joined = ', '.join(described[:-1]) + ', and ' + described[-1]
        autos = [f for f in hits if f.auto]
        explicits = [f for f in hits if not f.auto]
        where = f'{path}'
        if part.label and len(hits):
            where = f'{path}'
        phrase = _DUPLICATE_SENTENCE.format(name=name)
        if autos and explicits:
            lines.append(
                f"{where}: {phrase} It is {joined}. "
                f"The explicit name collides with the historical auto-name."
            )
        else:
            lines.append(f"{where}: {phrase} It is {joined}.")
    return lines


def _iter_files(paths: list[str]) -> list[Path]:
    found: list[Path] = []
    for raw in paths:
        path = Path(raw)
        if path.is_dir():
            for file in sorted(path.rglob(f'*{_SUFFIX}')):
                if any(piece.startswith('.') for piece in file.parts):
                    continue
                if '__pycache__' in file.parts:
                    continue
                found.append(file)
        elif path.is_file():
            found.append(path)
        else:
            found.append(path)  # missing; reported when opened
    # Stable, de-duplicated.
    seen = set()
    out = []
    for file in found:
        key = str(file)
        if key in seen:
            continue
        seen.add(key)
        out.append(file)
    return out


def _scan_file(path: Path, seen: set[Path], findings: list[str], errors: list[str]) -> None:
    resolved = path.resolve()
    if resolved in seen:
        return
    seen.add(resolved)
    if not path.is_file():
        errors.append(f'{path}: not a file')
        return
    try:
        source = path.read_text(encoding='utf-8')
    except (OSError, UnicodeError) as exc:
        errors.append(f'{path}: {exc}')
        return
    try:
        parsed = _File(path, source)
    except SyntaxError as exc:
        errors.append(f'{path}: syntax error: {exc}')
        return
    for part in parsed.parts.values():
        findings.extend(_findings_for(part, path))
    base = path.parent
    for rel in parsed.inserts:
        _scan_file(base / rel, seen, findings, errors)


def main(argv: list[str]) -> int:
    if not argv:
        print(
            'usage: scan_duplicate_feature_names.py PATH [PATH ...]',
            file=sys.stderr,
        )
        return 2
    findings: list[str] = []
    errors: list[str] = []
    seen: set[Path] = set()
    for path in _iter_files(argv):
        _scan_file(path, seen, findings, errors)
    for line in findings:
        print(line)
    for line in errors:
        print(line, file=sys.stderr)
    if findings:
        print(
            f'{len(findings)} duplicate-name finding(s) '
            f'in {len(seen)} file(s).'
        )
        return 1
    if errors:
        return 2
    print(f'{len(seen)} file(s), no repeated feature names.')
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
