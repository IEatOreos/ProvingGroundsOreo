"""(custom, Dec 3) Experimental's own rules (brain/profiles.py EXPERIMENTAL: Noble's base, fixed_experimental), each one
from a traced live match against Noble or Demon (the owner: "trace each match ... implement new code into the
experimental's difficulty's brain"; he wants it to learn "as much survivability as possible").

1. Fall memory (Dec 3, from his Noble vs Demon 1v1 on Asylum, logs/trace_reach_forge_halo_20261203-145022): Noble fell
   into the hard kill volume under Asylum's south edge 4 times in 12 minutes (3 suicides on the scoreboard, 20-12), each
   time walking to the director's Slayer post (59.6, 200.6, 59.3), which sits on the edge over a gap. Experimental keeps
   where it has fallen to its death, per layout, in user/experimental_falls.json (seeded with those four): its routes go
   round each drop point (FALL_HAZARD_R, Terrain.nav hazards: while any other way exists), and no goal of its (a post,
   item, hold, hunt or patrol) lies within FALL_GOAL_R of one, so a post there is swapped for one beside the objective
   (Bot.alt_post). A new fall is learned the moment it happens: a life ended while still dropping at FALL_SPEED u/s or
   more, FALL_DROP u or more below the highest it stood in its last FALL_WINDOW s, with no damage taken on the way down
   (replayed over that match's 38 deaths: Noble's 4 falls and nothing else; a man sniped just after a 2 u step off a
   platform had landed, so he was no longer dropping).

2. An equal's pace (Dec 3, from his Experimental vs Noble 1v1 on Asylum to 200, logs/trace_reach_forge_halo_20261203-
   151059, him in the game on Experimental's team, his kills and deaths left out): Experimental 100 kills, 64 deaths;
   Noble 64 kills (and 10 of his), 101 deaths. Its fight odds (brain/odds.py, Bot.demon_odds_rules) read a Noble at
   REACH_ACC's 0.52 of the pace and itself at 1.0, so two equal bots looked 2 to 1 its way: one or two DMR shots
   down to a man still full it read the fight as won (1.1) and fought on; the odds break-off (under 0.6) never came.
   Replayed over the traced last 15 minutes (both bots, past BREAK_CLOSE_R, the man at its own pace putting the odds
   under 0.6 where 0.52 did not): fought on 10 times, 6 died; backed off 7 times, 2 died. Experimental reads an enemy
   bot of its own calibre (a difficulty with its own pace in odds.OWN_ACC: Demon, Mythic, Noble, Experimental) at
   that pace (enemy_acc); every other man and bot as before. Cover was in reach (regroup_cover, Asylum's terrain) at
   4 of its 8 such moments; 3 of those 4 ended in its death. Also: a full man of its calibre out of its sight is no
   longer chased at full against full (chase_ok, CHASE_ODDS 1.3; even is 1.0), only once he is hurt.

3. Break off closer (Dec 3, from his second Experimental vs Noble 1v1 on Asylum, logs/trace_reach_forge_halo_20261203-
   165740, 40-34, him in it but in no kill): Experimental won at 0-3 u (11-5) and past 9 u (15-10) and lost at 3-9 u
   (14-19; at 6-9 u 4-8, hit first in 7 of those 8 deaths). The odds break-off is skipped with an aware man within
   BREAK_CLOSE_R (8 u, from Halo 4 Demons against people, Nov 9). Over both of the day's Experimental vs Noble games,
   the moments a bot was losing by the odds at an equal's pace: at 4-8 u fighting on died 8 of 10 times, backing off 1
   of 3; under 4 u fighting on died 3 of 3. Experimental fought it out only within 4 u. UNDONE with 4 (the owner's
   choice): in his third game it broke off at 4-8 u 5 times and died 4 (Noble followed it, as the 8 u rule's Halo 4
   replay had said); over the three games backing off there died 5 of 8, fighting on 8 of 11. Bot.BREAK_CLOSE_R again.

4. No spot walks (Dec 3, from his third Experimental vs Noble 1v1 on Asylum, logs/trace_reach_forge_halo_20261203-
   184149, Noble 27-22, him in it but in no kill). Noble's winning-spot rule (Bot.noble_spot, brain/noble.py
   spot_for: with nobody in view and a hunt its top choice, it walks to a cell of the layout's map memory with a line
   onto where he is) walked it into his sight on the move. The first sight of the other bot after 3 s or more unseen,
   right after such a walk (its last 1.5 s), against every other first sight, what came in the next 5 s, over the
   day's three games: Experimental died 50 of 120 (42%) against 17 of 96 (18%), and killed 31% against 30%; Noble died
   38% against 23%. Experimental takes no such spot (spots_off): its hunt, hold or patrol as the rest of its rules
   choose. Noble keeps them.
"""
import json
import os
from collections import deque

