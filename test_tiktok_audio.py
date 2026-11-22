from datetime import datetime, timezone
import json
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from assembly import Store
from audio_library import AudioLibrary
from schedule import Calendar
from tiktok_audio import import_sound, sound_info, validate_url

SOUND = '7688772040882866228'
POST = '7699502676609895702'
CANONICAL = f'https://www.tiktok.com/music/After-Us-{SOUND}'
MEDIA = 'https://example.tiktokcdn.com/audio'


class TikTokAudioTests(unittest.TestCase):
    def test_post_uses_exact_sound_and_preserves_original_page(self):
        document = {'neighbor': {'id': '7650000000000000000', 'music': {'id': '7670000000000000000', 'playUrl': MEDIA}},
                    'post': {'id': POST, 'music': {'id': SOUND, 'title': 'After Us', 'authorName': 'NAVARA', 'playUrl': MEDIA}}}
        html = '<a href="' + CANONICAL + '">Sound</a><script id="SIGI_STATE">' + json.dumps(document) + '</script>'
        result = sound_info(html, f'https://www.tiktok.com/@luxuryhousemusic/video/{POST}')
        self.assertEqual((result['sound_url'], result['title'], result['artist'], result['media']),
                         (CANONICAL, 'After Us', 'NAVARA', MEDIA))

    def test_link_validation_rejects_lookalikes_and_tracks_missing_audio(self):
        self.assertEqual(validate_url(CANONICAL + '?share=tracking'), CANONICAL)
        self.assertEqual(validate_url('https://vm.tiktok.com/ZTest/'), 'https://vm.tiktok.com/ZTest/')
        for url in ('http://www.tiktok.com/music/After-Us-' + SOUND,
                    'https://tiktok.com.example.com/music/After-Us-' + SOUND,
                    'https://www.tiktok.com@evil.site/music/After-Us-' + SOUND):
            with self.assertRaises(ValueError):
                validate_url(url)
        self.assertIsNone(sound_info('', CANONICAL)['media'])

    def test_import_is_compact_deduplicated_and_propagates_to_schedule(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            library = AudioLibrary(root / 'audio')
            info = {'sound_id': SOUND, 'sound_url': CANONICAL, 'title': 'After Us', 'artist': 'NAVARA', 'media': MEDIA}

            def sample(_, path, check, report):
                subprocess.run(['ffmpeg', '-v', 'error', '-f', 'lavfi', '-i', 'sine=duration=1',
                                '-f', 'wav', str(path)], check=True)
            with patch('tiktok_audio.read_page', return_value=(info, CANONICAL)), \
                 patch('tiktok_audio.download_sound', side_effect=sample) as download:
                first = import_sound(library, CANONICAL, root/'worker.lock', lambda: None, lambda **_: None)
                second = import_sound(library, CANONICAL, root/'worker.lock', lambda: None, lambda **_: None)
                self.assertEqual(first['id'], second['id'])
                download.assert_called_once()
            self.assertTrue(first['source']['path'].endswith('.m4a'))
            song = library.update(first['id'], 0, {'sections':[{'name':'Test','start':0.1,'end':0.8}]})
            snapshot = library.snapshot(song['id'], song['sections'][0]['id'])
            self.assertEqual(snapshot['tiktok_sound_url'], CANONICAL)
            calendar = Calendar(Store(root / 'assembly'))
            name = 'example.mp4'
            calendar.remember(name, {'audio': snapshot})
            with calendar.locked() as state:
                data = state['context'][name]
                self.assertEqual((data['sound_url'], data['sound_start'], data['sound_end']), (CANONICAL, .1, .8))
                self.assertTrue(data['manual_sound'])
