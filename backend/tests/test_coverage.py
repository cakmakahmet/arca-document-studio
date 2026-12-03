"""Section-based coverage for general summaries, on generic synthetic documents."""
import fitz
import pytest
from fastapi.testclient import TestClient

from backend import api, coverage
from backend.rag_core import Chunk, RetrievalIndex, detect_intent, extract_chunks

CHAPTERS = ['Memory and identity', 'Perception of reality', 'Who is in control',
            'How decisions form', 'Social minds', 'Future of the species']
TOPICS = ['memory', 'vision', 'control', 'decision', 'empathy', 'technology']
PAGES_PER_CHAPTER = 6
OFFSET = 2  # Printed page 1 is PDF page 3.


def _body(topic, page):
    return ' '.join(f'Study {page}{k} about {topic} shows that {topic} changes with {VARIETY[(page + k) % len(VARIETY)]} '
                    f'and context {k}.' for k in range(12))


VARIETY = ['practice', 'sleep', 'attention', 'stress', 'reward', 'language', 'music', 'friendship',
           'movement', 'hunger', 'curiosity', 'training', 'reading', 'novelty', 'routine', 'rest']


def _book(toc=True, footers=True, outline=False):
    document = fitz.open()
    document.new_page().insert_text((60, 80), 'THE BOOK')
    lines = ['Contents', '', 'Introduction']
    printed = 1 + 2  # Introduction occupies printed pages 1-2.
    starts = []
    for number, title in enumerate(CHAPTERS, start=1):
        starts.append(printed)
        lines.append(f'{number}  {title}  ....................  {printed}')
        printed += PAGES_PER_CHAPTER
    lines += [f'Notes  ....................  {printed}', f'Glossary  ....................  {printed + 2}']
    if toc:
        document.new_page().insert_textbox(fitz.Rect(50, 50, 550, 780), '\n'.join(lines), fontsize=11)
    else:
        document.new_page().insert_text((60, 80), 'Dedicated to curious readers')

    def page(text, running, printed_number):
        current = document.new_page()
        current.insert_textbox(fitz.Rect(50, 50, 550, 740), text, fontsize=10)
        footer = (f'{running.upper()} .......... {printed_number}' if printed_number % 2
                  else f'{printed_number} .......... THE BOOK')
        current.insert_text((50, 800), footer if footers else str(printed_number), fontsize=8)

    printed = 1
    for _ in range(2):
        page(_body('curiosity', printed), 'Introduction', printed)
        printed += 1
    for title, topic in zip(CHAPTERS, TOPICS):
        for _ in range(PAGES_PER_CHAPTER):
            page(_body(topic, printed), title, printed)
            printed += 1
    for _ in range(2):
        page('Smith J (2014) Neural memory. Journal of Brain 12, 1-9. Doe A (2015) Seeing. Vision 3, 4-8.', 'Notes', printed)
        printed += 1
    for _ in range(2):
        page('Axon. The long projection of a neuron that carries signals to other neurons in the brain. '
             'Dendrite. A branch of a neuron that receives incoming signals from other neurons nearby.', 'Glossary', printed)
        printed += 1
    if outline:
        toc_entries = [[1, 'Introduction', 3]] + [[1, title, start + OFFSET] for title, start in zip(CHAPTERS, starts)]
        toc_entries += [[1, 'Notes', 3 + 2 + 6 * PAGES_PER_CHAPTER], [1, 'Glossary', 5 + 2 + 6 * PAGES_PER_CHAPTER]]
        document.set_toc(toc_entries)
    return document.tobytes()


def _index(data, name='book.pdf'):
    chunks, _ = extract_chunks(name, data)
    return RetrievalIndex(chunks), chunks


def _content_titles(structure):
    return [s.title for s in structure.content_sections()]


@pytest.mark.parametrize('question,intent', [
    ('Bu kitabın genel özetini çıkar; farklı bölümlerdeki ana fikirleri ve yazarın vardığı sonuçları açıkla.', 'overview'),
    ('Belgenin tamamını bölüm bölüm özetle.', 'overview'),
    ('Give me an overview of the whole document.', 'overview'),
    ('Bu iki prosedürün farklarını karşılaştır.', 'compare'),
    ('Farkında olmadığımız riskleri listele.', 'default'),
    ('Enerji tüketimi konusunu özetle.', 'report'),
    ('Yönetmeliğin 5. maddesindeki yükümlülükleri açıkla.', 'legal'),
])
def test_intent_uses_whole_words(question, intent):
    assert detect_intent(question) == intent


def test_toc_page_offset_and_auxiliary_sections():
    index, _ = _index(_book(toc=True, footers=False))
    structure = coverage.analyse(index, ['book.pdf'])
    assert {s.method for s in structure.sections} == {'toc'}
    assert _content_titles(structure) == ['Introduction'] + CHAPTERS
    chapter = structure.content_sections()[1]
    assert chapter.span == f'Sayfa {3 + 2}–{3 + 2 + PAGES_PER_CHAPTER - 1}'
    assert [s.title for s in structure.sections if s.auxiliary] == ['Notes', 'Glossary']


