"""
tests/test_licence_map.py
=========================
Third-party licence map.

There is no backlog row or issue for this inventory. The Foundation
seat prompt asked for a checked-in map plus a gate that fails when a
declared requirement or named lockfile root is missing, or when a
deny-listed SPDX id is used as ``linked``. Kenforma's own AGPL / Apache
split stays in ``LICENSE``. This file does not relicense anything.

What is in this slice
---------------------
* ``docs/licence-map.json`` lists every ``setup.py`` requirement, the
  named conda lockfile roots (OCC, LibreDWG, GL, DejaVu), vendored
  derived data, and fonts / reference assets.
* ``docs/licence-map.md`` is the human table for that JSON.
* A requirement or lockfile root missing from the JSON fails.
* A linked SPDX id that is not on the allow or closed-build lists
  fails (GPL-2.0-only, SSPL, proprietary, and unknowns such as CDDL).
  GPL-3.0-only / GPL-3.0-or-later are allowed with a closed-build
  flag. Listed LGPL and permissive licences are allowed.
* ``install_requires`` entries are ``linked``. Qt, pythonocc-core, and
  OCCT are ``linked`` (the shipped desktop and export paths load them).
* Map entries must not use deprecated SPDX ids. Installed metadata may
  still classify those tokens (pint/sympy ``BSD``, ``LGPL-3.0``).
* Installed package metadata is read only when the distribution is
  present (``importlib.metadata``). Vendored paths are read from disk.
  Nothing here opens a socket.

What is not
-----------
* A remap of Kenforma's own SPDX split.
* Edits to third-party sources.
* A pip lockfile (the tree does not have one).
* Transitive OS packages in the conda locks (libgcc, openssl, …).
"""

from __future__ import annotations

import ast
import json
import re
from pathlib import Path

import pytest


REPO = Path(__file__).resolve().parent.parent
MAP_JSON = REPO / 'docs' / 'licence-map.json'
MAP_MD = REPO / 'docs' / 'licence-map.md'
SETUP_PY = REPO / 'setup.py'
THIS_FILE = Path(__file__).resolve()

USAGES = frozenset({'linked', 'vendored', 'optional'})
_REQ = re.compile(r'^([A-Za-z0-9][A-Za-z0-9._-]*)')
_SPDX_SPLIT = re.compile(r'\s+(?:AND|OR|WITH)\s+|[()]+')
_SPDX_TOKEN = re.compile(r'^[A-Za-z0-9][A-Za-z0-9.+-]*$')
_NETWORK_MODULES = frozenset({
    'urllib', 'urllib.request', 'urllib.parse', 'requests', 'httpx',
    'http.client', 'httplib', 'socket',
})
_NETWORK_CALLS = frozenset({
    'urlopen', 'urlretrieve', 'urlload', 'Request',
})


def _norm(name: str) -> str:
    return re.sub(r'[-_.]+', '-', name).lower()


def _req_name(spec: str) -> str:
    match = _REQ.match(spec.strip())
    if match is None:
        raise AssertionError(f'unparsed requirement {spec!r}')
    return match.group(1)


def _const_str_list(node: ast.AST) -> list[str]:
    assert isinstance(node, ast.List), ast.dump(node)
    out: list[str] = []
    for elt in node.elts:
        assert isinstance(elt, ast.Constant) and isinstance(elt.value, str)
        out.append(elt.value)
    return out


def _setup_lists(source: str | None = None) -> tuple[list[str], list[str]]:
    """``install_requires`` names, then every extra name."""
    tree = ast.parse(source if source is not None else SETUP_PY.read_text(encoding='utf-8'))
    required: list[str] = []
    extras: list[str] = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        for keyword in node.keywords:
            if keyword.arg == 'install_requires':
                required.extend(_req_name(spec) for spec in _const_str_list(keyword.value))
            elif keyword.arg == 'extras_require':
                assert isinstance(keyword.value, ast.Dict)
                for value in keyword.value.values:
                    extras.extend(_req_name(spec) for spec in _const_str_list(value))
    if not required and not extras:
        raise AssertionError('setup.py listed no requirements')
    return required, extras


def setup_requirement_names(source: str | None = None) -> list[str]:
    """Direct names from ``install_requires`` and every extra."""
    required, extras = _setup_lists(source)
    return required + extras


