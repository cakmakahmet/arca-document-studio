"""Focused v2 regressions, isolated from real user indexes."""
from threading import Event
import time
from unittest.mock import patch

import fitz
import numpy as np
import pytest
from fastapi.testclient import TestClient
from backend import api, storage
from backend.rag_core import Chunk, RetrievalIndex, extract_chunks
from backend.summarizer import summarize
from backend.reports import Report, ReportSection, ReportItem, render_html, render_pdf


@pytest.fixture(autouse=True)
def isolated_cache(tmp_path, monkeypatch):
    monkeypatch.setenv('ARCA_NO_LLM_DATA_DIR', str(tmp_path / 'cache'))
    api._sessions.clear()
    yield
    api._sessions.clear()


def upload(client):
    response = client.post('/api/index', files=[('files', ('ornek.txt', 'Şirket enerji tüketimi 125 kWh olarak ölçülmüştür. Türkçe belge arşivi düzenli tutulmaktadır.'.encode(), 'text/plain'))])
    assert response.status_code == 200, response.text
    return response.json()


def test_persistent_index_reuse_and_search():
    client = TestClient(api.app)
    first = upload(client)
    index = api._sessions[first['session_id']].index
    assert isinstance(index.chunks, storage.DiskChunks)
    assert isinstance(index.word_matrix.data, np.memmap)
    api._sessions.clear()
    with patch.object(api, 'RetrievalIndex', side_effect=AssertionError('unexpected rebuild')), patch.object(api, 'extract_chunks', side_effect=AssertionError('unexpected extraction')):
        restored = client.get('/api/sessions/latest').json()
        assert restored['session_id'] == first['session_id']
        second = upload(client)
        assert second['cached'] is True
    answer = client.post('/api/search', json={'session_id':first['session_id'],'question':'enerji tüketimi'}).json()
    assert '125' in answer['prompt'] and 'Satır 1' in answer['sources'][0]['location']


def test_background_job_cancellation_and_queued_upload():
    client = TestClient(api.app)
    started, release = Event(), Event()
    original = api.extract_chunks
    def delayed(*args):
        started.set()
        assert release.wait(10)
        return original(*args)
    with patch.object(api, 'extract_chunks', side_effect=delayed):
        response = client.post('/api/index/jobs', files=[('files',('job.txt',b'Background processing document contents.','text/plain'))])
        assert response.status_code == 202
        job_id = response.json()['job_id']
        try:
            assert started.wait(5)
            assert client.get('/api/health').status_code == 200
            second = client.post('/api/index/jobs', files=[('files',('other.txt',b'test','text/plain'))])
            assert second.status_code == 202
            second_id = second.json()['job_id']
            assert client.get('/api/jobs/' + second_id).json()['stage'] == 'queued'
            assert client.get('/api/sessions/latest').status_code == 200
            assert client.delete('/api/jobs/' + second_id).status_code == 200
            assert client.delete('/api/jobs/' + job_id).status_code == 200
        finally:
            release.set()
        api._jobs[job_id]['future'].result(timeout=10)
        assert client.get('/api/jobs/' + job_id).json()['stage'] == 'cancelled'
        assert client.get('/api/jobs/' + second_id).json()['stage'] == 'cancelled'
        from pathlib import Path
        assert not Path(api._jobs[job_id]['temp'].name).exists()
        assert not api._sessions


def test_interrupted_job_is_reported_after_restart(monkeypatch):
    storage.save_job_status({'id': 'stale-job', 'kind': 'index', 'stage': 'queued'})
    with storage.connect() as db:
        db.execute('UPDATE jobs SET owner_pid=? WHERE id=?', (9999999, 'stale-job'))
        db.commit()
    assert storage.load_job_status('stale-job')['stage'] == 'failed'
    assert 'yeniden yükleyin' in storage.load_job_status('stale-job')['error']


def test_upload_limits_without_allocating_large_files(monkeypatch):
    client = TestClient(api.app)
    monkeypatch.setattr(api, 'MAX_FILE_BYTES', 100)
    monkeypatch.setattr(api, 'MAX_TOTAL_BYTES', 150)
    assert client.post('/api/index', files=[('files',('a.txt',b'a'*101,'text/plain'))]).status_code == 413
    assert client.post('/api/index', files=[('files',(f'{i}.txt',b'a'*80,'text/plain')) for i in range(2)]).status_code == 413
    assert client.post('/api/index', files=[('files',(f'{i}.txt',b'a','text/plain')) for i in range(21)]).status_code == 400
    assert client.post('/api/index', files=[('files',('bad.pdf',b'not pdf','application/pdf'))]).status_code == 422
    assert api.HEAVY.acquire(blocking=False)
    api.HEAVY.release()


