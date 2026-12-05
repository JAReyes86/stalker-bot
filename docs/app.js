import {validCategoryLoot, mutantSpecies, generateCategoryLoot, formatLootReport, rarityLabel, categoryLabel, kg, lootItemNotes} from './loot.js';
import {bundledLoot, bundledItemIcons} from './loot-fallback.js';
import {initItemViewer, validItemIcons} from './item-viewer.js';
import {initPdaFeedback} from './pda-feedback.js';
import {factions, sampleNames} from './sample-data.js';
import {pick, rollDice, penetration, artifactHunt, encounterCheck, generateLoot} from './engine.js';

const pdaFeedback = initPdaFeedback();
const boot = document.getElementById('pda-boot');
const bootQuotes = [
  'The Zone keeps its own secrets.',
  'Every path through the Zone has a price.',
  'Keep your eyes open and your detector close.',
  'In the Zone, even silence is a warning.',
  'The Zone gives, and the Zone takes.'
];
document.getElementById('boot-quote').textContent = bootQuotes[Math.floor(Math.random() * bootQuotes.length)];
let bootTimer;
function finishBoot(event) {
  if (boot.classList.contains('is-fading') || boot.hidden) return;
  if (event) { event.preventDefault(); event.stopImmediatePropagation(); }
  clearTimeout(bootTimer);
  document.removeEventListener('pointerdown', finishBoot, true);
  document.removeEventListener('keydown', finishBoot, true);
  pdaFeedback.boot();
  boot.classList.add('is-fading');
  boot.parentElement.classList.add('boot-ready');
  const hide = () => { boot.hidden = true; };
  boot.addEventListener('transitionend', event => { if (event.target === boot && event.propertyName === 'opacity') hide(); }, {once: true});
  setTimeout(hide, 850);
}
document.addEventListener('pointerdown', finishBoot, true);
document.addEventListener('keydown', finishBoot, true);
bootTimer = setTimeout(finishBoot, 1850);

