import fcntl
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from types import SimpleNamespace
import clipper
import clipping_queue as queue
import clipping_modes as modes
import clip_storage as storage


class ModeTests(unittest.TestCase):
    def test_nine_modes_suggestions_overrides_and_cache_identity(self):
        self.assertEqual(len(modes.options()), 10)
        self.assertEqual(modes.suggest('/!girliepop/Paris_tour.mp4'), 'vlog')
        self.assertEqual(modes.suggest('/!movies/movie_scenepack.mp4'), 'scenepack')
        self.assertEqual(modes.suggest('/!sports/manager/handshake.mp4'), 'reaction')
        self.assertEqual(modes.suggest('/garage/BABY J B2B TYE TURNER ｜ SYBER.mp4'), 'dj_angles')
        self.assertEqual(modes.suggest('/garage/Silva_Bumpa_at_Intercell_Full_set.mp4'), 'dj_angles')
        self.assertTrue(modes.identity('performance').endswith('_v3'))
        self.assertEqual(modes.resolve(['/a.mp4'], 'auto', {'/a.mp4': 'movie_scene'}), {'/a.mp4': 'movie_scene'})
        with self.assertRaises(ValueError):
            modes.resolve(['/a.mp4'], 'auto', {'/b.mp4': 'movie_scene'})
        self.assertNotEqual(modes.identity('movie_scene'), modes.identity('movie_edit'))
        self.assertFalse(modes.speech('performance'))
        self.assertTrue(modes.speech('movie_scene'))
        self.assertEqual(modes.identity('sports'), 'sports')


    def test_fixed_grouping_does_not_reuse_old_forced_boundary_cache(self):
        self.assertGreater(clipper.GROUPING_VERSION,4)
        self.assertNotEqual(clipper.analysis_name(Path('/film.mp4'),'sports'),'film_'+__import__('hashlib').sha256(b'/film.mp4').hexdigest()[:8])

    def test_visual_mode_skips_speech_and_has_separate_analysis_folder(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            source=root/'input.mp4'
            source.write_bytes(b'video')
            args=SimpleNamespace(source=source, output=root/'analysis', profile='scenic', model='test', confidence=.65, regroup=False, retranscribe=False, pilot=False, language='auto')
            def encode(command):
                Path(command[-1]).write_bytes(b'preview')
            with patch.object(clipper, 'probe', return_value={'streams':[{'codec_type':'audio'}], 'format':{'duration':8}}), patch.object(clipper, 'run', side_effect=encode), patch.object(clipper, 'detect_shots', return_value=[{'id':0,'start':0,'end':8}]), patch.object(clipper, 'make_board'), patch.object(clipper, 'group_batch', return_value=[{'shot_id':0,'title':'Whole movement','reason':'Complete','confidence':1}]), patch.object(clipper, 'review'), patch.object(clipper.subprocess, 'run') as transcribe:
                scenic=clipper.analyze(args)
                transcribe.assert_not_called()
                self.assertTrue(scenic.name.endswith('_scenic_v1_g5'))
                args.profile='performance'
                performance=clipper.analyze(args)
                self.assertNotEqual(scenic,performance)
                self.assertEqual(json.loads((scenic/'scenes.json').read_text())['scenes'][0]['end'],8)

    def test_dj_analysis_skips_both_transcription_and_model_grouping(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);source=root/'dj.mp4';source.touch()
            def encode(command):Path(command[-1]).write_bytes(b'preview')
            args=SimpleNamespace(source=source,output=root/'out',profile='dj_angles',model='test',confidence=.65,regroup=False,retranscribe=False,pilot=False,language='auto')
            with patch.object(clipper,'probe',return_value={'streams':[{'codec_type':'audio'}],'format':{'duration':8}}), patch.object(clipper,'run',side_effect=encode), patch.object(clipper,'detect_shots',return_value=[{'id':0,'start':0,'end':8}]), patch.object(clipper,'make_board'), patch('dj_cuts.group_board',return_value=[{'shot_id':0,'title':'Camera','reason':'Angle','confidence':1,'render':True}]), patch.object(clipper,'group_batch') as ai, patch.object(clipper.subprocess,'run') as speech, patch.object(clipper,'review'):
                folder=clipper.analyze(args)
                clipper.analyze(args)
                ai.assert_not_called();speech.assert_not_called()
                self.assertEqual(json.loads((folder/'scenes.json').read_text())['model'],'opencv-orb-v2')

    def test_queue_persists_per_video_modes_and_separate_outputs(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp).resolve()
            source=root/'film.mp4'
            source.touch()
            (root/'output').mkdir()
            output=root/'output'/'queue'
            profiles=[]
            def analyze(args):
                profiles.append(args.profile)
                folder=args.output/modes.identity(args.profile)
                folder.mkdir(parents=True,exist_ok=True)
                (folder/'scenes.json').write_text(json.dumps({'scenes':[]}))
                return folder
            with patch.object(clipper,'ROOT',root), patch.object(queue,'location',return_value=output), patch.object(queue.subprocess,'run',return_value=SimpleNamespace(returncode=1)), patch.object(queue.library,'update'), patch.object(clipper,'analyze',side_effect=analyze), patch.object(clipper,'export') as export:
                queue.process(root,[source],'auto',overrides={str(source):'movie_edit'})
                queue.process(root,[source],'auto',overrides={str(source):'movie_scene'})
                self.assertEqual(profiles,['movie_edit','movie_scene'])
                self.assertNotEqual(export.call_args_list[0].args[0].output,export.call_args_list[1].args[0].output)
                records=json.loads((output/'run.json').read_text())['records']
                self.assertEqual([r['profile'] for r in records],profiles)


class QueuePruneTests(unittest.TestCase):
    def run_queue(self, keep):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp).resolve()
            source=root/'film.mp4'
            source.touch()
            (root/'output').mkdir()
            def analyze(args):
                folder=args.output/'film_scenic'
                folder.mkdir(parents=True,exist_ok=True)
                (folder/'scenes.json').write_text(json.dumps({'source':{'path':str(source)},'scenes':[]}))
                return folder
            with patch.object(clipper,'ROOT',root), patch.object(queue,'location',return_value=root/'output'/'queue'), \
                 patch.object(queue.subprocess,'run',return_value=SimpleNamespace(returncode=1)), patch.object(queue.library,'update'), \
                 patch.object(clipper,'analyze',side_effect=analyze), patch.object(clipper,'export'), \
                 patch.object(queue.frame_config,'KEEP_ANALYSIS',keep), patch.object(queue.clip_storage,'prune_after_export',return_value={'files':0,'bytes':0}) as prune:
                queue.process(root,[source],'scenic')
                return prune

    def test_queue_prunes_each_exported_source(self):
        prune=self.run_queue(False)
        self.assertEqual(prune.call_count,1)
        item=prune.call_args.args[1]
        self.assertEqual(item['status'],'complete')
        self.assertTrue(item['clips'].endswith('clips/film_scenic'))

    def test_cleanup_errors_never_fail_a_clipped_video(self):
        with tempfile.TemporaryDirectory() as tmp:
            plan=Path(tmp)/'scenes.json'
            plan.write_text('{"scenes": []}')
            with patch.object(queue.clip_storage,'prune_after_export',side_effect=RuntimeError('boom')), patch.object(clipper,'log') as log:
                queue.prune(Path(tmp),plan,Path(tmp)/'clips')
        self.assertIn('Kept analysis files: boom',log.call_args.args[0])

    def test_keep_analysis_setting_skips_pruning(self):
        self.assertEqual(self.run_queue(True).call_count,0)


class StorageTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.folder = self.root / 'output' / 'analysis'
        self.folder.mkdir(parents=True)
        self.clips = self.root / 'external' / 'clips'
        self.clips.mkdir(parents=True)
        self.clip = self.clips / '001.mp4'
        self.clip.write_bytes(b'exported video')
        for name in ('preview.mp4', 'board_000.jpg', 'scenes.json', 'source.json', 'shots.json', 'group_v4_000.json'):
            (self.folder / name).write_bytes(b'generated')
        self.plan = {'source': {'path': '/original.mp4'}, 'scenes': [{'start': 0, 'end': 2}]}
        self.item = {'id': 'test', 'status': 'complete', 'clips': str(self.clips), 'plan': self.plan, 'folder': self.folder}
        (self.clips / 'export.json').write_text(json.dumps({'source': self.plan['source'], 'files': [str(self.clip)]}))
        self.probe = patch.object(storage.clipper, 'probe', return_value={'streams': [{'codec_type': 'video'}], 'format': {'duration': 2}})
        self.probe.start()

    def tearDown(self):
        self.probe.stop()
        self.tmp.cleanup()

    def test_default_cleanup_keeps_shotlists_records_and_exports(self):
        storage.verify(self.item)
        report = storage.estimate(self.root, self.item)
        storage.clear(self.root, self.item, False, report['token'])
        self.assertFalse((self.folder / 'preview.mp4').exists())
        for name in ('board_000.jpg', 'scenes.json', 'source.json', 'shots.json'):
            self.assertTrue((self.folder / name).exists())
        self.assertTrue(self.clip.exists())

    def test_missing_exports_stale_confirmation_and_running_queue_block_deletion(self):
        report = storage.estimate(self.root, self.item, True)
        with (self.root / 'output' / '.clipping-worker.lock').open('a') as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            with self.assertRaisesRegex(ValueError, 'queue'):
                storage.clear(self.root, self.item, True, report['token'])
        with self.assertRaisesRegex(ValueError, 'changed'):
            storage.clear(self.root, self.item, True, 'old')
        self.clip.unlink()
        with self.assertRaises(OSError):
            storage.clear(self.root, self.item, True, report['token'])
        self.assertTrue((self.folder / 'preview.mp4').exists())

    def test_prune_after_export_removes_only_grouping_leftovers(self):
        for name in ('transcript.json', 'board_000.response.json', 'speech.wav'):
            (self.folder / name).write_bytes(b'generated')
        removed = storage.prune_after_export(self.root, self.item)
        self.assertEqual(removed['files'], 5)
        for name in ('preview.mp4', 'group_v4_000.json', 'transcript.json', 'board_000.response.json', 'speech.wav'):
            self.assertFalse((self.folder / name).exists(), name)
        # What the library, banks and reruns still read.
        for name in ('board_000.jpg', 'scenes.json', 'source.json', 'shots.json'):
            self.assertTrue((self.folder / name).exists(), name)
        self.assertTrue(self.clip.exists())

    def test_prune_after_export_keeps_everything_when_exports_do_not_verify(self):
        self.clip.unlink()
        with self.assertRaises(OSError):
            storage.prune_after_export(self.root, self.item)
        self.assertTrue((self.folder / 'preview.mp4').exists())
        self.assertTrue((self.folder / 'group_v4_000.json').exists())

    def test_full_cleanup_removes_images_but_never_follows_symlinks(self):
        outside = self.root / 'precious.jpg'
        outside.write_bytes(b'original')
        (self.folder / 'board_001.jpg').symlink_to(outside)
        report = storage.estimate(self.root, self.item, True)
        storage.clear(self.root, self.item, True, report['token'])
        self.assertFalse((self.folder / 'board_000.jpg').exists())
        self.assertTrue(outside.exists())


if __name__ == '__main__':
    unittest.main()
