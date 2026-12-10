"""U1 shared modeless pick session (scorecard §10)."""

from __future__ import annotations

from kenforma.ui.pick_session import active, cancel, close_for_run, commit, offer_pick, start


class _Owner:
    def __init__(self):
        self.closed = 0
        self.status = None

    def close(self):
        self.closed += 1

    def cancel(self):
        self.closed += 1

    def set_status(self, text):
        self.status = text


def setup_function(_fn):
    close_for_run()


def teardown_function(_fn):
    close_for_run()


def test_a_second_start_cancels_the_first_with_no_write():
    first = _Owner()
    writes = []
    start(first, pick_filter=None, on_preview=lambda _h: None, on_commit=lambda: writes.append('a'))
    second = _Owner()
    start(second, pick_filter=None, on_preview=lambda _h: None, on_commit=lambda: writes.append('b'))
    assert first.closed == 1
    assert writes == []
    assert active() is not None


def test_a_refused_hit_sets_the_status_and_does_not_preview():
    owner = _Owner()
    writes = []
    seen = []
    start(
        owner,
        pick_filter=lambda hit: None if hit.get('ok') else 'refused',
        on_preview=lambda hit: seen.append(hit),
        on_commit=lambda: writes.append('wrote'),
    )
    offer_pick({'ok': False})
    assert owner.status == 'refused'
    assert seen == []
    assert writes == []


def test_commit_calls_on_commit_once():
    owner = _Owner()
    writes = []
    start(owner, pick_filter=None, on_preview=lambda _h: None, on_commit=lambda: writes.append(1))
    commit()
    assert writes == [1]
    assert active() is None
    commit()
    assert writes == [1]


def test_cancel_and_close_for_run_write_nothing():
    owner = _Owner()
    writes = []
    start(owner, pick_filter=None, on_preview=lambda _h: None, on_commit=lambda: writes.append(1))
    cancel()
    assert writes == [] and owner.closed == 1
    start(owner, pick_filter=None, on_preview=lambda _h: None, on_commit=lambda: writes.append(1))
    close_for_run()
    assert writes == [] and owner.closed == 2
