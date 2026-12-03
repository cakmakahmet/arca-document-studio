"""Exercise the Windows onedir package over HTTP with a minimal target PATH."""
from pathlib import Path
import ctypes
from ctypes import wintypes
from io import BytesIO
import json
import os
import re
import subprocess
import sys
import time
import uuid

import httpx
from docx import Document

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from backend.tests.test_ocr import scanned_pdf


def tray_windows():
    user32 = ctypes.windll.user32
    windows = []
    callback_type = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    @callback_type
    def callback(hwnd, _):
        name = ctypes.create_unicode_buffer(256)
        user32.GetClassNameW(hwnd, name, 256)
        if name.value.startswith('ARCA Document Studio') and name.value.endswith('SystemTrayIcon'):
            windows.append(hwnd)
        return True
    user32.EnumWindows(callback, 0)
    return set(windows)


def main():
    exe = Path(sys.argv[1]).resolve() if len(sys.argv) > 1 else ROOT / 'dist/ARCA_Document_Studio/ARCA_Document_Studio.exe'
    sandbox = ROOT / 'build' / ('smoke-' + uuid.uuid4().hex[:8])
    sandbox.mkdir()
    env = os.environ.copy()
    env.update(LOCALAPPDATA=str(sandbox), TEMP=str(sandbox), TMP=str(sandbox),
               PATH=os.path.join(os.environ['SystemRoot'], 'System32'),
               TESSDATA_PREFIX=str(sandbox / 'not-installed'))
    prior_windows = tray_windows()
    process = subprocess.Popen([str(exe)], cwd=sandbox, env=env,
                               creationflags=subprocess.CREATE_NO_WINDOW)
    log = sandbox / 'ARCA/DocumentStudio-NoLLM/app.log'
    report = {'exe': str(exe), 'log': str(log)}
    try:
        for _ in range(180):
            content = log.read_text(encoding='utf-8') if log.exists() else ''
            match = re.search(r'Local service ready: (http://127\.0\.0\.1:\d+/)', content)
            if match:
                break
            if process.poll() is not None:
                raise RuntimeError('EXE exited before readiness: ' + content)
            time.sleep(.5)
        else:
            raise RuntimeError('EXE readiness timed out: ' + content)
        url = match[1]
        print('EXE ready:', url, flush=True)
        expected_ocr = exe.parent / '_internal/ocr-assets/runtime/tesseract.exe'
        assert str(expected_ocr) in content, content
        report['bundled_tesseract'] = True
        with httpx.Client(base_url=url, trust_env=False, timeout=120) as client:
            assert client.get('api/health').json()['version'] == '2.0.0'
            index = client.get('/')
            assert index.status_code == 200
            for asset in re.findall(r'(?:src|href)="([^\"]+\.(?:js|css))"', index.text):
                assert client.get(asset).status_code == 200, asset
            assert client.get('assets/arca-logo.png').content == (ROOT / 'frontend/src/assets/arca-logo.png').read_bytes()
            report['web_api_logo'] = True
            document = Document()
            document.add_paragraph('Energy consumption: Turkish document archive.')
            stream = BytesIO(); document.save(stream)
            scan = scanned_pdf()
            (sandbox / 'turkish-english-scan.pdf').write_bytes(scan)
            response = client.post('api/index/jobs', files=[
                ('files', ('scan.pdf', scan, 'application/pdf')),
                ('files', ('report.docx', stream.getvalue(), 'application/vnd.openxmlformats-officedocument.wordprocessingml.document')),
                ('files', ('note.txt', 'Enerji tüketimi 125 kWh.'.encode(), 'text/plain')),
                ('files', ('note.md', '# Energy consumption\n125 kWh'.encode(), 'text/markdown')),
            ])
            assert response.status_code == 202, response.text
            job_id = response.json()['job_id']
            deadline = time.monotonic() + 120
            while True:
                job = client.get('api/jobs/' + job_id).json()
                assert client.get('api/health').status_code == 200
                if job['stage'] == 'completed':
                    indexed = job['result']
                    break
                if job['stage'] in ('failed', 'cancelled') or time.monotonic() > deadline:
                    raise RuntimeError(str(job))
                time.sleep(.2)
            assert len(indexed['documents']) == 4 and not indexed['failed'], indexed
            if (exe.parent / '_internal/embedding-assets').exists():
                assert 'E5 CPU model ready:' in log.read_text(encoding='utf-8')
                assert str(exe.parent / '_internal/embedding-assets') in log.read_text(encoding='utf-8')
                report['bundled_e5'] = True
            assert any('OCR' in warning for warning in indexed['warnings']), indexed
            report['uploads'] = indexed
            result = client.post('api/search', json={'session_id': indexed['session_id'],
                'question': 'enerji tüketimi energy consumption', 'top_k': 20}).json()
            ocr_text = '\n'.join(s['text'] for s in result['sources'] if s['source'] == 'scan.pdf' and s['location'] == 'Sayfa 2')
            assert set('çğıİöşüÇĞIÖŞÜ').issubset(set(ocr_text)), ocr_text
            assert 'English document' in ocr_text and '125' in ocr_text, ocr_text
            assert 'scan.pdf | Sayfa 2' in result['prompt'], result
            assert 'Enerji' in result['prompt']
            report['ocr_text'] = ocr_text
            report['search_prompt'] = True
            if '--with-model' in sys.argv:
                started = client.post('api/assistant/jobs', json={
                    'mode': 'general', 'question': 'Yalnızca Merhaba yaz.'})
                assert started.status_code == 202, started.text
                model_job = started.json()['job_id']
                deadline = time.monotonic() + 150
                while True:
                    model_result = client.get('api/jobs/' + model_job).json()
                    if model_result['stage'] == 'completed':
                        assert 'merhaba' in model_result['result']['text'].casefold(), model_result
                        report['bundled_llm'] = model_result['performance']
                        break
                    if model_result['stage'] in ('failed', 'cancelled') or time.monotonic() > deadline:
                        client.delete('api/jobs/' + model_job)
                        raise RuntimeError('Packaged local model check failed: ' + str(model_result))
                    time.sleep(.5)
            # The default packaging smoke verifies OCR and retrieval. Real LLM
            # quality/performance is covered by build/smoke_llm.py; opt into
            # the slower packaged path explicitly when needed.
            if '--with-llm' in sys.argv:
                summary_request = {'session_id':indexed['session_id'], 'documents':['scan.pdf','report.docx'], 'length':'short'}
                summary = client.post('api/summary', json=summary_request)
                assert summary.status_code == 200, summary.text
                assert {item['source'] for item in summary.json()['findings']} == {'scan.pdf','report.docx'}
                generated = client.post('api/reports', json={**summary_request, 'template':'technical'})
                assert generated.status_code == 200, generated.text
                edited = generated.json()
                edited['title'] = 'Türkçe düzenlenen rapor'
                for format in ('html','pdf'):
                    exported = client.post('api/reports/export/' + format, json=edited)
                    assert exported.status_code == 200, exported.content[:200]
                    (sandbox / ('report.' + format)).write_bytes(exported.content)
                import fitz
                with fitz.open(sandbox / 'report.pdf') as pdf:
                    assert 'Türkçe düzenlenen rapor' in ''.join(page.get_text() for page in pdf)
                assert 'Türkçe düzenlenen rapor' in (sandbox / 'report.html').read_text(encoding='utf-8')
                report['summary_report_pdf_html'] = True
            assert client.get('api/sessions/latest').json()['session_id'] == indexed['session_id']
            assert client.delete('api/sessions/' + indexed['session_id']).status_code == 200
        report['browser_request_logged'] = 'Browser open requested: True' in log.read_text(encoding='utf-8')
    finally:
        windows = tray_windows() - prior_windows
        ctypes.windll.user32.PostMessageW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
        if windows:
            # The same WM_STOP used by pystray.Icon.stop; exercises launcher finally.
            # pystray creates both a tray and a menu HWND with the same class;
            # only the tray HWND dispatches WM_STOP. Notify both new windows.
            for hwnd in windows:
                ctypes.windll.user32.PostMessageW(hwnd, 0x400 + 10, 0, 0)
        try:
            process.wait(timeout=15)
        except subprocess.TimeoutExpired:
            process.kill()
            raise RuntimeError('EXE did not exit through tray stop message')
        report['exit_code'] = process.returncode
        report['server_stopped'] = 'API thread alive: False' in log.read_text(encoding='utf-8') if log.exists() else False
        (sandbox / 'result.json').write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding='utf-8')
        print('Smoke report:', sandbox / 'result.json', flush=True)
    assert report['exit_code'] == 0 and report['server_stopped'], report
    print('EXE smoke checks passed.', flush=True)


if __name__ == '__main__':
    main()
