"""Bounded equation subset shared by PDF and Word. Unknown notation stays as source text."""
from dataclasses import dataclass
import re


@dataclass(frozen=True)
class Text:
    value: str


@dataclass(frozen=True)
class Row:
    children: tuple


@dataclass(frozen=True)
class Scripts:
    base: object
    sub: object = None
    sup: object = None


@dataclass(frozen=True)
class Fraction:
    numerator: object
    denominator: object


@dataclass(frozen=True)
class Root:
    radicand: object


COMMANDS = dict(zip(
    'alpha beta gamma delta epsilon theta lambda mu pi rho sigma phi psi omega Gamma Delta Theta Lambda Pi Sigma Phi Psi Omega'.split(),
    'αβγδεθλμπρσφψωΓΔΘΛΠΣΦΨΩ',
))
COMMANDS.update(times='×', cdot='·', div='÷', pm='±', mp='∓', le='≤', leq='≤', ge='≥', geq='≥',
                ne='≠', neq='≠', approx='≈', infty='∞', to='→', ldots='…', sin='sin', cos='cos',
                tan='tan', log='log', ln='ln', exp='exp', quad='  ', qquad='    ')
COMMANDS['in'] = '∈'
SUP = '⁰¹²³⁴⁵⁶⁷⁸⁹⁺⁻'
SUB = '₀₁₂₃₄₅₆₇₈₉₊₋'
NORMAL = '0123456789+-'
TO_SUP = str.maketrans(NORMAL, SUP)
TO_SUB = str.maketrans(NORMAL, SUB)
TOKEN = re.compile(r'\\[A-Za-z]+|\\.|\s+|.', re.DOTALL)
OPERATORS = set('+-−=<>≤≥≠≈±∓×÷·*/()[],.!:;|→∞∈…′\'')


def parse_equation(source):
    """Return a math tree or None. Never interpret macros, I/O, or environment commands."""
    if not source or len(source) > 1024 or '[unreadable]' in source.lower():
        return None
    for chars, mark in ((SUP, '^'), (SUB, '_')):
        translate = str.maketrans(chars, NORMAL)
        source = re.sub(f'[{chars}]+', lambda m: mark + '{' + m[0].translate(translate) + '}', source)
    try:
        parser = _Parser(TOKEN.findall(source.strip()))
        return parser.row(0)
    except ValueError:
        return None


def equation_text(node):
    """Readable replacement text for extracting a rendered expression from a PDF."""
    if isinstance(node, Text):
        return node.value
    if isinstance(node, Row):
        return ''.join(equation_text(child) for child in node.children)
    if isinstance(node, Fraction):
        return f'({equation_text(node.numerator)})/({equation_text(node.denominator)})'
    if isinstance(node, Root):
        return f'√({equation_text(node.radicand)})'
    value = equation_text(node.base)
    for child, mark, translation in ((node.sub, '_', TO_SUB), (node.sup, '^', TO_SUP)):
        if child is None:
            continue
        script = equation_text(child)
        value += script.translate(translation) if all(char in NORMAL for char in script) else mark + '{' + script + '}'
    return value


class _Parser:
    def __init__(self, tokens):
        self.tokens = tokens
        self.index = 0

    def peek(self):
        return self.tokens[self.index] if self.index < len(self.tokens) else ''

    def take(self):
        token = self.peek()
        if token:
            self.index += 1
        return token

    def skip_spaces(self):
        while self.peek().isspace():
            self.take()

    def argument(self, depth, *, group_only=False):
        self.skip_spaces()
        if group_only and self.peek() != '{':
            raise ValueError('Expected a group')
        return self.atom(depth)

    def atom(self, depth):
        if depth > 16:
            raise ValueError('Equation is too deeply nested')
        token = self.take()
        if token == '{':
            value = self.row(depth + 1, grouped=True)
            if self.take() != '}':
                raise ValueError('Unclosed group')
            return value
        if token in (r'\frac', r'\dfrac', r'\tfrac'):
            return Fraction(self.argument(depth + 1, group_only=True), self.argument(depth + 1, group_only=True))
        if token == r'\sqrt':
            return Root(self.argument(depth + 1, group_only=True))
        if token.startswith('\\') and token[1:] in COMMANDS:
            return Text(COMMANDS[token[1:]])
        if token in ('\\,', '\\;', '\\ '):
            return Text(' ')
        if token in ('\\{', '\\}', '\\%'):
            return Text(token[1:])
        if token.isalnum() or token in OPERATORS:
            return Text(token)
        raise ValueError('Unsupported equation token')

    def row(self, depth, *, grouped=False):
        values = []
        self.skip_spaces()
        while self.peek() and not (grouped and self.peek() == '}'):
            if self.peek().isspace():
                self.take()
                if self.peek() and self.peek() != '}':
                    values.append(Text(' '))
                continue
            base = self.atom(depth)
            scripts = {}
            while True:
                before = self.index
                self.skip_spaces()
                mark = self.peek()
                if mark not in ('_', '^'):
                    self.index = before
                    break
                self.take()
                if mark in scripts:
                    raise ValueError('Repeated script')
                scripts[mark] = self.argument(depth + 1)
            values.append(Scripts(base, scripts.get('_'), scripts.get('^')) if scripts else base)
        if not values:
            raise ValueError('Empty equation')
        combined = []
        for value in values:
            if isinstance(value, Text) and combined and isinstance(combined[-1], list):
                combined[-1].append(value.value)
            elif isinstance(value, Text):
                combined.append([value.value])
            else:
                combined.append(value)
        children = tuple(Text(''.join(value)) if isinstance(value, list) else value for value in combined)
        return children[0] if len(children) == 1 else Row(children)
