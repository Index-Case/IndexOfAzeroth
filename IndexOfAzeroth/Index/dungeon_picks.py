# The Index of Azeroth. Copyright 2026 Index Case <indexofazeroth@pm.me>. PolyForm Strict 1.0.0, see LICENSE.md.
import native
import questplan


def overview(hub, plan, drops):
    if not native.available("dungeon_picks") or not plan.class_id or not plan.side:
        return None
    level = plan.level
    runs = []
    for d in hub.dungeons.list:
        if d["kind"] != "dungeon":
            continue
        key = d["key"]
        low, start, end = d["levels"]
        fits = (max(low, start, d.get("openFrom") or 0) <= level <= end
                and not hub.dungeons.open_words(key).get("notOpen"))
        quests = []
        for row in d.get("quests", ()):
            if row["side"] not in ("Both", plan.side) or (
                    row.get("classes") and not row["classes"] & (1 << (plan.class_id - 1))):
                continue
            qid = row["id"]
            q = plan.by_id.get(qid)
            held = qid in plan.log
            done = not held and qid in plan.done
            xp = 0
            if fits and q and not done and not plan.log.get(qid) and (held or (
                    (q.get("req") or 0) <= level and not plan.allowed(q)
                    and questplan.open_now(q, plan.side, plan.race, plan.class_id, plan.done,
                                           plan.log, plan.cap, plan.spells))):
                xp = questplan.quest_xp(q, level, plan.cap)
            quests.append((qid, done, held and not plan.log.get(qid), xp))
        runs.append((key, fits, quests))
    counts, xp, gear = native.wayloop.dungeon_picks(runs, drops)
    return {"xp": xp, "gear": gear, "counts": counts, "char": hub.characters.current}
