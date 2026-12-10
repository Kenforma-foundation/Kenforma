"""
scripts/collaboration_demo.py
=============================
The pull-based collaboration walkthrough, as a runnable script.

Builds two throwaway git repositories in a temporary directory — one
"structures team" repo that owns a part, one "engine team" repo whose
assembly pins it — then walks the pull workflow end to end and prints
what each step does::

    python scripts/collaboration_demo.py

Nothing here touches the network, your home directory, or any repo you
care about: the remotes are ``file://`` URLs into the temporary
directory, and the cache is redirected there too. It is safe to run on
any machine with git, and it is deleted on the way out unless you pass
``--keep``.

The prose version, with the output and the export-control rules, is
``docs/collaboration-walkthrough.md``. This script is what keeps that
document honest: ``tests/test_collaboration_demo.py`` runs it.
"""

from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

BRACKET_PART = '''\
# ═══════════════════════════════════════════════════════════
# PART:           l_bracket.kenforma
# Author:         Structures team
# Description:    L-bracket, 60 × 40 × 6 mm
#
# Classification: UNCONTROLLED
# ═══════════════════════════════════════════════════════════
from kenforma.units import UnitSystem, mm, degree
from kenforma.part  import Part, Material
from kenforma.color import ColorRegistry

units = UnitSystem('mm', 'degree')
reg   = ColorRegistry()

THICK = 6.0 * mm

part = Part(name='l_bracket', units=units, material=Material.aluminum(),
            registry=reg, color_hue=210.0)


@part.sketch(part.XY_plane)
def plate(sk):
    sk.polyline([(0, 0), (60, 0), (60, 40), (0, 40)] * mm, name='outline')
    return sk


Plate = part.extrude(plate, depth=THICK, name='Plate')
'''

ASSEMBLY = '''\
# ═══════════════════════════════════════════════════════════
# ASSEMBLY:       mount.kenforma
# Description:    Engine mount. The bracket is the structures team's
#                 part, pinned to their release tag.
#
# Classification: UNCONTROLLED
# ═══════════════════════════════════════════════════════════
from kenforma.units    import UnitSystem, mm, degree
from kenforma.assembly import Assembly
from kenforma.collab   import RemotePart

units = UnitSystem('mm', 'degree')

assembly = Assembly(name='mount', units=units, base_path=__file__)

bracket_pin = RemotePart(
    url  = {url!r},   # the structures team's repo
    path = 'parts/l_bracket.kenforma',
    ref  = 'release-1',
    name = 'bracket',
)

bracket = assembly.insert(bracket_pin)
bracket.fixed()
'''


#: The same bracket, declared controlled. Synthetic geometry with an
#: ITAR header — there is nothing controlled in it — so the demo can show
#: the export-control boundary refusing a pull without anyone needing a
#: real controlled part to see the rule work.
CONTROLLED_PART = (
    BRACKET_PART
    .replace('Classification: UNCONTROLLED', 'Classification: ITAR CONTROLLED')
    .replace('Structures team', 'Structures team (controlled)')
    .replace('l_bracket', 'nozzle_liner')
)


def _ensure_kenforma_importable() -> None:
    """Work from a fresh checkout, installed or not.

    A walkthrough a reader follows should not fail on step one because
    they have not run `pip install -e .` yet.
    """
    try:
        import kenforma            # noqa: F401
    except ImportError:
        sys.path.insert(0, str(Path(__file__).resolve().parent.parent))


def _git(repo: Path, *args: str) -> str:
    """Run one git command in a throwaway repo, with a fixed identity."""
    result = subprocess.run(
        ['git', '-c', 'user.email=demo@example.invalid',
         '-c', 'user.name=kenforma demo', *args],
        cwd=repo, capture_output=True, text=True,
    )
    if result.returncode != 0:
        raise SystemExit(
            f'git {" ".join(args)} failed in {repo}:\n{result.stderr}'
        )
    return result.stdout.strip()


def _kenforma(*args: str) -> int:
    """Run the kenforma CLI in-process and echo what the user would see."""
    from kenforma.runner import main

    argv = list(args)
    print(f'\n$ kenforma {" ".join(argv)}')
    saved = sys.argv
    sys.argv = ['kenforma', *argv]
    try:
        main()
    except SystemExit as e:
        return int(e.code or 0)
    finally:
        sys.argv = saved
    return 0


