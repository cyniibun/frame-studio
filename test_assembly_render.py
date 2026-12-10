"""Acceptance with the user's real uploaded song and saved clips, never synthetic music."""
import copy
import fcntl
import json
import os
from pathlib import Path
import subprocess
import tempfile
import threading
import time
import unittest
import numpy as np
import clipper
import assembly
import assembly_worker

class RenderAcceptance(unittest.TestCase):
    def test_cancel_while_waiting_preserves_draft(self):
        with tempfile.TemporaryDirectory() as tmp:
            store=assembly.Store(Path(tmp)/'assembly')
            d=store.create({'title':'Cancel check','audio':{'duration':1},'assets':[{'id':'a','duration':2}],'sequence':[{'clip_id':'a','in':0,'frames':30}],'frames':30})
            folder=store.folder(d['id']);clipper.save(folder/'render.json',d);clipper.save(folder/'job.json',{'phase':'queued','pid':os.getpid(),'kind':'preview'})
            with (Path(tmp)/'.clipping-worker.lock').open('a') as slot:
                fcntl.flock(slot,fcntl.LOCK_EX)
                worker=threading.Thread(target=assembly_worker.run,args=(store.root,d['id']));worker.start();time.sleep(.15)
                self.assertEqual(store.job(d['id'])['phase'],'queued')
                with store.locked():clipper.save(folder/'job.json',{**store.job(d['id']),'cancel_requested':True})
                worker.join(3);self.assertFalse(worker.is_alive())
            self.assertEqual(store.job(d['id'])['phase'],'cancelled')
            self.assertEqual(store.detail(d['id'])['title'],'Cancel check')
            self.assertEqual(list(folder.glob('render-*')),[])
    def test_real_song_nonzero_start_render_has_exact_frames_and_audio_phase(self):
        reference=clipper.ROOT/'output/assembly/0791f7a15cfe4ac5aafe1fa9f2a7bad7/draft.json'
        if not reference.exists():self.skipTest('Saved real-media acceptance reference unavailable.')
        original=json.loads(reference.read_text());audio=original['audio']['source'];asset=next((a for a in original['assets'] if a['duration']>=3.1 and Path(a['source']['path']).is_file()),original['assets'][0])
        if not Path(audio['path']).is_file() or not Path(asset['source']['path']).is_file():self.skipTest('User source drive unavailable.')
        with tempfile.TemporaryDirectory() as tmp:
            store=assembly.Store(Path(tmp)/'assembly');snapshot=copy.deepcopy(original['audio']);snapshot.update(duration=3.013,words=[]);snapshot['section'].update(start=12.375,end=15.388)
            d=store.create({'title':'Offset acceptance','audio':snapshot,'assets':[asset],'sequence':[{'clip_id':asset['id'],'in':.1,'frames':45},{'clip_id':asset['id'],'in':.1,'frames':45,'speed':2}],'frames':90,'reframe':'16:9','hook':'Effect acceptance','hook_style':{**assembly.STYLE,'glow':True,'soften':True,'echo':True,'invert':True,'background':True,'outline_color':'#993300','background_color':'#224488'}})
            folder=store.folder(d['id']);clipper.save(folder/'render.json',d);clipper.save(folder/'job.json',{'phase':'queued','pid':os.getpid(),'kind':'preview'});assembly_worker.run(store.root,d['id'])
            self.assertEqual(store.job(d['id'])['phase'],'complete',store.job(d['id']).get('message'))
            output=folder/'preview.mp4';probe=clipper.probe(output);video=next(s for s in probe['streams'] if s['codec_type']=='video');self.assertEqual((video['width'],video['height'],int(video['nb_frames'])),(360,640,90))
            self.assertAlmostEqual(float(probe['format']['duration']),3,places=2)
            def decode(path,start):
                raw=subprocess.check_output(['ffmpeg','-v','error','-ss',str(start),'-i',str(path),'-t','2.8','-vn','-ar','8000','-ac','1','-f','f32le','pipe:1']);return np.frombuffer(raw,dtype='<f4')
            expected=decode(audio['path'],12.375);actual=decode(output,0);length=min(len(expected),len(actual));similarity=np.corrcoef(expected[:length],actual[:length])[0,1];self.assertGreater(similarity,.95)
            self.assertEqual(clipper.signature(Path(audio['path'])),audio);self.assertEqual(clipper.signature(Path(asset['source']['path'])),asset['source']);self.assertEqual(list(folder.glob('render-*')),[])

    def test_invert_changes_footage_only_inside_glyphs(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder=Path(tmp)
            draft={'hook':'TEST TEST','hook_size':32,'hook_position':'middle','hook_end':1,
                   'hook_style':{**assembly.STYLE,'invert':True,'color':'#ec00cc','outline':0,'shadow':0},
                   'lyrics':False}
            for filename,matte in [('captions.ass',False),('invert.ass',True)]:
                (folder/filename).write_text(assembly_worker.captions(draft,256,128,matte))
            source='color=0x202020:s=256x128,drawbox=x=128:y=0:w=128:h=128:color=0xe0e0e0:t=fill'
            raw=subprocess.check_output(['ffmpeg','-v','error','-f','lavfi','-i',source,
                '-vf',assembly_worker.caption_filter(True),'-frames:v','1','-pix_fmt','rgb24',
                '-f','rawvideo','pipe:1'],cwd=folder)
            pixels=np.frombuffer(raw,dtype='u1').reshape(128,256,3)
            self.assertGreater(np.count_nonzero(pixels[30:98,:128,0]>180),50)
            self.assertGreater(np.count_nonzero(pixels[30:98,128:,0]<70),50)
            self.assertTrue(np.all(pixels[:20,:128,0]<50))
            self.assertTrue(np.all(pixels[:20,128:,0]>200))

    def test_caption_effects_and_shape_are_visible_on_export(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder=Path(tmp)
            (folder/'fonts').symlink_to(clipper.ROOT/'ui'/'fonts')
            source='color=0x303030:s=360x640,drawbox=x=180:y=0:w=180:h=640:color=0xc0c0c0:t=fill'
            def render(changes):
                style=assembly.validate_style({**assembly.STYLE,'outline':0,'shadow':0,**changes})
                draft={'hook':'SIZE AND SHAPE\nFRAME EFFECTS','hook_style':style,
                       'hook_position':'middle','hook_size':40,'hook_end':1,'lyrics':False}
                (folder/'captions.ass').write_text(assembly_worker.captions(draft,360,640))
                if style['invert']:
                    (folder/'invert.ass').write_text(assembly_worker.captions(draft,360,640,matte=True))
                data=subprocess.check_output(['ffmpeg','-v','error','-f','lavfi','-i',source,
                    '-vf',assembly_worker.caption_filter(style['invert']),'-frames:v','1',
                    '-pix_fmt','rgb24','-f','rawvideo','pipe:1'],cwd=folder)
                return np.frombuffer(data,dtype='u1').astype('i2')
            baseline=render({})
            effects=({'invert':True},{'glow':True},{'shadow':4},{'soften':True},{'echo':True},
                     {'spacing':8},{'line_spacing':150},{'width':80},{'height':125},{'wrap_width':55})
            for effect in effects:
                with self.subTest(effect=effect):
                    self.assertGreater(np.count_nonzero(np.abs(render(effect)-baseline)>8),80)


class MirrorRenderTests(unittest.TestCase):
    def test_final_pass_flips_the_picture_but_not_the_hook_text(self):
        width,height=360,640
        draft={'hook':'READ ME','hook_style':dict(assembly.HOOK_STYLE),'hook_position':'middle',
               'hook_size':60,'hook_end':1,'lyrics':False,'mirror':True,'film_bars':8}
        with tempfile.TemporaryDirectory() as tmp:
            folder=Path(tmp)
            (folder/'fonts').symlink_to(clipper.ROOT/'ui'/'fonts')
            (folder/'captions.ass').write_text(assembly_worker.captions(draft,width,height))
            def render(picture,chain):
                raw=subprocess.check_output(['ffmpeg','-v','error','-f','lavfi','-i',f'color=black:s={width}x{height},{picture}',
                    '-vf',chain,'-frames:v','1','-pix_fmt','gray','-f','rawvideo','pipe:1'],cwd=folder)
                return np.frombuffer(raw,dtype='u1').reshape(height,width).astype(int)
            # A grey block on the left edge stands in for the footage.
            block='drawbox=x=0:y=200:w=40:h=60:color=gray:t=fill'
            chain=assembly.mirror_filter(draft)+assembly.film_bars_filter(draft,height)+assembly_worker.caption_filter(False)
            mirrored=render(block,chain)
            plain=render('null',assembly_worker.caption_filter(False))
            self.assertGreater(mirrored[210:250,width-35:].mean(),100,'the footage moved to the right edge')
            self.assertLess(mirrored[210:250,:35].mean(),10,'nothing is left on the left edge')
            text=plain[:,60:width-60]>175
            self.assertGreater(np.count_nonzero(text),100)
            self.assertLess(np.count_nonzero(np.abs(mirrored[:,60:width-60]-plain[:,60:width-60])>40),20,
                            'the hook renders exactly as unmirrored text')
            self.assertGreater(np.count_nonzero(np.abs(plain[:,::-1][:,60:width-60]-plain[:,60:width-60])>40),100,
                               'the check would notice reversed text')
            self.assertLess(mirrored[:round(height*.08)-2].max(),20,'film bars still drawn')


class HookInsetTests(unittest.TestCase):
    def test_export_leaves_space_inside_both_vertical_guides(self):
        width,height=360,640
        draft={'hook':'WHY ARE YOU THE DRAMA I CANNOT QUIT THIS TIME',
               'hook_style':{**assembly.HOOK_STYLE,'width':120,'wrap_width':155},
               'hook_position':'middle','hook_size':26,'hook_end':1,'lyrics':False}
        with tempfile.TemporaryDirectory() as tmp:
            folder=Path(tmp)
            (folder/'fonts').symlink_to(clipper.ROOT/'ui'/'fonts')
            (folder/'captions.ass').write_text(assembly_worker.captions(draft,width,height))
            pixels=subprocess.check_output(['ffmpeg','-v','error','-f','lavfi','-i',
                'color=black:s=360x640','-vf',assembly_worker.caption_filter(False),'-frames:v','1',
                '-pix_fmt','gray','-f','rawvideo','pipe:1'],cwd=folder)
            _,x=np.where(np.frombuffer(pixels,dtype='u1').reshape(height,width)>175)
            self.assertGreater(x.size,100)
            self.assertGreaterEqual(x.min(),round(width*.16))
            self.assertLess(x.max(),round(width*.84))

    def test_film_bars_cover_full_width_of_real_full_resolution_export(self):
        from unittest.mock import patch
        reference=clipper.ROOT/'output/assembly/d85e247bf6344c1098ddcf9dbd23f7a5/draft.json'
        if not reference.exists():self.skipTest('Affected real draft unavailable.')
        original=json.loads(reference.read_text())
        asset=next(a for a in original['assets'] if a['id']==original['sequence'][0]['clip_id'])
        if not Path(asset['source']['path']).is_file():self.skipTest('Source drive unavailable.')
        with tempfile.TemporaryDirectory() as tmp:
            store=assembly.Store(Path(tmp)/'assembly')
            output=Path(tmp)/'garage'/'exports';output.parent.mkdir()
            data=copy.deepcopy(original)
            data.update(frames=30,sequence=[{'clip_id':asset['id'],'in':0,'frames':30}],
                        film_bars=26,hook='',lyrics=False,assets=[asset])
            draft=store.create(data);folder=store.folder(draft['id'])
            clipper.save(folder/'render.json',draft)
            clipper.save(folder/'job.json',{'phase':'queued','pid':os.getpid(),'kind':'export'})
            with patch.object(assembly_worker,'EXPORT_FOLDER',output):
                assembly_worker.run(store.root,draft['id'])
            self.assertEqual(store.job(draft['id'])['phase'],'complete',store.job(draft['id']).get('message'))
            rendered=next(output.glob('*.mp4'))
            raw=subprocess.check_output(['ffmpeg','-v','error','-i',str(rendered),'-frames:v','1','-pix_fmt','rgb24','-f','rawvideo','-'])
            pixels=np.frombuffer(raw,np.uint8).reshape(1920,1080,3)
            size=round(1920*.26)
            self.assertLess(pixels[:size-2].max(),20)
            self.assertLess(pixels[-size+2:].max(),20)
            self.assertGreater(pixels[size+2:-size-2].max(),60)


class InvertOutlineTests(unittest.TestCase):
    def test_invert_turns_the_outline_off_in_the_render(self):
        import assembly, assembly_worker
        style = dict(assembly.HOOK_STYLE, outline=4, invert=True)
        self.assertEqual(assembly_worker.text_outline(style), 0)
        line = assembly_worker.style_line('Hook', style, 60, 5, 1080, 1920)
        self.assertEqual(line.split(',')[16], '0')
        self.assertEqual(assembly_worker.text_outline(dict(style, invert=False)), 4)


class ExportEncodingTests(unittest.TestCase):
    def test_exports_use_standard_settings_and_previews_stay_fast(self):
        def value(args, flag): return args[args.index(flag) + 1]
        export = assembly_worker.final_encode_args(True)
        self.assertEqual([value(export, f) for f in ('-profile:v', '-level:v', '-preset', '-crf', '-maxrate', '-g', '-sc_threshold')],
                         ['high', '4.1', 'medium', '18', '12M', '30', '0'])
        self.assertEqual([value(export, f) for f in ('-ar', '-ac', '-b:a', '-fps_mode', '-movflags')], ['48000', '2', '320k', 'cfr', '+faststart'])
        preview = assembly_worker.final_encode_args(False)
        self.assertEqual((value(preview, '-preset'), value(preview, '-crf')), ('veryfast', '26'))
        self.assertNotIn('-maxrate', preview)
        for args in (export, preview, assembly_worker.segment_encode_args(True)):
            self.assertEqual(value(args, '-colorspace'), 'bt709')


class StretchTokTakeTests(unittest.TestCase):
    """StretchTok: one clip, one take under one song section, no beat cuts."""
    asset={'id':'a','title':'Vault','duration':20}
    def audio(self,seconds=10):
        return {'section':{'name':'drop','start':30,'end':30+seconds},'duration':seconds,
                'words':[{'text':'early','start':1,'end':2},{'text':'edge','start':5.5,'end':6.5},{'text':'late','start':8,'end':9}]}
    def test_long_clip_is_one_real_speed_take(self):
        cuts,audio=assembly.single_take(self.asset,4,self.audio(),'trim')
        self.assertEqual(cuts,[{'clip_id':'a','in':4,'frames':300,'speed':1}])
        self.assertEqual(audio['duration'],10)
    def test_short_clip_trims_the_song_by_default(self):
        cuts,audio=assembly.single_take(self.asset,14,self.audio())
        self.assertEqual((len(cuts),cuts[0]['frames'],cuts[0]['speed']),(1,180,1))
        self.assertEqual((audio['duration'],audio['section']['end']),(6,36))
        self.assertEqual([(w['text'],w['end']) for w in audio['words']],[('early',2),('edge',6)])   # lyrics stop with the video
    def test_short_clip_can_slow_down_to_fit(self):
        cuts,audio=assembly.single_take(self.asset,12,self.audio(),'slow')
        self.assertEqual((len(cuts),cuts[0]['frames'],cuts[0]['speed']),(1,300,.8))
        self.assertEqual(audio['duration'],10)
        self.assertLessEqual(cuts[0]['frames']/30*cuts[0]['speed'],8)
    def test_slow_down_stops_at_half_speed_then_trims(self):
        cuts,audio=assembly.single_take(self.asset,17,self.audio(),'slow')
        self.assertEqual((cuts[0]['speed'],cuts[0]['frames']),(.5,180))
        self.assertEqual(audio['duration'],6)
    def test_short_clip_can_loop_from_its_start(self):
        cuts,_=assembly.single_take(self.asset,16,self.audio(),'loop')
        self.assertEqual([(c['in'],c['frames']) for c in cuts],[(16,120),(16,120),(16,60)])
    def test_under_a_second_of_footage_is_refused(self):
        with self.assertRaisesRegex(ValueError,'remains after its start'):assembly.single_take(self.asset,19.5,self.audio())
        with self.assertRaisesRegex(ValueError,'short clips'):assembly.single_take(self.asset,0,self.audio(),'bounce')
    def test_slow_takes_pass_sequence_validation(self):
        cuts,_=assembly.single_take(self.asset,12,self.audio(),'slow')
        self.assertEqual(assembly.validate_sequence(cuts,[self.asset],300)[0]['speed'],.8)
        with self.assertRaisesRegex(ValueError,'clip speed'):assembly.validate_sequence([{**cuts[0],'speed':.4}],[self.asset],300)
    def test_stretch_into_a_box_fills_it_without_crop(self):
        self.assertEqual(assembly.reframe_filter({'reframe':'3:4','stretch':True,'fit':'fit'},1080,1920),
                         'scale=1080:1440,pad=1080:1920:(ow-iw)/2:(oh-ih)/2:black')
        self.assertEqual(assembly.reframe_filter({'reframe':'9:16','stretch':True,'fit':'fit'},1080,1920),
                         'scale=1080:1920,pad=1080:1920:(ow-iw)/2:(oh-ih)/2:black')
        self.assertEqual(assembly.reframe_filter({'reframe':'original','stretch':True,'fit':'fit'},1080,1920),'scale=1080:1920')
        self.assertIn('crop',assembly.reframe_filter({'reframe':'3:4','stretch':False,'fit':'fit'},1080,1920))
        with self.assertRaisesRegex(ValueError,'stretch'):assembly.check_look({**assembly.LOOK_DEFAULTS,'stretch':'yes'})


class StretchTokCreateTests(unittest.TestCase):
    def setUp(self):
        from types import SimpleNamespace
        from unittest.mock import patch
        tmp=tempfile.TemporaryDirectory();self.addCleanup(tmp.cleanup)
        durations={'long':300,'mid':40,'short':6}
        rows=[{'id':key,'source_id':'s','source_name':'DJ set','title':key} for key in durations]
        song={'id':'song','title':'Drop','revision':1,'duration':60,'source':{},'words':[],'sections':[]}
        self.studio=SimpleNamespace(assembly_store=assembly.Store(Path(tmp.name)/'assembly'),bank=lambda:rows,
                                    audio_store=SimpleNamespace(detail=lambda key:dict(song),media=lambda key:None))
        patcher=patch.object(assembly,'asset_snapshot',side_effect=lambda _s,key,bank:{'id':key,'title':key,'duration':durations[key]})
        patcher.start();self.addCleanup(patcher.stop)
    def create(self,**data):
        return assembly.create_draft(self.studio,{'song_id':'song','start':10,'end':25,'mode':'stretchtok','aesthetic':'GTA 6',**data},batch='count' in data)
    def test_one_chosen_clip_and_range_makes_one_stretched_take(self):
        draft=self.create(clip_id='long',clip_start=120.5,aspect='3:4',hook='still in the mixer')
        self.assertEqual((draft['mode'],draft['reframe'],draft['stretch'],draft['format']),('stretchtok','3:4',True,'portrait'))
        self.assertEqual([(c['clip_id'],c['in'],c['frames'],c['speed']) for c in draft['sequence']],[('long',120.5,450,1)])
        self.assertEqual(([a['id'] for a in draft['assets']],draft['cut_times'],draft['hook'],draft['hook_end']),(['long'],[],'still in the mixer',15))
        self.assertEqual(assembly.regenerate(draft),draft['sequence'])
    def test_batch_rotates_clips_with_random_ranges(self):
        drafts=self.create(clips=['long','mid','short'],count=3,hooks=['a','b','c'])
        # Clips that cover the whole section rotate first; a too-short clip is only used when none do.
        self.assertEqual(sorted({d['sequence'][0]['clip_id'] for d in drafts}),['long','mid'])
        only_short=self.create(clips=['short'],count=2,hooks=['a','b'],short_clip='slow')
        self.assertEqual([(d['sequence'][0]['speed'],d['frames']) for d in only_short],[(.5,360)]*2)   # 6 s at 0.5× covers 12 s
        for d in drafts:
            cut=d['sequence'][0];self.assertLessEqual(cut['in']+cut['frames']/30,d['assets'][0]['duration'])
            self.assertEqual((d['frames'],d['reframe'],d['stretch']),(450,'9:16',True))
        self.assertEqual([d['title'] for d in drafts],['GTA 6 · Drop · 01','GTA 6 · Drop · 02','GTA 6 · Drop · 03'])
    def test_unknown_modes_and_aspects_are_refused(self):
        with self.assertRaisesRegex(ValueError,'montage, StretchTok, GIFTok or image'):self.create(mode='collage',clips=['long'])
        with self.assertRaisesRegex(ValueError,'9:16, 3:4'):self.create(clip_id='long',clip_start=0,aspect='16:10')


class StretchTokRenderTests(unittest.TestCase):
    """The exported StretchTok take: stretched into its box, exact length, slowed when the clip is short."""
    def setUp(self):
        tmp=tempfile.TemporaryDirectory();self.addCleanup(tmp.cleanup);self.dir=Path(tmp.name)
        self.song=self.dir/'song.wav'
        subprocess.run(['ffmpeg','-v','error','-f','lavfi','-i','sine=frequency=220:duration=4',str(self.song)],check=True)
        self.wide=self.dir/'wide.mp4'   # left third red, middle green, right third blue; 2 s long
        subprocess.run(['ffmpeg','-v','error','-f','lavfi','-i','color=c=red:s=640x360:r=30:d=2','-f','lavfi','-i',
                        'color=c=lime:s=640x360:r=30:d=2','-f','lavfi','-i','color=c=blue:s=640x360:r=30:d=2','-filter_complex',
                        '[0][1][2]hstack=3,scale=1920:1080','-pix_fmt','yuv420p',str(self.wide)],check=True)
        self.store=assembly.Store(self.dir/'assembly')
    def test_slowed_take_fills_the_3_4_box_for_the_whole_section(self):
        asset={'id':'w','title':'wide','duration':2,'source':clipper.signature(self.wide)}
        audio={'source':clipper.signature(self.song),'section':{'start':0,'end':3},'duration':3,'words':[]}
        cuts,audio=assembly.single_take(asset,0,audio,'slow')
        self.assertEqual(cuts[0]['speed'],.6666)
        draft=self.store.create({**assembly.stretch_look({},'3:4'),'title':'StretchTok','frames':90,'audio':audio,'assets':[asset],
                                 'sequence':cuts,'mode':'stretchtok','hook':'HOOK','hook_style':{**assembly.HOOK_STYLE,'invert':True}})
        folder=self.store.folder(draft['id'])
        clipper.save(folder/'render.json',draft);clipper.save(folder/'job.json',{'phase':'queued','pid':os.getpid(),'kind':'preview'})
        assembly_worker.run(self.store.root,draft['id'])
        self.assertEqual(self.store.job(draft['id'])['phase'],'complete',self.store.job(draft['id']).get('message'))
        output=folder/'preview.mp4'
        video=next(s for s in clipper.probe(output)['streams'] if s['codec_type']=='video')
        self.assertEqual((video['width'],video['height'],int(video['nb_frames'])),(360,640,90))
        raw=subprocess.check_output(['ffmpeg','-v','error','-i',str(output),'-f','rawvideo','-pix_fmt','rgb24','pipe:1'])
        frames=np.frombuffer(raw,np.uint8).reshape(-1,640,360,3)
        for index in (5,85):                       # last frame still has picture: slowed, not ended early
            frame=frames[index].astype(int)
            self.assertLess(frame[40,180].max(),30)                  # 3:4 box: black above (640-480)/2=80 px
            self.assertLess(frame[600,180].max(),30)
            for y in (100,540):                                      # whole width kept top to bottom of the box
                self.assertGreater(frame[y,15,0],180);self.assertLess(frame[y,15,2],90)      # red left edge
                self.assertGreater(frame[y,345,2],180);self.assertLess(frame[y,345,0],90)    # blue right edge


class GifTokRenderTests(unittest.TestCase):
    def test_looped_gif_renders_full_length_without_drift(self):
        import single_shot
        with tempfile.TemporaryDirectory() as tmp:
            tmp=Path(tmp);gif=tmp/'count.gif';song=tmp/'song.wav'
            subprocess.run(['ffmpeg','-v','error','-f','lavfi','-i','color=c=gray:s=160x120:r=10,format=gray,geq=lum=N*35','-frames:v','7',str(gif)],check=True)
            subprocess.run(['ffmpeg','-v','error','-f','lavfi','-i','sine=frequency=220:duration=6',str(song)],check=True)
            clip=tmp/'count.mp4';duration=single_shot.convert_gif(gif,clip)
            self.assertAlmostEqual(duration,.7,delta=.02)
            store=assembly.Store(tmp/'assembly')
            asset={'id':'g','title':'count','duration':duration,'source':clipper.signature(clip)}
            audio={'source':clipper.signature(song),'section':{'start':0,'end':5},'duration':5,'words':[]}
            draft=store.create({**assembly.stretch_look({},'9:16'),'title':'GIFTok','frames':150,'audio':audio,'assets':[asset],'mode':'giftok',
                                'sequence':[{'clip_id':'g','in':0,'frames':150,'speed':1,'loop':True}],'hook':'','clip_audio':0})
            folder=store.folder(draft['id'])
            clipper.save(folder/'render.json',draft);clipper.save(folder/'job.json',{'phase':'queued','pid':os.getpid(),'kind':'preview'})
            assembly_worker.run(store.root,draft['id'])
            self.assertEqual(store.job(draft['id'])['phase'],'complete',store.job(draft['id']).get('message'))
            raw=subprocess.check_output(['ffmpeg','-v','error','-i',str(folder/'preview.mp4'),'-f','rawvideo','-pix_fmt','gray','pipe:1'])
            frames=np.frombuffer(raw,np.uint8).reshape(-1,640,360).astype(int)
            self.assertEqual(len(frames),150)
            for k in range(1,7):   # every 0.7 s (21 frames at 30 fps) the GIF is back on its first frame
                self.assertLess(np.abs(frames[21*k]-frames[0]).mean(),4,k)
            self.assertGreater(np.abs(frames[10]-frames[0]).mean(),40)   # mid-loop the GIF has moved on

def sfnt_tables(path):
    import struct
    data=path.read_bytes()
    start=struct.unpack('>I',data[12:16])[0] if data[:4]==b'ttcf' else 0
    count=struct.unpack('>H',data[start+4:start+6])[0]
    return data,{data[start+12+16*i:start+16+16*i]:struct.unpack('>I',data[start+20+16*i:start+24+16*i])[0] for i in range(count)}


def font_height(path):
    """Windows ascent + descent in em, the height libass scales to the ASS font size."""
    import struct
    data,tables=sfnt_tables(path)
    em=struct.unpack('>H',data[tables[b'head']+18:tables[b'head']+20])[0]
    ascent,descent=struct.unpack('>HH',data[tables[b'OS/2']+74:tables[b'OS/2']+78])
    return (ascent+descent)/em


def postscript_name(path):
    import struct
    data,tables=sfnt_tables(path);base=tables[b'name']
    count,strings=struct.unpack('>HH',data[base+2:base+6])
    for i in range(count):
        platform,_,_,name,length,offset=struct.unpack('>6H',data[base+6+12*i:base+18+12*i])
        if name==6:
            raw=data[base+strings+offset:base+strings+offset+length]
            return raw.decode('utf-16-be' if platform in (0,3) else 'latin-1')


class HookFontMatchTests(unittest.TestCase):
    """The editor preview sizes text from assemblyFontHeight; these check it against the faces libass really uses."""
    # The family names the export writes into its ASS styles, read from style_line itself.
    FAMILIES={key:assembly_worker.style_line('Hook',{**assembly.STYLE,'font':key},40,5,360,640).split(',')[1]
              for key in ('tiktok','elegance','eb_garamond','typewriter','handwriting','neon','sans','serif','mono')}

    def faces(self,styles,italic=False):
        """Render one line per (family,bold) and return libass's fontselect choice for each."""
        import re
        with tempfile.TemporaryDirectory() as tmp:
            folder=Path(tmp);(folder/'fonts').symlink_to(clipper.ROOT/'ui'/'fonts')
            lines=''.join(f'Style: S{i},{family},40,&H00FFFFFF,&H00FFFFFF,&H00000000,&H00000000,{-1 if bold else 0},{-1 if italic else 0},0,0,100,100,0,0,1,0,0,7,0,0,0,1\n' for i,(family,bold) in enumerate(styles))
            events=''.join(f'Dialogue: 0,0:00:00.00,0:00:01.00,S{i},,0,0,0,,{{\\pos(10,{20+50*i})}}Hamburg\n' for i in range(len(styles)))
            (folder/'t.ass').write_text('[Script Info]\nScriptType: v4.00+\nPlayResX: 360\nPlayResY: 640\n[V4+ Styles]\n'
                'Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding\n'
                +lines+'[Events]\nFormat: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text\n'+events)
            log=subprocess.run(['ffmpeg','-v','verbose','-nostdin','-f','lavfi','-i','color=black:s=360x640','-vf','ass=t.ass:fontsdir=fonts',
                                '-frames:v','1','-f','null','-'],cwd=folder,capture_output=True,text=True).stderr
        chosen={(m[1],int(m[2])>=700):m[3].strip() for m in re.finditer(r'fontselect: \((.+?), (\d+), \d+\) -> ([^,]+),',log)}
        return {style:chosen.get((style[0],style[1])) for style in styles}

    def test_bold_eb_garamond_exports_with_the_real_bold_face(self):
        self.assertEqual(self.faces([('EB Garamond',True),('EB Garamond',False)]),
                         {('EB Garamond',True):'EBGaramond-Bold',('EB Garamond',False):'EBGaramond-Regular'})

    def test_tiktok_sans_exports_with_its_own_files_not_a_fallback(self):
        # The bundled files' family (name ID 1) is "TikTok Sans 36pt"; plain "TikTok Sans" fell back to Helvetica.
        family=self.FAMILIES['tiktok']
        self.assertEqual(self.faces([(family,True),(family,False)]),
                         {(family,True):'TikTokSans-36ptBold',(family,False):'TikTokSans-36pt'})
        # Bold italic TikTok Sans is written as plain italic (style_line), which is the Oblique file.
        self.assertEqual(self.faces([(family,False)],italic=True),{(family,False):'TikTokSans-36ptItalic'})

    def test_preview_font_heights_match_the_faces_libass_uses(self):
        import re
        table=re.search(r'const assemblyFontHeight=\{([^}]*)\}',(clipper.ROOT/'ui'/'assembly.js').read_text())[1]
        heights={key:float(value) for key,value in re.findall(r'(\w+):([\d.]+)',table)}
        self.assertEqual(set(heights),set(self.FAMILIES))
        bundled={postscript_name(path):path for path in (clipper.ROOT/'ui'/'fonts').glob('*.ttf')}
        styles=[(family,bold) for family in self.FAMILIES.values() for bold in (False,True)]
        for (family,bold),face in self.faces(styles).items():
            key=next(k for k,v in self.FAMILIES.items() if v==family)
            with self.subTest(family=family,bold=bold):
                self.assertIsNotNone(face)
                path=Path(face) if face.startswith('/') else bundled.get(face)
                if path is None or not path.exists():self.skipTest(f'{family} is not installed here')
                self.assertAlmostEqual(heights[key],font_height(path),places=3)

    def test_export_draws_an_em_of_size_over_height_and_steps_lines_by_size(self):
        width,height=1080,1920
        draft={'hook':'HHH\nHHH','hook_style':{**assembly.HOOK_STYLE,'font':'eb_garamond','bold':True,'outline':0,'shadow':0,'invert':False},
               'hook_position':'middle','hook_size':100,'hook_end':1,'lyrics':False}
        with tempfile.TemporaryDirectory() as tmp:
            folder=Path(tmp);(folder/'fonts').symlink_to(clipper.ROOT/'ui'/'fonts')
            (folder/'captions.ass').write_text(assembly_worker.captions(draft,width,height))
            raw=subprocess.check_output(['ffmpeg','-v','error','-f','lavfi','-i',f'color=black:s={width}x{height}','-vf',
                assembly_worker.caption_filter(False),'-frames:v','1','-pix_fmt','gray','-f','rawvideo','pipe:1'],cwd=folder)
        rows=np.where((np.frombuffer(raw,dtype='u1').reshape(height,width)>128).any(1))[0]
        breaks=np.where(np.diff(rows)>1)[0]
        self.assertEqual(len(breaks),1,'two lines')
        cap=rows[breaks[0]]-rows[0]+1
        self.assertEqual(rows[breaks[0]+1]-rows[0],100,'lines step by the ASS size')
        # EB Garamond's H is 0.658 em tall (the bold face matches); an em of 100/1.437 px gives 45.8 px.
        self.assertLessEqual(abs(cap-100/1.437*.658),1.5)
