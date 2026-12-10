"""Clip audio: the clips' own sound mixed under the song, off by default."""
import json,os,subprocess,tempfile,unittest
from pathlib import Path
from unittest.mock import patch
import numpy as np
import assembly,assembly_worker,clipper


def power(samples,hz):
    """Amplitude of one tone in 48 kHz mono samples."""
    t=np.arange(len(samples))/48000
    return 2*abs(np.mean(samples*np.exp(-2j*np.pi*hz*t)))


def pcm(path):
    raw=subprocess.check_output(['ffmpeg','-v','error','-i',str(path),'-vn','-ac','1','-ar','48000','-f','f32le','-'])
    return np.frombuffer(raw,np.float32)


class ClipAudioTests(unittest.TestCase):
    def render(self,level,clip_volume='0.1',silent=False,sequence=None):
        with tempfile.TemporaryDirectory() as tmp:
            tmp=Path(tmp);song=tmp/'song.wav';clip=tmp/'clip.mp4'
            subprocess.run(['ffmpeg','-v','error','-f','lavfi','-i','sine=frequency=440:duration=6:sample_rate=48000',str(song)],check=True)
            sound=[] if silent else ['-f','lavfi','-i',f'sine=frequency=1500:duration=6:sample_rate=48000,volume={clip_volume}']
            subprocess.run(['ffmpeg','-v','error','-f','lavfi','-i','testsrc2=s=320x180:r=30:d=6',*sound,'-c:v','libx264','-pix_fmt','yuv420p',*([] if silent else ['-c:a','aac']),str(clip)],check=True)
            store=assembly.Store(tmp/'output'/'assembly')
            sequence=sequence or [{'clip_id':'a','in':1,'frames':60}]
            draft=store.create({'title':'Clip audio','frames':60,'hook':'','sequence':sequence,
                'audio':{'song_title':'s','source':clipper.signature(song),'section':{'name':'s','start':1,'end':3},'duration':2,'words':[],'beat_grid':None},
                'assets':[{'id':'a','title':'a','source':clipper.signature(clip),'duration':6.0}]})
            if level is not None:draft=store.update(draft['id'],draft['revision'],{'clip_audio':level})
            folder=store.folder(draft['id']);clipper.save(folder/'render.json',draft)
            clipper.save(folder/'job.json',{'phase':'queued','pid':os.getpid(),'kind':'preview'})
            assembly_worker.run(store.root,draft['id'])
            job=store.job(draft['id']);self.assertEqual(job['phase'],'complete',job.get('message'))
            out=folder/'preview.mp4';info=clipper.probe(out)
            self.assertEqual(int(next(s for s in info['streams'] if s['codec_type']=='video')['nb_frames']),60)
            self.assertAlmostEqual(float(next(s for s in info['streams'] if s['codec_type']=='audio')['duration']),2,delta=.05)
            x=pcm(out)[9600:86400]
            return power(x,440),power(x,1500)
    def test_off_by_default_and_level_follows_the_song_not_the_clip(self):
        song,clip=self.render(None);self.assertLess(clip,song*.01)
        mixed,half=self.render(50)
        self.assertAlmostEqual(mixed/song,1,delta=.05)
        self.assertAlmostEqual(half/mixed,.5,delta=.06)
        _,quiet=self.render(50,clip_volume='0.4');self.assertAlmostEqual(quiet/half,1,delta=.1)
    def test_clips_without_sound_render_the_song_alone(self):
        song,clip=self.render(50,silent=True);self.assertGreater(song,.05);self.assertLess(clip,song*.01)
    def test_speeds_and_cuts_keep_the_pitch_and_length(self):
        song,clip=self.render(50,sequence=[{'clip_id':'a','in':0,'frames':30,'speed':2},{'clip_id':'a','in':1,'frames':30,'speed':.5}])
        # Two tempo-changed takes are not phase aligned, so only require that the tone is clearly there.
        self.assertGreater(clip,song*.03)
    def test_levels_are_validated_and_saved_in_looks(self):
        self.assertEqual(assembly.validate_look({})['clip_audio'],0)
        self.assertEqual(assembly.validate_look({'clip_audio':30})['clip_audio'],30)
        for bad in (-1,101,True,'30'):
            with self.assertRaises(ValueError):assembly.validate_look({'clip_audio':bad})
    def test_near_silent_clips_are_not_boosted_into_noise(self):
        self.assertEqual(assembly_worker.clip_audio_gain(100,-8,-60),assembly_worker.MAX_CLIP_BOOST)
        self.assertAlmostEqual(assembly_worker.clip_audio_gain(10,-10,-30),0)
        for args in ((0,-8,-20),(30,None,-20),(30,-8,None)):self.assertIsNone(assembly_worker.clip_audio_gain(*args))


if __name__=='__main__':unittest.main()
