'use strict';
const $=id=>document.getElementById(id), DB_NAME='tw_stock_ai_v165_phone', DB_VER=1;
let db, scanRows=[], cloudRank=null, rankMode='short', updateStop=false, updateCursor=0, installPrompt=null, watchRowsCache=[];
const FIN='https://api.finmindtrade.com/api/v4/data', SAFE_HOURLY=500, LIQ=30000000;
const CLOUD_DATA='./data/latest.json', MARKET_STATUS='./data/status.json', HISTORY_MANIFEST='./data/history/manifest.json'; let cloudPollTimer=null, cloudSyncBusy=false, historySyncBusy=false;
const STORES=['kv','universe','prices','scan','backtests','dataset'];
function toast(s){const t=$('toast');t.textContent=s;t.classList.add('show');setTimeout(()=>t.classList.remove('show'),2800)}
function reqp(r){return new Promise((ok,no)=>{r.onsuccess=()=>ok(r.result);r.onerror=()=>no(r.error)})}
function txDone(tx){return new Promise((ok,no)=>{tx.oncomplete=ok;tx.onerror=()=>no(tx.error);tx.onabort=()=>no(tx.error)})}
async function openDB(){db=await new Promise((ok,no)=>{const r=indexedDB.open(DB_NAME,DB_VER);r.onupgradeneeded=()=>{const d=r.result; if(!d.objectStoreNames.contains('kv'))d.createObjectStore('kv',{keyPath:'key'});if(!d.objectStoreNames.contains('universe'))d.createObjectStore('universe',{keyPath:'stock_id'});if(!d.objectStoreNames.contains('prices')){const s=d.createObjectStore('prices',{keyPath:'id'});s.createIndex('stock_id','stock_id',{unique:false});s.createIndex('date','date',{unique:false})}if(!d.objectStoreNames.contains('scan'))d.createObjectStore('scan',{keyPath:'stock_id'});if(!d.objectStoreNames.contains('backtests'))d.createObjectStore('backtests',{keyPath:'id',autoIncrement:true});if(!d.objectStoreNames.contains('dataset'))d.createObjectStore('dataset',{keyPath:'key'})};r.onsuccess=()=>ok(r.result);r.onerror=()=>no(r.error)});}
async function getAll(store){return reqp(db.transaction(store,'readonly').objectStore(store).getAll())}
async function getOne(store,key){return reqp(db.transaction(store,'readonly').objectStore(store).get(key))}
async function put(store,obj){const tx=db.transaction(store,'readwrite');tx.objectStore(store).put(obj);return txDone(tx)}
async function bulkPut(store,arr){if(!arr.length)return;const tx=db.transaction(store,'readwrite'),s=tx.objectStore(store);arr.forEach(x=>s.put(x));return txDone(tx)}
async function delAll(store){const tx=db.transaction(store,'readwrite');tx.objectStore(store).clear();return txDone(tx)}
async function getPrices(sid){const all=await getAll('prices');return all.filter(x=>x.stock_id===String(sid)).sort((a,b)=>a.date.localeCompare(b.date))}
async function getToken(){const x=await getOne('kv','finmind_token');return x?.value||''}
async function setKV(key,value){await put('kv',{key,value})}
function normRow(r){const g=(...keys)=>{for(const k of keys)if(r[k]!==undefined&&r[k]!==null&&r[k]!=='')return r[k];return null};const sid=String(g('stock_id','代號','股票代號','證券代號')||'').trim();const date=String(g('date','日期','資料日')||'').slice(0,10);const n=x=>x===null?null:Number(String(x).replace(/,/g,''));return {id:sid+'_'+date,stock_id:sid,stock_name:String(g('stock_name','股票','名稱')||sid),date,open:n(g('open','開盤價')),high:n(g('max','high','最高價')),low:n(g('min','low','最低價')),close:n(g('close','收盤價')),volume:n(g('Trading_Volume','volume','成交量')),money:n(g('Trading_money','Trading_Money','amount','成交金額'))}}
function csvParse(text){const rows=[];let row=[],v='',q=false;for(let i=0;i<text.length;i++){const c=text[i];if(c==='"'){if(q&&text[i+1]==='"'){v+='"';i++}else q=!q}else if(c===','&&!q){row.push(v);v=''}else if((c==='\n'||c==='\r')&&!q){if(c==='\r'&&text[i+1]==='\n')i++;row.push(v);if(row.some(x=>x!==''))rows.push(row);row=[];v=''}else v+=c}row.push(v);if(row.some(x=>x!==''))rows.push(row);if(rows.length<2)return [];const headers=rows.shift().map(x=>x.trim());return rows.map(a=>Object.fromEntries(headers.map((h,i)=>[h,(a[i]||'').trim()])))}
function ema(a,p){const out=Array(a.length).fill(null),k=2/(p+1);let prev=null;for(let i=0;i<a.length;i++){if(a[i]==null||!Number.isFinite(a[i]))continue;prev=prev===null?a[i]:a[i]*k+prev*(1-k);out[i]=prev}return out}
function calc(d){const x=d.map(r=>({...r})),c=x.map(r=>r.close),h=x.map(r=>r.high),l=x.map(r=>r.low),v=x.map(r=>r.volume||0),m=x.map(r=>r.money||0);const sma=(a,p)=>a.map((_,i)=>i+1<p?null:a.slice(i-p+1,i+1).reduce((s,z)=>s+z,0)/p);const e12=ema(c,12),e26=ema(c,26),mac=e12.map((z,i)=>z===null||e26[i]===null?null:z-e26[i]),sig=ema(mac,9);let kPrev=50,dPrev=50;for(let i=0;i<x.length;i++){const lo=Math.min(...l.slice(Math.max(0,i-8),i+1)),hi=Math.max(...h.slice(Math.max(0,i-8),i+1)),rsv=hi===lo?50:(c[i]-lo)/(hi-lo)*100;kPrev=2/3*kPrev+1/3*rsv;dPrev=2/3*dPrev+1/3*kPrev;x[i].K=kPrev;x[i].D=dPrev;x[i].KD_GOLDEN=i>0&&x[i-1].K<=x[i-1].D&&kPrev>dPrev;x[i].KD_DEATH=i>0&&x[i-1].K>=x[i-1].D&&kPrev<dPrev}
const ma5=sma(c,5),ma20=sma(c,20),ma60=sma(c,60),vm5=sma(v,5),vm20=sma(v,20),mm20=sma(m,20),macHist=mac.map((z,i)=>z===null||sig[i]===null?null:z-sig[i]);let gains=[],loss=[];for(let i=0;i<x.length;i++){const delta=i?c[i]-c[i-1]:0;gains.push(Math.max(0,delta));loss.push(Math.max(0,-delta));const ag=gains.slice(Math.max(0,i-13),i+1).reduce((a,b)=>a+b,0)/Math.min(i+1,14),al=loss.slice(Math.max(0,i-13),i+1).reduce((a,b)=>a+b,0)/Math.min(i+1,14);x[i].RSI=al===0?100:100-100/(1+ag/al);const tr=i?Math.max(h[i]-l[i],Math.abs(h[i]-c[i-1]),Math.abs(l[i]-c[i-1])):h[i]-l[i];x[i].TR=tr;x[i].ATR14=x.slice(Math.max(0,i-13),i+1).reduce((a,b)=>a+b.TR,0)/Math.min(i+1,14);x[i].MA5=ma5[i];x[i].MA20=ma20[i];x[i].MA60=ma60[i];x[i].VOL_MA5=vm5[i];x[i].VOL_MA20=vm20[i];x[i].MONEY_MA20=mm20[i];x[i].MACD=mac[i];x[i].MACD_signal=sig[i];x[i].MACD_HIST=macHist[i];x[i].RET5=i>=5?(c[i]/c[i-5]-1)*100:0;x[i].RET20=i>=20?(c[i]/c[i-20]-1)*100:0;x[i].RET60=i>=60?(c[i]/c[i-60]-1)*100:0}return x}
function scoreStock(rows){const d=calc(rows);if(d.length<65)throw Error('有效日線不足65筆');const r=d.at(-1),p=d.at(-2),close=r.close,vr=r.VOL_MA20>0?r.volume/r.VOL_MA20:0,atrPct=r.ATR14/close*100,golden=d.slice(-5).some(z=>z.KD_GOLDEN);let s=0;s+=close>r.MA5?8:0;s+=r.MA5>r.MA20?8:0;s+=r.MA20>r.MA60?4:0;s+=r.K>r.D?8:0;s+=r.KD_GOLDEN?7:0;s+=r.RSI>=50&&r.RSI<=70?7:r.RSI>=45&&r.RSI<50?3:0;s+=r.MACD>r.MACD_signal?8:0;s+=r.MACD_HIST>p.MACD_HIST?4:0;s+=r.MACD>0?3:0;s+=vr>=1.2&&vr<=3?10:vr>1?5:0;s+=r.volume>r.VOL_MA20?5:0;s+=r.RET5>0?5:0;s+=r.RET20>0?5:0;const money=r.MONEY_MA20||0;s+=money>=5e7?10:money>=2e7?7:money>=5e6?4:0;s+=atrPct<=4?5:atrPct<=7?3:atrPct<=10?1:0;let w=0,ma60s=d.at(-6)?.MA60?((r.MA60/d.at(-6).MA60)-1)*100:0;w+=close>r.MA20?10:0;w+=r.MA20>r.MA60?10:0;w+=ma60s>0?5:0;w+=r.MACD>r.MACD_signal?8:0;w+=r.MACD_HIST>p.MACD_HIST?4:0;w+=r.MACD>0?4:0;w+=r.RSI>=50&&r.RSI<=68?4:r.RSI>=45&&r.RSI<50?2:0;w+=r.K>r.D?5:0;w+=golden?5:0;w+=r.RET20>0?8:0;w+=r.RET60>0?7:0;w+=r.VOL_MA5>r.VOL_MA20?5:0;w+=vr>1?5:0;w+=money>=5e7?10:money>=2e7?7:money>=5e6?4:0;w+=atrPct<=4?10:atrPct<=6?7:atrPct<=8?4:0;const prior=d.slice(-21,-1),priorHigh=prior.length===20?Math.max(...prior.map(z=>z.high)):NaN,support=Math.min(...d.slice(-20).map(z=>z.low)),resistance=priorHigh,breakout=Number.isFinite(priorHigh)&&close>priorHigh&&vr>=1.5,breakWatch=Number.isFinite(priorHigh)&&close>priorHigh&&!breakout;const flags=[];if(r.RET5>=15)flags.push('5日漲幅≥15%');if(r.RSI>=75)flags.push('RSI≥75');if(atrPct>=7)flags.push('ATR波動率≥7%');const hot=flags.length>=2?'高':flags.length?'注意':'一般';let timing=0;timing+=close>r.MA20?20:0;timing+=r.MA5>r.MA20?10:0;timing+=r.K>r.D?10:0;timing+=r.MACD>r.MACD_signal?10:0;timing+=r.RSI>=45&&r.RSI<=68?10:r.RSI>=40&&r.RSI<45?5:0;timing+=vr>=.8&&vr<=2.5?10:0;timing+=breakout?15:breakWatch?6:0;timing+=atrPct<=5?10:atrPct<=7?5:0;timing-=hot==='高'?30:hot==='注意'?15:0;timing=Math.max(0,Math.min(100,timing));const money20=money;return {stock_id:r.stock_id,stock_name:r.stock_name,date:r.date,close,change_pct:p.close?(close/p.close-1)*100:0,short_score:Math.round(Math.min(97,s)/97*100),swing_score:Math.min(100,Math.round(w)),RSI:r.RSI,K:r.K,D:r.D,MACD:r.MACD,ATR14:r.ATR14,ATR_pct:atrPct,volume_ratio:vr,money20,ret5:r.RET5,ret20:r.RET20,ret60:r.RET60,low_liquidity:money20<LIQ,hot,hot_flags:flags,breakout:breakout?'放量突破20日高點':breakWatch?'突破觀察（量能不足）':'尚未突破20日高點',support20:support,resistance20:resistance,prior20_high:priorHigh,entry_timing_score:timing,entry_timing_status:hot==='高'?'追高風險':breakout?'突破確認':timing>=65?'適合觀察':close>r.MA20&&timing>=45?'等待回檔':'趨勢待確認',MA5:r.MA5,MA20:r.MA20,MA60:r.MA60,history_bars:d.length,_rows:d}}
function entryPlan(m,h){const c=m.close,a=m.ATR14,s=m.support20,ma20=m.MA20,ma60=m.MA60,prior=m.prior20_high;let lo,hi,note;if(h==='短線'){if(m.breakout==='放量突破20日高點'&&Number.isFinite(prior)){lo=prior;hi=prior+.3*a;note='以20日高點突破位作為回踩觀察區。'}else{lo=Math.max(Number.isFinite(s)?s:ma20,ma20-.35*a);hi=ma20+.15*a;note='以MA20附近作為短線拉回觀察區。'}}else{const anchor=Math.max(Number.isFinite(s)?s:0,Number.isFinite(ma60)?ma60:ma20);lo=Math.max(Number.isFinite(s)?s:anchor,anchor-.55*a);hi=anchor+.2*a;note='以MA60與20日支撐較高者作為波段觀察基準。'}if(!(lo>0&&hi>lo))return {status:'資料不足',note:'支撐或均線資料不足'};const mid=(lo+hi)/2,atrStop=mid-(h==='短線'?1.5:2)*a,struct=Number.isFinite(s)?s-.35*a:atrStop;let stop=Math.max(atrStop,struct);if(stop>=lo)stop=lo-a;const risk=mid-stop;let t1=mid+1.5*risk,t2=mid+2.5*risk;if(Number.isFinite(m.resistance20)&&m.resistance20>mid)t1=Math.min(t1,m.resistance20);let status=m.hot==='高'?'追高暫不追價':c>hi?'等待回檔':c<lo?'等待站回觀察區':m.breakout==='放量突破20日高點'?'突破後等待回踩確認':'進入觀察區等待型態確認';return {lo,hi,stop,t1,t2,rr1:(t1-mid)/risk,rr2:(t2-mid)/risk,distance:c>hi?(c/hi-1)*100:c<lo?(c/lo-1)*100:0,status,note}}
function analyzeAll(){const stocks=groupStocks();scanRows=[];for(const [sid,rows] of stocks){try{const m=scoreStock(rows);m.stock_name=rows.at(-1).stock_name||sid;scanRows.push(m)}catch(e){}}scanRows.sort((a,b)=>b.short_score-a.short_score);return scanRows}
function groupStocks(){const map=new Map();for(const r of window.priceCache||[]){if(!map.has(r.stock_id))map.set(r.stock_id,[]);map.get(r.stock_id).push(r)}for(const [k,v] of map)map.set(k,v.sort((a,b)=>a.date.localeCompare(b.date)));return map}
function fmt(n,d=2){return Number.isFinite(Number(n))?Number(n).toLocaleString('zh-TW',{minimumFractionDigits:d,maximumFractionDigits:d}):'—'}
function tag(t){const c=t==='高'||t.includes('追高')?'red':t==='注意'||t.includes('突破觀察')?'gold':t.includes('突破')?'green':'blue';return `<span class="tag ${c}">${t}</span>`}
function rankMetric(x,mode){if(mode==='breakout'){let n=0;n+=x.close>x.prior20_high?30:0;n+=x.volume_ratio>=1.5?20:x.volume_ratio>=1.2?12:0;n+=x.close>x.MA20&&x.MA20>x.MA60?15:x.close>x.MA20?8:0;n+=x.MACD>0?10:0;n+=x.RSI>=50&&x.RSI<=75?10:0;n+=x.money20>=50000000?10:x.money20>=30000000?7:0;return n}if(mode==='strong'){let n=0;n+=x.close>x.MA5&&x.MA5>x.MA20&&x.MA20>x.MA60?20:x.close>x.MA20&&x.MA20>x.MA60?14:0;n+=x.ret20>0?15:0;n+=x.ret60>0?15:0;n+=x.ret20>=8?15:x.ret20>=3?8:0;n+=x.RSI>=55&&x.RSI<=75?10:x.RSI>=50?5:0;n+=x.MACD>0?10:0;n+=x.volume_ratio>=1?5:0;n+=x.money20>=50000000?10:x.money20>=30000000?7:0;return n}return x.short_score||0}
function rankingRows(mode=rankMode){const key=mode==='breakout'?'breakout_top10':mode==='strong'?'strong_top10':'top10';if(cloudRank?.status==='ready'&&Array.isArray(cloudRank[key]))return cloudRank[key];let rows=scanRows.filter(x=>!x.low_liquidity);if(mode==='breakout')rows=rows.filter(x=>x.close>x.prior20_high&&x.volume_ratio>=1.2);if(mode==='strong')rows=rows.filter(x=>x.close>x.MA20&&x.MA20>x.MA60&&x.ret20>0&&x.ret60>0);return rows.sort((a,b)=>rankMetric(b,mode)-rankMetric(a,mode)||b.money20-a.money20).slice(0,10)}
function currentTopRows(){return rankingRows('short')}
async function syncCloudRanking({silent=true}={}){try{const [rr,lr]=await Promise.all([fetch('./data/ranking.json?v='+Date.now(),{cache:'no-store'}),fetch(CLOUD_DATA+'?v='+Date.now(),{cache:'no-store'})]);if(!rr.ok||!lr.ok)throw Error('雲端行情或排名檔無法取得');const x=await rr.json(),latest=await lr.json();if(x.trade_date&&latest.trade_date&&x.trade_date!==latest.trade_date)throw Error(`排名日期 ${x.trade_date} 與最新行情 ${latest.trade_date} 不一致，拒絕顯示舊排名`);if(x.status==='ready'&&Array.isArray(x.top10)&&x.top10.length){cloudRank=x;refreshChartOptions();renderHomeAlerts();if($('rankTable'))renderRank();$('scanMsg').textContent=`共用排名資料日：${x.trade_date||'未知'}｜行情資料日：${latest.trade_date||'未知'}｜分析 ${Number(x.analyzed_count||0).toLocaleString()} 檔；排名與行情日期一致。`;return x}cloudRank=null;if(!silent)$('scanMsg').textContent='GitHub 共用排名尚在建置中，暫時使用本機資料。';return null}catch(e){cloudRank=null;if(!silent)$('scanMsg').textContent='雲端排名未採用：'+e.message+'。目前改用本機最新日K計算，避免顯示日期不一致的排名。';return null}}
function refreshChartOptions(preferredId=''){
 const sel=$('chartStockSelect');if(!sel)return;
 const rows=currentTopRows(),previous=String(preferredId||sel.value||''),watch=Array.isArray(watchRowsCache)?watchRowsCache:[];
 const byId=new Map();
 rows.forEach((x,i)=>byId.set(String(x.stock_id),{id:String(x.stock_id),label:`TOP ${i+1}｜${x.stock_name}（${x.stock_id}）｜${x.short_score}分`}));
 watch.forEach(x=>{const id=String(x.stock_id||'').trim();if(!id)return;const old=byId.get(id);const name=x.stock_name||id;byId.set(id,{id,label:old?`${old.label}｜我的追蹤`:`個人追蹤｜${name}（${id}）`})});
 const options=[...byId.values()];
 sel.innerHTML=options.length?options.map(x=>`<option value="${escapeHtml(x.id)}">${escapeHtml(x.label)}</option>`).join(''):'<option value="">尚無可用股票，請先同步日K</option>';
 if(previous&&byId.has(previous))sel.value=previous;
 else if(rows.length)sel.value=String(rows[0].stock_id);
 else if(watch.length)sel.value=String(watch[0].stock_id);
}
async function openWatchChart(sid){
 const id=String(sid||'').trim();if(!id)return;
 // Reload the list at click time so the chart does not depend on a stale in-memory cache.
 const latest=await readWatchLocal();watchRowsCache=Array.isArray(latest)?latest:watchRowsCache;
 refreshChartOptions(id);
 const sel=$('chartStockSelect');if(!sel)return;
 if(![...sel.options].some(o=>o.value===id)){
  const w=watchRowsCache.find(x=>String(x.stock_id)===id);
  const opt=document.createElement('option');opt.value=id;opt.textContent=`個人追蹤｜${w?.stock_name||id}（${id}）`;sel.appendChild(opt);
 }
 sel.value=id;window.__chartRequestedStockId=id;
 nav('chart');
 // Apply the exact id after navigation and after any pending TOP10 refresh.
 requestAnimationFrame(()=>{sel.value=id;drawChart(id);requestAnimationFrame(()=>{sel.value=id;drawChart(id)})});
}
// Capture-phase delegation survives watchlist re-rendering and prevents another handler
// from leaving the chart on the previously selected TOP10 item.
if(!window.__watchChartDelegationBound){
 window.__watchChartDelegationBound=true;
 document.addEventListener('click',ev=>{
  const button=ev.target?.closest?.('[data-watch-chart]');if(!button)return;
  ev.preventDefault();ev.stopPropagation();ev.stopImmediatePropagation?.();
  const id=button.getAttribute('data-watch-chart');openWatchChart(id).catch(err=>{console.error(err);toast('無法開啟指定股票 K 線：'+(err?.message||err))});
 },true);
}
function openWatchEvaluation(sid){const id=String(sid);const rows=groupStocks().get(id)||[];let m=scanRows.find(x=>String(x.stock_id)===id);if(!m&&rows.length>=65){try{m=scoreStock(rows);m.stock_name=rows.at(-1).stock_name||id;scanRows.push(m)}catch(e){}}$('entrySearch').value=id;nav('entry');showEntry(id);requestAnimationFrame(()=>$('entryResult')?.scrollIntoView({behavior:'smooth',block:'start'}));}

