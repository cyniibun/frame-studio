'use strict';
let assemblyDraft=null,assemblyDrafts=[],assemblySongs=[],assemblyClips=[],assemblyCollections=[],assemblyHooks=[],assemblyLoaded=false,assemblySetup=false,assemblyPrefill={},assemblySelected=0,assemblyHistory=[],assemblyFuture=[],assemblyDirty=false,assemblySaving=false,assemblyVersion=0,assemblyTimer,assemblyError='',assemblyConflict=false;
let assemblyPhotoData={banks:[],photos:[]},assemblyPhotoChosen=new Set();
let recipeEditing=null;// the open recipe editor's state (ui/recipes.js); declared here because renderAssembly routes to it
// Background checks: every tick while rendering, every 15s when idle, paused while the window is hidden.
const ASSEMBLY_IDLE_POLL=15000;let assemblyLastPoll=0;
let assemblyJobs=[],assemblyShowGuides=true,assemblyAesthetic=null;
let draftCardSelection=new Set(),draftSelectionAesthetic=null,draftBulkBusy=false;
const assemblyCopy=value=>JSON.parse(JSON.stringify(value));
function assemblyReflow(cuts){let at=0;return cuts.map(c=>{const item={...c,at};at+=Number(c.frames);return item})}
function assemblyCoverage(draft){return draft.sequence.reduce((sum,c)=>sum+Number(c.frames),0)===draft.frames}
function assemblyClipAudioText(value){return value?`${value}% of the song`:'Off'}
function assemblyFields(draft){return Object.fromEntries(['title','sequence','format','fit','reframe','stretch','transition','film_bars','mirror','solarize','clip_audio','hook','hook_size','hook_position','hook_end','lyrics','hook_style','lyric_style','lyric_size','lyric_position','image_fit'].filter(k=>draft[k]!==undefined).map(k=>[k,assemblyCopy(draft[k])]))}
function assemblyNotice(message){assemblyError=message;const el=$('#assembly-error');if(el)el.textContent=message;else toast(message)}
function assemblyState(){const el=$('#assembly-save');if(el)el.textContent=assemblyError?'Edits kept · needs attention':assemblySaving?'Saving…':assemblyDirty?'Unsaved changes':'All changes saved';const recover=$('#assembly-recover');if(recover)recover.hidden=!assemblyConflict;const undo=$('#assembly-undo'),redo=$('#assembly-redo');if(undo)undo.disabled=!assemblyHistory.length;if(redo)redo.disabled=!assemblyFuture.length;document.querySelectorAll('[data-assembly-render]').forEach(el=>el.disabled=assemblyBusy||assemblyDirty||assemblySaving||!assemblyCoverage(assemblyDraft)||['queued','running'].includes(assemblyDraft?.job?.phase))}
function assemblyChange(change){assemblyHistory.push(assemblyFields(assemblyDraft));if(assemblyHistory.length>50)assemblyHistory.shift();assemblyFuture=[];change(assemblyDraft);assemblyDraft.sequence=assemblyReflow(assemblyDraft.sequence);assemblyDirty=true;assemblyVersion++;assemblyError='';clearTimeout(assemblyTimer);assemblyTimer=setTimeout(assemblySave,500);assemblyState();assemblyStale()}
async function assemblySave(){
 if(!assemblyDraft||!assemblyDirty||assemblySaving||assemblyConflict)return;
 const id=assemblyDraft.id,version=assemblyVersion,changes=assemblyFields(assemblyDraft);assemblySaving=true;assemblyState();
 try{const saved=await api('assembly/save',{id,revision:assemblyDraft.revision,changes});if(assemblyDraft?.id!==id)return;assemblyDraft.revision=saved.revision;if(assemblyVersion!==version){assemblyDirty=true}else{assemblyDirty=false;assemblyError=''}}
 catch(e){assemblyNotice(e.message);if(e.message.includes('another window')){assemblyConflict=true;assemblyNotice(e.message+' Load the saved version, then Undo to recover your edits on its latest revision.')}}
 finally{assemblySaving=false;assemblyState();if(assemblyDirty&&!assemblyError&&!assemblyConflict)assemblySave()}
}
let assemblyBankSummary=null,assemblyBankError=false,assemblyOverviewRequest=null,assemblySetupRequest=null;
let assemblyCatalogReady=false,assemblyCatalogRequest=null,assemblyHooksRequest=null,assemblyHooksLoaded=false,assemblySetupLoaded=false;

