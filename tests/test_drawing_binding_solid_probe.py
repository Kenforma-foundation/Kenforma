"""
tests/test_drawing_binding_solid_probe.py
==========================================
The footprint sampling, and what a prediction now carries.

``solid_probe`` splits into a geometric half — where to look for
material behind a floor — and an OCC half that asks whether it is
there. The geometric half is arithmetic and is tested here, without
pythonocc. ``tests/test_drawing_binding_through_cut_occ.py`` is the
other half, over the shipped parts.

The sampling is not decoration. Probing a floor's anchor alone said
``sae_manifold``'s counterbore floor did not exist, because a
counterbore floor is an annulus and its anchor sits over the hole
through the middle of it — and that part loses a real binding if the
probe gets it wrong. So the ring geometry below is load-bearing.
"""

from __future__ import annotations

import math

import pytest

from kenforma.drawing.binding.solid_probe import (
    FOOTPRINT_SAMPLE_DIRECTIONS,
    FOOTPRINT_SAMPLE_FRACTIONS,
    PROBE_DISTANCE_MM,
    _footprint_samples,
    _in_plane_basis,
    refine_cut_floors,
)


class _Name:
    def __init__(self, identifier: str):
        self.identifier = identifier


DIAGONAL = (1.0 / math.sqrt(3.0),) * 3


class TestTheInPlaneBasis:
    @pytest.mark.parametrize('normal', [
        (0.0, 0.0, 1.0), (0.0, 0.0, -1.0), (1.0, 0.0, 0.0), (0.0, 1.0, 0.0),
        DIAGONAL, (0.0, 0.6, 0.8),
    ])
    def test_it_is_orthonormal_and_spans_the_floor(self, normal):
        u, v = _in_plane_basis(normal)
        for vector in (u, v):
            assert math.isclose(math.dist((0.0, 0.0, 0.0), vector), 1.0,
                                abs_tol=1e-12)
            assert abs(sum(a * b for a, b in zip(vector, normal))) < 1e-12
        assert abs(sum(a * b for a, b in zip(u, v))) < 1e-12

    def test_an_unnormalised_normal_still_gives_unit_vectors(self):
        """A prediction's normal is built by negating a direction
        vector, so it arrives unit-length — but nothing enforces that,
        and a basis that scaled with it would put the samples at the
        wrong radius rather than failing visibly."""
        u, v = _in_plane_basis((0.0, 0.0, 17.0))
        assert math.isclose(math.dist((0.0, 0.0, 0.0), u), 1.0, abs_tol=1e-12)
        assert math.isclose(math.dist((0.0, 0.0, 0.0), v), 1.0, abs_tol=1e-12)


class TestTheFootprintSamples:
    def test_without_a_footprint_only_the_anchor_is_sampled(self):
        """What a prediction written before ``footprint`` existed looks
        like. One sample is the old behaviour, which is right for
        everything except an annular floor."""
        samples = list(_footprint_samples((1.0, 2.0, 3.0), (0.0, 0.0, 1.0),
                                          None))
        assert samples == [(1.0, 2.0, 3.0)]

    def test_the_anchor_comes_first_then_one_ring_per_fraction(self):
        rings = [f for f in FOOTPRINT_SAMPLE_FRACTIONS if f]
        samples = list(_footprint_samples((0.0, 0.0, 0.0), (0.0, 0.0, 1.0),
                                          10.0))
        assert samples[0] == (0.0, 0.0, 0.0)
        assert len(samples) == 1 + len(rings) * FOOTPRINT_SAMPLE_DIRECTIONS

    def test_every_sample_lies_in_the_floor_and_inside_its_footprint(self):
        """Two properties at once, because breaking either one silently
        changes what the probe is asking. Off the plane and it is
        asking about the wall; past the footprint and it is asking
        about the material beside the cut."""
        anchor, normal, footprint = (5.0, -2.0, 7.0), DIAGONAL, 4.0
        for sample in _footprint_samples(anchor, normal, footprint):
            offset = tuple(s - a for s, a in zip(sample, anchor))
            assert abs(sum(o * n for o, n in zip(offset, normal))) < 1e-9
            assert math.dist((0.0, 0.0, 0.0), offset) <= footprint + 1e-9

    def test_the_outer_ring_reaches_most_of_the_way_out(self):
        """An annular floor is only found if the samples get past its
        hole. A ring that hugged the anchor would pass every test above
        and still miss ``sae_manifold``'s shoulder."""
        assert max(FOOTPRINT_SAMPLE_FRACTIONS) >= 0.75
        samples = list(_footprint_samples((0.0, 0.0, 0.0), (0.0, 0.0, 1.0),
                                          10.0))
        assert max(math.dist((0.0, 0.0, 0.0), s) for s in samples) >= 7.5

    def test_the_ring_surrounds_the_anchor_rather_than_leaning_one_way(self):
        """Four directions that all pointed the same way would find an
        annulus only when it happened to be on that side."""
        samples = list(_footprint_samples((0.0, 0.0, 0.0), (0.0, 0.0, 1.0),
                                          10.0))[1:]
        centroid = [sum(s[i] for s in samples) / len(samples) for i in range(3)]
        assert math.dist((0.0, 0.0, 0.0), centroid) < 1e-9


class TestRefineWithoutAProbe:
    def test_a_solid_nothing_can_be_classified_in_leaves_predictions_alone(self):
        """``refine_cut_floors`` is called unguarded from the render
        path, so a compound with no solids in it — an empty part, a
        shape the evaluator could not build — has to be a no-op rather
        than an exception or a silent reclassification of every floor.
        """
        predictions = [
            (_Name('Cut1.bottom'), {'kind': 'plane', 'cut_floor': True,
                                    'point': (0.0, 0.0, 0.0),
                                    'normal': (0.0, 0.0, 1.0),
                                    'footprint': 2.0}),
            (_Name('Boss1.top'), {'kind': 'plane', 'point': (0.0, 0.0, 8.0),
                                  'normal': (0.0, 0.0, 1.0)}),
        ]
        assert refine_cut_floors(predictions, None) == predictions


class TestTheProbeDistance:
    def test_it_is_far_smaller_than_any_feature_it_judges(self):
        """The probe steps past the floor by this much. It has to clear
        OCC's modelling tolerance and stay well inside the thinnest
        wall a part might leave under a blind cut — a micron does both,
        and the overshoot it has to detect on the B16.5 flanges is
        2.54 mm, four thousand times it."""
        assert 1e-6 <= PROBE_DISTANCE_MM <= 1e-2
