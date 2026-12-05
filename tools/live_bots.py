"""Run the brain on a live MCC game: every bot botcore.dll drives gets a Bot + its team's Director.

usage: python -I live_bots.py [seconds] [--tier T[,T..]] [--personality P[,P..]] [--quiet] [--trace FILE]
Tiers: novice average strong top demon blind tactician mythic (or scaling). Lists are dealt out to bots in order (cycling).
Needs botcore.dll injected and bots made with `botctl.py add_bot` (or adopted). Ctrl+C or the time
limit stops it; bots are left standing still.
"""
import argparse
import json
import math
import os
import random
import re
import struct
import sys
import threading
import time

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from brain.core import Vec, PlayerState, Snapshot, FlagState  # noqa: E402
from brain.tracefmt import (Everyone, blitz_rows, call_lines, crosshair, meta_line, seat_of,  # noqa: E402
                            think_line)
from brain.maps import get_map, terrain as map_terrain, save_learned, grow as map_grow, swap as map_swap, set_mode  # noqa: E402
from brain.bot import Bot  # noqa: E402
import air_kills  # noqa: E402  (custom, Nov 24: the aircraft hold fire's kill count)
from brain import bot as botmod  # noqa: E402
from brain import vehicles as V  # noqa: E402
from brain.director import Director  # noqa: E402
from brain.loadouts import Palette, liked_guns, record_death, want_slot  # noqa: E402
from brain.profiles import make_profile, roll_squad_style  # noqa: E402
from brain import looks  # noqa: E402
from brain import scaling  # noqa: E402
from brain import nade  # noqa: E402
from brain.live import Live, LiveH2, LiveH3, LiveReach, LiveODST, LiveH4F, WEAPON_ALIAS  # noqa: E402
from brain.invasion import layout as invasion_layout, Watch, clear_barriers, honor_spawn, honor_spawns, \
    ally_spot as invasion_ally_spot, mate_clear as invasion_mate_clear, SPAWN_CLEAR, label_spawn, label_pick, \
    inv_vehicles  # noqa: E402
from brain.modes import Watch as ModeWatch, OBJECT_MODES, mode_of, stands_by_spawn, spawn_bases  # noqa: E402
import botctl  # noqa: E402

HZ = 30
EARLY_SEND = True   # (custom, Dec 5: 2c) each bot's command out when its own think ends (think_job), not after the pass
PLAN_MIN_S, PLAN_MAX_S = 0.008, 0.015   # (custom, Dec 5: fix 1) the planner's time after a pass's commands (Planner.run:
#                                         a relocate pick is about 13 steps, its largest 16 ms at the median: two a pass)
GAME_HZ = 60.0   # (custom, Nov 21) the game's ticks a second (botcore's tick count: 60.0 measured over a Reach match)
MAX_DT = 4 / HZ      # the longest step the bots think with: a longer gap (a hitch) is not made up in one step
PAUSE_TICKS = 9      # loop passes (0.3 s) with botcore's game tick standing still: the game is paused


MAP = None   # set in main() from --map


def place_ok(p):
    """A place some map has: three finite numbers, none 100,000 u out or more."""
    return p is not None and len(p) == 3 and all(isinstance(c, (int, float)) and math.isfinite(c) and abs(c) < 1e5 for c in p)


def start_mode(game, live):
    """The match's mode as the start can read it, for its teleporters (brain/maps.py set_mode): CTF by the engine (as the
    snapshot reads it), the other objective modes by brain/modes.py mode_of (its aliases: Dominion is territories), else
    None (Slayer and the rest)."""
    from brain.modes import ALIAS
    try:
        if hasattr(live, "engine") and live.engine() == 1:
            return "ctf"
    except Exception:
        pass
    mode = mode_of(game, live)
    return ALIAS.get(mode, mode)


def mode_teleporters(m, game, live):
    """(custom, Nov 7) only the teleporters this mode has, before the nav is built (Gore Valley's Dominion pads held three
    bots 60 s in Slayer)."""
    mode = start_mode(game, live)
    left = set_mode(m, mode)
    if left:
        print(f"teleporters: {len(left)} not in {mode or 'this mode'} (gametype labels), left out of the nav", flush=True)


def think_order(bots, n):
    """The bots in the order they think and send their sticks on pass n: the teams interleaved, the first team swapping
    every pass. In index order team 1 (players 7-12) always acted last on the pass's snapshot (passes a median 35 ms,
    p90 109 ms), live B21-B28 / S14 it did worse on both maps in both roles (tools/test_team_fair.py)."""
    teams = {}
    for index, b in bots.items():
        teams.setdefault(getattr(b, "game_team", getattr(b, "team", 0)), []).append((index, b))
    keys = sorted(teams, reverse=bool(n % 2))
    out = []
    for k in range(max((len(v) for v in teams.values()), default=0)):
        out += [teams[t][k] for t in keys if k < len(teams[t])]
    return out


def pack_leader_name(path=None):
    """(custom, Nov 29, the owner: a Packhunter follows "Just me, or other Demons and nobles") the owner's gamertag from
    user/pack_leader.txt (local, never committed: .gitignore user/), lower case; "" (any person on its team) without it."""
    path = path or os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "user", "pack_leader.txt")
    try:
        with open(path, encoding="utf-8", errors="replace") as f:
            return f.read().strip().lower()
    except OSError:
        return ""


def roster_pick(styles, tiers, dealt, team):
    """(style, tier) for a team's next bot: dealt round-robin within its team, so the rosters mirror (over all bots by
    join order team 0 got rusher..grudger and team 1 sniper..spammer, its tiers shifted: tools/test_team_fair.py)."""
    k = dealt.get(team, 0)
    dealt[team] = k + 1
    return styles[k % len(styles)], tiers[k % len(tiers)]


# (custom, Nov 23, the owner on 8v8: "The bots play really bad in 8v8 and idk why, Almost unplayable", "Bug reports also
# show cosmic playing slow"; then "Yes, do it") the bots think one after another, so a pass is all their thinks added
# up (8v8 Forge World CTF 20261123-190955: passes 153 ms median, Cosmic's think 33 ms, 86 at the 90th percentile). A
# bot with nothing on (full_rate False) thinks every other pass, its last command standing in between (botcore applies a
# slot's last command each game tick until the next); the rest every pass
THINK_HALF = True
# (custom, Nov 23, the owner: "Can we keep these thinking updates separate from the two modes 8v8 and 4v4?") only in
# matches of this many players or more (8v8, Big Team): 4v4 thinks every pass as before
THINK_HALF_PLAYERS = 12
THINK_KNOWN_S = 3.0      # s: an enemy seen or on radar this lately keeps a bot at full rate (an angle held, a corner)
THINK_HURT_S = 2.0       # s: ... as does damage taken this lately
HALF_NOTES = ("edge", "jump", "step", "lift", "cannon", "unstuck", "wall", "drop", "ledge", "corner", "grenade")
FULL_ROLES = ("drive", "ride", "board", "ferry", "driver_wait")


def think_half_on(snap):
    """Is THINK_HALF on for this match: THINK_HALF_PLAYERS or more players in it (8v8; 4v4 never)."""
    return THINK_HALF and len(getattr(snap, "players", ()) or ()) >= THINK_HALF_PLAYERS


def full_rate(b, me, now):
    """Does this bot think every pass (THINK_HALF)? In or getting into a vehicle, carrying, fighting, a jump or a lift
    under way, hurt lately, an enemy known lately, or its last think at an edge, a wall, a jump or a corner (HALF_NOTES):
    everything but a plain walk with nobody about."""
    if me.vehicle not in (None, -1) or me.has_flag:
        return True
    goal = (getattr(b, "goal", None) or ("",))[0]
    if goal in ("fight", "board", "vehicle") or getattr(getattr(b, "order", None), "role", None) in FULL_ROLES:
        return True
    if now < getattr(b, "jump_until", 0.0) or getattr(b, "lift_ride", None) or getattr(b, "cannon_ride", None):
        return True
    per = getattr(b, "per", None)
    if per is not None:
        if any(now - t < THINK_HURT_S for t, _ in getattr(per, "losses", ()) or ()):
            return True
        if any(now - bl.t < THINK_KNOWN_S and bl.source in ("eyes", "radar")
               for bl in (getattr(per, "beliefs", None) or {}).values()):
            return True
    return any(k in n for n in (getattr(b, "notes", None) or ()) for k in HALF_NOTES)


FIELD_HELPERS = True     # (custom, Nov 23) route searches on helper processes (tools/field_pool.py)
# (custom, Nov 23, the owner: "Yes, start the port") the bots' thinking on several threads (brain/threads.py, upstream
# 0.3.0's): only where Python runs without its one-core lock (the free-threaded 3.14t: with the lock, threads only slow
# the brain). PPG_THINK_THREADS: a count, 0 off; else Auto, half the PC's threads, 2 to 6 (upstream's), never past the PC's
# threads less one
THINK_AUTO_MIN, THINK_AUTO_MAX = 2, 6


def gil_on():
    f = getattr(sys, "_is_gil_enabled", None)
    return True if f is None else bool(f())


