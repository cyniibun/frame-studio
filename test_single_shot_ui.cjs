// Image drafts and GIFTok in Create videos: modes, payloads, GIF-only pickers, looping preview, image editor.
const fs=require('fs'),vm=require('vm'),assert=require('assert');
const page={console,setTimeout:()=>0,clearTimeout,setInterval:()=>0,document:{querySelector:()=>null,querySelectorAll:()=>[]},Date,structuredClone,Set,Map};
page.esc=v=>String(v??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));page.icon=()=>'';
vm.createContext(page);
for(const file of ['ui/photos.js','ui/assembly.js','ui/single-shot.js'])vm.runInContext(fs.readFileSync(file,'utf8'),page);
const run=code=>vm.runInContext(code,page);

// Modes: GIFTok and Image sit next to Montage and StretchTok.
assert.deepEqual(run(`ASSEMBLY_MODES.map(m=>m[0])`),['montage','stretchtok','giftok','image']);
assert.deepEqual({...run(`assemblyModeVisibility('image')`)},{clips:false,photos:true,audio:false,stretch:false,short:false,aspect:false,image:true,montage:false});
assert.deepEqual({...run(`assemblyModeVisibility('giftok')`)},{clips:true,photos:false,audio:true,stretch:true,short:false,aspect:false,image:false,montage:false});
assert.deepEqual({...run(`assemblyModeVisibility('stretchtok')`)},{clips:true,photos:false,audio:true,stretch:true,short:true,aspect:true,image:false,montage:false});
assert.deepEqual({...run(`assemblyModeVisibility('montage')`)},{clips:true,photos:true,audio:true,stretch:false,short:false,aspect:false,image:false,montage:true});

// Image payload: chosen photo banks → photo ids, the fit, and no song.
const payload=run(`assemblyImagePayload([{id:'p1',bank_id:'b'},{id:'p2',bank_id:'c'},{id:'p3',bank_id:'b'}],new Set(['b']),'crop')`);
assert.deepEqual({...payload,photos:[...payload.photos]},{mode:'image',photos:['p1','p3'],image_fit:'crop'});
assert(!('song_id' in payload));

// GIFTok picks only GIF clips; StretchTok never offers them.
const clips=`[{id:'g',kind:'gif',title:'fallon',source_name:'GIFs',duration:.6},{id:'c',kind:'clip',title:'drive',source_name:'GTA',duration:30}]`;
assert.deepEqual([...run(`assemblyStretchCandidates(${clips},['g','c'],'',true).map(c=>c.id)`)],['g']);
assert.deepEqual([...run(`assemblyStretchCandidates(${clips},['g','c'],'',false).map(c=>c.id)`)],['c']);

// The live preview loops a GIF cut on its own length.
assert(Math.abs(run(`assemblySourceTime({in:0,at:0,frames:450,loop:true},1.0,.6)`)-.4)<1e-9);
assert.equal(run(`assemblySourceTime({in:2,at:0,frames:450},1.0)`),3);
assert.equal(run(`assemblyCutFits({assets:[{id:'g',duration:.6}]},{clip_id:'g',in:0,frames:450,loop:true})`),true);
assert.deepEqual(run(`assemblyReflow([{clip_id:'g',in:0,frames:450,loop:true}])[0].loop`),true);

// Badges and the type filter.
assert.equal(run(`assemblyDraftKind({mode:'image'})`),'Image');
assert.equal(run(`assemblyDraftKind({mode:'giftok'})`),'GIF');
assert.equal(run(`assemblyDraftKind({mode:'stretchtok'})`),'');
assert.equal(run(`assemblyTypeMatches({mode:'image'},'images')`),true);
assert.equal(run(`assemblyTypeMatches({mode:'image'},'videos')`),false);
assert.equal(run(`assemblyTypeMatches({mode:'giftok'},'giftoks')`),true);
assert.equal(run(`assemblyTypeMatches({mode:'montage'},'videos')`),true);
assert.equal(run(`assemblyTypeMatches({mode:'giftok'},'all')`),true);

// Image editor: the image with its fit, the hook, Export JPG, and no song or timeline.
assert(run(`'image_fit' in assemblyFields({image_fit:'blur',title:'x'})`),'undo snapshots include the image fit');
assert.equal(run(`assemblyImageFitStyle('blur')`),'contain');
assert.equal(run(`assemblyImageFitStyle('crop')`),'cover');
assert.equal(run(`assemblyImageFitStyle('stretch')`),'fill');
const html=run(`imageEditorHTML({id:'abc',title:'Kid',mode:'image',image_fit:'blur',hook:'when u post',hook_size:60,hook_position:'middle',photo_assets:[{id:'p1',name:'kid.jpg'}],revision:1})`);
assert(html.includes('Export JPG'));
assert(html.includes('api/assembly/source/abc/photo'));
assert(!html.includes('assembly-live-audio'));
assert(html.includes('data-image-fit="crop"'));
assert(html.includes('Send it as a Photo post'));

