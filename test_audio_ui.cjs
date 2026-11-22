const fs=require('fs'),vm=require('vm'),assert=require('assert');
const ctx=vm.createContext({console,structuredClone,crypto:require('crypto').webcrypto,Set,Map,setTimeout,clearTimeout,setInterval,clearInterval,document:{querySelector:()=>null},window:{}});
vm.runInContext(fs.readFileSync('ui/audio.js','utf8'),ctx);
vm.runInContext("audioSong={duration:10,words:[{id:'a',text:'Hello world',start:1,end:3,line:0,timing:'imported-line'},{id:'b',text:'Again',start:4,end:5,line:1}],sections:[]};audioSelected=new Set(['a']);audioEdit('split-words');",ctx);
assert.equal(vm.runInContext('audioSong.words.length',ctx),3);
assert.equal(vm.runInContext('audioSong.words[0].timing',ctx),'estimated');
assert.deepEqual(JSON.parse(vm.runInContext('JSON.stringify(audioSong.words.slice(0,2).map(w=>[w.start,w.end]))',ctx)),[[1,2],[2,3]]);
vm.runInContext('audioUndo()',ctx);assert.equal(vm.runInContext('audioSong.words.length',ctx),2);
vm.runInContext('audioRedo()',ctx);assert.equal(vm.runInContext('audioSong.words.length',ctx),3);
vm.runInContext("audioSelected=new Set(audioSong.words.slice(0,2).map(w=>w.id));audioEdit('merge')",ctx);assert.equal(vm.runInContext('audioSong.words[0].text',ctx),'Hello world');
vm.runInContext("audioSelected=new Set([audioSong.words[0].id]);audioEdit('delete')",ctx);assert.equal(vm.runInContext('audioSong.words.length',ctx),1);
assert.equal(vm.runInContext("audioParseTime('1:02.125')",ctx),62.125);
assert.equal(vm.runInContext('audioTime(62.125)',ctx),'1:02.125');
assert.equal(vm.runInContext('audioStopAtBoundary(3.8,1,3.75,false).pause',ctx),true);
assert.equal(vm.runInContext('audioStopAtBoundary(3.8,1,3.75,true).seek',ctx),1);
console.log('Audio word split/merge/delete, provenance, undo/redo, fractional times and section boundaries pass.');
const splitCtx=vm.createContext({console,crypto:require('crypto').webcrypto,document:{querySelector:()=>null},window:{}});
vm.runInContext(fs.readFileSync('ui/audio.js','utf8'),splitCtx);
vm.runInContext("audioSong={duration:10,words:[{id:'phrase',text:'See your bada bing go bada boom',start:1,end:5,line:0,timing:'imported-line'}],sections:[]};audioEdit('split',2.125)",splitCtx);
assert.deepEqual(JSON.parse(vm.runInContext("JSON.stringify(audioSong.words.map(w=>[w.text,w.start,w.end]))",splitCtx)),[['See your',1,2.125],['bada bing go bada boom',2.125,5]]);
assert.equal(vm.runInContext('audioLyricLines(audioSong.words).length',splitCtx),1);
assert.throws(()=>vm.runInContext("audioEdit('split',5)",splitCtx),/inside/);
assert.equal(vm.runInContext('audioHistory.length',splitCtx),1);
vm.runInContext('audioUndo()',splitCtx);
assert.equal(vm.runInContext('audioSong.words[0].text',splitCtx),'See your bada bing go bada boom');
vm.runInContext("audioSong.words.push({id:'b',text:'middle',start:6,end:7,line:1},{id:'c',text:'last',start:8,end:9,line:2});audioSelected=new Set(['phrase','c'])",splitCtx);
assert.throws(()=>vm.runInContext("audioEdit('line')",splitCtx),/adjacent/);
assert.equal(vm.runInContext('audioSong.words[2].line',splitCtx),2);
vm.runInContext("audioSong.words=[{id:'a',text:'See',start:1,end:1.4,line:0},{id:'b',text:'your',start:1.5,end:1.9,line:0},{id:'c',text:'bada',start:2,end:2.3,line:0},{id:'d',text:'boom',start:2.3,end:3,line:0}];",splitCtx);
assert.throws(()=>vm.runInContext("audioEdit('split',2)",splitCtx),/between blocks/);
assert.deepEqual(Array.from(vm.runInContext('audioLyricLines(audioSong.words).map(l=>l.text)',splitCtx)),['See your bada boom']);
assert.equal(vm.runInContext('audioSong.words[2].start',splitCtx),2);
(async()=>{
 const nodes=new Map();ctx.$=selector=>{if(!nodes.has(selector))nodes.set(selector,{disabled:false,textContent:''});return nodes.get(selector)};
 let resolveSave;ctx.api=()=>new Promise(resolve=>resolveSave=resolve);ctx.audioNotice=()=>{};
 vm.runInContext("renderAudioPanel=()=>{};audioSong={id:'song',revision:0,title:'Title',artist:'',notes:'',duration:10,words:[],sections:[],media:'url'};audioDirty=true;pendingSave=audioSave();audioChange(()=>audioSong.notes='new edit during request')",ctx);
 resolveSave({id:'song',revision:1,title:'Title',artist:'',notes:'',duration:10,words:[],sections:[]});await vm.runInContext('pendingSave',ctx);
 assert.equal(vm.runInContext('audioSong.notes',ctx),'new edit during request');assert.equal(vm.runInContext('audioDirty',ctx),true);assert.equal(vm.runInContext('audioSong.revision',ctx),1);
 let intervals=0;ctx.setInterval=()=>++intervals;ctx.clearInterval=()=>{};ctx.cancelAnimationFrame=()=>{};ctx.$=()=>null;
 vm.runInContext('renderAudioSong=()=>{};stopAudioView()',ctx);await vm.runInContext('renderAudio()',ctx);
 assert.equal(intervals,1);
 console.log('In-flight saves preserve newer edits; returning to Audio restarts job polling.');
})().catch(error=>{console.error(error);process.exitCode=1});

