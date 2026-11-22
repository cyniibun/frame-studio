import json
from pathlib import Path
import tempfile
import unittest
import wave
import struct
from audio_library import AudioLibrary


class AudioTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.root=Path(self.tmp.name)
        self.source=self.root/'song.wav'
        with wave.open(str(self.source),'wb') as f:
            f.setparams((1,2,8000,0,'NONE',''));f.writeframes(struct.pack('<h',1000)*80000)
        self.store=AudioLibrary(self.root/'records')
        self.song=self.store.add(self.source)
    def tearDown(self):self.tmp.cleanup()
    def test_beat_grid_validation_and_section_handoff(self):
        grid={'bpm':120,'offset':.2,'cut_beats':2}
        song=self.store.update(self.song['id'],0,{'beat_grid':grid,'sections':[{'name':'Part','start':1,'end':4}]})
        self.assertEqual(song['beat_grid'],grid)
        self.assertEqual(self.store.snapshot(song['id'],song['sections'][0]['id'])['cut_times'],[.2,1.2,2.2])
        for invalid in [dict(grid,bpm=0),dict(grid,offset=-1),dict(grid,cut_beats=3),dict(grid,bpm=True)]:
            with self.assertRaises(ValueError):self.store.update(song['id'],1,{'beat_grid':invalid})

    def test_intake_dedup_and_source_change_never_reuses_timing(self):
        self.assertEqual(self.store.add(self.source)['id'],self.song['id'])
        self.assertEqual(self.store.detail(self.song['id'])['availability'],'available')
        self.source.write_bytes(b'changed')
        self.assertEqual(self.store.detail(self.song['id'])['availability'],'changed')
        with self.assertRaises(ValueError):self.store.media(self.song['id'])
        self.source.unlink()
        self.assertEqual(self.store.detail(self.song['id'])['availability'],'missing')
    def test_sections_words_conflicts_and_immutable_relative_snapshot(self):
        song=self.store.update(self.song['id'],0,{'sections':[{'name':'Intro','start':.25,'end':3.75},{'name':'Drop','start':2,'end':6}], 'words':[{'text':'hello','start':.1,'end':.5,'line':0},{'text':'world','start':.5,'end':1.4,'line':0}]})
        section=song['sections'][0]
        snap=self.store.snapshot(song['id'],section['id'])
        self.assertEqual(snap['duration'],3.5)
        self.assertEqual([(w['start'],w['end']) for w in snap['words']],[(0,.25),(.25,1.15)])
        self.store.update(song['id'],1,{'sections':[dict(section,end=4)]})
        self.assertEqual(snap['duration'],3.5)
        with self.assertRaisesRegex(ValueError,'changed'):self.store.update(song['id'],1,{'title':'stale'})
        self.assertEqual(self.source.stat().st_size,160044)
    def test_invalid_ranges_words_and_unknown_id_are_rejected(self):
        for body in [{'sections':[{'name':'bad','start':2,'end':1}]},{'sections':[{'name':'bad','start':0,'end':11}]},{'words':[{'text':'a','start':float('nan'),'end':2}]},{'words':[{'text':'a','start':1,'end':3},{'text':'b','start':2,'end':4}]}]:
            with self.assertRaises(ValueError):self.store.update(self.song['id'],0,body)
        with self.assertRaises(ValueError):self.store.detail('../song')
    def test_srt_is_timed_lines_and_auto_candidates_do_not_overwrite_edits(self):
        song=self.store.import_srt(self.song['id'],0,'1\n00:00:01,250 --> 00:00:02,500\nHello world\n')
        self.assertEqual(song['words'][0]['text'],'Hello world')
        self.assertEqual(song['words'][0]['timing'],'imported-line')
        self.store.save_candidate(song['id'],{'words':[{'text':'Different','start':1,'end':2,'line':0}],'language':'en'})
        self.assertEqual(self.store.detail(song['id'])['words'][0]['text'],'Hello world')
        self.assertTrue(self.store.detail(song['id'])['candidate'])

    def test_waveform_is_compact_and_worker_waiting_can_be_cancelled(self):
        from audio_worker import build_peaks, wait_for_slot
        import fcntl
        folder=self.store.folder(self.song['id'])
        values=build_peaks(self.source,self.song['duration'],lambda **kw:None)
        self.assertLessEqual(len(values),2000)
        self.assertGreater(max(values),0)
        clipper=__import__('clipper')
        clipper.save(folder/'job.json',{'cancel_requested':True})
        with self.assertRaises(InterruptedError):
            with wait_for_slot(self.store,self.song['id'],self.root/'clipping.lock'):pass
        self.assertFalse((folder/'speech.wav').exists())

    def test_worker_does_not_overwrite_lyrics_and_cleans_temporary_wav_on_failure(self):
        from unittest.mock import patch
        import sys
        import types
        from audio_worker import transcribe_words
        song=self.store.update(self.song['id'],0,{'words':[{'text':'Keep me','start':0,'end':1}]})
        class Model:
            def __init__(self,*a,**kw):pass
            def transcribe(self,samples,**options):
                self.options=options
                word=types.SimpleNamespace(word='hello',start=.1,end=.6)
                segment=types.SimpleNamespace(words=[word],end=.6)
                return iter([segment]),types.SimpleNamespace(language='en')
        fake=types.ModuleType('faster_whisper');fake.WhisperModel=Model
        with patch.dict(sys.modules,{'faster_whisper':fake}):
            transcribe_words(self.store,song['id'],'en',0,2,lambda **kw:None)
        self.assertEqual(self.store.detail(song['id'])['words'][0]['text'],'Keep me')
        self.assertEqual(self.store.detail(song['id'])['candidate']['words'][0]['text'],'hello')
        self.assertFalse((self.store.folder(song['id'])/'speech.wav').exists())
        def fail(**kw):raise RuntimeError('cancel checkpoint')
        with patch.dict(sys.modules,{'faster_whisper':fake}),self.assertRaises(RuntimeError):
            transcribe_words(self.store,song['id'],'en',0,2,fail)
        self.assertFalse((self.store.folder(song['id'])/'speech.wav').exists())

    def test_vocal_failure_removes_temporary_stems(self):
        from unittest.mock import patch
        from audio_worker import transcribe_words
        with patch('audio_worker.isolate_vocals',side_effect=RuntimeError('separator failed')):
            with self.assertRaisesRegex(RuntimeError,'separator failed'):
                transcribe_words(self.store,self.song['id'],'en',0,2,lambda **kw:None,5,True)
        folder=self.store.folder(self.song['id'])
        self.assertFalse(list(folder.glob('vocal-*')))
        self.assertFalse((folder/'speech.wav').exists())

    def test_isolation_preserves_offsets_forwards_beam_and_cleans_workspace(self):
        import sys,types
        from unittest.mock import patch
        from audio_worker import transcribe_words
        options_seen={}
        class Model:
            def __init__(self,*a,**kw):pass
            def transcribe(self,samples,**options):
                options_seen.update(options)
                segment=types.SimpleNamespace(words=[types.SimpleNamespace(word='hello',start=.1,end=.6)],end=.6)
                return iter([segment]),types.SimpleNamespace(language='en')
        fake=types.ModuleType('faster_whisper');fake.WhisperModel=Model
        with patch.dict(sys.modules,{'faster_whisper':fake}),patch('audio_worker.isolate_vocals',side_effect=lambda store,key,source,out,emit:source):
            transcribe_words(self.store,self.song['id'],'en',1,3,lambda **kw:None,5,True)
        candidate=self.store.detail(self.song['id'])['candidate']
        self.assertEqual(options_seen['beam_size'],5)
        self.assertEqual(candidate['beam_size'],5)
        self.assertEqual(candidate['input'],'isolated vocals')
        self.assertEqual((candidate['words'][0]['start'],candidate['words'][0]['end']),(1.1,1.6))
        self.assertFalse(list(self.store.folder(self.song['id']).glob('vocal-*')))
        with patch('audio_worker.isolate_vocals',side_effect=InterruptedError('cancel')):
            with self.assertRaises(InterruptedError):transcribe_words(self.store,self.song['id'],'en',1,3,lambda **kw:None,5,True)
        self.assertFalse(list(self.store.folder(self.song['id']).glob('vocal-*')))

    def test_missing_opening_is_checked_against_original_mix(self):
        import sys,types
        from unittest.mock import patch
        from audio_worker import transcribe_words
        source=self.root/'long.wav'
        with wave.open(str(source),'wb') as f:
            f.setparams((1,2,8000,0,'NONE',''));f.writeframes(b'\0\0'*8000*60)
        song=self.store.add(source);calls=[];events=[];opening_available=[True]
        class Model:
            def __init__(self,*a,**kw):pass
            def transcribe(self,samples,**options):
                calls.append((len(samples),options))
                if len(calls)>2 and not opening_available[0]:return iter([]),types.SimpleNamespace(language='en')
                start=31 if len(calls)==1 else 2 if len(calls)==2 else .1
                return iter([types.SimpleNamespace(words=[types.SimpleNamespace(word='word',start=start,end=start+.2)],end=start+.2)]),types.SimpleNamespace(language='en')
        fake=types.ModuleType('faster_whisper');fake.WhisperModel=Model
        with patch.dict(sys.modules,{'faster_whisper':fake}):
            transcribe_words(self.store,song['id'],'en',0,60,lambda **e:events.append(e),5,False)
        candidate=self.store.detail(song['id'])['candidate']
        self.assertEqual(len(calls),3)
        self.assertEqual(calls[2][1]['temperature'],0.0)
        self.assertEqual(calls[2][1]['no_speech_threshold'],.9)
        self.assertEqual([w['start'] for w in candidate['words']],[.1,30])
        self.assertEqual(candidate['opening_check']['recovered_words'],1)
        self.assertEqual(candidate['opening_check']['input'],'full mix')
        self.assertTrue(any(e.get('stage')=='checking_opening' for e in events))
        self.assertFalse((self.store.folder(song['id'])/'opening.wav').exists())

        opening_available[0]=False;calls.clear()
        with patch.dict(sys.modules,{'faster_whisper':fake}):
            transcribe_words(self.store,song['id'],'en',0,60,lambda **e:None,5,False)
        empty=self.store.detail(song['id'])['candidate']
        self.assertEqual(len(empty['words']),1)
        self.assertEqual(empty['opening_check']['recovered_words'],0)
        self.assertFalse((self.store.folder(song['id'])/'opening.wav').exists())
