/* Review feed: doomscroll video drafts one 9:16 card per screen, keep or skip each with one key. */
let reviewFeedOpen=false;
const FEED_OVERLAYS=[['tiktok','TikTok'],['reels','Reels'],['shorts','Shorts'],['off','Off']];
const feedStored=(key,fallback)=>{try{return localStorage.getItem(key)??fallback}catch{return fallback}};
const feedStore=(key,value)=>{try{localStorage.setItem(key,value)}catch{}};
let feedState=null;

/* Pure helpers. */
function feedWindow(index,length){return [index-1,index,index+1].filter(i=>i>=0&&i<length)}
/* Only sharp renders play: the current export, else the current review render (1080×1920, export pipeline). Never the 360p preview. */
function feedMedia(d){
 if(!d)return null;
 if(d.export&&d.export.revision===d.revision&&d.export.url)return {url:d.export.url,created:d.export.created,kind:'export'};
 if(d.review&&d.review.revision===d.revision&&d.review.url)return {url:d.review.url,created:d.review.created,kind:'review'};
 return null;
}
function feedMediaReady(d){return Boolean(feedMedia(d))}
function feedIsDoubleTap(previous,now){return Boolean(previous)&&now-previous<300}
function feedKey(key){
 const k=String(key||'').length===1?String(key).toLowerCase():key;
 return {ArrowDown:'next',j:'next',ArrowUp:'prev',k:'prev',ArrowRight:'keep',y:'keep',ArrowLeft:'skip',x:'skip',e:'edit',h:'hook',n:'retake',Escape:'close'}[k]||null;
}
function feedNeedsMore(index,length,recipe){return Boolean(recipe)&&length-1-index<3}
const feedJobActive=job=>Boolean(job&&['queued','running'].includes(job.phase));
const feedDeletedError=message=>/draft unavailable|unknown draft|invalid draft|draft not found/i.test(String(message||''));

/* The only owner of <video> elements in the feed: at most 3 loaded (current ± 1), only the current one audible. */
const feedPlayers={
 videos:new Map(),current:-1,
 make(){const v=document.createElement('video');v.className='feed-video';v.loop=true;v.playsInline=true;v.preload='auto';v.setAttribute('playsinline','');return v},
 count(){return feedState?feedState.items.length:0},
 source(index){const d=feedDetailAt(index),m=feedMedia(d);return m?m.url+'?v='+(m.created||d.revision):null},
 attach(index,v){const slot=document.querySelector(`[data-feed-media="${index}"]`);if(slot&&v.parentNode!==slot)slot.appendChild(v)},
 unload(v){try{v.pause()}catch{}v.removeAttribute('src');try{v.load()}catch{}v.feedSrc='';if(v.remove)v.remove()},
 show(index){
  const previous=this.current;this.current=index;
  const keep=new Set(feedWindow(index,this.count()));
  for(const [i,v] of this.videos)if(!keep.has(i)){this.unload(v);this.videos.delete(i)}
  for(const i of keep){
   const url=this.source(i);let v=this.videos.get(i);
   if(!url){if(v){this.unload(v);this.videos.delete(i)}continue}
   if(!v){v=this.make();v.muted=true;this.videos.set(i,v)}
   if(v.feedSrc!==url){v.feedSrc=url;v.src=url}
   this.attach(i,v);
  }
  for(const [i,v] of this.videos){
   if(i===index){
    v.muted=false;
    const playing=v.play();
    // Autoplay with sound can be refused; fall back to muted playback rather than a frozen card.
    if(playing&&playing.catch)playing.catch(error=>{if(error&&error.name==='AbortError')return;if(this.videos.get(this.current)!==v)return;v.muted=true;const again=v.play();if(again&&again.catch)again.catch(()=>{})});
   }else{
    v.pause();v.muted=true;
    if(i===previous)try{v.currentTime=0}catch{}
   }
  }
 },
 clear(){for(const v of this.videos.values())this.unload(v);this.videos.clear();this.current=-1}
};

function feedDetailAt(index){const item=feedState&&feedState.items[index];return item?feedState.details.get(item.id):null}
/* An action found the draft gone (deleted in another view or window): mark the card, drop its player, show why. */
function feedDraftGone(i,error){
 const state=feedState,item=state&&state.items[i];
 if(!item||!feedDeletedError(error&&error.message))return false;
 state.details.set(item.id,{deleted:true});
 if(i===state.current)state.hookEditing=false;
 feedPlayers.show(state.current<state.items.length?state.current:state.items.length-1);
 feedCardState(i);if(i===state.current)feedPanel();
 return true;
}

