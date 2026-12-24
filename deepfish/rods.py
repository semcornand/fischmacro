"""Every Fisch rod (291, from the official wiki fischipedia.org, Category:Fishing Rods, Dec 2026)
and which minigame solver it needs.

Most rods only add effects to the normal bar (slashes, freezes, progress boosts, extra fish...),
so they run on the standard solver. A few replace or reshape the minigame and need their own.
"""

ALL_RODS = [
    "Abaia's Spite",
    "Abyssal Specter Rod",
    "Acidgrinder",
    "Adventurer's Rod",
    "Anchor n' Chain",
    "Ancient Idol Rod",
    "Antler Rod",
    "Apollo's Sunshot",
    "Arctic Rod",
    "Artisan Rod",
    "Astraeus Serenade",
    "Astral Rod",
    "Astralhook Rod",
    "Auric Rod",
    "Aurora Rod",
    "Avalanche Rod",
    "Axe of Rhoads",
    "Azure Of Lagoon",
    "Bat Whisperer Rod",
    "Beach Ball Rod",
    "Bellona's Waraxe",
    "Birthday Candle Rod",
    "Black Fairy",
    "Blade Of Glorp",
    "Blazebringer Rod",
    "Bloomspire",
    "Bloomspire: Blooming Splendor",
    "Bloomspire: Slumbering Elegance",
    "Bloomspire: Twisted Toxins",
    "Boglin Branch",
    "Bone Blade",
    "Boreal Rod",
    "Breeze Caster",
    "Brick Built Rod",
    "Brick Rod",
    "Brine-Infused Rod",
    "Brother's Rod",
    "Buddy Bond Rod",
    "Bunnybloom Caster",
    "Candy Cane Rod",
    "Candy Cane-Clobber",
    "Carbon Rod",
    "Carrot Rod",
    "Castbound",
    "Celestial Rod",
    "Cerebra",
    "Cerulean Fang Rod",
    "Challenger's Rod",
    "Champions Rod",
    "Chasm-Stalker",
    "Cheeto Rod",
    "Christmas Tree Rod",
    "Chrysalis",
    "Cinder Block Rod",
    "Cinderstring",
    "Clickbait Caster",
    "Clover Rod",
    "Cookie Caster",
    "Coral Rod",
    "Cornucopia Rod",
    "Creamsicle Rod",
    "Crew Rod",
    "Crimsonwrath",
    "Crowbar",
    "Cryolash",
    "Crystalized Rod",
    "Cupid's Bow",
    "Cupid's Embrace",
    "Cusk Purger",
    "D.R.E.D.",
    "Darkheart",
    "Dave Rod",
    "Daybreaker Rod",
    "Dead Man's Rod",
    "Decayed Rod",
    "Demon-Slayer",
    "Depthseeker Rod",
    "Destiny Rod",
    "Doomsekkar Rod",
    "Dreambreaker",
    "Dusekkar Rod",
    "Duskwire",
    "Dutchman's Rod",
    "Eardrum",
    "Egg Rod",
    "Eidolon Rod",
    "Elder Mossripper",
    "Eldritch Rod",
    "Electric Guitar",
    "Ethereal Prism Rod",
    "Event Horizon Rod",
    "Evil Pitchfork",
    "Experimental Rod",
    "Fabulous Rod",
    "Fallen Divinity",
    "Fallen Rod",
    "Fallen Snowblade",
    "Fang of the Eclipse",
    "Fangsplitter",
    "Fast Rod",
    "Firefly Rod",
    "Firework Rod",
    "Fischer's Rod",
    "Fischmas Rod",
    "Fish Photographer",
    "Fixer's Rod",
    "Flimsy Rod",
    "Floatie Rod",
    "Fortune Rod",
    "Free Spirit Rod",
    "Friendly Rod",
    "Frog Rod",
    "Frost Warden Rod",
    "Frostbane Rod",
    "Frostfire Rod",
    "Fruitline",
    "Fungal Rod",
    "Gardenkeeper Rod",
    "Gemstone Rod",
    "Gift Rod",
    "Gingerbread Rod",
    "Great Dreamer Rod",
    "Great Rod of Oscar",
    "Hades' Soul-Scythe",
    "Halibut Harpoon",
    "Hammyshork",
    "Haunted Rod",
    "Heaven's Rod",
    "Ice Warpers Rod",
    "Igneous Rupturer",
    "Jack-o-Blazer",
    "Jinglestar Rod",
    "Katana Rod",
    "Kings Rod",
    "Kraken Rod",
    "Krampus's Rod",
    "Krampus-Kutter",
    "Lemonade Serenade",
    "Leprechaun Line",
    "Leviathan's Fang Rod",
    "Liberty-Line",
    "Lobster Rod",
    "Long Rod",
    "Lucid Rod",
    "Lucky Rod",
    "Lullaby",
    "Luminescent Oath",
    "Luminous Rod",
    "Maelstrom",
    "Magma Rod",
    "Magnet Rod",
    "Marrow Rod",
    "Masterline Rod",
    "Merchant Rod",
    "Merlin's Staff",
    "Meteoric Rod",
    "Microphone Rod",
    "Midas Rod",
    "MiguRod",
    "Milk Rod",
    "Mission Specialist's Rod",
    "Moonlit Rod",
    "Mythical Rod",
    "Nates Blade",
    "Necrotic Rod",
    "Nevermoor",
    "New Years Rod",
    "Nico's Yarncaster",
    "NilCaster",
    "No-Life Rod",
    "Noctone",
    "Nocturnal Rod",
    "Noiseform",
    "North Pole",
    "North-Star Rod",
    "Northstar Line",
    "Nutcracker Caster",
    "Olympian Godbreaker",
    "Omniscient Spinecaster",
    "Onirifalx",
    "Oppressor",
    "Original No-Life Rod",
    "Paintbrush",
    "Paleontologist's Rod",
    "Paper Fan Rod",
    "Part",
    "Patriot Rod",
    "Pen Rod",
    "Peppermint Rod",
    "Phoenix Rod",
    "Pinion's Aria",
    "Plaguereaver",
    "Plastic Rod",
    "Polaris Serenade",
    "Pool Noodle Rod",
    "Popsicle Rod",
    "Poseidon Rod",
    "Poseidon's Lance",
    "Precision Rod",
    "Rainbow Cluster Rod",
    "Random Rod",
    "Rapid Rod",
    "Record Breaker",
    "Reinforced Rod",
    "Relic Rod",
    "Remembrance",
    "Requiem",
    "Resourceful Rod",
    "Riptide Rod",
    "Rod of the Cosmos",
    "Rod Of The Depths",
    "Rod Of The Eternal King",
    "Rod Of The Exalted One",
    "Rod Of The Forgotten Fang",
    "Rod of the Singularity",
    "Rod Of The Zenith",
    "Rod Of Time",
    "Rose Rend",
    "Rose Rod",
    "Ruinous Oath",
    "Sand Castle Caster",
    "Sanguine Spire",
    "Santa's Miracle Rod",
    "Santa's Wishkeeper",
    "Scalding Hook",
    "Scarlet Ravager",
    "Scarlet Spincaster Rod",
    "Scavenger Rod",
    "Scurvy Rod",
    "Seasons Rod",
    "Seraphic Rod",
    "Shady Rod",
    "Shamrock Rod",
    "Silly Fun Happy Rod",
    "Smurf Rod",
    "Snowman Rod",
    "SOULREAPER",
    "Soulseamed Felina",
    "Sovereign Doombringer",
    "Spirit of the Forest",
    "Spiritbinder",
    "Splitbranch Twig",
    "Spooky Rod",
    "Starshell Rod",
    "Steady Rod",
    "Steampunk Rod",
    "Stellarwave Melody",
    "Stone Hammer",
    "Stone Rod",
    "Summit Rod",
    "Sunken Rod",
    "Superstar Rod",
    "Sweet-Stinger",
    "Sword of Darkness",
    "Sword of Light",
    "Tempest Rod",
    "Terrotrapper",
    "Test Rod",
    "Thalassar's Ruin",
    "The Boom Ball",
    "The Lost Rod",
    "Tidal Wave Rod",
    "Tidemourner",
    "Tiki Rod",
    "Titanium Rod",
    "Toxic Spire Rod",
    "Toxinburst Rod",
    "Training Rod",
    "Tranquility Rod",
    "Treasure Rod",
    "Trident Rod",
    "Tryhard Rod",
    "Turkey-Leg Line",
    "Upside-Down Rod",
    "Verdant Oath",
    "Verdant Shear Rod",
    "View Smasher",
    "Vinefang Rod",
    "Vineweaver Rod",
    "Volcanic Rod",
    "Voyager Rod",
    "Webweaver Rod",
    "Wicked Fang Rod",
    "Wildflower Rod",
    "Wind Elemental",
    "Wingkeeper",
    "Wingripper",
    "Wisdom Rod",
    "Xorcist",
    "Zeus Rod",
    "Zeus's Thundermaul"
]

