'use strict';
const icons={calendar:'<rect x="3" y="5" width="18" height="16" rx="2"/><path d="M7 3v4m10-4v4M3 10h18m-13 5h2m4 0h2"/>',audio:'<path d="M9 18V5l12-2v13M9 8l12-2"/><ellipse cx="6" cy="18" rx="3" ry="2"/><ellipse cx="18" cy="16" rx="3" ry="2"/>',library:'<rect x="3" y="3" width="7" height="7" rx="1"/><rect x="14" y="3" width="7" height="7" rx="1"/><rect x="3" y="14" width="7" height="7" rx="1"/><rect x="14" y="14" width="7" height="7" rx="1"/>',layers:'<path d="m12 3 10 5-10 5L2 8zM2 12l10 5 10-5M2 16l10 5 10-5"/>',plus:'<path d="M12 5v14M5 12h14"/>',shield:'<path d="M12 3 4 6v6c0 5 8 9 8 9s8-4 8-9V6z"/><path d="m8 12 3 3 5-6"/>',search:'<circle cx="10" cy="10" r="6"/><path d="m15 15 5 5"/>',play:'<path d="m9 5 11 7-11 7z"/>',arrow:'<path d="M5 12h14m-5-5 5 5-5 5"/>',back:'<path d="M19 12H5m5-5-5 5 5 5"/>',folder:'<path d="M3 7V5h6l2 3h10v12H3z"/>',film:'<rect x="3" y="3" width="18" height="18" rx="2"/><path d="M7 3v18M17 3v18M3 8h4M3 16h4M17 8h4M17 16h4"/>',close:'<path d="m6 6 12 12M6 18 18 6"/>',stop:'<rect x="6" y="6" width="12" height="12" rx="1"/>',check:'<path d="m5 12 4 4L19 6"/>',refresh:'<path d="M20 8a8 8 0 1 0 0 8M20 3v5h-5"/>'};
const icon=name=>`<svg viewBox="0 0 24 24" aria-hidden="true">${icons[name]||icons.film}</svg>`;
const $=s=>document.querySelector(s);
const esc=s=>String(s??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const clean=s=>String(s).replace(/_/g,' ');
const time=s=>{s=Math.max(0,Math.floor(s||0));return(s>=3600?Math.floor(s/3600)+':':'')+String(Math.floor(s/60)%60).padStart(2,'0')+':'+String(s%60).padStart(2,'0')};
const number=n=>Number(n||0).toLocaleString();
let modes=[],overrides={},library=[],videos=[],selected=new Set(),view='library',category='All videos',subcategory='All',search='',detail=null,detailTab='scenes',root='',profile='auto',device='cpu',status={phase:'idle',running:false,logs:[],records:[]},toastTimer;
const main=$('#main');
function hydrate(){document.querySelectorAll('[data-icon]').forEach(el=>el.innerHTML=icon(el.dataset.icon))}
function toast(text){$('#toast').textContent=text;$('#toast').classList.add('visible');clearTimeout(toastTimer);toastTimer=setTimeout(()=>$('#toast').classList.remove('visible'),7000)}
async function api(path,data){const response=await fetch('api/'+path,{method:data===undefined?'GET':'POST',headers:data===undefined?{}:{'Content-Type':'application/json'},body:data===undefined?undefined:JSON.stringify(data)});const body=await response.json();if(!response.ok)throw Error(body.error||'Something went wrong.');return body}
function removeFrameItem({title,description,label,route,id,payload={id},onRemoved}){
 const dialog=$('#remove-dialog'),form=dialog.querySelector('form');
 const confirmButton=$('#remove-confirm'),cancel=$('#remove-cancel'),progress=$('#remove-progress');
 $('#remove-title').textContent=title;
 $('#remove-description').textContent=description;
 $('#remove-error').textContent='';
 confirmButton.textContent=label;
 progress.hidden=true;
 cancel.onclick=()=>dialog.close();
 dialog.oncancel=e=>{if(confirmButton.disabled)e.preventDefault()};
 form.onsubmit=async e=>{
  e.preventDefault();
  if(confirmButton.disabled)return;
  confirmButton.disabled=cancel.disabled=true;
  progress.hidden=false;
  $('#remove-error').textContent='';
  const start=Date.now(),tick=()=>$('#remove-status').textContent=`Removing item · ${Math.floor((Date.now()-start)/1000)}s elapsed`;
  tick();
  const timer=setInterval(tick,500);
  try{
   const result=await api(route,payload);
   dialog.close();
   await onRemoved(result);
  }catch(error){
   if(dialog.open)$('#remove-error').textContent=error.message;
   else toast(error.message);
  }finally{
   clearInterval(timer);
   progress.hidden=true;
   confirmButton.disabled=cancel.disabled=false;
  }
 };
 dialog.showModal();
 cancel.focus();
}
const librarySources=new Map();
// Source folders filed under an aesthetic without moving files (output/bank-aesthetics.json).
let bankAesthetics={};
// This machine's setup (api/config): library folder, exports folder, TikTok handle, tour flag.
let frameConfig={library:'',library_name:'Frame Library',exports:'',tiktok_account:'',tour_completed:true};
function folderCategories(source,fallback){
 const label=value=>clean(value).replace(/^!+/,'').replace(/^./,c=>c.toUpperCase());
 const path=String(source||''),mapped=Object.keys(bankAesthetics).map(folder=>folder.replace(/\/+$/,'')+'/').filter(folder=>path.startsWith(folder)).sort((a,b)=>b.length-a.length)[0];
 if(mapped){const rest=path.slice(mapped.length).split('/').filter(Boolean).slice(0,-1);return [label(bankAesthetics[mapped.slice(0,-1)]),label(rest[0]||'General')]}
 const directories=String(source||'').split('/').filter(Boolean).slice(0,-1);
 const garage=directories.indexOf(frameConfig.library_name);
 const imported=directories.lastIndexOf('youtube-sources');
 if(imported>=0&&directories[imported-1]==='output'){
  const aesthetic=directories[imported+1]||fallback||'Other';
  return [aesthetic,'YouTube'];
 }
 const folders=garage>=0?directories.slice(garage+1):directories.slice(-2);
 return [label(folders[0]||fallback||'Other'),label(folders[1]||'General')];
}
async function refreshLibrary(){
 library=await api('library');
 await Promise.all(library.map(async item=>{
  // Compatibility with the running server until the current movie finishes.
  let source=item.source||librarySources.get(item.id);
  if(!source){try{source=(await api('detail/'+item.id)).source;librarySources.set(item.id,source)}catch(e){console.warn(e.message)}}
  [item.parent,item.child]=folderCategories(source,item.category);
 }));
 $('#library-count').textContent=library.length;
}
function libraryMatches(item){return (category==='All videos'||item.parent===category)&&(subcategory==='All'||item.child===subcategory)&&[item.name,item.category,item.parent,item.child,item.batch].join(' ').toLowerCase().includes(search.toLowerCase())}
function nav(next){if(typeof reviewFeedOpen!=='undefined'&&reviewFeedOpen)closeReviewFeed();if(view==='audio'&&next!=='audio'&&typeof stopAudioView==='function')stopAudioView();document.querySelectorAll('main video, main audio').forEach(m=>m.pause());view=next;detail=null;document.querySelectorAll('.nav-item').forEach(el=>el.classList.toggle('active',el.dataset.view===next));$('#breadcrumb').textContent=next==='library'?'Clip library':next==='bank'?'Clip banks':next==='audio'?'Audio library':next==='create'?'Create videos':next==='hooks'?'Hooks':next==='schedule'?'Schedule':'Clipping queue';render()}
function render(){main.classList.remove('assembly-editing');if(detail)renderDetail();else if(view==='queue')renderQueue();else if(view==='bank')renderBank();else if(view==='schedule')openSchedule();else if(view==='create'||view==='hooks')renderAssembly();else if(view==='review'&&typeof renderReviewFeed==='function'&&reviewFeedOpen)renderReviewFeed();else if(view==='audio'){if(typeof renderAudio==='function')renderAudio();else main.innerHTML='<div class="empty"><h2>Audio library is ready for the next app restart</h2><p>Let the clipping queue finish before reopening Frame to load the new audio backend.</p></div>'}else renderLibrary();hydrate()}
function header(eyebrow,title,description,action=''){return `<section class="page-heading"><div><span class="eyebrow">${eyebrow}</span><h1>${title}</h1><p>${description}</p></div>${action}</section>`}
let bankClips=[],bankCollections=[],bankLoaded=false,bankCollection='all',bankSource='all',bankParent='All',bankChild='All',bankSearch='',bankTag='',bankSelected=new Set(),bankLimit=48,bankTarget='';
let bankTagJob={phase:'idle'},bankTagTimer,bankTagRequest=false;
let bankSort=(()=>{try{return localStorage.getItem('frameBankSort')}catch{return null}})()||'newest';
// Clips carry their export time (Unix seconds); newest/oldest sorts section the grid by day.
const bankDay=c=>{if(!c.created)return'';const d=new Date(c.created*1000);return d.getFullYear()+'-'+(d.getMonth()+1)+'-'+d.getDate()};
function bankDayLabel(created){
 if(!created)return'Date unknown';
 const d=new Date(created*1000),today=new Date();today.setHours(0,0,0,0);
 const days=Math.round((today-new Date(d.getFullYear(),d.getMonth(),d.getDate()))/864e5);
 const date=d.toLocaleDateString(undefined,{weekday:'short',day:'numeric',month:'short',year:d.getFullYear()===today.getFullYear()?undefined:'numeric'});
 return days===0?'Today · '+date:days===1?'Yesterday · '+date:date;
}
const bankCreated=c=>c.created?new Date(c.created*1000).toLocaleString(undefined,{day:'numeric',month:'short',hour:'2-digit',minute:'2-digit'}):'';
function sortBankClips(clips){
 if(bankSort==='source')return clips;
 const sign=bankSort==='oldest'?1:-1;
 // Stable: clips from one export keep their scene order within the day.
 return clips.map((c,i)=>[c,i]).sort(([a,i],[b,j])=>(!a.created-!b.created)||(a.created&&b.created&&a.created!==b.created?sign*(a.created-b.created):0)||i-j).map(([c])=>c);
}
const bankTagging=()=>['queued','running'].includes(bankTagJob.phase);
function renderBankTagJob(){
 const area=$('#bank-tagging-status'),button=$('#auto-tag-clips');
 if(!area||!button||view!=='bank')return;
 const job=bankTagJob,active=bankTagging(),elapsed=Math.max(0,Math.floor((Number(job.finished_at||Date.now()/1000)-Number(job.started_at||0))));
 button.disabled=active||bankTagRequest||!bankScope().length;
 for(const id of ['#auto-tag-selected','#transcribe-bank-selected']){
  const selectedButton=$(id);if(selectedButton)selectedButton.disabled=active||bankTagRequest;
 }
 area.hidden=job.phase==='idle';
 const progress=active?(job.total?'<progress value="'+job.done+'" max="'+job.total+'" aria-label="Clips checked"></progress>':'<progress aria-label="Clip processing progress"></progress>'):'';
 area.innerHTML=area.hidden?'':`<div><span role="status">${esc(job.cancel_requested&&active?'Cancelling…':job.stage)}${job.total?' · '+number(job.done)+' / '+number(job.total)+' checked':''} · ${time(elapsed)} elapsed</span>${progress}</div>${active?`<button type="button" id="cancel-clip-tagging" class="secondary" ${job.cancel_requested?'disabled':''}>Cancel</button>`:''}`;
 if(active)$('#cancel-clip-tagging').onclick=()=>changeBankTagJob('bank/tag-cancel',{});
}
function receiveBankTagJob(job){
 bankTagJob=job;
 renderBankTagJob();
 clearTimeout(bankTagTimer);
 if(bankTagging())bankTagTimer=setTimeout(pollBankTagJob,1200);
}
// A tag job can start outside this window (another window, a recipe, a script): look for one now and then.
let bankTagChecked=0;
function checkBankTagJob(){
 if(bankTagging()||bankTagRequest||Date.now()-bankTagChecked<5000)return;
 bankTagChecked=Date.now();
 api('bank/tag-job').then(job=>{if(!bankTagRequest&&!bankTagging())receiveBankTagJob(job)}).catch(()=>{});
}
async function pollBankTagJob(){
 if(bankTagRequest){bankTagTimer=setTimeout(pollBankTagJob,1200);return}
 try{
  const job=await api('bank/tag-job');
  if(bankTagRequest)return;
  receiveBankTagJob(job);
  if(!bankTagging()){
   bankLoaded=false;
   if(view==='bank')await loadBank(true);
  }
 }catch(error){
  if(bankTagging())bankTagTimer=setTimeout(pollBankTagJob,2400);
 }
}
async function changeBankTagJob(route,data){
 if(bankTagRequest)return;
 bankTagRequest=true;
 renderBankTagJob();
 try{receiveBankTagJob(await api(route,data))}
 catch(error){toast(error.message)}
 finally{bankTagRequest=false;renderBankTagJob()}
}
let youtubeJob={phase:'idle'},youtubeTimer;
function renderYoutubeJob(){
 const status=$('#youtube-import-status');
 if(!status||view!=='bank')return;
 const active=youtubeJob.phase==='running';
 $('#youtube-import-submit').disabled=active;
 $('#youtube-import-cancel').hidden=!active||youtubeJob.cancellable===false;
 $('#youtube-import-cancel').disabled=Boolean(youtubeJob.cancel_requested);
 status.hidden=youtubeJob.phase==='idle';
 if(status.hidden)return;
 const elapsed=time(Math.max(0,Math.floor((youtubeJob.finished_at||Date.now()/1000)-youtubeJob.started_at)));
 const progress=active?(youtubeJob.percent==null?'<progress aria-label="YouTube import progress"></progress>':
  `<progress aria-label="YouTube import progress" max="100" value="${youtubeJob.percent}"></progress>`):'';
 const queue=youtubeJob.queue;
 const record=queue?.records.find(r=>r.source===youtubeJob.source);
 const current=queue&&record?renderStageProgress(stageProgress(queue,record)):progress;
 status.innerHTML=`<span role="status">${esc(youtubeJob.stage)} · ${elapsed} elapsed</span>${current}`;
}
function receiveYoutubeJob(job){
 youtubeJob=job;
 renderYoutubeJob();
 clearTimeout(youtubeTimer);
 if(job.phase==='running')youtubeTimer=setTimeout(async()=>{
  try{
   const next=await api('bank/youtube');
   receiveYoutubeJob(next);
   if(next.phase==='complete'){
    bankLoaded=false;assemblyLoaded=false;invalidateAssemblyCatalog();
    if(view==='bank')await loadBank(true);
   }
  }catch{receiveYoutubeJob(youtubeJob)}
 },1000);
}
function sourceBanks(){const banks=new Map();for(const clip of bankClips){if(!banks.has(clip.source_id))banks.set(clip.source_id,{id:clip.source_id,name:clip.source_name,count:0});banks.get(clip.source_id).count++}return [...banks.values()]}
function bankScope(collection=bankCollections.find(c=>c.id===bankCollection)){
 const members=collection?new Set(collection.clips):null;
 return bankClips.filter(c=>(bankSource==='all'||c.source_id===bankSource)&&(!members||members.has(c.id)));
}
function bankResults(){
 const query=bankSearch.toLowerCase().trim();
 const tagOnly=query.startsWith('tag:');
 const term=tagOnly?query.slice(4).trim():query;
 return sortBankClips(bankScope().filter(c=>{
  if((bankParent!=='All'&&c.parent!==bankParent)||(bankChild!=='All'&&c.child!==bankChild)||(bankTag&&!c.tags?.includes(bankTag)))return false;
  if(tagOnly)return !term||c.tags?.some(tag=>tag.toLowerCase().includes(term));
  return [c.title,c.source_name,c.parent,c.child,...(c.tags||[])].join(' ').toLowerCase().includes(term);
 }));
}
function missingCollectionClips(){const collection=bankCollections.find(c=>c.id===bankCollection),available=new Set(bankClips.map(c=>c.id));return collection?collection.clips.filter(id=>!available.has(id)).length:0}
async function loadBank(quiet=false){
 if(quiet!==true)main.innerHTML='<div class="loading">Opening your saved clips…</div>';
 try{
  const [clips,collections,job,download]=await Promise.all([api('bank'),api('collections'),api('bank/tag-job').catch(()=>bankTagJob),api('bank/youtube').catch(()=>youtubeJob)]);
  bankClips=clips;bankCollections=collections;receiveYoutubeJob(download);
  bankClips.forEach(c=>[c.parent,c.child]=folderCategories(c.source,c.category));
  bankLoaded=true;
  if(!bankTagRequest)receiveBankTagJob(job);
  if(view==='bank')renderBank();
 }
 catch(e){if(view==='bank'){main.innerHTML='<div class="empty"><h2>Could not open clip banks</h2><p>'+esc(e.message)+'</p><button class="secondary" id="retry-bank">Try again</button></div>';$('#retry-bank').onclick=loadBank}}
}
function resetBankSelection(){bankSelected.clear();bankLimit=48}
function renderBank(){
 if(!bankLoaded){loadBank();return}
 checkBankTagJob();
 const banks=sourceBanks(),collection=bankCollections.find(c=>c.id===bankCollection);
 const source=banks.find(b=>b.id===bankSource);
 if(!source)bankSource='all';
 if(!collection)bankCollection='all';
 const scoped=bankScope(collection),parents=[...new Set(scoped.map(c=>c.parent))];
 if(!parents.includes(bankParent)){bankParent='All';bankChild='All'}
 const children=bankParent==='All'?[]:[...new Set(scoped.filter(c=>c.parent===bankParent).map(c=>c.child))];
 if(!children.includes(bankChild))bankChild='All';
 const tags=[...new Set(scoped.flatMap(c=>c.tags||[]))].sort((a,b)=>a.localeCompare(b));
 if(!tags.includes(bankTag))bankTag='';
 const aesthetics=[...new Set([...bankClips,...library].map(c=>c.parent).filter(Boolean))].sort((a,b)=>a.localeCompare(b));
 const title=collection?.name||(source?clean(source.name):'All saved clips'),missing=missingCollectionClips();
 main.innerHTML=`<div class="bank-page"><section class="page-heading bank-heading"><div><h1>Clip banks</h1><p>Source banks group clips by original video. Collections are groups you create from saved clips.</p></div><div class="bank-heading-actions"><button class="primary" id="open-youtube-import" aria-controls="youtube-import">YouTube clipping</button><button class="secondary" id="auto-tag-clips">Auto-tag clips</button><button class="secondary" id="refresh-bank">${icon('refresh')}Refresh clips</button></div></section>
 <div class="bank-tagging-status" id="bank-tagging-status" hidden></div>
 <details class="bank-disclosure" id="youtube-import" ${youtubeJob.phase==='running'?'open':''}><summary class="secondary">Import from YouTube</summary>
 <form id="youtube-import-form">
  <label class="bank-field">YouTube URL<input id="youtube-url" type="url" required placeholder="https://www.youtube.com/watch?v=…"></label>
  <label class="bank-field">Aesthetic<select id="youtube-aesthetic" required><option value="" disabled selected>Choose an aesthetic</option>${aesthetics.map(name=>`<option value="${esc(name)}">${esc(name)}</option>`).join('')}<option value="__new__">Create an aesthetic</option></select></label>
  <label class="bank-field" id="youtube-name-field" hidden>New aesthetic name<input id="youtube-name" maxlength="80"></label>
  <label class="bank-field">Clipping style<select id="youtube-profile"><option value="auto">Suggested for this video</option>${modes.map(m=>`<option value="${esc(m.id)}">${esc(m.label)}</option>`).join('')}</select></label>
  <label><input type="checkbox" id="youtube-audio"> Include audio</label>
  <label><input type="checkbox" id="youtube-best"> Best quality · up to 4K (larger files, slower to clip)</label>
  <label><input type="checkbox" id="youtube-trash"> Move original to Trash after verifying clips</label>
  <div class="bank-actions"><button class="primary" id="youtube-import-submit">Download and clip</button><button class="secondary" type="button" id="youtube-import-cancel" hidden>Cancel</button></div>
 </form></details>
 <div class="bank-tagging-status" id="youtube-import-status" hidden></div>
 ${typeof gifImportHTML==='function'?gifImportHTML(aesthetics):''}${typeof gifInboxShellHTML==='function'?gifInboxShellHTML():''}
 <div class="bank-scope">
  <label class="bank-field">Source bank<select id="source-bank"><option value="all">All source banks (${number(banks.length)})</option>${banks.map(b=>`<option value="${esc(b.id)}" ${b.id===bankSource?'selected':''}>${esc(clean(b.name))} (${number(b.count)})</option>`).join('')}</select></label>
  <label class="bank-field">Collection<select id="bank-collection"><option value="all">All saved clips</option>${bankCollections.map(c=>`<option value="${esc(c.id)}" ${c.id===bankCollection?'selected':''}>${esc(c.name)} (${number(c.clips.length)})</option>`).join('')}</select></label>
  <label class="bank-field">Tag<select id="bank-tag"><option value="">All tags</option>${tags.map(tag=>`<option value="${esc(tag)}" ${tag===bankTag?'selected':''}>${esc(tag)}</option>`).join('')}</select></label>
  <details class="bank-disclosure"><summary class="secondary">${icon('plus')}New collection</summary><form id="create-collection"><label class="bank-field" for="collection-name">Collection name<input id="collection-name" maxlength="80" required placeholder="Name your collection"></label><button class="primary" type="submit">Create</button></form></details>
 </div>
 <section class="bank-results" aria-labelledby="bank-scope-title">
 <div class="bank-results-heading"><div><h2 id="bank-scope-title">${esc(title)}</h2><p id="bank-result-count" role="status"></p></div>
 ${collection?`<details class="bank-disclosure bank-manage"><summary class="secondary">Manage collection</summary><form id="rename-collection"><label class="bank-field" for="rename-name">Collection name<input id="rename-name" maxlength="80" value="${esc(collection.name)}" required></label><div class="bank-actions"><button class="secondary" type="submit">Save name</button><button type="button" class="text-button danger-text" id="delete-collection">Delete collection</button></div></form></details>`:''}</div>
 ${missing?`<p class="bank-unavailable">${number(missing)} saved ${missing===1?'clip is':'clips are'} unavailable. Connect the source drive and refresh.</p>`:''}
 <div class="filterbar bank-filters"><div class="tabs" aria-label="Clip folders">${parents.length>1||bankParent!=='All'||scoped.some(c=>c.child!=='General')?['All',...parents].map(p=>`<button class="tab ${bankParent===p?'active':''}" data-bank-parent="${esc(p)}" aria-pressed="${bankParent===p}">${esc(p==='All'?'All folders':p)}</button>`).join(''):''}</div><div class="bank-filter-tools"><label class="bank-sort">Sort<select id="bank-sort">${[['newest','Newest first'],['oldest','Oldest first'],['source','Source order']].map(([v,l])=>`<option value="${v}" ${bankSort===v?'selected':''}>${l}</option>`).join('')}</select></label><label class="search">${icon('search')}<input id="bank-search" aria-label="Search saved clips" placeholder="Search clips or sources…" value="${esc(bankSearch)}"></label></div></div>
 ${children.length?`<div class="subfilters" aria-label="${esc(bankParent)} subfolders"><span>${esc(bankParent)}</span><div class="tabs">${['All',...children].map(c=>`<button class="tab ${bankChild===c?'active':''}" data-bank-child="${esc(c)}" aria-pressed="${bankChild===c}">${esc(c==='All'?'All '+bankParent:c)}</button>`).join('')}</div></div>`:''}
 <div id="bank-selection"></div><div class="bank-browse-actions"><button class="text-button" id="bank-select-visible">${bankTag?'Select all matching':'Select visible'}</button><button class="text-button" id="bank-clear">Clear selection</button></div><div id="bank-grid" class="grid"></div><div class="bank-more"><button class="secondary" id="bank-more">Show more clips</button></div></section></div>`;
 $('#open-youtube-import').onclick=()=>{
  $('#youtube-import').open=true;
  $('#youtube-url').focus();
 };
 const youtubeAesthetic=$('#youtube-aesthetic'),youtubeName=$('#youtube-name');
 youtubeAesthetic.onchange=()=>{
  youtubeName.required=youtubeAesthetic.value==='__new__';
  $('#youtube-name-field').hidden=!youtubeName.required;
 };
 youtubeAesthetic.onchange();
 renderYoutubeJob();
 if(typeof bindGifImport==='function')bindGifImport();
 if(typeof bindGifInbox==='function')bindGifInbox(aesthetics);
 $('#youtube-import-form').onsubmit=async event=>{
  event.preventDefault();
  const button=$('#youtube-import-submit');button.disabled=true;
  try{
   receiveYoutubeJob(await api('bank/youtube',{url:$('#youtube-url').value,aesthetic:youtubeName.required?youtubeName.value:youtubeAesthetic.value,profile:$('#youtube-profile').value,audio:$('#youtube-audio').checked,quality:$('#youtube-best').checked?'best':'standard',trash_source:$('#youtube-trash').checked}));
  }catch(error){toast(error.message);button.disabled=false}
 };
 $('#youtube-import-cancel').onclick=async()=>{
  try{receiveYoutubeJob(await api('bank/youtube-cancel',{}))}
  catch(error){toast(error.message)}
 };
 $('#auto-tag-clips').onclick=()=>changeBankTagJob('bank/tag-job',{source:source?.id,collection:collection?.id});
 $('#bank-tag').onchange=e=>{bankTag=e.target.value;resetBankSelection();renderBankGrid()};
 renderBankTagJob();
 $('#source-bank').onchange=e=>{bankSource=e.target.value;bankCollection='all';bankParent='All';bankChild='All';bankSearch='';bankTag='';resetBankSelection();renderBank()};
 $('#refresh-bank').onclick=()=>{resetBankSelection();bankLoaded=false;loadBank()};
 $('#bank-collection').onchange=e=>{bankCollection=e.target.value;bankSource='all';bankParent='All';bankChild='All';bankSearch='';bankTag='';resetBankSelection();renderBank()};
 $('#create-collection').onsubmit=async e=>{e.preventDefault();const button=e.target.querySelector('button');button.disabled=true;try{const c=await api('collections',{name:$('#collection-name').value});bankCollections.push(c);bankCollection=c.id;bankSource='all';bankParent='All';bankChild='All';bankSearch='';bankTag='';resetBankSelection();renderBank();toast('Collection created. Select clips in All saved clips to add them.')}catch(error){toast(error.message);button.disabled=false}};
 if(collection)$('#rename-collection').onsubmit=async e=>{e.preventDefault();try{const updated=await api('collections',{id:collection.id,name:$('#rename-name').value});bankCollections=bankCollections.map(c=>c.id===updated.id?updated:c);renderBank();toast('Collection renamed.')}catch(error){toast(error.message)}};
 if(collection)$('#delete-collection').onclick=()=>removeFrameItem({
  title:'Delete this collection?',description:`“${collection.name}” and its saved membership will be removed. Its clips will stay in their banks.`,
  label:'Delete collection',route:'collections/delete',id:collection.id,onRemoved:()=>{
   bankCollections=bankCollections.filter(c=>c.id!==collection.id);
   assemblyLoaded=false;invalidateAssemblyCatalog();bankCollection='all';bankParent='All';bankChild='All';bankSearch='';bankTag='';resetBankSelection();renderBank();toast('Collection deleted.');
  }
 });
 document.querySelectorAll('[data-bank-parent]').forEach(el=>el.onclick=()=>{bankParent=el.dataset.bankParent;bankChild='All';resetBankSelection();renderBank()});
 document.querySelectorAll('[data-bank-child]').forEach(el=>el.onclick=()=>{bankChild=el.dataset.bankChild;resetBankSelection();renderBank()});
 $('#bank-sort').onchange=e=>{bankSort=e.target.value;try{localStorage.setItem('frameBankSort',bankSort)}catch{}resetBankSelection();renderBankGrid()};
 $('#bank-search').oninput=e=>{bankSearch=e.target.value;resetBankSelection();renderBankGrid()};
 $('#bank-select-visible').onclick=()=>{const matches=bankResults();(bankTag?matches:matches.slice(0,bankLimit)).forEach(c=>bankSelected.add(c.id));renderBankGrid()};$('#bank-clear').onclick=()=>{bankSelected.clear();renderBankGrid()};
 $('#bank-more').onclick=()=>{bankLimit+=48;renderBankGrid()};renderBankGrid();
}
function renderBankGrid(){
 const results=bankResults(),shown=results.slice(0,bankLimit);
 const filtered=bankSearch.trim()||bankParent!=='All'||bankTag;
 const emptyTitle=filtered?'No matching clips':bankCollection!=='all'?'No available clips in this collection':'No exported clips';
 const emptyMessage=filtered?'Clear filters to see more clips.':bankCollection!=='all'?'Select clips from All saved clips and add them to this collection.':'Export clips from a source video to start its bank.';
 $('#bank-result-count').textContent=`${number(results.length)} ${results.length===1?'clip':'clips'}${results.length>shown.length?' · showing '+number(shown.length):''}`;
 $('#bank-select-visible').disabled=!shown.length;
 const dayCounts=new Map();if(bankSort!=='source')results.forEach(c=>{const k=bankDay(c);dayCounts.set(k,(dayCounts.get(k)||0)+1)});
 let lastDay=null;
 const dayHeading=c=>{if(bankSort==='source')return'';const k=bankDay(c);if(k===lastDay)return'';lastDay=k;const n=dayCounts.get(k);return`<h3 class="bank-day">${esc(bankDayLabel(c.created))}<span>${number(n)} ${n===1?'clip':'clips'}</span></h3>`};
 $('#bank-grid').innerHTML=shown.length?shown.map(c=>dayHeading(c)+`<article class="bank-card"><button class="media-card" data-bank-preview="${esc(c.id)}"><div class="cover">${c.cover?`<img src="${esc(c.cover)}" alt="" loading="lazy">`:`<span class="bank-cover-placeholder">${icon('film')}</span>`}<span class="cover-time">${c.duration.toFixed(1)}s</span><span class="cover-play">${icon('play')}</span></div><div class="bank-card-caption"><h3 class="card-title">${esc(c.title)}</h3><p class="bank-source">${esc(clean(c.source_name))} <span>· ${time(c.start)}</span></p><p class="bank-folder">${esc(c.parent)} / ${esc(c.child)}</p>${c.created?`<p class="bank-created"><time datetime="${new Date(c.created*1000).toISOString()}">${esc(bankCreated(c))}</time></p>`:''}${c.tags?.length?`<span class="bank-tags">${c.tags.map(tag=>`<span>${esc(tag)}</span>`).join('')}</span>`:''}</div></button><label class="bank-check"><input type="checkbox" data-bank-select="${esc(c.id)}" ${bankSelected.has(c.id)?'checked':''}><span class="sr-only">Select ${esc(c.title)}</span></label></article>`).join(''):`<div class="empty bank-empty"><h3>${emptyTitle}</h3><p>${emptyMessage}</p>${filtered||bankCollection!=='all'?`<button class="secondary" id="bank-reset-results">${filtered?'Clear filters':'Browse all saved clips'}</button>`:''}</div>`;
 if($('#bank-reset-results'))$('#bank-reset-results').onclick=()=>{
  if(!filtered)bankCollection='all';
  bankParent='All';bankChild='All';bankSearch='';bankTag='';resetBankSelection();renderBank();
 };
 $('#bank-more').hidden=shown.length>=results.length;
 document.querySelectorAll('[data-bank-select]').forEach(el=>el.onchange=()=>{el.checked?bankSelected.add(el.dataset.bankSelect):bankSelected.delete(el.dataset.bankSelect);renderBankSelection()});
 document.querySelectorAll('[data-bank-preview]').forEach(el=>el.onclick=()=>openBankClip(el.dataset.bankPreview));renderBankSelection();
}
function renderBankSelection(){
 if(!bankCollections.some(c=>c.id===bankTarget))bankTarget=bankCollections[0]?.id||'';
 const collection=bankCollections.find(c=>c.id===bankCollection);
 $('#bank-clear').disabled=!bankSelected.size;
 $('#bank-selection').innerHTML=bankSelected.size?`<div class="bank-selection"><b>${bankSelected.size} selected</b><button class="primary" id="assemble-bank-clips">Create video</button><button class="secondary" id="auto-tag-selected" ${bankTagging()||bankTagRequest?'disabled':''}>Auto-tag selected</button><button type="button" class="secondary" id="transcribe-bank-selected" ${bankTagging()||bankTagRequest?'disabled':''}>Transcribe selected</button><button type="button" class="text-button danger-text" id="delete-bank-selected">Delete selected</button><label class="bank-field">Add to collection<select id="bank-target">${bankCollections.map(c=>`<option value="${c.id}" ${c.id===bankTarget?'selected':''}>${esc(c.name)}</option>`).join('')}</select></label><button class="secondary" id="add-bank-clips" ${bankCollections.length?'':'disabled'}>Add clips</button>${collection?'<button class="secondary" id="remove-bank-clips">Remove from this collection</button>':''}${!bankCollections.length?'<span class="helper">Create a collection above first.</span>':''}</div>`:'';
 if($('#assemble-bank-clips'))$('#assemble-bank-clips').onclick=()=>startAssembly({clips:[...bankSelected]});
 const selectedTagButton=$('#auto-tag-selected');
 if(selectedTagButton)selectedTagButton.onclick=()=>changeBankTagJob('bank/tag-job',{clips:[...bankSelected]});
 const transcribeButton=$('#transcribe-bank-selected');
 if(transcribeButton)transcribeButton.onclick=()=>changeBankTagJob('bank/transcribe-selected',{clips:[...bankSelected]});
 const deleteButton=$('#delete-bank-selected');
 if(deleteButton)deleteButton.onclick=()=>{
  const clips=[...bankSelected];
  removeFrameItem({
   title:`Move ${clips.length} selected clips to Trash?`,
   description:'Selected clips will move to macOS Trash. Original videos and clips used in drafts stay on your drive.',
   label:'Move clips to Trash',route:'bank/delete-selected',payload:{clips},
   onRemoved:async result=>{
    for(const id of result.deleted)bankSelected.delete(id);
    if(result.deleted.length){
     assemblyLoaded=false;invalidateAssemblyCatalog();bankLoaded=false;
     if(view==='bank')await loadBank(true);
    }
    const failure=result.failed[0]?.error;
    toast(`${result.deleted.length} moved to Trash${failure?` · ${result.failed.length} skipped · ${failure}`:''}`);
   }
  });
 };
 if($('#bank-target'))$('#bank-target').onchange=e=>bankTarget=e.target.value;
 const save=async(id,operation)=>{try{const updated=await api('collections',{id,[operation]:[...bankSelected]});bankCollections=bankCollections.map(c=>c.id===updated.id?updated:c);bankSelected.clear();renderBank();toast(operation==='add'?'Clips added. Media stays in place.':'Clips removed from this collection. Media stays saved.')}catch(e){toast(e.message)}};
 if($('#add-bank-clips'))$('#add-bank-clips').onclick=()=>save($('#bank-target').value,'add');
 if($('#remove-bank-clips'))$('#remove-bank-clips').onclick=()=>save(bankCollection,'remove');
}
function openBankClip(id){
 const clip=bankClips.find(c=>c.id===id);
 if(!clip)return;
 $('#preview-title').textContent=clip.title;
 $('#preview-media').innerHTML=`<video id="scene-video" src="${clip.clip}" controls autoplay playsinline></video>`;
 $('#preview-caption').textContent=clean(clip.source_name)+' · '+clip.duration.toFixed(1)+'s · Saved export with original audio';
 const actions=$('#preview-actions');
 actions.hidden=false;
 actions.innerHTML=`<form class="bank-tag-editor" id="edit-clip-tags">
 <label class="bank-field">Tags<input id="clip-tags-input" value="${esc((clip.tags||[]).join(', '))}" placeholder="e.g. nfl, celebration dance" maxlength="600" aria-describedby="clip-tags-help"></label>
 <button class="secondary" type="submit">Save tags</button>
 <small id="clip-tags-help">Separate tags with commas.</small><span id="clip-tags-status" role="status"></span>
 </form><button type="button" id="delete-bank-clip" class="text-button danger-text">Delete clip</button><button type="button" id="show-bank-transcript" class="secondary">Show transcript</button><div id="bank-transcript" hidden></div>`;
 $('#edit-clip-tags').onsubmit=async e=>{
  e.preventDefault();
  const button=e.target.querySelector('button'),message=$('#clip-tags-status');
  button.disabled=true;message.textContent='Saving…';
  try{
   const result=await api('bank/tags',{id,tags:$('#clip-tags-input').value.split(',').map(tag=>tag.trim()).filter(Boolean)});
   const current=bankClips.find(c=>c.id===id);if(current)current.tags=result.tags;
   if(view==='bank')renderBank();
   if(message===$('#clip-tags-status')){
    $('#clip-tags-input').value=result.tags.join(', ');message.textContent='Tags saved.';
   }
  }catch(error){message.textContent=error.message}
  finally{button.disabled=false}
 };
 $('#show-bank-transcript').onclick=async()=>{
  const pane=$('#bank-transcript');
  pane.hidden=false;pane.textContent='Opening transcript…';
  try{
   const result=await api('bank/transcript/'+id);
   if(result.no_audio){pane.textContent='This clip has no audio track.';return}
   if(!result.segments){pane.textContent='Select this clip in Clip Banks and choose Transcribe selected.';return}
   if(!result.segments.length){pane.textContent='No speech was detected.';return}
   const transcript=result.segments.map(line=>time(line.start)+'  '+line.text).join('\n');
   pane.innerHTML='<textarea aria-label="Clip transcript" readonly rows="6"></textarea>';
   pane.querySelector('textarea').value=transcript;
  }catch(error){pane.textContent=error.message}
 };
 $('#delete-bank-clip').onclick=()=>removeFrameItem({
  title:'Move this clip to Trash?',description:`“${clip.title}” will be removed from the clip bank and moved to macOS Trash. The original video will stay on its drive.`,
  label:'Move clip to Trash',route:'bank/delete',id,onRemoved:async()=>{
   closePreview();bankSelected.delete(id);assemblyLoaded=false;invalidateAssemblyCatalog();bankLoaded=false;
   if(view==='bank')await loadBank();
   toast('Clip moved to Trash.');
  }
 });
 $('#preview-dialog').showModal();
}

function renderLibrary(){
 const categories=['All videos',...new Set(library.map(i=>i.parent))];
 if(!categories.includes(category)){category='All videos';subcategory='All'}
 const children=category==='All videos'?[]:[...new Set(library.filter(i=>i.parent===category).map(i=>i.child))];
 if(subcategory!=='All'&&!children.includes(subcategory))subcategory='All';
 main.innerHTML=header('THE CUTTING ROOM','Your footage. A little more organized.','Every source, scene, and shotlist. All in one place.',`<button class="primary" id="add-videos">${icon('plus')}Add videos</button>`)+
 `<div class="stats"><div class="stat"><b>${number(library.length)}</b><span>source videos</span></div><div class="stat"><b>${number(library.reduce((s,i)=>s+i.scene_count-i.excluded,0))}</b><span>included scenes</span></div><div class="stat"><b>${number(library.reduce((s,i)=>s+i.excluded,0))}</b><span>cards excluded</span></div></div>
 <div class="filterbar"><div class="tabs">${categories.map(c=>`<button class="tab ${category===c?'active':''}" data-category="${esc(c)}">${esc(c==='All videos'?c:clean(c))}</button>`).join('')}</div><label class="search">${icon('search')}<input id="library-search" aria-label="Search footage" placeholder="Search footage…" value="${esc(search)}"></label></div>${children.length?`<div class="subfilters" aria-label="${esc(category)} subfolders"><span>${esc(category)}</span><div class="tabs">${['All',...children].map(c=>`<button class="tab ${subcategory===c?'active':''}" data-subcategory="${esc(c)}" aria-pressed="${subcategory===c}">${esc(c==='All'?'All '+category:c)}</button>`).join('')}</div></div>`:''}<div id="library-grid" class="grid"></div><div class="footer-note"><span>Small previews. Full-resolution exports.</span><span>Stored locally · Yours to keep</span></div>`;
 $('#add-videos').onclick=()=>nav('queue');
 document.querySelectorAll('[data-category]').forEach(el=>el.onclick=()=>{category=el.dataset.category;subcategory='All';renderLibrary()});
 document.querySelectorAll('[data-subcategory]').forEach(el=>el.onclick=()=>{subcategory=el.dataset.subcategory;renderLibrary()});
 $('#library-search').oninput=e=>{search=e.target.value;renderLibraryGrid()};renderLibraryGrid();
}
function renderLibraryGrid(){const results=library.filter(libraryMatches);
 $('#library-grid').innerHTML=results.length?results.map(i=>`<button class="media-card" data-detail="${i.id}"><div class="cover">${i.cover?`<img src="${i.cover}" alt="First shot from ${esc(clean(i.name))}" loading="lazy">`:''}<span class="cover-time">${time(i.duration)}</span><span class="cover-play">${icon('arrow')}</span></div><div class="card-category">${esc(i.category)}</div><h3 class="card-title">${esc(clean(i.name))}</h3><div class="card-meta"><span>${i.scene_count-i.excluded} scenes</span><span>·</span><span>View shotlist</span><span class="badge"><span class="dot"></span>Saved</span></div></button>`).join(''):`<div class="empty" style="grid-column:1/-1"><h2>${library.length?'No matching footage':'Your cutting room is ready'}</h2><p>${library.length?'Try another search or category.':'Add videos to create your first scene library.'}</p></div>`;
 document.querySelectorAll('[data-detail]').forEach(el=>el.onclick=()=>openDetail(el.dataset.detail));
}
async function openDetail(id){try{detail=await api('detail/'+id);detailTab='scenes';renderDetail();main.scrollIntoView({block:'start'})}catch(e){toast(e.message)}}
function renderDetail(){const d=detail;
 main.innerHTML=`<button class="back" id="back-library">${icon('back')}Back to library</button>`+header(esc(d.category),esc(clean(d.name)),`${d.scene_count-d.excluded} scenes · ${time(d.duration)} source footage · ${esc(modes.find(m=>m.id===d.profile)?.label||(d.profile==='sports'?'Sports footage':'Narrative scenes'))}`)+
 `<div class="detail-layout"><section><div class="filterbar"><div class="tabs"><button class="tab ${detailTab==='scenes'?'active':''}" data-detail-tab="scenes">Scene previews</button><button class="tab ${detailTab==='boards'?'active':''}" data-detail-tab="boards">Full shotlists</button></div><span class="helper">${detailTab==='scenes'?(d.excluded?`${d.excluded} excluded scenes hidden · Click a scene to inspect the cut`:'Click a scene to inspect the cut'):'Original contact sheets'}</span></div><div id="detail-content"></div></section><aside class="detail-sidebar"><div class="preview-poster">${d.cover?`<img src="${d.cover}" alt="Source preview">`:''}</div><div class="detail-sidebar-inner"><h3>In this source</h3><div class="facts"><div><b>${d.scene_count-d.excluded}</b><span>${d.status==='complete'?'exported scenes':'scenes to export'}</span></div><div><b>${d.excluded}</b><span>excluded cards</span></div><div><b>${time(d.duration)}</b><span>source length</span></div><div><b>${d.boards.length}</b><span>shotlist sheets</span></div></div><div class="callout">${icon('check')}${d.boards.length?'Shotlists stay in your library until you choose to clear their images. Thumbnails reuse the saved sheets.':'Shotlist images have been cleared. Your cut records remain saved.'}</div><button class="secondary" id="open-clips">${icon('folder')}Show clips in Finder</button><p>Automatic cuts can need a little cleanup. Saved clips play with original audio. Analysis previews are silent.</p><div class="storage-controls"><h3>Preview storage</h3><p>After export, clear temporary analysis data. Keep your shotlists, or clear their images too.</p><label><input type="checkbox" id="clear-images"> Also remove shotlist images</label><button class="secondary" id="review-cleanup">Review cleanup</button><div id="cleanup-review" aria-live="polite"></div></div><p class="source-path">${esc(d.source)}</p><button class="text-button danger-text" id="remove-video-review">Remove from library</button></div></aside></div>`;
 $('#back-library').onclick=()=>nav('library');$('#open-clips').onclick=()=>api('open-clips',{id:d.id}).catch(e=>toast(e.message));
 $('#review-cleanup').onclick=reviewCleanup;
 $('#remove-video-review').onclick=()=>removeFrameItem({
  title:'Remove this video from the library?',description:`The review for “${clean(d.name)}” will be hidden. The source file and exported clips stay on your drive.`,
  label:'Remove from library',route:'library/remove',id:d.id,onRemoved:async()=>{
   await refreshLibrary();nav('library');toast('Video removed from the library.');
  }
 });
 document.querySelectorAll('[data-detail-tab]').forEach(el=>el.onclick=()=>{detailTab=el.dataset.detailTab;renderDetail()});renderDetailContent();
}
function renderDetailContent(){const d=detail;
 if(detailTab==='boards'){$('#detail-content').innerHTML=d.boards.length?d.boards.map((url,i)=>`<figure class="contact-sheet"><figcaption><span>SHOTLIST ${String(i+1).padStart(2,'0')}</span><span>Shot numbers + source timestamps</span></figcaption><img src="${url}" alt="Shotlist contact sheet ${i+1}" loading="lazy"></figure>`).join(''):'<div class="empty"><h2>No shotlists saved yet</h2><p>They appear here after the source has been analyzed.</p></div>';return}
 $('#detail-content').innerHTML=`<div class="scene-grid">${d.scenes.map((s,i)=>({s,i})).filter(({s})=>!s.excluded).map(({s,i})=>`<button class="media-card ${s.excluded?'excluded':''}" data-scene="${i}"><div class="cover">${d.cover?`<img src="${d.cover.replace(/\/\d+$/,'/'+i)}" alt="${esc(s.title)}" loading="lazy">`:''}<span class="cover-time">${(s.end-(s.export_start??s.start)).toFixed(1)}s</span><span class="cover-play">${icon('play')}</span></div><div class="card-category"><span class="scene-number">${String(i+1).padStart(3,'0')}</span><span>·</span><span>${time(s.export_start??s.start)} — ${time(s.end)}</span>${s.excluded?'<span style="margin-left:auto;color:var(--orange)">EXCLUDED</span>':''}</div><h3 class="card-title">${esc(s.title)}</h3><p class="scene-reason">${esc(s.reason)}</p></button>`).join('') || '<div class="empty"><h2>No included scenes</h2><p>This source contains only excluded material.</p></div>'}</div>`;
 document.querySelectorAll('[data-scene]').forEach(el=>el.onclick=()=>preview(Number(el.dataset.scene)));
}
function preview(index){$('#preview-actions').hidden=true;const s=detail.scenes[index],start=s.export_start??s.start,clip=s.clip,media=clip||detail.preview;$('#preview-title').textContent=s.title;
 $('#preview-media').innerHTML=media?`<video id="scene-video" controls autoplay preload="metadata" src="${media}"></video>`:detail.cover?`<img src="${detail.cover.replace(/\/\d+$/,'/'+index)}" alt="Scene thumbnail">`:'<p>Previews were cleared. Your exported clips are available in Finder.</p>';
 $('#preview-caption').textContent=`${time(start)} — ${time(s.end)} · ${s.excluded?'Excluded from export. ':''}${s.reason} ${clip?'Saved exported clip · original audio.':detail.preview?'Silent analysis preview.':'The video preview is unavailable; the saved shotlist is still here.'}`;
 const video=$('#scene-video');if(video){video.onloadedmetadata=()=>{video.currentTime=clip?0:start;video.play().catch(()=>{})};video.ontimeupdate=()=>{if(!clip&&video.currentTime>=s.end)video.pause()};video.onerror=()=>toast('This saved video preview could not be played. The shotlist images are still available.');}
 $('#preview-dialog').showModal();
}
const bytes=n=>n>=1024**3?(n/1024**3).toFixed(2)+' GB':(n/1024**2).toFixed(1)+' MB';
async function reviewCleanup(){
 const button=$('#review-cleanup'), images=$('#clear-images').checked, id=detail.id;
 button.disabled=true;button.textContent='Verifying exported clips…';
 try{const report=await api('storage',{id,images});
  $('#cleanup-review').innerHTML=`<p>${report.files} generated files · approximately ${bytes(report.bytes)} recoverable. ${images?'Shotlist images will be removed.':'Shotlist images stay in your library.'} Originals, exported clips and cut records stay saved.</p>${report.files?'<button class="danger" id="confirm-cleanup">Clear these generated files</button>':'<p>Nothing to clear.</p>'}`;
  if($('#confirm-cleanup'))$('#confirm-cleanup').onclick=async()=>{const confirm=$('#confirm-cleanup');confirm.disabled=true;try{await api('cleanup',report);await refreshLibrary();await openDetail(id);toast('Generated data cleared. Originals and exported clips are saved.')}catch(e){toast(e.message);confirm.disabled=false}};
 }catch(e){$('#cleanup-review').textContent=e.message}finally{button.disabled=false;button.textContent='Review cleanup'}
}
function renderQueue(){
 rememberActivityLog();
 main.innerHTML=header('MAKE THE NEXT CUT','From folder to finished clips.','Pick your sources. Frame takes care of the rest.')+
 `<section class="queue-panel"><div class="queue-panel-header"><h2>Source folder</h2><span class="helper">Includes all subfolders</span></div><div class="folder-row"><span class="folder-icon">${icon('folder')}</span><div class="folder-input"><label for="source-root">FOLDER ON YOUR MAC</label><input id="source-root" value="${esc(root)}" ${status.running?'disabled':''} aria-label="Source folder path"></div><button class="secondary" id="choose-folder" ${status.running?'disabled':''}>Choose folder</button><button class="secondary" id="scan-folder" ${status.running?'disabled':''}>${icon('refresh')}Scan</button></div><div class="settings-row"><label for="profile">Clipping style</label><select id="profile" ${status.running?'disabled':''}><option value="auto" ${profile==='auto'?'selected':''}>Suggested per video</option>${modes.map(m=>`<option value="${m.id}" ${profile===m.id?'selected':''}>${esc(m.label)}</option>`).join('')}</select><label for="device">Transcription</label><select id="device" ${status.running?'disabled':''}><option value="cpu" ${device==='cpu'?'selected':''}>CPU · stable</option><option value="mps" ${device==='mps'?'selected':''}>Apple GPU · experimental</option></select><span>Originals stay untouched · Clips save beside each source</span></div></section>
 <div id="source-selection"></div><section class="activity" id="activity"></section>`;
 $('#choose-folder').onclick=async()=>{if(window.webkit?.messageHandlers?.desktop){window.webkit.messageHandlers.desktop.postMessage({action:'choose',root:$('#source-root').value});return}const button=$('#choose-folder');button.disabled=true;try{const chosen=await api('choose-folder',{});if(chosen.root)await scanFolder(chosen.root)}catch(e){toast(e.message)}finally{button.disabled=false}};
 $('#scan-folder').onclick=()=>scanFolder($('#source-root').value);$('#source-root').onkeydown=e=>{if(e.key==='Enter')scanFolder(e.target.value)};$('#profile').onchange=e=>{profile=e.target.value;overrides={};renderSelection()};$('#device').onchange=e=>device=e.target.value;
 renderSelection();renderActivity();
}
function renderSelection(){const container=$('#source-selection');if(!container)return;
 if(!videos.length){container.innerHTML='<div class="empty"><span class="folder-icon" style="display:inline-flex">'+icon('film')+'</span><h2>Your next batch starts here.</h2><p>Choose a folder and scan to find your videos.<br>Finished clips and incomplete downloads are left out.</p></div>';return}
 const groups=[...new Set(videos.map(v=>v.category))];
 container.innerHTML=`<div class="selection-header"><h2>${videos.length} source videos</h2><div><button class="text-button" id="select-all" ${status.running?'disabled':''}>Select all</button><button class="text-button" id="select-none" ${status.running?'disabled':''}>Clear selection</button></div></div>`+groups.map(g=>`<section class="source-group"><div class="group-heading">${esc(clean(g))} <span style="float:right">${videos.filter(v=>v.category===g).length} VIDEOS</span></div>${videos.filter(v=>v.category===g).map(v=>{const index=videos.indexOf(v);return `<div class="source-row"><input type="checkbox" id="video-${index}" data-select="${index}" ${selected.has(v.path)?'checked':''} ${status.running?'disabled':''}><span class="source-file-icon">${icon('film')}</span><label for="video-${index}"><span class="source-name">${esc(clean(v.name))}</span><span class="source-size">${Number.isFinite(v.bytes)?(v.bytes/1024/1024).toFixed(0)+' MB':'Size unavailable'} · ${esc(v.path.split('.').pop().toUpperCase())}</span></label><label class="mode-choice"><span class="helper">Clipping mode</span><select data-mode="${index}" ${status.running?'disabled':''}>${modes.map(m=>`<option value="${m.id}" ${(overrides[v.path]||(profile==='auto'?v.mode:profile))===m.id?'selected':''}>${esc(m.label)}</option>`).join('')}</select><span class="helper">${esc(modes.find(m=>m.id===(overrides[v.path]||(profile==='auto'?v.mode:profile)))?.description||'')}</span></label></div>`}).join('')}</section>`).join('')+`<div class="queue-action"><div><b id="selected-count">${selected.size} videos selected</b><p>Saved analysis and finished clips are reused on resume.</p></div><button id="start-queue" class="primary" ${status.running||!selected.size?'disabled':''}>${icon('play')}Start clipping</button></div>`;
 $('#select-all').onclick=()=>{selected=new Set(videos.map(v=>v.path));renderSelection()};$('#select-none').onclick=()=>{selected.clear();renderSelection()};
 document.querySelectorAll('[data-select]').forEach(el=>el.onchange=()=>{const path=videos[Number(el.dataset.select)].path;el.checked?selected.add(path):selected.delete(path);$('#selected-count').textContent=`${selected.size} videos selected`;$('#start-queue').disabled=status.running||!selected.size});
 document.querySelectorAll('[data-mode]').forEach(el=>el.onchange=()=>{overrides[videos[Number(el.dataset.mode)].path]=el.value;renderSelection()});
 $('#start-queue').onclick=async()=>{try{await api('start',{videos:[...selected],profile,device,modes:Object.fromEntries([...selected].map(p=>[p,overrides[p]||(profile==='auto'?videos.find(v=>v.path===p).mode:profile)]))});await poll();renderQueue()}catch(e){toast(e.message)}};
}
async function scanFolder(path){const button=$('#scan-folder');if(button){button.disabled=true;button.textContent='Scanning…'}try{videos=await api('scan',{root:path});root=path;overrides={};selected=new Set(videos.map(v=>v.path));renderQueue();toast(`${videos.length} source videos found.`)}catch(e){toast(e.message);if(button){button.disabled=false;button.innerHTML=icon('refresh')+'Scan'}}}
window.onFolderChosen=path=>scanFolder(path);
let activityLog={open:false,top:0,follow:true};
function logPosition(log){return {top:log.scrollTop,follow:log.scrollHeight-log.clientHeight-log.scrollTop<24}}
function rememberActivityLog(){const details=$('#activity details'),log=$('#activity .log-output');if(details&&log){activityLog.open=details.open;if(details.open)Object.assign(activityLog,logPosition(log))}}
function restoreActivityLog(log){log.scrollTop=activityLog.follow?log.scrollHeight:activityLog.top}
const groupingTotals=new Map();
function groupingProgress(logs,key){
 const videoStart=logs.findLastIndex(line=>line.startsWith('VIDEO '));
 const lines=logs.slice(Math.max(0,videoStart));
 const storageKey='frame-grouping-total:'+key;
 let total=groupingTotals.get(key)||0,first=null,responses=0,last=0;
 if(!total&&typeof sessionStorage!=='undefined')total=Number(sessionStorage.getItem(storageKey))||0;
 for(const line of lines){
  const detected=line.match(/^(\d+) shots detected/);
  if(detected)total=Number(detected[1]);
  const batch=line.match(/^(?:Local AI grouping|DJ camera cuts): shots (\d+)[–-](\d+)/);
  if(batch){if(first===null)first=Number(batch[1]);last=Math.max(last,Number(batch[1]))}
  if(first!==null&&line.startsWith('AI response:'))responses++;
  if(first!==null&&line.startsWith('Retrying this image batch'))responses=Math.max(0,responses-1);
 }
 if(!total)return null;
 groupingTotals.set(key,total);
 if(typeof sessionStorage!=='undefined')sessionStorage.setItem(storageKey,String(total));
 let done=first===null?0:Math.max(first+responses*12,last-12);
 if(lines.some(line=>/proposed scenes\. Review:|Already analyzed\. Review:/.test(line)))done=total;
 done=Math.min(total,Math.max(0,done));
 return {total,done,batches:Math.ceil(total/12),completed:Math.ceil(done/12),percent:Math.round(done/total*100)};
}
function stageProgress(snapshot,record){
 const start=snapshot.logs.findLastIndex(line=>line.startsWith('VIDEO '));
 if(snapshot.logs.findLastIndex(line=>line==='Waiting for processing slot…')>start)return {stage:'waiting',done:0,total:0,percent:null};
 const lines=snapshot.logs.slice(Math.max(0,start));

 for(const line of [...lines].reverse()){
  if(line.startsWith('PROGRESS ')){try{const p=JSON.parse(line.slice(9));if(!['preparing','detecting','transcribing','grouping','exporting'].includes(p.stage)||!Number.isFinite(p.done)||!Number.isFinite(p.total)||p.done<0||p.total<0)continue;return {...p,stage:record.export_status==='complete'||snapshot.phase==='complete'?'complete':p.stage,percent:p.total?Math.min(100,Math.round(p.done/p.total*100)):null}}catch(e){}}
 }
 if(record.export_status==='complete'||snapshot.phase==='complete')return {stage:'complete',done:record.scenes||0,total:record.scenes||0,percent:100};
 if(record.export_status==='processing'||lines.some(line=>line.startsWith('Exporting clip '))){
  const positions=lines.map(line=>line.match(/^(?:Exporting clip |Skipping completed clip )(\d+)/)).filter(Boolean).map(m=>Number(m[1]));
  const total=record.scenes||0,done=Math.max(0,...positions)-2;
  return {stage:'exporting',done:Math.max(0,done),total,percent:total?Math.min(99,Math.round(Math.max(0,done)/total*100)):null,approximate:true};
 }
 if(lines.some(line=>/^(?:Local AI grouping|DJ camera cuts|Grouping with|Already analyzed)/.test(line))){const p=groupingProgress(lines,record.source);return {stage:'grouping',...p,approximate:true}}
 const transcribed=lines.map(line=>line.match(/^Transcribed through ([\d.]+)s/)).filter(Boolean);
 if(transcribed.length||lines.some(line=>line.startsWith('Transcribing original audio')))return {stage:'transcribing',done:transcribed.length?Number(transcribed.at(-1)[1]):0,total:0,percent:null};
 return {stage:lines.some(line=>line.startsWith('Detecting candidate'))?'detecting':'preparing',done:0,total:0,percent:null};
}
function renderStageProgress(p){
 const names={waiting:'Waiting for processing slot',preparing:'Preparing preview',detecting:'Detecting shots',transcribing:'Transcribing audio',grouping:'Grouping shots',exporting:'Exporting clips',complete:'Clips ready'};
 const stageNames={transcribing:'Transcribing',grouping:'Grouping',exporting:'Exporting clips'};
 const count=p.stage==='transcribing'?`${time(p.done)}${p.total?' / '+time(p.total):''} of audio processed`:p.stage==='grouping'&&p.total?`${number(p.done)} / ${number(p.total)} shots · ${number(Math.ceil(p.done/12))} / ${number(Math.ceil(p.total/12))} batches`:p.total?`${number(p.done)} / ${number(p.total)} clips`:p.stage==='complete'?'All exports finished':'Working…';
 return `<div class="grouping-progress"><div class="stage-steps">${Object.entries(stageNames).map(([id,name])=>`<span ${p.stage===id?'aria-current="step"':''}>${name}</span>`).join('<span aria-hidden="true">→</span>')}</div><div><strong>${names[p.stage]||'Processing'}</strong><span>${p.percent===null||p.percent===undefined?'In progress':(p.approximate?'About ':'')+p.percent+'%'}</span></div><progress ${p.percent===null||p.percent===undefined?'':`max="${p.total||100}" value="${p.done||0}"`} aria-label="${names[p.stage]||'Processing'} progress"></progress><p>${count}<span>${p.approximate?'Approximate · current stage':'Current stage'}</span></p></div>`;
}
function renderActivity(){const el=$('#activity');if(!el)return;if(status.phase==='idle'&&!status.logs.length){el.innerHTML='';return}
 const labels={running:'Clipping in progress',complete:'Batch complete',error:'Needs attention',stopped:'Queue stopped',idle:'Ready'};
 const records=status.records.filter(r=>selected.has(r.source));
 const current=status.logs.filter(line=>/VIDEO |Building|Detecting|Transcrib|Local AI|DJ camera cuts|Waiting for processing slot|Exporting|clips ready|Already analyzed/.test(line)).at(-1)||'Preparing local processing…';
 rememberActivityLog();
 const wasOpen=activityLog.open;
 const active=records.find(r=>r.status==='processing')||records.at(-1);
 const progress=active?stageProgress(status,active):null;
 const progressHTML=progress?renderStageProgress(progress):'';
 el.innerHTML=`<div class="activity-top"><h2>Batch activity</h2><span class="phase"><span class="dot"></span>${labels[status.phase]||status.phase}</span>${status.running?`<button id="stop-queue" class="danger">${icon('stop')}Stop queue</button>`:status.resume?`<button id="resume-queue" class="primary">${icon('play')}Resume queue</button>`:''}</div><p class="helper">${esc(status.running?current:status.phase==='complete'?'Your clips are ready. Open the library to browse your scene previews.':status.phase==='error'?'Some work could not finish. Open the details below, fix the issue, and start again to resume.':'Progress is saved. Resume queue continues your saved selection and reuses completed work.')}</p>${progressHTML}<div class="progress-items">${records.map(r=>`<div class="progress-row"><span>${esc(clean(r.video))}</span><span>${r.export_status==='complete'?'Clips ready':r.status==='failed'?'Failed':r.export_status==='processing'?'Exporting':r.status==='processing'?'Analyzing':'Waiting'}</span></div>`).join('')}</div><details ${wasOpen||status.phase==='error'?'open':''}><summary>Processing details</summary><pre class="log-output">${esc(status.logs.filter(line=>!line.startsWith('PROGRESS ')).join('\n'))}</pre></details>`;
 const log=el.querySelector('.log-output'),details=el.querySelector('details');restoreActivityLog(log);details.ontoggle=()=>{activityLog.open=details.open;if(details.open)restoreActivityLog(log)};
 if($('#resume-queue'))$('#resume-queue').onclick=async()=>{const button=$('#resume-queue');button.disabled=true;button.textContent='Resuming…';try{restoreRunningQueue(status);await api('resume',{});await poll();renderQueue()}catch(e){toast(e.message);button.disabled=false;button.textContent='Resume queue'}};
 if($('#stop-queue'))$('#stop-queue').onclick=async()=>{try{await api('stop',{});await poll();renderQueue();toast('Queue stopped. Finished clips and cached analysis are saved.')}catch(e){toast(e.message)}};
}
function restoreRunningQueue(snapshot){
 if(snapshot.resume){const saved=snapshot.resume;root=saved.root;profile=saved.profile;device=saved.device||'cpu';overrides=saved.modes||{};selected=new Set(saved.videos);videos=saved.videos.map(path=>({path,name:path.split('/').pop().replace(/\.[^.]+$/,''),category:path.slice(root.length+1).split('/').slice(0,-1).join('/')||root.split('/').pop(),mode:overrides[path]||profile}));view='queue';activityLog.open=true;activityLog.follow=true;return}
 if(!snapshot.running||!snapshot.records?.length)return;
 const records=snapshot.records.filter(r=>r.source&&r.video);if(!records.length)return;
 const first=records[0];root=first.source.endsWith(first.video)?first.source.slice(0,-first.video.length).replace(/\/$/,''):first.source.slice(0,first.source.lastIndexOf('/'));
 videos=records.map(r=>({path:r.source,name:r.source.split('/').pop().replace(/\.[^.]+$/,''),category:r.video.includes('/')?r.video.slice(0,r.video.lastIndexOf('/')):root.split('/').pop(),mode:r.profile}));
 selected=new Set(videos.map(v=>v.path));overrides=Object.fromEntries(records.map(r=>[r.source,r.profile]));const profiles=[...new Set(records.map(r=>r.profile))];profile=profiles.length===1&&modes.some(m=>m.id===profiles[0])?profiles[0]:'auto';view='queue';activityLog.open=true;activityLog.follow=true;
}
let statusLastPoll=0;
async function poll(){if(!document.hidden&&view==='bank')checkBankTagJob();if(document.hidden||(!status.running&&view!=='queue'&&Date.now()-statusLastPoll<15000))return;statusLastPoll=Date.now();try{const previous=status.phase;status=await api('status');$('#queue-dot').className=status.running?'busy-dot':'';window.webkit?.messageHandlers?.desktop?.postMessage({action:'running',value:status.running});if(view==='queue'&&!detail){renderActivity();if(previous!==status.phase){renderQueue()}}if(previous==='running'&&!status.running){await refreshLibrary();bankLoaded=false;if(view==='library'&&!detail)renderLibrary();if(view==='bank'&&!detail)renderBank();toast(status.phase==='complete'?'Batch complete. New scene previews are in your library.':status.phase==='stopped'?'Queue stopped. Progress saved.':'Queue needs attention. Check processing details.')}}catch(e){console.warn(e.message)}}
$('.brand').onclick=e=>{e.preventDefault();nav('library')};document.querySelectorAll('[data-view]').forEach(el=>el.onclick=()=>nav(el.dataset.view));$('#new-batch').onclick=()=>nav('queue');$('#tour-replay').onclick=()=>startTour(frameConfig);
// Every way out of the preview (button, backdrop, Escape) ends in the dialog's close event, which unloads the player.
// Pausing alone is not enough: a pending loadedmetadata handler would start it again behind the closed dialog.
function stopPreviewMedia(){const v=$('#scene-video');if(v){v.onloadedmetadata=null;v.ontimeupdate=null;v.pause();v.removeAttribute('src');v.load()}$('#preview-media').innerHTML=''}
function closePreview(){$('#preview-dialog').close()}
$('#close-preview').onclick=closePreview;$('#preview-dialog').addEventListener('close',stopPreviewMedia);$('#preview-dialog').onclick=e=>{if(e.target===$('#preview-dialog'))closePreview()};
(async()=>{hydrate();main.innerHTML='<div class="loading">Opening your local library…</div>';try{frameConfig={...frameConfig,...await api('config').catch(()=>({}))};if(!root)root=frameConfig.library;modes=await api('modes');bankAesthetics=await api('bank-aesthetics').catch(()=>({}));status=await api('status');restoreRunningQueue(status);await refreshLibrary();nav(view);if(!frameConfig.tour_completed)startTour(frameConfig);await poll()}catch(e){main.innerHTML='<div class="empty"><h2>Could not open the library</h2><p>'+esc(e.message)+'</p></div>'}setInterval(poll,1800)})();
