"""Local assembly metadata; media remains referenced on its original drive."""
import copy
from collections import Counter, deque
from concurrent.futures import ThreadPoolExecutor
from functools import lru_cache
import random
from contextlib import contextmanager
import fcntl
import math
import os
from pathlib import Path
import re
import time
import uuid
from urllib.parse import urlsplit
import clipper
from audio_library import read, interval
from music_beats import cut_times
import photo_moments


STYLE={'font':'sans','color':'#ffffff','opacity':100,'outline':3,'shadow':1,'spacing':0,'line_spacing':100,'width':100,'height':100,'wrap_width':100,'bold':True,'italic':False,'case':'original','glow':False,'soften':False,'echo':False,'invert':False,'outline_color':'#000000','background':False,'background_color':'#000000'}

DRAFT_POOL_LIMIT=2000

HOOK_STYLE=dict(STYLE,font='tiktok',outline=4,shadow=0,wrap_width=118)

import frame_config
EXPORT_FOLDER=frame_config.EXPORT_FOLDER

EXPORT_NAME=re.compile(r'(?:[^/]+ - )?([0-9a-f]{32}|[0-9a-f]{64})-r(\d+)-(\d+)\.(?:mp4|jpg)')

REFRAME_RATIOS={'9:16':(9,16),'3:4':(3,4),'4:5':(4,5),'1:1':(1,1),'16:9':(16,9),'4:3':(4,3),'5:4':(5,4)}

def stretched(draft):
    """StretchTok: the source is squeezed (non-uniformly) to fill the frame or its reframe box."""
    return draft.get('reframe')=='stretch' or draft.get('stretch') is True

def reframe_filter(draft,w,h):
    ratio=REFRAME_RATIOS.get(draft.get('reframe'))
    if ratio:
        x,y=ratio
        fw=min(w,int(h*x/y))//2*2
        fh=min(h,int(w*y/x))//2*2
        # Stretch fills the box exactly: the whole source frame shows, with no crop inside the box.
        if stretched(draft):return f'scale={fw}:{fh},pad={w}:{h}:(ow-iw)/2:(oh-ih)/2:black'
        return f'scale={fw}:{fh}:force_original_aspect_ratio=increase,crop={fw}:{fh},pad={w}:{h}:(ow-iw)/2:(oh-ih)/2:black'
    # Stretchtok: squeeze the whole source frame into the output, no crop and no bars.
    if stretched(draft):return f'scale={w}:{h}'
    cover=draft.get('reframe')!='original' and draft['fit']=='fill'
    if cover:return f'scale={w}:{h}:force_original_aspect_ratio=increase,crop={w}:{h}'
    return f'scale={w}:{h}:force_original_aspect_ratio=decrease:force_divisible_by=2,pad={w}:{h}:(ow-iw)/2:(oh-ih)/2:black'

def photo_box(draft,w,h):
    """Size photo blocks fill: the draft's reframe box (same as clips), else the whole frame."""
    ratio=REFRAME_RATIOS.get(draft.get('reframe'))
    if not ratio:return w,h
    x,y=ratio
    return min(w,int(h*x/y))//2*2,min(h,int(w*y/x))//2*2

def film_bars_filter(draft, height):
    size=round(height*draft.get('film_bars',0)/100)
    return f'drawbox=x=0:y=0:w=iw:h={size}:color=black:t=fill,drawbox=x=0:y=ih-{size}:w=iw:h={size}:color=black:t=fill,' if size else ''

SOLARIZE_MODES=('off','solar','solar_bw','negative','negative_bw')
# Solarize (SOLAR//NEG): a soft gate from 0.35 to 0.65 folds bright values back down; negative is 1-x.
SOLAR_CURVE="st(0,clip((val/255-0.35)/0.3,0,1));val+(255-2*val)*ld(0)*ld(0)*(3-2*ld(0))"

def solarize_filter(draft):
    """Whole-frame solarize or negative, applied to the footage before film bars and captions so hook text stays clean."""
    mode=draft.get('solarize','off')
    if mode=='off':return ''
    curve=SOLAR_CURVE if mode.startswith('solar') else '255-val'
    mono='hue=s=0,' if mode.endswith('_bw') else ''
    return f"{mono}lutrgb=r='{curve}':g='{curve}':b='{curve}',"

def mirror_filter(draft):
    """Flip the picture left-to-right; applied before film bars and captions so text stays readable."""
    return 'hflip,' if draft.get('mirror') else ''

def validate_style(style):
    if not isinstance(style,dict) or set(style)-set(STYLE):raise ValueError('Invalid text style.')
    style={**STYLE,**style}
    if style['font'] not in ('sans','serif','mono','tiktok','elegance','eb_garamond','typewriter','handwriting','neon') or style['case'] not in ('original','lower','upper') or any(not isinstance(style[k],str) or not re.fullmatch(r'#[0-9a-fA-F]{6}',style[k]) for k in ('color','outline_color','background_color')):raise ValueError('Invalid font, case or text color.')
    for key,low,high in [('opacity',0,100),('outline',0,8),('shadow',0,8),('spacing',-3,20),('line_spacing',70,170),('width',60,150),('height',60,150),('wrap_width',50,155)]:numeric(style[key],low,high,key)
    if any(not isinstance(style[k],bool) for k in ('bold','italic','glow','soften','echo','invert','background')):raise ValueError('Invalid text emphasis.')
    return copy.deepcopy(style)

LOOK_KEYS=('hook_style','lyric_style','hook_size','hook_position','lyrics','lyric_size','lyric_position','transition','reframe','fit','format','film_bars','mirror','stretch','clip_audio','solarize')

