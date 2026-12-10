"""
tests/test_part_named_edge.py
=============================
``Part.named_edge`` — the selector API D1 built ``NamedEdge`` for and
deferred until there was "actual use". K1 is that use.

Pure-Python half. OCC-gated resolution — that the edge you get back is
the edge ``face.edges[N]`` is — lives in
``tests/test_part_named_edge_occ.py``.

**Why the pure-Python half is the interesting one.** The kernel's own
tier has no OpenCASCADE, and without it ``NamedFace.edges`` returns
``[]`` for *every* face. So this environment is not a degraded place to
test the selector; it is the exact environment where the failure K1's
outline warns about happens — a ``.kenforma`` that fillets
``Boss1.top.edges`` building a zero-edge fillet on CI and a real one on
a laptop. Every test below that asserts a ``RuntimeError`` is asserting
that the difference is *loud* here rather than silent.

``face.edges`` keeps returning ``[]``; its callers in ``drawing/`` want
to degrade and the contract is theirs. What changed is that the reason
is now retrievable — ``NamedFace.edges_unavailable_reason()`` — so a
caller that must not confuse "no OCC" with "no edges" can tell.
"""

from __future__ import annotations

import pytest

from kenforma.geometry import FaceNotActiveError
from kenforma.part import Material, Part
from kenforma.units import UnitSystem, degree, inch


HAS_OCC = True
try:                                          # pragma: no cover - environmental
    import OCC.Core.TopExp  # noqa: F401
except ImportError:                           # pragma: no cover - environmental
    HAS_OCC = False


@pytest.fixture
def part():
    return Part(units=UnitSystem(length=inch, angle=degree),
                name='named_edge', material=Material.aluminum())


@pytest.fixture
def boxed(part):
    """A part with one square extrude, so ``Box.top`` is a real face."""
    @part.sketch(part.XY_plane, name='box_sk')
    def box_sk(sk):
        sk.polyline([
            (0 * inch, 0 * inch),
            (1 * inch, 0 * inch),
            (1 * inch, 1 * inch),
            (0 * inch, 1 * inch),
        ])
        return sk
    part.extrude(box_sk, depth=0.5 * inch, name='Box')
    return part


class TestTheIdentifierIsParsedBeforeAnythingIsLookedUp:
    """A malformed selector is a ``ValueError``, not a ``KeyError``.

    The distinction is worth keeping: ``KeyError`` means "no such face",
    which sends a reader looking at their feature tree. A selector with
    a typo in the ``.edge_`` part is a mistake in the string itself, and
    the message should say so rather than blaming the model.
    """

    @pytest.mark.parametrize('identifier', [
        pytest.param('Box.top', id='no-edge-suffix'),
        pytest.param('Box.top.edge', id='suffix-without-number'),
        pytest.param('.edge_0', id='no-face-part'),
        pytest.param('', id='empty'),
    ])
    def test_a_selector_that_is_not_an_edge_identifier_raises_value_error(
            self, boxed, identifier):
        with pytest.raises(ValueError, match='Not an edge identifier'):
            boxed.named_edge(identifier)

    @pytest.mark.parametrize('tail', ['x', '-1', '1.5', ''])
    def test_the_index_must_be_a_non_negative_integer(self, boxed, tail):
        with pytest.raises(ValueError, match='Not an edge identifier'):
            boxed.named_edge(f'Box.top.edge_{tail}')

    def test_the_message_shows_the_shape_it_wanted(self, boxed):
        """A reader who mistyped needs the form, not just a refusal."""
        with pytest.raises(ValueError, match=r"<face>\.edge_<N>"):
            boxed.named_edge('Box.top')

    def test_a_face_name_containing_edge_still_parses(self, boxed):
        """``rpartition`` splits on the *last* ``.edge_``.

        A face legitimately called something like ``Bracket.edge_rail``
        would break a naive ``split``. Pinned because the identifier
        grammar has no escaping and this is the one collision it admits.
        """
        with pytest.raises((KeyError, FaceNotActiveError, RuntimeError)):
            # Not a ValueError: this parses fine as face 'X.edge_rail'
            # and index 3. Whether it then resolves is another matter.
            boxed.named_edge('X.edge_rail.edge_3')


class TestAMissingOrInactiveFaceIsTheFacesErrorNotANewOne:
    """``named_edge`` delegates the face half to ``named_face``.

    Deliberately not re-wrapped: the diagnostics ``named_face`` already
    produces for a split, removed, absorbed or merged face are better
    than anything this method could say, and a caller catching
    ``FaceNotActiveError`` should not have to catch a second type
    depending on which accessor they reached for.
    """

    def test_an_unknown_face_raises_key_error(self, boxed):
        with pytest.raises(KeyError):
            boxed.named_edge('NoSuchFace.edge_0')


@pytest.mark.skipif(HAS_OCC, reason='asserts the no-OCC behaviour specifically')
class TestWithoutOccTheAbsenceIsLoud:
    """The landmine, asserted where it actually lives.

    Without OpenCASCADE every face reports zero edges. The wrong design
    — and the obvious one — is for ``named_edge`` to raise ``IndexError``
    here, because that is what indexing an empty list does. It would be
    indistinguishable from asking for ``edge_9`` of a four-edged face,
    so a user on the kernel tier would read "out of range" and go
    looking for an off-by-one in a model that is fine.
    """

    def test_it_raises_runtime_error_not_index_error(self, boxed):
        with pytest.raises(RuntimeError):
            boxed.named_edge('Box.top.edge_0')

    def test_the_message_names_opencascade_as_the_cause(self, boxed):
        with pytest.raises(RuntimeError, match='OpenCASCADE is not available'):
            boxed.named_edge('Box.top.edge_0')

    def test_the_message_says_the_answer_differs_by_tier(self, boxed):
        """The sentence that stops someone editing their model.

        Knowing OCC is missing is only half of it; the half that
        matters is that the *same file* answers differently where it is
        installed, so the model is not what needs changing.
        """
        with pytest.raises(RuntimeError, match='a tier that has it'):
            boxed.named_edge('Box.top.edge_0')

    def test_the_index_is_not_what_is_wrong_so_it_is_not_mentioned(self, boxed):
        """Any index gets the same reason, because the index is not the
        problem — asking for edge_0 and edge_999 fail identically."""
        for index in (0, 999):
            with pytest.raises(RuntimeError, match='OpenCASCADE'):
                boxed.named_edge(f'Box.top.edge_{index}')


class TestTheUnavailableReasonIsSpecific:
    """``edges_unavailable_reason`` distinguishes the collapsed cases.

    ``edges`` returns ``[]`` for four different situations and will keep
    doing so. This is the accessor that tells them apart, and it is
    tested directly because ``named_edge`` only ever surfaces one of its
    strings at a time.
    """

    def test_a_registryless_face_says_so(self):
        from kenforma.geometry.face import FaceStatus, NamedFace
        orphan = NamedFace(identifier='Loose.top',
                           status=FaceStatus.ACTIVE,
                           created_by='Loose')
        reason = orphan.edges_unavailable_reason()
        assert reason is not None
        assert 'part back-reference' in reason

    def test_a_real_face_gives_a_reason_or_none_but_never_both_ways(
            self, boxed):
        """Whatever the tier, the accessor and the list agree.

        ``reason is None`` must mean ``edges`` is non-empty and vice
        versa — otherwise a caller branching on the reason and a caller
        branching on the list would disagree about the same face.
        """
        face = boxed.named_face('Box.top')
        reason = face.edges_unavailable_reason()
        assert (reason is None) == bool(face.edges)
