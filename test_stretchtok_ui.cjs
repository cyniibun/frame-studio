// StretchTok: one clip, one song, no cuts, stretched to fill. The editor preview must match the export.
const fs=require('fs'),vm=require('vm'),assert=require('assert');
const source=fs.readFileSync('ui/assembly.js','utf8');
const page={console,setTimeout:()=>0,clearTimeout,setInterval:()=>0,document:{querySelector:()=>null,querySelectorAll:()=>[]},Date,structuredClone};
vm.createContext(page);vm.runInContext(source,page);
const run=code=>vm.runInContext(code,page);

// The setup form's plan text mirrors assembly.single_take (see test_assembly_render.StretchTokTakeTests).
assert.deepEqual({...run(`stretchTokPlan(20,4,10,'trim')`)},{speed:1,seconds:10,loops:1,trimmed:false});
assert.deepEqual({...run(`stretchTokPlan(20,14,10,'trim')`)},{speed:1,seconds:6,loops:1,trimmed:true});
assert.deepEqual({...run(`stretchTokPlan(20,12,10,'slow')`)},{speed:.8,seconds:10,loops:1,trimmed:false});
assert.deepEqual({...run(`stretchTokPlan(20,17,10,'slow')`)},{speed:.5,seconds:6,loops:1,trimmed:true});
assert.equal(run(`stretchTokPlan(20,16,10,'loop')`).loops,3);
assert.match(run(`stretchTokPlan(20,19.5,10,'trim')`).error,/remains after the start/);
assert.match(run(`stretchTokPlanText(stretchTokPlan(20,12,10,'slow'),10)`),/0\.80× slow motion/);
assert.match(run(`stretchTokPlanText(stretchTokPlan(20,14,10,'trim'),10)`),/trimmed to 6\.0s/);

// Stretch fills the chosen box with object-fit: fill, as reframe_filter scales to the box without a crop.
assert.deepEqual({...run(`assemblyReframe('3:4','fit',true)`)},{ratio:[3,4],fit:'fill'});
assert.equal(run(`assemblyReframe('3:4','fit',false)`).fit,'cover');
assert.deepEqual({...run(`assemblyReframe('original','fit',true)`)},{ratio:null,fit:'fill'});
assert.deepEqual({...run(`assemblyReframe('stretch','fit')`)},{ratio:null,fit:'fill'},'old stretch drafts keep the full-frame stretch');
assert.equal(run(`assemblyStretched({reframe:'stretch'})`),true);
assert.equal(run(`assemblyReframeChoice({reframe:'stretch'})`),'9:16');
assert(run(`'stretch' in assemblyFields({stretch:true,title:'x'})`),'undo snapshots include stretch');
assert.equal(run(`assemblySpeedLabel(1)`),'');
assert.equal(run(`assemblySpeedLabel(2)`),' · 2×');
assert.equal(run(`assemblySpeedLabel(.6666)`),' · 0.67×');
assert.equal(run(`assemblySpeedLabel(.5)`),' · 0.5×');

// Regenerate restores the single take, not a beat-cut fill.
const take=run(`assemblyGenerateLocal({frames:300,cut_times:[],assets:[{id:'a',duration:20}],original_sequence:[{clip_id:'a',in:12,frames:300,speed:.8}]})`);
assert.equal(take.length,1);assert.equal(take[0].in,12);assert.equal(take[0].speed,.8);assert.equal(take[0].at,0);

// Live preview: a slowed take plays at its speed from its in point, inside a stretched 3:4 box.
const stage={dataset:{}},el=()=>({style:{},dataset:{},closest:sel=>sel==='.assembly-canvas'?stage:null,pause(){},play:()=>Promise.resolve(),paused:true,readyState:1,currentTime:0,playbackRate:1,getAttribute(){return this.src},set src(v){this._src=v},get src(){return this._src}});
const nodes={'#assembly-video':el(),'#assembly-live-audio':el(),'#assembly-live-hook':el(),'#assembly-live-lyrics':el(),'#assembly-preview-state':el()};
page.$=sel=>nodes[sel]||null;
let painted=null;
run(`assemblyLiveTime=()=>5;assemblyPaintText=()=>{};assemblyPaintFrameSurface=(v,ratio,inverted)=>{globalThis.paintedArgs={ratio,inverted,fit:v.style.objectFit}};
 assemblyDraft={id:'s',frames:300,mode:'stretchtok',reframe:'3:4',stretch:true,sequence:[{clip_id:'a',in:12,frames:300,at:0,speed:.8}],hook:'HOOK',hook_end:10,hook_size:60,hook_position:'middle',hook_style:{invert:true},lyrics:false,lyric_style:{},lyric_size:46,lyric_position:'lower',film_bars:0,audio:{words:[],section:{start:0}},transition:'cut'};
 assemblyPlaybackUpdate(true)`);
const video=nodes['#assembly-video'];
assert.equal(video.style.objectFit,'fill');
assert.equal(video.style.width,'100%');
assert.equal(video.style.height,`${100*9*4/(16*3)}%`,'3:4 box is 75% of the 9:16 frame height');
assert.equal(video.playbackRate,.8);
assert(Math.abs(video.currentTime-(12+5*.8))<1e-9,'source time follows the slowed take');
painted=page.paintedArgs;assert.deepEqual([...painted.ratio],[3,4]);assert.equal(painted.inverted,true,'Invert hooks still paint over the stretched footage');
// Stacking contexts on the text layers would isolate the Invert blend; StretchTok adds none.
assert(!/#assembly-live-hook[^{]*\{[^}]*z-index/.test(fs.readFileSync('ui/assembly.css','utf8')));

// The setup form sends the StretchTok fields; recipes save the mode and short-clip choice.
assert(source.includes("...(stretchtok?stretch.payload():{})"));
assert(source.includes("photos:stretchtok?[]:"),'StretchTok drafts take no photo blocks');
const recipes=fs.readFileSync('ui/recipes.js','utf8');
const box={console,setTimeout:()=>0,clearTimeout,setInterval:()=>0,clearInterval:()=>{},document:{querySelector:()=>null,querySelectorAll:()=>[]},Date,structuredClone};
vm.createContext(box);vm.runInContext(recipes,box);
const field=(value,checked=false)=>({value,checked});
box.form={elements:{name:field('Vault'),aesthetic:field('GTA 6'),hooks:field('h1'),research_fallback:field('',false),timing:field('beats'),interval:field('2'),reuse:field('',false),count:field('6'),title_pattern:field(''),film_bars:field('0'),mirror:field('',true),fx_invert:field('',true),fx_glow:field('',false),fx_echo:field('',false),fx_soften:field('',false),fx_background:field('',false)}};
box.state={chosen:new Set(['bank:v']),photoBanks:new Set(),songs:['s1','s2'],look:{stretch:true},reframe:'3:4',mode:'stretchtok',shortClip:'slow'};
const payload=vm.runInContext('recipeFromForm(form,state)',box);
assert.equal(payload.mode,'stretchtok');assert.equal(payload.short_clip,'slow');assert.equal(payload.look.reframe,'3:4');assert.equal(payload.look.stretch,true);
assert(vm.runInContext(`RECIPE_LOOK_KEYS.includes('stretch')`,box),'copying a look carries stretch');
console.log('StretchTok plan, stretched preview box, slowed take and recipe payload passed');
