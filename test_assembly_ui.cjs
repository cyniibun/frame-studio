const fs=require('fs'),vm=require('vm'),assert=require('assert');
const source=fs.readFileSync('ui/assembly.js','utf8');
const scheduled=[];
const sandbox={console,setTimeout,clearTimeout,setInterval:(callback,delay)=>{scheduled.push({callback,delay});return 0},document:{},Date,structuredClone};
vm.createContext(sandbox);vm.runInContext(source,sandbox);
assert(scheduled.some(item=>item.callback===sandbox.pollAssembly&&item.delay<=2000),'render completion must be polled automatically');
const result=vm.runInContext(`assemblyReflow([{clip_id:'a',in:0,frames:30},{clip_id:'b',in:0,frames:60}])`,sandbox);
assert.equal(result[1].at,30);
assert.equal(vm.runInContext(`assemblyCoverage({frames:90,sequence:[{frames:30},{frames:60}]})`,sandbox),true);
assert.equal(vm.runInContext(`assemblyCoverage({frames:100,sequence:[{frames:30},{frames:60}]})`,sandbox),false);
assert(source.includes('assemblyVersion!==version'));
assert(!source.includes('Build preview'));
console.log('Assembly editor coverage, reflow and save protections passed');
{
 // Drafts sort by creation (edit time on request) and sit under one heading per day.
 sandbox.esc=v=>String(v);sandbox.bankDayLabel=t=>t?'day '+new Date(t*1000).toDateString():'Date unknown';
 const day=86400,base=Date.UTC(2026,11,4,12)/1000;
 vm.runInContext(`drafts=[{id:'a',created:${base-day},updated:${base+60}},{id:'b',created:${base}},{id:'c'},{id:'d',created:${base},updated:${base-2*day}}]`,sandbox);
 const ids=sort=>vm.runInContext(`assemblyDraftSort='${sort}';sortAssemblyDrafts(drafts).map(d=>d.id).join('')`,sandbox);
 assert.equal(ids('newest'),'bdac');assert.equal(ids('oldest'),'abdc');assert.equal(ids('edited'),'adbc');
 const html=vm.runInContext(`assemblyDraftSort='newest';assemblyDraftSections(sortAssemblyDrafts(drafts),d=>'<i>'+d.id+'</i>')`,sandbox);
 assert.equal((html.match(/data-day-section=/g)||[]).length,3,'two dated days plus undated');
 assert(html.includes('2 drafts')&&html.includes('data-select-day="0"'));
 console.log('Draft day sections and sorting passed');
}
{
 // Mirror: saved with undo history, flips only the picture layers in the live preview.
 assert(vm.runInContext(`'mirror' in assemblyFields({mirror:true,title:'x'})`,sandbox),'undo snapshots must include mirror');
 const css=fs.readFileSync('ui/assembly.css','utf8');
 const rule=css.match(/\.assembly-canvas\[data-mirrored=true\][^{]*\{transform:scaleX\(-1\)\}/);
 assert(rule,'mirrored preview flips with a CSS transform');
 assert(rule[0].includes('#assembly-video')&&rule[0].includes('#assembly-frame-surface'),'video and painted surface flip');
 assert(!/live|text|hook|lyric/.test(rule[0]),'hook and lyric layers are never flipped');
 const page={console,setTimeout:()=>0,clearTimeout,setInterval:()=>0,document:{querySelector:()=>null,querySelectorAll:()=>[]},Date,structuredClone};
 vm.createContext(page);vm.runInContext(source,page);
 const stage={dataset:{}},el=()=>({style:{},dataset:{},closest:sel=>sel==='.assembly-canvas'?stage:null,pause(){},play:()=>Promise.resolve(),paused:true,readyState:0,getAttribute:()=>null});
 const nodes={'#assembly-video':el(),'#assembly-live-audio':el(),'#assembly-live-hook':el(),'#assembly-live-lyrics':el(),'#assembly-preview-state':el()};
 page.$=sel=>nodes[sel]||null;
 vm.runInContext(`assemblyLiveTime=()=>0;assemblyPaintText=()=>{};assemblyPaintFrameSurface=()=>{};
  assemblyDraft={id:'m',frames:30,mirror:true,sequence:[{clip_id:'a',in:0,frames:30,at:0}],hook:'',hook_end:1,hook_size:60,hook_position:'middle',lyrics:false,lyric_size:46,lyric_position:'lower',reframe:'original',fit:'fit',transition:'cut',audio:{section:{start:0},words:[]}};
  assemblyPlaybackUpdate()`,page);
 assert.equal(stage.dataset.mirrored,'true','a mirrored draft flips the live preview');
 vm.runInContext('assemblyDraft.mirror=false;assemblyPlaybackUpdate()',page);
 assert.equal(stage.dataset.mirrored,'false');
 vm.runInContext('delete assemblyDraft.mirror;assemblyPlaybackUpdate()',page);
 assert.equal(stage.dataset.mirrored,'false','existing drafts without the setting stay unflipped');
 console.log('Assembly mirror preview passed');
}
{
 // Solarize: saved with undo, previewed on the picture layers only, with the export's curve.
 assert(vm.runInContext(`'solarize' in assemblyFields({solarize:'solar',title:'x'})`,sandbox),'undo snapshots must include solarize');
 const css=fs.readFileSync('ui/assembly.css','utf8');
 for(const mode of ['solar','solar_bw','negative','negative_bw']){
  const rule=css.match(new RegExp(`\\.assembly-canvas\\[data-solarize=${mode}\\][^{]*\\{filter:[^}]*\\}`));
  assert(rule,`${mode} has a preview filter`);
  assert(rule[0].includes('#assembly-video')&&rule[0].includes('#assembly-frame-surface'),`${mode} filters the footage layers`);
  assert(!/live|text|hook|lyric/.test(rule[0].split('{')[0]),'hook and lyric layers are never solarized');
  assert.equal(/grayscale\(1\)/.test(rule[0]),mode.endsWith('_bw'),`${mode} colour handling`);
 }
 const html=fs.readFileSync('ui/index.html','utf8');
 const table=html.match(/<filter id="frame-solar"[\s\S]*?tableValues="([^"]+)"/);
 assert(table&&/color-interpolation-filters="sRGB"/.test(html),'solar preview table works in sRGB');
 const values=table[1].trim().split(/\s+/).map(Number),solar=x=>{const t=Math.min(1,Math.max(0,(x-.35)/.3));return x+(1-2*x)*t*t*(3-2*t)};
 assert(values.length>=33);
 values.forEach((v,i)=>assert(Math.abs(v-solar(i/(values.length-1)))<.002,'table follows the export curve'));
 const page={console,setTimeout:()=>0,clearTimeout,setInterval:()=>0,document:{querySelector:()=>null,querySelectorAll:()=>[]},Date,structuredClone};
 vm.createContext(page);vm.runInContext(source,page);
 const stage={dataset:{}},el=()=>({style:{},dataset:{},closest:sel=>sel==='.assembly-canvas'?stage:null,pause(){},play:()=>Promise.resolve(),paused:true,readyState:0,getAttribute:()=>null});
 const nodes={'#assembly-video':el(),'#assembly-live-audio':el(),'#assembly-live-hook':el(),'#assembly-live-lyrics':el(),'#assembly-preview-state':el()};
 page.$=sel=>nodes[sel]||null;
 vm.runInContext(`assemblyLiveTime=()=>0;assemblyPaintText=()=>{};assemblyPaintFrameSurface=()=>{};
  assemblyDraft={id:'s',frames:30,solarize:'negative_bw',sequence:[{clip_id:'a',in:0,frames:30,at:0}],hook:'',hook_end:1,hook_size:60,hook_position:'middle',lyrics:false,lyric_size:46,lyric_position:'lower',reframe:'original',fit:'fit',transition:'cut',audio:{section:{start:0},words:[]}};
  assemblyPlaybackUpdate()`,page);
 assert.equal(stage.dataset.solarize,'negative_bw');
 vm.runInContext('delete assemblyDraft.solarize;assemblyPlaybackUpdate()',page);
 assert.equal(stage.dataset.solarize,'off','existing drafts stay unsolarized');
 console.log('Assembly solarize preview passed');
}
(async()=>{
 const sandbox2={console,setTimeout:()=>0,clearTimeout,setInterval:()=>0,document:{querySelector:()=>null,querySelectorAll:()=>[]},Date,structuredClone};
 vm.createContext(sandbox2);vm.runInContext(source,sandbox2);
 vm.runInContext(`var pendingPoll;$=()=>null;api=(path)=>path==='assembly'?Promise.resolve([]):new Promise(resolve=>pendingPoll=resolve);view='library';assemblyDraft={id:'old'};var pollPromise=pollAssembly();`,sandbox2);
 await new Promise(setImmediate);
 vm.runInContext("assemblyDraft={id:'new'};pendingPoll({id:'old',preview:{url:'wrong-preview'},job:{phase:'complete'}});",sandbox2);
 await vm.runInContext('pollPromise',sandbox2);
 assert.equal(vm.runInContext('assemblyDraft.preview',sandbox2),undefined,'a late poll must not attach old media to another draft');
 vm.runInContext(`assemblyDirty=true;assemblyConflict=true;assemblySetup=false;nav=()=>{};$=()=>null;toast=()=>{};`,sandbox2);
 await vm.runInContext('startAssembly()',sandbox2);
 assert.equal(vm.runInContext('assemblySetup',sandbox2),false,'a new draft must preserve unsaved/conflicted edits');
 vm.runInContext(`assemblyState=()=>{};assemblyStale=()=>{};assemblyNotice=(message)=>assemblyError=message;assemblyDraft={id:'save',revision:1,title:'first',sequence:[{clip_id:'a',in:0,frames:30}],format:'portrait',fit:'fit',hook:'',hook_size:52,hook_position:'upper',hook_end:1,lyrics:false};assemblyDirty=true;assemblyConflict=false;assemblyError='';assemblyVersion=1;var saves=[];api=(path,data)=>new Promise(resolve=>saves.push({resolve,data}));var savingPromise=assemblySave();assemblyDraft.title='newer';assemblyVersion++;saves[0].resolve({revision:2});`,sandbox2);
 await new Promise(setImmediate);
 assert.equal(vm.runInContext('assemblyDraft.title',sandbox2),'newer');
 assert.equal(vm.runInContext('saves[1].data.revision',sandbox2),2);
 assert.equal(vm.runInContext('saves[1].data.changes.title',sandbox2),'newer');
 vm.runInContext('saves[1].resolve({revision:3})',sandbox2);await new Promise(setImmediate);
 assert.equal(vm.runInContext('assemblyDirty',sandbox2),false);
 console.log('Late polls and conflicted draft navigation protected');
})().catch(error=>{console.error(error);process.exitCode=1});
assert(source.includes('assemblyJobs'),'render progress should remain discoverable after leaving the draft');

