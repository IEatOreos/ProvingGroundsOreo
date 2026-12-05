"""(custom, Dec 4) Experimental as a runner: survival on foot, learned from the owner hunting it.

The owner: "I want the bot to only retreat. I want it to learn how to run away, And I will hunt it the entire time in
game. And maybe we can teach it how survivability on foot". His answers: it never shoots; a switch on Experimental (the
fighting Experimental is kept: git tag experimental-checkpoint-2026-12-04, user/experimental_checkpoint_20261204); what
it learns to do best is to live as long as possible. On while user/experimental_runner.on exists (tools/live_bots.py
reads it at each match's start: RUNNER, switch_on), for Experimental only, on foot.

Version 2, from his guide (docs/RUNNER_SURVIVAL_GUIDE.md), after the first build died 3 times in 2.5 minutes ("They have
zero clue how to survive"): it moved 11-31 u a life and crouched 75-90% of it, its spots all 2-4 u off (the 40 cover
spots nearest it, of 1,200+ within 22 u). His answers, and grenades: "Yes, grenades".
- Spotted (in his view, or his round in the last RUN_HIT_S): break his line first ("If I am near a corner I usually just
  corner it"): the nearest hidden spot on the way away from him (mode "break"), kept until he sees it there.
- Line broken: if he pushes ("as soon as I see the dot push me ... I track it while I retreat. Trying to take any path
  where that dot wont be able to have a LOS on me"), on to a far spot, RUN_FAR_MIN-RUN_R u off, hidden from where he is
  and where he is heading (his dot's drift, RUN_LEAD s ahead), by a route he has the least line on (mode "relocate").
  If he does not push ("if he doesnt throw and doesnt push on the radar I stay put until my shields go up"), it stays.
- A far spot is scored for distance from him, a change of floor ("change elevation, drop a floor"), "loads of cover"
  round it, not where he saw it last ("obvious location ... I just seen him step behind that rock"), what it learned
  there, and some noise ("Paths are easy to read" is what he punishes). Candidates: the nearest RUN_NEAR cover spots and
  RUN_SAMPLE more drawn from all within RUN_R, within RUN_DZ of its floor.
- One grenade on the ground between it and him as it breaks his line, at most every RUN_NADE_EVERY s ("throw a gernade
  between me and the pursuer to slow them down while i Run"). Never a shot or a melee.
- Its back to him: looking down ("keep my head aimed down at the ground when my back is to them").
- Armor abilities by his words: sprint and evade the moment it is spotted or moves on ("turning and sprinting as far away
  as possible"), camo in its corner once his line is broken ("picking a corner ... after breaking LOS and waiting it
  out"), a hologram at him while it runs, the jetpack up to a new floor, armor lock only on a grenade by it.
- Crouched only holding still on its spot, or crouch-walking when he is close, has not seen it and cover is thin
  ("I only do that if cover is scarce"). (Reach's crouch press does not reach the game yet: native/reach.cpp writes
  jump and fire only. Standing still is off the motion tracker anyway.)
- What it learns, per layout, in user/experimental_runner.json (RUNNER_FILE; written only while SAVE): every RUN_CELL
  square's seconds alive and deaths (a place's danger: deaths a minute, with a prior), and every escape (spotted after
  RUN_UNSEEN_S unseen: the spot it fled to, and whether it was alive RUN_ESCAPED_S later); a spot's escapes and danger
  move its score. Each life's length is kept (lives), its measure.

Version 3, from the second hunted game (logs/trace_reach_forge_halo_20261204-163129: 10 deaths in under 4 minutes,
lives 6-33 s; the owner: "It never actively ran"):
- In his sight it was "on its spot" 56% of the time, under 1 u off, at 30% of a walk: its hiding test used the grid's
  solid line, which rounds an edge into cover he shot it through. Hidden is now by sight with the pieces' exact faces
  (_open_to, mode "see"); on its spot in his sight the spot has failed: another at once, that one skipped RUN_BAD_S.
- Seen in the last RUN_SEEN_MOVE s it neither slows on its spot nor crouches.
- While seen it keeps its spot until he sees it there (its spot changed 10-33 times a life, picked every 0.6 s).
- Its learning never saw a death (0 deaths, no lives, every escape "lived"): the brain does not think while it is dead.
  A gap of RUN_GAP_S or a jump of RUN_JUMP between ticks is a death now, as the fall memory reads one.

Version 4, from the third hunted game (logs/trace_reach_forge_halo_20261204-170214: 15 deaths in 6 minutes, lives 5-73
s; it moved 75-96% of each life, up from about half): in his sight it ran 1.4-1.9 u/s, under a person's 2.3. A retreat
with a man in view keeps its aim on him (Bot.act: it fights on the way), so it walked backwards or sideways and never
sprinted. In his sight, on the way to its spot, it turns its back and runs straight ahead (runner_act, RUN_TURN_STEP a
tick), its head down.

Version 5 (the owner: "Not a new ability But like a new way to observe them so we can tie this to when they should
chose this over retreating or fighting"; "runner only"): its goal is "survive" (GOAL), not "retreat", which in Bot.act
fights on the way. Bot.act walks a survive goal as it does any errand, no aim on the man and no pre-nade, and on its
spot watches out of its cover as a retreat does. Fighting Experimental (the switch off) scores survive in the shadow
(shadow_survive): written to its think rows' flags, shown by tools/observer.py, acted on by nothing yet.

Version 6, from the owner hunting it (logs/trace_reach_forge_halo_20261204-191342, at 8:16 on the clock: "it decided to
turn around and walk to me instead of moving away from me ... Always have it moving away from me on radar"). His dot
was live the whole time; its spots to the east were right, but the walk bent west round a wall, toward him, and once he
was on it "away" (a spot farther from him than it stands) let in spots past him. With a man known within RUN_CHASE_R
(_away_cos, _route_away): a spot within 90 degrees of straight away from him, none on his side; straight away and the
farthest score most; the route's first RUN_ROUTE_U may not bring it nearer him (else the next spot); and walking at him
over RUN_TOWARD_S drops that spot at once (runner_scores).

Version 7, the owner: "Remove or turn off the grenade while running away": the toss between it and him is off
(RUN_NADES False); it throws no grenade at all (runner_act). The code stays, behind the switch.

Version 8, the owner: "if its week or abandoning/running, try to keep it away from open areas. Too many times its
caught in the open. Have it always try to have an exit plan". In his latest hunt its fatal fights began a little more in
the open than where it stood (openness median 0.39 against 0.35; 3 of 9 past its most open quarter). A spot's and its
route's openness (_openness: how much ground round a square has a line to it, kept per square) take from its score,
1.6 times as much weak (under RUN_WEAK shield), chased or breaking his line; and a spot with cover in more directions
round it (_exits) scores more.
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
RUNNER = False                      # (the live brain sets it from the switch at a match's start: switch_on)


def switch_on():
    """Is the owner's switch (user/experimental_runner.on) there? tools/live_bots.py sets RUNNER from it."""
    return os.path.exists(os.path.join(STORE_DIR, SWITCH_FILE))

