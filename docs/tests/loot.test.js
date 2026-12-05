import test from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {validCategoryLoot, mutantSpecies, generateCategoryLoot, formatLootReport, lootWeights} from '../loot.js';
import {bundledLoot} from '../loot-fallback.js';
const tables=JSON.parse(readFileSync(new URL('../data/loot_tables.json',import.meta.url)));
const sequence=(...values)=>()=>{assert.ok(values.length,'Unexpected random draw');return values.shift();};

test('tiers and ranks increase draw counts and favor rare loot while faction boosts its patch',()=>{
  const low=lootWeights(tables,{source_type:'corpse',tier:'1',rank:'novice'});
  const high=lootWeights(tables,{source_type:'corpse',tier:'3',rank:'master',faction:'duty'});
  const entry=(weights,key)=>weights.categories.find(([name])=>name===key)[1];
  assert.ok(high.bonus>low.bonus);
  assert.ok(entry(high,'medical')/entry(high,'junk')>entry(low,'medical')/entry(low,'junk'));
  const common=tables.items.money.find(i=>i.id==='rubles_10'),rare=tables.items.money.find(i=>i.id==='rubles_1000');
  assert.ok(high.itemWeight(rare)/high.itemWeight(common)>low.itemWeight(rare)/low.itemWeight(common));
  const patch=tables.items.junk.find(i=>i.id==='patch_dolg');
  const noFaction=lootWeights(tables,{source_type:'corpse',tier:'3',rank:'master'});
  assert.equal(high.itemWeight(patch),noFaction.itemWeight(patch)*8);
  assert.equal(high.itemWeight(tables.items.junk[0]),noFaction.itemWeight(tables.items.junk[0]));
  assert.ok(lootWeights(tables,{source_type:'stash',stash_tier:'3'}).bonus>lootWeights(tables,{source_type:'stash',stash_tier:'1'}).bonus);
  const missing=structuredClone(tables);delete missing.modifiers;
  assert.equal(lootWeights(missing,{source_type:'corpse',rank:'master',tier:'3'}).itemWeight(patch),patch.weight);
  assert.equal(lootWeights(missing,{source_type:'corpse',rank:'master',tier:'3'}).bonus,0);
});

test('published category tables and full offline fallback match and validate',()=>{
  assert.ok(validCategoryLoot(tables));assert.deepEqual(bundledLoot,tables);
  for(const mutate of [d=>d.items.money[0].amount.min=0,d=>d.items.junk[0].weight=-1,d=>d.sources.stash.category_weights.missing=10,d=>d.items.mutant_parts[0].mutant=null,d=>d.items.mutant_meat[0].mutant=null]){
    const invalid=structuredClone(tables);mutate(invalid);assert.equal(validCategoryLoot(invalid),false);
  }
});

test('each source category follows category weights and item weight boundaries',()=>{
  for(const [type,source] of Object.entries(tables.sources)){
    const total=Object.values(source.category_weights).reduce((a,b)=>a+b,0);let start=0;
    for(const [category,weight] of Object.entries(source.category_weights)){
      const categoryTicket=(start+weight/2)/total;
      for(const [itemTicket,expected] of [[0,tables.items[category][0]],[.999999,tables.items[category].at(-1)]]){
        const draws=source.roll_count.min;
        const values=[0,...Array.from({length:draws},()=>[categoryTicket,itemTicket,...(expected.amount?[0]:[])]).flat()];
        const report=generateCategoryLoot(tables,{source_type:type,source_key:'all'},1,sequence(...values));
        assert.equal(report.items.length,1);assert.equal(report.items[0].id,expected.id);
        assert.equal(report.items[0].category,category);assert.equal(report.items[0].rarity,expected.rarity);
        assert.equal(report.items[0].quantity,draws*(expected.amount?.min??1));
        assert.equal(report.totalWeight,report.items[0].quantity*expected.weight_kg);
      }
      start+=weight;
    }
  }
});

test('all 17 species restrict every drop to that mutant; unknown species fail',()=>{
  assert.deepEqual(mutantSpecies(tables),['Blind Dog','Bloodsucker','Boar','Burer','Cat','Chimera','Controller','Flesh','Fracture','Lurker','Pseudodog','Pseudogiant','Psy-dog','Psysucker','Snork','Tushkano','Zombie']);
  for(const species of mutantSpecies(tables)){
    const report=generateCategoryLoot(tables,{source_type:'mutant',source_key:species},20,()=>.99999);
    assert.ok(report.items.every(item=>item.mutant===species));
    assert.equal(report.items.reduce((sum,item)=>sum+item.quantity,0),40);
  }
  assert.throws(()=>generateCategoryLoot(tables,{source_type:'mutant',source_key:'unknown'},1));
});

test('mutant meat rolls match species and include details in the copied report',()=>{
  for(const meat of tables.items.mutant_meat){
    const report=generateCategoryLoot(tables,{source_type:'mutant',source_key:meat.mutant},1,sequence(0,.99,0));
    assert.equal(report.items[0].id,meat.id);
    const text=formatLootReport(meat.mutant,report);
    for(const detail of ['[Mutant Meat]',meat.stats.tier,meat.stats.preparation,meat.stats.radiation])assert.ok(text.includes(detail));
  }
  const all=generateCategoryLoot(tables,{source_type:'mutant',source_key:'all'},1,sequence(0,.99,.99999));
  assert.equal(all.items[0].id,tables.items.mutant_meat.at(-1).id);
  const noMeat=generateCategoryLoot(tables,{source_type:'mutant',source_key:'Cat'},1,sequence(0,.99,0));
  assert.equal(noMeat.items[0].category,'mutant_parts');
});

test('inclusive money ranges aggregate stacks and multiply unit weight',()=>{
  const data=structuredClone(tables);
  data.sources.stash={label:'Money',roll_count:{min:1,max:1},category_weights:{money:100}};
  for(const ticket of [0,.999999]){
    const report=generateCategoryLoot(data,{source_type:'stash'},2,()=>ticket);
    const expected=ticket===0?data.items.money[0]:data.items.money.at(-1);
    assert.equal(report.items[0].quantity,2*(ticket===0?expected.amount.min:expected.amount.max));
    assert.equal(report.totalWeight,report.items[0].quantity*expected.weight_kg);
  }
});

test('Discord report includes quantity, weights, rarity, notes and tags',()=>{
  const text=formatLootReport('Blind Dog · 1 search',{items:[{name:'Test drop',quantity:3,weight_kg:.02,totalWeight:.06,rarity:'very_rare',note:'Grants x1 stash location on use',tag:'Scientific Equipment'}],totalWeight:.06,checks:[]});
  for(const part of ['Total haul weight: 0.06 kg','3 × Test drop','0.02 kg each; 0.06 kg total','Very Rare','Grants x1 stash location on use','Scientific Equipment'])assert.ok(text.includes(part));
  assert.ok(!text.includes('undefined'));
});