assert(source.includes("api('assembly/reveal'"),'native exports must reveal the saved file instead of navigating away');
vm.runInContext(`assemblyHooks=[{id:'old',status:'untested adaptation',observed:'2026-11-13',text:'old',visual_tags:['manager reaction']},{id:'new',status:'untested adaptation',observed:'2026-11-14',text:'new',visual_tags:['DJ footage']},{id:'reference',status:'source reference',observed:'2026-11-14',text:'exact source'}];assemblyClips=[{id:'clip',source_name:'DJ footage',title:'Booth'}]`,sandbox);
assert.equal(vm.runInContext(`assemblySuggestedHook(['clip']).id`,sandbox),'new');
assert(source.includes('openAssemblyPicker'),'timeline clips need a visual cross-bank picker');
assert(source.includes('assemblySelections'),'timeline must support selected-cut reroll');
vm.runInContext(`var editDraft={frames:90,assets:[{id:'a',duration:4},{id:'b',duration:4}],sequence:[{clip_id:'a',in:0,frames:30,at:0},{clip_id:'b',in:0,frames:60,at:30}]};assemblyResizeCut(editDraft,0,45)`,sandbox);
assert.equal(vm.runInContext('editDraft.sequence[1].frames',sandbox),45);
vm.runInContext('assemblyRemoveCut(editDraft,0)',sandbox);
assert.equal(vm.runInContext('editDraft.sequence[0].frames',sandbox),90);
vm.runInContext(`var mixed=assemblyPoolIDs([{id:'a',source_id:'tate1'},{id:'b',source_id:'tate2'},{id:'c',source_id:'dj'}],[{id:'favorites',clips:['a','missing']}],new Set(['bank:tate1','bank:tate2','collection:favorites']))`,sandbox);
assert.deepEqual(JSON.parse(vm.runInContext('JSON.stringify(mixed)',sandbox)),['a','b']);
assert(!source.includes('Math.min(15,song.duration)'),'song section must not receive an arbitrary 15s end');
assert.equal(vm.runInContext(`assemblyCollectionMatches({name:'Crime 101 — review cuts',clips:['movie']},[{id:'movie',source_id:'crime',source_name:'Crime 101'}],new Set(['tate']), '')`,sandbox),false);
assert.equal(vm.runInContext(`assemblyCollectionMatches({name:'Crime 101 — review cuts',clips:['movie']},[{id:'movie',source_id:'crime',source_name:'Crime 101'}],new Set(['crime']), '')`,sandbox),true);
assert.equal(vm.runInContext('assemblyLiveCut([{at:0,frames:30,id:"a"},{at:30,frames:30,id:"b"}],1).id',sandbox),'b');

