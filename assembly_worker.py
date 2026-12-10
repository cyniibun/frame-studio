"""One cancellable render, serialized with clipping and audio processing."""
from processing_slot import processing_slot
import re
import json
import math
import os
import shutil
from pathlib import Path
import selectors
import subprocess
import sys
import tempfile
import time
import clipper
from assembly import Store, validate_sequence, STYLE, reframe_filter, film_bars_filter, mirror_filter, solarize_filter, photo_box, EXPORT_FOLDER
from audio_library import read
import phone_handoff
import photo_moments
from photo_library import PhotoStore


def verify(identity):
    path=Path(identity['path'])
    if not path.is_file() or clipper.signature(path)!=identity:raise ValueError('Source file missing or changed. Restore the original file or create a new draft.')
    return path


def stamp(seconds):
    ticks=round(seconds*100);return f'{ticks//360000}:{ticks//6000%60:02}:{ticks//100%60:02}.{ticks%100:02}'


def literal(text):return str(text).replace('\\','\\\\').replace('{','\\{').replace('}','\\}').replace('\r','').replace('\n',r'\N')


def ass_color(value,alpha):
    r,g,b=value[1:3],value[3:5],value[5:7]
    return f'&H{alpha:02X}{b}{g}{r}'.upper()


def caption_width(name,style,width):
    span=width*.68*style.get('wrap_width',100)/100
    if name in ('Hook','HookBox'):
        # The guides start at 10%; reserve a further 6% per side for the hook.
        edge=max(text_outline(style),8 if style.get('background') else 0,
                 11 if style.get('echo') else 0,12 if style.get('glow') else 0,style['shadow'])
        span=min(span,width*.68)-2*edge*max(1,style.get('width',100)/100)
    return max(1,span)


def text_outline(style):
    # Invert shows the footage through the letters; an outline would cover it, so Invert turns it off.
    return 0 if style.get('invert') else style['outline']


def style_line(name,style,size,align,width,height,box=False):
    alpha=round((100-style['opacity'])*255/100)
    primary=ass_color(style['color'],255 if box else alpha)
    border=ass_color(style.get('background_color','#000000') if box else style.get('outline_color','#000000'),alpha)
    outline=8 if box else text_outline(style)
    shadow=0 if box else style['shadow']
    margin=max(1,math.ceil((width-caption_width(name,style,width))/2))
    # libass matches the family in name ID 1; the bundled TikTok Sans files call it "TikTok Sans 36pt".
    font={'sans':'Arial','serif':'Georgia','mono':'Courier New','tiktok':'TikTok Sans 36pt','elegance':'Cormorant Garamond','eb_garamond':'EB Garamond','typewriter':'Source Code Pro','handwriting':'Yesteryear','neon':'Abel'}[style['font']]
    return f"Style: {name},{font},{size},{primary},&H00FFFFFF,{border},&H{alpha:02X}000000,{-1 if style['bold'] and not (style['font']=='tiktok' and style['italic']) else 0},{-1 if style['italic'] else 0},0,0,{style.get('width',100)},{style.get('height',100)},{style['spacing']},0,{3 if box else 1},{outline},{shadow},{align},{margin},{margin},{round(height*.15)},1\n"

def styled_text(text,style):
    return literal(text.upper() if style['case']=='upper' else text.lower() if style['case']=='lower' else text)

def caption_events(name,layer,start,end,text,style,align,x,y,matte,wrap=True):
    if matte and not style.get('invert'):return ''
    prefix=f'{start},{end},{name},,0,0,0,,'
    wrapping='' if wrap else r'\q2'
    tags=rf'\an{align}\pos({x:.2f},{y:.2f}){wrapping}'
    text=styled_text(text,style)
    alpha=round((100-style['opacity'])*255/100)
    events=[]
    if not matte and style.get('glow'):
        glow_alpha=round(255-(255-alpha)*.65)
        events.append(rf'{{{tags}\bord9\shad0\blur7\3c&HFFFFFF&\1a&HFF&\3a&H{glow_alpha:02X}&}}')
    if not matte and style.get('echo'):
        echo_alpha=round(255-(255-alpha)*.35)
        echo_pos=rf'\an{align}\pos({x+9:.2f},{y+4:.2f}){wrapping}'
        events.append(rf'{{{echo_pos}\bord0\shad0\blur2\1a&H{echo_alpha:02X}&}}')
    blur=r'\blur2' if style.get('soften') else ''
    if not matte and style.get('invert'):blur+=r'\1a&HFF&'
    layers=[]
    if not matte and style.get('background'):
        layers.append(f'Dialogue: {layer},{start},{end},{name}Box,,0,0,0,,{{{tags}}}{text}\n')
    layers.extend(f'Dialogue: {layer+1},{prefix}{effect}{text}\n' for effect in events)
    layers.append(f'Dialogue: {layer+2},{prefix}{{{tags}{blur}}}{text}\n' if tags or blur else f'Dialogue: {layer+2},{prefix}{text}\n')
    return ''.join(layers)


