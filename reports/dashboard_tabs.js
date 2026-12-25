// Extra tabs. dashboard.py puts this inside the page script, after el/card/table/tile and views.
const M=D.bars||{dates:[],s:{}};                       // s[symbol] = [open,high,low,close,volume,delivery%]
const saved=(()=>{try{return JSON.parse(localStorage.getItem('nse-settings'))||{}}catch(e){return {}}})();
const cfg=Object.assign({fast:20,slow:50,days:3,spike:2,near:0,sym:'',range:126,osc:'RSI'},saved);
const keep=()=>{try{localStorage.setItem('nse-settings',JSON.stringify(cfg))}catch(e){}};
function series(sym){ // days the share actually traded
  const s=M.s[sym];if(!s)return [];
  return M.dates.map((d,i)=>({d,o:s[0][i],h:s[1][i],l:s[2][i],c:s[3][i],v:s[4][i],p:s[5][i]})).filter(b=>b.c!=null);
}
function ema(a,n){const k=2/(n+1);let e=a[0];return a.map(x=>e=x*k+e*(1-k))}
function rsi(a,n=14){let up=0,dn=0;return a.map((x,i)=>{if(!i)return null;const ch=x-a[i-1],m=Math.min(i,n);
  up+=(Math.max(ch,0)-up)/m;dn+=(Math.max(-ch,0)-dn)/m;return i<n?null:dn?100-100/(1+up/dn):100})}
const median=a=>{const s=[...a].sort((x,y)=>x-y);return s.length?s[s.length>>1]:0};
const volX=(b,i=b.length-1)=>{const m=median(b.slice(Math.max(0,i-20),i).map(x=>x.v));return m?b[i].v/m:0};
const r1=x=>Math.round(x*10)/10;
const pct=(b,i=b.length-1)=>i?r1(100*(b[i].c/b[i-1].c-1)):0;
const all=fn=>Object.keys(M.s).map(s=>{const b=series(s);return b.length>60?fn(s,b):null}).filter(Boolean);
function openChart(sym){cfg.sym=sym;keep();history.replaceState(null,'','#chart');show('chart')}
function linked(data,key){ // table whose rows open the chart
  const t=table(data,key);
  t.querySelectorAll('tbody tr').forEach(tr=>{const s=tr.cells[0].textContent;if(M.s[s]){tr.style.cursor='pointer';tr.title='Open chart';tr.onclick=()=>openChart(s)}});
  return t;
}
function setting(label,key,min,max,step=1){
  const i=el('input',{type:'number',value:cfg[key],min,max,step,ariaLabel:label});i.style.width='90px';
  i.onchange=()=>{const v=+i.value;if(v>=min&&v<=max){cfg[key]=v;keep();show(location.hash.slice(1))}};
  return el('label',{className:'mute'},label+' ',i,' ');
}
const note=t=>el('p',{className:'mute',textContent:t});

views.breakout=['52-week',()=>{
  const rows=all((s,b)=>{const past=b.slice(-252,-1),x=b[b.length-1];
    if(past.length<200)return null;
    const hi=Math.max(...past.map(p=>p.h)),lo=Math.min(...past.map(p=>p.l)),m=cfg.near/100;
    const side=x.c>hi*(1-m)?'BUY':x.c<lo*(1+m)?'SELL':null;
    return side&&{Symbol:s,Side:side,Close:x.c,'52w level':side==='BUY'?hi:lo,'Change %':pct(b),'Volume x':r1(volX(b)),'Delivery %':x.p}});
  rows.sort((a,b)=>b['Volume x']-a['Volume x']);
  return [filterBox(),setting('Also show within % of the level','near',0,10,0.5),
    note('BUY: closed above the highest price of the previous 52 weeks. SELL: closed below the lowest. Click a row for its chart.'),
    card('Breakouts up ('+rows.filter(r=>r.Side==='BUY').length+')',linked(rows.filter(r=>r.Side==='BUY'))),
    card('Breakdowns ('+rows.filter(r=>r.Side==='SELL').length+')',linked(rows.filter(r=>r.Side==='SELL')))];
}];

