#!/usr/bin/env python3
"""Decide what this run has to do. Writes port, build, new_chromium, new_revision, key_port, key_build to GITHUB_OUTPUT.

The newest ungoogled-chromium tag is compared with .build_config (what our patches are written for), and
.build_config with latest.json (what is published). Work that already failed twice with exactly the same
inputs is left alone until something changes; the failures are counted in the open attention issue.
"""
import hashlib
import json
import os
import re
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
UC = 'https://github.com/ungoogled-software/ungoogled-chromium.git'
INPUTS = ['.build_config', '.gclient', '.github', 'android_flags.gn', 'android_flags.release.gn', 'build.sh',
          'domain_sub_2.list', 'misc', 'patches', 'pruning_2.list', 'tools']
TAG = re.compile(r'refs/tags/((\d+)\.(\d+)\.(\d+)\.(\d+)-(\d+))$')


def config():
    return dict(re.findall(r'^(\w+)=(\S+)$', (ROOT / '.build_config').read_text(), re.M))


def newest(lines):
    found = [tuple(map(int, m.groups()[1:])) for m in map(TAG.search, lines) if m]
    return max(found)


def split(version, revision):
    return tuple(map(int, version.split('.'))) + (int(revision),)


def decide(conf, published, upstream, inputs, failures, force=False):
    """failures: {key: how often}. Returns the outputs."""
    version, revision = '.'.join(map(str, upstream[:4])), str(upstream[4])
    have = split(conf['ungoogled_chromium_version'], conf['ungoogled_chromium_revision'])
    ours = f"{conf['chromium_version']}-{conf['ungoogled_chromium_android_revision']}"
    key_port, key_build = f'port:{version}-{revision}:{inputs}', f'build:{ours}:{inputs}'
    stuck = lambda key: not force and failures.get(key, 0) >= 2
    return {
        'port': upstream > have and not stuck(key_port),
        'build': (force or published != ours) and not stuck(key_build),
        'new_chromium': version, 'new_revision': revision, 'key_port': key_port, 'key_build': key_build,
    }


def main():
    refs = subprocess.run(['git', 'ls-remote', '--tags', '--refs', UC], check=True, capture_output=True, text=True)
    tree = subprocess.run(['git', 'ls-tree', 'HEAD', *INPUTS], cwd=ROOT, check=True, capture_output=True, text=True)
    latest = ROOT / 'latest.json'
    published = json.loads(latest.read_text())['tag'] if latest.exists() else ''
    failures = {}
    for key in re.findall(r'<!-- failed (\S+) -->', os.environ.get('ISSUE_BODY', '')):
        failures[key] = failures.get(key, 0) + 1
    result = decide(config(), published, newest(refs.stdout.splitlines()),
                    hashlib.sha256(tree.stdout.encode()).hexdigest()[:12], failures,
                    os.environ.get('FORCE') == 'true')
    lines = [f'{k}={str(v).lower() if isinstance(v, bool) else v}' for k, v in result.items()]
    print('\n'.join(lines))
    with open(os.environ.get('GITHUB_OUTPUT', os.devnull), 'a') as out:
        out.write('\n'.join(lines) + '\n')


if __name__ == '__main__':
    main()
