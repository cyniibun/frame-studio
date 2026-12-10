import json
import random
import struct
import subprocess
from unittest.mock import patch
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

import assembly
import single_shot


def photo(key):
    return {'id': key, 'bank_id': 'bank', 'name': key + '.jpg', 'source': {'path': f'/x/{key}.jpg', 'bytes': 1, 'mtime_ns': 1},
            'width': 1000, 'height': 1000}


class FakePhotos:
    def __init__(self, keys):self.keys = keys
    def snapshots(self, keys):
        found = [photo(k) for k in keys if k in self.keys]
        return found, len(keys) - len(found)
    def snapshot(self, key):
        if key not in self.keys:raise ValueError('Photo unavailable.')
        return photo(key)


def studio(tmp, keys=('a', 'b', 'c')):
    return SimpleNamespace(assembly_store=assembly.Store(Path(tmp) / 'assembly'), photo_store=FakePhotos(set(keys)))


class ImageDrafts(unittest.TestCase):
    def test_one_draft_per_hook_rotates_images(self):
        with tempfile.TemporaryDirectory() as tmp:
            drafts = single_shot.build_image_drafts(studio(tmp), ['a', 'b', 'c'], ['one', 'two', 'three'],
                                                    title='Kid', aesthetic='memes', rng=random.Random(1))
            self.assertEqual(len(drafts), 3)
            self.assertEqual({d['photo_assets'][0]['id'] for d in drafts}, {'a', 'b', 'c'})
            for d in drafts:
                self.assertEqual(d['mode'], 'image')
                self.assertEqual(d['image_fit'], 'blur')
                self.assertNotIn('audio', d)
                self.assertTrue(single_shot.is_image(d))

    def test_more_hooks_than_images_reuses_least_used(self):
        with tempfile.TemporaryDirectory() as tmp:
            drafts = single_shot.build_image_drafts(studio(tmp, ('a', 'b')), ['a', 'b'], ['1', '2', '3', '4'],
                                                    title='Kid', aesthetic='memes', rng=random.Random(2))
            used = [d['photo_assets'][0]['id'] for d in drafts]
            self.assertEqual(sorted(used), ['a', 'a', 'b', 'b'])

    def test_rejects_duplicate_hooks_and_bad_fit(self):
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(ValueError):
                single_shot.build_image_drafts(studio(tmp), ['a'], ['same', 'Same '], title='t', aesthetic='m')
            with self.assertRaises(ValueError):
                single_shot.build_image_drafts(studio(tmp), ['a'], ['x'], title='t', aesthetic='m', image_fit='zoom')
            with self.assertRaises(ValueError):
                single_shot.build_image_drafts(studio(tmp), ['missing'], ['x'], title='t', aesthetic='m')

    def test_update_allows_image_fit_and_skips_sequence(self):
        with tempfile.TemporaryDirectory() as tmp:
            s = studio(tmp)
            draft = single_shot.build_image_drafts(s, ['a'], ['x'], title='t', aesthetic='m')[0]
            saved = s.assembly_store.update(draft['id'], 1, {'image_fit': 'crop', 'hook': 'new hook'})
            self.assertEqual(saved['revision'], 2)
            self.assertEqual(saved['image_fit'], 'crop')
            with self.assertRaises(ValueError):
                s.assembly_store.update(draft['id'], 2, {'image_fit': 'zoom'})

    def test_replace_photo_swaps_the_image(self):
        with tempfile.TemporaryDirectory() as tmp:
            s = studio(tmp)
            draft = single_shot.build_image_drafts(s, ['a'], ['x'], title='t', aesthetic='m')[0]
            saved = single_shot.replace_photo(s, {'id': draft['id'], 'revision': 1, 'photo_id': 'c'})
            self.assertEqual(saved['photo_assets'][0]['id'], 'c')
            self.assertEqual(saved['revision'], 2)

    def test_create_draft_routes_image_mode_without_a_song(self):
        with tempfile.TemporaryDirectory() as tmp:
            s = studio(tmp)
            drafts = assembly.create_draft(s, {'mode': 'image', 'photos': ['a', 'b'], 'count': 2, 'hooks': ['h1', 'h2'],
                                               'aesthetic': 'memes'}, batch=True)
            self.assertEqual([d['mode'] for d in drafts], ['image', 'image'])
            one = assembly.create_draft(s, {'mode': 'image', 'photo_id': 'c', 'hook': 'solo', 'aesthetic': 'memes'})
            self.assertEqual(one['photo_assets'][0]['id'], 'c')


