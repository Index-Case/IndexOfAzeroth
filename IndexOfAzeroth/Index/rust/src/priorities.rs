// The Index of Azeroth. Copyright 2026 Index Case <indexofazeroth@pm.me>. PolyForm Strict 1.0.0, see LICENSE.md.
#![forbid(unsafe_code)]
#![deny(
    clippy::unwrap_used,
    clippy::expect_used,
    clippy::panic,
    clippy::indexing_slicing,
    clippy::todo,
    clippy::dbg_macro
)]
use std::collections::BTreeSet;

type Step = (&'static str, &'static str, &'static str, &'static str);
pub(crate) type Flow = (&'static str, Vec<Step>);

struct Guide<'a> {
    known: &'a BTreeSet<String>,
    steps: Vec<Step>,
}

impl Guide<'_> {
    fn add(
        &mut self,
        phase: &'static str,
        role: &'static str,
        spell: &'static str,
        reason: &'static str,
    ) {
        if self.known.contains(spell) {
            self.steps.push((phase, role, spell, reason));
        }
    }
}

pub(crate) fn flows(class: u8, tree: u8, known: &BTreeSet<String>) -> Vec<Flow> {
    ["single", "area", "elite", "dungeon", "pvp"]
        .into_iter()
        .map(|mode| {
            let mut g = Guide {
                known,
                steps: Vec::new(),
            };
            match class {
                1 => warrior(&mut g, tree, mode),
                2 => paladin(&mut g, tree, mode),
                3 => hunter(&mut g, tree, mode),
                4 => rogue(&mut g, tree, mode),
                5 => priest(&mut g, tree, mode),
                7 => shaman(&mut g, tree, mode),
                8 => mage(&mut g, tree, mode),
                9 => warlock(&mut g, tree, mode),
                11 => druid(&mut g, tree, mode),
                _ => {}
            }
            (mode, g.steps)
        })
        .collect()
}

fn warrior(g: &mut Guide<'_>, tree: u8, mode: &str) {
    let pvp = mode == "pvp";
    let multi = mode == "area";
    let group = matches!(mode, "dungeon" | "elite");
    let long = matches!(mode, "elite" | "dungeon");
    let danger = matches!(mode, "elite" | "dungeon" | "pvp" | "area");
    if tree == 3 {
        g.add("open", "resource", "Bloodrage", "wa.bloodrage");
    }
    g.add("prep", "buff", "Battle Shout", "wa.battle.shout");
    if tree != 3 {
        g.add("open", "move", "Charge", "wa.charge");
    }
    if tree == 3 {
        g.add("shield", "guard", "Shield Block", "wa.shield.block");
    }
    if tree != 3 && !pvp {
        g.add("sustain", "bleed", "Rend", "wa.rend");
    }
    if pvp {
        g.add("sustain", "slow", "Hamstring", "wa.hamstring");
    }
    if tree == 1 && multi {
        g.add("burst", "boost", "Sweeping Strikes", "wa.sweeping.strikes");
    }
    if tree == 3 && multi {
        g.add("pack", "area", "Thunder Clap", "wa.thunder.clap");
    }
    if tree == 3 {
        g.add("build", "threat", "Revenge", "wa.revenge");
        g.add("build", "threat", "Shield Slam", "wa.shield.slam");
        g.add("sustain", "debuff", "Sunder Armor", "wa.sunder.armor");
    }
    if tree != 3 {
        g.add("build", "hit", "Overpower", "wa.overpower");
    }
    if tree == 1 {
        g.add("build", "hit", "Mortal Strike", "wa.mortal.strike");
    }
    if tree == 2 {
        g.add("build", "hit", "Bloodthirst", "wa.bloodthirst");
    }
    if tree != 3 && multi {
        g.add("build", "area", "Whirlwind", "wa.whirlwind");
    }
    if tree == 1 {
        g.add("build", "hit", "Slam", "wa.slam");
    }
    if tree != 3 {
        g.add("spend", "finish", "Execute", "wa.execute");
    }
    if multi {
        g.add("spend", "area", "Cleave", "wa.cleave");
    }
    if !multi {
        g.add("spend", "hit", "Heroic Strike", "wa.heroic.strike");
    }
    if tree == 3 {
        g.add("react", "threat", "Taunt", "wa.taunt");
    }
    if group {
        g.add(
            "react",
            "debuff",
            "Demoralizing Shout",
            "wa.demoralizing.shout",
        );
    }
    if danger {
        g.add("react", "stop", "Shield Bash", "wa.shield.bash");
        g.add("react", "stop", "Pummel", "wa.pummel");
    }
    if pvp {
        g.add("react", "guard", "Disarm", "wa.disarm");
        g.add("react", "move", "Intercept", "wa.intercept");
    }
    if long {
        g.add("react", "guard", "Shield Wall", "wa.shield.wall");
    }
}

