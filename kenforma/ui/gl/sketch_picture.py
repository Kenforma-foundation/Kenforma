"""
kenforma.ui.gl.sketch_picture
=============================
Textured-quad underlay for ``sk.picture``.

One draw path: a world-space quad drawn after the solid. The SDF
march writes ``gl_FragDepth`` from the hit so the picture depth-tests
against the model. The quad is offset toward the camera so a
coplanar face does not hide it; the sketch being edited skips the
depth test. Each picture owns its VAO/VBO (bound before attrib
setup). The SDF compiler stays a sphere tracer. Pictures are
reference geometry — no compiler kind, no STEP solid, no pick
target.

Colour space: the quad is drawn after the main pass into the widget
framebuffer, which is not an sRGB render target. PNG/JPEG bytes are
uploaded as ``GL_RGBA`` / ``GL_UNSIGNED_BYTE`` (straight alpha, not
premultiplied) and written as-is, matching an sRGB-encoded 8-bit
image. If the framebuffer becomes an sRGB or linear-HDR target, this
needs ``GL_SRGB8_ALPHA8`` or ``srgb_to_linear`` so the image still
matches. ``kenforma.color`` is not used; the texels are the file.

A missing or hash-mismatched file draws a placeholder outline
labelled ``missing`` / ``changed``. The changed bytes are never
uploaded.
"""

from __future__ import annotations

import logging
from collections import OrderedDict
from pathlib import Path

import numpy as np

from kenforma.sketch._entities_picture import (
    disk_path_for,
    picture_corners_world,
)


_LOG = logging.getLogger('kenforma.viewport')

# Decode cache: (path, content_hash, mtime_ns) → RGBA array.
# Bounded; call :func:`clear_rgba_cache` to drop it.
_RGBA_CACHE_MAX = 32
_RGBA_CACHE: OrderedDict[tuple, np.ndarray] = OrderedDict()


def clear_rgba_cache() -> None:
    """Drop decoded images. Tests and drawer.release call this."""
    _RGBA_CACHE.clear()


def collect_sketch_pictures(part, *, editing=None) -> list:
    """``(picture, frame, world_corners, depth_test)`` at draw time.

    Visibility is read here, not at load. Suppressed sketches are
    skipped. Hidden sketches are skipped unless they are the sketch
    being edited (eye off, but the sitting sketch still shows its
    underlay). ``depth_test`` is False for the edited sketch so the
    coplanar face cannot hide it; True otherwise so other geometry
    still occludes.
    """
    rows = []
    if part is None:
        return rows
    edit_feature, edit_sketch = _editing_refs(editing)
    from kenforma.geometry.sketch_frame import sketch_frame_for_node
    for feature in getattr(part, 'features', ()) or ():
        if getattr(feature, 'kind', None) != 'sketch':
            continue
        if getattr(feature, 'suppressed', False):
            continue
        sketch = (getattr(feature, 'params', None) or {}).get('sketch')
        pictures = getattr(sketch, '_pictures', None) or {}
        if not pictures:
            continue
        is_editing = _is_editing(feature, sketch, edit_feature, edit_sketch)
        if not is_editing and not getattr(feature, 'visible', False):
            continue
        frame = sketch_frame_for_node(feature)
        if frame is None:
            continue
        for picture in pictures.values():
            rows.append((
                picture,
                frame,
                picture_corners_world(picture.corners_si(), frame),
                not is_editing,
            ))
    return rows


def _editing_refs(editing):
    if editing is None:
        return None, None
    if getattr(editing, 'kind', None) == 'sketch':
        sketch = (getattr(editing, 'params', None) or {}).get('sketch')
        return editing, sketch
    if getattr(editing, '_pictures', None) is not None:
        return None, editing
    if isinstance(editing, str):
        return editing, editing
    return editing, editing


def _is_editing(feature, sketch, edit_feature, edit_sketch) -> bool:
    if edit_feature is None and edit_sketch is None:
        return False
    if feature is edit_feature or sketch is edit_sketch:
        return True
    name = getattr(feature, 'name', None)
    sketch_name = getattr(sketch, 'name', None)
    if isinstance(edit_feature, str) and name == edit_feature:
        return True
    if isinstance(edit_sketch, str) and (
            name == edit_sketch or sketch_name == edit_sketch):
        return True
    return False


