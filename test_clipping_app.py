import os
import json
from pathlib import Path
import tempfile
import threading
import unittest
from unittest.mock import patch
from http.server import ThreadingHTTPServer
import urllib.request
import urllib.error
import cv2
import numpy as np
import clipping_app as app


class StudioTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name).resolve()
        self.folder = self.root / 'output' / 'archive'
        self.folder.mkdir(parents=True)
        self.source = self.root / 'input' / 'a.mp4'
        self.source.parent.mkdir()
        self.source.touch()
        image = np.zeros((204, 1280, 3), dtype=np.uint8)
        image[:180, :320] = [0, 0, 255]
        image[:180, 320:640] = [0, 255, 0]
        cv2.imwrite(str(self.folder / 'board_000.jpg'), image)
        (self.folder / 'preview.mp4').write_bytes(b'0123456789')
        (self.folder / 'scenes.json').write_text(json.dumps({'source': {'path': str(self.source)},
            'duration': 2, 'scenes': [{'start': 0, 'end': 1, 'title': 'First'},
                                     {'start': 1, 'end': 2, 'title': 'Second'}]}))
        (self.folder / 'shots.json').write_text(json.dumps([{'id': 0, 'start': 0, 'end': 1}, {'id': 1, 'start': 1, 'end': 2}]))
        batch = self.root / 'output' / 'batches' / 'example'
        batch.mkdir(parents=True)
        (batch / 'batch.json').write_text(json.dumps({'label': 'Archive', 'records': [{'review': str(self.folder / 'review.html'), 'status': 'complete'}]}))
        self.patcher = patch.object(app, 'ROOT', self.root)
        self.patcher.start()
        self.studio = app.Studio()

    def tearDown(self):
        self.patcher.stop()
        self.tmp.cleanup()

    def test_stopped_queue_survives_reopen_and_restores_exact_selection(self):
        output = self.root/'output'/'queues'/'last'
        output.mkdir(parents=True)
        request = {'root': str(self.source.parent), 'videos': [str(self.source)],
                   'profile': 'auto', 'device': 'cpu', 'modes': {str(self.source): 'movie_edit'}}
        (output/'desktop_request.json').write_text(json.dumps(request))
        (output/'run.json').write_text(json.dumps({'records': []}))
        studio = app.Studio()
        snapshot = studio.status()
        self.assertEqual(snapshot['phase'], 'stopped')
        self.assertEqual(snapshot['resume'], request)
        with patch.object(studio, 'start') as start:
            studio.resume()
            self.assertIn(str(self.source), studio.scanned)
            self.assertEqual(start.call_args.args, ([str(self.source)], 'auto', 'cpu', {str(self.source): 'movie_edit'}))

    def test_resume_skips_completed_sources_removed_from_drive(self):
        output = self.root/'output'/'queues'/'resume_missing'
        output.mkdir(parents=True)
        missing = str(self.source.parent/'removed.mp4')
        request = {'root': str(self.source.parent), 'videos': [missing, str(self.source)],
                   'profile': 'auto', 'device': 'cpu',
                   'modes': {missing: 'vlog', str(self.source): 'movie_edit'}}
        (output/'desktop_request.json').write_text(json.dumps(request))
        (output/'run.json').write_text(json.dumps({'records': [
            {'source': missing, 'profile': 'vlog', 'export_status': 'complete'}]}))
        studio = app.Studio()
        with patch.object(studio, 'start') as start:
            studio.resume()
            self.assertEqual(start.call_args.args[0], [str(self.source)])
            self.assertEqual(start.call_args.args[3], {str(self.source): 'movie_edit'})
        (output/'run.json').write_text(json.dumps({'records': []}))
        with self.assertRaisesRegex(ValueError, 'Unfinished source is missing'):
            studio.resume()

    def test_warm_bank_does_not_hold_the_app_lock_while_reading(self):
        seen = []
        real = self.studio.exported_clips
        def reading(item):
            acquired = self.studio.lock.acquire(blocking=False)   # another thread must be able to take the lock
            seen.append(acquired)
            if acquired: self.studio.lock.release()
            return real(item)
        with patch.object(self.studio, 'exported_clips', side_effect=reading):
            worker = threading.Thread(target=self.studio.warm_bank); worker.start(); worker.join()
        self.assertTrue(seen and all(seen))

    def test_clip_bank_uses_saved_exports_and_stable_file_identity(self):
        item = next(iter(self.studio.items.values()))
        dest = self.root/'external';dest.mkdir()
        files=[]
        for name in ('first.mp4','second.mp4'):
            path=dest/name;path.write_bytes(b'video');files.append(str(path))
        (dest/'export.json').write_text(json.dumps({'source':item['plan']['source'],'files':files}))
        item['clips']=str(dest)
        with patch.object(self.studio,'reload'):
            bank=self.studio.bank()
            self.assertEqual(len(bank),2)
            first=bank[0]['id']
            self.assertEqual(bank[0]['title'],'First')
            self.assertEqual(bank[0]['tags'], [])
            # Created is when the export list was written, read from the cache without another stat.
            self.assertAlmostEqual(bank[0]['created'], (dest/'export.json').stat().st_mtime, places=3)
            self.studio.save_clip_tags({'id': first, 'tags': [' NFL ', 'Celebration dance']})
            self.assertEqual(self.studio.bank()[0]['tags'], ['nfl', 'celebration dance'])
            with self.assertRaises(ValueError):
                self.studio.save_clip_tags({'id': '../outside', 'tags': ['invalid']})
            self.assertIn('/bank-clip/'+first,bank[0]['clip'])
            self.assertEqual(self.studio.bank_clip(first),Path(files[0]))
            Path(files[1]).unlink()
            self.assertEqual([c['id'] for c in self.studio.bank()],[first])
            self.assertEqual(Path(files[0]).read_bytes(),b'video')
            replacements=[]
            for name in ('new0.mp4','new1.mp4'):
                path=dest/name;path.write_bytes(b'new');replacements.append(str(path))
            (dest/'export.json').write_text(json.dumps({'source':item['plan']['source'],'files':replacements}))
            with self.assertRaises(ValueError):self.studio.bank_clip(first)

    def test_clip_thumbnail_uses_export_without_creating_preview_files(self):
        video=self.root/'sample.mp4'
        writer=cv2.VideoWriter(str(video),cv2.VideoWriter_fourcc(*'mp4v'),5,(64,36))
        for _ in range(5):writer.write(np.full((36,64,3),(0,0,255),dtype=np.uint8))
        writer.release()
        before=set(self.root.rglob('*'))
        data=app.video_thumbnail(video,video.stat().st_mtime_ns,video.stat().st_size)
        image=cv2.imdecode(np.frombuffer(data,np.uint8),cv2.IMREAD_COLOR)
        self.assertEqual(image.shape[:2],(180,320))
        self.assertGreater(int(image[90,160,2]),200)
        self.assertEqual(set(self.root.rglob('*')),before)

    def test_clip_thumbnails_are_kept_on_disk_until_the_clip_changes(self):
        video=self.root/'sample.mp4'
        writer=cv2.VideoWriter(str(video),cv2.VideoWriter_fourcc(*'mp4v'),5,(64,36))
        for _ in range(5):writer.write(np.full((36,64,3),(0,0,255),dtype=np.uint8))
        writer.release()
        stat=video.stat()
        first=app.cached_video_thumbnail(video,stat.st_mtime_ns,stat.st_size)
        with patch.object(app,'video_thumbnail',side_effect=AssertionError('decoded again')):
            self.assertEqual(app.cached_video_thumbnail(video,stat.st_mtime_ns,stat.st_size),first)
        self.assertEqual(len(list((self.root/'output'/'thumb-cache').rglob('*.jpg'))),1)
        with patch.object(app,'video_thumbnail',return_value=b'new') as decode:
            self.assertEqual(app.cached_video_thumbnail(video,stat.st_mtime_ns+1,stat.st_size),b'new')
            decode.assert_called_once()

    def test_archive_library_and_scene_thumbnails_use_saved_boards(self):
        item = self.studio.library()[0]
        detail = self.studio.detail(item['id'])
        self.assertEqual(detail['scene_count'], 2)
        self.assertEqual(len(detail['boards']), 1)
        jpg = self.studio.thumbnail(item['id'], 1)
        image = cv2.imdecode(np.frombuffer(jpg, np.uint8), cv2.IMREAD_COLOR)
        self.assertEqual(image.shape[:2], (180, 320))
        self.assertGreater(int(image[50, 50, 1]), 200)
        self.assertLess(int(image[50, 50, 2]), 20)
        self.assertEqual(len(list(self.folder.glob('*.jpg'))), 1)

    def test_cannot_serve_original_or_outside_generated_media(self):
        self.assertIsNone(self.studio.asset(self.source))
        self.assertIsNone(self.studio.asset(self.root / 'missing'))

    def test_start_requires_scan_and_allowed_settings(self):
        with self.assertRaisesRegex(ValueError, 'Scan a folder'):
            self.studio.start([str(self.source)], 'sports')
        self.studio.scan(self.source.parent)
        with self.assertRaisesRegex(ValueError, 'supported clipping mode'):
            self.studio.start([str(self.source)], 'anything')
        with self.assertRaisesRegex(ValueError, 'CPU or Apple GPU'):
            self.studio.start([str(self.source)], 'sports', 'invalid')

    def test_bank_keeps_clips_whose_names_use_another_unicode_form(self):
        import unicodedata
        item = next(iter(self.studio.items.values()))
        dest = self.root / 'external'; dest.mkdir()
        names = ['caf\u00e9.mp4', 'second.mp4']                       # precomposed é
        for name in names:
            (dest / name).write_bytes(b'video')
        listed = {entry.name for entry in os.scandir(dest)}
        recorded = [str(dest / unicodedata.normalize('NFD', names[0])), str(dest / names[1])]   # decomposed in export.json
        (dest / 'export.json').write_text(json.dumps({'source': item['plan']['source'], 'files': recorded}))
        item['clips'] = str(dest)
        with patch.object(self.studio, 'reload'):
            self.assertEqual(len(self.studio.bank()), 2, listed)

    def test_bank_skips_path_lookup_for_clips_missing_from_their_folder(self):
        item = next(iter(self.studio.items.values()))
        dest = self.root / 'external'; dest.mkdir()
        (dest / 'kept.mp4').write_bytes(b'video')
        missing = dest / 'deleted.mp4'
        (dest / 'export.json').write_text(json.dumps({'source': item['plan']['source'], 'files': [str(dest / 'kept.mp4'), str(missing)]}))
        item['clips'] = str(dest)
        resolved = []
        original = Path.resolve
        def spy(path, *args, **kwargs):
            resolved.append(str(path))
            return original(path, *args, **kwargs)
        with patch.object(app.Path, 'resolve', spy), patch.object(self.studio, 'reload'):
            self.assertEqual(self.studio.exported_clips(item), {0: dest / 'kept.mp4'})
        self.assertNotIn(str(missing), resolved)

    def test_saved_clip_playback_after_preview_cleanup_is_manifest_scoped(self):
        item=next(iter(self.studio.items.values()))
        clips=self.root/'external'/'clips';clips.mkdir(parents=True)
        clip=clips/'saved.mp4';clip.write_bytes(b'exported')
        item['clips']=str(clips)
        item['plan']['scenes'][0]['render']=False
        (clips/'export.json').write_text(json.dumps({'source':item['plan']['source'],'files':[str(clip)]}))
        (self.folder/'preview.mp4').unlink()
        detail=self.studio.detail(item['id'])
        self.assertIsNone(detail['preview'])
        self.assertIsNone(detail['scenes'][0]['clip'])
        self.assertEqual(detail['scenes'][1]['clip'],f'/{self.studio.token}/clip/{item["id"]}/1')
        self.assertEqual(self.studio.exported_clips(item),{1:clip})
        (clips/'export.json').write_text(json.dumps({'source':item['plan']['source'],'files':[str(self.source)]}))
        self.assertEqual(self.studio.exported_clips(item),{})

    def test_browser_folder_picker_returns_selection_and_cancel(self):
        from types import SimpleNamespace
        with patch.object(app, 'native_host', return_value=Path('/test/Frame')), patch.object(app.subprocess, 'run', return_value=SimpleNamespace(returncode=0, stdout=json.dumps(str(self.source.parent)), stderr='')) as run:
            self.assertEqual(self.studio.choose_folder()['root'], str(self.source.parent))
            self.assertEqual(run.call_args.args[0][1], '--choose-folder')
            run.return_value.stdout='null'
            self.assertIsNone(self.studio.choose_folder()['root'])
        with patch.object(self.studio, 'running', return_value=True):
            with self.assertRaisesRegex(ValueError, 'Stop the current queue'):
                self.studio.choose_folder()

    def test_http_token_and_video_range(self):
        item=next(iter(self.studio.items.values()))
        clips=self.root/'external'/'clips';clips.mkdir(parents=True)
        paths=[clips/'one.mp4',clips/'two.mp4']
        for path in paths:path.write_bytes(b'0123456789')
        item['clips']=str(clips)
        (clips/'export.json').write_text(json.dumps({'source':item['plan']['source'],'files':list(map(str,paths))}))
        detail = self.studio.detail(item['id'])
        server = ThreadingHTTPServer(('127.0.0.1', 0), app.handler_for(self.studio))
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        base = f'http://127.0.0.1:{server.server_port}'
        try:
            with self.assertRaises(urllib.error.HTTPError) as error:
                urllib.request.urlopen(base + '/api/library')
            self.assertEqual(error.exception.code, 404)
            request = urllib.request.Request(base + detail['preview'], headers={'Range': 'bytes=2-5'})
            with urllib.request.urlopen(request) as response:
                self.assertEqual(response.status, 206)
                self.assertEqual(response.read(), b'2345')
                self.assertEqual(response.headers['Content-Range'], 'bytes 2-5/10')
            request = urllib.request.Request(base + detail['scenes'][1]['clip'], headers={'Range': 'bytes=2-5'})
            with urllib.request.urlopen(request) as response:
                self.assertEqual(response.status,206)
                self.assertEqual(response.read(),b'2345')
            with self.assertRaises(urllib.error.HTTPError) as error:
                urllib.request.urlopen(base + '/' + self.studio.token + '/clip/' + item['id'] + '/99')
            self.assertEqual(error.exception.code,404)
            request = urllib.request.Request(base + '/' + self.studio.token + '/api/stop',
                data=b'{}', headers={'Origin': 'https://unrelated.example'})
            with self.assertRaises(urllib.error.HTTPError) as error:
                urllib.request.urlopen(request)
            self.assertEqual(error.exception.code, 403)
        finally:
            server.shutdown()
            server.server_close()


