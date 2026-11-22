"""Local camera-angle continuity for fixed-camera DJ sets; no model requests."""
import cv2
import numpy as np


def same_angle(left, right):
    orb=cv2.ORB_create(nfeatures=1000)
    ka,da=orb.detectAndCompute(cv2.cvtColor(left,cv2.COLOR_BGR2GRAY),None)
    kb,db=orb.detectAndCompute(cv2.cvtColor(right,cv2.COLOR_BGR2GRAY),None)
    if da is None or db is None or min(len(ka),len(kb))<24:
        return False
    matches=cv2.BFMatcher(cv2.NORM_HAMMING).knnMatch(da,db,k=2)
    good=[pair[0] for pair in matches if len(pair)==2 and pair[0].distance<.7*pair[1].distance]
    if len(good)<20:
        return False
    a=np.float32([ka[m.queryIdx].pt for m in good])
    b=np.float32([kb[m.trainIdx].pt for m in good])
    _,mask=cv2.findHomography(a,b,cv2.RANSAC,3)
    return mask is not None and int(mask.sum())>=16 and float(mask.mean())>=.55


def blank(frame):
    gray=cv2.cvtColor(frame,cv2.COLOR_BGR2GRAY)
    return float(gray.std())<7 and (float(gray.mean())<12 or float(gray.mean())>243)


def boundaries(shots, frames, targets):
    starts={s['id'] for s in shots}
    flashes=set()
    for i in range(1,len(shots)-1):
        if shots[i]['end']-shots[i]['start']<.8 and blank(frames[i]) and same_angle(frames[i-1],frames[i+1]):
            flashes.add(i)
            starts.discard(shots[i]['id'])
            starts.discard(shots[i+1]['id'])
    for i in range(1,len(shots)):
        if i in flashes or i-1 in flashes:
            continue
        if same_angle(frames[i-1],frames[i]):
            starts.discard(shots[i]['id'])
    result=[]
    for i,shot in enumerate(shots):
        if shot['id'] not in targets or shot['id'] not in starts:
            continue
        # A single strobe/blackout sample cannot establish that a whole interval is blank.
        result.append({'shot_id':shot['id'],'title':f'Camera view at {shot["start"]:.1f}s',
                       'reason':'Dark or bright sample retained for review.' if blank(frames[i]) else 'Detected camera boundary; continuous matching angles are kept together.',
                       'confidence':1.0,'content_type':'footage','render':True})
    return result


def group_board(shots, board, targets):
    contact=cv2.imread(str(board))
    if contact is None:
        raise ValueError('DJ shotlist image is unavailable.')
    frames=[contact[i//4*204:i//4*204+180,i%4*320:i%4*320+320] for i in range(len(shots))]
    return boundaries(shots,frames,set(targets))