const jobCtx=vm.createContext({console,Set,Map,document:{},window:{}});vm.runInContext(fs.readFileSync('ui/audio.js','utf8'),jobCtx);const jobBox={innerHTML:''};jobCtx.$=()=>jobBox;jobCtx.esc=s=>s;vm.runInContext("audioSong={job:{phase:'cancelled',cancel_requested:true,message:'Cancelled'}};renderAudioJob()",jobCtx);assert(jobBox.innerHTML.includes('Audio task cancelled'));assert(!jobBox.innerHTML.includes('Cancelling…'));

const languageContext=vm.createContext({document:{},window:{},esc:value=>String(value),
 $:()=>null,api:async(path,data)=>{languageContext.request={path,data};return {job:{}}}});
vm.runInContext(fs.readFileSync('ui/audio.js','utf8'),languageContext);
const options=vm.runInContext("audioLanguageOptions('fil')",languageContext);
assert.match(options,/<option value="auto">Auto<\/option>/);
assert.match(options,/<option value="en">English<\/option>/);
assert.match(options,/<option value="es">Spanish<\/option>/);
assert.match(options,/<option value="fil" selected>[^<]+<\/option>/);
(async()=>{
 await vm.runInContext("renderAudioJob=()=>{};audioNotice=()=>{};audioSong={id:'song',duration:10};audioLanguage='es';startAudioTask('transcribe')",languageContext);
 assert.equal(languageContext.request.data.language,'es');
 await vm.runInContext("startAudioTask('beats')",languageContext);
 assert.equal(languageContext.request.data.language,'auto');
})().catch(error=>{console.error(error);process.exitCode=1});

const beatNodes=new Map();
const bpmCtx=vm.createContext({document:{},window:{},esc:String,
 $:key=>{if(!beatNodes.has(key))beatNodes.set(key,{});return beatNodes.get(key)}});
vm.runInContext(fs.readFileSync('ui/audio.js','utf8'),bpmCtx);
vm.runInContext("audioTab='bpm';audioSong={duration:60,rhythm:{bpm:126.5,offset:.2}};audioChange=change=>change();drawAudioWave=()=>{};renderAudioPanel()",bpmCtx);
assert.match(beatNodes.get('#audio-panel').innerHTML,/Use estimate · 126.5 BPM/);
beatNodes.get('#beat-cuts').value='2';
beatNodes.get('#use-beats').onclick();
assert.equal(vm.runInContext('audioSong.beat_grid.bpm',bpmCtx),126.5);
beatNodes.get('#beat-bpm').value='128';
beatNodes.get('#beat-offset').value='0:00.200';
beatNodes.get('#beat-cuts').value='2';
beatNodes.get('#beat-bpm').onchange();
assert.equal(vm.runInContext('audioSong.beat_grid.bpm',bpmCtx),128);
assert.equal(vm.runInContext('audioSong.beat_grid.cut_beats',bpmCtx),2);
