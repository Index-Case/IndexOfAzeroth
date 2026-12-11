![The Index of Azeroth](IndexOfAzeroth/Index/web/art/landing.webp)

<p><a href="IndexOfAzeroth/Index/shots/epic.webp"><img src="IndexOfAzeroth/Index/shots/epic-small.webp" width="134" alt="A quest epic planned across Tirisfal Glades"></a> <a href="IndexOfAzeroth/Index/shots/night.webp"><img src="IndexOfAzeroth/Index/shots/night-small.webp" width="134" alt="Elwynn Forest and Stormwind at night"></a> <a href="IndexOfAzeroth/Index/shots/places.webp"><img src="IndexOfAzeroth/Index/shots/places-small.webp" width="134" alt="Durotar with its inns and flight masters"></a> <a href="IndexOfAzeroth/Index/shots/road.webp"><img src="IndexOfAzeroth/Index/shots/road-small.webp" width="134" alt="Your road to 60"></a> <a href="IndexOfAzeroth/Index/shots/items.webp"><img src="IndexOfAzeroth/Index/shots/items-small.webp" width="134" alt="Items and gear"></a> <a href="IndexOfAzeroth/Index/shots/alts.webp"><img src="IndexOfAzeroth/Index/shots/alts-small.webp" width="134" alt="Your alts"></a></p>

# The Index of Azeroth

**[Download the latest release](https://github.com/Index-Case/IndexOfAzeroth/releases/latest/download/IndexOfAzeroth.zip)**

**Early days.** This is version 0.1 alpha. The Index works, but it still has rough edges, and updates come often while they're smoothed out.

*Being a complete account of everything, probably.*

The Index of Azeroth is a companion for World of Warcraft: Forever. It runs on your PC beside the game. It shows a map of Azeroth with your character on it and plans your levelling: which quests to take, in what order and where to go next. A small addon shows the same plan in the game.

> *"The problem with having a map is that you look at the map and you think you know where you are. You don't know where you are, you just know where the map is."* (Terry Pratchett, The Wee Free Men)

**What it does**

- Shows a map of Azeroth with a full day-night cycle and a simulated sea. Your character's position and facing update live as you play.
- Plans quests for a zone, a dungeon or a set of quests you choose, and redoes the plan whenever your quest log changes.
- Leads you to each step with an arrow in the game and names the step on a card.
- Keeps a record of your alts, with their gear and bags as they were when you last logged out.
- Saves a complete log of your play on your PC, which you can replay on the map.
- Shows the world's places on the map, with overlays for mob densities and the best places to grind.
- Keeps a live panel beside the map with your supplies, gold and bags, gear, weapon skill, levelling pace, travel and time.
- So much more. "Kitchen sink" should be redefined and show this tool in the wiki.

> *"A human being should be able to change a diaper, plan an invasion, butcher a hog, conn a ship, design a building, write a sonnet, balance accounts, build a wall, set a bone, comfort the dying, take orders, give orders, cooperate, act alone, solve equations, analyze a new problem, pitch manure, program a computer, cook a tasty meal, fight efficiently, die gallantly. Specialization is for insects."* (Robert A. Heinlein, Time Enough for Love)

**What it isn't**

- It isn't a speed-levelling tool.
- It doesn't do anything for you, and it doesn't play the game for you.
- It isn't 3D.
- It doesn't show you anything Blizzard doesn't want you to see, and it's in no way meant to help you cheat. If the developer ever finds that it reveals something the game keeps hidden, that part is removed.

The Index gives you information. It's there to give you an overview and help you keep track of what you're doing, and the one thing it does for you is plan. It never presses a key, never reads the game's memory and never plays the game for you.

The Index goes online for four things and nothing else:

- **Updates.** It checks for a new version and downloads it.
- **Auction prices.** It asks the Index server for the prices of the auction house your realm uses. The first time on a realm it also sends a sample of that auction house's listings, so the server learns which house the realm uses. It sends no character name and nothing about your account. A switch in Options turns this off.
- **A group server, when you log in to one.** The players on that server see your character's name, level, class and guild, where you are, your quest progress, and your gear and talents when they inspect you. The group server stores nothing, and you are gone from it when you disconnect.
- **Video.** If you open the video window, it plays the stream you choose.

**How it works**

The addon draws a thin strip of coloured pixels at the edge of the game window. The Index reads that strip from the screen to find where you are and what's in your quest log. It never reads the game's memory, never touches its files while it runs, and never sends keys or clicks to the game. The same method has been used in public for years, by CraftPresence among others, and we found no reports of anyone banned for a display-only reader like this.

**Getting started**

1. Download `IndexOfAzeroth.zip` from the latest release.
2. Unpack it wherever you like and double-click **Start the Index**.
3. Windows may ask whether you really want to run it, because it comes from the internet and isn't signed. Choose **Run**.

The Index finds your game by itself and uses the game's data. It installs its addon while the game is closed, so the addon appears after you restart the game. Each time it starts, it checks this page on GitHub for a new release, and it takes the liberty of installing small updates by itself.

To remove it, delete its folder and the `IndexOfAzeroth` folder in your game's AddOns folder. The notes it keeps about your characters are set aside first, never deleted.

If you'd like to tip, the Index has a Ko-fi page: [ko-fi.com/indexcase](https://ko-fi.com/indexcase).

> *"A witch ought to be able to do everything. She ought to know how to mend a roof, cure a pig, and read a book."* (Terry Pratchett, Lords and Ladies)

**Credits**

The dangerous-mob notes come from RestedXP, under CC BY-NC-SA 4.0. No other RestedXP data has been used. Some of the quest, vendor and trainer data comes from ForeverDB.net (https://foreverdb.net). World of Warcraft and its art © Blizzard Entertainment, Inc.

The Index of Azeroth. Copyright 2026 Index Case. PolyForm Strict 1.0.0, see LICENSE.md.
