#!/usr/bin/env python3
"""Publish only source-matched artifacts from a successful trusted build."""
import hashlib
import importlib.util
import json
import os
from pathlib import Path, PurePosixPath
import re
import shutil
import stat
import subprocess
import tempfile
import zipfile

ROOT = Path(__file__).resolve().parents[2]
WORKFLOW = '.github/workflows/single-tuner-v2.yml'
BRANCH = 'fix/nvs-fastsearch-1105'
GATES = {
    'Prepare exact production sources and run sanitizer regressions',
    'Audit real generators and embedded production JavaScript',
    'Test Chromium and WebKit with production HTML',
    'Build and verify ESP32-S3 Gamma OTA with ESP-IDF 5.3.2',
    'Analyze target configuration and verify artifact again',
}


def require(condition, message):
    if not condition:
        raise ValueError(message)


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def api(route, payload=None, missing=False):
    arguments = ['gh', 'api', route]
    if payload is not None:
        arguments += ['--method', 'POST' if route.endswith('/releases') else 'PATCH', '--input', '-']
    result = subprocess.run(arguments, input=None if payload is None else json.dumps(payload),
                            text=True, capture_output=True)
    if missing and result.returncode and 'HTTP 404' in result.stderr:
        return None
    if result.returncode:
        raise RuntimeError(result.stderr.strip())
    return json.loads(result.stdout)


def validate_run(run, jobs, repository, sha, workflow_id):
    require(run.get('status') == 'completed' and run.get('conclusion') == 'success', 'Source run did not pass')
    require(run.get('head_sha') == sha, 'Source run commit mismatch')
    require(run.get('head_repository', {}).get('full_name') == repository, 'Source repository mismatch')
    require(run.get('event') in ('push', 'workflow_dispatch'), 'Untrusted source event')
    require(run.get('head_branch') == BRANCH, 'Unexpected source branch')
    require(run.get('path', '').split('@')[0] == WORKFLOW and run.get('workflow_id') == workflow_id,
            'Unexpected source workflow')
    steps = {step['name'] for job in jobs for step in job.get('steps', []) if step.get('conclusion') == 'success'}
    require(GATES <= steps, 'Source run is missing successful production gates')


def select_artifacts(rows, sha):
    selected = []
    for kind in ('OTA', 'Source'):
        name = f'Gamma601-Production-{kind}-{sha}'
        matches = [row for row in rows if row.get('name') == name]
        require(len(matches) == 1 and not matches[0].get('expired', True), 'Missing, duplicate or expired ' + name)
        selected.append(matches[0])
    return selected


def safe_members(archive):
    names = set()
    for member in archive.infolist():
        path = PurePosixPath(member.filename)
        require(not path.is_absolute() and '..' not in path.parts and '\\' not in member.filename,
                'Unsafe archive path')
        require(member.filename not in names, 'Duplicate archive path')
        require(not stat.S_ISLNK(member.external_attr >> 16), 'Archive symlink refused')
        names.add(member.filename)
    require(archive.testzip() is None, 'Archive CRC failed')


def download_artifact(repository, row, destination):
    archive_path = destination.with_suffix('.zip')
    with archive_path.open('wb') as output:
        subprocess.run(['gh', 'api', f'repos/{repository}/actions/artifacts/{int(row["id"])}/zip'],
                       stdout=output, check=True)
    destination.mkdir()
    with zipfile.ZipFile(archive_path) as archive:
        safe_members(archive)
        archive.extractall(destination)


def current_inputs():
    spec = importlib.util.spec_from_file_location('firmware_provenance', ROOT / 'scripts/provenance.py')
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module.source_inputs()