/* Open and close. */
function closeReviewFeed(){
 feedPlayers.clear();
 if(feedState){clearTimeout(feedState.pollTimer);clearTimeout(feedState.undoTimer);clearTimeout(feedState.scrollTimer);clearTimeout(feedState.phoneTimer);clearTimeout(feedState.tapTimer);feedState.closed=true}
 if(typeof document.removeEventListener==='function')document.removeEventListener('keydown',feedOnKey);
 if(typeof document.removeEventListener==='function')document.removeEventListener('visibilitychange',feedOnVisible);
 const host=document.querySelector('#main');if(host&&host.classList)host.classList.remove('review-feed-mode');
 reviewFeedOpen=false;feedState=null;
}
async function openReviewFeed(opts={}){
 if(reviewFeedOpen)closeReviewFeed();
 document.querySelectorAll('main video, main audio').forEach(m=>{try{m.pause()}catch{}});
 if(view==='audio'&&typeof stopAudioView==='function')stopAudioView();
 // The feed is its own view, so background renders of Create videos never draw over it.
 view='review';detail=null;
 document.querySelectorAll('.nav-item').forEach(el=>el.classList.toggle('active',el.dataset.view==='create'));
 $('#breadcrumb').textContent='Review feed';
 reviewFeedOpen=true;
 feedState={recipe:opts.recipe||null,all:Boolean(opts.all),items:[],counts:{unreviewed:0,kept:0,skipped:0},details:new Map(),loading:new Set(),starting:new Set(),
  current:0,loaded:false,error:'',more:{phase:'idle'},hookEditing:false,closed:false};
 document.addEventListener('keydown',feedOnKey);
 document.addEventListener('visibilitychange',feedOnVisible);
 main.classList.add('review-feed-mode');
 main.innerHTML='<div class="loading" role="status">Opening the review feed…</div>';
 const state=feedState;
 try{
  const result=await api('review/feed'+feedQuery(state));
  if(state.closed)return;
  state.items=result.items;state.counts=result.counts;state.loaded=true;
 }catch(error){if(state.closed)return;state.error=error.message}
 renderReviewFeed();
}
function feedQuery(state){const params=[];if(state.recipe)params.push('recipe='+encodeURIComponent(state.recipe));if(state.all)params.push('all=1');return params.length?'?'+params.join('&'):''}
function feedLeave(){nav('create')}
function feedOnVisible(){if(feedState&&!document.hidden)feedPoll()}

/* Layout: full-height 9:16 cards with Frame's own controls on the video, in TikTok's positions. */
function renderReviewFeed(){
 const state=feedState;if(!state)return;
 feedPlayers.clear();
 if(state.error){
  main.innerHTML=`<div class="empty"><h2>Could not open the review feed</h2><p>${esc(state.error)}</p><button class="secondary" id="feed-retry">Try again</button> <button class="secondary" id="feed-back">Back to drafts</button></div>`;
  $('#feed-retry').onclick=()=>openReviewFeed({recipe:state.recipe,all:state.all});$('#feed-back').onclick=feedLeave;return;
 }
 const zones=feedStored('frameFeedSafeZones','0')==='1';
 main.innerHTML=`<section class="feed${zones?' show-safe-zones':''}" id="review-feed" aria-label="Review feed">
 <div class="feed-scroller" id="feed-scroller" tabindex="-1">${state.items.map((item,i)=>feedCardHTML(i)).join('')}${feedEndCardHTML()}</div>
 <div class="feed-hud-wrap"><div class="feed-hud" id="feed-panel" aria-live="polite"></div></div>
 <header class="feed-top"><button type="button" class="feed-close" id="feed-back" aria-label="Close the review feed" title="Close (Esc)"><svg viewBox="0 0 24 24" aria-hidden="true"><path d="M6 6l12 12M18 6L6 18"/></svg></button>
 <div class="feed-top-title"><strong>Review</strong><span id="feed-position" class="feed-position"></span><span id="feed-counts" class="feed-counts"></span></div></header>
 <div class="feed-undo" id="feed-undo" role="status" hidden></div></section>`;
 $('#feed-back').onclick=feedLeave;
 const scroller=$('#feed-scroller');
 scroller.onscroll=()=>{clearTimeout(state.scrollTimer);state.scrollTimer=setTimeout(()=>{const index=Math.round(scroller.scrollTop/Math.max(1,scroller.clientHeight));if(index!==state.current)feedSetCurrent(index)},80)};
 scroller.onclick=feedOnClick;
 state.current=Math.min(state.current,Math.max(0,state.items.length-1));
 feedCounts();
 scroller.scrollTop=state.current*scroller.clientHeight;
 feedSetCurrent(state.current,true);
 scroller.focus({preventScroll:true});
}
function feedCardHTML(i){return `<article class="feed-card" data-feed-card="${i}"><div class="feed-frame"><div class="feed-media" data-feed-media="${i}"></div><div class="feed-state" data-feed-state="${i}"></div><div class="feed-overlay" data-feed-chrome="${i}"></div></div></article>`}
function feedEndCardHTML(){return `<article class="feed-card feed-end" data-feed-card="end"><div class="feed-frame feed-end-frame" id="feed-end"></div></article>`}
function feedCounts(){
 const el=$('#feed-counts');if(!el||!feedState)return;
 const c=feedState.counts;el.textContent=`${c.unreviewed} to review · ${c.kept} kept · ${c.skipped} skipped${feedState.recipe?' · this batch':''}`;
}