def spaced_caption(name,layer,start,end,text,style,size,position,width,height,matte):
    spacing=style.get('line_spacing',100)
    anchor = {'upper': .19, 'middle': .5, 'lower': .81}[position] * height
    if spacing == 100:
        return caption_events(name,layer,start,end,text,style,5,width/2,anchor,matte)

    limit=caption_width(name,style,width)
    scale=style.get('width',100)/100

    def text_width(value):
        advances=sum(.28 if c in ' ilI.,!|:;’' else .84 if c in 'MWmw@' else .56 if ord(c)<128 else .95 for c in value)
        return (advances*size+max(0,len(value)-1)*style['spacing'])*scale

    text=text.upper() if style['case']=='upper' else text.lower() if style['case']=='lower' else text
    lines=[]
    for paragraph in text.split('\n'):
        line=''
        for word in paragraph.split():
            candidate=f'{line} {word}' if line else word
            if line and text_width(candidate)>limit:
                lines.append(line)
                line=word
            else:
                line=candidate
        lines.append(line)
    step=size*1.18*style.get('height',100)/100*spacing/100
    first = anchor - (len(lines) - 1) * step / 2
    return ''.join(caption_events(name,layer,start,end,line,style,
                   5,width/2,first+index*step,matte,wrap=False)
                   for index,line in enumerate(lines) if line)


def captions(draft,width,height,matte=False):
    def styles(name,style,size,align):
        if matte:
            style={**style,'color':'#ffffff','outline':0,'shadow':0}
        result=style_line(name,style,size,align,width,height)
        if not matte and style.get('background'):
            result+=style_line(name+'Box',style,size,align,width,height,box=True)
        return result
    # ASS uses full canvas coordinates; libass scales the same document for preview.
    content=f'''[Script Info]
ScriptType: v4.00+
PlayResX: {width}
PlayResY: {height}
WrapStyle: 1
[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
{styles('Hook',draft.get('hook_style',STYLE),draft['hook_size'],8)}{styles('Lyrics',draft.get('lyric_style',STYLE),draft.get('lyric_size',round(width*.042)),{'upper':8,'middle':5,'lower':2,'hidden':2}[draft.get('lyric_position','lower')])}[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
'''
    if draft['hook'] and draft['hook_end']>0 and draft['hook_position']!='hidden':
        content+=spaced_caption('Hook',3,'0:00:00.00',stamp(draft['hook_end']),draft['hook'],
                                draft.get('hook_style',STYLE),draft['hook_size'],draft['hook_position'],width,height,matte)
    if draft['lyrics'] and draft.get('lyric_position')!='hidden':
        lines=[]
        for word in draft['audio']['words']:
            if lines and lines[-1]['line']==word.get('line') and word['start']-lines[-1]['end']<2:
                lines[-1]['text']+=' '+word['text'];lines[-1]['end']=word['end']
            else:lines.append(dict(word))
        for line in lines:
            content+=spaced_caption('Lyrics',0,stamp(line['start']),stamp(line['end']),line['text'],
                                    draft.get('lyric_style',STYLE),draft.get('lyric_size',round(width*.042)),
                                    draft.get('lyric_position','lower'),width,height,matte)
    return content


