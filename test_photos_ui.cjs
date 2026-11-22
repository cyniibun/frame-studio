const fs=require('fs'),vm=require('vm'),assert=require('assert');
const app=fs.readFileSync('ui/app.js','utf8');
const helpers=app.split('\n').filter(line=>/^const (esc|clean)=/.test(line)).join('\n');
const source=fs.readFileSync('ui/photos.js','utf8');
const sandbox={console,Date,frameConfig:{library_name:'Frame Library'}};
vm.createContext(sandbox);vm.runInContext(helpers+'\n'+source,sandbox);
const run=code=>vm.runInContext(code,sandbox);

// Only chosen banks contribute, each photo once, in bank order.
sandbox.photos=[{id:'a',bank_id:'b1'},{id:'b',bank_id:'b2'},{id:'c',bank_id:'b1'},{id:'a',bank_id:'b1'}];
assert.deepEqual(Array.from(run(`assemblyPhotoIDs(photos,new Set(['b1']))`)),['a','c']);
assert.deepEqual(Array.from(run(`assemblyPhotoIDs(photos,new Set())`)),[]);

// Banks are grouped under readable aesthetic names and escaped.
sandbox.banks=[{id:'b1',name:'<trip>',aesthetic:'!london',photo_ids:['a','c']},{id:'b2',name:'cars',aesthetic:'!car_sets',photo_ids:['b']}];
const markup=run(`photoBankOptions(banks,new Set(['b2']))`);
assert(markup.includes('London')&&markup.includes('Car sets'),'aesthetic headings');
assert(markup.indexOf('Car sets')<markup.indexOf('London'),'aesthetics sorted');
assert(markup.includes('&lt;trip&gt;')&&!markup.includes('<trip>'),'names escaped');
assert(/data-photo-bank="b2"[^>]*checked/.test(markup),'chosen bank checked');
assert(markup.includes('2 photos')&&markup.includes('1 photo<'),'counts with plural');
assert(markup.includes('photo/a/thumb'),'cover thumbnail');

// Progress shows stage, a real count only when there is a denominator, and elapsed time.
assert.equal(run(`photoImportProgressText({stage:'Copying photos',done:2,total:3,started_at:100},104.6)`),'Copying photos · 2 / 3 · 4s elapsed');
assert.equal(run(`photoImportProgressText({stage:'Finding photos',done:0,total:0,started_at:100},101)`),'Finding photos · 1s elapsed');

// Dialog content: copy choices only when something is copied.
const copying=run(`photoImportForm({in_place:1,copy:3,skipped:2,aesthetics:['!london'],suggested_name:'Trip'})`);
assert(copying.includes('3 to copy to Frame Library · 1 already in library · 2 skipped'));
assert(copying.includes('name="aesthetic"')&&copying.includes('New aesthetic…')&&copying.includes('name="trash_source"'));
assert(copying.includes('value="Trip"'));
const inPlace=run(`photoImportForm({in_place:4,copy:0,skipped:0,aesthetics:[],suggested_name:'x'})`);
assert(!inPlace.includes('name="aesthetic"')&&!inPlace.includes('name="trash_source"'));
assert(source.includes("createElement('dialog')"),'import UI is a styled <dialog>');
console.log('photos UI tests passed');
