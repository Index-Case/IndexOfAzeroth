<!-- The Index of Azeroth. Copyright 2026 Index Case <indexofazeroth@pm.me>. PolyForm Strict 1.0.0, see LICENSE.md. -->
# Changelog

## 0.1.33-alpha

### Questing
- Open Skipped quests from your speed leveling plan to see why each quest was left out or take it back.

### Training
- The guide no longer asks you to train Mutilate or other abilities you unlock with a talent point.

## 0.1.32-alpha

### Questing
- Speed leveling plans stop at the last full level within 655,000 XP. Earlier skill, talent and riding milestones still count.

## 0.1.31-alpha

### Auction House
- Upgrade cards show the listed price as a percentage of fair price. Hotter flames mean a better deal.
- Reopen the last offer from Latest deals under Auction House in Items and gear.

### Travel
- Boats and zeppelins show a check after a departure you or your group observed. It fades over three hours, then becomes a question mark.
- Corrected the location of Rackmore's Golden Key.

### Performance
- Lower memory use when checking loot and drawing map lights.

## 0.1.30-alpha

### Combat
- Rotation review shows recurring habits across fights. Pick a fight to check individual casts.
- Follow spell priorities for your build and hover over an ability to see the tooltip.

### Dungeons
- All dungeons highlights the best picks for quest XP and gear upgrades.

### Questing
- New routes preview nearby quests and kills that count toward objectives in your quest log.
- Speed leveling takes recent solo fights into account when estimating how many enemies you can handle.

## 0.1.29-alpha

### Questing
- Faster Quest Epic route comparisons.
- Less memory used by background routes when your PC is low on RAM.
- Corrected quest locations in Riverglades, including Fuzzle's cage.
- Review chain openers or all quests in a zone and see which items you would lose before abandoning them.

### Gear and talents
- Shared stat weights in Items and gear and Dungeons, with vertical and horizontal views.
- My Next Upgrades highlights the slot, stat gains and losses, dungeon and price. Select a dungeon or creature to find it.
- Preview talent builds by level, follow a leveling build and see where your current talents differ.

### Combat and PvP
- Compare kill times and damage side by side. Filter fights by enemy type or level.
- PvP win rates with fight counts and a warning when you hover over an enemy who killed you before.
- Faster combat menus and a Back button that remembers your place.

### Using the Index
- Switch windows on one screen and keep working with the last data the game sent.
- Zoom and reset time charts in Combat and the Auction House.
- Collapse all alts at once.
- Better spacing on small screens and new artwork on the guide.

## 0.1.28-alpha

### Speed leveling
- The map now shows quests and travel comparisons while the Index chooses your route.

### Boats and zeppelins
- Boats and zeppelins with known schedules stay visible when you hide their stops in Places.
- Smaller icons when zoomed out and life-size ships up close.
- More accurate arrival and departure estimates, with gradual starts and stops.

## 0.1.27-alpha

### Questing
- New: Speed leveling compares quests and travel from your current position to your target level.
- New: Turn automatic flights on or off beside the guide settings. Hold Shift to choose one flight yourself.
- Changed: More priority for nearby objectives after pickup and quick finishes on quests already in progress.
- Fixed: Guidance switching to another pickup as you reach a hand-in.
- Fixed: Missing turns on the addon map after a reload.

### Travel
- New: See boat and zeppelin countdowns in Places after a crossing. Connected players share the latest times.
- New: Ships and zeppelins on the map and wings under your class arrow during flights.
- Changed: Route comparisons include short waits for your Hearthstone and the risk of meeting much higher level players on PvP realms.
- Fixed: Routes cutting through walls at Gurubashi Arena.
- Fixed: Slow map dragging in rain.

### Gear and auctions
- New: My Next Upgrades highlights auction finds for your character.
- Changed: Faster comparisons when you change your buying budget.
- Fixed: Blank progress displays while the Auction House works out what to buy or sell.

## 0.1.26-alpha

**This release needs the new installer.** The Index can't update itself to this release. Download the new installer to get this release.

This release needs the new group server. Whoever runs your group server updates it from this release's group server download. After this one, small changes no longer need a new group server.