def picture_rgba(picture):
    """``(H, W, 4)`` uint8 RGBA.

    Cached by ``(path, content_hash, mtime)``. A placeholder is
    returned when the file is missing or the stored hash does not
    match; the changed bytes are never decoded.
    """
    if getattr(picture, 'placeholder', False):
        return placeholder_rgba(picture)
    key = getattr(picture, 'cache_key', lambda: None)()
    if key is not None and key in _RGBA_CACHE:
        _RGBA_CACHE.move_to_end(key)
        return _RGBA_CACHE[key]
    path = _picture_disk_path(picture)
    if path is None:
        return placeholder_rgba(picture)
    loaded = _rgba_via_qt(path)
    if loaded is None:
        loaded = _rgba_via_png(path)
    if loaded is None:
        return placeholder_rgba(picture)
    if key is not None:
        _RGBA_CACHE[key] = loaded
        _RGBA_CACHE.move_to_end(key)
        while len(_RGBA_CACHE) > _RGBA_CACHE_MAX:
            _RGBA_CACHE.popitem(last=False)
    return loaded


def placeholder_rgba(picture=None) -> np.ndarray:
    """Outline labelled ``missing`` / ``changed`` at the stored aspect."""
    label = 'CHANGED' if (
        picture is not None
        and getattr(picture, 'content_hash', None)
        and getattr(picture, 'placeholder', False)
        and any(
            'changed' in item
            for item in getattr(picture, 'asset_warnings', ()) or ()
        )
    ) else 'MISSING'
    width, height = 64, 64
    size = getattr(picture, 'pixel_size', None) if picture is not None else None
    if size is not None:
        try:
            pw, ph = int(size[0]), int(size[1])
        except (TypeError, ValueError, IndexError):
            pw, ph = 1, 1
        if pw > 0 and ph > 0:
            aspect = pw / float(ph)
            if aspect >= 1.0:
                width, height = 64, max(8, int(round(64.0 / aspect)))
            else:
                width, height = max(8, int(round(64.0 * aspect))), 64
    return _label_texture(label, width=width, height=height)


def _picture_disk_path(picture):
    stored = getattr(picture, 'path', None)
    if not stored:
        return None
    root = getattr(picture, '_root', None)
    try:
        path = disk_path_for(stored, root=root)
    except (TypeError, ValueError):
        return None
    if path.is_file():
        return path
    return None


def _rgba_via_qt(path):
    try:
        from PyQt6.QtGui import QImage
    except ImportError:
        return None
    try:
        image = QImage(str(path))
        if image.isNull():
            return None
        converted = image.convertToFormat(QImage.Format.Format_RGBA8888)
        width = int(converted.width())
        height = int(converted.height())
        if width < 1 or height < 1:
            return None
        nbytes = height * int(converted.bytesPerLine())
        ptr = converted.constBits()
        if hasattr(ptr, 'setsize'):
            ptr.setsize(nbytes)
            raw = np.frombuffer(ptr, dtype=np.uint8)
        else:
            raw = np.frombuffer(bytes(ptr)[:nbytes], dtype=np.uint8)
        stride = int(converted.bytesPerLine())
        if stride == width * 4:
            return raw.reshape(height, width, 4).copy()
        rows = []
        for y in range(height):
            start = y * stride
            rows.append(raw[start:start + width * 4])
        return np.stack(rows, axis=0).reshape(height, width, 4).copy()
    except (AttributeError, TypeError, ValueError, OSError, RuntimeError):
        return None


