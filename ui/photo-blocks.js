/* Photo blocks (flash/stack): live preview painting and timeline display. Numbers match photo_moments.py. */
const photoBlockImages=new Map();
function photoStackScale(k){return k?Math.max(.4,1-.15*k):1}
function photoBlockLayers(block,frame){
 const index=Math.floor(Math.max(0,frame)/block.step);
 if(block.type==='flash')return [{photo:block.photos[index%block.photos.length],scale:1,layer:0,cover:true}];
 return block.photos.slice(0,Math.min(block.photos.length-1,index)+1).map((photo,k)=>({photo,scale:photoStackScale(k),layer:k,cover:k===0}));
}
function paintPhotoBlock(context,block,frame,images,width,height){
 const finish=block.type==='stack'?block.finish||'flat':'flat',edge=block.finish_color==='black'?'#000':'#fff';
 for(const layer of photoBlockLayers(block,frame)){
  const image=images.get(layer.photo),ready=Boolean(image&&image.complete&&image.naturalWidth);
  const natural=ready?[image.naturalWidth,image.naturalHeight]:[9,16];
  const fit=layer.cover?Math.max(width/natural[0],height/natural[1]):Math.min(width*layer.scale/natural[0],height*layer.scale/natural[1]);
  const w=natural[0]*fit,h=natural[1]*fit,x=(width-w)/2,y=(height-h)/2;
  context.save();
  if(!layer.cover&&finish==='border'){const b=Math.round(.015*width);context.fillStyle=edge;context.fillRect(x-b,y-b,w+2*b,h+2*b)}
  if(!layer.cover&&finish==='shadow'){context.shadowColor='rgba(0,0,0,.55)';context.shadowBlur=.04*width;context.shadowOffsetX=context.shadowOffsetY=.01*width}
  if(ready)context.drawImage(image,x,y,w,h);
  else{context.fillStyle='#222';context.fillRect(Math.max(0,x),Math.max(0,y),Math.min(width,w),Math.min(height,h))}
  context.restore();
 }
}
function preloadPhotoBlocks(sequence,index){
 const next=sequence.slice(index+1).find(item=>item.type);
 for(const block of [sequence[index],next])for(const id of block?.photos||[]){
  if(photoBlockImages.has(id))continue;
  const image=new Image();image.decoding='async';
  image.onload=()=>{if(typeof assemblyPlaybackUpdate==='function')assemblyPlaybackUpdate()};
  image.src=`photo/${encodeURIComponent(id)}/preview`;photoBlockImages.set(id,image);
 }
}
// Photo blocks sit in the same reframe box as clips (export: assembly.photo_box).
function photoBlockBox(reframe,width,height){
 const ratio=assemblyReframe(reframe).ratio;
 const w=ratio?Math.min(width,height*ratio[0]/ratio[1]):width,h=ratio?Math.min(height,width*ratio[1]/ratio[0]):height;
 return {x:(width-w)/2,y:(height-h)/2,w,h};
}
function assemblyPaintPhotoSurface(block,frame,bars,reframe){
 const canvas=$('#assembly-frame-surface'),video=$('#assembly-video');
 if(!canvas)return;
 canvas.hidden=false;if(video)video.style.visibility='hidden';
 const width=360,height=640;
 if(canvas.width!==width||canvas.height!==height){canvas.width=width;canvas.height=height}
 const context=canvas.getContext('2d');
 context.fillStyle='#000';context.fillRect(0,0,width,height);
 const box=photoBlockBox(reframe,width,height);
 context.save();context.beginPath();context.rect(box.x,box.y,box.w,box.h);context.clip();context.translate(box.x,box.y);
 paintPhotoBlock(context,block,frame,photoBlockImages,box.w,box.h);
 context.restore();
 if(bars){const size=Math.round(height*bars/100);context.fillStyle='#000';context.fillRect(0,0,width,size);context.fillRect(0,height-size,width,size)}
}
function photoBlockLabel(block){return block.type==='flash'?'Flash':'Stack'}
function photoBlockStripItem(block,index,count,selected){
 const label=photoBlockLabel(block),seconds=(block.frames/30).toFixed(2),thumbs=block.photos.slice(0,4);
 return `<div class="assembly-cut-wrap" style="flex-basis:${block.frames/30*assemblyScale}px"><button class="assembly-cut photo-block ${selected?'active':''}" data-cut="${index}" data-photo-block="${block.type}" draggable="true" style="width:100%" aria-label="${label} ${index+1}: ${block.photos.length} photos, ${seconds} seconds. Click to select; drag to move." aria-pressed="${selected}"><div class="photo-block-thumbs">${thumbs.map(id=>`<img loading="lazy" src="photo/${esc(id)}/thumb" alt="">`).join('')}</div><strong>${seconds}s · ${label}</strong><span>${block.photos.length} photos</span></button><div class="assembly-cut-actions"><button data-quick-reroll="${index}" title="Reroll photos" aria-label="Reroll photos in block ${index+1}">${icon('refresh')}</button><button data-quick-remove="${index}" title="Remove block; fill with neighboring footage" aria-label="Remove block ${index+1}">${icon('close')}</button></div>${index<count-1?'<button type="button" class="assembly-edge" data-clip-edge="'+index+'" aria-label="Adjust edge between blocks '+(index+1)+' and '+(index+2)+'" title="Drag to trim this block · Arrow keys move one frame"><span></span></button>':''}</div>`;
}
const PHOTO_EDIT_NOTE='Photo blocks can be moved, trimmed, rerolled or converted.';
function photoBlockFinish(block,finish,color){return {...block,finish,finish_color:color}}
function applyFinishToAllStacks(sequence,finish,color){return sequence.map(item=>item.type==='stack'?photoBlockFinish(item,finish,color):item)}
function photoConvertButtons(current,hasPhotos){
 if(!hasPhotos)return '';
 const options=[['clip','Clip'],['flash','Flash'],['stack','Stack']].filter(([type])=>type!==current);
 return `<fieldset class="photo-convert"><legend>Convert to</legend><div role="group" aria-label="Convert block">${options.map(([type,label])=>`<button type="button" class="secondary" data-photo-convert="${type}">${label}</button>`).join('')}</div></fieldset>`;
}
function photoBlockPanel(block,index,count,open){
 const label=photoBlockLabel(block),stack=block.type==='stack',finish=block.finish||'flat',color=block.finish_color||'white';
 const finishes=stack?`<fieldset class="photo-finish"><legend>Stack finish</legend><div role="group" aria-label="Stack finish">${[['flat','Flat'],['border','Border'],['shadow','Shadow']].map(([value,text])=>`<button type="button" class="secondary" data-photo-finish="${value}" aria-pressed="${finish===value}">${text}</button>`).join('')}</div>${finish==='border'?`<div role="group" aria-label="Border colour">${[['white','White'],['black','Black']].map(([value,text])=>`<button type="button" class="secondary" data-photo-color="${value}" aria-pressed="${color===value}">${text}</button>`).join('')}</div>`:`<div hidden>${['white','black'].map(value=>`<button type="button" data-photo-color="${value}"></button>`).join('')}</div>`}<button type="button" class="text-button" id="assembly-finish-all">Apply to all stacks</button></fieldset>`:'';
 return `<details class="assembly-cut-tools" ${open?'open':''}><summary>Selected ${label.toLowerCase()} · ${block.photos.length} photos</summary><div class="assembly-cut-editor photo-block-editor"><label>Length · seconds<input id="assembly-cut-length" type="number" step="0.033333" min="${(block.step/30).toFixed(6)}" value="${(block.frames/30).toFixed(3)}"></label>${finishes}${photoConvertButtons(block.type,true)}<div class="assembly-toolbar"><button class="secondary" id="assembly-photo-reroll">Reroll photos</button><button class="secondary" id="assembly-earlier" ${index?'':'disabled'}>Move earlier</button><button class="secondary" id="assembly-later" ${index<count-1?'':'disabled'}>Move later</button><button class="text-button" id="assembly-remove">Remove block</button></div></div></details>`;
}
function bindPhotoBlockControls(d,index){
 const block=d.sequence[index];
 document.querySelectorAll('[data-photo-convert]').forEach(button=>button.onclick=()=>assemblyMutation('convert',{index,to:button.dataset.photoConvert}));
 const reroll=$('#assembly-photo-reroll');if(reroll)reroll.onclick=()=>assemblyMutation('reroll',{indices:[index]});
 if(block?.type!=='stack')return;
 const apply=(finish,color)=>{assemblyChange(draft=>draft.sequence[index]=photoBlockFinish(draft.sequence[index],finish,color));renderAssemblyEditor()};
 document.querySelectorAll('[data-photo-finish]').forEach(button=>button.onclick=()=>apply(button.dataset.photoFinish,block.finish_color||'white'));
 document.querySelectorAll('[data-photo-color]').forEach(button=>button.onclick=()=>apply('border',button.dataset.photoColor));
 const all=$('#assembly-finish-all');
 if(all)all.onclick=()=>{assemblyChange(draft=>draft.sequence=applyFinishToAllStacks(draft.sequence,block.finish||'flat',block.finish_color||'white'));renderAssemblyEditor();toast('Finish applied to every stack in this draft.')};
}
