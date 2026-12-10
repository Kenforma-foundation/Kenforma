"""The TJ-T8 turbojet fixture under ``tests/fixtures/micro_turbojet/``.

The shipped teaching copy is ``examples/micro_turbojet/``. The 22
``.kenforma`` blobs plus ``airfoils.py`` must match that folder
(``tests/test_micro_turbojet.py::TestTheExampleMatchesTheFixture``).
The 22 blobs are pinned in ``tests.clash_pins.TURBOJET_BLOBS`` to
``TURBOJET_FIXTURE_PIN``. ``airfoils.py`` (the per-row hub/mid/tip
table) and ``airfoil_sections.png`` sit beside those blobs and are
not a 23rd pin.
"""

from __future__ import annotations

from pathlib import Path

from tests.clash_pins import TURBOJET_BLOBS

TURBOJET_DIR = Path(__file__).resolve().parent / 'fixtures' / 'micro_turbojet'
TURBOJET_ASSEMBLY = TURBOJET_DIR / 'micro_turbojet.kenforma'


def turbojet_paths():
    """The 22 pinned files, or an empty list when the copy is missing."""
    if not TURBOJET_DIR.is_dir():
        return []
    return [TURBOJET_DIR / name for name in TURBOJET_BLOBS]


def load_turbojet():
    """Run the stand-in assembly. Caller must have pythonocc-core."""
    from kenforma.runner import KenformaRunner

    result = KenformaRunner(verbose=False).run(str(TURBOJET_ASSEMBLY))
    if not result.success or result.assembly is None:
        raise AssertionError(
            'turbojet fixture failed to run: '
            f'{getattr(result, "errors", None)}'
        )
    return result
