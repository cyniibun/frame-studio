"""Referenced local songs, editable word timings and immutable section handoffs."""
from contextlib import contextmanager
import copy
import fcntl
import hashlib
import json
import math
from pathlib import Path
import re
import uuid
import clipper

PREVIEW_EXTENSIONS={'.aiff','.aif','.ogg','.opus'}
EXTENSIONS={'.mp3','.wav','.m4a','.aac','.flac','.aiff','.aif','.ogg','.opus'}


def read(path, default=None):
    return json.loads(path.read_text()) if path.is_file() else default


def interval(start,end,duration):
    if any(isinstance(x,bool) or not isinstance(x,(int,float)) or not math.isfinite(x) for x in (start,end)) or not 0 <= start < end <= duration + .001:
        raise ValueError('Times must satisfy 0 ≤ start < end ≤ song duration.')
    return round(start,6),round(min(end,duration),6)


def text(value,label,limit=200):
    if not isinstance(value,str) or not 1 <= len(value.strip()) <= limit:
        raise ValueError(f'{label} must contain 1–{limit} characters.')
    return value.strip()


def validate_items(items,duration,kind):
    if not isinstance(items,list) or len(items)>30000:
        raise ValueError('Too many timeline items.')
    result=[];seen=set();previous=0
    for item in items:
        if not isinstance(item,dict):raise ValueError('Invalid timeline item.')
        start,end=interval(item.get('start'),item.get('end'),duration)
        key=item.get('id') or uuid.uuid4().hex
        if not isinstance(key,str) or not re.fullmatch(r'[A-Za-z0-9_-]{1,64}',key) or key in seen:
            raise ValueError('Timeline item IDs must be unique.')
        seen.add(key)
        out={'id':key,'start':start,'end':end}
        if kind=='sections':out['name']=text(item.get('name'),'Section name',80)
        else:
            if start < previous-.000001:raise ValueError('Words must be ordered without overlapping. Adjust their timings first.')
            previous=end
            line=item.get('line',0)
            if isinstance(line,bool) or not isinstance(line,int) or not 0<=line<=100000:raise ValueError('Invalid lyric line.')
            out.update(text=text(item.get('text'),'Word or lyric line',500),line=line,
                       timing=item.get('timing','manual'))
            if out['timing'] not in ('manual','automatic','estimated','imported-line'):raise ValueError('Invalid timing source.')
        result.append(out)
    return result


