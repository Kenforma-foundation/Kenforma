"""
``KenformaRunner.run_source`` — running a buffer as if it were a file.

The UI runs the editor's text, not the file on disk: an unsaved
document, and the mate preview, which runs a candidate the author has
not accepted yet. Both need every relative path in that text to resolve
the way it would in a real run.

It used to write a ``NamedTemporaryFile`` in the system temp directory
and run *that*, so ``insert('mount_plate.kenforma')`` looked in ``/tmp``
and found nothing, and ``file_path`` was patched onto the result
afterwards for display. ``kenforma/ui/mate_preview.py`` worked around it
by writing its own sibling file beside the original — with a leading dot
and the pid, swept up after a crash. A run also used to read a part's
auto-assigned hue and write it back into the source file. Both writes
are gone. The hue stays on the part, chosen from its name, and a run
of a buffer must not replace the file the user has not saved.
"""

import shutil
from pathlib import Path

import pytest

from kenforma.runner import KenformaRunner

EXAMPLES = Path(__file__).parent.parent / 'examples'

#: A path that looks like a saved document and does not exist. With
#: ``source=`` given, nothing reads it and nothing creates it.
A_REAL_LOOKING_PATH = '/srv/projects/widget/widget.kenforma'


@pytest.fixture(scope='module')
def plate_source():
    """mount_plate's text with any ``color_hue`` line removed.

    This is the shape a run used to rewrite. The hue now stays on the
    part and the text is only here so a run of it still builds.
    """
    import re
    text = (EXAMPLES / 'mount_plate.kenforma').read_text(encoding='utf-8')
    text = re.sub(r'^\s*color_hue.*\n', '', text, flags=re.M)
    assert 'color_hue' not in text
    return text


@pytest.fixture
def assembly_dir(tmp_path):
    """bolt_stack beside the two parts it inserts, relatively."""
    for name in ('bolt_stack.kenforma', 'mount_plate.kenforma',
                 'bolt.kenforma'):
        shutil.copy(EXAMPLES / name, tmp_path / name)
    return tmp_path


# ── The path is where the source *is* ─────────────────────────────────────────

def test_relative_inserts_resolve_against_the_given_path(assembly_dir):
    """The whole point. insert('mount_plate.kenforma') is resolved
    against the directory of the file being executed."""
    path = assembly_dir / 'bolt_stack.kenforma'
    result = KenformaRunner().run_source(
        path.read_text(encoding='utf-8'), str(path))

    assert result.success, result.errors
    assert result.assembly is not None
    assert [i.name for i in result.assembly.instances][:2] == \
        ['plate_bottom', 'plate_top']


def test_the_inserts_are_looked_for_beside_the_given_path(assembly_dir,
                                                          tmp_path):
    """The negative half: it really is the path doing the resolving, not
    the working directory the process happens to be in.

    A missing insert is an error on the result rather than a failed run
    — the assembly collects them — so the error text is what says where
    it looked, and it names the empty directory, not this one.
    """
    elsewhere = tmp_path / 'elsewhere'
    elsewhere.mkdir()
    source = (assembly_dir / 'bolt_stack.kenforma').read_text(encoding='utf-8')

    result = KenformaRunner().run_source(
        source, str(elsewhere / 'bolt_stack.kenforma'))

    reported = ' '.join(str(e) for e in result.errors)
    assert 'not found' in reported
    assert str(elsewhere) in reported
    assert str(assembly_dir / 'mount_plate.kenforma') not in reported


def test_the_result_carries_the_path_it_was_given(assembly_dir):
    path = assembly_dir / 'bolt_stack.kenforma'
    result = KenformaRunner().run_source(
        path.read_text(encoding='utf-8'), str(path))
    assert result.file_path == str(path)


def test_an_unsaved_document_still_runs(plate_source):
    """No path to resolve against; the default has to keep working."""
    result = KenformaRunner().run_source(plate_source)
    assert result.success, result.errors
    assert result.file_path == '<unsaved>'


# ── Nothing is written ────────────────────────────────────────────────────────

def test_the_file_at_that_path_is_not_touched(assembly_dir):
    path = assembly_dir / 'bolt_stack.kenforma'
    before = path.read_bytes()
    edited = path.read_text(encoding='utf-8') + '\n# an unsaved edit\n'

    KenformaRunner().run_source(edited, str(path))

    assert path.read_bytes() == before


def test_nothing_new_appears_beside_it(assembly_dir):
    """The sibling candidate file is gone, not merely tidied away."""
    path = assembly_dir / 'bolt_stack.kenforma'
    before = sorted(p.name for p in assembly_dir.iterdir())

    KenformaRunner().run_source(path.read_text(encoding='utf-8'), str(path))

    assert sorted(p.name for p in assembly_dir.iterdir()) == before


def test_a_path_that_does_not_exist_is_not_created(tmp_path, plate_source):
    missing = tmp_path / 'no' / 'such' / 'widget.kenforma'
    KenformaRunner().run_source(plate_source, str(missing))
    assert not missing.exists()
    assert not (tmp_path / 'no').exists()


def test_a_supplied_source_does_not_create_the_file(plate_source):
    """A buffer ahead of the disk. The path looks like a saved document
    and does not exist; running the buffer must not create it."""
    result = KenformaRunner().run_source(plate_source, A_REAL_LOOKING_PATH)

    assert result.success, result.errors
    assert result.part is not None
    assert not Path(A_REAL_LOOKING_PATH).exists()


def test_run_still_reads_the_file_when_no_source_is_given(assembly_dir):
    path = assembly_dir / 'bolt_stack.kenforma'
    result = KenformaRunner().run(str(path))
    assert result.success, result.errors
    assert result.assembly is not None


def test_a_missing_file_is_still_an_error_when_reading_from_disk(tmp_path):
    result = KenformaRunner().run(str(tmp_path / 'nope.kenforma'))
    assert not result.success
    assert any('File not found' in e for e in result.errors)
