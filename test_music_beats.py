import unittest
import numpy as np
from music_beats import estimate_grid, cut_times

class BeatTests(unittest.TestCase):
    def test_reference_song_bpm(self):
        """Optional: FRAME_BEAT_REFERENCE=/path/song.mp3 FRAME_BEAT_REFERENCE_BPM=135 checks beat detection on a real song."""
        import tempfile
        from pathlib import Path
        from audio_library import AudioLibrary,read
        from audio_worker import detect_beats,wait_for_slot
        import clipper
        import os
        source=Path(os.environ.get('FRAME_BEAT_REFERENCE',''))
        if not source.is_file():self.skipTest('Set FRAME_BEAT_REFERENCE to a song to run this check.')
        expected=float(os.environ.get('FRAME_BEAT_REFERENCE_BPM','135'))
        signature=clipper.signature(source)
        with tempfile.TemporaryDirectory() as tmp:
            store=AudioLibrary(Path(tmp));song=store.add(source);progress=[]
            with wait_for_slot(store,song['id'],clipper.ROOT/'output'/'.clipping-worker.lock'):
                detect_beats(store,song['id'],source,song['duration'],lambda **kw:progress.append(kw))
            result=read(store.folder(song['id'])/'rhythm.json')
            self.assertAlmostEqual(result['bpm'],expected,delta=2)
            self.assertTrue(any(p.get('done',0)>0 and p['total']>0 for p in progress))
            self.assertEqual(signature,clipper.signature(source))
        with self.assertRaises(ValueError):estimate_grid(np.zeros(3000))
    def test_section_cuts_use_source_phase(self):
        grid={'bpm':120,'offset':.2,'cut_beats':2}
        self.assertEqual(cut_times(grid,1,4),[.2,1.2,2.2])
