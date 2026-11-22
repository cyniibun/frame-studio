"""Bounded separation + beam5 comparison, retaining only compact audition audio."""
import fcntl,json,subprocess,sys,tempfile,time,wave
from pathlib import Path
import numpy as np
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from audio_worker import isolate_vocals
from audio_library import AudioLibrary
from faster_whisper import WhisperModel

def main():
    output=ROOT/'output'/'validation'/'music-benchmark';output.mkdir(parents=True,exist_ok=True)
    store=AudioLibrary(ROOT/'output'/'audio');key='0781691cddf329d5447f3b6d';source=store.media(key)
    with (ROOT/'output'/'.clipping-worker.lock').open('a') as lock:
        try:fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        except BlockingIOError:sys.exit('Local processing busy. Retry after it finishes.')
        with tempfile.TemporaryDirectory(prefix='vocal-comparison-',dir=output) as temp:
            temp=Path(temp);sample=temp/'mix.wav'
            subprocess.run(['ffmpeg','-v','error','-nostdin','-y','-ss','30','-i',str(source),'-t','45','-vn','-ar','44100','-ac','2',str(sample)],check=True)
            begin=time.monotonic();vocals=isolate_vocals(store,key,sample,temp/'stems',lambda **values:print(json.dumps(values),flush=True));separation_seconds=time.monotonic()-begin
            subprocess.run(['ffmpeg','-v','error','-nostdin','-y','-i',str(vocals),'-c:a','aac','-b:a','96k',str(output/'isolated-vocals-30-75.m4a')],check=True)
            mono=temp/'vocals-mono.wav';subprocess.run(['ffmpeg','-v','error','-nostdin','-y','-i',str(vocals),'-ar','16000','-ac','1','-c:a','pcm_s16le',str(mono)],check=True)
            with wave.open(str(mono),'rb') as audio:samples=np.frombuffer(audio.readframes(audio.getnframes()),dtype='<i2').astype(np.float32)/32768
            model=WhisperModel('small',device='cpu',compute_type='int8',cpu_threads=4,download_root=str(ROOT/'.cache'/'models'),local_files_only=True)
            begin=time.monotonic();segments,info=model.transcribe(samples,language='en',beam_size=5,word_timestamps=True,vad_filter=False,condition_on_previous_text=False);lines=[]
            for segment in segments:
                lines.append({'start':round(30+segment.start,3),'end':round(30+segment.end,3),'text':segment.text.strip(),'words':[{'text':w.word.strip(),'start':round(30+w.start,3),'end':round(30+w.end,3)} for w in segment.words or []]})
            result={'input':'isolated vocals','beam_size':5,'model':'small','range':[30,75],'separation_seconds':round(separation_seconds,2),'transcription_seconds':round(time.monotonic()-begin,2),'words':sum(len(s['words']) for s in lines),'lines':lines,'accuracy':'Unscored; listening/reference review required.'}
            (output/'isolated-beam-5.json').write_text(json.dumps(result,indent=2));print(json.dumps({k:v for k,v in result.items() if k!='lines'}),flush=True)
if __name__=='__main__':main()