function loadAssemblyCatalog(){
 if(!assemblyCatalogRequest){
  const result=Promise.all([api('assembly/catalog'),api('collections')]).then(([clips,collections])=>{
   if(assemblyCatalogRequest!==result)return loadAssemblyCatalog();
   assemblyClips=clips;assemblyCollections=collections;assemblyCatalogReady=true;
  }).catch(error=>{if(assemblyCatalogRequest===result)assemblyCatalogRequest=null;throw error});
  assemblyCatalogRequest=result;
 }
 return assemblyCatalogRequest;
}
function invalidateAssemblyCatalog(){assemblyCatalogReady=false;assemblyCatalogRequest=null}
function loadAssemblyHooks(){
 if(!assemblyHooksRequest)assemblyHooksRequest=api('hooks').then(hooks=>{
  assemblyHooks=hooks;assemblyHooksLoaded=true;
  const choices=$('#assembly-hook-choice');
  if(choices){
   const selected=choices.value;
   choices.innerHTML='<option value="">Choose a saved hook…</option>'+assemblyOptions(hooks,selected,h=>h.text);
  }
 }).finally(()=>assemblyHooksRequest=null);
 return assemblyHooksRequest;
}
function assemblyLoadError(error){
 main.innerHTML='<div class="empty"><h2>Could not open the studio</h2><p>'+esc(error.message)+'</p><button class="secondary" id="assembly-retry">Try again</button></div>';
 $('#assembly-retry').onclick=renderAssembly;
}
function loadAssemblyOverview(){
 if(assemblyOverviewRequest)return;
 main.innerHTML='<div class="loading" role="status">Opening saved drafts…</div>';
 const visible=()=>view==='create'&&!assemblySetup&&!assemblyDraft&&!recipeEditing;
 assemblyBankError=false;
 const updateBanks=()=>{if(assemblyLoaded&&visible()&&!$('#assembly-move-dialog')?.open)renderAssembly()};
 const banks=api('assembly/banks').then(items=>{
  assemblyBankSummary=items;
  updateBanks();
 }).catch(error=>{assemblyBankError=true;console.warn(error.message);updateBanks()});
 const drafts=api('assembly').then(items=>{
  assemblyDrafts=items;assemblyLoaded=true;
  if(visible())renderAssembly();
 }).catch(error=>{if(visible())assemblyLoadError(error)});
 assemblyOverviewRequest=Promise.all([drafts,banks]).finally(()=>assemblyOverviewRequest=null);
}
async function startAssembly(prefill={}){if(assemblyBusy){toast('Wait for the clip change to finish.');return}if(assemblyDirty){await assemblySave();if(assemblyDirty){assemblyNotice('Finish or undo your current edits before creating another draft.');return}}assemblyPrefill=prefill;assemblySetup=true;assemblySetupLoaded=false;if(assemblyCatalogReady)invalidateAssemblyCatalog();nav('create')}
let assemblyDraftSort=(()=>{try{return localStorage.getItem('frameDraftSort')}catch{return null}})()||'newest';
const assemblyCreatedLabel=t=>new Date(t*1000).toLocaleString(undefined,{day:'numeric',month:'short',hour:'2-digit',minute:'2-digit'});
function sortAssemblyDrafts(drafts){
 const key=assemblyDraftSort==='edited'?'updated':'created',sign=assemblyDraftSort==='oldest'?1:-1;
 return drafts.map((d,i)=>[d,i]).sort(([a,i],[b,j])=>(!a[key]-!b[key])||(a[key]&&b[key]&&a[key]!==b[key]?sign*(a[key]-b[key]):0)||i-j).map(([d])=>d);
}
// Drafts made the same day sit under one heading (by edit day when sorted by recent edits).
function assemblyDraftSections(drafts,card){
 const key=assemblyDraftSort==='edited'?'updated':'created',sections=[];
 for(const d of drafts){
  const day=d[key]?new Date(d[key]*1000).toDateString():'unknown';
  if(sections.at(-1)?.day!==day)sections.push({day,time:d[key],drafts:[]});
  sections.at(-1).drafts.push(d);
 }
 return `<div class="assembly-drafts">${sections.map((section,index)=>`<section data-day-section="${index}"><h2 class="assembly-day">${esc(bankDayLabel(section.time))}<span>${section.drafts.length} ${section.drafts.length===1?'draft':'drafts'}${key==='updated'?' edited':''}</span><button type="button" class="text-button" data-select-day="${index}">Select day</button></h2><div class="assembly-project-grid">${section.drafts.map(card).join('')}</div></section>`).join('')}</div>`;
}
function assemblyAesthetics(drafts, clips){
 const groups=new Map();
 const group=name=>{
  if(!groups.has(name))groups.set(name,{name,cover:null,drafts:[],clipCount:0});
  return groups.get(name);
 };
 for(const draft of drafts){
  const item=group(draft.aesthetic||'Uncategorized');
  item.drafts.push(draft);
  item.cover??=draft.cover_clip||null;
 }
 for(const clip of clips){
  const [name]=folderCategories(clip.source,clip.category);
  const item=group(name);
  item.clipCount+=clip.clip_count??1;
  item.cover??=clip.cover_clip||clip.id;
 }
 return groups;
}
function renderAssembly(){
 main.classList.remove('assembly-editing');
 if(view==='hooks'){
  if(assemblyHooksLoaded){renderHooks();return}
  main.innerHTML='<div class="loading" role="status">Opening saved hooks…</div>';
  loadAssemblyHooks().then(()=>{if(view==='hooks')renderHooks()}).catch(error=>{if(view==='hooks')assemblyLoadError(error)});
  return;
 }
 if(recipeEditing&&view==='create'){renderRecipeEditorWhenReady();return}
 if(assemblySetup){
  if(assemblySetupLoaded){renderAssemblySetup();return}
  if(!assemblySetupRequest){
   main.innerHTML='<div class="loading" role="status">Opening clip banks and songs…</div>';
   const visible=()=>view==='create'&&assemblySetup;
   assemblySetupRequest=Promise.all([loadAssemblyCatalog(),api('audio'),loadAssemblyHooks()])
    .then(([,songs])=>{assemblySongs=songs;assemblySetupLoaded=true;if(visible())renderAssemblySetup()})
    .catch(error=>{if(visible())assemblyLoadError(error)}).finally(()=>assemblySetupRequest=null);
  }
  return;
 }
 if(assemblyDraft){renderAssemblyEditor();return}
 if(!assemblyLoaded){loadAssemblyOverview();return}
 const groups=assemblyAesthetics(assemblyDrafts,assemblyBankSummary||[]);
 const current=groups.get(assemblyAesthetic);
 if(draftSelectionAesthetic!==assemblyAesthetic){
  draftCardSelection.clear();
  draftSelectionAesthetic=assemblyAesthetic;
 }
 const draftIDs=new Set(current?.drafts.map(d=>d.id));
 for(const id of draftCardSelection)if(!draftIDs.has(id))draftCardSelection.delete(id);
 const bulkControls=current?.drafts.length?`<div class="assembly-toolbar assembly-draft-bulk">
  <label><input type="checkbox" id="assembly-select-drafts"> Select all drafts</label>
  <span id="assembly-draft-count" role="status"></span>
  <label class="assembly-draft-sort">Sort<select id="assembly-draft-sort">${[['newest','Newest created'],['oldest','Oldest created'],['edited','Recently edited']].map(([v,l])=>`<option value="${v}" ${assemblyDraftSort===v?'selected':''}>${l}</option>`).join('')}</select></label>
  <button class="secondary" id="assembly-export-drafts">Export selected</button>
  <button class="text-button danger-text" id="assembly-delete-drafts">Delete selected</button>
  <progress id="assembly-bulk-progress" hidden aria-label="Submitting draft actions"></progress>
 </div>`:'';
 const cover=id=>id&&assemblyBankSummary?`<img loading="lazy" src="bank-thumb/${esc(id)}" alt="">`:icon('film');
 const destinations=[...groups.keys()].filter(name=>name!==assemblyAesthetic&&name!=='Uncategorized');
 const draftCard=d=>`<article class="assembly-project-item"><label class="assembly-draft-select"><input type="checkbox" data-select-draft="${esc(d.id)}" aria-label="Select draft ${esc(d.title)}" ${draftCardSelection.has(d.id)?'checked':''}> Select</label><button class="assembly-draft" data-draft="${esc(d.id)}"><span class="assembly-project-cover">${d.mode==='image'?`<img loading="lazy" src="api/assembly/source/${esc(d.id)}/photo" alt="">`:cover(d.cover_clip)}${assemblyDraftKind(d)?`<span class="assembly-kind-badge">${assemblyDraftKind(d)}</span>`:''}</span><div><h3>${esc(d.title)}</h3><p>${d.mode==='image'?'Image · Photo post':`${esc(d.audio?.song_title||'')} · ${(d.frames/30).toFixed(2)}s · ${d.cut_count??d.sequence.length} cuts`}</p>${d.created?`<p class="assembly-draft-created">Created <time datetime="${new Date(d.created*1000).toISOString()}">${esc(assemblyCreatedLabel(d.created))}</time></p>`:''}<span id="assembly-row-job-${esc(d.id)}" class="assembly-row-job">${esc(assemblyJobLabel(d.job))}</span></div></button>${destinations.length?`<button class="text-button assembly-move" data-move-draft="${esc(d.id)}" aria-label="Move ${esc(d.title)} to an aesthetic">Move to aesthetic</button>`:''}<button type="button" class="text-button danger-text assembly-move" data-delete-draft="${esc(d.id)}" aria-label="Delete draft ${esc(d.title)}">Delete draft</button></article>`;
 const content=current
  ? current.drafts.length?assemblyTypeFilterHTML()+(current.drafts.some(d=>assemblyTypeMatches(d,assemblyTypeFilter))?assemblyDraftSections(sortAssemblyDrafts(current.drafts.filter(d=>assemblyTypeMatches(d,assemblyTypeFilter))),draftCard):'<p class="helper">No drafts of this type here.</p>'):'<div class="empty"><h2>No drafts in this aesthetic</h2><p>Create a draft from its clip banks to get started.</p></div>'
  : `<div class="assembly-aesthetic-grid">${[...groups.values()].map(item=>`<button class="assembly-aesthetic-card" data-aesthetic="${esc(item.name)}"><span class="assembly-aesthetic-cover">${cover(item.cover)}</span><span class="assembly-aesthetic-info"><strong>${esc(item.name)}</strong><small>${item.drafts.length} ${item.drafts.length===1?'draft':'drafts'} ${assemblyBankSummary?'· '+item.clipCount+' clips':''}</small></span></button>`).join('')||(assemblyBankSummary?'<div class="empty"><h2>No aesthetics yet</h2><p>Export clips to populate your clip banks.</p></div>':assemblyBankError?'':'<p class="helper" role="status">Opening clip banks…</p>')}</div>`;
 main.innerHTML=`${current?'<button class="back" id="assembly-all-aesthetics">'+icon('back')+'All aesthetics</button>':''}
 <section class="page-heading"><div><h1>${current?esc(current.name):'Create videos'}</h1><p>${current?'Drafts in this aesthetic.':'Open an aesthetic to see its drafts.'}</p></div><div class="item-actions"><button class="secondary" id="assembly-storage">Assembly storage</button><button class="secondary" id="assembly-review-feed">${icon('play')}Review feed</button><button class="primary" id="assembly-new">${icon('plus')}Create video</button></div></section>${typeof recipeDoneStrip==='function'?recipeDoneStrip():''}${assemblyBankError?'<p class="helper">Clip bank counts are unavailable. <button class="text-button" id="assembly-retry-banks">Retry clip banks</button></p>':''}${bulkControls}${content}`;
 const retryBanks=$('#assembly-retry-banks');if(retryBanks)retryBanks.onclick=()=>{assemblyLoaded=false;loadAssemblyOverview()};
 $('#assembly-storage').onclick=openAssemblyStorage;
 $('#assembly-review-feed').onclick=()=>openReviewFeed({});
 if(typeof bindRecipeDoneStrip==='function')bindRecipeDoneStrip();
 document.querySelectorAll('[data-draft-type]').forEach(b=>b.onclick=()=>{assemblyTypeFilter=b.dataset.draftType;renderAssembly()});
 $('#assembly-new').onclick=()=>startAssembly(current?{aesthetic:current.name}:{});
 if(current)$('#assembly-all-aesthetics').onclick=()=>{assemblyAesthetic=null;renderAssembly()};
 document.querySelectorAll('[data-aesthetic]').forEach(el=>el.onclick=()=>{assemblyAesthetic=el.dataset.aesthetic;renderAssembly()});
 if(bulkControls)bindDraftCardSelection(current.drafts);
 if($('#assembly-draft-sort'))$('#assembly-draft-sort').onchange=e=>{assemblyDraftSort=e.target.value;try{localStorage.setItem('frameDraftSort',assemblyDraftSort)}catch{}renderAssembly()};
 document.querySelectorAll('[data-select-day]').forEach(button=>button.onclick=()=>{
  const boxes=[...document.querySelectorAll(`[data-day-section="${button.dataset.selectDay}"] [data-select-draft]`)];
  const all=boxes.every(box=>box.checked);
  boxes.forEach(box=>{if(box.checked===all){box.checked=!all;box.dispatchEvent(new Event('change'))}});
 });
 if(!current)renderRecipesRow();
 document.querySelectorAll('[data-draft]').forEach(el=>el.onclick=()=>openAssembly(el.dataset.draft));
 document.querySelectorAll('[data-delete-draft]').forEach(button=>button.onclick=()=>{
  const draft=current.drafts.find(item=>item.id===button.dataset.deleteDraft);
  confirmAssemblyDraftRemoval(draft,()=>{
   assemblyDrafts=assemblyDrafts.filter(item=>item.id!==draft.id);
   if(view==='create'&&!assemblyDraft&&!assemblySetup)renderAssembly();
  });
 });
 document.querySelectorAll('[data-move-draft]').forEach(button=>button.onclick=()=>{
  const draft=current.drafts.find(item=>item.id===button.dataset.moveDraft);
  openAssemblyMove(draft,destinations);
 });
}
function bindDraftCardSelection(drafts){
 const selectAll=$('#assembly-select-drafts'),count=$('#assembly-draft-count');
 const exportButton=$('#assembly-export-drafts'),deleteButton=$('#assembly-delete-drafts');
 const boxes=[...document.querySelectorAll('[data-select-draft]')];
 const refresh=()=>{
  const number=draftCardSelection.size;
  count.textContent=draftBulkBusy?`Submitting ${number} selected…`:`${number} selected`;
  selectAll.checked=number===drafts.length;
  selectAll.indeterminate=number>0&&number<drafts.length;
  selectAll.disabled=draftBulkBusy;
  boxes.forEach(box=>{box.checked=draftCardSelection.has(box.dataset.selectDraft);box.disabled=draftBulkBusy});
  exportButton.disabled=deleteButton.disabled=draftBulkBusy||!number;
  $('#assembly-bulk-progress').hidden=!draftBulkBusy;
 };
 const handleResult=(result,action)=>{
  const successful=new Set(result.succeeded);
  for(const id of successful)draftCardSelection.delete(id);
  if(action==='delete')assemblyDrafts=assemblyDrafts.filter(d=>!successful.has(d.id));
  if(view==='create'&&!assemblyDraft&&!assemblySetup)renderAssembly();
  const message=action==='delete'?`${successful.size} moved to Trash`:`${successful.size} MP4 exports queued`;
  const failures=result.failed.map(f=>`${drafts.find(d=>d.id===f.id)?.title||'Draft'}: ${f.error}`);
  toast(message+(failures.length?` · ${failures.length} skipped · ${failures[0]}`:''));
 };
 selectAll.onchange=()=>{
  draftCardSelection=new Set(selectAll.checked?drafts.map(d=>d.id):[]);
  refresh();
 };
 boxes.forEach(box=>box.onchange=()=>{
  if(box.checked)draftCardSelection.add(box.dataset.selectDraft);
  else draftCardSelection.delete(box.dataset.selectDraft);
  refresh();
 });
 exportButton.onclick=async()=>{
  const ids=[...draftCardSelection];
  draftBulkBusy=true;refresh();
  try{
   const result=await api('assembly/bulk',{action:'export',ids});
   draftBulkBusy=false;
   handleResult(result,'export');
   await pollAssembly(true);
  }catch(error){draftBulkBusy=false;refresh();toast(error.message)}
 };
 deleteButton.onclick=()=>{
  const ids=[...draftCardSelection];
  removeFrameItem({
   title:`Delete ${ids.length} selected drafts?`,
   description:'Each selected draft and its preview will move to Trash. Finished MP4 exports and source media stay on your drive.',
   label:'Move drafts to Trash',route:'assembly/bulk',payload:{action:'delete',ids},
   onRemoved:result=>handleResult(result,'delete')
  });
 };
 refresh();
}
function confirmAssemblyDraftRemoval(draft,onRemoved){
 removeFrameItem({
  title:'Delete this video draft?',description:`“${draft.title}” and its preview will move to Trash. Finished MP4 exports and source media stay on your drive.`,
  label:'Delete draft',route:'assembly/delete',id:draft.id,onRemoved:()=>{
   onRemoved();
   toast('Draft moved to Trash.');
  }
 });
}
function openAssemblyMove(draft,destinations){
 let dialog=$('#assembly-move-dialog');
 if(!dialog){
  dialog=document.createElement('dialog');
  dialog.id='assembly-move-dialog';
  dialog.setAttribute('aria-labelledby','assembly-move-title');
  document.body.append(dialog);
 }
 dialog.innerHTML=`<form><h2 id="assembly-move-title">Move to aesthetic</h2><p>${esc(draft.title)}</p>
  <label>Destination<select name="aesthetic" required><option value="">Choose an aesthetic</option>${destinations.map(name=>`<option value="${esc(name)}">${esc(name)}</option>`).join('')}</select></label>
  <p id="assembly-move-status" role="status"></p><footer><button type="button" class="secondary">Cancel</button><button type="submit" class="primary">Move draft</button></footer></form>`;
 const form=dialog.querySelector('form'),cancel=form.querySelector('[type=button]'),submit=form.querySelector('[type=submit]');
 cancel.onclick=()=>dialog.close();
 dialog.oncancel=event=>{if(submit.disabled)event.preventDefault()};
 form.onsubmit=async event=>{
  event.preventDefault();
  cancel.disabled=submit.disabled=true;
  const status=$('#assembly-move-status');
  status.textContent='Moving draft…';
  try{
   const moved=await api('assembly/move',{id:draft.id,aesthetic:form.elements.aesthetic.value});
   assemblyDrafts=assemblyDrafts.map(item=>item.id===moved.id?{...item,aesthetic:moved.aesthetic}:item);
   dialog.close();
   if(view==='create')renderAssembly();
   toast('Draft moved to '+moved.aesthetic+'.');
  }catch(error){status.textContent=error.message}
  finally{cancel.disabled=submit.disabled=false}
 };
 dialog.showModal();
}
async function openAssemblyStorage(){
 let dialog=$('#assembly-storage-dialog');
 if(!dialog){
  dialog=document.createElement('dialog');
  dialog.id='assembly-storage-dialog';
  dialog.setAttribute('aria-labelledby','assembly-storage-title');
  document.body.append(dialog);
 }
 dialog.innerHTML='<header><h2 id="assembly-storage-title">Assembly storage</h2><button class="secondary" id="assembly-storage-close">Done</button></header><p class="helper">New MP4 exports save to '+esc(frameConfig.exports||'Frame Exports')+'.</p><div id="assembly-storage-body" role="region" aria-label="Previews and exports"><p role="status">Checking assembly storage…</p></div>';
 $('#assembly-storage-close').onclick=()=>dialog.close();
 if(!dialog.open)dialog.showModal();
 const body=$('#assembly-storage-body');
 try{
  const report=await api('assembly/storage');
  if(!dialog.open||!body.isConnected)return;
  const older=report.exports.filter(file=>!file.latest);
  const storageSize=size=>size>=1024**2?bytes(size):`${Math.ceil(size/1024)} KB`;
  body.innerHTML=`<section><h3>Regenerable previews</h3><p>${report.preview_count} previews · ${storageSize(report.preview_bytes)} available to clear${report.active_previews?` · ${report.active_previews} in use`:''}</p><button class="secondary" id="assembly-clear-previews" ${report.preview_count?'':'disabled'}>Clear previews</button></section>
   <section><h3>Photo cache</h3><p>${storageSize(report.photo_cache_bytes||0)} of thumbnails and render images · Frame recreates them as needed.</p><button class="secondary" id="assembly-clear-photo-cache" ${report.photo_cache_bytes?'':'disabled'}>Clear photo cache</button></section>
   <section><h3>Rendered MP4s</h3><p>${older.length} older or unlinked · ${storageSize(older.reduce((total,file)=>total+file.bytes,0))} · Trash files individually.</p>
   <ul>${report.exports.map((file,index)=>`<li><div><strong>${esc(file.title)}</strong><small>Revision ${file.revision} · ${esc(new Date(file.created*1000).toLocaleDateString())} · ${storageSize(file.bytes)} ${file.latest?'· Latest linked export':''}</small></div><button class="text-button danger-text" data-trash-assembly-export="${index}" aria-label="Trash ${esc(file.title)}, revision ${file.revision}" ${file.busy?'disabled':''}>Move to Trash</button></li>`).join('')||'<li>No assembly exports yet.</li>'}</ul></section>`;
  $('#assembly-clear-previews').onclick=()=>removeFrameItem({
   title:'Clear assembly previews?',description:'Frame can regenerate these previews. Your drafts, source links, and rendered MP4s stay in place.',
   label:'Clear previews',route:'assembly/clear-previews',payload:{},onRemoved:async result=>{
    toast(`Cleared ${result.files} previews · ${storageSize(result.bytes)} freed.`);
    await openAssemblyStorage();
   }
  });
  $('#assembly-clear-photo-cache').onclick=()=>removeFrameItem({
   title:'Clear the photo cache?',description:'Frame can recreate these thumbnails and render images. Your photos, photo banks and drafts stay in place.',
   label:'Clear photo cache',route:'photos/clear-cache',payload:{},onRemoved:async result=>{
    toast(`Cleared ${result.files} cached images · ${storageSize(result.bytes)} freed.`);
    await openAssemblyStorage();
   }
  });
  body.querySelectorAll('[data-trash-assembly-export]').forEach(button=>button.onclick=()=>{
   const file=report.exports[Number(button.dataset.trashAssemblyExport)];
   removeFrameItem({
    title:'Move this MP4 to Trash?',description:`${file.title}, revision ${file.revision}. The draft and its source clips stay in Frame.`,
    label:'Move export to Trash',route:'assembly/trash-export',payload:{name:file.name},onRemoved:async()=>{
     toast('Export moved to Trash.');
     await openAssemblyStorage();
    }
   });
  });
 }catch(error){body.textContent=error.message}
}
async function openAssembly(id){if(assemblyDirty){await assemblySave();if(assemblyDirty){assemblyNotice('Finish or undo the current edits before opening another draft.');return}}try{assemblyDraft=await api('assembly/'+id);assemblyAesthetic=assemblyDraft.aesthetic||'Uncategorized';assemblyHistory=[];assemblyFuture=[];assemblySelected=0;assemblySelections=new Set([0]);assemblyConflict=false;assemblyError='';assemblySetup=false;renderAssemblyEditor();if(!assemblyHooksLoaded)loadAssemblyHooks().catch(e=>console.warn(e.message))}catch(e){assemblyNotice(e.message)}}
function assemblyOptions(items,selected,label){return items.map(x=>`<option value="${esc(x.id)}" ${x.id===selected?'selected':''}>${esc(label(x))}</option>`).join('')}
function assemblyRankedHooks(ids){const pool=new Set(ids),context=assemblyClips.filter(c=>pool.has(c.id)).map(c=>c.source_name+' '+c.title).join(' ').replaceAll('_',' ').toLowerCase();const score=h=>(h.visual_tags||[]).reduce((n,tag)=>n+(context.includes(String(tag).toLowerCase())?1:0),0);return assemblyHooks.filter(h=>h.status==='untested adaptation').sort((a,b)=>score(b)-score(a)||String(b.observed||'').localeCompare(String(a.observed||'')))}
function assemblySuggestedHook(ids){return assemblyRankedHooks(ids)[0]}
function assemblyPoolIDs(clips,collections,chosen,prefill=[]){const ids=new Set(chosen.has('prefill')?prefill:[]);for(const clip of clips)if(chosen.has('bank:'+clip.source_id))ids.add(clip.id);for(const collection of collections)if(chosen.has('collection:'+collection.id))for(const id of collection.clips)if(clips.some(c=>c.id===id))ids.add(id);return [...ids]}
function assemblyCollectionMatches(collection,clips,sources,query){const members=new Set(collection.clips),text=query.toLowerCase();return clips.some(clip=>members.has(clip.id)&&sources.has(clip.source_id)&&(!text||[collection.name,clip.title,clip.source_name].join(' ').toLowerCase().includes(text)))}
function assemblyResetSongPrefill(){
 for(const key of ['song_id','section_id','start','end'])delete assemblyPrefill[key];
}
/* The clip-bank and photo-bank pickers shared by the Create videos form and the recipe editor (same element IDs; one form shows at a time). */
function assemblyBankPickerHTML(){return `<fieldset class="assembly-bank-picker"><legend>Clip banks</legend><p class="helper" id="assembly-primary-aesthetic"></p><p class="helper">Choose one or mix several. Folder filters help you find packs; checked banks stay selected.</p><div id="assembly-bank-filters"></div><div class="assembly-bank-tools"><input id="assembly-bank-search" type="search" placeholder="Find Tate McRae, DJ sets…" aria-label="Find clip banks"><button type="button" class="secondary" id="assembly-bank-add">Select visible banks</button><button type="button" class="text-button" id="assembly-bank-clear">Clear selection</button></div><div id="assembly-bank-list"></div><p id="assembly-bank-summary" role="status"></p></fieldset><fieldset class="assembly-bank-picker assembly-photo-picker"><legend>Photo banks</legend><p class="helper">Optional. Drafts mix beat-cut photo flashes and stacks between clips.</p><div class="assembly-bank-tools"><button type="button" class="secondary" id="assembly-add-photos">Add photos</button></div><div id="assembly-photo-list"><p class="helper">Loading photo banks…</p></div><p id="assembly-photo-summary" role="status"></p></fieldset>`}
function assemblyBankPicker({chosen=new Set(),parent='All',prefillClips=[],onChange=()=>{}}={}){
 let child='All',query='';
 const sources=[...new Map(assemblyClips.map(c=>[c.source_id,{id:c.source_id,name:c.source_name}])).values()];
 const banks=sources.map(source=>{const clips=assemblyClips.filter(c=>c.source_id===source.id),[parent,child]=folderCategories(clips[0]?.source,clips[0]?.category);return {...source,parent,child,count:clips.length}});
 const visible=()=>banks.filter(b=>(parent==='All'||b.parent===parent)&&(child==='All'||b.child===child)&&[b.name,b.parent,b.child].join(' ').toLowerCase().includes(query.toLowerCase()));
 const selectedIDs=()=>assemblyPoolIDs(assemblyClips,assemblyCollections,chosen,prefillClips);
 const primary=()=>{const key=[...chosen][0];const bank=banks.find(b=>'bank:'+b.id===key);if(bank)return bank.parent;const ids=key==='prefill'?prefillClips:assemblyCollections.find(c=>'collection:'+c.id===key)?.clips;const clip=assemblyClips.find(c=>c.id===ids?.[0]);return clip?folderCategories(clip.source,clip.category)[0]:'Uncategorized'};
 const summary=()=>{
  const count=selectedIDs().length;
  $('#assembly-primary-aesthetic').textContent=chosen.size?'Primary aesthetic: '+primary():'Select a primary bank first.';
  $('#assembly-bank-summary').textContent=`${chosen.size} selected packs / collections · ${count} unique clips${count>2000?' · Drafts use a balanced sample of 2,000':''}`;
  onChange();
 };
 const drawBanks=()=>{$('#assembly-bank-list').innerHTML=(prefillClips.length?`<label class="assembly-bank-option"><input type="checkbox" data-assembly-bank="prefill" ${chosen.has('prefill')?'checked':''}>Selected clips from your library (${prefillClips.length})</label>`:'')+visible().map(b=>`<label class="assembly-bank-option"><input type="checkbox" data-assembly-bank="bank:${esc(b.id)}" ${chosen.has('bank:'+b.id)?'checked':''}><span>${esc(clean(b.name))}<small>${esc(b.parent)} / ${esc(b.child)} · ${b.count} clips</small></span></label>`).join('')+assemblyCollections.filter(c=>assemblyCollectionMatches(c,assemblyClips,new Set(banks.filter(b=>(parent==='All'||b.parent===parent)&&(child==='All'||b.child===child)).map(b=>b.id)),query)).map(c=>`<label class="assembly-bank-option"><input type="checkbox" data-assembly-bank="collection:${esc(c.id)}" ${chosen.has('collection:'+c.id)?'checked':''}>Collection: ${esc(c.name)}</label>`).join('');document.querySelectorAll('[data-assembly-bank]').forEach(el=>el.onchange=()=>{el.checked?chosen.add(el.dataset.assemblyBank):chosen.delete(el.dataset.assemblyBank);summary()});summary()};
 const drawFilters=()=>{const parents=[...new Set(banks.map(b=>b.parent))],children=[...new Set(banks.filter(b=>b.parent===parent).map(b=>b.child))];$('#assembly-bank-filters').innerHTML=`<div class="tabs">${['All',...parents].map(p=>`<button type="button" class="tab ${p===parent?'active':''}" data-assembly-parent="${esc(p)}">${esc(p==='All'?'All folders':p)}</button>`).join('')}</div>${parent==='All'?'':`<div class="tabs">${['All',...children].map(c=>`<button type="button" class="tab ${c===child?'active':''}" data-assembly-child="${esc(c)}">${esc(c==='All'?'All '+parent:c)}</button>`).join('')}</div>`}`;document.querySelectorAll('[data-assembly-parent]').forEach(el=>el.onclick=()=>{parent=el.dataset.assemblyParent;child='All';drawFilters();drawBanks()});document.querySelectorAll('[data-assembly-child]').forEach(el=>el.onclick=()=>{child=el.dataset.assemblyChild;drawFilters();drawBanks()})};
 $('#assembly-bank-search').oninput=e=>{query=e.target.value;drawBanks()};$('#assembly-bank-add').onclick=()=>{visible().forEach(b=>chosen.add('bank:'+b.id));drawBanks()};$('#assembly-bank-clear').onclick=()=>{chosen.clear();drawBanks()};drawFilters();drawBanks();
 return {chosen,selectedIDs,primary};
}
function assemblyPhotoPicker(){
 const drawPhotos=()=>{const list=$('#assembly-photo-list');if(!list)return;const {banks,photos}=assemblyPhotoData;list.innerHTML=banks.length?photoBankOptions(banks,assemblyPhotoChosen):'<p class="helper">No photo banks yet. Add photos to make one.</p>';list.querySelectorAll('[data-photo-bank]').forEach(box=>box.onchange=()=>{box.checked?assemblyPhotoChosen.add(box.dataset.photoBank):assemblyPhotoChosen.delete(box.dataset.photoBank);drawPhotos()});const count=assemblyPhotoIDs(photos,assemblyPhotoChosen).length;$('#assembly-photo-summary').textContent=assemblyPhotoChosen.size?`${assemblyPhotoChosen.size} photo bank${assemblyPhotoChosen.size===1?'':'s'} · ${count} photos`:''};
 const loadPhotos=async()=>{try{assemblyPhotoData=await api('photos');const known=new Set(assemblyPhotoData.banks.map(b=>b.id));assemblyPhotoChosen=new Set([...assemblyPhotoChosen].filter(id=>known.has(id)))}catch(error){assemblyNotice(error.message)}drawPhotos()};
 $('#assembly-add-photos').onclick=()=>openPhotoImport(loadPhotos);loadPhotos();
}
/* StretchTok: one clip (or one range of a long clip) under one song section, no beat cuts, stretched to fill. */
let assemblySetupMode='montage';
const ASSEMBLY_MODES=[['montage','Montage','Beat-cut sequence from your clip banks'],['stretchtok','StretchTok','One clip, one song, no cuts · stretched to fill'],['giftok','GIFTok','A GIF looped under one song · stretched to fill'],['image','Image','One image + hook · sent as a Photo post']];
const STRETCH_ASPECTS=[['9:16','9:16 · full'],['3:4','3:4'],['4:5','4:5'],['1:1','1:1']];
const STRETCH_SHORT=[['trim','Trim the song','The video ends with the clip'],['slow','Slow the clip','Down to 0.5×, then trims'],['loop','Loop the clip','Restarts from its start point']];
// Mirrors assembly.single_take: how one take covers the song section when the clip runs short.
function stretchTokPlan(clipSeconds,start,songSeconds,shortClip='trim'){
 const frames=Math.round(songSeconds*30),need=frames/30,available=clipSeconds-start;
 if(available+.0001>=need)return {speed:1,seconds:need,loops:1,trimmed:false};
 const usable=Math.floor(available*30+1e-6);
 if(usable<30)return {error:`Only ${Math.max(0,available).toFixed(2)}s of footage remains after the start. Choose an earlier start or a longer clip.`};
 if(shortClip==='loop')return {speed:1,seconds:need,loops:Math.ceil(frames/usable),trimmed:false};
 if(shortClip==='slow'){
  const speed=Math.floor(available/need*10000)/10000;
  if(speed>=.5)return {speed,seconds:need,loops:1,trimmed:false};
  return {speed:.5,seconds:Math.floor(available/.5*30+1e-6)/30,loops:1,trimmed:true};
 }
 return {speed:1,seconds:usable/30,loops:1,trimmed:true};
}
function stretchTokPlanText(plan,songSeconds){
 if(plan.error)return plan.error;
 if(plan.loops>1)return `Clip loops ${plan.loops} times at real speed to cover the ${songSeconds.toFixed(1)}s section.`;
 const speed=plan.speed===1?'real speed':`${plan.speed.toFixed(2)}× slow motion`;
 return plan.trimmed?`One take at ${speed}. The song is trimmed to ${plan.seconds.toFixed(1)}s so it ends with the clip.`:`One take at ${speed} for the whole ${plan.seconds.toFixed(1)}s section.`;
}
function assemblyStretchCardHTML(){
 return `<section class="assembly-setup-card assembly-stretch-card" id="assembly-stretch" hidden><h2>StretchTok</h2>
 <fieldset class="assembly-reframe"><legend>Source clip</legend><div class="assembly-pair assembly-stretch-toggle" role="group" aria-label="Source clip">${[['rotate','Rotate through banks'],['pick','Pick one clip']].map(([value,label])=>`<button type="button" class="secondary" data-stretch-source="${value}" aria-pressed="${value==='rotate'}">${label}</button>`).join('')}</div><p class="helper" id="assembly-stretch-source-help"></p>
 <div id="assembly-stretch-picker" hidden><input id="assembly-stretch-search" type="search" placeholder="Find a clip by title or source…" aria-label="Find a clip"><p class="helper" id="assembly-stretch-count"></p><div id="assembly-stretch-grid" class="assembly-stretch-grid"></div><button type="button" class="secondary" id="assembly-stretch-more" hidden>Show more clips</button>
 <div class="assembly-stretch-preview" id="assembly-stretch-preview" hidden><video id="assembly-stretch-video" muted playsinline controls preload="metadata"></video><p id="assembly-stretch-title"></p><label>Start in clip<input id="assembly-stretch-in" type="range" min="0" max="0" step="0.001" value="0"></label><div class="assembly-pair"><label>Start · seconds<input id="assembly-stretch-exact" type="number" min="0" step="0.001" value="0"></label><p id="assembly-stretch-range"></p></div></div></div></fieldset>
 <fieldset class="assembly-reframe" id="assembly-stretch-aspect-group"><legend>Stretch to fill</legend><div class="assembly-reframe-grid">${STRETCH_ASPECTS.map(([value,label])=>`<button type="button" class="secondary" data-stretch-aspect="${value}" aria-pressed="${value==='9:16'}">${label}</button>`).join('')}</div><p class="helper">The whole frame is squeezed into this shape. Nothing is cropped.</p></fieldset>
 <fieldset class="assembly-reframe" id="assembly-stretch-short-group"><legend>If the clip is shorter than the song</legend><div class="assembly-stretch-short" role="group" aria-label="Short clips">${STRETCH_SHORT.map(([value,label,text])=>`<button type="button" class="secondary" data-stretch-short="${value}" aria-pressed="${value==='trim'}"><strong>${label}</strong><span>${text}</span></button>`).join('')}</div></fieldset>
 <p id="assembly-stretch-summary" class="assembly-duration" role="status"></p></section>`;
}
function bindAssemblyStretch(form,selectedIDs){
 const state={source:'rotate',aspect:'9:16',short:'trim',clip:null,start:0,query:'',limit:24};
 const video=$('#assembly-stretch-video');
 const songSeconds=()=>Math.max(0,Number(form.elements.end?.value)-Number(form.elements.start?.value));
 const press=(attribute,value)=>form.querySelectorAll(`[${attribute}]`).forEach(b=>b.setAttribute('aria-pressed',String(b.getAttribute(attribute)===value)));
 const gifOnly=()=>assemblySetupMode==='giftok';
 const candidates=()=>assemblyStretchCandidates(assemblyClips,selectedIDs(),state.query,gifOnly());
 const drawGrid=()=>{
  const grid=$('#assembly-stretch-grid');if(!grid)return;
  const clips=candidates(),song=songSeconds();
  $('#assembly-stretch-count').textContent=selectedIDs().length?`${clips.length} clips · longest first · ${clips.filter(c=>c.duration+.0001>=song).length} cover the whole ${song.toFixed(1)}s section`:'Choose a clip bank first.';
  grid.innerHTML=clips.slice(0,state.limit).map(c=>`<button type="button" class="assembly-picker-card ${state.clip?.id===c.id?'active':''}" data-stretch-clip="${esc(c.id)}" aria-label="Use ${esc(c.title)}" aria-pressed="${state.clip?.id===c.id}"><img loading="lazy" src="bank-thumb/${esc(c.id)}" alt=""><strong>${c.duration.toFixed(1)}s</strong><span>${esc(c.title)}</span></button>`).join('');
  $('#assembly-stretch-more').hidden=clips.length<=state.limit;
  grid.querySelectorAll('[data-stretch-clip]').forEach(b=>b.onclick=()=>choose(assemblyClips.find(c=>c.id===b.dataset.stretchClip)));
 };
 const summary=()=>{
  const el=$('#assembly-stretch-summary');if(!el)return;const song=songSeconds();
  $('#assembly-stretch-source-help').textContent=state.source==='pick'?'Choose the clip and where its take starts. Long sets and streams work: pick the range you want.':'Each draft takes a different clip from the chosen banks and starts at a random point. Clips that cover the whole section are used first.';
  if(state.source==='pick'){
   el.textContent=state.clip?(gifOnly()?`The GIF loops on its ${state.clip.duration.toFixed(2)}s length for the whole ${song.toFixed(1)}s section.`:stretchTokPlanText(stretchTokPlan(state.clip.duration,state.start,song,state.short),song)):'Pick a clip to see how it covers the song.';
   $('#assembly-stretch-range').textContent=state.clip?`Plays ${state.start.toFixed(2)}–${Math.min(state.clip.duration,state.start+song).toFixed(2)}s of ${state.clip.duration.toFixed(1)}s`:'';
  }else{
   const clips=assemblyStretchCandidates(assemblyClips,selectedIDs(),'',gifOnly()),long=clips.filter(c=>c.duration+.0001>=song).length;
   if(gifOnly()){el.textContent=clips.length?`${clips.length} GIFs to rotate through. Each loops on its own length for the whole ${song.toFixed(1)}s section.`:'Choose banks that have GIFs. Add GIFs from Clip banks.';return}
   el.textContent=clips.length?`${long} of ${clips.length} clips cover the whole ${song.toFixed(1)}s section.${long?'':' '+stretchTokPlanText(stretchTokPlan(Math.max(...clips.map(c=>c.duration)),0,song,state.short),song)}`:'Choose clip banks to rotate through.';
  }
 };
 const setStart=(value,typing=false)=>{
  if(!state.clip)return;
  state.start=Math.max(0,Math.min(Math.max(0,state.clip.duration-1),Number(value)||0));
  $('#assembly-stretch-in').value=state.start;if(!typing)$('#assembly-stretch-exact').value=state.start.toFixed(3);
  if(video.readyState>=1)video.currentTime=state.start;
  summary();
 };
 const choose=clip=>{
  if(!clip)return;state.clip=clip;$('#assembly-stretch-preview').hidden=false;
  $('#assembly-stretch-title').textContent=`${clip.title} · ${clean(clip.source_name)} · ${clip.duration.toFixed(1)}s`;
  for(const id of ['assembly-stretch-in','assembly-stretch-exact'])$('#'+id).max=Math.max(0,clip.duration-1);
  video.pause();video.src='bank-clip/'+clip.id;video.onloadedmetadata=()=>{video.currentTime=state.start};
  setStart(0);drawGrid();
 };
 // The preview plays only the chosen range, looping back to its start.
 video.ontimeupdate=()=>{if(!video.paused&&state.clip&&video.currentTime>=state.start+Math.max(1,songSeconds()))video.currentTime=state.start};
 form.querySelectorAll('[data-stretch-source]').forEach(b=>b.onclick=()=>{state.source=b.dataset.stretchSource;press('data-stretch-source',state.source);$('#assembly-stretch-picker').hidden=state.source!=='pick';if(state.source!=='pick')video.pause();drawGrid();summary()});
 form.querySelectorAll('[data-stretch-aspect]').forEach(b=>b.onclick=()=>{state.aspect=b.dataset.stretchAspect;press('data-stretch-aspect',state.aspect)});
 form.querySelectorAll('[data-stretch-short]').forEach(b=>b.onclick=()=>{state.short=b.dataset.stretchShort;press('data-stretch-short',state.short);summary()});
 $('#assembly-stretch-search').oninput=e=>{state.query=e.target.value;state.limit=24;drawGrid()};
 $('#assembly-stretch-more').onclick=()=>{state.limit+=24;drawGrid()};
 $('#assembly-stretch-in').oninput=e=>setStart(e.target.value);
 $('#assembly-stretch-exact').oninput=e=>setStart(e.target.value,true);$('#assembly-stretch-exact').onchange=e=>setStart(e.target.value);
 // Song section changes re-render its fields; listen on the form so the plan follows them.
 form.addEventListener('input',e=>{if(['start','end'].includes(e.target.name))summary()});
 form.addEventListener('change',e=>{if(['song','section','start','end'].includes(e.target.name)){drawGrid();summary()}});
 $('#assembly-stretch-source-help').textContent='';
 return {
  refresh(){if(state.source==='pick')drawGrid();summary()},
  problem(){
   if(state.source==='pick'&&!state.clip)return 'Pick a clip for this StretchTok, or rotate through the chosen banks.';
   if(state.source==='pick'&&gifOnly()&&state.clip.kind!=='gif')return 'Pick a GIF for this GIFTok.';
   if(state.source==='pick'&&!gifOnly()){const plan=stretchTokPlan(state.clip.duration,state.start,songSeconds(),state.short);if(plan.error)return plan.error}
   return '';
  },
  payload(){if(gifOnly())return {mode:'giftok',aspect:state.aspect,...(state.source==='pick'?{clip_id:state.clip.id}:{})};return {mode:'stretchtok',aspect:state.aspect,short_clip:state.short,...(state.source==='pick'?{clip_id:state.clip.id,clip_start:state.start}:{})}},
  clear(){state.clip=null;$('#assembly-stretch-preview').hidden=true}
 };
}
function renderAssemblySetup(){
 const available=assemblySongs.filter(s=>s.availability==='available');
 main.innerHTML=`<section class="page-heading"><div><h1>Create video drafts</h1><p id="assembly-setup-lede">Choose clip banks, a song section, and how many versions to make.</p></div><button class="secondary" id="assembly-back">Back to drafts</button></section><form id="assembly-setup" class="assembly-form"><section class="assembly-setup-card assembly-setup-basics"><div class="assembly-mode-switch" role="group" aria-label="Draft format">${ASSEMBLY_MODES.map(([mode,label,text])=>`<button type="button" class="assembly-mode" data-setup-mode="${mode}" aria-pressed="${assemblySetupMode===mode}"><strong>${label}</strong><span>${text}</span></button>`).join('')}</div><h2>Drafts</h2><div class="assembly-pair"><label>Draft title<input name="title" maxlength="150" placeholder="Defaults to aesthetic · song"></label><label>Drafts to create<select name="count">${Array.from({length:10},(_,i)=>`<option>${i+1}</option>`).join('')}</select></label></div></section>${assemblyBankPickerHTML()}<section class="assembly-setup-card assembly-setup-audio"><h2>Audio &amp; timing</h2><label>Song<select name="song" required>${assemblyOptions(available,assemblyPrefill.song_id,s=>s.title)}</select></label><div id="assembly-song-section"></div><div class="assembly-pair" data-montage-only><label>Cut timing<select name="timing"><option value="beats">Saved beat grid, when available</option><option value="fixed">Fixed interval</option></select></label><label>Fixed interval · seconds<input name="interval" type="number" min="0.1" max="120" value="2" step="0.1"></label></div></section><section class="assembly-setup-card"><h2>Hook &amp; settings</h2><label>Hook<select name="hook"><option value="auto">Suggest from daily research</option>${assemblyPrefill.hook?'<option value="prefill" selected>Use the hook I chose</option>':''}<option value="none">No hook</option>${assemblyOptions(assemblyHooks,'',h=>h.text)}</select></label><p class="helper">The suggested hook is an untested variation from the monitor and your creative references. You can change it in the editor.</p><label class="assembly-check" data-montage-only><input name="reuse" type="checkbox">Allow clips to repeat if needed</label><p class="helper" data-montage-only>Footage fits the canvas without cropping. Clip audio is muted; your song supplies the soundtrack. Adjust the footage crop in the editor.</p><p class="helper" data-stretch-only>Clip audio is muted; your song supplies the soundtrack. Hook styles, lyrics, mirror and film bars work as in any draft.</p></section>${assemblyStretchCardHTML()}${assemblyImageCardHTML()}<div class="assembly-toolbar"><button class="primary" type="submit" ${available.length&&assemblyClips.length?'':'disabled'}>Generate drafts</button><progress id="assembly-create-progress" hidden aria-label="Building drafts"></progress><span id="assembly-creating" role="status"></span></div><p id="assembly-error" role="alert"></p></form>`;
 const form=$('#assembly-setup');
 let stretch=null;
 const {selectedIDs,primary}=assemblyBankPicker({chosen:new Set(assemblyPrefill.clips?.length?['prefill']:[]),parent:assemblyPrefill.aesthetic||'All',prefillClips:assemblyPrefill.clips||[],onChange:()=>stretch?.refresh()});
 assemblyPhotoPicker();
 stretch=bindAssemblyStretch(form,selectedIDs);
 const image=bindAssemblyImage(form);
 const setMode=mode=>{
  assemblySetupMode=mode;
  document.querySelectorAll('[data-setup-mode]').forEach(b=>b.setAttribute('aria-pressed',String(b.dataset.setupMode===mode)));
  const show=assemblyModeVisibility(mode),clipsPicker=form.querySelector('.assembly-bank-picker:not(.assembly-photo-picker)'),photoPicker=form.querySelector('.assembly-photo-picker'),audio=form.querySelector('.assembly-setup-audio');
  form.querySelectorAll('[data-montage-only]').forEach(el=>el.hidden=!show.montage);
  form.querySelectorAll('[data-stretch-only]').forEach(el=>el.hidden=!show.stretch);
  if(clipsPicker)clipsPicker.hidden=!show.clips;
  if(photoPicker)photoPicker.hidden=!show.photos;
  if(audio)audio.hidden=!show.audio;
  if(form.elements.song)form.elements.song.required=show.audio;
  $('#assembly-stretch').hidden=!show.stretch;
  $('#assembly-stretch-short-group').hidden=!show.short;
  if($('#assembly-stretch-aspect-group'))$('#assembly-stretch-aspect-group').hidden=!show.aspect;
  $('#assembly-image').hidden=!show.image;
  if(mode!=='stretchtok'&&mode!=='giftok')stretch.clear();
  $('#assembly-setup-lede').textContent={stretchtok:'One clip, one song, no cuts. The footage is stretched to fill the frame.',giftok:'A GIF from your clip banks, looped under one song section and stretched to fill.',image:'One image from your photo banks with its hook, posted as a TikTok Photo.'}[mode]||'Choose clip banks, a song section, and how many versions to make.';
  stretch.refresh();
 };
 document.querySelectorAll('[data-setup-mode]').forEach(b=>b.onclick=()=>setMode(b.dataset.setupMode));
 setMode(assemblySetupMode);
 const songFields=()=>{const song=available.find(s=>s.id===form.elements.song.value),section=song?.sections.find(s=>s.id===assemblyPrefill.section_id)||(!assemblyPrefill.end?song?.sections[0]:null),range=section||{start:assemblyPrefill.start??0,end:assemblyPrefill.end??song?.duration};$('#assembly-song-section').innerHTML=song?`<label>Song section<select name="section">${assemblyOptions(song.sections,section?.id,s=>s.name)}<option value="" ${section?'':'selected'}>Custom section</option></select></label><div class="assembly-pair"><label>Start · seconds<input name="start" type="number" min="0" max="${song.duration}" step="0.001" value="${range.start}" ${section?'readonly':''}></label><label>End · seconds<input name="end" type="number" min="0.034" max="${song.duration}" step="0.001" value="${range.end}" ${section?'readonly':''}></label></div><p id="assembly-duration" class="assembly-duration" role="status"></p><p class="helper">${song.beat_grid?`${song.beat_grid.bpm} BPM · cuts every ${song.beat_grid.cut_beats} beats`:'No saved beat grid. Set BPM in Audio library or use a fixed interval.'} · ${song.words.length} reviewed words</p>`:'<p>Add a song in the Audio library first.</p>';if(!song)return;const duration=()=>{$('#assembly-duration').textContent=`Video length: ${Math.max(0,Number(form.elements.end.value)-Number(form.elements.start.value)).toFixed(3)}s · follows this song section`};form.elements.section.onchange=()=>{const selected=song.sections.find(s=>s.id===form.elements.section.value);if(selected){form.elements.start.value=selected.start;form.elements.end.value=selected.end}form.elements.start.readOnly=!!selected;form.elements.end.readOnly=!!selected;duration()};form.elements.start.oninput=duration;form.elements.end.oninput=duration;duration()};songFields();form.elements.song.onchange=()=>{assemblyResetSongPrefill();songFields()};
 $('#assembly-back').onclick=()=>{assemblySetup=false;renderAssembly()};
 form.onsubmit=async e=>{
  e.preventDefault();const f=form.elements,ids=selectedIDs(),count=Number(f.count.value);
  const imageMode=assemblySetupMode==='image';
  if(!ids.length&&!imageMode){assemblyNotice('Choose at least one clip bank.');return}
  const imagePost=imageMode?assemblyImagePayload(assemblyPhotoData.photos,assemblyPhotoChosen,image.fit()):null;
  if(imagePost&&!imagePost.photos.length){assemblyNotice('Choose a photo bank for the image drafts.');return}
  const stretchtok=assemblySetupMode==='stretchtok'||assemblySetupMode==='giftok';
  if(stretchtok){const problem=stretch.problem();if(problem){assemblyNotice(problem);return}}
  const hook=f.hook.value==='none'?'':f.hook.value==='prefill'?assemblyPrefill.hook:f.hook.value==='auto'?(assemblySuggestedHook(ids)?.text||''):(assemblyHooks.find(h=>h.id===f.hook.value)?.text||'');
  const hooks=[...new Map([hook,...assemblyRankedHooks(ids).map(h=>h.text)].filter(Boolean).map(text=>[text.trim().toLowerCase(),text])).values()].slice(0,count);
  if(count>1&&hooks.length<count){assemblyNotice(`Only ${hooks.length} distinct hooks are available. Sync the daily research or choose fewer drafts.`);return}
  const button=form.querySelector('[type=submit]'),started=Date.now(),status=$('#assembly-creating');button.disabled=true;const progress=$('#assembly-create-progress');progress.hidden=false;status.textContent='Checking source files · 0s elapsed';
  const timer=setInterval(()=>{status.textContent=`Checking source files and building ${count} ${count===1?'draft':'variants'} · ${Math.floor((Date.now()-started)/1000)}s elapsed`},500);
  try{
   const result=await api(count>1?'assembly/batch':'assembly/create',imagePost?{title:f.title.value,aesthetic:assemblyImageAesthetic(),count,hooks,hook,...imagePost}:{title:f.title.value,aesthetic:primary(),clips:ids,count,hooks,song_id:f.song.value,section_id:f.section.value,start:Number(f.start.value),end:Number(f.end.value),use_beats:f.timing.value==='beats',interval:Number(f.interval.value),reuse:f.reuse.checked,hook,photos:stretchtok?[]:assemblyPhotoIDs(assemblyPhotoData.photos,assemblyPhotoChosen),...(stretchtok?stretch.payload():{})});
   const skipped=(Array.isArray(result)?result[0]:result)?.photo_skipped;if(skipped)toast(`${skipped} photo${skipped===1?' was':'s were'} unavailable and skipped. Reconnect the drive or re-import that bank.`);
   if(count>1){assemblyAesthetic=primary();assemblySetup=false;assemblyDraft=null;assemblyLoaded=false;if(view==='create')renderAssembly();toast(`${result.length} drafts created.`)}
   else{assemblyDrafts.unshift(result);if(view==='create')await openAssembly(result.id);else toast('Sequence saved. Find it in Create videos.')}
  }catch(error){assemblyNotice(error.message);button.disabled=false;status.textContent=''}finally{clearInterval(timer);progress.hidden=true}
 };
}
function assemblyStale(){if($('#assembly-live-audio'))assemblyPlaybackUpdate()}
const assemblyPositions=[['hidden','Hide'],['upper','Top'],['middle','Middle'],['lower','Bottom']];
function assemblyPositionControls(draft){
 return `<div class="assembly-position-controls"><div class="assembly-position-heading"><h3>Text position</h3><label class="assembly-check"><input id="assembly-show-guides" type="checkbox" ${assemblyShowGuides?'checked':''}>Show boxes</label></div>${[['hook','Hook'],['lyric','Lyrics']].map(([kind,label])=>`<fieldset><legend>${label}</legend><div role="group" aria-label="${label} position">${assemblyPositions.map(([value,name])=>`<button type="button" class="secondary" data-position-kind="${kind}" data-position-value="${value}" aria-pressed="${draft[kind+'_position']===value}">${name}</button>`).join('')}</div></fieldset>`).join('')}</div>`;
}
function assemblySizeControls(kind,value){
 const label=kind==='hook'?'Hook':'Lyric';
 return `<div class="assembly-font-size-control"><label for="assembly-${kind}-size">${label} size</label><div>
 <button class="secondary" type="button" data-font-step="${kind}:-2" aria-label="Decrease ${label.toLowerCase()} size">A−</button>
 <input id="assembly-${kind}-size" type="number" min="${kind==='hook'?20:18}" max="100" value="${value}">
 <button class="secondary" type="button" data-font-step="${kind}:2" aria-label="Increase ${label.toLowerCase()} size">A+</button>
 </div></div>`;
}
function assemblyChangeSize(kind,size){
 const low=kind==='hook'?20:18;
 if(!Number.isFinite(size)||size<low||size>100)return false;
 assemblyChange(d=>d[kind+'_size']=size);
 const control=$('#assembly-'+kind+'-size');
 if(control)control.value=size;
 assemblyPlaybackUpdate();
 return true;
}
const assemblyPreviewPlatforms={blank:'Blank',tiktok:'TikTok',instagram:'Reels',youtube:'Shorts'};
let assemblyPreviewPlatform='blank';
function assemblyPreviewTabs(){
 return '<div class="assembly-platform-tabs" role="group" aria-label="Posting preview">'+Object.entries(assemblyPreviewPlatforms)
  .map(([id,label])=>'<button type="button" data-preview-platform="'+id+'" aria-pressed="'+(assemblyPreviewPlatform===id)+'">'+label+'</button>').join('')+'</div>';
}
function assemblyPlatformGuide(){
 const platform=assemblyPreviewPlatform;
 if(platform==='blank')return '';
 const top={tiktok:'Following <b>For You</b>',instagram:'<b>Reels</b>',youtube:'<b>Shorts</b>'}[platform];
 const action=(path,label)=>'<span><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round">'+path+'</svg>'+label+'</span>';
 const like=platform==='youtube'?'<path d="M8 10v10H4V10zm0 0 4-7c2 0 3 1 2 4l-1 3h6l1 2-2 8H8"/>':'<path d="M20.8 4.6a5.5 5.5 0 0 0-7.8 0L12 5.7l-1.1-1.1a5.5 5.5 0 0 0-7.8 7.8L12 21l8.8-8.6a5.5 5.5 0 0 0 0-7.8z"/>';
 const save='<path d="M6 4h12v17l-6-4-6 4z"/>';
 const dislike='<path d="M8 4v10H4V4zm0 10 4 7c2 0 3-1 2-4l-1-3h6l1-2-2-8H8"/>';
 const send='<path d="m3 10 18-7-7 18-3-8-8-3zm8 3 10-10"/>';
 const comment='<path d="M20 11a8 8 0 0 1-8 8H5l1.4-3.3A8 8 0 1 1 20 11z"/>';
 const share='<path d="m14 4 7 7-7 6v-4c-5 0-8 2-11 5 1-6 4-9 11-9z"/>';
 const avatar='<span class="platform-avatar"></span>';
 return '<div class="platform-guide platform-'+platform+'"><header>'+top+'</header><div class="platform-actions">'+
  (platform==='tiktok'?avatar:'')+action(like,platform==='instagram'?'':'Like')+(platform==='youtube'?action(dislike,'Dislike'):'')+action(comment,platform==='instagram'?'':'Comment')+(platform==='tiktok'?action(save,'Save'):'')+action(platform==='instagram'?send:share,platform==='instagram'?'':'Share')+
  '</div><div class="platform-caption">'+(platform!=='tiktok'?avatar:'')+'<span><b>@youraccount</b><br>Video caption</span></div>'+(platform==='tiktok'?'<footer><span>Home</span><span>Friends</span><span>+</span><span>Inbox</span><span>Profile</span></footer>':'')+'</div>';
}
function bindAssemblyPlatforms(){
 const buttons=[...document.querySelectorAll('[data-preview-platform]')];
 for(const button of buttons)button.onclick=()=>{
  assemblyPreviewPlatform=button.dataset.previewPlatform;
  for(const option of buttons)option.setAttribute('aria-pressed',String(option===button));
  $('#assembly-platform-guide').innerHTML=assemblyPlatformGuide();
 };
}
function renderAssemblyEditor(){
 if(assemblyDraft?.mode==='image')return renderImageEditor();
 const timelineScroll=$('#main .assembly-timeline-scroll')?.scrollLeft||0;
 const settingsScroll=$('#main .assembly-settings')?.scrollTop||0;
 const cutToolsOpen=$('.assembly-cut-tools')?.open;
 const previous=$('#assembly-live-audio'),same=previous?.dataset.draft===assemblyDraft.id;
 const position=same?previous.currentTime:assemblyDraft.audio.section.start,playing=same?!previous.paused:true;
 previous?.pause();main.classList.add('assembly-editing');
 const d=assemblyDraft,selected=d.sequence[assemblySelected],asset=d.assets.find(a=>a.id===selected?.clip_id);
 main.innerHTML=`<header class="assembly-editor-header"><div class="assembly-editor-heading"><button class="text-button" id="assembly-list">${icon('back')}Drafts</button><span id="assembly-save" role="status"></span><button class="secondary" id="assembly-undo">Undo</button><button class="secondary" id="assembly-redo">Redo</button><button class="text-button" id="assembly-retry-save">Retry save</button><button class="secondary" id="assembly-recover" ${assemblyConflict?'':'hidden'}>Load saved version · keep edits in Undo</button></div><input class="assembly-title" id="assembly-title" aria-label="Draft title" value="${esc(d.title)}" maxlength="160"><p class="helper">${esc(d.audio.song_title)} · ${d.audio.section.start.toFixed(3)}–${d.audio.section.end.toFixed(3)}s · output ${(d.frames/30).toFixed(3)}s · ${d.mode==='stretchtok'?'StretchTok · one take'+assemblySpeedLabel(d.sequence[0]?.speed):d.audio.beat_grid?d.audio.beat_grid.bpm+' BPM':'fixed cuts'}</p><p id="assembly-error" role="alert">${esc(assemblyError)}</p></header><div class="assembly-workspace"><section class="assembly-preview">${assemblyPreviewTabs()}<div class="assembly-preview-stage"><div class="assembly-canvas portrait" data-mirrored="${Boolean(d.mirror)}"><video id="assembly-video" muted playsinline preload="auto"></video><video id="assembly-outgoing" muted playsinline preload="auto" hidden></video><canvas id="assembly-frame-surface" hidden aria-hidden="true"></canvas><div id="assembly-live-lyrics" class="assembly-live-text"></div><div id="assembly-live-hook" class="assembly-live-text"></div><div id="assembly-position-guides" aria-hidden="true" ${assemblyShowGuides?'':'hidden'}><span></span><span></span><span></span></div><div id="assembly-platform-guide" aria-hidden="true">${assemblyPlatformGuide()}</div></div></div><audio id="assembly-live-audio" data-draft="${d.id}" src="api/assembly/source/${d.id}/song" preload="auto" hidden></audio><div class="assembly-preview-transport"><div class="assembly-toolbar"><button class="secondary" id="assembly-play">${icon('play')}Play</button><button class="primary" data-assembly-render="export">Export MP4</button><div id="assembly-export"></div></div><div class="assembly-seek-row"><span id="assembly-clock">0.00 / ${(d.frames/30).toFixed(2)}s</span><input id="assembly-seek" aria-label="Video playhead" type="range" min="0" max="${d.frames/30}" step="0.033333" value="0"></div><p id="assembly-preview-state" role="status">Loading source media…</p></div><div id="assembly-job" aria-live="polite"></div><details class="assembly-storage-details"><summary>Draft &amp; storage</summary><div class="item-actions"><button class="text-button" id="assembly-clean">Clear preview cache</button>${d.export?'<button class="text-button danger-text" id="delete-export">Delete latest export</button>':''}<button class="text-button danger-text" id="delete-draft">Delete draft</button></div></details></section><section class="assembly-settings" aria-label="Picture and text"><h2>Picture &amp; text</h2><div class="assembly-inspector-grid"><div class="assembly-text-controls"><button class="secondary" id="assembly-tiktok-style">Apply TikTok Sans style</button><fieldset class="assembly-hook-presets"><legend>Hook style presets</legend><div class="assembly-pair">
 <button type="button" class="secondary" data-hook-preset="white"><span class="hook-preview-white">Aa</span> White outline</button>
 <button type="button" class="secondary" data-hook-preset="yellow"><span class="hook-preview-yellow">Aa</span> Yellow text</button>
 </div></fieldset><div class="assembly-toolbar"><button class="secondary" id="assembly-hook-fx">Hook style / FX</button><button class="secondary" id="assembly-lyric-fx">Lyric style / FX</button></div><div class="assembly-toolbar assembly-text-quick">${[["hook","Hook"],["lyrics","Lyric"]].map(([target,label])=>{const style=target==="hook"?d.hook_style:d.lyric_style;return `<button class="secondary" type="button" data-text-quick="${target}:outline" aria-pressed="${Boolean(style?.outline&&!style?.invert)}" ${style?.invert?'disabled title="Outline is off while Invert is on"':''}>${label} outline</button><button class="secondary" type="button" data-text-quick="${target}:background" aria-pressed="${Boolean(style?.background)}">${label} background</button>`}).join("")}</div><label>Saved hook<select id="assembly-hook-choice"><option value="">Choose a saved hook…</option>${assemblyOptions(assemblyHooks,'',h=>h.text)}</select></label><label>Hook text · optional<textarea id="assembly-hook" maxlength="500" rows="3" placeholder="Leave empty for no hook">${esc(d.hook)}</textarea></label><button type="button" class="secondary" id="assembly-hook-gifs">Find GIFs for this hook</button></div><div class="assembly-picture-controls"><fieldset class="assembly-reframe"><legend>Reframe footage</legend><span class="helper">Fit to phone · 9:16 export</span><div class="assembly-reframe-grid">${['9:16','3:4','4:5','1:1','16:9','4:3','5:4','original'].map(ratio=>`<button class="secondary" type="button" data-reframe="${ratio}" aria-pressed="${assemblyReframeChoice(d)===ratio}">${ratio==='original'?'Original':ratio}</button>`).join('')}</div><div class="assembly-pair assembly-stretch-toggle" role="group" aria-label="Fill the box">${[[false,'Crop to fill'],[true,'Stretch to fill']].map(([value,label])=>`<button type="button" class="secondary" data-stretch-choice="${value}" aria-pressed="${assemblyStretched(d)===value}" ${value?'title="StretchTok: squeeze the whole frame into the box, no crop"':''}>${label}</button>`).join('')}</div></fieldset><fieldset class="assembly-reframe"><legend>Film bars · cover baked-in captions</legend><div class="assembly-pair">${[0,8,12,20].map(value=>`<button type="button" class="secondary" data-film-bars="${value}" aria-pressed="${(d.film_bars||0)===value}">${value?value+'%':'Off'}</button>`).join('')}</div><div class="assembly-toolbar"><button type="button" class="secondary" data-film-step="-1" aria-label="Reduce film bars">−</button><output id="assembly-film-bars-size">${d.film_bars||0}% each edge</output><button type="button" class="secondary" data-film-step="1" aria-label="Increase film bars">+</button></div><p class="helper">Black bars cover the top and bottom of the frame. Hook and lyric text stay above them.</p></fieldset><fieldset class="assembly-reframe"><legend>Clip audio · under the song</legend><div class="assembly-pair">${[0,15,30,50].map(value=>`<button type="button" class="secondary" data-clip-audio="${value}" aria-pressed="${(d.clip_audio||0)===value}">${value?value+'%':'Off'}</button>`).join('')}</div><label class="assembly-clip-audio"><input type="range" id="assembly-clip-audio" min="0" max="100" step="1" value="${d.clip_audio||0}" aria-label="Clip audio level"><output id="assembly-clip-audio-size">${assemblyClipAudioText(d.clip_audio)}</output></label><p class="helper">Mixes the clips' own sound under the song. 100% is as loud as the song. The live editor plays the song only, so use Hear the mix to check the balance.</p><button type="button" class="secondary" data-assembly-render="preview">Hear the mix</button>${d.preview?.url&&d.preview.revision===d.revision&&d.clip_audio?`<audio id="assembly-mix" class="assembly-mix" controls preload="metadata" src="${esc(d.preview.url)}?v=${d.preview.created}" aria-label="Song and clip audio mix"></audio>`:''}</fieldset><fieldset class="assembly-reframe"><legend>Mirror · flip footage left to right</legend><div class="assembly-pair">${[[false,"Off"],[true,"Mirrored"]].map(([value,label])=>`<button type="button" class="secondary" data-mirror-choice="${value}" aria-pressed="${Boolean(d.mirror)===value}">${label}</button>`).join("")}</div><p class="helper">Flips every clip and photo. Hook and lyric text stay readable.</p></fieldset><fieldset class="assembly-reframe"><legend>Solarize · SOLAR//NEG</legend><div class="assembly-pair" role="group" aria-label="Solarize curve">${[['off','Off'],['solar','Solar'],['negative','Negative']].map(([value,label])=>`<button type="button" class="secondary" data-solarize-curve="${value}" aria-pressed="${(d.solarize||'off').replace('_bw','')===value}">${label}</button>`).join('')}</div><div class="assembly-pair" role="group" aria-label="Solarize colour">${[[false,'Colour'],[true,'Black & white']].map(([value,label])=>`<button type="button" class="secondary" data-solarize-bw="${value}" aria-pressed="${(d.solarize||'off').endsWith('_bw')===value}" ${(d.solarize||'off')==='off'?'disabled':''}>${label}</button>`).join('')}</div><p class="helper">Treats every clip and photo. Hook and lyric text stay clean.</p></fieldset><fieldset class="assembly-reframe"><legend>Transitions</legend><div class="assembly-pair"><button class="secondary" type="button" data-transition="cut" aria-pressed="${(d.transition||'cut')==='cut'}">Hard cut</button><button class="secondary" type="button" data-transition="cross" aria-pressed="${(d.transition||'cut')==='cross'}">Cross dissolve</button><button class="secondary" type="button" data-transition="flash" aria-pressed="${(d.transition||'cut')==='flash'}">Flash dissolve</button></div></fieldset>${assemblyPositionControls(d)}<div class="assembly-pair">${assemblySizeControls('hook',d.hook_size)}${assemblySizeControls('lyric',d.lyric_size)}</div><label>Show hook until · seconds<input id="assembly-hook-end" type="number" min="0" max="${d.frames/30}" step="0.1" value="${d.hook_end}"></label><label class="assembly-check"><input id="assembly-lyrics" type="checkbox" ${d.lyrics?'checked':''}>Include reviewed lyric lines (${d.audio.words.length} words)</label><p class="helper">Audio and lyrics are saved with this draft.</p></div></div></section></div><section class="assembly-sequence"><div class="assembly-toolbar"><h2>Your sequence</h2><span>${d.sequence.length} cuts · ${(d.sequence.reduce((n,c)=>n+c.frames,0)/30).toFixed(2)} / ${(d.frames/30).toFixed(2)}s</span><button class="text-button" id="assembly-regenerate">Regenerate original sequence</button></div><div class="assembly-timeline-tools"><button class="secondary" id="assembly-reroll">${icon('refresh')}Reroll selected</button><button class="secondary" id="assembly-select-all" title="Select all clips (⌘A)">Select all</button><button class="secondary" id="assembly-deselect" title="Clear clip selection (⌘D)" ${assemblySelections.size?'':'disabled'}>Deselect</button><button class="secondary" id="assembly-select-mode" aria-pressed="${assemblySelectMode}">Select clips</button><button class="secondary" id="assembly-split">Split at playhead</button><button class="secondary" id="assembly-break" title="Split each selected clip at its midpoint and replace its second half">Break</button><button class="secondary" id="assembly-combine">Combine</button><label>Timeline zoom<input id="assembly-timeline-zoom" type="range" min="35" max="180" value="${assemblyScale}"></label><span>Click to swap · Shift-click to select several</span></div>${assemblyTimeline(d)}${selected?selected.type?photoBlockPanel(selected,assemblySelected,d.sequence.length,same&&cutToolsOpen):`<details class="assembly-cut-tools" ${same&&cutToolsOpen?'open':''}><summary>Selected clip · ${esc(asset.title||'Clip')}</summary><div class="assembly-cut-editor"><label>Selected clip<button class="secondary" id="assembly-replace">${esc(asset.title)} · Browse banks…</button></label><label>Source in · seconds<input id="assembly-cut-in" type="number" step="0.001" min="0" max="${Math.max(0,asset.duration-assemblySourceSpan(selected))}" value="${selected.in}"></label><label>Length · seconds<input id="assembly-cut-length" type="number" step="0.033333" min="0.033333" value="${selected.frames/30}"></label><fieldset class="assembly-cut-speed"><legend>Clip speed</legend><div role="group" aria-label="Clip speed">${[1,2].map(speed=>`<button type="button" class="secondary" data-cut-speed="${speed}" aria-pressed="${(selected.speed||1)===speed}">${speed}×</button>`).join('')}</div></fieldset>${photoConvertButtons('clip',Boolean(d.photo_assets?.length))}<div class="assembly-toolbar"><button class="secondary" id="assembly-earlier" ${assemblySelected?'':'disabled'}>Move earlier</button><button class="secondary" id="assembly-later" ${assemblySelected<d.sequence.length-1?'':'disabled'}>Move later</button><button class="text-button" id="assembly-remove">Remove cut</button></div></div></details>`:''}<p class="helper">Edits reflow the sequence. Its total must cover the full audio section before export. Footage is never stretched to fill a gap.</p></section>`;
 $('#assembly-list').onclick=async()=>{await assemblySave();if(assemblyDirty)return;assemblyDraft=null;assemblyLoaded=false;renderAssembly()};
 $('#delete-draft').onclick=()=>confirmAssemblyDraftRemoval(d,()=>{
  clearTimeout(assemblyTimer);assemblyDraft=null;assemblyDirty=false;assemblyError='';assemblyConflict=false;
  assemblyLoaded=false;renderAssembly();
 });
 if($('#delete-export'))$('#delete-export').onclick=()=>removeFrameItem({
  title:'Delete the latest MP4 export?',description:`The latest rendered file for “${d.title}” will move to Trash. You can export the draft again.`,
  label:'Move export to Trash',route:'assembly/delete-export',id:d.id,onRemoved:()=>{
   delete d.export;renderAssemblyEditor();toast('Export moved to Trash.');
  }
 });
 $('#assembly-title').oninput=e=>assemblyChange(d=>d.title=e.target.value);
 $('#assembly-retry-save').onclick=assemblySave;$('#assembly-recover').onclick=async()=>{try{const latest=await api('assembly/'+d.id);assemblyHistory.push(assemblyFields(assemblyDraft));assemblyDraft=latest;assemblyDirty=false;assemblyConflict=false;assemblyError='';assemblyVersion++;renderAssemblyEditor()}catch(e){assemblyNotice(e.message)}};
 const undo=forward=>{const from=forward?assemblyFuture:assemblyHistory,to=forward?assemblyHistory:assemblyFuture;if(!from.length)return;to.push(assemblyFields(assemblyDraft));Object.assign(assemblyDraft,from.pop());assemblySelected=Math.min(assemblySelected,assemblyDraft.sequence.length-1);assemblyVersion++;assemblyDirty=true;assemblyError='';renderAssemblyEditor();assemblySave()};$('#assembly-undo').onclick=()=>undo(false);$('#assembly-redo').onclick=()=>undo(true);
 for(const key of ['hook','hook_end','lyrics']){const el=$('#assembly-'+key.replaceAll('_','-'));el[key==='hook'?'oninput':'onchange']=()=>{assemblyChange(d=>d[key]=key==='lyrics'?el.checked:['hook_size','hook_end'].includes(key)?Number(el.value):el.value);assemblyRefreshTextLanes()}}
 $('#assembly-show-guides').onchange=e=>{
  assemblyShowGuides=e.target.checked;
  $('#assembly-position-guides').hidden=!assemblyShowGuides;
 };
 const positions=document.querySelectorAll('[data-position-kind]');
 positions.forEach(button=>button.onclick=()=>{
  const {positionKind,positionValue}=button.dataset;
  assemblyChange(d=>d[positionKind+'_position']=positionValue);
  positions.forEach(option=>option.setAttribute('aria-pressed',String(assemblyDraft[option.dataset.positionKind+'_position']===option.dataset.positionValue)));
  assemblyPlaybackUpdate();
 });
 for(const kind of ['hook','lyric'])$('#assembly-'+kind+'-size').onchange=e=>{
  if(!assemblyChangeSize(kind,Number(e.target.value)))e.target.value=assemblyDraft[kind+'_size'];
 };
 document.querySelectorAll('[data-font-step]').forEach(button=>button.onclick=()=>{
  const [kind,step]=button.dataset.fontStep.split(':');
  assemblyChangeSize(kind,Math.max(kind==='hook'?20:18,Math.min(100,assemblyDraft[kind+'_size']+Number(step))));
 });
 $('#assembly-hook-fx').onclick=()=>openAssemblyTextStyle('hook');$('#assembly-lyric-fx').onclick=()=>openAssemblyTextStyle('lyric');$('#assembly-hook-choice').onchange=e=>{const hook=assemblyHooks.find(h=>h.id===e.target.value);if(hook){assemblyChange(d=>d.hook=hook.text);$('#assembly-hook').value=hook.text;assemblyRefreshTextLanes()}};
 const setClipAudio=value=>{
  assemblyChange(d=>d.clip_audio=Math.max(0,Math.min(100,value)));
  $('#assembly-clip-audio').value=assemblyDraft.clip_audio;
  $('#assembly-mix')?.remove(); // It plays the previous level.
  $('#assembly-clip-audio-size').textContent=assemblyClipAudioText(assemblyDraft.clip_audio);
  document.querySelectorAll('[data-clip-audio]').forEach(b=>b.setAttribute('aria-pressed',String(Number(b.dataset.clipAudio)===assemblyDraft.clip_audio)));
 };
 document.querySelectorAll('[data-clip-audio]').forEach(b=>b.onclick=()=>setClipAudio(Number(b.dataset.clipAudio)));
 $('#assembly-clip-audio').oninput=e=>$('#assembly-clip-audio-size').textContent=assemblyClipAudioText(Number(e.target.value));
 const mix=$('#assembly-mix');if(mix)mix.onplay=()=>$('#assembly-live-audio')?.pause();
 $('#assembly-clip-audio').onchange=e=>setClipAudio(Number(e.target.value));
 const setFilmBars=value=>{
  assemblyChange(d=>d.film_bars=Math.max(0,Math.min(35,value)));
  $('#assembly-film-bars-size').textContent=assemblyDraft.film_bars+'% each edge';
  document.querySelectorAll('[data-film-bars]').forEach(b=>b.setAttribute('aria-pressed',String(Number(b.dataset.filmBars)===assemblyDraft.film_bars)));
  assemblyPlaybackUpdate(true);
 };
 document.querySelectorAll('[data-film-bars]').forEach(b=>b.onclick=()=>setFilmBars(Number(b.dataset.filmBars)));
 document.querySelectorAll('[data-film-step]').forEach(b=>b.onclick=()=>setFilmBars((assemblyDraft.film_bars||0)+Number(b.dataset.filmStep)));
 const setSolarize=(curve,bw)=>{assemblyChange(d=>d.solarize=curve==='off'?'off':curve+(bw?'_bw':''));renderAssemblyEditor()};
 document.querySelectorAll('[data-solarize-curve]').forEach(button=>button.onclick=()=>setSolarize(button.dataset.solarizeCurve,(assemblyDraft.solarize||'off').endsWith('_bw')));
 document.querySelectorAll('[data-solarize-bw]').forEach(button=>button.onclick=()=>setSolarize((assemblyDraft.solarize||'off').replace('_bw',''),button.dataset.solarizeBw==='true'));
 if($('#assembly-hook-gifs'))$('#assembly-hook-gifs').onclick=()=>{const hook=$('#assembly-hook').value.trim();if(!hook){assemblyNotice('Write a hook first.');return}if(typeof findGifsForHook==='function')findGifsForHook(hook)};
 document.querySelectorAll('[data-mirror-choice]').forEach(button=>button.onclick=()=>{
  assemblyChange(d=>d.mirror=button.dataset.mirrorChoice==='true');
  document.querySelectorAll('[data-mirror-choice]').forEach(option=>option.setAttribute('aria-pressed',String((option.dataset.mirrorChoice==='true')===assemblyDraft.mirror)));
  assemblyPlaybackUpdate(true);
 });
 document.querySelectorAll('[data-transition]').forEach(button=>button.onclick=()=>{
  assemblyChange(d=>d.transition=button.dataset.transition);
  document.querySelectorAll('[data-transition]').forEach(option=>option.setAttribute('aria-pressed',String(option===button)));
  assemblyPlaybackUpdate();
 });
 const outgoing=$('#assembly-outgoing');
 outgoing.onloadeddata=outgoing.onseeked=()=>assemblyPlaybackUpdate();
 document.querySelectorAll('[data-reframe]').forEach(button=>button.onclick=()=>{
  assemblyChange(d=>{const stretched=assemblyStretched(d);d.reframe=button.dataset.reframe;d.stretch=stretched;d.format='portrait'});
  document.querySelectorAll('[data-reframe]').forEach(option=>option.setAttribute('aria-pressed',String(option===button)));
  assemblyPlaybackUpdate(true);
 });
 document.querySelectorAll('[data-stretch-choice]').forEach(button=>button.onclick=()=>{
  const value=button.dataset.stretchChoice==='true';
  // The old 'stretch' reframe meant a stretched 9:16; keep that box when switching to crop.
  assemblyChange(d=>{if(d.reframe==='stretch')d.reframe='9:16';d.stretch=value;d.format='portrait'});
  document.querySelectorAll('[data-stretch-choice]').forEach(option=>option.setAttribute('aria-pressed',String(option===button)));
  document.querySelectorAll('[data-reframe]').forEach(option=>option.setAttribute('aria-pressed',String(option.dataset.reframe===assemblyReframeChoice(assemblyDraft))));
  assemblyPlaybackUpdate(true);
 });
 document.querySelectorAll('[data-text-quick]').forEach(button=>button.onclick=()=>{
  const [kind,property]=button.dataset.textQuick.split(':');
  const key=kind==='hook'?'hook_style':'lyric_style';
  const enabled=!assemblyDraft[key]?.[property];
  assemblyChange(d=>d[key]={...assemblyStyleDefault,...d[key],[property]:property==='outline'?(enabled?(kind==='hook'?4:3):0):enabled});
  button.setAttribute('aria-pressed',String(enabled));
  assemblyPlaybackUpdate();
 });
 document.querySelectorAll('[data-hook-preset]').forEach(button=>button.onclick=()=>{
  assemblyChange(d=>Object.assign(d,assemblyHookPreset(button.dataset.hookPreset)));
  renderAssemblyEditor();
 });
 $('#assembly-tiktok-style').onclick=()=>{assemblyChange(d=>Object.assign(d,{format:'portrait',...assemblyHookPreset('white'),lyric_style:{...assemblyStyleDefault,font:'tiktok'},lyric_size:46,lyric_position:'lower'}));renderAssemblyEditor()};
 $('#assembly-play').onclick=()=>{const a=$('#assembly-live-audio');if(a.paused)playAssemblyLive(a);else a.pause()};
 document.querySelectorAll('[data-assembly-render]').forEach(el=>el.onclick=()=>startAssemblyRender(el.dataset.assemblyRender));
 document.querySelectorAll('[data-cut]').forEach(el=>el.onclick=()=>{assemblySelected=Number(el.dataset.cut);renderAssemblyEditor();assemblySeekLive(assemblyDraft.sequence[assemblySelected].at/30)});
 if(selected){bindPhotoBlockControls(d,assemblySelected);if($('#assembly-replace'))$('#assembly-replace').onclick=()=>openAssemblyPicker(assemblySelected);if($('#assembly-cut-in'))$('#assembly-cut-in').onchange=e=>{
  const start=Number(e.target.value),cut={...selected,in:start};
  if(!assemblyCutFits(d,cut)){assemblyNotice(assemblyCoverageError(asset,cut));e.target.value=selected.in;return}
  assemblyChange(d=>d.sequence[assemblySelected].in=start);
 };
 document.querySelectorAll('[data-cut-speed]').forEach(button=>button.onclick=()=>{
  try{
   const changed=assemblyCutWithSpeed(d,assemblySelected,Number(button.dataset.cutSpeed));
   if(changed.speed===(selected.speed||1))return;
   assemblyChange(d=>d.sequence[assemblySelected]=changed);
   renderAssemblyEditor();
  }catch(error){assemblyNotice(error.message)}
 });$('#assembly-cut-length').onchange=e=>{try{const next=assemblyCopy(assemblyDraft);assemblyResizeCut(next,assemblySelected,Math.max(1,Math.round(Number(e.target.value)*30)));assemblyChange(d=>d.sequence=next.sequence);renderAssemblyEditor()}catch(error){assemblyNotice(error.message);e.target.value=selected.frames/30}};
 const move=delta=>{assemblyChange(d=>{const i=assemblySelected;[d.sequence[i],d.sequence[i+delta]]=[d.sequence[i+delta],d.sequence[i]]});assemblySelected+=delta;renderAssemblyEditor()};$('#assembly-earlier').onclick=()=>move(-1);$('#assembly-later').onclick=()=>move(1);$('#assembly-remove').onclick=()=>{try{const next=assemblyCopy(assemblyDraft);assemblyRemoveCut(next,assemblySelected);assemblyChange(d=>d.sequence=next.sequence);assemblySelected=Math.max(0,assemblySelected-1);assemblySelections=new Set([assemblySelected]);renderAssemblyEditor()}catch(error){assemblyNotice(error.message)}}}
 $('#assembly-regenerate').onclick=()=>{if(d.photo_assets?.length){assemblySelected=0;assemblySelections=new Set([0]);assemblyMutation('regenerate',{});return}try{const regenerated=assemblyGenerateLocal(d);assemblyChange(d=>d.sequence=regenerated);assemblySelected=0;renderAssemblyEditor()}catch(e){assemblyNotice(e.message)}};
 $('#assembly-clean').onclick=async()=>{try{await api('assembly/cache',{id:d.id});delete d.preview;renderAssemblyEditor()}catch(e){assemblyNotice(e.message)}};
 bindAssemblyPlatforms(); bindAssemblyTimeline();if(same){
  $('#main .assembly-timeline-scroll').scrollLeft=timelineScroll;
  $('#main .assembly-settings').scrollTop=settingsScroll;
 }bindAssemblyLive(position,playing);assemblyState();renderAssemblyJob();hydrate();
}
function assemblyGenerateLocal(d){if(d.original_sequence?.length)return assemblyReflow(assemblyCopy(d.original_sequence));const points=[...new Set([0,d.frames,...d.cut_times.map(t=>Math.max(0,Math.min(d.frames,Math.round(t*30))))])].sort((a,b)=>a-b),used=new Set(),cuts=[];for(let i=1;i<points.length;i++){const frames=points[i]-points[i-1],a=d.assets.find(a=>(d.reuse||!used.has(a.id))&&a.duration+.0001>=frames/30);if(!a)throw Error('Pool cannot fill the original sequence. Start a new draft with more clips or allow reuse.');used.add(a.id);cuts.push({clip_id:a.id,in:0,frames})}return assemblyReflow(cuts)}
async function startAssemblyRender(kind){await assemblySave();if(assemblyDirty||assemblySaving)return;try{const result=await api('assembly/job',{id:assemblyDraft.id,revision:assemblyDraft.revision,kind});assemblyDraft.job=result.job;renderAssemblyJob();assemblyState()}catch(e){assemblyNotice(e.message)}}
function renderAssemblyJob(){const el=$('#assembly-job');if(!el||!assemblyDraft)return;const job=assemblyDraft.job||{},active=['running','queued'].includes(job.phase),elapsed=Math.floor(((job.finished_at||Date.now()/1000)-(job.started_at||Date.now()/1000)));el.innerHTML=job.phase&&job.phase!=='complete'?`<div class="grouping-progress"><div><strong>${esc(job.stage)}</strong><span>${elapsed}s elapsed</span></div>${active?`<progress ${job.total?`value="${job.done||0}" max="${job.total}"`:''} aria-label="Render progress"></progress>`:''}<p>${job.total?`${Number(job.done||0).toFixed(1)} / ${job.total.toFixed(1)} video seconds processed`:''}${job.revision&&job.revision!==assemblyDraft.revision?' · Rendering an earlier saved revision':''}</p><p>${esc(job.message||'')}</p>${active?'<button class="secondary" id="assembly-cancel">Cancel render</button>':''}</div>`:'';const cancel=$('#assembly-cancel');if(cancel)cancel.onclick=async()=>{try{await api('assembly/cancel',{id:assemblyDraft.id});cancel.disabled=true;cancel.textContent='Cancelling…'}catch(e){assemblyNotice(e.message)}};const out=$('#assembly-export');if(out)out.innerHTML=assemblyDraft.export?`<a id="assembly-download" class="primary assembly-download" href="${esc(assemblyDraft.export.url)}" download="${esc(assemblyDraft.title)}.mp4">Download MP4 · revision ${assemblyDraft.export.revision}</a>`:'';const download=$('#assembly-download');if(download&&window.webkit?.messageHandlers?.desktop){download.textContent='Show exported MP4 · revision '+assemblyDraft.export.revision;download.onclick=async e=>{e.preventDefault();try{await api('assembly/reveal',{id:assemblyDraft.id})}catch(error){assemblyNotice(error.message)}}}}
function assemblyJobLabel(job){if(!job?.phase)return '';const elapsed=Math.floor(((job.finished_at||Date.now()/1000)-(job.started_at||Date.now()/1000)));return `${job.stage} · ${elapsed}s${job.total?' · '+Number(job.done||0).toFixed(1)+' / '+Number(job.total).toFixed(1)+'s':''}`}
async function pollAssembly(force=false){const busy=assemblyJobs.length>0||['queued','running'].includes(assemblyDraft?.job?.phase);if(!force&&(document.hidden||(!busy&&Date.now()-assemblyLastPoll<ASSEMBLY_IDLE_POLL)))return;assemblyLastPoll=Date.now();if(assemblyLoaded||assemblyDraft){try{const drafts=await api('assembly');if(Array.isArray(drafts)){assemblyDrafts=drafts;assemblyJobs=drafts.filter(d=>['queued','running'].includes(d.job?.phase));const badge=$('#assembly-job-dot');if(badge){badge.hidden=!assemblyJobs.length;badge.textContent=assemblyJobs.length?'Rendering':''}for(const d of drafts){const row=$('#assembly-row-job-'+d.id);if(row)row.textContent=assemblyJobLabel(d.job)}}}catch(e){console.warn(e.message)}}if(!assemblyDraft)return;const id=assemblyDraft.id;try{const latest=await api('assembly/'+id);if(assemblyDraft?.id!==id)return;const old=assemblyDraft.preview?.created;assemblyDraft.job=latest.job;assemblyDraft.preview=latest.preview;assemblyDraft.export=latest.export;if(view==='create'&&!assemblySetup){if(old!==latest.preview?.created)renderAssemblyEditor();else{renderAssemblyJob();assemblyState();assemblyStale()}}const active=['queued','running'].includes(latest.job?.phase),navItem=document.querySelector('[data-view=create]');if(navItem)navItem.title=active?`${latest.job.stage} · processing`:'Create videos'}catch(e){console.warn(e.message)}}
setInterval(pollAssembly,1800);
let hookResearch=null,hookFilter='adaptations';
async function refreshHookResearch(){const button=$('#hook-refresh'),started=Date.now();if(button)button.disabled=true;const timer=setInterval(()=>{const el=$('#hook-sync-state');if(el)el.textContent=`Reading daily research · ${Math.floor((Date.now()-started)/1000)}s elapsed`},500);try{hookResearch=await api('hook-research');assemblyHooks=await api('hooks');if(view==='hooks')renderHooks();else toast('Daily research synced.')}catch(e){toast(e.message)}finally{clearInterval(timer);if(button)button.disabled=false}}
function hookMetrics(h){const m=h.metrics||{},date=d=>d?` (${d})`:' (date not recorded)';return [m.views_display?`${m.views_display} views${date(h.views_date)}`:m.views!==undefined?`${number(m.views)} views${date(h.views_date)}`:null,m.likes!==undefined?`${number(m.likes)} likes${date(h.metrics_date)}`:null,m.shares!==undefined?`${number(m.shares)} shares${date(h.metrics_date)}`:null].filter(Boolean).join(' · ')}
function renderHooks(){
 const hooks=assemblyHooks.filter(h=>hookFilter==='all'||(hookFilter==='adaptations'?h.status==='untested adaptation':h.status==='source reference')).sort((a,b)=>String(b.observed||'').localeCompare(String(a.observed||'')));
 main.innerHTML=`<section class="page-heading"><div><h1>From the feed to your next cut.</h1><p>Hooks from the daily account monitor and your existing creative references.</p></div><button class="secondary" id="hook-refresh">${icon('refresh')}Sync daily research</button></section><p id="hook-sync-state" role="status">${hookResearch?esc(hookResearch.available?'Latest research: '+hookResearch.checked_date+' · '+hookResearch.source_count+' source posts. '+hookResearch.coverage:hookResearch.message):'Loaded automatically from the daily account monitor. Sync checks its latest saved results.'}</p><div class="tabs assembly-hook-tabs">${[['adaptations','Ready-to-edit variations'],['sources','Source posts'],['all','All hooks']].map(([id,label])=>`<button class="tab ${hookFilter===id?'active':''}" data-hook-filter="${id}">${label}</button>`).join('')}</div><div class="assembly-researched-hooks">${hooks.map(h=>`<article class="assembly-hook"><div class="assembly-hook-top"><span>${h.status==='source reference'?'Observed source text':'Untested adaptation'}</span><span>${esc(h.observed||'Date unknown')}${h.observed&&Date.now()-Date.parse(h.observed)>7*86400000?' · Older research':''}</span></div><h2>${esc(h.text).replaceAll('\n','<br>')}</h2><p>${esc(h.rationale||h.visual||'')}</p>${h.footage?`<p>Footage fit · ${esc(h.footage)}</p>`:''}<div class="assembly-hook-evidence"><a data-hook-source="${h.id}" href="${esc(h.url)}" target="_blank" rel="noreferrer">@${esc(h.account)} · source post</a><span>${esc(hookMetrics(h)||'Metrics unavailable')}</span></div>${h.source_text&&h.status!=='source reference'?`<details><summary>Original hook & creative reference</summary><p>${esc(h.source_text)}</p><p>${esc(h.visual)}</p><p>${esc(h.example_note||'')}</p><p>${esc(h.observation_source)}</p></details>`:`<p class="helper">${esc(h.observation_source||'')}</p>`}${h.caption?'<details><summary>Post description & hashtags</summary><p>'+esc(h.caption)+'</p><p class="helper">'+esc(h.hashtags?.join(' ')||'')+'</p>'+(h.caption_status==='partial'?'<p class="helper">Partial description</p>':'')+'</details>':''}<p class="helper">${esc(h.tags||'')}</p><button class="secondary" data-hook-use="${h.id}">Use in a video</button></article>`).join('')||'<div class="empty"><h2>No variations collected yet.</h2><p>The daily research job supplies these automatically. Source posts remain available in their tab.</p></div>'}</div><p class="helper">Research performance belongs to the source post. A new variation is untested. The monitor runs daily at 10 a.m. Eastern; syncing here reads its saved results.</p>`;
 $('#hook-refresh').onclick=refreshHookResearch;document.querySelectorAll('[data-hook-source]').forEach(el=>el.onclick=async e=>{if(window.webkit?.messageHandlers?.desktop){e.preventDefault();try{await api('hooks/open',{id:el.dataset.hookSource})}catch(error){toast(error.message)}}});document.querySelectorAll('[data-hook-filter]').forEach(el=>el.onclick=()=>{hookFilter=el.dataset.hookFilter;renderHooks()});document.querySelectorAll('[data-hook-use]').forEach(el=>el.onclick=()=>{const hook=assemblyHooks.find(h=>h.id===el.dataset.hookUse);if(assemblyDraft){assemblyChange(d=>d.hook=hook.text);nav('create')}else startAssembly({hook:hook.text})});hydrate();
}