const rankQuoteCache=new Map();
async function refreshRankLiveQuotes(rows,modeAtRequest){
 const nodes=[...document.querySelectorAll('[data-rank-live]')];
 if(!nodes.length)return;
 if(!isTaiwanTradingSession()){
  nodes.forEach(el=>{el.textContent='官方收盤價 '+el.dataset.close+'｜收盤日期 '+el.dataset.date;el.classList.remove('live-quote');});
  return;
 }
 // Fetch only the currently displayed TOP 10; quotes are display-only and never alter ranking scores.
 const queue=nodes.slice();
 const worker=async()=>{
  while(queue.length){
   const el=queue.shift();if(!el)break;
   const sid=el.dataset.rankLive;
   try{
    let cached=rankQuoteCache.get(sid);
    if(!cached||Date.now()-cached.at>30000){
     const q=await getIntradayQuote(sid);
     cached={...q,at:Date.now()};rankQuoteCache.set(sid,cached);
    }
    if(modeAtRequest!==rankMode||!el.isConnected)return;
    el.textContent=`盤中最新 ${fmt(cached.price)}（${cached.time||'交易中'}）｜收盤基準 ${el.dataset.close}`;
    el.classList.add('live-quote');
    el.title=`來源：${cached.source}；報價日期：${cached.date||'今日'}；此報價不會改變 AI 評分及排名。`;
   }catch(err){
    if(modeAtRequest!==rankMode||!el.isConnected)return;
    el.textContent=`官方收盤價 ${el.dataset.close}（${el.dataset.date}）｜盤中報價暫不可用`;
    el.classList.remove('live-quote');
    el.title=err?.message||'盤中報價暫不可用';
   }
  }
 };
 await Promise.all([worker(),worker(),worker()]);
}

function renderRank(){const rows=rankingRows(rankMode),titles={short:'短線型 TOP 10',breakout:'突破型 TOP 10',strong:'強勢型 TOP 10'},scoreLabels={short:'AI 分數',breakout:'突破分數',strong:'強勢分數'};$('rankHeading').textContent=titles[rankMode]+'｜'+(cloudRank?.trade_date||rows[0]?.date||'本機資料');document.querySelectorAll('[data-rank-mode]').forEach(b=>b.classList.toggle('active',b.dataset.rankMode===rankMode));if(!rows.length){$('rankTable').innerHTML='<div class="empty">目前沒有符合此排名條件的上市股票。請先同步最新行情及歷史日K。</div>'}else{$('rankTable').innerHTML=`<div class="top10-list">${rows.map((x,i)=>{const score=rankMode==='breakout'?(x.breakout_score??rankMetric(x,'breakout')):rankMode==='strong'?(x.strength_score??rankMetric(x,'strong')):x.short_score;return `<article class="top10-item"><div class="top10-rank">${i+1}</div><div class="top10-main"><div class="top10-name">${escapeHtml(x.stock_name)} <span>${escapeHtml(x.stock_id)}</span></div><div class="top10-meta"><span data-rank-live="${escapeHtml(x.stock_id)}" data-close="${fmt(x.close)}" data-date="${escapeHtml(x.date||'日期未知')}">官方收盤價 ${fmt(x.close)}（${escapeHtml(x.date||'日期未知')}）</span>　漲跌幅 <span class="${x.change_pct>=0?'positive':'negative'}">${x.change_pct>=0?'+':''}${fmt(x.change_pct)}%</span><span class="desktop-only">　20日均成交額 NT$${fmt(x.money20,0)}</span></div><div class="top10-tags">${tag(x.breakout||'尚未突破20日高點')} ${tag(x.entry_timing_status||'趨勢待確認')} ${x.hot!=='一般'?tag('追高'+x.hot):''}</div></div><div class="top10-score"><strong>${score}</strong><small>${scoreLabels[rankMode]}</small></div><div class="top10-actions"><button class="top10-detail" data-stock="${x.stock_id}">進場評估</button><button class="top10-chart" data-chart-stock="${x.stock_id}">看 K 線</button></div></article>`}).join('')}</div>`;document.querySelectorAll('.top10-detail').forEach(b=>b.onclick=()=>{showEntry(b.dataset.stock);document.querySelector('[data-view="entry"]').click()});document.querySelectorAll('.top10-chart').forEach(b=>b.onclick=()=>{refreshChartOptions();$('chartStockSelect').value=b.dataset.chartStock;nav('chart');requestAnimationFrame(()=>drawChart(b.dataset.chartStock))});refreshRankLiveQuotes(rows,rankMode);const quoteBtn=$('rankQuote重新整理');if(quoteBtn)quoteBtn.onclick=async()=>{quoteBtn.textContent='更新中…';quoteBtn.disabled=true;try{const result=await syncCloudData({silent:true});rankQuoteCache.clear();renderRank();if(result?.error){toast('官方行情同步未完成，保留原資料；請查看行情同步狀態。')}else{const d=result?.trade_date||cloudRank?.trade_date||'未知';toast(`官方收盤資料已檢查：${d}；盤中報價僅於交易時段顯示。`);}}catch(e){toast('行情更新失敗：'+(e.message||'未知錯誤'));}finally{quoteBtn.textContent='更新行情';quoteBtn.disabled=false}}}const risk=rows.filter(x=>x.hot!=='一般'||x.breakout!=='尚未突破20日高點');$('riskTable').innerHTML=risk.length?table(risk.map(x=>({股票:`${x.stock_name} (${x.stock_id})`,突破:x.breakout,追高風險:x.hot,風險原因:(x.hot_flags||[]).join('、')||'無'})),['股票','突破','追高風險','風險原因']):'<div class="empty">此排名目前沒有明顯追高或突破風險訊號。</div>'; $('sAnalyzed').textContent=scanRows.length;$('sLow').textContent=scanRows.filter(x=>x.low_liquidity).length;$('sBreak').textContent=scanRows.filter(x=>x.breakout!=='尚未突破20日高點').length;$('sHot').textContent=scanRows.filter(x=>x.hot!=='一般').length;}

function table(rows,cols){return `<table><thead><tr>${cols.map(c=>`<th>${c}</th>`).join('')}</tr></thead><tbody>${rows.map(r=>`<tr>${cols.map(c=>`<td>${String(r[c]??'').replaceAll('&','&amp;').replaceAll('<','&lt;')}</td>`).join('')}</tr>`).join('')}</tbody></table>`}
function stockId(input){const v=(input||'').trim();if(!v)return '';const m=v.match(/\((\w+)\)$/);if(m)return m[1];return v.replace(/\D/g,'')||v}
async function refreshUI(){loadFullMarketAssessment();const prices=await getAll('prices'),univ=(await getAll('universe')).filter(x=>x.market_type==='twse');const activeIds=new Set(univ.map(x=>String(x.stock_id)));const activePrices=prices.filter(x=>activeIds.has(String(x.stock_id)));window.priceCache=activePrices;$('mStocks').textContent=new Set(activePrices.map(x=>x.stock_id)).size;$('mBars').textContent=activePrices.length;$('dataStatus').textContent=`本機保存 ${new Set(activePrices.map(x=>x.stock_id)).size} 檔上市股票／${activePrices.length.toLocaleString()} 根日K`;$('todayLabel').textContent=new Date().toLocaleDateString('zh-TW');const opts=univ;$('stockOptions').innerHTML=opts.map(x=>`<option value="${x.stock_id}">${x.stock_name||''}</option>`).join('');try{scanRows=analyzeAll();refreshChartOptions();$('mShort').textContent=Math.min(10,scanRows.filter(x=>!x.low_liquidity).length);$('m波段').textContent='TOP 10';renderHomeAlerts();}catch(e){}await updateDBInfo()}
function renderHomeAlerts(){const a=currentTopRows();$('homeAlerts').innerHTML=a.length?`<div class="home-top10">${a.map((x,i)=>`<div class="home-top10-row"><b>${i+1}</b><span>${x.stock_name} <small>${x.stock_id}</small></span><strong>${x.short_score}分</strong></div>`).join('')}</div>`:'目前沒有足夠資料產生上市股票 TOP 10。請先同步行情並累積至少65根日K。';}

let entryRenderSeq=0;
async function showEntry(sid){
 const seq=++entryRenderSeq,id=String(sid);
 const m=currentTopRows().find(x=>String(x.stock_id)===id)||scanRows.find(x=>String(x.stock_id)===id);
 if(!m){$('entryResult').innerHTML='<div class="empty">找不到該股票，或有效日K不足65筆。</div>';return}
 const render=(price,label,detail='')=>{
  const liveModel={...m,close:price},a=entryPlan(liveModel,'短線'),b=entryPlan(liveModel,'波段');
  const block=(h,p)=>`<div class="result-block"><h4>${h}｜${p.status}</h4><div class="price-grid"><div class="price"><label>觀察進場區</label><strong>${fmt(p.lo)}～${fmt(p.hi)}</strong></div><div class="price stop"><label>停損參考</label><strong>${fmt(p.stop)}</strong></div><div class="price target"><label>第一目標</label><strong>${fmt(p.t1)}</strong></div><div class="price target"><label>第二目標</label><strong>${fmt(p.t2)}</strong></div></div><div class="list-row"><span>第一目標 R/R</span><b>${fmt(p.rr1)}</b></div><div class="list-row"><span>第二目標 R/R</span><b>${fmt(p.rr2)}</b></div><div class="list-row"><span>現價距離觀察區</span><b>${fmt(p.distance)}%</b></div><p class="muted">${p.note}</p></div>`;
  $('entryResult').innerHTML=`<div class="card"><h3>${m.stock_name}（${id}）｜${label}</h3><p class="muted">日K資料日期：${escapeHtml(m.date||'未知')}｜${detail}</p><div class="grid metrics"><article class="metric"><label>短線分數</label><strong>${m.short_score}</strong></article><article class="metric"><label>波段分數</label><strong>${m.swing_score}</strong></article><article class="metric"><label>進場時機</label><strong>${m.entry_timing_score}</strong></article><article class="metric"><label>追高風險</label><strong>${m.hot}</strong></article></div><p>${tag(m.breakout)} ${tag(m.entry_timing_status)}</p>${block('短線策略',a)}${block('波段策略',b)}<h4>突破與追高風險明細</h4><p class="muted">突破：${m.breakout}；追高風險：${m.hot}；原因：${m.hot_flags.join('、')||'無'}；ATR 波動率 ${fmt(m.ATR_pct)}%；20日均成交金額 NT$${fmt(m.money20,0)}。技術指標與評分仍依完整日K計算，評分公式未變更。</p></div>`;
 };
 render(m.close,`最近官方收盤價 ${fmt(m.close)}`,'盤中報價檢查中…');
 if(isTaiwanTradingSession()){
  try{const q=await getIntradayQuote(id);if(seq!==entryRenderSeq)return;render(q.price,`盤中最新成交價 ${fmt(q.price)}`,`報價時間：${q.time||'交易中'}｜報價日期：${q.date||'未提供'}｜來源：${q.source}｜日K收盤基準：${fmt(m.close)}（${m.date||'未知'}）`)}
  catch(e){if(seq!==entryRenderSeq)return;render(m.close,`最近官方收盤價 ${fmt(m.close)}`,`收盤資料日期：${m.date||'未知'}｜盤中報價未取得：${e.message}；目前價格以最近完整收盤價顯示。`)}
 }else render(m.close,`最近官方收盤價 ${fmt(m.close)}`,`收盤資料日期：${m.date||'未知'}｜目前非交易時段。`);
}
function ensureChartIndicatorPanels(){
 const view=$('view-chart');if(!view)return;
 let volume=$('volumeCanvas'),macd=$('macdCanvas'),kd=$('kdCanvas');
 if(!volume||!macd||!kd){
  let card=$('chartIndicatorsCard');
  if(!card){card=document.createElement('div');card.className='card chart-indicators-card';card.id='chartIndicatorsCard';
   card.innerHTML='<h3>技術指標分析</h3><h3 class="chart-panel-title">成交量與 5 日均量</h3><canvas id="volumeCanvas" class="indicator-canvas" height="140" aria-label="成交量與五日均量圖"></canvas><h3 class="chart-panel-title">MACD（DIF／訊號線／柱狀體）</h3><canvas id="macdCanvas" class="indicator-canvas" height="140" aria-label="MACD 技術指標圖"></canvas><h3 class="chart-panel-title">KD（K／D）</h3><canvas id="kdCanvas" class="indicator-canvas" height="140" aria-label="KD 技術指標圖"></canvas><div id="chartIndicatorValues" class="indicator-values" aria-live="polite"><div class="empty">繪製 K 線後顯示最新技術指標數值。</div></div><div id="chartSummary" class="muted"></div>';
   const patternCard=$('patterns')?.closest('.card');if(patternCard)patternCard.before(card);else view.append(card);
  }
 }
 ['volumeCanvas','macdCanvas','kdCanvas'].forEach(id=>{const cv=$(id);if(cv){cv.style.setProperty('display','block','important');cv.style.setProperty('visibility','visible','important');cv.style.setProperty('width','100%','important');cv.style.setProperty('min-height','138px','important');}});
}

