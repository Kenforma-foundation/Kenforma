"""Assembly.solve: a follow-up error after a failed solve does not hide it.

#3724 N5. On main the post-solve host follow and external-reference
rebuild ran in a ``finally``, so an error there replaced the solve's own
error and skipped the rebuild. Plain tier, no display mark.
"""
from __future__ import annotations

import pytest

import kenforma.assembly as asm_mod
import kenforma.assembly.solver as solver_mod
from kenforma.assembly import FOLLOW_AFTER_FAILED_SOLVE, Assembly
from kenforma.units import UnitSystem, degree, mm


class SolveBoom(RuntimeError):
    pass


class FollowBoom(ValueError):
    pass


class RebuildBoom(KeyError):
    pass


def _asm():
    return Assembly(name='asm', units=UnitSystem(length=mm, angle=degree))


@pytest.fixture
def calls(monkeypatch):
    seen = []

    def follow(assembly):
        seen.append('follow')

    def rebuild(assembly):
        seen.append('rebuild')

    monkeypatch.setattr(asm_mod, 'apply_host_follow', follow)
    monkeypatch.setattr(asm_mod, 'rebuild_external_references', rebuild)
    return seen


def _fail_solve(monkeypatch):
    def boom(*a, **k):
        raise SolveBoom('solver blew up')
    monkeypatch.setattr(solver_mod, 'solve_assembly', boom)


def _ok_solve(monkeypatch, result='R'):
    monkeypatch.setattr(solver_mod, 'solve_assembly', lambda *a, **k: result)


def test_note_template_literal():
    assert FOLLOW_AFTER_FAILED_SOLVE == (
        '{step} after the failed solve also raised {kind}: {detail}')


def test_success_runs_follow_then_rebuild_and_returns(monkeypatch, calls):
    _ok_solve(monkeypatch)
    assert _asm().solve() == 'R'
    assert calls == ['follow', 'rebuild']


def test_failed_solve_still_runs_both_steps(monkeypatch, calls):
    _fail_solve(monkeypatch)
    with pytest.raises(SolveBoom) as info:
        _asm().solve()
    assert calls == ['follow', 'rebuild']
    assert getattr(info.value, '__notes__', []) == []


def test_rebuild_error_after_failed_solve_is_a_note(monkeypatch, calls):
    _fail_solve(monkeypatch)

    def rebuild(assembly):
        calls.append('rebuild')
        raise RebuildBoom('ref gone')
    monkeypatch.setattr(asm_mod, 'rebuild_external_references', rebuild)
    with pytest.raises(SolveBoom) as info:
        _asm().solve()
    assert str(info.value) == 'solver blew up'
    assert info.value.__notes__ == [
        "rebuild after the failed solve also raised RebuildBoom: 'ref gone'"]
    assert calls == ['follow', 'rebuild']


def test_follow_error_after_failed_solve_still_rebuilds(monkeypatch, calls):
    _fail_solve(monkeypatch)

    def follow(assembly):
        calls.append('follow')
        raise FollowBoom('host missing')
    monkeypatch.setattr(asm_mod, 'apply_host_follow', follow)
    with pytest.raises(SolveBoom) as info:
        _asm().solve()
    assert info.value.__notes__ == [
        'follow after the failed solve also raised FollowBoom: host missing']
    assert calls == ['follow', 'rebuild']


def test_both_steps_fail_after_failed_solve(monkeypatch, calls):
    _fail_solve(monkeypatch)

    def follow(assembly):
        raise FollowBoom('a')

    def rebuild(assembly):
        raise RebuildBoom('b')
    monkeypatch.setattr(asm_mod, 'apply_host_follow', follow)
    monkeypatch.setattr(asm_mod, 'rebuild_external_references', rebuild)
    with pytest.raises(SolveBoom) as info:
        _asm().solve()
    assert info.value.__notes__ == [
        'follow after the failed solve also raised FollowBoom: a',
        "rebuild after the failed solve also raised RebuildBoom: 'b'"]


def test_follow_error_on_success_still_propagates(monkeypatch, calls):
    _ok_solve(monkeypatch)

    def follow(assembly):
        raise FollowBoom('host missing')
    monkeypatch.setattr(asm_mod, 'apply_host_follow', follow)
    with pytest.raises(FollowBoom, match='^host missing$'):
        _asm().solve()


def test_rebuild_error_on_success_still_propagates(monkeypatch, calls):
    _ok_solve(monkeypatch)

    def rebuild(assembly):
        raise RebuildBoom('ref gone')
    monkeypatch.setattr(asm_mod, 'rebuild_external_references', rebuild)
    with pytest.raises(RebuildBoom):
        _asm().solve()
    assert calls == ['follow']


def test_failed_solve_marks_no_success_state(monkeypatch, calls):
    a = _asm()
    gen = a._solve_generation
    _fail_solve(monkeypatch)
    with pytest.raises(SolveBoom):
        a.solve()
    assert a._solve_generation == gen


def test_success_bumps_generation_once(monkeypatch, calls):
    a = _asm()
    gen = a._solve_generation
    _ok_solve(monkeypatch)
    a.solve()
    assert a._solve_generation == gen + 1


def test_note_names_the_real_production_step(monkeypatch):
    """#4582 QA2 LOW: the note carries the real step name, not a stub's."""
    import kenforma.assembly.external as ext_mod

    class RefGone(RuntimeError):
        pass

    def gone(*a, **k):
        raise RefGone('ref gone')

    _fail_solve(monkeypatch)
    monkeypatch.setattr(ext_mod, '_rebuild_seen', gone)
    asm = _asm()
    asm._external_references = [object()]
    with pytest.raises(SolveBoom) as info:
        asm.solve()
    assert info.value.__notes__ == [
        'rebuild_external_references after the failed solve also raised '
        'RefGone: ref gone']
