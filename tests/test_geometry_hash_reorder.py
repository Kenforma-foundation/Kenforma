"""
tests/test_geometry_hash_reorder.py
===================================
Feature order is part of the geometry hash. The part hash writes one
line per feature, in build order, so two trees with the same names and
the same parameters in a different order are different parts when that
order is what distinguishes them.
"""

from __future__ import annotations

from kenforma.geometry import part_geometry_hash
from kenforma.part import Material, Part
from kenforma.units import UnitSystem, degree, mm


def _part() -> Part:
    return Part(name='order', units=UnitSystem(length=mm, angle=degree),
                material=Material.aluminum())


def _ordered(specs: tuple[tuple[str, float], ...]) -> Part:
    """One extrude per ``(name, depth_mm)``, pads stepped in X.

    Each feature keeps the name and the depth it is given. The only
    thing a caller changes by passing the pairs in another sequence is
    build order.
    """
    part = _part()
    for index, (name, depth) in enumerate(specs):
        x0 = 20.0 * index

        @part.sketch(part.XY_plane, name=f'sk{index}')
        def pad(sk, x0=x0):
            sk.polyline([
                (x0 * mm, 0 * mm),
                ((x0 + 10) * mm, 0 * mm),
                ((x0 + 10) * mm, 10 * mm),
                (x0 * mm, 10 * mm),
            ])
            return sk

        part.extrude(pad, depth=depth * mm, name=name)
    return part


class TestFeatureOrderIsIdentity:

    def test_swapping_order_changes_the_hash(self):
        """Same names, same parameters, opposite build order.

        ``Boss1`` is still 5 mm and ``Boss2`` is still 30 mm. The hash
        follows the order those lines are written in, which is the
        order the features were built.
        """
        forward = _ordered((('Boss1', 5.0), ('Boss2', 30.0)))
        reverse = _ordered((('Boss2', 30.0), ('Boss1', 5.0)))
        assert [n.name for n in forward.features if n.kind == 'extrude'] == [
            'Boss1', 'Boss2']
        assert [n.name for n in reverse.features if n.kind == 'extrude'] == [
            'Boss2', 'Boss1']
        assert part_geometry_hash(forward) != part_geometry_hash(reverse)

    def test_swapped_params_on_one_name_hash_differently(self):
        """Rib 5 mm then Rib 30 mm is not Rib 30 mm then Rib 5 mm."""
        thin_first = _ordered((('Rib', 5.0), ('Rib', 30.0)))
        thick_first = _ordered((('Rib', 30.0), ('Rib', 5.0)))
        assert part_geometry_hash(thin_first) != part_geometry_hash(thick_first)

    def test_an_identical_order_rebuilds_equal(self):
        specs = (('Boss1', 5.0), ('Boss2', 30.0))
        assert part_geometry_hash(_ordered(specs)) == part_geometry_hash(
            _ordered(specs))