def test_running_titles_without_toc():
    index, _ = _index(_book(toc=False, footers=True))
    structure = coverage.analyse(index, ['book.pdf'])
    assert {s.method for s in structure.sections} == {'running'}
    titles = [s.title.casefold() for s in structure.content_sections()]
    assert titles[-len(CHAPTERS):] == [title.casefold() for title in CHAPTERS]
    assert {s.title.casefold() for s in structure.sections if s.auxiliary} == {'notes', 'glossary'}


def test_pdf_bookmarks_take_priority(tmp_path):
    data = _book(toc=False, footers=False, outline=True)
    path = tmp_path / 'book.pdf'
    path.write_bytes(data)
    index, _ = _index(data)
    structure = coverage.analyse(index, ['book.pdf'], {'book.pdf': coverage.pdf_outline(path)})
    assert {s.method for s in structure.sections} == {'outline'}
    assert _content_titles(structure) == ['Introduction'] + CHAPTERS


def test_markdown_headings_and_window_fallback():
    text = '\n'.join(f'# {title}\n' + '\n'.join(f'{topic} paragraph {k} explains {topic} in detail for readers.'
                                               for k in range(40))
                     for title, topic in zip(CHAPTERS, TOPICS))
    chunks, _ = extract_chunks('notes.md', text.encode())
    structure = coverage.analyse(RetrievalIndex(chunks), ['notes.md'])
    assert _content_titles(structure) == CHAPTERS

    plain = fitz.open()
    for number in range(60):
        plain.new_page().insert_textbox(fitz.Rect(50, 50, 550, 780), _body('archive', number), fontsize=10)
    index, _ = _index(plain.tobytes(), 'archive.pdf')
    structure = coverage.analyse(index, ['archive.pdf'])
    assert {s.method for s in structure.sections} == {'window'}
    assert len(structure.sections) == 3 and structure.sections[0].title == 'Sayfa 1–20'


def test_selection_covers_every_section_and_prompt_lists_structure():
    index, _ = _index(_book())
    structure = coverage.analyse(index, ['book.pdf'])
    picks = coverage.select(index, structure, 20)
    assert {p.section.title for p in picks} == set(['Introduction'] + CHAPTERS)
    assert not any(p.section.auxiliary for p in picks)
    # Picks spread within a section instead of clustering on one page.
    chapter_pages = [p.chunk.location for p in picks if p.section.title == CHAPTERS[0]]
    assert len(set(chapter_pages)) == len(chapter_pages) >= 2

    prompt, included = coverage.make_overview_prompt('Kitabın genel özetini çıkar.', structure, picks, 9000)
    assert len(included) >= len(CHAPTERS) + 1  # A small budget still keeps one excerpt per section.
    assert {p.section.title for p in included} == set(['Introduction'] + CHAPTERS)
    for number, title in enumerate(CHAPTERS, start=2):
        assert f'{number}. {title}' in prompt and f'=== BÖLÜM {number}: {title}' in prompt
    assert 'Glossary' in prompt and 'yardımcı bölüm' in prompt and 'Axon.' not in prompt


def test_api_overview_search_prompt_and_summary():
    client = TestClient(api.app)
    uploaded = client.post('/api/index', files=[('files', ('book.pdf', _book(), 'application/pdf'))])
    assert uploaded.status_code == 200, uploaded.text
    session_id = uploaded.json()['session_id']
    question = 'Bu kitabın genel özetini çıkar; farklı bölümlerdeki ana fikirleri açıkla.'

    searched = client.post('/api/search', json={'session_id': session_id, 'question': question,
                                                'context_limit': 40000, 'prepare_prompt': False}).json()
    assert searched['mode'] == 'overview'
    assert searched['coverage']['covered_sections'] == searched['coverage']['content_sections'] == len(CHAPTERS) + 1
    assert {s['section'] for s in searched['sources']} == set(['Introduction'] + CHAPTERS)
    assert len(searched['sources']) > 20  # Not limited to top_k.

    focused = client.post('/api/search', json={'session_id': session_id, 'question': 'empathy study',
                                               'prepare_prompt': False}).json()
    assert 'mode' not in focused and len(focused['sources']) <= 8

    prompt = client.post('/api/prompts', json={'session_id': session_id, 'question': question, 'context_limit': 40000,
                                               'sources': [{'source': s['source'], 'ordinal': s['ordinal']}
                                                           for s in searched['sources']]})
    assert prompt.status_code == 200, prompt.text
    text = prompt.json()['prompt']
    assert 'bölüm bazlı ve kaynaklı bir genel özet' in text and 'benzerlik ve farkları' not in text
    assert all(f'BÖLÜM {n}: {title}' in text for n, title in enumerate(CHAPTERS, start=2))

    summary = client.post('/api/summary', json={'session_id': session_id, 'documents': ['book.pdf'],
                                                'length': 'short', 'by_section': True})
    assert summary.status_code == 200, summary.text
    body = summary.json()
    assert [section['title'].split(' · ')[0] for section in body['sections']] == ['Introduction'] + CHAPTERS
    assert not any('Axon' in finding['text'] or 'Journal' in finding['text'] for finding in body['findings'])
    assert 'Notes' in body['coverage'] and 'Glossary' in body['coverage']


