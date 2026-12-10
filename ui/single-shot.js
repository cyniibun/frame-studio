/* Single-shot posts in Create videos: image drafts (one image + hook, sent as a TikTok Photo post) and GIFToks
   (a GIF looped under one song). Kept apart from photo moments, which are flash/stack blocks inside videos. */
let assemblyTypeFilter='all';
const IMAGE_FITS_UI=[['blur','Blur fill','The whole image on a blurred copy of itself'],['crop','Crop to fill','Fills the frame; the edges are cut'],['stretch','Stretch','Squeezed to fill the frame']];
const ASSEMBLY_TYPE_FILTERS=[['all','All'],['videos','Videos'],['images','Images'],['giftoks','GIFToks']];

// Which parts of the Create form each draft format uses.
function assemblyModeVisibility(mode){
 const image=mode==='image',stretch=mode==='stretchtok'||mode==='giftok';
 // GIFToks always fit the width with black bars, so only StretchTok offers an aspect box.
 return {clips:!image,photos:mode==='montage'||image,audio:!image,stretch,short:mode==='stretchtok',aspect:mode==='stretchtok',image,montage:mode==='montage'};
}
function assemblyImagePayload(photos,chosen,fit){return {mode:'image',photos:assemblyPhotoIDs(photos,chosen),image_fit:fit}}
// StretchTok and GIFTok clip pickers: GIFTok offers only GIF clips, StretchTok never does.
function assemblyStretchCandidates(clips,ids,query,gifOnly){
 const chosen=new Set(ids),text=String(query||'').toLowerCase();
 return clips.filter(c=>chosen.has(c.id)&&(c.kind==='gif')===Boolean(gifOnly)&&[c.title,c.source_name].join(' ').toLowerCase().includes(text)).sort((a,b)=>b.duration-a.duration);
}
function assemblyDraftKind(d){return d?.mode==='image'?'Image':d?.mode==='giftok'?'GIF':''}
function assemblyTypeMatches(d,filter){
 if(filter==='images')return d.mode==='image';
 if(filter==='giftoks')return d.mode==='giftok';
 if(filter==='videos')return d.mode!=='image'&&d.mode!=='giftok';
 return true;
}
function assemblyTypeFilterHTML(){return `<div class="tabs assembly-type-filter" role="group" aria-label="Draft type">${ASSEMBLY_TYPE_FILTERS.map(([value,label])=>`<button type="button" class="tab ${assemblyTypeFilter===value?'active':''}" data-draft-type="${value}">${label}</button>`).join('')}</div>`}
function assemblyImageFitStyle(fit){return fit==='crop'?'cover':fit==='stretch'?'fill':'contain'}

function assemblyImageCardHTML(){
 return `<section class="assembly-setup-card" id="assembly-image" hidden><h2>Image post</h2><p class="helper">Each draft is one image from the chosen photo banks with its hook. Images rotate so a batch repeats none while unused ones remain. Send to phone gives you the clean image plus the hook and caption to paste in TikTok.</p>
 <fieldset class="assembly-reframe"><legend>Fit to 9:16</legend><div class="assembly-stretch-short" role="group" aria-label="Image fit">${IMAGE_FITS_UI.map(([value,label,text])=>`<button type="button" class="secondary" data-image-fit-choice="${value}" aria-pressed="${value==='blur'}"><strong>${label}</strong><span>${text}</span></button>`).join('')}</div></fieldset></section>`;
}
function bindAssemblyImage(form){
 let fit='blur';
 form.querySelectorAll('[data-image-fit-choice]').forEach(b=>b.onclick=()=>{fit=b.dataset.imageFitChoice;form.querySelectorAll('[data-image-fit-choice]').forEach(x=>x.setAttribute('aria-pressed',String(x.dataset.imageFitChoice===fit)))});
 return {fit:()=>fit};
}
// The aesthetic an image batch files under: the first chosen photo bank's.
function assemblyImageAesthetic(){
 const bank=assemblyPhotoData.banks.find(b=>assemblyPhotoChosen.has(b.id));
 return bank?photoAestheticLabel(bank.aesthetic):'Uncategorized';
}

