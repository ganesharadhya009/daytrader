"""One-file visual dashboard: Summary, Petalix and Day-trader tabs.

    python reports/dashboard.py --session 2026-12-28

Reads the CSVs that make_reports.py, shortlist.py and live_alerts.py write.
"""
import argparse
import json
import re
import sys
from pathlib import Path

import pandas as pd
import requests

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent / "day-trader-skill-nse" / "trader-deals"),
                str(HERE.parent / "day-trader-skill-nse" / "trader-common")]

import bhavcopy  # noqa: E402
import deals  # noqa: E402
import make_reports  # noqa: E402
import sectors  # noqa: E402
import shortlist  # noqa: E402

CHART_DAYS = 285
MIN_CHART_TURNOVER_CR = 10        # keeps the file small enough to open on a phone
# Guesses from the buyer's name: NSE does not say what kind of client it is.
FOREIGN = re.compile(r"MAURITIUS|SINGAPORE|\bPTE\b|CAYMAN|MASTER FUND|MORGAN STANLEY|GOLDMAN|SOCIETE|\bBNP\b|"
                     r"CITIGROUP|JPMORGAN|NOMURA|VANGUARD|BLACKROCK|\bFPI\b|\bODI\b|EMERGING MARKET|L P$")
INSTITUTION = re.compile(r"MUTUAL FUND|INSURANCE|PENSION|ALTERNATIVE INVESTMENT|\bAIF\b|PROVIDENT")


def official_factor(symbol, day):
    """NSE's adjustment for a split or bonus on `day`, when the file's previous close lacks it."""
    try:
        reply = json.loads(bhavcopy.mcp_call("get_corporate_actions", symbol=symbol, fromDate=day, toDate=day))
    except (OSError, ValueError, KeyError):
        return 1.0
    factor = 1.0
    for action in reply.get("actions", []):
        factor *= action.get("adjustmentFactor") or 1.0
    return factor


def daily_plan(found, watch):
    """Say what each daily setup is for, and give the buy ones entry, stop and targets."""
    if not found:
        return found
    m15 = pd.read_pickle(HERE / "cache" / "m15.pkl")        # our own cache, written by make_reports.py
    budget = json.loads((shortlist.SKILL / "trader-budget" / "config.example.json").read_text(encoding="utf-8"))
    highs = shortlist.bhavcopy.history([r["Symbol"] for r in found], days=1).set_index("SYMBOL").HIGH_PRICE
    petalix = {r["Symbol"]: r for r in watch}
    out = []
    for r in found:
        symbol, mine = r["Symbol"], petalix.get(r["Symbol"])
        buy = r["Setups"] != "oversold (RSI under 30)"     # every other setup points up
        level = mine["Break level"] if mine and mine["Side"] == "BUY" else highs.get(symbol)
        plan = dict.fromkeys(["Entry", "SL", "Target 1", "Target 2", "Qty"], "")
        if buy and level and symbol + ".NS" in m15:
            level = make_reports.trigger_level(1, float(level), float(r["Close"]))     # above the close
            plan = shortlist.levels("BUY", level, m15[symbol + ".NS"], budget)
        out.append({"Symbol": symbol, "Action": "BUY" if buy else "WAIT",
                    "Petalix": mine["Side"] if mine else "-", **plan,
                    **{k: v for k, v in r.items() if k != "Symbol"}})
    return sorted(out, key=lambda r: (r["Action"] != "BUY", r["Petalix"] != "BUY", r["Petalix"] == "SELL"))