def _step(number: int, title: str) -> None:
    print(f'\n{"─" * 68}\n{number}. {title}\n{"─" * 68}')


def build_workspace(root: Path) -> dict:
    """Create the two repositories and the assembly that pins across them."""
    upstream = root / 'brackets-repo'
    (upstream / 'parts').mkdir(parents=True)
    _git(upstream, 'init', '--quiet', '-b', 'main')
    (upstream / 'parts' / 'l_bracket.kenforma').write_text(
        BRACKET_PART, encoding='utf-8',
    )
    (upstream / 'parts' / 'nozzle_liner.kenforma').write_text(
        CONTROLLED_PART, encoding='utf-8',
    )
    _git(upstream, 'add', '-A')
    _git(upstream, 'commit', '--quiet', '-m', 'l_bracket: first release')
    _git(upstream, 'tag', 'release-1')

    consumer = root / 'engine-repo'
    consumer.mkdir(parents=True)
    assembly = consumer / 'mount.kenforma'
    assembly.write_text(ASSEMBLY.format(url=f'file://{upstream}'),
                        encoding='utf-8')

    controlled_assembly = consumer / 'uncontrolled_mount.kenforma'
    controlled_assembly.write_text(
        ASSEMBLY.format(url=f'file://{upstream}')
                .replace('mount.kenforma', 'uncontrolled_mount.kenforma')
                .replace('parts/l_bracket.kenforma',
                         'parts/nozzle_liner.kenforma'),
        encoding='utf-8',
    )

    return {
        'upstream':  upstream,
        'consumer':  consumer,
        'assembly':  assembly,
        'controlled_assembly': controlled_assembly,
        'release_1': _git(upstream, 'rev-parse', 'HEAD'),
    }


def run_demo(root: Path) -> dict:
    """The walkthrough. Returns the workspace for a caller that inspects it."""
    _ensure_kenforma_importable()
    workspace = build_workspace(root)
    assembly = str(workspace['assembly'])

    # Keep every byte of this demo inside `root`.
    os.environ['KENFORMA_CACHE_DIR'] = str(root / 'cache')

    _step(1, 'What the assembly pins, before anything is fetched')
    print('The pin names a repo, a path and a ref. It has no commit yet,\n'
          'so there is nothing to build against.')
    _kenforma('pull', assembly, '--status')

    _step(2, 'Running it now fails, and says how to fix it')
    print('Resolving a remote part reads the local cache and never fetches:\n'
          'a run must not surprise you with a network call.')
    _kenforma('run', assembly)

    _step(3, 'Pull, and record what was pulled')
    print('--update resolves the ref to a commit and writes the commit, the\n'
          'content hash and the classification back into the pin.')
    _kenforma('pull', assembly, '--update')
    print('\nThe pin in mount.kenforma now reads:\n')
    source = workspace['assembly'].read_text(encoding='utf-8')
    start = source.index('bracket_pin = RemotePart(')
    print('    ' + source[start:source.index(')', start) + 1]
          .replace('\n', '\n    '))

    _step(4, 'The assembly builds')
    _kenforma('run', assembly)

    _step(5, 'A second pull touches nothing')
    print('The commit is already cached, so this is offline and instant.\n'
          'It also re-verifies: content hash and classification must still\n'
          'match the pin.')
    _kenforma('pull', assembly)

    _step(6, 'What a teammate sees')
    print('They clone the engine repo, get the pin in the file, and run one\n'
          'command to get exactly the bracket you built against — not the\n'
          'tip of the branch, the commit you pinned.')
    _kenforma('pull', assembly, '--status')

    _step(7, 'The export-control boundary')
    print('The same repo also publishes a controlled part. This assembly\n'
          'declares itself UNCONTROLLED, so pulling that part into it is\n'
          'refused — with no flag to override, only a header to declare.')
    _kenforma('pull', str(workspace['controlled_assembly']), '--update')

    return workspace


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        '--keep', action='store_true',
        help='Leave the temporary workspace on disk and print its path.',
    )
    args = parser.parse_args()

    root = Path(tempfile.mkdtemp(prefix='kenforma-collab-demo-'))
    try:
        run_demo(root)
        print(f'\n{"─" * 68}')
        if args.keep:
            print(f'Workspace kept at {root}')
        else:
            print('Workspace removed. Pass --keep to inspect it.')
    finally:
        if not args.keep:
            shutil.rmtree(root, ignore_errors=True)
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
