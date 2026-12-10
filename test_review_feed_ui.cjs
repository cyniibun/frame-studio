// Review feed: platform overlay chrome (TikTok / Reels / Shorts).
const fs=require('fs'),vm=require('vm'),assert=require('assert');
const page={console,setTimeout:()=>0,clearTimeout,setInterval:()=>0,document:{querySelector:()=>null,querySelectorAll:()=>[]},Date,structuredClone,Set,Map};
page.esc=v=>String(v??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
vm.createContext(page);
for(const file of ['ui/platform-chrome.js','ui/review-feed.js'])vm.runInContext(fs.readFileSync(file,'utf8'),page);
const run=code=>vm.runInContext(code,page);

// Platform chrome overlays.
assert.equal(run(`chromeHTML('off',{title:'t',hook:'h'})`),'');
for(const p of ['tiktok','reels','shorts']){
  const html=run(`chromeHTML('${p}',{title:'My title',hook:'h'})`);
  assert(html.includes('aria-hidden="true"'),p+' aria-hidden');
  assert(html.includes('data-safe-zone'),p+' safe zone');
  assert(html.includes('pointer-events:none')||html.includes('feed-chrome'),p+' layer');
  assert(html.includes('My title'),p+' caption is the title');
}
const esc=run(`chromeHTML('tiktok',{title:'<img src=x onerror=1>',hook:'"><script>'})`);
assert(!esc.includes('<img')&&!esc.includes('<script>'));
assert(esc.includes('&lt;img'));
assert.deepEqual({...run(`PLATFORM_CHROME.tiktok.safe`)},{top:.08,bottom:.20,right:.13});
for(const p of ['reels','shorts'])assert(run(`PLATFORM_CHROME.${p}.label`));

// Feed helpers.
const arr=code=>[...run(code)];
assert.deepEqual(arr('feedWindow(0,10)'),[0,1]);
assert.deepEqual(arr('feedWindow(5,10)'),[4,5,6]);
assert.deepEqual(arr('feedWindow(9,10)'),[8,9]);
assert.deepEqual(arr('feedWindow(0,1)'),[0]);
assert.deepEqual(arr('feedWindow(0,0)'),[]);
// Only sharp renders play in the feed: the current export first, then the current review render, never the 360p preview.
const media=code=>{const m=run(code);return m?m.url:null};
assert.equal(media(`feedMedia({revision:3,export:{revision:3,url:'/e'},review:{revision:3,url:'/r'}})`),'/e');
assert.equal(media(`feedMedia({revision:3,export:{revision:2,url:'/e'},review:{revision:3,url:'/r'}})`),'/r');
assert.equal(media(`feedMedia({revision:3,review:{revision:2,url:'/r'},preview:{revision:3,url:'/p'}})`),null);
assert.equal(media(`feedMedia({revision:3})`),null);
assert.equal(run(`feedMediaReady({revision:3,review:{revision:3,url:'/r'}})`),true);
assert.equal(run(`feedMediaReady(null)`),false);
// Double-tap keeps, like a TikTok like.
assert.equal(run('feedIsDoubleTap(1000,1250)'),true);
assert.equal(run('feedIsDoubleTap(1000,1400)'),false);
assert.equal(run('feedIsDoubleTap(0,200)'),false);
// The actions live on the video in TikTok's rail positions; the rest sits under ⋯.
const rail=run(`feedRailHTML({decision:'kept'},{busy:false,gone:false})`);
for(const a of ['keep','skip','edit','hook','retake','more'])assert(rail.includes(`data-feed-action="${a}"`),'rail has '+a);
assert(/data-feed-action="keep"[^>]*aria-pressed="true"/.test(rail),'keep shows as pressed when kept');
assert(!/data-feed-action="keep"[^>]*aria-pressed="true"/.test(run(`feedRailHTML({decision:null},{})`)),'keep not pressed when unreviewed');
assert(/data-feed-action="retake"[^>]*disabled/.test(run(`feedRailHTML({},{busy:true})`)),'no new take while rendering');
const menu=run(`feedMenuHTML({overlay:'off',zones:false,all:false,phone:'',phoneConfirm:false,busy:false})`);
for(const a of ['export','phone'])assert(menu.includes(`data-feed-action="${a}"`),'menu has '+a);
for(const o of ['tiktok','reels','shorts','off'])assert(menu.includes(`data-feed-overlay="${o}"`),'menu has overlay '+o);
assert(menu.includes('id="feed-all"')&&menu.includes('id="feed-zones"'),'menu has the toggles');
assert(/data-feed-action="phone"[^>]*disabled/.test(menu),'phone needs an export');
const caption=run(`feedCaptionHTML({title:'<b>T</b>',song:'Brave 1997',mode:'stretchtok'})`);
assert(caption.includes('&lt;b&gt;T')&&caption.includes('Brave 1997')&&caption.includes('StretchTok'));
assert(!/revision/i.test(caption),'no internal words in the caption');
const keys={ArrowDown:'next',j:'next',ArrowUp:'prev',k:'prev',ArrowRight:'keep',y:'keep',ArrowLeft:'skip',x:'skip',e:'edit',h:'hook',n:'retake',Escape:'close'};
for(const [key,action] of Object.entries(keys))assert.equal(run(`feedKey(${JSON.stringify(key)})`),action,key);
assert.equal(run(`feedKey('q')`),null);
assert.equal(run(`feedKey('Enter')`),null);
assert.equal(run(`feedNeedsMore(7,10,'r1')`),true);
assert.equal(run(`feedNeedsMore(7,10,null)`),false);
assert.equal(run(`feedNeedsMore(7,10,'')`),false);
assert.equal(run(`feedNeedsMore(6,10,'r1')`),false);

// Players: fast scrolling leaves one audible player and never more than 3 loaded.
const made=[];
page.fakeVideo=()=>{const v={paused:true,muted:false,src:'',currentTime:0,
 play(){this.paused=false;return Promise.resolve()},pause(){this.paused=true},
 removeAttribute(name){if(name==='src')this.src=''},load(){}};made.push(v);return v};
run(`feedPlayers.make=()=>fakeVideo();feedPlayers.count=()=>10;feedPlayers.source=i=>'preview-'+i+'.mp4';feedPlayers.attach=()=>{}`);
run('feedPlayers.show(0);feedPlayers.show(1);feedPlayers.show(2);feedPlayers.show(1);feedPlayers.show(5)');
assert.equal(made.filter(v=>v.paused===false&&v.muted===false).length,1,'exactly one player is audible');
assert(made.filter(v=>v.src).length<=3,'no more than 3 players hold a source');
assert.equal(made.filter(v=>v.paused===false).length,1,'only the current player plays');
const audible=made.find(v=>!v.paused&&!v.muted);
assert.equal(audible.src,'preview-5.mp4');
// Closing the feed unloads every player.
run('closeReviewFeed()');
assert.equal(made.filter(v=>v.src).length,0,'closing the feed left a player loaded');
assert.equal(made.filter(v=>!v.paused).length,0,'closing the feed left a player playing');

// A draft deleted elsewhere while its preview plays: the Keep error marks it deleted, unloads it, and moves on.
page.$=()=>null;page.toasts=[];page.toast=m=>page.toasts.push(m);
page.api=async(path,data)=>{
 if(path==='review/decide')throw Error('Draft unavailable.');
 const id=path.split('/').pop();
 return {id,revision:1,review:{revision:1,url:'/p/'+id}};
};
made.length=0;
run(`feedState={recipe:null,all:false,items:[0,1,2,3].map(i=>({id:'d'+i,title:'D'+i,revision:1})),counts:{unreviewed:4,kept:0,skipped:0},
 details:new Map([0,1,2,3].map(i=>['d'+i,{id:'d'+i,revision:1,review:{revision:1,url:'/p/d'+i}}])),loading:new Set(),starting:new Set(),
 current:1,loaded:true,error:'',more:{phase:'idle'},hookEditing:false,closed:false};reviewFeedOpen=true;
 feedPlayers.source=i=>{const m=feedMedia(feedDetailAt(i));return m?m.url:null};feedPlayers.count=()=>feedState.items.length;feedPlayers.show(1)`);
const before=made.find(v=>v.src==='/p/d1');
assert(before&&!before.paused,'the card plays before the delete');
(async()=>{
 await run(`feedDecide(1,'kept')`);
 assert.equal(run(`feedState.details.get('d1').deleted`),true,'the card is marked deleted');
 assert.equal(before.src,'','the deleted card\'s player is unloaded');
 assert.equal(run('feedState.current'),2,'the feed advances past the deleted draft');
 assert.equal(run(`feedState.items[1].decision||null`),null,'no decision is recorded');
 assert.equal(run(`feedDeletedError('Song not found')`),false,'an unrelated not-found is not a deleted draft');
 assert.equal(run(`feedDeletedError('Draft unavailable.')`),true);
 run('closeReviewFeed()');
 console.log('review feed ui ok');
})().catch(e=>{console.error(e);process.exit(1)});
