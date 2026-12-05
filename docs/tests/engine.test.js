import test from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {artifactHunt, encounterCheck, generateLoot, penetration, rollDice, validLoot} from '../engine.js';
import {sampleLoot} from '../sample-data.js';
const loot=JSON.parse(readFileSync(new URL('../../data/loot_tables.json',import.meta.url)));
test('repository and fallback tables validate',()=>{assert.ok(validLoot(loot));assert.ok(validLoot(sampleLoot));});
test('dice expressions enforce limits and include both modifiers',()=>{assert.deepEqual(rollDice('2d6+3',-1,()=>0),{total:4,detail:'[1, 1] + 2'});assert.equal(rollDice('D100',0,()=>.99999).total,100);for(const expression of ['0d6','101d6','2d1','d9999999','alert(1)','d20+999999'])assert.throws(()=>rollDice(expression));});
test('all exact matching corpse pools stack; other contexts do not',()=>{const r=generateLoot(loot,{}, {source_type:'stalker',source_key:'corpse',faction:'military',rank:'veteran',tier:3},1,0,()=>0);assert.deepEqual(r.pools,['stalker_base','stalker_military','stalker_veteran','stalker_tier3']);assert.equal(r.items.find(i=>i.name==='ammo:545_ap').quantity,15);});
test('regional pool only stacks in matching region',()=>{const base={source_type:'container',source_key:'cache'};assert.deepEqual(generateLoot(loot,{},base,1,0,()=>0).pools,['container_cache']);assert.deepEqual(generateLoot(loot,{}, {...base,region:'yantar'},1,0,()=>0).pools,['container_cache','cache_yantar']);});
test('skinning checks gate all drops; no automatic natural 1 failure',()=>{const c={source_type:'mutant',source_key:'blind_dog'};assert.equal(generateLoot(loot,{},c,2,0,()=>0).items.length,0);assert.equal(generateLoot(loot,{},c,2,20,()=>0).items[0].quantity,2);assert.throws(()=>generateLoot(loot,{}, {...c,source_key:'unknown'},1,0));});
test('empty weighted draws return nothing; quantities aggregate and catalog names resolve',()=>{assert.equal(generateLoot(sampleLoot,{}, {source_type:'container',source_key:'stash'},1,0,()=>.9999).items.length,0);const r=generateLoot(loot,{'ammo:9x18_fmj':{name:'9x18mm FMJ'}},{source_type:'container',source_key:'stash'},1,0,()=>.7);assert.ok(r.items.some(i=>i.name==='9x18mm FMJ'));});
test('penetration boundaries mirror combat.py',()=>{for(const [delta,damage] of [[0,100],[-1,50],[-15,50],[-16,15],[-30,15],[-31,0]])assert.equal(penetration(40+delta,40).damage,damage);});

test('artifact sweep gates detection at DC and safe extraction at DC + 5',()=>{
  for(const [total,expected] of [[14,'NO SIGNAL'],[15,'DETECTED · Extraction unsafe'],[19,'DETECTED · Extraction unsafe'],[20,'DETECTED · Safe extraction']]){
    const r=artifactHunt(total-1,15,()=>0);
    assert.equal(r.total,total);
    assert.ok(r.outcome.startsWith(expected));
  }
  assert.match(artifactHunt(-5,0,()=>0).outcome,/NO SIGNAL/);
  assert.match(artifactHunt(20,20,()=>0).outcome,/Extraction unsafe/);
});
test('encounter threats change at DC and DC + 5; alertness can reduce danger',()=>{
  for(const [total,expected] of [[13,'QUIET PASSAGE'],[14,'NEARBY CONTACT'],[18,'NEARBY CONTACT'],[19,'HOSTILE CONTACT']]){
    const r=encounterCheck(total-1,14,()=>0);
    assert.equal(r.total,total);
    assert.ok(r.outcome.startsWith(expected));
  }
  assert.match(encounterCheck(-10,14,()=>.99999).outcome,/QUIET PASSAGE/);
});