/* Moving between cards. */
function feedSetCurrent(index,force){
 const state=feedState;if(!state)return;
 index=Math.max(0,Math.min(index,state.items.length));
 if(index===state.current&&!force)return;
 if(index!==state.current){state.hookEditing=false;state.menuOpen=false}
 state.current=index;
 feedMountWindow(false);
 feedPanel();
 feedEndCard();
 if(state.items.length&&feedNeedsMore(index,state.items.length,state.recipe))feedMore();
 feedPoll();
}
function feedGo(index){
 const state=feedState,scroller=$('#feed-scroller');if(!state)return;
 index=Math.max(0,Math.min(index,state.items.length));
 if(scroller)scroller.scrollTo({top:index*scroller.clientHeight,behavior:'smooth'});
 feedSetCurrent(index);
}
/* Fill the cards around the current one (overlay, render state) and clear the rest; then hand the players their window. */
function feedMountWindow(redrawChrome){
 const state=feedState;if(!state)return;
 const near=new Set(feedWindow(state.current,state.items.length));
 if(state.current+2<state.items.length)near.add(state.current+2);
 const overlay=feedStored('frameFeedOverlay','off');
 document.querySelectorAll('[data-feed-chrome]').forEach(el=>{
  const i=Number(el.dataset.feedChrome),item=state.items[i];
  if(!near.has(i)){if(el.innerHTML)el.innerHTML='';el.dataset.platform='';return}
  if(el.dataset.platform===overlay&&!redrawChrome&&el.innerHTML)return;
  el.dataset.platform=overlay;el.innerHTML=chromeHTML(overlay,{title:item.title,hook:item.hook});
 });
 for(const i of near){feedLoadDetail(i);feedCardState(i)}
 if(state.current<state.items.length)feedPlayers.show(state.current);
 else{feedPlayers.show(state.items.length-1);feedPlayers.videos.forEach(v=>{v.pause();v.muted=true})}// end card: silent, last card stays loaded
}
function feedCardState(i){
 const el=document.querySelector(`[data-feed-state="${i}"]`),state=feedState;if(!el||!state)return;
 const item=state.items[i],d=state.details.get(item.id);
 let html='';
 if(!d)html='<p class="feed-state-text">Loading…</p>';
 else if(d.deleted)html=`<div class="feed-state-box"><strong>This draft was deleted</strong><p>Scroll on to the next one.</p></div>`;
 else if(d.loadError)html=`<div class="feed-state-box"><strong>Could not load this draft</strong><p>${esc(d.loadError)}</p></div>`;
 else if(!feedMediaReady(d)){
  const job=d.job||{},active=feedJobActive(job),clip=(d.sequence||[]).find(c=>c.clip_id),still=clip?`<img class="feed-still" alt="" src="bank-thumb/${esc(clip.clip_id)}">`:'';
  const elapsed=Math.max(0,Math.floor(Date.now()/1000-(job.started_at||Date.now()/1000)));
  if(active)html=`${still}<div class="feed-state-box feed-state-bottom"><span class="feed-spinner" aria-hidden="true"></span><strong>${job.kind==='export'?'Exporting':job.kind==='phone'?'Sending to phone':'Rendering'} · ${elapsed}s</strong></div>`;
  else if(d.renderError)html=`${still}<div class="feed-state-box"><strong>This one didn’t render</strong><p>${esc(d.renderError)}</p><button class="secondary" data-feed-render="${i}">Try again</button></div>`;
  else if(job.phase==='error'&&job.revision===d.revision)html=`${still}<div class="feed-state-box"><strong>This one didn’t render</strong><p>${esc(job.message||job.stage||'')}</p><button class="secondary" data-feed-render="${i}">Try again</button></div>`;
  else html=`${still}<div class="feed-state-box feed-state-bottom"><span class="feed-spinner" aria-hidden="true"></span><strong>Waiting to render</strong></div>`;
 }
 el.hidden=Boolean(d&&!d.deleted&&!d.loadError&&feedMediaReady(d));
 if(el.innerHTML!==html)el.innerHTML=html;
 const card=document.querySelector(`[data-feed-card="${i}"]`);
 if(card)card.dataset.decision=item.decision||'';
}