def make_image(path, w, h, color='black'):
    subprocess.run(['ffmpeg', '-v', 'error', '-nostdin', '-y', '-f', 'lavfi', '-i', f'color=c={color}:s={w}x{h}', '-frames:v', '1', str(path)], check=True)
    return Path(path)


def probe_size(path):
    out = subprocess.run(['ffprobe', '-v', 'error', '-show_entries', 'stream=width,height,codec_name', '-of', 'json', str(path)],
                         capture_output=True, text=True).stdout
    s = json.loads(out)['streams'][0]
    return s['codec_name'], s['width'], s['height']


def gray(path, w=108, h=192):
    raw = subprocess.run(['ffmpeg', '-v', 'error', '-nostdin', '-i', str(path), '-vf', f'scale={w}:{h},format=gray', '-f', 'rawvideo', '-'],
                         capture_output=True).stdout
    return raw


def image_draft(hook='HOOK TEXT HERE', fit='blur'):
    return {**assembly.validate_look({'format': 'portrait', 'reframe': 'original', 'stretch': False}), 'mode': 'image',
            'image_fit': fit, 'hook': hook, 'hook_size': 90, 'hook_position': 'middle', 'frames': 30, 'hook_end': 1.0,
            'lyrics': False, 'sequence': [], 'title': 't'}


