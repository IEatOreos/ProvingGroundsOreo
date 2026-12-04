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

5. Let him come; cover right after a hit (Dec 3, from his fourth Experimental vs Noble 1v1 on Asylum,
   logs/trace_reach_forge_halo_20261203-190546, Experimental 28-27, him in it but in no kill). With the spot walks
   gone it walked at Noble's tracker dot instead (Bot.decide's dot check, 2.7 + 0.5 x aware): its hunt was the dot
   about 3,300 of the match's think ticks, him at full shield nearly always. The first sight of the other bot after
   3 s or more unseen, by its goal just before, over the day's four games: off a hunt it died 47% and killed 35%
   (51), holding 23% and 27% (75); moving or standing at the time made no difference. With its shield full and its top
   choice a hunt on a man known in the last 3 s (out of its sight, not weak, his shield DOT_HURT or more, farther than
   Bot.DEMON_STAND_R), it waits where it stands, watching for him (dot_hold: Bot.peek_timing's wait, PEEK_WAIT_SCORE,
   its side steps), DOT_HOLD_S at most for that man; then the hunt as before. A hurt man is hunted at once, and a hit
   in the last second leaves it to the usual rules.
   The owner: "none of them hid in cover until full health". Health refills on this variant (no bot spent any time at
   a full shield with its health down), so a full shield is the measure (Bot.DEMON_FULL 0.95). Hurt and out of sight,
   Experimental waited to full in 32-42% of those times; seen again before full it died 14 of 23 (walking out, 8: 6;
   found in its cover, 15: 8). It walked out in the first second after a hit, when Bot.demon_recharge leaves it to the
   usual rules (DEMON_RECHARGE_HIT 1 s): the fight's chase of a man gone out of sight, a hunt, its post. Experimental's
   hold starts after DEMON_RECHARGE_ARM out of sight alone (recharge_hit 0).