def setup_install_requires_names(source: str | None = None) -> list[str]:
    """Direct names from ``install_requires`` only."""
    required, _extras = _setup_lists(source)
    return required


def conda_lockfile_names(text: str) -> list[str]:
    """Package names from a conda ``@EXPLICIT`` lock (URL + md5 lines)."""
    names: list[str] = []
    for line in text.splitlines():
        if not line.startswith('https://'):
            continue
        filename = line.rsplit('/', 1)[-1].split('#', 1)[0]
        for ext in ('.conda', '.tar.bz2'):
            if filename.endswith(ext):
                filename = filename[: -len(ext)]
                break
        parts = filename.split('-')
        # conda: {name}-{version}-{build}. Version is the last dash-group
        # that starts with a digit *before* the build, so libxml2-16-2.14.3-…
        # keeps the numeric name segment.
        if len(parts) < 3 or not parts[-2][:1].isdigit():
            raise AssertionError(f'unparsed lockfile filename {filename!r}')
        names.append('-'.join(parts[:-2]))
    return names


def load_map(path: Path | None = None) -> dict:
    payload = json.loads((path or MAP_JSON).read_text(encoding='utf-8'))
    if not isinstance(payload, dict):
        raise AssertionError('licence map must be a JSON object')
    return payload


def _markdown_table_has_name(text: str, name: str) -> bool:
    """True when ``name`` is a markdown table cell, not a substring."""
    for line in text.splitlines():
        stripped = line.strip()
        if not stripped.startswith('|'):
            continue
        cells = [cell.strip() for cell in stripped.strip('|').split('|')]
        if name in cells:
            return True
    return False