def _rgba_via_png(path):
    """Decode a filter-0 8-bit RGB/RGBA PNG. Anything else is ``None``."""
    import struct
    import zlib
    from kenforma.sketch._entities_picture import MAX_IMAGE_PIXELS
    data = Path(path).read_bytes()
    if not data.startswith(b'\x89PNG\r\n\x1a\n') or data[12:16] != b'IHDR':
        return None
    width, height, bit, color, compression, filt, interlace = struct.unpack(
        '>IIBBBBB', data[16:29])
    if bit != 8 or color not in (2, 6) or compression or filt or interlace:
        return None
    if width < 1 or height < 1 or int(width) * int(height) > MAX_IMAGE_PIXELS:
        return None
    channels = 3 if color == 2 else 4
    pos = 8
    idat = bytearray()
    n = len(data)
    while pos + 12 <= n:
        length = struct.unpack('>I', data[pos:pos + 4])[0]
        tag = data[pos + 4:pos + 8]
        chunk = data[pos + 8:pos + 8 + length]
        pos += 12 + length
        if tag == b'IDAT':
            idat.extend(chunk)
        elif tag == b'IEND':
            break
    row_bytes = 1 + width * channels
    max_len = row_bytes * height
    try:
        decoder = zlib.decompressobj()
        raw = decoder.decompress(bytes(idat), max_length=max_len)
        if decoder.unconsumed_tail:
            return None
    except zlib.error:
        return None
    if len(raw) != row_bytes * height:
        return None
    rows = []
    for y in range(height):
        start = y * row_bytes
        if raw[start] != 0:
            return None
        pixels = np.frombuffer(
            raw[start + 1:start + row_bytes], dtype=np.uint8,
        ).reshape(width, channels)
        if channels == 3:
            alpha = np.full((width, 1), 255, dtype=np.uint8)
            pixels = np.concatenate([pixels, alpha], axis=1)
        rows.append(pixels)
    return np.stack(rows, axis=0)


# 5×7 glyphs for the placeholder label. 1 = ink.
_GLYPHS = {
    'A': (0x0E, 0x11, 0x11, 0x1F, 0x11, 0x11, 0x11),
    'C': (0x0E, 0x11, 0x10, 0x10, 0x10, 0x11, 0x0E),
    'D': (0x1E, 0x11, 0x11, 0x11, 0x11, 0x11, 0x1E),
    'E': (0x1F, 0x10, 0x10, 0x1E, 0x10, 0x10, 0x1F),
    'G': (0x0E, 0x11, 0x10, 0x17, 0x11, 0x11, 0x0E),
    'H': (0x11, 0x11, 0x11, 0x1F, 0x11, 0x11, 0x11),
    'I': (0x0E, 0x04, 0x04, 0x04, 0x04, 0x04, 0x0E),
    'M': (0x11, 0x1B, 0x15, 0x15, 0x11, 0x11, 0x11),
    'N': (0x11, 0x19, 0x15, 0x13, 0x11, 0x11, 0x11),
    'S': (0x0E, 0x11, 0x10, 0x0E, 0x01, 0x11, 0x0E),
}