setInterval(async()=>{if(!assemblyHooksLoaded||!['hooks','create'].includes(view))return;try{const hooks=await api('hooks');if(JSON.stringify(hooks)!==JSON.stringify(assemblyHooks)){assemblyHooks=hooks;if(view==='hooks')renderHooks()}}catch(e){console.warn(e.message)}},60000);

let assemblySelections=new Set(),assemblySelectMode=false,assemblyScale=85,assemblyBusy=false,assemblyPicker=null;
function assemblyLyricLines(words){const lines=[];for(const w of words){if(lines.length&&lines.at(-1).line===w.line&&w.start-lines.at(-1).end<2){lines.at(-1).text+=' '+w.text;lines.at(-1).end=w.end}else lines.push({...w})}return lines}
function assemblyTimeline(d){const width=d.frames/30*assemblyScale,lines=assemblyLyricLines(d.audio.words);return `<div class="assembly-timeline-scroll"><div class="assembly-timeline-content" style="width:${width}px"><div class="assembly-ruler">${Array.from({length:Math.ceil(d.frames/30)},(_,i)=>`<button data-seek="${i}" style="left:${i*assemblyScale}px" aria-label="Seek to ${i} seconds">${i}s</button>`).join('')}</div><div class="assembly-hook-lane">${d.hook?`<button id="assembly-hook-lane" style="width:${d.hook_end*assemblyScale}px">${esc(d.hook)}</button>`:''}</div><div class="assembly-lyric-lane">${d.lyrics?lines.map(l=>`<span title="${esc(l.text)}" style="left:${l.start*assemblyScale}px;width:${Math.max(2,(l.end-l.start)*assemblyScale)}px">${esc(l.text)}</span>`).join(''):''}</div><div class="assembly-strip">${d.sequence.map((c,i)=>{if(c.type)return photoBlockStripItem(c,i,d.sequence.length,assemblySelections.has(i));const a=d.assets.find(a=>a.id===c.clip_id);return `<div class="assembly-cut-wrap" style="flex-basis:${c.frames/30*assemblyScale}px"><button class="assembly-cut ${assemblySelections.has(i)?'active':''}" data-cut="${i}" draggable="true" style="width:100%" aria-label="Cut ${i+1}: ${esc(a.title)}, ${(c.frames/30).toFixed(2)} seconds. Click to replace; Shift-click to select." aria-pressed="${assemblySelections.has(i)}"><img loading="lazy" src="bank-thumb/${a.id}" alt=""><strong>${(c.frames/30).toFixed(2)}s${assemblySpeedLabel(c.speed)}</strong><span>${esc(a.title)}</span></button><div class="assembly-cut-actions"><button data-quick-swap="${i}" title="Swap clip" aria-label="Swap cut ${i+1}">${icon('film')}</button><button data-quick-reroll="${i}" title="Reroll clip" aria-label="Reroll cut ${i+1}">${icon('refresh')}</button><button data-quick-remove="${i}" title="Remove clip; fill with neighboring footage" aria-label="Remove cut ${i+1}">${icon('close')}</button></div>${i<d.sequence.length-1?'<button type="button" class="assembly-edge" data-clip-edge="'+i+'" aria-label="Adjust edge between clips '+(i+1)+' and '+(i+2)+'" title="Drag to trim this cut · Arrow keys move one frame"><span></span></button>':''}</div>`}).join('')}</div><div id="assembly-playhead" aria-hidden="true"></div></div></div>`}
async function assemblyMutation(action,body){
 if(assemblyBusy)return false;await assemblySave();if(assemblyDirty||assemblySaving){assemblyNotice('Finish saving or undo invalid edits first.');return false}
 const id=assemblyDraft.id,version=assemblyVersion,before=assemblyFields(assemblyDraft),started=Date.now();assemblyBusy=true;const timer=setInterval(()=>{const el=$('#assembly-error');if(el)el.textContent=`${action==='reroll'?'Choosing eligible clips':'Checking selected clip'} · ${Math.floor((Date.now()-started)/1000)}s elapsed`},300);
 document.querySelectorAll('#main input,#main select,#main textarea,#main button').forEach(el=>el.disabled=true);
 try{const saved=await api('assembly/'+action,{id,revision:assemblyDraft.revision,...body});if(assemblyDraft?.id!==id)return true;assemblyHistory.push(before);assemblyFuture=[];assemblyDraft.assets=saved.assets;assemblyDraft.revision=saved.revision;if(assemblyVersion===version)assemblyDraft.sequence=saved.sequence;assemblyError='';return true}
 catch(e){assemblyNotice(e.message);return false}
 finally{clearInterval(timer);assemblyBusy=false;if(assemblyDraft?.id===id&&view==='create'&&!assemblySetup)renderAssemblyEditor()}
}
async function rerollAssemblySelection(){const indices=[...assemblySelections].filter(i=>i<assemblyDraft.sequence.length);return assemblyMutation('reroll',{indices:indices.length?indices:[assemblySelected]})}
async function openAssemblyPicker(index){
 if(assemblyBusy)return;
 const draftId=assemblyDraft.id;
 let dialog=$('#assembly-picker');if(!dialog){dialog=document.createElement('dialog');dialog.id='assembly-picker';document.body.append(dialog);dialog.addEventListener('close',()=>{const video=$('#assembly-picker-video');if(video)video.pause();assemblyPicker=null})}
 const picker={index,clip:null,bank:'pool',search:'',limit:30,in:0};
 assemblySelected=index;assemblyPicker=picker;
 if(!assemblyCatalogReady){
  dialog.innerHTML='<div class="loading" role="status">Opening clip banks…</div><footer><button type="button" class="secondary">Cancel</button></footer>';
  dialog.querySelector('button').onclick=()=>dialog.close();
  if(!dialog.open)dialog.showModal();
  try{await loadAssemblyCatalog()}catch(error){
   if(assemblyPicker===picker)dialog.querySelector('.loading').textContent=error.message;
   return;
  }
  if(assemblyPicker!==picker||!dialog.open||view!=='create'||assemblyDraft?.id!==draftId)return;
 }
 const cut=assemblyDraft.sequence[index],current=assemblyDraft.assets.find(a=>a.id===cut.clip_id),banks=[...new Map(assemblyClips.map(c=>[c.source_id,{id:c.source_id,name:c.source_name}])).values()];
 dialog.innerHTML=`<header><div><h2>Choose a clip</h2><p>Cut ${index+1} · ${(cut.frames/30).toFixed(3)}s · timing stays on the beat</p></div><button class="icon-button" id="assembly-picker-close" aria-label="Close clip picker">${icon('close')}</button></header><div class="assembly-picker-body"><section><div class="assembly-picker-filters"><label>Clip bank<select id="assembly-picker-bank"><option value="pool">This draft’s pool (${assemblyDraft.assets.length})</option><option value="all">All clip banks</option>${banks.map(b=>`<option value="bank:${b.id}">${esc(clean(b.name))}</option>`).join('')}${assemblyCollections.map(c=>`<option value="collection:${c.id}">Collection: ${esc(c.name)}</option>`).join('')}</select></label><label>Find footage<input id="assembly-picker-search" type="search" placeholder="Search titles or sources…"></label></div><p id="assembly-picker-count" class="helper"></p><div id="assembly-picker-grid"></div><button class="secondary" id="assembly-picker-more">Show more clips</button></section><section class="assembly-picker-preview"><h3>Source preview</h3><video id="assembly-picker-video" controls muted playsinline preload="metadata"></video><p id="assembly-picker-title">Choose a thumbnail to preview.</p><label>Source in point<input id="assembly-picker-in" type="range" min="0" max="0" step="0.001" value="0" disabled></label><div class="assembly-pair"><label>Start · seconds<input id="assembly-picker-exact" type="number" min="0" step="0.001" value="0" disabled></label><p id="assembly-picker-range"></p></div><p class="helper">Only clips long enough for this cut appear. Source audio is muted. Switching banks adds the selected clip to this draft; originals stay on the drive.</p></section></div><footer><span id="assembly-picker-status" role="status"></span><button class="secondary" id="assembly-picker-cancel">Cancel</button><button class="primary" id="assembly-picker-confirm" disabled>Use this clip</button></footer>`;
 $('#assembly-picker-close').onclick=$('#assembly-picker-cancel').onclick=()=>dialog.close();$('#assembly-picker-bank').onchange=e=>{assemblyPicker.bank=e.target.value;assemblyPicker.limit=30;renderAssemblyPickerGrid()};$('#assembly-picker-search').oninput=e=>{assemblyPicker.search=e.target.value;assemblyPicker.limit=30;renderAssemblyPickerGrid()};$('#assembly-picker-more').onclick=()=>{assemblyPicker.limit+=30;renderAssemblyPickerGrid()};
 const setIn=(value,editing=false)=>{if(!assemblyPicker.clip)return;const duration=assemblyPicker.clip.duration,maximum=Math.max(0,duration-assemblySourceSpan(cut));assemblyPicker.in=Math.max(0,Math.min(maximum,Number(value)||0));$('#assembly-picker-in').value=assemblyPicker.in;if(!editing)$('#assembly-picker-exact').value=assemblyPicker.in.toFixed(3);$('#assembly-picker-range').textContent=`${assemblyPicker.in.toFixed(3)}–${(assemblyPicker.in+assemblySourceSpan(cut)).toFixed(3)}s`;const video=$('#assembly-picker-video');video.currentTime=assemblyPicker.in};
 $('#assembly-picker-in').oninput=e=>setIn(e.target.value);$('#assembly-picker-exact').oninput=e=>setIn(e.target.value,true);$('#assembly-picker-exact').onchange=e=>setIn(e.target.value);
 $('#assembly-picker-confirm').onclick=async()=>{const selected=assemblyPicker.clip;if(!selected)return;setIn($('#assembly-picker-exact').value);const inPoint=assemblyPicker.in;$('#assembly-picker-confirm').disabled=true;$('#assembly-picker-status').textContent='Checking clip and saving…';const success=await assemblyMutation('replace',{index,clip_id:selected.id,in:inPoint});if(success)dialog.close();else{$('#assembly-picker-status').textContent=assemblyError;$('#assembly-picker-confirm').disabled=false}};
 renderAssemblyPickerGrid();if(!dialog.open)dialog.showModal();chooseAssemblyPickerClip(current,cut.in);hydrate();
}
function renderAssemblyPickerGrid(){
 if(!assemblyPicker)return;const p=assemblyPicker,cut=assemblyDraft.sequence[p.index],pool=new Set(assemblyDraft.assets.map(a=>a.id)),collection=p.bank.startsWith('collection:')?assemblyCollections.find(c=>c.id===p.bank.slice(11)):null;
 const candidates=assemblyClips.filter(c=>(p.bank!=='pool'||pool.has(c.id))&&(!p.bank.startsWith('bank:')||c.source_id===p.bank.slice(5))&&(!collection||collection.clips.includes(c.id))&&c.duration+.0001>=assemblySourceSpan(cut)&&[c.title,c.source_name].join(' ').toLowerCase().includes(p.search.toLowerCase()));
 const used=new Set(assemblyDraft.sequence.map(c=>c.clip_id));$('#assembly-picker-count').textContent=`${candidates.length} eligible clips · at least ${assemblySourceSpan(cut).toFixed(2)}s of source footage`;
 $('#assembly-picker-grid').innerHTML=candidates.slice(0,p.limit).map(c=>`<button class="assembly-picker-card ${p.clip?.id===c.id?'active':''}" data-picker-clip="${c.id}" aria-label="Preview ${esc(c.title)}"><img loading="lazy" src="bank-thumb/${c.id}" alt=""><strong>${c.duration.toFixed(2)}s</strong>${used.has(c.id)?'<span class="assembly-used">In this video</span>':''}<span>${esc(c.title)}</span></button>`).join('')||'<p class="helper">No eligible clips here. Choose another bank or change the search.</p>';
 $('#assembly-picker-more').hidden=candidates.length<=p.limit;document.querySelectorAll('[data-picker-clip]').forEach(el=>el.onclick=()=>chooseAssemblyPickerClip(assemblyClips.find(c=>c.id===el.dataset.pickerClip)));
}
function chooseAssemblyPickerClip(clip,start=0){if(!assemblyPicker||!clip)return;assemblyPicker.clip=clip;assemblyPicker.in=start;const cut=assemblyDraft.sequence[assemblyPicker.index],video=$('#assembly-picker-video');video.pause();video.src='bank-clip/'+clip.id;video.onloadedmetadata=()=>{video.currentTime=start;video.playbackRate=cut.speed||1};video.ontimeupdate=()=>{if(!video.paused&&video.currentTime>=assemblyPicker.in+assemblySourceSpan(cut)){video.pause();video.currentTime=assemblyPicker.in}};$('#assembly-picker-title').textContent=clip.title+' · '+clean(clip.source_name);for(const id of ['assembly-picker-in','assembly-picker-exact']){const el=$('#'+id);el.disabled=false;el.max=Math.max(0,clip.duration-assemblySourceSpan(cut));el.value=start}$('#assembly-picker-range').textContent=`${start.toFixed(3)}–${(start+assemblySourceSpan(cut)).toFixed(3)}s`;$('#assembly-picker-confirm').disabled=false;renderAssemblyPickerGrid()}
function bindAssemblyTimeline(){
 document.querySelectorAll('[data-cut]').forEach(el=>el.onclick=e=>{const i=Number(el.dataset.cut);if(e.shiftKey||e.metaKey||e.ctrlKey||assemblySelectMode){assemblySelections.has(i)?assemblySelections.delete(i):assemblySelections.add(i);assemblySelected=i;renderAssemblyEditor();return}assemblySelected=i;assemblySelections=new Set([i]);renderAssemblyEditor();if(assemblyDraft.sequence[i]?.type){const tools=document.querySelector('details.assembly-cut-tools');if(tools)tools.open=true}else openAssemblyPicker(i)});
 const photoPicked=[...(assemblySelections.size?assemblySelections:[assemblySelected])].some(i=>assemblyDraft.sequence[i]?.type);
 for(const id of ['#assembly-break','#assembly-combine']){const button=$(id);if(button){button.disabled=photoPicked;button.title=photoPicked?PHOTO_EDIT_NOTE:''}}
 $('#assembly-break').onclick=()=>{
  try{
   const indices=assemblySelections.size?[...assemblySelections]:[assemblySelected];
   const result=assemblyBreakCuts(assemblyDraft,indices);
   assemblySelections=new Set(result.selected);assemblySelected=result.selected[0];
   assemblyChange(d=>d.sequence=result.sequence);renderAssemblyEditor();
   if(result.skipped)toast(result.skipped+' skipped · too short or no eligible replacement footage.');
  }catch(error){assemblyNotice(error.message)}
 };
 $('#assembly-combine').onclick=()=>{
  try{
   const next=assemblyCopy(assemblyDraft);
   const index=assemblyCombineCuts(next,[...assemblySelections]);
   assemblySelections=new Set([index]);assemblySelected=index;
   assemblyChange(d=>d.sequence=next.sequence);renderAssemblyEditor();
  }catch(error){assemblyNotice(error.message)}
 };
 document.querySelectorAll('[data-clip-edge]').forEach(handle=>{
  const index=Number(handle.dataset.clipEdge);
  const commit=requested=>{
   const delta=assemblyEdgeDelta(assemblyDraft,index,requested);
   if(!delta){if(requested)assemblyNotice('This edge is at the limit of the available footage.');return}
   assemblyChange(d=>assemblyRollEdge(d,index,delta));
   const time=assemblyDraft.sequence[index+1].at/30;
   renderAssemblyEditor();assemblySeekLive(time);
   document.querySelector('[data-clip-edge="'+index+'"]')?.focus({preventScroll:true});
  };
  let drag=null;
  handle.onpointerdown=e=>{
   if(e.button!==0)return;
   handle.setPointerCapture(e.pointerId);
   drag={pointer:e.pointerId,start:e.clientX,delta:0};
  };
  handle.onpointermove=e=>{
   if(drag?.pointer!==e.pointerId)return;
   drag.delta=Math.round((e.clientX-drag.start)*30/assemblyScale);
   const delta=assemblyEdgeDelta(assemblyDraft,index,drag.delta);
   handle.style.transform='translateX('+(delta*assemblyScale/30)+'px)';
  };
  handle.onpointerup=e=>{
   if(drag?.pointer!==e.pointerId)return;
   const delta=drag.delta;drag=null;handle.style.transform='';
   commit(delta);
  };
  handle.onlostpointercapture=()=>{drag=null;handle.style.transform=''};
  handle.onkeydown=e=>{
   if(!['ArrowLeft','ArrowRight'].includes(e.key))return;
   e.preventDefault();commit((e.key==='ArrowLeft'?-1:1)*(e.shiftKey?5:1));
  };
 });
 document.querySelectorAll('[data-seek]').forEach(el=>el.onclick=()=>assemblySeekLive(Number(el.dataset.seek)));
 const seek=$('#assembly-seek');if(seek)seek.oninput=e=>assemblySeekLive(Number(e.target.value));
 document.querySelectorAll('[data-quick-swap]').forEach(el=>el.onclick=()=>{assemblySelected=Number(el.dataset.quickSwap);assemblySelections=new Set([assemblySelected]);renderAssemblyEditor();openAssemblyPicker(assemblySelected)});document.querySelectorAll('[data-quick-reroll]').forEach(el=>el.onclick=()=>{assemblySelected=Number(el.dataset.quickReroll);assemblySelections=new Set([assemblySelected]);rerollAssemblySelection()});document.querySelectorAll('[data-quick-remove]').forEach(el=>el.onclick=()=>{assemblySelected=Number(el.dataset.quickRemove);$('#assembly-remove').click()});$('#assembly-reroll').onclick=rerollAssemblySelection;$('#assembly-split').onclick=()=>{try{const next=assemblyCopy(assemblyDraft),index=assemblySplitAt(next,assemblyLiveTime());assemblyChange(d=>d.sequence=next.sequence);assemblySelected=index;assemblySelections=new Set([index]);renderAssemblyEditor()}catch(error){assemblyNotice(error.message)}};let dragIndex=null;document.querySelectorAll('[data-cut]').forEach(el=>{el.ondragstart=e=>{dragIndex=Number(el.dataset.cut);e.dataTransfer.effectAllowed='move'};el.ondragover=e=>e.preventDefault();el.ondrop=e=>{e.preventDefault();if(dragIndex===null)return;const target=Number(el.dataset.cut);assemblyChange(d=>{const [clip]=d.sequence.splice(dragIndex,1);d.sequence.splice(target,0,clip)});assemblySelected=target;assemblySelections=new Set([target]);dragIndex=null;renderAssemblyEditor()}});$('#assembly-select-mode').onclick=()=>{assemblySelectMode=!assemblySelectMode;renderAssemblyEditor()};$('#assembly-select-all').onclick=()=>{assemblySelections=new Set(assemblyDraft.sequence.map((_,i)=>i));renderAssemblyEditor()};$('#assembly-deselect').onclick=()=>{assemblySelections.clear();renderAssemblyEditor()};$('#assembly-timeline-zoom').oninput=e=>{assemblyScale=Number(e.target.value);const scroll=$('.assembly-timeline-scroll')?.scrollLeft||0;renderAssemblyEditor();$('.assembly-timeline-scroll').scrollLeft=scroll};assemblyBindHookLane();
}
function assemblyBindHookLane(){const hook=$('#assembly-hook-lane');if(hook)hook.onclick=()=>{$('#assembly-hook').focus();$('#assembly-hook').select()}}
// Hook and lyric edits redraw just their timeline rows, so the hook text box keeps focus while typing.
function assemblyRefreshTextLanes(){
 const content=$('.assembly-timeline-content');if(!content||!assemblyDraft)return;
 const fresh=document.createElement('div');fresh.innerHTML=assemblyTimeline(assemblyDraft);
 for(const lane of ['.assembly-hook-lane','.assembly-lyric-lane']){const old=content.querySelector(lane),next=fresh.querySelector(lane);if(old&&next)old.replaceWith(next)}
 assemblyBindHookLane();
}
function assemblyLiveTime(){const a=$('#assembly-live-audio');return a&&assemblyDraft?Math.max(0,Math.min(assemblyDraft.frames/30,a.currentTime-assemblyDraft.audio.section.start)):0}
function assemblyLiveCut(sequence,t){return sequence.find(c=>t<(c.at+c.frames)/30)||sequence.at(-1)}
function assemblySeekLive(time){const a=$('#assembly-live-audio');if(!a)return;a.currentTime=assemblyDraft.audio.section.start+Math.max(0,Math.min(time,assemblyDraft.frames/30));assemblyPlaybackUpdate(true)}
function playAssemblyLive(a){if(assemblyLiveTime()>=assemblyDraft.frames/30-.01)assemblySeekLive(0);a.play().catch(()=>{const status=$('#assembly-preview-state');if(a.isConnected&&status&&!a.error)status.textContent='Press Play to start the live preview.'})}
function bindAssemblyLive(position,playing){
 const a=$('#assembly-live-audio'),v=$('#assembly-video'),status=$('#assembly-preview-state'),button=$('#assembly-play');
 const updateButton=()=>{button.textContent=a.paused?'Play':'Pause';if(a.paused)v.pause()};
 const tick=()=>{if(!a.isConnected||a.paused)return;assemblyPlaybackUpdate();requestAnimationFrame(tick)};
 a.onloadedmetadata=()=>{a.currentTime=position;assemblyPlaybackUpdate(true);if(playing)playAssemblyLive(a)};
 a.onplay=()=>{updateButton();tick()};a.onpause=updateButton;a.onseeked=()=>assemblyPlaybackUpdate(true);
 a.onerror=()=>status.textContent='Song unavailable. Check that the source drive is connected.';
 v.onerror=()=>status.textContent='Clip unavailable or unsupported. Check the source drive or swap this clip.';
 v.onseeked=()=>assemblyPlaybackUpdate();
 v.onloadeddata=()=>{status.textContent='Live preview';assemblyPlaybackUpdate(true)};
 assemblyPlaybackUpdate(true);
}
function assemblyPlaybackUpdate(force=false){
 const v=$('#assembly-video'),a=$('#assembly-live-audio'),d=assemblyDraft;if(!v||!a||!d)return;
 const t=assemblyLiveTime(),cut=assemblyLiveCut(d.sequence,t),head=$('#assembly-playhead'),seek=$('#assembly-seek'),clock=$('#assembly-clock');
 if(t>=d.frames/30&&!a.paused)a.pause();
 const photo=Boolean(cut?.type);
 if(photo){if(!v.paused)v.pause();preloadPhotoBlocks(d.sequence,d.sequence.indexOf(cut));$('#assembly-preview-state').textContent='Live preview'}
 if(cut&&!photo){
  const url='api/assembly/source/'+d.id+'/'+cut.clip_id;
  if(v.getAttribute('src')!==url){v.src=url;v.dataset.cutStart='';$('#assembly-preview-state').textContent='Loading clip…'}
  const speed=cut.speed||1,sourceTime=assemblySourceTime(cut,t,d.assets?.find(x=>x.id===cut.clip_id)?.duration);
  if(v.readyState>=1&&v.playbackRate!==speed)v.playbackRate=speed;
  if(v.readyState>=1&&(force||v.dataset.cutStart!==String(cut.at)||Math.abs(v.currentTime-sourceTime)>(a.paused?.01:.16*speed))){v.currentTime=sourceTime;v.dataset.cutStart=cut.at}
  if(a.paused&&!v.paused)v.pause();else if(!a.paused&&v.paused&&v.readyState>=2)v.play().catch(()=>{});
 }
 const {ratio,fit}=assemblyReframe(d.reframe,d.fit,d.stretch);
 v.style.objectFit=fit;
 v.style.height=ratio?Math.min(100,100*9*ratio[1]/(16*ratio[0]))+'%':'100%';
 v.style.width=ratio?Math.min(100,100*16*ratio[0]/(9*ratio[1]))+'%':'100%';
 v.style.margin='auto';
 // Mirror flips only the picture layers; hook and lyric text are separate layers and stay readable.
 const stage=v.closest?.('.assembly-canvas');if(stage){stage.dataset.mirrored=String(Boolean(d.mirror));stage.dataset.solarize=d.solarize||'off'}
 let inverted=false;
 const lyrics=d.lyrics?assemblyLyricLines(d.audio.words).find(line=>t>=line.start&&t<line.end)?.text:'';
 for(const [kind,text,size,position] of [['hook',t<d.hook_end?d.hook:'',d.hook_size,d.hook_position],['lyrics',lyrics,d.lyric_size,d.lyric_position]]){
  const el=$('#assembly-live-'+kind),style=(kind==='hook'?d.hook_style:d.lyric_style)||assemblyStyleDefault,value=text||'';
  const scale=10.8;
  const formatted=position==='hidden'?'':style.case==='upper'?value.toUpperCase():style.case==='lower'?value.toLowerCase():value;
  el.dataset.position=position;el.style.fontSize=assemblyEm(size,style)/scale+'cqw';
  inverted||=Boolean(formatted&&style.invert);
  assemblyPaintText(el,formatted,style,1/scale,'cqw',kind==='hook');
 }
 const frame=Math.floor(t*30+1e-6)-(cut?.at||0);
 const fadeFrames=Math.min(7,cut?.frames||0)-1;
 // Dissolves only join two clips; photo-block boundaries are hard cuts (matches export).
 const previous=cut?d.sequence[d.sequence.indexOf(cut)-1]:null,clipJoin=Boolean(cut&&!photo&&previous&&!previous.type);
 const blend=clipJoin&&frame<fadeFrames?1-frame/fadeFrames:0;
 const outgoing=$('#assembly-outgoing');
 if(outgoing&&cut&&!photo&&d.transition==='cross'){
  const prior=blend?previous:cut;
  const url='api/assembly/source/'+d.id+'/'+prior.clip_id;
  if(outgoing.getAttribute('src')!==url)outgoing.src=url;
  const time=assemblySourceTime(prior,(prior.at+prior.frames-1)/30);
  if(outgoing.readyState>=1&&Math.abs(outgoing.currentTime-time)>.01)outgoing.currentTime=time;
 }
 if(photo)assemblyPaintPhotoSurface(cut,frame,d.film_bars||0,d.reframe);else assemblyPaintFrameSurface(v,ratio,inverted,d.transition==='flash'?blend:0,
  d.transition==='cross'&&outgoing?.readyState>=2&&!outgoing.seeking?outgoing:null,blend,d.film_bars||0);
 if(head)head.style.left=t*assemblyScale+'px';if(seek)seek.value=t;if(clock)clock.textContent=`${t.toFixed(2)} / ${(d.frames/30).toFixed(2)}s`;
 document.querySelectorAll('[data-cut]').forEach(el=>el.dataset.playing=String(d.sequence[Number(el.dataset.cut)]===cut));
}
// Reframe choice → box ratio and CSS object-fit. Stretch (StretchTok) squeezes the whole frame into the box,
// or the whole 9:16 frame for 'original' and the old 'stretch' reframe (export: assembly.reframe_filter).
function assemblyReframe(reframe,fit,stretch=false){
 if(reframe==='stretch')return {ratio:null,fit:'fill'};
 const ratio=reframe&&reframe!=='original'?reframe.split(':').map(Number):null;
 if(stretch===true)return {ratio,fit:'fill'};
 return {ratio,fit:ratio||(!reframe&&fit==='fill')?'cover':'contain'};
}
function assemblyStretched(d){return d.reframe==='stretch'||d.stretch===true}
function assemblyReframeChoice(d){return d.reframe==='stretch'?'9:16':d.reframe||(d.fit==='fill'?'9:16':'original')}
function assemblySpeedLabel(speed=1){return speed===1||speed===undefined?'':` · ${Number(speed).toFixed(speed%1?2:0).replace(/\.?0+$/,'')}×`}
function assemblyPaintFrameSurface(video,ratio,inverted,flash=0,outgoing=null,blend=0,bars=0){
 const canvas=$('#assembly-frame-surface');
 if(!canvas)return;
 const show=(inverted||flash||bars||(outgoing&&blend))&&video.readyState>=2&&Boolean(video.videoWidth);
 canvas.hidden=!show;
 // Do not leave a hardware video layer beneath the painted preview: fractional edges can bleed through.
 video.style.visibility=show?'hidden':'visible';
 if(!show)return;
 // A painted backdrop keeps CSS difference blending independent of hardware video layers.
 const width=360,height=640;
 if(canvas.width!==width||canvas.height!==height){canvas.width=width;canvas.height=height}
 const context=canvas.getContext('2d');
 const frameWidth=ratio?Math.min(width,height*ratio[0]/ratio[1]):width;
 const frameHeight=ratio?Math.min(height,width*ratio[1]/ratio[0]):height;
 function paint(source,alpha){
  const stretch=video.style.objectFit==='fill';
  const scale=Math[video.style.objectFit==='cover'?'max':'min'](frameWidth/source.videoWidth,frameHeight/source.videoHeight);
  const drawWidth=stretch?frameWidth:source.videoWidth*scale,drawHeight=stretch?frameHeight:source.videoHeight*scale;
  const x=Math.max((width-frameWidth)/2,(width-drawWidth)/2);
  const y=Math.max((height-frameHeight)/2,(height-drawHeight)/2);
  context.save();
  context.globalAlpha=alpha;
  context.fillStyle='#000';
  context.fillRect(0,0,width,y);context.fillRect(0,height-y,width,y);
  context.fillRect(0,y,x,height-2*y);context.fillRect(width-x,y,x,height-2*y);
  context.beginPath();context.rect(x,y,width-2*x,height-2*y);context.clip();
  context.drawImage(source,(width-drawWidth)/2,(height-drawHeight)/2,drawWidth,drawHeight);
  context.restore();
 }
 paint(video,1);
 if(outgoing&&blend)paint(outgoing,blend);
 if(flash){
  context.globalAlpha=flash;context.fillStyle='#fff';context.fillRect(0,0,width,height);context.globalAlpha=1;
 }
 if(bars){const size=Math.round(height*bars/100);context.fillStyle='#000';context.fillRect(0,0,width,size);context.fillRect(0,height-size,width,size)}
}
function assemblySourceSpan(cut){return cut.frames/30*(cut.speed||1)}
function assemblySourceTime(cut,time,duration){
 const elapsed=Math.max(0,Math.min((cut.frames-1)/30,time-(cut.at||0)/30));
 // A looping GIF cut replays the clip from its start on the clip's own length.
 if(cut.loop&&duration>0)return cut.in+elapsed%duration;
 return cut.in+elapsed*(cut.speed||1);
}
function assemblyCutFits(d,cut){
 if(cut.type)return Number.isInteger(cut.frames)&&cut.frames>=(cut.step||1);
 const asset=d.assets.find(a=>a.id===cut.clip_id);
 if(cut.loop)return Boolean(asset&&cut.frames>=1&&cut.in===0);
 return Boolean(asset&&cut.frames>=1&&Number.isFinite(cut.in)&&cut.in>=0&&cut.in+assemblySourceSpan(cut)<=asset.duration+.0001);
}
function assemblyCoverageError(asset,cut){
 return `${cut.speed||1}× needs ${assemblySourceSpan(cut).toFixed(3)}s of source footage. Only ${Math.max(0,asset.duration-cut.in).toFixed(3)}s remains. Move the in point or choose another clip.`;
}
function assemblyCutWithSpeed(d,index,speed){
 const cut={...d.sequence[index],speed};
 if(![1,2].includes(speed))throw Error('Choose 1× or 2× clip speed.');
 if(!assemblyCutFits(d,cut))throw Error(assemblyCoverageError(d.assets.find(a=>a.id===cut.clip_id),cut));
 return cut;
}
function assemblyResizeCut(d,index,frames){const other=index+1<d.sequence.length?index+1:index-1;if(other<0)throw Error('This is the only cut; its length matches the song section.');const left={...d.sequence[index],frames},right={...d.sequence[other],frames:d.sequence[other].frames-(frames-d.sequence[index].frames)};if(!assemblyCutFits(d,left)||!assemblyCutFits(d,right))throw Error('The neighboring clip cannot cover that change. Choose longer footage or a smaller adjustment.');d.sequence[index]=left;d.sequence[other]=right;d.sequence=assemblyReflow(d.sequence)}
function assemblyRemoveCut(d,index){if(d.sequence.length===1)throw Error('Keep at least one cut. Replace this clip instead.');const count=d.sequence[index].frames;const other=[index-1,index+1].find(i=>i>=0&&i<d.sequence.length&&assemblyCutFits(d,{...d.sequence[i],frames:d.sequence[i].frames+count}));if(other===undefined)throw Error('Neither neighbor has enough footage to fill this cut. Replace a neighbor with a longer clip first.');d.sequence[other].frames+=count;d.sequence.splice(index,1);d.sequence=assemblyReflow(d.sequence)}
function assemblyCombineCuts(d,indices){
 const sorted=[...indices].sort((a,b)=>a-b),start=sorted[0];
 if(sorted.length<2||sorted.some((index,i)=>index!==start+i||!d.sequence[index]))
  throw Error('Select two or more adjacent clips to combine.');
 if(sorted.some(index=>d.sequence[index].type))throw Error(PHOTO_EDIT_NOTE);
 const first=d.sequence[start],speed=first.speed||1;
 let frames=0;
 for(const index of sorted){
  const clip=d.sequence[index];
  if(clip.clip_id!==first.clip_id||(clip.speed||1)!==speed||
     Math.abs(clip.in-(first.in+frames/30*speed))>.0001)
   throw Error('Combine needs contiguous footage from the same clip at the same speed.');
  frames+=clip.frames;
 }
 d.sequence.splice(start,sorted.length,{...first,frames});
 d.sequence=assemblyReflow(d.sequence);
 return start;
}
function assemblyEdgeDelta(d,index,requested){
 const left=d.sequence[index],right=d.sequence[index+1];
 // Photo blocks have no footage limit; they only keep at least one photo step.
 const asset=d.assets.find(a=>a.id===left.clip_id);
 const leftExtra=left.type?Infinity:Math.floor((asset.duration-left.in-assemblySourceSpan(left)+.0001)*30/(left.speed||1));
 const rightAsset=d.assets.find(a=>a.id===right.clip_id);
 // Use earlier footage first, then extend the out-point when the clip already starts at zero.
 const rightExtra=right.type?Infinity:Math.floor((rightAsset.duration-assemblySourceSpan(right)+.0001)*30/(right.speed||1));
 return Math.min(Math.min(right.frames-(right.step||1),Math.max(0,leftExtra)),
  Math.max(-Math.min(left.frames-(left.step||1),Math.max(0,rightExtra)),requested));
}
function assemblyRollEdge(d,index,delta){
 const left=d.sequence[index],right=d.sequence[index+1];
 left.frames+=delta;
 right.frames-=delta;
 if(!right.type)right.in=Math.max(0,right.in+delta/30*(right.speed||1));
}
function assemblySplitCut(cut,left){
 return [{...cut,frames:left},{...cut,in:cut.in+left/30*(cut.speed||1),frames:cut.frames-left}];
}
function assemblyBreakCuts(draft,indices){
 const {sequence,assets,reuse}=draft,selectedIndices=new Set(indices);
 if(indices.some(index=>sequence[index]?.type))throw Error(PHOTO_EDIT_NOTE);
 const next=[],selected=[],used=new Map();
 for(const cut of sequence)used.set(cut.clip_id,(used.get(cut.clip_id)||0)+1);
 let skipped=0;
 for(const [index,cut] of sequence.entries()){
  if(!selectedIndices.has(index)){next.push(cut);continue}
  const rightFrames=Math.ceil(cut.frames/2),nextID=sequence[index+1]?.clip_id;
  const candidates=assets.filter(asset=>asset.id!==cut.clip_id&&asset.id!==nextID&&
   (reuse||!used.has(asset.id))&&asset.duration+.0001>=rightFrames*(cut.speed||1)/30);
  const leastUsed=Math.min(...candidates.map(asset=>used.get(asset.id)||0));
  const preferred=candidates.filter(asset=>(used.get(asset.id)||0)===leastUsed);
  if(cut.frames<2||!preferred.length){skipped++;next.push(cut);continue}
  const replacement=preferred[Math.floor(Math.random()*preferred.length)];
  const [left,right]=assemblySplitCut(cut,Math.floor(cut.frames/2));
  selected.push(next.length,next.length+1);
  next.push(left,{...right,clip_id:replacement.id,in:0});
  used.set(replacement.id,(used.get(replacement.id)||0)+1);
 }
 if(!selected.length)throw Error('Break needs a clip of at least two frames and different footage that fits the second half. Add more eligible clips to this draft or enable reuse when creating it.');
 if(next.length>2000)throw Error('Break would exceed 2,000 clips. Select fewer clips.');
 return {sequence:next,selected,skipped};
}
function assemblySplitAt(d,seconds){
 const frame=Math.round(seconds*30),index=d.sequence.findIndex(c=>frame>c.at&&frame<c.at+c.frames);
 if(index<0)throw Error('Place the playhead inside a clip to split it.');
 const cut=d.sequence[index];
 if(cut.type)throw Error(PHOTO_EDIT_NOTE);
 d.sequence.splice(index,1,...assemblySplitCut(cut,frame-cut.at));
 d.sequence=assemblyReflow(d.sequence);
 return index+1;
}
document.addEventListener?.('keydown',e=>{
 if(typeof view==='undefined'||view!=='create'||!assemblyDraft||assemblySetup||assemblyBusy||
    document.querySelector('dialog[open]')||e.target?.closest('input,textarea,select,[contenteditable],.frame-select'))return;
 const shortcut=e.metaKey||e.ctrlKey,key=e.key.toLowerCase();
 const action=shortcut?({a:'assembly-select-all',d:'assembly-deselect',
  z:e.shiftKey?'assembly-redo':'assembly-undo',k:'assembly-split'})[key]:
  e.code==='Space'&&!e.target?.closest('button')?'assembly-play':null;
 if(action){e.preventDefault();$('#'+action)?.click()}
});
const assemblyStyleDefault={font:'sans',color:'#ffffff',opacity:100,outline:3,shadow:1,spacing:0,line_spacing:100,width:100,height:100,wrap_width:100,bold:true,italic:false,case:'original',glow:false,soften:false,echo:false,invert:false,outline_color:'#000000',background:false,background_color:'#000000'};
function assemblyHookPreset(preset){
 const yellow=preset==='yellow';
 return {
  hook_style:{...assemblyStyleDefault,font:'tiktok',color:yellow?'#f5d146':'#ffffff',
   outline:yellow?0:4,shadow:0,bold:!yellow,wrap_width:yellow?120:118},
  hook_size:yellow?68:60,
  hook_position:'middle'
 };
}
function assemblyTextEffects(style, scale, unit){
 const measure=value=>value*scale+unit;
 const shadows=[];
 if(style.shadow)shadows.push(`${measure(style.shadow)} ${measure(style.shadow)} 0 black`);
 if(style.glow)shadows.push(`0 0 ${measure(12)} #fff, 0 0 ${measure(6)} #fff`);
 if(style.echo)shadows.push(`${measure(9)} ${measure(4)} ${measure(2)} ${style.color}59`);
 return {textShadow:shadows.join(', ')||'none',filter:style.soften?`blur(${measure(2)})`:'none'};
}
// libass scales a font so its Windows ascent+descent equals the ASS size and steps lines by exactly that size;
// CSS sizes the em. Height in em of the face libass uses for each font (test_assembly_render.HookFontMatchTests).
const assemblyFontHeight={tiktok:1.36,elegance:1.38,eb_garamond:1.437,typewriter:1.514,handwriting:1.4673,neon:1.2744,sans:1.1172,serif:1.1362,mono:1.1328};
function assemblyEm(size,style){return size/(assemblyFontHeight[style?.font]||1)}
function assemblyPaintText(el,text,style,scale,unit,hook=false){
 const measure=value=>value*scale+unit;
 if(el.dataset.text!==text||!el.firstElementChild){
  el.dataset.text=text;
  el.innerHTML='<span class="assembly-text-box" aria-hidden="true"><span></span></span><span class="assembly-text-fill"></span>';
  el.firstElementChild.firstElementChild.textContent=text;
  el.lastElementChild.textContent=text;
 }
 const box=el.firstElementChild,fill=el.lastElementChild;
 el.dataset.hasText=String(Boolean(text));
 const width=(style.width||100)/100;
 const wrap=68*(style.wrap_width||100)/100;
 // Keep the hook inside the 10% guides with another 6% gutter on each side.
 const outline=style.invert?0:style.outline;
 const edge=hook?2*Math.max(outline,style.background?8:0,style.echo?11:0,style.glow?12:0,style.shadow||0):0;
 el.style.setProperty('--assembly-text-wrap',`calc(${(hook?Math.min(68,wrap):wrap)/width}% - ${measure(edge)})`);
 // Export: one ASS size per line at 100% spacing, else size × 1.18 × spacing (assembly_worker.spaced_caption).
 const spacing=style.line_spacing||100;
 el.style.setProperty('--assembly-line-height',(spacing===100?1:1.18*spacing/100)*(assemblyFontHeight[style.font]||1));
 el.style.setProperty('--assembly-glyph-x',(style.width||100)/100);
 el.style.setProperty('--assembly-glyph-y',(style.height||100)/100);
 Object.assign(el.style,{
  fontFamily:{tiktok:'TikTok Sans',elegance:'Cormorant Garamond',eb_garamond:'EB Garamond',typewriter:'Source Code Pro',handwriting:'Yesteryear',neon:'Abel',sans:'Arial',serif:'Georgia',mono:'Courier New'}[style.font],
  fontWeight:style.bold&&!(style.font==='tiktok'&&style.italic)?700:400,
  fontStyle:style.italic?'italic':'normal',letterSpacing:measure(style.spacing)
 });
 box.hidden=!style.background;
 box.style.opacity=style.opacity/100;
 box.firstElementChild.style.setProperty('--text-box-color',style.background_color||'#000000');
 box.firstElementChild.style.setProperty('--text-box-pad',measure(8));
 Object.assign(fill.style,{
  color:style.invert?'#ffffff':style.color,
  opacity:style.opacity/100,
  mixBlendMode:style.invert?'difference':'normal',
  webkitTextStroke:measure(2*outline)+' '+(style.outline_color||'#000000'),
  ...assemblyTextEffects(style,scale,unit)
 });
}
const assemblyEffects=[
 ['invert','Invert','Inverts the footage inside each letter.'],
 ['glow','Glow','Adds a soft halo around the letters.'],
 ['shadow','Shadow','Adds a dark offset for contrast over bright footage.'],
 ['soften','Soften','Softens the edges of the lettering.'],
 ['echo','Echo','Adds a faint, offset copy of the letters.']
];
function openAssemblyTextStyle(kind){
 const key=kind==='hook'?'hook_style':'lyric_style';assemblyDraft[key]??={...assemblyStyleDefault};let dialog=$('#assembly-style-dialog');if(!dialog){dialog=document.createElement('dialog');dialog.id='assembly-style-dialog';document.body.append(dialog)}
 const style={...assemblyStyleDefault,...assemblyDraft[key]},palette=['#ffffff','#000000','#ffe500','#ff3b30','#ff248a','#00d8ee','#32c759'];
 const range=(id,label,min,max,step)=>`<label>${label}<span class="assembly-style-range"><input data-text-style="${id}" type="range" min="${min}" max="${max}" step="${step}" value="${style[id]}"><output data-style-value="${id}">${style[id]}</output></span></label>`;
 dialog.innerHTML=`<header><h2>${kind==='hook'?'Hook':'Lyric'} style & effects</h2><button class="icon-button" id="assembly-style-close" aria-label="Close text effects">${icon('close')}</button></header><div class="assembly-style-body"><div id="assembly-style-sample"></div><div class="assembly-style-color"><fieldset><legend>Color</legend><div class="assembly-color-swatches">${palette.map(color=>`<button type="button" data-style-color="${color}" aria-label="Set color ${color}" style="--swatch:${color}"></button>`).join('')}<label class="assembly-custom-color" title="Custom color"><input aria-label="Custom color" data-text-style="color" type="color" value="${style.color}"></label></div><output id="assembly-color-value"></output></fieldset>${range('opacity','Opacity',0,100,1)}</div>
 <fieldset class="assembly-effect-picker"><legend>Effects</legend><div class="assembly-effect-grid">${assemblyEffects.map(([id,name,description])=>`<button type="button" data-style-effect="${id}" title="${description}"><span class="assembly-effect-example" data-effect="${id}" aria-hidden="true">Aa</span><span class="assembly-effect-label">${name}<span aria-hidden="true"></span></span></button>`).join('')}</div><div class="assembly-effect-detail"><strong></strong><p></p><label><input type="checkbox" aria-label="Enable selected effect"> On</label></div></fieldset>
 <div class="assembly-style-fields"><label>Font<select data-text-style="font">${[['tiktok','TikTok Sans · official'],['elegance','Elegance style · Cormorant Garamond'],['eb_garamond','EB Garamond'],['typewriter','Typewriter style · Source Code Pro'],['handwriting','Handwriting style · Yesteryear'],['neon','Neon style · Abel'],['sans','Sans'],['serif','Serif'],['mono','Monospace']].map(([id,name])=>`<option value="${id}" ${style.font===id?'selected':''}>${name}</option>`).join('')}</select></label><label>Case<select data-text-style="case">${['original','lower','upper'].map(c=>`<option ${style.case===c?'selected':''}>${c}</option>`).join('')}</select></label><label>Size<input id="assembly-style-size" type="number" min="${kind==='hook'?20:18}" max="100" value="${kind==='hook'?assemblyDraft.hook_size:assemblyDraft.lyric_size||46}"></label><label>Position<select id="assembly-style-position">${assemblyPositions.map(([p,label])=>`<option value="${p}" ${(kind==='hook'?assemblyDraft.hook_position:assemblyDraft.lyric_position||'lower')===p?'selected':''}>${label}</option>`).join('')}</select></label> ${range('outline','Outline thickness',0,8,.5)}<label>Outline color<input data-text-style="outline_color" type="color" value="${style.outline_color}"></label><label class="assembly-check"><input data-text-style="background" type="checkbox" ${style.background?'checked':''}>Text background</label><label>Background color<input data-text-style="background_color" type="color" value="${style.background_color}"></label>${range('shadow','Shadow · pixels',0,8,.5)}<label class="assembly-check"><input data-text-style="bold" type="checkbox" ${style.bold?'checked':''}>Bold</label><label class="assembly-check"><input data-text-style="italic" type="checkbox" ${style.italic?'checked':''}>Italic</label></div><fieldset class="assembly-shape"><legend>Spacing and shape</legend><div class="assembly-style-fields">
  ${range('spacing','Letter spacing',-3,20,.5)}${range('line_spacing','Line spacing · %',70,170,1)}
  ${range('width','Width · %',60,150,1)}${range('height','Height · %',60,150,1)}${range('wrap_width','Wrap width · %',50,155,1)}
 </div></fieldset></div><footer><button class="secondary" id="assembly-style-reset">Reset style</button><button class="primary" id="assembly-style-done">Done</button></footer>`;
 let selectedEffect=assemblyEffects[0];
 const detail=dialog.querySelector('.assembly-effect-detail');
 const sample=()=>{
  const s={...assemblyStyleDefault,...assemblyDraft[key]},el=$('#assembly-style-sample');
  const text=kind==='hook'?(assemblyDraft.hook||'Your hook appears here'):(assemblyLyricLines(assemblyDraft.audio.words)[0]?.text||'Your reviewed lyric line');
  el.style.fontSize=assemblyEm(kind==='hook'?assemblyDraft.hook_size:assemblyDraft.lyric_size,s)*.5+'px';
  assemblyPaintText(el,s.case==='upper'?text.toUpperCase():s.case==='lower'?text.toLowerCase():text,s,.5,'px',kind==='hook');
  detail.querySelector('strong').textContent=selectedEffect[1];
  detail.querySelector('p').textContent=selectedEffect[2];
  detail.querySelector('input').checked=Boolean(s[selectedEffect[0]]);
  dialog.querySelectorAll('[data-style-color]').forEach(button=>button.setAttribute('aria-pressed',String(button.dataset.styleColor===s.color)));
  dialog.querySelectorAll('[data-style-effect]').forEach(button=>button.setAttribute('aria-pressed',String(Boolean(s[button.dataset.styleEffect]))));
  $('#assembly-color-value').value=s.color;
  // Invert draws letters as a window onto the footage; an outline would hide that, so it is off while Invert is on.
  dialog.querySelectorAll('[data-text-style=outline],[data-text-style=outline_color]').forEach(input=>{input.disabled=Boolean(s.invert);input.closest('label').title=s.invert?'Outline is off while Invert is on':''});
  if($('#assembly-live-hook'))assemblyPlaybackUpdate();
 };
 dialog.querySelectorAll('[data-style-color]').forEach(button=>button.onclick=()=>{
  const input=dialog.querySelector('[data-text-style=color]');
  input.value=button.dataset.styleColor;input.oninput();
 });
 dialog.querySelectorAll('[data-style-effect]').forEach(button=>button.onclick=()=>{
  selectedEffect=assemblyEffects.find(effect=>effect[0]===button.dataset.styleEffect);
  setEffect(selectedEffect[0],!assemblyDraft[key][selectedEffect[0]]);
 });
 const setEffect=(effect,on)=>{
  assemblyChange(d=>{d[key][effect]=effect==='shadow'?(on?3:0):on});
  if(effect==='shadow'){
   dialog.querySelector('[data-text-style=shadow]').value=assemblyDraft[key].shadow;
   dialog.querySelector('[data-style-value=shadow]').value=assemblyDraft[key].shadow;
  }
  sample();
 };
 detail.querySelector('input').onchange=event=>setEffect(selectedEffect[0],event.target.checked);
 document.querySelectorAll('[data-text-style]').forEach(el=>el.oninput=()=>{const property=el.dataset.textStyle,value=el.type==='checkbox'?el.checked:el.type==='range'?Number(el.value):el.value;assemblyChange(d=>{
  d[key]={...d[key],[property]:value};
  if(property==='font'){
   if(['elegance','eb_garamond','handwriting','neon'].includes(value))d[key].bold=false;
   if(value==='typewriter')d[key].bold=true;
   if(value==='neon')Object.assign(d[key],{case:'upper',glow:true});
  }
 });if(property==='font'){dialog.querySelector('[data-text-style=bold]').checked=assemblyDraft[key].bold;dialog.querySelector('[data-text-style=case]').value=assemblyDraft[key].case;}const out=document.querySelector('[data-style-value='+property+']');if(out)out.value=value;sample()});
 $('#assembly-style-size').oninput=e=>{const value=Number(e.target.value);if(assemblyChangeSize(kind==='hook'?'hook':'lyric',value))sample()};$('#assembly-style-position').onchange=e=>{assemblyChange(d=>d[kind==='hook'?'hook_position':'lyric_position']=e.target.value);assemblyPlaybackUpdate()};
 $('#assembly-style-reset').onclick=()=>{assemblyChange(d=>d[key]=kind==='hook'?assemblyHookPreset('white').hook_style:{...assemblyStyleDefault});dialog.close();openAssemblyTextStyle(kind)};
 $('#assembly-style-close').onclick=$('#assembly-style-done').onclick=()=>{dialog.close();renderAssemblyEditor()};dialog.showModal();sample();hydrate();
}