def _imported_modules(tree: ast.AST) -> set[str]:
    imported: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            imported.update(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module:
            imported.add(node.module)
    return imported


def _network_call_names(tree: ast.AST) -> set[str]:
    names: set[str] = set()
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        func = node.func
        if isinstance(func, ast.Name) and func.id in _NETWORK_CALLS:
            names.add(func.id)
        elif isinstance(func, ast.Attribute) and func.attr in _NETWORK_CALLS:
            names.add(func.attr)
    return names


def _local_module_sources(path: Path) -> list[str]:
    """This file plus any repo-local modules it imports (not stdlib / pytest)."""
    seen: set[Path] = set()
    queued = [path.resolve()]
    sources: list[str] = []
    while queued:
        current = queued.pop()
        if current in seen or not current.is_file():
            continue
        seen.add(current)
        text = current.read_text(encoding='utf-8')
        sources.append(text)
        tree = ast.parse(text)
        for module in _imported_modules(tree):
            root = module.split('.', 1)[0]
            if root in {'kenforma', 'tests'}:
                rel = Path(*module.split('.')).with_suffix('.py')
                queued.append((REPO / rel).resolve())
    return sources


def mapped_names(payload: dict) -> set[str]:
    names: set[str] = set()
    for entry in payload.get('entries') or []:
        names.add(_norm(entry['name']))
        for alias in entry.get('lock_names') or []:
            names.add(_norm(alias))
    return names


def spdx_tokens(expr: str) -> list[str]:
    return [part.strip() for part in _SPDX_SPLIT.split(expr) if part.strip()]


#: Linked SPDX tokens that are not GPLv3-compatible.
DEFAULT_DENY = frozenset({
    'GPL-2.0',
    'GPL-2.0-only',
    'SSPL-1.0',
    'LicenseRef-Proprietary',
    'LicenseRef-NVIDIA-CUDA',
})
#: Linked GPL-3.0 tokens: allowed, must be flagged as closed-build blockers.
#: Deprecated ``GPL-3.0`` is here for installed metadata only; map
#: entries must not use it.
DEFAULT_CLOSED_BUILD = frozenset({
    'GPL-3.0',
    'GPL-3.0-only',
    'GPL-3.0-or-later',
})
#: Linked SPDX tokens that are GPLv3-compatible without a closed-build flag.
#: Anything else linked (CDDL, EPL-1.0, a custom LicenseRef-*) is denied.
#: LGPL-2.0, LGPL-2.1, LGPL-3.0 and bare BSD stay on this allow list ONLY
#: so installed package metadata still classifies (pint and sympy report
#: bare BSD). Map entries must not use those ids.
DEFAULT_ALLOW = frozenset({
    '0BSD',
    'Apache-2.0',
    'BSD',
    'BSD-2-Clause',
    'BSD-3-Clause',
    'CC0-1.0',
    'ISC',
    'LGPL-2.0',
    'LGPL-2.0-only',
    'LGPL-2.0-or-later',
    'LGPL-2.1',
    'LGPL-2.1-only',
    'LGPL-2.1-or-later',
    'LGPL-3.0',
    'LGPL-3.0-only',
    'LGPL-3.0-or-later',
    'MIT',
    'OCCT-exception-1.0',
    'PSF-2.0',
    'Zlib',
})
#: Current SPDX ids only on map entries. These five stay on DEFAULT_ALLOW
#: ONLY so installed package metadata still classifies (pint and sympy
#: report bare BSD).
DEPRECATED_MAP_IDS = frozenset({
    'BSD',
    'GPL-3.0',
    'LGPL-2.0',
    'LGPL-2.1',
    'LGPL-3.0',
})


def classify_linked(spdx: str, usage: str, deny: set[str] | None = None,
                    blockers: set[str] | None = None,
                    allow: set[str] | None = None) -> str:
    """``deny``, ``closed_build``, ``allow``, or ``n/a`` (not linked).

    Classification is by SPDX allowlist, not by the optional flag.
    An unknown linked token is denied.
    """
    if usage != 'linked':
        return 'n/a'
    tokens = spdx_tokens(spdx)
    denied = deny if deny is not None else set(DEFAULT_DENY)
    flagged = blockers if blockers is not None else set(DEFAULT_CLOSED_BUILD)
    allowed = allow if allow is not None else set(DEFAULT_ALLOW)
    if any(token in denied for token in tokens):
        return 'deny'
    if any(token in flagged for token in tokens):
        return 'closed_build'
    if tokens and all(token in allowed for token in tokens):
        return 'allow'
    return 'deny'


def denied_linked(spdx: str, usage: str, deny: set[str] | None = None) -> bool:
    return classify_linked(spdx, usage, deny=deny) == 'deny'


def deprecated_map_entry_ids(payload: dict) -> list[str]:
    """Deprecated SPDX tokens used as a map entry's licence id."""
    hits: list[str] = []
    for entry in payload.get('entries') or []:
        for token in spdx_tokens(entry.get('spdx') or ''):
            if token in DEPRECATED_MAP_IDS:
                hits.append(f"{entry['name']} {token}")
    return hits


def _policy_sets(payload: dict) -> tuple[set[str], set[str], set[str]]:
    deny = payload.get('deny_linked_spdx')
    blockers = payload.get('closed_build_blocker_spdx')
    allow = payload.get('allow_linked_spdx')
    return (
        {str(item) for item in deny} if deny is not None else set(DEFAULT_DENY),
        {str(item) for item in blockers} if blockers is not None else set(DEFAULT_CLOSED_BUILD),
        {str(item) for item in allow} if allow is not None else set(DEFAULT_ALLOW),
    )


def coverage_gaps(payload: dict, setup_names: list[str],
                  lock_names_by_file: dict[str, list[str]]) -> list[str]:
    """Names that must appear in the map and do not."""
    mapped = mapped_names(payload)
    gaps: list[str] = []
    for name in setup_names:
        if _norm(name) not in mapped:
            gaps.append(f'requirement {name}')
    roots = {_norm(name) for name in payload.get('lockfile_roots') or []}
    for lock_path, names in lock_names_by_file.items():
        present = {_norm(name) for name in names}
        for root in sorted(roots):
            if root in present and root not in mapped:
                gaps.append(f'lockfile root {root} in {lock_path}')
        for name in names:
            key = _norm(name)
            if key in {_norm(item) for item in setup_names} and key not in mapped:
                gaps.append(f'lockfile package {name} in {lock_path}')
    return gaps


def deny_hits(payload: dict) -> list[str]:
    deny, blockers, allow = _policy_sets(payload)
    hits: list[str] = []
    for entry in payload.get('entries') or []:
        kind = classify_linked(
            entry['spdx'], entry['usage'], deny=deny, blockers=blockers,
            allow=allow,
        )
        if kind == 'deny':
            hits.append(f"{entry['name']} {entry['spdx']} usage={entry['usage']}")
    return hits


def unflagged_closed_build(payload: dict) -> list[str]:
    deny, blockers, allow = _policy_sets(payload)
    missing: list[str] = []
    for entry in payload.get('entries') or []:
        kind = classify_linked(
            entry['spdx'], entry['usage'], deny=deny, blockers=blockers,
            allow=allow,
        )
        if kind == 'closed_build' and not entry.get('closed_build_blocker'):
            missing.append(entry['name'])
    return missing


def _installed_spdx(dist_name: str) -> str | None:
    try:
        from importlib.metadata import PackageNotFoundError, metadata
    except ImportError:  # pragma: no cover
        return None
    try:
        meta = metadata(dist_name)
    except PackageNotFoundError:
        return None
    expr = (meta.get('License-Expression') or '').strip()
    if expr and all(_SPDX_TOKEN.match(token) for token in spdx_tokens(expr)):
        return expr
    license_field = (meta.get('License') or '').strip()
    if license_field and _SPDX_TOKEN.match(license_field):
        return license_field
    return None


class TestTheMapFilesExist:

    def test_json_and_markdown_are_on_disk(self):
        assert MAP_JSON.is_file()
        assert MAP_MD.is_file()
        assert MAP_JSON.stat().st_size > 0
        assert MAP_MD.stat().st_size > 0


class TestTheMapShape:

    def test_required_fields_and_usage(self):
        payload = load_map()
        assert payload['schema'] == 1
        assert payload['requirements_files'] == ['setup.py']
        assert payload['lockfiles']
        policy = payload['policy']
        assert policy['desktop_as_distributed'] == (
            'Apache-2.0 desktop sources; the desktop as distributed is '
            'subject to GPL-3.0 (PyQt6) and AGPL-3.0 (kernel).'
        )
        assert 'GPL-3.0/AGPL-3.0 §13' in policy['gpl3_compatibility']
        assert 'DCO, not a CLA' in policy['closed_commercial']
        entries = payload['entries']
        assert entries
        seen: set[str] = set()
        for entry in entries:
            for key in ('name', 'spdx', 'source', 'usage'):
                assert entry.get(key), key
            assert entry['usage'] in USAGES
            key = _norm(entry['name'])
            assert key not in seen
            seen.add(key)
        assert _norm('PyQt6') in seen
        assert _norm('PyQt6-QScintilla') in seen
        pyqt = next(e for e in entries if e['name'] == 'PyQt6')
        qsci = next(e for e in entries if e['name'] == 'PyQt6-QScintilla')
        assert pyqt['usage'] == 'linked'
        assert qsci['usage'] == 'linked'
        assert pyqt['spdx'] == 'GPL-3.0-only'
        assert qsci['spdx'] == 'GPL-3.0-only'
        occ = next(e for e in entries if e['name'] == 'pythonocc-core')
        occt = next(e for e in entries if e['name'] == 'occt')
        qt = next(e for e in entries if e['name'] == 'Qt')
        assert occ['spdx'] == 'LGPL-3.0-or-later'
        assert occ['usage'] == 'linked'
        assert occt['spdx'] == 'LGPL-2.1-only WITH OCCT-exception-1.0'
        assert occt['usage'] == 'linked'
        assert qt['spdx'] == 'LGPL-3.0-only'
        assert qt['usage'] == 'linked'

    def test_json_policy_lists_match_defaults(self):
        payload = load_map()
        assert set(payload['deny_linked_spdx']) == set(DEFAULT_DENY)
        assert set(payload['closed_build_blocker_spdx']) == set(DEFAULT_CLOSED_BUILD)
        assert set(payload['allow_linked_spdx']) == set(DEFAULT_ALLOW)

    def test_map_entries_reject_deprecated_spdx_ids(self):
        assert deprecated_map_entry_ids(load_map()) == []
        for token in ('LGPL-2.0', 'LGPL-2.1', 'LGPL-3.0', 'GPL-3.0', 'BSD'):
            fake = {
                'entries': [
                    {'name': 'old', 'spdx': token, 'usage': 'linked'},
                ],
            }
            assert deprecated_map_entry_ids(fake) == [f'old {token}']
        assert classify_linked('LGPL-2.0', 'linked') == 'allow'
        assert classify_linked('LGPL-2.1', 'linked') == 'allow'
        assert classify_linked('LGPL-3.0', 'linked') == 'allow'
        assert classify_linked('GPL-3.0', 'linked') == 'closed_build'
        assert classify_linked('BSD', 'linked') == 'allow'

    def test_policy_sentence_is_in_the_markdown(self):
        text = MAP_MD.read_text(encoding='utf-8')
        assert (
            'Apache-2.0 desktop sources; the desktop as distributed is subject '
            'to GPL-3.0 (PyQt6) and AGPL-3.0 (kernel).'
        ) in text
        assert 'pending Andrew' not in text
        assert 'DCO, not a CLA' in text

    def test_markdown_names_every_entry(self):
        payload = load_map()
        text = MAP_MD.read_text(encoding='utf-8')
        missing = [entry['name'] for entry in payload['entries']
                   if not _markdown_table_has_name(text, entry['name'])]
        assert missing == []
        assert _markdown_table_has_name('| Qt | LGPL-3.0-only | linked |', 'Qt')
        assert not _markdown_table_has_name('| PyQt6 | GPL-3.0-only | linked |', 'Qt')

    def test_this_module_does_not_use_the_network(self):
        sources = _local_module_sources(THIS_FILE)
        imported: set[str] = set()
        calls: set[str] = set()
        for source in sources:
            tree = ast.parse(source)
            imported.update(_imported_modules(tree))
            calls.update(_network_call_names(tree))
        assert imported.isdisjoint(_NETWORK_MODULES)
        assert calls == set()
        assert 'socket' in _NETWORK_MODULES


class TestRequirementsAndLockfilesAreMapped:

    def test_setup_py_names_are_in_the_map(self):
        payload = load_map()
        missing = [
            name for name in setup_requirement_names()
            if _norm(name) not in mapped_names(payload)
        ]
        assert missing == []

    def test_named_lockfile_roots_are_in_the_map(self):
        payload = load_map()
        mapped = mapped_names(payload)
        roots = payload['lockfile_roots']
        assert roots
        by_file: dict[str, list[str]] = {}
        for rel in payload['lockfiles']:
            path = REPO / rel
            assert path.is_file(), rel
            by_file[rel] = conda_lockfile_names(path.read_text(encoding='utf-8'))
        present = {_norm(name) for names in by_file.values() for name in names}
        missing_roots = [root for root in roots if _norm(root) not in mapped]
        assert missing_roots == []
        unseen = [root for root in roots if _norm(root) not in present]
        assert unseen == []
        assert coverage_gaps(
            payload, setup_requirement_names(), by_file
        ) == []

    def test_declared_lockfiles_match_the_tree(self):
        payload = load_map()
        assert payload['lockfiles'] == [
            'ci/occ-gate/occ-8.0.1.2.lock',
            'ci/release-libredwg.lock',
        ]

    def test_install_requires_entries_are_linked(self):
        payload = load_map()
        by_name = {_norm(entry['name']): entry for entry in payload['entries']}
        not_linked = []
        for name in setup_install_requires_names():
            entry = by_name.get(_norm(name))
            if entry is None or entry['usage'] != 'linked':
                not_linked.append(name)
        assert not_linked == []


class TestDenyList:

    def test_no_linked_entry_is_on_the_deny_list(self):
        assert deny_hits(load_map()) == []

    def test_linked_gpl3_entries_are_flagged(self):
        assert unflagged_closed_build(load_map()) == []
        payload = load_map()
        flagged = {
            entry['name'] for entry in payload['entries']
            if entry.get('closed_build_blocker')
        }
        assert 'PyQt6' in flagged
        assert 'PyQt6-QScintilla' in flagged

    def test_installed_linked_metadata_is_not_denied(self):
        payload = load_map()
        deny, blockers, allow = _policy_sets(payload)
        hits: list[str] = []
        for entry in payload['entries']:
            if entry['usage'] != 'linked':
                continue
            expr = _installed_spdx(entry['name'])
            if expr and classify_linked(
                expr, 'linked', deny=deny, blockers=blockers, allow=allow,
            ) == 'deny':
                hits.append(f"{entry['name']} installed {expr}")
        assert hits == []


class TestVendoredPaths:

    def test_named_paths_exist(self):
        payload = load_map()
        missing = []
        for entry in payload['entries']:
            rel = entry.get('path')
            if not rel:
                continue
            if not (REPO / rel).is_file():
                missing.append(rel)
            assert entry['usage'] in {'vendored', 'optional'}
        assert missing == []


class TestTheGateFunctions:

    def test_a_missing_requirement_is_a_gap(self):
        payload = load_map()
        gaps = coverage_gaps(payload, ['not-a-real-dep'], {})
        assert gaps == ['requirement not-a-real-dep']

    def test_gpl2_only_linked_is_denied(self):
        fake = {
            'deny_linked_spdx': list(DEFAULT_DENY),
            'closed_build_blocker_spdx': list(DEFAULT_CLOSED_BUILD),
            'entries': [
                {'name': 'old', 'spdx': 'GPL-2.0-only', 'usage': 'linked'},
            ],
        }
        assert deny_hits(fake) == ['old GPL-2.0-only usage=linked']

    def test_proprietary_linked_is_denied(self):
        fake = {
            'deny_linked_spdx': list(DEFAULT_DENY),
            'closed_build_blocker_spdx': list(DEFAULT_CLOSED_BUILD),
            'entries': [
                {
                    'name': 'cuda',
                    'spdx': 'LicenseRef-NVIDIA-CUDA',
                    'usage': 'linked',
                },
            ],
        }
        assert deny_hits(fake) == [
            'cuda LicenseRef-NVIDIA-CUDA usage=linked',
        ]

    def test_sspl_linked_is_denied(self):
        fake = {
            'deny_linked_spdx': list(DEFAULT_DENY),
            'closed_build_blocker_spdx': list(DEFAULT_CLOSED_BUILD),
            'entries': [
                {'name': 'mongo', 'spdx': 'SSPL-1.0', 'usage': 'linked'},
            ],
        }
        assert deny_hits(fake) == ['mongo SSPL-1.0 usage=linked']

    def test_unknown_linked_licence_is_denied(self):
        fake = {
            'deny_linked_spdx': list(DEFAULT_DENY),
            'closed_build_blocker_spdx': list(DEFAULT_CLOSED_BUILD),
            'allow_linked_spdx': list(DEFAULT_ALLOW),
            'entries': [
                {'name': 'odd', 'spdx': 'CDDL-1.0', 'usage': 'linked'},
            ],
        }
        assert deny_hits(fake) == ['odd CDDL-1.0 usage=linked']

    def test_gpl3_linked_is_allowed_with_flag(self):
        fake = {
            'deny_linked_spdx': list(DEFAULT_DENY),
            'closed_build_blocker_spdx': list(DEFAULT_CLOSED_BUILD),
            'entries': [
                {
                    'name': 'pyqt',
                    'spdx': 'GPL-3.0-only',
                    'usage': 'linked',
                    'closed_build_blocker': True,
                },
            ],
        }
        assert deny_hits(fake) == []
        assert unflagged_closed_build(fake) == []
        unflagged = {
            'deny_linked_spdx': list(DEFAULT_DENY),
            'closed_build_blocker_spdx': list(DEFAULT_CLOSED_BUILD),
            'entries': [
                {'name': 'pyqt', 'spdx': 'GPL-3.0-only', 'usage': 'linked'},
            ],
        }
        assert deny_hits(unflagged) == []
        assert unflagged_closed_build(unflagged) == ['pyqt']

    def test_lgpl_and_mit_linked_are_allowed(self):
        fake = {
            'deny_linked_spdx': list(DEFAULT_DENY),
            'closed_build_blocker_spdx': list(DEFAULT_CLOSED_BUILD),
            'allow_linked_spdx': list(DEFAULT_ALLOW),
            'entries': [
                {'name': 'occ', 'spdx': 'LGPL-3.0-or-later', 'usage': 'linked'},
                {'name': 'ezdxf', 'spdx': 'MIT', 'usage': 'linked'},
            ],
        }
        assert deny_hits(fake) == []
        assert unflagged_closed_build(fake) == []

    def test_lockfile_root_missing_from_map_is_a_gap(self):
        payload = {
            'lockfile_roots': ['occt'],
            'entries': [],
        }
        gaps = coverage_gaps(payload, [], {'ci/occ.lock': ['occt', 'libgcc']})
        assert gaps == ['lockfile root occt in ci/occ.lock']

    def test_conda_name_parse_keeps_dashed_names(self):
        text = (
            '@EXPLICIT\n'
            'https://conda.anaconda.org/conda-forge/linux-64/'
            'pythonocc-core-8.0.1.2-all_hda4a682_200.conda#abc\n'
            'https://conda.anaconda.org/conda-forge/noarch/'
            'font-ttf-dejavu-sans-mono-2.37-hab24e00_0.tar.bz2#def\n'
        )
        assert conda_lockfile_names(text) == [
            'pythonocc-core',
            'font-ttf-dejavu-sans-mono',
        ]
        numeric = (
            '@EXPLICIT\n'
            'https://conda.anaconda.org/conda-forge/linux-64/'
            'libxml2-16-2.14.3-h0bb5348_0.conda#abc\n'
        )
        assert conda_lockfile_names(numeric) == ['libxml2-16']


def test_setup_requirement_parser_reads_both_lists():
    source = (
        'from setuptools import setup\n'
        'setup(\n'
        "    install_requires=['pint', 'ezdxf>=1.1,<2'],\n"
        "    extras_require={'ui': ['PyQt6', 'jax[cuda12]']},\n"
        ')\n'
    )
    assert setup_requirement_names(source) == ['pint', 'ezdxf', 'PyQt6', 'jax']
    assert setup_install_requires_names(source) == ['pint', 'ezdxf']


@pytest.mark.parametrize('token,kind', [
    ('GPL-2.0-only', 'deny'),
    ('SSPL-1.0', 'deny'),
    ('LicenseRef-NVIDIA-CUDA', 'deny'),
    ('GPL-3.0', 'closed_build'),
    ('', 'deny'),
    ('CDDL-1.0', 'deny'),
    ('EPL-1.0', 'deny'),
    ('LicenseRef-Custom', 'deny'),
    ('MIT AND CDDL-1.0', 'deny'),
    ('GPL-3.0-only', 'closed_build'),
    ('GPL-3.0-or-later', 'closed_build'),
    ('LGPL-3.0', 'allow'),
    ('LGPL-3.0-or-later', 'allow'),
    ('LGPL-2.1-only WITH OCCT-exception-1.0', 'allow'),
    ('MIT', 'allow'),
    ('BSD', 'allow'),
    ('BSD-3-Clause AND 0BSD AND MIT AND Zlib AND CC0-1.0', 'allow'),
])
def test_classify_tokens(token, kind):
    assert classify_linked(token, 'linked') == kind
    assert classify_linked(token, 'optional') == 'n/a'


def test_extras_via_names_every_extra_that_lists_the_package():
    """#4462 QA2 NIT: a package in several extras names each one in ``via``."""
    tree = ast.parse(SETUP_PY.read_text(encoding='utf-8'))
    by_name: dict[str, set[str]] = {}
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        for keyword in node.keywords:
            if keyword.arg != 'extras_require':
                continue
            for key, value in zip(keyword.value.keys, keyword.value.values):
                for spec in _const_str_list(value):
                    by_name.setdefault(_norm(_req_name(spec)), set()).add(key.value)
    entries = {_norm(e['name']): e for e in load_map()['entries']}
    text = MAP_MD.read_text(encoding='utf-8')
    gaps = []
    for name, extras in sorted(by_name.items()):
        entry = entries.get(name)
        if entry is None or not entry.get('via', '').startswith('extras_require.'):
            continue
        for extra in sorted(extras):
            if f'extras_require.{extra}' not in entry['via']:
                gaps.append((entry['name'], extra))
    assert gaps == []
    # #4476 FU NIT: every Optional extras row's Extra cell names each extra
    # that lists the package, so a stale cell (gmsh, PyYAML, ...) goes red.
    section = text.split('## Optional extras', 1)[1]
    cells = {}
    for line in section.splitlines():
        if line.startswith('## '):
            break
        if not line.startswith('| ') or line.startswith(('| Name |', '| --- |')):
            continue
        parts = [part.strip() for part in line.split('|')]
        cells[_norm(parts[1])] = parts[3]
    stale = []
    for name, extras in sorted(by_name.items()):
        if name not in cells:
            continue
        want = ', '.join(sorted(extras))
        if cells[name] != want:
            stale.append((name, cells[name], want))
    assert stale == []
    assert {'gmsh', 'pyyaml'} <= set(cells)
