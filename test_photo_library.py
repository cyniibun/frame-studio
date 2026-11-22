import shutil
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import cv2
import numpy as np

import photo_library
from photo_library import PhotoStore


def image(path, width=480, height=360, colour=None):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    # Distinct bytes per file so duplicate detection only fires when a test means it to.
    colour = colour or tuple(int(b) for b in __import__('hashlib').sha256(str(path).encode()).digest()[:3])
    cv2.imwrite(str(path), np.full((height, width, 3), colour, np.uint8))
    return path


class PhotoCase(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.base = Path(temp.name)
        self.library = self.base / 'Library'
        self.library.mkdir()
        self.store = PhotoStore(self.base / 'output' / 'photos', library_root=self.library)
        self.calls = []

    def run_import(self, paths, aesthetic='london', name='trip'):
        return self.store.import_paths([str(p) for p in paths], aesthetic, name,
                                       lambda *call: self.calls.append(call), lambda: False)


class PhotoImportTests(PhotoCase):

    def test_outside_photos_are_copied_into_aesthetic_bank(self):
        outside = [image(self.base / 'Downloads' / f'{i}.jpg') for i in range(3)]
        result = self.run_import(outside)
        folder = self.library / '!london' / 'photos' / 'trip'
        self.assertEqual(sorted(p.name for p in folder.iterdir()), ['0.jpg', '1.jpg', '2.jpg'])
        self.assertTrue(all(p.is_file() for p in outside))
        bank = result['bank']
        self.assertEqual(bank['aesthetic'], '!london')
        self.assertEqual(result['imported'], 3)
        for key in bank['photo_ids']:
            self.assertEqual(Path(self.store.photo(key)['path']).parent, folder.resolve())
        self.assertEqual(sorted(result['copied_sources']), sorted(outside))
        self.assertEqual(self.calls[-1][1:], (3, 3))

    def test_library_photos_are_referenced_in_place(self):
        inside = [image(self.library / '!vlogs' / 'trip' / f'{i}.png') for i in range(2)]
        result = self.run_import([self.library / '!vlogs' / 'trip'], aesthetic='ignored')
        self.assertEqual(result['bank']['aesthetic'], '!vlogs')
        self.assertFalse((self.library / '!ignored').exists())
        self.assertEqual({self.store.photo(k)['path'] for k in result['bank']['photo_ids']}, {str(p.resolve()) for p in inside})
        self.assertEqual(result['copied_sources'], [])

    def test_duplicates_and_unsupported_are_reported(self):
        source = image(self.base / 'in' / 'a.jpg')
        (self.base / 'in' / 'notes.txt').write_text('x')
        image(self.base / 'in' / '.hidden.jpg')
        image(self.base / 'in' / 'tiny.jpg', 100, 100)
        first = self.run_import([self.base / 'in'])
        reasons = {item['name']: item['reason'] for item in first['skipped']}
        self.assertEqual(reasons, {'notes.txt': 'unsupported', '.hidden.jpg': 'hidden', 'tiny.jpg': 'too small'})
        second = self.run_import([source])
        self.assertEqual(second['duplicates'], 1)
        self.assertEqual(second['imported'], 0)
        self.assertEqual(len(list((self.library / '!london' / 'photos' / 'trip').iterdir())), 1)

    def test_refuses_when_library_missing(self):
        store = PhotoStore(self.base / 'output2', library_root=self.base / 'unplugged')
        with self.assertRaisesRegex(ValueError, 'is not available. Connect its drive'):
            store.import_paths([str(image(self.base / 'x.jpg'))], 'london', 'trip', lambda *a: None, lambda: False)
        self.assertFalse((self.base / 'output2' / 'banks.json').exists())

    def test_failed_copy_leaves_no_partial(self):
        outside = [image(self.base / 'in' / f'{i}.jpg') for i in range(2)]
        real = shutil.copyfileobj
        count = []
        def flaky(*args, **kwargs):
            count.append(1)
            if len(count) == 2:
                raise OSError('drive disconnected')
            return real(*args, **kwargs)
        with patch.object(photo_library.shutil, 'copyfileobj', flaky):
            with self.assertRaisesRegex(ValueError, '1 photo imported'):
                self.run_import(outside)
        folder = self.library / '!london' / 'photos' / 'trip'
        self.assertEqual([p.name for p in folder.iterdir()], ['0.jpg'])
        self.assertEqual(len(self.store.banks()[0]['photo_ids']), 1)

    def test_snapshot_detects_changed_file(self):
        result = self.run_import([image(self.base / 'in' / 'a.jpg')])
        key = result['bank']['photo_ids'][0]
        self.assertEqual(self.store.snapshot(key)['name'], 'a.jpg')
        path = Path(self.store.photo(key)['path'])
        path.write_bytes(path.read_bytes() + b'changed')
        with self.assertRaisesRegex(ValueError, r'Photo unavailable: a\.jpg\. Reconnect the drive or reroll this block\.'):
            self.store.snapshot(key)

    def test_aesthetics_lists_bang_folders(self):
        for name in ('!vlogs', '!London', 'Frame Exports'):
            (self.library / name).mkdir()
        self.assertEqual(self.store.aesthetics(), ['!London', '!vlogs'])

    def test_snapshots_read_records_once_and_count_missing(self):
        keys = self.run_import([image(self.base / 'in' / f'{i}.jpg') for i in range(4)])['bank']['photo_ids']
        Path(self.store.photo(keys[1])['path']).unlink()
        real = self.store._records
        calls = []
        with patch.object(self.store, '_records', side_effect=lambda: calls.append(1) or real()):
            available, missing = self.store.snapshots(keys + ['unknown'])
        self.assertEqual(len(calls), 1)
        self.assertEqual([p['id'] for p in available], [keys[0], keys[2], keys[3]])
        self.assertEqual(missing, 2)


ORIENTATION_6 = b'\xff\xe1\x00\x22Exif\x00\x00MM\x00\x2a\x00\x00\x00\x08\x00\x01\x01\x12\x00\x03\x00\x00\x00\x01\x00\x06\x00\x00\x00\x00\x00\x00'


class PhotoImageTests(PhotoCase):
    def test_exif_rotated_photo_is_upright_in_every_size(self):
        path = image(self.base / 'in' / 'turned.jpg', 480, 360)
        data = path.read_bytes()
        path.write_bytes(data[:2] + ORIENTATION_6 + data[2:])
        key = self.run_import([path])['bank']['photo_ids'][0]
        record = self.store.photo(key)
        self.assertEqual((record['width'], record['height']), (360, 480))
        for size in ('thumb', 'preview', 'render'):
            height, width = cv2.imread(str(self.store.image(key, size))).shape[:2]
            self.assertGreater(height, width, size)
        self.assertEqual(max(cv2.imread(str(self.store.image(key, 'thumb'))).shape[:2]), 240)

    @unittest.skipUnless(shutil.which('sips'), 'macOS sips required')
    def test_heic_is_converted_once(self):
        jpeg = image(self.base / 'src' / 'phone.jpg', 640, 480)
        heic = self.base / 'in' / 'phone.heic'
        heic.parent.mkdir()
        __import__('subprocess').run(['sips', '-s', 'format', 'heic', str(jpeg), '--out', str(heic)], check=True, capture_output=True)
        key = self.run_import([heic])['bank']['photo_ids'][0]
        rendered = self.store.image(key, 'render')
        self.assertEqual(rendered.read_bytes()[:2], b'\xff\xd8')
        with patch.object(photo_library.subprocess, 'run') as run:
            self.assertEqual(self.store.image(key, 'render'), rendered)
            run.assert_not_called()

    def test_render_and_preview_cover_the_frame_without_upscaling(self):
        landscape = image(self.base / 'in' / 'wide.jpg', 4000, 3000)
        portrait = image(self.base / 'in' / 'tall.jpg', 3000, 4000)
        small = image(self.base / 'in' / 'small.jpg', 800, 600)
        keys = self.run_import([landscape, portrait, small])['bank']['photo_ids']
        sizes = {}
        for key in keys:
            name = Path(self.store.photo(key)['path']).name
            for size in ('render', 'preview'):
                height, width = cv2.imread(str(self.store.image(key, size))).shape[:2]
                sizes[name, size] = (width, height)
        self.assertEqual(sizes['wide.jpg', 'render'], (2560, 1920))
        self.assertEqual(sizes['tall.jpg', 'render'], (1440, 1920))
        self.assertEqual(sizes['wide.jpg', 'preview'], (1707, 1280))
        self.assertEqual(sizes['small.jpg', 'render'], (800, 600))   # never upscaled in the cache

    def test_clear_cache_keeps_records_and_originals(self):
        source = image(self.base / 'in' / 'a.jpg')
        key = self.run_import([source])['bank']['photo_ids'][0]
        cached = self.store.image(key, 'preview')
        report = self.store.clear_cache()
        self.assertEqual(report['files'], 1)
        self.assertGreater(report['bytes'], 0)
        self.assertFalse(cached.exists())
        self.assertTrue(Path(self.store.photo(key)['path']).is_file())
        self.assertTrue(source.is_file())


if __name__ == '__main__':
    unittest.main()
