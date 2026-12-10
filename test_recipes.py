import json
import tempfile
import unittest
from pathlib import Path
import assembly
import recipes
from photo_library import PhotoStore


def recipe_data(**changes):
    data = {'name': 'MONEY women grindset', 'aesthetic': 'MONEY', 'banks': ['bank:src1'], 'photo_banks': [],
            'songs': ['s1', 's2', 's3'], 'hooks': 'h1\nh2\n\nh3\nh4\nh5', 'research_fallback': False,
            'look': {'reframe': '3:4', 'film_bars': 23, 'hook_style': {**assembly.HOOK_STYLE, 'invert': True}},
            'timing': {'use_beats': False, 'interval': 2}, 'reuse': False, 'count': 2,
            'title_pattern': 'MONEY · women grindset {n} · {song}'}
    data.update(changes)
    return data


class RecipeStoreTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.store = recipes.RecipeStore(Path(self.tmp.name) / 'assembly')

    def tearDown(self):
        self.tmp.cleanup()

    def test_save_validates_and_bumps_revision(self):
        recipe = self.store.save(recipe_data())
        self.assertEqual(recipe['revision'], 1)
        self.assertEqual(recipe['hooks'], ['h1', 'h2', 'h3', 'h4', 'h5'])
        self.assertEqual(recipe['look']['reframe'], '3:4')
        self.assertEqual((recipe['used_hooks'], recipe['song_cursor'], recipe['next_n']), ([], 0, 1))
        saved = self.store.save({**recipe_data(name='Renamed'), 'id': recipe['id'], 'revision': 1})
        self.assertEqual((saved['revision'], saved['name']), (2, 'Renamed'))
        self.assertEqual(self.store.get(recipe['id'])['name'], 'Renamed')
        with self.assertRaisesRegex(ValueError, 'another window'):
            self.store.save({**recipe_data(), 'id': recipe['id'], 'revision': 1})
        with self.assertRaisesRegex(ValueError, '1–50'):
            self.store.save(recipe_data(count=51))
        with self.assertRaisesRegex(ValueError, 'Each hook must be different'):
            self.store.save(recipe_data(hooks='Same hook\nsame hook '))
        with self.assertRaisesRegex(ValueError, 'song'):
            self.store.save(recipe_data(songs=[]))

    def test_client_cannot_write_history(self):
        recipe = self.store.save({**recipe_data(), 'used_hooks': ['h1'], 'next_n': 9})
        self.assertEqual((recipe['used_hooks'], recipe['next_n']), ([], 1))

    def test_format_title(self):
        self.assertEqual(recipes.format_title('MONEY · women grindset {n} · {song}', 3, 'Gold', 'MONEY'),
                         'MONEY · women grindset 03 · Gold')
        self.assertEqual(recipes.format_title('{aesthetic} {other}', 1, 'S', 'MONEY'), 'MONEY {other}')
        self.assertEqual(len(recipes.format_title('x' * 200, 1, 'S', 'A')), 150)

    def test_hooks_tracked_by_text_across_edits(self):
        recipe = self.store.save(recipe_data(hooks='A\nB\nC'))
        self.store.advance(recipe['id'], 'A', 0)
        recipe = self.store.advance(recipe['id'], ' b ', 1)
        recipe = self.store.save({**recipe_data(hooks='c\nb\na\nD'), 'id': recipe['id'], 'revision': recipe['revision']})
        self.assertEqual(recipes.hooks_left(recipe), ['c', 'D'])
        self.assertEqual((recipe['song_cursor'], recipe['next_n']), (2, 3))

    def test_pick_hooks_refuses_when_short_and_fills_from_research(self):
        recipe = self.store.save(recipe_data(hooks='A\nB\nC'))
        recipe = self.store.advance(recipe['id'], 'A', 0)
        recipe = self.store.save({**recipe_data(hooks='A\nB\nC'), 'id': recipe['id'], 'revision': recipe['revision']})
        recipe = self.store.advance(recipe['id'], 'Used research', 1)
        with self.assertRaisesRegex(ValueError, r'^Only 2 hooks left for 4 drafts\. Add 2 more hooks or lower the count\.$'):
            recipes.pick_hooks(recipe, 4, [], '')
        research = [
            {'text': 'Old plain', 'status': 'untested adaptation', 'observed': '2026-11-01'},
            {'text': 'used research', 'status': 'untested adaptation', 'observed': '2026-11-18'},
            {'text': 'Tagged money', 'status': 'untested adaptation', 'observed': '2026-10-01', 'visual_tags': ['money']},
            {'text': 'Tested already', 'status': 'tested', 'observed': '2026-11-19'},
        ]
        recipe['research_fallback'] = True
        self.assertEqual(recipes.pick_hooks(recipe, 4, research, 'money source clip'),
                         ['B', 'C', 'Tagged money', 'Old plain'])
        with self.assertRaisesRegex(ValueError, 'Only 2 hooks left for 5 drafts'):
            recipes.pick_hooks(recipe, 5, research, 'money')

    def test_resolve_picks_up_new_bank_clips_and_reports_missing(self):
        rows = [{'id': 'a', 'source_id': 'src1'}, {'id': 'b', 'source_id': 'src2'}]
        collections = [{'id': 'col1', 'clips': ['b', 'gone']}]
        recipe = recipe_data(banks=['bank:src1', 'collection:col1', 'collection:deleted', 'bank:old'])
        ids, missing = recipes.resolve_clip_ids(recipe, rows, collections)
        self.assertEqual(ids, ['a', 'b'])
        self.assertEqual(missing, ['collection:deleted', 'bank:old'])
        ids, _ = recipes.resolve_clip_ids(recipe, rows + [{'id': 'new', 'source_id': 'src1'}], collections)
        self.assertEqual(ids, ['a', 'new', 'b'])

    def test_duplicate_keeps_used_hooks_resets_rotation(self):
        recipe = self.store.save(recipe_data())
        self.store.advance(recipe['id'], 'h1', 0)
        copy = self.store.duplicate(recipe['id'])
        self.assertNotEqual(copy['id'], recipe['id'])
        self.assertEqual(copy['name'], 'MONEY women grindset copy')
        self.assertEqual((copy['used_hooks'], copy['song_cursor'], copy['next_n']), (['h1'], 0, 1))
        reset = self.store.reset_hooks(copy['id'], copy['revision'])
        self.assertEqual(reset['used_hooks'], [])
        self.store.delete(copy['id'])
        self.assertEqual([r['id'] for r in self.store.all()], [recipe['id']])
        with self.assertRaises(ValueError):
            self.store.get(copy['id'])