fn paladin(g: &mut Guide<'_>, tree: u8, mode: &str) {
    let pvp = mode == "pvp";
    let multi = mode == "area";
    let group = matches!(mode, "dungeon" | "elite");
    let support = matches!(mode, "elite" | "dungeon" | "pvp");
    let danger = matches!(mode, "elite" | "dungeon" | "pvp" | "area");
    let furyseal = tree == 2 && g.known.contains("Seal of Fury");
    if tree == 3 {
        g.add("prep", "buff", "Seal of Command", "pa.seal.of.command");
    }
    if tree == 2 {
        g.add("prep", "threat", "Seal of Fury", "pa.seal.of.fury");
    }
    if !furyseal {
        g.add(
            "prep",
            "buff",
            "Seal of Righteousness",
            "pa.seal.of.righteousness",
        );
    }
    if tree == 2 {
        g.add("shield", "guard", "Holy Shield", "pa.holy.shield");
    }
    if multi {
        g.add("pack", "area", "Consecration", "pa.consecration.multi");
    }
    g.add("open", "hit", "Judgement", "pa.judgement");
    g.add("build", "hit", "Holy Strike", "pa.holy.strike");
    if tree != 1 {
        g.add("build", "hit", "Exorcism", "pa.exorcism");
    }
    if !multi && !pvp {
        g.add(
            "build",
            "area",
            "Consecration",
            "pa.consecration.nomulti.nopvp",
        );
    }
    g.add("spend", "finish", "Hammer of Wrath", "pa.hammer.of.wrath");
    if tree == 1 && support {
        g.add("setup", "buff", "Oath of Light", "pa.oath.of.light");
        g.add("heal", "heal", "Flash of Light", "pa.flash.of.light");
        g.add("heal", "heal", "Holy Light", "pa.holy.light");
    }
    if tree == 1 {
        g.add("react", "heal", "Holy Shock", "pa.holy.shock");
    }
    if danger {
        g.add("react", "stun", "Hammer of Justice", "pa.hammer.of.justice");
    }
    if pvp {
        g.add(
            "react",
            "cleanse",
            "Blessing of Freedom",
            "pa.blessing.of.freedom",
        );
        g.add("react", "guard", "Divine Shield", "pa.divine.shield");
    }
    if group {
        g.add(
            "react",
            "guard",
            "Blessing of Protection",
            "pa.blessing.of.protection",
        );
    }
    if support {
        g.add("react", "cleanse", "Cleanse", "pa.cleanse");
    }
}

