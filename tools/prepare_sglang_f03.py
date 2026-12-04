import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess


ROOT = Path(__file__).resolve().parents[1]
PATCHES = ROOT / 'patches/sglang/0.5.23'
TARGET = Path('python/sglang/srt/multimodal/processors/minimax_m3_vl.py')
MAX_SOURCE_BYTES = 1024 * 1024


def sha256(raw):
    return hashlib.sha256(raw).hexdigest()


def prepare(source_file, output):
    output = output.absolute()
    if output.exists() or output.is_symlink():
        raise ValueError('Output must not exist; never patch an installed source tree')
    resolved = output.resolve()
    if ROOT == resolved or ROOT in resolved.parents:
        raise ValueError('Build output must be outside the adapter source repository')
    if not output.parent.is_dir():
        raise ValueError('Output parent must already exist')
    manifest = json.loads((PATCHES / 'manifest.json').read_text())
    if source_file.stat().st_size > MAX_SOURCE_BYTES:
        raise ValueError('Source file exceeds size limit')
    with source_file.open('rb') as stream:
        raw = stream.read(MAX_SOURCE_BYTES + 1)
    if len(raw) > MAX_SOURCE_BYTES or sha256(raw) != manifest['source']['sha256']:
        raise ValueError('Only the pinned unmodified v0.5.23 processor is accepted')
    if manifest['source']['path'] != TARGET.as_posix():
        raise ValueError('Unexpected processor source path')
    item = manifest['patch']
    patch_name = Path(item['file'])
    if patch_name.name != str(patch_name) or patch_name.name in ('', '.', '..'):
        raise ValueError('Unexpected patch path')
    patch_path = PATCHES / patch_name
    if patch_path.stat().st_size > MAX_SOURCE_BYTES or sha256(patch_path.read_bytes()) != item['sha256']:
        raise ValueError('Patch checksum mismatch')
    output.mkdir()
    target = output / TARGET
    target.parent.mkdir(parents=True)
    target.write_bytes(raw)
    environment = {key: value for key, value in os.environ.items() if not key.startswith('GIT_')}
    environment['GIT_CEILING_DIRECTORIES'] = str(output.parent.resolve())
    environment['GIT_CONFIG_NOSYSTEM'] = '1'
    environment['GIT_CONFIG_GLOBAL'] = os.devnull
    for check in (True, False):
        command = ['git', 'apply', '--whitespace=error']
        if check:
            command.append('--check')
        subprocess.run(command + [str(patch_path.resolve())], cwd=str(output), env=environment,
            check=True, timeout=30)
    candidate = target.read_bytes()
    if sha256(candidate) != item['after_sha256']:
        raise ValueError('Patched processor checksum mismatch')
    compile(candidate, TARGET.as_posix(), 'exec')
    record = dict(component=manifest['component'], version=manifest['version'],
        source_commit=manifest['source']['commit'], source_sha256=sha256(raw),
        patch_sha256=item['sha256'], candidate_sha256=sha256(candidate),
        source_prepared=True, full_source_tree=False, module_imported=False,
        installed=False, services_changed=False)
    (output / 'hcu-sglang-f03-preparation.json').write_text(json.dumps(record, indent=2) + '\n')
    return record


def main():
    parser = argparse.ArgumentParser(description='Prepare one pinned F03 processor candidate; no download/import/install/start.')
    parser.add_argument('--source-file', required=True, type=Path)
    parser.add_argument('--output', required=True, type=Path)
    args = parser.parse_args()
    print(json.dumps(prepare(args.source_file, args.output), indent=2))


if __name__ == '__main__':
    main()