class BackendTests(unittest.TestCase):
    def test_mps_failure_retries_cpu(self):
        with patch.dict(app.engine.clipper.os.environ, {'CLIPPER_TRANSCRIPTION_DEVICE': 'mps'}), \
             patch.object(app.engine.clipper, '_transcribe_backend', side_effect=[RuntimeError('unavailable'), None]) as backend:
            app.engine.clipper.transcribe('request')
            self.assertEqual([call.args[1] for call in backend.call_args_list], ['mps', 'cpu'])



class YoutubeFormatTests(unittest.TestCase):
    def test_standard_quality_is_unchanged(self):
        self.assertEqual(app.youtube_formats(False, 'standard'), 'bv[ext=mp4][vcodec^=avc1][height<=1080]')
        self.assertEqual(app.youtube_formats(True, 'standard'),
                         'bv[ext=mp4][vcodec^=avc1][height<=1080]+ba[ext=m4a]/b[ext=mp4][height<=1080]')

    def test_best_quality_allows_any_mp4_codec_up_to_4k(self):
        self.assertEqual(app.youtube_formats(False, 'best'), 'bv[ext=mp4][height<=2160]')
        self.assertEqual(app.youtube_formats(True, 'best'), 'bv[ext=mp4][height<=2160]+ba[ext=m4a]/b[ext=mp4][height<=2160]')

    def test_unknown_quality_is_refused(self):
        with self.assertRaisesRegex(ValueError, 'Choose standard or best quality.'):
            app.youtube_formats(False, '8k')


class YoutubeDownloadDirTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        base = Path(self.temp.name)
        self.output, self.drive = base / 'output', base / 'Drive' / '!GTA 6'
        (self.drive / 'clips').mkdir(parents=True)
        (self.output / 'youtube-sources' / 'GTA 6').mkdir(parents=True)
        (self.output / 'youtube-sources' / 'GTA 6' / 'clips').symlink_to(self.drive / 'clips')

    def tearDown(self):
        self.temp.cleanup()

    def other_drive(self):
        real = Path.stat
        clips = (self.drive / 'clips').resolve()
        def stat(path, *args, **kwargs):
            result = real(path, *args, **kwargs)
            if Path(path) == clips:
                return os.stat_result((*result[:2], result.st_dev + 1, *result[3:]))
            return result
        return patch.object(Path, 'stat', stat)

    def test_downloads_next_to_clips_on_another_drive(self):
        with self.other_drive():
            self.assertEqual(app.youtube_download_dir(self.output, 'GTA 6'), self.drive.resolve())

    def test_same_drive_or_missing_clips_download_to_output(self):
        self.assertEqual(app.youtube_download_dir(self.output, 'GTA 6'), self.output)
        with self.other_drive():
            self.assertEqual(app.youtube_download_dir(self.output, 'new aesthetic'), self.output)

    def test_aesthetic_outside_the_source_library_downloads_to_output(self):
        with self.other_drive():
            self.assertEqual(app.youtube_download_dir(self.output, '../youtube-sources/../../Drive/!GTA 6'), self.output)


