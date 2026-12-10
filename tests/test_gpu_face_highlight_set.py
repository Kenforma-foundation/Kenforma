"""A feature pick lights every face of the feature (#4256 FU(b), slice 1).

The GPU half: a capped uniform array of selected faces in
``kenforma/gpu/face_highlight.py`` and ``set_highlight_faces`` on the
viewport. Lead 2 rulings (2026-11-21): cap 16, over it the first 16 are
lit and one line is logged (no error); same colour as a face pick.

The shader's set test is run from its *emitted text* through
:mod:`kenforma.gpu.glsl_eval`, as tests/test_gpu_face_highlight.py does
for the single face. Wiring is checked on a stub that borrows the real
methods: QOpenGLWidget cannot be built under QT_QPA_PLATFORM=offscreen.
"""

from __future__ import annotations

import logging
import math
import re

import numpy as np
import pytest

import kenforma.gpu.face_highlight as fh
from kenforma.gpu.face_highlight import HighlightFace

MAX = fh.MAX_HIGHLIGHT_FACES


def _plane(z_m):
    return HighlightFace(fh.KIND_PLANE, (0.0, 0.0, z_m), (0.0, 0.0, 1.0))


def _faces():
    return [
        _plane(0.010),
        HighlightFace(fh.KIND_CYLINDER, (0.0, 0.0, 0.0), (0.0, 0.0, 1.0),
                      radius=0.005),
        HighlightFace(fh.KIND_CONE, (0.0, 0.0, 0.03), (0.0, 0.0, -1.0),
                      half_angle=math.radians(30.0)),
    ]


# -- the emitted GLSL ---------------------------------------------------------

def test_the_cap_is_sixteen():
    assert MAX == 16


def test_set_distance_is_the_nearest_face_of_the_set():
    rng = np.random.default_rng(4256)
    pts = rng.uniform(-0.04, 0.04, size=(400, 3))
    faces = _faces()
    got = fh.set_distance_from_glsl()(pts, faces)
    want = np.array([min(fh.distance_to_surface(f, p) for f in faces)
                     for p in pts])
    np.testing.assert_allclose(got, want, rtol=0, atol=1e-12)


def test_an_empty_set_is_on_nothing():
    pts = np.array([[0.0, 0.0, 0.0], [0.01, 0.0, 0.01]])
    got = fh.set_distance_from_glsl()(pts, [])
    assert np.all(got >= 1.0e8)


def test_every_one_of_the_sixteen_slots_is_tested():
    """One plane per slot at z = i mm: a point on plane i is at 0 only
    if slot i is in the unrolled chain."""
    faces = [_plane(i / 1000.0) for i in range(MAX)]
    pts = np.array([[0.003, -0.002, i / 1000.0] for i in range(MAX)])
    got = fh.set_distance_from_glsl()(pts, faces)
    np.testing.assert_allclose(got, 0.0, atol=1e-12)
    # A point half-way between planes is 0.5 mm from the nearest.
    mid = fh.set_distance_from_glsl()(
        np.array([[0.0, 0.0, 0.0105]]), faces)
    np.testing.assert_allclose(mid, 0.0005, atol=1e-12)


def test_a_seventeenth_face_is_not_uploaded():
    faces = [_plane(i / 1000.0) for i in range(MAX + 1)]
    got = fh.set_distance_from_glsl()(
        np.array([[0.0, 0.0, MAX / 1000.0]]), faces)
    np.testing.assert_allclose(got, 0.001, atol=1e-12)


def test_the_block_declares_the_set_arrays_at_the_cap():
    glsl = fh.face_highlight_glsl()
    assert 'uniform int   uHighlightSetCount;' in glsl
    for typ, name in (('int  ', 'Kind'), ('vec3 ', 'Origin'),
                      ('vec3 ', 'Axis'), ('float', 'Radius'),
                      ('float', 'Angle')):
        assert f'uniform {typ} uHighlightSet{name}[{MAX}];' in glsl
    body = glsl.split('float faceSetDistance(vec3 p)')[1].split('return')[0]
    slots = [int(i) for i in re.findall(r'uHighlightSetKind\[(\d+)\]', body)]
    assert slots == list(range(MAX))


def _body(glsl, sig):
    return ' '.join(glsl.split(sig)[1].split('}')[0].strip(' {\n').split())


def test_on_and_off_read_the_set():
    """Exact text: on = single slot OR set; off = either set AND not on."""
    glsl = fh.face_highlight_glsl()
    assert _body(glsl, 'bool onHighlightedFace(vec3 p)') == (
        'return (uHighlightKind != 0 && faceHighlightDistance(p) '
        '<= uHighlightTol) || (uHighlightSetCount > 0 && '
        'faceSetDistance(p) <= uHighlightTol);')
    assert _body(glsl, 'bool offHighlightedFace(vec3 p)') == (
        'return (uHighlightKind != 0 || uHighlightSetCount > 0) '
        '&& !onHighlightedFace(p);')


# -- the uniform map ----------------------------------------------------------

