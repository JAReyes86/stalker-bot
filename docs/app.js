import {factions, sampleNames, sampleChatter, sampleLoot} from './sample-data.js';
import {pick, rollDice, penetration, generateLoot, validLoot} from './engine.js';

const $ = id => document.getElementById(id);
const make = (tag, cls, text) => { const e=document.createElement(tag); if(cls)e.className=cls; if(text!==undefined)e.textContent=text; return e; };
const human = value => value.replace(/_/g,' ').replace(/\b\w/g,c=>c.toUpperCase());
const state = {messages:[],lootText:'',npc:null};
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
const zoneTime = date => new Intl.DateTimeFormat('en-GB',{hour:'2-digit',minute:'2-digit',second:'2-digit',timeZone:'Europe/Kyiv'}).format(date);
function clock(){ $('clock').textContent=zoneTime(new Date()); $('clock').title='Zone clock · Europe/Kyiv · live real time'; }
clock();setInterval(clock,1000);
const titles={messages:'PDA NETWORK',loot:'FIELD RECOVERY',dice:'TACTICAL UTILITIES',roster:'STALKER DATABASE'};
const tabs=[...document.querySelectorAll('[role=tab]')];
function activate(tab){for(const t of tabs){const active=t===tab;t.setAttribute('aria-selected',active);t.tabIndex=active?0:-1;$(t.getAttribute('aria-controls')).hidden=!active;}$('active-title').textContent=titles[tab.getAttribute('aria-controls')];}
tabs.forEach((tab,index)=>{tab.addEventListener('click',()=>activate(tab));tab.addEventListener('keydown',event=>{let next;if(event.key==='ArrowRight')next=(index+1)%tabs.length;if(event.key==='ArrowLeft')next=(index+tabs.length-1)%tabs.length;if(event.key==='Home')next=0;if(event.key==='End')next=tabs.length-1;if(next!==undefined){event.preventDefault();activate(tabs[next]);tabs[next].focus();}});});
for(const select of document.querySelectorAll('.faction-select')) {if(select.dataset.all)select.add(new Option(select.dataset.all,''));for(const [key,name]of Object.entries(factions))select.add(new Option(name,key));}

const nonemptyStrings = a => Array.isArray(a)&&a.length>0&&a.every(v=>safeString(v,150)&&v.trim());
function validNames(d){return d?.factions&&Object.keys(factions).every(f=>{const p=d.factions[f];return p&&((nonemptyStrings(p.first)&&nonemptyStrings(p.last))||nonemptyStrings(p.monikers));});}
function validChatter(d){return Array.isArray(d?.entries)&&d.entries.length>0&&d.entries.every(e=>e&&['news','dialogue'].includes(e.type)&&factions[e.faction]&&safeString(e.text,3000)&&e.text.trim());}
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
// A manifest gives hosts without directory listings an explicit, reliable data location.
async function loadData(){
  let manifest=null;try{const r=await fetch('./data-manifest.json',{cache:'no-store'});if(r.ok)manifest=await r.json();}catch{}
  async function get(file,fallback,validate){if(manifest?.files?.includes(file)){try{const r=await fetch(new URL(`data/${file}`,location.href),{cache:'no-store'});const d=await r.json();if(r.ok&&validate(d))return {data:d,sample:false};}catch{}return {data:fallback,sample:true};}if(manifest?.mode==='bundled')return {data:fallback,sample:true};return load(file,fallback,validate);}
  const [names,chatter,loot,catalog]=await Promise.all([get('npc_names.json',sampleNames,validNames),get('pda_chatter.json',sampleChatter,validChatter),get('loot_tables.json',sampleLoot,validLoot),get('items.json',{},validCatalog)]);
  return {names,chatter,loot,catalog};
}
const data=await loadData();
const catalog=Object.fromEntries(Object.entries(data.catalog.data).flatMap(([category,items])=>Object.entries(items).map(([key,value])=>[`${category}:${key}`,value])));
$('chatter-source').textContent=data.chatter.sample?'Bundled sample transmissions':'Imported transmission pools';
$('names-source').textContent=data.names.sample?'Bundled faction name samples':'Imported faction name pools';
$('loot-source-status').textContent=data.loot.sample?'Bundled sample loot tables':'Loaded repository loot tables';
$('data-status').textContent=(data.names.sample||data.chatter.sample||data.loot.sample)?'DATA / SAMPLE POOLS ACTIVE':'DATA / IMPORTED POOLS';
function nameFor(faction){const p=data.names.data.factions[faction];if(nonemptyStrings(p.first)&&nonemptyStrings(p.last))return `${pick(p.first)} ${pick(p.last)}`;return pick(p.monikers);}
const discord = m => `[PDA · ${m.time}] ${m.speaker} [${factions[m.faction]||m.faction}]\n${m.text}`;
function renderMessages(){const log=$('message-log');log.replaceChildren();const visible=state.messages.filter(m=>m.type==='news'?$('show-news').checked:$('show-dialogue').checked);$('message-count').textContent=`${String(visible.length).padStart(2,'0')} RECEIVED`;
  for(const m of visible){const row=make('article',`message ${m.type}`),avatar=make('div','avatar',m.type==='news'?'⌁':'◈'),body=make('div'),meta=make('div','message-meta');meta.append(make('strong','',m.speaker),make('span','faction-tag',factions[m.faction]||m.faction),make('time','',m.time));const button=make('button','text-button','Copy for Discord ↗');button.addEventListener('click',()=>copy(discord(m)));body.append(meta,make('p','',m.text),button);row.append(avatar,body);log.append(row);}if(!visible.length)log.append(make('p','panel-body','No transmissions match your filters.'));}
