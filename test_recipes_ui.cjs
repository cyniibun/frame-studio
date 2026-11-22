const fs=require('fs'),vm=require('vm'),assert=require('assert');
const source=fs.readFileSync('ui/recipes.js','utf8');
const sandbox={console,setTimeout:()=>0,clearTimeout,setInterval:()=>0,clearInterval:()=>{},document:{querySelector:()=>null,querySelectorAll:()=>[]},Date,structuredClone};
vm.createContext(sandbox);vm.runInContext(source,sandbox);
const run=code=>vm.runInContext(code,sandbox);

assert.equal(run(`recipeHooksLeftText({hooks:['a','B ','c'],used_hooks:['b']})`),'2 of 3 hooks left');
assert.equal(run(`recipeHooksLeftText({hooks:['a'],used_hooks:[]})`),'1 of 1 hook left');

const copied=run(`recipeApplyCopiedLook({name:'MONEY',look:{reframe:'original',film_bars:0}},{id:'d1',title:'MONEY 03',reframe:'3:4',film_bars:23,hook_style:{invert:true,font:'tiktok'},hook:'Do not copy',sequence:[1]})`);
assert.equal(copied.look.reframe,'3:4');
assert.equal(copied.look.film_bars,23);
assert.equal(run(`recipeApplyCopiedLook({look:{}},{id:'d2',title:'Flipped',mirror:true})`).look.mirror,true,'mirror is part of the copied look');
assert.equal(copied.look.hook_style.invert,true);
assert.equal(copied.look.hook,undefined,'the hook text is not part of the look');
assert.equal(copied.look.sequence,undefined,'the timeline is not part of the look');
assert.deepEqual({...copied.copied_from},{id:'d1',title:'MONEY 03'});

// Quick overrides in the form win over the copied look, and history never leaves the page.
const field=(value,checked=false)=>({value,checked});
sandbox.form={elements:{name:field(' MONEY women grindset '),aesthetic:field('MONEY'),hooks:field('h1\n\n  h2  \n'),research_fallback:field('',true),
 timing:field('fixed'),interval:field('2.5'),reuse:field('',false),count:field('12'),title_pattern:field('MONEY · women grindset {n} · {song}'),
 film_bars:field('23'),fx_invert:field('',true),fx_glow:field('',false),fx_echo:field('',true),fx_soften:field('',false),fx_background:field('',false)}};
sandbox.state={id:'r1',revision:4,chosen:new Set(['bank:a','collection:c']),photoBanks:new Set(['lw1']),songs:['s1','s2'],reframe:'3:4',
 look:{...copied.look,film_bars:8},copied_from:copied.copied_from,used_hooks:['x'],song_cursor:3,next_n:9};
const payload=run('recipeFromForm(form,state)');
assert.equal(payload.name,'MONEY women grindset');
assert.deepEqual([...payload.hooks],['h1','h2']);
assert.deepEqual([...payload.banks],['bank:a','collection:c']);
assert.deepEqual([...payload.photo_banks],['lw1']);
assert.deepEqual([...payload.songs],['s1','s2']);
assert.equal(payload.look.film_bars,23,'the film bar override wins');
assert.equal(payload.look.reframe,'3:4');
assert.equal(payload.look.hook_style.invert,true);
assert.equal(payload.look.hook_style.echo,true);
assert.equal(payload.look.hook_style.glow,false);
assert.equal(payload.look.hook_style.font,'tiktok','copied style fields are kept');
assert.deepEqual({...payload.timing},{use_beats:false,interval:2.5});
assert.equal(payload.count,12);
assert.equal(payload.research_fallback,true);
assert.equal(payload.id,'r1');assert.equal(payload.revision,4);
assert.equal(payload.look.mirror,undefined,'no mirror box, no mirror change');
sandbox.state.look.mirror=true;sandbox.form.elements.mirror=field('',false);
assert.equal(run('recipeFromForm(form,state)').look.mirror,false,'the mirror checkbox overrides the copied look');
sandbox.form.elements.mirror=field('',true);
assert.equal(run('recipeFromForm(form,state)').look.mirror,true);
for(const key of ['used_hooks','song_cursor','next_n'])assert.equal(payload[key],undefined,key+' must stay on the server');

assert.match(run(`recipeJobText({phase:'running',made:4,total:12,started:0},42000)`),/draft 5 of 12 · 42s/);
assert.match(run(`recipeJobText({phase:'running',stage:'Checking 385 source clips',made:0,total:12,started:10},12500)`),/Checking 385 source clips · 2s elapsed/);
assert.equal(run(`recipeJobText({phase:'idle'},0)`),'');
console.log('Recipe editor look copy, overrides, hooks-left and progress text passed');

// The page loads recipes.js exactly once (a second copy throws on its top-level declarations).
assert.equal((fs.readFileSync('ui/index.html','utf8').match(/src="recipes\.js"/g)||[]).length,1,'recipes.js must load once');

(async()=>{
 const page={console,setTimeout:()=>0,clearTimeout,setInterval:()=>0,clearInterval:()=>{},Date,structuredClone,
  document:{querySelector:()=>null,querySelectorAll:()=>[]}};
 vm.createContext(page);
 vm.runInContext(fs.readFileSync('ui/assembly.js','utf8'),page);vm.runInContext(source,page);
 const at=code=>vm.runInContext(code,page);
 // Leaving the recipe editor gives the Create videos form back its own photo bank choice.
 at(`main={scrollIntoView:()=>{}};renderAssembly=()=>{};assemblyPhotoChosen=new Set(['mine']);openRecipeEditor({id:'r',revision:1,name:'R',aesthetic:'A',hooks:[],used_hooks:[],songs:[],banks:[],photo_banks:['recipe-bank'],count:2,title_pattern:'',timing:{use_beats:true,interval:2},look:{}});assemblyPhotoChosen=recipeEditing.photoBanks;closeRecipeEditor()`);
 assert.deepEqual([...at('assemblyPhotoChosen')],['mine'],'recipe photo banks must not leak into the Create videos form');
 // A late overview load must not redraw (and wipe) the recipe editor.
 at(`var resolveDrafts,rendered=0;main={innerHTML:''};view='create';assemblySetup=false;assemblyDraft=null;recipeEditing=null;$=()=>null;
  api=path=>path==='assembly'?new Promise(r=>resolveDrafts=r):Promise.resolve([]);loadAssemblyOverview();renderAssembly=()=>rendered++;
  recipeEditing={recipe:{}};resolveDrafts([])`);
 await new Promise(setImmediate);
 assert.equal(at('rendered'),0,'the overview must not redraw over an open recipe editor');
 // Leaving the editor (save or back) lands at the top of Create videos, where the Recipes row is.
 at(`var scrolled=0;main={innerHTML:'',scrollIntoView:()=>scrolled++};renderAssembly=()=>{};recipeEditing={photoBefore:new Set()};assemblyAesthetic='MONEY';recipeShowRow()`);
 assert.equal(at('scrolled'),1,'leaving the recipe editor must scroll back to the Recipes row');
 assert.equal(at('assemblyAesthetic'),null);assert.equal(at('recipeEditing'),null);
 console.log('Recipe editor isolation passed');
})().catch(error=>{console.error(error);process.exit(1)});