def price_history(always):
    """Daily bars by symbol from the NSE files, corrected for splits and bonuses."""
    paths = sorted(bhavcopy.FOLDER.glob("*.csv"))[-CHART_DAYS:]
    if not paths:
        return {"dates": [], "s": {}}
    cols = ["SYMBOL", "SERIES", "PREV_CLOSE", "OPEN_PRICE", "HIGH_PRICE", "LOW_PRICE", "CLOSE_PRICE",
            "TTL_TRD_QNTY", "DELIV_PER"]
    x = pd.concat(pd.read_csv(f, skipinitialspace=True, usecols=cols).assign(DATE=f.stem) for f in paths)
    x = x[x.SERIES == "EQ"].sort_values(["SYMBOL", "DATE"]).reset_index(drop=True)
    dates = sorted(x.DATE.unique())
    out = {}
    for symbol, g in x.groupby("SYMBOL"):
        turnover = (g.CLOSE_PRICE * g.TTL_TRD_QNTY).tail(20).median() / 1e7
        if symbol not in always and (turnover < MIN_CHART_TURNOVER_CR or g.CLOSE_PRICE.iloc[-1] < 20):
            continue
        # NSE's previous close is already adjusted on an ex-date; carry that back through older days.
        step = (g.PREV_CLOSE / g.CLOSE_PRICE.shift(1)).fillna(1.0)
        step = step.where((step - 1).abs() > 0.002, 1.0)
        jump = g.OPEN_PRICE / g.PREV_CLOSE
        for i in g.index[(jump < 0.65) | (jump > 1.6)]:
            step[i] *= official_factor(symbol, g.DATE[i])
        factor = step[::-1].cumprod()[::-1].shift(-1).fillna(1.0)
        split = step.where((step - 1).abs() > 0.2, 1.0)[::-1].cumprod()[::-1].shift(-1).fillna(1.0)
        g = g.set_index("DATE")
        table = pd.DataFrame({k: (g[k + "_PRICE"] * factor.values).round(2)
                              for k in ("OPEN", "HIGH", "LOW", "CLOSE")})
        table["v"] = (g.TTL_TRD_QNTY / split.values).round()
        table["p"] = pd.to_numeric(g.DELIV_PER, errors="coerce")
        table = table.reindex(dates)
        out[symbol] = [[None if pd.isna(v) else float(v) for v in table[c]] for c in table.columns]
    return {"dates": dates, "s": out}


def institutions():
    """(all bulk and block deals collected so far, today's market-wide FII and DII figures)."""
    store = bhavcopy.FOLDER.parent / "deals.csv"
    found = []
    for kind in ("bulk", "block"):
        try:
            found += deals.parse(deals.load(kind), kind)
        except OSError:
            print(f"{kind} deals not available")
    frames = [pd.read_csv(store)] if store.exists() else []
    if found:
        frames.append(pd.DataFrame(found))
    history = pd.concat(frames).drop_duplicates() if frames else pd.DataFrame()
    shown = []
    if not history.empty:
        history.to_csv(store, index=False)
        history = history.assign(when=pd.to_datetime(history.date, format="%d-%b-%Y"),
                                 value=(history.qty * history.price / 1e7).round(1))
        for r in history.sort_values(["when", "value"], ascending=False).head(600).to_dict("records"):
            name = str(r["client"]).upper()
            buyer = "Foreign" if FOREIGN.search(name) else "Institution" if INSTITUTION.search(name) else "Other"
            shown.append({"Symbol": r["symbol"], "Date": r["date"], "Side": r["side"], "Buyer": buyer,
                          "Client": r["client"], "Price": r["price"], "Rs crore": r["value"], "Type": r["kind"]})
    try:
        reply = requests.get("https://www.nseindia.com/api/fiidiiTradeReact", headers=bhavcopy.AGENT, timeout=25)
        flows = reply.json() if reply.ok else []
    except (requests.RequestException, ValueError):
        flows = []
    return shown, flows


def rows(path):
    if not path.exists():
        return []
    try:
        return json.loads(pd.read_csv(path).to_json(orient="records"))
    except pd.errors.EmptyDataError:
        return []


def build(session):
    folder = HERE / session
    full = rows(folder / "petalix_full.csv")
    signals = {}
    for r in full:
        signals[r["signal"]] = signals.get(r["signal"], 0) + 1
    data = {"session": session, "scanned": len(full), "signals": signals,
            "shortlist": rows(folder / "shortlist.csv"), "watch": rows(folder / "petalix_watchlist.csv"),
            "daily": rows(folder / "daytrader_daily.csv"), "both": rows(folder / "both_agree.csv"),
            "backtest": rows(folder / "backtest_summary.csv"), "paper": rows(HERE / "paper_results.csv")}
    mood = folder / "market.txt"
    data["market"] = mood.read_text(encoding="utf-8") if mood.exists() else ""
    data["daily"] = daily_plan(data["daily"], data["watch"])
    pd.DataFrame(data["daily"]).to_csv(folder / "daytrader_plan.csv", index=False)     # read by live_board.py
    data["bars"] = price_history({r["Symbol"] for r in data["shortlist"]})
    data["deals"], data["flows"] = institutions()
    data["sectors"] = sectors.report()
    blob = json.dumps(data, separators=(",", ":")).replace("<", "\\u003c")
    out = folder / "dashboard.html"
    page = PAGE.replace("__TABS__", (HERE / "dashboard_tabs.js").read_text(encoding="utf-8"))
    page = page.replace("__SESSION__", session).replace("__DATA__", blob)
    out.write_text(page, encoding="utf-8")
    (HERE / "dashboard.html").write_text(page, encoding="utf-8")     # same address every day, for a bookmark
    return out