vm.runInContext(`folderCategories=(_,category)=>[category]; var groups=assemblyAesthetics(
 [{id:'a',aesthetic:'Sports',cover_clip:'cover'},{id:'b',aesthetic:'Sports'},{id:'c'}],
 [{id:'uncut',category:'DJ footage'},{id:'second',category:'Sports'}]);`,sandbox);
assert.equal(vm.runInContext("groups.get('Sports').drafts.length",sandbox),2);
assert.equal(vm.runInContext("groups.get('Sports').cover",sandbox),'cover');
assert.equal(vm.runInContext("groups.get('DJ footage').drafts.length",sandbox),0);
assert.equal(vm.runInContext("groups.get('Uncategorized').drafts[0].id",sandbox),'c');

vm.runInContext(`var mixed={frames:90,assets:[{id:'a',duration:7}],sequence:[{clip_id:'a',in:1,at:0,frames:90}]};
mixed.sequence[0]=assemblyCutWithSpeed(mixed,0,2);`,sandbox);
assert.equal(vm.runInContext('assemblySourceSpan(mixed.sequence[0])',sandbox),6);
assert.equal(vm.runInContext('assemblySourceTime(mixed.sequence[0],1)',sandbox),3);
assert.equal(vm.runInContext('assemblySplitAt(mixed,1)',sandbox),1);
assert.equal(vm.runInContext('mixed.sequence[1].in',sandbox),3);
assert.equal(vm.runInContext('mixed.sequence[1].speed',sandbox),2);
assert.throws(()=>vm.runInContext("assemblyCutWithSpeed({assets:[{id:'a',duration:5}],sequence:[{clip_id:'a',in:0,frames:90}]},0,2)",sandbox),/Only 5.000s remains/);