# Exports match what mainstream editors (Flowstage/Remotion, CapCut) hand TikTok: H.264 High@4.1, CRF 18 with a
# VBV cap, closed one-second GOPs, 30 fps CFR, bt709 limited range, AAC-LC 48 kHz stereo 320k, moov first.
COLOR_TAGS=['-colorspace','bt709','-color_primaries','bt709','-color_trc','bt709','-color_range','tv']
TO_HD='scale=out_color_matrix=bt709:out_range=tv,format=yuv420p'
_colour_tags={}


def untagged_as_hd(path):
    """Filter prefix that labels an untagged clip as HD (bt709), as players assume, so converting to bt709 keeps its values."""
    key=str(path)
    if key not in _colour_tags:
        stream=next((s for s in clipper.probe(path)['streams'] if s.get('codec_type')=='video'),{})
        _colour_tags[key]=stream.get('color_space') not in (None,'','unknown')
    return '' if _colour_tags[key] else 'setparams=colorspace=bt709:color_primaries=bt709:color_trc=bt709:range=tv,'


def segment_encode_args(full):
    return ['-c:v','libx264','-threads','0','-preset','veryfast','-crf','22' if full else '26','-pix_fmt','yuv420p',*COLOR_TAGS]


def final_encode_args(full,review=False):
    """Video, audio and container settings for the last pass. Previews stay fast; exports use the standard profile.
    Review renders (the Review feed) are full size and fast, at a quality where burned-in text stays sharp."""
    video=(['-profile:v','high','-level:v','4.1','-preset','medium','-crf','18','-maxrate','12M','-bufsize','24M',
            '-g','30','-keyint_min','30','-sc_threshold','0'] if full else ['-preset','veryfast','-crf','20' if review else '26'])
    return ['-r','30','-fps_mode','cfr','-c:v','libx264','-threads','0',*video,'-pix_fmt','yuv420p',*COLOR_TAGS,
            '-c:a','aac','-profile:a','aac_low','-b:a','320k' if full else '192k','-ar','48000','-ac','2',
            '-metadata:s:v:0','handler_name=VideoHandler','-metadata:s:a:0','handler_name=SoundHandler','-movflags','+faststart']


def caption_filter(inverted):
    overlay='ass=captions.ass:fontsdir=fonts'
    if not inverted:return overlay
    return (
        'format=gbrp,split=3[original][negative][mask];'
        f'[original]{overlay}[styled];'
        '[negative]negate[negated];'
        '[mask]drawbox=color=black:t=fill,ass=invert.ass:fontsdir=fonts[letters];'
        '[styled][negated][letters]maskedmerge,format=yuv420p'
    )


MAX_CLIP_BOOST=24


def mean_volume(path,start=0,duration=None):
    """Average level in dB of an audio file or section, or None when there is nothing audible to measure."""
    span=['-t',str(duration)] if duration else []
    result=subprocess.run(['ffmpeg','-hide_banner','-nostdin','-ss',str(start),*span,'-i',str(path),'-vn','-af','aformat=channel_layouts=stereo,volumedetect','-f','null','-'],capture_output=True,text=True)
    match=re.search(r'mean_volume: (-?[\d.]+) dB',result.stderr)
    return float(match[1]) if match and float(match[1])>-75 else None


def clip_audio_gain(level,song,clips):
    """dB to add so clip audio at 100 is as loud as the song, less below that. Near-silent clips are never boosted far into noise."""
    if not level or song is None or clips is None:return None
    return min(MAX_CLIP_BOOST,song-clips+20*math.log10(level/100))


def clip_audio_args(path,cut,has_audio):
    """ffmpeg arguments for one block's own sound: exactly the block's length, 48 kHz stereo, silent when there is none."""
    seconds=cut['frames']/30
    if not has_audio:
        return ['-f','lavfi','-i','anullsrc=r=48000:cl=stereo','-t',seconds]
    speed=cut.get('speed',1);fade=min(.01,seconds/4)
    chain=(f'asetpts=PTS-STARTPTS,atempo={speed},' if speed!=1 else 'asetpts=PTS-STARTPTS,')
    # Short fades keep hard cuts between clips from clicking.
    chain+=f'aresample=48000,apad,atrim=duration={seconds},afade=t=in:d={fade},afade=t=out:st={seconds-fade}:d={fade}'
    return ['-ss',cut['in'],'-i',path,'-vn','-map','0:a:0','-af',chain,'-t',seconds]


