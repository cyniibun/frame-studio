import unittest
import io
import json
from pathlib import Path
import tempfile
from unittest.mock import patch
import clipper


class GroupingTests(unittest.TestCase):
    def parse(self, decisions, ids=(12, 13, 14), compact=True):
        return clipper.parse_grouping_decisions(
            {'d' if compact else 'decisions': decisions}, list(ids), 'compact' if compact else 'legacy')

    def test_compact_normalizes_new_scenes_and_continuations(self):
        rows = self.parse([{'i': 12, 'c': 'f', 'n': True, 't': 'Play', 'r': 'New play', 'p': .9},
                           {'i': 13, 'c': 'f', 'n': False}, {'i': 14, 'c': 't', 'n': False}])
        self.assertEqual(rows[0], {'shot_id': 12, 'content_type': 'footage', 'new_scene': True,
                                   'title': 'Play', 'reason': 'New play', 'confidence': .9})
        self.assertEqual(rows[1], {'shot_id': 13, 'content_type': 'footage', 'new_scene': False})
        self.assertEqual(rows[2]['content_type'], 'text_card')

    def test_legacy_and_compact_normalize_identically(self):
        legacy = [{'shot_id': 12, 'content_type': 'footage', 'new_scene': True,
                   'title': 'Play', 'reason': 'New play', 'confidence': .9}]
        compact = [{'i': 12, 'c': 'f', 'n': True, 't': 'Play', 'r': 'New play', 'p': .9}]
        self.assertEqual(self.parse(legacy, (12,), False), self.parse(compact, (12,)))

    def test_rejects_missing_duplicate_reordered_or_unknown_targets(self):
        for ids in ([12, 13], [12, 12, 14], [13, 12, 14], [12, 13, 99], [True, 13, 14]):
            with self.subTest(ids=ids), self.assertRaises(ValueError):
                self.parse([{'i': i, 'c': 'f', 'n': False} for i in ids])

    def test_compact_request_preserves_zero_and_content_transition_boundaries(self):
        import cv2
        import numpy as np
        decisions = [{'i': 0, 'c': 'f', 'n': True, 't': 'Play', 'r': 'New play', 'p': .9},
                     {'i': 1, 'c': 'f', 'n': False}, {'i': 2, 'c': 't', 'n': False},
                     {'i': 3, 'c': 'f', 'n': False}]
        response = {'message': {'content': json.dumps({'d': decisions})}, 'eval_count': 50}
        with tempfile.TemporaryDirectory() as tmp:
            board = Path(tmp) / 'board_000.jpg'
            cv2.imwrite(str(board), np.zeros((204, 1280, 3), dtype=np.uint8))
            with patch('clipper.urllib.request.urlopen', return_value=io.BytesIO(json.dumps(response).encode())) as send:
                result = clipper.group_batch([{'id': i, 'start': i, 'end': i+1} for i in range(4)],
                                            [], board, 'model', response_format='compact')
            self.assertEqual([r['shot_id'] for r in result], [0, 2, 3])
            self.assertEqual([r['render'] for r in result], [True, False, True])
            body = json.loads(send.call_args.args[0].data)
            self.assertEqual(body['format']['required'], ['d'])
            shapes = body['format']['properties']['d']['items']['anyOf']
            self.assertEqual([list(shape['properties'])[:3] for shape in shapes], [['i', 'n', 'c'], ['i', 'n', 'c']])
            self.assertEqual(len([m for m in body['messages'] if m.get('images')]), 4)
            self.assertFalse(body['think'])
            self.assertEqual(body['options']['temperature'], 0)

    def test_rejects_malformed_decisions(self):
        valid = {'i': 12, 'c': 'f', 'n': True, 't': 'Play', 'r': 'New play', 'p': .9}
        variants = [dict(valid, c='unknown'), dict(valid, c=[]), dict(valid, n=1), dict(valid, p=float('nan')),
                    dict(valid, p=2), dict(valid, p=True), dict(valid, t=''),
                    {k:v for k,v in valid.items() if k!='r'}, 'invalid']
        for row in variants:
            with self.subTest(row=row), self.assertRaises(ValueError):
                self.parse([row], (12,))


if __name__ == '__main__':
    unittest.main()
