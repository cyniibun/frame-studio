"""Compare cached Whisper Small decoders without changing the saved lyric track."""
import argparse
import fcntl
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import time
import wave
import numpy as np

ROOT=Path(__file__).resolve().parents[1]

def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('source',type=Path)
    parser.add_argument('--start',type=float,default=30)
    parser.add_argument('--duration',type=float,default=45)
    parser.add_argument('--output',type=Path,default=ROOT/'output'/'validation'/'music-benchmark')
    args=parser.parse_args()
    if not args.source.is_file() or not (0<=args.start and 0<args.duration<=60):parser.error('Choose an existing source and a range of up to 60 seconds.')
    args.output.mkdir(parents=True,exist_ok=True)
    with (ROOT/'output'/'.clipping-worker.lock').open('a') as lock:
        try:fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        except BlockingIOError:sys.exit('Clipping/audio analysis is active. Run the comparison after it finishes.')
        from faster_whisper import WhisperModel
        model=WhisperModel('small',device='cpu',compute_type='int8',cpu_threads=4,download_root=str(ROOT/'.cache'/'models'),local_files_only=True)
        with tempfile.TemporaryDirectory(prefix='frame-music-') as temporary:
            wav=Path(temporary)/'sample.wav'
            subprocess.run(['ffmpeg','-v','error','-nostdin','-y','-ss',str(args.start),'-i',str(args.source),'-t',str(args.duration),'-vn','-ar','16000','-ac','1','-c:a','pcm_s16le',str(wav)],check=True)
            with wave.open(str(wav),'rb') as audio:samples=np.frombuffer(audio.readframes(audio.getnframes()),dtype='<i2').astype(np.float32)/32768
            results=[]
            for beam in (1,5):
                begin=time.monotonic();segments,info=model.transcribe(samples,language='en',beam_size=beam,word_timestamps=True,vad_filter=False,condition_on_previous_text=False)
                lines=[]
                for segment in segments:
                    lines.append({'start':round(args.start+segment.start,3),'end':round(args.start+segment.end,3),'text':segment.text.strip(),'avg_logprob':segment.avg_logprob,'no_speech_prob':segment.no_speech_prob,'words':[{'text':w.word.strip(),'start':round(args.start+w.start,3),'end':round(args.start+w.end,3),'probability':w.probability} for w in segment.words or []]})
                result={'beam_size':beam,'elapsed_seconds':round(time.monotonic()-begin,2),'words':sum(len(l['words']) for l in lines),'lines':lines};results.append(result)
                (args.output/f'beam-{beam}.json').write_text(json.dumps(result,indent=2))
                print(json.dumps({k:v for k,v in result.items() if k!='lines'}),flush=True)
            report={'source':str(args.source),'start':args.start,'duration':args.duration,'model':'small','device':'cpu/int8/4 threads','results':results,'accuracy':'Unscored: no human-verified reference transcript. Do not interpret more words or model probabilities as improved accuracy.'}
            (args.output/'comparison.json').write_text(json.dumps(report,indent=2))
            (args.output/'REVIEW.md').write_text('# Music decoding comparison\n\nRange: '+str(args.start)+'–'+str(args.start+args.duration)+' seconds. English, cached Small, same audio/settings except beam size. Runs are sequential; timing is indicative and may include warm-up effects.\n\nHuman review pending: listen to the original range; record the correct lyrics, omissions, wrong words and approximate boundary errors for each candidate. Chopped/repeated samples need listening verification. No accuracy winner claimed.\n\n'+ '\n'.join(f"- Beam {r['beam_size']}: {r['elapsed_seconds']} seconds; {r['words']} words." for r in results)+'\n')
if __name__=='__main__':main()
