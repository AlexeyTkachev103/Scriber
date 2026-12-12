"""In-memory PDF rendering. Transcripts are escaped, never passed through as HTML."""
import base64
import io
from itertools import groupby
from pathlib import Path
from xml.sax.saxutils import escape

from PIL import Image
from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER, TA_JUSTIFY, TA_LEFT, TA_RIGHT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.utils import ImageReader, simpleSplit
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen.canvas import Canvas
from reportlab.platypus import (BaseDocTemplate, Frame, LongTable, PageBreak, PageTemplate, Paragraph,
                               SimpleDocTemplate, Spacer, TableStyle)

from .equations import parse_equation
from .layout import INDENT, LEADING, SPACING, geometry, normalize
from .pdf_equations import EquationFlowable
from .transcript import block_sections, inline_runs, plain_text

FONT_PATH = "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"
BASE = "ScriberUnicode"
pdfmetrics.registerFont(TTFont(BASE, FONT_PATH))
FONTS = {("sans", False, False): BASE}
for family, filename in (("sans", "DejaVuSans"), ("serif", "DejaVuSerif"), ("mono", "DejaVuSansMono")):
    slant = "Italic" if family == "serif" else "Oblique"
    for (bold, italic), suffix in {(False, False): "", (True, False): "Bold", (False, True): slant,
                                  (True, True): "Bold" + slant}.items():
        path = Path(FONT_PATH).with_name(filename + ("-" + suffix if suffix else "") + ".ttf")
        key = (family, bold, italic)
        if key not in FONTS and path.is_file():
            name = f"Scriber-{family}-{suffix or 'Regular'}"
            pdfmetrics.registerFont(TTFont(name, str(path)))
            FONTS[key] = name
# Debian's core DejaVu package may not contain the proportional italic faces.
for family in ('sans', 'serif'):
    for bold in (False, True):
        key = (family, bold, True)
        suffix = 'BoldItalic' if bold else 'Italic'
        if key in FONTS:
            continue
        for folder in ('liberation', 'liberation2'):
            path = Path(f'/usr/share/fonts/truetype/{folder}/Liberation{family.title()}-{suffix}.ttf')
            if path.is_file():
                name = f'Scriber-{family}-{suffix}-fallback'
                pdfmetrics.registerFont(TTFont(name, str(path)))
                FONTS[key] = name
                break
        else:
            if ('mono', bold, True) in FONTS:
                FONTS[key] = FONTS[('mono', bold, True)]
CJK_FONT = Path("/usr/share/fonts/truetype/droid/DroidSansFallbackFull.ttf")
if CJK_FONT.is_file():
    pdfmetrics.registerFont(TTFont("ScriberCJK", str(CJK_FONT)))
ALIGN = dict(zip(("left", "center", "right", "justify"), (TA_LEFT, TA_CENTER, TA_RIGHT, TA_JUSTIFY)))


def _spans(text, font):
    if not CJK_FONT.is_file():
        yield font, text
        return
    widths = pdfmetrics.getFont(font).face.charWidths
    fallback = pdfmetrics.getFont("ScriberCJK").face.charWidths
    for name, letters in groupby(text, lambda c: "ScriberCJK" if ord(c) not in widths and ord(c) in fallback else font):
        yield name, "".join(letters)


def _font(family, bold=False, italic=False):
    return FONTS.get((family, bold, italic), FONTS.get((family, bold, False), FONTS.get((family, False, False), BASE)))


def _paragraph(text, style, *, spec=None, structured=False, literal_code=False, bold=False, preserve_case=False, runs=None):
    spec = spec or {}
    content = []
    for run in runs if runs is not None else inline_runs(text, structured=structured):
        code = literal_code or run.code
        family = 'mono' if code else spec.get('font_category', 'sans')
        font = _font(family, bold or run.bold or spec.get('bold', False), run.italic or spec.get('italic', False))
        value = run.text.upper() if spec.get('caps') and not preserve_case else run.text
        for name, chunk in _spans(value, font):
            value = escape(chunk.expandtabs(4) if literal_code else chunk)
            if literal_code:
                value = value.replace(' ', '&#160;')
            value = value.replace("\n", "<br/>")
            content.append(value if name == style.fontName else f'<font name="{name}">{value}</font>')
    markup = "".join(content) or "&#160;"
    return Paragraph(f"<u>{markup}</u>" if spec.get('underline') else markup, style)


