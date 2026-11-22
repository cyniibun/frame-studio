let audioSaveTimer=null,audioSaving=false,audioSaveQueued=false,audioSaveError='';
let audioLyricsView='timing',audioFollow=true,audioDragging=false,audioBeam=5,audioIsolate=false,audioLanguage='auto';
let audioSongs=[],audioSong=null,audioTab='overview',audioDirty=false,audioHistory=[],audioFuture=[],audioSelected=new Set(),audioAnchor=null,audioSection='',audioRange={start:0,end:1},audioRangeActive=false,audioLoop=false,audioZoom=1,audioOffset=0,audioPollTimer=null,audioFrame=null,audioSearch='';
const audioDrafts=new Map();
const audioLanguages=[
 ['auto','Auto'],['en','English'],['ar','Arabic'],['zh','Chinese'],['nl','Dutch'],['fr','French'],
 ['de','German'],['hi','Hindi'],['id','Indonesian'],['it','Italian'],['ja','Japanese'],['ko','Korean'],
 ['pl','Polish'],['pt','Portuguese'],['ru','Russian'],['es','Spanish'],['sv','Swedish'],['tl','Tagalog'],
 ['ta','Tamil'],['th','Thai'],['tr','Turkish'],['uk','Ukrainian'],['vi','Vietnamese'],
];
function audioLanguageOptions(selected){
 const options=audioLanguages.map(([code,label])=>`<option value="${code}"${code===selected?' selected':''}>${label}</option>`);
 if(!audioLanguages.some(([code])=>code===selected)){
  const label=new Intl.DisplayNames(['en'],{type:'language',fallback:'none'}).of(selected);
  options.push(`<option value="${esc(selected)}" selected>${esc(label||selected)} (previous setting)</option>`);
 }
 return options.join('');
}
const audioId=()=>crypto.randomUUID().replaceAll('-','');
const audioClone=value=>JSON.parse(JSON.stringify(value));
function audioTime(value){const ms=Math.round(Math.max(0,value||0)*1000),minutes=Math.floor(ms/60000);return minutes+':'+String(Math.floor(ms/1000)%60).padStart(2,'0')+'.'+String(ms%1000).padStart(3,'0')}
function audioParseTime(value){const parts=String(value).trim().split(':');if(parts.length>3||parts.some(p=>p===''||!/^\d+(\.\d+)?$/.test(p)))throw Error('Use seconds, M:SS.mmm or H:MM:SS.mmm.');return parts.reduce((n,p)=>n*60+Number(p),0)}
function audioReadDisplayedTime(value,stored){return value===audioTime(stored)?stored:audioParseTime(value)}
function audioStopAtBoundary(position,start,end,loop){return position>=end-.01?{pause:!loop,seek:loop?start:end}:position<start?{pause:false,seek:start}:null}
function audioFields(){return audioClone({title:audioSong.title,artist:audioSong.artist,notes:audioSong.notes,sections:audioSong.sections,words:audioSong.words,beat_grid:audioSong.beat_grid??null})}
function audioRemember(){if(audioSong)audioDrafts.set(audioSong.id,{song:audioClone(audioSong),dirty:audioDirty,history:audioClone(audioHistory),future:audioClone(audioFuture)})}
function audioChange(change){const before=audioFields();try{change()}catch(e){Object.assign(audioSong,before);throw e}audioHistory.push(before);if(audioHistory.length>50)audioHistory.shift();audioFuture=[];audioDirty=true;audioRemember();audioQueueSave()}
function audioUndo(){if(!audioHistory.length)return;audioFuture.push(audioFields());Object.assign(audioSong,audioHistory.pop());audioDirty=true;audioSelected.clear();audioRemember();audioQueueSave();if(typeof renderAudioPanel==='function'&&document.querySelector('#audio-panel'))renderAudioPanel()}
function audioRedo(){if(!audioFuture.length)return;audioHistory.push(audioFields());Object.assign(audioSong,audioFuture.pop());audioDirty=true;audioSelected.clear();audioRemember();audioQueueSave();if(document.querySelector('#audio-panel'))renderAudioPanel()}
function audioEdit(action,playhead){
 if(action==='split'){
  const words=audioSong.words,at=Number(playhead.toFixed(6));
  const index=words.findIndex(word=>word.start<at&&at<word.end);
  if(index<0)throw Error('Move the playhead inside a timed lyric block. It is already between blocks here.');
  const word=words[index],tokens=word.text.trim().split(/\s+/);
  if(tokens.length<2)throw Error('This block already contains one word. To adjust its time, drag its edges.');
  if(at-word.start<.01||word.end-at<.01)throw Error('Move the playhead at least 10 ms inside the block.');
  const split=Math.max(1,Math.min(tokens.length-1,Math.round(tokens.length*(at-word.start)/(word.end-word.start))));
  const right={...word,id:audioId(),text:tokens.slice(split).join(' '),start:at,timing:'manual'};
  audioChange(()=>words.splice(index,1,{...word,text:tokens.slice(0,split).join(' '),end:at,timing:'manual'},right));
  audioSelected=new Set([right.id]);audioAnchor=index+1;return;
 }
 const indices=audioSong.words.map((w,i)=>audioSelected.has(w.id)?i:-1).filter(i=>i>=0);if(action==='word-lines'&&audioSong.words.length){audioChange(()=>audioSong.words.forEach((w,i)=>w.line=i));return;}if(!indices.length)throw Error('Select a word first. Shift-click to select a range.');
 const first=indices[0],last=indices.at(-1);
 audioChange(()=>{
  if(action==='delete')audioSong.words=audioSong.words.filter(w=>!audioSelected.has(w.id));
  if(action==='split-words'){
   if(indices.length!==1)throw Error('Choose one timed word or line to split.');const word=audioSong.words[first],parts=word.text.trim().split(/\s+/);if(parts.length<2)throw Error('Edit the text to include spaces before splitting.');
   audioSong.words.splice(first,1,...parts.map((text,i)=>({...word,id:audioId(),text,start:word.start+(word.end-word.start)*i/parts.length,end:word.start+(word.end-word.start)*(i+1)/parts.length,timing:'estimated'})));
  }
  if(action==='merge'){
   if(indices.length<2||last-first+1!==indices.length)throw Error('Select adjacent words to combine.');const chosen=audioSong.words.slice(first,last+1);
   audioSong.words.splice(first,chosen.length,{...chosen[0],text:chosen.map(w=>w.text).join(' '),end:chosen.at(-1).end,timing:'manual'});
  }
  if(action==='line'){if(last-first+1!==indices.length)throw Error('Select adjacent words to group as a line.');const line=audioSong.words[first].line;indices.forEach(i=>audioSong.words[i].line=line)}
  if(action==='word-lines')audioSong.words.forEach((w,i)=>w.line=i);
  if(action==='previous-line'){if(!first)throw Error('This is already the first line.');const group=audioSong.words[first].line,previous=audioSong.words[first-1].line;if(group===previous)throw Error('Select the first word of a line.');for(let i=first;i<audioSong.words.length&&audioSong.words[i].line===group;i++)audioSong.words[i].line=previous;}
  if(action==='break')audioSong.words.forEach((w,i)=>{if(i>=first)w.line++});
 });audioSelected.clear();
}
function audioEditMessage(message){const status=$('#audio-edit-message');if(status){status.hidden=false;status.textContent=message}else audioNotice(message)}
function audioNotice(message){if(typeof toast==='function')toast(message);else console.warn(message)}
async function renderAudio(){
 if(audioSong){renderAudioSong();clearInterval(audioPollTimer);audioPollTimer=setInterval(pollAudioJob,1800);return}
 main.innerHTML='<div class="loading">Opening your songs…</div>';
 try{audioSongs=await api('audio');if(view!=='audio')return;main.innerHTML=`<section class="page-heading"><div><h1>Find your next moment.</h1><p>Your songs, lyric timings and reusable sections. Audio stays on its original drive.</p></div><div class="item-actions"><button class="secondary" id="audio-tiktok-open">Get audio from TikTok</button><button class="primary" id="add-songs">${icon('plus')}Add songs</button></div></section><label class="search audio-search">${icon('search')}<input id="audio-search" aria-label="Search songs" placeholder="Search songs or artists…" value="${esc(audioSearch)}"></label><div id="audio-song-list"></div>`;
 $('#audio-tiktok-open').onclick=openTikTokAudioImport;
 $('#add-songs').onclick=async()=>{const button=$('#add-songs');button.disabled=true;try{const result=await api('audio/choose',{});if(result.errors.length)audioNotice(result.errors.join(' · '));await renderAudio();if(result.songs.length)await openAudioSong(result.songs[0].id)}catch(e){audioNotice(e.message);button.disabled=false}};
 $('#audio-search').oninput=e=>{audioSearch=e.target.value;renderAudioList()};renderAudioList();
 }catch(e){if(view==='audio')main.innerHTML='<div class="empty"><h2>Could not open audio library</h2><p>'+esc(e.message)+'</p><button class="secondary" id="retry-audio">Try again</button></div>';if($('#retry-audio'))$('#retry-audio').onclick=renderAudio}
}
let tiktokAudioTimer=null;
function openTikTokAudioImport(){
 let dialog=$('#tiktok-audio-dialog');
 if(!dialog){
  dialog=document.createElement('dialog');dialog.id='tiktok-audio-dialog';
  dialog.setAttribute('aria-labelledby','tiktok-audio-title');
  dialog.innerHTML='<form><h2 id="tiktok-audio-title">Get audio from TikTok</h2><p>Paste a public post or sound link. Frame saves one audio file and keeps the original sound link for Schedule.</p><label>TikTok URL<input name="url" type="url" maxlength="4096" required placeholder="https://www.tiktok.com/…"></label><div class="tiktok-audio-progress" hidden><p role="status"></p><progress aria-label="Audio import progress"></progress></div><footer><button class="text-button" type="button" id="tiktok-audio-close">Close</button><button class="secondary" type="button" id="tiktok-audio-cancel" hidden>Cancel import</button><button class="primary" type="submit">Import audio</button></footer></form>';
  document.body.append(dialog);
  const form=dialog.querySelector('form');
  const status=dialog.querySelector('[role=status]');
  const setError=error=>{status.parentElement.hidden=false;status.textContent=error.message;dialog.querySelector('progress').hidden=true};
  $('#tiktok-audio-close').onclick=()=>dialog.close();
  $('#tiktok-audio-cancel').onclick=async()=>{try{showTikTokAudioJob(await api('audio/tiktok-cancel',{}))}catch(error){setError(error)}};
  form.onsubmit=async event=>{
   event.preventDefault();const button=form.querySelector('[type=submit]');button.disabled=true;
   try{
    showTikTokAudioJob(await api('audio/tiktok-import',{url:form.elements.url.value}));
    clearInterval(tiktokAudioTimer);tiktokAudioTimer=setInterval(pollTikTokAudioImport,800);
   }catch(error){button.disabled=false;setError(error)}
  };
 }
 if(!dialog.open)dialog.showModal();
 pollTikTokAudioImport();
}
function showTikTokAudioJob(job){
 const dialog=$('#tiktok-audio-dialog');if(!dialog)return;
 const active=job.phase==='running';
 const area=dialog.querySelector('.tiktok-audio-progress'),progress=area.querySelector('progress');
 const elapsed=Math.max(0,Math.floor(((job.finished_at||Date.now()/1000)-(job.started_at||Date.now()/1000))));
 area.hidden=job.phase==='idle';
 area.querySelector('p').textContent=(job.stage||'')+(job.started_at?' · '+elapsed+'s elapsed':'');
 progress.hidden=!active;
 if(Number.isFinite(job.percent))progress.value=job.percent;else progress.removeAttribute('value');
 progress.max=100;
 dialog.querySelector('[name=url]').disabled=active;
 dialog.querySelector('[type=submit]').disabled=active;
 $('#tiktok-audio-cancel').hidden=!active;
 $('#tiktok-audio-cancel').disabled=!!job.cancel_requested;
}
async function pollTikTokAudioImport(){
 try{
  const job=await api('audio/tiktok-import');
  showTikTokAudioJob(job);
  if(job.phase==='running'){
   if(!tiktokAudioTimer)tiktokAudioTimer=setInterval(pollTikTokAudioImport,800);
   return;
  }
  if(tiktokAudioTimer){
   clearInterval(tiktokAudioTimer);tiktokAudioTimer=null;
   if(job.phase==='complete'){
    toast('TikTok sound added to Audio Library.');
    if(view==='audio'&&!audioSong)renderAudio();
   }
  }
 }catch(error){
  clearInterval(tiktokAudioTimer);tiktokAudioTimer=null;
  showTikTokAudioJob({phase:'error',stage:error.message});
 }
}
function renderAudioList(){const songs=audioSongs.filter(s=>[s.title,s.artist].join(' ').toLowerCase().includes(audioSearch.toLowerCase()));$('#audio-song-list').innerHTML=songs.length?songs.map(s=>`<button class="audio-song-row" data-song="${s.id}"><span class="audio-song-icon">${icon('audio')}</span><span><strong>${esc(s.title)}</strong><small>${esc(s.artist||'Artist not set')} · ${s.sections.length} sections · ${s.words.length} timed items</small></span><span>${audioTime(s.duration)}</span><span class="audio-availability">${s.availability==='available'?'On drive':esc(s.availability)}</span>${icon('arrow')}</button>`).join(''):'<div class="empty"><h2>'+ (audioSongs.length?'No matching songs':'Start with a song')+'</h2><p>Add audio from your Mac or external drive. Waveforms are small caches; your sections and lyric edits stay saved.</p></div>';document.querySelectorAll('[data-song]').forEach(el=>el.onclick=()=>openAudioSong(el.dataset.song))}
async function openAudioSong(id){try{audioRemember();const song=await api('audio/'+id),draft=audioDrafts.get(id);audioSong=draft?.dirty?{...song,...draft.song,availability:song.availability,media:song.media,job:song.job,candidate:song.candidate,peaks:song.peaks}:song;audioDirty=!!draft?.dirty;audioHistory=draft?.history||[];audioFuture=draft?.future||[];audioLanguage=song.job?.kind==='transcribe'&&/^(auto|[a-z]{2,3})$/.test(song.job.language)?song.job.language:'auto';audioTab='overview';audioSelected.clear();audioSection='';audioRange={start:0,end:Math.min(30,song.duration)};audioRangeActive=false;audioZoom=1;audioOffset=0;renderAudioSong();clearInterval(audioPollTimer);audioPollTimer=setInterval(pollAudioJob,1800)}catch(e){audioNotice(e.message)}}
function stopAudioView(){audioRemember();clearInterval(audioPollTimer);cancelAnimationFrame(audioFrame);const player=$('#song-player');if(player)player.pause()}
function audioTransportIcon(name){const paths={pause:'<path d="M8 5v14M16 5v14"/>',volume:'<path d="m11 5-6 4H2v6h3l6 4zM15 8a6 6 0 0 1 0 8M18 5a10 10 0 0 1 0 14"/>',muted:'<path d="m11 5-6 4H2v6h3l6 4zM16 9l6 6M22 9l-6 6"/>'};return `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${paths[name]}</svg>`}
function audioTogglePlayback(){const player=$('#song-player');if(!player)return;if(player.paused){if(audioRangeActive&&player.currentTime>=audioRange.end-.01)player.currentTime=audioRange.start;player.play().catch(e=>audioNotice(e.message))}else player.pause();audioSyncTransport()}
function audioSeekPlayback(time){const player=$('#song-player');audioRangeActive=false;player.currentTime=Math.max(0,Math.min(audioSong.duration,Number(time)||0));audioSyncTransport();drawAudioWave()}
function renderAudioSong(){
 const s=audioSong;main.innerHTML=`<button class="back" id="back-audio">${icon('back')}Audio library</button><section class="page-heading"><div><h1 id="audio-song-title">${esc(s.title)}</h1><p>${esc(s.artist||'Artist not set')} · ${audioTime(s.duration)}</p></div><div class="item-actions"><button class="text-button danger-text" id="delete-song">Remove song</button><button class="primary" id="save-audio">Save changes</button></div></section><div class="audio-state"><span id="audio-save-state">${audioDirty?'Unsaved edits':'Saved on this Mac'}</span><strong id="audio-source-warning">${s.availability!=='available'?esc(s.availability)+' source — restore the original file to use its timings.':''}</strong></div><audio id="song-player" preload="metadata" ${s.media?`src="${s.media}"`:''}></audio><div class="audio-transport" role="group" aria-label="Song playback"><div class="audio-transport-buttons"><button class="audio-main-play" id="audio-main-play" aria-label="Play song" ${s.media?'':'disabled'}>${icon('play')}</button><button class="audio-skip" id="audio-skip-back" aria-label="Back 10 seconds" title="Back 10 seconds">${icon('back')}<span>10s</span></button><button class="audio-skip" id="audio-skip-forward" aria-label="Forward 10 seconds" title="Forward 10 seconds"><span>10s</span>${icon('arrow')}</button></div><div class="audio-transport-seek"><input id="audio-transport-seek" type="range" min="0" max="${s.duration}" step="0.01" value="0" aria-label="Song playhead" ${s.media?'':'disabled'}><div class="audio-transport-times"><span id="audio-transport-clock">0:00</span><span>${audioTime(s.duration).split('.')[0]}</span></div></div><div class="audio-transport-options"><label class="audio-speed-label">Speed<select id="audio-rate" aria-label="Playback speed">${[.25,.5,.75,1,1.25,1.5,2].map(rate=>`<option value="${rate}" ${rate===1?'selected':''}>${rate}×</option>`).join('')}</select></label><div class="audio-volume"><button id="audio-mute" aria-label="Mute audio">${audioTransportIcon('volume')}</button><input id="audio-volume" type="range" min="0" max="1" step="0.01" value="1" aria-label="Volume"></div></div><button class="text-button audio-whole" id="audio-whole">Play whole song</button></div><div id="audio-job"></div><nav class="audio-tabs" aria-label="Song workflows">${['overview','bpm','lyrics','sections'].map(tab=>`<button class="tab ${audioTab===tab?'active':''}" data-audio-tab="${tab}" aria-pressed="${audioTab===tab}">${tab==='bpm'?'BPM':tab[0].toUpperCase()+tab.slice(1)}</button>`).join('')}</nav><div id="audio-wave-shell"></div><section id="audio-panel"></section>`;
 $('#back-audio').onclick=()=>{stopAudioView();audioSong=null;renderAudio()};$('#save-audio').onclick=audioSave;
 $('#delete-song').onclick=()=>removeFrameItem({
  title:'Remove this song?',description:`“${s.title}” and its saved lyrics, sections, and waveform will move to Trash. The original audio file stays where it is.`,
  label:'Remove song',route:'audio/delete',id:s.id,onRemoved:()=>{
   stopAudioView();clearTimeout(audioSaveTimer);audioDrafts.delete(s.id);audioSong=null;audioDirty=false;
   assemblyLoaded=false;renderAudio();toast('Song removed from Frame.');
  }
 });
 $('#audio-rate').onchange=e=>{$('#song-player').playbackRate=Number(e.target.value);if($('#editor-speed'))$('#editor-speed').value=e.target.value};$('#audio-main-play').onclick=audioTogglePlayback;$('#audio-skip-back').onclick=()=>audioSeekPlayback($('#song-player').currentTime-10);$('#audio-skip-forward').onclick=()=>audioSeekPlayback($('#song-player').currentTime+10);$('#audio-transport-seek').oninput=e=>audioSeekPlayback(e.target.value);$('#audio-volume').oninput=e=>{$('#song-player').volume=Number(e.target.value);$('#song-player').muted=false;audioSyncTransport()};$('#audio-mute').onclick=()=>{$('#song-player').muted=!$('#song-player').muted;audioSyncTransport()};$('#audio-whole').onclick=()=>{audioRangeActive=false;$('#song-player').play().catch(e=>audioNotice(e.message))};
 const player=$('#song-player');player.onloadedmetadata=audioSyncTransport;player.onended=audioSyncTransport;player.onvolumechange=audioSyncTransport;player.onratechange=audioSyncTransport;player.onerror=()=>audioNotice('This audio could not play. Check the source drive and format; WAV, MP3 and M4A are the safest playback choices.');player.onplay=()=>{cancelAnimationFrame(audioFrame);audioTick()};player.onpause=()=>{cancelAnimationFrame(audioFrame);audioSyncTransport();drawAudioWave()};player.ontimeupdate=()=>{audioBoundary();highlightAudioWord();drawAudioWave()};
 document.querySelectorAll('[data-audio-tab]').forEach(el=>el.onclick=()=>{audioTab=el.dataset.audioTab;if(audioTab==='lyrics'&&audioZoom===1)audioZoom=Math.max(1,Math.min(64,Math.round(audioSong.duration/6)));document.querySelectorAll('[data-audio-tab]').forEach(b=>{b.classList.toggle('active',b.dataset.audioTab===audioTab);b.setAttribute('aria-pressed',b.dataset.audioTab===audioTab)});renderAudioWave();renderAudioPanel()});renderAudioWave();renderAudioPanel();renderAudioJob();audioSyncTransport();
}
function audioTick(){const player=$('#song-player');if(!player||player.paused||view!=='audio')return;audioBoundary();highlightAudioWord();drawAudioWave();audioFrame=requestAnimationFrame(audioTick)}
function audioBoundary(){const p=$('#song-player');if(!p||!audioRangeActive)return;const action=audioStopAtBoundary(p.currentTime,audioRange.start,audioRange.end,audioLoop);if(action){if(action.pause)p.pause();p.currentTime=action.seek}}
let audioRepeatCorrections=true;
function audioRepeatedCorrections(words,id,replacement){
 const normalize=text=>String(text).toLowerCase().replace(/[^\p{L}\p{N}]/gu,''),selected=words.find(w=>w.id===id);if(!selected||!normalize(replacement))return [];
 const lines=audioLyricLines(words),source=lines.find(l=>l.words.some(w=>w.id===id)),index=source.words.findIndex(w=>w.id===id);if(source.words.length<4)return [];
 const near=(a,b)=>{if(a===b)return true;if(Math.min(a.length,b.length)<4)return false;let row=Array.from({length:b.length+1},(_,i)=>i);for(let i=1;i<=a.length;i++){const next=[i];for(let j=1;j<=b.length;j++)next[j]=Math.min(next[j-1]+1,row[j]+1,row[j-1]+(a[i-1]===b[j-1]?0:1));row=next}return row[b.length]<=1};
 return lines.filter(line=>line!==source&&line.words.length===source.words.length&&near(normalize(line.words[index].text),normalize(selected.text))&&line.words.filter((w,i)=>i!==index&&normalize(w.text)===normalize(source.words[i].text)).length>=Math.ceil((source.words.length-1)*.85)).map(line=>line.words[index]).filter(w=>w.text!==replacement);
}
function audioPhraseMatches(lines,source,replacement){
 const normalize=text=>text.toLowerCase().match(/[\p{L}\p{N}]+/gu)?.join(' ')||'';
 const original=normalize(source.text),corrected=normalize(replacement),tokens=original.split(' ');
 if(!original||!corrected)return [];
 return lines.flatMap(line=>{
  const candidate=normalize(line.text);
  if(line.id===source.id||!candidate||candidate===corrected)return [];
  if(candidate===original)return [{line,exact:true}];
  const other=candidate.split(' '),limit=Math.floor(original.length*.15);
  if(tokens.length<5||other.length<5||tokens[0]!==other[0]||tokens.at(-1)!==other.at(-1)||Math.abs(candidate.length-original.length)>limit)return [];
  let row=Array.from({length:candidate.length+1},(_,i)=>i);
  for(let i=1;i<=original.length;i++){const next=[i];for(let j=1;j<=candidate.length;j++)next[j]=Math.min(next[j-1]+1,row[j]+1,row[j-1]+(original[i-1]===candidate[j-1]?0:1));row=next}
  return row.at(-1)<=limit?[{line,exact:false}]:[];
 });
}
function audioPhraseWords(line,text){
 const tokens=text.trim().split(/\s+/),same=tokens.length===line.words.length;
 const edge=i=>line.start+(line.end-line.start)*i/tokens.length;
 return tokens.map((text,i)=>same?{...line.words[i],text}:{id:audioId(),line:line.line,text,start:edge(i),end:edge(i+1),timing:'estimated'});
}
function openAudioPhraseEditor(id){
 const song=audioSong,originalWords=JSON.stringify(song.words),lines=audioLyricLines(song.words),source=lines.find(line=>line.id===id);if(!source)return;
 $('#song-player')?.pause();
 const dialog=document.createElement('dialog');dialog.className='audio-section-picker';dialog.setAttribute('aria-labelledby','phrase-edit-heading');
 dialog.innerHTML=`<form><header><h2 id="phrase-edit-heading">Correct lyric line</h2><button type="button" class="icon-button" data-cancel aria-label="Close lyric correction">${icon('close')}</button></header><div class="section-picker-body"><p class="helper">Original · ${audioTime(source.start)} — ${audioTime(source.end)}<br>${esc(source.text)}</p><label>Corrected lyric<input name="correction" maxlength="500" required value="${esc(source.text)}"></label><section class="section-picker-lyrics"><h3>Repeats to update</h3><p class="helper">Exact repeats are selected for you. Check any similar lines you want to include. If the word count changes, Frame estimates word timings within each original line.</p><div class="section-picker-lines" data-matches></div></section><p role="status" data-error></p></div><footer><button type="button" class="secondary" data-cancel>Cancel</button><button type="submit" class="primary">Apply correction</button></footer></form>`;
 document.body.append(dialog);
 const form=dialog.querySelector('form'),input=form.elements.correction,list=dialog.querySelector('[data-matches]'),error=dialog.querySelector('[data-error]'),apply=form.querySelector('[type=submit]');
 let matches=[],choices=new Map();
 function update(){
  const text=input.value.trim();
  apply.disabled=!text||text===source.text;
  matches=apply.disabled?[]:audioPhraseMatches(lines,source,text);
  list.innerHTML=matches.map(({line,exact},i)=>`<label class="audio-phrase-match"><input type="checkbox" value="${i}" ${(choices.get(line.id)??exact)?'checked':''}><span>${esc(line.text)}<small>${exact?'Exact repeat':'Similar line'} · ${audioTime(line.start)} — ${audioTime(line.end)}</small></span></label>`).join('')||'<p class="helper">No repeats selected for this correction.</p>';
  list.querySelectorAll('input').forEach(el=>el.onchange=()=>choices.set(matches[Number(el.value)].line.id,el.checked));
 }
 input.oninput=update;update();
 dialog.querySelectorAll('[data-cancel]').forEach(button=>button.onclick=()=>dialog.close());dialog.onclose=()=>dialog.remove();
 form.onsubmit=e=>{e.preventDefault();try{
  if(audioSong?.id!==song.id||JSON.stringify(audioSong.words)!==originalWords)throw Error('Lyrics changed while this dialog was open. Reopen it and try again.');
  const text=input.value.trim();if(!text||text===source.text)return;
  const selected=[source,...[...list.querySelectorAll('input:checked')].map(el=>matches[Number(el.value)].line)];
  const replacements=new Map(),removed=new Set();
  for(const line of selected){const words=audioPhraseWords(line,text);replacements.set(line.id,words);line.words.forEach(word=>removed.add(word.id))}
  audioChange(()=>{audioSong.words=audioSong.words.flatMap(word=>replacements.get(word.id)||(removed.has(word.id)?[]:[word]))});
  audioSelected.clear();dialog.close();renderAudioPanel();audioNotice(`Corrected ${selected.length} ${selected.length===1?'line':'lines'} · Undo reverts the batch`);
 }catch(e){error.textContent=e.message}};
 dialog.showModal();input.focus();input.select();
}
function audioActiveWord(words,position){return words.find(w=>w.start<=position&&position<w.end)||null}
function audioLyricLines(words){const lines=[];for(const w of words){let line=lines.at(-1);if(!line||line.line!==w.line){line={id:w.id,line:w.line,start:w.start,end:w.end,text:w.text,words:[w]};lines.push(line)}else{line.end=w.end;line.text+=' '+w.text;line.words.push(w)}}return lines}
function audioTimelineOffset(position,span,duration){return Math.max(-span/2,Math.min(duration-span/2,position-span/2))}
function audioSetWordEdge(id,edge,time){const index=audioSong.words.findIndex(w=>w.id===id);if(index<0||!['start','end'].includes(edge)||!Number.isFinite(time))return;const w=audioSong.words[index],previous=audioSong.words[index-1],next=audioSong.words[index+1];const lower=edge==='start'?(previous?.end||0):w.start+.01,upper=edge==='start'?w.end-.01:(next?.start??audioSong.duration);if(upper<lower)return;const value=Math.max(lower,Math.min(upper,Math.round(time*1000)/1000));if(Math.abs(w[edge]-value)<.000001)return;audioChange(()=>{w[edge]=value;w.timing='manual'})}
function audioSyncTransport(){const player=$('#song-player'),button=$('#editor-play'),nearby=$('#word-edit-play');if(nearby&&player){nearby.textContent=player.paused?'Play':'Pause';nearby.setAttribute('aria-label',player.paused?'Play audio near word editor':'Pause audio near word editor')};if(player&&$('#editor-clock'))$('#editor-clock').textContent=audioTime(player.currentTime)+' / '+audioTime(audioSong.duration);if(button&&player){button.textContent=player.paused?'Play':'Pause';button.setAttribute('aria-label',player.paused?'Play audio':'Pause audio')}if(player){const mainPlay=$('#audio-main-play'),seek=$('#audio-transport-seek'),clock=$('#audio-transport-clock'),mute=$('#audio-mute'),volume=$('#audio-volume');if(mainPlay){const playing=String(!player.paused);if(mainPlay.dataset.playing!==playing){mainPlay.dataset.playing=playing;mainPlay.innerHTML=player.paused?icon('play'):audioTransportIcon('pause');mainPlay.setAttribute('aria-label',player.paused?'Play song':'Pause song')}}if(seek){seek.value=player.currentTime;seek.style.setProperty('--audio-progress',Math.min(100,player.currentTime/audioSong.duration*100)+'%');seek.setAttribute('aria-valuetext',audioTime(player.currentTime)+' of '+audioTime(audioSong.duration))}if(clock)clock.textContent=audioTime(player.currentTime).split('.')[0];if(volume)volume.value=player.muted?0:player.volume;if(mute){const muted=player.muted||player.volume===0;if(mute.dataset.muted!==String(muted)){mute.dataset.muted=String(muted);mute.innerHTML=audioTransportIcon(muted?'muted':'volume');mute.setAttribute('aria-label',muted?'Unmute audio':'Mute audio')}}}}
function highlightAudioWord(){audioSyncTransport();const player=$('#song-player'),position=player?.currentTime||0,active=audioActiveWord(audioSong.words,position);
 if(player&&!player.paused&&!audioDragging&&!document.activeElement?.closest('#word-form,.audio-beat-controls')&&!(audioSelected.size===Number(!!active)&&(!active||audioSelected.has(active.id)))){audioSelected=new Set(active?[active.id]:[]);const form=$('#word-form');if(form){form.dataset.wordId=active?.id||'';for(const [id,value] of [['text',active?.text||''],['start',active?audioTime(active.start):''],['end',active?audioTime(active.end):''],['line',active?.line??0]]){const field=form.querySelector('#word-'+id);field.value=value;field.disabled=!active}document.querySelectorAll('[data-word]').forEach(el=>el.classList.toggle('selected',el.dataset.word===active?.id))}else if(active){renderAudioPanel();return}}
document.querySelectorAll('[data-word]').forEach(el=>el.classList.toggle('playing',el.dataset.word===active?.id));const current=$('#audio-current-word');if(current&&current.textContent!==(active?.text||'No active word'))current.textContent=active?.text||'No active word';document.querySelectorAll('[data-lyric-line]').forEach(el=>{const line=audioLyricLines(audioSong.words).find(l=>l.id===el.dataset.lyricLine);el.classList.toggle('playing',!!line&&line.start<=position&&position<line.end)});if($('#audio-current-time'))$('#audio-current-time').textContent=audioTime(position)}

