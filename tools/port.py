#!/usr/bin/env python3
"""Move the Android patches from one Chromium version to another with three-way merges.

  port.py start  --src DIR --uc-old DIR --uc-new DIR --old VERSION --new VERSION
  port.py continue --src DIR      after resolving a conflict by hand (git add, no commit)
  port.py export --src DIR        write the moved patches back to patches/, without those Chromium now has

`patch` gives up when the lines around a change moved. Git can merge the change instead, because it
knows what the old version looked like. DIR is a Chromium git checkout that holds both version tags.
Files that live in Chromium's sub-repositories are not in that checkout; those parts of a patch are
carried over unchanged and are checked when the real build applies them.
"""
import argparse
import json
import re
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PATCHES = ROOT / 'patches'
IDENT = ['-c', 'user.name=port', '-c', 'user.email=port@localhost', '-c', 'core.hooksPath=/dev/null',
         '-c', 'merge.renameLimit=4000', '-c', 'advice.mergeConflict=false']


def git(tree, *args, check=True):
    done = subprocess.run(['git', '-C', str(tree), *IDENT, *args], capture_output=True, text=True,
                          errors='surrogateescape')
    if check and done.returncode:
        raise RuntimeError(f"git {' '.join(args)}: {done.stderr[-2000:]}")
    return done


def series(folder):
    for line in (folder / 'series').read_text().splitlines():
        line = line.split('#')[0].strip()
        if line:
            yield line


def sections(text):
    """A patch as (header, [(path, text of that file's part)])."""
    starts = [m.start() for m in re.finditer(r'^(?:diff --git .*\n(?:(?!diff --git |--- ).*\n)*)?--- \S.*\n\+\+\+ \S', text, re.M)]
    extra = [m.start() for m in re.finditer(r'^diff --git ', text, re.M)]
    starts = sorted(set(extra) | {s for s in starts if text.startswith('--- ', s)})
    if not starts:
        return text, []
    parts = []
    for begin, end in zip(starts, starts[1:] + [len(text)]):
        part = text[begin:end]
        names = re.findall(r'^(?:---|\+\+\+) (?:[ab]/)?([^\t\n]+)', part, re.M)
        names = [n for n in names if n != '/dev/null'] or re.findall(r'^diff --git a/(\S+)', part)
        parts.append((names[-1], names[0], part))
    return text[:starts[0]], parts


def apply(tree, text):
    return subprocess.run(['patch', '-p1', '--ignore-whitespace', '--forward', '--no-backup-if-mismatch',
                           '-r', '-', '-d', str(tree)], input=text, capture_output=True, text=True,
                          errors='surrogateescape')


def apply_known(tree, text):
    """Apply the parts whose files are in this checkout. Returns the parts that are not, and errors."""
    _, parts = sections(text)
    outside, errors = [], ''
    for new, old, part in parts:
        creates = re.search(r'^--- /dev/null', part, re.M) or re.search(r'^new file mode', part, re.M)
        if not creates and not (tree / old).exists() and not (tree / new).exists():
            outside.append(part)
            continue
        done = apply(tree, part)
        if done.returncode:
            errors += f'{new}: {done.stdout[-600:]}\n'
    return outside, errors


def base(src, name, version, uc):
    """Check out a version, and put the shared ungoogled-chromium changes on it as one commit."""
    git(src, 'checkout', '-q', '-f', '-B', name, version)
    git(src, 'clean', '-fdq')
    utils = uc / 'utils'
    subprocess.run([sys.executable, str(utils / 'prune_binaries.py'), str(src), str(uc / 'pruning.list'),
                    '--keep-contingent-paths'], capture_output=True, check=False)
    for patch in series(uc / 'patches'):
        _, errors = apply_known(src, (uc / 'patches' / patch).read_text(errors='surrogateescape'))
        if errors:
            raise RuntimeError(f'{version}: shared patch {patch} does not apply\n{errors}')
    substitute(src, uc, uc / 'domain_substitution.list')
    git(src, 'add', '-A')
    git(src, 'commit', '-q', '-m', f'{name} {version}')


