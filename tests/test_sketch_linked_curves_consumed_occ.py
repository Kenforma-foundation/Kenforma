"""l39_307: a linked curve reads the model as it stood before its sketch.

A cut or extrude of the sketch comes after the sketch, so the whole
model has already lost (cut) or merged (join) the face a
``face_curves`` / face ``intersection_curve`` reads. The source must be
matched on the pre-sketch shape, the same stop the body path uses
(``_stop_before_sketch``).
"""
import pytest

pytest.importorskip('OCC.Core')

from kenforma.sketch import _linked as L  # noqa: E402
from tests.test_ui_l39_linked_curves import USED  # noqa: E402

pytestmark = pytest.mark.occ

BASE = USED.replace(
    "part.cut_extrude(cut_profile, depth=side, name='Cut1')", '')

CALLS = {
    'face_curves': "sk.face_curves('Pad.top', u=1, v=1)",
    'intersection': "sk.intersection_curve('Pad')",
    'silhouette': "sk.silhouette('Boss')",
}


def _source(call, consumer):
    return (BASE + '\n@part.sketch(part.XZ_plane)\n'
            'def link_profile(sk):\n'
            f'    {call}\n'
            '    return sk\n\n' + consumer + '\n')


def _run(src):
    g = {}
    exec(compile(src, '<l39_307>', 'exec'), g)
    return g


def _area(faces):
    from OCC.Core.BRepGProp import brepgprop
    from OCC.Core.GProp import GProp_GProps
    total = 0.0
    for face in faces:
        props = GProp_GProps()
        brepgprop.SurfaceProperties(face, props)
        total += props.Mass()
    return total


def _sk(g, name):
    """The registered Sketch (the module global is its decorator)."""
    for node in g['part']._features:
        if node.kind == 'sketch' and node.name == name:
            return node.params['sketch']
    raise AssertionError(f'no sketch {name!r}')


def _curve_key(sketch):
    found = L.linked_entities(sketch)
    assert found
    return sorted(
        (round(x * 1000.0, 6) + 0.0, round(y * 1000.0, 6) + 0.0)
        for entity in found for x, y in L._points_si(entity))


@pytest.fixture(autouse=True)
def _no_disk_cache(monkeypatch):
    # The on-disk B-rep cache is off under pytest already; say so, so a
    # cache-on rerun is a deliberate edit and not a silent env change.
    monkeypatch.setenv('KENFORMA_NO_CACHE', '1')


class TestPreSketchFace:
    def test_consumed_sketch_matches_the_face_before_it(self):
        # USED: Cut1 consumes cut_profile and removes Pad.top whole.
        g = _run(USED)
        part, sk = g['part'], _sk(g, 'cut_profile')
        faces = L._occ_faces(part, 'Pad.top', L.FACE_CURVES, sketch=sk)
        # Pad.top before the cut: 40x40 less the 20x20 boss footprint.
        assert _area(faces) == pytest.approx(1200.0, rel=1e-6)

    def test_pre_sketch_match_keeps_the_whole_model_bundle(self):
        # Alternating whole-model and pre-sketch matches must not evict
        # each other's face bundle (castle_dice_tower: 1272 faces).
        g = _run(USED)
        part, sk = g['part'], _sk(g, 'cut_profile')
        L._occ_faces(part, 'Pad.top', L.FACE_CURVES)
        registry = part.named_face('Pad.top')._registry
        whole = registry._cached_match_bundle
        L._occ_faces(part, 'Pad.top', L.FACE_CURVES, sketch=sk)
        assert registry._cached_match_bundle is whole

    def test_whole_model_match_is_a_different_face(self):
        # Why the stop matters: after Cut1 the whole-model match for
        # Pad.top is a 20x20 remnant, not the face the sketch saw.
        g = _run(USED)
        faces = L._occ_faces(g['part'], 'Pad.top', L.FACE_CURVES)
        assert _area(faces) == pytest.approx(400.0, rel=1e-6)

    def test_unregistered_sketch_reads_the_whole_model(self, monkeypatch):
        g = _run(BASE)
        seen = []
        real = L._evaluate_model
        monkeypatch.setattr(
            L, '_evaluate_model',
            lambda part, stop_after=None: (
                seen.append(stop_after), real(part, stop_after))[1])
        assert L._try_occ_faces(g['part'], 'Pad.top') != ()
        assert L._try_occ_faces(g['part'], 'Pad.top', sketch=None) != ()
        assert seen == []

    def test_sketch_with_no_consumer_reads_the_whole_model(
            self, monkeypatch):
        g = _run(_source(CALLS['face_curves'], 'link_profile()'))
        seen = []
        real = L._evaluate_model
        monkeypatch.setattr(
            L, '_evaluate_model',
            lambda part, stop_after=None: (
                seen.append(stop_after), real(part, stop_after))[1])
        assert L._try_occ_faces(
            g['part'], 'Pad.top', sketch=_sk(g, 'link_profile')) != ()
        assert seen == []