function audioWaveOffset(offset,duration,zoom){return Math.max(0,Math.min(duration-duration/zoom,offset))}
function panAudioWave(offset){
 audioFollow=false;if($('#audio-follow'))$('#audio-follow').checked=false;
 audioOffset=audioWaveOffset(offset,audioSong.duration,audioZoom);drawAudioWave();
}
function renderAudioWave(){
 const shell=$('#audio-wave-shell');
 shell.innerHTML=`<div class="audio-wave-controls"><span>Scroll to pan when zoomed · Drag to scrub · Shift-drag to select</span><label>Zoom<input id="audio-zoom" type="range" min="1" max="64" step="1" value="${audioZoom}"></label><div class="audio-wave-navigation"><button type="button" class="secondary" id="audio-wave-prev" aria-label="Previous waveform view" title="Previous waveform view">${icon('back')}</button><button type="button" class="secondary" id="audio-wave-next" aria-label="Next waveform view" title="Next waveform view">${icon('arrow')}</button><form id="audio-wave-jump"><input aria-label="Jump to song time" placeholder="m:ss" required><button class="secondary">Go</button></form></div></div><canvas id="audio-wave" height="120" tabindex="0" aria-label="Song waveform. Scroll or use Left and Right to pan. Drag to scrub; Shift-drag to select a section."></canvas><div class="audio-wave-times"><span id="wave-left"></span><span id="wave-right"></span></div>`;
 const span=()=>audioSong.duration/audioZoom,step=direction=>panAudioWave(audioOffset+direction*span()*.8);
 $('#audio-zoom').oninput=e=>{const center=audioZoom===1?$('#song-player').currentTime:audioOffset+span()/2;audioZoom=Number(e.target.value);audioOffset=audioWaveOffset(center-span()/2,audioSong.duration,audioZoom);drawAudioWave()};
 $('#audio-wave-prev').onclick=()=>step(-1);$('#audio-wave-next').onclick=()=>step(1);
 $('#audio-wave-jump').onsubmit=e=>{e.preventDefault();const field=e.currentTarget.querySelector('input');try{const time=audioParseTime(field.value);if(time>audioSong.duration)throw Error('Enter a time within the song.');panAudioWave(time-span()/2);audioSeekPlayback(time);field.value=audioTime(time)}catch(error){audioNotice(error.message)}};
 const canvas=$('#audio-wave');
 canvas.onkeydown=e=>{if(!['ArrowLeft','ArrowRight'].includes(e.key))return;e.preventDefault();step(e.key==='ArrowLeft'?-1:1)};
 const wheel=e=>{
  if(audioDragging||audioZoom===1||e.ctrlKey||e.metaKey||!e.target.closest('#audio-wave,#audio-timeline-stage'))return;
  const delta=Math.abs(e.deltaX)>Math.abs(e.deltaY)?e.deltaX:e.deltaY;
  const moved=audioWaveOffset(audioOffset+delta*(e.deltaMode===1?16:e.deltaMode===2?canvas.clientWidth:1)*span()/Math.max(1,canvas.clientWidth),audioSong.duration,audioZoom);
  if(moved===audioOffset)return;
  e.preventDefault();panAudioWave(moved);
 };
 if(shell.audioWaveWheel)shell.removeEventListener('wheel',shell.audioWaveWheel);shell.audioWaveWheel=wheel;shell.addEventListener('wheel',wheel,{passive:false});
 let gesture=null;
 const point=e=>{const r=canvas.getBoundingClientRect();return Math.max(0,Math.min(audioSong.duration,audioOffset+(e.clientX-r.left)/r.width*audioSong.duration/audioZoom))};
 const scrub=e=>{const time=point(e);if(gesture.select){audioRange={start:Math.min(gesture.anchor,time),end:Math.max(gesture.anchor,time)};updateRangeFields()}else{audioRangeActive=false;$('#song-player').currentTime=time;highlightAudioWord()}drawAudioWave()};
 canvas.onpointerdown=e=>{e.preventDefault();const player=$('#song-player');gesture={anchor:point(e),select:e.shiftKey,resume:!player.paused};audioDragging=true;audioFollow=false;if($('#audio-follow'))$('#audio-follow').checked=false;player.pause();canvas.setPointerCapture(e.pointerId);scrub(e)};
 canvas.onpointermove=e=>{if(gesture)scrub(e)};
 canvas.onpointerup=e=>{if(!gesture)return;scrub(e);const previous=gesture;gesture=null;audioDragging=false;if(previous.select){audioSection='';if(audioTab==='sections')renderAudioPanel()}else highlightAudioWord();if(previous.resume)$('#song-player').play().catch(error=>audioNotice(error.message));drawAudioWave()};canvas.onpointercancel=()=>{gesture=null;audioDragging=false};if(audioTab==='lyrics')mountAudioTimeline();drawAudioWave();
}
function drawAudioWave(){
 const canvas=$('#audio-wave');if(!canvas||!audioSong)return;if(audioTab==='lyrics'&&audioZoom>1&&audioFollow&&!audioDragging)audioOffset=audioTimelineOffset($('#song-player')?.currentTime||0,audioSong.duration/audioZoom,audioSong.duration);const width=Math.max(320,canvas.clientWidth||640);if(canvas.width!==width)canvas.width=width;const ctx=canvas.getContext('2d'),height=canvas.height,duration=audioSong.duration,span=duration/audioZoom;ctx.clearRect(0,0,width,height);ctx.fillStyle='#171a15';ctx.fillRect(0,0,width,height);
 const x=time=>(time-audioOffset)/span*width;if(audioTab!=='lyrics'||audioRangeActive){ctx.fillStyle='#364226';ctx.fillRect(x(audioRange.start),0,x(audioRange.end)-x(audioRange.start),height);}
 const peaks=audioSong.peaks||[];ctx.fillStyle='#b4c28d';for(let i=0;i<width;i+=2){const t=audioOffset+i/width*span,index=Math.min(peaks.length-1,Math.floor(t/duration*peaks.length)),amplitude=(peaks[index]||.015)*(height*.43);ctx.fillRect(i,height/2-amplitude,1,Math.max(1,amplitude*2))}
 const grid=audioSong.beat_grid;if(grid){ctx.strokeStyle='#96b9d5';ctx.fillStyle='#bdd5eb';const step=60/grid.bpm*grid.cut_beats,first=Math.max(0,Math.ceil((audioOffset-grid.offset)/step));for(let i=first;i<first+2000;i++){const time=grid.offset+i*step;if(time>audioOffset+span||time>duration)break;ctx.beginPath();ctx.moveTo(x(time),0);ctx.lineTo(x(time),height);ctx.stroke();if(step/span*width>45)ctx.fillText(audioTime(time),x(time)+3,12)}}
 ctx.strokeStyle='#dcf18b';ctx.beginPath();ctx.moveTo(x($('#song-player')?.currentTime||0),0);ctx.lineTo(x($('#song-player')?.currentTime||0),height);ctx.stroke();drawAudioTimeline();$('#wave-left').textContent=audioTime(audioOffset);$('#wave-right').textContent=audioTime(Math.min(duration,audioOffset+span));
}
function updateRangeFields(){if($('#section-start'))$('#section-start').value=audioTime(audioRange.start);if($('#section-end'))$('#section-end').value=audioTime(audioRange.end)}
function audioQueueSave(){if(!['lyrics','bpm'].includes(audioTab)||typeof api!=='function')return;clearTimeout(audioSaveTimer);audioSaveError='';audioSaveStatus('Saving…');audioSaveTimer=setTimeout(()=>audioSave(true),450)}
function audioSaveStatus(message){const retry=$('#save-word-timings');if(retry)retry.hidden=!audioSaveError;const status=$('#audio-auto-save');if(status)status.textContent=message;if($('#audio-save-state'))$('#audio-save-state').textContent=message}
async function audioSave(automatic=false){
 if(audioSaving){audioSaveQueued=true;return}audioSaving=true;audioSaveError='';clearTimeout(audioSaveTimer);audioSaveStatus('Saving…');
 const button=$('#save-audio');if(button)button.disabled=true;
 const key=audioSong.id,media=audioSong.media,sent=audioFields(),revision=audioSong.revision;
 try{
  const updated=await api('audio/save',{id:key,revision,changes:sent});
  if(audioSong?.id!==key){const draft=audioDrafts.get(key);if(draft){const fields={};for(const field of Object.keys(sent))fields[field]=draft.song[field];const newer=JSON.stringify(fields)!==JSON.stringify(sent);draft.song={...updated,media,...(newer?fields:{})};draft.dirty=newer}return}
  const current=audioFields(),newer=JSON.stringify(current)!==JSON.stringify(sent);audioSong={...updated,media,...(newer?current:{})};audioDirty=newer;audioRemember();
  if($('#audio-save-state'))$('#audio-save-state').textContent=newer?'New edits still need saving':'Saved on this Mac';if($('#audio-song-title'))$('#audio-song-title').textContent=audioSong.title;
  if(!automatic&&document.querySelector('#audio-panel'))renderAudioPanel();audioSaveStatus(newer?'Saving newer edits…':'Saved automatically on this Mac');if(newer)audioSaveQueued=true;if(!automatic)audioNotice('Song edits and sections saved.');
 }catch(e){audioSaveError=e.message;audioSaveStatus('Could not save · edits kept here. Retry saving.');audioNotice(e.message+' Your unsaved edits are kept in this view.')}
 finally{audioSaving=false;if(button)button.disabled=false;if(audioSaveQueued){audioSaveQueued=false;audioQueueSave()}}
}

