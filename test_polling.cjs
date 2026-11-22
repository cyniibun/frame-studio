const fs=require('fs'),vm=require('vm'),assert=require('assert');
// Idle background checks slow down; active renders stay fast; hidden windows pause.
let now=100000;const calls=[];let jobs=[];
const sandbox={console,setTimeout,clearTimeout,setInterval:()=>0,structuredClone,
 Date:class extends Date{static now(){return now}},document:{hidden:false,querySelector:()=>null,querySelectorAll:()=>[]},
 $:()=>null,api:async path=>{calls.push(path);return path==='assembly'?jobs:{job:{}}},view:'create'};
vm.createContext(sandbox);vm.runInContext(fs.readFileSync('ui/assembly.js','utf8'),sandbox);
const run=code=>vm.runInContext(code,sandbox);
(async()=>{
 run('assemblyLoaded=true');
 await run('pollAssembly()');assert.equal(calls.length,1,'first check runs');
 now+=1800;await run('pollAssembly()');assert.equal(calls.length,1,'idle: no check 1.8s later');
 now+=15000;await run('pollAssembly()');assert.equal(calls.length,2,'idle: checks again after 15s');
 await run('pollAssembly(true)');assert.equal(calls.length,3,'forced check always runs');
 jobs=[{id:'d',job:{phase:'running'}}];now+=15000;await run('pollAssembly()');
 now+=1800;await run('pollAssembly()');assert.equal(calls.length,5,'rendering: checks every tick');
 sandbox.document.hidden=true;now+=1800;await run('pollAssembly()');assert.equal(calls.length,5,'hidden window: paused');
 sandbox.document.hidden=false;now+=1800;await run('pollAssembly()');assert.equal(calls.length,6,'visible again: resumes');
 console.log('polling tests passed');
})().catch(e=>{console.error(e);process.exit(1)});
