"""Read the existing daily monitor; never scrape or invent performance in the app."""
import hashlib
import json
from pathlib import Path
import re
import clipper
import frame_config
from audio_library import read


def post_url(value):
    if not isinstance(value,str):return None
    match=re.fullmatch(r'https://(?:www\.)?tiktok\.com/@([\w.]+)/video/(\d+)/?',value)
    return (value.rstrip('/'),match[1]) if match else None


def sync(store,roots=None):
    roots=roots if roots is not None else [frame_config.RESEARCH_FOLDER,clipper.ROOT/'work/tiktok-monitor']
    files=[Path(root)/'state.json' for root in roots if (Path(root)/'state.json').is_file()]
    if not files:return {'available':False,'message':'Daily research file is unavailable. Previously collected hooks are retained.','source_count':0}
    path=max(files,key=lambda p:p.stat().st_mtime_ns)
    try:
        if path.stat().st_size>10*1024*1024:raise ValueError('Research file is too large.')
        state=read(path,{})
        if not isinstance(state,dict):raise ValueError('Expected a daily research record.')
    except (ValueError,OSError) as error:return {'available':False,'message':'Could not read daily research: '+str(error),'source_count':0}
    excluded={str(account).lstrip('@').casefold() for account in state.get('excluded_accounts',[])}
    posts={}
    for post in state.get('post_history',[])+state.get('new_posts',[]):
        if not isinstance(post,dict):continue
        source=post_url(post.get('url'))
        if source and source[1].casefold() not in excluded:posts[source[0]]=post
    examples=read(path.parent/'hook-examples.json',[])
    for example in examples:
        source=post_url(example.get('url'))
        if source and source[1].casefold() not in excluded:
            if source[0] in posts:posts[source[0]]={**example,**posts[source[0]]}
            else:posts[source[0]]=example
    candidates=[(post,None) for post in posts.values()]
    for candidate in state.get('hook_candidates',[])+[c for e in examples for c in e.get('adaptations',[])]:
        if not isinstance(candidate,dict):continue
        source=post_url(candidate.get('source_url'))
        if source and source[0] in posts:candidates.append((posts[source[0]],candidate))
    imported=[]
    for post,candidate in candidates:
        source=post_url(post.get('url'));text=(candidate or {}).get('text') if candidate else post.get('on_screen_text')
        if not isinstance(text,str) or not 1<=len(text.strip())<=500:continue
        url,account=source;observed=post.get('observed_date') or state.get('checked_date','')
        metrics={k:post[v] for k,v in {'views':'views_profile','likes':'likes','comments':'comments','saves':'saves','shares':'shares'}.items() if isinstance(post.get(v),(int,float)) and not isinstance(post[v],bool) and post[v]>=0}
        if isinstance(post.get('views_display'),str):metrics['views_display']=post['views_display']
        history=[m for m in state.get('metric_observations',[]) if m.get('url')==url]
        latest=max(history,key=lambda m:m.get('date',''),default={})
        if latest.get('date','')>=observed:
            if isinstance(latest.get('views'),(int,float)):metrics['views']=latest['views']
            elif latest.get('views_display'):metrics['views_display']=str(latest['views_display'])
        item={'id':hashlib.sha256((url+'\n'+('adaptation:'+text if candidate else 'reference')).encode()).hexdigest()[:32], 'text':text.strip(),'url':url,'account':account,'observed':observed,'post_date':post.get('published_at',''),'published_ui':post.get('published_ui',''),'status':'untested adaptation' if candidate else 'source reference','tags':(candidate or {}).get('tags') or post.get('caption',''),'source_text':post.get('on_screen_text') or '', 'visual':post.get('visual',''), 'platform_sound':post.get('platform_sound',''),'sound_url':post.get('sound_url',''),'metrics':metrics,'metrics_date':post.get('observed_date',''),'views_date':latest.get('date') or post.get('observed_date',''),'metric_history':history,'observation_source':post.get('coverage') or state.get('coverage',''),'rationale':(candidate or {}).get('reason',''),'visual_tags':(candidate or {}).get('visual_tags',[]),'example_note':post.get('example_note',''),'origin':'daily monitor','research_file':str(path)}
        posting=state.get('posting_metadata',{}).get(url,{})
        item.update(caption=posting.get('caption'),hashtags=posting.get('hashtags'),
                    caption_status=posting.get('caption_status','unavailable'))
        item.update(niche=(candidate or {}).get('niche') or post.get('niche',''),
                    premise=(candidate or {}).get('premise',''), footage=(candidate or {}).get('footage',''))
        imported.append(item)
    with store.locked():
        hooks=[h for h in store.hooks() if str(h.get('account','')).lstrip('@').casefold() not in excluded];by_id={h['id']:i for i,h in enumerate(hooks)}
        for item in imported:
            if item['id'] in by_id:hooks[by_id[item['id']]]=item
            else:by_id[item['id']]=len(hooks);hooks.append(item)
        if imported or excluded:clipper.save(store.root/'hooks.json',hooks)
    return {'available':True,'checked_date':state.get('checked_date'),'coverage':state.get('coverage',''),'source_count':len(posts),'hook_count':len({item['id'] for item in imported}),'file':str(path),'message':'Synced from the daily account monitor. Dates and metrics describe observations, not a guarantee of performance.'}
