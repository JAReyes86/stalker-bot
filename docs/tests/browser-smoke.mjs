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
const iconMap=JSON.parse(await readFile(join(root,'data/item_icons.json'),'utf8'));
const unassigned=Object.entries(tables.items).flatMap(([category,items])=>items.map(({id})=>({category,id})))
  .find(({id})=>!Object.hasOwn(iconMap,id));
const viewerTables=structuredClone(tables);
Object.assign(viewerTables.items.junk.find(item=>item.id==='itm_nokia_3310'), {
  description:'Test description', cost:0, stats:{condition:'Used'}, buffs:['Portable'], debuffs:['Damaged']
});
let invalidLoot=false;
const server=createServer(async(req,res)=>{
  try{
    const name=decodeURIComponent(req.url.split('?')[0]);
    if(name==='/data/loot_tables.json'){
      res.setHeader('Content-Type','application/json');
      res.end(JSON.stringify(invalidLoot?{invalid:true}:viewerTables));return;
    }
    const path=resolve(root,'.'+(name==='/'?'/index.html':name));
    if(relative(root,path).startsWith('..'))throw new Error('Outside web root');
    const body=await readFile(path);
    res.setHeader('Content-Type',({'.js':'text/javascript','.json':'application/json','.html':'text/html','.css':'text/css','.png':'image/png'})[extname(path)]||'application/octet-stream');res.end(body);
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
    const startup=await evaluate(`(()=>{const b=document.getElementById('pda-boot'),s=document.querySelector('.screen'),r=b.getBoundingClientRect(),sr=s.getBoundingClientRect();return {visible:!b.hidden,quote:document.getElementById('boot-quote').textContent,inside:r.left>=sr.left&&r.right<=sr.right&&r.top>=sr.top&&r.bottom<=sr.bottom,scroll:document.documentElement.scrollHeight>innerHeight};})()`);
    assert.ok(startup.visible && startup.quote && startup.inside && !startup.scroll, JSON.stringify(startup));
    await new Promise(r=>setTimeout(r,2800));
    assert.equal(await evaluate("document.getElementById('pda-boot').hidden"),true);

    const settings=await evaluate(`(async()=>{
      document.getElementById('tab-settings').click();
      document.getElementById('dispatch-min').value='25';
      let copied=''; Object.defineProperty(navigator,'clipboard',{configurable:true,value:{writeText:async value=>{copied=value;}}});
      document.getElementById('settings-copy').click(); await Promise.resolve();
      const tabs=[...document.querySelectorAll('[role=tab]')].map(t=>t.getBoundingClientRect().top);
      const result={config:JSON.parse(copied),aligned:tabs.every(y=>y===tabs[0]),scroll:document.documentElement.scrollHeight>innerHeight};
      document.getElementById('settings-reset').click();
      result.reset=document.getElementById('dispatch-min').value;
      document.getElementById('tab-loot').click(); return result;
    })()`);
    assert.equal(settings.config.dispatch_min_seconds,25); assert.equal(settings.config.dispatch_max_seconds,300);
    assert.equal(settings.config.reply_min_seconds,2); assert.equal(settings.config.idle_minutes,10);
    assert.ok(settings.aligned && !settings.scroll); assert.equal(settings.reset,'10');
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
        const label=({junk:'Junk',tool:'Tool',money:'Money',parts:'Parts',medical:'Medical',mutant_parts:'Mutant Parts',mutant_meat:'Mutant Meat'})[category];
        const check=await evaluate(`(async()=>{let text='';Object.defineProperty(navigator,'clipboard',{configurable:true,value:{writeText:async value=>{text=value;}}});document.getElementById('copy-loot').click();await Promise.resolve();return {badges:Array.from(document.querySelectorAll('#loot-result .category-badge'),e=>e.textContent),text};})()`);
        assert.ok(check.badges.length&&check.badges.every(b=>b===label),`${type}/${category} badge`);
        assert.ok(check.text.includes('['+label+']'),`${type}/${category} clipboard`);
      }
    }
    assert.equal(seen.size,7);
    for(const [type,ids,expected] of [['corpse',['loot-faction','loot-rank','loot-tier'],['Duty','Master','Tier 3 (Elite / Gear)']],['stash',['stash-tier'],['Tier 3 (High-Value / Secure)']]]){
      const value=await evaluate(`(async()=>{document.getElementById('loot-type').value=${JSON.stringify(type)};document.getElementById('loot-type').dispatchEvent(new Event('change'));const ids=${JSON.stringify(ids)},values=${JSON.stringify(type==='corpse'?['duty','master','3']:['3'])};ids.forEach((id,i)=>document.getElementById(id).value=values[i]);document.getElementById('loot-form').dispatchEvent(new Event('submit',{cancelable:true}));let text='';Object.defineProperty(navigator,'clipboard',{configurable:true,value:{writeText:async v=>text=v}});document.getElementById('copy-loot').click();await Promise.resolve();return {heading:document.querySelector('.report-heading').textContent,text,visible:ids.every(id=>document.getElementById(id).getClientRects().length>0),outer:document.documentElement.scrollHeight>innerHeight};})()`);
      assert.ok(value.visible);assert.equal(value.outer,false);for(const label of expected){assert.ok(value.heading.includes(label));assert.ok(value.text.includes(label));}
    }
    await evaluate("document.getElementById('loot-type').value='mutant';document.getElementById('loot-type').dispatchEvent(new Event('change'))");
    const options=await evaluate("Array.from(document.getElementById('loot-source').options,o=>o.textContent)");
    assert.equal(options.length,18,JSON.stringify(options));assert.equal(options[0],'All Mutants');
    for(const species of options.slice(1)){
      const drops=await evaluate(`document.getElementById('loot-source').value=${JSON.stringify(species)};document.getElementById('loot-form').dispatchEvent(new Event('submit',{cancelable:true}));Array.from(document.querySelectorAll('.drop-title'),e=>e.firstChild.textContent)`);
      const allowed=[...tables.items.mutant_parts,...tables.items.mutant_meat].filter(i=>i.mutant===species).map(i=>i.name);assert.ok(drops.length&&drops.every(name=>allowed.includes(name)),species);
    }
    for(const species of ['Boar','Chimera','Bloodsucker','Pseudodog','Blind Dog','Flesh']){
      const meat=tables.items.mutant_meat.find(item=>item.mutant===species);
      const result=await evaluate(`(async()=>{
        document.getElementById('loot-source').value=${JSON.stringify(species)};
        const original=Math.random,values=[0,.99,0];Math.random=()=>values.shift()??0;
        document.getElementById('loot-form').dispatchEvent(new Event('submit',{cancelable:true}));Math.random=original;
        let text='';Object.defineProperty(navigator,'clipboard',{configurable:true,value:{writeText:async value=>{text=value;}}});
        document.getElementById('copy-loot').click();await Promise.resolve();
        return {display:document.getElementById('loot-result').textContent,text};
      })()`);
      for(const detail of [meat.name,meat.stats.tier,meat.stats.preparation,meat.stats.radiation]){
        assert.ok(result.display.includes(detail),species);assert.ok(result.text.includes(detail),species);
      }
      assert.ok(result.text.includes('[Mutant Meat]'));
    }
    await evaluate("document.getElementById('loot-source').value='Zombie';document.getElementById('loot-form').dispatchEvent(new Event('submit',{cancelable:true}))");
    const copied=await evaluate(`(async()=>{
      let text='';Object.defineProperty(navigator,'clipboard',{configurable:true,value:{writeText:async value=>{text=value;}}});
      document.getElementById('copy-loot').click();await Promise.resolve();return text;
    })()`);
    assert.match(copied,/PDA RECOVERY/);assert.match(copied,/Total haul weight: .* kg/);assert.match(copied,/× Zombie hand/);
    for(const [width,height] of [[1240,820],[360,640]]){
      await call('Emulation.setDeviceMetricsOverride',{width,height,deviceScaleFactor:1,mobile:false});
      const stability=await evaluate(`(async()=>{
        const tabs=[...document.querySelectorAll('[role=tab]')];
        const frame=document.querySelector('.device'),nav=document.querySelector('nav');
        const measure=()=>[frame,nav].flatMap(element=>{
          const r=element.getBoundingClientRect();return [r.x,r.y,r.width,r.height];
        });
        const baseline=measure(),samples=[];
        for(let i=0;i<24;i++){
          if(i%2===0)tabs[i%5].click();
          else tabs[(i-1)%5].dispatchEvent(new KeyboardEvent('keydown',{key:'ArrowRight',bubbles:true}));
          samples.push({geometry:measure(),x:scrollX,y:scrollY,
            htmlOverflow:getComputedStyle(document.documentElement).overflow,
            bodyOverflow:getComputedStyle(document.body).overflow,
            navOverflow:getComputedStyle(nav).overflowY,
            clientWidth:document.documentElement.clientWidth,innerWidth});
          await new Promise(requestAnimationFrame);
          samples.push({geometry:measure(),x:scrollX,y:scrollY,
            htmlOverflow:getComputedStyle(document.documentElement).overflow,
            bodyOverflow:getComputedStyle(document.body).overflow,
            navOverflow:getComputedStyle(nav).overflowY,
            clientWidth:document.documentElement.clientWidth,innerWidth});
        }
        return {baseline,samples};
      })()`);
      for(const sample of stability.samples){
        assert.deepEqual(sample.geometry,stability.baseline);
        assert.equal(sample.x,0);assert.equal(sample.y,0);
        assert.equal(sample.htmlOverflow,'hidden');assert.equal(sample.bodyOverflow,'hidden');
        assert.equal(sample.navOverflow,'hidden');
        assert.equal(sample.clientWidth,sample.innerWidth);
      }
      const layout=await evaluate(`(()=>{
        const device=document.querySelector('.device'),before=device.getBoundingClientRect().height;
        document.getElementById('tab-roster').dispatchEvent(new KeyboardEvent('keydown',{key:'ArrowRight'}));
        const list=document.getElementById('item-list');
        list.scrollTop=100;
        return {outer:document.documentElement.scrollHeight>innerHeight||document.documentElement.scrollWidth>innerWidth,
          height:device.getBoundingClientRect().height, before, scrolling:list.scrollTop>0,
          groups:list.querySelectorAll('.item-group').length, active:document.activeElement.id,
          cards:list.querySelectorAll('.item-card').length, tabRows:[...document.querySelectorAll('[role=tab]')].map(tab=>tab.getBoundingClientRect().top)};
      })()`);
      assert.equal(layout.outer,false);
      assert.equal(new Set(layout.tabRows).size,1);
      assert.equal(layout.height,layout.before);
      assert.ok(layout.scrolling);
      assert.equal(layout.groups,Object.keys(tables.items).length);
      assert.equal(layout.cards,Object.values(tables.items).flat().length);
      assert.equal(layout.active,'tab-items');
      await evaluate("document.getElementById('tab-loot').click()");
    }
    await call('Emulation.clearDeviceMetricsOverride');
    const item=await evaluate(`(async()=>{
      document.getElementById('tab-items').click();
      const category=document.getElementById('item-category'),search=document.getElementById('item-search');
      category.value='medical';category.dispatchEvent(new Event('change'));
      const medical=document.querySelector('#item-list .item-group h2').textContent;
      search.value='nokia';search.dispatchEvent(new Event('input'));
      const empty=document.querySelector('#item-list .item-empty')?.textContent;
      category.value='junk';category.dispatchEvent(new Event('change'));
      const card=document.querySelector('#item-list .item-card'),img=card.querySelector('img');
      img.loading='eager';await img.decode();
      const imageWidth=img.naturalWidth;
      const name=card.querySelector('h3').textContent;
      const placeholder=card.querySelector('.item-placeholder');
      const summary=card.querySelector('.item-summary')?.textContent;
      card.click();
      const dialog=document.getElementById('item-dialog');
      const opened=dialog.open;
      const details=Array.from(dialog.querySelectorAll('dt,dd'),element=>element.textContent);
      document.getElementById('item-dialog-close').click();
      const closed=!dialog.open;
      card.click(); dialog.dispatchEvent(new MouseEvent('click',{bubbles:true}));
      const backdropClosed=!dialog.open;
      card.click(); dialog.dispatchEvent(new Event('cancel',{cancelable:true}));
      if(dialog.open) dialog.close();
      img.dispatchEvent(new Event('error'));
      const brokenFallback=!img.isConnected&&!placeholder.hidden;
      const unassigned=${JSON.stringify(unassigned || null)};
      let missingFallback;
      if(unassigned){
        category.value=unassigned.category;search.value=unassigned.id;search.dispatchEvent(new Event('input'));
        const visual=document.querySelector('#item-list .item-visual');
        missingFallback=Boolean(visual?.querySelector('.item-placeholder:not([hidden])')&&!visual.querySelector('img'));
      }
      return {medical,empty,imageWidth,name,details,brokenFallback,missingFallback,summary,opened,closed,backdropClosed};
    })()`);
    assert.equal(item.medical,'Medical');
    assert.equal(item.empty,'No items match your filters.');
    assert.equal(item.name,'Nokia 3310');
    assert.ok(item.summary && item.opened && item.closed && item.backdropClosed);
    assert.ok(item.imageWidth>0);
    assert.ok(item.brokenFallback);
    if(unassigned)assert.ok(item.missingFallback);
    if(url.startsWith('http:')){
      for(const text of ['Test description','0','Condition: Used','Portable','Damaged'])assert.ok(item.details.some(value=>value.includes(text)));
    }
    assert.deepEqual(errors,[]);
    console.log(`${url}: loot categories and species, Item viewer filters and icons, desktop and mobile shell, zero console errors`);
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
