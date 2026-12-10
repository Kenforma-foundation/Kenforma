"""
tests/test_fixture_profile.py
=============================
#3198: setup / call / teardown split for ``--kf-profile-fixtures``.

No Qt. Pins the aggregator and the pytest option.
"""

from __future__ import annotations

from tests.conftest import format_fixture_profile


def test_format_fixture_profile_splits_setup_call_teardown():
    rows = [
        ('tests/a.py::test_one', 'setup', 0.40),
        ('tests/a.py::test_one', 'call', 0.05),
        ('tests/a.py::test_one', 'teardown', 0.10),
        ('tests/b.py::test_two', 'setup', 0.02),
        ('tests/b.py::test_two', 'call', 1.00),
        ('tests/b.py::test_two', 'teardown', 0.01),
    ]
    lines = format_fixture_profile(rows, top=2)
    assert lines[0].startswith('kf fixture profile')
    assert '0.400s setup' in lines[1]
    assert '0.050s call' in lines[1]
    assert '0.100s teardown' in lines[1]
    assert 'tests/a.py::test_one' in lines[1]
    assert 'tests/b.py::test_two' in lines[2]
    assert lines[-1] == (
        'totals: setup=0.420s call=1.050s teardown=0.110s (2 tests)'
    )


def test_format_fixture_profile_empty_is_explicit():
    assert format_fixture_profile([]) == ['kf fixture profile: no reports']


def test_the_pytest_option_is_registered():
    import inspect

    from tests import conftest

    source = inspect.getsource(conftest.pytest_addoption)
    assert '--kf-profile-fixtures' in source
    assert 'kf_profile_fixtures' in inspect.getsource(conftest.pytest_terminal_summary)
