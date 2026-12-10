/* Batch recipes: saved Create videos setups that make styled drafts in one run. */
const RECIPE_LOOK_KEYS=['hook_style','lyric_style','hook_size','hook_position','lyrics','lyric_size','lyric_position','transition','reframe','fit','format','film_bars','mirror','stretch','clip_audio','solarize'];
const RECIPE_REFRAMES=[['original','Original'],['9:16','9:16'],['3:4','3:4'],['4:5','4:5'],['1:1','1:1'],['stretch','Stretch']];
const RECIPE_FX=[['invert','Invert'],['glow','Glow'],['echo','Echo'],['soften','Soften'],['background','Background']];
let recipeDoneBatch=null;// the last finished run, offered as "Review this batch"
let recipeList=[],recipeJob={phase:'idle'},recipeLoadRequest=null,recipePollTimer=null,recipeEditorLoaded=false;

function recipeHookKey(text){return String(text).trim().toLowerCase()}
function recipeHooksLeftText(recipe){
 const used=new Set(recipe.used_hooks||[]),total=recipe.hooks.length;
 const left=recipe.hooks.filter(hook=>!used.has(recipeHookKey(hook))).length;
 return `${left} of ${total} ${total===1?'hook':'hooks'} left`;
}
function recipeApplyCopiedLook(recipe,draft){
 const look={...(recipe.look||{})};
 for(const key of RECIPE_LOOK_KEYS)if(draft[key]!==undefined)look[key]=structuredClone(draft[key]);
 return {...recipe,look,copied_from:{id:draft.id,title:draft.title}};
}
function recipeFromForm(form,state){
 const f=form.elements,look=structuredClone(state.look||{});
 look.reframe=state.reframe||look.reframe||'original';
 look.film_bars=Number(f.film_bars.value);
 if(f.mirror)look.mirror=f.mirror.checked;
 if(f.solarize)look.solarize=f.solarize.value;
 if(f.clip_audio)look.clip_audio=Number(f.clip_audio.value);
 look.hook_style={...(look.hook_style||{})};
 for(const [key] of RECIPE_FX)look.hook_style[key]=f['fx_'+key].checked;
 const payload={name:f.name.value.trim(),aesthetic:f.aesthetic.value.trim(),banks:[...state.chosen],photo_banks:[...state.photoBanks],
  songs:[...state.songs],hooks:f.hooks.value.split('\n').map(line=>line.trim()).filter(Boolean),research_fallback:f.research_fallback.checked,
  look,timing:{use_beats:f.timing.value==='beats',interval:Number(f.interval.value)},reuse:f.reuse.checked,count:Number(f.count.value),
  title_pattern:f.title_pattern.value.trim(),copied_from:state.copied_from||null,mode:state.mode||'montage',short_clip:state.shortClip||'trim'};
 if(state.id){payload.id=state.id;payload.revision=state.revision}
 return payload;
}
function recipeJobText(job,now){
 if(job.phase!=='running')return '';
 const stage=job.stage&&job.stage!=='Starting'?job.stage:`Building draft ${job.made+1} of ${job.total}`;
 return `${stage} · ${Math.max(0,Math.floor(now/1000-job.started))}s elapsed · ${job.made} of ${job.total} made`;
}