async function drawChart(sid){
 ensureChartIndicatorPanels();
 const id=String(sid||'');if(!id){$('chartSummary').textContent='請先選擇股票。';return}
 let rows=groupStocks().get(id);if(!rows||rows.length<2)rows=(await getPrices(id)).sort((a,b)=>String(a.date).localeCompare(String(b.date)));
 if(!rows||rows.length<2){['klineCanvas','volumeCanvas','macdCanvas','kdCanvas'].forEach(cid=>{const cv=$(cid);if(cv){const c=cv.getContext('2d');c&&c.clearRect(0,0,cv.width,cv.height)}});$('chartSummary').textContent=`${id}｜本機沒有足夠的日K資料；請先同步這檔股票的歷史日K。`;return}
 const d=calc(rows).slice(-Number($('chartRange').value));
 const setup=(id,height)=>{const cv=$(id);if(!cv)return null;const w=Math.max(260,cv.clientWidth||cv.parentElement.clientWidth||320),ratio=window.devicePixelRatio||1;cv.width=Math.round(w*ratio);cv.height=Math.round(height*ratio);const ctx=cv.getContext('2d');ctx.setTransform(ratio,0,0,ratio,0,0);ctx.clearRect(0,0,w,height);return {cv,ctx,w,h:height}};
 const line=(ctx,arr,xs,y,color,width=1.5)=>{ctx.strokeStyle=color;ctx.lineWidth=width;ctx.beginPath();let started=false;arr.forEach((v,i)=>{if(!Number.isFinite(v))return;const xx=xs(i),yy=y(v);if(!started){ctx.moveTo(xx,yy);started=true}else ctx.lineTo(xx,yy)});if(started)ctx.stroke()};
 const n=d.length,pad={l:42,r:10,t:16,b:22},xstep=(Math.max(260,$('klineCanvas').clientWidth)-pad.l-pad.r)/n,xs=i=>pad.l+i*xstep+xstep/2;
 const price=setup('klineCanvas',300);if(!price)return;const {ctx:pc,w:pw,h:ph}=price;const min=Math.min(...d.map(x=>x.low)),max=Math.max(...d.map(x=>x.high)),py=v=>pad.t+(max-v)/(max-min||1)*(ph-pad.t-pad.b);
 pc.font='10px sans-serif';pc.fillStyle='#64748b';pc.strokeStyle='#e1e8f0';for(let i=0;i<5;i++){const val=min+(max-min)*i/4,yy=py(val);pc.beginPath();pc.moveTo(pad.l,yy);pc.lineTo(pw-pad.r,yy);pc.stroke();pc.fillText(val.toFixed(1),2,yy+3)}
 d.forEach((r,i)=>{const x=xs(i),color=r.close>=r.open?'#d64b50':'#16845d';pc.strokeStyle=color;pc.fillStyle=color;pc.beginPath();pc.moveTo(x,py(r.high));pc.lineTo(x,py(r.low));pc.stroke();const top=py(Math.max(r.open,r.close)),bot=py(Math.min(r.open,r.close));pc.fillRect(x-Math.max(1,xstep*.25),top,Math.max(2,xstep*.5),Math.max(1,bot-top))});
 [['MA5','#e05c45'],['MA20','#13a889'],['MA60','#9465d8']].forEach(([k,c])=>line(pc,d.map(x=>x[k]),xs,py,c));
 // Volume panel
 const vol=setup('volumeCanvas',132);if(vol){const {ctx,w,h}=vol,top=15,bottom=22,maxV=Math.max(1,...d.map(x=>x.volume||0),...d.map(x=>x.VOL_MA5||0)),y=v=>top+(maxV-v)/(maxV)*(h-top-bottom);ctx.font='10px sans-serif';ctx.fillStyle='#64748b';ctx.fillText('成交量',6,11);d.forEach((r,i)=>{ctx.fillStyle=r.close>=r.open?'#d64b50':'#16845d';const x=xs(i);ctx.fillRect(x-Math.max(1,xstep*.25),y(r.volume||0),Math.max(2,xstep*.5),h-bottom-y(r.volume||0))});line(ctx,d.map(x=>x.VOL_MA5),xs,y,'#2369aa',1.3)}
 // MACD panel
 const mac=setup('macdCanvas',132);if(mac){const {ctx,w,h}=mac,top=17,bottom=20,vals=d.flatMap(x=>[x.MACD||0,x.MACD_signal||0,x.MACD_HIST||0]),lim=Math.max(.01,...vals.map(Math.abs)),y=v=>top+(lim-v)/(2*lim)*(h-top-bottom),zero=y(0);ctx.font='10px sans-serif';ctx.fillStyle='#64748b';ctx.fillText('MACD',6,11);ctx.strokeStyle='#cbd5e1';ctx.beginPath();ctx.moveTo(pad.l,zero);ctx.lineTo(w-8,zero);ctx.stroke();d.forEach((r,i)=>{const v=r.MACD_HIST||0;ctx.fillStyle=v>=0?'#d64b50':'#16845d';const yy=y(v);ctx.fillRect(xs(i)-Math.max(1,xstep*.2),Math.min(zero,yy),Math.max(2,xstep*.4),Math.max(1,Math.abs(zero-yy)))});line(ctx,d.map(x=>x.MACD),xs,y,'#2369aa',1.3);line(ctx,d.map(x=>x.MACD_signal),xs,y,'#d97706',1.3)}
 // KD panel
 const kd=setup('kdCanvas',132);if(kd){const {ctx,w,h}=kd,top=17,bottom=20,y=v=>top+(100-v)/100*(h-top-bottom);ctx.font='10px sans-serif';ctx.fillStyle='#64748b';ctx.fillText('KD（0–100）',6,11);ctx.strokeStyle='#e1e8f0';[20,50,80].forEach(v=>{ctx.beginPath();ctx.moveTo(pad.l,y(v));ctx.lineTo(w-8,y(v));ctx.stroke();ctx.fillText(String(v),8,y(v)+3)});line(ctx,d.map(x=>x.K),xs,y,'#2369aa',1.5);line(ctx,d.map(x=>x.D),xs,y,'#d97706',1.5)}
 const latest=d.at(-1),prev=d.at(-2),volState=latest.volume>latest.VOL_MA5?'高於5日均量':latest.volume<latest.VOL_MA5?'低於5日均量':'接近5日均量';
 const macState=latest.MACD>latest.MACD_signal?'DIF在訊號線上方':'DIF在訊號線下方';
 const kdState=latest.K>latest.D?'K值高於D值':'K值低於D值';
 const crossState=latest.KD_GOLDEN?'最新日KD黃金交叉':latest.KD_DEATH?'最新日KD死亡交叉':'最新日無KD交叉';
 const iv=$('chartIndicatorValues');if(iv)iv.innerHTML=`<div class="indicator-value"><span>最新成交量</span><strong>${fmt(latest.volume,0)}</strong><small>${volState}｜5日均量 ${fmt(latest.VOL_MA5,0)}</small></div><div class="indicator-value"><span>MACD DIF</span><strong>${fmt(latest.MACD,3)}</strong><small>${macState}</small></div><div class="indicator-value"><span>MACD 訊號線</span><strong>${fmt(latest.MACD_signal,3)}</strong><small>柱狀體 ${fmt(latest.MACD_HIST,3)}</small></div><div class="indicator-value"><span>K 值</span><strong>${fmt(latest.K,2)}</strong><small>${kdState}</small></div><div class="indicator-value"><span>D 值</span><strong>${fmt(latest.D,2)}</strong><small>${crossState}</small></div><div class="indicator-value"><span>成交量變化</span><strong>${latest.VOL_MA5>latest.VOL_MA20?'短期均量增加':'短期均量未增加'}</strong><small>5日均量 ${fmt(latest.VOL_MA5,0)}／20日均量 ${fmt(latest.VOL_MA20,0)}</small></div>`;
 $('chartSummary').textContent=`${sid}｜${d[0].date}～${latest.date}｜收盤 ${fmt(latest.close)}｜MA5 ${fmt(latest.MA5)}｜MA20 ${fmt(latest.MA20)}｜MA60 ${fmt(latest.MA60)}｜KD ${fmt(latest.K)}/${fmt(latest.D)}｜MACD ${fmt(latest.MACD)}`;
 const r=d.at(-1),p=d.at(-2),body=Math.abs(r.close-r.open),range=r.high-r.low;let patterns=[];if(range>0&&body/range<.1)patterns.push('十字線候選');if(range>0&&Math.min(r.open,r.close)-r.low>body*2)patterns.push('錘子線候選');if(range>0&&r.high-Math.max(r.open,r.close)>body*2)patterns.push('流星線候選');if(r.low>p.high)patterns.push('向上跳空');if(r.high<p.low)patterns.push('向下跳空');$('patterns').innerHTML=patterns.length?patterns.map(x=>tag(x)).join(' '):'最新一根日K未偵測到上述型態候選。';
}
function csvOut(rows,filename){if(!rows.length){toast('沒有資料可匯出');return}const cols=Object.keys(rows[0]),csv='\ufeff'+[cols.join(','),...rows.map(r=>cols.map(c=>'"'+String(r[c]??'').replaceAll('"','""')+'"').join(','))].join('\r\n');download(new Blob([csv],{type:'text/csv;charset=utf-8'}),filename)}function download(blob,name){const a=document.createElement('a');a.href=URL.createObjectURL(blob);a.download=name;a.click();setTimeout(()=>URL.revokeObjectURL(a.href),1000)}
function dateAgo(days){const d=new Date();d.setDate(d.getDate()-days);return d.toISOString().slice(0,10)}
async function apiFetch(dataset,params={}){const token=await getToken(),headers={};if(token)headers.Authorization='Bearer '+token;const u=new URL(FIN);u.searchParams.set('dataset',dataset);Object.entries(params).forEach(([k,v])=>{if(v!==undefined&&v!==null&&v!=='')u.searchParams.set(k,v)});const res=await fetch(u,{headers});const ct=res.headers.get('content-type')||'';const body=await res.text();if(!ct.toLowerCase().includes('json')||body.trim().startsWith('<'))throw Error(`FinMind 回傳非 JSON（HTTP ${res.status}）。手機瀏覽器可能遇到 CORS 或代理頁面；請改用 GitHub Actions 雲端歷史建庫。`);let j;try{j=JSON.parse(body)}catch{throw Error('FinMind 回傳內容不是有效 JSON。請使用雲端歷史建庫。')}if(!res.ok||String(j.status)!=='200')throw Error(j.msg||`HTTP ${res.status}`);return j.data||[]}
async function updateUniverse(){try{$('updateMsg').textContent='正在取得 FinMind TaiwanStockInfo，篩選 TWSE 上市股票…';const data=await apiFetch('TaiwanStockInfo');const arr=data.filter(x=>String(x.type||'').toLowerCase()==='twse'&&/^\d{4,6}$/.test(String(x.stock_id||''))&&!/ETF|指數|權證|債券/i.test(String(x.stock_name||''))).map(x=>({stock_id:String(x.stock_id),stock_name:x.stock_name,market_type:'twse',industry_category:x.industry_category||'',updated_at:new Date().toISOString()}));if(!arr.length)throw Error('TWSE 股票清單為空，保留原清單');await delAll('universe');await bulkPut('universe',arr);$('updateMsg').textContent=`TWSE 上市股票清單更新完成：${arr.length} 檔（已排除上櫃）。`;await refreshUI();toast('TWSE 上市股票清單已更新')}catch(e){$('updateMsg').textContent='更新失敗：'+e.message+'。原有清單已保留。'}}

async function apiBudget(){const x=await getOne('kv','api_calls')||{value:[]};const now=Date.now(),calls=(x.value||[]).filter(t=>now-t<3600000);await setKV('api_calls',calls);return calls.length}
async function logApi(){const x=await getOne('kv','api_calls')||{value:[]};x.value=(x.value||[]).filter(t=>Date.now()-t<3600000);x.value.push(Date.now());await put('kv',x)}
async function updatePrices(){const univ=(await getAll('universe')).filter(x=>x.market_type==='twse');if(!univ.length){toast('請先更新 TWSE 上市股票清單');return}const lim=Number($('updateLimit').value),days=Number($('updateDays').value);let state=await getOne('kv','update_state')||{value:{cursor:0}};let cursor=state.value.cursor||0;updateStop=false;let processed=0;for(let i=cursor;i<univ.length&&processed<lim;i++){if(updateStop)break;const used=await apiBudget();if(used>=SAFE_HOURLY){$('updateMsg').textContent=`本機額度保護：近60分鐘已記錄${used}/${SAFE_HOURLY}次；進度 ${i}/${univ.length}，稍後可續跑。`;break}const stock=univ[i];try{const existing=await getPrices(stock.stock_id),last=existing.at(-1)?.date;const start=last?dateAgo(7):dateAgo(days);await logApi();const data=await apiFetch('TaiwanStockPrice',{data_id:stock.stock_id,start_date:start,end_date:new Date().toISOString().slice(0,10)});const clean=data.map(r=>normRow({...r,stock_name:stock.stock_name})).filter(r=>r.stock_id&&r.date&&[r.open,r.high,r.low,r.close].every(v=>Number.isFinite(v)&&v>0));await bulkPut('prices',clean);processed++;cursor=i+1;await setKV('update_state',{cursor});$('updateProgress').style.width=(cursor/univ.length*100)+'%';$('updateMsg').textContent=`TWSE 行情更新 ${cursor}/${univ.length}；本輪成功 ${processed} 檔。`}catch(e){$('updateMsg').textContent=`${stock.stock_id} 更新失敗：${e.message}。已停在此檔，稍後可續跑，不會跳過。`;break}}if(cursor>=univ.length){cursor=0;await setKV('update_state',{cursor});$('updateMsg').textContent=`本輪 TWSE 行情更新完成：成功 ${processed} 檔，共 ${univ.length} 檔。`}await refreshUI();toast('TWSE 行情批次處理結束')}