def audio_args(draft,source,song_chain,duration,clips=None,gain=None):
    """Inputs and audio options for the last pass: the song alone, or the song with clip audio mixed under it."""
    inputs=['-ss',draft['audio']['section']['start'],'-i',source]
    if clips is None or gain is None:return inputs,['-map','0:v:0','-map','1:a:0','-af',song_chain]
    graph=(f'[1:a:0]{song_chain},aresample=48000,aformat=channel_layouts=stereo[song];[2:a:0]volume={gain:.2f}dB,aformat=channel_layouts=stereo[clips];'
           f'[song][clips]amix=inputs=2:duration=first:normalize=0,alimiter=limit=0.98:level=disabled:latency=1,atrim=duration={duration}[mix]')
    return inputs+['-i',clips],['-filter_complex',graph,'-map','0:v:0','-map','[mix]']


def run(root,key):
    store=Store(root);folder=store.folder(key);job=store.job(key);draft=read(folder/'render.json');started=time.time()
    phone=job.get('kind')=='phone'
    # The phone copy leaves the hook off; it goes on in the TikTok app as native text.
    if phone:draft=dict(draft,hook_position='hidden')
    def update(**changes):
        with store.locked():
            current=read(folder/'job.json',{});current.update(changes);clipper.save(folder/'job.json',current)
    def check():
        if read(folder/'job.json',{}).get('cancel_requested'):raise InterruptedError('Render cancelled. Draft edits and finished exports are safe.')
    def ffmpeg(args,stage,base,total,cwd):
        update(phase='running',stage=stage,done=base,total=total)
        with (folder/'ffmpeg.log').open('w') as errors:
            process=subprocess.Popen(['ffmpeg','-v','error','-nostdin','-y','-progress','pipe:1','-nostats',*map(str,args)],stdout=subprocess.PIPE,stderr=errors,cwd=cwd,text=True)
            selector=selectors.DefaultSelector();selector.register(process.stdout,selectors.EVENT_READ)
            try:
                while True:
                    check()
                    for ready,_ in selector.select(.2):
                        line=ready.fileobj.readline().strip()
                        if line.startswith('out_time_us='):
                            try:update(done=min(total,base+int(line.split('=')[1])/1000000))
                            except ValueError:pass
                    if process.poll() is not None:break
                if process.returncode:raise ValueError('Render failed: '+(folder/'ffmpeg.log').read_text()[-1600:])
            finally:
                selector.close();process.stdout.close()
                if process.poll() is None:process.terminate();process.wait(timeout=10)
    partial=None
    try:
        with processing_slot(Path(root).parent/'.clipping-worker.lock', priority='export' if job['kind'] in ('export','phone') else 'audio', check=check):
            if draft.get('mode')=='image':
                import single_shot
                single_shot.run_image_job(store,key,job,draft,update,check,PhotoStore(Path(root).parent/'photos'),EXPORT_FOLDER);return
            update(phase='running',stage='Checking source files',done=0,total=0)
            validate_sequence(draft['sequence'],draft['assets'],draft['frames'],draft.get('photo_assets',[]))
            photos=PhotoStore(Path(root).parent/'photos')
            def verify_media():
                for key in {cut['clip_id'] for cut in draft['sequence'] if 'clip_id' in cut}:verify(assets[key]['source'])
                # A moved or edited photo stops the render with its filename.
                for key in dict.fromkeys(p for cut in draft['sequence'] for p in cut.get('photos',[])):photos.snapshot(key)
            source=verify(draft['audio']['source']);assets={a['id']:a for a in draft['assets']}
            verify_media()
            full=job['kind'] in ('export','phone');review=job['kind']=='review';width,height=(1080,1920)
            target=(width,height) if full or review else (width//3,height//3)
            duration=draft['frames']/30;total=duration*2
            with tempfile.TemporaryDirectory(prefix='render-',dir=folder) as tmp:
                workspace=Path(tmp);files=[];done=0
                (workspace/'fonts').symlink_to(Path(__file__).resolve().parent/'ui'/'fonts',target_is_directory=True)
                transition=draft.get('transition','cut')
                for index,cut in enumerate(draft['sequence']):
                    check();segment=workspace/f'{index:04}.mp4';files.append(segment)
                    if cut.get('type','clip')!='clip':
                        images=[photos.image(key,'render') for key in cut['photos']]
                        ffmpeg([*photo_moments.segment_args(cut,images,*photo_box(draft,*target),canvas=target),'-an','-frames:v',cut['frames'],*segment_encode_args(full or review),segment],f'Preparing photo {cut["type"]} {index+1} of {len(draft["sequence"])}',done,total,workspace)
                        actual=clipper.probe(segment)
                        if int(next(s for s in actual['streams'] if s['codec_type']=='video')['nb_frames'])!=cut['frames']:raise ValueError('A photo block rendered the wrong length. Retry the render.')
                        done+=cut['frames']/30;continue
                    path=verify(assets[cut['clip_id']]['source'])
                    w,h=target
                    framing=reframe_filter(draft,w,h)
                    speed=cut.get('speed',1)
                    # A final frame may straddle a fractional source in-point after seek.
                    timing=f'setpts=(PTS-STARTPTS)/{speed},fps=30:round=up,tpad=stop_mode=clone:stop=1'
                    # A looping GIF cut replays the whole clip with its own frame timing (no drift per loop).
                    inputs=['-stream_loop','-1','-i',path] if cut.get('loop') else ['-ss',cut['in'],'-i',path]
                    picture=f'{untagged_as_hd(path)}{timing},{framing},setsar=1,{TO_HD}'
                    filters=['-vf',picture]
                    # Dissolves only join two clips; photo-block boundaries are hard cuts.
                    fade_frames=min(7,cut['frames'])-1 if index and draft['sequence'][index-1].get('type','clip')=='clip' else 0
                    if index and fade_frames and transition=='flash':
                        filters=['-vf',f'{picture},fade=in:s=0:n={fade_frames}:color=white']
                    elif index and fade_frames and transition=='cross':
                        previous_frames=draft['sequence'][index-1]['frames']
                        inputs+=['-i',files[-2]]
                        filters=['-filter_complex_threads','1','-filter_complex',
                            f'[0:v]{picture},format=yuva420p,fade=in:s=0:n={fade_frames}:alpha=1[incoming];'
                            f'[1:v]trim=start_frame={previous_frames-1},loop=loop=-1:size=1:start=0,setpts=N/(30*TB)[outgoing];'
                            f'[outgoing][incoming]overlay=shortest=1,{TO_HD}']
                    ffmpeg([*inputs,'-an',*filters,'-frames:v',cut['frames'],*segment_encode_args(full or review),segment],f'Preparing clip {index+1} of {len(draft["sequence"])}',done,total,workspace)
                    actual=clipper.probe(segment);count=int(next(s for s in actual['streams'] if s['codec_type']=='video')['nb_frames'])
                    if count!=cut['frames']:raise ValueError('A source ended early at the selected speed. Move its in point earlier, shorten the cut, or choose a longer clip.')
                    done+=cut['frames']/30
                (workspace/'segments.txt').write_text(''.join(f"file '{p.name}'\n" for p in files))
                (workspace/'captions.ass').write_text(captions(draft,width,height))
                inverted=any(draft.get(field,{}).get('invert') for field in ('hook_style','lyric_style'))
                if inverted:
                    (workspace/'invert.ass').write_text(captions(draft,width,height,matte=True))
                level=draft.get('clip_audio',0);sound=gain=None
                if level and any('clip_id' in cut for cut in draft['sequence']):
                    sound=workspace/'clips.wav';tracks=[]
                    for index,cut in enumerate(draft['sequence']):
                        path=assets[cut['clip_id']]['source']['path'] if cut.get('type','clip')=='clip' else None
                        has_audio=path is not None and any(s['codec_type']=='audio' for s in clipper.probe(path)['streams'])
                        track=workspace/f'{index:04}.wav';tracks.append(track)
                        ffmpeg([*clip_audio_args(path,cut,has_audio),'-ar','48000','-ac','2','-c:a','pcm_s16le',track],f'Preparing clip audio {index+1} of {len(draft["sequence"])}',duration,total,workspace)
                    (workspace/'sounds.txt').write_text(''.join(f"file '{p.name}'\n" for p in tracks))
                    ffmpeg(['-f','concat','-safe','1','-i','sounds.txt','-c','copy',sound],'Joining clip audio',duration,total,workspace)
                    update(phase='running',stage='Balancing clip audio with the song')
                    gain=clip_audio_gain(level,mean_volume(source,draft['audio']['section']['start'],duration),mean_volume(sound))
                destination=folder/('review.mp4' if review else 'preview.mp4')
                if full:
                    title = clipper.slug(draft.get('title', 'Frame video')).replace('_', ' ')
                    destination=EXPORT_FOLDER/f'{title} - {key}-r{draft["revision"]}-{int(time.time())}.mp4'
                if phone:
                    destination=phone_handoff.OUTBOX/f'{title} - no hook - r{draft["revision"]}-{int(time.time())}.mp4'
                partial=workspace/'finished.mp4'
                song_chain=f'atrim=duration={min(duration,draft["audio"]["duration"])},apad,atrim=duration={duration},asetpts=PTS-STARTPTS'
                audio_inputs,audio_options=audio_args(draft,source,song_chain,duration,sound,gain)
                ffmpeg(['-f','concat','-safe','1','-i','segments.txt',*audio_inputs,*audio_options,'-vf',solarize_filter(draft)+mirror_filter(draft)+film_bars_filter(draft,target[1])+caption_filter(inverted)+','+TO_HD,'-t',duration,'-frames:v',draft['frames'],*final_encode_args(full,review),partial],'Adding audio and text',duration,total,workspace)
                check();verify(draft['audio']['source'])
                verify_media()
                if phone:
                    destination.parent.mkdir(parents=True,exist_ok=True)
                    shutil.move(partial,destination)
                    update(phase='running',stage='Sending to phone',done=total,total=total)
                    sent=phone_handoff.deliver(destination,job.get('phone',{}))
                    if job.get('phone',{}).get('export'):
                        from schedule import Calendar
                        Calendar(store).phone_sent(job['phone']['export'],str(destination))
                    update(phase='complete',stage='Sent to phone',done=total,total=total,message='Check Messages on your phone: video, then hook, then caption.',file=str(destination),sent_to=sent['handle'],finished_at=time.time())
                    return
                if full:
                    if not destination.parent.parent.is_dir():
                        raise ValueError(f'The library folder {destination.parent.parent} is not available. Connect its drive and retry the export.')
                    destination.parent.mkdir(exist_ok=True)
                    if destination.parent.is_symlink():
                        raise ValueError('Frame Exports must be a real folder inside the library, not a link.')
                    pending = None
                    try:
                        with tempfile.NamedTemporaryFile(dir=destination.parent, prefix='.frame-', suffix='.partial', delete=False) as copied:
                            pending = Path(copied.name)
                            with partial.open('rb') as rendered:
                                shutil.copyfileobj(rendered, copied)
                        check()
                        # NamedTemporaryFile is owner-only (0600); a finished export is an ordinary file.
                        pending.chmod(0o644)
                        pending.replace(destination)
                    finally:
                        if pending is not None:
                            pending.unlink(missing_ok=True)
                else:
                    partial.replace(destination)
                manifest={'revision':draft['revision'],'file':str(destination),'created':time.time(),'duration':duration}
                if full and draft['audio'].get('tiktok_sound_url'):
                    manifest['tiktok_sound_url'] = draft['audio']['tiktok_sound_url']
                with store.locked():clipper.save(folder/('export.json' if full else 'review.json' if review else 'preview.json'),manifest)
                if full:
                    from schedule import Calendar
                    try:
                        Calendar(store).remember(destination.name, draft)
                    except (ValueError, OSError) as error:
                        print(f'Schedule metadata could not be saved: {error}', file=sys.stderr)
                update(phase='complete',stage='Export ready' if full else 'Review render ready' if review else 'Preview ready',done=total,total=total,message=f'Saved in {destination.parent}.' if full else 'Saved locally.',finished_at=time.time())
    except InterruptedError as error:update(phase='cancelled',stage='Cancelled',message=str(error),finished_at=time.time())
    except Exception as error:update(phase='error',stage='Could not render',message=str(error),finished_at=time.time())

if __name__=='__main__':run(Path(sys.argv[1]),sys.argv[2])