/* Image editor: the image with its fit and the live hook; no song, timeline or clips. */
function imageEditorHTML(d){
 const fit=assemblyImageFitStyle(d.image_fit),src=`api/assembly/source/${esc(d.id)}/photo`;
 const position={upper:'18%',middle:'50%',lower:'78%',hidden:''}[d.hook_position||'middle'];
 return `<header class="assembly-editor-header"><div class="assembly-editor-heading"><button class="text-button" id="assembly-list">${icon('back')}Drafts</button><span id="assembly-save" role="status"></span></div><input class="assembly-title" id="assembly-title" aria-label="Draft title" value="${esc(d.title)}" maxlength="160"><p class="helper">Image · ${esc(d.photo_assets?.[0]?.name||'')} · Send it as a Photo post and add the sound in TikTok.</p><p id="assembly-error" role="alert">${esc(assemblyError)}</p></header>
 <div class="assembly-workspace"><section class="assembly-preview"><div class="assembly-preview-stage"><div class="assembly-canvas portrait assembly-image-canvas">${d.image_fit==='blur'?`<img class="assembly-image-backdrop" src="${src}" alt="" aria-hidden="true">`:''}<img class="assembly-image-main" src="${src}" alt="${esc(d.title)}" style="object-fit:${fit}">${position?`<div class="assembly-image-hook" style="top:${position};font-size:${(Number(d.hook_size)||60)/19.2}cqh">${esc(d.hook||'').replace(/\n/g,'<br>')}</div>`:''}</div></div>
 <div class="assembly-preview-transport"><div class="assembly-toolbar"><button class="primary" data-assembly-render="export">Export JPG</button><div id="assembly-export">${d.export?`<a class="text-button" href="${esc(d.export.url)}" target="_blank">Open the latest export</a>`:''}</div></div></div><div id="assembly-job" aria-live="polite"></div>
 <details class="assembly-storage-details"><summary>Draft</summary><div class="item-actions"><button class="text-button danger-text" id="delete-draft">Delete draft</button></div></details></section>
 <section class="assembly-settings" aria-label="Image and hook"><h2>Image &amp; hook</h2>
 <fieldset class="assembly-reframe"><legend>Fit to 9:16</legend><div class="assembly-pair" role="group" aria-label="Image fit">${IMAGE_FITS_UI.map(([value,label])=>`<button type="button" class="secondary" data-image-fit="${value}" aria-pressed="${d.image_fit===value}">${label}</button>`).join('')}</div></fieldset>
 <label>Hook<textarea id="assembly-image-hook" rows="6" maxlength="500">${esc(d.hook||'')}</textarea></label><p class="helper">The hook shows here for checking. The exported JPG has it burned in; the phone copy doesn't, so you can paste it as TikTok text.</p>
 <fieldset><legend>Hook position</legend><div class="assembly-pair">${assemblyPositions.map(([value,label])=>`<button type="button" class="secondary" data-image-hook-position="${value}" aria-pressed="${(d.hook_position||'middle')===value}">${label}</button>`).join('')}</div></fieldset>
 ${assemblySizeControls('hook',d.hook_size||60)}
 <h3>Swap image</h3><div id="assembly-image-swap" class="assembly-stretch-grid"><p class="helper">Loading photo banks…</p></div></section></div>`;
}
function renderImageEditor(){
 const d=assemblyDraft;main.classList.add('assembly-editing');
 main.innerHTML=imageEditorHTML(d);assemblyState();renderAssemblyJob();
 const refresh=()=>{const scroll=$('#main .assembly-settings')?.scrollTop||0;renderImageEditor();const panel=$('#main .assembly-settings');if(panel)panel.scrollTop=scroll};
 $('#assembly-list').onclick=async()=>{await assemblySave();if(assemblyDirty)return;assemblyDraft=null;assemblyLoaded=false;renderAssembly()};
 $('#assembly-title').oninput=e=>assemblyChange(x=>{x.title=e.target.value});
 $('#assembly-image-hook').oninput=e=>{assemblyChange(x=>{x.hook=e.target.value});const live=$('.assembly-image-hook');if(live)live.innerHTML=esc(e.target.value).replace(/\n/g,'<br>')};
 document.querySelectorAll('[data-image-fit]').forEach(b=>b.onclick=()=>{assemblyChange(x=>{x.image_fit=b.dataset.imageFit});refresh()});
 document.querySelectorAll('[data-image-hook-position]').forEach(b=>b.onclick=()=>{assemblyChange(x=>{x.hook_position=b.dataset.imageHookPosition});refresh()});
 document.querySelectorAll('[data-font-step]').forEach(b=>b.onclick=()=>{const step=Number(b.dataset.fontStep.split(':')[1]);assemblyChange(x=>{x.hook_size=Math.max(20,Math.min(100,(Number(x.hook_size)||60)+step))});refresh()});
 const size=$('#assembly-hook-size');if(size)size.onchange=e=>{assemblyChange(x=>{x.hook_size=Math.max(20,Math.min(100,Number(e.target.value)||60))});refresh()};
 document.querySelectorAll('[data-assembly-render]').forEach(el=>el.onclick=()=>startAssemblyRender(el.dataset.assemblyRender));
 $('#delete-draft').onclick=()=>confirmAssemblyDraftRemoval(d,()=>{assemblyDraft=null;assemblyLoaded=false;renderAssembly()});
 (async()=>{
  const grid=$('#assembly-image-swap');if(!grid)return;
  try{assemblyPhotoData=await api('photos')}catch(error){grid.innerHTML=`<p class="helper">${esc(error.message)}</p>`;return}
  const current=d.photo_assets?.[0]?.id,bank=assemblyPhotoData.photos.find(p=>p.id===current)?.bank_id;
  const photos=assemblyPhotoData.photos.filter(p=>p.bank_id===bank).slice(0,60);
  grid.innerHTML=photos.length?photos.map(p=>`<button type="button" class="assembly-picker-card ${p.id===current?'active':''}" data-swap-photo="${esc(p.id)}" aria-pressed="${p.id===current}" aria-label="Use ${esc(p.name||'this image')}"><img loading="lazy" src="photo/${esc(p.id)}/thumb" alt=""></button>`).join(''):'<p class="helper">No other images in this bank.</p>';
  grid.querySelectorAll('[data-swap-photo]').forEach(b=>b.onclick=async()=>{
   await assemblySave();if(assemblyDirty)return;
   try{assemblyDraft={...assemblyDraft,...await api('assembly/replace-photo',{id:d.id,revision:assemblyDraft.revision,photo_id:b.dataset.swapPhoto})};renderImageEditor()}catch(error){assemblyNotice(error.message)}
  });
 })();
}