function runBacktestOne(rows,horizon,capital,fee,tax,slip){const d=calc(rows),maxHold=horizon==='短線'?20:60,threshold=horizon==='短線'?55:58;let cash=capital,qty=0,entry=0,entryDate='',stop=0,t1=0,t2=0,partial=false,trades=[],sigDate='';for(let i=65;i<d.length-1;i++){const r=d[i],n=d[i+1];if(qty===0){let m;try{m=scoreStock(d.slice(0,i+1))}catch{continue}if(m.money20<LIQ||m.hot==='高'||(horizon==='短線'?m.short_score:m.swing_score)<threshold)continue;const plan=entryPlan(m,horizon);if(!plan.lo||!plan.hi)continue;const fill=Math.max(n.open,plan.lo);if(fill>plan.hi||fill<=0)continue;entry=fill*(1+slip);qty=Math.floor(cash/(entry*(1+fee)));if(qty<=0){qty=0;continue}cash-=qty*entry*(1+fee);entryDate=n.date;sigDate=r.date;stop=plan.stop;t1=plan.t1;t2=plan.t2;partial=false;continue}let exitReason='',exitPrice=0;if(n.low<=stop){exitPrice=Math.min(n.open,stop);exitReason='停損'}else if(!partial&&n.high>=t1){const sell=Math.floor(qty*.5),px=t1*(1-slip),proceeds=sell*px;cash+=proceeds*(1-fee-tax);qty-=sell;partial=true}if(qty>0&&n.high>=t2){exitPrice=t2;exitReason='第二目標'}if(!exitReason&&i-(d.findIndex(x=>x.date===entryDate))>=maxHold-1){exitPrice=n.close;exitReason='持有期屆滿'}if(exitReason&&qty>0){const px=exitPrice*(1-slip),proceeds=qty*px*(1-fee-tax),pnl=proceeds-qty*entry;cash+=proceeds;trades.push({訊號日期:sigDate,進場日期:entryDate,出場日期:n.date,進場價:entry,出場價:px,股數:qty,淨損益:pnl,淨報酬率:pnl/(qty*entry)*100,出場原因:exitReason});qty=0;entry=0}}if(qty>0){const last=d.at(-1),proceeds=qty*last.close*(1-slip)*(1-fee-tax),pnl=proceeds-qty*entry;trades.push({訊號日期:sigDate,進場日期:entryDate,出場日期:last.date,進場價:entry,出場價:last.close,股數:qty,淨損益:pnl,淨報酬率:pnl/(qty*entry)*100,出場原因:'資料期末平倉'});}return trades}
async function executeBacktest(){const ids=$('btStocks').value.split(',').map(x=>x.trim()).filter(Boolean),h=$('btHorizon').value,years=Number($('btYears').value),cap=Number($('btCapital').value),fee=Number($('btFee').value),tax=Number($('btTax').value),slip=Number($('btSlip').value);if(!ids.length){toast('請輸入至少一個股票代號');return}const start=dateAgo(365*years);let all=[];for(const sid of ids){const rows=(await getPrices(stockId(sid))).filter(x=>x.date>=start);if(rows.length<100)continue;for(const hh of h==='兩種都跑'?['短線','波段']:[h])all.push(...runBacktestOne(rows,hh,cap,fee,tax,slip).map(t=>({...t,股票:sid,策略:hh})));}if(!all.length){$('btResults').innerHTML='<div class="empty">沒有交易紀錄。請確認已匯入足夠的歷史日K、至少約一年以上且涵蓋訊號所需指標。</div>';return}const ret=all.map(x=>x.淨報酬率),wins=ret.filter(x=>x>0).length,eq=ret.reduce((a,b)=>a*(1+b/100),1),gp=all.filter(x=>x.淨損益>0).reduce((a,b)=>a+b.淨損益,0),gl=Math.abs(all.filter(x=>x.淨損益<0).reduce((a,b)=>a+b.淨損益,0));let curve=1,peak=1,dd=0;ret.forEach(r=>{curve*=1+r/100;peak=Math.max(peak,curve);dd=Math.min(dd,(curve/peak-1)*100)});const summary={日期:new Date().toISOString(),股票:ids,策略:h,交易筆數:all.length,勝率:(wins/all.length*100).toFixed(2)+'%',平均單筆報酬:(ret.reduce((a,b)=>a+b,0)/ret.length).toFixed(2)+'%',交易序列複利報酬:((eq-1)*100).toFixed(2)+'%',最大回撤:dd.toFixed(2)+'%',Profit_Factor:gl? (gp/gl).toFixed(2):'—'};await put('backtests',{created_at:summary.日期,summary,trades:all});$('btResults').innerHTML=`<div class="card"><h3>回測結果｜${h}</h3><div class="grid metrics">${[['交易筆數',summary.交易筆數],['勝率',summary.勝率],['平均單筆報酬',summary.平均單筆報酬],['交易序列複利',summary.交易序列複利報酬],['最大回撤',summary.最大回撤],['Profit Factor',summary.Profit_Factor]].map(([a,b])=>`<article class="metric"><label>${a}</label><strong>${b}</strong></article>`).join('')}</div><p class="muted">此為本機日K模擬結果；目前為逐筆交易序列估算，非完整資金占用組合績效。請檢查資料完整性與成本假設。</p><button id="btExport">匯出交易紀錄 CSV</button></div><div class="card"><h3>交易明細</h3><div class="table-wrap">${table(all,['股票','策略','訊號日期','進場日期','出場日期','進場價','出場價','股數','淨損益','淨報酬率','出場原因'])}</div></div>`;$('btExport').onclick=()=>csvOut(all,'V1.6.5_backtest_trades.csv')}
function parseStockInput(el){return stockId($(el).value)}
async function renderOtherDataset(sid,datasets,target){const d=[];for(const ds of datasets){const x=await getOne('dataset',ds+'_'+sid);if(x?.data?.length)d.push({name:ds,data:x.data})}$(target).innerHTML=d.length?d.map(x=>`<div class="result-block"><b>${x.name}</b><div class="muted">已保存 ${x.data.length} 筆資料；最新日期 ${x.data.at(-1).date||'未提供'}</div></div>`).join(''):'尚無本機資料。請先在設定中使用 FinMind 更新或匯入資料。'}
function renderReport(sid){const m=scanRows.find(x=>x.stock_id===sid);if(!m){$('reportResult').textContent='找不到股票或資料不足。';return}const a=entryPlan(m,'短線'),b=entryPlan(m,'波段');$('reportResult').innerHTML=`<div class="result-block"><h4>${m.stock_name}（${sid}）規則式研究報告</h4><p>短線評分 ${m.short_score}/100；波段評分 ${m.swing_score}/100；進場時機 ${m.entry_timing_score}/100。</p><p>趨勢：收盤 ${fmt(m.close)}，MA5 ${fmt(m.MA5)}，MA20 ${fmt(m.MA20)}，MA60 ${fmt(m.MA60)}。</p><p>動能：RSI ${fmt(m.RSI)}，KD ${fmt(m.K)}／${fmt(m.D)}，量比 ${fmt(m.volume_ratio)}。</p><p>風險：${m.hot}；${m.hot_flags.join('、')||'未觸發追高條件'}；${m.breakout}。</p><p>短線情境：${a.status}，觀察區 ${fmt(a.lo)}～${fmt(a.hi)}。</p><p>波段情境：${b.status}，觀察區 ${fmt(b.lo)}～${fmt(b.hi)}。</p><p class="muted">此報告只根據目前本機已保存的技術資料；未取得的法人、財報、新聞不作推測。分數不是上漲機率。</p></div>`}
function updateStockOpts(){refreshUI()}

async function notifyUpdateComplete(title,body,tag){try{if('serviceWorker'in navigator&&Notification.permission==='granted'){const reg=await navigator.serviceWorker.ready;await reg.showNotification(title,{body,icon:'./icons/icon-192.png',tag,renotify:false})}else{toast(body)}}catch(e){console.warn('notification',e);toast(body)}}
function taipeiToday(){return new Intl.DateTimeFormat('en-CA',{timeZone:'Asia/Taipei',year:'numeric',month:'2-digit',day:'2-digit'}).format(new Date())}
function fmtTaipeiTime(value){if(!value)return '尚無紀錄';const d=new Date(value);if(Number.isNaN(d.getTime()))return String(value);return new Intl.DateTimeFormat('zh-TW',{timeZone:'Asia/Taipei',year:'numeric',month:'2-digit',day:'2-digit',hour:'2-digit',minute:'2-digit',hour12:false}).format(d)}
function renderMarketStatus(data, syncError=''){
 const headline=$('marketStatusHeadline'),badge=$('marketStatusBadge'),trade=$('marketStatusTradeDate'),updated=$('marketStatusUpdatedAt'),count=$('marketStatusCount'),source=$('marketStatusSource'),note=$('marketStatusNote');if(!headline)return;
 const d=data||{};const tradeDate=String(d.trade_date||'');const today=taipeiToday();
 trade.textContent=tradeDate||'尚無資料';updated.textContent=fmtTaipeiTime(d.updated_at);count.textContent=Number.isFinite(Number(d.count))&&Number(d.count)>0?Number(d.count).toLocaleString()+' 檔':'—';source.textContent=d.source?.includes('TWSE')?'TWSE OpenAPI':'TWSE 官方行情';
 badge.className='tag blue';
 if(!tradeDate){headline.textContent='尚未取得雲端行情資料';badge.textContent='未取得';note.textContent=syncError?`目前無法讀取行情狀態：${syncError}`:'請確認 GitHub Actions 的 Daily TWSE close snapshot 是否已成功執行。';return}
 if(tradeDate===today){headline.textContent='今日收盤行情已發布';badge.className='tag green';badge.textContent='今日已更新';note.textContent='已取得今日交易日收盤資料。此為每日收盤日線，不是盤中即時報價。'}
 else {headline.textContent=`目前最新資料截至 ${tradeDate}`;badge.className='tag gold';badge.textContent='等待新交易日資料';note.textContent=`尚未取得 ${today} 的收盤資料；可能是尚未到收盤發布時間、官方資料尚未更新，或今日為休市日。週末及休市日以最近一個交易日為準。`}
 if(syncError)note.textContent+='；本次裝置同步未完成：'+syncError+'。畫面保留最後一次成功發布的資料日期。';
}
async function loadMarketStatus(syncError=''){
 try{const r=await fetch(MARKET_STATUS+'?v='+Date.now(),{cache:'no-store'});if(!r.ok)throw Error('HTTP '+r.status);const d=await r.json();renderMarketStatus(d,syncError);return d}
 catch(e){const localDate=await getOne('kv','cloud_trade_date'),localUpdated=await getOne('kv','cloud_updated_at');if(localDate?.value){renderMarketStatus({trade_date:localDate.value,updated_at:localUpdated?.value,source:'TWSE 官方行情'},syncError||e.message);return null}renderMarketStatus(null,syncError||e.message);return null}
}
async function syncCloudData({silent=false}={}){
 if(cloudSyncBusy)return {updated:false,error:'同步作業進行中'};
 cloudSyncBusy=true;
 try{
  $('cloudMsg').textContent='正在檢查雲端每日行情…';
  const res=await fetch(CLOUD_DATA+'?v='+Date.now(),{cache:'no-store'});
  if(!res.ok)throw Error('雲端資料尚未發布（HTTP '+res.status+'）');
  const pack=await res.json();
  const tradeDate=String(pack.trade_date||'').slice(0,10);
  if(!/^\d{4}-\d{2}-\d{2}$/.test(tradeDate)||!Array.isArray(pack.rows)||!pack.rows.length)throw Error('雲端行情檔格式不完整或交易日期無效');
  const rows=pack.rows.map(r=>normRow(r)).filter(r=>r.stock_id&&r.date&&[r.open,r.high,r.low,r.close].every(v=>Number.isFinite(v)&&v>0));
  if(!rows.length)throw Error('雲端行情沒有可用的有效日K資料');
  const rowDates=[...new Set(rows.map(r=>String(r.date).slice(0,10)))];
  if(rowDates.length!==1||rowDates[0]!==tradeDate)throw Error(`行情日期不一致：檔案日期 ${tradeDate}；資料日期 ${rowDates.join('、')||'無有效日期'}。拒絕寫入`);
  const prev=await getOne('kv','cloud_trade_date'),prevDate=String(prev?.value||'').slice(0,10);
  if(prevDate&&tradeDate<prevDate)throw Error(`雲端資料日期 ${tradeDate} 早於本機已保存日期 ${prevDate}，拒絕舊資料覆蓋`);
  const univ=Array.isArray(pack.universe)?pack.universe:[];
  const twseUniv=univ.filter(x=>x&&x.market_type==='twse'&&/^\d{4,6}$/.test(String(x.stock_id||'')));
  if(twseUniv.length){await delAll('universe');await bulkPut('universe',twseUniv)}
  await bulkPut('prices',rows);
  await setKV('cloud_trade_date',tradeDate);
  await setKV('cloud_updated_at',pack.updated_at||new Date().toISOString());
  await refreshUI();
  await syncCloudRanking({silent:true});
  renderMarketStatus({...pack,trade_date:tradeDate,count:rows.length});
  const msg=`雲端行情同步完成：${tradeDate}，${rows.length} 筆日K，上市股票 ${twseUniv.length} 檔。`;
  $('cloudMsg').textContent=msg;
  const isNew=prevDate!==tradeDate;
  if(isNew){await notifyUpdateComplete('台股 AI 雲端行情更新完成',msg,'twstock-cloud-'+tradeDate)}
  else if(!silent){toast('雲端資料已是最新交易日')}
  return {updated:isNew,trade_date:tradeDate,count:rows.length};
 }catch(e){
  $('cloudMsg').textContent='雲端同步暫時無法完成：'+e.message+'。可稍後重試，原有本機資料保留。';
  await loadMarketStatus(e.message);
  if(!silent)toast('雲端同步失敗，保留本機資料');
  return {updated:false,error:e.message};
 }finally{cloudSyncBusy=false}
}
async function syncCloudHistory(){
 if(historySyncBusy)return;historySyncBusy=true;
 const msgEl=$('historyMsg'),bar=$('historyProgressBar'),detail=$('historyProgressDetail');
 const show=(text,pct=null,detailText='')=>{if(msgEl)msgEl.textContent=text;if(bar&&pct!==null)bar.style.width=Math.max(0,Math.min(100,pct))+'%';if(detail)detail.textContent=detailText};
 try{
  show('正在讀取雲端歷史資料清單…',0,'準備檢查已完成批次');
  const mr=await fetch(HISTORY_MANIFEST+'?v='+Date.now(),{cache:'no-store'});if(!mr.ok)throw Error('找不到歷史資料 manifest；請先執行 GitHub Actions 歷史建庫批次。');
  const manifest=await mr.json(),parts=(manifest.parts||[]).slice().sort((a,b)=>a.batch-b.batch);if(!parts.length)throw Error('目前尚無已完成的歷史資料批次。');
  let totalRows=0,totalStocks=0,skipped=0,processed=0;
  for(let i=0;i<parts.length;i++){
   const part=parts[i],marker=await getOne('kv','history_batch_'+part.batch),expected=String(part.updated_at||'');
   if(marker&&String(marker.value?.updated_at||'')===expected&&Number(marker.value?.rows||0)===Number(part.rows||0)){
    skipped++;processed++;show(`已確認批次 ${part.batch} 已同步，略過重複下載（${processed}/${parts.length}）`,processed/parts.length*100,`已完成 ${skipped} 批；本次新增 0 筆`);continue;
   }
   const url=`./data/history/${part.file}?v=${encodeURIComponent(expected||Date.now())}`;
   show(`批次 ${part.batch}：下載中…（${i+1}/${parts.length}）`,i/parts.length*100,`雲端資料 ${Number(part.rows||0).toLocaleString()} 筆`);
   const res=await fetch(url,{cache:'no-store'});if(!res.ok)throw Error(`${part.file} 下載失敗（HTTP ${res.status}）`);
   if(!('DecompressionStream'in window))throw Error('目前瀏覽器不支援 gzip 解壓縮，請更新 Chrome。');
   if(!res.body?.getReader)throw Error('瀏覽器不支援串流下載，請更新 Chrome 後重試。');
   const reader=res.body.pipeThrough(new DecompressionStream('gzip')).getReader(),decoder=new TextDecoder();
   let carry='',chunk=[],batchRows=0,validRows=0,lastUi=0;
   const flush=async()=>{if(!chunk.length)return;const n=chunk.length;await bulkPut('prices',chunk);batchRows+=n;validRows+=n;totalRows+=n;chunk=[];await setKV('history_progress',{batch:part.batch,partIndex:i+1,totalParts:parts.length,rows:batchRows,updated_at:expected,stage:'writing',saved_at:new Date().toISOString()});};
   const consume=async(line)=>{if(!line.trim())return;let raw;try{raw=JSON.parse(line)}catch{return}const row=normRow(raw);if(!row.stock_id||!row.date||![row.open,row.high,row.low,row.close].every(v=>Number.isFinite(v)&&v>0))return;chunk.push(row);if(chunk.length>=1000)await flush()};
   try{
    while(true){const {value,done}=await reader.read();if(done)break;carry+=decoder.decode(value,{stream:true});let cut;while((cut=carry.indexOf('\n'))>=0){const line=carry.slice(0,cut);carry=carry.slice(cut+1);await consume(line)}
     const now=Date.now();if(now-lastUi>700){show(`批次 ${part.batch}：解析／寫入中…（${i+1}/${parts.length}）`,(i+Math.min(.95,batchRows/Math.max(1,Number(part.rows||1))))/parts.length*100,`本批已寫入 ${batchRows.toLocaleString()} / 約 ${Number(part.rows||0).toLocaleString()} 筆`);lastUi=now;}
    }
    carry+=decoder.decode();if(carry.trim())await consume(carry);await flush();
   }catch(err){try{await reader.cancel()}catch{}throw err}
   await setKV('history_batch_'+part.batch,{rows:part.rows,updated_at:part.updated_at,completed_at:new Date().toISOString()});
   totalStocks+=Number(part.stocks||0);processed++;await refreshUI();
   show(`批次 ${part.batch} 完成（${processed}/${parts.length}）`,processed/parts.length*100,`本批寫入 ${batchRows.toLocaleString()} 筆；已略過 ${skipped} 個已完成批次`);
  }
  const allStocks=parts.reduce((n,x)=>n+Number(x.stocks||0),0),allExpected=parts.reduce((n,x)=>n+Number(x.rows||0),0);
  const msg=`歷史日 K 同步完成：${parts.length} 個批次、${allStocks.toLocaleString()} 檔股票、雲端約 ${allExpected.toLocaleString()} 筆；本次新增／更新 ${totalRows.toLocaleString()} 筆，略過已完成 ${skipped} 批。`;
  show(msg,100,`manifest 股票總數 ${Number(manifest.total_stocks||allStocks).toLocaleString()}；雲端批次涵蓋 ${allStocks.toLocaleString()} 檔。`);
  await setKV('history_manifest',{updated_at:manifest.updated_at||'',total_stocks:manifest.total_stocks||allStocks,total_rows:allExpected,parts:parts.length});
  await setKV('history_progress',{stage:'complete',completed_parts:parts.length,total_parts:parts.length,updated_at:manifest.updated_at||'',completed_at:new Date().toISOString()});
  await notifyUpdateComplete('台股 AI 歷史資料同步完成',msg,'twstock-history-'+(manifest.updated_at||parts.length));toast('歷史日 K 同步完成');return {parts:parts.length,stocks:allStocks,rows:totalRows,skipped};
 }catch(e){show('歷史資料同步中斷：'+e.message+'。已完成批次會保留；重新按同步會略過已完成批次，未完成批次會安全重跑。',null,'目前已寫入資料不會清除。');toast('歷史資料同步中斷，已保留資料');}
 finally{historySyncBusy=false;}
}
function startCloudAutoSync(){if(cloudPollTimer)clearInterval(cloudPollTimer);syncCloudData({silent:true});cloudPollTimer=setInterval(()=>{if(document.visibilityState==='visible')syncCloudData({silent:true})},10*60*1000);document.addEventListener('visibilitychange',()=>{if(document.visibilityState==='visible')syncCloudData({silent:true})});}
async function notifyImportant(){if(!('Notification'in window)||Notification.permission!=='granted')return;const alerts=scanRows.filter(x=>x.hot==='高'||x.breakout==='放量突破20日高點').slice(0,3);if(!alerts.length)return;const body=alerts.map(x=>`${x.stock_name} ${x.stock_id}：${x.breakout}／追高${x.hot}`).join('；');try{const reg=await navigator.serviceWorker.ready;await reg.showNotification('台股 AI 重要訊號',{body,icon:'./icons/icon-192.png',tag:'twstock-important-'+new Date().toISOString().slice(0,10)})}catch(e){console.warn(e)}}
function runKdBacktest(){const sid=stockId($('kdBtStock').value),rows=groupStocks().get(sid);if(!rows||rows.length<70){$('kdBtResult').textContent='資料不足，至少需要70根日K。';return}const d=calc(rows),stopPct=(Number($('kdBtStop').value)||8)/100;let cash=500000,qty=0,entry=0,entryDate='',trades=[];for(let i=1;i<d.length-1;i++){const r=d[i],n=d[i+1];if(!qty&&r.KD_GOLDEN){const px=n.open*1.001;if(!(px>0))continue;qty=Math.floor(cash/(px*1.001425));if(qty<=0)continue;entry=px;entryDate=n.date;cash-=qty*entry*1.001425}else if(qty){const stop=entry*(1-stopPct),exit=n.low<=stop||r.KD_DEATH;if(exit){const px=(n.low<=stop?Math.min(n.open,stop):n.open)*.999;const proceeds=qty*px*(1-.001425-.003),pnl=proceeds-qty*entry;cash+=proceeds;trades.push({進場日期:entryDate,出場日期:n.date,進場價:entry,出場價:px,股數:qty,淨損益:pnl,淨報酬率:pnl/(qty*entry)*100,出場原因:n.low<=stop?'停損':'KD死亡交叉'});qty=0}}}if(qty){const r=d.at(-1),px=r.close*.999,proceeds=qty*px*(1-.001425-.003),pnl=proceeds-qty*entry;trades.push({進場日期:entryDate,出場日期:r.date,進場價:entry,出場價:px,股數:qty,淨損益:pnl,淨報酬率:pnl/(qty*entry)*100,出場原因:'期末平倉'})}if(!trades.length){$('kdBtResult').textContent='回測期間沒有符合 KD 黃金交叉的交易。';return}const win=trades.filter(x=>x.淨損益>0).length,net=trades.reduce((a,b)=>a+b.淨損益,0);$('kdBtResult').innerHTML=`交易 ${trades.length} 筆｜勝率 ${(win/trades.length*100).toFixed(1)}%｜淨損益 NT$${fmt(net,0)}<div class="table-wrap">${table(trades,Object.keys(trades[0]))}</div><button id="kdBtExport">匯出 KD 回測 CSV</button>`;$('kdBtExport').onclick=()=>csvOut(trades,`${sid}_KD_backtest.csv`)}

