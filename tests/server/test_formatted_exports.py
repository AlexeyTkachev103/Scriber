"""Check exported formatting, native Word math, and searchable text without Markdown."""
from base64 import b64encode
from io import BytesIO

from PIL import Image
from docx import Document
from docx.oxml.ns import qn
from pypdf import PdfReader
import pymupdf
import pytest

from app import app
from scriber.documents.equations import equation_text, parse_equation

MARKUP = r'''```markdown
# Measurement notes

### Results ###

Use ***bold italic***, **wide**, and _narrow_. The input is `sample_id`.

- **First item**
- Check \*literal\* and 2 * 3.

| **Group** | _Count_ |
| --- | --- |
| Tube | 12 |

$$ x^2 + y^2 = r^2 $$

$$
\frac{1}{2} + \sqrt{x_1}
$$

$$ \unknown{x} $$
```'''
PLAIN = '# Literal **asterisks** and x^2'


def export(mode, *, preset=False, flow=False, pages=None, keep=None):
    with BytesIO() as raw, Image.new('RGB', (1250, 1000), 'white') as image:
        image.save(raw, 'JPEG')
        photo = 'data:image/jpeg;base64,' + b64encode(raw.getvalue()).decode('ascii')
    if pages is None:
        pages = [{'text': MARKUP, 'structured': True}, {'text': PLAIN}]
    payload = {'mode': mode, 'pages': [{**page, 'preview': photo} for page in pages]}
    if flow:
        payload['flow_pages'] = True
    if keep is not None:
        payload['keep_breaks'] = keep
    if preset:
        payload['format'] = {'page': {'columns': 2}}
    with app.test_client() as client:
        response = client.post('/api/export', headers={'X-Scriber': '1'}, json=payload)
    assert response.status_code == 200
    return response.data


def test_pdf_embeds_portable_fonts_and_keeps_cyrillic_and_symbols():
    text = 'Café · Привет · ⟨π⟩'
    document = PdfReader(BytesIO(export('text', pages=[{'text': text}])))
    page = document.pages[0]
    assert text in page.extract_text()
    fonts = [ref.get_object() for ref in page['/Resources']['/Font'].values()]
    for family in ('LiberationSans', 'DejaVuSans'):
        face = next(font for font in fonts if family in font['/BaseFont'])
        assert face['/FontDescriptor']['/FontFile2'].get_data()


def test_text_pdf_typesets_math_and_markdown():
    with pymupdf.open(stream=export('text')) as document:
        page = document[0]
        visible = page.get_text()
        for value in ('Measurement notes', 'Results', 'bold italic, wide, and narrow', 'Group', 'Tube',
                      'x² + y² = r²', r'\unknown{x}', '*literal*', '2 * 3'):
            assert value in visible
        assert all(marker not in visible for marker in ('```', '###', '**', '$$', '|', '\\frac', '\\sqrt', 'x^2'))
        assert PLAIN in document[1].get_text()
        assert not page.get_images()  # math and headings remain selectable vector content
        spans = [span for block in page.get_text('dict', flags=pymupdf.TEXTFLAGS_DICT | pymupdf.TEXT_IGNORE_ACTUALTEXT)['blocks']
                 for line in block.get('lines', ()) for span in line['spans']]
        assert any('wide' in span['text'] and 'Bold' in span['font'] for span in spans)
        assert any('narrow' in span['text'] and ('Italic' in span['font'] or 'Oblique' in span['font']) for span in spans)
        base = next(span for span in spans if span['text'] == 'x')
        powers = [span for span in spans if span['text'] == '2' and span['origin'][0] > base['origin'][0]
                  and span['origin'][1] < base['origin'][1] and span['size'] < base['size']]
        assert len(powers) == 3
        assert any(len(stroke['items']) == 4 for stroke in page.get_drawings())  # the stroked square root


@pytest.mark.parametrize('preset', [False, True])
def test_word_exports_editable_elements_and_math(preset):
    document = Document(BytesIO(export('docx', preset=preset)))
    title, heading, body, first_item = document.paragraphs[:4]
    assert title.text == 'Measurement notes' and heading.text == 'Results'
    assert (heading.style.base_style.name if preset else heading.style.name) == 'Heading 3'
    assert body.text == 'Use bold italic, wide, and narrow. The input is sample_id.'
    style_runs = {run.text: run for run in body.runs}
    assert style_runs['bold italic'].bold and style_runs['bold italic'].italic
    assert style_runs['wide'].bold and style_runs['narrow'].italic
    assert style_runs['sample_id'].font.name == 'Courier New'
    assert first_item.text == 'First item' and first_item.runs[0].bold
    table = document.tables[0]
    assert table.cell(0, 0).text == 'Group' and table.cell(1, 0).text == 'Tube'
    assert table._tbl.xpath('.//w:tblHeader')
    maths = document._element.xpath('.//m:oMath')
    assert len(maths) == 2 and len(maths[0].findall('.//' + qn('m:sSup'))) == 3
    root = maths[1].find('.//' + qn('m:rad'))
    assert maths[1].find('.//' + qn('m:f')) is not None
    assert root is not None and root.find('.//' + qn('m:sSub')) is not None
    assert any(p.text == r'\unknown{x}' for p in document.paragraphs)
    assert document.paragraphs[-1].text == PLAIN


