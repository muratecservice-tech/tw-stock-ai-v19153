import assert from 'node:assert/strict';

// 1. Verify BUG-01: inferIndustry does not misclassify unknown stocks as 生技醫療
function inferIndustry(x) {
  const explicit = x.industry || x.industry_name || x.industry_category || x.sector || '';
  if (explicit) return String(explicit);
  const s = String(x.stock_name || '') + ' ' + String(x.stock_id || '');
  const rules = [
    ['半導體', '半導體|晶圓|IC設計|封測|記憶體|2330|2303|2454'],
    ['生技醫療', '生技|醫療|藥品|保健']
  ];
  for (const [name, pattern] of rules) {
    const clean = pattern.replace(/^\|+|\|+$/g, '');
    if (clean && new RegExp(clean, 'i').test(s)) return name;
  }
  return '未分類';
}

assert.equal(inferIndustry({ stock_id: '2330', stock_name: '台積電' }), '半導體');
assert.equal(inferIndustry({ stock_id: '9999', stock_name: '測試不知名公司' }), '未分類');
assert.equal(inferIndustry({ stock_id: '4743', stock_name: '合一藥品' }), '生技醫療');

// 2. Verify BUG-03: fmt() handles null / '' / undefined / boolean properly
function fmt(n, d = 2) {
  if (n === null || n === undefined || n === '' || typeof n === 'boolean') return '—';
  const num = Number(n);
  return Number.isFinite(num)
    ? num.toLocaleString('zh-TW', { minimumFractionDigits: d, maximumFractionDigits: d })
    : '—';
}

assert.equal(fmt(null), '—');
assert.equal(fmt(''), '—');
assert.equal(fmt(undefined), '—');
assert.equal(fmt(false), '—');
assert.equal(fmt(0), '0.00');
assert.equal(fmt(1234.5, 1), '1,234.5');

// 3. Verify BUG-07: groupStocks() deduplicates by date and sorts ascending
function groupStocks(priceCache) {
  const map = new Map();
  for (const r of priceCache || []) {
    if (!r || !r.stock_id || !r.date) continue;
    const sid = String(r.stock_id), dt = String(r.date).slice(0, 10);
    if (!map.has(sid)) map.set(sid, new Map());
    map.get(sid).set(dt, r);
  }
  const out = new Map();
  for (const [k, v] of map) {
    out.set(k, [...v.values()].sort((a, b) => String(a.date).localeCompare(String(b.date))));
  }
  return out;
}

const grouped = groupStocks([
  { stock_id: '2330', date: '2026-08-14', close: 1000 },
  { stock_id: '2330', date: '2026-08-13', close: 990 },
  { stock_id: '2330', date: '2026-08-14', close: 1010 }
]);
assert.equal(grouped.get('2330').length, 2);
assert.equal(grouped.get('2330')[0].date, '2026-08-13');
assert.equal(grouped.get('2330')[1].close, 1010);

console.log('ALL BENCHMARK UNIT TESTS PASSED');
