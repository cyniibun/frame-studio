const fs=require('fs'),vm=require('vm'),assert=require('assert');
const nodes=new Map();
const node=selector=>{if(!nodes.has(selector))nodes.set(selector,{innerHTML:'',textContent:'',classList:{add(){},remove(){}},addEventListener(){}});return nodes.get(selector)};
const source=fs.readFileSync('ui/app.js','utf8').split('(async()=>{hydrate();')[0];
const context=vm.createContext({document:{querySelector:node,querySelectorAll:()=>[]},window:{},setTimeout,clearTimeout});
vm.runInContext(source,context);
vm.runInContext(`detail={boards:['board.jpg'],cover:'/token/thumb/source/2',scenes:[{excluded:true,title:'HIDDEN INTRO',start:0,end:1},{excluded:false,title:'INCLUDED MOMENT',start:1,end:4,reason:'Complete action'}]};renderDetailContent();`,context);
const html=node('#detail-content').innerHTML;
assert(!html.includes('HIDDEN INTRO'));
assert(html.includes('INCLUDED MOMENT'));
assert(html.includes('data-scene="1"'));
assert(html.includes('/token/thumb/source/1'));
vm.runInContext(`detail.scenes=[{excluded:true,title:'HIDDEN INTRO'}];renderDetailContent();`,context);
assert(node('#detail-content').innerHTML.includes('No included scenes'));
console.log('Excluded cards hidden; original preview indexes retained; empty state works.');
assert.deepEqual(JSON.parse(vm.runInContext('JSON.stringify(logPosition({scrollTop:100,scrollHeight:1000,clientHeight:200}))',context)),{top:100,follow:false});
assert.deepEqual(JSON.parse(vm.runInContext('JSON.stringify(logPosition({scrollTop:800,scrollHeight:1000,clientHeight:200}))',context)),{top:800,follow:true});
console.log('Log scroll preserves reading position and follows the bottom.');
let renderedLog={scrollTop:100,scrollHeight:1000,clientHeight:200};
let renderedDetails={open:true};
let activityHTML="";
const activity=node('#activity');
nodes.set('#activity details',renderedDetails);nodes.set('#activity .log-output',renderedLog);
activity.querySelector=selector=>selector==='details'?renderedDetails:selector==='.log-output'?renderedLog:null;
Object.defineProperty(activity,'innerHTML',{set(value){activityHTML=value;renderedDetails={open:value.includes('<details open')};renderedLog={scrollTop:0,scrollHeight:2000,clientHeight:200};nodes.set('#activity details',renderedDetails);nodes.set('#activity .log-output',renderedLog)}});
vm.runInContext("status={phase:'running',running:true,logs:['new progress'],records:[]};renderActivity()",context);
assert.equal(renderedLog.scrollTop,100);
assert.equal(renderedDetails.open,true);
renderedLog.scrollTop=1800;
vm.runInContext('renderActivity()',context);
assert.equal(renderedLog.scrollTop,2000);
console.log('Activity refresh preserves manual position, open details, and tail-following.');
vm.runInContext("restoreRunningQueue({running:true,records:[{source:'/media/movies/film.mp4',video:'film.mp4',profile:'movie_edit'}]})",context);
assert.equal(vm.runInContext('root',context),'/media/movies');
assert.equal(vm.runInContext('view',context),'queue');
assert.equal(vm.runInContext("selected.has('/media/movies/film.mp4')",context),true);
console.log('Reload recovers the active queue without stopping its worker.');