views.ema=['EMA cross',()=>{
  const rows=all((s,b)=>{if(b.length<cfg.slow+10)return null;
    const c=b.map(x=>x.c),f=ema(c,cfg.fast),sl=ema(c,cfg.slow),n=c.length-1,up=f[n]>sl[n];
    let ago=0;while(ago<cfg.days&&(f[n-ago-1]>sl[n-ago-1])===up)ago++;
    if(ago>=cfg.days)return null;
    const vx=r1(volX(b,n-ago)),r=rsi(c)[n],x=b[n];
    const good=vx>=1.5&&(up?x.c>f[n]&&r<75:x.c<f[n]&&r>25);
    return {Symbol:s,Side:up?'BUY':'SELL',Good:good?'yes':'',Close:x.c,'Days ago':ago,'Volume x on cross':vx,RSI:Math.round(r),'Delivery %':x.p}});
  rows.sort((a,b)=>b.Good.localeCompare(a.Good)||b['Volume x on cross']-a['Volume x on cross']);
  return [filterBox(),setting('Fast EMA','fast',2,100),setting('Slow EMA','slow',5,200),setting('Crossed within days','days',1,20),
    note('Good = crossed on 1.5x volume or more, price on the right side of the fast EMA and RSI not stretched. Click a row for its chart.'),
    ...(cfg.fast>=cfg.slow?[note('Fast EMA must be smaller than slow EMA.')]:[
    card('Bullish crosses',linked(rows.filter(r=>r.Side==='BUY'))),card('Bearish crosses',linked(rows.filter(r=>r.Side==='SELL')))])];
}];

views.volume=['Volume spikes',()=>{
  const rows=all((s,b)=>{const x=b[b.length-1],v=volX(b);
    return v>=cfg.spike&&{Symbol:s,'Volume x':r1(v),'Change %':pct(b),Close:x.c,'Delivery %':x.p,Shares:x.v}});
  rows.sort((a,b)=>b['Volume x']-a['Volume x']);
  return [filterBox(),setting('At least (times usual volume)','spike',1,20,0.5),
    note('Usual volume is the median of the previous 20 days. High delivery % means more shares were kept, not traded back the same day.'),
    card(rows.length+' shares',linked(rows))];
}];

views.money=['Institutions',()=>{
  const flows=D.flows||[],deals=D.deals||[];
  const buys=k=>deals.filter(r=>r.Buyer===k&&r.Side==='BUY');
  return [filterBox(),
    el('div',{className:'tiles'},...flows.map(f=>tile((f.category==='DII'?'Domestic (DII)':'Foreign (FII/FPI)')+' net, Rs crore',
      (+f.netValue>0?'+':'')+f.netValue,f.date+' | bought '+f.buyValue+', sold '+f.sellValue))),
    note('The tiles are the whole market. Per share, NSE only names buyers in bulk and block deals. "Foreign" and "Institution" below are guessed from the name.'),
    card('Bought by a foreign-looking name',linked(buys('Foreign'))),
    card('Bought by a domestic institution',linked(buys('Institution'))),
    card('All bulk and block deals, newest first',linked(deals))];
}];