function audioDirtyState(){if($('#audio-save-state'))$('#audio-save-state').textContent=audioDirty?'Unsaved edits':'Saved on this Mac'}
function audioSectionBeat(start,end,grid){
 if(!grid||!Number.isFinite(grid.bpm)||grid.bpm<=0||!Number.isFinite(grid.offset)||grid.offset>=end)return start;
 const step=60/grid.bpm;
 const last=Math.floor((end-.001-grid.offset)/step);
 if(last<0)return start;
 return Number((grid.offset+Math.max(0,Math.min(last,Math.round((start-grid.offset)/step)))*step).toFixed(3));
}
function openAudioSectionPicker(section){
 const song=audioSong,player=$('#song-player'),lines=audioLyricLines(song.words),previous={...audioRange};
 const start=Math.min(player.currentTime||0,Math.max(0,song.duration-.01));
 const initial=section||{start,end:Math.min(song.duration,start+30)};
 const dialog=document.createElement('dialog');dialog.className='audio-section-picker';dialog.setAttribute('aria-labelledby','section-picker-heading');
 dialog.innerHTML=`<form><header><h2 id="section-picker-heading">${section?'Edit section':'Add section'}</h2><button type="button" class="icon-button" data-cancel aria-label="Close section picker">${icon('close')}</button></header>
 <div class="section-picker-body"><label>Section name<input name="title" maxlength="80" value="${esc(section?.name||'Section '+(song.sections.length+1))}" required></label>
 <div class="audio-time-fields"><label>Start time<input name="start" value="${audioTime(initial.start)}" required></label><label>End time<input name="end" value="${audioTime(initial.end)}" required></label></div>
 <label class="audio-inline"><input name="snap" type="checkbox" ${song.beat_grid?(section?'':'checked'):'disabled'}>Snap start to nearest mapped beat</label>
 ${song.beat_grid?'':'<p class="helper">Save a beat grid in BPM to enable snapping.</p>'}
 <section class="section-picker-lyrics"><div class="selection-header"><h3>Lyrics</h3><output data-range></output></div>
 <p class="helper">${lines.length?'Click a line to select it. Shift-click another to include the lines between.':'No reviewed lyrics yet. You can still set the range by time.'}</p>
 ${lines.length?`<div class="section-picker-lines">${lines.map((line,index)=>`<button type="button" data-line="${index}" aria-pressed="false"><span>${esc(line.text)}</span><small>${audioTime(line.start)} – ${audioTime(line.end)}</small></button>`).join('')}</div>`:''}
 <label class="section-picker-seek">Preview playhead<input name="seek" type="range" min="0" max="${song.duration}" step=".001" value="${initial.start}" ${song.media?'':'disabled'}></label>
 <div class="audio-actions"><button type="button" class="secondary" data-play>${icon('play')} Play section</button><button type="button" class="text-button" data-tail>Play last 3s</button></div></section>
 <p role="status" data-error></p></div><footer><button type="button" class="secondary" data-cancel>Cancel</button><button type="submit" class="primary">Save section</button></footer></form>`;
 document.body.append(dialog);
 const form=dialog.querySelector('form'),f=form.elements,error=dialog.querySelector('[data-error]'),readout=dialog.querySelector('[data-range]'),play=dialog.querySelector('[data-play]'),tail=dialog.querySelector('[data-tail]');
 const rows=[...dialog.querySelectorAll('[data-line]')];
 let anchor=null,accepted=false,playing=false;
 function range(){
  let start=audioParseTime(f.start.value);const end=audioParseTime(f.end.value);
  if(!(start>=0&&end>start&&end<=song.duration+.0005))throw Error('Keep start before end and both within the song.');
  if(f.snap.checked)start=audioSectionBeat(start,end,song.beat_grid);
  return {start,end:Math.min(end,song.duration)};
 }
 function update(){
  let bounds;try{bounds=range();error.textContent=''}catch(e){error.textContent=e.message}
  readout.textContent=bounds?`${audioTime(bounds.start)} – ${audioTime(bounds.end)} · ${(bounds.end-bounds.start).toFixed(2)}s`:'';
  rows.forEach((row,i)=>row.setAttribute('aria-pressed',String(!!bounds&&lines[i].end>bounds.start&&lines[i].start<bounds.end)));
  play.disabled=tail.disabled=!bounds||!song.media;
 }
 function sync(){f.seek.value=player.currentTime;play.textContent=playing&&!player.paused?'Pause preview':'Play section'}
 for(const input of [f.start,f.end,f.snap])input.addEventListener('input',()=>{anchor=null;update()});
 rows.forEach((row,i)=>row.onclick=e=>{
  if(!e.shiftKey||anchor===null)anchor=i;
  f.start.value=audioTime(lines[Math.min(i,anchor)].start);f.end.value=audioTime(lines[Math.max(i,anchor)].end);update();
 });
 function preview(last){
  if(playing&&!player.paused&&!last){player.pause();return}
  const bounds=range();audioRange=bounds;audioRangeActive=true;playing=true;
  player.currentTime=last?Math.max(bounds.start,bounds.end-3):bounds.start;player.play().catch(e=>{error.textContent=e.message});
 }
 play.onclick=()=>preview(false);tail.onclick=()=>preview(true);
 f.seek.oninput=()=>{audioRangeActive=false;player.currentTime=Number(f.seek.value)};
 player.addEventListener('timeupdate',sync);player.addEventListener('play',sync);player.addEventListener('pause',sync);
 dialog.querySelectorAll('[data-cancel]').forEach(button=>button.onclick=()=>dialog.close());
 dialog.onclose=()=>{if(playing)player.pause();player.removeEventListener('timeupdate',sync);player.removeEventListener('play',sync);player.removeEventListener('pause',sync);audioRangeActive=false;if(!accepted)audioRange=previous;dialog.remove();drawAudioWave()};
 form.onsubmit=e=>{e.preventDefault();try{
  const bounds=range(),name=f.title.value.trim();if(!name)throw Error('Name the section.');
  const updated={id:section?.id||audioId(),name,...bounds};
  audioChange(()=>{audioSong.sections=section?audioSong.sections.map(item=>item.id===section.id?updated:item):[...audioSong.sections,updated]});
  audioSection=updated.id;audioRange=bounds;accepted=true;dialog.close();renderAudioPanel();audioSave();
 }catch(e){error.textContent=e.message}};
 update();dialog.showModal();f.title.focus();f.title.select();
}
const audioLyricScroll=new Map();
function audioKeepLyricScroll(){
 const key=audioSong?.id,positions=audioLyricScroll.get(key)||{};
 const panes=['#audio-phrase-list','#audio-timing-editor','.audio-words'];
 const visible=node=>node&&!node.hidden&&!node.closest?.('[hidden]');
 for(const selector of panes){const node=$(selector);if(visible(node))positions[selector]=node.scrollTop}
 const page=document.scrollingElement;
 if(page&&visible($('#audio-phrase-list')))positions.page=page.scrollTop;
 audioLyricScroll.set(key,positions);
 return ()=>{
  for(const selector of panes){const node=$(selector);if(visible(node)&&positions[selector]!==undefined)node.scrollTop=positions[selector]}
  if(page&&visible($('#audio-phrase-list'))&&positions.page!==undefined)page.scrollTop=positions.page;
 };
}
function renderAudioPanel(){
 audioDirtyState();const s=audioSong;
 if(audioTab==='overview'){
  $('#audio-panel').innerHTML=`<div class="audio-overview"><form id="song-info"><label>Title<input id="song-title" value="${esc(s.title)}" maxlength="200" required></label><label>Artist<input id="song-artist" value="${esc(s.artist)}" maxlength="4000"></label><label>Notes<textarea id="song-notes" maxlength="4000">${esc(s.notes)}</textarea></label><button class="secondary" type="submit">Update song details</button></form><div><h2>Work with this song</h2><p>${s.sections.length} saved sections · ${s.words.length} timed lyric items</p><p class="helper">Auto-transcription is optional. Review its words and timing before using lyrics in an edit. Instrumentals work without lyrics.</p><p class="source-path">${esc(s.source.path)}</p><button class="secondary" id="build-wave">${s.peaks.length?'Rebuild waveform':'Build waveform'}</button><button class="text-button" id="clear-audio-cache">Clear preview cache</button><p class="helper">Clearing waveform and compatibility playback caches retains sections, lyrics and original audio.</p></div></div>`;
  ['title','artist','notes'].forEach(field=>$('#song-'+field).onchange=e=>{audioChange(()=>audioSong[field]=e.target.value);audioDirtyState()});
  $('#song-info').onsubmit=e=>{e.preventDefault();audioSave()};$('#build-wave').onclick=()=>startAudioTask('waveform');$('#clear-audio-cache').onclick=async()=>{try{const data=await api('audio/cache',{id:s.id});audioSong.peaks=data.peaks;if(!data.playback_ready){audioSong.media=null;$('#song-player').pause();$('#song-player').removeAttribute('src');$('#song-player').load()}drawAudioWave();audioNotice('Waveform cache cleared. Song edits remain saved.')}catch(e){audioNotice(e.message)}};return;
 }
 if(audioTab==='bpm'){
  $('#audio-panel').innerHTML=audioBeatControls(true);
  bindAudioBeats();
  return;
 }
 if(audioTab==='sections'){
  const section=s.sections.find(v=>v.id===audioSection);
  $('#audio-panel').innerHTML=`<div class="audio-section-editor"><div><h2>${section?'Edit section':'New section'}</h2><form id="section-form"><label>Name<input id="section-name" maxlength="80" value="${esc(section?.name||'Section '+(s.sections.length+1))}" required></label><div class="audio-time-fields"><label>Start<input id="section-start" value="${audioTime(audioRange.start)}" inputmode="decimal" required></label><label>End<input id="section-end" value="${audioTime(audioRange.end)}" inputmode="decimal" required></label></div><div class="audio-actions"><button class="primary" type="submit">Save section</button><button class="secondary" id="preview-section" type="button">Play selection</button><label class="audio-inline"><input type="checkbox" id="loop-section" ${audioLoop?'checked':''}>Loop</label></div></form>${section?'<button class="secondary" id="edit-section-lyrics">Edit with lyrics</button><button class="text-button" id="remove-section">Remove section</button><button class="secondary" id="use-section">Use this section for assembly</button>':''}<p class="helper">Sections may overlap. Each one references the original song.</p></div><div><div class="selection-header"><h2>Saved sections</h2><button class="text-button" id="new-section">Add section</button></div>${s.sections.length?s.sections.map(section=>`<button class="audio-section ${section.id===audioSection?'active':''}" data-section="${section.id}"><strong>${esc(section.name)}</strong><span>${audioTime(section.start)} — ${audioTime(section.end)} · ${(section.end-section.start).toFixed(2)}s</span></button>`).join(''):'<p class="helper">Drag across the waveform or enter start and end times, then save your first section.</p>'}</div></div>`;
  const readRange=()=>{const start=audioParseTime($('#section-start').value),end=audioParseTime($('#section-end').value);if(!(start>=0&&end>start&&end<=s.duration))throw Error('Keep start before end and both within the song.');audioRange={start,end};drawAudioWave()};
  $('#section-form').onsubmit=e=>{e.preventDefault();try{readRange();const name=$('#section-name').value.trim();if(!name)throw Error('Name the section.');const updated={id:section?.id||audioId(),name,...audioRange};audioChange(()=>{audioSong.sections=section?s.sections.map(v=>v.id===section.id?updated:v):[...s.sections,updated]});audioSection=updated.id;audioSave()}catch(error){audioNotice(error.message)}};
  $('#preview-section').onclick=()=>{try{readRange();audioRangeActive=true;const p=$('#song-player');p.currentTime=audioRange.start;p.play().catch(e=>audioNotice(e.message))}catch(e){audioNotice(e.message)}};$('#loop-section').onchange=e=>audioLoop=e.target.checked;
  $('#new-section').onclick=()=>openAudioSectionPicker();if(section)$('#edit-section-lyrics').onclick=()=>openAudioSectionPicker(section);
  document.querySelectorAll('[data-section]').forEach(el=>el.onclick=()=>{audioSection=el.dataset.section;const section=s.sections.find(v=>v.id===audioSection);audioRange={start:section.start,end:section.end};audioRangeActive=false;renderAudioPanel();drawAudioWave()});
  if(section){$('#remove-section').onclick=()=>{audioChange(()=>audioSong.sections=s.sections.filter(v=>v.id!==section.id));audioSection='';audioSave()};$('#use-section').onclick=async()=>{if(audioDirty){await audioSave();if(audioDirty){audioNotice('Finish saving the audio edits first.');return}}startAssembly({song_id:s.id,section_id:section.id,start:section.start,end:section.end})}}return;
 }
 const restoreScroll=audioKeepLyricScroll();
 try{renderAudioLyrics();if(audioTab==='lyrics'){mountAudioTimeline();drawAudioWave();highlightAudioWord();}}finally{restoreScroll()}
}
function renderAudioLyrics(){
 const beatOpen=$('.audio-beat-controls')?.open||false,waveShell=$('#audio-wave-shell'),jobBox=$('#audio-job');for(const shell of [waveShell,jobBox])if(shell&&$('#audio-panel').contains(shell))$('#audio-panel').before(shell);
 const s=audioSong,selected=s.words.filter(w=>audioSelected.has(w.id)),word=selected.length===1?selected[0]:null;
 $('#audio-panel').innerHTML=`<div class="audio-transcribe-controls"><label>Transcribe<select id="transcribe-range"><option value="all">Whole song</option>${s.sections.map(section=>`<option value="${section.id}">${esc(section.name)}</option>`).join('')}</select></label><label>Language<select id="lyrics-language">${audioLanguageOptions(audioLanguage)}</select></label><label>Decoding<select id="lyrics-decoding"><option value="1" ${audioBeam===1?'selected':''}>Fast · rough pass</option><option value="5" ${audioBeam===5?'selected':''}>More thorough · recommended</option></select></label><label>Audio input<select id="lyrics-input"><option value="mix" ${!audioIsolate?'selected':''}>Full mix</option><option value="vocals" ${audioIsolate?'selected':''}>Isolate vocals first</option></select></label><button class="secondary" id="transcribe-lyrics">Auto-transcribe locally</button><label class="secondary audio-file-label">Import SRT<input type="file" id="lyrics-srt" accept=".srt" class="sr-only"></label></div><p class="helper">Automatic lyrics need review. SRT imports keep line timings; splitting a line creates estimated word timings. Shift-click words to select a range.</p>
 ${s.candidate?`<div class="audio-candidate"><strong>Automatic candidate · ${s.candidate.words.length} words · ${esc(s.candidate.language||'unknown language')}</strong><p>${esc(s.candidate.input||'full mix')} · ${s.candidate.beam_size===5?'More thorough':'Fast'} decoding</p>${s.candidate.opening_check?`<p>Opening checked against the original mix · ${s.candidate.opening_check.recovered_words} words recovered. Review their text and timing.</p>`:''}<p>${esc(audioOpeningNotice(s.candidate))}</p>${s.candidate.unrecognized_ranges?.length?`<p class="audio-coverage-warning">No words recognized in ${s.candidate.unrecognized_ranges.map(r=>audioTime(r.start)+'–'+audioTime(r.end)).join(', ')}. These may be instrumental passages or missed lyrics; review before applying.</p>`:''}<p>${esc(s.candidate.notice||'Review text and timing before applying.')} Range ${audioTime(s.candidate.start||0)}–${audioTime(s.candidate.end||s.duration)}.</p><button class="secondary" id="use-automatic">${s.words.length?'Load candidate into editor · replaces this range':'Edit this transcript'}</button></div>`:''}
 <div class="audio-editor-heading"><div><h2>Lyrics</h2><p class="helper">Review phrases or refine individual word timings.</p></div><div class="audio-view-switch"><button class="secondary" id="lyrics-lines-view" aria-pressed="${audioLyricsView==='lines'}">Lyric lines</button><button class="secondary" id="lyrics-timing-view" aria-pressed="${audioLyricsView==='timing'}">Word timing</button></div></div><div id="audio-phrase-list" ${audioLyricsView==='lines'?'':'hidden'}>${audioLyricLines(s.words).map(line=>`<div class="audio-phrase" data-lyric-line="${line.id}"><div><strong>${esc(line.text)}</strong><small>${audioTime(line.start)} — ${audioTime(line.end)}</small></div><button class="secondary" data-play-line="${line.id}" aria-label="Play phrase ${esc(line.text)}">Play phrase</button><button class="secondary" data-correct-line="${line.id}">Correct line</button><button class="text-button" data-edit-line="${line.id}">Edit words</button></div>`).join('')||'<p class="helper">Adopt a candidate, import SRT or add words to begin.</p>'}</div><div id="audio-timing-editor" role="region" aria-label="Word timeline editor" class="${s.words.length?'audio-focused-editor':''}" ${audioLyricsView==='timing'?'':'hidden'}><header class="audio-focus-heading"><div><h2>Word timeline</h2><span class="helper">${esc(s.title)} · Shift-click words to select a range</span></div><button class="secondary" id="close-word-editor">Back to song</button></header>${audioBeatControls()}<div class="audio-live-word"><span>Playing now · <span id="audio-current-time">${audioTime($('#song-player')?.currentTime||0)}</span></span><strong id="audio-current-word">No active word</strong><p class="helper">Playback highlighting is separate from your edit selection.</p></div><div class="audio-audition"><span id="editor-clock">${audioTime($('#song-player')?.currentTime||0)} / ${audioTime(s.duration)}</span><button class="primary" id="editor-play">${$('#song-player')?.paused===false?'Pause':'Play'}</button><label class="audio-inline">Speed<select id="editor-speed">${[.25,.5,.75,1,1.25].map(rate=>`<option value="${rate}" ${($('#song-player')?.playbackRate||1)===rate?'selected':''}>${rate}×</option>`).join('')}</select></label><button class="secondary" id="editor-back">Back 2s</button><button class="secondary" id="audition-words">Play selected words</button><label class="audio-inline"><input id="loop-words" type="checkbox" ${audioLoop?'checked':''}>Loop selection</label></div><div class="audio-word-toolbar">${[['undo','Undo'],['redo','Redo'],['add','Add word'],['delete','Delete'],['split','Split at playhead'],['split-words','Split into words'],['merge','Combine'],['line','Group selection as line'],['break','Break before word'],['previous-line','Join previous line'],['word-lines','1 word per line']].map(([action,label])=>`<button class="secondary" data-word-action="${action}" ${action==='undo'&&!audioHistory.length||action==='redo'&&!audioFuture.length?'disabled':''}>${label}</button>`).join('')}</div><p class="helper" id="audio-edit-message" role="status" hidden></p><div class="audio-lyrics-layout"><section class="audio-line-builder"><h2>Line build preview</h2><p class="helper">Click a word to correct it. Shift-click to select a range; use Break before word to start a new lyric line.</p><div class="audio-words">${s.words.length?s.words.map((w,i)=>`${i&&w.line!==s.words[i-1].line?'<span class="audio-line-break"></span>':''}<button class="word-chip ${audioSelected.has(w.id)?'selected':''} ${w.timing==='estimated'||w.timing==='imported-line'?'estimated':''}" data-word="${w.id}" aria-pressed="${audioSelected.has(w.id)}" title="${audioTime(w.start)}–${audioTime(w.end)} · ${esc(w.timing)}">${esc(w.text)}</button>`).join(''):'<p class="helper">No lyrics saved. Transcribe, import timed SRT lines, or add words manually. Songs without lyrics can still be used.</p>'}</div></section><div class="audio-word-form"><div class="audio-word-transport"><button type="button" class="primary" id="word-edit-play">${$('#song-player')?.paused===false?'Pause':'Play'}</button><button type="button" class="secondary" id="word-edit-replay">Replay selection</button><label class="audio-repeat-toggle"><input type="checkbox" id="word-edit-repeats" ${audioRepeatCorrections?'checked':''}>Correct matching repeats</label></div>${word?`<h2>Current word · click to edit</h2><form id="word-form" data-word-id="${word.id}"><label class="audio-word-text-label">Word or missing phrase<input id="word-text" maxlength="500" value="${esc(word.text)}" required></label><div class="audio-time-fields"><label>Start<input id="word-start" value="${audioTime(word.start)}" required></label><label>End<input id="word-end" value="${audioTime(word.end)}" required></label></div><label>Line group<input id="word-line" type="number" min="0" max="100000" step="1" value="${word.line}"></label><p class="helper">Timing source: ${esc(word.timing)}. Correct the text here; changes save automatically. Use Split into words to turn a corrected phrase into individual words with estimated timings.</p><p class="audio-edit-hint">Saves automatically · Enter to confirm · Undo to revert</p></form>`:`<h2>${selected.length?selected.length+' words selected':'Current word'}</h2><p class="helper">Select a word on the left to correct its text and timing. To fill a missing passage, seek to it and choose Add word. Type the whole phrase, press Enter, then Split text to create individual words.</p>`}</div></div><div class="audio-editor-save"><span class="helper" id="audio-auto-save" role="status">${audioSaveError?'Could not save · edits kept here':audioDirty?'Saving…':'Saved automatically on this Mac'}</span><button class="secondary" id="save-word-timings" ${audioSaveError?'':'hidden'}>Retry saving</button></div></div>`;
 $('#save-word-timings').onclick=audioSave;bindAudioBeats();$('.audio-beat-controls').open=beatOpen;
 $('#close-word-editor').onclick=()=>{audioLyricsView='lines';renderAudioPanel()};
 $('#editor-play').onclick=audioTogglePlayback;
 $('#word-edit-repeats').onchange=e=>audioRepeatCorrections=e.target.checked;$('#word-edit-play').onclick=$('#editor-play').onclick;$('#word-edit-replay').onclick=()=>$('#audition-words').click();
 $('#editor-speed').onchange=e=>{$('#song-player').playbackRate=Number(e.target.value);$('#audio-rate').value=e.target.value};
 $('#editor-back').onclick=()=>{const player=$('#song-player');audioRangeActive=false;player.currentTime=Math.max(0,player.currentTime-2);highlightAudioWord();drawAudioWave()};
 if(s.words.length&&audioLyricsView==='timing'){$('#audio-timing-editor').insertBefore(waveShell,$('.audio-live-word'));if(jobBox)$('#audio-timing-editor').insertBefore(jobBox,$('.audio-beat-controls'));}

 $('#lyrics-lines-view').onclick=()=>{audioLyricsView='lines';renderAudioPanel()};$('#lyrics-timing-view').onclick=()=>{audioLyricsView='timing';renderAudioPanel()};
 document.querySelectorAll('[data-correct-line]').forEach(el=>el.onclick=()=>openAudioPhraseEditor(el.dataset.correctLine));
 document.querySelectorAll('[data-play-line]').forEach(el=>el.onclick=()=>{const line=audioLyricLines(s.words).find(l=>l.id===el.dataset.playLine);audioAudition(line.start,line.end)});document.querySelectorAll('[data-edit-line]').forEach(el=>el.onclick=()=>{const line=audioLyricLines(s.words).find(l=>l.id===el.dataset.editLine);audioSelected=new Set(line.words.map(w=>w.id));audioLyricsView='timing';audioZoom=Math.max(1,Math.min(64,s.duration/Math.max(5,line.end-line.start+2)));$('#song-player').currentTime=line.start;renderAudioWave();renderAudioPanel()});
 $('#loop-words').onchange=e=>audioLoop=e.target.checked;$('#audition-words').onclick=()=>{const chosen=s.words.filter(w=>audioSelected.has(w.id));if(!chosen.length){audioNotice('Select words to audition first.');return}audioAudition(chosen[0].start,chosen.at(-1).end)};
 $('#lyrics-language').onchange=e=>audioLanguage=e.target.value;
 $('#lyrics-decoding').onchange=e=>audioBeam=Number(e.target.value);$('#lyrics-input').onchange=e=>audioIsolate=e.target.value==='vocals';
 $('#transcribe-lyrics').onclick=()=>{const section=s.sections.find(v=>v.id===$('#transcribe-range').value);startAudioTask('transcribe',section)};
 $('#lyrics-srt').onchange=async e=>{const file=e.target.files[0];if(!file)return;if(audioDirty){audioNotice('Save your edits before importing SRT.');return}try{const updated=await api('audio/srt',{id:s.id,revision:s.revision,content:await file.text()});const before=audioFields();audioSong={...updated,media:s.media};audioHistory.push(before);audioFuture=[];audioDirty=false;audioRemember();renderAudioPanel();audioNotice('SRT lines imported. Their individual word timings still need adjustment.')}catch(error){audioNotice(error.message)}};
 if(s.candidate)$('#use-automatic').onclick=()=>{const c=s.candidate,start=c.start||0,end=c.end||s.duration;audioChange(()=>{audioSong.words=[...s.words.filter(w=>w.end<=start||w.start>=end),...c.words.map(w=>({...w,id:audioId()}))].sort((a,b)=>a.start-b.start)});audioSelected=new Set(audioSong.words.length?[audioSong.words.find(w=>w.start>=start)?.id||audioSong.words[0].id]:[]);audioLyricsView='timing';renderAudioPanel();$('#word-text')?.focus({preventScroll:true})};
 document.querySelectorAll('[data-word]').forEach(el=>el.onclick=e=>{const index=s.words.findIndex(w=>w.id===el.dataset.word);if(e.shiftKey&&audioAnchor!==null)audioSelected=new Set(s.words.slice(Math.min(audioAnchor,index),Math.max(audioAnchor,index)+1).map(w=>w.id));else if(e.metaKey||e.ctrlKey){audioSelected.has(el.dataset.word)?audioSelected.delete(el.dataset.word):audioSelected.add(el.dataset.word);audioAnchor=index}else{audioSelected=new Set([el.dataset.word]);audioAnchor=index;audioRangeActive=false;$('#song-player').currentTime=s.words[index].start}renderAudioPanel()});
 document.querySelectorAll('[data-word-action]').forEach(el=>el.onclick=()=>{try{const action=el.dataset.wordAction;if(action==='undo'){audioUndo();return}if(action==='redo'){audioRedo();return}if(action==='add'){
   const player=$('#song-player');player.pause();audioRangeActive=false;const added=audioInsertWord(player.currentTime||0);player.currentTime=added.start;
  }else if(action==='split'){const player=$('#song-player');player.pause();audioEdit(action,player.currentTime)}else audioEdit(action);renderAudioPanel();if(action==='split')audioEditMessage('Split into two blocks in the same lyric line.');if(action==='add'){$('#word-text')?.focus({preventScroll:true});$('#word-text')?.select()}}catch(e){audioEditMessage(e.message)}});
 if(word){
  const form=$('#word-form'),songId=s.id;let editTimer;
  const commit=(showError=false)=>{if(audioSong?.id!==songId||!form.isConnected)return false;try{
   const index=audioSong.words.findIndex(w=>w.id===form.dataset.wordId),current=audioSong.words[index];
   if(!current)return false;
   const readTime=key=>audioReadDisplayedTime(form.querySelector('#word-'+key).value,current[key]);
   const text=form.querySelector('#word-text').value.trim(),start=readTime('start'),end=readTime('end'),line=Number(form.querySelector('#word-line').value);
   if(!text||!Number.isInteger(line)||line<0||line>100000||!(start>=0&&end>start&&end<=s.duration)||index>0&&start<audioSong.words[index-1].end||index<audioSong.words.length-1&&end>audioSong.words[index+1].start)throw Error('Enter text and a valid time range without overlapping neighboring words.');
   if(text!==current.text||start!==current.start||end!==current.end||line!==current.line){const repeats=text!==current.text&&audioRepeatCorrections?audioRepeatedCorrections(audioSong.words,current.id,text):[];audioChange(()=>{for(const repeat of repeats)repeat.text=text;audioSong.words[index]={...current,text,start,end,line,timing:'manual'}});if(repeats.length)audioSaveStatus(`Also corrected ${repeats.length} matching repeat${repeats.length===1?'':'s'} · Undo reverts all`);document.querySelectorAll('[data-word],[data-timeline-word]').forEach(el=>{if(el.dataset.word===current.id||el.dataset.timelineWord===current.id||repeats.some(w=>w.id===(el.dataset.word||el.dataset.timelineWord)))el.textContent=text});document.querySelectorAll('[data-word-action="undo"]').forEach(el=>el.disabled=false);document.querySelectorAll('[data-word-action="redo"]').forEach(el=>el.disabled=true);drawAudioWave()}
   return true;
  }catch(error){if(showError)audioNotice(error.message);return false}};
  form.onkeydown=e=>{if(e.key==='Enter'){e.preventDefault();clearTimeout(editTimer);if(commit(true))audioSave(true)}};
  form.oninput=()=>{clearTimeout(editTimer);editTimer=setTimeout(()=>commit(false),500)};
  form.onchange=()=>{clearTimeout(editTimer);commit(true)};
  form.onsubmit=e=>{e.preventDefault();clearTimeout(editTimer);if(commit(true))audioSave(true)};
 }

}
async function startAudioTask(kind,section){try{const result=await api('audio/job',{id:audioSong.id,kind,beam_size:audioBeam,isolate_vocals:kind==='transcribe'&&audioIsolate,language:kind==='transcribe'?audioLanguage:'auto',start:section?.start||0,end:section?.end||audioSong.duration});audioSong.job=result.job;renderAudioJob();audioNotice('Audio task queued. Active clipping runs first.')}catch(e){audioNotice(e.message)}}
async function pollAudioJob(){if(view!=='audio'||!audioSong)return;const key=audioSong.id;try{const result=await api('audio/'+key);if(audioSong?.id!==key)return;const previous=audioSong.job?.phase;audioSong.job=result.job;if(result.media&&audioSong.media!==result.media){audioSong.media=result.media;$('#song-player').src=result.media}audioSong.availability=result.availability;if($('#audio-source-warning'))$('#audio-source-warning').textContent=result.availability==='available'?'':result.availability+' source — restore the original file to use its timings.';if(result.availability!=='available'&&$('#song-player')?.getAttribute('src')){$('#song-player').pause();$('#song-player').removeAttribute('src');$('#song-player').load()}audioSong.rhythm=result.rhythm;audioSong.candidate=result.candidate;audioSong.peaks=result.peaks;renderAudioJob();if(previous!==result.job.phase&&result.job.phase==='complete'){drawAudioWave();if(audioTab==='lyrics'||audioTab==='bpm')renderAudioPanel();audioNotice(result.job.message||'Audio analysis ready.')} }catch(e){console.warn(e.message)}}
function renderAudioJob(){const box=$('#audio-job');if(!box||!audioSong)return;const job=audioSong.job||{phase:'idle'},active=['waiting','running'].includes(job.phase);box.innerHTML=job.phase==='idle'?'':`<div class="audio-job-status"><strong>${active&&job.cancel_requested?'Cancelling…':job.phase==='waiting'?'Audio task queued':job.phase==='running'?(job.stage==='beats'?'Detecting BPM and beat alignment':job.stage==='checking_opening'?'Checking opening vocals':job.stage==='separating'?'Isolating vocals':job.stage==='transcribing'?'Transcribing lyrics':job.stage==='preview'?'Preparing playback preview':'Building waveform'):job.phase==='complete'?'Audio analysis ready':job.phase==='cancelled'?'Audio task cancelled':'Audio task needs attention'}</strong><p class="helper">${esc(job.message||'Your lyric edits remain separate from automatic analysis.')}</p>${active?`<p class="audio-progress-detail">${esc(audioProgressText(job))}</p>`:''}${active?`<progress ${job.phase==='running'&&job.total?`max="${job.total}" value="${job.done||0}"`:''} aria-label="Audio analysis progress"></progress><button class="text-button" id="cancel-audio-job" ${job.cancel_requested?'disabled':''}>Cancel audio task</button>`:''}</div>`;if(active)$('#cancel-audio-job').onclick=async()=>{try{audioSong.job=(await api('audio/cancel',{id:audioSong.id})).job;renderAudioJob()}catch(e){audioNotice(e.message)}}}

