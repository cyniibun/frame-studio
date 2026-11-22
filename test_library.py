import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import library


class BatchHistoryTests(unittest.TestCase):
    def test_review_snapshots_export_to_each_original_sources_own_folder(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            records = []
            for name in ('source_one', 'source_two'):
                folder = root / 'analysis' / name
                folder.mkdir(parents=True)
                plan = {'source': {'path': f'/media/{name}.mp4'}, 'scenes': [
                    {'start': 0, 'end': 1, 'title': 'Scene', 'reason': 'New setting', 'confidence': .9}]}
                (folder / 'scenes.json').write_text(json.dumps(plan))
                (folder / 'review.html').write_text('initial review')
                records.append({'video': f'{name}.mp4', 'status': 'complete', 'review': str(folder / 'review.html')})
            with patch.object(library, 'HOME', root / 'library'):
                library.update('batch', 'Two sources', '/media', records)
                destinations = []
                for name in ('source_one', 'source_two'):
                    plan = json.loads((root / 'library/batches/batch/reviews' / name / 'scenes.json').read_text())
                    destinations.append(plan['export_directory'])
                    self.assertEqual(Path(plan['export_directory']), root / 'analysis' / name / 'clips')
                self.assertNotEqual(*destinations)

    def test_shotlists_survive_pruning_the_live_assets(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            folder = root / 'analysis' / 'source'
            folder.mkdir(parents=True)
            plan = {'source': {'path': '/media/source.mp4'}, 'scenes': []}
            (folder / 'scenes.json').write_text(json.dumps(plan))
            (folder / 'review.html').write_text('review')
            (folder / 'board_000.jpg').write_bytes(b'contact sheet')
            (folder / 'shots.json').write_text('[]')
            with patch.object(library, 'HOME', root / 'library'):
                library.update('batch', 'Batch', '/media', [{'video': 'source.mp4',
                    'status': 'complete', 'review': str(folder / 'review.html')}])
            archived = root / 'library/batches/batch/reviews/source'
            (folder / 'board_000.jpg').unlink()
            (folder / 'shots.json').unlink()
            self.assertEqual((archived / 'board_000.jpg').read_bytes(), b'contact sheet')
            self.assertEqual((archived / 'shots.json').read_text(), '[]')

    def test_new_batch_preserves_prior_batch_and_keeps_source_folders_distinct(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            with patch.object(library, 'HOME', root):
                library.update('batch_one', 'First media', '/media/one',
                               [{'video': 'one.mp4', 'status': 'pending'}])
                first = (root / 'batches/batch_one/index.html').read_text()
                library.update('batch_two', 'Second media', '/media/two',
                               [{'video': 'two.mp4', 'status': 'pending'}])
                self.assertEqual((root / 'batches/batch_one/index.html').read_text(), first)
                self.assertEqual(set(json.loads((root / 'library.json').read_text())), {'batch_one', 'batch_two'})
                self.assertIn('batch_one/index.html', (root / 'index.html').read_text())
                self.assertIn('batch_two/index.html', (root / 'index.html').read_text())


if __name__ == '__main__':
    unittest.main()