class CachedJsonTests(unittest.TestCase):
    def test_reads_once_until_the_file_changes(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'scenes.json'
            path.write_text(json.dumps({'scenes': [1]}))
            real = Path.read_text
            calls = []
            def counting(self, *args, **kwargs):
                calls.append(self); return real(self, *args, **kwargs)
            with patch.object(Path, 'read_text', counting):
                self.assertEqual(app.read_json_cached(path), {'scenes': [1]})
                self.assertEqual(app.read_json_cached(path), {'scenes': [1]})
                self.assertEqual(len(calls), 1)
                path.write_text(json.dumps({'scenes': [1, 2]}))          # rewritten: new size and time
                self.assertEqual(app.read_json_cached(path), {'scenes': [1, 2]})
                self.assertEqual(len(calls), 2)

    def test_missing_or_broken_files_return_the_default_and_are_not_cached(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'export.json'
            self.assertEqual(app.read_json_cached(path, {}), {})
            path.write_text('{broken')
            self.assertEqual(app.read_json_cached(path, {}), {})
            path.write_text('{"files": []}')
            self.assertEqual(app.read_json_cached(path, {}), {'files': []})

if __name__ == '__main__':
    unittest.main()


class RemovalTests(unittest.TestCase):
    def test_draft_removal_keeps_exports_and_blocks_active_work(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(app, 'ROOT', Path(tmp)):
            studio = app.Studio()
            store = studio.assembly_store
            draft = store.create({'title': 'Draft', 'audio': {}, 'frames': 30,
                'assets': [{'id': 'clip', 'duration': 2}],
                'sequence': [{'clip_id': 'clip', 'in': 0, 'frames': 30}]})
            folder = store.folder(draft['id'])
            export = store.root / 'exports' / 'finished.mp4'
            export.parent.mkdir()
            export.touch()
            with patch.object(store, 'job', return_value={'phase': 'running'}):
                with self.assertRaisesRegex(ValueError, 'render'):
                    studio.delete_draft(draft['id'])
            destination = Path(tmp) / 'trashed-draft'
            with patch.object(app, 'move_to_trash', side_effect=lambda path: path.rename(destination)):
                studio.delete_draft(draft['id'])
            self.assertFalse(folder.exists())
            self.assertTrue(export.exists())

    def test_audio_removal_leaves_original(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(app, 'ROOT', Path(tmp)):
            studio = app.Studio()
            source = Path(tmp) / 'song.mp3'
            source.touch()
            key = 'a' * 24
            folder = studio.audio_store.folder(key)
            folder.mkdir(parents=True)
            app.engine.clipper.save(folder / 'song.json', {'source':app.engine.clipper.signature(source)})
            with patch.object(app, 'move_to_trash', side_effect=lambda path: path.rename(Path(tmp) / 'trashed-song')):
                studio.delete_song(key)
            self.assertFalse(folder.exists())
            self.assertTrue(source.exists())
