export const factions = {
  loner: 'Loner', bandit: 'Bandit', duty: 'Duty', freedom: 'Freedom', military: 'Military', merc: 'Merc',
  clear_sky: 'Clear Sky', ecologists: 'Ecologists', monolith: 'Monolith', renegade: 'Renegade', sin: 'Sin', unisg: 'UNISG'
};
const pool = (first, last, monikers) => ({ first, last, monikers });
export const sampleNames = { factions: {
  loner: pool(['Yuri', 'Anton', 'Misha'], ['Kovalenko', 'Petrenko', 'Volkov'], ['Rust', 'Sparrow', 'Latch']),
  bandit: pool(['Grisha', 'Vasyl', 'Dima'], ['Kruglov', 'Chernov', 'Belov'], ['Shiv', 'Rat', 'Knuckles']),
  duty: pool(['Viktor', 'Sergei', 'Pavel'], ['Voronin', 'Tkachenko', 'Orlov'], ['Bastion', 'Hammer', 'Bulwark']),
  freedom: pool(['Luka', 'Sasha', 'Nikita'], ['Zelenko', 'Lebedev', 'Moroz'], ['Haze', 'Willow', 'Jazz']),
  military: pool(['Oleg', 'Roman', 'Dmitri'], ['Sokolov', 'Kravchenko', 'Ivanov'], ['Falcon', 'Vector', 'Bravo']),
  merc: pool(['Erik', 'Mark', 'Alex'], ['Weber', 'Novak', 'Keller'], ['Rook', 'Broker', 'Jackal']),
  clear_sky: pool(['Lev', 'Nikolai', 'Taras'], ['Melnyk', 'Bondar', 'Savchenko'], ['Reed', 'Marsh', 'Beacon']),
  ecologists: pool(['Boris', 'Valery', 'Yevgeny'], ['Kozlov', 'Zaitsev', 'Fedorov'], ['Isotope', 'Probe', 'Geiger']),
  monolith: pool(['Andrei', 'Kirill', 'Ilya'], ['Mironov', 'Titov', 'Karpov'], ['Pilgrim', 'Psalm', 'Obelisk']),
  renegade: pool(['Vadim', 'Ruslan', 'Igor'], ['Popov', 'Gusev', 'Markov'], ['Splinter', 'Vagrant', 'Scab']),
  sin: pool(['Artyom', 'Gleb', 'Yakov'], ['Savin', 'Burov', 'Krylov'], ['Ash', 'Vesper', 'Hollow']),
  unisg: pool(['Jonas', 'Adrian', 'Martin'], ['Fischer', 'Bauer', 'Kovac'], ['Sierra', 'Echo', 'Argus'])
}};
export const sampleChatter = { entries: [
  {type:'news', faction:'loner', text:'A blowout passed through the northern sectors. Give the anomalies time to settle before heading out.'},
  {type:'dialogue', faction:'loner', text:'Anyone heading toward the Garbage? The old road is quiet. Too quiet. Could use another pair of eyes.'},
  {type:'dialogue', faction:'bandit', text:'Bridge toll just went up. Bring something worth our time, and maybe we let you keep your boots.'},
  {type:'news', faction:'duty', text:'Perimeter secured. Civilian stalkers: keep clear of the northern checkpoint until the mutant sweep is complete.'},
  {type:'dialogue', faction:'freedom', text:'Clear sky over the warehouses for once. Come by the fire. We even saved you a seat.'},
  {type:'news', faction:'military', text:'Restricted sector. Unauthorized personnel will turn back immediately. This is your only warning.'},
  {type:'dialogue', faction:'merc', text:'Package recovered. Changing extraction point. Keep this frequency clear until we are out.'},
  {type:'dialogue', faction:'clear_sky', text:'The reeds are moving against the wind again. Mark the location and take the long way around.'},
  {type:'news', faction:'ecologists', text:'Unusual thermal readings near the tunnel. Field teams requested. Sealed protective equipment is mandatory.'},
  {type:'dialogue', faction:'monolith', text:'The light calls us forward. Stand firm, brothers. We shall guard the sacred ground.'},
  {type:'dialogue', faction:'renegade', text:'We lost the camp. Meet at the broken pump station after dark. Come alone.'},
  {type:'dialogue', faction:'sin', text:'Listen beneath the static. The earth remembers what they buried here.'},
  {type:'news', faction:'unisg', text:'Observation team to command: survey complete. Maintaining radio silence until the next window.'}
]};
export const sampleLoot = {items:[{id:'supplies:bandage',name:'Bandage',category:'medical'},{id:'parts:dog_tail',name:'Blind Dog Tail',category:'mutant_part'}], pools:[
  {id:'sample_stash',source_type:'container',source_key:'stash',draws_min:1,draws_max:3,drops:[{key:'bandage',item_id:'supplies:bandage',weight:3,min:1,max:2},{key:'empty',weight:1}]},
  {id:'sample_corpse',source_type:'stalker',source_key:'corpse',draws_min:1,draws_max:2,drops:[{key:'bandage',item_id:'supplies:bandage',weight:1}]},
  {id:'sample_dog',source_type:'mutant',source_key:'blind_dog',draws_min:1,draws_max:1,harvest_dc:10,drops:[{key:'tail',item_id:'parts:dog_tail',weight:1}]}
]};
