"""Whole-frame SOLAR//NEG, as in the reference effect: thresholds 0.35/0.65, solar curve mix(x, 1-x, smoothstep)."""
import subprocess
import tempfile
import unittest
from pathlib import Path
import numpy as np
import clipper
import assembly
import assembly_worker


def solar(x):
    t = min(1, max(0, (x / 255 - .35) / .3))
    return x + (255 - 2 * x) * t * t * (3 - 2 * t)


def render(chain, picture, size='64x16', fmt='rgb24', cwd=None):
    raw = subprocess.check_output(['ffmpeg', '-v', 'error', '-f', 'lavfi', '-i', picture + f':s={size}', '-vf', chain + 'format=' + fmt,
                                   '-frames:v', '1', '-f', 'rawvideo', 'pipe:1'], cwd=cwd)
    return np.frombuffer(raw, dtype='u1')


class SolarizeSetting(unittest.TestCase):
    def test_saves_validates_and_defaults_off(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = assembly.Store(Path(tmp) / 'assembly')
            draft = store.create({'title': 'Solar', 'audio': {}, 'assets': [{'id': 'a', 'duration': 2}],
                                  'sequence': [{'clip_id': 'a', 'in': 0, 'frames': 30}], 'frames': 30})
            self.assertEqual(assembly.solarize_filter(draft), '')
            for value in ('solar', 'solar_bw', 'negative', 'negative_bw', 'off'):
                draft = store.update(draft['id'], draft['revision'], {'solarize': value})
                self.assertEqual(store.detail(draft['id'])['solarize'], value)
            self.assertEqual(assembly.solarize_filter(draft), '')
            for value in ('inverted', 1, None, True):
                with self.assertRaisesRegex(ValueError, 'solarize'):
                    store.update(draft['id'], draft['revision'], {'solarize': value})

    def test_is_part_of_a_recipe_look(self):
        self.assertIn('solarize', assembly.LOOK_KEYS)
        self.assertEqual(assembly.LOOK_DEFAULTS['solarize'], 'off')
        look = assembly.validate_look({**assembly.LOOK_DEFAULTS, 'solarize': 'negative_bw'})
        self.assertEqual(look['solarize'], 'negative_bw')


class SolarizeRender(unittest.TestCase):
    ramp = 'gradients=c0=black:c1=white:x0=0:y0=0:x1=63:y1=0:type=linear,format=gray'

    def gray_ramp(self, mode):
        source = render('format=rgb24,', 'color=black', fmt='gray')  # warm ffmpeg
        out = render(assembly.solarize_filter({'solarize': mode}), 'gradients=c0=black:c1=white:x0=0:y0=0:x1=63:y1=0:type=linear')
        inp = render('', 'gradients=c0=black:c1=white:x0=0:y0=0:x1=63:y1=0:type=linear')
        return inp.reshape(16, 64, 3)[8, :, 0].astype(int), out.reshape(16, 64, 3)[8, :, :].astype(int)

    def test_solar_follows_the_reference_curve(self):
        x, y = self.gray_ramp('solar')
        expected = np.array([solar(v) for v in x])
        self.assertLess(np.abs(y[:, 0] - expected).max(), 4, 'solar curve matches the reference')
        self.assertLess(y[-1, 0], 12, 'white goes dark')
        self.assertLess(y[0, 0], 12, 'black stays dark')

    def test_negative_flips_black_and_white(self):
        x, y = self.gray_ramp('negative')
        self.assertLess(np.abs(y[:, 0] - (255 - x)).max(), 4)

    def test_black_and_white_drops_colour(self):
        red = render(assembly.solarize_filter({'solarize': 'negative_bw'}), 'color=red').reshape(-1, 3).astype(int)
        self.assertLess(np.ptp(red[0]), 4, 'no colour left')
        colour = render(assembly.solarize_filter({'solarize': 'negative'}), 'color=red').reshape(-1, 3).astype(int)
        self.assertGreater(np.ptp(colour[0]), 100, 'colour mode keeps a colour (cyan negative)')

    def test_hook_text_is_not_solarized(self):
        width, height = 360, 640
        draft = {'hook': 'READ ME', 'hook_style': dict(assembly.HOOK_STYLE), 'hook_position': 'middle',
                 'hook_size': 60, 'hook_end': 1, 'lyrics': False, 'solarize': 'negative'}
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            (folder / 'fonts').symlink_to(clipper.ROOT / 'ui' / 'fonts')
            (folder / 'captions.ass').write_text(assembly_worker.captions(draft, width, height))
            chain = assembly.solarize_filter(draft) + assembly_worker.caption_filter(False) + ','
            frame = render(chain, 'color=black', size=f'{width}x{height}', fmt='gray', cwd=folder).reshape(height, width)
            self.assertGreater(frame[:40].mean(), 240, 'black footage turned white')
            plain = render(assembly_worker.caption_filter(False) + ',', 'color=black', size=f'{width}x{height}', fmt='gray', cwd=folder).reshape(height, width)
            text = plain > 200
            self.assertGreater(np.count_nonzero(text), 100)
            self.assertGreater(frame[text].mean(), 200, 'the white hook stays white, not inverted to black')


if __name__ == '__main__':
    unittest.main()