const COLORS={up:'--pos',down:'--neg',ink:'--ink',mute:'--mute',line:'--line'};
// Candlestick pattern that completes on bar i, judged against the move of the 5 bars before it.
function pattern(b,i){
  if(i<7)return null;
  const x=b[i],y=b[i-1],z=b[i-2],body=k=>Math.abs(k.c-k.o),range=x.h-x.l||1;
  const low=x.h-Math.max(x.o,x.c),under=Math.min(x.o,x.c)-x.l,fell=y.c<b[i-6].c,rose=y.c>b[i-6].c;
  if(fell&&z.c<z.o&&body(y)<body(z)*.4&&x.c>x.o&&x.c>(z.o+z.c)/2&&body(z)>(z.h-z.l)*.5)return ['Morning star',1];
  if(rose&&z.c>z.o&&body(y)<body(z)*.4&&x.c<x.o&&x.c<(z.o+z.c)/2&&body(z)>(z.h-z.l)*.5)return ['Evening star',-1];
  if(fell&&y.c<y.o&&x.c>x.o&&x.o<=y.c&&x.c>=y.o&&body(x)>body(y))return ['Bullish engulfing',1];
  if(rose&&y.c>y.o&&x.c<x.o&&x.o>=y.c&&x.c<=y.o&&body(x)>body(y))return ['Bearish engulfing',-1];
  if(fell&&under>=2*body(x)&&low<=body(x)&&body(x)>range*.08)return ['Hammer',1];
  if(rose&&low>=2*body(x)&&under<=body(x)&&body(x)>range*.08)return ['Shooting star',-1];
  return null;
}
// Swing highs and lows (5 days each side), and the first day a close went through each on volume.
function swings(b){
  const out=[];
  for(let j=5;j<b.length-5;j++){
    const near=b.slice(j-5,j+6);
    for(const [key,dir] of [['h',1],['l',-1]]){
      const price=b[j][key];
      if(price!==(dir>0?Math.max(...near.map(k=>k.h)):Math.min(...near.map(k=>k.l))))continue;
      let brk=null;
      for(let k=j+6;k<b.length;k++)if(dir*(b[k].c-price)>0){brk=k;break}
      out.push({price,at:j,dir,brk:brk!=null&&volX(b,brk)>=1.5?brk:null});
    }
  }
  return out;
}
// Nearest price zones around the last close; pivots within 1.5% count as one zone.
function zones(pivots,last){
  const z=[];
  for(const p of [...pivots].sort((a,c)=>a.price-c.price)){
    const t=z[z.length-1];
    if(t&&p.price/t.price-1<.015){t.price=(t.price*t.n+p.price)/(t.n+1);t.n++}else z.push({price:p.price,n:1});
  }
  const strong=z.filter(k=>k.n>1),use=a=>a.length?a:z;
  return {res:use(strong.filter(k=>k.price>last)).filter(k=>k.price>last).slice(0,2),
    sup:use(strong.filter(k=>k.price<=last)).filter(k=>k.price<=last).slice(-2)};
}
function drawChart(box,sym){
  const full=series(sym);box.replaceChildren();
  if(!full.length){box.append(note('No chart data for '+(sym||'this symbol')+'. Shares under Rs 10 crore a day are left out.'));return}
  const close=full.map(b=>b.c),n=Math.min(cfg.range,full.length),from=full.length-n,cut=a=>a.slice(from),b=cut(full);
  const e1=cut(ema(close,cfg.fast)),e2=cut(ema(close,cfg.slow));
  const vavg=cut(full.map((x,i)=>median(full.slice(Math.max(0,i-20),i).map(y=>y.v))));
  const rs=cut(rsi(close));let osc=rs,sig=null;
  if(cfg.osc==='MACD'){const slow=ema(close,26),m=ema(close,12).map((v,i)=>v-slow[i]);osc=cut(m);sig=cut(ema(m,9))}
  const pats=cut(full.map((x,i)=>pattern(full,i)));
  const year=full.slice(-252),pivots=swings(year),shift=full.length-year.length-from;
  const last=full[full.length-1].c,zn=zones(pivots,last);
  const breaks={};pivots.forEach(p=>{if(p.brk!=null&&p.brk+shift>=0)breaks[p.brk+shift]={dir:p.dir,price:p.price}});
  const css=getComputedStyle(document.documentElement),col=k=>css.getPropertyValue(COLORS[k]||k).trim();
  const W=Math.max(box.clientWidth,320),H=560,R=64,dpr=devicePixelRatio||1;
  const cv=el('canvas',{width:W*dpr,height:H*dpr,ariaLabel:'Price, volume and '+cfg.osc+' chart of '+sym});
  cv.style.width=W+'px';cv.style.height=H+'px';cv.style.touchAction='pan-y';
  const info=el('div',{className:'mute'}),wrap=el('div',{},cv),tip=el('div',{className:'tip',hidden:true}),
    vl=el('div',{className:'cross',hidden:true}),hl=el('div',{className:'cross',hidden:true});
  wrap.style.position='relative';vl.style.cssText='top:0;width:1px;height:'+H+'px';hl.style.cssText='left:0;height:1px;width:'+(W-R)+'px';
  wrap.append(vl,hl,tip);box.append(info,wrap);
  const g=cv.getContext('2d');g.scale(dpr,dpr);g.font='11px system-ui';
  const step=(W-R)/n,X=i=>i*step+step/2,fmt=v=>v>=1e7?(v/1e7).toFixed(1)+' cr':v>=1e5?(v/1e5).toFixed(1)+' L':v.toFixed(Math.abs(v)<100?1:0);
  const panel=(title,top,h,lo,hi)=>{const Y=v=>top+h-(v-lo)/((hi-lo)||1)*h;g.strokeStyle=col('line');g.fillStyle=col('mute');g.lineWidth=1;
    for(const v of [lo,(lo+hi)/2,hi]){g.beginPath();g.moveTo(0,Y(v));g.lineTo(W-R,Y(v));g.stroke();g.fillText(fmt(v),W-R+4,Y(v)+4)}
    g.fillText(title,4,top+10);return Y};
  const line=(a,Y,color)=>{g.strokeStyle=color;g.lineWidth=1.6;g.beginPath();let on=false;
    a.forEach((v,i)=>{if(v==null)return;on?g.lineTo(X(i),Y(v)):g.moveTo(X(i),Y(v));on=true});g.stroke()};
  const lo=Math.min(...b.map(x=>x.l),...e1,...e2),hi=Math.max(...b.map(x=>x.h),...e1,...e2),pad=(hi-lo)*.06;
  const Y=panel('Price',8,320,lo-pad,hi+pad);
  b.forEach((x,i)=>{const k=col(x.c>=x.o?'up':'down');g.strokeStyle=g.fillStyle=k;g.lineWidth=1;
    g.beginPath();g.moveTo(X(i),Y(x.h));g.lineTo(X(i),Y(x.l));g.stroke();
    g.fillRect(X(i)-step*.35,Y(Math.max(x.o,x.c)),step*.7,Math.max(1,Math.abs(Y(x.o)-Y(x.c))))});
  line(e1,Y,'#c98500');line(e2,Y,'#8b5cf6');
  for(const [list,name,color] of [[zn.res,'Resistance','down'],[zn.sup,'Support','up']])for(const z of list){
    if(z.price<lo-pad||z.price>hi+pad)continue;
    g.strokeStyle=g.fillStyle=col(color);g.lineWidth=1;g.setLineDash([6,4]);g.beginPath();g.moveTo(0,Y(z.price));g.lineTo(W-R,Y(z.price));g.stroke();g.setLineDash([]);
    g.fillText(name+' '+z.price.toFixed(1)+(z.n>1?' ('+z.n+' touches)':''),50,Y(z.price)-3)}
  const tri=(x,y,dir,color)=>{g.fillStyle=col(color);g.beginPath();g.moveTo(x,y);g.lineTo(x-4,y+7*dir);g.lineTo(x+4,y+7*dir);g.fill()};
  b.forEach((x,i)=>{const p=pats[i],k=breaks[i];
    if(p)tri(X(i),p[1]>0?Y(x.l)+3:Y(x.h)-3,p[1],p[1]>0?'up':'down');
    if(k){g.fillStyle=col(k.dir>0?'up':'down');g.font='bold 11px system-ui';
      g.fillText(k.dir>0?'B\u2191':'B\u2193',X(i)-6,k.dir>0?Y(x.h)-12:Y(x.l)+20);g.font='11px system-ui'}});
  const V=panel('Volume',350,90,0,Math.max(...b.map(x=>x.v)));
  b.forEach((x,i)=>{g.fillStyle=col(x.c>=x.o?'up':'down');g.fillRect(X(i)-step*.35,V(x.v),step*.7,440-V(x.v))});
  line(vavg,V,col('ink'));
  const vals=[...osc,...(sig||[])].filter(v=>v!=null);
  const O=panel(cfg.osc,462,90,cfg.osc==='RSI'?0:Math.min(...vals),cfg.osc==='RSI'?100:Math.max(...vals));
  line(osc,O,col('up'));if(sig)line(sig,O,'#c98500');
  const rows=i=>{const x=b[i],p=pats[i],k=breaks[i],prev=full[from+i-1];return [x.d,
    'Open '+x.o,'High '+x.h,'Low '+x.l,'Close '+x.c+(prev?' ('+r1(100*(x.c/prev.c-1))+'%)':''),
    'Volume '+x.v.toLocaleString('en-IN')+(vavg[i]?' ('+r1(x.v/vavg[i])+'x)':''),x.p!=null?'Delivery '+x.p+'%':'',
    'EMA'+cfg.fast+' '+e1[i].toFixed(1),'EMA'+cfg.slow+' '+e2[i].toFixed(1),rs[i]!=null?'RSI '+Math.round(rs[i]):'',
    p?(p[1]>0?'Bullish: ':'Bearish: ')+p[0]:'',k?(k.dir>0?'Broke resistance ':'Broke support ')+k.price:''].filter(Boolean)};
  cv.onpointermove=ev=>{const i=Math.max(0,Math.min(n-1,Math.floor(ev.offsetX/step))),y=ev.offsetY;
    tip.textContent=rows(i).join('\n');tip.hidden=vl.hidden=hl.hidden=false;
    vl.style.left=X(i)+'px';hl.style.top=y+'px';
    tip.style.left=(X(i)>W/2?X(i)-190:X(i)+14)+'px';tip.style.top=Math.max(0,Math.min(y,H-240))+'px'};
  cv.onpointerleave=()=>tip.hidden=vl.hidden=hl.hidden=true;
  info.textContent=sym+'  |  triangles = candle patterns, B = break of support or resistance on 1.5x volume. Move the mouse over the chart for values.';
  const x=full[full.length-1],high=Math.max(...year.map(y=>y.h)),r=rsi(close).pop(),f=e1[n-1],s=e2[n-1];
  const recent=[];for(let i=n-1;i>=0&&i>=n-10;i--){if(breaks[i])recent.push(b[i].d+': broke '+(breaks[i].dir>0?'resistance ':'support ')+breaks[i].price+' on volume');
    if(pats[i])recent.push(b[i].d+': '+pats[i][0]+(/^B(ull|ear)/.test(pats[i][0])?'':pats[i][1]>0?' (bullish)':' (bearish)'))}
  box.append(el('ul',{},...[
    'Trend: price '+(x.c>f?'above':'below')+' EMA'+cfg.fast+', which is '+(f>s?'above':'below')+' EMA'+cfg.slow+'.',
    'Support: '+(zn.sup.length?zn.sup[zn.sup.length-1].price.toFixed(1):'none found')+'. Resistance: '+(zn.res.length?zn.res[0].price.toFixed(1):'none above (at highs)')+'.',
    'Volume: '+r1(volX(full))+'x the usual level'+(x.p!=null?', delivery '+x.p+'%':'')+'.',
    'RSI '+Math.round(r)+(r>70?' (stretched up)':r<30?' (stretched down)':'')+'; '+r1(100*(high/x.c-1))+'% below the 52-week high.',
    'Last 10 days: '+(recent.join('; ')||'no pattern or break')+'.'
  ].map(t=>el('li',{textContent:t}))),note('Daily candles, corrected for splits and bonuses. Patterns and lines are found by simple rules and have not been backtested. Enter trades on the 15-minute chart.'));
}
// Live: live_board.py rewrites live.js next to this file; reload it every 30 seconds.
let liveTab='summary';
const ORDER=['OPEN','TARGET','SL','TOUCHED','CLOSED PAST','WAITING','CLOSED','NO','SKIPPED'];
const rank=s=>ORDER.findIndex(k=>s.startsWith(k));
const shade=s=>s.startsWith('TARGET')?'var(--pos)':s.startsWith('SL')?'var(--neg)':s.startsWith('TOUCHED')?'var(--warn)':'';
function liveRender(box){
  const L=window.LIVE;
  if(!L||(L.day!==D.session&&!L.replay)){box.replaceChildren(note('No live data for '+D.session+' yet. On the PC, the live board starts at 09:16 on market days. This tab does not update in a copy opened on your phone.'));return}
  const rows=L.rows.filter(r=>r.tab===liveTab).map(({tab,...r})=>r).sort((a,b)=>rank(a.Status)-rank(b.Status));
  const is=k=>r=>r.Status.startsWith(k);
  const tests={Triggered:r=>r.Signal!=='-','Targets hit':is('TARGET'),'SL hit':is('SL'),'Still open':is('OPEN'),
    'Touched, waiting':is('TOUCHED'),'Opened past entry':is('SKIPPED')};
  const group='live-'+liveTab,listed=picked(group,rows,tests);
  const t=linked(listed,group);
  t.querySelectorAll('tbody tr').forEach(tr=>{const c=tr.cells[2];c.style.color=shade(c.textContent);c.style.fontWeight='600';
    if(c.textContent.startsWith('SKIPPED')){tr.style.background='rgba(128,128,128,.28)';tr.style.color='var(--mute)'}});
  const age=(Date.now()-new Date(L.updated.replace(' ','T')+'+05:30'))/60000;
  box.replaceChildren(
    el('p',{className:L.replay||age>5?'warn':'mute',textContent:(L.replay?'REPLAY of '+L.day+', not live. ':'')+
      'Updated '+L.updated+' IST'+(L.nifty==null?'':' | Nifty 50 '+(L.nifty>0?'+':'')+L.nifty+'%')+
      (!L.replay&&age>5?' | STALE: the live board has not updated for '+Math.round(age)+' minutes':'')}),
    el('div',{className:'tiles'},choose(group,'All',rows.length,'every tracked share',()=>liveRender(box)),
      ...Object.entries(tests).map(([k,test])=>choose(group,k,rows.filter(test).length,
        {Triggered:'15m close on 1.5x volume','Touched, waiting':'not a signal yet','Opened past entry':'grey rows: do not trade'}[k]||'',()=>liveRender(box)))),
    card((PICK[group]||'All')+': '+listed.length+' shares',t));
}
function liveLoad(box){
  const s=document.createElement('script');s.src='live.js?t='+Date.now();
  s.onload=s.onerror=()=>{s.remove();
    const a=document.activeElement;if(box.contains(a)&&(a.tagName==='INPUT'||a.tagName==='SELECT'))return;     // do not redraw under the user's hands
    liveRender(box)};
  document.head.append(s);
}
views.live=['Live',()=>{
  const box=el('div',{}),names={summary:'Summary',petalix:'Petalix',daytrader:'Day-trader'};
  const subs=el('nav',{},...Object.entries(names).map(([k,label])=>el('button',{textContent:label,ariaSelected:k===liveTab,
    onclick(){liveTab=k;[...subs.children].forEach(b=>b.ariaSelected=b===this);liveRender(box)}})));
  liveLoad(box);
  const timer=setInterval(()=>box.isConnected?liveLoad(box):clearInterval(timer),30000);
  return [subs,filterBox(),note('A signal needs a completed 15-minute close past Entry on 1.5x volume. VWAP, RSI and Nifty are extra checks: weigh them yourself. Stops count before targets. Paper trading only.'),box];
}];
views.sectors=['Sectors',()=>{
  const S=D.sectors||{},m=S.market||{};
  if(!m.Trend)return [note('Sector data was not available when this page was built.')];
  return [filterBox(),
    el('div',{className:'tiles'},tile('Market momentum',m.Trend,m.Shares+' shares'),tile('Middle share, 5 days',m['5 days %']+'%','20 days '+m['20 days %']+'%'),
      tile('Above 20-day EMA',m['Above 20 EMA %']+'%','of the market'),
      ...['UP','FLAT','DOWN'].map(k=>tile('Sectors '+k,S.rows.filter(r=>r.Trend===k).length))),
    note('UP: the middle share gained over 5 days and at least 55% are above their 20-day EMA. DOWN: it fell and no more than 45% are above. Otherwise FLAT. A BUY is marked AVOID when the market or its sector is DOWN, a SELL when either is UP. These rules have not been backtested.'),
    card('Sector momentum: trend at the last close, Today % live (NSE industry groups)',table(S.rows,'sectors')),
    card('NSE sector indices',table(S.indices,'indices'))];
}];
views.chart=['Chart',()=>{
  const names=Object.keys(M.s).sort();
  if(!cfg.sym||!M.s[cfg.sym])cfg.sym=(D.shortlist[0]||{}).Symbol||names[0]||'';
  const box=el('div',{}),pick=el('input',{value:cfg.sym,ariaLabel:'Symbol',placeholder:'Symbol'});pick.setAttribute('list','syms');
  pick.onchange=()=>{const s=pick.value.trim().toUpperCase();if(M.s[s]){cfg.sym=s;keep()}drawChart(box,s)};
  const choose=(label,key,opts)=>{const s=el('select',{ariaLabel:label},...opts.map(([v,t])=>el('option',{value:v,textContent:t,selected:cfg[key]==v})));
    s.onchange=()=>{cfg[key]=key==='range'?+s.value:s.value;keep();drawChart(box,cfg.sym)};return el('label',{className:'mute'},label+' ',s,' ')};
  setTimeout(()=>drawChart(box,cfg.sym));
  return [el('div',{},pick,' ',choose('Period','range',[[63,'3 months'],[126,'6 months'],[252,'1 year']]),
      choose('Indicator','osc',[['RSI','RSI'],['MACD','MACD']]),setting('Fast EMA','fast',2,100),setting('Slow EMA','slow',5,200)),
    el('datalist',{id:'syms'},...names.map(n=>el('option',{value:n}))),card('Chart',box)];
}];
