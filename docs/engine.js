export function integer(min, max, random = Math.random) {
  return Math.floor(random() * (max - min + 1)) + min;
}
export const pick = (values, random = Math.random) => values[integer(0, values.length - 1, random)];
export function rollDice(expression, modifier = 0, random = Math.random) {
  const match = expression.replace(/\s/g, '').match(/^(\d*)d(\d+)([+-]\d+)?$/i);
  if (!match) throw new Error('Use a dice expression such as d20, 2d6, or 3d8+2.');
  const count = Number(match[1] || 1), sides = Number(match[2]), bonus = Number(match[3] || 0) + modifier;
  if (!Number.isSafeInteger(count) || count < 1 || count > 100 || !Number.isSafeInteger(sides) || sides < 2 || sides > 100000 || !Number.isSafeInteger(bonus) || Math.abs(bonus) > 10000) throw new Error('Limits: 1–100 dice, 2–100000 sides, total modifier ±10000.');
  const rolls = Array.from({length:count}, () => integer(1, sides, random));
  return {total:rolls.reduce((a,b) => a+b, bonus), detail:`[${rolls.join(', ')}]${bonus ? ` ${bonus > 0 ? '+' : '−'} ${Math.abs(bonus)}` : ''}`};
}
export function penetration(pen, br) {
  const delta = pen - br;
  const [label, damage] = delta >= 0 ? ['Full penetration',100] : delta >= -15 ? ['Partial penetration / spalling',50] : delta >= -30 ? ['Deflection / blunt trauma',15] : ['No effect / ricochet',0];
  return {delta,label,damage};
}
// Explicit field rules for the web utilities; a single sweep gates detection and safe extraction.
export function artifactHunt(modifier, dc, random = Math.random) {
  const result = rollDice('d20', modifier, random);
  const outcome = result.total >= dc + 5 ? 'DETECTED · Safe extraction successful'
    : result.total >= dc ? 'DETECTED · Extraction unsafe; artifact remains in the anomaly'
    : 'NO SIGNAL · Nothing detected; no extraction';
  return {...result, outcome};
}
export function encounterCheck(modifier, dc, random = Math.random) {
  const result = rollDice('d20', modifier, random);
  const outcome = result.total >= dc + 5 ? 'HOSTILE CONTACT · Immediate threat; prepare for combat'
    : result.total >= dc ? 'NEARBY CONTACT · Encounter detected; assess before approaching'
    : 'QUIET PASSAGE · No encounter detected';
  return {...result, outcome};
}
export function validLoot(data) {
  return Array.isArray(data?.items) && Array.isArray(data?.pools) && data.pools.length > 0 && data.pools.every(p =>
    typeof p.id === 'string' && ['container','stalker','mutant'].includes(p.source_type) && typeof p.source_key === 'string' &&
    Number.isInteger(p.draws_min) && Number.isInteger(p.draws_max) && p.draws_min >= 0 && p.draws_max >= p.draws_min && p.draws_max <= 100 &&
    (p.source_type !== 'mutant' || Number.isFinite(p.harvest_dc)) && Array.isArray(p.drops) && p.drops.length > 0 &&
    p.drops.every(d => Number.isFinite(d.weight) && d.weight > 0 && Number.isInteger(d.min ?? 1) && Number.isInteger(d.max ?? 1) && (d.min ?? 1) >= 1 && (d.max ?? 1) >= (d.min ?? 1) && (d.max ?? 1) <= 100000));
}
export function generateLoot(data, catalog, context, searches, skill, random = Math.random) {
  const pools = data.pools.filter(p => p.source_type === context.source_type && p.source_key === context.source_key && ['faction','rank','region','tier'].every(k => p[k] == null || p[k] === context[k]));
  if (!pools.length) throw new Error('No matching pools for these parameters.');
  const items = new Map(), checks = [];
  for (let n=0;n<searches;n++) {
    if (context.source_type === 'mutant') {
      const dc = Math.max(...pools.map(p=>p.harvest_dc)), natural = integer(1,20,random), success = natural + skill >= dc;
      checks.push(`Harvest ${n+1}: ${natural} ${skill >= 0 ? '+' : '−'} ${Math.abs(skill)} vs DC ${dc} — ${success ? 'success' : 'failed'}`);
      if (!success) continue;
    }
    for (const pool of pools) {
      for (let i=integer(pool.draws_min,pool.draws_max,random);i>0;i--) {
        let ticket = random() * pool.drops.reduce((sum,d)=>sum+d.weight,0);
        const drop = pool.drops.find(d => (ticket -= d.weight) < 0) || pool.drops.at(-1);
        if (!drop.item_id) continue;
        const definition = data.items.find(i=>i.id===drop.item_id) || catalog[drop.item_id] || {};
        const note = [drop.condition || definition.condition, drop.notes || definition.notes].filter(Boolean).join(' · ') || 'Condition not specified — GM discretion';
        const key = `${drop.item_id}|${note}`;
        const item = items.get(key) || {name:definition.name || drop.item_id, quantity:0, note};
        item.quantity += integer(drop.min ?? 1,drop.max ?? 1,random); items.set(key,item);
      }
    }
  }
  return {items:[...items.values()], checks, pools:pools.map(p=>p.id)};
}