function dispatch(){const faction=$('chatter-faction').value;const entries=data.chatter.data.entries.filter(e=>!faction||e.faction===faction);if(!entries.length){toast('No transmissions for this faction in the loaded pool.');return;}const entry=pick(entries);state.messages.unshift({...entry,speaker:nameFor(entry.faction),time:zoneTime(new Date())});state.messages=state.messages.slice(0,100);renderMessages();$('message-log').scrollTop=0;}
$('generate-dispatch').addEventListener('click',dispatch);
for(const id of ['show-news','show-dialogue'])$(id).addEventListener('change',renderMessages);
function composer(){return {speaker:$('dispatch-speaker').value.trim()||'Network operator',faction:'GM',text:$('dispatch-body').value.trim(),type:'news',time:zoneTime(new Date())};}
$('dispatch-form').addEventListener('submit',e=>{e.preventDefault();const m=composer();if(!m.text){toast('Enter a dispatch message.');return;}state.messages.unshift(m);state.messages=state.messages.slice(0,100);$('show-news').checked=true;renderMessages();$('dispatch-body').value='';$('message-log').scrollTop=0;toast('GM dispatch added to the feed.');});
$('copy-composer').addEventListener('click',()=>{const m=composer();m.text?copy(discord(m)):toast('Enter a dispatch message first.');});
state.messages=[{type:'news',faction:'ecologists',speaker:'Field network',text:'PDA link established. This is your local field terminal. All frequencies are open. Stay alert, stalker.',time:zoneTime(new Date())},...data.chatter.data.entries.slice(0,3).map(entry=>({...entry,speaker:nameFor(entry.faction),time:zoneTime(new Date())}))];renderMessages();

