"""Short real-model retrieval comparison in an isolated, temporary archive."""
import ctypes
from ctypes import wintypes
import json
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import time
from unittest.mock import patch
import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from backend import embeddings, storage
from backend.rag_core import Chunk, RetrievalIndex


def ram():
    class Counters(ctypes.Structure):
        _fields_ = [('cb', wintypes.DWORD), ('PageFaultCount', wintypes.DWORD),
                    *[(name, ctypes.c_size_t) for name in ('PeakWorkingSetSize','WorkingSetSize','QuotaPeakPagedPoolUsage','QuotaPagedPoolUsage','QuotaPeakNonPagedPoolUsage','QuotaNonPagedPoolUsage','PagefileUsage','PeakPagefileUsage')]]
    result = Counters(); result.cb = ctypes.sizeof(result)
    kernel = ctypes.windll.kernel32
    kernel.GetCurrentProcess.restype = wintypes.HANDLE
    ctypes.windll.psapi.GetProcessMemoryInfo.argtypes = [wintypes.HANDLE, ctypes.c_void_p, wintypes.DWORD]
    ctypes.windll.psapi.GetProcessMemoryInfo(kernel.GetCurrentProcess(), ctypes.byref(result), result.cb)
    return round(result.WorkingSetSize / 1048576, 1)


def main():
    entries = [
        ('energy.pdf', 'Electricity consumption during the monthly audit was 125 kWh. Meter readings are retained for three years.'),
        ('access.pdf', 'Employees receive access permissions based on their job responsibilities. Privileged accounts require approval and quarterly review.'),
        ('backup.pdf', 'Database backups run every night. Restoration tests verify that lost information can be recovered after equipment failure.'),
        ('network.pdf', 'A firewall restricts inbound network traffic. Intrusion detection identifies suspicious connections and alerts the security team.'),
        ('learning.pdf', 'Overfitting occurs when a neural network memorizes training examples and performs poorly on unseen data. Regularization can reduce this problem.'),
        ('convolution.pdf', 'Convolutional networks use filters to extract spatial features from images. Pooling layers reduce spatial dimensions.'),
        ('safety.pdf', 'Workers must wear protective helmets on construction sites. The employer provides safety equipment and training.'),
        ('incident.pdf', 'Security incidents must be reported to the response team within 24 hours. Evidence is preserved before remediation.'),
        ('product.pdf', 'Product ZX-481 requires maintenance every 90 days. Serial numbers must appear on each inspection record.'),
        ('leave.pdf', 'Annual leave requests are submitted to human resources. Managers approve vacation dates according to staffing requirements.'),
        ('finance.pdf', 'Quarterly financial statements include revenue, operating expenses and net profit. The finance director approves the statements.'),
        ('retention.pdf', 'Personal information is deleted when the retention period expires. Legal exceptions must be documented before deletion.'),
    ]
    cases = [('Elektrik tüketimi ne kadar?', 'energy.pdf'), ('Çalışanların erişim yetkileri nasıl belirlenir?', 'access.pdf'),
             ('Veri kaybından sonra yedekler nasıl geri yüklenir?', 'backup.pdf'), ('Şüpheli ağ bağlantıları nasıl tespit edilir?', 'network.pdf'),
             ('Modelin eğitim verisini ezberlemesi nasıl azaltılır?', 'learning.pdf'), ('Görüntülerden özellik çıkaran filtreler', 'convolution.pdf'),
             ('İşverenin koruyucu ekipman sorumluluğu', 'safety.pdf'), ('Güvenlik olayı bildirim süresi', 'incident.pdf'),
             ('ZX-481 maintenance 90 days', 'product.pdf'), ('125 kWh', 'energy.pdf'),
             ('Yıllık izin onayı', 'leave.pdf'), ('Kişisel verilerin saklama süresi sonunda silinmesi', 'retention.pdf')]
    before = ram(); started = time.perf_counter(); embeddings.engine(); load = time.perf_counter()-started
    chunks = [Chunk(name, 'Sayfa 1', text, 1) for name, text in entries]
    with TemporaryDirectory(prefix='arca-e5-check-') as directory:
        os.environ['ARCA_NO_LLM_DATA_DIR'] = directory
        started = time.perf_counter(); index = RetrievalIndex(chunks); indexing = time.perf_counter()-started
        assert index.semantic_matrix is not None
        assert np.allclose(np.linalg.norm(index.semantic_matrix, axis=1), 1, atol=1e-5)
        # Padding must not change the pooled embedding.
        alone = embeddings.encode(['enerji tüketimi'], 'query')[0]
        padded = embeddings.encode(['enerji tüketimi', 'long English text ' * 100], 'query')[0]
        assert np.dot(alone, padded) > .9999
        with patch.object(embeddings, 'encode', side_effect=AssertionError('unexpected passage recomputation')):
            cached, _ = embeddings.passages(chunks)
        assert np.allclose(cached, index.semantic_matrix)
        keys = []
        for chunk in chunks:
            key = storage.document_key(chunk.source, chunk.text)
            storage.save_document(key, chunk.source, len(chunk.text), [chunk], [])
            keys.append(key)
        storage.save_index('check', keys, index, {})
        restored = storage.load_index('check', keys)
        assert np.allclose(restored.semantic_matrix, index.semantic_matrix)
        rows = []
        for query, expected in cases:
            matrix = index.semantic_matrix
            index.semantic_matrix = None
            lexical = index.search(query, 5)
            index.semantic_matrix = matrix
            started = time.perf_counter(); hybrid = index.search(query, 5); elapsed = time.perf_counter()-started
            semantic_scores = matrix @ embeddings.encode([query], 'query')[0]
            semantic = [chunks[i].source for i in np.argsort(-semantic_scores)[:5]]
            rows.append({'query': query, 'expected': expected, 'lexical': [r.chunk.source for r in lexical],
                         'semantic': semantic, 'hybrid': [r.chunk.source for r in hybrid], 'ms': round(elapsed*1000, 1),
                         'max_cosine': round(float(semantic_scores.max()), 4)})
            assert all(r.chunk.location == 'Sayfa 1' for r in hybrid)
        with patch.object(embeddings, 'encode', side_effect=RuntimeError('model unavailable')):
            assert index.search('125 kWh', 5)[0].chunk.source == 'energy.pdf'
        result = {'load_seconds': round(load,3), 'index_seconds': round(indexing,3), 'ram_before_mb': before, 'ram_after_mb': ram(),
                  'rows': rows, 'top1': {mode:sum(bool(r[mode]) and r[mode][0]==r['expected'] for r in rows) for mode in ('lexical','semantic','hybrid')},
                  'top5': {mode:sum(r['expected'] in r[mode] for r in rows) for mode in ('lexical','semantic','hybrid')}}
        (ROOT/'build/hybrid-check-result.json').write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8')
        print(json.dumps({k:v for k,v in result.items() if k!='rows'},indent=2))
        assert result['top1']['hybrid'] > result['top1']['lexical'], result
        del restored
        import gc
        gc.collect()


if __name__ == '__main__':
    main()
