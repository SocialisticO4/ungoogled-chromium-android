#!/usr/bin/env python3
"""Turn EasyList and EasyPrivacy into the rule file of Chromium's own filter.

    ad_rules.py OUT_DIR [LIST ...]

Writes OUT_DIR/UnindexedRules (components/url_pattern_index/proto/rules.proto, as
length-prefixed FilteringRules messages) and OUT_DIR/RulesVersion, which changes when
the rules do. Without LIST the lists are downloaded. Rules that Chromium has no way to
apply, such as regular expressions and scriptlets, are left out.
"""
import hashlib
import os
import re
import sys
import time
import urllib.request

LISTS = ('https://easylist.to/easylist/easylist.txt',
         'https://easylist.to/easylist/easyprivacy.txt')

TYPES = {'other': 1, 'script': 2, 'image': 4, 'stylesheet': 8, 'css': 8, 'object': 16,
         'xmlhttprequest': 32, 'xhr': 32, 'object-subrequest': 64, 'subdocument': 128,
         'frame': 128, 'ping': 256, 'media': 512, 'font': 1024, 'websocket': 4096}
IGNORED_TYPES = {'popup', 'popunder', 'webrtc'}  # not requests that the filter sees
POPUP = 2048
ALL_TYPES = 32767 & ~POPUP
BLOCK, ALLOW = 1, 2
ANY, THIRD_PARTY, FIRST_PARTY = 1, 2, 3
SUBSTRING, WILDCARDED = 1, 2
NONE, BOUNDARY, SUBDOMAIN = 1, 2, 3
WHOLE_PAGE = 1  # ACTIVATION_TYPE_DOCUMENT
# The browser does not hide elements by class and id where this selector applies.
NO_GENERIC_HIDING = '#no-generic-hiding'
MAX_SELECTORS = 65000  # the index counts them with 16 bits
RULES_PER_CHUNK = 64

HOST = re.compile(r'[a-z0-9_-]+(\.[a-z0-9_-]+)*\Z')


class Unsupported(Exception):
    pass


# -- protobuf ---------------------------------------------------------------------------

def varint(n):
    out = bytearray()
    while n > 127:
        out.append(n & 127 | 128)
        n >>= 7
    out.append(n)
    return bytes(out)


def number(field, value):
    return varint(field << 3) + varint(value)


def data(field, value):
    if isinstance(value, str):
        value = value.encode()
    return varint(field << 3 | 2) + varint(len(value)) + value


def domain_item(field, name, exclude=False):
    return data(field, data(1, name) + (number(2, 1) if exclude else b''))


# -- rules ------------------------------------------------------------------------------

def parse_domains(text, separator):
    """Included and excluded domains. Names that Chromium can't match are dropped."""
    included, excluded, dropped = set(), set(), False
    for name in text.split(separator):
        name = name.strip().lower()
        target = included
        if name.startswith('~'):
            name, target = name[1:], excluded
        if not name:
            continue
        if not name.isascii():
            try:
                name = name.encode('idna').decode()
            except UnicodeError:
                name = '*'
        if not HOST.match(name):
            # Dropping an exception would block too much.
            if target is excluded:
                raise Unsupported('domain')
            dropped = True
            continue
        target.add(name)
    if dropped and not included:
        raise Unsupported('domain')
    return sorted(included), sorted(excluded)


def split_options(line):
    if line.endswith('/') and line.lstrip('@').startswith('/'):
        return line, ''
    at = line.rfind('$')
    if at < 0 or not re.match(r'[~\w-]', line[at + 1:at + 2] or ' '):
        return line, ''
    return line[:at], line[at + 1:]