function audioAudition(start,end){audioRange={start,end};audioRangeActive=true;const p=$('#song-player');p.currentTime=start;p.play().catch(e=>audioNotice(e.message))}
function mountAudioTimeline(){
 const canvas=$('#audio-wave');if(!canvas||audioTab!=='lyrics')return;
 let stage=$('#audio-timeline-stage');if(!stage){stage=document.createElement('div');stage.id='audio-timeline-stage';canvas.before(stage);stage.append(canvas);const layer=document.createElement('div');layer.id='audio-timeline-words';stage.append(layer);const controls=document.createElement('div');controls.className='audio-timeline-controls';controls.innerHTML='<label class="audio-inline"><input id="audio-follow" type="checkbox">Follow playhead</label><span>Drag word edges · select an edge and use arrow keys to nudge 10 ms</span>';stage.before(controls);$('#audio-follow').checked=audioFollow;$('#audio-follow').onchange=e=>{audioFollow=e.target.checked;drawAudioWave()}}
 $('#audio-timeline-words').innerHTML=audioSong.words.map(w=>`<div class="audio-timed-word" data-timed-word="${w.id}" style="--lyric-color:${audioLineColor(w.line)}"><button class="audio-word-edge start" data-edge="start" aria-label="Start of ${esc(w.text)}. Arrow keys adjust timing" title="Drag start" data-edge-word="${w.id}"></button><button class="audio-word-label" data-timeline-word="${w.id}" title="${esc(w.text)} · ${audioTime(w.start)}–${audioTime(w.end)}">${esc(w.text)}</button><button class="audio-word-edge end" data-edge="end" aria-label="End of ${esc(w.text)}. Arrow keys adjust timing" title="Drag end" data-edge-word="${w.id}"></button></div>`).join('');
 document.querySelectorAll('[data-timeline-word]').forEach(el=>el.onclick=e=>{const word=audioSong.words.find(w=>w.id===el.dataset.timelineWord);audioSelectTimelineWord(word,e)});
 document.querySelectorAll('[data-edge-word]').forEach(el=>{let origin=null;
  el.onpointerdown=e=>{e.preventDefault();e.stopPropagation();const w=audioSong.words.find(w=>w.id===el.dataset.edgeWord);origin={x:e.clientX,time:w[el.dataset.edge],offset:audioOffset,span:audioSong.duration/audioZoom};audioDragging=true;el.setPointerCapture(e.pointerId)};
  el.onpointermove=e=>{if(!origin)return;const rect=canvas.getBoundingClientRect(),time=origin.time+(e.clientX-origin.x)/rect.width*origin.span;el.title='Release to set '+audioTime(time);const block=el.closest('.audio-timed-word'),index=audioSong.words.findIndex(w=>w.id===el.dataset.edgeWord),w=audioSong.words[index],edge=el.dataset.edge,low=edge==='start'?(audioSong.words[index-1]?.end||0):w.start+.01,high=edge==='start'?w.end-.01:(audioSong.words[index+1]?.start??audioSong.duration),value=Math.max(low,Math.min(high,time)),left=edge==='start'?value:w.start,right=edge==='end'?value:w.end;block.classList.add('dragging');block.style.left=((left-origin.offset)/origin.span*100)+'%';block.style.width=((right-left)/origin.span*100)+'%';const marker=$('#wave-right');if(marker)marker.textContent='Release edge at '+audioTime(time)};
  el.onpointerup=e=>{if(!origin)return;const time=origin.time+(e.clientX-origin.x)/canvas.getBoundingClientRect().width*origin.span;audioDragging=false;origin=null;try{audioSetWordEdge(el.dataset.edgeWord,el.dataset.edge,time);renderAudioPanel()}catch(error){audioNotice(error.message)}};
  el.onpointercancel=()=>{origin=null;audioDragging=false;el.closest('.audio-timed-word').classList.remove('dragging');drawAudioWave()};
  el.onkeydown=e=>{if(!['ArrowLeft','ArrowRight'].includes(e.key))return;e.preventDefault();const w=audioSong.words.find(w=>w.id===el.dataset.edgeWord),edge=el.dataset.edge;audioSetWordEdge(w.id,edge,w[edge]+(e.key==='ArrowLeft'?-.01:.01));audioDirtyState();drawAudioWave();const field=$('#word-'+edge);if(field&&audioSelected.size===1&&audioSelected.has(w.id))field.value=audioTime(w[edge]);renderAudioPanel();document.querySelector('[data-edge-word="'+w.id+'"][data-edge="'+edge+'"]')?.focus()};
 });drawAudioTimeline();
}
function audioSelectTimelineWord(word,event){const index=audioSong.words.indexOf(word);if(event.shiftKey&&audioAnchor!==null)audioSelected=new Set(audioSong.words.slice(Math.min(index,audioAnchor),Math.max(index,audioAnchor)+1).map(w=>w.id));else if(event.metaKey||event.ctrlKey){audioSelected.has(word.id)?audioSelected.delete(word.id):audioSelected.add(word.id);audioAnchor=index}else{audioSelected=new Set([word.id]);audioAnchor=index;audioRangeActive=false;const player=$('#song-player'),rect=$('#audio-wave')?.getBoundingClientRect();player.pause();const time=event.detail&&rect?.width?audioOffset+(event.clientX-rect.left)/rect.width*audioSong.duration/audioZoom:player.currentTime;player.currentTime=time>word.start&&time<word.end?time:word.start}audioLyricsView='timing';renderAudioPanel()}
function audioLineColor(line){return ['#c6dca4','#bdd5eb','#dec7e7','#ead4ac','#b8dfd2'][Math.abs(line)%5]}
function drawAudioTimeline(){const layer=$('#audio-timeline-words');if(!layer||audioTab!=='lyrics'||!audioSong)return;const span=audioSong.duration/audioZoom,position=$('#song-player')?.currentTime||0,active=audioActiveWord(audioSong.words,position),words=new Map(audioSong.words.map(w=>[w.id,w]));document.querySelectorAll('[data-timed-word]').forEach(el=>{const w=words.get(el.dataset.timedWord);if(!w)return;if(!el.classList.contains('dragging')){el.style.left=((w.start-audioOffset)/span*100)+'%';el.style.width=((w.end-w.start)/span*100)+'%';}el.hidden=w.end<audioOffset||w.start>audioOffset+span;el.classList.toggle('playing',w.id===active?.id);el.classList.toggle('selected',audioSelected.has(w.id))});document.querySelectorAll('.word-chip[data-word]').forEach(el=>{const w=words.get(el.dataset.word);if(w)el.style.setProperty('--lyric-color',audioLineColor(w.line))})}

