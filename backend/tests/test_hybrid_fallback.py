from unittest.mock import patch
from backend.rag_core import Chunk, RetrievalIndex


def test_missing_model_and_failed_query_keep_lexical_search():
    chunks = [Chunk('energy.pdf', 'Sayfa 2', 'Energy consumption is 125 kWh.', 1),
              Chunk('other.pdf', 'Sayfa 1', 'Access permissions require approval.', 1)]
    with patch('backend.embeddings.passages', return_value=(None, None)):
        index = RetrievalIndex(chunks)
    assert index.search('125 kWh')[0].chunk == chunks[0]
    import numpy as np
    index.semantic_matrix = np.zeros((2, 384), dtype=np.float32)
    index.semantic_identity = 'test'
    with patch('backend.embeddings.engine', side_effect=RuntimeError('unavailable')):
        assert index.search('125 kWh')[0].chunk == chunks[0]
        assert all(r.chunk.source == 'other.pdf' for r in index.search('approval', sources=['other.pdf']))