async function updateDBInfo(){const p=await getAll('prices'),u=await getAll('universe'),b=await getAll('backtests'),q=await apiBudget();$('dbInfo').innerHTML=`股票清單：${u.length.toLocaleString()} 檔<br>日K資料：${p.length.toLocaleString()} 筆<br>回測紀錄：${b.length} 次<br>近60分鐘 API 請求記錄：${q}/${SAFE_HOURLY}<br>資料庫：IndexedDB（僅本機瀏覽器）`}

// V1.9.0: personal watchlist + optional Supabase account sync. Intraday feed is intentionally not enabled until a licensed free source is verified.
function readWatchLocal(){return getOne('kv','personal_watchlist').then(x=>x?.value||[])}
async function writeWatchLocal(rows){await setKV('personal_watchlist',rows);renderWatchlist()}
function supaCfg(){const saved=window.__SUPABASE_CONFIG__||{};let local={};try{local=JSON.parse(localStorage.getItem('twstock_supa_config')||'{}')}catch{};return {url:(saved.url||local.url||$('supabaseUrlInput')?.value||'').trim().replace(/\/$/,''),key:(saved.anonKey||local.anonKey||$('supabaseAnonInput')?.value||'').trim()}}
async function supaToken(){const x=await getOne('kv','supabase_session');return x?.value?.access_token||''}
async function supaRequest(path,opts={}){const c=supaCfg();if(!c.url||!c.key)throw Error('尚未設定 Supabase URL／anon key');const token=await supaToken();const headers={apikey:c.key,'Content-Type':'application/json',...(opts.headers||{})};if(token)headers.Authorization='Bearer '+token;const r=await fetch(c.url+path,{...opts,headers});const t=await r.text();let j;try{j=t?JSON.parse(t):null}catch{j=t}if(!r.ok)throw Error(j?.message||j?.msg||j?.error_description||`Supabase HTTP ${r.status}`);return j}
async function renderWatchlist(){const rows=await readWatchLocal();watchRowsCache=Array.isArray(rows)?rows:[];refreshChartOptions();const el=$('watchListRows');if(!el)return;if(!rows.length){el.innerHTML='<div class="empty">尚未加入追蹤股票。可輸入上市股票代號新增。</div>';return}el.innerHTML=rows.map(x=>`<div class="watch-row"><div><strong>${escapeHtml(x.stock_name||x.stock_id)}（${escapeHtml(x.stock_id)}）</strong><small>${escapeHtml(x.category||'觀察')}｜${escapeHtml(x.note||'')}</small></div><div class="watch-actions"><button data-watch-eval="${escapeHtml(x.stock_id)}">評估</button><button data-watch-chart="${escapeHtml(x.stock_id)}">K線</button><button data-watch-del="${escapeHtml(x.stock_id)}" class="danger">移除</button></div></div>`).join('');el.querySelectorAll('[data-watch-del]').forEach(b=>b.onclick=async()=>{const sid=b.dataset.watchDel;await writeWatchLocal((await readWatchLocal()).filter(x=>x.stock_id!==sid));try{if(await supaToken())await supaRequest('/rest/v1/personal_watchlist?stock_id=eq.'+encodeURIComponent(sid),{method:'DELETE',headers:{Prefer:'return=minimal'}})}catch(e){$('watchSyncStatus').textContent='雲端刪除尚未同步：'+e.message} });el.querySelectorAll('[data-watch-eval]').forEach(b=>b.onclick=()=>openWatchEvaluation(b.dataset.watchEval));/* K-line buttons are handled by capture-phase delegation above. */}
function escapeHtml(v){return String(v??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]))}
async function addWatchStock(){const raw=$('watchStockInput').value.trim(),sid=stockId(raw),u=(await getAll('universe')).find(x=>String(x.stock_id)===sid);if(!/^\d{4,6}$/.test(sid)||!u||u.market_type!=='twse'){toast('請輸入目前上市股票清單中的有效代號');return}const rows=await readWatchLocal();if(rows.some(x=>x.stock_id===sid)){toast('這檔股票已在追蹤清單');return}rows.push({stock_id:sid,stock_name:u.stock_name,category:$('watchCategory').value,note:$('watchNoteInput').value.trim(),created_at:new Date().toISOString(),updated_at:new Date().toISOString()});await writeWatchLocal(rows);$('watchStockInput').value='';$('watchNoteInput').value='';await syncWatchToCloudIfReady();toast('已加入個人追蹤清單')}
async function getIntradayQuote(sid){
  // V1.9.6: TWSE MIS first, Yahoo Finance chart as a browser-CORS fallback.
  // Quote data is display-only; never writes to daily OHLC or scoring inputs.
  const today=new Intl.DateTimeFormat('en-CA',{timeZone:'Asia/Taipei',year:'numeric',month:'2-digit',day:'2-digit'}).format(new Date()).replaceAll('-','');
  const requestJson=async(url,headers={})=>{
    const controller=new AbortController(),timer=setTimeout(()=>controller.abort(),9000);
    try{const res=await fetch(url,{cache:'no-store',signal:controller.signal,headers});if(!res.ok)throw Error(`HTTP ${res.status}`);return await res.json()}
    finally{clearTimeout(timer)}
  };
  const errors=[];
  // Primary: TWSE MIS.
  try{
    const url=`https://mis.twse.com.tw/stock/api/getStockInfo.jsp?ex_ch=tse_${encodeURIComponent(sid)}.tw&json=1&delay=0&_=${Date.now()}`;
    const j=await requestJson(url,{Accept:'application/json'});
    const q=(j.msgArray||[]).find(x=>x.c===String(sid));
    if(!q)throw Error('TWSE 未回傳此股票報價');
    const price=Number(q.z),previous=Number(q.y),d=String(q.d||'').trim(),t=String(q.t||'').trim();
    if(!Number.isFinite(price)||price<=0)throw Error('TWSE 尚無有效成交價');
    if(d&&d!==today)throw Error(`TWSE 報價日期 ${d} 非今日`);
    return {price,previous:Number.isFinite(previous)&&previous>0?previous:null,time:t,date:d,volume:q.tv||'',source:'TWSE 基本市況報導',kind:'intraday'};
  }catch(e){errors.push(`TWSE：${e.message||'連線失敗'}`)}
  // Fallback: Yahoo Finance chart endpoint. Validate the timestamp is Taiwan today.
  try{
    const url=`https://query1.finance.yahoo.com/v8/finance/chart/${encodeURIComponent(sid)}.TW?range=1d&interval=1m&_=${Date.now()}`;
    const j=await requestJson(url,{Accept:'application/json'});
    const result=j?.chart?.result?.[0],meta=result?.meta;
    if(j?.chart?.error)throw Error(j.chart.error.description||'Yahoo 回傳錯誤');
    const price=Number(meta?.regularMarketPrice),previous=Number(meta?.chartPreviousClose||meta?.previousClose);
    const ts=Number(meta?.regularMarketTime||result?.timestamp?.at(-1));
    if(!Number.isFinite(price)||price<=0||!Number.isFinite(ts))throw Error('Yahoo 未提供有效成交價或時間');
    const date=new Intl.DateTimeFormat('en-CA',{timeZone:'Asia/Taipei',year:'numeric',month:'2-digit',day:'2-digit'}).format(new Date(ts*1000)).replaceAll('-','');
    if(date!==today)throw Error(`Yahoo 報價日期 ${date} 非今日`);
    const time=new Intl.DateTimeFormat('zh-TW',{timeZone:'Asia/Taipei',hour:'2-digit',minute:'2-digit',second:'2-digit',hour12:false}).format(new Date(ts*1000));
    return {price,previous:Number.isFinite(previous)&&previous>0?previous:null,time,date,volume:'',source:'Yahoo Finance（TWSE 股票代碼 .TW）',kind:'intraday'};
  }catch(e){errors.push(`Yahoo：${e.message||'連線失敗'}`)}
  throw Error(errors.join('；'));
}
function isTaiwanTradingSession(){const now=new Date(),parts=new Intl.DateTimeFormat('en-GB',{timeZone:'Asia/Taipei',weekday:'short',hour:'2-digit',minute:'2-digit',hourCycle:'h23'}).formatToParts(now),p=Object.fromEntries(parts.map(x=>[x.type,x.value])),mins=Number(p.hour)*60+Number(p.minute);return ['Mon','Tue','Wed','Thu','Fri'].includes(p.weekday)&&mins>=540&&mins<=810}
async function evaluateCustomStock(raw){
 const sid=stockId(raw),rows=await getPrices(sid);
 if(!rows||rows.length<65){$('customEvalResult').textContent='本機至少需要 65 根日 K。請先完成雲端歷史日 K 同步。';return}
 let m;try{m=scoreStock(rows);m.stock_name=rows.at(-1).stock_name||sid}catch(e){$('customEvalResult').textContent='此股票歷史日 K 無法完成評估：'+e.message;return}
 const horizon=$('customHorizon').value,latestClose=m.close,latestDate=m.date||rows.at(-1)?.date||'未提供';
 let quote=null,quoteError='';
 if(isTaiwanTradingSession())try{quote=await getIntradayQuote(sid)}catch(e){quoteError=e.message||'盤中報價暫時無法取得'}
 const evalPrice=quote?.price||latestClose,evalModel={...m,close:evalPrice},plan=entryPlan(evalModel,horizon);
 const quoteLabel=quote?`盤中最新成交價：${fmt(quote.price)}｜報價時間：${escapeHtml(quote.time||'交易中')}`:`最新官方收盤價：${fmt(latestClose)}｜收盤資料日期：${escapeHtml(latestDate)}`;
 const quoteNote=quote?'盤中價格只用於目前價格、距離觀察區及狀態判斷；技術指標與評分仍以最近完整日 K 計算。':`盤中報價未取得，已回退至最近官方收盤價。${quoteError?`原因：${escapeHtml(quoteError)}。`:''}`;
 $('customEvalResult').innerHTML=`<div class="result-block"><div class="section-head"><h4>${escapeHtml(m.stock_name)}（${sid}）｜${horizon}</h4><button class="small-btn" id="customQuote重新整理">更新股價</button></div><p><strong>${quoteLabel}</strong></p><p>最新官方收盤：${fmt(latestClose)}｜日 K 日期：${escapeHtml(latestDate)}｜短線評分：${m.short_score}｜波段評分：${m.swing_score}</p><p>MA5 ${fmt(m.MA5)}／MA20 ${fmt(m.MA20)}／MA60 ${fmt(m.MA60)}</p><p>KD ${fmt(m.K)}／${fmt(m.D)}｜MACD ${fmt(m.MACD)}｜成交量比 ${fmt(m.volume_ratio)}</p><p>突破：${escapeHtml(m.breakout||'無')}｜追高風險：${escapeHtml(m.hot||'未知')}</p><p>觀察區：${fmt(plan.lo)}～${fmt(plan.hi)}｜停損參考：${fmt(plan.stop)}｜第一目標：${fmt(plan.t1)}</p><p class="muted">${quoteNote} 評分公式及歷史日 K 指標未變更；評分不是上漲機率。</p></div>`;
 $('customQuote重新整理').onclick=()=>evaluateCustomStock(sid);
}
async function syncWatchToCloudIfReady(){try{const c=supaCfg(),token=await supaToken();if(!c.url||!c.key||!token)return;const rows=await readWatchLocal();const payload=rows.map(x=>({stock_id:x.stock_id,stock_name:x.stock_name,category:x.category,note:x.note,updated_at:x.updated_at||new Date().toISOString()}));if(payload.length)await supaRequest('/rest/v1/personal_watchlist?on_conflict=user_id%2Cstock_id',{method:'POST',headers:{Prefer:'resolution=merge-duplicates,return=minimal'},body:JSON.stringify(payload)});$('watchSyncStatus').textContent='雲端同步已連線；清單已上傳。'}catch(e){$('watchSyncStatus').textContent='雲端同步失敗，資料仍保存在本機：'+e.message}}
async function pullWatchFromCloud(){const q=await supaRequest('/rest/v1/personal_watchlist?select=stock_id,stock_name,category,note,updated_at&order=updated_at.desc');const remote=Array.isArray(q)?q:[];const local=await readWatchLocal(),map=new Map(local.map(x=>[x.stock_id,x]));remote.forEach(x=>{const old=map.get(x.stock_id);if(!old||String(x.updated_at||'')>=String(old.updated_at||''))map.set(x.stock_id,x)});await writeWatchLocal([...map.values()]);$('watchSyncStatus').textContent=`雲端同步完成：${remote.length} 檔雲端追蹤股票。`}
async function setupSupaUi(){const c=supaCfg();if($('supabaseUrlInput'))$('supabaseUrlInput').value=c.url;if($('supabaseAnonInput'))$('supabaseAnonInput').value=c.key;await renderWatchlist();const t=await supaToken();if($('supabaseMsg'))$('supabaseMsg').textContent=t?'已有雲端登入憑證；可執行同步。':'尚未登入雲端帳號。'}


