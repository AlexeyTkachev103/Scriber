"""Draw simple equations in a PDF as selectable glyphs and vector strokes."""
from dataclasses import dataclass
from typing import Callable

from reportlab.lib.enums import TA_CENTER, TA_RIGHT
from reportlab.pdfbase import pdfmetrics
from reportlab.platypus import Flowable

from .equations import Fraction, Root, Row, Scripts, Text, equation_text


@dataclass(frozen=True)
class Box:
    width: float
    above: float
    below: float
    paint: Callable


def _position(canvas, x, y, pieces):
    for box, dx, dy in pieces:
        box.paint(canvas, x + dx, y + dy)


def layout_math(node, size, font, fallback_font):
    def child(value, factor=1):
        return layout_math(value, size * factor, font, fallback_font)

    if isinstance(node, Text):
        metrics = pdfmetrics.getFont(font).face.charWidths
        name = font if all(ord(c) in metrics for c in node.value) else fallback_font
        if not all(ord(c) in pdfmetrics.getFont(name).face.charWidths for c in node.value):
            raise ValueError('Equation glyph not available')
        above, descent = pdfmetrics.getAscentDescent(name, size)

        def paint(canvas, x, y):
            canvas.setFont(name, size)
            canvas.drawString(x, y, node.value)

        return Box(pdfmetrics.stringWidth(node.value, name, size), above, -descent, paint)
    if isinstance(node, Row):
        width, pieces = 0, []
        for value in node.children:
            box = child(value)
            pieces.append((box, width, 0))
            width += box.width
        return Box(width, max(box.above for box, _, _ in pieces), max(box.below for box, _, _ in pieces),
                   lambda canvas, x, y: _position(canvas, x, y, pieces))
    if isinstance(node, Scripts):
        base = child(node.base)
        top = child(node.sup, .68) if node.sup is not None else None
        bottom = child(node.sub, .68) if node.sub is not None else None
        pieces = [(base, 0, 0)]
        if top:
            rise = max(base.above * .55, top.below + .04 * size)
            pieces.append((top, base.width, rise))
        if bottom:
            drop = max(base.below * .55, bottom.above - .18 * size)
            if top:
                drop = max(drop, bottom.above - rise + top.below + .09 * size)
            pieces.append((bottom, base.width, -drop))
        return Box(max(x + box.width for box, x, _ in pieces), max(y + box.above for box, _, y in pieces),
                   max(box.below - y for box, _, y in pieces), lambda canvas, x, y: _position(canvas, x, y, pieces))
    if isinstance(node, Fraction):
        num, den = child(node.numerator, .86), child(node.denominator, .86)
        width = max(num.width, den.width) + .32 * size
        axis, gap = .21 * size, .12 * size
        upper, lower = axis + gap + num.below, axis - gap - den.above
        pieces = [(num, (width - num.width) / 2, upper), (den, (width - den.width) / 2, lower)]

        def paint(canvas, x, y):
            _position(canvas, x, y, pieces)
            canvas.setLineWidth(max(.45, size * .055))
            canvas.line(x, y + axis, x + width, y + axis)

        return Box(width, upper + num.above, den.below - lower, paint)
    if isinstance(node, Root):
        body = child(node.radicand)
        lead, top = .64 * size, body.above + .12 * size
        width = lead + body.width + .12 * size

        def paint(canvas, x, y):
            body.paint(canvas, x + lead, y)
            canvas.setLineWidth(max(.45, size * .055))
            path = canvas.beginPath()
            path.moveTo(x, y - body.below + .16 * size)
            path.lineTo(x + .13 * size, y - body.below + .22 * size)
            path.lineTo(x + .26 * size, y - body.below)
            path.lineTo(x + .52 * size, y + top)
            path.lineTo(x + width, y + top)
            canvas.drawPath(path)

        return Box(width, top, body.below, paint)
    raise ValueError('Unsupported equation node')


class EquationFlowable(Flowable):
    def __init__(self, tree, style, source, fallback_font):
        super().__init__()
        self.hAlign = {TA_CENTER: 'CENTER', TA_RIGHT: 'RIGHT'}.get(style.alignment, 'LEFT')
        self.spaceBefore, self.spaceAfter = style.spaceBefore, style.spaceAfter
        self.style, self.source, self.tree, self.fallback_font = style, source, tree, fallback_font

    def wrap(self, avail_width, avail_height):
        size = self.style.fontSize
        self.box = None
        try:
            box = layout_math(self.tree, size, self.style.fontName, self.fallback_font)
            if box.width > avail_width:
                factor = avail_width / box.width
                if factor < .72:
                    raise ValueError('Equation is too wide')
                box = layout_math(self.tree, size * factor, self.style.fontName, self.fallback_font)
            if box.above + box.below > size * 14:
                raise ValueError('Equation is too tall')
            self.box = box
            return box.width, box.above + box.below + size * .2
        except ValueError:
            return self.source.wrap(avail_width, avail_height)

    def split(self, avail_width, avail_height):
        return [] if self.box else self.source.split(avail_width, avail_height)

    def draw(self):
        if self.box:
            # PDF readers that support ActualText copy the whole equation in logical order.
            encoded = equation_text(self.tree).encode('utf-16-be').hex()
            self.canv.addLiteral(f'/Span << /ActualText <FEFF{encoded}> >> BDC')
            self.box.paint(self.canv, 0, self.box.below + .1 * self.style.fontSize)
            self.canv.addLiteral('EMC')
        else:
            self.source.drawOn(self.canv, 0, 0)