LOOK_DEFAULTS={'hook_style':HOOK_STYLE,'lyric_style':dict(STYLE,font='tiktok'),'hook_size':60,'hook_position':'middle','lyrics':False,'lyric_size':46,'lyric_position':'lower','transition':'cut','reframe':'original','fit':'fit','format':'portrait','film_bars':0,'mirror':False,'stretch':False,'clip_audio':0,'solarize':'off'}

def check_look(draft):
    """The look checks shared by draft saves and recipes."""
    if draft.get('reframe','original') not in {'original','stretch',*REFRAME_RATIOS}:raise ValueError('Invalid footage crop.')
    if draft.get('transition','cut') not in ('cut','cross','flash'):raise ValueError('Invalid transition.')
    numeric(draft.get('film_bars',0),0,35,'film bars')
    numeric(draft.get('clip_audio',0),0,100,'clip audio')
    if not isinstance(draft.get('mirror',False),bool):raise ValueError('Invalid mirror setting.')
    if not isinstance(draft.get('solarize','off'),str) or draft.get('solarize','off') not in SOLARIZE_MODES:raise ValueError('Invalid solarize setting.')
    if not isinstance(draft.get('stretch',False),bool):raise ValueError('Invalid stretch setting.')
    validate_style(draft['hook_style']);validate_style(draft['lyric_style']);numeric(draft['lyric_size'],18,100,'lyric size')
    if draft['lyric_position'] not in ('upper','middle','lower','hidden'):raise ValueError('Invalid lyric position.')
    numeric(draft['hook_size'],20,100,'hook size')
    if draft['format'] not in ('portrait','landscape') or draft['fit'] not in ('fit','fill') or draft['hook_position'] not in ('upper','middle','lower','hidden') or not isinstance(draft['lyrics'],bool):raise ValueError('Invalid display settings.')

def validate_look(look):
    """A complete, validated look: the draft display fields a recipe applies to every draft it makes."""
    if not isinstance(look,dict) or set(look)-set(LOOK_KEYS):raise ValueError('Invalid look.')
    result={**copy.deepcopy(LOOK_DEFAULTS),**copy.deepcopy(look)}
    if not isinstance(result['hook_style'],dict) or not isinstance(result['lyric_style'],dict):raise ValueError('Invalid text style.')
    result['hook_style']={**HOOK_STYLE,**result['hook_style']};result['lyric_style']={**STYLE,**result['lyric_style']}
    check_look(result)
    return result

def numeric(value,low,high,label):
    if isinstance(value,bool) or not isinstance(value,(int,float)) or not math.isfinite(value) or not low<=value<=high:raise ValueError(f'Invalid {label}.')
    return value


def validate_sequence(items,assets,frames,photo_assets=()):
    if not isinstance(items,list) or not 1<=len(items)<=2000:raise ValueError('Choose 1–2000 cuts.')
    pool={a['id']:a for a in assets};photos={p['id']:p for p in photo_assets};result=[];at=0
    for item in items:
        if not isinstance(item,dict):raise ValueError('Choose a timeline cut.')
        if item.get('type','clip')!='clip':
            block=photo_moments.validate_block(item,photos)
            result.append({**block,'at':at});at+=block['frames'];continue
        asset=pool.get(item.get('clip_id'))
        if not asset:raise ValueError('Choose a clip from this draft’s pool.')
        count=numeric(item.get('frames'),1,108000,'cut frames')
        if count!=int(count):raise ValueError('Cut lengths must be whole frames.')
        start=numeric(item.get('in',0),0,asset['duration'],'clip in point')
        speed=item.get('speed',1)
        # 1× and 2× are the editor's speeds; StretchTok's "slow down to fit" uses 0.5–1×.
        if isinstance(speed,bool) or not isinstance(speed,(int,float)) or not (speed==2 or MIN_SLOW<=speed<=1):
            raise ValueError('Choose 1× or 2× clip speed.')
        span=count/30*speed
        loop=item.get('loop') is True
        # A looping GIF cut repeats the whole clip on its own timing, so it may run longer than the clip.
        if loop and (start!=0 or speed!=1):raise ValueError('A looping GIF cut starts at 0 and plays at 1×.')
        if not loop and start+span>asset['duration']+.0001:
            raise ValueError(f'{speed:g}× needs {span:.3f}s of source footage. Only {asset["duration"]-start:.3f}s remains. Move the in point or choose another clip.')
        result.append({'clip_id':asset['id'],'in':start,'frames':int(count),'at':at,'speed':int(speed) if speed==int(speed) else speed,**({'loop':True} if loop else {})})
        at+=int(count)
    if at!=frames:raise ValueError(f'Cuts cover {at/30:.2f}s; audio requires {frames/30:.2f}s. Adjust cut lengths to cover the whole section.')
    return result


def fill_layout(pool,spans,reuse=False,balance_banks=False):
    """Fill the 'clip' spans of a layout with eligible clips; other spans stay None for photo blocks."""
    clips=[(left,right) for kind,left,right in spans if kind=='clip'];used=set()
    if balance_banks:
        clips.sort(key=lambda span: span[0]-span[1])
    items={}
    bank_usage=Counter();clip_usage=Counter()
    for left,right in clips:
        eligible=(a for a in pool if (reuse or a['id'] not in used) and a['duration']+.0001>=(right-left)/30)
        if balance_banks:
            asset=min(eligible,key=lambda a:(bank_usage[a.get('source_id')],clip_usage[a['id']]),default=None)
        else:
            # With reuse on, every clip stays eligible; take the least-used one so the pool cycles
            # instead of repeating its first clip. min() keeps pool order among ties.
            asset=min(eligible,key=lambda a:clip_usage[a['id']],default=None)
        if asset is None:raise ValueError('Clip pool cannot fill this sequence. Add more eligible clips, change the cut interval, or explicitly allow reuse.')
        items[left]={'clip_id':asset['id'],'in':0,'frames':right-left}
        used.add(asset['id']);clip_usage[asset['id']]+=1
        if balance_banks:
            bank_usage[asset.get('source_id')]+=1
    return [items.get(left) for _,left,_ in spans]


