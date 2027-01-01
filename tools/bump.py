#!/usr/bin/env python3
"""bump.py CHROMIUM REVISION: record a new ungoogled-chromium version in .build_config and CHANGELOG.md."""
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def bump(text, chromium, revision):
    old = re.search(r'^chromium_version=(\S+)$', text, re.M)[1]
    android = int(re.search(r'^ungoogled_chromium_android_revision=(\d+)$', text, re.M)[1])
    values = {'chromium_version': chromium, 'ungoogled_chromium_version': chromium,
              'ungoogled_chromium_revision': revision,
              'ungoogled_chromium_android_revision': str(android + 1 if old == chromium else 1)}
    for name, value in values.items():
        text = re.sub(rf'^{name}=.*$', f'{name}={value}', text, flags=re.M)
    return text, f"{chromium}-{values['ungoogled_chromium_android_revision']}"


if __name__ == '__main__':
    config, log = ROOT / '.build_config', ROOT / 'CHANGELOG.md'
    text, tag = bump(config.read_text(), *sys.argv[1:3])
    config.write_text(text)
    log.write_text(f'# {tag}\n* Upstream update\n\n{log.read_text()}')
    print(tag)