def test_multidocument_summary_lengths_and_real_locations():
    topics = ['Enerji tüketimi yıllık sayaçlarla ölçülmektedir.', 'Çalışan güvenliği için ekipmanlar denetlenmektedir.', 'Satış gelirleri çeyrek dönem sonunda raporlanmaktadır.', 'Yazılım sunucuları günlük yedeklenmektedir.', 'Üretim kapasitesi fabrika kayıtlarında izlenmektedir.', 'Müşteri talepleri destek ekibine iletilmektedir.', 'Karbon emisyonları çevre raporunda açıklanmaktadır.', 'Stok miktarları depoda düzenli sayılmaktadır.']
    chunks = [Chunk(source, f'Sayfa {i+1}', f'{topic} İnceleme numarası {i+1}, kayıt kodu {source}{i}.', i+1) for source in ['bir.pdf','iki.pdf'] for i, topic in enumerate(topics * 6)]
    index = RetrievalIndex(chunks)
    sizes = []
    for length in ['short','medium','detailed']:
        result = summarize(index, ['bir.pdf','iki.pdf'], length, True)
        sizes.append(sum(len(f['text'].split()) for f in result['findings']))
        assert {ref['source'] for i in result['findings'] for ref in i['references']} == {'bir.pdf','iki.pdf'}
        assert result['processed_chunks'] == len(chunks) == result['total_chunks']
        assert len(result['sections']) == 2
        for item in result['findings']:
            for ref in item['references']:
                assert any(c.source == ref['source'] and c.location == ref['location'] and ref['quote'] in c.text for c in chunks)
    # Repeated input should not be padded merely to reach a longer target.
    assert sizes[0] <= sizes[1] <= sizes[2], sizes


def test_report_edited_html_pdf_turkish_and_pagination(tmp_path):
    text = 'Türkçe: ç ğ ı İ ö ş ü Ç Ğ I Ö Ş Ü. Kullanıcı tarafından düzenlenmiş değerlendirme.'
    report = Report(title='İş Raporu', date='2026-10-12', documents=['Türkçe.pdf'], sections=[ReportSection(title='Bulgular', items=[ReportItem(text=text + ' ' + str(i), original='Eski kaynak cümlesi', origin='source',source='Türkçe.pdf',location=f'Sayfa {i+1}') for i in range(70)]), ReportSection(title='Kullanıcı',items=[ReportItem(text='<script>alert(1)</script> & açıklama')])])
    html = render_html(report)
    assert 'data:image/png;base64,' in html
    assert '<script>' not in html and '&lt;script&gt;' in html
    assert 'Kullanıcı tarafından düzenlenmiş kaynak metni' in html
    data = render_pdf(report)
    (tmp_path / 'rapor.pdf').write_bytes(data)
    with fitz.open(stream=data,filetype='pdf') as doc:
        assert len(doc) > 1
        extracted = '\n'.join(page.get_text() for page in doc)
        assert set('çğıİöşüÇĞIÖŞÜ').issubset(set(extracted)), extracted[:1000]
        assert 'Eski kaynak cümlesi' not in extracted
        assert 'düzenlenmiş değerlendirme' in extracted
        assert f'{len(doc)} / {len(doc)}' in doc[-1].get_text()
        assert all(not page.get_text('blocks') or max(b[3] for b in page.get_text('blocks')) < 842 for page in doc)


def test_summary_report_api_and_native_pdf_no_ocr():
    client = TestClient(api.app)
    with fitz.open() as doc:
        page = doc.new_page()
        page.insert_font(fontname='turkish',fontfile='C:/Windows/Fonts/arial.ttf')
        page.insert_text((50,80),'Türkçe işletme raporu: enerji tüketimi ölçüldü. Şirket arşivi güncellendi.',fontname='turkish')
        data = doc.tobytes()
    with patch('backend.ocr.extract_page_text',side_effect=AssertionError('native page ran OCR')):
        response = client.post('/api/index',files=[('files',('Türkçe.pdf',data,'application/pdf'))])
        assert response.status_code == 200, response.text
    request = {'session_id':response.json()['session_id'],'documents':['Türkçe.pdf'],'length':'short'}
    summary = client.post('/api/summary',json=request)
    assert summary.status_code == 200, summary.text
    assert summary.json()['findings'][0]['location'] == 'Sayfa 1'
    for template in ['executive','technical','decision']:
        report = client.post('/api/reports',json={**request,'template':template})
        assert report.status_code == 200, report.text
        edited = report.json()
        edited['title'] = 'Düzenlenen rapor'
        for format in ['html','pdf']:
            output = client.post('/api/reports/export/' + format,json=edited)
            assert output.status_code == 200, output.text[:200] if format=='html' else output.content[:50]