fn hunter(g: &mut Guide<'_>, tree: u8, mode: &str) {
    let pvp = mode == "pvp";
    let dungeon = mode == "dungeon";
    let multi = mode == "area";
    let danger = matches!(mode, "elite" | "dungeon" | "pvp" | "area");
    if tree != 3 {
        g.add(
            "prep",
            "buff",
            "Aspect of the Hawk",
            "hu.aspect.of.the.hawk",
        );
    }
    g.add("prep", "debuff", "Hunter's Mark", "hu.hunter.s.mark");
    if tree == 1 {
        g.add("burst", "pet", "Bestial Wrath", "hu.bestial.wrath");
    }
    if tree != 3 {
        g.add("burst", "boost", "Rapid Fire", "hu.rapid.fire");
    }
    if tree == 2 {
        g.add("open", "hit", "Sniper Shot", "hu.sniper.shot");
    }
    g.add("open", "hit", "Aimed Shot", "hu.aimed.shot");
    if pvp {
        g.add("sustain", "resource", "Viper Sting", "hu.viper.sting");
    }
    if !pvp {
        g.add("sustain", "dot", "Serpent Sting", "hu.serpent.sting");
    }
    if multi {
        g.add("pack", "area", "Explosive Trap", "hu.explosive.trap");
        g.add("pack", "area", "Multi-Shot", "hu.multi.shot");
        g.add("pack", "area", "Volley", "hu.volley");
    }
    if tree != 3 {
        g.add("build", "hit", "Arcane Shot", "hu.arcane.shot");
    }
    if tree == 1 {
        g.add("build", "pet", "Summon Hawk", "hu.summon.hawk");
    }
    if tree != 3 {
        g.add("build", "hit", "Auto Shot", "hu.auto.shot");
    }
    if tree == 3 {
        g.add("build", "hit", "Mongoose Bite", "hu.mongoose.bite");
        g.add("build", "hit", "Raptor Strike", "hu.raptor.strike");
        g.add("build", "hit", "Strider Kick", "hu.strider.kick");
    }
    if tree == 3 && !multi {
        g.add("sustain", "dot", "Immolation Trap", "hu.immolation.trap");
    }
    if danger {
        g.add("react", "cc", "Freezing Trap", "hu.freezing.trap");
    }
    if pvp {
        g.add("react", "cc", "Scatter Shot", "hu.scatter.shot");
    }
    g.add("react", "slow", "Concussive Shot", "hu.concussive.shot");
    if pvp {
        g.add("react", "slow", "Wing Clip", "hu.wing.clip");
    }
    if dungeon {
        g.add("react", "threat", "Feign Death", "hu.feign.death");
    }
    if tree == 1 {
        g.add("react", "heal", "Mend Pet", "hu.mend.pet");
    }
}