def validate_bundle(ota, source, sha, inputs):
    version = '1.4.10-PROD-' + sha[:7]
    name = 'axeforge-gamma601-' + version + '.bin'
    require({p.name for p in ota.iterdir()} == {name, 'SHA256SUMS.txt', 'build-manifest.json'},
            'Unexpected OTA artifact files')
    manifest = json.loads((ota / 'build-manifest.json').read_text())
    require(manifest.get('commit') == sha and manifest.get('version') == version, 'Manifest identity mismatch')
    require(manifest.get('artifact') == name and manifest.get('inputs') == inputs,
            'Current firmware inputs differ; build again before publishing')
    image = ota / name
    checksum = digest(image)
    require(manifest.get('sha256') == checksum and manifest.get('imageSize') == image.stat().st_size,
            'Manifest image mismatch')
    require((ota / 'SHA256SUMS.txt').read_text().strip() == checksum + '  ' + name, 'SHA256SUMS mismatch')
    # Reuse the trusted pinned image verifier; never execute downloaded sources.
    with zipfile.ZipFile(ROOT / 'AxeForge-ONESEARCH-build.zip') as base:
        verifier = base.read('verify_image.py').decode()
    marker = '1.4.10-hunter-T1000-ONESEARCH'
    require(verifier.count(marker) == 1, 'Unexpected pinned verifier')
    namespace = {'__name__': 'verified_image_import'}
    exec(compile(verifier.replace(marker, version), 'pinned_verify_image.py', 'exec'), namespace)
    image_info = namespace['verify'](image.read_bytes())
    sources = list(source.iterdir())
    require(len(sources) == 1 and sources[0].name == f'axeforge-gamma601-source-{sha[:7]}.zip',
            'Unexpected source artifact files')
    with zipfile.ZipFile(sources[0]) as archive:
        safe_members(archive)
        source_meta = json.loads(archive.read('build-provenance.json'))
        hashes = json.loads(archive.read('source-manifest.json'))
        require(source_meta.get('commit') == sha and source_meta.get('inputs') == inputs, 'Source metadata mismatch')
        require(source_meta.get('prepared') == manifest.get('prepared') and
                hashes == manifest.get('resolvedBuildInputs'), 'Source archive differs from compiled inputs')
        for path, expected_hash in hashes.items():
            if path.startswith('managed_components/'):
                continue  # Locked dependencies are downloaded by ESP-IDF, not bundled.
            member = 'upstream/' + path
            require(member in archive.namelist() and
                    hashlib.sha256(archive.read(member)).hexdigest() == expected_hash,
                    'Compiled source hash mismatch: ' + path)
        for path in ('main/core/turbo.cpp', 'main/core/tuner.cpp', 'main/core/journal.cpp',
                     'main/stratum/pools.cpp', 'main/web/index.html'):
            require('upstream/' + path in archive.namelist(), 'Required production source missing')
    return manifest, image_info, sources[0]


def validate_assets(remote, files):
    expected = {path.name: path for path in files}
    require(len(expected) == len(files), 'Duplicate local asset name')
    require({asset['name'] for asset in remote} == set(expected), 'Release asset set mismatch')
    require(len(remote) == len(expected), 'Duplicate remote asset name')
    for asset in remote:
        path = expected[asset['name']]
        require(asset.get('size') == path.stat().st_size, 'Remote asset size mismatch: ' + path.name)
        require(asset.get('state') == 'uploaded' and asset.get('digest') == 'sha256:' + digest(path),
                'Remote asset digest mismatch: ' + path.name)


def verify_tag(repository, tag, sha):
    reference = api(f'repos/{repository}/git/ref/tags/{tag}', missing=True)
    if reference is None:
        return False
    target = reference['object']
    for _ in range(4):
        if target['type'] == 'commit':
            require(target['sha'] == sha, 'Existing tag points to a different commit')
            return True
        require(target['type'] == 'tag', 'Unexpected tag object')
        target = api(f'repos/{repository}/git/tags/{target["sha"]}')['object']
    raise ValueError('Excessive annotated tag depth')