def beat_times(audio):
    """Every single beat in the section (seconds from its start), or None without a beat grid."""
    grid=audio.get('beat_grid');section=audio.get('section') or {}
    if not grid or 'start' not in section:return None
    return cut_times({**grid,'cut_beats':1},section['start'],section['end'])


def build_sequence(pool,frames,times,reuse=False,balance_banks=False,photo_assets=(),sets=None,bpm=None,beats=None):
    """Clip-only sequence as before, or alternating clips and photo blocks when the draft has photos."""
    if not photo_assets:return sequence(pool,frames,times,reuse,balance_banks=balance_banks)
    sets=sets or photo_moments.pick_sets(photo_assets,Counter(),random)
    spans=photo_moments.layout(frames,times,random,beats)
    items=fill_layout(pool,spans,reuse,balance_banks);flashes=0
    for index,(kind,left,right) in enumerate(spans):
        if kind!='clip':
            items[index]=photo_moments.fill_photo_block(kind,left,right,sets,flashes,bpm,random);flashes+=kind=='flash'
    return validate_sequence(items,pool,frames,photo_assets)


def regenerate(draft):
    # A StretchTok draft's original sequence is its single take, not a beat-cut fill.
    if draft.get('original_sequence'):return validate_sequence(draft['original_sequence'],draft['assets'],draft['frames'],draft.get('photo_assets',[]))
    return build_sequence(draft['assets'],draft['frames'],draft['cut_times'],draft['reuse'],False,
                          draft.get('photo_assets',[]),draft.get('photo_sets'),draft.get('photo_bpm'),
                          beat_times(draft.get('audio',{})) if draft.get('photo_bpm') else None)


def sequence(pool,frames,times,reuse=False,*,balance_banks=False):
    points=sorted({0,frames,*[max(0,min(frames,round(t*30))) for t in times]})
    spans=[('clip',left,right) for left,right in zip(points,points[1:])]
    return validate_sequence(fill_layout(pool,spans,reuse,balance_banks),pool,frames)


