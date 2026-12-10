'use strict';
let scheduleWeek='',scheduleData=null,scheduleName='',scheduleBusy=false,scheduleSerial=0;
const scheduleQueueSelection=new Set(),schedulePhoneSelection=new Set();
const scheduleLabels={open:'Open',assigned:'Assigned',queued:'Queued',sending:'Sending',scheduled:'Scheduled',history:'Previously scheduled',closed:'Closed',failed:'Needs attention',unverified:'Unverified'};

function scheduleDay(value){
 return new Intl.DateTimeFormat('en-US',{weekday:'short',month:'short',day:'numeric',timeZone:'UTC'}).format(new Date(value+'T12:00:00Z'));
}
function scheduleTime(value){
 const hour=Number(value.slice(11,13));
 return (hour%12||12)+' '+(hour<12?'AM':'PM');
}
function scheduleShift(value,days){
 const date=new Date(value+'T12:00:00Z');
 date.setUTCDate(date.getUTCDate()+days);
 return date.toISOString().slice(0,10);
}
function scheduleOptions(){
 return scheduleData.days.flatMap(day=>day.slots).filter(slot=>slot.phase==='open');
}
async function openSchedule(){
 const request=++scheduleSerial;
 main.innerHTML='<p class="loading" role="status">Opening Schedule…</p>';
 try{
  const result=await api('schedule'+(scheduleWeek?'?week='+encodeURIComponent(scheduleWeek):''));
  if(view!=='schedule'||scheduleSerial!==request)return;
  scheduleData=result;renderSchedule();
 }catch(error){
  if(view!=='schedule'||scheduleSerial!==request)return;
  main.innerHTML='<div class="empty"><h2>Could not open Schedule</h2><p>'+esc(error.message)+'</p><button class="secondary" id="schedule-retry">Try again</button></div>';
  $('#schedule-retry').onclick=openSchedule;
 }
}
async function scheduleUpdate(action,values,label){
 if(scheduleBusy)return;
 scheduleBusy=true;
 const status=$('#schedule-status'),start=Date.now();
 if(status){
  status.hidden=false;
  status.textContent=label;
 }
 const timer=setInterval(()=>{if(status?.isConnected)status.textContent=label+' · '+Math.floor((Date.now()-start)/1000)+'s'},500);
 try{
  await api('schedule/'+action,values);
  if(view==='schedule')await openSchedule();
 }catch(error){if(status?.isConnected)status.textContent=error.message;else toast(error.message)}
 finally{clearInterval(timer);scheduleBusy=false}
}
function scheduleSlotCard(row){
 const assigned=row.assignment;
 const asset=assigned&&scheduleData.exports.find(item=>item.name===assigned.export);
 const post=assigned?.post||row.studio;
 const canEdit=assigned&&['assigned','failed'].includes(assigned.phase);
 const canSend=canEdit&&!row.closed&&!row.studio&&row.available&&assigned.caption&&!asset?.manual_sound;
 const title=asset?.title||(assigned?'Saved export':post?.caption||'');
 const editable=canEdit?'<button type="button" class="text-button" data-schedule-edit="'+esc(assigned.export)+'">Edit assignment</button>':'';
 return '<div class="schedule-slot" data-schedule-slot="'+esc(row.slot)+'" data-phase="'+esc(row.phase)+'"><div class="schedule-slot-label"><time datetime="'+esc(row.slot)+'">'+scheduleTime(row.slot)+'</time><span>'+scheduleLabels[row.phase]+'</span></div>'+
  (title?'<strong title="'+esc(title)+'">'+esc(title)+'</strong>':'')+
  (asset?.manual_sound?'<p class="helper">Choose sound manually in TikTok</p>':'')+(assigned&&!row.available?'<p class="helper">Export unavailable</p>':'')+
  (assigned?.stage?'<p class="helper">'+esc(assigned.stage)+(assigned.phase==='sending'&&assigned.attempt_at?' · '+Math.max(0,Math.floor((Date.now()-Date.parse(assigned.attempt_at))/1000))+'s':'')+'</p>':'')+
  (assigned?.error?'<p class="schedule-slot-error">'+esc(assigned.error)+'</p>':'')+
  (assigned?.phase==='assigned'&&assigned.dry_verified?'<p class="helper">'+(assigned.sound?.verified?'Sound verified · '+esc(assigned.sound.title)+' · Original muted · Saved':'Upload dry run verified')+'</p>':'')+
  (post?'<a href="'+esc(post.url)+'" target="_blank" rel="noreferrer">Studio confirmation</a>':'')+
  editable+(row.phase==='unverified'&&!post?'<button class="text-button" type="button" data-schedule-reset="'+esc(row.slot)+'">Mark unsent</button>':'')+
  (canSend?'<label><input type="checkbox" data-schedule-select="'+esc(row.slot)+'" '+(scheduleQueueSelection.has(row.slot)?'checked':'')+'> Select to send</label>':'')+'</div>';
}
function schedulePhoneStatus(item){
 const job=item.phone_job;
 if(job&&['queued','running'].includes(job.phase))return job.stage||'Preparing phone copy';
 if(job?.phase==='error')return 'Phone send failed · '+job.message;
 if(item.phone_sent_at)return 'Sent to phone · '+new Date(item.phone_sent_at).toLocaleString('en-US',{timeZone:'America/New_York',month:'short',day:'numeric',hour:'numeric',minute:'2-digit'});
 if(item.phone_auto&&item.assigned)return 'Sends to phone at '+new Date(Date.parse(item.assigned)-30*60000).toLocaleString('en-US',{timeZone:'America/New_York',hour:'numeric',minute:'2-digit'})+' ET';
 return '';
}
function scheduleExportRow(item){
 const phone=schedulePhoneStatus(item),busy=['queued','running'].includes(item.phone_job?.phase);
 return '<div class="schedule-export-row"><input type="checkbox" aria-label="Select '+esc(item.title)+' for phone" data-schedule-phone="'+esc(item.name)+'" '+(schedulePhoneSelection.has(item.name)?'checked':'')+(busy?' disabled':'')+'>'+
 '<button type="button" class="schedule-export" draggable="'+!item.confirmed+'" data-schedule-export="'+esc(item.name)+'" aria-pressed="'+(item.name===scheduleName)+'"><strong>'+esc(item.title)+'</strong><small>'+esc(item.confirmed?'Scheduled':item.assigned?'Assigned · '+scheduleDay(item.assigned.slice(0,10))+' '+scheduleTime(item.assigned)+' ET':item.track||(item.title==='Unlinked export'?item.name:'Ready to assign'))+'</small>'+
 (phone?'<small class="schedule-phone-status" data-phase="'+esc(item.phone_job?.phase||(item.phone_sent_at?'sent':'timed'))+'">'+esc(phone)+'</small>':'')+'</button></div>';
}
function scheduleExportEditor(item){
 if(!item)return '<p class="helper">Choose an export to assign a slot or edit its caption.</p>';
 const assignment=scheduleData.days.flatMap(day=>day.slots).find(slot=>slot.assignment?.export===item.name);
 const row=assignment?.assignment;
 const options=scheduleOptions();
 const edit=row&&['assigned','failed'].includes(row.phase);
 const removable=row&&['assigned','failed','queued'].includes(row.phase);
 const disabled=item.confirmed||item.assigned&&!edit&&Boolean(assignment);
 return '<section class="schedule-export-editor"><h3>'+esc(item.title)+'</h3>'+
 '<form id="schedule-context"><label>Track<input name="track" maxlength="240" value="'+esc(item.track)+'"></label>'+
 '<label>Track genre or subgenre<input name="genre" maxlength="100" value="'+esc(item.genre)+'" placeholder="e.g. deep house, UK garage"></label>'+
 '<label>On-screen hook<textarea name="hook" maxlength="500" rows="2">'+esc(item.hook)+'</textarea></label>'+
 (row?'':'<label>Caption for phone posting<textarea name="caption" maxlength="1800" rows="3">'+esc(item.caption||'')+'</textarea></label>')+
 '<button type="button" class="secondary" id="schedule-original-audio">'+(item.original_audio?'✓ Using video’s original audio':'Use video’s original audio · No added sound')+'</button>'+
 '<label>TikTok sound link · optional<input name="sound_url" type="url" maxlength="500" value="'+esc(item.sound_url)+'"></label>'+
 '<label class="schedule-check"><input name="manual_sound" type="checkbox" '+(item.manual_sound?'checked':'')+'> I’ll select this sound manually in TikTok</label>'+
 '<label class="schedule-check"><input name="ready" type="checkbox" '+(item.ready?'checked':'')+'> Ready for automatic scheduling</label>'+
 '<label class="schedule-check"><input name="phone_auto" type="checkbox" '+(item.phone_auto?'checked':'')+'> Send to my phone 30 minutes before its slot</label><button class="secondary" type="submit">Save track details</button></form>'+
 (!disabled?'<form id="schedule-assignment"><label>'+(item.assigned?'Move to slot':'Choose slot')+'<select name="slot" required><option value="">Select an open slot</option>'+
 options.map(slot=>'<option value="'+esc(slot.slot)+'">'+scheduleDay(slot.slot.slice(0,10))+' · '+scheduleTime(slot.slot)+' ET</option>').join('')+
 '</select></label><button type="submit" class="secondary" '+(!options.length?'disabled':'')+'>'+(item.assigned?'Move assignment':'Assign slot')+'</button></form>':'')+
 (edit?'<form id="schedule-caption"><label>TikTok caption and hashtags<textarea name="caption" rows="3" maxlength="1800">'+esc(row.caption)+'</textarea></label>'+
 (Object.keys(row.tag_evidence||{}).length?'<p class="helper">'+esc(Object.entries(row.tag_evidence).map(([tag,evidence])=>tag+' · '+(evidence.support||evidence.kind||'reference')).join(', '))+'</p>':'')+
 (row.sources?.length?'<div class="schedule-sources">'+row.sources.map((url,i)=>'<a href="'+esc(url)+'" target="_blank" rel="noreferrer">Reference '+(i+1)+'</a>').join('')+'</div>':'')+
 '<div class="schedule-actions"><button class="secondary" type="button" id="schedule-suggest">Suggest caption</button><button class="secondary" type="submit">Save caption</button></div></form>':'')+
 (removable?'<button type="button" class="text-button" id="schedule-unassign">Remove from upload queue</button>':'')+
 (item.sound_url?'<p class="helper"><a class="text-button" href="'+esc(item.sound_url)+'" target="_blank" rel="noreferrer">Open original TikTok sound</a>'+
 (Number.isFinite(item.sound_start)?' · Use '+item.sound_start.toFixed(2)+'–'+(Number.isFinite(item.sound_end)?item.sound_end.toFixed(2):'…')+'s':'')+'</p>':'')+
 '<p class="helper">Link a TikTok sound from Audio Library to apply it from Studio Favorites and mute the original video.</p></section>';
}
function renderSchedule(){
 const data=scheduleData,selected=data.exports.find(item=>item.name===scheduleName);
 const start=data.days[0].date,end=data.days.at(-1).date;
 const action=data.action?{sync:'Checking Studio…','sign-in':'Finish sign-in in the Studio window, then click Sync Studio.'}[data.action]:'';
 const active=data.days.flatMap(day=>day.slots).some(slot=>['queued','sending'].includes(slot.phase));
 main.innerHTML='<section class="page-heading"><div><h1>Schedule</h1><p>'+(frameConfig.tiktok_account?'@'+esc(frameConfig.tiktok_account):'TikTok scheduler off · set tiktok_account in frame.json')+' · Eastern time · Slots close 3 hours before posting</p></div></section>'+
 '<div class="schedule-command"><div class="schedule-week-nav"><button class="secondary" id="schedule-prev">Previous week</button><strong>'+scheduleDay(start)+' – '+scheduleDay(end)+'</strong><button class="secondary" id="schedule-next">Next week</button><button class="text-button" id="schedule-today">This week</button></div>'+
 '<div class="schedule-actions"><button class="secondary" id="schedule-login">Open Studio sign-in</button><button class="secondary" id="schedule-sync">Sync Studio</button><button class="secondary" id="schedule-dry">Dry run</button><button class="primary" id="schedule-send">Send to TikTok</button></div></div>'+
 '<p class="schedule-health" role="status">'+esc(action||(active?'Processing Studio queue…':data.sync_at?'Studio last checked '+new Date(data.sync_at).toLocaleString('en-US',{timeZone:'America/New_York'})+' ET':'Studio availability is unverified. Frame checks before sending.'))+'</p>'+
 (data.issue?'<p class="schedule-issue">'+esc(data.issue)+' <button class="text-button" id="schedule-resume">Resume after resolving</button></p>':'')+
 '<p id="schedule-status" class="schedule-issue" role="status" hidden></p>'+
 '<div class="schedule-layout"><section class="schedule-sidebar" aria-label="Recent exports"><div class="schedule-sidebar-heading"><h2>Finished exports</h2><button type="button" class="primary" id="schedule-phone" '+(schedulePhoneSelection.size?'':'disabled')+'>Send '+(schedulePhoneSelection.size||'')+' to phone</button></div><p class="helper">Sends each video without its hook to your iMessage, then the hook and caption to copy into TikTok.</p><div class="schedule-exports">'+
 (data.exports.map(scheduleExportRow).join('')||'<p class="helper">Export a draft to add it here.</p>')+'</div>'+scheduleExportEditor(selected)+'</section>'+
 '<section class="schedule-calendar" aria-label="Weekly calendar">'+data.days.map(day=>'<div class="schedule-day"><h2>'+scheduleDay(day.date)+'</h2>'+day.slots.map(scheduleSlotCard).join('')+'</div>').join('')+'</section></div>'+
 '<details class="schedule-settings"><summary>Studio automation settings</summary><form id="schedule-settings"><label>Default track genre<input name="genre" maxlength="100" value="'+esc(data.settings.genre||'')+'"></label>'+
 '<label class="schedule-check"><input type="checkbox" name="live" '+(data.settings.live?'checked':'')+(data.settings.dry_verified?'':' disabled')+'> Enable live scheduling</label>'+
 '<label class="schedule-check"><input type="checkbox" name="auto" '+(data.settings.auto?'checked':'')+(data.settings.dry_verified?'':' disabled')+'> Automatically send eligible finished exports while Frame is open</label>'+
 '<span class="helper">'+(data.settings.dry_verified?'Auto-send includes exports finished after you enable it.':'Complete a dry run to unlock live scheduling.')+'</span><button class="secondary" type="submit">Save settings</button></form></details>';
 $('#schedule-prev').onclick=()=>{scheduleWeek=scheduleShift(start,-7);openSchedule()};
 $('#schedule-next').onclick=()=>{scheduleWeek=scheduleShift(start,7);openSchedule()};
 $('#schedule-today').onclick=()=>{scheduleWeek='';openSchedule()};
 $('#schedule-login').onclick=()=>scheduleUpdate('sign-in',{},'Opening Studio');
 $('#schedule-sync').onclick=()=>scheduleUpdate('sync',{},'Checking Studio');
 if($('#schedule-resume'))$('#schedule-resume').onclick=()=>scheduleUpdate('resume',{},'Resuming queue');
 $('#schedule-dry').onclick=()=>scheduleReview(true);
 $('#schedule-send').onclick=()=>scheduleReview(false);
 for(const item of document.querySelectorAll('[data-schedule-export]')){
  item.onclick=()=>{scheduleName=item.dataset.scheduleExport;renderSchedule()};
  item.ondragstart=event=>{event.dataTransfer.setData('text/plain',item.dataset.scheduleExport);event.dataTransfer.effectAllowed='move'};
 }
 for(const target of document.querySelectorAll('[data-schedule-slot][data-phase="open"]')){
  target.ondragover=event=>{event.preventDefault();event.dataTransfer.dropEffect='move'};
  target.ondrop=event=>{event.preventDefault();scheduleName=event.dataTransfer.getData('text/plain');scheduleUpdate('assign',{export:scheduleName,slot:target.dataset.scheduleSlot},'Assigning export')};
 }
 for(const item of document.querySelectorAll('[data-schedule-phone]'))item.onchange=()=>{
  if(item.checked)schedulePhoneSelection.add(item.dataset.schedulePhone);else schedulePhoneSelection.delete(item.dataset.schedulePhone);
  const button=$('#schedule-phone');button.disabled=!schedulePhoneSelection.size;button.textContent='Send '+(schedulePhoneSelection.size||'')+' to phone';
 };
 $('#schedule-phone').onclick=schedulePhoneReview;
 for(const item of document.querySelectorAll('[data-schedule-select]'))item.onchange=()=>{
  if(item.checked)scheduleQueueSelection.add(item.dataset.scheduleSelect);else scheduleQueueSelection.delete(item.dataset.scheduleSelect);
 };
 for(const button of document.querySelectorAll('[data-schedule-reset]'))button.onclick=()=>{if(confirm('Have you checked Studio and confirmed there is no scheduled post in this slot?'))scheduleUpdate('resolve-unsent',{slot:button.dataset.scheduleReset},'Resetting assignment')};
 for(const button of document.querySelectorAll('[data-schedule-edit]'))button.onclick=()=>{scheduleName=button.dataset.scheduleEdit;renderSchedule();$('#schedule-context input')?.focus()};
 const settings=$('#schedule-settings');
 settings.onsubmit=event=>{event.preventDefault();scheduleUpdate('settings',{live:settings.elements.live.checked,auto:settings.elements.auto.checked,genre:settings.elements.genre.value},'Saving settings')};
 if(!selected)return;
 const context=$('#schedule-context'),assign=$('#schedule-assignment'),caption=$('#schedule-caption');
 context.onsubmit=event=>{event.preventDefault();const fields=context.elements;scheduleUpdate('context',{export:selected.name,track:fields.track.value,genre:fields.genre.value,hook:fields.hook.value,...(fields.caption?{caption:fields.caption.value}:{}),sound_url:fields.sound_url.value,manual_sound:fields.manual_sound.checked,original_audio:!fields.sound_url.value&&Boolean(selected.original_audio),ready:fields.ready.checked,phone_auto:fields.phone_auto.checked},'Saving track details')};
 $('#schedule-original-audio').onclick=()=>scheduleUpdate('context',{export:selected.name,original_audio:true},'Keeping video audio');
 if(assign)assign.onsubmit=event=>{event.preventDefault();scheduleUpdate('assign',{export:selected.name,slot:assign.elements.slot.value},'Assigning export')};
 if($('#schedule-unassign'))$('#schedule-unassign').onclick=()=>scheduleUpdate('unassign',{export:selected.name,slot:selected.assigned},'Removing from upload queue');
 if(caption){
  const payload={export:selected.name,slot:selected.assigned};
  caption.onsubmit=event=>{event.preventDefault();scheduleUpdate('caption',{...payload,caption:caption.elements.caption.value},'Saving caption')};
  $('#schedule-suggest').onclick=()=>scheduleUpdate('suggest',payload,'Generating caption with Ollama');

 }
}
function schedulePhoneReview(){
 const items=scheduleData.exports.filter(item=>schedulePhoneSelection.has(item.name));
 if(!items.length){toast('Select exports to send to your phone.');return}
 const dialog=document.createElement('dialog');
 dialog.className='schedule-review';
 dialog.innerHTML='<h2>Send to phone</h2><p class="helper">Frame renders each video without its hook, then sends it to your iMessage with the hook and caption. Nothing is posted to TikTok.</p><ul>'+
 items.map(item=>{const slot=scheduleData.days.flatMap(day=>day.slots).find(row=>row.assignment?.export===item.name);const caption=slot?.assignment?.caption||item.caption||'';
  return '<li><strong>'+esc(item.title)+'</strong>'+(item.phone_sent_at?'<p class="schedule-slot-error">Already sent to phone. This sends it again.</p>':'')+'<p>Hook: '+esc(item.hook||'none')+'</p><p>Caption: '+esc(caption||'none saved')+'</p></li>'}).join('')+
 '</ul><div class="schedule-actions"><button type="button" class="secondary">Cancel</button><button type="button" class="primary">Send '+items.length+' to phone</button></div>';
 document.body.append(dialog);
 dialog.onclose=()=>dialog.remove();
 const [cancel,confirm]=dialog.querySelectorAll('button');
 cancel.onclick=()=>dialog.close();
 confirm.onclick=async()=>{
  dialog.close();
  const names=items.map(item=>item.name);
  schedulePhoneSelection.clear();
  if(scheduleBusy)return;
  scheduleBusy=true;
  try{
   const result=await api('schedule/phone',{exports:names});
   toast(result.failed.length?result.failed.map(row=>row.error).join(' '):'Preparing '+result.started.length+' phone '+(result.started.length===1?'copy':'copies')+'. Each one sends as soon as it renders.');
  }catch(error){toast(error.message)}
  finally{scheduleBusy=false;if(view==='schedule')openSchedule()}
 };
 dialog.showModal();
}
function scheduleReview(dry){
 const rows=scheduleData.days.flatMap(day=>day.slots).filter(slot=>scheduleQueueSelection.has(slot.slot)&&
  ['assigned','failed'].includes(slot.phase)&&slot.available&&slot.assignment?.caption);
 if(!rows.length||dry&&rows.length!==1){toast(dry?'Select one saved assignment for a dry run.':'Select saved assignments to send.');return}
 if(!dry&&!scheduleData.settings.live){toast('Complete a dry run and enable live scheduling in settings.');return}
 const dialog=document.createElement('dialog');
 dialog.className='schedule-review';
 dialog.innerHTML='<h2>'+(dry?'Review Studio dry run':'Review TikTok schedule')+'</h2><p class="helper">'+(dry?'Frame uploads one MP4 to Studio and stops before scheduling.':'Frame schedules these posts on @'+esc(frameConfig.tiktok_account)+'.')+'</p><ul>'+
 rows.map(row=>'<li><strong>'+scheduleDay(row.slot.slice(0,10))+' · '+scheduleTime(row.slot)+' ET</strong><p>'+esc(row.assignment.caption)+'</p></li>').join('')+
 '</ul><div class="schedule-actions"><button type="button" class="secondary">Cancel</button><button type="button" class="primary">'+(dry?'Run dry test':'Schedule posts')+'</button></div>';
 document.body.append(dialog);
 dialog.onclose=()=>dialog.remove();
 const [cancel,confirm]=dialog.querySelectorAll('button');
 cancel.onclick=()=>dialog.close();
 confirm.onclick=()=>{dialog.close();scheduleQueueSelection.clear();scheduleUpdate('queue',{slots:rows.map(row=>row.slot),dry_run:dry},'Starting Studio queue')};
 dialog.showModal();
}
setInterval(()=>{
 if(typeof view==='undefined'||view!=='schedule'||!scheduleData||scheduleBusy||document.querySelector('dialog[open], #schedule-context :focus, #schedule-caption :focus, #schedule-assignment :focus, #schedule-settings :focus'))return;
 const request=scheduleSerial;
 api('schedule'+(scheduleWeek?'?week='+encodeURIComponent(scheduleWeek):'')).then(data=>{
  if(view!=='schedule'||request!==scheduleSerial||scheduleBusy||JSON.stringify(data)===JSON.stringify(scheduleData))return;
  if(document.querySelector('dialog[open], #schedule-context :focus, #schedule-caption :focus, #schedule-assignment :focus, #schedule-settings :focus'))return;
  scheduleData=data;renderSchedule();
 }).catch(()=>{});
},6000);