/* Clip banks › Add GIFs: Giphy/Tenor links or GIF files become one-clip sources for GIFToks. */
let gifImportPaths=[];
// Giphy search. The key never reaches this page: the server searches and returns preview links only.
let gifSearchState={q:'',offset:0,results:[],picked:new Set(),hook:'',suggestion:null},pendingGifHook='';
function gifQuotaText(status){return status.key?`${status.remaining} of ${status.limit} Giphy searches left this hour`:'No Giphy key yet. Add it to the Keychain to search Giphy.'}
function gifSearchResultsHTML(results,picked,query=''){
 if(!results.length)return query?`<p class="helper gif-empty">No GIFs for “${esc(query)}”. Giphy matches tags, so try a shorter search (1–2 words).</p>`:'<p class="helper gif-empty">No GIFs yet. Search, or suggest searches from a hook.</p>';
 return results.map(r=>`<label class="gif-result"><input type="checkbox" data-gif-pick value="${esc(r.url)}" ${picked.has(r.url)?'checked':''}><img src="${esc(r.preview)}" alt="" loading="lazy"><span>${esc(r.title)}</span></label>`).join('');
}
function gifPickLinks(text,url,on){
 const links=gifLinks(text).filter(v=>v!==url);
 if(on)links.push(url);
 return links.join('\n');
}
function gifSearchHTML(){
 const st=gifSearchState,sg=st.suggestion;
 return `<section class="gif-search" aria-label="Search Giphy"><div class="gif-search-head"><h3>Search Giphy</h3><span class="helper" id="gif-quota" role="status"></span></div>
 <label class="bank-field">From a hook · Frame reads the joke and suggests searches<textarea id="gif-hook" rows="2" maxlength="500" placeholder="when the dj pulls the id and the whole crowd looks at each other">${esc(st.hook)}</textarea></label>
 <div class="bank-actions"><button type="button" class="secondary" id="gif-suggest">Suggest searches</button><span class="helper" id="gif-suggest-status" role="status">${sg?.subtext?esc('Subtext: '+sg.subtext):''}</span></div>
 <div class="gif-chips" id="gif-chips">${(sg?.queries||[]).map(q=>`<button type="button" class="secondary" data-gif-query="${esc(q)}">${esc(q)}</button>`).join('')}</div>
 <div class="gif-search-row"><input id="gif-q" type="search" maxlength="100" placeholder="Search Giphy…" aria-label="Search Giphy" value="${esc(st.q)}"><button type="button" class="primary" id="gif-search-go">Search</button></div>
 <div class="gif-results" id="gif-results">${gifSearchResultsHTML(st.results,st.picked)}</div>
 <div class="bank-actions"><button type="button" class="secondary" id="gif-more" ${st.results.length?'':'hidden'}>More results</button><span class="helper">Ticked GIFs go into the links box below. Choose an aesthetic and press Add GIFs.</span></div></section>`;
}
function bindGifSearch(){
 const st=gifSearchState,results=$('#gif-results');if(!results)return;
 const quota=async()=>{try{$('#gif-quota').textContent=gifQuotaText(await api('gifs/status'))}catch(error){$('#gif-quota').textContent=error.message}};quota();
 const drawResults=()=>{results.innerHTML=gifSearchResultsHTML(st.results,st.picked,st.q);$('#gif-more').hidden=!st.results.length;
  results.querySelectorAll('[data-gif-pick]').forEach(box=>box.onchange=()=>{box.checked?st.picked.add(box.value):st.picked.delete(box.value);$('#gif-links').value=gifPickLinks($('#gif-links').value,box.value,box.checked)})};
 drawResults();
 const search=async(q,more=false)=>{
  q=String(q||'').trim();if(!q){toast('Type something to search for.');return}
  const go=$('#gif-search-go');go.disabled=true;$('#gif-q').value=q;
  try{const reply=await api('gifs/search',{q,offset:more?st.offset+24:0});st.q=q;st.offset=more?st.offset+24:0;st.results=more?[...st.results,...reply.results]:reply.results;drawResults();$('#gif-quota').textContent=gifQuotaText({key:true,remaining:reply.remaining,limit:(await api('gifs/status')).limit})}
  catch(error){toast(error.message)}finally{go.disabled=false}
 };
 const chips=()=>$('#gif-chips').querySelectorAll('[data-gif-query]').forEach(b=>b.onclick=()=>search(b.dataset.gifQuery));chips();
 $('#gif-search-go').onclick=()=>search($('#gif-q').value);
 $('#gif-q').onkeydown=e=>{if(e.key==='Enter'){e.preventDefault();search($('#gif-q').value)}};
 $('#gif-more').onclick=()=>search(st.q,true);
 $('#gif-hook').oninput=e=>st.hook=e.target.value;
 $('#gif-suggest').onclick=async()=>{
  const hook=$('#gif-hook').value.trim();if(!hook){toast('Write or paste a hook first.');return}
  const button=$('#gif-suggest'),started=Date.now();button.disabled=true;
  const tick=setInterval(()=>{$('#gif-suggest-status').textContent=`Reading the hook… ${Math.round((Date.now()-started)/1000)}s`},500);
  try{st.suggestion=await api('gifs/suggest',{hook});const sg=st.suggestion;
   $('#gif-suggest-status').textContent=sg.ai?(sg.subtext?'Subtext: '+sg.subtext:''):'Local AI is off, so these are keyword searches. Open Ollama for smarter picks.';
   $('#gif-chips').innerHTML=sg.queries.map(q=>`<button type="button" class="secondary" data-gif-query="${esc(q)}">${esc(q)}</button>`).join('');chips()}
  catch(error){$('#gif-suggest-status').textContent=error.message}
  finally{clearInterval(tick);button.disabled=false}
 };
 if(pendingGifHook){const hook=pendingGifHook;pendingGifHook='';$('#gif-import').open=true;$('#gif-hook').value=st.hook=hook;$('#gif-import').scrollIntoView({block:'start'});$('#gif-suggest').click()}
}
function gifImportDone(){gifSearchState.picked.clear()}
// New GIFs inbox: what the background auto-pull found, waiting for a keep-or-dismiss pass.
let gifInboxPicked=new Set(),gifInboxView=null;
function gifInboxGroups(items){
 const groups=new Map();
 for(const item of items){
  const by=item.found_by||{},key=by.kind+'\n'+by.label;
  if(!groups.has(key))groups.set(key,{kind:by.kind,title:by.kind==='hook'?`From your hook: “${by.label}”`:by.kind==='face'?`Face: ${by.label}`:'Giphy trending',items:[]});
  groups.get(key).items.push(item);
 }
 return [...groups.values()];
}
function gifInboxDecision(items,picked){return {keep:items.filter(i=>picked.has(i.id)).map(i=>i.id),dismiss:items.filter(i=>!picked.has(i.id)).map(i=>i.id)}}
function gifAgo(seconds){if(!seconds)return 'not yet';const m=Math.round((Date.now()/1000-seconds)/60);return m<1?'just now':m<60?`${m} min ago`:`${Math.round(m/60)} h ago`}
function gifInboxHTML(view,aesthetics,picked){
 const groups=gifInboxGroups(view.items||[]);
 const head=`<div class="gif-inbox-head"><div class="assembly-pair" role="group" aria-label="Auto-pull">${[[true,'Auto-pull on'],[false,'Off']].map(([v,l])=>`<button type="button" class="secondary" data-autopull="${v}" aria-pressed="${Boolean(view.enabled)===v}">${l}</button>`).join('')}</div>
 <span class="helper">${view.enabled?`Checks every 10 min while Frame is open · last check ${gifAgo(view.last_run)} · ${view.auto_remaining} of ${view.auto_limit} auto searches left this hour`:'Auto-pull is off. Turn it on to restock from your hooks and faces.'}</span>
 <button type="button" class="secondary" id="gif-inbox-run" ${view.enabled?'':'disabled'}>Check now</button></div>`;
 if(!groups.length)return head+'<p class="helper">Nothing new yet. New GIFs from your hooks, your ref faces and Giphy trending land here for review.</p>';
 return head+groups.map(g=>`<section class="gif-inbox-group"><h4>${esc(g.title)} <span class="helper">${g.items.length}</span></h4><div class="gif-results">${g.items.map(i=>`<label class="gif-result" title="${esc(i.title)}"><input type="checkbox" data-inbox-pick value="${esc(i.id)}" ${picked.has(i.id)?'checked':''}><img src="${esc(i.preview)}" alt="" loading="lazy"><span>${i.found_by?.query?esc(`searched “${i.found_by.query}”`):esc(i.title)}</span></label>`).join('')}</div></section>`).join('')
  +`<div class="gif-inbox-actions"><label class="bank-field">Keep into<select id="gif-inbox-aesthetic"><option value="" disabled selected>Choose an aesthetic</option>${aesthetics.map(a=>`<option value="${esc(a)}">${esc(a)}</option>`).join('')}</select></label><button type="button" class="primary" id="gif-inbox-keep">Keep ticked, dismiss the rest</button><span class="helper" id="gif-inbox-status" role="status">${picked.size} ticked of ${(view.items||[]).length}</span></div>`;
}
function gifInboxShellHTML(){return `<details class="bank-disclosure" id="gif-inbox"><summary class="secondary">New GIFs <span id="gif-inbox-count"></span></summary><div id="gif-inbox-body" class="gif-inbox"></div></details>`}
async function bindGifInbox(aesthetics){
 const box=$('#gif-inbox');if(!box)return;
 const draw=()=>{const body=$('#gif-inbox-body');if(!body||!gifInboxView)return;
  body.innerHTML=gifInboxHTML(gifInboxView,aesthetics,gifInboxPicked);if(typeof hydrate==='function')hydrate();$('#gif-inbox-count').textContent=gifInboxView.pending?`(${gifInboxView.pending})`:'';
  body.querySelectorAll('[data-inbox-pick]').forEach(b=>b.onchange=()=>{b.checked?gifInboxPicked.add(b.value):gifInboxPicked.delete(b.value);const st=$('#gif-inbox-status');if(st)st.textContent=`${gifInboxPicked.size} ticked of ${gifInboxView.items.length}`});
  body.querySelectorAll('[data-autopull]').forEach(b=>b.onclick=async()=>{try{await api('gifs/autopull',{enabled:b.dataset.autopull==='true'});await load()}catch(e){toast(e.message)}});
  const run=$('#gif-inbox-run');if(run)run.onclick=async()=>{run.disabled=true;run.textContent='Checking…';try{await api('gifs/autopull/run',{});setTimeout(load,20000)}catch(e){toast(e.message);run.disabled=false}};
  const keep=$('#gif-inbox-keep');if(keep)keep.onclick=async()=>{
   const aesthetic=$('#gif-inbox-aesthetic').value,{keep:ids,dismiss}=gifInboxDecision(gifInboxView.items,gifInboxPicked);
   if(ids.length&&!aesthetic){toast('Choose an aesthetic to keep them in.');return}
   keep.disabled=true;
   try{if(ids.length)await api('gifs/inbox/keep',{ids,aesthetic});if(dismiss.length)await api('gifs/inbox/dismiss',{ids:dismiss});
    toast(ids.length?`Importing ${ids.length} GIF${ids.length===1?'':'s'} into ${aesthetic}. ${dismiss.length} dismissed.`:`${dismiss.length} dismissed.`);
    gifInboxPicked.clear();await load();if(ids.length)waitForImport()}
   catch(e){toast(e.message);keep.disabled=false}};
 };
 const load=async()=>{try{gifInboxView=await api('gifs/inbox');draw()}catch(e){const body=$('#gif-inbox-body');if(body)body.innerHTML=`<p class="helper">${esc(e.message)}</p>`}};
 const waitForImport=async()=>{try{const job=await api('bank/gif');if(job.phase==='running'){setTimeout(waitForImport,1500);return}if(job.phase==='complete')loadBank(true);else if(job.phase==='error')toast(job.error)}catch(e){}};
 await load();
}
function findGifsForHook(hook){pendingGifHook=String(hook||'').trim();if(typeof nav==='function')nav('bank')}
function gifImportHTML(aesthetics){
 return `<details class="bank-disclosure" id="gif-import"><summary class="secondary">Add GIFs</summary>${gifSearchHTML()}<form id="gif-import-form">
 <label class="bank-field">Giphy or Tenor links · one per line<textarea id="gif-links" rows="3" placeholder="https://giphy.com/gifs/…"></textarea></label>
 <div class="bank-actions"><button type="button" class="secondary" id="gif-choose">Choose GIF files</button><span class="helper" id="gif-chosen"></span></div>
 <label class="bank-field">Aesthetic<select id="gif-aesthetic" required><option value="" disabled selected>Choose an aesthetic</option>${aesthetics.map(name=>`<option value="${esc(name)}">${esc(name)}</option>`).join('')}<option value="__new__">Create an aesthetic</option></select></label>
 <label class="bank-field" id="gif-name-field" hidden>New aesthetic name<input id="gif-name" maxlength="80"></label>
 <p class="helper">Each GIF becomes one clip in that aesthetic's bank. Use them from Create video › GIFTok; normal StretchToks and montages leave them out.</p>
 <div class="bank-actions"><button class="primary" id="gif-import-submit">Add GIFs</button></div><p class="helper" id="gif-import-status" role="status"></p></form></details>`;
}
function gifLinks(text){return String(text||'').split(/\s+/).map(v=>v.trim()).filter(Boolean)}
function bindGifImport(){
 const form=$('#gif-import-form');if(!form)return;
 bindGifSearch();
 const aesthetic=$('#gif-aesthetic'),name=$('#gif-name'),status=$('#gif-import-status');
 aesthetic.onchange=()=>{const fresh=aesthetic.value==='__new__';$('#gif-name-field').hidden=!fresh;name.required=fresh};
 const shown=()=>{$('#gif-chosen').textContent=gifImportPaths.length?`${gifImportPaths.length} file${gifImportPaths.length===1?'':'s'} chosen`:''};shown();
 $('#gif-choose').onclick=async()=>{try{const paths=(await api('photos/choose',{})).paths;gifImportPaths=paths.filter(p=>/\.(gif|mp4|webm|mov|webp)$/i.test(p));if(paths.length&&!gifImportPaths.length)toast('Choose .gif, .mp4, .webm or .mov files.');shown()}catch(error){toast(error.message)}};
 const poll=async()=>{
  try{const job=await api('bank/gif');status.textContent=job.phase==='running'?`${job.stage} · ${job.done||0} of ${job.total||0}`:job.phase==='error'?job.error:job.phase==='complete'?`${job.clip_ids.length} GIF${job.clip_ids.length===1?'':'s'} added.`:'';
   if(job.phase==='running'){setTimeout(poll,1000);return}
   $('#gif-import-submit').disabled=false;
   if(job.phase==='complete'){gifImportDone();gifImportPaths=[];$('#gif-links').value='';shown();toast(status.textContent);loadBank(true)}}
  catch(error){status.textContent=error.message;$('#gif-import-submit').disabled=false}
 };
 form.onsubmit=async event=>{
  event.preventDefault();
  const urls=gifLinks($('#gif-links').value);
  if(!urls.length&&!gifImportPaths.length){toast('Paste a Giphy or Tenor link, or choose GIF files.');return}
  $('#gif-import-submit').disabled=true;
  try{await api('bank/gif',{urls,paths:gifImportPaths,aesthetic:name.required?name.value:aesthetic.value});poll()}catch(error){toast(error.message);$('#gif-import-submit').disabled=false}
 };
}