def main():
    repository, run_id, sha = (os.environ[key] for key in ('GH_REPO', 'PUBLISH_RUN', 'SOURCE_SHA'))
    require(re.fullmatch(r'[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+', repository), 'Invalid repository')
    require(re.fullmatch(r'[0-9]+', run_id) and re.fullmatch(r'[0-9a-f]{40}', sha), 'Invalid run/commit input')
    workflow_id = api(f'repos/{repository}/actions/workflows/single-tuner-v2.yml')['id']
    run = api(f'repos/{repository}/actions/runs/{run_id}')
    jobs = api(f'repos/{repository}/actions/runs/{run_id}/jobs?per_page=100')['jobs']
    validate_run(run, jobs, repository, sha, workflow_id)
    rows = api(f'repos/{repository}/actions/runs/{run_id}/artifacts?per_page=100')['artifacts']
    artifacts = select_artifacts(rows, sha)
    with tempfile.TemporaryDirectory(prefix='verified-release-') as temporary:
        root = Path(temporary)
        ota, source = root / 'ota', root / 'source'
        download_artifact(repository, artifacts[0], ota)
        download_artifact(repository, artifacts[1], source)
        manifest, image_info, source_zip = validate_bundle(ota, source, sha, current_inputs())
        files = list(ota.iterdir()) + [source_zip]
        for name in ('CHANGELOG.md', 'TEST_REPORT.md', 'PROGRESS.md', 'OTA_UPDATE.md', 'HARDWARE_TEST_PLAN.md'):
            destination = root / name
            shutil.copyfile(ROOT / name, destination)
            files.append(destination)
        report = root / 'artifact-verification.json'
        report.write_text(json.dumps({'sourceRun': int(run_id), 'sourceCommit': sha,
                                      'image': image_info, 'sourceArchiveSha256': digest(source_zip),
                                      'currentFirmwareInputsMatch': True, 'physicalTesting': False}, indent=2) + '\n')
        files.append(report)
        tag = 'v' + manifest['version']
        notes = f'''Bitaxe Gamma 601 / ESP32-S3 / один BM1370. Кандидат для пользовательского испытания.

Исходники: `{sha}`. [Успешная сборка](https://github.com/{repository}/actions/runs/{run_id}).
SHA256 BIN: `{manifest['sha256']}`.

FASTSEARCH: guarded recovery, повторная VERIFY сохранённой точки, NVS V5 и потоковый журнал.
Перед публикацией проверены все production gates, ESP image, SHA256, manifest и исходники.

Для OTA загружайте только `.bin` через «Система». Настройки и таблица разделов не стираются.
Физические испытания 24–72 часа, настоящий iPhone и отключение питания на стенде не проводились.
Измерения мощности расчётные; flash-журнал ограничен. Подробности и план испытаний приложены.
'''
        release = api(f'repos/{repository}/releases/tags/{tag}', missing=True)
        if release is None:
            drafts = [row for row in api(f'repos/{repository}/releases?per_page=100') if row.get('tag_name') == tag]
            require(len(drafts) <= 1, 'Duplicate draft releases')
            release = drafts[0] if drafts else None
        tag_exists = verify_tag(repository, tag, sha)
        if release is None:
            release = api(f'repos/{repository}/releases', {'tag_name': tag, 'target_commitish': sha,
                          'name': 'Bitaxe Gamma 601 · ' + manifest['version'], 'body': notes,
                          'draft': True, 'prerelease': True, 'make_latest': 'false'})
        else:
            require(tag_exists or release.get('target_commitish') == sha, 'Existing draft source mismatch')
        release_id = int(release['id'])
        remote = api(f'repos/{repository}/releases/{release_id}/assets?per_page=100')
        by_name = {asset['name']: asset for asset in remote}
        require(len(by_name) == len(remote), 'Duplicate existing release assets')
        expected = {path.name: path for path in files}
        require(set(by_name) <= set(expected), 'Unexpected existing asset; refusing overwrite')
        for name, asset in by_name.items():
            validate_assets([asset], [expected[name]])
        missing = [str(path) for path in files if path.name not in by_name]
        require(release.get('draft') or not missing, 'Published release is incomplete; refusing mutation')
        if missing:
            subprocess.run(['gh', 'release', 'upload', tag, *missing, '--repo', repository], check=True)
        remote = api(f'repos/{repository}/releases/{release_id}/assets?per_page=100')
        validate_assets(remote, files)
        release = api(f'repos/{repository}/releases/{release_id}', {'draft': False, 'prerelease': True,
                      'make_latest': 'false', 'body': notes})
        require(verify_tag(repository, tag, sha), 'Published release tag missing')
        print(json.dumps({'release': release['html_url'], 'sourceCommit': sha,
                          'binSha256': manifest['sha256'], 'assets': len(remote)}))


if __name__ == '__main__':
    main()
