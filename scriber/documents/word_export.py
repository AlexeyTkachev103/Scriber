"""Create Word documents from edited pages without temporary files."""
from io import BytesIO
import re

from docx import Document
from docx.enum.style import WD_STYLE_TYPE
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Pt

from .equations import Fraction, Root, Row, Scripts, Text, parse_equation
from .layout import INDENT, LEADING, SPACING, geometry
from .transcript import block_sections, inline_runs

INVALID_XML = re.compile(r"[^\x09\x0a\x0d\x20-\ud7ff\ue000-\ufffd\U00010000-\U0010ffff]")
BASE = {"title": "Heading 1", "subtitle": "Heading 2", "ul": "List Bullet", "ol": "List Number", "quote": "Quote"}
FONTS = {"sans": "Arial", "serif": "Times New Roman", "mono": "Courier New"}
ALIGN = dict(zip(("left", "center", "right", "justify"), (WD_ALIGN_PARAGRAPH.LEFT, WD_ALIGN_PARAGRAPH.CENTER,
            WD_ALIGN_PARAGRAPH.RIGHT, WD_ALIGN_PARAGRAPH.JUSTIFY)))
STYLE_GROUP = {'ul':'list', 'ol':'list', **dict.fromkeys(('h3', 'h4', 'h5', 'h6'), 'subtitle')}


def _styled(document, preset):
    width, height, margin, columns, gap = geometry(preset)
    section = document.sections[0]
    section.page_width, section.page_height = Pt(width), Pt(height)
    if width > height:
        from docx.enum.section import WD_ORIENT
        section.orientation = WD_ORIENT.LANDSCAPE
    section.left_margin = section.right_margin = section.top_margin = section.bottom_margin = Pt(margin)
    props = section._sectPr
    cols = props.find(qn("w:cols"))
    if cols is None:
        cols = OxmlElement("w:cols")
        props.append(cols)
    cols.set(qn("w:num"), str(columns))
    cols.set(qn("w:space"), str(int(gap * 20)))
    names = {}
    for key in [*preset['styles'], 'ul', 'ol', 'h3', 'h4', 'h5', 'h6']:
        name = f'Scriber {key}'
        base = f'Heading {key[1]}' if key.startswith('h') and len(key) == 2 else BASE.get(key, 'Normal')
        style = document.styles.add_style(name, WD_STYLE_TYPE.PARAGRAPH)
        style.base_style = document.styles[base]
        spec = preset['styles'][STYLE_GROUP.get(key, key)]
        size = preset["base_size"] * spec["size_ratio"]
        font = style.font
        font.name = FONTS[spec["font_category"]]
        font.size = Pt(size)
        font.bold, font.italic, font.underline, font.all_caps = (spec[k] for k in ("bold", "italic", "underline", "caps"))
        body = style.paragraph_format
        body.alignment = ALIGN[spec["align"]]
        body.space_before, body.space_after = (Pt(SPACING[spec[k]] * size) for k in ("space_before", "space_after"))
        body.line_spacing = LEADING[spec["line_spacing"]]
        if key not in ("ul", "ol"):
            body.first_line_indent = Pt(INDENT[spec["first_line_indent"]] * size)
        if base.startswith('Heading '):
            body.keep_with_next = True
        names[key] = name
    return names


def _runs(paragraph, text, *, structured=False, bold=False, code=False, runs=None):
    for item in runs if runs is not None else inline_runs(text, structured=structured):
        run = paragraph.add_run(INVALID_XML.sub('', item.text))
        if bold or item.bold:
            run.bold = True
        if item.italic:
            run.italic = True
        if code or item.code:
            run.font.name = FONTS['mono']


def _math_node(tag, *children):
    node = OxmlElement('m:' + tag)
    for child in children:
        node.append(child)
    return node


def _math_elements(tree):
    if isinstance(tree, Text):
        text = _math_node('t')
        text.set(qn('xml:space'), 'preserve')
        text.text = INVALID_XML.sub('', tree.value)
        yield _math_node('r', text)
    elif isinstance(tree, Row):
        for child in tree.children:
            yield from _math_elements(child)
    elif isinstance(tree, Scripts):
        base = _math_node('e', *_math_elements(tree.base))
        powers = []
        if tree.sub is not None:
            powers.append(_math_node('sub', *_math_elements(tree.sub)))
        if tree.sup is not None:
            powers.append(_math_node('sup', *_math_elements(tree.sup)))
        tag = 'sSubSup' if len(powers) == 2 else 'sSub' if tree.sub is not None else 'sSup'
        yield _math_node(tag, base, *powers)
    elif isinstance(tree, Fraction):
        yield _math_node('f', _math_node('num', *_math_elements(tree.numerator)),
                         _math_node('den', *_math_elements(tree.denominator)))
    elif isinstance(tree, Root):
        hide_degree = _math_node('degHide')
        hide_degree.set(qn('m:val'), '1')
        yield _math_node('rad', _math_node('radPr', hide_degree), _math_node('deg'),
                         _math_node('e', *_math_elements(tree.radicand)))


def word_document(pages, title, *, keep_breaks, preset=None, flow_pages=False):
    document = Document()
    document.core_properties.title = INVALID_XML.sub("", title)[:255]
    style_map = _styled(document, preset) if preset else BASE
    if preset:
        width, _, margin, columns, gap = geometry(preset)
        content_width = (width - 2 * margin - (columns - 1) * gap) / columns
    for index, contents in enumerate(block_sections(pages, keep_breaks=keep_breaks, flow_pages=flow_pages)):
        if index:
            document.add_page_break()
        for block, structured in contents:
            if block.kind == "table":
                cols = max(map(len, block.rows))
                table = document.add_table(rows=0, cols=cols)
                table.style = "Table Grid"
                if preset:
                    table.autofit = False
                    for column in table.columns:
                        column.width = Pt(content_width / cols)
                for i, values in enumerate(block.rows):
                    row = table.add_row()
                    header = block.header and i == 0
                    if header:
                        row._tr.get_or_add_trPr().append(OxmlElement('w:tblHeader'))
                    for cell, value in zip(row.cells, values):
                        paragraph = cell.paragraphs[0]
                        if preset:
                            paragraph.style = style_map['table']
                        _runs(paragraph, value, structured=structured, bold=header)
            elif block.kind == 'formula':
                paragraph = document.add_paragraph(style=style_map.get('formula', 'Normal'))
                if not preset:
                    paragraph.alignment = WD_ALIGN_PARAGRAPH.CENTER
                tree = parse_equation(block.text)
                if tree is None:
                    _runs(paragraph, block.text)
                else:
                    paragraph._p.append(_math_node('oMath', *_math_elements(tree)))
            else:
                kind = ('ol' if block.ordered else 'ul') if block.kind == 'list' else block.kind
                if block.level > 2:
                    style = style_map.get(f'h{block.level}', f'Heading {block.level}')
                else:
                    style = style_map.get(kind, style_map.get('body', 'Normal') if kind == 'code' else 'Normal')
                paragraph = document.add_paragraph(style=style)
                _runs(paragraph, block.text, structured=structured and kind != 'code', code=kind == 'code', runs=block.runs)
    output = BytesIO()
    document.save(output)
    output.seek(0)
    return output
