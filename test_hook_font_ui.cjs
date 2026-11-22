// Hook and lyric text in the live preview must be the size, weight and line pitch the export draws.
// libass sizes text so a font's Windows ascent+descent equals the ASS size and steps lines by that size;
// CSS sizes the em. test_assembly_render.HookFontMatchTests checks the heights against the font files.
const fs=require('fs'),vm=require('vm'),assert=require('assert');
const source=fs.readFileSync('ui/assembly.js','utf8'),css=fs.readFileSync('ui/assembly.css','utf8');
const page={console,setTimeout:()=>0,clearTimeout,setInterval:()=>0,document:{querySelector:()=>null,querySelectorAll:()=>[]},Date,structuredClone};
vm.createContext(page);vm.runInContext(source,page);
const run=code=>vm.runInContext(code,page);

// A real EB Garamond Bold ships, so the browser no longer fakes a wider bold than libass draws.
assert(/@font-face\{font-family:"EB Garamond";src:url\("fonts\/EBGaramond-Bold\.ttf"\);font-weight:700;font-display:swap\}/.test(css),'EB Garamond 700 uses the real Bold file');
assert(fs.existsSync('ui/fonts/EBGaramond-Bold.ttf'));
assert(fs.readFileSync('clipping_app.py','utf8').includes("'fonts/EBGaramond-Bold.ttf'"),'the backend serves the Bold file');

assert.equal(run(`assemblyFontHeight.eb_garamond`),1.437);
assert.equal(run(`assemblyFontHeight.tiktok`),1.36);

const stage={dataset:{}},node=()=>({style:{},dataset:{},closest:sel=>sel==='.assembly-canvas'?stage:null,pause(){},play:()=>Promise.resolve(),paused:true,readyState:0,getAttribute:()=>null});
const nodes={'#assembly-video':node(),'#assembly-live-audio':node(),'#assembly-live-hook':node(),'#assembly-live-lyrics':node(),'#assembly-preview-state':node()};
page.$=sel=>nodes[sel]||null;
run(`realPaintText=assemblyPaintText;assemblyLiveTime=()=>1;assemblyPaintText=()=>{};assemblyPaintFrameSurface=()=>{};
 assemblyDraft={id:'f',frames:300,sequence:[{clip_id:'a',in:0,frames:300,at:0}],hook:'gta 6 review: the vault has a solid 4am',hook_end:10,hook_size:60,hook_position:'middle',
  hook_style:{font:'eb_garamond',bold:true,invert:true},lyrics:false,lyric_style:{font:'tiktok'},lyric_size:46,lyric_position:'lower',reframe:'3:4',stretch:true,transition:'cut',film_bars:0,audio:{words:[],section:{start:0}}};
 assemblyPlaybackUpdate()`);
// 60 px at 1080 wide is 60/10.8 cqw of em in CSS; libass draws an em of 60/1.437 px.
assert.equal(nodes['#assembly-live-hook'].style.fontSize,`${60/10.8/1.437}cqw`);
assert.equal(nodes['#assembly-live-lyrics'].style.fontSize,`${46/10.8/1.36}cqw`);

// Line pitch: exactly the ASS size at 100% line spacing; size × 1.18 × spacing otherwise (assembly_worker.spaced_caption).
const painted=style=>{
 const props={};
 const el={dataset:{},style:{setProperty:(k,v)=>props[k]=v},innerHTML:''};
 const box={hidden:false,style:{},firstElementChild:{style:{setProperty(){}}}},fill={style:{}};
 Object.defineProperty(el,'firstElementChild',{get:()=>el.innerHTML?box:null});
 Object.defineProperty(el,'lastElementChild',{get:()=>fill});
 box.firstElementChild.textContent='';
 page.paintTarget=el;page.paintStyle={...run('assemblyStyleDefault'),...style};
 run(`realPaintText(paintTarget,'hook',paintStyle,1/10.8,'cqw',true)`);
 return {lineHeight:props['--assembly-line-height'],weight:el.style.fontWeight};
};
const eb=painted({font:'eb_garamond',bold:true,line_spacing:100});
assert(Math.abs(eb.lineHeight-1.437)<1e-9,`EB Garamond lines step by one ASS size (got ${eb.lineHeight} em)`);
assert.equal(eb.weight,700);
assert(Math.abs(painted({font:'eb_garamond',line_spacing:150}).lineHeight-1.18*1.5*1.437)<1e-9);
assert.equal(painted({font:'tiktok',line_spacing:100}).lineHeight,1.36);
assert.equal(painted({font:'unknown',line_spacing:100}).lineHeight,1);
console.log('Hook font size, weight and line pitch match the export');