def url_rule(line):
    """(message, sites without generic hiding) for a rule that blocks or allows requests."""
    semantics = BLOCK
    if line.startswith('@@'):
        semantics, line = ALLOW, line[2:]
    pattern, options = split_options(line)

    source, match_case = ANY, False
    with_types, without_types, activation, generichide, only_ignored = 0, 0, 0, False, False
    included, excluded = [], []
    for option in filter(None, (o.strip() for o in options.split(','))):
        negated = option.startswith('~')
        name, _, value = option.lstrip('~').partition('=')
        if name in TYPES and not value:
            if negated:
                without_types |= TYPES[name]
            else:
                with_types |= TYPES[name]
        elif name in IGNORED_TYPES and not value:
            only_ignored |= not negated
        elif name in ('third-party', '3p'):
            source = FIRST_PARTY if negated else THIRD_PARTY
        elif name in ('first-party', '1p'):
            source = THIRD_PARTY if negated else FIRST_PARTY
        elif name == 'match-case' and not negated:
            match_case = True
        elif name in ('domain', 'from') and not negated:
            included, excluded = parse_domains(value, '|')
        elif name == 'important' and not negated:
            pass
        elif name in ('document', 'doc') and not value and not negated:
            if semantics == ALLOW:
                activation |= WHOLE_PAGE
            else:
                only_ignored = True  # whole pages are never blocked
        elif name in ('generichide', 'ghide', 'elemhide', 'ehide') and semantics == ALLOW:
            generichide = True
        else:
            raise Unsupported(name)

    if generichide:
        host = re.match(r'\|\|([^/^*]+)\^?\Z', pattern)
        if not host or not HOST.match(host[1]):
            raise Unsupported('generichide')
        return None, host[1]

    if with_types:
        types = with_types & ~without_types
    elif only_ignored or activation:
        types = 0
    else:
        types = ALL_TYPES & ~without_types
    if not types and not activation:
        raise Unsupported('popup or document only')

    left = right = NONE
    if pattern.startswith('||'):
        left, pattern = SUBDOMAIN, pattern[2:]
    elif pattern.startswith('|'):
        left, pattern = BOUNDARY, pattern[1:]
    if pattern.endswith('|'):
        right, pattern = BOUNDARY, pattern[:-1]
    if len(pattern) > 1 and pattern[0] == pattern[-1] == '/' and left == right == NONE:
        raise Unsupported('regular expression')
    if left != SUBDOMAIN and pattern.startswith('*'):
        left, pattern = NONE, pattern.lstrip('*')
    if pattern.endswith('*'):
        right, pattern = NONE, pattern.rstrip('*')
    if not pattern.isascii() or any(c.isspace() for c in pattern):
        raise Unsupported('pattern')
    if left == SUBDOMAIN and (not pattern or pattern[0] in '*^'):
        raise Unsupported('pattern')
    # A rule without a pattern is for everything on a site. Without a site it is a mistake.
    if len(pattern.strip('*^')) < 3 and not included:
        raise Unsupported('pattern too short')
    if not match_case:
        pattern = pattern.lower()
    kind = WILDCARDED if left != NONE or right != NONE or re.search(r'[*^]', pattern) \
        else SUBSTRING

    message = number(1, semantics) + number(2, source)
    if types:
        message += number(3, types)
    if activation:
        message += number(4, activation)
    for name, exclude in sorted([(d, False) for d in included] + [(d, True) for d in excluded],
                                key=lambda d: (-len(d[0]), d[0])):
        message += domain_item(5, name, exclude)
    message += number(6, kind) + number(7, left) + number(8, right)
    if match_case:
        message += number(9, 1)
    if pattern:
        message += data(10, pattern)
    return message, None


def split_selector(selector):
    """Split a selector list at its own commas, not at those in brackets or quotes."""
    parts, depth, quote, start, i = [], 0, '', 0, 0
    while i < len(selector):
        c = selector[i]
        if c == '\\':
            i += 1
        elif quote:
            quote = '' if c == quote else quote
        elif c in '"\'':
            quote = c
        elif c in '([':
            depth += 1
        elif c in ')]':
            depth -= 1
        elif c == ',' and not depth:
            parts.append(selector[start:i].strip())
            start = i + 1
        i += 1
    if depth or quote:
        raise Unsupported('selector')
    parts.append(selector[start:].strip())
    return parts


def anchor(selector):
    """A class or id that every match has on it or around it, for the index."""
    bare, depth, quote = '', 0, ''
    i = 0
    while i < len(selector):
        c = selector[i]
        if c == '\\':
            bare += '\\'
            i += 1
        elif quote:
            quote = '' if c == quote else quote
        elif c in '"\'':
            quote = c
        elif c in '([':
            depth += 1
        elif c in ')]':
            depth -= 1
            bare += ' ' if not depth else ''
        elif not depth:
            bare += c
        i += 1
    found = re.findall(r'([.#])(-?[A-Za-z_][\w-]*)(?![\w\\-])', bare, re.ASCII)
    return found[-1] if found else None


def style_rule(semantics, domains, selector, name=None):
    message = number(1, semantics)
    for domain in domains:
        message += domain_item(2, domain)
    message += data(3, selector)
    if name:
        message += data(4 if name[0] == '.' else 5, name[1])
    return message


PROCEDURAL = re.compile(r':-abp-|:has-text|:contains\(|:matches-|:min-text|:upward|:remove|'
                        r':style\(|:xpath|:nth-ancestor|:watch-attr|:others|^\+js|^\^|[{}]')