class ImageRender(unittest.TestCase):
    def test_every_fit_makes_exact_portrait_jpg(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            for w, h in ((300, 300), (400, 2000), (1920, 1080)):
                src = make_image(tmp / f'{w}x{h}.png', w, h, 'red')
                for fit in single_shot.IMAGE_FITS:
                    out = single_shot.render_image(image_draft(fit=fit), src, tmp / f'{w}-{fit}.jpg', width=1080, height=1920,
                                                   hide_hook=False, workspace=tmp)
                    self.assertEqual(probe_size(out), ('mjpeg', 1080, 1920), (w, h, fit))

    def test_hook_is_burned_on_export_and_absent_on_phone_copy(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            src = make_image(tmp / 'black.png', 300, 300)
            shown = single_shot.render_image(image_draft(fit='crop'), src, tmp / 'shown.jpg', width=1080, height=1920, hide_hook=False, workspace=tmp)
            hidden = single_shot.render_image(image_draft(fit='crop'), src, tmp / 'hidden.jpg', width=1080, height=1920, hide_hook=True, workspace=tmp)
            middle = lambda raw: sum(raw[108 * 80:108 * 112]) / (108 * 32)
            self.assertGreater(middle(gray(shown)), middle(gray(hidden)) + 3)

    def test_rotated_photo_renders_upright(self):
        import cv2, numpy
        from photo_library import PhotoStore
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp);library = tmp / 'library';library.mkdir()
            # Stored sideways (red left, blue right) with EXIF orientation 6: upright it is red on top.
            pixels = numpy.zeros((400, 600, 3), numpy.uint8);pixels[:, :300] = (0, 0, 255);pixels[:, 300:] = (255, 0, 0)
            ok, jpg = cv2.imencode('.jpg', pixels);jpg = jpg.tobytes()
            tiff = b'MM\x00*\x00\x00\x00\x08' + struct.pack('>H', 1) + struct.pack('>HHIHH', 0x0112, 3, 1, 6, 0) + struct.pack('>I', 0)
            app1 = b'Exif\x00\x00' + tiff
            (tmp / 'side.jpg').write_bytes(jpg[:2] + b'\xff\xe1' + struct.pack('>H', len(app1) + 2) + app1 + jpg[2:])
            store = PhotoStore(tmp / 'photos', library_root=library)
            store.import_paths([str(tmp / 'side.jpg')], 'memes', 'bank', lambda *a, **k: None, lambda: False)
            key = next(iter(store._records()))
            out = single_shot.render_image(image_draft(hook='', fit='stretch'), store.image(key, 'render'), tmp / 'up.jpg',
                                           width=1080, height=1920, hide_hook=True, workspace=tmp)
            picture = cv2.imread(str(out))
            top, bottom = picture[200, 540], picture[1700, 540]
            self.assertGreater(int(top[2]), 150);self.assertLess(int(top[0]), 100)
            self.assertGreater(int(bottom[0]), 150)

    def test_still_webp_works_as_a_photo_bank_image(self):
        from PIL import Image
        from photo_library import PhotoStore
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp);library = tmp / 'library';library.mkdir()
            Image.new('RGB', (600, 800), 'purple').save(tmp / 'meme.webp')
            store = PhotoStore(tmp / 'photos', library_root=library)
            store.import_paths([str(tmp / 'meme.webp')], 'memes', 'bank', lambda *a, **k: None, lambda: False)
            key = next(iter(store._records()))
            out = single_shot.render_image(image_draft(fit='blur'), store.image(key, 'render'), tmp / 'meme.jpg', width=1080, height=1920,
                                           hide_hook=False, workspace=tmp)
            self.assertEqual(probe_size(out), ('mjpeg', 1080, 1920))

    def test_export_name_accepts_jpg(self):
        self.assertTrue(assembly.EXPORT_NAME.fullmatch('A - ' + 'a' * 32 + '-r2-1.jpg'))
        self.assertTrue(assembly.EXPORT_NAME.fullmatch('A - ' + 'a' * 32 + '-r2-1.mp4'))

    def test_worker_exports_an_image_draft_as_jpg(self):
        import assembly_worker
        from photo_library import PhotoStore
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp);library = tmp / 'library';library.mkdir();exports = tmp / 'exports'
            make_image(tmp / 'kid.png', 500, 700, 'green')
            photos = PhotoStore(tmp / 'output' / 'photos', library_root=library)
            photos.import_paths([str(tmp / 'kid.png')], 'memes', 'bank', lambda *a, **k: None, lambda: False)
            key = next(iter(photos._records()))
            s = SimpleNamespace(assembly_store=assembly.Store(tmp / 'output' / 'assembly'), photo_store=photos)
            draft = single_shot.build_image_drafts(s, [key], ['a hook'], title='Kid', aesthetic='memes')[0]
            folder = s.assembly_store.folder(draft['id'])
            (folder / 'render.json').write_text(json.dumps(draft))
            (folder / 'job.json').write_text(json.dumps({'kind': 'export', 'phase': 'queued'}))
            with patch.object(assembly_worker, 'EXPORT_FOLDER', exports), patch.object(single_shot, 'EXPORT_FOLDER', exports, create=True):
                assembly_worker.run(s.assembly_store.root, draft['id'])
            job = json.loads((folder / 'job.json').read_text())
            self.assertEqual(job['phase'], 'complete', job)
            manifest = json.loads((folder / 'export.json').read_text())
            self.assertEqual(manifest['kind'], 'image')
            self.assertTrue(manifest['file'].endswith('.jpg'))
            self.assertEqual(probe_size(manifest['file']), ('mjpeg', 1080, 1920))


class ImageAPI(unittest.TestCase):
    def test_create_batch_list_replace_and_mixed_bulk_export(self):
        import threading, urllib.request
        from http.server import ThreadingHTTPServer
        import clipping_app as app
        with tempfile.TemporaryDirectory() as tmp, patch.object(app, 'ROOT', Path(tmp)):
            studio = app.Studio();studio.photo_store = FakePhotos({'a', 'b', 'c'})
            server = ThreadingHTTPServer(('127.0.0.1', 0), app.handler_for(studio));threading.Thread(target=server.serve_forever, daemon=True).start()
            base = f'http://127.0.0.1:{server.server_port}/{studio.token}/'
            def request(path, data=None):
                req = urllib.request.Request(base + path, data=json.dumps(data).encode() if data is not None else None, headers={'Content-Type': 'application/json'})
                with urllib.request.urlopen(req) as response:return json.load(response)
            try:
                drafts = request('api/assembly/batch', {'mode': 'image', 'photos': ['a', 'b'], 'count': 2, 'hooks': ['one', 'two'], 'aesthetic': 'memes'})
                self.assertEqual(len(drafts), 2)
                listed = {d['id']: d for d in request('api/assembly')}
                self.assertEqual(listed[drafts[0]['id']]['mode'], 'image')
                swapped = request('api/assembly/replace-photo', {'id': drafts[0]['id'], 'revision': 1, 'photo_id': 'c'})
                self.assertEqual(swapped['photo_assets'][0]['id'], 'c')
                video = studio.assembly_store.create({'title': 'Video', 'audio': {'song_title': 's'}, 'assets': [{'id': 'v', 'duration': 2}],
                                                      'sequence': [{'clip_id': 'v', 'in': 0, 'frames': 30}], 'frames': 30})
                class Proc:
                    pid = __import__("os").getpid()
                    def wait(self):return 0
                with patch.object(app.subprocess, 'Popen', return_value=Proc()):
                    result = request('api/assembly/bulk', {'ids': [drafts[1]['id'], video['id']], 'action': 'export'})
                self.assertEqual(result['failed'], [])
                self.assertEqual(len(result['succeeded']), 2)
            finally:
                server.shutdown();server.server_close()


