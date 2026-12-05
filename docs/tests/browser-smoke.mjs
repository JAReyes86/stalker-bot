// Optional integration check: CHROME_PATH may point to a Chromium executable.
// Run separately: node docs/tests/browser-smoke.mjs
import {spawn} from 'node:child_process';
import {mkdtemp, readFile, rm} from 'node:fs/promises';
import {tmpdir} from 'node:os';
import {join, resolve, extname, relative} from 'node:path';
import {pathToFileURL, fileURLToPath} from 'node:url';
import {createServer} from 'node:http';
import assert from 'node:assert/strict';

const root=fileURLToPath(new URL('../',import.meta.url));
const tables=JSON.parse(await readFile(join(root,'data/loot_tables.json'),'utf8'));
let invalidLoot=false;
const server=createServer(async(req,res)=>{
  try{
    const name=decodeURIComponent(req.url.split('?')[0]);
    if(invalidLoot&&name==='/data/loot_tables.json'){res.setHeader('Content-Type','application/json');res.end('{"invalid":true}');return;}
    const path=resolve(root,'.'+(name==='/'?'/index.html':name));
    if(relative(root,path).startsWith('..'))throw new Error('Outside web root');
    const body=await readFile(path);
    res.setHeader('Content-Type',({'.js':'text/javascript','.json':'application/json','.html':'text/html','.css':'text/css'})[extname(path)]||'application/octet-stream');res.end(body);
  }catch{res.statusCode=404;res.end();}
});
await new Promise(r=>server.listen(0,'127.0.0.1',r));
const profile=await mkdtemp(join(tmpdir(),'stalkerweb-browser-'));
const chrome=spawn(process.env.CHROME_PATH||'C:/Program Files/Google/Chrome/Application/chrome.exe',[
  '--headless=new','--disable-gpu','--in-process-gpu','--no-sandbox','--no-first-run',
  '--remote-debugging-port=0',`--user-data-dir=${profile}`,'about:blank'
],{windowsHide:true,stdio:['ignore','ignore','pipe']});
let ws;
const deadline=setTimeout(()=>{chrome.kill();server.close();console.error('Browser check timed out');process.exit(1);},30000);
try{
  const endpoint=await new Promise((resolve,reject)=>{
    let log='';chrome.stderr.on('data',chunk=>{log+=chunk;const m=log.match(/DevTools listening on (ws:\/\/[^\s]+)/);if(m)resolve(m[1]);});chrome.on('error',reject);
  });
  const pages=await (await fetch(`http://127.0.0.1:${new URL(endpoint).port}/json/list`)).json();
  ws=new WebSocket(pages.find(p=>p.type==='page').webSocketDebuggerUrl);
  await new Promise((resolve,reject)=>{ws.addEventListener('open',resolve,{once:true});ws.addEventListener('error',reject,{once:true});});
  let id=0;const pending=new Map(),errors=[];
  ws.addEventListener('message',e=>{
    const m=JSON.parse(e.data);
    if(m.id){const p=pending.get(m.id);pending.delete(m.id);m.error?p.reject(m.error):p.resolve(m.result);}
    else if(m.method==='Runtime.exceptionThrown')errors.push(m.params.exceptionDetails);
    else if(m.method==='Log.entryAdded'&&m.params.entry.level==='error')errors.push(m.params.entry.text);
    else if(m.method==='Runtime.consoleAPICalled'&&m.params.type==='error')errors.push(m.params.args);
  });
  const call=(method,params={})=>new Promise((resolve,reject)=>{const n=++id;pending.set(n,{resolve,reject});ws.send(JSON.stringify({id:n,method,params}));});
  const evaluate=async expression=>{const r=await call('Runtime.evaluate',{expression,returnByValue:true,awaitPromise:true});assert.ok(!r.exceptionDetails,JSON.stringify(r.exceptionDetails));return r.result.value;};
  await call('Runtime.enable');await call('Log.enable');await call('Page.enable');
  for(const url of [`http://127.0.0.1:${server.address().port}/`,pathToFileURL(join(root,'index.html')).href]){
    await call('Page.navigate',{url});
    for(let i=0;i<100;i++){if(await evaluate("document.getElementById('loot-type')?.options.length===3"))break;await new Promise(r=>setTimeout(r,50));}
    assert.equal(await evaluate("document.getElementById('loot-type').options.length"),3);
    const seen=new Set();
    for(const [type,source] of Object.entries(tables.sources)){
      await evaluate(`document.getElementById('loot-type').value=${JSON.stringify(type)};document.getElementById('loot-type').dispatchEvent(new Event('change'));`);
      const mods=type==='stash'?[tables.modifiers.stash_tiers['1']]:type==='corpse'?[tables.modifiers.corpse_tiers['1'],tables.modifiers.ranks.novice]:[];
      const categoryWeights=Object.fromEntries(Object.entries(source.category_weights).map(([key,value])=>[key,mods.reduce((w,m)=>w*(m.category_multipliers?.[key]??1),value)]));
      const total=Object.values(categoryWeights).reduce((a,b)=>a+b,0);let start=0;
      for(const [category,weight] of Object.entries(categoryWeights)){
        const expected=tables.items[category][0],ticket=(start+weight/2)/total;
        const values=[0,...Array.from({length:source.roll_count.min},()=>[ticket,0,...(expected.amount?[0]:[])]).flat()];
        const report=await evaluate(`(()=>{const original=Math.random,values=${JSON.stringify(values)};Math.random=()=>values.shift()??0;document.getElementById('loot-form').dispatchEvent(new Event('submit',{cancelable:true}));Math.random=original;return document.getElementById('loot-result').textContent;})()`);
        assert.ok(report.includes(expected.name),`${url}: missing ${category}: ${report}`);assert.ok(report.includes('Total haul weight:'));seen.add(category);start+=weight;
        const label=({junk:'Junk',tool:'Tool',money:'Money',parts:'Parts',medical:'Medical',mutant_parts:'Mutant Parts'})[category];
        const check=await evaluate(`(async()=>{let text='';Object.defineProperty(navigator,'clipboard',{configurable:true,value:{writeText:async value=>{text=value;}}});document.getElementById('copy-loot').click();await Promise.resolve();return {badges:Array.from(document.querySelectorAll('.category-badge'),e=>e.textContent),text};})()`);
        assert.ok(check.badges.length&&check.badges.every(b=>b===label),`${type}/${category} badge`);
        assert.ok(check.text.includes('['+label+']'),`${type}/${category} clipboard`);
      }
    }
    assert.equal(seen.size,6);
    for(const [type,ids,expected] of [['corpse',['loot-faction','loot-rank','loot-tier'],['Duty','Master','Tier 3 (Elite / Gear)']],['stash',['stash-tier'],['Tier 3 (High-Value / Secure)']]]){
      const value=await evaluate(`(async()=>{document.getElementById('loot-type').value=${JSON.stringify(type)};document.getElementById('loot-type').dispatchEvent(new Event('change'));const ids=${JSON.stringify(ids)},values=${JSON.stringify(type==='corpse'?['duty','master','3']:['3'])};ids.forEach((id,i)=>document.getElementById(id).value=values[i]);document.getElementById('loot-form').dispatchEvent(new Event('submit',{cancelable:true}));let text='';Object.defineProperty(navigator,'clipboard',{configurable:true,value:{writeText:async v=>text=v}});document.getElementById('copy-loot').click();await Promise.resolve();return {heading:document.querySelector('.report-heading').textContent,text,visible:ids.every(id=>document.getElementById(id).getClientRects().length>0),outer:document.documentElement.scrollHeight>innerHeight};})()`);
      assert.ok(value.visible);assert.equal(value.outer,false);for(const label of expected){assert.ok(value.heading.includes(label));assert.ok(value.text.includes(label));}
    }
    await evaluate("document.getElementById('loot-type').value='mutant';document.getElementById('loot-type').dispatchEvent(new Event('change'))");
    const options=await evaluate("Array.from(document.getElementById('loot-source').options,o=>o.textContent)");
    assert.equal(options.length,18,JSON.stringify(options));assert.equal(options[0],'All Mutants');
    for(const species of options.slice(1)){
      const drops=await evaluate(`document.getElementById('loot-source').value=${JSON.stringify(species)};document.getElementById('loot-form').dispatchEvent(new Event('submit',{cancelable:true}));Array.from(document.querySelectorAll('.drop-title'),e=>e.firstChild.textContent)`);
      const allowed=tables.items.mutant_parts.filter(i=>i.mutant===species).map(i=>i.name);assert.ok(drops.length&&drops.every(name=>allowed.includes(name)),species);
    }
    const copied=await evaluate(`(async()=>{
      let text='';Object.defineProperty(navigator,'clipboard',{configurable:true,value:{writeText:async value=>{text=value;}}});
      document.getElementById('copy-loot').click();await Promise.resolve();return text;
    })()`);
    assert.match(copied,/PDA RECOVERY/);assert.match(copied,/Total haul weight: .* kg/);assert.match(copied,/× Zombie hand/);
    assert.deepEqual(errors,[]);
    console.log(`${url}: all 6 categories, all 17 species, zero console errors`);
  }
  invalidLoot=true;
  await call('Page.navigate',{url:`http://127.0.0.1:${server.address().port}/`});
  for(let i=0;i<100;i++){if(await evaluate("document.getElementById('loot-source-status')?.textContent.includes('offline fallback')"))break;await new Promise(r=>setTimeout(r,50));}
  assert.ok(await evaluate("document.getElementById('loot-source-status').textContent.includes('offline fallback')"));
  assert.equal(await evaluate("document.getElementById('loot-type').options.length"),3);
  assert.deepEqual(errors,[]);
  console.log('Invalid JSON schema: full bundled fallback active, zero console errors');
}finally{
  clearTimeout(deadline);ws?.close();chrome.kill();server.close();
  await new Promise(r=>setTimeout(r,500));
  assert.ok(resolve(profile).startsWith(resolve(tmpdir())+'\\')||resolve(profile).startsWith(resolve(tmpdir())+'/'));
  await rm(profile,{recursive:true,force:true,maxRetries:5,retryDelay:300}).catch(()=>{});
}