### Playing together
- New: A Ready key for a synced plan. The group panel and the Group drawer show who is ready, and you can say why you aren't: a break, food, repairs or back in five minutes.
- New: You see who accepted a synced plan, who said no and who still needs a /reload.
- New: A member's state shows as an icon with its name on hover: Reloading, Loading screen, Unknown and Not in game join Online, Busy and Away.
- New: Join the plan and Ask again bring a member into a synced plan that is running.
- New: When the player who holds a synced plan leaves, the plan passes to another member by itself.
- Re-plan on a synced plan makes its next version for everyone in it. Nobody is asked again.
- On the Index an ask opens as a dialog in the middle of the page, and news shows for a moment as text over the map.
- In game the ask and the plan being made show in the group panel. Nothing of the group opens in the middle of the screen.

### Gear
- Gear verdicts use stat weights made for Forever, so many specs rank their stats differently now.
- Fixed: Expertise counted four times too high since 1 Dec.

### The Index
- The Index holds far less memory in reserve, about 1.5 GB less for each of its processes.
- An update waits for a running auction scan.
- Fixed: Some mailboxes showed twice on the map.

## 0.1.25-alpha

This release needs the new group server. Whoever runs your group server updates it from this release's group server download.

### Auction House
- New: Prices without any setup. Once anyone on your realm opens the auction house with the Index, every player on that realm gets prices.
- Fixed: A character whose realm the game doesn't name got no prices and shared one auction house with every other such realm.

### Playing together
- Fixed: Two characters with the same first name counted as one member.
- Fixed: A second Yes or No given in game after a /reload was lost.
- Fixed: A step another member handed in showed as still to do.
- Fixed: A plan's new version that didn't reach a member is sent again.
- Fixed: A synced plan stayed frozen after its sync ended. It is your plan again.
- The page shows which side is older when the Index and the group server are on different versions.

### Updates
- The Index never asks you to restart the game after an update. A /reload loads the new add-on, and the Index checks that it did.
- Fixed: The Index could close by itself when it was slow to answer for 20 seconds.

## 0.1.24-alpha

### Planning
- Fixed: Ground beside a city of the other side counted as the city. Steps there got no way on foot. Only the ground near the city's people is closed now.
- Fixed: For a quest you can turn in at several NPCs, the plan no longer sends you to an NPC inside a city of the other side.

## 0.1.23-alpha

### Planning
- Fixed: A step a short ride away could get a trip of flights and zeppelins many times longer than the walk. The plan now has you walk.
- Fixed: A route never comes back to a town it left.

### The Index
- Fixed: A character whose realm the game doesn't name takes the realm's name from the Index's list of realms.
- Fixed: Three places on the page showed the plain cursor in place of the gauntlet.

## 0.1.22-alpha

### Playing together
- New: When a plan for your group is being made, a window in the middle of the screen shows it, with a Reload key. The top of the Index page shows when the plan is ready.
- Fixed: Every member of a synced plan is asked to /reload. Before, nobody was told and no game loaded the plan.
- Fixed: An offer to sync and a synced plan are kept when the Index restarts.

### Updates
- Updates go in while the game is running. The Index restarts by itself, the page reloads by itself and a /reload in game loads the new add-on.
- The Index looks for an update every 10 minutes.
- Fixed: An update asked for a full restart of the game when a /reload was enough.

### Auction House
- New: Once a player has matched a realm's auction house, the Index server tells every other Index on that realm, so a new install there gets prices without a scan.

### The Index
- Closing the Index window ends the Index within 15 seconds, with nothing left running. The tray icon is gone.
- Fixed: A rogue's Poisons and the poisons you have learned no longer show as spells to train.

## 0.1.21-alpha

