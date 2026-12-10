"""Review feed: newest-first listing of drafts and persisted keep/skip decisions."""
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import review_feed


def draft(key, updated, mode='montage', recipe_id=None, **extra):
    return {'id': key, 'title': f'Title {key}', 'mode': mode, 'hook': f'hook {key}', 'audio': {'song_title': f'song {key}'},
            'revision': 1, 'updated': updated, 'recipe_id': recipe_id,
            'assets': [{'id': f'a-{key}', 'source': {'path': f'/clips/{key}.mp4'}}],
            'sequence': [{'clip_id': f'c-{key}'}], 'hook_style': {'font': 'EB Garamond'},
            'reframe': 'fill', 'stretch': False, 'solarize': False, **extra}


class FakeStore:
    """A real assembly.Store on disk whose draft dicts stay editable through .drafts (rewritten on each scan)."""
    def __init__(self, drafts, root):
        import assembly
        self.drafts, self.store = drafts, assembly.Store(root)
        self.root = self.store.root
        for d in drafts:self.write(d)
    def write(self, d):
        folder = self.root / d['id'];folder.mkdir(exist_ok=True);(folder / 'draft.json').write_text(json.dumps(d))
    def sync(self):
        for d in self.drafts:self.write(d)
    def detail(self, key):return self.store.detail(key)


class Feed(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.path = Path(self.tmp.name) / 'assembly' / 'review.json'
        self.decisions = review_feed.Decisions(self.path)
        self.store = FakeStore([draft('a', 1), draft('b', 3), draft('c', 2), draft('img', 4, mode='image')], Path(self.tmp.name) / 'drafts')

    def ids(self, **kw):
        return [i['id'] for i in review_feed.listing(self.store, self.decisions, **kw)]

    def test_listing_is_newest_first_and_skips_image_drafts(self):
        self.assertEqual(self.ids(), ['b', 'c', 'a'])
        item = review_feed.listing(self.store, self.decisions)[0]
        self.assertEqual(set(item), {'id', 'title', 'mode', 'hook', 'song', 'revision', 'updated', 'recipe_id', 'decision'})
        self.assertEqual(item['song'], 'song b')
        self.assertIsNone(item['decision'])

    def test_decide_records_and_hides_from_unreviewed(self):
        self.decisions.decide('a', 'kept', draft=self.store.drafts[0])
        self.assertNotIn('a', self.ids())
        reviewed = {i['id']: i for i in review_feed.listing(self.store, self.decisions, include_reviewed=True)}
        self.assertEqual(reviewed['a']['decision'], 'kept')
        saved = self.decisions.all()['a']
        self.assertEqual(saved['decision'], 'kept')
        self.assertEqual(saved['mode'], 'montage')
        self.assertEqual(saved['hook'], 'hook a')
        self.assertEqual(saved['source_ids'], ['a-a'])
        self.assertEqual(saved['look'], {'font': 'EB Garamond', 'reframe': 'fill', 'stretch': False, 'solarize': False})
        self.assertIn('decided_at', saved)

    def test_decide_rejects_unknown_decision(self):
        with self.assertRaises(ValueError):self.decisions.decide('a', 'maybe')

    def test_undo_returns_it_to_unreviewed(self):
        self.decisions.decide('a', 'skipped')
        self.assertNotIn('a', self.ids())
        self.decisions.undo('a')
        self.assertIn('a', self.ids())
        self.decisions.undo('never-decided')

    def test_decisions_survive_restart(self):
        self.decisions.decide('a', 'kept')
        again = review_feed.Decisions(self.path)
        self.assertEqual(again.all()['a']['decision'], 'kept')

    def test_corrupt_file_starts_empty(self):
        self.path.parent.mkdir(parents=True);self.path.write_text('{not json')
        self.assertEqual(self.decisions.all(), {})
        self.decisions.decide('a', 'kept')
        self.assertEqual(list(self.decisions.all()), ['a'])

    def test_filter_by_recipe(self):
        self.store.drafts[0]['recipe_id'] = 'r1';self.store.drafts[1]['recipe_id'] = 'r2';self.store.sync()
        self.assertEqual(self.ids(recipe_id='r1'), ['a'])
        self.assertEqual(self.ids(recipe_id='r2'), ['b'])

    def test_decided_draft_that_was_deleted_is_ignored(self):
        self.decisions.decide('gone', 'kept')
        self.assertEqual(self.ids(include_reviewed=True), ['b', 'c', 'a'])
        self.assertEqual(review_feed.counts(self.store, self.decisions), {'unreviewed': 3, 'kept': 0, 'skipped': 0})

    def test_routes_via_studio(self):
        import clipping_app as app
        a, b, c = ('a' * 32, 'b' * 32, 'c' * 32)
        store = FakeStore([draft(a, 1), draft(b, 3), draft(c, 2)], Path(self.tmp.name) / 'routes')
        with patch.object(app, 'ROOT', Path(self.tmp.name) / 'root'):
            studio = app.Studio()
        studio.assembly_store = store.store
        studio.review = self.decisions
        feed = studio.review_feed({})
        self.assertEqual([i['id'] for i in feed['items']], [b, c, a])
        self.assertEqual(feed['counts'], {'unreviewed': 3, 'kept': 0, 'skipped': 0})
        studio.review_decide({'id': b, 'decision': 'kept'})
        studio.review_decide({'id': c, 'decision': 'skipped'})
        feed = studio.review_feed({})
        self.assertEqual([i['id'] for i in feed['items']], [a])
        self.assertEqual(feed['counts'], {'unreviewed': 1, 'kept': 1, 'skipped': 1})
        self.assertEqual(len(studio.review_feed({'all': '1'})['items']), 3)
        studio.review_undo({'id': b})
        self.assertEqual(studio.review_feed({})['counts']['unreviewed'], 2)
        with self.assertRaises(ValueError):studio.review_decide({'id': b, 'decision': 'maybe'})
        with self.assertRaises(ValueError):studio.review_decide({'id': 'f' * 32, 'decision': 'kept'})

    def test_draft_vanishing_mid_scan_is_skipped(self):
        real = review_feed._read
        def flaky(path):
            if path.parent.name == 'c':raise FileNotFoundError(path)
            return real(path)
        with patch.object(review_feed, '_read', flaky):
            self.assertEqual(self.ids(), ['b', 'a'])
            self.assertEqual(review_feed.counts(self.store, self.decisions)['unreviewed'], 2)

    def test_items_and_counts_come_from_one_scan(self):
        real = review_feed._read;reads = []
        with patch.object(review_feed, '_read', lambda p: (reads.append(p), real(p))[1]):
            items, total = review_feed.feed(self.store, self.decisions)
        self.assertEqual(len(reads), 4, 'one read per draft file, once')
        self.assertEqual(total['unreviewed'], 3)


if __name__ == '__main__':
    unittest.main()
