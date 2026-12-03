from io import BytesIO

import fitz
from docx import Document
from fastapi.testclient import TestClient

from backend.api import app

client = TestClient(app)


def make_pdf() -> bytes:
    document = fitz.open()
    document.new_page().insert_text((50, 80), "ARCA finans raporu icin karbon emisyonu 35 ton.")
    return document.tobytes()


def test_api_health():
    response = client.get('/api/health')
    assert response.status_code == 200
    assert response.json()['status'] == 'ok'


def test_upload_search_and_delete():
    payload = [('files', ('ornek.pdf', make_pdf(), 'application/pdf'))]
    response = client.post('/api/index', files=payload)
    assert response.status_code == 200
    data = response.json()
    assert data['chunk_count'] == 1
    assert data['documents'][0]['name'] == 'ornek.pdf'
    session_id = data['session_id']
    result = client.post('/api/search', json={
        'session_id': session_id,
        'question': 'karbon emisyonu ne kadar?',
        'top_k': 8,
        'context_limit': 26000
    })
    assert result.status_code == 200
    answer = result.json()
    assert answer['sources'][0]['source'] == 'ornek.pdf'
    assert answer['sources'][0]['location'] == 'Sayfa 1'
    assert 'ornek.pdf | Sayfa 1' in answer['prompt']
    assert client.delete(f'/api/sessions/{session_id}').status_code == 200
    assert client.post('/api/search', json={'session_id': session_id, 'question': 'karbon'}).status_code == 404


def test_scanned_pdf_has_helpful_error():
    doc = fitz.open()
    doc.new_page()
    response = client.post('/api/index', files=[('files', ('scan.pdf', doc.tobytes(), 'application/pdf'))])
    assert response.status_code == 422
    assert 'OCR' in response.json()['detail']


def test_unsupported_document():
    response = client.post('/api/index', files=[('files', ('not.exe', b'bytes', 'application/octet-stream'))])
    assert response.status_code == 422


def test_rejects_duplicate_names_without_breaking_valid_upload():
    response = client.post('/api/index', files=[
        ('files', ('ornek.pdf', make_pdf(), 'application/pdf')),
        ('files', ('ornek.pdf', make_pdf(), 'application/pdf'))
    ])
    assert response.status_code == 200
    assert len(response.json()['documents']) == 1
    assert len(response.json()['failed']) == 1


def test_rejects_unbounded_topk():
    response = client.post('/api/search', json={
        'session_id': 'unused', 'question': 'deneme', 'top_k': 500,
        'context_limit': 26000
    })
    assert response.status_code == 422


def test_docx_txt_md_turkish_sources():
    document = Document()
    document.add_paragraph("Türkçe arşiv: enerji tüketimi 125 kWh ölçüldü.")
    stream = BytesIO()
    document.save(stream)
    response = client.post('/api/index', files=[
        ('files', ('ölçüm.docx', stream.getvalue(), 'application/vnd.openxmlformats-officedocument.wordprocessingml.document')),
        ('files', ('notlar.txt', 'Şirket enerji tüketimi 125 kWh.'.encode('utf-8'), 'text/plain')),
        ('files', ('rapor.md', '# Enerji\nEnerji tüketimi 125 kWh.'.encode('utf-8'), 'text/markdown')),
    ])
    assert response.status_code == 200
    data = response.json()
    assert len(data['documents']) == 3
    result = client.post('/api/search', json={
        'session_id': data['session_id'], 'question': 'enerji tüketimi', 'top_k': 3,
    }).json()
    assert {source['source'] for source in result['sources']} == {'ölçüm.docx', 'notlar.txt', 'rapor.md'}
    assert all(source['source'] in result['prompt'] and source['location'] in result['prompt'] for source in result['sources'])
    assert 'Türkçe' in result['prompt']
    client.delete('/api/sessions/' + data['session_id'])


def test_unreadable_document_error_keeps_filename():
    response = client.post('/api/index', files=[('files', ('bozuk.pdf', b'not a pdf', 'application/pdf'))])
    assert response.status_code == 422
    assert 'bozuk.pdf' in response.json()['detail']
