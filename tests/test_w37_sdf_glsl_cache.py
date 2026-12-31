"""Plain-tier tests for Wave 37 PR 3/3: HMAC-signed GLSL SDF cache & shader binary cache."""

from __future__ import annotations

import types

import numpy as np
import pytest

from kenforma.color import ColorRegistry
from kenforma.part import Material, Part
from kenforma.ui.gl._sdf_glsl_cache import (
    SDF_CACHE_DIR_ENV,
    SDF_CACHE_ENV,
    assembly_sdf_cache_key,
    clear_sdf_glsl_cache,
    load_sdf_cache_entry,
    part_sdf_cache_key,
)
from kenforma.ui.gl._shader_binary_cache import (
    SHADER_BINARY_CACHE_DIR_ENV,
    gl_program_binary_supported,
    try_load_program_binary,
    try_save_program_binary,
)
from kenforma.ui.gl.compiler import GlslSdfCompiler
from kenforma.units import UnitSystem, mm


def _make_part(name: str = 'w37_box', depth_mm: float = 10.0) -> Part:
    part = Part(name=name, units=UnitSystem('mm', 'degree'),
                material=Material.aluminum(), registry=ColorRegistry())

    @part.sketch(part.XY_plane, name='BaseSk')
    def sk_fn(sk):
        sk.polyline([(0 * mm, 0 * mm), (20 * mm, 0 * mm), (20 * mm, 12 * mm), (0 * mm, 12 * mm)], name='p')
        return sk

    part.extrude(sk_fn, depth=depth_mm * mm, name='Pad')
    return part


def test_part_sdf_cache_byte_identical_and_invalidates_on_edit(tmp_path, monkeypatch):
    """Part compile hits HMAC-signed disk cache byte-identically and invalidates on edits."""
    monkeypatch.setenv(SDF_CACHE_DIR_ENV, str(tmp_path / 'sdf_glsl'))
    monkeypatch.delenv(SDF_CACHE_ENV, raising=False)
    clear_sdf_glsl_cache()

    part = _make_part('p1', 10.0)
    c1 = GlslSdfCompiler()
    glsl1 = c1.update_part(part)
    undrawn1 = list(c1.last_undrawn)
    assert len(list((tmp_path / 'sdf_glsl').glob('*.kfsdf'))) == 1

    # Simulate fresh process: clear memory LRU and forbid _build_maps
    clear_sdf_glsl_cache()
    c2 = GlslSdfCompiler()
    monkeypatch.setattr(c2, '_build_maps', lambda *_a, **_kw: (_ for _ in ()).throw(AssertionError('cache miss')))
    glsl2 = c2.update_part(part)
    assert glsl2 == glsl1
    assert c2.last_undrawn == undrawn1

    # Parameter or pose change must produce a new cache key
    k_orig = part_sdf_cache_key(c1, part)
    part.get_feature('Pad').params['depth_si'] = 0.025
    k_depth = part_sdf_cache_key(c1, part)
    assert k_depth != k_orig
    part.set_pose(5.0 * mm, 0.0 * mm, 0.0 * mm)
    assert part_sdf_cache_key(c1, part) != k_depth


