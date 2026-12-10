import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import phone_handoff


class PhoneHandoffTest(unittest.TestCase):
    def test_notes_put_hook_and_caption_in_their_own_bubbles(self):
        bubbles = phone_handoff.notes({'title': 'MONEY 03', 'hook': 'she said no ', 'caption': 'old money #fyp',
                                       'slot': '2026-11-22T18:00:00-05:00', 'sound_url': 'https://www.tiktok.com/music/x-1', 'sound_start': 12.5})
        self.assertEqual(bubbles[1:], ['she said no', 'old money #fyp'])
        self.assertIn('Sun Nov 22 · 6 PM ET', bubbles[0])
        self.assertIn('start at 12.5s', bubbles[0])
        self.assertIn('hook (add with TikTok text) then caption', bubbles[0])

    def test_image_post_overview(self):
        bubbles = phone_handoff.notes({'title': 'x', 'kind': 'image', 'hook': 'h', 'caption': 'c'})
        self.assertIn('Post as a Photo · add a sound in TikTok', bubbles[0])
        self.assertEqual(bubbles[1:], ['h', 'c'])
        self.assertNotIn('Photo', phone_handoff.notes({'title': 'x', 'hook': 'h'})[0])

    def test_notes_say_when_nothing_is_saved(self):
        self.assertEqual(phone_handoff.notes({'title': 'x', 'hook': ' ', 'caption': ''})[1:], [])
        self.assertIn('no hook or caption saved', phone_handoff.notes({'title': 'x'})[0])

    def test_deliver_stages_video_in_pictures_then_sends_video_first(self):
        with tempfile.TemporaryDirectory() as tmp:
            video = Path(tmp) / 'a.mp4'
            video.write_bytes(b'mp4')
            outbox = Path(tmp) / 'outbox'
            calls = []
            with patch.object(phone_handoff, 'OUTBOX', outbox):
                result = phone_handoff.deliver(video, {'hook': 'h', 'caption': 'c'}, handle='me@example.com',
                                               run=lambda script, *args, timeout=60: calls.append(args))
            self.assertEqual((outbox / 'a.mp4').read_bytes(), b'mp4')
            self.assertEqual(calls[0], ('me@example.com', 'file', outbox / 'a.mp4'))
            self.assertEqual([c[1:] for c in calls[2:]], [('text', 'h'), ('text', 'c')])
            self.assertEqual(result['handle'], 'me@example.com')

    def test_missing_video_is_reported(self):
        with self.assertRaises(phone_handoff.PhoneError):
            phone_handoff.deliver('/nonexistent.mp4', {}, handle='x', run=lambda *a, **k: None)


if __name__ == '__main__':
    unittest.main()