GOAL = "survive"                    # (v5) its goal: get away and live, no shot on the way (the owner: "a new way to observe
                                    # them"); fight, retreat and item go on as before
RUN_SCORE = 9.0                     # over every other goal
RUN_MEMORY = 8.0                    # s: a man known this lately is run from
RUN_HIT_S = 1.5                     # s: his round this lately: spotted
RUN_R = 25.0                        # u: cover spots this near are looked at
RUN_DZ = 4.0                        # u: ... within this of its floor (a floor up or down)
RUN_NEAR = 12                       # the nearest this many (a corner to break his line)
RUN_SAMPLE = 48                     # ... and this many more drawn from the rest
RUN_FAR_MIN = 8.0                   # u: a far spot is at least this far off
RUN_TOO_CLOSE = 6.0                 # u: a spot this near him is no hiding place
RUN_LEAD = 1.5                      # s: where his dot is heading
RUN_LEAD_MAX = 5.0                  # u: ... at most this far
RUN_PUSH = 1.0                      # u: his dot this much nearer in RUN_PUSH_S: he is pushing
RUN_PUSH_S = 1.5
RUN_REPICK = 3.0                    # s: otherwise
RUN_AT = 1.0                        # u: on its spot
RUN_CHASE_R = 20.0                  # u: (v6) a man known this near: every move goes away from him
RUN_AWAY_COS = 0.0                  # (v6) ... a spot within 90 degrees of straight away from him, none on his side
RUN_ROUTE_U = 3.0                   # u: (v6) the route's first this much may not bring it nearer him
RUN_TOWARD = 1.0                    # u/s: (v6) walking at him this fast over RUN_TOWARD_S: that spot is dropped
RUN_TOWARD_S = 0.6
RUN_BAD_S = 4.0                     # s: a spot it stood on in his sight is not taken again this long
RUN_SEEN_MOVE = 0.5                 # s: seen this lately, it neither slows on its spot nor crouches
RUN_GAP_S = 1.5                     # s: no tick this long (the brain skips the dead): a death
RUN_JUMP = 6.0                      # u: moved this far in a tick (a respawn): a death
RUN_SEEN_KEEP = 20.0                # s: a place he saw it in is remembered this long
RUN_SEEN_R = 5.0                    # u: ... and a spot this near it is an obvious one
RUN_DENSE_R = 3.0                   # u: cover spots this near a spot: "loads of cover"
RUN_ROUTE_STEP = 1.5                # u: a route's samples (straight)
RUN_TOP = 8                         # the best this many by the quick score have their route judged
RUN_OPEN_CELL = 2.0                 # u: (v8) the squares its openness is kept by
RUN_OPEN_RINGS = (6.0, 12.0)        # u: (v8) ... the ground this far round a square that has a line to it
RUN_OPEN_DIRS = 8
RUN_OPEN_PRIOR = 0.33               # (v8) a square not measured yet (Asylum's median where it stood: 0.29-0.35)
RUN_OPEN_BUDGET = 4                 # (v8) squares measured a pick at most (up to about 8 ms each; kept after)
RUN_EXIT_RING = (4.0, 10.0)         # u: (v8) cover this far round a spot, by RUN_EXIT_SECTORS directions: its exits
RUN_EXIT_SECTORS = 8
RUN_WEAK = 0.5                      # (v8) its shield under this: weak, the open counts more
RUN_SHOOT_BACK = True               # (v9, the owner: "Turn on their ability to shoot back now") in his view it shoots
                                    # back on its way (shoots_back): faced to him, no sprint; out of it, the run as before
RUN_NADES = False                   # (v7, the owner: "Remove or turn off the grenade while running away") the toss is off
RUN_NADE_EVERY = 8.0                # s
RUN_NADE_R = (4.0, 20.0)            # u: he is this far off for a grenade between
RUN_NADE_PITCH = -0.55              # rad: down at the floor a few units toward him
RUN_NADE_TURN = 0.12                # s: turned toward him this long before the press
RUN_LOOK_DOWN = -0.6                # rad: its view with its back to him
RUN_TURN_STEP = 0.6                 # rad: (v4) its view turns to face its run this much a tick at most
RUN_BACK = math.radians(100.0)      # rad: he is this far off its view: its back is to him
RUN_CROUCH_NEAR = 12.0              # u: crouch-walk when he is this near, unseen, and cover is thin
RUN_THIN = 6                        # cover spots within RUN_DENSE_R under this: thin cover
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


def _state(bot, now, me):
    return bot.__dict__.setdefault("_run", {
        "alive": False, "t": None, "born": None, "pending": None, "saved": now, "last_seen": -99.0, "spot": None,
        "spot_t": -99.0, "mode": None, "cell": None, "seen_at": [], "dots": [], "broke_t": -99.0, "nade_t": -99.0,
        "toss": None, "bad": [], "last_pos": None})


def runner_tick(bot, me, now):
    """Each think: time alive in its square, a death and an escape's end, a life's length."""
    if not runner_on(bot) or me is None:
        return
    st = _state(bot, now, me)
    lay = _layout(bot)
    last = st.get("last_pos")
    gone = st["alive"] and st["t"] is not None and (not me.alive or now - st["t"] > RUN_GAP_S
                                                   or (last is not None and (me.pos - last).length() > RUN_JUMP))
    if gone:                                            # (the brain does not think while it is dead: a gap or a jump)
        _life_ended(st, lay, st["t"])
        st["alive"] = False
    if me.alive and me.vehicle in (None, -1):
        if not st["alive"]:
            st["born"] = now
        if st["t"] is not None and 0.0 < now - st["t"] < 1.0:
            c = lay["cells"].setdefault(cell_key(me.pos), [0.0, 0])
            c[0] = round(c[0] + (now - st["t"]), 2)
        st["cell"] = st["last_pos"] = me.pos
        p = st["pending"]
        if p is not None and now - p[1] >= RUN_ESCAPED_S:
            e = lay["escapes"].setdefault(p[0], [0, 0])
            e[0] += 1
            e[1] += 1
            st["pending"] = None
            bot.note("runner: escaped")
    st["alive"] = bool(me.alive) and me.vehicle in (None, -1)
    st["t"] = now
    if now - st["saved"] > RUN_SAVE_S:
        _save()
        st["saved"] = now


