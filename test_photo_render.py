"""Real FFmpeg checks for photo blocks with generated solid-colour photos (no user media)."""
import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

import cv2
import numpy as np

import assembly
import assembly_worker
import clipper
import photo_moments
from photo_library import PhotoStore

RED, GREEN, BLUE, YELLOW = (0, 0, 255), (0, 255, 0), (255, 0, 0), (0, 255, 255)  # BGR


def photo(path, bgr, size=(360, 640)):
    path.parent.mkdir(parents=True, exist_ok=True)
    cv2.imwrite(str(path), np.full((size[1], size[0], 3), bgr, np.uint8))
    return path


def frames_of(args, frames, width=360, height=640, cwd=None):
    raw = subprocess.check_output(['ffmpeg', '-v', 'error', *map(str, args), '-frames:v', str(frames),
                                   '-pix_fmt', 'rgb24', '-f', 'rawvideo', 'pipe:1'], cwd=cwd)
    return np.frombuffer(raw, np.uint8).reshape(-1, height, width, 3)


def near(pixel, bgr, tolerance=40):
    return all(abs(int(a) - b) <= tolerance for a, b in zip(pixel, bgr[::-1]))


def stack(finish='flat', color='white'):
    return {'type': 'stack', 'photos': ['r', 'g', 'b', 'y'], 'frames': 30, 'step': 7,
            'style': 'centered', 'finish': finish, 'finish_color': color}


class SegmentArgsTests(unittest.TestCase):
    def test_stack_filter_values_at_full_size(self):
        args = photo_moments.segment_args(stack('border'), [Path(f'{c}.jpg') for c in 'rgby'], 1080, 1920)
        graph = args[args.index('-filter_complex') + 1]
        for k in (7, 14, 21):
            self.assertIn(f'gte(n,{k})', graph)
        for box in ('918:1632', '756:1344', '594:1056'):
            self.assertIn(box, graph)
        self.assertIn('pad=iw+32:ih+32:16:16', graph)
        self.assertEqual(args[-2:], ['-map', '[out]'])

    def test_flat_stack_adds_no_finish(self):
        graph = photo_moments.segment_args(stack(), [Path(f'{c}.jpg') for c in 'rgby'], 1080, 1920)
        graph = graph[graph.index('-filter_complex') + 1]
        self.assertNotIn('pad=', graph)
        self.assertNotIn('boxblur', graph)


class PhotoBoxTests(unittest.TestCase):
    def test_photo_box_follows_the_reframe_ratio(self):
        for reframe, box in (('4:5', (1080, 1350)), ('16:9', (1080, 606)), ('1:1', (1080, 1080)),
                             ('9:16', (1080, 1920)), ('original', (1080, 1920)), (None, (1080, 1920)),
                             ('stretch', (1080, 1920))):
            self.assertEqual(assembly.photo_box({'reframe': reframe, 'fit': 'fit'}, 1080, 1920), box, reframe)


class StretchTests(unittest.TestCase):
    def test_stretch_squeezes_the_whole_frame_without_cropping_or_bars(self):
        self.assertEqual(assembly.reframe_filter({'reframe': 'stretch', 'fit': 'fit'}, 1080, 1920), 'scale=1080:1920')


class SegmentRenderTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.dir = Path(temp.name)
        self.paths = [photo(self.dir / f'{n}.png', c) for n, c in zip('rgby', (RED, GREEN, BLUE, YELLOW))]

    def test_stack_layers_scale_and_order(self):
        out = frames_of(photo_moments.segment_args(stack(), self.paths, 360, 640), 30)
        self.assertEqual(len(out), 30)
        self.assertTrue(near(out[25][320, 180], YELLOW))          # top layer in the centre
        self.assertTrue(near(out[25][320, 30], GREEN))            # inside 0.85 box (306 wide), outside 0.70 box
        self.assertTrue(near(out[25][5, 5], RED))                 # full-frame base in the corner
        self.assertTrue(near(out[3][320, 180], RED))              # only the base before frame 7
        self.assertTrue(near(out[10][320, 180], GREEN))           # second layer from frame 7

    def test_framed_stack_is_letterboxed_like_clips(self):
        out = frames_of(photo_moments.segment_args(stack(), self.paths, 360, 450, canvas=(360, 640)), 30)
        self.assertEqual(out.shape[1:3], (640, 360))
        self.assertTrue(near(out[25][40, 180], (0, 0, 0)))          # black bar above the 4:5 box (box starts at y=95)
        self.assertTrue(near(out[25][600, 180], (0, 0, 0)))         # black bar below it
        self.assertTrue(near(out[25][100, 5], RED))                 # base photo fills the box edge to edge
        self.assertTrue(near(out[25][320, 180], YELLOW))            # top layer still centred

    def test_segments_use_standard_video_range_like_clips(self):
        output = self.dir / 'segment.mp4'
        jpegs = [photo(self.dir / f'{n}.jpg', c) for n, c in zip('rgby', (RED, GREEN, BLUE, YELLOW))]   # cached photos are JPEGs
        subprocess.run(['ffmpeg', '-v', 'error', '-y', *map(str, photo_moments.segment_args(stack(), jpegs, 360, 640)),
                        '-frames:v', '30', '-c:v', 'libx264', '-pix_fmt', 'yuv420p', str(output)], check=True)
        probe = subprocess.check_output(['ffprobe', '-v', 'error', '-select_streams', 'v', '-show_entries',
                                         'stream=pix_fmt,color_range', '-of', 'compact=p=0:nk=1', str(output)]).decode()
        self.assertEqual(probe.split('|')[0], 'yuv420p')
        self.assertNotEqual(probe.strip().split('|')[1], 'pc')     # full-range JPEG levels would lift clip blacks once joined

    def test_photo_colours_survive_hd_colour_tags(self):
        red = photo(self.dir / 'red.jpg', RED)
        output = self.dir / 'red.mp4'
        block = {'type': 'flash', 'photos': ['r'], 'frames': 6, 'step': 3}
        subprocess.run(['ffmpeg', '-v', 'error', '-y', *map(str, photo_moments.segment_args(block, [red], 360, 640)),
                        '-frames:v', '6', '-c:v', 'libx264', '-crf', '12', '-pix_fmt', 'yuv420p', *assembly_worker.COLOR_TAGS, str(output)],
                       check=True)
        pixel = frames_of(['-i', output], 6)[3][320, 180]           # decoded as tagged (bt709)
        self.assertTrue(near(pixel, RED, 8), pixel)

    def test_flash_cycles_photos_every_step(self):
        block = {'type': 'flash', 'photos': ['r', 'g', 'b'], 'frames': 12, 'step': 3}
        out = frames_of(photo_moments.segment_args(block, self.paths[:3], 360, 640), 12)
        self.assertEqual(len(out), 12)
        for index, colour in ((0, RED), (2, RED), (3, GREEN), (6, BLUE), (9, RED)):
            self.assertTrue(near(out[index][320, 180], colour), index)

    def test_border_and_shadow_finishes(self):
        bordered = frames_of(photo_moments.segment_args(stack('border', 'white'), self.paths, 360, 640), 30)
        # 0.85 box spans x 27..333; a 5 px white edge sits just outside it.
        self.assertTrue(near(bordered[25][320, 25], (255, 255, 255)))
        shadowed = frames_of(photo_moments.segment_args(stack('shadow'), self.paths, 360, 640), 30)
        # Offset down-right: dark just past the right and bottom edges, almost none past the left and top.
        frame = shadowed[25].astype(int)
        self.assertLess(frame[320, 180 + 153 + 1, 0], 180)   # right edge midpoint (red channel of red base)
        self.assertLess(frame[320 + 272 + 1, 180, 0], 180)   # bottom edge midpoint
        self.assertGreater(frame[320, 180 - 153 - 2, 0], 220)  # left edge midpoint
        self.assertGreater(frame[320 - 272 - 2, 180, 0], 220)  # top edge midpoint


class WorkerPhotoTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.dir = Path(temp.name)
        library = self.dir / 'library'
        for n, c in zip('rgby', (RED, GREEN, BLUE, YELLOW)):
            photo(library / '!test' / 'set' / f'{n}.png', c, (720, 1280))
        self.photos = PhotoStore(self.dir / 'output' / 'photos', library_root=library)
        bank = self.photos.import_paths([str(library / '!test' / 'set')], '', 'set', lambda *a: None, lambda: False)['bank']
        self.ids = bank['photo_ids']
        self.song = self.dir / 'song.wav'
        subprocess.run(['ffmpeg', '-v', 'error', '-f', 'lavfi', '-i', 'sine=frequency=220:duration=3', str(self.song)], check=True)
        self.clip = self.dir / 'clip.mp4'
        subprocess.run(['ffmpeg', '-v', 'error', '-f', 'lavfi', '-i', 'color=c=0x808080:s=640x360:r=30:d=3',
                        '-pix_fmt', 'yuv420p', str(self.clip)], check=True)
        self.store = assembly.Store(self.dir / 'output' / 'assembly')

    def render(self, sequence, transition='cut', before_run=lambda: None, reframe=None):
        source = clipper.signature(self.song)
        draft = self.store.create({
            'title': 'Photo render', 'frames': 60, 'transition': transition,
            'audio': {'source': source, 'section': {'start': 0, 'end': 2}, 'duration': 2, 'words': []},
            'assets': [{'id': 'c', 'duration': 3, 'source': clipper.signature(self.clip)}],
            'photo_assets': [self.photos.snapshot(key) for key in self.ids], 'sequence': sequence,
            **({'reframe': reframe} if reframe else {})})
        folder = self.store.folder(draft['id'])
        clipper.save(folder / 'render.json', draft)
        clipper.save(folder / 'job.json', {'phase': 'queued', 'pid': os.getpid(), 'kind': 'preview'})
        before_run()
        assembly_worker.run(self.store.root, draft['id'])
        return self.store.job(draft['id']), folder / 'preview.mp4'

    def test_clip_into_flash_is_a_hard_cut_even_with_cross_dissolve(self):
        job, output = self.render([{'clip_id': 'c', 'in': 0, 'frames': 30},
                                   {'type': 'flash', 'photos': self.ids[:2], 'frames': 30, 'step': 3}], 'cross')
        self.assertEqual(job['phase'], 'complete', job.get('message'))
        out = frames_of(['-i', output], 60)
        first = self.photos.photo(self.ids[0])['path']
        expected = dict(zip('rgby', (RED, GREEN, BLUE, YELLOW)))[Path(first).stem]
        self.assertTrue(near(out[30][320, 180], expected), out[30][320, 180])
        self.assertTrue(near(out[29][320, 180], (128, 128, 128)))

    def test_photo_blocks_use_the_drafts_reframe_box(self):
        job, output = self.render([{'clip_id': 'c', 'in': 0, 'frames': 30},
                                   {'type': 'flash', 'photos': self.ids[:1], 'frames': 30, 'step': 3}], reframe='4:5')
        self.assertEqual(job['phase'], 'complete', job.get('message'))
        out = frames_of(['-i', output], 60)
        expected = dict(zip('rgby', (RED, GREEN, BLUE, YELLOW)))[Path(self.photos.photo(self.ids[0])['path']).stem]
        for index in (10, 45):                                      # clip and photo share the same bars
            self.assertTrue(near(out[index][40, 180], (0, 0, 0)), index)
        self.assertTrue(near(out[45][320, 180], expected))

    def test_clips_after_a_photo_block_keep_true_black(self):
        job, output = self.render([{'clip_id': 'c', 'in': 0, 'frames': 20},
                                   {'type': 'flash', 'photos': self.ids[:2], 'frames': 20, 'step': 3},
                                   {'clip_id': 'c', 'in': 1, 'frames': 20}], reframe='4:5')
        self.assertEqual(job['phase'], 'complete', job.get('message'))
        out = frames_of(['-i', output], 60)
        for index in (10, 30, 50):
            self.assertTrue(near(out[index][40, 180], (0, 0, 0), 4), (index, out[index][40, 180]))
        self.assertTrue(near(out[50][320, 180], (128, 128, 128), 6), out[50][320, 180])   # grey clip keeps its level

    def test_stretch_render_keeps_both_edges_of_a_wide_clip(self):
        wide = self.dir / 'wide.mp4'   # left third red, middle green, right third blue
        subprocess.run(['ffmpeg', '-v', 'error', '-f', 'lavfi', '-i', 'color=c=red:s=640x360:r=30:d=3', '-f', 'lavfi', '-i',
                        'color=c=lime:s=640x360:r=30:d=3', '-f', 'lavfi', '-i', 'color=c=blue:s=640x360:r=30:d=3', '-filter_complex',
                        '[0][1][2]hstack=3,scale=1920:1080', '-pix_fmt', 'yuv420p', str(wide)], check=True)
        source = clipper.signature(self.song)
        draft = self.store.create({'title': 'Stretch', 'frames': 30, 'reframe': 'stretch',
            'audio': {'source': source, 'section': {'start': 0, 'end': 1}, 'duration': 1, 'words': []},
            'assets': [{'id': 'w', 'duration': 3, 'source': clipper.signature(wide)}],
            'sequence': [{'clip_id': 'w', 'in': 0, 'frames': 30}]})
        folder = self.store.folder(draft['id'])
        clipper.save(folder / 'render.json', draft)
        clipper.save(folder / 'job.json', {'phase': 'queued', 'pid': os.getpid(), 'kind': 'preview'})
        assembly_worker.run(self.store.root, draft['id'])
        self.assertEqual(self.store.job(draft['id'])['phase'], 'complete')
        out = frames_of(['-i', folder / 'preview.mp4'], 30)
        frame = out[15]
        for y in (5, 320, 634):                                   # no bars: picture top to bottom
            self.assertTrue(near(frame[y, 20], (0, 0, 255)), (y, frame[y, 20]))       # red kept at the left edge (RGB order flipped by near)
            self.assertTrue(near(frame[y, 180], (0, 255, 0)), (y, frame[y, 180]))
            self.assertTrue(near(frame[y, 340], (255, 0, 0)), (y, frame[y, 340]))     # blue kept at the right edge

    def export(self, sequence, frames=60):
        commands = []
        real = subprocess.Popen
        def recording(args, *a, **k):
            if args and args[0] == 'ffmpeg': commands.append([str(x) for x in args])
            return real(args, *a, **k)
        exports = self.dir / 'exports'; exports.mkdir()
        draft = self.store.create({'title': 'Standard', 'frames': frames,
            'audio': {'source': clipper.signature(self.song), 'section': {'start': 0, 'end': frames / 30}, 'duration': frames / 30, 'words': []},
            'assets': [{'id': 'c', 'duration': 3, 'source': clipper.signature(self.clip)}],
            'photo_assets': [self.photos.snapshot(key) for key in self.ids], 'sequence': sequence})
        folder = self.store.folder(draft['id'])
        clipper.save(folder / 'render.json', draft)
        clipper.save(folder / 'job.json', {'phase': 'queued', 'pid': os.getpid(), 'kind': 'export'})
        with patch.object(assembly_worker.subprocess, 'Popen', side_effect=recording), patch.object(assembly_worker, 'EXPORT_FOLDER', exports):
            assembly_worker.run(self.store.root, draft['id'])
        self.assertEqual(self.store.job(draft['id'])['phase'], 'complete', self.store.job(draft['id']).get('message'))
        return next(exports.glob('*.mp4')), commands

    def test_export_matches_standard_editor_encoding(self):
        """Flowstage/CapCut-style file: High@4.1, 1 s closed GOPs, 30 fps CFR, bt709, AAC-LC 48 kHz 320k, faststart."""
        output, commands = self.export([{'clip_id': 'c', 'in': 0, 'frames': 45}, {'type': 'flash', 'photos': self.ids[:2], 'frames': 45, 'step': 3}], 90)
        final = next(c for c in commands if 'concat' in c)
        def value(flag): return final[final.index(flag) + 1]
        self.assertEqual((value('-preset'), value('-crf'), value('-maxrate'), value('-bufsize')), ('medium', '18', '12M', '24M'))
        self.assertEqual((value('-g'), value('-keyint_min'), value('-sc_threshold')), ('30', '30', '0'))
        probe = json.loads(subprocess.check_output(['ffprobe', '-v', 'error', '-show_entries',
            'stream=codec_type,codec_name,profile,level,pix_fmt,r_frame_rate,avg_frame_rate,color_space,color_primaries,color_transfer,color_range,sample_rate,channels:stream_tags=handler_name',
            '-of', 'json', str(output)]))['streams']
        video = next(s for s in probe if s['codec_type'] == 'video'); audio = next(s for s in probe if s['codec_type'] == 'audio')
        self.assertEqual((video['codec_name'], video['profile'], video['level'], video['pix_fmt']), ('h264', 'High', 41, 'yuv420p'))
        self.assertEqual((video['r_frame_rate'], video['avg_frame_rate']), ('30/1', '30/1'))
        self.assertEqual((video['color_space'], video['color_primaries'], video['color_transfer'], video['color_range']), ('bt709',) * 3 + ('tv',))
        self.assertEqual((audio['codec_name'], audio['profile'], audio['sample_rate'], audio['channels']), ('aac', 'LC', '48000', 2))   # test song is 44.1 kHz
        self.assertEqual((video['tags']['handler_name'], audio['tags']['handler_name']), ('VideoHandler', 'SoundHandler'))
        keys = subprocess.check_output(['ffprobe', '-v', 'error', '-select_streams', 'v', '-show_entries', 'packet=pts_time,flags',
                                        '-of', 'csv=p=0', str(output)]).decode().split()
        self.assertEqual([round(float(k.split(',')[0]), 3) for k in keys if 'K' in k.split(',')[1]], [0.0, 1.0, 2.0])
        head = output.read_bytes()[:64]
        self.assertLess(head.find(b'moov'), output.read_bytes().find(b'mdat'))

    def test_untagged_clips_keep_their_colour_values_in_tagged_exports(self):
        blue = self.dir / 'blue.mp4'   # untagged, like many phone and camera clips
        subprocess.run(['ffmpeg', '-v', 'error', '-f', 'lavfi', '-i', 'color=c=0x3366CC:s=640x360:r=30:d=3', '-pix_fmt', 'yuv420p', str(blue)], check=True)
        def yuv(path, index):
            raw = subprocess.check_output(['ffmpeg', '-v', 'error', '-i', str(path), '-vf', f'select=eq(n\\,{index})', '-frames:v', '1',
                                           '-f', 'rawvideo', '-pix_fmt', 'yuv444p', '-'])
            n = len(raw) // 3
            return [sum(raw[i * n:(i + 1) * n]) / n for i in range(3)]
        draft = self.store.create({'title': 'Untagged', 'frames': 30, 'reframe': '9:16',
            'audio': {'source': clipper.signature(self.song), 'section': {'start': 0, 'end': 1}, 'duration': 1, 'words': []},
            'assets': [{'id': 'b', 'duration': 3, 'source': clipper.signature(blue)}],
            'sequence': [{'clip_id': 'b', 'in': 0, 'frames': 30}]})
        folder = self.store.folder(draft['id'])
        clipper.save(folder / 'render.json', draft)
        clipper.save(folder / 'job.json', {'phase': 'queued', 'pid': os.getpid(), 'kind': 'preview'})
        assembly_worker.run(self.store.root, draft['id'])
        for before, after in zip(yuv(blue, 10), yuv(folder / 'preview.mp4', 10)):
            self.assertAlmostEqual(before, after, delta=1.0)

    def test_sd_tagged_clips_are_converted_not_just_relabelled(self):
        sd = self.dir / 'sd.mp4'   # bt470bg-tagged, like several MONEY sources
        subprocess.run(['ffmpeg', '-v', 'error', '-f', 'lavfi', '-i', 'color=c=0xCC3333:s=640x360:r=30:d=3', '-vf', 'scale=out_color_matrix=bt601,format=yuv420p',
                        '-colorspace', 'bt470bg', '-color_primaries', 'bt470bg', '-color_trc', 'gamma28', str(sd)], check=True)
        draft = self.store.create({'title': 'SD', 'frames': 30, 'reframe': '9:16',
            'audio': {'source': clipper.signature(self.song), 'section': {'start': 0, 'end': 1}, 'duration': 1, 'words': []},
            'assets': [{'id': 'b', 'duration': 3, 'source': clipper.signature(sd)}],
            'sequence': [{'clip_id': 'b', 'in': 0, 'frames': 30}]})
        folder = self.store.folder(draft['id'])
        clipper.save(folder / 'render.json', draft)
        clipper.save(folder / 'job.json', {'phase': 'queued', 'pid': os.getpid(), 'kind': 'preview'})
        assembly_worker.run(self.store.root, draft['id'])
        pixel = frames_of(['-i', folder / 'preview.mp4'], 30)[10][320, 180]
        self.assertTrue(near(pixel, (0x33, 0x33, 0xCC), 8), pixel)

    def test_missing_photo_is_reported(self):
        missing = Path(self.photos.photo(self.ids[1])['path'])
        job, _ = self.render([{'clip_id': 'c', 'in': 0, 'frames': 30},
                              {'type': 'stack', 'photos': self.ids, 'frames': 30, 'step': 7}], before_run=missing.unlink)
        self.assertEqual(job['phase'], 'error')
        name = Path(self.photos.photo(self.ids[1])['path']).name
        self.assertIn(f'Photo unavailable: {name}. Reconnect the drive or reroll this block.', job['message'])


if __name__ == '__main__':
    unittest.main()
