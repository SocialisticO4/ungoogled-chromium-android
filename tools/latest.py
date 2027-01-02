#!/usr/bin/env python3
"""latest.py TAG DIR: describe the release for apps that want to follow it.

Refuses files that Android or an updater would not see as newer than the ones in latest.json."""
import hashlib
import json
import os
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def version_code(apk):
    aapt = max(Path(os.environ['ANDROID_HOME'], 'build-tools').iterdir(), key=lambda p: [int(n) for n in re.findall(r'\d+', p.name)])
    out = subprocess.run([aapt / 'aapt2', 'dump', 'badging', apk], check=True, capture_output=True, text=True).stdout
    return int(re.match(r"package: .*?versionCode='(\d+)'", out)[1])


def not_newer(before, files):
    """The ABIs whose version code is not higher than the one published before."""
    return [abi for abi, file in files.items() if file['versionCode'] <= before.get(abi, {}).get('versionCode', 0)]


def main(tag, folder):
    base = f"{os.environ['GITHUB_SERVER_URL']}/{os.environ['GITHUB_REPOSITORY']}/releases/download/{tag}"
    files = {}
    for apk in sorted(Path(folder).glob('ChromePublic_*.apk')):
        with apk.open('rb') as handle:
            digest = hashlib.file_digest(handle, 'sha256').hexdigest()
        abi = {'arm64': 'arm64-v8a', 'arm': 'armeabi-v7a'}[apk.stem.split('_')[1]]
        files[abi] = {'name': apk.name, 'versionCode': version_code(apk), 'url': f'{base}/{apk.name}',
                      'size': apk.stat().st_size, 'sha256': digest}
    latest = ROOT / 'latest.json'
    old = not_newer(json.loads(latest.read_text())['files'] if latest.exists() else {}, files)
    if old:
        sys.exit(f"FATAL: the version code of {', '.join(old)} is not higher than that of the last release")
    print(json.dumps({'tag': tag, 'version': tag.rsplit('-', 1)[0], 'package': 'org.ungoogled.chromium.stable', 'minSdk': 29,
                      'signer': (ROOT / 'signer.sha256').read_text().strip(), 'files': files}, indent=2))


if __name__ == '__main__':
    main(*sys.argv[1:])