def _life_ended(st, lay, t_end):
    """A death: in its last square, the escape it was on failed, the life's length (born to its last tick alive)."""
    if st["cell"] is not None:
        lay["cells"].setdefault(cell_key(st["cell"]), [0.0, 0])[1] += 1
    p = st["pending"]
    if p is not None:
        lay["escapes"].setdefault(p[0], [0, 0])[0] += 1
    if st["born"] is not None and t_end is not None:
        lay["lives"] = (lay["lives"] + [round(t_end - st["born"], 1)])[-RUN_LIVES:]
    st.update(born=None, spot=None, mode=None, seen_at=[], dots=[], toss=None, pending=None, last_pos=None, bad=[])
    _save()
    st["saved"] = t_end or st["saved"]


# --- reading him ----------------------------------------------------------------------------------------------------
def _threats(bot, now, snap, me):
    """[(where he is, where he is heading)] of every man known in the last RUN_MEMORY s."""
    out = []
    for k, b in bot.per.beliefs.items():
        if not isinstance(k, int) or now - b.t > RUN_MEMORY:
            continue
        e = snap.player(k)
        if e is None or not e.alive or e.team == me.team:
            continue
        lead = b.vel * RUN_LEAD
        n = lead.flat()
        if n > RUN_LEAD_MAX:
            lead = lead * (RUN_LEAD_MAX / n)
        out.append((b.pos, b.pos + Vec(lead.x, lead.y, 0.0)))
    return out


def pushing(st, now, me, threats):
    """Is his dot coming at it (RUN_PUSH nearer in RUN_PUSH_S), or within RUN_TOO_CLOSE?"""
    if not threats:
        st["dots"] = []
        return False
    d = min((me.pos - p).flat() for p, _ in threats)
    st["dots"] = [x for x in st["dots"] if now - x[0] <= RUN_PUSH_S] + [(now, d)]
    return d < RUN_TOO_CLOSE or st["dots"][0][1] - d >= RUN_PUSH


def _open_to(T, spot, pts):
    """Does a man at pts see spot? By sight (mode "see": the Forge pieces by their exact faces, b7458f1), not the
    grid's solid line: on the grid a spot by an edge read hidden while he shot it there (2nd hunted game)."""
    try:
        return any(_sees(T, q, spot) for q in pts)
    except Exception:
        return True


def _sees(T, a, b):
    try:
        return T.los(a, b, "see")
    except TypeError:                                   # (a terrain without modes: the tests' walls)
        return T.los(a, b)


def _exposure(T, a, b, pts):
    """The share of a straight walk a-b's samples a man at pts has a line to. (v8) By the grid's quick solid line: a
    rough score of the way (exact sight there cost 77% of a pick, 50-150 ms); the spot itself is judged by sight."""
    n = max(2, int((b - a).flat() / RUN_ROUTE_STEP))
    hit = 0
    for i in range(1, n + 1):
        q = a + (b - a) * (i / n)
        try:
            if any(T.los(x, q) for x in pts):
                hit += 1
        except Exception:
            hit += 1
    return hit / n


def _away_cos(pos, spot, hunter):
    """(v6) The cosine between the way to spot and straight away from hunter (1 dead away, 0 sideways, -1 at him)."""
    if hunter is None:
        return 0.0
    ax, ay = spot.x - pos.x, spot.y - pos.y
    bx, by = pos.x - hunter.x, pos.y - hunter.y
    na, nb = math.hypot(ax, ay), math.hypot(bx, by)
    if na < 1e-6 or nb < 1e-6:
        return 0.0
    return (ax * bx + ay * by) / (na * nb)


def _route_away(T, pos, spot, hunter):
    """(v6) Does the walk to spot keep off him for its first RUN_ROUTE_U (the nav's route, not the straight line: the
    one at 8:16 bent round a wall toward the owner)? True when the route cannot be read."""
    try:
        steps = T.path_ahead(pos, spot, n=int(RUN_ROUTE_U / 0.25) + 1, limit=RUN_ROUTE_U * 2.0 + 4.0)
    except Exception:
        return True
    if not steps:
        return True
    d0 = (pos - hunter).flat()
    return min((q - hunter).flat() for q in steps) >= d0 - 0.5


_OPEN = {}


def _open_square(p):
    return math.floor(p.x / RUN_OPEN_CELL), math.floor(p.y / RUN_OPEN_CELL), math.floor(p.z / RUN_OPEN_CELL)


def _openness(T, lay_name, p, budget=None):
    """(v8, the owner: "keep it away from open areas. Too many times its caught in the open") The share of the ground
    round p's RUN_OPEN_CELL square, in RUN_OPEN_DIRS directions at RUN_OPEN_RINGS, that has a line to it (a solid line:
    the grid, quick): 0 shut in, 1 open all round. Kept per layout and square (made before the match where the layout's
    facts are: load_facts); a square not measured yet, its pick's budget spent, reads RUN_OPEN_PRIOR."""
    key = (lay_name,) + _open_square(p)
    if key in _OPEN:
        return _OPEN[key]
    if budget is not None:
        if budget["left"] <= 0:
            return RUN_OPEN_PRIOR
        budget["left"] -= 1
    v = _OPEN[key] = _open_at(T, p)
    return v


def _open_at(T, p):
    """_openness's measure at p itself."""
    seen = tot = 0
    for r in RUN_OPEN_RINGS:
        for i in range(RUN_OPEN_DIRS):
            a = i * 2.0 * math.pi / RUN_OPEN_DIRS
            q = Vec(p.x + math.cos(a) * r, p.y + math.sin(a) * r, p.z)
            try:
                fz = T.nav_z(q.x, q.y, q.z) if hasattr(T, "nav_z") else q.z
            except Exception:
                fz = None
            if fz is None or abs(fz - p.z) > 3.0:
                continue                                    # (no floor there: nobody stands there)
            tot += 1
            try:
                if T.los(Vec(q.x, q.y, fz), p):
                    seen += 1
            except Exception:
                pass
    return (seen / tot) if tot else 0.0