/* Draft details, render-ahead and polling. */
async function feedLoadDetail(i,refresh){
 const state=feedState,item=state&&state.items[i];if(!item)return;
 if(state.loading.has(item.id)||(!refresh&&state.details.has(item.id)))return;
 state.loading.add(item.id);
 try{
  const d=await api('assembly/'+item.id);
  if(state.closed)return;
  const old=state.details.get(item.id);
  if(old&&old.renderError&&old.revision===d.revision)d.renderError=old.renderError;
  state.details.set(item.id,d);item.revision=d.revision;item.hook=d.hook;item.title=d.title;
 }catch(error){
  if(state.closed)return;
  state.details.set(item.id,feedDeletedError(error.message)?{deleted:true}:{loadError:error.message});
 }finally{state.loading.delete(item.id)}
 feedAfterDetail(i);
}
function feedAfterDetail(i){
 const state=feedState;if(!state)return;
 feedCardState(i);
 const v=feedPlayers.videos.get(i),url=feedPlayers.source(i);
 if(feedWindow(state.current,state.items.length).includes(i)&&(v?v.feedSrc:null)!==url)feedPlayers.show(state.current<state.items.length?state.current:state.items.length-1);
 if(i===state.current){if(state.hookEditing)feedPanelJob();else feedPanel()}
 feedRenderAhead();
}
/* The current card and the next 2 get a full-size review render if they have no current export or review render. */
function feedRenderAhead(){
 const state=feedState;if(!state)return;
 for(let i=state.current;i<Math.min(state.items.length,state.current+3);i++){
  const item=state.items[i],d=state.details.get(item.id);
  if(!d||d.deleted||d.loadError||d.renderError||feedMediaReady(d)||state.starting.has(item.id))continue;
  const job=d.job||{};
  if(feedJobActive(job))continue;
  if(['error','cancelled'].includes(job.phase)&&job.revision===d.revision&&job.kind!=='export')continue;// shown with a Try again button
  feedStartPreview(i);
 }
}
async function feedStartPreview(i){
 const state=feedState,item=state.items[i],d=state.details.get(item.id);if(!d)return;
 state.starting.add(item.id);
 try{
  const result=await api('assembly/job',{id:item.id,revision:d.revision,kind:'review'});
  if(state.closed)return;
  state.details.set(item.id,result);
 }catch(error){
  if(state.closed)return;
  // Another render of this draft is already running: just keep polling until it finishes.
  if(/already has a render in progress/i.test(error.message)){}
  else if(/changed|latest edits/i.test(error.message)){state.starting.delete(item.id);feedLoadDetail(i,true);return}
  else if(feedDraftGone(i,error)){state.starting.delete(item.id);feedSchedulePoll();return}
  else d.renderError=error.message;
 }finally{state.starting.delete(item.id)}
 feedCardState(i);if(i===state.current){if(state.hookEditing)feedPanelJob();else feedPanel()}
 feedSchedulePoll();
}
function feedRetryRender(i){
 const state=feedState,d=state&&feedDetailAt(i);if(!d)return;
 delete d.renderError;if(d.job)d.job={...d.job,phase:'retry'};
 feedStartPreview(i);
}
function feedSchedulePoll(){const state=feedState;if(!state||state.closed)return;clearTimeout(state.pollTimer);state.pollTimer=setTimeout(feedPoll,1500)}
/* Every 1.5 s while the page is visible: refresh cards that are rendering, start renders that are due, follow a "more" run. */
function feedPoll(){
 const state=feedState;if(!state||state.closed)return;
 clearTimeout(state.pollTimer);
 if(document.hidden){feedSchedulePoll();return}
 const near=new Set([...feedWindow(state.current,state.items.length),state.current+1,state.current+2].filter(i=>i>=0&&i<state.items.length));
 for(const i of near){
  const d=feedDetailAt(i);
  if(d&&!d.deleted&&!d.loadError&&(feedJobActive(d.job)||(!feedMediaReady(d)&&!d.renderError)))feedLoadDetail(i,true);
  else feedCardState(i);
 }
 if(state.more.phase==='running')feedPollMore();
 feedRenderAhead();
 if(state.current<state.items.length)feedPanelJob();
 feedSchedulePoll();
}

