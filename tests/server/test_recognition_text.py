"""OCR structure and word-wrap examples, including a real Russian scan."""
from pathlib import Path

import pytest

from app import app
from scriber.ocr.recognition_text import join_wrapped_words, selected_elements

SAMPLE = Path(__file__).resolve().parents[2] / 'static' / 'examples' / 'structure-demo.png'
HEADERS = {'X-Scriber': '1'}


def test_ocr_wrap_cleanup_preserves_internal_hyphens_and_tracks_utf16_offsets():
    before = '📚 кто желает самостоятельно получить психолого-педагогическую под-\r\nготовку. научно-\r\nтехнический текст.'
    after, joins = join_wrapped_words(before)
    assert after == '📚 кто желает самостоятельно получить психолого-педагогическую подготовку. научнотехнический текст.'
    assert [(item['left'], item['right']) for item in joins] == [('под', 'готовку'), ('научно', 'технический')]
    for join in joins:
        left = after.encode('utf-16-le')[:join['offset'] * 2].decode('utf-16-le')
        assert left.endswith(join['left'])
        assert after[len(left):].startswith(join['right'])


@pytest.mark.parametrize('before,expected', [
    ('pre\u00ad\n ference', 'preference'),
    ('много-\nфункцио-\nнальный', 'многофункциональный'),
    ('научно-иссле-\nдовательский', 'научно-исследовательский'),
    ('предел-\n\nдальше', 'предел-\n\nдальше'),
    ('предел-\nНовый раздел', 'предел-\nНовый раздел'),
    ('тире -\nслово', 'тире -\nслово'),
    ('май–\nиюнь', 'май–\nиюнь'),
    ('## заголо-\nвок', '## заголо-\nвок'),
    ('[header] стро-\nка', '[header] стро-\nка'),
    ('| пере- | дача |\n| стол | два |', '| пере- | дача |\n| стол | два |'),
    ('$$\naabb-\nccdd\n$$', '$$\naabb-\nccdd\n$$'),
    ('$$ x² + y² = r² $$', '$$ x² + y² = r² $$'),
    ('отдельная страница завершается сло-', 'отдельная страница завершается сло-'),
])
def test_cleanup_preserves_structural_boundaries(before, expected):
    assert join_wrapped_words(before)[0] == expected


def test_unselected_types_and_invalid_values():
    assert selected_elements('tables,headings,headings', 'ollama_local') == ('headings', 'tables')
    with pytest.raises(ValueError, match='only suggest headings'):
        selected_elements('tables', 'local')
    with pytest.raises(ValueError, match='Unsupported'):
        selected_elements('invented', 'openai')


def post_sample(client, **options):
    with SAMPLE.open('rb') as image:
        return client.post('/api/ocr', headers=HEADERS, data={
            'files': (image, SAMPLE.name), 'engine': 'local', 'language': 'rus', **options,
        })


def test_real_russian_sample_cleanup_and_optional_heading_detection():
    with app.test_client() as client:
        original = post_sample(client)
        cleaned = post_sample(client, join_words='true', elements='headings')
    assert original.status_code == cleaned.status_code == 200
    assert original.json['errors'] == cleaned.json['errors'] == []
    [before], [after] = original.json['pages'], cleaned.json['pages']
    assert not before['structured'] and 'под-\nготовку' in before['text'] and 'joins' not in before
    assert after['structured'] and '## Практическое занятие' in after['text']
    assert 'психолого-педагогическую подготовку' in after['text']
    assert [(j['left'], j['right']) for j in after['joins']] == [('под', 'готовку'), ('научно', 'технический')]