### Playing together
- New: Group servers. Log in to a group server with your friends in Options under Group server, and the Group key on the top bar lists who is there, where each of them is and their status.
- The group server is a separate download on the release page. It runs on Windows and Linux and needs only Python.
- The player who runs the group server sets one password, and only players with that password can log in. The group server stores nothing, and when you disconnect you are gone from it.
- New: The other members show on the map with their trails in their class colour, their blood, their fights and where they died. You pick which of these show in Options under Group server.
- New: Pins. Double-click the map to drop a pin for your group. A pin's card holds a note and a guide to the pin.
- New: Click a member to inspect their gear, talents, kills, quests, dungeons, professions and PvP.
- Pick Online, Busy or Appear offline, and Away shows while the game has you AFK.
- New: Questing together. A member of your game group can offer the group a plan, and every member who syncs plays the same plan.
- New: A group panel beside the card in game shows each member's step and counts in a synced plan, and your step shows who you are waiting for.

### Auction House
- New: Auction prices without scanning. The Index gets your auction house's prices from the Index server about once an hour, for EU and US. Your scans still count and add to them.
- New: Each update from the Index server shows as a blue line in Scans, among your scans.
- Where the Index can't tell which auction house is yours yet, one full scan settles it.
- A switch in Options turns the Index server's prices off. The Index then works from your scans alone.
- New: A Professions tab ranks what your crafting professions earn at your auction house, with the Crafting tab in it and cooldown crafts listed to cast.
- The chance to sell, the sales per day and the days to sell are worked out again and follow what sells at your house more closely.
- A price that spikes counts at its price before the spike in every value, and its hover text shows why.
- New: With Auctionator installed, the Index passes its prices to Auctionator at every login and /reload. A newer Auctionator scan replaces them.
- Fixed: Your auction record lists each sale and return once and reads the house's cut as 5%.

### Dungeons
- New: Hyjal Summit and The Barrow Deeps are in, with their bosses and the loot known so far.

### Quests and plans
- New: A plan shows when you walk because your flight paths on a continent are unknown. Open a flight master's map there and the plan is made again with flights.
- Fixed: The way on the map starts where you stand when you reach a step's area by a flight or your Hearthstone.
- Fixed: A plan saves your Hearthstone for last where that spares a trip back across the sea.

## 0.1.20-alpha

### Speed leveling
- New: A speed leveling epic, started from the Quests menu. It plans the quests that get you to your level in the least time and leaves the rest out, each with its reason in Later.
- New: A long plan starts within minutes. Its first part is ready to play while the rest is planned in the background.
- New: The plan ends each part with a grind where that is quicker than another quest, and names the camp.
- New: When your quest log is full, the plan names a quest to drop and says what dropping it costs.
- Quests whose mobs are more than 3 levels above you wait until you are close enough, and group quests stay out.

### Quests and plans
- New: Every plan you make is saved. The Quests menu lists them with open and delete.
- New: The Quests drawer shows the game's quest marks, a Ready state and an XP bar on every quest. Each zone starts collapsed with its quests' XP on its header.
- A quest you pick up outside the plan joins the part you are playing, and the rest stays as planned.
- Fixed: A quest in your log that is ready to hand in is no longer left out because its work was in a dungeon.
- Fixed: After a new plan, steps the game had not loaded yet lead from where you stand.

### Items and gear
- New: Stat weights. Drag the stats into your order and both upgrade lists follow it, per character and spec.
- New: My Next Upgrades recommends only what you can use now. Pieces above your level sit apart with a level-up arrow.
- Prices come from your latest auction house scan, and an item it did not see is marked as older.
- New: Item tooltips in game show the auction price.

### Map and navigation
- New: A ring on the map shows your tracking reach, with an outline of the minimap.
- New: Drops and steep climbs on a way are marked, and the Navigation Guide offers a jump where it saves time.
- Ways count how your character moves: your run and ride speed, how fast you swim and the falls you survive.
- Fixed: A way no longer takes a long detour round a single patrolling mob.
- Gathering loops are smoother, and resource names are coloured by your skill.
- Snow falls slower and softer.

### Other
- The Weapon skill section shows your form's combat skill.
- A step says when its NPC shows only to the dead, and when its vendor has limited stock.
- The Index starts faster.

## 0.1.19-alpha