/* The controls drawn over the current card: right rail, caption block, ⋯ menu and the hook sheet. */
const FEED_DECISION_LABEL={kept:'Kept',skipped:'Skipped'};
const FEED_ICONS={
 keep:'<svg viewBox="0 0 24 24" aria-hidden="true"><path class="fill" d="M12 21s-7.5-4.6-9.5-9.2C1.1 8.4 3 5 6.4 5c2 0 3.7 1.1 5.6 3.2C13.9 6.1 15.6 5 17.6 5 21 5 22.9 8.4 21.5 11.8 19.5 16.4 12 21 12 21z"/></svg>',
 skip:'<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M6 6l12 12M18 6L6 18"/></svg>',
 edit:'<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M4 20h4L19 9l-4-4L4 16v4zM13.5 6.5l4 4"/></svg>',
 retake:'<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M20 11a8 8 0 1 0-2.3 5.7M20 4v7h-7"/></svg>',
 more:'<svg viewBox="0 0 24 24" aria-hidden="true"><circle class="fill" cx="5" cy="12" r="1.8"/><circle class="fill" cx="12" cy="12" r="1.8"/><circle class="fill" cx="19" cy="12" r="1.8"/></svg>'
};
function feedRailHTML(item,{busy,gone}={}){
 const off=gone?' disabled':'';
 const b=(action,label,inner,extra)=>`<button type="button" class="feed-rail-btn" data-feed-action="${action}" aria-label="${label}"${extra}><span class="feed-rail-icon">${inner}</span><span class="feed-rail-label">${label}</span></button>`;
 return `<div class="feed-rail">${b('keep','Keep',FEED_ICONS.keep,` aria-pressed="${Boolean(item&&item.decision==='kept')}"${off}`)}${b('skip','Skip',FEED_ICONS.skip,` aria-pressed="${Boolean(item&&item.decision==='skipped')}"${off}`)}${b('edit','Edit',FEED_ICONS.edit,off)}${b('hook','Hook','<b class="feed-aa">Aa</b>',off)}${b('retake','New take',FEED_ICONS.retake,gone||busy?' disabled':'')}${b('more','More',FEED_ICONS.more,' aria-haspopup="menu"')}</div>`;
}
function feedMenuHTML({overlay,zones,all,phone,phoneConfirm,busy,gone}){
 return `<div class="feed-menu" role="menu" aria-label="More actions">
 <button type="button" role="menuitem" data-feed-action="export"${gone||busy?' disabled':''}>Export MP4</button>
 <button type="button" role="menuitem" data-feed-action="phone"${phone&&!busy?'':' disabled'} title="${phone?'Send this export to your phone':'Export this version first'}">${phoneConfirm?'Tap again to send':'Send to phone'}</button>
 <label class="feed-menu-check"><input type="checkbox" id="feed-all"${all?' checked':''}>Include reviewed</label>
 <div class="feed-menu-group"><span>Preview as</span><div class="feed-overlay-picker" role="group" aria-label="Platform overlay">${FEED_OVERLAYS.map(([value,label])=>`<button type="button" class="secondary" data-feed-overlay="${value}" aria-pressed="${overlay===value}">${label}</button>`).join('')}</div></div>
 <label class="feed-menu-check"><input type="checkbox" id="feed-zones"${zones?' checked':''}${overlay==='off'?' disabled':''}>Show safe zones</label>
 <p class="feed-menu-keys">${feedKeysHelp()}</p></div>`;
}
function feedFormat(mode){return mode==='stretchtok'?'StretchTok':mode==='giftok'?'GIFTok':mode&&mode!=='montage'?mode:'Montage'}
function feedCaptionHTML(item){
 return `<div class="feed-caption"><strong class="feed-caption-title">${esc(item.title||'Untitled draft')}</strong>${item.song?`<span class="feed-caption-song">♫ ${esc(item.song)}</span>`:''}<span class="feed-caption-format">${esc(feedFormat(item.mode))}</span><span class="feed-caption-job" id="feed-panel-job"></span></div>`;
}
function feedExportName(d){return d&&d.export&&d.export.revision===d.revision&&d.export.file?String(d.export.file).split('/').pop():''}
function feedPanel(){
 const state=feedState,panel=$('#feed-panel');if(!state||!panel)return;
 const item=state.items[state.current],position=$('#feed-position');
 if(position)position.textContent=item?`${state.current+1} of ${state.items.length}`:'';
 if(!item){panel.innerHTML='';return}
 const d=state.details.get(item.id),gone=Boolean(d&&(d.deleted||d.loadError)),phone=feedExportName(d),busy=Boolean(d&&feedJobActive(d.job));
 const overlay=feedStored('frameFeedOverlay','off'),zones=feedStored('frameFeedSafeZones','0')==='1';
 panel.innerHTML=`${item.decision?`<span class="feed-badge feed-hud-badge" data-decision="${esc(item.decision)}">${FEED_DECISION_LABEL[item.decision]}</span>`:''}
 ${feedRailHTML(item,{busy,gone:gone||!d})}${feedCaptionHTML(item)}
 ${state.menuOpen?feedMenuHTML({overlay,zones,all:state.all,phone,phoneConfirm:state.phoneConfirm===item.id,busy,gone:gone||!d}):''}
 ${state.hookEditing&&!gone?`<form class="feed-hook-sheet" id="feed-hook-form"><label>Hook<textarea id="feed-hook-input" rows="4" maxlength="500">${esc(item.hook||'')}</textarea></label><div class="feed-actions-row"><button class="primary" type="submit">Save and re-render</button><button class="secondary" type="button" id="feed-hook-cancel">Cancel</button></div></form>`:''}`;
 feedPanelJob();
 panel.querySelectorAll('[data-feed-action]').forEach(b=>b.onclick=e=>{e.stopPropagation();feedAction(b.dataset.feedAction)});
 panel.querySelectorAll('[data-feed-overlay]').forEach(b=>b.onclick=()=>{feedStore('frameFeedOverlay',b.dataset.feedOverlay);feedMountWindow(true);feedPanel()});
 const zonesBox=$('#feed-zones');if(zonesBox)zonesBox.onchange=e=>{feedStore('frameFeedSafeZones',e.target.checked?'1':'0');$('#review-feed').classList.toggle('show-safe-zones',e.target.checked)};
 const allBox=$('#feed-all');if(allBox)allBox.onchange=e=>openReviewFeed({recipe:state.recipe,all:e.target.checked});
 const form=$('#feed-hook-form');
 if(form){
  const input=$('#feed-hook-input');input.focus();input.setSelectionRange(input.value.length,input.value.length);
  input.onkeydown=e=>{if(e.key==='Escape'){e.preventDefault();e.stopPropagation();state.hookEditing=false;feedPanel()}else if(e.key==='Enter'&&(e.metaKey||e.ctrlKey)){e.preventDefault();form.requestSubmit()}};
  $('#feed-hook-cancel').onclick=()=>{state.hookEditing=false;feedPanel()};
  form.onsubmit=e=>{e.preventDefault();feedSaveHook(input.value)};
 }
}
function feedKeysHelp(){return '↓ J next · ↑ K previous · → Y keep · ← X skip · E edit · H hook · N new take · Esc close · double-tap keeps'}
function feedPanelJob(){
 const state=feedState,el=$('#feed-panel-job');if(!state||!el)return;
 const d=feedDetailAt(state.current);let text='';
 if(d&&!d.deleted&&!d.loadError){
  const job=d.job||{};
  // A card that's still rendering already says so on the video; this line is for exports and phone sends.
  if(feedJobActive(job)&&(job.kind==='export'||job.kind==='phone'))text=`${job.kind==='export'?'Exporting':'Sending to phone'} · ${Math.max(0,Math.floor(Date.now()/1000-(job.started_at||Date.now()/1000)))}s`;
  else if(feedExportName(d))text='Exported';
  else if(job.kind==='phone'&&job.phase==='complete')text=esc(job.stage||'Sent to phone');
 }
 if(el.innerHTML!==text)el.innerHTML=text;
}
function feedHeart(media){
 const heart=document.createElement('span');heart.className='feed-heart';heart.innerHTML=FEED_ICONS.keep;media.appendChild(heart);setTimeout(()=>heart.remove(),750);
}