6. One shot, out (Dec 3, from his Experimental vs Noble 1v1 on Asylum, logs/trace_reach_forge_halo_20261203-201936,
   Noble 14-6, him on Experimental's team in no kill: "theyre still just pushing when weak"). Its shield gone with
   Noble on it, within 25 u: it closed on him 4 times (died 4), stood and traded 6 (died 4), backed away once (died);
   no kill in any of the 11, his shield gone too in 4 of them. Noble the same (3 pushes, 3 deaths). The odds break-off
   never came: cover is taken only when it reaches it before his next round (at one shot about 0.4 s, 1 u), and within
   BREAK_CLOSE_R it fights it out. One shot (its shield at odds.ONE_SHOT or under) with a man on it (in view, or his
   round in the last OUT_HIT s), it walks out of his sight (the layout's nearest painted cover he has no line to,
   Bot.lidar_cover: at all 11 moments there was some, 0.4-2.8 u off; else Bot.break_point's nearest walkable spot 1-6 u
   off, a budgeted search; else away from him), over every other goal, no fight and no hunt, still shooting him on the way (a
   retreat with a man in view fights: Bot.act); kept while he sees it, until OUT_SHIELD or OUT_MAX_S; out of his sight
   Bot.demon_recharge holds it to a full shield (5.). At arm's length (melee_r + OUT_MELEE_PAD) it swings instead.

7. Head first; a near dot straight on (Dec 3, from his 1v1 against it on Asylum, logs/trace_reach_forge_halo_20261203-
   205234, his 11-6: "see what is causing the bot to miss even when im standing still"). With his shield up its
   rounds at his head hit 84% (76), at its chest point 44% (66; 23% of 31 under 6 u over his two 1v1s): the chest is
   0.35 u over his feet, Halo CE's height, his hips on a Reach Spartan; the head his live head bone. Its part flipped
   21-38 times a minute of fighting (every game today, Noble's too), each flip resetting its aim: the head's shot line
   read blocked on the grid where its sight read clear (Terrain EXACT_MODES now has the gun's own line, every bot).
   head_first: the head whenever its line to it is clear (a part gone dry keeps its flip). close_dot_look: a dot
   within NEAR_DOT_R out of sight is watched straight on, not round its corner.

8. Team play as before (Dec 3, from his 4v4 Experimental vs Noble on Asylum, logs/trace_reach_forge_halo_20261203-212359,
   him on Noble's team: its kills 43-38 with Noble's 8 falls following him left out). Experimental died outnumbered in
   75% of its deaths (Noble 57%), traded by a teammate within 4 s in 14% (21%), fought 10% of its thinks (18%). Its
   team play (Bot.team_play: instant trades, third party, one-shot callouts) goes only when it would kill him first
   (Bot.trades: the odds' kill times x TRADE_MARGIN), and with an equal at its own pace (2.) that seldom holds: trades
   9.8 a thousand thinks (Noble 58.6), third party 53.5 (81.9), callouts 7.5 (18.7). Inside team_play (team_reading)
   it reads every man as before 2. (odds.acc_of); its own fights, break-offs and chases keep 2.

9. Team games (Dec 3, from his two 4v4s after 8., logs/trace_reach_forge_halo_20261203-214145, Experimental 50-37, and
   -215039, him in for one of them, 50-40): it won both, died a quarter less often than Noble and took fewer rounds a
   kill (14.0 and 15.9 to 17.9 and 18.5), but traded a quarter as often (24.8 and 15.8 a thousand thinks to 97.9 and
   61.8), fought 9-10% of its thinks (Noble 17-18%) and held on a dot 14% of them in the first: 60-67% of its deaths
   outnumbered (53-58%). dot_hold waits no more while a teammate within TEAM_FIGHT_R fights (mate_fighting). And a fall
   is learned no more with a man it knew of within FALL_ENEMY_R in its last FALL_ENEMY_S s (read_fall): at 424 s of the
   second a Noble's melee as it dropped off the middle platform (67.6, 210.1, 62.4), the man known 3.6 u off falling to
   0.4 u, was learned as a fall; that entry was taken out of user/experimental_falls.json. The three real falls of the
   first game (20261203-145022) had no man within 16 u.

10. Packhunter back (profiles.roll_squad_style; director.pack_groups: an Experimental's leaders are bots only).

11. A true opener (Dec 3, from his three "matchmaking" 4v4s on Asylum with J1BR an Experimental and XxFatalWafflexX a
    Demon, logs/trace_reach_forge_halo_20261203-224023, -224746, -230029: "Waffle is still doing better"). The Demon
    won their duels 13-8, the first hit deciding 7 of 8 in the second. Noble's planned opener miss (Bot.noble_opener_miss,
    NOBLE_OPENER_MISS 0.25 x the swing x his strafe, up to 0.9: the first press after NOBLE_OPENER_GAP s aimed just past
    his edge) came with Noble's base: its openers hit 51% (137) against its later presses' 54% (253); the Demon's 59%
    (150) against 41%, Legendary's 55% against 44%. opener_true: Experimental aims its opener as its other shots.
    Noble keeps the miss.
"""
import contextlib
import json
import os
from collections import deque

from . import odds, profiles
from .core import Vec

STORE_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "user")
FALLS_FILE = "experimental_falls.json"
SAVE = True                         # (tests: False)

DOT_HOLD_S = 4.0                    # s: 5. the longest it waits on one man's dot before hunting him
DOT_FRESH = 3.0                     # s: a man known this lately (a dot, a sighting) is waited on
DOT_NEAR = 3.0                      # u: ... his belief this near its top hunt's point
DOT_HURT = 0.5                      # his shield under this: hurt, hunted at once
DOT_RESET = 10.0                    # s after a wait began, the same man is waited on again
OUT_HIT = 1.0                       # s: 6. his round this lately: he is on it, seen or not
OUT_SHIELD = 0.5                    # 6. its shield back to this: the back-out ends (the usual rules)
OUT_MAX_S = 4.0                     # s: 6. the longest one back-out
OUT_KEEP_S = 1.5                    # s: 6. a spot is kept this long while he has no line to it
OUT_MELEE_PAD = 0.5                 # u: 6. within melee_r + this of him it swings (the fight's own rules)
OUT_AWAY = 4.0                      # u: 6. no spot out of his sight: a walk this far straight away from him
NEAR_DOT_R = 6.0                    # u: 7. a dot this near and out of sight: watched straight on (close_dot_look)
NEAR_DOT_H = 0.6                    # u: ... at his head's height over where it guesses his feet are
FALL_ENEMY_R = 4.0                  # u: a man it knew of this near in its last FALL_ENEMY_S s: no fall learned
FALL_ENEMY_S = 1.0                  # s
TEAM_FIGHT_R = 20.0                 # u: 9. a teammate fighting this near: no dot hold (Bot.THIRD_R's)
TEAM_FIGHT_FRESH = 1.0              # s: 9. ... his fight posted this lately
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
    """From a life's last HIST_S s [(t, pos, shield + health[, an enemy near])]: (edge, drop) when it ended in a fall,
    else None. (Dec 3, his 4v4 20261203-215039 at 424 s: a Noble's melee as it dropped off a platform, no damage read
    on the way down, was learned as a fall and banned the spot: a known enemy within FALL_ENEMY_R in its last
    FALL_ENEMY_S s, no fall.)"""
    win = [h for h in hist if h[0] >= t_end - FALL_WINDOW]
    if len(hist) < 3 or len(win) < 2:
        return None
    if any(len(h) > 3 and h[3] for h in hist if h[0] >= t_end - FALL_ENEMY_S):
        return None                              # (a man on it: killed, not fallen)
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
    hist.append((now, me.pos, me.shield + me.health, enemy_near(bot, me, now)))
    while hist and now - hist[0][0] > HIST_S:
        hist.popleft()


def enemy_near(bot, me, now):
    """A man it knows of (seen, a dot, a hit: under FALL_ENEMY_S s old) within FALL_ENEMY_R of it."""
    per = getattr(bot, "per", None)
    beliefs = getattr(per, "beliefs", None) or {}
    return any(isinstance(k, int) and now - b.t <= FALL_ENEMY_S and (b.pos - me.pos).length() < FALL_ENEMY_R
               for k, b in beliefs.items())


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
    if prof is None or game != "reach" or not profiles.fixed_experimental(bot.p) or bot.__dict__.get("_exp_team"):
        return acc                              # (8.: team play reads him as before)
    return odds.OWN_ACC.get(getattr(prof, "label", None) or getattr(prof, "tier", None), acc)


def spots_off(bot):
    """4. Experimental takes none of Noble's winning spots (Bot.noble_spot); every other bot as its rules say."""
    return profiles.fixed_experimental(bot.p)


def recharge_hit(bot, default):
    """5. Experimental: no wait after a hit before its cover hold (Bot.demon_recharge, DEMON_RECHARGE_HIT); default for
    every other bot."""
    return 0.0 if profiles.fixed_experimental(bot.p) else default


def dot_hold(bot, now, me, snap, scores, seen, full, wait_score, stand_r, team_fights=None):
    """5. Experimental, shield full, nobody in view, its top choice a hunt on a man known in the last DOT_FRESH s: it
    waits where it stands (a retreat to its own spot at wait_score, Bot.PEEK_WAIT_SCORE, with peek_shuffle's side steps
    and its watch on the newest belief), DOT_HOLD_S at most on that man; then the hunt as before. Not for a hurt man
    (his shield under DOT_HURT), a weak one, one within stand_r (Bot.DEMON_STAND_R: stand_ground turns it on him), a
    hit in the last second, a vehicle, carrying, Race or Infection, or outside Reach. (9.) Nor while a teammate within
    TEAM_FIGHT_R fights a man (team_fights: Bot.TEAM_TARGETS of its team, {bot id: (t, the man or None)}, posted under
    TEAM_FIGHT_FRESH s ago): the usual rules, its trade or third party (8.)."""
    if team_fights and profiles.fixed_experimental(bot.p) and mate_fighting(bot, now, me, snap, team_fights):
        return
    st = bot.__dict__.get("_exp_dot")
    if (not profiles.fixed_experimental(bot.p) or getattr(bot, "game", None) != "reach" or seen or not scores
            or me.vehicle not in (None, -1) or me.has_flag or snap.mode in ("race", "infection")
            or getattr(snap, "shieldless", False) or me.shield < full
            or now - getattr(bot.per, "hurt_at", -99.0) < 1.0):
        if seen:
            bot._exp_dot = None
        return
    top = max(scores, key=scores.get)
    if top[0] != "hunt" or not isinstance(top[1], Vec):
        return
    near = [((b.pos - top[1]).length(), k, b) for k, b in bot.per.beliefs.items()
            if isinstance(k, int) and not b.seen and now - b.t < DOT_FRESH]
    if not near or min(near, key=lambda x: x[0])[0] > DOT_NEAR:
        return
    _, k, b = min(near, key=lambda x: x[0])
    e = snap.player(k)
    if (e is None or not e.alive or e.team == me.team or bot.weak(e) or e.shield < DOT_HURT
            or (me.pos - b.pos).length() < stand_r):
        return
    if st is None or st[0] != k or now - st[1] > DOT_RESET:
        st = bot._exp_dot = (k, now)
    if now - st[1] >= DOT_HOLD_S:
        return                                  # (waited: he is not coming, the hunt as before)
    for key in [x for x in scores if x[0] == "hunt" and isinstance(x[1], Vec) and (x[1] - b.pos).length() <= DOT_NEAR + 2.0]:
        del scores[key]
    scores[("retreat", me.pos)] = max(scores.get(("retreat", me.pos), 0.0), wait_score)
    bot.peek_wait = (k, now)                    # (peek_shuffle: side steps on this spot, out of his sight)
    bot.peek_spots = [(t, p) for t, p in getattr(bot, "peek_spots", ()) if now - t < 3.0][-8:] + [(now, me.pos)]
    bot.note(f"experimental: #{k} known near, holding for him ({now - st[1]:.1f} s)")


def one_shot_out(bot, now, me, snap, scores, seen, one_shot, melee_r, floor_score):
    """6. Experimental one shot with a man on it: out of his sight (see the module's 6.). True when it backs out."""
    st = bot.__dict__.get("_exp_out")
    if (not profiles.fixed_experimental(bot.p) or me.vehicle not in (None, -1) or me.has_flag
            or getattr(snap, "shieldless", False) or snap.mode in ("race", "infection")):
        bot._exp_out = None
        return False
    hit = getattr(bot.per, "attacker_id", None)
    hit_on = hit is not None and now - getattr(bot.per, "attacker_t", -9.0) < OUT_HIT
    if st is None:
        if me.shield > one_shot or not (seen or hit_on):
            return False
        st = bot._exp_out = {"t": now, "spot": None, "spot_t": -9.0}
    elif me.shield >= OUT_SHIELD or now - st["t"] > OUT_MAX_S or not (seen or hit_on):
        bot._exp_out = None                     # (shield back, too long, or out of his sight: demon_recharge's)
        return False
    men = [k for k in seen if isinstance(k, int)] or ([hit] if hit_on else [])
    pos = [bot.per.beliefs[k].pos for k in men if k in bot.per.beliefs]
    if not pos:
        return False
    if min((me.pos - p).length() for p in pos) <= melee_r + OUT_MELEE_PAD:
        return False                            # (at arm's length: the swing)
    T = bot.T()
    spot = st["spot"]
    if spot is not None and now - st["spot_t"] <= OUT_KEEP_S:
        try:
            if any(T.los(p, spot) for p in pos):
                spot = None
        except Exception:
            spot = None
    else:
        spot = None
    if spot is None:
        try:
            painted = bot.lidar_cover(me, pos, every=True)      # (the layout's painted cover: no route search)
        except Exception:
            painted = []
        spot = min(painted, key=lambda c: (c - me.pos).flat()) if painted else None
        if spot is None:
            try:
                spot = bot.break_point(me, pos, None)           # (a budgeted search: None when it is spent)
            except Exception:
                spot = None
        if spot is None:
            c = Vec(sum(p.x for p in pos) / len(pos), sum(p.y for p in pos) / len(pos), me.pos.z)
            away = me.pos - c
            n = away.flat() or 1.0
            spot = me.pos + Vec(away.x / n * OUT_AWAY, away.y / n * OUT_AWAY, 0.0)
        st["spot"], st["spot_t"] = spot, now
    for k in [k for k in scores if k[0] in ("fight", "hunt")]:
        del scores[k]
    top = max(scores.values(), default=0.0)
    scores[("retreat", spot)] = max(scores.get(("retreat", spot), 0.0), floor_score, top + 0.5)
    bot.recharge_until = max(getattr(bot, "recharge_until", 0.0), now + 5.0)
    bot.note(f"experimental: one shot ({me.shield:.2f}), out of his sight")
    return True


def head_first(bot, now, tid, head, head_clear):
    """7. Experimental, a precision gun's direct fire: the head whenever its line to the head is clear, not Noble's
    learned or tried part (noble.part: its explore). A part gone dry (Bot.dry_part: presses at the head with no hit for
    PART_DRY_S) keeps its PART_FLIP_S on the chest. Every other bot: head as given."""
    if not profiles.fixed_experimental(bot.p) or not head_clear:
        return head
    flip = getattr(bot, "part_flip", None)
    if flip is not None and flip[0] == tid and now < flip[2] and not flip[1]:
        return head
    return True


def close_dot_look(bot, me, how, d, guess):
    """7. Experimental: a radar dot within NEAR_DOT_R that Bot.radar_threat would watch round a corner, down a way or at a
    spot is watched straight on instead: where it guesses he is, at his head's height. (His 1v1, 20261203-205234: "When
    I chased it while it was regenerating It wasnt looking in my direction even though we had just fought and I was on
    radar". In its cover holds with him within 6 u it watched "way" and looked 30 deg or more off him half the time,
    94-134 deg at 3 u; within 30 deg of him in 214 of 262 holds overall.) None: as Bot.radar_threat chose."""
    if not profiles.fixed_experimental(bot.p) or guess is None or how == "open" or d >= NEAR_DOT_R:
        return None
    return Vec(guess.x, guess.y, guess.z + NEAR_DOT_H)


@contextlib.contextmanager
def team_reading(bot):
    """8. While Bot.team_play runs: enemy_acc as before 2. (odds.acc_of) for Experimental; nothing for other bots."""
    was = bot.__dict__.get("_exp_team", False)
    bot._exp_team = True
    try:
        yield
    finally:
        bot._exp_team = was


def mate_fighting(bot, now, me, snap, team_fights):
    """9. A teammate within TEAM_FIGHT_R, alive, who posted a man he fights under TEAM_FIGHT_FRESH s ago."""
    for j, (t, k) in team_fights.items():
        if j == me.id or k is None or not 0.0 <= now - t <= TEAM_FIGHT_FRESH:
            continue
        m = snap.player(j)
        if m is not None and m.alive and m.team == me.team and (m.pos - me.pos).length() <= TEAM_FIGHT_R:
            return True
    return False


def opener_true(bot):
    """11. Experimental: no planned miss on its opener (Bot.noble_opener_miss is not asked); every other bot as it was."""
    return profiles.fixed_experimental(bot.p)