class Store:
    def __init__(self,root):self.root=Path(root);self.root.mkdir(parents=True,exist_ok=True)
    @contextmanager
    def locked(self):
        with (self.root/'.metadata.lock').open('a') as lock:
            fcntl.flock(lock,fcntl.LOCK_EX)
            try:yield
            finally:fcntl.flock(lock,fcntl.LOCK_UN)
    def folder(self,key):
        if not isinstance(key,str) or not re.fullmatch(r'[0-9a-f]{32}',key):raise ValueError('Invalid draft.')
        return self.root/key
    def detail(self,key):
        result=read(self.folder(key)/'draft.json')
        if result is None:raise ValueError('Draft unavailable.')
        result['hook_style']={**HOOK_STYLE,**result.get('hook_style',{})}
        result['lyric_style']={**STYLE,**result.get('lyric_style',{})}
        result.setdefault('lyric_size',46);result.setdefault('lyric_position','lower')
        result.setdefault('transition','cut')
        result.setdefault('photo_assets',[]);result.setdefault('photo_sets',[])
        for cut in result['sequence']:
            if cut.get('type','clip')=='clip':cut.setdefault('speed',1)
        return result
    def created(self,draft):
        """When the draft was made: saved since this field existed, otherwise its folder's creation time."""
        if isinstance(draft.get('created'),(int,float)):return draft['created']
        try:return os.stat(self.folder(draft['id'])).st_birthtime
        except (OSError,AttributeError,ValueError):return draft.get('updated')
    def all(self):return sorted([read(p) for p in self.root.glob('*/draft.json')],key=lambda d:d['updated'],reverse=True)
    def create(self,data):
        data=copy.deepcopy(data);now=time.time();data.update(id=uuid.uuid4().hex,revision=1,created=now,updated=now)
        data.setdefault('hook_style',dict(HOOK_STYLE));data.setdefault('lyric_style',dict(STYLE,font='tiktok'));data.setdefault('lyric_size',46);data.setdefault('lyric_position','lower');data.setdefault('format','portrait');data.setdefault('reframe','original');data.setdefault('fit','fit');data.setdefault('hook','');data.setdefault('hook_size',60);data.setdefault('hook_position','middle');data.setdefault('hook_end',data['frames']/30);data.setdefault('lyrics',False)
        data.setdefault('transition','cut')
        data.setdefault('photo_assets',[]);data.setdefault('photo_sets',[])
        if data.get('mode')=='image':
            import single_shot;single_shot.check_image(data)
        else:data['sequence']=validate_sequence(data['sequence'],data['assets'],data['frames'],data['photo_assets'])
        folder=self.folder(data['id']);folder.mkdir();clipper.save(folder/'draft.json',data);return data
    def update(self,key,revision,changes,assets=None,track_reroll=False,photo_assets=None):
        allowed={'title','sequence','hook','hook_size','hook_position','hook_end','lyrics','format','fit','hook_style','lyric_style','lyric_size','lyric_position','reframe','transition','film_bars','mirror','stretch','clip_audio','image_fit','solarize'}
        if not isinstance(changes,dict) or set(changes)-allowed:raise ValueError('Unsupported draft edit.')
        with self.locked():
            draft=self.detail(key)
            if draft['revision']!=revision:raise ValueError('Draft changed in another window. Your edits are kept here; reopen the draft before retrying.')
            if track_reroll:
                history=Counter(draft.get('clip_history',{}))
                history.update(c['clip_id'] for c,new in zip(draft['sequence'],changes['sequence']) if 'clip_id' in c and c['clip_id']!=new.get('clip_id'))
                draft['clip_history']=dict(history)
            draft.update(copy.deepcopy(changes))
            if assets is not None:draft['assets']=copy.deepcopy(assets)
            if photo_assets is not None:draft['photo_assets']=copy.deepcopy(photo_assets)
            if not isinstance(draft['title'],str) or not 1<=len(draft['title'].strip())<=160:raise ValueError('Give the draft a title (1–160 characters).')
            if not isinstance(draft['hook'],str) or len(draft['hook'])>500:raise ValueError('Hook must be at most 500 characters.')
            check_look(draft);numeric(draft['hook_end'],0,draft['frames']/30,'hook end')
            if draft.get('mode')=='image':
                import single_shot;single_shot.check_image(draft)
            elif 'image_fit' in changes:raise ValueError('Unsupported draft edit.')
            else:draft['sequence']=validate_sequence(draft['sequence'],draft['assets'],draft['frames'],draft['photo_assets'])
            draft.update(revision=revision+1,updated=time.time());clipper.save(self.folder(key)/'draft.json',draft);return draft
    def move(self,key,aesthetic):
        aesthetic=aesthetic.strip() if isinstance(aesthetic,str) else ''
        if not 1<=len(aesthetic)<=80 or not aesthetic.isprintable():
            raise ValueError('Choose an aesthetic with a name between 1 and 80 characters.')
        with self.locked():
            draft=self.detail(key)
            # Grouping metadata does not change the video revision.
            draft['aesthetic']=aesthetic
            clipper.save(self.folder(key)/'draft.json',draft)
        return {'id':key,'aesthetic':aesthetic}

    def hooks(self):return read(self.root/'hooks.json',[])
    def save_hook(self,data):
        text=data.get('text','').strip();url=data.get('url','').strip()
        if not 1<=len(text)<=500:raise ValueError('Hook must contain 1–500 characters.')
        if url and (urlsplit(url).scheme!='https' or not urlsplit(url).hostname):raise ValueError('Source must be an HTTPS post URL.')
        result={k:str(data.get(k,''))[:1000] for k in ('account','url','observed','post_date','tags','observation_source')}
        result.update(id=uuid.uuid4().hex,text=text,status='untested adaptation',saved_at=time.time())
        with self.locked():hooks=self.hooks();hooks.append(result);clipper.save(self.root/'hooks.json',hooks)
        return result
    def job(self,key):
        job=read(self.folder(key)/'job.json',{})
        if job.get('phase') in ('running','queued'):
            try:__import__('os').kill(job['pid'],0)
            except (ProcessLookupError,KeyError):job.update(phase='error',message='Render stopped unexpectedly. Retry when ready.')
        return job
    def _preview_files(self):
        for draft in self.all():
            folder=self.folder(draft['id'])
            path=folder/'preview.mp4'
            if not folder.is_symlink() and not path.is_symlink() and path.is_file():
                active=self.job(draft['id']).get('phase') in ('running','queued')
                yield path,active

    def export_folders(self):
        return (EXPORT_FOLDER, self.root / 'exports', Path.home() / 'Downloads' / 'Frame Exports')

    def export_path(self, name):
        if not isinstance(name, str) or not EXPORT_NAME.fullmatch(name):
            raise ValueError('Choose a listed Frame export.')
        for folder in self.export_folders():
            path = folder / name
            if not folder.is_symlink() and not path.is_symlink() and path.is_file():
                return path
        raise ValueError('Export no longer available. Refresh assembly storage.')

    def export_index(self):
        drafts={draft['id']:draft for draft in self.all()}
        latest={}
        for key in drafts:
            folder=self.folder(key)
            if not folder.is_symlink():
                export=read(folder/'export.json',{})
                if export.get('file'):
                    latest[key]=Path(export['file']).name
        exports=[]
        seen=set()
        for destination in self.export_folders():
            if destination.is_symlink():
                continue
            for path in [*destination.glob('*.mp4'),*destination.glob('*.jpg')]:
                match=EXPORT_NAME.fullmatch(path.name)
                if not match or path.name in seen or path.is_symlink() or not path.is_file():
                    continue
                try:
                    bytes_on_disk=path.stat().st_size
                except FileNotFoundError:
                    continue
                seen.add(path.name)
                key,revision,created=match.groups()
                exports.append({'name':path.name,'title':drafts[key]['title'] if key in drafts else 'Unlinked export',
                                'revision':int(revision),'created':int(created),'bytes':bytes_on_disk,
                                'latest':latest.get(key)==path.name,
                                'busy':key in drafts and self.job(key).get('phase') in ('running','queued')})
        return sorted(exports,key=lambda export:export['created'],reverse=True)

    def storage(self):
        with self.locked():
            previews=list(self._preview_files())
            return {'preview_bytes':sum(path.stat().st_size for path,active in previews if not active),
                    'preview_count':sum(not active for _,active in previews),
                    'active_previews':sum(active for _,active in previews),
                    'exports':self.export_index()}

    def clear_previews(self):
        with self.locked():
            size=count=0
            for path,active in self._preview_files():
                if active:
                    continue
                size+=path.stat().st_size
                path.unlink()
                path.with_suffix('.json').unlink(missing_ok=True)
                count+=1
        return {'files':count,'bytes':size}

    def cache(self,key):
        with self.locked():
            if self.job(key).get('phase') in ('running','queued'):raise ValueError('Cancel the render before clearing its preview.')
            (self.folder(key)/'preview.mp4').unlink(missing_ok=True);(self.folder(key)/'preview.json').unlink(missing_ok=True)
        return {'ok':True}


