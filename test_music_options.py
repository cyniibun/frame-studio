import tempfile
from pathlib import Path
import unittest
from unittest.mock import patch
import audio_library
import audio_worker

class MusicOptionsTests(unittest.TestCase):
    def test_music_defaults_prioritize_complete_decoding(self):
        self.assertEqual(audio_library.music_options({}),{'beam_size':5,'isolate_vocals':False})
        self.assertEqual(audio_library.music_options({'beam_size':1}),{'beam_size':1,'isolate_vocals':False})
        self.assertEqual(audio_library.music_options({'beam_size':5,'isolate_vocals':True}),{'beam_size':5,'isolate_vocals':True})
        for options in ({'beam_size':True},{'beam_size':3},{'isolate_vocals':'yes'}):
            with self.assertRaises(ValueError):audio_library.music_options(options)

    def test_separator_cancellation_stops_only_its_child(self):
        class Child:
            stopped=False
            def poll(self):return None
            def terminate(self):self.stopped=True
            def wait(self,timeout=None):return 0
        child=Child()
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);(root/'.venv-music/bin').mkdir(parents=True);(root/'.venv-music/bin/python').touch()
            store=type('Store',(),{'folder':lambda s,k:root})()
            with patch.object(audio_worker.clipper,'ROOT',root),patch.object(audio_worker.subprocess,'Popen',return_value=child),patch.object(audio_worker,'check_cancel',side_effect=InterruptedError('cancel')):
                with self.assertRaises(InterruptedError):audio_worker.isolate_vocals(store,'id',root/'input.wav',root/'stems',lambda **kw:None)
            self.assertTrue(child.stopped)

    def test_separator_unavailable_has_actionable_error(self):
        with tempfile.TemporaryDirectory() as tmp,patch.object(audio_worker.clipper,'ROOT',Path(tmp)):
            with self.assertRaisesRegex(ValueError,'vocal isolation.*installed'):
                audio_worker.isolate_vocals(None,'id',Path('input'),Path('out'),lambda **kw:None)

class MusicWindowTests(unittest.TestCase):
    def test_windows_cover_whole_song_and_report_unrecognized_tail(self):
        from types import SimpleNamespace as NS
        import numpy as np
        class Model:
            calls=0
            def transcribe(self,samples,**options):
                self.calls+=1
                word=NS(word='hello',start=1,end=2)
                return iter([NS(words=[word],end=2)]),NS(language='en')
        model=Model();events=[]
        words,language,windows=audio_worker.decode_music_windows(model,np.zeros(65*16000),0,65,'en',5,lambda **v:events.append(v),lambda:None)
        self.assertEqual(model.calls,3);self.assertEqual(windows,3);self.assertEqual(language,'en')
        self.assertEqual(events[-1]['done'],65)
        self.assertTrue(all(a['end']<=b['start'] for a,b in zip(words,words[1:])))
        gaps=audio_worker.music_unrecognized_ranges([{'start':0,'end':68.82}],0,171.984)
        self.assertEqual(gaps,[{'start':68.82,'end':171.984}])
