"""Review renders: full-size, export-pipeline renders for the Review feed, kept with the draft (never in Frame Exports)."""
import json
import os
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import assembly
import assembly_worker
import clipper
import clipping_app as app


def value(args, flag): return args[args.index(flag) + 1]


class ReviewEncodeTests(unittest.TestCase):
    def test_review_renders_are_fast_but_sharp(self):
        review = assembly_worker.final_encode_args(False, review=True)
        self.assertEqual((value(review, '-preset'), value(review, '-crf')), ('veryfast', '20'))
        self.assertNotIn('-maxrate', review)
        self.assertEqual(value(review, '-colorspace'), 'bt709')
        # The plain preview keeps its old settings.
        self.assertEqual(value(assembly_worker.final_encode_args(False), '-crf'), '26')


class ReviewWorkerTests(unittest.TestCase):
    def test_review_render_is_1080_by_1920_and_stays_with_the_draft(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            clip, song = tmp / 'clip.mp4', tmp / 'song.wav'
            subprocess.run(['ffmpeg', '-v', 'error', '-f', 'lavfi', '-i', 'testsrc=s=640x360:r=30:d=2', '-pix_fmt', 'yuv420p', str(clip)], check=True)
            subprocess.run(['ffmpeg', '-v', 'error', '-f', 'lavfi', '-i', 'sine=f=440:d=2', str(song)], check=True)
            store = assembly.Store(tmp / 'assembly')
            d = store.create({'title': 'Review size', 'hook': 'Sharp hook text',
                              'audio': {'source': clipper.signature(song), 'section': {'name': 'x', 'start': 0, 'end': 1}, 'duration': 1, 'words': []},
                              'assets': [{'id': 'a', 'duration': 2, 'source': clipper.signature(clip)}],
                              'sequence': [{'clip_id': 'a', 'in': 0, 'frames': 30}], 'frames': 30})
            folder = store.folder(d['id'])
            clipper.save(folder / 'render.json', d)
            clipper.save(folder / 'job.json', {'phase': 'queued', 'pid': os.getpid(), 'kind': 'review', 'revision': d['revision']})
            exports = tmp / 'exports'
            with patch.object(assembly_worker, 'EXPORT_FOLDER', exports):
                assembly_worker.run(store.root, d['id'])
            job = store.job(d['id'])
            self.assertEqual(job['phase'], 'complete', job.get('message'))
            video = next(s for s in clipper.probe(folder / 'review.mp4')['streams'] if s['codec_type'] == 'video')
            self.assertEqual((video['width'], video['height']), (1080, 1920))
            manifest = json.loads((folder / 'review.json').read_text())
            self.assertEqual((manifest['revision'], manifest['file']), (d['revision'], str(folder / 'review.mp4')))
            self.assertFalse((folder / 'preview.json').exists())
            self.assertFalse(exports.exists())


class ReviewAppTests(unittest.TestCase):
    def test_review_is_a_render_kind_with_its_own_media_url(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(app, 'ROOT', Path(tmp)):
            studio = app.Studio()
            d = studio.assembly_store.create({'title': 'R', 'audio': {}, 'assets': [{'id': 'a', 'duration': 2}],
                                              'sequence': [{'clip_id': 'a', 'in': 0, 'frames': 30}], 'frames': 30})
            with patch.object(app.subprocess, 'Popen') as popen:
                popen.return_value.pid = 4242
                started = studio.assembly_job({'id': d['id'], 'revision': d['revision'], 'kind': 'review'})
            self.assertEqual(started['job']['kind'], 'review')
            folder = studio.assembly_store.folder(d['id'])
            (folder / 'review.mp4').write_bytes(b'mp4')
            app.engine.clipper.save(folder / 'review.json', {'revision': d['revision'], 'file': str(folder / 'review.mp4'), 'created': 1})
            detail = studio.assembly_detail(d['id'])
            self.assertEqual(detail['review']['url'], f'/{studio.token}/api/assembly/media/{d["id"]}/review')
            self.assertEqual(studio.assembly_media(d['id'], 'review'), (folder / 'review.mp4').resolve())
            with self.assertRaises(ValueError):
                studio.assembly_media(d['id'], 'nonsense')


if __name__ == '__main__':
    unittest.main()
