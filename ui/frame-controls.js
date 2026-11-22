/* Use Frame controls while keeping native inputs as the form values. */
function frameSelect(select){
 if(select.multiple||select.size>1||!HTMLElement.prototype.showPopover)return;
 const wrap=document.createElement('span'),trigger=document.createElement('button'),menu=document.createElement('div');
 wrap.className='frame-select';
 trigger.type='button';trigger.className='frame-select-trigger';trigger.setAttribute('aria-haspopup','listbox');
 trigger.setAttribute('aria-expanded','false');
 menu.className='frame-select-menu';menu.popover='auto';menu.setAttribute('role','listbox');
 const label=select.getAttribute('aria-label')||[...(select.labels?.[0]?.childNodes||[])]
  .filter(node=>node.nodeType===Node.TEXT_NODE).map(node=>node.textContent.trim()).filter(Boolean).join(' ');
 if(label)menu.setAttribute('aria-label',label);
 select.after(wrap);wrap.append(select,trigger,menu);
 select.classList.add('frame-select-native');select.tabIndex=-1;
 select.setAttribute('aria-hidden','true');
 const refresh=()=>{
  trigger.textContent=select.selectedOptions[0]?.label||'Choose an option';
  trigger.disabled=select.disabled;
  if(label)trigger.setAttribute('aria-label',label+', '+trigger.textContent);
 };
 const choose=(index)=>{
  if(select.selectedIndex!==index){
   select.selectedIndex=index;
   select.dispatchEvent(new Event('input',{bubbles:true}));
   select.dispatchEvent(new Event('change',{bubbles:true}));
  }
  if(menu.matches(':popover-open'))menu.hidePopover();
  refresh();trigger.focus();
 };
 const open=()=>{
  const box=trigger.getBoundingClientRect();
  menu.style.setProperty('--select-left',Math.max(8,Math.min(box.left,innerWidth-228))+'px');
  menu.style.setProperty('--select-width',Math.min(innerWidth-16,Math.max(220,box.width))+'px');
  menu.style.setProperty('--select-top',Math.min(box.bottom+5,innerHeight-245)+'px');
  menu.replaceChildren(...[...select.options].map((option,index)=>{
   const item=document.createElement('button');
   item.type='button';item.setAttribute('role','option');item.setAttribute('aria-selected',String(option.selected));
   item.disabled=option.disabled||option.parentElement.disabled===true;
   item.textContent=option.label;item.onclick=()=>choose(index);
   return item;
  }));
  menu.showPopover();
  (menu.querySelector('[aria-selected="true"]:not(:disabled)')||menu.querySelector('button:not(:disabled)'))?.focus();
 };
 trigger.onclick=()=>menu.matches(':popover-open')?menu.hidePopover():open();
 trigger.onkeydown=event=>{if(!['ArrowDown','ArrowUp'].includes(event.key))return;event.preventDefault();open()};
 menu.addEventListener('toggle',()=>trigger.setAttribute('aria-expanded',String(menu.matches(':popover-open'))));
 menu.addEventListener('keydown',event=>{
  if(event.key==='Escape'){event.preventDefault();event.stopPropagation();menu.hidePopover();trigger.focus();return}
  const options=[...menu.querySelectorAll('button:not(:disabled)')],index=options.indexOf(document.activeElement);
  if(['ArrowDown','ArrowUp','Home','End'].includes(event.key)){
   event.preventDefault();
   const position={ArrowDown:index+1,ArrowUp:index-1,Home:0,End:options.length-1}[event.key];
   options[Math.max(0,Math.min(options.length-1,position))]?.focus();
  }else if(event.key.length===1&&event.key!==' '&&!event.metaKey&&!event.ctrlKey){
   const query=event.key.toLowerCase();
   [...options.slice(index+1),...options.slice(0,index+1)].find(option=>option.textContent.toLowerCase().startsWith(query))?.focus();
  }
 });
 select.addEventListener('change',refresh);
 new MutationObserver(refresh).observe(select,{childList:true,subtree:true,attributes:true,attributeFilter:['disabled','selected','label']});
 refresh();
}

function frameMediaControls(video){
 const bar=document.createElement('div');
 bar.className='frame-media-controls';
 bar.innerHTML='<button type="button">Play</button><input aria-label="Video position" type="range" min="0" max="1" step=".01" value="0"><output></output><button type="button">Mute</button><button type="button">Full screen</button>';
 video.after(bar);
 const [play,seek,clock,mute,full]=bar.children;
 const time=(seconds)=>Math.floor(seconds/60)+':'+String(Math.floor(seconds%60)).padStart(2,'0');
 const update=()=>{
  const duration=Number.isFinite(video.duration)?video.duration:0;
  seek.disabled=!duration;seek.max=duration||1;seek.value=video.currentTime;
  clock.textContent=time(video.currentTime)+' / '+time(duration);
  play.textContent=video.paused?'Play':'Pause';
  mute.textContent=video.muted?'Unmute':'Mute';
 };
 const toggle=()=>video.paused?video.play().catch(()=>{}):video.pause();
 play.onclick=toggle;video.addEventListener('click',toggle);
 seek.oninput=()=>{if(Number.isFinite(video.duration))video.currentTime=Number(seek.value)};
 mute.onclick=()=>video.muted=!video.muted;
 full.onclick=()=>{
  if(video.requestFullscreen)video.requestFullscreen().catch(()=>video.webkitEnterFullscreen?.());
  else video.webkitEnterFullscreen?.();
 };
 for(const event of ['loadedmetadata','emptied','timeupdate','play','pause','volumechange'])video.addEventListener(event,update);
 video.controls=false;update();
}
document.addEventListener('DOMContentLoaded',()=>{
 const enhanced=new WeakSet();
 const selector='select,video[controls]';
 const scan=root=>{
  for(const control of [...(root.matches?.(selector)?[root]:[]),...root.querySelectorAll(selector)]){
   if(enhanced.has(control))continue;
   enhanced.add(control);
   if(control.tagName==='SELECT')frameSelect(control);
   else frameMediaControls(control);
  }
 };
 new MutationObserver(records=>{
  for(const record of records)for(const node of record.addedNodes)if(node.nodeType===Node.ELEMENT_NODE&&node.isConnected)scan(node);
 }).observe(document.body,{childList:true,subtree:true});
 scan(document.body);
});
