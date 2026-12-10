"""
tests/test_ui_interference.py
=============================
What the chrome says about ``Assembly.clashes()`` — cloud tier, no Qt.

``kenforma.ui.interference`` decides *what* to list and which sentence
to show; the dock half lives in ``tests/test_ui_interference_panel.py``
and the window wiring in ``tests/test_ui_interference_wiring.py``.

The gap this closes
-------------------
#588 already answers whether two placed solids occupy overlapping
volume. Until this module the answer sat on the Assembly and nowhere
a user looking at the viewport could see it. These tests are mostly
about *not* overstating that answer: the chrome lists the pairs the
kernel returned, names a missing pythonocc rather than guessing from
boxes, and stays quiet when the query ran and found nothing.
"""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from kenforma.assembly.clash import Clash, ClashUnavailableError
from kenforma.ui.interference import (
    ClashReport, UncheckedPair, clash_notice, clash_rows, clashing_names,
    header_clause, pair_label, pair_note, panel_title, partners,
    report_clashes, unchecked_sentence,
)


def inst(name, *, part=True):
    return SimpleNamespace(name=name, part=object() if part else None)


def assembly(*names, clashes=(), error=None, partless=()):
    """A stand-in Assembly. ``clashes`` is what ``.clashes()`` returns
    unless ``error`` is set, in which case it raises."""
    instances = [inst(n) for n in names]
    instances.extend(inst(n, part=False) for n in partless)
    calls = []

    def _clashes():
        calls.append(True)
        if error is not None:
            raise error
        return list(clashes)

    return SimpleNamespace(
        instances=instances, clashes=_clashes, _calls=calls,
    )


class TestWhichAssembliesGetAsked:

    def test_no_assembly_is_not_an_error(self):
        assert report_clashes(None) == ClashReport()

    def test_an_empty_assembly_is_not_asked(self):
        asm = assembly()
        assert report_clashes(asm) == ClashReport()
        assert asm._calls == []

    def test_one_instance_is_not_a_pair(self):
        asm = assembly('only')
        assert report_clashes(asm) == ClashReport()
        assert asm._calls == []

    def test_two_partless_instances_are_not_asked(self):
        """``find_clashes`` skips instances with no Part. Two ghosts
        are not a pair the chrome should pretend to classify."""
        asm = assembly(partless=('ghost_a', 'ghost_b'))
        assert report_clashes(asm) == ClashReport()
        assert asm._calls == []

    def test_two_parts_are_asked(self):
        hit = Clash('a', 'b', 0.0)
        asm = assembly('a', 'b', clashes=[hit])
        report = report_clashes(asm)
        assert report.clashes == (hit,)
        assert asm._calls == [True]

    def test_it_uses_the_kernel_method_not_a_second_test(self):
        """The chrome must not invent pairs. Whatever ``clashes()``
        returned is what the panel lists — even if that is empty."""
        asm = assembly('a', 'b', clashes=[])
        assert report_clashes(asm).clashes == ()
        assert asm._calls == [True]

    def test_report_clashes_passes_the_thin_flag(self):
        """A ``clashes(*, thin=True)`` stand-in records the kwarg.

        The default report passes ``True``. ``thin=False`` passes
        ``False``. A stand-in with no such parameter is unchanged.
        """
        seen = []

        def clashes(*, thin=True):
            seen.append(thin)
            return []

        asm = SimpleNamespace(
            instances=[inst('a'), inst('b')],
            clashes=clashes,
        )
        assert report_clashes(asm).clashes == ()
        assert report_clashes(asm, thin=False).clashes == ()
        assert seen == [True, False]


class TestMissingKernel:

    def test_a_missing_occ_is_named_not_guessed(self):
        asm = assembly(
            'a', 'b',
            error=ClashUnavailableError(
                'pythonocc-core is required for assembly clash.\n'
                'Install with: conda install -c conda-forge pythonocc-core'
            ),
        )
        report = report_clashes(asm)
        assert report.clashes == ()
        assert report.unavailable is not None
        assert 'pythonocc' in report.unavailable.lower()
        assert 'box' not in report.unavailable.lower()

    def test_a_query_failure_does_not_raise(self):
        """The run already succeeded. Taking the viewport down because
        the clash query raised would hide the assembly the user just
        built."""
        asm = assembly('a', 'b', error=RuntimeError('solid vanished'))
        report = report_clashes(asm)
        assert report.unavailable is not None
        assert report.unavailable.startswith('Interference check failed: ')
        assert 'solid vanished' in report.unavailable

    def test_an_unchecked_pair_is_counted_on_its_own(self):
        report = ClashReport(
            clashes=(Clash('left', 'right', 0.0),),
            unchecked=(UncheckedPair('left', 'cap', 'timed out'),),
        )
        assert unchecked_sentence(report) == '1 pair could not be checked'
        assert report.unavailable is None
        two = ClashReport(
            unchecked=(
                UncheckedPair('a', 'b', 'timed out'),
                UncheckedPair('c', 'd', 'worker exited'),
            ),
        )
        assert unchecked_sentence(two) == '2 pairs could not be checked'
        assert panel_title(two) == 'Interference  ·  unchecked'

    def test_unavailable_is_never_an_empty_string(self):
        report = ClashReport(unavailable='pythonocc-core is required.')
        assert report.unavailable
        assert clash_notice(report) == report.unavailable


