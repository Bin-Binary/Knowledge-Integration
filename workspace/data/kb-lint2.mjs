// okl-lint 增强版：结构完整性 / frontmatter / 链接图 / 关系边 / 模板section / sources存在性 / 覆盖度
import fs from 'node:fs';
import path from 'node:path';

const KB = process.argv[2] || 'code-kb';
const SRC = process.argv[3] || 'sources/infra';
const TPL = process.argv[4] || 'skills/okl-authoring/templates';
const OUT = process.argv[5] || 'data/lint-report.txt';
const outLines = [];
const P = (s) => { outLines.push(s); };

const walk = (d, out = []) => {
  for (const e of fs.readdirSync(d, { withFileTypes: true })) {
    const p = d + '/' + e.name;
    if (e.isDirectory()) walk(p, out);
    else if (e.name.endsWith('.md')) out.push(p);
  }
  return out;
};

const files = walk(KB);
const rel = (p) => p.replace(/^code-kb\//, '').replace(/\.md$/, '');

// ---------- frontmatter parser ----------
function parseFm(text) {
  const m = text.match(/^---\r?\n([\s\S]*?)\r?\n---/);
  if (!m) return { fm: null, body: text };
  const body = text.slice(m[0].length);
  const fm = {};
  let cur = null;
  for (const raw of m[1].split(/\r?\n/)) {
    if (!raw.trim() || raw.trim().startsWith('#')) continue;
    const item = raw.match(/^\s+-\s*(.*)$/);
    if (item && cur) { fm[cur].push(item[1].trim()); continue; }
    const kv = raw.match(/^([A-Za-z0-9_-]+):\s*(.*)$/);
    if (kv) {
      cur = kv[1];
      const v = kv[2].trim();
      fm[cur] = v === '' ? [] : v;
    }
  }
  return { fm, body };
}

const pages = files.map((f) => {
  const text = fs.readFileSync(f, 'utf8');
  const { fm, body } = parseFm(text);
  return { file: f, rel: rel(f), text, fm, body };
});

const targets = new Set(pages.map((p) => p.rel));
const basenames = new Map();
for (const r of targets) {
  const b = r.split('/').pop();
  basenames.set(b, (basenames.get(b) || 0) + 1);
}

// ---------- template section derivation ----------
const tplCache = new Map();
function tplSections(tplName) {
  if (tplCache.has(tplName)) return tplCache.get(tplName);
  const p = path.join(TPL, tplName + '.template.md');
  let out = null;
  if (fs.existsSync(p)) {
    const lines = fs.readFileSync(p, 'utf8').split(/\r?\n/);
    out = [];
    for (let i = 0; i < lines.length; i++) {
      const h = lines[i].match(/^##\s+(.+?)\s*$/);
      if (!h) continue;
      let end = lines.length;
      for (let j = i + 1; j < lines.length; j++) if (/^##\s+/.test(lines[j])) { end = j; break; }
      const chunk = lines.slice(i, end).join('\n');
      const optional = /optional/i.test(chunk) || /optional/i.test(h[1]);
      out.push({ name: h[1].trim(), optional });
    }
  }
  tplCache.set(tplName, out);
  return out;
}

function tplFor(relPath, type) {
  const base = relPath.split('/').pop();
  if (relPath.includes('/flows/')) return 'flow/' + base;
  if (relPath.includes('/submodules/')) {
    const map = { overview: 'submodule/overview', 'api-both': 'submodule/api-both', 'feature-coupling': 'submodule/feature-coupling', 'state-transition': 'submodule/state-transition', constrains: 'constraints', 'data-models': 'data-models' };
    return map[base] || null;
  }
  const map = {
    overview: 'overview', architecture: 'architecture', glossary: 'glossary', 'api-surface': 'api-surface',
    'api-depend': 'api-depend', 'data-model': 'data-models', specifications: 'specifications', constraints: 'constraints',
    candidate: 'candidate-flow', coverage: 'coverage', index: 'index', 'system-architecture': 'system-architecture',
    contract: 'contract', domain: 'domain', 'use-case': 'use-case', 'repo-usecase': 'repo-usecase',
    'resource-analysis': 'resource-analysis', 'human-interfaces': 'human-interfaces', extra: 'extra',
  };
  return map[type] || null;
}

// ---------- link graph ----------
const linkRe = /\[\[([^\]]+)\]\]/g;
const inbound = new Map([...targets].map((t) => [t, []]));
const outLinks = new Map();
const broken = [];
const RELATION_KEYS = new Set(['depends-on', 'depends', 'producer', 'consumer', 'related-contracts', 'entry-point', 'related-flows', 'codepath', 'implemented-by']);

for (const p of pages) {
  const outs = [];
  let m;
  linkRe.lastIndex = 0;
  while ((m = linkRe.exec(p.text))) {
    let t = m[1].trim();
    t = t.split('|')[0].split('#')[0].trim();
    t = t.replace(/\.md$/, '');
    if (!t) continue;
    let r = targets.has(t) ? t : basenames.get(t.split('/').pop()) === 1 ? [...targets].find((x) => x.split('/').pop() === t.split('/').pop()) : null;
    if (r) { outs.push(r); inbound.get(r).push(p.rel); }
    else broken.push({ from: p.rel, link: t });
  }
  outLinks.set(p.rel, [...new Set(outs)]);
}

// ---------- checks ----------
const issues = [];
const add = (level, kind, loc, msg, fix) => issues.push({ level, kind, loc, msg, fix });

const REQ = ['title', 'type', 'repo', 'created', 'updated', 'confidence', 'status', 'sources'];
const CONF = ['high', 'medium', 'low'];
const STAT = ['active', 'partial', 'draft', 'deprecated'];
const TYPES = ['use-case', 'domain', 'contract', 'overview', 'constraints', 'architecture', 'glossary', 'system-architecture',
  'api-surface', 'api-depend', 'data-model', 'specifications', 'resource-analysis', 'human-interfaces', 'candidate',
  'candidate-flow', 'coverage', 'extra', 'repo-usecase', 'submodule', 'flow', 'risk', 'index', 'log'];
const NO_SOURCE_OK = new Set(['index', 'log', 'coverage']);
const TODAY = new Date().toISOString().slice(0, 10);

for (const p of pages) {
  const fm = p.fm || {};
  if (!p.fm) { add('error', 'frontmatter', p.rel, '缺少 frontmatter', '补 Tier1 字段'); continue; }
  for (const k of REQ) if (!(k in fm) || fm[k] === '' || (Array.isArray(fm[k]) && fm[k].length === 0)) {
    if (k === 'sources' && NO_SOURCE_OK.has(fm.type)) continue;
    add('error', 'frontmatter', p.rel, `缺少 Tier1 字段 ${k}`, `补 ${k}`);
  }
  if (fm.type && !TYPES.includes(fm.type)) add('error', 'frontmatter', p.rel, `type 非法: ${fm.type}`, '改枚举内值');
  if (fm.confidence && !CONF.includes(fm.confidence)) add('error', 'frontmatter', p.rel, `confidence 非法: ${fm.confidence}`, '改 high|medium|low');
  if (fm.status && !STAT.includes(fm.status)) add('error', 'frontmatter', p.rel, `status 非法: ${fm.status}`, '改枚举内值');
  for (const k of ['scope', 'module-owner', 'analysis-depth', 'owner-scope']) if (k in fm) add('warn', 'frontmatter', p.rel, `禁用字段 ${k}`, '删除');
  for (const k of ['created', 'updated']) {
    const v = fm[k];
    if (typeof v === 'string' && /^\d{4}-\d{2}-\d{2}$/.test(v)) { if (v > TODAY) add('error', 'frontmatter', p.rel, `${k} 超前: ${v}`, '改为真实日期'); }
    else if (v) add('warn', 'frontmatter', p.rel, `${k} 格式异常: ${v}`, '用 YYYY-MM-DD');
  }
  if (typeof fm.tags === 'string' && /code-kb\/|domain\//.test(fm.tags)) add('warn', 'frontmatter', p.rel, `tags 塞了已有字段: ${fm.tags}`, '删除');
  if (Array.isArray(fm.tags)) for (const t of fm.tags) if (/^(code-kb|domain)\//.test(t)) add('warn', 'frontmatter', p.rel, `tags 塞了已有字段: ${t}`, '删除');

  // template sections
  if (fm.type) {
    const tpl = tplFor(p.rel, fm.type);
    if (tpl) {
      const secs = tplSections(tpl);
      if (!secs) add('warn', 'template', p.rel, `模板缺失: ${tpl}.template.md`, '核对 templates 目录');
      else {
        const have = [...p.body.matchAll(/^##\s+(.+?)\s*$/gm)].map((x) => x[1].trim());
        const miss = secs.filter((s) => !s.optional && !have.some((h) => h === s.name)).map((s) => s.name);
        if (miss.length) add('warn', 'template', p.rel, `缺模板刚性 section (${tpl}): ${miss.join(' / ')}`, '按模板补章节');
      }
    }
  }

  // sources existence
  const srcArr = Array.isArray(fm.sources) ? fm.sources : [];
  for (const s of srcArr) {
    const raw = String(s).trim();
    if (!raw) continue;
    const pathPart = raw.split(':')[0].trim().replace(/^sources\/infra\//, '').replace(/^infra\//, '');
    if (!/[\/\\.]/.test(pathPart)) continue;
    if (/^\d+$/.test(pathPart)) continue;
    if (!fs.existsSync(path.join(SRC, pathPart))) add('error', 'stale-source', p.rel, `sources 路径不存在: ${pathPart}`, '修正或删除该证据');
  }
}

// relation edges
for (const p of pages) {
  const fm = p.fm || {};
  const isFlow = p.rel.includes('/flows/');
  const isSub = p.rel.includes('/submodules/');
  if (isFlow) {
    if (!('entry-point' in fm)) add('warn', 'edge', p.rel, 'flow 页缺 entry-point（变更点回溯断链）', '补 entry-point 字段');
    if (!('related-contracts' in fm)) add('warn', 'edge', p.rel, 'flow 页缺 related-contracts（契约回溯断链）', '补 related-contracts 字段');
    if (!('domain' in fm)) add('info', 'edge', p.rel, 'flow 页缺 domain 元数据（registry linkage: needField domain）', '补 domain');
  }
  if (fm.type === 'overview') {
    if (!('depends-on' in fm)) add('warn', 'edge', p.rel, 'overview/submodule 缺 depends-on（依赖链断裂）', '补 depends-on + 正文双链');
  }
  if (fm.type === 'contract') {
    const hasP = 'producer' in fm, hasC = 'consumer' in fm;
    if (!hasP && !hasC) add('error', 'edge', p.rel, 'contract 缺 producer/consumer', '至少补一端');
    else if ((!hasP || !hasC) && fm.status !== 'partial') add('warn', 'edge', p.rel, '单边契约但 status 非 partial', '改 status: partial 并登记 coverage');
    if (hasP && hasC && fm.status === 'partial') add('warn', 'edge', p.rel, '双端齐全但仍 partial', '翻 active 并接合 coverage 行');
  }
}

// broken links & orphans & one-way
for (const b of broken) add('error', 'broken-link', b.from, `双链指向不存在页: [[${b.link}]]`, '修正目标或去掉');

const ENTRY = new Set(['index', 'log', 'global/architecture/coverage']);
for (const [t, ins] of inbound) {
  if (ins.length === 0 && !ENTRY.has(t)) add('warn', 'orphan', t, '入链为 0（孤立页）', '从 index/overview/相关页加入链');
}

const ONE_WAY_SKIP = new Set(['index', 'log']);
for (const p of pages) {
  for (const t of outLinks.get(p.rel) || []) {
    if (ONE_WAY_SKIP.has(t) || ONE_WAY_SKIP.has(p.rel)) continue;
    const back = outLinks.get(t) || [];
    if (!back.includes(p.rel)) add('info', 'one-way', `${p.rel} -> ${t}`, '单向链，目标页未链回', '在目标页补反向双链');
  }
}

// partial contracts vs coverage
const covPage = pages.find((p) => p.rel === 'global/architecture/coverage');
const partials = pages.filter((p) => p.fm && p.fm.status === 'partial' && p.fm.type === 'contract');
for (const pc of partials) {
  if (!covPage || !covPage.text.includes(pc.rel.split('/').pop()) && !covPage.text.includes(pc.rel)) {
    add('warn', 'coverage-edge', pc.rel, 'status: partial 但 coverage.md 无对应待接合行', '在 coverage 待接合边表登记');
  }
}

// coverage: source dirs / files never mentioned
const allText = pages.map((p) => p.text).join('\n');
const srcAll = [];
for (const e of fs.readdirSync(SRC, { withFileTypes: true })) {
  if (e.isDirectory()) srcAll.push({ name: e.name + '/', dir: true });
  else if (!e.name.endsWith('.pyc')) srcAll.push({ name: e.name, dir: false });
}
const gaps = [];
for (const s of srcAll) {
  const key = s.dir ? s.name.replace(/\/$/, '') + '/' : s.name;
  const hit = allText.includes(key) || (s.dir && new RegExp(`\\b${s.name.replace(/\/$/, '')}\\b`).test(allText));
  if (!hit) gaps.push(key);
}

// ---------- report ----------
const byLevel = { error: 0, warn: 0, info: 0 };
for (const i of issues) byLevel[i.level]++;
const kinds = {};
for (const i of issues) kinds[i.kind] = (kinds[i.kind] || 0) + 1;

console.log(`# pages=${pages.length}  errors=${byLevel.error} warns=${byLevel.warn} infos=${byLevel.info}`);
P(`# pages=${pages.length}  errors=${byLevel.error} warns=${byLevel.warn} infos=${byLevel.info}`);
P('# kinds ' + JSON.stringify(kinds));
P('\n## ERROR/WARN 明细');
for (const i of issues.filter((x) => x.level !== 'info')) P(`[${i.level}] ${i.kind} | ${i.loc} | ${i.msg}`);
P('\n## ORPHANS');
P([...inbound].filter(([t, v]) => v.length === 0 && !ENTRY.has(t)).map(([t]) => t).join('\n') || 'none');
P('\n## COVERAGE GAPS (源码顶层目录/文件未被任何页提及)');
P(gaps.join('\n') || 'none');
P('\n## INFO one-way (' + issues.filter((x) => x.kind === 'one-way').length + ')');
P('\n## ENTRY-BACKLINKS');
for (const [t, v] of inbound) P(`${t} <- ${v.length}`);
fs.writeFileSync(OUT, outLines.join('\n'), 'utf8');
console.log('report -> ' + OUT);