def sample_draft_pool(ids,bank):
    by_source={}
    for key in ids:
        clip=bank[key]
        by_source.setdefault(clip.get('source_id') or clip.get('source_name'),[]).append(key)
    groups=list(by_source.values())
    random.shuffle(groups)
    for group in groups:
        random.shuffle(group)
    active=deque(groups)
    sampled=[]
    while len(sampled)<DRAFT_POOL_LIMIT:
        group=active.popleft()
        sampled.append(group.pop())
        if group:
            active.append(group)
    return sampled


def song_snapshot(studio,song_id,section_id=None,start=None,end=None):
    """The audio a draft uses: a saved section, or a custom start/end of the song."""
    song=studio.audio_store.detail(song_id);studio.audio_store.media(song['id'])
    if section_id:
        snapshot=studio.audio_store.snapshot(song['id'],section_id)
    else:
        start,end=interval(start,end,song['duration'])
        snapshot={'song_id':song['id'],'song_title':song['title'],'tiktok_sound_url':song.get('tiktok_sound_url',''),'song_revision':song['revision'],'source':song['source'],'section':{'name':'Custom section','start':start,'end':end},'duration':end-start,'beat_grid':song.get('beat_grid'),'words':[{**w,'start':max(w['start'],start)-start,'end':min(w['end'],end)-start} for w in song['words'] if w['end']>start and w['start']<end]}
    if not 1<=round(snapshot['duration']*30)<=108000:raise ValueError('Choose a section between one frame and one hour.')
    return snapshot


def run_pool(studio,ids,photo_ids,kind=None):
    """Inspect the chosen clips and photos once; every draft of a run shares this pool and its usage counts.

    kind='gif' keeps only GIF clips (GIFTok); otherwise GIF clips are left out so normal batches never pick them."""
    if not isinstance(ids,list) or not ids or any(not isinstance(key,str) for key in ids) or len(set(ids))!=len(ids):
        raise ValueError('Choose unique saved clips.')
    rows=studio.bank(include_paths=True) if hasattr(studio,'bank_clip') and hasattr(studio,'exported_clips') else studio.bank()
    bank={c['id']:c for c in rows}
    if any(key not in bank for key in ids):
        raise ValueError('A selected clip is no longer in the bank. Refresh clips.')
    if kind=='gif':
        ids=[key for key in ids if bank[key].get('kind')=='gif']
        if not ids:raise ValueError('Choose GIF clips for a GIFTok.')
    else:
        ids=[key for key in ids if bank[key].get('kind','clip')!='gif'] or ids
        if all(bank[key].get('kind')=='gif' for key in ids):raise ValueError('Only GIF clips were chosen. Use GIFTok for those.')
    overflow=len(ids)>DRAFT_POOL_LIMIT
    if overflow:
        ids=sample_draft_pool(ids,bank)
    with ThreadPoolExecutor(max_workers=4) as workers:
        assets=list(workers.map(lambda key:asset_snapshot(studio,key,bank),ids))
    photo_ids=photo_ids or []
    if not isinstance(photo_ids,list) or any(not isinstance(key,str) for key in photo_ids) or len(set(photo_ids))!=len(photo_ids) or len(photo_ids)>5000:
        raise ValueError('Choose unique saved photos.')
    photo_assets,photo_skipped=studio.photo_store.snapshots(photo_ids) if photo_ids else ([],0)
    if photo_ids and not photo_assets:raise ValueError('None of the chosen photos are available. Reconnect the drive or re-import the photo bank.')
    return {'assets':assets,'overflow':overflow,'photo_assets':photo_assets,'photo_skipped':photo_skipped,'usage':Counter(),'photo_usage':Counter()}


def build_variant(studio,pool,snapshot,*,hook,title,aesthetic,use_beats,interval,reuse,look=None,recipe_id=None):
    """Build and save one draft from a run pool, balancing clip and photo use across the run."""
    frames=round(snapshot['duration']*30)
    grid=snapshot.get('beat_grid')
    if use_beats and grid:times=cut_times(grid,snapshot['section']['start'],snapshot['section']['end'])
    else:
        step=numeric(interval,.1,120,'cut interval');times=[i*step for i in range(1,math.ceil(frames/30/step))]
    bpm=grid['bpm'] if use_beats and grid else None
    assets,usage,photo_usage=pool['assets'],pool['usage'],pool['photo_usage']
    order=assets[:];random.shuffle(order);order.sort(key=lambda a:usage[a['id']])
    extra={};sets=None
    if pool['photo_assets']:
        sets=photo_moments.pick_sets(pool['photo_assets'],photo_usage,random);photo_usage.update(sets[0]+sets[1])
        # A draft keeps only the photos its two sets use, so drafts stay small with large banks.
        used=set(sets[0]+sets[1]);variant_photos=[p for p in pool['photo_assets'] if p['id'] in used]
        extra={'photo_assets':variant_photos,'photo_sets':sets,'photo_bpm':bpm,'photo_skipped':pool['photo_skipped']}
    cuts=build_sequence(order,frames,times,reuse,pool['overflow'],extra.get('photo_assets',()),sets,bpm,beat_times(snapshot) if bpm else None)
    usage.update(c['clip_id'] for c in cuts if 'clip_id' in c)
    variant={**(validate_look(look) if look is not None else {}),'title':title,'aesthetic':aesthetic,'audio':snapshot,'frames':frames,'assets':assets,'sequence':cuts,'cut_times':times,'reuse':reuse,'hook':hook,**extra}
    if recipe_id is not None:variant['recipe_id']=recipe_id
    return studio.assembly_store.create(variant)


