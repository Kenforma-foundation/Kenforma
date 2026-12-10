"""
tests/test_warning_filters.py
=============================
Guards the `filterwarnings` policy in pytest.ini.

Two things can go wrong with a warning filter, and neither is loud:

  1. The filter silently does not match. A filter's message regex is
     matched against the *start* of the message and `.` does not cross a
     newline; its module field is matched against the *filename* with
     `.py` stripped, not the dotted module name. Both of those spellings
     look right and do nothing, so a filter can sit in pytest.ini for a
     year without ever firing.
  2. The filter is too broad, and quietly swallows a real warning some
     seat's code started raising.

So the policy is asserted here rather than trusted. These tests read the
filters pytest has actually installed for this session, which is the only
thing that proves the ini entry took effect.

Update, kernel seat: the one entry this file was written around — a
`once:` for pint's deprecation of `ureg.default_format` — is gone,
because the warning is gone. `kenforma/units/__init__.py` now sets
`ureg.formatter.default_format`, so there is nothing to filter and the
ini entry came out. The tests that asserted the filter resolved to
`once` are replaced by ones asserting the warning is not raised at all,
which is what the fix actually bought. QA's two notes on filter matching
are kept as regex facts below — they cost nothing and they are the
traps whoever adds the next filter will hit.
"""

from __future__ import annotations

import warnings

import pytest


#: The first line of pint's deprecation for `ureg.default_format`, raised
#: from kenforma/units/__init__.py:34 at import. Kept as the literal
#: prefix the filter matches on.
PINT_MESSAGE = 'This function will be removed in future versions of pint.'

#: What the warning looks like in full — the newline is the detail that
#: breaks a `.*` pattern.
PINT_FULL = (
    'This function will be removed in future versions of pint.\n'
    'Use ureg.formatter.default_format'
)

#: Where it is reported from. Warning filters see the filename with the
#: extension stripped, not `kenforma.units`.
PINT_MODULE = '/tmp/kenforma/units/__init__'


def _resolve(message: str, category=DeprecationWarning, module: str = '') -> str | None:
    """The action Python's warning machinery would take, or None.

    Mirrors the matching in `warnings.warn_explicit`: first filter whose
    category, message and module all match wins.
    """
    for action, msg_re, cat, mod_re, _lineno in warnings.filters:
        if cat is not None and not issubclass(category, cat):
            continue
        if msg_re is not None and not msg_re.match(message):
            continue
        if mod_re is not None and not mod_re.match(module):
            continue
        return action
    return None


class TestPintWarningIsFixedNotFiltered:
    """The warning the filter existed for must not come back.

    A filter would hide a regression here; asserting on the import
    itself cannot.
    """

    def test_importing_kenforma_units_raises_no_deprecation(self):
        """Import in a subprocess, with deprecations promoted to errors.

        In-process this proves nothing — kenforma.units is imported long
        before any test runs, and a module only executes once.
        """
        import subprocess
        import sys

        result = subprocess.run(
            [sys.executable, '-W', 'error::DeprecationWarning',
             '-c', 'import kenforma.units'],
            capture_output=True, text=True,
        )
        assert result.returncode == 0, (
            'importing kenforma.units raised a DeprecationWarning:\n'
            + result.stderr
        )

    def test_no_filter_is_registered_for_the_pint_message(self):
        """pytest.ini's entry came out when the warning was fixed."""
        assert _resolve(PINT_FULL, module=PINT_MODULE) == 'default'

    def test_the_short_format_still_applies(self):
        """The deprecated call was doing a job; the new one must do it too.

        `~P` is what renders `in` rather than `inch`. Losing it would be
        a silent formatting regression across every dimension annotation.
        """
        from kenforma.units import Q_, UnitSystem, inch

        assert f'{Q_(1.0, inch):~P}' == '1.0 in'
        assert 'length=in' in repr(UnitSystem('inch', 'degree'))


class TestFilterMatchingTraps:
    """QA's notes on writing a filter that actually fires.

    No filter depends on these any more, but both traps are silent and
    the next entry in pytest.ini will meet them. Kept as plain regex
    facts, using the pint message as the worked example.
    """

    def test_a_dot_star_pattern_does_not_cross_a_newline(self):
        import re
        assert re.compile('.*default_format.*').match(PINT_FULL) is None
        assert re.compile(PINT_MESSAGE).match(PINT_FULL) is not None

    def test_the_module_field_is_a_filename_not_a_dotted_name(self):
        import re
        assert re.compile('kenforma.units').match(PINT_MODULE) is None
        assert re.compile('.*kenforma/units/__init__').match(PINT_MODULE)


class TestNothingElseIsHidden:
    """The policy names one warning; it must not quieten the suite."""

    @pytest.mark.parametrize('category', [
        DeprecationWarning,
        PendingDeprecationWarning,
        UserWarning,
        RuntimeWarning,
        FutureWarning,
    ])
    def test_a_new_warning_is_not_ignored(self, category):
        action = _resolve('a warning no filter has heard of before',
                          category=category)
        assert action not in ('ignore',), (
            f'{category.__name__} from new code would be swallowed'
        )

    def test_another_pint_deprecation_still_reports(self):
        # Same category, same module, different message: must not be
        # caught by the narrow filter.
        action = _resolve('Some other pint thing is deprecated',
                          module=PINT_MODULE)
        assert action != 'ignore'
        assert action != 'once'

    def test_default_is_the_baseline(self):
        """A warning nothing matches falls through to `default`."""
        assert _resolve('nothing matches this', category=UserWarning) == 'default'
