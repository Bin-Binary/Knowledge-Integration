// Normalize short-form wikilinks inside each flows/<topic>/ folder to full KB paths.
import fs from 'node:fs';
import path from 'node:path';

const FLOWS = 'code-kb/repos/infra/flows';
const names = ['主干流程', '调用树', '分支主题', '数据结构', '跨边界数据流', '自查报告'];
let changed = 0;

for (const topic of fs.readdirSync(FLOWS)) {
  const dir = path.join(FLOWS, topic);
  if (!fs.statSync(dir).isDirectory()) continue;
  for (const f of fs.readdirSync(dir)) {
    if (!f.endsWith('.md')) continue;
    const p = path.join(dir, f);
    let text = fs.readFileSync(p, 'utf8');
    const before = text;
    for (const n of names) {
      // only bare short links, not already-pathed ones
      text = text.split(`[[${n}]]`).join(`[[repos/infra/flows/${topic}/${n}]]`);
      text = text.split(`[[${n}|`).join(`[[repos/infra/flows/${topic}/${n}|`);
    }
    if (text !== before) {
      fs.writeFileSync(p, text, 'utf8');
      changed++;
      console.log('patched', p);
    }
  }
}
console.log('files changed:', changed);
