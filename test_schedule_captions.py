import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from schedule_captions import suggest_caption


class ScheduleCaptionTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.state = Path(self.directory.name) / 'state.json'
        self.house = self.post('house_one', 10)
        self.house_two = self.post('house_two', 11)
        self.garage = self.post('garage_one', 12)
        self.excluded = self.post('wetherspoons.maxxi', 13)
        self.partial = self.post('partial', 14)
        state = {
            'posting_metadata': {
                self.house: self.metadata('night drive on repeat', '#housemusic', '#newmusic', '#gta6', '#snowboardtok'),
                self.house_two: self.metadata('soundtrack for the drive', '#housemusic', '#newmusic', '#gta6'),
                self.garage: self.metadata('night drive with a garage cut', '#ukg', '#ukgarage'),
                self.excluded: self.metadata('do not copy this', '#housemusic', '#wetherspoons', '#gta6'),
                self.partial: {**self.metadata('partial post', '#housemusic', '#newmusic'), 'caption_status': 'partial'},
            },
            'post_history': [
                {'url': self.house, 'on_screen_text': 'when the GTA 6 nightclub sets the soundtrack'},
                {'url': self.house_two, 'on_screen_text': 'GTA 6 club night'},
                {'url': self.garage, 'on_screen_text': 'night drive after the club'},
                {'url': self.excluded, 'on_screen_text': 'GTA 6 club night'},
            ],
        }
        self.state.write_text(json.dumps(state))

    @staticmethod
    def post(account, identifier):
        return f'https://www.tiktok.com/@{account}/video/{identifier}'

    @staticmethod
    def metadata(caption, *hashtags):
        return {'caption_status': 'verified', 'caption': caption + ' ' + ' '.join(hashtags),
                'hashtags': hashtags}

    @patch('schedule_captions.ollama_caption', return_value='would you keep this in rotation? #snowboardtok #fakerank')
    def test_same_hook_different_genre_and_grounded_evidence(self, mock):
        hook = 'GTA 6 nightclub on a night drive'
        deep = suggest_caption(hook, 'Unreleased track', 'deep house', self.state)
        ukg = suggest_caption(hook, 'Unreleased track', 'UK garage', self.state)
        self.assertEqual(deep['hashtags'][:2], ['#housemusic', '#deephouse'])
        self.assertEqual(ukg['hashtags'][:2], ['#ukg', '#ukgarage'])
        self.assertNotIn('#housemusic', ukg['hashtags'])
        self.assertNotIn('#ukg', deep['hashtags'])
        self.assertIn('#gta6', deep['hashtags'])
        self.assertEqual(len(deep['hashtags']), 5)
        self.assertEqual(deep['hashtags'][-2:], ['#holypeak', '#fyp'])
        self.assertEqual(deep['tag_evidence']['#housemusic']['accounts'], ['house_one', 'house_two'])
        self.assertNotIn(self.excluded, deep['sources'])
        self.assertNotIn(self.partial, deep['sources'])
        self.assertNotIn('#', deep['caption'])
        self.assertNotIn('do not copy this', str(mock.call_args_list))

    @patch('schedule_captions.ollama_caption', return_value='back in rotation')
    def test_unknown_and_broad_genre_do_not_infer_subgenre(self, mock):
        broad = suggest_caption('snowboarding on a night drive', 'Track', 'house', self.state)
        unknown = suggest_caption('snowboarding on a night drive', 'Track', '', self.state)
        self.assertIn('#housemusic', broad['hashtags'])
        for result in (broad, unknown):
            self.assertNotIn('#deephouse', result['hashtags'])
            self.assertNotIn('#ukg', result['hashtags'])
            self.assertNotIn('#gta6', result['hashtags'])
            self.assertNotIn('#snowboardtok', result['hashtags'])

    @patch('schedule_captions.ollama_caption', return_value='new single drops Friday, presave at @someone')
    def test_unsupported_claims_are_rejected(self, mock):
        with self.assertRaisesRegex(ValueError, 'release claim|account mention'):
            suggest_caption('check the track', 'Untitled', 'house', self.state)

    @patch('schedule_captions.ollama_caption', return_value='the club has a new favorite')
    def test_one_account_one_vote_and_relative_views_tiebreak(self, mock):
        state = json.loads(self.state.read_text())
        duplicate = self.post('house_one', 15)
        state['posting_metadata'][duplicate] = self.metadata('new tune', '#housemusic', '#newmusic')
        state['post_history'] = [
            {'url': url, 'published_at': '2026-11-15T08:00:00-05:00', 'on_screen_text': 'night drive'}
            for url in [self.house, self.house_two, duplicate]
        ]
        state['metric_observations'] = [
            {'url': url, 'date': '2026-11-16T10:00:00-05:00', 'views': views}
            for url, views in [(self.house, 50), (duplicate, 100), (self.house_two, 1000)]
        ]
        self.state.write_text(json.dumps(state))
        result = suggest_caption('night drive', 'Track', 'house', self.state)
        self.assertEqual(result['sources'][0], duplicate)
        self.assertEqual(result['tag_evidence']['#newmusic']['accounts'], ['house_one', 'house_two'])
