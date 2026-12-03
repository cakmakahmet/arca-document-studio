"""BUILD ONLY: download pinned public assets; never accepts or uploads documents."""
from pathlib import Path
import argparse
import json
import os
import re
import shutil
import sys
import urllib.request
import zipfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from backend.llm import verify_assets, digest, MODEL_REPO, MODEL_FILE, MODEL_REVISION, MODEL_SHA256


def fetch(url, target, expected=None):
    target.parent.mkdir(parents=True, exist_ok=True)
    if expected and target.is_file() and digest(target) == expected:
        return
    temporary = target.with_suffix(target.suffix + '.download')
    request = urllib.request.Request(url, headers={'User-Agent': 'ARCA-build'})
    try:
        with urllib.request.urlopen(request, timeout=120) as response, temporary.open('wb') as out:
            shutil.copyfileobj(response, out, 1024 * 1024)
        if expected and digest(temporary) != expected:
            raise ValueError('Publisher SHA256 mismatch: ' + target.name)
        temporary.replace(target)
    finally:
        temporary.unlink(missing_ok=True)


def metadata(url):
    with urllib.request.urlopen(urllib.request.Request(url, headers={'User-Agent': 'ARCA-build'}), timeout=60) as response:
        return json.load(response)


def bundle_msvc(runtime):
    """App-local Microsoft C++ runtime; no installer is required on the employee PC."""
    if os.name != 'nt':
        raise ValueError('Windows CPU distribution preparation requires a Windows build machine')
    import pefile  # Already provided by the existing PyInstaller build environment.
    pending = set()
    for path in [*runtime.glob('*.dll'), *runtime.glob('*.exe')]:
        with pefile.PE(str(path), fast_load=True) as binary:
            binary.parse_data_directories(directories=[pefile.DIRECTORY_ENTRY['IMAGE_DIRECTORY_ENTRY_IMPORT']])
            for entry in getattr(binary, 'DIRECTORY_ENTRY_IMPORT', []):
                name = entry.dll.decode('ascii').lower()
                if re.fullmatch(r'(?:msvcp|vcruntime)140(?:_\w+)?\.dll', name):
                    pending.add(name)
    system = Path(os.environ.get('ARCA_MSVC_REDIST_DIR', str(Path(os.environ.get('SystemRoot', 'C:/Windows')) / 'System32')))
    copied = []
    while pending:
        name = pending.pop()
        if name in copied:
            continue
        source = system / name
        if not source.is_file():
            raise ValueError('Build machine Microsoft C++ runtime is missing: ' + name + '; configure ARCA_MSVC_REDIST_DIR')
        shutil.copyfile(source, runtime / name)
        copied.append(name)
        with pefile.PE(str(source), fast_load=True) as binary:
            binary.parse_data_directories(directories=[pefile.DIRECTORY_ENTRY['IMAGE_DIRECTORY_ENTRY_IMPORT']])
            for entry in getattr(binary, 'DIRECTORY_ENTRY_IMPORT', []):
                dependency = entry.dll.decode('ascii').lower()
                if re.fullmatch(r'(?:msvcp|vcruntime)140(?:_\w+)?\.dll', dependency) and dependency not in copied:
                    pending.add(dependency)
    return copied


