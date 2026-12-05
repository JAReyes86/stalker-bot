import test from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
const read = name => readFileSync(new URL(`../${name}`, import.meta.url), 'utf8');

test('five tabs control existing panels, with Loot selected on startup', () => {
  const html=read('index.html');
  const tabs=[...html.matchAll(/<button role="tab"([^>]+)>/g)].map(m=>m[1]);
  assert.equal(tabs.length,5);
  assert.equal(tabs.filter(t=>t.includes('aria-selected="true"')).length,1);
  for(const [i,id] of ['loot','dice','roster','items','settings'].entries()){
    assert.ok(tabs[i].includes(`aria-controls="${id}"`));
    assert.ok(tabs[i].includes(`tabindex="${i===0?'0':'-1'}"`));
    const panel=html.match(new RegExp(`<section id="${id}"[^>]+>`))[0];
    assert.equal(panel.includes(' hidden'),i!==0);
    assert.ok(panel.includes(`aria-labelledby="tab-${id}"`));
  }
});

test('web runtime has no feed dependencies or missing static DOM targets', () => {
  const html=read('index.html'),js=read('app.js');
  assert.doesNotMatch(html+js+read('sample-data.js')+read('styles.css'), /tab-messages|message-log|sampleChatter|pda_chatter|renderMessages|Simulate Chatter|dispatch-form/);
  assert.doesNotMatch(read('styles.css'), /\.message\b/);
  const ids=new Set([...html.matchAll(/\bid="([^"]+)"/g)].map(m=>m[1]));
  for(const [,id]of js.matchAll(/\$\('([^']+)'\)/g))assert.ok(ids.has(id),`Missing DOM target ${id}`);
  const manifest=JSON.parse(read('data-manifest.json'));
  assert.ok(manifest.files.includes('npc_names.json'));
  assert.ok(!manifest.files.includes('pda_chatter.json'));
});
