from pathlib import Path
import html
import json

def write_dashboard(df, path: Path, scan_time, total, failed):
    records = df.fillna("").to_dict(orient="records")
    payload = json.dumps(records, default=str).replace("</", "<\\/")
    buy = int((df.get("signal", []) == "BUY").sum()) if "signal" in df else 0
    sell = int((df.get("signal", []) == "SELL").sum()) if "signal" in df else 0
    wait = int((df.get("signal", []) == "WAIT").sum()) if "signal" in df else 0
    page = r"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Petalix NSE MTF Scanner</title>
<style>
:root{font-family:Inter,Arial,sans-serif;color:#172033;background:#f4f6fa}
body{margin:0;padding:24px}header{display:flex;justify-content:space-between;align-items:center;gap:12px;flex-wrap:wrap}
h1{margin:0;font-size:25px}.muted{color:#667085;font-size:13px}
.cards{display:grid;grid-template-columns:repeat(4,minmax(120px,1fr));gap:12px;margin:22px 0}
.card{background:white;border:1px solid #e5e9f0;border-radius:12px;padding:16px}
.num{font-size:28px;font-weight:750;margin-top:5px}.green{color:#087443}.red{color:#c43232}
.controls{display:flex;gap:10px;flex-wrap:wrap;margin:16px 0}
input,select,button{padding:10px 12px;border:1px solid #d6dce6;border-radius:8px;background:white}
button{cursor:pointer} .tablewrap{overflow:auto;background:white;border:1px solid #e5e9f0;border-radius:12px}
table{border-collapse:collapse;width:100%;min-width:1100px;font-size:13px}
th,td{padding:11px 10px;border-bottom:1px solid #edf0f4;text-align:left;white-space:nowrap}
th{position:sticky;top:0;background:#f8fafc;cursor:pointer}
.pill{padding:4px 8px;border-radius:20px;font-weight:700;font-size:11px}
.buy{background:#e4f5eb;color:#087443}.sell{background:#fde8e8;color:#b42318}
.wait{background:#eef1f5;color:#475467}.bad{background:#fff1d6;color:#8a5200}
a{color:#175cd3;text-decoration:none;font-weight:700}
footer{margin-top:16px}
@media(max-width:700px){body{padding:12px}.cards{grid-template-columns:repeat(2,1fr)}}
</style></head><body>
<header><div><h1>Petalix NSE MTF Scanner</h1><div class="muted">Monthly → Weekly → Daily → 4-Hour → Hourly → 15-minute execution</div></div>
<div class="muted">Scan: __SCAN_TIME__</div></header>
<div class="cards">
<div class="card">NSE symbols scanned<div class="num">__TOTAL__</div></div>
<div class="card">BUY signals<div class="num green">__BUY__</div></div>
<div class="card">SELL signals<div class="num red">__SELL__</div></div>
<div class="card">WAIT / unavailable<div class="num">__OTHER__</div></div>
</div>
<div class="controls">
<input id="q" placeholder="Search symbol..." oninput="render()">
<select id="sig" onchange="render()"><option>ALL</option><option>BUY</option><option>SELL</option><option>WAIT</option><option>DATA UNAVAILABLE</option></select>
<select id="sort" onchange="render()"><option value="confluence">Sort: Confluence</option><option value="rsi">Sort: RSI</option><option value="adx">Sort: ADX</option><option value="symbol">Sort: Symbol</option></select>
<button onclick="location.reload()">Refresh dashboard</button>
<a href="latest_scan.csv" download><button>Download CSV</button></a>
</div>
<div class="tablewrap"><table><thead><tr>
<th>Symbol</th><th>Monthly</th><th>Weekly</th><th>Daily</th><th>4H</th><th>Hourly</th>
<th>RSI</th><th>ADX</th><th>Volume x</th><th>Turnover Rs cr</th><th>VWAP</th><th>Confluence</th>
<th>Signal</th><th>Setup status</th><th>Chart</th>
</tr></thead><tbody id="body"></tbody></table></div>
<footer class="muted">Data source: Yahoo Finance. Research/paper-trading tool; not an execution recommendation. Signals use completed candles only. Yahoo data can be delayed, incomplete or unavailable.</footer>
<script>
const rows = __DATA__;
function esc(v){return String(v??"").replace(/[&<>"']/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));}
function render(){
 let q=document.getElementById('q').value.toUpperCase(), sig=document.getElementById('sig').value, sort=document.getElementById('sort').value;
 let a=rows.filter(x=>(x.symbol||"").includes(q)&&(sig==="ALL"||x.signal===sig));
 a.sort((x,y)=> sort==="symbol" ? String(x.symbol).localeCompare(String(y.symbol)) : (Number(y[sort]||0)-Number(x[sort]||0)));
 document.getElementById('body').innerHTML=a.map(x=>{
  let s=x.signal||"DATA UNAVAILABLE", cls=s==="BUY"?"buy":s==="SELL"?"sell":s==="WAIT"?"wait":"bad";
  let chart="https://www.tradingview.com/chart/?symbol=NSE%3A"+encodeURIComponent(x.symbol||"");
  return `<tr><td><b>${esc(x.symbol)}</b></td><td>${esc(x.monthly)}</td><td>${esc(x.weekly)}</td><td>${esc(x.daily)}</td><td>${esc(x.h4)}</td><td>${esc(x.hourly)}</td><td>${esc(x.rsi)}</td><td>${esc(x.adx)}</td><td>${esc(x.volume_ratio)}</td><td>${esc(x.turnover_cr)}</td><td>${esc(x.vwap)}</td><td>${esc(x.confluence)}/5</td><td><span class="pill ${cls}">${esc(s)}</span></td><td>${esc(x.reason)}</td><td><a target="_blank" rel="noopener" href="${chart}">Open</a></td></tr>`;
 }).join('');
}
render();
</script></body></html>"""
    page = (page.replace("__SCAN_TIME__", str(scan_time))
                .replace("__TOTAL__", str(total))
                .replace("__BUY__", str(buy))
                .replace("__SELL__", str(sell))
                .replace("__OTHER__", str(max(0, len(df)-buy-sell)))
                .replace("__DATA__", payload))
    path.write_text(page, encoding="utf-8")