vm.runInContext("status={phase:'stopped',running:false,logs:[],records:[],resume:{root:'/media',videos:['/media/a.mp4','/media/sub/b.mp4'],profile:'auto',device:'mps',modes:{'/media/a.mp4':'movie_edit','/media/sub/b.mp4':'scenepack'}}};renderActivity();restoreRunningQueue(status)",context);
assert(activityHTML.includes('Resume queue'));
assert.equal(vm.runInContext('selected.size',context),2);
assert.equal(vm.runInContext('root',context),'/media');
assert.equal(vm.runInContext('device',context),'mps');
assert.equal(vm.runInContext("overrides['/media/sub/b.mp4']",context),'scenepack');
console.log('Stopped queue exposes Resume and restores the full saved selection and settings.');
assert.deepEqual(JSON.parse(vm.runInContext(`JSON.stringify(groupingProgress(['2200 shots detected; grouping conversations is a separate step.','Local AI grouping: shots 552–563…','Local AI grouping: shots 564–575…','AI response: 400 tokens, 30s'], 'film'))`,context)),{total:2200,done:564,batches:184,completed:47,percent:26});
assert.equal(vm.runInContext("groupingProgress(['Local AI grouping: shots 2184–2195…','Local AI grouping: shots 2196–2199…','AI response: 400 tokens, 30s','AI response: 300 tokens, 20s'],'film').done",context),2200);
assert.equal(vm.runInContext("groupingProgress(['Building a small preview…'],'other')",context),null);
console.log('Grouping progress includes resumed work, concurrent completions and the short final batch.');
assert.deepEqual(JSON.parse(vm.runInContext("JSON.stringify(folderCategories('/Volumes/Drive/Library/!sports/american_football/a.mp4','old'))",context)),['Sports','American football']);
assert.deepEqual(JSON.parse(vm.runInContext("JSON.stringify(folderCategories('/Volumes/Drive/Library/!sports/football_manager_reactions/a.mp4','old'))",context)),['Sports','Football manager reactions']);
vm.runInContext("category='Sports';subcategory='All';search='';",context);
assert.equal(vm.runInContext("libraryMatches({parent:'Sports',child:'American football',name:'a'})",context),true);
assert.equal(vm.runInContext("libraryMatches({parent:'Movies',child:'Drama',name:'a'})",context),false);
vm.runInContext("subcategory='Football manager reactions'",context);
assert.equal(vm.runInContext("libraryMatches({parent:'Sports',child:'American football',name:'a'})",context),false);
assert.equal(vm.runInContext("libraryMatches({parent:'Sports',child:'Football manager reactions',name:'a'})",context),true);
console.log('Folder filters narrow from parent collections to their child directories.');
assert.equal(vm.runInContext(`stageProgress({logs:['Transcribing original audio…','Transcribed through 30s'],records:[]},{source:'x'}).stage`,context),'transcribing');
assert.equal(vm.runInContext(`stageProgress({logs:['PROGRESS {"stage":"transcribing","done":30,"total":120}'],records:[]},{source:'x'}).percent`,context),25);
assert.equal(vm.runInContext(`stageProgress({logs:['PROGRESS {"stage":"exporting","done":3,"total":10}'],records:[]},{source:'x'}).stage`,context),'exporting');
assert.equal(vm.runInContext(`stageProgress({logs:['Exporting clip 52…'],records:[]},{source:'x',scenes:350,export_status:'processing'}).done`,context),50);
assert.equal(vm.runInContext(`stageProgress({logs:[],phase:'complete',records:[]},{source:'x',scenes:10,export_status:'complete'}).stage`,context),'complete');
console.log('Stage progress follows transcription, grouping, export and completion.');
vm.runInContext("bankClips=[{id:'a',title:'Night drive',source_name:'Film',parent:'Sports',child:'Football'},{id:'b',title:'Stage',source_name:'Show',parent:'Girliepop',child:'Tate'}];bankCollections=[{id:'one',name:'Review',clips:['a','offline']}];bankCollection='one';bankParent='All';bankChild='All';bankSearch='';",context);
assert.equal(vm.runInContext('bankResults().length',context),1);
assert.equal(vm.runInContext('missingCollectionClips()',context),1);
vm.runInContext("bankCollection='all';bankParent='Girliepop';bankSearch='stage'",context);
assert.equal(vm.runInContext('bankResults()[0].id',context),'b');
console.log('Clip bank filters collection membership, source folders and search; missing members stay visible as a count.');
vm.runInContext("bankCollections=[{id:'first',name:'First',clips:[]},{id:'second',name:'Second',clips:[]}];bankSelected=new Set(['a']);bankCollection='all';renderBankSelection()",context);
if(node('#bank-target').onchange)node('#bank-target').onchange({target:{value:'second'}});
vm.runInContext("bankSelected.add('b');renderBankSelection()",context);
assert(node('#bank-selection').innerHTML.includes('value="second" selected'));
console.log('Destination collection survives changes to clip selection.');
vm.runInContext("bankClips=[{id:'a',source_id:'source1',source_name:'Film one',title:'A'},{id:'b',source_id:'source1',source_name:'Film one',title:'B'}];bankSource='all';bankCollection='all';bankParent='All';bankChild='All';bankSearch='';",context);
assert.equal(vm.runInContext('sourceBanks()[0].count',context),2);
vm.runInContext("bankClips.push({id:'c',source_id:'source2',source_name:'Film two',title:'C'});bankSource='source2'",context);
assert.equal(vm.runInContext('sourceBanks().length',context),2);
assert.equal(vm.runInContext('bankResults()[0].id',context),'c');
console.log('Every exported source automatically forms a bank without creating a manual collection.');