const edits=vm.runInContext(`(()=>{
 const d={assets:[{id:'a',duration:4},{id:'b',duration:4}],
  sequence:assemblyReflow([{clip_id:'a',in:0,frames:30,speed:2},{clip_id:'b',in:1,frames:30}])};
 const delta=assemblyEdgeDelta(d,0,120);
 assemblyRollEdge(d,0,delta);
 d.sequence=assemblyReflow(d.sequence);
 const roll=d.sequence.map(c=>[c.frames,c.in,c.at]);
 const split=assemblySplitAt(d,1);
 assemblyCombineCuts(d,[split,split-1]);
 let rejected=false;
 try{assemblyCombineCuts(d,[0,1])}catch{rejected=true}
 return JSON.stringify({delta,roll,sequence:d.sequence.map(c=>[c.frames,c.in,c.at]),rejected});
})()`,sandbox);
assert.deepEqual(JSON.parse(edits),{delta:29,roll:[[59,0,0],[1,1+29/30,59]],sequence:[[59,0,0],[1,1+29/30,59]],rejected:true});

const leftTrim=vm.runInContext(`(()=>{
 const results=[];
 for(const speed of [1,2]){
  const d={assets:[{id:'a',duration:10},{id:'b',duration:10}],
   sequence:assemblyReflow([{clip_id:'a',in:0,frames:90},{clip_id:'b',in:0,frames:60,speed}])};
  const delta=assemblyEdgeDelta(d,0,-30);
  assemblyRollEdge(d,0,delta);d.sequence=assemblyReflow(d.sequence);
  if(d.sequence.some(c=>!assemblyCutFits(d,c)))throw Error('trim exceeded footage');
  results.push([delta,d.sequence[0].frames,d.sequence[1].frames,d.sequence[1].in,d.sequence[1].at]);
 }
 const full={assets:[{id:'a',duration:10},{id:'b',duration:2}],sequence:[{clip_id:'a',in:0,frames:90},{clip_id:'b',in:0,frames:60}]};
 results.push(assemblyEdgeDelta(full,0,-30));
 return JSON.stringify(results);
})()`,sandbox);
assert.deepEqual(JSON.parse(leftTrim),[[-30,60,90,0,60],[-30,60,90,0,60],0]);

const midpoint=vm.runInContext(`JSON.stringify(assemblyBreakCuts({sequence:[
 {clip_id:'a',in:1,frames:5,speed:2},{clip_id:'b',in:0,frames:1},
 {clip_id:'c',in:0,frames:6},{clip_id:'d',in:0,frames:12}
],assets:[{id:'e',duration:.2},{id:'f',duration:.11}]},[2,1,0]))`,sandbox);
const broken=JSON.parse(midpoint);
assert.deepEqual(broken.sequence.map(c=>c.frames),[2,3,1,3,3,12]);
assert.deepEqual(broken.sequence.map(c=>c.clip_id),['a','e','b','c','f','d']);
assert.equal(broken.sequence[1].in,0);
assert.equal(broken.sequence[1].speed,2);
assert.deepEqual(broken.selected,[0,1,3,4]);
assert.equal(broken.skipped,1);
assert.throws(()=>vm.runInContext("assemblyBreakCuts({sequence:[{frames:1}],assets:[]},[0])",sandbox),/at least two frames/);