def _route_open(T, lay_name, a, b, budget=None):
    """(v8) The mean openness of a straight walk a-b's squares, every RUN_OPEN_CELL."""
    n = max(1, int((b - a).flat() / RUN_OPEN_CELL))
    return sum(_openness(T, lay_name, a + (b - a) * (i / n), budget) for i in range(1, n + 1)) / n


def _exits(cs, spot):
    """(v8, "Have it always try to have an exit plan") The share of RUN_EXIT_SECTORS directions round spot with cover
    RUN_EXIT_RING off: more than one way on from there."""
    import numpy as np
    dx, dy = cs[:, 0] - spot.x, cs[:, 1] - spot.y
    d = np.hypot(dx, dy)
    m = (d >= RUN_EXIT_RING[0]) & (d <= RUN_EXIT_RING[1]) & (np.abs(cs[:, 2] - spot.z) < RUN_DZ)
    if not m.any():
        return 0.0
    sec = np.floor((np.arctan2(dy[m], dx[m]) + math.pi) / (2 * math.pi) * RUN_EXIT_SECTORS).astype(int) % RUN_EXIT_SECTORS
    return len(set(sec.tolist())) / RUN_EXIT_SECTORS


# --- (custom, Dec 5: fix 4 of the owner's 4v4, "Play to their skill level") the layout's facts, made before the match --
# What a pick reads of the layout alone, not of him: every walkable square's openness (_open_at) and every cover spot's
# cover round it (RUN_DENSE_R) and exits (_exits). Measured once per layout in the background after a match
# (tools/terrain_prebuild.py build_facts, the next match's terrain in hand) and filed by the terrain's own shape
# (geometry_key) in logs/terrain_cache; the match reads them at its start (load_facts: tools/live_bots.py). Without them a
# pick measures as it did (RUN_OPEN_BUDGET squares, then RUN_OPEN_PRIOR), so a layout's first match opens slower.
RUN_FACTS_VERSION = 1
FACTS_DIR = os.path.join(os.path.dirname(STORE_DIR), "logs", "terrain_cache")
_FACTS = {}                         # id(terrain) -> its facts (dict), or None: none filed


def _facts_consts():
    return (RUN_FACTS_VERSION, RUN_OPEN_CELL, tuple(RUN_OPEN_RINGS), RUN_OPEN_DIRS, RUN_DENSE_R, tuple(RUN_EXIT_RING),
            RUN_EXIT_SECTORS, RUN_DZ)


def geometry_key(T):
    """A hash of the terrain's shape (its cover spots, floors, walls and piece faces) and of what the facts are measured
    with: the same layout built again gives the same key (about 0.1 s on Asylum)."""
    import hashlib
    import numpy as np
    h = hashlib.blake2b(repr(_facts_consts()).encode(), digest_size=16)
    h.update(repr((getattr(T, "x0", None), getattr(T, "y0", None), getattr(T, "cell", None))).encode())
    for name in ("cover_spots", "lz", "walls", "piece_tris"):
        a = getattr(T, name, None)
        if a is not None:
            a = np.ascontiguousarray(a)
            h.update(f"{name}{a.shape}{a.dtype}".encode())
            h.update(a.data)
    return h.hexdigest()


def facts_path(key):
    return os.path.join(FACTS_DIR, f"runner_facts_{key}.pkl")


def build_facts(T):
    """The layout's facts: {"consts", "open": {square: openness}, "dense": [cover count], "exits": [share]}, the last two
    by cover spot row. Every square with walkable floor within RUN_OPEN_RINGS' reach of the cover spots' bounds (a Forge
    layout's terrain is the whole canvas: 14,058 squares of Forge World for Asylum's few hundred), measured at its cover
    spot where it has one (where picks look), else at its floor cell nearest its middle."""
    import numpy as np
    cs = getattr(T, "cover_spots", None)
    n = 0 if cs is None else len(cs)
    dense, exits = np.zeros(n, np.int32), np.zeros(n)
    at = {}
    for k in range(n):
        spot = Vec(float(cs[k, 0]), float(cs[k, 1]), float(cs[k, 2]))
        dense[k] = int((np.hypot(cs[:, 0] - spot.x, cs[:, 1] - spot.y) < RUN_DENSE_R).sum())
        exits[k] = _exits(cs, spot)
        at.setdefault(_open_square(spot), spot)
    lw, lz = getattr(T, "lwalk", None), getattr(T, "lz", None)
    if lw is not None and lz is not None and n:
        C, pad = RUN_OPEN_CELL, max(RUN_OPEN_RINGS)
        lo, hi = cs[:, :3].min(0) - pad, cs[:, :3].max(0) + pad
        for l in range(lz.shape[0]):
            j, i = np.nonzero(lw[l] & np.isfinite(lz[l]))
            x, y, z = T.x0 + (i + 0.5) * T.cell, T.y0 + (j + 0.5) * T.cell, lz[l, j, i]
            keep = (x >= lo[0]) & (x <= hi[0]) & (y >= lo[1]) & (y <= hi[1]) & (z >= lo[2]) & (z <= hi[2])
            j, i, x, y, z = j[keep], i[keep], x[keep], y[keep], z[keep]
            if not len(j):
                continue
            kx, ky, kz = np.floor(x / C).astype(int), np.floor(y / C).astype(int), np.floor(z / C).astype(int)
            dc = (x - (kx + 0.5) * C) ** 2 + (y - (ky + 0.5) * C) ** 2
            order = np.lexsort((dc, kz, ky, kx))
            first = np.ones(len(order), bool)
            first[1:] = ((kx[order][1:] != kx[order][:-1]) | (ky[order][1:] != ky[order][:-1])
                         | (kz[order][1:] != kz[order][:-1]))
            for o in order[first]:
                key = (int(kx[o]), int(ky[o]), int(kz[o]))
                if key not in at and (not hasattr(T, "inside") or T.inside(x[o], y[o])):
                    at[key] = Vec(float(x[o]), float(y[o]), float(z[o]))
    return {"consts": _facts_consts(), "open": {k: _open_at(T, p) for k, p in at.items()},
            "dense": dense, "exits": exits, "n": n}


def save_facts(T, facts=None, key=None):
    """File T's facts (built here unless given) under its geometry_key; returns the path."""
    import pickle
    key = key or geometry_key(T)
    facts = facts if facts is not None else build_facts(T)
    p = facts_path(key)
    os.makedirs(FACTS_DIR, exist_ok=True)
    with open(p + ".tmp", "wb") as f:
        pickle.dump(facts, f, protocol=5)
    os.replace(p + ".tmp", p)
    return p