def prepare(local_model=None, runtime_archive=None, offline=False):
    root = ROOT / 'llm-assets'
    if (root / 'manifest.json').is_file():
        verify_assets(root)
        print('Verified existing official Qwen3 4B/llama.cpp assets.')
        return
    lock_path = ROOT / 'build/llm-assets.lock.json'
    if lock_path.is_file():
        lock = json.loads(lock_path.read_text(encoding='utf-8'))
    else:
        if offline:
            raise ValueError('Offline preparation requires build/llm-assets.lock.json')
        # Releases/revisions pinned here; full immutable SHAs and publisher digests saved before downloading.
        repo, revision = MODEL_REPO, MODEL_REVISION
        model = metadata(f'https://huggingface.co/api/models/{repo}/revision/{revision}?blobs=true')
        filename = MODEL_FILE
        file = next(f for f in model['siblings'] if f['rfilename'] == filename)
        if file['lfs']['sha256'] != MODEL_SHA256:
            raise ValueError('Official pinned model digest mismatch')
        release = metadata('https://api.github.com/repos/ggml-org/llama.cpp/releases/tags/b11430')
        reference = metadata('https://api.github.com/repos/ggml-org/llama.cpp/git/ref/tags/b11430')['object']
        if reference['type'] == 'tag':
            reference = metadata(f"https://api.github.com/repos/ggml-org/llama.cpp/git/tags/{reference['sha']}")['object']
        if reference['type'] != 'commit':
            raise ValueError('llama.cpp tag did not resolve to an immutable commit')
        engine_commit = reference['sha']
        archive = next(a for a in release['assets'] if a['name'].endswith('win-cpu-x64.zip'))
        if not archive.get('digest', '').startswith('sha256:'):
            raise ValueError('llama.cpp publisher digest is missing; refusing unverified download.')
        upstream = model
        if upstream.get('cardData', {}).get('license') != 'apache-2.0':
            raise ValueError('Upstream Qwen license is not Apache-2.0.')
        lock = {'model': {'repo': repo, 'revision': model['sha'], 'filename': filename,
                         'sha256': file['lfs']['sha256'], 'size': file['size'], 'license': 'Apache-2.0',
                         'license_url': f"https://huggingface.co/Qwen/Qwen3-4B-GGUF/resolve/{upstream['sha']}/LICENSE"},
                'engine': {'release': release['tag_name'], 'commit': engine_commit,
                           'url': archive['browser_download_url'], 'sha256': archive['digest'].split(':')[1],
                           'license': 'MIT', 'license_url': f"https://raw.githubusercontent.com/ggml-org/llama.cpp/{engine_commit}/LICENSE"}}
        lock_path.write_text(json.dumps(lock, indent=2), encoding='utf-8')
    model, engine = lock['model'], lock['engine']
    if model['repo'] != MODEL_REPO or model['filename'] != MODEL_FILE or model['revision'] != MODEL_REVISION or model['sha256'] != MODEL_SHA256:
        raise ValueError('Asset lock must identify official Qwen3 4B Q4_K_M')
    target_model = root / 'model.gguf'
    if local_model is not None:
        local_model = Path(local_model).resolve()
        if not local_model.is_file() or digest(local_model) != model['sha256']:
            raise ValueError('Local model file missing or SHA256 mismatch')
        validate_gguf(local_model)
        root.mkdir(parents=True, exist_ok=True)
        if local_model != target_model.resolve() and (not target_model.is_file() or digest(target_model) != model['sha256']):
            shutil.copyfile(local_model, target_model)
        print('Verified local GGUF; no model download.')
    elif target_model.is_file():
        # Never silently replace/re-download a manually supplied model.
        if digest(target_model) != model['sha256']:
            raise ValueError('Packaged local model SHA256 mismatch')
        print('Verified packaged local GGUF; no model download.')
    elif offline:
        raise ValueError('Offline preparation requires the verified local model')
    else:
        fetch(f"https://huggingface.co/{model['repo']}/resolve/{model['revision']}/{model['filename']}", target_model, model['sha256'])
    archive_path = ROOT / 'build/llama-cpu.zip'
    if runtime_archive is not None:
        runtime_archive = Path(runtime_archive).resolve()
        if not runtime_archive.is_file() or digest(runtime_archive) != engine['sha256']:
            raise ValueError('Local llama.cpp CPU ZIP missing or publisher SHA256 mismatch')
        if runtime_archive != archive_path.resolve():
            shutil.copyfile(runtime_archive, archive_path)
    elif offline:
        if not archive_path.is_file() or digest(archive_path) != engine['sha256']:
            raise ValueError('Verified llama.cpp CPU ZIP is missing; provide --runtime-archive')
    else:
        fetch(engine['url'], archive_path, engine['sha256'])
    runtime = root / 'runtime'
    runtime.mkdir(parents=True, exist_ok=True)
    (root / 'licenses').mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(archive_path) as archive:
        for info in archive.infolist():
            path = Path(info.filename)
            if path.suffix.lower() == '.dll' or path.name == 'llama-server.exe':
                with archive.open(info) as src, (runtime / path.name).open('wb') as dst:
                    shutil.copyfileobj(src, dst)
            elif 'license' in path.name.lower() and not info.is_dir():
                with archive.open(info) as src, (root / 'licenses' / path.name).open('wb') as dst:
                    shutil.copyfileobj(src, dst)
    for item, name in ((model, 'Qwen-LICENSE'), (engine, 'llama-LICENSE')):
        target = root / 'licenses' / name
        if not target.is_file():
            if offline:
                raise ValueError('Offline preparation requires the complete license file: ' + name)
            fetch(item['license_url'], target)
    if 'Apache License' not in (root / 'licenses/Qwen-LICENSE').read_text(encoding='utf-8') or 'Permission is hereby granted' not in (root / 'licenses/llama-LICENSE').read_text(encoding='utf-8'):
        raise ValueError('License texts could not be validated.')
    msvc_files = bundle_msvc(runtime)
    (root / 'licenses/MSVC-runtime-NOTICE.txt').write_text(
        'Microsoft Visual C++ Runtime — app-local runtime components.\n'
        'Copyright Microsoft Corporation. Redistribution is governed by the Microsoft Visual C++ runtime license.\n'
        'https://learn.microsoft.com/cpp/windows/redistributing-visual-cpp-files\n'
        'Files: ' + ', '.join(msvc_files) + '\n', encoding='utf-8')
    # Validate GGUF metadata, not just its filename.
    validate_gguf(root / 'model.gguf')
    files = {p.relative_to(root).as_posix(): digest(p) for p in root.rglob('*') if p.is_file() and p.name != 'manifest.json'}
    manifest = {**lock, 'files': files, 'msvc_runtime': msvc_files, 'total_bytes': sum(p.stat().st_size for p in root.rglob('*') if p.is_file())}
    (root / 'manifest.json').write_text(json.dumps(manifest, indent=2), encoding='utf-8')
    verify_assets(root)
    print(json.dumps({'assets_bytes': manifest['total_bytes'], 'model_bytes': (root / 'model.gguf').stat().st_size, 'engine': engine['release']}))