def test_the_upload_is_padded_and_capped():
    u = fh.highlight_set_uniforms([_plane(0.001)] * 3)
    assert u['uHighlightSetCount'] == 3
    assert len(u['uHighlightSetKind']) == MAX
    assert u['uHighlightSetKind'][:4] == [fh.KIND_PLANE] * 3 + [fh.KIND_NONE]
    many = fh.highlight_set_uniforms([_plane(i / 1000.0)
                                      for i in range(MAX + 4)])
    assert many['uHighlightSetCount'] == MAX
    assert many['uHighlightSetOrigin'][MAX - 1] == (0.0, 0.0, 0.015)
    assert len(many['uHighlightSetOrigin']) == MAX


# -- the viewport -------------------------------------------------------------

from kenforma.ui.gl.viewport import KenformaGLViewport  # noqa: E402

_BAD = 'Nope.face'


class _View:
    set_highlight_faces = KenformaGLViewport.set_highlight_faces
    set_highlight_face = KenformaGLViewport.set_highlight_face
    clear_highlight_face = KenformaGLViewport.clear_highlight_face
    highlight_faces = KenformaGLViewport.highlight_faces
    highlight_face = KenformaGLViewport.highlight_face
    _resolve_face = KenformaGLViewport._resolve_face
    _set_highlight_uniforms = KenformaGLViewport._set_highlight_uniforms
    _instance_at = KenformaGLViewport._instance_at
    emphasis_colors = KenformaGLViewport.DEFAULT_EMPHASIS_COLORS
    DEFAULT_EMPHASIS_COLORS = KenformaGLViewport.DEFAULT_EMPHASIS_COLORS

    def __init__(self):
        self._highlight_face = None
        self._highlight_faces = ()
        self._hover_face = None
        self._selected_instance = -1
        self._assembly_instances = []
        self._part_ref = None
        self.selected = []
        self.updates = 0

    def set_selected_instance(self, idx):
        self.selected.append(idx)
        self._selected_instance = idx

    def _face_attrs(self, instance_idx, identifier):
        return None  # every identifier is unplaceable in this stub

    def pick_depth_scale(self):
        return 1.0

    def update(self):
        self.updates += 1


def test_set_highlight_faces_lights_each_placeable_face_once():
    v = _View()
    a, b = _plane(0.001), _plane(0.002)
    assert v.set_highlight_faces(None, [a, _BAD, b, a]) == 2
    assert v.highlight_faces() == (a, b)
    assert v.highlight_face() is None
    assert v.selected == [0]          # a part run selects instance 0
    assert v.updates == 1


def test_nothing_placeable_keeps_the_whole_instance():
    v = _View()
    assert v.set_highlight_faces(3, [_BAD]) == 0
    assert v.highlight_faces() == ()
    assert v.selected == [3]


def test_over_the_cap_lights_the_first_sixteen_and_logs_once(caplog):
    v = _View()
    faces = [_plane(i / 1000.0) for i in range(MAX + 5)]
    with caplog.at_level(logging.INFO, logger='kenforma.viewport'):
        n = v.set_highlight_faces(None, faces)
    assert n == MAX
    assert v.highlight_faces() == tuple(faces[:MAX])
    lines = [r for r in caplog.records if r.name == 'kenforma.viewport']
    assert len(lines) == 1
    assert lines[0].levelno == logging.INFO
    assert lines[0].getMessage() == (
        f'face highlight: {MAX + 5} faces, lighting the first {MAX}')


def test_at_the_cap_nothing_is_logged(caplog):
    v = _View()
    with caplog.at_level(logging.INFO, logger='kenforma.viewport'):
        assert v.set_highlight_faces(
            None, [_plane(i / 1000.0) for i in range(MAX)]) == MAX
    assert not [r for r in caplog.records if r.name == 'kenforma.viewport']


def test_one_face_replaces_the_set_and_the_set_replaces_one_face():
    v = _View()
    a, b, c = _plane(0.001), _plane(0.002), _plane(0.003)
    v.set_highlight_faces(None, [a, b])
    assert v.set_highlight_face(None, c) is True
    assert v.highlight_faces() == ()
    assert v.highlight_face() == c
    v.set_highlight_faces(None, [a, b])
    assert v.highlight_face() is None
    assert v.highlight_faces() == (a, b)


def test_the_same_set_again_does_not_repaint():
    v = _View()
    a, b = _plane(0.001), _plane(0.002)
    v.set_highlight_faces(None, [a, b])
    before = v.updates
    v.set_highlight_faces(None, [a, b])
    assert v.updates == before


def test_clear_drops_the_set():
    v = _View()
    v._assembly_instances = [object()]  # assembly: clear keeps selection
    v.set_highlight_faces(0, [_plane(0.001)])
    v.clear_highlight_face()
    assert v.highlight_faces() == ()
    assert v.selected == [0]


# -- #4265 UI FU-1..3: the set's other drop paths ----------------------------

class _RealSelectView(_View):
    """_View with the widget's own ``set_selected_instance``."""
    set_selected_instance = KenformaGLViewport.set_selected_instance