### PvP
- New: The PvP window shows your record and win rate at a glance, with a table of how you do when outnumbered, by level gap, by zone and by time of day.
- New: The fight list shows your level and theirs side by side. Their level is in the level colour, and each level is shaded by whether the kill was honourable.
- New: Battlegrounds only shows battleground fights and their stats alone.
- Damage taken shows as a bar by school, and the class chips show your win rate against each class.

## 0.1.18-alpha

### Quests and zones
- New: Each zone in the zone list shows a bar of the quest XP left for you there, split by quest colour. Hover it for the XP and levels in each colour.
- Quest, zone and mob colours now follow the game's colour rule for your level.
- New: A zone epic asks whether to include a dungeon its quests need. With No, the dungeon stays out and its quests wait in Later.
- A zone epic leaves out a chain of quests in colours you unticked when you would outlevel the quest it leads to.
- A quest's objectives stay together in a plan.
- The reload box says a new plan is ready in one short line. Hover it for the quests it changes.
- Fixed: A quest with several places to visit could lead back to one already done.
- Fixed: Some quests that are not in WoW Forever showed in zones and plans.

### Tooltips
- New: Spell tooltips show their numbers at your level and with your talents.

### Dungeons
- New: Dungeons with no drawn map have a lit map, one for each level. A dungeon in the open world opens on its place.

### Map
- New: Spirit healers in the Overlays menu under Death, with a faint line to yours.
- New: Snow falls in snowy zones.
- New: The map draws simpler while you drag it on a slow PC and looks as before once you stop. Turn it off in Options under Performance.
- Smoother over long sessions.

### Mages
- The Hybrid Frost build now takes Fingers of Frost.
- AoE spots leave out packs with mobs that shoot or throw.

### Fixes
- Fixed: The Stop key in the Professions list sits in line with Start.

## 0.1.17-alpha

### Items
- New: Grind for it on any item finds the best place for you to farm it, from mobs, herbs or ore.
- New: Clicking an item lists everything that drops it. Each row shows where it spawns on the map and can start a grind there.
- New: The item's list is a table you can sort by name, zone, level, chance or spawns. Lock a column to sort within it, such as each zone's likeliest drops first.
- Many more items show where they drop.

### Mages
- New: Mage AoE grinding spots for your level and side, in the Overlays menu under XP grinding, with each spot's mobs, dangers, pull size and whether Arcane or Frost suits it.
- New: A Hybrid Frost talent build for AoE and questing in the talent picker.

### Navigation
- New: Guides take the teleports some NPCs give, such as the way up to Archmage Xylem in Azshara and to the top of the Twin Colossals in Feralas.

### Planning
- A quest tuned well above you leads like any other and shows a warning line. Only a quest the game won't give you yet waits for your level.

### Targeting
- New: Tank's target makes the Target key target your group's tank's target, with a pick of the tank when the group has none marked.

### Fixes
- Fixed: Time to level and XP per hour now come from your recent play.

## 0.1.16-alpha

### Planning
- New: The Index works out the ways for your next plans while you play. A plan for a zone of your level, or after a level-up, can be ready in seconds.
- Faster planning.

### Fixes
- Fixed: The Index could keep running after its window was closed while it finished an update.

### Data
- Quest data brought up to date.

## 0.1.15-alpha

### Dungeons
- New: The nine dungeons WoW Forever added show bosses and loot in the journal.
- New: A dungeon with several levels has a map for each level.
- Dungeons with no drawn map now have a map.
- Quest givers inside a dungeon are placed inside the dungeon.

### Planning
- New: A quest epic plans a run of another dungeon when a quest is done there. The card marks that run with a warning.
- Quests a plan leaves out are listed under Later with the reason.
- Faster planning.
- Fixed: Ways from a cave, a tunnel or an upper floor could start on the ground above or below.

### Gathering
- A gathering loop shows the fights with mobs near the nodes.

### Map
- New: Hide in the Overlays and Places menus clears the map and keeps the ticks.

## 0.1.14-alpha

### Auction House
- Fixed: Some full scans were not counted, so recommendations used an older scan.
- Fixed: Sales between a night scan and a day scan were not counted, so sales figures read low.
- Fixed: Sell recommended a vendor for many items that sell on the auction house.
- Fixed: A scan could keep reading until the auction house closed.
- Fixed: Search on the shopping list finds an item with a random suffix.
- Clearer wording in the Market and the recommendations.

