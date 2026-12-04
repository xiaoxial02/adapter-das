import ast
import itertools
import json
from pathlib import Path
import subprocess

import pytest

from tools import prepare_sglang_f03 as subject


FIXTURE = subject.ROOT / 'tests/fixtures/sglang_v0_5_23_minimax_resize.py.txt'


def candidate_text(source):
    return source.replace(
        '    # rounded down to factor), else enlarge a short side below MIN_SHORT_SIDE;\n'
        '    # the cap wins when an extreme aspect ratio cannot satisfy both.\n',
        '    # rounded down to factor), else enlarge a short side below MIN_SHORT_SIDE.\n'
    ).replace('beta = min(MIN_SHORT_SIDE / min(height, width), cap / max(height, width))',
        'beta = MIN_SHORT_SIDE / min(height, width)')


def function(source):
    namespace = {}
    exec(compile(source, '<resize-fixture>', 'exec'), namespace)
    return namespace['_compute_aligned_size']


@pytest.fixture
def pinned_fixture(tmp_path, monkeypatch):
    patches = tmp_path / 'patches'
    patches.mkdir()
    manifest = json.loads((subject.PATCHES / 'manifest.json').read_text())
    name = manifest['patch']['file']
    (patches / name).write_bytes((subject.PATCHES / name).read_bytes())
    raw = FIXTURE.read_bytes()
    manifest['source']['sha256'] = subject.sha256(raw)
    manifest['patch']['after_sha256'] = subject.sha256(candidate_text(raw.decode()).encode())
    (patches / 'manifest.json').write_text(json.dumps(manifest))
    source = tmp_path / 'processor.py'
    source.write_bytes(raw)
    monkeypatch.setattr(subject, 'PATCHES', patches)
    return source, patches, tmp_path / 'output'


def test_manifest_pins_community_baseline_and_original_patch():
    manifest = json.loads((subject.PATCHES / 'manifest.json').read_text())
    assert manifest['component'] == 'sglang-minimax-f03'
    assert manifest['version'] == '0.5.23'
    assert manifest['source']['commit'] == '297e54fd105e974cdf401e5b4d20253a22c16f90'
    assert manifest['source']['sha256'] == '0e0fd8c23ceeae79c7feee8a944cb6b382aaf6bc7a63af96879d87d0f82fa952'
    assert manifest['source']['path'] == subject.TARGET.as_posix()
    assert manifest['patch']['after_sha256'] == '0341bbaacc6cb74c8bff396ab6a4d041b81640503206d8a26ea2da18dd0d769a'
    patch = subject.PATCHES / manifest['patch']['file']
    assert manifest['patch']['sha256'] == subject.sha256(patch.read_bytes()) == 'a3bb78ed1771ccf00418baa94c6ce4b856d0540339b8b04681c22ca8500b09dc'
    result = subprocess.run(['git', 'apply', '--numstat', str(patch)],
        capture_output=True, text=True, check=True, timeout=10)
    assert result.stdout.strip() == '2\t3\t' + subject.TARGET.as_posix()


def test_independent_candidate_does_not_modify_input(pinned_fixture):
    source, patches, output = pinned_fixture
    before = source.read_bytes()
    record = subject.prepare(source, output)
    assert source.read_bytes() == before
    assert (output / subject.TARGET).read_text() == candidate_text(before.decode())
    assert record['source_prepared'] is True
    for key in ('full_source_tree', 'module_imported', 'installed', 'services_changed'):
        assert record[key] is False
    assert json.loads((output / 'hcu-sglang-f03-preparation.json').read_text()) == record
    assert {path.relative_to(output).as_posix() for path in output.rglob('*') if path.is_file()} == {
        subject.TARGET.as_posix(), 'hcu-sglang-f03-preparation.json'}


@pytest.mark.parametrize('kind', ['source', 'patch', 'oversized', 'patch_path', 'source_path'])
def test_invalid_input_rejected_before_output(pinned_fixture, kind):
    source, patches, output = pinned_fixture
    manifest = json.loads((patches / 'manifest.json').read_text())
    if kind == 'source':
        source.write_bytes(source.read_bytes() + b'\n')
    elif kind == 'patch':
        (patches / manifest['patch']['file']).write_bytes(b'changed patch')
    elif kind == 'oversized':
        source.write_bytes(b'x' * (subject.MAX_SOURCE_BYTES + 1))
    elif kind == 'patch_path':
        manifest['patch']['file'] = '../outside.patch'
    else:
        manifest['source']['path'] = '../outside.py'
    (patches / 'manifest.json').write_text(json.dumps(manifest))
    with pytest.raises(ValueError):
        subject.prepare(source, output)
    assert not output.exists()


def test_existing_output_never_overwritten(pinned_fixture):
    source, patches, output = pinned_fixture
    output.mkdir()
    marker = output / 'marker'
    marker.write_text('keep')
    with pytest.raises(ValueError, match='must not exist'):
        subject.prepare(source, output)
    assert marker.read_text() == 'keep'


def test_symlink_output_rejected(pinned_fixture):
    source, patches, output = pinned_fixture
    output.symlink_to(output.parent / 'nonexistent', target_is_directory=True)
    with pytest.raises(ValueError, match='must not exist'):
        subject.prepare(source, output)
    assert output.is_symlink()


