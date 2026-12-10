"""Giphy search stays under a self-imposed hourly cap, counts across restarts, and never leaks the key."""
import io
import json
import tempfile
import unittest
import urllib.error
from pathlib import Path

import giphy


class Clock:
    def __init__(self, now=1000.0):self.now = now
    def __call__(self):return self.now


class Keys:
    def __init__(self, key='SECRETKEY123'):self.key = key
    def get(self, name):return self.key
    def redact(self, text):return str(text).replace(self.key, '[redacted]')


class HourlyLimit(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.path = Path(self.tmp.name) / 'giphy-calls.json'
        self.clock = Clock()

    def limiter(self, limit=185):
        return giphy.HourlyLimit(self.path, limit, clock=self.clock)

    def test_default_cap_is_95_under_the_beta_keys_100(self):
        self.assertEqual(giphy.HOURLY_LIMIT, 95)

    def test_refuses_the_call_after_the_cap_and_says_when(self):
        limit = self.limiter(3)
        for _ in range(3):limit.take()
        self.assertEqual(limit.remaining(), 0)
        self.clock.now += 600
        with self.assertRaises(giphy.RateLimited) as raised:limit.take()
        self.assertAlmostEqual(raised.exception.wait, 3000, delta=1)
        self.assertIn('50 min', str(raised.exception))

    def test_window_slides(self):
        limit = self.limiter(2)
        limit.take();self.clock.now += 1800;limit.take()
        self.clock.now += 1801
        limit.take()
        self.assertEqual(limit.remaining(), 0)

    def test_count_survives_a_restart(self):
        self.limiter(5).take();self.limiter(5).take()
        self.assertEqual(self.limiter(5).remaining(), 3)

    def test_a_429_blocks_until_the_hour_is_up(self):
        limit = self.limiter(185)
        limit.block()
        with self.assertRaises(giphy.RateLimited):limit.take()
        self.clock.now += 3601
        limit.take()

    def test_corrupt_file_starts_fresh(self):
        self.path.write_text('{nope')
        self.assertEqual(self.limiter(4).remaining(), 4)


def response(payload, status=200):
    return io.BytesIO(json.dumps(payload).encode())


class Search(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.limit = giphy.HourlyLimit(Path(self.tmp.name) / 'calls.json', 2, clock=Clock())

    def test_search_returns_clips_and_counts_one_call(self):
        seen = []
        def fetch(url, timeout):
            seen.append(url)
            return response({'meta': {'status': 200}, 'data': [{'id': 'abc', 'title': 'Steve GIF', 'images': {
                'original': {'mp4': 'https://media.giphy.com/abc.mp4', 'width': '480', 'height': '270'},
                'fixed_width_small': {'webp': 'https://media.giphy.com/abc-small.webp'}}}]})
        results = giphy.search('steve stare', keys=Keys(), limit=self.limit, fetch=fetch)
        self.assertEqual(results, [{'id': 'abc', 'title': 'Steve GIF', 'mp4': 'https://media.giphy.com/abc.mp4',
                                    'preview': 'https://media.giphy.com/abc-small.webp', 'width': 480, 'height': 270,
                                    'url': 'https://giphy.com/gifs/abc'}])
        self.assertEqual(self.limit.remaining(), 1)
        self.assertTrue(seen[0].startswith('https://api.giphy.com/v1/gifs/search?'))

    def test_trending_is_one_counted_call(self):
        seen = []
        def fetch(url, timeout):
            seen.append(url)
            return response({'data': [{'id': 't', 'title': 'Trend', 'images': {'original': {'mp4': 'https://media.giphy.com/t.mp4'}}}]})
        self.assertEqual([c['id'] for c in giphy.trending(keys=Keys(), limit=self.limit, fetch=fetch)], ['t'])
        self.assertTrue(seen[0].startswith('https://api.giphy.com/v1/gifs/trending?'))
        self.assertEqual(self.limit.remaining(), 1)

    def test_no_key_is_a_clear_error_and_uses_no_quota(self):
        with self.assertRaisesRegex(ValueError, 'Keychain'):
            giphy.search('x', keys=Keys(None), limit=self.limit, fetch=None)
        self.assertEqual(self.limit.remaining(), 2)

    def test_errors_never_contain_the_key(self):
        def fetch(url, timeout):raise urllib.error.URLError(f'boom at {url}')
        with self.assertRaises(ValueError) as raised:
            giphy.search('x', keys=Keys(), limit=self.limit, fetch=fetch)
        self.assertNotIn('SECRETKEY123', str(raised.exception))

    def test_giphy_429_blocks_further_calls(self):
        def fetch(url, timeout):raise urllib.error.HTTPError(url, 429, 'Too Many Requests', {}, None)
        with self.assertRaises(giphy.RateLimited):
            giphy.search('x', keys=Keys(), limit=self.limit, fetch=fetch)
        with self.assertRaises(giphy.RateLimited):
            giphy.search('x', keys=Keys(), limit=self.limit, fetch=lambda *a, **k: self.fail('called while blocked'))

    def test_cap_reached_makes_no_request(self):
        self.limit.take();self.limit.take()
        with self.assertRaises(giphy.RateLimited):
            giphy.search('x', keys=Keys(), limit=self.limit, fetch=lambda *a, **k: self.fail('called over the cap'))


if __name__ == '__main__':
    unittest.main()