def load_facts(T, lay_name):
    """This match's terrain's facts, read once (by its geometry_key) into _OPEN under lay_name; None when none is filed
    for this exact shape (picks then measure as they go)."""
    if id(T) in _FACTS:
        return _FACTS[id(T)]
    import pickle
    facts = None
    try:
        with open(facts_path(geometry_key(T)), "rb") as f:
            facts = pickle.load(f)
        cs = getattr(T, "cover_spots", None)
        if facts.get("consts") != _facts_consts() or facts.get("n") != (0 if cs is None else len(cs)):
            facts = None
    except (OSError, ValueError, EOFError, AttributeError, pickle.UnpicklingError):
        facts = None
    if facts is not None:
        for k, v in facts["open"].items():
            _OPEN[(lay_name,) + tuple(k)] = v
    _FACTS[id(T)] = facts
    return facts


def pick(bot, now, me, threats, mode, seen_at=(), rng=None, bad=(), weak=False):
    """The hiding place (spot, why). mode "break": the nearest hidden spot on the way away from him; "relocate": a far
    one, hidden from where he is and is heading, by the route he has least line on; "rest": the safest it knows. All at
    once (pick_steps run through)."""
    g = pick_steps(bot, now, me, threats, mode, seen_at, rng, bad, weak)
    while True:
        try:
            next(g)
        except StopIteration as e:
            return e.value