def test_repository_output_rejected(pinned_fixture):
    source, patches, output = pinned_fixture
    with pytest.raises(ValueError, match='outside the adapter'):
        subject.prepare(source, subject.ROOT / 'f03-forbidden-output')


def test_missing_parent_rejected(pinned_fixture):
    source, patches, output = pinned_fixture
    with pytest.raises(ValueError, match='parent must already exist'):
        subject.prepare(source, output / 'child')


def test_wrong_after_checksum_retains_failed_candidate(pinned_fixture):
    source, patches, output = pinned_fixture
    manifest = json.loads((patches / 'manifest.json').read_text())
    manifest['patch']['after_sha256'] = '0' * 64
    (patches / 'manifest.json').write_text(json.dumps(manifest))
    with pytest.raises(ValueError, match='Patched processor checksum'):
        subject.prepare(source, output)
    assert (output / subject.TARGET).is_file()
    assert not (output / 'hcu-sglang-f03-preparation.json').exists()


def test_git_environment_is_isolated(pinned_fixture, monkeypatch):
    source, patches, output = pinned_fixture
    monkeypatch.setenv('GIT_DIR', str(output.parent / 'hostile-git-dir'))
    monkeypatch.setenv('GIT_WORK_TREE', str(output.parent / 'hostile-tree'))
    monkeypatch.setenv('GIT_CONFIG_COUNT', '1')
    monkeypatch.setenv('GIT_CONFIG_KEY_0', 'apply.whitespace')
    monkeypatch.setenv('GIT_CONFIG_VALUE_0', 'fix')
    assert subject.prepare(source, output)['source_prepared'] is True


def test_failed_git_apply_retains_input_without_success_record(pinned_fixture):
    source, patches, output = pinned_fixture
    source.write_text(source.read_text().replace('ratio = max(height, width)', 'ratio = 1 + max(height, width)'))
    manifest = json.loads((patches / 'manifest.json').read_text())
    manifest['source']['sha256'] = subject.sha256(source.read_bytes())
    (patches / 'manifest.json').write_text(json.dumps(manifest))
    with pytest.raises(subprocess.CalledProcessError):
        subject.prepare(source, output)
    assert (output / subject.TARGET).read_bytes() == source.read_bytes()
    assert not (output / 'hcu-sglang-f03-preparation.json').exists()


def test_git_timeout_is_propagated_without_success_record(pinned_fixture, monkeypatch):
    source, patches, output = pinned_fixture

    def timed_out(command, **kwargs):
        assert kwargs['timeout'] == 30
        raise subprocess.TimeoutExpired(command, kwargs['timeout'])

    monkeypatch.setattr(subject.subprocess, 'run', timed_out)
    with pytest.raises(subprocess.TimeoutExpired):
        subject.prepare(source, output)
    assert (output / subject.TARGET).read_bytes() == source.read_bytes()
    assert not (output / 'hcu-sglang-f03-preparation.json').exists()


def test_reapplication_rejected_before_second_output(pinned_fixture):
    source, patches, output = pinned_fixture
    subject.prepare(source, output)
    second = output.parent / 'second'
    with pytest.raises(ValueError, match='pinned unmodified'):
        subject.prepare(output / subject.TARGET, second)
    assert not second.exists()


def test_only_beta_expression_changes_in_ast():
    original = FIXTURE.read_text()
    old = ast.parse(original)
    new = ast.parse(candidate_text(original))
    old_function = next(node for node in old.body if isinstance(node, ast.FunctionDef))
    new_function = next(node for node in new.body if isinstance(node, ast.FunctionDef))
    old_function.body[3].orelse[0].body[0].value = ast.parse('MIN_SHORT_SIDE / min(height, width)', mode='eval').body
    assert ast.dump(old_function) == ast.dump(new_function)


def test_short_side_change_and_unchanged_branches():
    original = function(FIXTURE.read_text())
    candidate = function(candidate_text(FIXTURE.read_text()))
    assert original(56, 224, 28, 224) == (56, 224)
    assert candidate(56, 224, 28, 224) == (112, 448)
    assert candidate(224, 56, 28, 224) == (448, 112)
    assert original(56, 448, 28, 224) == candidate(56, 448, 28, 224) == (28, 224)
    assert original(112, 224, 28, 224) == candidate(112, 224, 28, 224) == (112, 224)
    assert candidate(112, 400, 28, 230) == (56, 224)


def test_1536_resize_projections():
    candidate = function(candidate_text(FIXTURE.read_text()))
    dimensions = (16, 56, 112, 224, 672, 1024, 2016, 3584)
    caps = (112, 224, 336, 448, 672, 896, 1120, 1344, 1792, 2016, 2688, 3584)
    count = 0
    for height, width, factor, cap in itertools.product(dimensions, dimensions, (14, 28), caps):
        count += 1
        if max(height, width) / min(height, width) > 200:
            with pytest.raises(ValueError, match='aspect ratio'):
                candidate(height, width, factor, cap)
            continue
        scale = cap / max(height, width) if max(height, width) > cap else max(1, 112 / min(height, width))
        expected = tuple(max(factor, round(side * scale / factor) * factor) for side in (height, width))
        actual = candidate(height, width, factor, cap)
        assert actual == expected
        assert all(side >= factor and side % factor == 0 for side in actual)
        assert candidate(width, height, factor, cap) == actual[::-1]
    assert count == 1536
