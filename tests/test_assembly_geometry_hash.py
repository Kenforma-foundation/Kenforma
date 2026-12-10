"""
tests/test_assembly_geometry_hash.py
=====================================
The assembly geometry hash — what changed about *this arrangement of
these parts*.

``docs/phase-d6-assembly-drawing-design.md`` §5, and Andrew's Q2 answer:
it gets its own field rather than reusing ``PartRef.geometry_hash``, so
a stale drawing can say **why** it is stale.

The gap it closes
-----------------
``part_geometry_hash`` answers "is this the same part" and is
deliberately blind to placement —
``test_geometry_hash.py::test_a_placement_is_not_geometry`` pins that,
and it is what makes the part hash usable as a cross-repo pin. Move the
starfighter's ``S_FOIL_ANGLE`` from 0° to 30° and **every part hash is
unchanged** while the drawing, which is a picture of the relationship,
is stale. The control test below asserts exactly that pair of facts
together, because either alone proves nothing.

The two properties, and why both are easy to get wrong
------------------------------------------------------
* **A re-solve reproducing the same poses must not move the hash.** The
  solver converges to floating-point noise; a hash that moved on the
  last bit would report every rebuild as a change, which is a
  change-detector nobody reads.
* **A pose change must move it.** A hash that misses the thing it exists
  to catch is worse than none, because it is trusted.

The OCC-marked half builds the real starfighter three times. The rest
runs on a fake assembly and needs no kernel.
"""

from __future__ import annotations

import shutil
import tempfile
from pathlib import Path

import pytest

from kenforma.geometry.assembly_hashing import (              # noqa: E402
    ASSEMBLY_HASH_VERSION,
    assembly_geometry_hash,
    assembly_hash_components,
)
from kenforma.geometry.hashing import GeometryHashError       # noqa: E402


EXAMPLES = Path(__file__).parent.parent / 'examples'


# ── A fake assembly, for everything that needs no kernel ─────────────────────

class _FakePart:
    def __init__(self, name):
        self.name = name


class _FakeInstance:
    def __init__(self, name, part, transform):
        self.name = name
        self.part = part
        self.transform = transform


class _FakeAssembly:
    def __init__(self, instances, mates=()):
        self.instances = list(instances)
        self.mates = list(mates)
        self.name = 'fake'


def _pose(tx=0.0, ty=0.0, tz=0.0):
    return [[1.0, 0.0, 0.0, tx],
            [0.0, 1.0, 0.0, ty],
            [0.0, 0.0, 1.0, tz],
            [0.0, 0.0, 0.0, 1.0]]


@pytest.fixture
def stub_part_hash(monkeypatch):
    """The part hash is another module's contract; stub it so a failure
    here is about this one."""
    monkeypatch.setattr(
        'kenforma.geometry.assembly_hashing.part_geometry_hash',
        lambda part: f'sha256:{part.name}')


def _assembly(*poses, mates=()):
    return _FakeAssembly(
        [_FakeInstance(f'i{n}', _FakePart(f'part_{n}'), pose)
         for n, pose in enumerate(poses)],
        mates=mates)


class TestItIsDeterministic:

    def test_the_same_assembly_twice_is_the_same_hash(self, stub_part_hash):
        a = _assembly(_pose(), _pose(1.0, 2.0, 3.0))
        b = _assembly(_pose(), _pose(1.0, 2.0, 3.0))
        assert assembly_geometry_hash(a) == assembly_geometry_hash(b)

    def test_floating_point_noise_below_the_digit_floor_is_absorbed(
            self, stub_part_hash):
        """The property that keeps the hash readable.

        The solver converges, it does not land exactly, so a rebuild
        differs in the last bits. A hash that moved on those would call
        every rebuild a change.
        """
        settled = _assembly(_pose(), _pose(1.0, 2.0, 3.0))
        noisy = _assembly(_pose(), _pose(1.0 + 1e-15, 2.0, 3.0 - 4e-16))
        assert assembly_geometry_hash(settled) == assembly_geometry_hash(noisy)

    def test_a_real_movement_above_the_floor_is_not_absorbed(
            self, stub_part_hash):
        """The other side of the same coin: the rounding must not be so
        coarse that it swallows a change anyone cares about. A micron on
        a 100 mm part is six digits; the floor is twelve."""
        a = _assembly(_pose(), _pose(1.0, 2.0, 3.0))
        b = _assembly(_pose(), _pose(1.000001, 2.0, 3.0))
        assert assembly_geometry_hash(a) != assembly_geometry_hash(b)


