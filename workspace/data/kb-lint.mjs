// Lint: frontmatter required fields + wikilink resolution + inbound link count
import fs from 'node:fs';
import path from 'node:path';

const ROOT = process.argv[2] || 'code-kb';
const files = [];
function walk(d) {
  for (const e of fs.readdirSync(d, { withFileTypes: true })) {
    const p = path.join(d, e.name);
    if (e.isDirectory()) walk(p);
    else if (e.name.endsWith('.md')) files.push(p);
  }
}
walk(ROOT);

const rel = (p) => p.replace(/\\/g, '/').replace(/^code-kb\//, '').replace(/\.md$/, '');
const targets = new Set(files.map(rel));
const basenames = new Map();
for (const r of targets) {
  const b = r.split('/').pop();
  basenames.set(b, (basenames.get(b) || 0) + 1);
}
const inbound = new Map([...targets].map((t) => [t, 0]));
const problems = [];

for (const f of files) {
  const r = rel(f);
  const text = fs.readFileSync(f, 'utf8');
  const fm = text.match(/^---\r?\n([\s\S]*?)\r?\n---/);
  if (!fm) problems.push(`NO-FRONTMATTER ${r}`);
  else {
    const body = fm[1];
    for (const k of ['title', 'type', 'created', 'updated', 'repo', 'confidence', 'status']) {
      if (!new RegExp(`^${k}:`, 'm').test(body)) problems.push(`MISSING-FIELD ${k} :: ${r}`);
    }
    if (!/^(sources:|sources: \[\])/m.test(body)) problems.push(`MISSING-FIELD sources :: ${r}`);
  }
  for (const m of text.matchAll(/\[\[([^\]|#]+)(?:[#|][^\]]*)?\]\]/g)) {
    let t = m[1].trim();
    const ok = targets.has(t) || (basenames.get(t.split('/').pop()) === 1);
    if (ok) {
      const resolved = targets.has(t) ? t : [...targets].find((x) => x.split('/').pop() === t.split('/').pop());
      if (inbound.has(resolved)) inbound.set(resolved, inbound.get(resolved) + 1);
    } else problems.push(`BROKEN-LINK [[${t}]] :: ${r}`);
  }
}

console.log(`files=${files.length}`);
console.log('--- problems ---');
console.log(problems.length ? problems.join('\n') : 'none');
console.log('--- orphans (inbound=0, excluding index/log) ---');
const orphans = [...inbound.entries()].filter(([k, v]) => v === 0 && k !== 'index' && k !== 'log');
console.log(orphans.length ? orphans.map(([k]) => k).join('\n') : 'none');
