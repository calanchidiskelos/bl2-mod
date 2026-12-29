"""BL2 equipment catalogue. Only game object identifiers and descriptive labels.

Cross-checks for the pool names and balance classes:
https://github.com/BLCM/BLCMods/blob/master/Borderlands%202%20mods/Apocalyptech/BL2%20Better%20Loot%20Mod/input-file-quality.txt
https://github.com/BLCM/BLCMods/blob/master/Borderlands%202%20mods/Apocalyptech/BL2%20Expanded%20Legendary%20Pools/input-file-mod.txt
https://github.com/BLCM/BLCMods/blob/master/Borderlands%202%20mods/RedxYeti/WorldDropsMod.blcm
https://github.com/BLCM/BLCMods/blob/master/Borderlands%202%20mods/Community%20Patch%20Team/Patch.txt
https://github.com/mopioid/Borderlands-Loot-Randomizer/blob/main/LootRandomizer/Mod/bl2/items.py

Resolve only objects present in the running game. Entries tagged boss include
named enemies. DLC takes precedence over boss when both apply. The tier is a
selection group. Always check final item rarity, particularly on relics.
"""
from typing import NamedTuple


class LootEntry(NamedTuple):
    path: str
    cls: str
    kind: str
    tier: str
    source: str
    name: str


_POOL_CLASS = "ItemPoolDefinition"
_LEVELS = (("04_Rare", "blue", "blu"), ("05_VeryRare", "purple", "viola"),
           ("06_Legendary", "legendary", "leggendarie"))
_FAMILIES = (
    ("WeaponPools.Pool_Weapons_All_", "weapon", "Armi"),
    ("ShieldPools.Pool_Shields_All_", "shield", "Scudi"),
    ("GrenadeModPools.Pool_GrenadeMods_", "grenade", "Granate"),
    ("ClassModPools.Pool_ClassMod_", "classmod", "Mod di classe"),
)

# Artifact pool suffixes start one number earlier than those of the other
# equipment families. E-tech and gemstone pools use the very rare draw group.
POOLS = tuple(
    LootEntry("GD_Itempools." + family + suffix, _POOL_CLASS, kind, tier, "base",
              label + " · " + ("leggendari" if kind == "shield" and tier == "legendary" else colour))
    for family, kind, label in _FAMILIES
    for suffix, tier, colour in _LEVELS
) + (
    LootEntry("GD_Itempools.ArtifactPools.Pool_Artifacts_03_Rare", _POOL_CLASS,
              "relic", "blue", "base", "Reliquie blu"),
    LootEntry("GD_Itempools.ArtifactPools.Pool_Artifacts_04_VeryRare", _POOL_CLASS,
              "relic", "purple", "base", "Reliquie viola"),
    LootEntry("GD_Itempools.WeaponPools.Pool_Weapons_All_05_VeryRare_Alien",
              _POOL_CLASS, "weapon", "purple", "base", "Armi E-tech"),
    LootEntry("GD_Aster_ItemPools.WeaponPools.Pool_Weapons_04_Gemstone",
              _POOL_CLASS, "weapon", "purple", "dlc", "Armi con gemme"),
)


def _group(kind, tier, source, items):
    balance_class = {"weapon": "WeaponBalanceDefinition",
                     "classmod": "ClassModBalanceDefinition"}.get(kind, "InventoryBalanceDefinition")
    return tuple(LootEntry(path, balance_class, kind, tier, source, name) for name, path in items)