# Rods with their own minigame -> the solver name the engine uses (the original DeepFish names).
SPECIAL = {
    "Pinion's Aria": "Pinions Aria",          # glowing lilac bar, notes float around (bonus speed)
    "Requiem": "Requiem",                     # every press/release on the fish gives progress
    "Darkheart": "Darkheart",                 # the screen goes dark
    "Bellona's Waraxe": "Bellona's Waraxe",   # two fish, two minigames at once
    "Dreambreaker": "Dreambreaker",           # input inverts after 40 % progress
    "Tranquility Rod": "Tranquility",         # 4-lane rhythm game instead of the bar
    "Noiseform": "Noiseform",                 # zones to pick, rhythm-like
    "Verdant Oath": "Verdant Oath",           # the bar breaks in half around a green bar
    "Lullaby": "Lullaby",                     # blasts on the beat
    "Castbound": "Castbound",                 # rainbow bar on a purple track, a violet sword is the fish
    "Remembrance": "Remembrance",             # a white and a dark fish
    "MiguRod": "MiguRod",                     # its own bar look
    "Halibut Harpoon": "Halibut Harpoon",     # homing harpoons
    "Splitbranch Twig": "Splitbranch Twig",   # pick one of two fish first
    "Tryhard Rod": "Tryhard Rod",             # red bar on a see-through track
    "Stellarwave Melody": "Stellarwave Melody",  # zodiac signs to click
    "Black Fairy": "Black Fairy",             # a target to hit with the special key
    "Record Breaker": "Recordbreaker",        # a rhythm check with a key press
    "Duskwire": "Duskwire",                   # near-black track, fading grey bar, white fish (wiki UI)
    "Milk Rod": "Milk Rod",                   # white spoon bar on a purple track with white text
}

