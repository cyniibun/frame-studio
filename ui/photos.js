/* Photo banks: import dialog and bank list for the Create page. */
function photoAestheticLabel(name){return clean(String(name||'').replace(/^!+/,'')).replace(/^./,c=>c.toUpperCase())}
function assemblyPhotoIDs(photos,chosen){
 const ids=new Set();
 for(const photo of photos)if(chosen.has(photo.bank_id))ids.add(photo.id);
 return [...ids];
}
function photoBankOptions(banks,chosen){
 const groups=new Map();
 for(const bank of banks){const label=photoAestheticLabel(bank.aesthetic);if(!groups.has(label))groups.set(label,[]);groups.get(label).push(bank)}
 return [...groups].sort(([a],[b])=>a.localeCompare(b)).map(([label,items])=>`<div class="photo-bank-group"><h3>${esc(label)}</h3>${items.map(bank=>{
  const count=bank.photo_ids.length,cover=bank.photo_ids[0];
  return `<label class="assembly-bank-option photo-bank-option"><input type="checkbox" data-photo-bank="${esc(bank.id)}" ${chosen.has(bank.id)?'checked':''}>${cover?`<img loading="lazy" src="photo/${esc(cover)}/thumb" alt="">`:''}<span>${esc(bank.name)}<small>${count} photo${count===1?'':'s'}</small></span></label>`;
 }).join('')}</div>`).join('');
}
function photoImportProgressText(job,now=Date.now()/1000){
 const elapsed=Math.max(0,Math.floor(now-(job.started_at||now)));
 return [job.stage||'Importing photos',...(job.total>0?[`${job.done} / ${job.total}`]:[]),`${elapsed}s elapsed`].join(' · ');
}
function photoImportForm(plan){
 const copying=plan.copy>0;
 const options=plan.aesthetics.map(name=>`<option value="${esc(name)}">${esc(photoAestheticLabel(name))}</option>`).join('');
 return `<p class="helper">${plan.copy} to copy to ${esc(frameConfig.library_name)} · ${plan.in_place} already in library · ${plan.skipped} skipped</p>`+
  (copying?`<label>Aesthetic<select name="aesthetic">${options}<option value="__new">New aesthetic…</option></select></label><label class="photo-new-aesthetic" hidden>New aesthetic name<input name="new_aesthetic" maxlength="80" placeholder="london"></label>`:'')+
  `<label>Bank name<input name="name" maxlength="80" required value="${esc(plan.suggested_name||'')}"></label>`+
  (copying?`<label class="photo-trash-option"><input type="checkbox" name="trash_source">Move originals to Trash after copying</label>`:'');
}
async function openPhotoImport(onDone){
 let paths;
 try{paths=(await api('photos/choose',{})).paths}catch(error){toast(error.message);return}
 if(!paths.length)return;
 let plan;
 try{plan=await api('photos/plan',{paths})}catch(error){toast(error.message);return}
 const dialog=document.createElement('dialog');
 dialog.className='photo-import-dialog';dialog.setAttribute('aria-labelledby','photo-import-title');
 dialog.innerHTML=`<form method="dialog"><header><h2 id="photo-import-title">Add photos</h2></header><div class="photo-import-body">${photoImportForm(plan)}</div><div class="photo-import-progress" hidden><p role="status"></p><progress></progress></div><footer><button type="button" class="secondary" data-photo-cancel>Cancel</button><button type="submit" class="primary" data-photo-start ${plan.copy+plan.in_place?'':'disabled'}>Import</button></footer></form>`;
 document.body.append(dialog);
 const form=dialog.querySelector('form'),status=dialog.querySelector('[role=status]'),bar=dialog.querySelector('progress');
 const select=form.elements.aesthetic,custom=dialog.querySelector('.photo-new-aesthetic');
 if(select){const toggle=()=>{custom.hidden=select.value!=='__new'};select.onchange=toggle;toggle()}
 let polling=null,running=false;
 const close=()=>{clearInterval(polling);dialog.close();dialog.remove()};
 const finish=job=>{
  clearInterval(polling);running=false;
  const r=job.result||{};
  status.textContent=job.phase==='complete'?`Imported ${r.imported} · ${r.duplicates} duplicates skipped · ${(r.skipped||[]).length} skipped${r.trash_errors?.length?` · ${r.trash_errors.length} originals stayed in place`:''}`:(job.message||job.stage);
  bar.hidden=true;
  dialog.querySelector('[data-photo-cancel]').textContent='Done';
  if(job.phase==='complete')onDone?.();
 };
 const poll=async()=>{
  try{const job=await api('photos/import');
   if(job.phase==='running'){status.textContent=photoImportProgressText(job);if(job.total>0){bar.max=job.total;bar.value=job.done}else bar.removeAttribute('value')}
   else finish(job);
  }catch(error){status.textContent=error.message}
 };
 dialog.querySelector('[data-photo-cancel]').onclick=async()=>{
  if(running){try{await api('photos/import/cancel',{})}catch(error){status.textContent=error.message}}else close();
 };
 form.onsubmit=async event=>{
  event.preventDefault();
  const f=form.elements,aesthetic=select?(select.value==='__new'?f.new_aesthetic.value:select.value):'';
  try{
   const job=await api('photos/import',{paths,aesthetic,name:f.name.value,trash_source:Boolean(f.trash_source?.checked)});
   running=true;
   dialog.querySelector('.photo-import-body').hidden=true;dialog.querySelector('[data-photo-start]').hidden=true;
   dialog.querySelector('.photo-import-progress').hidden=false;status.textContent=photoImportProgressText(job);
   polling=setInterval(poll,500);
  }catch(error){toast(error.message)}
 };
 dialog.addEventListener('cancel',event=>{if(running)event.preventDefault()});
 dialog.showModal();
}
