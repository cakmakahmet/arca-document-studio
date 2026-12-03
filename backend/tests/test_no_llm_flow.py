"""Small, isolated end-to-end checks of the non-generative document flow."""
import fitz
from fastapi.testclient import TestClient

from backend import api


def _pdf():
    document = fitz.open()
    for text in (
        "Energy consumption was measured at 125 kWh during the audit. The procedure requires a monthly review of electricity records.",
        "The security officer reviews access logs every seven days. Exceptions must be recorded and approved by the manager.",
    ):
        document.new_page().insert_textbox(fitz.Rect(50, 50, 550, 760), text, fontsize=12)
    return document.tobytes()


def test_index_search_summary_report_prompt_and_reopen():
    client = TestClient(api.app)
    uploaded = client.post('/api/index', files=[('files', ('policy.pdf', _pdf(), 'application/pdf'))])
    assert uploaded.status_code == 200, uploaded.text
    session_id = uploaded.json()['session_id']
    assert uploaded.json()['chunk_count'] == 2

    searched = client.post('/api/search', json={'session_id': session_id,
        'question': 'monthly electricity review', 'prepare_prompt': False}).json()
    assert searched['prompt'] == ''
    assert searched['sources'][0]['source'] == 'policy.pdf'
    assert searched['sources'][0]['location'] == 'Sayfa 1'

    api._sessions.clear()
    restored = client.get('/api/sessions/latest')
    assert restored.status_code == 200 and restored.json()['session_id'] == session_id
    summary_request = {'session_id': session_id, 'documents': ['policy.pdf'], 'length': 'medium'}
    first = client.post('/api/summary', json=summary_request)
    assert first.status_code == 200, first.text
    findings = first.json()['findings']
    assert findings and all(f['text'].endswith(('.', '!', '?')) for f in findings)
    assert all(f['location'] in ('Sayfa 1', 'Sayfa 2') for f in findings)
    assert first.json()['processed_chunks'] == 2
    assert client.post('/api/summary', json=summary_request).json()['cached'] is True

    report = client.post('/api/reports', json={**summary_request, 'template': 'executive', 'topic': 'Energy audit'})
    assert report.status_code == 200, report.text
    body = report.json()
    source_texts = [item['text'] for section in body['sections'] for item in section['items']
                    if item['origin'] == 'source']
    assert len(source_texts) == len(set(source_texts))
    assert len(source_texts) == len(findings)
    html = client.post('/api/reports/export/html', json=body)
    pdf = client.post('/api/reports/export/pdf', json=body)
    assert html.status_code == 200 and 'policy.pdf' in html.text
    assert pdf.status_code == 200 and fitz.open(stream=pdf.content, filetype='pdf').page_count >= 1

    selected = searched['sources'][0]
    prompt = client.post('/api/prompts', json={'session_id': session_id,
        'question': 'Prepare a monthly review checklist',
        'sources': [{'source': selected['source'], 'ordinal': selected['ordinal']}]})
    assert prompt.status_code == 200 and 'policy.pdf | Sayfa 1' in prompt.json()['prompt']


def test_turkish_pdf_text_stays_intact():
    from backend.rag_core import extract_chunks, RetrievalIndex
    from backend.summarizer import summarize

    document = fitz.open()
    page = document.new_page()
    page.insert_font(fontname='ArialTR', fontfile='C:/Windows/Fonts/arial.ttf')
    text = ('Çalışanların erişim yetkileri görevlerine göre belirlenir. '
            'İstisnalar birim yöneticisi tarafından yazılı olarak onaylanır. '
            'Enerji tüketimi 125 kWh olarak kaydedilmiştir.')
    page.insert_textbox(fitz.Rect(50, 50, 550, 760), text, fontname='ArialTR', fontsize=12)
    chunks, warnings = extract_chunks('prosedür.pdf', document.tobytes())
    assert not warnings and chunks
    assert 'Çalışanların' in chunks[0].text and '125 kWh' in chunks[0].text
    result = summarize(RetrievalIndex(chunks), ['prosedür.pdf'])
    assert all(item['text'].endswith('.') for item in result['findings'])
    assert any('125 kWh' in item['text'] for item in result['findings'])
