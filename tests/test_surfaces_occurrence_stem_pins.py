"""Pins for the occurrence-stem helpers in ``kenforma.part.surfaces``.

l39_393: #4387 follow-ups. Kernel LOW-2: ``named_face_on_surface``
must match on the identifier's ``occ_`` stem, not only on
``created_by`` (mutant MC). OCC LOW-7: two-digit occurrences
(``occ_10`` and up) are occ stems too. Kernel LOW-3:
``_is_surface_body`` is a soft lookup, so a duplicated bare name
does not raise (mutant MD). No OpenCASCADE needed.
"""

from __future__ import annotations

import warnings
from types import SimpleNamespace

import pytest

from kenforma.part import DuplicateFeatureNameWarning
from kenforma.part.surfaces import _is_surface_body, named_face_on_surface
from tests.test_surface_face_binding import _part
from tests.test_surface_side_index_soft_lookup import _walls


def _face(identifier, created_by='Wall'):
    return SimpleNamespace(identifier=identifier, created_by=created_by)


def test_an_occ_stem_face_is_on_that_occurrence():
    # created_by is the bare name on every occurrence, so only the
    # identifier's stem can say this face is on Wall #2.
    assert named_face_on_surface(_face('Wall.occ_2.side_0'), 'Wall.occ_2')


def test_an_occ_stem_face_is_not_on_the_bare_name():
    assert not named_face_on_surface(_face('Wall.occ_3.side_0'), 'Wall')


@pytest.mark.parametrize('k', [10, 12, 99])
def test_a_two_digit_occurrence_is_an_occ_stem(k):
    face = _face(f'Wall.occ_{k}.side_1')
    assert named_face_on_surface(face, f'Wall.occ_{k}')
    assert not named_face_on_surface(face, 'Wall')


def test_a_plain_identifier_still_falls_back_to_created_by():
    assert named_face_on_surface(_face('Ext.side_0', 'Wall'), 'Wall')


def test_a_duplicated_name_is_looked_up_softly():
    part = _part()
    with warnings.catch_warnings():
        warnings.simplefilter('ignore', DuplicateFeatureNameWarning)
        _walls(part, [0, 100])
    assert _is_surface_body(part, 'Wall')
    assert not _is_surface_body(part, 'No such feature')
