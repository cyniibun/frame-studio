"""Small local tempo estimate; a fixed grid needs listening and offset review."""
import numpy as np


def estimate_grid(energy, rate=100):
    energy=np.asarray(energy,dtype=float)
    if len(energy)<rate*8 or np.max(energy)<1e-6:raise ValueError('Not enough rhythmic audio to estimate BPM. Enter BPM manually.')
    onset=np.maximum(0,np.diff(np.log1p(energy*100),prepend=0))
    onset-=np.mean(onset)
    n=1<<(len(onset)*2-1).bit_length()
    spectrum=np.fft.rfft(onset,n)
    corr=np.fft.irfft(spectrum*np.conj(spectrum),n)[:len(onset)]
    low,high=round(rate*60/200),round(rate*60/60)
    lags=np.arange(low,high+1);scores=corr[lags]/np.maximum(1,len(onset)-lags)
    peaks=[i for i in range(len(scores)) if (i==0 or scores[i]>=scores[i-1]) and (i==len(scores)-1 or scores[i]>=scores[i+1])]
    best=max(scores);lag=int(lags[next(i for i in peaks if scores[i]>=best*.95)])
    if max(scores)<=0:raise ValueError('No stable pulse found. Enter BPM manually.')
    # Parabolic interpolation improves resolution between 10 ms analysis frames.
    left,center,right=corr[lag-1:lag+2]
    shift=.5*(left-right)/(left-2*center+right) if left-2*center+right else 0
    period=(lag+float(np.clip(shift,-.5,.5)))/rate
    positive=np.maximum(onset,0);times=np.arange(len(onset))/rate
    # Refine against the whole excerpt: a 10 ms lag error accumulates over a song.
    chosen=positive>np.percentile(positive,80)
    event_times=times[chosen];weights=positive[chosen]
    coarse=60/period
    candidates=np.arange(max(60,coarse*.97),min(200,coarse*1.03)+.01,.02)
    coherence=[abs(np.sum(weights*np.exp(2j*np.pi*event_times*bpm/60))) for bpm in candidates]
    bpm=float(candidates[int(np.argmax(coherence))]);period=60/bpm
    pulse=np.sum(weights*np.exp(2j*np.pi*event_times/period))
    offset=float((np.angle(pulse)/(2*np.pi)%1)*period)
    return {'bpm':round(60/period,2),'offset':round(offset,3),'cut_beats':1,'notice':'Estimated from the first 3 minutes. Check half/double tempo and align the first beat by ear; a fixed grid may drift on live performances.'}


def cut_times(grid,start,end):
    import math
    step=60/grid['bpm']*grid['cut_beats'];offset=grid['offset']
    first=max(0,math.ceil((start-offset)/step-1e-8));last=math.floor((end-offset)/step+1e-8)
    return [round(offset+i*step-start,6) for i in range(first,last+1)]
