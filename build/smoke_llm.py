"""Build-machine real-model check. Synthetic documents only; output stays local."""
from pathlib import Path
from types import SimpleNamespace
import json
import os
import sys
import time

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from backend.llm import llm, verify_assets, MODEL_REPO
from backend.rag_core import Chunk, RetrievalIndex
from backend.summarizer import summarize
from backend.assistant import answer
from backend.api import AssistantRequest, IndexedSession
from backend.reports import create_report, render_pdf


def main():
    verify_assets()
    output = ROOT / 'build/local-ai-verification'
    output.mkdir(parents=True, exist_ok=True)
    os.environ['ARCA_DATA_DIR'] = str(output / 'synthetic-cache')
    texts = [Chunk('Turkce-Prosedur.pdf', 'Sayfa 1',
        'MADDE 7 — Bilgi güvenliği eğitimi\nBu prosedür çalışanların bilgi güvenliği sorumluluklarını tanımlar. '
        'İşveren, yeni çalışanlara işe giriş tarihinden itibaren 30 gün içinde bilgi güvenliği eğitimi sağlar. '
        'Eğitim kayıtları bilgi güvenliği birimince 2 yıl saklanır. '
        'İstisna: Geçici görevle gelen çalışanlar erişim verilmeden önce eğitilir.', 1),
        Chunk('English-Security.pdf', 'Sayfa 3',
        'Security Procedure\nThe IT team must review access permissions every 90 days. '
        'When an employee leaves, their access must be revoked within 24 hours. '
        'Exception: An approved legal hold preserves the records but does not preserve active access.', 1)]
    llm.reset_metrics()
    started = time.monotonic()
    results = {}
    try:
        index = RetrievalIndex(texts)
        summary = summarize(index, [c.source for c in texts], length='medium')
        summary['warnings'] = []
        results['summary_seconds'] = time.monotonic() - started
        results['summary'] = summary
        selected = IndexedSession(index, [{'name': c.source} for c in texts], [], [])
        results['rag'] = answer(AssistantRequest(documents=[texts[0].source], question='İşverenin eğitim sorumluluğu ve süreleri nelerdir?'), selected, lambda *a: None, lambda: False)
        results['general'] = answer(AssistantRequest(mode='general', question='Toplantı notları için kısa bir şablon ve bir yazım promptu hazırla.'), None, lambda *a: None, lambda: False)
        report = create_report('technical', summary, [c.source for c in texts], [], 'Bilgi güvenliği sorumlulukları')
        (output / 'real-model-report.pdf').write_bytes(render_pdf(report))
        results.update(model=MODEL_REPO, context=llm.context, threads=llm.threads,
                       performance=llm.metrics, total_seconds=time.monotonic() - started,
                       requires_manual_quality_review=True)
        (output / 'real-model-results.json').write_text(json.dumps(results, ensure_ascii=False, indent=2), encoding='utf-8')
        print(json.dumps({'summary_seconds': results['summary_seconds'], 'performance': llm.metrics, 'result': str(output)}, ensure_ascii=False))
    finally:
        llm.stop()


if __name__ == '__main__':
    main()