class TestConsumers:
    @pytest.mark.parametrize('kind', ['intersection', 'silhouette'])
    @pytest.mark.parametrize('consumer', [
        "part.cut_extrude(link_profile, depth=5.0 * mm, name='Cut2')",
        "part.extrude(link_profile, depth=5.0 * mm, name='Rib')",
    ], ids=['cut', 'join'])
    def test_body_sources_resolve_under_both_consumers(self, kind, consumer):
        called = _run(_source(CALLS[kind], 'link_profile()'))
        used = _run(_source(CALLS[kind], consumer))
        assert _curve_key(_sk(used, 'link_profile')) == _curve_key(
            _sk(called, 'link_profile'))

    def test_joined_body_source_forwards_the_exploded_solids(
            self, monkeypatch):
        # QA2 #4319 K1: the two-holder check only sees the other solids
        # if _evaluate_named_body forwards them; a call site that drops
        # the third argument passed every earlier pin.
        seen = []
        real = L._seed_is_other_body

        def spy(seed, solid, solids=()):
            seen.append(len(tuple(solids)))
            return real(seed, solid, solids)

        monkeypatch.setattr(L, '_seed_is_other_body', spy)
        _run(_source(CALLS['silhouette'], 'link_profile()'))
        assert seen and all(n >= 1 for n in seen), seen

    def test_face_curves_under_a_thin_cut(self):
        called = _run(_source(CALLS['face_curves'], 'link_profile()'))
        used = _run(_source(
            CALLS['face_curves'],
            "part.cut_extrude(link_profile, depth=5.0 * mm, "
            "thin=1.0 * mm, name='Cut2')"))
        assert _curve_key(_sk(used, 'link_profile')) == _curve_key(
            _sk(called, 'link_profile'))

    def test_face_curves_under_a_join_names_the_open_loop(self):
        # The Rib merges Pad.top into a wider face. The source must
        # still resolve; the refusal is the profile's, not the link's.
        with pytest.raises(Exception) as info:
            _run(_source(
                CALLS['face_curves'],
                "part.extrude(link_profile, depth=5.0 * mm, name='Rib')"))
        text = str(info.value)
        assert 'open loop' in text
        assert 'source is missing' not in text

    def test_face_curves_in_the_cut_that_removes_the_face(self):
        src = USED.replace(
            "name='cut')\n    return sk",
            "name='cut')\n    " + CALLS['face_curves'] + "\n    return sk")
        with pytest.raises(Exception) as info:
            _run(src)
        text = str(info.value)
        assert 'source is missing' not in text
        assert 'open loop' in text


class TestPreSketchEdges:
    """Pins for #4325 paths its own tests left open (QA2 FU-1/FU-2, Kernel K1)."""

    def test_sketch_of_another_part_reads_the_whole_model(self, monkeypatch):
        # QA2 FU-1: a real Sketch that is not in this part's features
        # (sk_index is None) reads the whole model and never evaluates.
        # test_unregistered_sketch_reads_the_whole_model passes sketch=None.
        g, other = _run(USED), _run(USED)
        seen = []
        real = L._evaluate_model
        monkeypatch.setattr(
            L, '_evaluate_model',
            lambda part, stop_after=None: (
                seen.append(stop_after), real(part, stop_after))[1])
        stranger = _sk(other, 'cut_profile')
        assert L._sketch_feature(g['part'], stranger) == (None, None)
        faces = L._try_occ_faces(g['part'], 'Pad.top', sketch=stranger)
        assert faces != ()
        assert _area(faces) == pytest.approx(400.0, rel=1e-6)
        assert seen == []

    def test_pre_sketch_refusal_is_not_swallowed(self, monkeypatch):
        # QA2 FU-2 / Kernel N3: a LinkedError from the pre-sketch walk
        # reaches the caller with its own code, not 'missing_source'.
        g = _run(USED)
        part, sk = g['part'], _sk(g, 'cut_profile')

        def refuse(part, stop_after=None):
            raise L.LinkedError(L.OCC_REQUIRED, code='occ_required')

        monkeypatch.setattr(L, '_evaluate_model', refuse)
        with pytest.raises(L.LinkedError) as info:
            L._try_occ_faces(part, 'Pad.top', sketch=sk)
        assert info.value.code == 'occ_required'
        with pytest.raises(L.LinkedError) as info:
            L._occ_faces(part, 'Pad.top', L.FACE_CURVES, sketch=sk)
        assert info.value.code == 'occ_required'

    def test_face_intersection_under_a_thin_cut(self):
        # Kernel K1 (#4325 N2): _occ_target forwards the sketch, so a
        # face ident under a later cut still reads Pad.top as it stood
        # before the sketch.
        call = "sk.intersection_curve('Pad.top')"
        called = _run(_source(call, 'link_profile()'))
        used = _run(_source(
            call, "part.cut_extrude(link_profile, depth=5.0 * mm, "
            "thin=1.0 * mm, name='Cut2')"))
        assert _curve_key(_sk(used, 'link_profile')) == _curve_key(
            _sk(called, 'link_profile')) == [(0.0, 8.0), (40.0, 8.0)]