def make_gif(path, frames=2, rate=10, transparent=False, size='64x48'):
    graph = f'color=c=red:s={size}:r={rate}:d={frames / rate},format=rgba'
    if transparent:graph += ',colorchannelmixer=aa=0'
    subprocess.run(['ffmpeg', '-v', 'error', '-nostdin', '-y', '-f', 'lavfi', '-i', graph, '-frames:v', str(frames), str(path)], check=True)
    return Path(path)


class GifImport(unittest.TestCase):
    def setUp(self):
        import clipping_app as app
        self.app = app
        self.tmp = tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name);self.library = self.root / 'Library';self.library.mkdir()
        patcher = patch.object(app, 'ROOT', self.root);patcher.start();self.addCleanup(patcher.stop)
        self.studio = app.Studio()

    def test_gif_file_becomes_one_bank_clip(self):
        gif = make_gif(self.root / 'reaction.gif', frames=6, rate=10)
        ids = single_shot.import_gifs(self.studio, paths=[str(gif)], aesthetic='memes', library_root=self.library)
        self.assertEqual(len(ids), 1)
        rows = {c['id']: c for c in self.studio.bank()}
        clip = rows[ids[0]]
        self.assertEqual(clip['kind'], 'gif')
        self.assertEqual(clip['category'], 'memes')
        self.assertAlmostEqual(clip['duration'], 0.6, delta=0.15)
        path = self.studio.bank_clip(ids[0])
        self.assertTrue(str(Path(path).resolve()).startswith(str((self.library / '!memes' / 'clips').resolve())))
        out = json.loads(subprocess.run(['ffprobe', '-v', 'error', '-show_entries', 'stream=codec_type,pix_fmt', '-of', 'json', str(path)],
                                        capture_output=True, text=True).stdout)['streams']
        self.assertEqual([s['codec_type'] for s in out], ['video'])
        self.assertEqual(out[0]['pix_fmt'], 'yuv420p')
        self.assertTrue(all(c.get('kind', 'clip') == 'clip' for c in rows.values() if c['id'] != ids[0]))

    def test_gif_source_has_a_library_cover_and_scene_thumbnail(self):
        gif = make_gif(self.root / 'reaction.gif', frames=6, rate=10)
        single_shot.import_gifs(self.studio, paths=[str(gif)], aesthetic='memes', library_root=self.library)
        source = next(i for i in self.studio.library() if i['category'] == 'memes')
        self.assertTrue(source['cover'], 'GIF sources need a cover in the Clip library')
        detail = self.studio.detail(source['id'])
        self.assertEqual(detail['cover'], source['cover'])
        image = self.studio.thumbnail(source['id'], 0)
        self.assertEqual(image[:2], b'\xff\xd8')

    def test_transparent_gif_converts_to_opaque_video(self):
        gif = make_gif(self.root / 'clear.gif', frames=3, transparent=True)
        duration = single_shot.convert_gif(gif, self.root / 'clear.mp4')
        self.assertGreater(duration, 0)
        self.assertEqual(probe_size(self.root / 'clear.mp4')[0], 'h264')

    def test_animated_webp_converts_with_its_timing(self):
        from PIL import Image
        frames = [Image.new('RGBA', (64, 48), color) for color in ('red', 'lime', 'blue', 'yellow', 'white')]
        webp = self.root / 'sticker.webp'
        frames[0].save(webp, save_all=True, append_images=frames[1:], duration=[100, 100, 100, 100, 300], loop=0, lossless=True)
        ids = single_shot.import_gifs(self.studio, paths=[str(webp)], aesthetic='memes', library_root=self.library)
        clip = {c['id']: c for c in self.studio.bank()}[ids[0]]
        self.assertAlmostEqual(clip['duration'], 0.7, delta=0.06)
        out = subprocess.run(['ffprobe', '-v', 'error', '-count_frames', '-show_entries', 'stream=codec_name,nb_read_frames', '-of', 'csv=p=0',
                              str(self.studio.bank_clip(ids[0]))], capture_output=True, text=True).stdout.strip()
        self.assertTrue(out.startswith('h264'), out)
        self.assertGreaterEqual(int(out.split(',')[1]), 5)

    def test_single_frame_webp_is_refused(self):
        webp = self.root / 'still.webp'
        subprocess.run(['ffmpeg', '-v', 'error', '-nostdin', '-y', '-f', 'lavfi', '-i', 'color=c=red:s=64x48', '-frames:v', '1', str(webp)], check=True)
        with self.assertRaisesRegex(ValueError, 'still image, not an animation. Add it to a photo bank'):
            single_shot.import_gifs(self.studio, paths=[str(webp)], aesthetic='memes', library_root=self.library)

    def test_resolve_giphy_and_tenor_pages(self):
        class Page:
            def __init__(self, html):self.html = html
            def read(self, *_):return self.html.encode()
            def __enter__(self):return self
            def __exit__(self, *a):return False
        giphy = Page('<meta property="og:image" content="https://media4.giphy.com/media/abc/giphy.gif"><meta property="og:video" content="https://media4.giphy.com/media/abc/giphy.mp4">')
        self.assertEqual(single_shot.resolve_gif_link('https://giphy.com/gifs/fallon-abc', fetch=lambda *a, **k: giphy),
                         'https://media4.giphy.com/media/abc/giphy.mp4')
        tenor = Page('<meta property="og:image" content="https://media1.tenor.com/m/x/fallon.gif">')
        self.assertEqual(single_shot.resolve_gif_link('https://tenor.com/view/fallon-gif-123', fetch=lambda *a, **k: tenor),
                         'https://media1.tenor.com/m/x/fallon.gif')
        self.assertEqual(single_shot.resolve_gif_link('https://media.giphy.com/media/abc/giphy.gif'), 'https://media.giphy.com/media/abc/giphy.gif')
        with self.assertRaisesRegex(ValueError, 'Paste a Giphy or Tenor link, or drop GIF files.'):
            single_shot.resolve_gif_link('https://example.com/x.gif')

    def test_gif_route_imports_in_the_background(self):
        import threading, time as clock, urllib.request
        from http.server import ThreadingHTTPServer
        gif = make_gif(self.root / 'route.gif', frames=4)
        server = ThreadingHTTPServer(('127.0.0.1', 0), self.app.handler_for(self.studio));threading.Thread(target=server.serve_forever, daemon=True).start()
        base = f'http://127.0.0.1:{server.server_port}/{self.studio.token}/'
        def request(path, data=None):
            req = urllib.request.Request(base + path, data=json.dumps(data).encode() if data is not None else None, headers={'Content-Type': 'application/json'})
            with urllib.request.urlopen(req) as response:return json.load(response)
        try:
            with patch('photo_library.LIBRARY_ROOT', self.library):
                self.assertEqual(request('api/bank/gif', {'aesthetic': 'memes', 'paths': [str(gif)]})['phase'], 'running')
                for _ in range(100):
                    job = request('api/bank/gif')
                    if job['phase'] != 'running':break
                    clock.sleep(0.1)
            self.assertEqual(job['phase'], 'complete', job)
            self.assertEqual(len(job['clip_ids']), 1)
        finally:
            server.shutdown();server.server_close()

    def test_dead_link_imports_nothing(self):
        import urllib.error
        def dead(*a, **k):raise urllib.error.URLError('offline')
        with self.assertRaisesRegex(ValueError, 'giphy.com/gifs/gone'):
            single_shot.import_gifs(self.studio, urls=['https://giphy.com/gifs/gone'], aesthetic='memes', library_root=self.library, fetch=dead)
        self.assertEqual(self.studio.bank(), [])
        self.assertFalse((self.library / '!memes').exists())