fn rogue(g: &mut Guide<'_>, tree: u8, mode: &str) {
    let pvp = mode == "pvp";
    let dungeon = mode == "dungeon";
    let multi = mode == "area";
    let group = matches!(mode, "dungeon" | "elite");
    let long = matches!(mode, "elite" | "dungeon");
    let special = (tree == 3 && g.known.contains("Hemorrhage"))
        || (tree == 1 && g.known.contains("Mutilate"));
    if pvp {
        g.add("prep", "poison", "Crippling Poison", "ro.crippling.poison");
        g.add(
            "prep",
            "poison",
            "Mind-numbing Poison",
            "ro.mind.numbing.poison",
        );
    }
    g.add("prep", "hide", "Stealth", "ro.stealth");
    if multi {
        g.add("setup", "cc", "Sap", "ro.sap.multi");
    }
    if pvp {
        g.add("setup", "cc", "Sap", "ro.sap.pvp");
    }
    if tree == 3 {
        g.add("setup", "build", "Premeditation", "ro.premeditation");
    }
    if pvp {
        g.add("open", "stun", "Cheap Shot", "ro.cheap.shot");
    }
    g.add("open", "hit", "Ambush", "ro.ambush");
    g.add("open", "bleed", "Garrote", "ro.garrote");
    if !pvp && multi {
        g.add("burst", "area", "Blade Flurry", "ro.blade.flurry");
    }
    if tree == 2 {
        g.add("burst", "boost", "Adrenaline Rush", "ro.adrenaline.rush");
    }
    if tree == 1 {
        g.add("build", "build", "Mutilate", "ro.mutilate");
    }
    if tree == 3 {
        g.add("build", "build", "Hemorrhage", "ro.hemorrhage");
    }
    g.add("build", "build", "Backstab", "ro.backstab");
    if tree == 2 || !special {
        g.add("build", "build", "Sinister Strike", "ro.sinister.strike");
    }
    if pvp {
        g.add("spend", "stun", "Kidney Shot", "ro.kidney.shot");
    }
    if !pvp {
        g.add("spend", "buff", "Slice and Dice", "ro.slice.and.dice");
    }
    if long {
        g.add("spend", "bleed", "Rupture", "ro.rupture");
    }
    if tree == 3 && long {
        g.add("spend", "finish", "Death Mark", "ro.death.mark");
    }
    g.add("spend", "finish", "Eviscerate", "ro.eviscerate");
    if pvp {
        g.add("react", "stop", "Kick", "ro.kick.pvp");
    }
    if group {
        g.add("react", "stop", "Kick", "ro.kick.group");
    }
    if pvp {
        g.add("react", "cc", "Gouge", "ro.gouge");
        g.add("react", "cc", "Blind", "ro.blind");
        g.add("react", "guard", "Evasion", "ro.evasion.pvp");
        g.add("react", "escape", "Vanish", "ro.vanish");
    }
    if tree == 3 && !pvp {
        g.add(
            "react",
            "build",
            "Ghostly Strike",
            "ro.ghostly.strike.3.nopvp",
        );
    }
    if tree == 3 && pvp {
        g.add(
            "build",
            "build",
            "Ghostly Strike",
            "ro.ghostly.strike.3.pvp",
        );
    }
    g.add("react", "resource", "Shank", "ro.shank");
    if pvp {
        g.add("react", "reset", "Preparation", "ro.preparation");
    }
    if dungeon {
        g.add("react", "threat", "Feint", "ro.feint");
    }
    if !pvp && !dungeon {
        g.add("react", "guard", "Evasion", "ro.evasion.nopvp.nodungeon");
    }
}

fn priest(g: &mut Guide<'_>, tree: u8, mode: &str) {
    let pvp = mode == "pvp";
    let multi = mode == "area";
    let support = matches!(mode, "elite" | "dungeon" | "pvp");
    let danger = matches!(mode, "elite" | "dungeon" | "pvp" | "area");
    if tree == 3 {
        g.add("prep", "buff", "Shadowform", "pr.shadowform");
    }
    if tree != 3 {
        g.add("prep", "buff", "Inner Fire", "pr.inner.fire");
    }
    if tree != 3 && support {
        g.add("setup", "heal", "Prayer of Mending", "pr.prayer.of.mending");
        g.add(
            "setup",
            "guard",
            "Power Word: Shield",
            "pr.power.word.shield.no3.support",
        );
    }
    if tree == 1 && support {
        g.add("heal", "heal", "Penance", "pr.penance");
    }
    if tree == 2 && support {
        g.add("heal", "heal", "Greater Heal", "pr.greater.heal");
    }
    if tree != 3 && support {
        g.add("heal", "heal", "Heal", "pr.heal");
        g.add("heal", "heal", "Flash Heal", "pr.flash.heal");
        g.add("pack", "heal", "Prayer of Healing", "pr.prayer.of.healing");
    }
    if tree != 3 {
        g.add("open", "hit", "Holy Fire", "pr.holy.fire");
    }
    if tree == 3 {
        g.add("open", "hit", "Mind Blast", "pr.mind.blast");
    }
    g.add("sustain", "dot", "Shadow Word: Pain", "pr.shadow.word.pain");
    if tree == 3 {
        g.add("sustain", "dot", "Devouring Plague", "pr.devouring.plague");
    }
    if multi {
        g.add("pack", "area", "Holy Nova", "pr.holy.nova");
    }
    if tree == 3 {
        g.add("build", "hit", "Mind Flay", "pr.mind.flay");
    }
    if tree != 3 {
        g.add("build", "hit", "Smite", "pr.smite");
    }
    if tree == 3 {
        g.add(
            "spend",
            "finish",
            "Shadow Word: Death",
            "pr.shadow.word.death",
        );
    }
    if danger {
        g.add("react", "stop", "Silence", "pr.silence");
    }
    if support {
        g.add("react", "cleanse", "Dispel Magic", "pr.dispel.magic");
    }
    if tree == 3 && pvp {
        g.add(
            "react",
            "guard",
            "Power Word: Shield",
            "pr.power.word.shield.3.pvp",
        );
    }
    if pvp {
        g.add("react", "resource", "Mana Burn", "pr.mana.burn");
    }
    g.add("react", "cc", "Psychic Scream", "pr.psychic.scream");
    g.add("react", "heal", "Lesser Heal", "pr.lesser.heal");
}