# Standard bar, but with something the bot can't do or that may confuse it.
CAUTION = {
    "Floatie Rod": "the bar rises during the minigame and may leave the area the bot reads",
    "Breeze Caster": "the minigame shakes constantly; detection may wobble",
    "Lemonade Serenade": "holding squeezes the bar; the bot holds normally, so the bar will squeeze at times",
    "Santa's Wishkeeper": "holding squeezes the bar; the bot holds normally, so the bar will squeeze at times",
    "Silly Fun Happy Rod": "plays one of 5 different minigames each time; only the normal one is handled",
    "D.R.E.D.": "two fish on the bar; the bot follows one of them",
    "Oppressor": "parries need the special-action key, which the bot doesn't press",
    "Xorcist": "its meter needs the special-action key, which the bot doesn't press",
    "Dutchman's Rod": "launching fish needs the special-action key, which the bot doesn't press",
    "Steampunk Rod": "its boost needs a key combo, which the bot doesn't press",
    "Acidgrinder": "its charge meter fills while holding; the bot holds as needed to reel",
    "Precision Rod": "the bar moves at a different speed on and off the fish",
}

# Standard solver with the colours DeepFish used for these rods (Onirifalx and Nates Blade measured
# from the user's videos; Nates Blade's bar grows from ~35 % to ~90 % of the track during a fight).
PRESETS = {
    "Nates Blade": dict(BarLeftColor="0xAD1124,0xA31827,0xB11022", BarRightColor="0xAD1124,0xA31827,0xB11022",
                        BarColorTolerance=12, FishColor="0xF6C03C,0xF8E443,0xF0D040", FishBarColorTolerance=20),
    "Onirifalx": dict(BarLeftColor="0xBFE7FC", BarRightColor="0x6887AF", BarColorTolerance=12,
                      FishColor="0x000000", FishBarColorTolerance=8),
    "Astraeus Serenade": dict(FishColor="0x98816E", FishBarColorTolerance=20, BarLeftColor="0xD8C55B",
                              BarRightColor="0x9E59FF", BarColorTolerance=10),
    "Verdant Oath": dict(FishColor="0x434B5B", BarLeftColor="0x67512C", BarRightColor="0x65502D",
                         ArrowColor="0x848587", BarColorTolerance=3, FishBarColorTolerance=12, ArrowColorTolerance=0),
    "Halibut Harpoon": dict(FishColor="0x0D0B0B", BarLeftColor="0x5D52A8", BarRightColor="0x5D52A8",
                            ArrowColor="0x413A76", BarColorTolerance=3, FishBarColorTolerance=3, ArrowColorTolerance=3),
    "Remembrance": dict(FishColor="0xFFFFFF", FishBarColorTolerance=10, BarLeftColor="0xB5B5B5",
                        BarRightColor="0xB5B5B5", BarColorTolerance=10),
    "MiguRod": dict(BarLeftColor="0xE9B681,0xE0A66F,0xD1935B", BarRightColor="0xE9B681,0xE0A66F,0xD1935B",
                    BarColorTolerance=14, FishColor="0xF9D9D4,0xFAD6CE,0xF9D4C7,0xF9D2C4,0xF8D0B7",
                    FishBarColorTolerance=10),
    "Record Breaker": dict(BarLeftColor="0x9E3030,0xDF6E6E,0xDC4A4A,0x661212,0x571A1A,0x7A3C3C,0x792929,0x380A0A",
                           BarRightColor="0x9E3030,0xDF6E6E,0xDC4A4A,0x661212,0x571A1A,0x7A3C3C,0x792929,0x380A0A",
                           BarColorTolerance=14, FishColor="0x434B5B", FishBarColorTolerance=6,
                           ArrowColor="0xFF00FF", ArrowColorTolerance=0),
}