class TestItSeesWhatItShould:

    def test_a_pose_change_moves_it(self, stub_part_hash):
        a = _assembly(_pose(), _pose(1.0, 0.0, 0.0))
        b = _assembly(_pose(), _pose(1.0, 0.0, 5.0))
        assert assembly_geometry_hash(a) != assembly_geometry_hash(b)

    def test_identity_part_pose_keeps_todays_hash(self, stub_part_hash):
        assert ASSEMBLY_HASH_VERSION == 1
        a = _assembly(_pose(1.0, 0.0, 0.0))
        b = _assembly(_pose(1.0, 0.0, 0.0))
        b.instances[0].part._pose = [
            [1.0, 0.0, 0.0, 0.0],
            [0.0, 1.0, 0.0, 0.0],
            [0.0, 0.0, 1.0, 0.0],
            [0.0, 0.0, 0.0, 1.0],
        ]
        assert assembly_geometry_hash(a) == assembly_geometry_hash(b)

    def test_non_identity_part_set_pose_moves_the_assembly_hash(
            self, stub_part_hash):
        assert ASSEMBLY_HASH_VERSION == 1
        a = _assembly(_pose(1.0, 0.0, 0.0))
        b = _assembly(_pose(1.0, 0.0, 0.0))
        b.instances[0].part._pose = [
            [1.0, 0.0, 0.0, 0.012],
            [0.0, 1.0, 0.0, 0.0],
            [0.0, 0.0, 1.0, 0.0],
            [0.0, 0.0, 0.0, 1.0],
        ]
        assert assembly_geometry_hash(a) != assembly_geometry_hash(b)

    def test_a_changed_part_moves_it(self, monkeypatch):
        """The two hashes compose rather than duplicating each other: an
        instance line carries the part's hash, so a part whose geometry
        moved reads as changed here too."""
        hashes = {'part_0': 'sha256:before'}
        monkeypatch.setattr(
            'kenforma.geometry.assembly_hashing.part_geometry_hash',
            lambda part: hashes[part.name])
        assembly = _assembly(_pose())
        before = assembly_geometry_hash(assembly)
        hashes['part_0'] = 'sha256:after'
        assert assembly_geometry_hash(assembly) != before

    def test_reordering_the_instances_moves_it(self, stub_part_hash):
        """Insert order is meaningful — it is what BOM item numbers run
        in — so it is not sorted away."""
        a = _assembly(_pose(1.0), _pose(2.0))
        b = _FakeAssembly(list(reversed(_assembly(_pose(1.0),
                                                  _pose(2.0)).instances)))
        assert assembly_geometry_hash(a) != assembly_geometry_hash(b)

    def test_a_changed_mate_parameter_moves_it(self, stub_part_hash):
        """Two assemblies with identical parts at identical poses can
        still be different designs: one holds its arrangement when a
        dimension changes and the other does not."""
        from kenforma.assembly import MateType

        class _Mate:
            def __init__(self, offset):
                self.kind = MateType.OFFSET
                self.name = 'm'
                self.entity_a = self.entity_b = None
                self.offset_si = offset
                self.angle_rad = 0.0

        a = _assembly(_pose(), mates=(_Mate(0.010),))
        b = _assembly(_pose(), mates=(_Mate(0.011),))
        assert assembly_geometry_hash(a) != assembly_geometry_hash(b)

    def test_the_version_is_in_the_digest(self, stub_part_hash, monkeypatch):
        """A stored hash from an older canonical form must compare
        unequal rather than appear to match."""
        assembly = _assembly(_pose())
        before = assembly_geometry_hash(assembly)
        monkeypatch.setattr(
            'kenforma.geometry.assembly_hashing.ASSEMBLY_HASH_VERSION',
            ASSEMBLY_HASH_VERSION + 1)
        assert assembly_geometry_hash(assembly) != before


class TestItRefusesRatherThanGuessing:

    def test_an_unresolved_part_raises(self, stub_part_hash):
        assembly = _assembly(_pose())
        assembly.instances[0].part = None
        with pytest.raises(GeometryHashError) as excinfo:
            assembly_geometry_hash(assembly)
        message = str(excinfo.value)
        assert 'i0' in message
        assert 'cannot be hashed' in message

    def test_a_nan_pose_raises(self, stub_part_hash):
        """Inherited from ``_num``, and worth one test: a model carrying
        NaN is broken, and a hash that accepted it would make the
        breakage look like an ordinary revision."""
        assembly = _assembly(_pose(float('nan')))
        with pytest.raises(GeometryHashError):
            assembly_geometry_hash(assembly)