function audioProgressText(job,now=Date.now()/1000){const elapsed=Math.max(0,now-(job.started_at||job.queued_at||now)),age=Math.floor(elapsed/60)+':'+String(Math.floor(elapsed)%60).padStart(2,'0');if(job.phase==='waiting')return 'Waiting for the local processing slot · '+age+' elapsed';if(job.total>0){const done=Math.max(0,Math.min(job.total,job.done||0)),percent=Math.floor(done/job.total*100);return percent+'% · '+audioTime(done)+' / '+audioTime(job.total)+' audio · '+age+' elapsed'}return age+' elapsed'}

function audioOpeningNotice(candidate){const gap=Math.max(0,(candidate.words[0]?.start??candidate.end)-(candidate.start||0));return gap>=15?'No words recognized in the opening '+gap.toFixed(1)+' seconds of this range. Check whether it is instrumental or contains missed vocals.':''}

function audioInsertWord(time){
 const words=audioSong.words,inside=words.find(w=>w.start<=time&&time<w.end),previous=words.filter(w=>w.end<=time).at(-1);
 let start=Math.max(0,time),end=Math.min(audioSong.duration,start+.4,words.find(w=>w.start>=start)?.start??audioSong.duration);
 if(inside){start=time<=inside.start+.01?(inside.start+inside.end)/2:time;end=inside.end;if(end-start<.01)throw Error('Seek a little earlier to insert a word here.');}
 if(end-start<.01)throw Error('No room at this point. Seek into a gap or an existing word to divide its timing.');
 const word={id:audioId(),text:'New word',start,end,line:inside?.line??previous?.line??0,timing:'manual'};
 audioChange(()=>{if(inside){inside.end=start;inside.timing='manual';}audioSong.words=[...words,word].sort((a,b)=>a.start-b.start)});audioSelected=new Set([word.id]);return word;
}