MIN_SLOW=.5
SHORT_CLIP=('trim','slow','loop')
STRETCH_ASPECTS=('9:16','3:4','4:5','1:1')


def trim_snapshot(snapshot,seconds):
    """The same song section, ended early so it lasts `seconds`; lyric words past the end are dropped."""
    section=dict(snapshot['section'],end=snapshot['section']['start']+seconds)
    words=[{**w,'end':min(w['end'],seconds)} for w in snapshot.get('words',[]) if w['start']<seconds]
    return {**snapshot,'section':section,'duration':seconds,'words':words}


def single_take(asset,start,snapshot,short_clip='trim'):
    """StretchTok's one uninterrupted take of `asset` from `start` under the song section.

    When the footage after `start` is shorter than the section, `short_clip` decides: 'trim' ends the song with the
    clip, 'slow' plays the clip slower (down to 0.5×, then trims), 'loop' restarts it from `start`.
    Returns (sequence, snapshot); the snapshot is shortened when the audio is trimmed."""
    if short_clip not in SHORT_CLIP:raise ValueError('Choose trim, slow down or loop for short clips.')
    start=numeric(start,0,asset['duration'],'clip start')
    available=asset['duration']-start;frames=round(snapshot['duration']*30)
    take=lambda count,speed=1:{'clip_id':asset['id'],'in':start,'frames':count,'speed':speed}
    if available+.0001>=frames/30:return [take(frames)],snapshot
    usable=math.floor(available*30+1e-6)
    if usable<30:raise ValueError(f'Only {available:.2f}s of “{asset.get("title","this clip")}” remains after its start. Choose an earlier start or a longer clip.')
    if short_clip=='loop':
        cuts=[take(min(usable,left)) for left in range(frames,0,-usable)]
        if len(cuts)>2000:raise ValueError('This clip is too short to loop under the whole section.')
        return cuts,snapshot
    if short_clip=='slow':
        speed=math.floor(available/(frames/30)*10000)/10000
        if speed>=MIN_SLOW:return [take(frames,speed)],snapshot
        frames=math.floor(available/MIN_SLOW*30+1e-6)
        return [take(frames,MIN_SLOW)],trim_snapshot(snapshot,frames/30)
    return [take(usable)],trim_snapshot(snapshot,usable/30)


def stretch_start(asset,seconds,rng=random):
    """A random start that leaves `seconds` of footage, so long sources give a different range each draft."""
    room=asset['duration']-seconds
    return math.floor(rng.uniform(0,room)*1000)/1000 if room>0 else 0


def stretch_look(look,aspect=None):
    """A StretchTok look: always stretched, into the chosen aspect box (9:16 fills the whole frame)."""
    look=dict(look or {})
    if aspect is not None:
        if aspect not in STRETCH_ASPECTS:raise ValueError('Choose 9:16, 3:4, 4:5 or 1:1.')
        look['reframe']=aspect
    elif look.get('reframe') in (None,'original','stretch'):look['reframe']='9:16'
    return validate_look({**look,'stretch':True,'format':'portrait'})


def build_stretchtok(studio,pool,snapshot,*,hook,title,aesthetic,short_clip,look=None,aspect=None,clip_id=None,start=None,rng=random,recipe_id=None):
    """One StretchTok draft: one clip (the given one, else the run's least-used), one take, no beat cuts."""
    assets,usage=pool['assets'],pool['usage'];need=round(snapshot['duration']*30)/30
    if clip_id is not None:
        asset=next((a for a in assets if a['id']==clip_id),None)
        if asset is None:raise ValueError('Choose a clip for this StretchTok.')
    else:
        order=assets[:];rng.shuffle(order)
        # Clips that cover the whole section first, then the least used, so a batch rotates through the banks.
        asset=min(order,key=lambda a:(a['duration']+.0001<need,usage[a['id']]))
    if start is None:start=stretch_start(asset,need,rng)
    cuts,audio=single_take(asset,start,snapshot,short_clip)
    usage[asset['id']]+=1
    frames=sum(c['frames'] for c in cuts)
    variant={**stretch_look(look,aspect),'title':title,'aesthetic':aesthetic,'audio':audio,'frames':frames,'assets':[asset],
             'sequence':cuts,'original_sequence':copy.deepcopy(cuts),'cut_times':[],'reuse':True,'hook':hook,
             'mode':'stretchtok','short_clip':short_clip}
    if recipe_id is not None:variant['recipe_id']=recipe_id
    return studio.assembly_store.create(variant)