const $ = id => document.getElementById(id);
const make = (tag, cls, text) => { const e=document.createElement(tag); if(cls)e.className=cls; if(text!==undefined)e.textContent=text; return e; };
const human = value => value.replace(/_/g,' ').replace(/\b\w/g,c=>c.toUpperCase());
const state = {lootText:'',npc:null};
let toastTimer;
function toast(text) { $('toast').textContent=text; $('toast').classList.add('visible'); clearTimeout(toastTimer); toastTimer=setTimeout(()=>$('toast').classList.remove('visible'),3500); }
function read(key) { try { const value=JSON.parse(localStorage.getItem(key)||'[]'); return Array.isArray(value)?value:[]; } catch { return []; } }
function save(key,value) { try { localStorage.setItem(key,JSON.stringify(value)); } catch { toast('Browser storage unavailable. Changes last until refresh.'); } }
const safeString = (value,max=3000) => typeof value==='string' && value.length<=max;
let rolls=read('stalkerweb.rolls.v1').filter(r=>r&&safeString(r.label)&&safeString(r.detail)&&safeString(r.time,100)&&(typeof r.total==='number'||safeString(r.total))).slice(0,100);
let pins=read('stalkerweb.npcs.v1').filter(p=>p&&safeString(p.id,100)&&safeString(p.name,350)&&safeString(p.faction,50)&&safeString(p.rank,100)&&safeString(p.note,1000)).slice(0,50);
async function copy(text) {
  if(!text.trim()) {toast('Nothing to copy yet.');return;}
  try { await navigator.clipboard.writeText(text); toast('Copied. Ready for your next transmission.'); }
  catch { const area=make('textarea');area.value=text;area.style.position='fixed';area.style.top='0';document.body.append(area);area.select();let ok=false;try{ok=document.execCommand('copy');}catch{}area.remove();if(ok)toast('Copied to clipboard.');else{window.prompt('Copy this transmission:',text);} }
}
const configFields = {'dispatch_min_seconds':'dispatch-min','dispatch_max_seconds':'dispatch-max','reply_min_seconds':'reply-min','reply_max_seconds':'reply-max','idle_minutes':'idle-minutes'};
const settingsForm = $('settings-form');
settingsForm.addEventListener('input',()=>{for(const input of settingsForm.querySelectorAll('input'))input.setCustomValidity('');});
function configJSON() {
  for (const input of settingsForm.querySelectorAll('input')) input.setCustomValidity('');
  for (const [low,high] of [['dispatch-min','dispatch-max'],['reply-min','reply-max']]) {
    if (Number($(low).value) > Number($(high).value)) $(high).setCustomValidity('Maximum must be at least the minimum.');
  }
  if (!settingsForm.reportValidity()) return null;
  return JSON.stringify(Object.fromEntries(Object.entries(configFields).map(([key,id])=>[key,Number($(id).value)])),null,2)+'\n';
}
$('settings-reset').addEventListener('click',()=>{settingsForm.reset();for(const input of settingsForm.querySelectorAll('input'))input.setCustomValidity('');toast('Settings reset to defaults.');});
$('settings-copy').addEventListener('click',()=>{const json=configJSON();if(json!==null)copy(json);});
settingsForm.addEventListener('submit',event=>{event.preventDefault();const json=configJSON();if(json===null)return;const url=URL.createObjectURL(new Blob([json],{type:'application/json'}));const link=make('a');link.href=url;link.download='bot_config.json';link.click();setTimeout(()=>URL.revokeObjectURL(url),1000);toast('Configuration downloaded.');});
const zoneTime = date => new Intl.DateTimeFormat('en-GB',{hour:'2-digit',minute:'2-digit',second:'2-digit',timeZone:'Europe/Kyiv'}).format(date);
function clock(){ $('clock').textContent=zoneTime(new Date()); $('clock').title='Zone clock · Europe/Kyiv · live real time'; }
clock();setInterval(clock,1000);
const titles={loot:'FIELD RECOVERY',dice:'TACTICAL UTILITIES',roster:'STALKER DATABASE',items:'ITEM VIEWER',settings:'BOT SETTINGS'};
const tabs=[...document.querySelectorAll('[role=tab]')];
function activate(tab){if(tab.getAttribute('aria-selected')!=='true')pdaFeedback('tab');for(const t of tabs){const active=t===tab;t.setAttribute('aria-selected',active);t.tabIndex=active?0:-1;$(t.getAttribute('aria-controls')).hidden=!active;}$('active-title').textContent=titles[tab.getAttribute('aria-controls')];}
tabs.forEach((tab,index)=>{tab.addEventListener('click',()=>activate(tab));tab.addEventListener('keydown',event=>{let next;if(event.key==='ArrowRight')next=(index+1)%tabs.length;if(event.key==='ArrowLeft')next=(index+tabs.length-1)%tabs.length;if(event.key==='Home')next=0;if(event.key==='End')next=tabs.length-1;if(next!==undefined){event.preventDefault();const target=tabs[next],nav=target.parentElement;activate(target);target.focus({preventScroll:true});const bounds=target.getBoundingClientRect(),viewport=nav.getBoundingClientRect();if(bounds.left<viewport.left)nav.scrollLeft+=bounds.left-viewport.left;else if(bounds.right>viewport.right)nav.scrollLeft+=bounds.right-viewport.right;}});});
for(const select of document.querySelectorAll('.faction-select')) {if(select.dataset.all)select.add(new Option(select.dataset.all,''));for(const [key,name]of Object.entries(factions))select.add(new Option(name,key));}
$('loot-faction').querySelector('option[value=unisg]')?.remove();
for(const [key,label] of [['merc','Mercenary'],['ecologists','Ecologist']])$('loot-faction').querySelector(`option[value="${key}"]`).textContent=label;