def convert(texts):
    """(FilteringRules bytes, counts) for the texts of the lists."""
    urls, no_generic = {}, set()
    sites, exceptions, generic, generic_off = {}, {}, {}, set()
    skipped, bad = {}, set()
    for text in texts:
        for line in text.splitlines():
            line = line.strip()
            if not line or line.startswith(('!', '[')):
                continue
            try:
                hiding = re.search(r'#(@?[?$%]{0,2})#', line)
                if not hiding:
                    # A rule that turns off the same rule without this option.
                    dead = re.sub(r'(?<=[$,])badfilter(,|$)', '', line)
                    message, site = url_rule(dead.rstrip('$,') if dead != line else line)
                    if dead != line:
                        bad.add(message)
                        continue
                    if site:
                        no_generic.add(site)
                    else:
                        urls[message] = None
                    continue
                if hiding[1] not in ('', '@'):
                    raise Unsupported('procedural hiding')
                selector = line[hiding.end():].strip()
                if not selector or PROCEDURAL.search(selector):
                    raise Unsupported('procedural hiding')
                included, excluded = parse_domains(line[:hiding.start()], ',')
                for part in split_selector(selector):
                    if not part:
                        raise Unsupported('selector')
                    if hiding[1] == '@':
                        if included:
                            exceptions.setdefault(part, set()).update(included)
                        else:
                            generic_off.add(part)
                    elif included:
                        sites.setdefault(part, set()).update(included)
                        if excluded:
                            exceptions.setdefault(part, set()).update(excluded)
                    else:
                        name = anchor(part)
                        if not name:
                            raise Unsupported('hiding without class or id')
                        generic[part] = name
                        if excluded:
                            exceptions.setdefault(part, set()).update(excluded)
            except Unsupported as e:
                skipped[str(e)] = skipped.get(str(e), 0) + 1

    for message in bad:
        urls.pop(message, None)

    # Rules for some sites come first: the index depends on it.
    if no_generic:
        sites[NO_GENERIC_HIDING] = no_generic
    exceptions = {s: d for s, d in exceptions.items() if s in sites or s in generic}
    styles = [style_rule(ALLOW, sorted(d), s) for s, d in sorted(exceptions.items())]
    styles += [style_rule(BLOCK, sorted(d), s) for s, d in sorted(sites.items())]
    explicit = set(sites) | set(exceptions)
    for selector, name in sorted(generic.items()):
        if selector in generic_off:
            continue
        if selector != ''.join(name) and selector not in explicit:
            if len(explicit) >= MAX_SELECTORS:
                skipped['too many selectors'] = skipped.get('too many selectors', 0) + 1
                continue
            explicit.add(selector)
        styles.append(style_rule(BLOCK, (), selector, name))

    rules = [data(1, m) for m in sorted(urls)] + [data(2, m) for m in styles]
    out = bytearray()
    for i in range(0, len(rules), RULES_PER_CHUNK):
        chunk = b''.join(rules[i:i + RULES_PER_CHUNK])
        out += varint(len(chunk)) + chunk
    return bytes(out), {'requests': len(urls), 'hiding': len(styles), 'skipped': skipped}


def download(url):
    for attempt in range(4):
        try:
            request = urllib.request.Request(url, headers={'User-Agent': 'curl/8'})
            with urllib.request.urlopen(request, timeout=60) as r:
                return r.read().decode('utf-8')
        except OSError as e:
            print(f'{url}: {e}', file=sys.stderr)
            time.sleep(5 * 2 ** attempt)
    raise SystemExit(f'could not download {url}')


def main(out_dir, *paths):
    if paths:
        texts = [open(p, encoding='utf-8').read() for p in paths]
    else:
        texts = [download(u) for u in LISTS]
    for text in texts:
        if not text.startswith('[Adblock') or len(text) < 200_000:
            raise SystemExit('this is not a complete filter list')
    rules, counts = convert(texts)
    if counts['requests'] < 50_000 or counts['hiding'] < 10_000:
        raise SystemExit(f'too few rules, the format of the lists may have changed: {counts}')
    os.makedirs(out_dir, exist_ok=True)
    with open(os.path.join(out_dir, 'UnindexedRules'), 'wb') as f:
        f.write(rules)
    with open(os.path.join(out_dir, 'RulesVersion'), 'w') as f:
        f.write(hashlib.sha256(rules).hexdigest()[:16])
    for text in texts:
        for line in text.splitlines()[:20]:
            if line.startswith(('! Title', '! Last modified', '! Version')):
                print(line[2:])
    print(f"{counts['requests']} rules for requests, {counts['hiding']} for hiding, "
          f"{len(rules)} bytes")
    print('left out:', ', '.join(f'{k} {v}' for k, v in
                                 sorted(counts['skipped'].items(), key=lambda i: -i[1])))


if __name__ == '__main__':
    if len(sys.argv) < 2:
        raise SystemExit(__doc__)
    main(*sys.argv[1:])
