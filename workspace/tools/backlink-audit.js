// okl backlinks stage auditor / fixer (no deps)
// usage: node tools/backlink-audit.js [--fix]
const fs = require('fs');
const path = require('path');

const KB = path.join(process.cwd(), 'code-kb');
const FIX = process.argv.includes('--fix');

function walk(d, out) {
  for (const e of fs.readdirSync(d, { withFileTypes: true })) {
    if (e.name.startsWith('.')) continue;
    const p = path.join(d, e.name);
    if (e.isDirectory()) walk(p, out);
    else if (e.name.endsWith('.md')) out.push(p);
  }
  return out;
}
const relOf = (p) => path.relative(KB, p).split(path.sep).join('/');
const idOf = (rel) => rel.replace(/\.md$/, '');

function parseFm(txt) {
  const m = /^---\r?\n([\s\S]*?)\r?\n---/.exec(txt);
  if (!m) return {};
  const o = {};
  for (const raw of m[1].split(/\r?\n/)) {
    const i = raw.indexOf(':');
    if (i < 0) continue;
    const k = raw.slice(0, i).trim();
    let v = raw.slice(i + 1).trim();
    if (v.startsWith('[') && v.endsWith(']')) {
      v = v.slice(1, -1).split(',').map((s) => s.trim().replace(/^['"]|['"]$/g, '')).filter(Boolean);
    } else {
      v = v.replace(/^['"]|['"]$/g, '');
    }
    o[k] = v;
  }
  return o;
}
const stripCode = (t) => t.replace(/```[\s\S]*?```/g, '');
function linksOf(txt) {
  const out = new Set();
  const re = /\[\[([^\]|#]+)(?:#[^\]|]*)?(?:\|[^\]]*)?\]\]/g;
  let m;
  const body = stripCode(txt);
  while ((m = re.exec(body))) out.add(m[1].trim().replace(/\.md$/, ''));
  return [...out];
}
function resolveId(idInput, ctxRel) {
  const cands = [
    path.join(KB, idInput + '.md'),
    path.join(KB, idInput, 'overview.md'),
    path.join(KB, idInput, 'index.md'),
  ];
  // sibling submodule shorthand (e.g. depends-on: 模型适配器)
  const parts = ctxRel.split('/');
  const si = parts.indexOf('submodules');
  if (si > 0 && !idInput.includes('/')) {
    const base = parts.slice(0, si + 1).join('/');
    cands.push(path.join(KB, base, idInput, 'overview.md'));
  }
  for (const c of cands) if (fs.existsSync(c)) return { file: path.normalize(c), id: idOf(relOf(path.normalize(c))) };
  return null;
}

if (!fs.existsSync(KB)) {
  console.error('KB not found at ' + KB);
  process.exit(1);
}

const files = walk(KB, []);
const pages = files.map((f) => {
  const txt = fs.readFileSync(f, 'utf8');
  const rel = relOf(f);
  return { file: f, rel, id: idOf(rel), txt, fm: parseFm(txt), out: linksOf(txt) };
});
const byId = new Map(pages.map((p) => [p.id, p]));

const inbound = new Map(pages.map((p) => [p.id, 0]));
const dangling = [];
const oneWayDep = [];
const fmBroken = [];

for (const p of pages) {
  for (const l of p.out) {
    if (byId.has(l)) inbound.set(l, (inbound.get(l) || 0) + 1);
    else dangling.push({ from: p.id, to: l });
  }
  const deps = p.fm['depends-on'];
  const depArr = deps ? (Array.isArray(deps) ? deps : [deps]) : [];
  for (const d of depArr) {
    const t = resolveId(String(d).trim(), p.rel);
    if (!t) { fmBroken.push({ page: p.id, field: 'depends-on', value: d }); continue; }
    const target = byId.get(t.id);
    const back = target && target.out.includes(p.id);
    if (!back) oneWayDep.push({ from: p.id, to: t.id, targetFile: t.file });
  }
}

// contract checks
const contractIssues = [];
for (const p of pages) {
  const t = String(p.fm.type || '');
  if (t === 'contract' || p.rel.includes('/contracts/')) {
    const miss = ['producer', 'consumer'].filter((k) => !p.fm[k] || (Array.isArray(p.fm[k]) && p.fm[k].length === 0));
    if (miss.length) contractIssues.push({ page: p.id, status: p.fm.status || '(none)', missing: miss.join(',') });
  }
}
const coverageExists = fs.existsSync(path.join(KB, 'global/architecture/coverage.md'));
const orphans = pages.filter((p) => (inbound.get(p.id) || 0) === 0).map((p) => p.id);

// ---- fix: append reverse link for one-way depends-on edges only (never rewrite existing lines)
const fixes = [];
if (FIX) {
  for (const e of oneWayDep) {
    const target = byId.get(e.to);
    if (!target) continue;
    let txt = fs.readFileSync(e.targetFile, 'utf8');
    const bullet = '- [[' + e.from + ']]';
    if (txt.includes('[[' + e.from + ']]')) continue;
    const heading = '## 被依赖（入）';
    if (txt.includes(heading)) {
      txt = txt.replace(heading, heading + '\n' + bullet);
    } else {
      txt = txt.replace(/\s*$/, '') + '\n\n' + heading + '\n\n' + bullet + '\n';
    }
    fs.writeFileSync(e.targetFile, txt, 'utf8');
    fixes.push({ target: e.to, added: bullet, because: e.from + ' depends-on ' + e.to });
  }
}

// ---- report
const L = [];
L.push('# infra 反链自查报告（backlinks stage）');
L.push('');
L.push('- KB root: `code-kb`');
L.push('- 扫描页面数: ' + pages.length);
L.push('- 模式: ' + (FIX ? '--fix（仅追加反向 depends-on 反链）' : 'audit-only'));
L.push('');
L.push('## 1. 孤立页（0 条入链）: ' + orphans.length);
orphans.forEach((o) => L.push('- ' + o));
L.push('');
L.push('## 2. 断链（指向不存在的 KB 页）: ' + dangling.length);
dangling.slice(0, 200).forEach((d) => L.push('- ' + d.from + ' -> [[' + d.to + ']]'));
L.push('');
L.push('## 3. depends-on 单向边（缺反向链接）: ' + oneWayDep.length);
oneWayDep.forEach((d) => L.push('- ' + d.from + ' -> ' + d.to));
L.push('');
L.push('## 4. 契约页 producer/consumer 缺失: ' + contractIssues.length);
contractIssues.forEach((c) => L.push('- ' + c.page + ' [status=' + c.status + '] missing: ' + c.missing));
L.push('- coverage.md 存在: ' + coverageExists);
L.push('');
L.push('## 5. depends-on 字段无法解析: ' + fmBroken.length);
fmBroken.forEach((f) => L.push('- ' + f.page + ' -> ' + f.value));
L.push('');
L.push('## 6. 本轮自动修复（追加反向链）: ' + fixes.length);
fixes.forEach((f) => L.push('- ' + f.target + ' += ' + f.added + '  (' + f.because + ')'));

const dataDir = path.join(process.cwd(), 'data');
if (!fs.existsSync(dataDir)) fs.mkdirSync(dataDir, { recursive: true });
const rpt = path.join(dataDir, 'backlink-audit-infra.md');
fs.writeFileSync(rpt, L.join('\n') + '\n', 'utf8');

console.log(L.join('\n'));
console.log('\n[report] ' + rpt);
