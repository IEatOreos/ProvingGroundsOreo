"""(custom, Dec 4) Experimental as a runner: survival on foot, learned from the owner hunting it.

The owner: "I want the bot to only retreat. I want it to learn how to run away, And I will hunt it the entire time in
game. And maybe we can teach it how survivability on foot". His answers: it never shoots; a switch on Experimental (the
fighting Experimental is kept: git tag experimental-checkpoint-2026-12-04, user/experimental_checkpoint_20261204); what
it learns to do best is to live as long as possible.

On while user/experimental_runner.on exists (read at the brain's start: each match), for Experimental only, on foot.
- Never a shot, a grenade or a melee (runner_act); its aim still follows him while he is in view.
- Every goal is a hiding place (runner_scores): with a man known in its last RUN_MEMORY s (seen, a dot, his shot,
  heard), the best of the layout's painted cover spots within RUN_R that he has no line to (Bot.lidar_cover's spots,
  T.cover_spots; hidden from every man known), else Bot.break_point's spot, else straight away from him. A spot is
  scored by how far it is from him, how far to walk, whether the walk goes away from him, and what it learned there
  (pick). Kept while he has no line to it and is no nearer it than RUN_TOO_CLOSE; picked again every RUN_REPICK_SEEN s
  while he sees it. With nobody known it rests at the safest place it learned (or stays where it is), crouched on the
  spot (off the motion tracker).
- Its armor ability (runner_ability): sprint on the way to a spot (Reach's sprint cannot shoot; it does not need to),
  active camo once a man is known near, a hologram sent at the man who sees it.
- What it learns, per layout, in user/experimental_runner.json (RUNNER_FILE; written only while SAVE): every RUN_CELL
  square's seconds alive and deaths there (a place's danger: deaths a minute, with a prior), and every escape: spotted
  after RUN_UNSEEN_S unseen, the spot it fled to, and whether it was alive RUN_ESCAPED_S later. A spot's escapes and
  its square's danger move its score; RUN_EXPLORE of noise keeps it trying others. Each life's length is kept too
  (lives), its measure.
"""
import json
import math
import os

from . import profiles
from .core import Vec

STORE_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "user")
SWITCH_FILE = "experimental_runner.on"
RUNNER_FILE = "experimental_runner.json"
SAVE = True                         # (tests: False)
RUNNER = os.path.exists(os.path.join(STORE_DIR, SWITCH_FILE))   # (read once a brain: a match)

RUN_SCORE = 9.0                     # over every other goal
RUN_MEMORY = 8.0                    # s: a man known this lately is run from
RUN_R = 22.0                        # u: cover spots this near are looked at
RUN_CANDS = 40                      # ... the nearest this many of them
RUN_DZ = 2.5                        # u: ... within this of its floor
RUN_TOO_CLOSE = 6.0                 # u: a spot this near him is no hiding place
RUN_REPICK_SEEN = 0.6               # s: while he sees it, a new pick this often
RUN_REPICK = 2.5                    # s: otherwise
RUN_AT = 1.0                        # u: on its spot
RUN_CELL = 2.0                      # u: the squares it learns
RUN_UNSEEN_S = 2.0                  # s: unseen this long, a sighting is a new escape
RUN_ESCAPED_S = 8.0                 # s: alive this long after, it escaped
RUN_PRIOR_DEATHS, RUN_PRIOR_MIN = 0.5, 1.0     # a square's danger before it knows: 0.5 deaths a minute
RUN_EXPLORE = 0.15                  # noise on a spot's score
RUN_SAVE_S = 30.0                   # s: what it learned is written at least this often (and at each death)
RUN_LIVES = 200                     # lives kept

_STORE = None


def runner_on(bot):
    return RUNNER and profiles.fixed_experimental(bot.p)


# --- what it learned ------------------------------------------------------------------------------------------------
def _load():
    global _STORE
    if _STORE is None:
        try:
            with open(os.path.join(STORE_DIR, RUNNER_FILE), encoding="utf-8") as f:
                d = json.load(f)
            _STORE = d if isinstance(d, dict) else {}
        except (OSError, ValueError):
            _STORE = {}
    return _STORE