(async()=>{
 const fast={console,setTimeout,clearTimeout,setInterval:()=>0,document:{},Date,structuredClone};
 vm.createContext(fast);vm.runInContext(source,fast);
 vm.runInContext(`
  $=()=>null;main={innerHTML:''};view='create';var shown=0,bankResolve,calls=[];
  renderAssembly=()=>shown++;
  api=route=>{calls.push(route);return route==='assembly/banks'
   ?new Promise(resolve=>bankResolve=resolve):Promise.resolve([{id:'draft'}])};
  loadAssemblyOverview();
 `,fast);
 await new Promise(setImmediate);
 assert.equal(vm.runInContext('shown',fast),1,'drafts should render while clip banks are still pending');
 assert.deepEqual(JSON.parse(vm.runInContext('JSON.stringify(calls)',fast)),['assembly/banks','assembly']);
 vm.runInContext("bankResolve([{clip_count:9067}]);",fast);
 await new Promise(setImmediate);
 assert.equal(vm.runInContext('shown',fast),2);
})().catch(error=>{console.error(error);process.exitCode=1});

vm.runInContext(`assemblyPrefill={hook:'Chosen hook',clips:['clip'],song_id:'old',section_id:'chorus',start:4,end:12,aesthetic:'House'};assemblyResetSongPrefill()`,sandbox);
assert.deepEqual(JSON.parse(vm.runInContext('JSON.stringify(assemblyPrefill)',sandbox)),{hook:'Chosen hook',clips:['clip'],aesthetic:'House'});

// An ancestor transform isolates the difference blend from the footage.
const overlayCSS=require('fs').readFileSync('ui/assembly.css','utf8');
const positionRules=[...overlayCSS.matchAll(/([^{}]+)\{([^}]*)\}/g)]
 .filter(([,selector])=>/\.assembly-live-text\[data-position=(upper|middle|lower)\](?=\s*(?:,|$))/.test(selector));
assert(positionRules.length>=3);
for(const [,selector,declarations] of positionRules){
 assert(!/transform\s*:\s*(?!none\s*(?:;|$))[^;]+/.test(declarations),selector.trim()+' isolates the Invert effect');
}
// Any property that makes the hook or lyric layer its own stacking context (a z-index on a
// positioned box, isolation, filter, opacity, will-change) leaves the difference blend nothing to invert.
const overlayLayerRules=[...overlayCSS.matchAll(/([^{}]+)\{([^}]*)\}/g)]
 .filter(([,selector])=>selector.split(',').some(part=>/^(#assembly-live-(hook|lyrics)|\.assembly-live-text)([:\[][^\s]*)?$/.test(part.trim())));
assert(overlayLayerRules.length>=3);
for(const [,selector,declarations] of overlayLayerRules){
 for(const pattern of [/z-index\s*:\s*(?!auto\s*(?:;|$))[^;]+/,/isolation\s*:\s*isolate/,/(^|;)\s*filter\s*:\s*(?!none\s*(?:;|$))[^;]+/,/(^|;)\s*opacity\s*:/,/will-change\s*:/,/(^|;)\s*transform\s*:\s*(?!none\s*(?:;|$))[^;]+/])
  assert(!pattern.test(declarations),selector.trim()+' isolates the Invert effect ('+(declarations.match(pattern)||[''])[0].replace(/^;/,'').trim()+')');
}
// The hook stays above the lyrics by document order instead of a z-index.
assert(/id="assembly-live-lyrics"[^>]*><\/div><div id="assembly-live-hook"/.test(source),'the hook must follow the lyrics so it paints on top without a z-index');

// A painted frame replaces the native video layer rather than merely covering it.
{
 const canvas={hidden:true,width:360,height:640,getContext:()=>({save(){},restore(){},fillRect(){},beginPath(){},rect(){},clip(){},drawImage(){}})};
 const video={readyState:2,videoWidth:360,videoHeight:640,style:{objectFit:'cover'}};
 sandbox.$=()=>canvas;
 sandbox.testVideo=video;
 vm.runInContext('assemblyPaintFrameSurface(testVideo,null,false,0,null,0,26)',sandbox);
 assert.equal(video.style.visibility,'hidden');
 assert.equal(canvas.hidden,false);
 vm.runInContext('assemblyPaintFrameSurface(testVideo,null,false)',sandbox);
 assert.equal(video.style.visibility,'visible');
 assert.equal(canvas.hidden,true);
}
