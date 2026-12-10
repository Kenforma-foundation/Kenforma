"""
tests/test_shader_template.py
==============================
Tier 4 (2): strict shader-template helper.

Replaces the ad-hoc ``.replace()`` chain in the viewport's fragment-
shader assembly. The previous approach silently allowed three failure
modes (missing placeholder, stale substitution key, malformed
placeholder) — the comment history of ``viewport._rebuild_shader``
documents at least one production occurrence where a second call site
appeared and the per-call replace broke the single-part path.

These tests pin the contract so future template / call-site drift is
caught at the helper layer rather than via a confusing GLSL parse
error downstream.
"""

from __future__ import annotations

import pytest

from kenforma.ui.gl.shaders import apply_frag_template, _FRAG_TEMPLATE


# ── The real template ────────────────────────────────────────────────────────

class TestRealFragTemplate:
    """The shipped _FRAG_TEMPLATE must declare exactly the placeholders
    the viewport's call site provides. Drift on either side is a bug."""

    def test_real_template_substitutes_cleanly(self):
        """The viewport's call site must match the template's declared
        placeholders exactly.

        INSTANCE_ARRAY_SIZE joined the two when the per-instance material
        arrays stopped being a fixed [8] and started being sized to the
        scene, and left again when those arrays became a texture — one
        row per instance, no length to declare. BRICK_FETCH joined them
        for R1 stage 3, FACE_HIGHLIGHT for the picked-face emphasis,
        and MATERIAL_FETCH for the per-instance material row (2-D
        below 1024 instances, a 2-D array past that). All are always
        substituted, never conditionally: a shader that sometimes
        declares a function and sometimes does not fails as a link
        error mid-frame on one scene and not on the one that was
        tested."""
        from kenforma.gpu.brick_shader import BRICK_FETCH_GLSL
        from kenforma.gpu.face_highlight import face_highlight_glsl
        from kenforma.gpu.material_texture import material_fetch_glsl
        result = apply_frag_template(_FRAG_TEMPLATE, {
            'SDF_SCENE':            'float sdf_scene(vec3 p) { return 0.0; }',
            'SDF_INSTANCE_ID_STUB': '',
            'BRICK_FETCH':          BRICK_FETCH_GLSL,
            'FACE_HIGHLIGHT':       face_highlight_glsl(),
            'MATERIAL_FETCH':       material_fetch_glsl(),
        })
        # No exception → contract satisfied. Spot-check the output isn't
        # empty and doesn't contain a leftover placeholder.
        assert len(result) > 1000
        assert '{SDF_SCENE}' not in result
        assert '{SDF_INSTANCE_ID_STUB}' not in result
        assert '{BRICK_FETCH}' not in result
        assert '{FACE_HIGHLIGHT}' not in result
        assert '{MATERIAL_FETCH}' not in result
        assert 'uniform sampler2D uMaterialTex;' in result
        assert 'float brickFetch(int part, vec3 p) {' in result
        assert 'bool offHighlightedFace(vec3 p) {' in result

    def test_no_placeholder_is_left_undeclared_by_the_call_site(self):
        """Derived from the template, so adding a placeholder without
        updating the callers fails here rather than at shader-compile
        time on the one machine that has a GPU."""
        import re
        declared = set(re.findall(r'\{([A-Z_][A-Z0-9_]*)\}', _FRAG_TEMPLATE))
        assert declared == {'SDF_SCENE', 'SDF_INSTANCE_ID_STUB',
                            'BRICK_FETCH', 'FACE_HIGHLIGHT',
                            'MATERIAL_FETCH'}


# ── Failure mode 1: missing placeholder ──────────────────────────────────────

class TestMissingPlaceholder:
    """The substitution dict must provide a value for every placeholder
    the template references. Skipping one is a bug."""

    def test_missing_key_raises_with_name(self):
        template = 'foo {BAR} baz'
        with pytest.raises(ValueError) as exc:
            apply_frag_template(template, {})
        # Error message must name the missing placeholder so the caller
        # can find it without reading the template.
        assert 'BAR' in str(exc.value)

    def test_partial_substitution_raises(self):
        """If the template has two placeholders and the caller only
        substitutes one, the missing one is reported."""
        template = 'a {ONE} b {TWO} c'
        with pytest.raises(ValueError) as exc:
            apply_frag_template(template, {'ONE': 'x'})
        assert 'TWO' in str(exc.value)