fn shaman(g: &mut Guide<'_>, tree: u8, mode: &str) {
    let pvp = mode == "pvp";
    let multi = mode == "area";
    let support = matches!(mode, "elite" | "dungeon" | "pvp");
    let danger = matches!(mode, "elite" | "dungeon" | "pvp" | "area");
    if tree == 2 {
        g.add("prep", "buff", "Windfury Weapon", "sh.windfury.weapon");
    }
    if tree == 3 {
        g.add("prep", "resource", "Water Shield", "sh.water.shield");
    }
    if tree != 3 && !multi {
        g.add("prep", "pet", "Searing Totem", "sh.searing.totem");
    }
    if tree == 3 && support {
        g.add("setup", "hot", "Riptide", "sh.riptide");
        g.add("heal", "heal", "Chain Heal", "sh.chain.heal");
        g.add("heal", "heal", "Healing Wave", "sh.healing.wave.3.support");
        g.add(
            "heal",
            "heal",
            "Lesser Healing Wave",
            "sh.lesser.healing.wave",
        );
    }
    if multi {
        g.add("setup", "area", "Magma Totem", "sh.magma.totem");
        g.add("pack", "area", "Fire Nova", "sh.fire.nova");
        g.add("pack", "area", "Chain Lightning", "sh.chain.lightning");
    }
    if !multi {
        g.add("sustain", "dot", "Flame Shock", "sh.flame.shock");
    }
    if tree == 1 {
        g.add(
            "burst",
            "boost",
            "Lightning Mastery",
            "sh.lightning.mastery",
        );
    }
    if tree == 2 {
        g.add("build", "hit", "Stormstrike", "sh.stormstrike");
        g.add("build", "hit", "Lightning Bolt", "sh.lightning.bolt.2");
    }
    if tree != 2 {
        g.add("build", "hit", "Lightning Bolt", "sh.lightning.bolt.no2");
    }
    if !danger {
        g.add("spend", "hit", "Earth Shock", "sh.earth.shock.nodanger");
    }
    if danger {
        g.add("react", "stop", "Earth Shock", "sh.earth.shock.danger");
    }
    if pvp {
        g.add("react", "slow", "Frost Shock", "sh.frost.shock");
        g.add("react", "guard", "Grounding Totem", "sh.grounding.totem");
        g.add("react", "cleanse", "Purge", "sh.purge");
    }
    if support {
        g.add("react", "cleanse", "Tremor Totem", "sh.tremor.totem");
    }
    if tree == 3 {
        g.add("react", "resource", "Mana Tide Totem", "sh.mana.tide.totem");
    }
    if !support || tree != 3 {
        g.add(
            "react",
            "heal",
            "Healing Wave",
            "sh.healing.wave.nosupport.no3",
        );
    }
}