/* Actions. */
function feedOnKey(e){
 const state=feedState;if(!state||e.metaKey||e.ctrlKey||e.altKey)return;
 const target=e.target,tag=target&&target.tagName;
 if(tag==='INPUT'||tag==='TEXTAREA'||tag==='SELECT'||(target&&target.isContentEditable))return;
 if(document.querySelector('dialog[open]'))return;
 const action=feedKey(e.key);if(!action)return;
 e.preventDefault();
 feedAction(action);
}
function feedAction(action){
 const state=feedState;if(!state)return;
 const i=state.current,item=state.items[i],d=item&&state.details.get(item.id),gone=!d||d.deleted||d.loadError;
 if(action==='next')return feedGo(i+1);
 if(action==='prev')return feedGo(i-1);
 if(action==='close'){if(state.menuOpen){state.menuOpen=false;feedPanel();return}return feedLeave()}
 if(action==='more'){state.menuOpen=!state.menuOpen;feedPanel();return}
 if(state.menuOpen&&action!=='phone'){state.menuOpen=false;feedPanel()}
 if(!item)return;
 if(action==='keep'||action==='skip'){if(!(d&&(d.deleted||d.loadError)))feedDecide(i,action==='keep'?'kept':'skipped');return}
 if(action==='edit'){if(!(d&&(d.deleted||d.loadError))){nav('create');openAssembly(item.id)}return}
 if(gone)return;
 if(action==='hook'){state.hookEditing=true;feedPanel();return}
 if(action==='retake')return feedRetake(i);
 if(action==='export')return feedExport(i);
 if(action==='phone')return feedPhone(i);
}
async function feedDecide(i,decision){
 const state=feedState,item=state.items[i],before=item.decision;
 try{await api('review/decide',{id:item.id,decision})}catch(error){
  if(state.closed)return;
  if(feedDraftGone(i,error)){toast('This draft was deleted.');if(state.current===i)feedGo(i+1);return}
  toast(error.message);return}
 if(state.closed)return;
 feedTally(before,-1);feedTally(decision,1);item.decision=decision;
 feedCounts();feedCardState(i);
 feedUndoBar(i,before,decision);
 if(state.current===i)feedGo(i+1);
}
function feedTally(decision,step){const c=feedState.counts,key=decision||'unreviewed';c[key]=Math.max(0,(c[key]||0)+step)}
function feedUndoBar(i,before,decision){
 const state=feedState,bar=$('#feed-undo'),item=state.items[i];if(!bar)return;
 clearTimeout(state.undoTimer);
 bar.innerHTML=`<span>${decision==='kept'?'Kept':'Skipped'} “${esc(item.title||'draft')}”</span><button class="text-button" id="feed-undo-button">Undo</button>`;
 bar.hidden=false;
 $('#feed-undo-button').onclick=async()=>{
  clearTimeout(state.undoTimer);bar.hidden=true;
  try{await api('review/undo',{id:item.id})}catch(error){toast(error.message);return}
  if(state.closed)return;
  feedTally(item.decision,-1);item.decision=null;feedTally(null,1);
  feedCounts();feedCardState(i);feedGo(i);if(state.current===i)feedPanel();
 };
 state.undoTimer=setTimeout(()=>{bar.hidden=true},5000);
}
async function feedSaveHook(text){
 const state=feedState,i=state.current,item=state.items[i],d=state.details.get(item.id);if(!d)return;
 try{
  const saved=await api('assembly/save',{id:item.id,revision:d.revision,changes:{hook:text}});
  if(state.closed)return;
  item.hook=saved.hook;state.hookEditing=false;
  toast('Hook saved. Re-rendering…');
 }catch(error){if(state.closed)return;if(feedDraftGone(i,error))return;toast(error.message);if(/changed/i.test(error.message))state.hookEditing=false}
 await feedLoadDetail(i,true);
}
async function feedRetake(i){
 const state=feedState,item=state.items[i],d=state.details.get(item.id);if(!d)return;
 try{await api('assembly/reroll',{id:item.id,revision:d.revision,indices:[0]});toast('New take. Rendering it now…')}
 catch(error){if(state.closed)return;if(feedDraftGone(i,error))return;toast(error.message)}
 if(!state.closed)await feedLoadDetail(i,true);
}
async function feedExport(i){
 const state=feedState,item=state.items[i],d=state.details.get(item.id);if(!d)return;
 try{const result=await api('assembly/job',{id:item.id,revision:d.revision,kind:'export'});if(state.closed)return;state.details.set(item.id,result);toast('Exporting the MP4…')}
 catch(error){if(state.closed)return;if(feedDraftGone(i,error))return;toast(error.message)}
 if(!state.closed){feedCardState(i);if(state.current===i)feedPanel();feedSchedulePoll()}
}
async function feedPhone(i){
 const state=feedState,item=state.items[i],name=feedExportName(state.details.get(item.id));if(!name)return;
 if(state.phoneConfirm!==item.id){state.phoneConfirm=item.id;feedPanel();clearTimeout(state.phoneTimer);state.phoneTimer=setTimeout(()=>{if(feedState===state){state.phoneConfirm=null;feedPanel()}},4000);return}
 state.phoneConfirm=null;clearTimeout(state.phoneTimer);
 try{
  const result=await api('schedule/phone',{exports:[name]});
  toast(result.failed.length?result.failed.map(row=>row.error).join(' '):'Preparing the phone copy. It sends as soon as it renders.');
 }catch(error){if(state.closed)return;if(feedDraftGone(i,error))return;toast(error.message)}
 if(!state.closed)feedLoadDetail(i,true);
}
function feedOnClick(e){
 const render=e.target.closest('[data-feed-render]');
 if(render){feedRetryRender(Number(render.dataset.feedRender));return}
 const more=e.target.closest('[data-feed-end]');
 if(more){const what=more.dataset.feedEnd;if(what==='back')feedLeave();else if(what==='all')openReviewFeed({recipe:feedState.recipe,all:true});else if(what==='top')feedGo(0);else if(what==='more'){feedState.more={phase:'idle'};feedMore()}return}
 const media=e.target.closest('.feed-media'),state=feedState;
 if(!media||!state)return;
 if(state.menuOpen){state.menuOpen=false;feedPanel();return}
 const now=Date.now();
 if(feedIsDoubleTap(state.lastTap,now)){clearTimeout(state.tapTimer);state.lastTap=0;feedHeart(media);feedAction('keep');return}
 state.lastTap=now;clearTimeout(state.tapTimer);
 const video=media.querySelector('video');
 state.tapTimer=setTimeout(()=>{if(!video)return;if(video.paused){video.muted=false;video.play().catch(()=>{})}else if(video.muted)video.muted=false;else video.pause()},260);
}