class AudioLibrary:
    def __init__(self,root):self.root=Path(root)
    def folder(self,key):
        if not isinstance(key,str) or not re.fullmatch('[a-f0-9]{24}',key):raise ValueError('Unknown song.')
        return self.root/key
    @contextmanager
    def locked(self):
        self.root.mkdir(parents=True,exist_ok=True)
        with (self.root/'.audio.lock').open('a') as lock:
            fcntl.flock(lock,fcntl.LOCK_EX)
            yield
    def record(self,key):
        song=read(self.folder(key)/'song.json')
        if song is None:raise ValueError('Song not found.')
        return song
    def detail(self,key):
        song=self.record(key);path=Path(song['source']['path'])
        song['availability']='missing' if not path.is_file() else 'available' if clipper.signature(path)==song['source'] else 'changed'
        song['playback_ready']=path.suffix.lower() not in PREVIEW_EXTENSIONS or (self.folder(key)/'playback.m4a').is_file()
        song['rhythm']=read(self.folder(key)/'rhythm.json')
        song['candidate']=read(self.folder(key)/'automatic.json')
        song['peaks']=read(self.folder(key)/'peaks.json',[])
        song['job']=read(self.folder(key)/'job.json',{'phase':'idle'})
        if song['job'].get('phase') in ('waiting','running') and song['job'].get('pid'):
            import os
            try:os.kill(song['job']['pid'],0)
            except ProcessLookupError:song['job']={'phase':'error','message':'Audio worker stopped. Start the task again.'}
        return song
    def all(self):
        return [self.detail(p.parent.name) for p in sorted(self.root.glob('*/song.json'))]
    def media(self,key):
        song=self.detail(key)
        if song['availability']!='available':raise ValueError('Song is missing or changed. Restore the original file before using its timings.')
        return Path(song['source']['path'])
    def playback(self,key):
        source=self.media(key)
        if source.suffix.lower() not in PREVIEW_EXTENSIONS:return source
        preview=self.folder(key)/'playback.m4a'
        if preview.is_symlink() or not preview.is_file():raise ValueError('Playback preview is not ready. Build the waveform to create it after clipping finishes.')
        return preview
    def add(self,path,tiktok=None):
        path=Path(path).expanduser().resolve(strict=True)
        if path.suffix.lower() not in EXTENSIONS or not path.is_file():raise ValueError('Choose a supported audio file.')
        key=hashlib.sha256(str(path).encode()).hexdigest()[:24]
        with self.locked():
            if (self.folder(key)/'song.json').exists():
                self.media(key);return self.detail(key)
            info=clipper.probe(path)
            if not any(s.get('codec_type')=='audio' for s in info.get('streams',[])):raise ValueError('File has no audio stream.')
            duration=float(info['format']['duration'])
            if not math.isfinite(duration) or duration<=0:raise ValueError('Audio duration is invalid.')
            tags=info['format'].get('tags',{})
            song={'id':key,'source':clipper.signature(path),'title':tags.get('title',path.stem),'artist':tags.get('artist',''),'notes':'','duration':duration,'revision':0,'sections':[],'words':[]}
            if tiktok:
                song.update(title=tiktok['title'],artist=tiktok['artist'],tiktok_sound_url=tiktok['sound_url'])
            self.folder(key).mkdir(parents=True,exist_ok=True)
            clipper.save(self.folder(key)/'song.json',song)
        return self.detail(key)
    def update(self,key,revision,changes):
        with self.locked():
            song=self.record(key)
            if revision!=song['revision']:raise ValueError('Song changed in another view. Reload before saving.')
            self.media(key)
            for field in ('title','artist','notes'):
                if field in changes:
                    value=changes[field]
                    if field=='title':value=text(value,'Song title',200)
                    elif not isinstance(value,str) or len(value)>4000:raise ValueError('Song notes or artist are too long.')
                    song[field]=value
            if 'beat_grid' in changes:
                grid=changes['beat_grid']
                if grid is not None:
                    if not isinstance(grid,dict):raise ValueError('Invalid beat grid.')
                    bpm=grid.get('bpm');offset=grid.get('offset');cuts=grid.get('cut_beats')
                    if any(isinstance(v,bool) or not isinstance(v,(int,float)) or not math.isfinite(v) for v in (bpm,offset,cuts)) or not 30<=bpm<=300 or not 0<=offset<=song['duration'] or cuts not in (.25,.5,1,2,4,8):raise ValueError('Use BPM 30–300, a first beat within the song and a supported cut interval.')
                    grid={'bpm':bpm,'offset':offset,'cut_beats':cuts}
                song['beat_grid']=grid
            for field in ('sections','words'):
                if field in changes:song[field]=validate_items(changes[field],song['duration'],field)
            song['revision']+=1
            clipper.save(self.folder(key)/'song.json',song)
        return self.detail(key)
    def import_srt(self,key,revision,content):
        if not isinstance(content,str) or len(content)>500000:raise ValueError('SRT file is too large.')
        def seconds(value):
            h,m,s=value.replace(',', '.').split(':');return int(h)*3600+int(m)*60+float(s)
        words=[]
        for block in re.split(r'\n\s*\n',content.lstrip('\ufeff').strip().replace('\r','')):
            lines=block.splitlines();index=next((i for i,l in enumerate(lines) if '-->' in l),None)
            if index is None:continue
            match=re.fullmatch(r'\s*(\d{2,}:\d{2}:\d{2}[,.]\d{3})\s*-->\s*(\d{2,}:\d{2}:\d{2}[,.]\d{3})\s*',lines[index])
            if not match:raise ValueError('Unsupported SRT timing. Use HH:MM:SS,mmm.')
            words.append({'text':' '.join(lines[index+1:]),'start':seconds(match[1]),'end':seconds(match[2]),'line':len(words),'timing':'imported-line'})
        if not words:raise ValueError('No timed lyric lines found in this SRT.')
        return self.update(key,revision,{'words':words})
    def save_candidate(self,key,candidate):
        with self.locked():
            song=self.record(key);self.media(key)
            candidate['words']=validate_items(candidate['words'],song['duration'],'words')
            clipper.save(self.folder(key)/'automatic.json',candidate)
    def snapshot(self,key,section_id):
        song=self.detail(key);self.media(key)
        section=next((s for s in song['sections'] if s['id']==section_id),None)
        if section is None:raise ValueError('Section not found.')
        words=[]
        for word in song['words']:
            if word['end']>section['start'] and word['start']<section['end']:
                words.append(dict(word,start=round(max(word['start'],section['start'])-section['start'],6),end=round(min(word['end'],section['end'])-section['start'],6)))
        from music_beats import cut_times
        return copy.deepcopy({'beat_grid':song.get('beat_grid'),'cut_times':cut_times(song['beat_grid'],section['start'],section['end']) if song.get('beat_grid') else [],'song_id':key,'song_title':song['title'],'tiktok_sound_url':song.get('tiktok_sound_url',''),'song_revision':song['revision'],'source':song['source'],'section':section,'duration':round(section['end']-section['start'],6),'words':words})
    def clear_cache(self,key):
        self.record(key)
        if self.detail(key)['job'].get('phase') in ('waiting','running'):raise ValueError('Finish or cancel the audio task before clearing its cache.')
        (self.folder(key)/'peaks.json').unlink(missing_ok=True)
        (self.folder(key)/'playback.m4a').unlink(missing_ok=True)
        return self.detail(key)


def music_options(data):
    beam=data.get('beam_size',5);isolate=data.get('isolate_vocals',False)
    if type(beam) is not int or beam not in (1,5):raise ValueError('Choose Fast or More thorough decoding.')
    if type(isolate) is not bool:raise ValueError('Choose full mix or vocal isolation.')
    return {'beam_size':beam,'isolate_vocals':isolate}