# Each record identifies a permanent piece of gear. No borrowed mission gun,
# currency, vehicle customization, story token, blueprint or consumable.
SPECIALS = (
    *_group("weapon", "blue", "base", (
        ("Gwen's Head", "GD_Weap_Pistol.A_Weapons_Unique.Pistol_Dahl_3_GwensHead"),
        ("Hail", "GD_Weap_AssaultRifle.A_Weapons_Unique.AR_Vladof_3_Hail"),
        ("Heart Breaker", "GD_Weap_Shotgun.A_Weapons_Unique.SG_Hyperion_3_HeartBreaker"),
        ("Lady Fist", "GD_Weap_Pistol.A_Weapons_Unique.Pistol_Hyperion_3_LadyFist"),
        ("Lascaux", "GD_Weap_SMG.A_Weapons_Unique.SMG_Dahl_3_Lascaux"),
        ("Rubi", "GD_Weap_Pistol.A_Weapons_Unique.Pistol_Maliwan_3_Rubi"),
        ("Teapot", "GD_Weap_Pistol.A_Weapons_Unique.Pistol_Dahl_3_Teapot"),
        ("Tidal Wave", "GD_Weap_Shotgun.A_Weapons_Unique.SG_Jakobs_3_TidalWave"),
        ("Trespasser", "GD_Weap_SniperRifles.A_Weapons_Unique.Sniper_Jakobs_3_Tresspasser"),
    )),
    *_group("weapon", "blue", "boss", (
        ("Blockhead", "GD_Weap_Shotgun.A_Weapons_Unique.SG_Tediore_3_Blockhead"),
        ("Bone Shredder", "GD_Weap_SMG.A_Weapons_Unique.SMG_Bandit_3_BoneShredder"),
        ("Commerce", "GD_Weap_SMG.A_Weapons_Unique.SMG_Hyperion_3_Commerce"),
        ("Fremington's Edge", "GD_Weap_SniperRifles.A_Weapons_Unique.Sniper_Hyperion_3_FremingtonsEdge"),
        ("Hive", "GD_Weap_Launchers.A_Weapons_Unique.RL_Maliwan_3_TheHive"),
        ("Judge", "GD_Weap_Pistol.A_Weapons_Unique.Pistol_Jakobs_3_Judge"),
        ("Teeth of Terramorphous", "GD_Weap_Shotgun.A_Weapons_Unique.SG_Bandit_3_Teeth"),
        ("Tinderbox", "GD_Weap_Pistol.A_Weapons_Unique.Pistol_Bandit_3_Tenderbox"),
    )),
    *_group("weapon", "blue", "dlc", (
        ("12 Pounder", "GD_Orchid_BossWeapons.Launcher.RL_Torgue_3_12Pounder"),
        ("Boom Puppy", "GD_Iris_Weapons.AssaultRifles.AR_Torgue_3_BoomPuppy"),
        ("CHOPPER", "GD_Sage_Weapons.AssaultRifle.AR_Bandit_3_Chopper"),
        ("Crit", "GD_Aster_Weapons.SMGs.SMG_Maliwan_3_Crit"),
        ("Damned Cowboy", "GD_Sage_Weapons.AssaultRifle.AR_Jakobs_3_DamnedCowboy"),
        ("Elephant Gun", "GD_Sage_Weapons.SniperRifles.Sniper_Jakobs_3_ElephantGun"),
        ("Greed", "GD_Orchid_BossWeapons.Pistol.Pistol_Jakobs_ScarletsGreed"),
        ("Hydra", "GD_Sage_Weapons.Shotgun.SG_Jakobs_3_Hydra"),
        ("Jolly Roger", "GD_Orchid_BossWeapons.Shotgun.SG_Bandit_3_JollyRoger"),
        ("Kitten", "GD_Iris_Weapons.AssaultRifles.AR_Vladof_3_Kitten"),
        ("Little Evie", "GD_Orchid_BossWeapons.Pistol.Pistol_Maliwan_3_LittleEvie"),
        ("Orc", "GD_Aster_Weapons.SMGs.SMG_Bandit_3_Orc"),
        ("Orphan Maker", "GD_Orchid_BossWeapons.Shotgun.SG_Jakobs_3_OrphanMaker"),
        ("Pimpernel", "GD_Orchid_BossWeapons.SniperRifles.Sniper_Maliwan_3_Pimpernel"),
        ("Pocket Rocket", "GD_Iris_Weapons.Pistols.Pistol_Torgue_3_PocketRocket"),
        ("Rapier", "GD_Orchid_BossWeapons.AssaultRifle.AR_Vladof_3_Rapier"),
        ("Rex", "GD_Sage_Weapons.Pistols.Pistol_Jakobs_3_Rex"),
        ("Sand Hawk", "GD_Orchid_BossWeapons.SMG.SMG_Dahl_3_SandHawk"),
        ("Slow Hand", "GD_Iris_Weapons.Shotguns.SG_Hyperion_3_SlowHand"),
        ("Stinkpot", "GD_Orchid_BossWeapons.AssaultRifle.AR_Jakobs_3_Stinkpot"),
        ("SWORDSPLOSION!!!", "GD_Aster_Weapons.Shotguns.SG_Torgue_3_SwordSplosion"),
        ("Twister", "GD_Sage_Weapons.Shotgun.SG_Jakobs_3_Twister"),
        ("Yellow Jacket", "GD_Sage_Weapons.SMG.SMG_Hyperion_3_YellowJacket"),
    )),
    *_group("shield", "blue", "base", (
        ("1340 Shield", "GD_ItemGrades.Shields.ItemGrade_Gear_Shield_Absorption_1340"),
        ("Aequitas", "GD_ItemGrades.Shields.ItemGrade_Gear_Shield_Absorption_Equitas"),
        ("Love Thumper", "GD_ItemGrades.Shields.ItemGrade_Gear_Shield_Roid_04_LoveThumper"),
        ("Order", "GD_ItemGrades.Shields.ItemGrade_Gear_Shield_Roid_Order"),
    )),
    *_group("shield", "blue", "dlc", (
        ("Manly Man Shield", "GD_Orchid_Shields.A_Item_Custom.S_BladeShield"),
        ("The Rough Rider", "GD_Sage_Shields.A_Item_Custom.S_BucklerShield"),
    )),
    *_group("grenade", "blue", "base", (
        ("Fuster Cluck", "GD_GrenadeMods.A_Item_Custom.GM_FusterCluck"),
        ("Kiss of Death", "GD_GrenadeMods.A_Item_Custom.GM_KissOfDeath"),
    )),
    *_group("grenade", "blue", "dlc", (
        ("Blue Magic Missile", "GD_Aster_GrenadeMods.A_Item.GM_MagicMissile"),
        ("Fireball", "GD_Aster_GrenadeMods.A_Item.GM_Fireball"),
        ("Lightning Bolt", "GD_Aster_GrenadeMods.A_Item.GM_LightningBolt"),
        ("Midnight Star", "GD_Orchid_GrenadeMods.A_Item_Custom.GM_Blade"),
    )),
    *_group("relic", "blue", "base", (
        ("Deputy's Badge", "GD_Artifacts.A_Item_Unique.A_Deputy"),
        ("Moxxi's Endowment", "GD_Artifacts.A_Item_Unique.A_Endowment"),
        ("The Afterburner", "GD_Artifacts.A_Item_Unique.A_Afterburner"),
    )),
    *_group("relic", "blue", "boss", (
        ("Sheriff's Badge", "GD_Artifacts.A_Item_Unique.A_Sheriff"),
    )),
    *_group("relic", "blue", "dlc", (
        ("Captain Blade's Otto Idol", "GD_Orchid_Artifacts.A_Item_Unique.A_Blade"),
    )),
    *_group("grenade", "purple", "dlc", (
        ("Purple Magic Missile", "GD_Aster_GrenadeMods.A_Item.GM_MagicMissileRare"),
    )),
    *_group("weapon", "legendary", "boss", (
        ("Baby Maker", "GD_Weap_SMG.A_Weapons_Legendary.SMG_Tediore_5_BabyMaker"),
        ("Badaboom", "GD_Weap_Launchers.A_Weapons_Legendary.RL_Bandit_5_BadaBoom"),
        ("Bitch", "GD_Weap_SMG.A_Weapons_Legendary.SMG_Hyperion_5_Bitch"),
        ("Bunny", "GD_Weap_Launchers.A_Weapons_Legendary.RL_Tediore_5_Bunny"),
        ("Conference Call", "GD_Weap_Shotgun.A_Weapons_Legendary.SG_Hyperion_5_ConferenceCall"),
        ("Deliverance", "GD_Weap_Shotgun.A_Weapons_Legendary.SG_Tediore_5_Deliverance"),
        ("Emperor", "GD_Weap_SMG.A_Weapons_Legendary.SMG_Dahl_5_Emperor"),
        ("Flakker", "GD_Weap_Shotgun.A_Weapons_Legendary.SG_Torgue_5_Flakker"),
        ("Gub", "GD_Weap_Pistol.A_Weapons_Legendary.Pistol_Bandit_5_Gub"),
        ("Gunerang", "GD_Weap_Pistol.A_Weapons_Legendary.Pistol_Tediore_5_Gunerang"),
        ("Hammer Buster", "GD_Weap_AssaultRifle.A_Weapons_Legendary.AR_Jakobs_5_HammerBuster"),
        ("Hellfire", "GD_Weap_SMG.A_Weapons_Legendary.SMG_Maliwan_5_HellFire"),
        ("Hornet", "GD_Weap_Pistol.A_Weapons_Legendary.Pistol_Dahl_5_Hornet"),
        ("Infinity", "GD_Weap_Pistol.A_Weapons_Legendary.Pistol_Vladof_5_Infinity"),
        ("Invader", "GD_Weap_SniperRifles.A_Weapons_Legendary.Sniper_Hyperion_5_Invader"),
        ("KerBlaster", "GD_Weap_AssaultRifle.A_Weapons_Legendary.AR_Torgue_5_KerBlaster"),
        ("Logan's Gun", "GD_Weap_Pistol.A_Weapons_Legendary.Pistol_Hyperion_5_LogansGun"),
        ("Longbow", "GD_Weap_SniperRifles.A_Weapons_Unique.Sniper_Hyperion_3_Longbow"),
        ("Lyudmila", "GD_Weap_SniperRifles.A_Weapons_Legendary.Sniper_Vladof_5_Lyudmila"),
        ("Madhous!", "GD_Weap_AssaultRifle.A_Weapons_Legendary.AR_Bandit_5_Madhouse"),
        ("Maggie", "GD_Weap_Pistol.A_Weapons_Legendary.Pistol_Jakobs_5_Maggie"),
        ("Mongol", "GD_Weap_Launchers.A_Weapons_Legendary.RL_Vladof_5_Mongol"),
        ("Norfleet", "GD_Weap_Launchers.A_Weapons_Unique.RL_Maliwan_Alien_Norfleet"),
        ("Nukem", "GD_Weap_Launchers.A_Weapons_Legendary.RL_Torgue_5_Nukem"),
        ("Pitchfork", "GD_Weap_SniperRifles.A_Weapons_Legendary.Sniper_Dahl_5_Pitchfork"),
        ("Pyrophobia", "GD_Weap_Launchers.A_Weapons_Legendary.RL_Maliwan_5_Pyrophobia"),
        ("Shredifier", "GD_Weap_AssaultRifle.A_Weapons_Legendary.AR_Vladof_5_Sherdifier"),
        ("Skullmasher", "GD_Weap_SniperRifles.A_Weapons_Legendary.Sniper_Jakobs_5_Skullmasher"),
        ("Slagga", "GD_Weap_SMG.A_Weapons_Legendary.SMG_Bandit_5_Slagga"),
        ("Sledge's Shotgun", "GD_Weap_Shotgun.A_Weapons_Legendary.SG_Bandit_5_SledgesShotgun"),
        ("Striker", "GD_Weap_Shotgun.A_Weapons_Legendary.SG_Jakobs_5_Striker"),
        ("Thunderball Fists", "GD_Weap_Pistol.A_Weapons_Legendary.Pistol_Maliwan_5_ThunderballFists"),
        ("Unkempt Harold", "GD_Weap_Pistol.A_Weapons_Legendary.Pistol_Torgue_5_Calla"),
        ("Veruc", "GD_Weap_AssaultRifle.A_Weapons_Legendary.AR_Dahl_5_Veruc"),
        ("Volcano", "GD_Weap_SniperRifles.A_Weapons_Legendary.Sniper_Maliwan_5_Volcano"),
    )),
    *_group("weapon", "legendary", "dlc", (
        ("Amigo Sincero", "GD_Anemone_Weapons.A_Weapons_Unique.Sniper_Jakobs_3_Morde_Lt"),
        ("Hector's Paradise", "GD_Anemone_Weapons.A_Weapons_Legendary.Pistol_Dahl_5_Hector_Hornet"),
        ("M2828 Thumpson", "GD_Anemone_Weapons.AssaultRifle.Brothers.AR_Jakobs_5_Brothers"),
        ("Ogre", "GD_Aster_Weapons.AssaultRifles.AR_Bandit_3_Ogre"),
        ("Overcompensator", "GD_Anemone_Weapons.Shotgun.Overcompensator.SG_Hyperion_6_Overcompensator"),
    )),
    *_group("shield", "legendary", "boss", (
        ("Black Hole", "GD_ItemGrades.Shields.ItemGrade_Gear_Shield_Nova_Singularity"),
        ("Fabled Tortoise", "GD_ItemGrades.Shields.ItemGrade_Gear_Shield_Juggernaut_05_Legendary"),
        ("Hide of Terramorphous", "GD_ItemGrades.Shields.ItemGrade_Gear_Shield_Roid_ThresherRaid"),
        ("Impaler", "GD_ItemGrades.Shields.ItemGrade_Gear_Shield_Spike_Acid_05_Legendary"),
        ("Neogenator", "GD_ItemGrades.Shields.ItemGrade_Gear_Shield_Chimera_05_Legendary"),
        ("The Bee", "GD_ItemGrades.Shields.ItemGrade_Gear_Shield_Impact_05_Legendary"),
        ("The Cradle", "GD_ItemGrades.Shields.ItemGrade_Gear_Shield_Standard_05_Legendary"),
        ("The Sham", "GD_ItemGrades.Shields.ItemGrade_Gear_Shield_Absorption_05_LegendaryNormal"),
        ("The Transformer", "GD_ItemGrades.Shields.ItemGrade_Gear_Shield_Absorption_05_LegendaryShock"),
        ("Whisky Tango Foxtrot", "GD_ItemGrades.Shields.ItemGrade_Gear_Shield_Booster_05_Legendary"),
    )),
    *_group("shield", "legendary", "base", (
        ("Flame of the Firehawk", "GD_ItemGrades.Shields.ItemGrade_Gear_Shield_Nova_Phoenix"),
    )),
    *_group("grenade", "legendary", "boss", (
        ("Bonus Package", "GD_GrenadeMods.A_Item_Legendary.GM_BonusPackage"),
        ("Bouncing Bonny", "GD_GrenadeMods.A_Item_Legendary.GM_BouncingBonny"),
        ("Breath of Terramorphous", "GD_GrenadeMods.A_Item_Legendary.GM_FlameSpurt"),
        ("Fastball", "GD_GrenadeMods.A_Item_Legendary.GM_Fastball"),
        ("Fire Bee", "GD_GrenadeMods.A_Item_Legendary.GM_FireBee"),
        ("Leech", "GD_GrenadeMods.A_Item_Legendary.GM_Leech"),
        ("Nasty Surprise", "GD_GrenadeMods.A_Item_Legendary.GM_NastySurprise"),
        ("Pandemic", "GD_GrenadeMods.A_Item_Legendary.GM_Pandemic"),
        ("Quasar", "GD_GrenadeMods.A_Item_Legendary.GM_Quasar"),
        ("Rolling Thunder", "GD_GrenadeMods.A_Item_Legendary.GM_RollingThunder"),
        ("Storm Front", "GD_GrenadeMods.A_Item_Legendary.GM_StormFront"),
    )),
    *_group("grenade", "legendary", "dlc", (
        ("Chain Lightning", "GD_Aster_GrenadeMods.A_Item.GM_ChainLightning"),
        ("Fire Storm", "GD_Aster_GrenadeMods.A_Item.GM_FireStorm"),
    )),
    *_group("relic", "legendary", "boss", (
        ("Blood of Terramorphous", "GD_Artifacts.A_Item_Unique.A_Terramorphous"),
    )),
    *_group("weapon", "seraph", "dlc", (
        ("Actualizer", "GD_Orchid_RaidWeapons.SMG.Actualizer.Orchid_Seraph_Actualizer_Balance"),
        ("Ahab", "GD_Orchid_RaidWeapons.RPG.Ahab.Orchid_Seraph_Ahab_Balance"),
        ("Devastator", "GD_Orchid_RaidWeapons.Pistol.Devastator.Orchid_Seraph_Devastator_Balance"),
        ("Florentine", "GD_Aster_RaidWeapons.SMGs.Aster_Seraph_Florentine_Balance"),
        ("Hawk Eye", "GD_Sage_RaidWeapons.sniper.Sage_Seraph_HawkEye_Balance"),
        ("Infection", "GD_Sage_RaidWeapons.Pistol.Sage_Seraph_Infection_Balance"),
        ("Interfacer", "GD_Sage_RaidWeapons.Shotgun.Sage_Seraph_Interfacer_Balance"),
        ("Lead Storm", "GD_Sage_RaidWeapons.AssaultRifle.Sage_Seraph_LeadStorm_Balance"),
        ("Omen", "GD_Aster_RaidWeapons.Shotguns.Aster_Seraph_Omen_Balance"),
        ("Patriot", "GD_Orchid_RaidWeapons.sniper.Patriot.Orchid_Seraph_Patriot_Balance"),
        ("Retcher", "GD_Orchid_RaidWeapons.Shotgun.Spitter.Orchid_Seraph_Spitter_Balance"),
        ("Seeker", "GD_Aster_RaidWeapons.AssaultRifles.Aster_Seraph_Seeker_Balance"),
        ("Seraphim", "GD_Orchid_RaidWeapons.AssaultRifle.Seraphim.Orchid_Seraph_Seraphim_Balance"),
        ("Stinger", "GD_Aster_RaidWeapons.Pistols.Aster_Seraph_Stinger_Balance"),
        ("Tattler", "GD_Orchid_RaidWeapons.SMG.Tattler.Orchid_Seraph_Tattler_Balance"),
    )),
    *_group("shield", "seraph", "dlc", (
        ("Antagonist", "GD_Aster_ItemGrades.Shields.Aster_Seraph_Antagonist_Shield_Balance"),
        ("Big Boom Blaster", "GD_Iris_SeraphItems.BigBoomBlaster.Iris_Seraph_Shield_Booster_Balance"),
        ("Blockade", "GD_Aster_ItemGrades.Shields.Aster_Seraph_Blockade_Shield_Balance"),
        ("Evolution", "GD_Orchid_RaidWeapons.Shield.Anshin.Orchid_Seraph_Anshin_Shield_Balance"),
        ("Hoplite", "GD_Iris_SeraphItems.Hoplite.Iris_Seraph_Shield_Juggernaut_Balance"),
        ("Pun-chee", "GD_Iris_SeraphItems.Pun-chee.Iris_Seraph_Shield_Pun-chee_Balance"),
        ("Sponge", "GD_Iris_SeraphItems.Sponge.Iris_Seraph_Shield_Sponge_Balance"),
    )),
    *_group("grenade", "seraph", "dlc", (
        ("Crossfire", "GD_Iris_SeraphItems.Crossfire.Iris_Seraph_GrenadeMod_Crossfire_Balance"),
        ("Meteor Shower", "GD_Iris_SeraphItems.MeteorShower.Iris_Seraph_GrenadeMod_MeteorShower_Balance"),
        ("O-Negative", "GD_Iris_SeraphItems.ONegative.Iris_Seraph_GrenadeMod_ONegative_Balance"),
    )),
    *_group("relic", "seraph", "dlc", (
        ("Blood of the Seraphs", "GD_Orchid_Artifacts.A_Item_Unique.A_SeraphBloodRelic"),
        ("Breath of the Seraphs", "GD_Sage_Artifacts.A_Item.A_SeraphBreath"),
        ("Might of the Seraphs", "GD_Iris_SeraphItems.Might.Iris_Seraph_Artifact_Might_Balance"),
        ("Shadow of the Seraphs", "GD_Aster_Artifacts.A_Item_Unique.A_SeraphShadow"),
    )),
    *_group("weapon", "pearlescent", "dlc", (
        ("Avenger", "GD_Gladiolus_Weapons.SMG.SMG_Tediore_6_Avenger"),
        ("Bearcat", "GD_Gladiolus_Weapons.AssaultRifle.AR_Dahl_6_Bearcat"),
        ("Bekah", "GD_Lobelia_Weapons.AssaultRifles.AR_Jakobs_6_Bekah"),
        ("Butcher", "GD_Gladiolus_Weapons.Shotgun.SG_Hyperion_6_Butcher"),
        ("Carnage", "GD_Lobelia_Weapons.Shotguns.SG_Torgue_6_Carnage"),
        ("Godfinger", "GD_Lobelia_Weapons.sniper.Sniper_Jakobs_6_Godfinger"),
        ("Sawbar", "GD_Gladiolus_Weapons.AssaultRifle.AR_Bandit_6_Sawbar"),
        ("Stalker", "GD_Gladiolus_Weapons.Pistol.Pistol_Vladof_6_Stalker"),
        ("Storm", "GD_Gladiolus_Weapons.sniper.Sniper_Maliwan_6_Storm"),
        ("Tunguska", "GD_Gladiolus_Weapons.Launchers.RL_Torgue_6_Tunguska"),
        ("Unforgiven", "GD_Gladiolus_Weapons.Pistol.Pistol_Jakobs_6_Unforgiven"),
        ("Wanderlust", "GD_Lobelia_Weapons.Pistol.Pistol_Maliwan_6_Wanderlust"),
    )),
    *_group("weapon", "effervescent", "dlc", (
        ("Hot Mama", "GD_Anemone_Weapons.sniper.Sniper_Jakobs_6_Chaude_Mama"),
        ("Infection Cleaner", "GD_Anemone_Weapons.SMG.SMG_Tediore_6_Infection_Cleaner"),
        ("Nirvana", "GD_Anemone_Weapons.A_Weapons_Legendary.SMG_Maliwan_5_HellFire"),
        ("Peak Opener", "GD_Anemone_Weapons.AssaultRifle.PeakOpener.AR_Torgue_5_PeakOpener"),
        ("Toothpick", "GD_Anemone_Weapons.AssaultRifle.AR_Dahl_6_Toothpick"),
        ("Unicornsplosion", "GD_Anemone_Weapons.Shotguns.SG_Torgue_3_SwordSplosion_Unico"),
        ("World Burn", "GD_Anemone_Weapons.Rocket_Launcher.WorldBurn.RL_Torgue_5_WorldBurn"),
    )),
    *_group("shield", "effervescent", "dlc", (
        ("Easy Mode", "GD_Anemone_ItemPools.Shields.ItemGrade_Gear_Shield_Nova_Singularity_Peak"),
        ("Retainer", "GD_Anemone_Balance_Treasure.Shields.ItemGrade_Gear_Shield_Worming"),
    )),
    *_group("grenade", "effervescent", "dlc", (
        ("Antifection", "GD_Anemone_GrenadeMods.A_Item_Legendary.GM_Antifection"),
    )),
    *_group("relic", "effervescent", "dlc", (
        ("Hard Carry", "GD_Anemone_Relics.A_Item_Unique.A_Deputy"),
        ("Mouthwash", "GD_Anemone_Relics.A_Item_Unique.A_Sheriff"),
    )),
    *_group("classmod", "legendary", "boss", (
        ("Slayer of Terramorphous · Zer0", "GD_ItemGrades.ClassMods.BalDef_ClassMod_Assassin_06_SlayerOfTerramorphous"),
        ("Slayer of Terramorphous · Axton", "GD_ItemGrades.ClassMods.BalDef_ClassMod_Soldier_06_SlayerOfTerramorphous"),
        ("Slayer of Terramorphous · Maya", "GD_ItemGrades.ClassMods.BalDef_ClassMod_Siren_06_SlayerOfTerramorphous"),
        ("Slayer of Terramorphous · Salvador", "GD_ItemGrades.ClassMods.BalDef_ClassMod_Mercenary_06_SlayerOfTerramorphous"),
    )),
    *_group("classmod", "legendary", "dlc", (
        ("Slayer of Terramorphous · Krieg", "GD_Lilac_ClassMods.BalanceDefs.BalDef_ClassMod_Psycho_06_SlayerOfTerramorphous"),
        ("Slayer of Terramorphous · Gaige", "GD_Tulip_ItemGrades.ClassMods.BalDef_ClassMod_Mechromancer_06_SlayerOfTerramorphous"),
    )),
)
