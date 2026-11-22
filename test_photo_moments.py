import copy
import random
import tempfile
from collections import Counter, deque
from types import SimpleNamespace
from unittest.mock import patch
import unittest
from pathlib import Path

import assembly
import photo_moments

CLIPS = [{'id': 'a', 'duration': 5}, {'id': 'b', 'duration': 5}]
MORE_CLIPS = CLIPS + [{'id': c, 'duration': 5} for c in 'cdef']
PHOTOS = [{'id': f'p{i}', 'width': 1080, 'height': 1920} for i in range(8)]


def mixed():
    return [{'clip_id': 'a', 'in': 0, 'frames': 30},
            {'type': 'flash', 'photos': ['p0', 'p1', 'p2'], 'frames': 30, 'step': 3},
            {'clip_id': 'b', 'in': 0, 'frames': 45},
            {'type': 'stack', 'photos': ['p3', 'p4', 'p5', 'p6'], 'frames': 30, 'step': 7,
             'style': 'centered', 'finish': 'border', 'finish_color': 'black'}]


class BlockModelTests(unittest.TestCase):
    def test_mixed_sequence_validates_and_reflows(self):
        seq = assembly.validate_sequence(mixed(), CLIPS, 135, PHOTOS)
        self.assertEqual([item['at'] for item in seq], [0, 30, 60, 105])
        self.assertEqual(seq[1], {'type': 'flash', 'photos': ['p0', 'p1', 'p2'], 'frames': 30, 'step': 3, 'at': 30})
        self.assertEqual(seq[3]['finish'], 'border')
        self.assertNotIn('type', seq[0])

    def test_stack_defaults_to_flat_white_centered(self):
        items = mixed()
        for key in ('style', 'finish', 'finish_color'):
            del items[3][key]
        stack = assembly.validate_sequence(items, CLIPS, 135, PHOTOS)[3]
        self.assertEqual((stack['style'], stack['finish'], stack['finish_color']), ('centered', 'flat', 'white'))

    def test_unknown_photo_is_rejected(self):
        items = mixed()
        items[1]['photos'] = ['missing']
        with self.assertRaisesRegex(ValueError, 'Choose photos from this draft.'):
            assembly.validate_sequence(items, CLIPS, 135, PHOTOS)

    def test_invalid_finish_and_timing_are_rejected(self):
        items = mixed()
        items[3]['finish'] = 'glow'
        with self.assertRaisesRegex(ValueError, 'Invalid stack finish.'):
            assembly.validate_sequence(items, CLIPS, 135, PHOTOS)
        for step in (0, 31, 2.5, True):
            items = mixed()
            items[1]['step'] = step
            with self.assertRaisesRegex(ValueError, 'Invalid photo timing.'):
                assembly.validate_sequence(items, CLIPS, 135, PHOTOS)
        items = mixed()
        items[1]['photos'] = []
        with self.assertRaisesRegex(ValueError, 'Photo blocks need 1–40 photos.'):
            assembly.validate_sequence(items, CLIPS, 135, PHOTOS)
        items = mixed()
        items[1]['type'] = 'collage'
        with self.assertRaisesRegex(ValueError, 'Unknown timeline block.'):
            assembly.validate_sequence(items, CLIPS, 135, PHOTOS)

    def test_legacy_draft_round_trips_unchanged(self):
        legacy = {'title': 'Old', 'audio': {}, 'assets': CLIPS, 'frames': 75,
                  'sequence': [{'clip_id': 'a', 'in': 0.5, 'frames': 30, 'speed': 2}, {'clip_id': 'b', 'in': 0, 'frames': 45}]}
        with tempfile.TemporaryDirectory() as tmp:
            store = assembly.Store(Path(tmp))
            draft = store.create(copy.deepcopy(legacy))
            expected = copy.deepcopy(draft['sequence'])
            saved = store.update(draft['id'], draft['revision'], {'title': 'Renamed'})
            self.assertEqual(saved['sequence'], expected)
            self.assertEqual(store.detail(draft['id'])['photo_assets'], [])

    def test_store_saves_photo_blocks(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = assembly.Store(Path(tmp))
            draft = store.create({'title': 'Mixed', 'audio': {}, 'assets': CLIPS, 'photo_assets': PHOTOS,
                                  'frames': 135, 'sequence': mixed()})
            items = copy.deepcopy(draft['sequence'])
            items[3]['finish'] = 'shadow'
            saved = store.update(draft['id'], draft['revision'], {'sequence': items})
            self.assertEqual(store.detail(draft['id'])['sequence'][3]['finish'], 'shadow')
            self.assertEqual(saved['revision'], 2)


def old_sequence(pool, frames, times, reuse=False, *, balance_banks=False):
    """assembly.sequence without photo moments (reference for the no-photos contract).
    Reuse takes the least-used eligible clip, so a reused pool cycles instead of repeating its first clip."""
    points=sorted({0,frames,*[max(0,min(frames,round(t*30))) for t in times]});used=set()
    spans=list(zip(points,points[1:]))
    if balance_banks:
        spans.sort(key=lambda span: span[0]-span[1])
    items={}
    bank_usage=Counter();clip_usage=Counter()
    for left,right in spans:
        eligible=(a for a in pool if (reuse or a['id'] not in used) and a['duration']+.0001>=(right-left)/30)
        if balance_banks:
            asset=min(eligible,key=lambda a:(bank_usage[a.get('source_id')],clip_usage[a['id']]),default=None)
        else:
            asset=min(eligible,key=lambda a:clip_usage[a['id']],default=None)
        if asset is None:raise ValueError('Clip pool cannot fill this sequence. Add more eligible clips, change the cut interval, or explicitly allow reuse.')
        items[left]={'clip_id':asset['id'],'in':0,'frames':right-left}
        used.add(asset['id']);clip_usage[asset['id']]+=1
        if balance_banks:
            bank_usage[asset.get('source_id')]+=1
    return assembly.validate_sequence([items[left] for left in sorted(items)],pool,frames)


BEATS = [i * 60 / 135 for i in range(1, 80)]


class LayoutTests(unittest.TestCase):
    def test_layout_covers_exactly_and_alternates(self):
        for seed in range(200):
            for frames in (45, 451, 900):
                for times in (BEATS, None):
                    spans = photo_moments.layout(frames, times, random.Random(seed))
                    self.assertEqual(spans[0][1], 0)
                    self.assertEqual(spans[-1][2], frames)
                    for (kind, start, end), (nxt, nstart, _) in zip(spans, spans[1:]):
                        self.assertEqual(end, nstart)
                        self.assertNotEqual(kind == 'clip', nxt == 'clip', spans)
                    self.assertIn(spans[0][0], ('clip', 'flash'))
                    self.assertTrue(all(start < end for _, start, end in spans))

    def test_spans_snap_to_beats(self):
        beats = {round(t * 30) for t in BEATS}
        for seed in range(50):
            spans = photo_moments.layout(900, BEATS, random.Random(seed), BEATS)
            for _, _, end in spans[:-1]:
                self.assertIn(end, beats)

    def test_photo_blocks_stay_near_one_second_on_a_coarse_cut_grid(self):
        bars = [t for i, t in enumerate(BEATS, 1) if i % 4 == 0]          # cut every 4 beats ≈ 1.78 s
        bar_frames, beat_frames = {round(t * 30) for t in bars}, {round(t * 30) for t in BEATS}
        for seed in range(100):
            spans = photo_moments.layout(900, bars, random.Random(seed), BEATS)
            for kind, start, end in spans[:-1]:
                if kind == 'clip':
                    self.assertIn(end, bar_frames)
                else:
                    self.assertIn(end, beat_frames)
                    self.assertLessEqual(end - start, 30 + 14, spans)
        for kind, start, end in photo_moments.layout(900, [2, 4, 6, 8], random.Random(1))[:-1]:
            if kind != 'clip':
                self.assertEqual(end - start, 30)

    def test_flashes_outnumber_stacks(self):
        kinds = Counter(k for seed in range(100) for k, _, _ in photo_moments.layout(900, BEATS, random.Random(seed)))
        self.assertGreater(kinds['flash'], kinds['stack'] * 1.5)
        self.assertGreater(kinds['stack'], 0)

    def test_steps_at_135_bpm(self):
        self.assertEqual(photo_moments.steps('flash', 30, 135), 3)
        self.assertEqual(photo_moments.steps('stack', 30, 135), 7)
        self.assertEqual(photo_moments.steps('flash', 30, None), 3)
        self.assertEqual(photo_moments.steps('stack', 30, None), 7)
        self.assertEqual(photo_moments.steps('flash', 30, 60), 6)
        self.assertEqual(photo_moments.steps('flash', 30, 300), 2)

    def test_stack_holds_three_to_five_photos(self):
        for frames in (21, 30, 60, 90):
            block = photo_moments.fill_photo_block('stack', 0, frames, [['p0', 'p1', 'p2', 'p3'], ['p4', 'p5', 'p6', 'p7']], 0, 135, random.Random(1))
            self.assertTrue(3 <= len(block['photos']) <= 5, block)
            self.assertEqual(len(set(block['photos'])), len(block['photos']))
            self.assertEqual(block['finish'], 'flat')

    def test_flashes_alternate_photo_sets(self):
        sets = [['p0', 'p1'], ['p2', 'p3']]
        first = photo_moments.fill_photo_block('flash', 0, 30, sets, 0, 135, random.Random(1))
        second = photo_moments.fill_photo_block('flash', 60, 90, sets, 1, 135, random.Random(1))
        self.assertEqual((first['photos'], second['photos']), (['p0', 'p1'], ['p2', 'p3']))

    def test_pick_sets_sizes_and_least_used(self):
        pool = [{'id': f'p{i}'} for i in range(24)]
        usage = Counter({f'p{i}': 1 for i in range(16)})
        sets = photo_moments.pick_sets(pool, usage, random.Random(0))
        self.assertEqual([len(s) for s in sets], [8, 8])
        self.assertTrue(set(sets[0]).isdisjoint(sets[1]))
        self.assertTrue(set(sets[0]) <= {f'p{i}' for i in range(16, 24)})
        self.assertEqual(photo_moments.pick_sets([{'id': 'x'}], Counter(), random.Random(0)), [['x'], ['x']])
        self.assertEqual([len(s) for s in photo_moments.pick_sets(pool[:3], Counter(), random.Random(0))], [1, 1])


class GenerationTests(unittest.TestCase):
    def make(self, photos, count=1, clips=12, use_beats=True, seed=0, missing=()):
        random.seed(seed)
        bank = {f'c{i}': {'id': f'c{i}', 'source_id': 's', 'duration': 4} for i in range(clips)}
        gone = set(missing)
        photo_store = SimpleNamespace(snapshots=lambda keys: ([{'id': k, 'width': 1080, 'height': 1920} for k in keys if k not in gone], len([k for k in keys if k in gone])))
        grid = {'bpm': 135, 'offset': 0, 'cut_beats': 1}
        audio = SimpleNamespace(detail=lambda key: {'id': key}, media=lambda key: None,
            snapshot=lambda *args: {'duration': 12, 'song_title': 'Test', 'section': {'start': 0, 'end': 12}, 'beat_grid': grid})
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        studio = SimpleNamespace(audio_store=audio, bank=lambda: bank.values(), assembly_store=assembly.Store(tmp.name), photo_store=photo_store)
        hooks = [f'hook {i}' for i in range(count)]
        with patch.object(assembly, 'asset_snapshot', side_effect=lambda _studio, key, rows: rows[key]):
            return assembly.create_draft(studio, {'clips': list(bank), 'song_id': 'song', 'section_id': 'section',
                'photos': photos, 'count': count, 'hooks': hooks, 'use_beats': use_beats, 'interval': 2, 'reuse': True}, batch=count > 1)

    def test_draft_with_photos_mixes_blocks_and_covers_section(self):
        draft = self.make([f'p{i}' for i in range(20)])
        kinds = {item.get('type', 'clip') for item in draft['sequence']}
        self.assertTrue({'clip', 'flash'} <= kinds or {'clip', 'stack'} <= kinds, kinds)
        self.assertEqual(sum(item['frames'] for item in draft['sequence']), 360)
        self.assertEqual(len(draft['photo_sets']), 2)
        self.assertEqual(draft['photo_bpm'], 135)
        self.assertEqual(sorted(p['id'] for p in draft['photo_assets']), sorted(draft['photo_sets'][0] + draft['photo_sets'][1]))
        self.assertEqual(draft['photo_skipped'], 0)

    def test_missing_photos_are_skipped_and_reported(self):
        draft = self.make([f'p{i}' for i in range(20)], missing=['p3', 'p7'])
        self.assertEqual(draft['photo_skipped'], 2)
        used = {p for item in draft['sequence'] for p in item.get('photos', [])}
        self.assertFalse(used & {'p3', 'p7'})
        with self.assertRaisesRegex(ValueError, 'None of the chosen photos are available. Reconnect the drive or re-import the photo bank.'):
            self.make(['p0'], missing=['p0'])

    def test_tiny_pool_still_covers(self):
        for photos in (['p0'], ['p0', 'p1', 'p2']):
            draft = self.make(photos)
            self.assertEqual(sum(item['frames'] for item in draft['sequence']), 360)

    def test_batch_variants_use_different_sets(self):
        drafts = self.make([f'p{i}' for i in range(24)], count=3)
        seen = [tuple(sorted(s)) for d in drafts for s in d['photo_sets']]
        self.assertEqual(len(seen), len(set(seen)))

    def test_no_photos_is_identical_to_today(self):
        pool = [{'id': f'c{i}', 'source_id': f's{i % 3}', 'duration': 1 + i % 4} for i in range(30)]
        compared = 0
        for seed in range(20):
            for balance in (False, True):
                rng = random.Random(seed)
                shuffled = pool[:]
                rng.shuffle(shuffled)
                times = sorted(rng.uniform(0, 10) for _ in range(6))
                def outcome(fn):
                    try:
                        return fn(shuffled, 300, times, True, balance_banks=balance)
                    except ValueError as error:
                        return ('error', str(error))
                self.assertEqual(outcome(assembly.sequence), outcome(old_sequence))
                compared += 1
        self.assertEqual(compared, 40)
        draft = self.make([])
        self.assertTrue(all('type' not in item for item in draft['sequence']))
        self.assertEqual(draft['photo_assets'], [])


def photo_draft():
    return {'id': 'd', 'assets': MORE_CLIPS + [{'id': 'short', 'duration': .5}], 'photo_assets': PHOTOS, 'frames': 135,
            'photo_sets': [['p0', 'p1', 'p2'], ['p3', 'p4', 'p5']], 'photo_bpm': 135, 'reuse': False,
            'cut_times': BEATS, 'sequence': assembly.validate_sequence(mixed(), CLIPS, 135, PHOTOS)}


class EditTests(unittest.TestCase):
    def test_reroll_flash_changes_photos_and_keeps_timing(self):
        random.seed(3)
        draft = photo_draft()
        seq = assembly.reroll(draft, [1])
        self.assertNotEqual(seq[1]['photos'], draft['sequence'][1]['photos'])
        self.assertEqual((seq[1]['frames'], seq[1]['step'], seq[1]['type']), (30, 3, 'flash'))
        self.assertEqual(seq[0], draft['sequence'][0])

    def test_reroll_stack_keeps_finish_and_mixed_selection_works(self):
        random.seed(4)
        draft = photo_draft()
        seq = assembly.reroll(draft, [0, 3])
        self.assertNotEqual(seq[3]['photos'], draft['sequence'][3]['photos'])
        self.assertEqual((seq[3]['finish'], seq[3]['finish_color'], len(seq[3]['photos'])), ('border', 'black', 4))
        self.assertNotEqual(seq[0]['clip_id'], 'a')

    def test_convert_round_trip_covers_exactly(self):
        random.seed(5)
        draft = photo_draft()
        draft['sequence'] = assembly.convert(draft, 0, 'stack')
        self.assertEqual(draft['sequence'][0]['type'], 'stack')
        self.assertEqual(draft['sequence'][0]['finish'], 'flat')
        draft['sequence'] = assembly.convert(draft, 0, 'clip')
        self.assertNotIn('type', draft['sequence'][0])
        self.assertEqual(draft['sequence'][0]['frames'], 30)
        draft['sequence'] = assembly.convert(draft, 3, 'flash')
        self.assertEqual(draft['sequence'][3]['type'], 'flash')
        self.assertEqual(sum(item['frames'] for item in draft['sequence']), 135)

    def test_convert_errors(self):
        draft = photo_draft()
        draft['photo_assets'] = []
        draft['sequence'] = assembly.validate_sequence([{'clip_id': 'a', 'in': 0, 'frames': 135}], CLIPS, 135)
        with self.assertRaisesRegex(ValueError, 'Add photo banks to this draft to make photo blocks.'):
            assembly.convert(draft, 0, 'flash')
        long = photo_draft()
        long['assets'] = [{'id': 'short', 'duration': .5}]
        long['sequence'] = assembly.validate_sequence([mixed()[1] | {'frames': 135}], [], 135, PHOTOS)
        with self.assertRaisesRegex(ValueError, "No clip in this draft's pool is long enough. Shorten the block or add clips."):
            assembly.convert(long, 0, 'clip')
        with self.assertRaisesRegex(ValueError, 'Choose clip, flash or stack.'):
            assembly.convert(photo_draft(), 0, 'collage')

    def test_reroll_history_ignores_photo_blocks(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = assembly.Store(Path(tmp))
            draft = store.create({'title': 'Mixed', 'audio': {}, 'assets': MORE_CLIPS, 'photo_assets': PHOTOS,
                                  'photo_sets': [['p0', 'p1'], ['p2', 'p3']], 'frames': 135, 'sequence': mixed()})
            random.seed(1)
            saved = store.update(draft['id'], draft['revision'], {'sequence': assembly.reroll(draft, [0, 1])}, track_reroll=True)
            self.assertEqual(saved['clip_history'], {'a': 1})

    def test_regenerate_keeps_photo_layout_or_clips_only(self):
        random.seed(2)
        seq = assembly.regenerate(photo_draft())
        self.assertEqual(sum(item['frames'] for item in seq), 135)
        self.assertTrue(any('type' in item for item in seq))
        legacy = photo_draft() | {'photo_assets': [], 'photo_sets': [], 'cut_times': [1, 2, 3]}
        self.assertTrue(all('type' not in item for item in assembly.regenerate(legacy)))


if __name__ == '__main__':
    unittest.main()