class TestTheComponents:
    """Exposed for the same reason ``geometry_hash_components`` is: the
    drawing-relevant filter is a digest over a *subset* of these, so
    relevance is selection rather than a second hashing scheme."""

    def test_one_line_per_instance_and_mate(self, stub_part_hash):
        from kenforma.assembly import MateType

        class _Mate:
            kind = MateType.FIXED
            name = 'm'
            entity_a = entity_b = None
            offset_si = angle_rad = 0.0

        components = assembly_hash_components(
            _assembly(_pose(), _pose(1.0), mates=(_Mate(), _Mate())))
        assert len(components['instances']) == 2
        assert len(components['mates']) == 2
        assert all(line.startswith('instance|')
                   for line in components['instances'])
        assert all(line.startswith('mate|') for line in components['mates'])

    def test_zero_radius_is_omitted_nonzero_moves_the_hash(self, stub_part_hash):
        from kenforma.assembly import MateType

        class _Mate:
            def __init__(self, radius=0.0):
                self.kind = MateType.TANGENT
                self.name = 't'
                self.entity_a = self.entity_b = None
                self.offset_si = self.angle_rad = 0.0
                self.radius_si = radius

        bare = type('BareMate', (), {
            'kind': MateType.TANGENT, 'name': 't',
            'entity_a': None, 'entity_b': None,
            'offset_si': 0.0, 'angle_rad': 0.0,
        })()
        zero = _assembly(_pose(), mates=(_Mate(0.0),))
        missing = _assembly(_pose(), mates=(bare,))
        nonzero = _assembly(_pose(), mates=(_Mate(0.008),))
        assert assembly_geometry_hash(zero) == assembly_geometry_hash(missing)
        assert assembly_geometry_hash(nonzero) != assembly_geometry_hash(zero)

    def test_a_subset_digest_is_stable(self, stub_part_hash):
        """What the relevance filter will do: hash the lines a sheet
        references. Two assemblies differing only outside that subset
        give the same subset digest."""
        import hashlib

        def subset(assembly, names):
            lines = [line for line in
                     assembly_hash_components(assembly)['instances']
                     if line.split('|')[1] in names]
            return hashlib.sha256('\n'.join(lines).encode()).hexdigest()

        a = _assembly(_pose(), _pose(1.0), _pose(2.0))
        b = _assembly(_pose(), _pose(1.0), _pose(99.0))
        assert assembly_geometry_hash(a) != assembly_geometry_hash(b)
        assert subset(a, {'i0', 'i1'}) == subset(b, {'i0', 'i1'})


# ── The real thing ────────────────────────────────────────────────────────────

@pytest.mark.occ
class TestOnTheStarfighter:
    """Thirteen instances, twenty-eight mates, and one parameter that
    moves every wing."""

    @staticmethod
    def _build(tmp_path, angle_deg):
        """The starfighter at a given S-foil angle.

        Copied to a temp directory and edited, rather than mutating the
        shipped example.
        """
        from kenforma.runner import KenformaRunner

        tmp_path.mkdir(parents=True, exist_ok=True)
        for source in EXAMPLES.glob('starfighter*.kenforma'):
            shutil.copy(source, tmp_path / source.name)
        top = tmp_path / 'starfighter.kenforma'
        top.write_text(
            top.read_text(encoding='utf-8').replace(
                'S_FOIL_ANGLE = 30.0 * degree',
                f'S_FOIL_ANGLE = {angle_deg}.0 * degree'),
            encoding='utf-8')
        result = KenformaRunner().run(str(top))
        assert result.assembly is not None, result.errors
        return result.assembly

    def test_the_control_and_the_finding_together(self, tmp_path):
        """The whole argument for this module, in one test.

        Opening the S-foils leaves **every part hash unchanged** — a
        pose is not geometry, and that is right — while the assembly is
        plainly a different arrangement. Either half alone proves
        nothing: unchanged part hashes could mean nothing moved, and a
        moved assembly hash could mean a part changed.
        """
        from kenforma.geometry import part_geometry_hash

        pytest.importorskip('OCC.Core')
        closed = self._build(tmp_path / 'a', 0)
        attack = self._build(tmp_path / 'b', 30)

        parts_closed = {i.name: part_geometry_hash(i.part)
                        for i in closed.instances}
        parts_attack = {i.name: part_geometry_hash(i.part)
                        for i in attack.instances}
        assert parts_closed == parts_attack, (
            'a part hash moved with the S-foil angle, so the control this '
            'test rests on no longer holds')

        assert (assembly_geometry_hash(closed)
                != assembly_geometry_hash(attack)), (
            'the assembly hash did not notice every wing moving, which is '
            'the one thing it exists for')

    def test_rebuilding_at_the_same_angle_reproduces_it(self, tmp_path):
        """Determinism across processes' worth of solver noise, on the
        real solver rather than on a stub."""
        pytest.importorskip('OCC.Core')
        first = self._build(tmp_path / 'one', 30)
        second = self._build(tmp_path / 'two', 30)
        assert (assembly_geometry_hash(first)
                == assembly_geometry_hash(second))

    def test_it_covers_every_instance_and_mate(self, tmp_path):
        pytest.importorskip('OCC.Core')
        assembly = self._build(tmp_path, 30)
        components = assembly_hash_components(assembly)
        assert len(components['instances']) == assembly.n_instances == 13
        assert len(components['mates']) == assembly.n_mates == 28
