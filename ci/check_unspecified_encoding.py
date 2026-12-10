"""Refuse text I/O without an explicit encoding under kenforma/, ci/,
tests/, and scripts/.

Windows cp1252 cannot decode UTF-8 product sources. ``examples/bolt_stack.kenforma``
starts with U+2550; that UTF-8 sequence contains byte 0x90, which cp1252
rejects. ``Path.read_text()`` / ``open(..., 'r')`` / ``write_text`` without
``encoding=`` use the locale, so a Windows checkout raises UnicodeDecodeError
(or writes a different file than Linux). Collection-time reads in tests/
and scripts/ are the same defect: pytest dies before the first test.

Ruff PLW1514 (unspecified-encoding) is preview-only on the repo's ruff
and only flags a receiver it can prove is ``Path(...)``. It misses a
variable (``desktop_path.read_text()``), a line-wrapped Path chain
(``(root / 'a' / 'b.py').read_text()``), and ``read_text(errors=...)``
with no encoding. This AST walk is the stay-fixed gate for #3320.

    python3 ci/check_unspecified_encoding.py
    python3 ci/check_unspecified_encoding.py kenforma ci tests scripts
    python3 ci/check_unspecified_encoding.py --root /path/to/repo kenforma

Exit 0 when every scanned file names an encoding, 1 when a site is
found, 2 on a usage or parse error. Stdlib only. ci.yml's secret-scan
job runs this with the fetched python3 (no pip, no ruff).
"""

from __future__ import annotations

import argparse
import ast
import sys
from pathlib import Path


DEFAULT_ROOTS = ('kenforma', 'ci', 'tests', 'scripts')
SKIP_DIR_NAMES = {'.git', '__pycache__', '.venv', 'build', 'dist', '.eggs'}
TEXT_ATTRS = frozenset({'read_text', 'write_text', 'open'})
TEXT_NAMES = frozenset({'open'})
# os.open / os.fdopen are raw fds, not locale text I/O.
# Image.open / ZipFile.open and friends are not locale text I/O either.
OS_OPEN_OWNERS = frozenset({'os', 'posix', '_posixsubprocess'})
NON_TEXT_OPEN_OWNERS = frozenset({
    'Image', 'ImageFont', 'ImageTk', 'ImageGrab',
    'ZipFile', 'zipfile', 'TarFile', 'tarfile',
    'gzip', 'bz2', 'lzma', 'wave',
})
# Path.open(mode) first positional is a mode, not a path. Image.open('a.png')
# is a path. A real open mode is only letters from this set.
_OPEN_MODE_CHARS = frozenset('rwaxbt+U')


def _is_none_constant(node: ast.AST) -> bool:
    return isinstance(node, ast.Constant) and node.value is None


def _looks_like_open_mode(value: str) -> bool:
    """True for ``'r'``, ``'wb'``, ``'r+t'`` — not for ``'sheet.png'``."""
    return bool(value) and all(char in _OPEN_MODE_CHARS for char in value)


def _is_attr_open(node: ast.Call) -> bool:
    return isinstance(node.func, ast.Attribute) and node.func.attr == 'open'


def _mode_from_call(node: ast.Call, name: str) -> str | None:
    """The open() / Path.open() mode string when it is a constant.

    Builtin ``open(file, mode)`` takes mode as the second positional.
    ``Path.open(mode)`` takes it as the first. A first positional that
    is not a mode string (``Image.open('a.png')``) is not a mode.
    """
    if name != 'open':
        return None
    for keyword in node.keywords:
        if keyword.arg == 'mode' and isinstance(keyword.value, ast.Constant):
            value = keyword.value.value
            return value if isinstance(value, str) else None
    index = 0 if _is_attr_open(node) else 1
    if len(node.args) > index and isinstance(node.args[index], ast.Constant):
        value = node.args[index].value
        if isinstance(value, str) and (
            not _is_attr_open(node) or _looks_like_open_mode(value)
        ):
            return value
    return None


def _mode_is_binary(mode: str | None) -> bool:
    return isinstance(mode, str) and 'b' in mode


def _encoding_present(node: ast.Call, name: str) -> bool:
    """True when the call names a non-None encoding.

    ``read_text(encoding=None)`` is the locale default and counts as
    unspecified. A positional encoding is accepted: ``read_text('utf-8')``,
    ``write_text(data, 'utf-8')``, ``open(path, 'r', -1, 'utf-8')``.
    """
    for keyword in node.keywords:
        if keyword.arg == 'encoding':
            return not _is_none_constant(keyword.value)
    if name == 'read_text' and node.args:
        return not _is_none_constant(node.args[0])
    if name == 'write_text' and len(node.args) >= 2:
        return not _is_none_constant(node.args[1])
    if name == 'open' and len(node.args) >= 4:
        return not _is_none_constant(node.args[3])
    return False


