const fs=require('fs'),vm=require('vm'),assert=require('assert');
const app=fs.readFileSync('ui/app.js','utf8');
const helpers=app.split('\n').filter(line=>/^const (esc|clean)=/.test(line)).join('\n');
const sandbox={console,Date,structuredClone,setTimeout,clearTimeout,setInterval:()=>0,document:{querySelectorAll:()=>[]},icon:name=>`<i data-icon="${name}"></i>`,Image:class{}};
vm.createContext(sandbox);
vm.runInContext(helpers+'\n'+fs.readFileSync('ui/photo-blocks.js','utf8')+'\n'+fs.readFileSync('ui/assembly.js','utf8'),sandbox);
const run=code=>vm.runInContext(code,sandbox);
const near=(a,b)=>assert(Math.abs(a-b)<1e-9,`${a} != ${b}`);

// Stack layers appear every step and shrink by 15% down to 40%.
sandbox.stack={type:'stack',photos:['a','b','c','d','e','f','g'],frames:60,step:7,finish:'flat',finish_color:'white'};
for(const [frame,count] of [[0,1],[6,1],[7,2],[20,3],[59,7]])assert.equal(run(`photoBlockLayers(stack,${frame})`).length,count,`frame ${frame}`);
const scales=Array.from(run('photoBlockLayers(stack,59)'),l=>l.scale);
[1,.85,.7,.55,.4,.4,.4].forEach((s,i)=>near(scales[i],s));
assert.equal(run('photoBlockLayers(stack,20)[0].cover'),true);
assert.equal(run('photoBlockLayers(stack,20)[2].layer'),2);

// Flash shows one full-frame photo, looping every step.
sandbox.flash={type:'flash',photos:['a','b','c'],frames:30,step:3};
assert.deepEqual(Array.from(run('photoBlockLayers(flash,7)'),l=>l.photo),['c']);
assert.deepEqual(Array.from(run('photoBlockLayers(flash,9)'),l=>l.photo),['a']);
assert.equal(run('photoBlockLayers(flash,9)[0].cover'),true);

// Painting never throws when images are missing or still loading; placeholders are drawn.
const calls=[];sandbox.ctx={save(){},restore(){},fillRect:(...a)=>calls.push(['fillRect',...a]),drawImage:(...a)=>calls.push(['drawImage',...a]),set fillStyle(v){calls.push(['fillStyle',v])}};
run('paintPhotoBlock(ctx,stack,20,new Map(),360,640)');
assert(calls.some(c=>c[0]==='fillStyle'&&c[1]==='#222'),'placeholder colour');
assert(!calls.some(c=>c[0]==='drawImage'),'nothing drawn without images');
calls.length=0;
sandbox.loaded=new Map([['a',{complete:true,naturalWidth:1080,naturalHeight:1920}],['b',{complete:true,naturalWidth:1080,naturalHeight:1920}]]);
run("paintPhotoBlock(ctx,{...stack,finish:'border',finish_color:'black'},8,loaded,360,640)");
const draws=calls.filter(c=>c[0]==='drawImage');
assert.equal(draws.length,2);
near(draws[1][4],306);near(draws[1][5],544);near(draws[1][2],27);near(draws[1][3],48);                  // 0.85 box for a 9:16 photo at 360×640
assert(calls.some(c=>c[0]==='fillStyle'&&c[1]==='#000'),'black border painted');

// Timeline renders photo blocks as normal strip items with thumbnails and a label.
run("assemblyScale=40;assemblySelections=new Set([1])");
const strip=run(`assemblyTimeline({frames:90,hook:'',lyrics:false,audio:{words:[]},assets:[{id:'c1',title:'Clip one',duration:5}],
 sequence:[{clip_id:'c1',in:0,frames:30,at:0},{...flash,at:30},{...stack,frames:30,at:60}]})`);
assert(strip.includes('data-cut="1"')&&strip.includes('data-cut="2"'),'photo blocks are selectable strip items');
assert(strip.includes('photo/a/thumb')&&strip.includes('Flash')&&strip.includes('Stack'));
assert(/data-cut="1"[^>]*draggable="true"/.test(strip),'photo blocks can be dragged');
assert(!strip.includes('data-quick-swap="1"'),'no clip swap on photo blocks');
assert(strip.includes('data-quick-reroll="1"'));
console.log('photo blocks UI tests passed');

// Editing: photo blocks trim by length only, never below one step; clip-only tools refuse them clearly.
const NOTE='Photo blocks can be moved, trimmed, rerolled or converted.';
const draft=()=>({frames:120,assets:[{id:'c1',duration:5},{id:'c2',duration:1.2}],photo_assets:[{id:'a'},{id:'b'}],
 sequence:run(`assemblyReflow([{clip_id:'c1',in:0,frames:30},{type:'flash',photos:['a','b'],frames:30,step:3},{clip_id:'c2',in:0,frames:30},{type:'stack',photos:['a','b'],frames:30,step:7,finish:'flat',finish_color:'white'}])`)});