/* Near the end of a recipe batch: make 5 more, once per approach, and append them. */
async function feedMore(){
 const state=feedState;if(!state||!state.recipe||state.more.phase!=='idle')return;
 state.more={phase:'running',started:Date.now()/1000};
 feedEndCard();
 try{
  const job=await api('recipes/run',{id:state.recipe,count:5});
  if(state.closed)return;
  state.more.started=job.started||state.more.started;
 }catch(error){
  if(state.closed)return;
  // A run of this same recipe is already going (e.g. started from Create videos): follow it instead.
  const job=await api('recipes/job').catch(()=>null);
  if(state.closed)return;
  if(job&&job.phase==='running'&&job.recipe_id===state.recipe)state.more.started=job.started||state.more.started;
  else{state.more={phase:'error',message:error.message};feedEndCard();return}
 }
 feedEndCard();feedSchedulePoll();
}
async function feedPollMore(){
 const state=feedState;if(!state||state.more.polling)return;
 state.more.polling=true;
 let job;
 try{job=await api('recipes/job')}catch{state.more.polling=false;return}
 state.more.polling=false;
 if(state.closed||state.more.phase!=='running')return;
 if(job.phase==='running'){state.more.made=job.made;state.more.total=job.total;feedEndCard();return}
 let added=0;
 try{
  const result=await api('review/feed'+feedQuery(state));
  if(state.closed)return;
  const have=new Set(state.items.map(item=>item.id)),fresh=result.items.filter(item=>!have.has(item.id));
  feedAppend(fresh);added=fresh.length;state.counts=result.counts;feedCounts();
 }catch(error){toast(error.message)}
 state.more=added?{phase:'idle'}:{phase:'error',message:job.message||job.error||'The recipe made no new drafts.'};
 feedEndCard();
 if(added&&feedNeedsMore(state.current,state.items.length,state.recipe)&&state.current<state.items.length-1)feedMore();
}
function feedAppend(items){
 const state=feedState,end=document.querySelector('[data-feed-card="end"]');if(!items.length)return;
 const start=state.items.length;state.items.push(...items);
 if(end)end.insertAdjacentHTML('beforebegin',items.map((_,k)=>feedCardHTML(start+k)).join(''));
 // The reviewer was parked on the end card: the first new draft now sits where they are.
 feedMountWindow(false);feedPanel();
}
function feedEndCard(){
 const state=feedState,el=$('#feed-end');if(!state||!el)return;
 const more=state.more,left=state.items.filter(item=>!item.decision).length;
 let html;
 if(more.phase==='running'){
  const seconds=Math.max(0,Math.floor(Date.now()/1000-(more.started||Date.now()/1000)));
  html=`<span class="feed-spinner" aria-hidden="true"></span><h2>Making 5 more · ${seconds}s</h2><p>${more.total?`${more.made||0} of ${more.total} made. `:''}They’ll appear here as soon as the batch finishes.</p>`;
 }else if(more.phase==='error')html=`<h2>No more drafts made</h2><p>${esc(more.message)}</p><div class="feed-end-actions"><button class="secondary" data-feed-end="more">Try again</button><button class="secondary" data-feed-end="back">Back to drafts</button></div>`;
 else if(!left||!state.items.length)html=`<h2>Nothing left to review</h2><p>${state.items.length?'You’ve kept or skipped every draft here.':'Every draft has been reviewed.'}</p><div class="feed-end-actions">${state.all?'':'<button class="secondary" data-feed-end="all">Show reviewed too</button>'}<button class="primary" data-feed-end="back">Back to drafts</button></div>`;
 else html=`<h2>End of the feed</h2><p>${left} ${left===1?'draft is':'drafts are'} still unreviewed above.</p><div class="feed-end-actions"><button class="secondary" data-feed-end="top">Back to the top</button><button class="primary" data-feed-end="back">Back to drafts</button></div>`;
 if(el.innerHTML!==html)el.innerHTML=html;
}
