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
export const sampleLoot = {items:[{id:'supplies:bandage',name:'Bandage',category:'medical'},{id:'parts:dog_tail',name:'Blind Dog Tail',category:'mutant_part'}], pools:[
  {id:'sample_stash',source_type:'container',source_key:'stash',draws_min:1,draws_max:3,drops:[{key:'bandage',item_id:'supplies:bandage',weight:3,min:1,max:2},{key:'empty',weight:1}]},
  {id:'sample_corpse',source_type:'stalker',source_key:'corpse',draws_min:1,draws_max:2,drops:[{key:'bandage',item_id:'supplies:bandage',weight:1}]},
  {id:'sample_dog',source_type:'mutant',source_key:'blind_dog',draws_min:1,draws_max:1,harvest_dc:10,drops:[{key:'tail',item_id:'parts:dog_tail',weight:1}]}
]};