def pick_steps(bot, now, me, threats, mode, seen_at=(), rng=None, bad=(), weak=False):
    """pick as steps (a generator: yields between pieces of work, returns (spot, why)), so the planner (Planner) can
    spread it over the passes' spare time."""
    import numpy as np
    T = bot.T()
    lay = _layout(bot)
    facts = _FACTS.get(id(T))                       # (fix 4: load_facts at the match's start)
    rng = rng or getattr(bot, "rng", None)
    now_pts = [p for p, _ in threats]
    pts = now_pts + ([h for _, h in threats] if mode == "relocate" else [])
    hunter = min(now_pts, key=lambda q: (q - me.pos).flat()) if now_pts else None
    chased = hunter is not None and (hunter - me.pos).flat() < RUN_CHASE_R
    cs = getattr(T, "cover_spots", None)
    scored = []
    if cs is not None and len(cs):
        d = np.hypot(cs[:, 0] - me.pos.x, cs[:, 1] - me.pos.y)
        near = np.nonzero((d < RUN_R) & (np.abs(cs[:, 2] - me.pos.z) < RUN_DZ))[0]
        order = near[np.argsort(d[near])]
        rest = order[RUN_NEAR:]
        if len(rest) > RUN_SAMPLE:
            rest = np.array((rng.sample(list(rest), RUN_SAMPLE) if rng else list(rest[::max(1, len(rest) // RUN_SAMPLE)])))
        for n_k, k in enumerate(list(order[:RUN_NEAR]) + list(rest)):
            if n_k and n_k % RUN_PLAN_CHUNK == 0:
                yield
            spot = Vec(float(cs[k, 0]), float(cs[k, 1]), float(cs[k, 2]))
            if any(now - t <= RUN_BAD_S and (spot - p).flat() < RUN_AT for t, p in bad):
                continue                                    # (it stood there in his sight a moment ago)
            walk = (spot - me.pos).flat()
            if mode == "relocate" and walk < RUN_FAR_MIN:
                continue                                    # (v8: moving on means leaving; none far: straight away)
            if now_pts:
                far = min((spot - q).flat() for q in now_pts)
                if far < RUN_TOO_CLOSE:
                    continue
                away = 1.0 if all((spot - q).flat() >= (me.pos - q).flat() - 0.5 for q in now_pts) else 0.0
                cos = _away_cos(me.pos, spot, hunter)
                if chased and cos < RUN_AWAY_COS:
                    continue                                # (v6: on his side of it: toward him)
            else:
                far, away, cos = RUN_R, 1.0, 0.0
            if mode == "break":
                s = -1.2 * walk / 8.0 + 0.4 * min(far, 20.0) / 20.0 + 0.5 * away
            else:
                s = min(far, 25.0) / 25.0 - 0.3 * walk / RUN_R + 0.4 * away - (0.4 if walk < RUN_FAR_MIN else 0.0)
                if abs(spot.z - me.pos.z) > 1.5:
                    s += 0.25                               # (a floor up or down)
                if now_pts and min(abs(spot.z - q.z) for q in now_pts) > 1.5:
                    s += 0.2                                # (not his floor)
            if chased:
                s += 0.8 * cos + 0.8 * min(far, 25.0) / 25.0   # (v6: straight away from him, the farthest)
            if facts is not None and facts["n"] == len(cs):
                dense, ex = int(facts["dense"][k]), float(facts["exits"][k])
            else:
                dense = int((np.hypot(cs[:, 0] - spot.x, cs[:, 1] - spot.y) < RUN_DENSE_R).sum())
                ex = _exits(cs, spot)
            s += 0.3 * min(dense, 30) / 30.0
            s += 0.4 * ex                                   # (v8: cover in several directions: an exit plan)
            if any(now - t <= RUN_SEEN_KEEP and (spot - p).flat() < RUN_SEEN_R for t, p in seen_at):
                s -= 0.3 if mode == "break" else 0.8        # (where he saw it: the obvious place)
            s += 0.5 * escape_rate(lay, spot) - 0.5 * min(danger(lay, spot), 2.0) / 2.0
            s += rng.uniform(0.0, RUN_EXPLORE) if rng else 0.0
            scored.append((s, spot))
    scored.sort(key=lambda x: -x[0])
    judged = []
    budget = {"left": RUN_OPEN_BUDGET}
    lay_name = (bot.map or {}).get("name") or "?"
    for s, spot in scored:
        if len(judged) >= RUN_TOP:
            break
        yield
        if pts and _open_to(T, spot, pts):
            continue                                        # (he has a line to it)
        if pts:                                             # (the best RUN_TOP hidden ones: their routes judged)
            s -= (0.6 if mode == "break" else 1.0) * _exposure(T, me.pos, spot, pts)
        w = 1.6 if (weak or chased or mode == "break") else 1.0     # (v8: weak or chased, the open counts more)
        s -= w * (0.6 * _openness(T, lay_name, spot, budget) + 0.8 * _route_open(T, lay_name, me.pos, spot, budget))
        judged.append((s, spot))
    judged.sort(key=lambda x: -x[0])
    for s, spot in judged:
        if chased:
            yield
        if not chased or _route_away(T, me.pos, spot, hunter):
            return spot, mode                               # (v6: its walk does not start toward him)
    if now_pts:
        q = None
        if not chased:                                      # (v6: break_point's spot may lie toward him)
            try:
                q = bot.break_point(me, now_pts, None)
            except Exception:
                q = None
        if q is not None:
            return q, "out of sight"
        c = Vec(sum(p.x for p in now_pts) / len(now_pts), sum(p.y for p in now_pts) / len(now_pts), me.pos.z)
        away = me.pos - c
        n = away.flat() or 1.0
        base = math.atan2(away.y, away.x)
        best, best_o = None, 9.0
        for k in (0.0, -0.5, 0.5, -1.0, 1.0):               # (v8: within 60 degrees of straight away, the least open)
            q = me.pos + Vec(math.cos(base + k) * 6.0, math.sin(base + k) * 6.0, 0.0)
            o = _openness(T, lay_name, q, {"left": 1}) + 0.05 * abs(k)
            if o < best_o:
                best, best_o = q, o
        return best, "away"
    return me.pos, "stay"


# --- (custom, Dec 5: fix 1 of the owner's 4v4, "Play to their skill level") planning off the reflex path ----------------
# In the 4v4 every Experimental thought every pass (Demon's decide 0.01 s), and its pick and its check of its spot ran in
# that think, so a pass waited on them: a relocate pick 85 ms (median, replayed), the check of its spot against every man
# it knew 2.3 ms a think, 69 thinks a second for four runners (161 ms of checks a second, 3.5 times all the picks). The
# reflexes (aim, trigger, the walk) stay in every think. Planning goes at its own pace:
# - its spot is checked against his lines every RUN_SPOT_CHECK_S, not every think (seen, it breaks at once all the same:
#   that is its eyes, `spotted`);
# - a relocate or rest pick (not the break when seen: that stays at once) is a job for the planner, which tools/live_bots.py
#   runs after each pass's commands are out, in that pass's spare time (Planner.run); it keeps to its spot meanwhile and
#   takes the answer when it is ready (RUN_PLAN_MAX_S old at most). Without the live loop (PLAN None) picks are at once.
RUN_SPOT_CHECK_S = 0.2              # s: its spot checked against his lines this often (a person's glance; was every think)
RUN_PLAN_CHUNK = 12                 # candidates scored between the planner's steps
RUN_PLAN_MAX_S = 1.5                # s: an answer older than this (from where he was then) is dropped and asked again
PLAN = None                         # the live loop's Planner (tools/live_bots.py), else None: picks at once


class Planner:
    """Runs picks (pick_steps generators) a step at a time in the time it is given: one job a bot, the oldest first."""

    def __init__(s, clock=None):
        import time
        s.clock = clock or time.perf_counter
        s.jobs = {}                 # bot id -> {"mode", "t", "gen", "out", "born"}
        s.spent_ms = 0.0            # planning time, all told (perf)

    def submit(s, key, mode, now, gen, born=None):
        s.jobs[key] = {"mode": mode, "t": now, "gen": gen, "out": None, "born": born}

    def busy(s, key, mode, born=None):
        j = s.jobs.get(key)
        return j is not None and j["mode"] == mode and j["born"] == born and j["out"] is None

    def take(s, key, mode, now, born=None):
        """Its finished answer for mode (spot, why, asked at), else None; an answer for another mode or life, or too old,
        is dropped."""
        j = s.jobs.get(key)
        if j is None or j["out"] is None:
            return None
        del s.jobs[key]
        if j["mode"] != mode or j["born"] != born or now - j["t"] > RUN_PLAN_MAX_S:
            return None
        return j["out"] + (j["t"],)

    def cancel(s, key):
        s.jobs.pop(key, None)

    def pending(s):
        return [k for k, j in s.jobs.items() if j["out"] is None]

    def run(s, budget_s):
        """Steps the waiting jobs, the oldest first, until budget_s is spent (one step at least)."""
        t0 = s.clock()
        while True:
            waiting = sorted((j["t"], k) for k, j in s.jobs.items() if j["out"] is None)
            if not waiting:
                break
            j = s.jobs[waiting[0][1]]
            try:
                next(j["gen"])
            except StopIteration as e:
                j["out"] = tuple(e.value)
            except Exception:
                s.jobs.pop(waiting[0][1], None)       # (a failed pick: the next think asks again)
            if s.clock() - t0 >= budget_s:
                break
        s.spent_ms += (s.clock() - t0) * 1000.0


def _spot_open(st, T, spot, pts, now):
    """_open_to for its spot, checked every RUN_SPOT_CHECK_S (and at once for a new spot or new men)."""
    key = (round(spot.x, 2), round(spot.y, 2), round(spot.z, 2), len(pts))
    c = st.get("open_chk")
    if c is not None and c[0] == key and now - c[1] < RUN_SPOT_CHECK_S:
        return c[2]
    v = _open_to(T, spot, pts)
    st["open_chk"] = (key, now, v)
    return v


def runner_scores(bot, now, me, snap, scores, seen):
    """Its goal: a hiding place, over everything (see the module). True when it runs."""
    if not runner_on(bot) or me.vehicle not in (None, -1) or snap.mode == "race":
        return False
    st = _state(bot, now, me)
    threats = _threats(bot, now, snap, me)
    hit = getattr(bot.per, "attacker_id", None) is not None and now - getattr(bot.per, "attacker_t", -9.0) < RUN_HIT_S
    spotted = bool(seen) or hit
    if spotted:
        st["seen_at"] = [x for x in st["seen_at"] if now - x[0] <= RUN_SEEN_KEEP][-20:] + [(now, me.pos)]
    elif now - st["last_seen"] < 1.0 and st["broke_t"] < st["last_seen"]:
        st["broke_t"] = now                                 # (his line just broken: a grenade between, runner_act)
    push = pushing(st, now, me, threats)
    T = bot.T()
    spot = st["spot"]
    if spotted:
        mode = "break"
    elif threats and push:
        mode = "relocate"
    elif threats or spot is not None:
        mode = st["mode"] if st["mode"] in ("break", "relocate", "rest") else "rest"
        if mode == "break" and spot is not None and (me.pos - spot).flat() < RUN_AT:
            mode = "rest"                                   # (round the corner, he does not push: shields first)
    else:
        mode = "rest"
    pts = [p for p, _ in threats] + ([h for _, h in threats] if mode == "relocate" else [])
    st.setdefault("bad", [])
    failed = spotted and seen and spot is not None and (me.pos - spot).flat() < RUN_AT
    st["track"] = [x for x in st.get("track", []) if now - x[0] <= RUN_TOWARD_S * 1.5] + [(now, me.pos)]
    if threats and spot is not None and not failed:
        hunter = min((p for p, _ in threats), key=lambda q: (q - me.pos).flat())
        t0, p0 = st["track"][0]
        if (hunter - me.pos).flat() < RUN_CHASE_R and now - t0 >= RUN_TOWARD_S * 0.8:
            dx, dy = hunter.x - me.pos.x, hunter.y - me.pos.y
            n = math.hypot(dx, dy) or 1.0
            toward = ((me.pos.x - p0.x) * dx + (me.pos.y - p0.y) * dy) / n / (now - t0)
            if toward > RUN_TOWARD:                     # (v6: walking at him: that spot's way is through him)
                failed = True
                bot.note(f"runner: walking at him ({toward:.1f} u/s), another spot")
    if failed:                                          # (on its spot and he still sees it: no hiding place)
        st["bad"] = [x for x in st["bad"] if now - x[0] <= RUN_BAD_S] + [(now, spot)]
    urgent = (spot is None or failed
              or (threats and (min((spot - p).flat() for p, _ in threats) < RUN_TOO_CLOSE
                               or _spot_open(st, T, spot, pts, now))))
    stale = urgent or (mode != st["mode"] and mode != "rest") or (mode == "relocate" and now - st["spot_t"] > RUN_REPICK)
    plan = PLAN
    waiting = plan is not None and bot.id in plan.jobs              # (an answer asked for: taken when it comes)
    if (stale or waiting) and not urgent and plan is not None and mode in ("relocate", "rest"):
        # (fix 1) a routine new pick (its time to move on, he pushes): planned between passes, its spot kept till the
        # answer comes. Its spot in his line, too near him or failed: at once, as before
        got = plan.take(bot.id, mode, now, st["born"])
        if got is not None:
            spot, why, asked = got
            st["spot"], st["spot_t"] = spot, now
            bot.note(f"runner: {why}, {len(threats)} known" + (", he pushes" if push else "")
                     + f", planned in {now - asked:.2f} s")
        elif not plan.busy(bot.id, mode, st["born"]):
            import copy
            plan.submit(bot.id, mode, now, pick_steps(bot, now, copy.copy(me), list(threats), mode,
                                                      list(st["seen_at"]), None, list(st["bad"]), me.shield < RUN_WEAK),
                        st["born"])
            bot.note(f"runner: planning {mode}")
    elif stale:
        if plan is not None:
            plan.cancel(bot.id)
        spot, why = pick(bot, now, me, threats, mode, st["seen_at"], bad=st["bad"], weak=me.shield < RUN_WEAK)
        st["spot"], st["spot_t"] = spot, now
        bot.note(f"runner: {why}, {len(threats)} known" + (", he pushes" if push else ""))
    st["mode"] = mode
    if spotted and now - st["last_seen"] >= RUN_UNSEEN_S and st["pending"] is None:
        st["pending"] = (cell_key(spot), now)               # (an escape: where it fled to; it ends in runner_tick)
    if spotted:
        st["last_seen"] = now
    scores.clear()
    scores[(GOAL, spot)] = RUN_SCORE
    return True


# --- its hands --------------------------------------------------------------------------------------------------------
def _turn(act, yaw):
    """The view to yaw, the walk kept where it went (as Bot.think's shot lock)."""
    turn = (act.yaw - yaw + math.pi) % (2 * math.pi) - math.pi
    c, sn = math.cos(turn), math.sin(turn)
    f, s = act.forward, act.strafe
    act.forward = max(-1.0, min(1.0, f * c - s * sn))
    act.strafe = max(-1.0, min(1.0, f * sn + s * c))
    act.yaw = yaw


def shoots_back(bot):
    """(v9) Its survive walk with a man in its view, shooting back allowed (RUN_SHOOT_BACK): Bot.act walks it as a
    retreat with a man in view (Bot.fight's aim and trigger on him, the walk to its spot, the juke)."""
    try:
        return (runner_on(bot) and RUN_SHOOT_BACK and getattr(bot, "goal", (None,))[0] == GOAL
                and bool(bot.per.visible_enemies()))
    except Exception:
        return False


def runner_act(bot, me, act, now=None, snap=None):
    """No shot or melee but while shooting back (shoots_back: a man in its view, faced, no sprint); no grenade while
    RUN_NADES is off; its view down with its back to him; crouched holding still on its spot, or crouch-walking when he
    is near, unseen, and cover is thin."""
    if not runner_on(bot) or me is None or not me.alive or me.vehicle not in (None, -1):
        return
    if shoots_back(bot):
        act.grenade = act.grenade and RUN_NADES     # (v9: its gun on him; its walk is Bot.act's retreat in view)
        act.sprint = False
        act.crouch = False
        return
    act.fire = act.melee = act.grenade = False
    act.zoom = 0
    st = bot.__dict__.get("_run")
    if st is None:
        return
    now = st["t"] if now is None else now
    he = None
    fresh = [b for k, b in bot.per.beliefs.items() if isinstance(k, int) and now - b.t < 2.0
             and (snap is None or (snap.player(k) is not None and snap.player(k).team != me.team))]
    if fresh:
        he = min(fresh, key=lambda b: (b.pos - me.pos).flat()).pos
    toss = st.get("toss")
    if (RUN_NADES and toss is None and he is not None and now - st["broke_t"] < 0.4 and now - st["nade_t"] > RUN_NADE_EVERY
            and RUN_NADE_R[0] <= (he - me.pos).flat() <= RUN_NADE_R[1]):
        toss = st["toss"] = {"t": now, "yaw": math.atan2(he.y - me.pos.y, he.x - me.pos.x)}
    if toss is not None:
        _turn(act, toss["yaw"])
        act.pitch = RUN_NADE_PITCH
        act.equipment = act.ability = False
        if now - toss["t"] >= RUN_NADE_TURN - 1e-6:
            act.grenade = True
            st["nade_t"], st["toss"] = now, None
            bot.note("runner: a grenade between us")
        return
    goal = getattr(bot, "goal", (None, None))
    if (goal[0] == GOAL and isinstance(goal[1], Vec) and (me.pos - goal[1]).flat() >= RUN_AT
            and now - st["last_seen"] < RUN_SEEN_MOVE and math.hypot(act.forward, act.strafe) > 0.2):
        # (v4) in his sight on the way: its back to him, the run straight ahead ("turning and sprinting as far away as
        # possible"), not a retreat's walk backwards with its aim on him (a retreat in view fights: Bot.act). The view
        # comes round RUN_TURN_STEP a tick, the walk kept where it goes (_turn)
        want = act.yaw + math.atan2(act.strafe, act.forward)
        step = (want - act.yaw + math.pi) % (2 * math.pi) - math.pi
        step = max(-RUN_TURN_STEP, min(RUN_TURN_STEP, step))
        mag = min(1.0, math.hypot(act.forward, act.strafe))
        _turn(act, act.yaw + step)
        if abs((want - act.yaw + math.pi) % (2 * math.pi) - math.pi) < 0.05:
            act.forward, act.strafe = mag, 0.0              # (facing the run: full ahead, sprint can run)
    if he is not None:
        off = abs((math.atan2(he.y - me.pos.y, he.x - me.pos.x) - act.yaw + math.pi) % (2 * math.pi) - math.pi)
        if off > RUN_BACK:
            act.pitch = RUN_LOOK_DOWN                       # (its back to him: the head down)
    if goal[0] != GOAL or not isinstance(goal[1], Vec):
        return
    if now - st["last_seen"] < RUN_SEEN_MOVE:
        act.crouch = False                                  # (in his sight: run, never stop or crawl)
        return
    if (me.pos - goal[1]).flat() < RUN_AT:
        act.crouch = True
        act.equipment = act.ability = act.equipment and me.equipment == "active_camo"
        act.forward, act.strafe = act.forward * 0.3, act.strafe * 0.3
        return
    unseen = now - st["last_seen"] > RUN_UNSEEN_S
    if unseen and he is not None and (he - me.pos).flat() < RUN_CROUCH_NEAR and _thin(bot, me):
        act.crouch = True                                   # (off his motion tracker where cover is thin)
        act.equipment = act.ability = act.equipment and me.equipment == "active_camo"
    else:
        act.crouch = False


def _thin(bot, me):
    try:
        import numpy as np
        cs = bot.T().cover_spots
        return int((np.hypot(cs[:, 0] - me.pos.x, cs[:, 1] - me.pos.y) < RUN_DENSE_R).sum()) < RUN_THIN
    except Exception:
        return False


def runner_ability(bot, k, me, x):
    """Its armor ability by the owner's words: (kind, how, point, hold s, why), False (not now), or None (the usual
    rules)."""
    if not runner_on(bot):
        return None
    st = bot.__dict__.get("_run") or {}
    now = st.get("t") or 0.0
    goal, arg = bot.goal
    to = arg if goal == GOAL and isinstance(arg, Vec) else None
    at_spot = to is not None and (me.pos - to).flat() < RUN_AT
    seen = x.get("seen") or []
    spotted = bool(seen) or now - st.get("last_seen", -99.0) < RUN_HIT_S
    moving = to is not None and not at_spot and (spotted or st.get("mode") == "relocate")
    if k == "sprint":
        if shoots_back(bot):
            return False                            # (v9: sprint lowers the gun)
        return (k, "self", None, 4.0, "runner: sprint away") if moving else False
    if k == "evade":
        return (k, "dash", to, 0.1, "runner: evade away") if moving and spotted else False
    if k == "active_camo":
        known = x.get("push_at") is not None and (x["push_at"] - me.pos).flat() < 20.0
        broken = not seen and now - st.get("last_seen", -99.0) > 0.5
        near = to is not None and (me.pos - to).flat() < 2.0
        return (k, "self", None, 10.0, "runner: camo in a corner") if (known and broken and near) else False
    if k == "hologram":
        return (k, "aim", seen[0].pos, 0.1, "runner: a hologram at him") if seen else False
    if k == "jetpack":
        up = to is not None and to.z - me.pos.z > 1.5 and st.get("mode") == "relocate"
        return (k, "self", None, 1.0, "runner: up a floor") if up else False
    if k == "armor_lock":
        nade = x.get("nade")
        return (k, "self", None, 1.5, "runner: lock, a grenade") if nade is not None and (nade - me.pos).flat() < 2.5 \
            else False
    return None


# --- (v5) survive in the shadow --------------------------------------------------------------------------------------
SV_ONE_SHOT = 0.05                  # odds.ONE_SHOT


def shadow_survive(bot, now, me, snap, scores, seen):
    """(v5, the owner: survive as a way to observe them, "so we can tie this to when they should chose this over
    retreating or fighting") Fighting Experimental (its runner switch off), on foot, a man on it (in view, or his round in
    the last RUN_HIT_S): what survive would score beside fight and retreat, written to its think's flags (the trace's
    think rows; tools/observer.py prints them) and nothing else: it still does as its rules say. Version 0, to be
    weighed against what came next in his traces (died, killed, lived):
    2 x its shield gone + his shield left + 1 one shot against a man with a shield + 0.8 under the odds break-off line.
    Flags: survive (the score), sv_mine / sv_his (the shields), sv_odds (Bot.last_odds), sv_top (it would win)."""
    if RUNNER or not profiles.fixed_experimental(bot.p) or me.vehicle not in (None, -1):
        return None
    hit = getattr(bot.per, "attacker_id", None)
    hit_on = hit is not None and now - getattr(bot.per, "attacker_t", -9.0) < RUN_HIT_S
    men = [snap.player(k) for k in seen if isinstance(k, int)] or ([snap.player(hit)] if hit_on else [])
    men = [e for e in men if e is not None and e.alive]
    if not men:
        return None
    him = min(men, key=lambda e: (e.pos - me.pos).flat())
    mine, his = max(0.0, min(1.0, me.shield)), max(0.0, min(1.0, him.shield))
    o = getattr(bot, "last_odds", None)
    v = 2.0 * (1.0 - mine) + his + (1.0 if mine <= SV_ONE_SHOT and his > SV_ONE_SHOT else 0.0)         + (0.8 if o is not None and o < 0.6 else 0.0)
    top = v > max(scores.values(), default=0.0)
    flags = getattr(bot, "last_flags", None)
    if isinstance(flags, dict):
        flags.update(survive=round(v, 2), sv_mine=round(mine, 2), sv_his=round(his, 2), sv_odds=o, sv_top=top)
    return v