def substitute(src, uc, listing):
    cache = src.parent / 'port-domsub.tar.gz'
    cache.unlink(missing_ok=True)
    subprocess.run([sys.executable, str(uc / 'utils/domain_substitution.py'), 'apply', '-r',
                    str(uc / 'domain_regex.list'), '-f', str(listing), '-c', str(cache), str(src)],
                   capture_output=True, check=True)


def state_file(src):
    return src.parent / 'port-state.json'


def start(a):
    src = a.src
    base(src, 'port-old', a.old, a.uc_old)
    moved = []
    for patch in series(PATCHES):
        outside, errors = apply_known(src, (PATCHES / patch).read_text(errors='surrogateescape'))
        if errors:
            raise RuntimeError(f'{patch} does not apply to the version it was written for\n{errors}')
        git(src, 'add', '-A')
        git(src, 'commit', '-q', '--allow-empty', '-m', patch)
        moved.append({'patch': patch, 'commit': git(src, 'rev-parse', 'HEAD').stdout.strip(), 'outside': outside})
    base(src, 'port-new', a.new, a.uc_new)
    state_file(src).write_text(json.dumps({'next': 0, 'moved': moved, 'new': a.new}))
    return pick(src)


def pick(src):
    state = json.loads(state_file(src).read_text())
    for index in range(state['next'], len(state['moved'])):
        item = state['moved'][index]
        done = git(src, 'cherry-pick', '--allow-empty', '--keep-redundant-commits', item['commit'], check=False)
        state['next'] = index + 1
        state_file(src).write_text(json.dumps(state))
        if done.returncode:
            files = git(src, 'status', '--porcelain').stdout.splitlines()
            files = [f for f in files if f[:2] in ('UU', 'AA', 'DU', 'UD', 'DD', 'AU', 'UA')]
            print(f"CONFLICT {item['patch']}\n" + '\n'.join(files))
            return 3
    print(f"moved {len(state['moved'])} patches to {state['new']}")
    return 0


def resume(a):
    left = git(a.src, 'diff', '--check', '--cached', check=False).stdout
    if 'conflict marker' in left:
        print(left)
        return 3
    if git(a.src, 'rev-parse', '-q', '--verify', 'CHERRY_PICK_HEAD', check=False).returncode == 0:
        git(a.src, 'commit', '-q', '--allow-empty', '--no-edit')
    return pick(a.src)


def export(a):
    state = json.loads(state_file(a.src).read_text())
    if state['next'] != len(state['moved']):
        raise SystemExit('not every patch has been moved yet')
    commits = git(a.src, 'rev-list', '--reverse', f"HEAD~{len(state['moved'])}..HEAD").stdout.split()
    gone = []
    for commit, item in zip(commits, state['moved']):
        target = PATCHES / item['patch']
        head, _ = sections(target.read_text(errors='surrogateescape'))
        body = git(a.src, 'diff', '--no-color', '--no-ext-diff', '--no-renames', '--binary', '--full-index',
                   f'{commit}~', commit).stdout
        if not body and not item['outside']:
            # Chromium already contains the change.
            target.unlink()
            gone.append(item['patch'])
            continue
        target.write_text(head + body + ''.join(item['outside']), errors='surrogateescape')
    listing = (PATCHES / 'series').read_text().splitlines()
    (PATCHES / 'series').write_text('\n'.join(x for x in listing if x.split('#')[0].strip() not in gone) + '\n')
    print(f'wrote {len(commits) - len(gone)} patches')
    for name in gone:
        print(f'dropped {name}: Chromium already has it')
    return 0


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    sub = parser.add_subparsers(required=True)
    for name, call in (('start', start), ('continue', resume), ('export', export)):
        one = sub.add_parser(name)
        one.add_argument('--src', type=lambda p: Path(p).resolve(), required=True)
        one.set_defaults(call=call)
        if name == 'start':
            one.add_argument('--uc-old', type=lambda p: Path(p).resolve(), required=True)
            one.add_argument('--uc-new', type=lambda p: Path(p).resolve(), required=True)
            one.add_argument('--old', required=True)
            one.add_argument('--new', required=True)
    args = parser.parse_args()
    sys.exit(args.call(args))