def create_draft(studio,data,batch=False):
    if data.get('mode')=='image':
        import single_shot
        category=str(data.get('aesthetic') or 'Uncategorized').strip()[:80] or 'Uncategorized'
        if batch:
            count=data.get('count',1)
            if type(count) is not int or not 1<=count<=10:raise ValueError('Choose 1–10 drafts.')
            hooks=data.get('hooks',[]) if count>1 else [data.get('hook','')]
            if not isinstance(hooks,list) or len(hooks)!=count:raise ValueError('Choose enough distinct hooks for the batch.')
        else:hooks=[data.get('hook','')]
        photos=[data['photo_id']] if data.get('photo_id') else data.get('photos')
        drafts=single_shot.build_image_drafts(studio,photos,hooks,title=str(data.get('title') or f'{category} · image')[:150],aesthetic=category,image_fit=data.get('image_fit','blur'))
        return drafts if batch else drafts[0]
    snapshot=song_snapshot(studio,data['song_id'],data.get('section_id'),data.get('start'),data.get('end'))
    count=data.get('count',1) if batch else 1
    if type(count) is not int or not 1<=count<=10:raise ValueError('Choose 1–10 drafts.')
    hooks=data.get('hooks',[]) if count>1 else [data.get('hook','')]
    if not isinstance(hooks,list) or len(hooks)!=count or any(not isinstance(h,str) or len(h)>500 or (count>1 and not h.strip()) for h in hooks) or (count>1 and len({h.strip().casefold() for h in hooks})!=count):raise ValueError('Choose enough distinct hooks for the batch.')
    category=str(data.get('aesthetic') or 'Uncategorized').strip()[:80] or 'Uncategorized'
    title=str(data.get('title') or f"{category} · {snapshot['song_title']}")[:150]
    if data.get('mode')=='giftok':
        import single_shot
        clip_id=data.get('clip_id')
        pool=run_pool(studio,[clip_id] if clip_id else data.get('clips',[]),[],kind='gif')
        drafts=single_shot.build_giftok_drafts(studio,pool,snapshot,hooks,title=title,aesthetic=category,aspect=data.get('aspect','9:16'),clip_id=clip_id)
        return drafts if batch else drafts[0]
    if data.get('mode','montage')=='stretchtok':
        clip_id=data.get('clip_id')
        pool=run_pool(studio,[clip_id] if clip_id else data.get('clips',[]),[])
        start=data.get('clip_start') if clip_id else None
        drafts=[build_stretchtok(studio,pool,snapshot,hook=hook,title=title+(f' · {i:02}' if count>1 else ''),aesthetic=category,
                                 short_clip=data.get('short_clip','trim'),aspect=data.get('aspect','9:16'),clip_id=clip_id,
                                 start=start) for i,hook in enumerate(hooks,1)]
        return drafts if batch else drafts[0]
    if data.get('mode','montage')!='montage':raise ValueError('Choose montage, StretchTok, GIFTok or image.')
    pool=run_pool(studio,data.get('clips',[]),data.get('photos') or [])
    drafts=[build_variant(studio,pool,snapshot,hook=hook,title=title+(f' · {i:02}' if count>1 else ''),aesthetic=category,use_beats=data.get('use_beats',True),interval=data.get('interval',2),reuse=data.get('reuse') is True) for i,hook in enumerate(hooks,1)]
    return drafts if batch else drafts[0]


@lru_cache(maxsize=4096)
def _source_duration(path,bytes_,mtime_ns):
    probe=clipper.probe(path)
    video=next((s for s in probe['streams'] if s['codec_type']=='video'),None)
    if video is None:raise ValueError('Selected clip has no video.')
    return min(float(probe['format']['duration']),float(video.get('duration',probe['format']['duration'])))


def asset_snapshot(studio,key,bank=None):
    if bank is None:bank={c['id']:c for c in studio.bank()}
    if key not in bank:raise ValueError('Clip is no longer in the bank. Refresh clips.')
    path=bank[key].get('_path') or studio.bank_clip(key);identity=clipper.signature(path)
    duration=_source_duration(path,identity['bytes'],identity['mtime_ns'])
    if clipper.signature(path)!=identity:raise ValueError('Clip changed during inspection. Retry.')
    return {'id':key,'title':bank[key]['title'],'source_name':bank[key]['source_name'],'source_id':bank[key].get('source_id'),'source':identity,'duration':duration}


def replace_clip(studio,data):
    store=studio.assembly_store;draft=store.detail(data['id'])
    if draft['revision']!=data.get('revision'):raise ValueError('Draft changed in another window. Save or reload before replacing a clip.')
    index=data.get('index')
    if isinstance(index,bool) or not isinstance(index,int) or not 0<=index<len(draft['sequence']):raise ValueError('Choose a timeline cut.')
    asset=asset_snapshot(studio,data.get('clip_id'));assets=[a for a in draft['assets'] if a['id']!=asset['id']]+[asset]
    cuts=copy.deepcopy(draft['sequence']);cuts[index].update(clip_id=asset['id'],**{'in':data.get('in',0)})
    return store.update(draft['id'],data['revision'],{'sequence':cuts},assets=assets)


NEW_TAKE_SHIFT=2  # a new section of the same clip starts at least this many seconds from the current one


def new_section(asset,cut,rng=random):
    """A different start in the same clip for the same length, or None when the clip has no room for one."""
    span=cut['frames']/30*cut.get('speed',1);room=asset['duration']-span;current=cut.get('in',0)
    if room<NEW_TAKE_SHIFT-.0001:return None
    ranges=[(lo,hi) for lo,hi in ((0,current-NEW_TAKE_SHIFT),(current+NEW_TAKE_SHIFT,room)) if hi>=lo-1e-9]
    if not ranges:return None
    pick=rng.uniform(0,sum(hi-lo for lo,hi in ranges))
    for lo,hi in ranges:
        if pick<=hi-lo:return round(max(0,min(room,lo+pick)),3)
        pick-=hi-lo
    return round(ranges[-1][1],3)


def reroll(draft,indices,rng=random):
    return reroll_with_assets(draft,indices,rng=rng)[0]


