"""
kenforma.gpu.transparent_march
==============================
The CPU mirror of ``marchThroughTransparent``.

The function in ``kenforma.ui.gl.shaders`` is the one the viewport
compiles. This module does not keep a second copy of that loop. It
lifts the function out of the fragment template and runs that text
against a Python signed-distance callable, so a change to the exit
walk is what a test measures.

The grammar is the statements that function uses: a counted ``for``,
``if`` / ``break`` / ``continue`` / ``return``, scalar assignments,
``max``, ``min`` and ``abs``, ``&&``, ``?:``, and
``scene_clipped(ro + rd * t)``. Anything else raises.
A silent fallback would let the mirror and the shader drift, which
is the bug this exists to catch.
"""

from __future__ import annotations

import re

import numpy as np

from kenforma.ui.gl.shaders import _FRAG_TEMPLATE

#: Same limits as the fragment template. A test pins the two together.
MAX_STEPS = 256
MAX_DIST = 20.0
EPS = 0.00005


class TransparentMarchError(ValueError):
    """The shader function used syntax this mirror does not run."""


class _Return(Exception):
    def __init__(self, value):
        self.value = value


class _Break(Exception):
    pass


class _Continue(Exception):
    pass


def march_through_transparent_source(template: str | None = None) -> str:
    """The ``marchThroughTransparent`` function, signature and body."""
    src = _FRAG_TEMPLATE if template is None else template
    match = re.search(
        r'float marchThroughTransparent\(vec3 ro, vec3 rd, float t_start\)'
        r'\s*\{',
        src)
    if match is None:
        raise TransparentMarchError(
            'marchThroughTransparent is not in the fragment template')
    start = match.end() - 1
    depth = 0
    for index in range(start, len(src)):
        char = src[index]
        if char == '{':
            depth += 1
        elif char == '}':
            depth -= 1
            if depth == 0:
                return src[match.start():index + 1]
    raise TransparentMarchError(
        'marchThroughTransparent has no closing brace')


def _strip_comments(src: str) -> str:
    """Drop ``//`` line comments and ``/* */`` blocks."""
    src = re.sub(r'/\*.*?\*/', '', src, flags=re.S)
    lines = []
    for line in src.splitlines():
        if '//' in line:
            line = line[:line.index('//')]
        lines.append(line)
    return '\n'.join(lines)