from . import odds, profiles
from .core import Vec

STORE_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "user")
FALLS_FILE = "experimental_falls.json"
SAVE = True                         # (tests: False)

FALL_HAZARD_R = 1.4                 # u: a route goes round a drop point by this much
FALL_GOAL_R = 3.0                   # u: no goal this near a drop point or the edge it went off
FALL_Z = 2.0                        # u: ... on about its floor
FALL_DROP = 1.4                     # u below the highest it stood in FALL_WINDOW, at death
FALL_WINDOW = 1.6                   # s: the drop came in the last this of its life
FALL_SPEED = 2.5                    # u/s: still dropping this fast at its last read alive
HIST_S = 3.0                        # s of a life kept to read a fall from
GOAL_KINDS = ("objective", "item", "hold", "hunt", "patrol")
BAN_S = 2.0                         # s a goal ban near a drop holds (renewed every think while it is in the scores)

# (the four of Dec 3: [edge, drop], the floor it walked off and where it was first below it, Forge World's Asylum)
SEED = {"reach_forge_halo/variants/v8e4a8930": [
    [[62.77, 202.18, 60.31], [61.69, 201.75, 58.61]],
    [[64.21, 201.0, 59.95], [63.98, 200.72, 59.08]],
    [[60.08, 199.78, 59.61], [60.19, 199.8, 58.73]],
    [[65.07, 201.31, 60.23], [64.57, 201.28, 59.87]],
]}

_FALLS = None


def _load():
    global _FALLS
    if _FALLS is None:
        try:
            with open(os.path.join(STORE_DIR, FALLS_FILE), encoding="utf-8") as f:
                d = json.load(f)
            _FALLS = d if isinstance(d, dict) else {}
        except (OSError, ValueError):
            _FALLS = {}
        for lay, rows in SEED.items():
            have = _FALLS.setdefault(lay, [])
            for r in rows:
                if r not in have:
                    have.append(r)
    return _FALLS


def _save():
    if not SAVE:
        return False
    path = os.path.join(STORE_DIR, FALLS_FILE)
    try:
        os.makedirs(STORE_DIR, exist_ok=True)
        with open(path + ".tmp", "w", encoding="utf-8") as f:
            json.dump(_FALLS, f, indent=1)
        os.replace(path + ".tmp", path)
        return True
    except OSError:
        return False


def falls(layout):
    """[(edge Vec, drop Vec)] learned on this layout."""
    if not layout:
        return []
    return [(Vec(*e), Vec(*d)) for e, d in _load().get(layout, ())]


def add_fall(layout, edge, drop):
    if not layout:
        return
    rows = _load().setdefault(layout, [])
    row = [[round(edge.x, 2), round(edge.y, 2), round(edge.z, 2)], [round(drop.x, 2), round(drop.y, 2), round(drop.z, 2)]]
    if any(abs(r[1][0] - row[1][0]) < 0.5 and abs(r[1][1] - row[1][1]) < 0.5 and abs(r[1][2] - row[1][2]) < 1.0
           for r in rows):
        return
    rows.append(row)
    _save()


def read_fall(hist, t_end):
    """From a life's last HIST_S s [(t, pos, shield + health)]: (edge, drop) when it ended in a fall, else None."""
    win = [h for h in hist if h[0] >= t_end - FALL_WINDOW]
    if len(hist) < 3 or len(win) < 2:
        return None
    a, b = hist[-2], hist[-1]
    if b[0] - a[0] <= 0.0 or (a[1].z - b[1].z) / (b[0] - a[0]) < FALL_SPEED:
        return None                              # landed, or never left the floor: killed, not fallen
    top = max(h[1].z for h in win)
    if top - b[1].z < FALL_DROP:
        return None
    edge = [h for h in win if h[1].z >= top - 0.8][-1]
    if b[2] < edge[2] - 0.05:                    # hurt on the way down: shot, not a fall
        return None
    drop = next((h for h in win if h[0] > edge[0]), b)
    return edge[1], drop[1]