fn mage(g: &mut Guide<'_>, tree: u8, mode: &str) {
    let pvp = mode == "pvp";
    let dungeon = mode == "dungeon";
    let multi = mode == "area";
    let long = matches!(mode, "elite" | "dungeon");
    let danger = matches!(mode, "elite" | "dungeon" | "pvp" | "area");
    let mainmage = (tree == 3 && g.known.contains("Frostbolt"))
        || (tree == 1 && g.known.contains("Arcane Blast"))
        || tree == 2;
    let firearc = (tree == 1 && g.known.contains("Arcane Blast")) || tree == 2;
    if tree == 3 {
        g.add("prep", "guard", "Ice Barrier", "ma.ice.barrier");
    }
    if pvp {
        g.add("setup", "cc", "Polymorph", "ma.polymorph.pvp");
    }
    if dungeon {
        g.add("setup", "cc", "Polymorph", "ma.polymorph.dungeon");
    }
    if multi {
        g.add("setup", "cc", "Frost Nova", "ma.frost.nova.multi");
        g.add("pack", "area", "Flamestrike", "ma.flamestrike");
        g.add("pack", "area", "Blizzard", "ma.blizzard");
        g.add("pack", "area", "Cone of Cold", "ma.cone.of.cold");
        g.add("pack", "area", "Arcane Explosion", "ma.arcane.explosion");
    }
    if tree == 1 {
        g.add("burst", "boost", "Arcane Power", "ma.arcane.power");
        g.add("build", "build", "Arcane Blast", "ma.arcane.blast");
        g.add("spend", "hit", "Arcane Wrath", "ma.arcane.wrath");
        g.add("spend", "hit", "Arcane Missiles", "ma.arcane.missiles");
    }
    if tree == 2 {
        g.add("sustain", "debuff", "Scorch", "ma.scorch");
        g.add("build", "hit", "Fireball", "ma.fireball.2");
        g.add("spend", "hit", "Pyroblast", "ma.pyroblast");
    }
    if !firearc {
        g.add("build", "slow", "Frostbolt", "ma.frostbolt");
    }
    if tree == 3 {
        g.add("spend", "hit", "Ice Lance", "ma.ice.lance");
    }
    if !mainmage {
        g.add("build", "hit", "Fireball", "ma.fireball.nomainmage");
    }
    g.add("spend", "hit", "Fire Blast", "ma.fire.blast");
    if danger {
        g.add("react", "stop", "Counterspell", "ma.counterspell");
    }
    if !multi {
        g.add("react", "cc", "Frost Nova", "ma.frost.nova.nomulti");
    }
    if pvp {
        g.add("react", "escape", "Blink", "ma.blink");
        g.add("react", "guard", "Ice Block", "ma.ice.block");
    }
    if long {
        g.add("react", "resource", "Evocation", "ma.evocation");
    }
}

fn warlock(g: &mut Guide<'_>, tree: u8, mode: &str) {
    let pvp = mode == "pvp";
    let multi = mode == "area";
    let long = matches!(mode, "elite" | "dungeon");
    if tree == 2 && !pvp {
        g.add("prep", "pet", "Summon Imp", "wl.summon.imp");
    }
    if pvp {
        g.add("prep", "pet", "Summon Felhunter", "wl.summon.felhunter");
        g.add("setup", "curse", "Curse of Tongues", "wl.curse.of.tongues");
    }
    if !pvp {
        g.add(
            "setup",
            "curse",
            "Curse of the Elements",
            "wl.curse.of.the.elements",
        );
    }
    if tree == 1 {
        g.add("burst", "boost", "Amplify Curse", "wl.amplify.curse");
    }
    if long {
        g.add("sustain", "dot", "Bane of Doom", "wl.bane.of.doom");
    }
    g.add("sustain", "dot", "Bane of Agony", "wl.bane.of.agony");
    g.add("maintain", "dot", "Corruption", "wl.corruption");
    if tree == 1 {
        g.add("maintain", "dot", "Siphon Life", "wl.siphon.life");
    }
    if tree != 1 {
        g.add("maintain", "dot", "Immolate", "wl.immolate");
    }
    if multi {
        g.add("pack", "area", "Rain of Fire", "wl.rain.of.fire");
        g.add("pack", "area", "Hellfire", "wl.hellfire");
    }
    if tree == 3 {
        g.add("build", "hit", "Conflagrate", "wl.conflagrate");
        g.add("build", "hit", "Incinerate", "wl.incinerate");
    }
    if tree == 2 {
        g.add("build", "hit", "Searing Pain", "wl.searing.pain");
    }
    g.add("build", "hit", "Shadow Bolt", "wl.shadow.bolt");
    if tree == 2 {
        g.add("spend", "hit", "Soul Fire", "wl.soul.fire");
    }
    if tree == 3 {
        g.add("spend", "finish", "Shadowburn", "wl.shadowburn");
    }
    if !pvp {
        g.add("spend", "resource", "Drain Soul", "wl.drain.soul");
    }
    if pvp {
        g.add("react", "cc", "Death Coil", "wl.death.coil");
    }
    g.add("react", "cc", "Fear", "wl.fear");
    g.add("react", "heal", "Drain Life", "wl.drain.life");
    g.add("react", "resource", "Life Tap", "wl.life.tap");
}