class _Parser:
    """A small statement parser for the exit-walk function."""

    def __init__(self, text: str):
        self.text = text
        self.n = len(text)
        self.i = 0

    def _skip(self) -> None:
        while self.i < self.n and self.text[self.i] in ' \t\r\n':
            self.i += 1

    def _startswith(self, token: str) -> bool:
        self._skip()
        if not self.text.startswith(token, self.i):
            return False
        # ``int`` must not match the name ``inside``. A keyword is a
        # whole token; a number or an operator is not.
        end = self.i + len(token)
        if token[:1].isalpha() and end < self.n and (
                self.text[end].isalnum() or self.text[end] == '_'):
            return False
        return True

    def _eat(self, token: str) -> None:
        self._skip()
        if not self.text.startswith(token, self.i):
            raise TransparentMarchError(
                f'expected {token!r}, saw {self.text[self.i:self.i + 40]!r}')
        self.i += len(token)

    def _ident(self) -> str:
        self._skip()
        match = re.match(r'[A-Za-z_][A-Za-z0-9_]*', self.text[self.i:])
        if match is None:
            raise TransparentMarchError(
                f'expected a name, saw {self.text[self.i:self.i + 40]!r}')
        self.i += match.end()
        return match.group(0)

    def statements(self, stop: str | None) -> list:
        out = []
        while True:
            self._skip()
            if self.i >= self.n:
                if stop is not None:
                    raise TransparentMarchError(
                        f'unclosed block, still expecting {stop!r}')
                break
            if stop is not None and self._startswith(stop):
                self._eat(stop)
                break
            out.append(self.statement())
        return out

    def statement(self):
        if self._startswith('for'):
            return self._for()
        if self._startswith('if'):
            return self._if()
        if self._startswith('return'):
            self._eat('return')
            expr = self.expr()
            self._eat(';')
            return ('return', expr)
        if self._startswith('break'):
            self._eat('break')
            self._eat(';')
            return ('break',)
        if self._startswith('continue'):
            self._eat('continue')
            self._eat(';')
            return ('continue',)
        if self._startswith('{'):
            self._eat('{')
            return ('block', self.statements('}'))
        if self._startswith('float') or self._startswith('int') or (
                self._startswith('bool')):
            self._eat_type()
            name = self._ident()
            self._eat('=')
            expr = self.expr()
            self._eat(';')
            return ('assign', name, expr)
        name = self._ident()
        if self._startswith('+='):
            self._eat('+=')
            expr = self.expr()
            self._eat(';')
            return ('iadd', name, expr)
        self._eat('=')
        expr = self.expr()
        self._eat(';')
        return ('assign', name, expr)

    def _eat_type(self) -> None:
        self._skip()
        for token in ('float', 'int', 'bool'):
            if self.text.startswith(token, self.i) and (
                    self.i + len(token) >= self.n
                    or not self.text[self.i + len(token)].isalnum()):
                self.i += len(token)
                return
        raise TransparentMarchError(
            f'expected a type, saw {self.text[self.i:self.i + 40]!r}')

    def _for(self):
        # for (int i = 0; i < BOUND; i++) { ... }
        self._eat('for')
        self._eat('(')
        self._eat('int')
        name = self._ident()
        self._eat('=')
        self._eat('0')
        self._eat(';')
        again = self._ident()
        if again != name:
            raise TransparentMarchError(
                f'for-loop test uses {again!r}, not {name!r}')
        self._eat('<')
        bound = self.expr()
        self._eat(';')
        step = self._ident()
        if step != name:
            raise TransparentMarchError(
                f'for-loop step uses {step!r}, not {name!r}')
        self._eat('++')
        self._eat(')')
        self._eat('{')
        body = self.statements('}')
        return ('for', name, bound, body)

    def _if(self):
        self._eat('if')
        self._eat('(')
        cond = self.expr()
        self._eat(')')
        if self._startswith('break'):
            self._eat('break')
            self._eat(';')
            return ('if', cond, ('break',))
        if self._startswith('return'):
            self._eat('return')
            expr = self.expr()
            self._eat(';')
            return ('if', cond, ('return', expr))
        if self._startswith('{'):
            self._eat('{')
            return ('if', cond, ('block', self.statements('}')))
        return ('if', cond, self.statement())

    def expr(self):
        return self._ternary()

    def _ternary(self):
        cond = self._and()
        if not self._startswith('?'):
            return cond
        self._eat('?')
        yes = self.expr()
        self._eat(':')
        return ('tern', cond, yes, self._ternary())

    def _and(self):
        # ``&&`` is looser than a comparison, and it short-circuits
        # when the node is evaluated. One comparison on its own is
        # just that comparison.
        left = self._cmp()
        while self._startswith('&&'):
            self._eat('&&')
            left = ('and', left, self._cmp())
        return left

    def _cmp(self):
        left = self._add()
        self._skip()
        for op in ('<=', '>=', '<', '>'):
            if self.text.startswith(op, self.i):
                self.i += len(op)
                right = self._add()
                return ('cmp', op, left, right)
        return left

    def _add(self):
        left = self._mul()
        while True:
            if self._startswith('+') and not self.text.startswith(
                    '+=', self.i):
                self._eat('+')
                left = ('bin', '+', left, self._mul())
            elif self._startswith('-') and not self.text.startswith(
                    '-=', self.i):
                # A following number or name is subtraction. Unary minus
                # is handled in _unary, so this is only between terms.
                self._eat('-')
                left = ('bin', '-', left, self._mul())
            else:
                return left

    def _mul(self):
        left = self._unary()
        while True:
            if self._startswith('*'):
                self._eat('*')
                left = ('bin', '*', left, self._unary())
            elif self._startswith('/'):
                self._eat('/')
                left = ('bin', '/', left, self._unary())
            else:
                return left

    def _unary(self):
        if self._startswith('-') and not self.text.startswith('-=', self.i):
            self._eat('-')
            return ('neg', self._unary())
        return self._primary()

    def _primary(self):
        self._skip()
        if self.i >= self.n:
            raise TransparentMarchError('expression ended early')
        if self.text[self.i].isdigit() or (
                self.text[self.i] == '.' and self.i + 1 < self.n
                and self.text[self.i + 1].isdigit()):
            match = re.match(
                r'(?:\d+\.\d*|\.\d+|\d+)(?:[eE][+-]?\d+)?',
                self.text[self.i:])
            if match is None:
                raise TransparentMarchError(
                    f'bad number at {self.text[self.i:self.i + 20]!r}')
            token = match.group(0)
            self.i += len(token)
            if any(ch in token for ch in '.eE'):
                return ('num', float(token))
            return ('num', int(token))
        if self.text[self.i].isalpha() or self.text[self.i] == '_':
            name = self._ident()
            if name in ('true', 'false'):
                return ('num', name == 'true')
            if self._startswith('('):
                self._eat('(')
                args = []
                if not self._startswith(')'):
                    while True:
                        args.append(self.expr())
                        if self._startswith(','):
                            self._eat(',')
                            continue
                        break
                self._eat(')')
                return ('call', name, args)
            return ('name', name)
        if self._startswith('('):
            self._eat('(')
            inner = self.expr()
            self._eat(')')
            return inner
        raise TransparentMarchError(
            f'bad expression at {self.text[self.i:self.i + 40]!r}')