def watch(bot, me, now):
    """Each think: its life's positions; a life just ended in a fall is learned. Experimental only."""
    if me is None or not profiles.fixed_experimental(bot.p):
        return
    st = bot.__dict__.setdefault("_exp_life", {"hist": deque(), "alive": False})
    hist = st["hist"]
    ended = st["alive"] and (not me.alive or (hist and (now - hist[-1][0] > 1.5 or (me.pos - hist[-1][1]).length() > 6.0)))
    if ended:
        got = read_fall(list(hist), hist[-1][0])
        if got is not None:
            add_fall((bot.map or {}).get("name"), *got)
            bot.note("experimental: fell to death here, kept off it")
        hist.clear()
    st["alive"] = bool(me.alive)
    if not me.alive or me.vehicle not in (None, -1):
        hist.clear()
        return
    hist.append((now, me.pos, me.shield + me.health))
    while hist and now - hist[0][0] > HIST_S:
        hist.popleft()


def fall_hazards(bot, me, now):
    """watch, then the drop points a route of Experimental's goes round: ((x, y, z, r), ...); () for every other bot."""
    if not profiles.fixed_experimental(bot.p):
        return ()
    watch(bot, me, now)
    return tuple((d.x, d.y, d.z, FALL_HAZARD_R) for _, d in falls((bot.map or {}).get("name")))


def near_fall(p, fl):
    return any(((p - q).flat() < FALL_GOAL_R and abs(p.z - q.z) < FALL_Z) for e, d in fl for q in (e, d))


def ban_fall_goals(bot, now, scores):
    """Experimental: every goal of GOAL_KINDS in scores within FALL_GOAL_R of a fall is banned for BAN_S s (goal_ban:
    choose_goal drops it; a post, Bot.alt_post's spot beside the objective), and the cells of alt_post's search near
    one with it, so the post swapped in is not by the edge either."""
    if not profiles.fixed_experimental(bot.p):
        return
    fl = falls((bot.map or {}).get("name"))
    if not fl:
        return
    bans = bot.__dict__.setdefault("goal_ban", {})
    for k in scores:
        if k[0] in GOAL_KINDS and isinstance(k[1], Vec) and near_fall(k[1], fl):
            key = bot._goal_key(k)
            bans[key] = max(bans.get(key, 0.0), now + BAN_S)
    for key in _cells(fl):
        bans[key] = max(bans.get(key, 0.0), now + BAN_S)


_CELLS = {}


def _cells(fl):
    """alt_post's goal keys ("objective", x, y) by these falls (kept: the falls change only when one is learned)."""
    k = tuple((round(d.x, 2), round(d.y, 2), round(d.z, 2)) for _, d in fl)
    if k not in _CELLS:
        out = set()
        for e, d in fl:
            for x in range(int(d.x - FALL_GOAL_R) - 1, int(d.x + FALL_GOAL_R) + 2):
                for y in range(int(d.y - FALL_GOAL_R) - 1, int(d.y + FALL_GOAL_R) + 2):
                    if near_fall(Vec(x, y, d.z), fl):
                        out.add(("objective", x, y))
        _CELLS[k] = tuple(sorted(out))
    return _CELLS[k]


def enemy_acc(bot, prof, acc, game):
    """2. Experimental in Reach: an enemy bot of its own calibre (prof's difficulty in odds.OWN_ACC: Demon, Mythic, Noble,
    Experimental) at the pace that bot reads itself at, not REACH_ACC's share; acc (odds.acc_of's) for every other man,
    bot and game, and for every other bot."""
    if prof is None or game != "reach" or not profiles.fixed_experimental(bot.p):
        return acc
    return odds.OWN_ACC.get(getattr(prof, "label", None) or getattr(prof, "tier", None), acc)


def spots_off(bot):
    """4. Experimental takes none of Noble's winning spots (Bot.noble_spot); every other bot as its rules say."""
    return profiles.fixed_experimental(bot.p)
