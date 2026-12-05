// Category and item weights are independent relative probabilities. Rarity is
// descriptive: multiplying by another rarity factor would distort table weights.
export const rarityLabel = value => value.replace(/_/g, ' ').replace(/\b\w/g, c => c.toUpperCase());
const categoryLabels = {junk:'Junk', tool:'Tool', money:'Money', parts:'Parts', medical:'Medical', mutant_parts:'Mutant Parts'};
export const categoryLabel = value => categoryLabels[value] || (value ? rarityLabel(value) : 'Unknown');
export const kg = value => `${Number(value.toFixed(3))} kg`;
const rangeOK = r => r && Number.isSafeInteger(r.min) && Number.isSafeInteger(r.max) && r.min >= 1 && r.max >= r.min && r.max <= 100000;
const positive = n => Number.isFinite(n) && n > 0;
export function validCategoryLoot(data) {
  if (!data?.sources || !data?.items || Array.isArray(data.items)) return false;
  return ['stash', 'corpse', 'mutant'].every(key => {
    const source = data.sources[key];
    return source && typeof source.label === 'string' && rangeOK(source.roll_count) && source.roll_count.max <= 100 &&
      source.category_weights && Object.keys(source.category_weights).length > 0 &&
      Object.entries(source.category_weights).every(([category, weight]) => positive(weight) && Array.isArray(data.items[category]) && data.items[category].length > 0);
  }) && Object.entries(data.items).every(([category, items]) => Array.isArray(items) && items.length > 0 && items.every(item =>
    item && typeof item.id === 'string' && typeof item.name === 'string' && positive(item.weight) &&
    Number.isFinite(item.weight_kg) && item.weight_kg >= 0 && typeof item.rarity === 'string' &&
    (item.amount == null || rangeOK(item.amount)) && (category !== 'mutant_parts' || typeof item.mutant === 'string')));
}
export function mutantSpecies(data) {
  return [...new Set(data.items.mutant_parts.map(item => item.mutant))].sort((a, b) => a.localeCompare(b));
}
function weighted(entries, random) {
  let ticket = random() * entries.reduce((sum, [, weight]) => sum + weight, 0);
  return (entries.find(([, weight]) => (ticket -= weight) < 0) || entries.at(-1))[0];
}
export function generateCategoryLoot(data, context, searches, random = Math.random) {
  const source = data.sources[context.source_type];
  if (!source || !Number.isInteger(searches) || searches < 1 || searches > 20) throw new Error('Choose a valid source and 1–20 searches.');
  const species = context.source_key;
  if (context.source_type === 'mutant' && species !== 'all' && !mutantSpecies(data).includes(species)) throw new Error('Choose a mutant species.');
  const roll = (min, max) => Math.floor(random() * (max - min + 1)) + min;
  const items = new Map();
  for (let search = 0; search < searches; search++) {
    const count = roll(source.roll_count.min, source.roll_count.max);
    for (let draw = 0; draw < count; draw++) {
      const category = weighted(Object.entries(source.category_weights), random);
      const candidates = data.items[category].filter(item => category !== 'mutant_parts' || species === 'all' || !species || item.mutant === species);
      if (!candidates.length) throw new Error('No drops available for this species.');
      const definition = weighted(candidates.map(item => [item, item.weight]), random);
      const item = items.get(definition.id) || {...definition, category, quantity: 0};
      item.quantity += definition.amount ? roll(definition.amount.min, definition.amount.max) : 1;
      items.set(definition.id, item);
    }
  }
  const drops = [...items.values()].map(item => ({...item, totalWeight: item.quantity * item.weight_kg}));
  return {items: drops, totalWeight: drops.reduce((sum, item) => sum + item.totalWeight, 0), checks: [], pools: [source.label]};
}
export function formatLootReport(heading, report) {
  const lines = report.items.map(item => {
    const details = [item.rarity && rarityLabel(item.rarity), Number.isFinite(item.weight_kg) && `${kg(item.weight_kg)} each; ${kg(item.totalWeight)} total`, item.note, item.tag].filter(Boolean);
    return `• [${categoryLabel(item.category)}] ${item.quantity} × ${item.name}${details.length ? ` — ${details.join(' · ')}` : ''}`;
  });
  return [`PDA RECOVERY / ${heading}`, ...(Number.isFinite(report.totalWeight) ? [`Total haul weight: ${kg(report.totalWeight)}`] : []), ...report.checks, ...(lines.length ? lines : ['No usable items recovered.'])].join('\n');
}