def searchable_pdf(pages, title):
    output = io.BytesIO()
    canvas = Canvas(output, title=title)
    for page in pages:
        raw = base64.b64decode(page["preview"].split(",", 1)[1], validate=True)
        with Image.open(io.BytesIO(raw)) as image:
            if image.format != "JPEG":
                raise ValueError("Preview must contain JPEG data")
            width, height = image.size
            canvas.setPageSize((width, height))
            canvas.drawImage(ImageReader(image), 0, 0, width=width, height=height)
        lines = []
        content = plain_text(page, keep_breaks=True) if page.get("structured") else page["text"]
        for line in content.split("\n"):
            lines.extend(simpleSplit(line, BASE, 11, max(width - 24, 1)) or [""])
        size = min(11, max(0.01, (height - 24) / max(len(lines), 1) / 1.3))
        text = canvas.beginText(12, height - 12 - size)
        text.setLeading(size * 1.3)
        text.setTextRenderMode(3)
        for line in lines:
            for name, letters in _spans(line, BASE):
                text.setFont(name, size)
                text.textOut(letters)
            text.textLine("")
        canvas.drawText(text)
        canvas.showPage()
    canvas.save()
    output.seek(0)
    return output


def text_pdf(pages, title, *, keep_breaks=True, flow_pages=False):
    if flow_pages or any(page.get("structured") for page in pages):
        return formatted_pdf(pages, title, normalize(), keep_breaks=keep_breaks, flow_pages=flow_pages)
    output = io.BytesIO()
    document = SimpleDocTemplate(output, pagesize=A4, title=title,
                                 leftMargin=48, rightMargin=48, topMargin=48, bottomMargin=48)
    style = ParagraphStyle("body", fontName=BASE, fontSize=11, leading=16, splitLongWords=True)
    story = []
    for index, page in enumerate(pages):
        if index:
            story.append(PageBreak())
        text = page["text"] if keep_breaks else plain_text(page)
        story.append(_paragraph(text, style))
    document.build(story)
    output.seek(0)
    return output


def formatted_pdf(pages, title, preset, *, keep_breaks, flow_pages=False):
    width, height, margin, columns, gap = geometry(preset)
    column_width = (width - 2 * margin - (columns - 1) * gap) / columns
    output = io.BytesIO()
    document = BaseDocTemplate(output, pagesize=(width, height), title=title)
    frames = [Frame(margin + i * (column_width + gap), margin, column_width, height - 2 * margin,
                    leftPadding=0, rightPadding=0, topPadding=0, bottomPadding=0) for i in range(columns)]
    document.addPageTemplates(PageTemplate(id="transcript", frames=frames))
    styles = {}
    for kind, spec in preset["styles"].items():
        family = spec["font_category"]
        font = _font(family, spec['bold'], spec['italic'])
        size = preset["base_size"] * spec["size_ratio"]
        styles[kind] = ParagraphStyle(kind, fontName=font, fontSize=size, leading=size * 1.15 * LEADING[spec["line_spacing"]],
                        alignment=ALIGN[spec["align"]], firstLineIndent=INDENT[spec["first_line_indent"]] * size,
                        spaceBefore=SPACING[spec["space_before"]] * size, spaceAfter=SPACING[spec["space_after"]] * size,
                        splitLongWords=True)

    def paragraph(kind, text, **options):
        return _paragraph(text, styles[kind], spec=preset['styles'][kind], **options)

    story = []
    for index, contents in enumerate(block_sections(pages, keep_breaks=keep_breaks, flow_pages=flow_pages)):
        if index:
            story.append(PageBreak())
        first = len(story)
        for block, structured in contents:
            if block.kind == "table":
                count = max(map(len, block.rows))
                cells = [[paragraph('table', cell, structured=structured, bold=block.header and i == 0) for cell in row]
                         + [''] * (count - len(row)) for i, row in enumerate(block.rows)]
                table = LongTable(cells, colWidths=[column_width / count] * count, splitInRow=1, repeatRows=int(block.header))
                table.setStyle(TableStyle([('GRID', (0, 0), (-1, -1), .4, colors.grey),
                                           ('VALIGN', (0, 0), (-1, -1), 'TOP'),
                                           ('LEFTPADDING', (0, 0), (-1, -1), 2),
                                           ('RIGHTPADDING', (0, 0), (-1, -1), 2)]
                                          + ([('BACKGROUND', (0, 0), (-1, 0), colors.HexColor('#edf1f5'))] if block.header else [])))
                story.append(table)
            elif block.kind == 'formula':
                tree = parse_equation(block.text)
                source = paragraph('formula', block.text, preserve_case=True)
                story.append(EquationFlowable(tree, styles['formula'], source, BASE) if tree is not None else source)
            elif block.kind == 'code':
                story.append(paragraph('body', block.text, literal_code=True, preserve_case=True))
            elif block.kind == 'list':
                story.append(paragraph('list', f'{block.marker} {block.text}', structured=structured))
            else:
                story.append(paragraph(block.kind, block.text, structured=structured, runs=block.runs))
        if len(story) == first:
            story.append(Spacer(1, 1))
    document.build(story)
    output.seek(0)
    return output
