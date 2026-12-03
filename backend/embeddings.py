"""Optional offline E5 embeddings. No model downloads or remote inference."""
from functools import lru_cache
import hashlib
import logging
import os
from pathlib import Path
from threading import RLock

import numpy as np
from .resources import resource_path

_lock = RLock()


def model_directory():
    configured = os.environ.get('ARCA_E5_DIR')
    if configured:
        return Path(configured)
    bundled = resource_path('embedding-assets')
    if bundled.is_dir():
        return bundled
    return Path(os.environ.get('LOCALAPPDATA', Path.home())) / 'ARCA-Document-Studio/embeddings/multilingual-e5-small/onnx'


@lru_cache(maxsize=1)
def engine():
    import onnxruntime as ort
    from tokenizers import Tokenizer
    directory = model_directory()
    model, tokenizer_path = directory / 'model.onnx', directory / 'tokenizer.json'
    digest = hashlib.sha256(b'e5-mean-l2-prefix-512-v1')
    for path in (model, tokenizer_path):
        with path.open('rb') as stream:
            digest.update(hashlib.file_digest(stream, 'sha256').digest())
    tokenizer = Tokenizer.from_file(str(tokenizer_path))
    tokenizer.enable_truncation(max_length=512)
    tokenizer.enable_padding(pad_id=tokenizer.token_to_id('<pad>'), pad_token='<pad>')
    options = ort.SessionOptions()
    options.intra_op_num_threads = min(4, max(1, (os.cpu_count() or 2) // 2))
    options.inter_op_num_threads = 1
    options.execution_mode = ort.ExecutionMode.ORT_SEQUENTIAL
    options.add_session_config_entry('session.intra_op.allow_spinning', '0')
    session = ort.InferenceSession(str(model), sess_options=options, providers=['CPUExecutionProvider'])
    logging.getLogger(__name__).info('E5 CPU model ready: %s; identity %s', directory, digest.hexdigest())
    return session, tokenizer, digest.hexdigest()


def encode(texts, kind='passage'):
    if kind not in ('query', 'passage'):
        raise ValueError('Invalid E5 input kind')
    with _lock:
        session, tokenizer, _ = engine()
        encoded = tokenizer.encode_batch([kind + ': ' + text for text in texts])
        inputs = {'input_ids': np.asarray([item.ids for item in encoded], dtype=np.int64),
                  'attention_mask': np.asarray([item.attention_mask for item in encoded], dtype=np.int64),
                  'token_type_ids': np.asarray([item.type_ids for item in encoded], dtype=np.int64)}
        hidden = session.run(None, {i.name: inputs[i.name] for i in session.get_inputs()})[0]
        mask = inputs['attention_mask'][..., None].astype(np.float32)
        pooled = (hidden * mask).sum(axis=1) / np.maximum(mask.sum(axis=1), 1)
        pooled /= np.maximum(np.linalg.norm(pooled, axis=1, keepdims=True), 1e-12)
        return pooled.astype(np.float32)


def passages(chunks, cancelled=lambda: False):
    """Persist per-content vectors so adding a document reuses previous work."""
    from . import storage
    try:
        with _lock:
            _, _, identity = engine()
        vectors = []
        pending, positions, keys = [], [], []
        def flush():
            if pending:
                values = encode(pending)
                storage.save_embeddings(identity, zip(keys, values))
                for position, value in zip(positions, values):
                    vectors[position] = value
                pending.clear(); positions.clear(); keys.clear()
        for chunk in chunks:
            if cancelled():
                from .rag_core import ProcessingCancelled
                raise ProcessingCancelled()
            key = hashlib.sha256(chunk.text.encode('utf-8')).hexdigest()
            vector = storage.load_embedding(identity, key)
            vectors.append(vector)
            if vector is None:
                pending.append(chunk.text); positions.append(len(vectors) - 1); keys.append(key)
                if len(pending) == 4:
                    flush()
        flush()
        return np.asarray(vectors, dtype=np.float32), identity
    except Exception as exc:
        from .rag_core import ProcessingCancelled
        if isinstance(exc, ProcessingCancelled):
            raise
        logging.getLogger(__name__).warning('E5 unavailable; lexical search remains active', exc_info=True)
        return None, None
