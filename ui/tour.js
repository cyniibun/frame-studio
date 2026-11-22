/* First-launch guided tour. Shown once (the server keeps the flag in output/app-state.json);
   the Tutorial button in the sidebar replays it. Each step can open a page and spotlight one element. */
function tourSteps(config){
 const checks=(config.checks||[]).map(c=>`<li class="${c.ok?'ok':c.required?'missing':'optional'}"><span>${c.ok?'✓':c.required?'!':'–'}</span>${esc(c.name)}${c.ok?'':`<code>${esc(c.fix)}</code>`}</li>`).join('');
 const missing=(config.checks||[]).some(c=>c.required&&!c.ok);
 return [
  {title:'Welcome to Frame',body:'<p>Frame cuts long videos into short scene clips, then builds TikTok-style edits from your clips, songs and hook text. Everything runs on this Mac: no account, no uploads.</p><p>This tour takes about a minute. You can reopen it from <strong>Tutorial</strong> in the sidebar.</p>'},
  {title:'Check this Mac',body:`<p>${missing?'Clipping needs the items marked <strong>!</strong>. Run the commands in Terminal, then restart Frame.':'Everything Frame needs is installed.'}</p><ul class="tour-checks">${checks}</ul>`},
  {title:'Your library folder',body:`<p>Frame keeps your media in one folder:</p><p><code class="tour-path">${esc(config.library||'')}</code></p><p>Make a folder per look or niche inside it and start its name with <strong>!</strong>, for example <code>!gaming</code> or <code>!city nights</code>. Put source videos in it. Finished MP4s go to <code>Frame Exports</code> in the same library.</p><p class="tour-note">To use another folder or drive, set <code>"library"</code> in <code>frame.json</code>.</p>`},
  {view:'queue',target:'.queue-panel',title:'1 · Clip your videos',body:'<p>Choose a source folder and press <strong>Scan</strong>. Pick a clipping style (or let Frame suggest one per video), select the videos, then <strong>Start clipping</strong>.</p><p>Frame finds the cuts, transcribes speech and asks your local AI model to group shots into scenes. Clips are saved beside each original in a <code>clips</code> folder. Originals are never changed.</p>'},
  {view:'queue',target:'[data-view="queue"]',title:'Clipping queue',body:'<p>Long jobs keep running while you use the rest of the app. Watch the stage and elapsed time here. <strong>Stop queue</strong> keeps everything finished so far, and <strong>Resume queue</strong> carries on later.</p>'},
  {view:'library',target:'[data-view="library"]',title:'2 · Review in the clip library',body:'<p>Every clipped video appears here with its proposed scenes. Open one to preview scenes or see the full shot list.</p>'},
  {view:'bank',target:'[data-view="bank"]',title:'Clip banks',body:'<p>All exported clips, grouped by aesthetic. Filter, tag and gather them into collections. Drafts draw their footage from these banks.</p>'},
  {view:'audio',target:'[data-view="audio"]',title:'3 · Add your songs',body:'<p>Add audio files you have the rights to use. Frame measures the beat and can transcribe lyrics. Mark the section of each song you want under your edits.</p>'},
  {view:'create',target:'[data-view="create"]',title:'4 · Create videos',body:'<p>Make a draft from clips, a song section and a hook (the text at the top). Adjust the cuts, text, font and framing in the editor, then export an MP4.</p><p><strong>Batch</strong> makes many drafts at once and <strong>Recipes</strong> save a look you can reuse.</p>'},
  {view:'hooks',target:'[data-view="hooks"]',title:'Hooks',body:'<p>Your saved hook lines. Reuse them across drafts and batches.</p>'},
  {view:'schedule',target:'[data-view="schedule"]',title:'Schedule (optional)',body:config.tiktok_account?`<p>Plan posts for <strong>@${esc(config.tiktok_account)}</strong>. Nothing is sent to TikTok until you complete a dry run and turn on live scheduling.</p>`:'<p>Plan exports on a weekly calendar. Sending to TikTok Studio is off until you add your handle as <code>"tiktok_account"</code> in <code>frame.json</code>. You can also just post the exported MP4s yourself.</p>'},
  {target:'#tour-replay',title:'That’s it',body:'<p>Start with <strong>New batch</strong> to clip your first videos. Reopen this tour any time from <strong>Tutorial</strong>.</p>',done:true},
 ];
}
const tour={steps:[],index:0,root:null,onKey:null};
async function startTour(config){
 if(tour.root)return;
 tour.steps=tourSteps(config||frameConfig);tour.index=0;
 tour.root=document.createElement('div');tour.root.className='tour';
 tour.root.innerHTML='<div class="tour-spot" hidden></div><section class="tour-card" role="dialog" aria-modal="true" aria-labelledby="tour-title"><header><span class="tour-count"></span><button class="tour-skip" type="button">Skip tour</button></header><h2 id="tour-title"></h2><div class="tour-body"></div><footer><button class="tour-back" type="button">Back</button><span class="tour-dots"></span><button class="tour-next" type="button">Next</button></footer></section>';
 document.body.append(tour.root);
 tour.root.querySelector('.tour-skip').onclick=()=>endTour();
 tour.root.querySelector('.tour-back').onclick=()=>showTourStep(tour.index-1);
 tour.root.querySelector('.tour-next').onclick=()=>tour.index>=tour.steps.length-1?endTour():showTourStep(tour.index+1);
 tour.onKey=e=>{if(e.key==='Escape'){e.preventDefault();endTour()}else if(e.key==='ArrowRight')tour.root.querySelector('.tour-next').click();else if(e.key==='ArrowLeft'&&tour.index>0)showTourStep(tour.index-1)};
 tour.onResize=()=>placeTour();
 document.addEventListener('keydown',tour.onKey);window.addEventListener('resize',tour.onResize);
 showTourStep(0);
}
function showTourStep(index){
 const step=tour.steps[index];if(!step)return;tour.index=index;
 if(step.view&&typeof nav==='function'&&view!==step.view)nav(step.view);
 const card=tour.root.querySelector('.tour-card');
 card.querySelector('.tour-count').textContent=`${index+1} of ${tour.steps.length}`;
 card.querySelector('#tour-title').textContent=step.title;
 card.querySelector('.tour-body').innerHTML=step.body;
 card.querySelector('.tour-back').hidden=index===0;
 card.querySelector('.tour-next').textContent=index===tour.steps.length-1?'Finish':'Next';
 card.querySelector('.tour-dots').innerHTML=tour.steps.map((_,i)=>`<i class="${i===index?'on':''}"></i>`).join('');
 // Pages render asynchronously; place after they draw, and once more when slow pages settle.
 requestAnimationFrame(()=>placeTour());setTimeout(()=>tour.root&&placeTour(),350);
 card.querySelector('.tour-next').focus({preventScroll:true});
}
function placeTour(){
 const step=tour.steps[tour.index],spot=tour.root.querySelector('.tour-spot'),card=tour.root.querySelector('.tour-card');
 const target=step.target&&document.querySelector(step.target);
 const box=target&&target.getBoundingClientRect();
 if(!box||!box.width){spot.hidden=true;tour.root.classList.add('tour-dim');card.style.left='50%';card.style.top='50%';card.style.transform='translate(-50%,-50%)';return}
 tour.root.classList.remove('tour-dim');spot.hidden=false;
 const pad=6;Object.assign(spot.style,{left:box.left-pad+'px',top:box.top-pad+'px',width:box.width+pad*2+'px',height:box.height+pad*2+'px'});
 card.style.transform='none';
 const w=card.offsetWidth,h=card.offsetHeight,gap=16,vw=innerWidth,vh=innerHeight;
 let left=box.right+gap+pad,top=box.top;
 if(left+w>vw-gap){left=Math.min(Math.max(gap,box.left),vw-w-gap);top=box.bottom+gap+pad;if(top+h>vh-gap)top=box.top-h-gap-pad}
 card.style.left=Math.max(gap,left)+'px';card.style.top=Math.min(Math.max(gap,top),vh-h-gap)+'px';
}
async function endTour(){
 if(!tour.root)return;
 document.removeEventListener('keydown',tour.onKey);window.removeEventListener('resize',tour.onResize);
 tour.root.remove();tour.root=null;
 frameConfig.tour_completed=true;
 try{await api('tour',{completed:true})}catch(e){toast('Could not save the tour setting: '+e.message)}
}