def _label_texture(text: str, width: int = 64, height: int = 64) -> np.ndarray:
    image = np.zeros((int(height), int(width), 4), dtype=np.uint8)
    image[:, :] = (40, 40, 40, 180)
    image[0, :] = (220, 220, 80, 255)
    image[-1, :] = (220, 220, 80, 255)
    image[:, 0] = (220, 220, 80, 255)
    image[:, -1] = (220, 220, 80, 255)
    letters = [ch for ch in text.upper() if ch in _GLYPHS]
    if not letters:
        return image
    scale = 2
    glyph_w, glyph_h = 5 * scale, 7 * scale
    gap = scale
    total = len(letters) * glyph_w + (len(letters) - 1) * gap
    x0 = max(2, (int(width) - total) // 2)
    y0 = max(2, (int(height) - glyph_h) // 2)
    for index, ch in enumerate(letters):
        ox = x0 + index * (glyph_w + gap)
        rows = _GLYPHS[ch]
        for row, bits in enumerate(rows):
            for col in range(5):
                if bits & (1 << (4 - col)):
                    yy = y0 + row * scale
                    xx = ox + col * scale
                    image[yy:yy + scale, xx:xx + scale] = (240, 240, 80, 255)
    return image


_VERT_SRC = """
#version 330
layout(location = 0) in vec3 aPos;
layout(location = 1) in vec2 aUV;
uniform mat4 uMVP;
out vec2 vUV;
void main() {
    vUV = aUV;
    gl_Position = uMVP * vec4(aPos, 1.0);
}
"""

_FRAG_SRC = """
#version 330
in vec2 vUV;
uniform sampler2D uTex;
uniform float uOpacity;
out vec4 FragColor;
void main() {
    vec4 c = texture(uTex, vUV);
    FragColor = vec4(c.rgb, c.a * uOpacity);
}
"""


class SketchPictureDrawer:
    """Owns the textured-quad program. Created on first paint."""

    def __init__(self):
        self._program = None
        self._program_failed = False
        self._shaders = []
        self._loc_pos = 0
        self._loc_uv = 1
        self._u_mvp = None
        self._u_tex = None
        self._u_opacity = None
        # (path, content_hash, mtime) → texture name. Never keyed on id().
        self._textures = {}
        # cache_key → {vao, pos, uv, pos_bytes, uv_bytes}
        self._geom = {}

    def draw(self, gl, rows, camera, width, height, *, mvp=None) -> int:
        """Draw world-space quads. Returns the number of pictures drawn."""
        if not rows:
            self.prune(gl, [])
            return 0
        if self._program is None and not self._build_program(gl):
            return 0
        if mvp is None:
            from kenforma.ui.gl.loft_fallback import sdf_match_mvp
            mvp = sdf_match_mvp(camera, width, height)
        painted = 0
        live = []
        prev = _capture_state(gl)
        try:
            gl.glUseProgram(self._program)
            loc = self._u_mvp
            if loc is None:
                loc = gl.glGetUniformLocation(self._program, 'uMVP')
                self._u_mvp = loc
            gl.glUniformMatrix4fv(loc, 1, gl.GL_TRUE, mvp)
            tex_loc = self._u_tex
            if tex_loc is None:
                tex_loc = gl.glGetUniformLocation(self._program, 'uTex')
                self._u_tex = tex_loc
            if tex_loc != -1:
                gl.glUniform1i(tex_loc, 0)
            blend = getattr(gl, 'GL_BLEND', 0x0BE2)
            src = getattr(gl, 'GL_SRC_ALPHA', 0x0302)
            dst = getattr(gl, 'GL_ONE_MINUS_SRC_ALPHA', 0x0303)
            depth = getattr(gl, 'GL_DEPTH_TEST', 0x0B71)
            offset = getattr(gl, 'GL_POLYGON_OFFSET_FILL', 0x8037)
            gl.glEnable(blend)
            gl.glBlendFunc(src, dst)
            gl.glDepthMask(False)
            # Pull the quad toward the camera so a coplanar face does
            # not hide it (GL_LEQUAL + offset away would lose).
            gl.glEnable(offset)
            gl.glPolygonOffset(-1.0, -1.0)
            for row in rows:
                picture, _frame, corners, depth_test = _row_parts(row)
                if depth_test:
                    gl.glEnable(depth)
                else:
                    gl.glDisable(depth)
                if self._draw_one(gl, picture, corners):
                    painted += 1
                    key = _picture_key(picture)
                    if key is not None:
                        live.append(key)
        finally:
            _restore_state(gl, prev)
        self.prune(gl, live)
        return painted

    def prune(self, gl, live_keys) -> None:
        """Free textures and VAOs whose pictures are gone or changed."""
        keep = set(live_keys)
        stale = [key for key in self._textures if key not in keep]
        for key in stale:
            handle = self._textures.pop(key, None)
            if handle is None:
                continue
            try:
                gl.glDeleteTextures(1, [int(handle)])
            except (AttributeError, TypeError, ValueError, RuntimeError) as exc:
                _LOG.warning('sketch picture: stale texture release failed: %s', exc)
        stale_geom = [key for key in self._geom if key not in keep]
        for key in stale_geom:
            geom = self._geom.pop(key, None)
            if geom is None:
                continue
            _delete_geom(gl, geom)

    def release(self, gl) -> None:
        """Free textures, program and VAOs. Call with the context current."""
        try:
            for handle in list(self._textures.values()):
                gl.glDeleteTextures(1, [int(handle)])
        except (AttributeError, TypeError, ValueError, RuntimeError) as exc:
            _LOG.warning('sketch picture: texture release failed: %s', exc)
        self._textures.clear()
        for geom in list(self._geom.values()):
            _delete_geom(gl, geom)
        self._geom.clear()
        try:
            if self._program is not None:
                gl.glDeleteProgram(self._program)
            for shader in self._shaders:
                gl.glDeleteShader(shader)
        except (AttributeError, TypeError, ValueError, RuntimeError) as exc:
            _LOG.warning('sketch picture: program release failed: %s', exc)
        self._program = None
        self._shaders = []
        self._program_failed = False
        self._u_mvp = self._u_tex = self._u_opacity = None
        clear_rgba_cache()

    def _draw_one(self, gl, picture, corners) -> bool:
        rgba = picture_rgba(picture)
        if rgba is None:
            return False
        tex = self._texture_for(gl, picture, rgba)
        if tex is None:
            return False
        positions = np.asarray(
            [corners[0], corners[1], corners[2],
             corners[0], corners[2], corners[3]],
            dtype=np.float32,
        )
        uvs = np.asarray(
            [(0.0, 1.0), (1.0, 1.0), (1.0, 0.0),
             (0.0, 1.0), (1.0, 0.0), (0.0, 0.0)],
            dtype=np.float32,
        )
        key = _picture_key(picture)
        geom = self._geom.get(key)
        if geom is None:
            geom = {
                'vao': int(gl.glGenVertexArrays(1)),
                'pos': int(gl.glGenBuffers(1)),
                'uv': int(gl.glGenBuffers(1)),
                'pos_bytes': None,
                'uv_bytes': None,
            }
            self._geom[key] = geom
        # Strict GL 3.3 core: the VAO must be bound before attrib setup.
        gl.glBindVertexArray(geom['vao'])
        pos_bytes = positions.tobytes()
        if geom['pos_bytes'] != pos_bytes:
            _buffer_attrib(gl, geom['pos'], self._loc_pos, positions, 3)
            geom['pos_bytes'] = pos_bytes
        uv_bytes = uvs.tobytes()
        if geom['uv_bytes'] != uv_bytes:
            _buffer_attrib(gl, geom['uv'], self._loc_uv, uvs, 2)
            geom['uv_bytes'] = uv_bytes
        gl.glEnableVertexAttribArray(self._loc_pos)
        gl.glEnableVertexAttribArray(self._loc_uv)
        gl.glActiveTexture(getattr(gl, 'GL_TEXTURE0', 0x84C0))
        gl.glBindTexture(gl.GL_TEXTURE_2D, tex)
        op_loc = self._u_opacity
        if op_loc is None:
            op_loc = gl.glGetUniformLocation(self._program, 'uOpacity')
            self._u_opacity = op_loc
        if op_loc != -1:
            gl.glUniform1f(op_loc, float(picture.opacity))
        gl.glDrawArrays(gl.GL_TRIANGLES, 0, 6)
        return True

    def _texture_for(self, gl, picture, rgba):
        key = _picture_key(picture)
        handle = self._textures.get(key)
        if handle is not None:
            return handle
        height, width = int(rgba.shape[0]), int(rgba.shape[1])
        limit = _max_texture_size(gl)
        if width > limit or height > limit:
            rgba, width, height = _downscale(rgba, limit)
        tex = int(gl.glGenTextures(1))
        gl.glBindTexture(gl.GL_TEXTURE_2D, tex)
        gl.glTexParameteri(
            gl.GL_TEXTURE_2D, gl.GL_TEXTURE_MIN_FILTER,
            getattr(gl, 'GL_LINEAR_MIPMAP_LINEAR', gl.GL_LINEAR),
        )
        gl.glTexParameteri(
            gl.GL_TEXTURE_2D, gl.GL_TEXTURE_MAG_FILTER, gl.GL_LINEAR)
        gl.glTexParameteri(
            gl.GL_TEXTURE_2D, gl.GL_TEXTURE_WRAP_S, gl.GL_CLAMP_TO_EDGE)
        gl.glTexParameteri(
            gl.GL_TEXTURE_2D, gl.GL_TEXTURE_WRAP_T, gl.GL_CLAMP_TO_EDGE)
        pixels = np.ascontiguousarray(rgba, dtype=np.uint8)
        gl.glPixelStorei(gl.GL_UNPACK_ALIGNMENT, 1)
        gl.glTexImage2D(
            gl.GL_TEXTURE_2D, 0, gl.GL_RGBA, width, height, 0,
            gl.GL_RGBA, gl.GL_UNSIGNED_BYTE, pixels,
        )
        generate = getattr(gl, 'glGenerateMipmap', None)
        if callable(generate):
            generate(gl.GL_TEXTURE_2D)
        self._textures[key] = tex
        return tex

    def _build_program(self, gl) -> bool:
        if self._program_failed:
            return False
        vs = _compile(gl, gl.GL_VERTEX_SHADER, _VERT_SRC)
        fs = _compile(gl, gl.GL_FRAGMENT_SHADER, _FRAG_SRC)
        if vs is None or fs is None:
            self._program_failed = True
            return False
        prog = gl.glCreateProgram()
        gl.glAttachShader(prog, vs)
        gl.glAttachShader(prog, fs)
        bind = getattr(gl, 'glBindAttribLocation', None)
        if callable(bind):
            bind(prog, 0, 'aPos')
            bind(prog, 1, 'aUV')
        gl.glLinkProgram(prog)
        if not gl.glGetProgramiv(prog, gl.GL_LINK_STATUS):
            try:
                gl.glDeleteProgram(prog)
                gl.glDeleteShader(vs)
                gl.glDeleteShader(fs)
            except (AttributeError, TypeError, ValueError, RuntimeError):
                pass
            self._program_failed = True
            return False
        self._program = prog
        self._shaders = [vs, fs]
        loc_pos = gl.glGetAttribLocation(prog, 'aPos')
        loc_uv = gl.glGetAttribLocation(prog, 'aUV')
        if loc_pos != -1:
            self._loc_pos = int(loc_pos)
        if loc_uv != -1:
            self._loc_uv = int(loc_uv)
        self._u_mvp = gl.glGetUniformLocation(prog, 'uMVP')
        self._u_tex = gl.glGetUniformLocation(prog, 'uTex')
        self._u_opacity = gl.glGetUniformLocation(prog, 'uOpacity')
        return True


def _row_parts(row):
    """Accept 3-tuples (legacy) or 4-tuples with ``depth_test``."""
    if len(row) == 4:
        return row[0], row[1], row[2], bool(row[3])
    return row[0], row[1], row[2], True


def _picture_key(picture):
    key = getattr(picture, 'cache_key', lambda: None)()
    if key is None:
        return (
            getattr(picture, 'path', ''),
            getattr(picture, 'content_hash', ''),
            id(picture),
        )
    return key


def _delete_geom(gl, geom) -> None:
    try:
        if geom.get('pos') is not None:
            gl.glDeleteBuffers(1, [int(geom['pos'])])
        if geom.get('uv') is not None:
            gl.glDeleteBuffers(1, [int(geom['uv'])])
        if geom.get('vao') is not None:
            gl.glDeleteVertexArrays(1, [int(geom['vao'])])
    except (AttributeError, TypeError, ValueError, RuntimeError) as exc:
        _LOG.warning('sketch picture: buffer release failed: %s', exc)


def _max_texture_size(gl) -> int:
    getter = getattr(gl, 'glGetIntegerv', None)
    if not callable(getter):
        return 8192
    try:
        value = getter(getattr(gl, 'GL_MAX_TEXTURE_SIZE', 0x0D33))
    except (AttributeError, TypeError, ValueError, RuntimeError):
        return 8192
    if isinstance(value, (list, tuple, np.ndarray)):
        value = value[0]
    try:
        size = int(value)
    except (TypeError, ValueError):
        return 8192
    return size if size > 0 else 8192


def _downscale(rgba, limit: int):
    height, width = int(rgba.shape[0]), int(rgba.shape[1])
    scale = min(limit / float(width), limit / float(height), 1.0)
    new_w = max(1, int(width * scale))
    new_h = max(1, int(height * scale))
    if new_w == width and new_h == height:
        return rgba, width, height
    ys = (np.linspace(0, height, new_h, endpoint=False)).astype(np.int32)
    xs = (np.linspace(0, width, new_w, endpoint=False)).astype(np.int32)
    return rgba[ys][:, xs].copy(), new_w, new_h


def _compile(gl, kind, src):
    shader = gl.glCreateShader(kind)
    gl.glShaderSource(shader, src)
    gl.glCompileShader(shader)
    if not gl.glGetShaderiv(shader, gl.GL_COMPILE_STATUS):
        try:
            gl.glDeleteShader(shader)
        except (AttributeError, TypeError, ValueError, RuntimeError):
            pass
        return None
    return shader


def _buffer_attrib(gl, vbo, location, data, size) -> None:
    gl.glBindBuffer(gl.GL_ARRAY_BUFFER, vbo)
    gl.glBufferData(gl.GL_ARRAY_BUFFER, data.nbytes, data, gl.GL_STATIC_DRAW)
    gl.glEnableVertexAttribArray(location)
    gl.glVertexAttribPointer(
        location, int(size), gl.GL_FLOAT, gl.GL_FALSE, 0, None)


def _capture_state(gl) -> dict:
    blend = getattr(gl, 'GL_BLEND', 0x0BE2)
    depth = getattr(gl, 'GL_DEPTH_TEST', 0x0B71)
    offset = getattr(gl, 'GL_POLYGON_OFFSET_FILL', 0x8037)
    src_enum = getattr(gl, 'GL_BLEND_SRC', 0x0BE1)
    dst_enum = getattr(gl, 'GL_BLEND_DST', 0x0BE0)
    state = {
        'blend': _is_enabled(gl, blend),
        'depth': _is_enabled(gl, depth),
        'offset': _is_enabled(gl, offset),
        'depth_mask': True,
        'blend_src': getattr(gl, 'GL_ONE', 1),
        'blend_dst': getattr(gl, 'GL_ZERO', 0),
        'unpack': 4,
        'texture': 0,
        'active': getattr(gl, 'GL_TEXTURE0', 0x84C0),
        'array': 0,
        'vao': 0,
    }
    try:
        mask = gl.glGetBooleanv(getattr(gl, 'GL_DEPTH_WRITEMASK', 0x0B72))
        state['depth_mask'] = bool(mask if not hasattr(mask, '__len__') else mask[0])
    except (AttributeError, TypeError, ValueError, RuntimeError):
        pass
    try:
        state['unpack'] = int(gl.glGetIntegerv(
            getattr(gl, 'GL_UNPACK_ALIGNMENT', 0x0CF5)))
    except (AttributeError, TypeError, ValueError, RuntimeError):
        pass
    try:
        src = gl.glGetIntegerv(src_enum)
        dst = gl.glGetIntegerv(dst_enum)
        if isinstance(src, (list, tuple, np.ndarray)):
            src = src[0]
        if isinstance(dst, (list, tuple, np.ndarray)):
            dst = dst[0]
        state['blend_src'] = int(src)
        state['blend_dst'] = int(dst)
    except (AttributeError, TypeError, ValueError, RuntimeError):
        pass
    return state


def _restore_state(gl, prev) -> None:
    blend = getattr(gl, 'GL_BLEND', 0x0BE2)
    depth = getattr(gl, 'GL_DEPTH_TEST', 0x0B71)
    offset = getattr(gl, 'GL_POLYGON_OFFSET_FILL', 0x8037)
    try:
        if prev.get('depth'):
            gl.glEnable(depth)
        else:
            gl.glDisable(depth)
        if prev.get('blend'):
            gl.glEnable(blend)
        else:
            gl.glDisable(blend)
        if prev.get('offset'):
            gl.glEnable(offset)
        else:
            gl.glDisable(offset)
        gl.glDepthMask(bool(prev.get('depth_mask', True)))
        gl.glBlendFunc(
            int(prev.get('blend_src', getattr(gl, 'GL_ONE', 1))),
            int(prev.get('blend_dst', getattr(gl, 'GL_ZERO', 0))),
        )
        gl.glPixelStorei(
            getattr(gl, 'GL_UNPACK_ALIGNMENT', 0x0CF5),
            int(prev.get('unpack', 4)),
        )
        gl.glBindTexture(gl.GL_TEXTURE_2D, 0)
        gl.glBindBuffer(gl.GL_ARRAY_BUFFER, 0)
        gl.glBindVertexArray(0)
        gl.glUseProgram(0)
    except (AttributeError, TypeError, ValueError, RuntimeError) as exc:
        _LOG.warning('sketch picture: GL state restore failed: %s', exc)


def _is_enabled(gl, cap) -> bool:
    try:
        return bool(gl.glIsEnabled(cap))
    except (AttributeError, TypeError, ValueError, RuntimeError):
        return False
