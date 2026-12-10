"""Solving the assembly with the picked mate in it — kenforma.ui.mate_preview.

Andrew chose the slow honest preview: solve the whole assembly. These
tests do not need a solver — the interesting half is what the outcome
*says*, and the run is driven through a fake runner so the whole file
runs on the cloud tier with no OpenCASCADE.
"""

from dataclasses import dataclass, field
from pathlib import Path

from kenforma.ui.mate_controller import KIND_COINCIDENT, MateSession
from kenforma.ui.mate_preview import (
    FAILED,
    REFUSED,
    SOLVED,
    UNCONVERGED,
    busy_message,
    describe_solve,
    leftover_previews,
    preview,
    slackened,
)
from kenforma.ui.picking import FacePick

EXAMPLES = Path(__file__).resolve().parent.parent / 'examples'
BOLT_STACK = (EXAMPLES / 'bolt_stack.kenforma').read_text(encoding='utf-8')


@dataclass
class FakeSolve:
    converged:  bool = True
    residual:   float = 1e-12
    residuals:  dict = field(default_factory=dict)


@dataclass
class FakeResult:
    success: bool = True
    errors:  list = field(default_factory=list)
    assembly_solve_result: object = None


class FakeRunner:
    """Records the source it was handed and the path it was told it is.

    ``run_source(text, path)`` is the whole contract now. It used to be
    ``run(path)`` over a file the preview wrote beside the original,
    which is why this fake read the text back off disk: there was no
    other way to see what had been run. Nothing is written any more, so
    the source arrives directly.
    """

    def __init__(self, result=None, capture=False):
        self.result  = result if result is not None else FakeResult()
        self.paths   = []
        self.sources = []
        self._capture = capture

    def run_source(self, source, file_path='<unsaved>'):
        self.paths.append(Path(file_path))
        self.sources.append(source)
        return self.result


def request(kind=KIND_COINCIDENT, **kw):
    s = MateSession()
    s.pick(FacePick('plate_bottom', 'Plate.top'))
    s.pick(FacePick('plate_top', 'Plate.bottom'))
    return s.choose(kind, **kw)


REQ = request()


# ── Reading a solve ───────────────────────────────────────────────────────────

def test_a_converged_solve_says_the_mate_solves():
    got = describe_solve(REQ, FakeSolve(residuals={REQ.name: 2e-13}))
    assert got.status == SOLVED
    assert got.message == f'{REQ.name} solves'
    assert f'{REQ.name}: residual 2.00e-13' in got.detail


def test_an_unconverged_solve_names_the_rms():
    got = describe_solve(REQ, FakeSolve(converged=False, residual=3.5e-3))
    assert got.status == UNCONVERGED
    assert 'does not solve' in got.message
    assert '3.50e-03' in got.message


def test_a_model_that_solved_before_and_does_not_now_says_so():
    """The comparison is the point: 'does not solve' reads very
    differently when it solved a moment ago."""
    got = describe_solve(REQ, FakeSolve(converged=False, residual=1e-2),
                         before=FakeSolve(converged=True))
    assert 'it did before' in got.message
    assert got.regressed


def test_a_mate_that_solves_while_slackening_others_is_not_reported_as_fine():
    """Converging is not the whole answer — the danger is a mate that
    solves by quietly letting three others go."""
    before = FakeSolve(residuals={'x_align': 1e-14, 'y_align': 1e-14})
    after = FakeSolve(residuals={REQ.name: 1e-13, 'x_align': 4e-3,
                                 'y_align': 2e-3})
    got = describe_solve(REQ, after, before=before)
    assert got.status == SOLVED
    assert got.regressed
    assert '2 other mates no longer hold' in got.message
    assert 'Slackened by this mate: x_align, y_align' in got.detail


def test_one_slackened_mate_reads_as_singular():
    before = FakeSolve(residuals={'x_align': 1e-14})
    after = FakeSolve(residuals={REQ.name: 1e-13, 'x_align': 4e-3})
    got = describe_solve(REQ, after, before=before)
    assert '1 other mate no longer holds' in got.message