def test_selecting_another_instance_drops_the_set():
    # FU-1: the set belongs to the instance it was resolved on.
    v = _RealSelectView()
    v._assembly_instances = [None, None]
    a = _plane(0.001)
    v.set_highlight_faces(0, [a])
    v.set_selected_instance(0)        # the same instance keeps it
    assert v.highlight_faces() == (a,)
    v.set_selected_instance(1)
    assert v.highlight_faces() == ()
    assert v.highlight_face() is None


def test_a_part_run_clear_drops_the_set_with_nothing_selected():
    # FU-2: the part-run branch with no instance selected still clears.
    v = _View()
    v._part_ref = object()
    v._highlight_faces = (_plane(0.001),)
    before = v.updates
    v.clear_highlight_face()
    assert v.highlight_faces() == ()
    assert v.updates == before + 1
    assert v.selected == []


def test_an_unplaceable_set_after_one_face_falls_back_to_the_instance():
    # FU-3 (k): same instance, one face lit, then a set with nothing
    # placeable: the whole instance is the emphasis, not the old face.
    v = _View()
    assert v.set_highlight_face(2, _plane(0.001)) is True
    assert v.set_highlight_faces(2, [_BAD]) == 0
    assert v.highlight_face() is None
    assert v.highlight_faces() == ()


def test_an_unplaceable_face_while_a_set_is_lit_falls_back_to_the_instance():
    # FU-3 (l): same instance, a set lit, then one unplaceable face.
    v = _View()
    v.set_highlight_faces(2, [_plane(0.001), _plane(0.002)])
    assert v.set_highlight_face(2, _BAD) is False
    assert v.highlight_faces() == ()
    assert v.highlight_face() is None


def _record_uniforms(view):
    import kenforma.ui.gl.viewport as vp
    sent = {}
    missing = object()
    saved = {fn: getattr(vp, fn, missing)
             for fn in ('glUniform1i', 'glUniform1f', 'glUniform3f',
                        'glUniform1iv')}

    def rec(fn):
        def f(loc, *a):
            sent[loc] = a
        return f
    try:
        for fn in saved:
            setattr(vp, fn, rec(fn))
        view._set_highlight_uniforms(lambda n: n)
    finally:
        for fn, original in saved.items():
            if original is missing:
                delattr(vp, fn)
            else:
                setattr(vp, fn, original)
    return sent


def test_the_set_is_uploaded_padded_and_fills_the_selected_slot():
    v = _View()
    a, b = _plane(0.001), _plane(0.002)
    v.set_highlight_faces(None, [a, b])
    sent = _record_uniforms(v)
    assert sent['uHighlightSetCount'] == (2,)
    count, kinds = sent['uHighlightSetKind']
    assert count == MAX
    assert list(kinds) == [fh.KIND_PLANE] * 2 + [fh.KIND_NONE] * (MAX - 2)
    assert sent['uHighlightSetOrigin[1]'] == (0.0, 0.0, 0.002)
    assert sent[f'uHighlightSetOrigin[{MAX - 1}]'] == (0.0, 0.0, 0.0)
    # Every `uHighlightKind == 0` arm in shaders.py must read "a face is
    # resolved": the first face of the set fills the single slot.
    assert sent['uHighlightKind'] == (fh.KIND_PLANE,)
    assert sent['uHighlightOrigin'] == (0.0, 0.0, 0.001)


def test_a_shorter_set_leaves_no_tail_and_none_sends_kind_zero():
    v = _View()
    v.set_highlight_faces(None, [_plane(i / 1000.0) for i in range(5)])
    _record_uniforms(v)
    v.set_highlight_faces(None, [_plane(0.009)])
    sent = _record_uniforms(v)
    assert list(sent['uHighlightSetKind'][1]) == (
        [fh.KIND_PLANE] + [fh.KIND_NONE] * (MAX - 1))
    v.clear_highlight_face()
    sent = _record_uniforms(v)
    assert sent['uHighlightSetCount'] == (0,)
    assert sent['uHighlightKind'] == (fh.KIND_NONE,)


def test_every_declared_set_uniform_is_sent():
    v = _View()
    sent = _record_uniforms(v)
    declared = re.findall(r'^uniform \w+\s+(uHighlightSet\w+)(\[(\d+)\])?;',
                          fh.face_highlight_glsl(), re.M)
    assert declared
    for name, _arr, n in declared:
        if not n or name == 'uHighlightSetKind':
            assert name in sent, name
        else:
            for i in range(int(n)):
                assert f'{name}[{i}]' in sent, f'{name}[{i}]'


@pytest.mark.parametrize('n', [0, 1, MAX])
def test_the_paint_gate_stays_native_with_a_set(n):
    """A resolved face keeps the paint at full scale; so must a set."""
    gate = None
    for name, fn in KenformaGLViewport.__dict__.items():
        if callable(fn) and 'must stay native' in (fn.__doc__ or ''):
            gate = fn
            break
    assert gate is not None
    v = _View()
    v._selected_list = []
    v._multi_emphasis = False
    v._highlight_faces = tuple(_plane(i / 1000.0) for i in range(n))
    assert gate(v) is bool(n)
