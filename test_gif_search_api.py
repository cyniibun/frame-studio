"""GIF search through Frame's server: the key stays server-side, the hourly cap is shown, hooks become searches."""
import io
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch


class Keys:
    def get(self, name):return 'SERVERSIDEKEY'
    def source(self, name):return 'keychain'
    def redact(self, text):return str(text).replace('SERVERSIDEKEY', '[redacted]')


def giphy_reply(url, timeout):
    return io.BytesIO(json.dumps({'data': [{'id': 'kd1', 'title': 'KD Scream', 'url': 'https://giphy.com/gifs/nba-kd-scream-kd1',
        'images': {'original': {'mp4': 'https://media.giphy.com/kd1.mp4', 'width': '480', 'height': '270'},
                   'fixed_width_small': {'webp': 'https://media.giphy.com/kd1-s.webp'}}}]}).encode())


class GifSearchAPI(unittest.TestCase):
    def setUp(self):
        import clipping_app as app
        self.tmp = tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        patcher = patch.object(app, 'ROOT', Path(self.tmp.name));patcher.start();self.addCleanup(patcher.stop)
        self.studio = app.Studio()
        self.studio.secrets = Keys()
        self.studio.giphy_fetch = giphy_reply

    def test_status_reports_where_the_key_lives_and_quota_but_never_the_key(self):
        status = self.studio.gif_status()
        self.assertEqual(status, {'key': 'keychain', 'remaining': 95, 'limit': 95})
        self.assertNotIn('SERVERSIDEKEY', json.dumps(status))

    def test_search_returns_importable_results_and_counts_quota(self):
        result = self.studio.gif_search({'q': 'kd scream'})
        self.assertEqual(result['remaining'], 94)
        clip = result['results'][0]
        self.assertEqual(clip['url'], 'https://giphy.com/gifs/nba-kd-scream-kd1', 'page link the existing GIF import accepts')
        self.assertEqual(clip['preview'], 'https://media.giphy.com/kd1-s.webp')
        self.assertNotIn('SERVERSIDEKEY', json.dumps(result))

    def test_suggest_uses_saved_ref_hooks(self):
        seen = {}
        def fake(hook, refs):seen.update(hook=hook, refs=refs);return {'subtext': 's', 'queries': ['q'], 'ai': True}
        with patch('hook_gifs.suggest', side_effect=lambda hook, refs, **_: fake(hook, refs)):
            self.assertEqual(self.studio.gif_suggest({'hook': 'the drop hits'})['queries'], ['q'])
        self.assertEqual(seen['hook'], 'the drop hits')
        self.assertIsInstance(seen['refs'], list)


if __name__ == '__main__':
    unittest.main()


class AutoPull(unittest.TestCase):
    def setUp(self):
        import clipping_app as app
        self.tmp = tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        patcher = patch.object(app, 'ROOT', Path(self.tmp.name));patcher.start();self.addCleanup(patcher.stop)
        self.studio = app.Studio()
        self.studio.secrets = Keys()
        self.studio.giphy_fetch = giphy_reply
        self.ideas = patch('hook_gifs.suggest', side_effect=lambda hook, refs, avoid=(), **_: {
            'subtext': 's', 'faces': ['kevin durant'], 'moods': ['hyped'], 'queries': ['kevin durant', 'hyped'], 'ai': True})
        self.ideas.start();self.addCleanup(self.ideas.stop)

    def test_a_cycle_reads_draft_hooks_and_fills_the_inbox(self):
        with patch.object(self.studio, 'gif_hooks', return_value=['the drop hits']), \
             patch.object(self.studio, 'gif_library', return_value=['steve harrington']):
            report = self.studio.gif_autopull_cycle()
        self.assertGreater(report['searches'], 0)
        inbox = self.studio.gif_inbox_view()
        self.assertEqual([i['id'] for i in inbox['items']], ['kd1'])
        self.assertEqual(inbox['items'][0]['found_by']['label'], 'the drop hits')
        self.assertTrue(inbox['enabled'])

    def test_switched_off_does_nothing(self):
        self.studio.gif_autopull_set({'enabled': False})
        self.assertEqual(self.studio.gif_autopull_cycle(), {'skipped': 'off'})
        self.assertFalse(self.studio.gif_inbox_view()['enabled'])

    def test_keep_imports_then_marks_kept_and_teaches(self):
        self.studio.gif_inbox.add([{'id': 'kd1', 'url': 'https://giphy.com/gifs/kd1', 'title': 'KD'}],
                                  {'kind': 'hook', 'label': 'the drop hits', 'query': 'kevin durant', 'face': 'kevin durant', 'moods': ['hyped']})
        with patch.object(self.studio, 'start_gif_import', return_value={'phase': 'running'}) as start:
            self.studio.gif_inbox_keep({'ids': ['kd1'], 'aesthetic': 'meme sources'})
        start.assert_called_once_with({'urls': ['https://giphy.com/gifs/kd1'], 'aesthetic': 'meme sources'})
        self.assertEqual(self.studio.gif_inbox_view()['items'], [])
        self.assertEqual(self.studio.gif_inbox.teaching()[0]['gif_face'], 'kevin durant')

    def test_a_failed_import_keeps_the_gif_in_the_inbox(self):
        self.studio.gif_inbox.add([{'id': 'kd1', 'url': 'https://giphy.com/gifs/kd1'}], {'kind': 'face', 'label': 'kd', 'query': 'kd'})
        with patch.object(self.studio, 'start_gif_import', side_effect=ValueError('A GIF import is already running.')):
            with self.assertRaises(ValueError):self.studio.gif_inbox_keep({'ids': ['kd1'], 'aesthetic': 'memes'})
        self.assertEqual(len(self.studio.gif_inbox_view()['items']), 1)

    def test_dismiss(self):
        self.studio.gif_inbox.add([{'id': 'a', 'url': 'u'}], {'kind': 'face', 'label': 'x', 'query': 'x'})
        self.studio.gif_inbox_dismiss({'ids': ['a']})
        self.assertEqual(self.studio.gif_inbox_view()['items'], [])
