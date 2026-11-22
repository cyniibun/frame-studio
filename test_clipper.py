import unittest
import argparse
import json
from pathlib import Path
import tempfile
from unittest.mock import patch
from clipper import validate_segments, validate_boundaries, excluded_scene, export_batch


class TimelineTests(unittest.TestCase):
    def test_batch_export_refuses_shared_source_destinations_before_rendering(self):
        with tempfile.TemporaryDirectory() as directory:
            folder = Path(directory)
            records = []
            for name in ('one', 'two'):
                source = folder / name
                source.mkdir()
                (source / 'scenes.json').write_text(json.dumps({'export_directory': str(folder / 'shared')}))
                records.append({'video': name, 'status': 'complete', 'review_snapshot': str(source / 'review.html')})
            batch = folder / 'batch.json'
            batch.write_text(json.dumps({'records': records}))
            with patch('clipper.export') as render, self.assertRaises(ValueError):
                export_batch(argparse.Namespace(manifest=batch))
            render.assert_not_called()

    def test_excludes_black_text_cards_without_discarding_normal_scenes(self):
        self.assertTrue(excluded_scene({'title': 'Black screen with text overlay'}))
        self.assertTrue(excluded_scene({'title': 'Uploader intro', 'render': False}))
        self.assertFalse(excluded_scene({'title': 'Night conversation in black car'}))
        self.assertFalse(excluded_scene({'title': 'Text message conversation'}))
        self.assertTrue(excluded_scene({'title': 'Opening scene', 'content_type': 'text_card'}))
        self.assertTrue(excluded_scene({'title': 'Title Card', 'reason': 'Song credits'}))
        self.assertTrue(excluded_scene({'title': 'Scene End', 'reason': 'Black screen indicates end.'}))
        self.assertFalse(excluded_scene({'title': 'Locker Room Prep', 'reason': 'Scene shifts from text intro to hockey player tying skates.'}))

    def test_rejects_model_invented_shot_ids(self):
        with self.assertRaises(ValueError):
            validate_boundaries({'boundaries': [{'shot_id': 999, 'title': 'Scene',
                                                'reason': 'New setting', 'confidence': .9}]}, {0, 1, 2})

    def test_rejects_uncalculable_confidence(self):
        with self.assertRaises(ValueError):
            validate_boundaries({'boundaries': [{'shot_id': 1, 'title': 'Scene',
                                                'reason': 'New setting', 'confidence': float('nan')}]}, {1})

    def test_complete_timeline(self):
        validate_segments([{'start': 0, 'end': 4.2}, {'start': 4.2, 'end': 10}], 10)

    def test_rejects_gaps_overlaps_and_invalid_numbers(self):
        for scenes in [
            [{'start': 0, 'end': 4}, {'start': 5, 'end': 10}],
            [{'start': 0, 'end': 6}, {'start': 5, 'end': 10}],
            [{'start': 0, 'end': float('nan')}],
            [{'start': 0, 'end': 11}],
            [{'start': 0, 'end': 9}],
            [],
        ]:
            with self.subTest(scenes=scenes), self.assertRaises(ValueError):
                validate_segments(scenes, 10)



class ClipBitrateTests(unittest.TestCase):
    def test_bitrate_scales_with_source_pixels(self):
        import clipper
        self.assertEqual(clipper.clip_bitrate(1920, 1080), '8M')     # unchanged for 1080p sources
        self.assertEqual(clipper.clip_bitrate(1280, 720), '8M')      # never below the old rate
        self.assertEqual(clipper.clip_bitrate(2560, 1440), '14M')
        self.assertEqual(clipper.clip_bitrate(3840, 2160), '32M')    # 4K keeps its detail for 9:16 crops
        self.assertEqual(clipper.clip_bitrate(7680, 4320), '40M')    # capped
        self.assertEqual(clipper.clip_bitrate(1080, 1920), '8M')     # orientation doesn't matter

    def test_hardware_export_uses_the_scaled_bitrate(self):
        import json, tempfile
        from types import SimpleNamespace
        import clipper
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp); source = root / 'source.mp4'; source.touch()
            plan = root / 'scenes.json'
            clipper.save(plan, {'source': clipper.signature(source), 'duration': 2, 'scenes': [{'start': 0, 'end': 2, 'title': 'One'}]})
            commands = []
            def encode(command):
                commands.append(command); Path(command[-1]).write_bytes(b'video')
            args = SimpleNamespace(manifest=plan, output=root / 'clips', limit=0, jobs=1, encoder='h264_videotoolbox', mute=True)
            probe = {'streams': [{'codec_type': 'video', 'width': 3840, 'height': 2160}], 'format': {'duration': 2}}
            with patch.object(clipper, 'log'), patch.object(clipper, 'run', side_effect=encode), patch.object(clipper, 'probe', return_value=probe):
                clipper.export(args)
            self.assertEqual(commands[0][commands[0].index('-b:v') + 1], '32M')

if __name__ == '__main__':
    unittest.main()