sandbox.d=draft();
assert.equal(run('assemblyCutFits(d,{...d.sequence[1],frames:3})'),true);
assert.equal(run('assemblyCutFits(d,{...d.sequence[1],frames:2})'),false);
assert.equal(run('assemblyEdgeDelta(d,0,40)'),27,'a shrinking photo block keeps at least one step');
assert.equal(run('assemblyEdgeDelta(d,0,-40)'),-29,'a growing photo block is limited only by its clip neighbour');
assert.equal(run('assemblyEdgeDelta(d,1,-40)'),-6,'a growing clip is still limited by its footage');
assert.equal(run('assemblyEdgeDelta(d,2,20)'),6,'clip footage still limits the clip side (c2 is 1.2s)');
run('assemblyRollEdge(d,1,5)');
assert.equal(run('d.sequence[1].frames'),35);assert.equal(run("'in' in d.sequence[1]"),false,'photo blocks never gain an in point');
sandbox.d=draft();run('assemblyResizeCut(d,1,45)');
assert.equal(run('d.sequence[1].frames+d.sequence[2].frames'),60);
sandbox.d=draft();run('assemblyRemoveCut(d,1)');
assert.equal(run('d.sequence.length'),3);assert.equal(run('d.sequence[0].frames'),60);
sandbox.d=draft();
assert.throws(()=>run('assemblyCombineCuts(d,[0,1])'),new RegExp(NOTE));
assert.throws(()=>run('assemblyBreakCuts(d,[1])'),new RegExp(NOTE));
assert.throws(()=>run('assemblySplitAt(d,1.5)'),new RegExp(NOTE));

// Finish choices: per stack, plus apply-to-all for stacks only.
assert.deepEqual({...run("photoBlockFinish(d.sequence[3],'border','black')")},{...run('d.sequence[3]'),finish:'border',finish_color:'black'});
const all=run("applyFinishToAllStacks(d.sequence,'shadow','white')");
assert.equal(all[3].finish,'shadow');assert.equal(all[1].finish,undefined,'flashes untouched');assert.equal(run('d.sequence[3].finish'),'flat','input not mutated');

// Panels: stacks offer finishes and conversions; clips offer photo conversions only when the draft has photos.
const panel=run('photoBlockPanel(d.sequence[3],3,4,true)');
for(const finish of ['flat','border','shadow'])assert(panel.includes(`data-photo-finish="${finish}"`));
assert(/data-photo-finish="flat"[^>]*aria-pressed="true"/.test(panel));
assert(panel.includes('data-photo-color="black"')&&panel.includes('id="assembly-finish-all"'));
assert(panel.includes('data-photo-convert="clip"')&&panel.includes('data-photo-convert="flash"')&&!panel.includes('data-photo-convert="stack"'));
assert(!run('photoBlockPanel(d.sequence[1],1,4,true)').includes('data-photo-finish'),'flashes have no finish');
assert(run("photoConvertButtons('clip',true)").includes('data-photo-convert="stack"'));
assert.equal(run("photoConvertButtons('clip',false)"),'');
assert(run('photoBlockPanel({...d.sequence[1],frames:40},1,4,false)').includes('value="1.333"'),'length shown to 3 decimals');
// Photo blocks sit inside the draft's reframe box, like clips (360×640 preview).
assert.deepEqual({...run("photoBlockBox('4:5',360,640)")},{x:0,y:95,w:360,h:450});
assert.deepEqual({...run("photoBlockBox('16:9',360,640)")},{x:0,y:218.75,w:360,h:202.5});
assert.deepEqual({...run("photoBlockBox('original',360,640)")},{x:0,y:0,w:360,h:640});
assert.deepEqual({...run("photoBlockBox(undefined,360,640)")},{x:0,y:0,w:360,h:640});
const ops=[];const fakeCtx={save(){},restore(){},beginPath(){},clip(){},rect:(...a)=>ops.push(['rect',...a]),translate:(...a)=>ops.push(['translate',...a]),fillRect(){},drawImage:(...a)=>ops.push(['drawImage',...a]),set fillStyle(v){}};
const surface={width:0,height:0,hidden:true,getContext:()=>fakeCtx};
sandbox.$=selector=>selector==='#assembly-frame-surface'?surface:null;
run("photoBlockImages.set('a',{complete:true,naturalWidth:1080,naturalHeight:1920})");
run("assemblyPaintPhotoSurface({type:'flash',photos:['a'],frames:30,step:3},0,0,'4:5')");
assert.deepEqual(ops.slice(0,2),[['rect',0,95,360,450],['translate',0,95]],'preview clips to the 4:5 box');
const shot=ops.find(o=>o[0]==='drawImage');near(shot[2],0);near(shot[3],-95);near(shot[4],360);near(shot[5],640);  // a 9:16 photo covers the 360×450 box (overflow is clipped)
// Stretch: photo blocks keep the full frame; clips are drawn squeezed to the whole canvas.
assert.deepEqual({...run("photoBlockBox('stretch',360,640)")},{x:0,y:0,w:360,h:640});
ops.length=0;
const stretchVideo={readyState:2,videoWidth:1920,videoHeight:1080,style:{objectFit:'fill'}};sandbox.stretchVideo=stretchVideo;
fakeCtx.fillRect=()=>{};fakeCtx.globalAlpha=1;
run('assemblyPaintFrameSurface(stretchVideo,null,false,0,null,0,8)');
assert.deepEqual(ops.filter(o=>o[0]==='drawImage').map(o=>o.slice(2)),[[0,0,360,640]],'stretched clip fills the canvas');
assert.deepEqual({...run("assemblyReframe('stretch')")},{ratio:null,fit:'fill'});
assert.deepEqual({...run("assemblyReframe('4:5')")},{ratio:[4,5],fit:'cover'});
assert.deepEqual({...run("assemblyReframe('original')")},{ratio:null,fit:'contain'});
console.log('photo block editing tests passed');