def test_plain_exports_strip_markup_and_keep_original_photo_layer():
    text = export('txt').decode()
    photo_pdf = PdfReader(BytesIO(export('searchable')))
    for content in (text.split('\f')[0], photo_pdf.pages[0].extract_text()):
        for value in ('Measurement notes', 'Results', 'bold italic, wide, and narrow', 'First item', 'x^2 + y^2 = r^2'):
            assert value in content
        assert all(marker not in content for marker in ('```', '###', '**', '$$', '|'))
    assert len(photo_pdf.pages[0].images) == 1
    assert PLAIN in text.split('\f')[1] and PLAIN in photo_pdf.pages[1].extract_text()


@pytest.mark.parametrize('preset', [False, True])
def test_flowing_exports_remove_source_page_breaks_and_preserve_markup(preset):
    pages = [{'text': '# Notes\n\nHello', 'structured': True}, {'text': '**Hello**', 'structured': True},
             {'text': 'Hello **literally**'}, {'text': '| Group | Count |\n| --- | --- |\n| Tube | 12 |', 'structured': True}]
    expected = 'Hello Hello Hello **literally**'
    assert export('txt', pages=pages, flow=True).decode() == f'Notes\n\n{expected}\n\nGroup\tCount\nTube\t12\n'
    assert 'Hello\nHello\nHello **literally**' in export('txt', pages=pages, flow=True, keep=True).decode()
    document = Document(BytesIO(export('docx', pages=pages, preset=preset, flow=True)))
    assert not document._element.xpath('.//w:br[@w:type="page"]')
    assert [paragraph.text for paragraph in document.paragraphs] == ['Notes', expected]
    assert any(run.bold and run.text == 'Hello' for run in document.paragraphs[1].runs)
    assert document.tables[0].cell(1, 0).text == 'Tube'
    pdf = PdfReader(BytesIO(export('text', pages=pages, preset=preset, flow=True, keep=False)))
    assert len(pdf.pages) == 1
    assert expected in pdf.pages[0].extract_text()
    assert 'Tube' in pdf.pages[0].extract_text()
    photos = PdfReader(BytesIO(export('searchable', pages=pages, flow=True)))
    assert len(photos.pages) == len(pages) and all(len(page.images) == 1 for page in photos.pages)


def test_text_pdf_flows_onto_as_many_pages_as_the_content_needs():
    pages = [{'text': 'FIRST ' + 'ordinary words ' * 500}, {'text': 'SECOND ' + 'another sentence ' * 500},
             {'text': 'LAST ENTRY'}]
    pdf = PdfReader(BytesIO(export('text', pages=pages, flow=True, keep=False)))
    assert len(pdf.pages) > 1
    text = ' '.join(page.extract_text() for page in pdf.pages)
    assert text.index('FIRST') < text.index('SECOND') < text.index('LAST ENTRY')
    short = [{'text': 'Hello'}] * 3
    pdf = PdfReader(BytesIO(export('text', pages=short, flow=True, keep=False)))
    assert len(pdf.pages) == 1 and pdf.pages[0].extract_text().strip() == 'Hello Hello Hello'
    assert len(PdfReader(BytesIO(export('text', pages=short))).pages) == 3


@pytest.mark.parametrize(('source', 'readable'), [
    ('x^2 + y^2 = r^2', 'x² + y² = r²'), ('x²', 'x²'), ('a_1^{23}', 'a₁²³'),
    (r'\frac{1}{2} + \sqrt{x_1}', '(1)/(2) + √(x₁)'), (r'\pi r^2', 'π r²'),
    ('x^{', None), (r'\sqrt[3]{x}', None), (r'\unknown{x}', None),
])
def test_equation_subset_preserves_or_rejects_source(source, readable):
    expression = parse_equation(source)
    assert (equation_text(expression) if expression is not None else None) == readable