def reroll_with_assets(draft,indices,extra=(),snapshot=None,rng=random):
    """New takes for the selected cuts. In order: another clip already in the draft or (via `snapshot`) one from
    the draft's bank or collection (`extra`, rows with id and duration), unseen clips first; then a new section
    of the same clip; only then an error. Returns (sequence, assets)."""
    if not isinstance(indices,list) or not indices or any(isinstance(i,bool) or not isinstance(i,int) or not 0<=i<len(draft['sequence']) for i in indices):raise ValueError('Select at least one timeline cut.')
    cuts=copy.deepcopy(draft['sequence']);photo_indices={i for i in indices if cuts[i].get('type','clip')!='clip'};indices=set(indices)-photo_indices
    assets=copy.deepcopy(draft['assets']);known={a['id'] for a in assets}
    original={c['clip_id'] for c in cuts if 'clip_id' in c};used={c['clip_id'] for i,c in enumerate(cuts) if i not in indices and 'clip_id' in c}
    pool=assets[:]+[dict(row,_bank=True) for row in extra if row.get('id') not in known and isinstance(row.get('duration'),(int,float))]
    rng.shuffle(pool);history=draft.get('clip_history',{})
    rank=lambda a:(a['id'] in used,a['id'] in original,history.get(a['id'],0))
    rejected=set()
    for index in sorted(indices,key=lambda i:(-cuts[i]['frames']*cuts[i].get('speed',1),i)):
        cut=cuts[index];span=cut['frames']/30*cut.get('speed',1);asset=None
        for candidate in sorted(pool,key=rank):
            if candidate['id']==cut['clip_id'] or candidate['id'] in rejected or (not draft.get('reuse') and candidate['id'] in used):continue
            if candidate['duration']+.0001<span:continue
            if candidate.get('_bank'):
                if snapshot is None:continue
                try:real=snapshot(candidate['id'])
                except (ValueError,OSError):rejected.add(candidate['id']);continue
                if real['duration']+.0001<span:rejected.add(candidate['id']);continue
                pool=[real if p['id']==real['id'] else p for p in pool];assets.append(real);candidate=real
            asset=candidate;break
        if asset is not None:
            start=stretch_start(asset,span,rng) if draft.get('mode')=='stretchtok' else 0
            cut.update(clip_id=asset['id'],**{'in':start});used.add(asset['id']);continue
        current=next((a for a in assets if a['id']==cut['clip_id']),None)
        start=new_section(current,cut,rng) if current else None
        if start is None:
            name=(current or {}).get('title') or 'this clip'
            raise ValueError(f'No other take fits: “{name}” has no room for a different {span:.1f}s section and nothing else in its pool is long enough. Add longer clips to its collection or shorten the cut.')
        cut['in']=start;used.add(cut['clip_id'])
    photo_ids=[p['id'] for p in draft.get('photo_assets',[])]
    for index in sorted(photo_indices):
        cuts[index]['photos']=photo_moments.reroll_photos(cuts[index],draft.get('photo_sets') or [],photo_ids,rng)
    return validate_sequence(cuts,assets,draft['frames'],draft.get('photo_assets',[])),assets


def reroll_pool(studio,draft):
    """Bank rows a New take may pull in: the recipe's banks and collections, else the draft's own source videos."""
    bank=studio.bank();rows=[]
    if draft.get('recipe_id'):
        import recipes
        try:recipe=studio.recipe_store.get(draft['recipe_id'])
        except (ValueError,KeyError):recipe=None
        if recipe:
            ids,_=recipes.resolve_clip_ids(recipe,bank,studio.collections());chosen=set(ids)
            rows=[r for r in bank if r['id'] in chosen]
    if not rows:
        sources={a.get('source_id') for a in draft['assets'] if a.get('source_id')}
        rows=[r for r in bank if r.get('source_id') in sources]
    kind=draft.get('mode')
    rows=[r for r in rows if (r.get('kind')=='gif')==(kind=='giftok')]
    return [{'id':r['id'],'duration':r['duration']} for r in rows],{r['id']:r for r in bank}


def reroll_draft(studio,data,rng=random):
    store=studio.assembly_store;draft=store.detail(data['id'])
    if draft['revision']!=data.get('revision'):raise ValueError('Draft changed in another window. Your edits are kept here; reopen the draft before retrying.')
    extra,bank=reroll_pool(studio,draft) if any(draft['sequence'][i].get('type','clip')=='clip' for i in (data.get('indices') or []) if isinstance(i,int) and 0<=i<len(draft['sequence'])) else ([],{})
    sequence,assets=reroll_with_assets(draft,data.get('indices'),extra=extra,snapshot=lambda key:asset_snapshot(studio,key,bank),rng=rng)
    return store.update(draft['id'],data['revision'],{'sequence':sequence},assets=assets,track_reroll=True)


def convert(draft,index,to,rng=random):
    """Turn one timeline block into a clip, flash or stack of the same length."""
    if to not in ('clip','flash','stack'):raise ValueError('Choose clip, flash or stack.')
    if isinstance(index,bool) or not isinstance(index,int) or not 0<=index<len(draft['sequence']):raise ValueError('Choose a timeline cut.')
    cuts=copy.deepcopy(draft['sequence']);frames=cuts[index]['frames'];photo_assets=draft.get('photo_assets',[])
    if cuts[index].get('type','clip')!=to:
        if to=='clip':
            used={c['clip_id'] for i,c in enumerate(cuts) if i!=index and 'clip_id' in c}
            neighbours={cuts[j].get('clip_id') for j in (index-1,index+1) if 0<=j<len(cuts)}
            pool=[a for a in draft['assets'] if a['duration']+.0001>=frames/30]
            if not pool:raise ValueError("No clip in this draft's pool is long enough. Shorten the block or add clips.")
            rng.shuffle(pool);pool.sort(key=lambda a:(a['id'] in neighbours,a['id'] in used))
            cuts[index]={'clip_id':pool[0]['id'],'in':0,'frames':frames,'speed':1}
        else:
            if not photo_assets:raise ValueError('Add photo banks to this draft to make photo blocks.')
            sets=draft.get('photo_sets') or photo_moments.pick_sets(photo_assets,Counter(),rng)
            flashes=sum(c.get('type')=='flash' for c in cuts[:index])
            cuts[index]=photo_moments.fill_photo_block(to,0,frames,sets,flashes,draft.get('photo_bpm'),rng)
    return validate_sequence(cuts,draft['assets'],draft['frames'],photo_assets)
