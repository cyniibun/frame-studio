"""Auto-pull: background searches fill a review inbox within a budget; keeps teach the suggester, dismissals block faces."""
import tempfile
import unittest
from pathlib import Path

import giphy
import gif_inbox


class Clock:
    def __init__(self, now=10_000.0):self.now = now
    def __call__(self):return self.now


def gif(gid, title='GIF'):
    return {'id': gid, 'title': title, 'url': f'https://giphy.com/gifs/{gid}', 'preview': f'https://media.giphy.com/{gid}.webp',
            'mp4': f'https://media.giphy.com/{gid}.mp4', 'width': 480, 'height': 270}


class InboxStore(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.clock = Clock()
        self.inbox = gif_inbox.Inbox(Path(self.tmp.name) / 'inbox.json', clock=self.clock)

    def test_new_gifs_land_once_and_seen_ones_never_return(self):
        by = {'kind': 'face', 'label': 'steve harrington', 'query': 'steve harrington', 'face': 'steve harrington'}
        self.assertEqual(self.inbox.add([gif('a'), gif('b')], by), 2)
        self.assertEqual(self.inbox.add([gif('a'), gif('c')], by), 1)
        self.inbox.dismiss(['b'])
        self.assertEqual(self.inbox.add([gif('b')], by), 0, 'dismissed GIFs never come back')
        self.assertEqual([i['id'] for i in self.inbox.pending()], ['a', 'c'])

    def test_keep_returns_links_and_records_the_face_vote(self):
        by = {'kind': 'hook', 'label': 'the drop hits', 'query': 'kevin durant', 'face': 'kevin durant', 'moods': ['hyped']}
        self.inbox.add([gif('k')], by)
        kept = self.inbox.keep(['k'])
        self.assertEqual([k['url'] for k in kept], ['https://giphy.com/gifs/k'])
        self.assertEqual(self.inbox.pending(), [])
        self.assertEqual(self.inbox.votes('kevin durant'), {'kept': 1, 'dismissed': 0})

    def test_a_face_dismissed_three_times_and_never_kept_is_blocked(self):
        for n in range(3):
            self.inbox.add([gif(f'x{n}')], {'kind': 'hook', 'label': 'h', 'query': 'kevin spacey', 'face': 'kevin spacey'})
            self.inbox.dismiss([f'x{n}'])
        self.assertEqual(self.inbox.blocked_faces(), {'kevin spacey'})
        self.inbox.add([gif('y')], {'kind': 'hook', 'label': 'h', 'query': 'keanu reeves', 'face': 'keanu reeves'})
        self.inbox.keep(['y'])
        self.assertNotIn('keanu reeves', self.inbox.blocked_faces())

    def test_one_review_pass_counts_once_per_face(self):
        self.inbox.add([gif(f'r{n}') for n in range(12)], {'kind': 'hook', 'label': 'h', 'query': 'cristiano ronaldo', 'face': 'cristiano ronaldo'})
        self.inbox.dismiss([f'r{n}' for n in range(12)])
        self.assertEqual(self.inbox.votes('cristiano ronaldo'), {'kept': 0, 'dismissed': 1})
        self.assertEqual(self.inbox.blocked_faces(), set())

    def test_survives_restart_and_a_corrupt_file(self):
        self.inbox.add([gif('a')], {'kind': 'trending', 'label': 'Trending', 'query': ''})
        self.assertEqual(len(gif_inbox.Inbox(self.inbox.path).pending()), 1)
        self.inbox.path.write_text('{oops')
        self.assertEqual(gif_inbox.Inbox(self.inbox.path).pending(), [])


class PullCycle(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        root = Path(self.tmp.name);self.clock = Clock()
        self.inbox = gif_inbox.Inbox(root / 'inbox.json', clock=self.clock)
        self.budget = giphy.HourlyLimit(root / 'auto.json', 40, clock=self.clock)
        self.searched = []

    def search(self, q, offset=0):
        self.searched.append((q, offset))
        return [gif(f'{q.replace(" ", "")}{offset}{n}') for n in range(3)]

    def suggest(self, hook):
        return {'subtext': 's', 'faces': ['kevin durant', 'kevin spacey'], 'scenes': ['rave crowd'], 'moods': ['hyped'], 'queries': [], 'ai': True}

    def cycle(self, hooks=('the drop hits',), faces=('steve harrington', 'grizzly bear'), trending=None, searches=4):
        return gif_inbox.run_cycle(self.inbox, hooks=list(hooks), library=list(faces), suggest=self.suggest, search=self.search,
                                   trending=trending or (lambda: [gif('t1')]), budget=self.budget, searches=searches)

    def test_a_new_hook_is_read_once_and_its_faces_and_mood_searched(self):
        report = self.cycle()
        self.assertEqual(self.searched[:4], [('kevin durant', 0), ('kevin spacey', 0), ('rave crowd', 0), ('hyped', 0)])
        self.assertGreater(report['added'], 0)
        self.searched.clear();self.cycle()
        self.assertNotIn(('kevin durant', 0), self.searched, 'each hook is read once')

    def test_blocked_faces_are_skipped(self):
        for n in range(3):
            self.inbox.add([gif(f'z{n}')], {'kind': 'hook', 'label': 'h', 'query': 'kevin spacey', 'face': 'kevin spacey'})
            self.inbox.dismiss([f'z{n}'])
        self.cycle()
        self.assertNotIn(('kevin spacey', 0), self.searched)

    def test_library_faces_rotate_and_page_forward(self):
        self.cycle(hooks=(), searches=3)
        self.assertEqual(self.searched[:2], [('steve harrington', 0), ('grizzly bear', 0)])
        self.searched.clear();self.cycle(hooks=(), searches=2)
        self.assertEqual(self.searched, [('steve harrington', 12), ('grizzly bear', 12)], 'next page of each face')

    def test_trending_at_most_every_six_hours(self):
        calls = []
        def trending():calls.append(1);return [gif('t1')]
        self.cycle(hooks=(), faces=(), trending=trending)
        self.cycle(hooks=(), faces=(), trending=trending)
        self.assertEqual(len(calls), 1)
        self.clock.now += 6 * 3600 + 1
        self.cycle(hooks=(), faces=(), trending=trending)
        self.assertEqual(len(calls), 2)

    def test_stops_at_its_own_budget(self):
        small = giphy.HourlyLimit(Path(self.tmp.name) / 'small.json', 2, clock=self.clock)
        report = gif_inbox.run_cycle(self.inbox, hooks=['h'], library=['a', 'b', 'c'], suggest=self.suggest, search=self.search,
                                     trending=lambda: [], budget=small, searches=6)
        self.assertEqual(len(self.searched), 2)
        self.assertTrue(report['budget_reached'])

    def test_giphy_rate_limit_ends_the_cycle_quietly(self):
        def limited(q, offset=0):raise giphy.RateLimited(1200)
        report = gif_inbox.run_cycle(self.inbox, hooks=['h'], library=['a'], suggest=self.suggest, search=limited,
                                     trending=lambda: [], budget=self.budget, searches=4)
        self.assertTrue(report['budget_reached'])


if __name__ == '__main__':
    unittest.main()
