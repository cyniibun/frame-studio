"""Isolated, cancellable audio analysis; never competes with active clipping."""
from processing_slot import processing_slot
import json
import math
import os
from pathlib import Path
import subprocess
import sys
import time
import tempfile
import wave
import numpy as np
import clipper
from audio_library import AudioLibrary, read, PREVIEW_EXTENSIONS, music_options


def job_update(store,key,**changes):
    with store.locked():
        path=store.folder(key)/'job.json'
        clipper.save(path,dict(read(path,{}),**changes))


def check_cancel(store,key):
    if read(store.folder(key)/'job.json',{}).get('cancel_requested'):raise InterruptedError('Audio task cancelled. Saved edits remain intact.')


def wait_for_slot(store,key,path):
    return processing_slot(path, check=lambda: check_cancel(store,key))


def build_peaks(source,duration,emit):
    window=max(1,math.ceil(duration*8000/2000))
    process=subprocess.Popen(['ffmpeg','-v','error','-nostdin','-i',str(source),'-vn','-ar','8000','-ac','1','-f','s16le','pipe:1'],stdout=subprocess.PIPE,stderr=subprocess.DEVNULL)
    peaks=[]
    try:
        while True:
            chunk=process.stdout.read(window*2)
            if not chunk:break
            samples=np.frombuffer(chunk[:len(chunk)//2*2],dtype='<i2').astype(np.int32)
            peaks.append(round(float(np.max(np.abs(samples)))/32768,5) if len(samples) else 0)
            if len(peaks)%40==0:emit(stage='waveform',done=min(duration,len(peaks)*window/8000),total=duration)
        if process.wait():raise ValueError('Could not decode the audio waveform.')
        return peaks[:2000]
    finally:
        process.stdout.close()
        if process.poll() is None:process.terminate();process.wait()


def isolate_vocals(store,key,source,output,emit):
    python=clipper.ROOT/'.venv-music'/'bin'/'python'
    if not python.is_file():raise ValueError('Optional vocal isolation is not installed. Use Full mix or install requirements-music.txt in .venv-music.')
    output.mkdir(parents=True,exist_ok=True)
    emit(stage='separating',done=0,total=0,message='Isolating vocals locally. First use may download the separation model.')
    with (store.folder(key)/'separation.log').open('w') as log:
        child=subprocess.Popen([str(python),str(clipper.ROOT/'music_separation.py'),str(source),str(output),str(clipper.ROOT/'.cache'/'music')],stdout=log,stderr=subprocess.STDOUT,cwd=clipper.ROOT)
        try:
            while child.poll() is None:
                check_cancel(store,key);time.sleep(.25)
            if child.returncode:raise ValueError('Vocal isolation failed. See separation.log; Full mix remains available.')
        finally:
            if child.poll() is None:
                child.terminate()
                try:child.wait(timeout=5)
                except subprocess.TimeoutExpired:child.kill();child.wait()
    vocals=output/'vocals.wav'
    if not vocals.is_file():raise ValueError('The separator did not produce a vocal stem. Try Full mix.')
    return vocals


def check_music_opening(store,key,source,model,words,start,end,language,emit):
    opening=store.folder(key)/'opening.wav'
    try:
        opening_check=None
        boundary=min(end,start+30,words[0]['start'] if words else end)
        if boundary-start>=29.5:
            emit(stage='checking_opening',done=0,total=boundary-start,message='Checking the unrecognized opening against the original mix with more thorough decoding.')
            opening=store.folder(key)/'opening.wav'
            clipper.run(['ffmpeg','-v','error','-nostdin','-y','-ss',str(start),'-i',source,'-t',str(boundary-start),'-vn','-ar','16000','-ac','1','-c:a','pcm_s16le',opening])
            check_cancel(store,key)
            with wave.open(str(opening),'rb') as audio:head=np.frombuffer(audio.readframes(audio.getnframes()),dtype='<i2').astype(np.float32)/32768
            recovered,opening_info=model.transcribe(head,language=None if language=='auto' else language,beam_size=5,word_timestamps=True,vad_filter=False,condition_on_previous_text=False,temperature=0.0,no_speech_threshold=.9)
            prefix=[];previous=start
            for line,segment in enumerate(recovered):
                check_cancel(store,key)
                for word in segment.words or []:
                    left=max(previous,start+word.start);right=min(boundary,start+word.end)
                    if right>left and word.word.strip():
                        prefix.append({'text':word.word.strip(),'start':round(left,6),'end':round(right,6),'line':line,'timing':'automatic'});previous=right
                emit(stage='checking_opening',done=min(boundary-start,segment.end),total=boundary-start)
            if prefix:
                shift=max(w['line'] for w in prefix)+1
                words=prefix+[dict(w,line=w['line']+shift) for w in words]
            opening_check={'input':'full mix','beam_size':5,'temperature':0.0,'no_speech_threshold':.9,'start':start,'end':boundary,'recovered_words':len(prefix)}
        return words,opening_check
    finally:opening.unlink(missing_ok=True)


def music_unrecognized_ranges(words,start,end,minimum=12):
    gaps=[];previous=start
    for word in sorted(words,key=lambda word:word['start']):
        if word['start']-previous>=minimum:gaps.append({'start':round(previous,6),'end':round(word['start'],6)})
        previous=max(previous,word['end'])
    if end-previous>=minimum:gaps.append({'start':round(previous,6),'end':round(end,6)})
    return gaps


def decode_music_windows(model,samples,start,end,language,beam_size,emit,check):
    words=[];previous=start;line=0;windows=0;detected=language
    for offset in range(0,math.ceil(end-start),30):
        check();core_start=start+offset;core_end=min(end,core_start+30)
        left=max(start,core_start-2);right=min(end,core_end+2)
        chunk=samples[round((left-start)*16000):round((right-start)*16000)]
        segments,info=model.transcribe(chunk,language=None if detected=='auto' else detected,beam_size=beam_size,word_timestamps=True,vad_filter=False,condition_on_previous_text=False,temperature=0.0,no_speech_threshold=.9)
        detected=info.language;windows+=1
        for segment in segments:
            check()
            for word in segment.words or []:
                midpoint=left+(word.start+word.end)/2
                if not core_start<=midpoint<core_end:continue
                a=max(previous,left+word.start);b=min(end,left+word.end)
                if b>a and word.word.strip():
                    words.append({'text':word.word.strip(),'start':round(a,6),'end':round(b,6),'line':line,'timing':'automatic'});previous=b
            line+=1
        emit(stage='transcribing',done=core_end-start,total=end-start,message=f'Analyzed music window {windows} · {core_end-start:.1f} / {end-start:.1f}s. Lyrics still need review.')
    return words,detected,windows


def transcribe_words(store,key,language,start,end,emit,beam_size=5,isolate=False):
    source=store.media(key);temporary=store.folder(key)/'speech.wav'
    workspace=tempfile.TemporaryDirectory(prefix='vocal-',dir=store.folder(key)) if isolate else None
    if end-start>1800:raise ValueError('For songs longer than 30 minutes, select a shorter section to transcribe.')
    try:
        if isolate:
            if end-start>300:raise ValueError('Choose a section of up to 5 minutes for vocal isolation.')
            sample=Path(workspace.name)/'mix.wav'
            clipper.run(['ffmpeg','-v','error','-nostdin','-y','-ss',str(start),'-i',source,'-t',str(end-start),'-vn','-ar','44100','-ac','2','-c:a','pcm_s16le',sample])
            vocals=isolate_vocals(store,key,sample,Path(workspace.name)/'stems',emit)
            clipper.run(['ffmpeg','-v','error','-nostdin','-y','-i',vocals,'-ar','16000','-ac','1','-c:a','pcm_s16le',temporary])
        else:
            clipper.run(['ffmpeg','-v','error','-nostdin','-y','-ss',str(start),'-i',source,'-t',str(end-start),'-vn','-ar','16000','-ac','1','-c:a','pcm_s16le',temporary])
        emit(stage='transcribing',done=0,total=end-start,message='Recognizing lyrics and word timings locally.')
        check_cancel(store,key)
        # Import only in this child, separate from the app's OpenCV/FFmpeg libraries.
        from faster_whisper import WhisperModel
        options=dict(device='cpu',compute_type='int8',cpu_threads=4,download_root=str(clipper.ROOT/'.cache'/'models'))
        try:model=WhisperModel('small',local_files_only=True,**options)
        except Exception:
            # Fresh install: the model has not been downloaded by a clipping run yet.
            emit(stage='transcribing',done=0,total=end-start,message='Downloading the speech model once (about 480 MB).')
            model=WhisperModel('small',**options)
        with wave.open(str(temporary),'rb') as audio:samples=np.frombuffer(audio.readframes(audio.getnframes()),dtype='<i2').astype(np.float32)/32768
        words,detected,windows=decode_music_windows(model,samples,start,end,language,beam_size,emit,lambda:check_cancel(store,key))
        words,opening_check=check_music_opening(store,key,source,model,words,start,end,detected,emit)
        store.save_candidate(key,{'words':words,'opening_check':opening_check,'processed_windows':windows,'unrecognized_ranges':music_unrecognized_ranges(words,start,end),'beam_size':beam_size,'input':'isolated vocals' if isolate else 'full mix','language':detected,'start':start,'end':end,'notice':'Automatic lyric text and word timing need review; singing and instrumentals can be inaccurate.'})
    finally:
        temporary.unlink(missing_ok=True)
        if workspace:workspace.cleanup()


def detect_beats(store,key,source,duration,emit):
    from music_beats import estimate_grid
    length=min(duration,180)
    emit(stage='beats',done=0,total=length,message='Measuring rhythm locally. No AI model needed.')
    process=subprocess.Popen(['ffmpeg','-v','error','-nostdin','-i',str(source),'-t',str(length),'-vn','-ar','8000','-ac','1','-f','s16le','pipe:1'],stdout=subprocess.PIPE,stderr=subprocess.DEVNULL)
    energy=[]
    try:
        while True:
            chunk=process.stdout.read(16000)
            if not chunk:break
            check_cancel(store,key)
            samples=np.frombuffer(chunk[:len(chunk)//160*160],dtype='<i2').astype(float)/32768
            if len(samples):energy.extend(np.sqrt(np.mean(samples.reshape(-1,80)**2,axis=1)).tolist())
            emit(stage='beats',done=min(length,len(energy)/100),total=length)
        if process.wait():raise ValueError('Could not decode audio for BPM detection.')
        result=estimate_grid(energy);store.media(key);clipper.save(store.folder(key)/'rhythm.json',result)
    finally:
        process.stdout.close()
        if process.poll() is None:process.terminate();process.wait()


def run(root,key):
    store=AudioLibrary(root);folder=store.folder(key);job=read(folder/'job.json',{})
    current_stage=None
    def emit(**values):
        nonlocal current_stage
        check_cancel(store,key)
        if values.get('stage')!=current_stage:
            current_stage=values.get('stage');values['stage_started_at']=time.time()
            values.setdefault('message',{'waveform':'Building the waveform.','preview':'Preparing playback.','transcribing':'Recognizing lyrics and word timings locally.'}.get(current_stage,'Processing audio.'))
        job_update(store,key,phase='running',**values)
    try:
        with wait_for_slot(store,key,clipper.ROOT/'output'/'.clipping-worker.lock'):
            song=store.detail(key);source=store.media(key);job_update(store,key,started_at=time.time())
            if source.suffix.lower() in PREVIEW_EXTENSIONS and not (folder/'playback.m4a').is_file():
                preview=folder/'playback.partial.m4a'
                try:
                    emit(stage='preview',done=0,total=0)
                    clipper.run(['ffmpeg','-v','error','-nostdin','-y','-i',source,'-vn','-c:a','aac','-b:a','96k','-movflags','+faststart',preview])
                    check_cancel(store,key);store.media(key);preview.replace(folder/'playback.m4a')
                finally:preview.unlink(missing_ok=True)
            emit(stage='waveform',done=0,total=song['duration'])
            if not (folder/'peaks.json').exists():
                peaks=build_peaks(source,song['duration'],emit)
                store.media(key)
                clipper.save(folder/'peaks.json',peaks)
            if job['kind']=='beats':detect_beats(store,key,source,song['duration'],emit)
            if job['kind']=='transcribe':
                emit(stage='transcribing',done=0,total=job['end']-job['start'])
                options=music_options(job)
                transcribe_words(store,key,job.get('language','auto'),job['start'],job['end'],emit,options['beam_size'],options['isolate_vocals'])
            check_cancel(store,key);job_update(store,key,phase='complete',finished_at=time.time(),done=1,total=1,message='Automatic lyrics are ready for review.' if job['kind']=='transcribe' else 'BPM estimate ready. Review tempo and first-beat alignment.' if job['kind']=='beats' else 'Waveform ready.')
    except InterruptedError as error:job_update(store,key,phase='cancelled',message=str(error))
    except Exception as error:job_update(store,key,phase='error',message=str(error))


if __name__=='__main__':run(Path(sys.argv[1]),sys.argv[2])