PAGE = """<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>NSE paper-trading dashboard</title>
<meta name="claude:search" content="A dashboard for paper trading Indian NSE shares. It shows a ranked morning shortlist and backtest results, with tabs for two stock scanners, 52-week breakouts, EMA crosses, volume spikes, bulk and block deals, and a candlestick chart with volume.">
<style>
:root{--bg:#f4f5f7;--card:#fff;--ink:#14181f;--mute:#5d6675;--line:#e2e5ea;--pos:#2a78d6;--neg:#e34948;--warn:#8a5a00;--warnbg:#fff4d6}
@media (prefers-color-scheme:dark){:root{--bg:#111316;--card:#1a1a19;--ink:#f2f2ef;--mute:#a8a8a2;--line:#33332f;--pos:#3987e5;--neg:#e66767;--warn:#f0c46a;--warnbg:#33290f}}
:root[data-theme=dark]{--bg:#111316;--card:#1a1a19;--ink:#f2f2ef;--mute:#a8a8a2;--line:#33332f;--pos:#3987e5;--neg:#e66767;--warn:#f0c46a;--warnbg:#33290f}
:root[data-theme=light]{--bg:#f4f5f7;--card:#fff;--ink:#14181f;--mute:#5d6675;--line:#e2e5ea;--pos:#2a78d6;--neg:#e34948;--warn:#8a5a00;--warnbg:#fff4d6}
*{box-sizing:border-box}body{margin:0;padding:20px;font:14px/1.45 system-ui,sans-serif;background:var(--bg);color:var(--ink)}
h1{font-size:20px;margin:0 0 2px}h2{font-size:15px;margin:0 0 10px}.mute{color:var(--mute)}
nav{display:flex;flex-wrap:wrap;gap:4px;margin:16px 0;border-bottom:1px solid var(--line)}
nav button{font:inherit;background:none;border:0;border-bottom:3px solid transparent;color:var(--mute);padding:8px 14px;cursor:pointer}
nav button[aria-selected=true]{color:var(--ink);border-color:var(--pos);font-weight:600}
.tiles{display:grid;grid-template-columns:repeat(auto-fit,minmax(150px,1fr));gap:12px;margin-bottom:14px}
.card{background:var(--card);border:1px solid var(--line);border-radius:10px;padding:14px;margin-bottom:14px;min-width:0}
.tiles .card{margin:0}.num{font-size:28px;font-weight:650}
.warn{background:var(--warnbg);color:var(--warn);border-radius:10px;padding:12px 14px;margin-bottom:14px}
.bar{display:grid;grid-template-columns:minmax(120px,220px) 1fr 64px;gap:8px;align-items:center;margin:6px 0}
.track{position:relative;height:16px}.axis{position:absolute;top:-3px;bottom:-3px;width:1px;background:var(--mute)}
.fill{position:absolute;top:0;bottom:0}.bar b{font-variant-numeric:tabular-nums;font-weight:600;text-align:right}
.picks{display:grid;grid-template-columns:repeat(auto-fill,minmax(250px,1fr));gap:10px}
.pick{border:1px solid var(--line);border-left:4px solid var(--pos);border-radius:8px;padding:10px}.pick.SELL{border-left-color:var(--neg)}
.scroll{overflow:auto;max-height:440px}table{border-collapse:collapse;width:100%;font-size:13px}
th,td{padding:6px 9px;border-bottom:1px solid var(--line);text-align:left;white-space:nowrap}
thead{position:sticky;top:0;background:var(--card)}th{cursor:pointer}
.filters th{padding:3px 4px;cursor:default}.filters input,.filters select{width:100%;min-width:64px;margin:0;padding:3px 6px;font-size:12px;font-weight:400}
.tools{display:flex;flex-wrap:wrap;gap:8px;align-items:center;margin-bottom:8px}.tools input{margin:0}button{font:inherit}.tools button{padding:6px 10px;border:1px solid var(--line);border-radius:8px;background:var(--card);color:var(--ink);cursor:pointer}
.pickable{cursor:pointer}.pickable.on{border-color:var(--pos);box-shadow:inset 0 0 0 1px var(--pos)}
canvas{display:block;max-width:100%}.tip{position:absolute;width:176px;white-space:pre-line;pointer-events:none;background:var(--card);border:1px solid var(--mute);border-radius:8px;padding:8px;font-size:12px}.cross{position:absolute;background:var(--mute);opacity:.6;pointer-events:none}[hidden]{display:none!important}select{font:inherit;padding:6px;border:1px solid var(--line);border-radius:8px;background:var(--card);color:var(--ink)}
input{font:inherit;padding:7px 10px;border:1px solid var(--line);border-radius:8px;background:var(--card);color:var(--ink);margin-bottom:12px}
</style></head><body>
<h1>NSE paper-trading dashboard</h1><div class="mute">For __SESSION__ &middot; paper trading only, nothing is bought or sold</div>
<div id="livebar" class="mute"></div>
<nav role="tablist"></nav><main></main>
<script type="application/json" id="data">__DATA__</script>
<script>
const D=JSON.parse(document.getElementById('data').textContent);
const el=(tag,props={},...kids)=>{const e=Object.assign(document.createElement(tag),props);e.append(...kids);return e};
const card=(title,...kids)=>el('section',{className:'card'},el('h2',{textContent:title}),...kids);
const tile=(label,value,note='')=>el('div',{className:'card'},el('div',{className:'mute',textContent:label}),
  el('div',{className:'num',textContent:value}),el('div',{className:'mute',textContent:note}));
function bars(items){ // [label, value]; blue to the right of zero, red to the left
  if(!items.length)return el('p',{textContent:'No data yet.'});
  const lo=Math.min(0,...items.map(i=>i[1])),hi=Math.max(0,...items.map(i=>i[1])),span=(hi-lo)||1,zero=-lo/span*100;
  return el('div',{},...items.map(([label,v])=>{
    const fill=el('div',{className:'fill'});const w=Math.abs(v)/span*100;
    Object.assign(fill.style,{width:w+'%',left:(v<0?zero-w:zero)+'%',background:v<0?'var(--neg)':'var(--pos)',
      borderRadius:v<0?'4px 0 0 4px':'0 4px 4px 0'});
    const axis=el('div',{className:'axis'});axis.style.left=zero+'%';
    return el('div',{className:'bar',title:label+': '+v},el('span',{textContent:label}),
      el('div',{className:'track'},fill,axis),el('b',{textContent:v}))}));
}
// Every table has a search box, one filter per column and click-to-sort. Its choices are kept by key,
// so they survive the Live tab's refresh.
let Q='',seq=0,shown='';
const TS={},PICK={};
const num=t=>t.trim()===''?NaN:Number(t);
function matches(text,want){
  const op=['>=','<=','>','<','='].find(o=>want.startsWith(o));
  if(!op)return text.toLowerCase().includes(want.toLowerCase());
  const a=num(text),b=num(want.slice(op.length));
  if(Number.isNaN(b))return true;
  return op==='>='?a>=b:op==='<='?a<=b:op==='>'?a>b:op==='<'?a<b:a===b;
}
function compare(a,b){
  const x=num(a),y=num(b);
  return !Number.isNaN(x)&&!Number.isNaN(y)?x-y:a.localeCompare(b,undefined,{numeric:true});
}
// Adds sector, its momentum and whether a BUY or SELL goes against the market or sector.
function trendCheck(side,sector){
  const market=D.sectors.market.Trend,against=side==='BUY'?'DOWN':'UP',along=side==='BUY'?'UP':'DOWN';
  if(side!=='BUY'&&side!=='SELL')return '-';
  const hits=[['market',market],['sector',sector]].filter(x=>x[1]===against).map(x=>x[0]);
  return hits.length?'AVOID: '+hits.join(' and ')+' '+against.toLowerCase():market===along||sector===along?'With trend':'Neutral';
}
const sideOf=r=>r.Side||(r.Action==='BUY'?'BUY':'');
const sectorOf=sym=>{const name=D.sectors.of[sym]||'Not classified';
  return [name,(D.sectors.rows.find(x=>x.Sector===name)||{}).Trend||'']};
function withSector(data){
  const first=data[0];
  if(!D.sectors?.market?.Trend)return data;
  if('Above 20 EMA %' in first)return data.map(r=>{const out={};for(const [k,v] of Object.entries(r)){out[k]=v;if(k==='Trend')out['Today %']=''}return out});
  if(!(first.Symbol)||'Sector' in first)return data;
  const after=['Status','Side','Action','Symbol'].find(k=>k in first),deal='Buyer' in first;
  return data.map(r=>{
    const [name,trend]=sectorOf(r.Symbol),out={};
    for(const [k,v] of Object.entries(r)){
      out[k]=v;
      if(k===after)Object.assign(out,deal||!('Side' in r||'Action' in r)?{}:{'Trend check':trendCheck(sideOf(r),trend)},{'Now':'','Today %':'',Sector:name,'Sector trend':trend});
    }
    return out;
  });
}
function mark(td){
  const avoid=td.textContent.startsWith('AVOID');
  td.parentNode.style.opacity=avoid?'.55':'';td.style.fontWeight=avoid?'700':'';td.style.color=avoid?'var(--neg)':'';
}
const todayTrend=x=>x<=-0.5?'DOWN':x>=0.5?'UP':'FLAT';
// Writes the live board's latest figures into the cells, without redrawing the tables.
function paint(){
  const L=window.LIVE,bar=document.getElementById('livebar');
  if(!L||L.replay||L.day!==D.session){bar.textContent=L?.replay?'':'Live prices appear here from 09:16 on market days.';return}
  const age=(Date.now()-new Date(L.updated.replace(' ','T')+'+05:30'))/60000,signed=x=>(x>0?'+':'')+x+'%';
  bar.className=age>5?'warn':'mute';
  bar.textContent='Live prices updated '+L.updated.slice(11)+' IST'+(L.nifty==null?'':' | Nifty 50 '+signed(L.nifty))+
    (L.market==null?'':' | typical share today '+signed(L.market))+(age>5?' | STALE: not updated for '+Math.round(age)+' minutes':'');
  const set=(td,v)=>{if(v!=null&&td.textContent!==String(v))td.textContent=v};
  document.querySelectorAll('td[data-now]').forEach(td=>set(td,L.q?.[td.dataset.now]?.[0]));
  document.querySelectorAll('td[data-chg]').forEach(td=>set(td,L.q?.[td.dataset.chg]?.[1]));
  document.querySelectorAll('td[data-sector]').forEach(td=>set(td,L.sectors?.[td.dataset.sector]));
  document.querySelectorAll('td[data-index]').forEach(td=>set(td,L.indices?.[td.dataset.index]?.[+td.dataset.at]));
  if(L.market!=null)document.querySelectorAll('td[data-symbol]').forEach(td=>{
    if(td.dataset.base.startsWith('AVOID'))return;
    const against=td.dataset.side==='BUY'?'DOWN':'UP',name=sectorOf(td.dataset.symbol)[0];
    const hits=[['market',L.market],['sector',L.sectors?.[name]??0]].filter(x=>todayTrend(x[1])===against).map(x=>x[0]);
    set(td,hits.length?'AVOID: '+hits.join(' and ')+' '+against.toLowerCase()+' today':td.dataset.base);mark(td)});
  document.querySelectorAll('main .tbl').forEach(w=>w.apply());
}
function table(data,key){
  if(!data.length)return el('p',{className:'mute',textContent:'None.'});
  data=withSector(data);
  const cols=Object.keys(data[0]),body=el('tbody');
  const s=TS[key||shown+'|'+(++seq)+'|'+cols.join()]??={q:'',cols:{},sort:null,dir:1,top:0,left:0};
  for(const r of data){
    const tr=el('tr',{},...cols.map(c=>el('td',{textContent:r[c]??''}))),i=cols.indexOf('Trend check');
    if(i>=0){tr.cells[i].dataset.base=r['Trend check'];if(!('tab' in r))tr.cells[i].dataset.side=sideOf(r);mark(tr.cells[i])}
    cols.forEach((c,n)=>{const td=tr.cells[n];
      if(c==='Now')td.dataset.now=r.Symbol;
      else if(c==='Today %')r.Symbol?td.dataset.chg=r.Symbol:td.dataset.sector=r.Sector;
      else if(r.Index&&(c==='Level'||c==='Day %')){td.dataset.index=r.Index;td.dataset.at=c==='Level'?0:1}
      else if(c==='Trend check'&&td.dataset.side)td.dataset.symbol=r.Symbol});
    body.append(tr);
  }
  setTimeout(paint);
  const count=el('span',{className:'mute'});
  function apply(){
    let n=0;
    for(const tr of body.rows){
      const all=tr.textContent.toLowerCase();
      tr.hidden=!(all.includes(Q.toLowerCase())&&all.includes(s.q.toLowerCase())&&
        cols.every((c,i)=>!s.cols[c]||(s.cols[c].exact?tr.cells[i].textContent===s.cols[c].v:matches(tr.cells[i].textContent,s.cols[c].v))));
      if(!tr.hidden)n++;
    }
    count.textContent=n+' of '+body.rows.length+' rows';
  }
  const titles=cols.map((c,i)=>el('th',{textContent:c,title:'Sort',onclick(){s.dir=s.sort===c?-s.dir:1;s.sort=c;order()}}));
  function order(){
    const i=cols.indexOf(s.sort);
    if(i<0)return;
    [...body.rows].sort((a,b)=>{const x=a.cells[i].textContent,y=b.cells[i].textContent;
      return !x||!y?(!x)-(!y):s.dir*compare(x,y)}).forEach(r=>body.append(r));     // blanks stay last
    titles.forEach((th,n)=>th.textContent=cols[n]+(n===i?(s.dir>0?' \u25b2':' \u25bc'):''));
  }
  const filters=cols.map(c=>{
    const values=[...new Set(data.map(r=>String(r[c]??'')))];
    let box;
    if(values.length>1&&values.length<=8&&values.every(v=>Number.isNaN(num(v)))){
      box=el('select',{ariaLabel:'Filter '+c},el('option',{value:'',textContent:'All'}),
        ...values.filter(Boolean).map(v=>el('option',{value:v,textContent:v})));
      box.onchange=()=>{s.cols[c]=box.value?{v:box.value,exact:true}:null;apply()};
    }else{
      box=el('input',{ariaLabel:'Filter '+c,placeholder:values.some(v=>!Number.isNaN(num(v)))?'e.g. >2':'filter'});
      box.oninput=()=>{s.cols[c]=box.value?{v:box.value}:null;apply()};
    }
    box.value=s.cols[c]?.v??'';
    return el('th',{},box);
  });
  const search=el('input',{placeholder:'Search this table',ariaLabel:'Search this table',value:s.q,oninput(){s.q=this.value;apply()}});
  const reset=el('button',{textContent:'Reset filters',onclick(){s.q='';s.cols={};search.value='';
    filters.forEach(th=>th.firstChild.value='');apply()}});
  const scroll=el('div',{className:'scroll',onscroll(){s.top=this.scrollTop;s.left=this.scrollLeft}},
    el('table',{},el('thead',{},el('tr',{},...titles),el('tr',{className:'filters'},...filters)),body));
  const wrap=el('div',{className:'tbl'},el('div',{className:'tools'},search,reset,count),scroll);
  wrap.apply=apply;order();apply();
  setTimeout(()=>{scroll.scrollTop=s.top;scroll.scrollLeft=s.left});
  return wrap;
}
const filterBox=()=>el('input',{placeholder:'Filter all tables by symbol',ariaLabel:'Filter all tables by symbol',value:Q,oninput(){
  Q=this.value;document.querySelectorAll('main .tbl').forEach(w=>w.apply())}});
// A number tile that chooses what the tables show. 'All' is the default and also clears every filter.
function choose(group,label,value,note,again){
  const on=(PICK[group]||'All')===label;
  const t=tile(label,value,note);
  t.classList.add('pickable');t.classList.toggle('on',on);t.tabIndex=0;t.role='button';t.ariaPressed=on;
  t.onclick=()=>{PICK[group]=label;if(label==='All'){Q='';for(const k in TS)delete TS[k]}again()};
  t.onkeydown=e=>{if(e.key==='Enter'||e.key===' '){e.preventDefault();t.click()}};
  return t;
}
const picked=(group,rows,tests)=>tests[PICK[group]]?rows.filter(tests[PICK[group]]):rows;
const net=rs=>rs.map(r=>[r.Rule+' '+r.Target,r['Net R / trade']]);
const side=s=>D.watch.filter(r=>r.Side===s);
const best=D.backtest[0];

const views={
 summary:['Summary',()=>{
  const again=()=>show('summary'),view=PICK.summary||'All';
  const levels=D.shortlist.map(r=>Object.fromEntries(['Symbol','Side','Entry','SL','Target 1','Target 2','Qty','Score'].map(k=>[k,r[k]])));
  const listed=view==='Both scanners agree'?D.both:view==='Live paper result'?D.paper:picked('summary',levels,{BUY:r=>r.Side==='BUY',SELL:r=>r.Side==='SELL'});
  const paperR=D.paper.reduce((a,r)=>a+r.result_R,0);
  const picks=el('div',{className:'picks'},...D.shortlist.map(r=>el('div',{className:'pick '+r.Side},
    el('b',{textContent:r.Side+' '+r.Symbol}),el('span',{className:'mute',textContent:'  score '+r.Score}),
    el('div',{textContent:'Entry '+(r.Side==='BUY'?'above ':'below ')+r.Entry+'  (last '+r.Close+')'}),
    el('div',{textContent:'SL '+r.SL+' | T1 '+r['Target 1']+' | T2 '+r['Target 2']+' | qty '+r.Qty}),
    el('div',{className:'mute',textContent:r.Why}),
    ...(D.sectors.market.Trend?[el('b',{textContent:sectorOf(r.Symbol).filter(Boolean).join(' ')+' | '+trendCheck(r.Side,sectorOf(r.Symbol)[1])})]:[]))));
  return [best&&best['Net R / trade']<=0?el('div',{className:'warn',textContent:
     'No rule made money after charges in the backtest. The best was '+best.Rule+' '+best.Target+' at '+best['Net R / trade']+
     ' R a trade. Use this to practise and measure, not with real money.'}):'',
   D.market?el('p',{textContent:D.market}):'',
   el('div',{className:'tiles'},choose('summary','All',D.shortlist.length,'shortlisted after volume, news, results, deals',again),
     choose('summary','BUY',D.shortlist.filter(r=>r.Side==='BUY').length,'shortlisted',again),
     choose('summary','SELL',D.shortlist.filter(r=>r.Side==='SELL').length,'intraday only',again),
     choose('summary','Both scanners agree',D.both.length,'long only',again),
     choose('summary','Live paper result',D.paper.length?paperR.toFixed(2)+' R':'No trades yet',D.paper.length?D.paper.length+' trades':'starts with the first alert',again),
     tile('Shares scanned',D.scanned),
     ...(D.sectors.market.Trend?[tile('Market momentum',D.sectors.market.Trend,'5 days '+D.sectors.market['5 days %']+'%, '+D.sectors.market['Above 20 EMA %']+'% above 20 EMA')]:[])),
   card(view==='Both scanners agree'?'Both scanners agree':view==='Live paper result'?'Paper trades':'Trade levels',table(listed,'summary-'+view)),
   card('How to enter (15-minute chart)',el('ol',{},...[
       'Skip the share if it opens already past Entry.',
       'Wait for a 15-minute candle to close above Entry (BUY) or below it (SELL). A touch or a wick is not enough.',
       'That candle needs 1.5 times the average volume of the previous 20 candles.',
       'Enter just after the close and set the SL at once. If the alert shows a new SL and targets, use those.',
       'Leave at SL or Target 1. One trade per share a day, no entry after 15:00, exit everything by 15:00.'
     ].map(t=>el('li',{textContent:t}))),
     el('p',{className:'mute',textContent:'Example (BUY): Entry 100. A candle that rises to 101 but closes at 99.8 is not an entry. One that closes at 100.4 on high volume is.'})),
   card('Symbols to add to your Zerodha watchlist',
     el('p',{textContent:['BUY','SELL'].map(s=>s+': '+D.shortlist.filter(r=>r.Side===s).map(r=>r.Symbol).join(', ')).join('  |  ')}),
     el('button',{textContent:'Copy symbols',onclick(){const b=this;navigator.clipboard?.writeText(D.shortlist.map(r=>r.Symbol).join(', '))
       .then(()=>b.textContent='Copied').catch(()=>b.textContent='Select the text above to copy')}})),
   card("Today's shortlist",D.shortlist.length?picks:el('p',{textContent:'No share passed the filters.'}),
     el('p',{className:'mute',textContent:'Act only on a completed 15-minute close past the level with 1.5x volume. The score is a checklist and has not been backtested.'})),
   card('Backtest: average result per trade after charges (R = amount risked)',bars(net(D.backtest)),
     el('p',{className:'mute',textContent:'About 60 days of 15-minute candles. The shortlist filter is not part of this test.'}))];
 }],
 petalix:['Petalix',()=>[filterBox(),
   el('div',{className:'tiles'},choose('petalix','All',D.watch.length,'both watchlists',()=>show('petalix')),
     choose('petalix','BUY watchlist',side('BUY').length,'all 5 timeframes up',()=>show('petalix')),
     choose('petalix','SELL watchlist',side('SELL').length,'intraday only',()=>show('petalix')),
     ...Object.entries(D.signals).map(([k,v])=>tile(k+' signals',v,'at the last close'))),
   card('Petalix rules after charges (R per trade)',bars(net(D.backtest.filter(r=>r.Rule.startsWith('Petalix'))))),
   PICK.petalix==='SELL watchlist'?'':card('BUY watchlist',table(side('BUY'),'petalix-buy')),
   PICK.petalix==='BUY watchlist'?'':card('SELL watchlist',table(side('SELL'),'petalix-sell'))]],
 daytrader:['Day-trader',()=>{
   const counts={};for(const r of D.daily)for(const s of r.Setups.split(', '))counts[s]=(counts[s]||0)+1;
   return [filterBox(),
     el('div',{className:'tiles'},choose('day','All',D.daily.length,'daily setups',()=>show('daytrader')),
       ...[['BUY',r=>r.Action==='BUY'],['WAIT',r=>r.Action==='WAIT'],['Also on Petalix BUY',r=>r.Petalix==='BUY']].map(([k,test])=>
         choose('day',k,D.daily.filter(test).length,'',()=>show('daytrader')))),
     card('Setups found (number of shares)',bars(Object.entries(counts).sort((a,b)=>b[1]-a[1]))),
     card('Opening-range breakout after charges (R per trade)',bars(net(D.backtest.filter(r=>r.Rule.startsWith('Day'))))),
     card('Daily scanner results (buy side only)',el('p',{className:'mute',textContent:'BUY: enter only if a 15-minute candle closes above Entry on 1.5x volume. WAIT: oversold, not turned up yet. Petalix SELL means the two scanners disagree, so skip it. These levels have not been backtested.'}),table(picked('day',D.daily,{BUY:r=>r.Action==='BUY',WAIT:r=>r.Action==='WAIT','Also on Petalix BUY':r=>r.Petalix==='BUY'}),'day-setups')),card('Agreed with Petalix',table(D.both,'day-both'))];
 }]};

__TABS__
const nav=document.querySelector('nav'),main=document.querySelector('main');
function show(key){
  if(!views[key])key='summary';
  if(key!==shown){shown=key;Q=''}
  seq=0;
  for(const b of nav.children)b.ariaSelected=b.dataset.key===key;
  main.replaceChildren(...views[key][1]().filter(Boolean));
}
for(const [key,[label]] of Object.entries(views)){
  const b=el('button',{textContent:label,role:'tab',onclick(){history.replaceState(null,'','#'+key);show(key)}});
  b.dataset.key=key;nav.append(b);
}
addEventListener('hashchange',()=>show(location.hash.slice(1)));
show(location.hash.slice(1));
function poll(){
  const s=document.createElement('script');s.src='live.js?t='+Date.now();
  s.onload=s.onerror=()=>{s.remove();paint()};
  document.head.append(s);
}
poll();setInterval(poll,30000);
</script></body></html>"""


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--session", required=True)
    print(build(ap.parse_args().session))


if __name__ == "__main__":
    main()