def test_numerical_noise_is_not_called_a_regression():
    """1e-15 to 1e-13 is a mate that is satisfied either way."""
    before = FakeSolve(residuals={'x_align': 1e-15})
    after = FakeSolve(residuals={REQ.name: 1e-13, 'x_align': 1e-13})
    got = describe_solve(REQ, after, before=before)
    assert not got.regressed
    assert 'Slackened' not in got.detail


def test_the_detail_lists_this_mate_first_then_the_worst_others():
    after = FakeSolve(residuals={REQ.name: 1e-9, 'a': 5e-4, 'b': 9e-4,
                                 'c': 1e-6})
    lines = describe_solve(REQ, after).detail.split('\n')
    assert lines[0].startswith(REQ.name)
    assert lines[1].startswith('b')          # 9e-4, the worst of the rest
    assert lines[2].startswith('a')


def test_the_detail_stops_rather_than_printing_forty_mates():
    after = FakeSolve(residuals={f'm{i}': 1e-3 * (i + 1) for i in range(40)})
    assert len(describe_solve(REQ, after).detail.split('\n')) <= 5


def test_residuals_that_are_not_numbers_are_ignored_not_crashed_on():
    after = FakeSolve(residuals={REQ.name: 1e-13, 'bad': None,
                                 'worse': 'nan-ish'})
    got = describe_solve(REQ, after)
    assert got.status == SOLVED
    assert 'bad' not in got.detail


def test_a_solve_object_with_no_residuals_still_reads():
    got = describe_solve(REQ, FakeSolve(residuals=None))
    assert got.status == SOLVED


def test_slackened_needs_the_mate_to_be_in_both_solves():
    assert slackened({'gone': 1e-14}, {'other': 1.0}) == []


def test_the_busy_message_says_what_is_being_waited_on():
    assert busy_message(REQ) == f'Solving the assembly with {REQ.name}…'


# ── Running the candidate ─────────────────────────────────────────────────────

def test_the_candidate_is_run_as_the_original_path(tmp_path):
    """An assembly's insert() resolves against the path the run is told
    it has, so the candidate is run *as* the original — which is how it
    finds its own parts. It used to be run from a sibling file for the
    same reason; run_source honours the path now."""
    path = tmp_path / 'bolt_stack.kenforma'
    path.write_text(BOLT_STACK, encoding='utf-8')
    runner = FakeRunner(FakeResult(assembly_solve_result=FakeSolve()))

    got = preview(BOLT_STACK, REQ, path, runner)

    assert got.status == SOLVED
    assert runner.paths[0] == path
    assert f'name={REQ.name!r}' in runner.sources[0]
    assert 'mate_coincident' in runner.sources[0]


def test_nothing_at_all_is_written_beside_the_original(tmp_path):
    """The sibling candidate is gone, not merely cleaned up: a crash
    mid-preview used to leave a dotfile in the author's git tree."""
    path = tmp_path / 'bolt_stack.kenforma'
    path.write_text(BOLT_STACK, encoding='utf-8')
    preview(BOLT_STACK, REQ, path, FakeRunner())
    assert list(tmp_path.iterdir()) == [path]


def test_the_original_file_is_never_written(tmp_path):
    path = tmp_path / 'bolt_stack.kenforma'
    path.write_text(BOLT_STACK, encoding='utf-8')
    preview(BOLT_STACK, REQ, path, FakeRunner())
    assert path.read_text(encoding='utf-8') == BOLT_STACK


def test_a_run_that_raises_leaves_nothing_behind_either(tmp_path):
    class Exploding:
        def run_source(self, source, file_path='<unsaved>'):
            raise RuntimeError('solver exploded')

    path = tmp_path / 'bolt_stack.kenforma'
    path.write_text(BOLT_STACK, encoding='utf-8')
    got = preview(BOLT_STACK, REQ, path, Exploding())
    assert got.status == FAILED
    assert 'solver exploded' in got.message
    assert list(tmp_path.iterdir()) == [path]