/* Overview: the Recipes row and the run progress strip. */
function loadRecipes(){
 if(!recipeLoadRequest)recipeLoadRequest=api('recipes').then(result=>{recipeList=result.recipes;recipeJob=result.job;if(recipeJob.phase==='running')scheduleRecipePoll()}).finally(()=>recipeLoadRequest=null);
 return recipeLoadRequest;
}
function recipeCards(recipes){
 return recipes.map(r=>`<article class="recipe-card"><div><h3>${esc(r.name)}</h3><p>${esc(r.aesthetic)} · ${r.mode==='stretchtok'?'StretchTok · ':''}${r.count} ${r.count===1?'draft':'drafts'} per run · ${r.songs.length} ${r.songs.length===1?'song':'songs'}</p><p class="recipe-hooks-left">${esc(recipeHooksLeftText(r))}</p></div><div class="item-actions"><button class="primary" data-recipe-run="${esc(r.id)}">Run</button><button class="secondary" data-recipe-edit="${esc(r.id)}">Edit</button><button class="text-button" data-recipe-duplicate="${esc(r.id)}">Duplicate</button><button class="text-button danger-text" data-recipe-delete="${esc(r.id)}">Delete</button></div></article>`).join('');
}
function recipeJobStrip(){
 const job=recipeJob;
 if(job.phase!=='running')return '';
 return `<div class="recipe-job" role="status"><strong>Running “${esc(job.recipe_name)}”</strong><progress max="${job.total}" value="${job.made}" aria-label="Drafts made"></progress><span id="recipe-job-text">${esc(recipeJobText(job,Date.now()))}</span><button class="secondary" id="recipe-cancel">Cancel</button></div>`;
}
function recipeOnOverview(){return view==='create'&&(typeof reviewFeedOpen==='undefined'||!reviewFeedOpen)&&!assemblySetup&&!assemblyDraft&&!recipeEditing&&!assemblyAesthetic}
function mountRecipes(){
 const heading=document.querySelector('main .page-heading');
 if(!heading||!recipeOnOverview())return;
 let section=$('#recipes');
 if(!section){section=document.createElement('section');section.id='recipes';section.className='recipes';heading.after(section)}
 const busy=recipeJob.phase==='running';
 section.innerHTML=`<div class="recipes-heading"><div><h2>Recipes</h2><p class="helper">Saved batch setups. Run one to make styled drafts, rotating songs and never reusing a hook.</p></div><button class="secondary" id="recipe-new">New recipe</button></div>${recipeJobStrip()}${recipeList.length?`<div class="recipe-grid">${recipeCards(recipeList)}</div>`:'<p class="helper">No recipes yet. Save one to turn a batch like “12 MONEY drafts” into one click.</p>'}`;
 $('#recipe-new').onclick=()=>openRecipeEditor(null);
 const cancel=$('#recipe-cancel');if(cancel)cancel.onclick=async()=>{cancel.disabled=true;try{recipeJob=await api('recipes/cancel',{});toast('Stopping after the current draft…')}catch(error){toast(error.message)}};
 section.querySelectorAll('[data-recipe-run]').forEach(b=>{b.disabled=busy;b.onclick=()=>runRecipe(b.dataset.recipeRun)});
 section.querySelectorAll('[data-recipe-edit]').forEach(b=>b.onclick=()=>openRecipeEditor(recipeList.find(r=>r.id===b.dataset.recipeEdit)));
 section.querySelectorAll('[data-recipe-duplicate]').forEach(b=>b.onclick=async()=>{b.disabled=true;try{const copy=await api('recipes/duplicate',{id:b.dataset.recipeDuplicate});await loadRecipes();mountRecipes();toast(`Duplicated as “${copy.name}”.`)}catch(error){b.disabled=false;toast(error.message)}});
 section.querySelectorAll('[data-recipe-delete]').forEach(b=>b.onclick=()=>{
  const recipe=recipeList.find(r=>r.id===b.dataset.recipeDelete);
  removeFrameItem({title:`Delete “${recipe.name}”?`,description:'The recipe and its hook history are removed. Drafts it already made stay in Create videos.',label:'Delete recipe',route:'recipes/delete',id:recipe.id,
   onRemoved:()=>{recipeList=recipeList.filter(r=>r.id!==recipe.id);mountRecipes()}});
 });
}
function renderRecipesRow(){
 mountRecipes();
 loadRecipes().then(mountRecipes).catch(error=>toast(error.message));
}
async function runRecipe(id){
 try{recipeJob=await api('recipes/run',{id});mountRecipes();scheduleRecipePoll()}catch(error){toast(error.message)}
}
function scheduleRecipePoll(){
 clearTimeout(recipePollTimer);
 recipePollTimer=setTimeout(pollRecipeJob,1000);
}
async function pollRecipeJob(){
 try{recipeJob=await api('recipes/job')}catch(error){scheduleRecipePoll();return}
 if(recipeJob.phase==='running'){
  const text=$('#recipe-job-text'),bar=document.querySelector('.recipe-job progress');
  if(text&&bar&&recipeOnOverview()){text.textContent=recipeJobText(recipeJob,Date.now());bar.value=recipeJob.made;bar.max=recipeJob.total}
  else mountRecipes();
  scheduleRecipePoll();return;
 }
 const job=recipeJob,notes=[];
 if(job.skipped_songs?.length)notes.push('Skipped unavailable songs: '+job.skipped_songs.join(', '));
 if(job.missing_banks?.length)notes.push(`${job.missing_banks.length} clip ${job.missing_banks.length===1?'bank is':'banks are'} gone`);
 toast([job.message||(job.phase==='cancelled'?`Cancelled after ${job.made} drafts.`:''),...notes].filter(Boolean).join(' · '));
 await loadRecipes().catch(()=>{});
 if(job.made&&job.recipe_id)recipeDoneBatch={recipe:job.recipe_id,name:job.recipe_name,made:job.made};
 if(typeof reviewFeedOpen!=='undefined'&&reviewFeedOpen)return;// the feed follows its own runs; don't draw over it
 if(job.made){assemblyLoaded=false;if(recipeOnOverview()){assemblyAesthetic=job.aesthetic;renderAssembly();return}}
 mountRecipes();
}

