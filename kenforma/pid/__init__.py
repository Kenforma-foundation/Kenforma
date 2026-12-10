"""P&ID toolchain: tag register, connection graph, generated Lists and sheets.

Importing this package does not import ``networkx``, Graphviz, or pyDEXPI.
Those load on first use from ``python -m kenforma.pid`` (or from a public
function that needs them). Install the optional extra::

    pip install 'kenforma[pid]'

Public names are resolved lazily so ``import kenforma`` and the existing
test suite never load this package.
"""

from __future__ import annotations

__all__ = [
    'ChangelogRewriteError',
    'CheckIssue',
    'PidError',
    'PidProject',
    'build_pass',
    'check_pass',
    'diff_passes',
    'freeze_pass',
    'load_project',
    'main',
    'new_pass',
]


def __getattr__(name: str):
    if name == 'main':
        from kenforma.pid.cli import main
        return main
    if name in {'PidError', 'ChangelogRewriteError'}:
        from kenforma.pid.errors import ChangelogRewriteError, PidError
        return {'PidError': PidError, 'ChangelogRewriteError': ChangelogRewriteError}[name]
    if name in {'PidProject', 'load_project'}:
        from kenforma.pid.model import PidProject, load_project
        return {'PidProject': PidProject, 'load_project': load_project}[name]
    if name == 'CheckIssue':
        from kenforma.pid.checks import CheckIssue
        return CheckIssue
    if name in {'build_pass', 'check_pass', 'diff_passes', 'freeze_pass', 'new_pass'}:
        from kenforma.pid import cycle
        return getattr(cycle, name)
    raise AttributeError(f'module {__name__!r} has no attribute {name}')


def __dir__():
    return sorted({*globals(), *__all__})