def _save():
    if not SAVE or _STORE is None:
        return False
    path = os.path.join(STORE_DIR, RUNNER_FILE)
    try:
        os.makedirs(STORE_DIR, exist_ok=True)
        with open(path + ".tmp", "w", encoding="utf-8") as f:
            json.dump(_STORE, f, indent=1)
        os.replace(path + ".tmp", path)
        return True
    except OSError:
        return False


def _layout(bot):
    lay = (bot.map or {}).get("name") or "?"
    return _load().setdefault(lay, {"cells": {}, "escapes": {}, "lives": []})


def cell_key(p):
    return f"{math.floor(p.x / RUN_CELL)},{math.floor(p.y / RUN_CELL)},{math.floor(p.z / RUN_CELL)}"


def danger(lay, p):
    """Deaths a minute alive in p's square, with the prior."""
    s, d = lay["cells"].get(cell_key(p), (0.0, 0))
    return (d + RUN_PRIOR_DEATHS) / (s / 60.0 + RUN_PRIOR_MIN)


def escape_rate(lay, p):
    """Its escapes to p's square that lived: (ok + 1) / (n + 2)."""
    n, ok = lay["escapes"].get(cell_key(p), (0, 0))
    return (ok + 1.0) / (n + 2.0)


def runner_tick(bot, me, now):
    """Each think: time alive in its square, a death and an escape's end, a life's length."""
    if not runner_on(bot) or me is None:
        return
    st = bot.__dict__.setdefault("_run", {"alive": False, "t": None, "born": None, "pending": None, "saved": now,
                                          "last_seen": -99.0, "spot": None, "spot_t": -99.0, "cell": None})
    lay = _layout(bot)
    if me.alive and me.vehicle in (None, -1):
        if not st["alive"]:
            st["born"] = now
        if st["t"] is not None and 0.0 < now - st["t"] < 1.0:
            c = lay["cells"].setdefault(cell_key(me.pos), [0.0, 0])
            c[0] = round(c[0] + (now - st["t"]), 2)
        st["cell"] = me.pos
        p = st["pending"]
        if p is not None and now - p[1] >= RUN_ESCAPED_S:
            e = lay["escapes"].setdefault(p[0], [0, 0])
            e[0] += 1
            e[1] += 1
            st["pending"] = None
            bot.note("runner: escaped")
    elif st["alive"] and not me.alive:
        if st["cell"] is not None:
            lay["cells"].setdefault(cell_key(st["cell"]), [0.0, 0])[1] += 1
        p = st["pending"]
        if p is not None:
            lay["escapes"].setdefault(p[0], [0, 0])[0] += 1
            st["pending"] = None
        if st["born"] is not None:
            lay["lives"] = (lay["lives"] + [round(now - st["born"], 1)])[-RUN_LIVES:]
        st["born"], st["spot"] = None, None
        _save()
        st["saved"] = now
    st["alive"] = bool(me.alive)
    st["t"] = now
    if now - st["saved"] > RUN_SAVE_S:
        _save()
        st["saved"] = now


# --- where it goes ----------------------------------------------------------------------------------------------
def _threats(bot, now, snap, me):
    out = []
    for k, b in bot.per.beliefs.items():
        if not isinstance(k, int) or now - b.t > RUN_MEMORY:
            continue
        e = snap.player(k)
        if e is None or not e.alive or e.team == me.team:
            continue
        out.append(b.pos)
    return out


def _open_to(T, spot, threats):
    try:
        return any(T.los(q, spot) for q in threats)
    except Exception:
        return True


