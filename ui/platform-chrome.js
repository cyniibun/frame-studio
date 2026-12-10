// Platform overlay chrome for the review feed: what TikTok, Reels and Shorts draw over a 9:16 video.
// Spec table dated 2026-12-09. TikTok is measured on a 1080x1920 frame (right rail 13% of width,
// caption block bottom 20%, top tabs 8%). Reels and Shorts values are APPROXIMATIONS, not measured.
const PLATFORM_CHROME={
  tiktok:{label:'TikTok',safe:{top:.08,bottom:.20,right:.13},tabs:['Following','For You'],activeTab:1,disc:true},
  reels:{label:'Reels',safe:{top:.10,bottom:.22,right:.12},tabs:['Reels','Friends'],activeTab:0,disc:false},
  shorts:{label:'Shorts',safe:{top:.08,bottom:.18,right:.14},tabs:['Shorts'],activeTab:0,disc:false}
};
const CHROME_ICONS={
  heart:'<svg viewBox="0 0 24 24" width="100%" height="100%"><path fill="currentColor" d="M12 21s-7.5-4.6-9.5-9.2C1.1 8.4 3 5 6.4 5c2 0 3.7 1.1 5.6 3.2C13.900 6.100 15.600 5 17.600 5 21 5 22.900 8.400 21.500 11.800 19.500 16.400 12 21 12 21z"/></svg>',
  comment:'<svg viewBox="0 0 24 24" width="100%" height="100%"><path fill="currentColor" d="M4 4h16a1 1 0 011 1v11a1 1 0 01-1 1H9l-5 4V5a1 1 0 011-1z"/></svg>',
  share:'<svg viewBox="0 0 24 24" width="100%" height="100%"><path fill="currentColor" d="M14 4l8 8-8 8v-5c-6 0-9.500 2-12 5 1-7 5-11 12-12V4z"/></svg>'
};
function chromeHTML(platform,meta){
  const spec=PLATFORM_CHROME[platform];
  if(!spec)return '';
  const {title='',hook=''}=meta||{};
  const s=spec.safe,pct=v=>(v*100).toFixed(1)+'%';
  const tabs=spec.tabs.map((t,i)=>`<span class="feed-chrome-tab${i===spec.activeTab?' on':''}">${esc(t)}</span>`).join('<i class="feed-chrome-dot"></i>');
  const rail=['heart','comment','share'].map(k=>`<span class="feed-chrome-icon">${CHROME_ICONS[k]}</span>`).join('')+(spec.disc?'<span class="feed-chrome-disc"></span>':'');
  return `<div class="feed-chrome feed-chrome-${platform}" aria-hidden="true" style="pointer-events:none" data-hook="${esc(hook)}">`+
    `<div class="feed-chrome-zone feed-chrome-top" data-safe-zone="top" style="height:${pct(s.top)}"><div class="feed-chrome-tabs">${tabs}</div></div>`+
    `<div class="feed-chrome-zone feed-chrome-right" data-safe-zone="right" style="width:${pct(s.right)};bottom:${pct(s.bottom)};top:${pct(s.top)}"><div class="feed-chrome-rail">${rail}</div></div>`+
    `<div class="feed-chrome-zone feed-chrome-bottom" data-safe-zone="bottom" style="height:${pct(s.bottom)};right:${pct(s.right)}"><div class="feed-chrome-caption"><b>@username</b><span>${esc(title)}</span></div></div>`+
  `</div>`;
}
