"""Recheck a saved candidate's missing opening without rerunning its completed body."""
import fcntl,json,os,sys,time
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
from audio_library import AudioLibrary
from audio_worker import check_music_opening,job_update,check_cancel
from faster_whisper import WhisperModel

def main():
    store=AudioLibrary(ROOT/'output/audio');key='0781691cddf329d5447f3b6d'
    with (ROOT/'output/.clipping-worker.lock').open('a') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        song=store.detail(key);source=store.media(key)
        if song['job'].get('phase') in ('waiting','running'):raise SystemExit('Song processing already active')
        candidate=song['candidate'];body=[dict(w) for w in candidate['words'] if w['start']>=30]
        shift=min(w['line'] for w in body)
        for w in body:w['line']-=shift
        job_update(store,key,phase='running',pid=os.getpid(),stage='checking_opening',started_at=time.time(),done=0,total=30,cancel_requested=False,message='Checking the missing opening against the original mix.')
        def emit(**values):
            check_cancel(store,key);job_update(store,key,**values)
        try:
            model=WhisperModel('small',device='cpu',compute_type='int8',cpu_threads=4,download_root=str(ROOT/'.cache/models'),local_files_only=True)
            words,opening=check_music_opening(store,key,source,model,body,0,song['duration'],'en',emit)
            candidate.update(words=words,opening_check=opening)
            store.save_candidate(key,candidate)
            job_update(store,key,phase='complete',finished_at=time.time(),done=30,total=30,message='Opening checked against original mix. Review recovered text and timing.')
            (ROOT/'output/validation/music-intro/recovered-candidate.json').write_text(json.dumps(store.detail(key)['candidate'],indent=2))
            print(json.dumps({'first_word':words[0]['start'],'words':len(words),'opening_check':opening}),flush=True)
        except InterruptedError as error:job_update(store,key,phase='cancelled',message=str(error));raise
        except Exception as error:job_update(store,key,phase='error',message=str(error));raise
if __name__=='__main__':main()