def pick(bot, now, me, threats, rng=None):
    """The hiding place: (spot, why). threats: where the men known are."""
    T = bot.T()
    lay = _layout(bot)
    rng = rng or getattr(bot, "rng", None)
    cs = getattr(T, "cover_spots", None)
    best, best_s = None, -1e9
    if cs is not None and len(cs):
        import numpy as np
        d = np.hypot(cs[:, 0] - me.pos.x, cs[:, 1] - me.pos.y)
        near = np.nonzero((d < RUN_R) & (np.abs(cs[:, 2] - me.pos.z) < RUN_DZ))[0]
        for k in near[np.argsort(d[near])][:RUN_CANDS]:
            spot = Vec(float(cs[k, 0]), float(cs[k, 1]), float(cs[k, 2]))
            if threats:
                far = min((spot - q).flat() for q in threats)
                if far < RUN_TOO_CLOSE or _open_to(T, spot, threats):
                    continue
                away = 1.0 if all((spot - q).flat() >= (me.pos - q).flat() - 0.5 for q in threats) else 0.0
            else:
                far, away = RUN_R, 1.0
            walk = (spot - me.pos).flat()
            score = (min(far, 25.0) / 25.0 - 0.8 * walk / RUN_R + 0.5 * away + 0.6 * escape_rate(lay, spot)
                     - 0.6 * min(danger(lay, spot), 2.0) / 2.0 + (rng.uniform(0.0, RUN_EXPLORE) if rng else 0.0))
            if score > best_s:
                best, best_s = spot, score
    if best is not None:
        return best, "cover"
    if threats:
        try:
            q = bot.break_point(me, threats, None)
        except Exception:
            q = None
        if q is not None:
            return q, "out of sight"
        c = Vec(sum(p.x for p in threats) / len(threats), sum(p.y for p in threats) / len(threats), me.pos.z)
        away = me.pos - c
        n = away.flat() or 1.0
        return me.pos + Vec(away.x / n * 6.0, away.y / n * 6.0, 0.0), "away"
    return me.pos, "stay"


def runner_scores(bot, now, me, snap, scores, seen):
    """Its goal: a hiding place, over everything (see the module). True when it runs."""
    if not runner_on(bot) or me.vehicle not in (None, -1) or snap.mode == "race":
        return False
    st = bot.__dict__.setdefault("_run", {"alive": True, "t": now, "born": now, "pending": None, "saved": now,
                                          "last_seen": -99.0, "spot": None, "spot_t": -99.0, "cell": me.pos})
    threats = _threats(bot, now, snap, me)
    hit = getattr(bot.per, "attacker_id", None) is not None and now - getattr(bot.per, "attacker_t", -9.0) < 1.5
    spotted = bool(seen) or hit
    T = bot.T()
    spot = st["spot"]
    every = RUN_REPICK_SEEN if spotted else RUN_REPICK
    stale = (spot is None or now - st["spot_t"] > every
             or (threats and (min((spot - q).flat() for q in threats) < RUN_TOO_CLOSE or _open_to(T, spot, threats))))
    if stale:
        spot, why = pick(bot, now, me, threats)
        st["spot"], st["spot_t"] = spot, now
        bot.note(f"runner: {why}, {len(threats)} known")
    if spotted and now - st["last_seen"] >= RUN_UNSEEN_S and st["pending"] is None:
        st["pending"] = (cell_key(spot), now)          # (an escape: where it fled to; it ends in runner_tick)
    if spotted:
        st["last_seen"] = now
    scores.clear()
    scores[("retreat", spot)] = RUN_SCORE
    return True


def runner_act(bot, me, act):
    """Never a shot, a grenade or a melee; crouched on its spot (off the motion tracker)."""
    if not runner_on(bot) or me is None or not me.alive or me.vehicle not in (None, -1):
        return
    act.fire = act.grenade = act.melee = False
    act.zoom = 0
    goal = getattr(bot, "goal", (None, None))
    if goal[0] == "retreat" and isinstance(goal[1], Vec) and (me.pos - goal[1]).flat() < RUN_AT:
        act.crouch = True
        act.equipment = act.ability = act.equipment and me.equipment == "active_camo"
        act.forward, act.strafe = act.forward * 0.3, act.strafe * 0.3


def runner_ability(bot, k, me, x):
    """Its armor ability: (kind, how, point, hold s, why), False (not now), or None (the usual rules)."""
    if not runner_on(bot):
        return None
    goal, arg = bot.goal
    at_spot = goal == "retreat" and isinstance(arg, Vec) and (me.pos - arg).flat() < RUN_AT
    if k == "sprint":
        return (k, "self", None, 4.0, "runner: sprint to cover") if goal == "retreat" and not at_spot else False
    if k == "active_camo":
        known = x.get("push_at") is not None and (x["push_at"] - me.pos).flat() < 20.0
        return (k, "self", None, 10.0, "runner: camo, hiding") if (known or x.get("seen")) else False
    if k == "hologram":
        seen = x.get("seen") or []
        return (k, "aim", seen[0].pos, 0.1, "runner: a hologram at him") if seen else False
    return None