# The standard colours (also used to undo a special rod's preset when going back to a normal rod).
STANDARD_COLOURS = dict(FishColor="0x434B5B", BarLeftColor="0xF1F1F1", BarRightColor="0xF1F1F1",
                        ArrowColor="0x848587", BarColorTolerance=3, FishBarColorTolerance=3, ArrowColorTolerance=3)

# Control modes each solver allows (from the original's RefreshControlModes / SpecialRodChanged).
# (Pinion's Aria: Precision here - the Python port has its own detector for it, see vision.pinion_*)
FORCED_MODE = {"Requiem": "Lines", "Darkheart": "Lines", "Lullaby": "Lines", "Verdant Oath": "Precision",
               "Black Fairy": "Lines", "Remembrance": "Precision", "Pinions Aria": "Precision", "Castbound": "Precision",
               "MiguRod": "Precision", "Halibut Harpoon": "Precision", "Tryhard Rod": "Precision",
               "Stellarwave Melody": "Precision", "Recordbreaker": "Precision", "Noiseform": "Precision",
               "Duskwire": "Precision", "Milk Rod": "Precision"}


DEFAULT_ROD = "Flimsy Rod"  # the starter rod: normal white bar


def solver_for(rod):
    """The SpecialRod value the engine needs for a rod name ("None" = standard bar)."""
    return SPECIAL.get(rod, "None")


def describe(rod, supported):
    """One line for the GUI: what kind of minigame the rod has and whether the bot handles it."""
    if rod in SPECIAL:
        s = SPECIAL[rod]
        if s in supported:
            return "Own minigame - supported."
        return "Own minigame - not ported to the Python version yet."
    if rod in CAUTION:
        return "Standard bar - works, but note: " + CAUTION[rod] + "."
    if rod in PRESETS:
        return "Standard bar with its own colours - supported."
    return "Standard bar - supported."


def apply_rod(rod, current):
    """Settings to change when this rod is picked. current: dict of the profile's present values."""
    changes = {"SpecialRod": solver_for(rod)}
    if rod in PRESETS:
        changes.update(PRESETS[rod])
    else:
        # every other rod (Flimsy Rod and the like) has the normal white bar: put those colours back
        changes.update(STANDARD_COLOURS)
    mode = FORCED_MODE.get(changes["SpecialRod"])
    if mode:
        changes["ControlMode"] = mode
    return changes
