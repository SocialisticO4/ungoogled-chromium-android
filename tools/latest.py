#!/usr/bin/env python3
"""latest.py TAG DIR: describe the release for apps that want to follow it."""
import hashlib
import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
tag, folder = sys.argv[1], Path(sys.argv[2])
base = f"{os.environ['GITHUB_SERVER_URL']}/{os.environ['GITHUB_REPOSITORY']}/releases/download/{tag}"
files = {}
for apk in sorted(folder.glob('ChromePublic_*.apk')):
    with apk.open('rb') as handle:
        digest = hashlib.file_digest(handle, 'sha256').hexdigest()
    abi = {'arm64': 'arm64-v8a', 'arm': 'armeabi-v7a'}[apk.stem.split('_')[1]]
    files[abi] = {'name': apk.name, 'url': f'{base}/{apk.name}', 'size': apk.stat().st_size, 'sha256': digest}
print(json.dumps({'tag': tag, 'version': tag.rsplit('-', 1)[0], 'package': 'org.ungoogled.chromium.stable', 'minSdk': 29,
                  'signer': (ROOT / 'signer.sha256').read_text().strip(), 'files': files}, indent=2))
