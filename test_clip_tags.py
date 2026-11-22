import tempfile
import unittest

from clip_tags import TagStore


class ClipTagsTest(unittest.TestCase):
    def test_manual_tags_take_precedence_over_an_inflight_auto_tag(self):
        with tempfile.TemporaryDirectory() as temp:
            store = TagStore(temp)
            key = 'a' * 64
            self.assertIsNone(store.tags(key))
            self.assertEqual(store.set_tags(key, [' NFL ', 'nfl', 'Celebration dance']), ['nfl', 'celebration dance'])
            self.assertFalse(store.set_tags(key, ['football play'], automatic=True))
            self.assertEqual(TagStore(temp).tags(key), ['nfl', 'celebration dance'])
            store.set_tags(key, [])
            self.assertFalse(store.set_tags(key, ['football play'], automatic=True))
            self.assertEqual(store.tags(key), [])

    def test_compaction_preserves_legacy_and_new_tags(self):
        with tempfile.TemporaryDirectory() as temp:
            from pathlib import Path

            store = TagStore(temp)
            key = 'a' * 64
            legacy = Path(temp) / (key + '.json')
            legacy.write_text('{"tags":["celebration dance"]}')
            store.set_tags('b' * 64, [])
            self.assertEqual(store.all_tags(), {key: ['celebration dance'], 'b' * 64: []})
            self.assertEqual(store.compact(), 1)
            self.assertFalse(legacy.exists())
            self.assertEqual(store.tags(key), ['celebration dance'])
            self.assertEqual(store.all_tags(), {key: ['celebration dance'], 'b' * 64: []})