// V1.9.12: Global market and Taiwan industry rotation. Existing stock scoring is untouched.
const US_MARKET_PATH='./data/us_market.json';
const INDUSTRY_SNAPSHOT_KEY='twstock_industry_daily_snapshots_v1912';
const US_TICKER_NAMES={'^GSPC':'S&P 500','^IXIC':'NASDAQ 綜合','^DJI':'道瓊工業','^NDX':'NASDAQ 100','^RUT':'Russell 2000','^SOX':'費城半導體','^VIX':'VIX 波動率','^TNX':'美國10年債殖利率','DX-Y.NYB':'美元指數'};
function pctClass(v){return Number(v)>0?'global-up':Number(v)<0?'global-down':'global-neutral'}
function pctText(v){return v!==null&&v!==undefined&&v!==''&&Number.isFinite(Number(v))?`${Number(v)>0?'+':''}${Number(v).toFixed(2)}%`:'—'}
function marketTile(name,value,sub='',cls='global-neutral'){return `<div class="global-tile"><div class="gt-name">${escapeHtml(name)}</div><div class="gt-value ${cls}">${value}</div><div class="gt-sub">${escapeHtml(sub)}</div></div>`}
async function loadUSMarket(){
 const box=$('usIndices');if(!box)return;
 try{
  const r=await fetch(US_MARKET_PATH+'?v='+Date.now(),{cache:'no-store'});
  if(!r.ok)throw Error('尚未取得美股行情檔');
  const d=await r.json();if(!d||!d.items)throw Error('美股資料格式不完整');
  const fresh=d.freshness||{};
  $('usMarketDate').textContent=`主要美股指數日期：${d.trade_date||'未知'}｜資料新鮮度：${fresh.label||'未判定'}｜核心指數日期一致：${fresh.core_index_date_agreement||'未知'}｜更新時間：${d.updated_at||'未知'}｜來源：${d.source||'Yahoo Finance'}；個別標的可能有不同交易日`;
  const indices=(d.indices||[]);box.innerHTML=indices.map(x=>marketTile(x.name||US_TICKER_NAMES[x.symbol]||x.symbol,x.last!==null&&x.last!==undefined?fmt(x.last,2):'—',`1日 ${pctText(x.pct_1d)}｜5日 ${pctText(x.pct_5d)}｜20日 ${pctText(x.pct_20d)}`,pctClass(x.pct_1d))).join('')||'<div class="empty">美股指數資料暫缺</div>';
  const risk=d.risk||[];$('usRisk').innerHTML=risk.map(x=>marketTile(x.name||x.symbol,x.last!==null&&x.last!==undefined?fmt(x.last,2):'—',`日變動 ${pctText(x.pct_1d)}${x.unit?'｜'+x.unit:''}`,pctClass(x.pct_1d))).join('')||'<div class="empty">風險指標暫缺</div>';
  const sectors=d.sectors||[];$('usSectors').innerHTML=sectors.length?`<table class="global-table"><thead><tr><th>產業 ETF</th><th>收盤</th><th>1日</th><th>5日</th><th>20日</th><th>相對 S&P</th></tr></thead><tbody>${sectors.map(x=>`<tr><td><b>${escapeHtml(x.name||x.symbol)}</b><div class="global-note">${escapeHtml(x.symbol)}</div></td><td>${fmt(x.last,2)}</td><td class="${pctClass(x.pct_1d)}">${pctText(x.pct_1d)}</td><td class="${pctClass(x.pct_5d)}">${pctText(x.pct_5d)}</td><td class="${pctClass(x.pct_20d)}">${pctText(x.pct_20d)}</td><td class="${pctClass(x.relative_sp500)}">${pctText(x.relative_sp500)}</td></tr>`).join('')}</tbody></table>`:'<div class="empty">產業 ETF 資料暫缺</div>';
  renderGlobalInsight(d);renderUSRotation(d);renderRiskDashboard(d);crossMarketMap(d);
 }catch(e){$('usMarketDate').textContent=e.message+'；請等待 GitHub Actions 首次更新。';box.innerHTML='<div class="empty">目前沒有美股行情快照。台股產業分析仍可獨立使用。</div>';$('usRisk').innerHTML='';$('usSectors').innerHTML='';renderGlobalInsight(null)}
}
function inferIndustry(x){
 const explicit=x.industry||x.industry_name||x.industry_category||x.sector||'';
 if(explicit)return String(explicit);
 const s=String(x.stock_name||'')+' '+String(x.stock_id||'');
 const rules=[
  ['半導體','半導體|晶圓|IC設計|封測|記憶體|2330|2303|2454|3034|3711|2408|2344|6770|3661|3443|5269|6488'],
  ['電子零組件／PCB','PCB|載板|銅箔|CCL|連接器|被動元件|台光電|台燿|聯茂|2383|6274|6213|6672|2327|3037|8046'],
  ['電腦／AI伺服器','伺服器|電腦|散熱|機殼|廣達|緯創|英業達|鴻海|奇鋐|雙鴻|2382|3231|2356|2317|3017|3324'],
  ['光電／面板','面板|光電|顯示器|友達|群創|2409|3481'],
  ['通信網路','通信|網通|光通訊|交換器|智邦|2345|5388'],
  ['金融保險','金融|銀行|金控|證券|保險|2881|2882|2886|2891|2892'],
  ['航運／運輸','航運|貨櫃|航空|長榮|陽明|萬海|2603|2609|2615|2618'],
  ['鋼鐵／金屬','鋼鐵|金屬|中鋼|大成鋼|2002|2027'],
  ['化學／材料','化學|材料|塑膠|台塑|南亞|台化|1301|1303|1326'],
  ['生技醫療','生技|醫療|藥品|保健|']
 ];
 for(const [name,pattern] of rules)if(new RegExp(pattern,'i').test(s))return name;
 return '未分類';
}
function renderTWIndustry(){
 const rows=currentTopRows();const host=$('twIndustrySummary');if(!host)return;
 if(!rows.length){host.innerHTML='<div class="empty">請先同步上市日K並產生 TOP 10 排名</div>';$('twIndustryTable').innerHTML='';return}
 const groups=new Map();
 for(const x of rows){const ind=inferIndustry(x);if(!groups.has(ind))groups.set(ind,{name:ind,stocks:[],short:[],swing:[],volume:[],ret20:[]});const g=groups.get(ind);g.stocks.push(x);g.short.push(Number(x.short_score)||0);g.swing.push(Number(x.swing_score)||0);g.volume.push(Number(x.volume_ratio)||0);g.ret20.push(Number(x.ret20)||0)}
 const out=[...groups.values()].map(g=>{
  const avg=a=>a.reduce((s,v)=>s+v,0)/Math.max(1,a.length);
  const count=g.stocks.length, breadth=g.stocks.filter(x=>Number(x.change_pct)>0).length/ count;
  const topScore=count/10*25, volScore=Math.min(25,Math.max(0,(avg(g.volume)-0.7)*18)), breadthScore=breadth*20, trendScore=avg(g.swing)/100*15;
  let prior=[];try{prior=JSON.parse(localStorage.getItem(INDUSTRY_SNAPSHOT_KEY)||'[]')}catch(e){}
  let streak=1;for(let i=prior.length-1;i>=0;i--){const found=(prior[i].groups||[]).some(z=>z.name===g.name);if(!found)break;streak++}
  const streakScore=Math.min(15,streak/5*15), strength=Math.round(topScore+volScore+breadthScore+streakScore+trendScore);
  return {...g,count,breadth,streak,avgShort:avg(g.short),avg波段:avg(g.swing),avgVol:avg(g.volume),avgRet20:avg(g.ret20),strength,status:strength>=80?'強勢':strength>=65?'升溫':strength>=50?'中性':strength>=35?'轉弱':'偏弱'};
 }).sort((a,b)=>b.strength-a.strength);
 const leaders=out[0], total=rows.length;
 host.innerHTML=marketTile('TOP 10 產業數',`${out.length} 個`,'依 TOP 10 股票分類')+marketTile('最大產業集中度',`${Math.round((leaders?.count||0)/total*100)}%`,`${leaders?.name||'—'}｜${leaders?.count||0} 檔`)+marketTile('短線平均分數',fmt(rows.reduce((s,x)=>s+(Number(x.short_score)||0),0)/total,1),'原始短線評分')+marketTile('波段平均分數',fmt(rows.reduce((s,x)=>s+(Number(x.swing_score)||0),0)/total,1),'原始波段評分');
 $('twIndustryTable').innerHTML=`<table class="global-table"><thead><tr><th>產業</th><th>TOP10檔數</th><th>短線均分</th><th>波段均分</th><th>均量比</th><th>連續出現</th><th>20日均漲幅</th><th>強度</th><th>狀態</th></tr></thead><tbody>${out.map(g=>`<tr><td><b>${escapeHtml(g.name)}</b><div class="global-note">${g.stocks.map(x=>escapeHtml(x.stock_name||x.stock_id)).join('、')}</div></td><td>${g.count}/10</td><td>${fmt(g.avgShort,1)}</td><td>${fmt(g.avg波段,1)}</td><td>${fmt(g.avgVol,2)}x</td><td>${g.streak} 次</td><td class="${pctClass(g.avgRet20)}">${pctText(g.avgRet20)}</td><td><b>${g.strength}</b><div class="global-bar"><i style="width:${g.strength}%"></i></div></td><td>${g.status}</td></tr>`).join('')}</tbody></table>`;
 saveIndustrySnapshot(out,rows);
}
function saveIndustrySnapshot(groups,rows){
 try{const all=JSON.parse(localStorage.getItem(INDUSTRY_SNAPSHOT_KEY)||'[]');const date=rows[0]?.date||new Date().toISOString().slice(0,10);if(!all.some(x=>x.date===date)){all.push({date,groups:groups.map(g=>({name:g.name,strength:g.strength,count:g.count,avgShort:g.avgShort,avg波段:g.avg波段,avgVol:g.avgVol}))});localStorage.setItem(INDUSTRY_SNAPSHOT_KEY,JSON.stringify(all.slice(-1100)))} }catch(e){}
}
function renderGlobalInsight(d){
 const el=$('globalInsight');if(!el)return;
 const tops=currentTopRows();const topIndustry=tops.length?inferIndustry(tops[0]):'尚無台股排名';
 if(!d){el.textContent=`目前美股資料尚未載入。台股 TOP 10 首位產業：${topIndustry}。美股與台股資料尚不足以進行跨市場比較。`;return}
 const sp=(d.indices||[]).find(x=>x.symbol==='^GSPC'),sox=(d.indices||[]).find(x=>x.symbol==='^SOX'),ndx=(d.indices||[]).find(x=>x.symbol==='^NDX');
 const risk=(d.risk||[]).find(x=>x.symbol==='^VIX');
 const lines=[`台股 TOP 10 首位產業：${topIndustry}。`];
 if(sp)lines.push(`S&P 500 近一日 ${pctText(sp.pct_1d)}、近20日 ${pctText(sp.pct_20d)}。`);
 if(sox)lines.push(`費城半導體近一日 ${pctText(sox.pct_1d)}、近20日 ${pctText(sox.pct_20d)}。`);
 if(ndx)lines.push(`NASDAQ 100 近一日 ${pctText(ndx.pct_1d)}、近20日 ${pctText(ndx.pct_20d)}。`);
 if(risk)lines.push(`VIX ${fmt(risk.last,2)}（日變動 ${pctText(risk.pct_1d)}）。`);
 lines.push('以上為同期間市場表現並列，僅供觀察風險偏好與產業連動，不構成因果判斷。');
 el.innerHTML=lines.map(x=>`<p>${escapeHtml(x)}</p>`).join('');
}