// Add GIFs: links split on whitespace; the form lives in Clip banks.
assert.deepEqual([...run(`gifLinks(' https://giphy.com/gifs/a\\n\\nhttps://tenor.com/view/b ')`)],['https://giphy.com/gifs/a','https://tenor.com/view/b']);
assert(run(`gifImportHTML(['memes'])`).includes('Choose GIF files'));
assert(fs.readFileSync('ui/index.html','utf8').includes('<script src="single-shot.js"></script>'));

console.log('single-shot UI ok');

// Giphy search: results grid, picking adds the page link to the links box, unpicking removes it.
{
 const results=[{id:'kd1',title:'KD <Scream>',url:'https://giphy.com/gifs/kd-1',preview:'https://media.giphy.com/kd1.webp'},
                {id:'s2',title:'Steve',url:'https://giphy.com/gifs/steve-2',preview:'https://media.giphy.com/s2.webp'}];
 const html=run(`gifSearchResultsHTML(${JSON.stringify(results)},new Set(['https://giphy.com/gifs/steve-2']))`);
 assert(html.includes('src="https://media.giphy.com/kd1.webp"'),'preview images show');
 assert(html.includes('KD &lt;Scream&gt;'),'titles are escaped');
 assert.equal((html.match(/data-gif-pick\b/g)||[]).length,2);
 assert(/value="https:\/\/giphy.com\/gifs\/steve-2"[^>]*checked/.test(html),'picked results stay ticked after a rerender');
 assert(run(`gifSearchResultsHTML([],new Set())`).includes('No GIFs'),'empty state');
 assert(run(`gifSearchResultsHTML([],new Set(),'blissed out rave dancing')`).includes('shorter'),'empty search suggests a shorter one');
 let links=run(`gifPickLinks('https://giphy.com/gifs/old','https://giphy.com/gifs/kd-1',true)`);
 assert.equal(links,'https://giphy.com/gifs/old\nhttps://giphy.com/gifs/kd-1');
 assert.equal(run(`gifPickLinks(${JSON.stringify(links)},'https://giphy.com/gifs/kd-1',true)`),links,'no duplicates');
 assert.equal(run(`gifPickLinks(${JSON.stringify(links)},'https://giphy.com/gifs/kd-1',false)`),'https://giphy.com/gifs/old');
 assert.equal(run(`gifQuotaText({key:'keychain',remaining:90,limit:95})`),'90 of 95 Giphy searches left this hour');
 assert(run(`gifQuotaText({key:null,remaining:95,limit:95})`).includes('No Giphy key'));
 run(`gifSearchState.picked=new Set(['x']);gifImportDone()`);
 assert.equal(run('gifSearchState.picked.size'),0,'imported GIFs are unticked');
 console.log('Giphy search grid and picking passed');
}

// New GIFs inbox: grouped by what found them; one pass keeps ticked and dismisses the rest.
{
 const items=[
  {id:'a',title:'KD',url:'https://giphy.com/gifs/a',preview:'p/a.webp',found_by:{kind:'hook',label:'the drop hits',query:'kevin durant'}},
  {id:'b',title:'Steve',url:'https://giphy.com/gifs/b',preview:'p/b.webp',found_by:{kind:'face',label:'steve harrington',query:'steve harrington'}},
  {id:'c',title:'KD2',url:'https://giphy.com/gifs/c',preview:'p/c.webp',found_by:{kind:'hook',label:'the drop hits',query:'hyped'}},
  {id:'d',title:'Trend',url:'https://giphy.com/gifs/d',preview:'p/d.webp',found_by:{kind:'trending',label:'Giphy trending',query:''}}];
 const groups=JSON.parse(run(`JSON.stringify(gifInboxGroups(${JSON.stringify(items)}))`));
 assert.deepEqual(groups.map(g=>g.title),['From your hook: “the drop hits”','Face: steve harrington','Giphy trending']);
 assert.deepEqual(groups[0].items.map(i=>i.id),['a','c']);
 const html=run(`gifInboxHTML({items:${JSON.stringify(items)},enabled:true,pending:4,auto_remaining:30,auto_limit:40,last_run:null},['memes'],new Set(['a']))`);
 assert(/data-inbox-pick[^>]*value="a"[^>]*checked/.test(html),'ticks survive a rerender');
 assert(html.includes('Keep ticked, dismiss the rest'));
 assert(html.includes('30 of 40'));
 assert(html.includes('searched “kevin durant”'),'shows which search found it');
 assert(run(`gifInboxHTML({items:[],enabled:false,pending:0,auto_remaining:40,auto_limit:40},[],new Set())`).includes('Auto-pull is off'));
 assert.deepEqual(JSON.parse(run(`JSON.stringify(gifInboxDecision(${JSON.stringify(items)},new Set(['a','d'])))`)),{keep:['a','d'],dismiss:['b','c']});
 console.log('New GIFs inbox passed');
}
