"""
The notice for features the kernel will not build — cloud tier, no Qt.

``kenforma.ui.unbuilt`` decides *what* to say; the wiring half lives in
``tests/test_ui_unbuilt_wiring.py``.

The gap this closes
-------------------
``UNBUILT_FEATURE_KINDS`` names the kinds the evaluator has a branch for
and no ``Part`` method builds. A part using one **runs**: it appears in
the viewport, the feature tree lists it, nothing is red. What it does
not do is build geometry or name faces, and the first thing to say so
out loud is STEP export — at the moment the user is handing the file to
someone else.

So these tests are mostly about *not* overstating it. The run
succeeded; the notice is a warning, it names the features rather than
the file, and it says which way the user will meet the problem if they
ignore it.
"""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from kenforma.geometry._propagation import UNBUILT_FEATURE_KINDS
from kenforma.ui.unbuilt import notice, unbuilt_in_part, unbuilt_in_result


def feature(name, kind, *, suppressed=False):
    return SimpleNamespace(name=name, kind=kind, suppressed=suppressed)


def part(*features):
    return SimpleNamespace(features=list(features))


def part_run(*features):
    return SimpleNamespace(part=part(*features), assembly=None)


def assembly_run(**instances):
    return SimpleNamespace(
        part=None,
        assembly=SimpleNamespace(instances=[
            SimpleNamespace(name=name, part=p)
            for name, p in instances.items()
        ]),
    )


class TestWhichFeaturesCount:

    @pytest.mark.parametrize('kind', sorted(UNBUILT_FEATURE_KINDS))
    def test_every_kind_the_kernel_lists(self, kind):
        """Parametrised over the kernel's set rather than a copy of it,
        so a kind added there is covered here without being added
        twice — and a kind *removed* there fails loudly if this module
        keeps reporting it."""
        assert unbuilt_in_part(part(feature('F', kind))) == [('F', kind)]

    def test_a_kind_that_builds_is_not_reported(self):
        assert unbuilt_in_part(part(feature('Boss', 'extrude'))) == []

    def test_a_mirror_is_not_reported(self):
        """Mirror left UNBUILT_FEATURE_KINDS when it started building."""
        assert unbuilt_in_part(part(feature('Mir', 'mirror'))) == []

    def test_a_loft_is_not_reported(self):
        """Loft left UNBUILT_FEATURE_KINDS when it started building."""
        assert unbuilt_in_part(part(feature('Duct', 'loft'))) == []

    def test_a_shell_is_not_reported(self):
        """Shell left UNBUILT_FEATURE_KINDS when it started building."""
        assert unbuilt_in_part(part(feature('Skin', 'shell'))) == []

    def test_a_draft_is_not_reported(self):
        """Draft arrived already building (DraftAngle on a named face set)."""
        assert unbuilt_in_part(part(feature('Taper', 'draft'))) == []

    def test_a_rib_is_not_reported(self):
        """Rib builds in the evaluator (thicken + fill + fuse)."""
        assert unbuilt_in_part(part(feature('Gusset', 'rib'))) == []

    def test_a_thicken_is_not_reported(self):
        assert unbuilt_in_part(part(feature('Coat', 'thicken'))) == []

    def test_an_offset_face_is_not_reported(self):
        assert unbuilt_in_part(part(feature('Raise', 'offset_face'))) == []

    def test_a_delete_face_is_not_reported(self):
        assert unbuilt_in_part(part(feature('Heal', 'delete_face'))) == []

    def test_a_union_is_not_reported(self):
        """Union left UNBUILT_FEATURE_KINDS when Fuse started building."""
        assert unbuilt_in_part(part(feature('Join', 'union'))) == []

    def test_a_difference_is_not_reported(self):
        assert unbuilt_in_part(part(feature('Cut', 'difference'))) == []

    def test_an_intersection_is_not_reported(self):
        assert unbuilt_in_part(part(feature('Keep', 'intersection'))) == []

    def test_a_suppressed_feature_is_not_reported(self):
        """Suppression already excludes it from the rebuild, so naming
        it would report a problem the user has parked on purpose."""
        got = unbuilt_in_part(part(feature('Join', 'union', suppressed=True)))
        assert got == []

    def test_order_follows_the_feature_list(self):
        """The user reads this against the tree, which is in that
        order."""
        got = unbuilt_in_part(part(feature('A', 'smooth_union'),
                                   feature('B', 'extrude'),
                                   feature('C', 'smooth_union')))
        assert [name for name, _ in got] == ['A', 'C']

    def test_a_feature_with_no_name_falls_back_to_its_kind(self):
        got = unbuilt_in_part(part(feature('', 'smooth_union')))
        assert got == [('smooth_union', 'smooth_union')]

    def test_no_part_is_not_an_error(self):
        assert unbuilt_in_part(None) == []

    def test_a_part_with_no_features_is_not_an_error(self):
        assert unbuilt_in_part(SimpleNamespace()) == []


class TestWhichRun:

    def test_a_part_run_reports_its_own(self):
        assert unbuilt_in_result(part_run(feature('Join', 'smooth_union'))) == [
            ('Join', 'smooth_union')]

    def test_an_assembly_names_the_instance_too(self):
        """"union" alone does not say which part to go and open."""
        got = unbuilt_in_result(assembly_run(
            arm=part(feature('Sweep', 'smooth_union')),
            plate=part(feature('Boss', 'extrude')),
        ))
        assert got == [('arm.Sweep', 'smooth_union')]

    def test_two_instances_of_the_same_part_are_both_reported(self):
        """They are two places in the assembly, and the reader is
        trying to find them."""
        shared = part(feature('Join', 'smooth_union'))
        got = unbuilt_in_result(assembly_run(left=shared, right=shared))
        assert [name for name, _ in got] == ['left.Join', 'right.Join']

    def test_a_clean_run_reports_nothing(self):
        assert unbuilt_in_result(part_run(feature('Boss', 'extrude'))) == []

    def test_no_run_at_all(self):
        assert unbuilt_in_result(None) == []


class TestTheSentence:

    def test_nothing_to_say_is_none_not_empty(self):
        """The panel takes a list of messages; an empty string there is
        a warning with no text in it, which reads as a bug."""
        assert notice([]) is None

    def test_it_names_the_feature_and_its_kind(self):
        text = notice([('Lift', 'loft')])
        assert 'Lift' in text and 'loft' in text

    def test_it_says_both_ways_the_user_will_meet_this(self):
        """Missing geometry is one; a face identifier that does not
        resolve is the other, and it arrives from the far end."""
        text = notice([('Lift', 'loft')])
        assert 'no geometry' in text
        assert 'name no faces' in text
        assert 'STEP' in text

    def test_it_says_what_to_do(self):
        text = notice([('Lift', 'loft')])
        assert 'removed or suppressed' in text

    def test_it_lists_every_feature(self):
        text = notice([('A', 'loft'), ('B', 'smooth_union')])
        assert 'A (loft)' in text and 'B (smooth_union)' in text

    def test_an_assembly_is_not_called_a_part(self):
        text = notice([('arm.Lift', 'loft')], subject='assembly')
        assert 'This assembly contains' in text
        assert 'part' not in text

    def test_it_does_not_call_the_run_a_failure(self):
        """The run succeeded. Saying otherwise would send the user
        looking for an error that is not there."""
        text = notice([('Lift', 'loft')]).lower()
        for word in ('error', 'failed', 'invalid', 'broken'):
            assert word not in text