def _owner_name(func: ast.AST) -> str | None:
    if not isinstance(func, ast.Attribute):
        return None
    value = func.value
    if isinstance(value, ast.Name):
        return value.id
    if isinstance(value, ast.Attribute):
        return value.attr
    return None


def _call_kind(node: ast.Call) -> str | None:
    func = node.func
    if isinstance(func, ast.Name) and func.id in TEXT_NAMES:
        return func.id
    if isinstance(func, ast.Attribute) and func.attr in TEXT_ATTRS:
        if func.attr == 'open':
            owner = _owner_name(func)
            # Non-mode first args (Image.open('a.png')) skip only for
            # NON_TEXT_OPEN_OWNERS. io.open / codecs.open stay flagged.
            if owner in OS_OPEN_OWNERS or owner in NON_TEXT_OPEN_OWNERS:
                return None
        return func.attr
    return None


def _rel(path: Path, root: Path) -> str:
    try:
        return path.relative_to(root).as_posix()
    except ValueError:
        return path.as_posix()


def iter_python_files(root: Path) -> list[Path]:
    """``.py`` files under *root*, skipping cache and venv directories."""
    files: list[Path] = []
    if root.is_file() and root.suffix == '.py':
        return [root]
    if not root.is_dir():
        return files
    for path in sorted(root.rglob('*.py')):
        if any(part in SKIP_DIR_NAMES for part in path.parts):
            continue
        files.append(path)
    return files


def findings_in_source(source: str, filename: str = '<string>') -> list[str]:
    """Unspecified-encoding sites in *source*. Each item is ``line:col: kind``."""
    tree = ast.parse(source, filename=filename)
    found: list[str] = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        kind = _call_kind(node)
        if kind is None:
            continue
        if _mode_is_binary(_mode_from_call(node, kind)):
            continue
        if _encoding_present(node, kind):
            continue
        found.append(f'{node.lineno}:{node.col_offset}: {kind}')
    return found


def scan_file(path: Path, repo: Path) -> list[str]:
    """``rel:line:col: kind`` findings for one file."""
    rel = _rel(path, repo)
    try:
        source = path.read_text(encoding='utf-8')
    except (OSError, UnicodeDecodeError) as exc:
        return [f'{rel}:1:0: unreadable ({exc})']
    try:
        sites = findings_in_source(source, filename=str(path))
    except SyntaxError as exc:
        return [f'{rel}:{exc.lineno or 1}:0: syntax error ({exc.msg})']
    return [f'{rel}:{site}' for site in sites]


def scan_roots(repo: Path, roots: list[str]) -> list[str]:
    """Every unspecified-encoding site under the named roots."""
    found: list[str] = []
    missing: list[str] = []
    for name in roots:
        target = (repo / name).resolve() if not Path(name).is_absolute() else Path(name)
        if not target.exists():
            missing.append(name)
            continue
        for path in iter_python_files(target):
            found.extend(scan_file(path, repo))
    if missing:
        raise FileNotFoundError(
            'scan roots do not exist: ' + ', '.join(missing))
    return found


def default_repo() -> Path:
    return Path(__file__).resolve().parent.parent


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split('\n', 1)[0])
    parser.add_argument(
        'roots',
        nargs='*',
        default=list(DEFAULT_ROOTS),
        help='Directories or files to scan (default: kenforma ci tests scripts)',
    )
    parser.add_argument(
        '--root',
        default=str(default_repo()),
        help='Repository root; default: the parent of ci/',
    )
    args = parser.parse_args(argv)
    repo = Path(args.root).resolve()
    try:
        found = scan_roots(repo, list(args.roots))
    except (OSError, ValueError) as exc:
        print(f'error: {exc}', file=sys.stderr)
        return 2
    if found:
        for item in found:
            print(f'FAIL {item}: text I/O without encoding=')
        print(f'{len(found)} unspecified-encoding site(s) under '
              f'{", ".join(args.roots)}. Pass encoding="utf-8".')
        return 1
    print(f'unspecified-encoding: none under {", ".join(args.roots)}')
    return 0


if __name__ == '__main__':
    sys.exit(main())