### Planning
- Faster planning.

### Data
- More vendor goods are confirmed for items WoW Forever added.

## 0.1.13-alpha

### Auction House
- New: The Auction House window recommends what to buy and sell from your auction house scans.
- New: Market, Item, Crafting, Your auctions, Inventory and Auction history panels.
- New: Financials shows gold earned and spent by cause, for one character or the account.
- New: Prediction accuracy shows how past price ranges and sale chances held.
- Each random suffix of an item is priced and recommended separately.
- Buy recommendations can go on a shopping list that copies to the game.
- Purchases, posts and cancels change the recommendations at once.
- The Show switch filters the panels to this character or all alts.
- Sell and Inventory show where each item is: Bags, Bank or Mail.
- An incomplete scan says what share of the auctions arrived.

### The guide
- A step waits for a level only where the game requires that level.
- The route line and the arrow work in cities under rock and a floor above or below.
- Crafting epics plan from your bags, and every sale chore can be skipped.

### Planning
- Faster planning.
- Routes can use ways that a quest hand-in opens and flight paths learned earlier in the plan.
- Routes count travel speed and avoid long walks through the other faction's zones.

### Data
- Loot tables and quests for the dungeons WoW Forever added.
- Quests, spawns and vendor prices follow the November hotfixes.
- Next upgrades ranks gear by stat weights for your spec and level.

### Map
- The Undercity shows over the lake above it.
- Smoother map dragging when zoomed far out.

## 0.1.12-alpha

### Damage meter
- New: A damage meter in game opens with /ioa meter, with Fight, History, Compare and Spells tabs.
- New: The live DPS graph can stay on screen and show DPS as each fight goes, beside the last fight.
- The live DPS graph has background opacity, lock and show only in combat options.
- Fights can be picked by single or multi enemy, open world or dungeons, mob level and date.
- A fight against several enemies lists each enemy and the damage you did to each.
- Compare can split fights by a fighting condition, such as a stance, a seal, a weapon enchant or a pet.
- The live DPS graph and the Fight tab work in a group and over chain pulls.
- New: The Combat key on the page opens PvP and the damage meter.
- The page's damage meter shows fights over time by session or by time, with zoom and Normalize.
- The Spells view shows each spell's casts, share of damage and DPS with and without that spell.

### The guide
- New: At a step that waits for a level, Quest instead can lead the quests in your quest log until then.
- The route line and the arrow start where you stand, also indoors or a floor away.
- A training stop no longer leads you out of a city that has your trainer.
- After a flight or hearth outside the plan, the guide leads on from where you arrive.

### Planning
- New: Starting an epic or a Re-plan asks whether to Carry on with the kept plan or Start fresh.
- A zone epic keeps you in the zone and takes steps in another zone together on one trip.
- Each trip to another zone says why on the first step.
- A chain of quests in another zone stays whole on one trip.
- A quest picked up early says that the quest's work comes later.
- Training is taken on a trip that passes the trainer, as one stop.
- Removed: Prefer close in the Quests drawer.

### Quests
- New: The Finished key in the Quests drawer lists every quest you have turned in, searchable by name.
- Quest marks have separate switches for available quests and hand-ins.

### Map
- Zone level ranges are corrected and closer to the mobs found in each zone.
- Thinner quest mark outlines and a faint graph behind each per hour figure in the live panel.

### Player
- Stat weights follow the talents you have, rank by rank.
- New: Stat weights have a levelling set and a level 60 set, with new priorities for paladin, warrior and rogue.
- Next upgrades lists clear upgrades first, then weak, then debatable.
- Next upgrades rows show the drop chance.

### Fixes
- Plans no longer take both quests of a pair where the game lets you pick only one.
- A plan no longer places a quest before you reach the level the quest needs.
- Two objectives of one quest no longer show the same words on the step card.
- Menus on the top bar no longer run past the edge of a narrow window.

## 0.1.11-alpha

