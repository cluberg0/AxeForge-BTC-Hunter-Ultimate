import copy
import importlib.util
import json
from pathlib import Path
import stat
import tempfile
import unittest
from unittest.mock import patch
import zipfile

spec = importlib.util.spec_from_file_location('publisher', Path(__file__).with_name('publish_verified.py'))
publisher = importlib.util.module_from_spec(spec)
spec.loader.exec_module(publisher)


class PublishVerificationTests(unittest.TestCase):
    def test_firmware_input_changes_and_image_tampering_are_rejected(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            ota, source = root / 'ota', root / 'source'
            ota.mkdir()
            source.mkdir()
            sha = 'a' * 40
            name = 'axeforge-gamma601-1.4.10-PROD-aaaaaaa.bin'
            image = ota / name
            image.write_bytes(b'app')
            checksum = publisher.digest(image)
            (ota / 'SHA256SUMS.txt').write_text(checksum + '  ' + name + '\n')
            manifest = {'commit': sha, 'version': '1.4.10-PROD-aaaaaaa', 'artifact': name,
                        'inputs': {'source': 'changed'}, 'sha256': checksum, 'imageSize': 3}
            (ota / 'build-manifest.json').write_text(json.dumps(manifest))
            with self.assertRaisesRegex(ValueError, 'Current firmware inputs differ'):
                publisher.validate_bundle(ota, source, sha, {'source': 'verified'})
            manifest['inputs'] = {'source': 'verified'}
            manifest['sha256'] = '0' * 64
            (ota / 'build-manifest.json').write_text(json.dumps(manifest))
            with self.assertRaisesRegex(ValueError, 'Manifest image mismatch'):
                publisher.validate_bundle(ota, source, sha, {'source': 'verified'})

    def test_trusted_run_and_all_production_gates(self):
        run = {'status': 'completed', 'conclusion': 'success', 'head_sha': 'a' * 40,
               'head_repository': {'full_name': 'owner/repo'}, 'event': 'push',
               'head_branch': publisher.BRANCH, 'path': publisher.WORKFLOW, 'workflow_id': 42}
        jobs = [{'steps': [{'name': name, 'conclusion': 'success'} for name in publisher.GATES]}]
        publisher.validate_run(run, jobs, 'owner/repo', 'a' * 40, 42)
        for key, value in [('event', 'pull_request'), ('head_sha', 'b' * 40), ('conclusion', 'failure'),
                           ('head_branch', 'main'), ('path', 'other.yml'), ('workflow_id', 43),
                           ('head_repository', {'full_name': 'attacker/fork'})]:
            changed = copy.deepcopy(run)
            changed[key] = value
            with self.assertRaises(ValueError):
                publisher.validate_run(changed, jobs, 'owner/repo', 'a' * 40, 42)
        with self.assertRaises(ValueError):
            publisher.validate_run(run, [], 'owner/repo', 'a' * 40, 42)

    def test_artifact_identity_expiration_and_duplicates(self):
        rows = [{'name': f'Gamma601-Production-{kind}-' + 'a' * 40, 'expired': False}
                for kind in ('OTA', 'Source')]
        self.assertEqual(len(publisher.select_artifacts(rows, 'a' * 40)), 2)
        for invalid in [rows[:1], rows + [rows[0]], [dict(rows[0], expired=True), rows[1]]]:
            with self.assertRaises(ValueError):
                publisher.select_artifacts(invalid, 'a' * 40)

    def test_archive_traversal_and_symlinks(self):
        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary) / 'test.zip'
            for name in ('../escape', '/absolute', 'folder\\escape'):
                with zipfile.ZipFile(path, 'w') as archive:
                    archive.writestr(name, 'bad')
                with zipfile.ZipFile(path) as archive, self.assertRaises(ValueError):
                    publisher.safe_members(archive)
            member = zipfile.ZipInfo('link')
            member.external_attr = (stat.S_IFLNK | 0o777) << 16
            with zipfile.ZipFile(path, 'w') as archive:
                archive.writestr(member, 'outside')
            with zipfile.ZipFile(path) as archive, self.assertRaises(ValueError):
                publisher.safe_members(archive)

    def test_uploaded_digests_sizes_and_exact_asset_set(self):
        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary) / 'firmware.bin'
            path.write_bytes(b'verified payload')
            asset = {'name': path.name, 'state': 'uploaded', 'size': path.stat().st_size,
                     'digest': 'sha256:' + publisher.digest(path)}
            publisher.validate_assets([asset], [path])
            for change in ({'digest': 'sha256:' + '0' * 64}, {'size': 1}, {'state': 'new'}):
                with self.assertRaises(ValueError):
                    publisher.validate_assets([dict(asset, **change)], [path])
            with self.assertRaises(ValueError):
                publisher.validate_assets([], [path])

    def test_existing_tag_must_resolve_to_source_commit(self):
        with patch.object(publisher, 'api', return_value={'object': {'type': 'commit', 'sha': 'b' * 40}}):
            with self.assertRaises(ValueError):
                publisher.verify_tag('owner/repo', 'tag', 'a' * 40)
        responses = [{'object': {'type': 'tag', 'sha': 'c' * 40}},
                     {'object': {'type': 'commit', 'sha': 'a' * 40}}]
        with patch.object(publisher, 'api', side_effect=responses):
            self.assertTrue(publisher.verify_tag('owner/repo', 'tag', 'a' * 40))


if __name__ == '__main__':
    unittest.main()