fn druid(g: &mut Guide<'_>, tree: u8, mode: &str) {
    let pvp = mode == "pvp";
    let multi = mode == "area";
    let support = matches!(mode, "elite" | "dungeon" | "pvp");
    let danger = matches!(mode, "elite" | "dungeon" | "pvp" | "area");
    let dire = g.known.contains("Dire Bear Form");
    if tree == 1 {
        g.add("prep", "buff", "Moonkin Form", "dr.moonkin.form");
    }
    if tree == 2 {
        g.add("prep", "buff", "Cat Form", "dr.cat.form");
    }
    if tree == 2 && !dire {
        g.add("prep", "guard", "Bear Form", "dr.bear.form");
    }
    if tree == 2 {
        g.add("prep", "guard", "Dire Bear Form", "dr.dire.bear.form");
        g.add(
            "shield",
            "guard",
            "Demoralizing Roar",
            "dr.demoralizing.roar",
        );
    }
    if tree == 2 && multi {
        g.add("shield", "area", "Swipe", "dr.swipe");
    }
    if tree == 2 {
        g.add("shield", "threat", "Maul", "dr.maul");
    }
    if tree == 2 && pvp {
        g.add("open", "stun", "Pounce", "dr.pounce");
    }
    if tree == 2 {
        g.add("sustain", "bleed", "Rake", "dr.rake");
        g.add("build", "build", "Shred", "dr.shred");
        g.add("build", "build", "Claw", "dr.claw");
        g.add("spend", "bleed", "Rip", "dr.rip");
        g.add("spend", "finish", "Ferocious Bite", "dr.ferocious.bite");
    }
    if tree == 3 && support {
        g.add("setup", "hot", "Rejuvenation", "dr.rejuvenation");
        g.add("heal", "heal", "Swiftmend", "dr.swiftmend");
        g.add("heal", "heal", "Healing Touch", "dr.healing.touch");
        g.add("heal", "hot", "Regrowth", "dr.regrowth");
    }
    if tree != 2 {
        g.add("sustain", "dot", "Moonfire", "dr.moonfire");
    }
    if tree == 1 {
        g.add("sustain", "dot", "Insect Swarm", "dr.insect.swarm");
    }
    if tree != 2 && multi {
        g.add("pack", "area", "Hurricane", "dr.hurricane");
    }
    if tree == 1 {
        g.add("build", "hit", "Starfire", "dr.starfire");
    }
    if tree != 2 {
        g.add("build", "hit", "Wrath", "dr.wrath");
    }
    if tree == 2 {
        g.add("react", "threat", "Growl", "dr.growl");
    }
    if tree == 2 && danger {
        g.add("react", "stun", "Bash", "dr.bash");
    }
    if pvp {
        g.add("react", "escape", "Travel Form", "dr.travel.form");
    }
    g.add("react", "cc", "Entangling Roots", "dr.entangling.roots");
    if support {
        g.add("react", "cleanse", "Remove Curse", "dr.remove.curse");
    }
    if tree == 3 {
        g.add("react", "resource", "Innervate", "dr.innervate");
    }
}