### Dungeons
- Every dungeon that opened with the game's launch is open in the Index. Their quests are back in your plans and their loot counts again for Next upgrades and Where to run.
- Raids stay closed until they open, and a closed place with a known day says when it opens.
- Re-plan a running epic to get those quests back.

### Player
- Stat priorities for every spec are up to date, so Next upgrades ranks gear by what your spec looks for.
- Haste and expertise on gear are read and weighed.
- The talent planner has a build for every spec.

### The guide
- Routes use the ways your character has opened, such as a transporter or a teleport from an item.

## 0.1.10-alpha

### The guide
- Safest keeps clear of mobs that would attack you and takes a detour only when it is at most a quarter longer.
- A way that mobs can reach glows red on every planned step.
- A Safest step whose way still passes close to mobs says so on the card.
- A step that waits for a level or a skill leads until you can do it, and a later step leads only when it is close by.
- A far step with no route says so on the card and the page.
- Hearthstone lines show only while that trip is still ahead of you.
- Labels on the compass stack instead of overlapping.

### Map
- The weather where you stand shows on the map over your zone.
- Thousands more herbs, veins, chests and fishing schools on the gathering layers.

### Quests
- More than 200 more quests are planned, and quests with no zone of their own are offered in their giver's zone.
- Items the game no longer offers are gone from vendors, drops, rewards and recipes.

### Player
- Next upgrades ranks rares by how often they are up and weighs each piece by how long you would wear it.

### Fixes
- A far hand-in flies when a flight is quicker than the walk.
- Declutter lists every gray quest.
- An errand placed on your way waits while its step waits.
- A quest item the quest hands you is no longer planned as loot.

## 0.1.9-alpha

### Fixes
- An update no longer downloads the navigation again when it hasn't changed, so updates are much smaller.

## 0.1.8-alpha

### The guide
- Every epic now leads with what to do next as one plain sentence, such as "Pick up Rig Wars from Nogg" or "Speak to Jandia".
- A step that would surprise you says why in one short line: a quest that opens another, a hearth set for the trip back, a quest done inside the dungeon.
- A hearth step draws its trip: where you set it, where you go and where you come back.
- At a dungeon's door the guide says which of its quests are in your log and which are not.
- The next two steps show where they take you.
- Many clarity and readability improvements to the guide in game and on the page.

### PvP
- The new PvP window (B) lists every fight you've had with another player, with your wins and losses, filters and stats. Click a fight to see it in order: every spell from both sides, the damage, the crowd control and the killing blow.
- Hovering a zone on the map shows whether it's safe, contested or open to attack for your faction.

### Quests
- Zone epics let you pick which quest colours to plan, from Trivial to Impossible, all ticked at first.
- A quest taken only to unlock one you picked says which quest it leads to.
- The add-on's Options have a Declutter key that abandons the gray and green quests you tick, zone by zone.
- Quests in the newer zones show the experience they give.
- A timed quest is planned as one run: picked up, done and handed in with nothing in between.
- Quests that start from an item you find are planned.

### Professions
- Profession epics can be closed and reopened as they were, with two running at once and any number kept closed.
- Craft it asks how to plan the item: Cheapest, Fastest or Best of both.
- A crafting epic counts the materials in your bank and adds a step to take them out.
- A crafting epic sells the items you crafted only for skill at a vendor on your way and counts that money.
- Selling an item a later craft needs shows a warning, and buying it back clears the warning.
- Every step of a profession epic shows a progress bar with how many are left.
- Auction house steps go to your own faction's auction house.

### Dungeons
- Each dungeon shows its level range and the level it opens from.
- More dungeon quests show what starts them.

### Player
- Spell and talent tooltips work out the numbers that depend on your stats.

### Map
- Contour lines on the detailed map, with a Contours key.
- At night, light spills out of doorways and windows.
- The way into the Drowned City.