const typeLabels={container:'Stashes & containers',stalker:'Dead stalkers',mutant:'Mutant skinning'};
for(const type of new Set(data.loot.data.pools.map(p=>p.source_type)))$('loot-type').add(new Option(typeLabels[type],type));
function sources(){const type=$('loot-type').value;$('loot-source').replaceChildren();for(const key of new Set(data.loot.data.pools.filter(p=>p.source_type===type).map(p=>p.source_key)))$('loot-source').add(new Option(human(key),key));$('corpse-fields').hidden=type!=='stalker';$('loot-skill').disabled=type!=='mutant';}
$('loot-type').addEventListener('change',sources);sources();
$('loot-form').addEventListener('submit',e=>{e.preventDefault();try{const context={source_type:$('loot-type').value,source_key:$('loot-source').value,region:$('loot-region').value.trim().toLowerCase()};if(context.source_type==='stalker')Object.assign(context,{faction:$('loot-faction').value,rank:$('loot-rank').value,tier:Number($('loot-tier').value)||null});const count=Number($('loot-count').value),skill=Number($('loot-skill').value);if(!Number.isInteger(count)||count<1||count>20||!Number.isInteger(skill)||Math.abs(skill)>20)throw new Error('Use 1–20 searches and a skinning modifier from −20 to +20.');const report=generateLoot(data.loot.data,catalog,context,count,skill);const heading=`${human(context.source_key)} · ${count} search${count===1?'':'es'}`;const lines=report.items.map(i=>`${i.quantity} × ${i.name} — ${i.note}`);state.lootText=[`PDA RECOVERY / ${heading}`,...report.checks,...(lines.length?lines:['No usable items recovered.']),`Pools: ${report.pools.join(', ')}`].join('\n');const result=$('loot-result');result.replaceChildren(make('h3','report-heading',heading));for(const check of report.checks)result.append(make('p','hint',check));for(const item of report.items){const row=make('div','drop-row'),info=make('div','',item.name);info.append(make('small','',item.note));row.append(info,make('span','drop-quantity',`× ${item.quantity}`));result.append(row);}if(!report.items.length)result.append(make('p','','No usable items recovered.'));result.append(make('p','hint',`Matched pools: ${report.pools.join(', ')}`));}catch(error){toast(error.message);}});
$('copy-loot').addEventListener('click',()=>copy(state.lootText));
function renderRolls(){const log=$('roll-log');log.replaceChildren();for(const r of rolls){const row=make('div','history-row'),info=make('div','',r.label);info.append(make('small','',`${r.time} · ${r.detail}`));row.append(info,make('strong','',String(r.total)));log.append(row);}if(!rolls.length){log.append(make('p','hint','Your session rolls will appear here.'));$('roll-latest').textContent='AWAITING INPUT';}else{const latest=$('roll-latest');latest.replaceChildren(make('span','',rolls[0].label),make('strong','',String(rolls[0].total)),make('small','',rolls[0].detail));}}
function logRoll(label,total,detail){rolls.unshift({label,total,detail,time:zoneTime(new Date())});rolls=rolls.slice(0,100);save('stalkerweb.rolls.v1',rolls);renderRolls();}
function doRoll(expression,modifier){try{const result=rollDice(expression,modifier);logRoll(`${expression}${modifier?` / mod ${modifier>0?'+':''}${modifier}`:''}`,result.total,result.detail);}catch(error){toast(error.message);}}
$('dice-form').addEventListener('submit',e=>{e.preventDefault();doRoll($('dice-expression').value,Number($('dice-modifier').value));});
document.querySelectorAll('[data-dice]').forEach(button=>button.addEventListener('click',()=>{$('dice-expression').value=button.dataset.dice;doRoll(button.dataset.dice,Number($('dice-modifier').value));}));
$('skill-form').addEventListener('submit',e=>{e.preventDefault();const dc=Number($('skill-dc').value),r=rollDice('d20',Number($('skill-mod').value));logRoll(`Skill check vs. DC ${dc}`,r.total,`${r.detail} · ${r.total>=dc?'SUCCESS':'FAILURE'}`);});
$('armor-form').addEventListener('submit',e=>{e.preventDefault();const pen=Number($('armor-pen').value),br=Number($('armor-br').value),r=penetration(pen,br);logRoll(r.label,`Δ ${r.delta}`,`PEN ${pen} − BR ${br} · ${r.damage}% damage before plate effects`);});
$('clear-rolls').addEventListener('click',()=>{rolls=[];save('stalkerweb.rolls.v1',rolls);renderRolls();toast('Roll log cleared.');});renderRolls();
const npcText=n=>`${n.name}\nFaction: ${factions[n.faction]||n.faction}\nRank: ${n.rank}\n${n.note}`;
function renderNPC(){const root=$('npc-card');root.replaceChildren();const n=state.npc;if(!n){root.append(make('div','empty-state','Select a faction and generate a field contact.'));return;}const profile=make('div','npc-profile'),info=make('div');info.append(make('p','eyebrow','FIELD CONTACT / UNVERIFIED'),make('h3','',n.name),make('span','faction-tag',`${factions[n.faction]} · ${n.rank}`),make('p','',n.note));profile.append(make('div','npc-avatar','◈'),info);const actions=make('div','npc-actions'),copyButton=make('button','secondary','Copy Profile ↗'),pin=make('button','secondary',pins.some(p=>p.id===n.id)?'Pinned ✓':'Pin Contact +');copyButton.addEventListener('click',()=>copy(npcText(n)));pin.disabled=pins.some(p=>p.id===n.id);pin.addEventListener('click',()=>{if(pins.length>=50){toast('Scratchpad full. Remove a contact first (50 maximum).');return;}pins.unshift({...n});save('stalkerweb.npcs.v1',pins);renderPins();renderNPC();});actions.append(copyButton,pin);root.append(profile,actions);}
function renderPins(){const root=$('pinned-npcs');root.replaceChildren();$('pin-count').textContent=`${pins.length} / 50`;if(!pins.length)root.append(make('p','hint','No contacts pinned. Keep a useful name close at hand.'));for(const p of pins){const row=make('div','pin-row'),info=make('div','',p.name),actions=make('div','pin-actions'),copyButton=make('button','text-button','Copy ↗'),remove=make('button','text-button','Remove');info.append(make('small','',`${factions[p.faction]||p.faction} / ${p.rank}`),make('p','',p.note));copyButton.setAttribute('aria-label',`Copy ${p.name}`);remove.setAttribute('aria-label',`Remove ${p.name}`);copyButton.addEventListener('click',()=>copy(npcText(p)));remove.addEventListener('click',()=>{pins=pins.filter(n=>n.id!==p.id);save('stalkerweb.npcs.v1',pins);renderPins();renderNPC();});actions.append(copyButton,remove);row.append(info,actions);root.append(row);}}
$('generate-npc').addEventListener('click',()=>{const faction=$('npc-faction').value;state.npc={id:globalThis.crypto?.randomUUID?.()||`${Date.now()}-${Math.random()}`,name:nameFor(faction),faction,rank:pick(['Rookie','Experienced','Veteran','Expert','Master']),note:pick(['Keeps checking a battered detector. Refuses to discuss the last expedition.','Soft-spoken, observant. Trading route information for medical supplies.','Nervous around open ground. Knows a safe path through the marsh.','Polishes the same knife while talking. Owes someone a favor.','Carries a faded photograph. Has not slept properly in days.','Practical and dry-witted. Looking for a reliable guide north.'])};renderNPC();});renderNPC();renderPins();
