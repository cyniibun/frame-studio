// Closing a preview, by any route, must stop its sound for good.
const fs=require('fs'),vm=require('vm'),assert=require('assert');
const nodes=new Map(),listeners={};
const node=selector=>{if(!nodes.has(selector))nodes.set(selector,{innerHTML:'',textContent:'',hidden:false,classList:{add(){},remove(){}},
 addEventListener(type,fn){(listeners[selector+':'+type]||=[]).push(fn)},close(){this.open=false;(listeners[selector+':close']||[]).forEach(fn=>fn())},showModal(){this.open=true}});return nodes.get(selector)};
const source=fs.readFileSync('ui/app.js','utf8').split('(async()=>{hydrate();')[0];
const context=vm.createContext({document:{querySelector:node,querySelectorAll:()=>[]},window:{},setTimeout,clearTimeout,toast(){}});
vm.runInContext(source,context);

function fakeVideo(){
 const video={paused:true,src:'clip.mp4',plays:0,currentTime:0,
  play(){this.paused=false;this.plays++;return Promise.resolve()},pause(){this.paused=true},
  removeAttribute(name){if(name==='src')this.src=''},load(){}};
 nodes.set('#scene-video',video);
 return video;
}

// Escape: the dialog fires cancel, then close. Metadata arrives after.
vm.runInContext(`detail={cover:null,preview:null,scenes:[{title:'A',start:0,end:4,reason:'r',clip:'/clip/0'}]}`,context);
let video=fakeVideo();
vm.runInContext('preview(0)',context);
(listeners['#preview-dialog:cancel']||[]).forEach(fn=>fn({}));
node('#preview-dialog').close();
if(video.onloadedmetadata)video.onloadedmetadata();
assert.equal(video.paused,true,'Escape left the preview playing');
assert.equal(video.plays,0,'a late metadata event restarted a closed preview');
assert.equal(node('#preview-media').innerHTML,'','the closed preview kept its player');
console.log('Escape stops a preview, even when its metadata arrives late.');

// Close button: same result.
video=fakeVideo();
vm.runInContext('preview(0)',context);
video.paused=false;
vm.runInContext('closePreview()',context);
assert.equal(video.paused,true);
assert.equal(video.src,'','the closed preview kept loading its clip');
console.log('The close button stops and unloads the preview.');

// Leaving a page pauses anything still playing on it (the editor's song, the mix, previews).
{
 const media={paused:false,pause(){this.paused=true}};
 context.document.querySelectorAll=selector=>/video|audio/.test(selector)?[media]:[];
 try{vm.runInContext("nav('bank')",context)}catch(e){/* render() needs the real page; the pause happens first */}
 assert.equal(media.paused,true,'switching pages left media playing');
 console.log('Switching pages pauses every player on the old page.');
}