### Fixes
- A turn-in next to where you finish is handed in before a trip to town.
- Zone epics leave out quests far above the zone and quests with nowhere to hand them in.
- A group quest inside an enemy town waits until you reach its level, and a step that waits says why.
- Profession epics no longer send you to a trainer who won't teach you.
- After the Index restarts, your epic's step and way show on the page at once.
- A quest item both factions collect is planned at your own faction's spot.
- Druids fly out of Moonglade instead of walking.
- A profession lesson is planned at the trainer quickest to reach.
- A dungeon's quest epic opens at the level its first quest is offered.
- A PvP fight you died in no longer reads as one you got away from.
- A profession epic beside your quest epic no longer repeats its chores.
- A warning set to Never show stays silent.

## 0.1.7-alpha

### Professions
- Profession epics can run side by side with your quest epic, up to two, one for each profession. Each has its own window in game and its own panel on the page, and your quest epic keeps the beacon.

### Map
- Quest givers and hand-ins can show on the map with the game's quest marks, and a click on a mark guides you there. Turn them on in the Quests drawer.
- The character column can sit on either side of the page.

### Dungeons
- The roll card says whether to roll Need, Greed or make your own call.

### Guides
- Arrow to objective is the default aim.
- Many clarity and readability improvements.

### Fixes
- The dungeon part of an epic can be parked.
- A zone with its canopy turned off no longer shades the ground with trees.
- Mark the best reward no longer picks armour your class can't wear.
- The corpse beacon shows when you die, with no /reload.

## 0.1.6-alpha

### Fixes
- The Index tells you when an update is downloaded and waiting for you to close World of Warcraft.
- A newer update is found while an older one waits, so you always get the newest.

## 0.1.5-alpha

### Fixes
- Caves and buildings show on the map the first time you walk into them.

## 0.1.4-alpha

### Fixes
- Plans and guides follow the ground again everywhere, where they could draw straight lines.

## 0.1.3-alpha

### Fixes
- The Index tells you to close World of Warcraft when its addon is waiting to go into the game.
- The game no longer shows an error loading the Index's addon on its first start.

## 0.1.2-alpha

### Options
- The Options window has new sections for Map, Combat, Guides, Character and Levelling, and the add-on has new options for its card, guidance and nameplates.

### Crafting
- Buy and gather steps count what's in your bags right now.
- A vendor's limited stock is planned as a maybe, with vendors who always stock the item first.
- Gathering spots are picked by the trip there, so a common ore no longer sends you to another continent.
- Recipe and class training prices match what the trainers charge since launch.
- Mark the best reward can pick by sell price.

### Places and NPCs
- The Places menu lists your own class's trainers, with a + to pick another class's, and weapon masters by the weapon skill they teach.
- Clicking an NPC or mob in the NPCs menu moves the map to it.

### Planning
- Grind loops never target rares or mobs that spawn only once.
- My Next Upgrades marks an item from a rare or a single-spawn mob as a one-off kill.
- A quest you can finish where you stand is finished before the plan moves on.

### Fixes
- A new install no longer stops on a download the Index refuses.
- Blood spatters show again in fights.
- Quests with launch changes to their levels and hand-ins are planned correctly.

## 0.1.1-alpha

### Crafting
- The Player menu lists the recipes you could learn that would be an upgrade for you, and guides you to the trainer or vendor who teaches them.
- Level it now levels a profession to the skill you pick, gathering or buying the materials your way, and a craft that needs more skill levels it first.

### Fixes
- A plan waiting for a /reload shows each far step's route instead of a straight line.

## 0.1.0-alpha

**Early days.** This is version 0.1 alpha. The Index works, but it still has rough edges, and updates come often while they're smoothed out.

### Map
- A map of Azeroth with a day and night cycle and a moving sea, with your character on it live as you play.
- Overlays for mob densities and the best places to grind.
- The world's places: inns, flight masters, vendors and trainers.

### Planning
- Quest epics: a plan for the quests of a zone, a dungeon or quests you choose, redone whenever your quest log changes.
- An arrow and a step card in the game for each step of the plan.
- Your road to 60: the spells, talents and training each level unlocks.

### Characters
- The Alts board, with each character's gear and bags as they were at your last logout.
- A log of your play, saved on your PC, to replay on the map.

### Live panel
- Your supplies, gold, bags, gear, weapon skills, levelling pace, travel and time, beside the map.

### Updates
- Small updates install by themselves, and the Index shows what changed.