def think_threads(cpus=None, gil=None, env=None):
    """How many threads the bots think on: 0 or 1 = one (the old loop)."""
    n = (os.cpu_count() if cpus is None else cpus) or 4
    env = os.environ.get("PPG_THINK_THREADS") if env is None else env
    want = None
    if env not in (None, ""):
        try:
            want = int(env)
        except ValueError:
            want = None
    if gil_on() if gil is None else gil:
        return 0 if want is None or want <= 1 else min(want, n - 1)
    if want is not None:
        return max(0, min(want, n - 1))
    return min(n - 1, max(THINK_AUTO_MIN, min(THINK_AUTO_MAX, n // 2)))   # (the game keeps one at least)


def prefetch_routes(T, bots, snap):
    """(custom, Nov 23) Ask the route-search helpers ahead (Terrain.prefetch) for the fields each bot on foot will likely
    walk this pass: to its goal's point (a man's place for a fight or a hunt on him) and its order's point."""
    for index, b in bots.items():
        me = snap.player(index)
        if me is None or not me.alive or me.vehicle not in (None, -1):
            continue
        pts = []
        goal = getattr(b, "goal", None) or (None, None)
        g = goal[1] if len(goal) > 1 else None
        if isinstance(g, Vec):
            pts.append(g)
        elif isinstance(g, int):
            p = snap.player(g)
            if p is not None and p.alive:
                pts.append(p.pos)
        op = getattr(getattr(b, "order", None), "point", None)
        if isinstance(op, Vec) and all(op is not q for q in pts):
            pts.append(op)
        jump = b.nav_jumps() if hasattr(b, "nav_jumps") else False
        for q in pts:
            if (q - me.pos).flat() > 2.5:
                T.prefetch(me.pos, q, jump=jump, human=True, safe=me.has_flag)


def fixed_targets(m, snap):
    """(custom, Nov 23) The places bots go that never move (Terrain.pin_targets), most wanted first: the flag stands and
    returns, the objectives' goals and zones (the hill), the power positions, the reachable power items."""
    out = []
    for f in list((m.get("returns") or {}).values()) + list((m.get("flags") or {}).values()):
        out.append(f)
    for goals in (getattr(snap, "obj_goals", None) or {}).values():
        out += list(goals)
    out += [z for z, _, _ in (getattr(snap, "obj_zones", None) or [])]
    if getattr(snap, "hill", None) is not None:
        out.append(snap.hill)
    out += list(m.get("positions") or [])
    out += [it["pos"] for it in m.get("items") or [] if it.get("reachable", True) and it.get("value", 0) >= 0.5]
    seen, keep = [], []
    for p in out:
        if isinstance(p, Vec) and not any((p - q).flat() < 1.0 and abs(p.z - q.z) < 1.0 for q in seen):
            seen.append(p)
            keep.append(p)
    return keep


ABOVE_NORMAL_PRIORITY_CLASS = 0x00008000


def raise_priority():
    """(custom, Nov 23, the owner: "Do 1 and 4 through completion") The brain's process at Windows' above-normal
    priority: its one busy thread is not kept waiting by the PC's ordinary programs (the game itself is never starved:
    not high). Never stops the bots: a failure is printed."""
    if os.name != "nt":
        return False
    try:
        import ctypes
        from ctypes import wintypes
        k = ctypes.WinDLL("kernel32", use_last_error=True)
        k.GetCurrentProcess.restype = wintypes.HANDLE          # (the pseudo handle -1: 64 bits, not a C int's 32)
        k.SetPriorityClass.argtypes = (wintypes.HANDLE, wintypes.DWORD)
        k.SetPriorityClass.restype = wintypes.BOOL
        ok = bool(k.SetPriorityClass(k.GetCurrentProcess(), ABOVE_NORMAL_PRIORITY_CLASS))
        print(f"brain priority: {'above normal' if ok else 'not raised'}", flush=True)
        return ok
    except Exception as e:
        print(f"brain priority not raised: {type(e).__name__}: {e}", flush=True)
        return False


def think_dt(elapsed):
    """The time step the bots think with: the real time since the last pass, so turning, aiming and moving keep their
    real-time speeds on a PC that needs longer than 1/HZ for a pass; never under 1/HZ (a pass that came early or the
    first one), never over MAX_DT."""
    return min(MAX_DT, max(1 / HZ, elapsed))


# The in-game low performance warning (upstream 0.3.0's note #47, build 20261118-2107: a see-through card with a red
# outline, only when the bots are badly behind), by our own check (custom, Nov 24, the owner: not his
# tools/bot_capacity.py): the median pass of the last SPEED_EVERY over HORRIBLE_SLOTS slots (66 ms: the bots thinking
# 15 times a second or fewer) HORRIBLE_NOTES checks in a row (about 6 s), then again at most every WARN_AGAIN_S while it
# lasts. A "!" title is the overlay's warning style; an overlay without that card shows it as a plain notice
SLOT_MS, SPEED_EVERY = 1000.0 / HZ, 2 * HZ
HORRIBLE_SLOTS, HORRIBLE_NOTES, WARN_AGAIN_S = 2.0, 3, 120.0
WARN = dict(run=0, at=-1e9)
WARN_TEXT = ("!BOT PERFORMANCE LOW", "Your PC can't keep up with this many bots. Use fewer bots or a smaller map.")


def speed_note(pass_ms, now, warn=None):
    """pass_ms: this match's pass times (ms) since the last check, its own list (PERF's is emptied by each world row);
    every SPEED_EVERY of them judged and cleared. -> True when the warning went out. Reports only: the bots think the
    same, and a failure here never fails a pass."""
    if len(pass_ms) < SPEED_EVERY:
        return False
    try:
        last = sorted(pass_ms[-SPEED_EVERY:])
        del pass_ms[:]
        WARN["run"] = WARN["run"] + 1 if last[len(last) // 2] > SLOT_MS * HORRIBLE_SLOTS else 0
        if warn is not None and WARN["run"] >= HORRIBLE_NOTES and now - WARN["at"] >= WARN_AGAIN_S:
            WARN["at"] = now
            warn(*WARN_TEXT)
            print(f"{now:6.1f}s warning shown: bots thinking at half speed or less for {WARN['run']} checks", flush=True)
            return True
    except Exception:
        pass
    return False


# the games where a bot's crouch press reaches the game (CE: botcore UC_CROUCH; Halo 3: maps/_inputs/h3.json "crouch";
# Halo 4: h4f.cpp action +0x08 bit 0; Reach: maps/_inputs/reach.json "crouch", +0x08 bit 0, decoded live Dec 4); in
# Halo 2 and H2A it is not decoded, so their bots always stand
BOT_CROUCH = ("ce", "h3", "h4", "reach")
# (custom, Dec 4) Reach's bots crouch for real now (the owner: every bot, "fix flicker first"): their crouch changes only
# once the brain has wanted the change STEADY_THINKS thinks running, and a crouch is held STEADY_HOLD_S at least. Half
# or more of the brain's crouch presses were one think long under every goal (fight 63%, retreat 48%, item 58%, last
# 60 Reach traces Nov 28 - Dec 4: crouch cells' and cover's edges, the kill's roll), never seen in Reach till now
STEADY_GAMES, STEADY_THINKS, STEADY_HOLD_S = ("reach",), 2, 0.3


def steady_crouch(st, now, want):
    """A bot's crouch this think from what its brain wants (st: its own state dict, kept between thinks): it changes
    after STEADY_THINKS thinks wanting the change, and stays down STEADY_HOLD_S at least once down."""
    on = st.get("on", False)
    if want == on:
        st["n"] = 0
        return on
    st["n"] = st.get("n", 0) + 1
    if st["n"] >= STEADY_THINKS and (not on or now - st.get("since", now) >= STEADY_HOLD_S):
        st.update(on=want, since=now, n=0)
    return st.get("on", False)


def horn_call(now, players, vehicles, person, horn):
    """{vehicle handle: bot id or None} the person's horn calls this tick (requested Nov 6: aimed at a bot, the horn
    calls it in): a press at the wheel (not a gun seat) picks the teammate bot on foot nearest the person's view line
    within HORN_CONE and HORN_R (None: nobody there, director.honk_orders takes the nearest), and the call holds
    HORN_HOLD s or until the person leaves the wheel. horn: botctl.owner_horn (None: not decoded here)."""
    p = next((q for q in players if q.id == person and q.alive), None)
    v = next((x for x in vehicles if p is not None and x["handle"] == p.vehicle), None)
    at_wheel = v is not None and not p.gunner_seat
    if at_wheel and horn and not HORN["down"]:
        cands = []
        for q in players:
            if q.is_bot and q.alive and q.team == p.team and q.vehicle == -1:
                d = math.hypot(q.pos.x - p.pos.x, q.pos.y - p.pos.y)
                off = abs((math.atan2(q.pos.y - p.pos.y, q.pos.x - p.pos.x) - p.yaw + math.pi) % (2 * math.pi) - math.pi)
                if 0.5 < d < HORN_R and off < HORN_CONE:
                    cands.append((off, d, q.id))
        HORN["call"] = (v["handle"], min(cands)[2] if cands else None, now + HORN_HOLD)
    HORN["down"] = bool(horn)
    c = HORN["call"]
    if c is None or not at_wheel or c[0] != v["handle"] or now > c[2]:
        HORN["call"] = None if c is not None and (not at_wheel or now > c[2]) else c
        return {}
    return {c[0]: c[1]}


VEL_T = {}     # (custom, Nov 21) each player's last game-time velocity (snapshot's vel_t), kept over a read of one tick


def snapshot(live, now, prev, bot_ids, crouch=(), person_crouch=False, person_horn=None, read_dt=None):
    """crouch: the bots crouching (their last command); person_crouch: the person holds his crouch key (the games read
    no stance: crouched heads were shot over at standing height). ponytail: with more people on the machine's network
    the host's key is read for the first of them; their own stance needs the game's unit read."""
    players = []
    raw = live.players()
    person = min((d["index"] for d in raw if d["index"] not in bot_ids), default=None)
    live.raw = raw                                # this tick's, for the Invasion watcher's core reader
    live.units = {d["index"]: d["unit"] for d in raw if d.get("pos") is not None}   # this tick's, for unit_zoom
    flags = {}
    engine = live.engine() if hasattr(live, "engine") else 0
    # CTF only; none in Slayer (H3 finds them by the stands: a gun dropped on a stand in Slayer became a "flag" the
    # player carried and the team ran flag plays, Cyberdyne); never in Oddball / King (the carried ball read as a flag).
    # Only CTF's engine (1): Halo 3 Territories (engine 6) read a gun on a CTF stand as a flag and played CTF
    # (Construct)
    on = engine == 1
    if on and "forge" in MAP["base"] and not MAP.get("forge_stands") and hasattr(live, "loose_flags"):
        # a Forge canvas's variant (Forge World; Halo 4's, H2A's) has stands of its own, not the blank canvas's in the
        # export (Paradiso CTF played as Slayer): where its flags lie at the start, each to the team that spawned
        # nearest
        at = [(d["team"], Vec(*d["pos"])) for d in raw if d.get("pos") is not None]
        if at and "forge_spawn_at" not in MAP:
            MAP["forge_spawn_at"] = at                   # (the teams where they spawned: One Flag's other base)
        try:
            stands = stands_by_spawn([Vec(*q) for q in live.loose_flags()], at)
        except Exception:
            stands = {}
        if len(stands) >= 2 or (stands and now > 10.0):
            # (custom, Nov 18, Forge World One Flag "TU ONE FLAG CTF (4-10)", 20261118-205428: one flag, so one stand;
            # the director's every tick failed on the other team's missing stand from 10.7 s, KeyError 1, and the bots
            # froze) a team without a stand gets where its players spawned
            for t, q in spawn_bases(MAP.get("forge_spawn_at") or at).items():
                stands.setdefault(t, q)
            MAP["flags"], MAP["forge_stands"] = stands, True
            print(f"Forge CTF stands: {stands}", flush=True)
    found = live.flags(raw, stands=MAP["flags"] if on else None)
    if getattr(live, "live_stands", None):
        # stands riding vehicles (Halo 3 Sandtrap: on the Elephants): every home and capture point where they are now;
        # the map's own flag returns lie at its static stands, so a team on a vehicle captures at the one riding with it
        MAP["flags"].update(live.live_stands)
        rets = MAP.setdefault("returns", {})
        for t in live.live_stands:
            rets.pop(t, None)
        rets.update(getattr(live, "live_returns", {}))
    for f in found:
        home = MAP["flags"][f.get("stand", f["team"])]      # its own stand (One Flag: not its the player's side)
        pos = Vec(*f["pos"])
        state = "carried" if f["carrier"] is not None else ("home" if (pos - home).flat() < 1.0 else "dropped")
        flags[f["team"]] = FlagState(f["team"], home, pos, state, f["carrier"] if f["carrier"] is not None else -1)
    carriers = {f.carrier for f in flags.values()}
    for d in raw:
        alive = d["pos"] is not None
        if alive and not place_ok(d["pos"]):
            # a place no map has (NaN, or millions of units out: a tick read mid-change, Forge) is his last good one:
            # the 2 million unit belief it made built an 11 million sample sight line and the brain died of memory
            q = prev.get(d["index"])
            alive = q is not None
            d["pos"] = (q.x, q.y, q.z) if alive else None
        pos = Vec(*d["pos"]) if alive else prev.get(d["index"], Vec())
        vel = Vec()
        vel_t = None
        if alive and d["index"] in prev:
            q = prev[d["index"]]
            vel = Vec((pos.x - q.x) * HZ, (pos.y - q.y) * HZ, (pos.z - q.z) * HZ)
            # (custom, Nov 21) the move over the game time between the reads (read_dt, from botcore's tick count): x HZ
            # took every gap for 1/30 s, but the loop runs 34 ms median, 77 ms p90 (2.3x his speed), and two reads of
            # one game tick gave 0. Noble's lead reads this one (brain/bot.py lead_ray); a read of the same tick keeps
            # the last
            if read_dt is not None and read_dt > 0:
                vel_t = (pos - q) * (1.0 / read_dt)
            elif read_dt == 0:
                vel_t = VEL_T.get(d["index"])
        if vel_t is not None and vel_t.length() <= 30.0:
            VEL_T[d["index"]] = vel_t
        else:
            VEL_T.pop(d["index"], None)
            vel_t = None
        fx, fy, fz = d["aim"] or (1.0, 0.0, 0.0)
        on = d.get("ability_on", False)
        players.append(PlayerState(d["index"], d["team"], d["name"], pos, vel,
                                   math.atan2(fy, fx), math.atan2(fz, math.hypot(fx, fy)), alive,
                                   d["shield"], d["health"], d["weapon"], d.get("weapons", []), d.get("ammo", []), d.get("mag", []), d.get("vehicle", -1),
                                   has_flag=d["index"] in carriers,
                                   is_bot=d["index"] in bot_ids,
                                   crouching=alive and (d["index"] in crouch if d["index"] in bot_ids else
                                                        person_crouch and d["index"] == person),
                                   # armor ability / equipment (brain/live.py ability()); a running camo
                                   # ability hides him like the camo powerup does
                                   equipment=d.get("equipment", ""), ability_on=on,
                                   # the match's motion tracker setting for him (off in SWAT)
                                   tracker=d.get("tracker", True),
                                   head_pos=Vec(*d["head_pos"]) if d.get("head_pos") is not None else None,
                                   view_pos=Vec(*d["view_pos"]) if d.get("view_pos") is not None else None,
                                   camo_until=now + 0.3 if on and d.get("equipment") == "active_camo" else 0.0))
        players[-1].vel_t = vel_t
    bad = ability_misread(players, now)
    for p in players:
        if p.equipment in bad:
            p.ability_on, p.camo_until = False, 0.0      # (that kind's on-state only: its name and the rest stay)
    # a vehicle riding on another (Reach: a Warthog's gun, a Falcon's side guns are their own vehicles, positioned
    # relative to it): its riders count as the carrier's, and it is not a vehicle of its own in the list (its gunner
    # read as riding a separate "unknown" vehicle, so every manned Warthog looked gunner-less)
    objs = live.objects(getattr(live, "VEHICLE_TYPES", (1,)))   # (Halo 4: its giants too, the Mantis)
    parent_of = {}
    if hasattr(live, "object") and hasattr(live, "g"):
        for h, typ, path, pos in objs:
            try:
                # (each game's parent field: Halo 3's is +0x10, LiveH3.PARENT_AT; this read +0x14 in every game)
                par = struct.unpack("<I", live.g.read(live.object(h) + getattr(live, "PARENT_AT", 0x14), 4))[0]
            except Exception:
                continue
            if par != 0xFFFFFFFF:
                parent_of[h] = par
    # what rides on each vehicle names its variant and what its gunners shoot (a Reach Warthog's gauss gun, a Falcon's
    # side guns and which side is manned, the Forge Falcon's chin gun: brain/vehicles.TURRETS)
    name = {h: path.rsplit("\\", 1)[-1] for h, typ, path, pos in objs}
    guns = {}
    for h, par in parent_of.items():
        guns.setdefault(par, []).append(name.get(h, ""))
    for p in players:
        if p.vehicle in parent_of:
            p.turret = name.get(p.vehicle, "")
            p.vehicle, p.gunner_seat = parent_of[p.vehicle], True
    ridden = {p.vehicle for p in players if p.vehicle != -1}
    riders = {}
    for p in players:
        if p.vehicle != -1 and p.alive:
            riders[p.vehicle] = riders.get(p.vehicle, 0) + 1
    # riders / team: who is in it (a Warthog with only its driver wants a gunner: brain/vehicles.py)
    vehicles = [dict(handle=h, kind=V.variant(name[h], guns.get(h, ())), pos=pos, occupied=h in ridden,
                     riders=riders.get(h, 0), team=next((p.team for p in players if p.vehicle == h), -1),
                     fwd=vehicle_fwd(live, h), up=vehicle_fwd(live, h, 1),
                     gunner=any(getattr(p, "gunner_seat", False) and p.vehicle == h for p in players),
                     turrets=guns.get(h, []), manned=[p.turret for p in players if p.gunner_seat and p.vehicle == h and p.alive],
                     dead=vehicle_dead(live, h), left=vehicle_left(live, h))
                for h, typ, path, pos in objs if h not in parent_of and place_ok(pos)]   # (a NaN place, read as Forge spawns
    # or deletes one, crashed a tick walking a bot to it)
    if RIDE_ONLY:                              # a test match about one kind (a Falcon check): no other empty vehicles
        vehicles = [v for v in vehicles if v["occupied"] or any(k in v["kind"] for k in RIDE_ONLY)]
    # one on its side or roof is no ride (brain/vehicles.py upright), nor a wreck (usable): nobody is sent to it; its
    # riders keep it
    vehicles = [v for v in vehicles if v["occupied"] or V.usable(v)]
    if type(live) is LiveReach:
        # The turret object has the parent-relative mount position. Keep the chassis position
        # for perception and movement, and carry a separate origin for aiming the chaingun.
        mounts = {parent_of[h]: pos for h, _, _, pos in objs
                  if h in parent_of and name[h] == "warthog_chaingun"}
        origins = {v["handle"]: V.warthog_gun_origin(v, mounts[v["handle"]])
                   for v in vehicles if v["handle"] in mounts and V.kind_of(v["kind"]) == "warthog"}
        for p in players:
            if p.turret == "warthog_chaingun":
                p.turret_origin = origins.get(p.vehicle)
        # (custom, Nov 25) a Falcon side gun's too, by its own mount (vehicles.falcon_gun_origin): its gunner aimed from
        # the Falcon's middle and never hit
        side_guns = {(parent_of[h], name[h]): pos for h, _, _, pos in objs
                     if h in parent_of and name[h].startswith("falcon_side_gun")}
        by_handle = {v["handle"]: v for v in vehicles}
        for p in players:
            if p.turret.startswith("falcon_side_gun") and p.vehicle in by_handle:
                p.turret_origin = V.falcon_gun_origin(by_handle[p.vehicle], p.turret, side_guns.get((p.vehicle, p.turret)))
    elif getattr(live, "TAG_GAME", None) == "h4":
        origins = {v["handle"]: V.h4_warthog_gun_origin(v) for v in vehicles
                   if V.kind_of(v["kind"]) == "warthog" and "warthog_chaingun" in v["manned"]}
        for p in players:
            if p.turret == "warthog_chaingun":
                p.turret_origin = origins.get(p.vehicle)
    vpos = {v["handle"]: v["pos"] for v in vehicles}
    for p in players:                          # a rider's biped position does not follow the vehicle
        if p.vehicle in vpos:
            p.pos = Vec(*vpos[p.vehicle])
            # its speed from the vehicle's places too: the raw one is relative to the vehicle, so the diff above read
            # about -30x its map position, and every gunner aimed along one line through the map's origin and bots
            # led a driver to the far side of it; none on the boarding tick
            q = prev.get(p.id)
            p.vel = (Vec((p.pos.x - q.x) * HZ, (p.pos.y - q.y) * HZ, (p.pos.z - q.z) * HZ)
                     if q is not None and (p.pos - q).length() < 1.0 else Vec())
    if now - GROUND["t"] > 0.5 and hasattr(live, "ground_weapons"):
        GROUND["t"], GROUND["list"] = now, [(n, Vec(*q)) for n, q in live.ground_weapons()]
    elif now - GROUND["t"] > 0.5 and hasattr(live, "_learn"):
        # Halo 3 / Reach keep no tag names: scanning the weapons names each kind by the map
        # placement it lies on (LiveH3._learn); without it every gun read "unknown"
        GROUND["t"] = now
        GROUND["list"] = [(n, Vec(*q)) for h, typ, n, q in live.objects((2,)) if n != "unknown"]
    # a match without shields (Team SWAT, Snipers ...): every living player's shield has read 0 for 3 s; over as soon
    # as anyone shows one
    if not hasattr(live, "shields_at") or any(p.shield > 0.05 for p in players if p.alive):
        live.shields_at = now
    # honks (director.honk_orders): a person at the wheel who stopped within 8 u of a teammate bot on foot for 1.5 s.
    # ponytail: the horn itself is the crouch key in a vehicle, and Reach's crouch is not decoded yet (tools/
    # decode_buttons.py with the player); pulling up beside a bot stands in for it
    honks = []
    for p in players:
        v = next((x for x in vehicles if x["handle"] == p.vehicle), None)
        if p.is_bot or not p.alive or v is None or p.gunner_seat:
            HONK.pop(p.id, None)
            continue
        h = HONK.get(p.id)
        if h is None or h[0] != v["handle"] or math.dist(h[1], v["pos"]) > 0.3:
            HONK[p.id] = (v["handle"], v["pos"], now)
        elif now - h[2] >= 1.5 and any(q.is_bot and q.alive and q.team == p.team and q.vehicle == -1
                                       and math.dist((q.pos.x, q.pos.y, q.pos.z), v["pos"]) < 8.0
                                       for q in players):
            honks.append(v["handle"])
    honk_at = horn_call(now, players, vehicles, person, person_horn)
    for hv in honk_at:
        if hv not in honks:
            honks.append(hv)
    snap = Snapshot(now, players, flags, mode="ctf" if flags else "slayer", vehicles=vehicles, honks=honks,
                    honk_at=honk_at, ground_weapons=GROUND["list"], shieldless=now - live.shields_at > 3.0)
    if type(live).__name__ == "LiveH3":          # Halo 3's equipment out in the world (#9; Reach / H4 readers inherit
        try:                                     # LiveH3 but their object tables differ)
            snap.deployed = live.deployed(raw, now)
        except Exception:
            snap.deployed = []
    if getattr(live, "GRENADE_READ", False):     # (custom, Nov 18) Reach's live hand grenades (LiveReach.grenades), 10 a
        if now - NADES["t"] >= 0.1:              # second: a frag's flight and fuse are seconds long
            NADES["t"] = now
            try:
                NADES["list"] = live.grenades(now)
                if NADES["list"] and not NADES["told"]:
                    NADES["told"] = True
                    print(f"{now:6.1f}s grenades read live ({NADES['list'][0]['kind']})", flush=True)
            except Exception as e:               # (an object read raced the game: the next read tries again)
                NADES["list"] = []
                if not NADES["warned"]:
                    NADES["warned"] = True
                    print(f"grenade read: {type(e).__name__}: {e}", flush=True)
        snap.grenades = NADES["list"]
    if hasattr(live, "match_state") and now - MATCH["t"] > 0.5:      # score, the variant's limit, time left
        MATCH["t"] = now
        try:
            v = live.match_state(raw)
            MATCH["v"] = match_sane(v)             # at the match end the memory is reused: garbage scores
            if MATCH["v"] != v:
                why = "dropped" if MATCH["v"] is None else "limit" if MATCH["v"]["limit"] != v.get("limit") else "clock"
                match_note(now, why, f"match read {why}: read {v}, kept {MATCH['v']}")
        except Exception as e:
            MATCH["v"] = None
            match_note(now, "failed", f"match read failed: {e!r}")
    for d in raw:                                # every death is a point for the other team (Slayer): the
        if d["index"] in prev and d["pos"] is None:   # tally for games whose team scores are not decoded (H2)
            TALLY[1 - d["team"] % 2] = TALLY.get(1 - d["team"] % 2, 0) + 1
    if MATCH.get("v"):
        snap.score = MATCH["v"]["score"] or (dict(TALLY) if TEAMS and snap.mode == "slayer" else
                                             dict(CAPS) if TALLIED and snap.mode == "ctf" else snap.score)
        snap.score_limit, snap.time_left = MATCH["v"]["limit"], MATCH["v"]["time_left"]
        snap.score_live = bool(MATCH["v"]["score"])         # (custom, Nov 13: Land Grab, brain/modes.py score_read)
    if FIREFIGHT:                                # the Covenant are the enemy: they join as players
        for d in live.ai_units(raw):
            fx, fy, fz = d["aim"]
            players.append(PlayerState(d["index"], d["team"], "ai", Vec(*d["pos"]), Vec(),
                                       math.atan2(fy, fx), math.atan2(fz, math.hypot(fx, fy)), True,
                                       d["shield"], d["health"], d["weapon"]))
        snap.mode = "firefight"
    if engine == 4:                              # King of the Hill
        h = live.king_hill() or HILL.get("last")
        # (a King game always has a hill: a read that misses keeps the last one. Halo 3's comes from the host's HUD
        # waypoint, which the game hides while he stands in the hill: live Shrine 20261104-154714, 383 of 389 ticks
        # with him in it read no hill, so the match played as Slayer, 23.8-119.2 s)
        if h:
            HILL["last"] = h
            snap.mode, snap.hill, snap.hill_r = "king", Vec(*h[0]), h[1]
    elif engine == 3:                            # Oddball (the mode once a ball is found: a game without a ball
        b = next(iter(live.balls(raw)), None)    # reader plays Slayer, not runners to mid)
        if b:
            snap.mode = "oddball"
            snap.ball, snap.ball_carrier = Vec(*b["pos"]), b["carrier"]
            for p in players:
                p.has_flag = p.has_flag or p.id == b["carrier"]   # carries the objective: no shooting
    if TALLIED and snap.mode in ("king", "oddball") and not (MATCH.get("v") or {}).get("score"):
        snap.score = held_tally(snap, now)       # (not the kill tally set above: that is Slayer's; the limit is
                                                 # seconds: CE's reader turns its minutes into them, Halo 2 stores them)
                                                 # (upstream 0.3.0, build 20261114-1215; score_live stays the read's)
    return snap


def vehicle_fwd(live, handle, k=0):
    """A vehicle's forward vector, k=1 its up vector (the next one), or None where the read fails or the reader does not
    know where it is: bots then walk to its middle (brain/bot.py seat_point) and take it for standing. Where the
    reader knows the object's orientation (ORIENT_AT: Halo 4) from there; else the facing right after its position, as
    for units, and the up vector after that, taken only as a unit vector square to the facing (the engines' object
    layout; unread until the up was None in Reach, every vehicle "standing": bots got into the driver's seat of
    upturned ones)."""
    at = getattr(live, "ORIENT_AT", None)
    if at is None and getattr(live, "POS_AT", None) is None:
        return None
    try:
        o = live.object(handle)
        if not o:
            return None
        if at is not None:
            f, u = struct.unpack("<3f", live.g.read(o + at, 12)), struct.unpack("<3f", live.g.read(o + at + 12, 12))
            unit = all(0.95 < math.sqrt(sum(c * c for c in w)) < 1.05 for w in (f, u))
            if type(live) is Live and not (unit and abs(sum(a * b for a, b in zip(f, u))) < 0.15):
                return None      # (upstream 0.3.0, build 20261115-0215: CE's read checked before trusted, else the
            return u if k else f  # middle, as before; Halo 4's as before)
        f = struct.unpack("<3f", live.g.read(o + live.POS_AT + 12, 12))
        if not k:
            return f
        u = struct.unpack("<3f", live.g.read(o + live.POS_AT + 24, 12))
        n, dot = math.sqrt(sum(c * c for c in u)), sum(a * b for a, b in zip(f, u))
        return u if 0.95 < n < 1.05 and abs(dot) < 0.15 else None
    except Exception:
        return None


def vehicle_dead(live, handle):
    """A wreck (brain/live.py Live.vehicle_dead); False where the reader has none or the read fails."""
    try:
        return bool(live.vehicle_dead(handle)) if hasattr(live, "vehicle_dead") else False
    except Exception:
        return False




def ride_health(snap, p):
    """For brain/oob.py: False on foot, the health left of the vehicle he rides (0-1), True riding one unread."""
    if p.vehicle in (None, -1):
        return False
    v = next((x for x in snap.vehicles if x["handle"] == p.vehicle), None)
    left = v.get("left") if v else None
    return left if isinstance(left, (int, float)) and not isinstance(left, bool) else True


def vehicle_left(live, handle):
    """Its body field's health left (brain/live.py Live.vehicle_left), rounded for the trace; None where unread."""
    try:
        v = live.vehicle_left(handle) if hasattr(live, "vehicle_left") else None
        return round(v, 3) if v is not None and math.isfinite(v) else None
    except Exception:
        return None


GROUND = {"t": -1.0, "list": []}     # loose weapons, re-read twice a second
PICKUP_GAMES = ("ce", "h2", "h3", "reach", "h4")   # games where a bot's Use takes a gun (Bot.can_pickup, main)
MATCH = {"t": -1.0, "v": None}       # live.match_state(): score, limit, time left, twice a second
NADES = {"t": -1.0, "list": [], "told": False, "warned": False}   # live hand grenades (LiveReach.grenades), 10 a second


def match_sane(v):
    """(custom, Nov 13) live.match_state()'s read, each part judged on its own: scores out of range drop the whole read
    (None: at the match end the memory is reused, garbage scores); a limit out of 0..10000 reads 0 (not known) and a
    clock out of 0..24 h None, the scores kept. Before, any bad part dropped all: live Powerhouse Land Grab
    20261113-222752 read 0-0, limit 0, no clock from round 2 on (snapshot defaults) while the rounds went on scoring."""
    if not v or not isinstance(v.get("score"), dict):
        return None
    limit = v.get("limit") or 0
    limit = limit if 0 <= limit <= 10000 else 0
    left = v.get("time_left")
    left = left if left is None or 0.0 <= left <= 86400.0 else None
    score = dict(v["score"])
    # (custom, Nov 23) Reach's round games keep a team's score in the upper half of the word from round 2 (One Bomb
    # Launch Station 20261123-142103: {0: 65536, 1: 0} after team 0 took round 1, then every read dropped, the clock with
    # it, for the match's last 6 minutes): that half is the score
    top = max(500, 4 * limit)
    if any(x > 0xFFFF for x in score.values()) and all(
            0 <= x <= top or (x > 0xFFFF and (x >> 16) <= top and (x & 0xFFFF) <= top) for x in score.values()):
        score = {k: (x >> 16 if x > 0xFFFF else x) for k, x in score.items()}   # (both halves scores: not garbage)
    if not all(-50 <= x <= max(500, 4 * limit) for x in score.values()):
        # scores out of range (the match end reuses the memory: garbage): no scores, but the clock and limit kept, so a
        # round game's clock never goes with them
        if left is None:
            return None
        score = {}
    out = dict(v, score=score, limit=limit, time_left=left)
    return v if out == v else out


def match_note(now, key, text):
    """A match read kept in part or failed, printed to the brain's log the first 3 times for each kind (key): what
    round 2 of a multi-round Reach game reads (match_sane)."""
    seen = MATCH.setdefault("notes", {})
    seen[key] = seen.get(key, 0) + 1
    if seen[key] <= 3:
        print(f"{now:6.1f}s {text}", flush=True)
HILL = {}                            # "last": the last King hill read (centre, radius), kept through missed reads
HONK = {}                            # person id -> (vehicle, where it stopped, since when): the honk stand-in
# the person's horn (botctl.owner_horn) at the wheel: the bot his view is on (within HORN_CONE of his facing, HORN_R off)
# is called aboard, HORN_HOLD s (the director re-deals roles every pass); "down": the horn held last tick
HORN = {"down": False, "call": None}  # call: (vehicle, bot id or None, until)
HORN_CONE, HORN_R, HORN_HOLD = 0.26, 40.0, 10.0
RIDE_ONLY = None                     # test override (--ride-only): the empty vehicles bots may take, by kind
TALLY = {0: 0, 1: 0}                 # deaths counted as the other team's points (no score reader)
# (custom, Nov 24) the objective tallies below (held_tally, and CTF's captures) stand in only for the readers with no
# team score of their own: Halo: CE and Halo 2 (Live, LiveH2; set in main). Halo 3, ODST, Reach, Halo 4 and H2A play
# exactly as before, even on a tick whose score read is empty or dropped
TALLIED = False
# CTF captures counted from the flags where the game's score is not decoded (Halo: CE, Halo 2): a flag carried and next
# seen home, last carried within CAP_R of the other team's stand, is a capture (live Hang 'Em High, Nov 14: a capture
# read 0-0, so the bots never knew they led). CARRIED: each flag's last carried position (upstream 0.3.0, build
# 20261114-0323; the score uses them only where TALLIED)
CAPS, CARRIED, CAP_R = {0: 0, 1: 0}, {}, 4.0
HELD = {"t": None, "pts": {}}        # King / Oddball seconds per team where the score is not decoded (held_tally)
HELD_DZ = 2.5                        # u up or down that still counts as in the hill (brain/sim_modes.py ZONE_DZ)


def held_tally(snap, now):
    """King and Oddball points where the reader has no team score (Halo: CE, Halo 2): seconds a team was alone in the
    hill (its flat radius, HELD_DZ up or down: the sim's rule) or carried the ball. Before, the kill tally stood in and
    was held against the variant's limit (CE Team King: 2), so both teams played "the enemy is about to win" all match
    (live Hang 'Em High, Nov 14). {team: whole seconds}, every team on the field listed. (upstream 0.3.0, build
    20261114-1215)
    ponytail: team time, not the game's own count: Halo 2's HUD ran above it (Lockout Team King: 20-1 read 16-1, 25-19
    read 14-15) and below the players' summed time (36-2, 42-33); right leader and size of a lead, so the posture holds.
    Read Halo 2's team score from memory to replace it."""
    dt = 0.0 if HELD["t"] is None else max(0.0, min(1.0, now - HELD["t"]))
    HELD["t"] = now
    pts = HELD["pts"]
    for p in snap.players:
        pts.setdefault(p.team, 0.0)
    if snap.mode == "king" and snap.hill is not None:
        teams = {p.team for p in snap.players if p.alive and (p.pos - snap.hill).flat() <= snap.hill_r
                 and abs(p.pos.z - snap.hill.z) < HELD_DZ}
        if len(teams) == 1:
            k = teams.pop()
            pts[k] += dt
    elif snap.mode == "oddball" and snap.ball_carrier is not None:
        c = snap.player(snap.ball_carrier)
        if c is not None:
            pts[c.team] = pts.get(c.team, 0.0) + dt
    return {k: int(v) for k, v in pts.items()}


def unit_zoom(live, index):
    """The unit's desired zoom byte this tick (0xFF none, 0 first level, 1 second), where the game's offset is known
    (live.UNIT_ZOOM: CE, Halo 2, Halo 3), else None. In the trace as "uz" next to the zoom the brain asked (cmd bits
    12-13): the game takes a request on the next tick. Units: the reader's own, from this tick's snapshot."""
    off, units = getattr(live, "UNIT_ZOOM", None), getattr(live, "units", {})
    o = live.object(units[index]) if off is not None and index in units else None
    return live.g.read(o + off, 1)[0] if o else None
TEAMS = True                         # set in main(): False in free for all
FIREFIGHT = False                    # set in main: Reach Firefight (bots are the player's teammates)


def flag_events(directors, before, snap, now):
    """The announcer: a team hears at once when its flag is taken or dropped."""
    for team, f in snap.flags.items():
        if f.state == "carried":
            CARRIED[team] = f.pos                 # (upstream 0.3.0, build 20261114-0323: CE / Halo 2 captures, CAPS)
        was = before.get(team)
        d = directors.get(team)
        if not d or not was or was == f.state:
            continue
        if f.state == "carried":
            d.report(now, -1, "flag_taken", f.home)
        elif f.state == "dropped" and was == "carried":
            d.report(now, -1, "flag_dropped", f.pos)
        elif f.state == "home" and was == "carried":          # carried straight home: captured
            stand = snap.flags.get(1 - team)
            if stand is not None and team in CARRIED and (CARRIED[team] - stand.home).length() < CAP_R:
                CAPS[1 - team] = CAPS.get(1 - team, 0) + 1
            d.report(now, -1, "enemy_scored", f.home)
            if directors.get(1 - team):
                directors[1 - team].report(now, -1, "scored", f.home)
        elif f.state == "home" and was == "dropped":
            d.report(now, -1, "flag_returned", f.home)


def air_table(air, snap, teams):
    """(custom, Nov 24, the owner) The aircraft kills the bots get (snap.air_kills, Bot.air_hold): air's table after the
    destroyed and gone aircraft are dropped; None in free for all (each man his own team: no team's count to wait on)."""
    air.prune(snap)
    return air.table() if teams else None


def events(bots, directors, before, snap, now, air=None, record=False):
    """Game events the sim reports itself: who cracked whom, who died and where the killer is.
    Live we do not see the shooter, so we credit the bot that was fighting that player.
    (custom, Nov 24) air: the aircraft kill count (tools/air_kills.py), fed from these guesses only while the game's kill
    record is not (record False)."""
    for index, b in bots.items():
        me, was = snap.player(index), before.get(index)
        if not me or not was:
            continue
        d = next((d for d in directors.values() if index in d.bots), None)   # (team, side or its own: director_key)
        if was.alive and not me.alive:              # this bot just died
            kind, arg = b.goal
            killer = arg if kind == "fight" else None
            if killer is None and b.per.beliefs:
                killer = min(b.per.beliefs, key=lambda k: (b.per.beliefs[k].pos - was.pos).length())
            k = snap.player(killer) if isinstance(killer, int) else None
            if d and k:
                d.report(now, index, "died", k.pos, enemy=killer, killer_weak=k.shield <= 0, died_at=was.pos)
            if air is not None and not record and k:
                air.add(killer, me.team, snap, before)      # (custom, Nov 24: no kill record: the guess counts)
            b.on_death(killer)
        elif me.alive and b.goal[0] == "fight" and d:
            e, e_was = snap.player(b.goal[1]), before.get(b.goal[1])
            if e and e_was and e.alive and e_was.shield > 0 and e.shield <= 0:
                d.report(now, index, "one_shot" if e.health < 0.5 else "cracked", e.pos, enemy=e.id, busy=True)


EQUIPMENT_ALIAS = {"over_shield": "overshield", "active_camouflage": "camo",
                   "powerup_red": "overshield", "powerup_blue": "camo",   # (custom, Nov 23: Reach's, brain/maps.py
                   "powerup_yellow": "custom_powerup"}                     # POWER)


def item_name(path):
    """Tag path -> the brain's item name (maps.POWER names: rockets, sniper, overshield, ...)."""
    n = path.rsplit("\\", 1)[-1].replace(" ", "_")
    return EQUIPMENT_ALIAS.get(n, WEAPON_ALIAS.get(n, n))


# (custom, Nov 22, the owner on the brain's update rate: its passes 10-17% over 100 ms in his matches, shots fired after
# one hitting about 20 points less) each pass's time and each bot's think, summed up in the next world row (perf_row):
# [passes, median pass ms, slowest pass ms, passes over 100 ms, slowest pass's thinking ms, {bot: its slowest think ms}]
PERF = {"pass": [], "think_sum": [], "think": {}, "think_pass": 0.0}


def perf_row():
    p, ts = PERF["pass"], PERF["think_sum"]
    if not p:
        return None
    k = max(range(len(p)), key=p.__getitem__)
    row = [len(p), round(sorted(p)[len(p) // 2], 1), round(p[k], 1), sum(x > 100.0 for x in p),
           round(ts[k], 1) if k < len(ts) else None, {str(i): round(v, 1) for i, v in PERF["think"].items()}]
    PERF["pass"], PERF["think_sum"], PERF["think"] = [], [], {}
    return row


ITEM_NOT_HERE = float("inf")   # (custom, Nov 22) a director's item_up for a spawn this game type does not fill (item_check)
ITEM_EMPTY_AFTER = 5.0         # s past its respawn time with nothing there: not in this game type


def item_check(live, directors, bots, snap, now):
    """Power items: a team learns one is gone (taken, or not in this game type) when one of its
    bots is near the spawn and nothing of that kind lies there; its timer starts then, as for a
    player who walks up to an empty spawn. Halo 4's ordnance (custom, Nov 8; brain/maps.py ORDNANCE_GONE) is not timed
    back: a gun lying loose on its spot again (GROUND, no unit holds it) brings it back for both teams, as the game
    marks a drop for everyone."""
    loose = [(item_name(path), pos) for h, t, path, pos in live.objects((2, 3))]
    for i, it in enumerate(MAP["items"]):
        p = it["pos"]
        there = any(n == it["name"] and abs(q[0] - p.x) < 1.2 and abs(q[1] - p.y) < 1.2 and abs(q[2] - p.z) < 1.5
                    for n, q in loose)
        if there:
            if it.get("ordnance") and any(n == it["name"] and (q - p).flat() < 1.2 and abs(q.z - p.z) < 1.5
                                          for n, q in GROUND.get("list") or ()):
                for d in directors.values():
                    if d.item_up.get(i, 0.0) > now:
                        d.item_up[i] = 0.0
            for d in directors.values():
                up = d.item_up.get(i, 0.0)
                if up == ITEM_NOT_HERE or 0.0 < up <= now:
                    d.item_up[i] = 0.0                    # (here after all, or back on time: up, its next take timed anew)
            continue
        for d in directors.values():
            up = d.item_up.get(i, 0.0)
            if up > now:
                continue                                  # already counting down (or not in this game type)
            if up > 0.0:
                # (custom, Nov 22, the owner's "how did they have two empty weapon spots, They have ars and dmrs?") its
                # timer ran out and nothing lies there: a spawn this game type never fills (Asylum's .mvar places two
                # snipers and two shotguns; TU TEAM SLAYER DMR spawns none). Restarted, its timer sent a Demon onto the
                # empty sniper spot every 90 s all match (live 20261122-155713: 4 enemies 9% of their time on "item").
                # ITEM_EMPTY_AFTER s past its time it is not in this game type: no timer, no run, until a gun lies there
                if now >= up + ITEM_EMPTY_AFTER:
                    d.item_up[i] = ITEM_NOT_HERE
                    print(f"{now:6.1f}s {it['name']} at ({p.x:.1f}, {p.y:.1f}) still empty after its respawn time: "
                          f"not in this game type", flush=True)
                continue
            if any(snap.player(b.id) and snap.player(b.id).alive and      # (d.bots: its team)
                   (snap.player(b.id).pos - p).flat() < 25 for b in d.bots.values()):
                d.item_taken(i, now, it["respawn"])


def loadout_check(live, ask, bots, palette, state, snap, now, trace=None):
    """Loadouts (Reach, Halo 4, H2A; brain/loadouts.py): learn each slot's guns from the bots' spawns,
    record how each bot's life ended and, while it waits to respawn, ask for the slot that answers
    the problem it keeps meeting. ask(index, slot) -> True if botcore took the request."""
    for index, b in bots.items():
        me = snap.player(index)
        if not me:
            continue
        st = state.setdefault(index, dict(alive=False, born=None, asked=None))
        # (Invasion: each side its own slots, Palette.side; the round change swaps a team's side)
        pal = palette.side(("attack" if me.team == snap.inv_attackers else "defend") if snap.mode == "invasion" else None)
        if me.alive:
            if not st["alive"]:
                st["born"] = now
            elif st["born"] is not None and now - st["born"] > 1.0:   # a moment after the spawn
                b.slot, st["born"] = live.loadout(index), None
                pal.learn(b.slot, me.weapons, me.equipment)
        else:
            if st["alive"]:
                record_death(b, now, snap)
            team = [p.equipment for p in snap.players if p.team == me.team and p.id != index and p.alive and p.equipment]
            want = want_slot(b, pal, st["asked"] if st["asked"] is not None else getattr(b, "slot", None), now, team)
            if want:
                slot, why, n = want
                if ask(index, slot):
                    st["asked"] = slot
                    if trace:
                        trace.write(json.dumps(dict(t=round(now, 3), id=index, loadout=slot, why=why, n=n,
                                                    guns=pal.seen.get(slot))) + chr(10))
                else:
                    palette.off = pal.off = True
                    print(f"{now:6.1f}s loadouts off: botcore refused SET_LOADOUT (restart MCC to load s59 or newer)",
                          flush=True)
        st["alive"] = me.alive


def drivable(b, snap):
    """(custom, Nov 24, owner #46b) The vehicles a spawn's vehicle job may send bot b to: those its tier may drive
    (Bot.may_drive: a Demon, Noble or Mythic never at a Warthog's or a Mongoose's wheel) and no Wheelman of ours has
    called (Bot.wheel_yield). The errand is checked again where the bot takes it (Bot.decide), but a pick for a vehicle
    it may not drive would spawn it by that vehicle for nothing."""
    vs = snap.vehicles or ()
    if b is None or not hasattr(b, "may_drive"):
        return list(vs)
    return [v for v in vs if b.may_drive(v, snap) and not (hasattr(b, "wheel_yield") and b.wheel_yield(v))]


def spawn_check(send, bots, snap, now, state, spawns, watch, rng, T, trace=None, inv_veh=()):
    """Invasion respawns by the player's honor system (brain/invasion.py honor_spawn): while a bot is dead, where it will
    spawn, sent to botcore (send(index, x, y, z, yaw): botctl.spawn_at), which moves its new unit there. Picked once a
    death and again in a new phase; a spot behind a teammate is redone every half second (he moves), the pick redone if
    he is no longer out of the fight. Only with the sides known and half the players or more alive: a round's change
    leaves everyone dead for ~10 s with the old sides still read (match 211159, 457-467 s), and the round's opening
    spawn is the game's (it tells the new sides, invasion.Watch); a pick sent before that is called off (NaN: where the
    game puts it). watch.placed: the bots with a pick out (their spawns say nothing of the phase). A pick at a spawn
    kept for its vehicles (River in phases 2-3), or by a free Invasion vehicle of its side (inv_veh: invasion.inv_vehicles),
    gives the bot that vehicle as its errand (b.errand: handle, until). Phases 1-2: the picks lean to the territory
    short of its share of the team (invasion.spawn_offers: lanes). (upstream 0.3.0, build 20261118-1714; the vehicles
    offered are only those the bot's tier may drive: drivable, custom #46b)"""
    alive = sum(1 for p in snap.players if p.alive)
    # (not while a round's change is pending: invasion.Watch.round_wait_until, the half alive came while the rest were
    # still respawning and the picks by the old phase hid the new round, live Spire)
    ok = watch.sides_set and alive * 2 >= len(snap.players) and now >= getattr(watch, "round_wait_until", -1.0)
    zones = snap.inv_zones or []
    goal = Vec(sum(z.x for z in zones) / len(zones), sum(z.y for z in zones) / len(zones), sum(z.z for z in zones) / len(zones)) \
        if zones else None
    taken = [st["pick"]["pos"] for st in state.values() if st.get("pick")]
    for index, b in bots.items():
        me = snap.player(index)
        if not me:
            continue
        st = state.setdefault(index, {})
        if me.alive or not ok:
            if st.get("pick") and not me.alive:
                send(index, math.nan, math.nan, math.nan, 0.0)
            st.clear()
            continue
        side = "att" if me.team == snap.inv_attackers else "def"
        pick = st.get("pick")
        on_mate = pick is not None and pick["mate"] is not None
        if pick and st["phase"] == snap.inv_phase and not (on_mate and now - st["t"] >= 0.5):
            continue
        others = [q for q in taken if pick is None or q is not pick["pos"]]
        mate = snap.player(pick["mate"]) if on_mate and st["phase"] == snap.inv_phase else None
        spot = invasion_ally_spot(mate, snap.players, T, others) \
            if mate is not None and invasion_mate_clear(mate, snap.players, T) else None
        errands = {e[0] for k, o in bots.items() if k != index and (e := getattr(o, "errand", None)) and now < e[1]}
        lanes = list(zones) if snap.inv_phase in (1, 2) and len(zones) >= 2 else []
        new = dict(pick, pos=spot, yaw=mate.yaw) if spot is not None else \
            honor_spawn(spawns, snap.inv_phase, side, me, snap.players, rng, T, others, goal, drivable(b, snap), errands,
                        lanes, inv_veh)
        if new is None:
            continue
        # spawned for a free vehicle by its spawn (River's Warthog / Falcon, the High Trail Banshee): sent to it
        # (Bot.decide errand)
        b.errand = (new["ride"], now + 30.0) if new.get("ride") is not None else None
        send(index, new["pos"].x, new["pos"].y, new["pos"].z, new["yaw"])
        if trace and (pick is None or new["name"] != pick["name"]):
            trace.write(json.dumps(dict(t=round(now, 3), id=index, spawn=new["name"], side=side, phase=snap.inv_phase,
                                        at=[round(new["pos"].x, 2), round(new["pos"].y, 2), round(new["pos"].z, 2)])) + chr(10))
        if pick is not None:
            taken = [q for q in taken if q is not pick["pos"]]
        taken.append(new["pos"])
        st.update(pick=new, phase=snap.inv_phase, t=now)
    watch.placed = {index for index, st in state.items() if st.get("pick")}


def label_zone(inv, snap, index, watch=None, memo=None, rng=None, bots=None, now=0.0, T=None):
    """(x, y, z, yaw) of the labelled zone a dead bot respawns at on an Invasion map with labelled zones and no named
    spawns, facing the phase's objective, or None (no setup, no phase read yet, no zone for its side, or a round's change
    pending with the old sides still read: live Breakpoint Nov 14, the 15 picks of round 2's first second all went to
    round 1's sides): then the game's own zone. The phase and the sides are the Watch's (watch.phase / attackers): the
    snapshot's are only filled by Watch.update later in the tick. With rng (live): invasion.label_pick, a vehicle job
    first (only a vehicle its tier may drive: drivable), else a weighted pick, made once a death and phase and kept in
    memo (the bot's zone_state: cleared as it spawns) so it does not jump. Without rng: the zone nearest the phase's
    objective (invasion.label_spawn). memo["label"] marks a pick of ours (Watch.placed). (upstream 0.3.0, build
    20261118-1714)"""
    me = snap.player(index)
    phase = getattr(watch, "phase", None) or getattr(snap, "inv_phase", None)
    attackers = getattr(watch, "attackers", getattr(snap, "inv_attackers", -1))
    if memo is not None:
        memo.pop("label", None)
    if not inv or not inv.get("spawn_res") or me is None or not phase:
        return None
    if watch is not None and (not watch.sides_set or snap.time < getattr(watch, "round_wait_until", -1.0)):
        return None
    goal = inv.get("core") if phase == 3 else None
    pts = inv["phases"].get(phase) or []
    if goal is None and pts:
        goal = Vec(sum(q.x for q in pts) / len(pts), sum(q.y for q in pts) / len(pts), sum(q.z for q in pts) / len(pts))
    attacking = me.team == attackers
    if rng is None:
        z = label_spawn(inv, phase, attacking, goal)
    else:
        key = (phase, attacking)
        kept = (memo or {}).get("label_pick")
        if kept is not None and kept[0] == key:
            z, ride = kept[1], kept[2]
        else:
            errands = {e[0] for k, o in (bots or {}).items() if k != index and (e := getattr(o, "errand", None))
                       and now < e[1]}
            lanes = list(pts) if phase in (1, 2) and len(pts) >= 2 else []
            b = (bots or {}).get(index)
            o = label_pick(inv, phase, attacking, goal, rng, me, snap.players, T, lanes, drivable(b, snap), errands)
            z, ride = (o["pos"], o["ride"]) if o else (None, None)
            if memo is not None:
                memo["label_pick"] = (key, z, ride)
            if b is not None and ride is not None:
                b.errand = (ride, now + 30.0)     # (Bot.decide: it goes for that vehicle once in)
    if z is None:
        return None
    if memo is not None:
        memo["label"] = True
    return (z.x, z.y, z.z, math.atan2(goal.y - z.y, goal.x - z.x) if goal is not None else 0.0)


def zone_spawn_check(send, bots, snap, zone_of, state, rng, T, now, trace=None):
    """Invasion on a map with no Invasion setup of its own (a Forge map variant): a dead bot respawns in the zone the
    game gives it (zone_of(index): LiveReach.respawn_zone, the script's zone of its side and phase), within 2 u of the
    zone's centre on floor and clear of everyone; sent once a death and again when its zone moves (a new phase)."""
    taken = [st["at"] for st in state.values() if st.get("at")]
    for index in bots:
        me = snap.player(index)
        if not me:
            continue
        st = state.setdefault(index, {})
        if me.alive:
            st.clear()
            continue
        z = zone_of(index)
        if z is None or st.get("zone") == z[:3]:
            continue
        c = Vec(z[0], z[1], z[2])
        spot = c
        for k in range(16):
            r, a = (0.0, 0.0) if k == 0 else (rng.uniform(0.5, 2.0), rng.uniform(0.0, 2 * math.pi))
            p = Vec(c.x + r * math.cos(a), c.y + r * math.sin(a), c.z)
            if (T.ground_ok(p.x, p.y, p.z + 0.4, drop=1.0) and T.los(c, p)
                    and all((q.pos - p).flat() >= SPAWN_CLEAR for q in snap.players if q.alive)
                    and all((q - p).flat() >= SPAWN_CLEAR for q in taken if q is not st.get("at"))):
                spot = p
                break
        send(index, spot.x, spot.y, spot.z, z[3])
        if trace:
            trace.write(json.dumps(dict(t=round(now, 3), id=index, spawn="zone", side=None, phase=None,
                                        at=[round(spot.x, 2), round(spot.y, 2), round(spot.z, 2)])) + chr(10))
        taken = [q for q in taken if q is not st.get("at")] + [spot]
        st.update(zone=z[:3], at=spot)


def named(text, snap, director):
    """A commander's line with bot ids as the bots' names and people as "a player" (the report the model
    reads has no names, guide 10 section 6.6)."""
    def name(mt):
        k = mt.group(0)
        p = snap.player(int(k[1:])) if k.startswith("b") else None
        return p.name if p else ("a player" if k.startswith("human") else k)
    return re.sub(r"\b(?:b\d+|human\d+)\b", name, text)


def director_key(b, snap, ffa):
    """Whose director a bot plays under: its game team's; in free for all its own, except where brain/modes.py splits a
    free for all into two sides (Infection's survivors 0 and infected 1, Juggernaut's hunters 0 and the Juggernaut 1:
    snap.infected set, the sides' teams 0 / 1): that side's, so each side has a director and a commander (the player:
    the director in every mode; Infection lobbies have teams off, so its plays never ran)."""
    if not ffa:
        return b.game_team                      # the game's team: Green is not Red
    p = snap.player(b.id)
    return ("side", p.team) if snap.infected != -1 and p is not None else ("bot", b.id)


def regroup(directors, bots, snap, ffa, make):
    """This tick's directors by director_key: a key's director (re)made by make(key, members) when its members
    changed (a new bot, a survivor infected, a new Juggernaut), dropped when no bot has its key any more."""
    groups = {}
    for i, b in bots.items():
        groups.setdefault(director_key(b, snap, ffa), {})[i] = b
    for k in [k for k in directors if k not in groups]:
        del directors[k]
    for k, members in groups.items():
        if k not in directors or set(directors[k].bots) != set(members):
            directors[k] = make(k, members)
    return directors


def reach_name_dump(live, path):
    """Once a match (Reach): every UTF-16 text in each player's data (0x490 bytes) and in the match's 16 player
    configurations (game globals +0x2D8, 0xA0 each), with offsets, then the raw bytes: where the player's name
    and service tag sit and which copies a bot carries (the player: Reach bots showed their name and clan tag).
    Read only."""
    def texts(b):
        out, i = [], 0
        while i + 4 <= len(b):
            j = i
            while j + 1 < len(b) and 0x20 <= b[j] < 0x7F and b[j + 1] == 0:
                j += 2
            if j - i >= 4:                          # two characters or more
                out.append((i, b[i:j].decode("utf-16-le")))
                i = j
            else:
                i += 2
        return out
    base, mx, size = live._array(0x18)
    gg = live.g.u64(live._blk + 0x48)
    rows = [(f"player {i}", live.g.read(base + i * size, size)) for i in range(mx)]
    rows = [r for r in rows if r[1][0:2] != b"\0\0"]           # salt 0: a free slot
    rows += [(f"config {i}", live.g.read(gg + 0x2D8 + i * 0xA0, 0xA0)) for i in range(16)]
    with open(path, "w", encoding="utf-8") as f:
        f.writelines(f"{k}: " + "; ".join(f"+0x{o:X} {t!r}" for o, t in texts(b)) + "\n" for k, b in rows)
        f.writelines(f"{k} bytes {b.hex()}\n" for k, b in rows)


def aim_track(b, a, snap):
    """(custom, Dec 5) The player index this command's view tracks (Aim.track_for: made by this think's aim, on him),
    if he is alive in this snapshot, else -1. Sent with the command (botctl.act track): Reach's botcore carries the view
    along him until the next pass (shared.h hb_carry_tick)."""
    aim = getattr(b, "aim", None)
    tid = aim.track_for(a.yaw, a.pitch) if aim is not None and hasattr(aim, "track_for") else None
    if not isinstance(tid, int) or not 0 <= tid < 16:
        return -1
    p = snap.player(tid)
    return tid if p is not None and p.alive else -1


AIM_OWN_LEAD_S = 0.034   # s: (custom, Dec 5, 2b) the lead on a bot's own motion its aim takes (brain/bot.py DEMON_LEAD_S)
AIM_STEP_LEAD_S = 0.05   # s: ... on his, where the aim has no measured lead of its own (Aim.step's read lead)


def aim_ticks(b, snap):
    """(custom, Dec 5, 2b) The game tick a bot's aim was worked out for, for botctl.act: the snapshot's read tick
    (botcore's game_tick at the read's middle) and how far past it the aim led him (Noble's family: its measured lead,
    Bot.noble_lead_s; others Aim.step's 0.05 s) and its own motion, in ticks. Botcore catches the view up from there when
    the command comes (shared.h hb_carry_tick): what he and the bot moved while the brain thought."""
    rt = getattr(snap, "read_gt", None)
    if rt is None:
        return {}
    lead = getattr(getattr(b, "aim", None), "noble_lead", None)
    lead = AIM_STEP_LEAD_S if lead is None else lead
    return dict(read_tick=rt, lead_t=round(lead * GAME_HZ), lead_s=round(AIM_OWN_LEAD_S * GAME_HZ))


def buttons(a):
    B = botctl.BTN
    return int((a.fire and B["fire"]) | (a.jump and B["jump"]) | (a.crouch and B["crouch"]) |
            (a.grenade and B["grenade"]) | (a.melee and B["melee"]) | (a.action and B["action"]) |
            # a hold-mode ability sends its own button alone (maps/_inputs "ability": the game's input gives it bit 8 and
            # the key, not the toggle-mode press, brain/equipment.py hold_bit)
            (a.reload and B["reload"]) | (a.equipment and not a.ability and B["equipment"]) | (a.sprint and B["sprint"]) |
            (a.fire2 and B["fire2"]) | (a.cycle and B["cycle"]) | (a.ability and B["ability"]) |
            (getattr(a, "trick", False) and B["trick"])) | (
            ((a.weapon + 1) & 7) << 8 if a.weapon >= 0 else 0) | ((a.zoom & 3) << 12) | (
            ((a.seat + 1) & 15) << 14 if a.seat >= 0 else 0) | (1 << 18 if a.turret else 0) | (   # shared.h HB_SEAT_SHIFT
            (1 if a.vertical > 0.75 else 3 if a.vertical > 0.25 else 2 if a.vertical < -0.25 else 0) << 19) | (  # HB_VERT_SHIFT
            ((a.lunge_at + 1) & 31) << 24 if 0 <= a.lunge_at < 16 else 0)   # HB_TARGET_SHIFT: the lunge's target


# the ability readers (brain/live.py ability) are decoded statically, not yet checked live: a reading the game cannot
# produce turns that kind's on-state off for the match, so a misread never stops bots shooting (an "armor lock" held
# longer than its energy lasts: the tag drains it in 5 s; jetpack 4 s, hardlight 5 s). Each limit has 3 s more: the
# reader stays on 2-3 s after release (Spire trace). Per kind, names kept: one guard for all blanked every player's
# equipment, the bots' own too, so no bot used an ability for the rest of the match (logs/ brain.txt, Spire: "477.5s
# ability readers off: player 0 shows evade on for 2 s", a skilled player's evade)
ABILITY_MAX_ON = {"armor_lock": 9.0, "jetpack": 8.0, "hardlight_shield": 9.0, "promethean_vision": 9.0,
                  "sprint": 9.0, "autosentry": 13.0, "regen_field": 15.0, "drop_shield": 9.0, "hologram": 5.0,
                  "evade": 5.0, "thruster": 5.0,
                  "active_camo": 63.0}   # (camo drains only with movement: a still camper keeps it long)
ABILITY_READ = dict(bad=set(), since={})


def ability_misread(players, now):
    """The ability kinds whose on-state is not trusted (from then on for this match): any player showed one running
    longer than it can."""
    bad, since = ABILITY_READ["bad"], ABILITY_READ["since"]
    for p in players:
        key = (p.id, p.equipment)
        if p.ability_on and p.equipment in ABILITY_MAX_ON and p.equipment not in bad:
            since.setdefault(key, now)
            if now - since[key] > ABILITY_MAX_ON[p.equipment]:
                bad.add(p.equipment)
                print(f"{now:6.1f}s {p.equipment} reader off: player {p.id} shows it on for "
                      f"{now - since[key]:.0f} s (cannot happen: a misread)", flush=True)
        else:
            since.pop(key, None)
    return bad


INPUTS = os.path.join(ROOT, "maps", "_inputs")


def decoded_buttons(game):
    """The buttons decoded for this game (maps/_inputs/<game>.json, tools/decode_buttons.py; Halo 3's
    equipment bit from its own input code): [(game, button, offset, mask, press_only)] for
    botctl.set_button_map. Buttons nobody decoded stay unpressed: no guessed input reaches the game."""
    path = os.path.join(INPUTS, game + ".json")
    if not os.path.exists(path):
        return []
    out = []
    for name, rows in json.load(open(path)).items():
        if name in botctl.BTN:
            out += [(game, name, r["off"], r["mask"], r.get("press", False)) for r in rows]
    return out


_STARTUP = [time.time(), True]   # (custom, Nov 21) the process start; still starting up (startup_mark)


def startup_mark(what):
    """(custom, Nov 21: the owner, the bots "stand still" at the start) A start-up step into the brain's log with the
    clock time and the seconds since this process began: with tools/play.py's own marks, where a match's first seconds
    go before the first tick."""
    if _STARTUP[1]:
        print(f"startup {time.strftime('%H:%M:%S')}.{int(time.time() * 10) % 10} +{time.time() - _STARTUP[0]:.1f}s: "
              f"{what}", flush=True)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("seconds", type=float, nargs="?", default=60)
    ap.add_argument("--tier", default="strong")
    ap.add_argument("--personality", default="rusher")
    ap.add_argument("--roster", help="botcore.ini with the BOTS panel's list: each bot's difficulty and play "
                    "style by its name (bots not on it get --tier / --personality)")
    ap.add_argument("--ff-list", action="store_true", help="Firefight: --roster's Firefight list (ffbot= lines)")
    ap.add_argument("--map", default="bloodgulch", help="map folder in maps/ (play.py passes the running map)")
    ap.add_argument("--ffa", action="store_true", help="free for all: every player is an enemy")
    ap.add_argument("--game", default="ce", choices=("ce", "h2", "h3", "reach", "odst", "h2a", "h4"), help="ce = Halo CE (halo1.dll), h2 = Halo 2, h3 = Halo 3, reach = Halo: Reach, h2a = Halo 2 Anniversary, h4 = Halo 4")
    ap.add_argument("--quiet", action="store_true")
    ap.add_argument("--callouts", action="store_true", help="print callouts even with --quiet")
    ap.add_argument("--trace", help="write one JSON line per bot per tick (pos, goal, waypoint, action)")
    ap.add_argument("--collect", choices=("on", "off"), default="off",
                    help="the Data collector: record the people to logs/collect_<map>_<stamp>.jsonl (tools/collector.py)")
    ap.add_argument("--ride-only", help="test: the only empty vehicles bots see, kinds by name (comma list, e.g. falcon)")
    ap.add_argument("--forge-invasion", action="store_true", help="test: the map's own Invasion setup left out, as on "
                    "a Forge map variant's Invasion (respawns in the game's zones only)")
    ap.add_argument("--aim-loose", choices=("on", "off"), help="test: the looser trigger below Legendary on or off "
                    "for this match (brain/profiles.py LOOSE_AIM, the default)")
    o = ap.parse_args()
    startup_mark("brain started")
    raise_priority()
    # Scaling difficulty (brain/scaling.py): one skill rating with no limit, set from the person's last Scaling games'
    # K/D; every bot on Scaling (its row on the BOTS list, else --tier) is made from it, both teams
    SCALE, SCALE_CFG = None, scaling.settings()
    panel = (botctl.roster(o.roster) or []) if o.roster else []
    if o.roster and o.ff_list:   # Firefight's own list (play.py), else the list's first 3 till it is saved (ff_seed)
        ff_list = botctl.roster(o.roster, firefight=True, game=o.game)   # (Reach's or ODST's: upstream 0.3.0)
        panel = ff_list if ff_list is not None else panel[:botctl.FIREFIGHT_PLAYERS - 1]
    on_list = [b["tier"] for b in panel]
    if "scaling" in o.tier.split(",") + on_list:
        SCALE = scaling.update(n=scaling.games_window(o.roster) if o.roster else scaling.GAMES, cfg=SCALE_CFG)["play"]
        print("Scaling difficulty:", scaling.summary(SCALE, SCALE_CFG["weights"]),
              "(locked)" if SCALE_CFG["lock"] else "", SCALE_CFG["name"], flush=True)
    if o.aim_loose:
        import brain.profiles
        brain.profiles.LOOSE_AIM = o.aim_loose == "on"
    global RIDE_ONLY
    RIDE_ONLY = set(o.ride_only.split(",")) if o.ride_only else None
    global MAP, FIREFIGHT, TEAMS, TALLIED
    import brain.maps
    brain.maps.PVP = True                       # simulator-only jumps wait for a real landing (maps.usable_links)
    MAP = get_map(o.map)
    TEAMS = not o.ffa
    live, m = ({"h2": LiveH2, "h3": LiveH3, "reach": LiveReach, "odst": LiveODST, "h2a": lambda: LiveH4F("groundhog.dll"),
      "h4": LiveH4F}.get(o.game, Live))(), botctl.shm()
    TALLIED = type(live) in (Live, LiveH2)      # (custom, Nov 24) CE and Halo 2: no team score read of their own
    FIREFIGHT = hasattr(live, "firefight") and live.firefight()
    startup_mark("game attached")
    T = None
    # Halo 4 / H2A: on their Forge canvases only (exported bare: tools/reach_export.py --h4 / --h2a); a built-in map's
    # game-type crates are its own placements there (tools/placed_refresh.py), not a layout
    canvas = o.game in ("h4", "h2a") and "forge" in MAP["name"]
    if (o.game == "reach" or canvas) and not FIREFIGHT:   # a Forge map variant: filed under its base map with a navmesh
        try:                                  # of its own, its pieces read live and named by tag id (brain/forge.py,
            from brain.forge import live_pieces   # brain/variants.py)
            from brain.variants import base_area, base_placed, identify
            pieces = live_pieces(live)
            name = identify(MAP["name"], pieces, base_placed(MAP["objects"]), game=o.game,
                            area=base_area(MAP["objects"]))
            if name != MAP["name"] and o.game == "reach":
                try:                                # its own .mvar file (brain/mvar.py): Forge labels, Invasion phases,
                    from brain import mvar          # kill boundaries, which the game's memory does not give
                    v, share = mvar.find(MAP["name"], pieces)
                    if v is not None:
                        nf, ns, nk = mvar.write(name, v, share)
                        print(f"map variant file {os.path.basename(v['path'])} ({v['title']!r}, {share:.0%} of its "
                              f"pieces live): {nf} labelled objects, {ns} spawns, {nk} kill / safe zones", flush=True)
                    else:
                        print(f"map variant {name}: no .mvar file on this PC places its pieces (best {share:.0%}): "
                              f"objectives from the live objects only", flush=True)
                except Exception as e:
                    print("map variant file not read:", e, flush=True)
            if name != MAP["name"]:                 # its nav from its own pieces and shields (variant.json), its window
                import variant_strategy             # its own callouts and power positions, not the canvas's (the player,
                # "the bots [were not] using the building structures"); a built-in map's variant keeps the base's
                # (brain/maps.py load_map)
                if not base_area(MAP["objects"]) and variant_strategy.stale(name):
                    print(f"map variant {name}: making its callouts and power positions (once per layout) ...", flush=True)
                    print(f"  done in {variant_strategy.build(name):.0f} s", flush=True)
                MAP = get_map(name)
                mode_teleporters(MAP, o.game, live)
                startup_mark(f"map variant {name} identified")
                T = map_terrain(MAP)
                startup_mark("terrain ready")
                from brain import variants as _variants
                if o.game == "reach" and not os.path.exists(os.path.join(_variants.ROOT, name, "mvar_objects.json")):
                    # no .mvar file: its items are the canvas's placements, not what it has (#11): what lies in it
                    from brain.forge import live_items
                    found = live_items(live)
                    print(f"map variant {name}: {len(found)} power items lying in it (was {len(MAP['items'])} of the "
                          f"canvas's): {sorted({it['name'] for it in found})}", flush=True)
                    MAP["items"] = found
                print(f"map variant {name}: {MAP['variant']['count']} objects of its own, {len(MAP['live_blocks'])} "
                      f"pieces in the nav ({getattr(T, 'face_kinds', {})}), {len(MAP['shields'])} shields, nav window "
                      f"{MAP['window']}", flush=True)
        except Exception as e:
            print("could not read the game's Forge pieces:", e, flush=True)
    if T is None:
        mode_teleporters(MAP, o.game, live)
        T = map_terrain(MAP)
        startup_mark("terrain ready")
    palette = Palette() if getattr(live, "LOADOUT", 0) else None   # Reach, Halo 4, H2A
    loadout_state = {}
    pressable = decoded_buttons(o.game)          # melee, grenades, equipment ... where decoded
    botctl.set_button_map(m, pressable)
    print(f"decoded buttons for {o.game}: {sorted({b for _, b, *_ in pressable}) or 'none'}", flush=True)
    if o.game in ("h3", "reach", "odst", "h2a", "h4", "h2"):
        live.set_map(MAP["objects"])            # Halo 3 weapon names come from the map's placements (Halo 2: its hills)
    rng = random.Random(7)
    bots, slots, directors, prev, last_yaw, before = {}, {}, {}, {}, {}, {}
    comms, said = [], 0           # director log: every callout spoken
    said_calls = set()            # callouts already in the trace
    everyone = Everyone()         # the world line rows: still time, teammates formed up, who is in sights
    listed = {b["name"].lower(): b for b in panel}
    if "experimental" in [b.get("tier") for b in panel] + o.tier.split(","):
        # (custom, Dec 3) a match with an Experimental (profiles.EXPERIMENTAL): Noble's books are read, never written
        # (noble.SAVE, every noble / noble_habits store), so the Noble it is measured against stays as it was
        from brain import noble as noble_mod
        noble_mod.SAVE = False
        print("Experimental in this match: Noble's learned files are read only", flush=True)
    from brain import experimental_runner          # (custom, Dec 4) the owner's runner switch (user/experimental_runner.on)
    experimental_runner.RUNNER = experimental_runner.switch_on()
    experimental_runner.PLAN = None
    if experimental_runner.RUNNER:
        print("Experimental runner switch on: every Experimental runs, never shoots", flush=True)
        experimental_runner.PLAN = experimental_runner.Planner()   # (custom, Dec 5: fix 1) its picks between passes
        try:                                       # (custom, Dec 5: fix 4) the layout's facts, made after its last match
            rf = experimental_runner.load_facts(T, MAP["name"])
            print(f"runner facts: {'read, ' + str(len(rf['open'])) + ' squares' if rf else 'none filed for this layout'}",
                  flush=True)
        except Exception as e:
            print(f"runner facts not read: {type(e).__name__}: {e}", flush=True)
    PACK_LEADER = pack_leader_name()     # (custom, Nov 29) who a Packhunter follows of the people (director.pack_groups)
    dealt = {}                         # team -> bots dealt a style / tier so far (roster_pick)
    flag_before = {}
    t0 = time.time()
    paused = [0.0]               # seconds the game sat paused, off the brain's clock (the loop below)
    still = [None, 0, None]      # botcore's last tick count, loop passes it held, when the pause began
    last_print = 0.0
    import recording                         # the longest recording (the Observer's Recording settings): its last
    rec_s = recording.settings()["minutes"] * 60.0   # minutes kept, trimmed on disk as it is written
    trace = recording.RollingFile(o.trace, rec_s) if o.trace else None
    if o.trace:                               # (names this log's match: tools/match_export.py attaches the log by it)
        print("recording:", os.path.basename(o.trace), flush=True)   # (upstream 0.3.0, build 20261120-1620)
    if trace and SCALE is not None:          # the match ran on Scaling: brain/scaling.py counts it after (and its settings)
        trace.write(json.dumps(dict(t=0.0, scaling=round(SCALE, 5))) + chr(10))
    # (custom, Nov 15) every kill as the game itself keeps it, into the recording: who the game credits, with what,
    # where both stood (tools/kill_record.py; Reach's fields: brain/live.py LiveReach.kill_watch). For the Service
    # Record's Weapons, Enemies and Heatmaps pages; the first line says this recording has them
    # (custom, Nov 24, the owner) every Reach match, recorded or not: the aircraft hold fire counts its kills from it
    # (tools/air_kills.py); the recording gets its rows only when there is one
    kills, kill_fails = None, 0
    air = air_kills.AirKills()
    if type(live).__name__ == "LiveReach":
        import kill_record
        kills = kill_record.Watch(live)
        if trace:
            trace.write(json.dumps(dict(t=0.0, kill_record=kill_record.VERSION)) + chr(10))
    # (custom, Nov 19) the layout's map memory (brain/lore.py, read by Legendary and up): this match's kills and
    # respawns go in, once per match stamp (tools/lore_seed.py files old recordings by the same stamps)
    from brain import lore as map_lore
    book = map_lore.book(MAP)
    same_stamp = re.search(r"_(\d{8}-\d{6})\.jsonl$", o.trace or "")
    book_stamp = same_stamp.group(1) if same_stamp else time.strftime("%Y%m%d-%H%M%S")
    book_on = book.match(book_stamp)
    if book_on and kills is not None:
        book.kill_match(book_stamp)              # (its kills recorded: it counts toward trusting the danger spots)
    respawned = {}                               # player -> when he came back (his place is read 0.25 s on)
    last_wp = threading.local()               # (custom, Nov 23: per thread: bots may think on several, brain/threads.py)

    def nav(a, b, **kw):                      # remember each bot's waypoint for the trace
        w = T.nav(a, b, **kw)
        last_wp.w = w
        return w

    def send(index, b, a):
        """A bot's command to the game: Reach's steady crouch on it, whom its view tracks (aim_track) and the tick its aim
        was worked out for (aim_ticks). Returns the tracked player (-1 none)."""
        if o.game in STEADY_GAMES:                  # (custom, Dec 4) Reach: no one-think crouches (steady_crouch)
            a.crouch = steady_crouch(crouch_steady.setdefault(index, {}), now, bool(a.crouch))
        trk = aim_track(b, a, snap)
        botctl.act(m, slots[index], a.forward, a.strafe, a.yaw, a.pitch, buttons(a), track=trk,
                   **aim_ticks(b, snap))
        return trk

    def think_job(b, d, bdt, index=None):
        """(custom, Nov 23) One bot's think of this pass (on a think thread when the bots think on several, brain/threads.py):
        its command, its think's ms, its waypoint (this thread's nav) and, given its index, the player its sent command
        tracks. (custom, Dec 5: 2c) Its command goes to the game as soon as its own think ends (send), not when the pass's
        slowest think does: a pass of 1.9 s (logs/trace_reach_forge_halo_20261205-015112) held every bot's command that
        long; its trace and reports still go in the players' order after the pass (finish_bot). Each bot writes only its
        own slot."""
        last_wp.w = None
        if getattr(b, "aim", None) is not None:
            b.aim.out = None                  # (Aim.track_for: only this think's view)
        th0 = time.perf_counter()
        a = b.think(now, bdt, snap, T.sees, nav, d.callouts, d.item_up)   # (sight: windows and fences pass)
        ms = (time.perf_counter() - th0) * 1000.0
        trk = send(index, b, a) if index is not None and EARLY_SEND else None
        return a, ms, getattr(last_wp, "w", None), trk

    def finish_bot(index, b, me, d, a, th, w, decide_was, sent=None):
        """(custom, Nov 23) A bot's think done: its timing, its trace lines, its reports, its command to the game. In the
        players' order, on this thread (the think threads' writes held back till here: brain/threads.py). sent: the player
        its command, sent already, tracks (think_job; 2c), else None: sent here."""
        PERF["think"][index] = max(PERF["think"].get(index, 0.0), th)      # (custom, Nov 22: each bot's think, ms)
        PERF["think_pass"] += th
        trk = send(index, b, a) if sent is None else sent
        if trace:
            g = b.goal
            line = dict(t=round(now, 3), id=index, pos=[round(v, 2) for v in (me.pos.x, me.pos.y, me.pos.z)],
                        yaw=round(me.yaw, 3), pitch=round(me.pitch, 3), goal=g[0], arg=str(g[1])[:60],
                        veh=me.vehicle, wpn=me.weapon, wp=[round(w.x, 2), round(w.y, 2)] if w else None,
                        foes=[[p.id, round(p.shield, 2), round(p.health, 2)] for p in snap.players
                              if p.team != me.team],
                        cmd=[round(a.forward, 2), round(a.strafe, 2), round(a.yaw, 3), buttons(a), round(a.pitch, 3)])
            if me.vehicle not in (None, -1):
                line["seat"] = getattr(b, "seat", None)   # (tools/live_qc.py: who drove, who took a gun)
                # (custom, Nov 26) an aircraft pilot: its craft's own nose (vehicles' "fwd", as read this pass) and its
                # speed, to tell whether a Banshee bomb leaves along the nose or the reticle and how fast it was let go
                # (docs/BANSHEE_PILOT_STATUS.md: live bombs killed 0.21 a press against the sim's 0.3-0.8)
                if line["seat"] == "driver":
                    vv = next((x for x in snap.vehicles if x.get("handle") == me.vehicle), None)
                    if vv is not None and vv.get("fwd") is not None:
                        line["vfwd"] = [round(c, 3) for c in vv["fwd"]]
                        line["vspd"] = round(me.vel.length(), 2)
                if me.turret:
                    line["turret"] = me.turret
            if b.fx:
                line["fx"] = b.fx
            if getattr(b.aim, "noble_lead", None) is not None:
                line["lead"] = round(b.aim.noble_lead, 3)   # (Nov 21: Noble's lead this tick, s)
            if b.att:
                line["att"] = b.att               # what it looks at and why
            if trk >= 0:
                line["trk"] = trk                 # (Dec 5) whom botcore carries its view along till the next pass
            if b.notes:
                line["notes"] = b.notes
            if now < getattr(b, "jump_until", 0.0) and getattr(b, "jump_land", None) is not None:
                jl = b.jump_land          # a planned jump's window: seconds left, its landing (edge_guard)
                line["jw"] = [round(b.jump_until - now, 2), round(jl.x, 2), round(jl.y, 2), round(jl.z, 2)]
            if me.equipment:
                line["eq"] = [me.equipment, me.ability_on]
            if len(me.weapons) > 1:
                line["inv"] = me.weapons          # (tools/engagement.py: what it could switch to)
            line["hp"] = [round(me.shield, 2), round(me.health, 2)]
            uz = unit_zoom(live, index)
            if uz is not None:
                line["uz"] = uz              # the game's own zoom state (cmd bits 12-13: the ask)
            if any(x >= 0 for x in me.ammo):
                line["ammo"], line["mag"] = me.ammo, me.mag
        if trace:
            trace.write(json.dumps(line) + chr(10))
            if b.next_decide != decide_was:      # it decided this tick: what it weighed and why
                trace.write(think_line(now, index, b))
        for kind, eid, pos, t, busy in b.reports:
            d.report(t, index, kind, pos, enemy=eid, busy=busy)
        b.reports.clear()
        last_yaw[index] = a.yaw
        crouch_cmd[index] = a.crouch and o.game in BOT_CROUCH
        if a.grenade and me.vehicle in (None, -1):
            nade_presses.append((index, me.pos + Vec(0.0, 0.0, 0.62), a.yaw, a.pitch))
    cur = [None]                                 # this tick's snapshot, for key()

    def key(b):                                  # one director per team or side, or per bot in free for all
        return director_key(b, cur[0], o.ffa)

    from lidar import HumanWatch, RideWatch
    people = HumanWatch(MAP["name"], T=T)    # people's floor, deaths and landed jumps -> the map's (variant's) LiDAR data
    # everyone's drives and flights -> the map's drive mesh and airspace (rides.json), applied to this match as saved
    rides, rides_new = RideWatch(MAP["name"], T=T), [False]

    from lidar_saver import Saver
    # (custom, Nov 22) the people's LiDAR merge and write in a helper process: on this process's thread its 420-445 ms
    # once a minute (Asylum's 3 MB lidar.json) froze the bots' thinking (tools/lidar_saver.py)
    lidar_saver = Saver()
    try:                                         # (custom, Nov 24) a match runs: user/match.running (tools/match_lock.py),
        import match_lock                        # so a LiDAR import waits for its end (tools/lidar_share.py)
        match_lock.hold(MAP["name"])
    except Exception as e:
        print("match lock not written:", e, flush=True)

    def save_lidar():
        """Both LiDAR saves, each on its own: one failing is logged and the other still saves (a failing people's save
        took the whole match's data with it, Lockout)."""
        for what, save in (("rides", rides.save), ("people's LiDAR", lambda: people.save(saver=lidar_saver))):
            try:
                if save() is True and what == "rides":
                    rides_new[0] = True
            except Exception as e:
                print(f"{what} not saved: {type(e).__name__}: {e}", flush=True)
    collector = None
    from crouch_key import crouch_held
    try:
        crouch_now = crouch_held(live.g.pid)           # the person's crouch key held now (never saved)
    except Exception as e:                           # (no keyboard read: he reads as standing)
        print(f"crouch key not read: {type(e).__name__}: {e}", flush=True)
        crouch_now = lambda: False                   # noqa: E731
    crouch_cmd = {}                                  # bot index -> its last command crouched
    crouch_steady = {}                               # bot index -> its steady_crouch state (Reach)
    # (custom, Nov 18) the bots' own grenade throws, followed to learn the game's grenade physics for the solved
    # throws (brain/nade.py: user/grenade_flights.json; only where the game's objects are read)
    nade_watch = nade.FlightWatch(o.game) if hasattr(live, "objects") else None
    if o.collect == "on":      # the BOTS panel's Data collector: the people, for the Observer (tools/player_stats.py)
        from collector import Collector
        same = re.search(r"_(\d{8}-\d{6})\.jsonl$", o.trace or "")     # the match's trace stamp: the pair is found by it
        stamp = same.group(1) if same else time.strftime("%Y%m%d-%H%M%S")
        try:
            collector = Collector(os.path.join(ROOT, "logs", f"collect_{o.map}_{stamp}.jsonl"), o.map, o.game,
                                  lambda: (still[2] if still[2] is not None else time.time()) - t0 - paused[0], seconds=rec_s)
            print("data collector on:", collector.path, flush=True)
        except Exception as e:                       # never stops the bots
            print(f"data collector could not start: {type(e).__name__}: {e}", flush=True)
    stations, st_check = None, [-9.0, -9.0]     # every gameplay object (brain/stations.py), for LiDAR
    if o.game in ("h3", "reach", "h4", "h2a"):
        from brain.stations import Stations, scan as station_scan
        stations = Stations(MAP["name"])
    from brain.oob import Oob                    # out of bounds, learned in every game (brain/oob.py)
    oob = Oob(MAP["name"])
    oob_saved = [oob.version, 0.0]
    if oob.spots or oob.volumes:                 # (and the map's own kill zones: maps/<map>/killzones.json)
        T.set_oob(oob.spots, oob.version, oob.volumes)
        print(f"out of bounds: {len(oob.spots)} spots, {len(oob.volumes)} kill / safe zones known here", flush=True)
    fails = 0
    seen_errors = set()
    pass_ms = []                       # (custom, Nov 24) the passes' ms since the last speed_note (upstream 0.3.0 #47)
    last_items = 0.0
    last_think = None                  # the time of the last pass the bots thought on (think_dt)
    passes = 0                         # think passes so far (think_order: which team goes first)
    think_last = {}                    # (custom, Nov 23) bot index -> when it last thought (THINK_HALF)
    think_sat = set()                  # ... and the bots that sat the last pass out
    names_due = None if o.game == "reach" else float("inf")   # Reach: logs/reach_names.txt once, 20 s after bots join (after any refresh)
    # Reach Invasion (brain/invasion.py): the map's setup from its scenario; the watcher runs while the variant is it
    inv_styles = None                             # a map variant read from its file: its game variant's phases
    hh_move = None                                # (custom, Nov 12) Headhunter's drop point movement time, s (headhunter.Skulls)
    terr_rules = None                             # (custom, Nov 13) Territories' style, Capture Lock, capture time (modes.Watch)
    if o.game == "reach" and not FIREFIGHT and MAP["objects"].get("mvar"):     # (brain/mvar.py: its file by its title)
        try:
            from brain import mvar
            gv = mvar.find_game_variant(live.variant_name())
            inv_styles = mvar.phase_styles(gv) or None
            hh_move = mvar.drop_point_move(gv)
            terr_rules = mvar.territory_rules(gv)
            if gv:
                opts = ", ".join(f"{x['name']} = {x['value']}" for x in gv["options"])
                print(f"game variant file {os.path.basename(gv['path'])} ({gv['title']!r}): {opts}", flush=True)
        except Exception as e:
            print("game variant file not read:", e, flush=True)
    inv_layout = invasion_layout(MAP["objects"], styles=inv_styles) if (o.game == "reach" and not FIREFIGHT
                                                                        and not o.forge_invasion) else None
    if inv_layout is not None:
        inv_layout["map"] = MAP["name"]           # (its phase rules by map: brain/invasion.py phase_link_gates)
        if not inv_layout.get("vehicles") and not MAP["objects"].get("mvar"):
            # a built-in map's Invasion vehicles: its scenario's (maps/<map>/inv_vehicles.json), a variant's: its labels
            # (upstream 0.3.0, build 20261118-1714)
            inv_layout["vehicles"] = inv_vehicles(MAP.get("base") or MAP["name"])
    inv_watch, inv_check, inv_unread, inv_file_tried = [None], [-9.0], [False], [False]
    zone_placed = set()                           # bots sent to a labelled zone of ours (Watch.placed on the zone path)
    zone_check, zone_state = [-9.0], {}           # Invasion with no setup of its own: the game's zones (zone_spawn_check)
    # a map variant's pieces that come and go (brain/forge.py PieceWatch): walls while they stand
    piece_watch, piece_check = None, [-9.0, 0]
    if MAP.get("variant") and not FIREFIGHT:
        from brain.forge import PieceWatch, live_pieces
        from brain.variants import pieces_of, info as variant_info, save as variant_save
        piece_watch = PieceWatch(pieces_of(MAP["variant"]), MAP["variant"].get("dynamic", ()),
                                 MAP["variant"].get("game") or o.game)
    inv_spawns, spawn_state = honor_spawns(MAP.get("base") or MAP["name"]) if inv_layout else None, {}
    inv_veh = inv_vehicles(MAP.get("base") or MAP["name"]) if inv_spawns else []   # (its vehicles by side and phase)
    mode_watch, mode_check = [None], [-9.0]      # Territories, Assault, Stockpile, Headhunter, Infection (brain/modes.py)
    bug_check, grow_check = [-9.0, None], [-9.0]     # bug_check[1]: the last tick's mode once read (see below)
    read_gt = [None]                                  # (custom, Nov 21) botcore's tick count at the last read
    import bug_reports
    sampler = None                                    # (custom, Nov 23) where the brain's time goes (tools/brain_sampler.py)
    try:
        from brain_sampler import Sampler
        same = re.search(r"_(\d{8}-\d{6})\.jsonl$", o.trace or "")
        stamp = same.group(1) if same else time.strftime("%Y%m%d-%H%M%S")
        sampler = Sampler(os.path.join(ROOT, "logs", f"brain_profile_{o.map.replace('/', '_')}_{stamp}.txt"))
        sampler.start()
        print("brain profile:", sampler.path, flush=True)
    except Exception as e:                            # (never stops the bots)
        print(f"brain profile not started: {type(e).__name__}: {e}", flush=True)
        sampler = None
    routes = None                                     # (custom, Nov 23) the route-search helpers (tools/field_pool.py)
    if FIELD_HELPERS:
        try:
            from field_pool import Pool
            routes = Pool()
        except Exception as e:                        # (never stops the bots: searches in the brain as before)
            print(f"route-search helpers not started: {type(e).__name__}: {e}", flush=True)
    # (custom, Nov 24; upstream 0.3.0's idea, note #40) the vehicle grounds rebuilt off the pass when rides, paint or
    # out of bounds change mid-match (brain/terrain.py VNAV_LATER): no pass waits on one
    from brain import terrain as _terrain_mod
    _terrain_mod.VNAV_LATER = True
    think_pass, pass_jobs = None, []                  # (custom, Nov 23) the bots' thinking on several threads
    workers = think_threads()
    if workers >= 2:
        try:
            from brain.threads import Pass
            think_pass = Pass(workers)
            if routes is not None:
                routes.no_wait = True                 # (a think thread searches itself rather than wait on a helper)
        except Exception as e:
            print(f"think threads not started: {type(e).__name__}: {e}", flush=True)
            think_pass = None
    print(f"bots think on {workers if think_pass is not None else 1} "
          f"{'threads' if think_pass is not None else 'thread'} (Python's lock: {'on' if gil_on() else 'off'})", flush=True)
    startup_mark("first tick")
    _STARTUP[1] = False
    try:
        while time.time() - t0 < o.seconds:
            try:
                tick = time.time()
                if sampler is not None:
                    sampler.tick = tick
                botmod.PASS_CLOCK[0] = time.perf_counter()   # (custom, Nov 23: the pass's start, brain/bot.py tier_budget)
                now = (still[2] if still[2] is not None else tick) - t0 - paused[0]
                st = botctl.status(m)
                oc = botctl.owner_crouch(m)             # H2A / Halo 4: his own action's crouch bit; elsewhere his key
                read_t0 = time.time()
                # (custom, Nov 21) the game time since the last read, by botcore's tick count (60 a second): the
                # snapshot's vel_t, Noble's lead
                gt_now, gt_was = st["game_tick"], read_gt[0]
                read_dt = (gt_now - gt_was) / GAME_HZ if gt_was is not None and 0 <= gt_now - gt_was <= 30 else None
                read_gt[0] = gt_now
                snap = snapshot(live, now, prev, set(st["bots"].values()), {i for i, c in crouch_cmd.items() if c},
                                oc if oc is not None else crouch_now(), person_horn=botctl.owner_horn(m),
                                read_dt=read_dt)
                # (custom, Nov 21) when the game was read (the read's middle): Noble leads a man by the snapshot's real
                # age when its action goes out (Bot.noble_lead_s)
                snap.read_wall = (read_t0 + time.time()) / 2
                # (custom, Dec 5, 2b) botcore's tick at the read's middle: the tick each bot's aim is worked out for
                snap.read_gt = gt_now + round((snap.read_wall - read_t0) * GAME_HZ)
                snap.air_kills = air_table(air, snap, TEAMS)   # (custom, Nov 24: the bots' aircraft hold fire)
                # the game paused (the pause menu: the player's bug notes held matches still 15-35 s): botcore's tick
                # count (its per-tick game hook) stands still. The brain's clock stops with it, so nothing reads as
                # stuck or waited out (the critic flagged bots "pushed into something" all through his pauses)
                gt = st["game_tick"]
                still[0], still[1] = gt, (still[1] + 1 if gt == still[0] else 0)
                if still[1] >= PAUSE_TICKS and still[2] is None:
                    still[2] = tick
                    if trace is not None:                # (Nov 18: a stall shows in the recording, not just a gap)
                        trace.write(json.dumps(dict(t=round(now, 3), paused=gt)) + chr(10))
                elif still[1] < PAUSE_TICKS and still[2] is not None:
                    paused[0] += tick - still[2]
                    if trace is not None:
                        trace.write(json.dumps(dict(t=round(now, 3), resumed=gt,
                                                    after=round(tick - still[2], 1))) + chr(10))
                    still[2] = None
                    now = tick - t0 - paused[0]
                if now - bug_check[0] > 1.0:            # the player's bug reports (tools/bug_reports.py): the moment
                    bug_check[0] = now                   # and this match's recording go with each one saved now
                    try:
                        # (the mode the last tick read: this snapshot's is the raw one, before the Invasion and mode
                        # readers below, so)
                        for stamp in bug_reports.attach_new(t0, now, snap, MAP["name"], trace, o.trace, bots,
                                                               None, mode=bug_check[1],
                                                               stations=stations, oob=oob):
                            print(f"{now:6.1f}s bug report {stamp}: recording attached", flush=True)
                    except Exception as e:
                        print(f"{now:6.1f}s bug report attach failed: {type(e).__name__}: {e}", flush=True)
                if trace is not None:             # the recording's oldest minutes off (tools/recording.py)
                    trace.tick(now)
                if still[2] is not None:          # paused: nothing moves, nothing to do
                    time.sleep(1 / HZ)
                    continue
                try:                            # out of bounds, learned (brain/oob.py): a soft wall for every bot
                    for x, y, z, counted in oob.watch(now, [(p.id, p.team, (p.pos.x, p.pos.y, p.pos.z), p.alive,
                                                             p.health, p.shield, ride_health(snap, p)) for p in snap.players],
                                                      lambda a, b: T.los(Vec(*a), Vec(*b))):
                        print(f"{now:6.1f}s out of bounds: a death nobody caused at ({x:.1f}, {y:.1f}, {z:.1f})"
                              + ("" if counted else ", once (a second one there counts)"), flush=True)
                    if oob.version != oob_saved[0]:
                        T.set_oob(oob.spots, oob.version)
                        if now - oob_saved[1] > 30.0:
                            oob_saved[:] = [oob.version, now]
                            oob.save()
                except Exception as e:                   # never stops the bots
                    print(f"{now:6.1f}s out of bounds watch failed: {type(e).__name__}: {e}", flush=True)
                if stations is not None:        # every gameplay object, teleports taken (brain/stations.py)
                    try:
                        stations.watch([(p.id, (p.pos.x, p.pos.y, p.pos.z), p.alive) for p in snap.players])
                        if now - st_check[0] > 2.0:
                            st_check[0] = now
                            stations.update(station_scan(live, o.game), {p.vehicle for p in snap.players if p.vehicle != -1},
                                            [(p.pos.x, p.pos.y, p.pos.z) for p in snap.players if p.alive])
                        if now - st_check[1] > 30.0:
                            st_check[1] = now
                            stations.save()
                    except Exception as e:      # never stops the bots: off for the rest of the match
                        print(f"{now:6.1f}s stations stopped: {type(e).__name__}: {e}", flush=True)
                        stations = None
                # Reach Invasion: is the variant it? Read on every map: a Forge map variant's Invasion runs on maps whose
                # scenario has none (Tempest), and was read as Slayer with no word of it
                if o.game == "reach" and not FIREFIGHT and now - inv_check[0] > 5.0:
                    inv_check[0] = now
                    try:
                        # (on a map with no setup of its own also by Invasion's engine icon, 9: live, both built-in
                        # variants; a custom variant's name may not say it)
                        on = live.invasion() or (not inv_layout and live.engine_icon() == 9
                                                 and "SLAYER" not in live.variant_name().upper())
                    except Exception:
                        on = False
                    if on and not inv_layout and not inv_unread[0] and not inv_file_tried[0]:
                        # a layout that only adds labels and hills to a built-in map (GitHub #26: a custom Tempest):
                        # its Invasion setup and respawn zones from its map variant file (brain/mvar.py find_invasion)
                        # (upstream 0.3.0, build 20261118-1714)
                        inv_file_tried[0] = True
                        try:
                            from brain import mvar
                            from brain.forge import live_pieces
                            fv, share = mvar.find_invasion(MAP["name"], live_pieces(live))
                            if fv is not None:
                                fo = mvar.scenario_objects(fv)
                                objs = dict(MAP["objects"], netgame_flags=list(MAP["objects"].get("netgame_flags", []))
                                            + fo["netgame_flags"])
                                inv_layout = invasion_layout(objs)
                                if inv_layout is not None:
                                    inv_layout["map"] = MAP["name"]
                                print(f"{now:6.1f}s Invasion on {MAP['name']}: its labels from the map variant file "
                                      f"{os.path.basename(fv['path'])} ({fv['title']!r}, {share:.0%} of its pieces live): "
                                      f"{'respawn zones for ' + str(sorted((inv_layout or {}).get('spawn_res') or {})) if inv_layout else 'no Invasion setup in it'}",
                                      flush=True)
                        except Exception as e:
                            print("Invasion labels from the map variant file not read:", e, flush=True)
                    if on and not inv_layout and not inv_unread[0]:
                        # its objectives and gates are the map variant's labelled Forge objects, whose labels are not
                        # read from the game yet (tools/forge_label_probe.py): played as Slayer, respawns in the zones
                        # the game gives each bot (zone_spawn_check)
                        inv_unread[0] = True
                        print(f"{now:6.1f}s Invasion on {MAP['name']}: its objectives are a Forge map variant's (labels "
                              f"not read yet): bots play it as Slayer and respawn in the game's zones", flush=True)
                        if trace:
                            trace.write(json.dumps(dict(t=round(now, 3), invasion_unread=MAP["name"])) + chr(10))
                    if on and inv_layout and inv_watch[0] is None:
                        inv_watch[0] = Watch(inv_layout, T)
                        print(f"Invasion: attackers team {inv_layout['attackers']}, {len(inv_layout['barriers'])} "
                              f"barriers on the nav", flush=True)
                    elif not on and inv_watch[0] is not None:
                        clear_barriers(T, inv_layout)
                        inv_watch[0] = None
                        oob.set_phase(T, None)
                # (also on a map variant whose file gave the setup, brain/mvar.py, but no honor spawns are named)
                if (inv_unread[0] or (inv_watch[0] is not None and not inv_spawns)) and now - zone_check[0] > 0.5:
                    zone_check[0] = now
                    w = inv_watch[0]
                    try:
                        if w is not None and (not w.sides_set or snap.time < getattr(w, "round_wait_until", -1.0)):
                            # a round's change: the game's own opening spawns, every pick out called off (the zone the
                            # game reports then is the old round's: live Breakpoint, round 2's first 15 picks went to
                            # the old sides' zones) (upstream 0.3.0, build 20261118-1714)
                            for i, st in zone_state.items():
                                if st.get("zone") is not None:
                                    botctl.spawn_at(m, i, math.nan, math.nan, math.nan, 0.0)
                                    st.clear()
                        else:
                            # (the map's labelled zone for its side and phase where the layout has them: label_zone,
                            # else the zone the game gives it, as before; upstream 0.3.0, build 20261118-1714)
                            zone_spawn_check(lambda i, *a: botctl.spawn_at(m, i, *a), bots, snap,
                                             lambda i: label_zone(inv_layout, snap, i, w, zone_state.setdefault(i, {}),
                                                                  rng, bots, now, T) or live.respawn_zone(i),
                                             zone_state, rng, T, now, trace)
                            # (our label picks are kept out of the Watch's reading of the phase and sides: Watch.placed,
                            # until it has seen the bot spawn; a dead bot on the game's own zone counts)
                            for i, st in zone_state.items():
                                if st.get("label"):
                                    zone_placed.add(i)
                                elif snap.player(i) is not None and not snap.player(i).alive:
                                    zone_placed.discard(i)
                    except Exception as e:           # (never the whole tick: bots then spawn where the game puts them)
                        inv_unread[0], zone_check[0] = False, float("inf")
                        print(f"{now:6.1f}s zone spawns off ({type(e).__name__}: {e})", flush=True)
                if inv_watch[0] is not None:
                    if not inv_spawns:                    # (the zone path's picks: upstream 0.3.0, build 20261118-1714)
                        inv_watch[0].placed = set(zone_placed)
                    inv_watch[0].update(live, snap, now, getattr(live, "raw", None))
                    if not inv_spawns:
                        zone_placed.difference_update({i for i in zone_placed if snap.player(i) is None
                                                       or snap.player(i).alive})
                    oob.set_phase(T, inv_watch[0].phase)   # (its gates' kill volumes stand until their phase is taken)
                    if inv_spawns:
                        try:
                            spawn_check(lambda i, *a: botctl.spawn_at(m, i, *a), bots, snap, now, spawn_state, inv_spawns,
                                        inv_watch[0], rng, T, trace, inv_veh=inv_veh)
                        except Exception as e:           # (never the whole tick: bots then spawn where the game puts them)
                            inv_spawns = None
                            import traceback
                            print(f"{now:6.1f}s spawn picks off ({type(e).__name__}: {e}):", traceback.format_exc(limit=4),
                                  flush=True)
                elif o.game in ("reach", "h3", "h4", "h2a", "h2", "ce") and not FIREFIGHT and now - mode_check[0] > 5.0:   # the other objective modes (CE: Race)
                    mode_check[0] = now
                    mode = mode_of(o.game, live)
                    if mode in OBJECT_MODES and (mode_watch[0] is None or mode_watch[0].kind != mode):
                        mode_watch[0] = ModeWatch(mode, MAP["objects"], o.game)
                        mode_watch[0].hh_move = hh_move       # (custom: Headhunter, brain/modes.py)
                        mode_watch[0].set_territory_rules(terr_rules)   # (custom, Nov 13: Land Grab, brain/modes.py)
                        print(f"game type: {mode}", flush=True)
                    elif mode not in OBJECT_MODES:
                        mode_watch[0] = None
                if mode_watch[0] is not None and inv_watch[0] is None:
                    mode_watch[0].update(live, snap, now, getattr(live, "raw", None))
                if piece_watch is not None and now - piece_check[0] > 2.0:
                    piece_check[0] = now
                    try:
                        gone = piece_watch.update(live_pieces(live), T)
                        if gone:                 # filed: the next match's nav leaves them out (brain/maps.py)
                            data = variant_info(MAP["name"]) or {}
                            data["dynamic"] = sorted(set(data.get("dynamic", ())) | gone)
                            variant_save(MAP["name"], data)
                            print(f"{now:6.1f}s map variant: {len(gone)} pieces went (dynamic from the next match)",
                                  flush=True)
                        if len(piece_watch.walls) != piece_check[1]:
                            piece_check[1] = len(piece_watch.walls)
                            print(f"{now:6.1f}s map variant: {piece_check[1]} pieces stood up after the nav was built "
                                  f"(walls while they stand)", flush=True)
                    except Exception as e:       # never stops the bots: off for the rest of the match
                        print(f"{now:6.1f}s piece watch stopped: {type(e).__name__}: {e}", flush=True)
                        piece_watch = None
                bug_check[1] = snap.mode
                crouching = botctl.owner_crouch(m)  # player 0 = the player (None: not decoded for this game)
                steering = botctl.owner_jumping(m)
                people.update(now, [(p.id, (p.pos.x, p.pos.y, p.pos.z) if p.alive else None, p.alive, bool(crouching) and p.id == 0,
                                     steering if p.id == 0 else None, p.vehicle != -1)
                                    for p in snap.players if p.id not in st["bots"].values() and p.name != "ai"])
                # (upstream 0.3.0, build 20261114-1215) bots' judged jumps onto the map's non-human links
                # (HumanWatch.bot_jump: bot_ok / bot_fail; maps.usable_links drops one with 3 shorts, none landed)
                try:
                    for b in bots.values():
                        for at, land, ok in b.__dict__.pop("jump_results", None) or ():
                            people.bot_jump(at, land, ok)
                except Exception as e:           # never stops the bots
                    print(f"{now:6.1f}s bot jump count skipped: {type(e).__name__}: {e}", flush=True)
                rides.update(now, snap.vehicles, snap.players, set(st["bots"].values()))
                if rides_new[0]:                 # saved new rides: on this match's terrain now (main thread)
                    rides_new[0] = False
                    from brain.maps import data_names, rides_layers
                    T.add_rides(*rides_layers(data_names(MAP), T))
                prev = {p.id: p.pos for p in snap.players if p.alive}
                if MAP.get("window") is not None:   # a map variant's nav grows as players near its edges (brain/variants.py)
                    if now - grow_check[0] > 1.0:
                        grow_check[0] = now
                        w = map_grow(MAP, [p.pos for p in snap.players if p.alive])
                        if w:
                            print(f"{now:6.1f}s nav window growing to {w}", flush=True)
                    if map_swap(MAP):
                        print(f"{now:6.1f}s nav grown: window {MAP['window']}", flush=True)
                # each person's crosshair and ride: for the collector every tick, for the trace's world lines
                aims = {p.id: (crosshair(p, snap.players, snap.vehicles, T), seat_of(p, snap.vehicles))
                        for p in snap.players if not p.is_bot} if collector or trace else None
                if collector:
                    try:
                        collector.tick(now, snap.players, lambda i: unit_zoom(live, i), aims)
                    except Exception as e:           # never stops the bots: off for the rest of the match
                        print(f"data collector stopped: {type(e).__name__}: {e}", flush=True)
                        collector.close()
                        collector = None
                if kills is not None:                # (custom, Nov 15) who died this pass, and to whom
                    try:
                        for row in kills.tick(snap):
                            if trace:
                                trace.write(json.dumps(dict(t=round(now, 3), kill=row)) + chr(10))
                            air.row(row, snap, TEAMS, before)   # (custom, Nov 24: aircraft kills, people's too)
                            # (custom, Nov 19: was named "said", the callout counter's name; a kill made it a
                            # tuple, the callout slice threw and the bots froze ~9 s into every match)
                            # (custom, Nov 24: recorded matches only, as before the record ran in every match)
                            rec = kill_record.read(row, TEAMS) if book_on and trace else None
                            if rec is not None and rec[0] == "kill" and row.get("kp") is not None:
                                book.add_kill(row["vp"], row["kp"])     # (map memory: where each stood)
                        kill_fails = 0
                    except Exception as e:           # never stops the bots; a read racing the game is tried again,
                        kill_fails += 1              # a second of them and it is off for the rest of the match
                        if kill_fails in (1, 30):
                            print(f"{now:6.1f}s kill record {'stopped' if kill_fails == 30 else 'missed a pass'}: "
                                  f"{type(e).__name__}: {e}", flush=True)
                        if kill_fails >= 30:
                            kills = None
                if book_on:                          # (custom, Nov 19) respawns, for the map memory's spawn spots
                    for p in snap.players:
                        w = before.get(p.id)
                        if w is not None and p.alive and not w.alive:
                            respawned[p.id] = now
                        elif not p.alive:
                            respawned.pop(p.id, None)
                        elif p.id in respawned and now - respawned[p.id] >= 0.25:
                            del respawned[p.id]
                            book.add_spawn(snap.mode, (p.pos.x, p.pos.y, p.pos.z), p.team, now)
                events(bots, directors, before, snap, now, air=air, record=kills is not None)
                flag_events(directors, flag_before, snap, now)
                flag_before = {t: f.state for t, f in snap.flags.items()}
                before = {p.id: p for p in snap.players}
                for slot, index in st["bots"].items():      # new bots: brain + director membership
                    me = snap.player(index)
                    if index not in bots and me:
                        tiers, pers = o.tier.split(","), o.personality.split(",")
                        mine = listed.get(me.name.lower(), {})        # its row on the BOTS panel's list
                        style = mine.get("style", "any")
                        p_style, p_tier = roster_pick(pers, tiers, dealt, me.team)   # (per team: the rosters mirror)
                        style = style if style != "any" else p_style
                        tier = mine.get("tier") or p_tier
                        prof = (scaling.profile(SCALE, style, rng, SCALE_CFG["weights"]) if tier == "scaling" else
                                make_profile(tier, style, rng))
                        # (custom, Nov 29) Mythic, Demon, Noble: Packhunter or KD Warrior over the style (a clan member
                        # Packhunter: profiles.roll_squad_style)
                        prof = roll_squad_style(prof, looks.clan_of(me.name), rng)
                        side = me.team % 2                 # map knowledge (holds, home) is red/blue
                        bots[index] = Bot(index, side, prof, MAP, random.Random(index))
                        bots[index].game_team = me.team     # its director: the game's team
                        bots[index].liked = liked_guns(me.name)   # its favourite loadout guns (brain/loadouts.py)
                        # Reach: botcore s67 fills the pickup itself (native/reach.cpp hr_loose_weapon); Halo 3 the
                        # same way as Halo 2. Halo 4 (custom, Nov 8): the game takes the gun at a bot's feet on its own
                        # decoded Use (live: Blood Crash 42.4 s, rockets one Use tick after the press; Canyon 281.1 s,
                        # an Incineration Cannon), as its runners take the flag. H2A pickups not decoded yet
                        bots[index].can_pickup = o.game in PICKUP_GAMES
                        # what reaches the game: botcore sends melee natively only in CE; the rest
                        # only where decoded (maps/_inputs); a bot plans with what it can press
                        names = {n for _, n, *_ in pressable}
                        bots[index].can_melee = o.game == "ce" or "melee" in names
                        # a vehicle's other weapon (a Banshee's bomb) is cycled to: only where the cycle is decoded and
                        # switches it (Halo 4: botcore's f_vehicle_cycle; Reach as before). Live Nov 7, a bot pilot: in
                        # Halo 3 and H2A the cycle switched nothing (cannon bolts only); their bomb input is not decoded
                        bots[index].can_cycle = "cycle" in names and o.game in ("reach", "h4")
                        # (custom, Dec 2) a Reach Banshee's trick (the power shot's flip, the way out's backflip):
                        # only where decoded (maps/_inputs/reach.json "trick")
                        bots[index].can_trick = "trick" in names and o.game == "reach"
                        bots[index].kit.pressable = "equipment" in names
                        # (Halo 4's sprint is botcore's own, s123: native/h4f.cpp f_sprint)
                        bots[index].kit.sprint_ok = "sprint" in names or o.game == "h4"
                        bots[index].kit.decoys_listed = False   # holograms are not players: never listed
                        bots[index].kit.unread = ABILITY_READ["bad"]   # (the same set: a reader turned off reads off)
                        slots[index] = slot
                        if trace:                          # who is who (tools/observer.py)
                            trace.write(meta_line(now, o.map, o.game, index, me.name, me.team, prof,
                                                  variant=MAP["name"] if MAP["name"] != o.map else None))
                cur[0] = snap

                def make(k, members):                   # (a director's members changed: rebuilt with them)
                    team = k[1] if isinstance(k, tuple) and k[0] == "side" else next(iter(members.values())).game_team
                    d = Director(team, MAP, members, random.Random(hash(k) & 0xFFFF), log=comms,
                                 side=team % 2, home_rule=o.game in ("ce", "reach"))
                    # (custom, Nov 29) Packhunter: no team in free for all; the owner's gamertag (user/pack_leader.txt)
                    d.ffa, d.pack_leader = o.ffa, PACK_LEADER
                    return d
                regroup(directors, bots, snap, o.ffa, make)
                for d in directors.values():
                    if snap.infected != -1 and not TEAMS:   # Halo 3 Infection: one side each, survivors or infected
                        p = snap.player(next(iter(d.bots)))
                        d.team = p.team if p else d.team
                    d.update(now, snap)
                    if trace:                           # every callout, once (tools/observer.py)
                        trace.writelines(call_lines(now, d, said_calls))
                if names_due is None and bots:
                    names_due = now + 20.0
                if names_due is not None and now >= names_due:
                    names_due = float("inf")
                    try:
                        reach_name_dump(live, os.path.join(ROOT, "logs", "reach_names.txt"))
                    except Exception as e:                     # (diagnostic only: never stops the bots)
                        print("reach name dump failed:", e, flush=True)
                if trace and now - getattr(main, "world_at", -1.0) >= 0.25:   # everyone, for tools/observer.py
                    main.world_at = now
                    bot_set = set(st["bots"].values())
                    trace.write(json.dumps(dict(
                        t=round(now, 3), mode=snap.mode, score=snap.score, limit=snap.score_limit, time_left=snap.time_left,
                        gt=st["game_tick"], fault=st["fault"],     # botcore's tick count and caught faults (input stalls)
                        posture={str(d.team): getattr(d, "posture_state", "?") for t, d in directors.items()
                                 if not (isinstance(t, tuple) and t[0] == "bot")},
                        blitz=blitz_rows(directors),
                        crouch=[p.id for p in snap.players if p.crouching],   # (who reads crouched: aim heights)
                        # (custom) Headhunter's estimated skull counts and its banks (brain/headhunter.py)
                        skulls={str(k): v for k, v in snap.skulls_held.items() if v},
                        banked=[list(b) for b in (snap.hh.banked[-5:] if snap.hh is not None else [])],
                        world=everyone.rows(now, snap.players, bot_set, T.los, aims),   # + still, formed up, in sights,
                        # people's crosshairs and rides
                        deployed=[[d["kind"], round(d["pos"].x, 2), round(d["pos"].y, 2), round(d["pos"].z, 2), d["team"]]
                                  for d in snap.deployed],
                        # brain/modes.py: zones [x, y, z, r, the player], items [x, y, z, carrier, team], goals {team:
                        # [[x, y, z]]}
                        zones=[[round(z.x, 1), round(z.y, 1), round(z.z, 1), round(r, 1), o] for z, r, o in snap.obj_zones],
                        items=[[round(it["pos"].x, 1), round(it["pos"].y, 1), round(it["pos"].z, 1), it["carrier"],
                                it.get("team", 8)] for it in snap.obj_items],
                        # the objective, for tools/objective_report.py: flags {team: [state, x, y, z, carrier]}, hill, ball
                        flags={str(t): [f.state, round(f.pos.x, 2), round(f.pos.y, 2), round(f.pos.z, 2), f.carrier]
                               for t, f in snap.flags.items()},
                        hill=[round(snap.hill.x, 2), round(snap.hill.y, 2), round(snap.hill.z, 2), round(snap.hill_r, 2)]
                        if snap.hill is not None else None,
                        ball=[round(snap.ball.x, 2), round(snap.ball.y, 2), round(snap.ball.z, 2), snap.ball_carrier]
                        if snap.ball is not None else None,
                        # Invasion: [phase, attacking team, core x, y, z or None, its carrier] (tools/invasion_report.py)
                        invasion=[snap.inv_phase, snap.inv_attackers] + ([round(snap.inv_core.x, 2), round(snap.inv_core.y, 2),
                             round(snap.inv_core.z, 2)] if snap.inv_core is not None else [None] * 3) +
                            [snap.inv_core_carrier] if snap.mode == "invasion" else None,
                        # vehicles (tools/observer.py): [handle, kind, x, y, z, riders, team, up z (None: not read),
                        # health left (None: not read), wreck 0/1 (vehicles.usable)]; who rides: bot rows' veh
                        vehicles=[[v["handle"], v["kind"], round(v["pos"][0], 2), round(v["pos"][1], 2),
                                   round(v["pos"][2], 2), v["riders"], v["team"],
                                   round(v["up"][2], 2) if v.get("up") else None, v.get("left"), int(bool(v.get("dead")))]
                                  for v in snap.vehicles],
                        perf=perf_row())) + chr(10))
                if now - getattr(main, "saved_at", 0.0) > 60:   # learned sight lines, once a minute
                    main.saved_at = now
                    save_learned(MAP)
                    # (on a thread: the merge and write of a big map's lidar.json froze every bot for a few ticks)
                    threading.Thread(target=save_lidar, daemon=True).start()
                if now - last_items > 0.5:
                    last_items = now
                    item_check(live, directors, bots, snap, now)
                # (no loadout asks in Infection / Flood: Halo 4 Flood took them, slots 3-4 handing survivors a DMR and a
                # magnum where everyone else spawned with the shotgun, seen in a Ragnarok game as a survivor holding a
                # DMR; the game's own loadout, as a person who picks none)
                if palette and snap.mode == "infection":
                    for i, st in loadout_state.items():     # (asked before the mode was read: back to the game's own)
                        if st.get("asked") not in (None, 0) and botctl.set_loadout(m, i, 0, o.game):
                            st["asked"] = 0
                if palette and snap.mode != "infection":
                    loadout_check(live, lambda i, sl: botctl.set_loadout(m, i, sl, o.game), bots, palette,
                                  loadout_state, snap, now, trace)
                dt = think_dt(now - last_think if last_think is not None else 0.0)
                last_think = now
                passes += 1
                nade_presses = []
                half = think_half_on(snap)                     # (custom, Nov 23: 8v8 only, think_half_on)
                if routes is not None and not routes.broken:
                    # (custom, Nov 23) the helpers on the nav the bots walk now (a grown window's too), asked ahead
                    Tnow = map_terrain(MAP)
                    if routes.bind(Tnow):
                        Tnow.field_pool = routes
                        if passes % 60 == 1:              # (the fixed targets' fields, kept: asked once, then checked)
                            Tnow.pin_targets(fixed_targets(MAP, snap))
                        prefetch_routes(Tnow, bots, snap)
                    else:
                        Tnow.__dict__.pop("field_pool", None)
                for index, b in think_order(bots, passes):    # (the teams interleaved, the first swapping)
                    me = snap.player(index)
                    if not me or not me.alive:
                        continue
                    # (custom, Nov 23) a bot with nothing on thinks every other pass, half of them each pass: its last
                    # command stands (THINK_HALF, full_rate)
                    if (half and index in think_last and index not in think_sat and (passes + index) % 2
                            and now - think_last[index] < 2 * MAX_DT and not full_rate(b, me, now)):
                        think_sat.add(index)
                        continue
                    # its own step since it last thought when it sat the last pass out (up to 2 * MAX_DT); else the
                    # pass's, as ever
                    bdt = min(2 * MAX_DT, max(1 / HZ, now - think_last[index])) if index in think_sat else dt
                    think_sat.discard(index)
                    think_last[index] = now
                    d = directors[key(b)]
                    decide_was = b.next_decide
                    if think_pass is not None:              # (custom, Nov 23: thought together below, brain/threads.py)
                        pass_jobs.append((index, b, me, d, bdt, decide_was))
                        continue
                    a, th, w, _ = think_job(b, d, bdt)
                    finish_bot(index, b, me, d, a, th, w, decide_was)
                if pass_jobs:
                    # (custom, Nov 23) every bot's think of this pass on the think threads, what one would change for the
                    # others held back and applied after, in this order (brain/threads.py Pass); then each finished as
                    # before, in the same order
                    got = think_pass.run([(think_job, (b, d, bdt, index)) for index, b, me, d, bdt, _ in pass_jobs],
                                         T=map_terrain(MAP), mapdata=MAP)
                    for (index, b, me, d, bdt, decide_was), (a, th, w, trk) in zip(pass_jobs, got):
                        finish_bot(index, b, me, d, a, th, w, decide_was, sent=trk)
                    pass_jobs.clear()
                plan = experimental_runner.PLAN
                if plan is not None and plan.pending():
                    # (custom, Dec 5: fix 1) the runners' picks, every command of this pass out already: this pass's
                    # spare time to its 1 / HZ, PLAN_MIN_S at least (a 4v4 has none to spare), PLAN_MAX_S at most
                    plan.run(min(PLAN_MAX_S, max(PLAN_MIN_S, 1 / HZ - (time.time() - tick) - 0.001)))
                if nade_watch is not None and (nade_presses or nade_watch.active(now)):
                    try:
                        projs = nade.watch_objects(live, now)   # (Reach: its hand grenades only, nade.watch_objects)
                        for index, at, yaw, pitch in nade_presses:
                            nade_watch.pressed(now, index, at, yaw, pitch, known={h for h, _ in projs})
                        kept = nade_watch.kept
                        nade_watch.observe(now, projs)
                        if nade_watch.kept > kept:
                            print(f"{now:6.1f}s grenade flight learned ({nade_watch.kept} this match)", flush=True)
                    except Exception as e:            # (an object read raced the game: the next tick reads again)
                        if not getattr(nade_watch, "warned", False):
                            nade_watch.warned = True
                            print(f"grenade watch: {type(e).__name__}: {e}", flush=True)
                for c in comms[said:]:
                    if not o.quiet or o.callouts:
                        print(f"{now:6.1f}s {'RED ' if c[1] == 0 else 'BLUE'} says: {c[2]}", flush=True)
                said = len(comms)
                if not o.quiet and now - last_print > 2.0:
                    last_print = now
                    for index, b in bots.items():
                        me = snap.player(index)
                        print(f"{now:6.1f}s bot {index} {b.p.tier[:3]} t{b.team} {me.pos.x:6.1f},{me.pos.y:7.1f} goal {b.goal[0]:<8} "
                              f"sh {me.shield:.2f} hp {me.health:.2f}" if me and me.alive else f"{now:6.1f}s bot {index} dead",
                              flush=True)
                PERF["pass"].append((time.time() - tick) * 1000.0)        # (custom, Nov 22: the whole pass, ms)
                pass_ms.append(PERF["pass"][-1])
                speed_note(pass_ms, now, lambda t, line: botctl.notice(m, t, line))   # (the low performance card, #47)
                PERF["think_sum"].append(PERF["think_pass"])
                PERF["think_pass"] = 0.0
                time.sleep(max(0.0, 1 / HZ - (time.time() - tick)))
            except Exception as e:      # a read raced the game (object gone) or the match ended
                fails += 1
                err = f"{type(e).__name__}: {e}"      # (named `key` before: that replaced the key
                if err not in seen_errors:           # function, so after one read error every tick failed
                    seen_errors.add(err)             # and the brain stopped 3 s later)
                    import traceback
                    tb = traceback.format_exc(limit=6)
                    print(f"{now:6.1f}s tick failed ({err}):", tb, flush=True)
                    # (custom, Nov 18) into the match's recording too: logs/brain.txt is the last match's only, and two
                    # matches whose bots all froze 10 s in (17:47, 17:50, Project Noble with a friend) left no error
                    # once the next match had written over it
                    if trace is not None:
                        try:
                            trace.write(json.dumps(dict(t=round(now, 3), tick_failed=err, traceback=tb[-3000:])) + chr(10))
                        except Exception:
                            pass
                if fails > 90:
                    print('game gone, brain stopping:', e, flush=True)
                    if trace is not None:
                        try:
                            trace.write(json.dumps(dict(t=round(now, 3), brain_stopped=f"{type(e).__name__}: {e}",
                                                        fails=fails)) + chr(10))
                        except Exception:
                            pass
                    break
                time.sleep(1 / HZ)
                continue
            fails = 0
    finally:
        if sampler is not None:
            sampler.stop()                       # (its last report written)
        if think_pass is not None:               # (custom, Nov 23) the think threads end
            think_pass.close()
        if routes is not None:                   # (custom, Nov 23) the route-search helpers exit
            print(f"route-search helpers: {routes.stats}", flush=True)
            try:
                for t in {id(x): x for x in (T, map_terrain(MAP))}.values():
                    t.__dict__.pop("field_pool", None)
            except Exception:
                pass
            routes.close()
        save_learned(MAP)
        save_lidar()
        lidar_saver.close()                      # (custom, Nov 22: its last save written, the helper exits)
        try:                                     # (custom, Nov 24) the LiDAR saves are done: imports may run again
            import match_lock
            match_lock.release()
        except Exception as e:
            print("match lock not removed:", e, flush=True)
        try:                                     # nodrive cells people drove over this match come out (tools/wedges.py)
            import wedges
            n = wedges.prune(MAP.get("base") or MAP["name"].partition("/")[0])
            if n:
                print(f"wedges: {n} nodrive cells people drove over taken out", flush=True)
        except Exception as e:
            print("wedges not pruned:", e, flush=True)
        if stations is not None:
            try:
                print("stations:", stations.save(), flush=True)
            except Exception as e:
                print("stations not saved:", e, flush=True)
        try:
            if oob.version != oob_saved[0]:
                print("out of bounds:", oob.save(), flush=True)
        except Exception as e:
            print("out of bounds not saved:", e, flush=True)
        try:                                     # (custom, Nov 21) the next match's terrain, from what was just saved,
            from brain.maps import prebuild_after_match   # built in the background (brain/maps.py terrain cache)
            if prebuild_after_match(MAP) is not None:
                print("terrain for the next match: building in the background", flush=True)
        except Exception as e:
            print("terrain prebuild not started:", e, flush=True)
        if trace is not None:
            try:                                         # the whole match into its bug reports
                trace.close()                            # (a trim under way finished first)
                bug_reports.finish(o.trace, None)
            except Exception as e:
                print("bug report recordings:", e, flush=True)
        if collector:
            collector.close()
        if o.trace:
            # (custom, Nov 15) this match into the career totals and onto the Service Record now, not when the next
            # match starts: MCC's report kept beside the recording, then both rebuilt (tools/after_match.py). In the
            # background, and only for the mod's own logs folder
            try:
                import subprocess
                mine = os.path.normcase(os.path.abspath(os.path.join(ROOT, "logs")))
                if os.path.normcase(os.path.abspath(os.path.dirname(o.trace))) == mine:
                    subprocess.Popen([sys.executable, "-I", os.path.join(mine, "..", "tools", "after_match.py"), o.trace],
                                     stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                     creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            except Exception as e:
                print("after match not started:", e, flush=True)
        for index, slot in slots.items():
            botctl.act(m, slot, 0, 0, last_yaw.get(index, 0.0), 0, 0)


if __name__ == "__main__":
    main()