# ── Failure mode 2: orphan substitution key ──────────────────────────────────

class TestOrphanKey:
    """A substitution key that isn't in the template indicates the
    caller is out of sync (e.g. template renamed a placeholder and the
    caller wasn't updated)."""

    def test_orphan_key_raises_with_name(self):
        template = 'foo {BAR} baz'
        with pytest.raises(ValueError) as exc:
            apply_frag_template(template, {
                'BAR': 'val',
                'STALE_KEY': 'should not be here',
            })
        assert 'STALE_KEY' in str(exc.value)


# ── Failure mode 3: malformed substitution value ─────────────────────────────

class TestSubstitutionValueWithPlaceholderSyntax:
    """A substitution value that itself contains a placeholder pattern
    should be rejected — otherwise the second pass would silently
    treat it as another template, and a stray ``{HELLO}`` inside user-
    generated SDF would either fail to compile or get re-substituted
    if the regex ever ran twice."""

    def test_substitution_containing_placeholder_raises(self):
        # SUB's value contains a placeholder-shaped string. Because we
        # do a single-pass regex.sub, the inner {EVIL} won't be
        # re-substituted — but our defense-in-depth leftover check
        # catches it.
        template = 'a {SUB} b'
        with pytest.raises(ValueError) as exc:
            apply_frag_template(template, {'SUB': 'oops {EVIL} stuff'})
        assert 'EVIL' in str(exc.value)


# ── Boundary cases ───────────────────────────────────────────────────────────

class TestBoundaryCases:

    def test_no_placeholders_no_substitutions(self):
        """A template with no placeholders and an empty substitution
        dict returns the template unchanged."""
        result = apply_frag_template('float x = 1.0;', {})
        assert result == 'float x = 1.0;'

    def test_glsl_braces_dont_match_placeholders(self):
        """The shader template uses literal ``{...}`` for function bodies
        and struct literals. None of those should be mistaken for
        named placeholders, which require ALL_CAPS_UNDERSCORE inside
        the braces."""
        # Mix of GLSL braces and one real placeholder
        template = '''
        void foo() {
            vec3 v = vec3(1.0, 2.0, 3.0);
            if (v.x > 0.0) { return; }
        }
        // user injection point: {USER_CODE}
        '''
        result = apply_frag_template(template, {'USER_CODE': '// injected'})
        # The function-body braces should be preserved, the placeholder substituted
        assert 'void foo() {' in result
        assert 'if (v.x > 0.0) { return; }' in result
        assert '// injected' in result
        assert '{USER_CODE}' not in result

    def test_lowercase_braces_not_treated_as_placeholders(self):
        """Only ALL_CAPS placeholders. Lowercase ``{foo}`` is GLSL syntax,
        not a placeholder, and must NOT be reported as missing."""
        template = 'GLSL: {foo} and {FOO}'
        result = apply_frag_template(template, {'FOO': 'replaced'})
        # The lowercase {foo} survives untouched; {FOO} is substituted.
        assert result == 'GLSL: {foo} and replaced'

    def test_substitution_value_can_contain_glsl_braces(self):
        """A substitution value can legitimately contain GLSL function
        bodies (the whole point of SDF injection). These braces must
        not trigger the leftover-placeholder check, which only fires
        on the ALL_CAPS pattern."""
        template = '{BODY}'
        substitution = 'void f() { vec3 v = vec3(0); }'
        result = apply_frag_template(template, {'BODY': substitution})
        assert result == substitution


# ── Single-pass guarantee ────────────────────────────────────────────────────

class TestSinglePassSubstitution:
    """The substitution must be a single pass. If a value contains text
    that *looks like* another placeholder name, it should be treated as
    literal text — the leftover check above already enforces this; here
    we verify the single-pass semantics by checking that the substitution
    happens exactly once per placeholder."""

    def test_placeholder_referenced_twice_in_template(self):
        """A placeholder appearing twice in the template should be
        substituted at both occurrences."""
        template = 'a {X} b {X} c'
        result = apply_frag_template(template, {'X': '<HERE>'})
        assert result == 'a <HERE> b <HERE> c'
