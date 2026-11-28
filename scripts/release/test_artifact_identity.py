import importlib.util
import copy
import io
import os
from pathlib import Path
import subprocess
import tempfile
import tarfile
import unittest
from unittest.mock import patch

MODULE = Path(__file__).with_name('build_image.py')
spec = importlib.util.spec_from_file_location('artifact_builder', MODULE)
builder = importlib.util.module_from_spec(spec)
spec.loader.exec_module(builder)
health_spec = importlib.util.spec_from_file_location('runtime_health', MODULE.parents[1] / 'foundry' / 'verify_container_health.py')
runtime_health = importlib.util.module_from_spec(health_spec)
health_spec.loader.exec_module(runtime_health)


class ArtifactIdentityTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        (self.root / 'VERSION').write_text('0.0.3-rc.1\n')
        (self.root / 'Containerfile').write_text('ARG GO_BUILDER_IMAGE=golang:1.27.1-bookworm@sha256:' + 'a' * 64 + '\n')
        self.git('init', '-q')
        self.commit()

    def git(self, *args):
        return subprocess.check_output(['git', *args], cwd=self.root, text=True, stderr=subprocess.DEVNULL).strip()

    def commit(self):
        self.git('add', '.')
        self.git('-c', 'user.name=Test', '-c', 'user.email=test@example.invalid', 'commit', '-qm', 'synthetic fixture')

    def test_identity_uses_full_source_and_pinned_builder(self):
        result = builder.metadata(self.root)
        self.assertEqual(result['source_revision'], self.git('rev-parse', 'HEAD'))
        self.assertEqual(result['version'], '0.0.3-rc.1')
        self.assertTrue(result['builder'].endswith('@sha256:' + 'a' * 64))

    def test_dirty_source_and_floating_builder_are_rejected(self):
        (self.root / 'VERSION').write_text('0.0.4\n')
        with self.assertRaisesRegex(ValueError, 'clean checkout'):
            builder.metadata(self.root)
        (self.root / 'Containerfile').write_text('ARG GO_BUILDER_IMAGE=golang:1.27.1-bookworm\n')
        self.commit()
        with self.assertRaisesRegex(ValueError, 'digest-pinned'):
            builder.metadata(self.root)

    def test_invalid_version_is_rejected(self):
        (self.root / 'VERSION').write_text('release candidate\n')
        self.commit()
        with self.assertRaisesRegex(ValueError, 'VERSION'):
            builder.metadata(self.root)

    def test_ignored_source_is_excluded_from_frozen_context(self):
        original, archive = builder.frozen_source(self.root)
        (self.root / '.git' / 'info' / 'exclude').write_text('extra.go\n')
        (self.root / 'extra.go').write_text('package main // unreviewed\n')
        self.assertEqual(self.git('status', '--porcelain'), '')
        observed, second = builder.frozen_source(self.root)
        self.assertEqual(original, observed)
        self.assertEqual(archive, second)
        with tarfile.open(fileobj=io.BytesIO(second)) as context:
            self.assertNotIn('extra.go', context.getnames())

    def test_global_ignores_and_committed_export_attributes_cannot_change_context(self):
        (self.root / '.gitattributes').write_text('VERSION export-ignore\nContainerfile export-subst\n')
        self.commit()
        original, archive = builder.frozen_source(self.root)
        ignore = self.root.parent / ('ignore-' + self.root.name)
        self.addCleanup(lambda: ignore.unlink(missing_ok=True))
        ignore.write_text('extra.go\n')
        self.git('config', 'core.excludesFile', str(ignore))
        (self.root / 'extra.go').write_text('package main\n')
        self.assertEqual(builder.frozen_source(self.root), (original, archive))
        with tarfile.open(fileobj=io.BytesIO(archive)) as context:
            self.assertIn('VERSION', context.getnames())
            self.assertEqual(context.extractfile('VERSION').read(), b'0.0.3-rc.1\n')

    def test_working_tree_change_after_capture_cannot_enter_build_input(self):
        original, archive = builder.frozen_source(self.root)
        (self.root / 'VERSION').write_text('9.9.9\n')
        (self.root / 'Containerfile').write_text('FROM unreviewed\n')
        with tarfile.open(fileobj=io.BytesIO(archive)) as context:
            self.assertEqual(context.extractfile('VERSION').read(), b'0.0.3-rc.1\n')
            self.assertTrue(context.extractfile('Containerfile').read().startswith(b'ARG GO_BUILDER_IMAGE=golang:'))
        self.assertEqual(original['source_tree'], self.git('rev-parse', 'HEAD^{tree}'))

    def test_replace_objects_cannot_rewrite_selected_source(self):
        original, archive = builder.frozen_source(self.root)
        previous = self.git('rev-parse', 'HEAD:VERSION')
        replacement = subprocess.check_output(['git', 'hash-object', '-w', '--stdin'],
            cwd=self.root, input=b'9.9.9\n').decode().strip()
        self.git('replace', previous, replacement)
        self.assertEqual(builder.frozen_source(self.root), (original, archive))

    def test_symlink_build_input_is_refused(self):
        (self.root / 'outside.go').symlink_to('/tmp/unreviewed.go')
        self.commit()
        with self.assertRaisesRegex(ValueError, 'unsupported Git build-context'):
            builder.frozen_source(self.root)

    def test_image_platform_entrypoint_and_healthcheck_are_enforced(self):
        identity = builder.metadata(self.root)
        labels = {'org.opencontainers.image.' + k: identity[v] for k, v in
                  [('version', 'version'), ('revision', 'source_revision'), ('source', 'source')]}
        image = {'Id': 'sha256:' + 'f' * 64, 'Os': 'linux', 'Architecture': 'amd64',
                 'Config': {'Labels': labels, 'Entrypoint': ['/bce'],
                 'Healthcheck': {'Test': ['CMD', '/bce', '-healthcheck'], 'Interval': 30,
                                 'Timeout': 3, 'Retries': 3}}}
        self.assertEqual(builder.verify_image(image, identity, 'linux/amd64')['platform'], 'linux/amd64')
        for mutate in (lambda i: i.update(Architecture='arm64'),
                       lambda i: i['Config'].update(Entrypoint=['/bce', '--unexpected']),
                       lambda i: i['Config']['Healthcheck'].update(Test=['NONE']),
                       lambda i: i['Config']['Healthcheck'].update(Timeout=0)):
            altered = copy.deepcopy(image)
            mutate(altered)
            with self.assertRaises(ValueError):
                builder.verify_image(altered, identity, 'linux/amd64')

    def test_http_200_cannot_mask_unhealthy_or_missing_docker_health(self):
        observation = {'running': True, 'http_status': 200,
                       'healthcheck': {'Test': ['CMD', '/bce', '-healthcheck']},
                       'health': {'Status': 'healthy', 'Log': []}}
        self.assertEqual(runtime_health.health_state(observation), 'healthy')
        for status in ('unhealthy', 'unknown', None):
            observation['health']['Status'] = status
            with self.assertRaises(ValueError):
                runtime_health.health_state(observation)
        observation['health']['Status'] = 'healthy'
        observation['running'] = False
        with self.assertRaises(ValueError):
            runtime_health.health_state(observation)

    def test_starting_has_bounded_wait_and_retains_health_evidence(self):
        observation = {'running': True, 'healthcheck': {'Test': ['CMD', '/bce', '-healthcheck']},
                       'health': {'Status': 'starting', 'Log': [{'ExitCode': 1, 'Output': 'fixture'}]}}
        evidence = self.root / 'health.json'
        with patch.object(runtime_health.subprocess, 'check_output', return_value=__import__('json').dumps(observation).encode()):
            with self.assertRaisesRegex(ValueError, 'deadline'):
                runtime_health.wait_for_health('fixture', evidence, seconds=0)
        self.assertIn('fixture', evidence.read_text())


if __name__ == '__main__':
    unittest.main()