function audioBeatControls(expanded=false){const grid=audioSong.beat_grid||{bpm:120,offset:0,cut_beats:1};return `<details class="audio-beat-controls" ${expanded?'open':''}><summary id="audio-beat-summary">Beat grid · ${audioSong.beat_grid?grid.bpm+' BPM · every '+grid.cut_beats+' beats':'set tempo and cut interval'}</summary><div class="audio-beat-fields"><button class="secondary" id="detect-beats">Detect BPM</button>${audioSong.rhythm?`<button class="secondary" id="use-beats">Use estimate · ${audioSong.rhythm.bpm} BPM</button>`:''}<label>BPM<input id="beat-bpm" type="number" min="30" max="300" step=".01" value="${grid.bpm}"></label><label>First beat<input id="beat-offset" value="${audioTime(grid.offset)}"></label><button class="secondary" id="beat-align">First beat at playhead</button><label>Cut every<select id="beat-cuts">${[.25,.5,1,2,4,8].map(n=>`<option value="${n}" ${n===grid.cut_beats?'selected':''}>${n} beats</option>`).join('')}</select></label><button class="secondary" id="clear-beats">Clear grid</button></div><p class="helper">${esc(audioSong.rhythm?.notice||'Set BPM manually or detect a local estimate. Blue markers are suggested cut times; they do not change your video clips.')} Grid changes save automatically.</p></details>`}
function bindAudioBeats(){
 $('#detect-beats').onclick=()=>startAudioTask('beats');
 const update=()=>{try{const bpm=Number($('#beat-bpm').value),offset=audioParseTime($('#beat-offset').value),cut_beats=Number($('#beat-cuts').value);if(!Number.isFinite(bpm)||bpm<30||bpm>300||offset<0||offset>audioSong.duration)throw Error('Use BPM 30–300 and a first beat within the song.');audioChange(()=>audioSong.beat_grid={bpm,offset,cut_beats});$('#audio-beat-summary').textContent=`Beat grid · ${bpm} BPM · every ${cut_beats} beats`;drawAudioWave()}catch(e){audioNotice(e.message)}};
 for(const id of ['beat-bpm','beat-offset','beat-cuts'])$('#'+id).onchange=update;
 $('#beat-align').onclick=()=>{$('#beat-offset').value=audioTime($('#song-player').currentTime);update()};
 $('#clear-beats').onclick=()=>{audioChange(()=>audioSong.beat_grid=null);renderAudioPanel()};
 if($('#use-beats'))$('#use-beats').onclick=()=>{const {bpm,offset}=audioSong.rhythm;audioChange(()=>audioSong.beat_grid={bpm,offset,cut_beats:Number($('#beat-cuts').value)});renderAudioPanel()};
}
// Handle transport on press so a word transition cannot swallow a pending click.
let audioTransportPress=0;
document.addEventListener?.('pointerdown',e=>{if(e.button!==0||!e.target.closest?.('#editor-play,#word-edit-play,#audio-main-play'))return;e.preventDefault();audioTransportPress=Date.now();audioTogglePlayback()},true);
document.addEventListener?.('click',e=>{if(e.detail&&Date.now()-audioTransportPress<1200&&e.target.closest?.('#editor-play,#word-edit-play,#audio-main-play')){e.preventDefault();e.stopImmediatePropagation()}},true);
