import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from types import SimpleNamespace
import clipping_queue as q


class QueueTests(unittest.TestCase):
    def test_recursive_scan_ignores_exports_hidden_and_partial(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            names = ['a/one.MP4', 'b/nested/two.mov', 'a/clips/export.mp4', 'a/_CLIPS/manual.mp4',
                     '.hidden/three.mp4', 'a/._four.mp4', 'a/five.partial.mp4', 'notes.txt']
            for name in names:
                p = root / name
                p.parent.mkdir(parents=True, exist_ok=True)
                p.touch()
            self.assertEqual([str(p.relative_to(root)) for p in q.scan(root)], names[:2])

    def test_failure_continues_then_resume_revalidates_completed(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp).resolve()
            root = base / 'input'
            root.mkdir()
            sources = [root / 'bad.mp4', root / 'good.mp4']
            for p in sources:
                p.touch()
            output = base / 'analysis'
            calls = []
            def analyze(args):
                if args.source.name == 'bad.mp4':
                    raise RuntimeError('unreadable source')
                folder = args.output / 'good'
                folder.mkdir(parents=True, exist_ok=True)
                (folder / 'scenes.json').write_text(json.dumps({'scenes': []}))
                return folder
            with patch.object(q.clipper, 'ROOT', base), patch.object(q, 'location', return_value=output), \
                 patch.object(q.subprocess, 'run', return_value=SimpleNamespace(returncode=1)), \
                 patch.object(q.library, 'update'), patch.object(q.clipper, 'analyze', side_effect=analyze), \
                 patch.object(q.clipper, 'export', side_effect=lambda args: calls.append(args.output)):
                (base / 'output').mkdir()
                with self.assertRaisesRegex(RuntimeError, 'Retry failed'):
                    q.process(root, sources)
                state = json.loads((output / 'run.json').read_text())
                self.assertEqual([r['status'] for r in state['records']], ['failed', 'complete'])
                q.process(root, [sources[1]])
                self.assertEqual(len(calls), 2)
                self.assertEqual(calls[0], root / 'clips' / 'good')
                self.assertEqual(len(json.loads((output / 'run.json').read_text())['records']), 2)

    def test_legacy_batch_blocks_duplicate_processing(self):
        with patch.object(q.subprocess, 'run', return_value=SimpleNamespace(returncode=0)):
            with self.assertRaisesRegex(RuntimeError, 'still running'):
                q.process('/unused', [])


if __name__ == '__main__':
    unittest.main()
