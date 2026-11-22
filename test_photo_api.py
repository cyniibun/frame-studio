import json
from http.server import ThreadingHTTPServer
from pathlib import Path
import tempfile
import threading
import time
import unittest
import urllib.error
import urllib.request
from unittest.mock import patch

import cv2
import numpy as np

import clipping_app as app
from photo_library import PhotoStore


def image(path, seed):
    path.parent.mkdir(parents=True, exist_ok=True)
    cv2.imwrite(str(path), np.full((360, 480, 3), (seed * 40 % 255, 90, 200), np.uint8))
    return path


class PhotoApiTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        patcher = patch.object(app, 'ROOT', self.root)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.library = self.root / 'Library'
        self.library.mkdir()
        self.studio = app.Studio()
        self.studio.photo_store = PhotoStore(self.root / 'output' / 'photos', library_root=self.library)
        self.outside = [image(self.root / 'Downloads' / f'{i}.jpg', i) for i in range(3)]

    def wait(self):
        deadline = time.monotonic() + 10
        while time.monotonic() < deadline:
            job = self.studio.photo_import_status()
            if job['phase'] != 'running':
                return job
            time.sleep(.02)
        self.fail('import did not finish')

    def start(self, paths, **extra):
        return self.studio.start_photo_import({'paths': [str(p) for p in paths], 'aesthetic': 'london', 'name': 'trip', **extra})

    def make_photo_draft(self):
        photos = [{'id': f'p{i}', 'width': 1080, 'height': 1920} for i in range(3)]
        return self.studio.assembly_store.create({'title': 'Flash first', 'audio': {'song_title': 'Song'}, 'frames': 60,
            'assets': [{'id': 'c', 'duration': 5}], 'photo_assets': photos,
            'sequence': [{'type': 'flash', 'photos': ['p0', 'p1'], 'frames': 30, 'step': 3}, {'clip_id': 'c', 'in': 0, 'frames': 30}]})

    def test_drafts_list_survives_a_flash_first_draft(self):
        self.make_photo_draft()
        listed = self.studio.assembly_list()
        self.assertEqual((listed[0]['cover_clip'], listed[0]['cut_count']), ('c', 2))

    def test_clip_delete_survives_photo_drafts(self):
        self.make_photo_draft()
        with patch.object(self.studio, 'bank', return_value=[]):
            result = self.studio.delete_selected_clips({'clips': ['a' * 64]})
        self.assertEqual(result['failed'][0]['error'], 'Clip is unavailable. Refresh the clip bank.')

    def test_bank_aesthetics_route_serves_folder_mapping(self):
        server = ThreadingHTTPServer(('127.0.0.1', 0), app.handler_for(self.studio))
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.shutdown)
        url = f'http://127.0.0.1:{server.server_port}/{self.studio.token}/api/bank-aesthetics'
        with urllib.request.urlopen(url) as response:
            self.assertEqual(json.loads(response.read()), {})
        (self.root / 'output' / 'bank-aesthetics.json').write_text(json.dumps({'version': 1, 'folders': {'/x/full copy': '!LONDON'}}))
        with urllib.request.urlopen(url) as response:
            self.assertEqual(json.loads(response.read()), {'/x/full copy': '!LONDON'})

    def test_import_job_reports_stage_counts_and_result(self):
        started = self.start(self.outside)
        self.assertEqual(started['phase'], 'running')
        self.assertIn('started_at', started)
        job = self.wait()
        self.assertEqual(job['phase'], 'complete', job)
        self.assertEqual((job['done'], job['total']), (3, 3))
        self.assertEqual(job['stage'], 'Photos imported')
        self.assertEqual(job['result']['imported'], 3)
        summary = self.studio.photos_summary()
        self.assertEqual(summary['banks'][0]['aesthetic'], '!london')
        self.assertEqual(len(summary['photos']), 3)
        self.assertNotIn('path', summary['photos'][0])

    def test_second_import_is_rejected_while_running(self):
        release = threading.Event()
        def slow(*args, **kwargs):
            release.wait(5)
            return {'bank': {}, 'imported': 0, 'duplicates': 0, 'skipped': [], 'copied_sources': []}
        with patch.object(self.studio.photo_store, 'import_paths', slow):
            self.start(self.outside)
            with self.assertRaisesRegex(ValueError, 'An import is already running.'):
                self.start(self.outside)
            release.set()
            self.wait()

    def test_trash_source_only_after_verified_copy(self):
        inside = image(self.library / '!london' / 'old' / 'in.jpg', 9)
        with patch.object(app, 'move_to_trash') as trash:
            self.start(self.outside, trash_source=True)
            self.assertEqual(self.wait()['phase'], 'complete')
            self.assertEqual(sorted(c.args[0] for c in trash.call_args_list), sorted(self.outside))
            trash.reset_mock()
            self.studio.start_photo_import({'paths': [str(inside)], 'aesthetic': 'x', 'name': 'old', 'trash_source': True})
            self.assertEqual(self.wait()['phase'], 'complete')
            trash.assert_not_called()

    def test_failed_import_is_reported_not_raised(self):
        with patch.object(self.studio.photo_store, 'library_root', self.root / 'unplugged'):
            self.start(self.outside)
            job = self.wait()
        self.assertEqual(job['phase'], 'error')
        self.assertIn('is not available. Connect its drive', job['message'])

    def test_choose_images_returns_paths_and_cancel(self):
        class Result:
            returncode = 0
            stdout = json.dumps(['/a/b.jpg'])
        with patch.object(app.subprocess, 'run', return_value=Result()), patch.object(app, 'native_host', return_value='host'):
            self.assertEqual(self.studio.choose_images(), {'paths': ['/a/b.jpg']})
            Result.stdout = '[]'
            self.assertEqual(self.studio.choose_images(), {'paths': []})

    def test_photo_route_serves_jpeg_and_summary(self):
        self.start(self.outside)
        self.wait()
        key = self.studio.photos_summary()['photos'][0]['id']
        server = ThreadingHTTPServer(('127.0.0.1', 0), app.handler_for(self.studio))
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.shutdown)
        base = f'http://127.0.0.1:{server.server_port}/{self.studio.token}/'
        with urllib.request.urlopen(base + f'photo/{key}/thumb') as response:
            self.assertEqual(response.headers['Content-Type'], 'image/jpeg')
            self.assertEqual(response.read()[:2], b'\xff\xd8')
            self.assertEqual(response.headers['Cache-Control'], 'private, max-age=86400')
            tag = response.headers['ETag']
        self.assertTrue(tag)
        request = urllib.request.Request(base + f'photo/{key}/thumb', headers={'If-None-Match': tag})
        with self.assertRaises(urllib.error.HTTPError) as unchanged:
            urllib.request.urlopen(request)
        self.assertEqual(unchanged.exception.code, 304)
        with urllib.request.urlopen(base + 'api/photos') as response:
            self.assertEqual(response.headers['Cache-Control'], 'no-store')
            self.assertEqual(len(json.loads(response.read())['banks']), 1)
        with urllib.request.urlopen(base + 'api/assembly/storage') as response:
            self.assertGreater(json.loads(response.read())['photo_cache_bytes'], 0)


if __name__ == '__main__':
    unittest.main()