class PhotoBankTests(unittest.TestCase):
    def test_ids_in_banks(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = PhotoStore(Path(tmp), library_root=Path(tmp) / 'library')
            (Path(tmp) / 'photos.json').write_text(json.dumps({'version': 1, 'photos': {
                'p1': {'bank_id': 'lw1'}, 'p2': {'bank_id': 'lw2'}, 'p3': {'bank_id': 'other'}}}))
            self.assertEqual(sorted(store.ids_in_banks(['lw1', 'lw2'])), ['p1', 'p2'])


class RunTests(unittest.TestCase):
    def setUp(self):
        import threading
        from types import SimpleNamespace
        from unittest.mock import patch
        self.threading = threading
        self.tmp = tempfile.TemporaryDirectory()
        root = Path(self.tmp.name) / 'assembly'
        self.store = recipes.RecipeStore(root)
        self.songs = {key: {'id': key, 'title': 'Song ' + key, 'revision': 1, 'duration': 10, 'source': {}, 'words': [],
                            'sections': [], 'availability': 'available'} for key in ('s1', 's2', 's3')}
        def media(key):
            if self.songs[key]['availability'] != 'available':
                raise ValueError('Song is missing or changed.')
        def detail(key):
            if key not in self.songs:
                raise ValueError('Song not found.')
            return dict(self.songs[key])
        rows = [{'id': f'c{i}', 'source_id': 'src1', 'source_name': 'MONEY source', 'title': f'clip {i}'} for i in range(30)]
        self.studio = SimpleNamespace(assembly_store=assembly.Store(root), bank=lambda: rows,
                                      audio_store=SimpleNamespace(detail=detail, media=media))
        self.runner = recipes.RecipeRunner(self.studio, self.store, lambda: [])
        patcher = patch.object(assembly, 'asset_snapshot', side_effect=lambda _s, key, bank: {'id': key, 'duration': 3})
        patcher.start()
        self.addCleanup(patcher.stop)
        self.addCleanup(self.tmp.cleanup)

    def drafts(self, job):
        return [self.studio.assembly_store.detail(key) for key in job['draft_ids']]

    def test_run_makes_n_styled_drafts_and_continues_next_run(self):
        recipe = self.store.save(recipe_data())
        job = self.runner.run_now(recipe['id'])
        self.assertEqual((job['phase'], job['made'], job['total']), ('done', 2, 2))
        drafts = self.drafts(job)
        self.assertEqual([d['hook'] for d in drafts], ['h1', 'h2'])
        self.assertEqual([d['audio']['song_title'] for d in drafts], ['Song s1', 'Song s2'])
        self.assertEqual([d['title'] for d in drafts], ['MONEY · women grindset 01 · Song s1', 'MONEY · women grindset 02 · Song s2'])
        for draft in drafts:
            self.assertEqual((draft['reframe'], draft['film_bars'], draft['hook_style']['invert']), ('3:4', 23, True))
            self.assertEqual((draft['aesthetic'], draft['hook_end']), ('MONEY', 10))
        drafts = self.drafts(self.runner.run_now(recipe['id']))
        self.assertEqual([d['hook'] for d in drafts], ['h3', 'h4'])
        self.assertEqual([d['audio']['song_title'] for d in drafts], ['Song s3', 'Song s1'])
        self.assertEqual([d['title'][-12:] for d in drafts], ['03 · Song s3', '04 · Song s1'])

    def test_run_stamps_recipe_id_on_every_draft(self):
        for extra in ({}, {'mode': 'stretchtok'}):
            recipe = self.store.save(recipe_data(**extra))
            drafts = self.drafts(self.runner.run_now(recipe['id']))
            self.assertTrue(drafts)
            for draft in drafts:
                self.assertEqual(draft['recipe_id'], recipe['id'])

    def test_run_count_override_does_not_change_saved_recipe(self):
        recipe = self.store.save(recipe_data(hooks='\n'.join(f'h{i}' for i in range(1, 8))))
        job = self.runner.run_now(recipe['id'], count=5)
        self.assertEqual((job['phase'], job['made'], job['total']), ('done', 5, 5))
        self.assertEqual(self.store.get(recipe['id'])['count'], recipe['count'])
        self.assertEqual(self.runner.run_now(recipe['id'])['made'], 2)

    def test_run_count_out_of_range_is_refused(self):
        recipe = self.store.save(recipe_data())
        for bad in (0, 51, True, '3', 2.5):
            with self.assertRaisesRegex(ValueError, 'count'):
                self.runner.run_now(recipe['id'], count=bad)
        self.assertEqual(self.runner.job()['phase'], 'idle')

    def test_stretchtok_recipe_makes_one_take_stretched_drafts(self):
        recipe = self.store.save(recipe_data(mode='stretchtok', short_clip='slow', count=3))
        self.assertEqual((recipe['mode'], recipe['short_clip']), ('stretchtok', 'slow'))
        drafts = self.drafts(self.runner.run_now(recipe['id']))
        self.assertEqual([d['hook'] for d in drafts], ['h1', 'h2', 'h3'])
        self.assertEqual([d['audio']['song_title'] for d in drafts], ['Song s1', 'Song s2', 'Song s3'])
        for draft in drafts:
            self.assertEqual((draft['mode'], draft['reframe'], draft['stretch'], draft['film_bars']), ('stretchtok', '3:4', True, 23))
            self.assertEqual(len(draft['sequence']), 1)                    # one take, no beat cuts
            self.assertEqual(draft['sequence'][0]['speed'], .5)            # 3 s clips slowed toward the 10 s songs, then trimmed
            self.assertEqual(draft['frames'], 180)
        self.assertEqual(len({d['sequence'][0]['clip_id'] for d in drafts}), 3, 'each draft uses a different clip')
        with self.assertRaisesRegex(ValueError, 'StretchTok'):
            self.store.save(recipe_data(mode='stretchtok', short_clip='bounce'))

    def test_failure_mid_run_keeps_made_drafts_and_exact_history(self):
        from unittest.mock import patch
        recipe = self.store.save(recipe_data(count=4))
        real, calls = assembly.build_variant, []
        def flaky(*args, **kwargs):
            calls.append(1)
            if len(calls) == 3:
                raise ValueError('Clip changed during inspection. Retry.')
            return real(*args, **kwargs)
        with patch.object(assembly, 'build_variant', side_effect=flaky):
            job = self.runner.run_now(recipe['id'])
        self.assertEqual((job['phase'], job['made']), ('error', 2))
        self.assertIn('Clip changed', job['message'])
        self.assertEqual(len(self.drafts(job)), 2)
        saved = self.store.get(recipe['id'])
        self.assertEqual((saved['used_hooks'], saved['song_cursor'], saved['next_n']), (['h1', 'h2'], 2, 3))

    def test_missing_song_skipped_and_all_missing_refuses(self):
        self.songs['s2']['availability'] = 'missing'
        recipe = self.store.save(recipe_data(count=3, hooks='h1\nh2\nh3\nh4\nh5\nh6'))
        job = self.runner.run_now(recipe['id'])
        self.assertEqual(job['phase'], 'done')
        self.assertEqual([d['audio']['song_title'] for d in self.drafts(job)], ['Song s1', 'Song s3', 'Song s1'])
        self.assertEqual(job['skipped_songs'], ['Song s2'])
        for song in self.songs.values():
            song['availability'] = 'missing'
        job = self.runner.run_now(recipe['id'])
        self.assertEqual((job['phase'], job['made']), ('error', 0))
        self.assertIn("None of this recipe's songs are available", job['message'])
        self.assertEqual(self.store.get(recipe['id'])['used_hooks'], ['h1', 'h2', 'h3'])

    def test_short_hooks_refuse_before_any_draft(self):
        recipe = self.store.save(recipe_data(count=6))
        job = self.runner.run_now(recipe['id'])
        self.assertEqual((job['phase'], job['made']), ('error', 0))
        self.assertEqual(job['message'], 'Only 5 hooks left for 6 drafts. Add 1 more hooks or lower the count.')
        self.assertEqual(self.studio.assembly_store.all(), [])

    def test_second_start_refused_while_running(self):
        from unittest.mock import patch
        recipe = self.store.save(recipe_data())
        release, entered, real = self.threading.Event(), self.threading.Event(), assembly.build_variant
        def slow(*args, **kwargs):
            entered.set()
            release.wait(5)
            return real(*args, **kwargs)
        with patch.object(assembly, 'build_variant', side_effect=slow):
            self.assertEqual(self.runner.start(recipe['id'])['phase'], 'running')
            entered.wait(5)
            with self.assertRaisesRegex(ValueError, 'A recipe is already running.'):
                self.runner.start(recipe['id'])
            release.set()
            self.runner.thread.join(5)
        self.assertEqual(self.runner.job()['phase'], 'done')

    def test_cancel_stops_between_drafts(self):
        from unittest.mock import patch
        recipe = self.store.save(recipe_data(count=3))
        real = assembly.build_variant
        def cancelling(*args, **kwargs):
            self.runner.cancel()
            return real(*args, **kwargs)
        with patch.object(assembly, 'build_variant', side_effect=cancelling):
            job = self.runner.run_now(recipe['id'])
        self.assertEqual((job['phase'], job['made']), ('cancelled', 1))
        self.assertEqual(self.store.get(recipe['id'])['used_hooks'], ['h1'])


if __name__ == '__main__':
    unittest.main()
