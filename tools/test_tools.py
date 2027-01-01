import unittest

import bump
import plan
import port

CONF = {'chromium_version': '159.0.8154.112', 'ungoogled_chromium_version': '159.0.8154.112',
        'ungoogled_chromium_revision': '1', 'ungoogled_chromium_android_revision': '2'}
NOW = (159, 0, 8154, 112, 1)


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


if __name__ == '__main__':
    unittest.main()
