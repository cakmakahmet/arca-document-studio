"""Copy already downloaded E5 assets for offline Windows packaging."""
import hashlib
import json
import os
from pathlib import Path
import shutil

ROOT = Path(__file__).resolve().parents[1]
source = Path(os.environ.get('ARCA_E5_DIR', str(Path(os.environ['LOCALAPPDATA']) / 'ARCA-Document-Studio/embeddings/multilingual-e5-small/onnx')))
target = ROOT / 'embedding-assets'
target.mkdir(exist_ok=True)
for name in ('model.onnx', 'tokenizer.json', 'config.json', 'tokenizer_config.json', 'special_tokens_map.json'):
    shutil.copy2(source / name, target / name)
shutil.copy2(source.parent / 'README.md', target / 'MODEL_CARD.md')
manifest = {}
for path in target.iterdir():
    if path.is_file() and path.name != 'manifest.json':
        with path.open('rb') as stream:
            manifest[path.name] = hashlib.file_digest(stream, 'sha256').hexdigest()
(target / 'manifest.json').write_text(json.dumps(manifest, indent=2), encoding='utf-8')
print('Prepared local E5 assets:', target, '; SHA256:', manifest['model.onnx'])