def test_the_accepted_source_is_the_candidate_that_was_run(tmp_path):
    path = tmp_path / 'bolt_stack.kenforma'
    path.write_text(BOLT_STACK, encoding='utf-8')
    runner = FakeRunner(FakeResult(assembly_solve_result=FakeSolve()))
    got = preview(BOLT_STACK, REQ, path, runner)
    assert got.source == runner.sources[0]
    assert got.acceptable


def test_a_run_that_fails_is_reported_with_its_errors_and_nothing_to_accept():
    got = preview(BOLT_STACK, REQ, EXAMPLES / 'bolt_stack.kenforma',
                  FakeRunner(FakeResult(success=False,
                                        errors=['NameError: furlong'])))
    assert got.status == FAILED
    assert 'does not run' in got.message
    assert 'NameError: furlong' in got.detail
    assert not got.acceptable
    assert got.source == ''


def test_a_refused_edit_never_reaches_the_runner(tmp_path):
    """A gesture that cannot be written as text is refused, not
    half-applied — so there is nothing to run and nothing to accept."""
    path = tmp_path / 'part.kenforma'
    path.write_text('x = 1\n', encoding='utf-8')
    runner = FakeRunner()
    got = preview('x = 1\n', REQ, path, runner)
    assert got.status == REFUSED
    assert not got.acceptable
    assert runner.paths == []


def test_an_unconverged_run_is_still_acceptable():
    """An author part-way through constraining an assembly should be
    able to write the mate anyway; the file is valid."""
    got = preview(BOLT_STACK, REQ, EXAMPLES / 'bolt_stack.kenforma',
                  FakeRunner(FakeResult(
                      assembly_solve_result=FakeSolve(converged=False,
                                                      residual=1e-2))))
    assert got.status == UNCONVERGED
    assert got.acceptable


def test_a_result_with_no_solve_is_not_reported_as_a_failure():
    got = preview(BOLT_STACK, REQ, EXAMPLES / 'bolt_stack.kenforma',
                  FakeRunner(FakeResult(assembly_solve_result=None)))
    assert got.status == SOLVED
    assert 'no solve to report' in got.message
    assert got.acceptable


def test_a_directory_that_cannot_be_written_no_longer_stops_a_preview(
        tmp_path):
    """This used to fail with "Could not write a preview beside …",
    because the candidate was a file. Nothing is written now, so a
    read-only directory — a checkout on a read-only mount, a part under
    a locked path — costs the preview nothing."""
    path = tmp_path / 'nowhere' / 'bolt_stack.kenforma'
    got = preview(BOLT_STACK, REQ, path, FakeRunner())
    assert got.status == SOLVED
    assert not (tmp_path / 'nowhere').exists()


# ── Sweeping up after a crash ─────────────────────────────────────────────────

def test_a_leftover_preview_from_a_killed_process_is_found(tmp_path):
    path = tmp_path / 'bolt_stack.kenforma'
    path.write_text(BOLT_STACK, encoding='utf-8')
    stray = tmp_path / '.bolt_stack.preview.4212.kenforma'
    stray.write_text('', encoding='utf-8')
    assert leftover_previews(path) == [stray]


def test_the_sweep_does_not_claim_the_authors_own_files(tmp_path):
    path = tmp_path / 'bolt_stack.kenforma'
    path.write_text(BOLT_STACK, encoding='utf-8')
    (tmp_path / 'bolt_stack_preview.kenforma').write_text('', encoding='utf-8')
    (tmp_path / '.hidden.kenforma').write_text('', encoding='utf-8')
    assert leftover_previews(path) == []


def test_a_refusal_names_the_fix_and_carries_no_candidate():
    got = preview('x = 1\n', REQ, 'part.kenforma', FakeRunner())
    assert got.status == REFUSED
    assert got.source == ''
    assert 'no Assembly' in got.message
    assert got.detail                              # the fix, not an empty box