// V1.9.13 Global rotation, risk regime and cross-market mapping.
function renderUSRotation(d){
 const el=$('usRotation');if(!el)return;
 const rows=(d?.sectors||[]).map(x=>{
  const score=(Number(x.pct_5d)||0)*0.35+(Number(x.pct_20d)||0)*0.35+(Number(x.relative_sp500)||0)*0.30;
  return {...x,rotationScore:score,rotationState:score>=2?'領先':score<=-2?'落後':'中性'};
 }).sort((a,b)=>b.rotationScore-a.rotationScore);
 el.innerHTML=rows.length?`<table class="global-table"><thead><tr><th>排名</th><th>產業 ETF</th><th>5日</th><th>20日</th><th>相對 S&P</th><th>輪動分數</th><th>狀態</th></tr></thead><tbody>${rows.map((x,i)=>`<tr><td>${i+1}</td><td><b>${escapeHtml(x.name||x.symbol)}</b><div class="global-note">${escapeHtml(x.symbol)}</div></td><td class="${pctClass(x.pct_5d)}">${pctText(x.pct_5d)}</td><td class="${pctClass(x.pct_20d)}">${pctText(x.pct_20d)}</td><td class="${pctClass(x.relative_sp500)}">${pctText(x.relative_sp500)}</td><td>${fmt(x.rotationScore,2)}</td><td>${x.rotationState}</td></tr>`).join('')}</tbody></table>`:'<div class="empty">美股 ETF 資料暫缺</div>';
}
function renderRiskDashboard(d){
 const el=$('riskDashboard');if(!el)return;
 const find=s=>(d?.risk||[]).find(x=>x.symbol===s);
 const vix=find('^VIX'),tnx=find('^TNX'),dxy=find('DX-Y.NYB');
 const sp=(d?.indices||[]).find(x=>x.symbol==='^GSPC'),ndx=(d?.indices||[]).find(x=>x.symbol==='^NDX'),sox=(d?.indices||[]).find(x=>x.symbol==='^SOX');
 let score=0,notes=[];
 if(vix?.last>=30){score+=3;notes.push('VIX 高於 30，波動風險偏高')}else if(vix?.last>=22){score+=2;notes.push('VIX 高於 22，波動風險升溫')}else if(vix?.last>=18){score+=1;notes.push('VIX 位於 18–22，留意波動')}
 if(sp?.pct_1d<=-1.5){score+=2;notes.push('S&P 500 單日跌幅較大')}else if(sp?.pct_1d<0){score+=1;notes.push('S&P 500 單日收跌')}
 if(ndx?.pct_5d< -2){score+=1;notes.push('NASDAQ 100 近 5 日偏弱')}
 if(sox?.pct_5d< -3){score+=1;notes.push('費城半導體近 5 日明顯偏弱')}
 if(tnx?.pct_1d>2){score+=1;notes.push('10 年期殖利率單日上升較快')}
 const level=score>=5?'高風險':score>=3?'風險升溫':score>=1?'中性偏謹慎':'相對平穩';
 const cls=score>=5?'global-down':score>=3?'global-down':score>=1?'global-neutral':'global-up';
 $('riskLevel').textContent=level;$('riskLevel').className='pill '+(score>=3?'tag red':score>=1?'tag gold':'tag green');
 el.innerHTML=marketTile('風險分數',`${score}/8`,'規則式觀察分數',cls)+marketTile('VIX',vix?fmt(vix.last,2):'—',vix?`日變動 ${pctText(vix.pct_1d)}`:'資料不足',pctClass(vix?.pct_1d))+marketTile('S&P 500',sp?pctText(sp.pct_1d):'—','單日變化',pctClass(sp?.pct_1d))+marketTile('NASDAQ 100',ndx?pctText(ndx.pct_5d):'—','近 5 日變化',pctClass(ndx?.pct_5d))+marketTile('費城半導體',sox?pctText(sox.pct_5d):'—','近 5 日變化',pctClass(sox?.pct_5d))+marketTile('10年期殖利率',tnx?fmt(tnx.last,2)+'%':'—',tnx?`日變動 ${pctText(tnx.pct_1d)}`:'資料不足',pctClass(tnx?.pct_1d));
 $('riskExplanation').textContent=(notes.length?notes.join('；'):'目前規則未偵測到明顯風險升高')+'。此燈號是市場觀察工具，不是預測或交易指令。';
}
function crossMarketMap(d){
 const el=$('crossMarketLinks');if(!el)return;
 const sectors=d?.sectors||[], tops=currentTopRows();
 const mapping=[
  {us:['SOXX','SMH'],tw:['半導體'],label:'半導體／封測／IC 設計'},
  {us:['XLK'],tw:['電子零組件／PCB','電腦／AI伺服器','半導體'],label:'科技硬體／PCB／AI'},
  {us:['XLI'],tw:['電腦／AI伺服器'],label:'工業／自動化設備'},
  {us:['XLC'],tw:['通信網路'],label:'通訊網路'},
  {us:['XLF'],tw:['金融保險'],label:'金融保險'},
  {us:['XLE'],tw:['化學／材料'],label:'能源／材料（間接觀察）'}
 ];
 const groups=new Map();for(const x of tops){const k=inferIndustry(x);if(!groups.has(k))groups.set(k,[]);groups.get(k).push(x)}
 el.innerHTML=`<table class="global-table"><thead><tr><th>觀察主題</th><th>美股代理 ETF</th><th>美股 5日／20日</th><th>台股 TOP10</th><th>觀察</th></tr></thead><tbody>${mapping.map(m=>{
  const etfs=m.us.map(s=>sectors.find(x=>x.symbol===s)).filter(Boolean),tw=m.tw.flatMap(k=>groups.get(k)||[]);
  const avg=a=>a.length?a.reduce((v,x)=>v+(Number(x.pct_5d)||0),0)/a.length:null;
  const av20=a=>a.length?a.reduce((v,x)=>v+(Number(x.pct_20d)||0),0)/a.length:null;
  const a5=avg(etfs),a20=av20(etfs),state=etfs.length&&tw.length?(a5>0?'美股代理 ETF 偏強，台股族群有入榜':'美股代理 ETF 偏弱，台股仍有入榜'):etfs.length?(a5>0?'美股代理 ETF 偏強':'美股代理 ETF 偏弱'):'資料不足';
  return `<tr><td><b>${m.label}</b></td><td>${m.us.join('／')}</td><td>${pctText(a5)}／${pctText(a20)}</td><td>${tw.length?tw.map(x=>escapeHtml(x.stock_name||x.stock_id)).join('、'):'目前未進 TOP 10'}</td><td>${state}</td></tr>`;
 }).join('')}</tbody></table><p class="global-note">映射僅用於觀察可能相關的產業方向；ETF 成分與台股分類並非一對一，不能視為因果或預測。</p>`;
}
function renderIndustryHistory(){
 const el=$('twIndustryHistory');if(!el)return;
 let snaps=[];try{snaps=JSON.parse(localStorage.getItem(INDUSTRY_SNAPSHOT_KEY)||'[]')}catch(e){}
 const current=snaps.at(-1),previous=snaps.at(-2);
 if(!current){el.innerHTML='<div class="empty">尚未累積產業排名快照；請在每日行情更新後開啟本頁。</div>';return}
 const rows=(current.groups||[]).map(g=>{
  const p=(previous?.groups||[]).find(x=>x.name===g.name);
  return {...g,delta:p?g.strength-p.strength:null};
 }).sort((a,b)=>b.strength-a.strength);
 el.innerHTML=marketTile('累積快照',`${snaps.length} 日`,'僅計算本機已開啟並記錄的日期')+marketTile('最新快照日期',current.date,'以台股 TOP 10 資料日為準')+marketTile('領先產業',rows[0]?.name||'—',`強度 ${rows[0]?.strength??'—'}`)+marketTile('歷史資料起點',snaps[0]?.date||'—','不回填未保存的舊排名');
}
const INDUSTRY_MODEL_PATH='./data/industry_strength.json';
async function loadIndustryStrengthModel(){
 const meta=$('industryMarketMeta'),table=$('industryStrengthTable'),ranks=$('industryAdjustedRanks');
 if(!meta||!table||!ranks)return;
 try{
  const res=await fetch(INDUSTRY_MODEL_PATH+'?v='+Date.now(),{cache:'no-store'});
  if(!res.ok)throw Error('全市場產業模型尚未建立');
  const d=await res.json();
  if(d.status!=='ready')throw Error('產業模型仍在建置中');
  meta.textContent=`資料日：${d.trade_date}｜分析上市普通股：${Number(d.stocks_analyzed||0).toLocaleString()} 檔｜官方產業分類覆蓋率：${fmt(d.official_classification_coverage_pct,1)}%｜未分類：${Number(d.unclassified_stocks||0).toLocaleString()} 檔｜產業分數獨立於原始個股評分`;
  table.innerHTML=`<table class="global-table"><thead><tr><th>排名</th><th>產業</th><th>強度</th><th>上漲家數比</th><th>相對大盤</th><th>成交金額成長</th><th>短線TOP10</th><th>連續強勢</th><th>均線趨勢</th><th>狀態</th></tr></thead><tbody>${(d.industries||[]).slice(0,20).map((x,i)=>`<tr><td>${i+1}</td><td><b>${escapeHtml(x.industry)}</b><div class="global-note">${x.stock_count} 檔</div></td><td><b>${fmt(x.strength,1)}</b><div class="global-bar"><i style="width:${Math.max(0,Math.min(100,x.strength))}%"></i></div></td><td>${fmt(x.up_breadth,1)}%</td><td class="${pctClass(x.relative_strength)}">${pctText(x.relative_strength)}</td><td class="${pctClass(x.turnover_growth)}">${pctText(x.turnover_growth)}</td><td>${x.short_top10_count}</td><td>${x.streak} 日</td><td>${fmt(x.trend_pct,1)}%</td><td>${x.status}</td></tr>`).join('')}</tbody></table><p class="global-note">產業強度權重：上漲廣度20%、相對大盤20%、成交金額成長20%、TOP10集中度15%、連續強勢15%、均線趨勢10%。產業分類以代號／名稱關鍵字初步歸類，未分類股票仍納入市場廣度基準。</p>`;
  const short=d.adjusted_short_top10||[],swing=d.adjusted_swing_top10||[];
  const render=(rows,label,base)=>`<tr><th colspan="7">${label}</th></tr>`+rows.map((x,i)=>`<tr><td>${i+1}</td><td><b>${escapeHtml(x.stock_name||x.stock_id)}</b><div class="global-note">${x.stock_id}</div></td><td>${escapeHtml(x.industry||'未分類')}</td><td>${fmt(x[base],1)}</td><td>${fmt(x.industry_strength,1)}</td><td class="${Number(x.industry_bonus)>=0?'global-up':'global-down'}">${Number(x.industry_bonus)>0?'+':''}${fmt(x.industry_bonus,2)}</td><td><b>${fmt(x.adjusted_score,2)}</b></td></tr>`).join('');
  ranks.innerHTML=`<table class="global-table"><thead><tr><th>排名</th><th>股票</th><th>產業</th><th>原始分數</th><th>產業強度</th><th>產業加權</th><th>參考分數</th></tr></thead><tbody>${render(short,'短線產業加權 TOP 10','short_score')}${render(swing,'波段產業加權 TOP 10','swing_score')}</tbody></table><p class="global-note">加權公式：產業強度 50 分為中性；每高／低 50 分區間映射至最高 +5／最低 -5 分。原始短線／波段分數及既有 TOP 10、回測均不變。此表僅在原有短線／波段候選名單內重新排序。</p>`;
 }catch(e){meta.textContent=e.message+'；請先執行 GitHub Actions 的每日台股更新。';table.innerHTML='<div class="empty">尚無全市場產業強度資料</div>';ranks.innerHTML='<div class="empty">尚無產業加權排名資料</div>'}
}


const V2_RANKING_PATH='./data/v2_ranking.json';
let v2RankingCache=null;
function v2StockTable(rows,scoreKey){
 if(!rows?.length)return '<div class="empty">目前沒有符合條件的候選股票。</div>';
 return `<table class="global-table"><thead><tr><th>排名</th><th>股票</th><th>評分</th><th>20日報酬</th><th>RS20</th><th>量比</th><th>20日成交金額</th><th>風險報酬</th><th>過熱警示</th></tr></thead><tbody>${rows.map((x,i)=>`<tr><td>${i+1}</td><td><b>${escapeHtml(x.stock_name||x.stock_id)}</b><div class="global-note">${escapeHtml(x.stock_id)}｜${escapeHtml(x.industry||'未分類')}</div></td><td><b>${fmt(x[scoreKey],1)}</b></td><td class="${pctClass(x.ret20)}">${pctText(x.ret20)}</td><td class="${pctClass(x.rs20)}">${pctText(x.rs20)}</td><td>${fmt(x.volume_ratio,2)}x</td><td>${Math.round(Number(x.money20||0)/1000000)}M</td><td>${fmt(x.risk_reward,2)}:1</td><td>${(x.overheat_flags||[]).length?escapeHtml(x.overheat_flags.join('、')):'—'}</td></tr>`).join('')}</tbody></table>`;
}
async function loadV2Ranking(){
 const meta=$('v2Meta'),overall=$('v2Overall'),industries=$('v2Industries'),ranks=$('v2IndustryRanks');
 if(!meta||!overall||!industries||!ranks)return;
 try{
  const res=await fetch(V2_RANKING_PATH+'?v='+Date.now(),{cache:'no-store'});
  if(!res.ok)throw Error('尚未產生 V2.0 選股資料；請執行 GitHub Actions 的 V2.0 ranking 步驟。');
  const d=await res.json();v2RankingCache=d;
  if(d.status!=='ready')throw Error('V2.0 資料仍在建置中。');
  meta.textContent=`資料日：${d.trade_date}｜分析：${Number(d.analyzed_count||0).toLocaleString()} 檔｜符合流動性：${Number(d.eligible_count||0).toLocaleString()} 檔｜產業：${(d.industries||[]).length} 組｜官方分類覆蓋：${fmt(d.classification?.official_coverage_pct,1)}%`;
  const warnings=(d.notes||[]).map(x=>`• ${escapeHtml(x)}`).join('<br>');
  $('v2Warnings').innerHTML=warnings;
  overall.innerHTML=v2StockTable(d.all_market?.overall_top10,'total_score');
  industries.innerHTML=`<table class="global-table"><thead><tr><th>排名</th><th>產業</th><th>候選數</th><th>平均RS20</th><th>20日上漲比</th><th>平均評分</th></tr></thead><tbody>${(d.industries||[]).map((x,i)=>`<tr><td>${i+1}</td><td><b>${escapeHtml(x.industry)}</b></td><td>${x.stock_count}</td><td class="${pctClass(x.avg_rs20)}">${pctText(x.avg_rs20)}</td><td>${fmt(x.positive_ret20_pct,1)}%</td><td>${fmt(x.avg_total_score,1)}</td></tr>`).join('')}</tbody></table>`;
  const sel=$('v2IndustrySelect');
  if(sel){const old=sel.value;sel.innerHTML=(d.industries||[]).map(x=>`<option value="${escapeHtml(x.industry)}">${escapeHtml(x.industry)} (${x.stock_count})</option>`).join('');if(old&&d.industry_rankings?.[old])sel.value=old;else if(d.industries?.length)sel.value=d.industries[0].industry;}
  renderV2IndustryRanks();
 }catch(e){meta.textContent=e.message;overall.innerHTML='<div class="empty">V2.0 排名尚未就緒</div>';industries.innerHTML='<div class="empty">尚無產業排名</div>';ranks.innerHTML='<div class="empty">尚無產業內個股排名</div>'}
}
function renderV2IndustryRanks(){
 const d=v2RankingCache,ind=$('v2IndustrySelect')?.value,key=$('v2StrategySelect')?.value||'breakout_top10',el=$('v2IndustryRanks');
 if(!el||!d)return;
 const group=d.industry_rankings?.[ind];
 if(!group){el.innerHTML='<div class="empty">此產業目前沒有符合條件的候選股。</div>';return}
 const labels={breakout_top10:'breakout_score',pullback_top10:'pullback_score',growth_top10:'growth_score'};
 el.innerHTML=`<p class="muted small">${escapeHtml(ind)}｜${key==='breakout_top10'?'強勢突破':key==='pullback_top10'?'趨勢回檔':'成長動能'}｜候選 ${group.stock_count} 檔</p>`+v2StockTable(group[key]||[],labels[key]);
}


const V21_SELECTION_PATH='./data/v21_selection.json';
let v21SelectionCache=null;
function v21StockTable(rows,scoreKey='total_score'){
 if(!rows?.length)return '<div class="empty">目前沒有符合條件的股票，或資料仍在建置中。</div>';
 return `<table class="global-table"><thead><tr><th>排名</th><th>股票</th><th>市場</th><th>總分</th><th>技術分</th><th>基本面</th><th>營收年增</th><th>EPS年增</th><th>20日報酬</th><th>量比</th><th>風險提示</th></tr></thead><tbody>${rows.map((x,i)=>`<tr><td>${i+1}</td><td><b>${escapeHtml(x.stock_name||x.stock_id)}</b><div class="global-note">${escapeHtml(x.stock_id)}｜${escapeHtml(x.industry||'未分類')}</div></td><td>${escapeHtml(x.market||'—')}</td><td><b>${fmt(x[scoreKey],1)}</b></td><td>${fmt(x.technical_points,1)} / 85</td><td>${fmt(x.fundamental_score,1)} / 15</td><td class="${pctClass(x.revenue_yoy)}">${x.revenue_yoy==null?'—':pctText(x.revenue_yoy)}</td><td class="${pctClass(x.eps_yoy)}">${x.eps_yoy==null?'—':pctText(x.eps_yoy)}</td><td class="${pctClass(x.ret20)}">${pctText(x.ret20)}</td><td>${fmt(x.volume_ratio,2)}x</td><td>${(x.overheat_flags||[]).length?escapeHtml(x.overheat_flags.join('、')):'—'}</td></tr>`).join('')}</tbody></table>`;
}
async function loadV21Selection(){
 const meta=$('v21Meta'),warnings=$('v21Warnings'),overall=$('v21Overall'),industries=$('v21Industries'),ranks=$('v21IndustryRanks');
 if(!meta||!warnings||!overall||!industries||!ranks)return;
 try{
  const res=await fetch(V21_SELECTION_PATH+'?v='+Date.now(),{cache:'no-store'});
  if(!res.ok)throw Error('尚未建立 V2.1 資料；請先執行 GitHub Actions「V2.1 上市櫃資料建庫」。');
  const d=await res.json();v21SelectionCache=d;
  const m=d.market_scope||{};
  meta.textContent=`版本：${d.version}｜資料日：${d.trade_date||'尚未完成'}｜上市清單：${Number(m.twse_count||0).toLocaleString()} 檔｜上櫃清單：${Number(m.tpex_count||0).toLocaleString()} 檔｜有效日行情：${Number(m.price_coverage||0).toLocaleString()} 檔（${fmt(m.price_coverage_pct,1)}%）｜基本面已取得：${Number(m.fundamental_coverage||0).toLocaleString()} 檔｜建庫批次：${m.price_batches_completed||0}/${m.price_batches_total||0}`;
  warnings.innerHTML=(d.notes||[]).map(x=>`• ${escapeHtml(x)}`).join('<br>');
  if(d.status!=='ready'){
   overall.innerHTML='<div class="empty">資料尚未完成全部批次與同一交易日同步；正式排名暫不發布，避免混合不同日期的行情。</div>';
   industries.innerHTML='<div class="empty">資料建置完成後顯示產業排名。</div>';
   ranks.innerHTML='<div class="empty">資料建置完成後可依產業查看排名。</div>';
   return;
  }
  overall.innerHTML=v21StockTable(d.all_market?.overall_top10||[]);
  industries.innerHTML=`<table class="global-table"><thead><tr><th>排名</th><th>產業</th><th>股票數</th><th>上市</th><th>上櫃</th><th>平均總分</th><th>平均RS20</th><th>20日上漲比</th></tr></thead><tbody>${(d.industries||[]).map((x,i)=>`<tr><td>${i+1}</td><td><b>${escapeHtml(x.industry)}</b></td><td>${x.stock_count}</td><td>${x.market_count?.['上市']||0}</td><td>${x.market_count?.['上櫃']||0}</td><td>${fmt(x.avg_score,1)}</td><td class="${pctClass(x.avg_rs20)}">${pctText(x.avg_rs20)}</td><td>${fmt(x.positive_ret20_pct,1)}%</td></tr>`).join('')}</tbody></table>`;
  const sel=$('v21IndustrySelect');
  if(sel){const old=sel.value;sel.innerHTML=(d.industries||[]).map(x=>`<option value="${escapeHtml(x.industry)}">${escapeHtml(x.industry)}（${x.stock_count}檔）</option>`).join('');if(old&&d.industry_rankings?.[old])sel.value=old;else if(d.industries?.length)sel.value=d.industries[0].industry;}
  renderV21IndustryRanks();
 }catch(e){meta.textContent=e.message;overall.innerHTML='<div class="empty">尚無可用的 V2.1 排名資料。</div>';industries.innerHTML='<div class="empty">尚無產業排名。</div>';ranks.innerHTML='<div class="empty">尚無產業個股排名。</div>'}
}
function renderV21IndustryRanks(){
 const d=v21SelectionCache,ind=$('v21IndustrySelect')?.value,key=$('v21StrategySelect')?.value||'overall_top10',el=$('v21IndustryRanks');
 if(!el||!d)return;
 const group=d.industry_rankings?.[ind];
 if(!group){el.innerHTML='<div class="empty">此產業目前沒有排名資料。</div>';return}
 const label={overall_top10:'綜合評分',breakout_top10:'強勢突破',pullback_top10:'趨勢回檔',growth_top10:'成長動能'}[key]||'綜合評分';
 el.innerHTML=`<p class="muted small">${escapeHtml(ind)}｜${label}｜候選 ${group.stock_count} 檔</p>`+v21StockTable(group[key]||[]);
}