class GifTokDrafts(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory();self.addCleanup(tmp.cleanup)
        durations = {'gifA': 0.6, 'gifB': 1.4, 'clip': 300}
        rows = [{'id': k, 'source_id': 's', 'source_name': k, 'title': k, 'kind': 'gif' if k.startswith('gif') else 'clip'} for k in durations]
        song = {'id': 'song', 'title': 'Drop', 'revision': 1, 'duration': 60, 'source': {}, 'words': [], 'sections': []}
        self.studio = SimpleNamespace(assembly_store=assembly.Store(Path(tmp.name) / 'assembly'), bank=lambda: rows,
                                      audio_store=SimpleNamespace(detail=lambda key: dict(song), media=lambda key: None))
        patcher = patch.object(assembly, 'asset_snapshot', side_effect=lambda _s, key, bank: {'id': key, 'title': key, 'duration': durations[key]})
        patcher.start();self.addCleanup(patcher.stop)

    def create(self, **data):
        return assembly.create_draft(self.studio, {'song_id': 'song', 'start': 10, 'end': 25, 'aesthetic': 'memes', **data}, batch='count' in data)

    def test_giftok_pool_is_gif_only_and_stretchtok_excludes_gifs(self):
        drafts = self.create(mode='giftok', clips=['gifA', 'gifB', 'clip'], count=2, hooks=['a', 'b'])
        self.assertEqual(sorted(d['sequence'][0]['clip_id'] for d in drafts), ['gifA', 'gifB'])
        with self.assertRaisesRegex(ValueError, 'Choose GIF clips for a GIFTok.'):
            self.create(mode='giftok', clips=['clip'], hook='x')
        stretch = self.create(mode='stretchtok', clips=['gifA', 'clip'], count=2, hooks=['a', 'b'])
        self.assertEqual({d['sequence'][0]['clip_id'] for d in stretch}, {'clip'})
        with self.assertRaisesRegex(ValueError, 'Only GIF clips were chosen. Use GIFTok for those.'):
            self.create(mode='stretchtok', clips=['gifA'], hook='x')

    def test_giftok_draft_is_one_looping_cut(self):
        draft = self.create(mode='giftok', clip_id='gifA', hook='fallon')
        self.assertEqual(draft['sequence'], [{'clip_id': 'gifA', 'in': 0, 'frames': 450, 'speed': 1, 'loop': True, 'at': 0}])
        self.assertEqual((draft['mode'], draft['clip_audio'], draft['frames']), ('giftok', 0, 450))

    def test_giftok_fits_the_width_and_keeps_black_bars(self):
        draft = self.create(mode='giftok', clip_id='gifA', hook='fallon')
        self.assertEqual((draft['reframe'], draft['stretch'], draft['fit'], draft['format']), ('original', False, 'fit', 'portrait'))
        chain = assembly.reframe_filter(draft, 360, 640)
        raw = subprocess.check_output(['ffmpeg', '-v', 'error', '-f', 'lavfi', '-i', 'color=white:s=480x270', '-vf', chain + ',format=gray',
                                       '-frames:v', '1', '-f', 'rawvideo', 'pipe:1'])
        import numpy as np
        frame = np.frombuffer(raw, dtype='u1').reshape(640, 360)
        self.assertLess(frame[:200].max(), 20, 'black bar above')
        self.assertLess(frame[-200:].max(), 20, 'black bar below')
        self.assertGreater(frame[320].min(), 230, 'the GIF reaches both side edges')

    def test_loop_cuts_only_start_at_zero(self):
        asset = {'id': 'g', 'duration': 0.6}
        with self.assertRaises(ValueError):
            assembly.validate_sequence([{'clip_id': 'g', 'in': 0.2, 'frames': 90, 'loop': True}], [asset], 90)
        self.assertTrue(assembly.validate_sequence([{'clip_id': 'g', 'in': 0, 'frames': 90, 'loop': True}], [asset], 90)[0]['loop'])


if __name__ == '__main__':
    unittest.main()
