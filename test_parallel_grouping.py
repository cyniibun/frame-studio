import json
from pathlib import Path
import tempfile
import threading
import unittest
from types import SimpleNamespace
from unittest.mock import patch
import clipper


class ParallelGroupingTests(unittest.TestCase):
    def test_two_batches_overlap_and_merge_in_order_with_context_and_resume(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            source = root / 'film.mp4'
            source.touch()
            shots = [{'id': i, 'start': i * 2, 'end': (i + 1) * 2} for i in range(25)]
            args = SimpleNamespace(source=source, output=root/'out', profile='scenic', model='test',
                                   confidence=.65, regroup=False, retranscribe=False, pilot=False,
                                   language='auto', grouping_workers=2)
            gate = threading.Barrier(2)
            calls = []
            lock = threading.Lock()
            def group(visible, dialogue, board, model, targets, profile):
                with lock:
                    calls.append(targets[0])
                if targets[0] < 24 and not args.pilot:
                    gate.wait(timeout=1)
                expected = {0: list(range(14)), 12: list(range(10,25)), 24: list(range(22,25))}
                self.assertEqual([s['id'] for s in visible], expected[targets[0]])
                return [{'shot_id': targets[0], 'title': str(targets[0]), 'reason': 'test', 'confidence': 1}]
            def encode(command):
                Path(command[-1]).write_bytes(b'preview')
            with patch.object(clipper, 'probe', return_value={'streams': [], 'format': {'duration': 50}}), patch.object(clipper, 'run', side_effect=encode), patch.object(clipper, 'detect_shots', return_value=shots), patch.object(clipper, 'make_board'), patch.object(clipper, 'group_batch', side_effect=group), patch.object(clipper, 'review'):
                folder = clipper.analyze(args)
                scenes = json.loads((folder/'scenes.json').read_text())['scenes']
                self.assertEqual([(s['start'], s['end']) for s in scenes], [(0,24),(24,48),(48,50)])
                (folder/'scenes.json').unlink()
                clipper.analyze(args)
                self.assertEqual(sorted(calls), [0,12,24])
                args.pilot = True
                args.regroup = True
                clipper.analyze(args)
                self.assertEqual(sorted(calls), [0,0,12,24])


if __name__ == '__main__':
    unittest.main()