const nonemptyStrings = a => Array.isArray(a)&&a.length>0&&a.every(v=>safeString(v,150)&&v.trim());
function validNames(d){return d?.factions&&Object.keys(factions).every(f=>{const p=d.factions[f];return p&&((nonemptyStrings(p.first)&&nonemptyStrings(p.last))||nonemptyStrings(p.monikers));});}
function validCatalog(d){return d&&typeof d==='object'&&!Array.isArray(d)&&Object.values(d).every(group=>group&&typeof group==='object'&&!Array.isArray(group)&&Object.values(group).every(item=>item&&safeString(item.name,200)));}
async function load(file,fallback,validate){
  // Probe directories, not optional files: absent importer output should not cause 404 console noise.
  for(const directory of ['../data/']) {
    try {const response=await fetch(new URL(directory,location.href),{cache:'no-store'});if(!response.ok)continue;
      const isListing=(response.headers.get('content-type')||'').includes('text/html');
      if(isListing){const html=await response.text();const doc=new DOMParser().parseFromString(html,'text/html');if(![...doc.querySelectorAll('a[href]')].some(a=>a.getAttribute('href')===file))continue;}
      const result=await fetch(new URL(directory+file,location.href),{cache:'no-store'});if(!result.ok)continue;const data=await result.json();if(validate(data))return {data,sample:false};
    } catch { /* Invalid or unavailable data uses the bundled sample. */ }
  }
  return {data:fallback,sample:true};
}
async function loadLoot(){
  try {const response=await fetch('data/loot_tables.json',{cache:'no-store'});if(response.ok){const tables=await response.json();if(validCategoryLoot(tables))return {data:tables,sample:false};}}catch{}
  return {data:bundledLoot,sample:true};
}
// A manifest gives hosts without directory listings an explicit, reliable data location.
async function loadData(){
  if(location.protocol==='file:')return {names:{data:sampleNames,sample:true},loot:{data:bundledLoot,sample:true},catalog:{data:{},sample:true},icons:{data:bundledItemIcons}};
  let manifest=null;try{const r=await fetch('./data-manifest.json',{cache:'no-store'});if(r.ok)manifest=await r.json();}catch{}
  async function get(file,fallback,validate){if(manifest?.files?.includes(file)){try{const r=await fetch(new URL(`data/${file}`,location.href),{cache:'no-store'});const d=await r.json();if(r.ok&&validate(d))return {data:d,sample:false};}catch{}return {data:fallback,sample:true};}if(manifest)return {data:fallback,sample:true};return load(file,fallback,validate);}
  const [names,loot,catalog,icons]=await Promise.all([
    get('npc_names.json',sampleNames,validNames),loadLoot(),get('items.json',{},validCatalog),
    manifest?.files?.includes('item_icons.json') ? get('item_icons.json',bundledItemIcons,validItemIcons) : {data:bundledItemIcons}
  ]);
  return {names,loot,catalog,icons};
}
const data=await loadData();
initItemViewer(data.loot.data.items,data.icons.data,pdaFeedback);
const catalog=Object.fromEntries(Object.entries(data.catalog.data).flatMap(([category,items])=>Object.entries(items).map(([key,value])=>[`${category}:${key}`,value])));
$('names-source').textContent=data.names.sample?'Bundled faction name samples':'Imported faction name pools';
$('loot-source-status').textContent=data.loot.sample?'Bundled loot tables (offline fallback)':'Loaded data/loot_tables.json';
$('data-status').textContent=(data.names.sample||data.loot.sample)?'DATA / SAMPLE POOLS ACTIVE':'DATA / IMPORTED POOLS';
function nameFor(faction){let p=data.names.data.factions[faction];const groups=Object.values(p.groups||{}).filter(g=>nonemptyStrings(g.first)&&nonemptyStrings(g.last));if(groups.length)p=pick(groups);if(nonemptyStrings(p.first)&&nonemptyStrings(p.last))return `${pick(p.first)} ${pick(p.last)}`;return pick(p.monikers);}
const categoryLoot=validCategoryLoot(data.loot.data);
const typeLabels={container:'Stashes & containers',stalker:'Dead stalkers & bodies',mutant:'Mutant skinning',stash:'Stashes & containers',corpse:'Dead stalkers & bodies'};
const sourceTypes=categoryLoot?Object.keys(data.loot.data.sources):[...new Set(data.loot.data.pools.map(p=>p.source_type))];
for(const type of sourceTypes)$('loot-type').add(new Option(typeLabels[type]||human(type),type));
function sources(){
  const type=$('loot-type').value,select=$('loot-source');select.replaceChildren();
  if(categoryLoot){
    const options=type==='mutant'?[['all','All Mutants'],...mutantSpecies(data.loot.data).map(s=>[s,s])]:[[type,typeLabels[type]]];
    for(const [value,label] of options)select.add(new Option(label,value));
  }else for(const key of new Set(data.loot.data.pools.filter(p=>p.source_type===type).map(p=>p.source_key)))select.add(new Option(human(key),key));
  $('corpse-fields').hidden=type!==(categoryLoot?'corpse':'stalker');
  $('stash-fields').hidden=!categoryLoot||type!=='stash';
  $('loot-skill').closest('div').hidden=categoryLoot;
  $('loot-skill').disabled=categoryLoot||type!=='mutant';
  $('loot-region').hidden=categoryLoot;
  document.querySelector('label[for="loot-region"]').hidden=categoryLoot;
  $('loot-rules').textContent=categoryLoot?'Rank and tier shift the number and quality of drops. Faction favors its patch; skinning draws from the selected species.':'Matching base, faction, rank, region and tier pools stack. Skinning: d20 + modifier ≥ harvest DC.';
}
$('loot-type').addEventListener('change',sources);sources();
$('loot-form').addEventListener('submit',e=>{
  e.preventDefault();
  try{
    const context={source_type:$('loot-type').value,source_key:$('loot-source').value,region:$('loot-region').value.trim().toLowerCase()};
    if(context.source_type==='stalker')Object.assign(context,{faction:$('loot-faction').value,rank:$('loot-rank').value,tier:Number($('loot-tier').value)||null});
    if(context.source_type==='corpse')Object.assign(context,{faction:$('loot-faction').value,rank:$('loot-rank').value,tier:$('loot-tier').value});
    if(context.source_type==='stash')context.stash_tier=$('stash-tier').value;
    const count=Number($('loot-count').value),skill=Number($('loot-skill').value);
    if(!Number.isInteger(count)||count<1||count>20||!Number.isInteger(skill)||Math.abs(skill)>20)throw new Error('Use 1–20 searches and a skinning modifier from −20 to +20.');
    const report=categoryLoot?generateCategoryLoot(data.loot.data,context,count):generateLoot(data.loot.data,catalog,context,count,skill);
    const details=context.source_type==='corpse'?[$('loot-faction').selectedOptions[0].textContent,$('loot-rank').selectedOptions[0].textContent,$('loot-tier').selectedOptions[0].textContent]:context.source_type==='stash'?[$('stash-tier').selectedOptions[0].textContent]:[];
    const heading=[ $('loot-source').selectedOptions[0].textContent, ...details, `${count} search${count===1?'':'es'}` ].join(' · ');
    state.lootText=formatLootReport(heading,report);
    const result=$('loot-result');result.replaceChildren(make('h3','report-heading',heading));
    if(Number.isFinite(report.totalWeight))result.append(make('p','haul-weight',`Total haul weight: ${kg(report.totalWeight)}`));
    for(const check of report.checks)result.append(make('p','hint',check));
    for(const item of report.items){
      const row=make('div','drop-row'),info=make('div','drop-info'),title=make('div','drop-title',item.name);
      title.append(make('span','category-badge',categoryLabel(item.category)));
      if(item.rarity){const badge=make('span','rarity-badge',rarityLabel(item.rarity));badge.dataset.rarity=item.rarity;title.append(badge);}
      info.append(title);
      if(Number.isFinite(item.weight_kg))info.append(make('small','drop-weight',`${kg(item.weight_kg)} each · ${kg(item.totalWeight)} total`));
      for(const note of lootItemNotes(item))info.append(make('small',note===item.tag?'drop-tag':'',note));
      row.append(info,make('span','drop-quantity',`× ${item.quantity}`));result.append(row);
    }
    if(!report.items.length)result.append(make('p','','No usable items recovered.'));
    pdaFeedback('generate');
  }catch(error){toast(error.message);}
});
$('copy-loot').addEventListener('click',()=>copy(state.lootText));
function renderRolls(){const log=$('roll-log');log.replaceChildren();for(const r of rolls){const row=make('div','history-row'),info=make('div','',r.label);info.append(make('small','',`${r.time} · ${r.detail}`));row.append(info,make('strong','',String(r.total)));log.append(row);}if(!rolls.length){log.append(make('p','hint','Your session rolls will appear here.'));$('roll-latest').textContent='AWAITING INPUT';}else{const latest=$('roll-latest');latest.replaceChildren(make('span','',rolls[0].label),make('strong','',String(rolls[0].total)),make('small','',rolls[0].detail));}}
function logRoll(label,total,detail){pdaFeedback('generate');rolls.unshift({label,total,detail,time:zoneTime(new Date())});rolls=rolls.slice(0,100);save('stalkerweb.rolls.v1',rolls);renderRolls();}
function doRoll(expression,modifier){try{const result=rollDice(expression,modifier);logRoll(`${expression}${modifier?` / mod ${modifier>0?'+':''}${modifier}`:''}`,result.total,result.detail);}catch(error){toast(error.message);}}
$('dice-form').addEventListener('submit',e=>{e.preventDefault();doRoll($('dice-expression').value,Number($('dice-modifier').value));});
document.querySelectorAll('[data-dice]').forEach(button=>button.addEventListener('click',()=>{$('dice-expression').value=button.dataset.dice;doRoll(button.dataset.dice,Number($('dice-modifier').value));}));
$('skill-form').addEventListener('submit',e=>{e.preventDefault();const dc=Number($('skill-dc').value),r=rollDice('d20',Number($('skill-mod').value));logRoll(`Skill check vs. DC ${dc}`,r.total,`${r.detail} · ${r.total>=dc?'SUCCESS':'FAILURE'}`);});
$('system-armor').addEventListener('submit',e=>{e.preventDefault();const pen=Number($('armor-pen').value),br=Number($('armor-br').value),r=penetration(pen,br);logRoll(r.label,`Δ ${r.delta}`,`PEN ${pen} − BR ${br} · ${r.damage}% damage before plate effects`);});
const systemIds=['standard','armor','artifact','encounter'];
$('roll-system').addEventListener('change',()=>{
  for(const id of systemIds)$(`system-${id}`).hidden=id!==$('roll-system').value;
  document.querySelector('.system-forms').scrollTop=0;
});
$('artifact-tier').addEventListener('change',()=>{
  const custom=$('artifact-tier').value==='custom';
  $('artifact-dc').readOnly=!custom;
  if(!custom)$('artifact-dc').value=$('artifact-tier').value;
});
$('system-artifact').addEventListener('submit',e=>{
  e.preventDefault();
  const dc=Number($('artifact-dc').value),r=artifactHunt(Number($('artifact-mod').value),dc);
  logRoll('Artifact sweep',r.total,`${r.detail} · DC ${dc} · ${r.outcome}`);
});
$('system-encounter').addEventListener('submit',e=>{
  e.preventDefault();
  const dc=Number($('encounter-location').value),r=encounterCheck(Number($('encounter-mod').value),dc);
  const location=$('encounter-location').selectedOptions[0].textContent;
  logRoll('Zone encounter',r.total,`${r.detail} · ${location} · ${r.outcome}`);
});
$('clear-rolls').addEventListener('click',()=>{rolls=[];save('stalkerweb.rolls.v1',rolls);renderRolls();toast('Roll log cleared.');});renderRolls();
const npcText=n=>`${n.name}\nFaction: ${factions[n.faction]||n.faction}\nRank: ${n.rank}\n${n.note}`;
function renderNPC(){const root=$('npc-card');root.replaceChildren();const n=state.npc;if(!n){root.append(make('div','empty-state','Select a faction and generate a field contact.'));return;}const profile=make('div','npc-profile'),info=make('div');info.append(make('p','eyebrow','FIELD CONTACT / UNVERIFIED'),make('h3','',n.name),make('span','faction-tag',`${factions[n.faction]} · ${n.rank}`),make('p','',n.note));profile.append(make('div','npc-avatar','◈'),info);const actions=make('div','npc-actions'),copyButton=make('button','secondary','Copy Profile ↗'),pin=make('button','secondary',pins.some(p=>p.id===n.id)?'Pinned ✓':'Pin Contact +');copyButton.addEventListener('click',()=>copy(npcText(n)));pin.disabled=pins.some(p=>p.id===n.id);pin.addEventListener('click',()=>{if(pins.length>=50){toast('Scratchpad full. Remove a contact first (50 maximum).');return;}pins.unshift({...n});save('stalkerweb.npcs.v1',pins);renderPins();renderNPC();});actions.append(copyButton,pin);root.append(profile,actions);}
function renderPins(){const root=$('pinned-npcs');root.replaceChildren();$('pin-count').textContent=`${pins.length} / 50`;if(!pins.length)root.append(make('p','hint','No contacts pinned. Keep a useful name close at hand.'));for(const p of pins){const row=make('div','pin-row'),info=make('div','',p.name),actions=make('div','pin-actions'),copyButton=make('button','text-button','Copy ↗'),remove=make('button','text-button','Remove');info.append(make('small','',`${factions[p.faction]||p.faction} / ${p.rank}`),make('p','',p.note));copyButton.setAttribute('aria-label',`Copy ${p.name}`);remove.setAttribute('aria-label',`Remove ${p.name}`);copyButton.addEventListener('click',()=>copy(npcText(p)));remove.addEventListener('click',()=>{pins=pins.filter(n=>n.id!==p.id);save('stalkerweb.npcs.v1',pins);renderPins();renderNPC();});actions.append(copyButton,remove);row.append(info,actions);root.append(row);}}
$('generate-npc').addEventListener('click',()=>{const faction=$('npc-faction').value;state.npc={id:globalThis.crypto?.randomUUID?.()||`${Date.now()}-${Math.random()}`,name:nameFor(faction),faction,rank:pick(['Rookie','Experienced','Veteran','Expert','Master']),note:pick(['Keeps checking a battered detector. Refuses to discuss the last expedition.','Soft-spoken, observant. Trading route information for medical supplies.','Nervous around open ground. Knows a safe path through the marsh.','Polishes the same knife while talking. Owes someone a favor.','Carries a faded photograph. Has not slept properly in days.','Practical and dry-witted. Looking for a reliable guide north.'])};renderNPC();pdaFeedback('generate');});renderNPC();renderPins();
