# The Index of Azeroth. Copyright 2026 Index Case <indexofazeroth@pm.me>. PolyForm Strict 1.0.0, see LICENSE.md.
import director_rules


def figure(name):
    return director_rules.PLAN[name].value


def trusted():
    return director_rules.COST["ridden"].value


def walk(yards, exposed=0.0, straight=None):
    straight = yards if straight is None else straight
    if straight <= trusted() or yards <= 0:
        return yards
    x = min(1.0, max(0.0, exposed or 0.0))
    return yards + yards * (1.0 - trusted() / straight) * (figure("doubt_safe") * (1.0 - x) + figure("doubt_exposed") * x)


def off(yards):
    return yards * figure("hands_off")


def change(speed):
    return figure("change") * speed


def ride(yards, speed):
    return off(yards) + change(speed)


def link(cost, leg, speed):
    if leg is None or leg.get("kind") == "door":
        return cost, cost
    charge = (leg.get("worth") or 0.0) * speed
    clock = cost - charge
    return clock, ride(clock, speed) + charge


def exposed_share(players, mobs):
    return min(1.0, max(players or 0.0, mobs or 0.0, 0.0))


def realm_pvp(kind):
    return bool(kind) and "PvP" in kind
