import tempfile
import unittest
from contextlib import nullcontext
from pathlib import Path
from unittest.mock import patch

import clip_tag_worker as worker
from clip_tags import TagStore


def key(n):
    return f'{n:064x}'


def clip(n, source='set', start=0.0, category='!festivals', name='Someone | Boiler Room: London'):
    return {'id': key(n), 'source_id': source, 'start': start, 'category': category, 'source_name': name,
            'title': f'Camera view at {start}s', '_path': Path('/nowhere') / f'{n}.mp4', 'duration': 1.0}


class PlanTagging(unittest.TestCase):
    def test_big_sets_tag_every_tenth_clip_plus_the_last_and_copy_the_rest(self):
        clips = {key(n): clip(n, start=float(n)) for n in range(45)}
        tag, copy = worker.plan_tagging(clips)
        self.assertEqual([k for k, _ in tag], [key(n) for n in (0, 10, 20, 30, 40, 44)])
        self.assertEqual(len(copy), 39)
        nearest = {k: anchors[0] for k, _, anchors in copy}
        self.assertEqual(nearest[key(4)], key(0))
        self.assertEqual(nearest[key(6)], key(10))
        self.assertEqual(nearest[key(43)], key(44))

    def test_films_small_sets_and_other_banks_are_all_tagged_by_the_model(self):
        clips = {key(n): clip(n, source='film', start=float(n), category='Crime 101', name='Crime.101.2026') for n in range(60)}
        clips |= {key(100 + n): clip(100 + n, source='small', start=float(n)) for n in range(5)}
        tag, copy = worker.plan_tagging(clips)
        self.assertEqual(len(tag), 65)
        self.assertEqual(copy, [])

    def test_boiler_room_outside_the_festivals_bank_still_counts_as_a_set(self):
        clips = {key(n): clip(n, start=float(n), category='house') for n in range(40)}
        self.assertEqual(len(worker.plan_tagging(clips)[0]), 5)


class CopyAndBatch(unittest.TestCase):
    def test_copies_skip_failed_anchors_and_fall_back_to_the_model(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = TagStore(tmp)
            store.set_tags(key(2), ['dj', 'crowd'])
            counts = {'done': 0, 'tagged': 0, 'failed': 0, 'copied': 0}
            copies = [(key(5), clip(5), [key(1), key(2)]), (key(6), clip(6), [key(1)])]
            with patch.object(worker, 'tag_with_model') as model:
                worker.copy_from_anchors(store, copies, lambda: None, counts)
            self.assertEqual(store.tags(key(5)), ['dj', 'crowd'])
            self.assertIsNone(store.tags(key(6)))
            self.assertEqual(model.call_args.args[1], [(key(6), copies[1][1])])
            self.assertEqual((counts['copied'], counts['done']), (1, 1))

    def test_the_slot_is_held_across_clips_until_the_hold_time_runs_out(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = TagStore(tmp)
            clips = [(key(n), clip(n)) for n in range(5)]
            counts = {'done': 0, 'tagged': 0, 'failed': 0, 'copied': 0}
            ticks = iter([0, 1, 2, 100, 101, 102, 103, 104])
            with patch.object(worker, 'processing_slot', return_value=nullcontext()) as slot, \
                    patch.object(worker.time, 'monotonic', side_effect=lambda: next(ticks)), \
                    patch.object(worker, 'signature', return_value={'bytes': 1}), \
                    patch.object(worker, 'sample_frames', return_value=['jpg']), \
                    patch.object(worker, 'infer_tags', return_value=['dj']):
                worker.tag_with_model(store, clips, lambda: None, counts)
            self.assertEqual(slot.call_count, 2)
            self.assertEqual((counts['tagged'], counts['done']), (5, 5))
            self.assertEqual(store.tags(key(4)), ['dj'])


if __name__ == '__main__':
    unittest.main()