/* The done notice after a run, with a way straight into the review feed for that batch. */
function recipeDoneStrip(){
 const done=recipeDoneBatch;if(!done)return '';
 return `<div class="recipe-job recipe-done" role="status"><strong>“${esc(done.name)}” made ${done.made} ${done.made===1?'draft':'drafts'}</strong><span class="helper">Keep or skip them one by one.</span><button class="primary" id="recipe-review-batch">Review this batch</button><button class="text-button" id="recipe-done-dismiss">Dismiss</button></div>`;
}
function bindRecipeDoneStrip(){
 const review=$('#recipe-review-batch'),dismiss=$('#recipe-done-dismiss');
 if(review)review.onclick=()=>{const recipe=recipeDoneBatch.recipe;recipeDoneBatch=null;openReviewFeed({recipe})};
 if(dismiss)dismiss.onclick=()=>{recipeDoneBatch=null;document.querySelector('.recipe-done')?.remove()};
}

/* Editor. */
function openRecipeEditor(recipe){
 const look=recipe?.look||{};
 recipeEditing={id:recipe?.id,revision:recipe?.revision,recipe:recipe||{name:'',aesthetic:'',hooks:[],used_hooks:[],count:12,title_pattern:'',research_fallback:false,reuse:false,timing:{use_beats:true,interval:2}},
  chosen:new Set(recipe?.banks||[]),photoBanks:new Set(recipe?.photo_banks||[]),songs:[...(recipe?.songs||[])],look:structuredClone(look),reframe:look.reframe||'original',copied_from:recipe?.copied_from||null,mode:recipe?.mode||'montage',shortClip:recipe?.short_clip||'trim',
  photoBefore:recipeEditing?.photoBefore||assemblyPhotoChosen};
 recipeEditorLoaded=false;
 renderAssembly();
}
/* The editor borrows the shared photo picker; give the Create videos form its own choice back on the way out. */
function recipeLeaveEditor(){if(recipeEditing)assemblyPhotoChosen=recipeEditing.photoBefore;recipeEditing=null}
/* Back to the Create videos overview, scrolled to the top where the Recipes row is. */
function recipeShowRow(){recipeLeaveEditor();assemblyAesthetic=null;renderAssembly();main.scrollIntoView({block:'start'})}
function closeRecipeEditor(){recipeShowRow()}
function renderRecipeEditorWhenReady(){
 if(recipeEditorLoaded){renderRecipeEditor();return}
 main.innerHTML='<div class="loading" role="status">Opening clip banks, songs and drafts…</div>';
 Promise.all([loadAssemblyCatalog(),api('audio'),api('assembly')]).then(([,songs,drafts])=>{assemblySongs=songs;assemblyDrafts=drafts;recipeEditorLoaded=true;if(view==='create'&&recipeEditing)renderRecipeEditor()}).catch(error=>{if(view==='create'&&recipeEditing)assemblyLoadError(error)});
}
function renderRecipeEditor(){
 const state=recipeEditing,r=state.recipe,look=state.look,style=look.hook_style||{},bars=look.film_bars??0;
 const songName=id=>assemblySongs.find(s=>s.id===id)?.title||'Missing song';
 main.innerHTML=`<section class="page-heading"><div><h1>${state.id?'Edit recipe':'New recipe'}</h1><p>Save a batch setup once, then run it whenever you add hooks.</p></div><button class="secondary" id="recipe-back">Back to drafts</button></section>
 <form id="recipe-form" class="assembly-form recipe-form">
 <section class="assembly-setup-card assembly-setup-basics"><div class="assembly-mode-switch" role="group" aria-label="Draft format">${ASSEMBLY_MODES.map(([mode,label,text])=>`<button type="button" class="assembly-mode" data-recipe-mode="${mode}" aria-pressed="${state.mode===mode}"><strong>${label}</strong><span>${text}</span></button>`).join('')}</div><h2>Recipe</h2><div class="assembly-pair"><label>Name<input name="name" maxlength="80" required value="${esc(r.name)}" placeholder="MONEY · women grindset"></label><label>Aesthetic<input name="aesthetic" maxlength="80" value="${esc(r.aesthetic)}" placeholder="Defaults to the first clip bank's folder"></label></div>
 <div class="assembly-pair"><label>Drafts per run<input name="count" type="number" min="1" max="50" step="1" required value="${r.count}"></label><label>Title pattern<input name="title_pattern" maxlength="150" value="${esc(r.title_pattern)}" placeholder="MONEY · women grindset {n} · {song}"></label></div><p class="helper">Title placeholders: {n} counts on across runs, {song} is the song title, {aesthetic} is the aesthetic.</p></section>
 ${assemblyBankPickerHTML()}
 <section class="assembly-setup-card"><h2>Songs</h2><p class="helper">Drafts take songs in this order and keep rotating across runs. Each uses the song's first saved section, or the whole song.</p><ol id="recipe-songs" class="recipe-songs"></ol><label>Add a song<select id="recipe-add-song"><option value="">Choose a song…</option>${assemblyOptions(assemblySongs.filter(s=>s.availability==='available'),'',s=>s.title+(s.sections?.length?' · '+s.sections[0].name:' · whole song'))}</select></label></section>
 <section class="assembly-setup-card"><h2>Hooks</h2><label>Hooks · one per line<textarea name="hooks" rows="9" placeholder="Paste hooks here, one per line">${esc(r.hooks.join('\n'))}</textarea></label><p class="recipe-hooks-left" id="recipe-hooks-left"></p><label class="assembly-check"><input name="research_fallback" type="checkbox" ${r.research_fallback?'checked':''}>Fill with research hooks when I run out</label>${state.id&&r.used_hooks?.length?'<button type="button" class="text-button" id="recipe-reset-hooks">Reset hook history</button>':''}</section>
 <section class="assembly-setup-card recipe-look"><h2>Look</h2><label>Copy look from a draft<select id="recipe-copy-look"><option value="">${state.copied_from?'Copied from “'+esc(state.copied_from.title)+'”':'Choose a styled draft…'}</option>${assemblyOptions(assemblyDrafts,'',d=>d.title)}</select></label><p class="helper">Copies hook and lyric styles, sizes, positions and transition. The controls below override it.</p>
 <fieldset class="assembly-reframe"><legend>Reframe footage</legend><p class="helper" data-stretch-only>StretchTok drafts are always stretched to fill this box. Original and Stretch fill the whole 9:16 frame.</p><div class="assembly-reframe-grid">${RECIPE_REFRAMES.map(([value,label])=>`<button class="secondary" type="button" data-recipe-reframe="${value}" aria-pressed="${state.reframe===value}">${label}</button>`).join('')}</div></fieldset>
 <label>Film bars · % each edge<input name="film_bars" type="number" min="0" max="35" step="1" value="${bars}"></label>
 <label>Clip audio under the song · % of the song's loudness<input name="clip_audio" type="number" min="0" max="100" step="1" value="${look.clip_audio??0}"></label>
 <label class="assembly-check"><input type="checkbox" name="mirror" ${look.mirror?'checked':''}>Mirror footage left to right</label>
 <label>Solarize · SOLAR//NEG<select name="solarize">${[['off','Off'],['solar','Solar'],['solar_bw','Solar · black & white'],['negative','Negative'],['negative_bw','Negative · black & white']].map(([value,label])=>`<option value="${value}" ${(look.solarize||'off')===value?'selected':''}>${label}</option>`).join('')}</select></label>
 <fieldset class="assembly-reframe"><legend>Hook text FX</legend><div class="recipe-fx">${RECIPE_FX.map(([key,label])=>`<label class="assembly-check"><input type="checkbox" name="fx_${key}" ${style[key]?'checked':''}>${label}</label>`).join('')}</div></fieldset></section>
 <section class="assembly-setup-card" data-stretch-only><h2>StretchTok</h2><p class="helper">Each draft is one clip under one song, with no cuts. Clips rotate through the banks and start at a random point; clips that cover the whole song section are used first.</p><fieldset class="assembly-reframe"><legend>If the clip is shorter than the song</legend><div class="assembly-stretch-short" role="group" aria-label="Short clips">${STRETCH_SHORT.map(([value,label,text])=>`<button type="button" class="secondary" data-recipe-short="${value}" aria-pressed="${state.shortClip===value}"><strong>${label}</strong><span>${text}</span></button>`).join('')}</div></fieldset></section>
 <section class="assembly-setup-card" data-montage-only><h2>Timing</h2><div class="assembly-pair"><label>Cut timing<select name="timing"><option value="beats" ${r.timing.use_beats?'selected':''}>Saved beat grid, when available</option><option value="fixed" ${r.timing.use_beats?'':'selected'}>Fixed interval</option></select></label><label>Fixed interval · seconds<input name="interval" type="number" min="0.1" max="120" step="0.1" value="${r.timing.interval}"></label></div><label class="assembly-check"><input name="reuse" type="checkbox" ${r.reuse?'checked':''}>Allow clips to repeat if needed</label></section>
 <div class="assembly-toolbar"><button class="primary" type="submit">Save recipe</button><button class="secondary" type="button" id="recipe-save-run">Save and run</button><span id="recipe-saving" role="status"></span></div><p id="assembly-error" role="alert"></p></form>`;
 const form=$('#recipe-form');
 const {primary}=assemblyBankPicker({chosen:state.chosen});
 assemblyPhotoChosen=state.photoBanks;assemblyPhotoPicker();
 const photoPicker=form.querySelector('.assembly-photo-picker');if(photoPicker)photoPicker.dataset.montageOnly='';
 const setMode=mode=>{
  state.mode=mode;
  document.querySelectorAll('[data-recipe-mode]').forEach(b=>b.setAttribute('aria-pressed',String(b.dataset.recipeMode===mode)));
  form.querySelectorAll('[data-montage-only]').forEach(el=>el.hidden=mode==='stretchtok');
  form.querySelectorAll('[data-stretch-only]').forEach(el=>el.hidden=mode!=='stretchtok');
 };
 document.querySelectorAll('[data-recipe-mode]').forEach(b=>b.onclick=()=>setMode(b.dataset.recipeMode));setMode(state.mode);
 document.querySelectorAll('[data-recipe-short]').forEach(b=>b.onclick=()=>{state.shortClip=b.dataset.recipeShort;document.querySelectorAll('[data-recipe-short]').forEach(x=>x.setAttribute('aria-pressed',String(x===b)))});
 const drawSongs=()=>{$('#recipe-songs').innerHTML=state.songs.length?state.songs.map((id,i)=>`<li><span>${esc(songName(id))}</span><button type="button" class="text-button" data-song-move="${i}:-1" ${i?'':'disabled'} aria-label="Move ${esc(songName(id))} up">Up</button><button type="button" class="text-button" data-song-move="${i}:1" ${i<state.songs.length-1?'':'disabled'} aria-label="Move ${esc(songName(id))} down">Down</button><button type="button" class="text-button danger-text" data-song-remove="${i}">Remove</button></li>`).join(''):'<li class="helper">No songs yet.</li>';
  document.querySelectorAll('[data-song-move]').forEach(b=>b.onclick=()=>{const [i,step]=b.dataset.songMove.split(':').map(Number);[state.songs[i],state.songs[i+step]]=[state.songs[i+step],state.songs[i]];drawSongs()});
  document.querySelectorAll('[data-song-remove]').forEach(b=>b.onclick=()=>{state.songs.splice(Number(b.dataset.songRemove),1);drawSongs()})};
 drawSongs();
 $('#recipe-add-song').onchange=e=>{const id=e.target.value;if(id&&!state.songs.includes(id)){state.songs.push(id);drawSongs()}e.target.value=''};
 const hooksLeft=()=>{$('#recipe-hooks-left').textContent=recipeHooksLeftText({hooks:form.elements.hooks.value.split('\n').map(h=>h.trim()).filter(Boolean),used_hooks:r.used_hooks||[]})};
 form.elements.hooks.oninput=hooksLeft;hooksLeft();
 const reset=$('#recipe-reset-hooks');
 if(reset)reset.onclick=()=>removeFrameItem({title:'Reset hook history?',description:'Every hook in this recipe can be used again, including ones already in drafts. Drafts stay as they are.',label:'Reset hook history',route:'recipes/reset-hooks',payload:{id:state.id,revision:state.revision},
  onRemoved:saved=>{state.revision=saved.revision;r.used_hooks=[];reset.remove();hooksLeft();toast('Hook history reset.')}});
 document.querySelectorAll('[data-recipe-reframe]').forEach(b=>b.onclick=()=>{state.reframe=b.dataset.recipeReframe;document.querySelectorAll('[data-recipe-reframe]').forEach(x=>x.setAttribute('aria-pressed',String(x===b)))});
 $('#recipe-copy-look').onchange=async e=>{
  const id=e.target.value;if(!id)return;
  try{
   const draft=await api('assembly/'+id),next=recipeApplyCopiedLook({look:state.look},draft);
   state.look=next.look;state.copied_from=next.copied_from;state.reframe=next.look.reframe||'original';
   form.elements.film_bars.value=next.look.film_bars??0;
   form.elements.mirror.checked=!!next.look.mirror;
   form.elements.solarize.value=next.look.solarize||'off';
   form.elements.clip_audio.value=next.look.clip_audio??0;
   for(const [key] of RECIPE_FX)form.elements['fx_'+key].checked=!!next.look.hook_style?.[key];
   document.querySelectorAll('[data-recipe-reframe]').forEach(x=>x.setAttribute('aria-pressed',String(x.dataset.recipeReframe===state.reframe)));
   toast(`Copied the look from “${draft.title}”.`);
  }catch(error){assemblyNotice(error.message)}
 };
 $('#recipe-back').onclick=closeRecipeEditor;
 const save=async run=>{
  state.photoBanks=assemblyPhotoChosen;// the photo picker replaces this set once banks load
  const payload=recipeFromForm(form,state);
  if(!payload.aesthetic&&state.chosen.size)payload.aesthetic=primary();
  const status=$('#recipe-saving');status.textContent='Saving recipe…';
  form.querySelectorAll('button').forEach(b=>b.disabled=true);
  try{
   const saved=await api('recipes/save',{recipe:payload});
   recipeShowRow();
   toast(`Saved “${saved.name}”.`);
   if(run)await runRecipe(saved.id);
  }catch(error){assemblyNotice(error.message);status.textContent='';form.querySelectorAll('button').forEach(b=>b.disabled=false)}
 };
 form.onsubmit=e=>{e.preventDefault();save(false)};
 $('#recipe-save-run').onclick=()=>{if(form.reportValidity())save(true)};
}