def test_assembly_sdf_cache_byte_identical_and_invalidates_on_pose_vis_param(tmp_path, monkeypatch):
    """Assembly update_assembly() hits disk cache cleanly and invalidates on pose/visibility/param."""
    monkeypatch.setenv(SDF_CACHE_DIR_ENV, str(tmp_path / 'sdf_glsl'))
    monkeypatch.delenv(SDF_CACHE_ENV, raising=False)
    clear_sdf_glsl_cache()

    i1 = types.SimpleNamespace(name='Left', part=_make_part('left', 10.0), transform=np.eye(4, dtype=float), visible=True)
    t2 = np.array([[1, 0, 0, 0.05], [0, 1, 0, 0], [0, 0, 1, 0], [0, 0, 0, 1]], dtype=float)
    i2 = types.SimpleNamespace(name='Right', part=_make_part('right', 15.0), transform=t2, visible=True)
    asm = types.SimpleNamespace(name='w37_asm', instances=[i1, i2])

    c1 = GlslSdfCompiler()
    glsl1 = c1.update_assembly(asm)
    undrawn1 = list(c1.last_undrawn)
    keys1, xforms1 = c1._slot_fingerprints(asm)
    k1 = assembly_sdf_cache_key(c1, asm, keys1, xforms1)

    clear_sdf_glsl_cache()
    c2 = GlslSdfCompiler()
    monkeypatch.setattr(c2, 'compile_assembly', lambda *_a, **_kw: (_ for _ in ()).throw(AssertionError('cache miss')))
    glsl2 = c2.update_assembly(asm)
    assert glsl2 == glsl1
    assert c2.last_undrawn == undrawn1
    assert len(c2.last_instance_transforms or ()) == len(c1.last_instance_transforms or ())

    # Pose change invalidates key
    i2.transform[0, 3] = 0.09
    keys_p, xforms_p = c1._slot_fingerprints(asm)
    k_p = assembly_sdf_cache_key(c1, asm, keys_p, xforms_p)
    assert k_p != k1

    # Visibility change invalidates key
    i1.visible = False
    keys_v, xforms_v = c1._slot_fingerprints(asm)
    assert assembly_sdf_cache_key(c1, asm, keys_v, xforms_v) != k_p


def test_sdf_cache_hmac_rejects_tamper_and_honors_disable_env(tmp_path, monkeypatch):
    """Tampering with a .kfsdf file fails HMAC verification; KENFORMA_SDF_CACHE=0 disables."""
    monkeypatch.setenv(SDF_CACHE_DIR_ENV, str(tmp_path / 'sdf_glsl'))
    monkeypatch.delenv(SDF_CACHE_ENV, raising=False)
    clear_sdf_glsl_cache()

    part = _make_part('tamper_test', 10.0)
    c = GlslSdfCompiler()
    key = part_sdf_cache_key(c, part)
    c.update_part(part)
    clear_sdf_glsl_cache()

    f = (tmp_path / 'sdf_glsl') / f'{key}.kfsdf'
    raw = bytearray(f.read_bytes())
    raw[-1] ^= 0xFF
    f.write_bytes(bytes(raw))
    assert load_sdf_cache_entry(key) is None

    monkeypatch.setenv(SDF_CACHE_ENV, '0')
    assert part_sdf_cache_key(c, part) is None
    assert load_sdf_cache_entry(key) is None


class _MockBinaryGL:
    GL_LINK_STATUS, GL_PROGRAM_BINARY_LENGTH, GL_NUM_PROGRAM_BINARY_FORMATS = 0x8B82, 0x8741, 0x87FE

    def __init__(self, *, n_formats: int = 1, link_ok: bool = True):
        self.n_formats, self.link_ok, self.loaded = n_formats, link_ok, []

    def glGetString(self, e): return {0x1F00: b'MockV', 0x1F01: b'MockR', 0x1F02: b'4.6'}.get(e, b'')
    def glGetIntegerv(self, _e): return self.n_formats
    def glGetProgramiv(self, _p, pname):
        return (1 if self.link_ok else 0) if pname == self.GL_LINK_STATUS else 8
    def glGetProgramBinary(self, _p, _n): return (8, 36385, b'BINBYTES')
    def glProgramBinary(self, _p, fmt, data, _n): self.loaded.append((fmt, bytes(data)))


def test_shader_binary_cache_roundtrip_and_graceful_fallback(tmp_path, monkeypatch):
    """Shader binary cache saves/loads cleanly and falls back on 0 formats or bad link."""
    monkeypatch.setenv(SHADER_BINARY_CACHE_DIR_ENV, str(tmp_path / 'shader_bin'))
    v, f = '#version 330\nvoid main(){}', '#version 330\nvoid main(){}'

    llvmpipe = _MockBinaryGL(n_formats=0)
    assert gl_program_binary_supported(llvmpipe) is False
    assert try_load_program_binary(llvmpipe, 1, v, f) is False

    gl_ok = _MockBinaryGL(n_formats=1, link_ok=True)
    assert try_save_program_binary(gl_ok, 1, v, f) is True
    assert try_load_program_binary(gl_ok, 2, v, f) is True
    assert gl_ok.loaded == [(36385, b'BINBYTES')]

    gl_bad = _MockBinaryGL(n_formats=1, link_ok=False)
    assert try_load_program_binary(gl_bad, 3, v, f) is False