def test_chunk_list_index_without_pages_still_covers_all_chunks():
    chunks = [Chunk('a.txt', f'Satır {i}–{i}', f'Line {i} talks about topic {i % 3} in a full sentence.', i)
              for i in range(1, 31)]
    structure = coverage.analyse(RetrievalIndex(chunks), ['a.txt'])
    assert sum(len(s.positions) for s in structure.sections) == 30
    assert coverage.select(RetrievalIndex(chunks), structure, 6)


def test_soft_hyphen_line_break_is_rejoined():
    from backend.rag_core import normalize_text
    assert normalize_text('Yürümeye ka­\ndar bir yıl geçer.') == 'Yürümeye kadar bir yıl geçer.'


def test_comprehensive_summary_chapters_quotes_and_packages():
    from backend.summarizer import summarize, section_texts
    from backend.hybrid import build_package
    index, chunks = _index(_book())
    structure = coverage.analyse(index, ['book.pdf'])
    medium = summarize(index, ['book.pdf'], 'medium', True, structure=structure)
    full = summarize(index, ['book.pdf'], 'comprehensive', True, structure=structure)
    assert [c['title'] for c in full['chapters']] == ['Introduction'] + CHAPTERS
    assert len(full['findings']) > len(medium['findings'])
    assert full['overview'] and all(c['keywords'] for c in full['chapters'][1:])
    texts = {c.text for c in chunks}
    for finding in full['findings']:
        assert any(ref['quote'] in text for ref in finding['references'] for text in texts)
        assert 'Axon' not in finding['text']

    sections = section_texts(index, structure, ['book.pdf'])
    single = build_package(full, sections, ['book.pdf'], 'compact', 'single', ['Notes', 'Glossary'])
    assert len(single['prompts']) == 1 and single['prompts'][0]['characters'] <= 32000
    prompt = single['prompts'][0]['text']
    assert all(f'BÖLÜM {n}: {title}' in prompt for n, title in enumerate(CHAPTERS, start=2))
    assert 'Axon' not in prompt and '[Sayfa' in prompt

    package = build_package(full, sections, ['book.pdf'], 'compact', 'sections')
    assert package['prompts'][-1]['title'].startswith('Son adım')
    body = '\n'.join(p['text'] for p in package['prompts'][:-1])
    for topic in TOPICS:  # Every chapter's full text reaches some prompt.
        assert f'about {topic} shows' in body
    assert 'Axon' not in body


def test_bookmark_subsections_formula_lines_and_exercises():
    from backend.summarizer import summarize
    document = fitz.open()
    toc, page_number = [], 0
    for chapter, topic in zip(CHAPTERS[:3], TOPICS):
        toc.append([1, chapter, page_number + 1])
        for sub, name in enumerate(('Basics', 'Methods', 'Exercises')):
            title = f'{topic.title()} {name}' if name != 'Exercises' else 'Exercises'
            toc.append([2, title, page_number + 1])
            body = (f'{sub + 1}.{sub + 1} {title}\nP(B | A) = P(A, B)\n' + _body(topic, page_number)
                    if name != 'Exercises' else f'{sub + 1}.{sub + 1} {title}\n'
                    + f'Repeat the {topic} study with doubled groups and report what changes in the results. ' * 4)
            document.new_page().insert_textbox(fitz.Rect(50, 50, 550, 780), body, fontsize=10)
            page_number += 1
    document.set_toc(toc)
    path = document.tobytes()
    index, _ = _index(path)
    from pathlib import Path
    import tempfile
    with tempfile.TemporaryDirectory() as folder:
        file = Path(folder) / 'book.pdf'
        file.write_bytes(path)
        outline = coverage.pdf_outline(file)
    structure = coverage.analyse(index, ['book.pdf'], {'book.pdf': outline})
    result = summarize(index, ['book.pdf'], 'comprehensive', True, structure=structure)
    titles = {sub['title'] for chapter in result['chapters'] for sub in chapter['subsections']}
    assert titles and titles <= {f'{topic.title()} {name}' for topic in TOPICS[:3] for name in ('Basics', 'Methods')}
    assert not any('doubled' in f['text'] or 'P(B' in f['text'] for f in result['findings'])