def validate_gguf(path):
    import struct
    with path.open('rb') as stream:
        def read(fmt):
            return struct.unpack('<' + fmt, stream.read(struct.calcsize('<' + fmt)))[0]
        def string():
            length = read('Q')
            if length > 4_000_000:
                raise ValueError('Invalid GGUF string length')
            return stream.read(length).decode('utf-8')
        def value(kind):
            if kind == 8:
                return string()
            if kind == 9:
                element, count = read('I'), read('Q')
                if count > 1_000_000:
                    raise ValueError('Invalid GGUF array length')
                for _ in range(count):
                    value(element)
                return None
            return read({0:'B', 1:'b', 2:'H', 3:'h', 4:'I', 5:'i', 6:'f', 7:'?', 10:'Q', 11:'q', 12:'d'}[kind])
        if stream.read(4) != b'GGUF' or read('I') != 3:
            raise ValueError('Expected GGUF v3')
        read('Q')
        count = read('Q')
        fields = {}
        for _ in range(count):
            key = string()
            fields[key] = value(read('I'))
        if fields.get('general.architecture') != 'qwen3' or fields.get('general.file_type') != 15 or fields.get('qwen3.block_count') != 36 or fields.get('qwen3.embedding_length') != 2560:
            raise ValueError('Expected Qwen3 4B Q4_K_M metadata')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description='Build-time local Qwen3 4B asset preparation')
    parser.add_argument('--model', type=Path, help='Existing official GGUF; will never re-download it')
    parser.add_argument('--runtime-archive', type=Path, help='Existing official Windows CPU ZIP')
    parser.add_argument('--offline', action='store_true', help='Disallow all build-time network access')
    args = parser.parse_args()
    try:
        prepare(args.model, args.runtime_archive, args.offline)
    except Exception as exc:
        raise SystemExit('Local LLM packaging failed: ' + str(exc))
