"""Zone dispatches adapted from the dynamic news in Ultimaate Dialogue Expansion 2.1."""

# st_dynamic_news.xml: zone_activity reports, death_reason and
# res_fake_death_mutant notices, and the artefact and loot_good finds.
EVENT_POOLS = {
    "callsigns": ("Flintlock", "Tin Cup", "Rook", "Soot", "Moth", "Copperhead", "Latch", "Gravel"),
    "sectors": (
        # South Zone
        "Cordon", "Garbage", "Agroprom", "Great Swamps", "Rostok", "Wild Territory",
        "Dark Valley", "Darkscape", "Truck Cemetery", "Yantar",
        # North Zone
        "Army Warehouses", "Dead City", "Limansk", "Abandoned Hospital", "Zaton",
        "Jupiter", "Red Forest", "CNPP", "Radar",
    ),
    "weapons": ("a clean AK-74", "a working Vintorez", "a solid TOZ-34"),
    "gear": ("a SEVA suit with the seals intact", "a spare Sunrise suit", "a working Bear detector"),
    "medical": ("two sealed army medkits", "a pack of fresh bandages", "a dry blister pack of antirads"),
    "artifacts": ("a Jellyfish", "a Moonlight", "a Stone Flower"),
    "parts": ("a handful of springs", "a box of clean bolts", "a spare extractor and two pins"),
}

RIVALS = (("Duty", "Freedom"), ("Loners", "Bandits"), ("Military", "Mercenaries"))
MUTANTS = ("bloodsuckers", "blind dogs", "boars", "lurkers", "pseudodogs")
ANOMALIES = ("an Electro", "a Vortex", "a Springboard", "a Burner")

EVENT_TEMPLATES = {
    "fights": (
        "Heavy shooting in {sector}. {faction} and {rival} have been trading bursts for ten minutes. Road's closed as far as I'm concerned.",
        "{faction} and {rival} are taking potshots across the sector line in {sector}. Nobody's come out to talk yet.",
        "This is {speaker}. We're pinned down in {sector}. {faction} pushed through the checkpoint and now {rival} have opened fire. Find another crossing.",
        "Watch it in {sector}. A pack of {mutants} came out of cover and hit the back of our column.",
        "Bandits are charging a toll in {sector}. Took a rookie's rifle and his boots. Pass the word.",
        "Two loners got held up by Renegades in {sector}. They came back with empty packs and one working radio between them.",
        "Couldn't see a damn thing in the fog in {sector}. Then {mutants} ran straight into a fight between {faction} and {rival}. Everyone's shooting now.",
    ),
    "death_reports": (
        "Confirmed dead: {fallen}. Hit {anomaly} in {sector}. Stay off that route.",
        "{fallen} is down in {sector}. Shot through the chest. No pulse. Shooting hasn't stopped.",
        "Urgent from {sector}: {fallen} killed by {mutants}. Keep clear. They're still here.",
        "Field report, {sector}: {fallen} caught in the crossfire. Confirmed KIA.",
        "Recovered {fallen}'s PDA in {sector}. Stalker dead, cause unknown. Pass it to the camp.",
        "{fallen} didn't make it out of {sector}. Walked into {anomaly}. We've marked the path with bolts.",
    ),
    "obituaries": (
        "Lost {fallen} in {sector}. We were drinking together yesterday. If you're at the fire tonight, save them a place.",
        "{fallen} carried me halfway out of {sector} once and never asked for a ruble. They're gone now. Rest easy, stalker.",
        "We brought {fallen}'s patch back from {sector}. It'll hang beside the others. Here's to a dry camp and a quiet watch, wherever you are.",
        "{fallen} died in {sector}. Always took the last watch so the rookies could sleep. Get some rest yourself for once, friend.",
        "{fallen}'s radio went quiet in {sector}. The cause is anybody's guess. We know who walked us home last winter. That's what I'll remember.",
    ),
}

LOOT_TEMPLATES = {
    "weapons": (
        "Pulled {item} off a body in {sector}. Cycles fine. Yeah, I'll take it.",
        "Someone wrapped {item} in oilcloth and stashed it in {sector}. I've paid good money for rifles in worse shape.",
        "Found {item} in a pack in {sector}. The bore's cleaner than anything the trader tried to sell me.",
    ),
    "gear": (
        "The poor bastard in {sector} had {item}. His troubles are over. I've still got to get home.",
        "Cracked a locker in {sector} and found {item}. Guess who's finally getting an upgrade.",
    ),
    "medical": (
        "The tin under the stairs in {sector} had {item}. About time I stopped patching myself up with my shirt.",
        "Found {item} in a dead stalker's pack in {sector}. Thanks, friend. Someone will make it home with this.",
    ),
    "artifacts": (
        "Nearly lost my footing in {sector}, but I came out with {item}. Straight in the lead box.",
        "Detector was screaming in {sector}. Came back with {item} and both boots. My lucky day.",
        "Unwrapped a stash in {sector} and found {item}. If you're asking which stash, keep asking.",
    ),
    "parts": (
        "Got {item} from a toolbox in {sector}. Laugh now. You'll be asking for spares by morning.",
        "The body in {sector} had {item} tucked away. Fine by me. My kit's held together with wire as it is.",
    ),
}

# The source expansion includes Father Peter's prayer for Yuri Semetsky.
SEMETSKY_TEMPLATES = {
    "death_reports": (
        "PDA alert from {sector}: Yury Semetsky is dead. Again. Stay clear of {anomaly}.",
        "Field report, {sector}: {mutants} got Yury Semetsky. Yes, that Semetsky. Confirmed dead.",
        "Yury Semetsky caught a bullet in {sector}. No pulse. Somebody tell the bar.",
        "Found Yury Semetsky in {sector}. He's dead. I checked twice before sending this.",
    ),
    "obituaries": (
        "Yury Semetsky died in {sector}. Again. Say what you like about the stories, a stalker still deserves a prayer. Rest easy, Yury.",
        "Another farewell for Yury Semetsky, lost in {sector}. I've heard his name at more campfires than I can count. Raise a cup for him tonight.",
        "They say Yury Semetsky met his end in {sector}. The Zone has buried him before, if you believe the tales. Peace to his soul, all the same.",
        "Word from {sector} is that Yury Semetsky is gone. Nobody tells his story quite the same way, but every version ends around a fire. Safe roads, stalker.",
    ),
}