vm.runInContext(`bankLoaded=true;
bankClips=[{id:'a',source_id:'source1',source_name:'Film one',title:'A',parent:'Sports',child:'Football',duration:1},
{id:'b',source_id:'source2',source_name:'Film two',title:'B',parent:'Music',child:'Live',duration:2}];
bankCollections=[{id:'one',name:'Review',clips:['b']}];bankSource='source1';bankCollection='all';bankParent='Sports';bankChild='Football';bankSearch='A';renderBank();`,context);
assert(!node('#main').innerHTML.includes('data-bank-parent="Music"'), 'Folders from other banks should stay out of this bank’s filters');
node('#bank-collection').onchange({target:{value:'one'}});
assert(node('#bank-grid').innerHTML.includes('data-bank-preview="b"'), 'Opening a collection should clear the previous bank’s filters');

vm.runInContext(`bankClips=[
 {id:'dance',title:'Touchdown',source_name:'Highlights',parent:'Sports',child:'Football',tags:['nfl','celebration dance']},
 {id:'play',title:'Run',source_name:'Highlights',parent:'Sports',child:'Football',tags:['nfl','football play']}
];bankCollection='all';bankSource='all';bankParent='All';bankChild='All';bankSearch='';bankTag='celebration dance';`,context);
assert.equal(vm.runInContext("bankResults().map(c=>c.id).join(',')",context),'dance');
vm.runInContext("bankTag='';bankSearch='football play'",context);
assert.equal(vm.runInContext("bankResults().map(c=>c.id).join(',')",context),'play');
vm.runInContext(`bankClips=[
 {id:'tagged',title:'Touchdown',source_name:'Celebration compilation',tags:['Celebration dance']},
 {id:'title-only',title:'Celebration',source_name:'Celebration compilation'},
 {id:'source-only',title:'Replay',source_name:'Celebration compilation',tags:['football play']}
];bankCollection='all';bankSource='all';bankParent='All';bankChild='All';bankTag='';`,context);
const searchBank=query=>vm.runInContext(`bankSearch=${JSON.stringify(query)};bankResults().map(c=>c.id).join(',')`,context);
assert.equal(searchBank('celebration'),'tagged,title-only,source-only');
assert.equal(searchBank(' TAG: Celebration '),'tagged');
assert.equal(searchBank('tag:football play'),'source-only');
assert.equal(searchBank('tag:compilation'),'');

vm.runInContext(`view='bank';bankSelected=new Set(['selected-a','selected-b']);bankTagJob={phase:'idle'};bankTagRequest=false;
let taggingRequest;
changeBankTagJob=(route,data)=>{taggingRequest={route,data}};
renderBankSelection();`,context);
assert(node('#bank-selection').innerHTML.includes('Auto-tag selected'));
node('#auto-tag-selected').onclick();
assert.equal(vm.runInContext('JSON.stringify(taggingRequest)',context),'{"route":"bank/tag-job","data":{"clips":["selected-a","selected-b"]}}');
vm.runInContext("bankTagJob={phase:'running'};renderBankTagJob()",context);
assert.equal(node('#auto-tag-selected').disabled,true);
assert(node('#bank-selection').innerHTML.includes('Transcribe selected'));
assert(node('#bank-selection').innerHTML.includes('Delete selected'));
node('#transcribe-bank-selected').onclick();
assert.equal(vm.runInContext('JSON.stringify(taggingRequest)',context),'{"route":"bank/transcribe-selected","data":{"clips":["selected-a","selected-b"]}}');
