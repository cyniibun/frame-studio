const fs=require('fs'),vm=require('vm'),assert=require('assert');
// A folder mapped to an aesthetic files its banks there; everything else is unchanged.
const source=fs.readFileSync('ui/app.js','utf8').split('(async()=>{hydrate();')[0];
const node=()=>({innerHTML:'',textContent:'',classList:{add(){},remove(){}},addEventListener(){}});
const context=vm.createContext({document:{querySelector:node,querySelectorAll:()=>[]},window:{},setTimeout,clearTimeout});
vm.runInContext(source,context);
const run=code=>Array.from(vm.runInContext(code,context));
const fuji="'/Volumes/Drive/_LONDON/instax/full copy/100_FUJI/SCF0003.MP4'";
assert.deepEqual(run(`folderCategories(${fuji},'100 FUJI')`),['Full copy','100 FUJI'],'before: named after its folders');
vm.runInContext(`bankAesthetics={'/Volumes/Drive/_LONDON/instax/full copy':'!LONDON'}`,context);
assert.deepEqual(run(`folderCategories(${fuji},'100 FUJI')`),['LONDON','100 FUJI'],'mapped folder files under the aesthetic');
assert.deepEqual(run(`folderCategories('/Volumes/Drive/_LONDON/instax/full copy/x.mp4','')`),['LONDON','General']);
assert.deepEqual(run(`folderCategories('/Volumes/Drive/_LONDON/instax/full copy 2/x.mp4','')`),['Instax','Full copy 2'],'sibling folder with a similar name is not matched');
assert.deepEqual(run(`folderCategories('/Volumes/Drive/Library/!vlogs/trip/a.mp4','')`),['Vlogs','Trip'],'garage folders unchanged');
// Newest first sections by export time; clips of one export keep scene order; undated clips go last.
vm.runInContext(`bankClips=[{id:'a',created:100},{id:'b',created:300},{id:'c'},{id:'d',created:300},{id:'e',created:200}]`,context);
const order=sort=>run(`bankSort='${sort}';sortBankClips(bankClips).map(c=>c.id)`);
assert.deepEqual(order('newest'),['b','d','e','a','c']);
assert.deepEqual(order('oldest'),['a','e','b','d','c']);
assert.deepEqual(order('source'),['a','b','c','d','e']);
assert.equal(vm.runInContext(`bankDayLabel(Date.now()/1000).startsWith('Today')`,context),true);
assert.equal(vm.runInContext(`bankDayLabel(null)`,context),'Date unknown');
console.log('bank aesthetics tests passed');