class TestTheRows:

    def test_a_crossing_pair_has_no_note(self):
        hit = Clash('bracket_1', 'plate_1', 0.0)
        assert clash_rows(ClashReport(clashes=(hit,))) == [
            ('bracket_1', 'plate_1', ''),
        ]
        assert pair_note(hit) == ''
        assert pair_label(hit) == 'bracket_1 ∩ plate_1'

    def test_a_nested_pair_says_nested(self):
        """Positive ``distance_si`` is one solid inside the other
        without the boundaries touching. Saying "contact" would be the
        opposite of the kernel."""
        hit = Clash('housing', 'shaft', 0.012)
        _a, _b, note = clash_rows(ClashReport(clashes=(hit,)))[0]
        assert 'nested' in note
        assert '12' in note
        assert 'mm' in note

    def test_clashing_names_are_both_ends(self):
        report = ClashReport(clashes=(
            Clash('a', 'b', 0.0),
            Clash('a', 'c', 0.0),
        ))
        assert clashing_names(report) == frozenset({'a', 'b', 'c'})
        assert partners(report, 'a') == ('b', 'c')
        assert partners(report, 'b') == ('a',)
        assert partners(report, 'z') == ()

    def test_no_report_has_no_rows(self):
        assert clash_rows(None) == []
        assert clashing_names(None) == frozenset()


class TestTheSentence:

    def test_nothing_to_say_is_none_not_empty(self):
        """A clear assembly leaves the solve line alone. An empty
        string would blank the status bar."""
        assert clash_notice(ClashReport()) is None
        assert clash_notice(None) is None

    def test_it_names_both_instances(self):
        text = clash_notice(ClashReport(
            clashes=(Clash('bracket_1', 'plate_1', 0.0),)))
        assert 'bracket_1' in text and 'plate_1' in text
        assert '∩' in text

    def test_two_pairs_are_counted(self):
        text = clash_notice(ClashReport(clashes=(
            Clash('a', 'b', 0.0),
            Clash('c', 'd', 0.0),
        )))
        assert '2 pairs' in text
        assert 'a ∩ b' in text and 'c ∩ d' in text

    def test_it_does_not_call_the_run_a_failure(self):
        """The run succeeded. A clash is a finding, not an error."""
        text = clash_notice(ClashReport(
            clashes=(Clash('a', 'b', 0.0),))).lower()
        for word in ('error', 'failed', 'invalid', 'broken', 'collision'):
            assert word not in text

    def test_it_does_not_claim_an_aabb_or_a_boolean(self):
        text = clash_notice(ClashReport(
            clashes=(Clash('a', 'b', 0.0),))).lower()
        for word in ('aabb', 'bounding', 'boolean', 'fuse', 'common'):
            assert word not in text

    def test_unavailable_reaches_the_status_bar(self):
        report = ClashReport(
            unavailable='pythonocc-core is required for assembly clash.')
        assert clash_notice(report) == report.unavailable


class TestTheHeader:

    def test_a_clear_check_leaves_the_header_alone(self):
        assert header_clause(ClashReport()) == ''
        assert header_clause(None) == ''

    def test_a_finding_adds_the_count(self):
        clause = header_clause(ClashReport(
            clashes=(Clash('a', 'b', 0.0),)))
        assert '1 clash' in clause
        clause = header_clause(ClashReport(clashes=(
            Clash('a', 'b', 0.0), Clash('c', 'd', 0.0),
        )))
        assert '2 clashes' in clause

    def test_unavailable_does_not_say_clear(self):
        clause = header_clause(ClashReport(unavailable='missing kernel'))
        assert 'unavailable' in clause
        assert '0' not in clause
        assert 'no' not in clause.lower()

    def test_panel_title_on_a_part_run(self):
        assert panel_title(None, has_assembly=False) == 'Interference'

    def test_panel_title_when_clear(self):
        title = panel_title(ClashReport(), has_assembly=True)
        assert 'no volume overlap' in title
        assert 'clash' not in title

    def test_panel_title_when_unavailable(self):
        title = panel_title(
            ClashReport(unavailable='pythonocc-core is required.'),
            has_assembly=True)
        assert 'unavailable' in title


@pytest.mark.occ
class TestARealAssembly:

    def test_overlapping_boxes_reach_the_report(self):
        """The chrome asks the same query #588 pinned. Two boxes on
        top of each other are a clash; the report must carry that pair
        rather than a reformulation."""
        pytest.importorskip('OCC.Core')
        from kenforma.assembly import Assembly, PartInstance
        from kenforma.part import Material, Part
        from kenforma.units import UnitSystem, degree, inch

        units = UnitSystem(length=inch, angle=degree)

        def box(name):
            part = Part(units=units, name=name, material=Material.aluminum())
            s = 2.0 * inch

            @part.sketch(part.XY_plane, name=f'{name}_sk')
            def outline(sk):
                sk.polyline([(0 * inch, 0 * inch), (s, 0 * inch),
                             (s, s), (0 * inch, s)])
                return sk

            part.extrude(outline, depth=s, name=name.title())
            return part

        def placed(name, part):
            return PartInstance(
                name=name, source_path=part.name + '.kenforma',
                part=part, units=units,
            )

        asm = Assembly(name='chrome_probe', units=units)
        asm._instances.extend([placed('left', box('left')),
                               placed('right', box('right'))])
        report = report_clashes(asm)
        assert report.unavailable is None
        assert [(c.a, c.b) for c in report.clashes] == [('left', 'right')]
        text = clash_notice(report)
        assert 'left' in text and 'right' in text