const MARKET_ASSESSMENT_PATH='./data/market_assessment.json';
const INDUSTRY_3Y_PATH='./data/industry_history_3y.json';
async function loadFullMarketAssessment(){
 try{
  const r=await fetch(MARKET_ASSESSMENT_PATH+'?v='+Date.now(),{cache:'no-store'});if(!r.ok)throw Error('尚無全市場評估資料');
  const d=await r.json(),m=d.market_regime||{},q=d.data_quality||{};
  const targets=['marketAssessmentGrid','marketAssessmentGridGlobal'];
  const content=marketTile('市場環境分數',`${fmt(m.score,1)} / 100`,m.label||'—',m.score>=65?'global-up':m.score<45?'global-down':'global-neutral')+
   marketTile('上漲／下跌／平盤',`${m.advancers||0} / ${m.decliners||0} / ${m.unchanged||0}`,`分析 ${m.analyzed_stocks||0} 檔上市普通股`)+
   marketTile('站上 MA20',`${fmt(m.components?.above_ma20,1)}%`,'短期趨勢廣度')+
   marketTile('站上 MA60',`${fmt(m.components?.above_ma60,1)}%`,'中期趨勢廣度')+
   marketTile('20日中位數報酬',pctText(m.components?.median_return_20d),'降低極端值影響')+
   marketTile('平均成交金額變化',pctText(m.components?.average_turnover_growth),'近5日均額對前20日均額');
  targets.forEach(id=>{const el=$(id);if(el)el.innerHTML=content});
  ['marketRegimeBadge','marketRegimeBadgeGlobal'].forEach(id=>{const el=$(id);if(el){el.textContent=`${m.label||'未知'}｜${fmt(m.score,1)}分`;el.className='tag '+(m.score>=65?'green':m.score<45?'red':'gold')}});
  const note=`資料日：${d.trade_date}｜最新上市行情 ${q.latest_rows||0} 筆｜具備至少61根日K：${q.history_bars_eligible||0} 檔｜歷史資料：${q.history_start||'—'} 至 ${q.history_end||'—'}｜排名日期一致：${q.latest_date_consistent?'是':'否'}｜官方分類覆蓋率：${fmt(q.official_classification_coverage_pct,1)}%｜產業模型日期：${q.industry_model_date||'尚未產生'}。${d.note||''}`;
  ['marketAssessmentNote','marketQualityNote'].forEach(id=>{const el=$(id);if(el)el.textContent=note});
 }catch(e){['marketAssessmentGrid','marketAssessmentGridGlobal'].forEach(id=>{const el=$(id);if(el)el.innerHTML=`<div class="empty">${escapeHtml(e.message)}；請執行每日台股更新工作流程。</div>`})}
}
async function loadIndustry3YHistory(){
 try{
  const r=await fetch(INDUSTRY_3Y_PATH+'?v='+Date.now(),{cache:'no-store'});if(!r.ok)throw Error('尚無三年產業歷史分析');
  const d=await r.json(),rows=d.industries||[];
  const meta=`資料日：${d.trade_date||'—'}｜歷史區間：${d.history_start||'—'} 至 ${d.history_end||'—'}｜產業數：${rows.length}`;
  const table=`<table class="global-table"><thead><tr><th>排名</th><th>產業</th><th>累積報酬</th><th>年化報酬</th><th>最大回撤</th><th>正報酬月份</th><th>交易日</th></tr></thead><tbody>${rows.slice(0,20).map((x,i)=>`<tr><td>${i+1}</td><td><b>${escapeHtml(x.industry)}</b></td><td class="${pctClass(x.total_return_pct)}">${pctText(x.total_return_pct)}</td><td class="${pctClass(x.annualized_return_pct)}">${pctText(x.annualized_return_pct)}</td><td class="global-down">${pctText(x.max_drawdown_pct)}</td><td>${fmt(x.positive_month_ratio,1)}% (${x.months}月)</td><td>${Number(x.trading_days||0).toLocaleString()}</td></tr>`).join('')}</tbody></table>`;
  const a=$('industry3YMeta'),b=$('industry3YTable'),c=$('industry3YTableGlobal'),m=$('industry3YMethodGlobal');
  if(a)a.textContent=meta;if(b)b.innerHTML=table;if(c)c.innerHTML=table;if(m)m.textContent=d.method||'歷史產業比較僅供研究，不代表未來績效。';
 }catch(e){['industry3YTable','industry3YTableGlobal'].forEach(id=>{const el=$(id);if(el)el.innerHTML=`<div class="empty">${escapeHtml(e.message)}；請先執行每日台股更新。</div>`})}
}
async function renderGlobalDashboard(){renderTWIndustry();renderIndustryHistory();await Promise.all([loadUSMarket(),loadIndustryStrengthModel(),loadFullMarketAssessment(),loadIndustry3YHistory()])}
function nav(view){document.querySelectorAll('.view').forEach(x=>x.classList.toggle('active',x.id==='view-'+view));document.querySelectorAll('.tab').forEach(x=>x.classList.toggle('active',x.dataset.view===view));window.scrollTo({top:0,behavior:'smooth'});if(view==='global'){renderGlobalDashboard()}if(view==='backtest'){loadIndustry3YHistory()}if(view==='chart'){requestAnimationFrame(()=>{const requested=String(window.__chartRequestedStockId||'');const sel=$('chartStockSelect');if(requested&&sel&&[...sel.options].some(o=>o.value===requested))sel.value=requested;const sid=requested||(sel?.value||'');if(sid)drawChart(sid)})}}

if($('addWatchBtn'))$('addWatchBtn').onclick=addWatchStock;
if($('customEvaluateBtn'))$('customEvaluateBtn').onclick=()=>evaluateCustomStock($('customStockInput').value);
if($('exportWatchBtn'))$('exportWatchBtn').onclick=async()=>csvOut(await readWatchLocal(),'personal_watchlist.csv');
if($('supabaseSaveBtn'))$('supabaseSaveBtn').onclick=async()=>{const c=supaCfg();if(!/^https:\/\/[a-z0-9-]+\.supabase\.co$/i.test(c.url)||!c.key){$('supabaseMsg').textContent='請輸入有效的 Supabase Project URL 與 anon key。';return}localStorage.setItem('twstock_supa_config',JSON.stringify(c));await setKV('supabase_config',c);$('supabaseMsg').textContent='連線設定已保存於本機。請勿輸入 service_role key。';toast('Supabase 設定已保存')};
if($('supabaseLoginBtn'))$('supabaseLoginBtn').onclick=async()=>{try{const c=supaCfg();localStorage.setItem('twstock_supa_config',JSON.stringify(c));await setKV('supabase_config',c);const email=$('supabaseEmail').value.trim(),password=$('supabasePassword').value;if(!email||!password)throw Error('請輸入 Email 與密碼');const r=await fetch(c.url+'/auth/v1/token?grant_type=password',{method:'POST',headers:{apikey:c.key,'Content-Type':'application/json'},body:JSON.stringify({email,password})});const j=await r.json();if(!r.ok)throw Error(j.msg||j.message||'登入失敗');await setKV('supabase_session',j);await pullWatchFromCloud();$('supabaseMsg').textContent='登入成功，追蹤清單已同步。';toast('雲端登入成功')}catch(e){$('supabaseMsg').textContent='登入／同步失敗：'+e.message}};
if($('supabaseLogoutBtn'))$('supabaseLogoutBtn').onclick=async()=>{await setKV('supabase_session',{});$('supabaseMsg').textContent='已登出；本機追蹤清單保留。'};

document.querySelectorAll('.tab').forEach(b=>b.onclick=()=>nav(b.dataset.view));document.querySelectorAll('[data-goto]').forEach(b=>b.onclick=()=>nav(b.dataset.goto));
$('scanBtn').onclick=async()=>{scanRows=analyzeAll();await syncCloudRanking({silent:false});renderRank();if(cloudRank?.status==='ready')$('scanMsg').textContent=`GitHub 共用排名：${cloudRank.trade_date}｜手機與電腦共用同一份 TOP 10。`;else $('scanMsg').textContent=`雲端共用排名尚未就緒；本機可分析 ${scanRows.length} 檔，暫時顯示本機排名。`;await notifyImportant();toast('股票掃描完成')};$('exportRank').onclick=()=>{const r=rankingRows(rankMode);csvOut(r.map(({_rows,...x})=>x),`V194_TWSE_${rankMode}_TOP10.csv`)};document.querySelectorAll('[data-rank-mode]').forEach(b=>b.onclick=()=>{rankMode=b.dataset.rankMode;renderRank()});$('evaluateBtn').onclick=()=>showEntry(stockId($('entrySearch').value));$('drawChartBtn').onclick=()=>{const sid=$('chartStockSelect').value;if(sid)drawChart(sid);else toast('請先同步行情並產生 TOP 10 排名')};$('chartStockSelect').onchange=()=>{const sid=$('chartStockSelect').value;if(sid)requestAnimationFrame(()=>drawChart(sid))};$('chartRange').onchange=()=>{const sid=$('chartStockSelect').value;if(sid)requestAnimationFrame(()=>drawChart(sid))};$('chartHorizon').onchange=()=>{const sid=$('chartStockSelect').value;if(sid)requestAnimationFrame(()=>drawChart(sid))};window.addEventListener('resize',()=>{if(document.getElementById('view-chart')?.classList.contains('active')){const sid=$('chartStockSelect')?.value;if(sid)requestAnimationFrame(()=>drawChart(sid))}});$('runBacktest').onclick=executeBacktest;$('kdBtBtn').onclick=runKdBacktest;$('kdScanBtn').onclick=()=>{const c=$('kdCondition').value,f=Number($('kdRsi').value)||0,rows=[];for(const [sid,d] of groupStocks()){if(d.length<65)continue;const x=calc(d),r=x.at(-1),p=x.at(-2);if(r.RSI<f)continue;if(c==='golden'&&!r.KD_GOLDEN)continue;if(c==='death'&&!r.KD_DEATH)continue;if(c==='above'&&r.K<=r.D)continue;rows.push({股票:r.stock_name,代號:sid,日期:r.date,收盤:fmt(r.close),K:fmt(r.K),D:fmt(r.D),RSI:fmt(r.RSI)})}$('kdResult').innerHTML=rows.length?table(rows,Object.keys(rows[0])):'沒有符合條件的股票。'};$('reportBtn').onclick=()=>renderReport(stockId($('reportSearch').value));$('chipBtn').onclick=()=>renderOtherDataset(stockId($('chipSearch').value),['TaiwanStockInstitutionalInvestorsBuySell','TaiwanStockMarginPurchaseShortSale'],'chipResult');$('fundBtn').onclick=()=>renderOtherDataset(stockId($('fundSearch').value),['TaiwanStockMonthRevenue','TaiwanStockFinancialStatements','TaiwanStockPER'],'fundResult');
$('notifyBtn').onclick=async()=>{if(!('Notification'in window)){$('notifyMsg').textContent='此瀏覽器不支援通知。';return}const p=await Notification.requestPermission();$('notifyMsg').textContent=p==='granted'?'更新完成通知已啟用。':'尚未取得通知權限。';toast($('notifyMsg').textContent)};$('cloudSyncBtn').onclick=()=>syncCloudData();if($('marketStatus重新整理'))$('marketStatus重新整理').onclick=async()=>{const b=$('marketStatus重新整理');b.disabled=true;b.textContent='同步中…';try{await syncCloudData();await loadMarketStatus()}finally{b.disabled=false;b.textContent='檢查／同步更新'}};$('historySyncBtn').onclick=syncCloudHistory;if($('saveTokenBtn'))$('saveTokenBtn').onclick=async()=>{await setKV('finmind_token',$('finmindToken').value.trim());$('apiMsg').textContent='Token 已儲存在此手機瀏覽器。';toast('Token 已保存')};if($('testApiBtn'))$('testApiBtn').onclick=()=>{$('apiMsg').textContent='V1.6.7 已改由 GitHub Actions 雲端下載歷史資料；手機端不再直接呼叫 FinMind，請使用「下載／同步已完成的歷史日 K」。'};$('updateUniverseBtn').onclick=()=>{$('updateMsg').textContent='V1.6.7 請使用雲端每日快照與歷史建庫，不建議由手機瀏覽器直接呼叫 FinMind。';toast('請使用雲端資料流程')};$('updatePricesBtn').onclick=()=>{$('updateMsg').textContent='手機端直連 FinMind 已停用；請先在 GitHub Actions 完成歷史批次，再按上方「下載／同步已完成的歷史日 K」。';toast('請使用雲端歷史建庫')};$('stopUpdateBtn').onclick=()=>{updateStop=true;$('updateMsg').textContent='已要求停止；目前請求完成後停止，進度已保存。'};
$('importCsvBtn').onclick=async()=>{const f=$('csvFile').files[0];if(!f){toast('請先選擇 CSV');return}try{const active=(await getAll('universe')).filter(x=>x.market_type==='twse'),ids=new Set(active.map(x=>String(x.stock_id))),nameMap=new Map(active.map(x=>[String(x.stock_id),x.stock_name]));if(!ids.size)throw Error('請先同步 TWSE 上市股票清單');const parsed=csvParse(await f.text()).map(normRow).filter(r=>ids.has(String(r.stock_id))&&r.date&&[r.open,r.high,r.low,r.close].every(v=>Number.isFinite(v)&&v>0));if(!parsed.length)throw Error('CSV 沒有符合目前 TWSE 上市股票清單的資料；上櫃及其他市場資料不會匯入');parsed.forEach(r=>{r.stock_name=nameMap.get(String(r.stock_id))||r.stock_name});await bulkPut('prices',parsed);$('dataMsg').textContent=`成功匯入 ${parsed.length} 根日K；僅接受 TWSE 上市股票，已排除上櫃資料。`;await refreshUI();toast('上市股票 CSV 匯入完成')}catch(e){$('dataMsg').textContent='匯入失敗：'+e.message}};
$('exportBackupBtn').onclick=async()=>{const obj={version:'1.6.5',exported_at:new Date().toISOString(),stores:{}};for(const s of STORES)obj.stores[s]=await getAll(s);download(new Blob([JSON.stringify(obj)],{type:'application/json'}),'tw_stock_ai_v165_phone_backup.json')};$('importBackupBtn').onclick=async()=>{const f=$('backupFile').files[0];if(!f)return toast('請先選擇備份檔');try{const o=JSON.parse(await f.text());for(const s of STORES)if(o.stores?.[s])await bulkPut(s,o.stores[s]);await refreshUI();toast('備份還原完成')}catch(e){toast('備份檔格式錯誤：'+e.message)}};$('exportCsvBtn').onclick=async()=>csvOut(await getAll('prices'),'tw_stock_ai_all_prices.csv');$('clearDataBtn').onclick=async()=>{if(!confirm('確定清除本機所有股票資料、Token、掃描及回測紀錄？請先匯出備份。'))return;for(const s of STORES)await delAll(s);await refreshUI();toast('本機資料已清除')};
window.addEventListener('beforeinstallprompt',e=>{e.preventDefault();installPrompt=e;$('installBtn').classList.remove('hidden')});$('installBtn').onclick=async()=>{if(installPrompt){installPrompt.prompt();installPrompt=null}};
(async()=>{await openDB();await setupSupaUi();if('serviceWorker'in navigator)navigator.serviceWorker.register('./sw.js').catch(console.warn);const t=await getToken();if(t&&$('finmindToken'))$('finmindToken').value=t;await refreshUI();await loadMarketStatus();$('rankTable').innerHTML='<div class="empty">正在載入 GitHub 共用排名…</div>';await syncCloudRanking({silent:true});startCloudAutoSync();setInterval(()=>{const view=$('view-market');if(view&&view.classList.contains('active')&&isTaiwanTradingSession()){const rows=rankingRows(rankMode);refreshRankLiveQuotes(rows,rankMode)}},60000);})();

if($('us重新整理Btn'))$('us重新整理Btn').onclick=loadUSMarket;
if($('v21重新整理Btn'))$('v21重新整理Btn').onclick=loadV21Selection;
if($('v21IndustrySelect'))$('v21IndustrySelect').onchange=renderV21IndustryRanks;
if($('v21StrategySelect'))$('v21StrategySelect').onchange=renderV21IndustryRanks;
const v21Tab=document.querySelector('[data-view="v21"]');if(v21Tab)v21Tab.addEventListener('click',()=>loadV21Selection());
if($('v2重新整理Btn'))$('v2重新整理Btn').onclick=loadV2Ranking;
if($('v2IndustrySelect'))$('v2IndustrySelect').onchange=renderV2IndustryRanks;
if($('v2StrategySelect'))$('v2StrategySelect').onchange=renderV2IndustryRanks;
const v2Tab=document.querySelector('[data-view="v2"]');if(v2Tab)v2Tab.addEventListener('click',()=>loadV2Ranking());
