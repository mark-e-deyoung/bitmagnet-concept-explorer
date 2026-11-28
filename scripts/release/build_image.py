"""Build a local qualification image with verified source/version/builder identity.

No push, registry publication or deployment. A failed pinned build is terminal.
"""
import argparse
import hashlib
import io
import json
import os
from pathlib import Path, PurePosixPath
import re
import subprocess
import tarfile

ROOT = Path(__file__).resolve().parents[2]


def frozen_source(root):
    """Export regular blobs from one Git tree, without working-tree/attribute reads.

    Deliberately do not use git archive: export-ignore/export-subst and local
    attributes must not alter the selected source bytes. Symlinks/submodules
    need a separately reviewed export policy and are refused here.
    """
    env = {k: v for k, v in os.environ.items() if not k.startswith('GIT_')}
    env['GIT_NO_LAZY_FETCH'] = '1'
    def git(*args):
        return subprocess.check_output(['git', '--no-replace-objects', *args], cwd=root, env=env)
    revision = git('rev-parse', '--verify', 'HEAD^{commit}').decode().strip()
    if len(revision) not in (40, 64) or not re.fullmatch('[0-9a-f]+', revision):
        raise ValueError('source revision must be a full Git commit identity')
    if git('status', '--porcelain', '--untracked-files=normal'):
        raise ValueError('qualification build requires a clean checkout')
    tree = git('rev-parse', revision + '^{tree}').decode().strip()
    files, manifest = {}, []
    entries = git('ls-tree', '-r', '-z', '--full-tree', tree).split(b'\0')
    for entry in entries:
        if not entry:
            continue
        header, raw_path = entry.split(b'\t', 1)
        mode, kind, oid = header.decode('ascii').split()
        path = raw_path.decode('utf-8')
        parts = PurePosixPath(path).parts
        if (kind != 'blob' or mode not in ('100644', '100755') or
                not parts or path.startswith('/') or '\\' in path or
                any(p in ('.', '..', '.git') for p in parts) or
                any(ord(c) < 32 for c in path)):
            raise ValueError('unsupported Git build-context entry: ' + path)
        raw = git('cat-file', 'blob', oid)
        algorithm = 'sha1' if len(oid) == 40 else 'sha256'
        actual = hashlib.new(algorithm, b'blob ' + str(len(raw)).encode() + b'\0' + raw).hexdigest()
        if actual != oid:
            raise ValueError('Git blob identity mismatch: ' + path)
        files[path] = raw
        manifest.append(dict(path=path, mode=mode, git_blob=oid,
                             sha256=hashlib.sha256(raw).hexdigest()))
    version = files['VERSION'].decode('utf-8').strip()
    if not re.fullmatch(r'[0-9]+\.[0-9]+\.[0-9]+(?:-[A-Za-z0-9.-]+)?', version):
        raise ValueError('VERSION must be a safe release/candidate version')
    containerfile = files['Containerfile'].decode('utf-8')
    match = re.search(r'^ARG GO_BUILDER_IMAGE=(\S+)$', containerfile, re.M)
    if not match or not re.fullmatch(r'golang:[A-Za-z0-9.-]+@sha256:[0-9a-f]{64}', match[1]):
        raise ValueError('builder must be the reviewed digest-pinned official Go image')
    stream = io.BytesIO()
    with tarfile.open(fileobj=stream, mode='w', format=tarfile.PAX_FORMAT) as archive:
        for item in manifest:
            raw = files[item['path']]
            member = tarfile.TarInfo(item['path'])
            member.size, member.mode = len(raw), int(item['mode'], 8) & 0o777
            member.mtime, member.uid, member.gid = 0, 0, 0
            archive.addfile(member, io.BytesIO(raw))
    context = stream.getvalue()
    manifest_bytes = json.dumps(manifest, sort_keys=True, separators=(',', ':')).encode()
    identity = dict(version=version, source_revision=revision, source_tree=tree,
                    builder=match[1], export_policy='exact-regular-git-blobs-v1',
                    context_sha256=hashlib.sha256(context).hexdigest(),
                    manifest_sha256=hashlib.sha256(manifest_bytes).hexdigest(),
                    manifest=manifest,
                    source='https://github.com/mark-e-deyoung/bitmagnet-concept-explorer')
    if 'package-lock.json' in files:
        identity['npm_lock_sha256'] = hashlib.sha256(files['package-lock.json']).hexdigest()
    return identity, context


def metadata(root):
    return frozen_source(root)[0]


def verify_image(image, identity, platform):
    actual_platform = image.get('Os', '') + '/' + image.get('Architecture', '')
    if actual_platform != platform:
        raise ValueError('built image platform differs from requested platform')
    config = image['Config']
    labels = config.get('Labels') or {}
    for key, value in [('version', identity['version']), ('revision', identity['source_revision']), ('source', identity['source'])]:
        if labels.get('org.opencontainers.image.' + key) != value:
            raise ValueError('built OCI ' + key + ' does not match selected source')
    if config.get('Entrypoint') != ['/bce']:
        raise ValueError('built OCI entrypoint differs from /bce')
    health = config.get('Healthcheck') or {}
    if health.get('Test') != ['CMD', '/bce', '-healthcheck']:
        raise ValueError('built OCI healthcheck differs from native BCE probe')
    if any(not isinstance(health.get(k), int) or health[k] <= 0 for k in ('Interval', 'Timeout', 'Retries')):
        raise ValueError('built OCI healthcheck lacks bounded timing/retries')
    return dict(image_id=image['Id'], platform=actual_platform, labels=labels,
                entrypoint=config['Entrypoint'], healthcheck=health,
                repo_digests=image.get('RepoDigests', []))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--metadata-only', action='store_true')
    parser.add_argument('--image')
    parser.add_argument('--evidence', type=Path)
    parser.add_argument('--platform', choices=('linux/amd64', 'linux/arm64'), default='linux/amd64')
    args = parser.parse_args()
    identity, context = frozen_source(ROOT)
    identity['requested_platform'] = args.platform
    identity['image'] = args.image or 'ghcr.io/mark-e-deyoung/bitmagnet-concept-explorer:' + identity['version']
    if args.metadata_only:
        identity['mode'] = 'source_metadata_only_not_a_build_receipt'
    else:
        subprocess.run(['docker', 'build', '--platform', args.platform,
                        '--build-arg', 'GO_BUILDER_IMAGE=' + identity['builder'],
                        '--build-arg', 'RELEASE_VERSION=' + identity['version'],
                        '--build-arg', 'SOURCE_REVISION=' + identity['source_revision'],
                        '-f', 'Containerfile', '-t', identity['image'], '-'], input=context, check=True)
        image = json.loads(subprocess.check_output(['docker', 'image', 'inspect', identity['image']]))[0]
        identity.update(mode='local_image_build_and_identity_verified',
                        **verify_image(image, identity, args.platform))
    if args.evidence:
        args.evidence.parent.mkdir(parents=True, exist_ok=True)
        args.evidence.write_text(json.dumps(identity, indent=2) + '\n', encoding='utf-8')
    print(json.dumps(identity, indent=2))


if __name__ == '__main__':
    main()
