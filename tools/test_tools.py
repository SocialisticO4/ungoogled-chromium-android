import unittest

import ad_rules
import bump
import latest
import plan
import port

CONF = {'chromium_version': '159.0.8154.112', 'ungoogled_chromium_version': '159.0.8154.112',
        'ungoogled_chromium_revision': '1', 'ungoogled_chromium_android_revision': '2'}
NOW = (159, 0, 8154, 112, 1)


class Latest(unittest.TestCase):
    def test_only_higher_version_codes_are_published(self):
        before = {'arm64-v8a': {'versionCode': 815411204}, 'armeabi-v7a': {'versionCode': 815411200}}
        new = lambda a, b: {'arm64-v8a': {'versionCode': a}, 'armeabi-v7a': {'versionCode': b}}
        self.assertEqual(latest.not_newer(before, new(815411204, 815411210)), ['arm64-v8a'])
        self.assertEqual(latest.not_newer(before, new(815411214, 815411210)), [])
        self.assertEqual(latest.not_newer({}, new(1, 1)), [])


class Plan(unittest.TestCase):
    def test_newest_compares_numbers_and_ignores_other_tags(self):
        lines = ['x\trefs/tags/99.0.1.2-1', 'x\trefs/tags/159.0.8154.58-1', 'x\trefs/tags/159.0.8154.112-1', 'x\trefs/tags/160.0.1-beta']
        self.assertEqual(plan.newest(lines), NOW)

    def test_nothing_to_do(self):
        got = plan.decide(CONF, '159.0.8154.112-2', NOW, 'aa', {})
        self.assertFalse(got['port'] or got['build'])

    def test_unpublished_is_built(self):
        self.assertTrue(plan.decide(CONF, '158.0.1.1-1', NOW, 'aa', {})['build'])

    def test_newer_version_and_newer_revision_are_ported(self):
        self.assertTrue(plan.decide(CONF, '', (160, 0, 1, 1, 1), 'aa', {})['port'])
        self.assertTrue(plan.decide(CONF, '', NOW[:4] + (2,), 'aa', {})['port'])

    def test_stops_after_two_failures_until_inputs_change(self):
        key = 'build:159.0.8154.112-2:aa'
        self.assertTrue(plan.decide(CONF, '', NOW, 'aa', {key: 1})['build'])
        self.assertFalse(plan.decide(CONF, '', NOW, 'aa', {key: 2})['build'])
        self.assertTrue(plan.decide(CONF, '', NOW, 'bb', {key: 2})['build'])
        self.assertTrue(plan.decide(CONF, '', NOW, 'aa', {key: 2}, force=True)['build'])


class Bump(unittest.TestCase):
    TEXT = ''.join(f'{k}={v}\n' for k, v in CONF.items())

    def test_new_version_starts_at_one(self):
        text, tag = bump.bump(self.TEXT, '160.0.1.1', '1')
        self.assertEqual(tag, '160.0.1.1-1')
        self.assertIn('\nungoogled_chromium_version=160.0.1.1\n', text)

    def test_same_version_counts_up(self):
        self.assertEqual(bump.bump(self.TEXT, '159.0.8154.112', '2')[1], '159.0.8154.112-3')


class Port(unittest.TestCase):
    def test_sections_split_without_loss(self):
        text = ('note\n\n--- a/x.cc\n+++ b/x.cc\n@@ -1 +1 @@\n-a\n+b\n'
                'diff --git a/y b/y\nnew file mode 100644\n--- /dev/null\n+++ b/y\n@@ -0,0 +1 @@\n+-- c\n')
        head, parts = port.sections(text)
        self.assertEqual(head + ''.join(p[2] for p in parts), text)
        self.assertEqual([p[0] for p in parts], ['x.cc', 'y'])


class AdRules(unittest.TestCase):
    def fields(self, line):
        """The top fields of a rule for requests, as {number: [values]}."""
        raw, out = ad_rules.url_rule(line)[0], {}

        def varint():
            nonlocal raw
            value = shift = 0
            while True:
                byte, raw = raw[0], raw[1:]
                value |= (byte & 127) << shift
                shift += 7
                if byte < 128:
                    return value
        while raw:
            key = varint()
            value = varint()
            if key & 7 == 2:
                value, raw = raw[:value], raw[value:]
            out.setdefault(key >> 3, []).append(value)
        return out

    def test_host_rule(self):
        got = self.fields('||ads.example^$third-party')
        self.assertEqual(got, {1: [1], 2: [2], 3: [ad_rules.ALL_TYPES], 6: [2], 7: [3], 8: [1],
                               10: [b'ads.example^']})

    def test_types_and_sites(self):
        got = self.fields('@@/Ad.js$script,~image,domain=a.example|~b.a.example')
        self.assertEqual((got[1], got[3], got[10]), ([2], [2], [b'/ad.js']))
        self.assertEqual(got[5], [b'\n\x0bb.a.example\x10\x01', b'\n\ta.example'])
        self.assertEqual(self.fields('|http://x.example/$~script')[3], [ad_rules.ALL_TYPES & ~2])

    def test_what_chromium_cannot_do_is_left_out(self):
        for line in ('/ad[0-9]+/$script', '||a.example^$popup', '||a.example^$redirect=x',
                     '||a.example^$domain=b.*', '@@||a.example^$domain=~b.*', '*$script', '/^ads/'):
            with self.assertRaises(ad_rules.Unsupported, msg=line):
                ad_rules.url_rule(line)

    def test_site_without_generic_hiding(self):
        self.assertEqual(ad_rules.url_rule('@@||a.example^$generichide'), (None, 'a.example'))

    def test_selectors(self):
        self.assertEqual(ad_rules.split_selector('.a, div:not(.b, .c) > #d'), ['.a', 'div:not(.b, .c) > #d'])
        self.assertEqual(ad_rules.anchor('div:not(.b) > #d[title=".x"]'), ('#', 'd'))
        self.assertEqual(ad_rules.anchor('.sm\\:ad .top'), ('.', 'top'))
        self.assertIsNone(ad_rules.anchor('a[href^="https://x.example"]'))

    def test_exceptions(self):
        out, counts = ad_rules.convert(['||a.example^\n||a.example^$badfilter\n||b.example^\n##.x\n'
                                        '##.y\n#@#.y\n~c.example##.z\nd.example##.x,.w'])
        self.assertEqual(counts['requests'], 1)
        # .z exception, .w and .x on d.example, then .x and .z everywhere
        self.assertEqual(counts['hiding'], 5)
        self.assertNotIn(b'.y', out)


if __name__ == '__main__':
    unittest.main()