def _eval(node, env):
    kind = node[0]
    if kind == 'num':
        return node[1]
    if kind == 'name':
        if node[1] not in env:
            raise TransparentMarchError(f'unknown name {node[1]!r}')
        return env[node[1]]
    if kind == 'neg':
        return -_eval(node[1], env)
    if kind == 'bin':
        left = _eval(node[2], env)
        right = _eval(node[3], env)
        op = node[1]
        if op == '+':
            return left + right
        if op == '-':
            return left - right
        if op == '*':
            return left * right
        if op == '/':
            return left / right
        raise TransparentMarchError(f'unknown operator {op!r}')
    if kind == 'and':
        if not _eval(node[1], env):
            return False
        return bool(_eval(node[2], env))
    if kind == 'tern':
        cond = _eval(node[1], env)
        if isinstance(cond, np.ndarray):
            cond = bool(cond)
        if cond:
            return _eval(node[2], env)
        return _eval(node[3], env)
    if kind == 'cmp':
        left = _eval(node[2], env)
        right = _eval(node[3], env)
        op = node[1]
        if op == '<':
            return left < right
        if op == '>':
            return left > right
        if op == '<=':
            return left <= right
        if op == '>=':
            return left >= right
        raise TransparentMarchError(f'unknown comparison {op!r}')
    if kind == 'call':
        args = [_eval(arg, env) for arg in node[2]]
        name = node[1]
        if name == 'scene_clipped':
            return env['scene'](*args)
        if name == 'max':
            return max(*args)
        if name == 'min':
            return min(*args)
        if name == 'abs':
            return abs(*args)
        raise TransparentMarchError(f'unknown call {name!r}')
    raise TransparentMarchError(f'cannot evaluate {kind!r}')


def _exec(stmts, env) -> None:
    for stmt in stmts:
        kind = stmt[0]
        if kind == 'assign':
            env[stmt[1]] = _eval(stmt[2], env)
        elif kind == 'iadd':
            env[stmt[1]] = env[stmt[1]] + _eval(stmt[2], env)
        elif kind == 'return':
            raise _Return(_eval(stmt[1], env))
        elif kind == 'break':
            raise _Break()
        elif kind == 'continue':
            raise _Continue()
        elif kind == 'block':
            _exec(stmt[1], env)
        elif kind == 'if':
            cond = _eval(stmt[1], env)
            if isinstance(cond, np.ndarray):
                cond = bool(cond)
            if cond:
                _exec([stmt[2]], env)
        elif kind == 'for':
            name, bound_node, body = stmt[1], stmt[2], stmt[3]
            bound = int(_eval(bound_node, env))
            for index in range(bound):
                env[name] = index
                try:
                    _exec(body, env)
                except _Break:
                    break
                except _Continue:
                    continue
        else:
            raise TransparentMarchError(f'unknown statement {kind!r}')


def march_through_transparent(scene, ro, rd, t_start: float,
                              template: str | None = None) -> float:
    """Run the shader's ``marchThroughTransparent`` on one ray.

    ``scene(p)`` is ``scene_clipped``: a signed distance at a point.
    The return is the shader's: a ray distance, or ``-1`` when there
    is no back hit. ``ro`` and ``rd`` are the ray; ``rd`` is used as
    given, the same way the shader uses the direction it was handed.
    """
    source = march_through_transparent_source(template)
    body = source[source.index('{') + 1:source.rindex('}')]
    parser = _Parser(_strip_comments(body))
    program = parser.statements(None)
    env = {
        'scene': scene,
        'ro': np.asarray(ro, dtype=np.float64),
        'rd': np.asarray(rd, dtype=np.float64),
        't_start': float(t_start),
        'MAX_STEPS': MAX_STEPS,
        'MAX_DIST': MAX_DIST,
        'EPS': EPS,
    }
    try:
        _exec(program, env)
    except _Return as done:
        return float(done.value)
    raise TransparentMarchError(
        'marchThroughTransparent fell off the end without returning')
